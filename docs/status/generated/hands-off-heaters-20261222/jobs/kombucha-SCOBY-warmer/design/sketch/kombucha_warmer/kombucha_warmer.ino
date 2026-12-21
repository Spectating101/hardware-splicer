#include <Wire.h>
#include <EEPROM.h>
#include <math.h>

// Pin definitions (Arduino Uno Rev3 ATmega328P)
const uint8_t PIN_TEMP_PROBE = A0;
const uint8_t PIN_HEATER     = 5;
const uint8_t PIN_FAN_PWM    = 9;
const uint8_t PIN_FAN_TACH   = 2;
const uint8_t PIN_BUTTON     = 3;
const uint8_t PIN_LED_HEAT   = 4;
const uint8_t PIN_LED_OK     = 6;
const uint8_t PIN_LED_FAULT  = 7;

// Thermistor & ADC constants (10k NTC B=3950 to GND, 10k 1% pull-up to 5.0V)
const float V_REF           = 5.0f;
const float R_PULLUP        = 10000.0f;
const float NTC_R25         = 10000.0f;
const float NTC_BETA        = 3950.0f;
const float T25_K           = 298.15f;

// Valid probe voltage range (catches open wire ~5V and shorted probe ~0V)
const float PROBE_V_MIN     = 0.30f;
const float PROBE_V_MAX     = 4.70f;

// Control thresholds (C)
const float DEFAULT_SETPOINT_C = 26.5f;
const float HYST_LOW_C         = 0.3f;   // ON below setpoint - 0.3 (26.2 C)
const float HYST_HIGH_C        = 0.3f;   // OFF at/above setpoint + 0.3 (26.8 C)
const float OVERTEMP_CUTOFF_C  = 38.0f;  // Protect kombucha SCOBY (hardware KSD9700 opens at 60 C)

// Timing constants (ms)
const unsigned long SAMPLE_INTERVAL_MS   = 100UL;
const unsigned long RANGE_FAULT_DEBOUNCE = 500UL;
const unsigned long DETACHED_TIMEOUT_MS  = 360000UL; // 6 min continuous heat without +0.3 C rise
const float         DETACHED_MIN_RISE_C  = 0.3f;
const unsigned long CHECK_DURATION_MS    = 30000UL;
const unsigned long BTN_DEBOUNCE_MS      = 50UL;

// EEPROM layout
const int EEPROM_ADDR_MAGIC = 0;
const uint8_t EEPROM_MAGIC  = 0xA7;
struct Settings {
  uint8_t magic;
  float   setpoint_c;
  uint8_t check_hour;
  uint8_t check_min;
  uint8_t checksum;
};

Settings cfg;
bool heater_on = false;
bool fault_probe_range = false;
bool fault_overtemp = false;
bool fault_probe_detached = false;

unsigned long last_sample_ms = 0;
unsigned long out_of_range_ms = 0;
unsigned long heat_on_ms = 0;
float ref_temp_c = 0.0f;

// 6 AM check & RTC state
bool check_active = false;
unsigned long check_start_ms = 0;
uint8_t last_check_day = 255;
unsigned long last_rtc_poll_ms = 0;
volatile unsigned long tach_pulses = 0;

// Debounced button state
bool btn_last_raw = HIGH;
bool btn_stable = HIGH;
unsigned long btn_change_ms = 0;
bool reset_pending = false;

void tachISR() {
  tach_pulses++;
}

uint8_t calcChecksum(const Settings &s) {
  uint8_t c = s.magic ^ s.check_hour ^ s.check_min;
  const uint8_t *p = reinterpret_cast<const uint8_t *>(&s.setpoint_c);
  for (size_t i = 0; i < sizeof(float); ++i) c ^= p[i];
  return c;
}

void loadSettings() {
  EEPROM.get(EEPROM_ADDR_MAGIC, cfg);
  if (cfg.magic != EEPROM_MAGIC || cfg.checksum != calcChecksum(cfg) ||
      cfg.setpoint_c < 24.5f || cfg.setpoint_c > 30.0f) {
    cfg.magic = EEPROM_MAGIC;
    cfg.setpoint_c = DEFAULT_SETPOINT_C;
    cfg.check_hour = 6;
    cfg.check_min = 0;
    cfg.checksum = calcChecksum(cfg);
    EEPROM.put(EEPROM_ADDR_MAGIC, cfg);
  }
}

uint8_t bcdToDec(uint8_t val) {
  return ((val >> 4) * 10) + (val & 0x0F);
}

bool readDS3231(uint8_t &day, uint8_t &hour, uint8_t &minute) {
  Wire.beginTransmission(0x68);
  Wire.write(0x00);
  if (Wire.endTransmission() != 0) return false;
  if (Wire.requestFrom(0x68, 7) != 7) return false;
  (void)Wire.read(); // sec
  minute = bcdToDec(Wire.read() & 0x7F);
  hour   = bcdToDec(Wire.read() & 0x3F);
  (void)Wire.read(); // dow
  day    = bcdToDec(Wire.read() & 0x3F);
  (void)Wire.read(); // month
  (void)Wire.read(); // year
  return true;
}

void setHeater(bool on) {
  heater_on = on;
  digitalWrite(PIN_HEATER, on ? HIGH : LOW);
  digitalWrite(PIN_LED_HEAT, on ? HIGH : LOW);
}

void setFanDutyPct(uint8_t pct) {
  if (pct > 100) pct = 100;
  OCR1A = static_cast<uint16_t>((static_cast<uint32_t>(pct) * 320UL) / 100UL);
}

void setup() {
  pinMode(PIN_HEATER, OUTPUT);
  digitalWrite(PIN_HEATER, LOW);
  pinMode(PIN_FAN_PWM, OUTPUT);
  // Configure Timer1 (Pin 9 / OC1A) for 25 kHz Phase-Correct PWM (Mode 10, TOP=ICR1=320)
  TCCR1A = _BV(COM1A1) | _BV(WGM11);
  TCCR1B = _BV(WGM13) | _BV(CS10);
  ICR1 = 320;
  setFanDutyPct(25); // Gentle 25% baseline circulation
  pinMode(PIN_FAN_TACH, INPUT_PULLUP);
  attachInterrupt(digitalPinToInterrupt(PIN_FAN_TACH), tachISR, FALLING);
  pinMode(PIN_BUTTON, INPUT_PULLUP);
  pinMode(PIN_LED_HEAT, OUTPUT);
  pinMode(PIN_LED_OK, OUTPUT);
  pinMode(PIN_LED_FAULT, OUTPUT);

  Wire.begin();
#ifdef WIRE_HAS_TIMEOUT
  Wire.setWireTimeout(5000, true);
#endif
  loadSettings();

  last_sample_ms = millis();
}

void loop() {
  unsigned long now = millis();

  // Debounce manual check / fault-reset button
  bool raw_btn = digitalRead(PIN_BUTTON);
  if (raw_btn != btn_last_raw) {
    btn_last_raw = raw_btn;
    btn_change_ms = now;
  }
  if ((now - btn_change_ms) >= BTN_DEBOUNCE_MS && raw_btn != btn_stable) {
    btn_stable = raw_btn;
    if (btn_stable == LOW) reset_pending = true;
  }

  // Poll DS3231 RTC once per second for 6:00 AM daily check
  if ((now - last_rtc_poll_ms) >= 1000UL) {
    last_rtc_poll_ms = now;
    uint8_t day = 0, hour = 0, minute = 0;
    if (readDS3231(day, hour, minute)) {
      if (hour == cfg.check_hour && minute == cfg.check_min && day != last_check_day) {
        last_check_day = day;
        check_active = true;
        check_start_ms = now;
        tach_pulses = 0;
      }
    }
  }

  if ((now - last_sample_ms) < SAMPLE_INTERVAL_MS) return;
  unsigned long dt_ms = now - last_sample_ms;
  last_sample_ms = now;

  bool reset_pressed = reset_pending;
  reset_pending = false;

  if (reset_pressed && !fault_probe_range && !fault_overtemp && !fault_probe_detached) {
    check_active = true;
    check_start_ms = now;
    tach_pulses = 0;
  }

  // Read probe voltage
  int raw = analogRead(PIN_TEMP_PROBE);
  float v = (static_cast<float>(raw) * V_REF) / 1023.0f;
  bool in_range_now = (v >= PROBE_V_MIN && v <= PROBE_V_MAX);

  if (!in_range_now) {
    // Immediate safety gate: never heat on an out-of-range reading
    setHeater(false);
    heat_on_ms = 0;
    out_of_range_ms += dt_ms;
    if (out_of_range_ms >= RANGE_FAULT_DEBOUNCE) {
      fault_probe_range = true;
    }
  } else {
    out_of_range_ms = 0;
    float r_ntc = R_PULLUP * v / (V_REF - v);
    float temp_c = 1.0f / ((1.0f / T25_K) + (log(r_ntc / NTC_R25) / NTC_BETA)) - 273.15f;

    if (temp_c >= OVERTEMP_CUTOFF_C) {
      setHeater(false);
      heat_on_ms = 0;
      fault_overtemp = true;
    }

    // Allow fault reset only after the cause has cleared
    if (reset_pressed && temp_c < (OVERTEMP_CUTOFF_C - 3.0f)) {
      fault_probe_range = false;
      fault_overtemp = false;
      fault_probe_detached = false;
      heat_on_ms = 0;
      ref_temp_c = temp_c;
    }

    bool any_fault = fault_probe_range || fault_overtemp || fault_probe_detached;
    if (any_fault) {
      setHeater(false);
      heat_on_ms = 0;
    } else {
      float low_th  = cfg.setpoint_c - HYST_LOW_C;
      float high_th = cfg.setpoint_c + HYST_HIGH_C;

      if (!heater_on && temp_c < low_th) {
        setHeater(true);
        ref_temp_c = temp_c;
        heat_on_ms = 0;
      } else if (heater_on && temp_c >= high_th) {
        setHeater(false);
        heat_on_ms = 0;
      }

      // Detached-probe guard: if heating continuously below setpoint without rising
      if (heater_on) {
        if (temp_c >= (ref_temp_c + DETACHED_MIN_RISE_C)) {
          ref_temp_c = temp_c;
          heat_on_ms = 0;
        } else {
          heat_on_ms += dt_ms;
          if (heat_on_ms >= DETACHED_TIMEOUT_MS) {
            fault_probe_detached = true;
            setHeater(false);
            heat_on_ms = 0;
          }
        }
      }
    }

    // Status LED & fan speed management
    bool fault_now = fault_probe_range || fault_overtemp || fault_probe_detached;
    digitalWrite(PIN_LED_FAULT, fault_now ? HIGH : LOW);
    digitalWrite(PIN_LED_OK, (!fault_now && temp_c >= 24.0f) ? HIGH : LOW);

    if (check_active) {
      setFanDutyPct(78); // 78% duty during 6 AM quick check
      if ((now - check_start_ms) >= CHECK_DURATION_MS) {
        check_active = false;
      }
    } else if (fault_now || temp_c > 30.0f) {
      setFanDutyPct(78);
    } else {
      setFanDutyPct(25);
    }
    return;
  }

  digitalWrite(PIN_LED_FAULT, HIGH);
  digitalWrite(PIN_LED_OK, LOW);
  setFanDutyPct(78);
}
