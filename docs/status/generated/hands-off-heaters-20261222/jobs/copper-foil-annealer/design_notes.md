# Notes (yours: read first, update before you stop)

## Turn 1
- Read `brief.md`, `faults.md`, `acceptance.py`. (`inventory.json`, `TOOLS.md`, `function_spec.json` do not exist in workspace.)
- Requirements summary:
  - Job: `copper-foil-annealer` (Changhua jewelry bench)
  - Mains: 110 V AC, 15 A breaker -> max_load_w <= 1650 W
  - Thermal: at 35 C ambient, `ambient_c + sustained_power_w * effective_r_th_ja_k_per_w < 85 C` (electronics' own dissipation)
  - Budget: <= NT$ 15,800
  - Function: hold plate at 220 C for 25 minutes then off; has a timer; if it overheats, sound the alarm only.
  - Firmware & plant declarations required in `design/machine.json`: `function.heated_mass`, `function.heater`, `function.temp_probe`, `controller` (`catalog_id`, `fqbn`, `sketch`, `pins` with `heater`, `temp_probe`, `alarm`).
  - Salvage donors suggested: `phone-android-cracked`, `server-psu-12v`, `hair-dryer-used`. Any bought part of a kind a catalogued donor provides needs `why_not_salvaged`.
- Submitted `requests/001.json` with `hs_junk_lookup` and `hs_price_parts` queries.

## Turn 2
- Read `results/001.json`, `acceptance.py`, `requests/001.json`, `brief.md`, `faults.md`.
- `hs_junk_lookup` returned donors: `phone-android-cracked`, `server-psu-12v`, `server-rack-fans`, `office-copier-laser`, `printer-3d-broken`, `robot-vacuum`, `power-bank`, `inkjet-printer`, `laptop`.
- `acceptance.py` checks: BOM sourcing + salvage-first (`check_bought_lines`, `check_salvaged_bom`, `check_first_tests`, `check_salvaged_geometry`), budget <= NT$ 15,800, `power_budget.sustained_load_w` <= 1650 W, thermal < 85 C at 35 C ambient, and `function_checks.check` on compiled firmware.
- `hs_price_parts` returned `Seeed Studio XIAO SAMD21` (`C608041`) for `arduino` and `ASSR-*` MOSFET SSRs for `ssr relay`.
- Wrote a draft probe `design/machine.json` (with `controller.catalog_id = "arduino-uno"`, `sketch = "firmware/annealer/annealer.ino"`), `design/firmware/annealer/annealer.ino`, `design/assembly.md`, `design/test_procedure.md` and queued `requests/002.json`.

## Turn 3
- Read `results/002.json`:
  - `hs_price_parts` gave LCSC parts for `ATMEGA328P-AU` (`C14877`, $2.31), `MAX6675ISA+T` (`C16030`, $2.33), NTC thermistors, `MLT-9650` 5V active buzzer (`C96127`, $0.541, 85 dB), `MOC3063` (`C78487`, $0.193).
  - `suite` failed because `controller.catalog_id` must be `arduino_uno` (underscore, not hyphen), so `function_checks` did not run yet.
- Updated `design/machine.json` to `controller.catalog_id = "arduino_uno"`.
- Audited `design/firmware/annealer/annealer.ino` against `brief.md` and `faults.md`:
  - Added EEPROM initialization write on first boot (`EEPROM_MAGIC = 0xA220`) so setpoint/timer persist across power cuts.
  - Tuned PID (`Kp=0.08`, `Ki=0.004`, `Kd=0.50`) with anti-windup only inside `|err| < 12 C` so `0.6x` mass/loss doesn't overshoot while `1.6x` reaches 220 C cleanly.
  - Raised `T_OVERHEAT_C` to `255.0 C` (`T_RESET_SAFE_C = 235.0 C`) for margin above 220 C running band / starting-hot test, and tightened `DETACH_WINDOW_MS` to `25 s` (`2.5 C` min rise).
- Queued `requests/003.json` with `hs_price_parts` queries for `AD8495`, `solid state relay`, `thermocouple`, `IRM-05-5`, `thermal fuse`, and `suite` to verify `function_checks`.
- Next: Read `results/003.json`, fix any firmware or BOM/suite issues, finalize the complete real BOM (with `why_not_salvaged` and real shop URLs/prices), write full `design/assembly.md` and `design/test_procedure.md`, and run `suite` + `ask_judge`.
