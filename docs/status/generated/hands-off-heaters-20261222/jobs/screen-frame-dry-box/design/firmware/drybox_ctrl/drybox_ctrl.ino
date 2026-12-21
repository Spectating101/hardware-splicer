#include <Arduino.h>
#include <EEPROM.h>

// Pin definitions (Arduino Uno / ATmega328P)
const int PIN_HEATER      = 3;   // SSR control output (HIGH = heater ON)
const int PIN_CUTOFF      = 4;   // Independent series safety relay (HIGH = enabled, LOW = hard cutoff)
const int PIN_FAN_PWM     = 5;   // 12V PWM / MOSFET fan drive (HIGH = fan ON)
const int PIN_TEMP_PROBE  = A0;  // 10k NTC (NCU18XH103J60RB) with 10k pull-up to 5.0V
const int PIN_BTN_START   = 6;   // Active LOW momentary start/pause button
const int PIN_BTN_RESET   = 7;   // Active LOW momentary fault reset button
const int PIN_BTN_T_UP    = 8;   // Active LOW timer +5 min button
const int PIN_BTN_T_DOWN  = 9;   // Active LOW timer -5 min button
const int PIN_LED_FAULT   = 13;  // Fault indicator LED

// Thermal targets and safety limits (all temperatures in deg C)
const float WORKING_TEMP_C     = 44.0f;  // Target drying setpoint (well below 55.0 C ceiling)
const float HYST_LOW_C         = 0.5f;   // Turn heater on below 43.5 C
const float HYST_HIGH_C        = 0.2f;   // Turn heater off above 44.2 C
const float OVERTEMP_TRIP_C    = 50.0f;  // Hard over-temperature safety cutoff (6 C above working, 5 C below 55 C max)
const float RESET_MAX_TEMP_C   = 47.0f;  // Must cool below this before fault reset allowed

// Sensor valid electrical window (10k NTC + 10k pull-up on 5.0V ADC)
// 5 C -> ~3.45 V, 90 C -> ~0.55 V. Outside [0.55, 4.10] V = open/short/out-of-range
const float PROBE_V_MIN        = 0.55f;
const float PROBE_V_MAX        = 4.10f;
const float PROBE_MIN_VALID_C  = 5.0f;
const float PROBE_MAX_VALID_C  = 85.0f;

// Watchdogs
const unsigned long POWERUP_GRACE_MS      = 400UL;   // Sensor power-up settle grace
const unsigned long DETACHED_WINDOW_MS    = 28000UL; // Max heater-ON time without +0.30 C rise
const float         DETACHED_MIN_RISE_C   = 0.30f;
const unsigned long SWITCH_SETTLE_MS      = 7000UL;  // Wait after heater OFF for probe lag (5s)
const float         SWITCH_STUCK_RISE_C   = 0.70f;   // Rise while heater OFF -> switch failed closed

// Cooldown fan hysteresis in STATE_DONE (prevents chatter around threshold)
const float         FAN_COOL_ON_C         = 36.0f;
const float         FAN_COOL_OFF_C        = 33.0f;

// Timer EEPROM storage
const int           EEPROM_ADDR_MAGIC     = 0;
const int           EEPROM_ADDR_MINS      = 1;
const uint8_t       EEPROM_MAGIC_VAL      = 0xA5;
const uint16_t      DEFAULT_TIMER_MINS    = 60;      // 60 min default drying cycle

// Piecewise-linear NTC calibration table matching machine.json temp_probe.points
struct TempPoint {
  float temp_c;
  float volts;
};

const TempPoint TEMP_TABLE[] = {
  {  0.0f, 3.692f },
  { 10.0f, 3.162f },
  { 20.0f, 2.741f },
  { 25.0f, 2.500f },
  { 35.0f, 2.043f },
  { 44.0f, 1.682f },
  { 50.0f, 1.470f },
  { 55.0f, 1.309f },
  { 65.0f, 1.031f },
  { 80.0f, 0.730f }
};
const int TEMP_TABLE_LEN = sizeof(TEMP_TABLE) / sizeof(TEMP_TABLE[0]);

enum SystemState {
  STATE_DRYING = 0,
  STATE_DONE   = 1,
  STATE_FAULT  = 2
};

SystemState sys_state = STATE_DRYING;
bool heater_on = false;
bool fault_latched = false;
bool fan_cooldown_on = false;

unsigned long last_loop_ms = 0;
unsigned long remaining_ms = 0;
uint16_t timer_mins = DEFAULT_TIMER_MINS;

// Detached-probe watchdog state
unsigned long heater_on_accum_ms = 0;
float         heater_ref_temp_c  = 0.0f;
bool          heater_ref_valid   = false;

// Stuck-closed switch watchdog state
unsigned long heater_off_ms      = 0;
float         min_temp_while_off = 999.0f;

// Debounced button helper
struct Button {
  int pin;
  bool last_raw;
  bool stable;
  unsigned long last_change_ms;
};

Button btn_start  = { PIN_BTN_START,  HIGH, HIGH, 0 };
Button btn_reset  = { PIN_BTN_RESET,  HIGH, HIGH, 0 };
Button btn_t_up   = { PIN_BTN_T_UP,   HIGH, HIGH, 0 };
Button btn_t_down = { PIN_BTN_T_DOWN, HIGH, HIGH, 0 };

bool check_button_pressed(Button &b, unsigned long now) {
  bool raw = digitalRead(b.pin);
  if (raw != b.last_raw) {
    b.last_raw = raw;
    b.last_change_ms = now;
  }
  if ((now - b.last_change_ms) >= 50UL && raw != b.stable) {
    b.stable = raw;
    if (b.stable == LOW) {
      return true;
    }
  }
  return false;
}

float volts_to_temp_c(float v) {
  if (v >= TEMP_TABLE[0].volts) {
    // Extrapolate below 0 C
    float dv = TEMP_TABLE[1].volts - TEMP_TABLE[0].volts;
    float dt = TEMP_TABLE[1].temp_c - TEMP_TABLE[0].temp_c;
    return TEMP_TABLE[0].temp_c + (v - TEMP_TABLE[0].volts) * (dt / dv);
  }
  for (int i = 0; i < TEMP_TABLE_LEN - 1; ++i) {
    if (v <= TEMP_TABLE[i].volts && v >= TEMP_TABLE[i + 1].volts) {
      float frac = (v - TEMP_TABLE[i].volts) / (TEMP_TABLE[i + 1].volts - TEMP_TABLE[i].volts);
      return TEMP_TABLE[i].temp_c + frac * (TEMP_TABLE[i + 1].temp_c - TEMP_TABLE[i].temp_c);
    }
  }
  int last = TEMP_TABLE_LEN - 1;
  float dv = TEMP_TABLE[last].volts - TEMP_TABLE[last - 1].volts;
  float dt = TEMP_TABLE[last].temp_c - TEMP_TABLE[last - 1].temp_c;
  return TEMP_TABLE[last].temp_c + (v - TEMP_TABLE[last].volts) * (dt / dv);
}

void trip_fault() {
  heater_on = false;
  fault_latched = true;
  sys_state = STATE_FAULT;
  digitalWrite(PIN_HEATER, LOW);
  digitalWrite(PIN_CUTOFF, LOW);
  digitalWrite(PIN_FAN_PWM, HIGH); // Keep fan spinning to purge residual heat
  digitalWrite(PIN_LED_FAULT, HIGH);
}

void load_timer_eeprom() {
  if (EEPROM.read(EEPROM_ADDR_MAGIC) == EEPROM_MAGIC_VAL) {
    uint8_t m = EEPROM.read(EEPROM_ADDR_MINS);
    if (m >= 5 && m <= 180) {
      timer_mins = m;
    }
  } else {
    EEPROM.write(EEPROM_ADDR_MAGIC, EEPROM_MAGIC_VAL);
    EEPROM.write(EEPROM_ADDR_MINS, (uint8_t)timer_mins);
  }
  remaining_ms = (unsigned long)timer_mins * 60000UL;
}

void save_timer_eeprom() {
  EEPROM.update(EEPROM_ADDR_MAGIC, EEPROM_MAGIC_VAL);
  EEPROM.update(EEPROM_ADDR_MINS, (uint8_t)timer_mins);
}

void setup() {
  pinMode(PIN_HEATER, OUTPUT);
  pinMode(PIN_CUTOFF, OUTPUT);
  pinMode(PIN_FAN_PWM, OUTPUT);
  pinMode(PIN_LED_FAULT, OUTPUT);
  pinMode(PIN_BTN_START, INPUT_PULLUP);
  pinMode(PIN_BTN_RESET, INPUT_PULLUP);
  pinMode(PIN_BTN_T_UP, INPUT_PULLUP);
  pinMode(PIN_BTN_T_DOWN, INPUT_PULLUP);

  // Safe startup defaults before sensor check
  digitalWrite(PIN_HEATER, LOW);
  digitalWrite(PIN_CUTOFF, HIGH);
  digitalWrite(PIN_FAN_PWM, HIGH);
  digitalWrite(PIN_LED_FAULT, LOW);

  load_timer_eeprom();
  last_loop_ms = millis();
}

void loop() {
  unsigned long now = millis();
  unsigned long dt = now - last_loop_ms;
  if (dt < 50UL) {
    return;
  }
  last_loop_ms = now;

  // Read probe voltage first, every scan
  int adc_raw = analogRead(PIN_TEMP_PROBE);
  float v_probe = (adc_raw / 1023.0f) * 5.0f;
  bool v_in_range = (v_probe >= PROBE_V_MIN && v_probe <= PROBE_V_MAX);
  float temp_c = volts_to_temp_c(v_probe);
  bool temp_in_range = v_in_range && (temp_c >= PROBE_MIN_VALID_C && temp_c <= PROBE_MAX_VALID_C);

  // Power-up grace: keep heater OFF while ADC/sensor stabilizes
  if (now < POWERUP_GRACE_MS) {
    digitalWrite(PIN_HEATER, LOW);
    digitalWrite(PIN_CUTOFF, HIGH);
    digitalWrite(PIN_FAN_PWM, HIGH);
    return;
  }

  // Gate immediately on out-of-range reading (never act on bad value)
  if (!temp_in_range) {
    trip_fault();
    return;
  }

  // Hard over-temperature cutoff (well below 55.0 C ceiling)
  if (temp_c >= OVERTEMP_TRIP_C) {
    trip_fault();
    return;
  }

  // Handle operator buttons (debounced)
  if (check_button_pressed(btn_t_up, now)) {
    if (timer_mins <= 175) {
      timer_mins += 5;
      save_timer_eeprom();
      remaining_ms = (unsigned long)timer_mins * 60000UL;
    }
  }
  if (check_button_pressed(btn_t_down, now)) {
    if (timer_mins >= 10) {
      timer_mins -= 5;
      save_timer_eeprom();
      remaining_ms = (unsigned long)timer_mins * 60000UL;
    }
  }
  if (check_button_pressed(btn_reset, now)) {
    if (fault_latched && temp_in_range && temp_c < RESET_MAX_TEMP_C) {
      fault_latched = false;
      sys_state = STATE_DRYING;
      heater_on = false;
      heater_on_accum_ms = 0;
      heater_ref_valid = false;
      heater_off_ms = 0;
      min_temp_while_off = temp_c;
      digitalWrite(PIN_LED_FAULT, LOW);
      digitalWrite(PIN_CUTOFF, HIGH);
    }
  }
  if (check_button_pressed(btn_start, now) && !fault_latched) {
    if (sys_state == STATE_DONE) {
      remaining_ms = (unsigned long)timer_mins * 60000UL;
      sys_state = STATE_DRYING;
    } else if (sys_state == STATE_DRYING) {
      sys_state = STATE_DONE;
      heater_on = false;
    }
  }

  if (fault_latched) {
    trip_fault();
    return;
  }

  // Timer countdown while in DRYING state
  if (sys_state == STATE_DRYING) {
    if (remaining_ms > dt) {
      remaining_ms -= dt;
    } else {
      remaining_ms = 0;
      sys_state = STATE_DONE;
      heater_on = false;
    }
  }

  // Thermostat control with hysteresis
  bool prev_heater = heater_on;
  if (sys_state == STATE_DRYING) {
    if (!heater_on && temp_c < (WORKING_TEMP_C - HYST_LOW_C)) {
      heater_on = true;
    } else if (heater_on && temp_c >= (WORKING_TEMP_C + HYST_HIGH_C)) {
      heater_on = false;
    }
  } else {
    heater_on = false;
  }

  // Watchdog 1: Detached probe (heater ON continuously with no temperature rise)
  if (heater_on) {
    if (!prev_heater || !heater_ref_valid) {
      heater_ref_temp_c = temp_c;
      heater_ref_valid = true;
      heater_on_accum_ms = 0;
    } else {
      heater_on_accum_ms += dt;
      if (temp_c < heater_ref_temp_c) {
        // Track lag-induced dip downward without resetting window timer
        heater_ref_temp_c = temp_c;
      } else if (temp_c >= heater_ref_temp_c + DETACHED_MIN_RISE_C) {
        heater_ref_temp_c = temp_c;
        heater_on_accum_ms = 0;
      } else if (heater_on_accum_ms >= DETACHED_WINDOW_MS) {
        trip_fault();
        return;
      }
    }
    heater_off_ms = 0;
    min_temp_while_off = 999.0f;
  } else {
    // Watchdog 2: Heater switch failed closed (temperature rises while heater commanded OFF)
    heater_on_accum_ms = 0;
    heater_ref_valid = false;
    heater_off_ms += dt;
    if (heater_off_ms >= SWITCH_SETTLE_MS) {
      if (temp_c < min_temp_while_off) {
        min_temp_while_off = temp_c;
      } else if ((temp_c - min_temp_while_off) >= SWITCH_STUCK_RISE_C) {
        trip_fault();
        return;
      }
    } else {
      min_temp_while_off = temp_c;
    }
  }

  // Drive outputs: cutoff relay closes only during active DRYING (double isolation in DONE/FAULT)
  digitalWrite(PIN_CUTOFF, (sys_state == STATE_DRYING) ? HIGH : LOW);
  digitalWrite(PIN_HEATER, heater_on ? HIGH : LOW);

  // Fan runs continuously during drying, fault cooldown, or while chamber cools down (with hysteresis)
  if (temp_c >= FAN_COOL_ON_C) {
    fan_cooldown_on = true;
  } else if (temp_c < FAN_COOL_OFF_C) {
    fan_cooldown_on = false;
  }
  bool fan_on = (sys_state == STATE_DRYING) || fan_cooldown_on;
  digitalWrite(PIN_FAN_PWM, fan_on ? HIGH : LOW);
  digitalWrite(PIN_LED_FAULT, LOW);
}
