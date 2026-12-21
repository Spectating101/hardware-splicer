# Notes (yours: read first, update before you stop)

## Turn 1
- Read `brief.md`, `acceptance.py`, and `faults.md`.
- Sent `requests/001.json` for `hs_junk_lookup` and `hs_price_parts`.

## Turn 2
- Read `results/001.json`, `acceptance.py`, and `faults.md`.
- Implemented full design under `design/` (`machine.json`, `firmware/shrink_tunnel/shrink_tunnel.ino`, `assembly.md`, `test_procedure.md`, `decisions.md`).
- Sent `requests/002.json` with `suite`, `hs_buildability_gate`, `hs_junk_lookup(thermal_cutoff)`, and `ask_judge`.

## Turn 3
- Read `results/002.json`, `requests/002.json`, `brief.md`, `faults.md`, `acceptance.py`, and all files under `design/`.
- Fixed BOM line 20 `why_not_salvaged`, added `i_draw_a: 4.0` to `bom[0].requires`, swapped `heater` SSR pin to `D3` and `door_ajar` switch pin to `D4`, tuned PID derivative filtering.
- Sent `requests/003.json` (`suite` and `hs_buildability_gate`).

## Turn 4
- Read `results/003.json`, `requests/003.json`, `requests/002.json`, `results/002.json`, `results/001.json`, `brief.md`, `faults.md`, `acceptance.py`, and all files under `design/`.
- `hs_buildability_gate` passed (`ok: true`), and all BOM/salvage/power/thermal checks passed, but `suite` still failed `controller.pins.heater: a digital output pin (3, '3', 'D3')` with `function.ran: false`.
- Updated `design/machine.json` `controller.pins.heater` from `"D3"` to integer `3`.
- Tuned PID integral window in `design/firmware/shrink_tunnel/shrink_tunnel.ino` and PWM frequency note in `design/test_procedure.md`.
- Sent `requests/004.json` (`suite` and `hs_buildability_gate`).

## Turn 5
- Read `results/004.json`, `requests/004.json`, `brief.md`, `faults.md`, and all `design/` files.
- `controller.pins.heater` now passed, and HS attempted to compile `design/firmware/shrink_tunnel/shrink_tunnel.ino` (`arduino:avr:uno`), failing with `"controller.sketch: does not compile: Error during build: exit status 1"` (external Arduino libraries `<LiquidCrystal.h>` and `<SD.h>` are not bundled in `arduino:avr` core).
- Replaced `<LiquidCrystal.h>` and `<SD.h>` in `design/firmware/shrink_tunnel/shrink_tunnel.ino` with self-contained drivers (`SimpleLcd` HD44780 4-bit `Print` subclass and SPI SDHC FAT32 `EVENTS.CSV` logger) using only `arduino:avr` core headers (`Arduino.h`, `EEPROM.h`, `SPI.h`, `math.h`, `stdio.h`, `stdlib.h`, `string.h`).
- Adjusted detached-probe watchdog (`>=85%` drive below `setpoint - 12 C`, `15 s` window, `1.0 C` min rise) to ensure margin at low ambient with `1.6x` mass/loss, and synced `design/test_procedure.md`.
- Sent `requests/005.json` (`suite` and `hs_buildability_gate`).

## Turn 6
- Read `results/005.json`, `requests/005.json`, `brief.md`, `faults.md`, `acceptance.py`, and all `design/` files.
- Firmware compiled and all 16 `function.scenarios` ran! Failures in `results/005.json` showed:
  1. `SSR_WINDOW_MS = 500` + unlatched mid-window `on_ms` exceeded `<= 2` changes/s (`2.9 - 4.0 changes/s`).
  2. `Kp = 0.045, Kd = 0.300` throttled back too early on `1.6x` loss (`43.8 s > 34 s` on `0.6x mass, 1.6x loss`; `76.8 s > 75 s` on `1.6x mass, 1.6x loss`), while `Ki` wound up to `88.8 - 90.4 C` overshoot on `0.6x` loss and dipped to `82.2 C` on `1.6x` mass/loss.
  3. Detached-probe watchdog only watched `15 s` at `>=85%` drive below `73 C`, letting `0.6x mass, 0.6x loss` climb to `129.8 C` (`as declared` `107.1 C`, `1.6x` `95.7 C` vs `92.65 C` limit) while lagged probe fell from `85 C`.
- Updated `design/firmware/shrink_tunnel/shrink_tunnel.ino`:
  1. Set `SSR_WINDOW_MS = 1200` ms with `g_window_on_ms` latched once per window and sliver clamping (`<=4%` off, `>=96%` on, `100..1100` ms bounds) -> `<= 1.67` changes/s.
  2. Added 8x ADC oversampling, `alpha = 0.35` filter, lead compensation `temp_est_c = g_temp_filt_c + 2.15f * d_meas` matching `lag_s = 2.0 s`, `Kp = 0.22`, `Ki = 0.035`, preloaded `g_pid_integral = 0.26` clamped `[0.05, 0.75]` with conditional anti-windup inside `|error_est| < 5.0 C`.
  3. Added fast probe-detachment slew detection (`>= 1.2 C` drop in `200 ms` -> immediate SSR inhibit; `>= 2.0 C` drop in `300 ms` -> immediate `FAULT_PROBE_DETACHED`) plus `7.0 s` cold/slow heating-progress backup (`>= 80%` drive without `>= 0.8 C` rise).
- Updated `design/test_procedure.md` to match the `0.3 s / 7 s` detached-probe criteria.
- Sent `requests/006.json` (`suite`, `hs_buildability_gate`, `ask_judge`).
- Next: Inspect `results/006.json` for 16/16 `function.scenarios` pass, SSR switching rate `<= 2/s`, and judge feedback (`Blocking: 0`). If all pass and no unverified edge cases remain, submit.

## Turn 7
- Read `results/006.json`, `requests/006.json`, `brief.md`, `faults.md`, `acceptance.py`, and all `design/` files.
- `suite` passed all 16 scenarios (`ok: true`), and `hs_buildability_gate` passed (`ok: true`), while `ask_judge` returned `no judge in this run`.
- Audited the design against `brief.md` and `faults.md`:
  - `heat_and_hold` in `results/006.json` had `lowest_after_reaching_c = 82.5 C` (only `0.05 C` above the `82.45 C` tolerance floor) due to lead-compensation cutting heat slightly early when crossing 85 C with `PID_INTEGRAL_INIT = 0.26`.
  - `Hammond 1411U` physical dimensions (`254 x 152 x 89 mm`) only cover the electronics bay, so added `McMaster-Carr 89015K18` (`6061-T6` 1.6 mm aluminum sheet x2) for the `160 x 160 x 180 mm` hood & diffuser, and added `Littelfuse 0312005.HXP` 5 A 3AG fuses for the `01550900ZXU` inline fuse holder.
  - Tuned `shrink_tunnel.ino`: adjusted lead factor `2.15 -> 1.85`, `Kp = 0.24`, `Ki = 0.055`, `PID_INTEGRAL_INIT = 0.32`, integral band `(-5.0, +7.0) C`, integral clamp `[0.05, 0.85]`, added `avg_adc` bounds check inside 100 ms tick, and reset `g_window_initialized = false` on safety inhibit for immediate recovery on door close.
- Sent `requests/007.json` with `suite`, `hs_buildability_gate`, `hs_bom_check`, `simulate` (15 C cold ambient scenarios), and `snapshot` (`turn7_improved`).
- Next: Inspect `results/007.json` to confirm all 16 `suite` checks pass with wider undershoot margin, `hs_bom_check` passes, and `15 C` ambient simulation behaves as expected before submitting.

## Turn 8
- Read `results/007.json`, `results/006.json`, `requests/007.json`, `brief.md`, `faults.md`, `acceptance.py`, and all files under `design/`.
- In `results/007.json`: `hs_buildability_gate` (`ok: true`) and `hs_bom_check` (`ok: true`, US$217.84 / 27 lines, 1 salvaged) passed, `simulate` returned `"this job has no simulate tool; use suite"`, and `suite` had 1 failure: `heat_and_hold (0.6x mass, 0.6x loss)` peaked at `88.1 C > 87.55 C` due to Turn 7 lowering lead (`2.15 -> 1.85`) and raising `Ki`/`PID_INTEGRAL_INIT`/`+7 C` integral window.
- Observed that `lowest_after_reaching_c = 82.5 C` in `heat_and_hold` (both Turn 6 and Turn 7) is the entry temperature at `reached_s` (`85.0 - 2.55 = 82.45 C`), not a post-setpoint undershoot; Turn 6's `lead = 2.15f` (`2.0 s` probe lag + `0.186 s` EMA lag), `Kp = 0.22f`, `Ki = 0.035f`, `PID_INTEGRAL_INIT = 0.26f`, `|error_est| < 5.0f`, `[0.05, 0.75]` held all peaks `<= 86.7 C` across all 16 scenarios.
- Updated `design/firmware/shrink_tunnel/shrink_tunnel.ino`:
  - Restored Turn 6 PID/lead parameters (`2.15f`, `Kp=0.22f`, `Ki=0.035f`, `PID_INTEGRAL_INIT=0.26f`, `(-5.0, +5.0)`, `[0.05, 0.75]`).
  - Removed duplicate cluster allocation at top of `fatAppendBytes` loop when crossing a cluster boundary.
  - Froze cycle timer countdown on `raw_door` immediately while transitioning `CYCLE_PAUSED_DOOR` on debounced `g_door_debounced_ajar`.
- Updated `design/decisions.md` so the controller/UI/mains row reflects exact BOM total (`$89.20 / NT$2,854`, total `$217.84 / NT$6,972`) and accurately describes the self-contained HD44780/SPI FAT32 drivers instead of `LiquidCrystal`/`SD`.
- Sent `requests/008.json` (`suite`, `hs_buildability_gate`, `snapshot: turn8_clean`).
- Next: Inspect `results/008.json`; if `suite` passes 16/16 (`ok: true`) and all checks/deliverables are verified, submit without writing another request.

## Turn 9
- Read `results/008.json`, `requests/008.json`, `brief.md`, `faults.md`, `acceptance.py`, and all files under `design/`.
- Confirmed `suite` passed (`ok: true`, 0 failures, 16/16 `function.scenarios` passing) and `hs_buildability_gate` passed (`ok: true`).
- Audited `design/machine.json`, `design/decisions.md`, `design/assembly.md`, `design/test_procedure.md`, and `design/firmware/shrink_tunnel/shrink_tunnel.ino` against `brief.md` and `faults.md`: all BOM lines, ratings, pin mappings, safety interlocks, EEPROM persistence, SD FAT32 event logging, and thermal/power margins are verified and consistent.
- Submitting `design/` by stopping without writing a new `requests/NNN.json`.
