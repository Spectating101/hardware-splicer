# Job: horizontal three-axis robot arm for pick-and-place, salvage first

A real request posted on Tasker (出任務), Taiwan, 23 February 2026, budget NT$100,000. The client's words, then a
translation, then the task HS assumes (the client's detail files were sent privately). Design the arm so that it
works and can be built from what you deliver, salvaging parts from junk devices first and buying second.

## The client's request (original)

水平三軸機械手臂製作 目的:本案為開發一套水平移動型三軸機械手臂，主要用於物件搬運、定位與取放作業。系統僅需在同一高度
平面內移動，不需具備垂直升降（Z 軸）功能，以降低結構複雜度與成本，並提升穩定性與重複精度。 細節另提供檔案討論.

## Translation

A horizontal three-axis robot arm for moving, positioning and picking and placing parts. It moves only in one
horizontal plane; no vertical (Z) axis, to keep the structure simple and cheap and to improve stability and
repeatability. Details in files to be discussed.

## The task (HS's assumption, standing in for the client's files)

A SCARA-type arm with three joints that all turn about vertical axes: J1 (shoulder, on the base), J2 (elbow), J3
(wrist). Angles: θ1 from the +x axis, counter-clockwise; θ2 of link 2 relative to link 1; θ3 of the tool relative to
link 2. The elbow is at L1 from the base axis, the wrist at L2 beyond it, and the grip point at L3 beyond the wrist
along the tool; the tool's heading is θ1 + θ2 + θ3. The base axis is at (0, 0); units mm and degrees.

- Parts: blocks 50 x 30 x 20 mm, 0.8 kg, standing in nests at grip height. A parallel gripper closes on a part from
  the side (no lowering), its fingers along the tool. Gripper output high = close; give it 0.25 s after it closes or
  opens before the arm moves.
- Six input nests at y = -230, x = 200, 250, 300, 350, 400, 450, each holding a part with its long side along x
  (tool heading 0°). Six output nests at y = +230, same x, where each part goes rotated a quarter turn (tool heading
  90°). Move input 1 to output 1, input 2 to output 2, and so on.
- A column of the client's machine stands at (430, 0), radius 40 mm. No part of the arm (each link as a strip of the
  width you give, the tool as a strip of its width) may come within it, ever, including while homing.
- Cycle: all six parts moved within 90 s of the `RUN` command. Friction and stepper resonance are not simulated, so
  the simulated cycle must finish within 85.5 s (5% margin).
- Repeatability at the grip point: at most ±0.1 mm, from each joint's step resolution and its reducer's repeatability
  (from the maker).
- At power-up the arm is wherever it was left: the test starts it from two poses, (θ1, θ2, θ3) = (-80°, 90°, 0°)
  and (60°, -90°, 0°). Each joint has a homing switch that trips 5° before the low end of its range; your joint ranges must include
  both start poses and every pose the task needs.

## The controller

An Arduino Mega (`fqbn` `arduino:avr:mega`) driving three stepper drivers (STEP/DIR) and the gripper valve, with the
three homing switches. It starts the task when it receives `RUN` on its serial port (115200 baud). Give pins as
Arduino Mega pin numbers.

## How "it works" is decided

`acceptance.py` in this folder runs all of it. The program runs in a simulated ATmega2560 (simavr, HS's
firmware_sim): each joint turns by one step per STEP pulse in the direction its DIR pin gives, and its homing switch
reads active while the joint is within 5° of the low end of its range (or beyond it). HS rebuilds the arm's pose from the three
joints every 10 ms, using your link lengths, and follows each part:

- the gripper closes only with the grip point within 0.5 mm of a nest holding a part and the tool heading within 1°
  of that nest's; it opens only over an empty output nest, heading within 1° of 90°;
- no joint moves within 0.25 s of the gripper changing;
- every part ends in its output nest, all within 85.5 s of `RUN` (90 s less the 5% margin), from both start poses;
- no link or the tool ever comes within the column;
- every joint stays inside its range;
- no joint turns faster than its `max_deg_s` or speeds up faster than its `accel_deg_s2` (allowing 30%).

And from your numbers:

- each joint's motor, through its reducer, gives at least twice the torque needed to accelerate everything beyond
  that joint (links, motors, gripper and the part, at full reach) at its `accel_deg_s2`, using the motor's torque at
  the speed it runs (HS's stepper model: pull-out curve if you give one, else the L/R model from inductance and
  supply voltage); and stays within the reducer's rated torque;
- the J1 and J2 bearings carry the arm's overhanging weight at under half their moment rating;
- the grip point's repeatability, summed over the three joints (lever arm x (reducer repeatability + half a step)),
  is at most 0.1 mm;
- the quote covers the parts plus at least 40 hours of labour at NT$600 an hour (NT$24,000) for assembly, programming and commissioning, plus 2 h to strip each donor device and 0.5 h to first-test each salvaged line, within the client's NT$100,000.

## Salvage first

Salvaged lines carry `"origin": "salvaged"` and a valid donor ID from `src/hardware_splicer/data/junk_devices.json`
(`"donor": "<id>"`, `"provides": "<part key>"`). A bought line of a kind some catalogued donor provides (supply, fan,
stepper, pump, camera, battery, extrusion...) must say in `"why_not_salvaged"` why no donor was used. Salvage only
parts the brief needs: an independent review blocks salvaged parts added to count donors, and bought-part reasons that
do not hold. Every donor's first tests go in `test_procedure.md` by their IDs.

A salvaged stepper is an unknown motor until measured, so the torque check takes it at its worst: holding torque at
most 0.30 N m, rated current at most the donor's lowest phase current, inductance at least 4.0 mH. A joint's
`motor.part_number` names its parts-list line, so HS knows which motors are salvaged.

### Salvaged mechanical fit
Mechanical salvaged BOM lines must declare `salvage_interfaces` keyed by BOM part_number in `design/machine.json`,
with donor ID, catalogue part key and explicit native-mm axial gauge. See `docs/SALVAGE_FIT.md` for fields. Missing
geometry/interface or kernel disagreement is HOLD and blocks acceptance; digital clearance does not certify the
physical donor.

## What to deliver, in design/

- `machine.json`:
  - `arm`: `{"L1_mm", "L2_mm", "L3_mm", "link1_width_mm", "link2_width_mm", "tool_width_mm", "masses_kg":
    {"link1", "elbow" (J2 motor and reducer, at the elbow), "link2", "wrist" (J3 motor, reducer and the gripper's
    body, at the wrist), "gripper" (the part of the gripper beyond the wrist, centred at L3/2)}}`
  - `joints`: `{"j1", "j2", "j3"}`, each `{"step", "dir", "endstop" (Arduino pins), "endstop_active" (0 or 1),
    "min_deg", "max_deg", "microsteps", "ratio", "reducer": {"part", "efficiency", "rated_torque_nm",
    "repeatability_arcsec", "source"}, "motor": {"part", "part_number" (its parts-list line), "holding_torque_nm", "rated_current_a", "steps_per_rev",
    "inductance_mh"}, "driver_current_a", "supply_v", "max_deg_s", "accel_deg_s2"}`; J1 and J2 also
    `"bearing": {"part", "moment_rating_nm", "source"}`
  - `controller`: `{"part", "sketch": "firmware/<name>/<name>.ino", "fqbn": "arduino:avr:mega", "gripper": pin}`
  - `bom` (part, maker and part_number, qty, unit_price_ntd, Taiwan source or donor; origin, donor, provides and salvage_interfaces for salvaged lines; why_not_salvaged where it applies), `quote` (`total_ntd` and its breakdown)
- `firmware/<name>/<name>.ino`: the program.
- `wiring.md`: motors, drivers, switches, valve, supply.
- `layout.svg`: top view of the arm, nests and column with the arm's reach, dimensioned; and a side section of a
  joint.
- `frame.md`: the links, joint housings and base: materials, dimensions, how each reducer and bearing is mounted.
- `test_procedure.md`: how to commission and check the arm, including measuring repeatability.
