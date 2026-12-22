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
 *        [power_cuts] [rtc_start_s] [usb] [wiring] [links]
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
 *           each input pin (INS, comma list like C0,C1); the firmware reads them until the next tick. In INS, Y3 is the
 *           fourth key of the wiring (1: held down) and X0 the cable of group 0 (1: pulled out). The first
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
 *   wiring: ';' list of what stands between the chip's pins, in this order. Nodes are pins (D2), 595 outputs (q0.3: chip row 0, Q3),
 *           165 inputs (d1.7: chip row 1, D7), gnd and vcc; rows are numbered from 0 in the order given, o and i together.
 *             o:<cable>:<DATA>:<CLOCK>:<LATCH>:<chips>   a row of 74HC595, its first chip nearest this one
 *             i:<cable>:<DATA>:<CLOCK>:<LOAD>:<chips>    a row of 74HC165; its first chip's D7 comes out first
 *             k:<node>:<node>:<way>    a key that joins two nodes; way '>' has a diode that lets current go from the first to
 *                                      the second, '<' the other way, '-' no diode
 *             t:<node>:<0|1>           an input tied to gnd or vcc
 *             r:<node>:<0|1>           a resistor to gnd or vcc
 *   links:  ';' list of <fd>:<id>:<t|r>:<UART>:<RXPIN>:<cable>, one end of a wire that carries serial bytes to another board:
 *           fd an inherited socket whose other end the other board holds, id the same number at both ends, t sends or r
 *           receives, on UART 0-3 (with t, RXPIN is the send pin and only named).
 * Output (stdout, JSON): {"uart_lines": [[t_s, "line"]...], "uart": "...", "pins": {name: {"rises": [t_s...] (capped), "rise_count": n,
 *                         "states": [[t_s, level]...] (capped)}}, "seconds": s, "pins_used": ["D2"...] (every pin the
 *                         firmware made an output or gave a pull-up), "clashes": [[t_s, "B4", "B5"]...] (outputs that drove
 *                         against each other through closed keys), "wires": [{"wire", "sends", "bytes", "garbled"}...]}
 */
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <math.h>
#include <ctype.h>
#include "sim_avr.h"
#include "sim_elf.h"
#include <fcntl.h>
#include <unistd.h>
#include <gelf.h>
#include <stdint.h>
#include <sys/socket.h>
#include "sim_irq.h"
#include "sim_cycle_timers.h"
#include "avr_ioport.h"
#include "avr_uart.h"
#include "avr_adc.h"
#include "avr_twi.h"
#include "avr_usb.h"
#include "avr_spi.h"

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
#define MAX_INS 200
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
static avr_irq_t *plant_in_irqs[MAX_INS];
static char plant_in_kind[MAX_INS];    /* 0 a pin, 'Y' a key, 'X' a cable */
static int plant_in_no[MAX_INS];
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

/* Keys, shift registers and the wires between boards (argv[15]), resolved on every write to a port or direction register,
 * so a scan sees its keys within the instruction that strobes them.
 *
 * Every point of the circuit is a node: a pin of this chip, an output of a 74HC595, an input of a 74HC165, gnd or vcc. A key
 * joins two nodes while it is closed; a diode lets current through one way only. A node nothing drives reads low when current
 * can flow out of it to something held low, high when current can reach it from something held high, and otherwise follows a
 * pull-up or pull-down, its own or one it is joined to. With none of those it floats: it keeps its last level for some
 * milliseconds and then wanders, for stretches of 2 to 40 ms, long enough to get past a debounce as mains hum does. Two pins
 * that drive against each other through closed keys are reported. Wire capacitance and the diode's drop are not modelled. */
#define MAX_NODES 256
#define MAX_KEYS 160
#define MAX_CHIPS 8
#define MAX_CASCADE 4
#define MAX_CLASH 8
typedef struct {
	char kind, port;            /* 'p' pin of this chip, 'q' 595 output, 'd' 165 input, 'g' gnd, 'v' vcc */
	int bit, chip, pull;        /* pull: 0 none, 1 up, 2 down (a resistor) */
	int drive, weak, level;     /* drive and weak: -1 none, 0 or 1 */
	int floats, wire_only;      /* wire_only: a pin that goes to a shift register or another board and to no key */
	double flip;
	avr_irq_t *irq;
} node_t;
static node_t nodes[MAX_NODES];
static int n_nodes;
typedef struct { int a, b, to_b, to_a, closed; } key_t_;
static key_t_ keys[MAX_KEYS];
static int n_keys, n_closed, closed[MAX_KEYS];       /* closed: the keys down now */
typedef struct {
	int out;                    /* 1: 74HC595, 0: 74HC165 */
	int data, clock, latch;     /* pins of this chip */
	int bits, group;            /* bits = 8 for each chip in the row; group: which cable takes it away */
	int clock_was, latch_was, data_was;
	uint32_t shift, hold;
	int node[8 * MAX_CASCADE];
} chip_t;
static chip_t chips[MAX_CHIPS];
static int n_chips;
static int cable_cut[8];
static uint8_t ddr_now[26];
static uint8_t touched[26];         /* pins ever made an output, or given a pull-up */
static uint32_t noise_seed = 0x2545F491;
static struct { double t; int a, b; } clashes[MAX_CLASH];
static int n_clash;

static uint32_t noise(void)
{
	noise_seed ^= noise_seed << 13; noise_seed ^= noise_seed >> 17; noise_seed ^= noise_seed << 5;
	return noise_seed;
}

/* Data-space address of PINx; DDRx and PORTx follow it on every AVR HS runs. */
static int pin_reg(char port) { return port >= 'H' ? 0x100 + 3 * (port - 'H' - (port > 'I')) : 0x20 + 3 * (port - 'A'); }

static int node_find(const char *s)
{
	node_t n = {0};
	n.drive = n.weak = -1; n.level = 0; n.chip = -1;
	if (!strcmp(s, "gnd") || !strcmp(s, "vcc")) {
		n.kind = s[0]; n.drive = s[0] == 'v'; n.level = n.drive;
	} else if ((s[0] == 'q' || s[0] == 'd') && sscanf(s + 1, "%d.%d", &n.chip, &n.bit) == 2) {
		n.kind = s[0];
		if (n.chip < 0 || n.chip >= n_chips || chips[n.chip].out != (s[0] == 'q') || n.bit < 0 || n.bit >= chips[n.chip].bits) return -1;
	} else if (s[0] >= 'A' && s[0] <= 'L' && s[1] >= '0' && s[1] <= '7' && !s[2]) {
		n.kind = 'p'; n.port = s[0]; n.bit = s[1] - '0';
		n.irq = avr_io_getirq(avr, AVR_IOCTL_IOPORT_GETIRQ(n.port), n.bit);
		if (!n.irq) return -1;
	} else
		return -1;
	for (int i = 0; i < n_nodes; i++)
		if (nodes[i].kind == n.kind && nodes[i].port == n.port && nodes[i].bit == n.bit && nodes[i].chip == n.chip) return i;
	if (n_nodes >= MAX_NODES) return -1;
	nodes[n_nodes] = n;
	return n_nodes++;
}

/* What current can reach from a node through closed keys (out = 1), or what it can come from (out = 0): bit 0 something held
 * low, bit 1 something held high, bit 2 a pull-down, bit 3 a pull-up. */
static int reach(int from, int out, int *hit)
{
	static int queue[MAX_NODES];
	static unsigned mark[MAX_NODES], round_;
	int head = 0, tail = 0, seen = 0;
	round_++;
	mark[from] = round_; queue[tail++] = from;
	while (head < tail) {
		int at = queue[head++];
		for (int k = 0; k < n_closed; k++) {
			key_t_ *e = &keys[closed[k]];
			int next = e->a == at && (out ? e->to_b : e->to_a) ? e->b : e->b == at && (out ? e->to_a : e->to_b) ? e->a : -1;
			if (next < 0 || mark[next] == round_) continue;
			mark[next] = round_;
			node_t *n = &nodes[next];
			if (n->drive >= 0) {   /* what is driven passes nothing on */
				seen |= n->drive ? 2 : 1;
				if (hit && n->drive == 0) *hit = next;
				continue;
			}
			if (n->weak >= 0) seen |= n->weak ? 8 : 4;
			queue[tail++] = next;
		}
	}
	return seen;
}

static void drive_pin(avr_irq_t *irq, int level);

static void put_level(node_t *n)
{
	int at = pin_reg(n->port), bit = 1 << n->bit;
	if (((avr->data[at] >> n->bit) & 1) == n->level && (int)n->irq->value == n->level)
		return;
	drive_pin(n->irq, n->level);
	/* a direction change is announced before the register holds it, and simavr would then work the level out for an output */
	avr->data[at] = n->level ? avr->data[at] | bit : avr->data[at] & ~bit;
}

static int chip_there(const chip_t *c) { return !cable_cut[c->group]; }

static int in_position(int i) { return (i / 8) * 8 + 7 - i % 8; }   /* D7 of the first chip leaves first */

static void settle(void)
{
	double now = now_s();
	for (int i = 0; i < n_nodes; i++) {
		node_t *n = &nodes[i];
		if (n->kind == 'g' || n->kind == 'v') continue;
		n->weak = n->pull == 1 ? 1 : n->pull == 2 ? 0 : -1;
		n->drive = -1;
		if (n->kind == 'p') {
			int high = (avr->data[pin_reg(n->port) + 2] >> n->bit) & 1;
			if (ddr_now[n->port - 'A'] >> n->bit & 1) n->drive = high;
			else if (high) n->weak = 1;
		} else if (!chip_there(&chips[n->chip]))
			n->weak = -1;
		else if (n->kind == 'q')
			n->drive = (chips[n->chip].hold >> n->bit) & 1;
	}
	for (int i = 0; i < n_chips; i++) {     /* a 74HC165 drives the data pin with the bit that is next */
		node_t *n = &nodes[chips[i].data];
		if (!chips[i].out && chip_there(&chips[i]) && n->drive < 0) n->drive = chips[i].shift & 1;
	}
	for (int i = 0; i < n_nodes; i++) {
		node_t *n = &nodes[i];
		if (n->drive >= 0) {
			int low = -1;
			n->level = n->drive; n->floats = 0;
			if (n->drive && n_closed && (reach(i, 1, &low) & 1)) {
				int known = 0;
				for (int k = 0; k < n_clash; k++) known |= clashes[k].a == i && clashes[k].b == low;
				if (!known && n_clash < MAX_CLASH) { clashes[n_clash].t = now; clashes[n_clash].a = i; clashes[n_clash++].b = low; }
			}
			continue;
		}
		int down = n_closed ? reach(i, 1, NULL) : 0, up = n_closed ? reach(i, 0, NULL) : 0;
		int low = down & 1, high = up & 2;
		if (!low && !high) { low = n->weak == 0 || (down & 4); high = n->weak == 1 || (up & 8); }
		if (!low == !high) {
			if (!n->floats) { n->floats = 1; n->flip = now + 0.001 + (noise() % 20000) * 1e-6; }
			else if (now >= n->flip) { n->level = noise() >> 7 & 1; n->flip = now + 0.002 + (noise() % 38000) * 1e-6; }
		} else { n->floats = 0; n->level = high ? 1 : 0; }
	}
	for (int i = 0; i < n_nodes; i++)
		if (nodes[i].kind == 'p' && !(ddr_now[nodes[i].port - 'A'] >> nodes[i].bit & 1))
			put_level(&nodes[i]);
}

static int wire_level(int node, int was)
{
	node_t *n = &nodes[node];
	int high = (avr->data[pin_reg(n->port) + 2] >> n->bit) & 1;
	return ddr_now[n->port - 'A'] >> n->bit & 1 ? high : high ? 1 : was;
}

static uint32_t inputs_of(const chip_t *c)
{
	uint32_t v = 0;
	for (int i = 0; i < c->bits; i++)
		if (nodes[c->node[i]].level) v |= 1u << in_position(i);
	return v;
}

static void clock_chip(chip_t *c, int data)
{
	if (c->out) c->shift = c->shift << 1 | (data ? 1 : 0);
	else if (c->latch_was) c->shift >>= 1;   /* the serial input of the last chip is tied low; while loading, a clock does nothing */
}

static int keys_moved = 1;              /* a key or a cable changed since the circuit was last worked out */
static void press(int key, int down)
{
	if (key < 0 || key >= n_keys || keys[key].closed == down) return;
	keys[key].closed = down;
	keys_moved = 1;
}

/* Whether anything that holds a key's end changed; clocking a shift register along does not. */
static int moved(void)
{
	static uint32_t was;
	uint32_t is = 2166136261u;
	for (int i = 0; i < n_nodes; i++) {
		node_t *n = &nodes[i];
		if (n->kind == 'p' && !n->wire_only) is = (is ^ ((avr->data[pin_reg(n->port) + 2] >> n->bit & 1) | (ddr_now[n->port - 'A'] >> n->bit & 1) << 1)) * 16777619u;
	}
	for (int i = 0; i < n_chips; i++) if (chips[i].out) is = (is ^ chips[i].hold) * 16777619u;
	int yes = is != was || keys_moved;
	was = is;
	if (keys_moved) {
		n_closed = keys_moved = 0;
		for (int k = 0; k < n_keys; k++) if (keys[k].closed) closed[n_closed++] = k;
	}
	return yes;
}

static void net_step(void)
{
	if (!n_nodes) return;
	for (int i = 0; i < n_chips; i++) {
		chip_t *c = &chips[i];
		int data = wire_level(c->data, c->data_was), clock = wire_level(c->clock, c->clock_was), latch = wire_level(c->latch, c->latch_was);
		if (chip_there(c)) {
			if (c->out && latch && !c->latch_was) c->hold = c->shift;
			if (clock && !c->clock_was) clock_chip(c, c->data_was);   /* data that changes with the clock is too late */
		}
		c->data_was = data; c->clock_was = clock; c->latch_was = latch;
	}
	int all = moved(), again = 0;
	if (all) settle();
	for (int i = 0; i < n_chips; i++)
		if (!chips[i].out && !chips[i].latch_was && chip_there(&chips[i])) {   /* SH/LD low: the inputs go straight in */
			uint32_t v = inputs_of(&chips[i]);
			if (v != chips[i].shift) { chips[i].shift = v; again = 1; }
		}
	if (all && again) settle();
	else if (!all)
		for (int i = 0; i < n_chips; i++) {     /* only the bit a 74HC165 holds out may have changed */
			node_t *n = &nodes[chips[i].data];
			if (chips[i].out || !chip_there(&chips[i]) || ddr_now[n->port - 'A'] >> n->bit & 1) continue;
			n->drive = n->level = chips[i].shift & 1;
			put_level(n);
		}
}

static void port_hook(struct avr_irq_t *irq, uint32_t value, void *param)
{
	int p = (int)(intptr_t)param;
	touched[p] |= value;            /* an output's level, or a pull-up: either way the firmware uses the pin */
	net_step();
}

static void ddr_hook(struct avr_irq_t *irq, uint32_t value, void *param)
{
	int p = (int)(intptr_t)param;
	ddr_now[p] = value;
	touched[p] |= value;
	net_step();
}

/* The SPI port moves its pins without writing the port. A byte is eight clocks on any row wired to SCK. */
static uint8_t spi_byte(uint8_t value)
{
	int uno = !avr_io_getirq(avr, AVR_IOCTL_IOPORT_GETIRQ('E'), 0);
	int sck = uno ? 5 : 1, mosi = uno ? 3 : 2, miso = uno ? 4 : 3;
	uint8_t spcr = avr->data[0x4c], got = 0;
	int lsb = spcr >> 5 & 1, mode = spcr >> 2 & 3, late = mode == 1 || mode == 2;   /* modes in which data moves on the rising edge */
	static int mosi_was;
	for (int k = 0; k < 8; k++) {
		int bit = value >> (lsb ? k : 7 - k) & 1, in = 0, wired = 0;
		for (int pass = 0; pass < 2; pass++) {
			if (pass == (mode == 1)) {
				for (int i = 0; i < n_chips; i++) {
					node_t *d = &nodes[chips[i].data];
					if (!chips[i].out && chip_there(&chips[i]) && d->port == 'B' && d->bit == miso) { in = chips[i].shift & 1; wired = 1; }
				}
				if (!wired) in = avr->data[pin_reg('B')] >> miso & 1;
			}
			if (pass == 0)
				for (int i = 0; i < n_chips; i++) {
					node_t *c = &nodes[chips[i].clock], *d = &nodes[chips[i].data];
					if (c->port != 'B' || c->bit != sck || !chip_there(&chips[i])) continue;
					clock_chip(&chips[i], !chips[i].out || (d->port == 'B' && d->bit == mosi) ? (late ? mosi_was : bit) : chips[i].data_was);
				}
		}
		mosi_was = bit;
		if (in) got |= 1 << (lsb ? k : 7 - k);
	}
	return got;
}

static void spi_hook(struct avr_irq_t *irq, uint32_t value, void *param)
{
	uint8_t got = spi_byte(value);
	net_step();
	avr_raise_irq(avr_io_getirq(avr, AVR_IOCTL_SPI_GETIRQ('0'), SPI_IRQ_INPUT), got);
}

/* simavr's ATmega32U4 has no SPI port, and firmware would wait for it for ever: this answers a byte written to it. */
static void spdr_write(struct avr_t *av, avr_io_addr_t addr, uint8_t v, void *param)
{
	if (avr->data[0x4c] & 0x40) { avr->data[addr] = spi_byte(v); avr->data[0x4d] |= 0x80; }
	net_step();
}

static avr_cycle_count_t net_tick(struct avr_t *av, avr_cycle_count_t when, void *param)
{
	settle();       /* floating inputs wander while the firmware only waits */
	return when + av->frequency / 2000;
}

static void net_watch(void)
{
	for (int p = 0; p < 26; p++) {
		avr_irq_t *base = avr_io_getirq(avr, AVR_IOCTL_IOPORT_GETIRQ('A' + p), 0);
		if (!base) continue;
		avr_irq_register_notify(base + IOPORT_IRQ_REG_PORT, port_hook, (void *)(intptr_t)p);
		avr_irq_register_notify(base + IOPORT_IRQ_DIRECTION_ALL, ddr_hook, (void *)(intptr_t)p);
	}
}

/* After a reset the registers are clear again, and the next write must be seen even when it writes what was there before. */
static void net_reset(void)
{
	memset(ddr_now, 0, sizeof ddr_now);
	for (int p = 0; p < 26; p++) {
		avr_irq_t *base = avr_io_getirq(avr, AVR_IOCTL_IOPORT_GETIRQ('A' + p), 0);
		if (!base) continue;
		base[IOPORT_IRQ_REG_PORT].flags |= IRQ_FLAG_INIT;
		base[IOPORT_IRQ_DIRECTION_ALL].flags |= IRQ_FLAG_INIT;
	}
	net_step();
}

static int net_parse(const char *text)
{
	char *spec = strdup(text), *save = NULL;
	int any_spi = 0;
	for (char *tok = strtok_r(spec, ";", &save); tok; tok = strtok_r(NULL, ";", &save)) {
		char a[12] = {0}, b[12] = {0}, c[12] = {0}, dir = 0;
		int n = 0, g = 0, level = 0;
		if ((tok[0] == 'o' || tok[0] == 'i') && sscanf(tok + 1, ":%d:%11[^:]:%11[^:]:%11[^:]:%d", &g, a, b, c, &n) == 5) {
			if (n_chips >= MAX_CHIPS || n < 1 || n > MAX_CASCADE || g < 0 || g > 7) goto bad;
			chip_t *h = &chips[n_chips];
			h->out = tok[0] == 'o'; h->bits = 8 * n; h->group = g;
			h->data = node_find(a); h->clock = node_find(b); h->latch = node_find(c);
			if (h->data < 0 || h->clock < 0 || h->latch < 0) goto bad;
			h->shift = h->hold = noise();       /* what a register holds at power-on is anyone's guess */
			int k = n_chips++;
			for (int i = 0; i < h->bits; i++) {
				char name[16];
				snprintf(name, sizeof name, "%c%d.%d", h->out ? 'q' : 'd', k, i);
				if ((h->node[i] = node_find(name)) < 0) goto bad;
			}
			any_spi = 1;
		} else if (sscanf(tok, "r:%11[^:]:%d", a, &level) == 2) {
			int at = node_find(a);
			if (at < 0) goto bad;
			nodes[at].pull = level ? 1 : 2;
		} else if (sscanf(tok, "k:%11[^:]:%11[^:]:%c", a, b, &dir) == 3) {
			if (n_keys >= MAX_KEYS) goto bad;
			key_t_ *e = &keys[n_keys];
			e->a = node_find(a); e->b = node_find(b);
			if (e->a < 0 || e->b < 0 || e->a == e->b) goto bad;
			e->to_b = dir != '<'; e->to_a = dir != '>'; e->closed = 0;
			n_keys++;
		} else if (sscanf(tok, "t:%11[^:]:%d", a, &level) == 2) {      /* an input tied to a supply: a key that never opens */
			if (n_keys >= MAX_KEYS) goto bad;
			key_t_ *e = &keys[n_keys];
			e->a = node_find(a); e->b = node_find(level ? "vcc" : "gnd");
			if (e->a < 0 || e->b < 0) goto bad;
			e->to_a = e->to_b = e->closed = 1;
			n_keys++;
		} else
			goto bad;
		continue;
bad:
		fprintf(stderr, "bad wiring spec %s\n", tok);
		return 0;
	}
	for (int i = 0; i < n_nodes; i++) {
		nodes[i].wire_only = 1;
		for (int k = 0; k < n_keys; k++) if (keys[k].a == i || keys[k].b == i) nodes[i].wire_only = 0;
	}
	if (any_spi) {
		avr_irq_t *spi = avr_io_getirq(avr, AVR_IOCTL_SPI_GETIRQ('0'), SPI_IRQ_OUTPUT);
		if (spi) avr_irq_register_notify(spi, spi_hook, NULL);
		else avr_register_io_write(avr, 0x4e, spdr_write, NULL);
	}
	return 1;
}

static void node_name(int i, char *out, size_t n)
{
	node_t *d = &nodes[i];
	if (d->kind == 'p') snprintf(out, n, "%c%d", d->port, d->bit);
	else if (d->kind == 'g' || d->kind == 'v') snprintf(out, n, "%s", d->kind == 'g' ? "gnd" : "vcc");
	else snprintf(out, n, "%c%d.%d", d->kind, d->chip, d->bit);
}

static void net_json(void)
{
	printf(", \"pins_used\": [");
	int first = 1;
	for (int p = 0; p < 26; p++)
		for (int b = 0; b < 8; b++)
			if (touched[p] >> b & 1) { printf("%s\"%c%d\"", first ? "" : ", ", 'A' + p, b); first = 0; }
	printf("], \"clashes\": [");
	for (int i = 0; i < n_clash; i++) {
		char a[16], b[16];
		node_name(clashes[i].a, a, sizeof a); node_name(clashes[i].b, b, sizeof b);
		printf("%s[%.5f, \"%s\", \"%s\"]", i ? ", " : "", clashes[i].t, a, b);
	}
	printf("]");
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
			if (plant_in_kind[i] == 'Y') press(plant_in_no[i], v ? 1 : 0);
			else if (plant_in_kind[i] == 'X') { keys_moved |= cable_cut[plant_in_no[i]] != (v ? 1 : 0); cable_cut[plant_in_no[i]] = v ? 1 : 0; }
			else drive_pin(plant_in_irqs[i], v ? 1 : 0);
		}
		net_step();
		char *more = strchr(semi + 1, ';');
		skip_s = more ? strtod(more + 1, NULL) : 0;
		more = more ? strchr(more + 1, ';') : NULL;
		next_s = more ? strtod(more + 1, NULL) : 0;
		if (!(next_s >= 0.0002 && next_s < plant_dt)) next_s = 0;
		if (!millis_at || !overflow_at || !(skip_s > 0)) skip_s = 0;
	}
	return 1;
}

static int plant_closed, armed_plant;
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
static int armed_drive, armed_gate, armed_rest;

/* Wires that carry serial bytes to another board (argv[16]). Each board of a machine is a process of its own; two that are
 * wired together hold the ends of one socket and trade, every LINK_S of simulated time, the bytes finished since the last
 * trade, each with the moment it was complete. Neither goes on without the other's, so a byte arrives at most LINK_S late and
 * a run is the same every time. LINK_S is less than one byte at 115200 baud. The plant is asked at a trade, by count, so that
 * two boards never wait for each other in turn.
 *
 * A byte sent at another speed or format than the receiver is set to arrives garbled. When the cable is out the byte under way
 * is garbled, nothing more arrives, and a receive pin without a pull-up, its own or a resistor, picks up noise and passes it on
 * as bytes. The receiver's buffer is simavr's 64 bytes, not the chip's two: bytes lost to slow firmware are not shown. */
#define LINK_S 80e-6
#define MAX_PEERS 4
#define MAX_WIRES 8
#define MAX_FLIGHT 256
typedef struct { uint8_t wire, byte, format; float bit_s; double done; } sent_t;
typedef struct { int fd, n, open; sent_t out[MAX_FLIGHT]; } peer_t;
typedef struct {
	int peer, id, sends, uart, node, group;   /* uart: '0'.., node: the receive pin */
	double busy;                               /* when the byte being sent is complete */
	long bytes, garbled;
	int n; sent_t in[MAX_FLIGHT];
	avr_irq_t *irq;
	int was_cut;
} wire_t;
static peer_t peers[MAX_PEERS];
static wire_t wires[MAX_WIRES];
static int n_peers, n_wires;
static long link_n, plant_due;

static int uart_reg(int uart) { return uart == '3' ? 0x130 : 0xc0 + 8 * (uart - '0'); }   /* UCSRnA; B, C, UBRRL and UBRRH follow */

static void uart_setting(int uart, double *bit_s, int *format, int *bits)
{
	int a = uart_reg(uart), ubrr = avr->data[a + 4] | (avr->data[a + 5] & 15) << 8;
	*bit_s = (avr->data[a] & 2 ? 8.0 : 16.0) * (ubrr + 1) / avr->frequency;
	*format = avr->data[a + 2] & 0x3e;
	*bits = 1 + 5 + (avr->data[a + 2] >> 1 & 3) + (avr->data[a + 2] >> 5 & 1) + 1 + (avr->data[a + 2] >> 3 & 1);
}

static void wire_out_hook(struct avr_irq_t *irq, uint32_t value, void *param)
{
	wire_t *w = param;
	peer_t *p = &peers[w->peer];
	double bit_s, now = now_s() - warp;
	int format, bits;
	uart_setting(w->uart, &bit_s, &format, &bits);
	w->busy = (w->busy > now ? w->busy : now) + bits * bit_s;
	w->bytes++;
	if (p->n < MAX_FLIGHT)
		p->out[p->n++] = (sent_t){ .wire = w->id, .byte = value, .format = format, .bit_s = bit_s, .done = w->busy - link_n * LINK_S };
}

static avr_cycle_count_t wire_in(struct avr_t *av, avr_cycle_count_t when, void *param)
{
	wire_t *w = param;
	double now = now_s() - warp;
	if (w->n && w->in[0].done <= now + 1e-9) {
		sent_t s = w->in[0];
		double bit_s;
		int format, bits, bad = cable_cut[w->group];
		uart_setting(w->uart, &bit_s, &format, &bits);
		if (fabs(bit_s - s.bit_s) > 0.04 * s.bit_s || format != s.format) bad = 1;
		w->bytes++; w->garbled += bad;
		memmove(w->in, w->in + 1, sizeof w->in[0] * --w->n);
		avr_raise_irq(w->irq, bad ? noise() & 0xff : s.byte);
	}
	if (cable_cut[w->group]) {
		if (!w->was_cut) { w->was_cut = 1; if (w->n > 1) w->n = 1; }
		node_t *r = &nodes[w->node];
		int held = r->pull || (avr->data[pin_reg(r->port) + 2] >> r->bit & 1);
		if (!w->n && !held) { avr_raise_irq(w->irq, noise() & 0xff); w->garbled++; return when + av->frequency / 1000 * (1 + noise() % 4); }
	}
	else w->was_cut = 0;
	double next = w->n ? w->in[0].done - now : LINK_S;
	return when + 1 + (avr_cycle_count_t)((next > LINK_S ? LINK_S : next > 0 ? next : 0) * av->frequency);
}

static int whole(int fd, void *buf, size_t n, int out)
{
	for (size_t at = 0; at < n;) {
		ssize_t k = out ? send(fd, (char *)buf + at, n - at, MSG_NOSIGNAL) : recv(fd, (char *)buf + at, n - at, 0);
		if (k <= 0) return 0;
		at += k;
	}
	return 1;
}

static void trade(void)
{
	int32_t n;
	for (int i = 0; i < n_peers; i++) {
		peer_t *p = &peers[i];
		n = p->n;
		if (p->open && !(whole(p->fd, &n, sizeof n, 1) && whole(p->fd, p->out, n * sizeof(sent_t), 1))) p->open = 0;
		p->n = 0;
	}
	for (int i = 0; i < n_peers; i++) {
		peer_t *p = &peers[i];
		sent_t got[MAX_FLIGHT];
		if (!p->open) continue;             /* the other board's run is over: its line stays quiet */
		if (!whole(p->fd, &n, sizeof n, 0) || n < 0 || n > MAX_FLIGHT || !whole(p->fd, got, n * sizeof(sent_t), 0)) { p->open = 0; continue; }
		for (int k = 0; k < n; k++)
			for (int j = 0; j < n_wires; j++)
				if (wires[j].peer == i && !wires[j].sends && wires[j].id == got[k].wire && !cable_cut[wires[j].group] && wires[j].n < MAX_FLIGHT) {
					double in = (got[k].done += (link_n - 1) * LINK_S) - (now_s() - warp);
					if (!wires[j].n) avr_cycle_timer_register(avr, 1 + (avr_cycle_count_t)((in > 0 ? in : 0) * avr->frequency), wire_in, &wires[j]);
					wires[j].in[wires[j].n++] = got[k];
				}
	}
}

static int link_parse(const char *text)
{
	char *spec = strdup(text), *save = NULL;
	for (char *tok = strtok_r(spec, ";", &save); tok; tok = strtok_r(NULL, ";", &save)) {
		int fd, id, group;
		char way, uart, pin[8] = {0};
		if (sscanf(tok, "%d:%d:%c:%c:%7[^:]:%d", &fd, &id, &way, &uart, pin, &group) != 6 || n_wires >= MAX_WIRES || group < 0 || group > 7) goto bad;
		int p = 0;
		while (p < n_peers && peers[p].fd != fd) p++;
		if (p == n_peers) {
			if (n_peers >= MAX_PEERS) goto bad;
			peers[n_peers++] = (peer_t){ .fd = fd, .open = 1 };
		}
		wire_t *w = &wires[n_wires];
		*w = (wire_t){ .peer = p, .id = id, .sends = way == 't', .uart = uart, .group = group };
		w->irq = avr_io_getirq(avr, AVR_IOCTL_UART_GETIRQ(uart), way == 't' ? UART_IRQ_OUTPUT : UART_IRQ_INPUT);
		if (!w->irq || (w->node = node_find(pin)) < 0) goto bad;
		if (w->sends) avr_irq_register_notify(w->irq, wire_out_hook, w);
		n_wires++;
		continue;
bad:
		fprintf(stderr, "bad link spec %s\n", tok);
		return 0;
	}
	return 1;
}

static int wired_uart(int uart)
{
	for (int i = 0; i < n_wires; i++) if (wires[i].uart == uart) return 1;
	return 0;
}

static avr_cycle_count_t link_tick(struct avr_t *av, avr_cycle_count_t when, void *param)
{
	int due = armed_plant && link_n + 1 >= plant_due;
	if (due && skip_s > 0 && !av->sreg[S_I])
		return when + 40;       /* as in plant_tick: only between the firmware's own uses of its clock */
	link_n++;
	trade();
	if (due) {
		if (skip_s > 0) { jump(skip_s); skip_s = 0; }
		if (!plant_exchange(plant_dt)) { plant_closed = 1; return 0; }
		plant_due = link_n + (long)ceil((next_s > 0 ? next_s : plant_dt) / LINK_S - 1e-6);
	}
	return when + (avr_cycle_count_t)(LINK_S * av->frequency + 0.5);
}

static void link_json(void)
{
	printf(", \"wires\": [");
	for (int i = 0; i < n_wires; i++)
		printf("%s{\"wire\": %d, \"sends\": %s, \"bytes\": %ld, \"garbled\": %ld}", i ? ", " : "", wires[i].id, wires[i].sends ? "true" : "false", wires[i].bytes, wires[i].garbled);
	printf("]");
}

static void arm_timers(void)
{
	if (armed_drive) avr_cycle_timer_register(avr, 1, drive_inputs, NULL);
	if (armed_gate) avr_cycle_timer_register(avr, 1, gate_tick, NULL);
	if (armed_rest) avr_cycle_timer_register(avr, 1, rest_tick, NULL);
	if (n_nodes) avr_cycle_timer_register(avr, avr->frequency / 2000, net_tick, NULL);
	for (int i = 0; i < n_wires; i++)
		if (!wires[i].sends) avr_cycle_timer_register(avr, avr->frequency / 2000, wire_in, &wires[i]);
	if (n_wires) avr_cycle_timer_register(avr, (avr_cycle_count_t)(LINK_S * avr->frequency + 0.5), link_tick, NULL);
	else if (armed_plant) avr_cycle_timer_register(avr, (avr_cycle_count_t)(plant_dt * avr->frequency), plant_tick, NULL);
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
	net_watch();
	if ((argc > 15 && !net_parse(argv[15])) || (argc > 16 && !link_parse(argv[16]))) return 2;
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
		for (char *tok = strtok_r(parts[3], ",", &save); tok && n_plant_ins < MAX_INS; tok = strtok_r(NULL, ",", &save)) {
			int no = atoi(tok + 1);
			if ((tok[0] == 'Y' && isdigit((unsigned char)tok[1]) && n_keys && no >= n_keys) || (tok[0] == 'X' && (no < 0 || no > 7))) { fprintf(stderr, "no such key or cable: %s\n", tok); return 2; }
			plant_in_kind[n_plant_ins] = tok[0] == 'X' || (tok[0] == 'Y' && n_keys) ? tok[0] : 0;
			plant_in_no[n_plant_ins] = no;
			plant_in_irqs[n_plant_ins] = plant_in_kind[n_plant_ins] ? NULL : avr_io_getirq(avr, AVR_IOCTL_IOPORT_GETIRQ(tok[0]), no);
			n_plant_ins++;
		}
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
	if (!wired_uart(port)) avr_irq_register_notify(avr_io_getirq(avr, AVR_IOCTL_UART_GETIRQ(port), UART_IRQ_OUTPUT), uart_hook, NULL);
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
			net_reset();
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
	net_json();
	link_json();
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
