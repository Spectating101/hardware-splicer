"""What the parts taken out of old devices still need in this project, who there could give it, and whether that fits.

Reads the project's own splice record and the maps; every verdict is ``splice_ask``'s. A join that can destroy something, or is known to be
too weak, is refused with the piece that is missing, where one piece helps. A verdict that is not known stays so, whoever makes the join.
"""
from __future__ import annotations

import re
from typing import Any

from . import bench_before, bench_fed, bench_load, bench_run, splice_ask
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
            out += [{"name": f"{x['name'].split(':')[0]} of {d['name']}", "device": d["name"], "id": d.get("id"), "module": x["id"], "what": o["what"], "by": o.get("by"), "figures": o.get("figures") or {}, "unsaid": fate.get(x["id"]) not in KEPT}
                    for x in m["modules"] if fate.get(x["id"]) not in ("out", "replaced") for o in x.get("offers") or [] if o["what"] == "power"]
        elif _AT.search(d["name"]):
            out.append({"name": d["name"], "device": d["name"], "id": d.get("id"), "what": "power", "by": None, **splice_ask._supply(d["name"])})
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


def _held(owned: dict[str, Any] | None, device: str, module: str, by: str | None) -> dict[str, Any]:
    """The limit HS holds this very need to for this very model (``owned.json``), where it has one."""
    for t in (owned or {}).get("things") or []:
        if t.get("name") == device:
            return next((h for h in (t.get("inside") or {}).get("holds") or [] if h.get("module") == module and str(h.get("by") or "") == str(by or "")), {})
    return {}


SETTING_OFF = 0.02  # how far a trimmed or bought converter's voltage is taken to stand off its setting


def load_sum(volts: float, amps: float, way: list[dict[str, Any]], window: tuple[float, float], asked: dict[str, float] | None = None) -> dict[str, Any]:
    """HS's own sum of a supply at full load with the worst of its figures: what arrives at least and at most, what the way may cost before it fails, which of the
    figures nobody measured, and the setting that leaves the most room on both sides. ``way``: [{part, mohm, basis, measured?, page?}]."""
    total, (low, high) = sum(w["mohm"] for w in way) / 1000, window
    least, most = volts * (1 - SETTING_OFF) - amps * total, volts * (1 + SETTING_OFF)
    out = {"set_v": volts, "at_a": amps, "least_v": round(least, 2), "most_v": round(most, 2), "asked_v": [low, high], "mohm": round(total * 1000), "margin_v": round(min(least - low, high - most), 2),
           "holds_up_to_mohm": max(0, int((volts * (1 - SETTING_OFF) - low) / amps * 1000)), "way": way,
           "assumed": [f"the setting is true to {SETTING_OFF:.0%}", *(f"{w['part']}: {w['mohm']:g} mohm" + (f" ({w['basis']})" if w.get("basis") else "") for w in way if w.get("measured") is not True and not w.get("page"))],
           "left_out": ["the peak while the phone starts: no figure for it is known"]}
    if asked:
        out["wanted"] = asked
    best = round((low + high + amps * total) / 2, 2)  # as far from the one end as from the other
    b_least, b_most = best * (1 - SETTING_OFF) - amps * total, best * (1 + SETTING_OFF)
    if b_least >= low and b_most <= high and min(b_least - low, high - b_most) > min(least - low, high - most) + 0.03:
        out["better"] = {"set_v": best, "least_v": round(b_least, 2), "most_v": round(b_most, 2)}
    return out


def on_failure(need: dict[str, Any], row: dict[str, Any], numbers: set[str], used: set[str]) -> dict[str, Any] | None:
    """What stands behind a converter whose input would destroy it asks: what happens when the converter breaks? A switch that fails shorted puts the whole input through,
    and a fuse alone stops no voltage. Known from the join itself: something here gives more than the part stands, and the design puts a piece between.
    The design answers with ``if_it_fails`` in the row of ``meets``: {by: a part of the list, stops_at_v, how}. None where nothing here gives too much."""
    above = [s for s in need["sources"] if s["verdict"] == splice_ask.DESTROYS and not s.get("between") and s.get("gives_v") and s.get("device") != need["device"] and (not s.get("id") or s["id"] in used)]  # only what the design uses, and not the part's own device
    if not above:
        return None
    worst = max(above, key=lambda s: s["gives_v"])
    figures = need["figures"]
    stands = figures.get("limit_v") or figures.get("full_v") or (splice_ask._range(figures, "v") or [None])[-1]
    out = {"gives_v": worst["gives_v"], "from": worst["name"], "stands_v": stands, "answered": False}
    said = row.get("if_it_fails")
    if not isinstance(said, dict):
        return {**out, "why": "The design does not say."}
    by, at = str(said.get("by") or ""), said.get("stops_at_v")
    if by not in numbers:
        return {**out, "why": f"It names {by!r}, which is no part of the list." if by else "It names no part that stops it."}
    if by == str(row.get("by")):
        return {**out, "why": "It names the converter itself, and that is the part that has failed."}
    if not isinstance(at, (int, float)) or isinstance(at, bool) or not stands or at > stands:
        return {**out, "why": f"It does not stop it below the {stands:g} V the part stands." if stands else "What the part stands is not known."}
    set_to = row.get("v")
    if isinstance(set_to, (int, float)) and at <= set_to * (1 + SETTING_OFF):
        return {**out, "why": f"It stops at {at:g} V, and the converter gives up to {set_to * (1 + SETTING_OFF):.2f} V when nothing is wrong."}
    return {**out, "answered": True, "by": by, "stops_at_v": at, "how": str(said.get("how") or ""), "why": "By the design's own figures. Nobody has tried it: break it on purpose with a load in place of the real part."}


def _stands_its_input(out: dict[str, Any], need: dict[str, Any], row: dict[str, Any], lines: list[dict[str, Any]]) -> None:
    """Whether the bought piece that feeds a part stands what it gets itself: a 12 V adapter before a converter for 5.5 V is no join, whatever the converter gives.
    Its limit is asked where every check asks (``part_facts``, by way of the parts list's own rules)."""
    from . import loads_and_supplies as ls

    line = next((x for x in lines if str(x.get("part_number")) == str(row["by"])), None)
    fed = max((s["gives_v"] for s in need["sources"] if s.get("gives_v") and not s.get("between") and s.get("device") != need["device"] and any(x.get("owned") and x["owned"] == s.get("id") for x in lines)), default=None)
    if line is None or fed is None:
        return
    limit = ls._limit_in(line)
    out["input"] = {"gets_v": fed, **({"stands_v": limit[0], "from": limit[1]} if limit else {"stands_v": None})}
    if limit and fed > limit[0] * 1.02:
        out.update(state="refused", says=f"{out['a'].split(',')[0]} gets {fed:g} V and takes {limit[0]:g} V at the most ({limit[1]})")


def designed(need: dict[str, Any], bom: Any, owned: dict[str, Any] | None = None, asked: dict[str, float] | None = None) -> dict[str, Any] | None:
    """What the design itself says meets this need (``meets`` in a line of its parts list), held to the figures it gives there. ``reckoned`` means that they add
    up: nothing was measured, and the resistances and settings are the designer's word."""
    lines = [x for x in bom if isinstance(x, dict)] if isinstance(bom, list) else []
    named = {str(x.get("part_number")): str(x.get("item") or x.get("part_number")) for x in lines}
    rows = [r for x in lines for r in (x.get("meets") if isinstance(x.get("meets"), list) else []) if isinstance(r, dict) and r.get("need") == need["what"] and r.get("module") == need["module"] and str(r.get("by") or "").strip()]
    if need["by"]:  # two needs of one kind are told apart by the place they name, and by nothing that is only like it
        rows = [r for r in rows if str(r.get("at") or "").strip().lower() == str(need["by"]).lower()] or [r for r in rows if not r.get("at")][:1 if len(rows) == 1 else 0]
    if not rows:
        return None
    r, limit = rows[0], _held(owned, need["device"], need["module"], need["by"])
    out = {"a": named.get(str(r["by"]), str(r["by"])), "lines": [str(r["by"])], "b": need["part"], "need": need["key"], "by": "design", "says": str(r.get("how") or "The design names it and does not say how."), "state": "not_known"}
    number = lambda v: float(v) if isinstance(v, (int, float)) and not isinstance(v, bool) else None  # noqa: E731
    volts, amps, ohm = number(r.get("v")), number(r.get("a")), number(r.get("ohm"))
    if need["what"] == "power" and volts and amps:
        way = [{"part": named.get(str(w.get("part")), str(w.get("part"))).split(",")[0], "mohm": number(w.get("mohm")), "basis": str(w.get("basis") or ""), "measured": w.get("measured"), "page": w.get("page")}
               for w in r["in_the_way"] if isinstance(w, dict)] if isinstance(r.get("in_the_way"), list) else []
        draws = limit.get("a") or max((a for a in splice_ask._draw(need["figures"]) if a), default=None)
        low, high = limit.get("v") or splice_ask._range(need["figures"], "v") or (None, None)
        if way and all(w["mohm"] for w in way) and draws and low:
            out["figures"] = load_sum(volts, draws, way, (low, max(high, need["figures"].get("limit_v") or 0)), asked)
            out["state"] = "reckoned" if out["figures"]["margin_v"] >= 0 and amps >= draws else "refused"
        elif (found := splice_ask.compare(need, {"figures": {"v": volts, "a": amps}}))["verdict"] in splice_ask.REFUSED:
            out.update(state="refused", says=found["why"])
    if need["what"] == "power":
        _stands_its_input(out, need, r, lines)
    if need["what"] == "power" and (fails := on_failure(need, r, set(named), {str(x["owned"]) for x in lines if x.get("owned")})):
        out["fails"] = fails | ({"by_name": named.get(fails["by"], fails["by"])} if fails.get("by") else {})
    if ohm is not None and limit.get("ohm"):
        low, high = limit["ohm"]
        out["figures"] = {"ohm": ohm, "asked_ohm": [low, high]}
        out["state"] = "reckoned" if low <= ohm <= high else "refused"
    return out


def look(record: dict[str, Any], have: list[dict[str, Any]] | None = None, have_maps: list[str | None] | None = None, bom: Any = None, owned: dict[str, Any] | None = None, goal: str = "") -> dict[str, Any]:
    """{needs, without, unsaid}: what is still asked for, what a device does without what was taken out of it, and the devices nobody has said it of.
    ``bom``: the design's parts list; what it says meets a need stands as that need's join, unless a person joined something else."""
    # what the project says of its own devices stands for the words of the request, which name the same things otherwise
    named = {d["name"].lower() for d in record["devices"]}
    devices = [*record["devices"], *({"name": h["name"], "map": (have_maps or [])[i] if i < len(have_maps or []) else None, "modules": []} for i, h in enumerate(have or []) if not record["devices"] and h["name"].lower() not in named)]
    for t in record["taken"]:  # "Take this" is the word of the person: that module is used
        d = next((d for d in devices if t.get("device") in (d["name"], d.get("id") or d["name"])), None)  # an agent may name it by its id
        if d is None:
            d = {"name": t.get("device") or t["name"], "map": t.get("map"), "modules": []}
            devices.append(d)
        if not any(x.get("module") == t.get("module") for x in d.get("modules") or []):
            d["modules"] = [*(d.get("modules") or []), {"module": t.get("module"), "state": "used"}]
    sources = _sources(devices, record)
    needs, without, unsaid, shut = [], [], [], []
    for d in devices:
        m = maps().get(d.get("map") or "")
        if not m or d.get("aside"):  # the design takes nothing out of it
            continue
        fate = {x.get("module"): x.get("state") for x in d.get("modules") or []}
        kept = [x for x in m["modules"] if fate.get(x["id"]) in KEPT]
        gone = [x["id"] for x in m["modules"] if fate.get(x["id"]) in ("out", "replaced")]
        works = {x.get("module") for x in d.get("modules") or [] if x.get("needed_by")}
        if not kept:
            unsaid.append(d["name"])
            continue
        shut += [{"device": d["name"], "module": x["id"], "part": x["name"].split(":")[0], "taken": fate.get(x["id"]) == "used", "says": x["stays"]["say"]} for x in m["modules"] if x.get("stays")]
        kept = [x for x in kept if not x.get("stays")]
        if gone:
            found = splice_ask.without(m["id"], gone)
            without.append({"device": d["name"], "removed": gone, "names": [x["name"].split(":")[0] for x in m["modules"] if x["id"] in gone], "then": found["then"], "why": found["why"],
                            "models": sorted({n for p in found.get("parts") or [] for n in p.get("models") or []}), "nobody_says": found.get("nobody_says") or []})
        for x, n in splice_ask.met_outside(kept):
            if n["what"] not in ASKED or fate.get(x["id"]) != "used" and x["id"] not in works and not any((j.get("need") or "").startswith(f"{d['name']}/{x['id']}/") for j in record["joins"]):
                continue  # what only stays in its device asks for nothing here, unless a used part works through it or somebody joined it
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
                    elif s.get("unsaid") and found["verdict"] == splice_ask.FITS:
                        found = {"verdict": "would fit, if it still works", "why": f"{found['why']}. Nobody has said yet whether it is used, left out or dead"}
                    row["sources"].append({"name": s["name"], "device": s.get("device"), "id": s.get("id"), "between": bool(s.get("between")), "verdict": found["verdict"], "state": state_of(found["verdict"]), "why": found["why"], "gives_v": (splice_ask._range(s["figures"], "v") or [None])[-1], "volts": splice_ask._range(s["figures"], "v"),
                                           "missing": _between(n, found["missing"]) if found.get("missing") else None})
                row["sources"].sort(key=lambda s: splice_ask._ORDER.index(s["verdict"]) if s["verdict"] in splice_ask._ORDER else 1)
            needs.append(row)
    joins = [{**j, "state": "refused", "says": s["says"], "missing": None} if (s := next((s for s in shut if str(j.get("need") or "").startswith(f"{s['device']}/{s['module']}/")), None)) else j for j in judged(record, needs)]
    done = {j.get("need") for j in joins}
    joins += [j for n in needs if n["key"] not in done and (j := designed(n, bom, owned, _asked(goal)))]
    whole = [{**d, "map": maps().get(d.get("map") or "")} for d in devices]
    supplies = bench_load.together(whole, joins, sources)
    joins = bench_load.tighten(joins, supplies)  # what hangs on one supply is judged together, and only ever more strictly
    runs = bench_run.runs(whole, needs, joins, sources)
    return {"needs": needs, "without": without, "unsaid": unsaid, "joins": joins, "supplies": supplies, "runs": runs, "before": bench_before.before(whole, joins, runs), "fed": bench_fed.fed(needs, joins), "shut": shut, "rule": RULE}


def _asked(goal: str) -> dict[str, float] | None:
    """The first volts and amps written in the request, both or nothing."""
    found = splice_ask._supply(goal)["figures"] if goal else {}
    return found if {"v", "a"} <= set(found) else None


def of_job(state: dict[str, Any], have_maps: list[str | None], home: Any = None) -> dict[str, Any]:
    """``look`` for a project of the app, with what its design says itself. ``home``: where its papers lie when ``job_dir`` is only what is seen of it."""
    import json
    from pathlib import Path

    from . import design_papers, splice_record

    def read(at: Path) -> Any:
        try:
            return json.loads(at.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return None

    job, request = Path(state["job_dir"]), state.get("request") or {}
    owned = next((found for at in (job, Path(home or job)) if (found := read(at / "owned.json"))), None)
    bom = design_papers.machine(job).get("bom")
    return look(splice_record.as_designed(splice_record.load(job), bom), request.get("have"), have_maps, bom, owned, str(request.get("goal") or ""))


def judged(record: dict[str, Any], needs: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """The joins of the record, each held against the maps again: one that names a need gets today's verdict, whatever was written down."""
    by = {n["key"]: n for n in needs}
    out = []
    for j in record["joins"]:
        need = by.get(j.get("need") or "")
        source = next((s for s in need["sources"] if s["name"] == j.get("a")), None) if need else None
        out.append({**j, **({"state": source["state"], "says": source["why"], "missing": source["missing"]} if source else {**_unproven(j)})})
    return out


def _unproven(j: dict[str, Any]) -> dict[str, Any]:
    """A join HS has nothing to hold against: a refusal is taken as it stands, a "fits" is the word of whoever wrote it and stays not known."""
    state = j.get("state")
    return {"state": state} if state in ("refused", "missing") else {"state": "not_known", **({"claimed": "fits"} if state == "fits" else {})}


def refused(record: dict[str, Any], have: list[dict[str, Any]] | None = None, have_maps: list[str | None] | None = None) -> list[dict[str, Any]]:
    """The joins that would destroy something or cannot run, so that they are never written down as made; and a part taken that has to stay where it is."""
    found = look(record, have, have_maps)
    return [*({"a": x["part"], "b": "anything, and not taken out", "state": "refused", "says": x["says"]} for x in found["shut"] if x["taken"]),
            *(j for j in found["joins"] if j.get("need") and j["state"] == "refused")]


def for_brief(record: dict[str, Any]) -> str:
    """What the person took and joined before the design began, for the designer's brief; empty when they left it all to HS."""
    lines = [f"- {t['name']} out of {t.get('device') or 'an old device'} (map `{t.get('map')}`, module `{t.get('module')}`): use it." for t in record["taken"]]
    lines += [f"- {m.get('module')} of {d['name']} (map `{d.get('map')}`): {'use it' if m.get('state') == 'used' else 'the client took back that it is used; leave it open unless the design needs it'}." for d in record["devices"] for m in d.get("modules") or [] if m.get("by") == "person"]
    lines += [f"- Put in between: {m['name']}. No product is chosen; find one, and show that it stands what goes in and gives what is named." for m in record["made"] if m.get("buy")]
    lines += [f"- {j.get('a')} feeds {j.get('b')}: {j.get('says') or 'not known whether it fits'}." for j in record["joins"] if j.get("need")]
    return "\n".join(["", "## What the client chose on the screen", "", "Keep these choices. Where one cannot work, say so and why; do not change it silently.", *lines, ""]) if lines else ""
