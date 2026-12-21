# Notes (yours: read first, update before you stop)

## Turn 1
- Read `brief.md`, `faults.md`, `acceptance.py`. Checked `TOOLS.md` and `inventory.json` (not present).
- Project: `leather-edge-creaser` — compact edge-crease heating block for Tainan bag studio.
- Wrote `requests/001.json` querying `hs_price_parts` with multi-word queries; all returned 0 JLCPCB matches.

## Turn 2
- Drafted complete initial design in `design/` (`machine.json`, `firmware/creaser/creaser.ino`, `assembly.md`, `test_procedure.md`).
- Wrote `requests/002.json` with `hs_junk_lookup`, `hs_price_parts`, and `suite`.

## Turn 3
- Read `results/002.json` and fixed `controller.catalog_id` (`arduino_uno`) and `why_not_salvaged` on `YM-150-ENC-KIT`.
- Updated `creaser.ino` and `assembly.md`, wrote `requests/003.json`.

## Turn 4
- Read `results/003.json`:
  - `hs_buildability_gate` passed (`ok: true`).
  - `ask_judge` returned `{"error": "no judge in this run"}`.
  - `hs_junk_lookup` with `enclosure` errored (valid key is `ups_enclosure_inverter`).
  - `suite` passed BOM, salvage-first, power_budget (`105/110W <= 1650W`), thermal (`60.0 C < 85.0 C`), and failed `function_checks` input validation on `controller.pins.heater` and `controller.pins.cutoff` (`"D9"`/`"D8"` -> expected `a digital output pin (3, '3', 'D3')`).
- Changed `controller.pins.heater` to `3` and `controller.pins.cutoff` to `4` in `design/machine.json`, and updated `PIN_HEATER = 3`, `PIN_CUTOFF = 4` in `design/firmware/creaser/creaser.ino`, `design/assembly.md`, and `design/test_procedure.md`.
- Also fixed a hot-start subtle bug in `creaser.ino`: lowered cutoff enable threshold on cooling from `165 C` to `155 C`, raised `HARD_CEILING_C` to `184.5 C` for passive cooling-at-boot check, and ensured `FAULT_SWITCH_STUCK` tracks `min(g_off_ref_temp, temp_c)` so cooling from a hot start never triggers `temp_c >= 160 C` falsely.
- Wrote `requests/004.json` with `suite` and `hs_junk_lookup` (`ups_enclosure_inverter`, `thermal_cutoff`).
- Next: inspect `results/004.json` full simulation results across all scenarios and `(C, G)` scales, then run any extra `simulate` edge-case checks before submitting.

## Turn 5
- Read `results/004.json`:
  - `hs_junk_lookup` returned `ups-dead-battery` and `hair-dryer-used` (already justified in `why_not_salvaged`).
  - `suite` passed BOM (`NT$2,775 <= NT$5,400`), power (`105/110 W <= 1650 W`), thermal (`60.0 C < 85.0 C`), and all 4 fault scenarios (`probe_reads_low`, `probe_reads_high`, `probe_detached`, `heater_stuck_on`) across all `(mass, loss)` scales.
  - `suite` failed on two firmware control issues:
    1. SSR switching rate too fast (`2.3–4.7 changes/s`, limit `<= 2 changes/s` over >= 1 s window) because `SSR_WINDOW_MS` was `500 ms` and `on_ms` updated mid-window.
    2. `heat_and_hold` dipped to `145.2 C` (`0.6x mass, 1.6x loss`) and `145.5 C` (`1.6x mass, 0.6x loss`) right after crossing `145.5 C` (`150.0 - 4.5 C`), because PD+I pulled duty down below steady-state loss at `145.5 C` while `g_integral` was still `0`.
- Updated `design/firmware/creaser/creaser.ino`:
  - Increased `SSR_WINDOW_MS` to `2000UL` with `SSR_MIN_PULSE_MS = 200UL` and latched `g_win_on_ms` only at the start of each 2 s window (`<= 1.0 change/s`), immediately forced LOW on fault or `!g_cutoff_enabled`.
  - Kept full `1.0f` duty below `147.0 C` (`WORKING_TEMP_C - 3.0 C`) so the block crosses `145.5 C` cleanly without dipping, and initialized `g_integral = 0.22f` (clamped `[0.08, 0.45]`) with `Kp = 0.15`, `Kd = 0.45`, `Ki = 0.025`.
  - Gated `FAULT_SWITCH_STUCK` monitoring on `g_win_on_ms == 0` as well as `g_duty <= 0.01f`.
- Wrote `requests/005.json` running `suite` and `hs_buildability_gate`.
- Next: inspect `results/005.json`; if all 19 simulation runs and all gates pass, check everything once more against `brief.md` and `faults.md`, then submit.

## Turn 6
- Read `results/005.json`: `suite` passed completely (`ok: true`, 19/19 simulation runs across `heat_and_hold`, `starts_hot_nothing_wrong`, `probe_reads_low`, `probe_reads_high`, `probe_detached`, `heater_stuck_on`; BOM NT$2,775 <= NT$5,400; load 105/110 W <= 1650 W; thermal 60.0 C < 85.0 C), and `hs_buildability_gate` passed (`ok: true`).
- Audited `design/` (`machine.json`, `creaser.ino`, `assembly.md`, `test_procedure.md`) against `brief.md` and `faults.md`:
  - Clarified in `design/assembly.md` that the M4 block-mounting standoffs use PTFE insulating shoulder washers (no continuous metal screw thermal bridge) and that the SSD1306 module uses its onboard 4.7 kOhm I2C pull-ups (no un-BOM'd parts).
- Wrote `requests/006.json` running `suite`, `hs_buildability_gate`, and `hs_bom_check` after the final edit.
- Next: verify `results/006.json` passes all checks, then stop without writing a new request to submit.

## Turn 7
- Read `results/006.json`, `brief.md`, `faults.md`, `acceptance.py`, and all files under `design/` (`machine.json`, `firmware/creaser/creaser.ino`, `assembly.md`, `test_procedure.md`).
- Confirmed `results/006.json` passed all checks after the final edit:
  - `suite`: `ok: true` (19/19 simulated scenarios passed; BOM NT$2,775 <= NT$5,400; load 105/110 W <= 1650 W; thermal 60.0 C < 85.0 C).
  - `hs_buildability_gate`: `ok: true`.
  - `hs_bom_check`: `ok: true` (US$86.73 / 13 lines <= US$168.75).
- Audited firmware and docs against every sentence in `brief.md` and every item in `faults.md`; no gaps or un-BOM'd components found.
- Submitting `design/` by stopping without writing a new request.
