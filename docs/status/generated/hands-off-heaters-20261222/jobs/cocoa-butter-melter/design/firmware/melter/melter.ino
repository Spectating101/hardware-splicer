// Cocoa Butter Melter Controller Firmware (Arduino Uno / ATmega328P)
// Holds batch at 45.0 C (EEPROM-backed setpoint), hard-capped below 55.0 C,
// with debounced safety-chain/lid interlock, sensor-range gate + power-up grace,
// detached-probe energy watchdog, stirrer MOSFET control, and 1.3" SH1106 I2C OLED UI.

#include <Arduino.h>
#include <EEPROM.h>
#include <Wire.h>
#include <avr/pgmspace.h>
#include <math.h>

// Pin definitions (match design/machine.json controller.pins)
const uint8_t PIN_TEMP_PROBE = A0;
const uint8_t PIN_HEATER     = 3;   // G3NA-225B SSR control (HIGH = heater ON)
const uint8_t PIN_STIRRER    = 5;   // IRLZ44NPBF MOSFET gate (HIGH = stirrer ON)
const uint8_t PIN_LID_CLOSED = 2;   // Safety relay RT424012 aux NC contact (LOW = lid/cutout open, HIGH = closed)
const uint8_t PIN_RESET_BTN  = 4;   // Fault reset pushbutton (active LOW, INPUT_PULLUP)
const uint8_t PIN_FAULT_LED  = 6;   // Panel fault indicator LED (HIGH = fault latched)

// EEPROM layout (ATmega328P internal 1 KB EEPROM)
const int      EEPROM_ADDR_SETPOINT = 0x0000; // float (4 bytes)
const int      EEPROM_ADDR_MAGIC    = 0x0004; // uint16_t (2 bytes)
const int      EEPROM_ADDR_FAULT    = 0x0008; // uint8_t (1 byte)
const uint16_t EEPROM_MAGIC_VALUE   = 0xCB45;

// Control & safety constants
const float DEFAULT_TARGET_C  = 45.0f;
const float SETPOINT_MIN_C    = 30.0f;
const float SETPOINT_MAX_C    = 50.0f;
const float HARD_MAX_TEMP_C   = 54.0f; // Software fault trip (< 55 C brief limit); KSD301 backup at 52 C
const float PROBE_V_MIN       = 0.25f; // < 0.25 V = shorted to GND (> 100 C)
const float PROBE_V_MAX       = 4.75f; // > 4.75 V = open circuit / pulled to 5 V

// Thermistor constants: 10k NTC B=3950 with 10k pull-up to 5.0 V
const float VCC_V             = 5.0f;
const float R_PULLUP_OHM      = 10000.0f;
const float R_NTC_25_OHM      = 10000.0f;
const float BETA_K            = 3950.0f;
const float T25_K             = 298.15f;

// Detached-probe energy watchdog
// At 1.6x mass (6400 J/K) & 1.6x loss (1.92 W/K), 8000 J net (>120 W) gives >= +1.03 C (> 0.6 C).
// At 0.6x mass (2400 J/K), 8000 J raises mass by <= 3.33 C (< 50 C even starting at 45 C).
const float HEATER_WATTS      = 150.0f;
const float WATCHDOG_ENERGY_J = 8000.0f;
const float WATCHDOG_MIN_RISE = 0.6f;

// Timing
const unsigned long SSR_WINDOW_MS    = 1000UL;
const unsigned long LOOP_PERIOD_MS   = 100UL;
const unsigned long POWERUP_GRACE_MS = 500UL;
const unsigned long OLED_PERIOD_MS   = 1000UL;
const uint8_t       BAD_SENSOR_DEBOUNCE = 3; // 300 ms
const uint8_t       LID_CLOSE_DEBOUNCE  = 2; // 200 ms to re-enable after lid closes

// OLED (SH1106 128x64 I2C)
const uint8_t OLED_I2C_ADDR = 0x3C;

enum FaultCode : uint8_t {
  FAULT_NONE           = 0,
  FAULT_SENSOR_RANGE   = 1,
  FAULT_OVERTEMP       = 2,
  FAULT_PROBE_DETACHED = 3
};

FaultCode latchedFault = FAULT_NONE;
float targetTempC = DEFAULT_TARGET_C;

unsigned long bootMs = 0;
unsigned long lastLoopMs = 0;
unsigned long lastOledMs = 0;
unsigned long windowStartMs = 0;

float pidIntegral = 0.0f;
float dutyFraction = 0.0f;

bool watchdogActive = false;
float watchdogStartTempC = 0.0f;
float watchdogEnergyJ = 0.0f;
float prevTempC = 30.0f;
bool prevTempValid = false;

uint8_t badSensorSamples = 0;
bool lidClosed = false;
uint8_t lidClosedStreak = 0;
bool resetBtnWasHigh = false;
bool oledPresent = false;

// Minimal 5x7 uppercase/digit/symbol font for OLED telemetry (ASCII 32..95)
static const uint8_t FONT5X7[] PROGMEM = {
  0x00,0x00,0x00,0x00,0x00, // ' ' (32)
  0x00,0x00,0x5F,0x00,0x00, // '!' (33)
  0x00,0x07,0x00,0x07,0x00, // '"'
  0x14,0x7F,0x14,0x7F,0x14, // '#'
  0x24,0x2A,0x7F,0x2A,0x12, // '$'
  0x23,0x13,0x08,0x64,0x62, // '%'
  0x36,0x49,0x55,0x22,0x50, // '&'
  0x00,0x05,0x03,0x00,0x00, // '''
  0x00,0x1C,0x22,0x41,0x00, // '('
  0x00,0x41,0x22,0x1C,0x00, // ')'
  0x14,0x08,0x3E,0x08,0x14, // '*'
  0x08,0x08,0x3E,0x08,0x08, // '+'
  0x00,0x50,0x30,0x00,0x00, // ','
  0x08,0x08,0x08,0x08,0x08, // '-'
  0x00,0x60,0x60,0x00,0x00, // '.'
  0x20,0x10,0x08,0x04,0x02, // '/'
  0x3E,0x51,0x49,0x45,0x3E, // '0' (48)
  0x00,0x42,0x7F,0x40,0x00, // '1'
  0x42,0x61,0x51,0x49,0x46, // '2'
  0x21,0x41,0x45,0x4B,0x31, // '3'
  0x18,0x14,0x12,0x7F,0x10, // '4'
  0x27,0x45,0x45,0x45,0x39, // '5'
  0x3C,0x4A,0x49,0x49,0x30, // '6'
  0x01,0x71,0x09,0x05,0x03, // '7'
  0x36,0x49,0x49,0x49,0x36, // '8'
  0x06,0x49,0x49,0x29,0x1E, // '9'
  0x00,0x36,0x36,0x00,0x00, // ':' (58)
  0x00,0x56,0x36,0x00,0x00, // ';'
  0x08,0x14,0x22,0x41,0x00, // '<'
  0x14,0x14,0x14,0x14,0x14, // '='
  0x00,0x41,0x22,0x14,0x08, // '>'
  0x02,0x01,0x51,0x09,0x06, // '?'
  0x32,0x49,0x79,0x41,0x3E, // '@'
  0x7E,0x11,0x11,0x11,0x7E, // 'A' (65)
  0x7F,0x49,0x49,0x49,0x36, // 'B'
  0x3E,0x41,0x41,0x41,0x22, // 'C'
  0x7F,0x41,0x41,0x22,0x1C, // 'D'
  0x7F,0x49,0x49,0x49,0x41, // 'E'
  0x7F,0x09,0x09,0x09,0x01, // 'F'
  0x3E,0x41,0x49,0x49,0x7A, // 'G'
  0x7F,0x08,0x08,0x08,0x7F, // 'H'
  0x00,0x41,0x7F,0x41,0x00, // 'I'
  0x20,0x40,0x41,0x3F,0x01, // 'J'
  0x7F,0x08,0x14,0x22,0x41, // 'K'
  0x7F,0x40,0x40,0x40,0x40, // 'L'
  0x7F,0x02,0x0C,0x02,0x7F, // 'M'
  0x7F,0x04,0x08,0x10,0x7F, // 'N'
  0x3E,0x41,0x41,0x41,0x3E, // 'O'
  0x7F,0x09,0x09,0x09,0x06, // 'P'
  0x3E,0x41,0x51,0x21,0x5E, // 'Q'
  0x7F,0x09,0x19,0x29,0x46, // 'R'
  0x46,0x49,0x49,0x49,0x31, // 'S'
  0x01,0x01,0x7F,0x01,0x01, // 'T'
  0x3F,0x40,0x40,0x40,0x3F, // 'U'
  0x1F,0x20,0x40,0x20,0x1F, // 'V'
  0x3F,0x40,0x38,0x40,0x3F, // 'W'
  0x63,0x14,0x08,0x14,0x63, // 'X'
  0x07,0x08,0x70,0x08,0x07, // 'Y'
  0x61,0x51,0x49,0x45,0x43  // 'Z' (90)
};

void oledCmd(uint8_t cmd) {
  Wire.beginTransmission(OLED_I2C_ADDR);
  Wire.write(0x00);
  Wire.write(cmd);
  Wire.endTransmission();
}

void oledClear() {
  if (!oledPresent) return;
  for (uint8_t page = 0; page < 8; page++) {
    oledCmd(0xB0 | page);
    oledCmd(0x00);
    oledCmd(0x10);
    uint8_t col = 0;
    while (col < 132) {
      uint8_t chunk = (132 - col > 16) ? 16 : (132 - col);
      Wire.beginTransmission(OLED_I2C_ADDR);
      Wire.write(0x40);
      for (uint8_t b = 0; b < chunk; b++) Wire.write(0x00);
      Wire.endTransmission();
      col += chunk;
    }
  }
}

void oledInit() {
  Wire.beginTransmission(OLED_I2C_ADDR);
  if (Wire.endTransmission() != 0) {
    oledPresent = false;
    return;
  }
  oledPresent = true;
  static const uint8_t initSeq[] PROGMEM = {
    0xAE, 0xD5, 0x80, 0xA8, 0x3F, 0xD3, 0x00, 0x40,
    0xAD, 0x8B, 0xA1, 0xC8, 0xDA, 0x12, 0x81, 0x7F,
    0xD9, 0x22, 0xDB, 0x35, 0xA4, 0xA6
  };
  for (uint8_t i = 0; i < sizeof(initSeq); i++) {
    oledCmd(pgm_read_byte(&initSeq[i]));
  }
  oledClear();
  oledCmd(0xAF);
}

void oledWriteLine(uint8_t page, const char *text) {
  if (!oledPresent) return;
  oledCmd(0xB0 | (page & 0x07));
  oledCmd(0x02); // SH1106 2-pixel column offset
  oledCmd(0x10);

  uint8_t col = 0;
  for (uint8_t i = 0; text[i] != '\0' && col + 6 <= 128; i++) {
    char ch = text[i];
    if (ch >= 'a' && ch <= 'z') ch -= 32;
    if (ch < 32 || ch > 90) ch = ' ';
    uint16_t idx = (uint16_t)(ch - 32) * 5;
    Wire.beginTransmission(OLED_I2C_ADDR);
    Wire.write(0x40);
    for (uint8_t b = 0; b < 5; b++) {
      Wire.write(pgm_read_byte(&FONT5X7[idx + b]));
    }
    Wire.write(0x00);
    Wire.endTransmission();
    col += 6;
  }
  while (col < 128) {
    uint8_t chunk = (128 - col > 16) ? 16 : (128 - col);
    Wire.beginTransmission(OLED_I2C_ADDR);
    Wire.write(0x40);
    for (uint8_t b = 0; b < chunk; b++) Wire.write(0x00);
    Wire.endTransmission();
    col += chunk;
  }
}

void updateDisplay(float tempC, bool rangeOk) {
  if (!oledPresent) return;
  char buf[22];

  if (rangeOk && !isnan(tempC)) {
    int t10 = (int)roundf(tempC * 10.0f);
    snprintf(buf, sizeof(buf), "TEMP: %d.%d C", t10 / 10, abs(t10 % 10));
  } else {
    snprintf(buf, sizeof(buf), "TEMP: ERR");
  }
  oledWriteLine(0, buf);

  int s10 = (int)roundf(targetTempC * 10.0f);
  int pwr = (int)roundf(dutyFraction * 100.0f);
  snprintf(buf, sizeof(buf), "SET:%d.%dC PWR:%d%%", s10 / 10, abs(s10 % 10), pwr);
  oledWriteLine(2, buf);

  const char *stateStr = "HOLDING";
  if (latchedFault == FAULT_OVERTEMP) stateStr = "FLT: OVERTEMP";
  else if (latchedFault == FAULT_SENSOR_RANGE) stateStr = "FLT: PROBE RNG";
  else if (latchedFault == FAULT_PROBE_DETACHED) stateStr = "FLT: DETACHED";
  else if (!lidClosed) stateStr = "LID/SAFETY OPEN";
  else if (dutyFraction > 0.05f && tempC < targetTempC - 0.5f) stateStr = "HEATING";
  oledWriteLine(4, stateStr);

  bool stirOn = (lidClosed && latchedFault == FAULT_NONE);
  snprintf(buf, sizeof(buf), "STIR:%s", stirOn ? "ON" : "OFF");
  oledWriteLine(6, buf);
}

void loadEepromSettings() {
  uint16_t magic = 0;
  EEPROM.get(EEPROM_ADDR_MAGIC, magic);
  if (magic == EEPROM_MAGIC_VALUE) {
    float stored = DEFAULT_TARGET_C;
    EEPROM.get(EEPROM_ADDR_SETPOINT, stored);
    if (!isnan(stored) && stored >= SETPOINT_MIN_C && stored <= SETPOINT_MAX_C) {
      targetTempC = stored;
    } else {
      targetTempC = DEFAULT_TARGET_C;
      EEPROM.put(EEPROM_ADDR_SETPOINT, targetTempC);
    }
  } else {
    targetTempC = DEFAULT_TARGET_C;
    EEPROM.put(EEPROM_ADDR_SETPOINT, targetTempC);
    EEPROM.put(EEPROM_ADDR_MAGIC, EEPROM_MAGIC_VALUE);
    EEPROM.update(EEPROM_ADDR_FAULT, (uint8_t)FAULT_NONE);
  }
}

void latchFault(FaultCode code) {
  if (latchedFault == FAULT_NONE) {
    latchedFault = code;
    EEPROM.update(EEPROM_ADDR_FAULT, (uint8_t)code);
  }
  dutyFraction = 0.0f;
  digitalWrite(PIN_HEATER, LOW);
  digitalWrite(PIN_STIRRER, LOW);
}

float readProbeVolts() {
  int raw = analogRead(PIN_TEMP_PROBE);
  return (raw * VCC_V) / 1023.0f;
}

float voltsToTempC(float v) {
  if (v <= PROBE_V_MIN || v >= PROBE_V_MAX) {
    return NAN;
  }
  float rNtc = R_PULLUP_OHM * (v / (VCC_V - v));
  float invT = (1.0f / T25_K) + (log(rNtc / R_NTC_25_OHM) / BETA_K);
  return (1.0f / invT) - 273.15f;
}

void setup() {
  pinMode(PIN_HEATER, OUTPUT);
  digitalWrite(PIN_HEATER, LOW);

  pinMode(PIN_STIRRER, OUTPUT);
  digitalWrite(PIN_STIRRER, LOW);

  pinMode(PIN_FAULT_LED, OUTPUT);
  digitalWrite(PIN_FAULT_LED, LOW);

  pinMode(PIN_LID_CLOSED, INPUT_PULLUP);
  pinMode(PIN_RESET_BTN, INPUT_PULLUP);

  loadEepromSettings();
  Wire.begin();
  oledInit();

  bootMs = millis();
  lastLoopMs = bootMs;
  lastOledMs = bootMs - OLED_PERIOD_MS;
  windowStartMs = bootMs;
  lidClosed = false;
  lidClosedStreak = 0;
  resetBtnWasHigh = (digitalRead(PIN_RESET_BTN) == HIGH);
}

void loop() {
  unsigned long now = millis();

  // Immediate lid/safety-chain check on every pass (zero-delay cut if opened)
  bool rawLidClosed = (digitalRead(PIN_LID_CLOSED) == HIGH);
  if (!rawLidClosed) {
    lidClosed = false;
    lidClosedStreak = 0;
    dutyFraction = 0.0f;
    digitalWrite(PIN_HEATER, LOW);
    digitalWrite(PIN_STIRRER, LOW);
  }

  if (now - lastLoopMs >= LOOP_PERIOD_MS) {
    float dt_s = (now - lastLoopMs) / 1000.0f;
    lastLoopMs = now;

    if (rawLidClosed) {
      if (lidClosedStreak < LID_CLOSE_DEBOUNCE) {
        lidClosedStreak++;
      }
      if (lidClosedStreak >= LID_CLOSE_DEBOUNCE) {
        lidClosed = true;
      }
    }

    float v = readProbeVolts();
    bool rangeOk = (v > PROBE_V_MIN && v < PROBE_V_MAX);
    float tempC = rangeOk ? voltsToTempC(v) : NAN;
    bool graceDone = (now - bootMs) >= POWERUP_GRACE_MS;

    // Gate heater immediately on out-of-range reading; debounce + grace before latching
    if (!rangeOk || isnan(tempC)) {
      dutyFraction = 0.0f;
      digitalWrite(PIN_HEATER, LOW);
      if (graceDone) {
        if (badSensorSamples < 255) badSensorSamples++;
        if (badSensorSamples >= BAD_SENSOR_DEBOUNCE) {
          latchFault(FAULT_SENSOR_RANGE);
        }
      }
    } else {
      badSensorSamples = 0;

      if (tempC >= HARD_MAX_TEMP_C) {
        latchFault(FAULT_OVERTEMP);
      }

      if (prevTempValid && (prevTempC - tempC) > 4.0f && dutyFraction > 0.25f) {
        latchFault(FAULT_PROBE_DETACHED);
      }
      prevTempC = tempC;
      prevTempValid = true;
    }

    // Operator fault reset (edge-triggered; clears latch only once cause has cleared)
    bool resetBtnHigh = (digitalRead(PIN_RESET_BTN) == HIGH);
    if (latchedFault != FAULT_NONE && resetBtnWasHigh && !resetBtnHigh) {
      if (rangeOk && !isnan(tempC) && tempC < (HARD_MAX_TEMP_C - 4.0f)) {
        latchedFault = FAULT_NONE;
        EEPROM.update(EEPROM_ADDR_FAULT, (uint8_t)FAULT_NONE);
        watchdogActive = false;
        watchdogEnergyJ = 0.0f;
        pidIntegral = 0.0f;
      }
    }
    resetBtnWasHigh = resetBtnHigh;

    if (latchedFault != FAULT_NONE || !lidClosed || !rangeOk || isnan(tempC) || tempC >= HARD_MAX_TEMP_C) {
      dutyFraction = 0.0f;
      pidIntegral = 0.0f;
      watchdogActive = false;
      watchdogEnergyJ = 0.0f;
    } else {
      // PI controller tuned for 0.6x..1.6x thermal mass and 0.6x..1.6x loss
      float error = targetTempC - tempC;
      if (error <= -0.5f) {
        dutyFraction = 0.0f;
        if (pidIntegral > 0.0f) pidIntegral = 0.0f;
      } else {
        const float kp = 0.35f;
        const float ki = 0.002f;
        if (fabsf(error) < 3.0f) {
          pidIntegral += error * dt_s;
          if (pidIntegral > 150.0f) pidIntegral = 150.0f;
          if (pidIntegral < -50.0f) pidIntegral = -50.0f;
        } else {
          pidIntegral = 0.0f;
        }
        dutyFraction = kp * error + ki * pidIntegral;
        if (dutyFraction > 1.0f) dutyFraction = 1.0f;
        if (dutyFraction < 0.0f) dutyFraction = 0.0f;
      }

      // Detached-probe energy watchdog
      if (tempC < (targetTempC - 1.5f) && dutyFraction > 0.5f) {
        if (!watchdogActive) {
          watchdogActive = true;
          watchdogStartTempC = tempC;
          watchdogEnergyJ = 0.0f;
        }
        watchdogEnergyJ += HEATER_WATTS * dutyFraction * dt_s;
        if (watchdogEnergyJ >= WATCHDOG_ENERGY_J) {
          if ((tempC - watchdogStartTempC) < WATCHDOG_MIN_RISE) {
            latchFault(FAULT_PROBE_DETACHED);
          } else {
            watchdogStartTempC = tempC;
            watchdogEnergyJ = 0.0f;
          }
        }
      } else if (tempC >= (targetTempC - 1.0f)) {
        watchdogActive = false;
        watchdogEnergyJ = 0.0f;
      }
    }

    digitalWrite(PIN_FAULT_LED, latchedFault != FAULT_NONE ? HIGH : LOW);
    digitalWrite(PIN_STIRRER, (lidClosed && latchedFault == FAULT_NONE) ? HIGH : LOW);

    if (now - lastOledMs >= OLED_PERIOD_MS) {
      lastOledMs = now;
      updateDisplay(tempC, rangeOk);
    }
  }

  // Time-proportioned SSR output
  unsigned long winElapsed = now - windowStartMs;
  if (winElapsed >= SSR_WINDOW_MS) {
    windowStartMs = (winElapsed >= 2UL * SSR_WINDOW_MS) ? now : (windowStartMs + SSR_WINDOW_MS);
    winElapsed = now - windowStartMs;
  }
  unsigned long onTimeMs = (unsigned long)(dutyFraction * SSR_WINDOW_MS);
  bool heaterOn = lidClosed && (latchedFault == FAULT_NONE) && (dutyFraction > 0.01f) && (winElapsed < onTimeMs);
  digitalWrite(PIN_HEATER, heaterOn ? HIGH : LOW);
}
