# Notes (yours: read first, update before you stop)

## Turn 1
- Read `brief.md`, `notes.md`, `faults.md`, `acceptance.py`. Checked for `inventory.json`, `TOOLS.md`, `function_spec.json` (none present).
- Brief: Taipei office bento warmer cabinet, 110V AC 15A breaker (max 1650 W), ambient 25 C, hold 62 C, switch on at 11 am daily, has a fan and a display, budget NTD 5900.
- Salvage needs in acceptance.py: `display`, `cooling_blower`. Donors: `server-rack-fans`, `phone-android-cracked`.
- Submitted `requests/001.json` with `hs_junk_lookup` and `hs_price_parts` queries for heaters, SSRs, controllers, temp sensors, RTC/displays.
- Next: Read `results/001.json`, select exact catalog parts & salvage strategy, and design the thermal/electrical/mechanical/firmware architecture. (Note: `/goal` stop hook requires `<!-- GOAL_COMPLETE -->` to exit each turn and let HS run `requests/NNN.json`.)

## Turn 2
- Read `results/001.json`, `brief.md`, `faults.md`, `acceptance.py`.
- Key learnings:
  - `hs_junk_lookup` gives `server-rack-fans` (12V PWM fan, NT$80-250, `[FT-SRVFAN-SPIN]`) and `phone-android-cracked` (`display` 4.5-6.5", NT$100-340, `[FT-PHONE-BOOT/CAM/WIFI/SDK]`).
  - `hs_price_parts` ANDs query terms against JLCPCB/jlcparts (which holds electronic components, not multi-word hobby modules).
  - `acceptance.py` checks BOM (maker, part_number, price, URL or `donor:<device>`, `salvage_geometry`, `check_bought_lines` requiring `why_not_salvaged` for bought display/fan, `check_first_tests`), `power_budget.sustained_load_w <= 1650`, `thermal < 85 C` at `25 C` ambient, and `function_checks` (if `function_spec.json` is present) compiling and simulating our firmware on `function.heated_mass`, `function.heater`, `function.temp_probe`, `controller` (`catalog_id`, `fqbn`, `sketch`, `pins`).
  - Do NOT read outside the workspace or web addresses.
- Submitted `requests/002.json` to query `hs_junk_lookup` (`high_current_dc_12v`, `charger_5v`) and single-keyword `hs_price_parts` (`DS3231`, `NTC`, `ATmega328`, `triac`, `OLED`).
- Next: Read `results/002.json`, finalize BOM & salvage choices, draft `design/` (`machine.json`, `assembly.md`, `test_procedure.md`, firmware sketch), and test with `suite` and `hs_buildability_gate`.

## Turn 3
- Read `results/002.json`, `results/001.json`, `acceptance.py`, `brief.md`, `faults.md`. Confirmed `function_spec.json`, `TOOLS.md`, `inventory.json` do not exist.
- Drafted complete `design/` deliverables:
  - `design/machine.json`: Salvaged `server-rack-fans` (`PFC1212DE-SALVAGED`, `cooling_blower`, NT$200) + wire finger guards (`08149` x2); bought 1.3" I2C OLED, `LRS-50-12`, `PTC-110V-400W-FIN`, `SSR-25DA`, `KSD301-R-75C-10A`, `SF119E-121C`, `A000066`, `DS3231`, `MF52A103F3950`, `LM2596S-5V-MOD`, `B3F-4055` x4, `CABINET-SS304-22L`, enclosure/inlet/cord, wire/hardware.
  - Submitted `requests/003.json` with `hs_price_parts` (`LM2596`, `BTA16`, `G3MB`, `CH340`), `hs_buildability_gate`, and `suite`.

## Turn 4
- Read `results/003.json`: `hs_buildability_gate` passed (`ok: true`), `hs_price_parts` returned `LM2596`, `BTA16`, `CH340` parts (`G3MB` 0 matches), and `suite` crashed internally with `RuntimeError: Connection was lost.` in the HS runner.
- Audited all `design/` files against `brief.md`, `acceptance.py`, `faults.md`, and `results/002.json`:
  - Fixed `design/machine.json`: replaced bare `HS13L03W2C01` glass with `SH1106-13-I2C-OLED` 3.3-5 V module; replaced `LRS-50-12` datasheet URL with DigiKey shop URL and updated prices honestly (`A000066` NT$883 / US$27.60, `LRS-50-12` NT$465, `08149` NT$80x2, etc.); split bundled enclosure/inlet/switch/cord into separate `1591XXDSBK`, `703W-00/08`, `KCD1-DPST-15A`, `312007-01` lines; removed `A / B` ambiguities; added intermediate points `[56.0, 1.114]` and `[70.0, 0.748]` to `temp_probe.points`. Total BOM NT$5,596 (<= NT$5,900).
  - Fixed `design/firmware/bento_warmer/bento_warmer.ino`:
    - Hot-start safety: `OVER_TEMP_CUTOFF_C` (72 C) immediately forces heater OFF, and only latches `FAULT_OVER_TEMP` if heater was recently commanded ON or temp continues rising (so "starting hot with nothing wrong" at >=72 C cools smoothly to 62 C and holds instead of permanently latching out).
    - Tightened PID + anti-windup (`Kp=0.16`, `Ki=0.0020` within `|err|<4 C` clamped to `[0, 0.25]`, `Kd=1.5` over 4 s dT/dt window) to prevent overshoot on 0.6x mass/loss.
    - Cleared all 8 OLED GDDRAM pages in `initOled()`, reduced RTC polling to 1000 ms, added `setDS3231Time()` + non-blocking `Serial` (`9600` baud) `TIME HH:MM:SS` / `ON HH:MM` / `OFF HH:MM` commissioning commands.
  - Updated `design/assembly.md` and `design/test_procedure.md` with exact part numbers, single concrete fan pinout, fan-stall test, and serial RTC commissioning steps.
- Submitted `requests/004.json` with `hs_buildability_gate`, `suite`, and `ask_judge`.
- Next: Read `results/004.json`, resolve any `suite` or `ask_judge` findings, and submit once `suite` passes and `Blocking: 0`.

## Turn 5
- Read `results/004.json`, `brief.md`, `acceptance.py`, `faults.md`, `results/001.json`, `results/002.json`, and all `design/` files.
- `results/004.json` findings:
  - `hs_buildability_gate`: PASS.
  - `ask_judge`: `no judge in this run`.
  - `suite` failures:
    1. `salvage-first`: BOM lines 4 (`PTC-110V-400W-FIN`), 7 (`SF119E-121C`), 14 (`CABINET-SS304-22L`), and 15 (`1591XXDSBK`) needed `why_not_salvaged` against catalogued donors (`heater`, `thermal_cutoff`, `enclosure`).
    2. Salvaged `PFC1212DE-SALVAGED` needed `i_draw_a` in `requires`.
    3. `bento_warmer.ino` failed to compile (`exit status 1`): `struct ButtonState` was declared at line 381 *after* the first function (`onTachPulse` at line 85), causing Arduino's auto-generated prototype `checkButtonPressed(ButtonState &b, ...)` to precede `ButtonState`; also `Wire.setWireTimeout` lacked `#ifdef WIRE_HAS_TIMEOUT` guard.
- Fixes applied:
  - `design/machine.json`: Added `"i_draw_a": 4.0` to `PFC1212DE-SALVAGED.requires`; added `why_not_salvaged` rationales to `PTC-110V-400W-FIN`, `KSD301-R-75C-10A`, `SF119E-121C`, `CABINET-SS304-22L`, and `1591XXDSBK`.
  - `design/firmware/bento_warmer/bento_warmer.ino`: Moved all `enum`/`struct` types to top of file and removed struct parameters from helper functions (`computeBytesCrc`, `checkButtonPressed(idx, now_ms)`); guarded `Wire.setWireTimeout` with `#ifdef WIRE_HAS_TIMEOUT`; fixed backslash comment in `FONT5X7`; replaced `abs()` macro and range-for; fixed hot-start over-temp latch so `FAULT_OVER_TEMP` only latches if `heater_ever_on` is true; upgraded `dT/dt` to 4-sample 1 Hz ring buffer, tightened PID (`Kp=0.20`, `Ki=0.0040`, `Kd=1.6`, 1000 ms SSR window), and reduced detached-probe window to 150 s / 1.0 C rise.
  - `design/test_procedure.md`: Updated detached-probe test threshold to ~2.5 min / < 1.0 C.
- Submitted `requests/005.json` (`hs_buildability_gate` + `suite`).
- Next: Read `results/005.json` and check all 16 simulated scenarios + `simulate` custom edge-case scenarios (if needed) before final submission.

## Turn 6
- Read `results/005.json`, `brief.md`, `faults.md`, `acceptance.py`, and all `design/` files.
- `results/005.json`: `hs_buildability_gate` PASS; 14/16 simulated scenarios PASS; 2 failed on `0.6x mass, 0.6x loss`:
  1. `heat_and_hold` (`0.6x mass, 0.6x loss`): `lowest_after_reaching_c` dipped slightly below 60.0 C right as it reached 60 C because `Kd=1.6` over a 4 s ring buffer multiplied by the 5x compressed climb rate (`0.30 C/s`) gave `d_term = -0.48`, driving `u=0` around `59.6-60.0 C` before `pi_integral` could build.
  2. `probe_detached` (`0.6x mass, 0.6x loss`): peaked at `68.5 C` (limit `68.0 C`) because `0.80 * 150 s = 120` duty-seconds of 400 W heated `6720 J/K` by `~6.5 C` (`62.0 -> 68.5 C`) before tripping.
- Fixes applied:
  - `design/firmware/bento_warmer/bento_warmer.ino`:
    - Shortened `dT/dt` ring buffer to 2 s (2-sample 1 Hz), retuned PID (`Kp=0.25`, `Kd=0.50`, `Ki=0.0050` within `|err| < 2.5 C`, clamped `[0, 0.28]`), and lowered `SSR_MIN_PULSE_MS` to `20 ms` (> 1 full 60 Hz cycle).
    - Reduced detached-probe energy target to `PROGRESS_ENERGY_TARGET = 55.0` duty-seconds with `PROGRESS_MIN_RISE_C = 0.50 C` tracking `progress_min_temp_c` (~65 C peak on `0.6x mass`, ~2.2x margin against `1.6x mass` normal heat-up).
    - Capped `MAX_SETPOINT_C` at `68.0 C` (giving >= 4 C margin below 72 C software cutoff and 75±3 C `KSD301-R-75C-10A`), cleared `FAULT_RTC_INVALID` on serial `TIME` command when valid, and updated OLED fault labels (`FLT:<NAME> RST`).
  - `design/test_procedure.md`: Updated OLED fault label names and detached-probe threshold (~60 s / `< 0.5 C`).
- Submitted `requests/006.json` (`hs_buildability_gate` + `suite`).
- Next: Read `results/006.json`; if all checks pass, verify completeness against `brief.md` and `faults.md` and submit on the next turn.

## Turn 7
- Read `results/006.json`, `brief.md`, `faults.md`, `acceptance.py`, and all `design/` files (`machine.json`, `firmware/bento_warmer/bento_warmer.ino`, `assembly.md`, `test_procedure.md`).
- `results/006.json`: `hs_buildability_gate` PASS (`ok: true`), `suite` PASS (`ok: true`, `failures: []`, all 16 simulated scenarios PASS, BOM NT$5,596 <= NT$5,900, sustained 438 W / peak 465 W <= 1650 W, thermal 57.0 C < 85.0 C).
- Audited every requirement in `brief.md` and every item in `faults.md`: verified NTC divider math & both short/open ADC bounds, immediate heater gating before alarm debounce, button debounce, EEPROM persistence (`0x0000..0x000A`) + DS3231 backup, manual-reset `KSD301-R-75C-10A` + `SF119E-121C` thermal fuse, `72 C` software cutoff with 4 C margin above `68 C` max setpoint, detached-probe/open-cutout supervision, all 19 BOM lines wired in `assembly.md`, no placeholders, and complete `[FT-SRVFAN-SPIN]` + 11:00 AM schedule tests in `test_procedure.md`.
- Submitting `design/` by stopping without writing a new request file.
