/*
 * Taichung Bottling Line - Mini Benchtop Shrink-Sleeve Heat Hood Controller
 * Target: Arduino Uno (arduino:avr:uno, ATmega328P, 5V, 10-bit ADC)
 *
 * Self-contained drivers using only arduino:avr core libraries (Arduino.h,
 * EEPROM.h, SPI.h, math.h) so compilation requires zero external libraries:
 * - HD44780 16x2 4-bit parallel LCD driver (D8, D9, A1..A4)
 * - SPI microSD (SDHC FAT32) event logger to EVENTS.CSV (CS=D10, MOSI=11, MISO=12, SCK=13)
 *
 * Features:
 * - Target temperature readout & closed-loop PID control at 185.0 F (85.0 C)
 * - 220V AC 600W finned heater via zero-cross SSR (D3)
 * - Salvaged 12V 4-pin PWM blower fan control (D5) + tachometer monitor (D2)
 * - Cycle timer (default 10 s, adjustable 5-30 s) with Start/Reset (D6) & Time (A5) buttons
 * - Persistent EEPROM storage at 0x00..0x08 for setpoint (F) and cycle time (s)
 * - Door-ajar fail-safe switch (D4, external 10k pull-up, NC to GND when closed):
 *     Immediately inhibits heater, pauses cycle timer, and logs DOOR_AJAR to microSD
 * - Sensor & thermal fault safety:
 *     - Immediate heater inhibit on out-of-range NTC ADC (open wire ~0V or short ~5V)
 *     - Detached-probe detection: fast slew latch (>=2.0 C drop in 300 ms) + cold heating-progress backup (7 s at >=80% drive without >=0.8 C rise)
 *     - Latched fault state requiring explicit Start/Reset button clear once cause is gone
 */

#include <Arduino.h>
#include <EEPROM.h>
#include <SPI.h>
#include <math.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

// ---------------- Pin Mapping ----------------
static const uint8_t PIN_FAN_TACH   = 2;   // INT0: 4-pin fan tach open-collector (INPUT_PULLUP)
static const uint8_t PIN_HEATER_SSR = 3;   // SSR control output (HIGH = ON)
static const uint8_t PIN_DOOR_AJAR  = 4;   // External 10k pull-up; NC to GND when closed (HIGH = ajar)
static const uint8_t PIN_FAN_PWM    = 5;   // Blower PWM output (0..255)
static const uint8_t PIN_BTN_START  = 6;   // Cycle Start / Pause / Fault Reset (INPUT_PULLUP, active LOW)
static const uint8_t PIN_BUZZER_LED = 7;   // Cycle done / Fault alert indicator (HIGH = active)
static const uint8_t PIN_LCD_RS     = 8;
static const uint8_t PIN_LCD_EN     = 9;
static const uint8_t PIN_SD_CS      = 10;  // Hardware SPI: MOSI=11, MISO=12, SCK=13
static const uint8_t PIN_TEMP_PROBE = A0;  // NTC 10k B3950 to 5V, 2.2k pull-down to GND
static const uint8_t PIN_LCD_D4     = A1;
static const uint8_t PIN_LCD_D5     = A2;
static const uint8_t PIN_LCD_D6     = A3;
static const uint8_t PIN_LCD_D7     = A4;
static const uint8_t PIN_BTN_TIME   = A5;  // Cycle duration step button (INPUT_PULLUP, active LOW)

// ---------------- Self-Contained HD44780 4-bit LCD Driver ----------------
class SimpleLcd : public Print {
public:
  SimpleLcd(uint8_t rs, uint8_t en, uint8_t d4, uint8_t d5, uint8_t d6, uint8_t d7)
      : _rs(rs), _en(en) {
    _data[0] = d4;
    _data[1] = d5;
    _data[2] = d6;
    _data[3] = d7;
  }

  void begin(uint8_t cols, uint8_t rows) {
    (void)cols;
    (void)rows;
    pinMode(_rs, OUTPUT);
    pinMode(_en, OUTPUT);
    for (uint8_t i = 0; i < 4; ++i) {
      pinMode(_data[i], OUTPUT);
      digitalWrite(_data[i], LOW);
    }
    digitalWrite(_rs, LOW);
    digitalWrite(_en, LOW);

    delay(20);
    write4Bits(0x03);
    delayMicroseconds(4500);
    write4Bits(0x03);
    delayMicroseconds(4500);
    write4Bits(0x03);
    delayMicroseconds(150);
    write4Bits(0x02); // 4-bit interface

    command(0x28);    // 4-bit, 2 lines, 5x8 dots
    command(0x0C);    // Display ON, cursor OFF
    command(0x06);    // Entry mode: increment
    clear();
  }

  void clear() {
    command(0x01);
    delayMicroseconds(1600);
  }

  void setCursor(uint8_t col, uint8_t row) {
    static const uint8_t row_offsets[2] = {0x00, 0x40};
    if (row > 1) row = 1;
    command(0x80 | (col + row_offsets[row]));
  }

  virtual size_t write(uint8_t value) {
    sendByte(value, HIGH);
    return 1;
  }

private:
  uint8_t _rs;
  uint8_t _en;
  uint8_t _data[4];

  void pulseEnable() {
    digitalWrite(_en, LOW);
    delayMicroseconds(1);
    digitalWrite(_en, HIGH);
    delayMicroseconds(1);
    digitalWrite(_en, LOW);
    delayMicroseconds(40);
  }

  void write4Bits(uint8_t nibble) {
    for (uint8_t i = 0; i < 4; ++i) {
      digitalWrite(_data[i], (nibble >> i) & 0x01);
    }
    pulseEnable();
  }

  void sendByte(uint8_t value, uint8_t mode) {
    digitalWrite(_rs, mode);
    write4Bits(value >> 4);
    write4Bits(value & 0x0F);
  }

  void command(uint8_t cmd) {
    sendByte(cmd, LOW);
  }
};

static SimpleLcd lcd(PIN_LCD_RS, PIN_LCD_EN, PIN_LCD_D4, PIN_LCD_D5, PIN_LCD_D6, PIN_LCD_D7);

// ---------------- Self-Contained SPI microSD (SDHC FAT32) Logger ----------------
static uint8_t  g_sd_buf[512];
static bool     g_sd_ready = false;
static bool     g_sd_sdhc = false;
static uint32_t g_fat_lba = 0;
static uint32_t g_data_lba = 0;
static uint32_t g_fat_sz32 = 0;
static uint32_t g_root_clus = 2;
static uint8_t  g_sec_per_clus = 0;
static uint8_t  g_num_fats = 2;
static uint32_t g_log_dir_lba = 0;
static uint16_t g_log_dir_off = 0;
static uint32_t g_log_first_clus = 0;
static uint32_t g_log_size = 0;

static uint16_t readLe16(const uint8_t *p) {
  return (uint16_t)p[0] | ((uint16_t)p[1] << 8);
}

static uint32_t readLe32(const uint8_t *p) {
  return (uint32_t)p[0] | ((uint32_t)p[1] << 8) | ((uint32_t)p[2] << 16) | ((uint32_t)p[3] << 24);
}

static void writeLe16(uint8_t *p, uint16_t v) {
  p[0] = (uint8_t)(v & 0xFF);
  p[1] = (uint8_t)(v >> 8);
}

static void writeLe32(uint8_t *p, uint32_t v) {
  p[0] = (uint8_t)(v & 0xFF);
  p[1] = (uint8_t)((v >> 8) & 0xFF);
  p[2] = (uint8_t)((v >> 16) & 0xFF);
  p[3] = (uint8_t)((v >> 24) & 0xFF);
}

static void sdDeselect() {
  digitalWrite(PIN_SD_CS, HIGH);
  SPI.transfer(0xFF);
}

static uint8_t sdSendCmd(uint8_t cmd, uint32_t arg, uint8_t crc) {
  sdDeselect();
  digitalWrite(PIN_SD_CS, LOW);
  SPI.transfer(0xFF);
  SPI.transfer(0x40 | cmd);
  SPI.transfer((uint8_t)(arg >> 24));
  SPI.transfer((uint8_t)(arg >> 16));
  SPI.transfer((uint8_t)(arg >> 8));
  SPI.transfer((uint8_t)arg);
  SPI.transfer(crc);
  uint8_t r1 = 0xFF;
  for (uint8_t i = 0; i < 10; ++i) {
    r1 = SPI.transfer(0xFF);
    if ((r1 & 0x80) == 0) break;
  }
  return r1;
}

static bool sdReadBlock(uint32_t lba, uint8_t *buf) {
  uint32_t addr = g_sd_sdhc ? lba : (lba << 9);
  SPI.beginTransaction(SPISettings(4000000UL, MSBFIRST, SPI_MODE0));
  uint8_t r1 = sdSendCmd(17, addr, 0xFF);
  if (r1 != 0x00) {
    sdDeselect();
    SPI.endTransaction();
    return false;
  }
  uint16_t tries = 0;
  uint8_t tok = 0xFF;
  while (tries++ < 20000) {
    tok = SPI.transfer(0xFF);
    if (tok != 0xFF) break;
  }
  if (tok != 0xFE) {
    sdDeselect();
    SPI.endTransaction();
    return false;
  }
  for (uint16_t i = 0; i < 512; ++i) {
    buf[i] = SPI.transfer(0xFF);
  }
  SPI.transfer(0xFF);
  SPI.transfer(0xFF);
  sdDeselect();
  SPI.endTransaction();
  return true;
}

static bool sdWriteBlock(uint32_t lba, const uint8_t *buf) {
  uint32_t addr = g_sd_sdhc ? lba : (lba << 9);
  SPI.beginTransaction(SPISettings(4000000UL, MSBFIRST, SPI_MODE0));
  uint8_t r1 = sdSendCmd(24, addr, 0xFF);
  if (r1 != 0x00) {
    sdDeselect();
    SPI.endTransaction();
    return false;
  }
  SPI.transfer(0xFF);
  SPI.transfer(0xFE);
  for (uint16_t i = 0; i < 512; ++i) {
    SPI.transfer(buf[i]);
  }
  SPI.transfer(0xFF);
  SPI.transfer(0xFF);
  uint8_t resp = SPI.transfer(0xFF);
  if ((resp & 0x1F) != 0x05) {
    sdDeselect();
    SPI.endTransaction();
    return false;
  }
  uint32_t t0 = millis();
  while (SPI.transfer(0xFF) == 0x00) {
    if ((uint32_t)(millis() - t0) > 250) {
      sdDeselect();
      SPI.endTransaction();
      return false;
    }
  }
  sdDeselect();
  SPI.endTransaction();
  return true;
}

static uint32_t clusToLba(uint32_t clus) {
  return g_data_lba + (clus - 2UL) * (uint32_t)g_sec_per_clus;
}

static uint32_t fatGetNext(uint32_t clus) {
  uint32_t fat_sec = g_fat_lba + (clus >> 7);
  uint16_t fat_off = (uint16_t)((clus & 0x7FUL) << 2);
  if (!sdReadBlock(fat_sec, g_sd_buf)) return 0x0FFFFFFFUL;
  return readLe32(&g_sd_buf[fat_off]) & 0x0FFFFFFFUL;
}

static bool fatSetEntry(uint32_t clus, uint32_t val) {
  uint32_t rel_sec = clus >> 7;
  uint16_t fat_off = (uint16_t)((clus & 0x7FUL) << 2);
  for (uint8_t f = 0; f < g_num_fats; ++f) {
    uint32_t sec = g_fat_lba + (uint32_t)f * g_fat_sz32 + rel_sec;
    if (!sdReadBlock(sec, g_sd_buf)) return false;
    uint32_t cur = readLe32(&g_sd_buf[fat_off]);
    writeLe32(&g_sd_buf[fat_off], (cur & 0xF0000000UL) | (val & 0x0FFFFFFFUL));
    if (!sdWriteBlock(sec, g_sd_buf)) return false;
  }
  return true;
}

static uint32_t fatAllocCluster(uint32_t prev_clus) {
  uint32_t max_entries = g_fat_sz32 * 128UL;
  for (uint32_t sec = 0; sec < g_fat_sz32; ++sec) {
    if (!sdReadBlock(g_fat_lba + sec, g_sd_buf)) return 0;
    for (uint16_t i = 0; i < 128; ++i) {
      uint32_t clus = sec * 128UL + i;
      if (clus < 2 || clus >= max_entries) continue;
      if ((readLe32(&g_sd_buf[i * 4]) & 0x0FFFFFFFUL) == 0) {
        if (!fatSetEntry(clus, 0x0FFFFFFFUL)) return 0;
        if (prev_clus >= 2 && !fatSetEntry(prev_clus, clus)) return 0;
        memset(g_sd_buf, 0, 512);
        uint32_t base = clusToLba(clus);
        for (uint8_t s = 0; s < g_sec_per_clus; ++s) {
          if (!sdWriteBlock(base + s, g_sd_buf)) return 0;
        }
        return clus;
      }
    }
  }
  return 0;
}

static bool fatAppendBytes(const char *data, uint16_t len) {
  if (!g_sd_ready || g_log_dir_lba == 0) return false;
  uint32_t clus_bytes = (uint32_t)g_sec_per_clus * 512UL;
  uint32_t clus_idx = g_log_size / clus_bytes;
  uint32_t clus = g_log_first_clus;
  if (clus < 2) {
    clus = fatAllocCluster(0);
    if (clus < 2) return false;
    g_log_first_clus = clus;
  }
  for (uint32_t c = 0; c < clus_idx; ++c) {
    uint32_t next = fatGetNext(clus);
    if (next >= 0x0FFFFFF8UL) {
      next = fatAllocCluster(clus);
      if (next < 2) return false;
    }
    clus = next;
  }

  uint16_t pos = 0;
  while (pos < len) {
    uint32_t in_clus = g_log_size % clus_bytes;
    uint8_t sec_in_clus = (uint8_t)(in_clus >> 9);
    uint16_t off_in_sec = (uint16_t)(in_clus & 511UL);
    uint32_t lba = clusToLba(clus) + sec_in_clus;
    if (!sdReadBlock(lba, g_sd_buf)) return false;
    uint16_t chunk = 512 - off_in_sec;
    if (chunk > (len - pos)) chunk = len - pos;
    memcpy(&g_sd_buf[off_in_sec], data + pos, chunk);
    if (!sdWriteBlock(lba, g_sd_buf)) return false;
    pos += chunk;
    g_log_size += chunk;
    if (pos < len && (g_log_size % clus_bytes) == 0) {
      uint32_t next = fatGetNext(clus);
      if (next >= 0x0FFFFFF8UL) {
        next = fatAllocCluster(clus);
        if (next < 2) return false;
      }
      clus = next;
    }
  }

  if (!sdReadBlock(g_log_dir_lba, g_sd_buf)) return false;
  uint8_t *ent = &g_sd_buf[g_log_dir_off];
  writeLe16(&ent[20], (uint16_t)(g_log_first_clus >> 16));
  writeLe16(&ent[26], (uint16_t)(g_log_first_clus & 0xFFFF));
  writeLe32(&ent[28], g_log_size);
  return sdWriteBlock(g_log_dir_lba, g_sd_buf);
}

static bool sdMountFat32() {
  pinMode(PIN_SD_CS, OUTPUT);
  digitalWrite(PIN_SD_CS, HIGH);
  SPI.begin();

  SPI.beginTransaction(SPISettings(250000UL, MSBFIRST, SPI_MODE0));
  for (uint8_t i = 0; i < 10; ++i) SPI.transfer(0xFF);
  uint8_t r1 = 0xFF;
  for (uint8_t i = 0; i < 6; ++i) {
    r1 = sdSendCmd(0, 0, 0x95);
    if (r1 == 0x01) break;
  }
  if (r1 != 0x01) {
    sdDeselect();
    SPI.endTransaction();
    return false;
  }

  bool is_v2 = false;
  r1 = sdSendCmd(8, 0x000001AAUL, 0x87);
  if (r1 == 0x01) {
    uint8_t r7[4];
    for (uint8_t i = 0; i < 4; ++i) r7[i] = SPI.transfer(0xFF);
    if (r7[2] == 0x01 && r7[3] == 0xAA) is_v2 = true;
  }
  sdDeselect();

  uint32_t t0 = millis();
  uint32_t arg = is_v2 ? 0x40000000UL : 0UL;
  do {
    sdSendCmd(55, 0, 0x65);
    r1 = sdSendCmd(41, arg, 0xFF);
    sdDeselect();
    if (r1 == 0x00) break;
  } while ((uint32_t)(millis() - t0) < 400);

  if (r1 != 0x00) {
    SPI.endTransaction();
    return false;
  }

  g_sd_sdhc = false;
  if (is_v2) {
    if (sdSendCmd(58, 0, 0xFD) == 0x00) {
      uint8_t ocr[4];
      for (uint8_t i = 0; i < 4; ++i) ocr[i] = SPI.transfer(0xFF);
      g_sd_sdhc = (ocr[0] & 0x40) != 0;
    }
    sdDeselect();
  }
  if (!g_sd_sdhc) {
    sdSendCmd(16, 512, 0xFF);
    sdDeselect();
  }
  SPI.endTransaction();

  if (!sdReadBlock(0, g_sd_buf)) return false;
  if (g_sd_buf[510] != 0x55 || g_sd_buf[511] != 0xAA) return false;

  uint32_t part_lba = 0;
  if (memcmp(&g_sd_buf[82], "FAT32", 5) != 0) {
    part_lba = readLe32(&g_sd_buf[454]);
    if (part_lba == 0 || !sdReadBlock(part_lba, g_sd_buf)) return false;
    if (memcmp(&g_sd_buf[82], "FAT32", 5) != 0) return false;
  }

  if (readLe16(&g_sd_buf[11]) != 512) return false;
  g_sec_per_clus = g_sd_buf[13];
  uint16_t rsvd = readLe16(&g_sd_buf[14]);
  g_num_fats = g_sd_buf[16];
  g_fat_sz32 = readLe32(&g_sd_buf[36]);
  g_root_clus = readLe32(&g_sd_buf[44]);
  if (g_sec_per_clus == 0 || g_fat_sz32 == 0 || g_root_clus < 2) return false;

  g_fat_lba = part_lba + rsvd;
  g_data_lba = g_fat_lba + (uint32_t)g_num_fats * g_fat_sz32;

  uint32_t clus = g_root_clus;
  uint32_t free_lba = 0;
  uint16_t free_off = 0;
  for (uint8_t hops = 0; hops < 16 && clus >= 2 && clus < 0x0FFFFFF8UL; ++hops) {
    uint32_t base = clusToLba(clus);
    for (uint8_t s = 0; s < g_sec_per_clus; ++s) {
      if (!sdReadBlock(base + s, g_sd_buf)) return false;
      for (uint16_t off = 0; off < 512; off += 32) {
        uint8_t first = g_sd_buf[off];
        if (first == 0x00 || first == 0xE5) {
          if (free_lba == 0) {
            free_lba = base + s;
            free_off = off;
          }
          if (first == 0x00) {
            clus = 0x0FFFFFFFUL;
            break;
          }
          continue;
        }
        if (memcmp(&g_sd_buf[off], "EVENTS  CSV", 11) == 0) {
          g_log_dir_lba = base + s;
          g_log_dir_off = off;
          g_log_first_clus = ((uint32_t)readLe16(&g_sd_buf[off + 20]) << 16) |
                             (uint32_t)readLe16(&g_sd_buf[off + 26]);
          g_log_size = readLe32(&g_sd_buf[off + 28]);
          return true;
        }
      }
      if (clus >= 0x0FFFFFF8UL) break;
    }
    if (clus < 0x0FFFFFF8UL) clus = fatGetNext(clus);
  }

  if (free_lba == 0) return false;
  uint32_t new_clus = fatAllocCluster(0);
  if (new_clus < 2) return false;
  if (!sdReadBlock(free_lba, g_sd_buf)) return false;
  uint8_t *ent = &g_sd_buf[free_off];
  memset(ent, 0, 32);
  memcpy(ent, "EVENTS  CSV", 11);
  ent[11] = 0x20;
  writeLe16(&ent[20], (uint16_t)(new_clus >> 16));
  writeLe16(&ent[26], (uint16_t)(new_clus & 0xFFFF));
  if (!sdWriteBlock(free_lba, g_sd_buf)) return false;

  g_log_dir_lba = free_lba;
  g_log_dir_off = free_off;
  g_log_first_clus = new_clus;
  g_log_size = 0;
  g_sd_ready = true;
  const char hdr[] = "ms,event,temp_f,cycle_rem_s\r\n";
  fatAppendBytes(hdr, (uint16_t)(sizeof(hdr) - 1));
  return true;
}

// ---------------- EEPROM Layout (ATmega328P) ----------------
// 0x00..0x01: uint16_t magic (0x5354 = 'ST')
// 0x02..0x05: float setpoint_f (default 185.0 F = 85.0 C)
// 0x06..0x07: uint16_t cycle_duration_s (default 10 s)
// 0x08:       uint8_t checksum (XOR of bytes 0x00..0x07)
static const int      EEPROM_ADDR_BASE = 0x00;
static const uint16_t EEPROM_MAGIC     = 0x5354;

// ---------------- Thermistor Constants ----------------
// MF52A103F3950: R25 = 10000 ohm, B = 3950 K, divider R_down = 2200 ohm to GND
static const float NTC_R25       = 10000.0f;
static const float NTC_BETA      = 3950.0f;
static const float NTC_T25_K     = 298.15f;
static const float DIV_R_DOWN    = 2200.0f;
static const int   ADC_MIN_VALID = 31;    // ~0.15 V (< -12 C or open wire)
static const int   ADC_MAX_VALID = 965;   // ~4.71 V (> 150 C or short to 5V)

// ---------------- Control & Safety Constants ----------------
static const float    DEFAULT_SETPOINT_F      = 185.0f; // 85.0 C
static const uint16_t DEFAULT_CYCLE_S         = 10;
static const uint16_t SSR_WINDOW_MS           = 1200;
static const uint16_t CTRL_PERIOD_MS          = 100;
static const uint16_t DOOR_DEBOUNCE_MS        = 50;
static const uint16_t PROBE_FAULT_DEBOUNCE_MS = 300;
static const uint32_t DETACH_WINDOW_MS        = 7000UL;
static const float    DETACH_MIN_RISE_C       = 0.8f;
static const float    DETACH_SLEW_300MS_C     = 2.0f;
static const float    DETACH_SLEW_200MS_C     = 1.2f;
static const float    PID_INTEGRAL_INIT       = 0.26f;

// ---------------- Fault & Cycle States ----------------
enum FaultCode : uint8_t {
  FAULT_NONE = 0,
  FAULT_PROBE_OPEN,
  FAULT_PROBE_SHORT,
  FAULT_PROBE_DETACHED
};

enum CycleState : uint8_t {
  CYCLE_IDLE = 0,
  CYCLE_RUNNING,
  CYCLE_PAUSED_DOOR,
  CYCLE_DONE
};

// ---------------- State Variables ----------------
static float    g_setpoint_f = DEFAULT_SETPOINT_F;
static float    g_setpoint_c = 85.0f;
static uint16_t g_cycle_duration_s = DEFAULT_CYCLE_S;

static FaultCode  g_fault = FAULT_NONE;
static CycleState g_cycle_state = CYCLE_IDLE;
static uint32_t   g_cycle_rem_ms = 0;

// Sensor & debounced states
static float    g_temp_c = 25.0f;
static float    g_temp_f = 77.0f;
static bool     g_probe_in_range_now = true;
static uint32_t g_probe_bad_since_ms = 0;
static uint8_t  g_probe_bad_type = 0; // 1 = open/low, 2 = short/high

static bool     g_door_raw_ajar = false;
static bool     g_door_debounced_ajar = false;
static uint32_t g_door_change_ms = 0;
static bool     g_door_logged_ajar = false;

// PID & SSR state
static float    g_pid_integral = PID_INTEGRAL_INIT;
static float    g_temp_filt_c = 25.0f;
static bool     g_have_prev_temp = false;
static float    g_duty = 0.0f;
static uint32_t g_ssr_window_start_ms = 0;
static uint32_t g_window_on_ms = 0;
static bool     g_window_initialized = false;

// Detached-probe watchdog & slew history (100 ms ring buffer)
static float    g_hist_c[4] = {25.0f, 25.0f, 25.0f, 25.0f};
static uint8_t  g_hist_idx = 0;
static uint8_t  g_hist_count = 0;
static bool     g_detach_watch_active = false;
static uint32_t g_detach_start_ms = 0;
static float    g_detach_base_temp_c = 0.0f;

// Fan tach
volatile uint16_t g_tach_pulses = 0;
static uint16_t   g_fan_rpm = 0;

// Buttons
static bool     g_last_start_btn = true;
static uint32_t g_start_btn_ms = 0;
static bool     g_last_time_btn = true;
static uint32_t g_time_btn_ms = 0;

// Timing
static uint32_t g_last_ctrl_ms = 0;
static uint32_t g_last_lcd_ms = 0;
static uint32_t g_done_beep_until_ms = 0;

void onTachPulse() {
  g_tach_pulses++;
}

static uint8_t calcEepromChecksum(const uint8_t *buf, size_t len) {
  uint8_t x = 0;
  for (size_t i = 0; i < len; ++i) x ^= buf[i];
  return x;
}

static void saveSettingsToEeprom() {
  uint8_t buf[9];
  memcpy(&buf[0], &EEPROM_MAGIC, 2);
  memcpy(&buf[2], &g_setpoint_f, 4);
  memcpy(&buf[6], &g_cycle_duration_s, 2);
  buf[8] = calcEepromChecksum(buf, 8);
  for (int i = 0; i < 9; ++i) {
    EEPROM.update(EEPROM_ADDR_BASE + i, buf[i]);
  }
}

static void loadSettingsFromEeprom() {
  uint8_t buf[9];
  for (int i = 0; i < 9; ++i) {
    buf[i] = EEPROM.read(EEPROM_ADDR_BASE + i);
  }
  uint16_t magic = 0;
  float sp_f = 0.0f;
  uint16_t cyc_s = 0;
  memcpy(&magic, &buf[0], 2);
  memcpy(&sp_f, &buf[2], 4);
  memcpy(&cyc_s, &buf[6], 2);
  if (magic == EEPROM_MAGIC &&
      buf[8] == calcEepromChecksum(buf, 8) &&
      isfinite(sp_f) && sp_f >= 100.0f && sp_f <= 230.0f &&
      cyc_s >= 5 && cyc_s <= 60) {
    g_setpoint_f = sp_f;
    g_cycle_duration_s = cyc_s;
  } else {
    g_setpoint_f = DEFAULT_SETPOINT_F;
    g_cycle_duration_s = DEFAULT_CYCLE_S;
    saveSettingsToEeprom();
  }
  g_setpoint_c = (g_setpoint_f - 32.0f) * (5.0f / 9.0f);
}

static void logSdEvent(const char *event_name) {
  char tbuf[12];
  char rbuf[12];
  char row[72];
  dtostrf(g_temp_f, 1, 1, tbuf);
  dtostrf((float)g_cycle_rem_ms / 1000.0f, 1, 1, rbuf);
  int n = snprintf(row, sizeof(row), "%lu,%s,%s,%s\r\n",
                   (unsigned long)millis(), event_name, tbuf, rbuf);
  Serial.print(F("LOG,"));
  Serial.print(row);
  if (g_sd_ready && n > 0 && n < (int)sizeof(row)) {
    fatAppendBytes(row, (uint16_t)n);
  }
}

static float adcToTempC(float raw) {
  float v = raw * (5.0f / 1023.0f);
  if (v <= 0.01f) return -50.0f;
  if (v >= 4.99f) return 200.0f;
  float r_ntc = DIV_R_DOWN * (5.0f - v) / v;
  if (r_ntc <= 1.0f) return 200.0f;
  float inv_t = (1.0f / NTC_T25_K) + (logf(r_ntc / NTC_R25) / NTC_BETA);
  return (1.0f / inv_t) - 273.15f;
}

static uint32_t dutyToOnMs(float duty) {
  if (duty <= 0.04f) return 0;
  if (duty >= 0.96f) return SSR_WINDOW_MS;
  uint32_t on_ms = (uint32_t)(duty * (float)SSR_WINDOW_MS + 0.5f);
  if (on_ms < 100) on_ms = 100;
  if (on_ms > SSR_WINDOW_MS - 100) on_ms = SSR_WINDOW_MS - 100;
  return on_ms;
}

static void updateLcd() {
  lcd.setCursor(0, 0);
  lcd.print(F("S:"));
  lcd.print((int)(g_setpoint_f + 0.5f));
  lcd.print(F("F N:"));
  if (!g_probe_in_range_now || g_fault == FAULT_PROBE_OPEN || g_fault == FAULT_PROBE_SHORT) {
    lcd.print(F("---.-F  "));
  } else {
    lcd.print(g_temp_f, 1);
    lcd.print(F("F   "));
  }

  lcd.setCursor(0, 1);
  if (g_fault == FAULT_PROBE_OPEN) {
    lcd.print(F("FLT:PROBE OPEN  "));
  } else if (g_fault == FAULT_PROBE_SHORT) {
    lcd.print(F("FLT:PROBE SHORT "));
  } else if (g_fault == FAULT_PROBE_DETACHED) {
    lcd.print(F("FLT:PROBE DETACH"));
  } else if (g_door_debounced_ajar || g_cycle_state == CYCLE_PAUSED_DOOR) {
    lcd.print(F("PAUSE:DOOR "));
    lcd.print((uint16_t)((g_cycle_rem_ms + 999) / 1000));
    lcd.print(F("s   "));
  } else if (g_cycle_state == CYCLE_RUNNING) {
    lcd.print(F("RUN T-"));
    lcd.print((uint16_t)((g_cycle_rem_ms + 999) / 1000));
    lcd.print(F("s        "));
  } else if (g_cycle_state == CYCLE_DONE) {
    lcd.print(F("DONE  CYC:"));
    lcd.print(g_cycle_duration_s);
    lcd.print(F("s   "));
  } else {
    lcd.print(F("RDY   CYC:"));
    lcd.print(g_cycle_duration_s);
    lcd.print(F("s   "));
  }
}

void setup() {
  Serial.begin(115200);

  pinMode(PIN_FAN_TACH, INPUT_PULLUP);
  pinMode(PIN_DOOR_AJAR, INPUT); // External 10k pull-up; NC to GND when closed
  pinMode(PIN_HEATER_SSR, OUTPUT);
  digitalWrite(PIN_HEATER_SSR, LOW);

  pinMode(PIN_FAN_PWM, OUTPUT);
  analogWrite(PIN_FAN_PWM, 0);

  pinMode(PIN_BTN_START, INPUT_PULLUP);
  pinMode(PIN_BTN_TIME, INPUT_PULLUP);
  pinMode(PIN_BUZZER_LED, OUTPUT);
  digitalWrite(PIN_BUZZER_LED, LOW);

  attachInterrupt(digitalPinToInterrupt(PIN_FAN_TACH), onTachPulse, FALLING);

  loadSettingsFromEeprom();

  lcd.begin(16, 2);
  lcd.clear();
  lcd.print(F("SHRINK HOOD 185F"));
  lcd.setCursor(0, 1);
  lcd.print(F("INIT...         "));

  g_sd_ready = sdMountFat32();
  if (g_sd_ready) {
    logSdEvent("BOOT_OK");
  } else {
    Serial.println(F("WARN,SD_INIT_FAIL"));
  }

  uint32_t now = millis();
  g_ssr_window_start_ms = now;
  g_last_ctrl_ms = now;
  g_last_lcd_ms = now;
}

void loop() {
  uint32_t now = millis();

  // 1. Immediate raw door & probe check every scan (faults.md: gate actions on reading in range NOW)
  bool raw_door = (digitalRead(PIN_DOOR_AJAR) == HIGH);
  if (raw_door != g_door_raw_ajar) {
    g_door_raw_ajar = raw_door;
    g_door_change_ms = now;
  }
  if ((uint32_t)(now - g_door_change_ms) >= DOOR_DEBOUNCE_MS) {
    if (g_door_debounced_ajar != g_door_raw_ajar) {
      g_door_debounced_ajar = g_door_raw_ajar;
      if (g_door_debounced_ajar) {
        if (g_cycle_state == CYCLE_RUNNING) {
          g_cycle_state = CYCLE_PAUSED_DOOR;
        }
        if (!g_door_logged_ajar) {
          logSdEvent("DOOR_AJAR");
          g_door_logged_ajar = true;
        }
      } else {
        g_door_logged_ajar = false;
        logSdEvent("DOOR_CLOSED");
      }
    }
  }

  int raw_adc = analogRead(PIN_TEMP_PROBE);
  if (raw_adc <= ADC_MIN_VALID) {
    g_probe_in_range_now = false;
    if (g_probe_bad_type != 1) {
      g_probe_bad_type = 1;
      g_probe_bad_since_ms = now;
    } else if (g_fault == FAULT_NONE && (uint32_t)(now - g_probe_bad_since_ms) >= PROBE_FAULT_DEBOUNCE_MS) {
      g_fault = FAULT_PROBE_OPEN;
      logSdEvent("FAULT_PROBE_OPEN");
    }
  } else if (raw_adc >= ADC_MAX_VALID) {
    g_probe_in_range_now = false;
    if (g_probe_bad_type != 2) {
      g_probe_bad_type = 2;
      g_probe_bad_since_ms = now;
    } else if (g_fault == FAULT_NONE && (uint32_t)(now - g_probe_bad_since_ms) >= PROBE_FAULT_DEBOUNCE_MS) {
      g_fault = FAULT_PROBE_SHORT;
      logSdEvent("FAULT_PROBE_SHORT");
    }
  } else {
    g_probe_in_range_now = true;
    g_probe_bad_type = 0;
    g_temp_c = adcToTempC((float)raw_adc);
    g_temp_f = g_temp_c * 1.8f + 32.0f;
  }

  // 2. Buttons (debounced 50 ms)
  bool start_btn = (digitalRead(PIN_BTN_START) == HIGH);
  if (start_btn != g_last_start_btn && (uint32_t)(now - g_start_btn_ms) >= 50) {
    g_last_start_btn = start_btn;
    g_start_btn_ms = now;
    if (!start_btn) { // Active LOW press
      if (g_fault != FAULT_NONE) {
        if (g_probe_in_range_now && !g_door_debounced_ajar) {
          g_fault = FAULT_NONE;
          g_detach_watch_active = false;
          g_have_prev_temp = false;
          g_hist_count = 0;
          g_pid_integral = PID_INTEGRAL_INIT;
          g_window_initialized = false;
          logSdEvent("FAULT_RESET");
        }
      } else if (!g_door_debounced_ajar) {
        if (g_cycle_state == CYCLE_IDLE || g_cycle_state == CYCLE_DONE) {
          g_cycle_rem_ms = (uint32_t)g_cycle_duration_s * 1000UL;
          g_cycle_state = CYCLE_RUNNING;
          logSdEvent("CYCLE_START");
        } else if (g_cycle_state == CYCLE_PAUSED_DOOR) {
          g_cycle_state = CYCLE_RUNNING;
          logSdEvent("CYCLE_RESUME");
        } else if (g_cycle_state == CYCLE_RUNNING) {
          g_cycle_state = CYCLE_IDLE;
          g_cycle_rem_ms = 0;
          logSdEvent("CYCLE_ABORT");
        }
      }
    }
  }

  bool time_btn = (digitalRead(PIN_BTN_TIME) == HIGH);
  if (time_btn != g_last_time_btn && (uint32_t)(now - g_time_btn_ms) >= 50) {
    g_last_time_btn = time_btn;
    g_time_btn_ms = now;
    if (!time_btn && g_cycle_state != CYCLE_RUNNING) {
      g_cycle_duration_s += 5;
      if (g_cycle_duration_s > 30) g_cycle_duration_s = 5;
      saveSettingsToEeprom();
    }
  }

  // 3. Periodic 100 ms control & timer loop
  if ((uint32_t)(now - g_last_ctrl_ms) >= CTRL_PERIOD_MS) {
    uint32_t dt_ms = now - g_last_ctrl_ms;
    float dt_s = (float)dt_ms / 1000.0f;
    g_last_ctrl_ms = now;

    // Fan RPM estimate (2 pulses per rev)
    noInterrupts();
    uint16_t pulses = g_tach_pulses;
    g_tach_pulses = 0;
    interrupts();
    g_fan_rpm = (uint16_t)((pulses * 600UL) / 2UL);
    (void)g_fan_rpm;

    // Cycle timer countdown (only when door closed and no fault)
    if (g_cycle_state == CYCLE_RUNNING) {
      if (g_door_debounced_ajar) {
        g_cycle_state = CYCLE_PAUSED_DOOR;
      } else if (!raw_door && g_fault == FAULT_NONE) {
        if (g_cycle_rem_ms <= dt_ms) {
          g_cycle_rem_ms = 0;
          g_cycle_state = CYCLE_DONE;
          g_done_beep_until_ms = now + 800;
          logSdEvent("CYCLE_DONE");
        } else {
          g_cycle_rem_ms -= dt_ms;
        }
      }
    }

    // Immediate safety inhibit if raw door ajar, raw probe out of range, or fault latched
    if (raw_door || g_door_debounced_ajar || !g_probe_in_range_now || g_fault != FAULT_NONE) {
      g_duty = 0.0f;
      g_detach_watch_active = false;
      g_have_prev_temp = false;
      g_hist_count = 0;
      g_window_initialized = false;
    } else {
      // Oversample NTC ADC 8x inside 100 ms tick for clean derivative & slew check
      uint32_t adc_sum = 0;
      for (uint8_t k = 0; k < 8; ++k) {
        adc_sum += (uint32_t)analogRead(PIN_TEMP_PROBE);
      }
      float avg_adc = (float)adc_sum / 8.0f;
      if (avg_adc <= (float)ADC_MIN_VALID || avg_adc >= (float)ADC_MAX_VALID) {
        g_probe_in_range_now = false;
        g_duty = 0.0f;
        g_window_on_ms = 0;
        g_window_initialized = false;
        g_detach_watch_active = false;
      } else {
        float temp_sample_c = adcToTempC(avg_adc);
        g_temp_c = temp_sample_c;
        g_temp_f = temp_sample_c * 1.8f + 32.0f;

        // Update 100 ms temperature ring buffer & check fast probe detachment
        bool slew_inhibit = false;
        if (g_hist_count == 0) {
          for (uint8_t k = 0; k < 4; ++k) g_hist_c[k] = temp_sample_c;
          g_hist_idx = 0;
          g_hist_count = 1;
        } else {
          g_hist_idx = (g_hist_idx + 1) & 3;
          g_hist_c[g_hist_idx] = temp_sample_c;
          if (g_hist_count < 10) g_hist_count++;
        }

        if (g_hist_count >= 5) {
          float drop_300ms = g_hist_c[(g_hist_idx + 1) & 3] - temp_sample_c;
          float drop_200ms = g_hist_c[(g_hist_idx + 2) & 3] - temp_sample_c;
          if (drop_300ms >= DETACH_SLEW_300MS_C) {
            g_fault = FAULT_PROBE_DETACHED;
            g_duty = 0.0f;
            g_detach_watch_active = false;
            logSdEvent("FAULT_PROBE_DETACHED");
          } else if (drop_200ms >= DETACH_SLEW_200MS_C) {
            slew_inhibit = true;
          }
        }

        if (g_fault != FAULT_NONE || slew_inhibit) {
          g_duty = 0.0f;
          g_window_on_ms = 0;
          g_detach_watch_active = false;
        } else {
          // Lead-compensated PID holding 185.0 F (85.0 C), compensating temp_probe.lag_s = 2.0 s
          float d_meas = 0.0f;
          if (g_have_prev_temp && dt_s > 0.01f) {
            float prev_filt = g_temp_filt_c;
            g_temp_filt_c += 0.35f * (temp_sample_c - g_temp_filt_c);
            d_meas = (g_temp_filt_c - prev_filt) / dt_s;
          } else {
            g_temp_filt_c = temp_sample_c;
          }
          g_have_prev_temp = true;

          float temp_est_c = g_temp_filt_c + 2.15f * d_meas;
          float error_est = g_setpoint_c - temp_est_c;

          const float Kp = 0.22f;
          const float Ki = 0.035f;

          float u_pre = Kp * error_est + g_pid_integral;
          if (error_est > -5.0f && error_est < 5.0f) {
            bool sat_hi = (u_pre >= 1.0f && error_est > 0.0f);
            bool sat_lo = (u_pre <= 0.0f && error_est < 0.0f);
            if (!sat_hi && !sat_lo) {
              float cand_i = g_pid_integral + Ki * error_est * dt_s;
              if (cand_i < 0.05f) cand_i = 0.05f;
              if (cand_i > 0.75f) cand_i = 0.75f;
              g_pid_integral = cand_i;
            }
          }

          float u = Kp * error_est + g_pid_integral;
          if (u < 0.0f) u = 0.0f;
          if (u > 1.0f) u = 1.0f;
          g_duty = u;

          // Cold/slow detached-probe heating-progress backup watchdog
          if (g_duty >= 0.80f && temp_sample_c < (g_setpoint_c - 10.0f)) {
            if (!g_detach_watch_active) {
              g_detach_watch_active = true;
              g_detach_start_ms = now;
              g_detach_base_temp_c = temp_sample_c;
            } else if (temp_sample_c >= g_detach_base_temp_c + DETACH_MIN_RISE_C) {
              g_detach_start_ms = now;
              g_detach_base_temp_c = temp_sample_c;
            } else if ((uint32_t)(now - g_detach_start_ms) >= DETACH_WINDOW_MS) {
              g_fault = FAULT_PROBE_DETACHED;
              g_duty = 0.0f;
              g_detach_watch_active = false;
              logSdEvent("FAULT_PROBE_DETACHED");
            }
          } else {
            g_detach_watch_active = false;
          }
        }

        if (!g_window_initialized && g_fault == FAULT_NONE && !slew_inhibit) {
          g_ssr_window_start_ms = now;
          g_window_on_ms = dutyToOnMs(g_duty);
          g_window_initialized = true;
        }
      }
    }

    // Blower fan PWM: stop when door ajar; run at 200/255 when active/cooling
    if (raw_door || g_door_debounced_ajar) {
      analogWrite(PIN_FAN_PWM, 0);
    } else if (g_fault != FAULT_NONE) {
      analogWrite(PIN_FAN_PWM, 160);
    } else {
      analogWrite(PIN_FAN_PWM, 200);
    }

    // Alert LED / Buzzer
    bool alert_on = (g_fault != FAULT_NONE) || ((int32_t)(g_done_beep_until_ms - now) > 0);
    digitalWrite(PIN_BUZZER_LED, alert_on ? HIGH : LOW);
  }

  // 4. Time-proportioned SSR output (1200 ms latched window) with unconditional raw safety gate
  bool safe_to_heat = (!raw_door && !g_door_debounced_ajar && g_probe_in_range_now && (g_fault == FAULT_NONE));
  if (!safe_to_heat) {
    digitalWrite(PIN_HEATER_SSR, LOW);
    g_window_on_ms = 0;
  } else {
    uint32_t elapsed = (uint32_t)(now - g_ssr_window_start_ms);
    if (elapsed >= SSR_WINDOW_MS) {
      g_ssr_window_start_ms += SSR_WINDOW_MS * (elapsed / SSR_WINDOW_MS);
      elapsed = now - g_ssr_window_start_ms;
      g_window_on_ms = dutyToOnMs(g_duty);
    }
    digitalWrite(PIN_HEATER_SSR, (elapsed < g_window_on_ms) ? HIGH : LOW);
  }

  // 5. Refresh LCD every 250 ms
  if ((uint32_t)(now - g_last_lcd_ms) >= 250) {
    g_last_lcd_ms = now;
    updateLcd();
  }
}
