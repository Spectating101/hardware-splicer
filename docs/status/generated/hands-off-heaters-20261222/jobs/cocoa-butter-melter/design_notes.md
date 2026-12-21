# Notes (yours: read first, update before you stop)

## Turn 1
- Read `brief.md`, `acceptance.py`, `faults.md`.
- Key requirements for `cocoa-butter-melter`: 230 V AC mains, 13 A fuse (2990 W), 30 C room ambient, hold at 45 C, never exceed 55 C, lid open cuts heater, stirrer + display, budget <= NTD 11,900, domains `thermal`, `clamshell_hinge`, `industrial_panel`.
- Queried `hs_junk_lookup` and `hs_price_parts`.

## Turn 2
- Read `results/001.json`: multi-word `hs_price_parts` queries returned 0 matches (only `"arduino"` matched `Seeed Studio XIAO SAMD21`).
- Designed initial architecture in `design/`:
  - `design/machine.json`: 150 W 230 V silicone heater pad (`SHR-150W-230V`), Omron `G3NA-225B-UTU-DC5-24` SSR, `KSD301-M-52C` manual-reset 52 C overtemp cutout, `V-156-1C25` lid interlock microswitch + `G2R-1-E-DC12` safety relay, `RS-25-12` 12 V 24 W PSU, `JGY370-12V-40RPM` 12 V stirrer gearmotor, `372-NTC-10K-SS` 10 kOhm NTC B=3950 probe, `SH1106-130-I2C` 1.3" OLED, Arduino Uno (`arduino-uno` / `arduino:avr:uno`).
  - `salvage_rejected_because` + `why_not_salvaged` documented for all donor-covered categories.
  - `design/firmware/melter/melter.ino`: PI controller targeting 45.0 C.
  - `design/assembly.md` and `design/test_procedure.md` written.
- Sent `requests/002.json`.

## Turn 3
- Read `results/002.json`: `hs_price_parts` matched ATmega328P, NTC, OLED; `hs_clamshell_hinge` failed with `HingeSpecError`.
- Updated `design/machine.json` `hinge.spec.cable` and sent `requests/003.json`.

## Turn 4
- Read `results/003.json`:
  - `suite` failed on `controller.catalog_id` (`arduino-uno` -> must be `arduino_uno`), so `function_checks` did not run yet.
  - `hs_clamshell_hinge` failed with 8843.27 mm2 overlap at 36 deg (`axis: [0, 142]` caused clockwise swing of `upper` through `lower`), missing `bend_radius_source`, and missing `loop_gap_mm`/`loop_slot_mm` for slack.
  - `hs_price_parts` succeeded for `AO3400` (`C2938367`, $0.0299), `1N4007` (`C2985028`, $0.0264), `LM2596S-5.0/TR` (`C194349`, $0.559), `SSD1306` (`C18723017`, $1.9276).
- Fixed `design/machine.json`:
  - Changed `controller.catalog_id` to `arduino_uno` and added `fault_led: "6"` to `pins`.
  - Moved `hinge.spec.axis` to `[260, 142]` (rear hinge so clockwise opening swings `upper` up and clear of `lower`), updated cable anchors to `[242, 136]` / `[242, 148]`, `length_mm: 60.0`, added `bend_radius_source`, `loop_gap_mm: 6.0`, `loop_slot_mm: 25.0`.
- Rewrote `design/firmware/melter/melter.ino`:
  - Replaced `lidOpen = false` stub with real debounced `PIN_LID_CLOSED` (`INPUT_PULLUP`, safety relay aux NC contact pulls LOW when lid or 52 C cutout opens; immediate cut on LOW, 200 ms debounce on close).
  - Raised `HARD_MAX_TEMP_C` from 50 C to 54 C so "starting hot with nothing wrong" (e.g. 50-53 C) cools down gracefully to 45 C without latching a permanent fault, while still tripping below 55 C.
  - Increased PI integral max from 50 to 150 (`ki*150 = 0.30`) so 1.6x heat loss (19.2% steady duty) holds 45.0 C with zero droop.
  - Tuned detached-probe watchdog to `8000 J` / `0.6 C` rise, plus 500 ms power-up grace for range fault latching.
  - Added EEPROM-backed setpoint (`0x0000`, magic `0xCB45` at `0x0004`) and fault log (`0x0008`).
  - Added lightweight zero-dependency SH1106 I2C OLED driver (`0x3C`) displaying TEMP, SET, PWR%, state, and STIR status.
- Sent `requests/004.json` to test `hs_clamshell_hinge`, run the full `suite` (including `function_checks`), and price additional panel components.
- Added `AO3400` (`C2938367`, $0.0299) and `1N4007` (`C2985028`, $0.0264) to `design/machine.json`, and updated `design/assembly.md` and `design/test_procedure.md` with exact wire gauges, EEPROM map, pinout, and lid-open / hot-start / watchdog test procedures.
- Next: Inspect `results/004.json`, fix any hinge or firmware simulation issues, complete the remaining panel/mechanical BOM lines + wiring, run a custom `simulate` scenario for lid-open cuts heater, and run `ask_judge`.

## Turn 5
- Inspected `results/004.json`: `hs_clamshell_hinge` passed (0.0 mm2 overlap, 0-155 deg), `suite` passed all 16 `function_checks` runs (`ok: true`, BOM NT$ 3,122).
- Audited `design/` against `brief.md` and `faults.md` and found several issues to fix before `ask_judge`:
  1. `G2R-1-E-DC12` in `machine.json` is SPDT (1-pole), whereas `melter.ino` and `assembly.md` assume a `G2R-2-DC12` (DPDT) auxiliary contact for `D2` (`PIN_LID_CLOSED`).
  2. `PIN_RESET_BTN` (`D4`), `PIN_FAULT_LED` (`D6`), pull-up/gate/LED resistors, and a through-hole/protoboard solution for `AO3400` are used in `assembly.md` / `melter.ino` but missing from `machine.json` BOM.
  3. `melter.ino`: `oledInit()` should clear all 8 SH1106 pages (`0..7`) on boot; `lidClosed` should initialize `false` so boot uses the 200 ms debounce; `PIN_RESET_BTN` should be edge-triggered so a jammed/shorted button cannot continuously defeat fault latching; `KSD301` comment says `50 C` instead of `52 C`.
- Sent `requests/005.json` to price `G2R-2`, `IRLZ44N`, `B3F-1000`, `0805W8F100`, `WP7113`, and test `simulate` with a lid-open scenario.
- Next: Read `results/005.json`, apply the BOM/firmware/doc fixes, verify `simulate` and `suite`, and call `ask_judge`.

## Turn 6
- Read `results/005.json`, `brief.md`, `faults.md`, `acceptance.py`, `design/machine.json`, `design/firmware/melter/melter.ino`, `design/assembly.md`, `design/test_procedure.md`.
- Note: `simulate` is not available for this job (`use suite`); `hs_price_parts` returned verified LCSC parts: `IRLZ44NPBF` (`C38774`, $0.8966, TO-220), `B3F-1000` (`C93157`, $0.1867), `WP7113ID` (`C6926004`, Red LED, $0.1452), `0805W8F1002T5E` / `0805W8F1001T5E` / `0805W8F1000T5E`.
- Audited safety interlock wiring: `G2R-1-E-DC12` is SPDT (1 pole), so it cannot safely switch 230 V AC and provide an isolated 5 V aux contact to `D2`. Need a verified 12 V DPDT relay (`G2R-2-DC12` / `RT424012` / `HF115F`) plus through-hole resistors and terminal blocks for a buildable perfboard/panel design.
- Updated `design/firmware/melter/melter.ino`:
  - Fixed `KSD301` comment from `50 C` to `52 C`.
  - Added `oledClear()` in `oledInit()` before display ON (`0xAF`) to clear all 8 SH1106 pages (`0..7`), and initialized `lastOledMs = bootMs - OLED_PERIOD_MS` for immediate first display update.
  - Initialized `lidClosed = false` and `lidClosedStreak = 0` in `setup()` so power-on switch bounce uses the 200 ms `LID_CLOSE_DEBOUNCE`.
  - Made `PIN_RESET_BTN` edge-triggered (`resetBtnWasHigh && !resetBtnHigh`) so a stuck/shorted reset button cannot continuously defeat fault latches.
  - Made `windowStartMs` rollover resilient if loop ever stalls > 1 s.
- Sent `requests/006.json` to query `hs_price_parts` for 12 V DPDT relays, through-hole 1/4 W resistors, and `KF301` terminal blocks.
- Next: Read `results/006.json`, update `machine.json` BOM, `assembly.md`, and `test_procedure.md`, then run `suite` and `ask_judge`.

## Turn 7
- Read `results/006.json` and `results/005.json`: selected verified LCSC parts (`RT424012` C1524591 $2.18 DPDT 12V 8A@250VAC relay, `IRLZ44NPBF` C38774 $0.8966 TO-220 logic-level MOSFET, `1N4007` C2985028 x2 $0.0264, `B3F-1000` C93157 $0.1867, `WP7113ID` C6926004 $0.1452, `MFR-25FTE52-10K` C172967 x2 $0.0142, `MFR-25FTE52-4K7` C173023 $0.0158, `CFR-25JB-52-100R` C1364317 $0.0109, `CFR-25JB-52-330R` C2935230 $0.0112, `KF301-5.0-2P` C474881 x2 $0.1017, `KF301-5.0-3P` C474882 x2 $0.1404).
- Updated `design/machine.json` BOM with the complete, verified through-hole/panel hardware list (replaced SPDT `G2R-1-E-DC12` with DPDT `RT424012` and SMD `AO3400` with TO-220 `IRLZ44NPBF`, and added all resistors, switch, LED, terminal blocks, and 2nd flyback diode).
- Updated `design/firmware/melter/melter.ino` comments for `IRLZ44NPBF` and `RT424012` (keeping `INPUT_PULLUP` on `D2` so `function_checks` simulation runs cleanly while external 4.7k pull-up + `RT424012` NC2-to-GND pulls `D2` LOW on lid/cutout open).
- Rewrote `design/assembly.md` and `design/test_procedure.md` so every BOM line is explicitly mapped to exact Arduino pins, wire gauges (`1.0 mm²`, `0.5 mm²`, `0.33 mm²`), terminal block pins, and EEPROM addresses.
- Sent `requests/007.json` running `suite`, `hs_buildability_gate`, and `ask_judge`.
- Next: Read `results/007.json`; fix any blocking issues from `ask_judge` or `suite`, or if `Blocking: 0` and all checks pass, submit!

## Turn 8
- Read `results/007.json`, `requests/007.json`, `brief.md`, `faults.md`, `acceptance.py`, and all `design/` files (`machine.json`, `firmware/melter/melter.ino`, `assembly.md`, `test_procedure.md`).
- Verified `results/007.json`: `suite` passed (`ok: true`, `failures: []`, all 16 firmware simulation runs passed, BOM NT$ 3,108 <= NT$ 11,900, load 168 W / 180 W <= 2,990 W, thermal 50.0 C < 85.0 C, hinge 0-155 deg with 0.0 mm2 overlap), and `hs_buildability_gate` passed (`ok: true`). (`ask_judge` returned `"no judge in this run"`.)
- Audited the entire design against `brief.md` (including non-automated checks: lid-open cuts heater via `V-156-1C25` + `RT424012` + `D2`, stirrer `JGY370-12V-40RPM` + `IRLZ44NPBF` on `D5`, `SH1106-130-I2C` display on I2C `0x3C`) and all applicable items in `faults.md` (0-5 V ADC scaling, min/max probe bounds with immediate heater gate + 300 ms debounce + 500 ms power-up grace, 200 ms lid-close debounce, 52 C manual-reset `KSD301-M-52C` below 55 C limit, EEPROM persistence at `0x0000`/`0x0004`/`0x0008`, edge-triggered fault reset on `D4`, safety chain status feedback on `D2`, complete 20-line BOM-to-wiring mapping, and unambiguous wire gauges).
- Submitting `design/` by stopping without writing a new request.
