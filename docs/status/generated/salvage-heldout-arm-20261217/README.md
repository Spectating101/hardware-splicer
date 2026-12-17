# Held-out salvage run: the Tasker pick-and-place arm, 17 Dec 2026

This tests splicing on a job none of the salvage rules was tuned on. The job is a real request posted on Tasker (23 February 2026, budget NT$100,000): a horizontal three-axis arm that moves six parts past a column within 90 s.

Its simulation suite (`projects/make-it-work/planar-arm`) already existed and had passed an all-bought design. For this test the brief and suite were copied to `projects/make-it-work/planar-arm-salvage` and HS's salvage rules were added:
- salvaged lines must name a real donor part and pass the donor fit check;
- a bought part a donor could supply must say why it was bought;
- each donor's first tests must be in the test procedure;
- a salvaged stepper is taken at its worst until measured: at most 0.30 N m holding torque, at most the donor's lowest phase current (0.8 A), and at least 4.0 mH inductance.

## Suite check before the designer ran

- The original all-bought design fails. It has 7 bought lines of donor kinds with no reason, and joints that do not name their motor's parts-list line.
- The same design with a reason on each of those lines passes.
- A cheat variant fails on all 7 counts it was built to trip. In it, the J1 motor is relabelled as salvaged but keeps the new motor's 0.45 N m, 2.0 A and 2.6 mH.

## Run 1: 6 rounds, did not pass (`loop_log.run1.jsonl`)

The designer was Gemini 4 Hydrogen on the agy CLI (account skip, free). The judge was Opus 5.5, asked only on rounds that passed the suite.

By round 4 the design passed the suite. From then on it swung between two HS gates that contradicted each other. Two HS bugs caused this, not the design:

1. **The judge did not recognise tapped holes given by coordinates.** The fit check recognised a tapped hole declared by explicit coordinates (an extrusion's M5 end bore, a NEMA 17's M3 face holes). The judge's item builder only recognised named interfaces. It therefore showed the 3 mm and 2 mm placement pins as the mates' diameters, and objected that they do not match M5 and M3 screws.
2. **A misleading fit-check message.** When the designer switched to named interfaces and repeated the donor ID in each declaration, as the brief asks, the resolver rejected the extra key. The designer was told "the catalogue records no threaded feature at this interface" instead of the real reason.

A third rule bug turned up in round 1. "Joint housings" was read as an enclosure that a dead UPS case could supply, and so needed a reason to buy it.

Fixes, each with a test that fails without it:
- e209345b: a repeated donor that matches the parts-list line is accepted, a different one holds, and a declaration that cannot be resolved is reported as itself.
- adfe5e9d: the judge reads threads the way the fit check does.
- a8938bfb: joint, bearing and motor housings are not read as enclosures.

## Recheck after the fixes (`loop_log.recheck.jsonl`)

The round 6 design, unchanged, passes the suite and Opus's review with 0 objections (US$0.13).

The run is not a clean pass on its first attempt: the design was rechecked after HS was fixed. Neither the design nor the job was edited between run 1 and the recheck.

One review item changed between the two Opus calls: the "NEMA17-PILOT-SPACER". Its text describes a shaft sleeve with a 5.5 mm pilot clearance bore and a clamped 5 mm hub inside the reducer's wave generator.
- In round 6, Opus read it as a spacer that only slides over the shaft.
- In the recheck, it accepted it.

A clamped motor-shaft adapter into a harmonic reducer's wave generator is a normal arrangement, so the item is ambiguous rather than a clear miss.

Gemini Neon on the web (free), asked as a second judge on the same final design, also raised 0 objections on all 17 items.

## What the design is (`design/`)

**Salvaged from one broken Ender-3-class printer:**
- the three NEMA 17 steppers, run at 0.8 A;
- the 2040 and 2020 extrusions as the two links, bolted through their tapped M5 ends;
- the 24 V 14.6 A supply.

**Bought:**
- three CSF-17-50 harmonic reducers with integrated cross-roller bearings (NT$48,000 of the NT$69,772 in parts);
- DM542 drivers;
- an Arduino Mega;
- the SMC gripper, valve and regulator;
- machined plates and housings;
- screws.

**What the suite found in simulation:**
- Six parts moved in 88.4 s and 86.2 s from the two start poses, within 90 s. Joints run at 45 deg/s, slower than the all-bought design's 96 deg/s.
- 28.4 mm minimum clearance to the column.
- Torque at speed 7.95 N m against 1.37 N m needed at J1.
- Repeatability 0.08 mm, within the 0.1 mm limit.
- Quote NT$93,772 including 40 h of labour.

Salvage saved about NT$3,900 in parts against the all-bought design (NT$73,670). The reducers dominate the cost and no donor provides one.

**Not established:** prices are the designer's and unverified; nothing was built; the donor motors' real torque is unmeasured (the test procedure carries the donor first tests).

## Run 2: a stricter suite and two judges (18 Dec)

Reviews by ChatGPT and Gemini Neon pointed to two weaknesses, and both were turned into rules:

- **No cycle margin.** 88.4 s against a 90 s limit leaves 1.8%, and the simulation models neither friction nor stepper resonance. The simulated cycle must now finish within 85.5 s, a 5% margin. This rule applies to both arm suites; the all-bought design (77 s) still passes.
- **Unpriced salvage labour.** The quote now covers 2 h to strip each donor and 0.5 h to first-test each salvaged line, on top of the 40 h.

Under these rules the round-6 design fails on both counts (88.4 s; NT$24,000 left for labour against NT$26,400 needed).

The loop was run again from that design with both judges required: `--judge-model claude-opus-5-5+gemini-neon:a`, where every objection from either judge blocks.

- The designer met the stricter suite in round 1. It raised the joint speed to 60 deg/s and the acceleration to about 170 deg/s², and raised the quote.
- The Gemini judge could not start in that run, because of a path bug in the new code (fixed in 05c84215). Each round was therefore held, as a judge that cannot answer must be (`loop_log.run2.jsonl`).
- With the fix, the unchanged design passed the suite, Opus and Gemini with 0 objections (`loop_log.run2-recheck.jsonl`; Opus US$0.12).

| | Run 1 design | Run 2 design (`design-run2/`) |
|---|---|---|
| Cycle (two start poses) | 88.4 s / 86.2 s | 60.2 s / 58.8 s |
| Column clearance | 28.4 mm | 28.4 mm |
| Repeatability | 0.08 mm | 0.08 mm |
| Parts | NT$69,772 | NT$69,772 |
| Quote | NT$93,772 (40 h) | NT$96,172 (44 h) |

The torque check still passes at the higher acceleration, with less room: J1 has 7.95 N m at speed against 3.17 N m needed, 2.5× against the required 2×. J2 has 10× and J3 more. J1 is the joint to watch if the donor motors measure weak.
