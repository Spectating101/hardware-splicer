"""From the request to the parts of a device: which module of each old device is used, left out, broken, or "not said yet", with the person's words it rests on.

    PYTHONPATH=src python -m hardware_splicer.request_parts "run the phone without its battery" --have "Xiaomi 11 Lite 5G" --have "12 V 3 A adapter"

A model reads it, in the same reading of the request HS makes anyway (``question`` is added to it), and answers in fields. HS looks each answer up (``held``): the
part must be a module of the map of that very device, and the quoted words must be the person's own. Nothing here reads a sentence. Until the reading is there
nothing is said, and a person says otherwise with a click (``splice_record``).

The states are those of ``splice_record``: ``used``; ``stays`` (nobody named it, and a used part works only with it, as the map says); ``out``; ``open`` (it is
broken and nobody said what becomes of it, or the words fit several parts). No row means that nothing is said of the module. None of it says that a part works.
"""
from __future__ import annotations

import argparse
import contextvars
import json
import re
import sys
from typing import Any

from . import splice_ask, splice_facts

BY = "HS, from the words of the request"
NOT_YET = "nobody yet; HS has not read the request"
STATES = ("used", "stays", "out", "replaced", "open")
ANSWERS = ("used", "out", "broken", "either")
FORM = """,
 "inside": [{"device": "<own-1>", "used": [{"part": "<an id from the list of parts>", "quote": "<the person's own words that say so, copied exactly>"}],
   "out": [the same], "broken": [the same], "either": [the same], "not_said": ["<every other id>"]}]"""
ASKED: contextvars.ContextVar[str] = contextvars.ContextVar("hs_request_parts_asked", default="")  # what the reading of this request is asked besides
ASK = """
=== THE PARTS OF THOSE THINGS ===
For "inside", one row for each device below: what do the person's own words, in the request and in what they say of the device, make of its parts?
- "used": the new thing is made with this part. They name it, or what they want can be no other part: a phone that watches a door is its rear camera, a drill's
  gears are its gearbox, a box that serves files is its main board. A device they want to keep running as such is its main board and its screen; where nobody looks
  at it or touches it (a camera, a server, a speaker) the screen is not used.
- "out": their words send this very part away, or put something else in its place. Everything they do not name is out only where they say so of the rest ("bin
  everything else"). Taking one part out of a device says nothing of the others, and a device that is left lying has no part that is out.
  Where they send away a kind of part ("no cameras"), each part of that kind is out.
- "broken": they say it is broken, dead, cracked or worn out. A part can be broken and used, or broken and out: then it stands in both.
- "either": their word fits several parts of the device ("the rail" of a printer that has two), or there are two such devices and they do not say which of them does
  it: all that could be meant, in "either" and not in "used". Where a device has one of two makes of a part, never both, the plain one is meant: that is "used".
- "not_said": everything else, and that is the usual answer. A part is not used because a used part needs it (the contacts of
  a battery, the port a cable goes into), because it would be handy, or because it is good or bad.
A device that the new thing only holds, charges, tests or serves gives no part to it: all of it is "not_said". So is a device they only mention. A battery, screen or
fan of the new thing is none of the old device's. Quote the shortest words that say it; where they stand in the name of the device, quote those.
"""
SAYS = {"used": "The request uses it.", "out": "The request leaves it out.", "broken": "You say it is broken. Whether it is mended, replaced or left out is not said.",
        "either": "The request names such a part, and this device has several that could be meant. Which one is not said."}


def _short(name: str) -> str:
    return re.split(r"[:,(]| with ", name)[0].strip()


def _mapped(owned: dict[str, Any]) -> list[tuple[dict[str, Any], dict[str, Any]]]:
    """(thing, map) of every device HS knows from the inside."""
    return [(t, m) for t in owned.get("things") or [] if (m := splice_ask.for_donor(t.get("donor")))]


def said(goal: str, idea: dict[str, Any] | None) -> str:
    """The request, and what the person wrote when a line was changed or a question answered."""
    more = [str(r.get("says") or "") for r in (idea or {}).get("lines") or [] if r.get("from") == "said" and (r.get("was") or r.get("asked"))]
    return "\n".join([goal.strip(), *more])


def question(owned: dict[str, Any]) -> str:
    """The parts of the devices, for the reading that is made anyway. "" where HS has no map of any."""
    rows = [f"{t['id']}, {t['name']}: " + "; ".join(f"{x['id']} ({_short(x['name'])})" for x in m["modules"]) for t, m in _mapped(owned)]
    return ASK + "\n".join(rows) + "\n" if rows else ""


def held(rows: Any, owned: dict[str, Any], said: str) -> list[dict[str, Any]]:
    """Of a model's answer what names a module of that very map and quotes words the person wrote: [{id, module, is, quote}]."""
    from .request_reader import _flat

    known = {t["id"]: ({x["id"] for x in m["modules"]}, _flat(f"{said}\n{t['name']}\n{t.get('condition') or ''}")) for t, m in _mapped(owned)}
    out: dict[tuple[str, str, str], dict[str, Any]] = {}
    for r in rows if isinstance(rows, list) else []:
        modules, words = known.get(str(r.get("device")), (set(), "")) if isinstance(r, dict) else (set(), "")
        for is_ in ANSWERS if modules else ():
            for x in r[is_] if isinstance(r.get(is_), list) else []:
                quote = " ".join(str(x.get("quote") or "").split())[:200] if isinstance(x, dict) else ""
                if len(_flat(quote)) >= 2 and _flat(quote) in words and x.get("part") in modules:
                    out.setdefault((r["device"], x["part"], is_), {"id": r["device"], "module": x["part"], "is": is_, "quote": quote})
    return list(out.values())


def _row(module: str, told: dict[str, str], by: str) -> dict[str, Any]:
    """One module from what was answered of it ({used|out|broken|either: quote})."""
    row = lambda state, says, quote, **more: {"module": module, "state": state, "says": says, "from": "the request", **({"quote": quote} if quote else {}), "by": by, **more}  # noqa: E731
    broken = {"broken": True} if "broken" in told else {}
    if "used" in told and "out" in told:
        return row("open", f"The request says two things of it: \"{told['used']}\" and \"{told['out']}\"", told["used"], **broken)
    if "used" in told and "either" not in told:
        return row("used", SAYS["used"] + (f" You also say it is broken: \"{told['broken']}\"." if broken else ""), told["used"], **broken)
    is_ = next(k for k in ("out", "either", "broken") if k in told)
    return row("out" if is_ == "out" else "open", SAYS[is_], told[is_], **broken)


def _with_them(m: dict[str, Any], rows: dict[str, dict[str, Any]]) -> None:
    """What stays because a used part works only with it: the camera of a phone needs the phone's main board. By the map."""
    by_id = {x["id"]: x for x in m["modules"]}
    for x in m["modules"]:
        if (rows.get(x["id"]) or {}).get("state") != "used" or x["alone"] not in ("with its own board", "no") or "battery" in x["gives"]:
            continue
        for board in x["joined"]["to"]:
            if board in by_id and {"computer", "motor driver"} & set(by_id[board]["gives"]) and board not in rows and by_id[board]["alone"] in ("yes", "no"):
                rows[board] = {"module": board, "state": "stays", "says": f"Nobody named it. Without it there is no use for this: {_short(x['name']).lower()} (HS's map).", "from": "HS's map", "by": "map", "needed_by": x["id"]}


def read(owned: dict[str, Any], goal: str, answered: list[dict[str, Any]] | None = None) -> list[dict[str, Any]]:
    """The ``devices`` of a splice record. ``owned`` is ``builds.owned_things``; ``answered`` are the rows that passed ``held``, None before anybody has read the request."""
    modules: dict[str, list[dict[str, Any]]] = {}
    for t, m in _mapped(owned):
        told: dict[str, dict[str, str]] = {}
        ruled = (t.get("inside") or {}).get("leaves_out") or []
        for module in ruled:  # the brief and the tests hold the design to this already (``splice_facts``)
            told[module] = {"out": next((h[0].split(",")[0].strip() for h in splice_facts._LESS.finditer(goal)), "")}
        for r in answered or []:
            if r["id"] == t["id"]:
                told.setdefault(r["module"], {})[r.get("is") or r["state"]] = r["quote"]  # ``state``: as builds from before 25 Dec 2026 kept it
        rows = {k: _row(k, v, "rule" if k in ruled and not any(r["id"] == t["id"] and r["module"] == k for r in answered or []) else "reading") for k, v in told.items()}
        _with_them(m, rows)
        modules[t["id"]] = [rows[x["id"]] for x in m["modules"] if x["id"] in rows]
    maps = {t["id"]: m["id"] for t, m in _mapped(owned)}
    return [{"name": str(t.get("label") or t["name"]), "id": t["id"], "map": maps.get(t["id"]), "modules": modules.get(t["id"], []), **({"says": "The request names it; it is not in the list of what you have."} if t.get("assumed_owned") else {})}
            for t in owned.get("things") or []]


def main(argv: list[str] | None = None) -> int:
    """Asks the reader of the owner's plan, as a build does."""
    from . import builds

    ap = argparse.ArgumentParser(description=(__doc__ or "").split("\n")[0])
    ap.add_argument("goal")
    ap.add_argument("--have", action="append", default=[])
    ns = ap.parse_args(argv)
    owned = builds.owned_things([{"name": h, "condition": ""} for h in ns.have], ns.goal)
    ASKED.set(question(owned))
    got = builds.read_idea(ns.goal, "; ".join(ns.have))
    print(json.dumps(read(owned, ns.goal, held(got.get("inside"), owned, ns.goal) if got.get("ran") else None), ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
