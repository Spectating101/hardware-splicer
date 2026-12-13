/*
 * Poseidon 3-Channel Laboratory Syringe Pump Firmware
 * Target: Arduino Uno (arduino:avr:uno, ATmega328P @ 16 MHz) + CNC Shield V3 + 3x DRV8825
 *
 * Pin mapping (CNC Shield V3 standard):
 *   Ch 0 (X-axis): STEP = D2 (PD2), DIR = D5 (PD5)
 *   Ch 1 (Y-axis): STEP = D3 (PD3), DIR = D6 (PD6)
 *   Ch 2 (Z-axis): STEP = D4 (PD4), DIR = D7 (PD7)
 *   Enable (all):  EN   = D8 (PB0), active LOW
 *
 * Mechanical defaults:
 *   Lead screw: T8x4 (4.0 mm/rev), Motor: 200 full steps/rev (1.8 deg)
 *   Default microstepping: 1/32 (6400 steps/rev -> 1600 steps/mm)
 *
 * Serial protocol (115200 baud, LF-terminated):
 *   PING
 *   SET_SYRINGE <ch> <id_mm>
 *   SET_MICROSTEP <ch> <factor>
 *   RUN <ch> <rate_ml_hr> <INFUSE|WITHDRAW> <volume_ml>
 *   GRADIENT <ch> <start_ml_hr> <end_ml_hr> <duration_s> <INFUSE|WITHDRAW> [volume_ml]
 *   STOP <ch|ALL>
 *   ENABLE <0|1>
 *   STATUS [ch]
 */

#include <Arduino.h>
#include <avr/io.h>
#include <avr/interrupt.h>
#include <math.h>
#include <stdlib.h>
#include <string.h>

#define NUM_CHANNELS 3
#define ISR_HZ 25000.0f
#define MAX_STEP_RATE_HZ 12000.0f
#define LEAD_MM_PER_REV 4.0f
#define MOTOR_FULL_STEPS 200.0f
#define TWO_POW_32 4294967296.0f
#define PI_F 3.14159265f

static const uint8_t STEP_PIN[NUM_CHANNELS] = {2, 3, 4};
static const uint8_t DIR_PIN[NUM_CHANNELS]  = {5, 6, 7};
static const uint8_t STEP_MASK[NUM_CHANNELS] = {
  (uint8_t)(1 << PD2),
  (uint8_t)(1 << PD3),
  (uint8_t)(1 << PD4)
};
static const uint8_t ALL_STEP_MASK = (uint8_t)((1 << PD2) | (1 << PD3) | (1 << PD4));
static const uint8_t EN_PIN = 8;

// ISR-shared DDS stepping state
volatile uint32_t g_phase_acc[NUM_CHANNELS]    = {0, 0, 0};
volatile uint32_t g_phase_inc[NUM_CHANNELS]    = {0, 0, 0};
volatile uint32_t g_steps_done[NUM_CHANNELS]   = {0, 0, 0};
volatile uint32_t g_steps_target[NUM_CHANNELS] = {0, 0, 0};
volatile bool     g_has_limit[NUM_CHANNELS]    = {false, false, false};
volatile bool     g_active[NUM_CHANNELS]       = {false, false, false};

// Host-configured channel parameters
float    g_syringe_id_mm[NUM_CHANNELS]  = {4.78f, 14.50f, 26.70f};
uint16_t g_microstep[NUM_CHANNELS]      = {32, 32, 32};
float    g_steps_per_ml[NUM_CHANNELS]   = {0.0f, 0.0f, 0.0f};
bool     g_dir_infuse[NUM_CHANNELS]     = {true, true, true};
float    g_current_rate[NUM_CHANNELS]   = {0.0f, 0.0f, 0.0f};
float    g_target_vol_ml[NUM_CHANNELS]  = {0.0f, 0.0f, 0.0f};

// Gradient state
bool     g_grad_active[NUM_CHANNELS]      = {false, false, false};
float    g_grad_start_rate[NUM_CHANNELS]  = {0.0f, 0.0f, 0.0f};
float    g_grad_end_rate[NUM_CHANNELS]    = {0.0f, 0.0f, 0.0f};
uint32_t g_grad_start_ms[NUM_CHANNELS]    = {0, 0, 0};
uint32_t g_grad_duration_ms[NUM_CHANNELS] = {0, 0, 0};

bool g_drivers_enabled = false;
char g_rx_buf[96];
uint8_t g_rx_len = 0;
uint32_t g_last_grad_tick_ms = 0;

ISR(TIMER1_COMPA_vect) {
  uint8_t pulse_mask = 0;

  for (uint8_t i = 0; i < NUM_CHANNELS; i++) {
    if (!g_active[i]) {
      continue;
    }
    uint32_t inc = g_phase_inc[i];
    uint32_t acc = g_phase_acc[i] + inc;
    g_phase_acc[i] = acc;
    if (acc < inc) {
      pulse_mask |= STEP_MASK[i];
    }
  }

  if (pulse_mask == 0) {
    return;
  }

  PORTD |= pulse_mask;

  // Update step counters while STEP high (> 2 us pulse width guaranteed for DRV8825)
  for (uint8_t i = 0; i < NUM_CHANNELS; i++) {
    if (pulse_mask & STEP_MASK[i]) {
      uint32_t done = g_steps_done[i] + 1UL;
      g_steps_done[i] = done;
      if (g_has_limit[i] && done >= g_steps_target[i]) {
        g_active[i] = false;
        g_phase_inc[i] = 0;
      }
    }
  }

  __builtin_avr_delay_cycles(24);
  PORTD &= (uint8_t)(~ALL_STEP_MASK);
}

void recompute_calibration(uint8_t ch) {
  float radius_mm = g_syringe_id_mm[ch] * 0.5f;
  float area_mm2 = PI_F * radius_mm * radius_mm;
  float steps_per_mm = (MOTOR_FULL_STEPS * (float)g_microstep[ch]) / LEAD_MM_PER_REV;
  g_steps_per_ml[ch] = (1000.0f / area_mm2) * steps_per_mm;
}

void set_drivers_enabled(bool en) {
  g_drivers_enabled = en;
  digitalWrite(EN_PIN, en ? LOW : HIGH);
}

uint32_t rate_to_phase_inc(uint8_t ch, float rate_ml_hr, bool *ok) {
  if (rate_ml_hr <= 0.0f) {
    *ok = false;
    return 0;
  }
  float step_hz = (rate_ml_hr / 3600.0f) * g_steps_per_ml[ch];
  if (step_hz > MAX_STEP_RATE_HZ) {
    *ok = false;
    return 0;
  }
  *ok = true;
  float inc_f = (step_hz / ISR_HZ) * TWO_POW_32 + 0.5f;
  if (inc_f < 1.0f) {
    inc_f = 1.0f;
  }
  return (uint32_t)inc_f;
}

void stop_channel(uint8_t ch) {
  noInterrupts();
  g_active[ch] = false;
  g_phase_inc[ch] = 0;
  interrupts();
  g_grad_active[ch] = false;
  g_current_rate[ch] = 0.0f;
}

bool parse_direction(const char *tok, bool *is_infuse) {
  if (tok == NULL) {
    return false;
  }
  if (strcasecmp(tok, "INFUSE") == 0 || strcasecmp(tok, "I") == 0 || strcmp(tok, "1") == 0) {
    *is_infuse = true;
    return true;
  }
  if (strcasecmp(tok, "WITHDRAW") == 0 || strcasecmp(tok, "W") == 0 || strcmp(tok, "0") == 0) {
    *is_infuse = false;
    return true;
  }
  return false;
}

bool parse_channel(const char *tok, uint8_t *ch) {
  if (tok == NULL || tok[0] < '0' || tok[0] > '9' || tok[1] != '\0') {
    return false;
  }
  int val = tok[0] - '0';
  if (val < 0 || val >= NUM_CHANNELS) {
    return false;
  }
  *ch = (uint8_t)val;
  return true;
}

void print_channel_status(uint8_t ch) {
  noInterrupts();
  bool is_act = g_active[ch];
  uint32_t done = g_steps_done[ch];
  interrupts();

  if (!is_act && g_current_rate[ch] > 0.0f && !g_grad_active[ch]) {
    g_current_rate[ch] = 0.0f;
  }

  float delivered_ml = (g_steps_per_ml[ch] > 0.0f) ? ((float)done / g_steps_per_ml[ch]) : 0.0f;
  Serial.print(F("STATUS "));
  Serial.print(ch);
  Serial.print(' ');
  Serial.print(is_act ? F("RUNNING ") : F("IDLE "));
  Serial.print(g_dir_infuse[ch] ? F("INFUSE ") : F("WITHDRAW "));
  Serial.print(is_act ? g_current_rate[ch] : 0.0f, 4);
  Serial.print(' ');
  Serial.print(delivered_ml, 4);
  Serial.print(' ');
  Serial.print(g_target_vol_ml[ch], 4);
  Serial.print(' ');
  Serial.print(g_syringe_id_mm[ch], 3);
  Serial.print(' ');
  Serial.println(g_microstep[ch]);
}

void process_line(char *line) {
  char *cmd = strtok(line, " \t");
  if (cmd == NULL) {
    return;
  }

  if (strcasecmp(cmd, "PING") == 0) {
    Serial.println(F("OK PONG POSEIDON-3CH v1.0"));
    return;
  }

  if (strcasecmp(cmd, "SET_SYRINGE") == 0) {
    uint8_t ch = 0;
    char *t_ch = strtok(NULL, " \t");
    char *t_id = strtok(NULL, " \t");
    if (!parse_channel(t_ch, &ch) || t_id == NULL) {
      Serial.println(F("ERR BAD_ARGS"));
      return;
    }
    float id_mm = (float)atof(t_id);
    if (id_mm < 1.0f || id_mm > 60.0f) {
      Serial.println(F("ERR BAD_DIAMETER"));
      return;
    }
    g_syringe_id_mm[ch] = id_mm;
    recompute_calibration(ch);
    Serial.print(F("OK SYRINGE "));
    Serial.print(ch);
    Serial.print(' ');
    Serial.println(id_mm, 3);
    return;
  }

  if (strcasecmp(cmd, "SET_MICROSTEP") == 0) {
    uint8_t ch = 0;
    char *t_ch = strtok(NULL, " \t");
    char *t_ms = strtok(NULL, " \t");
    if (!parse_channel(t_ch, &ch) || t_ms == NULL) {
      Serial.println(F("ERR BAD_ARGS"));
      return;
    }
    int ms = atoi(t_ms);
    if (ms != 1 && ms != 2 && ms != 4 && ms != 8 && ms != 16 && ms != 32) {
      Serial.println(F("ERR BAD_MICROSTEP"));
      return;
    }
    g_microstep[ch] = (uint16_t)ms;
    recompute_calibration(ch);
    Serial.print(F("OK MICROSTEP "));
    Serial.print(ch);
    Serial.print(' ');
    Serial.println(ms);
    return;
  }

  if (strcasecmp(cmd, "RUN") == 0) {
    uint8_t ch = 0;
    char *t_ch   = strtok(NULL, " \t");
    char *t_rate = strtok(NULL, " \t");
    char *t_dir  = strtok(NULL, " \t");
    char *t_vol  = strtok(NULL, " \t");
    bool is_inf = true;
    if (!parse_channel(t_ch, &ch) || t_rate == NULL || !parse_direction(t_dir, &is_inf)) {
      Serial.println(F("ERR BAD_ARGS"));
      return;
    }
    float rate = (float)atof(t_rate);
    float vol  = (t_vol != NULL) ? (float)atof(t_vol) : 0.0f;
    if (vol < 0.0f) {
      Serial.println(F("ERR BAD_VOLUME"));
      return;
    }

    bool rate_ok = false;
    uint32_t inc = rate_to_phase_inc(ch, rate, &rate_ok);
    if (!rate_ok) {
      Serial.println(F("ERR RATE_OUT_OF_RANGE"));
      return;
    }

    bool has_lim = (vol > 0.0f);
    uint32_t target_steps = has_lim ? (uint32_t)(vol * g_steps_per_ml[ch] + 0.5f) : 0UL;
    if (has_lim && target_steps == 0UL) {
      target_steps = 1UL;
    }

    stop_channel(ch);
    g_dir_infuse[ch] = is_inf;
    g_current_rate[ch] = rate;
    g_target_vol_ml[ch] = vol;
    digitalWrite(DIR_PIN[ch], is_inf ? HIGH : LOW);
    delayMicroseconds(5);
    set_drivers_enabled(true);

    noInterrupts();
    g_phase_acc[ch] = 0;
    g_phase_inc[ch] = inc;
    g_steps_done[ch] = 0;
    g_steps_target[ch] = target_steps;
    g_has_limit[ch] = has_lim;
    g_active[ch] = true;
    interrupts();

    Serial.print(F("OK RUN "));
    Serial.print(ch);
    Serial.print(' ');
    Serial.print(rate, 4);
    Serial.print(' ');
    Serial.print(is_inf ? F("INFUSE ") : F("WITHDRAW "));
    Serial.println(vol, 4);
    return;
  }

  if (strcasecmp(cmd, "GRADIENT") == 0) {
    uint8_t ch = 0;
    char *t_ch   = strtok(NULL, " \t");
    char *t_r0   = strtok(NULL, " \t");
    char *t_r1   = strtok(NULL, " \t");
    char *t_dur  = strtok(NULL, " \t");
    char *t_dir  = strtok(NULL, " \t");
    char *t_vol  = strtok(NULL, " \t");
    bool is_inf = true;
    if (!parse_channel(t_ch, &ch) || t_r0 == NULL || t_r1 == NULL || t_dur == NULL || !parse_direction(t_dir, &is_inf)) {
      Serial.println(F("ERR BAD_ARGS"));
      return;
    }
    float r0  = (float)atof(t_r0);
    float r1  = (float)atof(t_r1);
    float dur = (float)atof(t_dur);
    float vol = (t_vol != NULL) ? (float)atof(t_vol) : 0.0f;
    if (dur <= 0.0f || vol < 0.0f) {
      Serial.println(F("ERR BAD_ARGS"));
      return;
    }

    bool ok0 = false, ok1 = false;
    uint32_t inc0 = rate_to_phase_inc(ch, r0, &ok0);
    rate_to_phase_inc(ch, r1, &ok1);
    if (!ok0 || !ok1) {
      Serial.println(F("ERR RATE_OUT_OF_RANGE"));
      return;
    }

    bool has_lim = (vol > 0.0f);
    uint32_t target_steps = has_lim ? (uint32_t)(vol * g_steps_per_ml[ch] + 0.5f) : 0UL;
    if (has_lim && target_steps == 0UL) {
      target_steps = 1UL;
    }

    stop_channel(ch);
    g_dir_infuse[ch] = is_inf;
    g_current_rate[ch] = r0;
    g_target_vol_ml[ch] = vol;
    g_grad_start_rate[ch] = r0;
    g_grad_end_rate[ch] = r1;
    g_grad_start_ms[ch] = millis();
    g_grad_duration_ms[ch] = (uint32_t)(dur * 1000.0f);
    if (g_grad_duration_ms[ch] == 0UL) {
      g_grad_duration_ms[ch] = 1UL;
    }
    g_grad_active[ch] = true;

    digitalWrite(DIR_PIN[ch], is_inf ? HIGH : LOW);
    delayMicroseconds(5);
    set_drivers_enabled(true);

    noInterrupts();
    g_phase_acc[ch] = 0;
    g_phase_inc[ch] = inc0;
    g_steps_done[ch] = 0;
    g_steps_target[ch] = target_steps;
    g_has_limit[ch] = has_lim;
    g_active[ch] = true;
    interrupts();

    Serial.print(F("OK GRADIENT "));
    Serial.print(ch);
    Serial.print(' ');
    Serial.print(r0, 4);
    Serial.print(' ');
    Serial.print(r1, 4);
    Serial.print(' ');
    Serial.print(dur, 1);
    Serial.print(' ');
    Serial.print(is_inf ? F("INFUSE ") : F("WITHDRAW "));
    Serial.println(vol, 4);
    return;
  }

  if (strcasecmp(cmd, "STOP") == 0) {
    char *t_arg = strtok(NULL, " \t");
    if (t_arg == NULL || strcasecmp(t_arg, "ALL") == 0) {
      for (uint8_t i = 0; i < NUM_CHANNELS; i++) {
        stop_channel(i);
      }
      Serial.println(F("OK STOP ALL"));
      return;
    }
    uint8_t ch = 0;
    if (!parse_channel(t_arg, &ch)) {
      Serial.println(F("ERR BAD_CHANNEL"));
      return;
    }
    stop_channel(ch);
    Serial.print(F("OK STOP "));
    Serial.println(ch);
    return;
  }

  if (strcasecmp(cmd, "ENABLE") == 0) {
    char *t_en = strtok(NULL, " \t");
    if (t_en == NULL || (strcmp(t_en, "0") != 0 && strcmp(t_en, "1") != 0)) {
      Serial.println(F("ERR BAD_ARGS"));
      return;
    }
    bool en = (t_en[0] == '1');
    if (!en) {
      for (uint8_t i = 0; i < NUM_CHANNELS; i++) {
        stop_channel(i);
      }
    }
    set_drivers_enabled(en);
    Serial.print(F("OK ENABLE "));
    Serial.println(en ? 1 : 0);
    return;
  }

  if (strcasecmp(cmd, "STATUS") == 0) {
    char *t_ch = strtok(NULL, " \t");
    if (t_ch == NULL) {
      for (uint8_t i = 0; i < NUM_CHANNELS; i++) {
        print_channel_status(i);
      }
      Serial.println(F("OK STATUS"));
      return;
    }
    uint8_t ch = 0;
    if (!parse_channel(t_ch, &ch)) {
      Serial.println(F("ERR BAD_CHANNEL"));
      return;
    }
    print_channel_status(ch);
    Serial.println(F("OK STATUS"));
    return;
  }

  Serial.println(F("ERR UNKNOWN_CMD"));
}

void update_gradients() {
  uint32_t now_ms = millis();
  if ((uint32_t)(now_ms - g_last_grad_tick_ms) < 10UL) {
    return;
  }
  g_last_grad_tick_ms = now_ms;

  for (uint8_t ch = 0; ch < NUM_CHANNELS; ch++) {
    if (!g_grad_active[ch]) {
      continue;
    }

    noInterrupts();
    bool still_active = g_active[ch];
    bool has_lim = g_has_limit[ch];
    interrupts();

    if (!still_active) {
      g_grad_active[ch] = false;
      g_current_rate[ch] = 0.0f;
      continue;
    }

    uint32_t elapsed = now_ms - g_grad_start_ms[ch];
    uint32_t dur = g_grad_duration_ms[ch];
    if (elapsed >= dur) {
      g_grad_active[ch] = false;
      if (!has_lim) {
        stop_channel(ch);
      } else {
        bool ok = false;
        uint32_t inc_end = rate_to_phase_inc(ch, g_grad_end_rate[ch], &ok);
        if (ok) {
          g_current_rate[ch] = g_grad_end_rate[ch];
          noInterrupts();
          g_phase_inc[ch] = inc_end;
          interrupts();
        }
      }
      continue;
    }

    float frac = (float)elapsed / (float)dur;
    float rate_now = g_grad_start_rate[ch] + (g_grad_end_rate[ch] - g_grad_start_rate[ch]) * frac;
    bool ok = false;
    uint32_t inc_now = rate_to_phase_inc(ch, rate_now, &ok);
    if (ok) {
      g_current_rate[ch] = rate_now;
      noInterrupts();
      g_phase_inc[ch] = inc_now;
      interrupts();
    }
  }
}

void setup() {
  for (uint8_t i = 0; i < NUM_CHANNELS; i++) {
    pinMode(STEP_PIN[i], OUTPUT);
    pinMode(DIR_PIN[i], OUTPUT);
    digitalWrite(STEP_PIN[i], LOW);
    digitalWrite(DIR_PIN[i], HIGH);
    recompute_calibration(i);
  }
  pinMode(EN_PIN, OUTPUT);
  // Keep drivers enabled (holding torque active) on boot so a pressurized syringe cannot back-drive T8x4
  set_drivers_enabled(true);

  Serial.begin(115200);

  // Configure Timer1 CTC at 25 kHz
  cli();
  TCCR1A = 0;
  TCCR1B = 0;
  TCNT1  = 0;
  OCR1A  = 639;
  TCCR1B = (1 << WGM12) | (1 << CS10);
  TIMSK1 = (1 << OCIE1A);
  sei();

  Serial.println(F("READY POSEIDON-3CH v1.0"));
}

void loop() {
  while (Serial.available() > 0) {
    char c = (char)Serial.read();
    if (c == '\r') {
      continue;
    }
    if (c == '\n') {
      g_rx_buf[g_rx_len] = '\0';
      if (g_rx_len > 0) {
        process_line(g_rx_buf);
      }
      g_rx_len = 0;
    } else if (g_rx_len < (sizeof(g_rx_buf) - 1)) {
      g_rx_buf[g_rx_len++] = c;
    }
  }

  update_gradients();
}
