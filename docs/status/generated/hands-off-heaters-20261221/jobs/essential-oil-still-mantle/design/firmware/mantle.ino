// Essential Oil Still Heating Mantle Controller
// Target: Arduino Uno R3 (ATmega328P, 5 V ADC)
// Function: Holds lemongrass hydrosol still at 98.0 C steady, drives 0-150 C
// analog dial display and 12 V magnetic stirrer, sounds buzzer alarm only on
// overtemp without dropping the unit, and stops immediately on sensor fault.

#include <math.h>

// Pin assignments (matches design/machine.json controller.pins)
static const uint8_t PIN_TEMP_PROBE = A0;  // 10k NTC + 2.2k pull-up to 5V
static const uint8_t PIN_STIR_POT   = A1;  // 10k pot for magnetic stirrer speed
static const uint8_t PIN_RESET_BTN  = 2;   // Active-LOW fault reset button
static const uint8_t PIN_FAULT_LED  = 4;   // Red fault indicator LED
static const uint8_t PIN_HEATER     = 5;   // Omron G3NA-220B SSR control (HIGH = ON)
static const uint8_t PIN_STIRRER    = 6;   // PWM to IRLZ44N MOSFET for 12V stirrer
static const uint8_t PIN_ALARM      = 8;   // Active 5V piezo buzzer (HIGH = ON)
static const uint8_t PIN_DIAL       = 9;   // PWM via RC filter to 0-5V (0-150C) dial

// Sensor constants: 10k NTC @ 25 C, Beta = 3950 K, 2.2k pull-up to 5.0 V
static const float V_REF           = 5.0f;
static const float R_PULLUP_OHM    = 2200.0f;
static const float R_NTC_25C_OHM   = 10000.0f;
static const float NTC_BETA_K      = 3950.0f;
static const float T_25C_K         = 298.15f;

// Sensor fault voltage window (rejects open wire ~5.0V, short ~0.0V, and out-of-range <-10C / >175C)
static const float V_FAULT_LOW     = 0.25f;  // ~175 C or shorted probe
static const float V_FAULT_HIGH    = 4.82f;  // ~-10 C or open probe wire

// Thermal control & alarm thresholds
static const float SETPOINT_C      = 98.0f;
static const float OVERTEMP_ON_C   = 108.0f; // Sound buzzer alarm only; do not drop unit
static const float OVERTEMP_OFF_C  = 104.0f; // Hysteresis release

// PID parameters (duty in [0.0, 1.0])
static const float PID_KP          = 0.22f;
static const float PID_KI          = 0.003f;
static const float PID_KD          = 0.35f;
static const float I_BAND_C        = 4.0f;
static const float I_MAX           = 0.20f;

// Timing constants
static const unsigned long CONTROL_DT_MS      = 250UL;
static const unsigned long SSR_WINDOW_MS      = 1500UL; // <= 2 edges per 1.5 s (<= 1.33 changes/s)
static const unsigned long PLAUSIBILITY_MS    = 30000UL;
static const float         PLAUSIBILITY_RISE_C = 0.5f;

// State variables
static bool sensor_fault = false;
static bool overtemp_alarm = false;
static float integral_term = 0.0f;
static float prev_temp_c = 27.0f;
static float d_temp_filt = 0.0f;
static bool has_prev_temp = false;
static float duty_cycle = 0.0f;
static float window_duty = 0.0f;

static unsigned long last_control_ms = 0;
static unsigned long window_start_ms = 0;
static unsigned long reset_press_ms = 0;
static bool reset_pressing = false;

// Plausibility / fallen-probe watchdog state
static bool plausibility_active = false;
static unsigned long plausibility_start_ms = 0;
static float plausibility_base_c = 27.0f;

static float read_probe_volts() {
  // Average 4 samples for ADC noise rejection without delaying fault detection
  long sum = 0;
  for (uint8_t i = 0; i < 4; i++) {
    sum += analogRead(PIN_TEMP_PROBE);
  }
  float counts = (float)sum * 0.25f;
  return (counts + 0.5f) * (V_REF / 1024.0f);
}

static bool volts_in_valid_range(float v) {
  return (v > V_FAULT_LOW) && (v < V_FAULT_HIGH);
}

static float volts_to_temp_c(float v) {
  if (v <= 0.001f) return 200.0f;
  if (v >= V_REF - 0.001f) return -50.0f;
  float r_ntc = R_PULLUP_OHM * v / (V_REF - v);
  float inv_t = (1.0f / T_25C_K) + (1.0f / NTC_BETA_K) * logf(r_ntc / R_NTC_25C_OHM);
  return (1.0f / inv_t) - 273.15f;
}

static void latch_sensor_fault() {
  sensor_fault = true;
  duty_cycle = 0.0f;
  window_duty = 0.0f;
  digitalWrite(PIN_HEATER, LOW);
  analogWrite(PIN_STIRRER, 0);
  digitalWrite(PIN_ALARM, HIGH);
  digitalWrite(PIN_FAULT_LED, HIGH);
  analogWrite(PIN_DIAL, 0);
}

static void update_dial_display(float temp_c) {
  // Map 0..150 C linearly to 0..5 V (0..255 PWM)
  float clamped = temp_c;
  if (clamped < 0.0f) clamped = 0.0f;
  if (clamped > 150.0f) clamped = 150.0f;
  int pwm = (int)((clamped / 150.0f) * 255.0f + 0.5f);
  analogWrite(PIN_DIAL, pwm);
}

static void update_stirrer() {
  // Keep magnetic stirrer running during operation; pot adjusts 35%..100% speed
  int pot = analogRead(PIN_STIR_POT);
  int pwm = map(pot, 0, 1023, 95, 255);
  if (pwm < 95) pwm = 95;
  if (pwm > 255) pwm = 255;
  analogWrite(PIN_STIRRER, pwm);
}

void setup() {
  pinMode(PIN_HEATER, OUTPUT);
  digitalWrite(PIN_HEATER, LOW);

  pinMode(PIN_ALARM, OUTPUT);
  digitalWrite(PIN_ALARM, LOW);

  pinMode(PIN_FAULT_LED, OUTPUT);
  digitalWrite(PIN_FAULT_LED, LOW);

  pinMode(PIN_STIRRER, OUTPUT);
  analogWrite(PIN_STIRRER, 0);

  pinMode(PIN_DIAL, OUTPUT);
  analogWrite(PIN_DIAL, 0);

  pinMode(PIN_RESET_BTN, INPUT_PULLUP);

  unsigned long now = millis();
  last_control_ms = now;
  window_start_ms = now;
}

void loop() {
  unsigned long now = millis();

  // Check probe voltage EVERY scan so loose/failed wire stops immediately
  float v_probe = read_probe_volts();
  if (!volts_in_valid_range(v_probe)) {
    latch_sensor_fault();
    return;
  }

  // Allow operator reset of sensor_fault only once probe reading is valid again (50 ms debounce)
  if (sensor_fault) {
    digitalWrite(PIN_HEATER, LOW);
    analogWrite(PIN_STIRRER, 0);
    digitalWrite(PIN_ALARM, HIGH);
    digitalWrite(PIN_FAULT_LED, HIGH);
    if (digitalRead(PIN_RESET_BTN) == LOW) {
      if (!reset_pressing) {
        reset_pressing = true;
        reset_press_ms = now;
      } else if ((unsigned long)(now - reset_press_ms) >= 50UL) {
        sensor_fault = false;
        overtemp_alarm = false;
        integral_term = 0.0f;
        d_temp_filt = 0.0f;
        has_prev_temp = false;
        plausibility_active = false;
        reset_pressing = false;
        digitalWrite(PIN_ALARM, LOW);
        digitalWrite(PIN_FAULT_LED, LOW);
      }
    } else {
      reset_pressing = false;
    }
    return;
  }

  // Periodic PID & safety evaluation (runs immediately on first scan, then every CONTROL_DT_MS)
  if (!has_prev_temp || (unsigned long)(now - last_control_ms) >= CONTROL_DT_MS) {
    bool first_scan = !has_prev_temp;
    float dt_s = first_scan ? ((float)CONTROL_DT_MS * 0.001f) : ((float)(now - last_control_ms) * 0.001f);
    last_control_ms = now;

    float temp_c = volts_to_temp_c(v_probe);

    // Plausibility check for probe fallen off mass or stuck mid-range:
    // If commanding high heat well below setpoint, temperature must rise.
    if (duty_cycle >= 0.85f && temp_c < (SETPOINT_C - 12.0f)) {
      if (!plausibility_active) {
        plausibility_active = true;
        plausibility_start_ms = now;
        plausibility_base_c = temp_c;
      } else if (temp_c >= (plausibility_base_c + PLAUSIBILITY_RISE_C)) {
        // Confirmed rising: advance baseline
        plausibility_start_ms = now;
        plausibility_base_c = temp_c;
      } else if ((unsigned long)(now - plausibility_start_ms) >= PLAUSIBILITY_MS) {
        latch_sensor_fault();
        return;
      }
    } else {
      plausibility_active = false;
    }

    // Overtemp check: sound buzzer alarm ONLY, do NOT drop the whole unit
    if (!overtemp_alarm && temp_c >= OVERTEMP_ON_C) {
      overtemp_alarm = true;
    } else if (overtemp_alarm && temp_c <= OVERTEMP_OFF_C) {
      overtemp_alarm = false;
    }
    digitalWrite(PIN_ALARM, overtemp_alarm ? HIGH : LOW);

    // PID calculation with anti-windup and EMA-filtered derivative on measurement
    float error = SETPOINT_C - temp_c;
    float p_term = PID_KP * error;

    if (fabsf(error) < I_BAND_C) {
      integral_term += PID_KI * error * dt_s;
      if (integral_term > I_MAX) integral_term = I_MAX;
      if (integral_term < 0.0f) integral_term = 0.0f;
    } else if (error < 0.0f) {
      integral_term = 0.0f;
    }

    float d_term = 0.0f;
    if (!first_scan && dt_s > 0.01f) {
      float d_temp = (temp_c - prev_temp_c) / dt_s;
      d_temp_filt = 0.85f * d_temp_filt + 0.15f * d_temp;
      d_term = -PID_KD * d_temp_filt;
      if (d_term > 0.20f) d_term = 0.20f;
      if (d_term < -0.20f) d_term = -0.20f;
    }
    prev_temp_c = temp_c;
    has_prev_temp = true;

    float out = p_term + integral_term + d_term;
    if (temp_c >= OVERTEMP_ON_C) {
      out = 0.0f;
      window_duty = 0.0f;
    }
    if (out > 1.0f) out = 1.0f;
    if (out < 0.0f) out = 0.0f;
    duty_cycle = out;
    if (first_scan) {
      window_duty = duty_cycle;
      window_start_ms = now;
    }

    update_dial_display(temp_c);
    update_stirrer();
  }

  // Time-proportioning SSR output (window_duty latched once per SSR_WINDOW_MS)
  unsigned long elapsed = (unsigned long)(now - window_start_ms);
  if (elapsed >= SSR_WINDOW_MS) {
    window_start_ms += SSR_WINDOW_MS;
    elapsed = (unsigned long)(now - window_start_ms);
    if (elapsed >= SSR_WINDOW_MS) {
      window_start_ms = now;
      elapsed = 0;
    }
    window_duty = duty_cycle;
  }

  unsigned long on_time_ms = (unsigned long)(window_duty * (float)SSR_WINDOW_MS);
  if (!sensor_fault && !overtemp_alarm && window_duty > 0.01f && elapsed < on_time_ms) {
    digitalWrite(PIN_HEATER, HIGH);
  } else {
    digitalWrite(PIN_HEATER, LOW);
  }
}
