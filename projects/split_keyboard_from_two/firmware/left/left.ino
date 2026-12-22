// Left half: scans its own keys, listens to the right half, and is the USB keyboard. Pro Micro (ATmega32U4, 5 V).
#include <HID.h>
#include "split_core.h"
const uint8_t ROW[ROWS] = {2, 3, 4, 5, 6, 7}, COL[COLS] = {8, 9, 10, 14, 15, 16, A0, 255};  // the left half has 7 columns
static const uint8_t DESC[] PROGMEM = {0x05,1,0x09,6,0xA1,1,0x85,1, 0x05,7,0x19,0xE0,0x29,0xE7,0x15,0,0x25,1,0x75,1,0x95,8,0x81,2, 0x19,0,0x29,0x77,0x95,0x78,0x81,2, 0xC0};
Matrix m; Link far_half; Keys keys; uint8_t last[REPORT]; unsigned long at;
void setup() {
  static HIDSubDescriptor node(DESC, sizeof DESC); HID().AppendDescriptor(&node);
  for (uint8_t c = 0; c < COLS; c++) if (COL[c] != 255) pinMode(COL[c], INPUT_PULLUP);
  for (uint8_t r = 0; r < ROWS; r++) pinMode(ROW[r], INPUT);
  m.clear(); far_half.clear(); keys.clear(); Serial1.begin(115200); at = millis();
}
void loop() {
  while (Serial1.available()) far_half.byte(Serial1.read());
  unsigned long t = millis(); uint8_t ms = min(t - at, 20UL); if (!ms) return; at = t;
  uint8_t raw[ROWS];
  for (uint8_t r = 0; r < ROWS; r++) {
    pinMode(ROW[r], OUTPUT); digitalWrite(ROW[r], LOW); delayMicroseconds(5); raw[r] = 0;
    for (uint8_t c = 0; c < COLS; c++) if (COL[c] != 255 && !digitalRead(COL[c])) raw[r] |= 1 << c;
    pinMode(ROW[r], INPUT);
  }
  m.scan(raw, ms); far_half.tick(ms);
  uint8_t out[REPORT]; keys.report(m.now, far_half.rows, out);
  if (memcmp(out, last, REPORT) && HID().SendReport(1, out, REPORT) > 0) memcpy(last, out, REPORT);
}
