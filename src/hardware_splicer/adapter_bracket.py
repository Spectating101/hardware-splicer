"""Printable adapter bracket joining two mounting-hole patterns, with the checks that say whether it is sound.

    python -m hardware_splicer.adapter_bracket --spec spec.json --out DIR

Given two parts described by measured mounting-hole patterns (side A and side B) and metric screw sizes (M2 to M5),
build either a flat plate or a 90-degree L-bracket (side A on the base leg, side B on the upright leg).

Coordinates: each side gives its holes as [x, y] in millimetres in its own frame, with any origin; only the shape of
the pattern matters, and it is placed by its centroid. On a plate both patterns lie in one face, side B's centroid at
offset_mm = [dx, dy] from side A's. On an angle bracket x runs along the bend line for both sides and each pattern is
centred on the bracket's width; a side's y runs away from the bend line, along the base leg for side A and up the
upright leg for side B, and the row nearest the bend is placed just clear of the corner fillet. keepout is the
[width, height] of the part's body around the pattern centroid; bed_mm is the printer bed's [x, y].

Hole clearances come from ISO 273 medium series (in SOURCES): M2 2.4 mm, M2.5 2.9 mm, M3 3.4 mm, M4 4.5 mm, M5 5.5 mm.
Screw head clearance uses 2 x nominal screw diameter (M2 4.0, M2.5 5.0, M3 6.0, M4 8.0, M5 10.0 mm).

Checks and rules:
* Hole edge distance: centre of every hole to every outer edge (and, on an angle bracket, to the inside fillet tangent
  line) is at least 2 x hole diameter. This is a printed-part rule of thumb, not a strength rating.
* Hole web: edge-to-edge solid material between any two holes on the same face is at least 1 x the larger hole diameter
  (rule of thumb).
* Pattern collision and keepout: side A and side B holes and screw heads do not collide, and each side's screw heads
  (2 x nominal diameter) clear the other side's keepout rectangle centred on that pattern's centroid.
* Print bed fit: the flat footprint fits the declared bed (allowing 90-degree rotation; for an angle bracket, both the
  base-down footprint and the side-down L-profile must fit).
* Minimum thickness: at least 2.4 mm, a rule of thumb for a printed bracket, not a strength figure.
* Angle inside fillet: an angle bracket includes an inside-corner fillet of radius equal to thickness, reported in the
  outline and checks.
* Aperture rim: a side may declare aperture_mm, the diameter of a round opening centred on the centroid of its hole
  pattern (a fan's air path, a motor boss). The solid left between the opening and the edge of its face (on an angle
  bracket, also the corner fillet), and between the opening and every hole on that face, is at least 1 x that hole's
  diameter (the same rule of thumb as the hole web).
* Root bending stress: when load_n and a lever_mm above zero are declared, compute simple cantilever bending stress
  sigma = 6 * F * L / (b * t^2) in MPa. The load is taken to act square to the bracket's face, bending it across its
  thickness; a load in the plane of the plate, twisting, shear and bearing are not evaluated. b is the narrower side
  of the plate (or, when side B is offset along one axis only, the side across that axis; the width of an angle
  bracket) less every aperture and every hole a section could cut, which is the least solid any straight section can
  have. No stress concentration at holes or the corner is applied. The stress is compared only with an allowable_mpa
  the caller supplies with its basis; this module holds no strength figure for any printed material, so without one
  the check reports the computed stress with status "unknown". Without load_n it is "unknown" too.
* Screw heads across the corner (angle only): a head is taken as 2 x nominal across and 1 x nominal tall (the
  proportions of an ISO 4762 socket cap screw, used as a rule of thumb). The first hole row of side A is placed far
  enough from the corner to clear a side B head. Washers, nuts and tool access are not checked.

A default for a design choice (thickness, material, offset) is reported with basis "default" and is not an assumption
about the world. A defaulted bed size is one (220 x 220 mm is assumed when bed_mm is left out), and so is any input
given with basis "assumed". A check that would pass but depends on such an input is reported "unknown", with what the
numbers given would have produced, and the verdict is "unknown" instead of "pass" whichever check the input feeds. Lengths, loads and stresses must lie between 0.001 and 100000.

Not checked: screw pull-out or thread strength, layer-direction strength, vibration and fatigue, thermal softening near
a motor, and any physical print or load test. Passing checks here does not approve a bracket for load-bearing service.
"""
from __future__ import annotations

import argparse
import importlib.util
import json
import math
import sys
from pathlib import Path
from typing import Any

SCHEMA = "hardware_splicer.adapter_bracket.v1"

SOURCES: dict[str, str] = {
    "iso_273": (
        "ISO 273:1979 Fasteners — Clearance holes for bolts and screws, medium series "
        "(M2 2.4, M2.5 2.9, M3 3.4, M4 4.5, M5 5.5 mm)"
    ),
}

SCREWS: dict[str, dict[str, float]] = {
    "M2": {"nominal_mm": 2.0, "clearance_mm": 2.4, "head_mm": 4.0},
    "M2.5": {"nominal_mm": 2.5, "clearance_mm": 2.9, "head_mm": 5.0},
    "M3": {"nominal_mm": 3.0, "clearance_mm": 3.4, "head_mm": 6.0},
    "M4": {"nominal_mm": 4.0, "clearance_mm": 4.5, "head_mm": 8.0},
    "M5": {"nominal_mm": 5.0, "clearance_mm": 5.5, "head_mm": 10.0},
}

FORMS = ("plate", "angle")
MATERIALS = ("PLA", "PETG", "ABS")
VALID_BASES = ("measured", "datasheet", "assumed", "given")

# Defaults for these are design choices, not facts about the parts or the printer.
DESIGN_CHOICES = frozenset({"form", "thickness_mm", "material", "offset_mm"})

MIN_HOLES = 1
MAX_HOLES = 12
MIN_EDGE_DIAMETERS = 2.0
MIN_WEB_DIAMETERS = 1.0
MIN_RIM_DIAMETERS = 1.0
MIN_THICKNESS_MM = 2.4
DEFAULT_THICKNESS_MM = 4.0
DEFAULT_MATERIAL = "PETG"
DEFAULT_BED_MM = (220.0, 220.0)
DEFAULT_OFFSET_CLEARANCE_MM = 2.0
TOL = 1e-6
MIN_POSITIVE = 1e-3
MAX_MAGNITUDE = 1e5
MIN_APERTURE_MM = 1.0

NOT_CHECKED: tuple[str, ...] = (
    "Screw pull-out or thread strength, bearing under the screw head, and clamp preload are not checked.",
    "Layer-direction strength, print orientation anisotropy, infill pattern, and print quality are not checked.",
    "Vibration and fatigue, creep, and shock loads are not checked.",
    "Thermal softening near a motor, driver, or enclosed heat source is not checked.",
    "Whether the assembly stands without tipping, and what the bracket is fastened to, are not checked.",
    "Nothing here has been printed or loaded; print, measure, and load-test the bracket before relying on it.",
)


def _ceil_mm(value: float) -> float:
    return math.ceil(value * 100.0 - 1e-9) / 100.0


def _parse_number(
    raw: Any,
    name: str,
    *,
    default_basis: str = "given",
    allow_zero: bool = True,
    allow_negative: bool = True,
) -> tuple[float, str]:
    """Parse a plain number or {"value": number, "basis": ...} entry."""
    if isinstance(raw, dict):
        if "value" not in raw:
            raise ValueError(f"{name} object must contain 'value'")
        basis = raw.get("basis", default_basis)
        if basis not in VALID_BASES:
            raise ValueError(f"{name} basis must be one of {', '.join(VALID_BASES)}, not {basis!r}")
        num_raw = raw["value"]
    else:
        basis = default_basis
        num_raw = raw
    if isinstance(num_raw, bool) or not isinstance(num_raw, (int, float)):
        raise ValueError(f"{name} must be a finite number")
    try:
        val = float(num_raw)
    except OverflowError:
        raise ValueError(f"{name} must be a finite number") from None
    if not math.isfinite(val):
        raise ValueError(f"{name} must be a finite number")
    if abs(val) > MAX_MAGNITUDE:
        raise ValueError(f"{name} must not exceed {MAX_MAGNITUDE:g} in magnitude")
    if not allow_negative and val < 0.0:
        raise ValueError(f"{name} must be non-negative")
    if not allow_zero and val < MIN_POSITIVE:
        raise ValueError(f"{name} must be at least {MIN_POSITIVE:g}")
    return val, basis


def _combine_bases(bases: list[str]) -> str:
    if any(b == "assumed" for b in bases):
        return "assumed"
    unique = set(bases)
    return next(iter(unique)) if len(unique) == 1 else "mixed"


def _parse_pair(
    raw: Any,
    name: str,
    *,
    default_basis: str = "given",
    allow_zero: bool = True,
    allow_negative: bool = True,
) -> tuple[list[float], str]:
    """Parse a 2-element numeric pair, allowing wrapping at pair or element level."""
    inner_default = default_basis
    seq = raw
    if isinstance(raw, dict):
        if "value" not in raw:
            raise ValueError(f"{name} object must contain 'value'")
        inner_default = raw.get("basis", default_basis)
        if inner_default not in VALID_BASES:
            raise ValueError(f"{name} basis must be one of {', '.join(VALID_BASES)}, not {inner_default!r}")
        seq = raw["value"]
    if not isinstance(seq, (list, tuple)) or len(seq) != 2:
        raise ValueError(f"{name} must be a two-number sequence [x, y]")
    v0, b0 = _parse_number(
        seq[0], f"{name}[0]", default_basis=inner_default, allow_zero=allow_zero, allow_negative=allow_negative
    )
    v1, b1 = _parse_number(
        seq[1], f"{name}[1]", default_basis=inner_default, allow_zero=allow_zero, allow_negative=allow_negative
    )
    return [v0, v1], _combine_bases([b0, b1, *([inner_default] if isinstance(raw, dict) else [])])


def _parse_choice(raw: Any, name: str, choices: tuple[str, ...]) -> tuple[str, str]:
    if isinstance(raw, dict):
        if "value" not in raw:
            raise ValueError(f"{name} object must contain 'value'")
        basis = raw.get("basis", "given")
        if basis not in VALID_BASES:
            raise ValueError(f"{name} basis must be one of {', '.join(VALID_BASES)}, not {basis!r}")
        val = raw["value"]
    else:
        basis = "given"
        val = raw
    if not isinstance(val, str) or val not in choices:
        raise ValueError(f"{name} must be one of {', '.join(choices)}, not {val!r}")
    return val, basis


def _parse_side(raw: Any, side_name: str) -> dict[str, Any]:
    if not isinstance(raw, dict):
        raise ValueError(f"{side_name} must be a dict")
    if "screw" not in raw:
        raise ValueError(f"{side_name}.screw is required")
    screw, screw_basis = _parse_choice(raw["screw"], f"{side_name}.screw", tuple(SCREWS))

    if "holes" not in raw:
        raise ValueError(f"{side_name}.holes is required")
    holes_raw = raw["holes"]
    holes_default_basis = "given"
    if isinstance(holes_raw, dict):
        if "value" not in holes_raw:
            raise ValueError(f"{side_name}.holes object must contain 'value'")
        holes_default_basis = holes_raw.get("basis", "given")
        if holes_default_basis not in VALID_BASES:
            raise ValueError(
                f"{side_name}.holes basis must be one of {', '.join(VALID_BASES)}, not {holes_default_basis!r}"
            )
        holes_seq = holes_raw["value"]
    else:
        holes_seq = holes_raw
    if not isinstance(holes_seq, (list, tuple)):
        raise ValueError(f"{side_name}.holes must be a list of [x_mm, y_mm] coordinates")
    if len(holes_seq) < MIN_HOLES or len(holes_seq) > MAX_HOLES:
        raise ValueError(
            f"{side_name}.holes must have between {MIN_HOLES} and {MAX_HOLES} holes, got {len(holes_seq)}"
        )

    coords: list[list[float]] = []
    coord_bases: list[str] = []
    for idx, entry in enumerate(holes_seq):
        pt, b = _parse_pair(entry, f"{side_name}.holes[{idx}]", default_basis=holes_default_basis)
        coords.append(pt)
        coord_bases.append(b)
    if isinstance(holes_raw, dict):
        coord_bases.append(holes_default_basis)  # a basis stated for the whole pattern is not lost to its points
    holes_basis = _combine_bases(coord_bases)

    keepout: list[float] | None = None
    keepout_basis: str | None = None
    if raw.get("keepout") is not None:
        keepout, keepout_basis = _parse_pair(
            raw["keepout"], f"{side_name}.keepout", allow_zero=False, allow_negative=False
        )

    aperture: float | None = None
    aperture_basis: str | None = None
    if raw.get("aperture_mm") is not None:
        aperture, aperture_basis = _parse_number(
            raw["aperture_mm"], f"{side_name}.aperture_mm", allow_zero=False, allow_negative=False
        )
        if aperture < MIN_APERTURE_MM:
            raise ValueError(f"{side_name}.aperture_mm must be at least {MIN_APERTURE_MM:g} mm")

    return {
        "screw": screw,
        "screw_basis": screw_basis,
        "holes": coords,
        "holes_basis": holes_basis,
        "keepout": keepout,
        "keepout_basis": keepout_basis,
        "aperture": aperture,
        "aperture_basis": aperture_basis,
    }


def _relative_holes(holes: list[list[float]]) -> tuple[list[tuple[float, float]], tuple[float, float]]:
    n = len(holes)
    cx = sum(p[0] for p in holes) / n
    cy = sum(p[1] for p in holes) / n
    return [(p[0] - cx, p[1] - cy) for p in holes], (cx, cy)


def _default_plate_offset(
    rel_a: list[tuple[float, float]],
    rel_b: list[tuple[float, float]],
    screw_a: dict[str, float],
    screw_b: dict[str, float],
    keepout_a: list[float] | None,
    keepout_b: list[float] | None,
    aperture_a: float | None = None,
    aperture_b: float | None = None,
) -> list[float]:
    """Choose [dx, 0.0] placing side B to the right of side A without hole, web, or keepout conflict."""
    a_max_x = max(x for x, _ in rel_a)
    b_min_x = min(x for x, _ in rel_b)
    d_a, d_b = screw_a["clearance_mm"], screw_b["clearance_mm"]
    head_a, head_b = screw_a["head_mm"], screw_b["head_mm"]

    # Satisfy both hole-web rule and screw-head clearance between patterns.
    min_center_dx = max(0.5 * (d_a + d_b) + max(d_a, d_b), 0.5 * (head_a + head_b))
    dx_req = a_max_x - b_min_x + min_center_dx
    if keepout_a is not None:
        dx_req = max(dx_req, keepout_a[0] / 2.0 - b_min_x + head_b / 2.0)
    if keepout_b is not None:
        dx_req = max(dx_req, a_max_x + head_a / 2.0 + keepout_b[0] / 2.0)
    # Each aperture keeps its rim to the other side's holes, and the two apertures to each other.
    b_max_x = max(x for x, _ in rel_b)
    a_min_x = min(x for x, _ in rel_a)
    if aperture_a is not None:
        dx_req = max(dx_req, aperture_a / 2.0 + MIN_RIM_DIAMETERS * d_b + d_b / 2.0 - b_min_x)
    if aperture_b is not None:
        dx_req = max(dx_req, a_max_x + d_a / 2.0 + MIN_RIM_DIAMETERS * d_a + aperture_b / 2.0)
    if aperture_a is not None and aperture_b is not None:
        dx_req = max(dx_req, (aperture_a + aperture_b) / 2.0 + MIN_RIM_DIAMETERS * max(d_a, d_b))
    del b_max_x, a_min_x
    dx = float(math.ceil(dx_req + DEFAULT_OFFSET_CLEARANCE_MM))
    return [dx, 0.0]


def _circle_rect_clearance(
    px: float,
    py: float,
    radius: float,
    cx: float,
    cy: float,
    rect_w: float,
    rect_h: float,
) -> float:
    """Signed clearance between a circle and an axis-aligned rectangle (negative means overlap)."""
    ox = abs(px - cx) - rect_w / 2.0
    oy = abs(py - cy) - rect_h / 2.0
    if ox <= 0.0 and oy <= 0.0:
        dist_to_rect = max(ox, oy)
    else:
        dist_to_rect = math.hypot(max(ox, 0.0), max(oy, 0.0))
    return dist_to_rect - radius


def _fits_bed_2d(dim_a: float, dim_b: float, bed_x: float, bed_y: float) -> bool:
    return (dim_a <= bed_x + TOL and dim_b <= bed_y + TOL) or (dim_b <= bed_x + TOL and dim_a <= bed_y + TOL)


def design(spec: dict[str, Any]) -> dict[str, Any]:
    """Size a printable adapter bracket from a hole-pattern spec and run all geometry and load checks."""
    if not isinstance(spec, dict):
        raise ValueError("spec must be a dict")
    if "form" not in spec:
        raise ValueError("form is required ('plate' or 'angle')")
    form, form_basis = _parse_choice(spec["form"], "form", FORMS)

    if "side_a" not in spec or "side_b" not in spec:
        raise ValueError("side_a and side_b are required")
    side_a = _parse_side(spec["side_a"], "side_a")
    side_b = _parse_side(spec["side_b"], "side_b")

    if "thickness_mm" in spec and spec["thickness_mm"] is not None:
        thickness_mm, thickness_basis = _parse_number(
            spec["thickness_mm"], "thickness_mm", allow_zero=False, allow_negative=False
        )
    else:
        thickness_mm, thickness_basis = DEFAULT_THICKNESS_MM, "default"

    if "material" in spec and spec["material"] is not None:
        material, material_basis = _parse_choice(spec["material"], "material", MATERIALS)
    else:
        material, material_basis = DEFAULT_MATERIAL, "default"

    if "bed_mm" in spec and spec["bed_mm"] is not None:
        bed_mm, bed_basis = _parse_pair(spec["bed_mm"], "bed_mm", allow_zero=False, allow_negative=False)
    else:
        bed_mm, bed_basis = [DEFAULT_BED_MM[0], DEFAULT_BED_MM[1]], "default"

    load_n: float | None = None
    load_basis = "not_declared"
    if spec.get("load_n") is not None:
        load_n, load_basis = _parse_number(spec["load_n"], "load_n", allow_zero=True, allow_negative=False)

    lever_mm: float | None = None
    lever_basis = "not_declared"
    if spec.get("lever_mm") is not None:
        lever_mm, lever_basis = _parse_number(spec["lever_mm"], "lever_mm", allow_zero=True, allow_negative=False)

    allowable_mpa: float | None = None
    allowable_basis = "not_declared"
    if spec.get("allowable_mpa") is not None:
        allowable_mpa, allowable_basis = _parse_number(
            spec["allowable_mpa"], "allowable_mpa", allow_zero=False, allow_negative=False
        )

    screw_a = SCREWS[side_a["screw"]]
    screw_b = SCREWS[side_b["screw"]]
    d_a, head_a = screw_a["clearance_mm"], screw_a["head_mm"]
    d_b, head_b = screw_b["clearance_mm"], screw_b["head_mm"]

    rel_a, _ = _relative_holes(side_a["holes"])
    rel_b, _ = _relative_holes(side_b["holes"])

    offset_mm: list[float] | None = None
    offset_basis: str | None = None
    if form == "plate":
        if spec.get("offset_mm") is not None:
            offset_mm, offset_basis = _parse_pair(spec["offset_mm"], "offset_mm")
        else:
            offset_mm = _default_plate_offset(
                rel_a, rel_b, screw_a, screw_b, side_a["keepout"], side_b["keepout"],
                side_a["aperture"], side_b["aperture"],
            )
            offset_basis = "default"
    elif spec.get("offset_mm") is not None:
        raise ValueError("offset_mm applies to the plate form only; an angle bracket centres both patterns on its width")

    # Record every input with its basis and collect assumed or defaulted inputs.
    inputs: dict[str, dict[str, Any]] = {
        "form": {"value": form, "basis": form_basis},
        "side_a.holes": {"value": side_a["holes"], "basis": side_a["holes_basis"]},
        "side_a.screw": {"value": side_a["screw"], "basis": side_a["screw_basis"]},
        "side_b.holes": {"value": side_b["holes"], "basis": side_b["holes_basis"]},
        "side_b.screw": {"value": side_b["screw"], "basis": side_b["screw_basis"]},
        "thickness_mm": {"value": thickness_mm, "basis": thickness_basis},
        "material": {"value": material, "basis": material_basis},
        "bed_mm": {"value": bed_mm, "basis": bed_basis},
        "load_n": {"value": load_n, "basis": load_basis},
        "lever_mm": {"value": lever_mm, "basis": lever_basis},
        "allowable_mpa": {"value": allowable_mpa, "basis": allowable_basis},
    }
    for side_name, side in (("side_a", side_a), ("side_b", side_b)):
        if side["aperture"] is not None:
            inputs[f"{side_name}.aperture_mm"] = {"value": side["aperture"], "basis": side["aperture_basis"]}
    if side_a["keepout"] is not None:
        inputs["side_a.keepout"] = {"value": side_a["keepout"], "basis": side_a["keepout_basis"]}
    if side_b["keepout"] is not None:
        inputs["side_b.keepout"] = {"value": side_b["keepout"], "basis": side_b["keepout_basis"]}
    if offset_mm is not None:
        inputs["offset_mm"] = {"value": offset_mm, "basis": offset_basis}

    assumed_inputs = sorted(
        name for name, entry in inputs.items()
        if entry["basis"] == "assumed" or (entry["basis"] == "default" and name not in DESIGN_CHOICES)
    )

    # Place holes and size the bracket outline in the bracket frame.
    if form == "plate":
        assert offset_mm is not None
        dx, dy = offset_mm
        raw_a = [(rx, ry) for rx, ry in rel_a]
        raw_b = [(dx + rx, dy + ry) for rx, ry in rel_b]

        margin_a = MIN_EDGE_DIAMETERS * d_a
        margin_b = MIN_EDGE_DIAMETERS * d_b
        x_min = min([x - margin_a for x, _ in raw_a] + [x - margin_b for x, _ in raw_b])
        x_max = max([x + margin_a for x, _ in raw_a] + [x + margin_b for x, _ in raw_b])
        y_min = min([y - margin_a for _, y in raw_a] + [y - margin_b for _, y in raw_b])
        y_max = max([y + margin_a for _, y in raw_a] + [y + margin_b for _, y in raw_b])
        # An aperture is centred on its side's pattern centroid; the plate grows to leave its rim.
        for (acx, acy), side, d in (((0.0, 0.0), side_a, d_a), ((dx, dy), side_b, d_b)):
            if side["aperture"] is not None:
                reach = side["aperture"] / 2.0 + MIN_RIM_DIAMETERS * d
                x_min, x_max = min(x_min, acx - reach), max(x_max, acx + reach)
                y_min, y_max = min(y_min, acy - reach), max(y_max, acy + reach)

        cx_plate = (x_min + x_max) / 2.0
        cy_plate = (y_min + y_max) / 2.0
        width_mm = _ceil_mm(x_max - x_min)
        height_mm = _ceil_mm(y_max - y_min)

        holes_a_frame = [(x - cx_plate, y - cy_plate) for x, y in raw_a]
        holes_b_frame = [(x - cx_plate, y - cy_plate) for x, y in raw_b]
        centroid_a = (-cx_plate, -cy_plate)
        centroid_b = (dx - cx_plate, dy - cy_plate)

        outline_mm: dict[str, float] = {
            "width_mm": width_mm,
            "height_mm": height_mm,
            "thickness_mm": round(thickness_mm, 3),
        }
        holes_out: dict[str, Any] = {
            "side_a": {
                "screw": side_a["screw"],
                "clearance_mm": d_a,
                "head_mm": head_a,
                "face": "plate",
                "plane": "XY",
                "axis": "Z",
                "positions_mm": [[round(x, 4), round(y, 4)] for x, y in holes_a_frame],
            },
            "side_b": {
                "screw": side_b["screw"],
                "clearance_mm": d_b,
                "head_mm": head_b,
                "face": "plate",
                "plane": "XY",
                "axis": "Z",
                "positions_mm": [[round(x, 4), round(y, 4)] for x, y in holes_b_frame],
            },
        }
        base_leg_mm = 0.0
        upright_leg_mm = 0.0
    else:
        margin_a = MIN_EDGE_DIAMETERS * d_a
        margin_b = MIN_EDGE_DIAMETERS * d_b
        # An aperture is centred on its side's pattern centroid (0, 0 in that side's own frame) and keeps its rim.
        reach_a = side_a["aperture"] / 2.0 + MIN_RIM_DIAMETERS * d_a if side_a["aperture"] is not None else 0.0
        reach_b = side_b["aperture"] / 2.0 + MIN_RIM_DIAMETERS * d_b if side_b["aperture"] is not None else 0.0
        x_min = min([rx - margin_a for rx, _ in rel_a] + [rx - margin_b for rx, _ in rel_b] + [-reach_a, -reach_b])
        x_max = max([rx + margin_a for rx, _ in rel_a] + [rx + margin_b for rx, _ in rel_b] + [reach_a, reach_b])
        x_shift = -(x_min + x_max) / 2.0
        width_mm = _ceil_mm(x_max - x_min)

        # Base leg (side A) lies along +Y with upright leg in y in [0, t] and fillet ending at y = 2*t.
        fillet_end = 2.0 * thickness_mm
        # ... and far enough that a side B screw head (1 x nominal tall) does not meet a side A head.
        y_first_a = max(fillet_end + max(margin_a, head_a / 2.0),
                        thickness_mm + screw_b["nominal_mm"] + head_a / 2.0)
        y_shift_a = max(y_first_a - min(ry for _, ry in rel_a), fillet_end + reach_a)
        holes_a_frame = [(rx + x_shift, ry + y_shift_a) for rx, ry in rel_a]
        base_leg_mm = _ceil_mm(max(max(y for _, y in holes_a_frame) + margin_a, y_shift_a + reach_a))

        # Upright leg (side B) lies along +Z with base leg in z in [0, t] and fillet ending at z = 2*t.
        z_first_b = fillet_end + max(margin_b, head_b / 2.0)
        z_shift_b = max(z_first_b - min(ry for _, ry in rel_b), fillet_end + reach_b)
        holes_b_frame = [(rx + x_shift, ry + z_shift_b) for rx, ry in rel_b]
        upright_leg_mm = _ceil_mm(max(max(z for _, z in holes_b_frame) + margin_b, z_shift_b + reach_b))
        height_mm = upright_leg_mm
        centroid_a = (x_shift, y_shift_a)  # on the base leg, in (x, y)
        centroid_b = (x_shift, z_shift_b)  # on the upright leg, in (x, z)

        outline_mm = {
            "width_mm": width_mm,
            "height_mm": upright_leg_mm,
            "thickness_mm": round(thickness_mm, 3),
            "base_leg_mm": base_leg_mm,
            "upright_leg_mm": upright_leg_mm,
            "fillet_radius_mm": round(thickness_mm, 3),
        }
        holes_out = {
            "side_a": {
                "screw": side_a["screw"],
                "clearance_mm": d_a,
                "head_mm": head_a,
                "face": "base_leg",
                "plane": "XY",
                "axis": "Z",
                "positions_mm": [[round(x, 4), round(y, 4)] for x, y in holes_a_frame],
            },
            "side_b": {
                "screw": side_b["screw"],
                "clearance_mm": d_b,
                "head_mm": head_b,
                "face": "upright_leg",
                "plane": "XZ",
                "axis": "Y",
                "positions_mm": [[round(x, 4), round(z, 4)] for x, z in holes_b_frame],
            },
        }

    checks: list[dict[str, Any]] = []
    geom_deps = ["side_a.holes", "side_a.screw", "side_b.holes", "side_b.screw"]
    if form == "plate":
        geom_deps.append("offset_mm")
    else:
        geom_deps.append("thickness_mm")

    # 1. Hole edge distance (>= 2 x hole diameter; printed-part rule of thumb, not a rating).
    edge_records: list[tuple[float, float, str]] = []
    if form == "plate":
        for label, pts, d in (("side_a", holes_a_frame, d_a), ("side_b", holes_b_frame, d_b)):
            req = MIN_EDGE_DIAMETERS * d
            for idx, (hx, hy) in enumerate(pts):
                dist = min(width_mm / 2.0 - abs(hx), height_mm / 2.0 - abs(hy))
                edge_records.append((dist - req, dist, f"{label}[{idx}] ({dist:.2f} mm vs {req:.2f} mm)"))
    else:
        fillet_end = 2.0 * thickness_mm
        req_a = MIN_EDGE_DIAMETERS * d_a
        for idx, (hx, hy) in enumerate(holes_a_frame):
            dist = min(width_mm / 2.0 - abs(hx), base_leg_mm - hy, hy - fillet_end)
            edge_records.append((dist - req_a, dist, f"side_a[{idx}] ({dist:.2f} mm vs {req_a:.2f} mm)"))
        req_b = MIN_EDGE_DIAMETERS * d_b
        for idx, (hx, hz) in enumerate(holes_b_frame):
            dist = min(width_mm / 2.0 - abs(hx), upright_leg_mm - hz, hz - fillet_end)
            edge_records.append((dist - req_b, dist, f"side_b[{idx}] ({dist:.2f} mm vs {req_b:.2f} mm)"))
    worst_edge = min(edge_records, key=lambda item: item[0])
    edge_pass = worst_edge[0] + TOL >= 0.0
    checks.append({
        "id": "hole_edge_distance",
        "status": "pass" if edge_pass else "fail",
        "detail": (
            f"minimum edge distance {worst_edge[2]} meets >= 2x hole diameter "
            "printed-part rule of thumb (not a rating)"
            if edge_pass
            else f"{worst_edge[2]} is below 2x hole diameter printed-part rule of thumb (not a rating)"
        ),
        "depends_on": list(geom_deps),
    })

    # 2. Hole-to-hole web (>= 1 x larger hole diameter).
    web_records: list[tuple[float, float, float, str]] = []
    if form == "plate":
        tagged = [("side_a", i, x, y, d_a) for i, (x, y) in enumerate(holes_a_frame)] + [
            ("side_b", i, x, y, d_b) for i, (x, y) in enumerate(holes_b_frame)
        ]
        groups = [tagged]
    else:
        groups = [
            [("side_a", i, x, y, d_a) for i, (x, y) in enumerate(holes_a_frame)],
            [("side_b", i, x, z, d_b) for i, (x, z) in enumerate(holes_b_frame)],
        ]
    for group in groups:
        for i in range(len(group)):
            s1, idx1, x1, y1, d1 = group[i]
            for j in range(i + 1, len(group)):
                s2, idx2, x2, y2, d2 = group[j]
                web = math.hypot(x2 - x1, y2 - y1) - 0.5 * (d1 + d2)
                req = MIN_WEB_DIAMETERS * max(d1, d2)
                web_records.append((web - req, web, req, f"{s1}[{idx1}]-{s2}[{idx2}]"))
    if not web_records:
        checks.append({
            "id": "hole_web",
            "status": "pass",
            "detail": "single hole per leg; no inter-hole web on either leg",
            "depends_on": ["side_a.holes", "side_a.screw", "side_b.holes", "side_b.screw"],
        })
    else:
        worst_web = min(web_records, key=lambda item: item[0])
        web_pass = worst_web[0] + TOL >= 0.0
        web_deps = ["side_a.holes", "side_a.screw", "side_b.holes", "side_b.screw"]
        if form == "plate":
            web_deps.append("offset_mm")
        checks.append({
            "id": "hole_web",
            "status": "pass" if web_pass else "fail",
            "detail": (
                f"minimum inter-hole web {worst_web[1]:.2f} mm ({worst_web[3]}) "
                f"meets >= {worst_web[2]:.2f} mm (1x hole diameter, rule of thumb, not a rating)"
                if web_pass
                else (
                    f"inter-hole web {worst_web[1]:.2f} mm ({worst_web[3]}) "
                    f"is below {worst_web[2]:.2f} mm (1x hole diameter, rule of thumb, not a rating)"
                )
            ),
            "depends_on": web_deps,
        })

    # 3. Side A / Side B collision and screw-head keepout clearance.
    collision_deps = list(geom_deps)
    if side_a["keepout"] is not None:
        collision_deps.append("side_a.keepout")
    if side_b["keepout"] is not None:
        collision_deps.append("side_b.keepout")

    if form == "plate":
        collision_issues: list[str] = []
        min_head_gap = float("inf")
        for ia, (ax, ay) in enumerate(holes_a_frame):
            for ib, (bx, by) in enumerate(holes_b_frame):
                dist = math.hypot(ax - bx, ay - by)
                hole_gap = dist - 0.5 * (d_a + d_b)
                head_gap = dist - 0.5 * (head_a + head_b)
                min_head_gap = min(min_head_gap, head_gap)
                if hole_gap + TOL < 0.0:
                    collision_issues.append(
                        f"side_a[{ia}] and side_b[{ib}] holes overlap "
                        f"(centre distance {dist:.2f} mm < {0.5 * (d_a + d_b):.2f} mm)"
                    )
                elif head_gap + TOL < 0.0:
                    collision_issues.append(
                        f"side_a[{ia}] and side_b[{ib}] screw heads collide "
                        f"(centre distance {dist:.2f} mm < {0.5 * (head_a + head_b):.2f} mm)"
                    )

        min_keepout_gap = float("inf")
        if side_a["keepout"] is not None:
            kw_a, kh_a = side_a["keepout"]
            for ib, (bx, by) in enumerate(holes_b_frame):
                gap = _circle_rect_clearance(bx, by, head_b / 2.0, centroid_a[0], centroid_a[1], kw_a, kh_a)
                min_keepout_gap = min(min_keepout_gap, gap)
                if gap + TOL < 0.0:
                    collision_issues.append(
                        f"side_b[{ib}] screw head ({head_b:g} mm dia) intrudes {-gap:.2f} mm into side_a keepout"
                    )
        if side_b["keepout"] is not None:
            kw_b, kh_b = side_b["keepout"]
            for ia, (ax, ay) in enumerate(holes_a_frame):
                gap = _circle_rect_clearance(ax, ay, head_a / 2.0, centroid_b[0], centroid_b[1], kw_b, kh_b)
                min_keepout_gap = min(min_keepout_gap, gap)
                if gap + TOL < 0.0:
                    collision_issues.append(
                        f"side_a[{ia}] screw head ({head_a:g} mm dia) intrudes {-gap:.2f} mm into side_b keepout"
                    )

        if collision_issues:
            collision_detail = "; ".join(collision_issues[:3])
            if len(collision_issues) > 3:
                collision_detail += f" (+{len(collision_issues) - 3} more)"
            collision_status = "fail"
        else:
            keepout_note = (
                f", minimum screw-head keepout clearance {min_keepout_gap:.2f} mm"
                if math.isfinite(min_keepout_gap)
                else ", no keepout rectangles declared"
            )
            collision_detail = (
                f"side_a and side_b holes and screw heads clear each other "
                f"(minimum head-to-head gap {min_head_gap:.2f} mm{keepout_note}; a head is taken as 2x nominal "
                "across, with no washer or tool allowance)"
            )
            collision_status = "pass"
        checks.append({
            "id": "pattern_collision",
            "status": collision_status,
            "detail": collision_detail,
            "depends_on": collision_deps,
        })
    else:
        has_keepout = side_a["keepout"] is not None or side_b["keepout"] is not None
        checks.append({
            "id": "pattern_collision",
            "status": "unknown" if has_keepout else "pass",
            "detail": (
                "a keepout was declared, and whether a part body on one leg clears the other leg and its screw heads "
                "is not evaluated for an angle bracket"
                if has_keepout
                else "side_a sits on the base leg and side_b on the upright leg past the inside fillet; side A's first "
                "row is placed to clear a side B screw head taken as 2x nominal across and 1x nominal tall (rule of "
                "thumb). Washers, nuts and tool access are not checked"
            ),
            "depends_on": collision_deps,
        })

    # 3b. Aperture rim: solid left around each round opening, on the face that carries it.
    apertures: list[dict[str, Any]] = []
    rim_issues: list[str] = []
    min_rim = float("inf")
    rim_deps = list(geom_deps)
    holes_on = {"side_a": [("side_a", i, x, y, d_a) for i, (x, y) in enumerate(holes_a_frame)],
                "side_b": [("side_b", i, x, y, d_b) for i, (x, y) in enumerate(holes_b_frame)]}
    for side_name, side, (acx, acy), d_own in (("side_a", side_a, centroid_a, d_a), ("side_b", side_b, centroid_b, d_b)):
        if side["aperture"] is None:
            continue
        radius = side["aperture"] / 2.0
        rim_deps.append(f"{side_name}.aperture_mm")
        if form == "plate":
            face, edge_name = "plate", "the plate edge"
            edge = min(width_mm / 2.0 - abs(acx), height_mm / 2.0 - abs(acy)) - radius
            neighbours = holes_on["side_a"] + holes_on["side_b"]  # both patterns share the one face
        else:
            face, edge_name = ("base_leg", "the leg's edge or its corner fillet") if side_name == "side_a" else (
                "upright_leg", "the leg's edge or its corner fillet")
            leg = base_leg_mm if side_name == "side_a" else upright_leg_mm
            edge = min(width_mm / 2.0 - abs(acx), leg - acy, acy - 2.0 * thickness_mm) - radius
            neighbours = holes_on[side_name]  # the other pattern is on the other leg
        apertures.append({"side": side_name, "face": face, "diameter_mm": side["aperture"],
                          "centre_mm": [round(acx, 4), round(acy, 4)]})
        min_rim = min(min_rim, edge)
        if edge + TOL < MIN_RIM_DIAMETERS * d_own:
            rim_issues.append(f"{side_name} aperture leaves {edge:.2f} mm to {edge_name} "
                              f"(needs {MIN_RIM_DIAMETERS * d_own:.2f} mm)")
        for label, idx, hx, hy, d in neighbours:
            gap = math.hypot(hx - acx, hy - acy) - radius - d / 2.0
            min_rim = min(min_rim, gap)
            if gap + TOL < MIN_RIM_DIAMETERS * d:
                rim_issues.append(f"{side_name} aperture leaves {gap:.2f} mm to {label}[{idx}] "
                                  f"(needs {MIN_RIM_DIAMETERS * d:.2f} mm)")
    if len(apertures) == 2 and form == "plate":
        (ax, ay), (bx, by) = centroid_a, centroid_b
        gap = math.hypot(ax - bx, ay - by) - (side_a["aperture"] + side_b["aperture"]) / 2.0
        min_rim = min(min_rim, gap)
        if gap + TOL < MIN_RIM_DIAMETERS * max(d_a, d_b):
            rim_issues.append(f"the two apertures leave {gap:.2f} mm between them")
    if apertures:
        checks.append({
            "id": "aperture_rim",
            "status": "fail" if rim_issues else "pass",
            "detail": ("; ".join(rim_issues[:3]) + (f" (+{len(rim_issues) - 3} more)" if len(rim_issues) > 3 else "")
                       + " (1x hole diameter, rule of thumb, not a rating)"
                       if rim_issues else
                       f"least solid around an aperture is {min_rim:.2f} mm, meeting 1x hole diameter "
                       "(rule of thumb, not a rating)"),
            "depends_on": list(dict.fromkeys(rim_deps)),
        })

    # 4. Print bed fit.
    bed_x, bed_y = bed_mm
    if form == "plate":
        fits_bed = _fits_bed_2d(width_mm, height_mm, bed_x, bed_y)
        bed_detail = (
            f"plate footprint {width_mm:.1f} x {height_mm:.1f} mm "
            f"{'fits' if fits_bed else 'exceeds'} {bed_x:g} x {bed_y:g} mm bed"
        )
    else:
        fits_base = _fits_bed_2d(width_mm, base_leg_mm, bed_x, bed_y)
        fits_side = _fits_bed_2d(base_leg_mm, upright_leg_mm, bed_x, bed_y)
        fits_bed = fits_base and fits_side
        bed_detail = (
            f"angle footprints (base {width_mm:.1f} x {base_leg_mm:.1f} mm, side L-profile "
            f"{base_leg_mm:.1f} x {upright_leg_mm:.1f} mm) {'fit' if fits_bed else 'exceed'} "
            f"{bed_x:g} x {bed_y:g} mm bed"
        )
    checks.append({
        "id": "bed_fit",
        "status": "pass" if fits_bed else "fail",
        "detail": bed_detail,
        "depends_on": [*geom_deps, "bed_mm"],
    })

    # 5. Minimum printable thickness (>= 2.4 mm, 3 perimeters-worth).
    thick_pass = thickness_mm + TOL >= MIN_THICKNESS_MM
    checks.append({
        "id": "min_thickness",
        "status": "pass" if thick_pass else "fail",
        "detail": (
            f"thickness {thickness_mm:g} mm meets the {MIN_THICKNESS_MM:g} mm rule of thumb for a printed bracket "
            "(not a strength figure)"
            if thick_pass
            else f"thickness {thickness_mm:g} mm is below the {MIN_THICKNESS_MM:g} mm rule of thumb for a printed "
            "bracket (not a strength figure)"
        ),
        "depends_on": ["thickness_mm"],
    })

    # 6. Angle inside-corner fillet (radius = thickness).
    if form == "angle":
        checks.append({
            "id": "angle_fillet",
            "status": "pass",
            "detail": (
                f"inside corner fillet radius {thickness_mm:g} mm equals thickness {thickness_mm:g} mm "
                "(reduces sharp-corner concentration; not a fatigue rating)"
            ),
            "depends_on": ["thickness_mm"],
        })

    # 7. Cantilever bending stress at root: sigma = 6 * F * L / (b * t^2).
    if load_n is None:
        checks.append({
            "id": "bending_stress",
            "status": "unknown",
            "detail": "no load was declared; supply load_n and lever_mm to check root bending stress",
            "depends_on": ["load_n", "lever_mm", "thickness_mm", "allowable_mpa"],
        })
    elif lever_mm is not None and lever_mm < MIN_POSITIVE:
        checks.append({
            "id": "bending_stress",
            "status": "unknown",
            "detail": "a load with no lever arm bends nothing; shear and bearing under the screws are not evaluated",
            "depends_on": ["load_n", "lever_mm", "thickness_mm", "allowable_mpa"],
        })
    elif lever_mm is None:
        checks.append({
            "id": "bending_stress",
            "status": "unknown",
            "detail": "no lever arm was declared; supply lever_mm with load_n to check root bending stress",
            "depends_on": ["load_n", "lever_mm", "thickness_mm", "allowable_mpa"],
        })
    else:
        holes_a_mm, holes_b_mm = d_a * len(holes_a_frame), d_b * len(holes_b_frame)
        if form == "angle":
            # A section across one leg can cut that leg's holes and aperture only.
            cut = {a["side"]: a["diameter_mm"] for a in apertures}
            root_b_mm = width_mm - max(holes_a_mm + cut.get("side_a", 0.0), holes_b_mm + cut.get("side_b", 0.0))
        else:
            assert offset_mm is not None
            dx, dy = offset_mm
            if abs(dy) <= TOL < abs(dx):
                root_b_mm = height_mm
            elif abs(dx) <= TOL < abs(dy):
                root_b_mm = width_mm
            else:
                root_b_mm = min(width_mm, height_mm)
            root_b_mm -= holes_a_mm + holes_b_mm + sum(a["diameter_mm"] for a in apertures)
        allowable = allowable_mpa
        stress_deps = ["load_n", "lever_mm", "thickness_mm", "allowable_mpa", *geom_deps,
                       *[f"{a['side']}.aperture_mm" for a in apertures]]
        basis_note = ("load taken square to the face, bending across the thickness; b is the least solid a straight "
                      "section can have (every hole and aperture removed); no stress concentration applied")
        if root_b_mm < MIN_POSITIVE:
            checks.append({
                "id": "bending_stress",
                "status": "unknown",
                "detail": ("the holes and apertures together are as wide as the bracket, so the simple section used "
                           "here cannot say what carries the load"),
                "depends_on": list(dict.fromkeys(stress_deps)),
            })
        elif allowable is None:
            sigma_mpa = 6.0 * load_n * lever_mm / (root_b_mm * thickness_mm * thickness_mm)
            checks.append({
                "id": "bending_stress",
                "status": "unknown",
                "detail": (
                    f"root bending stress {sigma_mpa:.2f} MPa (sigma = 6*F*L/(b*t^2), b={root_b_mm:.1f} mm, "
                    f"t={thickness_mm:g} mm; {basis_note}); no allowable_mpa was given, and this "
                    f"module holds no strength figure for printed {material}: a strength figure for the print is needed"
                ),
                "depends_on": list(dict.fromkeys(stress_deps)),
            })
        else:
            sigma_mpa = 6.0 * load_n * lever_mm / (root_b_mm * thickness_mm * thickness_mm)
            stress_pass = sigma_mpa <= allowable + TOL
            checks.append({
                "id": "bending_stress",
                "status": "pass" if stress_pass else "fail",
                "detail": (
                    f"root bending stress {sigma_mpa:.2f} MPa (b={root_b_mm:.1f} mm, t={thickness_mm:g} mm, "
                    f"{basis_note}) {'<=' if stress_pass else '>'} the {allowable:g} MPa "
                    f"allowable supplied by the caller (basis: {allowable_basis})"
                ),
                "depends_on": list(dict.fromkeys(stress_deps)),
            })

    # A check cannot pass on a number that was assumed: it says what the given numbers would give, and stays unknown.
    assumed_set = set(assumed_inputs)
    for check in checks:
        leaning_on = [dep for dep in check["depends_on"] if dep in assumed_set]
        check["assumed_dependencies"] = leaning_on
        if leaning_on and check["status"] == "pass":
            check["status"], check["on_the_numbers_given"] = "unknown", "pass"
            check["detail"] = f"depends on assumed {', '.join(leaning_on)}; on the numbers given: {check['detail']}"

    # Overall verdict.
    if any(c["status"] == "fail" for c in checks):
        verdict = "fail"
    elif any(c["status"] == "unknown" for c in checks) or assumed_set:
        verdict = "unknown"
    else:
        verdict = "pass"

    return {
        "schema": SCHEMA,
        "form": form,
        "inputs": inputs,
        "assumed_inputs": assumed_inputs,
        "outline_mm": outline_mm,
        "holes": holes_out,
        "apertures": apertures,
        "checks": checks,
        "verdict": verdict,
        "not_checked": list(NOT_CHECKED),
        "sources": dict(SOURCES),
    }


def build(design_result: dict[str, Any], out_dir: str | Path) -> dict[str, Any]:
    """Generate STEP and STL solids for a non-failing bracket design using CadQuery."""
    if not isinstance(design_result, dict):
        raise ValueError("design_result must be a dict")
    if design_result.get("verdict") == "fail":
        failed = [c["id"] for c in design_result.get("checks", []) if c.get("status") == "fail"]
        raise ValueError(f"refusing to build failed bracket design (failed checks: {', '.join(failed) or 'unknown'})")
    form = design_result.get("form")
    if form not in FORMS:
        raise ValueError(f"unsupported bracket form: {form!r}")

    import cadquery as cq  # noqa: PLC0415

    outline = design_result["outline_mm"]
    t = float(outline["thickness_mm"])
    holes = design_result["holes"]

    if form == "plate":
        w = float(outline["width_mm"])
        h = float(outline["height_mm"])
        body = cq.Workplane("XY").box(w, h, t).translate((0.0, 0.0, t / 2.0))
        for side_key in ("side_a", "side_b"):
            side = holes[side_key]
            r = float(side["clearance_mm"]) / 2.0
            for hx, hy in side["positions_mm"]:
                cutter = (
                    cq.Workplane("XY")
                    .circle(r)
                    .extrude(t / 2.0 + 1.0, both=True)
                    .translate((float(hx), float(hy), t / 2.0))
                )
                body = body.cut(cutter)
        for aperture in design_result.get("apertures") or []:
            acx, acy = aperture["centre_mm"]
            cutter = (
                cq.Workplane("XY")
                .circle(float(aperture["diameter_mm"]) / 2.0)
                .extrude(t / 2.0 + 1.0, both=True)
                .translate((float(acx), float(acy), t / 2.0))
            )
            body = body.cut(cutter)
    else:
        w = float(outline["width_mm"])
        base_leg = float(outline["base_leg_mm"])
        upright_leg = float(outline["upright_leg_mm"])
        r_fillet = float(outline["fillet_radius_mm"])
        cx = t + r_fillet
        cz = t + r_fillet
        arc_mid = (cx - r_fillet / math.sqrt(2.0), cz - r_fillet / math.sqrt(2.0))
        body = (
            cq.Workplane("YZ")
            .moveTo(0.0, 0.0)
            .lineTo(base_leg, 0.0)
            .lineTo(base_leg, t)
            .lineTo(cx, t)
            .threePointArc(arc_mid, (t, cz))
            .lineTo(t, upright_leg)
            .lineTo(0.0, upright_leg)
            .close()
            .extrude(w / 2.0, both=True)
        )
        side_a = holes["side_a"]
        ra = float(side_a["clearance_mm"]) / 2.0
        for hx, hy in side_a["positions_mm"]:
            cutter = (
                cq.Workplane("XY")
                .circle(ra)
                .extrude(t / 2.0 + 1.0, both=True)
                .translate((float(hx), float(hy), t / 2.0))
            )
            body = body.cut(cutter)
        side_b = holes["side_b"]
        rb = float(side_b["clearance_mm"]) / 2.0
        for hx, hz in side_b["positions_mm"]:
            cutter = (
                cq.Workplane("XZ")
                .circle(rb)
                .extrude(t / 2.0 + 1.0, both=True)
                .translate((float(hx), t / 2.0, float(hz)))
            )
            body = body.cut(cutter)
        for aperture in design_result.get("apertures") or []:
            acx, acy = (float(v) for v in aperture["centre_mm"])
            plane, where = ("XY", (acx, acy, t / 2.0)) if aperture["side"] == "side_a" else ("XZ", (acx, t / 2.0, acy))
            cutter = (
                cq.Workplane(plane)
                .circle(float(aperture["diameter_mm"]) / 2.0)
                .extrude(t / 2.0 + 1.0, both=True)
                .translate(where)
            )
            body = body.cut(cutter)

    out_path = Path(out_dir)
    out_path.mkdir(parents=True, exist_ok=True)
    step_path = out_path / "bracket.step"
    stl_path = out_path / "bracket.stl"
    cq.exporters.export(body, str(step_path))
    cq.exporters.export(body, str(stl_path))

    solid = body.val()
    bb = solid.BoundingBox()
    vol_mm3 = float(solid.Volume())
    return {
        "step": str(step_path),
        "stl": str(stl_path),
        "bounding_box_mm": {
            "x": round(float(bb.xlen), 3),
            "y": round(float(bb.ylen), 3),
            "z": round(float(bb.zlen), 3),
        },
        "volume_mm3": round(vol_mm3, 2),
        "volume_cm3": round(vol_mm3 / 1000.0, 3),
    }


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    ap.add_argument("--spec", type=Path, required=True, help="Path to bracket spec JSON file.")
    ap.add_argument("--out", type=Path, required=True, help="Output directory for design.json and CAD files.")
    args = ap.parse_args(argv)

    spec = json.loads(args.spec.read_text(encoding="utf-8"))
    result = design(spec)

    args.out.mkdir(parents=True, exist_ok=True)
    result["files"] = ["design.json"]
    for stale in ("bracket.step", "bracket.stl"):  # an earlier run's solid must not outlive a run that built none
        (args.out / stale).unlink(missing_ok=True)
    if result["verdict"] == "fail":
        cad_note = "CAD refused (verdict fail)"
    elif importlib.util.find_spec("cadquery") is None:
        cad_note = "CAD skipped (cadquery not installed)"
    else:
        cad = build(result, args.out)
        result["cad"] = {**cad, "step": "bracket.step", "stl": "bracket.stl"}
        result["files"] += ["bracket.step", "bracket.stl"]
        cad_note = f"wrote bracket.step and bracket.stl ({cad['volume_cm3']:.2f} cm3)"

    o = result["outline_mm"]
    if result["form"] == "angle":
        dims = f"{o['width_mm']:.1f}x{o['base_leg_mm']:.1f}x{o['upright_leg_mm']:.1f}x{o['thickness_mm']:g} mm"
    else:
        dims = f"{o['width_mm']:.1f}x{o['height_mm']:.1f}x{o['thickness_mm']:g} mm"
    counts = {s: sum(1 for c in result["checks"] if c["status"] == s) for s in ("pass", "fail", "unknown")}
    result["summary"] = (f"{result['form']} {dims}, verdict {result['verdict']} "
                         f"({counts['pass']} pass, {counts['fail']} fail, {counts['unknown']} unknown), {cad_note}")
    result["problems"] = [f"{c['id']}: {c['detail']}" for c in result["checks"] if c["status"] == "fail"]
    result["claim_boundary"] = ("Geometry and rule-of-thumb checks on declared hole patterns only. " + NOT_CHECKED[-1])
    (args.out / "design.json").write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(result))
    return 0


if __name__ == "__main__":
    sys.exit(main())
