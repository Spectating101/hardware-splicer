#include <Arduino.h>
#include <EEPROM.h>
#include <Wire.h>
#include <avr/pgmspace.h>
#include <math.h>
#include <stdio.h>

// Pin mapping (matches machine.json)
constexpr uint8_t PIN_HEATER = 3;
constexpr uint8_t PIN_TEMP_PROBE = A0;
constexpr uint8_t PIN_BTN_START = 2;
constexpr uint8_t PIN_BTN_MODE = 5;
constexpr uint8_t PIN_BTN_RESET = 4;

// Control constants
constexpr float TARGET_TEMP_C = 38.0f;
constexpr float OVERTEMP_LIMIT_C = 65.0f;
constexpr float HEATER_WATTS = 80.0f;
constexpr float VCC_V = 5.0f;
constexpr float R_PULLUP_OHM = 10000.0f;
constexpr float NTC_R0_OHM = 10000.0f;
constexpr float NTC_T0_K = 298.15f;
constexpr float NTC_BETA = 3950.0f;

// Probe valid voltage band (out of [0.25, 4.75] V => shorted or open wire)
constexpr float PROBE_V_MIN = 0.25f;
constexpr float PROBE_V_MAX = 4.75f;

// Timing
constexpr uint32_t CONTROL_PERIOD_MS = 50;
constexpr uint32_t SSR_WINDOW_MS = 1200;
constexpr uint32_t PROBE_FAULT_DEBOUNCE_MS = 300;
constexpr uint32_t TILT_DEBOUNCE_MS = 250;
constexpr uint32_t POWER_UP_GRACE_MS = 500;
constexpr float TILT_THRESHOLD_DEG = 35.0f;
constexpr float RUNAWAY_ENERGY_THRESHOLD_J = 900.0f;
constexpr float RUNAWAY_MIN_RISE_C = 0.20f;

// I2C addresses
constexpr uint8_t ADDR_SSD1306 = 0x3C;
constexpr uint8_t ADDR_MPU6050 = 0x68;

// EEPROM layout (persistent across power cuts)
constexpr uint32_t EEPROM_MAGIC = 0x52545731UL;
constexpr int EE_ADDR_MAGIC = 0x00;
constexpr int EE_ADDR_TIP_COUNT = 0x04;
constexpr int EE_ADDR_WRITE_IDX = 0x06;
constexpr int EE_ADDR_TIMER_PRESET = 0x08;
constexpr int EE_ADDR_LOG_BASE = 0x10;
constexpr uint8_t MAX_TIP_LOGS = 16;

struct TipLogEntry {
  uint32_t uptimeSec;
  int16_t tempTenthsC;
  int16_t tiltTenthsDeg;
};

enum FaultCode : uint8_t {
  FAULT_NONE = 0,
  FAULT_PROBE_RANGE = 1,
  FAULT_PROBE_DETACHED = 2,
  FAULT_OVERTEMP = 3,
  FAULT_TIPPED_OVER = 4
};

// State
FaultCode latchedFault = FAULT_NONE;
bool probeInRangeNow = false;
float currentTempC = 25.0f;
float currentVolts = 2.5f;
float currentTiltDeg = 0.0f;
bool imuOnline = false;

// PI controller state
float integralTerm = 0.0f;
float dutyCycle = 0.0f;
float windowDuty = 0.0f;
bool currentHeaterOn = false;
uint32_t windowStartMs = 0;
uint32_t lastControlMs = 0;

// Fault & runaway trackers
uint32_t probeBadSinceMs = 0;
bool probeBadTiming = false;
uint32_t tiltBadSinceMs = 0;
bool tiltBadTiming = false;
bool tiltOutOfRangeNow = false;

float runawayBaselineC = 0.0f;
float runawayEnergyJ = 0.0f;
bool runawayArmed = false;
bool tempEnteredSafeZone = false;
float hotStartPeakC = -100.0f;

// Timer & UI state
bool timerRunning = true;
uint32_t timerElapsedMs = 0;
uint16_t timerPresetMin = 0; // 0 = continuous hold
uint32_t lastTickMs = 0;
uint16_t tipCount = 0;
uint16_t logWriteIdx = 0;

// Button debounce
struct ButtonState {
  uint8_t pin;
  bool lastRaw;
  bool stable;
  uint32_t changedMs;
};
ButtonState btnStart{PIN_BTN_START, true, true, 0};
ButtonState btnMode{PIN_BTN_MODE, true, true, 0};
ButtonState btnReset{PIN_BTN_RESET, true, true, 0};

// Minimal 5x7 font subset for OLED text rendering (digits, ':', '.', '%', '-', space, letters)
struct Glyph5x7 {
  char ch;
  uint8_t col[5];
};

const Glyph5x7 FONT_5X7[] PROGMEM = {
  {' ', {0x00, 0x00, 0x00, 0x00, 0x00}},
  {'0', {0x3E, 0x51, 0x49, 0x45, 0x3E}},
  {'1', {0x00, 0x42, 0x7F, 0x40, 0x00}},
  {'2', {0x42, 0x61, 0x51, 0x49, 0x46}},
  {'3', {0x21, 0x41, 0x45, 0x4B, 0x31}},
  {'4', {0x18, 0x14, 0x12, 0x7F, 0x10}},
  {'5', {0x27, 0x45, 0x45, 0x45, 0x39}},
  {'6', {0x3C, 0x4A, 0x49, 0x49, 0x30}},
  {'7', {0x01, 0x71, 0x09, 0x05, 0x03}},
  {'8', {0x36, 0x49, 0x49, 0x49, 0x36}},
  {'9', {0x06, 0x49, 0x49, 0x29, 0x1E}},
  {':', {0x00, 0x36, 0x36, 0x00, 0x00}},
  {'.', {0x00, 0x60, 0x60, 0x00, 0x00}},
  {'%', {0x23, 0x13, 0x08, 0x64, 0x62}},
  {'-', {0x08, 0x08, 0x08, 0x08, 0x08}},
  {'A', {0x7E, 0x11, 0x11, 0x11, 0x7E}},
  {'B', {0x7F, 0x49, 0x49, 0x49, 0x36}},
  {'C', {0x3E, 0x41, 0x41, 0x41, 0x22}},
  {'D', {0x7F, 0x41, 0x41, 0x22, 0x1C}},
  {'E', {0x7F, 0x49, 0x49, 0x49, 0x41}},
  {'F', {0x7F, 0x09, 0x09, 0x09, 0x01}},
  {'G', {0x3E, 0x41, 0x49, 0x49, 0x7A}},
  {'H', {0x7F, 0x08, 0x08, 0x08, 0x7F}},
  {'I', {0x00, 0x41, 0x7F, 0x41, 0x00}},
  {'L', {0x7F, 0x40, 0x40, 0x40, 0x40}},
  {'M', {0x7F, 0x02, 0x0C, 0x02, 0x7F}},
  {'N', {0x7F, 0x04, 0x08, 0x10, 0x7F}},
  {'O', {0x3E, 0x41, 0x41, 0x41, 0x3E}},
  {'P', {0x7F, 0x09, 0x09, 0x09, 0x06}},
  {'R', {0x7F, 0x09, 0x19, 0x29, 0x46}},
  {'S', {0x46, 0x49, 0x49, 0x49, 0x31}},
  {'T', {0x01, 0x01, 0x7F, 0x01, 0x01}},
  {'U', {0x3F, 0x40, 0x40, 0x40, 0x3F}},
  {'V', {0x1F, 0x20, 0x40, 0x20, 0x1F}},
  {'W', {0x3F, 0x40, 0x38, 0x40, 0x3F}}
};

bool oledOnline = false;
uint32_t lastDisplayMs = 0;

void loadEepromState() {
  uint32_t magic = 0;
  EEPROM.get(EE_ADDR_MAGIC, magic);
  if (magic != EEPROM_MAGIC) {
    EEPROM.put(EE_ADDR_MAGIC, EEPROM_MAGIC);
    tipCount = 0;
    logWriteIdx = 0;
    timerPresetMin = 0;
    EEPROM.put(EE_ADDR_TIP_COUNT, tipCount);
    EEPROM.put(EE_ADDR_WRITE_IDX, logWriteIdx);
    EEPROM.put(EE_ADDR_TIMER_PRESET, timerPresetMin);
    TipLogEntry empty{0, 0, 0};
    for (uint8_t i = 0; i < MAX_TIP_LOGS; ++i) {
      EEPROM.put(EE_ADDR_LOG_BASE + i * sizeof(TipLogEntry), empty);
    }
  } else {
    EEPROM.get(EE_ADDR_TIP_COUNT, tipCount);
    EEPROM.get(EE_ADDR_WRITE_IDX, logWriteIdx);
    EEPROM.get(EE_ADDR_TIMER_PRESET, timerPresetMin);
    if (logWriteIdx >= MAX_TIP_LOGS) {
      logWriteIdx = 0;
    }
    if (tipCount > 0) {
      uint8_t entries = (tipCount < MAX_TIP_LOGS) ? static_cast<uint8_t>(tipCount) : MAX_TIP_LOGS;
      Serial.print(F("BOOT_TIP_LOGS total="));
      Serial.println(tipCount);
      for (uint8_t i = 0; i < entries; ++i) {
        TipLogEntry e{};
        EEPROM.get(EE_ADDR_LOG_BASE + i * sizeof(TipLogEntry), e);
        Serial.print(F("  #"));
        Serial.print(i);
        Serial.print(F(" t_s="));
        Serial.print(e.uptimeSec);
        Serial.print(F(" T_0.1C="));
        Serial.print(e.tempTenthsC);
        Serial.print(F(" tilt_0.1deg="));
        Serial.println(e.tiltTenthsDeg);
      }
    }
  }
}

void logTipOverEvent(float tempC, float tiltDeg) {
  TipLogEntry entry;
  entry.uptimeSec = millis() / 1000UL;
  entry.tempTenthsC = static_cast<int16_t>(roundf(tempC * 10.0f));
  entry.tiltTenthsDeg = static_cast<int16_t>(roundf(tiltDeg * 10.0f));
  EEPROM.put(EE_ADDR_LOG_BASE + logWriteIdx * sizeof(TipLogEntry), entry);
  tipCount++;
  logWriteIdx = (logWriteIdx + 1) % MAX_TIP_LOGS;
  EEPROM.put(EE_ADDR_TIP_COUNT, tipCount);
  EEPROM.put(EE_ADDR_WRITE_IDX, logWriteIdx);
  Serial.print(F("LOG_TIP_OVER count="));
  Serial.print(tipCount);
  Serial.print(F(" t_s="));
  Serial.print(entry.uptimeSec);
  Serial.print(F(" deg="));
  Serial.println(tiltDeg, 1);
}

void initMpu6050() {
  Wire.beginTransmission(ADDR_MPU6050);
  Wire.write(0x6B); // PWR_MGMT_1
  Wire.write(0x00); // Wake up
  imuOnline = (Wire.endTransmission() == 0);
  if (imuOnline) {
    Wire.beginTransmission(ADDR_MPU6050);
    Wire.write(0x1C); // ACCEL_CONFIG
    Wire.write(0x00); // +/- 2g full scale (16384 LSB/g)
    Wire.endTransmission();
  }
}

bool readTiltDeg(float &outDeg) {
  if (!imuOnline) {
    return false;
  }
  Wire.beginTransmission(ADDR_MPU6050);
  Wire.write(0x3B); // ACCEL_XOUT_H
  if (Wire.endTransmission(false) != 0) {
    return false;
  }
  uint8_t n = Wire.requestFrom(ADDR_MPU6050, static_cast<uint8_t>(6));
  if (n != 6) {
    return false;
  }
  uint16_t rx = static_cast<uint16_t>(Wire.read()) << 8; rx |= static_cast<uint16_t>(Wire.read());
  uint16_t ry = static_cast<uint16_t>(Wire.read()) << 8; ry |= static_cast<uint16_t>(Wire.read());
  uint16_t rz = static_cast<uint16_t>(Wire.read()) << 8; rz |= static_cast<uint16_t>(Wire.read());
  int16_t ax = static_cast<int16_t>(rx);
  int16_t ay = static_cast<int16_t>(ry);
  int16_t az = static_cast<int16_t>(rz);
  float fx = static_cast<float>(ax) / 16384.0f;
  float fy = static_cast<float>(ay) / 16384.0f;
  float fz = static_cast<float>(az) / 16384.0f;
  float mag = sqrtf(fx * fx + fy * fy + fz * fz);
  if (mag < 0.5f || mag > 2.0f) {
    return false;
  }
  float cosTheta = fz / mag;
  if (cosTheta > 1.0f) cosTheta = 1.0f;
  if (cosTheta < -1.0f) cosTheta = -1.0f;
  outDeg = acosf(cosTheta) * (180.0f / 3.14159265f);
  return true;
}

void oledCmd(uint8_t cmd) {
  Wire.beginTransmission(ADDR_SSD1306);
  Wire.write(0x00);
  Wire.write(cmd);
  Wire.endTransmission();
}

void initOled() {
  Wire.beginTransmission(ADDR_SSD1306);
  if (Wire.endTransmission() != 0) {
    oledOnline = false;
    return;
  }
  oledOnline = true;
  const uint8_t initSeq[] = {
    0xAE, 0xD5, 0x80, 0xA8, 0x3F, 0xD3, 0x00, 0x40,
    0x8D, 0x14, 0x20, 0x00, 0xA1, 0xC8, 0xDA, 0x12,
    0x81, 0xCF, 0xD9, 0xF1, 0xDB, 0x40, 0xA4, 0xA6, 0xAF
  };
  for (uint8_t c : initSeq) {
    oledCmd(c);
  }
  for (uint8_t page = 0; page < 8; ++page) {
    oledCmd(0x21); oledCmd(0); oledCmd(127);
    oledCmd(0x22); oledCmd(page); oledCmd(page);
    for (uint8_t col = 0; col < 128; col += 16) {
      Wire.beginTransmission(ADDR_SSD1306);
      Wire.write(0x40);
      for (uint8_t k = 0; k < 16; ++k) {
        Wire.write(0x00);
      }
      Wire.endTransmission();
    }
  }
}

void oledDrawLine(uint8_t page, const char *text) {
  oledCmd(0x21); oledCmd(0); oledCmd(127);
  oledCmd(0x22); oledCmd(page); oledCmd(page);
  uint8_t colWritten = 0;
  uint8_t idx = 0;
  while (colWritten < 126) {
    char c = text[idx];
    if (c == '\0') {
      break;
    }
    idx++;
    const uint8_t count = sizeof(FONT_5X7) / sizeof(FONT_5X7[0]);
    uint8_t found = 0;
    for (uint8_t g = 0; g < count; ++g) {
      if (static_cast<char>(pgm_read_byte(&FONT_5X7[g].ch)) == c) {
        found = g;
        break;
      }
    }
    Wire.beginTransmission(ADDR_SSD1306);
    Wire.write(0x40);
    for (uint8_t k = 0; k < 5; ++k) {
      Wire.write(pgm_read_byte(&FONT_5X7[found].col[k]));
    }
    Wire.write(0x00);
    Wire.endTransmission();
    colWritten += 6;
  }
  while (colWritten < 128) {
    uint8_t chunk = (128 - colWritten > 16) ? 16 : (128 - colWritten);
    Wire.beginTransmission(ADDR_SSD1306);
    Wire.write(0x40);
    for (uint8_t i = 0; i < chunk; ++i) {
      Wire.write(0x00);
    }
    Wire.endTransmission();
    colWritten += chunk;
  }
}

void updateDisplay(uint32_t nowMs) {
  if (nowMs - lastDisplayMs < 500) {
    return;
  }
  lastDisplayMs = nowMs;
  uint32_t sec = timerElapsedMs / 1000UL;
  if (oledOnline) {
    char line[24];
    int16_t t10 = static_cast<int16_t>(roundf(currentTempC * 10.0f));
    const char *sign = (t10 < 0) ? "-" : "";
    int16_t at10 = abs(t10);
    snprintf(line, sizeof(line), "T:%s%d.%dC SET:38.0C", sign, at10 / 10, at10 % 10);
    oledDrawLine(0, line);

    uint16_t mins = static_cast<uint16_t>(sec / 60UL);
    uint8_t secs = static_cast<uint8_t>(sec % 60UL);
    const char *tState = !timerRunning ? "PAUSE" : ((timerPresetMin > 0 && mins >= timerPresetMin) ? "DONE" : "RUN");
    snprintf(line, sizeof(line), "TMR:%02u:%02u %s", mins, secs, tState);
    oledDrawLine(2, line);

    const char *fltStr = "NONE";
    if (latchedFault == FAULT_PROBE_RANGE) fltStr = "PRB-RNG";
    else if (latchedFault == FAULT_PROBE_DETACHED) fltStr = "PRB-DET";
    else if (latchedFault == FAULT_OVERTEMP) fltStr = "OVERTMP";
    else if (latchedFault == FAULT_TIPPED_OVER) fltStr = "TIP-LOG";
    snprintf(line, sizeof(line), "TIPS:%u FLT:%s", tipCount, fltStr);
    oledDrawLine(4, line);

    snprintf(line, sizeof(line), "PWR:%3d%%", static_cast<int>(dutyCycle * 100.0f));
    oledDrawLine(6, line);
  }
  Serial.print(F("T="));
  Serial.print(currentTempC, 2);
  Serial.print(F("C SET="));
  Serial.print(TARGET_TEMP_C, 1);
  Serial.print(F("C DUTY="));
  Serial.print(static_cast<int>(dutyCycle * 100.0f));
  Serial.print(F("% TMR="));
  Serial.print(sec);
  Serial.print(F("s TIPS="));
  Serial.print(tipCount);
  Serial.print(F(" FLT="));
  Serial.println(static_cast<uint8_t>(latchedFault));
}

bool pollButtonPress(ButtonState &b, uint32_t nowMs) {
  bool raw = digitalRead(b.pin);
  if (raw != b.lastRaw) {
    b.lastRaw = raw;
    b.changedMs = nowMs;
  }
  if ((nowMs - b.changedMs) >= 30 && raw != b.stable) {
    b.stable = raw;
    if (!b.stable) { // active low press
      return true;
    }
  }
  return false;
}

float readProbeTemperature(float &outVolts, bool &outInRange) {
  int raw = analogRead(PIN_TEMP_PROBE);
  outVolts = static_cast<float>(raw) * (VCC_V / 1023.0f);
  if (outVolts < PROBE_V_MIN || outVolts > PROBE_V_MAX) {
    outInRange = false;
    return currentTempC;
  }
  outInRange = true;
  float rNtc = R_PULLUP_OHM * (outVolts / (VCC_V - outVolts));
  float invT = (1.0f / NTC_T0_K) + (1.0f / NTC_BETA) * logf(rNtc / NTC_R0_OHM);
  return (1.0f / invT) - 273.15f;
}

void setup() {
  pinMode(PIN_HEATER, OUTPUT);
  digitalWrite(PIN_HEATER, LOW);
  pinMode(PIN_BTN_START, INPUT_PULLUP);
  pinMode(PIN_BTN_MODE, INPUT_PULLUP);
  pinMode(PIN_BTN_RESET, INPUT_PULLUP);

  Serial.begin(115200);
  Wire.begin();
  Wire.setClock(400000UL);
#ifdef WIRE_HAS_TIMEOUT
  Wire.setWireTimeout(3000, true);
#endif
  loadEepromState();
  initMpu6050();
  initOled();

  uint32_t nowMs = millis();
  windowStartMs = nowMs;
  lastControlMs = nowMs;
  lastTickMs = nowMs;
}

void loop() {
  uint32_t nowMs = millis();

  // Handle buttons
  bool timerExpiredNow = (timerPresetMin > 0) && (timerElapsedMs >= static_cast<uint32_t>(timerPresetMin) * 60000UL);
  if (pollButtonPress(btnStart, nowMs)) {
    if (timerExpiredNow) {
      timerElapsedMs = 0;
      timerRunning = true;
    } else {
      timerRunning = !timerRunning;
    }
  }
  if (pollButtonPress(btnMode, nowMs)) {
    timerPresetMin = (timerPresetMin + 30) % 150; // 0, 30, 60, 90, 120 min
    EEPROM.put(EE_ADDR_TIMER_PRESET, timerPresetMin);
  }
  if (pollButtonPress(btnReset, nowMs)) {
    // Clear latched fault only if cause is gone
    bool tmpRange = false;
    float tmpV = 0.0f;
    float tmpT = readProbeTemperature(tmpV, tmpRange);
    float tmpTilt = 0.0f;
    bool tiltOk = !imuOnline || (readTiltDeg(tmpTilt) && (tmpTilt <= TILT_THRESHOLD_DEG));
    if (tmpRange && tiltOk && tmpT < OVERTEMP_LIMIT_C - 2.0f) {
      latchedFault = FAULT_NONE;
      runawayArmed = false;
      runawayEnergyJ = 0.0f;
      integralTerm = 0.0f;
      hotStartPeakC = -100.0f;
      tempEnteredSafeZone = false;
    }
  }

  // Timer progression
  if (timerRunning && latchedFault == FAULT_NONE && !timerExpiredNow) {
    timerElapsedMs += (nowMs - lastTickMs);
  }
  lastTickMs = nowMs;

  // Control loop at 10 Hz
  if ((nowMs - lastControlMs) >= CONTROL_PERIOD_MS) {
    float dt = static_cast<float>(nowMs - lastControlMs) / 1000.0f;
    lastControlMs = nowMs;

    currentTempC = readProbeTemperature(currentVolts, probeInRangeNow);

    // 1. Immediate gating on probe range (faults.md: do not act on bad reading before debounce)
    if (!probeInRangeNow) {
      dutyCycle = 0.0f;
      digitalWrite(PIN_HEATER, LOW);
      if (nowMs >= POWER_UP_GRACE_MS) {
        if (!probeBadTiming) {
          probeBadTiming = true;
          probeBadSinceMs = nowMs;
        } else if ((nowMs - probeBadSinceMs) >= PROBE_FAULT_DEBOUNCE_MS) {
          latchedFault = FAULT_PROBE_RANGE;
        }
      }
    } else {
      probeBadTiming = false;
    }

    // 2. Over-temperature software safety cutoff (allow hot start to cool cleanly without false latch)
    if (probeInRangeNow) {
      if (currentTempC < OVERTEMP_LIMIT_C - 2.0f) {
        tempEnteredSafeZone = true;
      }
      if (currentTempC >= OVERTEMP_LIMIT_C) {
        dutyCycle = 0.0f;
        digitalWrite(PIN_HEATER, LOW);
        if (hotStartPeakC < -50.0f) {
          hotStartPeakC = currentTempC;
        }
        if (nowMs >= POWER_UP_GRACE_MS && (tempEnteredSafeZone || currentTempC > hotStartPeakC + 0.5f)) {
          latchedFault = FAULT_OVERTEMP;
        }
      }
    }

    // 3. Tip-over check via MPU-6050 (debounced latch/log, immediate gate)
    float deg = 0.0f;
    if (readTiltDeg(deg)) {
      currentTiltDeg = deg;
      tiltOutOfRangeNow = (deg > TILT_THRESHOLD_DEG);
      if (tiltOutOfRangeNow) {
        if (nowMs >= POWER_UP_GRACE_MS) {
          if (!tiltBadTiming) {
            tiltBadTiming = true;
            tiltBadSinceMs = nowMs;
          } else if ((nowMs - tiltBadSinceMs) >= TILT_DEBOUNCE_MS && latchedFault != FAULT_TIPPED_OVER) {
            latchedFault = FAULT_TIPPED_OVER;
            logTipOverEvent(currentTempC, deg);
          }
        }
      } else {
        tiltBadTiming = false;
      }
    } else {
      tiltOutOfRangeNow = false;
    }

    // 4. Timer expiration check (if preset > 0)
    bool timerExpired = (timerPresetMin > 0) && (timerElapsedMs >= static_cast<uint32_t>(timerPresetMin) * 60000UL);

    // 5. PI Temperature Control + Detached-Probe Runaway Check
    if (latchedFault != FAULT_NONE || !probeInRangeNow || tiltOutOfRangeNow || timerExpired) {
      dutyCycle = 0.0f;
      digitalWrite(PIN_HEATER, LOW);
      runawayArmed = false;
      runawayEnergyJ = 0.0f;
    } else {
      float err = TARGET_TEMP_C - currentTempC;
      constexpr float KP = 0.55f;
      constexpr float KI = 0.012f;
      float pTerm = KP * err;
      if (err > -2.5f && err < 1.5f) {
        float nextI = integralTerm + KI * err * dt;
        if (nextI < 0.0f) nextI = 0.0f;
        if (nextI > 0.45f) nextI = 0.45f;
        integralTerm = nextI;
      }
      float rawDuty = pTerm + integralTerm;
      if (rawDuty < 0.0f) rawDuty = 0.0f;
      if (rawDuty > 1.0f) rawDuty = 1.0f;
      dutyCycle = rawDuty;

      // Thermal runaway / detached-probe check
      if (dutyCycle >= 0.40f && currentTempC < (TARGET_TEMP_C - 0.8f)) {
        if (!runawayArmed) {
          runawayArmed = true;
          runawayBaselineC = currentTempC;
          runawayEnergyJ = 0.0f;
        } else {
          if (currentTempC >= runawayBaselineC + RUNAWAY_MIN_RISE_C) {
            runawayBaselineC = currentTempC;
            runawayEnergyJ = 0.0f;
          } else {
            runawayEnergyJ += currentHeaterOn ? (HEATER_WATTS * dt) : 0.0f;
            if (runawayEnergyJ >= RUNAWAY_ENERGY_THRESHOLD_J) {
              latchedFault = FAULT_PROBE_DETACHED;
              dutyCycle = 0.0f;
              currentHeaterOn = false;
              digitalWrite(PIN_HEATER, LOW);
            }
          }
        }
      } else {
        runawayArmed = false;
        runawayEnergyJ = 0.0f;
      }
    }
  }

  // Time-proportional SSR drive (1200 ms window, duty latched per window to prevent mid-window chatter)
  uint32_t winElapsed = nowMs - windowStartMs;
  if (winElapsed >= SSR_WINDOW_MS) {
    windowStartMs = nowMs;
    winElapsed = 0;
    windowDuty = dutyCycle;
    if (windowDuty < 0.02f) windowDuty = 0.0f;
    if (windowDuty > 0.98f) windowDuty = 1.0f;
  }
  bool timerExpiredGate = (timerPresetMin > 0) && (timerElapsedMs >= static_cast<uint32_t>(timerPresetMin) * 60000UL);
  bool heaterOn = (latchedFault == FAULT_NONE) && probeInRangeNow && !tiltOutOfRangeNow && !timerExpiredGate && (currentTempC < OVERTEMP_LIMIT_C) && (winElapsed < static_cast<uint32_t>(windowDuty * SSR_WINDOW_MS));
  currentHeaterOn = heaterOn;
  digitalWrite(PIN_HEATER, heaterOn ? HIGH : LOW);

  updateDisplay(nowMs);
}
