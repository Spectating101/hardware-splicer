"""What has to be said before the first join is made: from the maps the dangers marked ``first``, from the run what it has to take care of, and what the reckoning rests on.

``before(devices, joins, runs)`` gives a few rows {say, why, about, from}. Nothing here is new knowledge. It is short on purpose: a long list is read by nobody.
"""
from __future__ import annotations

from typing import Any

from .bench_run import _who

MOST = 8


def before(devices: list[dict[str, Any]], joins: list[dict[str, Any]], runs: list[dict[str, Any]]) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    made = [j for j in joins if j.get("need") and j.get("state") not in ("refused", "missing")]
    for d in devices:
        whole = d.get("map") or {}
        if any(str(j["need"]).startswith(f"{d['name']}/") or str(j.get("a") or "").endswith(f" of {d['name']}") for j in made):
            out += [{"say": h["rule"], "why": h["say"], "about": d["name"], "from": _who(whole.get("evidence") or {}, h)} for h in whole.get("hazards") or [] if h.get("first")]
    for r in runs:
        if not r.get("by") or r["state"] == "refused":
            continue
        said = lambda say, why="": out.append({"say": say, "why": why, "about": r["part"], "from": []})  # noqa: E731, B023
        if r.get("moves") == "brushed":
            said(f"Count the wires of {r['part']} first. HS reckons with a brushed motor, which has two.", "Four or more is a stepper or a brushless motor, and then nothing said here of its motion holds.")
        for x in r.get("care") or []:
            said(x)
        if r.get("next") and r["next"].get("piece"):
            said("Plan 5 or 3.3 V for the controller as well.", "The driver board passes the motor's volts to the motor; the controller beside it needs its own.")
    seen: set[str] = set()
    return [x for x in out if not (x["say"] in seen or seen.add(x["say"]))][:MOST]
