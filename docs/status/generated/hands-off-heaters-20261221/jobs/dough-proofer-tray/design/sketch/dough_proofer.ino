// Dough Proofer Tray Controller (Bangkok Bakery, 220V 300W Water-Jacketed Counter Warmer)
// Target: Hold water jacket at 29.0 C for 25-minute warm-up cycle, then cut to IDLE.
// Safety: Hardware 55 C KSD301 thermal cutout on heater L; NTC open/short + detached-probe
//         watchdog; debounced low-water float switch -> cut heater/stirrer & ring 12V bell;
//         latched faults require RESET button after cause clears; setpoint persisted in EEPROM.

#include <Arduino.h>
#include <EEPROM.h>

// ---------------- Pin Mapping (Arduino Uno, 5.0 V ADC reference) ----------------
static const uint8_t PIN_HEATER_SSR   = 5;   // Active-HIGH 5 V drive to Omron G3NA-210B SSR
static const uint8_t PIN_STIRRER_FET  = 6;   // Active-HIGH gate drive to 12 V stirrer MOSFET
static const uint8_t PIN_ALARM_BELL   = 7;   // Active-HIGH gate drive to 12 V alarm bell MOSFET
static const uint8_t PIN_FLOAT_LOW_H2O = 2;  // INPUT with 10k pull-down to GND; LOW = water OK, HIGH = low water (+5V)
static const uint8_t PIN_BTN_START    = 3;   // INPUT_PULLUP; LOW when pressed (restart 25-min cycle / stop)
static const uint8_t PIN_BTN_RESET    = 4;   // INPUT_PULLUP; LOW when pressed (clear latched fault)
static const uint8_t PIN_TEMP_PROBE   = A0;  // 10k NTC (B=3950) to GND with 10k 1% pull-up to 5.00 V
static const uint8_t PIN_LCD_SDA      = A4;  // Bit-banged I2C SDA (open-drain, never blocks if LCD absent)
static const uint8_t PIN_LCD_SCL      = A5;  // Bit-banged I2C SCL (open-drain, never blocks if LCD absent)

// ---------------- EEPROM Layout (ATmega328P internal 1 KB EEPROM) ----------------
static const int EEPROM_ADDR_MAGIC    = 0x0000; // uint16_t magic = 0x4450 ('DP')
static const int EEPROM_ADDR_SETPOINT = 0x0002; // float setpoint_c (default 29.0 C)
static const int EEPROM_ADDR_WARM_MIN = 0x0006; // uint16_t warmup_min (default 25 min)
static const uint16_t EEPROM_MAGIC    = 0x4450;

// ---------------- Thermistor & ADC Constants (5.00 V controller input stage) ----------------
static const float ADC_VREF_V         = 5.0f;
static const float R_PULLUP_OHM       = 10000.0f;
static const float NTC_R25_OHM        = 10000.0f;
static const float NTC_BETA_K         = 3950.0f;
static const float V_PROBE_MIN_VALID  = 0.15f; // ~125 C; below 0.15 V = shorted NTC fault (allows 100 C = 0.317 V)
static const float V_PROBE_MAX_VALID  = 4.70f; // ~-22 C; above 4.70 V = open/broken NTC wire fault (allows -10 C = 4.354 V)

// ---------------- Timing & Control Constants ----------------
static const unsigned long POWERUP_GRACE_MS      = 500UL;
static const unsigned long PROBE_FAULT_DEBOUNCE  = 300UL;
static const unsigned long FLOAT_DEBOUNCE_MS     = 1500UL;
static const unsigned long BTN_DEBOUNCE_MS       = 50UL;
static const unsigned long PWM_WINDOW_MS         = 1000UL;
static const unsigned long NO_RISE_WINDOW_MS     = 75000UL; // 75 s watchdog for detached probe
static const float         NO_RISE_MIN_DELTA_C   = 0.25f;
static const float         DEFAULT_SETPOINT_C    = 29.0f;
static const uint16_t      DEFAULT_WARMUP_MIN    = 25U;

// ---------------- Operating Modes & Latched Fault Flags ----------------
enum RunMode : uint8_t {
  MODE_WARM_HOLD = 0,
  MODE_IDLE      = 1,
  MODE_FAULT     = 2
};

enum FaultCode : uint8_t {
  FAULT_NONE           = 0,
  FAULT_LOW_WATER      = 1,
  FAULT_PROBE_OPEN     = 2,
  FAULT_PROBE_SHORT    = 3,
  FAULT_PROBE_DETACHED = 4
};

static RunMode   g_mode       = MODE_WARM_HOLD;
static FaultCode g_fault      = FAULT_NONE;
static float     g_setpoint_c = DEFAULT_SETPOINT_C;
static uint16_t  g_warmup_min = DEFAULT_WARMUP_MIN;

static unsigned long g_boot_ms           = 0;
static unsigned long g_cycle_start_ms    = 0;
static unsigned long g_pwm_window_start  = 0;
static unsigned long g_last_pid_ms       = 0;
static unsigned long g_probe_bad_since   = 0;
static unsigned long g_float_low_since   = 0;
static unsigned long g_float_ok_since    = 0;
static bool          g_water_low_debounced = false;

static float         g_pid_integral      = 0.0f;
static float         g_heater_duty       = 0.0f;

// Detached-probe watchdog state
static unsigned long g_watch_start_ms    = 0;
static float         g_watch_start_temp  = 0.0f;
static bool          g_watch_active      = false;

// Button debounce state
static bool          g_last_start_raw    = true;
static unsigned long g_start_edge_ms     = 0;
static bool          g_start_latched     = false;
static bool          g_last_reset_raw    = true;
static unsigned long g_reset_edge_ms     = 0;
static bool          g_reset_latched     = false;

// Lightweight non-blocking bit-banged I2C LCD (PCF8574T @ 0x27) helper
static const uint8_t LCD_ADDR = 0x27;
static unsigned long g_last_lcd_ms = 0;

static void i2cSda(bool high) {
  if (high) {
    pinMode(PIN_LCD_SDA, INPUT);
  } else {
    digitalWrite(PIN_LCD_SDA, LOW);
    pinMode(PIN_LCD_SDA, OUTPUT);
  }
}

static void i2cScl(bool high) {
  if (high) {
    pinMode(PIN_LCD_SCL, INPUT);
  } else {
    digitalWrite(PIN_LCD_SCL, LOW);
    pinMode(PIN_LCD_SCL, OUTPUT);
  }
}

static void i2cStart() {
  i2cSda(true);
  i2cScl(true);
  delayMicroseconds(4);
  i2cSda(false);
  delayMicroseconds(4);
  i2cScl(false);
  delayMicroseconds(4);
}

static void i2cStop() {
  i2cSda(false);
  delayMicroseconds(4);
  i2cScl(true);
  delayMicroseconds(4);
  i2cSda(true);
  delayMicroseconds(4);
}

static void i2cWriteByte(uint8_t byte_val) {
  for (uint8_t bit = 0x80; bit != 0; bit >>= 1) {
    i2cSda((byte_val & bit) != 0);
    delayMicroseconds(2);
    i2cScl(true);
    delayMicroseconds(4);
    i2cScl(false);
    delayMicroseconds(2);
  }
  // 9th clock for ACK/NACK (release SDA, never block if LCD absent)
  i2cSda(true);
  delayMicroseconds(2);
  i2cScl(true);
  delayMicroseconds(4);
  i2cScl(false);
  delayMicroseconds(2);
}

static void lcdWriteNibble(uint8_t nibble, uint8_t mode) {
  uint8_t data = (nibble & 0xF0) | mode | 0x08; // 0x08 = backlight ON
  i2cStart();
  i2cWriteByte(LCD_ADDR << 1);
  i2cWriteByte(data | 0x04);  // EN high
  i2cWriteByte(data & ~0x04); // EN low
  i2cStop();
}

static void lcdSend(uint8_t val, uint8_t mode) {
  lcdWriteNibble(val & 0xF0, mode);
  lcdWriteNibble((val << 4) & 0xF0, mode);
}

static void lcdInit() {
  i2cSda(true);
  i2cScl(true);
  delay(20);
  lcdWriteNibble(0x30, 0); delayMicroseconds(4500);
  lcdWriteNibble(0x30, 0); delayMicroseconds(4500);
  lcdWriteNibble(0x30, 0); delayMicroseconds(150);
  lcdWriteNibble(0x20, 0);
  lcdSend(0x28, 0); // 4-bit, 2 lines
  lcdSend(0x0C, 0); // display ON, cursor OFF
  lcdSend(0x06, 0); // entry mode
  lcdSend(0x01, 0); // clear
  delay(2);
}

static void lcdPrintLine(uint8_t row, const char *txt) {
  lcdSend(row == 0 ? 0x80 : 0xC0, 0);
  for (uint8_t i = 0; i < 16; ++i) {
    char c = txt[i];
    if (!c) {
      for (; i < 16; ++i) lcdSend(' ', 1);
      break;
    }
    lcdSend((uint8_t)c, 1);
  }
}

static void loadSettingsFromEeprom() {
  uint16_t magic = 0;
  EEPROM.get(EEPROM_ADDR_MAGIC, magic);
  if (magic == EEPROM_MAGIC) {
    float sp = DEFAULT_SETPOINT_C;
    uint16_t wm = DEFAULT_WARMUP_MIN;
    EEPROM.get(EEPROM_ADDR_SETPOINT, sp);
    EEPROM.get(EEPROM_ADDR_WARM_MIN, wm);
    if (sp >= 20.0f && sp <= 45.0f) g_setpoint_c = sp;
    if (wm >= 5U && wm <= 240U) g_warmup_min = wm;
  } else {
    EEPROM.put(EEPROM_ADDR_MAGIC, EEPROM_MAGIC);
    EEPROM.put(EEPROM_ADDR_SETPOINT, g_setpoint_c);
    EEPROM.put(EEPROM_ADDR_WARM_MIN, g_warmup_min);
  }
}

static float readProbeVolts() {
  int raw = analogRead(PIN_TEMP_PROBE);
  return (float)raw * (ADC_VREF_V / 1023.0f);
}

static bool probeVoltsInRange(float v) {
  return (v >= V_PROBE_MIN_VALID) && (v <= V_PROBE_MAX_VALID);
}

static float voltsToTempC(float v) {
  if (v <= 0.01f) return 150.0f;
  if (v >= ADC_VREF_V - 0.01f) return -40.0f;
  float r_ntc = R_PULLUP_OHM * (v / (ADC_VREF_V - v));
  float inv_t = (1.0f / 298.15f) + (logf(r_ntc / NTC_R25_OHM) / NTC_BETA_K);
  return (1.0f / inv_t) - 273.15f;
}

static void latchFault(FaultCode code) {
  g_fault = code;
  g_mode = MODE_FAULT;
  g_heater_duty = 0.0f;
  g_pid_integral = 0.0f;
  g_watch_active = false;
  digitalWrite(PIN_HEATER_SSR, LOW);
  digitalWrite(PIN_STIRRER_FET, LOW);
  digitalWrite(PIN_ALARM_BELL, HIGH);
}

static void updateFloatSwitch(unsigned long now) {
  bool raw_low = (digitalRead(PIN_FLOAT_LOW_H2O) == HIGH); // open/HIGH = low water
  if (raw_low) {
    g_float_ok_since = 0;
    if (g_float_low_since == 0) g_float_low_since = now;
    if ((now - g_float_low_since) >= FLOAT_DEBOUNCE_MS) {
      g_water_low_debounced = true;
    }
  } else {
    g_float_low_since = 0;
    if (g_float_ok_since == 0) g_float_ok_since = now;
    if ((now - g_float_ok_since) >= FLOAT_DEBOUNCE_MS) {
      g_water_low_debounced = false;
    }
  }
}

static bool pollButtonEdge(uint8_t pin, bool &last_raw, unsigned long &edge_ms, bool &latched, unsigned long now) {
  bool raw_pressed = (digitalRead(pin) == LOW);
  if (raw_pressed != last_raw) {
    last_raw = raw_pressed;
    edge_ms = now;
  }
  if ((now - edge_ms) >= BTN_DEBOUNCE_MS) {
    if (raw_pressed && !latched) {
      latched = true;
      return true;
    }
    if (!raw_pressed) {
      latched = false;
    }
  }
  return false;
}

void setup() {
  pinMode(PIN_HEATER_SSR, OUTPUT);
  pinMode(PIN_STIRRER_FET, OUTPUT);
  pinMode(PIN_ALARM_BELL, OUTPUT);
  digitalWrite(PIN_HEATER_SSR, LOW);
  digitalWrite(PIN_STIRRER_FET, LOW);
  digitalWrite(PIN_ALARM_BELL, LOW);

  pinMode(PIN_FLOAT_LOW_H2O, INPUT);
  pinMode(PIN_BTN_START, INPUT_PULLUP);
  pinMode(PIN_BTN_RESET, INPUT_PULLUP);

  loadSettingsFromEeprom();
  lcdInit();

  g_boot_ms = millis();
  g_cycle_start_ms = g_boot_ms;
  g_pwm_window_start = g_boot_ms;
  g_last_pid_ms = g_boot_ms;
}

void loop() {
  unsigned long now = millis();
  float v_probe = readProbeVolts();
  bool v_ok_now = probeVoltsInRange(v_probe);
  float temp_c = voltsToTempC(v_probe);
  bool water_ok_now = (digitalRead(PIN_FLOAT_LOW_H2O) == LOW);

  updateFloatSwitch(now);

  bool start_pressed = pollButtonEdge(PIN_BTN_START, g_last_start_raw, g_start_edge_ms, g_start_latched, now);
  bool reset_pressed = pollButtonEdge(PIN_BTN_RESET, g_last_reset_raw, g_reset_edge_ms, g_reset_latched, now);

  // Power-up grace period: keep all actuators OFF until sensors settle
  if ((now - g_boot_ms) < POWERUP_GRACE_MS) {
    digitalWrite(PIN_HEATER_SSR, LOW);
    digitalWrite(PIN_STIRRER_FET, LOW);
    digitalWrite(PIN_ALARM_BELL, LOW);
    return;
  }

  // Gate heater action immediately on live probe range (never act on out-of-range reading)
  if (!v_ok_now) {
    digitalWrite(PIN_HEATER_SSR, LOW);
    g_heater_duty = 0.0f;
    if (g_probe_bad_since == 0) g_probe_bad_since = now;
    if ((now - g_probe_bad_since) >= PROBE_FAULT_DEBOUNCE && g_mode != MODE_FAULT) {
      latchFault(v_probe > V_PROBE_MAX_VALID ? FAULT_PROBE_OPEN : FAULT_PROBE_SHORT);
    }
  } else {
    g_probe_bad_since = 0;
  }

  // Low water switch check (debounced 1500 ms)
  if (g_water_low_debounced && g_mode != MODE_FAULT) {
    latchFault(FAULT_LOW_WATER);
  }

  // Handle Reset button: only clears latched fault once cause is gone
  if (reset_pressed && g_mode == MODE_FAULT) {
    if (v_ok_now && !g_water_low_debounced) {
      g_fault = FAULT_NONE;
      g_mode = MODE_IDLE;
      g_pid_integral = 0.0f;
      g_watch_active = false;
      digitalWrite(PIN_ALARM_BELL, LOW);
    }
  }

  // Handle Start/Stop button
  if (start_pressed && g_mode != MODE_FAULT) {
    if (g_mode == MODE_IDLE) {
      g_mode = MODE_WARM_HOLD;
      g_cycle_start_ms = now;
      g_pid_integral = 0.0f;
      g_watch_active = false;
    } else {
      g_mode = MODE_IDLE;
      g_heater_duty = 0.0f;
      g_watch_active = false;
    }
  }

  // Check 25-minute warm-up timer -> cut to IDLE
  unsigned long warmup_ms = (unsigned long)g_warmup_min * 60000UL;
  if (g_mode == MODE_WARM_HOLD && (now - g_cycle_start_ms) >= warmup_ms) {
    g_mode = MODE_IDLE;
    g_heater_duty = 0.0f;
    g_watch_active = false;
  }

  // PID update at >= 200 ms intervals
  if ((now - g_last_pid_ms) >= 200UL) {
    float dt = (float)(now - g_last_pid_ms) / 1000.0f;
    if (dt <= 0.0f) dt = 0.2f;
    g_last_pid_ms = now;

    if (g_mode == MODE_WARM_HOLD && v_ok_now && water_ok_now && !g_water_low_debounced) {
      float err = g_setpoint_c - temp_c;

      const float kp = 0.60f;
      const float ki = 0.004f;

      if (err > -2.0f && err < 2.0f) {
        g_pid_integral += ki * err * dt;
        if (g_pid_integral > 0.20f) g_pid_integral = 0.20f;
        if (g_pid_integral < 0.0f)  g_pid_integral = 0.0f;
      } else if (err <= -2.0f) {
        g_pid_integral = 0.0f;
      }

      float u = kp * err + g_pid_integral;
      if (u > 1.0f) u = 1.0f;
      if (u < 0.0f) u = 0.0f;
      g_heater_duty = u;

      // Detached-probe watchdog: if commanding >= 70% heater power well below setpoint
      // and measured temperature does not rise >= 0.25 C within 75 s, latch fault.
      if (g_heater_duty >= 0.70f && err > 1.2f) {
        if (!g_watch_active) {
          g_watch_active = true;
          g_watch_start_ms = now;
          g_watch_start_temp = temp_c;
        } else if ((temp_c - g_watch_start_temp) >= NO_RISE_MIN_DELTA_C) {
          g_watch_start_ms = now;
          g_watch_start_temp = temp_c;
        } else if ((now - g_watch_start_ms) >= NO_RISE_WINDOW_MS) {
          latchFault(FAULT_PROBE_DETACHED);
        }
      } else {
        g_watch_active = false;
      }
    } else {
      g_heater_duty = 0.0f;
      g_watch_active = false;
    }
  }

  // Drive actuators
  if (g_mode == MODE_FAULT) {
    digitalWrite(PIN_HEATER_SSR, LOW);
    digitalWrite(PIN_STIRRER_FET, LOW);
    digitalWrite(PIN_ALARM_BELL, HIGH);
  } else if (g_mode == MODE_IDLE) {
    digitalWrite(PIN_HEATER_SSR, LOW);
    digitalWrite(PIN_STIRRER_FET, LOW);
    digitalWrite(PIN_ALARM_BELL, LOW);
  } else {
    // MODE_WARM_HOLD
    digitalWrite(PIN_ALARM_BELL, LOW);

    if (!v_ok_now || !water_ok_now || g_water_low_debounced) {
      digitalWrite(PIN_HEATER_SSR, LOW);
      digitalWrite(PIN_STIRRER_FET, LOW);
    } else {
      digitalWrite(PIN_STIRRER_FET, HIGH);
      unsigned long phase = (now - g_pwm_window_start) % PWM_WINDOW_MS;
      unsigned long on_ms = (unsigned long)(g_heater_duty * (float)PWM_WINDOW_MS);
      digitalWrite(PIN_HEATER_SSR, (phase < on_ms) ? HIGH : LOW);
    }
  }

  // Update 16x2 I2C LCD every 500 ms
  if ((now - g_last_lcd_ms) >= 500UL) {
    g_last_lcd_ms = now;
    char l1[17];
    char l2[17];
    int t10 = (int)(temp_c * 10.0f + (temp_c >= 0 ? 0.5f : -0.5f));
    int s10 = (int)(g_setpoint_c * 10.0f + 0.5f);
    const char *mstr = (g_mode == MODE_WARM_HOLD) ? "WARM" : (g_mode == MODE_IDLE ? "IDLE" : "FLT!");
    snprintf(l1, sizeof(l1), "T%2d.%1d/%2d.%1dC %s", t10 / 10, abs(t10 % 10), s10 / 10, s10 % 10, mstr);

    if (g_mode == MODE_FAULT) {
      if (g_fault == FAULT_LOW_WATER)      snprintf(l2, sizeof(l2), "ALM: LOW WATER! ");
      else if (g_fault == FAULT_PROBE_OPEN) snprintf(l2, sizeof(l2), "ERR: PROBE OPEN ");
      else if (g_fault == FAULT_PROBE_SHORT)snprintf(l2, sizeof(l2), "ERR: PROBE SHORT");
      else                                  snprintf(l2, sizeof(l2), "ERR: PROBE OFF! ");
    } else if (g_mode == MODE_IDLE) {
      snprintf(l2, sizeof(l2), "IDLE PRESS START");
    } else {
      unsigned long rem_s = (warmup_ms > (now - g_cycle_start_ms)) ? ((warmup_ms - (now - g_cycle_start_ms)) / 1000UL) : 0UL;
      snprintf(l2, sizeof(l2), "REM %02lu:%02lu H2O:OK", rem_s / 60UL, rem_s % 60UL);
    }
    lcdPrintLine(0, l1);
    lcdPrintLine(1, l2);
  }
}
