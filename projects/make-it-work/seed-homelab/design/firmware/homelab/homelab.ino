#include <EEPROM.h>
#include <math.h>
#include <stdlib.h>
#include <string.h>

// Seed Home Lab ATmega2560 Bench Controller
static const int PIN_BAY[3] = {22, 23, 24};
static const int PIN_FAN_LOW = 25;
static const int PIN_FAN_HIGH = 26;
static const int PIN_ALARM = 27;
static const int PIN_SAFE_OK = 28;

static const int PIN_TEMP = A0;
static const int PIN_CURR[3] = {A1, A2, A3};

static const uint32_t CFG_MAGIC = 0x48534C31UL;
static const unsigned long WATCHDOG_MS = 15000UL;

struct StoredCfg {
  uint32_t magic;
  float limits[3];
  uint32_t check;
};

static bool bay_on[3] = {false, false, false};
static float limits[3] = {2.8f, 3.0f, 3.0f};
static bool bay_fault[3] = {false, false, false};
static bool estop_fault = false;
static bool thermal_fault = false;
static bool sensor_fault = false;
static bool watchdog_fault = false;
static bool fan_low = false;
static bool fan_high = false;

static unsigned long last_ping_ms = 0;
static int bad_temp_cnt = 0;
static int safe_low_cnt = 0;
static int oc_cnt[3] = {0, 0, 0};

static char rx_buf[64];
static uint8_t rx_len = 0;

static uint32_t calc_check(const StoredCfg &c) {
  const uint8_t *p = (const uint8_t *)c.limits;
  uint32_t h = c.magic ^ 0xA55A5AA5UL;
  for (size_t i = 0; i < sizeof(c.limits); ++i) {
    h = (h * 33U) ^ p[i];
  }
  return h;
}

static void save_limits() {
  StoredCfg c;
  c.magic = CFG_MAGIC;
  for (int i = 0; i < 3; ++i) c.limits[i] = limits[i];
  c.check = calc_check(c);
  EEPROM.put(0, c);
}

static void load_limits() {
  StoredCfg c;
  EEPROM.get(0, c);
  if (c.magic == CFG_MAGIC && c.check == calc_check(c)) {
    bool ok = true;
    for (int i = 0; i < 3; ++i) {
      if (!(c.limits[i] >= 0.5f && c.limits[i] <= 3.0f)) ok = false;
    }
    if (ok) {
      for (int i = 0; i < 3; ++i) limits[i] = c.limits[i];
    }
  }
}

static void write_outputs() {
  for (int i = 0; i < 3; ++i) {
    digitalWrite(PIN_BAY[i], bay_on[i] ? HIGH : LOW);
  }
  digitalWrite(PIN_FAN_LOW, fan_low ? HIGH : LOW);
  digitalWrite(PIN_FAN_HIGH, fan_high ? HIGH : LOW);
  bool any_fault = estop_fault || thermal_fault || sensor_fault || watchdog_fault ||
                   bay_fault[0] || bay_fault[1] || bay_fault[2];
  digitalWrite(PIN_ALARM, any_fault ? HIGH : LOW);
}

static void handle_cmd(char *line, float temp_c, const float cur[3], bool temp_valid, bool safe_ok) {
  while (*line == ' ' || *line == '\t') line++;
  if (!*line) return;

  if (strcmp(line, "PING") == 0) {
    last_ping_ms = millis();
    Serial.println("PONG");
    return;
  }

  if (strcmp(line, "STATUS") == 0) {
    Serial.print("T=");
    if (temp_valid) Serial.print(temp_c, 1);
    else Serial.print("ERR");
    Serial.print(" I=");
    Serial.print(cur[0], 2);
    Serial.print(",");
    Serial.print(cur[1], 2);
    Serial.print(",");
    Serial.print(cur[2], 2);
    Serial.print(" B=");
    Serial.print(bay_on[0] ? 1 : 0);
    Serial.print(bay_on[1] ? 1 : 0);
    Serial.print(bay_on[2] ? 1 : 0);
    Serial.print(" SAFE=");
    Serial.println(safe_ok ? 1 : 0);
    return;
  }

  if (strncmp(line, "BAY ", 4) == 0) {
    int idx = atoi(line + 4);
    const char *op = strchr(line + 4, ' ');
    if (idx < 1 || idx > 3 || !op) {
      Serial.println("ERR SYNTAX");
      return;
    }
    while (*op == ' ') op++;
    if (strcmp(op, "OFF") == 0) {
      bay_on[idx - 1] = false;
      write_outputs();
      Serial.print("OK BAY ");
      Serial.print(idx);
      Serial.println(" OFF");
      return;
    }
    if (strcmp(op, "ON") == 0) {
      bool blocked = !safe_ok || estop_fault || thermal_fault || sensor_fault ||
                     bay_fault[idx - 1] || (idx > 1 && watchdog_fault);
      if (blocked) {
        Serial.println("ERR FAULT");
        return;
      }
      bay_on[idx - 1] = true;
      last_ping_ms = millis();
      write_outputs();
      Serial.print("OK BAY ");
      Serial.print(idx);
      Serial.println(" ON");
      return;
    }
    Serial.println("ERR SYNTAX");
    return;
  }

  if (strncmp(line, "LIMIT ", 6) == 0) {
    int idx = atoi(line + 6);
    const char *val_s = strchr(line + 6, ' ');
    if (idx < 1 || idx > 3 || !val_s) {
      Serial.println("ERR SYNTAX");
      return;
    }
    float amp = (float)atof(val_s);
    if (amp < 0.5f || amp > 3.0f) {
      Serial.println("ERR RANGE");
      return;
    }
    limits[idx - 1] = amp;
    save_limits();
    Serial.print("OK LIMIT ");
    Serial.print(idx);
    Serial.print(" ");
    Serial.println(amp, 2);
    return;
  }

  if (strcmp(line, "RESET") == 0) {
    bool any_oc = (cur[0] > limits[0]) || (cur[1] > limits[1]) || (cur[2] > limits[2]);
    if (!safe_ok || !temp_valid || temp_c >= 55.0f || any_oc) {
      Serial.println("ERR CANNOT_RESET");
      return;
    }
    estop_fault = false;
    thermal_fault = false;
    sensor_fault = false;
    watchdog_fault = false;
    bad_temp_cnt = 0;
    for (int i = 0; i < 3; ++i) {
      bay_fault[i] = false;
      oc_cnt[i] = 0;
    }
    last_ping_ms = millis();
    write_outputs();
    Serial.println("OK RESET");
    return;
  }

  Serial.println("ERR UNKNOWN");
}

void setup() {
  for (int i = 0; i < 3; ++i) {
    pinMode(PIN_BAY[i], OUTPUT);
    digitalWrite(PIN_BAY[i], LOW);
  }
  pinMode(PIN_FAN_LOW, OUTPUT);
  pinMode(PIN_FAN_HIGH, OUTPUT);
  pinMode(PIN_ALARM, OUTPUT);
  pinMode(PIN_SAFE_OK, INPUT);
  analogReference(DEFAULT);

  load_limits();
  last_ping_ms = millis();
  bad_temp_cnt = 0;
  safe_low_cnt = 0;
  write_outputs();
  Serial.begin(115200);
}

void loop() {
  unsigned long now = millis();
  float v_temp = analogRead(PIN_TEMP) * (5.0f / 1023.0f);
  bool temp_valid = v_temp >= 0.25f;
  float temp_c = temp_valid ? ((v_temp - 0.5f) / 0.04f) : 99.0f;

  float cur[3];
  for (int i = 0; i < 3; ++i) {
    cur[i] = (analogRead(PIN_CURR[i]) * (5.0f / 1023.0f)) / 0.5f;
  }
  bool safe_ok = (digitalRead(PIN_SAFE_OK) == HIGH);

  // Hardwired E-stop coordination (3-scan debounce prevents cold-boot/reset 1-tick sync glitches)
  if (!safe_ok) {
    if (safe_low_cnt < 10) safe_low_cnt++;
    if (safe_low_cnt >= 3) {
      estop_fault = true;
      for (int i = 0; i < 3; ++i) bay_on[i] = false;
    }
  } else {
    safe_low_cnt = 0;
  }

  // Broken temperature wire detection (< 0.25 V for 3 scans) -> fail-safe full cooling + shed work bays
  if (!temp_valid) {
    if (bad_temp_cnt < 10) bad_temp_cnt++;
    if (bad_temp_cnt >= 3) {
      sensor_fault = true;
      bay_on[1] = false;
      bay_on[2] = false;
    }
  } else {
    bad_temp_cnt = 0;
    if (sensor_fault) {
      // keep sensor_fault cleared only when valid + user resets or auto? Latching requires RESET or keep safe
    }
  }

  // Thermal staging & >= 62 C shed
  if (sensor_fault || !temp_valid) {
    fan_low = true;
    fan_high = true;
  } else {
    if (temp_c >= 62.0f) {
      thermal_fault = true;
      bay_on[1] = false;
      bay_on[2] = false;
    }
    if (temp_c >= 46.0f || thermal_fault) {
      fan_high = true;
      fan_low = true;
    } else if (temp_c < 42.0f && !thermal_fault) {
      fan_high = false;
    }
    if (temp_c >= 36.0f) {
      fan_low = true;
    } else if (temp_c < 33.0f && !fan_high) {
      fan_low = false;
    }
  }

  // Per-bay overcurrent protection
  for (int i = 0; i < 3; ++i) {
    if (bay_on[i] && cur[i] > limits[i]) {
      oc_cnt[i]++;
      if (oc_cnt[i] >= 2) {
        bay_on[i] = false;
        bay_fault[i] = true;
      }
    } else {
      oc_cnt[i] = 0;
    }
  }

  // Host watchdog: drop DUT & M2 bays cleanly if agent freezes > 15 s, keep Bay 1 compute alive
  if ((bay_on[1] || bay_on[2]) && (now - last_ping_ms > WATCHDOG_MS)) {
    bay_on[1] = false;
    bay_on[2] = false;
    watchdog_fault = true;
  }

  while (Serial.available() > 0) {
    char ch = (char)Serial.read();
    if (ch == '\r') continue;
    if (ch == '\n') {
      rx_buf[rx_len] = '\0';
      handle_cmd(rx_buf, temp_c, cur, temp_valid, safe_ok);
      rx_len = 0;
    } else if (rx_len + 1 < sizeof(rx_buf)) {
      rx_buf[rx_len++] = ch;
    }
  }

  write_outputs();
  delay(40);
}
