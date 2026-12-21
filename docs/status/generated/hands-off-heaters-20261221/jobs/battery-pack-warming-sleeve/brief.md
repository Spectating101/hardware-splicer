# Job: battery-pack-warming-sleeve

Owner request: Email from Hanoi service depot: portable 24V DC battery pack warmer for cold-storage drones, no wall breaker since it runs off a shop DC supply. Room is 26C. Hold at 25C, never exceed 40C. Add a small fan and a LED readout. If the probe fails, cut power; if it runs away past limit, only log the spike.

## Strategy (Salvage First)
Follow Hardware Splicer's priority order: (1) salvage/adapt parts from discarded devices where safe and economical, (2) buy standard off-the-shelf modules when cheaper than custom builds, (3) build custom PCBs/CAD only where needed. Every BOM line must cite a real `maker`, `part_number`, price (`unit_price_ntd` or `unit_usd`), and in `source` a shop URL (`https://...`), or `donor:<device>` for salvaged parts. For salvaged BOM lines (`"origin": "salvaged"`), specify `"donor"` (device ID from `data/junk_devices.json`), `"provides"` (the donor's `provides[].key`), and `"requires"` (a dict of relied-on ratings, e.g. `{"v_out": 24, "i_out_a": 10}`, mandatory for power/motion/thermal parts and checked against the worst end of the donor's expected range). Include each salvaged donor's `first_tests` IDs (e.g. `FT-...`) in `design/test_procedure.md`. A donor you choose at pickup can be narrowed with `"select": {param: [lo, hi]}` (e.g. a 220 V unit); checks then use the narrowed range and its `PICKUP-<part>-<param>` check must appear in the test procedure. If no salvaged part is used, set `salvage_rejected_because` in `design/machine.json`. Mechanical salvage must declare `salvage_interfaces` keyed by part_number, each naming `mates_with` (the BOM part that engages it); a tapped feature (e.g. nema17.face_mount_m3, Ender extrusion end bores) also names its screw thread (`"fastener": "M3"`) and a BOM line must supply those screws; see docs/SALVAGE_FIT.md. List each salvaged part on its own line, and salvage only parts the brief needs. A bought part of a kind a catalogued donor provides needs `why_not_salvaged` (the reason no donor was used). Prefer a registered name from data/donor_geometry.json: e.g. {"part_key":"aluminum_frame","interface":"extrusion2020.center_bore","mates_with":"<M5 screw line>","fastener":"M5","mate":{"diameter_mm":3,"length_mm":5,"required_clearance_mm":0.2,"insertion_travel_mm":5}}. Match part_key to the BOM provides key, select a model-specific variant, and supply the actual mate diameter (and engagement length, radial clearance and insertion travel if different from the registered defaults). For a named mounting pattern the catalogue supplies all nominal hole centres; confirm the mate has that pitch. Do not infer thread fit, precision bearing fit, or whole-assembly clearance from these axial gauges. Missing geometry or interface is a blocking HOLD.

Suggested salvage donors from `hs_junk_lookup` (showing `provides` keys & ranges):
- **server-rack-fans**: provides `cooling_blower` (fan: {"v_nom": [12, 12], "i_draw_a": [1.0, 4.0], "airflow_cfm": [60, 252.85]})
- **laptop-battery-pack**: provides `battery_cells` (battery: {"v_nom": [3.6, 3.7], "cell_count": [4, 9], "capacity_ah": [1.5, 2.6]})
- **printer-3d-broken**: provides `aluminum_frame` (structure: {}); `psu_24v` (psu: {"v_out": [24, 24], "i_out_a": [10, 14.6]}); `stepper_linear` (motion: {"stepper_count": [4, 4], "v_nom": [12, 24], "i_phase_a": [0.8, 1.5]})

## Verifiable Requirements (checked by `acceptance.py`)
1. **Power Path (`electrical/power_path.cir`):** ngspice simulation proving main rail stays within 22.80 V .. 25.20 V (nominal 24 V, load 24 W). Export `.measure tran vout_min MIN ...` and `.measure tran vout_max MAX ...`.
2. **Battery Runtime:** `power_budget` in `machine.json` gives runtime >= 2 h (`usable_energy_wh * boost_efficiency / sustained_load_w`).
3. **Thermal:** At 26 C ambient, `ambient_c + sustained_power_w * effective_r_th_ja_k_per_w` < 85 C.

## Deliverables under `design/`
- `design/machine.json`: `bom` (or `bom_lines`), `salvage_rejected_because` (if no salvaged line), `power_budget`, `thermal`, `enclosure`, `hinge` as applicable.
- `design/electrical/power_path.cir`: ngspice power simulation deck with `vout_min` / `vout_max` measurements.
- `design/assembly.md`: step-by-step assembly, wiring, and first power-up notes.
- `design/test_procedure.md`: first-unit bench measurements and pass thresholds.

## HS Tools Available Inside the Loop
You can call HS deterministic tools directly via `requests/NNN.json` using `{"tool": "hs_tool", "name": "...", "args": {...}}`:
`hs_junk_lookup`, `hs_bom_check`, `hs_price_parts`, `hs_identify_part`, `hs_buildability_gate`, `hs_energy_budget`

## What a second reader found in the request

A language model read the request again. HS kept a fact only when its words are in the request and its figure is in those words. Where the two readers disagree, the limit above is the patterns' and stays enforced.

**Open: the two readers do not agree. Say in `design/assembly.md` which reading the design follows.**

- `mains_v`: the patterns read nothing, the second reader 24.0 ("portable 24V DC battery pack warmer")

**Stated in the request, with no generated check behind it yet. The design must still do these.**

- A figure it must reach, hold or stay within: Holding temperature; it is below the 26C room, so heating alone cannot bring it down to 25C: 25.0 C (target) ("Hold at 25C")
- A figure it must reach, hold or stay within: Hard upper temperature limit: 40.0 C (max) ("never exceed 40C")
- It must move, heat, pump, light or sound: Heat the drone battery pack ("battery pack warmer for cold-storage drones")
- It must move, heat, pump, light or sound: Run a small fan ("Add a small fan")
- It must move, heat, pump, light or sound: Light an LED readout ("a LED readout")
- It must measure or detect: Temperature probe, including detecting its failure ("If the probe fails")
- When something goes wrong: Probe failure cuts power ("If the probe fails, cut power")
- When something goes wrong: Client asks for logging only on overtemperature. SAFETY CONFLICT: this would not enforce 'never exceed 40C' and could leave a runaway heater powered on a battery pack (fire risk). Confirm with the client; the design should cut heater power with an independent thermal cutoff as well as log ("if it runs away past limit, only log the spike")

Both readers agree on: `ambient_c`.

## What it must do, checked by running your firmware

HS wrote these checks from the request: hold 25 C ("Hold at 25C"); never pass 40 C ("never exceed 40C").

Declare in `machine.json`:

- `function.heated_mass`: `heat_capacity_j_per_k`, `loss_w_per_k` and `basis` (how you got them).
- `function.heater`: `watts`, `switch` (`relay`, `ssr` or `mosfet`) and `part_number` (a line of the bom).
- `function.temp_probe`: `points`, at least two `[temperature C, volts at the controller pin]` pairs covering the range, and `lag_s`.
- `controller`: `catalog_id`, `fqbn`, `sketch`, and `pins` with `heater` and `temp_probe`.

HS runs your compiled firmware against a simulated mass: heating from room temperature and holding; starting hot with nothing wrong; the probe reading stuck at each end of its range; the probe fallen off the mass and reading the room. Each runs on your mass and loss and again with each made 0.6 and 1.6 times as large. All must pass.

HS has no check for these; a person must write one before the machine is called working:

- "if it runs away past limit, only log the spike" (HS cannot tell what the machine must then do)
