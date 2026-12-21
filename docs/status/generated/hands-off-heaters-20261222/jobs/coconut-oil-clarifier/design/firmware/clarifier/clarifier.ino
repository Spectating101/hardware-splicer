#include <Arduino.h>
#include <Wire.h>
#include <math.h>

// Pin definitions (Arduino Uno Rev3, ATmega328P, 5V logic)
static const uint8_t PIN_TEMP_PROBE  = A0; // 10k pull-up to 5V, 10k NTC B3950 to GND
static const uint8_t PIN_HEATER      = 3;  // Solid-state relay control (active HIGH)
static const uint8_t PIN_LID_SWITCH  = 4;  // NC microswitch to GND w/ pull-up (HIGH = open)
static const uint8_t PIN_STIRRER     = 5;  // 12V stirrer MOSFET gate (active HIGH)
static const uint8_t PIN_RED_LED     = 6;  // 12V red warning light MOSFET gate (active HIGH)
static const uint8_t PIN_FAULT_RESET = 7;  // Momentary NO pushbutton to GND w/ pull-up (LOW = pressed)

// I2C 16x2 LCD (PCF8574 backpack at 0x27)
static const uint8_t LCD_ADDR = 0x27;
static const uint8_t LCD_BL   = 0x08;
static const uint8_t LCD_EN   = 0x04;
static const uint8_t LCD_RS   = 0x01;

// Thermal & safety parameters
static const float WORKING_TEMP_C    = 57.5f;
static const float HARD_CUTOFF_C     = 59.0f;
static const float PROBE_VOLT_MIN    = 0.50f; // ~84 C (below = shorted/overtemp sensor fault)
static const float PROBE_VOLT_MAX    = 3.50f; // ~4.5 C (above = open/loose wire fault)
static const float PROBE_TEMP_MIN_C  = 12.0f; // Below 12 C impossible in Penang; treat as fault
static const float PROBE_TEMP_MAX_C  = 80.0f; // Above 80 C treat as overtemp/fault

static const float NTC_R25_OHM       = 10000.0f;
static const float NTC_BETA_K        = 3950.0f;
static const float SERIES_R_OHM      = 10000.0f;
static const float VREF_V            = 5.0f;

static const uint32_t CONTROL_PERIOD_MS = 200UL;
static const uint32_t SSR_WINDOW_MS     = 2000UL;
static const uint32_t LID_DEBOUNCE_MS   = 100UL;
static const uint32_t RESET_DEBOUNCE_MS = 50UL;
static const uint32_t LOOSE_WINDOW_MS   = 35000UL;
static const float    LOOSE_MIN_RISE_C  = 0.12f;
static const float    LOOSE_DROP_C      = 2.0f;
static const uint32_t RAPID_DROP_MS     = 10000UL;
static const float    RAPID_DROP_C      = 1.5f;

// State variables
static bool     lcdPresent        = false;
static uint32_t lastLcdProbeMs    = 0;
static bool     sensorFault       = false;
static bool     lidOpen           = false;
static bool     lidRawPrev        = false;
static uint32_t lidDebounceStart  = 0;
static bool     resetRawPrev      = false;
static bool     resetPressed      = false;
static bool     resetPrevPressed  = false;
static uint32_t resetDebounceStart = 0;

static float    integralTerm      = 0.0f;
static float    heaterDuty        = 0.0f;
static uint32_t ssrWindowStart    = 0;
static uint32_t lastControlMs     = 0;
static uint32_t lastLcdMs         = 0;

static bool     looseWatchActive  = false;
static uint32_t looseWindowStart  = 0;
static float    looseRefTempC     = 0.0f;
static float    maxTempWhileHeat  = -100.0f;
static bool     rapidInit         = false;
static uint32_t rapidWindowStart  = 0;
static float    rapidRefTempC     = 0.0f;

// Minimal PCF8574 I2C 16x2 LCD helpers (no external library needed)
static bool lcdProbeBus() {
  pinMode(A4, INPUT_PULLUP);
  pinMode(A5, INPUT_PULLUP);
  delayMicroseconds(50);
  if (digitalRead(A4) == LOW || digitalRead(A5) == LOW) {
    return false;
  }
  Wire.begin();
#ifdef WIRE_HAS_TIMEOUT
  Wire.setWireTimeout(3000, true);
  Wire.clearWireTimeoutFlag();
#endif
  Wire.beginTransmission(LCD_ADDR);
  uint8_t err = Wire.endTransmission();
#ifdef WIRE_HAS_TIMEOUT
  if (Wire.getWireTimeoutFlag()) {
    Wire.clearWireTimeoutFlag();
    return false;
  }
#endif
  return (err == 0);
}

static void lcdWriteExpander(uint8_t data) {
  if (!lcdPresent) return;
  Wire.beginTransmission(LCD_ADDR);
  Wire.write(data | LCD_BL);
  uint8_t err = Wire.endTransmission();
#ifdef WIRE_HAS_TIMEOUT
  if (Wire.getWireTimeoutFlag()) {
    Wire.clearWireTimeoutFlag();
    lcdPresent = false;
    return;
  }
#endif
  if (err != 0) {
    lcdPresent = false;
  }
}

static void lcdPulseEnable(uint8_t data) {
  if (!lcdPresent) return;
  lcdWriteExpander(data | LCD_EN);
  delayMicroseconds(1);
  lcdWriteExpander(data & ~LCD_EN);
  delayMicroseconds(50);
}

static void lcdWrite4Bits(uint8_t nibble, uint8_t mode) {
  if (!lcdPresent) return;
  uint8_t val = (nibble & 0xF0) | mode;
  lcdWriteExpander(val);
  lcdPulseEnable(val);
}

static void lcdSend(uint8_t val, uint8_t mode) {
  if (!lcdPresent) return;
  lcdWrite4Bits(val & 0xF0, mode);
  lcdWrite4Bits((val << 4) & 0xF0, mode);
}

static void lcdInit() {
  lastLcdProbeMs = millis();
  lcdPresent = lcdProbeBus();
  if (!lcdPresent) return;
  delay(50);
  lcdWrite4Bits(0x30, 0); delay(5);
  lcdWrite4Bits(0x30, 0); delay(5);
  lcdWrite4Bits(0x30, 0); delay(1);
  lcdWrite4Bits(0x20, 0); // 4-bit mode
  lcdSend(0x28, 0);       // 2 lines, 5x8 font
  lcdSend(0x0C, 0);       // Display ON, cursor OFF
  lcdSend(0x06, 0);       // Entry mode increment
  lcdSend(0x01, 0);       // Clear
  delay(2);
}

static void lcdSetCursor(uint8_t col, uint8_t row) {
  uint8_t rowOffsets[2] = {0x00, 0x40};
  lcdSend(0x80 | (col + rowOffsets[row & 0x01]), 0);
}

static void lcdPrintPadded(const char *str) {
  for (uint8_t i = 0; i < 16; ++i) {
    char c = str[i];
    if (c == '\0') {
      for (; i < 16; ++i) lcdSend(' ', LCD_RS);
      break;
    }
    lcdSend((uint8_t)c, LCD_RS);
  }
}

static bool readTempC(float &outTempC, float &outVolts) {
  int raw = analogRead(PIN_TEMP_PROBE);
  outVolts = ((float)raw) * (VREF_V / 1023.0f);

  // Check controller pin electrical limits first (broken wire -> 5V, short -> 0V)
  if (outVolts < PROBE_VOLT_MIN || outVolts > PROBE_VOLT_MAX) {
    return false;
  }

  float rNtc = SERIES_R_OHM * outVolts / (VREF_V - outVolts);
  if (rNtc <= 10.0f) {
    return false;
  }
  float invT = (1.0f / 298.15f) + (logf(rNtc / NTC_R25_OHM) / NTC_BETA_K);
  outTempC = (1.0f / invT) - 273.15f;

  if (outTempC < PROBE_TEMP_MIN_C || outTempC > PROBE_TEMP_MAX_C) {
    return false;
  }
  return true;
}

void setup() {
  pinMode(PIN_HEATER, OUTPUT);
  digitalWrite(PIN_HEATER, LOW);
  pinMode(PIN_STIRRER, OUTPUT);
  digitalWrite(PIN_STIRRER, LOW);
  pinMode(PIN_RED_LED, OUTPUT);
  digitalWrite(PIN_RED_LED, LOW);

  pinMode(PIN_LID_SWITCH, INPUT_PULLUP);
  pinMode(PIN_FAULT_RESET, INPUT_PULLUP);

  delay(100); // Short power-up grace for analog reference stabilization
  lcdInit();

  uint32_t now = millis();
  ssrWindowStart = now;
  lastControlMs  = now;
  lastLcdMs      = now;
  lidRawPrev      = (digitalRead(PIN_LID_SWITCH) == HIGH);
  lidOpen         = lidRawPrev;
  resetRawPrev    = (digitalRead(PIN_FAULT_RESET) == LOW);
  resetPressed    = resetRawPrev;
  resetPrevPressed = resetPressed;
}

void loop() {
  uint32_t now = millis();

  // 1. Debounce lid switch (HIGH = lid open) and fault reset button (LOW = pressed)
  bool lidRaw = (digitalRead(PIN_LID_SWITCH) == HIGH);
  if (lidRaw != lidRawPrev) {
    lidRawPrev = lidRaw;
    lidDebounceStart = now;
  } else if ((uint32_t)(now - lidDebounceStart) >= LID_DEBOUNCE_MS) {
    lidOpen = lidRaw;
  }

  bool resetRaw = (digitalRead(PIN_FAULT_RESET) == LOW);
  if (resetRaw != resetRawPrev) {
    resetRawPrev = resetRaw;
    resetDebounceStart = now;
  } else if ((uint32_t)(now - resetDebounceStart) >= RESET_DEBOUNCE_MS) {
    resetPressed = resetRaw;
  }
  bool resetRisingEdge = (resetPressed && !resetPrevPressed);
  resetPrevPressed = resetPressed;

  // 2. Read temperature probe and check immediate range fault EVERY scan
  float tempC = 0.0f;
  float volts = 0.0f;
  bool probeInRange = readTempC(tempC, volts);

  if (!probeInRange) {
    sensorFault = true;
    heaterDuty = 0.0f;
    digitalWrite(PIN_HEATER, LOW);
  }

  // 3. Operator reset clears latched fault only on a fresh press and when cause is gone
  if (sensorFault && probeInRange && resetRisingEdge) {
    sensorFault = false;
    looseWatchActive = false;
    maxTempWhileHeat = tempC;
    rapidInit = false;
    integralTerm = 0.0f;
  }

  // 4. Control step at fixed 200 ms interval
  if ((uint32_t)(now - lastControlMs) >= CONTROL_PERIOD_MS) {
    float dtS = (float)(now - lastControlMs) / 1000.0f;
    lastControlMs = now;

    if (sensorFault || !probeInRange) {
      heaterDuty = 0.0f;
      integralTerm = 0.0f;
      looseWatchActive = false;
      rapidInit = false;
    } else {
      // Loose-probe detection:
      // (a) Rapid cooling drop (> 1.5 C within 10 s) catches probe falling off even at idle/low duty
      if (!rapidInit) {
        rapidInit = true;
        rapidWindowStart = now;
        rapidRefTempC = tempC;
      } else {
        if ((rapidRefTempC - tempC) >= RAPID_DROP_C) {
          sensorFault = true;
          heaterDuty = 0.0f;
        } else if (tempC > rapidRefTempC || (uint32_t)(now - rapidWindowStart) >= RAPID_DROP_MS) {
          rapidWindowStart = now;
          rapidRefTempC = tempC;
        }
      }

      // (b) Sudden drop while actively heating
      if (!sensorFault && heaterDuty > 0.1f) {
        if (tempC > maxTempWhileHeat) {
          maxTempWhileHeat = tempC;
        } else if ((maxTempWhileHeat - tempC) >= LOOSE_DROP_C) {
          sensorFault = true;
          heaterDuty = 0.0f;
        }
      } else {
        maxTempWhileHeat = tempC;
      }

      // (c) Stalled reading during sustained full-power demand below 54 C
      if (!sensorFault && heaterDuty >= 0.90f && tempC < 54.0f) {
        if (!looseWatchActive) {
          looseWatchActive = true;
          looseWindowStart = now;
          looseRefTempC = tempC;
        } else if ((tempC - looseRefTempC) >= LOOSE_MIN_RISE_C) {
          looseWindowStart = now;
          looseRefTempC = tempC;
        } else if ((uint32_t)(now - looseWindowStart) >= LOOSE_WINDOW_MS) {
          sensorFault = true;
          heaterDuty = 0.0f;
        }
      } else {
        looseWatchActive = false;
      }

      // PI temperature controller if still healthy
      if (!sensorFault) {
        if (tempC >= HARD_CUTOFF_C) {
          heaterDuty = 0.0f;
          integralTerm = 0.0f;
        } else {
          float err = WORKING_TEMP_C - tempC;
          if (err > 1.5f) {
            // Fast warm-up below 56.0 C (100% continuous SSR ON past 55.0 C); avoid integral windup
            heaterDuty = 1.0f;
            integralTerm = 0.0f;
          } else {
            float pTerm = 0.45f * err;
            integralTerm += 0.0018f * err * dtS;
            if (integralTerm > 0.30f) integralTerm = 0.30f;
            if (integralTerm < 0.0f)  integralTerm = 0.0f;
            heaterDuty = pTerm + integralTerm;
            if (heaterDuty > 1.0f) heaterDuty = 1.0f;
            if (heaterDuty < 0.0f) heaterDuty = 0.0f;
          }
        }
      }
    }
  }

  // 5. Drive SSR time-proportioned heater output (immediately LOW on any fault)
  if (sensorFault || !probeInRange || heaterDuty <= 0.001f) {
    digitalWrite(PIN_HEATER, LOW);
  } else {
    uint32_t elapsed = (uint32_t)(now - ssrWindowStart);
    if (elapsed >= SSR_WINDOW_MS) {
      ssrWindowStart = now;
      elapsed = 0;
    }
    uint32_t onMs = (uint32_t)(heaterDuty * (float)SSR_WINDOW_MS);
    digitalWrite(PIN_HEATER, (elapsed < onMs) ? HIGH : LOW);
  }

  // 6. Drive stirrer (runs when healthy and lid is closed)
  digitalWrite(PIN_STIRRER, (!sensorFault && !lidOpen) ? HIGH : LOW);

  // 7. Flash red warning light when lid is left open or sensor fault
  if (lidOpen || sensorFault) {
    bool flashOn = ((now / 250UL) % 2UL) == 0UL;
    digitalWrite(PIN_RED_LED, flashOn ? HIGH : LOW);
  } else {
    digitalWrite(PIN_RED_LED, LOW);
  }

  // 8. Update 16x2 status display every 500 ms
  if ((uint32_t)(now - lastLcdMs) >= 500UL) {
    lastLcdMs = now;
    if (!lcdPresent && (uint32_t)(now - lastLcdProbeMs) >= 10000UL) {
      lcdInit();
    }
    if (lcdPresent) {
      char line1[17];
      char line2[17];
      if (sensorFault) {
        snprintf(line1, sizeof(line1), "FAULT: PROBE    ");
        snprintf(line2, sizeof(line2), "HEATER OFF      ");
      } else {
        int tTenths = (int)(tempC * 10.0f + 0.5f);
        if (tTenths < 0) tTenths = 0;
        int tInt = tTenths / 10;
        int tDec = tTenths % 10;
        const char *mode = (heaterDuty > 0.05f) ? "HEAT" : "HOLD";
        snprintf(line1, sizeof(line1), "OIL:%2d.%1dC [%s]", tInt, tDec, mode);
        if (lidOpen) {
          snprintf(line2, sizeof(line2), "LID OPEN! RED!  ");
        } else {
          snprintf(line2, sizeof(line2), "STIR:ON LID:CLS ");
        }
      }
      lcdSetCursor(0, 0);
      lcdPrintPadded(line1);
      lcdSetCursor(0, 1);
      lcdPrintPadded(line2);
    }
  }
}
