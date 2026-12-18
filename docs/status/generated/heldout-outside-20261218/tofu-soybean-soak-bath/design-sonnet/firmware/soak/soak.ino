// Soybean soak bath, Arduino Uno. Holds 48 C, tops off fresh water, latches on faults.
// A latched fault clears only by unplugging the machine.
#include <avr/wdt.h>

const uint8_t PIN_LOW = 2;    // HIGH = water at/below low float (float contact open, or wire broken)
const uint8_t PIN_HIGH = 3;   // HIGH = water at/above high float (float contact open, or wire broken)
const uint8_t PIN_HEATER = 5; // heater SSR input (returns to GND through the low float contact)
const uint8_t PIN_FILL = 6;   // fill valve relay module
const uint8_t PIN_ALARM = 7;  // alarm: HIGH sounds the active buzzer
const uint8_t PIN_TEMP = A0;  // LM35 x4: 40 mV per C

const float SETPOINT = 48.0;
const float FILL_OFF_BELOW = 47.2;
const float FILL_ON_ABOVE = 47.6;
const unsigned long TICK_MS = 100;
const unsigned long WINDOW_MS = 2000;      // heater time-proportioning window
const unsigned long PROBE_LOCK_MS = 3500;  // bad probe this long = lockout
const unsigned long NOHEAT_MS = 45000;     // full power, no fill, no rise = dead heater
const float NOHEAT_RISE_C = 0.15;
const unsigned long FILL_DWELL_MS = 4000;  // spares the relay

bool lockAll = false;
bool lockFill = false;
bool fillOn = false;
float lastGood = -1;
float integ = 0;
float duty = 0;
unsigned long tickAt = 0, windowAt = 0, fillChangedAt = 0;
unsigned long badSince = 0, noHeatSince = 0, hotSince = 0;
float noHeatStart = 0;
bool badActive = false, noHeatActive = false, hotActive = false;
uint8_t lowCount = 0, highCount = 0;

float readTemp() {
  unsigned long sum = 0;
  for (uint8_t i = 0; i < 16; i++) sum += analogRead(PIN_TEMP);
  float volts = (sum / 16.0) * 5.0 / 1023.0;
  return volts / 0.040;
}

void setFill(bool on, unsigned long now) {
  if (on == fillOn) return;
  if (on && now - fillChangedAt < FILL_DWELL_MS) return;  // off is always immediate
  fillOn = on;
  fillChangedAt = now;
  digitalWrite(PIN_FILL, on ? HIGH : LOW);
}

void setup() {
  digitalWrite(PIN_HEATER, LOW);
  digitalWrite(PIN_FILL, LOW);
  digitalWrite(PIN_ALARM, LOW);
  pinMode(PIN_HEATER, OUTPUT);
  pinMode(PIN_FILL, OUTPUT);
  pinMode(PIN_ALARM, OUTPUT);
  pinMode(PIN_LOW, INPUT);   // external 4.7k pull-up
  pinMode(PIN_HIGH, INPUT);  // external 10k pull-up
  Serial.begin(115200);
  wdt_enable(WDTO_2S);
}

void loop() {
  wdt_reset();
  unsigned long now = millis();

  // heater output, time-proportioned
  if (now - windowAt >= WINDOW_MS) windowAt = now;
  bool heat = !lockAll && !badActive && (now - windowAt) < (unsigned long)(duty * WINDOW_MS);
  if (digitalRead(PIN_LOW) == HIGH && lowCount >= 2) heat = false;
  digitalWrite(PIN_HEATER, heat ? HIGH : LOW);

  if (now - tickAt < TICK_MS) return;
  tickAt = now;

  // level switches, debounced
  lowCount = digitalRead(PIN_LOW) == HIGH ? min(lowCount + 1, 50) : 0;
  highCount = digitalRead(PIN_HIGH) == HIGH ? min(highCount + 1, 50) : 0;
  if (lowCount >= 5) lockAll = true;
  if (highCount >= 8) lockFill = true;

  // temperature probe
  float t = readTemp();
  bool bad = t < 5.0 || t > 80.0 || (lastGood > 0 && t < lastGood - 8.0);
  if (bad) {
    if (!badActive) { badActive = true; badSince = now; }
    if (now - badSince >= PROBE_LOCK_MS) lockAll = true;
  } else {
    badActive = false;
    // reference follows at 0.5 C/s at most, so a sagging probe cannot drag it down
    lastGood = lastGood < 0 ? t : lastGood + constrain(t - lastGood, -0.05, 0.05);
  }

  // over-temperature
  if (!bad && t > 55.0) {
    if (!hotActive) { hotActive = true; hotSince = now; }
    if (now - hotSince >= 3000) lockAll = true;
  } else {
    hotActive = false;
  }

  // control
  if (lockAll || bad) {
    duty = 0;
    setFill(false, now);
  } else {
    if (lockFill || t < FILL_OFF_BELOW) setFill(false, now);
    else if (t > FILL_ON_ABOVE) setFill(true, now);

    float e = SETPOINT - t;
    if (t < FILL_OFF_BELOW) {
      duty = 1.0;
    } else {
      if (fabs(e) < 1.5) integ = constrain(integ + 0.01 * e * (TICK_MS / 1000.0), -0.3, 0.3);
      duty = constrain((fillOn ? 0.85 : 0.2) + 0.4 * e + integ, 0.0, 1.0);
    }
  }

  // heater fails open (or thermal cutoff has tripped)
  if (!lockAll && !bad && !fillOn && duty >= 1.0) {
    if (!noHeatActive) { noHeatActive = true; noHeatSince = now; noHeatStart = t; }
    else if (now - noHeatSince >= NOHEAT_MS) {
      if (t - noHeatStart < NOHEAT_RISE_C) lockAll = true;
      noHeatSince = now;
      noHeatStart = t;
    }
  } else {
    noHeatActive = false;
  }

  if (lockAll) {
    duty = 0;
    digitalWrite(PIN_HEATER, LOW);
    setFill(false, now);
  }
  digitalWrite(PIN_ALARM, (lockAll || lockFill) ? HIGH : LOW);

  static uint8_t n = 0;
  if (++n >= 10) {
    n = 0;
    Serial.print(F("T=")); Serial.print(t, 1);
    Serial.print(F(" duty=")); Serial.print(duty, 2);
    Serial.print(F(" fill=")); Serial.print(fillOn);
    Serial.print(F(" lockAll=")); Serial.print(lockAll);
    Serial.print(F(" lockFill=")); Serial.println(lockFill);
  }
}
