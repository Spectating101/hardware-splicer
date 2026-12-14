# Independent check of the hydrogen PLC design (15 Dec 2026)

HS's own suite was written by the same session that ran the design loop, so a pass there proves less than it
looks. Here a different model (Gemini 4 on the web; Neon failed, Hydrogen answered) judged the design without
seeing HS's suite or HS's program:

1. **Blind test.** Gemini was given only the requirements (the brief without HS's suite) and the plant model,
   and wrote its own 21 scenarios and checker (`gemini_suite_v1.py`).
2. **Self-adjudication.** Both HS's design and a hand-written reference design passed 6/21. The failures went
   back to Gemini, with the designs labelled A and B and not identified. It ruled on each failure kind as "program
   wrong" or "test wrong", quoting the brief, and returned `gemini_suite_v2.py`.
3. **Code review.** Separately, Gemini reviewed HS's `plc/main.st`, `plc_io.md`, `sequence.md` and
   `machine.json` against the brief for anything that would hurt someone, damage the stack or lose production.

Run: `PYTHONPATH=src python projects/make-it-work/hydrogen-control-plc/independent/run_independent.py <suite.py>
<design_dir>` (needs matiec, see `tools.env`).

## Blind test result

| Suite | HS design | Reference design |
|-------|-----------|------------------|
| v1, as written blind | 6/21 | 6/21 |
| v2, after Gemini's own ruling | **21/21** | 19/21 |

Gemini ruled three failure kinds "test wrong", each with the brief's words:

- its steady-current window started at the load change and ignored warm-up (half current below 50 °C) and the
  2 %/s ramp;
- it counted the outlet valve and the oxygen vent moving during the stop ramp as "depressurising early", although
  gas is still being made and the oxygen side must track the hydrogen side;
- it allowed 0.35 s for current to fall after flow loss; the brief allows 1 s, and the rectifier decay alone takes
  about 0.23 s.

That loosening was checked against HS's traces, not taken on trust: HS reaches 120 A at 216 s and holds it, and
cuts the rectifier about 0.25 s after flow is lost.

Gemini ruled one kind "program wrong", and it was in the **reference**, not HS: no alarm when the low-low level
switch opens while idle. v2 also found a second reference defect: the panel shows a load in use of 0 % when the
operator sets 0, instead of the minimum load the reference actually runs.

## Code review: 11 findings, checked one by one

Each finding was checked against the program text, Delta's manuals or a simulation run.

**Real, confirmed in the code (none is covered by either suite):**

- *Broken-wire threshold.* The brief says "below its 4 mA live zero"; the program trips only below 2 mA
  (`< 0.5 V`). A transmitter that fails low at 2 to 3.8 mA (the NAMUR NE 43 failure band) reads as 0 % instead of
  tripping, which matters most for the hydrogen-in-oxygen analyser and the enclosure detector.
- *Hardwired stop invisible to the program.* `K_SAFE` has no feedback to the PLC (X4–X7 are spare). After an
  E-stop the program stays in RUN with the rectifier enable and the current set point held; pressing the door
  reset re-energises `K_RECT` onto that set point with no purge and no ramp.
- *No fault reset.* `fault_latched` is cleared only at power-up, so after any trip the only way back is to cycle
  the PLC's power. Related: there is no power-up blanking time, so a transmitter still booting at 0 mA latches a
  fault on the first scan.
- *I/O list incomplete.* `plc_io.md` gives "D9900+" for every DVP06XA-E2 channel instead of naming the registers.

**In the code but unreachable:** the make-up pump restarts on the next scan after its 50 s cap if the level is
still at or below 46 %. For that to happen the level must not have risen over 50 s of pumping, but the program's
own water-failure check shuts down first if it has not risen 0.3 % in the first 10 s. With the water at a third of
its flow at full load, the pump runs 50 s, rests until the level falls back to 46 % and runs again; the longest
run at normal flow is 18 s.

**Good practice, not a breach of the brief:** a trip on pressure difference over 0.3 bar or on high pressure (the
brief asks to hold them, and a stuck vent is not modelled); confirming that nitrogen actually flowed during the
purge (no such sensor is in the equipment list); coupling the two vents during depressurisation; and a high-level
alarm above 80 %.

**Wrong or not shown:**

- Overpressure when STOP comes during pressurisation: stopping at 90, 120, 150, 170, 190 and 210 s at full load peaks
  at 7.71 bar with a 0.26 bar difference (`probe_suite.py`); the vent assist at 8.7 bar is never needed.
- "Module outputs need TO instructions; D9900+ holds inputs only": Delta's ES2/EX2 programming manual (M1183,
  D9900–D9979) shows the right-side module mapping carrying a DA module's output values, and it is on by default
  on ES2/EX2. The exact layout for the DVP06XA-E2 is not shown there and still needs ISPSoft to confirm.
- The REAL cooling-dwell accumulator "freezing after 72 h": it freezes only past about 145 h, at a value far above
  the 11 s dwell, so the check still passes.
- Timing by scan count (`+ 0.02` per scan): the brief fixes a 20 ms cyclic task, so this meets it; on a real DVP
  it needs the fixed scan time set (M1039/D1039), which belongs in the I/O notes.

## What this settles

The behaviour HS was asked for holds up under a test it did not write: 21/21 on an independent suite, against
19/21 for the hand-written reference. The independent review found four real gaps, all outside what either suite
exercises: fail-low transmitters, the safety relay's feedback, fault reset (with power-up) and the register list.
(The pump finding turned out unreachable on a closer look; see above.) They are now in the suite: a safety relay
input and its emergency-stop scenarios, RESET from the panel, transmitters failing low at 3.2 mA, transmitters
starting after power-on, a slow water supply, and named registers in the I/O list. HS's design fails them; a
hand-fixed copy passes all 23 scenarios, so the tests can be met. The design loop then fixed HS's design in 2
rounds; it passes all 23, and Gemini's blind suite still 21/21.
