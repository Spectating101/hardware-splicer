"""One supply, several devices: does it carry them all, in every way they are used together?

    PYTHONPATH=src python -m hardware_splicer.shared_supply spec.json

Joined devices often end on one adapter, one USB port or one wall socket. Each was fine on its own supply. This module puts the
loads on their rails and works back to the source:

* a **load** takes watts or amps on a rail; ``peak`` is the most it takes for a moment (a motor starting, a radio sending);
* a **converter** makes one rail from another with an efficiency, and has its own limit;
* a **mode** names what runs together. With no modes everything runs at once;
* the source must carry each mode with ``margin`` to spare (a fifth, unless said otherwise), and its peak without any;
* a **cable** has a length and a gauge: the drop there and back is taken off, and a load that needs ``min_v`` must still get it.

Two supplies on one load, or a rail nothing feeds, are named. For a battery's runtime and fuses use ``energy_budget``.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

SCHEMA = "hardware_splicer.shared_supply.v1"
COPPER = 1.724e-8 * 1.08  # ohm metre at 20 C, taken to 40 C


def wire_ohm(gauge_awg: float, length_m: float) -> float:
    """Resistance of a copper pair, there and back."""
    area = 0.012668 * 92 ** ((36 - float(gauge_awg)) / 19.5) * 1e-6
    return COPPER * 2 * float(length_m) / area


def check(spec: dict[str, Any]) -> dict[str, Any]:
    """``spec``: {"source": {name?, v, a, cable?: {awg, m}}, "converters": [{name, from: rail, v, a?, efficiency}],
    "loads": [{name, on: rail, w | a, peak_w? | peak_a?, min_v?, cable?: {awg, m}}], "modes"?: {mode: [load, ...]}, "margin"?: 0.2}.
    The source's rail is called ``source``; a converter's rail has the converter's name."""
    src, margin = spec["source"], float(spec.get("margin", 0.2))
    volts, amps = float(src["v"]), float(src["a"])
    if volts <= 0 or amps <= 0:
        raise ValueError("source: v and a above zero")
    conv = {}
    for c in spec.get("converters") or []:
        if c["name"] in conv or c["name"] == "source":
            raise ValueError(f"two rails are called '{c['name']}'")
        if not 0 < float(c["efficiency"]) <= 1:
            raise ValueError(f"converter '{c['name']}': efficiency between 0 and 1")
        conv[c["name"]] = c
    for c in conv.values():
        seen, at = {c["name"]}, c["from"]
        while at != "source":
            if at not in conv:
                raise ValueError(f"converter '{c['name']}' is fed from '{at}', which is no rail here")
            if at in seen:
                raise ValueError(f"converters feed each other in a ring: {', '.join(sorted(seen))}")
            seen.add(at)
            at = conv[at]["from"]
    loads = {}
    for item in spec.get("loads") or []:
        if item["name"] in loads:
            raise ValueError(f"two loads are called '{item['name']}': a device on two supplies needs one name for each side")
        if item["on"] != "source" and item["on"] not in conv:
            raise ValueError(f"load '{item['name']}' is on '{item['on']}', which is no rail here")
        v = volts if item["on"] == "source" else float(conv[item["on"]]["v"])
        if ("w" in item) == ("a" in item):
            raise ValueError(f"load '{item['name']}': give either w or a")
        w = float(item["w"]) if "w" in item else float(item["a"]) * v
        peak = float(item["peak_w"]) if "peak_w" in item else float(item["peak_a"]) * v if "peak_a" in item else w
        if w < 0 or peak < w:
            raise ValueError(f"load '{item['name']}': a peak is at least the steady load, and neither is below zero")
        loads[item["name"]] = {**item, "watts": w, "peak": peak, "volts": v}
    if not loads:
        raise ValueError("loads: give at least one")
    modes = spec.get("modes") or {"everything at once": list(loads)}
    problems, warnings, out = [], [], []
    for name, members in modes.items():
        lost = [m for m in members if m not in loads]
        if lost:
            raise ValueError(f"mode '{name}' names loads that are not listed: {', '.join(lost)}")
        # the steady load of all, and the worst single peak on top of it: peaks of different devices rarely meet, and are said to here
        rails: dict[str, list[float]] = {}
        for m in members:
            chain, watts, peak = loads[m]["on"], loads[m]["watts"], loads[m]["peak"]
            while True:
                steady = rails.setdefault(chain, [0.0, 0.0, 0.0])
                steady[0] += watts
                steady[1] = max(steady[1], peak - watts)
                steady[2] += peak - watts
                if chain == "source":
                    break
                eff = float(conv[chain]["efficiency"])
                chain, watts, peak = conv[chain]["from"], watts / eff, peak / eff
        rows = {}
        for rail, (w, one, allp) in rails.items():
            v, top = (volts, amps) if rail == "source" else (float(conv[rail]["v"]), float(conv[rail]["a"]) if conv[rail].get("a") is not None else None)
            rows[rail] = {"steady_a": round(w / v, 3), "one_peak_a": round((w + one) / v, 3), "all_peaks_a": round((w + allp) / v, 3), "limit_a": top}
            what = str(src.get("name", "the supply")) if rail == "source" else rail
            if top is None:
                warnings.append(f"{rail}: no current limit given, so it is not judged")
            elif w / v > top * (1 - margin) + 1e-9:
                problems.append(f"{name}: {what} carries {w / v:.2f} A of {top:g} A" + (f", and {margin:.0%} should stay free" if w / v <= top else ": too much"))
            elif (w + one) / v > top + 1e-9:
                problems.append(f"{name}: a single peak brings {what} to {(w + one) / v:.2f} A of {top:g} A")
            elif (w + allp) / v > top + 1e-9:
                warnings.append(f"{name}: if every peak met, {what} would see {(w + allp) / v:.2f} A of {top:g} A")
        drop = rows["source"]["one_peak_a"] * wire_ohm(src["cable"]["awg"], src["cable"]["m"]) if src.get("cable") else 0.0
        ends = []
        for m in members:
            item = loads[m]
            own = (item["peak"] / item["volts"]) * wire_ohm(item["cable"]["awg"], item["cable"]["m"]) if item.get("cable") else 0.0
            v = item["volts"] - own - (drop if item["on"] == "source" else 0.0)
            ends.append({"load": m, "gets_v": round(v, 3)})
            if item.get("min_v") is not None and v < float(item["min_v"]) - 1e-9:
                problems.append(f"{name}: {m} gets {v:.2f} V at its peak and needs {float(item['min_v']):g} V; use a shorter or thicker cable")
        out.append({"mode": name, "rails": rows, "loads": ends, "source_w": round(rails["source"][0], 2)})
    return {"schema": SCHEMA, "ok": not problems, "modes": out, "problems": list(dict.fromkeys(problems)), "warnings": list(dict.fromkeys(warnings)),
            "claim_boundary": "Sums on the figures given. A supply's label is a promise of its maker; an old adapter should be loaded and measured before it is trusted."}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("spec", type=Path)
    res = check(json.loads(ap.parse_args(argv).spec.read_text(encoding="utf-8")))
    print(json.dumps(res, indent=2))
    return 0 if res["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
