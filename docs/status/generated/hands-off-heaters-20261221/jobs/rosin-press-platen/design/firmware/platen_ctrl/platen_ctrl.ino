#include <Arduino.h>
#include <EEPROM.h>
#include <SoftwareSerial.h>
#include <math.h>

// --- Pin Assignments (Arduino Uno R3, 5V logic, 0-5V ADC) ---
static const uint8_t PIN_HEATER      = 3;   // D3: SSR control (HIGH = heat)
static const uint8_t PIN_TILT_SW     = 4;   // D4: Tip-over switch (INPUT_PULLUP: HIGH = upright, LOW = tipped)
static const uint8_t PIN_BTN_TIMER   = 5;   // D5: Extraction timer start/stop (INPUT_PULLUP, active LOW)
static const uint8_t PIN_BTN_RESET   = 6;   // D6: Fault reset button (INPUT_PULLUP, active LOW)
static const uint8_t PIN_LED_STATUS  = 7;   // D7: Status LED (steady = ready/92C, blink = heating/timer)
static const uint8_t PIN_LED_FAULT   = 8;   // D8: Fault LED (HIGH = latched fault)
static const uint8_t PIN_BUZZER      = 9;   // D9: Active 5V piezo alarm / timer-done buzzer
static const uint8_t PIN_BT_RX       = 10;  // D10: HC-05 TX -> Uno RX (9600 baud)
static const uint8_t PIN_BT_TX       = 11;  // D11: Uno TX -> HC-05 RX (via 1k/2k 3.3V divider)
static const uint8_t PIN_TEMP_PROBE  = A0;  // A0: 10k NTC (B=3950) with 1.5k pull-up to 5V

static SoftwareSerial btSerial(PIN_BT_RX, PIN_BT_TX);

// --- Process & Safety Constants ---
static const float SETPOINT_C            = 92.0f;
static const float OVERTEMP_TRIP_C       = 140.0f;
static const float NTC_R_PULL_OHM        = 1500.0f;
static const float NTC_R0_OHM            = 10000.0f;
static const float NTC_BETA_K            = 3950.0f;
static const float NTC_T0_K              = 298.15f;

// Valid ADC counts for 10k NTC + 1.5k pull-up (-16C..185C roughly 1005..60)
static const int   ADC_RAW_MIN_VALID     = 60;    // < 0.29 V => shorted / >185 C
static const int   ADC_RAW_MAX_VALID     = 1005;  // > 4.91 V => open wire / <-16 C

// Detached probe / thermal runaway check
static const unsigned long RUNAWAY_WINDOW_MS      = 6000UL;
static const float RUNAWAY_MIN_RISE_C             = 0.5f;
static const float RUNAWAY_DUTY_THRESH            = 0.65f;
static const unsigned long DROP_FAULT_MIN_HOLD_MS = 800UL;
static const float DROP_FAULT_MIN_DROP_C          = 0.5f;
static const float DROP_FAULT_DUTY_THRESH         = 0.30f;
static const float DROP_FAULT_BELOW_C             = SETPOINT_C - 0.8f;
static const unsigned long BAND_DROP_HOLD_MS      = 400UL;
static const float BAND_DROP_BELOW_C              = SETPOINT_C - 8.0f;

// Time-proportioned SSR window (1.2 s fixed period, latched once per window => <= 1.67 changes/s)
static const unsigned long SSR_WINDOW_MS          = 1200UL;
static const unsigned long SSR_MIN_PULSE_MS       = 50UL;

// Debounce intervals
static const unsigned long PROBE_FAULT_DEBOUNCE_MS = 200UL;
static const unsigned long TILT_DEBOUNCE_MS        = 150UL;
static const unsigned long BTN_DEBOUNCE_MS         = 50UL;

// PID parameters (tuned for 300W heater, 520 J/K nominal, 0.6x..1.6x mass/loss, 2s lag)
static const float PID_KP       = 0.28f;
static const float PID_KI       = 0.022f;
static const float PID_KD       = 0.65f;
static const float PID_I_MAX    = 0.28f;
static const float PID_I_BAND_C = 8.0f;

// --- Fault Codes ---
enum FaultCode : uint8_t {
  FAULT_NONE            = 0,
  FAULT_TIP_OVER        = 1,
  FAULT_PROBE_OPEN      = 2,
  FAULT_PROBE_SHORT     = 3,
  FAULT_OVERTEMP        = 4,
  FAULT_THERMAL_RUNAWAY = 5
};

// --- EEPROM Layout (ATmega328P 1KB EEPROM) ---
static const int EE_ADDR_MAGIC       = 0x00; // 0xA5
static const int EE_ADDR_VERSION     = 0x01; // 0x01
static const int EE_ADDR_TIMER_SEC_L = 0x02; // uint16_t timer duration (default 120s)
static const int EE_ADDR_TIMER_SEC_H = 0x03;
static const int EE_ADDR_LOG_HEAD    = 0x04; // next write slot 0..15
static const int EE_ADDR_LOG_COUNT   = 0x05; // valid entries 0..16
static const int EE_ADDR_LOG_BASE    = 0x10; // 16 entries * 8 bytes (0x10..0x8F)
static const uint8_t EE_LOG_MAX      = 16;

struct FaultLogEntry {
  uint8_t  code;
  uint32_t uptime_s;
  int16_t  temp_dx10;
  uint8_t  flags;
};

// --- State ---
static FaultCode latchedFault = FAULT_NONE;
static bool probeFaultPending = false;
static unsigned long probeBadSinceMs = 0;
static bool tiltFaultPending = false;
static unsigned long tiltBadSinceMs = 0;

static float pidIntegral = 0.0f;
static float prevTempC = 25.0f;
static float derivFiltered = 0.0f;
static bool  derivInit = false;
static float heaterDuty = 0.0f;

static unsigned long runawayStartMs = 0;
static float runawayStartTempC = 0.0f;
static bool runawayTracking = false;

static unsigned long dropStartMs = 0;
static float dropPeakTempC = 0.0f;
static bool dropTracking = false;

static bool reachedOperatingBand = false;
static bool bandDropPending = false;
static unsigned long bandDropSinceMs = 0;

static unsigned long ssrWindowStartMs = 0;
static unsigned long ssrWindowOnMs = 0;
static bool ssrWindowInit = false;
static bool controlInit = false;

static uint16_t timerPresetSec = 120;
static bool timerRunning = false;
static unsigned long timerEndMs = 0;
static unsigned long buzzerEndMs = 0;
static bool buzzerActive = false;

static unsigned long lastControlMs = 0;
static unsigned long lastTelemetryMs = 0;

static char cmdBuf[24];
static uint8_t cmdLen = 0;

// --- Helpers ---
static void eepromInit() {
  if (EEPROM.read(EE_ADDR_MAGIC) != 0xA5 || EEPROM.read(EE_ADDR_VERSION) != 0x01) {
    EEPROM.write(EE_ADDR_MAGIC, 0xA5);
    EEPROM.write(EE_ADDR_VERSION, 0x01);
    EEPROM.write(EE_ADDR_TIMER_SEC_L, 120 & 0xFF);
    EEPROM.write(EE_ADDR_TIMER_SEC_H, (120 >> 8) & 0xFF);
    EEPROM.write(EE_ADDR_LOG_HEAD, 0);
    EEPROM.write(EE_ADDR_LOG_COUNT, 0);
  }
  uint16_t saved = EEPROM.read(EE_ADDR_TIMER_SEC_L) | (uint16_t(EEPROM.read(EE_ADDR_TIMER_SEC_H)) << 8);
  if (saved >= 10 && saved <= 1800) {
    timerPresetSec = saved;
  }
}

static void writeFaultLog(FaultCode code, float tempC) {
  FaultLogEntry entry;
  entry.code = static_cast<uint8_t>(code);
  entry.uptime_s = millis() / 1000UL;
  long tx10 = lroundf(tempC * 10.0f);
  if (tx10 < -32768L) tx10 = -32768L;
  if (tx10 > 32767L) tx10 = 32767L;
  entry.temp_dx10 = static_cast<int16_t>(tx10);
  entry.flags = timerRunning ? 0x01 : 0x00;

  uint8_t head = EEPROM.read(EE_ADDR_LOG_HEAD) % EE_LOG_MAX;
  uint8_t cnt = EEPROM.read(EE_ADDR_LOG_COUNT);
  int addr = EE_ADDR_LOG_BASE + int(head) * 8;
  const uint8_t *p = reinterpret_cast<const uint8_t *>(&entry);
  for (uint8_t i = 0; i < sizeof(FaultLogEntry); ++i) {
    EEPROM.update(addr + i, p[i]);
  }
  EEPROM.update(EE_ADDR_LOG_HEAD, (head + 1) % EE_LOG_MAX);
  if (cnt < EE_LOG_MAX) {
    EEPROM.update(EE_ADDR_LOG_COUNT, cnt + 1);
  }
}

static void sendBoth(const char *s) {
  Serial.println(s);
  btSerial.println(s);
}

static void dumpFaultLog() {
  uint8_t head = EEPROM.read(EE_ADDR_LOG_HEAD) % EE_LOG_MAX;
  uint8_t cnt = EEPROM.read(EE_ADDR_LOG_COUNT);
  if (cnt > EE_LOG_MAX) cnt = EE_LOG_MAX;
  char buf[48];
  snprintf(buf, sizeof(buf), "LOG_COUNT:%u", static_cast<unsigned>(cnt));
  sendBoth(buf);
  for (uint8_t i = 0; i < cnt; ++i) {
    uint8_t idx = (head + EE_LOG_MAX - 1 - i) % EE_LOG_MAX;
    int addr = EE_ADDR_LOG_BASE + int(idx) * 8;
    FaultLogEntry entry;
    uint8_t *p = reinterpret_cast<uint8_t *>(&entry);
    for (uint8_t b = 0; b < sizeof(FaultLogEntry); ++b) {
      p[b] = EEPROM.read(addr + b);
    }
    snprintf(buf, sizeof(buf), "LOG:%u,%lu,%s%d.%d,%u",
             static_cast<unsigned>(entry.code),
             static_cast<unsigned long>(entry.uptime_s),
             entry.temp_dx10 < 0 ? "-" : "",
             abs(entry.temp_dx10) / 10,
             abs(entry.temp_dx10) % 10,
             static_cast<unsigned>(entry.flags));
    sendBoth(buf);
  }
}

static void tripFault(FaultCode code, float tempC) {
  digitalWrite(PIN_HEATER, LOW);
  heaterDuty = 0.0f;
  timerRunning = false;
  if (latchedFault == FAULT_NONE) {
    latchedFault = code;
    writeFaultLog(code, tempC);
    buzzerActive = true;
    buzzerEndMs = millis() + 2000UL;
    char buf[40];
    long t10 = lroundf(tempC * 10.0f);
    long at10 = labs(t10);
    snprintf(buf, sizeof(buf), "FAULT_LATCHED:%u,T=%s%ld.%ld",
             static_cast<unsigned>(code), t10 < 0 ? "-" : "", at10 / 10L, at10 % 10L);
    sendBoth(buf);
  }
}

static float rawToTempC(int raw) {
  if (raw <= 0) return 999.0f;
  if (raw >= 1023) return -273.15f;
  float rNtc = NTC_R_PULL_OHM * float(raw) / float(1023 - raw);
  float invT = (1.0f / NTC_T0_K) + (logf(rNtc / NTC_R0_OHM) / NTC_BETA_K);
  return (1.0f / invT) - 273.15f;
}

static void handleSerialCommand(const char *cmd, unsigned long now) {
  if (strcmp(cmd, "START") == 0) {
    if (latchedFault == FAULT_NONE) {
      timerRunning = true;
      timerEndMs = now + uint32_t(timerPresetSec) * 1000UL;
    }
  } else if (strcmp(cmd, "STOP") == 0) {
    timerRunning = false;
  } else if (strcmp(cmd, "LOG?") == 0) {
    dumpFaultLog();
  } else if (strncmp(cmd, "TMR:", 4) == 0) {
    long sec = atol(cmd + 4);
    if (sec >= 10 && sec <= 1800) {
      timerPresetSec = static_cast<uint16_t>(sec);
      EEPROM.update(EE_ADDR_TIMER_SEC_L, timerPresetSec & 0xFF);
      EEPROM.update(EE_ADDR_TIMER_SEC_H, (timerPresetSec >> 8) & 0xFF);
    }
  }
}

void setup() {
  pinMode(PIN_HEATER, OUTPUT);
  digitalWrite(PIN_HEATER, LOW);

  pinMode(PIN_TILT_SW, INPUT_PULLUP);
  pinMode(PIN_BTN_TIMER, INPUT_PULLUP);
  pinMode(PIN_BTN_RESET, INPUT_PULLUP);
  pinMode(PIN_LED_STATUS, OUTPUT);
  pinMode(PIN_LED_FAULT, OUTPUT);
  pinMode(PIN_BUZZER, OUTPUT);

  digitalWrite(PIN_LED_STATUS, LOW);
  digitalWrite(PIN_LED_FAULT, LOW);
  digitalWrite(PIN_BUZZER, LOW);

  Serial.begin(115200);
  btSerial.begin(9600);
  eepromInit();
  const unsigned long t0 = millis();
  lastControlMs = t0;
  lastTelemetryMs = t0;
  ssrWindowStartMs = t0;
}

void loop() {
  const unsigned long now = millis();

  // 1. Read sensors
  const int rawAdc = analogRead(PIN_TEMP_PROBE);
  const bool probeInRangeNow = (rawAdc >= ADC_RAW_MIN_VALID && rawAdc <= ADC_RAW_MAX_VALID);
  const float tempC = rawToTempC(rawAdc);
  const bool tippedNow = (digitalRead(PIN_TILT_SW) == LOW);

  // 2. Immediate hardware-safe gating (never act on out-of-range reading; debounce alarm)
  if (!probeInRangeNow) {
    digitalWrite(PIN_HEATER, LOW);
    heaterDuty = 0.0f;
    if (!probeFaultPending) {
      probeFaultPending = true;
      probeBadSinceMs = now;
    } else if (now - probeBadSinceMs >= PROBE_FAULT_DEBOUNCE_MS) {
      tripFault(rawAdc > ADC_RAW_MAX_VALID ? FAULT_PROBE_OPEN : FAULT_PROBE_SHORT, tempC);
    }
  } else {
    probeFaultPending = false;
  }

  if (tippedNow) {
    digitalWrite(PIN_HEATER, LOW);
    heaterDuty = 0.0f;
    if (!tiltFaultPending) {
      tiltFaultPending = true;
      tiltBadSinceMs = now;
    } else if (now - tiltBadSinceMs >= TILT_DEBOUNCE_MS) {
      tripFault(FAULT_TIP_OVER, tempC);
    }
  } else {
    tiltFaultPending = false;
  }

  if (probeInRangeNow && tempC >= OVERTEMP_TRIP_C) {
    tripFault(FAULT_OVERTEMP, tempC);
  }

  // 3. Fault reset button (clears latched fault ONLY when all fault causes are gone)
  static bool prevResetPressed = false;
  static bool resetBtnPending = false;
  static unsigned long resetPressMs = 0;
  bool resetPressed = (digitalRead(PIN_BTN_RESET) == LOW);
  if (resetPressed && !prevResetPressed) {
    resetBtnPending = true;
    resetPressMs = now;
  }
  if (!resetPressed) {
    resetBtnPending = false;
  }
  if (resetBtnPending && (now - resetPressMs >= BTN_DEBOUNCE_MS)) {
    resetBtnPending = false;
    if (latchedFault != FAULT_NONE && probeInRangeNow && !tippedNow && tempC < (OVERTEMP_TRIP_C - 5.0f)) {
      latchedFault = FAULT_NONE;
      pidIntegral = 0.0f;
      derivInit = false;
      runawayTracking = false;
      dropTracking = false;
      reachedOperatingBand = false;
      bandDropPending = false;
      buzzerActive = false;
      sendBoth("FAULT_CLEARED");
    }
  }
  prevResetPressed = resetPressed;

  // 4. Timer button & serial commands
  static bool prevTimerBtn = false;
  static bool timerBtnPending = false;
  static unsigned long timerBtnMs = 0;
  bool timerBtn = (digitalRead(PIN_BTN_TIMER) == LOW);
  if (timerBtn && !prevTimerBtn) {
    timerBtnPending = true;
    timerBtnMs = now;
  }
  if (!timerBtn) {
    timerBtnPending = false;
  }
  if (timerBtnPending && (now - timerBtnMs >= BTN_DEBOUNCE_MS)) {
    timerBtnPending = false;
    if (latchedFault == FAULT_NONE) {
      timerRunning = !timerRunning;
      if (timerRunning) {
        timerEndMs = now + uint32_t(timerPresetSec) * 1000UL;
      }
    }
  }
  prevTimerBtn = timerBtn;

  while (Serial.available() > 0 || btSerial.available() > 0) {
    char c = Serial.available() > 0 ? static_cast<char>(Serial.read()) : static_cast<char>(btSerial.read());
    if (c == '\n' || c == '\r') {
      if (cmdLen > 0) {
        cmdBuf[cmdLen] = '\0';
        handleSerialCommand(cmdBuf, now);
        cmdLen = 0;
      }
    } else if (cmdLen < sizeof(cmdBuf) - 1) {
      cmdBuf[cmdLen++] = c;
    }
  }

  if (timerRunning && long(now - timerEndMs) >= 0) {
    timerRunning = false;
    buzzerActive = true;
    buzzerEndMs = now + 1000UL;
    sendBoth("TIMER_DONE");
  }

  // 5. PID Control Loop every 100 ms (only when no fault & probe/tilt currently safe)
  if (!controlInit || (now - lastControlMs >= 100UL)) {
    const float dt = controlInit ? (float(now - lastControlMs) / 1000.0f) : 0.1f;
    controlInit = true;
    lastControlMs = now;

    if (latchedFault == FAULT_NONE && probeInRangeNow && !tippedNow && tempC < OVERTEMP_TRIP_C) {
      if (tempC >= (SETPOINT_C - 3.0f)) {
        reachedOperatingBand = true;
      }
      const float err = SETPOINT_C - tempC;
      if (!derivInit) {
        prevTempC = tempC;
        derivFiltered = 0.0f;
        derivInit = true;
      }
      const float dTemp = (tempC - prevTempC) / (dt > 0.001f ? dt : 0.1f);
      prevTempC = tempC;
      derivFiltered = 0.7f * derivFiltered + 0.3f * dTemp;

      if (fabsf(err) < PID_I_BAND_C) {
        pidIntegral += PID_KI * err * dt;
        if (pidIntegral > PID_I_MAX) pidIntegral = PID_I_MAX;
        if (pidIntegral < 0.0f) pidIntegral = 0.0f;
      }

      float out = PID_KP * err + pidIntegral - PID_KD * derivFiltered;
      if (out > 1.0f) out = 1.0f;
      if (out < 0.0f) out = 0.0f;
      heaterDuty = out;

      // Fast detached-probe check A1: jumped/dropped well below operating band after reaching it
      if (reachedOperatingBand && tempC < BAND_DROP_BELOW_C && heaterDuty >= 0.25f) {
        if (!bandDropPending) {
          bandDropPending = true;
          bandDropSinceMs = now;
        } else if (now - bandDropSinceMs >= BAND_DROP_HOLD_MS) {
          tripFault(FAULT_THERMAL_RUNAWAY, tempC);
        }
      } else {
        bandDropPending = false;
      }

      // Thermal runaway / detached probe check A2: probe cooling in room air while heater drives hard
      if (latchedFault == FAULT_NONE && heaterDuty >= DROP_FAULT_DUTY_THRESH && tempC < DROP_FAULT_BELOW_C) {
        if (!dropTracking) {
          dropTracking = true;
          dropStartMs = now;
          dropPeakTempC = tempC;
        } else {
          if (tempC > dropPeakTempC) {
            dropPeakTempC = tempC;
          } else if ((now - dropStartMs >= DROP_FAULT_MIN_HOLD_MS) &&
                     (dropPeakTempC - tempC >= DROP_FAULT_MIN_DROP_C)) {
            tripFault(FAULT_THERMAL_RUNAWAY, tempC);
          }
        }
      } else {
        dropTracking = false;
      }

      // Thermal runaway / detached probe check B: temperature stalled despite sustained high duty
      if (latchedFault == FAULT_NONE && heaterDuty >= RUNAWAY_DUTY_THRESH && tempC < (SETPOINT_C - 3.5f)) {
        if (!runawayTracking) {
          runawayTracking = true;
          runawayStartMs = now;
          runawayStartTempC = tempC;
        } else {
          if (tempC - runawayStartTempC >= RUNAWAY_MIN_RISE_C) {
            runawayStartMs = now;
            runawayStartTempC = tempC;
          } else if (now - runawayStartMs >= RUNAWAY_WINDOW_MS) {
            tripFault(FAULT_THERMAL_RUNAWAY, tempC);
          }
        }
      } else {
        runawayTracking = false;
      }
    } else {
      heaterDuty = 0.0f;
      runawayTracking = false;
      dropTracking = false;
      bandDropPending = false;
    }
  }

  // 6. Time-proportioned SSR output (1200 ms fixed window, latched once per window)
  if (latchedFault == FAULT_NONE && probeInRangeNow && !tippedNow && tempC < OVERTEMP_TRIP_C) {
    if (!ssrWindowInit || (now - ssrWindowStartMs >= SSR_WINDOW_MS)) {
      ssrWindowInit = true;
      ssrWindowStartMs = now;
      unsigned long onMs = static_cast<unsigned long>(heaterDuty * float(SSR_WINDOW_MS));
      if (onMs < SSR_MIN_PULSE_MS) onMs = 0UL;
      else if (onMs > SSR_WINDOW_MS - SSR_MIN_PULSE_MS) onMs = SSR_WINDOW_MS;
      ssrWindowOnMs = onMs;
    }
    unsigned long elapsed = now - ssrWindowStartMs;
    digitalWrite(PIN_HEATER, (ssrWindowOnMs > 0UL && elapsed < ssrWindowOnMs) ? HIGH : LOW);
  } else {
    ssrWindowOnMs = 0UL;
    digitalWrite(PIN_HEATER, LOW);
  }

  // 7. Indicators & telemetry to salvaged Android display
  digitalWrite(PIN_LED_FAULT, latchedFault != FAULT_NONE ? HIGH : LOW);
  bool ready = (latchedFault == FAULT_NONE && fabsf(tempC - SETPOINT_C) <= 2.0f);
  digitalWrite(PIN_LED_STATUS, (latchedFault == FAULT_NONE && (ready || ((now / 500UL) % 2 == 0))) ? HIGH : LOW);
  if (buzzerActive && long(now - buzzerEndMs) >= 0) {
    buzzerActive = false;
  }
  digitalWrite(PIN_BUZZER, buzzerActive ? HIGH : LOW);

  if (now - lastTelemetryMs >= 1000UL) {
    lastTelemetryMs = now;
    uint16_t rem = 0;
    if (timerRunning && long(timerEndMs - now) > 0) {
      rem = uint16_t((timerEndMs - now + 999UL) / 1000UL);
    }
    char msg[56];
    long t10 = lroundf(tempC * 10.0f);
    long at10 = labs(t10);
    snprintf(msg, sizeof(msg), "{\"t\":%s%ld.%ld,\"sp\":92,\"d\":%d,\"tmr\":%u,\"flt\":%u}",
             t10 < 0 ? "-" : "", at10 / 10L, at10 % 10L,
             int(heaterDuty * 100.0f), rem, static_cast<unsigned>(latchedFault));
    sendBoth(msg);
  }
}
