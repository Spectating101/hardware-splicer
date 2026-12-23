// The finder's thinking: asks for one key after another and works out which two pins each one joins, and which way its diode lets current through.
// It touches the chip only through split_pins.h, Serial and EEPROM, so test_core.cpp can run it on a computer with made-up keyboards.
#pragma once
#include "split_pins.h"
const uint8_t KEYS = ROWS * COLS, NOBODY = 255, STEADY_MS = 20, FREE_PINS = N_PINS - 1;

struct Finder {
  struct Saved { uint8_t mark; char half; Wire now[KEYS], before[KEYS]; bool bare[KEYS]; } s;   // kept in EEPROM: you can unplug, solder and go on
  struct Seen { uint8_t pairs; Wire w; bool both; } was;                                       // what is joined at this moment
  uint8_t key, same; bool ready, told; uint16_t steady, silent; char line[12]; uint8_t len;      // key: the one asked for. ready: all keys were up since the last press

  bool exists(uint8_t k) { return (s.half == 'L' ? LEFT_KEYS : RIGHT_KEYS)[k / COLS][k % COLS]; }
  bool found(uint8_t k) { return s.now[k].low != NONE; }
  uint8_t low(uint8_t k) { return s.now[k].low; }
  uint8_t read(uint8_t k) { return s.now[k].read; }
  bool on(Wire w, uint8_t pin) { return w.low == pin || w.read == pin; }
  bool clash(uint8_t a, uint8_t b) {   // two keys on one pair; a key without a diode takes the pair both ways round
    return a != b && found(a) && found(b) && ((low(a) == low(b) && read(a) == read(b)) || ((s.bare[a] || s.bare[b]) && low(a) == read(b) && read(a) == low(b)));
  }
  uint8_t keys_on(uint8_t pin) { uint8_t n = 0; for (uint8_t k = 0; k < KEYS; k++) n += found(k) && on(s.now[k], pin); return n; }
  void name(uint8_t k, char out[12]) {   // the n-th word of its row
    const char *p = (s.half == 'L' ? LEFT_NAMES : RIGHT_NAMES)[k / COLS]; for (uint8_t n = k % COLS; n; p++) n -= *p == ' ';
    while (*p && *p != ' ') *out++ = *p++;
    *out = 0;
  }
  void say_key(uint8_t k) { char n[12]; name(k, n); Serial.print(n); }
  void say_pin(uint8_t p) { if (p == NONE) { Serial.print(F("?")); return; } if (p >= 18) { Serial.print(F("A")); p -= 18; } Serial.print(p); }
  void say_wire(Wire w) { say_pin(w.low); Serial.print(F(" and ")); say_pin(w.read); }
  void say_keys_on(uint8_t pin) { for (uint8_t k = 0; k < KEYS; k++) if (found(k) && on(s.now[k], pin)) { Serial.print(F(" ")); say_key(k); } }

  void clear(char half) { s.mark = 0x5B; s.half = half; for (uint8_t k = 0; k < KEYS; k++) { s.now[k] = s.before[k] = NC; s.bare[k] = false; } }
  void begin() {
    memset(&was, 0, sizeof was); key = same = NOBODY; ready = told = false; steady = silent = len = 0;
    EEPROM.get(0, s); if (s.mark != 0x5B || (s.half != 'L' && s.half != 'R')) clear('L');
    help(); ask_from(0);
  }
  void help() {
    Serial.print(F("\nKey finder, for the ")); Serial.print(s.half == 'L' ? F("LEFT") : F("RIGHT")); Serial.println(F(" half. Type, then Enter:\n"
      "  left, right  start again for that half\n  skip         leave this key out\n  esc, f1, ... ask for that key again\n  go           ask for every key not found yet\n"
      "  cut          the board has been cut: ask for every key again and say what the saw broke\n  table        print the result\n"));
  }
  void ask_from(uint8_t k) { while (k < KEYS && (!exists(k) || found(k))) k++; if (k < KEYS) ask(k); else { key = NOBODY; report(); } }
  void ask(uint8_t k) { key = k; same = NOBODY; silent = 0; Serial.print(F("Press ")); say_key(k); Serial.println(); }

  // ---------- typed words
  void typed(char c) { silent = 0; if (c == '\n' || c == '\r') word(); else if (len < sizeof line - 1) line[len++] = c; }
  void word() {
    if (!len) return;
    line[len] = 0; len = 0;
    if (!strcasecmp(line, "left") || !strcasecmp(line, "right")) { clear(line[0] == 'l' || line[0] == 'L' ? 'L' : 'R'); EEPROM.put(0, s); help(); ask_from(0); }
    else if (!strcasecmp(line, "go")) ask_from(0);
    else if (!strcasecmp(line, "table")) report();
    else if (!strcasecmp(line, "skip")) { if (key != NOBODY) ask_from(key + 1); }
    else if (!strcasecmp(line, "cut")) { for (uint8_t k = 0; k < KEYS; k++) { if (found(k)) s.before[k] = s.now[k]; s.now[k] = NC; s.bare[k] = false; } EEPROM.put(0, s); ask_from(0); }
    else {
      for (uint8_t k = 0; k < KEYS; k++) if (exists(k)) { char n[12]; name(k, n); if (!strcasecmp(line, n)) { s.now[k] = NC; s.bare[k] = false; ask(k); return; } }
      help();
    }
  }

  // ---------- the pins
  Seen look() {   // pull each pin low in turn: every other pin that follows is joined to it, and current runs from that one to the pulled one
    Seen x = {0, NC, false};
    for (uint8_t a = 0; a < N_PINS; a++) {
      pull(PINS[a]);
      for (uint8_t b = 0; b < N_PINS; b++) if (a != b && !digitalRead(PINS[b])) {
        if (x.pairs == 1 && x.w.low == PINS[b] && x.w.read == PINS[a]) x.both = true;
        else { if (!x.pairs) x.w = {PINS[a], PINS[b]}; if (x.pairs < 9) x.pairs++; }
      }
      let_go(PINS[a]);
    }
    return x;
  }
  void step(uint8_t ms) {
    if (len && (silent += ms) > 300) word();   // a serial monitor set to send no line ending
    Seen x = look();
    if (memcmp(&x, &was, sizeof x)) { was = x; steady = 0; told = false; return; }
    if (steady < 60000) steady += ms;
    if (steady < STEADY_MS) return;
    if (!x.pairs) {
      ready = true;
      if (key != NOBODY && !len && silent < 60000 && (silent += ms) >= 15000) {
        silent = 60000; say_key(key); Serial.println(F(": nothing yet. One of its two tracks has no wire on a pin, or is broken, or its diode or switch is dead. Type skip to go on."));
      }
    } else if (ready) { ready = false; pressed(x); }
    else if (steady >= 3000 && !told) {
      told = true; Serial.print(F("Pins ")); say_wire(x.w); Serial.println(F(" are joined, and no key should be down. Let go. If you are not pressing anything it is a short, two wires on one track "
        "(take one off), or a part still on the board. Nothing else can be found until it is gone."));
    }
  }
  void pressed(Seen x) {
    if (x.pairs > 1) { Serial.println(F("More than two pins are joined: press one key only, by itself.")); return; }
    uint8_t other = NOBODY; for (uint8_t k = 0; k < KEYS; k++) if (k != key && found(k) && ((low(k) == x.w.low && read(k) == x.w.read) || ((x.both || s.bare[k]) && low(k) == x.w.read && read(k) == x.w.low))) other = k;
    if (key == NOBODY) { Serial.print(F("That joins pins ")); say_wire(x.w); if (other != NOBODY) { Serial.print(F(": ")); say_key(other); } Serial.println(); return; }
    if (other != NOBODY && same != other) {   // pressed the last key again, or really two keys on one pair? The same answer twice settles it
      same = other; Serial.print(F("That is what ")); say_key(other); Serial.print(F(" gave. Press ")); say_key(key); Serial.println(F(" (again)")); silent = 0; return;
    }
    s.now[key] = x.w; s.bare[key] = x.both; EEPROM.put(0, s);
    say_key(key); Serial.print(F(": pins ")); say_wire(x.w);
    if (x.both) Serial.println(F(", NO DIODE")); else { Serial.print(F(", stripe on ")); say_pin(x.w.low); Serial.println(); }
    ask_from(key + 1);
  }

  // ---------- the result
  void report() {
    uint8_t cord = s.half == 'L' ? LEFT_CORD : RIGHT_CORD, tracks = 0, spare = NONE, fewest = NONE, all = 0, got = 0; bool good = true, unknown = false;
    for (uint8_t i = 0; i < N_PINS; i++) {
      uint8_t n = keys_on(PINS[i]); tracks += n > 0; if (!n && PINS[i] != cord) spare = PINS[i];
      if (n && (fewest == NONE || n < keys_on(fewest))) fewest = PINS[i];
    }
    Serial.println(F("\n----------"));
    for (uint8_t k = 0; k < KEYS; k++) if (exists(k)) {
      all++; got += found(k);
      if (!found(k)) { good = false; missing(k); unknown |= s.before[k].low == NONE; }
      if (s.bare[k]) { good = false; say_key(k); Serial.println(F(": no diode, or a dead one. It types, but with other keys held it can type a wrong one. Fit a 1N4148 and type its name.")); }
      for (uint8_t j = 0; j < k; j++) if (clash(j, k)) { good = false; say_key(j); Serial.print(F(" and ")); say_key(k); Serial.println(F(": the same two pins. One was pressed for the other (type its name), or two tracks touch.")); }
    }
    for (uint8_t i = 0; i < N_PINS; i++) {   // a bare key has no direction of its own, so it does not count here
      uint8_t p = PINS[i], as_low = 0, as_read = 0; for (uint8_t k = 0; k < KEYS; k++) if (found(k) && !s.bare[k]) { as_low += low(k) == p; as_read += read(k) == p; }
      if (as_low && as_read) { good = false; Serial.print(F("Pin ")); say_pin(p); Serial.print(F(": the diodes of")); say_keys_on(p); Serial.println(F(" do not all point the same way. Turn the odd one, or three keys held can type a fourth.")); }
    }
    if (unknown) { Serial.print(F("Pins no key has used:")); for (uint8_t i = 0; i < N_PINS; i++) if (!keys_on(PINS[i])) { Serial.print(F(" ")); say_pin(PINS[i]); } Serial.println(F(". Put them on the tracks of the keys not found, then type go.")); }
    if (tracks > FREE_PINS) {
      good = false; Serial.print(F("This half uses 18 tracks and the cord needs one pin. Give up the track on pin ")); say_pin(fewest); Serial.print(F(": lift the legs of")); say_keys_on(fewest);
      Serial.println(F(" off it and wire each to a track where that makes a pair no other key has."));
    } else if (keys_on(cord)) {
      good = false; Serial.print(F("The cord needs pin ")); say_pin(cord); Serial.print(F(": move its wire to pin ")); say_pin(spare); Serial.print(F(", then type go and press again:")); say_keys_on(cord); Serial.println();
      for (uint8_t k = 0; k < KEYS; k++) if (on(s.now[k], cord)) { s.now[k] = NC; s.bare[k] = false; got--; }
      EEPROM.put(0, s);
    }
    Serial.print(got); Serial.print(F(" of ")); Serial.print(all); Serial.print(F(" keys on ")); Serial.print(tracks); Serial.print(F(" tracks. ")); Serial.println(good ? F("READY.") : F("NOT READY: see above."));
    table(good);
  }
  void missing(uint8_t k) {
    say_key(k); Wire b = s.before[k];
    if (b.low == NONE) { Serial.println(F(": not found.")); return; }
    Serial.print(F(": lost in the cut. It was on pins ")); say_wire(b);
    for (uint8_t i = 0; i < 2; i++) {   // a neighbour that still works on each of its two tracks
      uint8_t p = i ? b.read : b.low, j = 0; while (j < KEYS && !(found(j) && on(s.now[j], p))) j++;
      Serial.print(F("; pin ")); say_pin(p); if (j < KEYS) { Serial.print(F(" still reaches ")); say_key(j); } else Serial.print(F(" reaches no key now"));
    }
    Serial.println(F(". Meter from its legs to those: the track that does not beep needs a wire across."));
  }
  void table(bool good) {
    Serial.print(F("Copy everything from the next line to }; over firmware/")); Serial.print(s.half == 'L' ? F("left") : F("right")); Serial.print(F("/wires.h\n\n// From the finder"));
    Serial.print(good ? F("") : F(", NOT READY")); Serial.print(F(": {the pin pulled low, the pin read}.\nconst char HALF = '")); Serial.print(s.half); Serial.println(F("';\nconstexpr Wire WIRES[ROWS][COLS] = {"));
    for (uint8_t r = 0; r < ROWS; r++) {
      Serial.print(F("  /* ")); Serial.print((s.half == 'L' ? LEFT_NAMES : RIGHT_NAMES)[r]); Serial.print(F(" */ {"));
      for (uint8_t c = 0; c < COLS; c++) {
        Wire w = s.now[r * COLS + c]; if (c) Serial.print(F(", "));
        if (w.low == NONE) { Serial.print(F("NC")); continue; }
        if (s.bare[r * COLS + c]) for (uint8_t k = 0; k < KEYS; k++) if (found(k) && !s.bare[k] && (low(k) == w.read || read(k) == w.low)) { w = {w.read, w.low}; break; }   // the way round the others are
        Serial.print(F("{")); say_pin(w.low); Serial.print(F(", ")); say_pin(w.read); Serial.print(F("}"));
      }
      Serial.println(F("},"));
    }
    Serial.println(F("};\n"));
  }
};
