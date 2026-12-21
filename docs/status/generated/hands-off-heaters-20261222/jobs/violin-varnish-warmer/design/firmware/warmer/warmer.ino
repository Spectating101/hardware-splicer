// Violin Varnish Warming Cabinet Firmware
// Target: Arduino Uno (ATmega328P), ADC 0-5.0 V (10-bit 0..1023)
// Holds chamber at 48.0 C for 90 minutes (adjustable 10-240 min), then shuts off.
// Overheat or sensor fault -> heater OFF immediately, latched buzzer ON only.

#include <Arduino.h>
#include <EEPROM.h>
#include <math.h>

// Pin assignments (must match design/machine.json controller.pins)
const int PIN_HEATER     = 9;   // Zero-cross SSR control (HIGH = ON)
const int PIN_TEMP_PROBE = A0;  // 10k pull-up to 5V, 10k NTC (B=3950) to GND
const int PIN_ALARM      = 8;   // Active 5V buzzer (HIGH = ON)
const int PIN_FAN_PWM    = 3;   // 12V 4-pin server fan PWM (~27% circulation)
const int PIN_START_BTN  = 2;   // Start / Fault Reset pushbutton (active LOW)
const int PIN_BTN_MINUS  = 4;   // Timer -10 min pushbutton (active LOW)
const int PIN_BTN_PLUS   = 5;   // Timer +10 min pushbutton (active LOW)
const int PIN_OLED_SDA   = A4;  // Soft I2C SDA to 0.96" SSD1306 OLED
const int PIN_OLED_SCL   = A5;  // Soft I2C SCL to 0.96" SSD1306 OLED

// EEPROM addresses (persists user timer duration across power cuts)
const int EEPROM_ADDR_MAGIC = 0x00;
const int EEPROM_ADDR_MIN   = 0x01; // 2 bytes (uint16_t)
const uint8_t EEPROM_MAGIC  = 0xA5;

// Control & safety parameters
const float SETPOINT_C          = 48.0f;
const float HOLD_ENTRY_C        = 47.0f;
const float OVERHEAT_ABS_C      = 54.0f;
const float OVERHEAT_WARN_C     = 50.0f;
const float RESET_MAX_TEMP_C    = 50.0f;
const unsigned long WINDOW_MS   = 1000UL; // 1 s SSR time-proportioning

// NTC parameters: MF52A103F3950 with 10k pull-up to 5.0V
const float R_PULLUP   = 10000.0f;
const float NTC_R0     = 10000.0f;
const float NTC_B      = 3950.0f;
const float T0_K       = 298.15f;

// ADC fault bounds (10-bit 0..1023)
const int ADC_MIN_VALID = 20;   // < ~0.10 V (shorted / > 115 C)
const int ADC_MAX_VALID = 1000; // > ~4.89 V (open / < -30 C)

enum State {
  STATE_HEAT,
  STATE_HOLD,
  STATE_DONE,
  STATE_FAULT
};

State state = STATE_HEAT;
uint16_t hold_target_min = 90;
unsigned long hold_elapsed_ms = 0;
unsigned long last_loop_ms = 0;
unsigned long last_oled_ms = 0;

// PI state
float integral_err = 0.0f;
float duty = 0.0f;

// Fault & probe-detach tracking
bool alarm_on = false;
unsigned long bad_adc_since_ms = 0;
bool bad_adc_active = false;

unsigned long heater_off_ms = 0;
bool rate_ref_recorded = false;
float rate_ref_temp_c = 0.0f;
unsigned long rate_ref_ms = 0;

unsigned long full_heat_ms = 0;
float heat_start_temp_c = 0.0f;
bool heat_start_recorded = false;
float heat_peak_c = -999.0f;

// Output pin caches (avoid redundant AVR register writes on every loop pass)
int last_fan_pwm = -1;
int last_heater_pin = -1;
int last_alarm_pin = -1;

// Button debounce state
struct Button {
  int pin;
  bool last_raw;
  bool stable;
  unsigned long changed_ms;
};
Button btn_start = {PIN_START_BTN, HIGH, HIGH, 0};
Button btn_minus = {PIN_BTN_MINUS, HIGH, HIGH, 0};
Button btn_plus  = {PIN_BTN_PLUS,  HIGH, HIGH, 0};

//Minimal non-blocking open-drain soft I2C for SSD1306 (0x3C)
static inline void sdaLow() { pinMode(PIN_OLED_SDA, OUTPUT); digitalWrite(PIN_OLED_SDA, LOW); }
static inline void sdaRel() { pinMode(PIN_OLED_SDA, INPUT_PULLUP); }
static inline void sclLow() { pinMode(PIN_OLED_SCL, OUTPUT); digitalWrite(PIN_OLED_SCL, LOW); }
static inline void sclRel() { pinMode(PIN_OLED_SCL, INPUT_PULLUP); }

void i2cStart() { sdaRel(); sclRel(); sdaLow(); sclLow(); }
void i2cStop()  { sdaLow(); sclRel(); sdaRel(); }
bool i2cWrite(uint8_t b) {
  for (uint8_t i = 0; i < 8; i++) {
    if (b & 0x80) sdaRel(); else sdaLow();
    sclRel(); sclLow();
    b <<= 1;
  }
  sdaRel(); sclRel();
  bool ack = (digitalRead(PIN_OLED_SDA) == LOW);
  sclLow();
  return ack;
}
void oledCmd(uint8_t c) {
  i2cStart();
  if (i2cWrite(0x78)) { i2cWrite(0x00); i2cWrite(c); }
  i2cStop();
}
void oledInit() {
  sdaRel(); sclRel();
  oledCmd(0xAE); oledCmd(0x20); oledCmd(0x00);
  oledCmd(0x8D); oledCmd(0x14); oledCmd(0xAF);
}
void oledClear() {
  oledCmd(0x21); oledCmd(0); oledCmd(127);
  oledCmd(0x22); oledCmd(0); oledCmd(7);
  i2cStart();
  if (i2cWrite(0x78)) {
    i2cWrite(0x40);
    for (int i = 0; i < 1024; i++) i2cWrite(0x00);
  }
  i2cStop();
}

// 5x7 minimal digit + status glyph helper for OLED
const uint8_t DIGITS[10][5] = {
  {0x3E,0x51,0x49,0x45,0x3E}, {0x00,0x42,0x7F,0x40,0x00},
  {0x42,0x61,0x51,0x49,0x46}, {0x21,0x41,0x45,0x4B,0x31},
  {0x18,0x14,0x12,0x7F,0x10}, {0x27,0x45,0x45,0x45,0x39},
  {0x3C,0x4A,0x49,0x49,0x30}, {0x01,0x71,0x09,0x05,0x03},
  {0x36,0x49,0x49,0x49,0x36}, {0x06,0x49,0x49,0x29,0x1E}
};
void oledDrawNum(uint8_t col, uint8_t page, int val, uint8_t width) {
  oledCmd(0x21); oledCmd(col); oledCmd(127);
  oledCmd(0x22); oledCmd(page); oledCmd(page);
  i2cStart();
  if (i2cWrite(0x78)) {
    i2cWrite(0x40);
    int div = 1;
    for (uint8_t i = 1; i < width; i++) div *= 10;
    for (uint8_t d = 0; d < width; d++) {
      int digit = (val / div) % 10;
      if (digit < 0) digit = 0;
      for (uint8_t k = 0; k < 5; k++) i2cWrite(DIGITS[digit][k]);
      i2cWrite(0x00);
      div /= 10;
    }
  }
  i2cStop();
}

void saveTimerMinutes(uint16_t mins) {
  EEPROM.update(EEPROM_ADDR_MAGIC, EEPROM_MAGIC);
  EEPROM.update(EEPROM_ADDR_MIN, (uint8_t)(mins & 0xFF));
  EEPROM.update(EEPROM_ADDR_MIN + 1, (uint8_t)(mins >> 8));
}

uint16_t loadTimerMinutes() {
  if (EEPROM.read(EEPROM_ADDR_MAGIC) != EEPROM_MAGIC) {
    saveTimerMinutes(90);
    return 90;
  }
  uint16_t m = (uint16_t)EEPROM.read(EEPROM_ADDR_MIN) |
               ((uint16_t)EEPROM.read(EEPROM_ADDR_MIN + 1) << 8);
  if (m < 10 || m > 240) m = 90;
  return m;
}

bool readButtonPress(Button &b, unsigned long now) {
  bool raw = digitalRead(b.pin);
  if (raw != b.last_raw) {
    b.last_raw = raw;
    b.changed_ms = now;
  }
  if ((now - b.changed_ms) >= 50UL && raw != b.stable) {
    b.stable = raw;
    if (b.stable == LOW) return true;
  }
  return false;
}

float readTempC(bool &valid) {
  int adc = analogRead(PIN_TEMP_PROBE);
  if (adc <= ADC_MIN_VALID || adc >= ADC_MAX_VALID) {
    valid = false;
    return -999.0f;
  }
  valid = true;
  float r_ntc = R_PULLUP * ((float)adc / (1023.0f - (float)adc));
  float inv_t = (1.0f / T0_K) + (1.0f / NTC_B) * logf(r_ntc / NTC_R0);
  return (1.0f / inv_t) - 273.15f;
}

void setup() {
  pinMode(PIN_HEATER, OUTPUT);
  digitalWrite(PIN_HEATER, LOW);
  last_heater_pin = LOW;
  pinMode(PIN_ALARM, OUTPUT);
  digitalWrite(PIN_ALARM, LOW);
  last_alarm_pin = LOW;
  pinMode(PIN_FAN_PWM, OUTPUT);
  analogWrite(PIN_FAN_PWM, 70); // ~27% duty gentle circulation
  last_fan_pwm = 70;
  pinMode(PIN_START_BTN, INPUT_PULLUP);
  pinMode(PIN_BTN_MINUS, INPUT_PULLUP);
  pinMode(PIN_BTN_PLUS, INPUT_PULLUP);

  hold_target_min = loadTimerMinutes();
  oledInit();
  oledClear();

  last_loop_ms = millis();
  last_oled_ms = last_loop_ms;

  bool ok = false;
  float t0 = readTempC(ok);
  if (ok && t0 >= OVERHEAT_ABS_C) {
    state = STATE_FAULT;
    alarm_on = true;
    digitalWrite(PIN_ALARM, HIGH);
    last_alarm_pin = HIGH;
  }
}

void loop() {
  unsigned long now = millis();
  unsigned long dt_ms = now - last_loop_ms;

  if (dt_ms >= 100UL) {
    last_loop_ms = now;
    float dt_s = (float)dt_ms / 1000.0f;

    bool valid = false;
    float temp_c = readTempC(valid);

    // Handle debounced UI buttons
    if (readButtonPress(btn_minus, now)) {
      if (hold_target_min > 10) {
        hold_target_min -= 10;
        saveTimerMinutes(hold_target_min);
      }
    }
    if (readButtonPress(btn_plus, now)) {
      if (hold_target_min <= 230) {
        hold_target_min += 10;
        saveTimerMinutes(hold_target_min);
      }
    }
    if (readButtonPress(btn_start, now)) {
      if (state == STATE_FAULT) {
        // Clear latched fault only once fault cause has gone
        if (valid && temp_c < RESET_MAX_TEMP_C) {
          state = STATE_HEAT;
          alarm_on = false;
          hold_elapsed_ms = 0;
          integral_err = 0.0f;
          bad_adc_active = false;
          heater_off_ms = 0;
          rate_ref_recorded = false;
          heat_start_recorded = false;
          full_heat_ms = 0;
          heat_peak_c = -999.0f;
        }
      } else if (state == STATE_DONE) {
        state = STATE_HEAT;
        hold_elapsed_ms = 0;
        integral_err = 0.0f;
        heat_start_recorded = false;
        full_heat_ms = 0;
        heat_peak_c = -999.0f;
      }
    }

    // 1. Sensor stuck / out-of-range check (immediate safe shutoff; debounce alarm 300ms)
    if (!valid) {
      duty = 0.0f;
      if (last_heater_pin != LOW) {
        digitalWrite(PIN_HEATER, LOW);
        last_heater_pin = LOW;
      }
      if (!bad_adc_active) {
        bad_adc_active = true;
        bad_adc_since_ms = now;
      } else if (now - bad_adc_since_ms >= 300UL) {
        state = STATE_FAULT;
        alarm_on = true;
      }
    } else {
      bad_adc_active = false;

      // 2. Overheat detection:
      //    - Absolute limit >= 54.0 C (3x 2C tolerance above 48 C hold) -> immediate overheat
      //    - Above 50.0 C AND rising > 0.025 C/s after heater commanded OFF >= 8s -> SSR failed closed
      if (temp_c >= OVERHEAT_ABS_C) {
        state = STATE_FAULT;
        alarm_on = true;
      }

      if (duty == 0.0f && state != STATE_FAULT) {
        heater_off_ms += dt_ms;
        if (heater_off_ms >= 8000UL && temp_c >= OVERHEAT_WARN_C) {
          if (!rate_ref_recorded) {
            rate_ref_recorded = true;
            rate_ref_temp_c = temp_c;
            rate_ref_ms = now;
          } else if (now - rate_ref_ms >= 5000UL) {
            float rate = (temp_c - rate_ref_temp_c) / ((float)(now - rate_ref_ms) / 1000.0f);
            rate_ref_temp_c = temp_c;
            rate_ref_ms = now;
            if (rate > 0.025f) {
              state = STATE_FAULT;
              alarm_on = true;
            }
          }
        }
      } else {
        heater_off_ms = 0;
        rate_ref_recorded = false;
      }

      // 3. Probe fallen-off / detached check:
      //    - Once in HOLD (>= 47 C reached), dropping below 44.5 C indicates detached probe
      //    - During active HEAT (duty >= 0.50), dropping >= 1.5 C from peak indicates detached probe
      //    - Stuck cold during full heat (duty >= 0.80, < 42 C) for 20s without >= 0.6 C rise
      if (state == STATE_HOLD && temp_c < 44.5f) {
        state = STATE_FAULT;
        alarm_on = true;
      }

      if (state == STATE_HEAT && duty >= 0.50f) {
        if (temp_c > heat_peak_c) {
          heat_peak_c = temp_c;
        } else if (heat_peak_c > -900.0f && (heat_peak_c - temp_c) >= 1.5f) {
          state = STATE_FAULT;
          alarm_on = true;
        }
      } else if (duty < 0.50f) {
        heat_peak_c = -999.0f;
      }

      if (state == STATE_HEAT && duty >= 0.80f && temp_c < 42.0f) {
        if (!heat_start_recorded) {
          heat_start_recorded = true;
          heat_start_temp_c = temp_c;
          full_heat_ms = 0;
        } else {
          full_heat_ms += dt_ms;
          if (full_heat_ms >= 20000UL && (temp_c - heat_start_temp_c) < 0.6f) {
            state = STATE_FAULT;
            alarm_on = true;
          }
        }
      } else if (duty < 0.80f) {
        heat_start_recorded = false;
        full_heat_ms = 0;
      }

      // 4. Normal state machine & 90-minute timer
      if (state == STATE_HEAT) {
        if (temp_c >= HOLD_ENTRY_C) {
          state = STATE_HOLD;
        }
      }
      if (state == STATE_HOLD) {
        hold_elapsed_ms += dt_ms;
        unsigned long target_ms = (unsigned long)hold_target_min * 60000UL;
        if (hold_elapsed_ms >= target_ms) {
          state = STATE_DONE;
        }
      }

      // 5. PI temperature controller with conditional anti-windup
      if (state == STATE_HEAT || state == STATE_HOLD) {
        if (temp_c >= SETPOINT_C + 0.8f) {
          duty = 0.0f;
          if (integral_err > 0.0f) {
            integral_err -= 0.5f * dt_s;
            if (integral_err < 0.0f) integral_err = 0.0f;
          }
        } else {
          float err = SETPOINT_C - temp_c;
          float new_i = integral_err;
          if (err < 5.0f && err > -3.0f) {
            new_i += err * dt_s;
          }
          if (new_i > 55.0f) new_i = 55.0f;
          if (new_i < 0.0f)  new_i = 0.0f;

          float u = 0.25f * err + 0.002f * new_i;
          if ((u > 0.0f && u < 1.0f) || (u >= 1.0f && err < 0.0f) || (u <= 0.0f && err > 0.0f)) {
            integral_err = new_i;
          }
          if (u > 1.0f) u = 1.0f;
          if (u < 0.0f) u = 0.0f;
          duty = u;
        }
      } else {
        duty = 0.0f;
      }
    }

    // Update OLED status once per second
    if (now - last_oled_ms >= 1000UL) {
      last_oled_ms = now;
      int t_disp = valid ? (int)(temp_c + 0.5f) : 999;
      unsigned long target_ms = (unsigned long)hold_target_min * 60000UL;
      unsigned long rem_s = (state == STATE_DONE) ? 0UL :
        ((target_ms > hold_elapsed_ms) ? (target_ms - hold_elapsed_ms) / 1000UL : 0UL);
      oledDrawNum(0, 1, t_disp, 3);
      oledDrawNum(0, 3, (int)(rem_s / 60UL), 3);
      oledDrawNum(24, 3, (int)(rem_s % 60UL), 2);
      oledDrawNum(0, 5, (int)state, 1);
    }
  }

  // Output stages: on overheat fault, shut heater & fan off and ring buzzer ONLY
  int target_heater = LOW;
  int target_fan = 70;
  if (state == STATE_FAULT || state == STATE_DONE) {
    duty = 0.0f;
    target_heater = LOW;
    target_fan = 0;
  } else {
    unsigned long phase = now % WINDOW_MS;
    unsigned long on_ms = (unsigned long)(duty * (float)WINDOW_MS);
    target_heater = (on_ms > 0 && phase < on_ms) ? HIGH : LOW;
    target_fan = 70;
  }

  if (target_heater != last_heater_pin) {
    digitalWrite(PIN_HEATER, target_heater);
    last_heater_pin = target_heater;
  }
  if (target_fan != last_fan_pwm) {
    analogWrite(PIN_FAN_PWM, target_fan);
    last_fan_pwm = target_fan;
  }
  int target_alarm = alarm_on ? HIGH : LOW;
  if (target_alarm != last_alarm_pin) {
    digitalWrite(PIN_ALARM, target_alarm);
    last_alarm_pin = target_alarm;
  }
}
