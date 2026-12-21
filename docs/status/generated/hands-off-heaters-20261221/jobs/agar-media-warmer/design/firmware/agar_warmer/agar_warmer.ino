// Agar Media Benchtop Warmer Firmware (Arduino Uno / ATmega328P)
// Keeps prepoured agar plates warm at 43.0 C (strict hard ceiling <= 52.0 C).
// Independent safety cutoff relay on PIN_CUTOFF (must be HIGH for heater power).

#include <Arduino.h>
#include <EEPROM.h>
#include <math.h>

// --- Pin Assignments (matches design/machine.json controller.pins) ---
const uint8_t PIN_HEATER      = 9;   // Zero-cross SSR control (active HIGH, internal input limit R)
const uint8_t PIN_CUTOFF      = 8;   // Independent series cutoff relay driver (must be HIGH for power)
const uint8_t PIN_FAN         = 6;   // Tiny 5V circulation fan NPN low-side driver via 1k R (active HIGH)
const uint8_t PIN_BUZZER      = 7;   // Piezo buzzer (active HIGH)
const uint8_t PIN_LED_FAULT   = 13;  // Fault indicator LED
const uint8_t PIN_BTN_RESET   = 2;   // Fault reset / start button (INPUT_PULLUP, active LOW)
const uint8_t PIN_BTN_TMR_UP  = 3;   // Timer +15 min button (INPUT_PULLUP, active LOW)
const uint8_t PIN_BTN_TMR_DN  = 4;   // Timer -15 min button (INPUT_PULLUP, active LOW)
const uint8_t PIN_TM_CLK      = 10;  // TM1637 4-digit display CLK
const uint8_t PIN_TM_DIO      = 11;  // TM1637 4-digit display DIO
const uint8_t PIN_TEMP_PROBE  = A0;  // 10k NTC thermistor divider (10k pull-up to 5V, NTC to GND)

// --- Thermal & Safety Parameters ---
const float TARGET_TEMP_C       = 43.0f;  // Nominal agar plate hold temp (margin below 50C+-5C switch & 52C max)
const float HARD_SW_CLAMP_C     = 44.2f;  // Above this, SSR heater duty forced 0
const float HOT_INHIBIT_HI_C    = 47.5f;  // Temporary non-latched cutoff inhibit when starting hot
const float HOT_INHIBIT_LO_C    = 46.5f;  // Hysteresis release once cooled below 46.5 C
const float OVERTEMP_LATCH_C    = 51.8f;  // Unconditional over-temp runaway latch threshold (< 52.0 C ceiling)
const float PROBE_MIN_TEMP_C    = -5.0f;  // Lower valid range
const float PROBE_MAX_TEMP_C    = 85.0f;  // Upper valid range

// ADC bounds for 10k pullup + 10k NTC B=3977 (NTCLE100E3103JB0) at 5.0V:
//   -5 C -> ~41.5k -> 4.03 V -> ADC ~825
//   85 C -> ~1.06k -> 0.48 V -> ADC ~98
// Allow margin inside [60, 900] (0.29V..4.39V) so stuck-at-0V and stuck-at-5V trip immediately.
const int   ADC_MIN_VALID       = 60;
const int   ADC_MAX_VALID       = 900;

// NTC parameters
const float R_PULLUP_OHM        = 10000.0f;
const float R_NTC_25C_OHM       = 10000.0f;
const float BETA_K              = 3977.0f;
const float T_25C_K             = 298.15f;

// Timing constants
const unsigned long POWERUP_GRACE_MS     = 300UL;   // Sensor stabilization before enabling outputs
const unsigned long CONTROL_TICK_MS      = 50UL;    // 20 Hz sampling & safety loop
const unsigned long PWM_WINDOW_MS        = 2000UL;  // 2.0 s SSR time-proportioning window (<= 1.0 switch/s)
const unsigned long PROBE_FAULT_DEB_MS   = 150UL;   // Debounce before latching probe range fault
const unsigned long OFF_RISE_GRACE_MS    = 4000UL;  // Wait 4s after heater off before checking switch stuck closed
const unsigned long DETACH_WATCH_MS      = 35000UL; // 35s high-duty heating without >=0.25C rise => fallen probe
const unsigned long DEFAULT_TIMER_MIN    = 240UL;   // 4 hours default hold timer

// EEPROM persistence addresses (ATmega328P internal EEPROM)
const int EEPROM_ADDR_MAGIC     = 0x0000;
const int EEPROM_ADDR_TIMER_MIN = 0x0002;
const int EEPROM_ADDR_CRC       = 0x0004;
const uint8_t EEPROM_MAGIC_VAL  = 0xA5;

// Fault codes
enum FaultCode : uint8_t {
  FAULT_NONE = 0,
  FAULT_PROBE_RANGE = 1,
  FAULT_PROBE_DETACHED = 2,
  FAULT_SWITCH_STUCK = 3,
  FAULT_OVERTEMP = 4
};

// State
FaultCode latchedFault = FAULT_NONE;
bool outputsEnabled = false;
bool hotInhibitActive = false;
bool timerExpired = false;

unsigned long timerDurationMin = DEFAULT_TIMER_MIN;
unsigned long timerRemainingMs = DEFAULT_TIMER_MIN * 60000UL;
unsigned long lastTickMs = 0;
unsigned long bootMs = 0;

// Probe & control tracking
float currentTempC = 25.0f;
float rate1sCs = 0.0f;
float integralErr = 0.0f;
float windowDuty = 0.0f;
unsigned long windowStartMs = 0;
unsigned long windowOnMs = 0;
bool windowInitialized = false;

// 1-second smoothing buffer for clean derivative without ADC quantization chatter (20 ticks @ 50ms = 1.0s)
const uint8_t RATE_BUF_LEN = 20;
float rateBuf[RATE_BUF_LEN];
uint8_t rateBufIdx = 0;

// Rapid-drop detector (2.5s rolling ring buffer: 10 samples @ 250ms = 2.5s)
const uint8_t HIST_LEN = 10;
float tempHist[HIST_LEN];
uint8_t histIdx = 0;
unsigned long lastHistMs = 0;

// Probe range fault debounce
unsigned long badProbeSinceMs = 0;
bool badProbeActive = false;

// Switch failed-closed detector
bool heaterCmdOn = false;
bool offWindowArmed = false;
unsigned long heaterOffSinceMs = 0;
float minTempWhileOffC = 100.0f;

// Detached-probe heating watchdog
bool detachWatchActive = false;
unsigned long detachWatchOnMs = 0;
float detachWatchStartTempC = 0.0f;

// Hot-start runaway detector
unsigned long hotStartAboveSinceMs = 0;
float hotStartMinTempC = 100.0f;

// Button debounce
unsigned long lastBtnScanMs = 0;
bool prevResetLow = false;
bool prevUpLow = false;
bool prevDnLow = false;

// --- Minimal Self-Contained TM1637 Driver (no external libraries, zero TWI hang risk) ---
static const uint8_t SEG_MAP[10] = {
  0x3F, 0x06, 0x5B, 0x4F, 0x66, 0x6D, 0x7D, 0x07, 0x7F, 0x6F
};

static void tmDelay() {
  delayMicroseconds(5);
}

static void tmStart() {
  pinMode(PIN_TM_DIO, OUTPUT);
  digitalWrite(PIN_TM_CLK, HIGH);
  digitalWrite(PIN_TM_DIO, HIGH);
  tmDelay();
  digitalWrite(PIN_TM_DIO, LOW);
  tmDelay();
  digitalWrite(PIN_TM_CLK, LOW);
}

static void tmStop() {
  pinMode(PIN_TM_CLK, OUTPUT);
  pinMode(PIN_TM_DIO, OUTPUT);
  digitalWrite(PIN_TM_CLK, LOW);
  digitalWrite(PIN_TM_DIO, LOW);
  tmDelay();
  digitalWrite(PIN_TM_CLK, HIGH);
  tmDelay();
  digitalWrite(PIN_TM_DIO, HIGH);
}

static void tmWriteByte(uint8_t b) {
  for (uint8_t i = 0; i < 8; i++) {
    digitalWrite(PIN_TM_CLK, LOW);
    digitalWrite(PIN_TM_DIO, (b & 0x01) ? HIGH : LOW);
    tmDelay();
    digitalWrite(PIN_TM_CLK, HIGH);
    tmDelay();
    b >>= 1;
  }
  digitalWrite(PIN_TM_CLK, LOW);
  pinMode(PIN_TM_DIO, INPUT);
  tmDelay();
  digitalWrite(PIN_TM_CLK, HIGH);
  tmDelay();
  digitalWrite(PIN_TM_CLK, LOW);
  pinMode(PIN_TM_DIO, OUTPUT);
}

static void tmDisplayDigits(uint8_t d0, uint8_t d1, uint8_t d2, uint8_t d3, bool colon) {
  tmStart();
  tmWriteByte(0x40); // auto-increment mode
  tmStop();

  tmStart();
  tmWriteByte(0xC0); // address 0
  tmWriteByte(d0);
  tmWriteByte(d1 | (colon ? 0x80 : 0x00));
  tmWriteByte(d2);
  tmWriteByte(d3);
  tmStop();

  tmStart();
  tmWriteByte(0x8A); // display ON, medium brightness
  tmStop();
}

static void updateDisplay(unsigned long nowMs) {
  if (latchedFault != FAULT_NONE) {
    // Show "E-0X"
    tmDisplayDigits(0x79, 0x40, SEG_MAP[0], SEG_MAP[(uint8_t)latchedFault % 10], false);
    return;
  }
  if ((nowMs / 3000UL) % 2 == 0) {
    // Show temperature e.g. "43.0" -> 4 3 0 C
    int t10 = (int)roundf(currentTempC * 10.0f);
    if (t10 < 0) t10 = 0;
    if (t10 > 999) t10 = 999;
    uint8_t tens = (t10 / 100) % 10;
    uint8_t ones = (t10 / 10) % 10;
    uint8_t dec  = t10 % 10;
    tmDisplayDigits(SEG_MAP[tens], SEG_MAP[ones], SEG_MAP[dec], 0x39 /* C */, true);
  } else {
    // Show remaining timer HH:MM (or MM:SS under 1 hour)
    unsigned long totalSec = timerRemainingMs / 1000UL;
    unsigned long hi = (totalSec >= 3600UL) ? (totalSec / 3600UL) : (totalSec / 60UL);
    unsigned long lo = (totalSec >= 3600UL) ? ((totalSec % 3600UL) / 60UL) : (totalSec % 60UL);
    tmDisplayDigits(SEG_MAP[(hi / 10) % 10], SEG_MAP[hi % 10], SEG_MAP[(lo / 10) % 10], SEG_MAP[lo % 10], (nowMs % 1000UL) < 500UL);
  }
}

// --- EEPROM Helpers ---
static uint8_t computeEepromCrc(uint16_t val) {
  return (uint8_t)(EEPROM_MAGIC_VAL ^ (val & 0xFF) ^ ((val >> 8) & 0xFF));
}

static void loadSettingsFromEeprom() {
  uint8_t magic = EEPROM.read(EEPROM_ADDR_MAGIC);
  if (magic == EEPROM_MAGIC_VAL) {
    uint16_t stored = (uint16_t)EEPROM.read(EEPROM_ADDR_TIMER_MIN) |
                      ((uint16_t)EEPROM.read(EEPROM_ADDR_TIMER_MIN + 1) << 8);
    uint8_t crc = EEPROM.read(EEPROM_ADDR_CRC);
    if (crc == computeEepromCrc(stored) && stored >= 15 && stored <= 480) {
      timerDurationMin = stored;
      timerRemainingMs = timerDurationMin * 60000UL;
      return;
    }
  }
  timerDurationMin = DEFAULT_TIMER_MIN;
  timerRemainingMs = timerDurationMin * 60000UL;
}

static void saveTimerToEeprom(uint16_t minutes) {
  EEPROM.update(EEPROM_ADDR_MAGIC, EEPROM_MAGIC_VAL);
  EEPROM.update(EEPROM_ADDR_TIMER_MIN, (uint8_t)(minutes & 0xFF));
  EEPROM.update(EEPROM_ADDR_TIMER_MIN + 1, (uint8_t)((minutes >> 8) & 0xFF));
  EEPROM.update(EEPROM_ADDR_CRC, computeEepromCrc(minutes));
}

// --- Temperature Conversion ---
static bool adcToTempC(int adc, float &outTempC) {
  if (adc < ADC_MIN_VALID || adc > ADC_MAX_VALID) {
    return false;
  }
  float rNtc = R_PULLUP_OHM * ((float)adc / (1023.0f - (float)adc));
  if (rNtc <= 10.0f) {
    return false;
  }
  float invT = (1.0f / T_25C_K) + (logf(rNtc / R_NTC_25C_OHM) / BETA_K);
  float tC = (1.0f / invT) - 273.15f;
  if (tC < PROBE_MIN_TEMP_C || tC > PROBE_MAX_TEMP_C) {
    return false;
  }
  outTempC = tC;
  return true;
}

static void forceHeaterOff(unsigned long nowMs) {
  windowDuty = 0.0f;
  windowOnMs = 0;
  windowInitialized = false;
  if (heaterCmdOn) {
    heaterCmdOn = false;
    offWindowArmed = false;
    heaterOffSinceMs = nowMs;
    minTempWhileOffC = currentTempC;
  }
  digitalWrite(PIN_HEATER, LOW);
}

static void triggerFault(FaultCode code, unsigned long nowMs) {
  if (latchedFault == FAULT_NONE) {
    latchedFault = code;
  }
  forceHeaterOff(nowMs);
  digitalWrite(PIN_CUTOFF, LOW);
  digitalWrite(PIN_FAN, (latchedFault == FAULT_OVERTEMP) ? HIGH : LOW);
  digitalWrite(PIN_LED_FAULT, HIGH);
  digitalWrite(PIN_BUZZER, HIGH);
}

void setup() {
  pinMode(PIN_HEATER, OUTPUT);
  pinMode(PIN_CUTOFF, OUTPUT);
  pinMode(PIN_FAN, OUTPUT);
  pinMode(PIN_BUZZER, OUTPUT);
  pinMode(PIN_LED_FAULT, OUTPUT);
  pinMode(PIN_TM_CLK, OUTPUT);
  pinMode(PIN_TM_DIO, OUTPUT);

  pinMode(PIN_BTN_RESET, INPUT_PULLUP);
  pinMode(PIN_BTN_TMR_UP, INPUT_PULLUP);
  pinMode(PIN_BTN_TMR_DN, INPUT_PULLUP);

  // Safe initial output states before power-up sensor check
  digitalWrite(PIN_HEATER, LOW);
  digitalWrite(PIN_CUTOFF, LOW);
  digitalWrite(PIN_FAN, HIGH);  // Tiny circulation fan runs to equalize air/plate temp
  digitalWrite(PIN_BUZZER, LOW);
  digitalWrite(PIN_LED_FAULT, LOW);

  Serial.begin(115200);
  loadSettingsFromEeprom();

  bootMs = millis();
  lastTickMs = bootMs;
  lastHistMs = bootMs;

  int initAdc = analogRead(PIN_TEMP_PROBE);
  float t0 = 25.0f;
  if (adcToTempC(initAdc, t0)) {
    currentTempC = t0;
  }
  for (uint8_t i = 0; i < HIST_LEN; i++) {
    tempHist[i] = currentTempC;
  }
  for (uint8_t i = 0; i < RATE_BUF_LEN; i++) {
    rateBuf[i] = currentTempC;
  }
}

void loop() {
  unsigned long nowMs = millis();

  // --- Button scanning every 50 ms (debounced edge detection) ---
  if (nowMs - lastBtnScanMs >= 50UL) {
    lastBtnScanMs = nowMs;
    bool rstLow = (digitalRead(PIN_BTN_RESET) == LOW);
    bool upLow  = (digitalRead(PIN_BTN_TMR_UP) == LOW);
    bool dnLow  = (digitalRead(PIN_BTN_TMR_DN) == LOW);

    if (rstLow && !prevResetLow) {
      // Clear latched fault only if instantaneous probe reading is now valid and safe
      int adcNow = analogRead(PIN_TEMP_PROBE);
      float tNow = 0.0f;
      if (adcToTempC(adcNow, tNow) && tNow < HOT_INHIBIT_LO_C) {
        latchedFault = FAULT_NONE;
        badProbeActive = false;
        detachWatchActive = false;
        detachWatchOnMs = 0;
        offWindowArmed = false;
        heaterOffSinceMs = nowMs;
        minTempWhileOffC = tNow;
        hotStartAboveSinceMs = 0;
        windowInitialized = false;
        digitalWrite(PIN_LED_FAULT, LOW);
        digitalWrite(PIN_BUZZER, LOW);
        if (timerExpired) {
          timerExpired = false;
          timerRemainingMs = timerDurationMin * 60000UL;
        }
      }
    }
    if (upLow && !prevUpLow) {
      if (timerDurationMin + 15UL <= 480UL) {
        timerDurationMin += 15UL;
        timerRemainingMs = timerDurationMin * 60000UL;
        timerExpired = false;
        saveTimerToEeprom((uint16_t)timerDurationMin);
      }
    }
    if (dnLow && !prevDnLow) {
      if (timerDurationMin >= 30UL) {
        timerDurationMin -= 15UL;
        timerRemainingMs = timerDurationMin * 60000UL;
        timerExpired = false;
        saveTimerToEeprom((uint16_t)timerDurationMin);
      }
    }
    prevResetLow = rstLow;
    prevUpLow = upLow;
    prevDnLow = dnLow;
  }

  // --- Main 50 ms (20 Hz) Control & Safety Loop ---
  if (nowMs - lastTickMs < CONTROL_TICK_MS) {
    return;
  }
  unsigned long dtMs = nowMs - lastTickMs;
  lastTickMs = nowMs;
  float dtSec = (float)dtMs * 0.001f;

  // 1. Sample probe immediately and gate outputs on instantaneous validity (faults.md!)
  int rawAdc = analogRead(PIN_TEMP_PROBE);
  float measuredC = 0.0f;
  bool probeValidNow = adcToTempC(rawAdc, measuredC);

  if (!probeValidNow) {
    // Immediate inhibit on ANY bad reading (never act on bad reading even for 1 scan)
    forceHeaterOff(nowMs);
    digitalWrite(PIN_CUTOFF, LOW);

    if (nowMs - bootMs >= POWERUP_GRACE_MS) {
      if (!badProbeActive) {
        badProbeActive = true;
        badProbeSinceMs = nowMs;
      } else if (nowMs - badProbeSinceMs >= PROBE_FAULT_DEB_MS) {
        triggerFault(FAULT_PROBE_RANGE, nowMs);
      }
    }
    updateDisplay(nowMs);
    return;
  }

  badProbeActive = false;
  currentTempC = measuredC;

  // 1.0 s smoothed temperature slope (avoids ADC quantization chatter in D-term)
  float oldest1sC = rateBuf[rateBufIdx];
  rateBuf[rateBufIdx] = currentTempC;
  rateBufIdx = (rateBufIdx + 1) % RATE_BUF_LEN;
  rate1sCs = currentTempC - oldest1sC;

  // Power-up grace period: wait 300ms with outputs inhibited while sampling baseline
  if (!outputsEnabled) {
    if (nowMs - bootMs < POWERUP_GRACE_MS) {
      for (uint8_t i = 0; i < HIST_LEN; i++) {
        tempHist[i] = currentTempC;
      }
      for (uint8_t i = 0; i < RATE_BUF_LEN; i++) {
        rateBuf[i] = currentTempC;
      }
      heaterOffSinceMs = nowMs;
      minTempWhileOffC = currentTempC;
      return;
    }
    outputsEnabled = true;
    offWindowArmed = false;
    heaterOffSinceMs = nowMs;
    minTempWhileOffC = currentTempC;
  }

  // 2. Rapid-drop detector for fallen-off probe (update every 250 ms -> 2.5 s window)
  if (nowMs - lastHistMs >= 250UL) {
    lastHistMs = nowMs;
    float oldestTempC = tempHist[histIdx];
    tempHist[histIdx] = currentTempC;
    histIdx = (histIdx + 1) % HIST_LEN;
    // Real heated mass cannot cool > 1.5 C in 2.5 s even at 0.6x mass & 1.6x loss
    if (oldestTempC - currentTempC > 1.5f) {
      triggerFault(FAULT_PROBE_DETACHED, nowMs);
    }
  }

  // 3. Unconditional high temperature / hot-start / runaway check
  if (currentTempC >= OVERTEMP_LATCH_C) {
    triggerFault(FAULT_OVERTEMP, nowMs);
  }

  if (currentTempC >= HOT_INHIBIT_HI_C) {
    hotInhibitActive = true;
    if (hotStartAboveSinceMs == 0) {
      hotStartAboveSinceMs = nowMs;
      hotStartMinTempC = currentTempC;
    } else {
      if (currentTempC < hotStartMinTempC) {
        hotStartMinTempC = currentTempC;
      }
      // If temperature rises by >= 0.25 C while above 47.5 C -> runaway!
      if (currentTempC - hotStartMinTempC >= 0.25f) {
        triggerFault(FAULT_OVERTEMP, nowMs);
      }
    }
  } else if (currentTempC < HOT_INHIBIT_LO_C) {
    hotInhibitActive = false;
    hotStartAboveSinceMs = 0;
  }

  // 4. Heater switch failed-closed detector (whenever heater is commanded OFF past lag settle)
  if (!heaterCmdOn && windowOnMs == 0) {
    if (nowMs - heaterOffSinceMs >= OFF_RISE_GRACE_MS) {
      if (!offWindowArmed) {
        offWindowArmed = true;
        minTempWhileOffC = currentTempC;
      } else {
        if (currentTempC < minTempWhileOffC) {
          minTempWhileOffC = currentTempC;
        }
        if (currentTempC - minTempWhileOffC >= 0.30f) {
          triggerFault(FAULT_SWITCH_STUCK, nowMs);
        }
      }
    }
  } else if (heaterCmdOn) {
    offWindowArmed = false;
  }

  // 5. Detached-probe plausibility watchdog during sustained high-duty heating
  if (windowDuty >= 0.90f && latchedFault == FAULT_NONE && !timerExpired && !hotInhibitActive) {
    if (!detachWatchActive) {
      detachWatchActive = true;
      detachWatchOnMs = 0;
      detachWatchStartTempC = currentTempC;
    } else {
      detachWatchOnMs += dtMs;
      if (detachWatchOnMs >= DETACH_WATCH_MS) {
        if (currentTempC - detachWatchStartTempC < 0.25f) {
          triggerFault(FAULT_PROBE_DETACHED, nowMs);
        } else {
          detachWatchOnMs = 0;
          detachWatchStartTempC = currentTempC;
        }
      }
    }
  } else {
    detachWatchActive = false;
    detachWatchOnMs = 0;
  }

  // 6. Countdown timer update (runs while holding/warming and no fault)
  if (latchedFault == FAULT_NONE && !timerExpired) {
    if (timerRemainingMs > dtMs) {
      timerRemainingMs -= dtMs;
    } else {
      timerRemainingMs = 0;
      timerExpired = true;
    }
  }

  // 7. Apply safety cutoff / timer / hot-inhibit immediately
  if (latchedFault != FAULT_NONE || timerExpired || hotInhibitActive) {
    integralErr = 0.0f;
    forceHeaterOff(nowMs);
    digitalWrite(PIN_CUTOFF, LOW);
    digitalWrite(PIN_FAN, (hotInhibitActive || latchedFault == FAULT_OVERTEMP) ? HIGH : LOW);
    digitalWrite(PIN_LED_FAULT, (latchedFault != FAULT_NONE) ? HIGH : LOW);
    digitalWrite(PIN_BUZZER, (latchedFault != FAULT_NONE) ? HIGH : LOW);
    updateDisplay(nowMs);
    return;
  }

  // Normal running state: cutoff relay energized HIGH, tiny fan ON
  digitalWrite(PIN_CUTOFF, HIGH);
  digitalWrite(PIN_FAN, HIGH);
  digitalWrite(PIN_LED_FAULT, LOW);
  digitalWrite(PIN_BUZZER, LOW);

  // Immediate over-target clamp (never wait for PWM window end to shut off above HARD_SW_CLAMP_C)
  if (currentTempC >= HARD_SW_CLAMP_C) {
    integralErr = 0.0f;
    forceHeaterOff(nowMs);
    updateDisplay(nowMs);
    return;
  }

  // Update integral accumulator every 50 ms within proportional band
  float err = TARGET_TEMP_C - currentTempC;
  if (fabsf(err) < 4.0f) {
    integralErr += err * dtSec;
    if (integralErr > 120.0f) integralErr = 120.0f;
    if (integralErr < -40.0f) integralErr = -40.0f;
  } else {
    integralErr = 0.0f;
  }

  // Latch SSR duty ONCE at the start of each 2.0 s time-proportioning window
  // (guarantees at most 2 edges per 2.0 s <= 1.0 change/s, zero mid-window chatter)
  if (!windowInitialized || (nowMs - windowStartMs >= PWM_WINDOW_MS)) {
    windowInitialized = true;
    windowStartMs = nowMs;

    float u = 0.28f * err + 0.008f * integralErr - 3.0f * rate1sCs;
    if (u > 1.0f) u = 1.0f;
    if (u < 0.0f) u = 0.0f;

    if (u <= 0.04f) {
      windowDuty = 0.0f;
      windowOnMs = 0;
    } else if (u >= 0.96f) {
      windowDuty = 1.0f;
      windowOnMs = PWM_WINDOW_MS;
    } else {
      windowDuty = u;
      windowOnMs = (unsigned long)(u * (float)PWM_WINDOW_MS);
    }
  }

  unsigned long elapsedInWin = nowMs - windowStartMs;
  bool wantOn = (windowOnMs > 0) && (elapsedInWin < windowOnMs);

  if (wantOn != heaterCmdOn) {
    heaterCmdOn = wantOn;
    if (!heaterCmdOn) {
      offWindowArmed = false;
      heaterOffSinceMs = nowMs;
      minTempWhileOffC = currentTempC;
    }
  }
  digitalWrite(PIN_HEATER, heaterCmdOn ? HIGH : LOW);

  updateDisplay(nowMs);
}
