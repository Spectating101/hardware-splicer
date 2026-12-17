# Job: electric lifting mechanism, 2,000 kg

A real request posted on Tasker (出任務), Taiwan, 20 September 2026, budget NT$1,500,000. The client's words, then a
translation. Design the lift so that it works and can be built, installed and tested from what you deliver.

## The client's request (original)

電動升降機構 ｜ 待測物(DUT)負載2000Kg. DUT中心離升降機100cm. 行程200cm. 馬達電動控制 防墜落安全機制(斷電,急停) 速度最快20mm/s
提供設計,模擬,分析與製造,測試.

## Translation

Electric lifting mechanism. The device under test (DUT) weighs 2,000 kg; its centre is 100 cm out from the lift.
Stroke 200 cm. Motor-driven, electrically controlled. Fall protection (power loss, emergency stop). Top speed
20 mm/s. Provide the design, simulation, analysis, manufacture and testing.

## What the lift must do (HS checks every point)

**Mechanics** (HS's sizing modules, from the numbers you give):

- A screw drive (ball or trapezoidal) driven by a gear motor lifts 2,000 kg plus your carriage at up to 20 mm/s over
  2,000 mm: the screw neither buckles (a screw that hangs its load from a top bearing works in tension) nor whirls;
  a ball nut has static safety of at least 2.5 and lasts the years you state at your duty, or a bronze nut's thread
  pressure stays under 7 MPa; the motor has the torque, speed and power.
- **Fall protection.** If the screw can back-drive (a ball screw always can), a spring-applied brake holds at least
  twice the back-driving torque at the motor. A second, unloaded safety nut catches the carriage if the load nut
  wears through.
- **Structure.** The 1 m offset puts a moment of about 27 kN m on the lift (2,000 kg plus carriage, with a 1.2 load
  factor). The mast, from its real section (H-beam, tube: HS computes its properties from the dimensions), stays
  under 0.6x its steel's yield, and its rotation tips the load centre down no more than 10 mm at full height. The
  carriage guides (rollers or linear-guide blocks) take the moment as a couple between their upper and lower levels,
  each at most half its rating. The base anchors hold the overturning moment: each tension bolt under half its tensile
  strength and the concrete anchor rated at least twice its load.
  The cantilever arms that carry the load from its centre (1 m from the mast centreline) back to the carriage stay
  under 0.6x yield at the root, their root fillet welds under 147 MPa on the throat, and they deflect no more than
  5 mm at the load centre.

**Control** (ngspice, HS's world parts, on a 3-phase 220 V 60 Hz supply; HS attaches the motor and a 24 V brake coil):

- Hold-to-run UP and DOWN buttons: the motor turns the right way only while a button is held (UP: motor U, V, W on
  L1, L2, L3; DOWN: two phases swapped), and the brake is released (24 V on its coil) only while the motor runs.
  Released button: motor off, brake on.
- Both buttons together: nothing moves, and the phases are never shorted.
- The top limit stops UP (DOWN still works), and the bottom limit stops DOWN; an over-travel switch stops the lift
  when a limit fails.
- Emergency stop: motor off and brake on at once; releasing it does not restart anything until reset is pressed.
- Power loss: brake on (spring-applied); when power returns nothing moves until reset is pressed, even with a button
  still held.
- The motor is protected against overload: if it locks (6x its current), it is switched off within 8 s,
  and the brake comes on (a dead motor must not leave the load on a released brake).
- No contactor, relay, breaker, button or supply carries more than its rating.

**Price.** Parts, in NT$ with a Taiwan source for each line, leave room in the NT$1,500,000 price for design,
manufacture, installation and the load test: say what you would quote.

## What your control circuit must look like

`electrical/lift.cir`, an ngspice netlist built only from HS's world models
(`src/hardware_splicer/data/circuit_world/world_models.lib`: relays, contactors, supplies, breakers, emergency stop,
pushbuttons, motor-protective breakers (`MPCB_3P_*`, set to the motor's current, with an auxiliary contact), fuses, diodes) plus
resistors, capacitors and inductors. No sources, behavioural elements or bare
switches. One subcircuit, with exactly these ports in this order:

    .subckt LIFT l1 l2 l3 pe up_a up_b dn_a dn_b estop reset top_a top_b bot_a bot_b otr_a otr_b mu mv mw br_a br_b

- `l1 l2 l3 pe`: the 3-phase 220 V supply (line to line) and earth.
- `up_a up_b`, `dn_a dn_b`: the UP and DOWN pushbuttons, contacts closed while pressed.
- `estop`, `reset`: drive the press input of your `ESTOP_*` and `PB_*` parts (1 V = pressed).
- `top_a top_b`, `bot_a bot_b`: the top and bottom limit switches, NC contacts, opened at the limit.
  `otr_a otr_b`: the over-travel switch, NC, opened past either limit.
- `mu mv mw`: the motor terminals (HS attaches the motor, loaded at the power you give).
- `br_a br_b`: the brake coil (HS attaches a 24 V, 1 A coil; the brake is released above 18 V).

## What to deliver (the build kit)

In `design/`:

- `machine.json`:
  - `load`: `{"payload_kg": 2000, "offset_mm": 1000, "carriage_kg"}`
  - `drive`: HS's screw_drive input: `{"screw_count", "speed_mm_s", "screw": {"kind": "ball"|"trapezoidal",
    "nominal_d_mm", "root_d_mm", "lead_mm", "pitch_d_mm" (trapezoidal), "length_mm" (unsupported), "mounting":
    "fixed-free"|"pinned-pinned"|"fixed-pinned"|"fixed-fixed", "load_case": "tension"|"compression", "Ca_n", "C0a_n"
    (ball, from the maker), "nut_length_mm" (trapezoidal)}, "gear_motor": {"ratio", "efficiency", "rated_torque_nm",
    "rated_speed_rpm", "power_w", "brake_torque_nm", "brake_time_s"}, "duty": {"cycles_per_day", "years"}}`
  - `fall_protection`: `{"safety_nut": "<part and how it is mounted>", ...}`
  - `mast`: `{"count", "section": {"kind": "h_beam", "h", "b", "tw", "tf"} or {"kind": "rect_tube", "b", "h", "t"},
    "material": "SS400"|"A36"|"S275"|"SM490"|"S355"|"STKR400"|"STKR490", "height_mm", "load_height_mm"}`
  - `carriage_guide`: `{"kind", "spacing_mm", "per_level", "rating_n", "rating_source"}`
  - `carriage_arms`: `{"count", "section": {...as for the mast}, "material", "root_to_load_mm", "weld_leg_mm",
    "weld_sides": 1|2}` (welds along each flange at the arm root)
  - `base`: `{"bolts_in_tension", "lever_mm", "bolt_size": "M12".."M30", "grade": "8.8"|"10.9", "anchor_rating_n",
    "anchor_source"}`
  - `bom` (part, maker and part number, qty, unit_price_ntd, Taiwan source), `quote` (`total_ntd` and its breakdown)
- `electrical/lift.cir` as above
- `wiring.md`: power and control wiring as a panel builder would wire it
- `layout.svg`: side and front elevations of the lift with the mast, carriage, screw, motor, guides, base and the DUT
  envelope, dimensioned
- `frame.md`: cut list, plates, welds and bolts, and how the carriage, screw, nut, safety nut and motor are mounted
- `analysis.md`: the calculations behind each number above, with sources for every rating used
- `test_procedure.md`: commissioning and the load test (static and dynamic, with the brake and limit checks)
