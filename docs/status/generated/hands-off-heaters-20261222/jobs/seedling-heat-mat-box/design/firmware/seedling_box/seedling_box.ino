#include <Arduino.h>
#include <EEPROM.h>
#include <Wire.h>
#include <math.h>

// Hardware pin assignments (Arduino Uno R3, 5.0 V logic)
static const uint8_t PIN_HEATER = 6;       // Zero-cross SSR control output (active HIGH)
static const uint8_t PIN_TEMP_PROBE = A0;  // 10k NTC (to GND) + 10k pull-up (to 5V)
static const uint8_t PIN_FAN_PWM = 9;      // 25 kHz / 490 Hz PWM to 4-pin 12V server fan
static const uint8_t PIN_RESET_BTN = 2;    // Fault reset / manual override button (active LOW)
static const uint8_t PIN_FAULT_LED = 13;   // On-board / panel fault indicator

// Probe constants (10k NTC B=3950 at 25 C, 10k 1% pull-up to 5.0 V)
static const float VREF_V = 5.0f;
static const float R_PULLUP_OHM = 10000.0f;
static const float NTC_R25_OHM = 10000.0f;
static const float NTC_BETA_K = 3950.0f;
static const float T25_K = 298.15f;

// Valid pin voltage window: [0.40 V, 4.40 V] covers approx [-15 C, +92 C]
// Outside this band indicates shorted-to-GND or open/shorted-to-5V probe.
static const float PROBE_V_MIN = 0.40f;
static const float PROBE_V_MAX = 4.40f;

// Timing & safety constants
static const unsigned long STARTUP_GRACE_MS = 100UL;
static const unsigned long PROBE_FAULT_DEBOUNCE_MS = 200UL;
static const unsigned long BTN_DEBOUNCE_MS = 50UL;
static const unsigned long CONTROL_DT_MS = 100UL;
static const unsigned long SSR_WINDOW_MS = 2000UL;
static const unsigned long SSR_MIN_DWELL_MS = 520UL;
static const unsigned long RTC_POLL_MS = 1000UL;

// Detached-probe watchdog: if heater delivers >= 6.5 s full-power equivalent
// while temperature stays below (setpoint - 0.3 C) without rising >= 0.35 C,
// probe has fallen off the heated mass (or heater is open).
static const float DETACHED_EQUIV_S = 6.5f;
static const float DETACHED_MIN_RISE_C = 0.35f;
static const float DETACHED_BAND_C = 0.30f;

// Daily schedule (DS3231 at 0x68): start at 05:30, standby at 21:30
static const uint8_t DS3231_ADDR = 0x68;
static const uint16_t START_MIN_OF_DAY = 5U * 60U + 30U;  // 05:30
static const uint16_t STOP_MIN_OF_DAY = 21U * 60U + 30U;  // 21:30

// EEPROM persistence layout (ATmega328P internal EEPROM)
static const int EEPROM_ADDR_MAGIC = 0;     // uint16_t 0x5348 ('SH')
static const int EEPROM_ADDR_SETPOINT = 2;  // float (4 bytes)
static const int EEPROM_ADDR_FAULT = 6;     // uint8_t fault code
static const int EEPROM_ADDR_CRC = 7;       // uint8_t XOR checksum
static const uint16_t EEPROM_MAGIC = 0x5348U;

enum FaultCode : uint8_t {
  FAULT_NONE = 0,
  FAULT_PROBE_RANGE = 1,
  FAULT_PROBE_DETACHED = 2
};

// Persisted configuration & latched fault state
static float setpoint_c = 28.0f;
static FaultCode fault_latched = FAULT_NONE;

// Runtime state
static unsigned long boot_ms = 0;
static unsigned long last_control_ms = 0;
static unsigned long window_start_ms = 0;
static unsigned long window_on_ms = 0;
static unsigned long last_rtc_ms = 0;
static unsigned long out_of_range_ms = 0;

static float duty_cycle = 0.0f;
static float duty_accum = 0.0f;
static bool window_initialized = false;
static float integral_term = 0.0f;
static float prev_temp_c = 25.0f;
static float filtered_dtemp_dt = 0.0f;
static bool temp_initialized = false;

static float progress_ref_temp_c = 0.0f;
static bool progress_ref_valid = false;
static float heater_equiv_s = 0.0f;

static bool rtc_present = false;
static bool schedule_active = true;  // Default active when no RTC attached (plant simulation)
static bool manual_override = false;

static uint8_t last_btn_raw = HIGH;
static uint8_t btn_stable = HIGH;
static unsigned long btn_change_ms = 0;

static uint8_t bcd_to_dec(uint8_t bcd) {
  return (uint8_t)(((bcd >> 4) * 10U) + (bcd & 0x0FU));
}

static uint8_t compute_eeprom_crc(float sp, uint8_t flt) {
  const uint8_t *p = (const uint8_t *)&sp;
  uint8_t crc = 0xA5U ^ flt;
  for (uint8_t i = 0; i < sizeof(float); ++i) {
    crc ^= p[i];
  }
  return crc;
}

static void save_eeprom_state() {
  uint8_t crc = compute_eeprom_crc(setpoint_c, (uint8_t)fault_latched);
  EEPROM.put(EEPROM_ADDR_MAGIC, EEPROM_MAGIC);
  EEPROM.put(EEPROM_ADDR_SETPOINT, setpoint_c);
  EEPROM.update(EEPROM_ADDR_FAULT, (uint8_t)fault_latched);
  EEPROM.update(EEPROM_ADDR_CRC, crc);
}

static void load_eeprom_state() {
  uint16_t magic = 0;
  float sp = 28.0f;
  uint8_t flt = 0;
  uint8_t crc = 0;
  EEPROM.get(EEPROM_ADDR_MAGIC, magic);
  EEPROM.get(EEPROM_ADDR_SETPOINT, sp);
  flt = EEPROM.read(EEPROM_ADDR_FAULT);
  crc = EEPROM.read(EEPROM_ADDR_CRC);
  if (magic == EEPROM_MAGIC &&
      crc == compute_eeprom_crc(sp, flt) &&
      isfinite(sp) && sp >= 15.0f && sp <= 40.0f &&
      flt <= (uint8_t)FAULT_PROBE_DETACHED) {
    setpoint_c = sp;
    fault_latched = (FaultCode)flt;
  } else {
    setpoint_c = 28.0f;
    fault_latched = FAULT_NONE;
    save_eeprom_state();
  }
}

static void latch_fault(FaultCode code) {
  if (fault_latched == FAULT_NONE) {
    fault_latched = code;
    save_eeprom_state();
  }
  duty_cycle = 0.0f;
  duty_accum = 0.0f;
  window_on_ms = 0;
  digitalWrite(PIN_HEATER, LOW);
  digitalWrite(PIN_FAULT_LED, HIGH);
  analogWrite(PIN_FAN_PWM, 255);
}

static void latch_ssr_window() {
  if (fault_latched != FAULT_NONE || !schedule_active || duty_cycle <= 0.005f) {
    duty_accum = 0.0f;
    window_on_ms = 0;
    return;
  }
  duty_accum += duty_cycle;
  if (duty_accum > 1.25f) {
    duty_accum = 1.25f;
  }
  unsigned long target_ms = (unsigned long)(duty_accum * (float)SSR_WINDOW_MS + 0.5f);
  if (target_ms >= SSR_WINDOW_MS - (SSR_MIN_DWELL_MS / 2UL)) {
    window_on_ms = SSR_WINDOW_MS;
    duty_accum -= 1.0f;
  } else if (target_ms > (SSR_WINDOW_MS - SSR_MIN_DWELL_MS)) {
    window_on_ms = SSR_WINDOW_MS - SSR_MIN_DWELL_MS;
    duty_accum -= (float)window_on_ms / (float)SSR_WINDOW_MS;
  } else if (target_ms >= SSR_MIN_DWELL_MS) {
    window_on_ms = target_ms;
    duty_accum -= (float)window_on_ms / (float)SSR_WINDOW_MS;
  } else {
    window_on_ms = 0;
  }
  if (duty_accum < -0.25f) {
    duty_accum = -0.25f;
  }
}

static void poll_rtc_schedule() {
  Wire.beginTransmission(DS3231_ADDR);
  Wire.write((uint8_t)0x00);
  if (Wire.endTransmission() != 0) {
    rtc_present = false;
    schedule_active = true;
    return;
  }
  if (Wire.requestFrom(DS3231_ADDR, (uint8_t)3) < 3) {
    rtc_present = false;
    schedule_active = true;
    return;
  }
  uint8_t sec_reg = Wire.read();
  uint8_t min_reg = Wire.read();
  uint8_t hr_reg = Wire.read();
  (void)sec_reg;

  // Read DS3231 status register 0x0F to check Oscillator Stop Flag (OSF bit 7)
  Wire.beginTransmission(DS3231_ADDR);
  Wire.write((uint8_t)0x0F);
  if (Wire.endTransmission() != 0 || Wire.requestFrom(DS3231_ADDR, (uint8_t)1) < 1) {
    rtc_present = false;
    schedule_active = true;
    return;
  }
  uint8_t status_reg = Wire.read();
  rtc_present = true;
  if (status_reg & 0x80U) {
    // Clock lost backup battery (OSF=1): halt scheduled heating until clock is re-set
    // (or operator toggles manual override via PBS-16MM-NO).
    schedule_active = manual_override;
    return;
  }
  uint8_t minutes = bcd_to_dec(min_reg & 0x7FU);
  uint8_t hours = 0;
  if (hr_reg & 0x40U) {
    // 12-hour mode: bit 5 is PM flag, bits 4:0 are 1..12
    hours = bcd_to_dec(hr_reg & 0x1FU) % 12U;
    if (hr_reg & 0x20U) {
      hours += 12U;
    }
  } else {
    hours = bcd_to_dec(hr_reg & 0x3FU);
  }
  uint16_t min_of_day = (uint16_t)hours * 60U + (uint16_t)minutes;
  bool in_window = (min_of_day >= START_MIN_OF_DAY) && (min_of_day < STOP_MIN_OF_DAY);
  schedule_active = in_window || manual_override;
}

static bool read_probe_volts(float *v_out) {
  uint32_t sum = 0;
  for (uint8_t i = 0; i < 4; ++i) {
    sum += (uint32_t)analogRead(PIN_TEMP_PROBE);
  }
  float avg_adc = (float)sum * 0.25f;
  float v = avg_adc * (VREF_V / 1023.0f);
  *v_out = v;
  return (v >= PROBE_V_MIN) && (v <= PROBE_V_MAX);
}

static float volts_to_celsius(float v) {
  float r_ntc = R_PULLUP_OHM * (v / (VREF_V - v));
  float inv_t = (1.0f / T25_K) + (1.0f / NTC_BETA_K) * logf(r_ntc / NTC_R25_OHM);
  return (1.0f / inv_t) - 273.15f;
}

void setup() {
  pinMode(PIN_HEATER, OUTPUT);
  digitalWrite(PIN_HEATER, LOW);
  pinMode(PIN_FAN_PWM, OUTPUT);
  analogWrite(PIN_FAN_PWM, 90);  // ~35% gentle air circulation
  pinMode(PIN_RESET_BTN, INPUT_PULLUP);
  pinMode(PIN_FAULT_LED, OUTPUT);
  digitalWrite(PIN_FAULT_LED, LOW);

  Wire.begin();
#ifdef WIRE_HAS_TIMEOUT
  Wire.setWireTimeout(3000, true);
#endif

  load_eeprom_state();
  digitalWrite(PIN_FAULT_LED, (fault_latched != FAULT_NONE) ? HIGH : LOW);

  boot_ms = millis();
  last_control_ms = boot_ms;
  window_start_ms = boot_ms;
  last_rtc_ms = boot_ms;
  poll_rtc_schedule();
}

void loop() {
  unsigned long now = millis();

  // 1. Debounce reset / manual override button
  uint8_t btn_raw = (uint8_t)digitalRead(PIN_RESET_BTN);
  if (btn_raw != last_btn_raw) {
    last_btn_raw = btn_raw;
    btn_change_ms = now;
  }
  bool reset_pressed = false;
  if ((now - btn_change_ms) >= BTN_DEBOUNCE_MS && btn_raw != btn_stable) {
    btn_stable = btn_raw;
    if (btn_stable == LOW) {
      reset_pressed = true;
    }
  }

  // 2. Immediate probe-range gate on every scan (never act on out-of-range reading)
  float v_pin = 0.0f;
  bool in_range_now = read_probe_volts(&v_pin);
  if (!in_range_now) {
    digitalWrite(PIN_HEATER, LOW);
    duty_cycle = 0.0f;
    integral_term = 0.0f;
    heater_equiv_s = 0.0f;
    if ((now - boot_ms) >= STARTUP_GRACE_MS) {
      if (out_of_range_ms == 0) {
        out_of_range_ms = now;
      } else if ((now - out_of_range_ms) >= PROBE_FAULT_DEBOUNCE_MS) {
        latch_fault(FAULT_PROBE_RANGE);
      }
    }
  } else {
    out_of_range_ms = 0;
  }

  // Clear latched fault only if reset button pressed AND probe reading is currently valid
  if (reset_pressed) {
    if (fault_latched != FAULT_NONE && in_range_now) {
      fault_latched = FAULT_NONE;
      heater_equiv_s = 0.0f;
      progress_ref_valid = false;
      integral_term = 0.0f;
      save_eeprom_state();
      digitalWrite(PIN_FAULT_LED, LOW);
    } else if (fault_latched == FAULT_NONE && rtc_present) {
      manual_override = !manual_override;
      poll_rtc_schedule();
    }
  }

  // 3. Periodic RTC poll (non-blocking with I2C timeout)
  if ((now - last_rtc_ms) >= RTC_POLL_MS) {
    last_rtc_ms = now;
    poll_rtc_schedule();
  }

  // 4. Control loop (100 ms)
  if ((now - last_control_ms) >= CONTROL_DT_MS) {
    float dt_s = (float)(now - last_control_ms) * 0.001f;
    last_control_ms = now;

    if (!in_range_now || (now - boot_ms) < STARTUP_GRACE_MS || fault_latched != FAULT_NONE) {
      duty_cycle = 0.0f;
      analogWrite(PIN_FAN_PWM, (fault_latched != FAULT_NONE) ? 255 : 90);
    } else {
      float temp_c = volts_to_celsius(v_pin);
      if (!temp_initialized) {
        prev_temp_c = temp_c;
        filtered_dtemp_dt = 0.0f;
        temp_initialized = true;
      } else if (dt_s > 0.0f) {
        float inst_d = (temp_c - prev_temp_c) / dt_s;
        filtered_dtemp_dt = 0.8f * filtered_dtemp_dt + 0.2f * inst_d;
        prev_temp_c = temp_c;
      }

      if (!schedule_active) {
        duty_cycle = 0.0f;
        integral_term = 0.0f;
        heater_equiv_s = 0.0f;
        progress_ref_valid = false;
        analogWrite(PIN_FAN_PWM, 64);  // Gentle standby circulation
      } else {
        // Detached-probe watchdog
        if (!progress_ref_valid) {
          progress_ref_temp_c = temp_c;
          progress_ref_valid = true;
          heater_equiv_s = 0.0f;
        }
        if (temp_c >= setpoint_c - DETACHED_BAND_C) {
          progress_ref_temp_c = temp_c;
          heater_equiv_s = 0.0f;
        } else if (temp_c >= progress_ref_temp_c + DETACHED_MIN_RISE_C) {
          progress_ref_temp_c = temp_c;
          heater_equiv_s = 0.0f;
        } else if (temp_c < progress_ref_temp_c) {
          // Track lowest seen temp without resetting accumulated heater energy
          progress_ref_temp_c = temp_c;
        }

        // Accumulate equivalent full-power seconds from previous step's duty
        if (temp_c < setpoint_c - DETACHED_BAND_C) {
          heater_equiv_s += duty_cycle * dt_s;
          if (heater_equiv_s >= DETACHED_EQUIV_S) {
            latch_fault(FAULT_PROBE_DETACHED);
            return;
          }
        }

        // Time-proportioned PI+D controller targeting 28.0 C
        // kd/kp = 4.0 s compensates for 3.0 s probe thermal lag across 0.6x-1.6x mass/loss
        float err = setpoint_c - temp_c;
        if (temp_c >= setpoint_c + 0.5f) {
          duty_cycle = 0.0f;
          integral_term *= 0.9f;
        } else {
          float p_term = 0.25f * err;
          float d_term = -1.00f * filtered_dtemp_dt;
          if (fabsf(err) <= 1.5f) {
            float raw_u = p_term + integral_term + d_term;
            if ((raw_u > 0.0f && raw_u < 1.0f) ||
                (raw_u >= 1.0f && err < 0.0f) ||
                (raw_u <= 0.0f && err > 0.0f)) {
              integral_term += 0.020f * err * dt_s;
              if (integral_term > 0.50f) integral_term = 0.50f;
              if (integral_term < 0.0f) integral_term = 0.0f;
            }
          }
          float u = p_term + integral_term + d_term;
          if (u < 0.0f) u = 0.0f;
          if (u > 0.95f) u = 1.0f;
          duty_cycle = u;
        }

        // Circulation fan control: gentle 35% when heating/holding, higher when hot (> 29.5 C)
        if (temp_c > setpoint_c + 2.0f) {
          analogWrite(PIN_FAN_PWM, 255);
        } else if (temp_c > setpoint_c + 0.5f) {
          analogWrite(PIN_FAN_PWM, 160);
        } else {
          analogWrite(PIN_FAN_PWM, 95);
        }
      }
    }
  }

  // 5. Latched time-proportioned SSR output (2000 ms window, >= 520 ms min dwell)
  if ((now - boot_ms) < STARTUP_GRACE_MS || fault_latched != FAULT_NONE || !in_range_now || !schedule_active) {
    window_on_ms = 0;
    duty_accum = 0.0f;
    window_initialized = false;
    digitalWrite(PIN_HEATER, LOW);
  } else {
    if (!window_initialized) {
      window_start_ms = now;
      window_initialized = true;
      latch_ssr_window();
    } else if ((now - window_start_ms) >= SSR_WINDOW_MS) {
      window_start_ms += SSR_WINDOW_MS;
      if ((now - window_start_ms) >= SSR_WINDOW_MS) {
        window_start_ms = now;
      }
      latch_ssr_window();
    }
    bool heater_cmd = (window_on_ms > 0UL) && ((now - window_start_ms) < window_on_ms);
    digitalWrite(PIN_HEATER, heater_cmd ? HIGH : LOW);
  }
}
