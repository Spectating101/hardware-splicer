# Job: I run a small orchid greenhouse and need a portable misting and airflow unit

Owner request: I run a small orchid greenhouse and need a portable misting and airflow unit for my propagation bench. It should kick on for a few minutes every hour to keep cuttings damp without rotting the roots. Power must come from our 12 V DC battery rail, drawing no more than 2.5 A at 30 W, and it has to run for 6 hours straight. Please keep the whole housing under 400 by 300 by 250 mm and lighter than 2,500 g so my staff can move it easily. Our greenhouse hits 38 C in summer. My budget is NT$3,500. I already have a spare aquarium pump and two server fans in the back shed if those help.

## Strategy (Salvage First)
Follow Hardware Splicer's priority order: (1) salvage/adapt parts from discarded devices where safe and economical, (2) buy standard off-the-shelf modules when cheaper than custom builds, (3) build custom PCBs/CAD only where needed. Every BOM line must cite a real `maker`, `part_number`, price (`unit_price_ntd` or `unit_usd`), and in `source` a shop URL (`https://...`), or `donor:<device>` for salvaged parts. For salvaged BOM lines (`"origin": "salvaged"`), specify `"donor"` (device ID from `data/junk_devices.json`), `"provides"` (the donor's `provides[].key`), and `"requires"` (a dict of relied-on ratings, e.g. `{"v_out": 24, "i_out_a": 10}`, mandatory for power/motion/thermal parts and checked against the worst end of the donor's expected range). Include each salvaged donor's `first_tests` IDs (e.g. `FT-...`) in `design/test_procedure.md`. A donor you choose at pickup can be narrowed with `"select": {param: [lo, hi]}` (e.g. a 220 V unit); checks then use the narrowed range and its `PICKUP-<part>-<param>` check must appear in the test procedure. If no salvaged part is used, set `salvage_rejected_because` in `design/machine.json`. Mechanical salvage must declare `salvage_interfaces` keyed by part_number, each naming `mates_with` (the BOM part that engages it); a tapped feature (e.g. nema17.face_mount_m3, Ender extrusion end bores) also names its screw thread (`"fastener": "M3"`) and a BOM line must supply those screws; see docs/SALVAGE_FIT.md. List each salvaged part on its own line, and salvage only parts the brief needs. A bought part of a kind a catalogued donor provides needs `why_not_salvaged` (the reason no donor was used). Prefer a registered name from data/donor_geometry.json: e.g. {"part_key":"aluminum_frame","interface":"extrusion2020.center_bore","mates_with":"<M5 screw line>","fastener":"M5","mate":{"diameter_mm":3,"length_mm":5,"required_clearance_mm":0.2,"insertion_travel_mm":5}}. Match part_key to the BOM provides key, select a model-specific variant, and supply the actual mate diameter (and engagement length, radial clearance and insertion travel if different from the registered defaults). For a named mounting pattern the catalogue supplies all nominal hole centres; confirm the mate has that pitch. Do not infer thread fit, precision bearing fit, or whole-assembly clearance from these axial gauges. Missing geometry or interface is a blocking HOLD.

Suggested salvage donors from `hs_junk_lookup` (showing `provides` keys & ranges):
- **laptop-battery-pack**: provides `battery_cells` (battery: {"v_nom": [3.6, 3.7], "cell_count": [4, 9], "capacity_ah": [1.5, 2.6]})
- **server-psu-12v**: provides `psu_12v` (psu: {"v_out": [12, 12], "i_out_a": [50, 62]})
- **printer-3d-broken**: provides `aluminum_frame` (structure: {}); `psu_24v` (psu: {"v_out": [24, 24], "i_out_a": [10, 14.6]}); `stepper_linear` (motion: {"stepper_count": [4, 4], "v_nom": [12, 24], "i_phase_a": [0.8, 1.5]})
- **robot-vacuum-mop-crl200s**: provides `lidar_2d` (sensor: {"v_nom": [5, 5]}); `drive_motors_encoded` (motor: {"v_nom": [14.8, 14.8]}); `battery_pack` (battery: {"v_nom": [14.8, 14.8], "capacity_ah": [3.2, 3.2]}); `pump` (pump: {"v_nom": [5, 14.8]}); `suction_fan` (fan: {"v_nom": [14.8, 14.8]}); `bump_cliff_sensors` (sensor: {})

## Verifiable Requirements (checked by `acceptance.py`)
1. **Budget:** Total BOM cost <= NT$3,500 (prompt). Salvage build time (2 h per donor device stripped, 0.5 h per salvaged line first-tested) is reported.
2. **Power limit:** `power_budget.sustained_load_w` in `machine.json`, above 0 and at most 30 W (the client's limit); `peak_load_w`, if given, also within it.
3. **Power Path (`electrical/power_path.cir`):** ngspice simulation proving main rail stays within 11.40 V .. 12.60 V (nominal 12 V, load 30 W). Export `.measure tran vout_min MIN ...` and `.measure tran vout_max MAX ...`.
4. **Battery Runtime:** `power_budget` in `machine.json` gives runtime >= 6 h (`usable_energy_wh * boost_efficiency / sustained_load_w`).
5. **Thermal:** At 38 C ambient, `ambient_c + sustained_power_w * effective_r_th_ja_k_per_w` < 85 C.
6. **Enclosure & Fit:** In `machine.json` `enclosure`: `closed_dimensions_mm` `{"w", "d", "h"}` within 400 x 300 x 250 mm, `min_wall_thickness_mm` >= 1.5, `total_mass_g` <= 2500. Any `*assembly*.step` must pass `step_fit` with 0 overlaps and 0 loose parts.

## Deliverables under `design/`
- `design/machine.json`: `bom` (or `bom_lines`), `salvage_rejected_because` (if no salvaged line), `power_budget`, `thermal`, `enclosure`, `hinge` as applicable.
- `design/electrical/power_path.cir`: ngspice power simulation deck with `vout_min` / `vout_max` measurements.
- `design/assembly.md`: step-by-step assembly, wiring, and first power-up notes.
- `design/test_procedure.md`: first-unit bench measurements and pass thresholds.

## HS Tools Available Inside the Loop
You can call HS deterministic tools directly via `requests/NNN.json` using `{"tool": "hs_tool", "name": "...", "args": {...}}`:
`hs_junk_lookup`, `hs_bom_check`, `hs_price_parts`, `hs_identify_part`, `hs_buildability_gate`, `hs_step_fit`, `hs_energy_budget`
