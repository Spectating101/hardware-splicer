# Notes (yours: read first, update before you stop)

## Turn 1
- Read brief.md, faults.md, acceptance.py. (inventory.json not present, TOOLS.md not present).
- Brief requirements for coconut-oil-clarifier:
  - Penang, 230V mains behind a 10A breaker (max 2300W).
  - Keep oil between 55 and 60 C.
  - If sensor comes loose or fails, stop heating right away.
  - If lid is left open, flash a red light.
  - Add a stirrer and a status display.
  - Budget: NTD 8200.
- Sent requests/001.json to query hs_junk_lookup and hs_price_parts.

## Turn 2
- Inspected results/001.json: hs_junk_lookup returned donor details (phone-android-cracked for charger_5v/display/wifi_compute, etc.); hs_price_parts searches JLCPCB parts (jlcparts).
- Created full initial design under design/:
  - design/firmware/clarifier/clarifier.ino: Arduino Nano (5V, 10-bit ADC) PI controller targeting 56.5 C with 58.8 C hard cutoff, immediate probe out-of-range check (0.45-3.50 V / 10-85 C), loose-probe watchdog (3 C drop while heating or <0.30 C rise in 60 s full heat below 55 C), debounced lid switch flashing 12V red LED at 2 Hz and pausing stirrer, self-contained Wire.h I2C 16x2 LCD driver, and fault reset button.
  - design/machine.json: 14-line BOM (~NT$ 5,435, salvages charger_5v from phone-android-cracked, documents why_not_salvaged for 230V heater, 90C thermal cutoff, 12V stirrer gearmotor, 12V PSU, LCD1602), 208 W sustained / 235 W peak mains load, 3.0 W internal electronics dissipation at 35 C (54.5 C < 85 C), clamshell hinge [0, 155] deg, heated_mass (10000 J/K, 0.8 W/K), 200 W SSR heater, 10k NTC B3950 probe curve.
  - design/assembly.md and design/test_procedure.md (including FT-PHONE-* donor first tests).
- Sent requests/002.json to run full `suite`, `hs_clamshell_hinge`, and `hs_buildability_gate`.

## Turn 3
- Read `results/002.json`: `hs_buildability_gate` passed (`0 PCB(s)`), while `suite` and `hs_clamshell_hinge` failed with `HingeSpecError` because `hinge.spec.cable` had `loop_radius_mm` instead of `barrel_radius_mm` and was missing `length_mm`.
- Audited `design/machine.json` and `design/firmware/clarifier/clarifier.ino` against `brief.md`, `acceptance.py`, and `faults.md`:
  - Fixed `hinge.spec.cable` in `design/machine.json` (`barrel_radius_mm: 8.0`, `length_mm: 60.0`).
  - Tightened loose-probe watchdog in `clarifier.ino` (`LOOSE_WINDOW_MS = 35000`, `LOOSE_MIN_RISE_C = 0.12`, `LOOSE_DROP_C = 2.0`) so even 0.6x thermal mass starting near working temp trips before exceeding 60 C, while 1.6x mass/loss still rises >= 0.12 C (1+ ADC LSBs) well within 35 s.
  - Added `#ifdef WIRE_HAS_TIMEOUT Wire.setWireTimeout(3000, true); #endif` in `lcdInit()` to guard against I2C lockups without ACK.
  - Updated `design/test_procedure.md` loose-probe trip threshold to 40 s.
- Sent `requests/003.json` with `hs_clamshell_hinge`, full `suite`, and `ask_judge`.
- Next: inspect `results/003.json`, fix any hinge/suite/firmware/judge findings, and run targeted `simulate` scenarios (e.g., lid open, faults, mass/loss extremes).

## Turn 4
- Inspected `results/003.json`:
  - `hs_clamshell_hinge` failed with 4 issues: `upper` overlapped `lower` by 10562.27 mm2 because `axis` was at `[-2, 224]` (left/front) while CW rotation swings `upper` downward through `lower` unless hinged at the right/rear (`x > 260`); missing `bend_radius_source`; `length_mm` (60 mm) < `path_max_mm` (67.1 mm); and missing `loop_gap_mm`/`loop_slot_mm` for slack.
  - `suite` crashed with Colab timeout (`colab exec -s hs-sim --timeout 120` timed out after 180 s). Also noticed `clarifier.ino` was sending ~204 I2C `Wire` writes every 500 ms unconditionally, which can stall/hang if no I2C slave/pullups exist in simulation.
  - `ask_judge` returned `{"error": "no judge in this run"}`.
- Fixes applied:
  - `design/machine.json`: moved hinge `axis` to `[264, 221]`, anchors to `[250, 214]` and `[250, 228]`, `barrel_radius_mm: 5.0`, `length_mm: 60.0`, added `bend_radius_source`, `loop_gap_mm: 8.0`, and `loop_slot_mm: 24.0`. Upgraded backup cutoff to manual-reset `KSD301-M-90C` (per `faults.md` latch rule).
  - `design/firmware/clarifier/clarifier.ino`: added `lcdProbeBus()` (checks A4/A5 pull-ups and probes `0x27` once with timeout handling; skips LCD writes if absent, re-probes every 10 s), and tightened `LOOSE_WINDOW_MS` to `28000UL`.
  - `design/assembly.md` and `design/test_procedure.md`: synced hinge coordinates, loop pocket dims, `KSD301-M-90C`, and 32 s loose-probe pass threshold.
- Sent `requests/004.json` to verify `hs_clamshell_hinge` and run `suite`.
- Next: verify hinge geometry passes and check `suite` firmware simulation results; if `suite` passes, double-check all brief requirements and `faults.md` before submitting.

## Turn 5
- Inspected `results/004.json`:
  - `hs_clamshell_hinge` PASSED (`0-155 deg: PASS, max overlap 0.0 mm2`, `min_gap_when_open_mm: 2.07`, `cable.path_max_mm: 43.99 < 60.0`, `loop_bend_radius_mm: 4.0 >= 3.0`).
  - `suite` failed on two items (and skipped `function` checks because of controller check):
    1. `salvage-first`: BOM line 14 (`ENC-CLARIFIER-KIT`) needed `why_not_salvaged` explaining why `ups-dead-battery` is not used.
    2. `controller.catalog_id`: `arduino_nano` is not in the supported `function_checks` list (`['arduino_mega_2560', 'arduino_uno', 'controllino_mega_24v', 'controllino_mini_24v', 'industrial_shields_mduino']`).
- Fixes applied:
  - `design/machine.json`: switched BOM line 2 from `A000005` (Arduino Nano, NT$750) to `A000066` (Arduino Uno Rev3, NT$850, total BOM NT$6,010 <= NT$8,200) and `controller` to `arduino_uno` / `arduino:avr:uno`; added `why_not_salvaged` to `ENC-CLARIFIER-KIT` (explaining why `ups-dead-battery` narrow vertical SLA housing cannot fit the 260x260 mm clamshell heated vessel, rolling-loop FPC hinge, or isolated aluminum side control box).
  - `design/firmware/clarifier/clarifier.ino`: updated header to Arduino Uno Rev3; adjusted `PROBE_VOLT_MIN=0.50`, `PROBE_TEMP_MIN_C=12.0`, `PROBE_TEMP_MAX_C=80.0` so both 10 C and 85 C endpoints trip immediately; set `LOOSE_WINDOW_MS=35000`, `heaterDuty >= 0.90`, `tempC < 54.0` so `1.6x` mass+loss has >= 14 s margin on 1-LSB rise; added 10 s rapid-drop detector (`RAPID_DROP_C=1.5` in `RAPID_DROP_MS=10000`) to catch a probe falling off even at idle/low duty without false-tripping natural cooling from a hot start.
  - `design/assembly.md` & `design/test_procedure.md`: updated to Arduino Uno Rev3 (`A000066`), explicit wiring for both `1N4007` diodes, and `38 s` loose-probe threshold.
- Sent `requests/005.json` (`suite` + `hs_buildability_gate`).
- Next: inspect `results/005.json` (especially firmware `function` simulation results across 0.6x/1.0x/1.6x mass/loss) and verify all brief/fault requirements before submitting.

## Turn 6
- Inspected `results/005.json`:
  - `hs_buildability_gate` passed (`0 PCB(s)`).
  - `suite` passed BOM/salvage-first (NT$ 6,010 <= NT$ 8,200), mains load (208 W sustained / 235 W peak <= 2300 W), thermal (54.5 C < 85 C), and clamshell hinge (`0-155 deg`, `0.0 mm2` overlap), and accepted `controller.catalog_id = "arduino_uno"`, failing only on `controller.pins.heater: a digital output pin (3, '3', 'D3')` because `"D3"` was rejected for `arduino_uno` (which uses digital pin numbers `3` rather than `D3`).
- Audited `clarifier.ino` across 0.6x / 1.0x / 1.6x mass and loss for heat-up, hot start, stuck-probe endpoints, and loose-probe scenarios; all margins look sound.
- Updated `design/machine.json` `controller.pins` digital pins to integer pin numbers (`"heater": 3`, `"lid_switch": 4`, `"stirrer": 5`, `"red_led": 6`, `"fault_reset": 7`, keeping `"temp_probe": "A0"`, `"i2c_sda": "A4"`, `"i2c_scl": "A5"`).
- Sent `requests/006.json` to run full `suite`.
- Next: inspect `results/006.json` firmware simulation results (`function_checks`) and run targeted `simulate` scenarios for any uncovered brief requirements (e.g., lid open red-light flash / stirrer pause, fault recovery) before submitting.

## Turn 7
- Inspected `results/006.json`:
  - BOM, salvage-first, mains load, thermal, clamshell hinge, `starts_hot_nothing_wrong`, `probe_reads_low`, `probe_reads_high`, and `probe_detached` all passed (14 of 16 firmware runs passed).
  - The 2 failures were `heat_and_hold` on `1.6x mass, 1.6x loss` and `0.6x mass, 1.6x loss`: `lowest_after_reaching_c: 55.0` ("fell to 55.0 C after reaching temperature, below 55 C").
  - Root cause: with `WORKING_TEMP_C = 56.5 C`, PI proportional mode started at `53.5 C` (`err <= 3.0`), so when oil crossed `55.0 C` the SSR was already pulsing OFF (~47.5% off-time per 2 s window), letting `1.6x loss` (`1.28 W/K`) dip just under `55.0 C` right after `reached_s`.
- Fixes applied:
  - `design/firmware/clarifier/clarifier.ino`: raised `WORKING_TEMP_C` to `57.5f` (center of `55–60 C`), `HARD_CUTOFF_C` to `59.0f`, kept `heaterDuty = 1.0f` continuously until `56.0 C` (`err > 1.5f`) so SSR stays 100% ON past `55.0 C`, and tuned PI (`Kp = 0.45f`, `Ki = 0.0018f`, `I_max = 0.30f`).
  - `design/machine.json`, `design/assembly.md`, `design/test_procedure.md`: updated `working_temp_c` and test/startup references from `56.5 C` to `57.5 C` (`59.0 C` cutoff).
- Sent `requests/007.json` to run full `suite`.
- Next: verify `results/007.json` passes all checks before submitting.

## Turn 8
- Inspected `results/007.json`: full `suite` passed (`ok: true`, `failures: []`, all 16 firmware runs passed with `lowest_after_reaching_c: 55.5 C` and `peak_c: 57.5 C`, BOM NT$6,010 <= NT$8,200, mains 208 W / 235 W <= 2300 W, thermal 54.5 C < 85 C, hinge 0-155 deg / 0.0 mm2 overlap).
- Audited the entire design against `brief.md`, `faults.md`, and `acceptance.py`:
  - `clarifier.ino`: added 50 ms debounced rising-edge detection on `PIN_FAULT_RESET` (`D7`) so a stuck/held reset button cannot continuously clear a latched loose-probe fault, and rounded tenths in the LCD temperature formatting (`tTenths = (int)(tempC * 10.0f + 0.5f)`).
  - `machine.json`: clarified `"2A slow-blow cartridge fuse and panel holder"` on `ENC-CLARIFIER-KIT`.
  - `assembly.md`: made the 8-conductor rolling-loop FPC pinout and panel mounting locations (`V-156-1C25` on lower front rim, `LCD1602A` & red LED on lid bezel, reset button on side control box front panel) explicit and consistent.
- Sent `requests/008.json` (`suite` + `hs_buildability_gate`) to verify the final edits.
- Next: inspect `results/008.json`; if all checks pass, stop without writing a new request to submit.

## Turn 9
- Inspected `results/008.json`: `hs_buildability_gate` passed (`0 PCB(s)`), but `suite` crashed with `RuntimeError: Connection was lost.` (transient Colab connection drop), so Turn 8 edits in `clarifier.ino`, `machine.json`, and `assembly.md` were not yet verified by `suite`.
- Audited all `design/` files (`clarifier.ino`, `machine.json`, `assembly.md`, `test_procedure.md`) against `brief.md`, `faults.md`, and `acceptance.py`: verified NTC curve math vs `machine.json` points, range/loose-probe fault handling, debounced rising-edge reset, lid-open 2 Hz red LED + stirrer pause, BOM/salvage rationale/first tests, thermal envelope (`54.5 C < 85 C`), mains load (`208 W / 235 W <= 2300 W`), and hinge geometry (`0-155 deg`).
- Sent `requests/009.json` to re-run full `suite` cleanly.
- Next: inspect `results/009.json`; if `suite` passes with `ok: true`, stop without writing a new request to submit.

## Turn 10
- Inspected `results/009.json`: full `suite` passed cleanly (`ok: true`, `partial: false`, `failures: []`).
  - BOM: 14 lines (1 salvaged line from `phone-android-cracked`, 13 bought lines with `why_not_salvaged` for catalogued donor categories), total NT$6,010 (<= NT$8,200 budget), salvage labour 2.5 h (NT$1,500).
  - Power: 208.0 W sustained / 235.0 W peak (<= 2300.0 W limit at 230 V / 10 A).
  - Thermal: 54.5 C predicted at 35.0 C ambient (< 85.0 C limit).
  - Hinge: 0.0 to 155.0 deg pass with 0.0 mm2 overlap and valid rolling-loop FPC bend/slot geometry.
  - Firmware simulation: all 16/16 runs passed (`heat_and_hold` 55.5–57.5 C across 0.6x/1.0x/1.6x mass and loss, `starts_hot_nothing_wrong`, `probe_reads_low`, `probe_reads_high`, `probe_detached`).
- Audited `design/firmware/clarifier/clarifier.ino`, `design/machine.json`, `design/assembly.md`, and `design/test_procedure.md` against `brief.md`, `faults.md`, and `acceptance.py`: verified lid-open 2 Hz red LED flash + stirrer pause, debounced rising-edge reset, immediate probe fault cutoff, all 14 BOM items wired in `assembly.md`, and all donor first tests (`FT-PHONE-*`) in `test_procedure.md`.
- Ready to submit: stopping without writing a new request.
