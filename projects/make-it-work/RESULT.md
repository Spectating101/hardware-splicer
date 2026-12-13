# Make it work: HS designs commercially requested machines to a passing simulation

Three real requests from Taiwan's Tasker (出任務) board, each posed to HS as a job: the client's words, what the
machine must do, and an acceptance suite that runs the design in simulation. HS's loop (`machine_loop`) gives a
designer (Gemini 4 Hydrogen through the owner's flat-rate agy CLI, file tools only, in a clean workspace) the brief,
runs the suite on what it writes, sends back only what failed, and repeats until the suite passes. No paid API was
used. Nothing was built.

Each suite was first checked against a reference design written separately (never shown to the designer), and
against broken variants of it, each of which the suite catches in the check that should catch it.

| Job (Tasker, budget) | Rounds | Passes | Quote | Broken variants caught |
|---|---|---|---|---|
| Five-tier DC motor test cabinet, 100 x 12 V 2 A (NT$395,000) | 3, then 1 after the mains test was added | 7/7 circuit scenarios, mains 14.4 A, air rise 8.0 K | NT$383,250 (parts NT$163,162) | 6 of 6 |
| Memory-module handler: pick, socket, test, sort (NT$200,000) | 2 | 2/2 firmware runs, every module where it belongs, 18 s a module | NT$145,000 (parts NT$23,915) | 6 of 6 |
| 2-tonne electric lift, 1 m offset, 2 m stroke (NT$1,500,000) | 2, then 1 each after the overload and arm tests were added | 8/8 control scenarios; screw, motor, brake, mast, arms, welds, guides and anchors within limits | NT$1,180,000 (parts NT$318,930) | 6 of 6, plus 2 for overload and 3 for the arms |

## Motor test cabinet (`motor-test-cabinet/`)

The circuit of every tier and the ventilation and mains distribution runs in ngspice, built only from HS's world
parts (relays, contactors, supplies, PTC fuses, thermostats, breakers, emergency stop). The scenarios: 20 motors
start and run at 1.8 to 2.3 A; each slot's lamp shows green with a motor and red without; a motor pulled out
mid-run; a short across one slot cleared within 0.5 s while the supply and contacts stay within rating; a tier over
temperature stops within 1 s; fans run only with the door closed; and the mains side powers the tiers only after
reset, cuts them within 0.15 s on emergency stop, and stays off when the stop is released until reset.

The first design passed the first suite in three rounds. Reading it by hand showed the emergency stop wired straight
into the 20 A mains line, carrying 14 A through contacts rated 10 A, with power returning the moment it was released.
The suite had not simulated the mains side; it does now (the `MAINS` subcircuit and its scenario), and the loop
reworked the design in one round: a fused control loop, emergency stop and reset driving a seal-in relay and a
Schneider LC1D25M7 main contactor, one breaker per tier.

## Memory-module handler (`memory-handler/`)

The machine's own Arduino firmware runs in a simulated chip (simavr). Each axis moves with the firmware's step
pulses and trips its endstop; the client's tester answers START with DONE and PASS/FAIL. HS follows each module:
picked from its slot, released fully seated in the socket, tested once, latches opened before it is pulled out, and
put in the next output slot (pass) or the reject bin (fail). It also checks that the head crosses only above a safe
height, goes down only over a station, that Z pushes 1.25 times the DDR4 socket's 106.8 N mating force (TE and
Amphenol specifications) at its driver current, and that every axis keeps 2 times its torque at the speed the
firmware drives it.

The design: an Arduino Mega gantry on MGN12 rails, belt X and Y, a Tr8x4 Z screw on a NEMA 23, a pneumatic gripper
and socket ejector, firmware that homes Z first, ramps its moves and waits 150 ms for each actuator.

## Electric lift (`electric-lift/`)

A 2,000 kg load on a carriage 1 m in front of a single mast, lifted 2 m. HS checks the drive with `screw_drive`
(Euler buckling, whirl speed, ball-nut life and static safety, motor torque and power, a spring brake holding at
least twice the back-driving torque), the mast with `steel_section` (bending plus axial stress at 0.6 of yield, sag
at the load), the guide blocks, the cantilever arms (root stress, root fillet welds, deflection at the load) and the anchor bolts,
and requires a safety nut. The control circuit runs in ngspice
on three-phase 220 V: up and down only while held, never both at once, top limit, over-travel, emergency stop and
power loss with no restart until reset, the brake applied whenever the motor is off.

The design: a HIWIN 63 mm ball screw hung in tension from the top, a bronze safety nut below the ball nut, a 1.5 kW
SEW gear motor with a 20 N m spring brake (10.6 times the back-driving torque), an H300 SM490 mast (22.7 MPa against
195 allowed, 2 mm sag at the load), HIWIN HGH45 guides, M20 chemical anchors, and 24 V relay logic with
interlocked direction contactors.

It passed the first suite in two rounds. Reading it by hand showed no motor overload protection: a jammed motor
would draw six times its current with the brake released. HS's circuit world now has motor-protective breakers with
an auxiliary contact, and the suite a locked-rotor scenario (motor off and brake on within 8 s); the reference
fails it without a breaker and with the auxiliary contact left out of the safety chain. The loop added a 6.3 A
breaker and wired its auxiliary contact into the safety chain in one round. A second reading found the cantilever arms and their root welds
unchecked; with that check added (and caught on arms too small, welds too thin, a reach understated) the design's
H200 SM490 arms come out at 57 MPa against 195 allowed, root welds 44 MPa against 147, 0.5 mm deflection.

## What the simulations do not cover

- Prices come from the designer and are spot-checked only (for example, Mean Well RSP-750-12 near NT$4,000 to
  6,000; the design lists NT$3,900).
- The designer adds 10 MOhm resistors in a few places to keep the simulation well-posed; they are not in the wiring
  or parts lists and would not be fitted.
- The handler: actuator timing, the module's alignment into the socket, and compressed air supply are not
  simulated; the frame exists as a cut list and a top-view drawing, not as CAD.
- The cabinet: motor fixtures and sheet metal exist as drawings and descriptions, not CAD.
- The lift: the base plate's bending, the carriage frame other than its arms, and the mast's own welds are not
  checked; part numbers such as the Shihlin motor breaker are the designer's and are not verified.
- Nothing has been built or tested on a bench.
