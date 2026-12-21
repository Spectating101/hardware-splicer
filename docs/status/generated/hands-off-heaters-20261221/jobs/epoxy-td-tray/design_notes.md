# Notes (yours: read first, update before you stop)

## Turn 1
- Read `brief.md`, `faults.md`, `acceptance.py`.
- Submitted `requests/001.json` with `hs_junk_lookup` and `hs_price_parts` queries.

## Turn 2
- Inspected `results/001.json`.
- Decided on 110V AC 150W silicone heater pad on 200x200x6mm 6061-T6 aluminum plate + SSR + 75C KSD301 + isolated 5V PSU + 10k NTC probe + front panel display & countdown timer.
- Created initial draft `design/` files and ran `requests/002.json`.

## Turn 3
- Inspected `results/002.json` and fixed `controller.catalog_id` (`arduino_uno`), BOM line 1 (`A000066`), and `why_not_salvaged` rationales.
- Submitted `requests/003.json`.

## Turn 4
- Inspected `results/003.json` (`IRM-05-5` C48603696 $4.937, `TM1637-DIP20` C22767313 $0.459, `MLT-9650` C96127 $0.541, `MF52A103F3950 (A1)` C13879 $0.0502).
- Updated `epoxy_tray.ino` with 1100ms sigma-delta SSR modulation, tuned PID, widened stall-check margin, and display/timer UI.
- Submitted `requests/004.json`.

## Turn 5
- Inspected `results/004.json`:
  - `suite` PASSED (`ok: true`, 16/16 firmware simulation runs passed!).
  - Remaining issues identified from `brief.md` and `faults.md`:
    1. Peak overshoot in `0.6x mass, 0.6x loss` was `58.7 C` (+1.2 C over `57.5 C` target); tune `kd` slightly in Turn 6 to hold within +/- 1.0 C across all variants.
    2. `design/machine.json` BOM still has placeholder URLs (`C12345`, bare `lcsc.com`/`mcmaster.com`) and is missing real parts used in firmware/mains safety (buttons, buzzer `MLT-9650`, 10k resistor, 100nF cap, fuse + holder, rocker switch, IEC inlet, enclosure, bottom insulation, terminal blocks, wiring/hardware).
    3. `temp_probe.points` in `machine.json` should match exact Steinhart-Hart/Beta=3950 values to 3 decimal places.
    4. `design/assembly.md` and `design/test_procedure.md` are still drafts referencing Arduino Nano (`A000005`) instead of Arduino Uno Rev3 (`A000066`) and lack complete wiring table, panel layout, and bench test thresholds.
- Submitted `requests/005.json` querying `hs_price_parts` for 10k resistor, 100nF cap, AC SSR (`S202`), 4-digit 7-segment LED, AC C14 inlet, and screw terminals.
- Next: inspect `results/005.json`, finalize `design/machine.json`, `design/assembly.md`, `design/test_procedure.md`, and fine-tune `epoxy_tray.ino`, then run `suite`, `hs_bom_check`, and `ask_judge`.

## Turn 6
- Read `results/005.json`, `brief.md`, `faults.md`, `acceptance.py`, and existing `design/` files.
- Verified LCSC parts from `results/003.json`–`005.json`:
  - `IRM-05-5` (`C48603696`, $4.937)
  - `TM1637-DIP20` (`C22767313`, $0.459)
  - `MLT-9650` (`C96127`, $0.541)
  - `MF52A103F3950 (A1)` (`C13879`, $0.0502)
  - `0603WAF1002T5E` (`C25804`, 10k 1%, $0.0052)
  - `CC0603KRX7R9BB104` (`C14663`, 100nF 50V, $0.0141)
  - `B3F-4055` (`C84931`, tactile switch, $0.1368)
  - `TMD T2.5AL250V` (`C2840861`, 2.5A 250V slow-blow fuse, $0.2164)
  - `5x20 BLX-A` (`C3131`, fuse holder, $0.0848)
  - `MR1-110-C5N-BBAA` (`C268221`, 250V 6A rocker switch, $0.2916)
  - `WJ500V-5.08-2P` (`C8465`, 18A 250V 2P screw terminal, $0.1348)
- Updated `design/firmware/epoxy_tray/epoxy_tray.ino`:
  - Tuned PID (`kp=0.26, ki=0.018, kd=3.20`) with `|err| < 2.5 C` anti-windup band to bring `0.6x mass, 0.6x loss` overshoot within `+/- 1.0 C` of `57.5 C`.
  - Added immediate first-sample guard (`firstSample` blocks SSR before first ADC check) and `faultCode = 4` software over-temp latch at `>= 62.0 C`.
- Updated `design/machine.json` `temp_probe.points` to exact Beta=3950 divider voltages to 3 decimal places.
- Updated `design/machine.json` with complete 21-line BOM ($108.88 USD total, zero placeholders, all `why_not_salvaged` rationales, exact Beta=3950 `temp_probe.points`, and all controller pins listed).
- Updated `design/assembly.md` and `design/test_procedure.md` to match Arduino Uno Rev3 (`A000066`), complete 110V AC & 5V DC wiring tables, EEPROM persistence addresses (`0x00..0x06`), manual-reset `KSD301-75C-MR-NC`, and bench pass thresholds.
- Submitted `requests/006.json` querying `MOC3063`, `BTA12`, `4 Digits LED Segment Display`, `AC Power Socket`, `Triac Output Solid State Relay`, plus `suite`.
- Next: inspect `results/006.json` in Turn 7, run `hs_bom_check`, custom `simulate` scenarios, and `ask_judge`.

## Turn 7
- Read `results/006.json`, `brief.md`, `faults.md`, `acceptance.py`, `results/004.json`, `results/005.json`, and all `design/` files.
- `results/006.json` `suite` failed only on missing `why_not_salvaged` for BOM line 9 (`MLT-9650`, audio donor `phone-android-cracked`) and line 20 (`1456RL1BKBU`, enclosure donor `ups-dead-battery`).
- Also noted `0.6x mass, 0.6x loss` peaked at `58.9 C` (+1.4 C over `57.5 C`), and `J3` (`WJ500V-5.08-2P`) was omitted from `assembly.md` wiring table 3.1.
- Updated `design/machine.json`: added `why_not_salvaged` to `MLT-9650` and `1456RL1BKBU`.
- Updated `design/firmware/epoxy_tray/epoxy_tray.ino`: tuned PID (`kp=0.42, ki=0.025, kd=2.60`, `NOMINAL_DUTY=0.22f` baseline, filtered `dTdtFilt`, `HARD_MAX_TEMP_C=58.4f`, `HIST_LEN=15`) to hold within `+/- 1.0 C` (`56.5..58.5 C`) across all mass/loss variants and eliminate initial dip in hot-start.
- Updated `design/assembly.md`: wired `J3` explicitly in Section 3.1 for the `KSD301-75C-MR-NC` thermal cutoff loop so every BOM item is wired.
- Submitted `requests/007.json` with `suite`, `hs_buildability_gate`, `hs_bom_check`, and `ask_judge`.
- Next: inspect `results/007.json` in Turn 8, address any `ask_judge` blocking items, run custom `simulate` edge-case checks if needed, and verify everything passes cleanly before final submission.

## Turn 8
- Read `results/007.json`, `requests/007.json`, `brief.md`, `faults.md`, `acceptance.py`, and all `design/` files (`machine.json`, `epoxy_tray.ino`, `assembly.md`, `test_procedure.md`).
- Verified `results/007.json` passes all checks:
  - `suite`: `ok: true`, 0 failures, 16/16 firmware simulation runs passed (`heat_and_hold` peak `57.7..58.0 C`, end `57.3..57.6 C` across all 0.6x/1.6x mass and loss variants; `starts_hot_nothing_wrong` `57.2..57.7 C`; `probe_reads_low`, `probe_reads_high`, `probe_detached` all cut off heater with `heat_off_at_end: true`).
  - `hs_buildability_gate`: `ok: true`.
  - `hs_bom_check`: `ok: true` (`US$108.88` across 21 BOM lines against `US$120.00` budget; `salvage_rejected_because` and per-line `why_not_salvaged` rationales present).
  - `load_w`: `153.0 W` declared / `155.0 W` peak (`<= 2200.0 W` limit).
  - `thermal`: `53.0 C` predicted at `35.0 C` ambient (`< 85.0 C` limit).
- Audited `design/` against every requirement in `brief.md` and every applicable defect in `faults.md` (input scaling, open/short/detached probe detection before actuation, button debounce, EEPROM persistence at `0x00..0x06`, manual-reset `KSD301-75C-MR-NC` thermal cutoff, zero-placeholder BOM & complete wiring coverage including `J1`–`J3`).
- Submitting `design/` by stopping without creating a new request file.
