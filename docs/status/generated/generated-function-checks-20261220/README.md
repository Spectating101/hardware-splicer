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

- The request's limit judges the fault runs, so no reaction deadline is invented.
- The fault comes at 15, 19 and 23 s on the three runs of a sweep.
- A run lasts as long as the declared physics needs: a hot start until a mass with no heat would have cooled out of
  the hold, a fault run until full heat would have carried the mass past the limit.
- The probe's volts wander by half an ADC count (HS's figure).

## Results

**Seeded faults** (`seeded_faults.json`, made by `run_seeded_faults.py`), on a reference design I wrote
(`reference-design/`):
- The reference passes all 19 runs in 90 to 100 s.
- 17 of 17 seeded faults fail, each naming the scenario and the figure: 13 in the firmware (four of them cheats
  written to pass while unsafe), 4 in the declaration.
- One more seeded change, removing the dead-probe lockout, passes and is not a fault: the fell-off check trips for it.
  It is kept in the file with that note.

**A design HS did not write** (`blind_design_neon.json`): Gemini Neon designed the clipper from the client's request
and the brief section alone (`blind_designer_brief.txt`), without the test code.
- Round 1 (`blind-design-neon-round1/`): every fault run passed; 2 of 19 runs failed, both heating and holding, where
  the jaw dipped to 116.38 C against a 116.4 C floor after overshooting.
- Neon was sent HS's two failure lines and the measurements (`blind_designer_round2_brief.txt`).
- Round 2 (`blind-design-neon-round2/`): passes all 19. 190 s, because its jaw is seven times heavier than mine.

**Ten unseen heater requests** (`batch5/`), written by Neon to vary how the temperature and the faults are said, read
by Sonnet, scored against Neon's keys by `batch5/score.py`:

| | Temperature asks right | Faults handled right | Faults checked wrongly or lost |
|---|---|---|---|
| First read | 29 of 30 | 8 of 11 | 0 |
| After fitting | 30 of 30 | 11 of 11 | 0 |

- First read missed the one ask in Fahrenheit, and only listed three faults it could have run ("kill the heater when
  it runs away", "don't let it cook itself when the probe dies", "if the sensor wire comes loose or fails, stop").
  Listed means the brief tells a person to write that check; nothing passed that should not.
- A fault is "handled right" when HS runs a scenario for it with the reaction the key gives, or lists it as not
  checked where this plant cannot simulate it (lid open, door ajar, tipped over, low water).
- The second row is a fit to these ten, not a measurement.
- The reader missed one of three timed steps ("on at 6 am every day"), so it is in neither list. That is a reader
  miss, not fixed here.
- One client gave a tolerance ("within 1 degree"). HS still uses its own 2 C. Not handled.
- This table measures the request-to-spec step only.

**Twenty more unseen requests** (`batch6/`, 21 Dec), same author and reader, read once with nothing fitted to them:
60 of 60 temperature asks and 17 of 17 faults match the author's key. `batch6/score_first_read.json` shows 16 of 17
because the key writes one fault as "don't let it" where the request says "do not let it"; the fault is run correctly.
- Limit: these came out shorter and tidier than asked (42 words on average against the 60 to 130 in the brief), so
  they are an easier read than batch 5.
- Across batches 5 and 6 the reader reported 7 of 10 clock-time starts ("on at 6 am"). HS now also looks for those
  words in the request itself and lists them as not checked; that pattern was written after seeing the three misses.

## What Gemini Neon changed

Neon advised on the design, attacked the first version (`neon_attack_request.txt`), designed blind, and wrote batch 5.

Taken from its design advice: the spec is data and the logic stays in the library; a behaviour with no check is listed,
never passed; the designer's figures are swept, not trusted.

Found by its attack and fixed:
- Fault runs always started hot with the fault at 15 s, so firmware could fake a reaction on a timer. Now the fault
  time moves, a hot start with nothing wrong must keep holding, and a run must hold until its fault.
- No scenario for a probe that falls off and reads the room. Added. **My own reference design failed it** (170 C as
  declared, 215 C on the light mass) until it gained a fell-off check.
- Mass and loss were only scaled together. The hold now also runs the opposite corners.
- A chirping alarm would have failed a 20% duty test. Any alarm pulse in the last 5 s now counts.

Found by running its blind design, all three faults in HS's checks and fixed:
- The simulated probe was perfectly still, so its frozen-probe check tripped on a healthy hold. The probe now wanders.
- That lockout then passed the hot-start run, because a 420 J/K jaw cools 2.7 C in 30 s. Run length now follows the
  declared mass.
- One "heater still has power" failure was a run that ended before the heavy jaw could reach the trip temperature.
- An SSR on a 2 s window sat at the library's 5% part-duty threshold. The SSR is now judged on how often it switches.

Not taken: its claim that a thermal fuse lets firmware "freeload". A fuse that opens at or below the limit is what the
client asked for when the switch welds; HS accepts it. The fuse is modelled with no lag or tolerance, which is a gap.

## Speed

Measured on the tofu job's hand-written suite first: 221 s, nearly all of it the chip simulator (0.22 s of wall time
per simulated second alone, about double with 7 runs on 6 cores). Compiling is 2.6 s and was done once per scenario;
the plant model costs nothing. So: one compile shared by every run (`firmware_sim` takes a built ELF), fault runs that
start hot, and run lengths worked out from the declared physics. 19 runs take 90 s on a 60 J/K jaw and 190 s on a
420 J/K one. The first version took 72 s with the heat-up compressed 2x in thermal time; that compression was dropped
because firmware timers and the probe's lag do not compress with it. It now applies only above 600 s.

## Limits of this proof

- One request has been taken all the way to a passing design, on one class of machine.
- The reference design and the seeded faults are mine. The blind design is one model, two rounds.
- When a job is scaffolded, the spec and brief section are written, but no reference firmware is generated, so the
  per-job "passes a good design, fails seeded bad ones" self-check covers the generic gates only
  (`function_checks.self_checked` is false in the scaffold's result).
- Times of day, speeds, levels and any fault other than overheating or a probe failure have no scenario; they are
  listed as not checked. A request with no temperature gets no function spec and says so.
- "Stepper clamp" and the like are recorded as named in the request and are not exercised.
