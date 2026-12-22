// Both halves run against made-up switches that bounce, a cable that can garble, drop or come out, and a computer that reads the reports.
#include "firmware/split_core.h"
#include <cstdio>
#include <cstdlib>
#include <deque>
#include <vector>
struct World {
  bool want[2][ROWS][COLS] = {}; int bounce[2][ROWS][COLS] = {}; Matrix m[2]; Link link; Keys keys; std::deque<std::pair<int, uint8_t>> wire;
  bool cable = true; double garble = 0; int t = 0, sent = 0; uint8_t seq = 0, out[REPORT] = {}; std::vector<std::vector<uint8_t>> log;
  World() { m[0].clear(); m[1].clear(); link.clear(); keys.clear(); }
  void press(int h, int r, int c, bool on) { want[h][r][c] = on; bounce[h][r][c] = 4; }   // contacts chatter for 4 ms
  void step() {
    t++;
    for (int h = 0; h < 2; h++) { uint8_t raw[ROWS] = {}; for (int r = 0; r < ROWS; r++) for (int c = 0; c < COLS; c++) { int &b = bounce[h][r][c]; bool v = want[h][r][c]; if (b) { b--; if (b) v = rand() & 1; } if (v) raw[r] |= 1 << c; } m[h].scan(raw, 1); }
    if (t - sent >= SEND_MS) { sent = t; uint8_t f[FRAME]; pack(f, seq++, m[1].now); for (int i = 0; i < FRAME; i++) { uint8_t b = f[i]; if (rand() < garble * RAND_MAX) b ^= 1 << (rand() & 7); if (cable && !(rand() < garble / 4 * RAND_MAX)) wire.push_back({t + 1, b}); } }
    while (!wire.empty() && wire.front().first <= t) { if (cable) link.byte(wire.front().second); wire.pop_front(); }
    link.tick(1); uint8_t o[REPORT]; keys.report(m[0].now, link.rows, o); if (memcmp(o, out, REPORT)) { memcpy(out, o, REPORT); log.push_back(std::vector<uint8_t>(o, o + REPORT)); }
  }
  void run(int ms) { while (ms--) step(); }
  bool down(int k) { return k >= 0xE0 ? out[0] >> (k - 0xE0) & 1 : out[1 + k / 8] >> (k % 8) & 1; }
  int held() { int n = 0; for (int i = 0; i < REPORT; i++) n += __builtin_popcount(out[i]); return n; }
};
int bad = 0; void ok(bool v, const char *what) { printf("%s  %s\n", v ? "pass" : "FAIL", what); bad += !v; }
int main() {
  bool each = true, once = true; int slow_on = 0, slow_off = 0, n = 0;
  for (int h = 0; h < 2; h++) for (int r = 0; r < ROWS; r++) for (int c = 0; c < COLS; c++) { int k = (h ? RIGHT_KEYS : LEFT_KEYS)[r][c]; if (!k || k == FN) continue; n++;
    for (int go = 0; go < 20; go++) { World w; w.run(40 + go); w.press(h, r, c, true); int a = 0; while (!w.down(k) && a < 200) { w.step(); a++; } w.run(60); each &= w.down(k) && w.held() == 1;
      w.press(h, r, c, false); int b = 0; while (w.down(k) && b < 200) { w.step(); b++; } w.run(60); once &= w.log.size() == 2 && w.held() == 0; if (a > slow_on) slow_on = a; if (b > slow_off) slow_off = b; } }
  printf("      %d keys, 20 presses each; slowest press %d ms, slowest release %d ms\n", n, slow_on, slow_off);
  ok(each, "every key sends itself and nothing else"); ok(once, "one press is one letter, with bouncing contacts"); ok(slow_off <= 50, "a key stops within 50 ms");
  { World w; w.run(50); w.press(0, 4, 0, true); w.run(30); w.press(1, 2, 0, true); w.run(30); ok(w.down(0xE1) && w.down(0x1C) && w.held() == 2, "left Shift with right Y gives a capital Y"); }
  { World w; w.run(50); int want = 0; for (int c = 0; c < 6; c++) { w.press(0, 3, c, true); w.press(1, 3, c, true); want += 2; } w.run(40); ok(w.held() == want, "twelve keys held together all register, no extras"); }
  { World w; w.run(50); w.press(1, 2, 0, true); w.press(0, 3, 1, true); w.run(40); w.cable = false; w.run(50); ok(!w.down(0x1C) && w.down(0x04), "cable out: the right half's keys let go within 50 ms, the left half still works");
    w.press(1, 2, 0, false); w.run(30); w.cable = true; w.run(60); ok(!w.down(0x1C), "cable back in: nothing comes back by itself"); }
  { World w; w.garble = 0.02; w.run(50); bool ghost = false; for (int i = 0; i < 3600000; i++) { w.step(); ghost |= w.held() > 0; } ok(!ghost, "an hour on a bad cable (1 byte in 50 garbled): no key appears by itself"); }
  { World w; w.garble = 0.005; w.run(50); w.press(1, 2, 0, true); w.run(60); size_t was = w.log.size(); w.run(60000); ok(w.log.size() == was && w.down(0x1C), "a key held for a minute on a poor cable never flickers"); }
  { World w; w.run(50); w.press(1, 5, 3, true); w.run(30); w.press(1, 2, 2, true); w.run(30); bool up = w.down(0x52); w.press(1, 5, 3, false); w.run(30); bool still = w.down(0x52) && !w.down(0x0C); w.press(1, 2, 2, false); w.run(30); ok(up && still && !w.held(), "Fn with I is the up arrow, and letting go of Fn first leaves nothing stuck"); }
  printf(bad ? "%d FAILED\n" : "all passed\n", bad); return bad != 0;
}
