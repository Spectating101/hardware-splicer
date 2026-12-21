#include <Arduino.h>
#include <EEPROM.h>
#include <SPI.h>
#include <Wire.h>
#include <avr/pgmspace.h>
#include <math.h>
#include <stdio.h>

#if defined(__has_include)
#if __has_include(<SD.h>)
#define HAS_ARDUINO_SD 1
#include <SD.h>
#else
#define HAS_ARDUINO_SD 0
#endif
#else
#define HAS_ARDUINO_SD 1
#include <SD.h>
#endif

// Hardware pins (Arduino Uno Rev3 / ATmega328P, 5.0 V logic)
static const uint8_t PIN_TEMP_PROBE  = A0;  // 10k NTC to GND + 10k 1% pull-up to 5.0 V
static const uint8_t PIN_HEATER      = 9;   // PWM to logic-level N-MOSFET gate (IRLZ44NPBF)
static const uint8_t PIN_FAN_PWM     = 10;  // 4-pin server fan PWM input (PFC1212DE)
static const uint8_t PIN_FAN_TACH    = 5;   // 4-pin server fan tach open-collector (INPUT_PULLUP)
static const uint8_t PIN_DOOR_SWITCH = 2;   // Magnetic reed switch to GND (INPUT_PULLUP; HIGH = ajar)
static const uint8_t PIN_FAULT_RESET = 3;   // Momentary pushbutton to GND (INPUT_PULLUP; LOW = pressed)
static const uint8_t PIN_SD_CS       = 4;   // MicroSD SPI chip select (5V->3.3V module)

// Analog stage constants (exact 5.0 V controller reference, 10 kOhm pull-up to 5.0 V)
static const float VCC_V             = 5.0f;
static const float R_PULLUP_OHM      = 10000.0f;
static const float NTC_R25_OHM       = 10000.0f;
static const float NTC_BETA_K        = 3950.0f;
static const float T25_K             = 298.15f;

// Probe voltage fault band (detects short to GND < 0.25 V and open wire > 4.75 V)
static const float PROBE_V_MIN       = 0.25f;
static const float PROBE_V_MAX       = 4.75f;
static const float TEMP_MIN_VALID_C  = -5.0f;
static const float TEMP_MAX_VALID_C  = 70.0f;
static const float OVERTEMP_TRIP_C   = 45.0f;

// Control limits (working setpoint 29.4 C: above 29.0 C Manila ambient, safely below 30.0 C limit)
static const float DEFAULT_SETPOINT_C = 29.4f;
static const float SETPOINT_MIN_C     = 29.1f;
static const float SETPOINT_MAX_C     = 29.7f;
static const float HEATER_WATTS_NOM   = 50.0f;
static const uint8_t HEATER_PWM_CAP   = 200; // ~39.2 W max continuous output for cold-room margin & overshoot safety

// EEPROM layout (ATmega328P 1024 B EEPROM)
static const int EEPROM_ADDR_MAGIC   = 0x00; // uint16_t 0x4C56 ("LV")
static const int EEPROM_ADDR_SETPT   = 0x02; // float (4 bytes)
static const int EEPROM_ADDR_FAULT   = 0x06; // uint8_t latched fault code
static const int EEPROM_ADDR_CRC     = 0x07; // uint8_t XOR checksum
static const uint16_t EEPROM_MAGIC   = 0x4C56;

// Timing constants (ms)
static const unsigned long POWER_UP_GRACE_MS      = 1000UL;
static const unsigned long PROBE_FAULT_DEBOUNCE   = 300UL;
static const unsigned long DOOR_DEBOUNCE_MS       = 250UL;
static const unsigned long DOOR_AJAR_LOG_MS       = 5000UL;
static const unsigned long RESET_DEBOUNCE_MS      = 100UL;
static const unsigned long OLED_REFRESH_MS        = 1000UL;
static const unsigned long DETACH_MIN_WINDOW_MS   = 45000UL;
static const float         DETACH_MIN_ENERGY_J    = 1300.0f;
static const float         DETACH_MIN_RISE_C      = 0.08f;

enum FaultCode : uint8_t {
  FAULT_NONE = 0,
  FAULT_PROBE_RANGE = 1,
  FAULT_OVERTEMP = 2,
  FAULT_PROBE_DETACHED = 3
};

static float g_setpoint_c = DEFAULT_SETPOINT_C;
static FaultCode g_latched_fault = FAULT_NONE;
static bool g_sd_ready = false;
static bool g_oled_ready = false;

static unsigned long g_boot_ms = 0;
static unsigned long g_probe_bad_since_ms = 0;
static bool g_probe_bad_active = false;

static bool g_door_raw_prev = false;
static bool g_door_ajar = false;
static unsigned long g_door_change_ms = 0;
static unsigned long g_door_ajar_since_ms = 0;
static bool g_door_logged_this_open = false;

static unsigned long g_reset_low_since_ms = 0;
static bool g_reset_held = false;

// Energy-based detached-probe watchdog
static bool g_heat_watch_active = false;
static unsigned long g_heat_watch_start_ms = 0;
static float g_heat_watch_start_temp_c = 0.0f;
static float g_heat_watch_energy_j = 0.0f;

// Fan tach pulse counter (polling edge detection)
static bool g_tach_prev = false;
static unsigned int g_tach_edges = 0;
static unsigned int g_fan_rpm = 0;
static unsigned long g_last_oled_ms = 0;

// Anti-windup PI controller state
static float g_integral_c_s = 0.0f;
static unsigned long g_last_loop_ms = 0;

// Minimal 5x7 ASCII font (0x20..0x5F) stored in flash (0 bytes SRAM)
static const uint8_t FONT5X7[] PROGMEM = {
  0x00,0x00,0x00,0x00,0x00, // space
  0x00,0x00,0x5F,0x00,0x00, // bang
  0x00,0x07,0x00,0x07,0x00, // quote
  0x14,0x7F,0x14,0x7F,0x14, // hash
  0x24,0x2A,0x7F,0x2A,0x12, // dollar
  0x23,0x13,0x08,0x64,0x62, // percent
  0x36,0x49,0x55,0x22,0x50, // amp
  0x00,0x05,0x03,0x00,0x00, // apos
  0x00,0x1C,0x22,0x41,0x00, // lparen
  0x00,0x41,0x22,0x1C,0x00, // rparen
  0x14,0x08,0x3E,0x08,0x14, // star
  0x08,0x08,0x3E,0x08,0x08, // plus
  0x00,0x50,0x30,0x00,0x00, // comma
  0x08,0x08,0x08,0x08,0x08, // minus
  0x00,0x60,0x60,0x00,0x00, // dot
  0x20,0x10,0x08,0x04,0x02, // slash
  0x3E,0x51,0x49,0x45,0x3E, // 0
  0x00,0x42,0x7F,0x40,0x00, // 1
  0x42,0x61,0x51,0x49,0x46, // 2
  0x21,0x41,0x45,0x4B,0x31, // 3
  0x18,0x14,0x12,0x7F,0x10, // 4
  0x27,0x45,0x45,0x45,0x39, // 5
  0x3C,0x4A,0x49,0x49,0x30, // 6
  0x01,0x71,0x09,0x05,0x03, // 7
  0x36,0x49,0x49,0x49,0x36, // 8
  0x06,0x49,0x49,0x29,0x1E, // 9
  0x00,0x36,0x36,0x00,0x00, // colon
  0x00,0x56,0x36,0x00,0x00, // semi
  0x08,0x14,0x22,0x41,0x00, // lt
  0x14,0x14,0x14,0x14,0x14, // eq
  0x00,0x41,0x22,0x14,0x08, // gt
  0x02,0x01,0x51,0x09,0x06, // qmark
  0x32,0x49,0x79,0x41,0x3E, // at
  0x7E,0x11,0x11,0x11,0x7E, // A
  0x7F,0x49,0x49,0x49,0x36, // B
  0x3E,0x41,0x41,0x41,0x22, // C
  0x7F,0x41,0x41,0x22,0x1C, // D
  0x7F,0x49,0x49,0x49,0x41, // E
  0x7F,0x09,0x09,0x09,0x01, // F
  0x3E,0x41,0x49,0x49,0x7A, // G
  0x7F,0x08,0x08,0x08,0x7F, // H
  0x00,0x41,0x7F,0x41,0x00, // I
  0x20,0x40,0x41,0x3F,0x01, // J
  0x7F,0x08,0x14,0x22,0x41, // K
  0x7F,0x40,0x40,0x40,0x40, // L
  0x7F,0x02,0x0C,0x02,0x7F, // M
  0x7F,0x04,0x08,0x10,0x7F, // N
  0x3E,0x41,0x41,0x41,0x3E, // O
  0x7F,0x09,0x09,0x09,0x06, // P
  0x3E,0x41,0x51,0x21,0x5E, // Q
  0x7F,0x09,0x19,0x29,0x46, // R
  0x46,0x49,0x49,0x49,0x31, // S
  0x01,0x01,0x7F,0x01,0x01, // T
  0x3F,0x40,0x40,0x40,0x3F, // U
  0x1F,0x20,0x40,0x20,0x1F, // V
  0x3F,0x40,0x38,0x40,0x3F, // W
  0x63,0x14,0x08,0x14,0x63, // X
  0x07,0x08,0x70,0x08,0x07, // Y
  0x61,0x51,0x49,0x45,0x43, // Z
  0x00,0x7F,0x41,0x41,0x00, // lbrack
  0x02,0x04,0x08,0x10,0x20, // backslash
  0x00,0x41,0x41,0x7F,0x00, // rbrack
  0x04,0x02,0x01,0x02,0x04, // caret
  0x40,0x40,0x40,0x40,0x40  // underscore
};

static int round_to_int(float x) {
  return (int)(x >= 0.0f ? (x + 0.5f) : (x - 0.5f));
}

static uint8_t round_to_u8(float x) {
  if (x <= 0.0f) return 0;
  if (x >= 255.0f) return 255;
  return (uint8_t)(x + 0.5f);
}

static const uint8_t OLED_ADDR = 0x3C;

static void oled_cmd(uint8_t c) {
  Wire.beginTransmission(OLED_ADDR);
  Wire.write((uint8_t)0x00);
  Wire.write(c);
  Wire.endTransmission();
}

static bool oled_init() {
  Wire.beginTransmission(OLED_ADDR);
  if (Wire.endTransmission() != 0) return false;
  static const uint8_t init_seq[] PROGMEM = {
    0xAE, 0xD5, 0x80, 0xA8, 0x3F, 0xD3, 0x00, 0x40,
    0x8D, 0x14, 0x20, 0x02, 0xA1, 0xC8, 0xDA, 0x12,
    0x81, 0xCF, 0xD9, 0xF1, 0xDB, 0x40, 0xA4, 0xA6, 0xAF
  };
  for (uint8_t i = 0; i < sizeof(init_seq); ++i) {
    oled_cmd(pgm_read_byte(&init_seq[i]));
  }
  return true;
}

static void oled_draw_line(uint8_t page, const char *text) {
  if (!g_oled_ready) return;
  oled_cmd((uint8_t)(0xB0 | (page & 0x07)));
  oled_cmd((uint8_t)0x00);
  oled_cmd((uint8_t)0x10);
  uint8_t col = 0;
  for (uint8_t idx = 0; col < 126; ++idx) {
    char ch = text[idx];
    if (ch == '\0') break;
    if (ch >= 'a' && ch <= 'z') ch -= 32;
    if (ch < ' ' || ch > '_') ch = ' ';
    uint16_t off = (uint16_t)(ch - ' ') * 5U;
    Wire.beginTransmission(OLED_ADDR);
    Wire.write((uint8_t)0x40);
    for (uint8_t b = 0; b < 5; ++b) {
      Wire.write(pgm_read_byte(&FONT5X7[off + b]));
    }
    Wire.write((uint8_t)0x00);
    Wire.endTransmission();
    col += 6;
  }
  while (col < 128) {
    Wire.beginTransmission(OLED_ADDR);
    Wire.write((uint8_t)0x40);
    uint8_t chunk = 0;
    while (col < 128 && chunk < 16) {
      Wire.write((uint8_t)0x00);
      ++col;
      ++chunk;
    }
    Wire.endTransmission();
  }
}

static void oled_clear() {
  for (uint8_t p = 0; p < 8; ++p) {
    oled_draw_line(p, "");
  }
}

static void oled_update(bool probe_ok, float temp_c, uint8_t heater_pwm, uint8_t fan_pwm) {
  if (!g_oled_ready) return;
  char buf[22];
  int sp10 = round_to_int(g_setpoint_c * 10.0f);
  int sp_frac = sp10 % 10;
  if (sp_frac < 0) sp_frac = -sp_frac;
  if (probe_ok) {
    int t10 = round_to_int(temp_c * 10.0f);
    int t_frac = t10 % 10;
    if (t_frac < 0) t_frac = -t_frac;
    snprintf(buf, sizeof(buf), "T:%2d.%1dC  SP:%2d.%1dC", t10 / 10, t_frac, sp10 / 10, sp_frac);
  } else {
    snprintf(buf, sizeof(buf), "T:ERR    SP:%2d.%1dC", sp10 / 10, sp_frac);
  }
  oled_draw_line(0, "LEVAIN PROOFER 29.4C");
  oled_draw_line(2, buf);

  unsigned int h_pct = ((unsigned int)heater_pwm * 100U) / 255U;
  unsigned int f_pct = ((unsigned int)fan_pwm * 100U) / 255U;
  snprintf(buf, sizeof(buf), "HTR:%3u%%  FAN:%3u%%", h_pct, f_pct);
  oled_draw_line(4, buf);

  const char *st = "OK";
  if (g_latched_fault == FAULT_PROBE_RANGE) st = "FLT:PROBE";
  else if (g_latched_fault == FAULT_OVERTEMP) st = "FLT:OVERT";
  else if (g_latched_fault == FAULT_PROBE_DETACHED) st = "FLT:DETCH";
  else if (g_door_ajar) st = "DOOR:AJAR";
  snprintf(buf, sizeof(buf), "%-9s SD:%s", st, g_sd_ready ? "OK" : "NO");
  oled_draw_line(6, buf);
}

static uint8_t compute_eeprom_crc(uint16_t magic, float setpt, uint8_t fault) {
  const uint8_t *p = reinterpret_cast<const uint8_t *>(&setpt);
  uint8_t c = (uint8_t)(magic & 0xFF) ^ (uint8_t)(magic >> 8) ^ fault ^ 0xA5;
  for (int i = 0; i < 4; ++i) c ^= p[i];
  return c;
}

static void save_eeprom() {
  EEPROM.put(EEPROM_ADDR_MAGIC, EEPROM_MAGIC);
  EEPROM.put(EEPROM_ADDR_SETPT, g_setpoint_c);
  EEPROM.put(EEPROM_ADDR_FAULT, (uint8_t)g_latched_fault);
  EEPROM.put(EEPROM_ADDR_CRC, compute_eeprom_crc(EEPROM_MAGIC, g_setpoint_c, (uint8_t)g_latched_fault));
}

static void load_eeprom() {
  uint16_t magic = 0;
  float setpt = DEFAULT_SETPOINT_C;
  uint8_t fault = 0;
  uint8_t crc = 0;
  EEPROM.get(EEPROM_ADDR_MAGIC, magic);
  EEPROM.get(EEPROM_ADDR_SETPT, setpt);
  EEPROM.get(EEPROM_ADDR_FAULT, fault);
  EEPROM.get(EEPROM_ADDR_CRC, crc);

  if (magic == EEPROM_MAGIC &&
      crc == compute_eeprom_crc(magic, setpt, fault) &&
      !isnan(setpt) && setpt >= SETPOINT_MIN_C && setpt <= SETPOINT_MAX_C &&
      fault <= FAULT_PROBE_DETACHED) {
    g_setpoint_c = setpt;
    g_latched_fault = (FaultCode)fault;
  } else {
    g_setpoint_c = DEFAULT_SETPOINT_C;
    g_latched_fault = FAULT_NONE;
    save_eeprom();
  }
}

#if !HAS_ARDUINO_SD
// Minimal SPI MicroSD card driver fallback when Arduino SD library is not installed
static uint32_t g_sd_log_sector = 2048UL;
static uint8_t sd_spi_cmd(uint8_t cmd, uint32_t arg, uint8_t crc) {
  SPI.beginTransaction(SPISettings(250000UL, MSBFIRST, SPI_MODE0));
  digitalWrite(PIN_SD_CS, LOW);
  SPI.transfer(0x40 | cmd);
  SPI.transfer((uint8_t)(arg >> 24));
  SPI.transfer((uint8_t)(arg >> 16));
  SPI.transfer((uint8_t)(arg >> 8));
  SPI.transfer((uint8_t)arg);
  SPI.transfer(crc);
  uint8_t r = 0xFF;
  for (uint8_t i = 0; i < 16; ++i) {
    r = SPI.transfer(0xFF);
    if ((r & 0x80) == 0) break;
  }
  return r;
}

static void sd_spi_end() {
  digitalWrite(PIN_SD_CS, HIGH);
  SPI.transfer(0xFF);
  SPI.endTransaction();
}

static bool sd_mini_init() {
  pinMode(PIN_SD_CS, OUTPUT);
  digitalWrite(PIN_SD_CS, HIGH);
  SPI.begin();
  SPI.beginTransaction(SPISettings(250000UL, MSBFIRST, SPI_MODE0));
  for (uint8_t i = 0; i < 10; ++i) SPI.transfer(0xFF);
  SPI.endTransaction();
  uint8_t r = sd_spi_cmd(0, 0, 0x95);
  sd_spi_end();
  if (r != 0x01) return false;
  r = sd_spi_cmd(8, 0x01AAUL, 0x87);
  for (uint8_t i = 0; i < 4; ++i) SPI.transfer(0xFF);
  sd_spi_end();
  if (r > 0x05) return false;
  for (uint16_t t = 0; t < 500; ++t) {
    sd_spi_cmd(55, 0, 0x65);
    sd_spi_end();
    r = sd_spi_cmd(41, 0x40000000UL, 0x77);
    sd_spi_end();
    if (r == 0x00) return true;
    delay(2);
  }
  return false;
}

static void sd_mini_write_line(const char *line, uint8_t len) {
  uint8_t r = sd_spi_cmd(24, g_sd_log_sector++, 0xFF);
  if (r == 0x00) {
    SPI.transfer(0xFE);
    for (uint16_t i = 0; i < 512; ++i) {
      SPI.transfer(i < len ? (uint8_t)line[i] : (uint8_t)' ');
    }
    SPI.transfer(0xFF);
    SPI.transfer(0xFF);
    for (uint16_t t = 0; t < 2000; ++t) {
      if (SPI.transfer(0xFF) == 0xFF) break;
    }
  }
  sd_spi_end();
}
#endif

static void log_sd_event(const char *event_name, float temp_c, uint8_t heater_pwm) {
  if (!g_sd_ready) return;
#if HAS_ARDUINO_SD
  File f = SD.open("LEVAIN.CSV", FILE_WRITE);
  if (f) {
    f.print(millis() / 1000UL);
    f.print(',');
    f.print(event_name);
    f.print(',');
    f.print(temp_c, 2);
    f.print(',');
    f.println(heater_pwm);
    f.close();
  }
#else
  char line[48];
  int t100 = round_to_int(temp_c * 100.0f);
  int t_frac = t100 % 100;
  if (t_frac < 0) t_frac = -t_frac;
  int n = snprintf(line, sizeof(line), "%lu,%s,%d.%02d,%u\n",
                   millis() / 1000UL, event_name, t100 / 100, t_frac, (unsigned int)heater_pwm);
  if (n > 0) {
    if (n > (int)(sizeof(line) - 1)) n = (int)(sizeof(line) - 1);
    sd_mini_write_line(line, (uint8_t)n);
  }
#endif
}

static bool read_temp_probe(float *out_temp_c, float *out_volts) {
  int raw = analogRead(PIN_TEMP_PROBE);
  float v = ((float)raw / 1023.0f) * VCC_V;
  *out_volts = v;
  if (v < PROBE_V_MIN || v > PROBE_V_MAX) {
    *out_temp_c = NAN;
    return false;
  }
  float r_ntc = R_PULLUP_OHM * (v / (VCC_V - v));
  if (r_ntc <= 10.0f) {
    *out_temp_c = NAN;
    return false;
  }
  float inv_t = (1.0f / T25_K) + ((float)log((double)(r_ntc / NTC_R25_OHM)) / NTC_BETA_K);
  float temp_c = (1.0f / inv_t) - 273.15f;
  if (isnan(temp_c) || temp_c < TEMP_MIN_VALID_C || temp_c > TEMP_MAX_VALID_C) {
    *out_temp_c = NAN;
    return false;
  }
  *out_temp_c = temp_c;
  return true;
}

static void set_heater_pwm(uint8_t pwm) {
  analogWrite(PIN_HEATER, pwm);
}

static void set_fan_pwm(uint8_t pwm) {
  analogWrite(PIN_FAN_PWM, pwm);
}

void setup() {
  pinMode(PIN_HEATER, OUTPUT);
  set_heater_pwm(0); // Safe OFF state at boot

  pinMode(PIN_FAN_PWM, OUTPUT);
  set_fan_pwm(51); // ~20% gentle circulation PWM (reliable start on 4-pin server fan)
  pinMode(PIN_FAN_TACH, INPUT_PULLUP);
  g_tach_prev = (digitalRead(PIN_FAN_TACH) == HIGH);

  pinMode(PIN_DOOR_SWITCH, INPUT_PULLUP);
  pinMode(PIN_FAULT_RESET, INPUT_PULLUP);
  pinMode(PIN_TEMP_PROBE, INPUT);

  Wire.begin();
  g_oled_ready = oled_init();
  if (g_oled_ready) oled_clear();

#if HAS_ARDUINO_SD
  g_sd_ready = SD.begin(PIN_SD_CS);
#else
  g_sd_ready = sd_mini_init();
#endif
  load_eeprom();

  g_boot_ms = millis();
  g_last_loop_ms = g_boot_ms;
  g_last_oled_ms = g_boot_ms;
  g_door_raw_prev = (digitalRead(PIN_DOOR_SWITCH) == HIGH);
  g_door_ajar = g_door_raw_prev;
  g_door_change_ms = g_boot_ms;
  if (g_door_ajar) {
    g_door_ajar_since_ms = g_boot_ms;
  }

  log_sd_event("BOOT", 0.0f, 0);
}

void loop() {
  // Sample fan tach edges continuously
  bool tach_now = (digitalRead(PIN_FAN_TACH) == HIGH);
  if (tach_now && !g_tach_prev) {
    ++g_tach_edges;
  }
  g_tach_prev = tach_now;

  unsigned long now = millis();
  float dt_s = (float)(now - g_last_loop_ms) / 1000.0f;
  if (dt_s < 0.05f) {
    return;
  }
  if (dt_s > 2.0f) dt_s = 2.0f;
  g_last_loop_ms = now;

  // 1. Debounce door ajar switch (HIGH = door open / ajar)
  bool door_raw = (digitalRead(PIN_DOOR_SWITCH) == HIGH);
  if (door_raw != g_door_raw_prev) {
    g_door_raw_prev = door_raw;
    g_door_change_ms = now;
  } else if ((now - g_door_change_ms) >= DOOR_DEBOUNCE_MS) {
    if (door_raw != g_door_ajar) {
      g_door_ajar = door_raw;
      if (g_door_ajar) {
        g_door_ajar_since_ms = now;
        g_door_logged_this_open = false;
      } else if (g_door_logged_this_open) {
        log_sd_event("DOOR_CLOSED", 0.0f, 0);
        g_door_logged_this_open = false;
      }
    }
  }

  // 2. Read temperature probe and perform immediate validity check
  float temp_c = 0.0f;
  float volts = 0.0f;
  bool probe_ok_now = read_temp_probe(&temp_c, &volts);
  bool in_grace = (now - g_boot_ms) < POWER_UP_GRACE_MS;

  // Log door left ajar after hold threshold
  if (g_door_ajar && !g_door_logged_this_open && (now - g_door_ajar_since_ms) >= DOOR_AJAR_LOG_MS) {
    log_sd_event("DOOR_AJAR", probe_ok_now ? temp_c : -99.9f, 0);
    g_door_logged_this_open = true;
  }

  // Debounce probe fault latching after power-up grace
  if (!in_grace) {
    if (!probe_ok_now) {
      if (!g_probe_bad_active) {
        g_probe_bad_active = true;
        g_probe_bad_since_ms = now;
      } else if ((now - g_probe_bad_since_ms) >= PROBE_FAULT_DEBOUNCE && g_latched_fault == FAULT_NONE) {
        g_latched_fault = FAULT_PROBE_RANGE;
        save_eeprom();
        log_sd_event("FAULT_PROBE_RANGE", volts, 0);
      }
    } else {
      g_probe_bad_active = false;
      if (temp_c >= OVERTEMP_TRIP_C && g_latched_fault == FAULT_NONE) {
        g_latched_fault = FAULT_OVERTEMP;
        save_eeprom();
        log_sd_event("FAULT_OVERTEMP", temp_c, 0);
      }
    }
  }

  // 3. Operator Fault Reset button (only clears if fault cause is currently absent)
  bool reset_pressed = (digitalRead(PIN_FAULT_RESET) == LOW);
  if (reset_pressed) {
    if (g_reset_low_since_ms == 0) g_reset_low_since_ms = now;
    if (!g_reset_held && (now - g_reset_low_since_ms) >= RESET_DEBOUNCE_MS) {
      g_reset_held = true;
      if (g_latched_fault != FAULT_NONE && probe_ok_now && temp_c < (OVERTEMP_TRIP_C - 0.5f)) {
        g_latched_fault = FAULT_NONE;
        g_heat_watch_active = false;
        g_heat_watch_energy_j = 0.0f;
        g_integral_c_s = 0.0f;
        save_eeprom();
        log_sd_event("FAULT_RESET", temp_c, 0);
      }
    }
  } else {
    g_reset_low_since_ms = 0;
    g_reset_held = false;
  }

  // 4. Gate heater strictly on immediate probe_ok_now, no latched fault, and not in grace.
  // Door ajar is logged to SD and displayed on OLED without cutting off heating.
  uint8_t heater_pwm = 0;
  if (probe_ok_now && g_latched_fault == FAULT_NONE && !in_grace) {
    if (temp_c >= (g_setpoint_c + 0.25f)) {
      heater_pwm = 0;
      g_integral_c_s = 0.0f;
    } else {
      float err = g_setpoint_c - temp_c;
      // Anti-windup PI control (Kp = 220 PWM/C, Ki = 4.0 PWM/(C*s))
      if (err > -0.25f && err < 1.5f) {
        g_integral_c_s += (err >= 0.0f ? err : 3.0f * err) * dt_s;
        if (g_integral_c_s > 50.0f) g_integral_c_s = 50.0f;
        if (g_integral_c_s < 0.0f) g_integral_c_s = 0.0f;
      } else if (err <= -0.25f) {
        g_integral_c_s = 0.0f;
      }
      float out_f = 220.0f * err + 4.0f * g_integral_c_s;
      // Soft power cap near target to prevent overshoot & limit detached-probe rise across 0.6x mass
      float max_pwm = (err < 0.8f) ? 130.0f : (float)HEATER_PWM_CAP;
      if (out_f < 0.0f) out_f = 0.0f;
      if (out_f > max_pwm) out_f = max_pwm;
      heater_pwm = round_to_u8(out_f);
    }

    // Energy-based detached-probe watchdog: trips if >= 1300 J injected over >= 45 s without >= 0.08 C rise
    if (heater_pwm >= 25 && temp_c < (g_setpoint_c - 0.15f)) {
      float power_w = HEATER_WATTS_NOM * ((float)heater_pwm / 255.0f);
      if (!g_heat_watch_active) {
        g_heat_watch_active = true;
        g_heat_watch_start_ms = now;
        g_heat_watch_start_temp_c = temp_c;
        g_heat_watch_energy_j = power_w * dt_s;
      } else {
        g_heat_watch_energy_j += power_w * dt_s;
        if ((temp_c - g_heat_watch_start_temp_c) >= DETACH_MIN_RISE_C) {
          // Healthy thermal response observed; reset watch window
          g_heat_watch_start_ms = now;
          g_heat_watch_start_temp_c = temp_c;
          g_heat_watch_energy_j = 0.0f;
        } else if ((now - g_heat_watch_start_ms) >= DETACH_MIN_WINDOW_MS &&
                   g_heat_watch_energy_j >= DETACH_MIN_ENERGY_J) {
          g_latched_fault = FAULT_PROBE_DETACHED;
          heater_pwm = 0;
          save_eeprom();
          log_sd_event("FAULT_PROBE_DETACHED", temp_c, 0);
        }
      }
    } else {
      g_heat_watch_active = false;
      g_heat_watch_energy_j = 0.0f;
    }
  } else {
    g_heat_watch_active = false;
    g_heat_watch_energy_j = 0.0f;
    if (!probe_ok_now || g_latched_fault != FAULT_NONE) {
      g_integral_c_s = 0.0f;
    }
  }

  set_heater_pwm(heater_pwm);

  // Fan circulation: gentle 20% PWM normally, 0% when hot (>= 29.70 C) or faulted
  uint8_t fan_pwm = 51;
  if (g_latched_fault != FAULT_NONE || (probe_ok_now && temp_c >= 29.70f)) {
    fan_pwm = 0;
  }
  set_fan_pwm(fan_pwm);

  // Update I2C OLED display & compute fan RPM once per second
  if ((now - g_last_oled_ms) >= OLED_REFRESH_MS) {
    g_fan_rpm = (g_tach_edges * 30U); // 2 pulses/rev -> edges * 60 / 2
    g_tach_edges = 0;
    g_last_oled_ms = now;
    oled_update(probe_ok_now, temp_c, heater_pwm, fan_pwm);
  }
}
