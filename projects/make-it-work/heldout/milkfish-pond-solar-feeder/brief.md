# Job: Milkfish pond solar feeder

Owner request: Hi, I run a small milkfish pond near Qigu in Tainan and need an off-grid solar feeder box for the bank. Right now I toss pellets by hand, so I want a motor-driven feeder that runs 4 times a day for 25 seconds each time. It sits outdoors in full sun up to 38 C, salty spray, and heavy typhoon rain, so it must stay under 6 kg and fit in a 35 x 25 x 20 cm weatherproof box. Budget is NT$4,500. It needs to survive 4 cloudy days in a row. If the battery gets low, keep the safety heartbeat LED and clock awake, skip the afternoon and evening feeds, and only run the dawn feed. If the feeder jams and draws high current for 3 seconds, reverse once and lock out feeding until reset. I have a dead power-bank (battery_cells, charger_5v) and a burnt boat-bilge-pump (submersible_motor, pump) I can salvage.

## Strategy (Salvage First)
Follow Hardware Splicer's priority order: (1) salvage/adapt parts from discarded devices where safe and economical, (2) buy standard off-the-shelf modules when cheaper than custom builds, (3) build custom PCBs/CAD only where needed. Every BOM line must cite a real `maker`, `part_number`, price (`unit_price_ntd` or `unit_usd`), and in `source` a shop URL (`https://...`), or `donor:<device>` for salvaged parts. For salvaged BOM lines (`"origin": "salvaged"`), specify `"donor"` (device ID from `data/junk_devices.json`), `"provides"` (the donor's `provides[].key`), and `"requires"` (a dict of relied-on ratings, e.g. `{"v_out": 24, "i_out_a": 10}`, mandatory for power/motion/thermal parts and checked against the worst end of the donor's expected range). Include each salvaged donor's `first_tests` IDs (e.g. `FT-...`) in `design/test_procedure.md`. A donor you choose at pickup can be narrowed with `"select": {param: [lo, hi]}` (e.g. a 220 V unit); checks then use the narrowed range and its `PICKUP-<part>-<param>` check must appear in the test procedure. If no salvaged part is used, set `salvage_rejected_because` in `design/machine.json`. Mechanical salvage must declare `salvage_interfaces` keyed by part_number, each naming `mates_with` (the BOM part that engages it); a tapped feature (e.g. nema17.face_mount_m3, Ender extrusion end bores) also names its screw thread (`"fastener": "M3"`) and a BOM line must supply those screws; see docs/SALVAGE_FIT.md. List each salvaged part on its own line, and salvage only parts the brief needs. A bought part of a kind a catalogued donor provides needs `why_not_salvaged` (the reason no donor was used). Prefer a registered name from data/donor_geometry.json: e.g. {"part_key":"aluminum_frame","interface":"extrusion2020.center_bore","mates_with":"<M5 screw line>","fastener":"M5","mate":{"diameter_mm":3,"length_mm":5,"required_clearance_mm":0.2,"insertion_travel_mm":5}}. Match part_key to the BOM provides key, select a model-specific variant, and supply the actual mate diameter (and engagement length, radial clearance and insertion travel if different from the registered defaults). For a named mounting pattern the catalogue supplies all nominal hole centres; confirm the mate has that pitch. Do not infer thread fit, precision bearing fit, or whole-assembly clearance from these axial gauges. Missing geometry or interface is a blocking HOLD.

Suggested salvage donors from `hs_junk_lookup` (showing `provides` keys & ranges):
- **power-bank**: provides `battery_cells` (battery: {"v_nom": [3.6, 3.8], "capacity_ah": [2.0, 10.0]}); `charger_5v` (psu: {"v_out": [5, 5], "i_out_a": [1.0, 2.4]})
- **boat-bilge-pump**: provides `submersible_motor` (motor: {"v_nom": [12, 12], "i_draw_a": [2.0, 5.0]}); `pump` (pump: {"v_nom": [12, 12], "i_draw_a": [2.0, 5.0]})
- **rc-toy-car**: provides `drive_motors` (motor: {"v_nom": [4.8, 7.4], "i_draw_a": [1.0, 3.0]})

## Verifiable Requirements (checked by `acceptance.py`)
1. **Budget:** Total BOM cost <= NT$4,500 (prompt). Salvage build time (2 h per donor device stripped, 0.5 h per salvaged line first-tested) is reported.
2. **Power Path (`electrical/power_path.cir`):** ngspice simulation proving main rail stays within 4.75 V .. 5.25 V (nominal 5 V, load 5 W). Export `.measure tran vout_min MIN ...` and `.measure tran vout_max MAX ...`.
3. **Battery Runtime:** `power_budget` in `machine.json` gives runtime >= 96 h (`usable_energy_wh * boost_efficiency / sustained_load_w`).
4. **Thermal:** At 38 C ambient, `ambient_c + sustained_power_w * effective_r_th_ja_k_per_w` < 85 C.
5. **Enclosure & Fit:** In `machine.json` `enclosure`: `closed_dimensions_mm` `{"w", "d", "h"}` within 350 x 250 x 200 mm, `min_wall_thickness_mm` >= 1.5, `total_mass_g` <= 6000. Any `*assembly*.step` must pass `step_fit` with 0 overlaps and 0 loose parts.

## Deliverables under `design/`
- `design/machine.json`: `bom` (or `bom_lines`), `salvage_rejected_because` (if no salvaged line), `power_budget`, `thermal`, `enclosure`, `hinge` as applicable.
- `design/electrical/power_path.cir`: ngspice power simulation deck with `vout_min` / `vout_max` measurements.
- `design/assembly.md`: step-by-step assembly, wiring, and first power-up notes.
- `design/test_procedure.md`: first-unit bench measurements and pass thresholds.

## HS Tools Available Inside the Loop
You can call HS deterministic tools directly via `requests/NNN.json` using `{"tool": "hs_tool", "name": "...", "args": {...}}`:
`hs_junk_lookup`, `hs_bom_check`, `hs_price_parts`, `hs_identify_part`, `hs_buildability_gate`, `hs_step_fit`, `hs_energy_budget`

## What the feeder must do (checked by `function.py`, proposed by Gemini Neon, written by HS)

Beyond budget, size, mass and the parts list, the feeder must run its motor for 25 s at four set times a day by a real-time clock, shed feeds on a low battery, reverse once off a jam and lock out, keep a heartbeat LED blinking, and carry itself through 4 cloudy days.

Declare in `design/machine.json`. Every number must be finite (booleans are refused), and every `part_number` must be a parts-list line with a `qty` of at least 1.

- `function.feed_times`: four 24-hour times in the order of the day, e.g. `["06:00", "10:00", "14:00", "17:00"]`: the dawn feed first (05:30-07:00), the evening feed last (16:00-19:30), one feed between 12:00 and 16:00, at least 2 h apart.
- `function.feeder`: the feeder's DC motor on an H-bridge: `part_number`, `volts` (3-24), `amps_running` (0.05-10), `amps_stall` (0.1-40, at least twice `amps_running`), `sense_volts_per_amp` (0.005-5: the current sense the controller reads; the stall current must read within the analog full scale).
- `function.battery`: `part_number`, `volts_empty` and `volts_full` (the open-circuit voltage at 0 % and 100 %, more than 0.2 V apart), `usable_wh` (1-2000, no more than `power_budget.usable_energy_wh`), `internal_ohms` (0.005-1), `sense_volts_per_volt` (0.01-1: the divider the controller reads; a full battery must read within the analog full scale).
- `function.panel`: `part_number`, `watts_peak` (1-200).
- `function.clock`: `part_number` of a DS3231 real-time clock module.
- `function.standby_w`: what the whole box draws between feeds (0.001-20). A catalogued Arduino board alone draws at least 0.5 W (Uno, Controllino Mini) or 0.8 W (Mega, Controllino Mega, M-Duino) through its regulator, USB chip and power LED; a lower figure is refused.
- `controller`: `catalog_id` and its matching `fqbn` (`arduino_uno` or `controllino_mini_24v` with `arduino:avr:uno`; `arduino_mega_2560`, `controllino_mega_24v` or `industrial_shields_mduino` with `arduino:avr:mega`), `sketch` (an `.ino` inside `design/`), and pins under `controller.pins`, all distinct: outputs `feeder_fwd`, `feeder_rev` (the two H-bridge inputs) and `heartbeat`; analog inputs `battery_sense` and `feeder_current` (such as `A0`). The clock is on the I2C bus, so its pins (A4 and A5 on an Uno, D20 and D21 on a Mega) cannot be used for anything else.

The plant: a DS3231 answers on I2C at 0x68 with the local time in its usual BCD registers (seconds, minutes, hours from register 0); read it with `Wire`. The battery's open-circuit voltage runs in a straight line from `volts_empty` at 0 % to `volts_full` at 100 %, sags by the motor current x `internal_ohms`, and carries about 10 mV of noise; `battery_sense` reads it x `sense_volts_per_volt`. `feeder_current` reads the motor current x `sense_volts_per_amp`: `amps_running` when turning, `amps_stall` when blocked.

Your firmware runs in a simulated chip (simavr, 0.05 s steps) in 13 runs of 60-95 s. Each powers on with the clock set shortly before a feed time (or at a quiet time) and the battery at a fixed charge. In every run: the two H-bridge inputs are never both on (leave a pause when changing direction); the heartbeat LED blinks at least every 5 s from 2 s after power-on, also on a low battery and after a lock-out; a feed starts within 3 s of its minute on the clock, never by a timer from power-on.

1. Each of the four feeds at 90 % battery: one run of 25 s (24-26 s), fully on (at least 95 % duty; a slowed motor throws less feed), no reverse.
2. A quiet time between feeds: the motor stays off.
3. Afternoon feed at 35 % battery: feeds as normal.
4. Morning and evening feeds at 25 % battery: no feed (below 30 % only the dawn feed runs).
5. Dawn feed at 25 % and at 20 % battery: feeds as normal. Dawn feed at 10 %: no feed (below 15 % none).
6. Jam at dawn: 8 s into the feed the motor stalls and stays stalled. After 3 s of stall current (2.7-3.6 s) stop, reverse once for 0.3-2 s, then never drive forward again until reset.
7. Clump in the afternoon: 6 s into the feed the motor stalls for 1.5 s, then turns freely. No reverse; the feed still runs about 25 s.

Then the energy model, minute by minute, from the figures you declared and the feed energy your firmware used: starting full, four cloudy days (the panel gives 10 % of a clear day; a clear December day in Tainan is 3.5 peak-sun-hours, 80 % of which reaches the battery) must never take the battery below 5 % or lose a dawn feed, and the three clear days after must bring it back to at least 80 %.
