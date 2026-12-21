#include <Arduino.h>
#include <EEPROM.h>
#include <Wire.h>
#include <math.h>

// Pin definitions (Arduino Uno)
const uint8_t PIN_HEATER      = 3;
const uint8_t PIN_TEMP_PROBE  = A0;
const uint8_t PIN_FAN_PWM     = 5;
const uint8_t PIN_FAN_TACH    = 2;
const uint8_t PIN_SAFETY_OK   = 4;   // HIGH = thermal cutout / safety chain closed
const uint8_t PIN_BTN_START   = 6;   // INPUT_PULLUP, active LOW
const uint8_t PIN_BTN_RESET   = 7;   // INPUT_PULLUP, active LOW
const uint8_t PIN_BUZZER      = 8;
// I2C OLED display on A4 (SDA) / A5 (SCL), address 0x3C

// Process defaults & EEPROM layout (address 0x0000)
const uint16_t EEPROM_MAGIC = 0xB4C3;
struct Config {
  uint16_t magic;
  float setpoint_c;
  uint32_t hold_duration_ms;
  uint8_t crc;
};

const float DEFAULT_SETPOINT_C    = 65.0f;
const float BAND_TOLERANCE_C      = 1.0f;
const uint32_t DEFAULT_HOLD_MS    = 40UL * 60UL * 1000UL; // 40 minutes
const uint32_t POWERUP_GRACE_MS   = 1000UL;
const uint32_t PROBE_DEBOUNCE_MS  = 300UL;
const uint32_t SWITCH_DEBOUNCE_MS = 50UL;
const uint32_t CONTROL_PERIOD_MS  = 200UL;
const uint32_t SSR_WINDOW_MS      = 2000UL;
const uint32_t SSR_MIN_PULSE_MS   = 50UL;
const uint32_t DISPLAY_PERIOD_MS  = 500UL;

// Probe valid range (10k 1% pullup to 5V, 10k B=3950 NTC to GND)
const float V_MIN_VALID = 0.25f; // ~110 C (shorted probe = 0 V)
const float V_MAX_VALID = 4.50f; // ~-15 C (open probe = 5 V)
const float T_MIN_VALID = 0.0f;
const float T_MAX_VALID = 95.0f;

// Detached-probe / non-responding-heater watchdog
const uint32_t PROGRESS_WINDOW_MS = 22000UL;
const float PROGRESS_MIN_RISE_C   = 0.35f;

enum State {
  STATE_PREHEAT = 0,
  STATE_HOLD    = 1,
  STATE_DONE    = 2,
  STATE_PAUSED  = 3,
  STATE_FAULT   = 4
};

struct DebouncedInput {
  uint8_t pin;
  bool stable_state;
  bool last_raw;
  uint32_t changed_at_ms;
  bool fell;
};

static Config cfg;
static State state = STATE_PREHEAT;
static float integral_term = 0.0f;
static float prev_temp_c = 26.0f;
static float d_filtered = 0.0f;
static float duty = 0.0f;
static float last_temp_c = 26.0f;

static uint32_t hold_elapsed_ms = 0;
static uint32_t last_ctrl_ms = 0;
static uint32_t last_disp_ms = 0;
static uint32_t window_start_ms = 0;
static uint32_t window_on_ms = 0;
static uint32_t probe_bad_since_ms = 0;
static bool probe_bad_active = false;

static uint32_t progress_start_ms = 0;
static float progress_start_temp_c = 26.0f;
static bool progress_armed = false;

static DebouncedInput btn_start   = {PIN_BTN_START, true, true, 0, false};
static DebouncedInput btn_reset   = {PIN_BTN_RESET, true, true, 0, false};
static DebouncedInput safety_ok   = {PIN_SAFETY_OK, true, true, 0, false};

static volatile uint32_t tach_pulses = 0;
static uint32_t last_tach_ms = 0;
static uint16_t fan_rpm = 0;
static bool oled_present = false;
static uint32_t done_beep_start_ms = 0;
static bool done_beep_active = false;

void on_fan_tach() {
  tach_pulses++;
}

static uint8_t compute_crc(const Config& c) {
  const uint8_t* p = (const uint8_t*)&c;
  uint8_t x = 0x5A;
  for (size_t i = 0; i < sizeof(Config) - 1; ++i) x ^= p[i];
  return x;
}

static void load_config() {
  EEPROM.get(0, cfg);
  if (cfg.magic != EEPROM_MAGIC || cfg.crc != compute_crc(cfg) ||
      isnan(cfg.setpoint_c) || cfg.setpoint_c < 30.0f || cfg.setpoint_c > 80.0f ||
      cfg.hold_duration_ms < 60000UL || cfg.hold_duration_ms > 7200000UL) {
    cfg.magic = EEPROM_MAGIC;
    cfg.setpoint_c = DEFAULT_SETPOINT_C;
    cfg.hold_duration_ms = DEFAULT_HOLD_MS;
    cfg.crc = compute_crc(cfg);
    EEPROM.put(0, cfg);
  }
}

static void update_debounced(DebouncedInput& inp, uint32_t now_ms) {
  inp.fell = false;
  bool raw = (digitalRead(inp.pin) == HIGH);
  if (raw != inp.last_raw) {
    inp.last_raw = raw;
    inp.changed_at_ms = now_ms;
  } else if (raw != inp.stable_state && (now_ms - inp.changed_at_ms >= SWITCH_DEBOUNCE_MS)) {
    bool prev = inp.stable_state;
    inp.stable_state = raw;
    if (prev && !raw) inp.fell = true;
  }
}

static float read_probe_volts() {
  uint32_t sum = 0;
  for (int i = 0; i < 4; ++i) {
    sum += analogRead(PIN_TEMP_PROBE);
  }
  return (sum / 4.0f) * (5.0f / 1023.0f);
}

static float volts_to_temp_c(float v) {
  if (v <= 0.01f) return 200.0f;
  if (v >= 4.99f) return -50.0f;
  float r_ntc = 10000.0f * (v / (5.0f - v));
  float inv_t = (1.0f / 298.15f) + (1.0f / 3950.0f) * logf(r_ntc / 10000.0f);
  return (1.0f / inv_t) - 273.15f;
}

static void apply_heater_pwm(uint32_t now_ms) {
  if (state == STATE_FAULT || state == STATE_DONE || state == STATE_PAUSED) {
    digitalWrite(PIN_HEATER, LOW);
    window_on_ms = 0;
    return;
  }
  uint32_t elapsed = now_ms - window_start_ms;
  if (elapsed >= SSR_WINDOW_MS) {
    window_start_ms += SSR_WINDOW_MS * (elapsed / SSR_WINDOW_MS);
    elapsed = now_ms - window_start_ms;
    // Latch on-time once per window so mid-window duty changes never cause SSR chatter
    uint32_t on_ms = (uint32_t)(duty * (float)SSR_WINDOW_MS + 0.5f);
    if (on_ms < SSR_MIN_PULSE_MS) {
      on_ms = 0;
    } else if (on_ms > SSR_WINDOW_MS - SSR_MIN_PULSE_MS) {
      on_ms = SSR_WINDOW_MS;
    }
    window_on_ms = on_ms;
  }
  digitalWrite(PIN_HEATER, (elapsed < window_on_ms) ? HIGH : LOW);
}

// Compact 5x7 font subset for I2C OLED status (0-9, A-Z, space, ':', '.', '-', '/')
static void oled_cmd(uint8_t c) {
  Wire.beginTransmission(0x3C);
  Wire.write(0x00);
  Wire.write(c);
  Wire.endTransmission();
}

static void oled_init() {
  Wire.begin();
#ifdef WIRE_HAS_TIMEOUT
  Wire.setWireTimeout(3000, true);
#endif
  Wire.beginTransmission(0x3C);
  if (Wire.endTransmission() != 0) {
    oled_present = false;
    return;
  }
  oled_present = true;
  static const uint8_t init_seq[] = {
    0xAE, 0xD5, 0x80, 0xA8, 0x3F, 0xD3, 0x00, 0x40,
    0x8D, 0x14, 0x20, 0x02, 0xA1, 0xC8, 0xDA, 0x12,
    0x81, 0xCF, 0xD9, 0xF1, 0xDB, 0x40, 0xA4, 0xA6, 0xAF
  };
  for (uint8_t i = 0; i < sizeof(init_seq); ++i) oled_cmd(init_seq[i]);
  for (uint8_t p = 0; p < 8; ++p) {
    oled_cmd(0xB0 | p);
    oled_cmd(0x00);
    oled_cmd(0x10);
    for (uint8_t x = 0; x < 128; x += 16) {
      Wire.beginTransmission(0x3C);
      Wire.write(0x40);
      for (uint8_t k = 0; k < 16; ++k) Wire.write(0x00);
      Wire.endTransmission();
    }
  }
}

static void oled_set_page_col(uint8_t page, uint8_t col) {
  oled_cmd(0xB0 | (page & 0x07));
  oled_cmd(0x00 | (col & 0x0F));
  oled_cmd(0x10 | ((col >> 4) & 0x0F));
}

static void oled_glyph_5cols(char ch, uint8_t out[5]) {
  static const uint8_t digits[10][5] PROGMEM = {
    {0x3E,0x51,0x49,0x45,0x3E},{0x00,0x42,0x7F,0x40,0x00},{0x42,0x61,0x51,0x49,0x46},
    {0x21,0x41,0x45,0x4B,0x31},{0x18,0x14,0x12,0x7F,0x10},{0x27,0x45,0x45,0x45,0x39},
    {0x3C,0x4A,0x49,0x49,0x30},{0x01,0x71,0x09,0x05,0x03},{0x36,0x49,0x49,0x49,0x36},
    {0x06,0x49,0x49,0x29,0x1E}
  };
  memset(out, 0, 5);
  if (ch >= '0' && ch <= '9') {
    for (uint8_t i = 0; i < 5; ++i) out[i] = pgm_read_byte(&digits[ch - '0'][i]);
    return;
  }
  if (ch == ':') { out[2] = 0x36; return; }
  if (ch == '.') { out[2] = 0x60; return; }
  if (ch == '-') { out[1] = out[2] = out[3] = 0x08; return; }
  if (ch == 'C') { uint8_t g[5]={0x3E,0x41,0x41,0x41,0x22}; memcpy(out,g,5); return; }
  if (ch == 'T') { uint8_t g[5]={0x01,0x01,0x7F,0x01,0x01}; memcpy(out,g,5); return; }
  if (ch == 'H') { uint8_t g[5]={0x7F,0x08,0x08,0x08,0x7F}; memcpy(out,g,5); return; }
  if (ch == 'O') { uint8_t g[5]={0x3E,0x41,0x41,0x41,0x3E}; memcpy(out,g,5); return; }
  if (ch == 'L') { uint8_t g[5]={0x7F,0x40,0x40,0x40,0x40}; memcpy(out,g,5); return; }
  if (ch == 'D') { uint8_t g[5]={0x7F,0x41,0x41,0x22,0x1C}; memcpy(out,g,5); return; }
  if (ch == 'P') { uint8_t g[5]={0x7F,0x09,0x09,0x09,0x06}; memcpy(out,g,5); return; }
  if (ch == 'R') { uint8_t g[5]={0x7F,0x09,0x19,0x29,0x46}; memcpy(out,g,5); return; }
  if (ch == 'E') { uint8_t g[5]={0x7F,0x49,0x49,0x49,0x41}; memcpy(out,g,5); return; }
  if (ch == 'A') { uint8_t g[5]={0x7E,0x11,0x11,0x11,0x7E}; memcpy(out,g,5); return; }
  if (ch == 'F') { uint8_t g[5]={0x7F,0x09,0x09,0x09,0x01}; memcpy(out,g,5); return; }
  if (ch == 'U') { uint8_t g[5]={0x3F,0x40,0x40,0x40,0x3F}; memcpy(out,g,5); return; }
  if (ch == 'N') { uint8_t g[5]={0x7F,0x04,0x08,0x10,0x7F}; memcpy(out,g,5); return; }
  if (ch == 'S') { uint8_t g[5]={0x46,0x49,0x49,0x49,0x31}; memcpy(out,g,5); return; }
  if (ch == 'I') { uint8_t g[5]={0x00,0x41,0x7F,0x41,0x00}; memcpy(out,g,5); return; }
  if (ch == 'M') { uint8_t g[5]={0x7F,0x02,0x0C,0x02,0x7F}; memcpy(out,g,5); return; }
}

static void oled_print_line(uint8_t page, const char* s) {
  if (!oled_present) return;
  oled_set_page_col(page, 0);
  uint8_t col = 0;
  while (*s && col + 6 <= 128) {
    uint8_t g[5];
    oled_glyph_5cols(*s++, g);
    Wire.beginTransmission(0x3C);
    Wire.write(0x40);
    for (uint8_t i = 0; i < 5; ++i) Wire.write(g[i]);
    Wire.write(0x00);
    Wire.endTransmission();
    col += 6;
  }
}

static void update_display(uint32_t now_ms) {
  if (!oled_present || now_ms - last_disp_ms < DISPLAY_PERIOD_MS) return;
  last_disp_ms = now_ms;

  char line[22];
  const char* st_str = "PREHEAT";
  if (state == STATE_HOLD) st_str = "HOLD   ";
  else if (state == STATE_DONE) st_str = "DONE   ";
  else if (state == STATE_PAUSED) st_str = "PAUSED ";
  else if (state == STATE_FAULT) st_str = "FAULT  ";

  oled_print_line(0, st_str);

  int t10 = (int)(last_temp_c * 10.0f + 0.5f);
  snprintf(line, sizeof(line), "T:%2d.%1dC SP:%2dC", t10 / 10, abs(t10 % 10), (int)cfg.setpoint_c);
  oled_print_line(2, line);

  uint32_t rem_s = (cfg.hold_duration_ms > hold_elapsed_ms)
                     ? (cfg.hold_duration_ms - hold_elapsed_ms) / 1000UL : 0UL;
  snprintf(line, sizeof(line), "TIME %02lu:%02lu", rem_s / 60UL, rem_s % 60UL);
  oled_print_line(4, line);

  snprintf(line, sizeof(line), "FAN %4u", fan_rpm);
  oled_print_line(6, line);
}

void setup() {
  pinMode(PIN_HEATER, OUTPUT);
  digitalWrite(PIN_HEATER, LOW);
  pinMode(PIN_FAN_PWM, OUTPUT);
  analogWrite(PIN_FAN_PWM, 110); // ~43% PWM continuous air circulation
  pinMode(PIN_FAN_TACH, INPUT_PULLUP);
  attachInterrupt(digitalPinToInterrupt(PIN_FAN_TACH), on_fan_tach, FALLING);
  pinMode(PIN_SAFETY_OK, INPUT_PULLUP);
  pinMode(PIN_BTN_START, INPUT_PULLUP);
  pinMode(PIN_BTN_RESET, INPUT_PULLUP);
  pinMode(PIN_BUZZER, OUTPUT);
  digitalWrite(PIN_BUZZER, LOW);

  load_config();
  oled_init();

  float v0 = read_probe_volts();
  prev_temp_c = volts_to_temp_c(v0);
  last_temp_c = prev_temp_c;
  progress_start_temp_c = prev_temp_c;
  if (prev_temp_c > 45.0f && prev_temp_c < T_MAX_VALID) {
    // Warm-start feedforward prevents initial sag when starting near setpoint
    integral_term = 1.2f * (prev_temp_c - 26.0f) / 200.0f;
    if (integral_term > 0.45f) integral_term = 0.45f;
  }

  uint32_t now0 = millis();
  last_ctrl_ms = now0 - CONTROL_PERIOD_MS;
  last_disp_ms = now0;
  last_tach_ms = now0;
  window_start_ms = now0 - SSR_WINDOW_MS;
}

void loop() {
  uint32_t now_ms = millis();

  // Sample fan RPM once per second (telemetry only)
  if (now_ms - last_tach_ms >= 1000UL) {
    noInterrupts();
    uint32_t p = tach_pulses;
    tach_pulses = 0;
    interrupts();
    fan_rpm = (uint16_t)(p * 30UL); // 2 pulses/rev -> p*60/2
    last_tach_ms = now_ms;
  }

  // Read and debounce switches & safety chain sense
  update_debounced(btn_start, now_ms);
  update_debounced(btn_reset, now_ms);
  update_debounced(safety_ok, now_ms);

  // Read probe immediately on every pass
  float v = read_probe_volts();
  float temp_c = volts_to_temp_c(v);
  last_temp_c = temp_c;
  bool reading_valid = (v >= V_MIN_VALID && v <= V_MAX_VALID &&
                        temp_c >= T_MIN_VALID && temp_c <= T_MAX_VALID);

  // Immediate safety gate on out-of-range reading (never act on bad reading)
  if (!reading_valid) {
    digitalWrite(PIN_HEATER, LOW);
    duty = 0.0f;
    if (now_ms >= POWERUP_GRACE_MS) {
      if (!probe_bad_active) {
        probe_bad_active = true;
        probe_bad_since_ms = now_ms;
      } else if (now_ms - probe_bad_since_ms >= PROBE_DEBOUNCE_MS) {
        state = STATE_FAULT;
      }
    }
  } else {
    probe_bad_active = false;
  }

  // Hardwired safety chain check: immediately gate heater if LOW, latch fault once debounced
  if (now_ms >= POWERUP_GRACE_MS) {
    if (digitalRead(PIN_SAFETY_OK) == LOW) {
      digitalWrite(PIN_HEATER, LOW);
      duty = 0.0f;
    }
    if (!safety_ok.stable_state) {
      state = STATE_FAULT;
    }
  }

  // Handle Reset button (debounced falling edge) to clear fault once cause has cleared
  if (state == STATE_FAULT && btn_reset.fell && reading_valid && safety_ok.stable_state) {
    state = STATE_PREHEAT;
    integral_term = (temp_c > 45.0f) ? (1.2f * (temp_c - 26.0f) / 200.0f) : 0.0f;
    progress_armed = false;
    digitalWrite(PIN_BUZZER, LOW);
  }

  // Handle Start/Pause button (debounced falling edge)
  if (btn_start.fell) {
    if (state == STATE_PREHEAT || state == STATE_HOLD) {
      state = STATE_PAUSED;
      duty = 0.0f;
      digitalWrite(PIN_HEATER, LOW);
      progress_armed = false;
    } else if (state == STATE_PAUSED) {
      state = STATE_PREHEAT;
      progress_armed = false;
    } else if (state == STATE_DONE) {
      hold_elapsed_ms = 0;
      state = STATE_PREHEAT;
      progress_armed = false;
      analogWrite(PIN_FAN_PWM, 110);
    }
  }

  if (now_ms - last_ctrl_ms >= CONTROL_PERIOD_MS) {
    uint32_t dt_ms = now_ms - last_ctrl_ms;
    float dt = dt_ms / 1000.0f;
    last_ctrl_ms = now_ms;

    if (state == STATE_FAULT) {
      duty = 0.0f;
      digitalWrite(PIN_HEATER, LOW);
      analogWrite(PIN_FAN_PWM, 200); // cool chamber
      digitalWrite(PIN_BUZZER, HIGH);
      update_display(now_ms);
      return;
    }

    if (state == STATE_DONE) {
      duty = 0.0f;
      digitalWrite(PIN_HEATER, LOW);
      analogWrite(PIN_FAN_PWM, (temp_c > 40.0f) ? 180 : 0);
      if (done_beep_active && (now_ms - done_beep_start_ms >= 1500UL)) {
        done_beep_active = false;
      }
      digitalWrite(PIN_BUZZER, done_beep_active ? HIGH : LOW);
      update_display(now_ms);
      return;
    }

    if (state == STATE_PAUSED) {
      duty = 0.0f;
      digitalWrite(PIN_HEATER, LOW);
      analogWrite(PIN_FAN_PWM, (temp_c > 40.0f) ? 110 : 0);
      update_display(now_ms);
      return;
    }

    if (reading_valid && (state == STATE_PREHEAT || state == STATE_HOLD)) {
      float err = cfg.setpoint_c - temp_c;

      // Derivative on measurement, low-pass filtered (tau = 1.5 s)
      float deriv = (temp_c - prev_temp_c) / dt;
      float alpha = dt / (1.5f + dt);
      d_filtered = d_filtered + alpha * (deriv - d_filtered);
      prev_temp_c = temp_c;

      // PID control tuned across C=1110..2960 J/K, G=0.72..1.92 W/K, P=200W, lag=3s
      const float Kp = 0.65f;
      const float Ki = 0.012f;
      const float Kd = 1.80f;

      // Only integrate inside tight approach band to prevent preheat windup on high mass
      if (fabsf(err) < 1.6f) {
        float ki_eff = (err < -0.5f) ? (2.0f * Ki) : Ki;
        integral_term += ki_eff * err * dt;
        if (integral_term > 0.55f) integral_term = 0.55f;
        if (integral_term < 0.0f) integral_term = 0.0f;
      } else if (err < -1.6f) {
        integral_term = 0.0f;
      }

      float raw_duty = Kp * err + integral_term - Kd * d_filtered;
      if (raw_duty > 1.0f) raw_duty = 1.0f;
      if (raw_duty < 0.0f) raw_duty = 0.0f;
      duty = raw_duty;

      // State transitions & 40-minute hold timer
      if (state == STATE_PREHEAT && temp_c >= (cfg.setpoint_c - BAND_TOLERANCE_C)) {
        state = STATE_HOLD;
      }
      if (state == STATE_HOLD) {
        if (fabsf(temp_c - cfg.setpoint_c) <= BAND_TOLERANCE_C) {
          hold_elapsed_ms += dt_ms;
        }
        if (hold_elapsed_ms >= cfg.hold_duration_ms) {
          state = STATE_DONE;
          duty = 0.0f;
          done_beep_start_ms = now_ms;
          done_beep_active = true;
        }
      }

      // Detached-probe / non-responding-heater watchdog
      if (duty >= 0.75f && temp_c < (cfg.setpoint_c - 2.5f)) {
        if (!progress_armed) {
          progress_armed = true;
          progress_start_ms = now_ms;
          progress_start_temp_c = temp_c;
        } else {
          if (temp_c - progress_start_temp_c >= PROGRESS_MIN_RISE_C) {
            progress_start_ms = now_ms;
            progress_start_temp_c = temp_c;
          } else if (now_ms - progress_start_ms >= PROGRESS_WINDOW_MS) {
            state = STATE_FAULT;
            duty = 0.0f;
            digitalWrite(PIN_HEATER, LOW);
          }
        }
      } else {
        progress_armed = false;
      }
    } else {
      duty = 0.0f;
    }
  }

  apply_heater_pwm(now_ms);
  update_display(now_ms);
}
