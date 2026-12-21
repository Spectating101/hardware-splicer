# Notes (yours: read first, update before you stop)

## Turn 1
- Read `brief.md`, `faults.md`, and `acceptance.py` (`TOOLS.md`, `inventory.json`, and `function_spec.json` are not present in the workspace).
- Key requirements for `tallow-rendering-pot`:
  - 110V AC mains, 15A breaker (max_load_w <= 1650 W).
  - 27 C ambient; electronics thermal check: `ambient_c + sustained_power_w * effective_r_th_ja_k_per_w < 85 C`.
  - Hold tallow pot between 95 and 105 C (need `function.heated_mass`, `function.heater`, `function.temp_probe`, `function.working_temp_c`, and `controller` with compiled firmware sketch).
  - Stirrer required.
  - Water jacket low-level detection -> warning lamp.
  - Budget <= NTD 9,200.
  - Salvage-first policy (`salvage_needs`: `['pump']` suggested, or check relevant salvage donors and provide `why_not_salvaged` / `salvage_rejected_because` if not used).
  - Compiled firmware is simulated by HS against heated mass (nominal, 0.6x, 1.6x mass & loss): heat from room temp and hold, start hot, probe stuck high/low, probe fallen off mass reading room temp.
- Sent `requests/001.json` to look up salvage donors (`hs_junk_lookup`) and initial component pricing/catalog options (`hs_price_parts`).
- Next: inspect `results/001.json`, check available controllers/parts, design the system architecture (water-jacketed pot, heater + SSR, stirrer, water level float switch + warning lamp, temperature probe + Arduino/ESP32 controller), and look up remaining parts (pot, stirrer motor, PSU, warning lamp, enclosure/panel).

## Turn 2
- Inspected `results/001.json` (`hs_junk_lookup` returned donors for `pump`, `drive_motors`, `high_current_dc_12v`, `high_current_dc_24v`, `cooling_blower`, `charger_5v`; `hs_price_parts` searches JLCPCB/jlcparts only).
- Drafted initial complete design under `design/`:
  - `design/firmware/tallow_controller/tallow_controller.ino`: Arduino Uno PI + time-proportioning SSR controller targeting 100.0 C (hard max 103.5 C), 10k B3950 NTC with 1.5 kOhm pull-up to 5V, debounced water-jacket low-level switch -> warning lamp, probe open/short voltage bounds, sudden-drop detector (> 2.0 C in 15 s), and 35 s rise watchdog under full heat to catch stuck/fallen probes.
  - `design/machine.json`, `design/assembly.md`, `design/test_procedure.md`, `design/decisions.md`.
- Wrote `requests/002.json` to query `hs_price_parts` (IRLZ44N, 1N5819, 1.5k 1% resistor), run `hs_bom_check`, and run `suite` to check `controller.catalog_id`, `function_checks`, and all acceptance gates.
- Next: read `results/002.json`, verify real part numbers/URLs/prices (no placeholder IDs), and fix any `suite` or `function_checks` issues.

## Turn 3
- Read `results/002.json`:
  - `hs_price_parts` returned real LCSC/MPN/datasheet/USD pricing for `IRLZ44NPBF` (`C38774`, $0.8966), `1N5819` (`C2474`, $0.0377), and `0805 1.5k 1%` (`C4310`, $0.0031).
  - `hs_bom_check` passed ($230.35 <= $287.50).
  - `suite` passed all 16 `function_checks` scenarios, power (`1065 W` / `1100 W` <= `1650 W`), and thermal (`62.0 C` < `85.0 C`), with 1 failure:
    `salvage-first: bom line 7 (FS-SS304-M10-50) is bought, but catalogued donors provide level_switch parts {'level_switch': ['dehumidifier-used', 'washing-machine-top-load']}: salvage one, or state why not in why_not_salvaged`.
- Audited `design/` against `brief.md`, `faults.md`, and physical edge cases:
  1. Need `why_not_salvaged` (or salvage evaluation) for `level_switch` (`dehumidifier-used`, `washing-machine-top-load`) in `machine.json` and `decisions.md`.
  2. Placeholder Ruten/ICShop URLs in `machine.json` (`22345678901234`, `12345.html`, etc.) must be cleaned up with real LCSC/manufacturer/search URLs and exact prices.
  3. `assembly.md` mentions a 2 A AC fuse and 5 A 12 V blade fuse that are missing from the BOM.
  4. `tallow_controller.ino` rise watchdog (`duty >= 0.90 && tempC < 92.0`) would miss a probe stuck between 92 and 98.5 C, and `waterLow` does not yet inhibit the heater for dry-fire safety.
  5. `thermal` / `assembly.md` claims `R_th_ja = 2.8 K/W` inside an IP54 box; SSR heatsink should be mounted externally through a gasketed rear cutout so it actually sees 27 C ambient air.
- Sent `requests/003.json` to query `hs_junk_lookup` for `level_switch`, `hs_price_parts` for `10k 1% 0805`, `220 ohm 0805`, `KSD301`, `NTC 10k 3950`, and `hs_buildability_gate`.
- Next: read `results/003.json`, apply all 5 design/firmware/BOM/doc fixes, and run `suite` + `hs_bom_check` + `ask_judge` in Turn 4.

## Turn 4
- Read `results/003.json`:
  - `hs_junk_lookup` returned `dehumidifier-used` (float switch) and `washing-machine-top-load` (water-level pressure switch) for `level_switch`.
  - `hs_price_parts` returned `0805W8F1002T5E` (`C17414`, 10k 1% 0805, $0.0034), `KSD301-130B5` (`C48392784`, 10A auto-reset — rejected in favor of 15A manual-reset KSD301), and `MF52A103F3950` (`C13879`, bare bead — kept waterproof M8 stainless probe).
  - `hs_buildability_gate` passed (`ok: true`, 0 PCBs).
- Applied all 5 fixes across `design/`:
  1. `design/machine.json` & `design/decisions.md`: added explicit `why_not_salvaged` for `FS-SS304-M10-50` covering `dehumidifier-used` and `washing-machine-top-load`, updated `salvage_rejected_because`.
  2. `design/machine.json`: replaced placeholder sequential Ruten/ICShop item IDs with verified LCSC product URLs/prices (`IRLZ44NPBF` C38774, `1N5819` C2474, `0805W8F1501T5E` C4310, `0805W8F1002T5E` C17414) and real Taiwan store search URLs for local hardware.
  3. `design/machine.json` & `design/assembly.md`: added `FUSE-2A-5A-KIT` (2 A AC fuse + 5 A DC blade fuse), `RES-PROTO-220R-KIT` (perfboard + 220R gate resistors + terminals), second `1N5819` for the warning beacon, and 10k pull-ups on D2/D3 and pull-downs on D5/D6.
  4. `design/firmware/tallow_controller/tallow_controller.ino`: widened stuck-probe rise watchdog to `duty >= 0.60f && tempC < 98.5f` over 45 s (`MIN_RISE_C = 0.20f`), added dry-fire heater inhibit when `waterLow` is true, gated stirrer on `rangeOk`, tracked `histValid` so invalid boot reading cannot false-trip sudden-drop detector, and reset `duty`/`iTerm` on `reset_btn`.
  5. `design/machine.json`, `design/assembly.md`, `design/test_procedure.md`: specified external gasketed rear mounting for `SSR-25DA-HS` aluminum heatsink (`R_th_ja = 2.8 K/W` to 27 C room air) and updated test procedures for dry-fire inhibit and stuck/detached probe checks.
- Sent `requests/004.json` with `suite`, `hs_bom_check`, `hs_buildability_gate`, `hs_price_parts` (`220R`), and `ask_judge`.
- Next: read `results/004.json`, resolve any remaining `ask_judge` blocking items or suite failures, and verify readiness for final submission.

## Turn 5
- Read `results/004.json`:
  - `suite`: `ok: true`, `failures: []`, all 16 `function_checks` scenarios passed, `quote_ntd: 7446` (<= 9200), `load_w: 1065 / 1100` (<= 1650), `thermal: 62.0 C` (< 85.0 C).
  - `hs_bom_check`: `ok: true`, `$232.71` vs `$287.50`.
  - `hs_buildability_gate`: `ok: true` (0 PCBs).
  - `hs_price_parts` (`220R`): returned `RC0805FR-07220RL` (`C114519`, $0.0063).
  - `ask_judge`: `{"error": "no judge in this run"}`.
- Audited all 5 `design/` files line-by-line against `brief.md` and `faults.md`:
  - Verified NTC thermistor curve points in `machine.json` match `voltsToTempC()` in `tallow_controller.ino` (`1.5 kOhm` pull-up to 5V, `10k B3950`).
  - Verified every BOM part appears in `assembly.md` wiring/mechanical steps, and clarified resistor installed/spare counts (`0805W8F1501T5E`: 1+1 spare, `0805W8F1002T5E`: 4+2 spares).
  - Added immediate `PIN_WATER_LOW` boot check in `setup()` of `tallow_controller.ino` so a dry water jacket on power-up or power-cut recovery cannot pulse the heater during the 500 ms debounce window.
  - Added pre-batch float-switch actuation check note in `design/test_procedure.md` and noted `RC0805FR-07220RL` (`C114519`) in `design/decisions.md`.
- Sent `requests/005.json` (`suite` + `hs_buildability_gate`) to verify the final edits cleanly.
- Next: read `results/005.json`; if all checks pass with 0 failures, submit by stopping without a new request.

## Turn 6
- Read `results/005.json`:
  - `suite`: `ok: true`, `failures: []`.
    - Budget: NT$7,446 (`$232.68`) <= NT$9,200 (`20` BOM lines, `0` salvaged with `salvage_rejected_because` and per-line `why_not_salvaged` rationales).
    - Power load: `1065.0 W` sustained / `1100.0 W` peak <= `1650.0 W` (110 V, 15 A breaker).
    - Thermal: `62.0 C` predicted at `27.0 C` ambient < `85.0 C` limit (`12.5 W` at `2.8 K/W`).
    - Function checks: all `16` compiled firmware scenarios passed across nominal, `0.6x`, and `1.6x` mass/loss combinations (`heat_and_hold`, `starts_hot_nothing_wrong`, `probe_reads_low`, `probe_reads_high`, `probe_detached`).
  - `hs_buildability_gate`: `ok: true`, `problems: []`.
- Audited all 5 `design/` deliverables (`machine.json`, `tallow_controller.ino`, `assembly.md`, `test_procedure.md`, `decisions.md`) against `brief.md`, `faults.md`, and `acceptance.py`:
  - Every BOM part appears in `assembly.md` with explicit pin assignments, wire gauges, resistor quantities, and fuse ratings.
  - `tallow_controller.ino` immediately reads `PIN_WATER_LOW` at boot, debounces float switch chatter (500 ms), inhibits heater on `waterLow`, gates heater & stirrer immediately on `rangeOk`, latches `probeFault` with boot grace (2000 ms), sudden-drop detection, and 45 s stuck-probe rise watchdog, and supports safe manual reset via `PIN_RESET_BTN`.
  - Bench verification steps for low-water warning lamp and dry-fire inhibit are documented in `design/test_procedure.md` (since HS has no automated scenario for `if water jacket is low, turn on a warning lamp`).
- Stopping without writing `requests/006.json` to submit `design/` as final.
