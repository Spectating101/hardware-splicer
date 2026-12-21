# Notes (yours: read first, update before you stop)

## Turn 1
- Read `brief.md`, `acceptance.py`, `faults.md`. (`TOOLS.md`, `inventory.json`, `function_spec.json` do not exist in workspace.)
- Sent `requests/001.json` with `hs_junk_lookup` and `hs_price_parts`.

## Turn 2
- Read `results/001.json` (`server-rack-fans`, `MF52A103F3950`). Created initial `design/` and ran `requests/002.json`.

## Turn 3
- Read `results/002.json`. Fixed `salvage-first` (`why_not_salvaged`), added OLED/buzzer/buttons/isolated safety relay `MY2N-J-110VAC` to BOM and `bake_box.ino`, tuned PID, fixed `-10.0 C` point. Sent `requests/003.json`.

## Turn 4
- Read `results/003.json`:
  - `salvage-first`, `bom`, `power`, `thermal`, `probe_reads_low`, `probe_reads_high`, `probe_detached` all PASSED (`quote_ntd: 5019`, `peak_load_w: 240`, `thermal: 53.0 C`).
  - Remaining 7 failures in `suite` were all in `controller.sketch`:
    1. SSR switching too fast (`2.0..4.3 changes/s`, limit `<= 2 changes/s` with `>= 1 s` window) because `SSR_WINDOW_MS` was `500 ms` and `on_ms` updated mid-window as `duty` changed every `200 ms`.
    2. `heat_and_hold` on the 4 corner cases dipped microscopically below `63.0 C` (`lowest_after_reaching_c: 63.0`) right as it crossed `63.0 C` because `Kp=0.30` throttled `duty < 1.0` before `63.0 C` and the 500 ms SSR OFF pulse caused a tiny sawtooth dip across `63.000 C`.
- Updated `design/firmware/bake_box/bake_box.ino`:
  - Increased `SSR_WINDOW_MS` from `500` to `2000 ms` (`<= 1.0 change/s` average) and latched `window_on_ms` once per window (with 50 ms min-pulse clamping) so mid-window duty changes never cause SSR chatter.
  - Tuned PID (`Kp=0.65`, `Ki=0.012`, `Kd=1.80`, integral active for `|err|<1.6 C`) so `duty` stays `1.0` past `T_box = 63.6 C` (eliminating any sawtooth dip near `63.0 C`) while keeping overshoot within `65.0 +/- 1.0 C` across all mass/loss corners.
  - Made `done_beep_active` timer rollover-safe and initialized `last_ctrl_ms`/`window_start_ms` so heating begins immediately on the first `loop()`.
- Sent `requests/004.json` with `suite` and a `simulate` check for the 40-minute `+/- 1.0 C` hold.
- Next: read `results/004.json`, verify all `suite` checks pass and check `simulate` output to confirm `65 +/- 1 C` and 40-minute auto-off before submitting.

## Turn 5
- Read `results/004.json`: `suite` passed completely (`ok: true`, `failures: []`, all 16 firmware scenarios passed, `quote_ntd: 5019`, `peak_load_w: 240`, `thermal: 53.0 C`). (`simulate` tool is not available in this job.)
- Audited `design/` (`machine.json`, `bake_box.ino`, `assembly.md`, `test_procedure.md`) against `brief.md` and `faults.md`.
- Sent `requests/005.json` with `hs_price_parts` (to verify buzzer `MLT-9650` / 5V active buzzer current/specs), `hs_bom_check`, and `ask_judge` for an independent review before final submission.
- Next: read `results/005.json`, fix any blocking issues found by `ask_judge` or part checks, re-run `suite` if anything changed, and submit when `Blocking: 0` and `suite` is green.

## Turn 6
- Read `results/005.json`:
  - `hs_price_parts` showed `MLT-9650` is an SMD 30 mA electromagnetic buzzer (-20..+70 C), whereas `HMB1206-05` (`C96095`, US$0.2936, -40..+85 C) is through-hole (`D=12mm`) and avoids soldering an SMD buzzer without a custom PCB.
  - `hs_bom_check` passed (`US$156.86` against `US$453.12`).
  - `ask_judge` returned `{"error": "no judge in this run"}`.
- Audited `design/` (`machine.json`, `bake_box.ino`, `assembly.md`, `test_procedure.md`) against `brief.md` and `faults.md`:
  - Replaced `MLT-9650` with through-hole `HMB1206-05` (`C96095`) driven via an NPN transistor (`2N2222A`/`S8050`) + `1 kOhm` base resistor + `1N4148` flyback diode (added to `WIRE-PASSIVES-KIT` and `assembly.md`) so `D8` stays ~4 mA (well within ATmega328P 20 mA GPIO limit).
  - Updated `power_budget.peak_load_w` from `240.0` to `260.0` W in `design/machine.json` to match worst-case 4.0 A fan draw (`200W + (48W+2W)/0.85 = 259W`).
  - Added conformal-coat air-flash safety note and fan placement rationale (upstream of PTC heater) in `design/assembly.md`.
- Sent `requests/006.json` with `suite` and `hs_bom_check` to verify all checks pass after the final edit.
- Next: read `results/006.json`; if `suite` passes with zero failures, stop without writing a new request to submit `design/`.

## Turn 7
- Read `results/006.json`:
  - `suite` passed completely (`ok: true`, `partial: false`, `failures: []`, all 16 firmware scenarios passed, `quote_ntd: 5011`, `peak_load_w: 260.0` <= `1100.0`, `thermal: 53.0 C` < `85.0 C`).
  - `hs_bom_check` passed (`ok: true`, `US$156.61` against `US$453.12`, `problems: []`).
- Audited `design/machine.json`, `design/firmware/bake_box/bake_box.ino`, `design/assembly.md`, and `design/test_procedure.md` against `brief.md`, `faults.md`, and `acceptance.py`: all requirements, safety interlocks, BOM wiring coverage, pin mappings, EEPROM config, and test procedures are consistent with no remaining edits needed.
- Stopping without writing `requests/007.json` to submit `design/`.
