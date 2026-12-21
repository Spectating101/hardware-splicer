#include <math.h>

// Pin assignments (Arduino Uno)
const int PIN_TEMP_PROBE   = A0; // 10k NTC B3950 to GND, 1.5k pull-up to 5V
const int PIN_WATER_LOW    = 2;  // Float switch (NO, closes to GND when water jacket is low)
const int PIN_RESET_BTN    = 3;  // Momentary fault-reset pushbutton (NO, closes to GND)
const int PIN_STIRRER      = 5;  // Logic-level MOSFET gate driving 12V stirrer gearmotor
const int PIN_WARNING_LAMP = 6;  // Logic-level MOSFET gate driving 12V red warning lamp
const int PIN_HEATER       = 9;  // SSR control input (3-32 VDC) for 110V 1000W heater

// Thermistor & divider constants
const float V_SUPPLY   = 5.00f;
const float R_PULLUP   = 1500.0f;
const float NTC_R25    = 10000.0f;
const float NTC_BETA   = 3950.0f;

// Valid probe voltage band (-4 C .. 167 C)
const float V_MIN_VALID = 0.45f;
const float V_MAX_VALID = 4.82f;

// Control setpoints
const float TARGET_TEMP_C = 100.0f;
const float HARD_MAX_C    = 103.5f;
const float PROP_BAND_C   = 6.0f;
const float KI_PER_S      = 0.0015f;

// Timing constants
const unsigned long CTRL_PERIOD_MS   = 100UL;
const unsigned long SSR_WINDOW_MS    = 1000UL;
const unsigned long BOOT_GRACE_MS    = 2000UL;
const unsigned long RANGE_FAULT_MS   = 300UL;
const unsigned long RISE_CHECK_MS    = 45000UL;
const float         MIN_RISE_C       = 0.20f;
const float         MAX_DROP_15S_C   = 2.0f;

// Controller state
float iTerm = 0.0f;
float duty  = 0.0f;

bool probeFault = false;
bool waterLow   = false;

unsigned long lastCtrlMs       = 0;
unsigned long rangeBadSinceMs  = 0;
bool          rangeBadTiming   = false;
unsigned long waterLowSinceMs  = 0;
bool          waterLowTiming   = false;
unsigned long resetHeldSinceMs = 0;
bool          resetTiming      = false;

// Stuck / fallen-probe watchdog state
bool          riseActive  = false;
unsigned long riseStartMs = 0;
float         riseStartC  = 0.0f;

// 1 Hz ring buffer of last 15 temperature readings for sudden-drop detection
const int HIST_LEN = 15;
float tempHist[HIST_LEN];
int   histIdx      = 0;
bool  histValid    = false;
unsigned long lastHistMs = 0;

static float readProbeVolts() {
  long sum = 0;
  for (int i = 0; i < 8; i++) {
    sum += analogRead(PIN_TEMP_PROBE);
  }
  float adc = (float)sum / 8.0f;
  return (adc / 1023.0f) * V_SUPPLY;
}

static float voltsToTempC(float volts) {
  float denom = V_SUPPLY - volts;
  if (denom < 0.01f) denom = 0.01f;
  float rNtc = R_PULLUP * volts / denom;
  if (rNtc < 1.0f) rNtc = 1.0f;
  float invT = (1.0f / 298.15f) + (logf(rNtc / NTC_R25) / NTC_BETA);
  return (1.0f / invT) - 273.15f;
}

static void initHistory(float tempC) {
  for (int i = 0; i < HIST_LEN; i++) {
    tempHist[i] = tempC;
  }
  histIdx = 0;
  histValid = true;
}

void setup() {
  pinMode(PIN_HEATER, OUTPUT);
  pinMode(PIN_WARNING_LAMP, OUTPUT);
  pinMode(PIN_STIRRER, OUTPUT);
  pinMode(PIN_WATER_LOW, INPUT_PULLUP);
  pinMode(PIN_RESET_BTN, INPUT_PULLUP);

  digitalWrite(PIN_HEATER, LOW);
  digitalWrite(PIN_WARNING_LAMP, LOW);
  digitalWrite(PIN_STIRRER, LOW);

  // Initialize waterLow immediately at power-up so a dry tank never heats during initial debounce
  if (digitalRead(PIN_WATER_LOW) == LOW) {
    waterLow = true;
    digitalWrite(PIN_WARNING_LAMP, HIGH);
  }

  float v0 = readProbeVolts();
  if (v0 >= V_MIN_VALID && v0 <= V_MAX_VALID) {
    float t0 = voltsToTempC(v0);
    initHistory(t0);
    if (t0 >= 92.0f) {
      // Pre-seed integral near nominal steady-state duty for smooth hot start
      iTerm = 0.16f;
    }
  } else {
    histValid = false;
  }
  lastCtrlMs = millis();
  lastHistMs = millis();
}

void loop() {
  unsigned long now = millis();

  if (now - lastCtrlMs >= CTRL_PERIOD_MS) {
    float dt = (float)(now - lastCtrlMs) / 1000.0f;
    lastCtrlMs = now;

    // 1. Debounced water-jacket low-level switch (500 ms debounce)
    bool rawLow = (digitalRead(PIN_WATER_LOW) == LOW);
    if (rawLow != waterLow) {
      if (!waterLowTiming) {
        waterLowTiming = true;
        waterLowSinceMs = now;
      } else if (now - waterLowSinceMs >= 500UL) {
        waterLow = rawLow;
        waterLowTiming = false;
      }
    } else {
      waterLowTiming = false;
    }

    // 2. Read temperature probe and check immediate voltage bounds
    float volts = readProbeVolts();
    bool rangeOk = (volts >= V_MIN_VALID && volts <= V_MAX_VALID);
    float tempC = rangeOk ? voltsToTempC(volts) : 0.0f;

    if (!rangeOk) {
      if (now >= BOOT_GRACE_MS) {
        if (!rangeBadTiming) {
          rangeBadTiming = true;
          rangeBadSinceMs = now;
        } else if (now - rangeBadSinceMs >= RANGE_FAULT_MS) {
          probeFault = true;
        }
      }
    } else {
      rangeBadTiming = false;
    }

    // 3. Sudden drop & stuck/fallen-probe watchdogs (after boot grace)
    if (rangeOk && !histValid) {
      initHistory(tempC);
    }

    if (rangeOk && now >= BOOT_GRACE_MS && !probeFault) {
      if (histValid) {
        float recentMax = tempHist[0];
        for (int i = 1; i < HIST_LEN; i++) {
          if (tempHist[i] > recentMax) recentMax = tempHist[i];
        }
        if ((recentMax - tempC) > MAX_DROP_15S_C) {
          // Probe cooled faster than insulated vessel physics allows -> fallen off mass
          probeFault = true;
        }
      }

      if (now - lastHistMs >= 1000UL) {
        lastHistMs = now;
        tempHist[histIdx] = tempC;
        histIdx = (histIdx + 1) % HIST_LEN;
      }

      // Rise watchdog when demanding substantial heat below 98.5 C
      if (!waterLow && duty >= 0.60f && tempC < 98.5f) {
        if (!riseActive) {
          riseActive = true;
          riseStartMs = now;
          riseStartC = tempC;
        } else if (now - riseStartMs >= RISE_CHECK_MS) {
          if ((tempC - riseStartC) < MIN_RISE_C) {
            probeFault = true;
          } else {
            riseStartMs = now;
            riseStartC = tempC;
          }
        }
      } else {
        riseActive = false;
      }
    } else if (!rangeOk) {
      riseActive = false;
    }

    // 4. Operator fault reset (only clears when probe is back in valid range)
    if (digitalRead(PIN_RESET_BTN) == LOW) {
      if (!resetTiming) {
        resetTiming = true;
        resetHeldSinceMs = now;
      } else if (now - resetHeldSinceMs >= 200UL && probeFault && rangeOk && tempC < HARD_MAX_C) {
        probeFault = false;
        riseActive = false;
        duty = 0.0f;
        iTerm = (tempC >= 92.0f) ? 0.16f : 0.0f;
        initHistory(tempC);
      }
    } else {
      resetTiming = false;
    }

    // 5. PI temperature controller with anti-windup, dry-fire inhibit, and hard ceiling
    if (probeFault || waterLow || !rangeOk || tempC >= HARD_MAX_C) {
      duty = 0.0f;
    } else {
      float err = TARGET_TEMP_C - tempC;
      float pTerm = err / PROP_BAND_C;
      if (fabsf(err) < PROP_BAND_C) {
        float pre = pTerm + iTerm;
        bool satHi = (pre >= 1.0f && err > 0.0f);
        bool satLo = (pre <= 0.0f && err < 0.0f);
        if (!satHi && !satLo) {
          iTerm += KI_PER_S * err * dt;
          if (iTerm > 0.40f) iTerm = 0.40f;
          if (iTerm < 0.00f) iTerm = 0.00f;
        }
      }
      duty = pTerm + iTerm;
      if (duty > 1.0f) duty = 1.0f;
      if (duty < 0.0f) duty = 0.0f;
    }

    // 6. Update warning lamp and stirrer outputs
    digitalWrite(PIN_WARNING_LAMP, (waterLow || probeFault) ? HIGH : LOW);
    digitalWrite(PIN_STIRRER, (!probeFault && rangeOk) ? HIGH : LOW);
  }

  // 7. Time-proportioned SSR control (1.0 s period)
  if (duty <= 0.01f || probeFault || waterLow) {
    digitalWrite(PIN_HEATER, LOW);
  } else if (duty >= 0.99f) {
    digitalWrite(PIN_HEATER, HIGH);
  } else {
    unsigned long phase = now % SSR_WINDOW_MS;
    unsigned long onMs  = (unsigned long)(duty * (float)SSR_WINDOW_MS);
    digitalWrite(PIN_HEATER, (phase < onMs) ? HIGH : LOW);
  }
}
