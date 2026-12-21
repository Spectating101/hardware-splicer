// Copper Foil Annealer Controller Firmware
// Target: Arduino Uno (ATmega328P, 5.0 V ADC reference)
// Sensor: AD8495 K-type thermocouple amplifier (Vout = 1.25 V + 5 mV/C)
// Heater: 500 W 110 V AC plate driven via zero-cross SSR on PIN_HEATER (3 s window, >= 550 ms pulse)
// Hold: 220.0 C for 25 minutes (1500 s), then heater off.
// Faults / Overheat: command heater off and sound alarm only.

#include <Arduino.h>
#include <EEPROM.h>

static const uint8_t PIN_RESET      = 2;
static const uint8_t PIN_HEATER     = 3;
static const uint8_t PIN_ALARM      = 4;
static const uint8_t PIN_STATUS_LED = 5;
static const uint8_t PIN_TEMP       = A0;

// EEPROM layout for persistent setpoint & timer configuration
static const int      EEPROM_MAGIC_ADDR = 0;
static const uint16_t EEPROM_MAGIC      = 0xA220;
static const int      EEPROM_SET_ADDR   = 2;
static const int      EEPROM_TIME_ADDR  = 6;

static const float    DEFAULT_SETPOINT_C = 220.0f;
static const uint32_t DEFAULT_HOLD_MS    = 25UL * 60UL * 1000UL;

// Safety & sensor bounds (AD8495 with 1.25 V reference: -50 C = 1.0 V, 350 C = 3.0 V)
static const float ADC_VREF             = 5.0f;
static const float V_OFFSET             = 1.25f;
static const float V_PER_C              = 0.005f;
static const float V_MIN_VALID          = 1.15f;   // -20 C (below this: open/short low)
static const float V_MAX_VALID          = 2.95f;   // +340 C (above this: open/short high)
static const float T_MIN_VALID_C        = 5.0f;    // below indoor ambient -> probe fault
static const float T_OVERHEAT_C         = 235.0f;  // 15 C margin above 220 C hold, well below 239.8 C ceiling
static const float T_RESET_SAFE_C       = 225.0f;
static const float T_HOLD_BAND_LOW_C    = 216.0f;

static const uint32_t POWERUP_GRACE_MS  = 200UL;
static const uint32_t SAMPLE_MS         = 100UL;
static const uint32_t PWM_WINDOW_MS     = 3000UL;
static const uint32_t MIN_PULSE_MS      = 550UL;
static const uint32_t DETACH_COOL_MS    = 4000UL;
static const float    DETACH_DROP_C     = 2.0f;
static const uint32_t DETACH_STALL_MS   = 12000UL;
static const float    DETACH_MIN_RISE_C = 1.5f;

static float setpoint_c = DEFAULT_SETPOINT_C;
static uint32_t hold_duration_ms = DEFAULT_HOLD_MS;

static bool fault_latched = false;
static bool cycle_done = false;
static bool hold_started = false;
static uint32_t hold_start_ms = 0;

static uint32_t boot_ms = 0;
static uint32_t last_sample_ms = 0;
static uint32_t window_start_ms = 0;
static uint32_t window_on_ms = 0;
static bool first_window_latched = false;
static float duty = 0.0f;

// PID state
static float integral = 0.0f;
static float prev_temp_c = 25.0f;
static float deriv_filt = 0.0f;
static bool pid_initialized = false;

// Detached-probe / open-heater monitor state
static bool detach_tracking = false;
static uint32_t detach_start_ms = 0;
static float detach_start_c = 0.0f;

static bool full_tracking = false;
static uint32_t full_start_ms = 0;
static float full_start_c = 0.0f;

// Reset button debounce
static uint8_t last_btn = HIGH;
static uint32_t btn_change_ms = 0;

static float readProbeVolts() {
  uint32_t sum = 0;
  for (uint8_t i = 0; i < 8; i++) {
    sum += (uint32_t)analogRead(PIN_TEMP);
  }
  float avg = (float)sum / 8.0f;
  return (avg / 1023.0f) * ADC_VREF;
}

static uint32_t dutyToOnMs(float d) {
  if (d <= 0.0f) return 0UL;
  if (d >= 1.0f) return PWM_WINDOW_MS;
  uint32_t on_ms = (uint32_t)(d * (float)PWM_WINDOW_MS + 0.5f);
  if (on_ms < MIN_PULSE_MS) return 0UL;
  if (on_ms > (PWM_WINDOW_MS - MIN_PULSE_MS)) return PWM_WINDOW_MS;
  return on_ms;
}

static void loadConfig() {
  uint16_t magic = 0;
  EEPROM.get(EEPROM_MAGIC_ADDR, magic);
  if (magic == EEPROM_MAGIC) {
    float s = DEFAULT_SETPOINT_C;
    uint32_t t = DEFAULT_HOLD_MS;
    EEPROM.get(EEPROM_SET_ADDR, s);
    EEPROM.get(EEPROM_TIME_ADDR, t);
    if (s >= 150.0f && s <= 230.0f && t >= 60000UL && t <= 7200000UL) {
      setpoint_c = s;
      hold_duration_ms = t;
      return;
    }
  }
  setpoint_c = DEFAULT_SETPOINT_C;
  hold_duration_ms = DEFAULT_HOLD_MS;
  EEPROM.put(EEPROM_MAGIC_ADDR, EEPROM_MAGIC);
  EEPROM.put(EEPROM_SET_ADDR, setpoint_c);
  EEPROM.put(EEPROM_TIME_ADDR, hold_duration_ms);
}

void setup() {
  pinMode(PIN_HEATER, OUTPUT);
  pinMode(PIN_ALARM, OUTPUT);
  pinMode(PIN_STATUS_LED, OUTPUT);
  pinMode(PIN_RESET, INPUT_PULLUP);
  digitalWrite(PIN_HEATER, LOW);
  digitalWrite(PIN_ALARM, LOW);
  digitalWrite(PIN_STATUS_LED, LOW);

  loadConfig();
  boot_ms = millis();
  last_sample_ms = boot_ms;
  window_start_ms = boot_ms;
}

void loop() {
  uint32_t now = millis();

  // Handle debounced Reset button (clears latched fault or restarts cycle only if safe)
  uint8_t btn = digitalRead(PIN_RESET);
  if (btn != last_btn) {
    last_btn = btn;
    btn_change_ms = now;
  }

  if ((uint32_t)(now - last_sample_ms) >= SAMPLE_MS) {
    float dt = (float)(now - last_sample_ms) / 1000.0f;
    if (dt < 0.01f) dt = 0.1f;
    last_sample_ms = now;

    float v = readProbeVolts();
    float temp_c = (v - V_OFFSET) / V_PER_C;

    bool volts_ok = (v >= V_MIN_VALID) && (v <= V_MAX_VALID);
    bool temp_ok  = volts_ok && (temp_c >= T_MIN_VALID_C) && (temp_c <= T_OVERHEAT_C);

    // Gate immediately on reading in range now; latch after power-up grace
    if (!temp_ok) {
      duty = 0.0f;
      window_on_ms = 0UL;
      detach_tracking = false;
      full_tracking = false;
      if ((uint32_t)(now - boot_ms) >= POWERUP_GRACE_MS) {
        fault_latched = true;
      }
    } else if (!pid_initialized) {
      prev_temp_c = temp_c;
      pid_initialized = true;
      integral = 0.0f;
    }

    // Operator reset only clears fault/done once cause is gone
    if (btn == LOW && (uint32_t)(now - btn_change_ms) >= 50UL) {
      if (fault_latched && volts_ok && temp_c >= T_MIN_VALID_C && temp_c <= T_RESET_SAFE_C) {
        fault_latched = false;
        cycle_done = false;
        hold_started = false;
        detach_tracking = false;
        full_tracking = false;
        integral = 0.0f;
      } else if (cycle_done && temp_ok) {
        cycle_done = false;
        hold_started = false;
        detach_tracking = false;
        full_tracking = false;
      }
    }

    if (fault_latched || cycle_done || !temp_ok) {
      duty = 0.0f;
      window_on_ms = 0UL;
      detach_tracking = false;
      full_tracking = false;
    } else {
      // 25-minute hold timer starts when plate reaches hold band
      if (!hold_started && temp_c >= T_HOLD_BAND_LOW_C) {
        hold_started = true;
        hold_start_ms = now;
      }
      if (hold_started && (uint32_t)(now - hold_start_ms) >= hold_duration_ms) {
        cycle_done = true;
        duty = 0.0f;
        window_on_ms = 0UL;
      } else {
        // 2-DOF PID with nominal feedforward and derivative-on-measurement
        float err = setpoint_c - temp_c;
        float raw_d = (temp_c - prev_temp_c) / dt;
        deriv_filt = 0.7f * deriv_filt + 0.3f * raw_d;
        prev_temp_c = temp_c;

        float u_ff = 0.25f;
        float u_pd = u_ff + 0.12f * err - 0.22f * deriv_filt;

        if (fabsf(err) < 8.0f && fabsf(deriv_filt) < 0.35f) {
          float u_pre = u_pd + integral;
          bool sat_hi = (u_pre >= 1.0f) && (err > 0.0f);
          bool sat_lo = (u_pre <= 0.0f) && (err < 0.0f);
          if (!sat_hi && !sat_lo) {
            integral += 0.008f * err * dt;
            if (integral > 0.35f) integral = 0.35f;
            if (integral < -0.15f) integral = -0.15f;
          }
        } else if (err > 12.0f) {
          integral = 0.0f;
        }

        float u = u_pd + integral;
        if (u > 1.0f) u = 1.0f;
        if (u < 0.0f) u = 0.0f;
        duty = u;

        if (!first_window_latched) {
          first_window_latched = true;
          window_start_ms = now;
          window_on_ms = dutyToOnMs(duty);
        }

        // Detached-probe detection:
        // (1) Once in hold, dropping below 208 C indicates probe fell off or heater failed open
        if (hold_started && temp_c < 208.0f) {
          fault_latched = true;
          duty = 0.0f;
          window_on_ms = 0UL;
        }

        // (2) Cooling by >= 2 C while commanding >= 65% heater power
        if (!fault_latched && duty >= 0.65f) {
          if (!detach_tracking) {
            detach_tracking = true;
            detach_start_ms = now;
            detach_start_c = temp_c;
          } else if ((uint32_t)(now - detach_start_ms) >= DETACH_COOL_MS &&
                     temp_c <= (detach_start_c - DETACH_DROP_C)) {
            fault_latched = true;
            duty = 0.0f;
            window_on_ms = 0UL;
          }
        } else {
          detach_tracking = false;
        }

        // (3) Failing to rise >= 1.5 C over 12 s while commanding >= 85% heater power
        if (!fault_latched && duty >= 0.85f) {
          if (!full_tracking) {
            full_tracking = true;
            full_start_ms = now;
            full_start_c = temp_c;
          } else if ((uint32_t)(now - full_start_ms) >= DETACH_STALL_MS) {
            if ((temp_c - full_start_c) < DETACH_MIN_RISE_C) {
              fault_latched = true;
              duty = 0.0f;
              window_on_ms = 0UL;
            } else {
              full_start_ms = now;
              full_start_c = temp_c;
            }
          }
        } else {
          full_tracking = false;
        }
      }
    }
  }

  // Time-proportioned SSR output: latch window_on_ms strictly at window boundaries
  if ((uint32_t)(now - window_start_ms) >= PWM_WINDOW_MS) {
    window_start_ms += PWM_WINDOW_MS;
    if ((uint32_t)(now - window_start_ms) >= PWM_WINDOW_MS) {
      window_start_ms = now;
    }
    window_on_ms = (fault_latched || cycle_done) ? 0UL : dutyToOnMs(duty);
  }

  if (fault_latched || cycle_done || window_on_ms == 0UL) {
    digitalWrite(PIN_HEATER, LOW);
  } else {
    digitalWrite(PIN_HEATER, ((uint32_t)(now - window_start_ms) < window_on_ms) ? HIGH : LOW);
  }

  digitalWrite(PIN_ALARM, fault_latched ? HIGH : LOW);

  if (fault_latched) {
    digitalWrite(PIN_STATUS_LED, ((now / 200UL) % 2UL) ? HIGH : LOW);
  } else if (cycle_done) {
    digitalWrite(PIN_STATUS_LED, LOW);
  } else if (hold_started) {
    digitalWrite(PIN_STATUS_LED, HIGH);
  } else {
    digitalWrite(PIN_STATUS_LED, ((now / 500UL) % 2UL) ? HIGH : LOW);
  }
}
