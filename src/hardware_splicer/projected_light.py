"""Where a projector's picture lands, how large, how straight and how bright, straight on or by way of a mirror.

    PYTHONPATH=src python -m hardware_splicer.projected_light spec.json

A projector is a point of light behind a frame. Its throw ratio gives the picture's width at a distance; its light, less what
mirrors and filters take, is spread over the picture's area. Everything here follows from tracing the rays of the frame's edge:

* **size**: width = distance / throw ratio, on a surface square to the light;
* **shape**: on a slanted surface the picture stretches and leans (keystone). The module gives the four corners on the surface, how
  crooked they are, and the largest upright picture of the same shape that still fits, with its share of the pixels;
* **light**: lux = lumens x what is kept / area, the dimmest corner beside the mean, and the contrast against the room's own light;
* **mirror**: how large it must be to catch the whole beam where it stands, and what is cut when it is smaller.

Angles are of the surface against the light's middle ray: ``turn_deg`` sideways, ``rise_deg`` up or down; a beam thrown up at a
ceiling at 30 degrees above level meets it at ``rise_deg: 60``. A flat mirror moves the picture and turns it over; it does not
change this geometry, so ``distance_m`` counts the whole way, lens to mirror to surface.
"""
from __future__ import annotations

import argparse
import json
import math
import sys
from pathlib import Path
from typing import Any

SCHEMA = "hardware_splicer.projected_light.v1"


def _hit(u: float, v: float, tr: float, shape: float, shift: float, dist: float, turn: float, rise: float) -> tuple[float, float, float]:
    """Where the frame point (u right, v up, from -0.5 to 0.5) meets the surface: x and y along it in metres, and the light there
    against the light square on at the same distance along the middle ray."""
    dx, dy = u / tr, (v + shift) * shape / tr
    # surface axes: right and up on it, and its normal, in the light's own axes (z along the lens)
    st, ct, sr, cr = math.sin(turn), math.cos(turn), math.sin(rise), math.cos(rise)
    right, up, normal = (ct, 0.0, st), (-st * sr, cr, ct * sr), (-st * cr, -sr, ct * cr)
    slope = dx * normal[0] + dy * normal[1] + normal[2]
    if slope <= 1e-6:
        raise ValueError("the surface is turned so far that part of the light never meets it")
    t = dist * normal[2] / slope
    p = (dx * t, dy * t, t - dist)
    return sum(a * b for a, b in zip(p, right)), sum(a * b for a, b in zip(p, up)), (slope / normal[2]) ** 3 * normal[2]


def _area(quad: list[tuple[float, float]]) -> float:
    return abs(sum(a[0] * b[1] - b[0] * a[1] for a, b in zip(quad, quad[1:] + quad[:1]))) / 2


def _upright(quad: list[tuple[float, float]], shape: float) -> tuple[float, float, float]:
    """(width, x, y) of the largest upright rectangle of this shape inside a four-cornered outline."""
    turn = 1 if sum(a[0] * b[1] - b[0] * a[1] for a, b in zip(quad, quad[1:] + quad[:1])) > 0 else -1
    edges = []  # each as (nx, ny, c) with nx x + ny y + c >= 0 inside
    for a, b in zip(quad, quad[1:] + quad[:1]):
        nx, ny = -(b[1] - a[1]) * turn, (b[0] - a[0]) * turn
        edges.append((nx, ny, -(nx * a[0] + ny * a[1])))

    def middle(w: float) -> tuple[float, float] | None:
        """A middle from which a rectangle this wide stays inside every edge, if there is one."""
        kept = [(nx, ny, c - (abs(nx) * w + abs(ny) * w * shape) / 2) for nx, ny, c in edges]
        spots = []
        for i, (a, b, c) in enumerate(kept):
            for d, e, f in kept[i + 1:]:
                det = a * e - b * d
                if abs(det) > 1e-12:
                    spots.append(((b * f - c * e) / det, (c * d - a * f) / det))
        good = [p for p in spots if all(a * p[0] + b * p[1] + c >= -1e-9 for a, b, c in kept)]
        return (sum(p[0] for p in good) / len(good), sum(p[1] for p in good) / len(good)) if good else None

    low, high = 0.0, max(p[0] for p in quad) - min(p[0] for p in quad)
    for _ in range(50):
        mid = (low + high) / 2
        low, high = (mid, high) if middle(mid) else (low, mid)
    return (low, *(middle(low) or (0.0, 0.0)))


def mirror_needs(from_lens_mm: float, meets_deg: float, tall: float, wide: float, lens_mm: float, round_: bool = False) -> tuple[float, float, float] | None:
    """(towards the lens, away from it, across) in mm: how far the glass must reach from the beam's middle to catch a beam of half angles
    ``tall`` and ``wide`` (radians), and its whole width; ``round_`` for a cone instead of a frame. A slanted glass is met further out at
    the end that leans away from the lens, so the two reaches differ. None when the beam's far edge never meets the glass."""
    a = math.radians(meets_deg)
    if a <= tall:
        return None
    far = from_lens_mm * math.sin(tall) / math.sin(a - tall)  # where the edge ray that leans towards the glass crosses it
    near = from_lens_mm * math.sin(tall) / math.sin(a + tall)
    edge = lens_mm / 2 / math.sin(a)
    # a frame is widest at its far edge; a cone somewhere between its side and its far point
    rays = [(math.tan(tall) * math.cos(t), math.tan(wide) * math.sin(t)) for t in (math.pi * i / 180 for i in range(181))] if round_ else [(math.tan(tall), math.tan(wide))]
    across = max(x * from_lens_mm / (1 - y / math.tan(a)) for y, x in rays)
    return near + edge, far + edge, 2 * (across + lens_mm / 2)


def check(spec: dict[str, Any]) -> dict[str, Any]:
    """``spec``: {"projector": {lumens?, throw_ratio, pixels: [w, h], lens_shift?: how far the picture's middle sits above the lens
    axis in picture heights (0.5: its lower edge is level with the lens)}, "distance_m", "turn_deg"?, "rise_deg"?, "keeps"?: [0.9, ...],
    "room_lux"?, "round"?: only a circle as tall as the frame is used, "mirror"?: {"from_lens_m", "size_mm": [along the slope, across],
    "meets_deg": 45, "lens_mm"?: 30, "off_axle_mm"?: how far the glass's middle sits from the axle, away from the lens; the middle ray taken as the picture's middle},
    "wants"?: {min_lux?, min_contrast?, min_width_m?, max_pixel_mm?}}."""
    pr = spec["projector"]
    tr, dist = float(pr["throw_ratio"]), float(spec["distance_m"])
    pw, ph = (int(v) for v in pr["pixels"])
    if tr <= 0 or dist <= 0 or pw <= 0 or ph <= 0:
        raise ValueError("throw_ratio, distance_m and pixels must be above zero")
    turn, rise = float(spec.get("turn_deg", 0)), float(spec.get("rise_deg", 0))
    if max(abs(turn), abs(rise)) >= 85:
        raise ValueError("turn_deg and rise_deg must stay under 85 degrees")
    shape, shift = ph / pw, float(pr.get("lens_shift", 0))
    where = [(-.5, .5), (.5, .5), (.5, -.5), (-.5, -.5)]
    hits = [_hit(u, v, tr, shape, shift, dist, math.radians(turn), math.radians(rise)) for u, v in where]
    quad = [(x, y) for x, y, _ in hits]
    side = [math.dist(quad[i], quad[(i + 1) % 4]) for i in range(4)]
    keeps = 1.0
    for k in spec.get("keeps") or []:
        if not 0 < float(k) <= 1:
            raise ValueError("keeps: shares of the light between 0 and 1")
        keeps *= float(k)
    area = _area(quad)
    width, x, y = _upright(quad, shape)
    res: dict[str, Any] = {"schema": SCHEMA, "square_on": {"width_m": round(dist / tr, 4), "height_m": round(dist / tr * shape, 4)},
                           "corners_m": {n: [round(p[0], 4), round(p[1], 4)] for n, p in zip(("top_left", "top_right", "bottom_right", "bottom_left"), quad)},
                           "edges_m": {n: round(s, 4) for n, s in zip(("top", "right", "bottom", "left"), side)},
                           "crooked": round(max(max(side[0], side[2]) / min(side[0], side[2]), max(side[1], side[3]) / min(side[1], side[3])), 4),
                           "straightened": {"width_m": round(width, 4), "height_m": round(width * shape, 4), "middle_m": [round(x, 4), round(y, 4)],
                                            "share_of_light": round(width * width * shape / area, 4)}, "area_m2": round(area, 4),
                           "pixel_mm": round(1000 * math.sqrt(area / (pw * ph)), 2)}
    problems, warnings = [], []
    lux = None
    if pr.get("lumens") is not None:
        lux = float(pr["lumens"]) * keeps / area
        # what the frame's points get differs by the slant and the longer way; the mean over the frame comes from the area
        grid = [_hit(i / 20 - .5, j / 20 - .5, tr, shape, shift, dist, math.radians(turn), math.radians(rise))[2] for i in range(21) for j in range(21)]
        flat = sum(1 / g for g in grid) / len(grid)
        res["light"] = {"lumens_on_surface": round(float(pr["lumens"]) * keeps, 1), "mean_lux": round(lux, 1), "dimmest_corner_lux": round(lux * min(h[2] for h in hits) * flat, 1)}
        if spec.get("room_lux") is not None and float(spec["room_lux"]) > 0:
            res["light"]["contrast"] = round((lux + float(spec["room_lux"])) / float(spec["room_lux"]), 2)
    m = spec.get("mirror")
    if m:
        meets = float(m.get("meets_deg", 45))
        if not 5 <= meets <= 90:
            raise ValueError("mirror: meets_deg is the angle between the light's middle ray and the glass, 5 to 90")
        tall = math.atan(shape / 2 / tr)
        need = mirror_needs(float(m["from_lens_m"]) * 1000, meets, tall, tall if spec.get("round") else math.atan(0.5 / tr), float(m.get("lens_mm", 30)), bool(spec.get("round")))
        size = [float(v) for v in m["size_mm"]]
        off = float(m.get("off_axle_mm", 0))
        res["mirror_needs_mm"] = dict(zip(("towards_lens", "away_from_lens", "across"), (round(v, 1) for v in need))) if need else None
        if need is None:
            problems.append("part of the light runs past the mirror: it meets the glass too flat")
        elif need[0] > size[0] / 2 - off + 1e-9 or need[1] > size[0] / 2 + off + 1e-9 or need[2] > size[1] + 1e-9:
            best = (need[1] - need[0]) / 2
            problems.append(f"the mirror cuts the picture: from the axle it needs {need[0]:.0f} mm towards the lens, {need[1]:.0f} away from it and {need[2]:.0f} across, "
                            f"and has {size[0] / 2 - off:g}, {size[0] / 2 + off:g} and {size[1]:g}"
                            + (f"; moved to {best:.0f} mm off the axle the same glass would do" if need[0] + need[1] <= size[0] and need[2] <= size[1] else ""))
    want = spec.get("wants") or {}
    light = res.get("light", {})
    for key, have, text in (("min_lux", light.get("mean_lux"), "{:.0f} lux on the surface, and {:g} is wanted"), ("min_contrast", light.get("contrast"), "contrast {:.1f} to 1 against the room, and {:g} is wanted"),
                            ("min_width_m", width, "the straight picture is {:.2f} m wide, and {:g} m is wanted")):
        if want.get(key) is None:
            continue
        if have is None:
            warnings.append(f"{key} is asked for, but lumens or room_lux is missing: not judged")
        elif have < float(want[key]) - 1e-9:
            problems.append(text.format(have, float(want[key])))
    if want.get("max_pixel_mm") is not None and res["pixel_mm"] > float(want["max_pixel_mm"]):
        problems.append(f"a picture point is {res['pixel_mm']:.1f} mm, and {float(want['max_pixel_mm']):g} mm is the most wanted")
    if res["crooked"] > 1.02:
        warnings.append(f"opposite edges differ by {res['crooked'] - 1:.0%}: straighten the picture, which leaves {res['straightened']['share_of_light']:.0%} of the light in it")
    return {**res, "ok": not problems, "problems": problems, "warnings": warnings,
            "claim_boundary": "Geometry and the light figures given. A projector's label is often far above what a meter finds; black is never quite black; measure lux on the real wall."}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("spec", type=Path)
    res = check(json.loads(ap.parse_args(argv).spec.read_text(encoding="utf-8")))
    print(json.dumps(res, indent=2))
    return 0 if res["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
