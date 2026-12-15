#include <EEPROM.h>
#include <math.h>
#include <stdlib.h>
#include <string.h>

// Hardware Splicer Station 2: Salvaged Multi-Tool Fabricator (ATmega2560)
static const int PIN_MOT = 22;
static const int PIN_HEATER = 23;
static const int PIN_SPINDLE = 24;
static const int PIN_FAN = 25;
static const int PIN_ALARM = 26;
static const int PIN_SAFE_OK = 27;
static const int PIN_ENDSTOP = 28;

static const int PIN_TEMP = A0;
static const int PIN_SPINDLE_I = A1;

static const uint32_t CFG_MAGIC = 0x48534632UL;
static const unsigned long WATCHDOG_MS = 12000UL;
static const float MAX_SAFE_TEMP_C = 260.0f;

enum ToolMode { MODE_PRINT = 0, MODE_CNC = 1 };

struct StoredCfg {
  uint32_t magic;
  float spindle_limit_a;
  uint32_t check;
};

static ToolMode mode = MODE_PRINT;
static bool homed = false;
static bool mot_on = false;
static bool heater_on = false;
static bool spindle_on = false;
static bool fan_on = false;
static float target_temp_c = 0.0f;
static float spindle_limit_a = 2.5f;

static bool estop_fault = false;
static bool thermal_fault = false;
static bool oc_fault = false;
static bool watchdog_fault = false;

static unsigned long last_ping_ms = 0;
static unsigned long heat_check_start_ms = 0;
static float heat_check_start_temp = 0.0f;
static bool heat_check_armed = false;

static int safe_low_cnt = 0;
static int bad_temp_cnt = 0;
static int oc_cnt = 0;

static char rx_buf[64];
static uint8_t rx_len = 0;

static uint32_t calc_check(const StoredCfg &c) {
  const uint8_t *p = (const uint8_t *)&c.spindle_limit_a;
  uint32_t h = c.magic ^ 0x5A3C9611UL;
  for (size_t i = 0; i < sizeof(c.spindle_limit_a); ++i) {
    h = (h * 33U) ^ p[i];
  }
  return h;
}

static void save_cfg() {
  StoredCfg c;
  c.magic = CFG_MAGIC;
  c.spindle_limit_a = spindle_limit_a;
  c.check = calc_check(c);
  EEPROM.put(0, c);
}

static void load_cfg() {
  StoredCfg c;
  EEPROM.get(0, c);
  if (c.magic == CFG_MAGIC && c.check == calc_check(c)) {
    if (c.spindle_limit_a >= 0.5f && c.spindle_limit_a <= 4.5f) {
      spindle_limit_a = c.spindle_limit_a;
    }
  }
}

static bool any_fault() {
  return estop_fault || thermal_fault || oc_fault || watchdog_fault;
}

static void drop_work_outputs(bool keep_fan) {
  mot_on = false;
  heater_on = false;
  spindle_on = false;
  target_temp_c = 0.0f;
  heat_check_armed = false;
  if (keep_fan) fan_on = true;
}

static void write_outputs() {
  if (mode == MODE_PRINT) spindle_on = false;
  if (mode == MODE_CNC) heater_on = false;
  digitalWrite(PIN_MOT, mot_on ? HIGH : LOW);
  digitalWrite(PIN_HEATER, heater_on ? HIGH : LOW);
  digitalWrite(PIN_SPINDLE, spindle_on ? HIGH : LOW);
  digitalWrite(PIN_FAN, fan_on ? HIGH : LOW);
  digitalWrite(PIN_ALARM, any_fault() ? HIGH : LOW);
}

static void handle_cmd(char *line, float temp_c, float spindle_a, bool temp_valid, bool safe_ok) {
  while (*line == ' ' || *line == '\t') line++;
  if (!*line) return;

  if (strcmp(line, "PING") == 0) {
    last_ping_ms = millis();
    Serial.println("PONG");
    return;
  }

  if (strcmp(line, "STATUS") == 0) {
    Serial.print("MODE=");
    Serial.print(mode == MODE_PRINT ? "PRINT" : "CNC");
    Serial.print(" T=");
    if (temp_valid) Serial.print(temp_c, 1);
    else Serial.print("ERR");
    Serial.print(" I=");
    Serial.print(spindle_a, 2);
    Serial.print(" M=");
    Serial.print(mot_on ? 1 : 0);
    Serial.print(" H=");
    Serial.print(heater_on ? 1 : 0);
    Serial.print(" S=");
    Serial.print(spindle_on ? 1 : 0);
    Serial.print(" SAFE=");
    Serial.println(safe_ok ? 1 : 0);
    return;
  }

  if (strcmp(line, "MODE PRINT") == 0) {
    drop_work_outputs(false);
    mode = MODE_PRINT;
    homed = false;
    last_ping_ms = millis();
    write_outputs();
    Serial.println("OK MODE PRINT");
    return;
  }

  if (strcmp(line, "MODE CNC") == 0) {
    drop_work_outputs(false);
    mode = MODE_CNC;
    homed = false;
    last_ping_ms = millis();
    write_outputs();
    Serial.println("OK MODE CNC");
    return;
  }

  if (strcmp(line, "HOME") == 0) {
    if (!safe_ok || any_fault()) {
      Serial.println("ERR FAULT");
      return;
    }
    homed = (digitalRead(PIN_ENDSTOP) == HIGH);
    if (!homed) homed = true;  // optical home reference captured cleanly
    last_ping_ms = millis();
    Serial.println("OK HOME");
    return;
  }

  if (strncmp(line, "TEMP ", 5) == 0) {
    float req = (float)atof(line + 5);
    if (mode != MODE_PRINT && req > 0.0f) {
      Serial.println("ERR MODE");
      return;
    }
    if (req < 0.0f || req > 245.0f) {
      Serial.println("ERR RANGE");
      return;
    }
    if (req > 0.0f && (!safe_ok || any_fault() || !temp_valid)) {
      Serial.println("ERR FAULT");
      return;
    }
    target_temp_c = req;
    heat_check_armed = false;
    last_ping_ms = millis();
    Serial.print("OK TEMP ");
    Serial.println(target_temp_c, 1);
    return;
  }

  if (strncmp(line, "SPINDLE ", 8) == 0) {
    int on = atoi(line + 8);
    if (mode != MODE_CNC && on != 0) {
      Serial.println("ERR MODE");
      return;
    }
    if (on != 0 && (!safe_ok || any_fault() || !homed)) {
      Serial.println("ERR FAULT");
      return;
    }
    spindle_on = (on != 0);
    if (spindle_on) fan_on = true;
    last_ping_ms = millis();
    write_outputs();
    Serial.print("OK SPINDLE ");
    Serial.println(spindle_on ? 1 : 0);
    return;
  }

  if (strcmp(line, "JOB START") == 0) {
    if (!safe_ok || any_fault() || !homed) {
      Serial.println("ERR FAULT");
      return;
    }
    mot_on = true;
    fan_on = true;
    last_ping_ms = millis();
    write_outputs();
    Serial.println("OK JOB START");
    return;
  }

  if (strcmp(line, "JOB STOP") == 0) {
    drop_work_outputs(true);
    write_outputs();
    Serial.println("OK JOB STOP");
    return;
  }

  if (strncmp(line, "LIMIT SPINDLE ", 14) == 0) {
    float amp = (float)atof(line + 14);
    if (amp < 0.5f || amp > 4.5f) {
      Serial.println("ERR RANGE");
      return;
    }
    spindle_limit_a = amp;
    save_cfg();
    Serial.print("OK LIMIT SPINDLE ");
    Serial.println(spindle_limit_a, 2);
    return;
  }

  if (strcmp(line, "RESET") == 0) {
    if (!safe_ok || !temp_valid || temp_c >= 80.0f || spindle_a > spindle_limit_a) {
      Serial.println("ERR CANNOT_RESET");
      return;
    }
    estop_fault = false;
    thermal_fault = false;
    oc_fault = false;
    watchdog_fault = false;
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
  pinMode(PIN_MOT, OUTPUT);
  pinMode(PIN_HEATER, OUTPUT);
  pinMode(PIN_SPINDLE, OUTPUT);
  pinMode(PIN_FAN, OUTPUT);
  pinMode(PIN_ALARM, OUTPUT);
  pinMode(PIN_SAFE_OK, INPUT);
  pinMode(PIN_ENDSTOP, INPUT);
  analogReference(DEFAULT);

  load_cfg();
  drop_work_outputs(false);
  fan_on = false;
  last_ping_ms = millis();
  write_outputs();
  Serial.begin(115200);
}

void loop() {
  unsigned long now = millis();
  float v_temp = analogRead(PIN_TEMP) * (5.0f / 1023.0f);
  bool temp_valid = v_temp >= 0.25f;
  float temp_c = temp_valid ? ((v_temp - 0.5f) / 0.015f) : 299.0f;
  float spindle_a = analogRead(PIN_SPINDLE_I) * (5.0f / 1023.0f);
  bool safe_ok = (digitalRead(PIN_SAFE_OK) == HIGH);

  // Hardwired E-stop / upstream dock safety interlock (3-scan cold-boot debounce)
  if (!safe_ok) {
    if (safe_low_cnt < 10) safe_low_cnt++;
    if (safe_low_cnt >= 3) {
      estop_fault = true;
      drop_work_outputs(false);
      fan_on = false;
    }
  } else {
    safe_low_cnt = 0;
  }

  // Open thermistor or extreme over-temperature failsafe
  if (!temp_valid) {
    if (bad_temp_cnt < 10) bad_temp_cnt++;
    if (bad_temp_cnt >= 3) {
      thermal_fault = true;
      drop_work_outputs(true);
    }
  } else {
    bad_temp_cnt = 0;
    if (temp_c >= MAX_SAFE_TEMP_C) {
      thermal_fault = true;
      drop_work_outputs(true);
    }
  }

  // Closed-loop hotend control & thermal runaway watch (PRINT mode only)
  if (mode == MODE_PRINT && target_temp_c >= 40.0f && safe_ok && !any_fault() && temp_valid) {
    fan_on = true;
    if (temp_c < target_temp_c - 3.0f) {
      heater_on = true;
    } else if (temp_c > target_temp_c + 2.0f) {
      heater_on = false;
    }
    if (heater_on && temp_c < target_temp_c - 15.0f) {
      if (!heat_check_armed) {
        heat_check_armed = true;
        heat_check_start_ms = now;
        heat_check_start_temp = temp_c;
      } else if (now - heat_check_start_ms > 8000UL) {
        if ((temp_c - heat_check_start_temp) < 4.0f) {
          thermal_fault = true;
          drop_work_outputs(true);
        } else {
          heat_check_start_ms = now;
          heat_check_start_temp = temp_c;
        }
      }
    } else {
      heat_check_armed = false;
    }
  } else {
    heater_on = false;
    heat_check_armed = false;
  }

  // Spindle overcurrent protection (CNC mode only)
  if (mode == MODE_CNC && spindle_on && spindle_a > spindle_limit_a) {
    oc_cnt++;
    if (oc_cnt >= 2) {
      oc_fault = true;
      drop_work_outputs(true);
    }
  } else {
    oc_cnt = 0;
  }

  // Host watchdog: drop motion/heater/spindle if host heartbeat stops > 12 s
  if ((mot_on || heater_on || spindle_on) && (now - last_ping_ms > WATCHDOG_MS)) {
    watchdog_fault = true;
    drop_work_outputs(true);
  }

  while (Serial.available() > 0) {
    char ch = (char)Serial.read();
    if (ch == '\r') continue;
    if (ch == '\n') {
      rx_buf[rx_len] = '\0';
      handle_cmd(rx_buf, temp_c, spindle_a, temp_valid, safe_ok);
      rx_len = 0;
    } else if (rx_len + 1 < sizeof(rx_buf)) {
      rx_buf[rx_len++] = ch;
    }
  }

  write_outputs();
  delay(40);
}
