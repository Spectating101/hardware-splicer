# HS's general test of what a machine is asked to do: what was run (22 Dec 2026)

How it works is in [`docs/BEHAVIOUR_TESTS.md`](../../../BEHAVIOUR_TESTS.md). Everything here is simulation: compiled Arduino firmware in
simavr against a world written down for the test. Nothing was built.

| File | Holds |
|---|---|
| `readings.json` | the rules a model (Gemini Neon or Helium) read from 21 recorded client requests |
| `first_try.json` | five machines from those requests on the engine as its author left it, before any fix |
| `proof.json` | all eleven machines on the engine as it is now |

## Does a request get a test at all?

| | The four older checks | The reader |
|---|---|---|
| The 21 requests read here | 10 | 21 |
| All 42 recorded requests | 16 | not run |

The older count is `function_checks.spec_from_facts` on the recorded Sonnet readings (`../request-reading-batch*/second_reader_sonnet.json`):
ten heated masses and six geared actuators. It counts a type given, not a fitting one: the filter press, which has no heater, is one of the ten.

"21 of 21" means at least one rule each, 52 in all. It does not mean every wish is covered. Four readings predate `held_s` and wrote "for 4
seconds" as how long the machine acts, not how long the cause must last. In one (`puerh-cake-humidity-logger`) two rules drive the same flap
differently, and in another (`tofu-press-screw-jack`) the pressure to hold is also the limit at which to retract.

## Five machines the engine was not built with, first try

They were picked from `readings.json` for being unlike each other and unlike the six the engine came with. The worlds, right firmware and
broken copies were written before any run. The rules are the reader's, except that the dispenser's 4 seconds became `held_s`.

| Machine | Right firmware | Broken copies caught for a reason of their own | Caught only by the complaint the right one also got | Passed |
|---|---|---|---|---|
| Detergent dispenser | **failed** | 4 of 6 | 2 | 0 |
| Sesame stirrer | **failed** | 3 of 6 | 3 | 0 |
| Tray indexer | passed, one rule not tested | 2 of 6 | 0 | **4** |
| Pipette dryer | **failed** | 2 of 6 | 4 | 0 |
| Filter press | passed, one rule not tested | 4 of 6 | 0 | **2** |
| Total | 2 of 5 passed | 15 of 30 | 9 | 6 |

So 9 of 35 verdicts were wrong, and only 15 of 30 broken copies were caught for a real reason; nine more were right by luck. All six that
passed did so on a rule HS had reported as *not tested*; none was shown as tested and passed. Two of the 30 were not fair to ask for: no
rule says a motor's two directions may not be on together, and as the dryer was first declared its open vent cooled enough to make the high
thermostat harmless. That vent was made weaker afterwards.

What was wrong in the engine and is fixed, each with a test in `tests/test_behaviour_checks.py`:

1. A start asked for before "for 4 seconds" had passed was held against the firmware. A start during a lock-out was never tried.
2. A figure to hold was judged without the button or the clock that starts it.
3. A fixed drive worked out from the declared world passed as control. The drive is now also run 15% weaker and stronger.
4. What comes round at intervals was never tried with a reason to stop.
5. "Beep three times" had to go on for 5 seconds. It is now counted.
6. "Never above 4 bar" was only watched in runs far too short to get there.
7. A dose or a stroke that ends early passed.
8. In time-lapse a run of hours was cut into pieces or refused.
9. A vent that cools the air, and so ends its own cause, had to stay open regardless.

Stand-ins for firmware (Python functions, no simulator) were then tried on fifteen of the other sixteen readings. They showed more, also fixed:
a figure started by a button passed if the heater merely went through it; a pause was not allowed to end by itself; a printed line had to
repeat; a failed sensor had to be reported within 0.1 s; something that has not happened yet at power-on was timed from the wrong moment; and
a jump in time-lapse could be longer than a time the client gave. Fourteen of the fifteen pass now. The pu-erh logger does not: its two rules
for one flap conflict, and its stand-in does not react to a failed sensor.

## Now

| | |
|---|---|
| Right firmware that passes | 11 of 11, every rule tested |
| Broken copies that are caught | 76 of 76 |
| Of these, on the six machines the engine came with | 6 of 6, 47 of 47 |
| On the five above | 5 of 5, 29 of 29 |
| Fault no rule speaks of | 1, passes |

Run on an 8-core Colab machine in three parts, each machine once (`python -m tests.behaviour_cases <name> ...`), and merged. A broken copy is
run until its first failure, so `first_failure` is one reason, not all of them. The right firmware is run in full, 3 to 11 runs a machine.

The five were used to fix the engine, so their second result is not a measure of how it does on the next machine. The first-try table is.

An outside review by Gemini Neon of the engine as first written raised 7 points; its author found 3 real and fixed them. That is the author's
account and was not checked again here.

## What this does not show

- That a design by a model passes or fails rightly. The firmware here, right and broken, was written by the same hands as the tests.
- That the declared figures are true, or that a sensor sees what it should.
- Faults no rule speaks of. The stirrer that drives both directions at once still passes; it is in `proof.json` under `no_rule_speaks_of`.
- The rest of the limits are in the last section of `docs/BEHAVIOUR_TESTS.md`.
