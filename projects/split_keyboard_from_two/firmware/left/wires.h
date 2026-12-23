// Where each key of the left half is wired: {the pin pulled low, the pin read}. This is the table for switches wired by hand as in BUILD.md;
// for a keyboard's own tracks, paste what firmware/finder prints over this whole file.
const char HALF = 'L';
constexpr Wire WIRES[ROWS][COLS] = {
  /* Esc F1 F2 F3 F4 */ {{2, 8}, {2, 9}, {2, 10}, {2, 14}, {2, 15}, NC, NC, NC},
  /* ` 1 2 3 4 5 6 */ {{3, 8}, {3, 9}, {3, 10}, {3, 14}, {3, 15}, {3, 16}, {3, A0}, NC},
  /* Tab Q W E R T */ {{4, 8}, {4, 9}, {4, 10}, {4, 14}, {4, 15}, {4, 16}, NC, NC},
  /* Caps A S D F G */ {{5, 8}, {5, 9}, {5, 10}, {5, 14}, {5, 15}, {5, 16}, NC, NC},
  /* LShift Z X C V B */ {{6, 8}, {6, 9}, {6, 10}, {6, 14}, {6, 15}, {6, 16}, NC, NC},
  /* LCtrl LWin LAlt Space */ {{7, 8}, {7, 9}, {7, 10}, {7, 14}, NC, NC, NC, NC},
};
