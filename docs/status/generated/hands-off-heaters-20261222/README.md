# Twenty more unseen heater requests, request to verdict with nobody touching them (21-22 Dec 2026)

The second hands-off run. The first, of ten, is in [`../hands-off-heaters-20261221/`](../hands-off-heaters-20261221/README.md).
The twenty requests are batch 6 (`../generated-function-checks-20261220/batch6/`), written by a model, and HS was not fitted
to them. Each went through `prompt_to_job.run_orchestrated_job`: the recorded Sonnet reading, the job and function checks HS
writes from it, then a Gemini Hydrogen designer (`agy`, up to 10 turns with HS's tools) and HS's verdict. No person edited a
request, a brief or a design. Nothing was built; every result is simulation.

## Result

| | Requests |
|---|---|
| Passed on the first attempt | 17 |
| Stopped by a fault in HS or in its remote simulator, then passed when run again from the start after the fix | 3 |
| Design judged and found wrong at the end of its run | 0 |

A pass means the designer's own firmware, compiled and run in the chip simulator against HS's heat model, passed all 16 or 19
runs, and the parts list, power, circuit and buildability gates passed. `results.json` has every first attempt and every run
made again; `jobs/<id>/` has the brief, the delivered design, the designer's notes and the turn log of the passing run.

## The three that did not pass first time

- **Herb infusion cup.** A call to the Colab machine that runs the simulations hung, and the run read that as a failed suite.
- **Sourdough levain box: a fault in HS.** "Room is 29 C. Keep between 27 and 30 C." An unheated box is already in the band, so
  the time to cool out of it has no answer, and HS's suite crashed on every try. It now runs, and lists that line as **not
  checked**: a dead heater would pass in that room. The right next step is to ask the client how cold the room gets.
- **Screen-frame dryer: two faults.** The Colab machine had no CAD tools, so any design with a CAD assembly failed there. With
  them installed, the first design still failed: HS's brief asked for "the actual mate diameter" at a hole tapped for M5, the
  designer entered the screw's 5 mm, and HS's gauge there is a 3 mm placement pin. The brief and the message now say so. The
  check itself is as strict as before.

These three passes came after HS or its setup was changed because of these requests. They are not first-attempt passes.

## What to know about the seventeen

- Three did not end with the designer handing the design in: the beeswax warmer and the resin tray used all ten turns, and the
  copper annealer's designer ran out of quota after three. HS judged the design as it stood, and each passed every run.
- The bento cabinet's designer lost one suite result to a dropped connection.
- The first three simulated on a workstation; the rest on one Colab machine. One design run on both gave the same measurements.

## What was not checked

Thirteen of the twenty requests ask for something HS has no test for. It says so in each job: a start time (4), a timed run or a
one-degree tolerance (3), what to do about an open lid or door, a tipped unit or a low water jacket (6). Fans, displays and
stirrers are named in the designs and not exercised.

## Cost

16 minutes to two hours a job, half of them under 50 minutes, including waits for the one Colab machine and calls to it that hung.

## Limits

- One class of machine (one heater, one probe), one designer model, requests written by a model and not by real clients.
- No outside reader has gone through these twenty designs. Readers of the first ten found real faults of kinds HS does not test:
  parts that do not fit, a switch wired backwards, wrong mass figures. Expect the same here.
- The designer could read HS's acceptance script for the job, though not the checks' library code.
- No request was repeated to see how much results vary from run to run.
