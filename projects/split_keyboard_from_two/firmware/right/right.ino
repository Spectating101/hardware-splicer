// Right half: scans its keys and sends their whole state every few milliseconds. Pro Micro (ATmega32U4, 5 V), fed through the cable.
#include "split_core.h"
const uint8_t ROW[ROWS] = {2, 3, 4, 5, 6, 7}, COL[COLS] = {8, 9, 10, 14, 15, 16, A0, A1};
Matrix m; uint8_t seq; unsigned long at, sent;
void setup() {
  for (uint8_t c = 0; c < COLS; c++) pinMode(COL[c], INPUT_PULLUP);
  for (uint8_t r = 0; r < ROWS; r++) pinMode(ROW[r], INPUT);
  m.clear(); Serial1.begin(115200); at = sent = millis();
}
void loop() {
  unsigned long t = millis(); uint8_t ms = min(t - at, 20UL); if (!ms) return; at = t;
  uint8_t raw[ROWS];
  for (uint8_t r = 0; r < ROWS; r++) {
    pinMode(ROW[r], OUTPUT); digitalWrite(ROW[r], LOW); delayMicroseconds(5); raw[r] = 0;
    for (uint8_t c = 0; c < COLS; c++) if (!digitalRead(COL[c])) raw[r] |= 1 << c;
    pinMode(ROW[r], INPUT);
  }
  m.scan(raw, ms);
  if (t - sent >= SEND_MS) { sent = t; uint8_t f[FRAME]; pack(f, seq++, m.now); Serial1.write(f, FRAME); }
}
