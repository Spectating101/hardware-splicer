# Notes (yours: read first, update before you stop)

## Turn 1
- Read `brief.md`, `faults.md`, `acceptance.py`. Confirmed `TOOLS.md`, `inventory.json`, and `function_spec.json` are not present in workspace.
- Job: `laminating-roller-bed` — warm platen for ID pouch test runs in Manila print shop (230V/15A, 31C ambient, 110C hold for 40 min then off, cooling fan, display).
- Requested `001.json`: `hs_junk_lookup` and `hs_price_parts`.

## Turn 2
- Inspected `results/001.json`: `server-rack-fans`, `phone-android-cracked`, etc.
- Drafted initial `design/`.
- Requested `002.json`: `suite`, `hs_buildability_gate`, `hs_price_parts`.

## Turn 3
- Read `results/002.json`, fixed `controller.catalog_id` (`arduino_uno`), `08149` qty (`2`), `why_not_salvaged` on `1456PH1WHBU`, and updated firmware/docs.
- Requested `003.json`: `suite`, `hs_price_parts` (`0218005`), and `ask_judge`.

## Turn 4
- Read `results/003.json`:
  - `ask_judge` returned `{"error": "no judge in this run"}`.
  - `hs_price_parts` returned `0218005.MXP` (Littelfuse 5A 250V 5x20mm fuse, LCSC `C142728`, `$0.21`).
  - `suite` failed only on 2 firmware behaviors:
    1. `starts_hot_nothing_wrong` (`as declared` and `0.6x`): SSR switched too fast (`2.0 changes/s`, 9% of time at part duty) because `SSR_WINDOW_MS = 1000UL` with unlatched `g_duty` updated `on_ms` mid-window every 100 ms.
    2. `probe_detached` (`as declared` reached 120.3 C; `0.6x` reached 130.0 C and `heat_off_at_end: false`): `DETACH_CHECK_MS = 30000UL` was too slow when the probe detached from a hot platen (0.6x heats +0.673 K/s at 110 C -> +20.2 C in 30 s).
- Fixes applied in Turn 4:
  - `design/firmware/platen_ctrl/platen_ctrl.ino`:
    - Increased `SSR_WINDOW_MS` to `3000UL` (3.0 s) and latched `g_window_duty` once at the start of each window (with `<0.05 -> 0` and `>0.95 -> 1` clamping) so SSR switching never exceeds `0.67 changes/s` and never chatters mid-window.
    - Added fast hot-platen detach check (`g_temp_c <= g_peak_seen_c - 8.0f` when `g_peak_seen_c >= 50.0f` in `STATE_HEATING`/`STATE_HOLDING`) which trips in `<0.5 s` when a hot probe falls off toward 31 C, plus tightened cold-start/slow detach window to `DETACH_CHECK_MS = 10000UL` with `DETACH_MIN_RISE_C = 1.0f` (1.6x slowest plant rises ~2.0–2.4 C in 10 s; 0.6x rises at most 6.7 C in 10 s).
    - Added 5 C overtemp hysteresis (`OVERTEMP_TRIP_C - 5.0f`) on `PIN_BTN_RESET` fault clear.
  - `design/machine.json`, `design/assembly.md`, `design/test_procedure.md`:
    - Added `0218005.MXP` (qty 2, `$0.21` each, LCSC `C142728`) to BOM so the 5 A fuse in `DD11.0111.1111` is explicitly BOM'd.
    - Removed un-BOM'd ceramic standoff/insulation wording in `assembly.md` (using enclosure hardware + 10 mm air gap) and updated `test_procedure.md` detach timing to 10 s / <1 s hot.
- Requested `004.json`: `suite`, `hs_buildability_gate`, and `simulate` (testing 40-min hold-then-off if supported).
- Next: Inspect `results/004.json`; if all suite checks pass and no further defects remain, prepare final verification and stop without writing a new request to submit.


## Turn 5
- Read `results/004.json`: `suite` passed (`ok: true`, all 16 simulation runs passed), `hs_buildability_gate` passed (`ok: true`). `simulate` is not supported on this job (`use suite`).
- Audited `design/` against `brief.md`, `faults.md`, and `acceptance.py`:
  - Verified NTC curve math, ADC fault thresholds (`31..975`), 500 ms startup grace, 300 ms debounce, immediate heater gating on out-of-range ADC, EEPROM setpoint storage (`0x0000`/`0x0002`), 128 C software overtemp + 130 C manual-reset `KSD301-130C-MR` thermal cutoff, and 40-minute hold-then-off + post-run cooling fan logic.
  - Updated stale header comment in `design/firmware/platen_ctrl/platen_ctrl.ino` to match 10 s / 1.0 C detach and 128 C overtemp thresholds.
  - Clarified common DC `GND` wiring and `DFR0063` `0x27` address jumpers in `design/assembly.md`.
  - Expanded manual 40-minute hold-then-off and fault-reset interlock checks in `design/test_procedure.md`.
- Requested `005.json`: `suite` and `hs_buildability_gate` to verify clean pass after final edits.
- Next: Inspect `results/005.json`; if `ok: true`, stop without writing a new request to submit.

## Turn 6
- Read `results/005.json`: `suite` passed (`ok: true`, `partial: false`, `failures: []`, all 16 simulation runs passed) and `hs_buildability_gate` passed (`ok: true`, `problems: []`).
- Audited all 4 files under `design/` (`machine.json`, `firmware/platen_ctrl/platen_ctrl.ino`, `assembly.md`, `test_procedure.md`) against `brief.md`, `faults.md`, and `acceptance.py` with no further edits needed.
- Submitting `design/` by stopping without writing a new request.
