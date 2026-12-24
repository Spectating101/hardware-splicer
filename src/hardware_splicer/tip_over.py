"""Does it fall over? A standing thing under a push, on a slope, and with a mass that moves.

    PYTHONPATH=src python -m hardware_splicer.tip_over spec.json

Masses are points or boxes with a centre (mm, z up from the floor); feet are the corners of what touches the floor, or a round
base. For every edge of the footprint the module takes the moment that holds the thing down and gives:

* the **push** that lifts the far side, at a stated height: ``F = m g d / h`` with ``d`` the level distance from the centre of
  gravity to the edge (Newton metres about that edge; a light push high up is worse than a heavy one low down);
* the **slope** at which it goes by itself: ``atan(d / H)``, ``H`` the height of the centre of gravity. For a car on a tilt
  table this is the arctangent of NHTSA's static stability factor, half the track over the height;
* the push that makes it **slide** first, ``mu m g``, when a friction figure is given. Something that slides is often safer than
  something that stands fast and tips.

Limits come from the request, or from ``use``: ``"walked_past"`` holds it to a 10 degree lean in every direction, the tilt
commonly used in product stability tests, and to a push of a fifth of its weight (at most 250 N) at the top or at 1.5 m,
whichever is lower. These are HS's screening figures, not a certificate under any standard.
"""
from __future__ import annotations

import argparse
import json
import math
import sys
from pathlib import Path
from typing import Any

SCHEMA = "hardware_splicer.tip_over.v1"
G = 9.80665


def _hull(points: list[tuple[float, float]]) -> list[tuple[float, float]]:
    """Corners of the outline round the feet, anticlockwise."""
    pts = sorted(set(points))
    if len(pts) < 3:
        raise ValueError("feet: at least three points that are not in one line, or a round base")

    def half(seq):
        out: list[tuple[float, float]] = []
        for p in seq:
            while len(out) > 1 and (out[-1][0] - out[-2][0]) * (p[1] - out[-2][1]) - (out[-1][1] - out[-2][1]) * (p[0] - out[-2][0]) <= 0:
                out.pop()
            out.append(p)
        return out[:-1]

    hull = half(pts) + half(pts[::-1])
    if len(hull) < 3:
        raise ValueError("feet: the points lie in one line")
    return hull


def _edges(feet: dict[str, Any] | list, cx: float, cy: float) -> list[dict[str, Any]]:
    """Level distance from the centre of gravity to each edge, with the edge's outward direction."""
    if isinstance(feet, dict):
        r, x0, y0 = float(feet["round_mm"]) / 2, *(float(v) for v in feet.get("at", [0, 0]))
        off = math.hypot(cx - x0, cy - y0)
        ang = math.degrees(math.atan2(cy - y0, cx - x0)) if off > 1e-9 else 0.0
        return [{"edge": "round base", "towards_deg": round(ang, 1), "distance_mm": r - off}]
    hull = _hull([(float(x), float(y)) for x, y in feet])
    out = []
    for (x0, y0), (x1, y1) in zip(hull, hull[1:] + hull[:1]):
        length = math.hypot(x1 - x0, y1 - y0)
        nx, ny = (y1 - y0) / length, -(x1 - x0) / length
        out.append({"edge": f"({x0:g}, {y0:g}) to ({x1:g}, {y1:g})", "towards_deg": round(math.degrees(math.atan2(ny, nx)), 1),
                    "distance_mm": (x0 - cx) * nx + (y0 - cy) * ny})
    return out


def check(spec: dict[str, Any]) -> dict[str, Any]:
    """``spec``: {"masses": [{name, kg, at: [x, y, z], moves_to?: [[x, y, z], ...]}], "feet": [[x, y], ...] | {"round_mm", "at"?},
    "height_mm", "push_at_mm"?, "must_hold_n"?, "slope_deg"?, "friction"?, "use"?: "walked_past"}."""
    masses = spec.get("masses") or []
    if not masses:
        raise ValueError("masses: give at least one, each with kg and at [x, y, z]")
    for m in masses:
        if float(m["kg"]) <= 0 or len(m["at"]) != 3:
            raise ValueError(f"mass '{m.get('name', '?')}': kg above zero and at [x, y, z] in mm")
    total = sum(float(m["kg"]) for m in masses)
    height = float(spec["height_mm"])
    use = spec.get("use")
    if use not in (None, "walked_past"):
        raise ValueError("use: only 'walked_past' is known")
    push_at = float(spec.get("push_at_mm", min(height, 1500.0) if use else height))
    if push_at <= 0:
        raise ValueError("push_at_mm must be above the floor")
    must = spec.get("must_hold_n", min(250.0, 0.2 * total * G) if use else None)
    slope = spec.get("slope_deg", 10.0 if use else None)
    # each moving mass in turn at each of its places, the others where they start: the worst counts
    poses = [("as it stands", [m["at"] for m in masses])]
    for i, m in enumerate(masses):
        for p in m.get("moves_to") or []:
            poses.append((f"{m.get('name', '?')} at {list(p)}", [p if j == i else q["at"] for j, q in enumerate(masses)]))
    push = lean = None  # the edge a push tips it over and the edge a slope does can differ, and so can the pose
    for pose, places in poses:
        cg = [sum(float(m["kg"]) * float(p[k]) for m, p in zip(masses, places)) / total for k in range(3)]
        for e in _edges(spec["feet"], cg[0], cg[1]):
            if cg[2] <= 0:
                raise ValueError("the centre of gravity is not above the floor")
            row = {**e, "pose": pose, "centre_mm": [round(v, 1) for v in cg], "push_to_tip_n": total * G * e["distance_mm"] / push_at,
                   "tips_at_slope_deg": math.degrees(math.atan2(e["distance_mm"], cg[2]))}
            push = row if push is None or row["push_to_tip_n"] < push["push_to_tip_n"] else push
            lean = row if lean is None or row["tips_at_slope_deg"] < lean["tips_at_slope_deg"] else lean
    problems, warnings = [], []

    def when(row: dict[str, Any]) -> str:
        return f" ({row['pose']})" if len(poses) > 1 else ""

    if push["distance_mm"] <= 0:
        problems.append(f"it falls by itself: the centre of gravity is {-push['distance_mm']:.0f} mm outside the feet ({push['pose']})")
    else:
        if must is not None and push["push_to_tip_n"] < float(must) - 1e-9:
            need = float(must) * push_at / (total * G)
            more = (float(must) * push_at - total * G * push["distance_mm"]) / (G * push["distance_mm"])
            problems.append(f"a push of {push['push_to_tip_n']:.0f} N ({push['push_to_tip_n'] / G:.1f} kg) at {push_at:.0f} mm tips it{when(push)}, and it must hold {float(must):.0f} N: "
                            f"feet {need - push['distance_mm']:.0f} mm further out on that side, or {more:.0f} kg more low over the middle, would do")
        if slope is not None and lean["tips_at_slope_deg"] < float(slope) - 1e-9:
            problems.append(f"it goes over at a {lean['tips_at_slope_deg']:.1f} degree slope{when(lean)}, and it must stand on {float(slope):g} degrees")
    slides = None
    if spec.get("friction") is not None:
        slides = float(spec["friction"]) * total * G
        if push["distance_mm"] > 0 and must is not None and slides < float(must):
            warnings.append(f"it slides at {slides:.0f} N before the {float(must):.0f} N push is reached")
    else:
        warnings.append("no friction figure given: whether it slides before it tips is not judged")
    if spec.get("must_hold_n") is None and not use:
        warnings.append("no limit given: figures only")
    push, lean = ({k: round(v, 2) if isinstance(v, float) else v for k, v in row.items()} for row in (push, lean))
    return {"schema": SCHEMA, "ok": not problems, "mass_kg": round(total, 3), "weakest_push": push, "weakest_slope": lean, "push_at_mm": push_at,
            "must_hold_n": round(float(must), 1) if must is not None else None, "must_stand_on_deg": slope,
            "slides_at_n": round(slides, 1) if slides is not None else None, "first": None if slides is None else "slides" if slides < push["push_to_tip_n"] else "tips",
            "problems": problems, "warnings": warnings,
            "claim_boundary": "A slow push on a stiff thing on a hard floor. A run into it, carpet, a stair edge or a loose joint is worse; pull it with a scale before people stand near it."}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("spec", type=Path)
    res = check(json.loads(ap.parse_args(argv).spec.read_text(encoding="utf-8")))
    print(json.dumps(res, indent=2))
    return 0 if res["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
