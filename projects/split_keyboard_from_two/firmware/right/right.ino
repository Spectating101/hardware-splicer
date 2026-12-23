// Right half: scans its keys and sends their whole state every few milliseconds. Pro Micro (ATmega32U4, 5 V), fed through the cable.
#include "split_pins.h"
#include "wires.h"
static_assert(HALF == 'R', "wires.h is the left half's table");
static_assert(pins_ok(WIRES, RIGHT_CORD), "wires.h: a pin the board does not have, or pin 1, which is the cord's");
static_assert(pairs_ok(WIRES), "wires.h: two keys on the same two pins");
Matrix m; uint8_t seq; unsigned long then, sent;
void setup() {
  m.clear();
  Serial1.begin(115200); UCSR1B &= ~(_BV(RXEN1) | _BV(RXCIE1));   // it only talks: pin 0 is free for a track
  rest_all(WIRES); then = sent = millis();
}
void loop() {
  unsigned long t = millis(); uint8_t ms = min(t - then, 20UL); if (!ms) return; then = t;
  uint8_t raw[ROWS]; read_keys(WIRES, raw);
  m.scan(raw, ms);
  if (t - sent >= SEND_MS) { sent = t; uint8_t f[FRAME]; pack(f, seq++, m.now); Serial1.write(f, FRAME); }
}
