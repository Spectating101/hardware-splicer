# Job: dough-proofer-tray

Owner request: Chat from Bangkok bakery: counter warmer tray for sourdough levain jars, 220V mains with a 10A breaker. Hold at 29C. Include a stirrer paddle inside the water jacket and a display. Warm up for 25 minutes then cut to idle. Low water in the jacket should ring the alarm bell.

## Strategy (Salvage First)
Follow Hardware Splicer's priority order: (1) salvage/adapt parts from discarded devices where safe and economical, (2) buy standard off-the-shelf modules when cheaper than custom builds, (3) build custom PCBs/CAD only where needed. Every BOM line must cite a real `maker`, `part_number`, price (`unit_price_ntd` or `unit_usd`), and in `source` a shop URL (`https://...`), or `donor:<device>` for salvaged parts. For salvaged BOM lines (`"origin": "salvaged"`), specify `"donor"` (device ID from `data/junk_devices.json`), `"provides"` (the donor's `provides[].key`), and `"requires"` (a dict of relied-on ratings, e.g. `{"v_out": 24, "i_out_a": 10}`, mandatory for power/motion/thermal parts and checked against the worst end of the donor's expected range). Include each salvaged donor's `first_tests` IDs (e.g. `FT-...`) in `design/test_procedure.md`. A donor you choose at pickup can be narrowed with `"select": {param: [lo, hi]}` (e.g. a 220 V unit); checks then use the narrowed range and its `PICKUP-<part>-<param>` check must appear in the test procedure. If no salvaged part is used, set `salvage_rejected_because` in `design/machine.json`. Mechanical salvage must declare `salvage_interfaces` keyed by part_number, each naming `mates_with` (the BOM part that engages it); a tapped feature (e.g. nema17.face_mount_m3, Ender extrusion end bores) also names its screw thread (`"fastener": "M3"`) and a BOM line must supply those screws; see docs/SALVAGE_FIT.md. List each salvaged part on its own line, and salvage only parts the brief needs. A bought part of a kind a catalogued donor provides needs `why_not_salvaged` (the reason no donor was used). Prefer a registered name from data/donor_geometry.json: e.g. {"part_key":"aluminum_frame","interface":"extrusion2020.center_bore","mates_with":"<M5 screw line>","fastener":"M5","mate":{"diameter_mm":3,"length_mm":5,"required_clearance_mm":0.2,"insertion_travel_mm":5}}. Match part_key to the BOM provides key, select a model-specific variant, and supply the actual mate diameter (and engagement length, radial clearance and insertion travel if different from the registered defaults). For a named mounting pattern the catalogue supplies all nominal hole centres; confirm the mate has that pitch. Do not infer thread fit, precision bearing fit, or whole-assembly clearance from these axial gauges. Missing geometry or interface is a blocking HOLD.

Suggested salvage donors from `hs_junk_lookup` (showing `provides` keys & ranges):
- **phone-android-cracked**: provides `camera` (sensor: {"res_mp": [5, 16]}); `wifi_compute` (compute: {"android_sdk": [24, 34]}); `battery_cells` (battery: {"v_nom": [3.7, 3.85], "capacity_ah": [2.0, 4.5]}); `charger_5v` (charger: {"v_out": [5, 5], "i_out_a": [0.5, 2.0]}); `display` (display: {"diag_in": [4.5, 6.5]}); `speaker_mic` (audio: {})
- **robot-vacuum-mop-crl200s**: provides `lidar_2d` (sensor: {"v_nom": [5, 5]}); `drive_motors_encoded` (motor: {"v_nom": [14.8, 14.8]}); `battery_pack` (battery: {"v_nom": [14.8, 14.8], "capacity_ah": [3.2, 3.2]}); `pump` (pump: {"v_nom": [5, 14.8]}); `suction_fan` (fan: {"v_nom": [14.8, 14.8]}); `bump_cliff_sensors` (sensor: {})

## Verifiable Requirements (checked by `acceptance.py`)
1. **Mains supply:** the machine plugs into a 220 V AC wall outlet. `power_budget` figures are the whole draw at the wall, heater and pumps included. The controller's low-voltage rail is the one the power-path deck and the thermal check cover: the thermal check is the electronics' own dissipation, not the load they switch.
2. **Power limit:** `power_budget.sustained_load_w` in `machine.json`, above 0 and at most 2200 W (the client's limit); `peak_load_w`, if given, also within it.
3. **Thermal:** At 35 C ambient, `ambient_c + sustained_power_w * effective_r_th_ja_k_per_w` < 85 C.

## Deliverables under `design/`
- `design/machine.json`: `bom` (or `bom_lines`), `salvage_rejected_because` (if no salvaged line), `power_budget`, `thermal`, `enclosure`, `hinge` as applicable.
- `design/assembly.md`: step-by-step assembly, wiring, and first power-up notes.
- `design/test_procedure.md`: first-unit bench measurements and pass thresholds.

## HS Tools Available Inside the Loop
You can call HS deterministic tools directly via `requests/NNN.json` using `{"tool": "hs_tool", "name": "...", "args": {...}}`:
`hs_junk_lookup`, `hs_bom_check`, `hs_price_parts`, `hs_identify_part`, `hs_buildability_gate`

## What a second reader found in the request

A language model read the request again. HS kept a fact only when its words are in the request and its figure is in those words. Where the two readers disagree, the limit above is the patterns' and stays enforced.

**Stated in the request, with no generated check behind it yet. The design must still do these.**

- A figure it must reach, hold or stay within: Holding temperature: 29.0 C (target) ("Hold at 29C.")
- A figure it must reach, hold or stay within: Warm-up duration before cutting to idle: 25.0 minutes (target) ("Warm up for 25 minutes then cut to idle.")
- It must move, heat, pump, light or sound: Heat a counter tray that warms sourdough levain jars ("counter warmer tray for sourdough levain jars")
- It must move, heat, pump, light or sound: Move a stirrer paddle inside the water jacket ("Include a stirrer paddle inside the water jacket")
- It must move, heat, pump, light or sound: Drive a display ("a display")
- It must move, heat, pump, light or sound: Sound an alarm bell ("ring the alarm bell")
- It must measure or detect: Detect low water in the jacket ("Low water in the jacket")
- When something goes wrong: If jacket water is low, ring the alarm bell ("Low water in the jacket should ring the alarm bell.")

Both readers agree on: `mains_v`, `max_load_w`.

## What it must do, checked by running your firmware

HS wrote these checks from the request: hold 29 C ("Hold at 29C.").

Declare in `machine.json`:

- `function.heated_mass`: `heat_capacity_j_per_k`, `loss_w_per_k` and `basis` (how you got them).
- `function.heater`: `watts`, `switch` (`relay`, `ssr` or `mosfet`) and `part_number` (a line of the bom).
- `function.temp_probe`: `points`, at least two `[temperature C, volts at the controller pin]` pairs covering the range, and `lag_s`.
- `controller`: `catalog_id`, `fqbn`, `sketch`, and `pins` with `heater` and `temp_probe`.

HS runs your compiled firmware against a simulated mass: heating from room temperature and holding; starting hot with nothing wrong; the probe reading stuck at each end of its range; the probe fallen off the mass and reading the room. Each runs on your mass and loss and again with each made 0.6 and 1.6 times as large. All must pass.

HS has no check for these; a person must write one before the machine is called working:

- "Warm up for 25 minutes then cut to idle." (HS has a plant for a temperature in C only)
- "Low water in the jacket should ring the alarm bell." (HS has no scenario for this cause)
