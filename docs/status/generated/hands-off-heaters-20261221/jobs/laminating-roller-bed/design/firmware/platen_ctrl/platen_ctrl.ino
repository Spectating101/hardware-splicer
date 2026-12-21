/*
 * Laminating Roller-Bed Platen Controller Firmware
 * Target: Arduino Uno (ATmega328P, 5V, 16 MHz) - fqbn: arduino:avr:uno
 *
 * Function:
 * - Holds aluminum platen at 110.0 C (NOT old 140 C rating) for 40 minutes, then turns heater off.
 * - Controls 12V 4-pin PWM cooling fan (enclosure airflow + post-run/overtemp cooling).
 * - Drives 16x2 I2C LCD (PCF8574 @ 0x27) directly via built-in <Wire.h>.
 * - Detects probe open/short faults (gated before acting, 300 ms alarm debounce, 500 ms startup grace),
 *   fallen-off probe (>= 8.0 C sudden drop from hot peak >= 50 C, or heater >= 75% below 105 C for
 *   10 s with < 1.0 C rise), and software overtemp (>= 128 C).
 */

#include <Arduino.h>
#include <Wire.h>
#include <EEPROM.h>
#include <math.h>

// Pin definitions (exact single assignments)
static const uint8_t PIN_TEMP_PROBE = A0; // 100k NTC (to GND) with 10k 1% pullup to 5V
static const uint8_t PIN_HEATER     = 3;  // SSR control output (active HIGH)
static const uint8_t PIN_FAN_PWM    = 9;  // 4-pin server fan PWM (active HIGH)
static const uint8_t PIN_FAN_TACH   = 2;  // 4-pin server fan tach input (pullup)
static const uint8_t PIN_BTN_RESET  = 4;  // Start/Reset pushbutton (INPUT_PULLUP, active LOW)
static const uint8_t PIN_LED_FAULT  = 13; // Onboard Uno LED fault indicator (LCD shows full fault text)

// Process constants
static const float TARGET_TEMP_C       = 110.0f;
static const float HOLD_ENTER_TEMP_C   = 108.0f;
static const float OVERTEMP_TRIP_C     = 128.0f;
static const float COOL_DONE_TEMP_C    = 45.0f;
static const uint32_t HOLD_DURATION_MS = 40UL * 60UL * 1000UL; // 40 minutes

// Thermistor constants (100k B3950 NTC + 10.0k pull-up to 5.0 V)
static const float R_PULLUP_OHM = 10000.0f;
static const float R_NTC_25_OHM = 100000.0f;
static const float BETA_NTC_K   = 3950.0f;
static const float T_25_K       = 298.15f;

// ADC range limits for fault detection
// 0.15 V (~ADC 30, >220 C / shorted) to 4.76 V (~ADC 975, <9 C / open or cold-stuck)
static const int ADC_MIN_VALID = 31;
static const int ADC_MAX_VALID = 975;

// Timing constants
static const uint32_t STARTUP_GRACE_MS    = 500UL;
static const uint32_t FAULT_DEBOUNCE_MS   = 300UL;
static const uint32_t LOOP_PERIOD_MS      = 100UL;
static const uint32_t SSR_WINDOW_MS       = 3000UL;
static const uint32_t DETACH_CHECK_MS     = 10000UL;
static const float    DETACH_MIN_RISE_C   = 1.0f;
static const float    DETACH_DROP_C       = 8.0f;
static const float    DETACH_HOT_FLOOR_C  = 50.0f;
static const uint32_t LCD_REFRESH_MS      = 500UL;

// EEPROM address for latched setpoint verification
static const int EEPROM_ADDR_MAGIC = 0; // uint16_t 0xA55A
static const int EEPROM_ADDR_SET_C = 2; // float 110.0f

// I2C LCD (PCF8574 @ 0x27)
static const uint8_t LCD_ADDR = 0x27;
static const uint8_t LCD_BL   = 0x08;
static const uint8_t LCD_EN   = 0x04;
static const uint8_t LCD_RS   = 0x01;

enum RunState : uint8_t {
  STATE_HEATING = 0,
  STATE_HOLDING = 1,
  STATE_DONE    = 2,
  STATE_FAULT   = 3
};

enum FaultCode : uint8_t {
  FAULT_NONE = 0,
  FAULT_PROBE_LOW,
  FAULT_PROBE_HIGH,
  FAULT_PROBE_DETACHED,
  FAULT_OVERTEMP
};

static RunState  g_state = STATE_HEATING;
static FaultCode g_fault = FAULT_NONE;

static float    g_setpoint_c       = TARGET_TEMP_C;
static float    g_temp_c           = 31.0f;
static float    g_peak_seen_c      = 0.0f;
static float    g_integral         = 0.0f;
static float    g_duty             = 0.0f;
static float    g_window_duty      = 0.0f;
static bool     g_window_active    = false;
static bool     g_reading_valid    = false;

static uint32_t g_boot_ms          = 0;
static uint32_t g_last_loop_ms     = 0;
static uint32_t g_window_start_ms  = 0;
static uint32_t g_lcd_ms           = 0;
static uint32_t g_bad_adc_since_ms = 0;
static bool     g_bad_adc_active   = false;

static uint32_t g_hold_elapsed_ms  = 0;
static bool     g_detach_tracking  = false;
static uint32_t g_detach_start_ms  = 0;
static float    g_detach_start_c   = 0.0f;

static uint32_t g_btn_low_since_ms = 0;
static bool     g_btn_handled      = false;

// --- Minimal built-in Wire I2C LCD1602 driver (no external libraries) ---
static void lcdWriteRaw(uint8_t data) {
  Wire.beginTransmission(LCD_ADDR);
  Wire.write(data | LCD_BL);
  Wire.endTransmission();
}

static void lcdPulse(uint8_t data) {
  lcdWriteRaw(data | LCD_EN);
  delayMicroseconds(1);
  lcdWriteRaw(data & ~LCD_EN);
  delayMicroseconds(50);
}

static void lcdSendNibble(uint8_t nibble, uint8_t mode) {
  lcdPulse((nibble & 0xF0) | mode);
}

static void lcdSendByte(uint8_t val, uint8_t mode) {
  lcdSendNibble(val & 0xF0, mode);
  lcdSendNibble((val << 4) & 0xF0, mode);
}

static void lcdCmd(uint8_t cmd) {
  lcdSendByte(cmd, 0);
}

static void lcdInit() {
  Wire.begin();
  delay(50);
  lcdSendNibble(0x30, 0); delay(5);
  lcdSendNibble(0x30, 0); delayMicroseconds(150);
  lcdSendNibble(0x30, 0); delay(1);
  lcdSendNibble(0x20, 0); // 4-bit mode
  lcdCmd(0x28);           // 2 lines, 5x8 font
  lcdCmd(0x0C);           // Display ON, cursor OFF
  lcdCmd(0x06);           // Entry mode increment
  lcdCmd(0x01);           // Clear
  delay(2);
}

static void lcdPrintAt(uint8_t col, uint8_t row, const char *s) {
  lcdCmd((row == 0 ? 0x80 : 0xC0) + col);
  uint8_t n = 0;
  while (*s && n < 16) {
    lcdSendByte((uint8_t)*s++, LCD_RS);
    n++;
  }
  while (n < 16) {
    lcdSendByte(' ', LCD_RS);
    n++;
  }
}

static void loadSetpointFromEeprom() {
  uint16_t magic = 0;
  float stored = 0.0f;
  EEPROM.get(EEPROM_ADDR_MAGIC, magic);
  EEPROM.get(EEPROM_ADDR_SET_C, stored);
  if (magic == 0xA55A && stored >= 50.0f && stored <= 120.0f) {
    g_setpoint_c = stored;
  } else {
    g_setpoint_c = TARGET_TEMP_C;
    EEPROM.put(EEPROM_ADDR_MAGIC, (uint16_t)0xA55A);
    EEPROM.put(EEPROM_ADDR_SET_C, g_setpoint_c);
  }
}

static void setHeaterHardware(bool on) {
  digitalWrite(PIN_HEATER, on ? HIGH : LOW);
}

static void latchFault(FaultCode code) {
  g_state = STATE_FAULT;
  g_fault = code;
  g_duty = 0.0f;
  setHeaterHardware(false);
  digitalWrite(PIN_LED_FAULT, HIGH);
  analogWrite(PIN_FAN_PWM, 255); // Full cooling on fault
}

static float adcToTempC(int adc) {
  float r_ntc = R_PULLUP_OHM * ((float)adc / (1023.0f - (float)adc));
  float inv_t = (1.0f / T_25_K) + (logf(r_ntc / R_NTC_25_OHM) / BETA_NTC_K);
  return (1.0f / inv_t) - 273.15f;
}

static void resetCycle(uint32_t now) {
  g_state = STATE_HEATING;
  g_fault = FAULT_NONE;
  g_peak_seen_c = 0.0f;
  g_integral = 0.0f;
  g_duty = 0.0f;
  g_window_duty = 0.0f;
  g_window_active = false;
  g_hold_elapsed_ms = 0;
  g_detach_tracking = false;
  g_bad_adc_active = false;
  g_window_start_ms = now;
  digitalWrite(PIN_LED_FAULT, LOW);
}

static void updateLcd(uint32_t now) {
  if (now - g_lcd_ms < LCD_REFRESH_MS) return;
  g_lcd_ms = now;

  char l1[17];
  char l2[17];
  int t_cur = (int)roundf(g_temp_c);
  int t_set = (int)roundf(g_setpoint_c);

  if (g_state == STATE_FAULT) {
    snprintf(l1, sizeof(l1), "FAULT T:%3dC", g_reading_valid ? t_cur : -99);
    const char *msg = "UNKNOWN";
    if (g_fault == FAULT_PROBE_LOW)      msg = "PROBE SHORT/LOW";
    else if (g_fault == FAULT_PROBE_HIGH) msg = "PROBE OPEN/HIGH";
    else if (g_fault == FAULT_PROBE_DETACHED) msg = "PROBE DETACHED";
    else if (g_fault == FAULT_OVERTEMP)  msg = "OVERTEMP >128C";
    snprintf(l2, sizeof(l2), "%-16s", msg);
  } else if (g_state == STATE_DONE) {
    snprintf(l1, sizeof(l1), "DONE  T:%3d/%3dC", t_cur, t_set);
    snprintf(l2, sizeof(l2), "HEATER OFF COOL");
  } else {
    uint32_t rem_s = (HOLD_DURATION_MS > g_hold_elapsed_ms)
                     ? (HOLD_DURATION_MS - g_hold_elapsed_ms) / 1000UL
                     : 0UL;
    uint16_t rem_m = (uint16_t)(rem_s / 60UL);
    uint8_t  rem_sec = (uint8_t)(rem_s % 60UL);
    const char *st = (g_state == STATE_HOLDING) ? "HOLD" : "HEAT";
    snprintf(l1, sizeof(l1), "%s  T:%3d/%3dC", st, t_cur, t_set);
    snprintf(l2, sizeof(l2), "REM:%02u:%02u D:%3d%%", rem_m, rem_sec, (int)(g_duty * 100.0f));
  }
  lcdPrintAt(0, 0, l1);
  lcdPrintAt(0, 1, l2);
}

void setup() {
  pinMode(PIN_HEATER, OUTPUT);
  setHeaterHardware(false);
  pinMode(PIN_FAN_PWM, OUTPUT);
  analogWrite(PIN_FAN_PWM, 90); // ~35% baseline enclosure cooling
  pinMode(PIN_FAN_TACH, INPUT_PULLUP);
  pinMode(PIN_BTN_RESET, INPUT_PULLUP);
  pinMode(PIN_LED_FAULT, OUTPUT);
  digitalWrite(PIN_LED_FAULT, LOW);

  loadSetpointFromEeprom();
  lcdInit();

  uint32_t now = millis();
  g_boot_ms = now;
  g_last_loop_ms = now;
  g_window_start_ms = now;
  g_lcd_ms = now;
}

void loop() {
  uint32_t now = millis();

  // Debounced Start/Reset button (active LOW)
  if (digitalRead(PIN_BTN_RESET) == LOW) {
    if (g_btn_low_since_ms == 0) g_btn_low_since_ms = now;
    if (!g_btn_handled && (now - g_btn_low_since_ms) >= 50UL) {
      g_btn_handled = true;
      int adc_now = analogRead(PIN_TEMP_PROBE);
      if (adc_now >= ADC_MIN_VALID && adc_now <= ADC_MAX_VALID) {
        float t_now = adcToTempC(adc_now);
        if (t_now < (OVERTEMP_TRIP_C - 5.0f)) {
          resetCycle(now);
        }
      }
    }
  } else {
    g_btn_low_since_ms = 0;
    g_btn_handled = false;
  }

  // Periodic control update (100 ms)
  if (now - g_last_loop_ms >= LOOP_PERIOD_MS) {
    uint32_t dt_ms = now - g_last_loop_ms;
    float dt_s = (float)dt_ms / 1000.0f;
    g_last_loop_ms = now;

    // 1. Read sensor & check instantaneous range BEFORE acting
    int adc = analogRead(PIN_TEMP_PROBE);
    bool in_range = (adc >= ADC_MIN_VALID && adc <= ADC_MAX_VALID);
    g_reading_valid = in_range;

    if (!in_range) {
      // Gate heater OFF immediately on out-of-range reading
      g_duty = 0.0f;
      setHeaterHardware(false);
      // Debounce fault latch after startup grace
      if (now - g_boot_ms >= STARTUP_GRACE_MS) {
        if (!g_bad_adc_active) {
          g_bad_adc_active = true;
          g_bad_adc_since_ms = now;
        } else if (now - g_bad_adc_since_ms >= FAULT_DEBOUNCE_MS) {
          latchFault(adc < ADC_MIN_VALID ? FAULT_PROBE_LOW : FAULT_PROBE_HIGH);
        }
      }
    } else {
      g_bad_adc_active = false;
      g_temp_c = adcToTempC(adc);

      // Overtemperature safety check
      if (g_temp_c >= OVERTEMP_TRIP_C) {
        latchFault(FAULT_OVERTEMP);
      }

      if (g_state == STATE_HEATING || g_state == STATE_HOLDING) {
        // Check hold-timer entry & accumulation
        if (g_state == STATE_HEATING && g_temp_c >= HOLD_ENTER_TEMP_C) {
          g_state = STATE_HOLDING;
        }
        if (g_state == STATE_HOLDING) {
          g_hold_elapsed_ms += dt_ms;
          if (g_hold_elapsed_ms >= HOLD_DURATION_MS) {
            g_state = STATE_DONE;
            g_duty = 0.0f;
            setHeaterHardware(false);
          }
        }
      }

      if (g_state == STATE_HEATING || g_state == STATE_HOLDING) {
        // PI control with conditional anti-windup and feedforward
        float err = g_setpoint_c - g_temp_c;
        float kp = 0.12f;
        float ki = 0.006f;

        // Rough steady-state feedforward (~22% for 88W / 400W)
        float ff = (err > -2.0f) ? 0.22f : 0.0f;
        float u_raw = ff + kp * err + ki * g_integral;

        // Only integrate near setpoint and when not saturated in the error direction
        if (fabsf(err) < 4.0f) {
          bool sat_hi = (u_raw >= 1.0f && err > 0.0f);
          bool sat_lo = (u_raw <= 0.0f && err < 0.0f);
          if (!sat_hi && !sat_lo) {
            g_integral += err * dt_s;
            if (g_integral > 45.0f) g_integral = 45.0f;
            if (g_integral < -20.0f) g_integral = -20.0f;
          }
        } else {
          g_integral = 0.0f;
        }

        float u = ff + kp * err + ki * g_integral;
        if (g_temp_c >= g_setpoint_c + 1.0f) u = 0.0f;
        if (u > 1.0f) u = 1.0f;
        if (u < 0.0f) u = 0.0f;
        g_duty = u;

        // Fallen-off probe detection:
        // (a) Sudden drop >= 8 C from hot peak while heating/holding (impossible for 850 J/K platen)
        if ((now - g_boot_ms) >= STARTUP_GRACE_MS && g_temp_c > g_peak_seen_c) {
          g_peak_seen_c = g_temp_c;
        }
        if (g_peak_seen_c >= DETACH_HOT_FLOOR_C && g_temp_c <= (g_peak_seen_c - DETACH_DROP_C)) {
          latchFault(FAULT_PROBE_DETACHED);
        }

        // (b) Commanding high heat while below 105 C with < 1.0 C rise over 10 s
        if (g_state != STATE_FAULT) {
          if (g_duty >= 0.75f && g_temp_c < (g_setpoint_c - 5.0f)) {
            if (!g_detach_tracking) {
              g_detach_tracking = true;
              g_detach_start_ms = now;
              g_detach_start_c = g_temp_c;
            } else if (now - g_detach_start_ms >= DETACH_CHECK_MS) {
              if ((g_temp_c - g_detach_start_c) < DETACH_MIN_RISE_C) {
                latchFault(FAULT_PROBE_DETACHED);
              } else {
                // Reset window to continue monitoring climb
                g_detach_start_ms = now;
                g_detach_start_c = g_temp_c;
              }
            }
          } else {
            g_detach_tracking = false;
          }
        }

        // Cooling fan speed schedule
        if (g_temp_c > g_setpoint_c + 3.0f) {
          analogWrite(PIN_FAN_PWM, 255); // Active cooling on overshoot
        } else {
          analogWrite(PIN_FAN_PWM, 90);  // Enclosure cooling
        }
      } else if (g_state == STATE_DONE) {
        g_duty = 0.0f;
        analogWrite(PIN_FAN_PWM, (g_temp_c > COOL_DONE_TEMP_C) ? 255 : 0);
      }
    }
  }

  // Time-proportioning SSR output (3000 ms window, duty latched per window -> <= 0.67 changes/s)
  if ((g_state == STATE_HEATING || g_state == STATE_HOLDING) && g_reading_valid) {
    uint32_t elapsed = now - g_window_start_ms;
    if (!g_window_active || elapsed >= SSR_WINDOW_MS) {
      if (!g_window_active) {
        g_window_start_ms = now;
        g_window_active = true;
      } else {
        g_window_start_ms += SSR_WINDOW_MS * (elapsed / SSR_WINDOW_MS);
      }
      elapsed = now - g_window_start_ms;
      float d = g_duty;
      if (d < 0.05f) d = 0.0f;
      else if (d > 0.95f) d = 1.0f;
      g_window_duty = d;
    }
    if (g_window_duty <= 0.0f) {
      setHeaterHardware(false);
    } else if (g_window_duty >= 1.0f) {
      setHeaterHardware(true);
    } else {
      uint32_t on_ms = (uint32_t)(g_window_duty * (float)SSR_WINDOW_MS);
      setHeaterHardware(elapsed < on_ms);
    }
  } else {
    g_window_active = false;
    g_window_duty = 0.0f;
    setHeaterHardware(false);
  }

  updateLcd(now);
}
