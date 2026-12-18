// Milkfish pond solar feeder. Arduino Uno + DS3231 + DRV8874 (IN1/IN2 mode).
// Set the clock over USB serial (9600 baud): T HH:MM:SS   (local time, 24 h)
#include <Wire.h>

const uint8_t PIN_FWD = 5;         // DRV8874 IN1
const uint8_t PIN_REV = 6;         // DRV8874 IN2
const uint8_t PIN_HEART = 7;       // heartbeat LED
const uint8_t PIN_BATT = A0;       // battery through 100k / 47k
const uint8_t PIN_CURR = A1;       // DRV8874 CS output

// Calibrate these four on the first unit (see test_procedure.md).
const float ADC_REF_V = 5.0;
const float BATT_DIVIDER = 47.0 / 147.0;
const float SENSE_V_PER_A = 1.1;
const float JAM_AMPS = 1.1;

const float BATT_EMPTY_V = 12.0;   // resting volts at 0 % of usable charge
const float BATT_FULL_V = 12.8;    // resting volts at 100 %
const float DAWN_MIN_SOC = 0.15;
const float OTHER_MIN_SOC = 0.30;

const uint8_t FEEDS = 4;           // slot 0 is the dawn feed
const uint8_t FEED_H[FEEDS] = {6, 10, 14, 17};
const uint8_t FEED_M[FEEDS] = {0, 0, 0, 0};

const unsigned long FEED_MS = 25000;
const unsigned long JAM_MS = 3000;
const unsigned long JAM_GAP_MS = 150;  // shorter dips do not reset the jam timer
const unsigned long PAUSE_MS = 300;    // both inputs off before reversing
const unsigned long REVERSE_MS = 1000;
const unsigned long HEART_MS = 500;

enum State { IDLE, FEEDING, PAUSING, REVERSING, LOCKED };
State state = IDLE;
unsigned long stateStart = 0;
unsigned long jamStart = 0;
unsigned long lastOver = 0;
bool jamming = false;
int8_t handledSlot = -1;

void motor(bool fwd, bool rev) {
  // Always release the other side first so both are never high together.
  if (!fwd) digitalWrite(PIN_FWD, LOW);
  if (!rev) digitalWrite(PIN_REV, LOW);
  if (fwd && !rev) digitalWrite(PIN_FWD, HIGH);
  if (rev && !fwd) digitalWrite(PIN_REV, HIGH);
}

void enter(State s) {
  state = s;
  stateStart = millis();
}

uint8_t fromBcd(uint8_t v) { return (v >> 4) * 10 + (v & 0x0F); }
uint8_t toBcd(uint8_t v) { return ((v / 10) << 4) | (v % 10); }

bool readClock(uint8_t &h, uint8_t &m, uint8_t &s) {
  Wire.beginTransmission(0x68);
  Wire.write((uint8_t)0);
  if (Wire.endTransmission() != 0) return false;
  if (Wire.requestFrom((uint8_t)0x68, (uint8_t)3) != 3) return false;
  uint8_t rs = Wire.read(), rm = Wire.read(), rh = Wire.read();
  if (rh & 0x40) return false;       // 12-hour mode: set the clock again
  s = fromBcd(rs & 0x7F);
  m = fromBcd(rm & 0x7F);
  h = fromBcd(rh & 0x3F);
  return s < 60 && m < 60 && h < 24;
}

float readVolts(uint8_t pin, uint8_t samples) {
  analogRead(pin);                   // settle the multiplexer
  unsigned long sum = 0;
  for (uint8_t i = 0; i < samples; i++) sum += analogRead(pin);
  return ((float)sum / samples + 0.5) * ADC_REF_V / 1024.0;
}

float batterySoc() {
  float v = readVolts(PIN_BATT, 64) / BATT_DIVIDER;
  return (v - BATT_EMPTY_V) / (BATT_FULL_V - BATT_EMPTY_V);
}

void serialCommand() {
  static char buf[16];
  static uint8_t n = 0;
  while (Serial.available()) {
    char c = Serial.read();
    if (c != '\n' && c != '\r') {
      if (n < sizeof(buf) - 1) buf[n++] = c;
      continue;
    }
    buf[n] = 0;
    int h, m, s;
    if (sscanf(buf, "T %d:%d:%d", &h, &m, &s) == 3 &&
        h >= 0 && h < 24 && m >= 0 && m < 60 && s >= 0 && s < 60) {
      Wire.beginTransmission(0x68);
      Wire.write((uint8_t)0);
      Wire.write(toBcd(s));
      Wire.write(toBcd(m));
      Wire.write(toBcd(h));
      Serial.println(Wire.endTransmission() == 0 ? F("clock set") : F("clock error"));
    }
    n = 0;
  }
}

void heartbeat() {
  static unsigned long last = 0;
  static bool on = false;
  if (millis() - last >= HEART_MS) {
    last = millis();
    on = !on;
    digitalWrite(PIN_HEART, on ? HIGH : LOW);
  }
}

void schedule() {
  static unsigned long last = 0;
  if (millis() - last < 100) return;
  last = millis();
  uint8_t h, m, s;
  if (!readClock(h, m, s)) return;   // no clock, no feed

  int8_t slot = -1;
  for (uint8_t i = 0; i < FEEDS; i++)
    if (h == FEED_H[i] && m == FEED_M[i]) slot = i;
  if (slot < 0) {
    handledSlot = -1;
    return;
  }
  if (slot == handledSlot || s > 2 || state != IDLE) return;
  handledSlot = slot;

  float soc = batterySoc();
  Serial.print(F("feed slot "));
  Serial.print(slot);
  Serial.print(F(" soc% "));
  Serial.println((int)(soc * 100));
  if (soc < (slot == 0 ? DAWN_MIN_SOC : OTHER_MIN_SOC)) {
    Serial.println(F("skipped: low battery"));
    return;
  }
  jamming = false;
  motor(true, false);
  enter(FEEDING);
}

void run() {
  unsigned long now = millis();
  switch (state) {
    case FEEDING: {
      float amps = readVolts(PIN_CURR, 4) / SENSE_V_PER_A;
      if (amps > JAM_AMPS) {
        if (!jamming) { jamming = true; jamStart = now; }
        lastOver = now;
      } else if (jamming && now - lastOver > JAM_GAP_MS) {
        jamming = false;
      }
      if (jamming && now - jamStart >= JAM_MS) {
        motor(false, false);
        Serial.println(F("JAM: reverse once, then lock out"));
        enter(PAUSING);
      } else if (!jamming && now - stateStart >= FEED_MS) {
        // A stall that begins near the end is still judged before stopping.
        motor(false, false);
        enter(IDLE);
      }
      break;
    }
    case PAUSING:
      if (now - stateStart >= PAUSE_MS) { motor(false, true); enter(REVERSING); }
      break;
    case REVERSING:
      if (now - stateStart >= REVERSE_MS) { motor(false, false); enter(LOCKED); }
      break;
    case LOCKED:                     // only a reset leaves this state
    case IDLE:
      motor(false, false);
      break;
  }
}

void setup() {
  digitalWrite(PIN_FWD, LOW);
  digitalWrite(PIN_REV, LOW);
  pinMode(PIN_FWD, OUTPUT);
  pinMode(PIN_REV, OUTPUT);
  pinMode(PIN_HEART, OUTPUT);
  Serial.begin(9600);
  Wire.begin();
#if defined(WIRE_HAS_TIMEOUT)
  Wire.setWireTimeout(3000, true);   // a wet I2C bus must not freeze the loop
#endif
}

void loop() {
  heartbeat();
  serialCommand();
  schedule();
  run();
}
