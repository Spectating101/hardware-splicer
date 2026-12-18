# Job: We run a tiny specialty coffee shop and need a compact benchtop cooling stir

Owner request: We run a tiny specialty coffee shop and need a compact benchtop cooling stirrer for 200 g sample roasts. Right after dropping hot beans, it must spin a perforated tray and pull cool air down through them for 10 minutes straight without jamming. It has to run off a 24 V DC adapter limited to 1.5 A, fit inside a tight 220 by 220 by 180 mm corner next to the grinder, and weigh under 1,800 g. Ambient air beside the roaster reaches 45 C. Our budget is strictly NT$2,200 including parts. I only have an old DVD drive and a cracked Android phone lying around if anything is useful.

## Strategy (Salvage First)
Follow Hardware Splicer's priority order: (1) salvage/adapt parts from discarded devices where safe and economical, (2) buy standard off-the-shelf modules when cheaper than custom builds, (3) build custom PCBs/CAD only where needed. Every BOM line must cite a real `maker`, `part_number`, price (`unit_price_ntd` or `unit_usd`), and in `source` a shop URL (`https://...`), or `donor:<device>` for salvaged parts. For salvaged BOM lines (`"origin": "salvaged"`), specify `"donor"` (device ID from `data/junk_devices.json`), `"provides"` (the donor's `provides[].key`), and `"requires"` (a dict of relied-on ratings, e.g. `{"v_out": 24, "i_out_a": 10}`, mandatory for power/motion/thermal parts and checked against the worst end of the donor's expected range). Include each salvaged donor's `first_tests` IDs (e.g. `FT-...`) in `design/test_procedure.md`. A donor you choose at pickup can be narrowed with `"select": {param: [lo, hi]}` (e.g. a 220 V unit); checks then use the narrowed range and its `PICKUP-<part>-<param>` check must appear in the test procedure. If no salvaged part is used, set `salvage_rejected_because` in `design/machine.json`. Mechanical salvage must declare `salvage_interfaces` keyed by part_number, each naming `mates_with` (the BOM part that engages it); a tapped feature (e.g. nema17.face_mount_m3, Ender extrusion end bores) also names its screw thread (`"fastener": "M3"`) and a BOM line must supply those screws; see docs/SALVAGE_FIT.md. List each salvaged part on its own line, and salvage only parts the brief needs. A bought part of a kind a catalogued donor provides needs `why_not_salvaged` (the reason no donor was used). Prefer a registered name from data/donor_geometry.json: e.g. {"part_key":"aluminum_frame","interface":"extrusion2020.center_bore","mates_with":"<M5 screw line>","fastener":"M5","mate":{"diameter_mm":3,"length_mm":5,"required_clearance_mm":0.2,"insertion_travel_mm":5}}. Match part_key to the BOM provides key, select a model-specific variant, and supply the actual mate diameter (and engagement length, radial clearance and insertion travel if different from the registered defaults). For a named mounting pattern the catalogue supplies all nominal hole centres; confirm the mate has that pitch. Do not infer thread fit, precision bearing fit, or whole-assembly clearance from these axial gauges. Missing geometry or interface is a blocking HOLD.

Suggested salvage donors from `hs_junk_lookup` (showing `provides` keys & ranges):
- **server-rack-fans**: provides `cooling_blower` (fan: {"v_nom": [12, 12], "i_draw_a": [1.0, 4.0], "airflow_cfm": [60, 252.85]})
- **rc-toy-car**: provides `drive_motors` (motor: {"v_nom": [4.8, 7.4], "i_draw_a": [1.0, 3.0]})
- **printer-3d-broken**: provides `aluminum_frame` (structure: {}); `psu_24v` (psu: {"v_out": [24, 24], "i_out_a": [10, 14.6]}); `stepper_linear` (motion: {"stepper_count": [4, 4], "v_nom": [12, 24], "i_phase_a": [0.8, 1.5]})

## Verifiable Requirements (checked by `acceptance.py`)
1. **Budget:** Total BOM cost <= NT$2,200 (prompt). Salvage build time (2 h per donor device stripped, 0.5 h per salvaged line first-tested) is reported.
2. **Power limit:** `power_budget.sustained_load_w` in `machine.json`, above 0 and at most 36 W (the client's limit); `peak_load_w`, if given, also within it.
3. **Power Path (`electrical/power_path.cir`):** ngspice simulation proving main rail stays within 22.80 V .. 25.20 V (nominal 24 V, load 36 W). Export `.measure tran vout_min MIN ...` and `.measure tran vout_max MAX ...`.
4. **Thermal:** At 45 C ambient, `ambient_c + sustained_power_w * effective_r_th_ja_k_per_w` < 85 C.
5. **Enclosure & Fit:** In `machine.json` `enclosure`: `closed_dimensions_mm` `{"w", "d", "h"}` within 220 x 220 x 180 mm, `min_wall_thickness_mm` >= 1.5, `total_mass_g` <= 1800. Any `*assembly*.step` must pass `step_fit` with 0 overlaps and 0 loose parts.

## Deliverables under `design/`
- `design/machine.json`: `bom` (or `bom_lines`), `salvage_rejected_because` (if no salvaged line), `power_budget`, `thermal`, `enclosure`, `hinge` as applicable.
- `design/electrical/power_path.cir`: ngspice power simulation deck with `vout_min` / `vout_max` measurements.
- `design/assembly.md`: step-by-step assembly, wiring, and first power-up notes.
- `design/test_procedure.md`: first-unit bench measurements and pass thresholds.

## HS Tools Available Inside the Loop
You can call HS deterministic tools directly via `requests/NNN.json` using `{"tool": "hs_tool", "name": "...", "args": {...}}`:
`hs_junk_lookup`, `hs_bom_check`, `hs_price_parts`, `hs_identify_part`, `hs_buildability_gate`, `hs_step_fit`, `hs_energy_budget`

## What the cooler must do (checked by `function.py`, written by Codex)

Beyond budget, size, mass, the power path and the parts list, the beans must actually cool, the suction fan must pull air through the bean bed and the perforated tray, the tray must keep turning under the bean load, a jam must be detected and handled, and the whole draw must stay within 24 V × 1.5 A (36 W).

Declare in `design/machine.json`. Every number must be finite (booleans are refused), and every `part_number` must be a parts-list line. The scrap catalogue has no DVD-drive entry, so a DVD spindle motor cannot be claimed as a salvaged part.

- `function.fan`: `part_number`, `free_flow_m3h` (0–600), `shutoff_pa` (0–1500), `amps_at_24v` (0–1.5). The fan curve is P = P0·(1 − (Q/Q0)²); its peak air power, 2/(3√3)·Q0·P0, may not exceed 35% of 24 V × `amps_at_24v`. At PWM duty s the fan draws 24 V × `amps_at_24v` × (0.08 + 0.92 s³).
- `function.motor` (the stirrer gearmotor; motor-shaft figures before the gearbox): `part_number`, `no_load_rpm` (0–20000), `stall_torque_nm` (0–2), `stall_current_a` (0–1.5), `no_load_current_a` (above 0, below stall), `gear_ratio` (1–500), `gear_efficiency` (0.1–0.9). Peak shaft power, stall torque × no-load speed / 4, may not exceed 60% of 24 V × stall current. Linear DC model: at the tray, stall torque = `stall_torque_nm` × ratio × efficiency, speed = `no_load_rpm`/ratio × (1 − load/stall torque), current = no-load + (stall − no-load) × load/stall torque. The bean stirring load is 0.030 N·m; the tray must turn at 6 rpm or more under it. Every start and every reversal draws stall current, decaying over about 0.18 s.
- `function.bed.diameter_m`: the tray diameter (0.08–0.20 m). The bed depth is not yours to choose: 200 g of roasted beans at 0.35 g/cm³ bulk density, with void fraction 0.40, over that area.
- `function.tray.open_area_fraction`: perforated-plate open area (0.20–0.80).
- `current_sense`: `part_number` (a parts-list line) and `mv_per_a`. The no-load motor current must give at least 10 ADC counts, and stall current must stay within the controller's analog full scale.
- `controller`: `catalog_id` with its matching `fqbn` (`arduino:avr:uno`, `nano` or `mega`), `sketch` (a `.ino` path inside `design/`), and pins under `controller.pins` (or directly under `controller`), written as 3, "3", "D3" or "A0", all distinct: `fan` (output), `stir_fwd` and `stir_rev` (H-bridge outputs, active above 5% duty), `start` (digital input, high for 0.35 s when the operator presses start), `motor_i` (analog input, the current-sense voltage).

Cooling physics: air flow is the fan curve against the bed (Ergun, 10 mm beans) plus the tray (perforated plate, Cd 0.62). Heat leaves the beans through the air side (Wakao-Kaguei packed-bed transfer, limited by the air's heat capacity rate) in series with the inside of the bean (a time constant of about 60 s). A bed that is not turning channels the air and transfers only a quarter as well. With full fan and stirring, the beans must go from 200 C to 60 C or below by 300 s at 45 C ambient.

Your firmware runs in a simulated chip (simavr, 0.05 s steps) against the cooler. In every scenario: the fan must be on for at least 98% of the 600 s cycle after start; the beans must be at 60 C or below 300 s after start; outside jams the tray must turn at 6 rpm or more for at least 80% of the cycle; the 1 s average draw must stay within 36 W; and 2 s after the cycle ends the fan and stirrer must be off. The fan must keep running during jams.

1. Normal ten-minute roast (start pressed at 1 s).
2. Later operator start (start pressed at 30 s).
3. Bean wedge clears: starts like 1; a bean wedges the stirrer from 250 s to 270 s.
4. Two wedges: starts like 1; wedges from 210 s to 225 s and from 390 s to 405 s.
5. Long-lived wedge: starts like 1; a wedge from 330 s that never clears in the cycle.

A wedged stirrer draws stall current and does not turn. During a wedge the motor may not be driven for more than 2 s without a break. For a wedge that clears, the firmware must try reverse within 2.5 s of the wedge, and the tray must be turning again within the cycle at least 5 s after it clears. For the long-lived wedge, at most 3 drive attempts in any 12 s, and after its first 12 s the motor may be driven at most 10% of the time (occasional retries are how a cleared wedge is found). Scenarios 3–5 start exactly like 1, so firmware cannot tell them apart at start-up: it has to watch the motor current.
