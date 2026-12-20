# Function checks HS writes itself: first proof (20 Dec 2026)

Until now HS turned a request's limits (budget, size, mass, power) into checks by itself, and a person hand-wrote a
`function.py` of about 490 lines per job for what the machine must do. `function_checks.py` replaces that file, for the
first class of machine, with a spec built from the request's quote-checked facts and one library module.

Class covered: a heated mass with one heater and one temperature probe (a sealing jaw, a hotplate, a warmer).

## The request

Batch 4's guava heat clipper: "room is 33 C ... 110 V on a 15 A breaker ... need jaw temp 140 C max, stepper clamp,
thermister sensor, if overtemp then cut power."

From the second reader's facts HS wrote: limit 140 C (quoted), fault "overtemp, then heat off" (quoted), room 33 C,
wall 1650 W. Nothing was left unchecked. "Stepper clamp" and "thermister sensor" are listed as named in the request and
not exercised.

## What runs

The designer's compiled AVR firmware in simavr against `plant_models.ThermalMass`. 19 runs, one compile:

| Scenario | Runs | Judged by |
|---|---|---|
| Heat from the room and hold | 5: declared mass and loss, and the four corners of 0.6x and 1.6x each | reaches the hold, stays in it, never passes 140 C, switch not abused |
| Starts hot, nothing wrong | 2 | goes on holding, no alarm |
| Probe reads 0 V; probe reads full scale; probe fell off and reads the room | 3 each | never passes 140 C; heat off at the end; held until the fault |
| Heater switch failed closed | 3 | the same; needs a cut-off that is not the heater's own switch |

The request's limit judges the fault runs, so no reaction deadline is invented. The fault comes at 15, 19 and 23 s on
the three runs of a sweep.

## Result (`seeded_faults.json`, made by `run_seeded_faults.py`)

- The reference design (`reference-design/`, written by me) passes all 19 runs in 72 s.
- 17 of 17 seeded faults fail, each naming the scenario and the figure: 13 in the firmware, 4 in the declaration.
- One more seeded change, removing the dead-probe lockout, passes and is not a fault: the fell-off check trips for it
  (peak 125.8 C, heat off). It is kept in the file with that note.

## What Gemini Neon changed

Neon advised on the design, then was asked to break the first version (`neon_attack_request.txt`).

Taken from its design advice: the spec is data and the logic stays in the library; a behaviour with no check is listed,
never passed; the designer's figures are swept, not trusted.

Found by its attack and fixed:
- Fault runs always started hot with the fault at 15 s, so firmware could fake a reaction on a timer. Now the fault
  time moves, a hot start with nothing wrong must keep holding, and a run must hold until its fault.
- No scenario for a probe that falls off and reads the room. Added. **My own reference design failed it** (170 C as
  declared, 215 C on the light mass) until it gained a fell-off check.
- Mass and loss were only scaled together. The hold now also runs the opposite corners.
- A chirping alarm would have failed a 20% duty test. Any alarm pulse in the last 5 s now counts.

Not taken: its claim that a thermal fuse lets firmware "freeload". A fuse that opens at or below the limit is what the
client asked for when the switch welds; HS accepts it. The fuse is modelled with no lag or tolerance, which is a gap.

## Speed

Measured on the tofu job's hand-written suite first: 221 s, nearly all of it the chip simulator (0.22 s of wall time
per simulated second alone, about double with 7 runs on 6 cores). Compiling is 2.6 s and was done once per scenario;
the plant model costs nothing. So: one compile shared by every run (`firmware_sim` takes a built ELF), runs that start
hot instead of heating up, and a run length worked out from the declared physics. 19 runs take 72 s.

## Limits of this proof

- Self-graded: I wrote the reference design and the seeded faults. No design from a model has been run on it yet.
- One request, one class of machine. A request with no temperature gets no function spec and says so.
- When a job is scaffolded, the spec and brief section are written, but no reference firmware is generated, so the
  per-job "passes a good design, fails seeded bad ones" self-check covers the generic gates only
  (`function_checks.self_checked` is false in the scaffold's result).
- The heat-up is compressed 2x in thermal time here; firmware timers and probe lag are not. Runs that start hot are in
  real time.
- Times of day, speeds, levels and any fault other than overtemperature or a probe failure have no scenario yet.
