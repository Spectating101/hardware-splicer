"""Where a sliced part is solid: a layer-by-layer map of the G-code's solid extrusions, in the part's own frame.

A printed part is a solid skin (perimeters, top and bottom layers, solid infill) around a sparse core. The stress check
idealises the part as solid; to judge it as printed, each finite element needs to know how much of it the printer fills
solid. This module reads the G-code the slicer wrote, draws every solid extrusion into a grid per layer, and answers
"is this point of the part solid?" for points given in the part's design frame. It follows the shell-plus-smeared-core
idea (Porter et al., Virtual and Physical Prototyping 2018) with the shell taken from the slicer instead of assumed,
much as VOLCO simulates G-code into voxels.

The core's properties come from Gibson-Ashby scaling for cellular solids (Ashby, "Cellular Solids - Scaling of
Properties", 2002): bending-dominated, E/Es = rho^2 and collapse strength sigma/sigma_ys = 0.3 rho^1.5. That is the
lower of the two families: a grid's walls are stretch-dominated along their own directions, so it understates a grid's
stiffness along its walls and so leaves more of the load on the skin, which is the conservative side for the skin.
"""
from __future__ import annotations

import math
import re
from dataclasses import dataclass
from typing import Any, Iterable

# Feature types that leave sparse material (or none of the part's): everything else a slicer lays is solid.
NOT_SOLID = ("Internal infill", "Support material", "Support material interface", "Skirt/Brim", "Wipe tower", "Custom")
CORE_SCALING = {
    "family": "bending-dominated (Gibson-Ashby)",
    "modulus": "E_core = E_solid * rho^2",
    "strength": "sigma_core = 0.3 * rho^1.5 * sigma_yield",
    "source": "M. F. Ashby, 'Cellular Solids - Scaling of Properties', in Cellular Ceramics, Wiley-VCH 2002, ch. 1.1",
}


def core_properties(young_mpa: float, yield_mpa: float, relative_density: float) -> dict[str, float]:
    """Smeared properties of a sparse infill core at ``relative_density`` (0-1) of the solid."""
    rho = float(relative_density)
    if not 0 < rho <= 1:
        raise ValueError("relative density must be in (0, 1]")
    return {"young": young_mpa * rho * rho, "strength_mpa": 0.3 * rho ** 1.5 * yield_mpa, "relative_density": rho}


def _turn(up: str):
    from .integrations.prusaslicer import _TURN

    return _TURN[up]


@dataclass
class PrintLayout:
    """Solid cells per layer in print coordinates, and the transform from the part's design frame to them."""

    up: str
    solid: Any  # numpy bool array [layer, ix, iy]
    x0: float
    y0: float
    cell: float
    layer_tops: list[float]
    offset: tuple[float, float, float]  # print = turned + offset

    def solid_at(self, points: Iterable[tuple[float, float, float]]) -> list[bool]:
        turn = _turn(self.up)
        out = []
        nl, nx, ny = self.solid.shape
        tops = self.layer_tops
        for p in points:
            tx, ty, tz = turn(*p)
            x, y, z = tx + self.offset[0], ty + self.offset[1], tz + self.offset[2]
            # the layer whose top is the first at or above z
            lo, hi = 0, len(tops)
            while lo < hi:
                mid = (lo + hi) // 2
                if tops[mid] < z - 1e-6:
                    lo = mid + 1
                else:
                    hi = mid
            layer = min(lo, nl - 1)
            ix, iy = int((x - self.x0) / self.cell), int((y - self.y0) / self.cell)
            out.append(bool(0 <= ix < nx and 0 <= iy < ny and self.solid[layer, ix, iy]))
        return out

    def solid_share(self) -> float:
        return float(self.solid.mean())


def read_layout(gcode: str, up: str, turned_bounds: dict[str, list[float]], *, cell: float = 0.15,
                line_width: float = 0.45) -> PrintLayout:
    """Draw the G-code's solid extrusions into per-layer grids and work out the part-to-print transform.

    The transform's XY shift is taken from the G-code itself: the centre of the outer perimeters' extent against the
    centre of the turned part's bounds (the slicer centres the part on the bed). Z: the part stands on the bed."""
    import numpy as np

    layers: list[list[tuple[float, float, float, float]]] = []
    has_part: list[bool] = []
    perim: list[tuple[float, float]] = []
    tops: list[float] = []
    kind, x, y, z = None, 0.0, 0.0, 0.0
    for line in gcode.splitlines():
        if line.startswith(";LAYER_CHANGE"):
            layers.append([])
            has_part.append(False)
        elif line.startswith(";Z:"):
            z = float(line[3:])
            if layers and len(tops) < len(layers):
                tops.append(z)
        elif line.startswith(";TYPE:"):
            kind = line[6:].strip()
        elif line.startswith(("G1 ", "G0 ")):
            code = line.split(";")[0]
            mx = re.search(r" X(-?[\d.]+)", code)
            my = re.search(r" Y(-?[\d.]+)", code)
            me = re.search(r" E(-?[\d.]+)", code)
            nx_, ny_ = (float(mx.group(1)) if mx else x), (float(my.group(1)) if my else y)
            if me and float(me.group(1)) > 0 and (mx or my) and layers and kind:
                if kind not in NOT_SOLID[1:]:  # the part's own material, sparse infill included
                    has_part[-1] = True
                if kind not in NOT_SOLID:
                    layers[-1].append((x, y, nx_, ny_))
                    if kind == "External perimeter":
                        perim += [(x, y), (nx_, ny_)]
            x, y = nx_, ny_
    if not layers or not perim:
        raise ValueError("no solid extrusions in the G-code")
    while len(tops) < len(layers):
        tops.append(tops[-1] if tops else 0.2)
    # Support layers can sit between the part's own (unsynchronised support); a point belongs to a part layer.
    keep = [i for i, h in enumerate(has_part) if h]
    layers, tops = [layers[i] for i in keep], [tops[i] for i in keep]
    px = [p[0] for p in perim]
    py = [p[1] for p in perim]
    lo, hi = turned_bounds["min"], turned_bounds["max"]
    offset = ((min(px) + max(px)) / 2 - (lo[0] + hi[0]) / 2, (min(py) + max(py)) / 2 - (lo[1] + hi[1]) / 2, -lo[2])
    pad = line_width
    x0, y0 = min(px) - pad, min(py) - pad
    nx = int(math.ceil((max(px) - min(px) + 2 * pad) / cell)) + 1
    ny = int(math.ceil((max(py) - min(py) + 2 * pad) / cell)) + 1
    solid = np.zeros((len(layers), nx, ny), dtype=bool)
    r = line_width / 2
    reach = int(math.ceil(r / cell))
    disk = [(dx, dy) for dx in range(-reach, reach + 1) for dy in range(-reach, reach + 1)
            if math.hypot(dx * cell, dy * cell) <= r + cell * 0.5]
    step = cell * 0.5
    for li, segs in enumerate(layers):
        if not segs:
            continue
        s = np.asarray(segs, dtype=float)
        length = np.hypot(s[:, 2] - s[:, 0], s[:, 3] - s[:, 1])
        n = np.maximum(np.ceil(length / step).astype(int), 1) + 1
        idx = np.repeat(np.arange(len(s)), n)
        t = np.concatenate([np.linspace(0, 1, k) for k in n])
        xs = s[idx, 0] + t * (s[idx, 2] - s[idx, 0])
        ys = s[idx, 1] + t * (s[idx, 3] - s[idx, 1])
        ix = np.floor((xs - x0) / cell).astype(int)
        iy = np.floor((ys - y0) / cell).astype(int)
        grid = solid[li]
        for dx, dy in disk:
            gx, gy = ix + dx, iy + dy
            ok = (gx >= 0) & (gx < nx) & (gy >= 0) & (gy < ny)
            grid[gx[ok], gy[ok]] = True
    return PrintLayout(up=up, solid=solid, x0=x0, y0=y0, cell=cell, layer_tops=tops, offset=offset)


def element_solid_fraction(layout: PrintLayout, elements: dict[int, list[int]], coords: dict[int, tuple[float, float, float]]
                           ) -> dict[int, float]:
    """For each element (corner nodes first), the share of five sample points that print solid: its centroid and the
    midpoints from the centroid to each corner."""
    pts, owner = [], []
    for label, nodes in elements.items():
        corners = [coords[n] for n in nodes[:4]]
        c = tuple(sum(p[i] for p in corners) / 4 for i in range(3))
        pts.append(c)
        pts += [tuple((c[i] + p[i]) / 2 for i in range(3)) for p in corners]
        owner += [label] * 5
    solid = layout.solid_at(pts)
    frac: dict[int, list[int]] = {}
    for label, ok in zip(owner, solid):
        frac.setdefault(label, []).append(1 if ok else 0)
    return {label: sum(v) / len(v) for label, v in frac.items()}


def layout_for(stl, up: str, *, fill_density: str = "15%", overrides: dict[str, Any] | None = None,
               keep=None) -> tuple[PrintLayout, dict[str, Any]]:
    """Slice ``stl`` standing ``up`` with the given settings and read its solid map: (layout, the slice's numbers)."""
    import tempfile
    from pathlib import Path

    from .integrations import prusaslicer

    with tempfile.TemporaryDirectory(prefix="hs_layout_") as tmp:
        work = Path(keep) if keep else Path(tmp)
        sliced = prusaslicer.slice_directions(stl, (up,), fill_density=fill_density, overrides=overrides, keep=work,
                                              split_support=False)
        row = sliced["directions"][up]
        if not row.get("ok"):
            raise ValueError(f"the slicer failed on {Path(stl).name} {up} up: {row.get('error')}")
        gcode = work / f"{Path(stl).stem}_{'p' if up[0] == '+' else 'm'}{up[1]}.gcode"
        layout = read_layout(gcode.read_text(encoding="utf-8", errors="replace"), up, row["bounds_mm"])
    return layout, {k: row[k] for k in ("grams", "support_g", "seconds", "settings")}
