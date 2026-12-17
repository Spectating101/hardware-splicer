/*
 * SCARA 3-Axis Horizontal Pick-and-Place Controller
 * Target: Arduino Mega 2560 (fqbn: arduino:avr:mega)
 * Serial Trigger: "RUN" at 115200 baud
 *
 * Joints:
 *   J1 (Shoulder): STEP=2, DIR=3, ENDSTOP=22 (active LOW, trips at -120.0 deg)
 *   J2 (Elbow):    STEP=4, DIR=5, ENDSTOP=23 (active LOW, trips at -145.0 deg)
 *   J3 (Wrist):    STEP=6, DIR=7, ENDSTOP=24 (active LOW, trips at -25.0 deg)
 *   Gripper:       PIN=8 (HIGH=close, LOW=open)
 */

#include <Arduino.h>
#include <math.h>
#include <util/delay.h>

#ifndef M_PI
#define M_PI 3.14159265358979323846
#endif

// ---------------- Hardware Pin Definitions ----------------
static const uint8_t STEP_PINS[3]    = {2, 4, 6};
static const uint8_t DIR_PINS[3]     = {3, 5, 7};
static const uint8_t ENDSTOP_PINS[3] = {22, 23, 24};
static const uint8_t GRIPPER_PIN     = 8;
static const uint8_t ENDSTOP_ACTIVE  = LOW;

// ---------------- Kinematics & Joint Parameters ----------------
static const float L1_MM = 280.0f;
static const float L2_MM = 230.0f;
static const float L3_MM = 65.0f;

static const float MIN_DEG[3]     = {-125.0f, -150.0f, -30.0f};
static const float MAX_DEG[3]     = { 110.0f,  135.0f, 140.0f};
static const float HOME_TRIP_OFFSET_DEG = 5.0f;

// 200 steps/rev * 8 microsteps * 50:1 ratio = 80000 steps/rev = 222.22222 steps/deg
static const float STEPS_PER_DEG[3] = {
  (200.0f * 8.0f * 50.0f) / 360.0f,
  (200.0f * 8.0f * 50.0f) / 360.0f,
  (200.0f * 8.0f * 50.0f) / 360.0f
};

// Firmware motion limits (kept safely below machine.json max_deg_s and accel_deg_s2)
static const float V_MAX_DEG_S[3]  = { 95.0f, 104.0f, 104.0f};
static const float A_MAX_DEG_S2[3] = {320.0f, 400.0f, 450.0f};
static const float V_SEEK_DEG_S[3] = { 36.0f,  40.0f,  36.0f};
static const float V_BACK_DEG_S    = 8.0f;
static const float V_CREEP_DEG_S   = 1.5f;
static const float V_FINAL_DEG_S   = 2.5f;

// Safe transit poses
static const float TRANSIT_THETA2_DEG = -120.0f;
static const float SAFE_OUT_THETA1_MIN_DEG = 65.0f;
static const uint16_t GRIPPER_DWELL_MS = 280; // >= 0.25 s required before & after

// ---------------- Timer1 25 kHz DDA Stepper Engine ----------------
static const uint32_t F_TICK = 25000UL;        // 16 MHz / 640 = 25000 Hz (40 us)
static const uint32_t PHASE_ONE = (1UL << 24); // Q24 fixed point

static const uint8_t MODE_IDLE         = 0;
static const uint8_t MODE_MOVE         = 1;
static const uint8_t MODE_HOME_SEEK    = 2;
static const uint8_t MODE_HOME_DECEL   = 3;
static const uint8_t MODE_HOME_BACKOFF = 4;
static const uint8_t MODE_HOME_CREEP   = 5;

// Direct port access cached at setup()
static volatile uint8_t *step_port[3];
static uint8_t step_bit[3];
static volatile uint8_t *dir_port[3];
static uint8_t dir_bit[3];
static volatile uint8_t *end_in[3];
static uint8_t end_bit[3];

// Motion state shared with ISR
static volatile uint8_t axis_mode[3] = {MODE_IDLE, MODE_IDLE, MODE_IDLE};
static volatile bool axis_active[3] = {false, false, false};
static volatile int8_t move_dir[3] = {1, 1, 1};
static volatile int32_t pos_steps[3] = {0, 0, 0};
static volatile int32_t target_steps[3] = {0, 0, 0};
static volatile uint32_t phase_acc[3] = {0, 0, 0};
static volatile uint32_t vel_q24[3] = {0, 0, 0};
static volatile uint32_t v_cruise_q24[3] = {0, 0, 0};
static volatile uint32_t v_min_q24[3] = {0, 0, 0};
static volatile uint32_t dv_q24[3] = {0, 0, 0};
static uint16_t stop_k[3] = {0, 0, 0};

static uint8_t isr_subtick = 0;

inline uint32_t sps_to_q24(float sps) {
  double val = ((double)sps * (double)PHASE_ONE) / (double)F_TICK;
  if (val < 1.0) val = 1.0;
  if (val > (double)(PHASE_ONE - 1UL)) val = (double)(PHASE_ONE - 1UL);
  return (uint32_t)val;
}

inline void set_dir_pin(uint8_t j, int8_t dir) {
  move_dir[j] = dir;
  if (dir > 0) {
    *dir_port[j] |= dir_bit[j];
  } else {
    *dir_port[j] &= ~dir_bit[j];
  }
}

inline bool read_endstop_isr(uint8_t j) {
  bool pin_high = ((*end_in[j] & end_bit[j]) != 0);
  return (ENDSTOP_ACTIVE == HIGH) ? pin_high : !pin_high;
}

ISR(TIMER1_COMPA_vect) {
  uint8_t pulsed_mask = 0;

  // 1. Step generation & endstop monitoring at 25 kHz
  for (uint8_t j = 0; j < 3; j++) {
    if (!axis_active[j]) continue;

    uint8_t m = axis_mode[j];
    if (m == MODE_HOME_SEEK) {
      if (read_endstop_isr(j)) {
        axis_mode[j] = MODE_HOME_DECEL;
      }
    } else if (m == MODE_HOME_BACKOFF) {
      if (!read_endstop_isr(j)) {
        axis_mode[j] = MODE_HOME_DECEL;
      }
    } else if (m == MODE_HOME_CREEP) {
      if (read_endstop_isr(j)) {
        vel_q24[j] = 0;
        phase_acc[j] = 0;
        axis_active[j] = false;
        axis_mode[j] = MODE_IDLE;
        continue;
      }
    }

    phase_acc[j] += vel_q24[j];
    if (phase_acc[j] >= PHASE_ONE) {
      phase_acc[j] -= PHASE_ONE;
      *step_port[j] |= step_bit[j];
      pulsed_mask |= (1U << j);
      pos_steps[j] += move_dir[j];

      if (axis_mode[j] == MODE_MOVE && pos_steps[j] == target_steps[j]) {
        vel_q24[j] = 0;
        phase_acc[j] = 0;
        axis_active[j] = false;
        axis_mode[j] = MODE_IDLE;
      }
    }
  }

  // Ensure >= 3 us STEP pulse width (DM422S requires >= 2.5 us)
  if (pulsed_mask) {
    _delay_us(3.0);
    for (uint8_t j = 0; j < 3; j++) {
      if (pulsed_mask & (1U << j)) {
        *step_port[j] &= ~step_bit[j];
      }
    }
  }

  // 2. 1 kHz trapezoidal velocity update (every 25th tick, division-free)
  isr_subtick++;
  if (isr_subtick >= 25) {
    isr_subtick = 0;
    for (uint8_t j = 0; j < 3; j++) {
      if (!axis_active[j]) continue;

      uint8_t m = axis_mode[j];
      if (m == MODE_HOME_DECEL) {
        if (vel_q24[j] > dv_q24[j]) {
          vel_q24[j] -= dv_q24[j];
        } else {
          vel_q24[j] = 0;
          phase_acc[j] = 0;
          axis_active[j] = false;
          axis_mode[j] = MODE_IDLE;
        }
        continue;
      }

      if (m == MODE_HOME_SEEK || m == MODE_HOME_BACKOFF || m == MODE_HOME_CREEP) {
        if (vel_q24[j] + dv_q24[j] < v_cruise_q24[j]) {
          vel_q24[j] += dv_q24[j];
        } else {
          vel_q24[j] = v_cruise_q24[j];
        }
        continue;
      }

      // MODE_MOVE trapezoidal profile
      int32_t diff = target_steps[j] - pos_steps[j];
      int32_t signed_rem = diff * (int32_t)move_dir[j];
      if (signed_rem <= 0) {
        vel_q24[j] = 0;
        phase_acc[j] = 0;
        axis_active[j] = false;
        axis_mode[j] = MODE_IDLE;
        continue;
      }
      uint32_t dist_rem = (uint32_t)signed_rem;

      // Division-free Q24 -> steps/s and stopping distance:
      // stop_steps = ((v_sps >> 4)^2 * stop_k[j]) >> 19
      uint32_t v_sps = ((vel_q24[j] >> 10) * F_TICK) >> 14;
      uint16_t v16 = (uint16_t)(v_sps >> 4);
      uint32_t v16_sq = (uint32_t)v16 * (uint32_t)v16;
      uint32_t stop_steps = (v16_sq * (uint32_t)stop_k[j]) >> 19;
      uint32_t decel_thresh = stop_steps + (v_sps >> 10) + 4UL;
      uint32_t accel_thresh = stop_steps + (v_sps >> 9) + 12UL;

      if (dist_rem <= decel_thresh) {
        if (vel_q24[j] > v_min_q24[j] + dv_q24[j]) {
          vel_q24[j] -= dv_q24[j];
        } else {
          vel_q24[j] = v_min_q24[j];
        }
      } else if (dist_rem > accel_thresh) {
        if (vel_q24[j] + dv_q24[j] < v_cruise_q24[j]) {
          vel_q24[j] += dv_q24[j];
        } else {
          vel_q24[j] = v_cruise_q24[j];
        }
      }
    }
  }
}

// ---------------- Motion Helpers ----------------
void wait_idle() {
  while (true) {
    noInterrupts();
    bool busy = axis_active[0] || axis_active[1] || axis_active[2];
    interrupts();
    if (!busy) break;
    delay(1);
  }
}

bool read_endstop(uint8_t j) {
  return (digitalRead(ENDSTOP_PINS[j]) == ENDSTOP_ACTIVE);
}

int32_t deg_to_steps(uint8_t j, float deg) {
  if (deg < MIN_DEG[j]) deg = MIN_DEG[j];
  if (deg > MAX_DEG[j]) deg = MAX_DEG[j];
  return lroundf(deg * STEPS_PER_DEG[j]);
}

void start_move_joint(uint8_t j, float target_deg) {
  int32_t tgt = deg_to_steps(j, target_deg);
  uint32_t vc = sps_to_q24(V_MAX_DEG_S[j] * STEPS_PER_DEG[j]);
  noInterrupts();
  int32_t cur = pos_steps[j];
  if (tgt == cur) {
    interrupts();
    return;
  }
  int8_t dir = (tgt > cur) ? 1 : -1;
  set_dir_pin(j, dir);
  target_steps[j] = tgt;
  v_cruise_q24[j] = vc;
  vel_q24[j] = 0;
  phase_acc[j] = 0;
  axis_mode[j] = MODE_MOVE;
  axis_active[j] = true;
  interrupts();
}

void move_joint_blocking(uint8_t j, float target_deg) {
  start_move_joint(j, target_deg);
  wait_idle();
}

void move_j1_j3_blocking(float j1_deg, float j3_deg) {
  start_move_joint(0, j1_deg);
  start_move_joint(2, j3_deg);
  wait_idle();
}

void home_joint(uint8_t j) {
  // If not already on the endstop, fast-seek negative until endstop triggers
  if (!read_endstop(j)) {
    uint32_t vc = sps_to_q24(V_SEEK_DEG_S[j] * STEPS_PER_DEG[j]);
    noInterrupts();
    set_dir_pin(j, -1);
    v_cruise_q24[j] = vc;
    vel_q24[j] = 0;
    phase_acc[j] = 0;
    axis_mode[j] = MODE_HOME_SEEK;
    axis_active[j] = true;
    interrupts();
    wait_idle();
    delay(40);
  }

  // Back off positive until endstop clears
  if (read_endstop(j)) {
    uint32_t vc = sps_to_q24(V_BACK_DEG_S * STEPS_PER_DEG[j]);
    noInterrupts();
    set_dir_pin(j, 1);
    v_cruise_q24[j] = vc;
    vel_q24[j] = 0;
    phase_acc[j] = 0;
    axis_mode[j] = MODE_HOME_BACKOFF;
    axis_active[j] = true;
    interrupts();
    wait_idle();
    delay(40);
  }

  // Creep negative slowly until endstop just trips (min_deg + 5.0 deg)
  if (!read_endstop(j)) {
    uint32_t vc = sps_to_q24(V_CREEP_DEG_S * STEPS_PER_DEG[j]);
    noInterrupts();
    set_dir_pin(j, -1);
    v_cruise_q24[j] = vc;
    vel_q24[j] = vc;
    phase_acc[j] = 0;
    axis_mode[j] = MODE_HOME_CREEP;
    axis_active[j] = true;
    interrupts();
    wait_idle();
  }

  // Zero reference at MIN_DEG + 5.0 deg
  int32_t home_steps = lroundf((MIN_DEG[j] + HOME_TRIP_OFFSET_DEG) * STEPS_PER_DEG[j]);
  noInterrupts();
  pos_steps[j] = home_steps;
  target_steps[j] = home_steps;
  interrupts();
  delay(30);
}

void home_all() {
  // Home J2 first (folds arm to -145 deg, clearing the column at (430, 0)),
  // then J3, then J1 safely inside r <= 280 mm.
  home_joint(1);
  home_joint(2);
  home_joint(0);
}

void gripper_close() {
  wait_idle();
  delay(GRIPPER_DWELL_MS);
  digitalWrite(GRIPPER_PIN, HIGH);
  delay(GRIPPER_DWELL_MS);
}

void gripper_open() {
  wait_idle();
  delay(GRIPPER_DWELL_MS);
  digitalWrite(GRIPPER_PIN, LOW);
  delay(GRIPPER_DWELL_MS);
}

// ---------------- Inverse Kinematics ----------------
void solve_ik(float x_mm, float y_mm, float heading_deg, bool elbow_positive, float *out_t1, float *out_t2, float *out_t3) {
  float phi = heading_deg * (float)M_PI / 180.0f;
  float xw = x_mm - L3_MM * cosf(phi);
  float yw = y_mm - L3_MM * sinf(phi);

  float rw2 = xw * xw + yw * yw;
  float c2 = (rw2 - L1_MM * L1_MM - L2_MM * L2_MM) / (2.0f * L1_MM * L2_MM);
  if (c2 > 1.0f) c2 = 1.0f;
  if (c2 < -1.0f) c2 = -1.0f;

  float s2 = sqrtf(1.0f - c2 * c2);
  if (!elbow_positive) s2 = -s2;

  float t2 = atan2f(s2, c2);
  float alpha = atan2f(yw, xw);
  float beta = atan2f(L2_MM * s2, L1_MM + L2_MM * c2);
  float t1 = alpha - beta;

  float t1_deg = t1 * 180.0f / (float)M_PI;
  float t2_deg = t2 * 180.0f / (float)M_PI;
  *out_t1 = t1_deg;
  *out_t2 = t2_deg;
  *out_t3 = heading_deg - t1_deg - t2_deg;
}

// ---------------- Task Execution ----------------
void run_pick_and_place() {
  static const float NEST_X[6] = {200.0f, 250.0f, 300.0f, 350.0f, 400.0f, 450.0f};
  static const float IN_Y  = -230.0f;
  static const float OUT_Y =  230.0f;

  Serial.println(F("HOMING"));
  home_all();

  // Move from home (-120, -145, -25) to Input 1
  float in_t1, in_t2, in_t3;
  solve_ik(NEST_X[0], IN_Y, 0.0f, true, &in_t1, &in_t2, &in_t3);
  move_j1_j3_blocking(in_t1, in_t3);
  move_joint_blocking(1, in_t2);

  for (uint8_t i = 0; i < 6; i++) {
    float out_t1, out_t2, out_t3;
    solve_ik(NEST_X[i], OUT_Y, 90.0f, false, &out_t1, &out_t2, &out_t3);

    // Pick part at Input i (arm is already positioned at Input i)
    gripper_close();

    // Fold J2 at theta1_in (stays in y < 0 half-plane, well clear of column)
    move_joint_blocking(1, TRANSIT_THETA2_DEG);

    // Swing J1 to safe output angle (>= 65 deg) while rotating J3 to theta3_out
    float t1_safe_out = (out_t1 < SAFE_OUT_THETA1_MIN_DEG) ? SAFE_OUT_THETA1_MIN_DEG : out_t1;
    move_j1_j3_blocking(t1_safe_out, out_t3);

    // Unfold J2 to theta2_out while J1 >= 65 deg (x_wrist <= 348 mm, y_wrist >= 23 mm)
    move_joint_blocking(1, out_t2);

    // Approach final Output i theta1 if theta1_out < 65 deg
    if (out_t1 < SAFE_OUT_THETA1_MIN_DEG) {
      move_joint_blocking(0, out_t1);
    }

    // Place part at Output i
    gripper_open();

    // Return to Input i+1 if more parts remain
    if (i < 5) {
      float next_t1, next_t2, next_t3;
      solve_ik(NEST_X[i + 1], IN_Y, 0.0f, true, &next_t1, &next_t2, &next_t3);

      if (out_t1 < SAFE_OUT_THETA1_MIN_DEG) {
        move_joint_blocking(0, SAFE_OUT_THETA1_MIN_DEG);
      }

      // Fold J2 safely while J1 >= 65 deg
      move_joint_blocking(1, TRANSIT_THETA2_DEG);

      // Swing J1 to next Input theta1 while rotating J3 to next Input theta3
      move_j1_j3_blocking(next_t1, next_t3);

      // Unfold J2 to next Input theta2
      move_joint_blocking(1, next_t2);
    }
  }

  Serial.println(F("DONE"));
}

// ---------------- Arduino Entrypoints ----------------
void setup() {
  pinMode(GRIPPER_PIN, OUTPUT);
  digitalWrite(GRIPPER_PIN, LOW);

  for (uint8_t j = 0; j < 3; j++) {
    pinMode(STEP_PINS[j], OUTPUT);
    digitalWrite(STEP_PINS[j], LOW);
    pinMode(DIR_PINS[j], OUTPUT);
    digitalWrite(DIR_PINS[j], LOW);
    pinMode(ENDSTOP_PINS[j], INPUT_PULLUP);

    step_port[j] = portOutputRegister(digitalPinToPort(STEP_PINS[j]));
    step_bit[j]  = digitalPinToBitMask(STEP_PINS[j]);
    dir_port[j]  = portOutputRegister(digitalPinToPort(DIR_PINS[j]));
    dir_bit[j]   = digitalPinToBitMask(DIR_PINS[j]);
    end_in[j]    = portInputRegister(digitalPinToPort(ENDSTOP_PINS[j]));
    end_bit[j]   = digitalPinToBitMask(ENDSTOP_PINS[j]);

    double sps2 = (double)A_MAX_DEG_S2[j] * (double)STEPS_PER_DEG[j];
    stop_k[j] = (uint16_t)lround((256.0 * 524288.0) / (2.0 * sps2));
    // Velocity increment per 1 ms (1 kHz)
    dv_q24[j] = sps_to_q24((float)(sps2 * 0.001));
    if (dv_q24[j] < 1) dv_q24[j] = 1;
    v_min_q24[j] = sps_to_q24(V_FINAL_DEG_S * STEPS_PER_DEG[j]);
  }

  // Configure Timer1 for 25 kHz CTC interrupt (16 MHz / 640 = 25000 Hz)
  noInterrupts();
  TCCR1A = 0;
  TCCR1B = 0;
  TCNT1  = 0;
  OCR1A  = 639;
  TCCR1B = (1 << WGM12) | (1 << CS10); // CTC mode, prescaler = 1
  TIMSK1 = (1 << OCIE1A);
  interrupts();

  Serial.begin(115200);
  Serial.println(F("READY"));
}

void loop() {
  static uint8_t match_idx = 0;
  static bool completed = false;

  while (Serial.available() > 0) {
    char c = (char)Serial.read();
    if (completed) continue;

    if (c == 'R') {
      match_idx = 1;
    } else if (c == 'U' && match_idx == 1) {
      match_idx = 2;
    } else if (c == 'N' && match_idx == 2) {
      match_idx = 0;
      run_pick_and_place();
      completed = true;
    } else if (c != '\r' && c != '\n' && c != ' ') {
      match_idx = 0;
    }
  }
}
