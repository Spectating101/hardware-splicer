"""Everything that hangs on one supply, taken together. A join is judged by itself: three parts that each get by on an adapter can be too much for it at once.

``together(...)`` gives a row for every supply that feeds something: its loads, what they draw at the least and at the most, what it surely and what it at best gives,
and whether that is enough. Parts without a figure are named and never counted as nothing. The answer can only make a join stricter (``tighten``), never better.
"""
from __future__ import annotations

from typing import Any

from . import bench_run, splice_ask

KEPT = frozenset({"used", "stays"})
ENOUGH, TIGHT, TOO_MUCH, UNKNOWN = "enough", "not certain", "too much", "not known"


def _amps(figures: dict[str, Any], volts: list[float] | None) -> tuple[float, float] | None:
    """What a part draws, at the least and at the most, at the volts it gets."""
    if volts and "coil_ohm" in figures and (held := bench_run.standstill(volts, figures)):  # a motor that begins to turn takes what it takes held fast, at these volts
        return held[0], held[1]
    least, most = splice_ask._draw(figures)
    if not most and volts and (watts := splice_ask._range(figures, "w")):
        must = splice_ask._range(figures, "w", ("max",))  # "w_max" alone says what it takes at most, not what it cannot do without
        least, most = must[0] / volts[1] if must else 0.0, watts[1] / volts[0]
    return (float(least or 0.0), float(most)) if most else None


def _loads(devices: list[dict[str, Any]], joins: list[dict[str, Any]], source: dict[str, Any], volts: list[float] | None) -> list[dict[str, Any]]:
    fed = {j.get("need") for j in joins if j.get("need") and j.get("a") == source["name"] and j.get("state") not in ("refused", "missing")}
    out = []
    for d in devices:
        whole = d.get("map") or {}
        fate = {x.get("module"): x.get("state") for x in d.get("modules") or []}
        at_home = d["name"] == source.get("device")
        giver = next((m for m in whole.get("modules") or [] if m["id"] == source.get("module")), None) if at_home else None
        for m in whole.get("modules") or []:
            for i, n in enumerate(m["needs"]):
                if n["what"] != "power":
                    continue
                joined = f"{d['name']}/{m['id']}/{i}" in fed
                inside = bool(giver) and fate.get(m["id"]) in KEPT and m["id"] != giver["id"] and (giver["id"] in m["joined"]["to"] or m["id"] in giver["joined"]["to"]) and _meant(n, giver)
                if joined or inside:
                    amps = _amps(n.get("figures") or {}, volts)
                    out.append({"device": d["name"], "module": m["id"], "part": m["name"].split(":")[0].split(" with ")[0].split(" (")[0], "inside": inside and not joined, "a": [round(x, 2) for x in amps] if amps else None})
    return out


def _meant(need: dict[str, Any], giver: dict[str, Any]) -> bool:
    """Whether this way in is the one its own supply uses at home: its volts are what the supply gives."""
    asks = splice_ask._range(need.get("figures") or {}, "v")
    return any(o["what"] == "power" and (gives := splice_ask._range(o.get("figures") or {}, "v")) and asks and gives[0] <= asks[1] * 1.05 and gives[1] >= asks[0] * 0.95 for o in giver.get("offers") or [])


def _sum(rows: list[dict[str, Any]], at: int) -> float:
    return round(sum(r["a"][at] for r in rows if r["a"]), 2)


def _a(x: float) -> str:
    return f"{x:.2f}".rstrip("0").rstrip(".") + " A"


def _draw_words(rows: list[dict[str, Any]]) -> str:
    return f"{_names(rows)} may ask for" if len(rows) == 1 else f"{_names(rows)} together may ask for"


def _names(rows: list[dict[str, Any]]) -> str:
    whose = len({r["device"] for r in rows}) > 1
    names = [f"{r['part']} of {r['device']}" if whose else r["part"] for r in rows]
    return names[0] if len(names) == 1 else f"{', '.join(names[:-1])} and {names[-1]}"


def together(devices: list[dict[str, Any]], joins: list[dict[str, Any]], sources: list[dict[str, Any]]) -> list[dict[str, Any]]:
    out = []
    for s in sources:
        f = s.get("figures") or {}
        volts, gives = splice_ask._range(f, "v"), splice_ask._range(f, "a") or splice_ask._range({"a": f.get("a_max", 0)}, "a")
        loads = _loads(devices, joins, s, volts)
        if not any(not x["inside"] for x in loads):
            continue  # what only works in its own device as it always did is no question
        least, most = _sum(loads, 0), _sum(loads, 1)
        dumb = [x for x in loads if not x["a"]]
        row = {"supply": s["name"], "v": volts, "gives_a": gives, "loads": loads, "least_a": least, "most_a": most, "without_figure": [x["part"] for x in dumb]}
        more = f" For {_names(dumb)} HS has no figure: that comes on top." if dumb else ""
        if not gives:
            row.update(state=UNKNOWN, says=f"How much current {s['name']} gives is not known, so whether it is enough for {_names(loads)} is not either.")
        elif least > gives[1] * 1.0001:
            row.update(state=TOO_MUCH, says=f"{_draw_words(loads)} at least {_a(least)}, and {s['name']} gives {_a(gives[1])} at best. Its voltage falls or it switches off: give one of them a supply of its own.{more}")
        elif most > gives[0] * 1.0001 or dumb:
            row.update(state=TIGHT, says=f"{_draw_words(loads)} {_a(least)} to {_a(most)}, and {s['name']} gives {_a(gives[0])}{f' to {_a(gives[1])}, by model' if gives[1] != gives[0] else ''}. {'All at once it is too much' if most > gives[1] else 'It is enough only with the stronger model' if most > gives[0] else 'What has a figure gets by'}.{more}")
        else:
            row.update(state=ENOUGH, says=f"{_draw_words(loads)} at most {_a(most)}, and {s['name']} gives {_a(gives[0])}: enough, with {_a(round(gives[0] - most, 2))} to spare.")
        out.append(row)
    return out


def tighten(joins: list[dict[str, Any]], rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """The joins again, none better than its supply can carry with all that hangs on it."""
    by = {r["supply"]: r for r in rows if sum(not x["inside"] for x in r["loads"]) + sum(x["inside"] for x in r["loads"]) > 1}
    out = []
    for j in joins:
        r = by.get(j.get("a")) if j.get("need") else None
        if r and r["state"] == TOO_MUCH and j.get("state") not in ("refused", "missing"):
            j = {**j, "state": "refused", "says": r["says"], "with": r["supply"]}
        elif r and r["state"] in (TIGHT, UNKNOWN) and j.get("state") in ("fits", "reckoned"):
            j = {**j, "state": "not_known", "says": f"{j.get('says') or 'Alone it fits'}. But not alone on it: {r['says']}", "with": r["supply"]}
        out.append(j)
    return out
