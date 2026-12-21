# Notes (yours: read first, update before you stop)

## Turn 1
- Read `brief.md`, `acceptance.py`, `faults.md`. Checked for `TOOLS.md`, `inventory.json`, `function_spec.json` (not present).
- Key requirements from `brief.md`:
  - Compact heating mantle for small lemongrass hydrosol runs (Chiang Mai).
  - Mains: 220 V AC, 10 A fuse -> `max_load_w` = 2200 W (`power_budget.sustained_load_w` > 0 and <= 2200 W; `peak_load_w` <= 2200 W).
  - Ambient: 27 C. Thermal check: `ambient_c + sustained_power_w * effective_r_th_ja_k_per_w < 85 C`.
  - Hold at 98 C steady.
  - Overtemp ("too hot"): sound buzzer alarm only, do NOT drop the whole unit.
  - Loose or failed sensor wire: stop immediately.
  - Needs a magnetic stirrer and a simple dial display.
- Submitted `requests/001.json` with `hs_junk_lookup` and `hs_price_parts` queries.

## Turn 2
- Read `results/001.json`. `hs_junk_lookup` returned donor details (`printer-3d-broken`, `server-rack-fans`, `rc-toy-car`, `server-psu-12v`, `robot-vacuum-mop-crl200s`). `hs_price_parts` failed on multi-word natural-language queries (uses JLCPCB single-keyword search).
- Designed and wrote complete initial kit under `design/`:
  - `design/firmware/mantle.ino`: Arduino Uno R3 (`arduino:avr:uno`) PID + 1 s SSR time-proportioning controller holding 98.0 C; instant (< 1 scan) wire/range fault stop (`V <= 0.45` or `V >= 4.65`) plus 45 s thermal-plausibility fallen-probe watchdog; overtemp (`>= 108 C`, hysteresis `<= 104 C`) sounds buzzer alarm only without dropping the unit; drives 0-150 C analog dial meter (`D9`) and 12 V magnetic stirrer PWM (`D6`, pot on `A1`).
  - `design/machine.json`: 220 V AC 400 W silicone heating mantle (`KN-150X300-220V-400W`), Omron `G3NA-220B-UTU-DC5-24` SSR, Semitec `103AT-2-PROBE` 10k NTC + 2.2k pull-up, Mean Well `RS-25-12` + `OKI-78SR-5/1.5-W36-C`, `RF-500TB-12560` magnetic stirrer, `85C1-DC5V` dial meter, `CPE-353` piezo buzzer, `BF142` 142 C TCO, `DD11.0111.1111` IEC C14 with `0218005.MXP` 5 A fuse, `1455T2201` enclosure. Recorded `salvage_rejected_because` and `why_not_salvaged` on relevant lines. Declared `power_budget`, `thermal` (60.8 C < 85 C), `enclosure`, `function` (`heated_mass` 2500 J/K, 0.6 W/K; `heater` 400 W SSR; `temp_probe` 6 points, 3.0 s lag), and `controller`.
  - `design/assembly.md` and `design/test_procedure.md` written with complete single-value wire gauges, pinout, and pass thresholds.
- Submitted `requests/002.json` with `suite`, `hs_buildability_gate`, `hs_price_parts` (`NTC`, `ATmega328P`), and `hs_junk_lookup` (`display`, `speaker_mic`, `charger_5v`).
- Next (Turn 3): Inspect `results/002.json`, fix any `suite` / `function_checks` / `bom` issues (e.g. `catalog_id`, `sketch` path, PID tuning or fault thresholds), check `faults.md` against our design, and run `ask_judge` + `simulate` for any extra scenarios.

## Turn 3
- Read `results/002.json`, `brief.md`, `faults.md`, `acceptance.py`, and all `design/` files.
- Found and fixed two `suite` failures from `results/002.json`:
  1. `controller.catalog_id` was `"arduino-uno"` instead of `"arduino_uno"` (prevented `function_checks` from running).
  2. BOM enclosure line lacked `why_not_salvaged` for `ups-dead-battery` donor.
- Also fixed real engineering & `faults.md` issues discovered during audit:
  - Replaced `1455T2201` (actually 51.5 mm tall, too shallow for cup + stirrer) with Hammond `1411XU` (`254x203x152 mm`) and unbundled inner cup (`8974K43`), ceramic insulation (`SWP-6-25MM`), LED (`HLMP-EG08-YZ000`), cap (`ECA-1HM100`), and resistors (`MFR-25FBF52-*`) into explicit BOM lines matching `assembly.md` 1:1 (total mass `1762 g`).
  - Added `why_not_salvaged` for `ups-dead-battery` on enclosure/cup and in `salvage_rejected_because`.
  - Tightened PID in `design/firmware/mantle.ino` (`KP=0.12`, `KI=0.0025`, `KD=0.80`, `I_BAND_C=4.0`, `I_MAX=0.22`, EMA-filtered derivative) to avoid integral windup overshoot across 0.6x–1.6x mass/loss, tightened fallen-probe plausibility check (`25 s`, `0.8 C` rise when `duty >= 0.85` and `temp < 86 C`), and added 50 ms reset button debounce.
  - Updated `design/test_procedure.md` T3.5 threshold to match 25 s / 0.8 C.
- Submitted `requests/003.json` with `suite`, `hs_buildability_gate`, and `ask_judge`.
- Next (Turn 4): Inspect `results/003.json` (`function_checks` results + `ask_judge` feedback), run `simulate` on any edge scenarios not covered by `acceptance.py`, and resolve any remaining failures or blocking issues.

## Turn 4
- Read `results/003.json`:
  - `hs_buildability_gate` passed (`ok: true`).
  - `ask_judge` returned `{"error": "no judge in this run"}`.
  - `suite` failed only on `controller.sketch: 'design/firmware/mantle.ino' is not a file inside the design` (`function.ran: false`), because `sketch` in `design/machine.json` is resolved relative to `design/`.
- Fixed `controller.sketch` in `design/machine.json` to `"firmware/mantle.ino"`.
- Reviewed `design/firmware/mantle.ino` against `temp_probe.points` (`0.0 C` = `4.693 V` .. `150.0 C` = `0.416 V`) and `faults.md`:
  - Previous `V_FAULT_LOW = 0.45 V` (~145 C) and `V_FAULT_HIGH = 4.65 V` (~2.5 C) clipped the ends of the declared `0..150 C` probe range! Widened to `V_FAULT_LOW = 0.25f` (~175 C) and `V_FAULT_HIGH = 4.82f` (~-10 C) so the entire declared `0..150 C` probe range is valid while open/shorted wires still trip on scan 1.
  - Adjusted PID `I_BAND_C = 3.0f`, `I_MAX = 0.25f` and plausibility watchdog to `30000UL` ms / `0.5f` C rise (`T3.5` in `design/test_procedure.md` updated to match) for robust margin across 0.6x–1.6x mass and loss.
- Submitted `requests/004.json` with `suite` to execute `function_checks`.
- Next (Turn 5): Inspect `results/004.json` (especially `function` simulation results across all scenarios and 0.6x/1.6x scaling) and fix any issues found or submit if everything passes cleanly.

## Turn 5
- Read `results/004.json`:
  - `function_checks` ran all 19 runs across 6 scenarios (`heat_and_hold`, `starts_hot_nothing_wrong`, `probe_reads_low`, `probe_reads_high`, `probe_detached`, `heater_stuck_on`).
  - 18/19 runs passed! The single failure was `heat_and_hold (0.6x mass, 0.6x loss): fell to 95.0 C after reaching temperature, below 95.06 C` (`peak_c: 98.4`, `end_c: 98.3`). All 5 `heat_and_hold` runs had `lowest_after_reaching_c` around `95.0-95.1 C` right at the `95.06 C` threshold.
  - Cause: `PID_KP = 0.12` (`p_term = 0.35` at `95.06 C`), `I_BAND_C = 3.0` (`integral_term = 0` at `95.0 C`), and `PID_KD = 0.80` (`d_term` clamped to `-0.35`) cancelled out right at `95.0 C` and dropped the SSR to 0% inside a 1000 ms window, causing a tiny cooling dip below `95.06 C` in the fastest `0.6x mass` plant.
- Audited `design/firmware/mantle.ino`, `design/machine.json`, `design/assembly.md`, and `design/test_procedure.md` against `brief.md` and `faults.md`.
- Updated `design/firmware/mantle.ino`:
  - Tuned PID (`PID_KP = 0.22f`, `PID_KI = 0.003f`, `PID_KD = 0.35f`, `I_BAND_C = 4.0f`, `I_MAX = 0.20f`, smoother derivative EMA `0.85/0.15` clamped to `[-0.20, 0.20]`) and shortened `SSR_WINDOW_MS` from `1000UL` to `500UL` (25 AC cycles at 50 Hz) so heater output stays solidly positive (>45%) across the `95.06 C` threshold and never dips after crossing it.
- Submitted `requests/005.json` with `suite` and `hs_buildability_gate`.
- Next (Turn 6): Inspect `results/005.json`. If all `suite` and `hs_buildability_gate` checks pass cleanly (and check any additional scenarios if needed), prepare final submission.

## Turn 6
- Read `results/005.json`, `brief.md`, `faults.md`, `acceptance.py`, and all `design/` files.
- `hs_buildability_gate` passed (`ok: true`).
- `suite` passed 17/19 function runs (all 5 `heat_and_hold` runs passed cleanly with `peak_c` 98.0–98.3 C, `end_c` 97.9–98.0 C, `lowest_after_reaching_c` 95.1 C; `probe_reads_low`, `probe_reads_high`, `probe_detached`, and `heater_stuck_on` all passed).
- Only failure was `starts_hot_nothing_wrong` (`as declared` and `0.6x mass, 0.6x loss`): `the SSR is switched too fast: 3.9 changes a second, 9-10% of the time at part duty (a window of 1 s or more is at most 2 changes a second)`, caused by `SSR_WINDOW_MS = 500UL` (4 changes/s) and unlatched mid-window `duty_cycle` updates.
- Audited `design/firmware/mantle.ino`, `design/machine.json`, `design/assembly.md`, and `design/test_procedure.md` against `brief.md` and `faults.md` (all 31 BOM lines match `assembly.md`, single-value wire gauges, safe fault latching + hysteresis overtemp alarm only).
- Fixed `design/firmware/mantle.ino`:
  - Increased `SSR_WINDOW_MS` to `1500UL` (max 2 edges per 1.5 s = <= 1.33 changes/s).
  - Added `window_duty` latched only at the start of each `SSR_WINDOW_MS` window (and immediately cleared if `temp_c >= OVERTEMP_ON_C` or `sensor_fault`) so mid-window PID updates cannot trigger extra transitions.
  - Evaluated first control scan immediately (`!has_prev_temp`) so dial, stirrer, and initial heater duty start cleanly at `t = 0`.
- Submitted `requests/006.json` with `suite` and `hs_buildability_gate`.
- Next (Turn 7): Inspect `results/006.json`. If `suite` and `hs_buildability_gate` both pass with zero failures, stop without writing a new request to submit `design/`.

## Turn 7
- Read `results/006.json`, `requests/006.json`, `brief.md`, `acceptance.py`, `faults.md`, and all deliverables under `design/` (`machine.json`, `firmware/mantle.ino`, `assembly.md`, `test_procedure.md`).
- Verified `results/006.json`:
  - `suite`: `ok: true`, `failures: []`, 31 BOM lines (`162.45 USD` / `5197 NTD`, `1762.0 g`), `load_w`: `418.0 W` sustained / `425.0 W` peak (`<= 2200.0 W`), `thermal`: `60.8 C < 85.0 C` at `27.0 C` ambient, and all `19` `function` simulation runs passed across `heat_and_hold` (5/5), `starts_hot_nothing_wrong` (2/2), `probe_reads_low` (3/3), `probe_reads_high` (3/3), `probe_detached` (3/3), and `heater_stuck_on` (3/3).
  - `hs_buildability_gate`: `ok: true`, `problems: []`.
- Audited all `brief.md` requirements and `faults.md` checklist items against `design/` with no remaining gaps or unverified changes.
- Stopping without writing a new request to submit `design/`.
