# Ten unseen heater requests, request to verdict with nobody touching them (21 Dec 2026)

The first measured hands-off rate for HS. The ten requests are batch 5
(`../generated-function-checks-20261220/batch5/`), written by Gemini Neon, never seen by HS before 20 Dec. Each went
through `prompt_to_job.run_orchestrated_job`: the recorded Sonnet reading, the scaffold with the function checks HS
writes from it, then a Gemini Hydrogen designer (`agy`, up to 10 turns with HS's tools) and HS's verdict. No person
edited a request, a brief, a design or a check during a run. Nothing was built; every result is simulation.

## Result

| | Requests |
|---|---|
| Passed on the first attempt | 8 |
| Passed after a fault in HS was fixed and the request was run again | 1 (dough proofer) |
| Stopped with a question for the client | 1 (battery sleeve) |

`results.json` has every job; `jobs/<id>/` has the brief, the delivered design, the designer's notes and the turn log.

A pass means: the designer's own firmware, compiled and run in the chip simulator against HS's heat model, passed 16
or 19 runs (heat and hold at five corners of mass and loss, two hot starts, three kinds of probe failure, and a stuck
heater where the client asked about overheating), and the parts list, power, circuit and buildability gates passed.

## The two that did not pass first time, both useful

- **Dough proofer: a fault in HS.** The request gives no room temperature. HS ran the plant in a 35 C room, which is
  its fallback for the enclosure check, marked as the client's figure, so "Hold at 29C" could not pass. The room is
  now taken only from a sentence in the request, otherwise 25 C marked as HS's. The second run passed.
- **Battery sleeve: a clash in the request.** "Room is 26C. Hold at 25C". HS refused it, correctly, but only after 18
  minutes of design. It now stops before any design and returns both quotes as a question.
- The same room fault sat under four of the eight passes (34 or 35 C where 25 C is right). All eight delivered designs
  were run again through a fresh scaffold after the fix: all eight still pass (`retested_after_room_fix`).

## What the runs changed in the loop

- Before these runs the end-to-end runner scaffolded with no reader, so it never produced the function checks.
- 9 of the 22 designer turns on the first two jobs ended with a refused file read and no work saved. The designer is
  now told that a read outside its folder ends the turn; on the next eight jobs 0 of 81 turns were lost. I did not see
  the refused path, so the cause is inferred from the fix working.
- A second account that needed verifying burned ten turns and read as a failed design. That run is not counted; the
  loop now ends at once and says the designer did not run.

## A second judge, and what it showed

Gemini Neon was asked to find what the checks miss in two passing designs (shrink-sleeve tunnel, essential-oil still
mantle). The round was mostly spoiled by me: I cut the sketches and parts lists short to fit the prompt, and its main
findings (no mains fuse, no hardware cut-off, firmware incomplete) are false against the full files, which have all
three. So this is not an independent confirmation of the passes.

What it did lead to:
- **Alarm-only overheating.** The still mantle's client asked for "the buzzer alarm only" on overheating, so HS does
  not require a cut-off and does not judge the stuck-heater run. Its report showed a 112 C peak after a short run.
  Worked out from the declared figures, a stuck heater settles near 694 C on that mantle. HS's report now says that
  figure. The designer had added a 142 C thermal fuse of its own accord; HS neither asked for it nor checked it.
- **Fan drive.** The shrink tunnel drives a 4-pin server blower from an Arduino pin at its default 980 Hz; such fans
  expect 25 kHz. HS has no check for this. Unverified beyond the part's type.

## Cost

22 to 40 minutes a job (one took 102 while other work shared the machine). The ten together used about a quarter of
one Gemini account's weekly `agy` allowance.

## Limits

- Ten requests, one class of machine (one heater, one probe), one designer model, one author of requests.
- The designer could read HS's acceptance script for the job. It could not read the checks' library code.
- No designer run was repeated, so run-to-run variation is not measured.
- Fans, stirrers, displays and timers the clients asked for are named in the designs and not exercised. Timed steps
  ("warm up for 25 minutes then cut to idle") are listed as not checked.
- A pass is HS's own verdict. No second judge looked at these designs, and nothing has been built.
- The dough proofer's pass came after HS was changed because of that request; it is not a first-attempt pass.
