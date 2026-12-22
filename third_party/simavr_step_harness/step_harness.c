/*
 * step_harness: run AVR firmware in simavr, type serial commands at set times, and record step/dir/enable pins.
 *
 * Copyright (C) 2026 Hardware Splicer contributors.
 * This program is free software: you can redistribute it and/or modify it under the terms of the GNU General Public
 * License as published by the Free Software Foundation, either version 3 of the License, or (at your option) any later
 * version. It links simavr (GPL-3.0, https://github.com/buserror/simavr) and is a separate program from Hardware
 * Splicer, which only runs it as a subprocess.
 *
 * Usage: step_harness <firmware.elf> <mcu> <hz> <seconds> <script> <pins> [axes] [inputs] [reactions] [gates] [plant]
 *        [power_cuts] [rtc_start_s] [usb]
 *   script: text file, one "<time_s> <command line>" per line (the line is sent followed by '\n')
 *   pins:   comma list of name=PORTpin, e.g. step0=D2,step1=D3,dir0=D5,en=B0
 *   axes:   ';' list of name:STEP:DIR:steps_per_mm:start_mm[:ENDSTOP:endstop_at_mm:active_level], e.g.
 *           x:D2:D5:80:30:D9:0:0 (a step on D2 moves x by 1/80 mm, + when D5 is high; D9 reads 0 while x <= 0 mm)
 *   inputs: ';' list of PORTpin:t0=v0/t1=v1/..., levels a sensor or button drives onto an input pin from each time
 *   reactions: ';' list of IN<OUT:delay_s:v1/v2/..., another device answering the firmware: each time output pin OUT
 *           rises, input pin IN takes the next value of the list after delay_s (the last value repeats), and goes back
 *           to 0 when OUT falls (a tester's PASS line answering a START line)
 *   gates:  ';' list of IN&OUT:delay_s:t0=v0/t1=v1/..., a sensor that sees a load only while the firmware switches it
 *           on: input IN reads OUT's level AND the scripted demand (a heater's thermostat calling for heat), delay_s
 *           after either changes (a current sensor's response time); a demand value above 1 is the seconds of
 *           switched-on time the load needs before its own thermostat opens (a water heater that is satisfied once
 *           it has heated long enough), counted afresh at each event
 *   plant:  dt_s|OUTS|ADCS|INS, a physical plant (a pump set, a tank, a heater) simulated in lockstep by the program that
 *           started the harness: every dt_s of simulated time the harness writes "P <t> <duty>..." on stdout, each duty
 *           the fraction of the interval that output pin (OUTS, comma list like H3,H4) was high, and reads back one
 *           line "<mv>... ; <level>...": millivolts for each ADC channel (ADCS, comma list like 0,1) and a level for
 *           each input pin (INS, comma list like C0,C1); the firmware reads them until the next tick. The first
 *           exchange is at t = 0, before the firmware runs. VCC, AVCC and AREF are 5000 mV. On a hardware PWM pin
 *           (analogWrite) the duty is the timer's compare value over its top at the tick, since simavr does not drive
 *           that waveform onto the port.
 *           The answer may carry a fourth field, "; <next_s>": how soon the next tick comes this once, for something faster
 *           than dt_s (a contact bouncing).
 *           It may carry a third field, "; <skip_s>": the seconds to jump ahead before the next tick. The firmware's
 *           millis()/micros() counters, the DS3231 and the plant's time all move on together, with the outputs held, so a
 *           six-hour interval can be run in minutes. It is honoured only for a firmware that has those counters (Arduino's
 *           timer0_millis); "clock" in the output says whether it has them.
 *   rtc_start_s: attach a DS3231 clock at I2C 0x68 reading that many seconds after 2000-01-01 00:00:00 at power-on.
 *   usb: "1" plugs the board into a USB host (ATmega32U4: Leonardo, Micro, Pro Micro). The host enumerates the device as
 *           a computer or phone does, opens its serial port, and polls every HID interface each millisecond. The output
 *           gains "usb": {"attached_s", "configured_s", "vid", "pid", "hid": [{"ep", "descriptor": hex}],
 *           "reports": [[t_s, ep, hex]...]}, a report listed when it differs from the one before it; text the firmware
 *           writes to its USB serial port goes to "uart" when the chip's own UART is silent.
 * Output (stdout, JSON): {"uart_lines": [[t_s, "line"]...], "uart": "...", "pins": {name: {"rises": [t_s...] (capped), "rise_count": n,
 *                         "states": [[t_s, level]...] (capped)}}, "seconds": s}
 */
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <math.h>
#include "sim_avr.h"
#include "sim_elf.h"
#include <fcntl.h>
#include <unistd.h>
#include <gelf.h>
#include "sim_irq.h"
#include "sim_cycle_timers.h"
#include "avr_ioport.h"
#include "avr_uart.h"
#include "avr_adc.h"
#include "avr_twi.h"
#include "avr_usb.h"

#define MAX_PINS 16
#define MAX_RISES 200000
#define MAX_STATES 4000
#define MAX_LINES 256
#define MAX_UART 65536
#define MAX_AXES 6
#define MAX_TRACE 100000
#define REST_S 0.002
#define MAX_REACT 8
#define MAX_INPUTS 8
#define MAX_EVENTS 32

typedef struct {
	char name[16];
	char step_port, dir_port, end_port;
	int step_bit, dir_bit, end_bit, end_active, has_end, dir_level, step_level, end_state;
	double steps_per_mm, pos_mm, end_at;
	long steps, n_trace;
	double trace_t[MAX_TRACE], trace_mm[MAX_TRACE], last_mm, last_step_t;
	int last_dir;
	avr_irq_t *end_irq;
} axis_t;

typedef struct {
	char port;
	int bit, n, next;
	double t[MAX_EVENTS];
	int v[MAX_EVENTS];
	avr_irq_t *irq;
} input_t;

typedef struct {
	char name[24];
	char port;
	int bit;
	int level;
	long rise_count;
	long n_rises;
	double *rises;
	long n_states;
	double states_t[MAX_STATES];
	int states_v[MAX_STATES];
} pin_t;

static avr_t *avr;
static pin_t pins[MAX_PINS];
static int n_pins;
static char uart_out[MAX_UART];
static int uart_len;
static double line_t[MAX_LINES];
static char *line_s[MAX_LINES];
static int n_lines, cur_line, cur_char;
static avr_irq_t *uart_in;
static axis_t axes[MAX_AXES];
static int n_axes;
static input_t inputs[MAX_INPUTS];

typedef struct {
	char in_port, out_port;
	int in_bit, out_bit, n, k, out_level;
	double delay;
	int v[MAX_EVENTS];
	avr_irq_t *in_irq;
} react_t;
static react_t reacts[MAX_REACT];
static int n_reacts;

#define MAX_GATES 16
typedef struct {
	char in_port, out_port;
	int in_bit, out_bit, n, out_level, pending, applied, idx;
	double delay, since, heated, last;
	double t[MAX_EVENTS];
	int v[MAX_EVENTS];
	avr_irq_t *in_irq;
} gate_t;
static gate_t gates[MAX_GATES];
static int n_gates;
static int n_inputs;

#define MAX_PLANT 32
typedef struct {
	char port;
	int bit, level;
	double t_last, high;
	int tccra, chan, wide;   /* the timer behind a hardware PWM pin (tccra = 0: none) */
} plant_out_t;

/* Hardware PWM pins: simavr does not drive their waveform onto the port, so the duty is read from the timer's
   registers (data-space addresses). chan 0/1/2 = output compare A/B/C; wide = a 16-bit timer. */
typedef struct { const char *mcu; char port; int bit, tccra, chan, wide; } pwm_pin_t;
static const pwm_pin_t PWM_PINS[] = {
	{"atmega328p", 'D', 6, 0x44, 0, 0}, {"atmega328p", 'D', 5, 0x44, 1, 0}, {"atmega328p", 'B', 1, 0x80, 0, 1},
	{"atmega328p", 'B', 2, 0x80, 1, 1}, {"atmega328p", 'B', 3, 0xB0, 0, 0}, {"atmega328p", 'D', 3, 0xB0, 1, 0},
	{"atmega2560", 'B', 7, 0x44, 0, 0}, {"atmega2560", 'G', 5, 0x44, 1, 0}, {"atmega2560", 'B', 5, 0x80, 0, 1},
	{"atmega2560", 'B', 6, 0x80, 1, 1}, {"atmega2560", 'B', 4, 0xB0, 0, 0}, {"atmega2560", 'H', 6, 0xB0, 1, 0},
	{"atmega2560", 'E', 3, 0x90, 0, 1}, {"atmega2560", 'E', 4, 0x90, 1, 1}, {"atmega2560", 'E', 5, 0x90, 2, 1},
	{"atmega2560", 'H', 3, 0xA0, 0, 1}, {"atmega2560", 'H', 4, 0xA0, 1, 1}, {"atmega2560", 'H', 5, 0xA0, 2, 1},
	{"atmega2560", 'L', 3, 0x120, 0, 1}, {"atmega2560", 'L', 4, 0x120, 1, 1}, {"atmega2560", 'L', 5, 0x120, 2, 1},
	{"atmega32u4", 'B', 7, 0x44, 0, 0}, {"atmega32u4", 'D', 0, 0x44, 1, 0}, {"atmega32u4", 'B', 5, 0x80, 0, 1},
	{"atmega32u4", 'B', 6, 0x80, 1, 1}, {"atmega32u4", 'C', 6, 0x90, 0, 1},
	{0, 0, 0, 0, 0, 0}};

static unsigned rd16(int addr) { return avr->data[addr] | (avr->data[addr + 1] << 8); }

/* The duty a timer is producing on a PWM pin right now, or -1 when the timer is not driving the pin. */
static double pwm_duty(const plant_out_t *o)
{
	if (!o->tccra)
		return -1;
	int com = (avr->data[o->tccra] >> (6 - 2 * o->chan)) & 3;
	if (com < 2)
		return -1;
	unsigned ocr, top;
	if (!o->wide) {
		int wgm = (avr->data[o->tccra] & 3) | ((avr->data[o->tccra + 1] >> 1) & 4);
		if (wgm != 1 && wgm != 3 && wgm != 5 && wgm != 7)
			return -1;
		ocr = avr->data[o->tccra == 0x44 ? 0x47 + o->chan : 0xB3 + o->chan];
		top = wgm >= 5 ? avr->data[o->tccra == 0x44 ? 0x47 : 0xB3] : 255;
	} else {
		int wgm = (avr->data[o->tccra] & 3) | ((avr->data[o->tccra + 1] >> 1) & 12);
		static const int tops[16] = {0, 255, 511, 1023, 0, 255, 511, 1023, -1, -2, -1, -2, 0, 0, -1, -2};
		if (!tops[wgm])
			return -1;
		ocr = rd16(o->tccra + 8 + 2 * o->chan);
		top = tops[wgm] > 0 ? (unsigned)tops[wgm] : tops[wgm] == -1 ? rd16(o->tccra + 6) : rd16(o->tccra + 8);
	}
	double d = top ? (double)ocr / top : 0;
	if (d > 1) d = 1;
	return com == 3 ? 1 - d : d;
}
static plant_out_t plant_outs[MAX_PLANT];
static int n_plant_outs, n_plant_adcs, n_plant_ins;
static int plant_adcs[MAX_PLANT];
static avr_irq_t *plant_adc_irqs[MAX_PLANT];
static avr_irq_t *plant_in_irqs[MAX_PLANT];
static double plant_dt;

static avr_cycle_count_t cycle_base;   /* cycles run before the last power cut: simavr's reset restarts its count */
static double warp;                    /* seconds jumped ahead so far (time-lapse) */
static double now_s(void) { return (double)(cycle_base + avr->cycle) / (double)avr->frequency + warp; }

/* Where the Arduino core keeps its clock in RAM: 32-bit timer0_millis and timer0_overflow_count (0 when absent). */
static int millis_at, overflow_at;
static void find_clock(const char *path)
{
	int fd = open(path, O_RDONLY);
	if (fd < 0 || elf_version(EV_CURRENT) == EV_NONE)
		return;
	Elf *e = elf_begin(fd, ELF_C_READ, NULL);
	Elf_Scn *sec = NULL;
	while (e && (sec = elf_nextscn(e, sec))) {
		GElf_Shdr h;
		if (!gelf_getshdr(sec, &h) || h.sh_type != SHT_SYMTAB)
			continue;
		Elf_Data *d = elf_getdata(sec, NULL);
		for (size_t i = 0; d && h.sh_entsize && i < h.sh_size / h.sh_entsize; i++) {
			GElf_Sym y;
			if (!gelf_getsym(d, i, &y)) continue;
			const char *n = elf_strptr(e, h.sh_link, y.st_name);
			if (n && !strcmp(n, "timer0_millis")) millis_at = y.st_value & 0xffff;
			if (n && !strcmp(n, "timer0_overflow_count")) overflow_at = y.st_value & 0xffff;
		}
	}
	if (e) elf_end(e);
	close(fd);
}

static void add32(int at, uint32_t n)
{
	uint32_t v = 0;
	for (int i = 0; i < 4; i++) v |= (uint32_t)avr->data[at + i] << (8 * i);
	v += n;
	for (int i = 0; i < 4; i++) avr->data[at + i] = v >> (8 * i);
}

static double overflow_part;           /* the fraction of a timer overflow the last jumps left over */
static void jump(double seconds)
{
	double ms = floor(seconds * 1000.0 + 0.5);
	add32(millis_at, (uint32_t)ms);
	double ov = ms * (avr->frequency / 1000.0) / (64.0 * 256.0) + overflow_part;
	overflow_part = ov - floor(ov);
	add32(overflow_at, (uint32_t)floor(ov));
	warp += ms / 1000.0;
}

static void pin_hook(struct avr_irq_t *irq, uint32_t value, void *param)
{
	pin_t *p = (pin_t *)param;
	int v = value ? 1 : 0;
	if (v == p->level)
		return;
	if (v && !p->level) {
		p->rise_count++;
		if (p->n_rises < MAX_RISES)
			p->rises[p->n_rises++] = now_s();
	}
	if (p->n_states < MAX_STATES) {
		p->states_t[p->n_states] = now_s();
		p->states_v[p->n_states++] = v;
	}
	p->level = v;
}

#define MAX_ULINES 4000
static double uline_t[MAX_ULINES];
static int uline_at[MAX_ULINES], n_ulines, uline_start;

/* Text the firmware sends, with the time each line ended. */
static void uart_byte(char c)
{
	if (uart_len >= MAX_UART - 1)
		return;
	uart_out[uart_len++] = c;
	if (c == '\n') {
		if (n_ulines < MAX_ULINES) {
			uline_t[n_ulines] = now_s();
			uline_at[n_ulines++] = uline_start;
		}
		uline_start = uart_len;
	}
}

static void uart_hook(struct avr_irq_t *irq, uint32_t value, void *param)
{
	uart_byte((char)value);
}

static void trace(axis_t *a, int force)
{
	int dir = a->dir_level;
	if (a->n_trace < MAX_TRACE && (force || dir != a->last_dir || a->pos_mm - a->last_mm > 0.1 || a->last_mm - a->pos_mm > 0.1)) {
		a->trace_t[a->n_trace] = now_s();
		a->trace_mm[a->n_trace++] = a->pos_mm;
		a->last_mm = a->pos_mm;
		a->last_dir = dir;
	}
}

/* Put a level on an input pin the way a wire does. Raising the pin's IRQ alone is not enough: simavr sets every input with
   its internal pull-up on back to 1 whenever the firmware writes that port, so a closed switch would read open again after
   the next digitalWrite to a neighbour. A pin registered as externally driven keeps its level. */
static void drive_pin(avr_irq_t *irq, int level)
{
	static uint8_t mask[26], value[26];
	for (int i = 0; i < 26; i++) {
		avr_irq_t *base = avr_io_getirq(avr, AVR_IOCTL_IOPORT_GETIRQ('A' + i), 0);
		if (!base || irq < base || irq > base + 7)
			continue;
		uint8_t bit = (uint8_t)(1 << (irq - base));
		mask[i] |= bit;
		value[i] = level ? value[i] | bit : value[i] & ~bit;
		avr_ioport_external_t e = { .name = 'A' + i, .mask = mask[i], .value = value[i] };
		avr_ioctl(avr, AVR_IOCTL_IOPORT_SET_EXTERNAL('A' + i), &e);
		break;
	}
	avr_raise_irq(irq, level);
}

static void endstop(axis_t *a)
{
	if (!a->has_end)
		return;
	int hit = a->pos_mm <= a->end_at;
	int level = hit ? a->end_active : !a->end_active;
	if (level != a->end_state) {
		a->end_state = level;
		drive_pin(a->end_irq, level);
	}
}

static void axis_dir_hook(struct avr_irq_t *irq, uint32_t value, void *param)
{
	axis_t *a = (axis_t *)param;
	a->dir_level = value ? 1 : 0;
}

static void axis_step_hook(struct avr_irq_t *irq, uint32_t value, void *param)
{
	axis_t *a = (axis_t *)param;
	int v = value ? 1 : 0;
	if (v && !a->step_level) {
		double t = now_s();
		if (t - a->last_step_t > REST_S)
			trace(a, 1);	/* the axis starts moving again: record where it rested, at this moment */
		a->last_step_t = t;
		a->steps++;
		a->pos_mm += (a->dir_level ? 1.0 : -1.0) / a->steps_per_mm;
		trace(a, 0);
		endstop(a);
	}
	a->step_level = v;
}

static avr_cycle_count_t drive_inputs(struct avr_t *av, avr_cycle_count_t when, void *param)
{
	for (int i = 0; i < n_inputs; i++) {
		input_t *in = &inputs[i];
		while (in->next < in->n && now_s() >= in->t[in->next]) {
			drive_pin(in->irq, in->v[in->next]);
			in->next++;
		}
	}
	return when + av->frequency / 2000;
}

static avr_cycle_count_t react_fire(struct avr_t *av, avr_cycle_count_t when, void *param)
{
	react_t *r = (react_t *)param;
	if (r->out_level) {
		int idx = r->k < r->n ? r->k : r->n - 1;
		drive_pin(r->in_irq, r->v[idx]);
		r->k++;
	}
	return 0;
}

static void react_hook(struct avr_irq_t *irq, uint32_t value, void *param)
{
	react_t *r = (react_t *)param;
	int v = value ? 1 : 0;
	if (v == r->out_level)
		return;
	r->out_level = v;
	if (v)
		avr_cycle_timer_register(avr, (avr_cycle_count_t)(r->delay * avr->frequency) + 1, react_fire, r);
	else {
		avr_cycle_timer_cancel(avr, react_fire, r);
		drive_pin(r->in_irq, 0);
	}
}

static void gate_out_hook(struct avr_irq_t *irq, uint32_t value, void *param)
{
	((gate_t *)param)->out_level = value ? 1 : 0;
}

static avr_cycle_count_t gate_tick(struct avr_t *av, avr_cycle_count_t when, void *param)
{
	double now = now_s();
	for (int i = 0; i < n_gates; i++) {
		gate_t *g = &gates[i];
		int idx = -1;
		for (int k = 0; k < g->n && g->t[k] <= now; k++)
			idx = k;
		if (idx != g->idx) {
			g->idx = idx;
			g->heated = 0;
		}
		int v = idx >= 0 ? g->v[idx] : 0;
		int demand = v == 1 || (v > 1 && g->heated < v);
		if (g->out_level && demand)
			g->heated += now - g->last;
		g->last = now;
		int target = g->out_level && demand;
		if (target != g->pending) {
			g->pending = target;
			g->since = now;
		}
		if (g->applied != g->pending && now - g->since >= g->delay) {
			g->applied = g->pending;
			drive_pin(g->in_irq, g->applied);
		}
	}
	return when + av->frequency / 2000;
}

static void plant_out_hook(struct avr_irq_t *irq, uint32_t value, void *param)
{
	plant_out_t *o = (plant_out_t *)param;
	int v = value ? 1 : 0;
	if (v == o->level)
		return;
	double now = now_s();
	if (o->level)
		o->high += now - o->t_last;
	o->t_last = now;
	o->level = v;
}

/* One lockstep exchange with the plant: report each output's duty over the last interval, then apply the sensor
   voltages and input levels the plant answers with. Returns 0 if the plant closed the link. */
static double next_s;                  /* how soon the plant wants its next tick, 0 for dt_s */
static double skip_s;                  /* the jump the plant asked for with its last answer */
static double last_exchange;
static int plant_exchange(double dt)
{
	double now = now_s();
	if (dt > 0) dt = now - last_exchange;
	last_exchange = now;
	printf("P %.6f", now);
	for (int i = 0; i < n_plant_outs; i++) {
		plant_out_t *o = &plant_outs[i];
		if (o->level)
			o->high += now - o->t_last;
		o->t_last = now;
		double pwm = pwm_duty(o);
		printf(" %.4f", pwm >= 0 ? pwm : dt > 0 ? o->high / dt : (double)o->level);
		o->high = 0;
	}
	printf("\n");
	fflush(stdout);
	char line[2048];
	if (!fgets(line, sizeof line, stdin))
		return 0;
	char *p = line, *end;
	for (int i = 0; i < n_plant_adcs; i++) {
		double mv = strtod(p, &end);
		if (end == p) break;
		p = end;
		if (mv < 0) mv = 0;
		if (mv > 5000) mv = 5000;
		avr_raise_irq(plant_adc_irqs[i], (uint32_t)(mv + 0.5));
	}
	char *semi = strchr(line, ';');
	if (semi) {
		p = semi + 1;
		for (int i = 0; i < n_plant_ins; i++) {
			long v = strtol(p, &end, 10);
			if (end == p) break;
			p = end;
			drive_pin(plant_in_irqs[i], v ? 1 : 0);
		}
		char *more = strchr(semi + 1, ';');
		skip_s = more ? strtod(more + 1, NULL) : 0;
		more = more ? strchr(more + 1, ';') : NULL;
		next_s = more ? strtod(more + 1, NULL) : 0;
		if (!(next_s >= 0.0002 && next_s < plant_dt)) next_s = 0;
		if (!millis_at || !overflow_at || !(skip_s > 0)) skip_s = 0;
	}
	return 1;
}

static int plant_closed;
static avr_cycle_count_t plant_tick(struct avr_t *av, avr_cycle_count_t when, void *param)
{
	if (skip_s > 0) {
		/* only between the firmware's own reads and writes of its clock, which it does with interrupts off */
		if (!av->sreg[S_I])
			return when + 40;
		jump(skip_s);
		skip_s = 0;
	}
	if (!plant_exchange(plant_dt)) {
		plant_closed = 1;
		return 0;
	}
	return when + (avr_cycle_count_t)((next_s > 0 ? next_s : plant_dt) * av->frequency);
}

/* An axis that has not stepped for REST_S has stopped: record its resting position, so a pose held between moves is
   exact rather than up to one trace interval behind. */
static avr_cycle_count_t rest_tick(struct avr_t *av, avr_cycle_count_t when, void *param)
{
	double now = now_s();
	for (int i = 0; i < n_axes; i++) {
		axis_t *a = &axes[i];
		if (now - a->last_step_t > REST_S && a->pos_mm != a->last_mm)
			trace(a, 1);
	}
	return when + av->frequency / 1000;
}

/* Send the script one byte at a time, about one byte time apart at 115200 baud, once each line's time has come. */
static avr_cycle_count_t feed(struct avr_t *a, avr_cycle_count_t when, void *param)
{
	if (cur_line >= n_lines)
		return 0;
	if (now_s() >= line_t[cur_line]) {
		char c = line_s[cur_line][cur_char];
		if (c) {
			avr_raise_irq(uart_in, (uint8_t)c);
			cur_char++;
		} else {
			avr_raise_irq(uart_in, '\n');
			cur_line++;
			cur_char = 0;
		}
	}
	return when + a->frequency / 11520;
}

static void json_str(const char *s)
{
	putchar('"');
	for (; *s; s++) {
		unsigned char c = (unsigned char)*s;
		if (c == '"' || c == '\\') printf("\\%c", c);
		else if (c == '\n') printf("\\n");
		else if (c == '\r') printf("\\r");
		else if (c < 0x20 || c > 0x7e) printf("\\u%04x", c);
		else putchar(c);
	}
	putchar('"');
}

/* The USB host. A control transfer is SETUP, data and a status stage; every step is retried while the firmware is not
 * ready (NAK), so the firmware's own USB interrupts do the work, as with a real host. */
#define USB_EPS 8
#define MAX_REPORTS 20000
typedef struct { double t; int ep, n; uint8_t b[64]; } usb_report_t;
static struct {
	int on, attached, addressed, stage, phase, ready, stalls;
	double attached_s, configured_s, since;
	uint8_t setup[8], buf[1024];
	int want, got, ep0, vid, pid, cfg_len;
	int n_if, if_num[USB_EPS], if_hid[USB_EPS], if_cdc[USB_EPS], if_ep[USB_EPS], if_dlen[USB_EPS], if_got[USB_EPS];
	uint8_t if_desc[USB_EPS][1024];
	int cur;
	int in_ep[USB_EPS], in_hid[USB_EPS], in_int[USB_EPS], n_in;
	uint8_t last[USB_EPS][64];
	int last_n[USB_EPS];
	usb_report_t *rep;
	int n_rep, capped;
} usb;

static int usb_io(uint32_t ctl, int ep, uint8_t *buf, uint32_t *n)
{
	struct avr_io_usb io = {.pipe = (uint8_t)ep, .sz = *n, .buf = buf};
	int r = avr_ioctl(avr, ctl, &io);
	*n = io.sz;
	return r;
}

static void usb_setup(int type, int req, int value, int index, int len)
{
	uint8_t s[8] = {type, req, value & 255, value >> 8, index & 255, index >> 8, len & 255, len >> 8};
	memcpy(usb.setup, s, 8);
	usb.want = len; usb.got = 0; usb.phase = 0;
}

/* 1 done, 0 still going, -1 the device refused (STALL) */
static int usb_control(void)
{
	uint32_t n;
	int r;
	int in = usb.setup[0] & 0x80;
	if (usb.phase == 0) {
		n = 8;
		r = usb_io(AVR_IOCTL_USB_SETUP, 0, usb.setup, &n);
		if (r == AVR_IOCTL_USB_OK) usb.phase = in && usb.want ? 1 : 2;
		return r == AVR_IOCTL_USB_STALL ? -1 : 0;
	}
	if (usb.phase == 1) {
		uint8_t pkt[256];
		n = sizeof pkt;
		r = usb_io(AVR_IOCTL_USB_READ, 0, pkt, &n);
		if (r == AVR_IOCTL_USB_STALL) return -1;
		if (r != AVR_IOCTL_USB_OK) return 0;
		for (uint32_t i = 0; i < n && usb.got < (int)sizeof usb.buf; i++) usb.buf[usb.got++] = pkt[i];
		if (usb.got >= usb.want || (int)n < (usb.ep0 ? usb.ep0 : 64)) usb.phase = 2;
		return 0;
	}
	uint8_t none[64];
	n = in ? 0 : sizeof none;
	r = usb_io(in ? AVR_IOCTL_USB_WRITE : AVR_IOCTL_USB_READ, 0, none, &n);
	return r == AVR_IOCTL_USB_OK ? 1 : r == AVR_IOCTL_USB_STALL ? -1 : 0;
}

static void usb_parse_config(void)
{
	int cur = -1;
	usb.n_if = usb.n_in = 0;
	for (int i = 0; i + 1 < usb.got && usb.buf[i] >= 2 && i + usb.buf[i] <= usb.got; i += usb.buf[i]) {
		uint8_t *d = usb.buf + i;
		if (d[1] == 4 && d[0] >= 9) {
			cur = usb.n_if < USB_EPS ? usb.n_if++ : -1;
			if (cur < 0) continue;
			usb.if_num[cur] = d[2]; usb.if_hid[cur] = d[5] == 3; usb.if_cdc[cur] = d[5] == 2;
			usb.if_ep[cur] = usb.if_dlen[cur] = usb.if_got[cur] = 0;
		} else if (d[1] == 0x21 && d[0] >= 9 && cur >= 0 && usb.if_hid[cur]) {
			usb.if_dlen[cur] = d[7] | (d[8] << 8);
		} else if (d[1] == 5 && d[0] >= 7 && cur >= 0 && (d[2] & 0x80) && usb.n_in < USB_EPS) {
			usb.in_ep[usb.n_in] = d[2] & 7; usb.in_hid[usb.n_in] = usb.if_hid[cur]; usb.in_int[usb.n_in++] = (d[3] & 3) == 3;
			if (usb.if_hid[cur]) usb.if_ep[cur] = d[2] & 7;
		}
	}
}

enum { U_WAIT, U_ADDR, U_DEV, U_CFG9, U_CFG, U_SET, U_LINE, U_IDLE, U_DESC, U_RUN };

static void usb_next(int stage)
{
	usb.stage = stage;
	for (; usb.stage < U_RUN; usb.stage++, usb.cur = 0) {
		switch (usb.stage) {
		case U_ADDR: usb_setup(0x00, 5, 1, 0, 0); return;
		case U_DEV: usb_setup(0x80, 6, 0x0100, 0, 18); return;
		case U_CFG9: usb_setup(0x80, 6, 0x0200, 0, 9); return;
		case U_CFG: usb_setup(0x80, 6, 0x0200, 0, usb.cfg_len); return;
		case U_SET: usb_setup(0x00, 9, 1, 0, 0); return;
		case U_LINE:
			for (; usb.cur < usb.n_if; usb.cur++)
				if (usb.if_cdc[usb.cur]) { usb_setup(0x21, 0x22, 3, usb.if_num[usb.cur], 0); return; }
			break;
		case U_IDLE:
			for (; usb.cur < usb.n_if; usb.cur++)
				if (usb.if_hid[usb.cur]) { usb_setup(0x21, 0x0a, 0, usb.if_num[usb.cur], 0); return; }
			break;
		case U_DESC:
			for (; usb.cur < usb.n_if; usb.cur++)
				if (usb.if_hid[usb.cur] && usb.if_dlen[usb.cur]) {
					int len = usb.if_dlen[usb.cur] > 1024 ? 1024 : usb.if_dlen[usb.cur];
					usb_setup(0x81, 6, 0x2200, usb.if_num[usb.cur], len);
					return;
				}
			break;
		}
	}
	usb.configured_s = now_s();
}

/* simavr keeps one buffer for an endpoint that has two, so a report sent before the host has taken the last one is added to the
 * same packet, where the chip would send it as the next. Each release is marked, and the packet is taken apart again there. */
static int usb_mark[8][16], usb_marks[8];
static void usb_release(struct avr_t *av, avr_io_addr_t addr, uint8_t v, void *param)
{
	int ep = avr->data[0xe9] & 7, io = AVR_DATA_TO_IO(0xf2);
	if (v & 0x80 || !ep || !avr->io[io].r.c || usb_marks[ep] >= 16) return;      /* FIFOCON written 0: the buffer is handed over */
	usb_mark[ep][usb_marks[ep]++] = avr->io[io].r.c(avr, 0xf2, avr->io[io].r.param);
}

static void usb_report(int i, const uint8_t *b, uint32_t n, double t)
{
	if (n > 64) n = 64;
	if (!n || ((int)n == usb.last_n[i] && !memcmp(b, usb.last[i], n)))
		return;
	usb.last_n[i] = n;
	memcpy(usb.last[i], b, n);
	if (usb.n_rep >= MAX_REPORTS) { usb.capped = 1; return; }
	usb_report_t *r = &usb.rep[usb.n_rep++];
	r->t = t; r->ep = usb.in_ep[i]; r->n = n;
	memcpy(r->b, b, n);
}

static void usb_poll(void)
{
	for (int i = 0; i < usb.n_in; i++) {
		uint8_t b[256];
		uint32_t n = sizeof b;
		if (usb_io(AVR_IOCTL_USB_READ, usb.in_ep[i], b, &n) != AVR_IOCTL_USB_OK || n == 0)
			continue;
		if (!usb.in_hid[i]) {
			if (!usb.in_int[i])
				for (uint32_t k = 0; k < n; k++) uart_byte((char)b[k]);
			continue;
		}
		int ep = usb.in_ep[i], from = 0;
		for (int k = 0; k < usb_marks[ep]; k++)
			if (usb_mark[ep][k] > from && usb_mark[ep][k] < (int)n) {
				usb_report(i, b + from, usb_mark[ep][k] - from, now_s() + k * 1e-3);
				from = usb_mark[ep][k];
			}
		usb_report(i, b + from, n - from, now_s() + (from ? 1e-3 : 0));
		usb_marks[ep] = 0;
	}
}

static void usb_attach_hook(struct avr_irq_t *irq, uint32_t value, void *param)
{
	usb.attached = value ? 1 : 0;
	usb.stage = U_WAIT;
	usb.since = now_s();
	if (value && !usb.attached_s) usb.attached_s = now_s();
}

static avr_cycle_count_t usb_tick(struct avr_t *av, avr_cycle_count_t when, void *param)
{
	avr_cycle_count_t soon = when + av->frequency / 10000;
	if (!usb.attached)
		return when + av->frequency / 1000;
	if (usb.stage == U_WAIT) {
		if (now_s() - usb.since < 0.05)
			return soon;
		avr_ioctl(avr, AVR_IOCTL_USB_RESET, NULL);
		usb.cur = 0; usb.ep0 = 64;
		memset(usb.last_n, 0, sizeof usb.last_n);
		usb_next(U_ADDR);
		return when + av->frequency / 200;
	}
	if (usb.stage == U_RUN) {
		usb_poll();
		return when + av->frequency / 1000;
	}
	int r = usb_control();
	if (r == 0)
		return soon;
	if (r < 0) usb.stalls++;
	switch (usb.stage) {
	case U_DEV:
		if (r > 0 && usb.got >= 12) {
			usb.ep0 = usb.buf[7];
			usb.vid = usb.buf[8] | (usb.buf[9] << 8); usb.pid = usb.buf[10] | (usb.buf[11] << 8);
		}
		break;
	case U_CFG9: usb.cfg_len = r > 0 && usb.got >= 4 ? usb.buf[2] | (usb.buf[3] << 8) : 9; break;
	case U_CFG: if (r > 0) usb_parse_config(); break;
	case U_DESC:
		if (r > 0) { memcpy(usb.if_desc[usb.cur], usb.buf, usb.got); usb.if_got[usb.cur] = usb.got; }
		break;
	}
	if (usb.stage == U_LINE || usb.stage == U_IDLE || usb.stage == U_DESC) {
		usb.cur++;
		usb_next(usb.stage);
	} else {
		usb.cur = 0;
		usb_next(usb.stage + 1);
	}
	return soon;
}

static void usb_json(void)
{
	printf(", \"usb\": {\"attached_s\": %.4f, \"configured_s\": %.4f, \"vid\": %d, \"pid\": %d, \"capped\": %s, \"hid\": [",
	       usb.attached_s, usb.configured_s, usb.vid, usb.pid, usb.capped ? "true" : "false");
	int first = 1;
	for (int i = 0; i < usb.n_if; i++) {
		if (!usb.if_hid[i]) continue;
		printf("%s{\"ep\": %d, \"descriptor\": \"", first ? "" : ", ", usb.if_ep[i]);
		for (int k = 0; k < usb.if_got[i]; k++) printf("%02x", usb.if_desc[i][k]);
		printf("\"}");
		first = 0;
	}
	printf("], \"reports\": [");
	for (int i = 0; i < usb.n_rep; i++) {
		printf("%s[%.5f, %d, \"", i ? "," : "", usb.rep[i].t, usb.rep[i].ep);
		for (int k = 0; k < usb.rep[i].n; k++) printf("%02x", usb.rep[i].b[k]);
		printf("\"]");
	}
	printf("]}");
}

/* Power cuts (argv[12], comma-separated seconds): the chip restarts from reset with its EEPROM kept, as after the
 * supply drops and returns. simavr's reset clears every cycle timer, so the harness arms its own again. */
#define MAX_CUTS 16
static double cut_t[MAX_CUTS];
static int n_cuts, next_cut;
static int armed_drive, armed_gate, armed_rest, armed_plant;

static void arm_timers(void)
{
	if (armed_drive) avr_cycle_timer_register(avr, 1, drive_inputs, NULL);
	if (armed_gate) avr_cycle_timer_register(avr, 1, gate_tick, NULL);
	if (armed_rest) avr_cycle_timer_register(avr, 1, rest_tick, NULL);
	if (armed_plant) avr_cycle_timer_register(avr, (avr_cycle_count_t)(plant_dt * avr->frequency), plant_tick, NULL);
	avr_cycle_timer_register(avr, avr->frequency / 100, feed, NULL);
	if (usb.on) {
		usb.attached = 0; usb.stage = U_WAIT;
		avr_ioctl(avr, AVR_IOCTL_USB_VBUS, (void *)1);
		avr_cycle_timer_register(avr, avr->frequency / 1000, usb_tick, NULL);
	}
}

static void uart_quiet(void)
{
	for (char port = '0'; port <= '1'; port++) {
		uint32_t flags = 0;
		avr_ioctl(avr, AVR_IOCTL_UART_GET_FLAGS(port), &flags);
		flags &= ~AVR_UART_FLAG_STDIO;
		avr_ioctl(avr, AVR_IOCTL_UART_SET_FLAGS(port), &flags);
	}
}

/* A DS3231 real-time clock on the I2C bus at 0x68 (argv[13]: its time at power-on, in seconds since
 * 2000-01-01 00:00:00). It runs on its own coin cell, so it keeps counting through power cuts. Registers 0x00-0x06
 * hold the time in BCD (24-hour mode); writing them sets the clock. 0x07-0x10 (alarms, control, status, aging) keep
 * what is written, except that status starts with the oscillator-stop flag clear; 0x11-0x12 read 25.00 C. */
static struct {
	int on;
	double offset;        /* clock seconds = offset + now_s() */
	uint8_t reg[0x13];
	uint8_t ptr, selected, index, wrote_time;
	avr_irq_t *irq;
} rtc;

static int bcd(int v) { return ((v / 10) << 4) | (v % 10); }
static int unbcd(int v) { return ((v >> 4) & 0x0f) * 10 + (v & 0x0f); }
static int leap(int y) { return (y % 4 == 0 && y % 100 != 0) || y % 400 == 0; }
static const int mdays[12] = {31, 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31};

static void rtc_time_regs(void)
{
	long long t = (long long)(rtc.offset + now_s());
	if (t < 0) t = 0;
	long long days = t / 86400;
	int secs = (int)(t % 86400);
	rtc.reg[0] = (uint8_t)bcd(secs % 60);
	rtc.reg[1] = (uint8_t)bcd((secs / 60) % 60);
	rtc.reg[2] = (uint8_t)bcd(secs / 3600);
	rtc.reg[3] = (uint8_t)((days + 5) % 7 + 1);  /* 2000-01-01 was a Saturday; 1 = Monday */
	int y = 2000;
	while (days >= (leap(y) ? 366 : 365)) { days -= leap(y) ? 366 : 365; y++; }
	int m = 0;
	while (days >= mdays[m] + (m == 1 && leap(y))) { days -= mdays[m] + (m == 1 && leap(y)); m++; }
	rtc.reg[4] = (uint8_t)bcd((int)days + 1);
	rtc.reg[5] = (uint8_t)bcd(m + 1);
	rtc.reg[6] = (uint8_t)bcd(y - 2000);
}

static void rtc_set_from_regs(void)
{
	int y = 2000 + unbcd(rtc.reg[6]), m = unbcd(rtc.reg[5] & 0x1f), d = unbcd(rtc.reg[4] & 0x3f);
	int h = rtc.reg[2] & 0x40 ? (unbcd(rtc.reg[2] & 0x1f) % 12) + (rtc.reg[2] & 0x20 ? 12 : 0) : unbcd(rtc.reg[2] & 0x3f);
	long long days = 0;
	for (int yy = 2000; yy < y; yy++) days += leap(yy) ? 366 : 365;
	for (int mm = 0; mm < m - 1 && mm < 12; mm++) days += mdays[mm] + (mm == 1 && leap(y));
	days += d > 0 ? d - 1 : 0;
	double t = (double)(days * 86400 + h * 3600 + unbcd(rtc.reg[1] & 0x7f) * 60 + unbcd(rtc.reg[0] & 0x7f));
	rtc.offset = t - now_s();
}

static void rtc_hook(struct avr_irq_t *irq, uint32_t value, void *param)
{
	(void)irq; (void)param;
	avr_twi_msg_irq_t v;
	v.u.v = value;
	if ((v.u.twi.msg & (TWI_COND_STOP | TWI_COND_START)) && rtc.wrote_time) {
		rtc_set_from_regs();  /* the time written in this transfer starts counting now */
		rtc.wrote_time = 0;
	}
	if (v.u.twi.msg & TWI_COND_STOP)
		rtc.selected = 0;
	if (v.u.twi.msg & TWI_COND_START) {
		rtc.selected = 0;
		rtc.index = 0;
		if ((v.u.twi.addr >> 1) == 0x68) {
			rtc.selected = v.u.twi.addr;
			rtc_time_regs();  /* a read latches the time for the whole transfer, as the chip's buffer does */
			avr_raise_irq(rtc.irq + TWI_IRQ_INPUT, avr_twi_irq_msg(TWI_COND_ACK, rtc.selected, 1));
		}
	}
	if (!rtc.selected)
		return;
	if (v.u.twi.msg & TWI_COND_WRITE) {
		avr_raise_irq(rtc.irq + TWI_IRQ_INPUT, avr_twi_irq_msg(TWI_COND_ACK, rtc.selected, 1));
		if (rtc.index == 0)
			rtc.ptr = v.u.twi.data % 0x13;
		else {
			if (rtc.ptr < 0x07) {
				if (!rtc.wrote_time) rtc_time_regs();  /* a partial write keeps the other fields' current values */
				rtc.wrote_time = 1;
			}
			if (rtc.ptr < 0x11) rtc.reg[rtc.ptr] = v.u.twi.data;
			rtc.ptr = (rtc.ptr + 1) % 0x13;
		}
		rtc.index++;
	}
	if (v.u.twi.msg & TWI_COND_READ) {
		uint8_t data = rtc.reg[rtc.ptr];
		rtc.ptr = (rtc.ptr + 1) % 0x13;
		avr_raise_irq(rtc.irq + TWI_IRQ_INPUT, avr_twi_irq_msg(TWI_COND_READ, rtc.selected, data));
	}
}

static const char *rtc_irq_names[2] = {[TWI_IRQ_INPUT] = "8>ds3231.out", [TWI_IRQ_OUTPUT] = "32<ds3231.in"};

static void rtc_attach(double start)
{
	memset(&rtc, 0, sizeof rtc);
	rtc.on = 1;
	rtc.offset = start;
	rtc.reg[0x0e] = 0x1c;
	rtc.reg[0x11] = 25;
	rtc.irq = avr_alloc_irq(&avr->irq_pool, 0, 2, rtc_irq_names);
	avr_irq_register_notify(rtc.irq + TWI_IRQ_OUTPUT, rtc_hook, NULL);
	avr_connect_irq(rtc.irq + TWI_IRQ_INPUT, avr_io_getirq(avr, AVR_IOCTL_TWI_GETIRQ(0), TWI_IRQ_INPUT));
	avr_connect_irq(avr_io_getirq(avr, AVR_IOCTL_TWI_GETIRQ(0), TWI_IRQ_OUTPUT), rtc.irq + TWI_IRQ_OUTPUT);
}

int main(int argc, char **argv)
{
	if (argc < 7) {
		fprintf(stderr, "usage: %s firmware.elf mcu hz seconds script pins\n", argv[0]);
		return 2;
	}
	elf_firmware_t f = {{0}};
	if (elf_read_firmware(argv[1], &f) != 0) {
		fprintf(stderr, "cannot read %s\n", argv[1]);
		return 2;
	}
	strncpy(f.mmcu, argv[2], sizeof(f.mmcu) - 1);
	f.frequency = (uint32_t)atol(argv[3]);
	double seconds = atof(argv[4]);
	avr = avr_make_mcu_by_name(f.mmcu);
	if (!avr) {
		fprintf(stderr, "unknown mcu %s\n", f.mmcu);
		return 2;
	}
	avr_init(avr);
	avr_load_firmware(avr, &f);
	avr->frequency = f.frequency;
	avr->log = LOG_NONE;
	find_clock(argv[1]);

	FILE *sf = fopen(argv[5], "r");
	if (!sf) {
		fprintf(stderr, "cannot read script %s\n", argv[5]);
		return 2;
	}
	char buf[512];
	while (n_lines < MAX_LINES && fgets(buf, sizeof buf, sf)) {
		char *nl = strpbrk(buf, "\r\n");
		if (nl) *nl = 0;
		char *rest;
		double t = strtod(buf, &rest);
		if (rest == buf) continue;
		while (*rest == ' ' || *rest == '\t') rest++;
		line_t[n_lines] = t;
		line_s[n_lines++] = strdup(rest);
	}
	fclose(sf);

	char *spec = strdup(argv[6]);
	for (char *tok = strtok(spec, ","); tok && n_pins < MAX_PINS; tok = strtok(NULL, ",")) {
		char *eq = strchr(tok, '=');
		if (!eq || strlen(eq) < 3) continue;
		pin_t *p = &pins[n_pins++];
		*eq = 0;
		strncpy(p->name, tok, sizeof(p->name) - 1);
		p->port = eq[1];
		p->bit = atoi(eq + 2);
		p->rises = calloc(MAX_RISES, sizeof(double));
		avr_irq_t *irq = avr_io_getirq(avr, AVR_IOCTL_IOPORT_GETIRQ(p->port), p->bit);
		avr_irq_register_notify(irq, pin_hook, p);
	}

	if (argc > 7 && argv[7][0]) {
		char *aspec = strdup(argv[7]);
		char *save = NULL;
		for (char *tok = strtok_r(aspec, ";", &save); tok && n_axes < MAX_AXES; tok = strtok_r(NULL, ";", &save)) {
			axis_t *a = &axes[n_axes];
			char name[16] = {0}, sp[4] = {0}, dp[4] = {0}, ep[4] = {0};
			double spm = 0, start = 0, at = 0;
			int act = 0;
			int got = sscanf(tok, "%15[^:]:%3[^:]:%3[^:]:%lf:%lf:%3[^:]:%lf:%d", name, sp, dp, &spm, &start, ep, &at, &act);
			if (got < 5 || spm <= 0) {
				fprintf(stderr, "bad axis spec %s\n", tok);
				return 2;
			}
			n_axes++;
			strncpy(a->name, name, sizeof(a->name) - 1);
			a->step_port = sp[0]; a->step_bit = atoi(sp + 1);
			a->dir_port = dp[0]; a->dir_bit = atoi(dp + 1);
			a->steps_per_mm = spm; a->pos_mm = start; a->last_mm = start; a->last_dir = -1;
			avr_irq_register_notify(avr_io_getirq(avr, AVR_IOCTL_IOPORT_GETIRQ(a->step_port), a->step_bit), axis_step_hook, a);
			avr_irq_register_notify(avr_io_getirq(avr, AVR_IOCTL_IOPORT_GETIRQ(a->dir_port), a->dir_bit), axis_dir_hook, a);
			if (got >= 8) {
				a->has_end = 1; a->end_port = ep[0]; a->end_bit = atoi(ep + 1); a->end_at = at; a->end_active = act;
				a->end_irq = avr_io_getirq(avr, AVR_IOCTL_IOPORT_GETIRQ(a->end_port), a->end_bit);
				a->end_state = -1;
				endstop(a);
			}
			trace(a, 1);
		}
	}
	if (argc > 8 && argv[8][0]) {
		char *ispec = strdup(argv[8]);
		char *save = NULL;
		for (char *tok = strtok_r(ispec, ";", &save); tok && n_inputs < MAX_INPUTS; tok = strtok_r(NULL, ";", &save)) {
			input_t *in = &inputs[n_inputs++];
			char *colon = strchr(tok, ':');
			if (!colon) { fprintf(stderr, "bad input spec %s\n", tok); return 2; }
			*colon = 0;
			in->port = tok[0]; in->bit = atoi(tok + 1);
			in->irq = avr_io_getirq(avr, AVR_IOCTL_IOPORT_GETIRQ(in->port), in->bit);
			char *save2 = NULL;
			for (char *ev = strtok_r(colon + 1, "/", &save2); ev && in->n < MAX_EVENTS; ev = strtok_r(NULL, "/", &save2)) {
				double t; int v;
				if (sscanf(ev, "%lf=%d", &t, &v) == 2) { in->t[in->n] = t; in->v[in->n++] = v; }
			}
		}
		armed_drive = 1;
	}

	if (argc > 9 && argv[9][0]) {
		char *rspec = strdup(argv[9]);
		char *save = NULL;
		for (char *tok = strtok_r(rspec, ";", &save); tok && n_reacts < MAX_REACT; tok = strtok_r(NULL, ";", &save)) {
			react_t *r = &reacts[n_reacts];
			char in[4] = {0}, out[4] = {0}, vals[256] = {0};
			if (sscanf(tok, "%3[^<]<%3[^:]:%lf:%255s", in, out, &r->delay, vals) != 4) {
				fprintf(stderr, "bad reaction spec %s\n", tok);
				return 2;
			}
			n_reacts++;
			r->in_port = in[0]; r->in_bit = atoi(in + 1); r->out_port = out[0]; r->out_bit = atoi(out + 1);
			char *save2 = NULL;
			for (char *v = strtok_r(vals, "/", &save2); v && r->n < MAX_EVENTS; v = strtok_r(NULL, "/", &save2))
				r->v[r->n++] = atoi(v);
			r->in_irq = avr_io_getirq(avr, AVR_IOCTL_IOPORT_GETIRQ(r->in_port), r->in_bit);
			drive_pin(r->in_irq, 0);
			avr_irq_register_notify(avr_io_getirq(avr, AVR_IOCTL_IOPORT_GETIRQ(r->out_port), r->out_bit), react_hook, r);
		}
	}

	if (argc > 10 && argv[10][0]) {
		char *gspec = strdup(argv[10]);
		char *save = NULL;
		for (char *tok = strtok_r(gspec, ";", &save); tok && n_gates < MAX_GATES; tok = strtok_r(NULL, ";", &save)) {
			gate_t *g = &gates[n_gates];
			char in[4] = {0}, out[4] = {0}, evs[512] = {0};
			if (sscanf(tok, "%3[^&]&%3[^:]:%lf:%511s", in, out, &g->delay, evs) != 4) {
				fprintf(stderr, "bad gate spec %s\n", tok);
				return 2;
			}
			n_gates++;
			g->in_port = in[0]; g->in_bit = atoi(in + 1); g->out_port = out[0]; g->out_bit = atoi(out + 1);
			char *save2 = NULL;
			for (char *ev = strtok_r(evs, "/", &save2); ev && g->n < MAX_EVENTS; ev = strtok_r(NULL, "/", &save2)) {
				double t; int v;
				if (sscanf(ev, "%lf=%d", &t, &v) == 2) { g->t[g->n] = t; g->v[g->n++] = v; }
			}
			g->idx = -1;
			g->in_irq = avr_io_getirq(avr, AVR_IOCTL_IOPORT_GETIRQ(g->in_port), g->in_bit);
			drive_pin(g->in_irq, 0);
			avr_irq_register_notify(avr_io_getirq(avr, AVR_IOCTL_IOPORT_GETIRQ(g->out_port), g->out_bit), gate_out_hook, g);
		}
		armed_gate = 1;
	}
	if (n_axes)
		armed_rest = 1;
	avr->vcc = avr->avcc = avr->aref = 5000;
	if (argc > 11 && argv[11][0]) {
		char *pspec = strdup(argv[11]);
		char *parts[4] = {0};
		int np = 0;
		for (char *q = pspec; np < 4; np++) {
			parts[np] = q;
			char *bar = strchr(q, '|');
			if (!bar) { np++; break; }
			*bar = 0;
			q = bar + 1;
		}
		plant_dt = atof(parts[0] ? parts[0] : "0");
		if (np < 4 || plant_dt <= 0) {
			fprintf(stderr, "bad plant spec %s\n", argv[11]);
			return 2;
		}
		char *save = NULL;
		for (char *tok = strtok_r(parts[1], ",", &save); tok && n_plant_outs < MAX_PLANT; tok = strtok_r(NULL, ",", &save)) {
			plant_out_t *o = &plant_outs[n_plant_outs++];
			o->port = tok[0]; o->bit = atoi(tok + 1);
			for (const pwm_pin_t *w = PWM_PINS; w->mcu; w++)
				if (!strcmp(w->mcu, f.mmcu) && w->port == o->port && w->bit == o->bit) {
					o->tccra = w->tccra; o->chan = w->chan; o->wide = w->wide;
				}
			avr_irq_register_notify(avr_io_getirq(avr, AVR_IOCTL_IOPORT_GETIRQ(o->port), o->bit), plant_out_hook, o);
		}
		save = NULL;
		for (char *tok = strtok_r(parts[2], ",", &save); tok && n_plant_adcs < MAX_PLANT; tok = strtok_r(NULL, ",", &save)) {
			int ch = atoi(tok);
			plant_adcs[n_plant_adcs] = ch;
			plant_adc_irqs[n_plant_adcs++] = avr_io_getirq(avr, AVR_IOCTL_ADC_GETIRQ, ADC_IRQ_ADC0 + ch);
		}
		save = NULL;
		for (char *tok = strtok_r(parts[3], ",", &save); tok && n_plant_ins < MAX_PLANT; tok = strtok_r(NULL, ",", &save))
			plant_in_irqs[n_plant_ins++] = avr_io_getirq(avr, AVR_IOCTL_IOPORT_GETIRQ(tok[0]), atoi(tok + 1));
		if (!plant_exchange(0))
			plant_closed = 1;
		armed_plant = 1;
	}
	if (argc > 12 && argv[12][0]) {
		char *cspec = strdup(argv[12]);
		for (char *tok = strtok(cspec, ","); tok && n_cuts < MAX_CUTS; tok = strtok(NULL, ","))
			cut_t[n_cuts++] = atof(tok);
	}

	if (argc > 13 && argv[13][0])
		rtc_attach(atof(argv[13]));

	if (argc > 14 && argv[14][0] == '1') {
		avr_irq_t *at = avr_io_getirq(avr, AVR_IOCTL_USB_GETIRQ(), USB_IRQ_ATTACH);
		if (!at) {
			fprintf(stderr, "%s has no USB port of its own\n", f.mmcu);
			return 2;
		}
		usb.on = 1;
		usb.rep = calloc(MAX_REPORTS, sizeof(usb_report_t));
		avr_irq_register_notify(at, usb_attach_hook, NULL);
		avr_register_io_write(avr, 0xe8, usb_release, NULL);
	}
	uart_quiet();
	/* the 32U4's own UART is USART1; every other board here has USART0 */
	char port = avr_io_getirq(avr, AVR_IOCTL_UART_GETIRQ('0'), UART_IRQ_OUTPUT) ? '0' : '1';
	avr_irq_register_notify(avr_io_getirq(avr, AVR_IOCTL_UART_GETIRQ(port), UART_IRQ_OUTPUT), uart_hook, NULL);
	uart_in = avr_io_getirq(avr, AVR_IOCTL_UART_GETIRQ(port), UART_IRQ_INPUT);
	arm_timers();

	avr_cycle_count_t end = (avr_cycle_count_t)(seconds * avr->frequency);
	int state = cpu_Running;
	while (cycle_base + avr->cycle < end && now_s() < seconds && state != cpu_Done && state != cpu_Crashed && !plant_closed) {
		if (next_cut < n_cuts && cycle_base + avr->cycle >= (avr_cycle_count_t)(cut_t[next_cut] * avr->frequency)) {
			avr_cycle_count_t before = avr->cycle;
			next_cut++;
			avr_reset(avr);
			if (avr->cycle < before)
				cycle_base += before - avr->cycle;
			uart_quiet();
			arm_timers();
		}
		state = avr_run(avr);
	}

	uart_out[uart_len] = 0;
	printf("{\"seconds\": %.6f, \"skipped_s\": %.3f, \"clock\": %s, \"state\": %d, \"uart\": ", now_s(), warp,
	       millis_at && overflow_at ? "true" : "false", state);
	json_str(uart_out);
	printf(", \"uart_lines\": [");
	for (int i = 0; i < n_ulines; i++) {
		char *start = uart_out + uline_at[i], *nl = strpbrk(start, "\r\n");
		char keep = nl ? *nl : 0;
		if (nl) *nl = 0;
		printf("%s[%.5f, ", i ? "," : "", uline_t[i]);
		json_str(start);
		printf("]");
		if (nl) *nl = keep;
	}
	printf("]");
	if (usb.on)
		usb_json();
	printf(", \"pins\": {");
	for (int i = 0; i < n_pins; i++) {
		pin_t *p = &pins[i];
		printf("%s\"%s\": {\"rise_count\": %ld, \"rises_capped\": %s, \"rises\": [", i ? ", " : "", p->name,
		       p->rise_count, p->rise_count > p->n_rises ? "true" : "false");
		for (long k = 0; k < p->n_rises; k++)
			printf("%s%.7f", k ? "," : "", p->rises[k]);
		printf("], \"states\": [");
		for (long k = 0; k < p->n_states; k++)
			printf("%s[%.7f,%d]", k ? "," : "", p->states_t[k], p->states_v[k]);
		printf("], \"final\": %d}", p->level);
	}
	printf("}, \"axes\": {");
	for (int i = 0; i < n_axes; i++) {
		axis_t *a = &axes[i];
		trace(a, 1);
		printf("%s\"%s\": {\"steps\": %ld, \"final_mm\": %.5f, \"trace_capped\": %s, \"trace\": [", i ? ", " : "",
		       a->name, a->steps, a->pos_mm, a->n_trace >= MAX_TRACE ? "true" : "false");
		for (long k = 0; k < a->n_trace; k++)
			printf("%s[%.6f,%.4f]", k ? "," : "", a->trace_t[k], a->trace_mm[k]);
		printf("]}");
	}
	printf("}}\n");
	return 0;
}
