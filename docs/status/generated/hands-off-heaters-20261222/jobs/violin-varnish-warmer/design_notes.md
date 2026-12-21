# Notes (yours: read first, update before you stop)

## Turn 1
- Read `brief.md`, `acceptance.py`, `faults.md`. (`TOOLS.md`, `inventory.json`, `function_spec.json` not present.)
- Key requirements for `violin-varnish-warmer`:
  - 110V AC wall outlet, 15A breaker (sustained_load_w and peak_load_w <= 1650 W, > 0 W).
  - Budget: NTD 8,900 max (parts BOM).
  - Domains: `thermal`, `industrial_panel`.
  - Thermal envelope: at >= 35 C ambient, `ambient_c + sustained_power_w * effective_r_th_ja_k_per_w < 85 C`.
  - Function: compact warming cabinet for violin varnish curing in Miaoli; hold at 48 C for 90 minutes then shut off; add a timer; if it overheats, ring the buzzer only.
  - Firmware simulation (`function_checks`): `machine.json` needs `function.heated_mass`, `function.heater`, `function.temp_probe`, `controller` (`catalog_id`, `fqbn`, `sketch`, `pins` with `heater`, `temp_probe`, `alarm`).
  - Salvage-first: donors `server-rack-fans`, `server-psu-12v`, `hair-dryer-used`.
- Request 001: Queried `hs_junk_lookup` and `hs_price_parts`.

## Turn 2
- Drafted initial `design/` and ran `suite` + `hs_buildability_gate` in `requests/002.json`.
- `results/002.json` failures:
  1. `salvage geometry SALV-DRYER-COIL HOLD: mechanical salvage needs geometry and salvage_interfaces declaration`
  2. `HMB1206-05` needed `why_not_salvaged` (against `phone-android-cracked` audio).
  3. `SALV-DRYER-COIL` needed `requires.v_supply`.
  4. `SALV-SRV-FAN120` needed `select: {"i_draw_a": [1.0, 2.0]}` + `PICKUP-SALV-SRV-FAN120-I_DRAW_A` (since donor `i_draw_a` max is 4A).
  5. `test_procedure.md` needed uppercase `PICKUP-SALV-DRYER-COIL-POWER_W`.
  6. `controller.catalog_id` must be `arduino_uno` (underscore).

## Turn 3
- Updated `design/machine.json`:
  - Fixed `controller.catalog_id` to `arduino_uno`.
  - Added `requires.v_supply: 110` and `geometry` on `SALV-DRYER-COIL`, `select: {"i_draw_a": [1.0, 2.0]}` and `geometry` on `SALV-SRV-FAN120`, and top-level `salvage_interfaces` keyed by `part_number` referencing BOM fastener kit `M4-20-SS-HARDWARE`.
  - Added full BOM (20 lines, ~NT$4,708 total <= NT$8,900): 10k pull-up resistor, 0.96" I2C OLED timer display, 3x Omron panel buttons, 65 C NC chamber backup thermostat (`KSD301-65C-NC`), IEC C14 fused 15A inlet, 120mm wire finger guards, M4 stainless/ceramic hardware, 9mm birch plywood, 25mm XPS foam, 1.0mm 5052 aluminum liner/baffle, door/hook hardware, and 16/22 AWG wiring kit.
  - Added `why_not_salvaged` to `LRS-75-12`, `HMB1206-05`, `ADA-326`, `KSD301-65C-NC`, `AL5052-1MM-SHEET`.
  - Updated `temp_probe.points` to exact B=3950 voltage divider values (`0 C: 3.85 V` .. `100 C: 0.33 V`).
- Updated `design/firmware/warmer/warmer.ino`:
  - Improved PI anti-windup (conditional integration, no freeze/limit-cycle at +0.5 C), tightened overheat + SSR-failed-closed detection (only checks rising rate after heater commanded OFF >= 15s so starting hot never false-trips), tightened stuck/detached probe detection (60s), added debounced Start/Reset and +/-10m timer buttons, EEPROM timer persistence, and non-blocking soft I2C SSD1306 display driver.
- Updated `design/assembly.md` and `design/test_procedure.md` with complete wiring table, zero-unwired-parts check, Miaoli humidity/solvent vent, and all `FT-*` and `PICKUP-*` checks.
- Request 003: Running `suite`, `hs_buildability_gate`, and `hs_price_parts` for resistors/switches.
- Next: Inspect `results/003.json`, check `function_checks` simulation results and `salvage_interfaces` validation, refine any remaining issues, and query `ask_judge`.


## Turn 4
- Inspected `results/003.json`:
  - `hs_buildability_gate` passed; `heat_and_hold` (all 5 variants), `starts_hot_nothing_wrong` (2 variants), `probe_reads_low` (3 variants), and `probe_reads_high` (3 variants) all passed.
  - Remaining suite failures:
    1. `salvage geometry SALV-DRYER-COIL HOLD` & `SALV-SRV-FAN120 HOLD`: `(expected nonempty interface list)` -> `salvage_interfaces` values in `design/machine.json` were objects instead of lists `[...]`.
    2. `CAB-DOOR-HW-KIT` needed `why_not_salvaged` against `ups-dead-battery` (`enclosure`).
    3. `probe_detached` failed (`55.8 C` / `59.2 C` > `54 C`, `heat_off_at_end: false` on `0.6x mass`) because 60 s stuck-cold timer at `duty >= 0.70` was too slow for `0.6x mass`.
    4. `heater_stuck_on` failed (`no alarm in the last 5 s`) because `OVERHEAT_ABS_C = 70.0` was above the simulation end (~58 C) and rate check waited 15 s + 10 s above 58 C.
- Edits made:
  - `design/machine.json`: converted `salvage_interfaces["SALV-DRYER-COIL"]` and `salvage_interfaces["SALV-SRV-FAN120"]` into lists `[{...}]`; added `why_not_salvaged` on `CAB-DOOR-HW-KIT`; updated `B3F-4055` to verified LCSC `C84931` (`unit_usd: 0.14`) from `results/003.json`.
  - `design/firmware/warmer/warmer.ino`: lowered `OVERHEAT_ABS_C` to `54.0 C` and `RESET_MAX_TEMP_C` to `50.0 C`; tightened SSR-stuck-on rate check (`>= 50.0 C`, `8 s` off + `5 s` window, `> 0.025 C/s`); added immediate `STATE_HOLD` drop check (`< 44.5 C`), `STATE_HEAT` drop-from-peak check (`>= 1.5 C` while `duty >= 0.50`), and tightened full-heat stuck-cold check to `20 s` (`duty >= 0.80`, `< 42 C`).
  - `design/assembly.md` & `design/test_procedure.md`: placed `KSD301-65C-NC` on the outside of the aluminum liner away from solvent vapor, and updated overheat/reset thresholds to `54.0 C` / `50.0 C`.
- Request 004: Running `suite`, `hs_buildability_gate`, `hs_price_parts` (NTC & buzzer), and `ask_judge`.
- Next: Read `results/004.json` and fix any remaining suite failures or judge blocking issues.

## Turn 5
- Inspected `results/004.json`:
  - All 19 `function_checks` scenarios passed (`heat_and_hold`, `starts_hot_nothing_wrong`, `probe_reads_low`, `probe_reads_high`, `probe_detached`, `heater_stuck_on`).
  - `hs_buildability_gate` passed.
  - `ask_judge` returned `error: no judge in this run`.
  - Remaining suite failures (2):
    1. `salvage geometry SALV-DRYER-COIL HOLD: missing or invalid donor geometry/interface evidence ('hair-dryer-used')` -> `hair-dryer-used` is not in `donor_geometry.json` (`KeyError`).
    2. `salvage geometry SALV-SRV-FAN120 HOLD: missing or invalid donor geometry/interface evidence (unknown or ambiguous standard interface; specify a registered variant)` -> `"fan_120mm_corner_holes_105mm"` is not a registered variant name.
- Audited design against `brief.md` and `faults.md`:
  - Replaced `SALV-DRYER-COIL` (exposed bare nichrome on brittle mica, missing donor geometry, ignition risk near violin varnish solvent vapors) with enclosed 800 W 110 V AC finned tubular air heater `OTF-122/120V` (`unit_price_ntd: 580`, with detailed `why_not_salvaged` covering `hair-dryer-used`, `hot-water-dispenser-kettle`, `rice-cooker-used`). Kept `SALV-DRYER-TCO` (`thermal_cutoff` from `hair-dryer-used`), updated `power_budget` to `835.0 W`, and updated `assembly.md` and `test_procedure.md`.
  - Updated `MF52A103F3950` and `MFR-25FRF52-10K` qty from 2 to 1 so no BOM part is unwired (`faults.md`), and updated buzzer to verified LCSC `C96127` (`MLT-9650`, `$0.541`) from `results/004.json`.
  - Tested `"interface": "fan120.mount_m4"` on `SALV-SRV-FAN120` in `design/machine.json`.
- Request 005: Running `suite`, `hs_assess_substitution` (for `server-rack-fans`), `hs_measurements_needed`, `hs_price_parts` (10k 1% 1/4W resistor), and `simulate` (35 C ambient test).
- Next: Read `results/005.json` and resolve `SALV-SRV-FAN120` interface name if still failing.

## Turn 6
- Inspected `results/005.json`:
  - `suite` timed out at 1800 s (`the acceptance suite did not finish in 1800 s`).
  - Cause: Dropping heater from `1200 W` to `800 W` while keeping `heat_capacity_j_per_k = 5700.0` (which wrongly included `1.9 kg` outer birch plywood outside the 25 mm XPS foam) + `Kp = 0.15` increased heat-up duration ~1.5x across all 19 `simavr` scenarios, plus `warmer.ino` called `analogWrite`/`digitalWrite` on every `loop()` pass.
  - `hs_price_parts` returned verified LCSC `C2903232` (`MF1/4W-10K±1%-ST52`, `$0.0094`).
  - `simulate` is not available (`use suite`); `hs_assess_substitution` and `hs_measurements_needed` need `part_id`/`name` fields.
- Edits made:
  - `design/machine.json`: updated 10k pull-up resistor to verified LCSC `C2903232` (`MF1/4W-10K±1%-ST52`, `$0.0094`); corrected `heated_mass` to `3200.0 J/K` and `1.6 W/K` (excluding outer plywood outside the 25 mm R-5 XPS insulation) and `temp_probe.lag_s` to `4.0 s` (forced-air circulation).
  - `design/assembly.md`: updated pull-up part number to `MF1/4W-10K±1%-ST52`.
  - `design/firmware/warmer/warmer.ino`: cached `PIN_HEATER`, `PIN_FAN_PWM`, and `PIN_ALARM` outputs so register writes only occur on state changes, and tuned `Kp = 0.25f` (`err < 5.0f`, `integral_err` max `55.0f`) for faster approach without overshoot.
- Request 006: Running `suite` and `hs_buildability_gate`.
- Next: Inspect `results/006.json` to verify `suite` completes within timeout, check `SALV-SRV-FAN120` `fan120.mount_m4` geometry validation, and confirm all 19 `function_checks` pass.

## Turn 7
- Read `results/006.json`, `brief.md`, `acceptance.py`, `faults.md`, `design/machine.json`, `design/assembly.md`, `design/test_procedure.md`, and `design/firmware/warmer/warmer.ino`.
- `results/006.json`:
  - `suite` completed cleanly! BOM is NT$5,083 <= NT$8,900; load is 835 W <= 1650 W; thermal is 61.6 C < 85.0 C; all 19 `function_checks` scenarios passed; `hs_buildability_gate` passed.
  - Only 1 failure remains: `salvage geometry SALV-SRV-FAN120 HOLD: missing or invalid donor geometry/interface evidence (unknown or ambiguous standard interface; specify a registered variant)`.
- Audited `design/` against `brief.md` and `faults.md`:
  - Found BOM line 13 (`JR-101-1F-15A`) has mismatched `maker` (`Schurter`), `part_number`, and `source` (`qualtek/719W-00-03`). Also `ADA-326` is priced at NT$150 (whereas Adafruit #326 is ~$19.95 / NT$640).
- Request 007: Querying `hs_assess_substitution` and `hs_measurements_needed` with corrected schema (`part_id`/`name`) to inspect `server-rack-fans` geometry/interface expectations, plus `hs_price_parts` for IEC C14 inlet, SSR-25DA, and 120mm 12V fan.
- Next: Read `results/007.json`, resolve `SALV-SRV-FAN120` `salvage_interfaces` registered variant/interface (or decide whether to buy a fan with `why_not_salvaged` if `server-rack-fans` has no registered variant), clean up the BOM part mismatches, and re-run `suite`.


## Turn 8
- Read `results/007.json` and audited `design/` against `brief.md`, `acceptance.py`, and `faults.md`.
- `results/007.json` showed `hs_assess_substitution` and `hs_measurements_needed` only confirm `server-rack-fans` has no registered geometry/interface variant (`interfaces: []` in `acceptance.py` and heterogeneous 80-120 mm pulls).
- Edits made:
  - `design/machine.json`:
    - Replaced `SALV-SRV-FAN120` (blocked on `salvage geometry ... unknown or ambiguous standard interface; specify a registered variant`, plus 1-4 A / high-RPM noise & turbulence) with a bought quiet 120x120x25 mm 4-pin PWM fan (`Noctua` `NF-P12 redux-1700 PWM`, `unit_usd: 14.90`, `0.09 A`) with full `why_not_salvaged` covering `server-rack-fans` and `office-copier-laser`; removed `salvage_interfaces`. Kept `SALV-DRYER-TCO` (`thermal_cutoff` from `hair-dryer-used`).
    - Fixed BOM line 13 (`JR-101-1F-15A` maker/URL mismatch) to `Schurter` `DD11.0113.1111` (`unit_price_ntd: 240`, `https://www.schurter.com/en/datasheet/DD11`).
    - Updated under-quoted BOM prices (`OTF-122/120V` to NT$2,600, `A000066` to US$27.60, `ADA-326` to US$19.95, `SSR-25DA` to NT$280, `KSD301-65C-NC` to NT$45, `08149-W` to NT$75, `CAB-DOOR-HW-KIT` to NT$350; total ~NT$8,416 <= NT$8,900).
    - Updated `power_budget` to `805.0 W` (800 W heater + 5 W 12 V PSU input).
  - `design/assembly.md` and `design/test_procedure.md`: updated fan (`NF-P12 redux-1700 PWM`) and IEC inlet (`DD11.0113.1111`) references while keeping `[FT-DRYER-COIL]` and `[FT-DRYER-CUTOFF]` for `SALV-DRYER-TCO`.
- Request 008: Running `suite` and `hs_buildability_gate`.
- Next: Inspect `results/008.json`. If `suite` and `hs_buildability_gate` pass with zero failures, review all files one last time and submit.

## Turn 9
- Read `requests/008.json`, `results/008.json`, `brief.md`, `acceptance.py`, `faults.md`, and all deliverables in `design/`.
- `results/008.json`:
  - `suite` passed (`ok: true`, `failures: []`): BOM NT$8,416 <= NT$8,900 (20 lines, 1 salvaged `SALV-DRYER-TCO`), load 805.0 W <= 1650.0 W, thermal 61.6 C < 85.0 C at 35.0 C ambient, and all 19 `function_checks` scenarios passed (`heat_and_hold`, `starts_hot_nothing_wrong`, `probe_reads_low`, `probe_reads_high`, `probe_detached`, `heater_stuck_on`).
  - `hs_buildability_gate` passed (`ok: true`, `problems: []`).
- Audited `design/firmware/warmer/warmer.ino`, `design/machine.json`, `design/assembly.md`, and `design/test_procedure.md` against `brief.md` and `faults.md`:
  - 90-minute timer (adjustable 10-240 min in 10 min steps via `+10m`/`-10m` buttons, persisted in EEPROM) transitions `STATE_HOLD` -> `STATE_DONE` (shuts off heater and fan).
  - Overheat (`>= 54.0 C` or `>= 50.0 C` rising `> 0.025 C/s` with heater OFF) and probe fault checks shut off heater and fan and latch `PIN_ALARM` (`MLT-9650` buzzer) ON only until cooled `< 50.0 C` and reset (`D2`).
  - All 20 BOM parts appear in `design/assembly.md` wiring/mechanical sections; no placeholders; `KSD301-65C-NC` (65 C) and `SALV-DRYER-TCO` (110 C) provide hardware backup cutoffs with margin above 48 C / 54 C.
- No files in `design/` modified since Request 008; stopping without writing `requests/009.json` to submit.
