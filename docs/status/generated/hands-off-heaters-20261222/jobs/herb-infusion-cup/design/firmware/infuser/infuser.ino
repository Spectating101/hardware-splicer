#include <Arduino.h>
#include <Wire.h>
#include <EEPROM.h>
#include <avr/pgmspace.h>
#include <math.h>

// Hardware Pin Definitions (Arduino Uno Rev3 / ATmega328P)
static const uint8_t PIN_HEATER       = 9;    // D9: PWM to IRLZ44N MOSFET gate
static const uint8_t PIN_TEMP_PROBE   = A0;   // A0: 10k pull-up to 5V, 10k NTC (B=3950) to GND
static const uint8_t PIN_BTN_START    = 2;    // D2: Start/Pause/Fault Reset (INPUT_PULLUP)
static const uint8_t PIN_BTN_TIMER    = 4;    // D4: Cycle timer preset (INPUT_PULLUP)
static const uint8_t PIN_BTN_LOG      = 5;    // D5: Toggle EEPROM log view (INPUT_PULLUP)
static const uint8_t PIN_BUZZER       = 6;    // D6: Alert piezo buzzer
static const uint8_t PIN_LED_STATUS   = 7;    // D7: Status / Fault LED

// I2C Addresses
static const uint8_t ADDR_OLED        = 0x3C;
static const uint8_t ADDR_MPU6050     = 0x68;

// Process & Safety Constants
static const float TARGET_TEMP_C      = 73.89f; // 165.0 F
static const float OVERTEMP_LIMIT_C   = 92.00f; // > 18 C margin above 73.9 C hold
static const float V_SUPPLY_ADC       = 5.00f;
static const float R_PULLUP_OHM     = 10000.0f;
static const float R_NTC_25C          = 10000.0f;
static const float BETA_NTC           = 3950.0f;
static const float PROBE_V_MIN        = 0.10f;  // < 0.10 V = shorted to GND
static const float PROBE_V_MAX        = 4.50f;  // > 4.50 V = open wire / pulled to 5 V

static const unsigned long STARTUP_GRACE_MS      = 2000UL;
static const unsigned long FAULT_DEBOUNCE_MS     = 300UL;
static const unsigned long TILT_DEBOUNCE_MS      = 250UL;
static const unsigned long DETACH_SETTLE_MS      = 6000UL;
static const unsigned long DETACH_WINDOW_MS      = 18000UL;
static const float DETACH_MIN_RISE_C             = 0.30f;
static const float TILT_AZ_MIN_G                 = 0.80f; // ~37 deg from vertical

// EEPROM Memory Map (ATmega328P 1024-byte internal EEPROM)
static const uint16_t EE_ADDR_MAGIC       = 0x0000; // uint32_t 0x48455242 ("HERB")
static const uint16_t EE_ADDR_SETPOINT_F  = 0x0004; // float (165.0)
static const uint16_t EE_ADDR_TIMER_MIN   = 0x0008; // uint16_t timer preset in minutes
static const uint16_t EE_ADDR_LOG_COUNT   = 0x0010; // uint16_t total tip-over events logged
static const uint16_t EE_ADDR_LOG_HEAD    = 0x0012; // uint16_t ring buffer write index (0..31)
static const uint16_t EE_ADDR_LOG_BASE    = 0x0020; // 32 slots x 12 bytes = 384 bytes
static const uint32_t EE_MAGIC_VALUE      = 0x48455242UL;
static const uint8_t  EE_LOG_CAPACITY     = 32;

struct TipEvent {
  uint32_t uptime_s;
  int16_t  temp_deci_c;
  uint16_t timer_rem_s;
  uint16_t seq;
  uint16_t checksum;
};

enum FaultCode : uint8_t {
  FAULT_NONE           = 0,
  FAULT_PROBE_SHORT    = 1,
  FAULT_PROBE_OPEN     = 2,
  FAULT_PROBE_DETACHED = 3,
  FAULT_OVERTEMP       = 4,
  FAULT_TIP_OVER       = 5
};

// Runtime State
static bool          g_running          = true;  // Auto-start heating on power-up
static bool          g_timer_done       = false;
static bool          g_view_log         = false;
static uint16_t      g_timer_preset_min = 120;
static uint32_t      g_timer_rem_s      = 7200;
static FaultCode     g_latched_fault    = FAULT_NONE;
static bool          g_mpu_present      = false;
static bool          g_oled_present     = false;

static float         g_temp_c           = 25.0f;
static float         g_probe_v          = 2.5f;
static uint8_t       g_heater_pwm       = 0;
static float         g_pi_integral      = 0.0f;
static uint16_t      g_tip_count        = 0;

static unsigned long g_boot_ms          = 0;
static unsigned long g_last_ctrl_ms     = 0;
static unsigned long g_last_1s_ms       = 0;
static unsigned long g_last_disp_ms     = 0;
static unsigned long g_probe_bad_since  = 0;
static unsigned long g_overtemp_since   = 0;
static unsigned long g_tilt_since       = 0;
static bool          g_tilt_logged_this = false;

static bool          g_detach_armed     = false;
static unsigned long g_detach_arm_ms    = 0;
static float         g_detach_ref_c     = 0.0f;
static bool          g_detach_sampled   = false;

// Minimal 5x7 ASCII font subset (space, digits, uppercase, punctuation) via I2C OLED helper
static bool i2cProbe(uint8_t addr) {
  Wire.beginTransmission(addr);
  return (Wire.endTransmission() == 0);
}

static void oledCmd(uint8_t cmd) {
  if (!g_oled_present) return;
  Wire.beginTransmission(ADDR_OLED);
  Wire.write(0x00);
  Wire.write(cmd);
  Wire.endTransmission();
}

static void oledData(const uint8_t *buf, uint8_t len) {
  if (!g_oled_present) return;
  Wire.beginTransmission(ADDR_OLED);
  Wire.write(0x40);
  for (uint8_t i = 0; i < len; ++i) Wire.write(buf[i]);
  Wire.endTransmission();
}

static void oledInit() {
  if (!i2cProbe(ADDR_OLED)) {
    g_oled_present = false;
    return;
  }
  g_oled_present = true;
  static const uint8_t initSeq[] = {
    0xAE, 0xD5, 0x80, 0xA8, 0x3F, 0xD3, 0x00, 0x40,
    0x8D, 0x14, 0x20, 0x00, 0xA1, 0xC8, 0xDA, 0x12,
    0x81, 0xCF, 0xD9, 0xF1, 0xDB, 0x40, 0xA4, 0xA6, 0xAF
  };
  for (uint8_t i = 0; i < sizeof(initSeq); ++i) {
    oledCmd(initSeq[i]);
  }
  uint8_t blank[16] = {0};
  for (uint8_t p = 0; p < 8; ++p) {
    oledCmd(0x21); oledCmd(0); oledCmd(127);
    oledCmd(0x22); oledCmd(p); oledCmd(p);
    for (uint8_t c = 0; c < 8; ++c) oledData(blank, 16);
  }
}

static void mpuInit() {
  if (!i2cProbe(ADDR_MPU6050)) {
    g_mpu_present = false;
    return;
  }
  Wire.beginTransmission(ADDR_MPU6050);
  Wire.write(0x6B); // PWR_MGMT_1
  Wire.write(0x00); // Wake up
  if (Wire.endTransmission() == 0) {
    g_mpu_present = true;
  }
}

static bool readMpuTipped(bool *outTipped) {
  *outTipped = false;
  if (!g_mpu_present) return false;
  Wire.beginTransmission(ADDR_MPU6050);
  Wire.write(0x3B); // ACCEL_XOUT_H
  if (Wire.endTransmission(false) != 0) return false;
  if (Wire.requestFrom((int)ADDR_MPU6050, 6) != 6) return false;
  int16_t ax = (Wire.read() << 8) | Wire.read();
  int16_t ay = (Wire.read() << 8) | Wire.read();
  int16_t az = (Wire.read() << 8) | Wire.read();
  float az_g = (float)az / 16384.0f;
  float ax_g = (float)ax / 16384.0f;
  float ay_g = (float)ay / 16384.0f;
  float mag = sqrtf(ax_g * ax_g + ay_g * ay_g + az_g * az_g);
  if (mag < 0.4f || mag > 2.5f) return false; // reject transient shock
  *outTipped = (az_g < TILT_AZ_MIN_G); // catches >37 deg tilt through 180 deg inverted
  return true;
}

static void eepromInitOrLoad() {
  uint32_t magic = 0;
  EEPROM.get(EE_ADDR_MAGIC, magic);
  if (magic != EE_MAGIC_VALUE) {
    float sp = 165.0f;
    uint16_t tmin = 120;
    uint16_t zero = 0;
    EEPROM.put(EE_ADDR_MAGIC, EE_MAGIC_VALUE);
    EEPROM.put(EE_ADDR_SETPOINT_F, sp);
    EEPROM.put(EE_ADDR_TIMER_MIN, tmin);
    EEPROM.put(EE_ADDR_LOG_COUNT, zero);
    EEPROM.put(EE_ADDR_LOG_HEAD, zero);
    g_timer_preset_min = tmin;
    g_tip_count = 0;
  } else {
    EEPROM.get(EE_ADDR_TIMER_MIN, g_timer_preset_min);
    if (g_timer_preset_min < 15 || g_timer_preset_min > 240) {
      g_timer_preset_min = 120;
    }
    EEPROM.get(EE_ADDR_LOG_COUNT, g_tip_count);
  }
  g_timer_rem_s = (uint32_t)g_timer_preset_min * 60UL;
}

static void logTipOverEvent() {
  uint16_t head = 0;
  EEPROM.get(EE_ADDR_LOG_HEAD, head);
  if (head >= EE_LOG_CAPACITY) head = 0;
  g_tip_count++;
  TipEvent ev;
  ev.uptime_s = (millis() - g_boot_ms) / 1000UL;
  ev.temp_deci_c = (int16_t)(g_temp_c * 10.0f);
  ev.timer_rem_s = (uint16_t)(g_timer_rem_s > 65535UL ? 65535UL : g_timer_rem_s);
  ev.seq = g_tip_count;
  ev.checksum = (uint16_t)(ev.uptime_s ^ (uint16_t)ev.temp_deci_c ^ ev.seq ^ 0xA55A);

  uint16_t slotAddr = EE_ADDR_LOG_BASE + head * (uint16_t)sizeof(TipEvent);
  EEPROM.put(slotAddr, ev);
  head = (head + 1) % EE_LOG_CAPACITY;
  EEPROM.put(EE_ADDR_LOG_HEAD, head);
  EEPROM.put(EE_ADDR_LOG_COUNT, g_tip_count);
}

static bool readTempProbe(float *outTempC, float *outVolts, FaultCode *outInstantFault) {
  int raw = analogRead(PIN_TEMP_PROBE);
  float v = ((float)raw / 1023.0f) * V_SUPPLY_ADC;
  *outVolts = v;
  if (v <= PROBE_V_MIN) {
    *outInstantFault = FAULT_PROBE_SHORT;
    *outTempC = 999.0f;
    return false;
  }
  if (v >= PROBE_V_MAX) {
    *outInstantFault = FAULT_PROBE_OPEN;
    *outTempC = -99.0f;
    return false;
  }
  float r_ntc = R_PULLUP_OHM * (v / (V_SUPPLY_ADC - v));
  float inv_t = (1.0f / 298.15f) + (logf(r_ntc / R_NTC_25C) / BETA_NTC);
  float t_c = (1.0f / inv_t) - 273.15f;
  *outTempC = t_c;
  if (t_c >= OVERTEMP_LIMIT_C) {
    *outInstantFault = FAULT_OVERTEMP;
    return false;
  }
  *outInstantFault = FAULT_NONE;
  return true;
}

static void updateButtons(unsigned long now, bool probeNowOk, bool tippedNow) {
  static bool lastStart = HIGH, lastTimer = HIGH, lastLog = HIGH;
  static unsigned long debStart = 0, debTimer = 0, debLog = 0;

  bool s = digitalRead(PIN_BTN_START);
  if (s != lastStart && (now - debStart) > 50UL) {
    debStart = now;
    lastStart = s;
    if (s == LOW) {
      if (g_latched_fault != FAULT_NONE) {
        if (probeNowOk && !tippedNow) {
          g_latched_fault = FAULT_NONE;
          g_tilt_logged_this = false;
          g_detach_armed = false;
          g_detach_sampled = false;
          g_pi_integral = 0.0f;
        }
      } else if (g_timer_done) {
        g_timer_done = false;
        g_timer_rem_s = (uint32_t)g_timer_preset_min * 60UL;
        g_running = true;
      } else {
        g_running = !g_running;
      }
    }
  }

  bool t = digitalRead(PIN_BTN_TIMER);
  if (t != lastTimer && (now - debTimer) > 50UL) {
    debTimer = now;
    lastTimer = t;
    if (t == LOW) {
      g_timer_preset_min += 15;
      if (g_timer_preset_min > 240) g_timer_preset_min = 15;
      EEPROM.put(EE_ADDR_TIMER_MIN, g_timer_preset_min);
      g_timer_rem_s = (uint32_t)g_timer_preset_min * 60UL;
    }
  }

  bool l = digitalRead(PIN_BTN_LOG);
  if (l != lastLog && (now - debLog) > 50UL) {
    debLog = now;
    lastLog = l;
    if (l == LOW) {
      g_view_log = !g_view_log;
    }
  }
}

static void oledGlyph(char c, uint8_t out[5]) {
  static const uint8_t FONT_DIGITS[10][5] PROGMEM = {
    {0x3E,0x51,0x49,0x45,0x3E}, {0x00,0x42,0x7F,0x40,0x00},
    {0x42,0x61,0x51,0x49,0x46}, {0x21,0x41,0x45,0x4B,0x31},
    {0x18,0x14,0x12,0x7F,0x10}, {0x27,0x45,0x45,0x45,0x39},
    {0x3C,0x4A,0x49,0x49,0x30}, {0x01,0x71,0x09,0x05,0x03},
    {0x36,0x49,0x49,0x49,0x36}, {0x06,0x49,0x49,0x29,0x1E}
  };
  static const uint8_t FONT_ALPHA[26][5] PROGMEM = {
    {0x7E,0x11,0x11,0x11,0x7E}, {0x7F,0x49,0x49,0x49,0x36},
    {0x3E,0x41,0x41,0x41,0x22}, {0x7F,0x41,0x41,0x22,0x1C},
    {0x7F,0x49,0x49,0x49,0x41}, {0x7F,0x09,0x09,0x09,0x01},
    {0x3E,0x41,0x49,0x49,0x7A}, {0x7F,0x08,0x08,0x08,0x7F},
    {0x00,0x41,0x7F,0x41,0x00}, {0x20,0x40,0x41,0x3F,0x01},
    {0x7F,0x08,0x14,0x22,0x41}, {0x7F,0x40,0x40,0x40,0x40},
    {0x7F,0x02,0x0C,0x02,0x7F}, {0x7F,0x04,0x08,0x10,0x7F},
    {0x3E,0x41,0x41,0x41,0x3E}, {0x7F,0x09,0x09,0x09,0x06},
    {0x3E,0x41,0x51,0x21,0x5E}, {0x7F,0x09,0x19,0x29,0x46},
    {0x46,0x49,0x49,0x49,0x31}, {0x01,0x01,0x7F,0x01,0x01},
    {0x3F,0x40,0x40,0x40,0x3F}, {0x1F,0x20,0x40,0x20,0x1F},
    {0x3F,0x40,0x38,0x40,0x3F}, {0x63,0x14,0x08,0x14,0x63},
    {0x07,0x08,0x70,0x08,0x07}, {0x61,0x51,0x49,0x45,0x43}
  };
  for (uint8_t i = 0; i < 5; ++i) out[i] = 0x00;
  if (c >= '0' && c <= '9') {
    for (uint8_t i = 0; i < 5; ++i) out[i] = pgm_read_byte(&FONT_DIGITS[c - '0'][i]);
  } else if (c >= 'A' && c <= 'Z') {
    for (uint8_t i = 0; i < 5; ++i) out[i] = pgm_read_byte(&FONT_ALPHA[c - 'A'][i]);
  } else if (c == ':') { out[2] = 0x36; }
  else if (c == '.')   { out[2] = 0x60; }
  else if (c == '-')   { out[1] = out[2] = out[3] = 0x08; }
  else if (c == '/')   { out[0]=0x20; out[1]=0x10; out[2]=0x08; out[3]=0x04; out[4]=0x02; }
  else if (c == '%')   { out[0]=0x23; out[1]=0x13; out[2]=0x08; out[3]=0x64; out[4]=0x62; }
}

static void oledPrintLine(uint8_t page, const char *txt) {
  oledCmd(0x21); oledCmd(0); oledCmd(127);
  oledCmd(0x22); oledCmd(page); oledCmd(page);
  uint8_t col = 0;
  for (uint8_t k = 0; txt[k] && col + 6 <= 128; ++k) {
    uint8_t g[6];
    oledGlyph(txt[k], g);
    g[5] = 0x00;
    oledData(g, 6);
    col += 6;
  }
  uint8_t blank[8] = {0};
  while (col < 128) {
    uint8_t n = (128 - col >= 8) ? 8 : (uint8_t)(128 - col);
    oledData(blank, n);
    col += n;
  }
}

static void updateDisplay(unsigned long now) {
  if (!g_oled_present || (now - g_last_disp_ms) < 500UL) return;
  g_last_disp_ms = now;

  char line[22];
  if (g_view_log) {
    snprintf(line, sizeof(line), "TIP LOG TOTAL:%u", (unsigned)g_tip_count);
    oledPrintLine(0, line);
    uint16_t head = 0;
    EEPROM.get(EE_ADDR_LOG_HEAD, head);
    uint8_t idx = (uint8_t)((head + EE_LOG_CAPACITY - 1) % EE_LOG_CAPACITY);
    TipEvent ev;
    EEPROM.get(EE_ADDR_LOG_BASE + idx * (uint16_t)sizeof(TipEvent), ev);
    if (g_tip_count == 0) {
      oledPrintLine(2, "NO TIP EVENTS");
      oledPrintLine(4, "PRESS LOG TO EXIT");
    } else {
      snprintf(line, sizeof(line), "LAST %u AT %lus", (unsigned)ev.seq, (unsigned long)ev.uptime_s);
      oledPrintLine(2, line);
      snprintf(line, sizeof(line), "TEMP %d.%dC", ev.temp_deci_c / 10, abs(ev.temp_deci_c % 10));
      oledPrintLine(4, line);
    }
    oledPrintLine(6, "BTN-LOG: BACK");
    return;
  }

  int t_f10 = (int)((g_temp_c * 1.8f + 32.0f) * 10.0f);
  int t_c10 = (int)(g_temp_c * 10.0f);
  snprintf(line, sizeof(line), "TEMP %d.%dF %d.%dC", t_f10 / 10, abs(t_f10 % 10), t_c10 / 10, abs(t_c10 % 10));
  oledPrintLine(0, line);

  uint16_t mm = (uint16_t)(g_timer_rem_s / 60UL);
  uint16_t ss = (uint16_t)(g_timer_rem_s % 60UL);
  snprintf(line, sizeof(line), "SET 165F TMR %02u:%02u", (unsigned)mm, (unsigned)ss);
  oledPrintLine(2, line);

  const char *st = "RUN";
  if (g_latched_fault == FAULT_TIP_OVER) st = "FAULT: TIP OVER";
  else if (g_latched_fault == FAULT_PROBE_SHORT) st = "FAULT: PRB SHORT";
  else if (g_latched_fault == FAULT_PROBE_OPEN) st = "FAULT: PRB OPEN";
  else if (g_latched_fault == FAULT_PROBE_DETACHED) st = "FAULT: PRB DETACH";
  else if (g_latched_fault == FAULT_OVERTEMP) st = "FAULT: OVERTEMP";
  else if (g_timer_done) st = "DONE - TIMER END";
  else if (!g_running) st = "PAUSED";
  oledPrintLine(4, st);

  int pct = (int)((g_heater_pwm * 100L) / 255L);
  snprintf(line, sizeof(line), "HTR %3d%% TIPS:%u", pct, (unsigned)g_tip_count);
  oledPrintLine(6, line);
}

void setup() {
  pinMode(PIN_HEATER, OUTPUT);
  analogWrite(PIN_HEATER, 0);
  pinMode(PIN_BTN_START, INPUT_PULLUP);
  pinMode(PIN_BTN_TIMER, INPUT_PULLUP);
  pinMode(PIN_BTN_LOG, INPUT_PULLUP);
  pinMode(PIN_BUZZER, OUTPUT);
  digitalWrite(PIN_BUZZER, LOW);
  pinMode(PIN_LED_STATUS, OUTPUT);
  digitalWrite(PIN_LED_STATUS, LOW);

  Wire.begin();
#if defined(WIRE_HAS_TIMEOUT)
  Wire.setWireTimeout(2500, true);
#endif

  eepromInitOrLoad();
  oledInit();
  mpuInit();

  g_boot_ms = millis();
  g_last_ctrl_ms = g_boot_ms;
  g_last_1s_ms = g_boot_ms;
}

void loop() {
  unsigned long now = millis();

  FaultCode instantFault = FAULT_NONE;
  bool probeNowOk = readTempProbe(&g_temp_c, &g_probe_v, &instantFault);

  bool tippedNow = false;
  readMpuTipped(&tippedNow);

  updateButtons(now, probeNowOk, tippedNow);

  // Debounce probe/overtemp faults after startup grace, but gate heater IMMEDIATELY on instantFault
  if (instantFault == FAULT_PROBE_SHORT || instantFault == FAULT_PROBE_OPEN) {
    if (g_probe_bad_since == 0) g_probe_bad_since = now;
    if ((now - g_boot_ms) >= STARTUP_GRACE_MS && (now - g_probe_bad_since) >= FAULT_DEBOUNCE_MS) {
      g_latched_fault = instantFault;
    }
  } else {
    g_probe_bad_since = 0;
  }

  if (instantFault == FAULT_OVERTEMP) {
    if (g_overtemp_since == 0) g_overtemp_since = now;
    if ((now - g_boot_ms) >= STARTUP_GRACE_MS && (now - g_overtemp_since) >= FAULT_DEBOUNCE_MS) {
      g_latched_fault = FAULT_OVERTEMP;
    }
  } else {
    g_overtemp_since = 0;
  }

  // Tip-over detection & EEPROM logging
  if (tippedNow) {
    if (g_tilt_since == 0) g_tilt_since = now;
    if ((now - g_tilt_since) >= TILT_DEBOUNCE_MS) {
      g_latched_fault = FAULT_TIP_OVER;
      if (!g_tilt_logged_this) {
        logTipOverEvent();
        g_tilt_logged_this = true;
      }
    }
  } else {
    g_tilt_since = 0;
  }

  // Detached-probe thermal plausibility watchdog
  if (g_running && !g_timer_done && g_latched_fault == FAULT_NONE && probeNowOk && !tippedNow) {
    if (g_temp_c < (TARGET_TEMP_C - 3.0f) && g_heater_pwm >= 180) {
      if (!g_detach_armed) {
        g_detach_armed = true;
        g_detach_arm_ms = now;
        g_detach_sampled = false;
      } else if (!g_detach_sampled && (now - g_detach_arm_ms) >= DETACH_SETTLE_MS) {
        g_detach_sampled = true;
        g_detach_ref_c = g_temp_c;
        g_detach_arm_ms = now;
      } else if (g_detach_sampled && (now - g_detach_arm_ms) >= DETACH_WINDOW_MS) {
        if ((g_temp_c - g_detach_ref_c) < DETACH_MIN_RISE_C) {
          g_latched_fault = FAULT_PROBE_DETACHED;
        } else {
          g_detach_ref_c = g_temp_c;
          g_detach_arm_ms = now;
        }
      }
    } else {
      g_detach_armed = false;
      g_detach_sampled = false;
    }
  } else {
    g_detach_armed = false;
    g_detach_sampled = false;
  }

  // Control loop (200 ms period)
  if ((now - g_last_ctrl_ms) >= 200UL) {
    float dt = (float)(now - g_last_ctrl_ms) / 1000.0f;
    g_last_ctrl_ms = now;

    if (!g_running || g_timer_done || g_latched_fault != FAULT_NONE || !probeNowOk || tippedNow) {
      g_heater_pwm = 0;
      g_pi_integral = 0.0f;
    } else {
      float err = TARGET_TEMP_C - g_temp_c;
      if (err > 4.0f) {
        g_heater_pwm = 255;
        g_pi_integral = 45.0f; // pre-seed near steady-state duty to avoid windup
      } else if (err < -1.5f) {
        g_heater_pwm = 0;
      } else {
        float p_term = 55.0f * err;
        g_pi_integral += 2.0f * err * dt;
        if (g_pi_integral > 150.0f) g_pi_integral = 150.0f;
        if (g_pi_integral < 0.0f)   g_pi_integral = 0.0f;
        float out = p_term + g_pi_integral;
        if (out > 255.0f) out = 255.0f;
        if (out < 0.0f)   out = 0.0f;
        g_heater_pwm = (uint8_t)out;
      }
    }
    analogWrite(PIN_HEATER, g_heater_pwm);
  }

  // 1-second timer tick & status/buzzer
  if ((now - g_last_1s_ms) >= 1000UL) {
    g_last_1s_ms += 1000UL;
    if (g_running && !g_timer_done && g_latched_fault == FAULT_NONE && probeNowOk && !tippedNow) {
      if (g_temp_c >= (TARGET_TEMP_C - 2.0f)) {
        if (g_timer_rem_s > 0) {
          g_timer_rem_s--;
        } else {
          g_timer_done = true;
          g_running = false;
        }
      }
    }
    if (g_latched_fault != FAULT_NONE) {
      digitalWrite(PIN_LED_STATUS, !digitalRead(PIN_LED_STATUS));
      digitalWrite(PIN_BUZZER, g_latched_fault == FAULT_TIP_OVER ? HIGH : LOW);
    } else {
      digitalWrite(PIN_LED_STATUS, g_running && !g_timer_done ? HIGH : LOW);
      digitalWrite(PIN_BUZZER, LOW);
    }
  }

  updateDisplay(now);
}
