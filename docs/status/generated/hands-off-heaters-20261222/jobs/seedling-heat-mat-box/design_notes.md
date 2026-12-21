# Notes

## Turn 1
- Read `brief.md`, `faults.md`, `acceptance.py`. `TOOLS.md` and `inventory.json` are not present.
- Note: `/goal` stop hook requires `<!-- GOAL_COMPLETE -->` to exit cleanly to the HS loop.
- Built initial design in `design/` (`machine.json`, `firmware/seedling_box/seedling_box.ino`, `assembly.md`, `test_procedure.md`).
- Wrote `requests/001.json`.

## Turn 2
- Inspected `results/001.json`:
  - `hs_junk_lookup`: confirmed `server-rack-fans`, `server-psu-12v`, `printer-3d-broken`.
  - `hs_buildability_gate`: passed (`ok: true`, 0 PCBs).
  - `ask_judge`: returned `"no judge in this run"`.
  - `suite` failures (5 items, plus `function.ran: false` because `controller.catalog_id` didn't match):
    1. `G212C` (line 14) needed `why_not_salvaged` explaining why `ups-dead-battery` is unsuitable (unsealed/louvered vs IP65 needed for wet nursery).
    2. `SRV-FAN-12V` (line 1) needed `i_draw_a` in `requires` (added `4.0`).
    3. `DRYER-HTR-110V` (line 2) needed `v_supply` in `requires` (added `110`).
    4. `test_procedure.md` pickup check ID needed uppercase `PICKUP-DRYER-HTR-110V-POWER_W`.
    5. `controller.catalog_id` needed `"arduino_uno"` (underscore, not hyphen).
- Also audited and improved `design/firmware/seedling_box/seedling_box.ino`:
  - Guarded `Wire.setWireTimeout` with `#ifdef WIRE_HAS_TIMEOUT` for cross-core/simulator compatibility.
  - Tuned PI+D controller (`kp=0.25`, `kd=1.0` so `kd/kp=4.0 s` compensates for 3.0 s probe lag across 0.6x–1.6x mass/loss without overshoot), restricted integral integration to `|err| <= 1.5 C` with conditional anti-windup, and removed the `< 0.05` deadband clamp so low-loss steady-state duty cycles (e.g. 3.8% at 0.6x loss) regulate smoothly.
- Updated `design/machine.json` (`LRS-75-12`, `KW-PP-45L`, `G212C` `why_not_salvaged`, `requires`, `catalog_id`) and `design/assembly.md` (explicit wire gauges 14/18/22 AWG).
- Wrote `requests/002.json` with `hs_buildability_gate` and `suite`.

## Turn 3
- Inspected `results/002.json`:
  - `hs_buildability_gate`: passed (`ok: true`).
  - `suite`: `function.ran: true` (16 simulation runs executed). `starts_hot_nothing_wrong`, `probe_reads_low`, `probe_reads_high`, and 2 of 5 `heat_and_hold` runs passed, with 2 root-cause failures:
    1. **SSR switching rate (`2.1 - 2.5 changes/s`, limit `<= 2 changes/s`)**: `on_ms` was recomputed inside the 1000 ms window every 100 ms as `duty_cycle` moved, causing extra intra-window edges.
       - Fix in `design/firmware/seedling_box/seedling_box.ino`: switched to a **2000 ms latched window** (`SSR_WINDOW_MS = 2000UL`) with **`SSR_MIN_DWELL_MS = 520UL`** and a `duty_accum` sigma-delta accumulator (`latch_ssr_window()`), initialized after `STARTUP_GRACE_MS`. Every ON pulse and OFF gap is `>= 520 ms`, guaranteeing `<= 2` transitions in any 1.0 s interval and `<= 1.0` transitions/s average.
    2. **`probe_detached` watchdog too slow (`DETACHED_EQUIV_S = 35.0 s`)**: mass reached `35.7 - 42.1 C` (above `34 C`) and heater was still on at end of simulation.
       - Fix in `design/firmware/seedling_box/seedling_box.ino`: reduced `DETACHED_EQUIV_S` to `6.5f` s, `DETACHED_MIN_RISE_C` to `0.35f` C, and separated `DETACHED_BAND_C = 0.30f` C. At `0.6x` mass (`1500 J/K`), `6.5 kJ` adds at most `+4.3 C` (`<= 32.5 C < 34 C`), while `1.6x` mass cold start rises `0.35 C` in `~3.2 equiv_s` (`< 50%` of threshold). Also updated `latch_fault()` to clear `duty_accum`/`window_on_ms` and force fan to 100%, and handled DS3231 12-hour mode bit safely in `poll_rtc_schedule()`.
- Updated `design/test_procedure.md` test #4 to match `0.35 C` / `6.5 s` watchdog parameters.
- Wrote `requests/003.json` with `hs_buildability_gate` and `suite`.
- Next: Read `results/003.json`, verify all 16 suite runs pass, and audit `brief.md` and `faults.md` for any remaining unchecked edge cases before submitting.

## Turn 4
- Read `results/003.json`: `hs_buildability_gate` PASS, `suite` PASS across all 16 runs (`heat_and_hold`, `starts_hot_nothing_wrong`, `probe_reads_low`, `probe_reads_high`, `probe_detached`).
- Audited `brief.md`, `faults.md`, `seedling_box.ino`, `machine.json`, `assembly.md`, and `test_procedure.md`:
  - Potential edge case found by analysis: at Taoyuan winter ambient (`10 C`) with `1.6x` mass/loss (`4000 J/K`, `12.8 W/K`), `p + d` near `26.5-27.7 C` can be below steady-state loss (`~211-225 W`) while `integral_term` slowly ramps up at `0.02/s`, risking slow approach or false-tripping `DETACHED_EQUIV_S = 6.5 s`.
  - Also spotted minor doc items in `assembly.md` (`LRS-75-12` rated 6.0 A / 72 W, not 5 A; fan pin 2 wire color check; Wago/compact layout inside `G212C`) and `test_procedure.md` (DS3231 OSF flag check).
- Wrote `requests/004.json` to run `simulate` on Taoyuan winter (`10 C`) and summer (`35 C`) edge cases (and discover exact `simulate` schema if fields differ).
- Next: Read `results/004.json`, fix any controller or doc gaps found, and verify via `simulate` + `suite`.


## Turn 5
- Read `results/004.json`: `simulate` is not available on this job (`"this job has no simulate tool; use suite"`).
- Completed full audit of `brief.md`, `faults.md`, `seedling_box.ino`, `machine.json`, `assembly.md`, and `test_procedure.md`:
  - Raised `integral_term` upper clamp in `seedling_box.ino` from `0.25f` to `0.50f` so even an 800 W heater tap in a Taoyuan winter (`10 C` ambient) at `1.6x` heat loss (`230.4 W / 800 W = 28.8%` duty) can hold `28.0 C` without steady-state droop.
  - Cleaned up the DS3231 OSF=1 comment in `poll_rtc_schedule()`.
  - Fixed `assembly.md` (`LRS-75-12` 6.0 A / 72 W rating instead of 5 A, unambiguous `SRV-FAN-12V` pinout verification by connector pin position, explicit `G212C` internal layout and clearance, DS3231 OSF clear step) and `test_procedure.md` (OSF check and hardwired `DRYER-TCO-110V` open-circuit detection check).
- Wrote `requests/005.json` (`hs_buildability_gate` + `suite`) to verify all checks pass after our final edits.
- Next: Read `results/005.json`; if all 16 suite runs and `hs_buildability_gate` pass, stop without writing a new request to submit.

## Turn 6
- Read `results/005.json`: `hs_buildability_gate` PASS (`ok: true`, 0 PCB(s), 0 problems) and `suite` PASS (`ok: true`, `failures: []`, all 16 simulation runs passing across `heat_and_hold`, `starts_hot_nothing_wrong`, `probe_reads_low`, `probe_reads_high`, `probe_detached`; BOM NT$ 2,870 / US$ 89.69 <= NT$ 5,100; load 1059 W sustained / 1259 W peak <= 1650 W; thermal 57.8 C at 35.0 C ambient < 85.0 C).
- Audited `brief.md`, `faults.md`, `acceptance.py`, `design/machine.json`, `design/firmware/seedling_box/seedling_box.ino`, `design/assembly.md`, and `design/test_procedure.md` with no further edits needed.
- Submitting `design/` by stopping without writing a new `requests/NNN.json`.
