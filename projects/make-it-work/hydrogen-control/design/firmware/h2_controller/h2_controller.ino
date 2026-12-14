/*
 * Alkaline Hydrogen Generator - Industrial Control Firmware
 * Target: ATmega2560 (Arduino Mega / Industrial Shields M-Duino / Controllino MEGA)
 * FQBN:   arduino:avr:mega
 *
 * Control loop runs at 50 Hz (20 ms period).
 * All setpoints, load, and limits persist in EEPROM across power cuts.
 */

#include <EEPROM.h>
#include <math.h>
#include <stdlib.h>
#include <string.h>

// ---- Pin Definitions (Arduino Mega numbering) ----
const uint8_t PIN_RECT_ENABLE  = 22; // Digital output: 24V rectifier contactor enable
const uint8_t PIN_CURRENT_SP   = 5;  // PWM output (490 Hz): 0-100% -> 0-10 V (0-200 A)
const uint8_t PIN_H2_OUTLET    = 6;  // PWM output (490 Hz): H2 delivery solenoid valve
const uint8_t PIN_H2_VENT      = 7;  // PWM output (490 Hz): H2 vent solenoid valve
const uint8_t PIN_O2_VENT      = 8;  // PWM output (490 Hz): O2 vent solenoid valve
const uint8_t PIN_COOLING_VLV  = 9;  // PWM output (490 Hz): Cooling water solenoid valve
const uint8_t PIN_MAKEUP_PUMP  = 23; // Digital output: Deionised water dosing pump
const uint8_t PIN_ALARM        = 24; // Digital output: Panel alarm lamp / beacon
const uint8_t PIN_PUMP_ENABLE  = 25; // Digital output: Electrolyte circulation pump (en_pump)

const uint8_t PIN_TEMP         = A0; // 4-20 mA (1-5 V): Stack temperature (0-100 degC)
const uint8_t PIN_H2_PRESS     = A1; // 4-20 mA (1-5 V): H2 separator pressure (0-16 bar)
const uint8_t PIN_O2_PRESS     = A2; // 4-20 mA (1-5 V): O2 separator pressure (0-16 bar)
const uint8_t PIN_LEVEL        = A3; // 4-20 mA (1-5 V): H2 separator level (0-100 %)
const uint8_t PIN_CONC         = A4; // 4-20 mA (1-5 V): Electrolyte conc (20-40 wt%)
const uint8_t PIN_H2_DET       = A5; // 4-20 mA (1-5 V): Enclosure H2 detector (0-100 % LEL)
const uint8_t PIN_LOW_LOW      = 26; // Digital input: HIGH when level > 25%, LOW at low-low

// ---- System States & Fault Bitmask ----
enum SystemState {
  STATE_IDLE = 0,
  STATE_RUNNING,
  STATE_STOPPING_RAMP,
  STATE_STOPPING_DEPRESS,
  STATE_EMERGENCY_DEPRESS,
  STATE_FAULT_LOCKOUT
};

enum FaultBits {
  FAULT_NONE       = 0x00,
  FAULT_H2_LEAK    = 0x01,
  FAULT_OVER_TEMP  = 0x02,
  FAULT_NO_WATER   = 0x04,
  FAULT_LOW_LOW    = 0x08,
  FAULT_CONC       = 0x10,
  FAULT_OVER_PRESS = 0x20
};

// ---- Persistent Configuration (EEPROM) ----
const uint32_t PARAMS_MAGIC   = 0x48324B31UL; // "H2K1"
const uint16_t PARAMS_VERSION = 1;

struct Params {
  uint32_t magic;
  uint16_t version;
  float targetLoadPct;    // 0 .. 100 %
  float rampRatePctPerS;  // <= 2.0 %/s (default 1.5)
  float coldTempThresh;   // degC below which current <= 50% (default 50.5)
  float coldLoadCapPct;   // % max current when cold (default 49.5)
  float tempTarget;       // degC cooling setpoint (default 68.0)
  float tempEmergency;    // degC emergency trip (default 79.0)
  float pressTarget;      // bar H2 delivery setpoint (default 8.0)
  float pressMax;         // bar emergency overpressure trip (default 9.5)
  float depressRate;      // bar/s depressurisation rate <= 0.5 (default 0.30)
  float levelLow;         // % make-up pump ON threshold (default 49.5)
  float levelHigh;        // % make-up pump OFF threshold (default 53.5)
  float levelMinStart;    // % minimum level allowed for START (default 40.0)
  float levelMaxStart;    // % maximum level allowed for START (default 80.0)
  float concMin;          // wt% lower alarm limit (default 28.0)
  float concMax;          // wt% upper alarm limit (default 33.0)
  float h2LelMax;         // % LEL emergency shutdown limit (default 25.0)
  uint32_t checksum;
};

Params params;

// ---- Runtime Control Variables ----
SystemState state = STATE_IDLE;
uint8_t faultFlags = FAULT_NONE;

float currentPct     = 0.0f;
float h2OutletDuty   = 0.0f;
float h2VentDuty     = 0.0f;
float o2VentDuty     = 0.0f;
float coolingDuty    = 0.0f;

bool pressurised     = false;
bool pumpOn          = false;

// Filtered pressures and dP/dt estimation (160 ms sliding window = 8 ticks)
const uint8_t DP_HIST_LEN = 8;
float h2PressHist[DP_HIST_LEN];
float o2PressHist[DP_HIST_LEN];
uint8_t dpHistIdx    = 0;
bool dpHistFilled    = false;
float h2PressFilt    = 0.0f;
float o2PressFilt    = 0.0f;
float dP_h2_dt       = 0.0f;
float dP_o2_dt       = 0.0f;

// PI integrators
float intOutlet      = 0.0f;
float intO2Norm      = 0.0f;
float intCool        = 0.0f;
float intH2Dep       = 0.0f;
float intO2Dep       = 0.0f;

// Depressurisation & settle timers
float depressTarget  = 0.0f;
unsigned long zeroCurrentSinceMs = 0;
unsigned long depressLowSinceMs  = 0;

// Make-up pump timers & no-water detection
unsigned long pumpStartMs         = 0;
unsigned long pumpCheckpointMs    = 0;
unsigned long pumpCooldownUntilMs = 0;
float pumpPeakLevel               = 0.0f;
float pumpCheckpointLevel         = 0.0f;

// Debounce timers
unsigned long lowLowSinceMs       = 0;
unsigned long concBadSinceMs      = 0;

// Latest sensor readings
float tempC       = 25.0f;
float h2PressBar  = 0.0f;
float o2PressBar  = 0.0f;
float levelPct    = 50.0f;
float concWtPct   = 30.0f;
float h2LelPct    = 0.0f;
bool  lowLowOk    = true;

// Timing & serial command buffer
const unsigned long CONTROL_PERIOD_MS = 20UL;
unsigned long lastControlMs = 0;
bool firstTick = true;

char cmdBuf[64];
uint8_t cmdLen = 0;

// ---- Helper Functions ----
float clampf(float v, float lo, float hi) {
  if (v < lo) return lo;
  if (v > hi) return hi;
  return v;
}

uint32_t computeChecksum(const Params &p) {
  const uint8_t *bytes = (const uint8_t *)&p;
  size_t len = sizeof(Params) - sizeof(uint32_t);
  uint32_t crc = 0x811C9DC5UL;
  for (size_t i = 0; i < len; i++) {
    crc ^= bytes[i];
    crc *= 16777619UL;
  }
  return crc;
}

void setDefaultParams() {
  params.magic           = PARAMS_MAGIC;
  params.version         = PARAMS_VERSION;
  params.targetLoadPct   = 100.0f;
  params.rampRatePctPerS = 1.8f;
  params.coldTempThresh  = 50.5f;
  params.coldLoadCapPct  = 49.5f;
  params.tempTarget      = 68.0f;
  params.tempEmergency   = 79.0f;
  params.pressTarget     = 8.0f;
  params.pressMax        = 9.5f;
  params.depressRate     = 0.30f;
  params.levelLow        = 49.5f;
  params.levelHigh       = 53.5f;
  params.levelMinStart   = 40.0f;
  params.levelMaxStart   = 80.0f;
  params.concMin         = 28.0f;
  params.concMax         = 33.0f;
  params.h2LelMax        = 25.0f;
  params.checksum        = computeChecksum(params);
}

void saveParams() {
  params.magic    = PARAMS_MAGIC;
  params.version  = PARAMS_VERSION;
  params.checksum = computeChecksum(params);
  EEPROM.put(0, params);
}

void loadParams() {
  Params tmp;
  EEPROM.get(0, tmp);
  if (tmp.magic == PARAMS_MAGIC &&
      tmp.version == PARAMS_VERSION &&
      tmp.checksum == computeChecksum(tmp)) {
    params = tmp;
  } else {
    setDefaultParams();
    EEPROM.put(0, params);
  }
}

float readTransmitter(uint8_t pin, float minVal, float maxVal) {
  int raw = analogRead(pin);
  // M-Duino 21+ analog input stage scales 0-10 V terminal voltage to 0-1023
  float volts = (raw * 10.0f) / 1023.0f;
  float frac = (volts - 1.0f) / 4.0f;
  frac = clampf(frac, 0.0f, 1.0f);
  return minVal + frac * (maxVal - minVal);
}

void writePwmDuty(uint8_t pin, float duty) {
  duty = clampf(duty, 0.0f, 1.0f);
  int pwm = (int)(duty * 255.0f + 0.5f);
  if (pwm <= 0) {
    analogWrite(pin, 0);
  } else if (pwm >= 255) {
    analogWrite(pin, 255);
  } else {
    analogWrite(pin, pwm);
  }
}

void readSensors(unsigned long nowMs, bool updateFilters) {
  tempC      = readTransmitter(PIN_TEMP,     0.0f, 100.0f);
  h2PressBar = readTransmitter(PIN_H2_PRESS, 0.0f,  16.0f);
  o2PressBar = readTransmitter(PIN_O2_PRESS, 0.0f,  16.0f);
  levelPct   = readTransmitter(PIN_LEVEL,    0.0f, 100.0f);
  concWtPct  = readTransmitter(PIN_CONC,    20.0f,  40.0f);
  h2LelPct   = readTransmitter(PIN_H2_DET,   0.0f, 100.0f);
  lowLowOk   = (digitalRead(PIN_LOW_LOW) == HIGH);

  if (!updateFilters) return;

  if (firstTick) {
    h2PressFilt = h2PressBar;
    o2PressFilt = o2PressBar;
    for (uint8_t i = 0; i < DP_HIST_LEN; i++) {
      h2PressHist[i] = h2PressFilt;
      o2PressHist[i] = o2PressFilt;
    }
    dpHistIdx = 0;
    dpHistFilled = false;
  } else {
    h2PressFilt += 0.25f * (h2PressBar - h2PressFilt);
    o2PressFilt += 0.25f * (o2PressBar - o2PressFilt);
    float oldH2 = h2PressHist[dpHistIdx];
    float oldO2 = o2PressHist[dpHistIdx];
    h2PressHist[dpHistIdx] = h2PressFilt;
    o2PressHist[dpHistIdx] = o2PressFilt;
    dpHistIdx = (dpHistIdx + 1) % DP_HIST_LEN;
    if (dpHistIdx == 0) dpHistFilled = true;

    if (dpHistFilled) {
      float windowS = (float)DP_HIST_LEN * ((float)CONTROL_PERIOD_MS / 1000.0f);
      dP_h2_dt = (h2PressFilt - oldH2) / windowS;
      dP_o2_dt = (o2PressFilt - oldO2) / windowS;
    } else {
      dP_h2_dt = 0.0f;
      dP_o2_dt = 0.0f;
    }
  }

  // Debounce low-low float switch
  if (!lowLowOk) {
    if (lowLowSinceMs == 0) lowLowSinceMs = nowMs;
  } else {
    lowLowSinceMs = 0;
  }

  // Debounce concentration alarm
  if (concWtPct < params.concMin || concWtPct > params.concMax) {
    if (concBadSinceMs == 0) concBadSinceMs = nowMs;
  } else {
    concBadSinceMs = 0;
  }
}

void startDepressurising(bool emergency, unsigned long nowMs) {
  h2OutletDuty = 0.0f;
  intOutlet    = 0.0f;
  intO2Norm    = 0.0f;
  intH2Dep     = 0.0f;
  intO2Dep     = 0.0f;
  pressurised  = false;
  pumpOn       = false;
  depressLowSinceMs = 0;
  depressTarget = 0.5f * (h2PressBar + o2PressBar);
  state = emergency ? STATE_EMERGENCY_DEPRESS : STATE_STOPPING_DEPRESS;
  if (emergency) {
    currentPct = 0.0f;
    digitalWrite(PIN_RECT_ENABLE, LOW);
    writePwmDuty(PIN_CURRENT_SP, 0.0f);
  }
  (void)nowMs;
}

void triggerEmergency(uint8_t faultBit, unsigned long nowMs) {
  faultFlags |= faultBit;
  digitalWrite(PIN_ALARM, HIGH);
  digitalWrite(PIN_RECT_ENABLE, LOW);
  digitalWrite(PIN_MAKEUP_PUMP, LOW);
  currentPct = 0.0f;
  writePwmDuty(PIN_CURRENT_SP, 0.0f);
  writePwmDuty(PIN_H2_OUTLET, 0.0f);

  if (state != STATE_EMERGENCY_DEPRESS && state != STATE_FAULT_LOCKOUT) {
    startDepressurising(true, nowMs);
  }
}

void updateCoolingControl(float dt) {
  // Never cool below 64 C so stack warms quickly and stays above 55 C at low load
  if (tempC < 64.0f || state == STATE_IDLE) {
    coolingDuty = 0.0f;
    intCool = 0.0f;
    return;
  }

  float err = tempC - params.tempTarget;
  float pTerm = 0.25f + 0.12f * err;
  float rawOut = pTerm + intCool;

  bool satHi = (rawOut >= 1.0f && err > 0.0f);
  bool satLo = (rawOut <= 0.0f && err < 0.0f);
  if (!satHi && !satLo) {
    intCool += 0.025f * err * dt;
    intCool = clampf(intCool, -0.25f, 0.75f);
  }

  coolingDuty = clampf(pTerm + intCool, 0.0f, 1.0f);
}

void updateMakeupPump(unsigned long nowMs) {
  if (state != STATE_RUNNING && state != STATE_STOPPING_RAMP) {
    pumpOn = false;
    return;
  }

  if (pumpOn) {
    if (levelPct > pumpPeakLevel) {
      pumpPeakLevel = levelPct;
    }

    unsigned long runMs = nowMs - pumpStartMs;

    // Detect water failure: level falling while pumping, or failing to rise over 7 s
    bool fallingWhilePumping = (runMs >= 1500UL) && (levelPct <= pumpPeakLevel - 0.6f);
    bool stalledWhilePumping = ((nowMs - pumpCheckpointMs) >= 7000UL) &&
                               (levelPct < pumpCheckpointLevel + 0.3f);

    if (fallingWhilePumping || stalledWhilePumping) {
      pumpOn = false;
      faultFlags |= FAULT_NO_WATER;
      digitalWrite(PIN_ALARM, HIGH);
      if (state == STATE_RUNNING) {
        state = STATE_STOPPING_RAMP;
        zeroCurrentSinceMs = 0;
      }
      return;
    }

    if ((nowMs - pumpCheckpointMs) >= 7000UL) {
      pumpCheckpointMs    = nowMs;
      pumpCheckpointLevel = levelPct;
    }

    // Hard 55 s limit on continuous pump run (< 60 s requirement)
    if (runMs >= 55000UL) {
      pumpOn = false;
      pumpCooldownUntilMs = nowMs + 10000UL;
      return;
    }

    if (levelPct >= params.levelHigh) {
      pumpOn = false;
    }
  } else {
    bool cooldownDone = (nowMs >= pumpCooldownUntilMs);
    if (cooldownDone && levelPct <= params.levelLow && (faultFlags & FAULT_NO_WATER) == 0) {
      pumpOn              = true;
      pumpStartMs         = nowMs;
      pumpCheckpointMs    = nowMs;
      pumpPeakLevel       = levelPct;
      pumpCheckpointLevel = levelPct;
    }
  }
}

void updatePressureNormal(float dt) {
  // Latch pressurised once H2 reaches ~8 bar
  if (!pressurised && h2PressBar >= params.pressTarget - 0.15f) {
    pressurised = true;
    intOutlet   = 0.0f;
  }

  // 1. H2 Outlet Valve (holds ~8 bar while delivering; closed during initial pressurisation)
  if (pressurised) {
    float errOut = h2PressBar - params.pressTarget;
    float targetOut = 0.60f * errOut + intOutlet;

    if (dP_h2_dt > -0.35f) {
      bool satHi = (targetOut >= 1.0f && errOut > 0.0f);
      bool satLo = (targetOut <= 0.0f && errOut < 0.0f);
      if (!satHi && !satLo) {
        intOutlet += 0.35f * errOut * dt;
        intOutlet = clampf(intOutlet, 0.0f, 1.0f);
      }
      targetOut = clampf(0.60f * errOut + intOutlet, 0.0f, 1.0f);
      // Smooth upward slew rate to prevent sudden pressure drop at initial opening
      float maxStep = 1.0f * dt;
      if (targetOut > h2OutletDuty + maxStep) {
        h2OutletDuty += maxStep;
      } else {
        h2OutletDuty = targetOut;
      }
    } else {
      // Rate limiter: prevent depressurising faster than 0.5 bar/s
      h2OutletDuty = clampf(h2OutletDuty - 0.8f * dt, 0.0f, 1.0f);
    }
  } else {
    h2OutletDuty = 0.0f;
    intOutlet    = 0.0f;
  }

  // 2. O2 Vent Valve (holds O2 within 0.3 bar of H2 at all times)
  float o2Target = h2PressBar;
  if (o2Target > params.pressTarget + 0.15f) {
    o2Target = params.pressTarget + 0.15f;
  }
  float errO2 = o2PressBar - o2Target;
  float rawO2 = 2.5f * errO2 + intO2Norm;

  if (dP_o2_dt > -0.35f) {
    bool satHi = (rawO2 >= 1.0f && errO2 > 0.0f);
    bool satLo = (rawO2 <= 0.0f && errO2 < 0.0f);
    if (!satHi && !satLo) {
      intO2Norm += 1.5f * errO2 * dt;
      intO2Norm = clampf(intO2Norm, 0.0f, 1.0f);
    }
    o2VentDuty = clampf(2.5f * errO2 + intO2Norm, 0.0f, 1.0f);
  } else {
    o2VentDuty = clampf(o2VentDuty - 1.0f * dt, 0.0f, 1.0f);
  }

  if (o2PressBar > 8.8f && dP_o2_dt > -0.35f) {
    o2VentDuty = clampf(max(o2VentDuty, 2.0f * (o2PressBar - 8.8f)), 0.0f, 1.0f);
  }

  // 3. H2 Vent Valve (closed during normal delivery; opens only for diff-P or overpressure trim)
  float ventCmd = 0.0f;
  float diffH2OverO2 = h2PressBar - o2PressBar;
  if (diffH2OverO2 > 0.08f) {
    ventCmd = max(ventCmd, 4.0f * (diffH2OverO2 - 0.08f));
  }
  if (h2PressBar > 8.6f) {
    ventCmd = max(ventCmd, 2.0f * (h2PressBar - 8.6f));
  }
  if (dP_h2_dt <= -0.35f) {
    ventCmd = 0.0f;
  }
  h2VentDuty = clampf(ventCmd, 0.0f, 1.0f);
}

void updatePressureDepress(float dt, unsigned long nowMs) {
  h2OutletDuty = 0.0f;

  // Smooth ramp target down at <= 0.30 bar/s (< 0.50 bar/s limit)
  depressTarget -= params.depressRate * dt;
  if (depressTarget < 0.0f) depressTarget = 0.0f;

  float maxP = max(h2PressBar, o2PressBar);
  if (maxP - depressTarget > 0.15f) {
    depressTarget = maxP - 0.15f;
  }

  // H2 vent tracks depressTarget + keeps H2 aligned with O2
  float errH2 = (h2PressBar - depressTarget) + 1.5f * (h2PressBar - o2PressBar);
  if (dP_h2_dt > -0.35f) {
    float rawH2 = 1.2f * errH2 + intH2Dep;
    bool satHi = (rawH2 >= 1.0f && errH2 > 0.0f);
    bool satLo = (rawH2 <= 0.0f && errH2 < 0.0f);
    if (!satHi && !satLo) {
      intH2Dep += 0.8f * errH2 * dt;
      intH2Dep = clampf(intH2Dep, 0.0f, 1.0f);
    }
    h2VentDuty = clampf(1.2f * errH2 + intH2Dep, 0.0f, 1.0f);
  } else {
    h2VentDuty = clampf(h2VentDuty - 1.5f * dt, 0.0f, 1.0f);
  }

  // O2 vent tracks depressTarget + keeps O2 aligned with H2
  float errO2 = (o2PressBar - depressTarget) + 1.5f * (o2PressBar - h2PressBar);
  if (dP_o2_dt > -0.35f) {
    float rawO2 = 1.2f * errO2 + intO2Dep;
    bool satHi = (rawO2 >= 1.0f && errO2 > 0.0f);
    bool satLo = (rawO2 <= 0.0f && errO2 < 0.0f);
    if (!satHi && !satLo) {
      intO2Dep += 0.8f * errO2 * dt;
      intO2Dep = clampf(intO2Dep, 0.0f, 1.0f);
    }
    o2VentDuty = clampf(1.2f * errO2 + intO2Dep, 0.0f, 1.0f);
  } else {
    o2VentDuty = clampf(o2VentDuty - 1.5f * dt, 0.0f, 1.0f);
  }

  // Check completion: both sides below 0.15 bar for 1.0 s
  if (h2PressBar < 0.15f && o2PressBar < 0.15f) {
    if (depressLowSinceMs == 0) {
      depressLowSinceMs = nowMs;
    } else if ((nowMs - depressLowSinceMs) >= 1000UL) {
      h2VentDuty = 0.0f;
      o2VentDuty = 0.0f;
      if (state == STATE_EMERGENCY_DEPRESS) {
        state = STATE_FAULT_LOCKOUT;
      } else if (faultFlags != FAULT_NONE) {
        state = STATE_FAULT_LOCKOUT;
      } else {
        state = STATE_IDLE;
      }
    }
  } else {
    depressLowSinceMs = 0;
  }
}

void controlStep(float dt, unsigned long nowMs) {
  readSensors(nowMs, true);

  // ---- Immediate Emergency Checks ----
  if (h2LelPct > params.h2LelMax) {
    triggerEmergency(FAULT_H2_LEAK, nowMs);
  }
  if (tempC >= params.tempEmergency) {
    triggerEmergency(FAULT_OVER_TEMP, nowMs);
  }
  if (h2PressBar >= params.pressMax || o2PressBar >= params.pressMax) {
    triggerEmergency(FAULT_OVER_PRESS, nowMs);
  }
  if (lowLowSinceMs != 0 && (nowMs - lowLowSinceMs) >= 200UL) {
    faultFlags |= FAULT_LOW_LOW;
    digitalWrite(PIN_ALARM, HIGH);
    if (state == STATE_RUNNING) {
      state = STATE_STOPPING_RAMP;
      zeroCurrentSinceMs = 0;
    }
  }
  if (concBadSinceMs != 0 && (nowMs - concBadSinceMs) >= 1000UL) {
    faultFlags |= FAULT_CONC;
    digitalWrite(PIN_ALARM, HIGH);
  }

  // ---- State Machine ----
  bool rectEn = false;
  bool pumpCircEn = false;

  switch (state) {
    case STATE_IDLE:
      rectEn       = false;
      pumpCircEn   = false;
      currentPct   = 0.0f;
      h2OutletDuty = 0.0f;
      h2VentDuty   = 0.0f;
      o2VentDuty   = 0.0f;
      coolingDuty  = 0.0f;
      pumpOn       = false;
      pressurised  = false;
      break;

    case STATE_RUNNING: {
      rectEn     = true;
      pumpCircEn = true;
      float effTarget = params.targetLoadPct;
      if (tempC <= params.coldTempThresh && effTarget > params.coldLoadCapPct) {
        effTarget = params.coldLoadCapPct;
      }
      float maxDelta = params.rampRatePctPerS * dt;
      if (currentPct < effTarget) {
        currentPct = min(effTarget, currentPct + maxDelta);
      } else if (currentPct > effTarget) {
        currentPct = max(effTarget, currentPct - maxDelta);
      }
      updateCoolingControl(dt);
      updateMakeupPump(nowMs);
      updatePressureNormal(dt);
      break;
    }

    case STATE_STOPPING_RAMP: {
      rectEn     = true;
      pumpCircEn = true;
      float maxDelta = params.rampRatePctPerS * dt;
      currentPct = max(0.0f, currentPct - maxDelta);

      updateCoolingControl(dt);
      updateMakeupPump(nowMs);
      updatePressureNormal(dt);

      if (currentPct <= 0.0f) {
        currentPct = 0.0f;
        if (zeroCurrentSinceMs == 0) {
          zeroCurrentSinceMs = nowMs;
        } else if ((nowMs - zeroCurrentSinceMs) >= 300UL) {
          // Rectifier has settled at 0 A; disable rectifier and depressurise
          rectEn = false;
          startDepressurising(false, nowMs);
        }
      } else {
        zeroCurrentSinceMs = 0;
      }
      break;
    }

    case STATE_STOPPING_DEPRESS:
    case STATE_EMERGENCY_DEPRESS:
      rectEn     = false;
      pumpCircEn = (state == STATE_STOPPING_DEPRESS) || ((faultFlags & FAULT_OVER_TEMP) != 0);
      currentPct = 0.0f;
      pumpOn     = false;
      updateCoolingControl(dt);
      updatePressureDepress(dt, nowMs);
      break;

    case STATE_FAULT_LOCKOUT:
      rectEn       = false;
      pumpCircEn   = false;
      currentPct   = 0.0f;
      h2OutletDuty = 0.0f;
      pumpOn       = false;
      updateCoolingControl(dt);
      // Keep residual pressure below 0.35 bar safely within rate limit
      if (h2PressBar > 0.35f || o2PressBar > 0.35f) {
        depressTarget = min(depressTarget, max(h2PressBar, o2PressBar));
        updatePressureDepress(dt, nowMs);
      } else {
        h2VentDuty = 0.0f;
        o2VentDuty = 0.0f;
      }
      break;
  }

  // ---- Write Physical Outputs ----
  digitalWrite(PIN_RECT_ENABLE, rectEn ? HIGH : LOW);
  digitalWrite(PIN_PUMP_ENABLE, pumpCircEn ? HIGH : LOW);
  digitalWrite(PIN_MAKEUP_PUMP, pumpOn ? HIGH : LOW);
  digitalWrite(PIN_ALARM, (faultFlags != FAULT_NONE) ? HIGH : LOW);

  writePwmDuty(PIN_CURRENT_SP,  rectEn ? (currentPct / 100.0f) : 0.0f);
  writePwmDuty(PIN_H2_OUTLET,   h2OutletDuty);
  writePwmDuty(PIN_H2_VENT,     h2VentDuty);
  writePwmDuty(PIN_O2_VENT,     o2VentDuty);
  writePwmDuty(PIN_COOLING_VLV, coolingDuty);

  firstTick = false;
}

// ---- Serial Command Parser ----
void printStatus() {
  Serial.print("STATUS state=");
  Serial.print((int)state);
  Serial.print(" load=");
  Serial.print(params.targetLoadPct, 1);
  Serial.print(" cur=");
  Serial.print(currentPct, 1);
  Serial.print(" T=");
  Serial.print(tempC, 1);
  Serial.print(" PH2=");
  Serial.print(h2PressBar, 2);
  Serial.print(" PO2=");
  Serial.print(o2PressBar, 2);
  Serial.print(" L=");
  Serial.print(levelPct, 1);
  Serial.print(" C=");
  Serial.print(concWtPct, 1);
  Serial.print(" LEL=");
  Serial.print(h2LelPct, 1);
  Serial.print(" fault=");
  Serial.println(faultFlags);
}

void printParams() {
  Serial.print("PARAMS LOAD=");
  Serial.print(params.targetLoadPct, 1);
  Serial.print(" RAMP=");
  Serial.print(params.rampRatePctPerS, 2);
  Serial.print(" TEMP_TARGET=");
  Serial.print(params.tempTarget, 1);
  Serial.print(" TEMP_EMERG=");
  Serial.print(params.tempEmergency, 1);
  Serial.print(" PRESS_TARGET=");
  Serial.print(params.pressTarget, 2);
  Serial.print(" DEPRESS_RATE=");
  Serial.print(params.depressRate, 2);
  Serial.print(" LEVEL_LOW=");
  Serial.print(params.levelLow, 1);
  Serial.print(" LEVEL_HIGH=");
  Serial.print(params.levelHigh, 1);
  Serial.print(" H2_LEL_MAX=");
  Serial.println(params.h2LelMax, 1);
}

void handleParamSet(const char *key, float val) {
  bool ok = true;
  if (strcmp(key, "TEMP_TARGET") == 0) {
    params.tempTarget = clampf(val, 55.0f, 75.0f);
  } else if (strcmp(key, "TEMP_EMERG") == 0) {
    params.tempEmergency = clampf(val, 70.0f, 83.0f);
  } else if (strcmp(key, "PRESS_TARGET") == 0) {
    params.pressTarget = clampf(val, 5.0f, 8.5f);
  } else if (strcmp(key, "DEPRESS_RATE") == 0) {
    params.depressRate = clampf(val, 0.05f, 0.45f);
  } else if (strcmp(key, "RAMP") == 0) {
    params.rampRatePctPerS = clampf(val, 0.2f, 1.9f);
  } else if (strcmp(key, "LEVEL_LOW") == 0) {
    params.levelLow = clampf(val, 40.0f, 70.0f);
  } else if (strcmp(key, "LEVEL_HIGH") == 0) {
    params.levelHigh = clampf(val, 45.0f, 80.0f);
  } else if (strcmp(key, "H2_LEL_MAX") == 0) {
    params.h2LelMax = clampf(val, 5.0f, 25.0f);
  } else {
    ok = false;
  }

  if (ok) {
    saveParams();
    Serial.print("OK ");
    Serial.print(key);
    Serial.print(" ");
    Serial.println(val, 2);
  } else {
    Serial.println("ERR UNKNOWN PARAM");
  }
}

void processCommand(char *line) {
  // Trim leading/trailing whitespace
  while (*line == ' ' || *line == '\t') line++;
  int len = strlen(line);
  while (len > 0 && (line[len - 1] == ' ' || line[len - 1] == '\t')) {
    line[--len] = '\0';
  }
  if (len == 0) return;

  // Uppercase in place for case-insensitive matching
  for (int i = 0; i < len; i++) {
    if (line[i] >= 'a' && line[i] <= 'z') {
      line[i] = line[i] - 'a' + 'A';
    }
  }

  if (strcmp(line, "START") == 0) {
    readSensors(millis(), false);
    bool levelInRange = (levelPct >= params.levelMinStart) &&
                        (levelPct <= params.levelMaxStart) &&
                        lowLowOk;
    bool noActiveFault = (faultFlags == FAULT_NONE) &&
                         (h2LelPct <= params.h2LelMax) &&
                         (tempC < params.tempEmergency) &&
                         (concWtPct >= params.concMin) &&
                         (concWtPct <= params.concMax);
    if (state == STATE_RUNNING) {
      Serial.println("STARTING");
    } else if ((state == STATE_IDLE) && levelInRange && noActiveFault) {
      state = STATE_RUNNING;
      pressurised = false;
      zeroCurrentSinceMs = 0;
      Serial.println("STARTING");
    } else {
      Serial.println("FAULT CANNOT START");
    }
  } else if (strcmp(line, "STOP") == 0) {
    if (state == STATE_RUNNING) {
      state = STATE_STOPPING_RAMP;
      zeroCurrentSinceMs = 0;
    }
    Serial.println("STOPPING");
  } else if (strncmp(line, "SET LOAD ", 9) == 0) {
    int n = atoi(line + 9);
    if (n < 0) n = 0;
    if (n > 100) n = 100;
    if ((int)(params.targetLoadPct + 0.5f) != n) {
      params.targetLoadPct = (float)n;
      saveParams();
    }
    Serial.print("LOAD ");
    Serial.println(n);
  } else if (strncmp(line, "SET ", 4) == 0) {
    char *key = line + 4;
    char *sp = strchr(key, ' ');
    if (sp != NULL) {
      *sp = '\0';
      float val = (float)atof(sp + 1);
      handleParamSet(key, val);
    } else {
      Serial.println("ERR SYNTAX");
    }
  } else if (strcmp(line, "STATUS") == 0) {
    printStatus();
  } else if (strcmp(line, "GET") == 0) {
    printParams();
  } else if (strcmp(line, "RESET") == 0) {
    readSensors(millis(), false);
    bool safeNow = (h2LelPct <= params.h2LelMax) &&
                   (tempC < params.tempEmergency) &&
                   lowLowOk;
    if (safeNow && (state == STATE_IDLE || state == STATE_FAULT_LOCKOUT)) {
      faultFlags = FAULT_NONE;
      lowLowSinceMs = 0;
      concBadSinceMs = 0;
      state = STATE_IDLE;
      digitalWrite(PIN_ALARM, LOW);
      Serial.println("RESET OK");
    } else {
      Serial.println("FAULT ACTIVE");
    }
  } else {
    Serial.println("ERR UNKNOWN CMD");
  }
}

void pollSerial() {
  while (Serial.available() > 0) {
    char c = (char)Serial.read();
    if (c == '\n' || c == '\r') {
      if (cmdLen > 0) {
        cmdBuf[cmdLen] = '\0';
        processCommand(cmdBuf);
        cmdLen = 0;
      }
    } else if (cmdLen < (sizeof(cmdBuf) - 1)) {
      cmdBuf[cmdLen++] = c;
    }
  }
}

void setup() {
  pinMode(PIN_RECT_ENABLE, OUTPUT);
  pinMode(PIN_CURRENT_SP,  OUTPUT);
  pinMode(PIN_H2_OUTLET,   OUTPUT);
  pinMode(PIN_H2_VENT,     OUTPUT);
  pinMode(PIN_O2_VENT,     OUTPUT);
  pinMode(PIN_COOLING_VLV, OUTPUT);
  pinMode(PIN_MAKEUP_PUMP, OUTPUT);
  pinMode(PIN_ALARM,       OUTPUT);
  pinMode(PIN_PUMP_ENABLE, OUTPUT);
  pinMode(PIN_LOW_LOW,     INPUT);

  digitalWrite(PIN_RECT_ENABLE, LOW);
  digitalWrite(PIN_MAKEUP_PUMP, LOW);
  digitalWrite(PIN_ALARM,       LOW);
  digitalWrite(PIN_PUMP_ENABLE, LOW);
  analogWrite(PIN_CURRENT_SP,  0);
  analogWrite(PIN_H2_OUTLET,   0);
  analogWrite(PIN_H2_VENT,     0);
  analogWrite(PIN_O2_VENT,     0);
  analogWrite(PIN_COOLING_VLV, 0);

  Serial.begin(9600);
  loadParams();

  lastControlMs = millis();
  controlStep((float)CONTROL_PERIOD_MS / 1000.0f, lastControlMs);
}

void loop() {
  pollSerial();

  unsigned long nowMs = millis();
  if ((nowMs - lastControlMs) >= CONTROL_PERIOD_MS) {
    if ((nowMs - lastControlMs) > 100UL) {
      lastControlMs = nowMs;
    } else {
      lastControlMs += CONTROL_PERIOD_MS;
    }
    controlStep((float)CONTROL_PERIOD_MS / 1000.0f, nowMs);
  }
}
