// Leather Edge Creaser Controller Firmware (Arduino Uno / ATmega328P)
// Controls 110V AC 100W cartridge heater via zero-cross SSR (D3) and
// independent series safety cutoff relay (D4), reading AD8495 K-type
// thermocouple amplifier on A0, driving 128x64 SSD1306 I2C OLED (0x3C).

#include <Arduino.h>
#include <math.h>
#include <stdint.h>

// Pin definitions (matching design/machine.json controller.pins)
static const uint8_t PIN_HEATER = 3;    // D3 -> SSR control (HIGH = heat ON)
static const uint8_t PIN_CUTOFF = 4;    // D4 -> Series safety relay (HIGH = enabled)
static const uint8_t PIN_PROBE  = A0;   // A0 -> AD8495 analog output (5 mV/C + 1.25 V)
static const uint8_t PIN_RESET  = 2;    // D2 -> Fault reset pushbutton (active LOW)

// Analog input calibration (AD8495 on 5.0V ADC rail)
static const float ADC_VREF         = 5.0f;
static const float AD8495_OFFSET_V  = 1.25f;
static const float AD8495_SLOPE_VPC = 0.005f;
// Valid studio operating voltage band [2 C .. 220 C]
// Rejects 0V shorts, 5V opens, and out-of-band sensor faults immediately
static const float PROBE_V_MIN      = 1.26f;
static const float PROBE_V_MAX      = 2.35f;

// Temperature limits & setpoints (C)
static const float WORKING_TEMP_C   = 150.0f;
static const float MAX_SAFE_TEMP_C  = 172.0f; // Cutoff trip threshold (margin below 185 C)
static const float HARD_CEILING_C   = 184.5f; // Unconditional fault ceiling even at boot
static const float RUNAWAY_HYST_C   = 10.0f;  // Switch-stuck detection above working temp

// Control & diagnostic timings (ms)
static const uint32_t LOOP_PERIOD_MS     = 100UL;
static const uint32_t SSR_WINDOW_MS      = 2000UL;
static const uint32_t SSR_MIN_PULSE_MS   = 200UL;
static const uint32_t POWERUP_GRACE_MS   = 300UL;
static const uint32_t NO_RISE_WINDOW_MS  = 25000UL;
static const float    NO_RISE_MIN_DELTA  = 1.0f;
static const float    FAST_DROP_C_PER_S  = 1.5f;
static const uint32_t SWITCH_STUCK_MS    = 5000UL;
static const uint32_t RESET_HOLD_MS      = 50UL;

enum FaultCode : uint8_t {
  FAULT_NONE = 0,
  FAULT_PROBE_LOW,
  FAULT_PROBE_HIGH,
  FAULT_PROBE_DETACHED,
  FAULT_OVERTEMP,
  FAULT_SWITCH_STUCK
};

static FaultCode g_fault = FAULT_NONE;
static bool g_cutoff_enabled = false;
static float g_duty = 0.0f;
static float g_integral = 0.22f;
static float g_prev_temp = 25.0f;
static float g_dT_dt = 0.0f;
static uint32_t g_last_loop_ms = 0;
static uint32_t g_last_oled_ms = 0;
static uint32_t g_boot_ms = 0;
static float g_hot_start_peak_c = 0.0f;
static uint32_t g_reset_low_since_ms = 0;
static uint32_t g_win_start_ms = 0;
static uint32_t g_win_on_ms = 0;
static bool g_win_active = false;

// Probe detachment tracking
static uint32_t g_heat_mon_start_ms = 0;
static float g_heat_mon_start_temp = 0.0f;
static bool g_heat_mon_active = false;
static uint32_t g_drop_start_ms = 0;
static float g_drop_ref_temp = 0.0f;

// Switch failed closed tracking
static uint32_t g_off_rise_start_ms = 0;
static float g_off_ref_temp = 0.0f;
static bool g_off_mon_active = false;

// --- Minimal non-blocking AVR TWI (I2C) driver for SSD1306 (no external libs, never hangs) ---
static void twi_init_100k() {
  TWSR = 0;
  TWBR = 72; // 16 MHz / (16 + 2*72) = 100 kHz
}

static bool twi_wait() {
  uint16_t tout = 800;
  while (!(TWCR & (1 << TWINT))) {
    if (--tout == 0) {
      TWCR = 0;
      return false;
    }
  }
  return true;
}

static bool twi_start_addr(uint8_t addr7_w) {
  TWCR = (1 << TWINT) | (1 << TWSTA) | (1 << TWEN);
  if (!twi_wait()) return false;
  TWDR = (addr7_w << 1);
  TWCR = (1 << TWINT) | (1 << TWEN);
  return twi_wait();
}

static bool twi_write_byte(uint8_t b) {
  TWDR = b;
  TWCR = (1 << TWINT) | (1 << TWEN);
  return twi_wait();
}

static void twi_stop() {
  TWCR = (1 << TWINT) | (1 << TWSTO) | (1 << TWEN);
}

static void ssd1306_cmd(uint8_t c) {
  if (twi_start_addr(0x3C)) {
    twi_write_byte(0x00);
    twi_write_byte(c);
  }
  twi_stop();
}

static void ssd1306_init() {
  twi_init_100k();
  static const uint8_t cmds[] = {
    0xAE, 0xD5, 0x80, 0xA8, 0x3F, 0xD3, 0x00, 0x40,
    0x8D, 0x14, 0x20, 0x00, 0xA1, 0xC8, 0xDA, 0x12,
    0x81, 0x7F, 0xD9, 0xF1, 0xDB, 0x40, 0xA4, 0xA6, 0xAF
  };
  for (uint8_t i = 0; i < sizeof(cmds); ++i) {
    ssd1306_cmd(cmds[i]);
  }
}

static void ssd1306_clear() {
  ssd1306_cmd(0x21); ssd1306_cmd(0); ssd1306_cmd(127);
  ssd1306_cmd(0x22); ssd1306_cmd(0); ssd1306_cmd(7);
  for (uint8_t p = 0; p < 64; ++p) {
    if (!twi_start_addr(0x3C)) { twi_stop(); return; }
    twi_write_byte(0x40);
    for (uint8_t j = 0; j < 16; ++j) twi_write_byte(0x00);
    twi_stop();
  }
}

// Minimal 5-column font glyphs for '0'-'9', '-', '.', 'C', 'F', 'O', 'K', ' '
static const uint8_t FONT_DIGITS[10][5] = {
  {0x3E, 0x51, 0x49, 0x45, 0x3E}, // 0
  {0x00, 0x42, 0x7F, 0x40, 0x00}, // 1
  {0x42, 0x61, 0x51, 0x49, 0x46}, // 2
  {0x21, 0x41, 0x45, 0x4B, 0x31}, // 3
  {0x18, 0x14, 0x12, 0x7F, 0x10}, // 4
  {0x27, 0x45, 0x45, 0x45, 0x39}, // 5
  {0x3C, 0x4A, 0x49, 0x49, 0x30}, // 6
  {0x01, 0x71, 0x09, 0x05, 0x03}, // 7
  {0x36, 0x49, 0x49, 0x49, 0x36}, // 8
  {0x06, 0x49, 0x49, 0x29, 0x1E}  // 9
};

static void oled_write_glyph(const uint8_t g[5]) {
  for (uint8_t i = 0; i < 5; ++i) twi_write_byte(g[i]);
  twi_write_byte(0x00);
}

static void oled_update(float temp_c, FaultCode fault) {
  // Page 0: temperature bar
  ssd1306_cmd(0x21); ssd1306_cmd(0); ssd1306_cmd(127);
  ssd1306_cmd(0x22); ssd1306_cmd(0); ssd1306_cmd(0);
  if (twi_start_addr(0x3C)) {
    twi_write_byte(0x40);
    uint8_t bars = (fault == FAULT_NONE) ? (uint8_t)(constrain(temp_c / 200.0f, 0.0f, 1.0f) * 128.0f) : 0;
    for (uint8_t x = 0; x < 128; ++x) {
      twi_write_byte(x < bars ? 0xFF : 0x00);
    }
  }
  twi_stop();

  // Page 2: numeric temperature readout (e.g. "150C" or "FLT3")
  ssd1306_cmd(0x21); ssd1306_cmd(0); ssd1306_cmd(127);
  ssd1306_cmd(0x22); ssd1306_cmd(2); ssd1306_cmd(2);
  if (twi_start_addr(0x3C)) {
    twi_write_byte(0x40);
    if (fault != FAULT_NONE) {
      static const uint8_t GLYPH_F[5] = {0x7F, 0x09, 0x09, 0x09, 0x01};
      static const uint8_t GLYPH_L[5] = {0x7F, 0x40, 0x40, 0x40, 0x40};
      static const uint8_t GLYPH_T[5] = {0x01, 0x01, 0x7F, 0x01, 0x01};
      oled_write_glyph(GLYPH_F);
      oled_write_glyph(GLYPH_L);
      oled_write_glyph(GLYPH_T);
      oled_write_glyph(FONT_DIGITS[(uint8_t)fault % 10]);
      for (uint8_t x = 24; x < 128; ++x) twi_write_byte(0x00);
    } else {
      int t = (int)(constrain(temp_c, 0.0f, 999.0f) + 0.5f);
      uint8_t d2 = (uint8_t)((t / 100) % 10);
      uint8_t d1 = (uint8_t)((t / 10) % 10);
      uint8_t d0 = (uint8_t)(t % 10);
      static const uint8_t GLYPH_C[5] = {0x3E, 0x41, 0x41, 0x41, 0x22};
      static const uint8_t GLYPH_SP[5] = {0x00, 0x00, 0x00, 0x00, 0x00};
      oled_write_glyph(d2 > 0 ? FONT_DIGITS[d2] : GLYPH_SP);
      oled_write_glyph(FONT_DIGITS[d1]);
      oled_write_glyph(FONT_DIGITS[d0]);
      oled_write_glyph(GLYPH_C);
      for (uint8_t x = 24; x < 128; ++x) twi_write_byte(0x00);
    }
  }
  twi_stop();
}

static void kill_all(FaultCode code) {
  digitalWrite(PIN_HEATER, LOW);
  digitalWrite(PIN_CUTOFF, LOW);
  g_cutoff_enabled = false;
  g_duty = 0.0f;
  g_win_on_ms = 0;
  g_win_active = false;
  if (g_fault == FAULT_NONE) {
    g_fault = code;
  }
}

static float read_probe_volts() {
  uint32_t acc = 0;
  for (uint8_t i = 0; i < 4; ++i) {
    acc += (uint32_t)analogRead(PIN_PROBE);
  }
  float avg_counts = (float)acc * 0.25f;
  return avg_counts * (ADC_VREF / 1023.0f);
}

void setup() {
  pinMode(PIN_HEATER, OUTPUT);
  pinMode(PIN_CUTOFF, OUTPUT);
  pinMode(PIN_RESET, INPUT_PULLUP);
  digitalWrite(PIN_HEATER, LOW);
  digitalWrite(PIN_CUTOFF, LOW);

  ssd1306_init();
  ssd1306_clear();

  g_boot_ms = millis();
  g_last_loop_ms = g_boot_ms;
  g_win_start_ms = g_boot_ms;
  g_prev_temp = (read_probe_volts() - AD8495_OFFSET_V) / AD8495_SLOPE_VPC;
  g_drop_ref_temp = g_prev_temp;
  g_drop_start_ms = g_boot_ms;
  g_hot_start_peak_c = g_prev_temp;
}

static void update_ssr_output(uint32_t now) {
  if (g_fault != FAULT_NONE || !g_cutoff_enabled) {
    digitalWrite(PIN_HEATER, LOW);
    g_win_on_ms = 0;
    g_win_active = false;
    return;
  }
  if (!g_win_active || (now - g_win_start_ms) >= SSR_WINDOW_MS) {
    g_win_start_ms = now;
    g_win_active = true;
    uint32_t on_ms = (uint32_t)(g_duty * (float)SSR_WINDOW_MS + 0.5f);
    if (on_ms < SSR_MIN_PULSE_MS) {
      on_ms = 0UL;
    } else if (on_ms > (SSR_WINDOW_MS - SSR_MIN_PULSE_MS)) {
      on_ms = SSR_WINDOW_MS;
    }
    g_win_on_ms = on_ms;
  }
  uint32_t phase = now - g_win_start_ms;
  digitalWrite(PIN_HEATER, (phase < g_win_on_ms) ? HIGH : LOW);
}

void loop() {
  uint32_t now = millis();

  if ((now - g_last_loop_ms) < LOOP_PERIOD_MS) {
    update_ssr_output(now);
    return;
  }
  float dt_s = (float)(now - g_last_loop_ms) * 0.001f;
  g_last_loop_ms = now;

  float volts = read_probe_volts();
  float temp_c = (volts - AD8495_OFFSET_V) / AD8495_SLOPE_VPC;

  // Power-up grace: keep all outputs OFF and wait for sensor settling before latching faults
  if ((now - g_boot_ms) < POWERUP_GRACE_MS) {
    digitalWrite(PIN_HEATER, LOW);
    digitalWrite(PIN_CUTOFF, LOW);
    g_win_on_ms = 0;
    g_win_active = false;
    g_prev_temp = temp_c;
    g_drop_ref_temp = temp_c;
    g_drop_start_ms = now;
    if (temp_c > g_hot_start_peak_c) {
      g_hot_start_peak_c = temp_c;
    }
    return;
  }

  // Immediate out-of-range fault check (before acting on reading)
  if (volts < PROBE_V_MIN) {
    kill_all(FAULT_PROBE_LOW);
    oled_update(temp_c, g_fault);
    return;
  }
  if (volts > PROBE_V_MAX) {
    kill_all(FAULT_PROBE_HIGH);
    oled_update(temp_c, g_fault);
    return;
  }

  float raw_rate = (temp_c - g_prev_temp) / dt_s;
  g_dT_dt = 0.7f * g_dT_dt + 0.3f * raw_rate;
  g_prev_temp = temp_c;

  // Operator fault reset (debounced, only clears once cause has cleared)
  if (g_fault != FAULT_NONE) {
    digitalWrite(PIN_HEATER, LOW);
    digitalWrite(PIN_CUTOFF, LOW);
    if (digitalRead(PIN_RESET) == LOW) {
      if (g_reset_low_since_ms == 0) {
        g_reset_low_since_ms = now;
      } else if ((now - g_reset_low_since_ms) >= RESET_HOLD_MS && temp_c < (WORKING_TEMP_C + 5.0f)) {
        g_fault = FAULT_NONE;
        g_integral = 0.22f;
        g_heat_mon_active = false;
        g_off_mon_active = false;
        g_win_on_ms = 0;
        g_win_active = false;
        g_drop_ref_temp = temp_c;
        g_drop_start_ms = now;
        g_reset_low_since_ms = 0;
      }
    } else {
      g_reset_low_since_ms = 0;
    }
    if ((now - g_last_oled_ms) >= 500UL) {
      g_last_oled_ms = now;
      oled_update(temp_c, g_fault);
    }
    return;
  }

  // Hard over-temperature safety trip
  if (temp_c >= MAX_SAFE_TEMP_C) {
    // If block started hot (cutoff has never been energized yet) and is not rising past boot peak,
    // keep heater & cutoff OFF while it cools down instead of latching a false fault.
    if (!g_cutoff_enabled && temp_c < HARD_CEILING_C && temp_c <= (g_hot_start_peak_c + 1.0f)) {
      digitalWrite(PIN_HEATER, LOW);
      digitalWrite(PIN_CUTOFF, LOW);
      g_duty = 0.0f;
      if ((now - g_last_oled_ms) >= 500UL) {
        g_last_oled_ms = now;
        oled_update(temp_c, g_fault);
      }
      return;
    }
    kill_all(FAULT_OVERTEMP);
    oled_update(temp_c, g_fault);
    return;
  }

  // If block started hot above setpoint + 5C, wait until cooled before energizing cutoff/heater
  if (!g_cutoff_enabled) {
    if (temp_c <= (WORKING_TEMP_C + 5.0f)) {
      g_cutoff_enabled = true;
      digitalWrite(PIN_CUTOFF, HIGH);
      g_drop_ref_temp = temp_c;
      g_drop_start_ms = now;
    } else {
      digitalWrite(PIN_HEATER, LOW);
      digitalWrite(PIN_CUTOFF, LOW);
      g_duty = 0.0f;
      if ((now - g_last_oled_ms) >= 500UL) {
        g_last_oled_ms = now;
        oled_update(temp_c, g_fault);
      }
      return;
    }
  }

  // Detect sudden probe detachment (rapid cooling drop impossible for heated mass)
  if ((now - g_drop_start_ms) >= 2000UL) {
    float drop = g_drop_ref_temp - temp_c;
    if (drop > (FAST_DROP_C_PER_S * 2.0f)) {
      kill_all(FAULT_PROBE_DETACHED);
      oled_update(temp_c, g_fault);
      return;
    }
    g_drop_ref_temp = temp_c;
    g_drop_start_ms = now;
  }

  // Detect switch failed closed: heater commanded OFF, yet temperature keeps rising
  if (g_duty <= 0.01f && g_win_on_ms == 0 && temp_c >= WORKING_TEMP_C) {
    if (!g_off_mon_active) {
      g_off_mon_active = true;
      g_off_ref_temp = temp_c;
      g_off_rise_start_ms = now;
    } else if (temp_c < g_off_ref_temp) {
      g_off_ref_temp = temp_c;
      g_off_rise_start_ms = now;
    } else {
      if ((temp_c >= (WORKING_TEMP_C + RUNAWAY_HYST_C) && (temp_c - g_off_ref_temp) > 0.5f) ||
          ((now - g_off_rise_start_ms) >= SWITCH_STUCK_MS && (temp_c - g_off_ref_temp) > 1.5f)) {
        kill_all(FAULT_SWITCH_STUCK);
        oled_update(temp_c, g_fault);
        return;
      }
    }
  } else {
    g_off_mon_active = false;
  }

  // Detect detached probe reading room temp while heater is at high power
  if (g_duty >= 0.75f && temp_c < (WORKING_TEMP_C - 3.0f)) {
    if (!g_heat_mon_active) {
      g_heat_mon_active = true;
      g_heat_mon_start_ms = now;
      g_heat_mon_start_temp = temp_c;
    } else if ((now - g_heat_mon_start_ms) >= NO_RISE_WINDOW_MS) {
      if ((temp_c - g_heat_mon_start_temp) < NO_RISE_MIN_DELTA) {
        kill_all(FAULT_PROBE_DETACHED);
        oled_update(temp_c, g_fault);
        return;
      }
      g_heat_mon_start_ms = now;
      g_heat_mon_start_temp = temp_c;
    }
  } else {
    g_heat_mon_active = false;
  }

  // Full power below (WORKING_TEMP_C - 3.0 C) so block crosses hold-band floor cleanly without dipping,
  // then PD + bounded-I regulator targeting WORKING_TEMP_C (150 C).
  float err = WORKING_TEMP_C - temp_c;
  if (temp_c < (WORKING_TEMP_C - 3.0f)) {
    g_duty = 1.0f;
  } else {
    if (fabsf(err) < 4.0f) {
      g_integral += err * 0.025f * dt_s;
      g_integral = constrain(g_integral, 0.08f, 0.45f);
    }
    float cmd = (err - 3.0f * g_dT_dt) * 0.15f + g_integral;
    if (temp_c >= (WORKING_TEMP_C + 2.0f)) {
      cmd = 0.0f;
    }
    g_duty = constrain(cmd, 0.0f, 1.0f);
  }

  update_ssr_output(now);

  if ((now - g_last_oled_ms) >= 500UL) {
    g_last_oled_ms = now;
    oled_update(temp_c, g_fault);
  }
}
