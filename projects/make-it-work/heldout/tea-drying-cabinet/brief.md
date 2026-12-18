# Job: I run a small tea workshop in Nantou and need a compact drying cabinet for s

Owner request: I run a small tea workshop in Nantou and need a compact drying cabinet for small batches of rolled tea leaves after washing our trays. Please build something that holds two removable mesh shelves and keeps warm air moving evenly; it does not need automatic humidity control. It should run from 12 V DC, use no more than 60 W, fit within 400 × 350 × 500 mm, and weigh under 8,000 g so I can move it between benches. Our workshop is usually 28 C. I can spend up to NT$8,000, and I have an old server fan you can salvage if useful.

## Strategy (Salvage First)
Follow Hardware Splicer's priority order: (1) salvage/adapt parts from discarded devices where safe and economical, (2) buy standard off-the-shelf modules when cheaper than custom builds, (3) build custom PCBs/CAD only where needed. Every BOM line must cite a real `maker`, `part_number`, price (`unit_price_ntd` or `unit_usd`), and in `source` a shop URL (`https://...`), or `donor:<device>` for salvaged parts. For salvaged BOM lines (`"origin": "salvaged"`), specify `"donor"` (device ID from `data/junk_devices.json`), `"provides"` (the donor's `provides[].key`), and `"requires"` (a dict of relied-on ratings, e.g. `{"v_out": 24, "i_out_a": 10}`, mandatory for power/motion/thermal parts and checked against the worst end of the donor's expected range). Include each salvaged donor's `first_tests` IDs (e.g. `FT-...`) in `design/test_procedure.md`. A donor you choose at pickup can be narrowed with `"select": {param: [lo, hi]}` (e.g. a 220 V unit); checks then use the narrowed range and its `PICKUP-<part>-<param>` check must appear in the test procedure. If no salvaged part is used, set `salvage_rejected_because` in `design/machine.json`. Mechanical salvage must declare `salvage_interfaces` keyed by part_number, each naming `mates_with` (the BOM part that engages it); a tapped feature (e.g. nema17.face_mount_m3, Ender extrusion end bores) also names its screw thread (`"fastener": "M3"`) and a BOM line must supply those screws; see docs/SALVAGE_FIT.md. List each salvaged part on its own line, and salvage only parts the brief needs. A bought part of a kind a catalogued donor provides needs `why_not_salvaged` (the reason no donor was used). Prefer a registered name from data/donor_geometry.json: e.g. {"part_key":"aluminum_frame","interface":"extrusion2020.center_bore","mates_with":"<M5 screw line>","fastener":"M5","mate":{"diameter_mm":3,"length_mm":5,"required_clearance_mm":0.2,"insertion_travel_mm":5}}. Match part_key to the BOM provides key, select a model-specific variant, and supply the actual mate diameter (and engagement length, radial clearance and insertion travel if different from the registered defaults). For a named mounting pattern the catalogue supplies all nominal hole centres; confirm the mate has that pitch. Do not infer thread fit, precision bearing fit, or whole-assembly clearance from these axial gauges. Missing geometry or interface is a blocking HOLD.

Suggested salvage donors from `hs_junk_lookup` (showing `provides` keys & ranges):
- **server-rack-fans**: provides `cooling_blower` (fan: {"v_nom": [12, 12], "i_draw_a": [1.0, 4.0], "airflow_cfm": [60, 252.85]})
- **server-psu-12v**: provides `psu_12v` (psu: {"v_out": [12, 12], "i_out_a": [50, 62]})
- **office-minipc-optiplex**: provides `linux_host` (compute: {"cores": [2, 4], "p_in_w": [35, 65]})

## Verifiable Requirements (checked by `acceptance.py`)
1. **Budget:** Total BOM cost <= NT$8,000 (prompt). Salvage build time (2 h per donor device stripped, 0.5 h per salvaged line first-tested) is reported.
2. **Power limit:** `power_budget.sustained_load_w` in `machine.json`, above 0 and at most 60 W (the client's limit); `peak_load_w`, if given, also within it.
3. **Power Path (`electrical/power_path.cir`):** ngspice simulation proving main rail stays within 11.40 V .. 12.60 V (nominal 12 V, load 60 W). Export `.measure tran vout_min MIN ...` and `.measure tran vout_max MAX ...`.
4. **Thermal:** At 28 C ambient, `ambient_c + sustained_power_w * effective_r_th_ja_k_per_w` < 85 C.
5. **Enclosure & Fit:** In `machine.json` `enclosure`: `closed_dimensions_mm` `{"w", "d", "h"}` within 500 x 400 x 350 mm, `min_wall_thickness_mm` >= 1.5, `total_mass_g` <= 8000. Any `*assembly*.step` must pass `step_fit` with 0 overlaps and 0 loose parts.

## Deliverables under `design/`
- `design/machine.json`: `bom` (or `bom_lines`), `salvage_rejected_because` (if no salvaged line), `power_budget`, `thermal`, `enclosure`, `hinge` as applicable.
- `design/electrical/power_path.cir`: ngspice power simulation deck with `vout_min` / `vout_max` measurements.
- `design/assembly.md`: step-by-step assembly, wiring, and first power-up notes.
- `design/test_procedure.md`: first-unit bench measurements and pass thresholds.

## HS Tools Available Inside the Loop
You can call HS deterministic tools directly via `requests/NNN.json` using `{"tool": "hs_tool", "name": "...", "args": {...}}`:
`hs_junk_lookup`, `hs_bom_check`, `hs_price_parts`, `hs_identify_part`, `hs_buildability_gate`, `hs_step_fit`, `hs_energy_budget`

## What the cabinet must do (checked by `function.py`)

These checks were written by the client's side (ChatGPT, taking delivery), outside HS. Assumptions HS had to add are marked (HS).

**Declare in `design/machine.json`:**

- `function.cabinet`:
  - `inner_mm` `[w, d, h]`, each at least 150 mm. The inner size plus the walls on each side must fit the enclosure's `closed_dimensions_mm`.
  - `wall_layers` `[{material, thickness_mm}]`, each layer thicker than 0. Materials: eps, xps, pu_foam, mineral_wool, plywood, mdf, pp, acrylic, abs, pla, steel_sheet, aluminium_sheet.
  - `shelf_open_area`: the mesh's open fraction, 0.2–0.9.
  - `shelf_flow`: `series` means air passes up through both shelves; `parallel` means each shelf has its own cross-flow path, with `branch_area_m2` `[shelf 1, shelf 2]`, each at least a 30 mm gap across the width.
  - `vent_m3h`: at least 1 (HS: the moist air has to leave).
- `function.fan`: `part_number` (a parts-list line), `free_air_m3h`, `max_static_pa`, `watts_full` at 12 V.
  - A salvaged server fan (`server-rack-fans`) is held to that catalogue entry: at most 430 m³/h, at least 12 W at full speed.
  - Any fan: shut-off pressure at most 1,000 Pa. Peak air power, free air × shut-off pressure / 4, may be at most 35% of `watts_full`.
  - Fan power scales with the cube of the PWM duty.
- `function.heater`: `part_number`, `watts_at_12v`.
- `controller`:
  - `catalog_id` and `fqbn`: an Arduino Uno, Nano or Mega from HS's controller catalogue;
  - `sketch`: the firmware, under design/;
  - pins go under `controller.pins` (or directly under `controller`), each as a number (`3`), a digital name (`"D3"`) or an analog name (`"A0"`).
  - pins: `heater` (output, on/off or PWM), `fan` (output, PWM duty = fan speed), `tach` (input), `temp` (analog `A<n>`, one the board has). All must be distinct; A0 is pin 14 on an Uno.
- `temp_sensor`: `volts_at_0_c`, `volts_per_c`. 0–100 °C must fit within the controller's analog range.
- `power_budget.sustained_load_w`: at least what the design draws with the heater full on.

**Physics from that hardware.** The setpoint is 40 °C with a band of ±2 °C, in a 28 °C workshop.

- The fan curve (linear, scaled by speed) is taken against the two meshes' loss (Idelchik's perforated sheet) plus 3 velocity heads for the inlet and turns (HS). At the fan duty your firmware uses while holding the band, each shelf needs at least 0.2 m/s of air. Parallel shelves split the flow by their branch areas and must be within 25% of each other; in series the same air passes both.
- The air may cool at most 4 °C across the shelves. The load is 8 W of drying heat per shelf (HS: wet leaves giving off ~12 g of water an hour) plus the wall loss along the path.
- With the heater full on, the cabinet must settle at or above 42 °C. Wall U-value comes from the layers with h_in 10 and h_out 8 W/m²K, plus the vent.
- Heater, fan and 1 W of controller together must stay within 60 W.
- The warm-up time from 28 °C is reported, not judged: the client gave none.

**Your firmware runs in a simulated chip against the cabinet:**

- **Plant interface:**
  - The temperature probe lags the air by a 5 s time constant (HS).
  - `tach` toggles every 0.05 s step (10 Hz) while the fan turns, and holds its level once the fan has stopped.
  - Plant steps are 0.05 s.
- **Cold start (30 °C, 20 s):** the heater is full on (at least 95% duty) from 3 s, and the fan is running.
- **Hot start (43.5 °C, 20 s):** the heater is off (at most 5% duty) from 3 s.
- **Holding the band (300 s, from 36 °C):** the heater must bring the air into the band, then hold it at 38–42 °C. At 150 s the workshop cools by 6 °C. The heat capacity is cut 20×, so the controller has to switch, which makes the air swing faster through the probe's lag. A duty picked once at start-up will not hold.
- **The fan stalls at 10 s (60 s, from 40 °C, heat capacity cut 20×):** the heater is fully off (at most 2% in any step) from 5 s after the stall and stays off, and the air never exceeds 50 °C.
- **In every scenario:** the 1 s average of heater, fan and controller power stays within 60 W.
