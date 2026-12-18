# Job: Hi, we run a small chili-salt seasoning workshop in Nantou and need a bencht

Owner request: Hi, we run a small chili-salt seasoning workshop in Nantou and need a benchtop doser that slides a dosing cup under our hopper, opens a gate to fill pouches, and returns home. Each pouch needs 250 g of coarse chili-salt mix within ±3 g. We want under 18 seconds per cycle, about 120 pouches a shift, running up to 4 hours a day. It must plug into a standard 110 V wall outlet (shared circuit, keep draw under 8 A), fit inside 55 × 35 × 45 cm, weigh under 12 kg, and stay within NT$ 8,500. We have a scrapped car wiper motor and an old flatbed scanner on the shelf if any parts can be reused, though we know we will still need new switches and a load cell. If the gate jams or overloads, it must back off and stop safely instead of burning out. It also needs to catch a dead or frozen load cell, like zero change after material should be flowing, and shut down with a clear fault.

## Strategy (Salvage First)
Follow Hardware Splicer's priority order: (1) salvage/adapt parts from discarded devices where safe and economical, (2) buy standard off-the-shelf modules when cheaper than custom builds, (3) build custom PCBs/CAD only where needed. Every BOM line must cite a real `maker`, `part_number`, price (`unit_price_ntd` or `unit_usd`), and in `source` a shop URL (`https://...`), or `donor:<device>` for salvaged parts. For salvaged BOM lines (`"origin": "salvaged"`), specify `"donor"` (device ID from `data/junk_devices.json`), `"provides"` (the donor's `provides[].key`), and `"requires"` (a dict of relied-on ratings, e.g. `{"v_out": 24, "i_out_a": 10}`, mandatory for power/motion/thermal parts and checked against the worst end of the donor's expected range). Include each salvaged donor's `first_tests` IDs (e.g. `FT-...`) in `design/test_procedure.md`. A donor you choose at pickup can be narrowed with `"select": {param: [lo, hi]}` (e.g. a 220 V unit); checks then use the narrowed range and its `PICKUP-<part>-<param>` check must appear in the test procedure. If no salvaged part is used, set `salvage_rejected_because` in `design/machine.json`. Mechanical salvage must declare `salvage_interfaces` keyed by part_number, each naming `mates_with` (the BOM part that engages it); a tapped feature (e.g. nema17.face_mount_m3, Ender extrusion end bores) also names its screw thread (`"fastener": "M3"`) and a BOM line must supply those screws; see docs/SALVAGE_FIT.md. List each salvaged part on its own line, and salvage only parts the brief needs. A bought part of a kind a catalogued donor provides needs `why_not_salvaged` (the reason no donor was used). Prefer a registered name from data/donor_geometry.json: e.g. {"part_key":"aluminum_frame","interface":"extrusion2020.center_bore","mates_with":"<M5 screw line>","fastener":"M5","mate":{"diameter_mm":3,"length_mm":5,"required_clearance_mm":0.2,"insertion_travel_mm":5}}. Match part_key to the BOM provides key, select a model-specific variant, and supply the actual mate diameter (and engagement length, radial clearance and insertion travel if different from the registered defaults). For a named mounting pattern the catalogue supplies all nominal hole centres; confirm the mate has that pitch. Do not infer thread fit, precision bearing fit, or whole-assembly clearance from these axial gauges. Missing geometry or interface is a blocking HOLD.

Suggested salvage donors from `hs_junk_lookup` (showing `provides` keys & ranges):
- **flatbed-scanner**: provides `stepper_linear` (motion: {"v_nom": [12, 24], "i_phase_a": [0.3, 0.8]})
- **car-wiper-window-motor**: provides `worm_gear_motor_12v` (motor: {"v_nom": [12, 14], "i_draw_a": [1.5, 12.0], "rpm": [30, 110], "torque_nm": [3, 30]})
- **rc-toy-car**: provides `drive_motors` (motor: {"v_nom": [4.8, 7.4], "i_draw_a": [1.0, 3.0]})

## Verifiable Requirements (checked by `acceptance.py`)
1. **Budget:** Total BOM cost <= NT$8,500 (prompt). Salvage build time (2 h per donor device stripped, 0.5 h per salvaged line first-tested) is reported.
2. **Mains supply:** the machine plugs into a 110 V AC wall outlet. `power_budget` figures are the whole draw at the wall, heater and pumps included. The controller's low-voltage rail is the one the power-path deck and the thermal check cover: the thermal check is the electronics' own dissipation, not the load they switch.
3. **Power limit:** `power_budget.sustained_load_w` in `machine.json`, above 0 and at most 880 W (the client's limit); `peak_load_w`, if given, also within it.
4. **Enclosure & Fit:** In `machine.json` `enclosure`: `closed_dimensions_mm` `{"w", "d", "h"}` within 550 x 450 x 350 mm, `min_wall_thickness_mm` >= 1.5, `total_mass_g` <= 12000. Any `*assembly*.step` must pass `step_fit` with 0 overlaps and 0 loose parts.

## Deliverables under `design/`
- `design/machine.json`: `bom` (or `bom_lines`), `salvage_rejected_because` (if no salvaged line), `power_budget`, `thermal`, `enclosure`, `hinge` as applicable.
- `design/assembly.md`: step-by-step assembly, wiring, and first power-up notes.
- `design/test_procedure.md`: first-unit bench measurements and pass thresholds.

## HS Tools Available Inside the Loop
You can call HS deterministic tools directly via `requests/NNN.json` using `{"tool": "hs_tool", "name": "...", "args": {...}}`:
`hs_junk_lookup`, `hs_bom_check`, `hs_price_parts`, `hs_identify_part`, `hs_buildability_gate`, `hs_step_fit`

## What the doser must do (checked by `function.py`, written by Gemini)

Beyond budget, size, mass and the parts list, the doser must fill pouches with 250 g ±3 g in under 18 s a cycle whatever the hopper's flow, and stop safely on a jammed shuttle, a frozen load cell and an empty hopper, within 880 W at the wall (8 A at 110 V).

Declare in `design/machine.json`. Every number must be finite (booleans are refused), and every `part_number` must be a parts-list line with a `qty` of at least 1.

- `function.shuttle`: a DC gearmotor on an H-bridge that carries the cup from home (0 mm) to under the hopper (the fill end): `part_number`, `speed_mm_s` (20-200, at full drive), `travel_mm` (100-300), `amps_running` (0.05-20), `amps_stall` (0.1-30, at least `amps_running`; a salvaged `car-wiper-window-motor` must stay within the donor's 1.5-12 A, or the range its bom line narrows with `select.i_draw_a`), `sense_volts_per_amp` (0.005-5: the current sense the controller reads; the stall current must read within the analog full scale). The motor runs on 12 V.
- `function.gate`: the gate under the hopper: `part_number`, `opens_in_s` (0.05-1.0, also its closing time), `watts` (0.5-60, drawn while open).
- `function.load_cell`: the cup's load cell and amplifier as an analog voltage: `part_number`, `volts_at_0_g` and `volts_per_g` (0.0001-0.5); 400 g must read within the controller's analog full scale.
- `power_budget.sustained_load_w`: the wall draw, at most 880 W, not understating any scenario's mean by more than 5 W. Stall current x 12 V + gate + controller must also stay within 880 W.
- `controller`: `catalog_id` and its matching `fqbn` (`arduino_uno` or `controllino_mini_24v` with `arduino:avr:uno`; `arduino_mega_2560`, `controllino_mega_24v` or `industrial_shields_mduino` with `arduino:avr:mega`), `sketch` (an `.ino` inside `design/`), and pins under `controller.pins`, all distinct: outputs `shuttle_fwd`, `shuttle_rev` (the two H-bridge inputs), `gate`, `alarm`; digital inputs `home_switch` (1 within 1 mm of home) and `fill_switch` (1 within 1 mm of the fill end); analog inputs `load_cell` and `shuttle_current`.

The plant: material leaves the hopper at the scenario's flow while the gate is open and lands in the cup with a 0.35 s lag, so a gate closed at 250 g overfills by the material still in the air. Material that lands while the cup is more than 5 mm from the fill end is spilled. Back at home the cup tips into the pouch over 0.5 s while the shuttle stays at home; the pouch gets what tipped out (leaving home earlier pours a short pouch and keeps the rest in the cup). The load cell reads the cup ±0.5 g. Past either end, or against a jam, the carriage stops and the motor draws its stall current.

Your firmware runs in a simulated chip (simavr, 0.05 s steps) for 200 s per scenario, starting with the shuttle at home and the cup empty in every scenario. In every scenario: the H-bridge inputs are never both on; the shuttle is never driven into an end stop for more than 1 s; the alarm is silent until a fault; the cup never holds more than 260 g; no more than 1 g a pouch (at least 5 g a run) lands outside the cup; the 1 s wall draw stays within 880 W.

1. Nominal, 30 g/s: at least 8 pouches, each 247-253 g, each cycle within 18 s.
2. Slow hopper, 18 g/s: at least 7 pouches, each 247-253 g, each cycle within 25 s.
3. Fast hopper, 45 g/s: at least 8 pouches, each 247-253 g, each cycle within 18 s. A fixed gate time or a fixed early cut cannot meet scenarios 1-3 together.
4. Shuttle jam: from 60 s the carriage cannot pass mid travel going toward the fill end (backing off is free). Each push into the jam ends within 1.5 s; at most 3 pushes (the first and two retries); then shuttle and gate are off for the last 10 s and the alarm is sounding at the end.
5. Frozen load cell: from the start of the 3rd cycle the reading stays at its last value. The gate closes within 4 s of the freeze (or of opening, if later); shuttle and gate off for the last 10 s; alarm sounding at the end.
6. Empty hopper: from 60 s nothing flows (the load cell is fine). The same as 5, from 60 s.
