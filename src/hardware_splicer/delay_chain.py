"""Add up the delays between joined devices, from a cause to what a person sees, and hold them against a limit.

    PYTHONPATH=src python -m hardware_splicer.delay_chain spec.json

When a function is spliced out of one device into another, each brings its own delay: a phone queues frames, a projector
holds one back, a motor lags. The parts pass their own tests and the machine is still late, or two of its effects come apart.

* A **stage** adds a fixed time (``ms``), a range (``[least, most]`` or ``[least, usual, most]``), or a wait for the next
  tick of a clock (``{"every_ms": 16.7}``): anywhere from nothing to one whole tick.
* A **chain** is a list of stages. ``ahead_ms`` is how much earlier the chain is started on purpose, when the moment can be
  foreseen (a beat, a planned move); it takes off the steady part and never the spread.
* **limit** is how late, and how early, the end may come. ``"sound_and_picture"`` takes the limits of ITU-R BT.1359-1 for
  noticing: the picture may trail its sound by 45 ms and lead it by 125 ms.
* **together** compares two chains with the same cause. With ``speed`` (and its ``unit``) the time between them is also
  given as a distance: how far a moving thing has gone before the other catches up.

Worst cases add; the usual spread is the root of the squares, for stages that do not depend on each other. Every stage says
where its figure comes from (``basis``: measured, published, calculated or assumed); a chain held up by assumptions says so.
"""
from __future__ import annotations

import argparse
import json
import math
import sys
from pathlib import Path
from typing import Any

SCHEMA = "hardware_splicer.delay_chain.v1"
BASES = ("measured", "published", "calculated", "assumed")
LIMITS = {"sound_and_picture": {"late_ms": 45.0, "early_ms": 125.0,
                                "source": "ITU-R BT.1359-1 (1998): noticed when sound leads by about 45 ms or trails by about 125 ms"}}


def _span(stage: dict[str, Any]) -> tuple[float, float, float]:
    """(least, usual, most) of one stage, in ms."""
    name = stage.get("name", "?")
    if ("ms" in stage) == ("every_ms" in stage):
        raise ValueError(f"stage '{name}': give either ms or every_ms")
    if "every_ms" in stage:
        every = float(stage["every_ms"])
        got = (0.0, every / 2, every)
    else:
        ms = stage["ms"]
        nums = [float(v) for v in ms] if isinstance(ms, (list, tuple)) else [float(ms)]
        if len(nums) not in (1, 2, 3):
            raise ValueError(f"stage '{name}': ms is a number, [least, most] or [least, usual, most]")
        got = (nums[0], nums[1] if len(nums) == 3 else (nums[0] + nums[-1]) / 2, nums[-1])
    if not all(math.isfinite(v) for v in got) or got[0] < 0 or not got[0] <= got[1] <= got[2]:
        raise ValueError(f"stage '{name}': delays must be zero or more, in rising order")
    return got


def _chain(chain: dict[str, Any]) -> dict[str, Any]:
    stages, spans = [], []
    if not chain.get("stages"):
        raise ValueError(f"chain '{chain.get('name', '?')}' has no stages")
    for stage in chain["stages"]:
        basis = stage.get("basis", "assumed")
        if basis not in BASES:
            raise ValueError(f"stage '{stage.get('name', '?')}': basis is one of {', '.join(BASES)}")
        low, usual, high = _span(stage)
        spans.append((low, usual, high))
        stages.append({"name": stage.get("name", "?"), "least_ms": low, "usual_ms": usual, "most_ms": high, "basis": basis,
                       **({"source": stage["source"]} if stage.get("source") else {})})
    ahead = float(chain.get("ahead_ms", 0))
    low, usual, high = (sum(s[i] for s in spans) - ahead for i in range(3))
    guessed = sum(s["usual_ms"] for s in stages if s["basis"] == "assumed")
    total = usual + ahead
    return {"name": chain.get("name", "?"), "stages": stages, "ahead_ms": ahead, "least_ms": low, "usual_ms": usual, "most_ms": high,
            "usual_spread_ms": math.sqrt(sum(((h - l) / 2) ** 2 for l, _, h in spans)), "assumed_share": guessed / total if total else 0.0,
            "longest_stage": max(stages, key=lambda s: s["usual_ms"])["name"]}


def _hold(name: str, low: float, high: float, late: float | None, early: float | None, problems: list[str]) -> bool | None:
    if late is None and early is None:
        return None
    ok = True
    if late is not None and high > late + 1e-9:
        problems.append(f"{name}: up to {high:.0f} ms late, and {late:.0f} ms is the limit")
        ok = False
    if early is not None and low < -early - 1e-9:
        problems.append(f"{name}: up to {-low:.0f} ms early, and {early:.0f} ms is the limit")
        ok = False
    return ok


def check(spec: dict[str, Any]) -> dict[str, Any]:
    """``spec``: {"chains": [{name, stages, ahead_ms?, limit?: "sound_and_picture" | {late_ms?, early_ms?}}],
    "together": [{first, second, apart_ms?, speed?, unit?, off_by?}]}."""
    problems: list[str] = []
    warnings: list[str] = []
    if not spec.get("chains"):
        raise ValueError("give at least one chain")
    chains: dict[str, dict[str, Any]] = {}
    for item in spec["chains"]:
        got = _chain(item)
        if got["name"] in chains:
            raise ValueError(f"two chains are called '{got['name']}'")
        limit = item.get("limit")
        if isinstance(limit, str):
            if limit not in LIMITS:
                raise ValueError(f"limit '{limit}' is not known; use {', '.join(LIMITS)} or give late_ms and early_ms")
            limit = LIMITS[limit]
        if limit:
            got["limit"] = dict(limit)
            got["ok"] = _hold(got["name"], got["least_ms"], got["most_ms"], limit.get("late_ms"), limit.get("early_ms"), problems)
            if got["ok"] is False and got["most_ms"] - got["least_ms"] > (limit.get("late_ms") or 0) + (limit.get("early_ms") or math.inf):
                problems[-1] += "; starting earlier cannot mend it, the spread alone is wider than the limit"
            if got["ok"] and got["assumed_share"] > 0.5:
                warnings.append(f"{got['name']}: holds, but {got['assumed_share']:.0%} of its usual delay is assumed, not measured or published")
        chains[got["name"]] = got
    pairs = []
    for item in spec.get("together") or []:
        for key in ("first", "second"):
            if item.get(key) not in chains:
                raise ValueError(f"together: no chain is called '{item.get(key)}'")
        a, b = chains[item["first"]], chains[item["second"]]
        low, high = b["least_ms"] - a["most_ms"], b["most_ms"] - a["least_ms"]
        pair: dict[str, Any] = {"first": a["name"], "second": b["name"], "second_later_by_ms": {"least": low, "usual": b["usual_ms"] - a["usual_ms"], "most": high}}
        worst = max(abs(low), abs(high))
        if item.get("apart_ms") is not None:
            pair["ok"] = worst <= float(item["apart_ms"]) + 1e-9
            if not pair["ok"]:
                usual = b["usual_ms"] - a["usual_ms"]
                fix = max(abs(low - usual), abs(high - usual))
                problems.append(f"{b['name']} and {a['name']} come up to {worst:.0f} ms apart, and {float(item['apart_ms']):.0f} ms is the limit"
                                + (f"; start {(b if usual > 0 else a)['name']} {abs(usual):.0f} ms earlier and {fix:.0f} ms is left" if abs(usual) >= 1 else ""))
        if item.get("speed") is not None:
            unit = str(item.get("unit", "mm"))
            far = worst / 1000 * abs(float(item["speed"]))
            pair["off_by"] = {"value": far, "unit": unit, "at_speed_per_s": float(item["speed"])}
            if item.get("off_by") is not None and far > float(item["off_by"]) + 1e-9:
                pair["ok"] = False
                problems.append(f"at {float(item['speed']):g} {unit} a second, {b['name']} is up to {far:.3g} {unit} off, and {float(item['off_by']):g} {unit} is the limit")
        pairs.append(pair)

    def tidy(v: Any) -> Any:
        return {k: tidy(x) for k, x in v.items()} if isinstance(v, dict) else [tidy(x) for x in v] if isinstance(v, list) else round(v, 3) if isinstance(v, float) else v

    return {"schema": SCHEMA, "ok": not problems, "chains": tidy(list(chains.values())), "together": tidy(pairs), "problems": problems, "warnings": warnings,
            "claim_boundary": "A sum of the delays that were given. It finds a machine that cannot be in time; only a measurement on the joined devices shows that one is."}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("spec", type=Path)
    res = check(json.loads(ap.parse_args(argv).spec.read_text(encoding="utf-8")))
    print(json.dumps(res, indent=2))
    return 0 if res["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
