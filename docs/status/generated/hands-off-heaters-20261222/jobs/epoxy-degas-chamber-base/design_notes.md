# Notes (yours: read first, update before you stop)

## Turn 1
- Read `brief.md`, `acceptance.py`, and `faults.md`.
- Confirmed `inventory.json` and `TOOLS.md` and `function_spec.json` are absent from the workspace.
- Wrote `requests/001.json` to query `hs_junk_lookup` and `hs_price_parts`.

## Turn 2
- Read `results/001.json` and `acceptance.py`.
- Designed full system in `design/` (LRS-150-24, R-78E5.0-1.0, Arduino Uno R3, IRLZ44NPBF, SH-150X150-24V-100W, AL6061-150-150-8, 103AT-2-M4, KSD301-M-60C-NC, SF70E).
- Wrote `requests/002.json` to run `suite`, `hs_buildability_gate`, and single-keyword `hs_price_parts`.

## Turn 3
- Read `results/002.json`:
  - `hs_buildability_gate` passed (`ok: true`).
  - `power_sim`, `thermal` (66.2 C < 85 C), `load_w` (112/122 W <= 1650 W), `budget` (NT$4,436 <= NT$10,500), and all 16 `function_checks` firmware runs passed!
  - `suite` failed ONLY on 4 `salvage-first` checks (`SH-150X150-24V-100W`, `SF70E`, `PKM22EPPH4001-B0`, `1590XXF` missing `why_not_salvaged`).
- Audited against `brief.md`, `faults.md`, and physical packaging:
  - Replaced undersized `Hammond 1590XXF` with `Hammond 1590Z166` (222x146x100 mm IP66 die-cast aluminum) so `LRS-150-24` (159x97x30 mm) + Arduino Uno + perfboard fit with proper terminal/inlet clearance.
  - Added explicit `why_not_salvaged` rationales for `heater`, `thermal_cutoff`, `audio`, and `enclosure` in `design/machine.json` and `design/decisions.md`.
  - Unbundled resistors/capacitors/perfboard/glands/wire/hardware into individual real SKUs in `design/machine.json` (total NT$4,713, 2,386 g) and synchronized `design/assembly.md` wiring table.
  - Tuned PID (`Kp=0.16, Ki=0.0040, Kd=1.20`, integrate only for `err < 2.5 C`) to reduce steady-state overshoot around 52.0 C, tightened detached-probe watchdog (`>=65%` duty, `<0.55 C` in `18 s`), and allowed `btnReset` to silence timer-done buzzer.
- Wrote `requests/003.json` to run `suite`, `hs_buildability_gate`, and `ask_judge`.

## Turn 4
- Read `results/003.json`:
  - `suite` passed completely (`ok: true`, `failures: []`):
    - BOM: 29 lines, 0 salvaged (all donor options documented and rejected in `salvage_rejected_because`, `why_not_salvaged`, and `decisions.md`), NT$4,713 <= NT$10,500, 2,386 g.
    - Power load: 112.0 W sustained / 122.0 W peak <= 1,650.0 W (110 V / 15 A).
    - ngspice `power_path.cir`: `vout_min = 5.011797 V`, `vout_max = 5.046368 V` within `[4.75, 5.25] V`.
    - Thermal: `66.2 C < 85.0 C` at `35.0 C` ambient.
    - Firmware `function_checks`: all 16/16 runs passed (`heat_and_hold` 5x, `starts_hot_nothing_wrong` 2x, `probe_reads_low` 3x, `probe_reads_high` 3x, `probe_detached` 3x).
  - `hs_buildability_gate` passed (`ok: true`, `problems: []`).
  - `ask_judge` reported `"no judge in this run"`.
- Audited all `design/` deliverables against `brief.md` and `faults.md`:
  - Verified all 29 BOM lines match the wiring table in `design/assembly.md`, all safety thresholds (`SOFT_CUTOFF_C = 53.8 C`, `HARD_OVERTEMP_C = 67.0 C`, `KSD301-M-60C-NC` manual-reset 60 C hardware cutoff, `SF70E` 73 C thermal fuse), sensor dropout paths (`< 0.32 V` short, `> 3.80 V` open, 2 s plunge check, 18 s detached watchdog), and EEPROM-persisted countdown timer (`0x0000..0x0002`, 15–180 min) in `design/firmware/epoxy_warmer/epoxy_warmer.ino`.
- Stopping without writing a new request to submit `design/` for final HS verification.
