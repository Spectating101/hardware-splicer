# Notes (yours: read first, update before you stop)

## Turn 1
- Read `brief.md`, `acceptance.py`, `faults.md`.
- Checked for `TOOLS.md`, `inventory.json`, `function_spec.json`, `docs/SALVAGE_FIT.md`, `design/machine.json` (none present yet).
- Key requirements for `tempeh-starter-box`:
  - 220 V AC wall outlet, 16 A breaker -> max 3520 W (`power_budget.sustained_load_w` and `peak_load_w`).
  - Ambient room 30 C; electronics thermal envelope `30 + sustained_power_w * effective_r_th_ja_k_per_w < 85 C`.
  - Insulated box for tempeh fermentation; must not drop under 31.0 C during incubation.
  - Circulation fan, digital display, lid-open detection flashing red status light, daily 6:00 AM scheduled start.
  - Clamshell hinge check (`hinge.spec`): 0 to >= 150 deg, 0 overlap, valid rolling-loop FPC bend radius.
  - Firmware compiled and run against simulated thermal mass (heating from room temp, starting hot, stuck probe at both range ends, probe fallen off mass reading room) across 0.6x and 1.6x mass/loss scaling.
- Sent `requests/001.json` with `hs_junk_lookup` and 5 `hs_price_parts` queries to inspect available catalog parts, controllers, heaters, sensors, displays, RTCs, and PSUs.
- Next: read `results/001.json`, select concrete catalog parts + salvage donors, design the electrical/thermal/mechanical/firmware architecture, and create `design/`.

## Turn 2
- Read `results/001.json`, `acceptance.py`, `faults.md`. Confirmed `TOOLS.md`, `inventory.json`, `function_spec.json`, `docs/SALVAGE_FIT.md` are absent.
- `results/001.json` summary:
  - `hs_junk_lookup` donors: `server-rack-fans` (12 V PWM fan, 1–4 A, 60–252.85 CFM), `phone-android-cracked` (display 4.5–6.5", wifi_compute, 5V charger, battery), `server-psu-12v` (12 V, 50–62 A).
  - Multi-word `hs_price_parts` queries returned 0 matches; single-word `"arduino"` returned `C608041` (Seeed Studio XIAO SAMD21, $9.12), `"12v power supply"` returned `IRM-90-12` (`C6577385`, 12 V 6.7 A 80 W, $15.94) and `IRM-02-12` (`C7211213`, 12 V 2 W, $3.77).
- Sent `requests/002.json` with single-keyword `hs_price_parts` queries (`esp32`, `ntc`, `relay`, `ds3231`, `oled`, `ds18b20`) to find verified JLCPCB parts for the controller, temp probe, heater switch, RTC, and display.
- Next: read `results/002.json`, finalize architecture, BOM, salvage vs bought decisions, CAD/hinge spec, and firmware, then create `design/`.

## Turn 3
- Read `results/002.json`, `results/001.json`, `acceptance.py`, `brief.md`, `faults.md`. Confirmed `design/` does not exist yet.
- Selected candidate parts from `results/001.json` & `results/002.json`:
  - Controller: `C608041` (Seeed Studio XIAO SAMD21, $9.12) or ESP32/ATmega328P.
  - Temp probe: `C13879` (`MF52A103F3950 (A1)`, 10k ±1% 3950K NTC thermistor, $0.0502) in voltage divider for `function.temp_probe`.
  - RTC: `C107410` (`DS3231MZ+TRL`, SOIC-8 I2C RTC with alarm, $3.27) for daily 6:00 AM scheduled start.
  - Display: `C18723026` (`X096-2864KSWPG01-H30`, 0.96" 128x64 I2C OLED, $1.86) — will provide `why_not_salvaged` vs `phone-android-cracked`.
  - Circulation fan: salvaged `server-rack-fans` (12 V PWM fan, 60–252.85 CFM, NT$80–250, with `FT-SRVFAN-SPIN` in `test_procedure.md`).
  - 12 V PSU: `IRM-90-12` (`C6577385`, 12 V 6.7 A 80 W enclosed AC-DC module, $15.94).
- Analyzed firmware simulation checks (`function_checks` in `brief.md`):
  - Must maintain >= 31.0 °C once warm (target ~35.0 °C) across 0.6x and 1.6x mass/loss scaling.
  - Must handle starting hot, probe stuck at both range ends (fault -> heater OFF), and probe fallen off mass reading room (rate-of-rise / thermal runaway watchdog -> heater OFF).
- Sent `requests/003.json` querying `mosfet`, `buck`, `switch`, `led`, `fuse`, `atmega328p` via `hs_price_parts`.
- Next: read `results/003.json`, draft full `design/` (`machine.json`, `assembly.md`, `test_procedure.md`, `decisions.md`, Arduino firmware sketch), and run `suite` + `hs_clamshell_hinge` + `hs_bom_check`.

## Turn 4
- Read `results/003.json`, `results/002.json`, `results/001.json`, `brief.md`, `acceptance.py`, `faults.md`.
- Note: `run_command` is restricted in this environment; all file inspection/editing uses `read_file`/`write_file`/`edit_file` and HS checks run via `requests/NNN.json`.
- Confirmed key parts from `results/003.json`:
  - Fuse: `C3122` (`5F.0010220000R1`, 10 A 250 V glass tube fuse, $0.0694).
  - CR2032 RTC battery holder: `C2902340` (`MY-2032-16`, $0.1079).
  - MCU alternatives: `C14877` (`ATMEGA328P-AU`, $2.31), `C33901` (`ATMEGA328P-PU`, $2.65), `C608041` (XIAO SAMD21, $9.12), `C701341` (`ESP32-WROOM-32E-N4`, $3.77).
  - Note: `"buck"`, `"switch"`, `"led"` returned partial substring matches (e.g. battery buckle, audio mute switch, shielded RJ45).
- Sent `requests/004.json` querying `LM2596`, `triac`, `optocoupler`, `reed`, `ptc`, `tactile` via `hs_price_parts`.
- Next: read `results/004.json`, select heater/AC-switch/5V-reg/lid-switch/LED parts, write complete `design/` files (`machine.json`, `assembly.md`, `test_procedure.md`, `decisions.md`, firmware sketch `.ino`), and run `suite` + `hs_clamshell_hinge` + `hs_bom_check` in `requests/005.json`.


## Turn 5
- Read `results/004.json`, `results/001.json`–`003.json`, `brief.md`, `acceptance.py`, `faults.md`.
- Designed and wrote the complete initial `design/` deliverables:
  - `design/machine.json`: 20-line BOM (salvaged `server-rack-fans` 12V PWM fan + `IRM-90-12` + `LM2596SX-5.0/NOPB` + `ATMEGA328P-AU` + `DS3231MZ+TRL` + `X096-2864KSWPG01-H30` OLED + `MF52A103F3950 (A1)` NTC + `MOC3063S-TA1` + `BTA16-600B` + `59170-1-S-00-D` reed switch + `B3F-4055` reset button + `5F.0010220000R1` fuse + 100W 220V silicone heater + 77C thermal cutoff + wire guard + insulated box), `power_budget` (35W sustained / 165W peak << 3520W), `thermal` (64.0 C < 85.0 C), `hinge.spec` (0..155 deg clamshell), `controller`, and `function` (35.0 C working temp, 1800 J/K mass, 1.5 W/K loss, 100W SSR heater, 9-point NTC curve).
  - `design/firmware/tempeh_controller/tempeh_controller.ino`: self-contained Arduino Uno (`ATMEGA328P`) firmware with PI time-proportional SSR control, immediate heater gate + 300ms debounced fault latch on probe out-of-range, 45s energy watchdog for detached/stuck probe, debounced lid-open 2Hz red LED flash, DS3231 06:00 AM daily alarm + EEPROM persistence, and wire-only SSD1315 OLED output.
  - `design/assembly.md`, `design/test_procedure.md`, `design/decisions.md`.
- Sent `requests/005.json` running `suite`, `hs_clamshell_hinge`, `hs_buildability_gate`, and `hs_price_parts` for `BTA16`, `LED`, and `thermal fuse`.
- Next: inspect `results/005.json`, fix any suite/hinge/firmware/BOM issues, run custom `simulate` scenarios and `ask_judge`.

## Turn 6
- Read `results/005.json`, `acceptance.py`, `faults.md`, `design/machine.json`, `design/assembly.md`, `design/test_procedure.md`, `design/decisions.md`, and `tempeh_controller.ino`.
- Findings from `results/005.json`:
  - `suite` and `hs_clamshell_hinge` both failed on `HingeSpecError`: `cable` requires `lower_anchor`, `upper_anchor`, `barrel_radius_mm`, `length_mm`, `min_bend_radius_mm`.
  - `hs_price_parts` gave verified LCSC parts for TRIAC (`C9100` `BTA16-600BRG`, $0.8458) and thermal fuse (`C3032551` `K2`, 115 °C 250 V 2 A, $0.1041).
  - `hs_buildability_gate` passed.
- Sent `requests/006.json` testing the corrected `hs_clamshell_hinge` schema (`lower_anchor`, `upper_anchor`, `barrel_radius_mm`, `length_mm`, `min_bend_radius_mm`), `hs_bom_check`, and `hs_price_parts` for `Everlight`, `CR2032`, and `FPC`.
- Next: read `results/006.json`, update `design/` with the verified hinge spec, LCSC parts, and `faults.md` audit fixes (tachometer/CR2032/FPC wiring & BOM coverage), then run `suite`, `simulate`, and `ask_judge`.

## Turn 7
- Read `results/006.json`, `results/005.json`, `results/004.json`, `brief.md`, `acceptance.py`, `faults.md`, and all `design/` files.
- Diagnosed Turn 6 `hs_clamshell_hinge` failure: `axis: [-3, 201]` placed the hinge on the left while `clamshell_hinge` rotates `upper` clockwise (`-theta`), swinging the lid straight into `lower`; moving `axis` to the right rear edge `[263, 201]` eliminates overlap across `0..155 deg`. Also added `bend_radius_source`, `loop_slot_mm`, and `loop_gap_mm` to `cable`.
- Applied updates across `design/`:
  - `design/machine.json`: updated `hinge.spec` to right-rear `axis: [263, 201]` with `lower_anchor: [248, 194]`, `upper_anchor: [248, 208]`, `barrel_radius_mm: 3.0`, `length_mm: 46.0`, `min_bend_radius_mm: 3.0`, `bend_radius_source`, `loop_slot_mm: 14.0`, `loop_gap_mm: 8.0`; updated `BTA16-600BRG` (`C9100`, $0.8458), `AFC07-S10FCC-00` (`C11050`, $0.1036), `K2` (`C3032551`, $0.1041), and added BOM lines for `FFC-10P-0.5MM-50MM-A`, `CR2032-3V-CELL`, `AL-SPREADER-200X250X2`, `IEC-C14-INLET-SW`, `M4X45-SCREW-NUT-KIT`, and `MAG-N35-10X5X2` (total mass 2698.0 g).
  - `design/firmware/tempeh_controller/tempeh_controller.ino`: inverted fan PWM output (`255 - duty`) via `setFanDuty()` for the `NDS331N` open-drain driver, added conditional PI anti-windup (`PI_INTEGRAL_MAX = 0.25`, `KI_PER_S = 0.012`), and widened detached/open-heater watchdog (`WATCHDOG_ENERGY_S = 60.0s`, `WATCHDOG_MIN_RISE_C = 0.35 C`, arm below `target - 1.0 C` and `duty >= 0.35`).
  - `design/assembly.md`, `design/test_procedure.md`, `design/decisions.md`: synced all part numbers, hinge/FPC geometry, fan tach test point `TP1`, and thermal cutoff margin rationale.
- Sent `requests/007.json` running `suite`, `hs_clamshell_hinge`, `hs_price_parts` (`LED red`, `10k 0805`, `330R`), and `ask_judge`.
- Next: read `results/007.json`, address any `suite`/`ask_judge` findings, run custom `simulate` scenarios, and verify everything before final submission.

## Turn 8
- Read `results/007.json`, `requests/007.json`, `notes.md`, `brief.md`, `faults.md`, `acceptance.py`, and all `design/` files.
- `results/007.json` showed 4 remaining suite failures:
  1. `bom[0].requires` missing `i_draw_a` for `server-rack-fans`.
  2. `hinge.spec.cable` (`[248,194]`/`[248,208]`, `length_mm: 46`) crossed `wrap_deg = 0` at 151 deg causing path jump to 51.4 mm and `slot_needed_mm = 17.4 mm > 14 mm`.
  3. `controller.catalog_id` was `"C14877"` instead of `"arduino_uno"`.
  4. `ask_judge` returned `{"error": "no judge in this run"}`.
- Fixes applied:
  - `design/machine.json`: added `"i_draw_a": 4.0` to `bom[0].requires`; set `controller.catalog_id` to `"arduino_uno"`; moved hinge cable anchors to `[244, 198]` and `[244, 204]` with `length_mm: 50.0` (maintaining `wrap_deg` 180 -> 25 deg, path 39.3..47.4 mm, `slot_needed_mm` ~12.1 mm < 14 mm); added LCSC-verified `0805W8F1002T5E` (`C17414`) and `RC0805FR-07330RL` (`C105878`) resistors.
  - `design/firmware/tempeh_controller/tempeh_controller.ino`: widened `TEMP_MIN_VALID_C = 5.0f`, `TEMP_MAX_VALID_C = 90.0f` (brackets 0..100 C probe ends while permitting hot starts up to 89 C), raised `PI_INTEGRAL_MAX = 0.50f`, and raised watchdog arming threshold to `current_duty >= 0.65f`.
  - `design/assembly.md`: updated FPC anchor coordinates, 50 mm cable length, and resistor part numbers.
- Sent `requests/008.json` with `suite`, `hs_clamshell_hinge`, and `hs_buildability_gate`.
- Next: inspect `results/008.json` (including full `function_checks` firmware simulation output) and fix any firmware or suite issues found.

## Turn 9
- Read `results/008.json`, `requests/008.json`, `brief.md`, `acceptance.py`, `faults.md`, and all `design/` files.
- `results/008.json` passed `suite` (all 16 `function_checks` runs, thermal 64.0 C < 85.0 C, load 35 W / 165 W << 3520 W, hinge 0-155 deg 0 overlap), `hs_clamshell_hinge`, and `hs_buildability_gate`.
- Conducted a thorough `brief.md` + `faults.md` audit beyond `acceptance.py` and identified concrete gaps to fix:
  1. **Digital display (`tempeh_controller.ino`)**: `updateOLED()` currently writes only a 16-byte bar on page 0 rather than readable numeric temperature/status/time digits. Need a compact `PROGMEM` 5x7 font renderer so the OLED displays live temperature, mode/fault, lid state, and RTC time (zero impact when `oled_present == false` in headless simulation).
  2. **25 kHz PWM (`tempeh_controller.ino`)**: `analogWrite(PIN_FAN_PWM, ...)` uses Uno's default 490 Hz rather than the 25 kHz PWM specified in `test_procedure.md` (`FT-SRVFAN-SPIN`) and Intel 4-pin fan spec; configure Timer 1 (`D9`) for 25 kHz phase-correct PWM without touching Timer 0 (`millis()`).
  3. **Serial RTC setup (`tempeh_controller.ino`)**: `assembly.md` mentions setting DS3231 clock time via serial/I2C, so add a non-blocking `Serial` command handler (`SET HH:MM:SS` / `STATUS`).
  4. **BOM & wiring completeness (`faults.md` audit)**:
     - `assembly.md` references 4.7 kΩ I2C pull-ups, MOC3063->BTA16 gate limiting/bleed resistors, and `SRV-FAN-12V-PWM` Pin 1 GND return, plus `LM2596SX-5.0/NOPB` and `ATMEGA328P-AU` need their supporting inductor/diode/caps/crystal/protoboard (or off-the-shelf Uno/buck modules) and LCSC-verified red LED instead of search-page URLs.
- Sent `requests/009.json` querying `hs_price_parts` for `4.7k 0805`, `SS34`, `33uH`, `100nF 0805`, `red LED`, and `220uF`.
- Next: read `results/009.json`, upgrade `tempeh_controller.ino`, complete the BOM/wiring in `machine.json` and `assembly.md`, and run final verification (`suite`, `hs_bom_check`, `hs_clamshell_hinge`, and custom `simulate` scenarios).

## Turn 10
- Read `results/009.json`, `requests/009.json`, `results/008.json`, `brief.md`, `acceptance.py`, `faults.md`, and all `design/` files.
- Verified LCSC passives from `results/009.json`:
  - 4.7 kΩ 0805: `C17673` (`0805W8F4701T5E`, $0.0051)
  - Schottky diode: `C8678` (`SS34`, 3 A 40 V SMA, $0.0351)
  - Buck inductor: `C9400` (`SMDRI127-330MT`, 33 uH 3 A, $0.2358)
  - 100 nF 0805: `C49678` (`CC0805KRX7R9BB104`, 50 V X7R, $0.0189)
  - 220 uF 25 V: `C160162` (`ERS1EM221F12OT`, $0.0356)
  - (`red LED` returned 7-segment displays; re-querying discrete LED + crystal/caps/TRIAC gate resistors).
- Upgraded `design/firmware/tempeh_controller/tempeh_controller.ino`:
  - Added `PROGMEM` 5x7 font renderer (`FONT_5X7`, `oledClear()`, `oledDrawLine()`) showing RTC time, measured & target temperature (°C), heater/lid state, and fault/schedule status on the 128x64 SSD1315 OLED (`0x3C`) within 32-byte `Wire` TX packets.
  - Replaced 490 Hz `analogWrite` with Timer 1 Phase-Correct 25.000 kHz PWM on D9 (`ICR1 = 320`, `initFanPWM25kHz()`) while preserving `NDS331N` inversion and leaving Timer 0 (`millis()`) untouched.
  - Added non-blocking `Serial` (`115200` baud) setup parser (`TIME HH:MM:SS`, `SCHED HH:MM`, `SET TT.T`, `STATUS`) matching `assembly.md` commissioning steps.
- Updated `design/machine.json`, `design/assembly.md`, and `design/test_procedure.md` with the verified LCSC passives from `results/009.json` (`0805W8F4701T5E` C17673, `SS34` C8678, `SMDRI127-330MT` C9400, `CC0805KRX7R9BB104` C49678, `ERS1EM221F12OT` C160162, plus `0805W8F1002T5E` qty 3 for RESET pull-up), Pin 1 fan GND, 25 kHz PWM, Serial setup commands, OLED readout, and `K2` open-fuse watchdog coverage.
- Sent `requests/010.json` running `suite` on the updated firmware + `machine.json` plus `hs_price_parts` for `16MHz`, `22pF`, `360R`, `39R`, and `0805 LED`.
- Next: read `results/010.json`, add crystal/caps/gate resistors/LED LCSC parts if found, run final `suite` + `hs_bom_check` + `hs_clamshell_hinge`, and submit.
