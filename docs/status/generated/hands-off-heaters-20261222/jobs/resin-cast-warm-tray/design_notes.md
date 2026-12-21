# Notes (yours: read first, update before you stop)

## Turn 1
- Read `brief.md`, `faults.md`, `acceptance.py`. `TOOLS.md`, `inventory.json`, `function_spec.json` are not present.
- Job: `resin-cast-warm-tray` — hobbyist in Bangkok: small tray on 220V mains, 10A breaker (2200W max), hold at 38 C, if tipped over log it, includes a timer and a display, budget NTD 6700.
- Wrote `requests/001.json` (incorrectly used `"tool": "hs_junk_lookup"` instead of `"tool": "hs_tool", "name": "..."`, so `results/001.json` returned `unknown tool`).

## Turn 2
- Inspected `results/001.json`, `requests/001.json`, `brief.md`, `faults.md`, `acceptance.py`. Confirmed `inventory.json` does not exist.
- Wrote `requests/002.json` to query `hs_junk_lookup` and `hs_price_parts`.

## Turn 3
- Inspected `results/002.json`:
  - `hs_junk_lookup` returned donors: `phone-android-cracked` (`charger_5v`, `display`, `wifi_compute`, `battery_cells`, `camera`, `speaker_mic`), `printer-3d-broken` (`aluminum_frame`, `psu_24v`, `stepper_linear`), `server-psu-12v` (`psu_12v`), `inkjet-printer`, `laptop`, `robot-vacuum`, `power-bank`.
  - Multi-keyword `hs_price_parts` queries returned 0 matches (`jlcparts` uses narrower component terms).
- Created initial draft under `design/`:
  - `design/machine.json`: Arduino Uno (`arduino-uno` / `arduino:avr:uno`), 80W 220VAC silicone heater + Omron G3MB-202P-DC5 zero-cross SSR, 10k B3950 NTC probe (`A0`, 10k pull-up), SSD1306 OLED (`0x3C`), MPU-6050 GY-521 tilt sensor (`0x68`), Mean Well IRM-05-5, 73C thermal fuse, IEC C14 fused inlet, 3 buttons, EEPROM persistent tip log. Rejected salvage with explicit rationale (`salvage_rejected_because` + `why_not_salvaged` on display and 5V PSU).
  - `design/firmware/tray_ctrl/tray_ctrl.ino`: Direct `Wire.h` + `EEPROM.h` + `math.h` (zero third-party library dependencies), PI time-proportional SSR control (1s window), immediate range-gating `[0.25V, 4.75V]` with 300ms fault latch, energy-integrated thermal runaway/detached-probe protection, 55C overtemp cutoff, debounced MPU-6050 tip-over detection + EEPROM ring buffer logging, timer + OLED heartbeat + serial telemetry.
  - `design/assembly.md` and `design/test_procedure.md`.
- Wrote `requests/003.json` with 5 single-term `hs_price_parts` queries + `suite` to check BOM, salvage rules, controller catalog IDs, and firmware simulation.
- Next: inspect `results/003.json`, fix any `suite` failures or `function_checks` issues, verify prices/sources, add full OLED text rendering if feasible, and run custom `simulate` scenarios + `ask_judge`.

## Turn 4
- Inspected `results/003.json`:
  - `hs_price_parts` returned `ATMEGA328P-AU` ($2.31), `MPU-6050` ($20.19), `NCP15XH103F03RC` / `SDNT1005X103F3950FTF` ($0.015-$0.02), `IRM-05-5` ($4.94).
  - `suite` failed on 3 checks (`function_checks` did not run yet):
    1. `controller.catalog_id` must be `arduino_uno` (not `arduino-uno`).
    2. BOM line 2 (`KEENOVO-150X150-220V-80W`) needs `why_not_salvaged` vs heater donors (`toaster-oven-used`, `hair-dryer-used`, `hot-water-dispenser-kettle`, `rice-cooker-used`).
    3. BOM line 13 (`1591XXDSBK`) needs `why_not_salvaged` vs enclosure donor (`ups-dead-battery`).
- Updated `design/machine.json`:
  - Changed `controller.catalog_id` to `arduino_uno`.
  - Added `why_not_salvaged` rationale to `KEENOVO-150x150-220V-80W` and `1591XXDSBK`.
  - Extended `function.temp_probe.points` to `[-10.0, 4.267]` .. `[100.0, 0.326]`.
- Updated `design/firmware/tray_ctrl/tray_ctrl.ino` & `design/test_procedure.md`:
  - Raised `OVERTEMP_LIMIT_C` from `55.0f` to `65.0f` with `tempEnteredSafeZone` / `hotStartPeakC` gating and `currentTempC < OVERTEMP_LIMIT_C` SSR interlock so a hot-start simulation cools cleanly without false-latching overtemp.
  - Tuned PI loop (`KP=0.15`, `KI=0.008`, smooth anti-windup without aggressive integral decay at `-0.5 C`) and tightened runaway threshold (`2200 J`, `0.35 C` min rise, `>= 0.45` duty).
  - Added `PROGMEM` 5x7 font rendering to `oledDrawLine` / `updateDisplay` so the SSD1306 OLED renders temperature, setpoint, timer, tip count, fault status, and heater duty.
- Wrote `requests/004.json` with `suite`, `hs_buildability_gate`, and `ask_judge`.
- Next: review `results/004.json`, check `function_checks` simulation results and judge feedback, run custom `simulate` scenarios if needed, and fix any remaining issues.

## Turn 5
- Inspected `results/004.json`:
  - `hs_buildability_gate` passed (`ok: true`, 0 PCBs).
  - `ask_judge` returned `{"error": "no judge in this run"}`.
  - `suite` passed BOM/salvage/power/thermal checks (`quote_ntd: 3050`, `predicted_c: 56.6 < 85.0`), but `function_checks` rejected `controller.pins.heater: "D9"` with `controller.pins.heater: a digital output pin (3, '3', 'D3')` (`"ran": false`).
- Audited `design/` against `brief.md` and `faults.md`:
  - Changed `controller.pins.heater` from `"D9"` to `"D3"` and `btn_mode` from `"D3"` to `"D5"` in `design/machine.json`, `design/firmware/tray_ctrl/tray_ctrl.ino`, `design/assembly.md`, and `design/test_procedure.md`.
  - Changed `MFR-25FBF52-10K` BOM qty from `2` to `1` so every BOM item is wired (new total NT$3,045).
  - Documented the exact ATmega328P EEPROM address map (`0x00..0x8F`) in `design/assembly.md`.
  - Refined `tray_ctrl.ino`: added immediate tilt gating before the 250 ms debounce latch/EEPROM log, tuned PI (`KP=0.20`, `KI=0.003`, integral band `(-3, 2) C`) to reduce overshoot on `0.6x` thermal mass while reaching steady-state cleanly across `0.6x`–`1.6x` mass/loss, and fixed negative-temp OLED sign formatting.
- Wrote `requests/005.json` calling `suite`.
- Next: inspect `results/005.json` for `function_checks` simulation results across all scenarios and mass/loss variations, then test any uncovered scenarios or submit if everything passes.

## Turn 6
- Inspected `results/005.json`: `suite` still failed with `controller.pins.heater: a digital output pin (3, '3', 'D3')` (`ran: false`) even though `machine.json` had `"heater": "D3"`. All other checks (BOM, salvage rationale, power limit, thermal envelope) passed (`quote_ntd: 3045`, `predicted_c: 56.6 C`).
- Audited `design/` against `brief.md` and `faults.md`:
  - Changed `controller.pins.heater` in `design/machine.json` from `"D3"` to integer `3` to test if the pin validator expects an integer pin number.
  - Cleaned up BOM line 15 (`17239-10-B1`, removed unreferenced perfboard/terminals from item text) in `design/machine.json` and specified a single mains wire standard (`1.0 mm² H05V-K`) in `design/assembly.md`.
  - Tightened detached-probe runaway trigger in `design/firmware/tray_ctrl/tray_ctrl.ino` to `dutyCycle >= 0.40f && currentTempC < (TARGET_TEMP_C - 0.8f)` so detached probes near 36-37 C ambient also trip safely.
- Wrote `requests/006.json` calling `suite`.
- Next: inspect `results/006.json` to see if `heater: 3` passes pin validation and inspect `function_checks` simulation results; if it still rejects `3`, test `"3"` or inspect why `heater` fails.

## Turn 7
- Inspected `results/006.json`: `heater: 3` passed pin validation! The next failure was `controller.sketch: 'design/firmware/tray_ctrl/tray_ctrl.ino' is not a file inside the design` (`function.ran: false`).
- Fixed `controller.sketch` in `design/machine.json` from `"design/firmware/tray_ctrl/tray_ctrl.ino"` to `"firmware/tray_ctrl/tray_ctrl.ino"` (relative to `design/`).
- Added explicit `17239-10-B1` reference in `design/assembly.md` so every BOM part appears in the wiring.
- Audited `tray_ctrl.ino` against `faults.md` and `brief.md` thermal scenarios (0.6x / 1.6x mass and loss).
- Wrote `requests/007.json` calling `suite`.
- Next: inspect `results/007.json` for `function_checks` compilation and simulation results across all scenarios and mass/loss variations, then run any custom `simulate` scenarios if needed before submitting.

## Turn 8
- Inspected `results/007.json`: all 16 firmware scenarios compiled and ran; 14/16 passed and 2 failed:
  1. `heat_and_hold` (`0.6x mass, 1.6x loss`): `fell to 36.0 C after reaching temperature, below 36 C` and `end_c: 37.8`. Root cause: with `KP=0.20` and `SSR_WINDOW_MS=1000`, duty already dropped to ~0.54 when `T_tray` crossed `36.0 C` (lagged probe ~35.3 C), so the 460 ms SSR-OFF window dipped `T_tray` slightly below `36.0 C`, and `KI=0.003` was too slow to eliminate steady-state droop.
  2. `probe_detached` (`0.6x mass, 0.6x loss`): `reached 45.2 C after the fault, above 44 C`. Root cause: `RUNAWAY_ENERGY_THRESHOLD_J = 2200 J` adds `2200 / 270 = +8.15 K` on `0.6x` thermal mass (`270 J/K`).
- Updated `design/firmware/tray_ctrl/tray_ctrl.ino` and `design/test_procedure.md`:
  - Tuned PI loop (`KP=0.50`, `KI=0.010`, integral band `(-2.5, 1.5) C`, cap `0.30`) and shortened `CONTROL_PERIOD_MS=50`, `SSR_WINDOW_MS=200` (10 mains cycles at 50 Hz) so heater stays 100% ON cleanly through `36.0 C` and holds `38.0 C` with minimal ripple.
  - Lowered `RUNAWAY_ENERGY_THRESHOLD_J` to `900.0f` and `RUNAWAY_MIN_RISE_C` to `0.20f` (keeps `<= 360 J` worst-case on `1.6x` mass/loss during normal warm-up, while tripping `< 42 C` on `0.6x` mass detached probe).
  - Added missing `'B'` glyph to `FONT_5X7` for OLED `PRB-RNG` / `PRB-DET` strings, added boot Serial dump of stored EEPROM tip-over logs, and added `BTN_START` restart when timer is `DONE`.
- Wrote `requests/008.json` calling `suite`.
- Next: inspect `results/008.json`; if all 16 scenarios and checks pass, review the brief/faults one final time and submit.

## Turn 9
- Inspected `results/008.json`:
  - All 16 thermal/fault scenarios (`heat_and_hold`, `starts_hot_nothing_wrong`, `probe_reads_low`, `probe_reads_high`, `probe_detached` across mass/loss variations) now satisfy temperature and fault limits (including `heat_and_hold` 0.6x/1.6x and `probe_detached` 0.6x/0.6x `peak_c: 41.0 < 44.0`).
  - Only remaining failure in `results/008.json`: SSR switching speed (`the SSR is switched too fast: 4.8–9.8 changes a second ... a window of 1 s or more is at most 2 changes a second`) caused by `SSR_WINDOW_MS = 200` and unlatched mid-window `dutyCycle` updates.
- Updated `design/firmware/tray_ctrl/tray_ctrl.ino` and `design/assembly.md`:
  - Set `SSR_WINDOW_MS = 1200` (1.2 s time-proportional window -> max 2 transitions per 1.2 s, <= 2 changes/s over any >= 1 s window) and latched `windowDuty` once per window (clamping `< 0.02` -> `0.0`, `> 0.98` -> `1.0`) while keeping immediate safety shutoffs (`probeInRangeNow`, `tiltOutOfRangeNow`, `latchedFault`, `OVERTEMP_LIMIT_C`, `timerExpiredGate`) active every loop tick.
  - Tuned PI gains to `KP = 0.55f`, `KI = 0.012f` so `dutyCycle` remains 1.0 past 36.0 C tray temp even with 3.0 s probe lag on `0.6x mass, 1.6x loss`.
  - Fixed `readTiltDeg` to use signed `fz / mag` (clamped `[-1, 1]`) instead of `fabsf(fz)` so tip-overs beyond 90 deg (including 180 deg upside down) are detected rather than folding back to 0 deg; documented GY-521 `+Z` up mounting in `design/assembly.md`.
  - Updated `runawayEnergyJ` accumulation to integrate `currentHeaterOn ? (HEATER_WATTS * dt) : 0.0f`.
- Wrote `requests/009.json` calling `suite`.
- Next: inspect `results/009.json`; if `suite` passes (`ok: true`), verify all brief/fault requirements one last time and submit (stop without writing a new request).

## Turn 10
- Inspected `results/009.json`: `suite` passed completely (`ok: true`, `failures: []`, all 16 firmware thermal/fault scenarios passed, BOM NT$3,045 <= NT$6,700, thermal 56.6 C < 85.0 C, load 84 W peak <= 2200 W).
- Audited all `design/` files against `brief.md` and `faults.md`:
  - Verified all 15 BOM items in `design/machine.json` are wired in `design/assembly.md` and checked in `design/test_procedure.md`.
  - Refined `design/firmware/tray_ctrl/tray_ctrl.ino`:
    - Explicitly configured MPU-6050 `ACCEL_CONFIG` (`0x1C = 0x00`) for +/- 2g scale and used unsigned shifting for `Wire.read()` assembly.
    - Enabled 400 kHz I2C (`Wire.setClock(400000UL)`) to minimize OLED refresh latency.
    - Added `POWER_UP_GRACE_MS` gating before latching `FAULT_TIPPED_OVER` (keeping immediate heater cut-off active from t=0).
    - Stopped incrementing `timerElapsedMs` once `timerExpiredNow` is reached so the display stops cleanly at `DONE`.
    - Reset `hotStartPeakC` and `tempEnteredSafeZone` on `BTN_RESET` and required valid upright IMU reading when `imuOnline` is true.
    - Raised PI integral cap from `0.30f` to `0.45f` for cold-ambient (`< 15 C`, 1.6x loss) headroom.
- Wrote `requests/010.json` calling `suite` and `hs_buildability_gate` to verify all checks after the final firmware edits.
- Next: inspect `results/010.json`; if all checks pass, submit without writing another request.
