"""Clamshell hinge check: the two halves through the whole swing, and a flat cable that crosses the hinge.

A clamshell (a 3DS, a flip phone, a laptop) is judged here in its cross-section, the plane at right angles to the hinge
axis, closed position, millimetres: ``x`` from the front edge to the back, ``y`` up. The lower half stays put; the upper
half turns about the axis by the opening angle, its front edge lifting up and over towards the back (clockwise in this
frame).

The cable model is the one most clamshells use: the flex leaves the lower half at a fixed point, is guided around a
barrel of radius ``barrel_radius_mm`` centred on the hinge axis, and enters the upper half at a point fixed in the lid.
Its path at each angle is the tangent from the lower anchor to the barrel, the arc around the barrel (going
counter-clockwise from the lower side to the upper side, which is round the back of a barrel at the back edge, or
clockwise with ``"wrap": "cw"``) and the tangent to the upper
anchor. A cable of fixed length is tight where the path is longer than the cable, and stores the rest as a rolling loop
in a slot of the lower half (the loop runs at a bend radius of half the slot gap and moves half as far as the slack
changes).

Checks, each reported with the angle where it is worst:

* the halves never overlap (``max_overlap_mm2``) between the closed and the fully open angle;
* the cable is never shorter than its path (``tight``);
* the barrel and the rolling loop bend no tighter than the cable allows (``min_bend_radius_mm``, a figure the caller
  gives with its source: a flex maker's dynamic bend radius, or IPC-2223's guidance as the maker states it);
* the slot is long enough for the loop's travel.

It reports what the geometry implies under the numbers given. It does not show the hinge holds the lid, or that the
cable survives its cycles: that is the flex maker's rating.
"""
from __future__ import annotations

import json
import math
import sys
from typing import Any

SCHEMA = "hardware_splicer.clamshell_hinge.v1"


class HingeSpecError(ValueError):
    pass


def _rot(p: tuple[float, float], o: tuple[float, float], deg: float) -> tuple[float, float]:
    a = math.radians(deg)
    dx, dy = p[0] - o[0], p[1] - o[1]
    return (o[0] + dx * math.cos(a) - dy * math.sin(a), o[1] + dx * math.sin(a) + dy * math.cos(a))


def _tangent_angle(p, o, r: float, arriving: bool, ccw: bool) -> float:
    """Angle on the circle where the straight cable from/to ``p`` meets it, for a cable wrapping ccw (or cw)."""
    dx, dy = p[0] - o[0], p[1] - o[1]
    d = math.hypot(dx, dy)
    if d <= r:
        raise HingeSpecError(f"cable anchor {p} is inside the barrel (distance {d:.2f} mm, radius {r:g} mm)")
    phi, beta = math.atan2(dy, dx), math.acos(r / d)
    for a in (phi + beta, phi - beta):
        t = (o[0] + r * math.cos(a), o[1] + r * math.sin(a))
        tang = (-math.sin(a), math.cos(a)) if ccw else (math.sin(a), -math.cos(a))
        seg = (t[0] - p[0], t[1] - p[1]) if arriving else (p[0] - t[0], p[1] - t[1])
        if seg[0] * tang[0] + seg[1] * tang[1] > 0:
            return a
    raise HingeSpecError("no tangent found")  # unreachable for d > r


def cable_path_mm(lower: tuple, upper: tuple, axis: tuple, r: float, ccw: bool = True) -> tuple[float, float]:
    """Length of the guided cable path and the arc it wraps on the barrel (degrees)."""
    a1 = _tangent_angle(lower, axis, r, arriving=True, ccw=ccw)
    a2 = _tangent_angle(upper, axis, r, arriving=False, ccw=ccw)
    arc = (a2 - a1) % (2 * math.pi) if ccw else (a1 - a2) % (2 * math.pi)
    t1 = (axis[0] + r * math.cos(a1), axis[1] + r * math.sin(a1))
    t2 = (axis[0] + r * math.cos(a2), axis[1] + r * math.sin(a2))
    return (math.dist(lower, t1) + r * arc + math.dist(t2, upper)), math.degrees(arc)


def check(spec: dict[str, Any]) -> dict[str, Any]:
    try:
        from shapely import affinity
        from shapely.geometry import Polygon
    except ImportError as exc:
        raise HingeSpecError("shapely is required for clamshell hinge polygon checks (install the keyboard-splice extra)") from exc
    try:
        lower = Polygon(spec["lower"]["outline"])
        upper0 = Polygon(spec["upper"]["outline"])
        axis = tuple(float(v) for v in spec["axis"])
        lo, hi = (float(v) for v in spec.get("open_deg", [0, 160]))
    except (KeyError, TypeError, ValueError) as exc:
        raise HingeSpecError(f"need lower.outline, upper.outline, axis and open_deg: {exc}") from exc
    if not lower.is_valid or not upper0.is_valid:
        raise HingeSpecError("an outline is not a simple polygon")
    step = float(spec.get("step_deg", 1.0))
    tol = float(spec.get("overlap_tolerance_mm2", 0.05))
    angles = [lo + i * step for i in range(int(round((hi - lo) / step)) + 1)]
    problems: list[str] = []
    rows = []
    worst_overlap, worst_overlap_at = 0.0, None
    min_gap, min_gap_at = math.inf, None
    for th in angles:
        up = affinity.rotate(upper0, -th, origin=axis)
        ov = lower.intersection(up).area
        gap = lower.distance(up)
        if ov > worst_overlap:
            worst_overlap, worst_overlap_at = ov, th
        if th > lo and gap < min_gap:
            min_gap, min_gap_at = gap, th
        rows.append({"deg": th, "overlap_mm2": round(ov, 3), "gap_mm": round(gap, 3)})
    if worst_overlap > tol:
        problems.append(f"the halves overlap by {worst_overlap:.2f} mm2 at {worst_overlap_at:g} deg: the lid cannot swing "
                        f"through; move the axis or round the hinge edges")
    report: dict[str, Any] = {"schema": SCHEMA, "angles_deg": [lo, hi], "max_overlap_mm2": round(worst_overlap, 3),
                              "max_overlap_at_deg": worst_overlap_at,
                              "min_gap_when_open_mm": None if min_gap is math.inf else round(min_gap, 3),
                              "min_gap_at_deg": min_gap_at}
    cab = spec.get("cable")
    if cab:
        try:
            la = tuple(float(v) for v in cab["lower_anchor"])
            ua0 = tuple(float(v) for v in cab["upper_anchor"])
            r = float(cab["barrel_radius_mm"])
            length = float(cab["length_mm"])
            rmin = float(cab["min_bend_radius_mm"])
        except (KeyError, TypeError, ValueError) as exc:
            raise HingeSpecError(f"cable needs lower_anchor, upper_anchor, barrel_radius_mm, length_mm, "
                                 f"min_bend_radius_mm: {exc}") from exc
        ccw = cab.get("wrap", "ccw") != "cw"
        paths = []
        for row in rows:
            ua = _rot(ua0, axis, -row["deg"])
            pl, arc = cable_path_mm(la, ua, axis, r, ccw)
            row["cable_path_mm"], row["wrap_deg"] = round(pl, 2), round(arc, 1)
            paths.append(pl)
        pmax, pmin = max(paths), min(paths)
        cr = {"length_mm": length, "path_min_mm": round(pmin, 2), "path_max_mm": round(pmax, 2),
              "path_max_at_deg": rows[paths.index(pmax)]["deg"], "slack_range_mm": round(pmax - pmin, 2),
              "min_bend_radius_mm": rmin, "bend_radius_source": cab.get("bend_radius_source", "not given")}
        if cab.get("bend_radius_source") is None:
            problems.append("cable: give bend_radius_source for min_bend_radius_mm (the flex maker's dynamic rating)")
        if pmax > length:
            problems.append(f"cable: the path needs {pmax:.1f} mm at {cr['path_max_at_deg']:g} deg but the cable is "
                            f"{length:g} mm: it is pulled tight before the lid is fully open")
        if r < rmin:
            problems.append(f"cable: the barrel bends it at {r:g} mm radius, tighter than its {rmin:g} mm")
        gap = cab.get("loop_gap_mm")
        if gap is not None:
            gap = float(gap)
            cr["loop_bend_radius_mm"] = gap / 2
            travel = (length - pmin) / 2 - (length - pmax) / 2
            need = travel + gap  # travel of the loop's bend plus its own half-round at each end
            cr["loop_travel_mm"], cr["slot_needed_mm"] = round(travel, 2), round(need, 2)
            if gap / 2 < rmin:
                problems.append(f"cable: the rolling loop bends at {gap / 2:g} mm (half the {gap:g} mm slot), tighter "
                                f"than its {rmin:g} mm")
            slot = cab.get("loop_slot_mm")
            if slot is not None and float(slot) < need:
                problems.append(f"cable: the loop travels {travel:.1f} mm and needs a {need:.1f} mm slot; the slot is "
                                f"{float(slot):g} mm")
        elif length - pmin > 0.5:
            problems.append(f"cable: up to {length - pmin:.1f} mm of slack and no loop_gap_mm/loop_slot_mm: say where "
                            f"the slack goes or it buckles")
        report["cable"] = cr
    report["at_angles"] = [r_ for r_ in rows if r_["deg"] in (lo, hi) or int(r_["deg"]) % 30 == 0]
    report["problems"] = problems
    report["ok"] = not problems
    report["authority"] = ("Geometry under the numbers given: it does not show the hinge holds the lid or that the "
                           "cable survives its cycles.")
    return report


def main(argv: list[str] | None = None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    if len(argv) != 1:
        print("usage: python -m hardware_splicer.clamshell_hinge SPEC.json", file=sys.stderr)
        return 2
    with open(argv[0], encoding="utf-8") as fh:
        spec = json.load(fh)
    try:
        rep = check(spec)
    except HingeSpecError as exc:
        print(json.dumps({"schema": SCHEMA, "ok": False, "problems": [str(exc)]}, indent=1))
        return 1
    print(json.dumps(rep, indent=1))
    return 0 if rep["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
