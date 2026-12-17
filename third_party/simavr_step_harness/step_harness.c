/*
 * step_harness: run AVR firmware in simavr, type serial commands at set times, and record step/dir/enable pins.
 *
 * Copyright (C) 2026 Hardware Splicer contributors.
 * This program is free software: you can redistribute it and/or modify it under the terms of the GNU General Public
 * License as published by the Free Software Foundation, either version 3 of the License, or (at your option) any later
 * version. It links simavr (GPL-3.0, https://github.com/buserror/simavr) and is a separate program from Hardware
 * Splicer, which only runs it as a subprocess.
 *
 * Usage: step_harness <firmware.elf> <mcu> <hz> <seconds> <script> <pins>
 *   script: text file, one "<time_s> <command line>" per line (the line is sent followed by '\n')
 *   pins:   comma list of name=PORTpin, e.g. step0=D2,step1=D3,dir0=D5,en=B0
 * Output (stdout, JSON): {"uart": "...", "pins": {name: {"rises": [t_s...] (capped), "rise_count": n,
 *                         "states": [[t_s, level]...] (capped)}}, "seconds": s}
 */
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include "sim_avr.h"
#include "sim_elf.h"
#include "sim_irq.h"
#include "sim_cycle_timers.h"
#include "avr_ioport.h"
#include "avr_uart.h"

#define MAX_PINS 16
#define MAX_RISES 200000
#define MAX_STATES 4000
#define MAX_LINES 256
#define MAX_UART 65536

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

static double now_s(void) { return (double)avr->cycle / (double)avr->frequency; }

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

static void uart_hook(struct avr_irq_t *irq, uint32_t value, void *param)
{
	if (uart_len < MAX_UART - 1)
		uart_out[uart_len++] = (char)value;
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

	uint32_t flags = 0;
	avr_ioctl(avr, AVR_IOCTL_UART_GET_FLAGS('0'), &flags);
	flags &= ~AVR_UART_FLAG_STDIO;
	avr_ioctl(avr, AVR_IOCTL_UART_SET_FLAGS('0'), &flags);
	avr_irq_register_notify(avr_io_getirq(avr, AVR_IOCTL_UART_GETIRQ('0'), UART_IRQ_OUTPUT), uart_hook, NULL);
	uart_in = avr_io_getirq(avr, AVR_IOCTL_UART_GETIRQ('0'), UART_IRQ_INPUT);
	avr_cycle_timer_register(avr, avr->frequency / 100, feed, NULL);

	avr_cycle_count_t end = (avr_cycle_count_t)(seconds * avr->frequency);
	int state = cpu_Running;
	while (avr->cycle < end && state != cpu_Done && state != cpu_Crashed)
		state = avr_run(avr);

	uart_out[uart_len] = 0;
	printf("{\"seconds\": %.6f, \"state\": %d, \"uart\": ", now_s(), state);
	json_str(uart_out);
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
	printf("}}\n");
	return 0;
}
