/*
 * Horizontal 3-Axis SCARA Pick-and-Place Controller
 * Target: Arduino Mega 2560 (fqbn: arduino:avr:mega)
 *
 * Moves 6 blocks (50 x 30 x 20 mm, 0.8 kg) from input nests at y = -230 mm
 * (heading 0 deg) to output nests at y = +230 mm (heading 90 deg) for
 * x = 200, 250, 300, 350, 400, 450 mm while avoiding column at (430, 0) r = 40 mm.
 *
 * Mechanics:
 *   L1 = 280 mm, L2 = 240 mm, L3 = 50 mm
 *   200 steps/rev, 8 microsteps, 50:1 Harmonic Drive -> 80,000 steps/rev = 2000/9 steps/deg
 *   Endstops trip 5 deg above min_deg (active LOW with INPUT_PULLUP).
 */

#include <Arduino.h>
#include <math.h>
#include <stdint.h>
#include <string.h>

// ---------------- Pin Mapping (Arduino Mega 2560) ----------------
// STEP pins 22, 24, 26 map to PORTA bits PA0, PA2, PA4.
static const uint8_t STEP_PINS[3] = {22, 24, 26};
static const uint8_t DIR_PINS[3]  = {23, 25, 27};
static const uint8_t HOME_PINS[3] = {30, 31, 32};
static const uint8_t GRIPPER_PIN  = 28; // HIGH = close, LOW = open

// ---------------- Kinematics & Joint Limits ----------------
static const float L1_MM = 280.0f;
static const float L2_MM = 240.0f;
static const float L3_MM = 50.0f;

static const float MIN_DEG[3]  = {-110.0f, -145.0f, -20.0f};
static const float MAX_DEG[3]  = { 115.0f,  110.0f, 140.0f};
static const float HOME_DEG[3] = {-105.0f, -140.0f, -15.0f}; // min_deg + 5.0 deg

static const float STEPS_PER_DEG = 80000.0f / 360.0f; // 222.222222...

// Safe folded transit poses (theta2 <= -132 deg keeps wrist radius <= 215 mm, clear of column)
static const float TRANSIT_SOUTH[3] = {15.0f, -132.0f, 100.0f};
static const float TRANSIT_NORTH[3] = {68.0f, -132.0f, 100.0f};

// ---------------- 40 kHz Timer1 DDS Motion Engine ----------------
// 16,000,000 / 400 = 40,000.0 Hz exact (25.0 us tick, 400 cycles/tick)
static const uint16_t TIMER1_OCR = 399;
static const float F_TICK_HZ = 16000000.0f / (float)(TIMER1_OCR + 1);
static const uint8_t RAMP_DIV_TICKS = 8; // 0.20 ms per velocity ramp update (5 kHz)
static const float RAMP_DT_S = (float)RAMP_DIV_TICKS / F_TICK_HZ;

// Phase increment per step/s = 2^32 / F_TICK_HZ = 107374.1824
// At 45.0 deg/s = 10,000 steps/s, dds_vel = 2^30 exact (4 ticks/step, zero phase jitter).
static const float VEL_SCALE = 4294967296.0f / F_TICK_HZ;

// Motion command limits (well below machine.json max_deg_s & accel_deg_s2)
// At 60.0 deg/s = 13,333.3 steps/s, dds_vel = 2^32 / 3 (3 ticks/step at 40 kHz).
static const float MOVE_VEL_J1_DEG_S   = 60.0f;  // max_deg_s = 70.0
static const float MOVE_VEL_J23_DEG_S  = 60.0f;  // max_deg_s = 70.0
static const float MOVE_ACC_J1_DEG_S2  = 90.0f;  // accel_deg_s2 = 220.0
static const float MOVE_ACC_J23_DEG_S2 = 110.0f; // accel_deg_s2 = 280.0

static const float HOME_SEEK_DEG_S     = 30.0f;  // decel dist = 30^2/(2*120) = 3.75 deg < 5.0 deg
static const float HOME_BACKOFF_DEG_S  = 6.0f;   // decel dist = 0.15 deg -> ~0.28 s latch
static const float HOME_LATCH_DEG_S    = 0.50f;  // immediate stop from creep
static const float HOME_ACC_J1_DEG_S2  = 120.0f;
static const float HOME_ACC_J23_DEG_S2 = 140.0f;

static const float MIN_CREEP_DEG_S     = 0.30f;  // 66.7 steps/s

static const uint16_t GRIPPER_SETTLE_MS = 260;   // > 250 ms required before & after

enum MotionMode : uint8_t {
  MODE_IDLE = 0,
  MODE_MOVE = 1,
  MODE_HOME_SEEK = 2,
  MODE_HOME_BACKOFF = 3,
  MODE_HOME_LATCH = 4,
  MODE_HOME_DECEL = 5
};

// Direct port registers cached at startup
static volatile uint8_t *dir_port[3];
static uint8_t dir_mask[3];
static uint8_t step_mask[3];
static volatile uint8_t *home_in_reg[3];
static uint8_t home_mask[3];

// Position tracked outside ISR (Bresenham guarantees exact target_steps on completion)
static int32_t current_steps[3] = {0, 0, 0};

// Volatile ISR control state
static volatile bool motion_active = false;
static volatile uint8_t motion_mode = MODE_IDLE;
static volatile uint8_t home_axis = 0;
static volatile uint8_t home_step_bit = 0;

// Non-volatile ISR working copies (written only while motion_active == false)
static int32_t isr_delta0 = 0, isr_delta1 = 0, isr_delta2 = 0;
static int32_t isr_bres0 = 0, isr_bres1 = 0, isr_bres2 = 0;
static int32_t isr_m_total = 0;
static uint32_t master_rem = 0;
static uint32_t ramp_steps = 0;
static bool decel_started = false;

static uint32_t dds_phase = 0;
static uint32_t dds_vel = 0;
static uint32_t dds_vel_max = 0;
static uint32_t dds_vel_min = 0;
static uint32_t dds_acc_ramp = 0;
static uint8_t ramp_div = 0;

static inline uint32_t deg_s_to_dds(float deg_s) {
  float steps_s = deg_s * STEPS_PER_DEG;
  if (steps_s < 1.0f) steps_s = 1.0f;
  return (uint32_t)(steps_s * VEL_SCALE + 0.5f);
}

static inline uint32_t deg_s2_to_dds_per_ramp(float deg_s2) {
  float steps_s_per_ramp = (deg_s2 * STEPS_PER_DEG) * RAMP_DT_S;
  if (steps_s_per_ramp < 0.02f) steps_s_per_ramp = 0.02f;
  return (uint32_t)(steps_s_per_ramp * VEL_SCALE + 0.5f);
}

static inline int32_t deg_to_steps(float deg) {
  return (int32_t)lroundf(deg * STEPS_PER_DEG);
}

static inline void set_dir_pin(uint8_t j, int8_t dir) {
  if (dir > 0) {
    *dir_port[j] |= dir_mask[j];
  } else {
    *dir_port[j] &= (uint8_t)(~dir_mask[j]);
  }
}

static inline bool read_home_active(uint8_t j) {
  return ((*home_in_reg[j] & home_mask[j]) == 0);
}

ISR(TIMER1_COMPA_vect) {
  if (!motion_active) {
    return;
  }

  // Smooth 0.20 ms velocity ramp tick
  if (++ramp_div >= RAMP_DIV_TICKS) {
    ramp_div = 0;

    if (motion_mode == MODE_MOVE) {
      if (decel_started) {
        if (dds_vel > dds_vel_min + dds_acc_ramp) {
          dds_vel -= dds_acc_ramp;
        } else {
          dds_vel = dds_vel_min;
        }
      } else if (dds_vel < dds_vel_max) {
        uint32_t nxt = dds_vel + dds_acc_ramp;
        dds_vel = (nxt > dds_vel_max) ? dds_vel_max : nxt;
      }
    } else if (motion_mode == MODE_HOME_SEEK || motion_mode == MODE_HOME_BACKOFF) {
      if (dds_vel < dds_vel_max) {
        uint32_t nxt = dds_vel + dds_acc_ramp;
        dds_vel = (nxt > dds_vel_max) ? dds_vel_max : nxt;
      }
    } else if (motion_mode == MODE_HOME_DECEL) {
      if (dds_vel > dds_vel_min + dds_acc_ramp) {
        dds_vel -= dds_acc_ramp;
      } else {
        dds_vel = 0;
        motion_active = false;
        motion_mode = MODE_IDLE;
        return;
      }
    }
  }

  // Check endstop transitions before issuing next step in homing modes
  if (motion_mode == MODE_HOME_SEEK) {
    if (read_home_active(home_axis)) {
      motion_mode = MODE_HOME_DECEL;
    }
  } else if (motion_mode == MODE_HOME_BACKOFF) {
    if (!read_home_active(home_axis)) {
      motion_mode = MODE_HOME_DECEL;
    }
  } else if (motion_mode == MODE_HOME_LATCH) {
    if (read_home_active(home_axis)) {
      motion_active = false;
      motion_mode = MODE_IDLE;
      return;
    }
  }

  // Advance DDS phase accumulator
  uint32_t prev = dds_phase;
  dds_phase += dds_vel;
  if (dds_phase < prev) {
    if (motion_mode == MODE_MOVE) {
      uint8_t mask = 0;
      if (isr_delta0 > 0) {
        isr_bres0 += isr_delta0;
        if (isr_bres0 >= 0) {
          isr_bres0 -= isr_m_total;
          mask |= _BV(0); // Pin 22 (PA0)
        }
      }
      if (isr_delta1 > 0) {
        isr_bres1 += isr_delta1;
        if (isr_bres1 >= 0) {
          isr_bres1 -= isr_m_total;
          mask |= _BV(2); // Pin 24 (PA2)
        }
      }
      if (isr_delta2 > 0) {
        isr_bres2 += isr_delta2;
        if (isr_bres2 >= 0) {
          isr_bres2 -= isr_m_total;
          mask |= _BV(4); // Pin 26 (PA4)
        }
      }

      PORTA |= mask;
      __builtin_avr_delay_cycles(32); // 2 us pulse width
      PORTA &= (uint8_t)(~mask);

      if (!decel_started && dds_vel < dds_vel_max) {
        ramp_steps++;
      }
      if (master_rem > 0) {
        master_rem--;
      }
      if (!decel_started && (master_rem <= ramp_steps + 3)) {
        decel_started = true;
      }
      if (master_rem == 0) {
        motion_active = false;
        motion_mode = MODE_IDLE;
      }
    } else {
      uint8_t hbit = home_step_bit;
      PORTA |= hbit;
      __builtin_avr_delay_cycles(32); // 2 us pulse width
      PORTA &= (uint8_t)(~hbit);
    }
  }
}

static void wait_motion_done(void) {
  while (motion_active) {
    // Poll atomic 1-byte flag without disabling interrupts to avoid Timer1 jitter
  }
}

static void run_home_phase(uint8_t axis, uint8_t mode, int8_t dir, float max_deg_s, float acc_deg_s2) {
  set_dir_pin(axis, dir);
  delayMicroseconds(25);

  cli();
  home_axis = axis;
  home_step_bit = step_mask[axis];
  dds_phase = 0;
  ramp_div = 0;
  dds_vel_min = deg_s_to_dds(MIN_CREEP_DEG_S);
  dds_vel_max = deg_s_to_dds(max_deg_s);
  dds_acc_ramp = deg_s2_to_dds_per_ramp(acc_deg_s2);
  dds_vel = (mode == MODE_HOME_LATCH) ? deg_s_to_dds(HOME_LATCH_DEG_S) : dds_vel_min;
  motion_mode = mode;
  motion_active = true;
  sei();

  wait_motion_done();
}

static void home_joint(uint8_t axis) {
  float home_acc = (axis == 0) ? HOME_ACC_J1_DEG_S2 : HOME_ACC_J23_DEG_S2;

  // 1. If not already on switch, seek negative until switch trips (then decel smoothly)
  if (!read_home_active(axis)) {
    run_home_phase(axis, MODE_HOME_SEEK, -1, HOME_SEEK_DEG_S, home_acc);
  }

  // 2. Back off positive until switch clears (then decel smoothly)
  if (read_home_active(axis)) {
    run_home_phase(axis, MODE_HOME_BACKOFF, +1, HOME_BACKOFF_DEG_S, home_acc);
  }

  // 3. Slow precision latch negative until switch trips at min_deg + 5.0 deg
  if (!read_home_active(axis)) {
    run_home_phase(axis, MODE_HOME_LATCH, -1, HOME_LATCH_DEG_S, home_acc);
  }

  current_steps[axis] = deg_to_steps(HOME_DEG[axis]);
}

static void move_to_deg(float t1_deg, float t2_deg, float t3_deg) {
  float targets[3] = {t1_deg, t2_deg, t3_deg};

  // Clamp strictly inside configured joint limits
  for (uint8_t j = 0; j < 3; j++) {
    if (targets[j] < MIN_DEG[j]) targets[j] = MIN_DEG[j];
    if (targets[j] > MAX_DEG[j]) targets[j] = MAX_DEG[j];
  }

  int32_t target_steps[3];
  uint32_t deltas[3];
  uint32_t max_d = 0;
  for (uint8_t j = 0; j < 3; j++) {
    target_steps[j] = deg_to_steps(targets[j]);
    int32_t diff = target_steps[j] - current_steps[j];
    if (diff >= 0) {
      set_dir_pin(j, 1);
      deltas[j] = (uint32_t)diff;
    } else {
      set_dir_pin(j, -1);
      deltas[j] = (uint32_t)(-diff);
    }
    if (deltas[j] > max_d) {
      max_d = deltas[j];
    }
  }

  if (max_d == 0) {
    return;
  }

  // Master speed & accel scaled so NO axis exceeds its safe speed or acceleration
  float master_vel_deg_s = 1000.0f;
  float master_acc_deg_s2 = 1000.0f;
  for (uint8_t j = 0; j < 3; j++) {
    if (deltas[j] == 0) continue;
    float frac = (float)deltas[j] / (float)max_d;
    float v_lim = (j == 0 ? MOVE_VEL_J1_DEG_S : MOVE_VEL_J23_DEG_S) / frac;
    float a_lim = (j == 0 ? MOVE_ACC_J1_DEG_S2 : MOVE_ACC_J23_DEG_S2) / frac;
    if (v_lim < master_vel_deg_s) master_vel_deg_s = v_lim;
    if (a_lim < master_acc_deg_s2) master_acc_deg_s2 = a_lim;
  }

  delayMicroseconds(25); // ensure DIR setup time before first STEP edge

  int32_t init_err = -(int32_t)(max_d / 2);

  cli();
  isr_delta0 = (int32_t)deltas[0];
  isr_delta1 = (int32_t)deltas[1];
  isr_delta2 = (int32_t)deltas[2];
  isr_bres0 = init_err;
  isr_bres1 = init_err;
  isr_bres2 = init_err;
  isr_m_total = (int32_t)max_d;

  master_rem = max_d;
  ramp_steps = 0;
  decel_started = false;
  dds_phase = 0;
  ramp_div = 0;
  dds_vel_min = deg_s_to_dds(MIN_CREEP_DEG_S);
  dds_vel_max = deg_s_to_dds(master_vel_deg_s);
  if (dds_vel_max < dds_vel_min) dds_vel_max = dds_vel_min;
  dds_acc_ramp = deg_s2_to_dds_per_ramp(master_acc_deg_s2);
  dds_vel = dds_vel_min;

  motion_mode = MODE_MOVE;
  motion_active = true;
  sei();

  wait_motion_done();

  for (uint8_t j = 0; j < 3; j++) {
    current_steps[j] = target_steps[j];
  }
}

static float wrap_deg(float deg) {
  while (deg > 180.0f) deg -= 360.0f;
  while (deg < -180.0f) deg += 360.0f;
  return deg;
}

static void solve_ik(float x_mm, float y_mm, float phi_deg, float &t1_deg, float &t2_deg, float &t3_deg) {
  const float rad2deg = 180.0f / (float)M_PI;
  const float deg2rad = (float)M_PI / 180.0f;

  float phi = phi_deg * deg2rad;
  float xw = x_mm - L3_MM * cosf(phi);
  float yw = y_mm - L3_MM * sinf(phi);

  float r2 = xw * xw + yw * yw;
  float r = sqrtf(r2);
  float alpha = atan2f(yw, xw);

  float cos_t2 = (r2 - L1_MM * L1_MM - L2_MM * L2_MM) / (2.0f * L1_MM * L2_MM);
  if (cos_t2 > 1.0f) cos_t2 = 1.0f;
  if (cos_t2 < -1.0f) cos_t2 = -1.0f;
  float t2 = -acosf(cos_t2); // Elbow-up branch (theta2 < 0)

  float cos_beta = (r2 + L1_MM * L1_MM - L2_MM * L2_MM) / (2.0f * L1_MM * r);
  if (cos_beta > 1.0f) cos_beta = 1.0f;
  if (cos_beta < -1.0f) cos_beta = -1.0f;
  float beta = acosf(cos_beta);

  float t1 = alpha + beta;
  float t3 = phi - (t1 + t2);

  t1_deg = wrap_deg(t1 * rad2deg);
  t2_deg = wrap_deg(t2 * rad2deg);
  t3_deg = wrap_deg(t3 * rad2deg);
}

static void set_gripper(bool close) {
  delay(GRIPPER_SETTLE_MS);
  digitalWrite(GRIPPER_PIN, close ? HIGH : LOW);
  delay(GRIPPER_SETTLE_MS);
}

static void move_carry_transit(uint8_t nest_idx) {
  switch (nest_idx) {
    case 0:
      move_to_deg(45.0f, -135.0f, 118.0f);
      break;
    case 1:
      move_to_deg(42.0f, -132.0f, 115.0f);
      break;
    case 2:
      move_to_deg(55.0f, -132.0f, 110.0f);
      break;
    case 3:
      move_to_deg(58.0f, -132.0f, 100.0f);
      break;
    case 4:
      move_to_deg(65.0f, -132.0f, 100.0f);
      break;
    default:
      move_to_deg(TRANSIT_SOUTH[0], TRANSIT_SOUTH[1], TRANSIT_SOUTH[2]);
      move_to_deg(TRANSIT_NORTH[0], TRANSIT_NORTH[1], TRANSIT_NORTH[2]);
      break;
  }
}

static void move_return_transit(uint8_t next_nest_idx) {
  switch (next_nest_idx) {
    case 1:
      move_to_deg(42.0f, -132.0f, 115.0f);
      break;
    case 2:
      move_to_deg(55.0f, -132.0f, 110.0f);
      break;
    case 3:
      move_to_deg(58.0f, -132.0f, 100.0f);
      break;
    default:
      move_to_deg(TRANSIT_NORTH[0], TRANSIT_NORTH[1], TRANSIT_NORTH[2]);
      move_to_deg(TRANSIT_SOUTH[0], TRANSIT_SOUTH[1], TRANSIT_SOUTH[2]);
      break;
  }
}

static void run_pick_and_place_cycle(void) {
  // Ensure gripper starts open
  digitalWrite(GRIPPER_PIN, LOW);

  // Home J2 first (folds arm inward), then J3, then J1 -> completely clears (430, 0)
  home_joint(1);
  home_joint(2);
  home_joint(0);

  for (uint8_t i = 0; i < 6; i++) {
    float x_nest = 200.0f + 50.0f * (float)i;
    float t1, t2, t3;

    // 1. Return to input nest i via folded inner-corridor transit (direct from Home for i == 0)
    if (i > 0) {
      move_return_transit(i);
    }
    solve_ik(x_nest, -230.0f, 0.0f, t1, t2, t3);
    move_to_deg(t1, t2, t3);
    set_gripper(true);

    // 2. Swing across inner corridor via folded transit to output nest i and place
    move_carry_transit(i);
    solve_ik(x_nest, 230.0f, 90.0f, t1, t2, t3);
    move_to_deg(t1, t2, t3);
    set_gripper(false);
  }
}

void setup() {
  Serial.begin(115200);

  pinMode(GRIPPER_PIN, OUTPUT);
  digitalWrite(GRIPPER_PIN, LOW);

  for (uint8_t j = 0; j < 3; j++) {
    pinMode(STEP_PINS[j], OUTPUT);
    digitalWrite(STEP_PINS[j], LOW);
    pinMode(DIR_PINS[j], OUTPUT);
    digitalWrite(DIR_PINS[j], LOW);
    pinMode(HOME_PINS[j], INPUT_PULLUP);

    step_mask[j] = digitalPinToBitMask(STEP_PINS[j]);
    dir_port[j] = portOutputRegister(digitalPinToPort(DIR_PINS[j]));
    dir_mask[j] = digitalPinToBitMask(DIR_PINS[j]);
    home_in_reg[j] = portInputRegister(digitalPinToPort(HOME_PINS[j]));
    home_mask[j] = digitalPinToBitMask(HOME_PINS[j]);
  }

  // Configure Timer1 in CTC mode at 40.0 kHz
  cli();
  TCCR1A = 0;
  TCCR1B = 0;
  TCNT1  = 0;
  OCR1A  = TIMER1_OCR;
  TCCR1B = _BV(WGM12) | _BV(CS10); // CTC, prescaler = 1
  TIMSK1 = _BV(OCIE1A);
  sei();

  Serial.println(F("READY"));
}

void loop() {
  static char cmd_buf[16];
  static uint8_t cmd_len = 0;

  while (Serial.available() > 0) {
    char c = (char)Serial.read();
    if (c == '\r' || c == '\n' || c == ' ' || c == '\t') {
      if (cmd_len > 0) {
        cmd_buf[cmd_len] = '\0';
        if (strcmp(cmd_buf, "RUN") == 0) {
          cmd_len = 0;
          run_pick_and_place_cycle();
          Serial.println(F("DONE"));
        }
        cmd_len = 0;
      }
    } else if (cmd_len < (uint8_t)(sizeof(cmd_buf) - 1)) {
      cmd_buf[cmd_len++] = c;
      cmd_buf[cmd_len] = '\0';
      if (strcmp(cmd_buf, "RUN") == 0) {
        cmd_len = 0;
        run_pick_and_place_cycle();
        Serial.println(F("DONE"));
      }
    } else {
      cmd_len = 0;
    }
  }
}
