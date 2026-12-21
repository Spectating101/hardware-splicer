# Notes (yours: read first, update before you stop)

## Turn 4
- Read `notes.md`, `brief.md`, `faults.md`, `acceptance.py`. Confirmed `run_command` is denied in this environment.
- Submitted `requests/001.json` (`hs_junk_lookup` and `hs_price_parts`).

## Turn 7
- Read `brief.md`, `faults.md`, `acceptance.py`, and `results/001.json`.
- Created initial full design in `design/`:
  - `design/firmware/agar_warmer/agar_warmer.ino`: Arduino Uno (ATmega328P) PD+I temperature control (`45.0 C` target, `<= 52.0 C` hard ceiling), 300ms startup grace, immediate out-of-range ADC gating (`[60, 900]`), rapid-drop & 30s heating plausibility watchdog for detached probe, commanded-OFF rise detector for SSR failed-closed, hot-start cooling-safe inhibit (`49.0 C` / `51.5 C`), EEPROM timer persistence (`0x0000-0x0004`), bit-banged TM1637 display, tiny 5V fan (`D6`), independent cutoff relay (`D8`).
  - `design/machine.json`: 20-line BOM with `origin: "new"`, real Digi-Key/Adafruit/Misumi/LCSC/Keenovo/Arduino URLs, `why_not_salvaged` on applicable lines, `salvage_rejected_because`, `power_budget` (`102.5 W <= 2300 W`), `thermal` (`34.0 + 1.5*14.0 = 55.0 C < 85.0 C`), `function` (`heated_mass` 1200 J/K, 1.5 W/K, 100 W SSR heater, NTC 8-point curve, 2.0 s lag, 50 C thermal cutoff), `controller`.
  - `design/assembly.md`: states `ambient_c = 34.0 C` reading followed, mechanical stack, complete wiring for every BOM item, first power-up steps.
  - `design/test_procedure.md`: 14 bench checks covering PE bond, insulation, calibration, timer EEPROM, probe faults, detached probe, SSR stuck closed, thermal switch, and thermal envelope.
- Updated `requests/002.json` to run `suite`, `hs_buildability_gate`, and `hs_price_parts`.
- Next: Read `results/002.json` and fix any `suite` or `function_checks` failures (e.g., `controller.catalog_id` or simulation edge cases).

## Turn 9
- Read `notes.md`, `brief.md`, `faults.md`, `acceptance.py`, `results/001.json`, `results/002.json`, and all `design/` files.
- Diagnosed two failure groups in `results/002.json`:
  1. `salvage-first` flagged bought BOM lines 9 (`879` display), 12 (`1591XXDSBK` enclosure), and 14 (`PS1240P02BT` buzzer) missing `why_not_salvaged`. Added `why_not_salvaged` to those lines (and added `office-copier-laser` rationale to line 7 `MF40100V1-1000U-A99`), plus updated `salvage_rejected_because`.
  2. `controller.sketch` SSR switching exceeded 2 changes/sec (`2.5-6.5` changes/s) because `onMs` was recomputed every 50 ms tick with noisy 50 ms derivative (`instRate` amplified 1 ADC bit quantization by 20x). Fixed `design/firmware/agar_warmer/agar_warmer.ino` to use a 2.0 s (`PWM_WINDOW_MS = 2000`) time-proportioning window with duty latched once per window (plus 4%/96% sliver clamping, immediate safety/over-clamp shutoff, and 1.0 s smoothed slope buffer `rateBuf`).
  3. Lowered `working_temp_c` from `45.0 C` to `43.0 C` (`HARD_SW_CLAMP_C = 44.2 C`, `HOT_INHIBIT_HI_C = 47.5 C`, `HOT_INHIBIT_LO_C = 46.5 C`) so normal operation stays cleanly below the `50 C ± 5 C` (`45 C` min) `CS705025Y` thermal switch trip tolerance (`faults.md` protective-switch margin), and cleaned up draft text in `design/assembly.md` and `design/test_procedure.md`.
- Submitted `requests/003.json` (`suite`, `hs_buildability_gate`, `ask_judge`).
- Next: Check `results/003.json` for suite pass and judge feedback (`Blocking: N`).

## Turn 10
- Read `notes.md`, `requests/003.json`, `results/003.json`, `brief.md`, `faults.md`, `acceptance.py`, and all `design/` files.
- `results/003.json` passed `suite` (all 19 simulation runs, thermal, power, BOM, salvage-first) and `hs_buildability_gate`; `ask_judge` returned `{"error": "no judge in this run"}`.
- Audited every BOM part against real datasheets/DigiKey specs and found & fixed 5 physical buildability mismatches:
  1. Replaced `Hammond 1591XXDSBK` (actually 152x82x51 mm, too small for 200x200 mm platen) with `Hammond 1554YAGY` (300x240x120 mm, $47.14).
  2. Replaced `Adafruit 879` (actually HT16K33 I2C, not TM1637) with `Seeed Studio 104030003` (Grove 4-Digit TM1637 display, $6.50) matching `D10`/`D11`.
  3. Replaced `C&K PTS645SM43SMTR92-LFS` (6x6mm SMT gull-wing switch) with `E-Switch RP3502ABLK` panel-mount SPST-NO pushbuttons ($2.47 x 3).
  4. Replaced passive transducer `TDK PS1240P02BT` with active 5V piezo indicator `PUI Audio AI-2429-TWT-5V-R` ($2.99) driven via a 3rd `PN2222ABU` + `1k` resistor on `D7` (keeps Uno pin current at ~4 mA instead of 25 mA).
  5. Added `Schurter 4301.1405` fuse drawer ($3.57) and `Littelfuse 0218002.MXP` 2A 250V 5x20mm slow-blow fuse ($0.65) for `DD11.0111.1111`.
  6. Aligned `NTCLE100E3103JB0` datasheet `B25/85 = 3977 K` across `agar_warmer.ino` (`BETA_K = 3977.0f`) and `machine.json` (`temp_probe.points`), and raised `OVERTEMP_LATCH_C` to `51.8f` (still < 52.0 C while `HOT_INHIBIT_HI_C = 47.5 C` cuts off `PIN_CUTOFF`).
- Updated `design/machine.json`, `design/firmware/agar_warmer/agar_warmer.ino`, `design/assembly.md`, and `design/test_procedure.md`.
- Created `requests/004.json` (`suite`, `hs_buildability_gate`, `hs_bom_check`).
- Next: Read `results/004.json` and, if everything passes cleanly, submit on the next turn.
