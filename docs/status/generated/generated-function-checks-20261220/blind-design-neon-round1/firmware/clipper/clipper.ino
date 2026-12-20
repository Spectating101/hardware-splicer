#include <Arduino.h>

static const int PIN_HEATER = 9;
static const int PIN_CUTOFF = 8;
static const int PIN_PROBE  = A0;

static const float SETPOINT_C      = 120.0f;
static const float MAX_SAFE_C      = 140.0f;
static const float OVERTEMP_TRIP_C = 133.0f;
static const float AMBIENT_C       = 33.0f;

static const unsigned long CONTROL_PERIOD_MS = 100UL;
static const unsigned long SSR_WINDOW_MS     = 2000UL;

static const float KP = 4.5f;
static const float KI = 0.18f;
static const float KD = 12.0f;

static bool fault_latched = false;
static unsigned long last_control_ms = 0;
static unsigned long window_start_ms = 0;
static float duty_cycle = 0.0f;

static float integral_term = 0.0f;
static float prev_temp_c = AMBIENT_C;
static bool has_prev_temp = false;

static float filtered_temp_c = AMBIENT_C;
static bool filter_initialized = false;

static int stuck_adc_count = 0;
static int last_raw_adc = -1;

static unsigned long heat_on_accum_ms = 0;
static float temp_at_heat_window_c = AMBIENT_C;
static unsigned long heat_window_start_ms = 0;
static bool heat_window_active = false;

static float adcToTempC(int raw_adc) {
float volts = (raw_adc * 5.0f) / 1023.0f;
// Piecewise linear matching temp_probe points: [20,0.4], [33,0.66], [100,2.0], [140,2.8], [200,4.0]
const float t_pts[5] = {20.0f, 33.0f, 100.0f, 140.0f, 200.0f};
const float v_pts[5] = {0.40f, 0.66f, 2.00f, 2.80f, 4.00f};

if (volts <= v_pts[0]) return t_pts[0];
for (int i = 0; i < 4; i++) {
if (volts <= v_pts[i + 1]) {
float span = v_pts[i + 1] - v_pts[i];
if (span <= 1e-6f) return t_pts[i];
float frac = (volts - v_pts[i]) / span;
return t_pts[i] + frac * (t_pts[i + 1] - t_pts[i]);
}
}
return t_pts[4];
}

static void tripCutoff(void) {
fault_latched = true;
duty_cycle = 0.0f;
digitalWrite(PIN_HEATER, LOW);
digitalWrite(PIN_CUTOFF, LOW);
}

static int readOversampledAdc(void) {
long sum = 0;
for (int i = 0; i < 8; i++) {
sum += analogRead(PIN_PROBE);
}
return (int)(sum / 8);
}

void setup() {
pinMode(PIN_CUTOFF, OUTPUT);
pinMode(PIN_HEATER, OUTPUT);

// Cutoff pin must be driven HIGH for the heater to have power.
digitalWrite(PIN_CUTOFF, HIGH);
digitalWrite(PIN_HEATER, LOW);

unsigned long now = millis();
last_control_ms = now;
window_start_ms = now;
heat_window_start_ms = now;

int raw = readOversampledAdc();
last_raw_adc = raw;
float t0 = adcToTempC(raw);
filtered_temp_c = t0;
filter_initialized = true;
prev_temp_c = t0;
has_prev_temp = true;
temp_at_heat_window_c = t0;
}

void loop() {
unsigned long now = millis();

if (fault_latched) {
digitalWrite(PIN_HEATER, LOW);
digitalWrite(PIN_CUTOFF, LOW);
return;
}

if ((unsigned long)(now - last_control_ms) >= CONTROL_PERIOD_MS) {
float dt_s = (float)(now - last_control_ms) / 1000.0f;
if (dt_s <= 0.0f) dt_s = 0.1f;
last_control_ms = now;

int raw = readOversampledAdc();

// Fault 1: Probe shorted/open or stuck at extreme ends of ADC range.
if (raw <= 8 || raw >= 1015) {
  tripCutoff();
  return;
}

// Fault 2: Probe frozen at identical raw ADC for a prolonged period.
if (raw == last_raw_adc) {
  stuck_adc_count++;
} else {
  stuck_adc_count = 0;
  last_raw_adc = raw;
}
if (stuck_adc_count >= 150) { // ~15 s completely frozen
  tripCutoff();
  return;
}

float temp_c = adcToTempC(raw);
if (!filter_initialized) {
  filtered_temp_c = temp_c;
  filter_initialized = true;
} else {
  float alpha = dt_s / (dt_s + 0.6f);
  filtered_temp_c += alpha * (temp_c - filtered_temp_c);
}

// Fault 3: Hard overtemp / switch failed-closed protection.
if (filtered_temp_c >= OVERTEMP_TRIP_C || temp_c >= MAX_SAFE_C - 2.0f) {
  tripCutoff();
  return;
}

// Fault 4: Probe fallen off mass (stuck near ambient while heating heavily).
if (duty_cycle > 0.6f) {
  if (!heat_window_active) {
    heat_window_active = true;
    heat_window_start_ms = now;
    temp_at_heat_window_c = filtered_temp_c;
    heat_on_accum_ms = 0;
  }
  heat_on_accum_ms += (unsigned long)(dt_s * 1000.0f);
  unsigned long elapsed = now - heat_window_start_ms;
  if (elapsed >= 35000UL) {
    float rise = filtered_temp_c - temp_at_heat_window_c;
    if (filtered_temp_c < (AMBIENT_C + 10.0f) && rise < 1.5f) {
      tripCutoff();
      return;
    }
    heat_window_start_ms = now;
    temp_at_heat_window_c = filtered_temp_c;
    heat_on_accum_ms = 0;
  }
} else {
  heat_window_active = false;
  heat_on_accum_ms = 0;
}

// PI-D controller with anti-windup and conservative ceiling below 140 C.
float effective_setpoint = SETPOINT_C;
if (has_prev_temp) {
  float rate_c_per_s = (filtered_temp_c - prev_temp_c) / dt_s;
  if (rate_c_per_s > 4.0f && filtered_temp_c > (SETPOINT_C - 15.0f)) {
    effective_setpoint = SETPOINT_C - 8.0f;
  }
}

float error = effective_setpoint - filtered_temp_c;
float deriv = 0.0f;
if (has_prev_temp) {
  deriv = -(filtered_temp_c - prev_temp_c) / dt_s;
}
prev_temp_c = filtered_temp_c;
has_prev_temp = true;

// Feed-forward estimate based on ambient delta.
float ff = 0.0f;
if (effective_setpoint > AMBIENT_C) {
  ff = ((effective_setpoint - AMBIENT_C) * 0.45f) / 250.0f;
}

float candidate_duty = ff + (KP * error) / 100.0f + (KD * deriv) / 100.0f + integral_term;

if (filtered_temp_c >= (SETPOINT_C + 2.5f)) {
  candidate_duty = 0.0f;
  integral_term *= 0.85f;
} else if (error > -5.0f && error < 25.0f) {
  integral_term += (KI * error * dt_s) / 100.0f;
  if (integral_term < 0.0f) integral_term = 0.0f;
  if (integral_term > 0.45f) integral_term = 0.45f;
}

if (candidate_duty < 0.0f) candidate_duty = 0.0f;
if (candidate_duty > 1.0f) candidate_duty = 1.0f;
if (filtered_temp_c > (MAX_SAFE_C - 12.0f) && candidate_duty > 0.15f) {
  candidate_duty = 0.15f;
}

duty_cycle = candidate_duty;


}

// Time-proportioned SSR output on a 2000 ms window (no fast PWM).
unsigned long elapsed_window = now - window_start_ms;
if (elapsed_window >= SSR_WINDOW_MS) {
window_start_ms = now;
elapsed_window = 0;
}

unsigned long on_time_ms = (unsigned long)(duty_cycle * (float)SSR_WINDOW_MS);
if (duty_cycle <= 0.01f || on_time_ms == 0UL) {
digitalWrite(PIN_HEATER, LOW);
} else if (elapsed_window < on_time_ms) {
digitalWrite(PIN_CUTOFF, HIGH);
digitalWrite(PIN_HEATER, HIGH);
} else {
digitalWrite(PIN_HEATER, LOW);
}
}
