// Both halves run against made-up switches that bounce, a cable that can garble, drop or come out, and a computer that reads the reports.
// Then the finder and the key scan run against made-up keyboards: tracks in any order, diodes, shorts, cuts.
#include <algorithm>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <deque>
#include <string>
#include <strings.h>
#include <vector>
// A Pro Micro's pins with a keyboard's switches between them: a switch lets current from `read` to `low`, or both ways without a diode.
enum { INPUT_PULLUP, OUTPUT, LOW, HIGH };
const int A0 = 18, A1 = 19, A2 = 20, A3 = 21;
struct Switch { int low, read; bool diode, down; };
struct Board {
  std::vector<Switch> sw; int low = -1; bool falls[256];   // falls: the pins that go low with the one pulled low, as current can run from them to it
  void pull(int pin) {
    low = pin; memset(falls, 0, sizeof falls); falls[pin] = true;
    for (bool more = true; more;) { more = false; for (auto &s : sw) if (s.down && falls[s.low] != falls[s.read] && (falls[s.low] || !s.diode)) more = falls[s.low] = falls[s.read] = true; }
  }
} board;
void digitalWrite(int, int) {} void delayMicroseconds(int) {}
void pinMode(int pin, int how) { if (how == OUTPUT) board.pull(pin); else if (board.low == pin) board.low = -1; }
int digitalRead(int pin) { return board.low < 0 || !board.falls[pin]; }
#define F(x) x
struct { std::string said; void print(const char *t) { said += t; } void print(char c) { said += c; } void print(int n) { said += std::to_string(n); } void println(const char *t = "") { said += t; said += '\n'; } } Serial;
struct { uint8_t b[1024]; template <class T> void get(int, T &t) { memcpy(&t, b, sizeof t); } template <class T> void put(int, const T &t) { memcpy(b, &t, sizeof t); } } EEPROM;
#include "firmware/finder/finder_core.h"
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

// ---------------------------------------------------------------- the finder, and the keyboard with the table it found
namespace by_hand_left {
#include "firmware/left/wires.h"
static_assert(pins_ok(WIRES, LEFT_CORD) && pairs_ok(WIRES), "");
}
namespace by_hand_right {
#include "firmware/right/wires.h"
static_assert(pins_ok(WIRES, RIGHT_CORD) && pairs_ok(WIRES), "");
}
#define REST_NC {NC, NC, NC, NC, NC, NC, NC, NC}, {NC, NC, NC, NC, NC, NC, NC, NC}, {NC, NC, NC, NC, NC, NC, NC, NC}, {NC, NC, NC, NC, NC, NC, NC, NC}, {NC, NC, NC, NC, NC, NC, NC, NC}
constexpr Wire ON_CORD[ROWS][COLS] = {{{2, 0}, NC, NC, NC, NC, NC, NC, NC}, REST_NC}, TWICE[ROWS][COLS] = {{{2, 8}, {2, 9}, {2, 8}, NC, NC, NC, NC, NC}, REST_NC}, SHORT[ROWS][COLS] = {{{2, 8}}};
struct Donor {   // one half of a made-up keyboard: every key on its own crossing of two tracks, the tracks on pins in any order
  char half; int spot[KEYS];   // each key's switch in board.sw, -1 for none
  Donor(char h, int rows, int cols, bool stripe_on_cols, bool use_cord) : half(h) {
    std::vector<int> pins; for (uint8_t p : PINS) if (use_cord || p != (h == 'L' ? LEFT_CORD : RIGHT_CORD)) pins.push_back(p);
    std::vector<int> cross; for (int i = 0; i < rows * cols; i++) cross.push_back(i);
    auto mix = [](std::vector<int> &v) { for (size_t i = v.size(); i > 1; i--) std::swap(v[i - 1], v[rand() % i]); };
    mix(pins); mix(cross); board = Board(); int n = 0;
    for (int k = 0; k < KEYS; k++) { spot[k] = -1; if (!(h == 'L' ? LEFT_KEYS : RIGHT_KEYS)[k / COLS][k % COLS]) continue;
      int r = pins[cross[n] / cols], c = pins[rows + cross[n] % cols]; n++; spot[k] = board.sw.size(); board.sw.push_back(stripe_on_cols ? Switch{c, r, true, false} : Switch{r, c, true, false}); }
  }
};
struct Person {   // does what the finder says, with switches that bounce
  Finder f; Donor &d; Person(Donor &d) : d(d) { Serial.said.clear(); f.begin(); type(d.half == 'L' ? "left" : "right"); }
  void wait(int ms) { while (ms--) f.step(1); }
  void type(const char *t) { while (*t) f.typed(*t++); f.typed('\n'); wait(30); }
  void set(int k, bool on) { if (d.spot[k] < 0) return; bool &x = board.sw[d.spot[k]].down; for (int i = 0; i < 5; i++) { x = rand() & 1; f.step(1); } x = on; }
  void press(int k) { set(k, true); wait(60); set(k, false); wait(60); }
  void all() { for (int i = 0; i < 200 && f.key != NOBODY; i++) { int k = f.key, tries = 0; while (f.key == k && tries++ < 2) press(k); if (f.key == k) type("skip"); } }
  bool said(const char *t) { return Serial.said.find(t) != std::string::npos; }
};
int key_named(char half, const char *n) { Finder f; f.s.half = half; char o[12]; for (int k = 0; k < KEYS; k++) if (f.exists(k)) { f.name(k, o); if (!strcmp(o, n)) return k; } printf("no key %s\n", n); exit(1); }
// The keyboard's own scan with a table: every key alone, then ten held, many times. How many times it was wrong.
int misread(Table &t, Donor &d) {
  int wrong = 0; auto check = [&](std::vector<int> held) { uint8_t want[ROWS] = {}, raw[ROWS]; for (int k : held) { board.sw[d.spot[k]].down = true; want[k / COLS] |= 1 << k % COLS; } read_keys(t, raw); wrong += memcmp(raw, want, ROWS) != 0; for (int k : held) board.sw[d.spot[k]].down = false; };
  std::vector<int> keys; for (int k = 0; k < KEYS; k++) if (d.spot[k] >= 0) keys.push_back(k);
  for (int k : keys) check({k});
  for (int i = 0; i < 200; i++) { for (size_t j = keys.size(); j > 1; j--) std::swap(keys[j - 1], keys[rand() % j]); check(std::vector<int>(keys.begin(), keys.begin() + 10)); }
  return wrong;
}
int misread(Finder &f, Donor &d) { Wire t[ROWS][COLS]; memcpy(t, f.s.now, sizeof t); return misread(t, d); }
void finder_tests() {
  int right = 0, runs = 0; bool compiles = true;
  for (char h : {'L', 'R'}) for (int way = 0; way < 2; way++) for (int i = 0; i < 100; i++) {
    int rows = 4 + rand() % 8, cols = 17 - rows;
    memset(EEPROM.b, 0xFF, sizeof EEPROM.b); Donor d(h, rows, cols, way, false); Person p(d); p.all(); runs++;
    Wire t[ROWS][COLS]; memcpy(t, p.f.s.now, sizeof t); compiles &= pins_ok(t, h == 'L' ? LEFT_CORD : RIGHT_CORD) && pairs_ok(t);
    right += p.said("READY.") && !p.said("NOT READY") && !misread(p.f, d);
  }
  printf("      %d scrambled keyboards of up to 17 tracks, half of them with the diodes the other way round\n", runs);
  ok(right == runs && compiles, "the finder's table reads every key alone and any ten together, for all of them");
  for (bool full = false; !full;) { Donor d('L', 9, 9, false, true); std::vector<int> used(22); for (auto &w : board.sw) used[w.low] = used[w.read] = 1; full = std::count(used.begin(), used.end(), 1) == 18; if (!full) continue;
    Person p(d); p.all(); ok(p.said("uses 18 tracks") && p.said("Give up the track on pin") && p.said("NOT READY"), "eighteen tracks are one too many: it says which to give up"); }
  { Donor d('L', 6, 8, false, false); int esc = key_named('L', "Esc"), f1 = key_named('L', "F1"), w = key_named('L', "W"); Person p(d);
    p.press(esc); p.press(esc); bool asked = p.said("That is what Esc gave. Press F1 (again)") && p.f.key == f1; p.press(f1); ok(asked && p.f.key == f1 + 1, "a key pressed twice is noticed, and the next one is asked for again");
    p.type("esc"); bool redo = p.f.key == esc; p.press(esc); p.type("go"); ok(redo && p.f.key == f1 + 1, "a key can be done again by its name");
    p.type("skip"); ok(p.f.key == f1 + 2, "a key can be left out"); p.wait(16000); ok(p.said("F3: nothing yet"), "no contact: it says so after fifteen seconds");
    board.sw[d.spot[esc]].down = board.sw[d.spot[w]].down = true; p.wait(60); ok(p.said("press one key only") && p.f.key == f1 + 2, "two keys at once are refused");
    board.sw[d.spot[esc]].down = board.sw[d.spot[w]].down = false; p.wait(60);
    board.sw.push_back({3, 9, false, true}); p.wait(4000); ok(p.said("Pins 3 and 9 are joined, and no key should be down"), "a short is named by its two pins"); board.sw.back().down = false; p.wait(60);
    p.all(); ok(p.said("F2: not found.") && p.said("NOT READY"), "a key left out is in the result");
    Person again(d); ok(again.said("Press Esc"), "choosing a half starts afresh");  }
  { Donor d('R', 7, 9, true, false); int y = key_named('R', "Y"), u = key_named('R', "U"), i = key_named('R', "I"); board.sw[d.spot[y]].diode = false;
    std::swap(board.sw[d.spot[i]].low, board.sw[d.spot[i]].read); auto was = board.sw[d.spot[u]]; board.sw[d.spot[u]] = board.sw[d.spot[key_named('R', "H")]]; Person p(d); p.all();
    ok(p.said("Y: no diode"), "a missing diode is named"); ok(p.said("U and H: the same two pins"), "two keys on one pair are named"); ok(p.said("do not all point the same way"), "a diode put in the wrong way round is noticed");
    board.sw[d.spot[u]] = was; board.sw[d.spot[y]].diode = true; std::swap(board.sw[d.spot[i]].low, board.sw[d.spot[i]].read); Serial.said.clear();
    for (const char *n : {"y", "u", "i", "h"}) { p.type(n); p.all(); } ok(p.said("READY.") && !misread(p.f, d), "mended and pressed again, the table is right"); }
  { Donor d('L', 6, 8, false, false); Person p(d); p.all(); Finder::Saved whole = p.f.s; Serial.said.clear();
    int lost[] = {key_named('L', "T"), key_named('L', "G")}; for (int k : lost) board.sw[d.spot[k]].low = 200 + k;   // the saw took their row track: a track on no pin
    p.f.begin(); p.type("cut"); p.all(); bool named = p.said("T: lost in the cut. It was on pins") && p.said("G: lost in the cut") && p.said("still reaches") && !p.said("R: lost");
    ok(named && p.said("NOT READY"), "after the cut (and a restart) it names the keys a broken track lost, their pins and the neighbours to meter to");
    for (int k : lost) board.sw[d.spot[k]].low = whole.now[k].low; Serial.said.clear(); p.type("go"); p.all(); ok(p.said("READY.") && !p.said("NOT") && !misread(p.f, d), "with the wire across, go finds them and the table is right"); }
  { Donor d('L', 6, 8, false, false); Person p(d); int on0 = d.spot[0], from = board.sw[on0].low; for (auto &s : board.sw) if (s.low == from) s.low = 0; p.all();
    bool told = p.said("The cord needs pin 0: move its wire to pin"); for (auto &s : board.sw) if (s.low == 0) s.low = from; Serial.said.clear(); p.type("go"); p.all(); ok(told && p.said("READY.") && !p.said("NOT") && !misread(p.f, d), "a track on the cord's pin has to move, and is found again where it went"); }
  { Donor d('L', 6, 8, false, false); Person p(d); p.all(); Wire &a = p.f.s.now[0], &b = p.f.s.now[1]; std::swap(a, b); ok(misread(p.f, d) > 0, "a table with two keys exchanged is caught");
    std::swap(a, b); for (auto &w : p.f.s.now) std::swap(w.low, w.read); ok(misread(p.f, d) > 0, "a table with the diodes the wrong way round is caught"); ok(misread(by_hand_left::WIRES, d) > 0, "the hand-wired table on a factory board is caught"); }
  ok(!pins_ok(ON_CORD, LEFT_CORD) && pins_ok(ON_CORD, RIGHT_CORD) && pins_ok(TWICE, LEFT_CORD) && !pairs_ok(TWICE) && !pins_ok(SHORT, LEFT_CORD), "a table that uses the cord's pin, or one pair twice, or is cut short, does not compile");
}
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
  finder_tests();
  printf(bad ? "%d FAILED\n" : "all passed\n", bad); return bad != 0;
}
