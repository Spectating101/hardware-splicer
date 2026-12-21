# Notes (yours: read first, update before you stop)

## Turn 1
- Read `brief.md`, `acceptance.py`, `faults.md`.
- Client request: beeswax dip warmer for Taichung workshop, 110 V AC 15 A breaker (1650 W max), 24 C ambient, hold 78 C, never exceed 92 C, on overheat cut power completely, small stirrer, digital display, budget NTD 6800.
- Sent `requests/001.json` (`hs_junk_lookup`, `hs_price_parts`).

## Turn 2
- Read `results/001.json` (plus `acceptance.py`, `faults.md`, `brief.md`).
- Designed initial architecture in `design/`. Sent `requests/002.json`.

## Turn 3
- Read `results/002.json`. Found 3 suite failures:
  1. `salvage-first`: BOM line 11 (`YM-200-CERAMIC-KIT`) lacked `why_not_salvaged` explaining why `ups-dead-battery` enclosure donor is unsuitable.
  2. `ngspice`: `Vpsu v_psu 0 DC 5.05 SIN(0 0.015 65k)` had `VO=0` in `SIN(...)`, overriding DC=5.05 during transient analysis and yielding negative `vout` (`[-0.117, -0.013] V`).
  3. `controller.catalog_id`: used `"arduino-uno"` instead of `"arduino_uno"`, which prevented `function_checks` from running (`"ran": false`).
- Also spotted and fixed 4 deeper design issues from reviewing `faults.md` and datasheets:
  - `103AT-2-10K-SS` (Semitec `103AT-2` is B=3435 K, mismatching B=3950 K firmware): switched BOM line to verified `MF52A103F3950` (`C13879`) potted in 304SS sleeve.
  - `WEA012864DWPP3N00000` (3.3 V bare module): switched BOM line to 3.3V/5V compatible `Seeed 104020208` Grove 0.96" SSD1306 I2C OLED.
  - Added `PIN_SAFETY_SENSE` (`D7`, `INPUT_PULLUP`) + pull-down sensing of `KSD9700-90C-NC` in `warmer.ino` so an auto-resetting bimetal cutout trip latches in firmware and cannot self-reclose unnoticed (`faults.md` hardwired safety chain / auto-release check).
  - Improved `warmer.ino` PI anti-windup + bleed-down above `78.4 C` and added 5x7 font numeric temperature + status rendering on the SSD1306 OLED.
- Fixed `design/electrical/power_path.cir` (`SIN(5.05 0.015 65k)` and exact `1.000 A` pulse sum), `design/machine.json`, `design/assembly.md`, and `design/test_procedure.md` (matching `D7` safety sense, `MF52A103F3950`, `Seeed 104020208`, and exact wire gauges).
- Sent `requests/003.json` with 5 `hs_price_parts` queries (`2N2222`, `1N4007`, `1N5819`, `1.5k 0.1%`, `470uF`) and `suite`.
- Next: Inspect `results/003.json` (especially ngspice & `function_checks` firmware simulation!), split `BOM-PASSIVES-HARDWARE-KIT` into individual real MPNs, and run `ask_judge` / `simulate` edge cases before final submission.

## Turn 4
- Read `results/003.json`: `suite` passed (`ok: true`, all 19 firmware runs passed, `vout` in `[4.934, 5.035] V`, `thermal` 59.0 C < 85 C, `quote_ntd` 4570 <= 6800). Also got LCSC MPNs for `2N2222A-338` (`C22751485`), `1N4007` (`C2985028`), `1N5819` (`C2474`), `RT0603BRD071K5L` (`C705741` / `RT0805BRD071K5L` `C126687`), `ERS1EM471F16OT` (`C106651`).
- Audited `warmer.ino`, `assembly.md`, and `test_procedure.md` against `brief.md` and `faults.md`:
  - Removed erroneous `330 ohm` series resistor on `D5 -> G3NA-210B-UTU-DC5-24` (which would drop 5 V input below G3NA's 4.0 V minimum turn-on threshold); added `10k` pull-down to keep SSR off during MCU reset.
  - Added `1000 ms` power-up grace in `warmer.ino` (`PIN_CUTOFF` stays LOW until probe & safety sense settle) instead of single-sample latch in `setup()`.
  - Cleared full 128x64 GDDRAM in `oled_init()`.
  - Added stirrer hysteresis (`63.0 C` ON / `60.5 C` OFF) + 1 s PWM soft-start ramp to avoid chatter and 5 V rail inrush dips.
  - Tightened detached-probe watchdog (`35 s`, `0.30 C` rise, `< 75.5 C` at `duty >= 0.85`) and added edge-detection on `PIN_RESET` so a stuck button cannot auto-reset faults.
- Sent `requests/004.json`: 5 `hs_price_parts` queries (`IRLZ44N`, `MF-R150`, `4.7uH`, `220uF 25V`, `100nF`) + `suite`.
- Next: Inspect `results/004.json`, split `BOM-PASSIVES-HARDWARE-KIT` (and `YM-200-CERAMIC-KIT`) into real individual MPNs with real shop URLs, then run `hs_bom_check`, `hs_buildability_gate`, `ask_judge`, and `suite` before deciding whether to submit.

## Turn 5
- Read `results/004.json`, `results/003.json`, `brief.md`, `faults.md`, `acceptance.py`, and all files under `design/`.
- Confirmed `suite` passed (`ok: true`, all 19 firmware runs passed, `vout` `[4.934, 5.035] V`, `thermal` `59.0 C < 85 C`, `quote_ntd` `4570 <= 6800`).
- Identified remaining design/BOM weaknesses to fix before submission:
  1. `BOM-PASSIVES-HARDWARE-KIT` is a synthetic bundled line with a generic category URL; must be split into real individual BOM lines with verified MPNs, prices, and product/datasheet URLs, all matching `assembly.md` and `power_path.cir` (`IRLZ44NPBF` `C38774`, `2N2222A` `C20616319`, `1N4007` `C2985028`, `1N5819` `C2474`, `RT0805BRD071K5L` `C126687`, `ERS1EM471F16OT` `C106651`, `ERS1EM221F12OT` `C160162`, `CT4-0805-2F4-63V-0.1uF-S` `C110254`, `CY54-4.7UH` `C2929429`). Note: `CY54-4.7UH` has 52 mOhm DCR, so `power_path.cir` `R_l_dcr` should be updated from `0.025` to `0.052` to match the real part.
  2. `YM-200-CERAMIC-KIT` cites `Takachi YM-200` which is too small for a `120 mm` diameter x `150 mm` pot + `15 mm` ceramic fiber insulation + control box, and isn't a ceramic kit; replace with properly sized housing + ceramic fiber blanket lines.
  3. Sent `requests/005.json` (`hs_price_parts` for `RS-15-5`, `10k 1/4W`, `1.5A PPTC`, `3A 250V fuse`, `push button switch`, `rocker switch`; `MF52A103F3950` `C13879` is already verified in `results/002.json`).
- Next: Inspect `results/005.json`, update `design/machine.json`, `design/electrical/power_path.cir`, `design/assembly.md`, and `design/test_procedure.md` so every part is real, sized properly, and wired cleanly, then run `hs_bom_check`, `hs_buildability_gate`, `ask_judge`, and `suite`.

## Turn 6
- Read `results/005.json`, `requests/005.json`, `brief.md`, `faults.md`, `acceptance.py`, and all `design/` files.
- Confirmed LCSC parts from `results/003.json`..`results/005.json`: `MF1/4W-10K±1%-ST52` (`C2903232`), `5x20 BLX-A` fuse holder (`C3131`), `XKB5858-W` pushbutton (`C318871`), `RS601A-1010011BB` 250V 6A rocker switch (`C2885779`), `CT4G-0805-2X1-63V-0.1uF-K` (`C400087`), `CY54-4.7UH` (`C2929429`, 52 mOhm DCR), `IRLZ44NPBF` (`C38774`), `2N2222A` (`C20616319`), `1N4007` (`C2985028`), `1N5819` (`C2474`), `RT0805BRD071K5L` (`C126687`), `ERS1EM471F16OT` (`C106651`), `ERS1EM221F12OT` (`C160162`).
- Updated `design/electrical/power_path.cir` `R_l_dcr` from `0.025` to `0.052` ohm to match `CY54-4.7UH` datasheet DCR.
- Updated `design/firmware/warmer.ino` `STIRRER_RUN_PWM` to `255` (full 5 V torque at 60 RPM after 1 s soft-start ramp `51/step`, eliminating PWM switching loss and stall risk in viscous wax).
- Sent `requests/006.json` (`hs_price_parts` for `1kΩ 250mW`, `220Ω 250mW`, `Resettable Fuses 1.5A`, `1.5A Resettable`, `3.15A 250V`, `5x20 250V`).
- Next: Read `results/006.json`, replace `BOM-PASSIVES-HARDWARE-KIT` and `YM-200-CERAMIC-KIT` in `design/machine.json` with exact real MPNs and properly sized enclosure/insulation/heatsink/cord lines, align `assembly.md` & `test_procedure.md` (including `1.0 kΩ` safety-sense pull-down), and run `hs_bom_check`, `hs_buildability_gate`, `ask_judge`, and `suite`.

## Turn 7
- Read `results/006.json`, `results/005.json`, `results/004.json`, `results/003.json`, `brief.md`, `faults.md`, `acceptance.py`, and all `design/` files.
- Verified `results/006.json` parts:
  - `C369169` (`JK-mSMD075-33`) is 750 mA hold / 1.5 A trip (too small for 1.0 A load); need an `I_hold >= 1.5 A` polyfuse.
  - `2010T3.15A250V` (`C354904`) is a square PCB-mount fuse, whereas `5x20 BLX-A` (`C3131`) needs a 5x20 mm cylindrical 3 A/3.15 A 250 V fuse.
  - `XKB5858-W` (`C318871`, pushbutton) and `RS601A-1010011BB` (`C2885779`, 250 V 6 A SPST rocker switch) are confirmed.
  - Confirmed `PROBE_V_MIN = 0.26f` in `warmer.ino` must remain above `0.2136 V` (`0.0 C` end of `temp_probe.points`) so `probe_reads_low` is caught cleanly.
- Sent `requests/007.json` (`hs_price_parts` for `I_hold >= 1.5 A` polyfuse, 5x20 3 A fuse, through-hole `MF1/4W` 1 kΩ & 220 Ω resistors, TO-220/SSR heatsink, plus `suite` to verify Turn 6's `power_path.cir` and `warmer.ino` edits).
- Next: Read `results/007.json`, split `BOM-PASSIVES-HARDWARE-KIT` and replace `YM-200-CERAMIC-KIT` in `design/machine.json` with real, properly sized parts and shop URLs, align `assembly.md` (including `1.0 kΩ` pull-down) and `test_procedure.md`, then run `hs_bom_check`, `hs_buildability_gate`, `ask_judge`, and `suite`.

## Turn 8
- Read `results/007.json`, `results/003.json`..`006.json`, `brief.md`, `faults.md`, `acceptance.py`, and all files under `design/`.
- Confirmed `results/007.json` `suite` passed (`ok: true`, all 19 firmware runs passed, `vout` `[4.915, 5.030] V`, `thermal` `59.0 C < 85.0 C`, `quote_ntd` `4570 <= 6800`).
- Confirmed LCSC MPNs from `007.json`: `MF1/4W-1KΩ±1%T52` (`C713997`), `MF1/4W-220Ω±1%T52` (`C714546`), `5x20 BLX-A型 保险丝支架 XC-7` (`C3131`).
- Noted remaining gaps to close before submission:
  1. `1.5A 30V Resettable` returned 750 mA hold / 1.5 A trip parts; need `I_hold >= 1.5 A` (`I_trip ~ 3 A`).
  2. `C2840862` (5x20 6.3 A fuse) has stock 1; querying `5x20mm Disposable fuses` for high-stock 3A/3.15A/5A 5x20 mm fuse, plus `Terminal Blocks 5.08mm 2P` and `Heatsinks`.
  3. `assembly.md` still specifies `2.2 kΩ` pull-down on `PIN_SAFETY_SENSE` (`D7`) whereas `MF1/4W-1KΩ±1%T52` (`1.0 kΩ`, giving `<= 0.24 V` LOW when `KSD9700` opens) is cleaner; also verify immediate `PIN_HEATER = LOW` gating on `!safety_chain_ok` in `warmer.ino` and conservative `4.3 W` warm-up control-box dissipation in `machine.json`.
  4. Replace `BOM-PASSIVES-HARDWARE-KIT` and `YM-200-CERAMIC-KIT` in `design/machine.json` with real individual MPNs, verified unit prices, and real shop/LCSC URLs.
- Sent `requests/008.json` (`hs_price_parts` for `3A Resettable Fuses`, `1.6A Resettable`, `5x20mm Disposable fuses`, `Terminal Blocks 5.08mm 2P`, `Heatsinks`, plus `hs_buildability_gate`).
- Next: Read `results/008.json`, update `design/machine.json`, `design/assembly.md`, `design/test_procedure.md`, and `design/firmware/warmer.ino`, then run `hs_bom_check`, `suite`, and `ask_judge`.

## Turn 9
- Read `results/008.json` (and `results/003.json`..`007.json` for confirmed LCSC MPNs/prices). Confirmed `H30-160` (`C49166596`, 1.6 A hold / 3.2 A trip, 30 V, 60–140 mΩ), `2010T3.15A250V` (`C354904`, 3.15 A 250 V time-lag fuse — safer than 2.5 A against derating/inrush at 1.97 A continuous warm-up), `WJ500V-5.08-2P` (`C8465`, 250 V 18 A 2P terminal block).
- Eliminated both placeholder/bundled BOM lines (`BOM-PASSIVES-HARDWARE-KIT` and `YM-200-CERAMIC-KIT`): split into 35 individual real BOM lines with verified MPNs, prices, and product/shop URLs (`ZEBRA-18CM-SS304-POT` outer housing, `SUPERWOOL-PLUS-13MM` ceramic fiber blanket, `Hammond 1590DD` die-cast aluminum control box, `Omron Y92B-A100` SSR heatsink, `Volex 17239-10-B1` NEMA 5-15P cord, and all verified LCSC passives/semiconductors/switches/terminals), totaling ~NT$5,374 (well under NT$6,800).
- Updated `design/electrical/power_path.cir` `R_ptc` from `0.045` to `0.140` ohm to match `H30-160` (`C49166596`) worst-case post-trip resistance.
- Improved `design/firmware/warmer.ino`, `design/assembly.md`, and `design/test_procedure.md` for `PIN_SAFETY_SENSE` (`D7`): kept `INPUT_PULLUP` (so undriven `D7` reads `HIGH` in HS's firmware simulator) paired with an external `1.0 kΩ` (`MF1/4W-1K+-1%T52`) pull-down directly at `D7` to `GND` (pulling `<= 0.24 V` `LOW` in real hardware if `KSD9700` opens or the sense wire breaks), and gated `PIN_HEATER = LOW` / `PIN_STIRRER = 0` immediately on `!safety_chain_ok` while debouncing `FAULT_SAFETY_CHAIN` over 2 scans (`400 ms`).
- Updated `thermal` in `design/machine.json` to conservative worst-case continuous warm-up dissipation (`4.7 W` at `8.0 K/W` -> `61.6 C < 85.0 C`).
- Sent `requests/009.json` (`hs_price_parts` for `"Heat Sink"`, `hs_bom_check`, `hs_buildability_gate`, `suite`, `ask_judge`).
- Next: Inspect `results/009.json`, address any `ask_judge` blocking items or polish if needed, then verify clean final `suite` before submitting.

## Turn 10
- Read `results/009.json`, `requests/009.json`, `brief.md`, `faults.md`, `acceptance.py`, and all files under `design/`.
- In `results/009.json`: `hs_bom_check` (`US$167.75 <= US$212.50`), `hs_buildability_gate` (`ok: true`), ngspice (`vout` `[4.823, 5.016] V`), thermal (`61.6 C < 85.0 C`), and all 19 firmware runs passed; `ask_judge` returned `{"error": "no judge in this run"}`.
- Found 1 `suite` failure: `salvage-first` flagged BOM line 13 (`ZEBRA-18CM-SS304-POT`, item `"304 stainless steel outer insulated vat housing..."`) as matching `enclosure` (`ups-dead-battery`) without `why_not_salvaged`.
- Audited all 35 BOM lines against `assembly.md`, `power_path.cir`, `warmer.ino`, `test_procedure.md`, `brief.md`, and `faults.md`:
  - Added `why_not_salvaged` to `ZEBRA-18CM-SS304-POT` in `design/machine.json`.
  - Increased `WJ500V-5.08-2P` 2-pin terminal blocks from `qty: 4` to `qty: 5` (`TB1` Mains, `TB2` Heater, `TB3` Stirrer, `TB4` NTC, `TB5` KSD9700) and mapped `TB1`–`TB5` plus `>= 4 mm` mains-to-LV creepage in `design/assembly.md`.
  - Updated `thermal.sustained_power_w` in `design/machine.json` from `4.7` to `4.8 W` (`62.4 C < 85.0 C`) for extra worst-case margin.
- Sent `requests/010.json` (`hs_bom_check`, `hs_buildability_gate`, `suite`).
- Next: Inspect `results/010.json` and, if `suite` passes cleanly (`ok: true`, 0 failures), submit without writing a new request.
