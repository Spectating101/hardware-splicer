/*
 * Tempeh Starter Box Firmware (ATmega328P / Arduino Uno compatible)
 *
 * Requirements:
 * - Maintain fermentation box >= 31.0 C (target 35.0 C) across 0.6x-1.6x mass/loss.
 * - Circulation fan 25 kHz PWM control on D9 (Timer 1, inverting NDS331N driver).
 * - 0.96" I2C OLED status display (SSD1315 at 0x3C) via <Wire.h> with 5x7 font readout.
 * - Daily 06:00 AM start via DS3231 RTC (0x68) alarm + power-on auto-run + Serial setup.
 * - Lid-open detection (D2, debounced) -> flash red status LED (D5) at 2 Hz.
 * - Sensor fault protection:
 *   * Out-of-range ADC (< 30 or > 962) or temp (< 5.0 C or > 90.0 C): immediate heater OFF,
 *     debounced 300 ms latch after 500 ms power-up grace.
 *   * Detached/stuck probe or open-heater (K2 fuse) watchdog: when temp < target - 1.0 C
 *     and duty >= 65%, track delivered heat; if 60 full-power-seconds produce < 0.35 C
 *     rise, latch fault & cut heater OFF.
 *   * Operator reset button (D3) clears latched fault only once fault cause is gone.
 * - EEPROM persistence (addresses 0x00..0x08) for working setpoint & schedule settings.
 */

#include <Wire.h>
#include <EEPROM.h>
#include <avr/pgmspace.h>
#include <math.h>
#include <stdlib.h>
#include <string.h>

// Pin definitions (matched to design/machine.json controller.pins)
static const uint8_t PIN_HEATER     = 4;
static const uint8_t PIN_TEMP_PROBE = A0;
static const uint8_t PIN_FAN_PWM    = 9;
static const uint8_t PIN_LID_SW     = 2;
static const uint8_t PIN_STATUS_RED = 5;
static const uint8_t PIN_BTN_RESET  = 3;
static const uint8_t PIN_RTC_INT    = 6;

// I2C addresses
static const uint8_t ADDR_OLED = 0x3C;
static const uint8_t ADDR_RTC  = 0x68;

// NTC thermistor constants (MF52A103F3950, 10k @ 25C, B=3950, 10k pull-up to 5.0V)
static const float R_PULLUP_OHM  = 10000.0f;
static const float R_NOMINAL_OHM = 10000.0f;
static const float T_NOMINAL_K   = 298.15f;
static const float BETA_K        = 3950.0f;

// Valid ADC and temperature operating window (gates heater immediately if violated)
static const int   ADC_MIN_VALID    = 30;    // ~0.15 V (short to GND)
static const int   ADC_MAX_VALID    = 962;   // ~4.70 V (open / broken wire)
static const float TEMP_MIN_VALID_C = 5.0f;
static const float TEMP_MAX_VALID_C = 90.0f;

// Control parameters
static const float DEFAULT_TARGET_C    = 35.0f;
static const float PROP_BAND_C         = 3.0f;
static const float KI_PER_S            = 0.012f;
static const float PI_INTEGRAL_MAX     = 0.50f;
static const uint32_t SSR_WINDOW_MS    = 2000UL;
static const uint32_t POWERUP_GRACE_MS = 500UL;
static const uint32_t FAULT_DEBOUNCE_MS  = 300UL;
static const uint32_t SWITCH_DEBOUNCE_MS = 50UL;
static const float WATCHDOG_ENERGY_S   = 60.0f;
static const float WATCHDOG_MIN_RISE_C = 0.35f;

// EEPROM layout
static const int EE_ADDR_MAGIC   = 0x00;
static const int EE_ADDR_TARGET  = 0x02; // float (4 bytes)
static const int EE_ADDR_SCHED_H = 0x06; // uint8_t (default 6)
static const int EE_ADDR_SCHED_M = 0x07; // uint8_t (default 0)
static const int EE_ADDR_CSUM    = 0x08; // uint8_t
static const uint8_t EE_MAGIC    = 0xA5;

enum FaultCode : uint8_t {
  FAULT_NONE = 0,
  FAULT_PROBE_RANGE = 1,
  FAULT_PROBE_DETACHED = 2
};

// State variables
static float target_temp_c = DEFAULT_TARGET_C;
static uint8_t sched_hour = 6;
static uint8_t sched_min = 0;

static bool incubation_active = true; // Auto-run on power-up; also triggered daily at 06:00 by DS3231
static FaultCode latched_fault = FAULT_NONE;
static uint32_t bad_probe_since_ms = 0;
static bool bad_probe_timing = false;

static float pi_integral = 0.0f;
static uint32_t last_loop_ms = 0;
static uint32_t window_start_ms = 0;
static float current_duty = 0.0f;
static bool heater_state = false;

// Watchdog for stuck/fallen-off probe or open heater circuit
static bool wd_armed = false;
static float wd_baseline_c = 0.0f;
static float wd_energy_s = 0.0f;

// Debounced switch states
static bool lid_open = false;
static uint8_t lid_last_raw = HIGH;
static uint32_t lid_last_change_ms = 0;

static bool btn_pressed = false;
static uint8_t btn_last_raw = HIGH;
static uint32_t btn_last_change_ms = 0;
static uint32_t btn_press_start_ms = 0;
static bool btn_long_handled = false;

// Display & RTC state
static bool oled_present = false;
static bool rtc_present = false;
static uint32_t last_oled_ms = 0;
static uint32_t last_rtc_ms = 0;
static uint8_t rtc_hour = 6;
static uint8_t rtc_min = 0;

// Non-blocking Serial command buffer
static char ser_buf[24];
static uint8_t ser_len = 0;

// Compact 5x7 font in PROGMEM: ' ', '-', '.', ':', '0'-'9', 'A'-'Z'
static const uint8_t FONT_5X7[40][5] PROGMEM = {
  {0x00, 0x00, 0x00, 0x00, 0x00}, //  0: ' '
  {0x08, 0x08, 0x08, 0x08, 0x08}, //  1: '-'
  {0x00, 0x60, 0x60, 0x00, 0x00}, //  2: '.'
  {0x00, 0x36, 0x36, 0x00, 0x00}, //  3: ':'
  {0x3E, 0x51, 0x49, 0x45, 0x3E}, //  4: '0'
  {0x00, 0x42, 0x7F, 0x40, 0x00}, //  5: '1'
  {0x42, 0x61, 0x51, 0x49, 0x46}, //  6: '2'
  {0x21, 0x41, 0x45, 0x4B, 0x31}, //  7: '3'
  {0x18, 0x14, 0x12, 0x7F, 0x10}, //  8: '4'
  {0x27, 0x45, 0x45, 0x45, 0x39}, //  9: '5'
  {0x3C, 0x4A, 0x49, 0x49, 0x30}, // 10: '6'
  {0x01, 0x71, 0x09, 0x05, 0x03}, // 11: '7'
  {0x36, 0x49, 0x49, 0x49, 0x36}, // 12: '8'
  {0x06, 0x49, 0x49, 0x29, 0x1E}, // 13: '9'
  {0x7E, 0x11, 0x11, 0x11, 0x7E}, // 14: 'A'
  {0x7F, 0x49, 0x49, 0x49, 0x36}, // 15: 'B'
  {0x3E, 0x41, 0x41, 0x41, 0x22}, // 16: 'C'
  {0x7F, 0x41, 0x41, 0x22, 0x1C}, // 17: 'D'
  {0x7F, 0x49, 0x49, 0x49, 0x41}, // 18: 'E'
  {0x7F, 0x09, 0x09, 0x09, 0x01}, // 19: 'F'
  {0x3E, 0x41, 0x49, 0x49, 0x7A}, // 20: 'G'
  {0x7F, 0x08, 0x08, 0x08, 0x7F}, // 21: 'H'
  {0x00, 0x41, 0x7F, 0x41, 0x00}, // 22: 'I'
  {0x20, 0x40, 0x41, 0x3F, 0x01}, // 23: 'J'
  {0x7F, 0x08, 0x14, 0x22, 0x41}, // 24: 'K'
  {0x7F, 0x40, 0x40, 0x40, 0x40}, // 25: 'L'
  {0x7F, 0x02, 0x0C, 0x02, 0x7F}, // 26: 'M'
  {0x7F, 0x04, 0x08, 0x10, 0x7F}, // 27: 'N'
  {0x3E, 0x41, 0x41, 0x41, 0x3E}, // 28: 'O'
  {0x7F, 0x09, 0x09, 0x09, 0x06}, // 29: 'P'
  {0x3E, 0x41, 0x51, 0x21, 0x5E}, // 30: 'Q'
  {0x7F, 0x09, 0x19, 0x29, 0x46}, // 31: 'R'
  {0x46, 0x49, 0x49, 0x49, 0x31}, // 32: 'S'
  {0x01, 0x01, 0x7F, 0x01, 0x01}, // 33: 'T'
  {0x3F, 0x40, 0x40, 0x40, 0x3F}, // 34: 'U'
  {0x1F, 0x20, 0x40, 0x20, 0x1F}, // 35: 'V'
  {0x3F, 0x40, 0x38, 0x40, 0x3F}, // 36: 'W'
  {0x63, 0x14, 0x08, 0x14, 0x63}, // 37: 'X'
  {0x07, 0x08, 0x70, 0x08, 0x07}, // 38: 'Y'
  {0x61, 0x51, 0x49, 0x45, 0x43}  // 39: 'Z'
};

static uint8_t fontIndex(char ch) {
  if (ch == '-') return 1;
  if (ch == '.') return 2;
  if (ch == ':') return 3;
  if (ch >= '0' && ch <= '9') return (uint8_t)(4 + (ch - '0'));
  if (ch >= 'A' && ch <= 'Z') return (uint8_t)(14 + (ch - 'A'));
  if (ch >= 'a' && ch <= 'z') return (uint8_t)(14 + (ch - 'a'));
  return 0;
}

static uint8_t calcCsum(float t, uint8_t h, uint8_t m) {
  const uint8_t *p = reinterpret_cast<const uint8_t *>(&t);
  return (uint8_t)(EE_MAGIC ^ p[0] ^ p[1] ^ p[2] ^ p[3] ^ h ^ m);
}

static void saveSettings() {
  EEPROM.update(EE_ADDR_MAGIC, EE_MAGIC);
  EEPROM.put(EE_ADDR_TARGET, target_temp_c);
  EEPROM.update(EE_ADDR_SCHED_H, sched_hour);
  EEPROM.update(EE_ADDR_SCHED_M, sched_min);
  EEPROM.update(EE_ADDR_CSUM, calcCsum(target_temp_c, sched_hour, sched_min));
}

static void loadSettings() {
  if (EEPROM.read(EE_ADDR_MAGIC) == EE_MAGIC) {
    float t = DEFAULT_TARGET_C;
    EEPROM.get(EE_ADDR_TARGET, t);
    uint8_t h = EEPROM.read(EE_ADDR_SCHED_H);
    uint8_t m = EEPROM.read(EE_ADDR_SCHED_M);
    uint8_t csum = EEPROM.read(EE_ADDR_CSUM);
    if (csum == calcCsum(t, h, m) && t >= 31.5f && t <= 40.0f && h < 24 && m < 60) {
      target_temp_c = t;
      sched_hour = h;
      sched_min = m;
      return;
    }
  }
  target_temp_c = DEFAULT_TARGET_C;
  sched_hour = 6;
  sched_min = 0;
  saveSettings();
}

static uint8_t bcd2bin(uint8_t v) {
  return (v & 0x0F) + ((v >> 4) * 10);
}

static uint8_t bin2bcd(uint8_t v) {
  return ((v / 10) << 4) | (v % 10);
}

static void armRTCAlarm1() {
  if (!rtc_present) return;
  // Configure Alarm 1 for daily sched_hour:sched_min:00 (A1M1=0, A1M2=0, A1M3=0, A1M4=1)
  Wire.beginTransmission(ADDR_RTC);
  Wire.write(0x07);
  Wire.write(bin2bcd(0));
  Wire.write(bin2bcd(sched_min));
  Wire.write(bin2bcd(sched_hour));
  Wire.write(0x80);
  Wire.endTransmission();

  // Enable Alarm 1 interrupt (INTCN=1, A1IE=1) in control register 0x0E
  Wire.beginTransmission(ADDR_RTC);
  Wire.write(0x0E);
  Wire.write(0x05);
  Wire.endTransmission();

  // Clear any pending Alarm 1 flag in status register 0x0F
  Wire.beginTransmission(ADDR_RTC);
  Wire.write(0x0F);
  Wire.write(0x00);
  Wire.endTransmission();
}

static void initRTC() {
  Wire.beginTransmission(ADDR_RTC);
  if (Wire.endTransmission() != 0) {
    rtc_present = false;
    return;
  }
  rtc_present = true;
  armRTCAlarm1();
}

static void setRTCTime(uint8_t hh, uint8_t mm, uint8_t ss) {
  rtc_hour = hh;
  rtc_min = mm;
  if (!rtc_present) return;
  Wire.beginTransmission(ADDR_RTC);
  Wire.write(0x00);
  Wire.write(bin2bcd(ss));
  Wire.write(bin2bcd(mm));
  Wire.write(bin2bcd(hh)); // 24h mode (bit 6 = 0)
  Wire.endTransmission();
}

static void pollRTC(uint32_t now_ms) {
  if (!rtc_present) return;
  if (now_ms - last_rtc_ms < 1000UL) return;
  last_rtc_ms = now_ms;

  // Read minutes & hours
  Wire.beginTransmission(ADDR_RTC);
  Wire.write(0x01);
  if (Wire.endTransmission() == 0 && Wire.requestFrom(ADDR_RTC, (uint8_t)2) == 2) {
    rtc_min = bcd2bin(Wire.read() & 0x7F);
    rtc_hour = bcd2bin(Wire.read() & 0x3F);
  }

  // Check Alarm 1 flag in status register 0x0F
  Wire.beginTransmission(ADDR_RTC);
  Wire.write(0x0F);
  if (Wire.endTransmission() == 0 && Wire.requestFrom(ADDR_RTC, (uint8_t)1) == 1) {
    uint8_t stat = Wire.read();
    if ((stat & 0x01) || (digitalRead(PIN_RTC_INT) == LOW)) {
      incubation_active = true;
      Wire.beginTransmission(ADDR_RTC);
      Wire.write(0x0F);
      Wire.write((uint8_t)(stat & ~0x01));
      Wire.endTransmission();
    }
  }
}

static void oledCmd(uint8_t cmd) {
  Wire.beginTransmission(ADDR_OLED);
  Wire.write(0x00);
  Wire.write(cmd);
  Wire.endTransmission();
}

static void oledSetWindow(uint8_t col, uint8_t page) {
  oledCmd(0x21); oledCmd(col); oledCmd(127);
  oledCmd(0x22); oledCmd(page); oledCmd(page);
}

static void oledClear() {
  for (uint8_t page = 0; page < 8; page++) {
    oledSetWindow(0, page);
    for (uint8_t chunk = 0; chunk < 8; chunk++) {
      Wire.beginTransmission(ADDR_OLED);
      Wire.write(0x40);
      for (uint8_t i = 0; i < 16; i++) Wire.write(0x00);
      Wire.endTransmission();
    }
  }
}

static void oledDrawLine(uint8_t page, const char *s) {
  oledSetWindow(0, page);
  // 21 characters * 6 px = 126 columns; send 3 chars (18 data bytes) per I2C packet (< 32-byte Wire buffer)
  uint8_t idx = 0;
  bool ended = false;
  for (uint8_t blk = 0; blk < 7; blk++) {
    Wire.beginTransmission(ADDR_OLED);
    Wire.write(0x40);
    for (uint8_t c = 0; c < 3; c++) {
      char ch = ' ';
      if (!ended) {
        if (s[idx] == '\0') ended = true;
        else ch = s[idx++];
      }
      uint8_t fi = fontIndex(ch);
      for (uint8_t col = 0; col < 5; col++) {
        Wire.write(pgm_read_byte(&FONT_5X7[fi][col]));
      }
      Wire.write(0x00);
    }
    Wire.endTransmission();
  }
}

static void initOLED() {
  Wire.beginTransmission(ADDR_OLED);
  if (Wire.endTransmission() != 0) {
    oled_present = false;
    return;
  }
  oled_present = true;
  static const uint8_t init_seq[] = {
    0xAE, 0xD5, 0x80, 0xA8, 0x3F, 0xD3, 0x00, 0x40,
    0x8D, 0x14, 0x20, 0x00, 0xA1, 0xC8, 0xDA, 0x12,
    0x81, 0x7F, 0xD9, 0xF1, 0xDB, 0x40, 0xA4, 0xA6, 0xAF
  };
  for (uint8_t i = 0; i < sizeof(init_seq); i++) {
    oledCmd(init_seq[i]);
  }
  oledClear();
}

static void fmtTwoDigits(char *dst, uint8_t v) {
  dst[0] = (char)('0' + (v / 10) % 10);
  dst[1] = (char)('0' + (v % 10));
}

static void fmtTempTenths(char *dst, float t_c) {
  int tenths = (int)(t_c * 10.0f + 0.5f);
  if (tenths < 0) tenths = 0;
  if (tenths > 999) tenths = 999;
  dst[0] = (char)('0' + (tenths / 100));
  dst[1] = (char)('0' + ((tenths / 10) % 10));
  dst[2] = '.';
  dst[3] = (char)('0' + (tenths % 10));
}

static void updateOLED(uint32_t now_ms, float temp_c, bool probe_ok) {
  if (!oled_present) return;
  if (now_ms - last_oled_ms < 500UL) return;
  last_oled_ms = now_ms;

  char line[22];

  // Page 0: "TEMPEH BOX      HH:MM"
  strcpy(line, "TEMPEH BOX      00:00");
  fmtTwoDigits(&line[16], rtc_hour);
  fmtTwoDigits(&line[19], rtc_min);
  oledDrawLine(0, line);

  // Page 2: "TEMP 35.1C   SET 35.0"
  strcpy(line, "TEMP --.-C   SET 35.0");
  if (probe_ok) {
    fmtTempTenths(&line[5], temp_c);
  } else {
    memcpy(&line[5], "ERR ", 4);
  }
  fmtTempTenths(&line[17], target_temp_c);
  oledDrawLine(2, line);

  // Page 4: "HEAT OFF   LID CLOSED"
  strcpy(line, "HEAT OFF   LID CLOSED");
  if (heater_state) memcpy(&line[5], "ON ", 3);
  if (lid_open)     memcpy(&line[15], "OPEN  ", 6);
  oledDrawLine(4, line);

  // Page 6: Status + Daily Alarm
  if (latched_fault == FAULT_PROBE_RANGE) {
    oledDrawLine(6, "FAULT: PROBE RANGE   ");
  } else if (latched_fault == FAULT_PROBE_DETACHED) {
    oledDrawLine(6, "FAULT: PROBE DETACHED");
  } else if (!incubation_active) {
    strcpy(line, "STANDBY   ALM   06:00");
    fmtTwoDigits(&line[16], sched_hour);
    fmtTwoDigits(&line[19], sched_min);
    oledDrawLine(6, line);
  } else {
    strcpy(line, "RUN       ALM   06:00");
    fmtTwoDigits(&line[16], sched_hour);
    fmtTwoDigits(&line[19], sched_min);
    oledDrawLine(6, line);
  }
}

static bool readTempProbe(float *out_temp_c) {
  int adc = analogRead(PIN_TEMP_PROBE);
  if (adc < ADC_MIN_VALID || adc > ADC_MAX_VALID) {
    return false;
  }
  float r_ntc = R_PULLUP_OHM * ((float)adc / (1023.0f - (float)adc));
  float inv_t = (1.0f / T_NOMINAL_K) + (logf(r_ntc / R_NOMINAL_OHM) / BETA_K);
  float temp_c = (1.0f / inv_t) - 273.15f;
  if (temp_c < TEMP_MIN_VALID_C || temp_c > TEMP_MAX_VALID_C || isnan(temp_c) || isinf(temp_c)) {
    return false;
  }
  *out_temp_c = temp_c;
  return true;
}

static void updateSwitches(uint32_t now_ms, bool probe_ok) {
  // Lid reed switch (LOW = magnet near / closed, HIGH = lid open)
  uint8_t raw_lid = (uint8_t)digitalRead(PIN_LID_SW);
  if (raw_lid != lid_last_raw) {
    lid_last_raw = raw_lid;
    lid_last_change_ms = now_ms;
  } else if ((now_ms - lid_last_change_ms) >= SWITCH_DEBOUNCE_MS) {
    lid_open = (raw_lid == HIGH);
  }

  // Operator reset / standby button (active LOW)
  uint8_t raw_btn = (uint8_t)digitalRead(PIN_BTN_RESET);
  if (raw_btn != btn_last_raw) {
    btn_last_raw = raw_btn;
    btn_last_change_ms = now_ms;
  } else if ((now_ms - btn_last_change_ms) >= SWITCH_DEBOUNCE_MS) {
    bool now_pressed = (raw_btn == LOW);
    if (now_pressed && !btn_pressed) {
      btn_press_start_ms = now_ms;
      btn_long_handled = false;
      // Short press clears latched fault only if probe is currently healthy
      if (latched_fault != FAULT_NONE && probe_ok) {
        latched_fault = FAULT_NONE;
        wd_armed = false;
        wd_energy_s = 0.0f;
        pi_integral = 0.0f;
      }
    } else if (now_pressed && btn_pressed && !btn_long_handled) {
      if ((now_ms - btn_press_start_ms) >= 2000UL) {
        incubation_active = !incubation_active;
        btn_long_handled = true;
      }
    }
    btn_pressed = now_pressed;
  }
}

static void handleSerialCmd(float temp_c, bool probe_ok) {
  while (Serial.available() > 0) {
    char c = (char)Serial.read();
    if (c == '\r' || c == '\n') {
      if (ser_len == 0) continue;
      ser_buf[ser_len] = '\0';
      if (strncmp(ser_buf, "TIME ", 5) == 0 && ser_len >= 13) {
        int hh = atoi(&ser_buf[5]);
        int mm = atoi(&ser_buf[8]);
        int ss = atoi(&ser_buf[11]);
        if (hh >= 0 && hh < 24 && mm >= 0 && mm < 60 && ss >= 0 && ss < 60) {
          setRTCTime((uint8_t)hh, (uint8_t)mm, (uint8_t)ss);
          Serial.println(F("OK TIME"));
        }
      } else if (strncmp(ser_buf, "SCHED ", 6) == 0 && ser_len >= 11) {
        int hh = atoi(&ser_buf[6]);
        int mm = atoi(&ser_buf[9]);
        if (hh >= 0 && hh < 24 && mm >= 0 && mm < 60) {
          sched_hour = (uint8_t)hh;
          sched_min = (uint8_t)mm;
          saveSettings();
          armRTCAlarm1();
          Serial.println(F("OK SCHED"));
        }
      } else if (strncmp(ser_buf, "SET ", 4) == 0) {
        float t = (float)atof(&ser_buf[4]);
        if (t >= 31.5f && t <= 40.0f) {
          target_temp_c = t;
          saveSettings();
          Serial.println(F("OK SET"));
        }
      } else if (strcmp(ser_buf, "STATUS") == 0) {
        Serial.print(F("T="));
        if (probe_ok) Serial.print(temp_c, 1);
        else Serial.print(F("ERR"));
        Serial.print(F(" SET=")); Serial.print(target_temp_c, 1);
        Serial.print(F(" LID=")); Serial.print(lid_open ? 1 : 0);
        Serial.print(F(" FLT=")); Serial.println((int)latched_fault);
      }
      ser_len = 0;
    } else if (ser_len < (sizeof(ser_buf) - 1)) {
      ser_buf[ser_len++] = c;
    }
  }
}

static void initFanPWM25kHz() {
  pinMode(PIN_FAN_PWM, OUTPUT);
  // Timer 1 Phase-Correct PWM, TOP = ICR1 = 320 -> 16 MHz / (2 * 320) = 25.000 kHz on D9 (OC1A)
  TCCR1A = _BV(COM1A1) | _BV(WGM11);
  TCCR1B = _BV(WGM13) | _BV(CS10);
  ICR1 = 320;
  OCR1A = 320;
}

// NDS331N is an inverting open-drain MOSFET driver on D9 -> invert PWM duty
static void setFanDuty(uint8_t duty_0_to_255) {
  uint16_t inv = 255U - (uint16_t)duty_0_to_255;
  OCR1A = (uint16_t)((inv * 320UL) / 255UL);
}

void setup() {
  pinMode(PIN_HEATER, OUTPUT);
  digitalWrite(PIN_HEATER, LOW);

  pinMode(PIN_STATUS_RED, OUTPUT);
  digitalWrite(PIN_STATUS_RED, LOW);

  initFanPWM25kHz();
  setFanDuty(160); // ~63% circulation airflow at 25 kHz

  pinMode(PIN_LID_SW, INPUT_PULLUP);
  pinMode(PIN_BTN_RESET, INPUT_PULLUP);
  pinMode(PIN_RTC_INT, INPUT_PULLUP);

  Serial.begin(115200);
  loadSettings();
  Wire.begin();
  initRTC();
  initOLED();

  last_loop_ms = millis();
  window_start_ms = last_loop_ms;
}

void loop() {
  uint32_t now_ms = millis();
  float dt_s = (float)(now_ms - last_loop_ms) / 1000.0f;
  if (dt_s < 0.0f || dt_s > 5.0f) dt_s = 0.05f;
  last_loop_ms = now_ms;

  float temp_c = 0.0f;
  bool probe_ok = readTempProbe(&temp_c);

  // Fault detection: gate heater OFF immediately on any invalid sample; debounce latch after power-up grace
  if (!probe_ok) {
    heater_state = false;
    digitalWrite(PIN_HEATER, LOW);
    current_duty = 0.0f;
    if (now_ms >= POWERUP_GRACE_MS) {
      if (!bad_probe_timing) {
        bad_probe_timing = true;
        bad_probe_since_ms = now_ms;
      } else if ((now_ms - bad_probe_since_ms) >= FAULT_DEBOUNCE_MS) {
        latched_fault = FAULT_PROBE_RANGE;
      }
    }
  } else {
    bad_probe_timing = false;
  }

  updateSwitches(now_ms, probe_ok);
  pollRTC(now_ms);
  handleSerialCmd(temp_c, probe_ok);

  // Compute PI heater duty only if probe is currently healthy and no fault is latched
  if (probe_ok && latched_fault == FAULT_NONE && incubation_active) {
    float err = target_temp_c - temp_c;
    if (err <= -0.2f) {
      // Starting hot or overshot: immediately keep heater OFF and unwind integral
      current_duty = 0.0f;
      if (pi_integral > 0.0f) {
        pi_integral = max(0.0f, pi_integral + err * 0.03f * dt_s);
      }
    } else {
      // Conditional integration inside proportional band prevents cold-start windup
      if (err < PROP_BAND_C) {
        pi_integral += err * KI_PER_S * dt_s;
        if (pi_integral > PI_INTEGRAL_MAX) pi_integral = PI_INTEGRAL_MAX;
        if (pi_integral < 0.0f)            pi_integral = 0.0f;
      }

      float p_term = err / PROP_BAND_C;
      current_duty = p_term + pi_integral;
      if (current_duty > 1.0f) current_duty = 1.0f;
      if (current_duty < 0.0f) current_duty = 0.0f;
    }

    // Detached / stuck-probe or open-heater (e.g. blown K2 fuse) watchdog
    if (temp_c < (target_temp_c - 1.0f) && current_duty >= 0.65f) {
      if (!wd_armed) {
        wd_armed = true;
        wd_baseline_c = temp_c;
        wd_energy_s = 0.0f;
      } else {
        wd_energy_s += current_duty * dt_s;
        if (wd_energy_s >= WATCHDOG_ENERGY_S) {
          if ((temp_c - wd_baseline_c) < WATCHDOG_MIN_RISE_C) {
            latched_fault = FAULT_PROBE_DETACHED;
            current_duty = 0.0f;
            heater_state = false;
            digitalWrite(PIN_HEATER, LOW);
          } else {
            wd_baseline_c = temp_c;
            wd_energy_s = 0.0f;
          }
        }
      }
    } else {
      wd_armed = false;
      wd_energy_s = 0.0f;
    }
  } else {
    current_duty = 0.0f;
    wd_armed = false;
    wd_energy_s = 0.0f;
  }

  // Time-proportional SSR output over 2.0 s window
  if (probe_ok && latched_fault == FAULT_NONE && incubation_active && current_duty > 0.01f) {
    uint32_t elapsed = now_ms - window_start_ms;
    if (elapsed >= SSR_WINDOW_MS) {
      window_start_ms = now_ms;
      elapsed = 0;
    }
    uint32_t on_ms = (uint32_t)(current_duty * (float)SSR_WINDOW_MS);
    heater_state = (elapsed < on_ms);
  } else {
    heater_state = false;
  }
  digitalWrite(PIN_HEATER, heater_state ? HIGH : LOW);

  // Fan speed: higher speed during active heating or hot cooldown; steady gentle circulation otherwise
  if (latched_fault != FAULT_NONE) {
    setFanDuty(200);
  } else if (heater_state || (probe_ok && temp_c > target_temp_c + 0.5f)) {
    setFanDuty(190);
  } else {
    setFanDuty(140);
  }

  // Red status LED: flash at 2 Hz when lid is open OR fault is latched
  if (lid_open || latched_fault != FAULT_NONE) {
    bool blink = ((now_ms / 250UL) % 2UL) == 0;
    digitalWrite(PIN_STATUS_RED, blink ? HIGH : LOW);
  } else {
    digitalWrite(PIN_STATUS_RED, LOW);
  }

  updateOLED(now_ms, temp_c, probe_ok);
}
