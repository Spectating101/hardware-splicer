# Loading this program into ISPSoft (AS series)

1. Global Symbols > Main Table: import `globals.csv`.
2. Programs > New: an ST program; in its Local Symbols import `locals.csv`.
3. Paste `body.st` into the program and compile.

- Include the Delta Library "Standard" function blocks (Function Blocks > Include Function Blocks) before compiling.
- Timer devices: tmr_ai_warmup T0, tmr_flow_grace T1, tmr_no_flow T2, tmr_low_low T3. Keep them outside any accumulative or latched timer range.
- tmr_low_low: 150 ms is not a whole number of 100 ms timer steps; the Delta program uses 200 ms.
- The program counts time in 20 ms scans: in HWCONFIG enable Constant Scan Cycle Time and set 20 ms.
