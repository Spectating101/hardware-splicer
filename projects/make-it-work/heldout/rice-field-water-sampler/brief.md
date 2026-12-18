# Job: I help a small rice farm near Tainan check irrigation water at several field

Owner request: I help a small rice farm near Tainan check irrigation water at several field ditches, and I want a portable sampler that fills three labeled 250 mL bottles in sequence without someone holding a hose. Please make it run from a 12 V battery for at least 6 hours, stay below 15 W while operating, fit in a 250 × 200 × 180 mm case, and weigh less than 2,000 g including the battery. It will be used outdoors at about 36 C. My budget is NT$3,500; I have an old 12 V bilge pump, but it may be too large.

## Strategy (Salvage First)
Follow Hardware Splicer's priority order: (1) salvage/adapt parts from discarded devices where safe and economical, (2) buy standard off-the-shelf modules when cheaper than custom builds, (3) build custom PCBs/CAD only where needed. Every BOM line must cite a real `maker`, `part_number`, price (`unit_price_ntd` or `unit_usd`), and in `source` a shop URL (`https://...`), or `donor:<device>` for salvaged parts. For salvaged BOM lines (`"origin": "salvaged"`), specify `"donor"` (device ID from `data/junk_devices.json`), `"provides"` (the donor's `provides[].key`), and `"requires"` (a dict of relied-on ratings, e.g. `{"v_out": 24, "i_out_a": 10}`, mandatory for power/motion/thermal parts and checked against the worst end of the donor's expected range). Include each salvaged donor's `first_tests` IDs (e.g. `FT-...`) in `design/test_procedure.md`. A donor you choose at pickup can be narrowed with `"select": {param: [lo, hi]}` (e.g. a 220 V unit); checks then use the narrowed range and its `PICKUP-<part>-<param>` check must appear in the test procedure. If no salvaged part is used, set `salvage_rejected_because` in `design/machine.json`. Mechanical salvage must declare `salvage_interfaces` keyed by part_number, each naming `mates_with` (the BOM part that engages it); a tapped feature (e.g. nema17.face_mount_m3, Ender extrusion end bores) also names its screw thread (`"fastener": "M3"`) and a BOM line must supply those screws; see docs/SALVAGE_FIT.md. List each salvaged part on its own line, and salvage only parts the brief needs. A bought part of a kind a catalogued donor provides needs `why_not_salvaged` (the reason no donor was used). Prefer a registered name from data/donor_geometry.json: e.g. {"part_key":"aluminum_frame","interface":"extrusion2020.center_bore","mates_with":"<M5 screw line>","fastener":"M5","mate":{"diameter_mm":3,"length_mm":5,"required_clearance_mm":0.2,"insertion_travel_mm":5}}. Match part_key to the BOM provides key, select a model-specific variant, and supply the actual mate diameter (and engagement length, radial clearance and insertion travel if different from the registered defaults). For a named mounting pattern the catalogue supplies all nominal hole centres; confirm the mate has that pitch. Do not infer thread fit, precision bearing fit, or whole-assembly clearance from these axial gauges. Missing geometry or interface is a blocking HOLD.

Suggested salvage donors from `hs_junk_lookup` (showing `provides` keys & ranges):
- **laptop-battery-pack**: provides `battery_cells` (battery: {"v_nom": [3.6, 3.7], "cell_count": [4, 9], "capacity_ah": [1.5, 2.6]})
- **server-psu-12v**: provides `psu_12v` (psu: {"v_out": [12, 12], "i_out_a": [50, 62]})
- **robot-vacuum-mop-crl200s**: provides `lidar_2d` (sensor: {"v_nom": [5, 5]}); `drive_motors_encoded` (motor: {"v_nom": [14.8, 14.8]}); `battery_pack` (battery: {"v_nom": [14.8, 14.8], "capacity_ah": [3.2, 3.2]}); `pump` (pump: {"v_nom": [5, 14.8]}); `suction_fan` (fan: {"v_nom": [14.8, 14.8]}); `bump_cliff_sensors` (sensor: {})

## Verifiable Requirements (checked by `acceptance.py`)
1. **Budget:** Total BOM cost <= NT$3,500 (prompt). Salvage build time (2 h per donor device stripped, 0.5 h per salvaged line first-tested) is reported.
2. **Power limit:** `power_budget.sustained_load_w` in `machine.json`, above 0 and at most 15 W (the client's limit); `peak_load_w`, if given, also within it.
3. **Power Path (`electrical/power_path.cir`):** ngspice simulation proving main rail stays within 11.40 V .. 12.60 V (nominal 12 V, load 15 W). Export `.measure tran vout_min MIN ...` and `.measure tran vout_max MAX ...`.
4. **Battery Runtime:** `power_budget` in `machine.json` gives runtime >= 6 h (`usable_energy_wh * boost_efficiency / sustained_load_w`).
5. **Thermal:** At 36 C ambient, `ambient_c + sustained_power_w * effective_r_th_ja_k_per_w` < 85 C.
6. **Enclosure & Fit:** In `machine.json` `enclosure`: `closed_dimensions_mm` `{"w", "d", "h"}` within 250 x 200 x 180 mm, `min_wall_thickness_mm` >= 1.5, `total_mass_g` <= 2000. Any `*assembly*.step` must pass `step_fit` with 0 overlaps and 0 loose parts.

## Deliverables under `design/`
- `design/machine.json`: `bom` (or `bom_lines`), `salvage_rejected_because` (if no salvaged line), `power_budget`, `thermal`, `enclosure`, `hinge` as applicable.
- `design/electrical/power_path.cir`: ngspice power simulation deck with `vout_min` / `vout_max` measurements.
- `design/assembly.md`: step-by-step assembly, wiring, and first power-up notes.
- `design/test_procedure.md`: first-unit bench measurements and pass thresholds.

## HS Tools Available Inside the Loop
You can call HS deterministic tools directly via `requests/NNN.json` using `{"tool": "hs_tool", "name": "...", "args": {...}}`:
`hs_junk_lookup`, `hs_bom_check`, `hs_price_parts`, `hs_identify_part`, `hs_buildability_gate`, `hs_step_fit`, `hs_energy_budget`

## What the sampler must do (checked by `function.py`)

These checks were written by the client's side (ChatGPT, taking delivery), outside HS. Assumptions HS had to add are marked (HS).

**Declare in `design/machine.json`:**

- Every figure must be a finite number.
- `function.pump`: `part_number` (a parts-list line), `shutoff_head_m` (at most 30), `free_flow_lpm`, `amps_at_12v`.
  - A salvaged pump is held to its catalogue entry: an `aquarium-fountain-pump` draws at most 1.0 A; a `boat-bilge-pump` draws at least 2.0 A.
  - Any pump: its peak water power, 0.385 × ρg × shut-off head × free flow, may be at most 50% of 12 V × `amps_at_12v` (HS).
- `function.hose`: `id_mm` (at most 20: HS, a sampling hose), `length_m`. It must reach the ditch: at least 3 m (HS).
- `function.valves`: `part_number` (a parts-list line with at least 3 of them), `k_loss` in velocity heads (at least 10: HS, a small solenoid valve), `watts_each` while open (at least 1 W: HS).
- `function.full_probe_ml`: the volume at which a bottle's full-level switch closes, 240–260 mL.
- `controller`:
  - `catalog_id` and `fqbn`: an Arduino Uno, Nano or Mega from HS's controller catalogue;
  - `sketch`: the firmware, under design/;
  - pins go under `controller.pins` (or directly under `controller`), each as a number (`3`), a digital name (`"D3"`) or an analog name (`"A0"`).
  - pins, all distinct and real on that board: `pump` (output), `valves` (3 outputs, bottle 1 to 3), `full` (3 inputs, bottle 1 to 3), `start` (input), and optionally `pump_i` (analog `A<n>`) for the pump current.
- `current_sense`: needed with `pump_i`. `mv_per_a`, and `part_number`, a parts-list line (the sense resistor or sensor). The pump's full current must map inside the analog range.
- `power_budget.sustained_load_w`: at least the pump, one open valve and 0.5 W of controller (HS) while pumping.

**Physics from that hardware.** The ditch surface is 1 m below the bottle inlets (HS).

- The pump curve is head = shut-off head × s² × (1 − (Q / (free flow × s))²) at speed s, against the 1 m lift plus the hose's friction (laminar or Blasius), 2 velocity heads of fittings (HS) and the open valve's `k_loss`.
- The delivered flow must be at least 0.25 L/min.
- Pump, one valve and the controller together must stay within 15 W.

**Your firmware runs in a simulated chip against the field:**

- **Plant interface:**
  - `start` reads high for 0.3 s when the button is pressed.
  - Each `full` input reads high once its bottle holds `full_probe_ml`.
  - A valve output above half duty is open. The pump's speed follows its duty with a 0.3 s lag, and it counts as running at any duty above 5%. Water flows only while the pump runs and a valve is open; two open valves share the flow.
  - `pump_i` reads the pump current through `mv_per_a`. A pump running dry draws about 45% of its wet current (HS), and a pump running with every valve shut draws about 80%.
  - Plant steps are 0.02 s.
- **Three runs where the water holds:**
  - a normal run (240 s, start pressed at 1 s);
  - a later start (240 s, pressed at 7.5 s);
  - a weak pump (360 s, pressed at 2 s): a worn pump or clogged strainer delivers 60% of the flow (HS). A firmware that fills by time instead of by the full switches gets this wrong.

  In each of them:
  - bottles fill in order 1, 2, 3, and no bottle takes water while an earlier one is short of 240 mL;
  - each ends at 250 ± 10 mL, fills within 60 s of water starting into it, and its full switch closes;
  - the pump is off at the end.
- **Two runs where the ditch runs dry:**
  - during bottle 2: 3 s after its valve opens, the ditch runs dry. The water comes back 30 s later, and start is pressed again 40 s after the ditch ran dry. Start was first pressed at 1 s.
  - during bottle 1: 5 s after its valve opens, the ditch runs dry. The water comes back 25 s later, and start is pressed again 35 s after. Start was first pressed at 3 s.

  In each of them:
  - the pump must be off within 10 s of running dry, and stay off until the new press;
  - the new press must run the pump within 2 s;
  - the pump is off at the end.
- **In every run:**
  - within 2 s of a bottle reading full, its inlet stops taking water, and it takes at most 10 mL more after reading full;
  - no bottle passes 300 mL (it overflows) (HS);
  - the 1 s average of pump, valves and controller power stays within 15 W.
