"""The splice map where a design is made: a few hundred words about an owned device for whoever designs, and the parts list held to what a module needs.

A line of the parts list that takes something out of a device with a map says which ``modules`` it takes, what it ``leaves_out`` of a device it keeps
running, and by what each need is ``meets``. A need nobody meets, a supply that does not fit, or a device that is known to stop without what is left
out fails the design. What the map does not know, or only reasons, is said beside the result with its cheapest test and never counted as shown. A line
that names no modules is judged as before, by the donor catalogue, and it is said that its needs were not looked at.
"""
from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

from . import splice_ask, splice_facts
from .suite_failure import failure

MOST_WORDS = 460
BY_A_PART = ("power", "signal", "its own board")
ORDER = splice_ask.VERDICTS
MAINS = re.compile(r"\b(?:mains|wall|110 ?V|socket outlet)\b", re.I)
HOW = ("For a device with a map, a line also says `\"modules\": [\"display\", \"main_board\"]` (what it takes, by the ids above), `\"leaves_out\": [\"battery\"]` where the device is kept running without something, and "
       "`\"meets\": [{\"module\": \"main_board\", \"need\": \"power\", \"by\": \"BUCK-1\", \"v\": 5, \"a\": 3, \"how\": \"USB-C plug\"}]`: one row for each need the modules do not meet for each other; `by` is a part number of the "
       "list (for firmware, cooling, antenna and mechanical, words will do). HS compares volts and amps with the map and fails a need nobody meets. What the map calls not known goes into design/test_procedure.md with its test, first.")


def _figures(figures: dict[str, Any] | None) -> str:
    return ", ".join(f"{k} {'-'.join(f'{x:g}' for x in v) if isinstance(v, list) else format(v, 'g')}" for k, v in (figures or {}).items() if not k.endswith("ntd"))


def _short(text: Any, words: int) -> str:
    """The first sentence, or as many words as fit."""
    said = str(text).split()
    first = re.split(r"(?<=[a-z0-9)][.;]) ", " ".join(said))[0].rstrip(".;")
    return first if len(first.split()) <= words else " ".join(said[:words]).rstrip(",;:") + "..."


def brief(device: str, tool: str = "hs_splice_map") -> str:
    """What HS knows of the inside of a device, for a designer: modules and needs first, then what it runs without, splices, tests. Empty without a map."""
    m = splice_ask.for_donor(device)
    if m is None:
        return ""
    proof = lambda row: splice_ask.proof(m, row["evidence"])["rests_on"]  # noqa: E731
    parts = [(f"**{m['made_by'][0].upper()}{m['made_by'][1:]}.** " if m.get("made_by") else "") + f"HS's map of `{m['id']}` (seen on {', '.join(e['model'] for e in m['examined'][:4])}; the one in hand may differ). All of it, with sources: `{tool}` {{\"device\": \"{m['id']}\", \"modules\": [...]}}.", "", "Modules:"]
    shut = [x for x in m["modules"] if x.get("stays")]
    useless = [x["id"] for x in m["modules"] if x["alone"] == "no" and x not in shut and not any(x["id"] in s["keep"] for s in m["splices"])]
    for x in m["modules"]:
        if x["id"] in useless or x in shut:
            continue
        needs = "; ".join(f"{n['what']}{' by ' + n['by'] if n.get('by') else ''}{' (' + _figures(n['figures']) + ')' if n.get('figures') else ''}" for n in x["needs"])
        parts.append(f"- `{x['id']}`: {_short(x['function'], 14)}. Elsewhere: {x['alone']}." + (f" Needs {needs}." if needs else ""))
    if shut:
        parts.append(f"- NEVER opened, taken out or joined to: {', '.join(f'`{x['id']}`' for x in shut)}. {shut[0]['stays']['say']}")
    if useless:
        parts.append(f"- of no use elsewhere: {', '.join(f'`{i}`' for i in useless)}")
    rest: list[tuple[str, list[str]]] = [
        ("Runs without:", [f"- without {' and '.join(w['remove'])}: {w['then']} ({proof(w)}, {', '.join(w['models'][:2])})" for w in sorted(m["without"], key=lambda w: ("stops", "works", "works less well", "not known").index(w["then"]))]),
        ("Rules:", [f"- {_short(h['say'], 12)}: {_short(h['rule'], 18)}" for h in m["hazards"]]),
        ("Splices:", [f"- {s['function']} ({proof(s)}{', done before' if s.get('done_before') else ', nobody found who did it'})" for s in m["splices"]]),
        ("Nobody knows, cheapest test first:", [f"- {_short(q['question'], 22)} {_short(q['cheapest_test'], 24)} ({q['minutes']:g} min)" for q in sorted(m["open"], key=lambda q: (q["ntd"], q["minutes"]))])]
    count = lambda rows: sum(len(r.split()) for r in rows)  # noqa: E731
    left = MOST_WORDS - count(parts)
    for i, (title, rows) in enumerate(rest):
        # each section gets its share of what is left, so that the last one, the open tests, is never pushed out
        share, taken = max(left // (len(rest) - i), 45), []
        for r in rows:
            if taken and count([*taken, r]) > share:
                break
            taken.append(r)
        if taken:
            parts += [title, *taken] + ([f"- and {len(rows) - len(taken)} more in the map"] if len(taken) < len(rows) else [])
            left -= count(taken) + 6
    return "\n".join(parts).replace("....", "...")


def in_a_line(device: str) -> str:
    """For a donor that is only suggested: that there is a map, and its modules."""
    m = splice_ask.for_donor(device)
    return "" if m is None else f"HS has a map of its inside (`hs_splice_map`): {', '.join('`' + x['id'] + '`' for x in m['modules'])}. Say in the line which `modules` you take and how each need is met (`meets`)."


def not_shown(rows: Any) -> list[dict[str, Any]]:
    """The open points of ``check`` as rows of what nothing was run on."""
    return [{"kind": "splice", "quote": f"{r['part']}: {r['what']}", "why": r["why"] + (f" Find out first: {r['find_out'][0]}" if r.get("find_out") else "")} for r in rows if isinstance(r, dict)] if isinstance(rows, list) else []


def for_acceptance(job: Path, bom: Any) -> tuple[list[str], list[dict[str, Any]]]:
    """``check`` with what the person owns, for a job's suite."""
    path = Path(job) / "owned.json"
    return check(bom, json.loads(path.read_text(encoding="utf-8")) if path.is_file() else None)


def _of(line: dict[str, Any], owned: dict[str, Any] | None) -> str | None:
    """The catalogue device a salvaged line comes out of."""
    if line.get("owned"):
        return next((t.get("donor") for t in (owned or {}).get("things") or [] if t.get("id") == str(line["owned"])), None)
    return str(line.get("donor") or str(line.get("source") or "").removeprefix("donor:")) or None


def _names(value: Any) -> list[str]:
    return [str(x) for x in (value if isinstance(value, list) else [value] if value else [])]


def _tells(row: dict[str, Any]) -> str:
    return str(row["say"]).rstrip(".") + (f" ({told})" if (told := _figures(row.get("figures"))) else "")


def check(bom: Any, owned: dict[str, Any] | None = None) -> tuple[list[str], list[dict[str, Any]]]:
    """(failures, what is not shown). The second goes with the design whatever its tests say."""
    fails: list[str] = []
    open_: list[dict[str, Any]] = []
    lines = [x for x in bom if isinstance(x, dict)] if isinstance(bom, list) else []
    numbers = {str(x.get("part_number")) for x in lines if x.get("part_number")}
    for line in lines:
        if str(line.get("origin") or "").lower() != "salvaged" or (m := splice_ask.for_donor(_of(line, owned))) is None:
            continue
        part = str(line.get("part_number") or line.get("item") or "a salvaged line")
        by_id = {x["id"]: x for x in m["modules"]}
        taken, gone = _names(line.get("modules")), _names(line.get("leaves_out"))
        at = f"design/machine.json bom, {part}"
        say = lambda what, why, tests=(): open_.append({"part": part, "device": m["id"], "what": what, "why": why, "find_out": [q["question"] + " " + q["cheapest_test"] for q in tests][:3]})  # noqa: E731, B023
        if bad := [x for x in [*taken, *gone] if x not in by_id]:
            fails.append(failure(f"{part}: {m['id']} has no module {', '.join(bad)}", at=at, passes=f"modules and leaves_out use the map's ids: {', '.join(by_id)}"))
            continue
        if both := sorted(set(taken) & set(gone)):
            fails.append(failure(f"{part}: {', '.join(both)} is taken and left out at the same time", at=at, passes="each module stands in one of the two"))
            continue
        if not taken:
            say("which modules it takes", f"The line does not say, so nobody looked at what they need. HS's map of {m['id']} lists them.")
            continue
        kept = [by_id[x] for x in taken]
        _needs(line, part, at, m, kept, numbers, fails, say)
        if gone:
            got = splice_ask.without(m["id"], gone)
            if got["then"] == "stops":
                fails.append(failure(f"{part}: {m['id']} stops without {', '.join(gone)}. {got['why']}", at=at, passes=f"keep {', '.join(gone)}, or take only modules that work without the rest"))
            elif got["then"] in ("not known", "depends on the model") or all(w["rests_on"] == "inferred" for w in got["parts"]):
                say(f"that it runs without {', '.join(gone)}", f"{got['then'][0].upper()}{got['then'][1:]}. {got['why']}", got.get("find_out") or ())
    held, unsure = splice_facts.check(lines, owned)
    fails += [failure(what, at="design/machine.json bom", passes=passes) for what, passes in held]
    open_ += [{"part": part, "device": "", "what": what, "why": why, "find_out": []} for part, what, why in unsure]
    return fails, open_


def _given(row: dict[str, Any]) -> dict[str, Any]:
    """The volts and amps of a ``meets`` row, as an offer."""
    return {"figures": {k: row[j] for k, j in (("v", "v"), ("a_max", "a")) if isinstance(row.get(j), (int, float)) and not isinstance(row.get(j), bool)}}


def _needs(line: dict[str, Any], part: str, at: str, m: dict[str, Any], kept: list[dict[str, Any]], numbers: set[str], fails: list[str], say: Any) -> None:
    if len(kept) == 1 and kept[0]["alone"] == "no":
        fails.append(failure(f"{part}: {kept[0]['id']} is of no use outside {m['id']}. {kept[0]['say']}", at=at, passes="take what it works with too, or something else"))
        return
    rows = [r for r in line.get("meets") or [] if isinstance(r, dict)] if isinstance(line.get("meets"), list) else []
    asked: dict[tuple[str, str], list[dict[str, Any]]] = {}
    for x, n in splice_ask.met_outside(kept):
        asked.setdefault((x["id"], n["what"]), []).append(n)
    used: list[int] = []
    # Each supply and each board (a fuse, a cut-off) is a row of its own, except where one stands in for another. Signals that differ by make share one.
    for (module, what), ways in [(k, g) for k, needs in asked.items() for g in (splice_ask.alternatives(needs) if k[1] in ("power", "its own board") else [needs])]:
        mine = [r for r in rows if r.get("need") == what and str(r.get("module") or module) == module and id(r) not in used]
        met = min(mine, key=lambda r: min(ORDER.index(splice_ask.fits(n, _given(r))[0]) for n in ways), default=None)
        used.append(id(met))
        told = (" Or: " if what == "power" else " And: ").join(_tells(n) for n in ways)
        volts = any(n for n in ways if any(k.split("_")[0] in ("v", "mv") for k in n.get("figures") or {}))
        form = f"meets has {{\"module\": \"{module}\", \"need\": \"{what}\", \"by\": ..., \"how\": ...}}" + (" with v and a" if what == "power" and volts else "")
        if met is None or not str(met.get("by") or "").strip():
            fails.append(failure(f"{part}: nothing meets what {module} needs: {what}. {told}", at=at, passes=form))
            continue
        if what in BY_A_PART and str(met["by"]) not in numbers | {x["id"] for x in kept} and not (MAINS.search(str(met["by"])) and any(MAINS.search(str(n.get("by"))) for n in ways)):
            fails.append(failure(f"{part}: the {what} of {module} comes from {met['by']!r}, which is no part of the list", at=at, passes="by is a part_number of the list"))
            continue
        if what != "power" or not volts or MAINS.search(str(met["by"])):
            continue
        given = _given(met)
        if len(given["figures"]) < 2:
            fails.append(failure(f"{part}: say with how many volts and amps {met['by']} feeds {module}. It needs: {told}", at=at, passes=form))
            continue
        found = [(splice_ask.fits(n, given), n) for n in ways]
        (verdict, why), n = min(found, key=lambda f: ORDER.index(f[0][0]))
        ours = float(met["v"])
        if by_model := (n.get("figures") or {}).get("v_by_model"):
            # the design is for one make, which the map cannot name: right for that one, and the other one dies of it
            if verdict == splice_ask.DESTROYS and by_model[0] <= ours <= by_model[1] * 1.05:
                say(f"that {part} is the make that takes {ours:g} V", why[0].upper() + why[1:] + ".", splice_ask.open_tests(m, {module}))
                continue
        if verdict in splice_ask.REFUSED:
            fails.append(failure(f"{part}: {met['by']} does not feed {module}: {why}", at=at, passes=told))
        elif verdict != splice_ask.FITS:
            say(f"that {met['by']} feeds {module}", why[0].upper() + why[1:] + ".", splice_ask.open_tests(m, {module}))
        elif splice_ask.proof(m, n["evidence"])["rests_on"] == "inferred":
            say(f"what {module} needs as supply", "The map's figure is reasoned, not measured.", splice_ask.open_tests(m, {module}))
