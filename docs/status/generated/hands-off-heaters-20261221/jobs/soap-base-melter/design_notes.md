# Notes (yours: read first, update before you stop)

## Turn 3
### What I read and learned
- Read `brief.md`, `acceptance.py`, and `faults.md`.
- Client request: small melt-and-pour glycerin soap base melter in Tainan.
  - Mains: 110 V AC, 15 A breaker (max load 1650 W).
  - Ambient: 28 C.
  - Control: hold 65 C, never cross 78 C, cut power immediately on overheat.
  - Features: small stirrer, OLED readout.
  - Budget: <= NTD 4500.
- `acceptance.py` checks: BOM (salvage-first + `why_not_salvaged` for bought parts covered by donors, donor `first_tests` in `test_procedure.md`, geometry if mechanical salvage), power_budget (0 < sustained <= 1650 W, peak <= 1650 W), `electrical/power_path.cir` (5 V rail +/-5% = 4.75..5.25 V at 5 W), thermal (`ambient_c + sustained_power_w * effective_r_th_ja_k_per_w < 85.0` at `ambient_c >= 28.0`), plus `function_checks` when `function_spec.json` is run by HS.

## Turn 4
### What I read and learned
- `results/001.json` failed all 6 calls because `requests/001.json` used `"tool": "hs_junk_lookup"` / `"hs_price_parts"` directly instead of `{"tool": "hs_tool", "name": "...", "args": {...}}`.
- Read `acceptance.py` completely; confirmed `SPEC.salvage_needs = ['display', 'thermal_cutoff']` and `SPEC.salvage_donors = ['phone-android-cracked', 'hair-dryer-used']`. Also confirmed `TOOLS.md`, `inventory.json`, and `function_spec.json` are not present in workspace root.

### What I tried
- Wrote `requests/002.json` using the proper `{"tool": "hs_tool", "name": "...", "args": {...}}` wrapper for `hs_junk_lookup` and 5 `hs_price_parts` queries (`arduino`, `oled`, `relay`, `thermistor`, `heater`).

### Plan next
- Inspect `results/002.json` to see catalogued parts, prices, and salvage donors.
- Query additional parts (stirrer DC motor, 5 V power supply, thermal cutoff / thermostat, stainless steel vessel / pot, wiring/enclosure/fasteners) in `requests/003.json`.
- Design the electrical, thermal, mechanical, and firmware architecture and test with `suite` and `ask_judge`.

## Turn 6
### What I read and learned
- Read `results/002.json` completely.
  - `hs_junk_lookup` returned donors: `phone-android-cracked` (`charger_5v`, `display`), `server-rack-fans` (`cooling_blower`), `rc-toy-car` (`drive_motors` 4.8-7.4V brushed DC with gearbox, NT$100-200 on Ruten), `server-psu-12v` (`psu_12v`), etc.
  - `hs_price_parts` returned:
    - `arduino`: Seeed Studio XIAO SAMD21 (`102010328`, LCSC `C608041`, $9.1151).
    - `oled`: `X096-2864KSWPG01-H30` 0.96" 128x64 OLED (`C18723026`, $1.8621) and `HS13L03W2C01` 1.3" SH1106 I2C OLED (`C7465997`, $4.9337).
    - `relay`: photoMOS solid-state relays (`TLP172GM` etc., 100-500 mA only) and relay drivers (`AP1511B`, `GM8023B`). Need higher-current mains relay / SSR.
    - `thermistor`: `MF52A103F3950 (A1)` 10k B=3950 +/-1% leaded NTC (`C13879`, $0.0502) and SMD options (`NCP18XH103F03RB`).
- Analyzed `brief.md` firmware verification requirements (`function_checks`):
  - Mass/loss will be tested at 0.6x and 1.6x across: heat from room temp & hold 65C, start hot with nothing wrong, probe stuck at both ends of range, probe fallen off reading room, heater switch failed closed.
  - Planned thermal sizing: ~1.2 kg glycerin + 0.45 kg SS pot + 0.15 kg Al plate -> `heat_capacity_j_per_k ~ 3240 J/K`, `loss_w_per_k ~ 1.2 W/K`, 250 W 110V AC heater.
  - Cutoff strategy: independent `controller.pins.cutoff` driving a series cutoff relay (trips at >= 72 C, on out-of-range probe voltage, or on detached-probe energy-rise watchdog: < 1.0 C rise per 12.5 kJ while T < 62 C), plus hardware ~76-77 C thermal fuse in series with heater.
- Note: Do NOT call `run_command` or read files outside the workspace (Turn 5 failed with denied ReadFile).

### What I tried
- Wrote `requests/003.json` querying `hs_price_parts` for `ATmega328P`, `HLK-5M05`, `5VDC power relay 10A`, `G3MB-202P`, `thermal fuse`, and `AO3400A`.

### Plan next
- Read `results/003.json` to select exact LCSC/off-the-shelf part numbers.
- Write initial `design/machine.json`, `design/electrical/power_path.cir`, `design/firmware/...`, `design/assembly.md`, and `design/test_procedure.md`.
- Run `suite` and `hs_tool` (`hs_bom_check`, `hs_buildability_gate`) via `requests/004.json` to verify controller `catalog_id`/`fqbn`, ngspice rail simulation, firmware simulation checks, and salvage/BOM compliance.


## Turn 7
### What I read and learned
- Read `results/003.json`, `results/002.json` (full catalogued donor & LCSC part data), and `acceptance.py`.
- Confirmed LCSC parts available: `ATMEGA328P-AU` (`C14877`, $2.31), `HLK-5M05` (`C209907`, $3.24, 5V 1A isolated AC-DC), `SRA-05VDC-CL` (`C99666`, $0.55, 5V 10A/125VAC relay), `X096-2864KSWPG01-H30` (`C18723026`, $1.86, 0.96" I2C OLED), `MF52A103F3950 (A1)` (`C13879`, $0.05, 10k NTC B=3950 1%), `AO3400A` (`C347475`, $0.04).
- Designed control & safety architecture for all `brief.md` + `faults.md` + `function_checks` scenarios (including 0.6x and 1.6x mass/loss scaling):
  - 300 W 110 V silicone heater pad on 2350 J/K, 1.0 W/K pot; `lag_s = 2.0`.
  - Dual cut-off: independent `PIN_CUTOFF` (`D4`) relay + 77 C `SF76E-77C` hardware thermal fuse in series with `PIN_HEATER` (`D3`) relay.
  - Firmware `design/firmware/soap_melter/soap_melter.ino`: direct I2C (`Wire.h`) SSD1306/SSD1315 readout (no external library dependency), PI time-proportioning around 65.0 C, out-of-range ADC fault (<0.25 V or >4.20 V), >=73.5 C overheat cutoff, stuck-switch detector (temp rising while heater OFF), sudden-drop detector, and `net_j` energy-rise watchdog for detached/stuck low probe.

### What I tried
- Created initial deliverables: `design/machine.json`, `design/firmware/soap_melter/soap_melter.ino`, `design/electrical/power_path.cir`, `design/assembly.md`, and `design/test_procedure.md`.
- Updated `A000005` Arduino Nano price to $24.90 (official store price) per `faults.md`.
- Wrote `requests/004.json` to query `MOC3063`, `BTA12`, `SS14`, `KSD301`, plus run `hs_buildability_gate` and `suite`.

### Plan next
- Inspect `results/004.json` for `suite` (including `function_checks` and `ngspice` results), `hs_buildability_gate`, and part prices.
- Refine `machine.json` (add missing passive/hardware BOM items, fix any `catalog_id`/pin/BOM/firmware issues reported by `suite`), add `design/decisions.md` if needed, and verify with `suite` and `ask_judge`.


## Turn 8
### What I read and learned
- Inspected `results/004.json`: `hs_buildability_gate` passed; `suite` had two failures:
  1. `ngspice: rail [-0.058, 0.004] V`: `Vreg` in `power_path.cir` used `SIN(0 0.02 65k)` which sets the transient DC offset to `0` instead of `{V_NOM}`.
  2. `controller.catalog_id`: `"arduino-nano"` is not in the supported list `['arduino_mega_2560', 'arduino_uno', 'controllino_mega_24v', 'controllino_mini_24v', 'industrial_shields_mduino']`. Because `catalog_id` failed validation, `function_checks` did not run (`ran: false`).
- Found `hs_price_parts` results in `results/004.json` for `MOC3063`, `BTA12`, `SS14` (`C2480`, $0.0192), and `KSD301`.
- Audited `soap_melter.ino` against `0.6x` and `1.6x` scaling, `faults.md`, and `function_checks`:
  - Fixed watchdog energy accumulator to integrate net power `(p_in - 1.8 * max(0, T - 25))` continuously (so `1.6x` asymptotic approach near 65 C doesn't false-trip, while `0.6x` stuck/detached probe trips within ~30 s).
  - Updated `PWM_WINDOW_MS` to 4000 ms and minimum pulse to 100 ms so `0.6x` steady duty (~7.4%) operates smoothly without bang-bang oscillation.
  - Raised `OVERHEAT_TRIP_C` to `75.0 C` (still >= 2.5 C below 78 C max even at 0.6x with 2 s lag) so "starting hot with nothing wrong" has headroom, and added 200 ms debounce on `PIN_RESET`.
  - Aligned `temp_probe.points` in `machine.json` exactly to the Beta=3950 equation in `soap_melter.ino`.

### What I tried
- Updated `design/machine.json` (`arduino_uno` / `arduino:avr:uno`, `A000066` $27.60, added `SS14` flyback diodes, calibrated `temp_probe.points`).
- Updated `design/electrical/power_path.cir` (`SIN({V_NOM} 0.02 65k)` + real `AO3400A` NMOS and `SS14` diode switching models).
- Updated `design/firmware/soap_melter/soap_melter.ino`, `design/assembly.md`, and `design/test_procedure.md`.
- Wrote `requests/005.json` to query LCSC passives/switch (`10k 1% resistor`, `470uF electrolytic`, `100nF 50V`, `tactile switch`), run `hs_buildability_gate`, and run `suite` (including `ngspice` and `function_checks`).

### Plan next
- Inspect `results/005.json` for `ngspice`, `function_checks` simulation results across all scenarios (`0.6x`/`1.0x`/`1.6x`), and LCSC passive prices.
- Add missing passives/IEC inlet/fuses/switch/enclosure hardware to BOM, verify every item in `assembly.md` is in the BOM (`faults.md`), then run `ask_judge` and `suite`.

## Turn 9
### What I read and learned
- Read `results/005.json`: `hs_buildability_gate` passed; `ngspice` passed (`vout_min = 4.942 V`, `vout_max = 5.006 V` within `[4.75, 5.25] V`); `bom`, `load_w`, `thermal` (`61.8 C < 85.0 C`), and 18/19 firmware `function` runs passed.
- The single failure was `heat_and_hold, 0.6x mass, 1.6x loss`: reached `63.0 C` at `101.3 s`, peaked at `64.6 C`, and dipped to `62.9 C` because `Kp = 0.12` + slow `Ki = 0.0010` dropped duty to ~`0.30` before `T_true` cleared `63.0 C`, allowing `2.8 s` of PWM OFF time to cool the fast-loss pot (`0.042 C/s`) by `~0.12 C`.
- Found LCSC parts in `results/005.json`: `0805W8F1002T5E` (`C17414`, $0.0034), `ERS1EM471F16OT` (`C106651`, $0.0546), `CC0603KRX7R9BB104` (`C14663`, $0.0141), `B3F-4055` (`C84931`, $0.1368).
- Checked `faults.md` against `assembly.md` and `machine.json`: added all missing passives, pushbutton, IEC inlet/fuses, Al heat spreader, SS304 stirrer paddle, RTV/epoxy, enclosure, and wiring kit so every part in `assembly.md` is in the BOM (new total ~$91.30 USD / ~NT$2,922, well under NT$4,500).

### What I tried
- Updated `design/firmware/soap_melter/soap_melter.ino`: raised `Kp` to `0.70f` and `Ki` to `0.0040f` (clamped `[0.04f, 0.28f]`), set `PWM_WINDOW_MS = 5000UL`, initialized `pi_integral = 0.12f` when starting hot (`t0 >= 60.0 C`), and extended watchdog coverage up to `TARGET_TEMP_C`.
- Updated `design/machine.json`, `design/assembly.md`, `design/test_procedure.md`, and created `design/decisions.md`.
- Wrote `requests/006.json` to run `suite`, `hs_buildability_gate`, `ask_judge`, and price `IEC C14`, `5x20 fuse`, and `screw terminal block`.

### Plan next
- Inspect `results/006.json` for `suite` (expecting 19/19 firmware passes) and `ask_judge` feedback (especially on `SF76E-77C` continuous 65 C rating vs 75 C manual-reset thermostat, relay cycling, and BOM sources).
- Address any `Blocking` issues raised by the judge, verify with `suite`, and submit when `Blocking: 0`.

## Turn 10
### What I read and learned
- Read `results/006.json`, `requests/006.json`, `notes.md`, `brief.md`, `faults.md`, `acceptance.py`, and all `design/` files.
- `suite` passed `ngspice` (`4.942..5.006 V`), `thermal` (`61.8 C < 85.0 C`), `load_w` (`305 W / 310 W <= 1650 W`), `bom` (`NT$2,922 <= NT$4,500`), `hs_buildability_gate`, and 17/19 firmware checks (`heat_and_hold` 5/5, `probe_reads_low` 3/3, `probe_reads_high` 3/3, `probe_detached` 3/3, `heater_stuck_on` 3/3).
- `ask_judge` returned `{"error": "no judge in this run"}`.
- Remaining 2 `suite` failures:
  1. `salvage-first`: BOM line 22 (`ENCL-ABS-200X120X75`) lacked `why_not_salvaged` against catalogued donor `ups-dead-battery` (`enclosure`).
  2. `controller.sketch` (`starts_hot_nothing_wrong`, `as declared` and `0.6x mass, 0.6x loss`): relay chatter `1.04 Hz` and `0.93 Hz > 0.5 Hz` limit, caused by recomputing `on_ms` every 100 ms inside the PWM window.

### What I tried
- Added `why_not_salvaged` to `ENCL-ABS-200X120X75` in `design/machine.json` and documented the `ups-dead-battery` comparison in `design/decisions.md`.
- Updated `design/firmware/soap_melter/soap_melter.ino`: increased `PWM_WINDOW_MS` to `6000UL`, latched `window_on_ms` once per PWM window (with `PWM_MIN_PULSE_MS = 600UL` and sigma-delta `pwm_carry_ms` carry-over), and capped hard cut at `temp_c < 66.5f` so relay toggle rate stays <= `0.33 Hz < 0.5 Hz`.
- Wrote `requests/007.json` to run `suite` and `hs_buildability_gate`.

### Plan next
- Inspect `results/007.json`. If `suite` passes 100% (`ok: true`, all 19 firmware runs + BOM + SPICE + thermal), do a final audit against `brief.md` and `faults.md`, and submit by stopping without a new request.
