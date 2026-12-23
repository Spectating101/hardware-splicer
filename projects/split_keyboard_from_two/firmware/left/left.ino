// Left half: scans its own keys, listens to the right half, and is the USB keyboard. Pro Micro (ATmega32U4, 5 V).
#include <HID.h>
#include "split_pins.h"
#include "wires.h"
static_assert(HALF == 'L', "wires.h is the right half's table");
static_assert(pins_ok(WIRES, LEFT_CORD), "wires.h: a pin the board does not have, or pin 0, which is the cord's");
static_assert(pairs_ok(WIRES), "wires.h: two keys on the same two pins");
static const uint8_t DESC[] PROGMEM = {0x05,1,0x09,6,0xA1,1,0x85,1, 0x05,7,0x19,0xE0,0x29,0xE7,0x15,0,0x25,1,0x75,1,0x95,8,0x81,2, 0x19,0,0x29,0x77,0x95,0x78,0x81,2, 0xC0};
Matrix m; Link far_half; Keys keys; uint8_t last[REPORT]; unsigned long then;
void setup() {
  static HIDSubDescriptor node(DESC, sizeof DESC); HID().AppendDescriptor(&node);
  m.clear(); far_half.clear(); keys.clear();
  Serial1.begin(115200); UCSR1B &= ~_BV(TXEN1);   // it only listens: pin 1 is free for a track
  rest_all(WIRES); then = millis();
}
void loop() {
  while (Serial1.available()) far_half.byte(Serial1.read());
  unsigned long t = millis(); uint8_t ms = min(t - then, 20UL); if (!ms) return; then = t;
  uint8_t raw[ROWS]; read_keys(WIRES, raw);
  m.scan(raw, ms); far_half.tick(ms);
  uint8_t out[REPORT]; keys.report(m.now, far_half.rows, out);
  if (memcmp(out, last, REPORT) && HID().SendReport(1, out, REPORT) > 0) memcpy(last, out, REPORT);
}
