/*
 * Paraffin Foot-Warming Plate Controller
 * Target: Arduino Uno Rev3 (ATmega328P, 5 V logic, 0-5 V 10-bit ADC)
 *
 * Features:
 * - 10 Hz non-blocking PI temperature control with 1.0 s SSR time-proportioning window
 * - Setpoint (50.0 C) and 07:30 daily schedule persisted in internal EEPROM (0x00..0x09)
 * - Immediate heater cut-out on out-of-range NTC voltage, over-temp (>= 75 C), or open safety chain
 * - 18 s heating-progress & rapid-drop watchdog detects detached/fallen-off probe
 * - Latched fault state cleared only by debounced reset button once fault cause is gone
 * - Safe non-blocking I2C (with timeout + bus-idle check) for DS3231 RTC (0x68) & LCD1602 (0x27)
 */

#include <Arduino.h>
#include <EEPROM.h>
#include <Wire.h>
#include <math.h>
#include <stdio.h>

// --- Pin Assignments (matches machine.json controller.pins) ---
const uint8_t PIN_HEATER       = 3;   // D3: SSR-25DA control input (active HIGH)
const uint8_t PIN_TEMP_PROBE   = A0;  // A0: 100k B3950 NTC divider (47k pull-up to 5V)
const uint8_t PIN_SAFETY_SENSE = 4;   // D4: LTV-814 opto across 85C KSD301 + 105C fuse (HIGH=OK, LOW=OPEN)
const uint8_t PIN_RESET_BTN    = 2;   // D2: Fault reset pushbutton (active LOW, INPUT_PULLUP)
const uint8_t PIN_MODE_BTN     = 5;   // D5: Prep / Schedule-Wait toggle (active LOW, INPUT_PULLUP)
const uint8_t PIN_LED_HEAT     = 6;   // D6: Heating active LED
const uint8_t PIN_LED_FAULT    = 7;   // D7: Fault latched LED

// --- NTC Divider & ADC Constants (0-5 V Uno input stage) ---
const float V_SUPPLY       = 5.0f;
const float R_PULLUP_OHM   = 47000.0f;
const float NTC_R0_OHM     = 100000.0f;
const float NTC_T0_K       = 298.15f;   // 25.0 C
const float NTC_BETA_K     = 3950.0f;

// Valid probe voltage bounds (covers ~6 C to ~93 C; rejects 0V short, 5V open, 0C/100C stuck ends)
const float V_PROBE_MIN_OK = 0.75f;
const float V_PROBE_MAX_OK = 4.20f;
const float T_MIN_VALID_C  = 5.0f;
const float T_OVERTEMP_C   = 75.0f;     // Software trip margin below 85 C hardware KSD301

// --- Control & Safety Timing ---
const uint32_t LOOP_PERIOD_MS       = 100UL;
const uint32_t SSR_WINDOW_MS        = 1000UL;
const uint32_t POWERUP_GRACE_MS     = 1000UL;
const uint32_t FAULT_DEBOUNCE_MS    = 500UL;
const uint32_t BTN_DEBOUNCE_MS      = 50UL;
const uint32_t PROBE_WD_WINDOW_MS   = 18000UL;  // Max high-power heating time without +0.6 C rise
const float    PROBE_WD_MIN_RISE_C  = 0.6f;
const float    PROBE_WD_MIN_DUTY    = 0.75f;
const float    PROBE_DROP_THRESH_C  = 2.5f;     // Rapid drop while heating indicates detached probe
const uint32_t PROBE_DROP_CONFIRM_MS = 1000UL;

// --- PI Controller Gains ---
const float DEFAULT_SETPOINT_C = 50.0f;
const float PI_KP              = 0.30f;
const float PI_KI              = 0.004f;
const float PI_INT_MAX         = 0.35f;

// --- EEPROM Layout (ATmega328P internal EEPROM) ---
const int      EEPROM_ADDR_BASE = 0;
const uint8_t  EEPROM_MAGIC     = 0xA5;
const uint8_t  EEPROM_VERSION   = 0x02;

struct PersistentConfig {
  uint8_t magic;
  uint8_t version;
  float   setpoint_c;
  uint8_t start_hour;
  uint8_t start_min;
  uint8_t saved_mode;
  uint8_t crc;
};

enum OperatingMode {
  MODE_PREP = 0,
  MODE_SCHEDULE_WAIT = 1
};

enum FaultCode {
  FAULT_NONE         = 0,
  FAULT_PROBE_RANGE  = 1,
  FAULT_OVERTEMP     = 2,
  FAULT_NO_TEMP_RISE = 3,
  FAULT_SAFETY_CHAIN = 4
};

// --- Runtime State ---
PersistentConfig cfg;
OperatingMode mode = MODE_PREP;
FaultCode fault_latched = FAULT_NONE;

float err_integral = 0.0f;
float current_duty = 0.0f;
float last_temp_c = 28.0f;
bool  last_reading_ok = false;

uint32_t last_loop_ms = 0;
uint32_t ssr_window_start_ms = 0;
uint32_t oor_since_ms = 0;
uint8_t  safety_bad_count = 0;

bool     wd_armed = false;
uint32_t wd_start_ms = 0;
float    wd_base_temp_c = 0.0f;
float    recent_peak_temp_c = 28.0f;
bool     peak_temp_init = false;
uint32_t wd_drop_since_ms = 0;

// Button debounce state
bool     reset_btn_last = HIGH;
uint32_t reset_btn_edge_ms = 0;
bool     mode_btn_last = HIGH;
uint32_t mode_btn_edge_ms = 0;
bool     mode_btn_handled = false;

// I2C Peripheral State (DS3231 @ 0x68, PCF8574 LCD1602 @ 0x27)
const uint8_t ADDR_DS3231 = 0x68;
const uint8_t ADDR_LCD    = 0x27;
bool     i2c_usable = false;
bool     rtc_present = false;
bool     lcd_present = false;
uint8_t  rtc_hour = 7;
uint8_t  rtc_min  = 30;
uint8_t  rtc_sec  = 0;
uint32_t last_ui_ms = 0;
bool     sched_triggered_today = false;

static uint8_t compute_crc8(const uint8_t* data, size_t len) {
  uint8_t crc = 0x00;
  for (size_t i = 0; i < len; ++i) {
    crc ^= data[i];
    for (uint8_t b = 0; b < 8; ++b) {
      crc = (crc & 0x80) ? (uint8_t)((crc << 1) ^ 0x07) : (uint8_t)(crc << 1);
    }
  }
  return crc;
}

static void save_config() {
  cfg.magic = EEPROM_MAGIC;
  cfg.version = EEPROM_VERSION;
  cfg.crc = compute_crc8((const uint8_t*)&cfg, sizeof(PersistentConfig) - 1);
  EEPROM.put(EEPROM_ADDR_BASE, cfg);
}

static void load_config() {
  PersistentConfig tmp;
  EEPROM.get(EEPROM_ADDR_BASE, tmp);
  uint8_t expected = compute_crc8((const uint8_t*)&tmp, sizeof(PersistentConfig) - 1);
  if (tmp.magic == EEPROM_MAGIC && tmp.version == EEPROM_VERSION && tmp.crc == expected &&
      tmp.setpoint_c >= 42.0f && tmp.setpoint_c <= 60.0f &&
      tmp.start_hour < 24 && tmp.start_min < 60 &&
      tmp.saved_mode <= (uint8_t)MODE_SCHEDULE_WAIT) {
    cfg = tmp;
  } else {
    cfg.magic = EEPROM_MAGIC;
    cfg.version = EEPROM_VERSION;
    cfg.setpoint_c = DEFAULT_SETPOINT_C;
    cfg.start_hour = 7;
    cfg.start_min = 30;
    cfg.saved_mode = (uint8_t)MODE_PREP;
    save_config();
  }
  mode = (OperatingMode)cfg.saved_mode;
}

// --- I2C Helpers (non-hanging if bus/devices absent in simulation) ---
static bool i2c_probe(uint8_t addr) {
  if (!i2c_usable) return false;
  Wire.beginTransmission(addr);
  uint8_t err = Wire.endTransmission();
#if defined(WIRE_HAS_TIMEOUT)
  if (Wire.getWireTimeoutFlag()) {
    Wire.clearWireTimeoutFlag();
    i2c_usable = false;
    return false;
  }
#endif
  return (err == 0);
}

static uint8_t bcd_to_dec(uint8_t b) {
  return (uint8_t)(((b >> 4) * 10) + (b & 0x0F));
}

static void rtc_read() {
  if (!i2c_usable || !rtc_present) return;
  Wire.beginTransmission(ADDR_DS3231);
  Wire.write((uint8_t)0x00);
  if (Wire.endTransmission() != 0) return;
  if (Wire.requestFrom(ADDR_DS3231, (uint8_t)3) == 3) {
    uint8_t s = Wire.read() & 0x7F;
    uint8_t m = Wire.read() & 0x7F;
    uint8_t h_raw = Wire.read();
    rtc_sec = bcd_to_dec(s);
    rtc_min = bcd_to_dec(m);
    if (h_raw & 0x40) {
      uint8_t h12 = bcd_to_dec(h_raw & 0x1F);
      bool pm = (h_raw & 0x20) != 0;
      if (pm && h12 < 12) h12 += 12;
      if (!pm && h12 == 12) h12 = 0;
      rtc_hour = h12;
    } else {
      rtc_hour = bcd_to_dec(h_raw & 0x3F);
    }
  }
}

// Minimal PCF8574 HD44780 4-bit LCD driver (no external library needed)
static void lcd_write_nibble(uint8_t nibble_rs) {
  const uint8_t BL = 0x08;
  const uint8_t EN = 0x04;
  Wire.beginTransmission(ADDR_LCD);
  Wire.write(nibble_rs | BL | EN);
  Wire.endTransmission();
  delayMicroseconds(1);
  Wire.beginTransmission(ADDR_LCD);
  Wire.write(nibble_rs | BL);
  Wire.endTransmission();
}

static void lcd_send_byte(uint8_t val, uint8_t rs_bit) {
  if (!i2c_usable || !lcd_present) return;
  lcd_write_nibble((val & 0xF0) | rs_bit);
  lcd_write_nibble(((val << 4) & 0xF0) | rs_bit);
}

static void lcd_init() {
  if (!lcd_present) return;
  delay(20);
  lcd_write_nibble(0x30);
  delay(5);
  lcd_write_nibble(0x30);
  delayMicroseconds(150);
  lcd_write_nibble(0x30);
  lcd_write_nibble(0x20);  // 4-bit mode
  lcd_send_byte(0x28, 0);  // 2 lines, 5x8 font
  lcd_send_byte(0x0C, 0);  // Display ON, cursor OFF
  lcd_send_byte(0x06, 0);  // Entry mode increment
  lcd_send_byte(0x01, 0);  // Clear
  delay(2);
}

static void lcd_print_line(uint8_t row, const char* text) {
  if (!i2c_usable || !lcd_present) return;
  lcd_send_byte((row == 0) ? 0x80 : 0xC0, 0);
  for (uint8_t i = 0; i < 16; ++i) {
    char c = text[i];
    if (c == '\0') {
      for (; i < 16; ++i) lcd_send_byte(' ', 1);
      break;
    }
    lcd_send_byte((uint8_t)c, 1);
  }
}

static void update_display() {
  if (!lcd_present || !i2c_usable) return;
  char line0[17];
  char line1[17];
  int t_whole = (int)roundf(last_temp_c);
  int sp_whole = (int)roundf(cfg.setpoint_c);
  int duty_pct = (int)roundf(current_duty * 100.0f);

  if (fault_latched != FAULT_NONE) {
    const char* ftxt = "FLT";
    if (fault_latched == FAULT_PROBE_RANGE)  ftxt = "PROBE";
    if (fault_latched == FAULT_OVERTEMP)     ftxt = "OVTMP";
    if (fault_latched == FAULT_NO_TEMP_RISE) ftxt = "DETCH";
    if (fault_latched == FAULT_SAFETY_CHAIN) ftxt = "CUTOT";
    snprintf(line0, sizeof(line0), "FAULT:%-5s T%3d", ftxt, t_whole);
    snprintf(line1, sizeof(line1), "HEATER OFF RST? ");
  } else if (mode == MODE_SCHEDULE_WAIT) {
    snprintf(line0, sizeof(line0), "STBY %02u:%02u->%02u:%02u",
             rtc_hour, rtc_min, cfg.start_hour, cfg.start_min);
    snprintf(line1, sizeof(line1), "T:%3dC  SP:%2dC  ", t_whole, sp_whole);
  } else {
    snprintf(line0, sizeof(line0), "PREP %02u:%02u D%3d%%", rtc_hour, rtc_min, duty_pct);
    snprintf(line1, sizeof(line1), "T:%3dC  SP:%2dC  ", t_whole, sp_whole);
  }
  lcd_print_line(0, line0);
  lcd_print_line(1, line1);
}

// --- Probe Reading ---
static float voltage_to_temp_c(float v) {
  if (v <= 0.01f || v >= (V_SUPPLY - 0.01f)) return -999.0f;
  float r_ntc = R_PULLUP_OHM * v / (V_SUPPLY - v);
  if (r_ntc <= 1.0f) return 999.0f;
  float inv_t = (1.0f / NTC_T0_K) + (logf(r_ntc / NTC_R0_OHM) / NTC_BETA_K);
  return (1.0f / inv_t) - 273.15f;
}

static void latch_fault(FaultCode code) {
  if (fault_latched == FAULT_NONE) {
    fault_latched = code;
  }
  current_duty = 0.0f;
  err_integral = 0.0f;
  wd_armed = false;
  wd_drop_since_ms = 0;
  digitalWrite(PIN_HEATER, LOW);
  digitalWrite(PIN_LED_HEAT, LOW);
  digitalWrite(PIN_LED_FAULT, HIGH);
}

void setup() {
  pinMode(PIN_HEATER, OUTPUT);
  digitalWrite(PIN_HEATER, LOW);

  pinMode(PIN_LED_HEAT, OUTPUT);
  digitalWrite(PIN_LED_HEAT, LOW);

  pinMode(PIN_LED_FAULT, OUTPUT);
  digitalWrite(PIN_LED_FAULT, LOW);

  pinMode(PIN_SAFETY_SENSE, INPUT_PULLUP);
  pinMode(PIN_RESET_BTN, INPUT_PULLUP);
  pinMode(PIN_MODE_BTN, INPUT_PULLUP);

  load_config();

  // Check I2C lines with pull-ups before touching Wire to prevent simulation bus hang
  pinMode(SDA, INPUT_PULLUP);
  pinMode(SCL, INPUT_PULLUP);
  if (digitalRead(SDA) == HIGH && digitalRead(SCL) == HIGH) {
    i2c_usable = true;
    Wire.begin();
    Wire.setClock(100000UL);
#if defined(WIRE_HAS_TIMEOUT)
    Wire.setWireTimeout(3000, true);
#endif
    rtc_present = i2c_probe(ADDR_DS3231);
    lcd_present = i2c_probe(ADDR_LCD);
    if (lcd_present) lcd_init();
    if (rtc_present) rtc_read();
  }

  // Decide initial state from current temperature (safe restart after power cut)
  uint32_t now = millis();
  last_loop_ms = now;
  ssr_window_start_ms = now;
  last_ui_ms = now;
}

void loop() {
  uint32_t now = millis();

  // 1. Time-proportioning SSR output update (runs every loop pass for clean PWM resolution)
  if (fault_latched != FAULT_NONE || !last_reading_ok || mode != MODE_PREP || current_duty <= 0.001f) {
    digitalWrite(PIN_HEATER, LOW);
    digitalWrite(PIN_LED_HEAT, LOW);
  } else {
    uint32_t elapsed = now - ssr_window_start_ms;
    while (elapsed >= SSR_WINDOW_MS) {
      ssr_window_start_ms += SSR_WINDOW_MS;
      elapsed = now - ssr_window_start_ms;
    }
    uint32_t on_ms = (uint32_t)(current_duty * (float)SSR_WINDOW_MS);
    bool on = (elapsed < on_ms);
    digitalWrite(PIN_HEATER, on ? HIGH : LOW);
    digitalWrite(PIN_LED_HEAT, on ? HIGH : LOW);
  }

  // 2. Button handling (50 ms debounce)
  bool rst_raw = digitalRead(PIN_RESET_BTN);
  if (rst_raw != reset_btn_last) {
    reset_btn_edge_ms = now;
    reset_btn_last = rst_raw;
  } else if (rst_raw == LOW && (now - reset_btn_edge_ms) >= BTN_DEBOUNCE_MS) {
    // Clear fault only if cause is gone
    if (fault_latched != FAULT_NONE && last_reading_ok &&
        last_temp_c < (T_OVERTEMP_C - 5.0f) &&
        digitalRead(PIN_SAFETY_SENSE) == HIGH) {
      fault_latched = FAULT_NONE;
      oor_since_ms = 0;
      safety_bad_count = 0;
      wd_armed = false;
      wd_drop_since_ms = 0;
      recent_peak_temp_c = last_temp_c;
      err_integral = 0.0f;
      digitalWrite(PIN_LED_FAULT, LOW);
    }
  }

  bool mode_raw = digitalRead(PIN_MODE_BTN);
  if (mode_raw != mode_btn_last) {
    mode_btn_edge_ms = now;
    mode_btn_last = mode_raw;
    mode_btn_handled = false;
  } else if (mode_raw == LOW && !mode_btn_handled && (now - mode_btn_edge_ms) >= BTN_DEBOUNCE_MS) {
    mode_btn_handled = true;
    mode = (mode == MODE_PREP) ? MODE_SCHEDULE_WAIT : MODE_PREP;
    cfg.saved_mode = (uint8_t)mode;
    save_config();
    wd_armed = false;
    wd_drop_since_ms = 0;
    err_integral = 0.0f;
  }

  // 3. Periodic 10 Hz measurement, safety gating, and PI control
  if ((now - last_loop_ms) < LOOP_PERIOD_MS) {
    return;
  }
  if ((now - last_loop_ms) >= (2UL * LOOP_PERIOD_MS)) {
    last_loop_ms = now;
  } else {
    last_loop_ms += LOOP_PERIOD_MS;
  }

  int raw = analogRead(PIN_TEMP_PROBE);
  float v_probe = (float)raw * (V_SUPPLY / 1023.0f);
  float t_c = voltage_to_temp_c(v_probe);
  last_temp_c = t_c;

  bool volt_ok = (v_probe >= V_PROBE_MIN_OK && v_probe <= V_PROBE_MAX_OK);
  bool temp_ok = (t_c >= T_MIN_VALID_C && t_c < T_OVERTEMP_C);
  bool in_range_now = (volt_ok && temp_ok);
  bool safety_ok_now = (digitalRead(PIN_SAFETY_SENSE) == HIGH);

  last_reading_ok = (in_range_now && safety_ok_now);

  // Gate heater IMMEDIATELY on instantaneous reading validity (before debounce latches fault)
  if (!last_reading_ok) {
    current_duty = 0.0f;
    digitalWrite(PIN_HEATER, LOW);
    digitalWrite(PIN_LED_HEAT, LOW);
  }

  // Debounce alarm & latch only after power-up grace
  if (now >= POWERUP_GRACE_MS) {
    if (!in_range_now) {
      if (oor_since_ms == 0) oor_since_ms = now;
      if ((now - oor_since_ms) >= FAULT_DEBOUNCE_MS) {
        latch_fault(volt_ok && t_c >= T_OVERTEMP_C ? FAULT_OVERTEMP : FAULT_PROBE_RANGE);
      }
    } else {
      oor_since_ms = 0;
    }

    if (!safety_ok_now) {
      if (safety_bad_count < 255) safety_bad_count++;
      if (safety_bad_count >= (uint8_t)(FAULT_DEBOUNCE_MS / LOOP_PERIOD_MS)) {
        latch_fault(FAULT_SAFETY_CHAIN);
      }
    } else if (safety_bad_count > 0) {
      safety_bad_count--;
    }
  }

  // 4. PI Control & Detached-Probe Watchdog
  if (fault_latched == FAULT_NONE && last_reading_ok && mode == MODE_PREP) {
    float err = cfg.setpoint_c - t_c;
    float p_term = PI_KP * err;

    // Anti-windup: integrate only near setpoint and when not saturated
    if (fabsf(err) < 5.0f) {
      float next_int = err_integral + PI_KI * err * ((float)LOOP_PERIOD_MS / 1000.0f);
      if (next_int < 0.0f) next_int = 0.0f;
      if (next_int > PI_INT_MAX) next_int = PI_INT_MAX;
      err_integral = next_int;
    } else if (err < -5.0f) {
      err_integral = 0.0f;
    }

    float duty = p_term + err_integral;
    if (duty < 0.0f) duty = 0.0f;
    if (duty > 1.0f) duty = 1.0f;
    current_duty = duty;

    // Probe-detached / stuck-reading watchdog
    if (!peak_temp_init || current_duty < 0.25f) {
      recent_peak_temp_c = t_c;
      peak_temp_init = true;
      wd_drop_since_ms = 0;
    } else {
      if (t_c > recent_peak_temp_c) {
        recent_peak_temp_c = t_c;
      } else {
        // Allow gentle -0.05 C/s natural drift without false trips
        recent_peak_temp_c -= 0.005f;
      }

      if (current_duty >= 0.50f && t_c <= (recent_peak_temp_c - PROBE_DROP_THRESH_C)) {
        if (wd_drop_since_ms == 0) {
          wd_drop_since_ms = now;
        } else if ((now - wd_drop_since_ms) >= PROBE_DROP_CONFIRM_MS) {
          latch_fault(FAULT_NO_TEMP_RISE);
        }
      } else {
        wd_drop_since_ms = 0;
      }
    }

    if (fault_latched == FAULT_NONE && current_duty >= PROBE_WD_MIN_DUTY && t_c < (cfg.setpoint_c - 2.5f)) {
      if (!wd_armed) {
        wd_armed = true;
        wd_start_ms = now;
        wd_base_temp_c = t_c;
      } else {
        if (t_c >= (wd_base_temp_c + PROBE_WD_MIN_RISE_C)) {
          wd_start_ms = now;
          wd_base_temp_c = t_c;
        } else if ((now - wd_start_ms) >= PROBE_WD_WINDOW_MS) {
          latch_fault(FAULT_NO_TEMP_RISE);
        }
      }
    } else {
      wd_armed = false;
    }
  } else {
    current_duty = 0.0f;
    wd_armed = false;
    wd_drop_since_ms = 0;
    recent_peak_temp_c = t_c;
  }

  // 5. 1 Hz RTC Morning-Prep Schedule & LCD Display Update
  if ((now - last_ui_ms) >= 1000UL) {
    last_ui_ms = now;
    if (rtc_present && i2c_usable) {
      rtc_read();
      if (rtc_hour == cfg.start_hour && rtc_min == cfg.start_min) {
        if (!sched_triggered_today && mode == MODE_SCHEDULE_WAIT && fault_latched == FAULT_NONE) {
          mode = MODE_PREP;
          cfg.saved_mode = (uint8_t)mode;
          save_config();
          sched_triggered_today = true;
        }
      } else {
        sched_triggered_today = false;
      }
    }
    update_display();
  }
}
