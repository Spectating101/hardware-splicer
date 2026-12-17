#include <EEPROM.h>
#include <math.h>
#include <stdlib.h>
#include <string.h>

// Hardware Splicer Station 3: Electronics Reflow & Automated Test Bench (ATmega2560)
static const int PIN_HEATER = 22;
static const int PIN_DUT = 23;
static const int PIN_LOAD = 24;
static const int PIN_COOL = 25;
static const int PIN_ALARM = 26;
static const int PIN_SAFE_OK = 27;

static const int PIN_TEMP = A0;
static const int PIN_DUT_I = A1;
static const int PIN_DUT_V = A2;

static const uint32_t CFG_MAGIC = 0x48535433UL;
static const unsigned long WATCHDOG_MS = 12000UL;
static const unsigned long SOAK_MS = 3000UL;
static const float PEAK_TEMP_C = 235.0f;
static const float MAX_SAFE_TEMP_C = 265.0f;

enum BenchMode { MODE_REFLOW = 0, MODE_TEST = 1 };
enum ReflowStage { STAGE_IDLE = 0, STAGE_HEAT = 1, STAGE_SOAK = 2, STAGE_COOL = 3 };

struct StoredCfg {
  uint32_t magic;
  float dut_limit_a;
  uint32_t check;
};

static BenchMode mode = MODE_TEST;
static ReflowStage reflow_stage = STAGE_IDLE;
static bool heater_on = false;
static bool dut_on = false;
static bool load_on = false;
static bool cool_on = false;
static float dut_limit_a = 2.2f;

static bool estop_fault = false;
static bool thermal_fault = false;
static bool oc_fault = false;
static bool watchdog_fault = false;

static unsigned long last_ping_ms = 0;
static unsigned long soak_start_ms = 0;
static unsigned long heat_check_start_ms = 0;
static float heat_check_start_temp = 0.0f;
static bool heat_check_armed = false;

static int safe_low_cnt = 0;
static int bad_temp_cnt = 0;
static int oc_cnt = 0;

static char rx_buf[64];
static uint8_t rx_len = 0;

static uint32_t calc_check(const StoredCfg &c) {
  const uint8_t *p = (const uint8_t *)&c.dut_limit_a;
  uint32_t h = c.magic ^ 0x9C47120BUL;
  for (size_t i = 0; i < sizeof(c.dut_limit_a); ++i) {
    h = (h * 33U) ^ p[i];
  }
  return h;
}

static void save_cfg() {
  StoredCfg c;
  c.magic = CFG_MAGIC;
  c.dut_limit_a = dut_limit_a;
  c.check = calc_check(c);
  EEPROM.put(0, c);
}

static void load_cfg() {
  StoredCfg c;
  EEPROM.get(0, c);
  if (c.magic == CFG_MAGIC && c.check == calc_check(c)) {
    if (c.dut_limit_a >= 0.5f && c.dut_limit_a <= 3.0f) {
      dut_limit_a = c.dut_limit_a;
    }
  }
}

static bool any_fault() {
  return estop_fault || thermal_fault || oc_fault || watchdog_fault;
}

static void drop_active_outputs(bool force_cool) {
  heater_on = false;
  dut_on = false;
  load_on = false;
  if (reflow_stage == STAGE_HEAT || reflow_stage == STAGE_SOAK) {
    reflow_stage = force_cool ? STAGE_COOL : STAGE_IDLE;
  }
  heat_check_armed = false;
  if (force_cool) cool_on = true;
}

static void write_outputs() {
  if (mode == MODE_REFLOW) {
    dut_on = false;
    load_on = false;
  } else {
    heater_on = false;
    reflow_stage = STAGE_IDLE;
  }
  digitalWrite(PIN_HEATER, heater_on ? HIGH : LOW);
  digitalWrite(PIN_DUT, dut_on ? HIGH : LOW);
  digitalWrite(PIN_LOAD, load_on ? HIGH : LOW);
  digitalWrite(PIN_COOL, cool_on ? HIGH : LOW);
  digitalWrite(PIN_ALARM, any_fault() ? HIGH : LOW);
}

static void handle_cmd(char *line, float temp_c, float dut_a, float dut_v, bool temp_valid, bool safe_ok) {
  while (*line == ' ' || *line == '\t') line++;
  if (!*line) return;

  if (strcmp(line, "PING") == 0) {
    last_ping_ms = millis();
    Serial.println("PONG");
    return;
  }

  if (strcmp(line, "STATUS") == 0) {
    Serial.print("MODE=");
    Serial.print(mode == MODE_REFLOW ? "REFLOW" : "TEST");
    Serial.print(" T=");
    if (temp_valid) Serial.print(temp_c, 1);
    else Serial.print("ERR");
    Serial.print(" V=");
    Serial.print(dut_v, 2);
    Serial.print(" I=");
    Serial.print(dut_a, 2);
    Serial.print(" H=");
    Serial.print(heater_on ? 1 : 0);
    Serial.print(" D=");
    Serial.print(dut_on ? 1 : 0);
    Serial.print(" SAFE=");
    Serial.println(safe_ok ? 1 : 0);
    return;
  }

  if (strcmp(line, "MODE REFLOW") == 0) {
    drop_active_outputs(false);
    mode = MODE_REFLOW;
    cool_on = false;
    last_ping_ms = millis();
    write_outputs();
    Serial.println("OK MODE REFLOW");
    return;
  }

  if (strcmp(line, "MODE TEST") == 0) {
    drop_active_outputs(false);
    mode = MODE_TEST;
    cool_on = false;
    last_ping_ms = millis();
    write_outputs();
    Serial.println("OK MODE TEST");
    return;
  }

  if (strcmp(line, "REFLOW START") == 0) {
    if (mode != MODE_REFLOW) {
      Serial.println("ERR MODE");
      return;
    }
    if (!safe_ok || any_fault() || !temp_valid) {
      Serial.println("ERR FAULT");
      return;
    }
    reflow_stage = STAGE_HEAT;
    heater_on = true;
    cool_on = false;
    heat_check_armed = false;
    last_ping_ms = millis();
    write_outputs();
    Serial.println("OK REFLOW START");
    return;
  }

  if (strcmp(line, "REFLOW STOP") == 0) {
    drop_active_outputs(true);
    write_outputs();
    Serial.println("OK REFLOW STOP");
    return;
  }

  if (strncmp(line, "DUT ", 4) == 0) {
    int on = atoi(line + 4);
    if (mode != MODE_TEST && on != 0) {
      Serial.println("ERR MODE");
      return;
    }
    if (on != 0 && (!safe_ok || any_fault())) {
      Serial.println("ERR FAULT");
      return;
    }
    dut_on = (on != 0);
    if (!dut_on) load_on = false;
    last_ping_ms = millis();
    write_outputs();
    Serial.print("OK DUT ");
    Serial.println(dut_on ? 1 : 0);
    return;
  }

  if (strncmp(line, "LOAD ", 5) == 0) {
    int on = atoi(line + 5);
    if (mode != MODE_TEST && on != 0) {
      Serial.println("ERR MODE");
      return;
    }
    if (on != 0 && (!safe_ok || any_fault() || !dut_on)) {
      Serial.println("ERR FAULT");
      return;
    }
    load_on = (on != 0);
    last_ping_ms = millis();
    write_outputs();
    Serial.print("OK LOAD ");
    Serial.println(load_on ? 1 : 0);
    return;
  }

  if (strcmp(line, "GRADE") == 0) {
    if (mode == MODE_TEST && dut_on && !any_fault() && dut_v >= 10.5f && dut_v <= 13.5f && dut_a <= dut_limit_a) {
      Serial.print("RESULT PASS V=");
      Serial.print(dut_v, 2);
      Serial.print(" I=");
      Serial.println(dut_a, 2);
    } else {
      Serial.print("RESULT FAIL V=");
      Serial.print(dut_v, 2);
      Serial.print(" I=");
      Serial.println(dut_a, 2);
    }
    return;
  }

  if (strncmp(line, "LIMIT DUT ", 10) == 0) {
    float amp = (float)atof(line + 10);
    if (amp < 0.5f || amp > 3.0f) {
      Serial.println("ERR RANGE");
      return;
    }
    dut_limit_a = amp;
    save_cfg();
    Serial.print("OK LIMIT DUT ");
    Serial.println(dut_limit_a, 2);
    return;
  }

  if (strcmp(line, "RESET") == 0) {
    if (!safe_ok || !temp_valid || temp_c >= 80.0f || dut_a > dut_limit_a) {
      Serial.println("ERR CANNOT_RESET");
      return;
    }
    estop_fault = false;
    thermal_fault = false;
    oc_fault = false;
    watchdog_fault = false;
    reflow_stage = STAGE_IDLE;
    cool_on = (temp_c >= 60.0f);
    oc_cnt = 0;
    bad_temp_cnt = 0;
    last_ping_ms = millis();
    write_outputs();
    Serial.println("OK RESET");
    return;
  }

  Serial.println("ERR UNKNOWN");
}

void setup() {
  pinMode(PIN_HEATER, OUTPUT);
  pinMode(PIN_DUT, OUTPUT);
  pinMode(PIN_LOAD, OUTPUT);
  pinMode(PIN_COOL, OUTPUT);
  pinMode(PIN_ALARM, OUTPUT);
  pinMode(PIN_SAFE_OK, INPUT);
  analogReference(DEFAULT);

  load_cfg();
  drop_active_outputs(false);
  cool_on = false;
  reflow_stage = STAGE_IDLE;
  last_ping_ms = millis();
  write_outputs();
  Serial.begin(115200);
}

void loop() {
  unsigned long now = millis();
  float v_temp = analogRead(PIN_TEMP) * (5.0f / 1023.0f);
  bool temp_valid = v_temp >= 0.25f;
  float temp_c = temp_valid ? ((v_temp - 0.5f) / 0.015f) : 299.0f;
  float dut_a = analogRead(PIN_DUT_I) * (5.0f / 1023.0f);
  float dut_v = (analogRead(PIN_DUT_V) * (5.0f / 1023.0f)) * 4.0f;
  bool safe_ok = (digitalRead(PIN_SAFE_OK) == HIGH);

  // Hardwired safety interlock (3-scan cold-boot debounce)
  if (!safe_ok) {
    if (safe_low_cnt < 10) safe_low_cnt++;
    if (safe_low_cnt >= 3) {
      estop_fault = true;
      drop_active_outputs(false);
      cool_on = false;
    }
  } else {
    safe_low_cnt = 0;
  }

  // Open thermocouple or extreme chamber over-temperature trip
  if (!temp_valid) {
    if (bad_temp_cnt < 10) bad_temp_cnt++;
    if (bad_temp_cnt >= 3) {
      thermal_fault = true;
      drop_active_outputs(true);
    }
  } else {
    bad_temp_cnt = 0;
    if (temp_c >= MAX_SAFE_TEMP_C) {
      thermal_fault = true;
      drop_active_outputs(true);
    }
  }

  // Reflow oven closed-loop ramp, soak, cooldown, and sliding runaway check
  if (mode == MODE_REFLOW && safe_ok && !any_fault() && temp_valid) {
    if (reflow_stage == STAGE_HEAT) {
      heater_on = (temp_c < PEAK_TEMP_C - 2.0f);
      if (temp_c >= PEAK_TEMP_C - 5.0f) {
        reflow_stage = STAGE_SOAK;
        soak_start_ms = now;
        heat_check_armed = false;
      } else if (heater_on && temp_c < PEAK_TEMP_C - 15.0f) {
        if (!heat_check_armed) {
          heat_check_armed = true;
          heat_check_start_ms = now;
          heat_check_start_temp = temp_c;
        } else if (now - heat_check_start_ms > 8000UL) {
          if ((temp_c - heat_check_start_temp) < 4.0f) {
            thermal_fault = true;
            drop_active_outputs(true);
          } else {
            heat_check_start_ms = now;
            heat_check_start_temp = temp_c;
          }
        }
      }
    } else if (reflow_stage == STAGE_SOAK) {
      heater_on = (temp_c < PEAK_TEMP_C - 3.0f);
      if (now - soak_start_ms >= SOAK_MS) {
        heater_on = false;
        reflow_stage = STAGE_COOL;
        cool_on = true;
      }
    } else if (reflow_stage == STAGE_COOL) {
      heater_on = false;
      cool_on = (temp_c >= 60.0f);
      if (temp_c < 60.0f) reflow_stage = STAGE_IDLE;
    } else {
      heater_on = false;
    }
  } else {
    heater_on = false;
    heat_check_armed = false;
  }

  // Salvage / PCB DUT overcurrent trip (TEST mode only)
  if (mode == MODE_TEST && dut_on && dut_a > dut_limit_a) {
    oc_cnt++;
    if (oc_cnt >= 2) {
      oc_fault = true;
      drop_active_outputs(false);
    }
  } else {
    oc_cnt = 0;
  }

  // Host watchdog: drop heater, DUT power, and electronic load if host freezes > 12 s
  if ((heater_on || dut_on || load_on) && (now - last_ping_ms > WATCHDOG_MS)) {
    watchdog_fault = true;
    drop_active_outputs(true);
  }

  while (Serial.available() > 0) {
    char ch = (char)Serial.read();
    if (ch == '\r') continue;
    if (ch == '\n') {
      rx_buf[rx_len] = '\0';
      handle_cmd(rx_buf, temp_c, dut_a, dut_v, temp_valid, safe_ok);
      rx_len = 0;
    } else if (rx_len + 1 < sizeof(rx_buf)) {
      rx_buf[rx_len++] = ch;
    }
  }

  write_outputs();
  delay(40);
}
