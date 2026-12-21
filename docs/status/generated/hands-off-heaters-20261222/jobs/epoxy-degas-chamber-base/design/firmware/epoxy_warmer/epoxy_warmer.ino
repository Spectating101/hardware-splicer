// Epoxy Cup Heated Base Plate Controller (Arduino Uno R3, ATmega328P)
// Target: Hold 52.0 C, absolute ceiling < 68.0 C, immediate sensor-dropout cutoff,
// configurable countdown timer persisted in EEPROM.

#include <Arduino.h>
#include <EEPROM.h>
#include <Wire.h>

// Pin Assignments
static const uint8_t PIN_HEATER          = 9;   // PWM output to IRLZ44N MOSFET gate (220R series, 10k pulldown)
static const uint8_t PIN_TEMP_PROBE      = A0;  // 10k pull-up to 5V, 10k NTC (B=3950) to GND
static const uint8_t PIN_BTN_START_PAUSE = 2;   // Active LOW (INPUT_PULLUP)
static const uint8_t PIN_BTN_TIMER_INC   = 3;   // Active LOW (INPUT_PULLUP)
static const uint8_t PIN_BTN_RESET       = 4;   // Active LOW (INPUT_PULLUP)
static const uint8_t PIN_BUZZER          = 8;   // Active 5V piezo buzzer

// Thermal & Safety Constants
static const float SETPOINT_C            = 52.0f;
static const float SOFT_CUTOFF_C         = 53.8f;  // Immediate 0% heater above this
static const float HARD_OVERTEMP_C       = 67.0f;  // Latching fault strictly below 68.0 C
static const float PROBE_V_MIN           = 0.32f;  // < 0.32 V => >96 C or short to GND
static const float PROBE_V_MAX           = 3.80f;  // > 3.80 V => <1 C or open wire to 5V
static const float NTC_R_PULLUP          = 10000.0f;
static const float NTC_R25               = 10000.0f;
static const float NTC_BETA              = 3950.0f;
static const float V_REF                 = 5.0f;

// Detached-probe / open-heater watchdog
static const float    WATCHDOG_MIN_DUTY  = 0.65f;
static const float    WATCHDOG_MAX_TEMP  = 49.0f;
static const float    WATCHDOG_MIN_RISE  = 0.55f;
static const uint32_t WATCHDOG_WINDOW_MS = 18000UL;
static const float    RAPID_DROP_C       = 2.8f;   // Physically impossible plate drop in 2s => fallen off

// EEPROM Layout (ATmega328P internal EEPROM)
static const int      EEPROM_ADDR_MAGIC  = 0x0000; // 1 byte: 0xA5
static const int      EEPROM_ADDR_TIMER  = 0x0001; // 2 bytes: uint16_t minutes
static const uint8_t  EEPROM_MAGIC       = 0xA5;
static const uint16_t DEFAULT_TIMER_MIN  = 60;
static const uint16_t MIN_TIMER_MIN      = 15;
static const uint16_t MAX_TIMER_MIN      = 180;
static const uint16_t TIMER_STEP_MIN     = 15;

// Fault Codes
enum FaultCode : uint8_t {
  FAULT_NONE            = 0,
  FAULT_SENSOR_RANGE    = 1,
  FAULT_OVERTEMP        = 2,
  FAULT_SENSOR_DETACHED = 3
};

// State
static FaultCode fault = FAULT_NONE;
static bool      running = true;       // Starts active on power-up for autonomous bench/degas operation
static bool      timerDone = false;
static uint16_t  timerPresetMin = DEFAULT_TIMER_MIN;
static uint32_t  timerRemainingMs = (uint32_t)DEFAULT_TIMER_MIN * 60000UL;

static float     filtTempC = 25.0f;
static float     prevTempC = 25.0f;
static float     prev2sTempC = 25.0f;
static uint32_t  last2sCheckMs = 0;
static float     integralTerm = 0.0f;
static float     duty = 0.0f;

static bool      watchdogActive = false;
static float     watchdogRefTempC = 0.0f;
static uint32_t  watchdogStartMs = 0;

static uint32_t  lastControlMs = 0;
static uint32_t  lastDisplayMs = 0;
static bool      oledPresent = false;

// Button debounce state
struct ButtonState {
  uint8_t  pin;
  bool     stableState;
  bool     lastRead;
  uint32_t lastChangeMs;
};
static ButtonState btnStart = {PIN_BTN_START_PAUSE, HIGH, HIGH, 0};
static ButtonState btnTimer = {PIN_BTN_TIMER_INC,   HIGH, HIGH, 0};
static ButtonState btnReset = {PIN_BTN_RESET,       HIGH, HIGH, 0};

static void setHeaterDuty(float d) {
  if (d <= 0.0f || fault != FAULT_NONE || !running || timerDone) {
    duty = 0.0f;
    analogWrite(PIN_HEATER, 0);
    digitalWrite(PIN_HEATER, LOW);
    return;
  }
  if (d >= 1.0f) {
    duty = 1.0f;
    analogWrite(PIN_HEATER, 255);
    return;
  }
  duty = d;
  analogWrite(PIN_HEATER, (int)(d * 255.0f + 0.5f));
}

static void latchFault(FaultCode code) {
  fault = code;
  setHeaterDuty(0.0f);
  digitalWrite(PIN_BUZZER, HIGH);
}

static bool readProbe(float &outTempC, float &outVolts) {
  // Average 4 rapid samples to reject high-frequency switching noise
  uint32_t sum = 0;
  for (uint8_t i = 0; i < 4; ++i) {
    sum += (uint32_t)analogRead(PIN_TEMP_PROBE);
  }
  float adc = (float)sum * 0.25f;
  outVolts = (adc / 1023.0f) * V_REF;

  if (outVolts < PROBE_V_MIN || outVolts > PROBE_V_MAX) {
    return false;
  }

  float rNtc = NTC_R_PULLUP * outVolts / (V_REF - outVolts);
  float invT = (1.0f / 298.15f) + (1.0f / NTC_BETA) * log(rNtc / NTC_R25);
  outTempC = (1.0f / invT) - 273.15f;
  return true;
}

static uint16_t loadTimerFromEEPROM() {
  if (EEPROM.read(EEPROM_ADDR_MAGIC) == EEPROM_MAGIC) {
    uint16_t val = 0;
    EEPROM.get(EEPROM_ADDR_TIMER, val);
    if (val >= MIN_TIMER_MIN && val <= MAX_TIMER_MIN) {
      return val;
    }
  }
  EEPROM.update(EEPROM_ADDR_MAGIC, EEPROM_MAGIC);
  EEPROM.put(EEPROM_ADDR_TIMER, DEFAULT_TIMER_MIN);
  return DEFAULT_TIMER_MIN;
}

static void saveTimerToEEPROM(uint16_t mins) {
  EEPROM.update(EEPROM_ADDR_MAGIC, EEPROM_MAGIC);
  EEPROM.put(EEPROM_ADDR_TIMER, mins);
}

static bool pollButtonPressed(ButtonState &b, uint32_t nowMs) {
  bool r = digitalRead(b.pin);
  if (r != b.lastRead) {
    b.lastRead = r;
    b.lastChangeMs = nowMs;
  }
  if ((nowMs - b.lastChangeMs) >= 50UL && r != b.stableState) {
    b.stableState = r;
    if (b.stableState == LOW) {
      return true;
    }
  }
  return false;
}

static void initOledIfPresent() {
  // Only activate Wire if external I2C pull-ups keep SDA & SCL high; prevents AVR TWI hang without OLED
  pinMode(A4, INPUT);
  pinMode(A5, INPUT);
  delayMicroseconds(50);
  if (digitalRead(A4) == HIGH && digitalRead(A5) == HIGH) {
    Wire.begin();
    Wire.beginTransmission(0x3C);
    if (Wire.endTransmission() == 0) {
      oledPresent = true;
      static const uint8_t initSeq[] = {
        0xAE, 0xD5, 0x80, 0xA8, 0x3F, 0xD3, 0x00, 0x40,
        0x8D, 0x14, 0x20, 0x00, 0xA1, 0xC8, 0xDA, 0x12,
        0x81, 0xCF, 0xD9, 0xF1, 0xDB, 0x40, 0xA4, 0xA6, 0xAF
      };
      Wire.beginTransmission(0x3C);
      Wire.write(0x00);
      for (uint8_t i = 0; i < sizeof(initSeq); ++i) {
        Wire.write(initSeq[i]);
      }
      Wire.endTransmission();
    }
  }
}

static void updateDisplay(uint32_t nowMs) {
  if (!oledPresent || (nowMs - lastDisplayMs) < 500UL) {
    return;
  }
  lastDisplayMs = nowMs;
  // Minimal status heartbeat over I2C (real OLED text framebuffer handled by UI module in field firmware)
  Wire.beginTransmission(0x3C);
  Wire.write(0x00);
  Wire.write(fault == FAULT_NONE ? 0xA6 : 0xA7); // Invert display on fault
  Wire.endTransmission();
}

void setup() {
  pinMode(PIN_HEATER, OUTPUT);
  digitalWrite(PIN_HEATER, LOW);
  analogWrite(PIN_HEATER, 0);

  pinMode(PIN_BUZZER, OUTPUT);
  digitalWrite(PIN_BUZZER, LOW);

  pinMode(PIN_BTN_START_PAUSE, INPUT_PULLUP);
  pinMode(PIN_BTN_TIMER_INC, INPUT_PULLUP);
  pinMode(PIN_BTN_RESET, INPUT_PULLUP);

  timerPresetMin = loadTimerFromEEPROM();
  timerRemainingMs = (uint32_t)timerPresetMin * 60000UL;

  initOledIfPresent();

  // Brief ADC stabilization grace with heater forced OFF
  delay(150);
  float t0 = 0.0f, v0 = 0.0f;
  if (!readProbe(t0, v0)) {
    latchFault(FAULT_SENSOR_RANGE);
  } else if (t0 >= HARD_OVERTEMP_C) {
    latchFault(FAULT_OVERTEMP);
  } else {
    filtTempC = t0;
    prevTempC = t0;
    prev2sTempC = t0;
  }

  uint32_t now = millis();
  lastControlMs = now;
  last2sCheckMs = now;
  lastDisplayMs = now;
}

void loop() {
  uint32_t nowMs = millis();

  // Handle user buttons (debounced)
  if (pollButtonPressed(btnReset, nowMs)) {
    if (timerDone) {
      digitalWrite(PIN_BUZZER, LOW);
    }
    float tCheck = 0.0f, vCheck = 0.0f;
    if (readProbe(tCheck, vCheck) && tCheck < (HARD_OVERTEMP_C - 5.0f)) {
      fault = FAULT_NONE;
      digitalWrite(PIN_BUZZER, LOW);
      integralTerm = 0.0f;
      watchdogActive = false;
      filtTempC = tCheck;
      prevTempC = tCheck;
      prev2sTempC = tCheck;
    }
  }

  if (pollButtonPressed(btnStart, nowMs)) {
    if (timerDone) {
      timerDone = false;
      timerRemainingMs = (uint32_t)timerPresetMin * 60000UL;
      running = true;
      digitalWrite(PIN_BUZZER, LOW);
    } else {
      running = !running;
      if (!running) {
        setHeaterDuty(0.0f);
        watchdogActive = false;
      }
    }
  }

  if (pollButtonPressed(btnTimer, nowMs)) {
    timerPresetMin += TIMER_STEP_MIN;
    if (timerPresetMin > MAX_TIMER_MIN) {
      timerPresetMin = MIN_TIMER_MIN;
    }
    saveTimerToEEPROM(timerPresetMin);
    timerRemainingMs = (uint32_t)timerPresetMin * 60000UL;
    timerDone = false;
  }

  // Control loop every 100 ms
  uint32_t dtMs = nowMs - lastControlMs;
  if (dtMs < 100UL) {
    return;
  }
  lastControlMs = nowMs;
  float dtS = (float)dtMs * 0.001f;

  // Immediate sensor reading & fault check BEFORE acting on reading
  float rawTempC = 0.0f, volts = 0.0f;
  if (!readProbe(rawTempC, volts)) {
    latchFault(FAULT_SENSOR_RANGE);
    updateDisplay(nowMs);
    return;
  }

  if (rawTempC >= HARD_OVERTEMP_C) {
    latchFault(FAULT_OVERTEMP);
    updateDisplay(nowMs);
    return;
  }

  // Low-pass filter for derivative stability
  filtTempC = 0.7f * filtTempC + 0.3f * rawTempC;

  // Sudden temperature plunge check (sensor fell off hot plate)
  if ((nowMs - last2sCheckMs) >= 2000UL) {
    if (running && !timerDone && fault == FAULT_NONE) {
      if ((prev2sTempC - rawTempC) >= RAPID_DROP_C) {
        latchFault(FAULT_SENSOR_DETACHED);
        updateDisplay(nowMs);
        return;
      }
    }
    prev2sTempC = rawTempC;
    last2sCheckMs = nowMs;
  }

  // Countdown timer update
  if (running && !timerDone && fault == FAULT_NONE) {
    if (timerRemainingMs <= dtMs) {
      timerRemainingMs = 0;
      timerDone = true;
      setHeaterDuty(0.0f);
      digitalWrite(PIN_BUZZER, HIGH);
      updateDisplay(nowMs);
      return;
    }
    timerRemainingMs -= dtMs;
  }

  if (fault != FAULT_NONE || !running || timerDone) {
    setHeaterDuty(0.0f);
    watchdogActive = false;
    prevTempC = filtTempC;
    updateDisplay(nowMs);
    return;
  }

  // Detached-probe / open-heater watchdog when commanding high power below setpoint
  if (duty >= WATCHDOG_MIN_DUTY && rawTempC < WATCHDOG_MAX_TEMP) {
    if (!watchdogActive) {
      watchdogActive = true;
      watchdogRefTempC = rawTempC;
      watchdogStartMs = nowMs;
    } else if ((nowMs - watchdogStartMs) >= WATCHDOG_WINDOW_MS) {
      if ((rawTempC - watchdogRefTempC) < WATCHDOG_MIN_RISE) {
        latchFault(FAULT_SENSOR_DETACHED);
        updateDisplay(nowMs);
        return;
      }
      watchdogRefTempC = rawTempC;
      watchdogStartMs = nowMs;
    }
  } else {
    watchdogActive = false;
  }

  // Soft ceiling guard: force 0% if plate is already hot (e.g. hot restart)
  if (rawTempC >= SOFT_CUTOFF_C) {
    integralTerm = 0.0f;
    setHeaterDuty(0.0f);
    prevTempC = filtTempC;
    updateDisplay(nowMs);
    return;
  }

  // PID Regulation toward 52.0 C
  float err = SETPOINT_C - rawTempC;
  float dTdt = (filtTempC - prevTempC) / dtS;
  prevTempC = filtTempC;

  const float kp = 0.16f;
  const float ki = 0.0040f;
  const float kd = 1.20f;

  // Integrate only close to setpoint with anti-windup clamp
  if (err > -2.0f && err < 2.5f) {
    integralTerm += ki * err * dtS;
    if (integralTerm > 0.40f) integralTerm = 0.40f;
    if (integralTerm < 0.0f)  integralTerm = 0.0f;
  } else if (err <= -2.0f) {
    integralTerm = 0.0f;
  }

  float cmd = kp * err + integralTerm - kd * dTdt;
  if (cmd < 0.0f) cmd = 0.0f;
  if (cmd > 1.0f) cmd = 1.0f;

  setHeaterDuty(cmd);
  updateDisplay(nowMs);
}
