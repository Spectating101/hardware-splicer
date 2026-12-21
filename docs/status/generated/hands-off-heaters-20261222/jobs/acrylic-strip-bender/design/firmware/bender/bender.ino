// Acrylic Strip Bender Controller Firmware
#include <Arduino.h>

// Pins (match design/machine.json controller.pins)
static constexpr uint8_t PIN_HEATER    = 3;
static constexpr uint8_t PIN_TEMP      = A0;
static constexpr uint8_t PIN_FAN       = 9;
static constexpr uint8_t PIN_RESET_BTN = 2;
static constexpr uint8_t PIN_FAULT_LED = 13;

// Temperature & probe calibration (AD8495: Vout = 1.25 V + 0.005 V/C, 5.0 V ADC ref)
static constexpr float ADC_VREF             = 5.0f;
static constexpr float AD8495_V_ZERO_C      = 1.25f;
static constexpr float AD8495_V_PER_C       = 0.005f;
static constexpr float PROBE_VOLT_MIN_VALID = 1.10f;  // -30 C (below -> shorted / open low)
static constexpr float PROBE_VOLT_MAX_VALID = 2.40f;  // 230 C (above -> open TC rail / over-range)

// Process limits (brief: cap at 210 C max)
static constexpr float WORKING_TEMP_C       = 160.0f;
static constexpr float SHUTOFF_TEMP_C       = 175.0f; // immediate soft duty cutoff
static constexpr float HARD_OVER_TEMP_C     = 185.0f; // hard latch below 192 C TCO & 210 C max

// Control loop & SSR time-proportioning (latched 1.0 s window, >= 150 ms min pulse/off)
static constexpr unsigned long LOOP_PERIOD_MS     = 50UL;
static constexpr unsigned long DERIV_PERIOD_MS    = 500UL;
static constexpr unsigned long SSR_WINDOW_MS      = 1000UL;
static constexpr unsigned long SSR_MIN_PULSE_MS   = 150UL;
static constexpr unsigned long POWERUP_GRACE_MS   = 100UL;
static constexpr unsigned long RESET_DEBOUNCE_MS  = 50UL;
static constexpr unsigned long DETACH_TIMEOUT_MS  = 8000UL;
static constexpr float         DETACH_MIN_RISE_C  = 0.8f;
static constexpr unsigned long STUCK_TIMEOUT_MS   = 20000UL;
static constexpr float         STUCK_MIN_RISE_C   = 0.4f;

enum FaultCode : uint8_t {
  FAULT_NONE = 0,
  FAULT_PROBE_RANGE = 1,
  FAULT_OVER_TEMP = 2,
  FAULT_PROBE_DETACHED = 3,
  FAULT_PROBE_STUCK = 4
};

static FaultCode fault = FAULT_NONE;
static unsigned long lastLoopMs = 0;
static unsigned long lastDerivMs = 0;

// PID state
static float integralTerm = 0.0f;
static bool integralSeeded = false;
static float filtTempC = 25.0f;
static float prevDerivTempC = 25.0f;
static float filtDerivCPerS = 0.0f;
static bool hasPrevTemp = false;
static float currentDuty = 0.0f;

// SSR latched window state (prevents mid-window chatter and fast switching)
static bool ssrWindowInitialized = false;
static unsigned long ssrWindowStartMs = 0;
static unsigned long ssrLatchedOnMs = 0;
static float ssrAccumMs = 0.0f;

// Reset button debounce + edge-detection state
static unsigned long resetLowSinceMs = 0;
static bool resetWaitingLow = false;
static bool resetBtnReleased = true;

// Detached / stuck probe watchdog state
static bool detachWatchActive = false;
static unsigned long detachStartMs = 0;
static float detachRefTempC = 0.0f;

static bool stuckWatchActive = false;
static unsigned long stuckStartMs = 0;
static float stuckRefTempC = 0.0f;

static float readProbeVolts() {
  int raw = analogRead(PIN_TEMP);
  return (ADC_VREF * static_cast<float>(raw)) / 1023.0f;
}

static float voltsToTempC(float volts) {
  return (volts - AD8495_V_ZERO_C) / AD8495_V_PER_C;
}

static void forceHeaterOff() {
  digitalWrite(PIN_HEATER, LOW);
  currentDuty = 0.0f;
  ssrWindowInitialized = false;
  ssrLatchedOnMs = 0UL;
  ssrAccumMs = 0.0f;
}

static void updateWatchdogs(unsigned long nowMs, float tempC, float duty) {
  // 1) High-power heat-up watchdog: catches probe fallen off mass or stuck low
  if (tempC < (WORKING_TEMP_C - 13.0f) && duty >= 0.70f) {
    if (!detachWatchActive) {
      detachWatchActive = true;
      detachStartMs = nowMs;
      detachRefTempC = tempC;
    } else if (tempC >= detachRefTempC + DETACH_MIN_RISE_C) {
      detachStartMs = nowMs;
      detachRefTempC = tempC;
    } else if (nowMs - detachStartMs >= DETACH_TIMEOUT_MS) {
      fault = FAULT_PROBE_DETACHED;
    }
  } else {
    detachWatchActive = false;
  }

  // 2) Moderate-power stuck-probe watchdog: catches probe frozen below setpoint
  if (tempC < (WORKING_TEMP_C - 0.3f) && duty >= 0.52f) {
    if (!stuckWatchActive) {
      stuckWatchActive = true;
      stuckStartMs = nowMs;
      stuckRefTempC = tempC;
    } else if (tempC >= stuckRefTempC + STUCK_MIN_RISE_C) {
      stuckStartMs = nowMs;
      stuckRefTempC = tempC;
    } else if (nowMs - stuckStartMs >= STUCK_TIMEOUT_MS) {
      fault = FAULT_PROBE_STUCK;
    }
  } else {
    stuckWatchActive = false;
  }
}

static float computeDuty(float tempC, float dtS) {
  if (tempC >= SHUTOFF_TEMP_C) {
    integralTerm = 0.0f;
    return 0.0f;
  }

  float err = WORKING_TEMP_C - tempC;
  float kp = 0.20f;   // 5.0 C proportional band; keeps SSR 100% on through 155.2 C crossing
  float ki = 0.015f;
  float kd = 0.22f;

  float pTerm = kp * err;
  float dTerm = -kd * filtDerivCPerS;

  float unsat = pTerm + integralTerm + dTerm;
  bool canIntegrate = (err > -5.0f && err < 6.0f);
  if (canIntegrate) {
    if (!((unsat >= 1.0f && err > 0.0f) || (unsat <= 0.0f && err < 0.0f))) {
      integralTerm += ki * err * dtS;
      if (integralTerm > 0.45f) integralTerm = 0.45f;
      if (integralTerm < 0.00f) integralTerm = 0.00f;
    }
  }

  float duty = pTerm + integralTerm + dTerm;
  if (duty > 1.0f) duty = 1.0f;
  if (duty < 0.0f) duty = 0.0f;
  return duty;
}

static void updateFan(float tempC) {
  // Always keep electronics enclosure airflow >= 40%; ramp to 100% on cooldown/fault/high temp
  uint8_t pwm = 102;
  if (fault != FAULT_NONE || tempC > WORKING_TEMP_C + 5.0f) {
    pwm = 255;
  } else if (tempC > 80.0f) {
    pwm = 140;
  }
  analogWrite(PIN_FAN, pwm);
}

static void updateSsrWindow(unsigned long nowMs) {
  if (!ssrWindowInitialized) {
    ssrWindowInitialized = true;
    ssrWindowStartMs = nowMs - SSR_WINDOW_MS;
  }
  if (nowMs - ssrWindowStartMs >= SSR_WINDOW_MS) {
    ssrWindowStartMs += SSR_WINDOW_MS;
    if (nowMs - ssrWindowStartMs >= SSR_WINDOW_MS) {
      ssrWindowStartMs = nowMs;
    }

    float targetMs = currentDuty * static_cast<float>(SSR_WINDOW_MS) + ssrAccumMs;
    if (targetMs < static_cast<float>(SSR_MIN_PULSE_MS)) {
      ssrLatchedOnMs = 0UL;
      ssrAccumMs = targetMs;
    } else if (targetMs > static_cast<float>(SSR_WINDOW_MS - SSR_MIN_PULSE_MS)) {
      ssrLatchedOnMs = SSR_WINDOW_MS;
      ssrAccumMs = targetMs - static_cast<float>(SSR_WINDOW_MS);
    } else {
      ssrLatchedOnMs = static_cast<unsigned long>(targetMs + 0.5f);
      ssrAccumMs = targetMs - static_cast<float>(ssrLatchedOnMs);
    }
  }

  unsigned long elapsed = nowMs - ssrWindowStartMs;
  digitalWrite(PIN_HEATER, (elapsed < ssrLatchedOnMs) ? HIGH : LOW);
}

void setup() {
  pinMode(PIN_HEATER, OUTPUT);
  digitalWrite(PIN_HEATER, LOW);  // Safe startup state
  pinMode(PIN_FAN, OUTPUT);
  analogWrite(PIN_FAN, 140);
  pinMode(PIN_RESET_BTN, INPUT_PULLUP);
  pinMode(PIN_FAULT_LED, OUTPUT);
  digitalWrite(PIN_FAULT_LED, LOW);

  unsigned long nowMs = millis();
  lastLoopMs = nowMs;
  lastDerivMs = nowMs;
  ssrWindowStartMs = nowMs;
}

void loop() {
  unsigned long nowMs = millis();

  // Always read probe immediately and gate heater on valid instantaneous reading
  float volts = readProbeVolts();
  bool inRangeNow = (volts >= PROBE_VOLT_MIN_VALID && volts <= PROBE_VOLT_MAX_VALID);
  float tempC = voltsToTempC(volts);

  if (!inRangeNow) {
    forceHeaterOff();
    if (nowMs >= POWERUP_GRACE_MS) {
      fault = FAULT_PROBE_RANGE;
    }
  } else if (tempC >= HARD_OVER_TEMP_C) {
    forceHeaterOff();
    fault = FAULT_OVER_TEMP;
  }

  // Debounced edge-triggered operator fault reset (requires release between resets)
  if (digitalRead(PIN_RESET_BTN) == HIGH) {
    resetBtnReleased = true;
    resetWaitingLow = false;
  } else if (fault != FAULT_NONE && resetBtnReleased) {
    if (!resetWaitingLow) {
      resetWaitingLow = true;
      resetLowSinceMs = nowMs;
    } else if (nowMs - resetLowSinceMs >= RESET_DEBOUNCE_MS) {
      if (inRangeNow && tempC < (HARD_OVER_TEMP_C - 20.0f)) {
        fault = FAULT_NONE;
        detachWatchActive = false;
        stuckWatchActive = false;
        integralTerm = (tempC >= 130.0f) ? 0.26f : 0.0f;
        ssrWindowInitialized = false;
        ssrWindowStartMs = nowMs;
        ssrLatchedOnMs = 0UL;
        ssrAccumMs = 0.0f;
      }
      resetBtnReleased = false;
      resetWaitingLow = false;
    }
  }

  // Run control calculation every LOOP_PERIOD_MS
  if (nowMs - lastLoopMs >= LOOP_PERIOD_MS) {
    float dtS = static_cast<float>(nowMs - lastLoopMs) / 1000.0f;
    if (dtS < 0.001f) dtS = 0.001f;
    lastLoopMs = nowMs;

    if (inRangeNow) {
      if (!hasPrevTemp) {
        filtTempC = tempC;
        prevDerivTempC = tempC;
        lastDerivMs = nowMs;
        hasPrevTemp = true;
      } else {
        // Low-pass filter quantized ADC temperature before differentiating
        filtTempC += 0.10f * (tempC - filtTempC);
      }

      if (nowMs - lastDerivMs >= DERIV_PERIOD_MS) {
        float dDt = static_cast<float>(nowMs - lastDerivMs) / 1000.0f;
        if (dDt < 0.05f) dDt = 0.05f;
        float rawDeriv = (filtTempC - prevDerivTempC) / dDt;
        filtDerivCPerS = 0.5f * filtDerivCPerS + 0.5f * rawDeriv;
        prevDerivTempC = filtTempC;
        lastDerivMs = nowMs;
      }

      if (fault == FAULT_NONE && nowMs >= POWERUP_GRACE_MS) {
        if (!integralSeeded) {
          integralSeeded = true;
          integralTerm = (tempC >= 130.0f) ? 0.26f : 0.0f;
        }
        currentDuty = computeDuty(tempC, dtS);
        updateWatchdogs(nowMs, tempC, currentDuty);
      } else {
        currentDuty = 0.0f;
      }
    } else {
      hasPrevTemp = false;
      currentDuty = 0.0f;
    }

    updateFan(inRangeNow ? tempC : HARD_OVER_TEMP_C);
  }

  // Gate SSR output on fault == FAULT_NONE, instantaneous in-range reading, and below shutoff ceiling
  if (fault != FAULT_NONE || !inRangeNow || tempC >= SHUTOFF_TEMP_C || nowMs < POWERUP_GRACE_MS) {
    if (fault != FAULT_NONE || !inRangeNow || tempC >= HARD_OVER_TEMP_C || nowMs < POWERUP_GRACE_MS) {
      forceHeaterOff();
    } else {
      digitalWrite(PIN_HEATER, LOW);
      ssrLatchedOnMs = 0UL;
    }
    digitalWrite(PIN_FAULT_LED, (fault != FAULT_NONE) ? HIGH : LOW);
  } else {
    digitalWrite(PIN_FAULT_LED, LOW);
    updateSsrWindow(nowMs);
  }
}
