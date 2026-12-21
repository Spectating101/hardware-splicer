# Notes (yours: read first, update before you stop)

## Turn 1
- Read `brief.md`, `faults.md`, `acceptance.py`. Checked `TOOLS.md`, `inventory.json`, `function_spec.json` (none present).
- Key requirements from `brief.md` & `acceptance.py`:
  - Job: small herbal oil infuser for a Chiang Mai clinic.
  - Power: 220 V AC wall supply -> 24 V DC adapter; budget <= NTD 7,100.
  - Open reader disagreement (`mains_v` 220V vs nothing; `supply_v` 24V vs 220V): must state in `design/assembly.md` which reading the design follows.
  - Target temperature: hold at 165 F = 73.9 C (with simulated firmware check across 0.6x and 1.6x mass and loss, hot start, stuck probe at both ends, detached probe).
  - Tip-over detection & log event in non-volatile memory; timer and display.
  - Salvage-first: `salvage_needs` are `display` (`phone-android-cracked`) and `high_current_dc_24v` (`printer-3d-broken`).
- Sent `requests/001.json` querying `hs_junk_lookup` and `hs_price_parts`.

## Turn 2
- Read `results/001.json` (`hs_junk_lookup` returned `phone-android-cracked` and `printer-3d-broken` details; all 5 multi-word `hs_price_parts` queries returned 0 matches).
- Created initial complete design under `design/`:
  - `design/machine.json`: 13 sourced BOM lines (~NT$4,245 total, well under NT$7,100), `salvage_rejected_because` + `why_not_salvaged` on PSU and OLED, `power_budget` (220V AC wall draw + 24V DC rail), `thermal` (40 C clinic ambient -> 56.8 C electronics), `controller` (`arduino_nano`, `arduino:avr:nano`, pin 9 heater, pin A0 temp probe), `function` (`350 J/K`, `0.20 W/K`, 40 W MOSFET silicone pad, 10k B3950 NTC divider points, `lag_s: 5.0`).
  - `design/electrical/power_path.cir`: ngspice deck modeling 24 V adapter + fuse + reverse-polarity P-FET + TVS + decoupling + 24 W nominal load + 5 V buck pulse, measuring `vout_min` / `vout_max`.
  - `design/firmware/infuser/infuser.ino`: dependency-free Arduino sketch using `<Wire.h>` and `<EEPROM.h>` only; PI heater control for 73.89 C (165 F), instant gating + debounced latch for short/open probe & overtemp, thermal rate-of-rise detached-probe watchdog, MPU-6050 tip-over detection with EEPROM ring-buffer logging (`0x0020+`), countdown timer, SSD1306 OLED & buttons.
  - `design/assembly.md` and `design/test_procedure.md`.
- Sent `requests/002.json` to run `suite`, `hs_buildability_gate`, and single-keyword `hs_price_parts` queries (`LM2596`, `ATmega328P`, `IRLZ44`, `NTC`).
- Next: inspect `results/002.json` (especially any `suite` / `function_checks` / `ngspice` / `catalog_id` feedback), fix any failures, run `simulate` for tip-over / timer / edge cases, and consult `ask_judge` before final submission.

## Turn 3
- Read `results/002.json`, `acceptance.py`, `brief.md`, `faults.md`, and all `design/` files.
- Root-caused the 4 `suite` failures in `results/002.json`:
  1. `ngspice` `rc=1`: `D_TVS v24_rail 0 D_SMBJ26A` in `design/electrical/power_path.cir` had anode on `v24_rail` (+24 V) and cathode on `GND`, forward-biasing the diode at `IC=24.0 V`. Fixed polarity (`D_TVS 0 v24_rail D_SMBJ26A`) and placed `R_ESR1` in series with `C_BULK1`.
  2. `controller.catalog_id`: `arduino_nano` is not in `function_checks` supported list (`arduino_uno`, `arduino_mega_2560`, etc.). Switched controller to `arduino_uno` (`arduino:avr:uno`, BOM `Arduino A000066` Uno Rev3 at NT$885) and updated `assembly.md`, `test_procedure.md`, and `infuser.ino`.
  3. `salvage-first`: BOM line 5 (`KEENOVO-24V40W-70MM`) and BOM line 13 (`1591XXDSBK`) lacked `why_not_salvaged` fields for catalogued heater donors (`toaster-oven-used`, `hair-dryer-used`, `hot-water-dispenser-kettle`, `rice-cooker-used`) and enclosure donor (`ups-dead-battery`). Added `why_not_salvaged` explanations to both lines and updated `salvage_rejected_because`.
- Audited `design/firmware/infuser/infuser.ino` against `faults.md` and `function_checks` scenarios (0.6x/1.6x mass & loss, hot start, stuck probe, detached probe, tip-over):
  - Changed `az_g` in `readMpuTipped` from `fabsf(...)` to signed `az_g < TILT_AZ_MIN_G` so 180-deg upside-down tip-over is also caught.
  - Tightened detached-probe watchdog (`DETACH_SETTLE_MS=20000`, `DETACH_WINDOW_MS=45000`, `DETACH_MIN_RISE_C=0.6`, threshold `TARGET_TEMP_C - 3.0`), tuned PI (`Kp=55, Ki=2.0`), raised `OVERTEMP_LIMIT_C=92.0`, defaulted timer to `120` min.
  - Cleaned up `test_procedure.md` (removed leftover self-questioning text).
- Sent `requests/003.json` to run `suite`, `hs_buildability_gate`, and `ask_judge`.
- Next: inspect `results/003.json` (especially `function_checks`, `ngspice`, and judge feedback), fix any remaining issues, run `simulate` for custom edge-case scenarios if needed, and submit when `Blocking: 0` and all checks pass.


## Turn 4
- Read `requests/003.json`, `results/003.json`, `brief.md`, `faults.md`, `acceptance.py`, and all `design/` files.
- `results/003.json` showed 15/16 `function` runs passed, BOM/salvage-first/ngspice/spice_fidelity/`hs_buildability_gate` all passed, and `ask_judge` returned `no judge in this run`.
- Root-caused the single remaining failure: `controller.sketch (probe_detached, 0.6x mass, 0.6x loss): reached 83.9 C after the fault, above 80.551 C`.
  - Because `DETACH_SETTLE_MS=20000` + `DETACH_WINDOW_MS=45000` = 65 s, on `0.6x` mass/loss (210 J/K, 0.12 W/K) when the probe detaches near hold (73.9 C), full 40 W heat for 65 s drives temperature up ~10 C to 83.9 C.
  - Updated `design/firmware/infuser/infuser.ino` to `DETACH_SETTLE_MS = 6000UL`, `DETACH_WINDOW_MS = 18000UL` (24 s total), `DETACH_MIN_RISE_C = 0.30f`. Checked slowest heat-up case (`1.6x mass, 1.6x loss` near 71 C with 5 s probe lag): rises ~0.75 C in 18 s (>2.5x above 0.30 C threshold), while `0.6x` detached probe trips in ~24 s around ~77.6 C (< 80.551 C limit).
- Audited `design/` against `faults.md` and `brief.md`: cleaned up `within ~70 s` -> `within 30 s` and `0x0020+` -> `0x0020..0x019F` in `design/test_procedure.md`.
- Sent `requests/004.json` to run `suite` and `hs_buildability_gate`.
- Next: verify `results/004.json` passes `suite` cleanly (16/16 function runs + all gates) and submit if all green.

## Turn 5
- Read `requests/004.json`, `results/004.json`, `brief.md`, `faults.md`, `acceptance.py`, and all 5 files under `design/`.
- Verified `results/004.json`:
  - `suite`: `ok: true`, `failures: []`, 16/16 firmware simulation runs passed (including `probe_detached` at `0.6x mass, 0.6x loss` peaking at `77.4 C`), `power_sim` `vout_min=24.03706 V`, `vout_max=24.03874 V` (within `[22.8, 25.2] V`), `spice_fidelity` `component_level`, `bom` `total_ntd=4305` (<= 7100), salvage-first rationale verified.
  - `hs_buildability_gate`: `ok: true`, `problems: []`.
- Audited all `design/` files against `brief.md` (220 V AC mains / 24 V DC adapter architecture, 165 F / 73.9 C hold, MPU-6050 tip-over detection + EEPROM logging, countdown timer, SSD1306 display, reader disagreement resolved in `design/assembly.md`, tip-over + bench tests in `design/test_procedure.md`) and `faults.md` (no defects found).
- No edits made to `design/`; stopping without writing `requests/005.json` to submit the verified design.
