"""Section properties of common structural steel shapes, from their dimensions (mm).

A column, mast or beam is checked with its area, second moment of area and section modulus. A designer states the
shape and its dimensions; HS computes the properties rather than taking them on trust. Shapes:

* ``rect_tube``: rectangular or square hollow section ``{"b", "h", "t"}`` (bending about the axis parallel to ``b``;
  sharp corners, a little conservative against rolled tubes with rounded corners);
* ``h_beam``: H or I section ``{"h", "b", "tw", "tf"}`` (strong axis; root radii ignored, slightly conservative);
* ``round_tube``: ``{"d", "t"}``; ``solid_rect``: ``{"b", "h"}``.

Yield strengths by grade (MPa, thickness up to 16 mm): SS400 245 (CNS/JIS), A36 250, S275 275, SM490/S355 325/355.
"""
from __future__ import annotations

import math
from typing import Any

STEEL_DENSITY = 7.85e-6  # kg/mm^3
YIELD_MPA = {"SS400": 245.0, "A36": 250.0, "S275": 275.0, "SM490": 325.0, "S355": 355.0, "STKR400": 245.0,
             "STKR490": 325.0}
E_STEEL = 206_000.0


def properties(section: dict[str, Any]) -> dict[str, float]:
    """``{"kind": ..., dims}`` -> area_mm2, i_mm4 (strong axis), z_mm3 (elastic modulus), depth_mm, kg_per_m."""
    kind = section["kind"]
    if kind == "rect_tube":
        b, h, t = (float(section[k]) for k in ("b", "h", "t"))
        if 2 * t >= min(b, h):
            raise ValueError("rect_tube wall too thick for its size")
        area = b * h - (b - 2 * t) * (h - 2 * t)
        inertia = (b * h ** 3 - (b - 2 * t) * (h - 2 * t) ** 3) / 12
        depth = h
    elif kind == "h_beam":
        h, b, tw, tf = (float(section[k]) for k in ("h", "b", "tw", "tf"))
        if 2 * tf >= h or tw >= b:
            raise ValueError("h_beam flanges or web too thick for its size")
        area = 2 * b * tf + (h - 2 * tf) * tw
        inertia = (b * h ** 3 - (b - tw) * (h - 2 * tf) ** 3) / 12
        depth = h
    elif kind == "round_tube":
        d, t = float(section["d"]), float(section["t"])
        di = d - 2 * t
        if di <= 0:
            raise ValueError("round_tube wall too thick for its size")
        area = math.pi * (d ** 2 - di ** 2) / 4
        inertia = math.pi * (d ** 4 - di ** 4) / 64
        depth = d
    elif kind == "solid_rect":
        b, h = float(section["b"]), float(section["h"])
        area, inertia, depth = b * h, b * h ** 3 / 12, h
    else:
        raise ValueError(f"unknown section kind {kind!r}")
    return {"area_mm2": round(area, 1), "i_mm4": round(inertia), "z_mm3": round(inertia / (depth / 2)),
            "depth_mm": depth, "kg_per_m": round(area * STEEL_DENSITY * 1000, 2)}
