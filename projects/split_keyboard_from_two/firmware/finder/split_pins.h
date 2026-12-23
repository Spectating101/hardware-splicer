// The switch matrix, at the chip's pins. Every pin with a track on it rests on its pull-up; only one at a time is pulled low, so no two ever fight.
#pragma once
#include "split_core.h"
inline void rest(uint8_t pin) { pinMode(pin, INPUT_PULLUP); }
inline void pull(uint8_t pin) { digitalWrite(pin, LOW); pinMode(pin, OUTPUT); delayMicroseconds(5); }
inline void let_go(uint8_t pin) { rest(pin); delayMicroseconds(20); }   // long tracks take some microseconds to rise again
inline void rest_all(Table &wires) { for (uint8_t i = 0; i < ROWS * COLS; i++) if (at(wires, i).low != NONE) { rest(at(wires, i).low); rest(at(wires, i).read); } }
inline void read_keys(Table &wires, uint8_t raw[ROWS]) {
  memset(raw, 0, ROWS);
  for (uint8_t i = 0; i < ROWS * COLS; i++) {
    Wire w = at(wires, i); if (w.low == NONE) continue;
    pull(w.low); if (!digitalRead(w.read)) raw[i / COLS] |= 1 << i % COLS;
    let_go(w.low);
  }
}
