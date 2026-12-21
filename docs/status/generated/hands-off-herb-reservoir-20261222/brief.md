# Job: herb-reservoir-topper

Owner request: I grow herbs in water on my balcony and I am tired of topping up by hand. Please make me a small controller that keeps my 12 L reservoir between 40% and 85% full, using a little 12 V pump that draws from a bucket next to it. If the bucket runs dry, stop the pump and sound a buzzer. If a level switch sticks and the reservoir is about to overflow, stop the pump and sound the buzzer too. I want a proper small circuit board, not loose wires on a breadboard, and a printed bracket to mount the board on the 20 mm aluminium rail of the stand. It runs from a 12 V adapter. My budget is NT$2,500.

## Strategy (Salvage First)
Follow Hardware Splicer's priority order: (1) salvage/adapt parts from discarded devices where safe and economical, (2) buy standard off-the-shelf modules when cheaper than custom builds, (3) build custom PCBs/CAD only where needed. Every BOM line must cite a real `maker`, `part_number`, price (`unit_price_ntd` or `unit_usd`), and in `source` a shop URL (`https://...`), or `donor:<device>` for salvaged parts. For salvaged BOM lines (`"origin": "salvaged"`), specify `"donor"` (device ID from `data/junk_devices.json`), `"provides"` (the donor's `provides[].key`), and `"requires"` (a dict of relied-on ratings, e.g. `{"v_out": 24, "i_out_a": 10}`, mandatory for power/motion/thermal parts and checked against the worst end of the donor's expected range). Include each salvaged donor's `first_tests` IDs (e.g. `FT-...`) in `design/test_procedure.md`. A donor you choose at pickup can be narrowed with `"select": {param: [lo, hi]}` (e.g. a 220 V unit); checks then use the narrowed range and its `PICKUP-<part>-<param>` check must appear in the test procedure. If no salvaged part is used, set `salvage_rejected_because` in `design/machine.json`. Mechanical salvage must declare `salvage_interfaces` keyed by part_number, each naming `mates_with` (the BOM part that engages it); a tapped feature (e.g. nema17.face_mount_m3, Ender extrusion end bores) also names its screw thread (`"fastener": "M3"`) and a BOM line must supply those screws; see docs/SALVAGE_FIT.md. List each salvaged part on its own line, and salvage only parts the brief needs. A bought part of a kind a catalogued donor provides needs `why_not_salvaged` (the reason no donor was used). Prefer a registered name from data/donor_geometry.json: e.g. {"part_key":"aluminum_frame","interface":"extrusion2020.center_bore","mates_with":"<M5 screw line>","fastener":"M5","mate":{"diameter_mm":3,"length_mm":5,"required_clearance_mm":0.2,"insertion_travel_mm":5}}. Match part_key to the BOM provides key, select a model-specific variant, and supply the actual mate diameter (and engagement length, radial clearance and insertion travel if different from the registered defaults). On a tapped feature the gauge is only a placement pin that must clear the threads: give the registered pin's diameter (3 mm for the M5 bore above), never the screw's own; `fastener` and the screw's BOM line name the screw. For a named mounting pattern the catalogue supplies all nominal hole centres; confirm the mate has that pitch. Do not infer thread fit, precision bearing fit, or whole-assembly clearance from these axial gauges. Missing geometry or interface is a blocking HOLD.

Suggested salvage donors from `hs_junk_lookup` (showing `provides` keys & ranges):
- **hot-water-dispenser-kettle**: provides `heater_element` (heater: {"v_nom": [110, 110], "power_w": [600, 1500]}); `thermal_cutoff` (thermal_cutoff: {"v_nom": [110, 110], "temp_c": [95, 185]}); `pump` (pump: {"v_nom": [12, 110], "flow_l_min": [1.0, 6.0]})
- **phone-android-cracked**: provides `camera` (sensor: {"res_mp": [5, 16]}); `wifi_compute` (compute: {"android_sdk": [24, 34]}); `battery_cells` (battery: {"v_nom": [3.7, 3.85], "capacity_ah": [2.0, 4.5]}); `charger_5v` (charger: {"v_out": [5, 5], "i_out_a": [0.5, 2.0]}); `display` (display: {"diag_in": [4.5, 6.5]}); `speaker_mic` (audio: {})
- **server-psu-12v**: provides `psu_12v` (psu: {"v_out": [12, 12], "i_out_a": [50, 62]})
- **printer-3d-broken**: provides `aluminum_frame` (structure: {}); `psu_24v` (psu: {"v_out": [24, 24], "i_out_a": [10, 14.6]}); `stepper_linear` (motion: {"stepper_count": [4, 4], "v_nom": [12, 24], "i_phase_a": [0.8, 1.5]})

## Verifiable Requirements (checked by `acceptance.py`)
1. **Budget:** Total BOM cost <= NT$2,500 (prompt). Salvage build time (2 h per donor device stripped, 0.5 h per salvaged line first-tested) is reported.
2. **Power Path (`electrical/power_path.cir`):** ngspice simulation proving main rail stays within 11.40 V .. 12.60 V (nominal 12 V, load 12 W). Export `.measure tran vout_min MIN ...` and `.measure tran vout_max MAX ...`.
3. **Enclosure & Fit:** In `machine.json` `enclosure`: `closed_dimensions_mm` `{"w", "d", "h"}` within 1500 x 1500 x 1500 mm, `min_wall_thickness_mm` >= 1.5, `total_mass_g` <= 500. Any `*assembly*.step` must pass `step_fit` with 0 overlaps and 0 loose parts.
4. **ECAD Buildability:** Any `.kicad_pcb` / `.kicad_sch` under `design/electrical/` passes `buildability_gate` (routed copper segments, 0 DRC/ERC/unconnected, MCU/CM5 boot & BOM-to-schematic coverage).

## Deliverables under `design/`
- `design/machine.json`: `bom` (or `bom_lines`), `salvage_rejected_because` (if no salvaged line), `power_budget`, `thermal`, `enclosure`, `hinge` as applicable.
- `design/electrical/power_path.cir`: ngspice power simulation deck with `vout_min` / `vout_max` measurements.
- `design/assembly.md`: step-by-step assembly, wiring, and first power-up notes.
- `design/test_procedure.md`: first-unit bench measurements and pass thresholds.

## HS Tools Available Inside the Loop
You can call HS deterministic tools directly via `requests/NNN.json` using `{"tool": "hs_tool", "name": "...", "args": {...}}`:
`hs_prior_art_search`, `hs_junk_lookup`, `hs_what_can_i_build`, `hs_route_economics`, `hs_bom_check`, `hs_bom_pricing_audit`, `hs_price_parts`, `hs_identify_part`, `hs_salvage_fit`, `hs_salvage_spec_check`, `hs_buildability_gate`, `hs_adapter_bracket`, `hs_step_fit`, `hs_print_check`, `hs_printed_part_check`, `hs_fem_screen`, `hs_energy_budget`, `hs_battery_runtime`, `hs_circuit_acceptance`, `hs_harness_check`, `hs_component_board`, `hs_krt_route`, `hs_route_copper`, `hs_review_kicad_schematic`, `hs_plan_circuit`, `hs_check_board_parts`, `hs_check_design_brief`, `hs_lint_board_design`, `hs_trace_current`, `hs_firmware_compile`, `hs_firmware_sim`
Prefer real generated deliverables under `design/` when the brief calls for them: `hs_component_board` for KiCad schematics/PCBs, `hs_adapter_bracket` for printable brackets (`.step`/`.stl`), `hs_check_board_parts` for LCSC distributor verification, `hs_harness_check` for point-to-point wiring, and `hs_prior_art_search` before designing custom parts from scratch.

## What a second reader found in the request

A language model read the request again. HS kept a fact only when its words are in the request and its figure is in those words. Where the two readers disagree, the limit above is the patterns' and stays enforced.

**Open: the two readers do not agree. Say in `design/assembly.md` which reading the design follows.**

- `mains_v`: the patterns read nothing, the second reader 12.0 ("little 12 V pump")

**Stated in the request, with no generated check behind it yet. The design must still do these.**

- A figure it must reach, hold or stay within: reservoir capacity: 12.0 L (target) ("12 L reservoir")
- A figure it must reach, hold or stay within: minimum reservoir fill level: 40.0 % (range_low) ("between 40% and 85% full")
- A figure it must reach, hold or stay within: maximum reservoir fill level: 85.0 % (range_high) ("between 40% and 85% full")
- It must move, heat, pump, light or sound: water pump ("little 12 V pump that draws from a bucket next to it")
- It must move, heat, pump, light or sound: audible buzzer ("sound a buzzer")
- It must measure or detect: reservoir level switch ("level switch")
- When something goes wrong: stop pump and sound buzzer on dry bucket ("If the bucket runs dry, stop the pump and sound a buzzer.")
- When something goes wrong: stop pump and sound buzzer on stuck level switch / near overflow ("If a level switch sticks and the reservoir is about to overflow, stop the pump and sound the buzzer too.")

Both readers agree on: `budget_ntd`.

## What it must do, checked by running your firmware (liquid tank)

HS wrote these checks from the request: start filling at or below 40% (request), stop filling at or above 85% (request), never reach 95% (HS default; request gave no overflow limit).

Declare in `machine.json`:

- `function.liquid_tank`: `capacity_l`, `fill_lpm`, `drain_lpm`, `drain_mode` (`overflow`, `valve`, or `pump`), `low_pct`, `high_pct`, `fill_part_number` (a line of the bom), and `basis` (how you got them).
- `controller`: `catalog_id`, `fqbn`, `sketch`, and `pins` with `fill` (output), `low_switch` (input, active HIGH when at/below low), `high_switch` (input, active HIGH when at/above high), `dry_switch` (input, active HIGH when supply/tank is dry), `overflow_switch` (input, active at `function.liquid_tank.overflow_switch_pct`, a second switch between `high_pct` and the overflow limit), `alarm` (output).
- Inputs read HIGH when active. For one wired the other way (a switch to ground with a pull-up) add its name to `function.liquid_tank.active_low`, a list; HS then drives that pin as you wired it.

A level or volume the request gives must be the one you declare. HS runs your compiled firmware against `plant_models.LiquidTank`: filling from below low and stopping before overflow; starting full and staying off; draining below low and refilling; the supply running dry; the level switches stuck reading low while the tank fills. Fill rate is swept at 0.6x, 1.0x, and 1.6x declared. A fill longer than five minutes is run faster than real time, and the report says by how much. All must pass.
