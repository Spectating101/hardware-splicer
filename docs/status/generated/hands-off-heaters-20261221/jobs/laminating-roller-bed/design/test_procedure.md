# Test Procedure — Laminating Roller-Bed Warm Platen

## 1. Salvaged Donor Incoming Tests
- `[FT-SRVFAN-SPIN]`: Spin salvaged 12 V 4-pin PWM server fan on a current-limited 12 V bench supply (limit 4.5 A). Verify smooth bearings, no crunching or melted hub, current draw <= 4.0 A, PWM speed variation across 20–100% duty on Pin 4, and clean tach pulses on Pin 3. Confirm wire finger guards are installed.

## 2. Electrical & Safety Checks (Unpowered & Low-Voltage)
1. Earth continuity from IEC C14 PE pin to platen and enclosure < 0.1 ohm.
2. Insulation resistance between 230 V mains (L+N) and PE/low-voltage GND > 10 Mohm at 500 V DC.
3. Verify `LRS-75-12` outputs 12.0 V (+/- 0.2 V) and Pololu `2850` outputs 5.00 V (+/- 0.15 V).
4. Verify open/short/cold-stuck/detached probe faults:
   - Disconnect NTC -> LCD displays `FAULT PROBE OPEN/HIGH`, heater output D3 = 0 V within 100 ms.
   - Short NTC -> LCD displays `FAULT PROBE SHORT/LOW`, heater output D3 = 0 V within 100 ms.
   - Leave NTC off platen at room temp -> latches `FAULT PROBE DETACHED` within 10 s (or < 1 s if falling from hot platen) and runs fan at 100%.

## 3. Thermal & Functional Checks
1. Cold start from 31 C ambient: LCD shows `HEAT` and `REM:40:00`; platen reaches 110.0 C (+/- 1.5 C) without exceeding 113 C.
2. **40-minute hold-then-off check (manual verification):** Start a calibrated stopwatch as soon as LCD switches from `HEAT` to `HOLD` (at >= 108 C). Verify platen remains within 108.0–112.0 C and `REM:MM:SS` counts down smoothly. At 40 min 00 s (+/- 5 s), verify LCD switches to `DONE` / `HEATER OFF COOL`, Arduino D3 drops to 0.0 V, SSR opens (0 W heater draw), and the 12 V fan runs at 100% PWM until platen cools below 45 C, then shuts off.
3. Verify manual-reset 130 C thermal switch `KSD301-130C-MR` opens on bench hot-air test at 130 +/- 5 C and stays open until manually reset.
4. Verify fault reset interlock: while `FAULT OVERTEMP` is latched above 123 C, pressing `MB2011SS1W01-RO` does not clear the fault; once platen cools below 123 C (and probe is intact), pressing `MB2011SS1W01-RO` clears the fault and starts a fresh cycle.
