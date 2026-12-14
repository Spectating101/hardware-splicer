# Independent check of the pump PLC design (15 Dec 2026)

HS's own suite was written by the same session that ran the design loop, so a pass there proves less than it
looks. Here a different model (Gemini 4 on the web; Neon failed, Hydrogen answered) judged the design without
seeing HS's suite or HS's program:

1. **Blind test.** Gemini was given only the requirements (the brief without HS's suite) and the plant physics
   (pump curves, tank, orifice demand; HS's judge thresholds and scenarios removed), and wrote its own 18
   scenarios and checker (`gemini_suite_v1.py`).
2. **Self-adjudication.** HS's design passed 5/18 and a hand-written reference design 6/18. The failures went
   back to Gemini with the designs labelled A and B and not identified. It ruled on each failure kind as "program
   wrong" or "test wrong", quoting the brief, and returned `gemini_suite_v2.py`.
3. **Code review.** Separately, Gemini reviewed HS's `plc/main.st`, `plc_io.md`, `params.md`, `wiring.md` and
   `machine.json` against the brief for anything that would hurt someone, damage equipment or lose production.

Run: `PYTHONPATH=src python projects/make-it-work/pump-alternation-plc/independent/run_independent.py <suite.py>
<design_dir> [<design_dir> ...]` (needs matiec, see `tools.env`). `probe_suite.py` is not a pass/fail suite: it
measures pressure range, time under the band and 60 s restart violations across set pressure and draw, and the peak
when a full draw at 4.5 bar stops dead. The `*.results.json` files hold the last run: `before_design` is the design
at commit 5758d37f, before the loop's fix; `design` is the committed one.

## Blind test result

| Suite | HS design before | HS design after the loop | Reference design |
|-------|------------------|--------------------------|------------------|
| v1, as written blind | 5/18 | 3/18 | 6/18 |
| v2, after Gemini's own ruling | 14/18 | 9/18, every failure ruled "test wrong" (below) | 8/18 |

Gemini ruled five failure kinds "test wrong", each with the brief's words:

- flow-balance staging rules ("at least 2 pumps for 10 m3/h"): the plant has no flow sensor and the brief's
  criterion is the set ± 0.8 bar band, which the 100 L tank is there to hold;
- its check mutated the low-water window while looping, inventing "still running during low water" failures after
  the water was back, and required the alarm to clear before a valid rising-float debounce could;
- fault checks applied at the very step of a power cut, when a cold-restarted PLC necessarily has every output off;
- the 2 s start gap applied across a power cut;
- its bleed-down window after a lowered set pressure ignored pump coast-down and closed before the tank had drained.

It ruled two kinds "program wrong", both in HS's design before the fix: four restarts of the same pump 41-56 s
after its last start (at a 2.0 bar set pressure, after a breaker trip, after the water came back, and when the
sensor wire broke), and the pressure dipping to 1.16 bar against a 1.2 bar floor at a 2.0 bar set pressure.

After the loop's fix, all nine remaining v2 failures are the pressure still under set - 0.8 bar at the exact
instant Gemini's 25 s windows close, after a cold start from 0 bar or after the water returns. The lower
precharge puts more water into the tank before the header reaches pressure: from 0 bar to 3.2 bar takes 15-28 s
(11-24 s before). Asked to rule on this blind, Gemini answered that the 25 s windows "are my own test-suite
allowances; the brief specifies no time limit to fill and pressurize an empty header from 0 bar", that a 28 s fill
from empty "is acceptable to a competent integrator", and that the 1.4 bar precharge "is the right engineering
trade-off". HS's suite allows 30 s from a cold start and 60 s after the water returns.

## Code review, each finding checked

| # | Gemini's finding | Checked against | Verdict |
|---|------------------|-----------------|---------|
| 2 | "Pass 2" restarts a pump inside its 61 s lockout whenever the pressure is 0.45 bar under the set pressure | `main.st` (the override block) and the traces | **Real**, breaks "never restart the same pump within 60 s". It also hid #3 |
| 3 | The 2.2 bar precharge leaves too little drawdown | Probes across set pressure and draw | **Real, but the opposite fix.** With the override removed, at a 2.0 bar set pressure the cut-in (1.65 bar) is below the precharge, the tank holds no water and the pressure falls to 0 bar for 20 s at a time. Gemini's 3.4 bar would make that worse; a precharge below the lowest cut-in (1.4 bar) is what works |
| 8 | The lead pump index advances on every start, including lag starts | `main.st` and a full-draw-then-light scenario | **Real**: after a three-pump spell the same pump starts first twice |
| - | (found in the traces, not the review) a pump starts on the broken-wire reading before the 300 ms fault debounce | Scenario 14's trace | **Real**: 0 V reads as no pressure, pump 1 starts for 0.3 s |
| 4 | The header can pass 5.0 bar at a 4.5 bar set pressure when a full draw stops dead | Probe: three pumps at 16 m3/h, demand to 0 | **Not reproduced**: peak 4.857 bar before, 4.849 after. The plant switches contactors instantly, so the 0.14 bar margin is not proof against contactor drop-out time on the real panel. The reference design reaches 5.25 bar here |
| 1 | No emergency stop or hand-off-auto selector; a reset breaker can restart its pump unattended | Brief | Outside the brief (it says only "left out until it is reset"); good practice for the quote, not tested |
| 5 | No relief valve against a welded contactor dead-heading at 5.9 bar | Brief | Mechanical, outside the panel's scope; belongs in the quote's exclusions |
| 6 | ISPSoft will not bind `AT %` addresses on its own; `D1115` analog mode never written; terminal named `VI-` not `VI0-` | Delta manuals not yet read | Unverified; the ISPSoft compile check will answer the first |
| 7 | Unfused 24 V to field sensors; a chafed float cable takes down the whole supply | Wiring | Good practice, not tested |
| 9 | Shihlin MPCB aux terminals are `13-14`, not `x1-x2`; upsize contactors | Shihlin catalogue not read | Markings unverified. An 11 A AC-3 contactor for an 8.5 A motor at under 60 starts an hour is within rating |
| 10 | Panel entries below 200 clamp silently to 2.0 bar; one alarm lamp for five faults | Brief | The clamp follows the brief's range; diagnostics are good practice |
| 11 | `wiring.md` gives branch wire as "2.0 mm² (14 AWG or 3.5 mm²)" | `wiring.md` | **Real, documentation**: ambiguous size |

## What changed

The real gaps became seven scenarios and two checks in `../acceptance.py` (13 scenarios in all): a 2.0 bar and a
4.5 bar set pressure under steady draw, a full draw at 4.5 bar that stops dead, a breaker trip with a light draw,
a short low-water spell, the sensor wire breaking while the pressure falls, and a full-draw spell followed by a
light draw; no pump may start once the reading is invalid, and the first pump of each start from idle must change
unless every other healthy pump is still locked out. HS's design failed them for exactly the defects above; a
hand-fixed copy (no override, lead index moved only on a start from idle, no start on an invalid reading, 1.4 bar
precharge, a wider band) passed all 13, so they can be met; a hand-written reference failed them too (5.00 bar, the
first pump repeated).

The design loop then passed all 13 in one round. It deleted the override and added a second lockout guard (a pump
must be at least 60.5 s from its last start), moved the lead index only on a start from idle, blocked starts while
the reading is out of range, set the precharge to 1.4 bar with a commissioning note that it covers the whole 2.0 to
4.5 bar range, and widened the band (cut-out set + 0.62 bar, capped at 4.76). It also ignores, for one scan, any
reading more than 0.25 bar from the last: harmless, but not something the brief asked for. Across set pressures 2.0
to 4.5 bar and draws 1 to 10 m3/h it holds the band with no 60 s violation (`probe_suite.results.json`).

Not checked: the advisory items above (emergency stop, relief valve, field fusing, terminal markings, ISPSoft
address binding); contactor drop-out time against the 5.0 bar ceiling.
