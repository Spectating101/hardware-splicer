# Notes (yours: read first, update before you stop)

## Turn 1
- Read `brief.md`, `acceptance.py`, and `faults.md`. `TOOLS.md`, `inventory.json`, and `function_spec.json` are not present. `design/` is empty.
- Sent `requests/001.json` with `hs_junk_lookup` and `hs_price_parts`.

## Turn 2
- Read `results/001.json` (all 14 junk categories; `hs_price_parts` searches JLCPCB electronic components, not whole appliances/modules).
- Designed initial architecture for `hot-melt-potting-cup`:
  - 230 V AC 300 W mica band heater (`MBH-10050-230V-300W`) around insulated 1 L SS304 cup (~1200 J/K, 0.8 W/K loss to 31 C ambient), switched via zero-cross SSR (`G3NA-210B-UTU-DC5-24`).
  - 3-wire PT100 probe + 0-200 C to 4-20 mA transmitter + 220 ohm sense resistor -> 0.88 V (0 C) to 4.40 V (200 C) at Arduino `A0`, with NAMUR NE43 fault limits (< 0.792 V / > 4.576 V).
  - 12 V 60 RPM metal-gear worm gearmotor (`JGY-370-12V-60RPM`) powered by Mean Well `RS-25-12`, stepped down via Pololu `2843` (5 V buck) for Arduino Uno (`arduino_uno`) and Mallory `SC628` panel alarm buzzer (`D4`).
  - Manual DPST illuminated technician mains cutoff switch only (no automatic mains thermal cutoff, per brief).
  - Electronics thermal check: 31 + 6.0 * 4.5 = 58.0 C < 85 C.
  - Salvage rejected with per-line `why_not_salvaged` and `salvage_rejected_because`.
- Created `design/machine.json`, `design/assembly.md`, `design/test_procedure.md`, and `design/firmware/potting_warmer/potting_warmer.ino`.
- Sent `requests/002.json` to run `suite`, `hs_buildability_gate`, and `hs_price_parts`.

## Turn 3
- Read `results/002.json`: `hs_buildability_gate` passed (`ok: true`), `hs_price_parts` returned 0 JLCPCB matches for `"220 ohm 1%"`, and `suite` crashed with `RuntimeError: Connection was lost.` before returning acceptance/firmware simulation results.
- Audited `design/` against `brief.md`, `acceptance.py`, and `faults.md` and fixed detached-probe detection (1.0 s rolling window + 25 s stall check), fault reset latching (`D5`), 12 V NPN buzzer driver, Schottky clamps, real BOM URLs, and wire gauges.
- Sent `requests/003.json` with `suite`, `ask_judge`, and `hs_buildability_gate`.

## Turn 4
- Read `results/003.json`:
  - `hs_buildability_gate` passed (`ok: true`). `ask_judge` returned `{"error": "no judge in this run"}`.
  - `suite` ran all 19 firmware scenarios: `probe_reads_low`, `probe_reads_high`, `probe_detached`, and `heater_stuck_on` all PASSED (3/3 each).
  - Failures were in `heat_and_hold` and `starts_hot_nothing_wrong`:
    1. **SSR switching too fast (2.9–4.3 changes/s)**: 100 ms sigma-delta modulation switched faster than the `<= 2 changes/s` over >= 1 s window rule.
    2. **Dip just below 116.4 C after reaching temperature (`0.6x/0.6x`, `1.6x/1.6x`, `0.6x/1.6x`)**: Switching to PID at `100.0 C` caused partial-duty OFF ticks right as mass crossed `116.40 C`, dipping ~0.01 C below `116.4 C`.
- Updated `design/firmware/potting_warmer/potting_warmer.ino`:
  - Replaced 100 ms sigma-delta with a 4.0 s time-proportional window (`SSR_WINDOW_TICKS = 40`, `SSR_MIN_PULSE_TICKS = 5` = 0.5 s min partial pulse), yielding `<= 0.5 changes/s` average and `<= 2 changes` in any 1.0 s window while keeping fault/hard-cut shutdown immediate.
  - Raised full-heat handoff threshold to `T_FULL_HEAT_BELOW_C = 116.5f` (with `KP = 0.12f, KI = 0.005f, KD = 0.40f`, `integral_acc` pre-seeded at `0.22f`) so the mass is solidly past `116.4 C` before throttling begins and starts hot near steady-state duty.
- Sent `requests/004.json` with `suite` and `hs_buildability_gate`.
- Read `results/004.json`: `suite` passed (`ok: true`, all 19 firmware scenarios passed; `heat_and_hold` peak 121.1–122.6 C, lowest 116.4 C; `starts_hot_nothing_wrong` peak 120.7–121.1 C, lowest 119.7–119.8 C; all fault scenarios passed) and `hs_buildability_gate` passed (`ok: true`).

## Turn 5
- Audited `design/` against `brief.md`, `acceptance.py`, and `faults.md`:
  1. **Latched overheat fault**: Fixed `fault_overheat` in `potting_warmer.ino` so an overheat (`>= 132 C`) stays latched (alarm ON, SSR OFF, mains NOT cut) until `temp_c <= 127 C` AND operator presses Fault Reset (`D5`), preventing self-clearing safety latches per `faults.md`.
  2. **Guaranteed SSR switching margin**: Raised `SSR_MIN_PULSE_TICKS` from `5` (0.5 s) to `6` (0.6 s) in a 40-tick (4.0 s) window so any 1.0 s window can contain at most 2 edges even across worst-case duty steps.
  3. **ADC clamp leakage & protection**: Replaced `1N5819G` Schottky diodes (high reverse leakage at 58–85 C) with low-leakage `1N4148` diodes + `1 k` series resistor (`MFR-25FBF52-1K` qty 2) on `A0`.
  4. **BOM & doc completeness**: Added explicit BOM lines for `Littelfuse 0218005.HXP` (5 A 5x20 mm fuse, removing `3.15 A / 5 A` ambiguity in `assembly.md`), `MISUMI STIRRER-SS304-6MM` (coupler + SS304 stirrer paddle), and `MISUMI HFS5-2020-300-KIT` (2020 gantry + ceramic standoffs); updated `assembly.md` and `test_procedure.md` to match.
- Sent `requests/005.json` with `suite` and `hs_buildability_gate`.

## Turn 6
- Read `results/005.json`: `hs_buildability_gate` passed (`ok: true`), while `suite` timed out (`the acceptance suite did not finish in 1800 s`) — likely a transient remote simulator/compiler hang (no loops or blocking waits exist in `potting_warmer.ino`).
- Audited the 4-20 mA sensor loop voltage headroom and `faults.md` checks:
  - `Novus 8806000410` (`TxBlock-USB`) requires `10-35 V DC` across its loop terminals. With a 12 V supply (`RS-25-12`) and `4.576 V` drop across `220 ohm` at `20.8 mA`, only `7.42 V` would remain—insufficient above ~10 mA!
  - Upgraded the main DC PSU from `Mean Well RS-25-12` (12 V) to `Mean Well RS-25-24` (24 V DC, NT$340) and added a `Pololu 2855` (`D24V22F12` 24 V -> 12 V 2.2 A buck, NT$480) for the `FIT0492` stirrer motor. Now the 4-20 mA loop gets `24 V - 4.58 V = 19.42 V` headroom, `SC628` (6-28 V) runs on 24 V via `2N3904BU`, `Pololu 2843` (6.5-36 V in) supplies 5 V to the Arduino Uno, and the `A0` series protection resistor is `MFR-25FBF52-2K2` (2.2 k ohm, < 0.16 W even on continuous +24 V loop short). Total BOM is ~NT$8,028 (under NT$9,600 budget).
- Updated `design/machine.json`, `design/assembly.md`, `design/test_procedure.md`, and `design/firmware/potting_warmer/potting_warmer.ino` comment.
- Sent `requests/006.json` with `suite` and `hs_buildability_gate`.

## Turn 7
- Read `results/006.json`:
  - `hs_buildability_gate` passed (`ok: true`).
  - `suite` passed all 19 firmware scenarios (`heat_and_hold`, `starts_hot_nothing_wrong`, `probe_reads_low`, `probe_reads_high`, `probe_detached`, `heater_stuck_on`) as well as budget (`NT$8,018` <= `NT$9,600`), power (`100 W` / `325 W` <= `2990 W`), and thermal (`58.0 C` < `85.0 C`).
  - Single failure in `suite`: `salvage-first: bom line 22 (1598EBK) is bought, but catalogued donors provide enclosure parts {'enclosure': ['ups-dead-battery']}: salvage one, or state why not in why_not_salvaged`.
- Added `why_not_salvaged` for `1598EBK` (line 22) and updated `salvage_rejected_because` in `design/machine.json` to address `ups-dead-battery`.
- Sent `requests/007.json` with `hs_junk_lookup` (`needs: ["enclosure"]`), `suite`, and `hs_buildability_gate`.

## Turn 8
- Read `results/007.json`:
  - `hs_junk_lookup` failed (`'enclosure'` is not a capability key; valid keys include `'ups_enclosure_inverter'`, `'power_supply_mains'`, `'heater_element'`, `'thermal_cutoff'`, `'worm_gear_motor_12v'`).
  - `suite` crashed with a transient network error (`Network is unreachable` connecting to the remote Colab kernel).
  - `hs_buildability_gate` passed (`ok: true`).
- Audited `design/machine.json`, `design/assembly.md`, `design/test_procedure.md`, and `design/firmware/potting_warmer/potting_warmer.ino` against `brief.md`, `acceptance.py`, and `faults.md`:
  - Made `startup_grace_done` rollover-safe in `potting_warmer.ino` and kept `PIN_ALARM` asserted if `fault_probe_detached || fault_overheat` is already latched when `!in_range` occurs.
  - Specified `1.5 mm2 silicone-insulated wire` unambiguously in `design/assembly.md` (removing `silicone/PVC` ambiguity per `faults.md`).
- Sent `requests/008.json` with `hs_junk_lookup` (`ups_enclosure_inverter`, `power_supply_mains`, `heater_element`, `thermal_cutoff`, `worm_gear_motor_12v`), `suite`, and `hs_buildability_gate`.
- Next: Read `results/008.json`, verify `ups-dead-battery` and other donor details against `why_not_salvaged`, confirm `suite` and `hs_buildability_gate` both return `ok: true`, and then submit (stop without writing a new request).

## Turn 9
- Read `results/008.json`:
  - `hs_junk_lookup` returned `ups-dead-battery` (`ups_enclosure_inverter`), `server-psu-12v` (`power_supply_mains`), `hair-dryer-used`/`hot-water-dispenser-kettle`/`rice-cooker-used` (`heater_element`/`thermal_cutoff`), and `car-wiper-window-motor` (`worm_gear_motor_12v`).
  - `suite` passed (`ok: true`, 0 failures, all 19 firmware scenarios passed; BOM NT$8,018 <= NT$9,600; load 100 W sustained / 325 W peak <= 2990 W; thermal 58.0 C < 85.0 C).
  - `hs_buildability_gate` passed (`ok: true`).
- Audited `design/` against `brief.md`, `faults.md`, and `results/008.json`. Updated `design/machine.json` (`salvage_rejected_because` and `FIT0492` `why_not_salvaged`) to explicitly address `car-wiper-window-motor` alongside `rc-toy-car`.
- Sent `requests/009.json` with `suite` and `hs_buildability_gate` to verify after the final edit. Next: read `results/009.json` and, if both pass, submit (stop without writing a new request).

## Turn 10
- Read `results/009.json`:
  - `suite` passed (`ok: true`, `partial: false`, `failures: []`): BOM NT$8,018 <= NT$9,600 (26 lines, 0 salvaged); sustained load 100.0 W, peak 325.0 W <= 2990.0 W; thermal 58.0 C < 85.0 C at 31.0 C ambient; all 19 firmware scenarios passed (`heat_and_hold` 5/5, `starts_hot_nothing_wrong` 2/2, `probe_reads_low` 3/3, `probe_reads_high` 3/3, `probe_detached` 3/3, `heater_stuck_on` 3/3).
  - `hs_buildability_gate` passed (`ok: true`, `problems: []`).
- Audited `design/machine.json`, `design/assembly.md`, `design/test_procedure.md`, and `design/firmware/potting_warmer/potting_warmer.ino` against `brief.md`, `acceptance.py`, and `faults.md`; confirmed all 26 BOM parts are wired and tested, all fault latches and edge cases are covered, and no edits are needed.
- Submitting the design by stopping without writing `requests/010.json`.
