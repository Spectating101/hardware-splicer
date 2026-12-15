# Can a model write the test for this job? (15 Dec 2026)

HS's own suite (`../acceptance.py`) was written by the session that also ran the design loop. To find out whether
HS can write the test itself from a client's request, three Gemini 4 runs were given the same task and none of HS's
judging:

- `REQUEST.md`: the client's original text, the translation, the controller and the list of deliverables (the
  interface: file names, `machine.json` fields, the `PANEL` subcircuit's terminals, the serial commands). HS's
  reading of the control rules and every threshold were left out.
- `TASK.md`: write `acceptance.py` and a test plan; work out the rules and thresholds from the client's words and
  good practice; run the controller in HS's simulated ATmega2560 against a plant you write, and the panel in ngspice.
- HS's library (`src/`) and the briefs and suites of seven other jobs as worked examples. No simulators where they
  worked, so none of them could run a scenario before handing in.

| File | Written by |
|------|------------|
| `neon_suite.py` | Gemini 4 Neon (high), `agy` CLI, account a. It stopped before writing its test plan. |
| `hydrogen_b_suite.py`, `hydrogen_b_TEST_PLAN.md` | Gemini 4 Hydrogen (high), `agy2` CLI, account b |
| `hydrogen_skip_suite.py`, `hydrogen_skip_TEST_PLAN.md` | Gemini 4 Hydrogen (high), `agy3` CLI, account skip |

## How a suite is scored

A suite has to pass a design that works and fail designs that do not. `mutants.py` writes six copies of the
committed design, each with one planted fault: the limit not enforced, the queue resumed last-in first-out, a
resumed heater that no longer calls never released (the queue stalls), `SET MAX` answered but not applied, heaters
1 and 2 with each other's current sensor, and a quote over the client's NT$150,000. Run any suite on the design and
on each copy:

```
python projects/make-it-work/heater-panel/independent/mutants.py OUTDIR
PYTHONPATH=src python projects/make-it-work/heater-panel/independent/neon_suite.py <design_dir>
```

(needs arduino-cli, simavr's step harness and ngspice, see `tools.env`.)

## Round 1: the design as it was (commit a97522f5)

| Suite | Working design | Faults caught (beyond its failures on the working design) |
|-------|----------------|------------------------------------------------------------|
| HS's own, before this round | pass | 5/6: missed the swapped sensors |
| HS's own, after `a97522f5` | pass | 6/6 |
| Neon | 1 failure, real (below) | 5/6: missed the stalled queue |
| Hydrogen, account b | 21 failures | 3/6 (SET MAX, sensors, budget) |
| Hydrogen, account skip | 45 failures | 3/6 (SET MAX, sensors, budget) |

What the written suites found that HS's own had not tested:

1. **A welded contactor** (Neon and Hydrogen skip, independently, both in simulation). The firmware ignored current
   on a heater whose output was off, so a welded heater kept drawing while its place went to another: three heaters
   for over 5 s. Fixed in `50bc9c93`: current lasting 1.5 s after the output opened marks the heater `FAULT`, counts
   it while it draws, takes it out of the queue and reports `FAULT WELD n`; `test_procedure.md` test 8 checks it on
   site without mains.
2. **Queue jumping** (Hydrogen skip). A satisfied heater keeps its contactor closed; when its thermostat called again
   in the half second before the queue head resumed, it took the free place ahead of heaters already waiting. Fixed
   in `ebab9515`: it joins the back of the queue when others wait.
3. **Closed idle contactors** (both Hydrogen runs, by counting a closed contactor as a heater). Two satisfied heaters
   calling again together while two heat draw for one sense delay before the controller sheds them. HS's suite now
   has that scenario (`dcd823a1`): the design keeps 4 heaters for about 0.25 s, which is 1.45x the 50 A main breaker,
   far inside its no-trip region, and the suite judges a spike two over the limit by its length (0.5 s) instead of
   failing at the first sample.

Where the Hydrogen suites were wrong: both treat every closed contactor as load and fail a satisfied heater left
closed for 10-15 s as "blocking the queue". In this design an idle heater holds no place, so the rule fails a
working panel; with every test failing on that one rule they cannot tell the working design from the faulty ones.
Hydrogen skip also judged the current relay's release 0.4 s after a thermostat opens, before the relay (about 0.5 s)
can let go.

## Round 2: after the fixes

| Suite | Fixed design | Faults caught |
|-------|--------------|---------------|
| HS's own | pass | 6/6 |
| Neon | pass | 5/6: still misses the stalled queue |
| Hydrogen, account b | 21 failures | not scored again: the closed-contactor rule still fails the working design |
| Hydrogen, account skip | 43 failures | not scored again, same reason |

So of three tries, one (Neon) wrote a usable test from the client's words alone: it passes the working panel, fails
five of six faults, and found a real fault HS's own test had never looked for. The other two found real gaps too,
but each rested on one wrong rule that fails every design, which a test writer has to be checked for before its
verdict counts. The way to check it is this one: score the written test against a design known to work and planted
faults before trusting it on a new design.
