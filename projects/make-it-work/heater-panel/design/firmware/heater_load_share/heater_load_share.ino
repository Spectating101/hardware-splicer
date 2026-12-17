/*
 * Water-Heater Load-Sharing Controller
 * Target: ATmega2560 industrial PLC (Controllino MEGA / Arduino Mega 2560)
 * FQBN: arduino:avr:mega
 *
 * Controls 6 x 220V 4kW water heater contactors (active HIGH 24V outputs)
 * with 6 x AC current-sensing relay feedback inputs (active HIGH 24V).
 *
 * Control Rules:
 * - At power-up, all outputs start LOW and heaters are probed sequentially
 *   so multiple heaters calling on power restoration do not start together.
 * - Up to `maxActive` (default 2) heaters may heat concurrently.
 * - Once probed and idle, a heater's contactor stays closed (HIGH) so it
 *   can heat immediately when its thermostat calls.
 * - If a heater starts drawing current while `maxActive` slots are already
 *   occupied, its contactor is opened (LOW) and it is appended to a FIFO queue.
 * - When a heating heater stops drawing current, the oldest queued heater
 *   is resumed; if it draws no current within `resumeTimeoutMs`, its
 *   thermostat is no longer calling, so it leaves the queue (contactor stays
 *   closed as IDLE) and the next queued heater is resumed.
 * - USB Serial (115200 baud, line-oriented) allows live adjustment of `MAX`
 *   and timing parameters without reprogramming.
 */

#include <Arduino.h>
#include <EEPROM.h>
#include <ctype.h>
#include <string.h>
#include "types.h"

// Arduino Mega pin numbers corresponding to Controllino MEGA D0..D5 and A0..A5
static const uint8_t OUTPUT_PINS[NUM_HEATERS] = {2, 3, 4, 5, 6, 7};
static const uint8_t SENSE_PINS[NUM_HEATERS]  = {54, 55, 56, 57, 58, 59};

// Parameter limits and defaults
static const uint8_t  DEFAULT_MAX_ACTIVE       = 2;
static const uint16_t DEFAULT_RESUME_MS        = 1200;
static const uint16_t DEFAULT_PROBE_MS         = 800;
static const uint16_t DEFAULT_DEBOUNCE_MS      = 40;
static const uint16_t DEFAULT_MIN_OFF_MS       = 500;
static const uint16_t DEFAULT_STAGGER_MS       = 200;
// Current seen this long after the output opened means the contactor is welded (the current relay
// releases within about 0.5 s of the load stopping)
static const uint16_t WELD_MS                  = 1500;

static const uint16_t EEPROM_MAGIC             = 0x4857; // "HW"
static const uint8_t  EEPROM_VERSION           = 1;
static const int      EEPROM_ADDR              = 0;

static Config cfg;

static HeaterState state[NUM_HEATERS];
static bool rawSense[NUM_HEATERS];
static bool stableSense[NUM_HEATERS];
static unsigned long senseChangedMs[NUM_HEATERS];
static unsigned long stateStartMs[NUM_HEATERS];
static unsigned long heatingStartMs[NUM_HEATERS];
static unsigned long lastOffMs[NUM_HEATERS];
static unsigned long lastAnyCloseMs = 0;
static bool hasClosedOnce = false;

// FIFO queue of paused heater indices (0..5)
static uint8_t queueBuf[NUM_HEATERS];
static uint8_t queueHead = 0;
static uint8_t queueCount = 0;

static uint8_t nextProbeIdx = 0;
static bool startupDone = false;

// Non-blocking serial line buffer
static const uint8_t CMD_BUF_SIZE = 64;
static char cmdBuf[CMD_BUF_SIZE];
static uint8_t cmdLen = 0;
static bool cmdOverflow = false;

static uint8_t computeConfigCrc(const Config& c) {
  const uint8_t* bytes = reinterpret_cast<const uint8_t*>(&c);
  uint8_t crc = 0x5A;
  // Exclude the final crc byte itself
  for (size_t i = 0; i < sizeof(Config) - 1; ++i) {
    crc ^= bytes[i];
    crc = static_cast<uint8_t>((crc << 1) | (crc >> 7));
  }
  return crc;
}

static void setDefaults(Config& c) {
  c.magic           = EEPROM_MAGIC;
  c.version         = EEPROM_VERSION;
  c.maxActive       = DEFAULT_MAX_ACTIVE;
  c.resumeTimeoutMs = DEFAULT_RESUME_MS;
  c.probeTimeoutMs  = DEFAULT_PROBE_MS;
  c.debounceMs      = DEFAULT_DEBOUNCE_MS;
  c.minOffMs        = DEFAULT_MIN_OFF_MS;
  c.staggerCloseMs  = DEFAULT_STAGGER_MS;
  c.crc             = computeConfigCrc(c);
}

static bool isValidConfig(const Config& c) {
  if (c.magic != EEPROM_MAGIC || c.version != EEPROM_VERSION) return false;
  if (c.crc != computeConfigCrc(c)) return false;
  if (c.maxActive > NUM_HEATERS) return false;
  if (c.resumeTimeoutMs < 400 || c.resumeTimeoutMs > 10000) return false;
  if (c.probeTimeoutMs < 400 || c.probeTimeoutMs > 5000) return false;
  if (c.debounceMs > 500) return false;
  if (c.minOffMs > 10000) return false;
  if (c.staggerCloseMs > 5000) return false;
  return true;
}

static void saveConfig() {
  cfg.magic   = EEPROM_MAGIC;
  cfg.version = EEPROM_VERSION;
  cfg.crc     = computeConfigCrc(cfg);
  EEPROM.put(EEPROM_ADDR, cfg);
}

static void loadConfig() {
  Config stored;
  EEPROM.get(EEPROM_ADDR, stored);
  if (isValidConfig(stored)) {
    cfg = stored;
  } else {
    setDefaults(cfg);
  }
}

static void setHeaterOutput(uint8_t idx, bool high, unsigned long now) {
  digitalWrite(OUTPUT_PINS[idx], high ? HIGH : LOW);
  if (high) {
    lastAnyCloseMs = now;
    hasClosedOnce = true;
  } else {
    lastOffMs[idx] = now;
  }
}

static bool inQueue(uint8_t idx) {
  for (uint8_t k = 0; k < queueCount; ++k) {
    uint8_t pos = static_cast<uint8_t>((queueHead + k) % NUM_HEATERS);
    if (queueBuf[pos] == idx) return true;
  }
  return false;
}

static void enqueueTail(uint8_t idx) {
  if (inQueue(idx) || queueCount >= NUM_HEATERS) return;
  uint8_t pos = static_cast<uint8_t>((queueHead + queueCount) % NUM_HEATERS);
  queueBuf[pos] = idx;
  ++queueCount;
}

static void enqueueFront(uint8_t idx) {
  if (inQueue(idx) || queueCount >= NUM_HEATERS) return;
  queueHead = static_cast<uint8_t>((queueHead + NUM_HEATERS - 1) % NUM_HEATERS);
  queueBuf[queueHead] = idx;
  ++queueCount;
}

static uint8_t peekQueue() {
  return queueBuf[queueHead];
}

static uint8_t dequeueHead() {
  uint8_t idx = queueBuf[queueHead];
  queueHead = static_cast<uint8_t>((queueHead + 1) % NUM_HEATERS);
  --queueCount;
  return idx;
}

static void removeFromQueue(uint8_t idx) {
  uint8_t kept = 0;
  uint8_t buf[NUM_HEATERS];
  for (uint8_t k = 0; k < queueCount; ++k) {
    uint8_t v = queueBuf[(queueHead + k) % NUM_HEATERS];
    if (v != idx) buf[kept++] = v;
  }
  queueHead = 0;
  queueCount = kept;
  for (uint8_t k = 0; k < kept; ++k) queueBuf[k] = buf[k];
}

static uint8_t countReservedSlots() {
  uint8_t count = 0;
  for (uint8_t i = 0; i < NUM_HEATERS; ++i) {
    if (state[i] == ST_HEATING || state[i] == ST_RESUMING || state[i] == ST_PROBING ||
        (state[i] == ST_FAULT && stableSense[i])) {
      ++count;
    }
  }
  return count;
}

static void pauseToTail(uint8_t idx, unsigned long now) {
  state[idx] = ST_PAUSED;
  stateStartMs[idx] = now;
  setHeaterOutput(idx, false, now);
  enqueueTail(idx);
}

static void pauseToFront(uint8_t idx, unsigned long now) {
  state[idx] = ST_PAUSED;
  stateStartMs[idx] = now;
  setHeaterOutput(idx, false, now);
  enqueueFront(idx);
}

static void enforceMaxLimit(unsigned long now) {
  while (countReservedSlots() > cfg.maxActive) {
    // 1. Abort any active startup probe first (we don't know if it's calling yet)
    bool acted = false;
    for (int8_t i = NUM_HEATERS - 1; i >= 0; --i) {
      if (state[i] == ST_PROBING) {
        state[i] = ST_UNPROBED;
        stateStartMs[i] = now;
        setHeaterOutput(static_cast<uint8_t>(i), false, now);
        if (static_cast<uint8_t>(i) < nextProbeIdx) {
          nextProbeIdx = static_cast<uint8_t>(i);
          startupDone = false;
        }
        acted = true;
        break;
      }
    }
    if (acted) continue;

    // 2. If a heater is mid-resume (not yet confirmed heating), return it to front of queue
    int8_t newestResuming = -1;
    unsigned long newestResumingStart = 0;
    for (uint8_t i = 0; i < NUM_HEATERS; ++i) {
      if (state[i] == ST_RESUMING) {
        if (newestResuming < 0 || (stateStartMs[i] - newestResumingStart) < 0x80000000UL) {
          newestResuming = static_cast<int8_t>(i);
          newestResumingStart = stateStartMs[i];
        }
      }
    }
    if (newestResuming >= 0) {
      pauseToFront(static_cast<uint8_t>(newestResuming), now);
      continue;
    }

    // 3. Otherwise pause the most recently started HEATING heater
    int8_t newestHeating = -1;
    unsigned long newestHeatingStart = 0;
    for (uint8_t i = 0; i < NUM_HEATERS; ++i) {
      if (state[i] == ST_HEATING) {
        if (newestHeating < 0 || (heatingStartMs[i] - newestHeatingStart) < 0x80000000UL) {
          newestHeating = static_cast<int8_t>(i);
          newestHeatingStart = heatingStartMs[i];
        }
      }
    }
    if (newestHeating >= 0) {
      pauseToTail(static_cast<uint8_t>(newestHeating), now);
    } else {
      break;
    }
  }
}

static void updateInputs(unsigned long now) {
  for (uint8_t i = 0; i < NUM_HEATERS; ++i) {
    bool reading = (digitalRead(SENSE_PINS[i]) == HIGH);
    if (reading != rawSense[i]) {
      rawSense[i] = reading;
      senseChangedMs[i] = now;
    }
    if ((now - senseChangedMs[i]) >= cfg.debounceMs) {
      stableSense[i] = rawSense[i];
    }
  }
}

static void updateHeaterStates(unsigned long now) {
  for (uint8_t i = 0; i < NUM_HEATERS; ++i) {
    switch (state[i]) {
      case ST_UNPROBED:
      case ST_PAUSED:
        // Contactor is open; a decaying reading is ignored, but current that lasts means a welded contactor
        if (stableSense[i] && (now - lastOffMs[i]) >= WELD_MS && (now - senseChangedMs[i]) >= WELD_MS) {
          state[i] = ST_FAULT;
          stateStartMs[i] = now;
          removeFromQueue(i);
          Serial.print(F("FAULT WELD "));
          Serial.println(i + 1);
        }
        break;

      case ST_FAULT:
        // Cannot be switched off; counted as a slot while it draws so the others are held back
        break;

      case ST_PROBING:
        if (stableSense[i]) {
          // Reserved slot was already counted for ST_PROBING
          if (countReservedSlots() <= cfg.maxActive) {
            state[i] = ST_HEATING;
            stateStartMs[i] = now;
            heatingStartMs[i] = now;
          } else {
            pauseToTail(i, now);
          }
        } else if ((now - stateStartMs[i]) >= cfg.probeTimeoutMs) {
          state[i] = ST_IDLE;
          stateStartMs[i] = now;
        }
        break;

      case ST_IDLE:
        if (stableSense[i]) {
          // A heater calling again joins the back of the queue when others are already waiting
          if (countReservedSlots() < cfg.maxActive && queueCount == 0) {
            state[i] = ST_HEATING;
            stateStartMs[i] = now;
            heatingStartMs[i] = now;
          } else {
            pauseToTail(i, now);
          }
        }
        break;

      case ST_HEATING:
        if (!stableSense[i]) {
          // Thermostat satisfied; keep contactor closed in IDLE
          state[i] = ST_IDLE;
          stateStartMs[i] = now;
        }
        break;

      case ST_RESUMING:
        if (stableSense[i]) {
          if (countReservedSlots() <= cfg.maxActive) {
            state[i] = ST_HEATING;
            stateStartMs[i] = now;
            heatingStartMs[i] = now;
          } else {
            pauseToTail(i, now);
          }
        } else if ((now - stateStartMs[i]) >= cfg.resumeTimeoutMs) {
          // No current drawn within resume window -> thermostat no longer calls
          state[i] = ST_IDLE;
          stateStartMs[i] = now;
        }
        break;
    }
  }
}

static bool canCloseContactorNow(unsigned long now) {
  if (!hasClosedOnce) return true;
  return (now - lastAnyCloseMs) >= cfg.staggerCloseMs;
}

static void scheduleNextHeater(unsigned long now) {
  if (countReservedSlots() >= cfg.maxActive) return;
  if (!canCloseContactorNow(now)) return;

  // Priority 1: Resume oldest paused heater in FIFO order
  if (queueCount > 0) {
    uint8_t headIdx = peekQueue();
    if ((now - lastOffMs[headIdx]) >= cfg.minOffMs && !stableSense[headIdx]) {
      dequeueHead();
      state[headIdx] = ST_RESUMING;
      stateStartMs[headIdx] = now;
      setHeaterOutput(headIdx, true, now);
    }
    return;
  }

  // Priority 2: Continue initial startup scan for any unprobed heater
  if (!startupDone) {
    while (nextProbeIdx < NUM_HEATERS && state[nextProbeIdx] != ST_UNPROBED) {
      ++nextProbeIdx;
    }
    if (nextProbeIdx < NUM_HEATERS) {
      uint8_t idx = nextProbeIdx++;
      state[idx] = ST_PROBING;
      stateStartMs[idx] = now;
      setHeaterOutput(idx, true, now);
      if (nextProbeIdx >= NUM_HEATERS) {
        // Remaining probes will complete once ST_PROBING finishes
      }
    } else {
      startupDone = true;
    }
  }
}

static bool parseUnsignedLong(const char* s, unsigned long* outVal) {
  if (s == nullptr || *s == '\0') return false;
  unsigned long val = 0;
  for (const char* p = s; *p != '\0'; ++p) {
    if (!isdigit(static_cast<unsigned char>(*p))) return false;
    unsigned long d = static_cast<unsigned long>(*p - '0');
    if (val > (0xFFFFFFFFUL - d) / 10UL) return false;
    val = val * 10UL + d;
  }
  *outVal = val;
  return true;
}

static void printStatus() {
  Serial.print(F("MAX "));
  Serial.print(cfg.maxActive);
  Serial.print(F(" RESERVED "));
  Serial.print(countReservedSlots());
  Serial.print(F(" STATES"));
  for (uint8_t i = 0; i < NUM_HEATERS; ++i) {
    Serial.print(' ');
    Serial.print(i + 1);
    Serial.print(':');
    switch (state[i]) {
      case ST_UNPROBED: Serial.print('U'); break;
      case ST_PROBING:  Serial.print('B'); break;
      case ST_IDLE:     Serial.print('I'); break;
      case ST_HEATING:  Serial.print('H'); break;
      case ST_PAUSED:   Serial.print('P'); break;
      case ST_RESUMING: Serial.print('R'); break;
      case ST_FAULT:    Serial.print('F'); break;
    }
  }
  Serial.print(F(" QUEUE"));
  if (queueCount == 0) {
    Serial.print(F(" -"));
  } else {
    for (uint8_t k = 0; k < queueCount; ++k) {
      uint8_t pos = static_cast<uint8_t>((queueHead + k) % NUM_HEATERS);
      Serial.print(' ');
      Serial.print(queueBuf[pos] + 1);
    }
  }
  Serial.println();
}

static void handleCommand(char* line, unsigned long now) {
  // Upper-case in place and tokenize on spaces/tabs
  for (char* p = line; *p != '\0'; ++p) {
    *p = static_cast<char>(toupper(static_cast<unsigned char>(*p)));
  }

  char* tok[4] = {nullptr, nullptr, nullptr, nullptr};
  uint8_t nTok = 0;
  char* savePtr = nullptr;
  char* t = strtok_r(line, " \t", &savePtr);
  while (t != nullptr && nTok < 4) {
    tok[nTok++] = t;
    t = strtok_r(nullptr, " \t", &savePtr);
  }
  if (nTok == 0) return;

  if (nTok == 1 && strcmp(tok[0], "STATUS") == 0) {
    printStatus();
    return;
  }

  if (nTok == 1 && strcmp(tok[0], "DEFAULTS") == 0) {
    setDefaults(cfg);
    saveConfig();
    enforceMaxLimit(now);
    Serial.println(F("DEFAULTS OK"));
    return;
  }

  if (nTok == 1 && strcmp(tok[0], "HELP") == 0) {
    Serial.println(F("CMDS: SET MAX <0..6>, GET MAX, SET RESUME_MS <400..10000>, SET PROBE_MS <400..5000>, SET DEBOUNCE_MS <0..500>, SET MIN_OFF_MS <0..10000>, SET STAGGER_MS <0..5000>, GET PARAMS, STATUS, DEFAULTS"));
    return;
  }

  if (nTok == 2 && strcmp(tok[0], "GET") == 0) {
    if (strcmp(tok[1], "MAX") == 0) {
      Serial.print(F("MAX "));
      Serial.println(cfg.maxActive);
    } else if (strcmp(tok[1], "PARAMS") == 0) {
      Serial.print(F("MAX="));        Serial.print(cfg.maxActive);
      Serial.print(F(" RESUME_MS=")); Serial.print(cfg.resumeTimeoutMs);
      Serial.print(F(" PROBE_MS="));  Serial.print(cfg.probeTimeoutMs);
      Serial.print(F(" DEBOUNCE_MS=")); Serial.print(cfg.debounceMs);
      Serial.print(F(" MIN_OFF_MS="));  Serial.print(cfg.minOffMs);
      Serial.print(F(" STAGGER_MS="));  Serial.println(cfg.staggerCloseMs);
    } else {
      Serial.println(F("ERR UNKNOWN_PARAM"));
    }
    return;
  }

  if (nTok == 3 && strcmp(tok[0], "SET") == 0) {
    unsigned long val = 0;
    if (!parseUnsignedLong(tok[2], &val)) {
      Serial.println(F("ERR BAD_VALUE"));
      return;
    }

    if (strcmp(tok[1], "MAX") == 0) {
      if (val > NUM_HEATERS) {
        Serial.println(F("ERR MAX_RANGE"));
        return;
      }
      cfg.maxActive = static_cast<uint8_t>(val);
      saveConfig();
      enforceMaxLimit(now);
      Serial.print(F("MAX "));
      Serial.println(cfg.maxActive);
      return;
    }

    if (strcmp(tok[1], "RESUME_MS") == 0) {
      if (val < 400 || val > 10000) {
        Serial.println(F("ERR RESUME_MS_RANGE"));
        return;
      }
      cfg.resumeTimeoutMs = static_cast<uint16_t>(val);
      saveConfig();
      Serial.print(F("RESUME_MS "));
      Serial.println(cfg.resumeTimeoutMs);
      return;
    }

    if (strcmp(tok[1], "PROBE_MS") == 0) {
      if (val < 400 || val > 5000) {
        Serial.println(F("ERR PROBE_MS_RANGE"));
        return;
      }
      cfg.probeTimeoutMs = static_cast<uint16_t>(val);
      saveConfig();
      Serial.print(F("PROBE_MS "));
      Serial.println(cfg.probeTimeoutMs);
      return;
    }

    if (strcmp(tok[1], "DEBOUNCE_MS") == 0) {
      if (val > 500) {
        Serial.println(F("ERR DEBOUNCE_MS_RANGE"));
        return;
      }
      cfg.debounceMs = static_cast<uint16_t>(val);
      saveConfig();
      Serial.print(F("DEBOUNCE_MS "));
      Serial.println(cfg.debounceMs);
      return;
    }

    if (strcmp(tok[1], "MIN_OFF_MS") == 0) {
      if (val > 10000) {
        Serial.println(F("ERR MIN_OFF_MS_RANGE"));
        return;
      }
      cfg.minOffMs = static_cast<uint16_t>(val);
      saveConfig();
      Serial.print(F("MIN_OFF_MS "));
      Serial.println(cfg.minOffMs);
      return;
    }

    if (strcmp(tok[1], "STAGGER_MS") == 0) {
      if (val > 5000) {
        Serial.println(F("ERR STAGGER_MS_RANGE"));
        return;
      }
      cfg.staggerCloseMs = static_cast<uint16_t>(val);
      saveConfig();
      Serial.print(F("STAGGER_MS "));
      Serial.println(cfg.staggerCloseMs);
      return;
    }

    Serial.println(F("ERR UNKNOWN_PARAM"));
    return;
  }

  Serial.println(F("ERR UNKNOWN_CMD"));
}

static void pollSerial(unsigned long now) {
  while (Serial.available() > 0) {
    int ch = Serial.read();
    if (ch < 0) break;
    char c = static_cast<char>(ch);

    if (c == '\r' || c == '\n') {
      if (cmdOverflow) {
        cmdOverflow = false;
        cmdLen = 0;
        Serial.println(F("ERR LINE_TOO_LONG"));
      } else if (cmdLen > 0) {
        cmdBuf[cmdLen] = '\0';
        handleCommand(cmdBuf, now);
        cmdLen = 0;
      }
    } else {
      if (!cmdOverflow) {
        if (cmdLen < CMD_BUF_SIZE - 1) {
          cmdBuf[cmdLen++] = c;
        } else {
          cmdOverflow = true;
        }
      }
    }
  }
}

void setup() {
  Serial.begin(115200);
  loadConfig();

  unsigned long now = millis();
  for (uint8_t i = 0; i < NUM_HEATERS; ++i) {
    pinMode(OUTPUT_PINS[i], OUTPUT);
    digitalWrite(OUTPUT_PINS[i], LOW);
    pinMode(SENSE_PINS[i], INPUT);

    state[i]          = ST_UNPROBED;
    rawSense[i]       = false;
    stableSense[i]    = false;
    senseChangedMs[i] = now;
    stateStartMs[i]   = now;
    heatingStartMs[i] = now;
    lastOffMs[i]      = now;
  }
}

void loop() {
  unsigned long now = millis();
  pollSerial(now);
  updateInputs(now);
  updateHeaterStates(now);
  enforceMaxLimit(now);
  scheduleNextHeater(now);
}
