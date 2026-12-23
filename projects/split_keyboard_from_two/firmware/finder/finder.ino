// Finds how a keyboard's switches are wired. Pro Micro (ATmega32U4, 5 V), by itself on USB: solder a wire from each track to any free pin, in any
// order, open the serial monitor and press the keys it asks for. At the end it prints the table for the keyboard's own sketch. See BUILD.md.
#include <EEPROM.h>
#include "finder_core.h"
Finder finder; unsigned long then;
void setup() {
  for (uint8_t i = 0; i < N_PINS; i++) rest(PINS[i]);
  Serial.begin(115200); while (!Serial) {}   // wait for the serial monitor, so that nothing it says is missed
  finder.begin(); then = millis();
}
void loop() {
  while (Serial.available()) finder.typed(Serial.read());
  unsigned long t = millis(); if (t == then) return;
  finder.step(min(t - then, 20UL)); then = t;
}
