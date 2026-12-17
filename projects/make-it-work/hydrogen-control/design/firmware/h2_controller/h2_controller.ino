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
const uint8_t PIN_COOLING_VLV  = 9;  // Digital output (ON/OFF): Cooling water solenoid valve
const uint8_t PIN_MAKEUP_PUMP  = 23; // Digital output: Deionised water dosing pump
const uint8_t PIN_ALARM        = 24; // Digital output: Panel alarm lamp / beacon
const uint8_t PIN_PUMP_ENABLE  = 25; // Digital output: Electrolyte circulation pump (en_pump)
const uint8_t PIN_N2_PURGE     = 27; // Digital output: Nitrogen purge solenoid valve

const uint8_t PIN_TEMP         = A0; // 4-20 mA (1-5 V): Stack temperature (0-100 degC)
const uint8_t PIN_H2_PRESS     = A1; // 4-20 mA (1-5 V): H2 separator pressure (0-16 bar)
const uint8_t PIN_O2_PRESS     = A2; // 4-20 mA (1-5 V): O2 separator pressure (0-16 bar)
const uint8_t PIN_LEVEL        = A3; // 4-20 mA (1-5 V): H2 separator level (0-100 %)
const uint8_t PIN_CONC         = A4; // 4-20 mA (1-5 V): Electrolyte conc (20-40 wt%)
const uint8_t PIN_H2_DET       = A5; // 4-20 mA (1-5 V): Enclosure H2 detector (0-100 % LEL)
const uint8_t PIN_HTO          = A6; // 4-20 mA (1-5 V): H2-in-O2 analyzer (0-4.0 vol%)
const uint8_t PIN_LOW_LOW      = 26; // Digital input: HIGH when level > 25%, LOW at low-low
const uint8_t PIN_FLOW_OK      = 28; // Digital input: HIGH when circulation flow is OK
const uint8_t PIN_START_BTN    = 29; // Digital input: Door START pushbutton (NO, HIGH = pressed)
const uint8_t PIN_STOP_BTN     = 30; // Digital input: Door STOP pushbutton (NC fail-safe: HIGH = idle, LOW = pressed)

// ---- System States & Fault Bitmask ----
enum SystemState {
  STATE_IDLE = 0,
  STATE_PRE_PURGE,
  STATE_RUNNING,
  STATE_STOPPING_RAMP,
  STATE_STOPPING_DEPRESS,
  STATE_EMERGENCY_DEPRESS,
  STATE_POST_PURGE,
  STATE_FAULT_LOCKOUT
};

enum FaultBits {
  FAULT_NONE       = 0x0000,
  FAULT_H2_LEAK    = 0x0001,
  FAULT_OVER_TEMP  = 0x0002,
  FAULT_NO_WATER   = 0x0004,
  FAULT_LOW_LOW    = 0x0008,
  FAULT_CONC       = 0x0010,
  FAULT_OVER_PRESS = 0x0020,
  FAULT_HTO        = 0x0040,
  FAULT_NO_FLOW    = 0x0080,
  FAULT_SENSOR     = 0x0100
};

// ---- Persistent Configuration (EEPROM) ----
const uint32_t PARAMS_MAGIC   = 0x48324B31UL; // "H2K1"
const uint16_t PARAMS_VERSION = 3;

struct Params {
  uint32_t magic;
  uint16_t version;
  float targetLoadPct;    // 0 .. 100 %
  float minLoadPct;       // minimum steady operating load % (default 30.0 -> 60 A)
  float rampRatePctPerS;  // <= 2.0 %/s (default 1.9)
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
  float htoMax;           // vol% H2-in-O2 emergency trip limit (default 1.5)
  uint32_t checksum;
};

Params params;

// ---- Runtime Control Variables ----
SystemState state = STATE_IDLE;
uint16_t faultFlags = FAULT_NONE;

float currentPct     = 0.0f;
float h2OutletDuty   = 0.0f;
float h2VentDuty     = 0.0f;
float o2VentDuty     = 0.0f;
float coolingDuty    = 0.0f;
bool  coolingOn      = false;
bool  coolingEverSwitched = false;
unsigned long lastCoolingSwitchMs = 0;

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
float intH2Dep       = 0.0f;
float intO2Dep       = 0.0f;

// Depressurisation, purge & settle timers
float depressTarget  = 0.0f;
unsigned long zeroCurrentSinceMs = 0;
unsigned long depressLowSinceMs  = 0;
unsigned long purgeStartMs       = 0;

// Make-up pump timers & no-water detection
unsigned long pumpStartMs         = 0;
unsigned long pumpCheckpointMs    = 0;
unsigned long pumpCooldownUntilMs = 0;
float pumpPeakLevel               = 0.0f;
float pumpCheckpointLevel         = 0.0f;

// Debounce timers & sensor loop health
unsigned long lowLowSinceMs       = 0;
unsigned long concBadSinceMs      = 0;
unsigned long flowBadSinceMs      = 0;
unsigned long sensorBadSinceMs    = 0;

bool tempSensorValid    = true;
bool h2PressSensorValid = true;
bool o2PressSensorValid = true;
bool levelSensorValid   = true;
bool concSensorValid    = true;
bool h2DetSensorValid   = true;
bool htoSensorValid     = true;
bool allSensorsValid    = true;

bool idleDepressActive  = false;
bool prePurgeDepress    = false;

const unsigned long PRE_PURGE_MS         = 48000UL; // Sweep air < 1% before enabling stack
const unsigned long COOLING_MIN_DWELL_MS = 12500UL; // <= 5 valve transitions/min (limit <= 6)

// Latest sensor readings
float tempC       = 25.0f;
float h2PressBar  = 0.0f;
float o2PressBar  = 0.0f;
float levelPct    = 50.0f;
float concWtPct   = 30.0f;
float h2LelPct    = 0.0f;
float htoPct      = 0.0f;
bool  lowLowOk    = true;
bool  flowOk      = false;

// Timing & serial command buffer
const unsigned long CONTROL_PERIOD_MS = 20UL;
const unsigned long BTN_DEBOUNCE_MS   = 20UL;
unsigned long lastControlMs = 0;
bool firstTick = true;

// Door START / STOP pushbutton debounce & state tracking
bool startLastRaw    = false;
bool startStable     = false;
unsigned long startEdgeMs = 0;

bool stopLastRaw     = false;
bool stopStable      = false;
bool stopSawHighIdle = false;
bool stopActive      = false;
bool stopHighWaiting = false;
unsigned long stopEdgeMs     = 0;
unsigned long stopHighWaitMs = 0;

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
  params.minLoadPct      = 30.0f;
  params.rampRatePctPerS = 1.9f;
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
  params.htoMax          = 1.5f;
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

bool readTransmitterChecked(uint8_t pin, float minVal, float maxVal, float &outVal) {
  int raw = analogRead(pin);
  // M-Duino 21+ analog input stage scales 0-10 V terminal voltage to 0-1023
  float volts = ((float)raw * 10.0f) / 1023.0f;
  // 4-20 mA across 250 ohm shunt = 1.00-5.00 V; <0.60 V (2.4 mA) = wire break, >5.50 V (22 mA) = short
  bool valid = (volts >= 0.60f && volts <= 5.50f);
  float frac = (volts - 1.0f) / 4.0f;
  frac = clampf(frac, 0.0f, 1.0f);
  outVal = minVal + frac * (maxVal - minVal);
  return valid;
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
  float v = 0.0f;
  tempSensorValid    = readTransmitterChecked(PIN_TEMP,      0.0f, 100.0f, v); if (tempSensorValid)    tempC      = v;
  h2PressSensorValid = readTransmitterChecked(PIN_H2_PRESS,  0.0f,  16.0f, v); if (h2PressSensorValid) h2PressBar = v;
  o2PressSensorValid = readTransmitterChecked(PIN_O2_PRESS,  0.0f,  16.0f, v); if (o2PressSensorValid) o2PressBar = v;
  levelSensorValid   = readTransmitterChecked(PIN_LEVEL,     0.0f, 100.0f, v); if (levelSensorValid)   levelPct   = v;
  concSensorValid    = readTransmitterChecked(PIN_CONC,     20.0f,  40.0f, v); if (concSensorValid)    concWtPct  = v;
  h2DetSensorValid   = readTransmitterChecked(PIN_H2_DET,    0.0f, 100.0f, v); if (h2DetSensorValid)   h2LelPct   = v;
  htoSensorValid     = readTransmitterChecked(PIN_HTO,       0.0f,   4.0f, v); if (htoSensorValid)     htoPct     = v;

  allSensorsValid = tempSensorValid && h2PressSensorValid && o2PressSensorValid &&
                    levelSensorValid && concSensorValid && h2DetSensorValid && htoSensorValid;

  lowLowOk   = (digitalRead(PIN_LOW_LOW) == HIGH);
  flowOk     = (digitalRead(PIN_FLOW_OK) == HIGH);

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

  // Debounce 4-20 mA transmitter wire break / short (skip initial 500 ms power-up settling)
  if (!allSensorsValid && nowMs >= 500UL) {
    if (sensorBadSinceMs == 0) sensorBadSinceMs = nowMs;
  } else {
    sensorBadSinceMs = 0;
  }
}

void startDepressurising(bool emergency, unsigned long nowMs) {
  h2OutletDuty      = 0.0f;
  intOutlet         = 0.0f;
  intO2Norm         = 0.0f;
  intH2Dep          = 0.0f;
  intO2Dep          = 0.0f;
  pressurised       = false;
  pumpOn            = false;
  idleDepressActive = false;
  prePurgeDepress   = false;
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

void triggerEmergency(uint16_t faultBit, unsigned long nowMs) {
  faultFlags |= faultBit;
  digitalWrite(PIN_ALARM, HIGH);
  digitalWrite(PIN_RECT_ENABLE, LOW);
  digitalWrite(PIN_MAKEUP_PUMP, LOW);
  currentPct = 0.0f;
  writePwmDuty(PIN_CURRENT_SP, 0.0f);
  writePwmDuty(PIN_H2_OUTLET, 0.0f);

  if (state != STATE_EMERGENCY_DEPRESS && state != STATE_POST_PURGE && state != STATE_FAULT_LOCKOUT) {
    startDepressurising(true, nowMs);
  }
}

void tryStart(unsigned long nowMs, bool fromSerial) {
  readSensors(nowMs, false);
  bool levelInRange = (levelPct >= params.levelMinStart) &&
                      (levelPct <= params.levelMaxStart) &&
                      lowLowOk;
  bool noActiveFault = allSensorsValid &&
                       (faultFlags == FAULT_NONE) &&
                       (h2LelPct <= params.h2LelMax) &&
                       (htoPct < params.htoMax) &&
                       (tempC < params.tempEmergency) &&
                       (concWtPct >= params.concMin) &&
                       (concWtPct <= params.concMax) &&
                       !stopActive;
  if (state == STATE_PRE_PURGE || state == STATE_RUNNING) {
    if (fromSerial) Serial.println("STARTING");
  } else if ((state == STATE_IDLE) && levelInRange && noActiveFault) {
    state = STATE_PRE_PURGE;
    purgeStartMs = nowMs;
    pressurised = false;
    zeroCurrentSinceMs = 0;
    flowBadSinceMs = 0;
    if (h2PressBar > 0.18f || o2PressBar > 0.18f || idleDepressActive) {
      prePurgeDepress = true;
      if (!idleDepressActive) {
        depressLowSinceMs = 0;
        intH2Dep = 0.0f;
        intO2Dep = 0.0f;
        depressTarget = 0.5f * (h2PressBar + o2PressBar);
      }
      idleDepressActive = false;
    } else {
      prePurgeDepress = false;
    }
    if (fromSerial) Serial.println("STARTING");
  } else {
    if (fromSerial) Serial.println("FAULT CANNOT START");
  }
}

void triggerOrderedStop(unsigned long nowMs, bool fromSerial) {
  if (state == STATE_PRE_PURGE) {
    if (prePurgeDepress) {
      prePurgeDepress = false;
      startDepressurising(false, nowMs);
    } else {
      purgeStartMs = nowMs;
      state = STATE_POST_PURGE;
    }
  } else if (state == STATE_RUNNING) {
    state = STATE_STOPPING_RAMP;
    zeroCurrentSinceMs = 0;
  }
  if (fromSerial) {
    Serial.println("STOPPING");
  }
}

void updateButtons(unsigned long nowMs) {
  bool rawStart = (digitalRead(PIN_START_BTN) == HIGH);
  if (rawStart != startLastRaw) {
    startLastRaw = rawStart;
    startEdgeMs = nowMs;
  } else if (rawStart != startStable && (nowMs - startEdgeMs) >= BTN_DEBOUNCE_MS) {
    startStable = rawStart;
    if (startStable) {
      tryStart(nowMs, false);
    }
  }

  // Supports both NC fail-safe (HIGH idle -> LOW press) and NO (LOW idle -> HIGH press)
  // without false-triggering if the pin is left LOW/undriven in serial-only tests.
  bool rawStop = (digitalRead(PIN_STOP_BTN) == HIGH);
  if (rawStop != stopLastRaw) {
    stopLastRaw = rawStop;
    stopEdgeMs = nowMs;
  } else if (rawStop != stopStable && (nowMs - stopEdgeMs) >= BTN_DEBOUNCE_MS) {
    stopStable = rawStop;
    if (stopSawHighIdle) {
      if (!stopStable) {
        stopActive = true;
        triggerOrderedStop(nowMs, false);
      } else {
        stopActive = false;
      }
    } else {
      if (stopStable) {
        if (state == STATE_IDLE) {
          stopActive = false;
          stopHighWaitMs = nowMs;
          stopHighWaiting = true;
        } else {
          stopActive = true;
          triggerOrderedStop(nowMs, false);
        }
      } else {
        stopActive = false;
        stopHighWaiting = false;
      }
    }
  }

  if (!stopSawHighIdle && stopStable && state == STATE_IDLE && stopHighWaiting &&
      (nowMs - stopHighWaitMs) >= 100UL) {
    stopSawHighIdle = true;
    stopHighWaiting = false;
    stopActive = false;
  }
}

void updateCoolingControl(unsigned long nowMs) {
  bool desired = coolingOn;

  if (state == STATE_IDLE || !tempSensorValid) {
    desired = false;
  } else {
    float onThresh  = params.tempTarget + 2.0f; // 70.0 degC default
    float offThresh = params.tempTarget - 2.0f; // 66.0 degC default
    if (tempC >= onThresh) {
      desired = true;
    } else if (tempC <= offThresh) {
      desired = false;
    }
  }

  if (desired != coolingOn) {
    bool bypassDwell = (state == STATE_IDLE && !desired) ||
                       !coolingEverSwitched ||
                       (desired && tempSensorValid && tempC >= params.tempEmergency - 1.5f);
    if (bypassDwell || (nowMs - lastCoolingSwitchMs) >= COOLING_MIN_DWELL_MS) {
      coolingOn = desired;
      coolingEverSwitched = true;
      lastCoolingSwitchMs = nowMs;
    }
  }

  coolingDuty = coolingOn ? 1.0f : 0.0f;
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

  // Check completion: both sides below 0.15 bar for 1.0 s -> post-shutdown N2 purge
  if (h2PressBar < 0.15f && o2PressBar < 0.15f) {
    if (depressLowSinceMs == 0) {
      depressLowSinceMs = nowMs;
    } else if ((nowMs - depressLowSinceMs) >= 1000UL) {
      if (state == STATE_STOPPING_DEPRESS || state == STATE_EMERGENCY_DEPRESS) {
        purgeStartMs = nowMs;
        h2VentDuty   = 1.0f;
        o2VentDuty   = 1.0f;
        state        = STATE_POST_PURGE;
      } else {
        h2VentDuty = 0.0f;
        o2VentDuty = 0.0f;
      }
    }
  } else {
    depressLowSinceMs = 0;
  }
}

void controlStep(float dt, unsigned long nowMs) {
  readSensors(nowMs, true);

  // ---- Immediate Emergency Checks ----
  if (sensorBadSinceMs != 0 && (nowMs - sensorBadSinceMs) >= 100UL) {
    if (state != STATE_IDLE) {
      triggerEmergency(FAULT_SENSOR, nowMs);
    } else {
      faultFlags |= FAULT_SENSOR;
      digitalWrite(PIN_ALARM, HIGH);
    }
  }
  if (h2DetSensorValid && h2LelPct > params.h2LelMax) {
    triggerEmergency(FAULT_H2_LEAK, nowMs);
  }
  if (htoSensorValid && htoPct >= params.htoMax) {
    triggerEmergency(FAULT_HTO, nowMs);
  }
  if (tempSensorValid && tempC >= params.tempEmergency) {
    triggerEmergency(FAULT_OVER_TEMP, nowMs);
  }
  if ((h2PressSensorValid && h2PressBar >= params.pressMax) ||
      (o2PressSensorValid && o2PressBar >= params.pressMax)) {
    triggerEmergency(FAULT_OVER_PRESS, nowMs);
  }
  if (lowLowSinceMs != 0 && (nowMs - lowLowSinceMs) >= 200UL) {
    if (state != STATE_IDLE) {
      triggerEmergency(FAULT_LOW_LOW, nowMs);
    } else {
      faultFlags |= FAULT_LOW_LOW;
      digitalWrite(PIN_ALARM, HIGH);
    }
  }
  if (concBadSinceMs != 0 && (nowMs - concBadSinceMs) >= 1000UL) {
    faultFlags |= FAULT_CONC;
    digitalWrite(PIN_ALARM, HIGH);
  }

  // ---- Circulation Flow Supervision (when pump is running after pre-purge) ----
  if (state == STATE_RUNNING || state == STATE_STOPPING_RAMP) {
    if (!flowOk) {
      if (flowBadSinceMs == 0) flowBadSinceMs = nowMs;
      if ((nowMs - flowBadSinceMs) >= 1000UL) {
        triggerEmergency(FAULT_NO_FLOW, nowMs);
      }
    } else {
      flowBadSinceMs = 0;
    }
  } else {
    flowBadSinceMs = 0;
  }

  // ---- Door Pushbuttons (Start / Stop) ----
  updateButtons(nowMs);

  // ---- State Machine ----
  bool rectEn = false;
  bool pumpCircEn = false;
  bool n2PurgeEn = false;

  switch (state) {
    case STATE_IDLE:
      rectEn       = false;
      pumpCircEn   = false;
      n2PurgeEn    = false;
      currentPct   = 0.0f;
      h2OutletDuty = 0.0f;
      pumpOn       = false;
      pressurised  = false;
      updateCoolingControl(nowMs);
      if (!idleDepressActive) {
        if (dpHistFilled && h2PressSensorValid && o2PressSensorValid &&
            (h2PressBar > 0.25f || o2PressBar > 0.25f)) {
          idleDepressActive = true;
          depressLowSinceMs = 0;
          intH2Dep = 0.0f;
          intO2Dep = 0.0f;
          depressTarget = 0.5f * (h2PressBar + o2PressBar);
        } else {
          h2VentDuty = 0.0f;
          o2VentDuty = 0.0f;
        }
      }
      if (idleDepressActive) {
        updatePressureDepress(dt, nowMs);
        if (h2PressBar < 0.15f && o2PressBar < 0.15f &&
            depressLowSinceMs != 0 && (nowMs - depressLowSinceMs) >= 1000UL) {
          idleDepressActive = false;
          h2VentDuty = 0.0f;
          o2VentDuty = 0.0f;
        }
      }
      break;

    case STATE_PRE_PURGE:
      rectEn       = false;
      pumpCircEn   = true;
      currentPct   = 0.0f;
      h2OutletDuty = 0.0f;
      pumpOn       = false;
      updateCoolingControl(nowMs);
      if (prePurgeDepress) {
        n2PurgeEn    = false;
        purgeStartMs = nowMs;
        updatePressureDepress(dt, nowMs);
        if (h2PressBar < 0.15f && o2PressBar < 0.15f &&
            depressLowSinceMs != 0 && (nowMs - depressLowSinceMs) >= 1000UL) {
          prePurgeDepress = false;
          purgeStartMs    = nowMs;
          n2PurgeEn       = true;
          h2VentDuty      = 1.0f;
          o2VentDuty      = 1.0f;
        }
      } else {
        n2PurgeEn  = true;
        h2VentDuty = 1.0f;
        o2VentDuty = 1.0f;
        if ((nowMs - purgeStartMs) >= PRE_PURGE_MS && flowOk) {
          n2PurgeEn  = false;
          h2VentDuty = 0.0f;
          o2VentDuty = 0.0f;
          flowBadSinceMs = 0;
          state      = STATE_RUNNING;
        } else if ((nowMs - purgeStartMs) >= 6000UL && !flowOk) {
          faultFlags |= FAULT_NO_FLOW;
          digitalWrite(PIN_ALARM, HIGH);
          n2PurgeEn  = false;
          pumpCircEn = false;
          h2VentDuty = 0.0f;
          o2VentDuty = 0.0f;
          state      = STATE_FAULT_LOCKOUT;
        }
      }
      break;

    case STATE_RUNNING: {
      rectEn     = true;
      pumpCircEn = ((faultFlags & FAULT_NO_FLOW) == 0);
      n2PurgeEn  = false;
      float effTarget = params.targetLoadPct;
      if (effTarget < params.minLoadPct) {
        effTarget = params.minLoadPct;
      }
      if (tempC <= params.coldTempThresh && effTarget > params.coldLoadCapPct) {
        effTarget = params.coldLoadCapPct;
      }
      float maxDelta = params.rampRatePctPerS * dt;
      if (currentPct < effTarget) {
        currentPct = min(effTarget, currentPct + maxDelta);
      } else if (currentPct > effTarget) {
        currentPct = max(effTarget, currentPct - maxDelta);
      }
      updateCoolingControl(nowMs);
      updateMakeupPump(nowMs);
      updatePressureNormal(dt);
      break;
    }

    case STATE_STOPPING_RAMP: {
      rectEn     = true;
      pumpCircEn = ((faultFlags & FAULT_NO_FLOW) == 0);
      n2PurgeEn  = false;
      float maxDelta = params.rampRatePctPerS * dt;
      currentPct = max(0.0f, currentPct - maxDelta);

      updateCoolingControl(nowMs);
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
      n2PurgeEn  = false;
      pumpCircEn = ((state == STATE_STOPPING_DEPRESS) || ((faultFlags & FAULT_OVER_TEMP) != 0)) &&
                   ((faultFlags & FAULT_NO_FLOW) == 0);
      currentPct = 0.0f;
      pumpOn     = false;
      updateCoolingControl(nowMs);
      updatePressureDepress(dt, nowMs);
      break;

    case STATE_POST_PURGE:
      rectEn       = false;
      n2PurgeEn    = true;
      pumpCircEn   = ((faultFlags & FAULT_OVER_TEMP) != 0) && ((faultFlags & FAULT_NO_FLOW) == 0);
      currentPct   = 0.0f;
      h2OutletDuty = 0.0f;
      h2VentDuty   = 1.0f;
      o2VentDuty   = 1.0f;
      pumpOn       = false;
      updateCoolingControl(nowMs);
      if ((nowMs - purgeStartMs) >= 3000UL) {
        n2PurgeEn  = false;
        h2VentDuty = 0.0f;
        o2VentDuty = 0.0f;
        pumpCircEn = false;
        state      = (faultFlags != FAULT_NONE) ? STATE_FAULT_LOCKOUT : STATE_IDLE;
      }
      break;

    case STATE_FAULT_LOCKOUT:
      rectEn       = false;
      pumpCircEn   = false;
      n2PurgeEn    = false;
      currentPct   = 0.0f;
      h2OutletDuty = 0.0f;
      pumpOn       = false;
      updateCoolingControl(nowMs);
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
  digitalWrite(PIN_N2_PURGE,    n2PurgeEn ? HIGH : LOW);
  digitalWrite(PIN_MAKEUP_PUMP, pumpOn ? HIGH : LOW);
  digitalWrite(PIN_ALARM, (faultFlags != FAULT_NONE) ? HIGH : LOW);
  digitalWrite(PIN_COOLING_VLV, coolingOn ? HIGH : LOW);

  writePwmDuty(PIN_CURRENT_SP,  rectEn ? (currentPct / 100.0f) : 0.0f);
  writePwmDuty(PIN_H2_OUTLET,   h2OutletDuty);
  writePwmDuty(PIN_H2_VENT,     h2VentDuty);
  writePwmDuty(PIN_O2_VENT,     o2VentDuty);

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
  Serial.print(" HTO=");
  Serial.print(htoPct, 2);
  Serial.print(" FLOW=");
  Serial.print(flowOk ? 1 : 0);
  Serial.print(" fault=");
  Serial.println(faultFlags);
}

void printParams() {
  Serial.print("PARAMS LOAD=");
  Serial.print(params.targetLoadPct, 1);
  Serial.print(" MIN_LOAD=");
  Serial.print(params.minLoadPct, 1);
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
  Serial.print(params.h2LelMax, 1);
  Serial.print(" HTO_MAX=");
  Serial.println(params.htoMax, 2);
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
  } else if (strcmp(key, "MIN_LOAD") == 0) {
    params.minLoadPct = clampf(val, 25.0f, 50.0f);
    if (params.targetLoadPct < params.minLoadPct) {
      params.targetLoadPct = params.minLoadPct;
    }
  } else if (strcmp(key, "LEVEL_LOW") == 0) {
    params.levelLow = clampf(val, 40.0f, 70.0f);
  } else if (strcmp(key, "LEVEL_HIGH") == 0) {
    params.levelHigh = clampf(val, 45.0f, 80.0f);
  } else if (strcmp(key, "H2_LEL_MAX") == 0) {
    params.h2LelMax = clampf(val, 5.0f, 25.0f);
  } else if (strcmp(key, "HTO_MAX") == 0) {
    params.htoMax = clampf(val, 0.5f, 3.0f);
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
    tryStart(millis(), true);
  } else if (strcmp(line, "STOP") == 0) {
    triggerOrderedStop(millis(), true);
  } else if (strncmp(line, "SET LOAD ", 9) == 0) {
    int n = atoi(line + 9);
    int minN = (int)ceilf(params.minLoadPct - 0.001f);
    if (n < minN) n = minN;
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
    bool safeNow = allSensorsValid &&
                   (h2LelPct <= params.h2LelMax) &&
                   (htoPct < params.htoMax) &&
                   (tempC < params.tempEmergency) &&
                   lowLowOk;
    if (safeNow && (state == STATE_IDLE || state == STATE_FAULT_LOCKOUT)) {
      faultFlags = FAULT_NONE;
      lowLowSinceMs = 0;
      concBadSinceMs = 0;
      flowBadSinceMs = 0;
      sensorBadSinceMs = 0;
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
  pinMode(PIN_N2_PURGE,    OUTPUT);
  pinMode(PIN_LOW_LOW,     INPUT);
  pinMode(PIN_FLOW_OK,     INPUT);
  pinMode(PIN_START_BTN,   INPUT);
  pinMode(PIN_STOP_BTN,    INPUT);

  digitalWrite(PIN_RECT_ENABLE, LOW);
  digitalWrite(PIN_MAKEUP_PUMP, LOW);
  digitalWrite(PIN_ALARM,       LOW);
  digitalWrite(PIN_PUMP_ENABLE, LOW);
  digitalWrite(PIN_N2_PURGE,    LOW);
  digitalWrite(PIN_COOLING_VLV, LOW);
  analogWrite(PIN_CURRENT_SP,  0);
  analogWrite(PIN_H2_OUTLET,   0);
  analogWrite(PIN_H2_VENT,     0);
  analogWrite(PIN_O2_VENT,     0);

  Serial.begin(9600);
  loadParams();

  lastControlMs = millis();
  startLastRaw = (digitalRead(PIN_START_BTN) == HIGH);
  startStable  = startLastRaw;
  startEdgeMs  = lastControlMs;
  stopLastRaw  = (digitalRead(PIN_STOP_BTN) == HIGH);
  stopStable   = stopLastRaw;
  stopSawHighIdle = stopStable;
  stopEdgeMs   = lastControlMs;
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
