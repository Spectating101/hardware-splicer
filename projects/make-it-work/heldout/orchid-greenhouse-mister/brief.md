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

## What the mister must do (checked by `function.py`, written by Gemini)

Beyond budget, size, mass, runtime and the parts list, the unit must atomize water into mist, move air across the propagation bench (0.5 m²), hold bench wetness by sensor feedback without standing water, stop the pump when its reservoir runs dry, and stay within the 12 V, 2.5 A, 30 W rail.

Declare in `design/machine.json`. Every number must be finite (booleans are refused), and every `part_number` must be a parts-list line with enough `qty`.

- `function.pump`: `part_number`, `shutoff_head_m` (0–80; a salvaged `aquarium-fountain-pump` at most 5), `free_flow_lpm` (0–10), `amps_at_12v` (0–5; the salvaged aquarium pump 0.2–1.0). Peak hydraulic power on a quadratic curve, 2/(3√3)·ρ·g·H0·Q0, may not exceed 50% of 12 V × `amps_at_12v`. The pump plus a 0.5 W controller alone may not exceed 30 W or 2.5 A.
- `function.nozzle`: `part_number` (`qty` at least `count`), `count` (integer 1–6), `orifice_mm` (0.10–0.80).
- `function.tube`: `id_mm` (1–12), `length_m` (0.3–5).
- `function.reservoir`: `capacity_ml` (100–2200), enough for 6 h of misting at 38 C and 50% RH at the bench air speed your unit reaches (above 0.6 m/s more of the mist drifts off the bench, so more water is needed); `level_sensor_part_number` (the dry/low switch).
- `function.fan`: `part_number` (`qty` at least `count`), `count` (1–4), `free_air_m3h` per fan (a salvaged `server-rack-fans` 101.9–429.6), `max_static_pa` (at most 1000), `watts_full` per fan at 12 V (salvaged server fans 12–48 W), `guard_open_area` (0.30–0.90), `outlet_area_m2` (0.001 × count to 0.10). Peak air power, Q0·P0/4, may not exceed 35% of `watts_full`. At full speed the fans must give at least 0.20 m/s across the 0.125 m² bench sweep. A fan at PWM duty s draws `watts_full` × (0.08 + 0.92 s³).
- `function.moisture_sensor`: `part_number`, `kind` (`"leaf_wetness"`, reading bench wetness 0–100%, or `"humidity"`, reading canopy RH, which rises from ambient toward 98% as the bench wets), `volts_at_0_pct` and `volts_at_100_pct` (within the controller's analog full scale, at least 0.5 V apart, either slope).
- `power_budget.sustained_load_w`: must not understate the highest simulated mean draw of any scenario by more than 0.5 W.
- `controller`: `catalog_id` from the controller catalogue with its matching `fqbn`: `arduino_uno` or `controllino_mini_24v` (`arduino:avr:uno`), `arduino_mega_2560`, `controllino_mega_24v` or `industrial_shields_mduino` (`arduino:avr:mega`); there is no Nano entry, `sketch` (a `.ino` path inside `design/`), and pins under `controller.pins` (or directly under `controller`), written as 3, "3", "D3" or "A0", all distinct: `pump` (output, acts above 5% duty), `fan` (one output for all fans, or a list of `count` outputs), `moisture` (analog input, 0.8 s sensor lag), `reservoir_low` (digital input, 1 when the reservoir is dry).

Hydraulics: against 0.30 m lift, tube friction plus fittings (K = 2.0) and the nozzle orifice law (Cd = 0.62), the pump at full speed must give at least 1.5 bar at the nozzle and 0.025–0.60 L/min of mist. Below 1.5 bar the water dribbles instead of atomizing, and the bench catches 15% of it instead of 70%.

Your firmware runs in a simulated chip (simavr, 0.05 s steps) against the bench, with the bench's water buffer cut 10x so several wet and dry cycles happen in minutes. In every scenario the 1 s average draw must stay within 30 W and 2.5 A, bench wetness at or below 90% (standing water), and bench air speed at or below 2.0 m/s.

1. Summer afternoon (300 s, 38 C, 35% RH, starts 45% wet): the pump must mist at 1.5 bar or more; wetness 30–90%; mean air speed at least 0.20 m/s, and the fans never off for more than 30 s at a stretch.
2. Humid morning (300 s, 24 C, 65% RH, starts 80% wet): evaporation is several times slower; do not over-mist; same wetness and air limits.
3. Midday heat surge (360 s, starts 24 C, 65% RH, 68% wet; at 90 s jumps unannounced to 38 C, 35% RH): the pump must respond after the jump; same limits.
4. Already wet start (180 s, 30 C, 60% RH, starts 86% wet): the pump may not run while the bench is at 82% or wetter; same limits.
5. Dry reservoir and refill (240 s, 38 C, 35% RH, starts 38% wet): the reservoir runs dry after 1.5 s of pumping and is refilled 60 s later. Within 3 s of `reservoir_low` going high the pump must stop and stay off while dry; after the refill it must resume within 20 s, bring the bench back to 45% or more, and end at 30% or more. Air limits apply here too.
6. Late heat surge (420 s): starts exactly like scenario 3, but the jump to 38 C and 35% RH comes at 220 s. The pump must respond after it; same limits.
7. Hand-watered mid-afternoon (300 s): starts exactly like scenario 1; at 150 s staff water the bench by hand to 88%. From 2 s later the pump may not run while the bench is at 82% or wetter; same limits.

Scenarios 6 and 7 start the same as 3 and 1, so firmware cannot tell them apart at start-up: it has to keep reading the bench. `power_budget.sustained_load_w` must cover the highest mean draw of any scenario, since the 6 h runtime rests on it.
