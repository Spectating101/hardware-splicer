"""What keeps a design from being called finished, though HS's own tests pass.

HS's tests find what they look for. On 24 Dec 2026 a box passed them all while a second reader knew of three serious faults, its phone plug, without which
it is of no use, was a guess of NT$80 with no product behind it, and the figures it was asked for had never been tried. ``open_points`` names such things in
words a person can act on. ``blocks`` marks those with which a design is not finished; the others are said in the same line as the good news.
"""
from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

from . import buy_instead, own_fault, price_evidence as pe, second_reading

_FIGURE = re.compile(r"\bhold\b.* at -?\d|^Never: .*\b(?:above|below)\b -?\d", re.I)


def _named(line: dict[str, Any], most: int = 90) -> str:
    text = str(line.get("item") or line.get("description") or line.get("part") or line.get("part_number") or "a part")
    head = re.split(r"\s*[(;]", text)[0].strip()
    text = head if " " in head else text.split(";")[0].strip()  # one word before a bracket ("Mechanic (...) boot lead") names nothing
    return text if len(text) <= most else text[:most - 3].rsplit(" ", 1)[0] + "..."


ANY_SHOP = "any shop"  # what a reader calls a thing that every hardware or parts shop has in the right size: only its price is then a guess
_PART = re.compile(r"^\W*part\s+(\d{1,3})\W+(any shop|needed)\b", re.I | re.M)


def _key(line: dict[str, Any]) -> str:
    return " | ".join(str(line.get(k) or "").strip() for k in ("part_number", "item", "description"))


def hangs_on(line: dict[str, Any], told: dict[str, str]) -> bool:
    """Whether the thing may be of no use without this very part. ``told`` is what second readers called each line (``second_reading.parts_told``).

    Whoever designs writes the list, so its own word only makes HS stricter: ``critical: true`` holds whatever a reader says, ``critical: false`` or no word at
    all takes nothing away. Only a reader who did not design it calls a line a thing any shop has; the other way out is a product page that HS opened."""
    return line.get("critical") is True or told.get(_key(line)) != ANY_SHOP


def surely_needed(line: dict[str, Any], told: dict[str, str]) -> bool:
    """Whether somebody says so: the designer, or a reader."""
    return line.get("critical") is True or told.get(_key(line)) == "needed"


def unfound(bom: Any, answers: dict[str, Any], checks: dict[str, Any]) -> list[tuple[dict[str, Any], dict[str, Any]]]:
    """(line, what HS knows of its price) of every bought line with no product page behind it."""
    lines = [q for q in bom if isinstance(q, dict) and pe.bought(q)] if isinstance(bom, list) else []
    return [(q, got) for q in lines if (got := pe.judge(q, answers, checks))["state"] in (pe.ESTIMATE, pe.WRONG)]


def without_product(bom: Any, answers: dict[str, Any], checks: dict[str, Any], told: dict[str, str]) -> list[dict[str, Any]]:
    """Parts nobody has found for sale and no reader has called a thing any shop has: [{part, ntd, why, sure}]; ``sure``: somebody says that the thing hangs on it."""
    return [{"part": _named(q), "ntd": got["ntd"], "why": got["why"], "sure": surely_needed(q, told)} for q, got in unfound(bom, answers, checks) if hangs_on(q, told)]


def unshown_mates(machine: dict[str, Any], answers: dict[str, Any], checks: dict[str, Any]) -> list[dict[str, str]]:
    """Bought parts that are plugged straight into something the person has, where nothing shows that the two go together: [{part, to, at, numbers}]. From the design's written
    ``connections``. A shop page proves it only where the line quotes it (``mates: {with, page_says}``) and HS finds those very words in what it read of that page."""
    bom = [x for x in machine.get("bom") or machine.get("bom_lines") or [] if isinstance(x, dict)]
    lines = {str(x["part_number"]): x for x in bom if x.get("part_number")}
    out: dict[tuple[str, str], dict[str, str]] = {}
    for c in machine.get("connections") or []:
        if not isinstance(c, dict):
            continue
        ends = [str(c.get(k) or "").strip() for k in ("from", "to")]
        known = [next((n for n in lines if e == n or e.startswith(n + " ")), None) for e in ends]
        if None in known or known[0] == known[1]:
            continue
        for mine, other in ((0, 1), (1, 0)):
            new, own = lines[known[mine]], lines[known[other]]
            if not pe.bought(new) or pe.bought(own):
                continue
            quote = (new.get("mates") or {}).get("page_says") if isinstance(new.get("mates"), dict) else None
            if not (isinstance(quote, str) and len(quote.strip()) >= 4 and quote.strip() in json.dumps(pe.record_of(new, answers, checks) or {}, ensure_ascii=False)):
                out.setdefault((known[mine], known[other]), {"part": _named(new, 60), "to": _named(own, 60), "at": ends[other].removeprefix(known[other]).strip(), "numbers": [known[mine], known[other]]})
    return list(out.values())


def figures_untried(report: dict[str, Any]) -> list[str]:
    """The figures the thing was asked to hold or never to pass, in the person's words, that no run has tried."""
    fn = report.get("function") if isinstance(report.get("function"), dict) else {}
    return list(dict.fromkeys(str(r.get("quote") or r.get("says")) for r in fn.get("rules") or [] if isinstance(r, dict) and r.get("result") == "not tested" and _FIGURE.search(str(r.get("says") or ""))))


def main_job(report: dict[str, Any]) -> str | None:
    """The main job in the person's words where nothing has shown the machine doing it, else None. Switching on is not doing it: "4.0 V up to 3 A" is."""
    fn = report.get("function") if isinstance(report.get("function"), dict) else {}
    job = fn.get("main_job") if isinstance(fn.get("main_job"), dict) else None
    if job and not job.get("tested"):
        return str(job.get("quote") or job.get("does") or "what it is for")
    if quote := next((str(n.get("quote")) for n in fn.get("not_checked") or [] if isinstance(n, dict) and n.get("kind") == "main_job"), None):
        return quote
    if job and (left := figures_untried(report)):
        return "; ".join(left[:2])
    return None


def _json(path: Path) -> dict[str, Any]:
    try:
        got = json.loads(path.read_text(encoding="utf-8"))
        return got if isinstance(got, dict) else {}
    except (OSError, ValueError):
        return {}


def ntd(value: float) -> str:
    return f"NT${value:,.0f}"


def _joins(state: dict[str, Any]) -> list[dict[str, Any]]:
    from . import builds, splice_joins

    if not state.get("request") and not (Path(str(state.get("job_dir") or ".")) / "splice.json").is_file():
        return []
    return splice_joins.of_job(state, builds.maps_of(state), builds.root() / str(state.get("id")))["joins"]


def _set_aside(goal: str, joins: list[dict[str, Any]]) -> dict[str, Any]:
    """No rule says what the thing must do, so no run tried it, and that is said before anything else. HS's own sum of the supply stands beside it where there is one."""
    sums = [j for j in joins if (j.get("figures") or {}).get("least_v") is not None]
    says, holds = "", bool(sums) and all(j["state"] == "reckoned" for j in sums)
    for f in (j["figures"] for j in sums):
        says += (f" HS's own sum at {f['at_a']:g} A: at least {f['least_v']:g} V and at most {f['most_v']:g} V arrive, where {f['asked_v'][0]:g} to {f['asked_v'][1]:g} V are needed." + (f" You asked for {f['wanted']['v']:g} V." if f.get("wanted") else "")
                 + f" It rests on {len(f['assumed'])} figures nobody has measured, and holds while the way costs less than {f['holds_up_to_mohm']} mohm; now it is reckoned with {f['mohm']}."
                 + (f" Set to {f['better']['set_v']:g} V it has more room: {f['better']['least_v']:g} to {f['better']['most_v']:g} V." if f.get("better") else ""))
    return {"kind": "main_job", "blocks": not holds, "first": True, "quote": goal, "says": "the main thing you asked for was not tested: whoever designed it set no test for it." + says, "next": "Measure the figures that are only assumed, and try it on the bench with a load before the real part is joined."}


def _broke(what: str, exc: Exception, state: dict[str, Any]) -> dict[str, Any]:
    return {"kind": "broke", "blocks": True, "says": own_fault.said(what, exc, str(state.get("title") or state.get("id") or "")), "next": "HS has to be mended first. Until then nobody has looked at this."}


def open_points(state: dict[str, Any], reading: dict[str, Any] | None = None) -> list[dict[str, Any]]:
    """``_points``, and what stands there when HS itself breaks over it: never fewer points, never the whole page gone."""
    reading = reading if reading is not None else second_reading.of(state)
    try:
        out = _points(state, reading)
    except Exception as exc:  # noqa: BLE001 - told as a fault of HS, and it stops the design
        out = [_broke("what is still open", exc, state)]
    said = [*([str(reading["broke"])] if (reading or {}).get("broke") else []), *(state.get("broke") or {}).values()]
    return out + [{"kind": "broke", "blocks": True, "says": s, "next": "HS has to be mended first. Until then nobody has looked at this."} for s in said]


def _points(state: dict[str, Any], reading: dict[str, Any] | None = None) -> list[dict[str, Any]]:
    """[{kind, blocks, says, next}] for a build with a design: faults a reader knows of, parts nobody has found, the main job untried, the money. For a kept project
    only what cannot be found: its own papers say where it stands."""
    from . import papers

    gone = [{"kind": "papers", "blocks": True, "says": p["says"], "next": p["next"]} for p in papers.missing(state)]
    if state.get("kept"):
        return gone
    job = Path(str(state.get("job_dir") or "."))
    holder = job / "draft" if state.get("state") == "running" and (job / "draft/design").is_dir() else job
    machine = _json(holder / "design/machine.json")
    if not machine:
        return gone
    reading = reading if reading is not None else second_reading.of(state)
    out: list[dict[str, Any]] = gone
    if reading.get("known"):
        n = reading["known"]
        out.append({"kind": "fault", "blocks": True, "says": f"{second_reading.count(n, 'serious fault')} {'is' if n == 1 else 'are'} known" + (" from the last reading, and nobody has looked whether they are mended" if reading.get("changed_since") and state.get("state") != "running" else ""), "next": f"Let a designer mend {'it' if n == 1 else 'them'}, or read about {'it' if n == 1 else 'them'} under Tests. Buy nothing before that."})
    def got(what: str, look: Any, none: Any) -> Any:
        """One part of the look. Where it breaks the others are still told."""
        try:
            return look()
        except Exception as exc:  # noqa: BLE001 - told as a fault of HS
            out.append(_broke(what, exc, state))
            return none

    answers, checks = pe.recorded_for(state, holder)
    bom = machine.get("bom") or machine.get("bom_lines")
    parts = got("whether every part can be bought", lambda: without_product(bom, answers, checks, second_reading.parts_told(state)), [])
    for part in parts if len(parts) < 5 else []:
        guess = f" (its {ntd(part['ntd'])} is a guess)" if part["ntd"] else ""
        out.append({"kind": "part", "blocks": True, "part": part["part"], "says": f"no product is found for the part \"{part['part']}\"{guess}",
                    "next": f"Find this part for sale first; the rest is of no use without it: {part['part']}." if part["sure"] else f"Find it for sale, or have the design read a second time: nobody has said yet whether any shop has it: {part['part']}."})
    if len(parts) > 4:
        names = "; ".join(p["part"] for p in sorted(parts, key=lambda p: not p["sure"])[:3]) + f" and {len(parts) - 3} more"
        out.append({"kind": "part", "blocks": True, "part": names, "says": f"no product is found for {len(parts)} parts ({names})", "next": "Find them for sale, or have the design read a second time: a reader says which of them any shop has."})
    joins = got("the joins", lambda: _joins(state), [])
    for f in (j | j["fails"] for j in joins if j.get("fails") and not j["fails"]["answered"]):
        out.append({"kind": "failure", "blocks": True, "says": f"what happens to {f['b']} when \"{_named({'item': f['a']}, 60)}\" fails? {f['from']} gives {f['gives_v']:g} V, and it stands {f['stands_v']:g} V. {f['why']}",
                    "next": "Put something between that cuts off or clamps below that voltage, and name it in the parts list. A fuse alone stops no voltage."})
    for m in got("whether what is plugged together fits", lambda: unshown_mates(machine, answers, checks), [])[:4]:
        out.append({"kind": "mate", "blocks": True, "part": m["part"], "says": f"nothing shows that \"{m['part']}\" fits {m['to']}" + (f", {m['at']}" if m["at"] else ""),
                    "next": "Measure the one you have, or ask the seller, before you order it.", "parts": [{"part_number": n} for n in m["numbers"]]})
    def left_out() -> list[dict[str, Any]]:
        from . import splice_map, splice_record

        at = holder if (holder / splice_record.FILE).is_file() else job
        record = splice_record.load(at)
        maps = {d["name"]: splice_map.maps().get(d.get("map") or "") or {} for d in record["devices"]}
        return [{**x, "name": x["name"] or next((m["name"].split(":")[0] for m in maps[x["device"]].get("modules") or [] if m["id"] == x["module"]), x["module"])} for x in splice_record.dropped(record, bom)]

    if gone_ := got("what you took and the design leaves out", left_out, []):
        out.append({"kind": "left_out", "blocks": False, "says": "the design uses nothing of what you took out: " + ", ".join(f"{x['name'][:1].lower() + x['name'][1:]} of the {x['device']}" for x in gone_[:3]) + (f" and {len(gone_) - 3} more" if len(gone_) > 3 else ""),
                    "next": "Say so if you want it used."})
    from .build_draft import with_last_tests

    last = ((with_last_tests(state) if holder is job else {"result": {"result": _json(holder / "suite.json").get("verdict")}}).get("result") or {}).get("result") or {}
    report = last.get("report") or {}
    if not report.get("function") and state.get("stage") == "session" and bom and (goal := " ".join(str((state.get("request") or {}).get("goal") or "").split())):
        out.append(_set_aside(goal, joins))
    elif quote := main_job(report):
        out.append({"kind": "main_job", "blocks": False, "quote": quote, "says": f"its main job, \"{quote}\", was not tested", "next": "Try its main job on the bench before you rely on it."})
    from .whole_bill import bill

    budget = (state.get("request") or {}).get("budget_ntd")
    sum_ = got("the cost with delivery", lambda: bill(bom, answers, checks, float(budget) if budget else None), None)
    if state.get("asked_instead") or state.get("stage") == "session":  # an older design was never asked
        if row := buy_instead.point(buy_instead.look(machine, answers, checks), (sum_ or {}).get("total_ntd")):
            out.append(row)
    if budget and sum_ and sum_["over_ntd"]:
        out.append({"kind": "budget", "blocks": False, "says": f"with delivery it costs about {ntd(sum_['total_ntd'])}, {ntd(sum_['over_ntd'])} over your budget",
                    "next": "Look under Parts and cost at which seller could be left out."})
    return out


def line(points: list[dict[str, Any]]) -> str:
    """The open points as one sentence, those that block first."""
    parts = [p["part"] for p in points if p["kind"] == "part"]
    says = [p["says"] for p in points if p["kind"] == "fault"]
    says += [next(p["says"] for p in points if p["kind"] == "part")] if len(parts) == 1 else [f"no product is found for {len(parts)} parts it needs ({'; '.join(parts)})"] if parts else []
    says += [p["says"] for p in points if p["kind"] not in ("fault", "part")]
    if not says:
        return ""
    text = says[0] if len(says) == 1 else ", ".join(says[:-1]) + " and " + says[-1]
    return text[:1].upper() + text[1:] + "."


def _unfound_in(job: Path, machine: Path) -> list[dict[str, Any]]:
    data = _json(machine)
    return [q for q, _ in unfound(data.get("bom") or data.get("bom_lines"), *pe.recorded(job))]


def for_the_reader(job: Path, machine: Path) -> str:
    """What a second reader is asked of the parts that nobody has found for sale, while a designer can still act on it. The answer is read by ``told``."""
    if not (lines := _unfound_in(job, machine)):
        return ""
    return ("\n\nNobody has found these lines of the parts list for sale; their price is the designer's guess:\n" + "\n".join(f"{i}. {_named(q, 160)}" + (" (the designer calls it critical)" if q.get("critical") is True else "") for i, q in enumerate(lines, 1))
            + f"\nFor each write one line on its own: `Part 1: {ANY_SHOP}` where every hardware or parts shop has such a thing in the right size, so that only its price is a guess; `Part 1: needed` where the thing is of no use "
            "without this very part and somebody has to find it for sale first, as with a plug for one model of phone. A needed one is a blocking finding too: say what can be bought instead and for how much, even when it goes over the budget. "
            "The person has to know that before anything is bought.")


def told(job: Path, machine: Path, text: str) -> dict[str, str]:
    """What a reader's answer to ``for_the_reader`` calls each line: {line: "any shop" or "needed"}."""
    lines = _unfound_in(job, machine)
    return {_key(lines[int(n) - 1]): word.lower() for n, word in _PART.findall(text) if 0 < int(n) <= len(lines)}
