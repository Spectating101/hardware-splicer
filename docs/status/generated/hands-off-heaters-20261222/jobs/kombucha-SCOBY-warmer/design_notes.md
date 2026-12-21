# Notes (yours: read first, update before you stop)

## Turn 1
- Read `brief.md`, `faults.md`, `acceptance.py`. `TOOLS.md`, `inventory.json`, `function_spec.json` are not present.
- Job: `kombucha-SCOBY-warmer`, budget NTD 3900, 110V AC 15A breaker (1650 W max), ambient 22 C, hold >= 24 C overnight, under-jar warmer for kombucha, turn on at 6 am for a quick check, keep a timer and a small fan.
- Domains: `thermal`, `industrial_panel`, plus compiled firmware functional check (`function.*` + `controller.*` in `machine.json`).
- Salvage donor suggested: `server-rack-fans` (`cooling_blower`).
- Sent `requests/001.json` with `hs_junk_lookup` and `hs_price_parts` queries to gather real parts, prices, URLs, and donor details.
- Next: Read `results/001.json`, design architecture, select controller, parts, heater, sensor, RTC, fan, enclosure, and write initial `design/` files.

## Turn 2
- Read `results/001.json`: `hs_junk_lookup` returned `server-rack-fans` (`cooling_blower`, 12V 1.0-4.0A 60-252.85 CFM, `FT-SRVFAN-SPIN`, NT$80-250 Shopee) and `server-psu-12v` (`psu_12v`, 12V 50-62A, NT$300-650 Ruten). `hs_price_parts` returned 0 matches for module queries (it searches JLCPCB electronic components).
- Designed initial architecture under `design/`:
  - `design/sketch/kombucha_warmer/kombucha_warmer.ino`: ATmega328P firmware with 10k NTC B=3950 measurement, immediate out-of-range gate + 500ms fault latch, 35C SCOBY overtemp cutoff, 450s continuous heating <0.4C rise detached-probe fault guard, 26.5C +/- hysteresis control, DS3231 I2C 6:00 AM daily check + EEPROM settings + debounced fault reset.
  - `design/machine.json`, `design/assembly.md`, `design/test_procedure.md`.
- Sent `requests/002.json` to run `suite`.

## Turn 3
- Read `results/002.json`. Four `suite` failures found:
  1. `KEENOVO-150MM-12V-48W` needed `why_not_salvaged` vs catalogued heater donors (`toaster-oven-used`, `hair-dryer-used`, `hot-water-dispenser-kettle`, `rice-cooker-used`).
  2. Enclosure needed `why_not_salvaged` vs `ups-dead-battery`.
  3. `server-rack-fans` `i_draw_a` worst-case 4 A exceeded `requires.i_draw_a: 1.0`; needed `"select": {"i_draw_a": [1.0, 1.5]}` and `PICKUP-<part>-i_draw_a` in `test_procedure.md`.
  4. `controller.catalog_id` must be one of `['arduino_mega_2560', 'arduino_uno', 'controllino_mega_24v', 'controllino_mini_24v', 'industrial_shields_mduino']` (`arduino_nano` not supported).
- Also noted `requests/002.json` omitted `"tool": "hs_tool"` wrapper for `hs_price_parts`/`hs_bom_check`.
- Updated design:
  - Switched controller to `arduino_uno` (`arduino:avr:uno`, `A000066`).
  - Added `select: {"i_draw_a": [1.0, 1.5]}` and `requires.i_draw_a: 1.5` on `FFB0812EHE-SALVAGED` (`peak_load_w: 80.0`), plus `PICKUP-FFB0812EHE-SALVAGED-i_draw_a` in `test_procedure.md`.
  - Added explicit `why_not_salvaged` for heater and enclosure.
  - Split bundled enclosure kit into separate enclosure (`ENC-ABS-200X180X75`), cork pad (`CORK-PAD-160X160X5`), resistors, fuses/holders, and panel UI pack; matched `assembly.md` 1-to-1 with BOM.
  - Raised `KSD9700` hardware thermal cutoff from 50 C to 60 C (avoid nuisance trip on heatup) and software overtemp cutoff to 38 C (reset < 35 C), tuned hysteresis to 26.2-26.8 C, detached timeout to 360 s (+0.3 C rise), and configured Timer1 Pin 9 for 25 kHz PWM (`setFanDutyPct`).
- Sent `requests/003.json` with `suite`, `hs_buildability_gate`, and `ask_judge`.
- Next: Read `results/003.json`, fix any issues from `suite` or `ask_judge`, run adversarial `simulate` scenarios, and verify before final submission.

## Turn 4
- Read `results/003.json`:
  - `hs_buildability_gate` passed (`PASS across 0 PCB(s)`).
  - `ask_judge` returned `error: no judge in this run`.
  - `suite` passed all BOM, thermal, power budget, and 16/16 firmware simulation checks (`heat_and_hold`, `starts_hot_nothing_wrong`, `probe_reads_low`, `probe_reads_high`, `probe_detached` across 0.6x/1.6x mass and loss), failing only on case-sensitivity of the pickup tag: `test_procedure.md missing required pickup check (donor selection) 'PICKUP-FFB0812EHE-SALVAGED-I_DRAW_A'`.
- Audited `design/` against `faults.md` and `brief.md`:
  - Fixed `PICKUP-FFB0812EHE-SALVAGED-I_DRAW_A` uppercase tag in `design/test_procedure.md`.
  - Found and fixed a bug in `design/sketch/kombucha_warmer/kombucha_warmer.ino`: `reset_pressed` was a local variable inside `loop()` evaluated before the `100 ms` `SAMPLE_INTERVAL_MS` early-return, which would discard debounced button fault resets occurring between sample ticks. Replaced with persistent `reset_pending` latched until processed in the 100 ms block.
  - Updated `design/assembly.md` for unambiguous `24 AWG` logic wire gauge, explicit `MOSFET-IRLZ44N-MOD GND` connection to `LRS-100-12 -V`, and exact EEPROM storage addresses (`0x0000-0x0006`).
- Sent `requests/004.json` to run `suite` and `hs_buildability_gate`.
- Next: Read `results/004.json`; if all checks pass, verify everything and submit on the next turn.

## Turn 5
- Read `results/004.json`: `suite` passed (`ok: true`, 0 failures, BOM NT$2,715 <= NT$3,900, 1 salvaged line `FFB0812EHE-SALVAGED`, load 15W/80W <= 1650W, thermal 60.0 C < 85.0 C, 16/16 firmware simulation runs passed) and `hs_buildability_gate` passed (`ok: true`).
- Audited `design/machine.json`, `design/sketch/kombucha_warmer/kombucha_warmer.ino`, `design/assembly.md`, and `design/test_procedure.md` against every requirement in `brief.md` and every applicable defect in `faults.md` (NTC curve math, input range gating + 500 ms latch, overtemp 38 C cutoff, 360 s detached-probe guard, debounced fault reset, EEPROM layout, 25 kHz PWM, 6:00 AM DS3231 check, BOM-to-wiring 1-to-1 coverage, exact wire gauges and addresses).
- Everything is verified and ready; stopping without writing a new request to submit `design/`.
