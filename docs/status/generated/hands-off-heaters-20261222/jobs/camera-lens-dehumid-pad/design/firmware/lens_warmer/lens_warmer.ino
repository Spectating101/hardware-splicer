// Camera Lens Warming Pad Controller Firmware (Arduino Uno, ATmega328P)
// Target: Hold lens at 40.0 C (hysteresis 39.5 C .. 40.8 C), never below 32.0 C.
// Safety:
//  - 2000 ms startup grace before fault latching (heater remains OFF during grace)
//  - Immediate gate-off if TMP36 pin voltage is outside [0.45 V, 1.25 V] (-5 C .. 75 C)
//  - 500 ms fault debounce before latching sensor-range or overtemp fault
//  - 30 s detached-probe / thermal-runaway watchdog (requires >= 0.45 C rise when heater ON)
//    plus fast >= 1.5 C drop detection (500 ms debounce) if probe falls off a warm lens
//  - Latched fault cleared only via debounced reset button (D2) once sensor is valid, or power cycle
//  - Non-volatile EEPROM storage of setpoint (addr 0..7 with magic + XOR checksum)

#include <Arduino.h>
#include <EEPROM.h>
#include <Wire.h>
#include <stdio.h>

// Hardware pin assignments (Arduino Uno, 5.0V ADC reference)
static const uint8_t PIN_HEATER     = 9;   // D9 -> IRLZ44N MOSFET gate via 100 ohm resistor
static const uint8_t PIN_TEMP_PROBE = A0;  // A0 <- TMP36 Vout with 100k pulldown to GND
static const uint8_t PIN_RESET_BTN  = 2;   // D2 <- momentary reset button to GND (INPUT_PULLUP)
static const uint8_t PIN_FAULT_LED  = 13;  // D13 onboard LED indicates latched fault

// Temperature and voltage thresholds
static const float ADC_VREF         = 5.0f;
static const float ADC_COUNTS       = 1023.0f;
static const float PROBE_V_MIN      = 0.45f;   // -5.0 C (below this = open/shorted GND fault)
static const float PROBE_V_MAX      = 1.25f;   // 75.0 C (above this = overtemp / VCC short fault)
static const float DEFAULT_SET_C    = 40.0f;
static const float MIN_ALLOWED_C    = 34.0f;   // Keeps margin above 32.0 C minimum
static const float MAX_ALLOWED_C    = 50.0f;
static const float HYST_LOW_C       = 0.5f;    // Turn heater ON at setpoint - 0.5 C (39.5 C)
static const float HYST_HIGH_C      = 0.8f;    // Turn heater OFF at setpoint + 0.8 C (40.8 C)
static const float OVERTEMP_TRIP_C  = 70.0f;   // Safety shutdown well above working band (40 C)

// Timing constants (ms)
static const unsigned long STARTUP_GRACE_MS      = 2000UL;
static const unsigned long FAULT_DEBOUNCE_MS     = 500UL;
static const unsigned long NO_RISE_WINDOW_MS     = 30000UL;
static const float         MIN_RISE_C            = 0.45f;
static const float         DETACH_DROP_C         = 1.5f;
static const unsigned long DETACH_DROP_MS        = 500UL;
static const unsigned long BTN_DEBOUNCE_MS       = 50UL;
static const unsigned long DISPLAY_PERIOD_MS     = 500UL;

// EEPROM layout for persistent setpoint
static const int      EEPROM_ADDR    = 0;
static const uint16_t EEPROM_MAGIC   = 0x4C57; // "LW"

struct PersistentConfig {
  uint16_t magic;
  float    setpoint_c;
  uint8_t  checksum;
};

enum FaultCode : uint8_t {
  FAULT_NONE        = 0,
  FAULT_SENSOR_LOW  = 1,
  FAULT_SENSOR_HIGH = 2,
  FAULT_OVERTEMP    = 3,
  FAULT_DETACHED    = 4
};

// State
static float         g_setpoint_c         = DEFAULT_SET_C;
static bool          g_heater_on          = false;
static bool          g_fault_latched      = false;
static FaultCode     g_fault_code         = FAULT_NONE;
static unsigned long g_bad_since_ms       = 0;
static bool          g_bad_timing         = false;

static bool          g_rise_armed         = false;
static unsigned long g_rise_start_ms      = 0;
static float         g_rise_start_temp_c  = 0.0f;
static float         g_rise_peak_temp_c   = 0.0f;
static bool          g_drop_timing        = false;
static unsigned long g_drop_since_ms      = 0;

static bool          g_btn_last_raw       = true;
static bool          g_btn_stable         = true;
static unsigned long g_btn_change_ms      = 0;

static bool          g_grace_done         = false;
static unsigned long g_last_display_ms    = 0;
static bool          g_oled_ready         = false;

// --- Compact 5x7 font for OLED status display (no external library needed) ---
static const uint8_t OLED_ADDR = 0x3C;

struct Glyph {
  char ch;
  uint8_t cols[5];
};

static const Glyph FONT_TABLE[] PROGMEM = {
  {' ', {0x00, 0x00, 0x00, 0x00, 0x00}},
  {'.', {0x00, 0x60, 0x60, 0x00, 0x00}},
  {':', {0x00, 0x36, 0x36, 0x00, 0x00}},
  {'-', {0x08, 0x08, 0x08, 0x08, 0x08}},
  {'0', {0x3E, 0x51, 0x49, 0x45, 0x3E}},
  {'1', {0x00, 0x42, 0x7F, 0x40, 0x00}},
  {'2', {0x42, 0x61, 0x51, 0x49, 0x46}},
  {'3', {0x21, 0x41, 0x45, 0x4B, 0x31}},
  {'4', {0x18, 0x14, 0x12, 0x7F, 0x10}},
  {'5', {0x27, 0x45, 0x45, 0x45, 0x39}},
  {'6', {0x3C, 0x4A, 0x49, 0x49, 0x30}},
  {'7', {0x01, 0x71, 0x09, 0x05, 0x03}},
  {'8', {0x36, 0x49, 0x49, 0x49, 0x36}},
  {'9', {0x06, 0x49, 0x49, 0x29, 0x1E}},
  {'A', {0x7E, 0x11, 0x11, 0x11, 0x7E}},
  {'C', {0x3E, 0x41, 0x41, 0x41, 0x22}},
  {'D', {0x7F, 0x41, 0x41, 0x22, 0x1C}},
  {'E', {0x7F, 0x49, 0x49, 0x49, 0x41}},
  {'F', {0x7F, 0x09, 0x09, 0x09, 0x01}},
  {'H', {0x7F, 0x08, 0x08, 0x08, 0x7F}},
  {'I', {0x00, 0x41, 0x7F, 0x41, 0x00}},
  {'K', {0x7F, 0x08, 0x14, 0x22, 0x41}},
  {'L', {0x7F, 0x40, 0x40, 0x40, 0x40}},
  {'M', {0x7F, 0x02, 0x0C, 0x02, 0x7F}},
  {'N', {0x7F, 0x04, 0x08, 0x10, 0x7F}},
  {'O', {0x3E, 0x41, 0x41, 0x41, 0x3E}},
  {'P', {0x7F, 0x09, 0x09, 0x09, 0x06}},
  {'R', {0x7F, 0x09, 0x19, 0x29, 0x46}},
  {'S', {0x46, 0x49, 0x49, 0x49, 0x31}},
  {'T', {0x01, 0x01, 0x7F, 0x01, 0x01}},
  {'U', {0x3F, 0x40, 0x40, 0x40, 0x3F}},
  {'V', {0x1F, 0x20, 0x40, 0x20, 0x1F}},
  {'W', {0x3F, 0x40, 0x38, 0x40, 0x3F}},
};

static uint8_t compute_checksum(const PersistentConfig& cfg) {
  const uint8_t* p = reinterpret_cast<const uint8_t*>(&cfg);
  uint8_t sum = 0x5A;
  for (size_t i = 0; i < sizeof(PersistentConfig) - 1; ++i) {
    sum ^= p[i];
  }
  return sum;
}

static void load_setpoint_from_eeprom() {
  PersistentConfig cfg;
  EEPROM.get(EEPROM_ADDR, cfg);
  if (cfg.magic == EEPROM_MAGIC &&
      cfg.checksum == compute_checksum(cfg) &&
      cfg.setpoint_c >= MIN_ALLOWED_C &&
      cfg.setpoint_c <= MAX_ALLOWED_C) {
    g_setpoint_c = cfg.setpoint_c;
  } else {
    g_setpoint_c = DEFAULT_SET_C;
    cfg.magic = EEPROM_MAGIC;
    cfg.setpoint_c = g_setpoint_c;
    cfg.checksum = compute_checksum(cfg);
    EEPROM.put(EEPROM_ADDR, cfg);
  }
}

static void oled_cmd(uint8_t cmd) {
  Wire.beginTransmission(OLED_ADDR);
  Wire.write(0x00);
  Wire.write(cmd);
  Wire.endTransmission();
}

static bool oled_init() {
  Wire.begin();
  Wire.beginTransmission(OLED_ADDR);
  if (Wire.endTransmission() != 0) {
    return false;
  }
  static const uint8_t init_seq[] PROGMEM = {
    0xAE, 0xD5, 0x80, 0xA8, 0x3F, 0xD3, 0x00, 0x40,
    0x8D, 0x14, 0x20, 0x02, 0xA1, 0xC8, 0xDA, 0x12,
    0x81, 0xCF, 0xD9, 0xF1, 0xDB, 0x40, 0xA4, 0xA6
  };
  for (uint8_t i = 0; i < sizeof(init_seq); ++i) {
    oled_cmd(pgm_read_byte(&init_seq[i]));
  }
  // Clear all 8 pages of GDDRAM before enabling display
  for (uint8_t page = 0; page < 8; ++page) {
    oled_cmd(0xB0 + page);
    oled_cmd(0x00);
    oled_cmd(0x10);
    for (uint8_t col = 0; col < 128; col += 16) {
      Wire.beginTransmission(OLED_ADDR);
      Wire.write(0x40);
      for (uint8_t k = 0; k < 16; ++k) Wire.write(0x00);
      Wire.endTransmission();
    }
  }
  oled_cmd(0xAF);
  return true;
}

static void oled_draw_line(uint8_t page, const char* text) {
  if (!g_oled_ready) return;
  oled_cmd(0xB0 + (page & 0x07));
  oled_cmd(0x00);
  oled_cmd(0x10);

  uint8_t col = 0;
  for (uint8_t i = 0; text[i] != '\0' && col + 6 <= 128; ++i) {
    uint8_t glyph[5] = {0, 0, 0, 0, 0};
    for (uint8_t g = 0; g < sizeof(FONT_TABLE) / sizeof(FONT_TABLE[0]); ++g) {
      if (static_cast<char>(pgm_read_byte(&FONT_TABLE[g].ch)) == text[i]) {
        for (uint8_t k = 0; k < 5; ++k) {
          glyph[k] = pgm_read_byte(&FONT_TABLE[g].cols[k]);
        }
        break;
      }
    }
    Wire.beginTransmission(OLED_ADDR);
    Wire.write(0x40);
    for (uint8_t k = 0; k < 5; ++k) Wire.write(glyph[k]);
    Wire.write(0x00);
    Wire.endTransmission();
    col += 6;
  }
  while (col < 128) {
    Wire.beginTransmission(OLED_ADDR);
    Wire.write(0x40);
    uint8_t chunk = (128 - col > 16) ? 16 : static_cast<uint8_t>(128 - col);
    for (uint8_t k = 0; k < chunk; ++k) Wire.write(0x00);
    Wire.endTransmission();
    col += chunk;
  }
}

static void format_temp_str(char* buf, float temp_c, bool valid) {
  if (!valid) {
    buf[0] = '-'; buf[1] = '-'; buf[2] = '.'; buf[3] = '-'; buf[4] = 'C'; buf[5] = '\0';
    return;
  }
  int tenths = static_cast<int>(temp_c * 10.0f + (temp_c >= 0.0f ? 0.5f : -0.5f));
  bool neg = (tenths < 0);
  if (neg) tenths = -tenths;
  int whole = tenths / 10;
  int frac = tenths % 10;
  uint8_t pos = 0;
  if (neg) buf[pos++] = '-';
  if (whole >= 100) buf[pos++] = '0' + ((whole / 100) % 10);
  if (whole >= 10)  buf[pos++] = '0' + ((whole / 10) % 10);
  buf[pos++] = '0' + (whole % 10);
  buf[pos++] = '.';
  buf[pos++] = '0' + frac;
  buf[pos++] = 'C';
  buf[pos] = '\0';
}

static void update_display(float temp_c, bool reading_valid) {
  if (!g_oled_ready) return;
  char t_str[10];
  char s_str[10];
  char line[22];

  format_temp_str(t_str, temp_c, reading_valid);
  format_temp_str(s_str, g_setpoint_c, true);

  oled_draw_line(0, "LENS WARMER");

  snprintf(line, sizeof(line), "TEMP: %s", t_str);
  oled_draw_line(2, line);

  snprintf(line, sizeof(line), "SET : %s", s_str);
  oled_draw_line(4, line);

  if (g_fault_latched) {
    const char* fstr = "FLT";
    if (g_fault_code == FAULT_SENSOR_LOW)       fstr = "FLT LOW";
    else if (g_fault_code == FAULT_SENSOR_HIGH) fstr = "FLT HI";
    else if (g_fault_code == FAULT_OVERTEMP)    fstr = "FLT OVERTEMP";
    else if (g_fault_code == FAULT_DETACHED)    fstr = "FLT DETACHED";
    oled_draw_line(6, fstr);
  } else {
    oled_draw_line(6, g_heater_on ? "HEAT: ON" : "HEAT: OFF");
  }
}

static float read_probe_volts() {
  // Average 4 samples to reduce switching noise
  long acc = 0;
  for (uint8_t i = 0; i < 4; ++i) {
    acc += analogRead(PIN_TEMP_PROBE);
  }
  float avg_counts = static_cast<float>(acc) * 0.25f;
  return (avg_counts * ADC_VREF) / ADC_COUNTS;
}

static float volts_to_temp_c(float volts) {
  // TMP36 transfer function: 500 mV at 0 C, 10 mV/C
  return (volts - 0.50f) * 100.0f;
}

static void set_heater(bool on) {
  g_heater_on = on;
  digitalWrite(PIN_HEATER, on ? HIGH : LOW);
}

void setup() {
  pinMode(PIN_HEATER, OUTPUT);
  digitalWrite(PIN_HEATER, LOW);
  pinMode(PIN_RESET_BTN, INPUT_PULLUP);
  pinMode(PIN_FAULT_LED, OUTPUT);
  digitalWrite(PIN_FAULT_LED, LOW);

  load_setpoint_from_eeprom();
  g_oled_ready = oled_init();
}

void loop() {
  const unsigned long now = millis();
  const float volts = read_probe_volts();
  const float temp_c = volts_to_temp_c(volts);

  // Instant range validity check
  FaultCode instant_fault = FAULT_NONE;
  if (volts < PROBE_V_MIN) {
    instant_fault = FAULT_SENSOR_LOW;
  } else if (volts > PROBE_V_MAX) {
    instant_fault = FAULT_SENSOR_HIGH;
  } else if (temp_c >= OVERTEMP_TRIP_C) {
    instant_fault = FAULT_OVERTEMP;
  }
  const bool reading_valid = (instant_fault == FAULT_NONE);

  // Debounce reset button (active LOW)
  const bool btn_raw = digitalRead(PIN_RESET_BTN);
  if (btn_raw != g_btn_last_raw) {
    g_btn_last_raw = btn_raw;
    g_btn_change_ms = now;
  }
  if ((now - g_btn_change_ms) >= BTN_DEBOUNCE_MS && btn_raw != g_btn_stable) {
    g_btn_stable = btn_raw;
    if (!g_btn_stable && g_fault_latched && reading_valid && temp_c < (OVERTEMP_TRIP_C - 5.0f)) {
      g_fault_latched = false;
      g_fault_code = FAULT_NONE;
      g_bad_timing = false;
      g_rise_armed = false;
      g_drop_timing = false;
    }
  }

  // Startup grace period: keep heater OFF until grace elapses, do not latch startup glitches
  if (!g_grace_done) {
    if (now < STARTUP_GRACE_MS) {
      set_heater(false);
      digitalWrite(PIN_FAULT_LED, LOW);
      if (now - g_last_display_ms >= DISPLAY_PERIOD_MS) {
        g_last_display_ms = now;
        update_display(temp_c, reading_valid);
      }
      return;
    }
    g_grace_done = true;
  }

  // Debounce fault latching, but gate heater output immediately on live reading validity
  if (!reading_valid) {
    set_heater(false);
    g_rise_armed = false;
    g_drop_timing = false;
    if (!g_bad_timing) {
      g_bad_timing = true;
      g_bad_since_ms = now;
    } else if (!g_fault_latched && (now - g_bad_since_ms) >= FAULT_DEBOUNCE_MS) {
      g_fault_latched = true;
      g_fault_code = instant_fault;
    }
  } else {
    g_bad_timing = false;
  }

  // Detached-probe / thermal-runaway watchdog when heater is continuously ON
  if (!g_fault_latched && reading_valid && g_heater_on) {
    if (!g_rise_armed) {
      g_rise_armed = true;
      g_rise_start_ms = now;
      g_rise_start_temp_c = temp_c;
      g_rise_peak_temp_c = temp_c;
      g_drop_timing = false;
    } else {
      if (temp_c > g_rise_peak_temp_c) {
        g_rise_peak_temp_c = temp_c;
      }
      if ((g_rise_peak_temp_c - temp_c) >= DETACH_DROP_C) {
        if (!g_drop_timing) {
          g_drop_timing = true;
          g_drop_since_ms = now;
        } else if ((now - g_drop_since_ms) >= DETACH_DROP_MS) {
          g_fault_latched = true;
          g_fault_code = FAULT_DETACHED;
          set_heater(false);
        }
      } else {
        g_drop_timing = false;
      }
      if (!g_fault_latched && (now - g_rise_start_ms) >= NO_RISE_WINDOW_MS) {
        if ((temp_c - g_rise_start_temp_c) < MIN_RISE_C) {
          g_fault_latched = true;
          g_fault_code = FAULT_DETACHED;
          set_heater(false);
        } else {
          // Re-arm window for continued heating
          g_rise_start_ms = now;
          g_rise_start_temp_c = temp_c;
        }
      }
    }
  } else {
    g_rise_armed = false;
    g_drop_timing = false;
  }

  // Closed-loop hysteresis control gated on valid reading and no latched fault
  if (g_fault_latched || !reading_valid) {
    set_heater(false);
  } else {
    if (!g_heater_on && temp_c <= (g_setpoint_c - HYST_LOW_C)) {
      set_heater(true);
    } else if (g_heater_on && temp_c >= (g_setpoint_c + HYST_HIGH_C)) {
      set_heater(false);
    }
  }

  digitalWrite(PIN_FAULT_LED, g_fault_latched ? HIGH : LOW);

  if (now - g_last_display_ms >= DISPLAY_PERIOD_MS) {
    g_last_display_ms = now;
    update_display(temp_c, reading_valid);
  }
}
