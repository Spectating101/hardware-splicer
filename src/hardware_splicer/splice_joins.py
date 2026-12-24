"""What the parts taken out of old devices still need in this project, who there could give it, and whether that fits.

Reads the project's own splice record and the maps; every verdict is ``splice_ask``'s. A join that can destroy something, or is known to be
too weak, is refused with the piece that is missing, where one piece helps. A verdict that is not known stays so, whoever makes the join.
"""
from __future__ import annotations

import re
from typing import Any

from . import splice_ask
from .splice_map import maps

RULE = "From the maps and the figures named, before anything was measured. It says what may be joined, not that it works."
KEPT = frozenset({"used", "stays"})
ASKED = ("power", "signal", "cooling")
_AT = re.compile(r"(?<![\w.])\d+(?:\.\d+)? ?V\b")


def state_of(verdict: str) -> str:
    return "fits" if verdict == splice_ask.FITS else "refused" if verdict in splice_ask.REFUSED else "not_known"


def _sources(devices: list[dict[str, Any]], record: dict[str, Any]) -> list[dict[str, Any]]:
    """Everything here that gives a supply: what a map offers, a thing whose name says volts and amps, and a piece that was put in between."""
    out: list[dict[str, Any]] = []
    for d in devices:
        m = maps().get(d.get("map") or "")
        if m:
            fate = {x.get("module"): "out" if x.get("broken") and x.get("state") == "open" else x.get("state") for x in d.get("modules") or []}  # a dead battery feeds nothing
            out += [{"name": f"{x['name'].split(':')[0]} of {d['name']}", "device": d["name"], "module": x["id"], "what": o["what"], "by": o.get("by"), "figures": o.get("figures") or {}}
                    for x in m["modules"] if fate.get(x["id"]) not in ("out", "replaced") for o in x.get("offers") or [] if o["what"] == "power"]
        elif _AT.search(d["name"]):
            out.append({"name": d["name"], "device": d["name"], "what": "power", "by": None, **splice_ask._supply(d["name"])})
    out += [{"name": t["name"], "device": None, "what": "power", "by": None, "figures": t["figures"], "between": True} for t in record["made"] if isinstance(t.get("figures"), dict)]
    return out


def _between(need: dict[str, Any], missing: str) -> dict[str, Any]:
    """The missing piece as something that can be put into the design: what it has to give, never a product."""
    figures = need.get("figures") or {}
    volts, amps = splice_ask._range(figures, "v"), splice_ask._draw(figures)
    most = max((a for a in amps if a), default=None)
    says = splice_ask._said(volts, "V") if volts else ""
    return {"name": f"{missing.removeprefix('a ').split(' to ')[0].capitalize()}, {says}{f', {most:g} A' if most else ''}", "figures": {**({"v": volts} if volts else {}), **({"a": most} if most else {})},
            "says": "Not chosen yet. It has to stand what goes in, and it is set and measured before anything is joined to it."}


def look(record: dict[str, Any], have: list[dict[str, Any]] | None = None, have_maps: list[str | None] | None = None) -> dict[str, Any]:
    """{needs, without, unsaid}: what is still asked for, what a device does without what was taken out of it, and the devices nobody has said it of."""
    # what the project says of its own devices stands for the words of the request, which name the same things otherwise
    named = {d["name"].lower() for d in record["devices"]}
    devices = [*record["devices"], *({"name": h["name"], "map": (have_maps or [])[i] if i < len(have_maps or []) else None, "modules": []} for i, h in enumerate(have or []) if not record["devices"] and h["name"].lower() not in named)]
    for t in record["taken"]:  # "Take this" is the word of the person: that module is used
        d = next((d for d in devices if d["name"] == t.get("device")), None)
        if d is None:
            d = {"name": t.get("device") or t["name"], "map": t.get("map"), "modules": []}
            devices.append(d)
        if not any(x.get("module") == t.get("module") for x in d.get("modules") or []):
            d["modules"] = [*(d.get("modules") or []), {"module": t.get("module"), "state": "used"}]
    sources = _sources(devices, record)
    needs, without, unsaid = [], [], []
    for d in devices:
        m = maps().get(d.get("map") or "")
        if not m:
            continue
        fate = {x.get("module"): x.get("state") for x in d.get("modules") or []}
        kept = [x for x in m["modules"] if fate.get(x["id"]) in KEPT]
        gone = [x["id"] for x in m["modules"] if fate.get(x["id"]) in ("out", "replaced")]
        if not kept:
            unsaid.append(d["name"])
            continue
        if gone:
            found = splice_ask.without(m["id"], gone)
            without.append({"device": d["name"], "removed": gone, "names": [x["name"].split(":")[0] for x in m["modules"] if x["id"] in gone], "then": found["then"], "why": found["why"],
                            "models": sorted({n for p in found.get("parts") or [] for n in p.get("models") or []}), "nobody_says": found.get("nobody_says") or []})
        for x, n in splice_ask.met_outside(kept):
            if n["what"] not in ASKED:
                continue
            key = f"{d['name']}/{x['id']}/{x['needs'].index(n)}"
            row = {"key": key, "device": d["name"], "module": x["id"], "part": x["name"].split(":")[0], "what": n["what"], "by": n.get("by"), "say": n["say"], "figures": n.get("figures") or {},
                   "instead_of": n.get("instead_of"), "sources": []}
            if n["what"] == "power":
                for s in sources:
                    if s.get("device") == d["name"] and s.get("module") == x["id"]:
                        continue
                    found = splice_ask.compare(n, s)
                    if s.get("between") and found["verdict"] == splice_ask.FITS:  # a piece nobody has chosen has figures to meet, not figures it was seen to give
                        found = {"verdict": "would fit; no product is chosen yet", "why": "these are the figures it has to give. Which one does, and that it is set to them, is still to be shown"}
                    row["sources"].append({"name": s["name"], "between": bool(s.get("between")), "verdict": found["verdict"], "state": state_of(found["verdict"]), "why": found["why"],
                                           "missing": _between(n, found["missing"]) if found.get("missing") else None})
                row["sources"].sort(key=lambda s: splice_ask._ORDER.index(s["verdict"]) if s["verdict"] in splice_ask._ORDER else 1)
            needs.append(row)
    return {"needs": needs, "without": without, "unsaid": unsaid, "joins": judged(record, needs), "rule": RULE}


def judged(record: dict[str, Any], needs: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """The joins of the record, each held against the maps again: one that names a need gets today's verdict, whatever was written down."""
    by = {n["key"]: n for n in needs}
    out = []
    for j in record["joins"]:
        need = by.get(j.get("need") or "")
        source = next((s for s in need["sources"] if s["name"] == j.get("a")), None) if need else None
        out.append({**j, **({"state": source["state"], "says": source["why"], "missing": source["missing"]} if source else {"state": j.get("state") if j.get("state") in ("fits", "refused", "missing", "not_known") else "not_known"})})
    return out


def refused(record: dict[str, Any], have: list[dict[str, Any]] | None = None, have_maps: list[str | None] | None = None) -> list[dict[str, Any]]:
    """The joins that would destroy something or cannot run, so that they are never written down as made."""
    return [j for j in look(record, have, have_maps)["joins"] if j.get("need") and j["state"] == "refused"]


def for_brief(record: dict[str, Any]) -> str:
    """What the person took and joined before the design began, for the designer's brief; empty when they left it all to HS."""
    lines = [f"- {t['name']} out of {t.get('device') or 'an old device'} (map `{t.get('map')}`, module `{t.get('module')}`): use it." for t in record["taken"]]
    lines += [f"- {m.get('module')} of {d['name']} (map `{d.get('map')}`): {'use it' if m.get('state') == 'used' else 'the client took back that it is used; leave it open unless the design needs it'}." for d in record["devices"] for m in d.get("modules") or [] if m.get("by") == "person"]
    lines += [f"- Put in between: {m['name']}. No product is chosen; find one, and show that it stands what goes in and gives what is named." for m in record["made"] if m.get("buy")]
    lines += [f"- {j.get('a')} feeds {j.get('b')}: {j.get('says') or 'not known whether it fits'}." for j in record["joins"] if j.get("need")]
    return "\n".join(["", "## What the client chose on the screen", "", "Keep these choices. Where one cannot work, say so and why; do not change it silently.", *lines, ""]) if lines else ""
