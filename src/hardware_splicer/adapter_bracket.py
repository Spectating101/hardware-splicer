"""Printable adapter bracket joining mounting-hole patterns, with the checks that say whether it is sound.

    python -m hardware_splicer.adapter_bracket --spec spec.json --out DIR

Given parts described by measured mounting-hole patterns (two sides side_a and side_b, or 2 to 6 named entries in
sides on a flat plate) and metric screw sizes (M2 to M5), build a flat plate, a 90-degree L-bracket (side A on the base
leg, side B on the upright leg), or a through-bolt spacer (one shared hole pattern).

Coordinates: each side gives its holes as [x, y] in millimetres in its own frame, with any origin; only the shape of
the pattern matters, and it is placed by its centroid. On a two-side plate both patterns lie in one face, side B's
centroid at offset_mm = [dx, dy] from side A's. With sides, each entry gives at_mm = [x, y] placing its centroid in a
common frame (the first entry may omit at_mm and sits at [0, 0]). On a spacer one pattern is centred on the block. On
an angle bracket x runs along the bend line for both sides and each pattern is centred on the bracket's width; a side's
y runs away from the bend line, along the base leg for side A and up the upright leg for side B, and the row nearest
the bend is placed just clear of the corner fillet. keepout is the [width, height] of the part's body around the
pattern centroid; bed_mm is the printer bed's [x, y].

Hole clearances come from ISO 273 medium series (in SOURCES): M2 2.4 mm, M2.5 2.9 mm, M3 3.4 mm, M4 4.5 mm, M5 5.5 mm.
Holes are drawn larger than the ISO clearance by printed_hole_allowance_mm (default 0.2 mm) because printed holes come
out undersize; 0.2 mm is a rule of thumb, not a tolerance class; print one hole and try the screw.
Screw head clearance uses 2 x nominal screw diameter (M2 4.0, M2.5 5.0, M3 6.0, M4 8.0, M5 10.0 mm).

A limit that is a rule of thumb about how much plastic to leave (edge distance, web, rim, screw-head clearance) does
not fail a design that falls short of it: the check reports "unknown", says how much plastic is left, and the solid is
still written. A design fails, and no solid is written, when a hole or opening as drawn overlaps another, breaks out
of its face or leaves less than 0.8 mm of wall (two lines of a 0.4 mm nozzle), or when a screw head lands inside a
part's declared body. A plate too large for the bed fails the bed check and is still written, to be split or printed on a
larger bed. outline_mm = [width, height] fixes the outline of a plate or spacer instead of letting the margins set it.

Checks and rules:
* Hole edge distance: centre of every hole to every outer edge (and, on an angle bracket, to the inside fillet tangent
  line) is at least 2 x hole diameter. This is a printed-part rule of thumb, not a strength rating.
* Hole web: edge-to-edge solid material between any two holes on the same face is at least 1 x the larger hole diameter
  (rule of thumb).
* Pattern collision and keepout: holes and screw heads of different sides do not collide, and each side's screw heads
  (2 x nominal diameter) clear every other side's keepout rectangle centred on that pattern's centroid. Omitted for a
  spacer (one shared pattern).
* Print bed fit: the flat footprint fits the declared bed (allowing 90-degree rotation; for an angle bracket, both the
  base-down footprint and the side-down L-profile must fit).
* Minimum thickness: at least 2.4 mm, a rule of thumb for a printed bracket, not a strength figure. A spacer allows
  thickness up to 60 mm.
* Angle inside fillet: an angle bracket includes an inside-corner fillet of radius equal to thickness, reported in the
  outline and checks.
* Aperture rim: a side may declare aperture_mm, the diameter of a round opening centred on the centroid of its hole
  pattern (a fan's air path, a motor boss, a duct bore). The solid left between the opening and the edge of its face
  (on an angle bracket, also the corner fillet), between the opening and every hole on that face, and between any two
  openings on the same plate, is at least 1 x the relevant hole diameter (the same rule of thumb as the hole web).
* Collar wall and clearance (plate only): a side with aperture_mm may declare a round collar tube standing on the +Z
  face around the aperture, optionally tapered to taper_mm at its far end and optionally with an empty hole list (no
  screw). The wall at the thin end, (min(outer_mm, taper_mm) - aperture_mm) / 2, must be at least wall_mm (default
  2.5 mm, rule of thumb), and every screw head on the plate must clear the collar's outer circle at the plate face.
* Root bending stress: when load_n and a lever_mm above zero are declared, compute simple cantilever bending stress
  sigma = 6 * F * L / (b * t^2) in MPa. The load is taken to act square to the bracket's face, bending it across its
  thickness; a load in the plane of the plate, twisting, shear and bearing are not evaluated. b is the narrower side
  of the plate (or, for the two-side plate when side B is offset along one axis only, the side across that axis; the
  width of an angle bracket) less every aperture and every hole a section could cut, which is the least solid any
  straight section can have. No stress concentration at holes or the corner is applied. The stress is compared only
  with an allowable_mpa the caller supplies with its basis; this module holds no strength figure for any printed
  material, so without one the check reports the computed stress with status "unknown". Without load_n it is "unknown"
  too. On a spacer, load is taken in compression by the bolts and is not evaluated here.
* Screw heads across the corner (angle only): a head is taken as 2 x nominal across and 1 x nominal tall (the
  proportions of an ISO 4762 socket cap screw, used as a rule of thumb). The first hole row of side A is placed far
  enough from the corner to clear a side B head. Washers, nuts and tool access are not checked.

A default for a design choice (thickness, material, offset, printed_hole_allowance_mm, collar wall) is reported with
basis "default" and is not an assumption about the world. A defaulted bed size is one (220 x 220 mm is assumed when
bed_mm is left out), and so is any input given with basis "assumed". A check that would pass but depends on such an
input is reported "unknown", with what the numbers given would have produced, and the verdict is "unknown" instead of
"pass" whichever check the input feeds. Lengths, loads and stresses must lie between 0.001 and 100000.

Not checked: screw pull-out or thread strength, layer-direction strength, vibration and fatigue, thermal softening near
a motor, printed hole size and part shrinkage, duct fit on a collar, and any physical print or load test. Passing
checks here does not approve a bracket for load-bearing service.
"""
from __future__ import annotations

import argparse
import importlib.util
import json
import math
import re
import sys
from pathlib import Path
from typing import Any
from xml.sax.saxutils import escape as _xml_escape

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

FORMS = ("plate", "angle", "spacer")
MATERIALS = ("PLA", "PETG", "ABS")
VALID_BASES = ("measured", "datasheet", "assumed", "given")

# Defaults for these are design choices, not facts about the parts or the printer.
DESIGN_CHOICES = frozenset({"form", "thickness_mm", "material", "offset_mm", "printed_hole_allowance_mm"})
SIDE_DESIGN_CHOICES = frozenset({"at_mm", "collar.wall_mm", "collar.taper_mm"})
SIDE_NAME_RE = re.compile(r"^[a-z0-9_]{1,32}$")

MIN_SIDES = 2
MAX_SIDES = 6
MIN_HOLES = 1
MAX_HOLES = 12
MIN_EDGE_DIAMETERS = 2.0
MIN_WEB_DIAMETERS = 1.0
MIN_RIM_DIAMETERS = 1.0
MIN_THICKNESS_MM = 2.4
MAX_SPACER_THICKNESS_MM = 60.0
SPACER_MATCH_TOL_MM = 0.01
DEFAULT_THICKNESS_MM = 4.0
DEFAULT_PRINTED_HOLE_ALLOWANCE_MM = 0.2
MAX_PRINTED_HOLE_ALLOWANCE_MM = 1.0
DEFAULT_COLLAR_WALL_MM = 2.5
DEFAULT_COLLAR_RIM_MM = 3.0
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
    "Printed hole size and part shrinkage are not predicted; print a test hole and try the screw.",
    "Whether a duct or hose actually fits the collar is not checked; duct sizes vary and the far-end diameter "
    "should be measured on the duct in hand.",
    "Nothing here has been printed or loaded; print, measure, and load-test the bracket before relying on it.",
)


# Less plastic than this between two cut-outs, or to an edge, is not a wall a 0.4 mm nozzle can lay (two lines).
MIN_WALL_MM = 0.8
# Checks whose limit is a rule of thumb about how much plastic to leave, not a limit of what can be made.
RULES_OF_THUMB = frozenset({"hole_edge_distance", "hole_web", "pattern_collision", "aperture_rim", "collar_clearance"})


def _impossible_geometry(form: str, outline: dict[str, float], holes: dict[str, Any], apertures: list[dict[str, Any]],
                         collars: list[dict[str, Any]] | None = None) -> tuple[list[str], float]:
    """Holes (as drawn) and openings that overlap one another or break out of the face they are on, and the least
    plastic left between any two of them or to an edge."""
    w, t = float(outline["width_mm"]), float(outline["thickness_mm"])
    if form == "angle":
        faces = {"base_leg": (-w / 2, w / 2, 2 * t, float(outline["base_leg_mm"])),
                 "upright_leg": (-w / 2, w / 2, 2 * t, float(outline["upright_leg_mm"]))}
    else:
        h = float(outline["height_mm"])
        faces = {name: (-w / 2, w / 2, -h / 2, h / 2) for name in ("plate", "spacer")}
    circles: dict[str, list[tuple[float, float, float, str, bool]]] = {}
    for name, side in holes.items():
        if not side["positions_mm"]:
            continue  # a side that is only a collar has no holes
        radius = float(side.get("drawn_mm") or side["clearance_mm"]) / 2.0
        for i, (x, y) in enumerate(side["positions_mm"]):
            circles.setdefault(side["face"], []).append((float(x), float(y), radius, f"{name}[{i}]", False))
    for aperture in apertures:
        x, y = aperture["centre_mm"]
        circles.setdefault(aperture["face"], []).append(
            (float(x), float(y), float(aperture["diameter_mm"]) / 2.0, f"{aperture['side']} opening", True))
    found: list[str] = []
    least = float("inf")
    for face, items in circles.items():
        x0, x1, y0, y1 = faces[face]
        for i, (x, y, r, label, opening) in enumerate(items):
            edge = min(x - x0, x1 - x, y - y0, y1 - y) - r
            least = min(least, edge)
            if edge <= TOL:
                found.append(f"{label} breaks out of the {face.replace('_', ' ')} edge by {-edge:.2f} mm")
            elif edge + TOL < MIN_WALL_MM:
                found.append(f"{label} leaves {edge:.2f} mm to the {face.replace('_', ' ')} edge, less than the "
                             f"{MIN_WALL_MM:g} mm a wall needs")
            for x2, y2, r2, label2, opening2 in items[i + 1:]:
                gap = math.hypot(x - x2, y - y2) - r - r2
                if opening and opening2 and gap <= TOL:
                    continue  # two openings that meet are one larger opening; the rim check reports it
                least = min(least, gap)
                if gap <= TOL:
                    found.append(f"{label} and {label2} overlap by {-gap:.2f} mm")
                elif gap + TOL < MIN_WALL_MM:
                    found.append(f"{label} and {label2} leave {gap:.2f} mm between them, less than the "
                                 f"{MIN_WALL_MM:g} mm a wall needs")
    # A collar is solid added on the plate face: it must stand on the plate, and it must not bury a screw hole.
    for collar in collars or []:
        cx, cy = (float(v) for v in collar["centre_mm"])
        outer = float(collar["outer_mm"]) / 2.0
        x0, x1, y0, y1 = faces["plate"]
        over = outer - min(cx - x0, x1 - cx, cy - y0, y1 - cy)
        if over > TOL:
            found.append(f"{collar['side']} collar overhangs the plate edge by {over:.2f} mm")
        for x, y, r, label, opening in circles.get("plate", []):
            if opening:
                continue
            gap = math.hypot(x - cx, y - cy) - r - outer
            if gap <= TOL:
                found.append(f"{collar['side']} collar stands on {label} and would bury it")
            least = min(least, gap)
    return found, least


def _is_design_choice(name: str) -> bool:
    if name in DESIGN_CHOICES:
        return True
    _, _, suffix = name.partition(".")
    return suffix in SIDE_DESIGN_CHOICES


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


def _parse_collar(raw: Any, side_name: str) -> dict[str, Any]:
    if not isinstance(raw, dict):
        raise ValueError(f"{side_name}.collar must be a dict")
    if "outer_mm" not in raw or raw["outer_mm"] is None:
        raise ValueError(f"{side_name}.collar.outer_mm is required")
    outer_mm, outer_basis = _parse_number(
        raw["outer_mm"], f"{side_name}.collar.outer_mm", allow_zero=False, allow_negative=False
    )
    if "length_mm" not in raw or raw["length_mm"] is None:
        raise ValueError(f"{side_name}.collar.length_mm is required")
    length_mm, length_basis = _parse_number(
        raw["length_mm"], f"{side_name}.collar.length_mm", allow_zero=False, allow_negative=False
    )
    if raw.get("wall_mm") is not None:
        wall_mm, wall_basis = _parse_number(
            raw["wall_mm"], f"{side_name}.collar.wall_mm", allow_zero=False, allow_negative=False
        )
    else:
        wall_mm, wall_basis = DEFAULT_COLLAR_WALL_MM, "default"
    if raw.get("taper_mm") is not None:
        taper_mm, taper_basis = _parse_number(
            raw["taper_mm"], f"{side_name}.collar.taper_mm", allow_zero=False, allow_negative=False
        )
    else:
        taper_mm, taper_basis = outer_mm, "default"
    return {
        "outer_mm": outer_mm,
        "outer_basis": outer_basis,
        "length_mm": length_mm,
        "length_basis": length_basis,
        "wall_mm": wall_mm,
        "wall_basis": wall_basis,
        "taper_mm": taper_mm,
        "taper_basis": taper_basis,
    }


def _parse_side(raw: Any, side_name: str) -> dict[str, Any]:
    if not isinstance(raw, dict):
        raise ValueError(f"{side_name} must be a dict")

    aperture: float | None = None
    aperture_basis: str | None = None
    if raw.get("aperture_mm") is not None:
        aperture, aperture_basis = _parse_number(
            raw["aperture_mm"], f"{side_name}.aperture_mm", allow_zero=False, allow_negative=False
        )
        if aperture < MIN_APERTURE_MM:
            raise ValueError(f"{side_name}.aperture_mm must be at least {MIN_APERTURE_MM:g} mm")

    collar: dict[str, Any] | None = None
    if raw.get("collar") is not None:
        collar = _parse_collar(raw["collar"], side_name)
        if aperture is None:
            raise ValueError(f"{side_name} declares a collar and must also declare aperture_mm")

    if "holes" not in raw or raw["holes"] is None:
        if collar is None:
            raise ValueError(f"{side_name}.holes is required")
        holes_raw: Any = []
    else:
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
    if len(holes_seq) == 0:
        if collar is None:
            raise ValueError(f"{side_name} must have between {MIN_HOLES} and {MAX_HOLES} holes, or a collar")
        coords: list[list[float]] = []
        holes_basis = holes_default_basis
    elif len(holes_seq) > MAX_HOLES:
        raise ValueError(
            f"{side_name}.holes must have between {MIN_HOLES} and {MAX_HOLES} holes, got {len(holes_seq)}"
        )
    else:
        coords = []
        coord_bases: list[str] = []
        for idx, entry in enumerate(holes_seq):
            pt, b = _parse_pair(entry, f"{side_name}.holes[{idx}]", default_basis=holes_default_basis)
            coords.append(pt)
            coord_bases.append(b)
        if isinstance(holes_raw, dict):
            coord_bases.append(holes_default_basis)  # a basis stated for the whole pattern is not lost to its points
        holes_basis = _combine_bases(coord_bases)

    screw: str | None = None
    screw_basis: str | None = None
    if coords:
        if "screw" not in raw or raw["screw"] is None:
            raise ValueError(f"{side_name}.screw is required")
        screw, screw_basis = _parse_choice(raw["screw"], f"{side_name}.screw", tuple(SCREWS))
    elif raw.get("screw") is not None:
        screw, screw_basis = _parse_choice(raw["screw"], f"{side_name}.screw", tuple(SCREWS))

    keepout: list[float] | None = None
    keepout_basis: str | None = None
    if raw.get("keepout") is not None:
        keepout, keepout_basis = _parse_pair(
            raw["keepout"], f"{side_name}.keepout", allow_zero=False, allow_negative=False
        )

    return {
        "screw": screw,
        "screw_basis": screw_basis,
        "holes": coords,
        "holes_basis": holes_basis,
        "keepout": keepout,
        "keepout_basis": keepout_basis,
        "aperture": aperture,
        "aperture_basis": aperture_basis,
        "collar": collar,
    }


def _relative_holes(holes: list[list[float]]) -> tuple[list[tuple[float, float]], tuple[float, float]]:
    if not holes:
        return [], (0.0, 0.0)
    n = len(holes)
    cx = sum(p[0] for p in holes) / n
    cy = sum(p[1] for p in holes) / n
    return [(p[0] - cx, p[1] - cy) for p in holes], (cx, cy)


def _patterns_match(
    rel_a: list[tuple[float, float]],
    rel_b: list[tuple[float, float]],
    tol: float = SPACER_MATCH_TOL_MM,
) -> bool:
    """Return True if two centred hole patterns match point-for-point within tol mm (any ordering)."""
    if len(rel_a) != len(rel_b):
        return False
    used = [False] * len(rel_b)
    for ax, ay in rel_a:
        best_idx = -1
        best_dist = tol + TOL
        for j, (bx, by) in enumerate(rel_b):
            if used[j]:
                continue
            dist = math.hypot(ax - bx, ay - by)
            if dist <= best_dist:
                best_dist = dist
                best_idx = j
        if best_idx < 0:
            return False
        used[best_idx] = True
    return True


def _default_plate_offset(
    rel_a: list[tuple[float, float]],
    rel_b: list[tuple[float, float]],
    screw_a: dict[str, float] | None,
    screw_b: dict[str, float] | None,
    keepout_a: list[float] | None,
    keepout_b: list[float] | None,
    aperture_a: float | None = None,
    aperture_b: float | None = None,
    collar_a: dict[str, Any] | None = None,
    collar_b: dict[str, Any] | None = None,
) -> list[float]:
    """Choose [dx, 0.0] placing side B to the right of side A without hole, web, collar, or keepout conflict."""
    d_a = screw_a["clearance_mm"] if screw_a is not None else None
    d_b = screw_b["clearance_mm"] if screw_b is not None else None
    head_a = screw_a["head_mm"] if screw_a is not None else 0.0
    head_b = screw_b["head_mm"] if screw_b is not None else 0.0
    ds = [d for d in (d_a, d_b) if d is not None]
    max_d = max(ds) if ds else DEFAULT_COLLAR_RIM_MM

    dx_req = 0.0
    if rel_a and rel_b:
        assert d_a is not None and d_b is not None
        a_max_x = max(x for x, _ in rel_a)
        b_min_x = min(x for x, _ in rel_b)
        # Satisfy both hole-web rule and screw-head clearance between patterns.
        min_center_dx = max(0.5 * (d_a + d_b) + max(d_a, d_b), 0.5 * (head_a + head_b))
        dx_req = max(dx_req, a_max_x - b_min_x + min_center_dx)
    if keepout_a is not None and rel_b:
        dx_req = max(dx_req, keepout_a[0] / 2.0 - min(x for x, _ in rel_b) + head_b / 2.0)
    if keepout_b is not None and rel_a:
        dx_req = max(dx_req, max(x for x, _ in rel_a) + head_a / 2.0 + keepout_b[0] / 2.0)
    # Each aperture keeps its rim to the other side's holes, and the two apertures to each other.
    if aperture_a is not None and rel_b:
        assert d_b is not None
        dx_req = max(dx_req, aperture_a / 2.0 + MIN_RIM_DIAMETERS * d_b + d_b / 2.0 - min(x for x, _ in rel_b))
    if aperture_b is not None and rel_a:
        assert d_a is not None
        dx_req = max(dx_req, max(x for x, _ in rel_a) + d_a / 2.0 + MIN_RIM_DIAMETERS * d_a + aperture_b / 2.0)
    if aperture_a is not None and aperture_b is not None:
        dx_req = max(dx_req, (aperture_a + aperture_b) / 2.0 + MIN_RIM_DIAMETERS * max_d)
    if collar_a is not None and rel_b:
        dx_req = max(dx_req, collar_a["outer_mm"] / 2.0 + head_b / 2.0 - min(x for x, _ in rel_b))
    if collar_b is not None and rel_a:
        dx_req = max(dx_req, max(x for x, _ in rel_a) + head_a / 2.0 + collar_b["outer_mm"] / 2.0)
    if collar_a is not None and collar_b is not None:
        dx_req = max(dx_req, (collar_a["outer_mm"] + collar_b["outer_mm"]) / 2.0)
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
        raise ValueError("form is required ('plate', 'angle', or 'spacer')")
    form, form_basis = _parse_choice(spec["form"], "form", FORMS)

    has_sides = "sides" in spec and spec["sides"] is not None
    has_ab = spec.get("side_a") is not None or spec.get("side_b") is not None
    if has_sides and has_ab:
        raise ValueError("give either 'sides' or 'side_a'/'side_b', not both")
    if has_sides and form != "plate":
        raise ValueError("'sides' applies to the plate form only")

    if "thickness_mm" in spec and spec["thickness_mm"] is not None:
        thickness_mm, thickness_basis = _parse_number(
            spec["thickness_mm"], "thickness_mm", allow_zero=False, allow_negative=False
        )
    else:
        thickness_mm, thickness_basis = DEFAULT_THICKNESS_MM, "default"
    if form == "spacer" and thickness_mm > MAX_SPACER_THICKNESS_MM:
        raise ValueError(f"spacer thickness_mm must not exceed {MAX_SPACER_THICKNESS_MM:g} mm")

    if "printed_hole_allowance_mm" in spec and spec["printed_hole_allowance_mm"] is not None:
        printed_hole_allowance_mm, allowance_basis = _parse_number(
            spec["printed_hole_allowance_mm"],
            "printed_hole_allowance_mm",
            allow_zero=True,
            allow_negative=False,
        )
        if printed_hole_allowance_mm > MAX_PRINTED_HOLE_ALLOWANCE_MM:
            raise ValueError(
                f"printed_hole_allowance_mm must be between 0 and {MAX_PRINTED_HOLE_ALLOWANCE_MM:g}"
            )
    else:
        printed_hole_allowance_mm, allowance_basis = DEFAULT_PRINTED_HOLE_ALLOWANCE_MM, "default"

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

    use_sides = False
    offset_mm: list[float] | None = None
    offset_basis: str | None = None
    input_sides: list[dict[str, Any]] = []
    placed_sides: list[dict[str, Any]] = []
    spacer_side_b: dict[str, Any] | None = None

    if has_sides:
        use_sides = True
        if spec.get("offset_mm") is not None:
            raise ValueError("offset_mm applies to the two-side plate form only; use at_mm on each entry of sides")
        sides_raw = spec["sides"]
        if not isinstance(sides_raw, (list, tuple)) or len(sides_raw) < MIN_SIDES or len(sides_raw) > MAX_SIDES:
            raise ValueError(f"sides must be a list of {MIN_SIDES} to {MAX_SIDES} side objects")
        seen_names: set[str] = set()
        for idx, raw_side in enumerate(sides_raw):
            if not isinstance(raw_side, dict):
                raise ValueError(f"sides[{idx}] must be a dict")
            if raw_side.get("name") is not None:
                sname = raw_side["name"]
                if not isinstance(sname, str) or not SIDE_NAME_RE.fullmatch(sname):
                    raise ValueError(f"sides[{idx}].name must match [a-z0-9_]{{1,32}}, not {sname!r}")
            else:
                sname = f"side_{idx + 1}"
            if sname in seen_names:
                raise ValueError(f"duplicate side name in sides: {sname!r}")
            seen_names.add(sname)
            parsed = _parse_side(raw_side, sname)
            if raw_side.get("at_mm") is not None:
                at_mm, at_basis = _parse_pair(raw_side["at_mm"], f"{sname}.at_mm")
            elif idx == 0:
                at_mm, at_basis = [0.0, 0.0], "default"
            else:
                raise ValueError(f"{sname}.at_mm is required (only the first side may omit at_mm)")
            parsed["name"] = sname
            parsed["at_mm"] = at_mm
            parsed["at_basis"] = at_basis
            parsed["at_dep"] = f"{sname}.at_mm"
            input_sides.append(parsed)
        placed_sides = list(input_sides)
    elif form == "spacer":
        if spec.get("offset_mm") is not None:
            raise ValueError("offset_mm applies to the plate form only; a spacer shares one pattern")
        if spec.get("side_a") is None:
            raise ValueError("side_a is required")
        side_a = _parse_side(spec["side_a"], "side_a")
        if side_a["collar"] is not None:
            raise ValueError("collar applies to the plate form only")
        side_a["name"] = "side_a"
        side_a["at_mm"] = [0.0, 0.0]
        side_a["at_basis"] = None
        side_a["at_dep"] = None
        input_sides.append(side_a)
        if spec.get("side_b") is not None:
            spacer_side_b = _parse_side(spec["side_b"], "side_b")
            if spacer_side_b["collar"] is not None:
                raise ValueError("collar applies to the plate form only")
            if spacer_side_b["screw"] != side_a["screw"]:
                raise ValueError("a spacer shares one pattern: side_b screw must match side_a")
            rel_a_chk, _ = _relative_holes(side_a["holes"])
            rel_b_chk, _ = _relative_holes(spacer_side_b["holes"])
            if not _patterns_match(rel_a_chk, rel_b_chk, SPACER_MATCH_TOL_MM):
                raise ValueError(
                    "a spacer shares one pattern: side_b hole pattern must match side_a within 0.01 mm after centring"
                )
            if (
                side_a["aperture"] is not None
                and spacer_side_b["aperture"] is not None
                and abs(side_a["aperture"] - spacer_side_b["aperture"]) > SPACER_MATCH_TOL_MM
            ):
                raise ValueError("a spacer shares one pattern: side_b aperture_mm must match side_a")
            spacer_side_b["name"] = "side_b"
            spacer_side_b["at_mm"] = [0.0, 0.0]
            spacer_side_b["at_basis"] = None
            spacer_side_b["at_dep"] = None
            input_sides.append(spacer_side_b)
        spacer_entry = dict(side_a)
        if spacer_entry["aperture"] is None and spacer_side_b is not None and spacer_side_b["aperture"] is not None:
            spacer_entry["aperture"] = spacer_side_b["aperture"]
        spacer_entry["keepout"] = None
        placed_sides = [spacer_entry]
    else:
        if "side_a" not in spec or "side_b" not in spec:
            raise ValueError("side_a and side_b are required")
        side_a = _parse_side(spec["side_a"], "side_a")
        side_b = _parse_side(spec["side_b"], "side_b")
        if form != "plate" and (side_a["collar"] is not None or side_b["collar"] is not None):
            raise ValueError("collar applies to the plate form only")
        rel_a, _ = _relative_holes(side_a["holes"])
        rel_b, _ = _relative_holes(side_b["holes"])
        screw_a_info = SCREWS[side_a["screw"]] if side_a["screw"] is not None else None
        screw_b_info = SCREWS[side_b["screw"]] if side_b["screw"] is not None else None
        if form == "plate":
            if spec.get("offset_mm") is not None:
                offset_mm, offset_basis = _parse_pair(spec["offset_mm"], "offset_mm")
            else:
                offset_mm = _default_plate_offset(
                    rel_a,
                    rel_b,
                    screw_a_info,
                    screw_b_info,
                    side_a["keepout"],
                    side_b["keepout"],
                    side_a["aperture"],
                    side_b["aperture"],
                    side_a["collar"],
                    side_b["collar"],
                )
                offset_basis = "default"
        elif spec.get("offset_mm") is not None:
            raise ValueError(
                "offset_mm applies to the plate form only; an angle bracket centres both patterns on its width"
            )
        side_a["name"] = "side_a"
        side_a["at_mm"] = [0.0, 0.0]
        side_a["at_basis"] = None
        side_a["at_dep"] = None
        side_b["name"] = "side_b"
        side_b["at_mm"] = list(offset_mm) if offset_mm is not None else [0.0, 0.0]
        side_b["at_basis"] = None
        side_b["at_dep"] = "offset_mm" if form == "plate" else None
        input_sides = [side_a, side_b]
        placed_sides = [side_a, side_b]

    # Enrich every placed side with screw dimensions and centred relative holes.
    for s in placed_sides:
        sinfo = SCREWS[s["screw"]] if s["screw"] is not None else None
        s["d"] = sinfo["clearance_mm"] if sinfo is not None else None
        s["drawn_d"] = round(s["d"] + printed_hole_allowance_mm, 4) if s["d"] is not None else None
        s["head"] = sinfo["head_mm"] if sinfo is not None else None
        s["nominal"] = sinfo["nominal_mm"] if sinfo is not None else None
        s["rel_holes"], _ = _relative_holes(s["holes"])

    # Record every input with its basis and collect assumed or defaulted inputs.
    inputs: dict[str, dict[str, Any]] = {
        "form": {"value": form, "basis": form_basis},
    }
    for s in input_sides:
        sname = s["name"]
        inputs[f"{sname}.holes"] = {"value": s["holes"], "basis": s["holes_basis"]}
        if s["screw"] is not None:
            inputs[f"{sname}.screw"] = {"value": s["screw"], "basis": s["screw_basis"]}
        if s["aperture"] is not None:
            inputs[f"{sname}.aperture_mm"] = {"value": s["aperture"], "basis": s["aperture_basis"]}
        if s["keepout"] is not None and form != "spacer":
            inputs[f"{sname}.keepout"] = {"value": s["keepout"], "basis": s["keepout_basis"]}
        if s["collar"] is not None:
            col = s["collar"]
            inputs[f"{sname}.collar.outer_mm"] = {"value": col["outer_mm"], "basis": col["outer_basis"]}
            inputs[f"{sname}.collar.taper_mm"] = {"value": col["taper_mm"], "basis": col["taper_basis"]}
            inputs[f"{sname}.collar.length_mm"] = {"value": col["length_mm"], "basis": col["length_basis"]}
            inputs[f"{sname}.collar.wall_mm"] = {"value": col["wall_mm"], "basis": col["wall_basis"]}
        if use_sides:
            inputs[f"{sname}.at_mm"] = {"value": s["at_mm"], "basis": s["at_basis"]}
    inputs.update({
        "thickness_mm": {"value": thickness_mm, "basis": thickness_basis},
        "printed_hole_allowance_mm": {"value": printed_hole_allowance_mm, "basis": allowance_basis},
        "material": {"value": material, "basis": material_basis},
        "bed_mm": {"value": bed_mm, "basis": bed_basis},
        "load_n": {"value": load_n, "basis": load_basis},
        "lever_mm": {"value": lever_mm, "basis": lever_basis},
        "allowable_mpa": {"value": allowable_mpa, "basis": allowable_basis},
    })
    if offset_mm is not None:
        inputs["offset_mm"] = {"value": offset_mm, "basis": offset_basis}

    assumed_inputs = sorted(
        name for name, entry in inputs.items()
        if entry["basis"] == "assumed" or (entry["basis"] == "default" and not _is_design_choice(name))
    )

    plate_hole_ds = [s["d"] for s in placed_sides if s["d"] is not None]
    collar_rim = max(plate_hole_ds) if plate_hole_ds else DEFAULT_COLLAR_RIM_MM

    # Place holes and size the bracket outline in the bracket frame.
    if form in ("plate", "spacer"):
        xs_min: list[float] = []
        xs_max: list[float] = []
        ys_min: list[float] = []
        ys_max: list[float] = []
        for s in placed_sides:
            ax, ay = s["at_mm"]
            raw_pts = [(ax + rx, ay + ry) for rx, ry in s["rel_holes"]]
            s["raw_holes"] = raw_pts
            if raw_pts:
                assert s["d"] is not None
                margin = MIN_EDGE_DIAMETERS * s["d"]
                xs_min.extend(x - margin for x, _ in raw_pts)
                xs_max.extend(x + margin for x, _ in raw_pts)
                ys_min.extend(y - margin for _, y in raw_pts)
                ys_max.extend(y + margin for _, y in raw_pts)
            # An aperture is centred on its side's pattern centroid; the plate grows to leave its rim.
            if s["aperture"] is not None:
                d_ref = s["d"] if s["d"] is not None else collar_rim
                reach = s["aperture"] / 2.0 + MIN_RIM_DIAMETERS * d_ref
                xs_min.append(ax - reach)
                xs_max.append(ax + reach)
                ys_min.append(ay - reach)
                ys_max.append(ay + reach)
            # A collar's footprint counts for plate sizing with a rim of max hole dia (or 3 mm if no holes).
            if s["collar"] is not None:
                reach = s["collar"]["outer_mm"] / 2.0 + collar_rim
                xs_min.append(ax - reach)
                xs_max.append(ax + reach)
                ys_min.append(ay - reach)
                ys_max.append(ay + reach)

        x_min, x_max = min(xs_min), max(xs_max)
        y_min, y_max = min(ys_min), max(ys_max)
        cx_plate = (x_min + x_max) / 2.0
        cy_plate = (y_min + y_max) / 2.0
        width_mm = _ceil_mm(x_max - x_min)
        height_mm = _ceil_mm(y_max - y_min)
        # The caller may fix the outline (a spacer the size of the fan it sits between, a plate that must fit a
        # recess). The margins above are rules of thumb; a smaller outline is judged by the checks, not refused.
        if spec.get("outline_mm") is not None:
            (width_mm, height_mm), outline_basis = _parse_pair(
                spec["outline_mm"], "outline_mm", allow_zero=False, allow_negative=False)
            inputs["outline_mm"] = {"value": [width_mm, height_mm], "basis": outline_basis}
            if outline_basis == "assumed":
                assumed_inputs = sorted({*assumed_inputs, "outline_mm"})

        face_name = "spacer" if form == "spacer" else "plate"
        holes_out: dict[str, Any] = {}
        for s in placed_sides:
            ax, ay = s["at_mm"]
            frame_pts = [(x - cx_plate, y - cy_plate) for x, y in s["raw_holes"]]
            s["frame_holes"] = frame_pts
            s["centroid"] = (ax - cx_plate, ay - cy_plate)
            holes_out[s["name"]] = {
                "screw": s["screw"],
                "clearance_mm": s["d"],
                "drawn_mm": s["drawn_d"],
                "head_mm": s["head"],
                "face": face_name,
                "plane": "XY",
                "axis": "Z",
                "positions_mm": [[round(x, 4), round(y, 4)] for x, y in frame_pts],
            }

        outline_mm: dict[str, float] = {
            "width_mm": width_mm,
            "height_mm": height_mm,
            "thickness_mm": round(thickness_mm, 3),
        }
        base_leg_mm = 0.0
        upright_leg_mm = 0.0
    else:
        sa, sb = placed_sides[0], placed_sides[1]
        assert sa["d"] is not None and sb["d"] is not None
        assert sa["head"] is not None and sb["head"] is not None
        assert sb["nominal"] is not None
        d_a, head_a = sa["d"], sa["head"]
        d_b, head_b = sb["d"], sb["head"]
        rel_a, rel_b = sa["rel_holes"], sb["rel_holes"]

        margin_a = MIN_EDGE_DIAMETERS * d_a
        margin_b = MIN_EDGE_DIAMETERS * d_b
        # An aperture is centred on its side's pattern centroid (0, 0 in that side's own frame) and keeps its rim.
        reach_a = sa["aperture"] / 2.0 + MIN_RIM_DIAMETERS * d_a if sa["aperture"] is not None else 0.0
        reach_b = sb["aperture"] / 2.0 + MIN_RIM_DIAMETERS * d_b if sb["aperture"] is not None else 0.0
        x_min = min([rx - margin_a for rx, _ in rel_a] + [rx - margin_b for rx, _ in rel_b] + [-reach_a, -reach_b])
        x_max = max([rx + margin_a for rx, _ in rel_a] + [rx + margin_b for rx, _ in rel_b] + [reach_a, reach_b])
        x_shift = -(x_min + x_max) / 2.0
        width_mm = _ceil_mm(x_max - x_min)

        # Base leg (side A) lies along +Y with upright leg in y in [0, t] and fillet ending at y = 2*t.
        fillet_end = 2.0 * thickness_mm
        # ... and far enough that a side B screw head (1 x nominal tall) does not meet a side A head.
        y_first_a = max(fillet_end + max(margin_a, head_a / 2.0),
                        thickness_mm + sb["nominal"] + head_a / 2.0)
        y_shift_a = max(y_first_a - min(ry for _, ry in rel_a), fillet_end + reach_a)
        holes_a_frame = [(rx + x_shift, ry + y_shift_a) for rx, ry in rel_a]
        base_leg_mm = _ceil_mm(max(max(y for _, y in holes_a_frame) + margin_a, y_shift_a + reach_a))

        # Upright leg (side B) lies along +Z with base leg in z in [0, t] and fillet ending at z = 2*t.
        z_first_b = fillet_end + max(margin_b, head_b / 2.0)
        z_shift_b = max(z_first_b - min(ry for _, ry in rel_b), fillet_end + reach_b)
        holes_b_frame = [(rx + x_shift, ry + z_shift_b) for rx, ry in rel_b]
        upright_leg_mm = _ceil_mm(max(max(z for _, z in holes_b_frame) + margin_b, z_shift_b + reach_b))
        height_mm = upright_leg_mm
        sa["frame_holes"] = holes_a_frame
        sb["frame_holes"] = holes_b_frame
        sa["centroid"] = (x_shift, y_shift_a)  # on the base leg, in (x, y)
        sb["centroid"] = (x_shift, z_shift_b)  # on the upright leg, in (x, z)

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
                "screw": sa["screw"],
                "clearance_mm": d_a,
                "drawn_mm": sa["drawn_d"],
                "head_mm": head_a,
                "face": "base_leg",
                "plane": "XY",
                "axis": "Z",
                "positions_mm": [[round(x, 4), round(y, 4)] for x, y in holes_a_frame],
            },
            "side_b": {
                "screw": sb["screw"],
                "clearance_mm": d_b,
                "drawn_mm": sb["drawn_d"],
                "head_mm": head_b,
                "face": "upright_leg",
                "plane": "XZ",
                "axis": "Y",
                "positions_mm": [[round(x, 4), round(z, 4)] for x, z in holes_b_frame],
            },
        }

    checks: list[dict[str, Any]] = []
    geom_deps: list[str] = []
    for s in input_sides:
        geom_deps.append(f"{s['name']}.holes")
        if s["screw"] is not None:
            geom_deps.append(f"{s['name']}.screw")
    if form == "plate":
        if use_sides:
            for s in placed_sides:
                geom_deps.append(s["at_dep"])
        else:
            geom_deps.append("offset_mm")
    elif form == "angle":
        geom_deps.append("thickness_mm")
    geom_deps = list(dict.fromkeys(geom_deps))

    # 1. Hole edge distance (>= 2 x hole diameter; printed-part rule of thumb, not a rating).
    edge_records: list[tuple[float, float, str]] = []
    if form in ("plate", "spacer"):
        for s in placed_sides:
            if not s["frame_holes"]:
                continue
            assert s["d"] is not None
            req = MIN_EDGE_DIAMETERS * s["d"]
            for idx, (hx, hy) in enumerate(s["frame_holes"]):
                dist = min(width_mm / 2.0 - abs(hx), height_mm / 2.0 - abs(hy))
                edge_records.append((dist - req, dist, f"{s['name']}[{idx}] ({dist:.2f} mm vs {req:.2f} mm)"))
    else:
        sa, sb = placed_sides[0], placed_sides[1]
        assert sa["d"] is not None and sb["d"] is not None
        fillet_end = 2.0 * thickness_mm
        req_a = MIN_EDGE_DIAMETERS * sa["d"]
        for idx, (hx, hy) in enumerate(sa["frame_holes"]):
            dist = min(width_mm / 2.0 - abs(hx), base_leg_mm - hy, hy - fillet_end)
            edge_records.append((dist - req_a, dist, f"side_a[{idx}] ({dist:.2f} mm vs {req_a:.2f} mm)"))
        req_b = MIN_EDGE_DIAMETERS * sb["d"]
        for idx, (hx, hz) in enumerate(sb["frame_holes"]):
            dist = min(width_mm / 2.0 - abs(hx), upright_leg_mm - hz, hz - fillet_end)
            edge_records.append((dist - req_b, dist, f"side_b[{idx}] ({dist:.2f} mm vs {req_b:.2f} mm)"))
    if not edge_records:
        checks.append({
            "id": "hole_edge_distance",
            "status": "pass",
            "detail": "no screw holes on the plate (printed-part rule of thumb, not a rating)",
            "depends_on": list(geom_deps),
        })
    else:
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
    if form in ("plate", "spacer"):
        tagged: list[tuple[str, int, float, float, float]] = [
            (s["name"], i, x, y, s["d"])
            for s in placed_sides
            if s["d"] is not None
            for i, (x, y) in enumerate(s["frame_holes"])
        ]
        groups = [tagged]
    else:
        sa, sb = placed_sides[0], placed_sides[1]
        assert sa["d"] is not None and sb["d"] is not None
        groups = [
            [("side_a", i, x, y, sa["d"]) for i, (x, y) in enumerate(sa["frame_holes"])],
            [("side_b", i, x, z, sb["d"]) for i, (x, z) in enumerate(sb["frame_holes"])],
        ]
    for group in groups:
        for i in range(len(group)):
            s1, idx1, x1, y1, d1 = group[i]
            for j in range(i + 1, len(group)):
                s2, idx2, x2, y2, d2 = group[j]
                web = math.hypot(x2 - x1, y2 - y1) - 0.5 * (d1 + d2)
                req = MIN_WEB_DIAMETERS * max(d1, d2)
                web_records.append((web - req, web, req, f"{s1}[{idx1}]-{s2}[{idx2}]"))
    web_deps_base = [
        dep for s in input_sides
        for dep in (f"{s['name']}.holes", *([f"{s['name']}.screw"] if s["screw"] is not None else []))
    ]
    if form == "plate":
        web_deps = list(geom_deps)
    else:
        web_deps = list(dict.fromkeys(web_deps_base))
    if not web_records:
        empty_web_detail = (
            "single hole per leg; no inter-hole web on either leg"
            if form == "angle"
            else "fewer than two holes on the face; no inter-hole web"
        )
        checks.append({
            "id": "hole_web",
            "status": "pass",
            "detail": empty_web_detail,
            "depends_on": web_deps,
        })
    else:
        worst_web = min(web_records, key=lambda item: item[0])
        web_pass = worst_web[0] + TOL >= 0.0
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

    # 3. Cross-side pattern collision and screw-head keepout clearance (omitted on spacer: one shared pattern).
    if form == "plate":
        collision_deps = list(geom_deps) + [
            f"{s['name']}.keepout" for s in placed_sides if s["keepout"] is not None
        ]
        collision_issues: list[str] = []
        min_head_gap = float("inf")
        for i in range(len(placed_sides)):
            s1 = placed_sides[i]
            if not s1["frame_holes"]:
                continue
            assert s1["d"] is not None and s1["head"] is not None
            d1, head1 = s1["d"], s1["head"]
            for j in range(i + 1, len(placed_sides)):
                s2 = placed_sides[j]
                if not s2["frame_holes"]:
                    continue
                assert s2["d"] is not None and s2["head"] is not None
                d2, head2 = s2["d"], s2["head"]
                for i1, (x1, y1) in enumerate(s1["frame_holes"]):
                    for i2, (x2, y2) in enumerate(s2["frame_holes"]):
                        dist = math.hypot(x1 - x2, y1 - y2)
                        hole_gap = dist - 0.5 * (d1 + d2)
                        head_gap = dist - 0.5 * (head1 + head2)
                        min_head_gap = min(min_head_gap, head_gap)
                        if hole_gap + TOL < 0.0:
                            collision_issues.append(
                                f"{s1['name']}[{i1}] and {s2['name']}[{i2}] holes overlap "
                                f"(centre distance {dist:.2f} mm < {0.5 * (d1 + d2):.2f} mm)"
                            )
                        elif head_gap + TOL < 0.0:
                            collision_issues.append(
                                f"{s1['name']}[{i1}] and {s2['name']}[{i2}] screw heads collide "
                                f"(centre distance {dist:.2f} mm < {0.5 * (head1 + head2):.2f} mm)"
                            )

        min_keepout_gap = float("inf")
        for s_ko in placed_sides:
            if s_ko["keepout"] is None:
                continue
            kw, kh = s_ko["keepout"]
            kcx, kcy = s_ko["centroid"]
            for s_other in placed_sides:
                if s_other["name"] == s_ko["name"] or not s_other["frame_holes"]:
                    continue
                assert s_other["head"] is not None
                head_other = s_other["head"]
                for idx, (ox, oy) in enumerate(s_other["frame_holes"]):
                    gap = _circle_rect_clearance(ox, oy, head_other / 2.0, kcx, kcy, kw, kh)
                    min_keepout_gap = min(min_keepout_gap, gap)
                    if gap + TOL < 0.0:
                        collision_issues.append(
                            f"{s_other['name']}[{idx}] screw head ({head_other:g} mm dia) intrudes {-gap:.2f} mm "
                            f"into {s_ko['name']} keepout"
                        )

        if collision_issues:
            collision_detail = "; ".join(collision_issues[:3])
            if len(collision_issues) > 3:
                collision_detail += f" (+{len(collision_issues) - 3} more)"
            collision_status = "fail"
            # A screw head inside another part's body, or two holes cut into one another, is a real clash; two
            # heads closer than the 2x-nominal allowance is the rule of thumb.
            collision_hard = any("keepout" in issue or "holes overlap" in issue for issue in collision_issues)
        else:
            collision_hard = False
            keepout_note = (
                f", minimum screw-head keepout clearance {min_keepout_gap:.2f} mm"
                if math.isfinite(min_keepout_gap)
                else ", no keepout rectangles declared"
            )
            if math.isfinite(min_head_gap):
                pair_label = "side_a and side_b" if not use_sides else "all side patterns'"
                collision_detail = (
                    f"{pair_label} holes and screw heads clear each other "
                    f"(minimum head-to-head gap {min_head_gap:.2f} mm{keepout_note}; a head is taken as 2x nominal "
                    "across, with no washer or tool allowance)"
                )
            else:
                collision_detail = (
                    f"no cross-side hole pairs to collide ({keepout_note.lstrip(', ')}; a head is taken as 2x nominal "
                    "across, with no washer or tool allowance)"
                )
            collision_status = "pass"
        checks.append({
            "id": "pattern_collision",
            "status": collision_status,
            "detail": collision_detail,
            "depends_on": list(dict.fromkeys(collision_deps)),
            **({"hard_fail": True} if collision_hard else {}),
        })
    elif form == "angle":
        sa, sb = placed_sides[0], placed_sides[1]
        collision_deps = list(geom_deps)
        if sa["keepout"] is not None:
            collision_deps.append("side_a.keepout")
        if sb["keepout"] is not None:
            collision_deps.append("side_b.keepout")
        has_keepout = sa["keepout"] is not None or sb["keepout"] is not None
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
            "depends_on": list(dict.fromkeys(collision_deps)),
        })

    # 3b. Aperture rim: solid left around each round opening, on the face that carries it.
    apertures: list[dict[str, Any]] = []
    aperture_entries: list[tuple[dict[str, Any], tuple[float, float]]] = []
    rim_issues: list[str] = []
    min_rim = float("inf")
    rim_deps = list(geom_deps)
    holes_by_side = {
        s["name"]: [(s["name"], i, x, y, s["d"]) for i, (x, y) in enumerate(s["frame_holes"])]
        for s in placed_sides
        if s["d"] is not None
    }
    all_plate_holes = [h for side_holes in holes_by_side.values() for h in side_holes]
    for s in placed_sides:
        if s["aperture"] is None:
            continue
        side_name = s["name"]
        acx, acy = s["centroid"]
        radius = s["aperture"] / 2.0
        d_own = s["d"] if s["d"] is not None else collar_rim
        if f"{side_name}.aperture_mm" in inputs:
            rim_deps.append(f"{side_name}.aperture_mm")
        if form == "spacer" and spacer_side_b is not None and spacer_side_b["aperture"] is not None:
            rim_deps.append("side_b.aperture_mm")
        if form in ("plate", "spacer"):
            face = "spacer" if form == "spacer" else "plate"
            edge_name = "the spacer edge" if form == "spacer" else "the plate edge"
            edge = min(width_mm / 2.0 - abs(acx), height_mm / 2.0 - abs(acy)) - radius
            neighbours = all_plate_holes
        else:
            face, edge_name = ("base_leg", "the leg's edge or its corner fillet") if side_name == "side_a" else (
                "upright_leg", "the leg's edge or its corner fillet")
            leg = base_leg_mm if side_name == "side_a" else upright_leg_mm
            edge = min(width_mm / 2.0 - abs(acx), leg - acy, acy - 2.0 * thickness_mm) - radius
            neighbours = holes_by_side.get(side_name, [])
        apertures.append({"side": side_name, "face": face, "diameter_mm": s["aperture"],
                          "centre_mm": [round(acx, 4), round(acy, 4)]})
        aperture_entries.append((s, (acx, acy)))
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
    if form == "plate" and len(aperture_entries) >= 2:
        for i in range(len(aperture_entries)):
            s1, (ax, ay) = aperture_entries[i]
            for j in range(i + 1, len(aperture_entries)):
                s2, (bx, by) = aperture_entries[j]
                gap = math.hypot(ax - bx, ay - by) - (s1["aperture"] + s2["aperture"]) / 2.0
                min_rim = min(min_rim, gap)
                pair_ds = [d for d in (s1["d"], s2["d"]) if d is not None]
                d_req = max(pair_ds) if pair_ds else collar_rim
                if gap + TOL < MIN_RIM_DIAMETERS * d_req:
                    rim_issues.append(
                        f"{s1['name']} and {s2['name']} apertures leave {gap:.2f} mm between them "
                        f"(needs {MIN_RIM_DIAMETERS * d_req:.2f} mm)"
                    )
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

    # 3c. Collar wall thickness and screw-head clearance (plate only).
    collars: list[dict[str, Any]] = []
    if form == "plate":
        collar_wall_issues: list[str] = []
        collar_wall_deps: list[str] = []
        min_collar_wall_margin: tuple[float, float, float, str] | None = None
        collar_clear_issues: list[str] = []
        collar_clear_deps = list(geom_deps)
        min_collar_gap = float("inf")
        all_plate_heads = [
            (s["name"], i, x, y, s["head"])
            for s in placed_sides
            if s["head"] is not None
            for i, (x, y) in enumerate(s["frame_holes"])
        ]
        for s in placed_sides:
            col = s["collar"]
            if col is None:
                continue
            sname = s["name"]
            ccx, ccy = s["centroid"]
            collars.append({
                "side": sname,
                "outer_mm": col["outer_mm"],
                "taper_mm": col["taper_mm"],
                "length_mm": col["length_mm"],
                "wall_mm": col["wall_mm"],
                "centre_mm": [round(ccx, 4), round(ccy, 4)],
            })
            collar_wall_deps.extend([
                f"{sname}.aperture_mm",
                f"{sname}.collar.outer_mm",
                f"{sname}.collar.taper_mm",
                f"{sname}.collar.wall_mm",
            ])
            collar_clear_deps.append(f"{sname}.collar.outer_mm")

            thin_outer = min(col["outer_mm"], col["taper_mm"])
            assert s["aperture"] is not None
            thin_wall = (thin_outer - s["aperture"]) / 2.0
            req_wall = col["wall_mm"]
            margin = thin_wall - req_wall
            if min_collar_wall_margin is None or margin < min_collar_wall_margin[0]:
                min_collar_wall_margin = (margin, thin_wall, req_wall, sname)
            if margin + TOL < 0.0:
                collar_wall_issues.append(
                    f"{sname} collar wall at thin end is {thin_wall:.2f} mm "
                    f"(bore {s['aperture']:g} mm inside {thin_outer:g} mm outer diameter; needs >= {req_wall:g} mm)"
                )

            outer_r = col["outer_mm"] / 2.0
            for label, idx, hx, hy, head in all_plate_heads:
                gap = math.hypot(hx - ccx, hy - ccy) - outer_r - head / 2.0
                min_collar_gap = min(min_collar_gap, gap)
                if gap + TOL < 0.0:
                    collar_clear_issues.append(
                        f"{label}[{idx}] screw head ({head:g} mm dia) intrudes {-gap:.2f} mm into "
                        f"{sname} collar ({col['outer_mm']:g} mm outer dia)"
                    )

        if collars:
            assert min_collar_wall_margin is not None
            checks.append({
                "id": "collar_wall",
                "status": "fail" if collar_wall_issues else "pass",
                "detail": (
                    "; ".join(collar_wall_issues[:3])
                    + (f" (+{len(collar_wall_issues) - 3} more)" if len(collar_wall_issues) > 3 else "")
                    + " (rule of thumb, not a strength figure)"
                    if collar_wall_issues
                    else (
                        f"minimum collar wall at thin end {min_collar_wall_margin[1]:.2f} mm "
                        f"({min_collar_wall_margin[3]}) meets >= {min_collar_wall_margin[2]:g} mm "
                        "rule of thumb (not a strength figure)"
                    )
                ),
                "depends_on": list(dict.fromkeys(collar_wall_deps)),
            })
            if collar_clear_issues:
                clear_detail = (
                    "; ".join(collar_clear_issues[:3])
                    + (f" (+{len(collar_clear_issues) - 3} more)" if len(collar_clear_issues) > 3 else "")
                )
                clear_status = "fail"
            elif math.isfinite(min_collar_gap):
                clear_detail = (
                    f"every screw head clears every collar outer circle at the plate face "
                    f"(minimum gap {min_collar_gap:.2f} mm; a head is taken as 2x nominal across, "
                    "with no washer or tool allowance)"
                )
                clear_status = "pass"
            else:
                clear_detail = "no screw holes on the plate to clear the collar"
                clear_status = "pass"
            checks.append({
                "id": "collar_clearance",
                "status": clear_status,
                "detail": clear_detail,
                "depends_on": list(dict.fromkeys(collar_clear_deps)),
            })

    # 4. Print bed fit.
    bed_x, bed_y = bed_mm
    if form in ("plate", "spacer"):
        fits_bed = _fits_bed_2d(width_mm, height_mm, bed_x, bed_y)
        bed_detail = (
            f"{form} footprint {width_mm:.1f} x {height_mm:.1f} mm "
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
    bed_deps = [
        *geom_deps,
        "bed_mm",
        *[f"{a['side']}.aperture_mm" for a in apertures if f"{a['side']}.aperture_mm" in inputs],
        *[f"{c['side']}.collar.outer_mm" for c in collars],
    ]
    if form == "spacer" and spacer_side_b is not None and spacer_side_b["aperture"] is not None:
        bed_deps.append("side_b.aperture_mm")
    checks.append({
        "id": "bed_fit",
        "status": "pass" if fits_bed else "fail",
        "detail": bed_detail + ("" if fits_bed else "; it cannot be printed in one piece on this bed (split it, or use "
                                "a larger bed). The solid and the template are still written"),
        "depends_on": list(dict.fromkeys(bed_deps)),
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
    elif form == "spacer":
        checks.append({
            "id": "bending_stress",
            "status": "unknown",
            "detail": "a spacer is loaded in compression by its bolts and that is not evaluated here",
            "depends_on": ["load_n", "thickness_mm"],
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
        if form == "angle":
            sa, sb = placed_sides[0], placed_sides[1]
            assert sa["d"] is not None and sb["d"] is not None
            holes_a_mm = sa["d"] * len(sa["frame_holes"])
            holes_b_mm = sb["d"] * len(sb["frame_holes"])
            # A section across one leg can cut that leg's holes and aperture only.
            cut = {a["side"]: a["diameter_mm"] for a in apertures}
            root_b_mm = width_mm - max(holes_a_mm + cut.get("side_a", 0.0), holes_b_mm + cut.get("side_b", 0.0))
        else:
            if not use_sides:
                assert offset_mm is not None
                dx, dy = offset_mm
                if abs(dy) <= TOL < abs(dx):
                    root_b_mm = height_mm
                elif abs(dx) <= TOL < abs(dy):
                    root_b_mm = width_mm
                else:
                    root_b_mm = min(width_mm, height_mm)
            else:
                root_b_mm = min(width_mm, height_mm)
            total_holes_mm = sum((s["d"] or 0.0) * len(s["frame_holes"]) for s in placed_sides)
            root_b_mm -= total_holes_mm + sum(a["diameter_mm"] for a in apertures)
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

    # What cannot be made at all, as against what merely falls short of a rule of thumb. Builders do make parts that
    # break these rules of thumb and work (a replay on outside builds showed two), so falling short of one is a
    # judgement for the builder: the check reports "unknown" with the plastic that is left. Only geometry that leaves
    # no plastic, with holes as they will be drawn, is a failure that stops the solid being made.
    impossible, least_plastic = _impossible_geometry(form, outline_mm, holes_out, apertures, collars)
    possible_deps = list(dict.fromkeys([*geom_deps, "printed_hole_allowance_mm",
                                        *[f"{a['side']}.aperture_mm" for a in apertures],
                                        *[f"{c['side']}.collar.outer_mm" for c in collars],
                                        *(["outline_mm"] if "outline_mm" in inputs else [])]))
    checks.append({
        "id": "geometry_possible",
        "status": "fail" if impossible else "pass",
        "detail": ("; ".join(impossible[:4]) + (f" (+{len(impossible) - 4} more)" if len(impossible) > 4 else "")
                   if impossible else
                   "no hole or opening overlaps another or breaks out of its face"
                   + (f"; least plastic between any two of them or to an edge is {least_plastic:.2f} mm"
                      if math.isfinite(least_plastic) else "")),
        "depends_on": [dep for dep in possible_deps if dep in inputs],
        "least_plastic_mm": round(least_plastic, 3) if math.isfinite(least_plastic) else None,
    })
    if not impossible:
        for check in checks:
            if check["id"] in RULES_OF_THUMB and check["status"] == "fail" and not check.get("hard_fail"):
                check["status"], check["below_rule_of_thumb"] = "unknown", True
                check["detail"] = ("falls short of a rule of thumb, which is a judgement and not an impossibility "
                                   f"(parts are built with less): {check['detail']}")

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
        # Only a part too big for the bed is written in spite of a failing check: it can be split.
        "buildable": not impossible and not any(c["status"] == "fail" and c["id"] != "bed_fit" for c in checks),
        "inputs": inputs,
        "assumed_inputs": assumed_inputs,
        "outline_mm": outline_mm,
        "holes": holes_out,
        "apertures": apertures,
        "collars": collars,
        "checks": checks,
        "verdict": verdict,
        "not_checked": list(NOT_CHECKED),
        "sources": dict(SOURCES),
    }


def template_svg(design_result: dict[str, Any]) -> str:
    """Render a 1:1 millimetre SVG paper template: print it on paper, lay it on the parts and check every hole before printing plastic."""
    if not isinstance(design_result, dict):
        raise ValueError("design_result must be a dict")
    form = design_result.get("form")
    if form not in FORMS:
        raise ValueError(f"unsupported bracket form: {form!r}")

    outline = design_result["outline_mm"]
    holes = design_result["holes"]
    apertures = design_result.get("apertures") or []
    collars = design_result.get("collars") or []
    t = float(outline["thickness_mm"])

    margin = 12.0
    top_header = 14.0
    scale_bar_text = "this bar must measure 100.0 mm: if it does not, the printer scaled the page"
    parts: list[str] = []

    def _draw_hole(cx: float, cy: float, r: float, side_name: str) -> None:
        cross = max(1.5, r * 0.6)
        parts.append(
            f'  <circle cx="{cx:.4f}" cy="{cy:.4f}" r="{r:.4f}" fill="none" stroke="#000" '
            f'stroke-width="0.25" data-kind="hole" data-side="{_xml_escape(side_name)}" />'
        )
        parts.append(
            f'  <line x1="{cx - cross:.4f}" y1="{cy:.4f}" x2="{cx + cross:.4f}" y2="{cy:.4f}" '
            'stroke="#000" stroke-width="0.15" />'
        )
        parts.append(
            f'  <line x1="{cx:.4f}" y1="{cy - cross:.4f}" x2="{cx:.4f}" y2="{cy + cross:.4f}" '
            'stroke="#000" stroke-width="0.15" />'
        )

    if form in ("plate", "spacer"):
        w = float(outline["width_mm"])
        h = float(outline["height_mm"])
        title = f"{form} {w:.1f} x {h:.1f} x {t:g} mm (1:1 paper template)"

        # Compute the two longest centre-to-centre distances between holes of different sides
        # (or within the one side for a spacer, or when only one side carries holes).
        hole_points: list[tuple[str, int, float, float]] = [
            (sname, idx, float(hx), float(hy))
            for sname, side in holes.items()
            for idx, (hx, hy) in enumerate(side.get("positions_mm") or [])
        ]
        sides_with_holes = {p[0] for p in hole_points}
        cross_only = form == "plate" and len(sides_with_holes) >= 2
        dist_pairs: list[tuple[float, tuple[str, int, float, float], tuple[str, int, float, float]]] = []
        for i in range(len(hole_points)):
            p1 = hole_points[i]
            for j in range(i + 1, len(hole_points)):
                p2 = hole_points[j]
                if cross_only and p1[0] == p2[0]:
                    continue
                dist_pairs.append((math.hypot(p2[2] - p1[2], p2[3] - p1[3]), p1, p2))
        dist_pairs.sort(key=lambda item: item[0], reverse=True)
        top_dists = dist_pairs[:2]

        dim_block_h = 5.0 * len(top_dists) + (4.0 if top_dists else 0.0)
        bottom_footer = 18.0 + dim_block_h
        content_w = max(w, 120.0)
        svg_w = round(content_w + 2.0 * margin, 2)
        svg_h = round(top_header + h + bottom_footer + margin, 2)
        ox = margin + (content_w - w) / 2.0
        oy = top_header

        def _sx(x: float) -> float:
            return ox + w / 2.0 + x

        def _sy(y: float) -> float:
            return oy + h / 2.0 - y

        parts.append(
            f'  <rect x="{ox:.4f}" y="{oy:.4f}" width="{w:.4f}" height="{h:.4f}" '
            'fill="none" stroke="#000" stroke-width="0.4" data-kind="outline" />'
        )
        for dist, p1, p2 in top_dists:
            parts.append(
                f'  <line x1="{_sx(p1[2]):.4f}" y1="{_sy(p1[3]):.4f}" '
                f'x2="{_sx(p2[2]):.4f}" y2="{_sy(p2[3]):.4f}" '
                'stroke="#777" stroke-width="0.15" stroke-dasharray="1.5,1.5" />'
            )
        for aperture in apertures:
            acx, acy = (float(v) for v in aperture["centre_mm"])
            r_ap = float(aperture["diameter_mm"]) / 2.0
            parts.append(
                f'  <circle cx="{_sx(acx):.4f}" cy="{_sy(acy):.4f}" r="{r_ap:.4f}" '
                'fill="none" stroke="#000" stroke-width="0.3" stroke-dasharray="2,1" '
                f'data-kind="aperture" data-side="{_xml_escape(str(aperture["side"]))}" />'
            )
        for collar in collars:
            ccx, ccy = (float(v) for v in collar["centre_mm"])
            r_col = float(collar["outer_mm"]) / 2.0
            parts.append(
                f'  <circle cx="{_sx(ccx):.4f}" cy="{_sy(ccy):.4f}" r="{r_col:.4f}" '
                'fill="none" stroke="#000" stroke-width="0.35" stroke-dasharray="4,1.5" '
                f'data-kind="collar" data-side="{_xml_escape(str(collar["side"]))}" />'
            )
        for sname, side in holes.items():
            pts = side.get("positions_mm") or []
            if not pts:
                continue
            r_hole = float(side.get("drawn_mm", side["clearance_mm"])) / 2.0
            for hx, hy in pts:
                _draw_hole(_sx(float(hx)), _sy(float(hy)), r_hole, sname)

        # Label each side near its pattern centroid (staggering vertically if two sides share a centroid).
        ap_centre = {str(a["side"]): (float(a["centre_mm"][0]), float(a["centre_mm"][1])) for a in apertures}
        col_centre = {str(c["side"]): (float(c["centre_mm"][0]), float(c["centre_mm"][1])) for c in collars}
        placed_labels: list[tuple[float, float]] = []
        for sname, side in holes.items():
            pts = side.get("positions_mm") or []
            if pts:
                lx = sum(float(p[0]) for p in pts) / len(pts)
                ly = sum(float(p[1]) for p in pts) / len(pts)
            elif sname in col_centre:
                lx, ly = col_centre[sname]
            elif sname in ap_centre:
                lx, ly = ap_centre[sname]
            else:
                lx, ly = 0.0, 0.0
            sx_l, sy_l = _sx(lx), _sy(ly)
            while any(math.hypot(sx_l - px, sy_l - py) < 4.0 for px, py in placed_labels):
                sy_l += 4.5
            placed_labels.append((sx_l, sy_l))
            parts.append(
                f'  <text x="{sx_l:.4f}" y="{sy_l:.4f}" font-family="sans-serif" font-size="3.5" '
                f'text-anchor="middle" fill="#000">{_xml_escape(sname)}</text>'
            )

        dim_y = oy + h + 6.0
        for dist, p1, p2 in top_dists:
            dim_text = f"centre-to-centre {p1[0]}[{p1[1]}] to {p2[0]}[{p2[1]}]: {dist:.2f} mm"
            parts.append(
                f'  <text x="{margin:.4f}" y="{dim_y:.4f}" font-family="sans-serif" font-size="3.2" '
                f'fill="#000">{_xml_escape(dim_text)}</text>'
            )
            dim_y += 5.0
    else:
        w = float(outline["width_mm"])
        base_leg = float(outline["base_leg_mm"])
        upright_leg = float(outline["upright_leg_mm"])
        title = f"angle {w:.1f} x {base_leg:.1f} x {upright_leg:.1f} x {t:g} mm (1:1 paper template)"
        leg_gap = 12.0
        max_leg = max(base_leg, upright_leg)
        face_header = 6.0
        bottom_footer = 18.0
        content_w = max(2.0 * w + leg_gap, 120.0)
        svg_w = round(content_w + 2.0 * margin, 2)
        svg_h = round(top_header + face_header + max_leg + bottom_footer + margin, 2)
        ox_a = margin + (content_w - (2.0 * w + leg_gap)) / 2.0
        ox_b = ox_a + w + leg_gap
        oy_base_bottom = top_header + face_header + max_leg
        fillet_end = 2.0 * t

        leg_specs = (
            ("side_a", "base_leg", ox_a, base_leg),
            ("side_b", "upright_leg", ox_b, upright_leg),
        )
        for sname, face_label, ox_leg, leg_len in leg_specs:
            oy_leg = oy_base_bottom - leg_len
            parts.append(
                f'  <rect x="{ox_leg:.4f}" y="{oy_leg:.4f}" width="{w:.4f}" height="{leg_len:.4f}" '
                f'fill="none" stroke="#000" stroke-width="0.4" data-kind="outline" data-side="{sname}" />'
            )
            fillet_y = oy_base_bottom - fillet_end
            parts.append(
                f'  <line x1="{ox_leg:.4f}" y1="{fillet_y:.4f}" x2="{ox_leg + w:.4f}" y2="{fillet_y:.4f}" '
                'stroke="#777" stroke-width="0.2" stroke-dasharray="2,1" />'
            )
            parts.append(
                f'  <text x="{ox_leg + w / 2.0:.4f}" y="{oy_leg - 2.0:.4f}" font-family="sans-serif" '
                f'font-size="3.5" text-anchor="middle" fill="#000">{sname} ({face_label})</text>'
            )
            side = holes[sname]
            r_hole = float(side.get("drawn_mm", side["clearance_mm"])) / 2.0
            for hx, hy in side.get("positions_mm") or []:
                _draw_hole(ox_leg + w / 2.0 + float(hx), oy_base_bottom - float(hy), r_hole, sname)
            for aperture in apertures:
                if aperture["side"] != sname:
                    continue
                acx, acy = (float(v) for v in aperture["centre_mm"])
                r_ap = float(aperture["diameter_mm"]) / 2.0
                parts.append(
                    f'  <circle cx="{ox_leg + w / 2.0 + acx:.4f}" cy="{oy_base_bottom - acy:.4f}" '
                    f'r="{r_ap:.4f}" fill="none" stroke="#000" stroke-width="0.3" stroke-dasharray="2,1" '
                    f'data-kind="aperture" data-side="{sname}" />'
                )

    # Title at top and 100 mm verification scale bar at bottom.
    header = [
        '<?xml version="1.0" encoding="UTF-8"?>',
        (
            f'<svg xmlns="http://www.w3.org/2000/svg" width="{svg_w:.2f}mm" height="{svg_h:.2f}mm" '
            f'viewBox="0 0 {svg_w:.2f} {svg_h:.2f}">'
        ),
        (
            f'  <text x="{margin:.4f}" y="8.0000" font-family="sans-serif" font-size="4.0" '
            f'fill="#000">{_xml_escape(title)}</text>'
        ),
    ]
    bar_x = margin
    bar_y = svg_h - margin - 5.0
    footer = [
        f'  <line x1="{bar_x:.4f}" y1="{bar_y:.4f}" x2="{bar_x + 100.0:.4f}" y2="{bar_y:.4f}" '
        'stroke="#000" stroke-width="0.4" data-kind="scale_bar" />',
        f'  <line x1="{bar_x:.4f}" y1="{bar_y - 2.0:.4f}" x2="{bar_x:.4f}" y2="{bar_y + 2.0:.4f}" '
        'stroke="#000" stroke-width="0.4" />',
        f'  <line x1="{bar_x + 50.0:.4f}" y1="{bar_y - 1.2:.4f}" x2="{bar_x + 50.0:.4f}" y2="{bar_y + 1.2:.4f}" '
        'stroke="#000" stroke-width="0.25" />',
        f'  <line x1="{bar_x + 100.0:.4f}" y1="{bar_y - 2.0:.4f}" x2="{bar_x + 100.0:.4f}" y2="{bar_y + 2.0:.4f}" '
        'stroke="#000" stroke-width="0.4" />',
        (
            f'  <text x="{bar_x:.4f}" y="{bar_y + 5.5:.4f}" font-family="sans-serif" font-size="3.0" '
            f'fill="#000">{_xml_escape(scale_bar_text)}</text>'
        ),
        "</svg>",
    ]
    return "\n".join(header + parts + footer) + "\n"


def build(design_result: dict[str, Any], out_dir: str | Path) -> dict[str, Any]:
    """Generate STEP and STL solids for a non-failing bracket design using CadQuery."""
    if not isinstance(design_result, dict):
        raise ValueError("design_result must be a dict")
    if not design_result.get("buildable", design_result.get("verdict") != "fail"):
        failed = [c["id"] for c in design_result.get("checks", []) if c.get("status") == "fail"]
        raise ValueError(f"refusing to build failed bracket design (failed checks: {', '.join(failed) or 'unknown'})")
    form = design_result.get("form")
    if form not in FORMS:
        raise ValueError(f"unsupported bracket form: {form!r}")

    import cadquery as cq  # noqa: PLC0415

    outline = design_result["outline_mm"]
    t = float(outline["thickness_mm"])
    holes = design_result["holes"]

    if form in ("plate", "spacer"):
        w = float(outline["width_mm"])
        h = float(outline["height_mm"])
        body = cq.Workplane("XY").box(w, h, t).translate((0.0, 0.0, t / 2.0))
        for side in holes.values():
            pts = side.get("positions_mm") or []
            if not pts:
                continue
            r = float(side.get("drawn_mm", side["clearance_mm"])) / 2.0
            for hx, hy in pts:
                cutter = (
                    cq.Workplane("XY")
                    .circle(r)
                    .extrude(t / 2.0 + 1.0, both=True)
                    .translate((float(hx), float(hy), t / 2.0))
                )
                body = body.cut(cutter)
        apertures = design_result.get("apertures") or []
        aperture_by_side = {str(a["side"]): float(a["diameter_mm"]) for a in apertures}
        collar_len_by_side: dict[str, float] = {}
        for collar in design_result.get("collars") or []:
            sname = str(collar["side"])
            r_base = float(collar["outer_mm"]) / 2.0
            r_top = float(collar["taper_mm"]) / 2.0
            length = float(collar["length_mm"])
            ccx, ccy = (float(v) for v in collar["centre_mm"])
            r_bore = aperture_by_side[sname] / 2.0
            r_in = r_bore * 0.5
            z0 = t * 0.5
            z1 = t + length
            profile = cq.Workplane("YZ").moveTo(r_in, z0).lineTo(r_base, z0)
            if abs(r_base - r_top) > TOL:
                profile = profile.lineTo(r_base, t).lineTo(r_top, z1)
            else:
                profile = profile.lineTo(r_base, z1)
            boss = (
                profile.lineTo(r_in, z1)
                .close()
                .revolve(360.0, (0.0, 0.0), (0.0, 1.0))
                .translate((ccx, ccy, 0.0))
            )
            body = body.union(boss)
            collar_len_by_side[sname] = length
        for aperture in apertures:
            acx, acy = (float(v) for v in aperture["centre_mm"])
            z_max = t + collar_len_by_side.get(str(aperture["side"]), 0.0)
            cutter = (
                cq.Workplane("XY")
                .circle(float(aperture["diameter_mm"]) / 2.0)
                .extrude(z_max / 2.0 + 1.0, both=True)
                .translate((acx, acy, z_max / 2.0))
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
        ra = float(side_a.get("drawn_mm", side_a["clearance_mm"])) / 2.0
        for hx, hy in side_a["positions_mm"]:
            cutter = (
                cq.Workplane("XY")
                .circle(ra)
                .extrude(t / 2.0 + 1.0, both=True)
                .translate((float(hx), float(hy), t / 2.0))
            )
            body = body.cut(cutter)
        side_b = holes["side_b"]
        rb = float(side_b.get("drawn_mm", side_b["clearance_mm"])) / 2.0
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
    for stale in ("bracket.step", "bracket.stl", "template.svg"):
        (args.out / stale).unlink(missing_ok=True)
    if result["buildable"]:
        (args.out / "template.svg").write_text(template_svg(result), encoding="utf-8")
        result["files"].append("template.svg")
    if not result["buildable"]:
        cad_note = "CAD refused (the geometry cannot be made)"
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
