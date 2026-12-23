// The part of the split keyboard that does not touch the chip: debouncing, the link between the halves, the USB report.
// Plain C++ so that the same code runs in the sketch and in the tests on a computer.
#pragma once
#include <stdint.h>
#include <string.h>
const uint8_t ROWS = 6, COLS = 8;
const uint8_t SETTLE_MS = 5;    // a key must hold still this long to count, pressed or let go
const uint8_t SEND_MS = 4;      // the far half sends its whole state this often, changed or not
const uint8_t LOST_MS = 25;     // no good message for this long: let go of every far key
const uint8_t FRAME = 10;       // 0xA5, sequence, six rows, two bytes of checksum: one byte let a bad cable type by itself
const uint8_t REPORT = 1 + 15;  // modifiers, then one bit for each key 0 to 119

struct Matrix {
  uint8_t now[ROWS], seen[ROWS]; uint8_t since[ROWS][COLS];
  void clear() { memset(this, 0, sizeof *this); }
  void scan(const uint8_t raw[ROWS], uint8_t ms) {   // ms since the last call, small
    for (uint8_t r = 0; r < ROWS; r++) for (uint8_t c = 0; c < COLS; c++) {
      uint8_t b = 1 << c;
      if ((raw[r] ^ seen[r]) & b) { seen[r] ^= b; since[r][c] = 0; }
      else if (since[r][c] < 250) since[r][c] += ms;
      if (since[r][c] >= SETTLE_MS) now[r] = (now[r] & ~b) | (seen[r] & b);
    }
  }
};
inline uint16_t crc16(const uint8_t *p, uint8_t n) {  // CCITT
  uint16_t c = 0xFFFF;
  while (n--) { c ^= (uint16_t)*p++ << 8; for (uint8_t i = 0; i < 8; i++) c = c & 0x8000 ? (c << 1) ^ 0x1021 : c << 1; }
  return c;
}
inline void pack(uint8_t out[FRAME], uint8_t seq, const uint8_t rows[ROWS]) {
  out[0] = 0xA5; out[1] = seq; memcpy(out + 2, rows, ROWS); uint16_t c = crc16(out + 1, 7); out[8] = c >> 8; out[9] = c & 0xFF;
}
struct Link {
  uint8_t buf[FRAME], n, rows[ROWS]; uint16_t quiet;
  void clear() { memset(this, 0, sizeof *this); quiet = LOST_MS; }
  void byte(uint8_t b) {
    if (n == FRAME) { memmove(buf, buf + 1, --n); }
    buf[n++] = b;
    if (n == FRAME && buf[0] == 0xA5 && (uint16_t)(buf[8] << 8 | buf[9]) == crc16(buf + 1, 7)) { memcpy(rows, buf + 2, ROWS); quiet = 0; n = 0; }
  }
  void tick(uint8_t ms) { if (quiet < 1000) quiet += ms; if (quiet >= LOST_MS) memset(rows, 0, ROWS); }
};
// USB key numbers (HID usage page 7). FN is ours: held, it turns keys into those a compact right half has no room for.
const uint8_t FN = 0xFF, __ = 0;
const uint8_t LEFT_KEYS[ROWS][COLS] = {
  {0x29, 0x3A, 0x3B, 0x3C, 0x3D, __, __, __}, {0x35, 0x1E, 0x1F, 0x20, 0x21, 0x22, 0x23, __}, {0x2B, 0x14, 0x1A, 0x08, 0x15, 0x17, __, __},
  {0x39, 0x04, 0x16, 0x07, 0x09, 0x0A, __, __}, {0xE1, 0x1D, 0x1B, 0x06, 0x19, 0x05, __, __}, {0xE0, 0xE3, 0xE2, 0x2C, __, __, __, __}};
const uint8_t RIGHT_KEYS[ROWS][COLS] = {
  {0x3E, 0x3F, 0x40, 0x41, 0x42, 0x43, 0x44, 0x45}, {0x24, 0x25, 0x26, 0x27, 0x2D, 0x2E, 0x2A, __}, {0x1C, 0x18, 0x0C, 0x12, 0x13, 0x2F, 0x30, 0x31},
  {0x0B, 0x0D, 0x0E, 0x0F, 0x33, 0x34, 0x28, __}, {0x11, 0x10, 0x36, 0x37, 0x38, 0xE5, __, __}, {0x2C, 0xE6, 0xE7, FN, 0xE4, __, __, __}};
// The names on the caps, in the same places: what the finder asks for.
const char *const LEFT_NAMES[ROWS] = {"Esc F1 F2 F3 F4", "` 1 2 3 4 5 6", "Tab Q W E R T", "Caps A S D F G", "LShift Z X C V B", "LCtrl LWin LAlt Space"};
const char *const RIGHT_NAMES[ROWS] = {"F5 F6 F7 F8 F9 F10 F11 F12", "7 8 9 0 - = Backspace", "Y U I O P [ ] \\", "H J K L ; ' Enter", "N M , . / RShift", "Space RAlt RWin Menu RCtrl"};
// How the switches are wired is in wires.h: for each key the pin to pull low and the pin to read, which follows it while the key is down
// (the diode's stripe is on `low`'s side). So it does not matter which tracks are rows, which are columns, or in what order they are soldered.
struct Wire { uint8_t low, read; };
const uint8_t NONE = 255; constexpr Wire NC = {NONE, NONE};
const uint8_t PINS[] = {0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 14, 15, 16, 18, 19, 20, 21}, N_PINS = sizeof PINS;   // all a Pro Micro has; 18 to 21 are A0 to A3
const uint8_t LEFT_CORD = 0, RIGHT_CORD = 1;   // the cord's data wire: the left half listens on RX, the right half talks on TX. The other 17 are free for tracks
// Tables that cannot be right do not compile: a pin the board or the cord has no room for, or two keys on one pair.
typedef const Wire Table[ROWS][COLS];
constexpr Wire at(Table &t, uint8_t i) { return t[i / COLS][i % COLS]; }
constexpr bool usable(uint8_t p, uint8_t cord) { return p != cord && (p <= 10 || (p >= 14 && p <= 16) || (p >= 18 && p <= 21)); }
constexpr bool pins_ok(Table &t, uint8_t cord, uint8_t i = 0) {
  return i == ROWS * COLS || (((at(t, i).low == NONE && at(t, i).read == NONE) || (usable(at(t, i).low, cord) && usable(at(t, i).read, cord) && at(t, i).low != at(t, i).read)) && pins_ok(t, cord, i + 1));
}
constexpr bool alone(Table &t, uint8_t i, uint8_t j) { return j == ROWS * COLS || (!(at(t, i).low == at(t, j).low && at(t, i).read == at(t, j).read) && alone(t, i, j + 1)); }
constexpr bool pairs_ok(Table &t, uint8_t i = 0) { return i == ROWS * COLS || ((at(t, i).low == NONE || alone(t, i, i + 1)) && pairs_ok(t, i + 1)); }
inline uint8_t with_fn(uint8_t k) {
  switch (k) { case 0x0C: return 0x52; case 0x0D: return 0x50; case 0x0E: return 0x51; case 0x0F: return 0x4F;  // I J K L: up left down right
    case 0x18: return 0x4A; case 0x12: return 0x4D; case 0x13: return 0x4B; case 0x33: return 0x4E; case 0x2A: return 0x4C; }  // U O P ; Bksp: home end pgup pgdn delete
  return k;
}
struct Keys {   // which key each switch sent when it went down, so letting go of Fn first leaves nothing stuck
  uint8_t sent[2][ROWS][COLS];
  void clear() { memset(this, 0, sizeof *this); }
  void report(const uint8_t left[ROWS], const uint8_t right[ROWS], uint8_t out[REPORT]) {
    const uint8_t *half[2] = {left, right}; const uint8_t (*map[2])[COLS] = {LEFT_KEYS, RIGHT_KEYS};
    bool fn = false; memset(out, 0, REPORT);
    for (uint8_t h = 0; h < 2; h++) for (uint8_t r = 0; r < ROWS; r++) for (uint8_t c = 0; c < COLS; c++) if ((half[h][r] >> c & 1) && map[h][r][c] == FN) fn = true;
    for (uint8_t h = 0; h < 2; h++) for (uint8_t r = 0; r < ROWS; r++) for (uint8_t c = 0; c < COLS; c++) {
      uint8_t k = map[h][r][c], &s = sent[h][r][c];
      if (!(half[h][r] >> c & 1) || !k || k == FN) { s = 0; continue; }
      if (!s) s = fn ? with_fn(k) : k;
      if (s >= 0xE0) out[0] |= 1 << (s - 0xE0); else out[1 + s / 8] |= 1 << (s % 8);
    }
  }
};
