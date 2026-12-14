/*
 * Three-Pump Alternating Pressure Control Panel Firmware
 * Target: ATmega328P (Arduino Uno / Controllino MINI, arduino:avr:uno)
 *
 * Control Features:
 * - Closed-loop staged pressure control (1 to 3 fixed-speed pumps)
 * - Even-wear alternation (lowest start-count lead, longest-running lag stop)
 * - >= 2.3 s stagger between any two pump starts (> 2 s requirement)
 * - >= 62 s cooldown between restarts of the same pump (>= 60 s requirement)
 * - Motor breaker trip lockout until breaker reset + alarm lamp
 * - Supply tank low-water protection (stops all <= 2 s, alarm, auto-restart)
 * - Pressure sensor fault detection (< 0.48 V open loop or > 5.00 V high fault stops all <= 2 s, alarm)
 * - USB Serial 115200 baud configuration (SET P <bar>, GET P, STATUS) + EEPROM
 */

#include <EEPROM.h>
#include <ctype.h>
#include <math.h>
#include <stdlib.h>
#include <string.h>

// ---------------------------------------------------------------------------
// Hardware Pin Definitions (Arduino Uno / Controllino MINI)
// ---------------------------------------------------------------------------
const uint8_t PIN_PUMPS[3]   = {4, 5, 6};    // D0, D1, D2 -> KM1, KM2, KM3 coils
const uint8_t PIN_ALARM      = 7;            // D3 -> Alarm lamp / buzzer
const uint8_t PIN_HEALTHY[3] = {3, 15, 16};  // IN1, A1, A2 -> MPCB1..3 aux NO
const uint8_t PIN_LEVEL      = 2;            // IN0 -> Supply tank float switch (HIGH = water OK)
const uint8_t PIN_PRESSURE   = A0;           // A0 -> 0-6 bar 4-20 mA across 240 ohm shunt = 0.96-4.80 V (0.64 V/bar)

// ---------------------------------------------------------------------------
// Sensor Scaling & Fault Thresholds (Controllino MINI 24 V: 1023 = 26.4 V)
// ---------------------------------------------------------------------------
const float ADC_VREF             = 26.4f;
const float SENSOR_VOLTS_0BAR    = 0.96f;
const float SENSOR_VOLTS_PER_BAR = 0.64f;
const float SENSOR_WIRE_BREAK_V  = 0.48f;    // < 0.48 V (< 2.0 mA) indicates open loop / broken wire (0 V)
const float SENSOR_RESTORE_LOW_V = 0.65f;    // Low-end hysteresis for sensor restore (2.71 mA)
const float SENSOR_HIGH_FAULT_V  = 5.00f;    // > 5.00 V (> 20.83 mA) indicates transmitter high fault / over-range
const float SENSOR_RESTORE_HIGH_V = 4.88f;   // High-end hysteresis for sensor restore (20.33 mA)

// ---------------------------------------------------------------------------
// Setpoint & EEPROM Persistence
// ---------------------------------------------------------------------------
const float P_SET_DEFAULT = 4.00f;
const float P_SET_MIN     = 2.00f;
const float P_SET_MAX     = 4.50f;
const uint16_t EEPROM_MAGIC = 0xA55A;

struct StoredConfig {
  uint16_t magic;
  float setpointBar;
  uint16_t checksum;
};

// ---------------------------------------------------------------------------
// Timing & Staging Parameters
// ---------------------------------------------------------------------------
const unsigned long CONTROL_TICK_MS    = 10UL;
const unsigned long MIN_START_GAP_MS   = 2300UL;   // > 2 s between any two starts
const unsigned long MIN_STOP_GAP_MS    = 200UL;    // Short stagger between stage-downs
const unsigned long MIN_RESTART_MS     = 62000UL;  // >= 60 s between same-pump starts
const unsigned long FAULT_DEBOUNCE_MS  = 100UL;    // Fast trip (< 2 s limit)
const unsigned long CLEAR_DEBOUNCE_MS  = 500UL;    // Stable restore before auto-restart
const unsigned long TRIP_CLEAR_MS      = 1000UL;   // MPCB manual reset confirmation
const unsigned long DP_SAMPLE_MS       = 100UL;    // Pressure slope sampling interval
const uint8_t DP_BUF_LEN               = 16;       // 15 intervals = 1.5 s slope window
const float STAGE_UP_MIN_DP_BAR        = 0.030f;   // < 0.020 bar/s rise over 1.5 s triggers stage-up

// Staging offsets relative to P_set (bar)
const float CUTIN_OFFSET_1 = -0.35f;  // 0 -> 1 pump
const float CUTIN_OFFSET_2 = -0.45f;  // 1 -> 2 pumps
const float CUTIN_OFFSET_3 = -0.50f;  // 2 -> 3 pumps

const float CUTOUT_OFFSET_3 = 0.35f;  // 3 -> 2 pumps
const float CUTOUT_OFFSET_2 = 0.42f;  // 2 -> 1 pump
const float CUTOUT_OFFSET_1 = 0.50f;  // 1 -> 0 pumps
const float CUTOUT_EMERG    = 0.65f;  // Emergency all-off offset

const float P_CEIL_3     = 4.75f;
const float P_CEIL_2     = 4.80f;
const float P_CEIL_1     = 4.85f;
const float P_CEIL_EMERG = 4.90f;

// ---------------------------------------------------------------------------
// Runtime State
// ---------------------------------------------------------------------------
float setpointBar = P_SET_DEFAULT;
float lastPressureBar = 0.0f;

bool pumpRunning[3]     = {false, false, false};
bool hasStarted[3]      = {false, false, false};
unsigned long lastStartMs[3] = {0UL, 0UL, 0UL};
uint32_t startCount[3]  = {0UL, 0UL, 0UL};
uint8_t nextLeadIdx     = 0;

unsigned long lastAnyStartMs = 0UL;
bool anyStartOccurred        = false;
unsigned long lastAnyStopMs  = 0UL;

bool pumpTripped[3]          = {false, false, false};
bool healthyLowPending[3]    = {false, false, false};
bool healthyHighPending[3]   = {false, false, false};
unsigned long healthyLowMs[3]  = {0UL, 0UL, 0UL};
unsigned long healthyHighMs[3] = {0UL, 0UL, 0UL};

bool lowWater                = false;
bool levelLowPending         = false;
bool levelHighPending        = false;
unsigned long levelLowMs     = 0UL;
unsigned long levelHighMs    = 0UL;

bool sensorFault             = false;
bool sensorBadPending        = false;
bool sensorOkPending         = false;
unsigned long sensorBadMs    = 0UL;
unsigned long sensorOkMs     = 0UL;

bool alarmActive             = false;
unsigned long lastTickMs     = 0UL;

float dpBuf[DP_BUF_LEN];
uint8_t dpHead               = 0;
uint8_t dpCount              = 0;
unsigned long lastDpSampleMs = 0UL;

char rxBuf[48];
uint8_t rxLen = 0;

// ---------------------------------------------------------------------------
// Helpers: EEPROM
// ---------------------------------------------------------------------------
uint16_t computeChecksum(const StoredConfig &cfg) {
  const uint8_t *p = reinterpret_cast<const uint8_t *>(&cfg);
  uint16_t sum = 0x1D0F;
  // Checksum over magic + setpointBar (excluding checksum field itself)
  for (size_t i = 0; i < sizeof(cfg.magic) + sizeof(cfg.setpointBar); ++i) {
    sum = (uint16_t)((sum << 5) - sum + p[i]);
  }
  return sum;
}

void saveConfig(float sp) {
  StoredConfig cfg;
  cfg.magic = EEPROM_MAGIC;
  cfg.setpointBar = sp;
  cfg.checksum = computeChecksum(cfg);
  EEPROM.put(0, cfg);
}

float loadConfig() {
  StoredConfig cfg;
  EEPROM.get(0, cfg);
  if (cfg.magic == EEPROM_MAGIC &&
      !isnan(cfg.setpointBar) &&
      cfg.checksum == computeChecksum(cfg) &&
      cfg.setpointBar >= P_SET_MIN &&
      cfg.setpointBar <= P_SET_MAX) {
    return cfg.setpointBar;
  }
  return P_SET_DEFAULT;
}

// ---------------------------------------------------------------------------
// Helpers: Serial Command Parsing
// ---------------------------------------------------------------------------
void strToUpperTrim(char *s) {
  // Trim leading spaces
  char *start = s;
  while (*start && isspace((unsigned char)*start)) {
    start++;
  }
  if (start != s) {
    memmove(s, start, strlen(start) + 1);
  }
  // Trim trailing spaces
  size_t len = strlen(s);
  while (len > 0 && isspace((unsigned char)s[len - 1])) {
    s[--len] = '\0';
  }
  // Uppercase command prefix characters
  for (size_t i = 0; i < len; ++i) {
    s[i] = (char)toupper((unsigned char)s[i]);
  }
}

void handleCommand(char *line) {
  strToUpperTrim(line);
  if (line[0] == '\0') {
    return;
  }

  if (strncmp(line, "SET P ", 6) == 0) {
    const char *arg = line + 6;
    while (*arg && isspace((unsigned char)*arg)) {
      arg++;
    }
    if (*arg == '\0') {
      Serial.println(F("ERR"));
      return;
    }
    char *endPtr = nullptr;
    double parsed = strtod(arg, &endPtr);
    while (endPtr && *endPtr && isspace((unsigned char)*endPtr)) {
      endPtr++;
    }
    if (endPtr == arg || (endPtr && *endPtr != '\0') || isnan(parsed)) {
      Serial.println(F("ERR"));
      return;
    }
    if (parsed < (double)P_SET_MIN - 0.001 || parsed > (double)P_SET_MAX + 0.001) {
      Serial.println(F("ERR"));
      return;
    }
    float sp = (float)parsed;
    if (sp < P_SET_MIN) sp = P_SET_MIN;
    if (sp > P_SET_MAX) sp = P_SET_MAX;
    // Round to 2 decimal places for consistency
    sp = roundf(sp * 100.0f) / 100.0f;
    setpointBar = sp;
    saveConfig(setpointBar);
    Serial.print(F("P "));
    Serial.println(setpointBar, 2);
    return;
  }

  if (strcmp(line, "GET P") == 0) {
    Serial.print(F("P "));
    Serial.println(setpointBar, 2);
    return;
  }

  if (strcmp(line, "STATUS") == 0) {
    uint8_t runMask = (pumpRunning[0] ? 1 : 0) | (pumpRunning[1] ? 2 : 0) | (pumpRunning[2] ? 4 : 0);
    uint8_t tripMask = (pumpTripped[0] ? 1 : 0) | (pumpTripped[1] ? 2 : 0) | (pumpTripped[2] ? 4 : 0);
    Serial.print(F("P "));
    Serial.print(lastPressureBar, 2);
    Serial.print(F(" SET "));
    Serial.print(setpointBar, 2);
    Serial.print(F(" RUN "));
    Serial.print(runMask);
    Serial.print(F(" TRIP "));
    Serial.print(tripMask);
    Serial.print(F(" LVL "));
    Serial.print(lowWater ? 0 : 1);
    Serial.print(F(" SENS "));
    Serial.print(sensorFault ? 0 : 1);
    Serial.print(F(" ALM "));
    Serial.println(alarmActive ? 1 : 0);
    return;
  }

  Serial.println(F("ERR"));
}

void pollSerial() {
  while (Serial.available() > 0) {
    char c = (char)Serial.read();
    if (c == '\r') {
      continue;
    }
    if (c == '\n') {
      rxBuf[rxLen] = '\0';
      handleCommand(rxBuf);
      rxLen = 0;
    } else if (rxLen < sizeof(rxBuf) - 1) {
      rxBuf[rxLen++] = c;
    }
  }
}

// ---------------------------------------------------------------------------
// Helpers: Pump Control & Selection
// ---------------------------------------------------------------------------
void applyOutputs() {
  for (uint8_t i = 0; i < 3; ++i) {
    digitalWrite(PIN_PUMPS[i], pumpRunning[i] ? HIGH : LOW);
  }
  alarmActive = (pumpTripped[0] || pumpTripped[1] || pumpTripped[2] || lowWater || sensorFault);
  digitalWrite(PIN_ALARM, alarmActive ? HIGH : LOW);
}

void stopAllPumps(unsigned long now) {
  bool anyStopped = false;
  for (uint8_t i = 0; i < 3; ++i) {
    if (pumpRunning[i]) {
      pumpRunning[i] = false;
      anyStopped = true;
    }
  }
  if (anyStopped) {
    lastAnyStopMs = now;
  }
}

bool canPumpRestart(uint8_t idx, unsigned long now) {
  if (!hasStarted[idx]) {
    return true;
  }
  return (now - lastStartMs[idx]) >= MIN_RESTART_MS;
}

uint8_t countRunning() {
  uint8_t n = 0;
  for (uint8_t i = 0; i < 3; ++i) {
    if (pumpRunning[i]) n++;
  }
  return n;
}

int8_t pickPumpToStart(unsigned long now) {
  if (anyStartOccurred && (now - lastAnyStartMs) < MIN_START_GAP_MS) {
    return -1;
  }
  int8_t bestIdx = -1;
  uint32_t bestCount = 0xFFFFFFFFUL;
  for (uint8_t offset = 0; offset < 3; ++offset) {
    uint8_t idx = (nextLeadIdx + offset) % 3;
    if (!pumpRunning[idx] && !pumpTripped[idx] && canPumpRestart(idx, now)) {
      if (startCount[idx] < bestCount) {
        bestCount = startCount[idx];
        bestIdx = (int8_t)idx;
      }
    }
  }
  return bestIdx;
}

int8_t pickPumpToStop() {
  // Stop the pump that started earliest (longest continuous run / oldest start)
  int8_t oldestIdx = -1;
  for (uint8_t i = 0; i < 3; ++i) {
    if (!pumpRunning[i]) continue;
    if (oldestIdx < 0 || (long)(lastStartMs[i] - lastStartMs[oldestIdx]) < 0) {
      oldestIdx = (int8_t)i;
    }
  }
  return oldestIdx;
}

void startPump(uint8_t idx, unsigned long now) {
  pumpRunning[idx] = true;
  hasStarted[idx] = true;
  lastStartMs[idx] = now;
  startCount[idx]++;
  nextLeadIdx = (idx + 1) % 3;
  lastAnyStartMs = now;
  anyStartOccurred = true;
}

void stopPump(uint8_t idx, unsigned long now) {
  pumpRunning[idx] = false;
  lastAnyStopMs = now;
}

void recordPressureSample(unsigned long now, float p) {
  if (dpCount == 0 || (now - lastDpSampleMs) >= DP_SAMPLE_MS) {
    lastDpSampleMs = now;
    dpBuf[dpHead] = p;
    dpHead = (uint8_t)((dpHead + 1) % DP_BUF_LEN);
    if (dpCount < DP_BUF_LEN) {
      dpCount++;
    }
  }
}

bool isPressureStalledOrFalling(float p) {
  if (dpCount < DP_BUF_LEN) {
    return false;
  }
  // dpBuf[dpHead] holds the oldest sample (1.5-1.6 s ago once full)
  float pOld = dpBuf[dpHead];
  return (p - pOld) < STAGE_UP_MIN_DP_BAR;
}

// ---------------------------------------------------------------------------
// Sensor Reading & Fault State Machine
// ---------------------------------------------------------------------------
void updateInputsAndFaults(unsigned long now, float &pressureOut) {
  // 1. Motor breaker healthy inputs (HIGH = closed/healthy, LOW = tripped)
  for (uint8_t i = 0; i < 3; ++i) {
    bool isHealthy = (digitalRead(PIN_HEALTHY[i]) == HIGH);
    if (!isHealthy) {
      healthyHighPending[i] = false;
      if (!healthyLowPending[i]) {
        healthyLowPending[i] = true;
        healthyLowMs[i] = now;
      } else if ((now - healthyLowMs[i]) >= FAULT_DEBOUNCE_MS) {
        pumpTripped[i] = true;
        if (pumpRunning[i]) {
          stopPump(i, now);
        }
      }
    } else {
      healthyLowPending[i] = false;
      if (pumpTripped[i]) {
        if (!healthyHighPending[i]) {
          healthyHighPending[i] = true;
          healthyHighMs[i] = now;
        } else if ((now - healthyHighMs[i]) >= TRIP_CLEAR_MS) {
          pumpTripped[i] = false;
        }
      } else {
        healthyHighPending[i] = false;
      }
    }
  }

  // 2. Supply tank level input (HIGH = water present, LOW = low water)
  bool levelOk = (digitalRead(PIN_LEVEL) == HIGH);
  if (!levelOk) {
    levelHighPending = false;
    if (!levelLowPending) {
      levelLowPending = true;
      levelLowMs = now;
    } else if ((now - levelLowMs) >= FAULT_DEBOUNCE_MS) {
      lowWater = true;
    }
  } else {
    levelLowPending = false;
    if (lowWater) {
      if (!levelHighPending) {
        levelHighPending = true;
        levelHighMs = now;
      } else if ((now - levelHighMs) >= CLEAR_DEBOUNCE_MS) {
        lowWater = false;
      }
    } else {
      levelHighPending = false;
    }
  }

  // 3. Pressure transducer analog reading (average 4 samples)
  uint32_t adcSum = 0;
  for (uint8_t s = 0; s < 4; ++s) {
    adcSum += (uint32_t)analogRead(PIN_PRESSURE);
  }
  float volts = ((float)adcSum / 4.0f) * (ADC_VREF / 1023.0f);

  bool sensorLowFault   = (volts < SENSOR_WIRE_BREAK_V);
  bool sensorHighFault  = (volts > SENSOR_HIGH_FAULT_V);
  bool sensorOutOfRange = sensorLowFault || sensorHighFault;
  bool sensorInRange    = (volts >= SENSOR_RESTORE_LOW_V) && (volts <= SENSOR_RESTORE_HIGH_V);

  if (sensorOutOfRange) {
    sensorOkPending = false;
    if (!sensorBadPending) {
      sensorBadPending = true;
      sensorBadMs = now;
    } else if ((now - sensorBadMs) >= FAULT_DEBOUNCE_MS) {
      sensorFault = true;
    }
  } else {
    sensorBadPending = false;
    if (sensorFault && sensorInRange) {
      if (!sensorOkPending) {
        sensorOkPending = true;
        sensorOkMs = now;
      } else if ((now - sensorOkMs) >= CLEAR_DEBOUNCE_MS) {
        sensorFault = false;
      }
    } else {
      sensorOkPending = false;
    }
  }

  if (sensorLowFault) {
    pressureOut = 0.0f;
  } else {
    float p = (volts - SENSOR_VOLTS_0BAR) / SENSOR_VOLTS_PER_BAR;
    if (p < 0.0f) p = 0.0f;
    pressureOut = p;
  }
}

void runControlStep(unsigned long now) {
  float p = 0.0f;
  updateInputsAndFaults(now, p);
  lastPressureBar = p;
  recordPressureSample(now, p);

  // Global interlock: stop all pumps immediately on low water or sensor failure
  if (lowWater || sensorFault) {
    stopAllPumps(now);
    applyOutputs();
    return;
  }

  // Compute safe upper thresholds capped below 5.0 bar
  float pHigh3 = setpointBar + CUTOUT_OFFSET_3;
  if (pHigh3 > P_CEIL_3) pHigh3 = P_CEIL_3;

  float pHigh2 = setpointBar + CUTOUT_OFFSET_2;
  if (pHigh2 > P_CEIL_2) pHigh2 = P_CEIL_2;

  float pHigh1 = setpointBar + CUTOUT_OFFSET_1;
  if (pHigh1 > P_CEIL_1) pHigh1 = P_CEIL_1;

  float pEmerg = setpointBar + CUTOUT_EMERG;
  if (pEmerg > P_CEIL_EMERG) pEmerg = P_CEIL_EMERG;

  if (p >= pEmerg) {
    stopAllPumps(now);
    applyOutputs();
    return;
  }

  uint8_t running = countRunning();

  // Cut-out (stage down) logic
  if (running > 0 && (now - lastAnyStopMs) >= MIN_STOP_GAP_MS) {
    bool shouldStopOne = false;
    if (running == 3 && p >= pHigh3) {
      shouldStopOne = true;
    } else if (running == 2 && p >= pHigh2) {
      shouldStopOne = true;
    } else if (running == 1 && p >= pHigh1) {
      shouldStopOne = true;
    }
    if (shouldStopOne) {
      int8_t idx = pickPumpToStop();
      if (idx >= 0) {
        stopPump((uint8_t)idx, now);
      }
    }
  }

  // Recompute running count after potential cut-out
  running = countRunning();

  // Cut-in (stage up) logic:
  // - From 0 -> 1 pump: start immediately at cut-in threshold.
  // - From 1 -> 2 or 2 -> 3: only add another pump if pressure is falling or stalled
  //   (< 0.030 bar rise over 1.5 s), avoiding burning all 3 restart timers during a light cold start.
  bool needStart = false;
  if (running == 0 && p <= (setpointBar + CUTIN_OFFSET_1)) {
    needStart = true;
  } else if (running == 1 && p <= (setpointBar + CUTIN_OFFSET_2) && isPressureStalledOrFalling(p)) {
    needStart = true;
  } else if (running == 2 && p <= (setpointBar + CUTIN_OFFSET_3) && isPressureStalledOrFalling(p)) {
    needStart = true;
  }

  if (needStart) {
    int8_t idx = pickPumpToStart(now);
    if (idx >= 0) {
      startPump((uint8_t)idx, now);
    }
  }

  applyOutputs();
}

// ---------------------------------------------------------------------------
// Arduino Entry Points
// ---------------------------------------------------------------------------
void setup() {
  for (uint8_t i = 0; i < 3; ++i) {
    pinMode(PIN_PUMPS[i], OUTPUT);
    digitalWrite(PIN_PUMPS[i], LOW);
    pinMode(PIN_HEALTHY[i], INPUT);
  }
  pinMode(PIN_ALARM, OUTPUT);
  digitalWrite(PIN_ALARM, LOW);
  pinMode(PIN_LEVEL, INPUT);

  Serial.begin(115200);
  setpointBar = loadConfig();
  lastTickMs = millis() - CONTROL_TICK_MS;
}

void loop() {
  pollSerial();
  unsigned long now = millis();
  if ((now - lastTickMs) >= CONTROL_TICK_MS) {
    lastTickMs = now;
    runControlStep(now);
  }
}
