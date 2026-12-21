// Hot-Melt Potting Cup Controller (Arduino Uno)
// Controls 230 V 300 W mica band heater via zero-cross SSR on D3 to hold 120 C (< 140 C).
// Reads 4-20 mA PT100 transmitter (0-200 C) across 220 ohm resistor on A0.
// On overheat or sensor/heater fault, disables heater command and sounds 24 V alarm on D4
// WITHOUT cutting mains power. Momentary fault reset button on D5 (INPUT_PULLUP) clears
// latched faults only once the underlying fault condition has cleared.

#include <Arduino.h>

static const uint8_t PIN_TEMP_PROBE = A0;
static const uint8_t PIN_HEATER     = 3;
static const uint8_t PIN_ALARM      = 4;
static const uint8_t PIN_RESET      = 5;

// 4-20 mA across 220 ohm => 0.88 V (0 C) to 4.40 V (200 C)
static const float V_REF           = 5.0f;
static const float V_ZERO_C        = 0.88f;
static const float V_SPAN          = 3.52f;   // 4.40 - 0.88
static const float T_SPAN_C        = 200.0f;

// NAMUR NE43 fault limits: < 3.6 mA (0.792 V) or > 20.8 mA (4.576 V)
static const float V_MIN_VALID     = 0.792f;
static const float V_MAX_VALID     = 4.576f;

static const float T_SETPOINT_C        = 120.0f;
static const float T_FULL_HEAT_BELOW_C = 116.5f;
static const float T_HARD_CUT_C        = 123.0f;
static const float T_ALARM_HIGH_C      = 132.0f;
static const float T_ALARM_CLEAR_C     = 127.0f;

static const unsigned long LOOP_MS          = 100UL;
static const unsigned long STARTUP_GRACE_MS = 1000UL;
static const unsigned long STALL_WINDOW_MS  = 25000UL;
static const float         STALL_MIN_RISE_C = 1.0f;

// 4.0 s time-proportional SSR window (40 ticks @ 100 ms): <= 0.5 changes/s avg,
// and >= 0.6 s minimum partial pulse keeps every 1.0 s window <= 2 changes/s.
static const uint8_t SSR_WINDOW_TICKS    = 40;
static const uint8_t SSR_MIN_PULSE_TICKS = 6;

// PI+D gains tuned for 300 W on 720-1920 J/K thermal mass with 3 s probe lag
static const float KP = 0.12f;
static const float KI = 0.005f;
static const float KD = 0.40f;

static unsigned long last_tick_ms = 0;
static unsigned long stall_start_ms = 0;
static float stall_start_temp_c = 0.0f;
static bool stall_tracking = false;

// 1.0 s rolling history (10 ticks @ 100 ms) for detached-probe cooling detection
static const uint8_t HIST_LEN = 10;
static float temp_hist[HIST_LEN];
static uint8_t hist_idx = 0;
static uint8_t hist_count = 0;

static float prev_temp_c = 31.0f;
static bool prev_temp_valid = false;
static float deriv_c_per_s = 0.0f;
static float integral_acc = 0.22f;
static uint8_t ssr_win_tick = 0;
static uint8_t ssr_on_ticks = 0;

static bool fault_probe_range = false;
static bool fault_probe_detached = false;
static bool fault_overheat = false;
static bool startup_grace_done = false;
static uint8_t reset_low_count = 0;

static float readProbeVolts() {
  long sum = 0;
  for (int i = 0; i < 4; ++i) {
    sum += analogRead(PIN_TEMP_PROBE);
  }
  float avg = (float)sum / 4.0f;
  return avg * (V_REF / 1023.0f);
}

void setup() {
  pinMode(PIN_HEATER, OUTPUT);
  pinMode(PIN_ALARM, OUTPUT);
  pinMode(PIN_RESET, INPUT_PULLUP);
  digitalWrite(PIN_HEATER, LOW);
  digitalWrite(PIN_ALARM, LOW);
  last_tick_ms = millis();
}

void loop() {
  unsigned long now = millis();
  if ((now - last_tick_ms) < LOOP_MS) {
    return;
  }
  float dt = (float)(now - last_tick_ms) / 1000.0f;
  if (dt <= 0.0f) dt = 0.1f;
  last_tick_ms = now;

  // Debounce momentary fault reset pushbutton (active LOW, 300 ms hold)
  if (digitalRead(PIN_RESET) == LOW) {
    if (reset_low_count < 10) reset_low_count++;
  } else {
    reset_low_count = 0;
  }
  bool reset_pressed = (reset_low_count >= 3);

  if (!startup_grace_done && now >= STARTUP_GRACE_MS) {
    startup_grace_done = true;
  }

  float v = readProbeVolts();
  bool in_range = (v >= V_MIN_VALID && v <= V_MAX_VALID);
  float temp_c = ((v - V_ZERO_C) / V_SPAN) * T_SPAN_C;

  // Immediate out-of-range check: never heat on an invalid reading
  if (!in_range) {
    if (startup_grace_done) {
      fault_probe_range = true;
    }
    digitalWrite(PIN_HEATER, LOW);
    ssr_win_tick = 0;
    ssr_on_ticks = 0;
    stall_tracking = false;
    prev_temp_valid = false;
    hist_count = 0;
    digitalWrite(PIN_ALARM, (fault_probe_range || fault_probe_detached || fault_overheat) ? HIGH : LOW);
    return;
  }

  // Clear latched range fault only on explicit operator reset while back in range
  if (fault_probe_range && reset_pressed) {
    fault_probe_range = false;
  }

  // Detect detached probe falling off a warm/hot vessel into cooler room air.
  // Max natural cooling of the insulated cup (0.48-1.28 W/K, 720-1920 J/K) is < 0.22 C/s,
  // whereas a probe with 3 s lag dropping to room air cools > 4.5 C/s (> 2.5 C over 1.0 s).
  if (hist_count >= HIST_LEN) {
    float temp_1s_ago = temp_hist[hist_idx];
    if (temp_1s_ago > 45.0f && (temp_1s_ago - temp_c) > 2.5f) {
      fault_probe_detached = true;
    }
  }
  temp_hist[hist_idx] = temp_c;
  hist_idx = (hist_idx + 1) % HIST_LEN;
  if (hist_count < HIST_LEN) hist_count++;

  // Filtered derivative (0.0 on first valid sample to avoid warm-start kick)
  float raw_deriv = prev_temp_valid ? (temp_c - prev_temp_c) / dt : 0.0f;
  deriv_c_per_s = prev_temp_valid ? (0.7f * deriv_c_per_s + 0.3f * raw_deriv) : 0.0f;
  prev_temp_c = temp_c;
  prev_temp_valid = true;

  // Latched overheat alarm (do NOT cut mains; turn SSR off & sound alarm until
  // temperature cools <= T_ALARM_CLEAR_C AND operator presses Fault Reset)
  if (temp_c >= T_ALARM_HIGH_C) {
    fault_overheat = true;
  }
  if (fault_overheat && reset_pressed && temp_c <= T_ALARM_CLEAR_C) {
    fault_overheat = false;
  }

  // Allow operator reset of detached-probe latch once temperature is stable and not dropping
  if (fault_probe_detached && reset_pressed && deriv_c_per_s > -0.5f) {
    fault_probe_detached = false;
    stall_tracking = false;
  }

  // Compute control duty
  float duty = 0.0f;
  bool any_fault = fault_probe_range || fault_probe_detached || fault_overheat;
  if (!any_fault) {
    float err = T_SETPOINT_C - temp_c;
    if (temp_c < T_FULL_HEAT_BELOW_C) {
      duty = 1.0f;
      integral_acc = 0.22f; // pre-seed near nominal steady-state hold duty (~23.7%)
    } else {
      float p_term = KP * err;
      float d_term = -KD * deriv_c_per_s;
      float raw_duty = p_term + integral_acc + d_term;
      if (raw_duty > 0.0f && raw_duty < 1.0f) {
        integral_acc += KI * err * dt;
        if (integral_acc > 0.55f) integral_acc = 0.55f;
        if (integral_acc < 0.0f) integral_acc = 0.0f;
      }
      duty = p_term + integral_acc + d_term;
      if (duty > 1.0f) duty = 1.0f;
      if (duty < 0.0f) duty = 0.0f;
    }
    if (temp_c >= T_HARD_CUT_C) {
      duty = 0.0f;
    }
  } else {
    duty = 0.0f;
  }

  // Probe-detached / stuck-low plausibility check while actively heating below 110 C
  if (!any_fault && duty >= 0.85f && temp_c < 110.0f) {
    if (!stall_tracking) {
      stall_tracking = true;
      stall_start_ms = now;
      stall_start_temp_c = temp_c;
    } else if ((now - stall_start_ms) >= STALL_WINDOW_MS) {
      if ((temp_c - stall_start_temp_c) < STALL_MIN_RISE_C) {
        fault_probe_detached = true;
      } else {
        stall_start_ms = now;
        stall_start_temp_c = temp_c;
      }
    }
  } else {
    stall_tracking = false;
  }

  any_fault = fault_probe_range || fault_probe_detached || fault_overheat;
  if (any_fault) {
    duty = 0.0f;
  }

  // 4.0 s time-proportional SSR control (<= 0.5 changes/s average, <= 2 changes per 1.0 s window)
  if (any_fault || temp_c >= T_HARD_CUT_C) {
    ssr_win_tick = 0;
    ssr_on_ticks = 0;
    digitalWrite(PIN_HEATER, LOW);
  } else {
    if (ssr_win_tick == 0) {
      if (duty <= 0.0f) {
        ssr_on_ticks = 0;
      } else if (duty >= 1.0f) {
        ssr_on_ticks = SSR_WINDOW_TICKS;
      } else {
        int ot = (int)(duty * (float)SSR_WINDOW_TICKS + 0.5f);
        if (ot < 3) {
          ssr_on_ticks = 0;
        } else if (ot > (int)SSR_WINDOW_TICKS - 3) {
          ssr_on_ticks = SSR_WINDOW_TICKS;
        } else {
          if (ot < SSR_MIN_PULSE_TICKS) ot = SSR_MIN_PULSE_TICKS;
          if (ot > (int)SSR_WINDOW_TICKS - SSR_MIN_PULSE_TICKS) {
            ot = SSR_WINDOW_TICKS - SSR_MIN_PULSE_TICKS;
          }
          ssr_on_ticks = (uint8_t)ot;
        }
      }
    }
    digitalWrite(PIN_HEATER, (ssr_win_tick < ssr_on_ticks) ? HIGH : LOW);
    ssr_win_tick++;
    if (ssr_win_tick >= SSR_WINDOW_TICKS) {
      ssr_win_tick = 0;
    }
  }

  digitalWrite(PIN_ALARM, any_fault ? HIGH : LOW);
}
