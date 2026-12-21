#include <Arduino.h>
#include <Wire.h>
#include <math.h>

// Pin assignments (must match design/machine.json controller.pins)
static const uint8_t PIN_HEATER  = 3;   // Heater relay drive: HIGH = heater ON
static const uint8_t PIN_CUTOFF  = 4;   // Independent safety cutoff relay: HIGH = enabled, LOW = cut power
static const uint8_t PIN_STIRRER = 5;   // Stirrer MOSFET gate: HIGH = stirring
static const uint8_t PIN_RESET   = 6;   // Manual fault reset button (INPUT_PULLUP, active LOW)
static const uint8_t PIN_PROBE   = A0;  // 10k NTC (GND) + 10k 1% pull-up (5V) divider

// Thermal & electrical parameters (must match design/machine.json)
static const float V_REF               = 5.0f;
static const float R_PULLUP_OHM        = 10000.0f;
static const float NTC_R25_OHM         = 10000.0f;
static const float NTC_BETA_K          = 3950.0f;

static const float TARGET_TEMP_C       = 65.0f;
static const float OVERHEAT_TRIP_C     = 75.0f;   // 10 C above hold, 3 C margin below 78 C limit
static const float RESET_ALLOW_C       = 68.0f;   // Must cool below this before manual reset allowed
static const float PROBE_V_MIN         = 0.25f;   // ~112 C or shorted thermistor
static const float PROBE_V_MAX         = 4.20f;   // ~-9 C or open wire

static const float HEATER_WATTS        = 300.0f;
static const float AMBIENT_REF_C       = 25.0f;
static const float LOSS_CEIL_W_PER_K   = 1.8f;    // Above 1.6x thermal loss so healthy 1.6x never false-trips
static const float WATCHDOG_ENERGY_J   = 9000.0f; // ~30s at 300W; catches stuck/detached probe before 78C even at 0.6x
static const float WATCHDOG_MIN_RISE_C = 1.0f;

static const unsigned long LOOP_PERIOD_MS   = 100UL;
static const unsigned long PWM_WINDOW_MS    = 6000UL;
static const unsigned long PWM_MIN_PULSE_MS = 600UL;
static const unsigned long OLED_PERIOD_MS   = 500UL;

enum FaultCode : uint8_t {
  FAULT_NONE = 0,
  FAULT_PROBE_RANGE = 1,
  FAULT_OVERHEAT = 2,
  FAULT_SWITCH_STUCK = 3,
  FAULT_PROBE_STUCK = 4,
  FAULT_PROBE_DROP = 5
};

static FaultCode fault_code = FAULT_NONE;
static bool heater_cmd = false;
static float pi_integral = 0.0f;
static uint8_t reset_hold_count = 0;

// Watchdog state
static float watchdog_ref_c = 0.0f;
static float watchdog_net_j = 0.0f;
static bool watchdog_init = false;

// Stuck-switch detector state
static unsigned long off_elapsed_ms = 0;
static float off_min_c = 999.0f;

// Sudden-drop detector state
static float recent_peak_c = -100.0f;
static unsigned long recent_peak_ms = 0;

static unsigned long last_loop_ms = 0;
static unsigned long window_start_ms = 0;
static unsigned long window_on_ms = 0;
static float pwm_carry_ms = 0.0f;
static bool window_started = false;
static unsigned long last_oled_ms = 0;

static void oledCmd(uint8_t cmd) {
  Wire.beginTransmission(0x3C);
  Wire.write(0x00);
  Wire.write(cmd);
  Wire.endTransmission();
}

static void oledInit() {
  Wire.begin();
#ifdef WIRE_HAS_TIMEOUT
  Wire.setWireTimeout(2500, true);
#endif
  const uint8_t init_seq[] = {
    0xAE, 0xD5, 0x80, 0xA8, 0x3F, 0xD3, 0x00, 0x40,
    0x8D, 0x14, 0x20, 0x00, 0xA1, 0xC8, 0xDA, 0x12,
    0x81, 0xCF, 0xD9, 0xF1, 0xDB, 0x40, 0xA4, 0xA6, 0xAF
  };
  for (uint8_t i = 0; i < sizeof(init_seq); ++i) {
    oledCmd(init_seq[i]);
  }
}

static const uint8_t FONT_DIGITS[12][5] = {
  {0x3E, 0x51, 0x49, 0x45, 0x3E}, // 0
  {0x00, 0x42, 0x7F, 0x40, 0x00}, // 1
  {0x42, 0x61, 0x51, 0x49, 0x46}, // 2
  {0x21, 0x41, 0x45, 0x4B, 0x31}, // 3
  {0x18, 0x14, 0x12, 0x7F, 0x10}, // 4
  {0x27, 0x45, 0x45, 0x45, 0x39}, // 5
  {0x3C, 0x4A, 0x49, 0x49, 0x30}, // 6
  {0x01, 0x71, 0x09, 0x05, 0x03}, // 7
  {0x36, 0x49, 0x49, 0x49, 0x36}, // 8
  {0x06, 0x49, 0x49, 0x29, 0x1E}, // 9
  {0x00, 0x60, 0x60, 0x00, 0x00}, // .
  {0x3E, 0x41, 0x41, 0x41, 0x22}  // C
};

static void oledDrawGlyph(uint8_t idx) {
  Wire.beginTransmission(0x3C);
  Wire.write(0x40);
  for (uint8_t i = 0; i < 5; ++i) {
    Wire.write(FONT_DIGITS[idx][i]);
  }
  Wire.write(0x00);
  Wire.endTransmission();
}

static void oledUpdate(float temp_c, bool heating, FaultCode fault) {
  oledCmd(0x21); oledCmd(0); oledCmd(127);
  oledCmd(0x22); oledCmd(0); oledCmd(0);
  int16_t tenths = (int16_t)roundf(temp_c * 10.0f);
  if (tenths < 0) tenths = 0;
  if (tenths > 999) tenths = 999;
  oledDrawGlyph((uint8_t)((tenths / 100) % 10));
  oledDrawGlyph((uint8_t)((tenths / 10) % 10));
  oledDrawGlyph(10); // '.'
  oledDrawGlyph((uint8_t)(tenths % 10));
  oledDrawGlyph(11); // 'C'
  oledDrawGlyph(fault != FAULT_NONE ? (uint8_t)fault : (heating ? 1 : 0));
}

static float readProbeVolts() {
  uint32_t sum = 0;
  for (uint8_t i = 0; i < 4; ++i) {
    sum += (uint32_t)analogRead(PIN_PROBE);
  }
  float adc = (float)sum * 0.25f;
  return adc * (V_REF / 1023.0f);
}

static float voltsToCelsius(float v) {
  float r_ntc = R_PULLUP_OHM * (v / (V_REF - v));
  float inv_t = (1.0f / 298.15f) + (logf(r_ntc / NTC_R25_OHM) / NTC_BETA_K);
  return (1.0f / inv_t) - 273.15f;
}

static void tripFault(FaultCode code) {
  fault_code = code;
  heater_cmd = false;
  digitalWrite(PIN_HEATER, LOW);
  digitalWrite(PIN_CUTOFF, LOW);
  digitalWrite(PIN_STIRRER, LOW);
}

void setup() {
  pinMode(PIN_HEATER, OUTPUT);
  pinMode(PIN_CUTOFF, OUTPUT);
  pinMode(PIN_STIRRER, OUTPUT);
  pinMode(PIN_RESET, INPUT_PULLUP);

  digitalWrite(PIN_HEATER, LOW);
  digitalWrite(PIN_CUTOFF, LOW);
  digitalWrite(PIN_STIRRER, LOW);

  oledInit();

  float v0 = readProbeVolts();
  if (v0 < PROBE_V_MIN || v0 > PROBE_V_MAX) {
    tripFault(FAULT_PROBE_RANGE);
  } else {
    float t0 = voltsToCelsius(v0);
    if (t0 >= OVERHEAT_TRIP_C) {
      tripFault(FAULT_OVERHEAT);
    } else {
      if (t0 >= 60.0f) {
        pi_integral = 0.12f;
      }
      watchdog_ref_c = t0;
      watchdog_init = true;
      recent_peak_c = t0;
      recent_peak_ms = millis();
      digitalWrite(PIN_CUTOFF, HIGH);
      digitalWrite(PIN_STIRRER, HIGH);
    }
  }
  last_loop_ms = millis();
  window_start_ms = last_loop_ms;
  last_oled_ms = last_loop_ms;
}

void loop() {
  unsigned long now = millis();
  if ((now - last_loop_ms) < LOOP_PERIOD_MS) {
    return;
  }
  float dt_s = (float)(now - last_loop_ms) * 0.001f;
  last_loop_ms = now;

  float v = readProbeVolts();
  if (v < PROBE_V_MIN || v > PROBE_V_MAX) {
    tripFault(FAULT_PROBE_RANGE);
    if ((now - last_oled_ms) >= OLED_PERIOD_MS) {
      last_oled_ms = now;
      oledUpdate(0.0f, false, fault_code);
    }
    return;
  }

  float temp_c = voltsToCelsius(v);

  // Immediate hardware-independent overheat cut-off
  if (temp_c >= OVERHEAT_TRIP_C) {
    tripFault(FAULT_OVERHEAT);
  }

  // Latched fault state: hardware-stuck-switch requires power cycle; other faults require debounced reset once clear
  if (fault_code != FAULT_NONE) {
    if (digitalRead(PIN_RESET) == LOW && fault_code != FAULT_SWITCH_STUCK && temp_c < RESET_ALLOW_C) {
      if (reset_hold_count < 255) reset_hold_count++;
    } else {
      reset_hold_count = 0;
    }

    if (reset_hold_count >= 2) {
      fault_code = FAULT_NONE;
      reset_hold_count = 0;
      pi_integral = 0.0f;
      window_on_ms = 0;
      pwm_carry_ms = 0.0f;
      window_started = false;
      watchdog_ref_c = temp_c;
      watchdog_net_j = 0.0f;
      off_elapsed_ms = 0;
      off_min_c = temp_c;
      recent_peak_c = temp_c;
      recent_peak_ms = now;
      digitalWrite(PIN_CUTOFF, HIGH);
      digitalWrite(PIN_STIRRER, HIGH);
    } else {
      digitalWrite(PIN_HEATER, LOW);
      digitalWrite(PIN_CUTOFF, LOW);
      digitalWrite(PIN_STIRRER, LOW);
      if ((now - last_oled_ms) >= OLED_PERIOD_MS) {
        last_oled_ms = now;
        oledUpdate(temp_c, false, fault_code);
      }
      return;
    }
  }

  // Sudden temperature drop check (probe fallen off hot pot into room air)
  if (temp_c >= recent_peak_c || (now - recent_peak_ms) >= 6000UL) {
    recent_peak_c = temp_c;
    recent_peak_ms = now;
  } else if ((recent_peak_c - temp_c) > 3.5f) {
    tripFault(FAULT_PROBE_DROP);
    return;
  }

  // Stuck-closed heater switch check while heater is commanded OFF
  if (!heater_cmd) {
    off_elapsed_ms += (unsigned long)(dt_s * 1000.0f);
    if (off_elapsed_ms <= 6000UL) {
      // Wait out 3x sensor lag before recording baseline
      off_min_c = temp_c;
    } else {
      if (temp_c < off_min_c) {
        off_min_c = temp_c;
      }
      if (off_elapsed_ms >= 16000UL && (temp_c - off_min_c) >= 1.0f) {
        tripFault(FAULT_SWITCH_STUCK);
        return;
      }
    }
  } else {
    off_elapsed_ms = 0;
    off_min_c = temp_c;
  }

  // Net-energy-rise watchdog (catches probe stuck at low/room temp or detached from cold pot)
  if (!watchdog_init) {
    watchdog_ref_c = temp_c;
    watchdog_init = true;
  }
  if (temp_c < TARGET_TEMP_C) {
    float p_in = heater_cmd ? HEATER_WATTS : 0.0f;
    float p_loss_est = LOSS_CEIL_W_PER_K * fmaxf(0.0f, temp_c - AMBIENT_REF_C);
    watchdog_net_j += (p_in - p_loss_est) * dt_s;
    if (watchdog_net_j < 0.0f) watchdog_net_j = 0.0f;

    if (temp_c >= (watchdog_ref_c + WATCHDOG_MIN_RISE_C)) {
      watchdog_ref_c = temp_c;
      watchdog_net_j = 0.0f;
    } else if (watchdog_net_j >= WATCHDOG_ENERGY_J) {
      tripFault(FAULT_PROBE_STUCK);
      return;
    }
  } else {
    watchdog_ref_c = temp_c;
    watchdog_net_j = 0.0f;
  }

  // PI time-proportioning temperature controller for 65.0 C hold
  float err = TARGET_TEMP_C - temp_c;
  float p_term = 0.70f * err;
  float raw_duty = p_term + pi_integral;

  if (fabsf(err) < 3.5f) {
    if (!((raw_duty >= 1.0f && err > 0.0f) || (raw_duty <= 0.0f && err < 0.0f))) {
      pi_integral += 0.0040f * err * dt_s;
      if (pi_integral > 0.28f) pi_integral = 0.28f;
      if (pi_integral < 0.04f) pi_integral = 0.04f;
    }
  }

  float duty = p_term + pi_integral;
  if (temp_c >= 66.0f) duty = 0.0f;
  if (duty > 1.0f) duty = 1.0f;
  if (duty < 0.0f) duty = 0.0f;

  // Latch window_on_ms only once per PWM window (with sigma-delta carry) to avoid relay chatter
  bool new_window = !window_started || ((now - window_start_ms) >= PWM_WINDOW_MS);
  if (new_window) {
    if (!window_started) {
      window_start_ms = now;
      window_started = true;
    } else {
      window_start_ms += PWM_WINDOW_MS;
      if ((now - window_start_ms) >= PWM_WINDOW_MS) {
        window_start_ms = now;
      }
    }

    float target_ms = duty * (float)PWM_WINDOW_MS + pwm_carry_ms;
    if (duty >= 0.99f) {
      window_on_ms = PWM_WINDOW_MS;
      pwm_carry_ms = 0.0f;
    } else if (duty <= 0.005f && temp_c >= TARGET_TEMP_C) {
      window_on_ms = 0;
      pwm_carry_ms = 0.0f;
    } else if (target_ms >= (float)(PWM_WINDOW_MS - PWM_MIN_PULSE_MS)) {
      window_on_ms = PWM_WINDOW_MS;
      pwm_carry_ms = target_ms - (float)PWM_WINDOW_MS;
    } else if (target_ms >= (float)PWM_MIN_PULSE_MS) {
      window_on_ms = (unsigned long)target_ms;
      pwm_carry_ms = target_ms - (float)window_on_ms;
    } else {
      window_on_ms = 0;
      pwm_carry_ms = target_ms;
    }
    if (pwm_carry_ms > (float)PWM_MIN_PULSE_MS) pwm_carry_ms = (float)PWM_MIN_PULSE_MS;
    if (pwm_carry_ms < -(float)PWM_MIN_PULSE_MS) pwm_carry_ms = -(float)PWM_MIN_PULSE_MS;
  }

  heater_cmd = ((now - window_start_ms) < window_on_ms) && (temp_c < 66.5f);

  digitalWrite(PIN_CUTOFF, HIGH);
  digitalWrite(PIN_HEATER, heater_cmd ? HIGH : LOW);
  digitalWrite(PIN_STIRRER, HIGH);

  if ((now - last_oled_ms) >= OLED_PERIOD_MS) {
    last_oled_ms = now;
    oledUpdate(temp_c, heater_cmd, fault_code);
  }
}
