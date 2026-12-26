"""What an agent looks up while it works: HS's tools and how-to pages, found by words, one at a time.

The tool list with every input is some 50 KB. Nobody reads that well, and it was put whole into each designer's folder.
"""
from __future__ import annotations

import math
import re
from pathlib import Path
from typing import Any, Callable

from . import agent_job as aj

POWER = """The supply (`power_budget`, `electrical/power_path.cir`) and what each rail carries.

- `power_path.cir` is an ngspice deck of the supply as built, with its real drops (diode, fuse, wire, converter) and its load. It measures
  `.measure tran vout_min MIN v(<rail>) FROM=.. TO=..` and `.measure tran vout_max MAX v(<rail>) ...`; the brief says which rail and within what.
- `power_budget`: `sustained_load_w` and `peak_load_w`; for a machine that runs on its own battery also `usable_energy_wh` and `boost_efficiency`.
- What each rail carries, in the parts list: the part that makes a rail says `"feeds": {"rail": "5V", "a": 1.0, "basis": "data sheet"}`, each part on it
  `"draws": {"rail": "5V", "a": 0.02, "basis": "..."}` (each piece, at its most; a list of them where a part is on two rails). A converter draws from one and feeds another.
  `hs-job check power` adds them up and names the rail that is short.
- HS holds each converter, driver and module to the volts it stands, at the highest voltage you accept from the supply (`works_to`), and the supply to the watts of `power_budget`.
  A supply says its volts and amps in `measure`, `select` or `feeds`; a converter HS does not know says its range in its item ("4 to 40 V in").
- A mains supply is used whole and shut. Its bare board fails the design.
- A pin of an Arduino gives 20 mA. What takes more hangs on a listed driver, transistor or relay board, named in the signal's `how` ("IRLZ44N in the fan's minus lead"); a load no signal names says
  `"driven_by": "<part number>"` on its line. Where nothing says, HS writes "not tested: how is X driven?".
- A surge diode (TVS): on its line `"clamp": {"rail": "24V", "v_max": 49.9, "basis": "..."}`, and on every part of that rail `"rated": {"rail": "24V", "v_max": 60, "basis": "..."}`.
Tools: `hs_energy_budget`, `hs_battery_runtime`, `hs_circuit_acceptance`, `hs_fet_switching_loss`.
"""
WIRING = """Which pin goes to which (`connections` in machine.json), held to what each board stands.

- `"connections": [{"from": "ESP32-S3 GPIO9", "to": "MAX3232 RX"}, {"from": "HC-SR04 ECHO", "to": "ESP32-S3 GPIO5", "through": "1 k"}]`: the part as your parts list calls it, then the pin as the board prints it.
  `through` only where a resistor stands in the line. Write supplies and grounds too: `{"from": "MAX3232 VCC", "to": "ESP32-S3 3V3"}`. A table in the guide with the columns From and To is read the same way.
- Two of one part: put a word before it, "turn TMC2209 STEP" and "tilt TMC2209 STEP".
- HS knows the pins of some 80 boards. `hs-job use hs_part_signal '{"query": "MAX3232"}'` shows what it knows of one, with the source.
- `hs-job check wiring` then finds a level too high or too low for a pin, two outputs on one wire, a missing pull-up, diode or common ground, more current than a pin gives, and a setting nobody named: a stepper driver's
  current above all (write the volts at VREF, where to measure them, and that it is done before the motor runs).
- For a board HS does not know, write what its paper says on its line, and HS holds the wires to that: `"pins": [{"name": "3", "dir": "out", "gives": 9, "low_v": -9, "basis": "maker's guide, page 82"}, {"name": "2", "dir": "in", "stands": [-25, 25]}]`.
  `dir`: power_in, power_out, ground, in, out, io, open_drain, analog_in, analog_out; `needs_v`, `makes_v`, `gives`, `stands` in volts.
"""
MODEL = """The 3D model, `design/cad/assembly.step`: the whole machine in use, with what it acts on.

- While parts still change: a sketch with `hs_machine_model` from a written list (`hs-job tools show hs_machine_model` has the form). The page calls it a sketch.
- The finished model is yours: a CadQuery or build123d script, `design/cad/build_model.py`, that writes `assembly.step` and beside it `assembly.parts.json`:
  `{"model": "assembly.step", "made_by": "design/cad/build_model.py", "parts": [{"name": "box", "bom": "BOX-1", "from": "made", "count": 1, "box_mm": [x0, y0, z0, x1, y1, z1]}]}`; body names are the part names. Never type STEP by hand.
- Holes a person drills stand in one file, `design/drilling.json`, written by the same script that draws them:
  `{"schema": "hs.drilling.v1", "of": "BOX-1", "holes": [{"for": "BAN-1", "what": "red banana socket", "face": "front", "across_mm": -40, "up_mm": 20, "d_mm": 8}]}`. `face`: front (-y), back, left (-x),
  right, floor, lid. `across_mm` counts from the middle of the face, to the right as one looks at it from outside; `up_mm` from its bottom edge (floor and lid: from the middle, to the back).
  `hs-job holes` writes the guide's table from it. HS measures the holes in the STEP file and holds all four against each other: sheet, model, parts list (`hole_mm` on a line), guide.
- Bought and salvaged parts come from `hs_part_model` ({"find": ["a line of your parts list", ...]} names the kind for each). A part that is missing, or only a plain box or
  cylinder, fails, unless `plain` gives the reason it really is one.
- `moves` names what moves; `poses` says where it is at the other end of its travel and wherever parts come closest. HS looks for clashes and loose parts in every one.
- Made parts get rounded edges, seams, fixings and a colour for each material. Never draw a part as more finished than the design is.
- `hs-job check fit model` says which two parts overlap, where and by how much, and what nothing holds. `hs-job picture` makes a picture to look at, from the front left and a little above: the front of the machine faces -y, and a wall behind it stands at +y. Look at it.
"""
RULES = """Rules: what the machine must do, written from the request before anything is designed.

Write them yourself, or have a fresh sub-agent do it (better: it does not know the design you have in mind). Save the JSON and give it to
`hs-job new FOLDER "..." --rules FILE` or `hs-job change --rules FILE`. HS keeps only rules whose quote, figures and times are in the request, and says what it left
out and why. `hs-job new ... --reader` asks a model through the owner's signed-in browser instead.

"""
DISPUTE = """When a test of HS is wrong.

`hs-job dispute r3 "why"` writes `disputes/D1/case.md`: the client's words, HS's rule, the moments of the test and what was measured, and your reason. Give that file, and nothing else,
to a reader who did not design this; hand in its JSON with `hs-job ruling D1 FILE --by "who"` (or `--ask`: HS asks the best reader it can reach). Then:
- *design wrong* or *cannot tell*: the failure stands. If the words really allow both, ask the client and use `hs-job change`.
- *test wrong*: the test goes, and what it covered is "not tested", never "passed", unless the reader wrote a corrected rule from the client's words; that one is run like any other.
It is shown with the result for as long as it counts. Two readings of one test and it is settled. A figure HS assumed itself (the brief says which) is disputed by its name.
"""
REVIEW = """The reading by somebody who did not design it. Worth most of all HS's checks: it finds what no test looks for.

`hs-job review` writes `reviews/R1/pack/` and `prompt.md`. Give a fresh sub-agent the one line it prints. Do not tell it what you worry about, or what you think is fine. Save its whole answer and
hand it in: `hs-job reading ANSWER.md --by "a fresh Claude sub-agent"`. For each finding: look in your files first; it can be wrong. Then `hs-job answer R1-2 mended "what changed"` or
`hs-job answer R1-2 no-fault "why, with the figure"`, or `left-open "..."` where it is true and stays: it then goes with the design as an open point. Run the suite again, then `hs-job review` once more: the second reader goes through your answers. Reviewed means: read as it is now, nothing blocking open.
"""
FORM_NONE = "HS has no figures of real products of this kind. Find two or three yourself, say in design/form.md which one the design follows, where its figures come from, and what it gives up. Then look at the picture.\n"


def _world(job: Path | None) -> str:
    from . import behaviour_checks as bc, function_checks as fc

    spec = (aj.load(job / aj.SPEC) or {}) if job else {}
    if spec.get("class") and spec["class"] != bc.CLASS:
        return fc.brief_section(spec)
    return "How the firmware meets the world.\n\n" + bc.HOW + "\n`machine.example.json` in the job folder has all the names filled in. Keys in a matrix and cables that come out: `hs-job help keys`.\n"


def _rules(job: Path | None) -> str:
    from . import behaviour_reader as br

    form = br.PROMPT.split("=== REQUEST ===")[0].replace("{{", "{").replace("}}", "}").replace("Below is a request from a client who wants a machine built. ", "")
    return RULES + form.strip() + "\n"


def _parts(job: Path | None) -> str:
    from . import prompt_to_job as ptj

    text = "The parts list, `bom` in machine.json.\n\n- " + "\n- ".join(s.strip() for s in ptj.PARTS_HOW.replace("Follow Hardware Splicer's priority order: ", "Order: ").split(". ") if s.strip()) + "\n"
    spec = (aj.load(job / "job_spec.json") or {}) if job else {}
    donors = [d for d in spec.get("salvage_donors") or [] if isinstance(d, dict) and (d.get("device") or d.get("donor"))]
    if donors:
        text += "\nDonors HS thinks of for this request (`hs_junk_lookup` has the rest):\n" + "\n".join(
            f"- {d.get('device') or d.get('donor')}: " + ", ".join(str(p.get("key") if isinstance(p, dict) else p) for p in d.get("provides") or d.get("covers") or []) for d in donors[:5]) + "\n"
    return text


def _form(job: Path | None) -> str:
    from . import form_check

    spec = (aj.load(job / "job_spec.json") or {}) if job else {}
    if not spec.get("form"):
        return FORM_NONE
    return form_check.brief_section(spec["prompt"], kinds=spec["form"]["kinds"], limit_mm=spec["form"].get("limit_mm"))


def _keys(job: Path | None) -> str:
    from . import behaviour_checks as bc

    return bc.HOW_KEYS


def _owned(job: Path | None) -> str:
    from . import owned_parts
    from .junk_catalogue import catalogue

    if job and (job / "owned.md").is_file():
        return (job / "owned.md").read_text(encoding="utf-8")
    things = aj.load(job / owned_parts.FILE) if job else None  # a job from the app has the list and not the page
    if isinstance(things, dict) and things.get("things"):
        return owned_parts.brief(things, catalogue()).strip() + "\n"
    return "This job names nothing the person owns.\n"


def _faults(job: Path | None) -> str:
    from .machine_agent_loop import FAULTS

    return FAULTS.read_text(encoding="utf-8")


def _board(job: Path | None) -> str:
    return ("A circuit board, only where the design needs one (a perfboard with a wiring table needs none).\n\n`hs_component_board` draws and lays it out from a parts-and-nets list (`hs_lint_board_design` first), `hs_krt_route` or `hs_route_copper` "
            "routes it, `hs_review_kicad_schematic` reads it, `hs_circuit_explain` says what each component does there: one that is told otherwise than you meant it is wired otherwise. Any .kicad_pcb under design/electrical/ must be routed, with no rule or connection error, its controller able to start, and its parts in the parts list.\n")


SIZES = """One file of pieces and sizes, `sizes.json` at the top of the design, so that a changed figure travels: `hs-job set ring.bore=155`.

HS makes from it the 3D model, drawings with sizes (drawings/), the cutting list and cutting files (cut/: DXF for sheets, STL and STEP for printed pieces), the lines of the parts
list that hang on a size, the marked figures in the guide, and the checks. Any folder with a sizes.json will do; no job needed. A design is taken over piece by piece: what is not
in the file stays as it is in the design's own model, and HS lists it.

- `sizes`: {"ring.bore": {"is": 145, "unit": "mm", "what": "turning ring, hole", "from": "page"}, "spacer.d": {"is": "=ring.bore - 2", "what": "spacer, outside"}}. A figure, or a formula
  that begins with "=". `from`: page, measured, chosen or guess. Formulas know + - * / ( ), min, max, round, ceil, floor, sqrt, hypot, sin, cos, tan and their inverses (degrees),
  belt_apart(length, teeth, teeth) and belt_length(apart, teeth, teeth) for 2 mm teeth.
- `materials`: {"ply6": {"what": "Plywood 6 mm", "t": 6, "g_cm3": 0.65, "by": "laser", "sheet": [900, 600], "colour": "#c79a5e", "surface": "wood"}}. `by` (laser, router, saw, shop) puts its
  pieces on the cutting list; `t` is held against what is drawn; without `by` it only weighs. `"bent": true` for a sheet bent round something.
- `groups`, `pieces`: as in hs_machine_model (hs-job tools show hs_machine_model); any number may be a formula, any text may name one in braces: "belt {turn.belt} mm". A piece says further
  `what`, `of` (its material), `replaces` (names in the old model it takes the place of), `places` (all of them, instead of at and copies), `print: true`, `cut_to` [long, wide, thick]
  for sticks and bent sheets, `kg`, `note`, `shown` (a plainer shape for the model where the real one has thousands of faces). Lists of places: {"around": {"n", "d", "from"?, "step"?, "at"?, "z"?}},
  {"around_long": {"n", "w", "d", ...}}, {"teeth": {"n"}} (the outline of a 2GT pulley).
- `model`: {"over": "old.glb", "to": "new.glb", "drop"?: [names]}. `moves` and `leave_out`: as in hs_travel_check.
- `near`: [{"says", "between": [names], "and": [names], "least": 4, "move"?, "from"?, "to"?, "name"?}]: how close they come, as a figure. `must`: [{"says", "is": "=...", "least"?, "most"?}].
  `belts`: [{"name", "length", "teeth": [240, 20], "apart", "slack"?, "sold"?: [lengths]}]. `tip`: the spec of hs_tip_over; the pieces' weights come from the file, others go under `also`.
  `may_touch`: [{"a", "b", "why"}].
- `views`: [{"name", "title", "look": front, back, left, right, top or below, "cut_at"?, "at"?: {move: how far}, "window"?, "show"?, "leave_out"?, "dims": [{"of", "along": "u" or "v", "side"?, "says"?}
  or {"from", "to", "along", ...}], "marks": [{"of" or "at", "says"}]}]. u runs to the right on the paper, v up.
- `lines`: [{"part": "how the line begins", "name", "qty", "unit_ntd", "price", "link", "seen_on", "note", "good_while": {"turn.belt": 610}}]. A price holds only while `good_while` does; otherwise it
  becomes an estimate, and the page goes. Known here and in texts besides the sizes: cut.ply6.m2, .rect_m2 (their rectangles), .m, .pieces, .sheets, weight.kg, tip.push_n, tip.push_kg, tip.slope, near.<name>, parts.total, parts.estimated.
- `texts`: files with marks: `<!--=ring.bore-->145<!--/=-->`, `<!--=turn.apart:0-->`, `<!--=parts.total:,-->`, and the tables `<!--=table parts-->`, `<!--=table cutting-->`.

`hs-job set` with no figure makes everything again. The answer says what changed, what no longer fits, which sentences still name the old figure, and which pictures show the sizes before.
A project whose sizes changed after it was tried or read says so and is unfinished until that was done anew (then delete `tried_with`)."""


def _worth(_: Path | None) -> str:
    from .worth_case import FORM

    return FORM


TOPICS: dict[str, tuple[str, Callable[[Path | None], str]]] = {
    "rules": ("writing down what the machine must do, for HS to test", _rules),
    "world": ("function.behaviour: pins, sensors, states and flows the firmware is run against", _world),
    "keys": ("keys in a matrix, shift registers, cables that come out, two controllers", _keys),
    "parts": ("the parts list: prices with links, estimates, salvage, measurements", _parts),
    "worth": ("what a thing is worth: cost, what a finished one fetches, who wants it, hours, and HS's verdict", _worth),
    "owned": ("what the person owns, and how a design may use it", _owned),
    "power": ("the supply deck, the power budget, what each rail carries, surge diodes", lambda _: POWER),
    "wiring": ("which pin goes to which, and what each board's pins stand", lambda _: WIRING),
    "model": ("the 3D model, positions, clashes, pictures", lambda _: MODEL),
    "form": ("size and shape beside real products", _form),
    "board": ("a circuit board", _board),
    "sizes": ("one file of pieces and sizes, so that a changed figure reaches model, drawings, cutting files, list and guide", lambda _: SIZES),
    "dispute": ("when a test of HS is wrong", lambda _: DISPUTE),
    "review": ("the reading by somebody who did not design it", lambda _: REVIEW),
    "faults": ("defects found in earlier designs, to check yours against", _faults)}


def topic(name: str, job: Path | None = None) -> str:
    name = name.strip().lower()
    if name not in TOPICS:
        raise aj.JobError(f"no help on {name!r}; there is {', '.join(TOPICS)}")
    return TOPICS[name][1](job)


# words people use and the words the tools use
_ALIKE = [set(w.split()) for w in ("price cost shop buy ruten pchome lcsc source link", "clash overlap collision interference fit loose", "salvage donor junk scrap reuse old broken dead discarded", "pcb board schematic circuit kicad", "3d model cad step assembly", "firmware sketch arduino code program",
                                   "strength stress strong bend load fem", "battery runtime energy", "wire wiring harness cable", "bracket plate mount", "chip marking part identify", "motor drive actuator", "similar product exists prior art", "worth sell resale demand profit market verdict value", "fold hinge clamshell", "route track copper trace")]


_IDLE = set("a an the of to in on for from with and or is are this that it my me do does how what which can will i two one some any find need want look up part thing use hs".split())


def _terms(text: str) -> set[str]:
    return {w.rstrip("s") for w in re.findall(r"[a-z0-9]+", text.lower()) if len(w) > 1 and w.rstrip("s") not in _IDLE}


def find(words: str, most: int = 8) -> list[dict[str, str]]:
    """The tools and help pages that fit the words, best first: name and what it does in a line."""
    from . import engineering_toolbelt as tb
    from .machine_agent_loop import ALLOWED_HS_TOOLS

    asked = _terms(words)
    wide = {w.rstrip("s") for group in _ALIKE for w in group if asked & {x.rstrip("s") for x in group}} - asked
    pages = [(name, says, _terms(name.replace("_", " ")), _terms(says)) for name, says in
             [*((n, tb.TOOLS[n].description) for n in ALLOWED_HS_TOOLS), *((f"help {n}", says) for n, (says, _) in TOPICS.items())]]
    rare = {w: math.log(1 + len(pages) / (1 + sum(w in inside or w in body for _, _, inside, body in pages))) for w in asked | wide}  # "part" is in half of them and says little
    rows = []
    for name, says, inside, body in pages:
        score = sum(rare[w] * ((4 if w in inside else 0) + (2 if w in body else 0)) * (1 if w in asked else 0.35) for w in rare)
        if score > 0:
            rows.append((score, name, says))
    rows.sort(key=lambda r: (-r[0], r[1]))
    return [{"name": n, "does": s if len(s) <= 170 else s[:167].rsplit(" ", 1)[0] + "..."} for _, n, s in rows[:most]]


def show(name: str) -> str:
    from . import sdk_tools
    from .machine_agent_loop import ALLOWED_HS_TOOLS, tool_entry

    name = name.strip()
    name = name if name.startswith("hs_") else f"hs_{name}"
    if name in sdk_tools.WITHDRAWN:
        raise aj.JobError(sdk_tools.sent_on(name)["error"])
    if name not in ALLOWED_HS_TOOLS:
        near = find(name.replace("_", " "), 4)
        raise aj.JobError(f"no tool {name}" + (f"; near it: {', '.join(r['name'] for r in near)}" if near else ""))
    return "\n".join(tool_entry(name)) + f"\nCall it in a job folder: hs-job use {name} '{{...}}' (or @file.json). Paths are relative to the job folder; what it makes goes under design/.\n"


def use(path: Path | str, name: str, args: dict[str, Any]) -> dict[str, Any]:
    """One HS tool on this job, as the designers inside HS call it, but in the folder itself and not on a copy."""
    import time

    from . import machine_agent_loop as al, run_cache
    from .agent_job_checks import use_cache

    job = aj.folder(path)
    use_cache()

    class Here(al._Run):
        def __init__(self) -> None:
            self.job = self.ws = job
            self.judge = self.tools = self.verdict = None

        def close(self) -> None:
            pass

    began, before = time.time(), {p: p.stat().st_mtime_ns for p in (job / "design").rglob("*") if p.is_file()}
    out = Here().call({"tool": "hs_tool", "name": name if name.startswith("hs_") else f"hs_{name}", "args": args})
    made = [p.relative_to(job).as_posix() for p in sorted((job / "design").rglob("*")) if p.is_file() and before.get(p) != p.stat().st_mtime_ns]
    if "error" in out and "not allowed" in str(out["error"]):
        show(name)
    aj.note(job, f"use {name}", time.time() - began, ok=bool(out.get("ok")), kept=run_cache.used["kept"])
    return {**out, **({"files_written": made} if made else {})}
