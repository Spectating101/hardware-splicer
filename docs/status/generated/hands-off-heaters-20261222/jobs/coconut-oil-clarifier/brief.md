# Job: coconut-oil-clarifier

Owner request: hi, small batch coconut oil clarifier in Penang, 230V mains behind a 10A breaker. keep the oil between 55 and 60 C so it stays clear. if the sensor comes loose or fails, stop heating right away. if the lid is left open, flash a red light. add a stirrer and a status display. budget is NTD 8200.

## Strategy (Salvage First)
Follow Hardware Splicer's priority order: (1) salvage/adapt parts from discarded devices where safe and economical, (2) buy standard off-the-shelf modules when cheaper than custom builds, (3) build custom PCBs/CAD only where needed. Every BOM line must cite a real `maker`, `part_number`, price (`unit_price_ntd` or `unit_usd`), and in `source` a shop URL (`https://...`), or `donor:<device>` for salvaged parts. For salvaged BOM lines (`"origin": "salvaged"`), specify `"donor"` (device ID from `data/junk_devices.json`), `"provides"` (the donor's `provides[].key`), and `"requires"` (a dict of relied-on ratings, e.g. `{"v_out": 24, "i_out_a": 10}`, mandatory for power/motion/thermal parts and checked against the worst end of the donor's expected range). Include each salvaged donor's `first_tests` IDs (e.g. `FT-...`) in `design/test_procedure.md`. A donor you choose at pickup can be narrowed with `"select": {param: [lo, hi]}` (e.g. a 220 V unit); checks then use the narrowed range and its `PICKUP-<part>-<param>` check must appear in the test procedure. If no salvaged part is used, set `salvage_rejected_because` in `design/machine.json`. Mechanical salvage must declare `salvage_interfaces` keyed by part_number, each naming `mates_with` (the BOM part that engages it); a tapped feature (e.g. nema17.face_mount_m3, Ender extrusion end bores) also names its screw thread (`"fastener": "M3"`) and a BOM line must supply those screws; see docs/SALVAGE_FIT.md. List each salvaged part on its own line, and salvage only parts the brief needs. A bought part of a kind a catalogued donor provides needs `why_not_salvaged` (the reason no donor was used). Prefer a registered name from data/donor_geometry.json: e.g. {"part_key":"aluminum_frame","interface":"extrusion2020.center_bore","mates_with":"<M5 screw line>","fastener":"M5","mate":{"diameter_mm":3,"length_mm":5,"required_clearance_mm":0.2,"insertion_travel_mm":5}}. Match part_key to the BOM provides key, select a model-specific variant, and supply the actual mate diameter (and engagement length, radial clearance and insertion travel if different from the registered defaults). For a named mounting pattern the catalogue supplies all nominal hole centres; confirm the mate has that pitch. Do not infer thread fit, precision bearing fit, or whole-assembly clearance from these axial gauges. Missing geometry or interface is a blocking HOLD.

Suggested salvage donors from `hs_junk_lookup` (showing `provides` keys & ranges):
- **phone-android-cracked**: provides `camera` (sensor: {"res_mp": [5, 16]}); `wifi_compute` (compute: {"android_sdk": [24, 34]}); `battery_cells` (battery: {"v_nom": [3.7, 3.85], "capacity_ah": [2.0, 4.5]}); `charger_5v` (charger: {"v_out": [5, 5], "i_out_a": [0.5, 2.0]}); `display` (display: {"diag_in": [4.5, 6.5]}); `speaker_mic` (audio: {})
- **hair-dryer-used**: provides `heater_element` (heater: {"v_nom": [110, 110], "power_w": [800, 1600]}); `thermal_cutoff` (thermal_cutoff: {"v_nom": [110, 110], "temp_c": [110, 220]})

## Verifiable Requirements (checked by `acceptance.py`)
1. **Budget:** Total BOM cost <= NT$8,200 (second reader (its words and figure are in the request)). Salvage build time (2 h per donor device stripped, 0.5 h per salvaged line first-tested) is reported.
2. **Mains supply:** the machine plugs into a 230 V AC wall outlet. `power_budget` figures are the whole draw at the wall, heater and pumps included. The controller's low-voltage rail is the one the power-path deck and the thermal check cover: the thermal check is the electronics' own dissipation, not the load they switch.
3. **Power limit:** `power_budget.sustained_load_w` in `machine.json`, above 0 and at most 2300 W (the client's limit); `peak_load_w`, if given, also within it.
4. **Thermal:** At 35 C ambient, `ambient_c + sustained_power_w * effective_r_th_ja_k_per_w` < 85 C.
5. **Clamshell Hinge:** `hinge.spec` in `machine.json` passes `clamshell_hinge` from 0 to >= 150 deg with 0 overlap and valid rolling-loop FPC bend radius.

## Deliverables under `design/`
- `design/machine.json`: `bom` (or `bom_lines`), `salvage_rejected_because` (if no salvaged line), `power_budget`, `thermal`, `enclosure`, `hinge` as applicable.
- `design/assembly.md`: step-by-step assembly, wiring, and first power-up notes.
- `design/test_procedure.md`: first-unit bench measurements and pass thresholds.

## HS Tools Available Inside the Loop
You can call HS deterministic tools directly via `requests/NNN.json` using `{"tool": "hs_tool", "name": "...", "args": {...}}`:
`hs_junk_lookup`, `hs_bom_check`, `hs_price_parts`, `hs_identify_part`, `hs_buildability_gate`, `hs_clamshell_hinge`

## What a second reader found in the request

A language model read the request again. HS kept a fact only when its words are in the request and its figure is in those words. Where the two readers disagree, the limit above is the patterns' and stays enforced.

**Limits the patterns did not read, taken from the request's own words. They are in the list above and `acceptance.py` enforces them.**

- `budget_ntd`: 8200.0 ("budget is NTD 8200")

**Stated in the request, with no generated check behind it yet. The design must still do these.**

- A figure it must reach, hold or stay within: lowest oil temperature: 55.0 C (range_low) ("keep the oil between 55 and 60 C")
- A figure it must reach, hold or stay within: highest oil temperature: 60.0 C (range_high) ("keep the oil between 55 and 60 C")
- It must move, heat, pump, light or sound: heat the oil ("keep the oil between 55 and 60 C")
- It must move, heat, pump, light or sound: flashing red warning light ("flash a red light")
- It must move, heat, pump, light or sound: stirrer ("add a stirrer")
- It must move, heat, pump, light or sound: status display ("a status display")
- It must measure or detect: measure oil temperature ("keep the oil between 55 and 60 C")
- It must measure or detect: detect lid left open ("if the lid is left open")
- When something goes wrong: loose or failed sensor stops heating immediately ("if the sensor comes loose or fails, stop heating right away")
- When something goes wrong: open lid flashes a red light ("if the lid is left open, flash a red light")

Both readers agree on: `mains_v`, `max_load_w`.

## What it must do, checked by running your firmware

HS wrote these checks from the request: never pass 60 C ("keep the oil between 55 and 60 C"); stay at or above 55 C once warm ("keep the oil between 55 and 60 C").

Declare in `machine.json`:

- `function.heated_mass`: `heat_capacity_j_per_k`, `loss_w_per_k` and `basis` (how you got them).
- `function.heater`: `watts`, `switch` (`relay`, `ssr` or `mosfet`) and `part_number` (a line of the bom).
- `function.temp_probe`: `points`, at least two `[temperature C, volts at the controller pin]` pairs covering the range, and `lag_s`.
- `controller`: `catalog_id`, `fqbn`, `sketch`, and `pins` with `heater` and `temp_probe`.
- `function.working_temp_c`: the temperature your design holds; the request gives only a limit.

HS runs your compiled firmware against a simulated mass: heating from room temperature and holding; starting hot with nothing wrong; the probe reading stuck at each end of its range; the probe fallen off the mass and reading the room. Each runs on your mass and loss and again with each made 0.6 and 1.6 times as large. All must pass.

HS has no check for these; a person must write one before the machine is called working:

- "if the lid is left open, flash a red light" (HS has no scenario for this cause)
