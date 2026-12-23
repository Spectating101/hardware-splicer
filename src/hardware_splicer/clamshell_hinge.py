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

A hinge with two axes (the foldable phones' kind: each half turns on its own rod, links join the rods) cannot be written
as one axis. Give it as ``"kind": "two_axis"``; see ``check_two_axis``.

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


def _polygon(outline: Any, what: str):
    from shapely.geometry import Polygon

    try:
        poly = Polygon([(float(x), float(y)) for x, y in outline])
    except (TypeError, ValueError) as exc:
        raise HingeSpecError(f"{what}: a list of [x, y] points, at least three") from exc
    if not poly.is_valid or poly.area <= 0:
        raise HingeSpecError(f"{what}: not a simple polygon")
    return poly


def check_two_axis(spec: dict[str, Any]) -> dict[str, Any]:
    """Sweep a two-axis fold through its cross-sections.

    Millimetres, drawn open and flat: ``x`` across the fold, ``y`` up out of the screens, the left half at the smaller
    ``x``. ``axes`` is ``{"left": [x, y], "right": [x, y]}``, ``rod_d_mm`` the rods' diameter and ``open_deg`` the swing (0 is
    shut, 180 flat). ``sections`` holds one cut for each different place along the hinge: ``{"name", "left": outline,
    "right": outline, "link"?: outline}``, each half's outline with its device in it.

    The right half stays put. A link turns on the right rod and the left half on the link, each by up to a quarter turn.
    Nothing but a gear makes the two turn together, so every opening angle is tried with the turn shared evenly, all of it
    on the right rod first, and all of it on the left rod first. In every section the halves must stay clear of each other and
    of the link, and the rods must really be held: material round both in some section of the halves, and in a link.
    """
    try:
        from shapely import affinity
        from shapely.geometry import Point
    except ImportError as exc:
        raise HingeSpecError("shapely is required for clamshell hinge polygon checks (install the keyboard-splice extra)") from exc
    try:
        axes = {k: (float(spec["axes"][k][0]), float(spec["axes"][k][1])) for k in ("left", "right")}
        rod = float(spec["rod_d_mm"]) / 2
        lo, hi = (float(v) for v in spec.get("open_deg", [0, 180]))
        step, tol = float(spec.get("step_deg", 2.0)), float(spec.get("overlap_tolerance_mm2", 0.05))
        rows = list(spec["sections"])
        sections = [{"name": str(r.get("name") or f"section {i + 1}"),
                     **{k: _polygon(r[k], f"sections[{i}].{k}") for k in ("left", "right", "link") if k in ("left", "right") or r.get(k)}}
                    for i, r in enumerate(rows)]
    except (KeyError, IndexError, TypeError, AttributeError) as exc:
        raise HingeSpecError(f"a two_axis hinge needs axes.left, axes.right, rod_d_mm, open_deg and sections with left and right outlines: {exc!r}") from exc
    if not (0 <= lo < hi <= 180 and step > 0 and rod > 0 and axes["left"][0] < axes["right"][0] and sections):
        raise HingeSpecError("a two_axis hinge needs open_deg within 0 to 180, a rod, the left axis left of the right one, and at least one section")
    problems: list[str] = []
    walls: dict[str, float] = {}
    for who, side in (("left", "left"), ("right", "right"), ("link", "left"), ("link", "right")):
        held = [s[who].exterior.distance(Point(axes[side])) - rod for s in sections if who in s and s[who].contains(Point(axes[side]))]
        if not held or max(held) <= 0:
            problems.append(f"nothing in the {who + ' half' if who != 'link' else 'links'} goes round the {side} rod: give the section where it is held")
        else:
            walls[who] = round(min(walls.get(who, math.inf), max(held)), 2)
    count = max(1, math.ceil((hi - lo) / step))
    worst: dict[str, Any] = {"mm2": 0.0}
    gap, gap_at, table = math.inf, None, []
    for i in range(count + 1):
        opened = lo + (hi - lo) * i / count
        fold = 180.0 - opened
        most, least = 0.0, math.inf
        for way, on_right in (("shared evenly", fold / 2), ("the right rod first", min(fold, 90.0)), ("the left rod first", max(fold - 90.0, 0.0))):
            moved = affinity.rotate(Point(axes["left"]), -on_right, origin=axes["right"])
            dx, dy = moved.x - axes["left"][0], moved.y - axes["left"][1]
            for s in sections:
                left = affinity.translate(affinity.rotate(s["left"], -fold, origin=axes["left"]), dx, dy)
                pairs = [("the halves", left, s["right"])]
                if "link" in s:
                    bar = affinity.rotate(s["link"], -on_right, origin=axes["right"])
                    pairs += [("a link and the left half", bar, left), ("a link and the right half", bar, s["right"])]
                for what, a, b in pairs:
                    over = a.intersection(b).area
                    most = max(most, over)
                    if over > worst["mm2"]:
                        worst = {"mm2": over, "deg": opened, "what": what, "section": s["name"], "way": way}
                    if what == "the halves":
                        least = min(least, a.distance(b))
        if least < gap:
            gap, gap_at = least, opened
        table.append({"deg": round(opened, 2), "overlap_mm2": round(most, 3), "gap_mm": round(least, 3)})
    if worst["mm2"] > tol:
        problems.append(f"{worst['what']} overlap by {worst['mm2']:.2f} mm2 at {worst['deg']:g} deg ({worst['section']}, turning on {worst['way']}): it cannot fold through"
                        .replace("turning on shared evenly", "the turn shared evenly"))
    marks = {round(lo + (hi - lo) * k / 6, 2) for k in range(7)}
    return {"schema": SCHEMA, "kind": "two_axis", "angles_deg": [lo, hi], "max_overlap_mm2": round(worst["mm2"], 3), "max_overlap_at_deg": worst.get("deg"),
            "min_gap_when_open_mm": round(gap, 3), "min_gap_at_deg": gap_at, "sections": [s["name"] for s in sections], "wall_round_rod_mm": walls,
            "at_angles": [r for r in table if r["deg"] in marks], "problems": problems, "ok": not problems,
            "authority": ("Geometry under the outlines given: it does not show that the hinge stays at an angle, or that it was made. "
                          "Compare the outlines with the CAD, and check the solids with step_fit.")}


def _clear_axis(lower: Any, upper: Any, axis: tuple[float, float], lo: float, hi: float, tol: float) -> tuple[float, float] | None:
    """The point nearest both halves about which the lid swings clear, or None. A hint for the designer, not a verdict: the
    hinge in the model has to go there too, and the check is run again on what comes back."""
    from shapely import affinity
    from shapely.geometry import Point

    x0, y0, x1, y1 = lower.union(upper).bounds
    out = 4.0
    xs = sorted({x0 - out, x0, x1, x1 + out, *(x0 + (x1 - x0) * i / 24 for i in range(25))})
    ys = sorted({y0 - out, y1 + out, lower.bounds[3], upper.bounds[1], (lower.bounds[3] + upper.bounds[1]) / 2, *(y0 + (y1 - y0) * i / 12 for i in range(13))})
    near = sorted(((max(lower.distance(Point(x, y)), upper.distance(Point(x, y))), math.dist((x, y), axis), x, y) for x in xs for y in ys))
    coarse = [lo + (hi - lo) * i / 10 for i in range(11)]
    fine = [lo + (hi - lo) * i / 160 for i in range(161)]
    for _, _, x, y in near:
        if all(lower.intersection(affinity.rotate(upper, -th, origin=(x, y))).area <= tol for th in coarse) and \
                all(lower.intersection(affinity.rotate(upper, -th, origin=(x, y))).area <= tol for th in fine):
            return round(x, 2), round(y, 2)
    return None


def check(spec: dict[str, Any]) -> dict[str, Any]:
    if spec.get("kind") == "two_axis":
        return check_two_axis(spec)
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
                        f"through; move the axis or round the hinge edges. In this side view the lid turns clockwise as it opens, so its "
                        f"free end is to the left of the axis and the axis is at the right-hand end")
        there = _clear_axis(lower, upper0, axis, lo, hi, tol)
        problems[-1] += (f". With these outlines the axis [{there[0]:g}, {there[1]:g}] swings clear (yours is [{axis[0]:g}, {axis[1]:g}]): put the "
                         "hinge there in the model as well" if there else
                         ". No axis near these outlines swings clear: they are not a side view of two closed halves, or the halves need a gap or rounded edges at the hinge")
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
