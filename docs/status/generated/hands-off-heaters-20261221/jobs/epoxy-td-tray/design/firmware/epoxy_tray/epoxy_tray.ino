#include <Arduino.h>
#include <EEPROM.h>
#include <math.h>

// Pin assignments (Arduino Uno Rev3 / ATmega328P)
const uint8_t PIN_HEATER     = 3;   // SSR control (active HIGH)
const uint8_t PIN_TEMP_PROBE = A0;  // 10k NTC + 10k pull-up to 5V
const uint8_t PIN_BTN_START  = 4;   // Start/Pause countdown timer (active LOW, INPUT_PULLUP)
const uint8_t PIN_BTN_ADJ    = 5;   // Adjust timer (+5 min) / Hold 1s to reset fault (active LOW, INPUT_PULLUP)
const uint8_t PIN_BUZZER     = 6;   // Active 5V piezo buzzer (active HIGH)
const uint8_t PIN_DISP_CLK   = 7;   // TM1637 4-digit 7-seg CLK
const uint8_t PIN_DISP_DIO   = 8;   // TM1637 4-digit 7-seg DIO

// EEPROM addresses for persistent settings
const int EE_MAGIC_ADDR  = 0;
const uint8_t EE_MAGIC   = 0xA5;
const int EE_SETPOINT    = 1;  // float (4 bytes, addresses 1..4)
const int EE_TIMER_MIN   = 5;  // uint16_t (2 bytes, addresses 5..6)

// Control parameters
const float TARGET_TEMP_C     = 57.5f;
const float HARD_MAX_TEMP_C   = 58.4f;
const float NOMINAL_DUTY      = 0.22f; // Steady-state baseline at 57.5 C / 35 C ambient
const float PROBE_MIN_V       = 0.15f; // Short to GND fault (< ~130 C)
const float PROBE_MAX_V       = 4.60f; // Open circuit / short to 5V fault (< ~ -25 C)
const float VCC_V             = 5.00f;
const float R_PULLUP_OHM      = 10000.0f;
const float NTC_R25_OHM       = 10000.0f;
const float NTC_BETA          = 3950.0f;

// Timing
const unsigned long SSR_TICK_MS   = 1100UL; // >= 1.1 s between SSR changes (<= 1 change/s in any 1 s window)
const unsigned long SAMPLE_MS     = 250UL;
const unsigned long DISPLAY_MS    = 500UL;
const unsigned long DEBOUNCE_MS   = 50UL;

// State
float setpointC = TARGET_TEMP_C;
uint16_t timerPresetMin = 15;
uint32_t timerRemainingMs = 15UL * 60000UL;
bool timerRunning = false;
bool timerDone = false;
bool heatingEnabled = true;

bool faultLatched = false;
uint8_t faultCode = 0; // 1=probe_range, 2=probe_drop, 3=probe_stall, 4=overtemp

float filteredTempC = 25.0f;
bool firstSample = true;
float dutyCycle = 0.0f;
float sigmaAcc = 0.0f;
bool ssrState = false;
bool firstSsrTick = true;

// PID state
float integralTerm = NOMINAL_DUTY;
float prevTempC = 25.0f;
float dTdtFilt = 0.0f;
unsigned long lastSampleMs = 0;
unsigned long lastSsrTickMs = 0;
unsigned long lastDisplayMs = 0;
unsigned long showTimerUntilMs = 0;
bool showTempOnDisp = true;

// Probe stall & sudden-drop detection
float peakHeatingTempC = 25.0f;
float windowBaseTempC = 25.0f;
unsigned long stallAccumMs = 0;
const int HIST_LEN = 15;
float tempHist[HIST_LEN];
uint8_t histIdx = 0;
uint8_t histCount = 0;
unsigned long lastHistMs = 0;

// Button debounce state
struct ButtonState {
  uint8_t pin;
  bool lastRaw;
  bool stable;
  unsigned long changedMs;
  unsigned long pressedMs;
  bool longHandled;
};

ButtonState btnStart = {PIN_BTN_START, HIGH, HIGH, 0, 0, false};
ButtonState btnAdj   = {PIN_BTN_ADJ,   HIGH, HIGH, 0, 0, false};

// 7-segment font (0-9, 'E', 'r', '-', ' ')
const uint8_t SEG_DIGITS[10] = {
  0x3F, 0x06, 0x5B, 0x4F, 0x66, 0x6D, 0x7D, 0x07, 0x7F, 0x6F
};
const uint8_t SEG_E = 0x79;
const uint8_t SEG_r = 0x50;
const uint8_t SEG_C = 0x39;
const uint8_t SEG_n = 0x54;
const uint8_t SEG_d = 0x5E;
const uint8_t SEG_BLANK = 0x00;

void tm1637BitDelay() {
  delayMicroseconds(5);
}

void tm1637Start() {
  pinMode(PIN_DISP_DIO, OUTPUT);
  digitalWrite(PIN_DISP_DIO, HIGH);
  digitalWrite(PIN_DISP_CLK, HIGH);
  tm1637BitDelay();
  digitalWrite(PIN_DISP_DIO, LOW);
  tm1637BitDelay();
  digitalWrite(PIN_DISP_CLK, LOW);
}

void tm1637Stop() {
  pinMode(PIN_DISP_DIO, OUTPUT);
  digitalWrite(PIN_DISP_CLK, LOW);
  tm1637BitDelay();
  digitalWrite(PIN_DISP_DIO, LOW);
  tm1637BitDelay();
  digitalWrite(PIN_DISP_CLK, HIGH);
  tm1637BitDelay();
  digitalWrite(PIN_DISP_DIO, HIGH);
}

void tm1637WriteByte(uint8_t b) {
  for (uint8_t i = 0; i < 8; i++) {
    digitalWrite(PIN_DISP_CLK, LOW);
    tm1637BitDelay();
    digitalWrite(PIN_DISP_DIO, (b & 0x01) ? HIGH : LOW);
    tm1637BitDelay();
    digitalWrite(PIN_DISP_CLK, HIGH);
    tm1637BitDelay();
    b >>= 1;
  }
  digitalWrite(PIN_DISP_CLK, LOW);
  pinMode(PIN_DISP_DIO, INPUT_PULLUP);
  tm1637BitDelay();
  digitalWrite(PIN_DISP_CLK, HIGH);
  tm1637BitDelay();
  digitalWrite(PIN_DISP_CLK, LOW);
  pinMode(PIN_DISP_DIO, OUTPUT);
}

void tm1637Show(uint8_t d0, uint8_t d1, uint8_t d2, uint8_t d3) {
  tm1637Start();
  tm1637WriteByte(0x40); // Auto-increment address
  tm1637Stop();

  tm1637Start();
  tm1637WriteByte(0xC0); // Start at digit 0
  tm1637WriteByte(d0);
  tm1637WriteByte(d1);
  tm1637WriteByte(d2);
  tm1637WriteByte(d3);
  tm1637Stop();

  tm1637Start();
  tm1637WriteByte(0x8A); // Display ON, medium-high brightness
  tm1637Stop();
}

void updateDisplay(unsigned long now) {
  if (faultLatched) {
    tm1637Show(SEG_E, SEG_r, SEG_BLANK, SEG_DIGITS[faultCode % 10]);
    return;
  }
  bool forceTimer = (now < showTimerUntilMs);
  if (timerDone && !showTempOnDisp && !forceTimer) {
    tm1637Show(SEG_E, SEG_n, SEG_d, SEG_BLANK);
    return;
  }
  if ((showTempOnDisp || !timerRunning) && !forceTimer) {
    int tempTenths = (int)roundf(filteredTempC * 10.0f);
    if (tempTenths < 0) tempTenths = 0;
    if (tempTenths > 999) tempTenths = 999;
    uint8_t d0 = SEG_DIGITS[(tempTenths / 100) % 10];
    uint8_t d1 = SEG_DIGITS[(tempTenths / 10) % 10] | 0x80; // Decimal point
    uint8_t d2 = SEG_DIGITS[tempTenths % 10];
    uint8_t d3 = SEG_C;
    tm1637Show(d0, d1, d2, d3);
  } else {
    uint32_t totalSec = (timerRemainingMs + 999UL) / 1000UL;
    uint16_t mins = totalSec / 60UL;
    uint16_t secs = totalSec % 60UL;
    if (mins > 99) mins = 99;
    tm1637Show(
      SEG_DIGITS[(mins / 10) % 10],
      SEG_DIGITS[mins % 10] | 0x80, // Colon on digit 1
      SEG_DIGITS[(secs / 10) % 10],
      SEG_DIGITS[secs % 10]
    );
  }
}

float readProbeVolts() {
  long sum = 0;
  for (int i = 0; i < 8; i++) {
    sum += analogRead(PIN_TEMP_PROBE);
  }
  float adc = sum / 8.0f;
  return (adc / 1023.0f) * VCC_V;
}

float voltsToTempC(float v) {
  if (v <= 0.01f) return 200.0f;
  if (v >= VCC_V - 0.01f) return -50.0f;
  float r_ntc = R_PULLUP_OHM * (v / (VCC_V - v));
  float invT = (1.0f / 298.15f) + (1.0f / NTC_BETA) * logf(r_ntc / NTC_R25_OHM);
  return (1.0f / invT) - 273.15f;
}

void setHeaterOutput(bool on) {
  if (faultLatched || !heatingEnabled) {
    digitalWrite(PIN_HEATER, LOW);
  } else {
    digitalWrite(PIN_HEATER, on ? HIGH : LOW);
  }
}

void latchFault(uint8_t code) {
  faultLatched = true;
  faultCode = code;
  dutyCycle = 0.0f;
  sigmaAcc = 0.0f;
  ssrState = false;
  setHeaterOutput(false);
  digitalWrite(PIN_BUZZER, HIGH);
}

void pollButton(ButtonState &b, unsigned long now, bool &shortPress, bool &longPress) {
  shortPress = false;
  longPress = false;
  bool raw = digitalRead(b.pin);
  if (raw != b.lastRaw) {
    b.lastRaw = raw;
    b.changedMs = now;
  }
  if ((now - b.changedMs) >= DEBOUNCE_MS && raw != b.stable) {
    b.stable = raw;
    if (b.stable == LOW) {
      b.pressedMs = now;
      b.longHandled = false;
    } else if (!b.longHandled) {
      shortPress = true;
    }
  }
  if (b.stable == LOW && !b.longHandled && (now - b.pressedMs) >= 1000UL) {
    b.longHandled = true;
    longPress = true;
  }
}

void handleButtons(unsigned long now) {
  bool sShort, sLong, aShort, aLong;
  pollButton(btnStart, now, sShort, sLong);
  pollButton(btnAdj, now, aShort, aLong);

  if (faultLatched) {
    if (aLong || sLong) {
      float v = readProbeVolts();
      if (v >= PROBE_MIN_V && v <= PROBE_MAX_V) {
        float t = voltsToTempC(v);
        if (t < HARD_MAX_TEMP_C) {
          faultLatched = false;
          faultCode = 0;
          filteredTempC = t;
          prevTempC = t;
          dTdtFilt = 0.0f;
          peakHeatingTempC = t;
          windowBaseTempC = t;
          stallAccumMs = 0;
          histCount = 0;
          integralTerm = NOMINAL_DUTY;
          sigmaAcc = 0.0f;
          ssrState = false;
          firstSsrTick = true;
          digitalWrite(PIN_BUZZER, LOW);
        }
      }
    }
    return;
  }

  if (timerDone && (sShort || aShort)) {
    timerDone = false;
    digitalWrite(PIN_BUZZER, LOW);
    timerRemainingMs = (uint32_t)timerPresetMin * 60000UL;
    return;
  }

  if (sLong && !timerRunning) {
    timerRemainingMs = (uint32_t)timerPresetMin * 60000UL;
    showTimerUntilMs = now + 2500UL;
    return;
  }

  if (sShort) {
    timerRunning = !timerRunning;
    if (timerRunning && timerRemainingMs == 0) {
      timerRemainingMs = (uint32_t)timerPresetMin * 60000UL;
    }
  }
  if (aShort && !timerRunning) {
    timerPresetMin += 5;
    if (timerPresetMin > 120) timerPresetMin = 5;
    timerRemainingMs = (uint32_t)timerPresetMin * 60000UL;
    showTimerUntilMs = now + 2500UL;
    EEPROM.put(EE_TIMER_MIN, timerPresetMin);
  }
}

void setup() {
  pinMode(PIN_HEATER, OUTPUT);
  digitalWrite(PIN_HEATER, LOW);
  pinMode(PIN_TEMP_PROBE, INPUT);
  pinMode(PIN_BTN_START, INPUT_PULLUP);
  pinMode(PIN_BTN_ADJ, INPUT_PULLUP);
  pinMode(PIN_BUZZER, OUTPUT);
  digitalWrite(PIN_BUZZER, LOW);
  pinMode(PIN_DISP_CLK, OUTPUT);
  pinMode(PIN_DISP_DIO, OUTPUT);

  if (EEPROM.read(EE_MAGIC_ADDR) == EE_MAGIC) {
    float sp = TARGET_TEMP_C;
    EEPROM.get(EE_SETPOINT, sp);
    if (sp >= 55.5f && sp <= 59.0f) setpointC = sp;
    uint16_t tm = 15;
    EEPROM.get(EE_TIMER_MIN, tm);
    if (tm >= 1 && tm <= 240) timerPresetMin = tm;
  } else {
    EEPROM.write(EE_MAGIC_ADDR, EE_MAGIC);
    EEPROM.put(EE_SETPOINT, setpointC);
    EEPROM.put(EE_TIMER_MIN, timerPresetMin);
  }
  timerRemainingMs = (uint32_t)timerPresetMin * 60000UL;
  lastSampleMs = millis() - SAMPLE_MS;
  lastSsrTickMs = millis();
  lastHistMs = millis();
  lastDisplayMs = millis();
}

void loop() {
  unsigned long now = millis();
  handleButtons(now);

  if (now - lastSampleMs >= SAMPLE_MS) {
    float dt = (now - lastSampleMs) / 1000.0f;
    lastSampleMs = now;

    float v = readProbeVolts();
    // 1. Immediate out-of-range check (broken wire or short)
    if (v < PROBE_MIN_V || v > PROBE_MAX_V) {
      latchFault(1);
    } else {
      float tC = voltsToTempC(v);
      if (firstSample) {
        filteredTempC = tC;
        prevTempC = tC;
        dTdtFilt = 0.0f;
        peakHeatingTempC = tC;
        windowBaseTempC = tC;
        firstSample = false;
      } else {
        filteredTempC = 0.7f * filteredTempC + 0.3f * tC;
      }

      // 2. Sudden/sustained drop while heater is driving >= 50% (probe fell off mass)
      if (dutyCycle >= 0.50f) {
        if (filteredTempC > peakHeatingTempC) {
          peakHeatingTempC = filteredTempC;
        }
        if ((peakHeatingTempC - filteredTempC) >= 1.8f) {
          latchFault(2);
        }
      } else {
        peakHeatingTempC = filteredTempC;
      }

      if (now - lastHistMs >= 1000UL) {
        lastHistMs = now;
        if (histCount == HIST_LEN && dutyCycle >= 0.50f) {
          float oldest = tempHist[histIdx];
          if ((oldest - filteredTempC) >= 1.8f) {
            latchFault(2);
          }
        }
        tempHist[histIdx] = filteredTempC;
        histIdx = (histIdx + 1) % HIST_LEN;
        if (histCount < HIST_LEN) histCount++;
      }

      // 3. Stalled heating check (probe detached at ambient before/during heat-up)
      if (!faultLatched && dutyCycle >= 0.90f && filteredTempC < (setpointC - 4.5f)) {
        if (stallAccumMs == 0) {
          windowBaseTempC = filteredTempC;
        }
        stallAccumMs += (unsigned long)(dt * 1000.0f);
        if (stallAccumMs >= 25000UL) {
          if ((filteredTempC - windowBaseTempC) < 0.35f) {
            latchFault(3);
          } else {
            windowBaseTempC = filteredTempC;
            stallAccumMs = 0;
          }
        }
      } else {
        stallAccumMs = 0;
      }

      // 4. Hard software over-temperature latch (runaway protection above 60 C)
      if (!faultLatched && filteredTempC >= 62.0f) {
        latchFault(4);
      }

      // 5. PID temperature regulation
      float raw_dTdt = (dt > 0.01f) ? ((filteredTempC - prevTempC) / dt) : 0.0f;
      dTdtFilt = 0.6f * dTdtFilt + 0.4f * raw_dTdt;

      if (faultLatched || !heatingEnabled || filteredTempC >= HARD_MAX_TEMP_C) {
        dutyCycle = 0.0f;
      } else {
        float err = setpointC - filteredTempC;

        if (err > 5.0f) {
          dutyCycle = 1.0f;
          integralTerm = NOMINAL_DUTY;
        } else {
          float kp = 0.42f;
          float ki = 0.025f;
          float kd = 2.60f;

          float pTerm = kp * err;
          float dTerm = -kd * dTdtFilt;
          float raw = pTerm + integralTerm + dTerm;

          if (fabsf(err) < 1.8f && fabsf(dTdtFilt) < 0.10f &&
              !((raw >= 1.0f && err > 0.0f) || (raw <= 0.0f && err < 0.0f))) {
            integralTerm += ki * err * dt;
            if (integralTerm > 0.50f) integralTerm = 0.50f;
            if (integralTerm < 0.05f) integralTerm = 0.05f;
          }
          dutyCycle = pTerm + integralTerm + dTerm;
          if (dutyCycle > 1.0f) dutyCycle = 1.0f;
          if (dutyCycle < 0.0f) dutyCycle = 0.0f;
        }
      }
      prevTempC = filteredTempC;
    }

    // Countdown timer update
    if (timerRunning && !faultLatched) {
      unsigned long stepMs = (unsigned long)(dt * 1000.0f);
      if (timerRemainingMs > stepMs) {
        timerRemainingMs -= stepMs;
      } else {
        timerRemainingMs = 0;
        timerRunning = false;
        timerDone = true;
      }
    }
  }

  // Front-panel display & buzzer refresh
  if (now - lastDisplayMs >= DISPLAY_MS) {
    lastDisplayMs = now;
    static uint8_t dispTick = 0;
    dispTick++;
    if ((dispTick % 4) == 0) {
      showTempOnDisp = !showTempOnDisp;
    }
    if (faultLatched) {
      digitalWrite(PIN_BUZZER, HIGH);
    } else if (timerDone) {
      digitalWrite(PIN_BUZZER, (dispTick & 0x01) ? HIGH : LOW);
    } else {
      digitalWrite(PIN_BUZZER, LOW);
    }
    updateDisplay(now);
  }

  // Sigma-delta SSR output (1.1 s tick -> at most 1 edge per 1.0 s window)
  if (firstSample || faultLatched || !heatingEnabled || filteredTempC >= HARD_MAX_TEMP_C) {
    ssrState = false;
    sigmaAcc = 0.0f;
    setHeaterOutput(false);
  } else if (firstSsrTick || (now - lastSsrTickMs >= SSR_TICK_MS)) {
    firstSsrTick = false;
    lastSsrTickMs = now;
    if (dutyCycle <= 0.005f) {
      ssrState = false;
      sigmaAcc = 0.0f;
    } else if (dutyCycle >= 0.995f) {
      ssrState = true;
      sigmaAcc = 0.0f;
    } else {
      sigmaAcc += dutyCycle;
      if (sigmaAcc >= 0.5f) {
        ssrState = true;
        sigmaAcc -= 1.0f;
      } else {
        ssrState = false;
      }
    }
    setHeaterOutput(ssrState);
  }
}
