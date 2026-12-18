// Chili-salt benchtop doser - Arduino Uno R3 (ATmega328P, arduino:avr:uno)
// One cycle: home -> fill end -> tare -> gate open -> predictive cut -> settle
// -> (one top-up if light) -> home -> cup tips -> repeat.
// Any fault latches: shuttle off, gate off, alarm on, until reset / power cycle.

#include <Arduino.h>

const uint8_t PIN_FWD = 2;    // H-bridge RPWM: toward hopper (fill end)
const uint8_t PIN_REV = 3;    // H-bridge LPWM: toward home
const uint8_t PIN_GATE = 4;   // gate solenoid MOSFET (spring closes)
const uint8_t PIN_ALARM = 5;  // buzzer + red lamp
// Switch inputs are on port B, apart from the outputs on port D.
const uint8_t PIN_HOME = 8;   // NC switch to GND: HIGH = at home (or broken wire)
const uint8_t PIN_FILL = 9;   // NC switch to GND: HIGH = at fill end
const uint8_t PIN_LOAD = A0;  // INA125P output
const uint8_t PIN_AMPS = A1;  // IBT-2 R_IS + L_IS

// Calibration (set from test_procedure.md)
const float VOLTS_AT_0_G = 0.50;
const float VOLTS_PER_G = 0.0100;
const float SENSE_V_PER_A = 0.118;
const float STALL_AMPS = 4.0;       // between running (~1.5 A) and stall

const float TARGET_G = 250.0;
const float MAX_CUP_G = 258.0;      // never intentionally above this
const unsigned long PUSH_TIMEOUT_MS = 2200;
const unsigned long BACKOFF_MS = 500;
const unsigned long STALL_BLANK_MS = 150;  // ignore motor inrush
const unsigned long STALL_HOLD_MS = 150;
const unsigned long NOFLOW_GRACE_MS = 2000;
const float NOFLOW_MIN_RISE_G = 10.0;      // over the last 1.5 s
const unsigned long MAX_FILL_MS = 30000;
const unsigned long SETTLE_MS = 1500;

const uint8_t HIST = 31;            // 31 samples, 50 ms apart = 1.5 s
float hist[HIST];
uint8_t histHead = 0, histCount = 0;
unsigned long lastSample = 0;

float leadS = 0.41;                 // material lag + half gate time; self-trims
float bootZero = 0, emptyZero = 0, tare = 0, cutFlow = 0;

// --------------------------------------------------------------- basic I/O
float readVolts(uint8_t pin, uint8_t n) {
  unsigned long sum = 0;
  for (uint8_t i = 0; i < n; i++) sum += analogRead(pin);
  return (sum / (float)n) * 5.0 / 1023.0;
}

void shuttleStop() { digitalWrite(PIN_FWD, LOW); digitalWrite(PIN_REV, LOW); }
void shuttleDrive(bool toFill) {
  // turn the opposite side off first so both inputs are never high together
  if (toFill) { digitalWrite(PIN_REV, LOW); digitalWrite(PIN_FWD, HIGH); }
  else        { digitalWrite(PIN_FWD, LOW); digitalWrite(PIN_REV, HIGH); }
}
void gate(bool open) { digitalWrite(PIN_GATE, open ? HIGH : LOW); }

void fault(const __FlashStringHelper *why) {
  gate(false);
  shuttleStop();
  digitalWrite(PIN_ALARM, HIGH);
  Serial.print(F("FAULT: "));
  Serial.println(why);
  for (;;) {
    gate(false);
    shuttleStop();
    delay(500);
  }
}

// Read the cell and stop on a dead / disconnected / saturated signal.
float grams() {
  float v = readVolts(PIN_LOAD, 8);
  if (v < 0.20 || v > 4.85) fault(F("LOAD CELL signal out of range (dead or unplugged)"));
  return (v - VOLTS_AT_0_G) / VOLTS_PER_G;
}

float averageGrams(unsigned long ms) {
  unsigned long start = millis();
  float sum = 0;
  unsigned int n = 0;
  while (millis() - start < ms) {
    sum += grams();
    n++;
    delay(10);
  }
  return sum / n;
}

// --------------------------------------------------------------- shuttle
// Returns true when the end switch is reached; false on overload or timeout.
bool push(bool toFill) {
  uint8_t endPin = toFill ? PIN_FILL : PIN_HOME;
  if (digitalRead(endPin)) return true;
  unsigned long start = millis(), overSince = 0;
  bool over = false;
  shuttleDrive(toFill);
  for (;;) {
    if (digitalRead(endPin)) { shuttleStop(); return true; }
    unsigned long now = millis();
    float amps = readVolts(PIN_AMPS, 4) / SENSE_V_PER_A;
    if (now - start > STALL_BLANK_MS && amps > STALL_AMPS) {
      if (!over) { over = true; overSince = now; }
      else if (now - overSince >= STALL_HOLD_MS) break;
    } else {
      over = false;
    }
    if (now - start > PUSH_TIMEOUT_MS) break;
    delay(5);
  }
  shuttleStop();
  return false;
}

void backOff(bool wasToFill) {
  delay(150);
  uint8_t endPin = wasToFill ? PIN_HOME : PIN_FILL;
  unsigned long start = millis();
  while (millis() - start < BACKOFF_MS && !digitalRead(endPin)) {
    shuttleDrive(!wasToFill);
    delay(5);
  }
  shuttleStop();
  delay(150);
}

// First push plus two retries, then fault.
void moveTo(bool toFill) {
  gate(false);
  for (uint8_t attempt = 0; attempt < 3; attempt++) {
    if (push(toFill)) return;
    Serial.println(F("WARN: shuttle overload or timeout, backing off"));
    backOff(toFill);
  }
  fault(F("SHUTTLE JAM (3 tries)"));
}

// --------------------------------------------------------------- filling
void histReset() { histHead = 0; histCount = 0; lastSample = millis() - 50; }
void histPush(float g) {
  hist[histHead] = g;
  histHead = (histHead + 1) % HIST;
  if (histCount < HIST) histCount++;
}
float histAgo(uint8_t k) { return hist[(histHead + HIST - 1 - k) % HIST]; }

// Line fit over the last 16 samples (0.75 s): flow (g/s) and weight now.
void fit(float &flow, float &now_g, float sinceSampleS) {
  const uint8_t N = 16;
  float mean = 0;
  for (uint8_t k = 0; k < N; k++) mean += histAgo(k);
  mean /= N;
  float sxy = 0, sxx = 0;
  for (uint8_t k = 0; k < N; k++) {
    float x = (7.5 - k) * 0.05;
    sxy += x * (histAgo(k) - mean);
    sxx += x * x;
  }
  flow = sxy / sxx;
  now_g = mean + flow * (7.5 * 0.05 + sinceSampleS);
}

void fill() {
  if (!digitalRead(PIN_FILL)) fault(F("CUP not at fill position"));
  histReset();
  cutFlow = 0;
  gate(true);
  unsigned long opened = millis();
  float flow = 0, est = 0;
  bool fitted = false;
  for (;;) {
    unsigned long now = millis();
    if (!digitalRead(PIN_FILL)) fault(F("CUP left fill position"));
    if (now - lastSample >= 50) {
      lastSample += 50;
      histPush(grams() - tare);
      if (histCount >= 16) {
        fit(flow, est, 0.0);  // weight at the last sample tick
        fitted = true;
      }
      if (now - opened >= NOFLOW_GRACE_MS && histCount >= HIST &&
          histAgo(0) - histAgo(HIST - 1) < NOFLOW_MIN_RISE_G)
        fault(F("NO WEIGHT CHANGE while gate open (hopper empty, gate jammed or load cell frozen)"));
    }
    if (fitted && now - opened >= 1200) {
      float q = constrain(flow, 0.0, 60.0);
      float ahead = est + q * ((millis() - lastSample) / 1000.0);
      if (ahead + q * leadS >= TARGET_G) { cutFlow = q; break; }
    }
    if (histCount > 0 && histAgo(0) >= TARGET_G) { cutFlow = constrain(flow, 0.0, 60.0); break; }
    if (now - opened > MAX_FILL_MS) fault(F("FILL TIMEOUT"));
    delay(5);
  }
  gate(false);
}

float settle() {
  delay(SETTLE_MS - 300);
  float a = averageGrams(150) - tare;
  float b = averageGrams(150) - tare;
  if (b - a > 4.0) fault(F("GATE STUCK OPEN (weight still rising)"));
  float w = (a + b) / 2;
  if (w > MAX_CUP_G + 1.0) fault(F("CUP OVERLOAD"));
  return w;
}

void dose() {
  delay(200);
  tare = averageGrams(300);
  if (abs(tare - emptyZero) > 15.0) fault(F("CUP not empty or zero drifted"));
  fill();
  float w = settle();
  if (cutFlow > 5.0) {
    leadS = constrain(leadS + 0.4 * (w - TARGET_G) / cutFlow, 0.30, 0.55);
    if (w < 247.5) {  // one short top-up pulse
      unsigned long ms = (unsigned long)((TARGET_G - w) / cutFlow * 1000.0);
      ms = constrain(ms, 50UL, 400UL);
      gate(true);
      delay(ms);
      gate(false);
      w = settle();
    }
  }
  Serial.print(F("POUCH g="));
  Serial.println(w, 1);
  if (w < 245.0) fault(F("UNDERWEIGHT (check hopper and load cell)"));
}

// Cup tips by itself at home (mechanical latch); wait until it reads empty.
void waitEmpty() {
  unsigned long start = millis();
  delay(900);
  for (;;) {
    float z = averageGrams(150);
    if (abs(z - emptyZero) < 10.0 && abs(z - bootZero) < 40.0) {
      emptyZero = z;
      return;
    }
    if (millis() - start > 4000) fault(F("CUP did not empty at home / load cell stuck"));
  }
}

void setup() {
  pinMode(PIN_FWD, OUTPUT);
  pinMode(PIN_REV, OUTPUT);
  pinMode(PIN_GATE, OUTPUT);
  pinMode(PIN_ALARM, OUTPUT);
  pinMode(PIN_HOME, INPUT_PULLUP);
  pinMode(PIN_FILL, INPUT_PULLUP);
  shuttleStop();
  gate(false);
  digitalWrite(PIN_ALARM, LOW);
  Serial.begin(115200);
  delay(500);
  if (!digitalRead(PIN_HOME)) {
    moveTo(false);
    delay(1500);  // let a part-filled cup tip into the waiting pouch
  }
  bootZero = averageGrams(500);
  emptyZero = bootZero;
  if (abs(bootZero) > 40.0) fault(F("ZERO out of range: empty the cup / recalibrate"));
  Serial.println(F("READY"));
}

void loop() {
  moveTo(true);
  dose();
  moveTo(false);
  waitEmpty();
}
