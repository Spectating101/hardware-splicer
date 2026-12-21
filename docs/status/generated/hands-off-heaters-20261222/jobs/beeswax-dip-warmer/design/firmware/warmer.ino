#include <Arduino.h>
#include <math.h>

// Pin definitions (Arduino Uno / ATmega328P)
const uint8_t PIN_PROBE        = A0; // 10k NTC (top to 5V) + 1.5k fixed pull-down to GND
const uint8_t PIN_SDA          = A4; // SSD1306 I2C SDA
const uint8_t PIN_SCL          = A5; // SSD1306 I2C SCL
const uint8_t PIN_RESET        = 4;  // Fault reset pushbutton (active LOW, internal pull-up)
const uint8_t PIN_HEATER       = 5;  // Zero-cross SSR control (active HIGH)
const uint8_t PIN_CUTOFF       = 6;  // Independent safety cutoff relay enable (active HIGH)
const uint8_t PIN_SAFETY_SENSE = 7;  // Hardwired KSD9700 thermal switch state (HIGH = closed, LOW = tripped/open)
const uint8_t PIN_STIRRER      = 9;  // Stirrer DC motor MOSFET PWM

// Thermal & electrical constants (MF52A103F3950: R25=10k, B=3950K, R_fixed=1.50k)
const float VCC_V             = 5.0f;
const float R_FIXED_OHM       = 1500.0f;
const float NTC_R0_OHM        = 10000.0f;
const float NTC_BETA_K        = 3950.0f;
const float T0_K              = 298.15f;

// Valid ADC voltage window: ~4 C (0.26 V) to ~135 C (4.30 V)
const float PROBE_V_MIN       = 0.26f;
const float PROBE_V_MAX       = 4.30f;

// Control & safety thresholds (brief: hold 78 C, never pass 92 C)
const float TARGET_TEMP_C     = 78.0f;
const float STIRRER_ON_C      = 63.0f;  // Beeswax melts ~62 C (hysteresis prevents chatter)
const float STIRRER_OFF_C     = 60.5f;
const uint8_t STIRRER_RUN_PWM = 255;    // Full 5 V (60 RPM rated torque) after 1 s soft-start
const float OVERHEAT_TRIP_C   = 88.5f;  // Latched cutoff trip with margin below 92 C
const float RESET_MAX_TEMP_C  = 82.0f;  // Must cool below 82 C before reset allowed

// Watchdog timings
const unsigned long LOOP_PERIOD_MS      = 200UL;
const unsigned long PWM_WINDOW_MS       = 2000UL;
const unsigned long STARTUP_GRACE_MS    = 1000UL;
const unsigned long NO_RISE_WINDOW_MS   = 35000UL;
const float         NO_RISE_MIN_DELTA_C = 0.30f;
const float         STUCK_SW_RISE_C     = 1.2f;

enum FaultCode : uint8_t {
  FAULT_NONE = 0,
  FAULT_PROBE_RANGE = 1,
  FAULT_OVERHEAT = 2,
  FAULT_SWITCH_STUCK = 3,
  FAULT_PROBE_DETACHED = 4,
  FAULT_SAFETY_CHAIN = 5
};

static bool fault_latched = false;
static FaultCode fault_code = FAULT_NONE;
static bool startup_settled = false;
static unsigned long boot_ms = 0;
static uint8_t good_boot_count = 0;
static uint8_t bad_probe_count = 0;
static uint8_t bad_safety_count = 0;

static float integral_term = 0.20f;
static float duty_cycle = 0.0f;
static bool heater_on = false;
static bool stirrer_running = false;
static uint8_t stirrer_pwm = 0;
static bool reset_was_high = false;

static bool off_track_active = false;
static float min_temp_while_off = 999.0f;

static bool heat_watch_active = false;
static unsigned long heat_watch_start_ms = 0;
static float heat_watch_start_temp = 0.0f;

static unsigned long pwm_window_start_ms = 0;
static unsigned long last_loop_ms = 0;
static unsigned long last_oled_ms = 0;
static unsigned long reset_press_ms = 0;

// Non-blocking bit-banged I2C SSD1306 driver (never stalls on missing bus pull-ups)
static const uint8_t OLED_ADDR = 0x3C;

static void i2c_sda(bool hi) {
  if (hi) { pinMode(PIN_SDA, INPUT_PULLUP); }
  else    { digitalWrite(PIN_SDA, LOW); pinMode(PIN_SDA, OUTPUT); }
}

static void i2c_scl(bool hi) {
  if (hi) { pinMode(PIN_SCL, INPUT_PULLUP); }
  else    { digitalWrite(PIN_SCL, LOW); pinMode(PIN_SCL, OUTPUT); }
}

static void i2c_start() {
  i2c_sda(true); i2c_scl(true);
  i2c_sda(false); i2c_scl(false);
}

static void i2c_stop() {
  i2c_sda(false); i2c_scl(true); i2c_sda(true);
}

static void i2c_write_byte(uint8_t b) {
  for (uint8_t i = 0; i < 8; i++) {
    i2c_sda((b & 0x80) != 0);
    i2c_scl(true);
    i2c_scl(false);
    b <<= 1;
  }
  i2c_sda(true);
  i2c_scl(true);
  i2c_scl(false);
}

static void oled_cmd(uint8_t c) {
  i2c_start();
  i2c_write_byte(OLED_ADDR << 1);
  i2c_write_byte(0x00);
  i2c_write_byte(c);
  i2c_stop();
}

static const uint8_t* glyph_5x7(char ch) {
  static const uint8_t g_space[5] = {0x00, 0x00, 0x00, 0x00, 0x00};
  static const uint8_t g_dot[5]   = {0x00, 0x60, 0x60, 0x00, 0x00};
  static const uint8_t g_dash[5]  = {0x08, 0x08, 0x08, 0x08, 0x08};
  static const uint8_t g_dig[10][5] = {
    {0x3E, 0x51, 0x49, 0x45, 0x3E}, // 0
    {0x00, 0x42, 0x7F, 0x40, 0x00}, // 1
    {0x42, 0x61, 0x51, 0x49, 0x46}, // 2
    {0x21, 0x41, 0x45, 0x4B, 0x31}, // 3
    {0x18, 0x14, 0x12, 0x7F, 0x10}, // 4
    {0x27, 0x45, 0x45, 0x45, 0x39}, // 5
    {0x3C, 0x4A, 0x49, 0x49, 0x30}, // 6
    {0x01, 0x71, 0x09, 0x05, 0x03}, // 7
    {0x36, 0x49, 0x49, 0x49, 0x36}, // 8
    {0x06, 0x49, 0x49, 0x29, 0x1E}  // 9
  };
  static const uint8_t g_C[5] = {0x3E, 0x41, 0x41, 0x41, 0x22};
  static const uint8_t g_D[5] = {0x7F, 0x41, 0x41, 0x22, 0x1C};
  static const uint8_t g_E[5] = {0x7F, 0x49, 0x49, 0x49, 0x41};
  static const uint8_t g_F[5] = {0x7F, 0x09, 0x09, 0x09, 0x01};
  static const uint8_t g_H[5] = {0x7F, 0x08, 0x08, 0x08, 0x7F};
  static const uint8_t g_L[5] = {0x7F, 0x40, 0x40, 0x40, 0x40};
  static const uint8_t g_O[5] = {0x3E, 0x41, 0x41, 0x41, 0x3E};
  static const uint8_t g_T[5] = {0x01, 0x01, 0x7F, 0x01, 0x01};
  static const uint8_t g_A[5] = {0x7E, 0x11, 0x11, 0x11, 0x7E};

  if (ch >= '0' && ch <= '9') return g_dig[ch - '0'];
  switch (ch) {
    case '.': return g_dot;
    case '-': return g_dash;
    case 'C': return g_C;
    case 'D': return g_D;
    case 'E': return g_E;
    case 'F': return g_F;
    case 'H': return g_H;
    case 'L': return g_L;
    case 'O': return g_O;
    case 'T': return g_T;
    case 'A': return g_A;
    default:  return g_space;
  }
}

static void oled_init() {
  i2c_sda(true);
  i2c_scl(true);
  const uint8_t init_seq[] = {
    0xAE, 0xD5, 0x80, 0xA8, 0x3F, 0xD3, 0x00, 0x40,
    0x8D, 0x14, 0x20, 0x00, 0xA1, 0xC8, 0xDA, 0x12,
    0x81, 0x7F, 0xD9, 0xF1, 0xDB, 0x40, 0xA4, 0xA6, 0xAF
  };
  for (uint8_t i = 0; i < sizeof(init_seq); i++) {
    oled_cmd(init_seq[i]);
  }
  // Clear full 128x64 GDDRAM so no random pixels remain at power-up
  oled_cmd(0x21); oled_cmd(0); oled_cmd(127);
  oled_cmd(0x22); oled_cmd(0); oled_cmd(7);
  for (uint8_t p = 0; p < 8; p++) {
    i2c_start();
    i2c_write_byte(OLED_ADDR << 1);
    i2c_write_byte(0x40);
    for (uint8_t col = 0; col < 128; col++) {
      i2c_write_byte(0x00);
    }
    i2c_stop();
  }
}

static void oled_render_status(float temp_c, bool probe_ok, bool heating, FaultCode fc) {
  char line[13];
  for (uint8_t i = 0; i < 12; i++) line[i] = ' ';
  line[12] = '\0';

  if (!probe_ok) {
    line[0] = '-'; line[1] = '-'; line[2] = '.'; line[3] = '-'; line[4] = 'C';
  } else {
    int t10 = (int)(temp_c * 10.0f + 0.5f);
    if (t10 < 0) t10 = 0;
    if (t10 > 9999) t10 = 9999;
    int whole = t10 / 10;
    int frac = t10 % 10;
    line[0] = (whole >= 100) ? ('0' + (whole / 100) % 10) : ' ';
    line[1] = (whole >= 10)  ? ('0' + (whole / 10) % 10)  : ' ';
    line[2] = '0' + (whole % 10);
    line[3] = '.';
    line[4] = '0' + frac;
    line[5] = 'C';
  }

  if (fc != FAULT_NONE) {
    line[7] = 'F'; line[8] = 'L'; line[9] = 'T'; line[10] = '0' + (uint8_t)fc;
  } else if (heating) {
    line[7] = 'H'; line[8] = 'E'; line[9] = 'A'; line[10] = 'T';
  } else {
    line[7] = 'H'; line[8] = 'O'; line[9] = 'L'; line[10] = 'D';
  }

  oled_cmd(0x21); oled_cmd(0); oled_cmd(127);
  oled_cmd(0x22); oled_cmd(0); oled_cmd(0);
  i2c_start();
  i2c_write_byte(OLED_ADDR << 1);
  i2c_write_byte(0x40);
  for (uint8_t i = 0; i < 12; i++) {
    const uint8_t* g = glyph_5x7(line[i]);
    for (uint8_t c = 0; c < 5; c++) i2c_write_byte(g[c]);
    i2c_write_byte(0x00);
  }
  i2c_stop();
}

static bool read_probe(float &out_temp_c, float &out_v) {
  long sum = 0;
  for (uint8_t i = 0; i < 4; i++) {
    sum += analogRead(PIN_PROBE);
  }
  float adc = (float)sum / 4.0f;
  out_v = adc * (VCC_V / 1023.0f);
  if (out_v < PROBE_V_MIN || out_v > PROBE_V_MAX) {
    return false;
  }
  float r_ntc = R_FIXED_OHM * (VCC_V - out_v) / out_v;
  if (r_ntc <= 10.0f) {
    return false;
  }
  float inv_t = (1.0f / T0_K) + logf(r_ntc / NTC_R0_OHM) / NTC_BETA_K;
  out_temp_c = (1.0f / inv_t) - 273.15f;
  return isfinite(out_temp_c);
}

static void latch_fault(FaultCode code) {
  fault_latched = true;
  fault_code = code;
  heater_on = false;
  duty_cycle = 0.0f;
  stirrer_running = false;
  stirrer_pwm = 0;
  digitalWrite(PIN_HEATER, LOW);
  digitalWrite(PIN_CUTOFF, LOW);
  analogWrite(PIN_STIRRER, 0);
}

void setup() {
  pinMode(PIN_HEATER, OUTPUT);
  pinMode(PIN_CUTOFF, OUTPUT);
  pinMode(PIN_STIRRER, OUTPUT);
  pinMode(PIN_RESET, INPUT_PULLUP);
  pinMode(PIN_SAFETY_SENSE, INPUT_PULLUP); // External 1.0k pull-down at D7 to GND pulls <=0.24V (LOW) if KSD9700 opens or sense wire breaks

  digitalWrite(PIN_HEATER, LOW);
  digitalWrite(PIN_CUTOFF, LOW);
  analogWrite(PIN_STIRRER, 0);

  oled_init();

  unsigned long now = millis();
  boot_ms = now;
  pwm_window_start_ms = now;
  last_loop_ms = now;
  last_oled_ms = now;
  reset_was_high = (digitalRead(PIN_RESET) == HIGH);

  // Enable safety cutoff relay right away only if initial readings are already settled and safe;
  // otherwise keep PIN_CUTOFF LOW during startup grace to avoid false-latching on RC charge transients.
  float t0 = 0.0f, v0 = 0.0f;
  bool probe0 = read_probe(t0, v0);
  bool safety0 = (digitalRead(PIN_SAFETY_SENSE) == HIGH);
  if (probe0 && t0 >= OVERHEAT_TRIP_C) {
    latch_fault(FAULT_OVERHEAT);
    startup_settled = true;
  } else if (probe0 && safety0) {
    digitalWrite(PIN_CUTOFF, HIGH);
    startup_settled = true;
  }
}

void loop() {
  unsigned long now = millis();

  if (now - last_loop_ms >= LOOP_PERIOD_MS) {
    float dt_s = (float)(now - last_loop_ms) / 1000.0f;
    last_loop_ms = now;

    float temp_c = 0.0f, v_pin = 0.0f;
    bool probe_ok = read_probe(temp_c, v_pin);
    bool safety_chain_ok = (digitalRead(PIN_SAFETY_SENSE) == HIGH);
    bool in_grace = (!startup_settled && (now - boot_ms < STARTUP_GRACE_MS));

    if (!startup_settled) {
      if (probe_ok && safety_chain_ok && temp_c < OVERHEAT_TRIP_C) {
        if (++good_boot_count >= 2) {
          startup_settled = true;
          digitalWrite(PIN_CUTOFF, HIGH);
        }
      } else {
        good_boot_count = 0;
        if (!in_grace) {
          startup_settled = true;
          if (!safety_chain_ok) {
            latch_fault(FAULT_SAFETY_CHAIN);
          } else if (!probe_ok) {
            latch_fault(FAULT_PROBE_RANGE);
          } else {
            latch_fault(FAULT_OVERHEAT);
          }
        }
      }
    }

    if (startup_settled && !safety_chain_ok) {
      // Immediately inhibit heater/stirrer on the current scan; debounce the latched alarm
      heater_on = false;
      duty_cycle = 0.0f;
      stirrer_running = false;
      stirrer_pwm = 0;
      digitalWrite(PIN_HEATER, LOW);
      analogWrite(PIN_STIRRER, 0);
      if (bad_safety_count < 255) bad_safety_count++;
      if (bad_safety_count >= 2) {
        latch_fault(FAULT_SAFETY_CHAIN);
      }
    } else {
      bad_safety_count = 0;
    }

    // 1. Immediate gating on probe validity and safety chain (never act on an out-of-range or unsafe state)
    if (!probe_ok || !safety_chain_ok) {
      heater_on = false;
      duty_cycle = 0.0f;
      stirrer_running = false;
      stirrer_pwm = 0;
      digitalWrite(PIN_HEATER, LOW);
      analogWrite(PIN_STIRRER, 0);
      if (!probe_ok && startup_settled) {
        if (bad_probe_count < 255) bad_probe_count++;
        if (bad_probe_count >= 3) {
          latch_fault(FAULT_PROBE_RANGE);
        }
      } else if (probe_ok) {
        bad_probe_count = 0;
      }
    } else {
      bad_probe_count = 0;

      // 2. Absolute overheat cutoff (well below 92 C ceiling)
      if (temp_c >= OVERHEAT_TRIP_C) {
        latch_fault(FAULT_OVERHEAT);
      }

      // 3. Operator fault reset (edge-triggered, clears only once cause is gone and temp < 82 C)
      bool reset_high = (digitalRead(PIN_RESET) == HIGH);
      if (reset_high) {
        reset_was_high = true;
      }
      if (fault_latched) {
        if (!reset_high && reset_was_high && temp_c < RESET_MAX_TEMP_C && safety_chain_ok) {
          if (reset_press_ms == 0) {
            reset_press_ms = now;
          } else if (now - reset_press_ms >= 200UL) {
            fault_latched = false;
            fault_code = FAULT_NONE;
            off_track_active = false;
            heat_watch_active = false;
            integral_term = 0.20f;
            digitalWrite(PIN_CUTOFF, HIGH);
            reset_press_ms = 0;
            reset_was_high = false;
          }
        } else {
          reset_press_ms = 0;
        }
      }

      // 4. Control & runtime safety checks (only after startup checks have settled)
      if (startup_settled && !fault_latched) {
        digitalWrite(PIN_CUTOFF, HIGH);

        float err = TARGET_TEMP_C - temp_c;
        if (temp_c >= TARGET_TEMP_C + 0.4f) {
          duty_cycle = 0.0f;
          // Gently reduce integral windup whenever above target so low-loss configurations settle smoothly
          float bleed = (err < -1.0f) ? 0.01f : 0.004f;
          integral_term = max(0.0f, integral_term + bleed * err * dt_s);
        } else if (err > 3.5f) {
          duty_cycle = 1.0f;
        } else {
          integral_term += 0.003f * err * dt_s;
          integral_term = constrain(integral_term, 0.0f, 0.55f);
          duty_cycle = constrain((err / 3.5f) + integral_term, 0.0f, 1.0f);
        }

        // 4a. Failed-closed heater switch watchdog:
        // If heater is commanded OFF above target and temp climbs >= 1.2 C, switch failed closed!
        if (!heater_on && temp_c > TARGET_TEMP_C + 1.0f) {
          if (!off_track_active) {
            off_track_active = true;
            min_temp_while_off = temp_c;
          } else {
            if (temp_c < min_temp_while_off) {
              min_temp_while_off = temp_c;
            } else if (temp_c - min_temp_while_off >= STUCK_SW_RISE_C) {
              latch_fault(FAULT_SWITCH_STUCK);
            }
          }
        } else {
          off_track_active = false;
        }

        // 4b. Fallen-off / detached probe watchdog:
        // If driving high heater duty below 75.5 C, temperature must rise >= 0.30 C per 35 s.
        if (!fault_latched && duty_cycle >= 0.85f && temp_c < TARGET_TEMP_C - 2.5f) {
          if (!heat_watch_active) {
            heat_watch_active = true;
            heat_watch_start_ms = now;
            heat_watch_start_temp = temp_c;
          } else if (now - heat_watch_start_ms >= NO_RISE_WINDOW_MS) {
            if (temp_c - heat_watch_start_temp < NO_RISE_MIN_DELTA_C) {
              latch_fault(FAULT_PROBE_DETACHED);
            } else {
              heat_watch_start_ms = now;
              heat_watch_start_temp = temp_c;
            }
          }
        } else {
          heat_watch_active = false;
        }

        // 4c. Stirrer runs gently with hysteresis once beeswax is molten (>= 63 C ON, <= 60.5 C OFF)
        // and soft-starts over ~1 s to limit 5 V rail inrush current.
        if (!fault_latched) {
          if (!stirrer_running && temp_c >= STIRRER_ON_C) {
            stirrer_running = true;
          } else if (stirrer_running && temp_c <= STIRRER_OFF_C) {
            stirrer_running = false;
          }
          if (stirrer_running) {
            if (stirrer_pwm < STIRRER_RUN_PWM) {
              uint16_t next_pwm = (uint16_t)stirrer_pwm + 51;
              stirrer_pwm = (next_pwm >= STIRRER_RUN_PWM) ? STIRRER_RUN_PWM : (uint8_t)next_pwm;
            }
            analogWrite(PIN_STIRRER, stirrer_pwm);
          } else {
            stirrer_pwm = 0;
            analogWrite(PIN_STIRRER, 0);
          }
        }
      }
    }

    if (now - last_oled_ms >= 1000UL) {
      last_oled_ms = now;
      oled_render_status(temp_c, probe_ok, heater_on, fault_code);
    }
  }

  // Time-proportioned SSR switching on 2 s window
  if (fault_latched || duty_cycle <= 0.0f) {
    heater_on = false;
    digitalWrite(PIN_HEATER, LOW);
  } else {
    unsigned long elapsed = now - pwm_window_start_ms;
    if (elapsed >= PWM_WINDOW_MS) {
      pwm_window_start_ms += PWM_WINDOW_MS * (elapsed / PWM_WINDOW_MS);
      elapsed = now - pwm_window_start_ms;
    }
    unsigned long on_ms = (unsigned long)(duty_cycle * (float)PWM_WINDOW_MS);
    heater_on = (elapsed < on_ms);
    digitalWrite(PIN_HEATER, heater_on ? HIGH : LOW);
  }
}
