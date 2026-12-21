#include <Arduino.h>
#include <EEPROM.h>
#include <Wire.h>
#include <math.h>

// ============================================================================
// Bento Warmer Cabinet Firmware (ATmega328P / Arduino Uno)
// Target: Hold 62.0 C, daily schedule 11:00-14:00 via DS3231 RTC,
//         120 mm 4-pin PWM fan on Timer1 (25 kHz) + tach monitoring,
//         1.3" 128x64 I2C OLED status display (SH1106/SSD1306 direct Wire).
// ============================================================================

// --- Types declared first so Arduino prototype generation never precedes them ---
enum OperatingMode : uint8_t {
  MODE_AUTO    = 0,
  MODE_MANUAL  = 1,
  MODE_STANDBY = 2
};

enum FaultCode : uint8_t {
  FAULT_NONE           = 0,
  FAULT_PROBE_SHORT    = 1,
  FAULT_PROBE_OPEN     = 2,
  FAULT_OVER_TEMP      = 3,
  FAULT_PROBE_DETACHED = 4, // Probe fell off mass or heater/cutout open
  FAULT_RTC_INVALID    = 5,
  FAULT_FAN_STALL      = 6
};

struct Config {
  int16_t setpoint_dc; // tenths of deg C
  uint8_t on_hr;
  uint8_t on_min;
  uint8_t off_hr;
  uint8_t off_min;
  uint8_t rtc_seen;
  uint8_t mode;
};

struct ButtonState {
  uint8_t pin;
  bool stable;
  bool last_raw;
  uint32_t changed_ms;
};

// --- Pin Assignments (single concrete value per signal) ---
static const uint8_t PIN_TEMP_PROBE = A0; // 10k NTC (B=3950) + 10k pull-up to 5V
static const uint8_t PIN_FAN_TACH   = 2;  // INT0 open-collector tach (10k pull-up)
static const uint8_t PIN_BTN_MODE   = 4;  // Cycle AUTO / MANUAL / STANDBY
static const uint8_t PIN_BTN_UP     = 5;  // Increase setpoint (+1 C)
static const uint8_t PIN_HEATER     = 6;  // SSR-25DA control (+), 10k pull-down
static const uint8_t PIN_BTN_DOWN   = 7;  // Decrease setpoint (-1 C)
static const uint8_t PIN_BTN_RESET  = 8;  // Clear latched fault once cause gone
static const uint8_t PIN_FAN_PWM    = 9;  // Timer1 OC1A 25 kHz PWM to 4-pin fan
static const uint8_t PIN_STATUS_LED = 13; // Onboard/panel fault & heat indicator

// --- I2C Addresses ---
static const uint8_t ADDR_DS3231 = 0x68;
static const uint8_t ADDR_OLED   = 0x3C;

// --- Thermistor Constants (10k @ 25C, B=3950, 10k pullup to 5V) ---
static const float R_PULLUP_OHM     = 10000.0f;
static const float R_NTC_25C_OHM    = 10000.0f;
static const float BETA_K           = 3950.0f;
static const float T_25C_K          = 298.15f;
static const int   ADC_FAULT_LOW    = 31;   // < 0.15 V -> shorted NTC
static const int   ADC_FAULT_HIGH   = 952;  // > 4.65 V -> open NTC

// --- Control & Safety Constants ---
static const float DEFAULT_SETPOINT_C = 62.0f;
static const float MIN_SETPOINT_C     = 50.0f;
static const float MAX_SETPOINT_C     = 68.0f;
static const float OVER_TEMP_CUTOFF_C = 72.0f; // Software ceiling below 75C KSD301

static const uint32_t SSR_WINDOW_MS         = 1000UL;
static const uint32_t SSR_MIN_PULSE_MS      = 20UL;
static const uint32_t PROBE_FAULT_DEB_MS    = 500UL;
static const uint32_t BTN_DEBOUNCE_MS       = 50UL;
static const float    PROGRESS_ENERGY_TARGET = 55.0f;  // Duty-seconds before detached-probe check
static const float    PROGRESS_MIN_RISE_C   = 0.50f;   // Min expected rise over PROGRESS_ENERGY_TARGET
static const float    PROGRESS_DUTY_MIN     = 0.80f;
static const uint32_t FAN_STALL_DEB_MS      = 10000UL; // 10 s grace for fan spin-up
static const uint32_t HEATER_RECENCY_MS     = 60000UL; // Over-temp latch window

// --- EEPROM Map (ATmega328P internal EEPROM, addresses 0x0000..0x000A) ---
static const int      EEPROM_ADDR_MAGIC    = 0x0000; // uint16_t 0x4257 ("BW")
static const int      EEPROM_ADDR_SETPOINT = 0x0002; // int16_t (deci-deg C, e.g. 620)
static const int      EEPROM_ADDR_ON_HR    = 0x0004; // uint8_t default 11
static const int      EEPROM_ADDR_ON_MIN   = 0x0005; // uint8_t default 0
static const int      EEPROM_ADDR_OFF_HR   = 0x0006; // uint8_t default 14
static const int      EEPROM_ADDR_OFF_MIN  = 0x0007; // uint8_t default 0
static const int      EEPROM_ADDR_RTC_SEEN = 0x0008; // uint8_t 1 once DS3231 commissioned
static const int      EEPROM_ADDR_MODE     = 0x0009; // uint8_t 0=AUTO,1=MANUAL,2=STANDBY
static const int      EEPROM_ADDR_CRC      = 0x000A; // uint8_t XOR checksum
static const uint16_t EEPROM_MAGIC_VAL     = 0x4257;

static Config cfg;
static FaultCode latched_fault = FAULT_NONE;

static ButtonState btns[4] = {
  {PIN_BTN_MODE,  HIGH, HIGH, 0},
  {PIN_BTN_UP,    HIGH, HIGH, 0},
  {PIN_BTN_DOWN,  HIGH, HIGH, 0},
  {PIN_BTN_RESET, HIGH, HIGH, 0}
};

// --- Tachometer ISR ---
volatile uint16_t tach_pulses = 0;
void onTachPulse() {
  tach_pulses++;
}

// --- Runtime State ---
static float current_temp_c = 25.0f;
static bool  probe_valid_now = false;
static uint32_t probe_bad_since_ms = 0;
static bool  probe_bad_timing = false;

static float pi_integral = 0.0f;
static float heater_duty = 0.0f; // 0.0 .. 1.0
static uint32_t ssr_window_start_ms = 0;
static uint32_t last_heater_on_ms = 0;
static bool     heater_ever_on = false;
static float    overtemp_entry_c = 0.0f;
static bool     in_overtemp_band = false;

// Filtered dT/dt using 2-sample 1 Hz ring buffer (2 s span, refreshed every 1 s)
static float    d_ring_temp[2] = {25.0f, 25.0f};
static uint8_t  d_ring_idx = 0;
static uint32_t d_last_sample_ms = 0;
static float    temp_rate_c_per_s = 0.0f;

// Thermal progress / detached-probe supervision
static bool     progress_tracking = false;
static float    progress_min_temp_c = 0.0f;
static float    progress_energy_acc = 0.0f; // duty * dt_s

// RTC state
static bool    rtc_present = false;
static bool    rtc_time_valid = false;
static uint8_t rtc_hr = 11, rtc_min = 0, rtc_sec = 0;

// Fan state
static uint16_t fan_rpm = 0;
static uint8_t  fan_pwm_pct = 0;
static uint32_t fan_low_rpm_since_ms = 0;
static bool     fan_stall_timing = false;
static uint32_t last_tach_calc_ms = 0;

// Minimal 5x7 ASCII font (chars 0x20..0x5F) in PROGMEM for OLED
static const uint8_t FONT5X7[][5] PROGMEM = {
  {0x00,0x00,0x00,0x00,0x00}, // space
  {0x00,0x00,0x5F,0x00,0x00}, // bang
  {0x00,0x07,0x00,0x07,0x00}, // quote
  {0x14,0x7F,0x14,0x7F,0x14}, // hash
  {0x24,0x2A,0x7F,0x2A,0x12}, // dollar
  {0x23,0x13,0x08,0x64,0x62}, // percent
  {0x36,0x49,0x55,0x22,0x50}, // amp
  {0x00,0x05,0x03,0x00,0x00}, // apos
  {0x00,0x1C,0x22,0x41,0x00}, // lparen
  {0x00,0x41,0x22,0x1C,0x00}, // rparen
  {0x14,0x08,0x3E,0x08,0x14}, // star
  {0x08,0x08,0x3E,0x08,0x08}, // plus
  {0x00,0x50,0x30,0x00,0x00}, // comma
  {0x08,0x08,0x08,0x08,0x08}, // minus
  {0x00,0x60,0x60,0x00,0x00}, // dot
  {0x20,0x10,0x08,0x04,0x02}, // slash
  {0x3E,0x51,0x49,0x45,0x3E}, // 0
  {0x00,0x42,0x7F,0x40,0x00}, // 1
  {0x42,0x61,0x51,0x49,0x46}, // 2
  {0x21,0x41,0x45,0x4B,0x31}, // 3
  {0x18,0x14,0x12,0x7F,0x10}, // 4
  {0x27,0x45,0x45,0x45,0x39}, // 5
  {0x3C,0x4A,0x49,0x49,0x30}, // 6
  {0x01,0x71,0x09,0x05,0x03}, // 7
  {0x36,0x49,0x49,0x49,0x36}, // 8
  {0x06,0x49,0x49,0x29,0x1E}, // 9
  {0x00,0x36,0x36,0x00,0x00}, // colon
  {0x00,0x56,0x36,0x00,0x00}, // semi
  {0x08,0x14,0x22,0x41,0x00}, // lt
  {0x14,0x14,0x14,0x14,0x14}, // eq
  {0x00,0x41,0x22,0x14,0x08}, // gt
  {0x02,0x01,0x51,0x09,0x06}, // qmark
  {0x32,0x49,0x79,0x41,0x3E}, // at
  {0x7E,0x11,0x11,0x11,0x7E}, // A
  {0x7F,0x49,0x49,0x49,0x36}, // B
  {0x3E,0x41,0x41,0x41,0x22}, // C
  {0x7F,0x41,0x41,0x22,0x1C}, // D
  {0x7F,0x49,0x49,0x49,0x41}, // E
  {0x7F,0x09,0x09,0x09,0x01}, // F
  {0x3E,0x41,0x49,0x49,0x7A}, // G
  {0x7F,0x08,0x08,0x08,0x7F}, // H
  {0x00,0x41,0x7F,0x41,0x00}, // I
  {0x20,0x40,0x41,0x3F,0x01}, // J
  {0x7F,0x08,0x14,0x22,0x41}, // K
  {0x7F,0x40,0x40,0x40,0x40}, // L
  {0x7F,0x02,0x0C,0x02,0x7F}, // M
  {0x7F,0x04,0x08,0x10,0x7F}, // N
  {0x3E,0x41,0x41,0x41,0x3E}, // O
  {0x7F,0x09,0x09,0x09,0x06}, // P
  {0x3E,0x41,0x51,0x21,0x5E}, // Q
  {0x7F,0x09,0x19,0x29,0x46}, // R
  {0x46,0x49,0x49,0x49,0x31}, // S
  {0x01,0x01,0x7F,0x01,0x01}, // T
  {0x3F,0x40,0x40,0x40,0x3F}, // U
  {0x1F,0x20,0x40,0x20,0x1F}, // V
  {0x3F,0x40,0x38,0x40,0x3F}, // W
  {0x63,0x14,0x08,0x14,0x63}, // X
  {0x07,0x08,0x70,0x08,0x07}, // Y
  {0x61,0x51,0x49,0x45,0x43}, // Z
  {0x00,0x7F,0x41,0x41,0x00}, // lbrack
  {0x02,0x04,0x08,0x10,0x20}, // backslash
  {0x00,0x41,0x41,0x7F,0x00}, // rbrack
  {0x04,0x02,0x01,0x02,0x04}, // caret
  {0x40,0x40,0x40,0x40,0x40}  // underscore
};

// --- EEPROM Helpers ---
static uint8_t computeBytesCrc(const uint8_t *p, size_t len) {
  uint8_t crc = 0xA5;
  for (size_t i = 0; i < len; i++) crc ^= p[i];
  return crc;
}

static void saveConfig() {
  EEPROM.put(EEPROM_ADDR_MAGIC, EEPROM_MAGIC_VAL);
  EEPROM.put(EEPROM_ADDR_SETPOINT, cfg.setpoint_dc);
  EEPROM.update(EEPROM_ADDR_ON_HR, cfg.on_hr);
  EEPROM.update(EEPROM_ADDR_ON_MIN, cfg.on_min);
  EEPROM.update(EEPROM_ADDR_OFF_HR, cfg.off_hr);
  EEPROM.update(EEPROM_ADDR_OFF_MIN, cfg.off_min);
  EEPROM.update(EEPROM_ADDR_RTC_SEEN, cfg.rtc_seen);
  EEPROM.update(EEPROM_ADDR_MODE, cfg.mode);
  uint8_t crc = computeBytesCrc(reinterpret_cast<const uint8_t *>(&cfg), sizeof(Config));
  EEPROM.update(EEPROM_ADDR_CRC, crc);
}

static void loadConfig() {
  uint16_t magic = 0;
  EEPROM.get(EEPROM_ADDR_MAGIC, magic);
  Config tmp;
  EEPROM.get(EEPROM_ADDR_SETPOINT, tmp.setpoint_dc);
  tmp.on_hr    = EEPROM.read(EEPROM_ADDR_ON_HR);
  tmp.on_min   = EEPROM.read(EEPROM_ADDR_ON_MIN);
  tmp.off_hr   = EEPROM.read(EEPROM_ADDR_OFF_HR);
  tmp.off_min  = EEPROM.read(EEPROM_ADDR_OFF_MIN);
  tmp.rtc_seen = EEPROM.read(EEPROM_ADDR_RTC_SEEN);
  tmp.mode     = EEPROM.read(EEPROM_ADDR_MODE);
  uint8_t crc  = EEPROM.read(EEPROM_ADDR_CRC);
  uint8_t calc = computeBytesCrc(reinterpret_cast<const uint8_t *>(&tmp), sizeof(Config));

  if (magic == EEPROM_MAGIC_VAL && crc == calc &&
      tmp.setpoint_dc >= (int16_t)(MIN_SETPOINT_C * 10) &&
      tmp.setpoint_dc <= (int16_t)(MAX_SETPOINT_C * 10)) {
    cfg = tmp;
  } else {
    cfg.setpoint_dc = (int16_t)(DEFAULT_SETPOINT_C * 10);
    cfg.on_hr    = 11;
    cfg.on_min   = 0;
    cfg.off_hr   = 14;
    cfg.off_min  = 0;
    cfg.rtc_seen = 0;
    cfg.mode     = MODE_AUTO;
  }
}

// --- DS3231 I2C Driver ---
static uint8_t bcd2bin(uint8_t v) { return (v & 0x0F) + ((v >> 4) * 10); }
static uint8_t bin2bcd(uint8_t v) { return ((v / 10) << 4) | (v % 10); }

static void readDS3231() {
  Wire.beginTransmission(ADDR_DS3231);
  Wire.write(0x00);
  if (Wire.endTransmission() != 0) {
    rtc_present = false;
    rtc_time_valid = false;
    return;
  }
  if (Wire.requestFrom(ADDR_DS3231, (uint8_t)3) != 3) {
    rtc_present = false;
    rtc_time_valid = false;
    return;
  }
  uint8_t s = Wire.read();
  uint8_t m = Wire.read();
  uint8_t h = Wire.read();

  // Check OSF (Oscillator Stop Flag) in status register 0x0F
  Wire.beginTransmission(ADDR_DS3231);
  Wire.write(0x0F);
  uint8_t status = 0x80;
  if (Wire.endTransmission() == 0 && Wire.requestFrom(ADDR_DS3231, (uint8_t)1) == 1) {
    status = Wire.read();
  }

  rtc_present = true;
  rtc_sec = bcd2bin(s & 0x7F);
  rtc_min = bcd2bin(m & 0x7F);
  rtc_hr  = (h & 0x40) ? (bcd2bin(h & 0x1F) + ((h & 0x20) ? 12 : 0)) : bcd2bin(h & 0x3F);
  rtc_time_valid = ((status & 0x80) == 0) && (rtc_hr < 24) && (rtc_min < 60);

  if (cfg.rtc_seen == 0) {
    cfg.rtc_seen = 1;
    saveConfig();
  }
}

static void setDS3231Time(uint8_t hr, uint8_t min, uint8_t sec) {
  Wire.beginTransmission(ADDR_DS3231);
  Wire.write(0x00);
  Wire.write(bin2bcd(sec));
  Wire.write(bin2bcd(min));
  Wire.write(bin2bcd(hr));
  if (Wire.endTransmission() == 0) {
    // Clear OSF bit in 0x0F
    Wire.beginTransmission(ADDR_DS3231);
    Wire.write(0x0F);
    Wire.write(0x00);
    Wire.endTransmission();
    readDS3231();
  }
}

// --- OLED I2C Driver (SH1106 / SSD1306 compatible page write) ---
static bool oled_present = false;

static void oledCmd(uint8_t cmd) {
  Wire.beginTransmission(ADDR_OLED);
  Wire.write(0x00);
  Wire.write(cmd);
  Wire.endTransmission();
}

static void initOled() {
  Wire.beginTransmission(ADDR_OLED);
  if (Wire.endTransmission() != 0) {
    oled_present = false;
    return;
  }
  oled_present = true;
  static const uint8_t init_seq[] = {
    0xAE, 0xD5, 0x80, 0xA8, 0x3F, 0xD3, 0x00, 0x40,
    0x8D, 0x14, 0x20, 0x00, 0xA1, 0xC8, 0xDA, 0x12,
    0x81, 0xCF, 0xD9, 0xF1, 0xDB, 0x40, 0xA4, 0xA6, 0xAF
  };
  for (size_t i = 0; i < sizeof(init_seq); i++) {
    oledCmd(init_seq[i]);
  }
  // Clear all 8 pages so unused lines show no power-up snow
  for (uint8_t p = 0; p < 8; p++) {
    oledCmd(0xB0 | p);
    oledCmd(0x00);
    oledCmd(0x10);
    for (uint8_t chunk = 0; chunk < 11; chunk++) {
      Wire.beginTransmission(ADDR_OLED);
      Wire.write(0x40);
      for (uint8_t b = 0; b < 12; b++) Wire.write(0x00);
      Wire.endTransmission();
    }
  }
}

static void oledPrintLine(uint8_t page, const char *text) {
  if (!oled_present || page > 7) return;
  oledCmd(0xB0 | page);
  oledCmd(0x02); // Col offset 2 (fits SH1106 132x64 and SSD1306 128x64)
  oledCmd(0x10);
  uint8_t col = 0;
  for (size_t i = 0; text[i] && col < 21; i++, col++) {
    char ch = text[i];
    if (ch >= 'a' && ch <= 'z') ch -= 32;
    uint8_t idx = (ch >= 0x20 && ch <= 0x5F) ? (uint8_t)(ch - 0x20) : 0;
    Wire.beginTransmission(ADDR_OLED);
    Wire.write(0x40);
    for (uint8_t k = 0; k < 5; k++) Wire.write(pgm_read_byte(&FONT5X7[idx][k]));
    Wire.write(0x00);
    Wire.endTransmission();
  }
  while (col < 21) {
    Wire.beginTransmission(ADDR_OLED);
    Wire.write(0x40);
    for (uint8_t k = 0; k < 6; k++) Wire.write(0x00);
    Wire.endTransmission();
    col++;
  }
}

// --- Timer1 25 kHz PWM for 4-Pin Server Fan ---
static void initFanPwm25kHz() {
  pinMode(PIN_FAN_PWM, OUTPUT);
  TCCR1A = _BV(COM1A1) | _BV(WGM11);
  TCCR1B = _BV(WGM13) | _BV(WGM12) | _BV(CS10); // prescaler = 1
  ICR1   = 639; // 16 MHz / (639 + 1) = 25.0 kHz
  OCR1A  = 0;
}

static void setFanPwmPercent(uint8_t pct) {
  if (pct > 100) pct = 100;
  fan_pwm_pct = pct;
  OCR1A = (uint16_t)(((uint32_t)pct * 639UL) / 100UL);
}

// --- NTC Temperature Read & Immediate Gate ---
static bool readAndValidateProbe(int &raw_out, float &temp_c_out) {
  int raw = analogRead(PIN_TEMP_PROBE);
  raw_out = raw;
  if (raw <= ADC_FAULT_LOW || raw >= ADC_FAULT_HIGH) {
    return false;
  }
  float r_ntc = R_PULLUP_OHM * (float)raw / (1023.0f - (float)raw);
  float inv_t = (1.0f / T_25C_K) + (logf(r_ntc / R_NTC_25C_OHM) / BETA_K);
  temp_c_out = (1.0f / inv_t) - 273.15f;
  if (temp_c_out < -20.0f || temp_c_out > 125.0f) return false;
  return true;
}

static bool isWithinScheduleWindow() {
  uint16_t now_m = (uint16_t)rtc_hr * 60U + rtc_min;
  uint16_t on_m  = (uint16_t)cfg.on_hr * 60U + cfg.on_min;
  uint16_t off_m = (uint16_t)cfg.off_hr * 60U + cfg.off_min;
  if (on_m <= off_m) {
    return (now_m >= on_m && now_m < off_m);
  }
  return (now_m >= on_m || now_m < off_m);
}

// --- Button Debouncer ---
static bool checkButtonPressed(uint8_t idx, uint32_t now_ms) {
  ButtonState &b = btns[idx];
  bool raw = digitalRead(b.pin);
  if (raw != b.last_raw) {
    b.last_raw = raw;
    b.changed_ms = now_ms;
  }
  if ((now_ms - b.changed_ms) >= BTN_DEBOUNCE_MS && raw != b.stable) {
    b.stable = raw;
    if (b.stable == LOW) return true;
  }
  return false;
}

// --- Non-blocking Serial Commissioning Commands ---
static void processSerial() {
  static char line[32];
  static uint8_t pos = 0;
  while (Serial.available() > 0) {
    char c = (char)Serial.read();
    if (c == '\r' || c == '\n') {
      line[pos] = '\0';
      if (pos > 0) {
        unsigned a = 0, b = 0, s = 0;
        if (sscanf(line, "TIME %u:%u:%u", &a, &b, &s) == 3 && a < 24 && b < 60 && s < 60) {
          setDS3231Time((uint8_t)a, (uint8_t)b, (uint8_t)s);
          if (latched_fault == FAULT_RTC_INVALID && rtc_time_valid) {
            latched_fault = FAULT_NONE;
          }
          Serial.println(F("OK TIME"));
        } else if (sscanf(line, "ON %u:%u", &a, &b) == 2 && a < 24 && b < 60) {
          cfg.on_hr = (uint8_t)a; cfg.on_min = (uint8_t)b; saveConfig();
          Serial.println(F("OK ON"));
        } else if (sscanf(line, "OFF %u:%u", &a, &b) == 2 && a < 24 && b < 60) {
          cfg.off_hr = (uint8_t)a; cfg.off_min = (uint8_t)b; saveConfig();
          Serial.println(F("OK OFF"));
        }
      }
      pos = 0;
    } else if (pos < sizeof(line) - 1) {
      line[pos++] = c;
    }
  }
}

void setup() {
  pinMode(PIN_HEATER, OUTPUT);
  digitalWrite(PIN_HEATER, LOW);
  pinMode(PIN_STATUS_LED, OUTPUT);
  digitalWrite(PIN_STATUS_LED, LOW);

  pinMode(PIN_BTN_MODE,  INPUT_PULLUP);
  pinMode(PIN_BTN_UP,    INPUT_PULLUP);
  pinMode(PIN_BTN_DOWN,  INPUT_PULLUP);
  pinMode(PIN_BTN_RESET, INPUT_PULLUP);
  pinMode(PIN_FAN_TACH,  INPUT_PULLUP);

  Serial.begin(9600);
  Wire.begin();
#ifdef WIRE_HAS_TIMEOUT
  Wire.setWireTimeout(3000, true);
#endif

  loadConfig();
  initFanPwm25kHz();
  attachInterrupt(digitalPinToInterrupt(PIN_FAN_TACH), onTachPulse, FALLING);

  readDS3231();
  initOled();

  uint32_t now_ms = millis();
  ssr_window_start_ms = now_ms;
  last_tach_calc_ms = now_ms;
  d_last_sample_ms = now_ms;

  int r0 = 0; float t0 = 25.0f;
  if (readAndValidateProbe(r0, t0)) {
    current_temp_c = t0;
    for (uint8_t i = 0; i < 2; i++) d_ring_temp[i] = t0;
  }
}

void loop() {
  static uint32_t last_ctrl_ms = 0;
  static uint32_t last_rtc_ms  = 0;
  static uint32_t last_ui_ms   = 0;
  uint32_t now_ms = millis();

  processSerial();

  // 1. Always read & validate temp probe first; immediately gate heater if invalid or over-temp
  int raw_adc = 0;
  float meas_c = 0.0f;
  probe_valid_now = readAndValidateProbe(raw_adc, meas_c);

  if (!probe_valid_now) {
    digitalWrite(PIN_HEATER, LOW);
    heater_duty = 0.0f;
    if (!probe_bad_timing) {
      probe_bad_timing = true;
      probe_bad_since_ms = now_ms;
    } else if ((now_ms - probe_bad_since_ms) >= PROBE_FAULT_DEB_MS && latched_fault == FAULT_NONE) {
      latched_fault = (raw_adc <= ADC_FAULT_LOW) ? FAULT_PROBE_SHORT : FAULT_PROBE_OPEN;
    }
  } else {
    probe_bad_timing = false;
    current_temp_c = meas_c;
    if (current_temp_c >= OVER_TEMP_CUTOFF_C) {
      digitalWrite(PIN_HEATER, LOW);
      heater_duty = 0.0f;
      if (!in_overtemp_band) {
        in_overtemp_band = true;
        overtemp_entry_c = current_temp_c;
      }
      // Latch over-temp fault only if our heater was previously commanded ON
      // (a healthy hot-start >= 72 C simply keeps heater OFF and cools to 62 C)
      bool heater_recent = heater_ever_on && ((now_ms - last_heater_on_ms) <= HEATER_RECENCY_MS);
      bool runaway_after_heat = heater_ever_on && (current_temp_c > (overtemp_entry_c + 0.6f));
      if (latched_fault == FAULT_NONE && (heater_recent || runaway_after_heat)) {
        latched_fault = FAULT_OVER_TEMP;
      }
    } else {
      in_overtemp_band = false;
    }
  }

  // 2. Buttons (debounced)
  if (checkButtonPressed(0, now_ms)) {
    cfg.mode = (cfg.mode + 1) % 3;
    saveConfig();
  }
  if (checkButtonPressed(1, now_ms)) {
    if (cfg.setpoint_dc < (int16_t)(MAX_SETPOINT_C * 10)) {
      cfg.setpoint_dc += 10;
      saveConfig();
    }
  }
  if (checkButtonPressed(2, now_ms)) {
    if (cfg.setpoint_dc > (int16_t)(MIN_SETPOINT_C * 10)) {
      cfg.setpoint_dc -= 10;
      saveConfig();
    }
  }
  if (checkButtonPressed(3, now_ms)) {
    // Fault reset only clears once cause is gone
    if (latched_fault != FAULT_NONE && probe_valid_now && current_temp_c < (OVER_TEMP_CUTOFF_C - 3.0f)) {
      if (latched_fault != FAULT_RTC_INVALID || (rtc_present && rtc_time_valid)) {
        latched_fault = FAULT_NONE;
        progress_tracking = false;
        fan_stall_timing = false;
        pi_integral = 0.0f;
      }
    }
  }

  // 3. Control Step (every 200 ms)
  if ((now_ms - last_ctrl_ms) >= 200UL) {
    float dt_s = (float)(now_ms - last_ctrl_ms) / 1000.0f;
    last_ctrl_ms = now_ms;

    // 2 s dT/dt window refreshed every 1 s via ring buffer
    if ((now_ms - d_last_sample_ms) >= 1000UL && probe_valid_now) {
      d_last_sample_ms += 1000UL;
      if ((now_ms - d_last_sample_ms) >= 1000UL) d_last_sample_ms = now_ms;
      float oldest = d_ring_temp[d_ring_idx];
      d_ring_temp[d_ring_idx] = current_temp_c;
      d_ring_idx ^= 1;
      temp_rate_c_per_s = (current_temp_c - oldest) / 2.0f;
    }

    if ((now_ms - last_rtc_ms) >= 1000UL) {
      last_rtc_ms = now_ms;
      readDS3231();
      if (cfg.rtc_seen && (!rtc_present || !rtc_time_valid) && cfg.mode == MODE_AUTO) {
        if (latched_fault == FAULT_NONE) latched_fault = FAULT_RTC_INVALID;
      }
    }

    // Decide whether heating is demanded
    bool heat_demand = false;
    if (latched_fault == FAULT_NONE && probe_valid_now) {
      if (cfg.mode == MODE_MANUAL) {
        heat_demand = true;
      } else if (cfg.mode == MODE_AUTO) {
        if (rtc_present && rtc_time_valid) {
          heat_demand = isWithinScheduleWindow();
        } else if (!cfg.rtc_seen) {
          // Bare-MCU / uncommissioned bench test mode (no RTC attached)
          heat_demand = true;
        }
      }
    }

    float setpoint_c = (float)cfg.setpoint_dc / 10.0f;
    if (heat_demand && current_temp_c < OVER_TEMP_CUTOFF_C) {
      float err = setpoint_c - current_temp_c;
      float p_term = 0.25f * err;
      float d_term = -0.50f * temp_rate_c_per_s;
      float pre_u = p_term + pi_integral + d_term;

      // Conditional anti-windup: integrate only near setpoint, not saturated,
      // and don't wind up positively while temperature is already rising fast
      if (fabsf(err) < 2.5f) {
        bool sat_hi = (pre_u >= 0.98f && err > 0.0f);
        bool sat_lo = (pre_u <= 0.02f && err < 0.0f);
        bool fast_climb = (err > 0.0f && temp_rate_c_per_s >= 0.12f);
        if (!sat_hi && !sat_lo && !fast_climb) {
          pi_integral += 0.0050f * err * dt_s;
          if (pi_integral > 0.28f) pi_integral = 0.28f;
          if (pi_integral < 0.00f) pi_integral = 0.00f;
        }
      }

      float u = p_term + pi_integral + d_term;
      if (u > 1.0f) u = 1.0f;
      if (u < 0.0f) u = 0.0f;
      heater_duty = u;
      if (heater_duty > 0.05f) {
        heater_ever_on = true;
        last_heater_on_ms = now_ms;
      }
    } else {
      heater_duty = 0.0f;
      if (!heat_demand) pi_integral = 0.0f;
    }

    // Fan speed control: 45% during ramp-up, 30% during hold, 60% cooling if hot
    if (latched_fault != FAULT_NONE) {
      setFanPwmPercent(current_temp_c > 45.0f ? 60 : 0);
    } else if (heat_demand) {
      if (current_temp_c > setpoint_c + 2.0f) setFanPwmPercent(60);
      else if (current_temp_c < setpoint_c - 3.0f) setFanPwmPercent(45);
      else setFanPwmPercent(30);
    } else {
      setFanPwmPercent(current_temp_c > 42.0f ? 25 : 0);
    }

    // Detached-probe / open-heater supervision
    if (heat_demand && latched_fault == FAULT_NONE &&
        current_temp_c < (setpoint_c - 3.0f) && heater_duty >= PROGRESS_DUTY_MIN) {
      if (!progress_tracking) {
        progress_tracking = true;
        progress_min_temp_c = current_temp_c;
        progress_energy_acc = 0.0f;
      }
      if (current_temp_c < progress_min_temp_c) {
        progress_min_temp_c = current_temp_c;
      }
      progress_energy_acc += heater_duty * dt_s;
      if (progress_energy_acc >= PROGRESS_ENERGY_TARGET) {
        if ((current_temp_c - progress_min_temp_c) < PROGRESS_MIN_RISE_C) {
          latched_fault = FAULT_PROBE_DETACHED;
          heater_duty = 0.0f;
        } else {
          progress_min_temp_c = current_temp_c;
          progress_energy_acc = 0.0f;
        }
      }
    } else {
      progress_tracking = false;
      progress_energy_acc = 0.0f;
    }

    // Fan tach calculation & stall supervision (2 pulses/rev)
    if ((now_ms - last_tach_calc_ms) >= 1000UL) {
      noInterrupts();
      uint16_t pulses = tach_pulses;
      tach_pulses = 0;
      interrupts();
      uint32_t dt_ms = now_ms - last_tach_calc_ms;
      last_tach_calc_ms = now_ms;
      fan_rpm = (uint16_t)(((uint32_t)pulses * 30000UL) / (dt_ms > 0 ? dt_ms : 1000UL));

      if (fan_pwm_pct >= 25 && cfg.rtc_seen && fan_rpm < 300) {
        if (!fan_stall_timing) {
          fan_stall_timing = true;
          fan_low_rpm_since_ms = now_ms;
        } else if ((now_ms - fan_low_rpm_since_ms) >= FAN_STALL_DEB_MS && latched_fault == FAULT_NONE) {
          latched_fault = FAULT_FAN_STALL;
          heater_duty = 0.0f;
        }
      } else {
        fan_stall_timing = false;
      }
    }
  }

  // 4. Time-Proportioned SSR Output (1000 ms window)
  uint32_t win_elapsed = now_ms - ssr_window_start_ms;
  if (win_elapsed >= SSR_WINDOW_MS) {
    ssr_window_start_ms += SSR_WINDOW_MS;
    win_elapsed = now_ms - ssr_window_start_ms;
  }
  uint32_t on_ms = (uint32_t)(heater_duty * (float)SSR_WINDOW_MS);
  if (on_ms < SSR_MIN_PULSE_MS) on_ms = 0;
  if (on_ms > (SSR_WINDOW_MS - SSR_MIN_PULSE_MS)) on_ms = SSR_WINDOW_MS;

  bool ssr_on = (latched_fault == FAULT_NONE) && probe_valid_now && (win_elapsed < on_ms);
  digitalWrite(PIN_HEATER, ssr_on ? HIGH : LOW);
  digitalWrite(PIN_STATUS_LED, (latched_fault != FAULT_NONE) ? ((now_ms / 250UL) % 2) : ssr_on);

  // 5. OLED Display Update (every 500 ms)
  if (oled_present && (now_ms - last_ui_ms) >= 500UL) {
    last_ui_ms = now_ms;
    char buf[22];
    int t10 = (int)(current_temp_c * 10.0f);
    int t_frac = t10 % 10;
    if (t_frac < 0) t_frac = -t_frac;
    snprintf(buf, sizeof(buf), "BENTO WARMER %02u:%02u", rtc_hr, rtc_min);
    oledPrintLine(0, buf);
    snprintf(buf, sizeof(buf), "TEMP:%3d.%1dC SET:%2dC", t10 / 10, t_frac, cfg.setpoint_dc / 10);
    oledPrintLine(2, buf);
    const char *mstr = (cfg.mode == MODE_AUTO) ? "AUTO 11-14" : ((cfg.mode == MODE_MANUAL) ? "MANUAL ON " : "STANDBY   ");
    snprintf(buf, sizeof(buf), "MODE:%s", mstr);
    oledPrintLine(4, buf);
    if (latched_fault != FAULT_NONE) {
      static const char * const FAULT_LABELS[] = {
        "OK", "PROBE SHORT", "PROBE OPEN", "OVER TEMP",
        "PROBE DETACH", "SET RTC TIME", "FAN STALL"
      };
      const char *fl = (latched_fault <= FAULT_FAN_STALL) ? FAULT_LABELS[latched_fault] : "FAULT";
      snprintf(buf, sizeof(buf), "FLT:%-12s RST", fl);
    } else {
      snprintf(buf, sizeof(buf), "HTR:%3u%% FAN:%4uRPM", (unsigned)(heater_duty * 100.0f), fan_rpm);
    }
    oledPrintLine(6, buf);
  }
}
