// Where each key of the right half is wired: {the pin pulled low, the pin read}. This is the table for switches wired by hand as in BUILD.md;
// for a keyboard's own tracks, paste what firmware/finder prints over this whole file.
const char HALF = 'R';
constexpr Wire WIRES[ROWS][COLS] = {
  /* F5 F6 F7 F8 F9 F10 F11 F12 */ {{2, 8}, {2, 9}, {2, 10}, {2, 14}, {2, 15}, {2, 16}, {2, A0}, {2, A1}},
  /* 7 8 9 0 - = Backspace */ {{3, 8}, {3, 9}, {3, 10}, {3, 14}, {3, 15}, {3, 16}, {3, A0}, NC},
  /* Y U I O P [ ] \ */ {{4, 8}, {4, 9}, {4, 10}, {4, 14}, {4, 15}, {4, 16}, {4, A0}, {4, A1}},
  /* H J K L ; ' Enter */ {{5, 8}, {5, 9}, {5, 10}, {5, 14}, {5, 15}, {5, 16}, {5, A0}, NC},
  /* N M , . / RShift */ {{6, 8}, {6, 9}, {6, 10}, {6, 14}, {6, 15}, {6, 16}, NC, NC},
  /* Space RAlt RWin Menu RCtrl */ {{7, 8}, {7, 9}, {7, 10}, {7, 14}, {7, 15}, NC, NC, NC},
};
