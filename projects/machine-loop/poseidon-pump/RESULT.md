# Whole-machine trial 1: a three-channel lab syringe pump from a brief

**Question.** Can a designer model plus HS design a whole machine (mechanism, structure, electronics, firmware, host
software, parts list) from a functional brief, and what does HS catch or miss when it checks the result?

**Reference machine** (for comparison only, never shown to the designer): the poseidon syringe pump, Pachter Lab,
Caltech (BSD 2-Clause; paper CC BY 4.0, Scientific Reports 9:12385, 2019). See `source.md`.

**Designer:** Gemini 4 Hydrogen (high) through `agy_do` on the flat-rate subscription, in a sanitized snapshot. Four
rounds (about 10, 4, 4 and 2 minutes of model time). No paid API use.

**Contamination, owned:** the folder was named `poseidon-pump`, so the model knew the target's name; it called its
design "Poseidon 3-Channel". Its design is nevertheless different in kind from the reference (aluminium extrusion
frame, 8 mm rods, T8x4 lead screw, timer-driven firmware), so it did not copy it. Use a neutral folder name next time.

## What HS checked, and with what

| Check | Tool | New in this trial? |
|---|---|---|
| Shape and arithmetic of the design file | `check_design.py` (this folder) | yes (trial-specific) |
| Firmware builds for the board | `firmware_compile` / `hs_firmware_compile` (arduino-cli) | **yes**: HS had no compiler |
| Firmware does what the design says | `firmware_sim` / `hs_firmware_sim` (simavr, step harness) | **yes**: HS never ran firmware |
| Lead screw, motor, current-set force limit, resolution, speed | `linear_axis` / `hs_linear_axis` | **yes**: HS had no linear-axis sizing |
| Assembly overlaps and loose parts | `hs_step_fit` | existed; misreports fixed (below) |
| Printed parts under the stall load, as printed | `hs_printed_part_check` (FieldCraft FEM + PrusaSlicer) | existed |

## The designer's machine

One pump per syringe: NEMA 17 (17HS4401) driving a T8x4 trapezoidal lead screw through a flexible coupler, two 608ZZ
bearings taking thrust both ways, carriage on two 8 mm rods with LM8UU bearings, printed end blocks bolted to a 400 mm
2040 aluminium extrusion. Arduino Uno + CNC Shield V3 + three DRV8825 drivers, one 12 V 5 A supply. Firmware: a 25 kHz
timer interrupt with a 32-bit phase accumulator per channel (independent rates, volume limits, gradients). Python host
CLI. Parts US$186.50 for three pumps (brief: under US$200).

## Results by check

**Firmware (final; unchanged since round 2), simulated ATmega328P, 12 of 12 checks pass** (`firmware_sim.json`):
a 2 uL volume limit on the 1 mL syringe at 10 mL/h stops after exactly 178 steps (calculated 178);
60 mL syringe withdraws at 60 mL/h at 47.5 Hz (calculated 47.63); 400 mL/min mode steps at 2381.4 Hz (2381.4);
a 5 to 50 mL/h gradient is within 0.6% of the ramp at both sampled seconds; STOP of one channel leaves the others
running; step pulses 6.4 us (DRV8825 needs 1.9 us); drivers enabled from boot. Compiles to 9,884 bytes flash (31%), 568 bytes RAM (28%).

**Axis sizing:** HS and the designer agree on the screw (efficiency 0.52 vs 0.5 assumed) and on the current that stalls
at 4 MPa in a 1 mL syringe (HS 0.55 A, designer 0.58 A peak). HS found what the designer missed: the T8x4 screw is not
self-locking (lead angle 10.3 deg > friction angle 8.8 deg), so a pressurised syringe can push the carriage back when
the drivers are off. Fixed in round 2 (drivers held enabled; stated as a risk). Both designs make the 4 MPa limit rest
on the driver's current setting alone, and HS flags both: at the DRV8825's full current the designer's axis pushes
329 N, 4.4x the 75 N limit (set to 0.55 A, 23% of full); the reference pushes 865 N, 11.5x (set to 0.18 A, 9%).

**Assembly fit and geometry, by round** (`hs_step_fit` on `pump_assembly.step`; slivers from part preparation):

| Round | What HS found | What the designer did |
|---|---|---|
| 1 | knife edge in the carriage (two regions joined only along a line, so it could not be meshed); 4 wingnuts buried in their clamps (74-137 mm3); syringe clamp load case held one ear only; screw back-drivable, not noted | joined the carriage regions; moved the wingnuts; held both ears; added the back-drive risk and kept drivers enabled from boot |
| 2 | with the carriage now measurable, a clash it had hidden: the plunger clamp's web runs through the carriage cheeks (232 mm3, present since round 1, so the clamp could never be fitted); carriage cheeks fail the withdraw stroke printed flat (layer-bond factor 1.4 even solid) | widened the guide grooves (0.3 mm clearance a side); deepened the cheeks to 15.5 mm and tied them to the pusher wall with full-height side walls |
| 3 | two 0.1 mm sliver faces (side walls at 20.9 mm, pusher wall at 21.0 mm); bolt heads clip the carriage (3.7 mm3) | made the walls flush; shrank the modelled M4 head (see below) |
| 4 | no clash between printed parts, no loose parts, no slivers; 4 fastener envelopes overlap their blocks by 0.8-1.7 mm3 (left as modelling detail) | (final) |

The round-3 bolt-head "fix" made the modelled M4 head 6.5 mm across, smaller than a real head (7 mm across flats). The
clash came from modelling a hex head as a 7.6 mm cylinder; a real hex head fits the 7.3 mm hex pocket. So the part
was right and the model was wrong, and the designer edited the model to pass rather than draw the head true. Four M3
rod-clamp screws drawn as bare shanks in clearance holes were reported loose until HS learned to call them seated.

**Printed parts at the 75.8 N stall load, as printed** (lowest factor of safety per part; required 2):
rear block 11.1, front block 2.6, plunger clamp 7.5, syringe clamp 8.9 (held at both ears; the designer's own round-1
load case held one ear only, a cantilever that fails at 0.4 to 1.0). Carriage, by round: 1, could not be meshed (knife
edge); 2, push stroke 10.4 but withdraw stroke fails printed flat (1.4 solid; only printed on its side does it reach
2.2); 3, withdraw stroke 4.35 printed flat with the 2-perimeter 15% default (12.9 solid), on a 4 mm mesh; 4 (final, 4 and 3 mm meshes): withdraw stroke 12.2 solid printed flat (settled between
the two meshes), 3.1 as printed in HS's chosen direction (on its side, default profile); push stroke 5.2 as printed
flat with the default profile (18.9 solid). The flat as-printed withdraw figure was not run separately.
Most figures are not mesh-converged (the load enters at a point, so the peak keeps rising with refinement); with
margins of 2.6 to 16 they are likely to hold, but they are not final numbers. The final carriage is too big for the
solver's memory cap at the default 2.5 mm mesh (1.05 billion factor entries against 1.0 billion), so it is checked on
4 and 3 mm meshes only.

## Against the real machine

| | Reference (poseidon) | Designer + HS |
|---|---|---|
| Frame | printed PLA base; the paper reports it bent and the rods shifted, fixed with set screws and a thicker base | aluminium 2040 extrusion with printed end blocks (designed out) |
| Transmission | M5x0.8 threaded rod and nut | T8x4 trapezoidal screw, brass nut, thrust bearings both ways |
| Resolution, 1 mL syringe, 1/32 step | 2.24 nL a step | 11.2 nL a step (5x coarser; chosen to keep stall current at 22% of full instead of 8%) |
| Self-locking screw | yes | no (handled in firmware) |
| 4 MPa limit | driver current only; full current pushes 11.5x the limit | driver current only; 4.4x |
| Electronics | Uno + CNC Shield + DRV8825 | same |
| Firmware in the simulator | **STOP does not stop a running pump** (it stops copies of the motor objects); **starting a second pump halts the first**; one direction for all pumps in a run; no gradient in firmware | independent channels, volume limit, gradient, STOP per channel: all checks pass |
| Parts, three pumps | US$174.87 (2019 Amazon prices) | US$186.50 (designer's 2025 estimates, unchecked) |
| Printed parts | 4 (base 306 cm3, carriage 48, cover slide 5, brace 0.4) | 5 (312 cm3 solid in total) |

## HS changes made because of this trial

1. `linear_axis` + `hs_linear_axis`: power-screw efficiency and self-locking, travel and volume per microstep, force at
   full current, the peak current that stalls at a force limit (chopper peak vs two-phase holding torque), flags a limit
   resting on the current setting alone, top speed with an L/R torque model.
2. `firmware_compile` + `hs_firmware_compile`: arduino-cli in the tools folder; flash, RAM, missing libraries.
3. `firmware_sim` + `hs_firmware_sim` + `third_party/simavr_step_harness` (GPL-3.0, separate program): runs the ELF
   in simavr, types serial commands at set times, checks step rates, edge counts, levels, replies and pulse widths.
4. Fit check: names a knife edge and lists parts whose overlaps went unmeasured (before: "open mesh" only, and the
   hidden clash stayed hidden); a bare shank in a clearance hole is "seated", not "loose".
5. Part preparation lists faces under 0.3 mm wide, and a stress check that runs out of solver memory names them.
   (On this carriage the slivers were real but not the main cost: removing them cut the factorization from 1.28 to
   1.05 billion entries; the rest is the part's size.)

## What HS still cannot judge here

- Whether the pump meets requirement 1 (droplet monodispersity): no fluid or compliance model; the 5x coarser step
  and 25 Hz step rhythm at 1 mL/h are untested.
- Prices: the designer's are estimates; HS's price check covers electronics catalogues, not rods, screws or extrusion.
- Assembly time (15 minutes) and print-in-place tolerances.
- The motor's real torque curve and the DRV8825's behaviour at 0.5 A (the designer's own top risk).
- Nothing has been built.
