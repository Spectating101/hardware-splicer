"""What a part that is fed does at any voltage: stays dark, runs, runs outside its papers, or may die.

``bands(figures)`` cuts the volts from 0 upwards into stretches, each with what the part does there and why HS says so. The borders are those that
``splice_ask.compare`` judges a supply by, so a screen that turns a knob and the verdict of a join never disagree. A border nobody published is said to be missing:
above what a part works with it "may die" as long as no absolute limit is known. ``fed(needs, joins)`` gives it for every part in use that takes a voltage,
with the band it stands in now (``given``: the least and the most volts of what feeds it). Current is another matter: whether a supply can carry it is said by the join and by ``bench_load``.
"""
from __future__ import annotations

from typing import Any

from . import splice_ask

OFF, HOLDS, RUNS, BEYOND, DIES = "off", "holds", "runs", "beyond", "may die"
BAD = (RUNS, HOLDS, OFF, BEYOND, DIES)  # of a supply that wanders, the worst it can do counts


def bands(figures: dict[str, Any]) -> list[dict[str, Any]]:
    """[{from_v, to_v (None: no end), does, says}], upwards without gaps; empty where the map gives no DC volts or different makes ask for different ones."""
    v = splice_ask._range(figures, "v")
    if not v or "v_by_model" in figures or "v_mains" in figures or "v_ac" in figures:
        return []
    low, high = (v[0] * 0.95, v[0] * 1.05) if v[0] == v[1] else v
    limit, full = figures.get("limit_v"), figures.get("full_v")
    boots, stops = figures.get("boot_min_v"), figures.get("shutdown_v")
    asks = f"{v[0]:g} V" if v[0] == v[1] else f"{v[0]:g} to {v[1]:g} V"
    out: list[dict[str, Any]] = []

    def add(to: float | None, does: str, says: str) -> None:
        start = out[-1]["to_v"] if out else 0.0
        if to is None or to > start:
            out.append({"from_v": start, "to_v": to, "does": does, "says": says})

    begins = figures.get("start_v")
    if stops and boots and stops < boots <= low:
        add(stops, OFF, f"Below {stops:g} V it switches itself off.")
        add(boots, HOLDS, f"Between {stops:g} and {boots:g} V it goes on if it is already on, but does not start.")
        add(low, HOLDS, f"From {boots:g} V it can start; the map asks for {asks}, so here it may fail under load.")
    elif begins and begins < low:
        add(begins, OFF, f"Below about {begins:g} V nothing happens.")
        add(low, HOLDS, f"From about {begins:g} V it already does something, weaker than at the {asks} the map asks for.")
    else:
        add(low, OFF, f"It asks for {asks}. Below that HS does not count on it.")
    add(high, RUNS, f"It gets the {asks} it asks for.")
    if limit:
        add(limit, BEYOND, f"More than the {asks} it is made for, and still under the {limit:g} V that destroy it. Not a place to run it.")
        add(None, DIES, f"Above {limit:g} V it is destroyed.")
    elif full:
        add(full, BEYOND, f"Only a pack whose label allows {full:g} V goes this high. Read the label of yours.")
        add(None, DIES, f"More than its own pack ever gives ({full:g} V on the model seen). At what volts it is damaged nobody published; what the pack's label allows counts.")
    else:
        add(None, DIES, f"More than the {asks} it asks for. Nobody published what it stands, so count it as lost.")
    return out


def at(rows: list[dict[str, Any]], volts: float) -> dict[str, Any] | None:
    """The band these volts lie in. A border belongs to the band below it, as in ``compare``."""
    return next((b for b in rows if b["to_v"] is None or volts <= b["to_v"] * 1.0001), None)


def fed(needs: list[dict[str, Any]], joins: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """A row for every power need with volts in the map: {device, module, part, need, by, bands, given, does, says}. ``does`` is None while nothing feeds it."""
    joined = {j.get("need"): j for j in joins if j.get("need")}
    out = []
    for n in needs:
        rows = bands(n.get("figures") or {}) if n["what"] == "power" else []
        if not rows:
            continue
        j = joined.get(n["key"])
        source = next((s for s in n["sources"] if j and s["name"] == j.get("a")), None)
        volts = source.get("volts") if source else None
        row = {"device": n["device"], "module": n["module"], "part": n["part"], "need": n["key"], "by": n.get("by"), "bands": rows, "given": volts, "does": None, "says": "Nothing feeds it."}
        if j and volts:
            worst = max((at(rows, v) for v in volts), key=lambda b: BAD.index(b["does"]))
            row.update(does=worst["does"], says=worst["says"])
        elif j:
            row["says"] = "HS does not know what volts it is given."
        out.append(row)
    return out
