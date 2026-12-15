# Loading this program into ISPSoft (AS series)

1. Global Symbols > Main Table: import `globals.csv`.
2. Programs > New: an ST program; in its Local Symbols import `locals.csv`.
3. Paste `body.st` into the program and compile.

- Include the Delta Library "Standard" function blocks (Function Blocks > Include Function Blocks) before compiling.
- Timer devices: t_trip_1 T0, t_rst_1 T1, t_trip_2 T2, t_rst_2 T3, t_trip_3 T4, t_rst_3 T5, t_lvl_low T6, t_lvl_ok T7, t_sens_bad T8, t_sens_ok T9, t_boot_grace T10, t_stagger T11, t_stop_gap T12, t_lock_1 T13, t_lock_2 T14, t_lock_3 T15, t_sample T16, t_start_ok T17. Keep them outside any accumulative or latched timer range.
- The program counts time in 20 ms scans: in HWCONFIG enable Constant Scan Cycle Time and set 20 ms.
