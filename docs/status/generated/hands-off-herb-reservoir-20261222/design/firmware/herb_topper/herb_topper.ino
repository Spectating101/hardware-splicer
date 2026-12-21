/*
 * herb_topper.ino - Balcony 12 L Hydroponic Reservoir Topper Controller
 * Target MCU: ATmega328P @ 16 MHz (Arduino Nano / Uno compatible)
 *
 * Keeps reservoir between 40% (low_switch) and 85% (high_switch).
 * Safety trips:
 *   - dry_switch      (D4, active-HIGH, NC to GND: open = dry or broken wire)
 *   - overflow_switch (D5, active-HIGH, NC to GND: open = >=90% or broken wire)
 *   - stuck/contradictory switches (low_switch AND high_switch both active)
 *   - fill timeout (pump running > 15 min continuously without reaching high_switch)
 *
 * Operator inputs:
 *   - reset_btn (D6, active-LOW to GND with INPUT_PULLUP): clears latched fault
 *     only after all fault conditions are gone.
 */

#include <Arduino.h>

// Pin definitions (ATmega328P / Arduino Nano/Uno)
static const uint8_t PIN_LOW_SW      = 2;   // D2: NO to GND, active-LOW at <=40%
static const uint8_t PIN_HIGH_SW     = 3;   // D3: NO to GND, active-LOW at >=85%
static const uint8_t PIN_DRY_SW      = 4;   // D4: NC to GND, active-HIGH when dry/open
static const uint8_t PIN_OVERFLOW_SW = 5;   // D5: NC to GND, active-HIGH at >=90%/open
static const uint8_t PIN_RESET_BTN   = 6;   // D6: NO to GND, active-LOW reset button
static const uint8_t PIN_FILL_PUMP   = 8;   // D8: active-HIGH gate drive to Q2 (pump)
static const uint8_t PIN_ALARM_BUZZ  = 9;   // D9: active-HIGH gate drive to Q3 (buzzer)
static const uint8_t PIN_STATUS_LED  = 13;  // D13: heartbeat / fault indicator LED

// Timing constants (ms)
static const unsigned long BOOT_GRACE_MS      = 500UL;     // Let contacts/rails settle at power-up
static const unsigned long DEBOUNCE_MS        = 150UL;     // Wave chatter rejection on float switches
static const unsigned long RESET_HOLD_MS      = 100UL;     // Prevent accidental glitch reset
static const unsigned long MIN_PUMP_OFF_MS    = 2000UL;    // Minimum off dwell (prevents short-cycling)
static const unsigned long MAX_FILL_RUN_MS    = 900000UL;  // 15 min max continuous run (covers 0->85% at 0.6x flow minus drain)
static const unsigned long HEARTBEAT_MS       = 1000UL;

// Fault bitmask
enum FaultFlags : uint8_t {
  FAULT_NONE          = 0x00,
  FAULT_DRY_BUCKET    = 0x01,
  FAULT_OVERFLOW      = 0x02,
  FAULT_SWITCH_CONFL  = 0x04,
  FAULT_FILL_TIMEOUT  = 0x08
};

struct DebouncedInput {
  bool stable;
  bool last_raw;
  unsigned long changed_at;

  void begin(bool initial_raw, unsigned long now) {
    stable = initial_raw;
    last_raw = initial_raw;
    changed_at = now;
  }

  bool update(bool raw, unsigned long now, unsigned long debounce_ms) {
    if (raw != last_raw) {
      last_raw = raw;
      changed_at = now;
    } else if ((now - changed_at) >= debounce_ms) {
      stable = raw;
    }
    return stable;
  }
};

static DebouncedInput db_low;
static DebouncedInput db_high;
static DebouncedInput db_dry;
static DebouncedInput db_overflow;
static DebouncedInput db_reset;

static unsigned long boot_ms        = 0;
static unsigned long last_stop_ms   = 0;
static unsigned long fill_start_ms  = 0;
static unsigned long last_blink_ms  = 0;

static bool boot_done      = false;
static bool filling        = false;
static bool led_state      = false;
static uint8_t fault_latch = FAULT_NONE;

// Read raw logical active state for each switch
static inline bool readLowActive()      { return digitalRead(PIN_LOW_SW) == LOW; }
static inline bool readHighActive()     { return digitalRead(PIN_HIGH_SW) == LOW; }
static inline bool readDryActive()      { return digitalRead(PIN_DRY_SW) == HIGH; }
static inline bool readOverflowActive() { return digitalRead(PIN_OVERFLOW_SW) == HIGH; }
static inline bool readResetActive()    { return digitalRead(PIN_RESET_BTN) == LOW; }

static void stopPump(unsigned long now) {
  if (filling) {
    filling = false;
    last_stop_ms = now;
  }
  digitalWrite(PIN_FILL_PUMP, LOW);
}

static void logFault(const char* msg, uint8_t code) {
  Serial.print(F("FAULT: "));
  Serial.print(msg);
  Serial.print(F(" mask=0x"));
  Serial.println(code, HEX);
}

void setup() {
  // Drive outputs OFF immediately before switching mode to avoid startup glitches
  digitalWrite(PIN_FILL_PUMP, LOW);
  digitalWrite(PIN_ALARM_BUZZ, LOW);
  digitalWrite(PIN_STATUS_LED, LOW);
  pinMode(PIN_FILL_PUMP, OUTPUT);
  pinMode(PIN_ALARM_BUZZ, OUTPUT);
  pinMode(PIN_STATUS_LED, OUTPUT);

  // Pull-ups enabled on all digital inputs (PCB also fits external 10k pull-ups + 100nF RC)
  pinMode(PIN_LOW_SW, INPUT_PULLUP);
  pinMode(PIN_HIGH_SW, INPUT_PULLUP);
  pinMode(PIN_DRY_SW, INPUT_PULLUP);
  pinMode(PIN_OVERFLOW_SW, INPUT_PULLUP);
  pinMode(PIN_RESET_BTN, INPUT_PULLUP);

  Serial.begin(115200);
  Serial.println(F("HERB-TOPPER BOOT"));

  unsigned long now = millis();
  boot_ms = now;
  last_stop_ms = now - MIN_PUMP_OFF_MS;  // Allow immediate fill after boot grace if needed

  db_low.begin(readLowActive(), now);
  db_high.begin(readHighActive(), now);
  db_dry.begin(readDryActive(), now);
  db_overflow.begin(readOverflowActive(), now);
  db_reset.begin(readResetActive(), now);
}

void loop() {
  unsigned long now = millis();

  // Sample raw instantaneous states
  bool raw_low      = readLowActive();
  bool raw_high     = readHighActive();
  bool raw_dry      = readDryActive();
  bool raw_overflow = readOverflowActive();
  bool raw_reset    = readResetActive();

  // Update debounced states
  bool deb_low      = db_low.update(raw_low, now, DEBOUNCE_MS);
  bool deb_high     = db_high.update(raw_high, now, DEBOUNCE_MS);
  bool deb_dry      = db_dry.update(raw_dry, now, DEBOUNCE_MS);
  bool deb_overflow = db_overflow.update(raw_overflow, now, DEBOUNCE_MS);
  bool deb_reset    = db_reset.update(raw_reset, now, RESET_HOLD_MS);

  // Power-up grace period: keep outputs OFF while rails/contacts settle
  if (!boot_done) {
    stopPump(now);
    digitalWrite(PIN_ALARM_BUZZ, LOW);
    if ((now - boot_ms) >= BOOT_GRACE_MS) {
      boot_done = true;
      // Re-seed debounced states cleanly from settled inputs? Keep debouncing history
      // so an active fault already present at startup latches right after grace.
      Serial.println(F("READY"));
    }
    return;
  }

  // Immediate safety inhibit (act on raw reading NOW; debounce confirms fault latch/alarm)
  bool immediate_inhibit = raw_dry || raw_overflow || (raw_low && raw_high);
  if (immediate_inhibit) {
    stopPump(now);
  }

  // Confirm and latch safety faults (debounced so wave splash doesn't false-latch)
  if (deb_dry && !(fault_latch & FAULT_DRY_BUCKET)) {
    fault_latch |= FAULT_DRY_BUCKET;
    stopPump(now);
    logFault("DRY_BUCKET", fault_latch);
  }
  if (deb_overflow && !(fault_latch & FAULT_OVERFLOW)) {
    fault_latch |= FAULT_OVERFLOW;
    stopPump(now);
    logFault("OVERFLOW", fault_latch);
  }
  if (deb_low && deb_high && !(fault_latch & FAULT_SWITCH_CONFL)) {
    fault_latch |= FAULT_SWITCH_CONFL;
    stopPump(now);
    logFault("SWITCH_CONFLICT", fault_latch);
  }

  // Secondary timeout protection if pump runs too long (stuck-low switch or broken hose)
  if (filling && ((now - fill_start_ms) >= MAX_FILL_RUN_MS)) {
    if (!(fault_latch & FAULT_FILL_TIMEOUT)) {
      fault_latch |= FAULT_FILL_TIMEOUT;
      stopPump(now);
      logFault("FILL_TIMEOUT", fault_latch);
    }
  }

  // Operator reset clears latch ONLY when all active fault causes are gone
  if (fault_latch != FAULT_NONE) {
    bool all_clear = !raw_dry && !raw_overflow && !(raw_low && raw_high) && !deb_dry && !deb_overflow && !(deb_low && deb_high);
    if (deb_reset && all_clear) {
      fault_latch = FAULT_NONE;
      last_stop_ms = now;
      Serial.println(F("FAULT CLEARED"));
    }
  }

  // Normal hysteresis control when no fault is latched and no immediate inhibit
  if (fault_latch != FAULT_NONE || immediate_inhibit) {
    stopPump(now);
  } else {
    if (filling) {
      // Stop as soon as high switch reads active (raw OR debounced) to avoid overshoot
      if (raw_high || deb_high) {
        stopPump(now);
        Serial.println(F("FILL STOP"));
      }
    } else {
      // Start filling only when low switch is debounced active, high switch is inactive,
      // and minimum off dwell has elapsed
      if (deb_low && !deb_high && !raw_high && ((now - last_stop_ms) >= MIN_PUMP_OFF_MS)) {
        filling = true;
        fill_start_ms = now;
        Serial.println(F("FILL START"));
      }
    }
  }

  // Drive outputs unconditionally every pass
  digitalWrite(PIN_FILL_PUMP, filling ? HIGH : LOW);
  digitalWrite(PIN_ALARM_BUZZ, (fault_latch != FAULT_NONE) ? HIGH : LOW);

  // Heartbeat LED: steady blink when OK, fast blink when faulted
  unsigned long period = (fault_latch != FAULT_NONE) ? 200UL : HEARTBEAT_MS;
  if ((now - last_blink_ms) >= period) {
    last_blink_ms = now;
    led_state = !led_state;
    digitalWrite(PIN_STATUS_LED, led_state ? HIGH : LOW);
  }
}
