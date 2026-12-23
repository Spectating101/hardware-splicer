"""Two phones joined into one folding machine, Nintendo DS style: two rigid screens on an ordinary friction hinge, nothing printed.

    python -m hardware_splicer.fold_deck --spec spec.json --out DIR

``opened`` (the default): each phone keeps its screen, frame, board and battery together; only the back cover comes off. In its place goes a flat sheet of
FR4 fibreglass, held off the battery by a foam border. Along the fold each frame gets two small brackets of 1 mm sheet, glued round its
edge, and the brackets of the two halves meet on one M3 rod with spring washers: plates pressed together by a spring, which is what
a bought friction hinge has inside. A 6 mm tube on the rod keeps the two ends apart and in line, fills the gap and looks like the DS's
hinge barrel. How tight the end nuts are sets how firmly the lid stays. Nothing is drilled into a phone.

``"opened": false``: both phones stay shut and working. Each sits in a bought hard polycarbonate case, and the same brackets are glued to
the outside of the cases, never to a phone, so a phone still lifts out and a mistake costs a case. Tape is not used: a lid that stands
open pulls on it all day, and 3M's rule for a steady load (57 cm2 of VHB tape for each kg) is far from met by a bracket this small.
Four stitches of braided line through each bracket and the case's side wall hold by themselves if the glue lets go. ``stop`` runs the
lower ears back along the table to a second M3 rod: the upper half comes to rest on it, and the deck stands on it.

The left (upper) phone goes in upside down, so that both phones' keys face outwards; Android turns the picture round.

Frame of one half, millimetres: x along the fold, y from the outer edge (-h) to the half's side at the fold (0), z = 0 at the screen (the
rim of the case, when there is one), the phone below. The hinge axis lies behind the fold, halfway between the closed screens. ``design`` is arithmetic and writes the
1:1 templates; ``build`` (needs CadQuery) writes the solids.
"""
from __future__ import annotations

import argparse
import json
import math
import sys
from pathlib import Path
from typing import Any

from .fold_case import CaseError, _n, _phone

SCHEMA = "hardware_splicer.fold_deck.v1"
BOUNDARY = ("Geometry and arithmetic from the measurements given. Nothing was opened, cut, glued or folded. Figures listed under assumed must be measured on the real phones "
            "before anything is cut, and one bracket pair should be tried on a dead phone's frame first.")
BOUNDARY_SHUT = ("Geometry and arithmetic from the measurements given. Nothing was cut, glued or folded. Figures listed under assumed must be measured on the real phones in their real "
                 "cases before anything is cut, and one bracket should be tried on a spare case first.")
SPEC_HELP = (
    "{lower: PHONE, upper: PHONE, opened?: true, cover?: 0.8, room?: 0.75, screens_apart?: 0.5, axis?: 5, bracket?: {length?: 45, from_end?: 14}, assumed?: [text, ...]}. PHONE is "
    "{name, w, h, t, mass_g?, corner?, keys?: [[from, to], ...], port?: {at, w?, h?}, glass_edge?, back?: 0.8, battery_t?: 4.2, camera?: {x, y, w, h, t}}: w its long side, h its "
    "short side, t its thickness without the camera bump, back the thickness of the back cover and its glue that come off, battery_t the battery's own thickness. x runs along the long "
    "side from the end with the charging port, y across from the long side with the keys. Give camera only to keep the rear cameras and cut a window for them; left out, they are taken "
    "off so that the cover is flat. cover is the FR4 sheet, room the space between battery and cover, screens_apart the gap the bumpers keep, axis how far behind the phones the hinge "
    "turns. assumed lists what was estimated rather than measured; it comes back with the result. "
    "opened: false leaves both phones shut and working, each in a bought hard polycarbonate case that carries the hinge; no battery work, and the phones lift out again. Then PHONE also "
    "takes case?: {name?, back?: 1, wall?: 1, lip?: 0.5, mass_g?: 20} (the case's thickness behind the phone and beside it, and how far its rim stands above the screen) and clear?: "
    "[{name, face: 'back' | 'fold', x, w, y?, h?}] (anything else the brackets must not cover: a stretch of the back, or of the side at the fold); camera is the bump, always given, "
    "with t measured over the case if the case has a ring round it; and cover, room, back and battery_t are not used, screens_apart is the gap between the cases' rims (0.3 when left out) "
    "and axis is measured from the case. "
    "stop?: {at: 140, foot: 16} (only with opened: false) ends the swing at that many degrees on a second rod, which also stands on the table foot mm behind the hinge, so that the upper screen can be "
    "touched. A phone with coil: {x, y, d} is one to be charged wirelessly: the middle and the width of its charging coil. cable?: {d, bend?} is a round cable from one phone's port to the other's, bend the smallest radius its maker allows for repeated bending.")
S = 1.0            # bracket sheet: 304 stainless
GLUE = 0.2
R_EYE = 3.6        # round the hinge screw
R_FOOT = 7.2       # the part of a bracket that stands on the table behind the hinge
FOOT_FROM = 70.0   # degrees; keeps that part clear of the other half
SCREW_R = 1.5      # M3 threaded rod
TUBE_R = 3.0       # over the rod, between the hinges
WASHER = 0.5
NUT_AF, NUT_H = 5.5, 4.0
LEG = 6.0          # how far a bracket reaches in under the frame
TAB_R = 2.6        # the round end of a bracket's foot, when the phones stay shut
LEG_SHUT = 12.0    # how far a bracket reaches over the back of a case
SHUT_TUBE_R = 3.5
CAP_H, CAP_IN = 6.0, 3.5   # domed cap nut M3 (DIN 1587), and how far the rod goes into it
FOOT_R = 4.0       # stick-on rubber feet
FRICTION = 0.15    # steel on steel, the low end
FR4 = (22000.0, 1.85)      # MPa, g/cm3
STEEL_G = 7.9
BOND = 1.0         # MPa counted on for epoxy on a cleaned, roughened frame in peel; the makers' figures for shear on metal are over ten times this
# 3M DP420 Black data sheet, June 2024: overlap shear on polycarbonate 450 lb/in2 (IPA, abraded, IPA), T-peel on abraded cold rolled steel 25 lb per inch
# of width and overlap shear on it 2,200 lb/in2. It gives no peel on polycarbonate: PEEL_CASE scales the steel figure by the two shears, an estimate.
SHEAR_CASE = 3.1   # MPa
PEEL_CASE = 4.4 * 450 / 2200  # N for each mm of edge
TAPE_STEADY = 9.81 / 5700  # MPa: 3M's 57 cm2 of VHB tape for each kg it holds up for good
PC_YIELD = 65.0    # MPa, Makrolon 2405 (ISO 527, Material Data Center)
THREAD, KNOT = 0.3, 39.0   # mm braided polyethylene line; N, half the 8 kg of a common chart for a 0.235 mm one, for the knot
STITCHES, STITCH_HOLE, STITCH_UP = 4, 0.5, 2.5  # to a bracket; the holes' radius; how far they lie from the case's back
STOP_R, BOSS_R, BAR = 2.5, 3.4, 4.5  # the tube on the second rod, the metal round that rod, and the height of the arm that carries it
TOUCH = 2.1        # N: a slide on a touchscreen, mean 1.18 and two deviations of 0.47; a tap is 0.50 (Asakawa 2017, doi 10.1016/j.jelekin.2017.02.007)
PAD_GAP = 5.0      # mm: Samsung's US support page, the thickest case for wireless charging; it also says no metal between phone and charger
CLIP = 10.0        # from the fold to where a cable is held on each case's short side
SWELL = 0.10       # of a battery's thickness: the margin most phone makers leave


def _eye(axis: float, half_gap: float, T: float, up: bool) -> list[list[float]]:
    """A bracket's ear seen along the fold, (y, z) from the phone's side at the screen: an eye round the screw, a foot, and the join to the bracket."""
    foot = [[axis + R_FOOT * math.cos(math.radians(a)), half_gap - R_FOOT * math.sin(math.radians(a))] for a in range(int(FOOT_FROM), 180, 5)]
    foot = [[max(y, GLUE), z] for y, z in foot]
    eye = [[axis + R_EYE * math.cos(math.radians(a)), half_gap + R_EYE * math.sin(math.radians(a))] for a in range(-50, 171, 10)]
    pts = eye + [[GLUE + S, -0.3], [GLUE, -0.3]] + [[GLUE, max(foot[-1][1], -T + 2.0)]] + list(reversed(foot))
    out = [pts[0]]
    for p in pts[1:]:
        if math.dist(p, out[-1]) > 0.05:
            out.append(p)
    return out if not up else [[y, 2 * half_gap - z] for y, z in out]


def _tab(axis: float, half_gap: float, depth: float) -> list[list[float]]:
    """The ear for a phone that stays shut: the same eye, drawn out into a round tab that reaches the table."""
    far = depth + half_gap - TAB_R
    a = math.degrees(math.acos((R_EYE - TAB_R) / far))
    at = lambda z, r, deg: [axis + r * math.cos(math.radians(deg)), z + r * math.sin(math.radians(deg))]  # noqa: E731
    steps = lambda lo, hi: [lo + (hi - lo) * i / 18 for i in range(19)]  # noqa: E731
    return ([at(half_gap, R_EYE, t) for t in steps(a - 90, 170)] + [[GLUE + S, -0.3], [GLUE, -0.3], [GLUE, -depth + 2.0]] +
            [at(half_gap - far, TAB_R, t) for t in steps(225, 270 + a)])


def _stop(axis: float, half_gap: float, upper: float, at: float, foot: float) -> dict[str, float]:
    """The second rod: where it lies so that the upper brackets' flats rest on its tube at that angle, and how far from the hinge along the lid they touch."""
    a, off = math.radians(180 - at), upper + half_gap + STOP_R
    along = (foot - off * math.sin(a)) / math.cos(a)
    return {"at": at, "foot": foot, "along": along, "y": axis + foot, "z": half_gap + along * math.sin(a) - off * math.cos(a)}


def _heel(axis: float, half_gap: float, depth: float, stop: dict[str, float], r: float = BOSS_R) -> list[list[float]]:
    """The lower ear with a stop: the round tab runs on along the table to a boss round the second rod."""
    tab = _tab(axis, half_gap, depth)
    under = min(range(len(tab)), key=lambda i: tab[i][1])
    (y0, z0), (y1, z1) = tab[-1], tab[0]
    top, y, z = -depth + BAR, stop["y"], stop["z"]
    boss = [[y + r * math.cos(math.radians(t)), z + r * math.sin(math.radians(t))] for t in range(0, 181, 15)]
    boss = [q for q in boss if q[0] > y or q[1] > top] + ([[y - r, top]] if z > top else [])
    return [*tab[:under + 1], [y + r - 1, -depth], [y + r, -depth + 1], *boss, [y0 + (y1 - y0) * (top - z0) / (z1 - z0), top]]


def _ear(d: dict[str, Any], side: str) -> list[list[float]]:
    depth = d["halves"][side]["depth"]
    if side == "lower" and d.get("stop"):
        return _heel(d["axis"], d["apart"] / 2, depth, d["stop"])
    return _eye(d["axis"], d["apart"] / 2, depth, False) if d["opened"] else _tab(d["axis"], d["apart"] / 2, depth)


def _stitches(d: dict[str, Any]) -> list[float]:
    """Holes for the line, in pairs a stitch long, from the bracket's hinge end."""
    first, last = 5.0, d["length"] - 3.0
    return [first + (last - first) * i / (2 * STITCHES - 1) for i in range(2 * STITCHES)]


def _tips(d: dict[str, Any], deg: float, part: float = 0.5) -> float:
    """The push, N, square on the upper screen that far up it (the middle), that tips the deck over backwards on a table."""
    low, up, a = d["halves"]["lower"], d["halves"]["upper"], math.radians(180 - deg)
    foot = d["stop"]["foot"] if d.get("stop") else 0.0
    l1, l2 = (d["axis"] + h["h"] / 2 for h in (low, up))
    return ((l1 + foot) * low["mass_g"] - (l2 * math.cos(a) - foot) * up["mass_g"]) / 1000 * 9.81 / (d["axis"] + up["h"] * part + low["depth"] * math.sin(a) - foot * math.cos(a))


def _spans(d: dict[str, Any], side: str) -> list[tuple[float, float]]:
    """The two stretches the brackets take along one half, from its own port end."""
    h = d["halves"][side]
    a = _starts(d, side) - (max(q["w"] for q in d["halves"].values()) - h["w"]) / 2
    return [(a, a + d["length"]), (h["w"] - a - d["length"], h["w"] - a)]


def _sections(d: dict[str, Any]) -> list[dict[str, Any]]:
    """The hinge's cross-sections as ``clamshell_hinge`` takes them: at the lower half's ear, and at the upper half's."""
    from shapely.geometry import Polygon, box
    from shapely.ops import unary_union

    g = d["apart"] / 2
    out = []
    cuts = [("at the lower brackets", "lower"), ("at the upper brackets", "upper")]
    if d.get("stop"):  # the lower ears stand just outside the upper brackets, which meet only the tube
        cuts.insert(1, ("where the upper brackets rest", "tube"))
    for name, with_ear in cuts:
        row: dict[str, Any] = {"axis": [d["axis"], g], "open_deg": [0, d["opens"]], "step_deg": 2.0}
        for side in ("lower", "upper"):
            h, deep = d["halves"][side], d["halves"][side]["depth"]
            parts = [box(-h["h"], -h["T"], 0, 0), box(-d["leg"], -deep, GLUE + S, -deep + S + (0 if d["opened"] else GLUE)), box(-0.1, -deep, GLUE + S, -0.3)]
            if side == "upper" and with_ear == "lower" and d.get("stop"):
                parts = parts[:1]
            if side == "lower" and with_ear == "tube":
                parts.append(Polygon(_heel(d["axis"], g, deep, d["stop"], STOP_R)).buffer(0))
            if side == with_ear:
                parts.append(Polygon(_ear(d, side)).buffer(0))
            shape = unary_union(parts).buffer(0.01).buffer(-0.01)
            pts = [[round(y, 3), round(z, 3)] for y, z in shape.exterior.coords[:-1]]
            row[side] = {"outline": pts if side == "lower" else [[y, round(2 * g - z, 3)] for y, z in pts]}
        out.append({"name": name, "spec": row})
    return out


def design(spec: dict[str, Any]) -> dict[str, Any]:
    if not isinstance(spec, dict):
        raise CaseError(f"spec: {SPEC_HELP}")
    opened = spec.get("opened", True)
    if not isinstance(opened, bool):
        raise CaseError(f"spec.opened: true or false, got {opened!r}")
    phones: dict[str, Any] = {}
    for k in ("lower", "upper"):
        phones[k] = _phone(spec.get(k), k)
        phones[k]["back"] = _n(spec[k], "back", k, 0.8, 0.3, 3)
        phones[k]["battery_t"] = _n(spec[k], "battery_t", k, 4.2, 2, 8)
        if not opened:
            _shut_phone(phones[k], spec[k], k)
    cover, room = _n(spec, "cover", "spec", 0.8, 0.5, 2), _n(spec, "room", "spec", 0.75, 0.2, 3)
    apart, axis = _n(spec, "screens_apart", "spec", 0.5 if opened else 0.3, 0.3, 4), _n(spec, "axis", "spec", 5.0, 5.0, 12)
    br = spec.get("bracket") if isinstance(spec.get("bracket"), dict) else {}
    length, from_end = _n(br, "length", "bracket", 45, 25, 80), _n(br, "from_end", "bracket", 14, 8, 60)
    grow = {k: 0.0 if opened else 2 * p["case"]["wall"] for k, p in phones.items()}
    L = min(p["w"] + grow[k] for k, p in phones.items())
    leg = LEG if opened else LEG_SHUT
    problems: list[str] = []
    if 2 * (from_end + length + 2 * S) > L:
        problems.append(f"bracket: two of {length:g} mm, {from_end:g} mm from each end, do not fit along {L:g} mm")
    halves = {}
    for k, p in phones.items():
        if not opened:
            c = p["case"]
            T = c["lip"] + p["t"] + c["back"]
            depth = T + GLUE + S
            bump = c["lip"] + p["t"] + p["camera"]["t"] if p["camera"] else 0.0
            halves[k] = {"w": p["w"] + grow[k], "h": p["h"] + grow[k], "T": T, "depth": depth, "bump_at": bump,
                         "mass_g": p["mass_g"] + c["mass_g"] + 2 * (length * (depth - 0.3 + leg + S) + 110) * S / 1000 * STEEL_G}
            continue
        T = p["t"] - p["back"] + room + cover
        bump = max(0.0, p["camera"]["t"] - (T - p["t"])) if p["camera"] else 0.0
        sheet = p["w"] * p["h"] * cover / 1000 * FR4[1]
        plates = 2 * (length * (T - 0.3 + LEG + S) + 90) * S / 1000 * STEEL_G
        halves[k] = {"w": p["w"], "h": p["h"], "T": T, "depth": T, "bump": bump, "mass_g": p["mass_g"] + sheet + plates}
    if opened and min(h["T"] for h in halves.values()) + apart / 2 < R_FOOT + 0.1:
        problems.append(f"the brackets' feet reach {R_FOOT:g} mm from the hinge, below a half this thin: raise room or cover by {R_FOOT + 0.1 - apart / 2 - min(h['T'] for h in halves.values()):.1f} mm")
    deep = max(h["h"] for h in halves.values()) + axis + max(R_EYE, R_FOOT * math.cos(math.radians(FOOT_FROM)))
    thick = sum(h["T"] for h in halves.values()) + apart
    dims: dict[str, Any] = {"phones": phones, "halves": halves, "cover": cover, "room": room, "apart": apart, "axis": axis, "L": L, "length": length, "from_end": from_end, "opens": 165, "opened": opened, "leg": leg}
    for k in ("stop", "cable"):
        if spec.get(k) is not None and (opened or not isinstance(spec[k], dict)):
            raise CaseError(f"spec.{k}: an object, for phones that stay shut (opened: false)")
    if spec.get("stop"):
        at, foot = _n(spec["stop"], "at", "spec.stop", 140, 110, 160), _n(spec["stop"], "foot", "spec.stop", 16, 8, 40)
        st = dims["stop"] = _stop(axis, apart / 2, halves["upper"]["depth"], at, foot)
        dims["opens"] = at
        near, far = axis + 2.0, axis + leg - 1.0
        if not near <= st["along"] <= far:
            c, back = math.cos(math.radians(180 - at)), (halves["upper"]["depth"] + apart / 2 + STOP_R) * math.sin(math.radians(180 - at))
            problems.append(f"stop: at {at:g} degrees the rod meets the upper brackets' flats only with foot between {math.ceil(back + near * c)} and {math.floor(back + far * c)} mm")
        elif st["z"] - STOP_R - 0.5 < -halves["lower"]["depth"]:
            problems.append("stop: the rod would lie too near the table: open the deck less far, or give more foot")
        deep = max(deep, max(h["h"] for h in halves.values()) + st["y"] + BOSS_R)
    if spec.get("cable"):
        dims["cable"] = {"d": _n(spec["cable"], "d", "spec.cable", None, 1, 6), "bend": _n(spec["cable"], "bend", "spec.cable", None, 1, 60) if spec["cable"].get("bend") is not None else None}
    lever = {k: axis + h["h"] / 2 for k, h in halves.items()}
    torque = halves["upper"]["mass_g"] / 1000 * 9.81 * lever["upper"] / 1000  # N m, the lid level
    each = 1.5 * torque / 2
    clamp = each / (FRICTION * 0.5 * (SCREW_R + 0.1 + 3.5) / 1000)
    # (one rubbing face at each end: the tube and the spring washers turn with the upper half)
    ear = 5 * (axis - S - GLUE) / (2 * R_EYE * S ** 2 / 6)  # a 10 N push along the fold, half to each hinge, bends the ears sideways
    tap = {deg: _tips(dims, deg) for deg in ((dims["opens"],) if dims.get("stop") else (120, 140, 160))}
    swing: dict[str, Any] = {"id": "opens_clear", "status": "unknown", "detail": "shapely is not installed here, so the swing was not worked out"}
    hinge = None
    try:
        from .clamshell_hinge import check

        rows = _sections(dims)
        hinge = rows[-1]["spec"]
        reps = [(r["name"], check(r["spec"])) for r in rows]
        bad = [f"{n}: {p}" for n, r in reps for p in r["problems"]]
        swing = {"id": "opens_clear", "status": "fail" if bad else "pass", "detail": "; ".join(bad) or f"nothing touches from shut to {dims['opens']:g} degrees, at the lower brackets or the upper"}
    except ImportError:
        pass
    if not opened:
        return _shut(spec, dims, swing, hinge, problems, {"torque": torque, "each": each, "clamp": clamp, "ear": ear, "tap": tap, "deep": deep})
    bond = 6 * each * 1000 / (length * min(h["T"] - 0.3 for h in halves.values()) ** 2)
    bumps = sum(h["bump"] for h in halves.values())
    span = max(p["h"] for p in phones.values()) - 4
    sag = 0.0056 * 10 * span ** 2 / (FR4[0] * cover ** 3 / (12 * (1 - 0.14 ** 2)))
    swell = SWELL * max(p["battery_t"] for p in phones.values())
    closed = [round(max(p["w"] for p in phones.values()), 1), round(deep, 1), round(thick, 1)]
    checks = [
        {"id": "size", "status": "pass", "detail": f"closed {closed[0]:g} x {closed[1]:g} x {closed[2]:g} mm" + (f", {thick + bumps:.1f} mm over the cameras" if bumps else "") +
         f"; as they left the factory the two phones alone make {sum(p['t'] for p in phones.values()):.1f} mm"},
        swing,
        *_hinge_checks(torque, clamp, tap),
        {"id": "glue_holds", "status": "pass" if bond <= BOND else "fail", "detail": f"the hinge's own grip puts {bond:.2f} MPa in the glue between bracket and frame, against {BOND:g} MPa counted on; past that grip the hinge slips before the glue is loaded further"},
        {"id": "bracket_holds", "status": "pass" if ear <= 100 else "fail", "detail": f"a 10 N push along the fold bends the ears to {ear:.0f} MPa; 304 stainless yields above 200"},
        {"id": "battery_has_room", "status": "pass" if room >= swell + sag else "fail", "detail": f"{room:g} mm of space over the battery: {swell:.2f} mm for swelling (10 % of its thickness, the margin most phone makers leave), "
         f"and at the same time a 10 N press on the cover, which bends it {sag:.2f} mm. An old battery can swell more: one that is already puffed goes to recycling, not in here"},
        {"id": "radio", "status": "unknown", "detail": "steel brackets sit beside the phones' edges, where the antennas are: compare signal strength with the brackets only taped on before gluing"},
        {"id": "heat", "status": "unknown", "detail": "FR4 carries heat away worse than glass or metal: put the graphite film back, and run both phones under load for half an hour, watching the battery temperature they report, before closing up"},
    ]
    problems += [f"{c['id']}: {c['detail']}" for c in checks if c["status"] == "fail"]
    return {"schema": SCHEMA, "ok": not problems, "problems": problems, "checks": checks, "closed_mm": closed, "over_cameras_mm": round(thick + bumps, 1),
            "between_phones_flat_mm": round(2 * axis, 1), "mass_g": {"total": round(sum(h["mass_g"] for h in halves.values()) + 6)}, "upside_down": "upper",
            "hinge": hinge, "assumed": [str(a) for a in spec.get("assumed") or []], "parts": _parts(dims), "steps": _steps(dims, clamp), "claim_boundary": BOUNDARY, "dims": dims}


def _hinge_checks(torque: float, clamp: float, tap: dict[float, float], stop: dict[str, float] | None = None, edge: float = 0.0) -> list[dict[str, Any]]:
    said = ", ".join(f"{v:.2f} N at {k:g} degrees" for k, v in tap.items())
    if stop:
        least = tap[stop["at"]]
        stands = {"id": "stands", "status": "pass" if least >= TOUCH else "fail", "detail": f"on a table and on its stop, it takes a push of {said} at the middle of the upper screen, or {edge:.2f} N near its far edge, to tip it over backwards; a tap is about 0.5 N and nearly every slide "
                  f"stays under {TOUCH:g} N" + (", so press the far edge gently" if least >= TOUCH else ": give stop.foot more length, or a smaller stop.at")}
    else:
        stands = {"id": "stands", "status": "pass" if tap[140] > 0.1 else "fail", "detail": f"on a table, a push at the middle of the upper screen tips it over backwards from {said}: it stands by itself, but hold it in the hand to press the upper screen hard"}
    return [
        {"id": "lid_stays", "status": "pass" if clamp <= 400 else "fail", "detail": f"the upper half needs {torque * 1000:.0f} mN m to stay level; with half as much again, the two end nuts must press with about {clamp:.0f} N, which M3 does easily. "
         "The spring washers keep the pressure as the plates wear in"},
        stands,
    ]


def _shut_phone(p: dict[str, Any], given: dict[str, Any], at: str) -> None:
    c = given.get("case") if isinstance(given.get("case"), dict) else {}
    p["case"] = {"name": str(c.get("name") or f"hard polycarbonate case for the {p['name']}"), "back": _n(c, "back", f"{at}.case", 1.0, 0.5, 4), "wall": _n(c, "wall", f"{at}.case", 1.0, 0.5, 4),
                 "lip": _n(c, "lip", f"{at}.case", 0.5, 0, 3), "mass_g": _n(c, "mass_g", f"{at}.case", 20, 5, 200)}
    p["coil"] = {k: _n(given["coil"], k, f"{at}.coil") for k in ("x", "y", "d")} if given.get("coil") is not None else None
    p["clear"] = []
    for i, z in enumerate(given.get("clear") or []):
        where = f"{at}.clear[{i}]"
        if not isinstance(z, dict) or z.get("face") not in ("back", "fold"):
            raise CaseError(f"{where}: {{name, face: 'back' or 'fold', x, w, y?, h?}}")
        row = {"name": str(z.get("name") or "something"), "face": z["face"], "x": _n(z, "x", where), "w": _n(z, "w", where)}
        row.update({"y": _n(z, "y", where), "h": _n(z, "h", where)} if z["face"] == "back" else {})
        p["clear"].append(row)


def _shut(spec: dict[str, Any], d: dict[str, Any], swing: dict[str, Any], hinge: Any, problems: list[str], n: dict[str, Any]) -> dict[str, Any]:
    """The rest of ``design`` for two phones that stay shut, each in a case that carries the hinge."""
    halves, phones, axis, g = d["halves"], d["phones"], d["axis"], d["apart"]
    hits, flat = [], []
    for k, p in phones.items():
        h, wall, c = halves[k], p["case"]["wall"], p["camera"]
        # what a bracket covers, in the phone's own measure: along it, and the last stretch of the back towards the fold
        spans = [(a - wall - 0.5, b - wall + 0.5) for a, b in _spans(d, k)]
        reach = p["h"] + wall - d["leg"] - 0.5
        zones = ([{"name": "the camera bump", "face": "back", **c}] if c else []) + p["clear"]
        for z in zones:
            if (z["face"] == "fold" or z["y"] + z["h"] > reach) and any(z["x"] < b and z["x"] + z["w"] > a for a, b in spans):
                hits.append(f"{k}: a bracket would lie on {z['name']}, {z['x']:g} to {z['x'] + z['w']:g} mm from the port end; move the brackets with bracket.from_end or bracket.length")
        if p["port"]["at"] + p["port"]["w"] / 2 > p["h"] - 2:
            hits.append(f"{k}: a plug in the port would meet the hinge")
        # feet on the outer edge, as high as the brackets, or higher where the camera needs it
        yf = -h["h"] + FOOT_R + 4
        need = h["depth"]
        if c:
            inner = -h["h"] + wall + c["y"] + c["h"]
            need += max(0.0, h["bump_at"] + 0.1 - h["depth"]) * (axis - yf) / (axis - min(inner, -1.0))
        h["foot"] = math.ceil((need - h["T"]) * 10 - 1e-6) / 10
        if h["foot"] > 4:
            flat.append(f"{k}: the camera stands so far out that the half would need {h['foot']:g} mm feet to lie flat: use a phone or case with a lower camera")
        spots = []
        for x, way in ((FOOT_R + 6, 1), (h["w"] - FOOT_R - 6, -1)):
            on = lambda q: any(z["face"] == "back" and z["y"] < yf + h["h"] - wall + FOOT_R + 1 and z["x"] + wall - FOOT_R - 1 < q < z["x"] + z["w"] + wall + FOOT_R + 1 for z in zones)  # noqa: E731, B023
            while on(x) and FOOT_R < x < h["w"] - FOOT_R:
                x += way
            spots.append(x)
        h["feet"] = [(x, yf) for x in spots]
        if spots[1] - spots[0] < h["w"] * 0.4:
            flat.append(f"{k}: the camera leaves no room for two feet far enough apart along the outer edge, so it would rock")
        if d.get("cable") and k == "upper":  # it lies along the back of the upper half
            h["foot"] = max(h["foot"], d["cable"]["d"])
        h["out"] = max(h["T"] + h["foot"], h["depth"], h["bump_at"])
    body, most = sum(h["T"] for h in halves.values()) + g, sum(h["out"] for h in halves.values()) + g
    bare = sum(p["t"] for p in phones.values())
    closed = [round(max(h["w"] for h in halves.values()), 1), round(n["deep"], 1), round(most, 1)]
    steady = 6 * n["torque"] / 2 * math.cos(math.radians(40)) * 1000 / (d["length"] * d["leg"] ** 2)
    blind = [k for k, p in phones.items() if not p["camera"]]
    pushes = 5 * n["each"] / 0.05 / 9.81
    pull = n["each"] * 1000 / (d["length"] * d["leg"] * 2 / 3)
    row = min(h["T"] - STITCH_UP - 0.3 for h in halves.values())
    stitch = n["each"] * 1000 / row / STITCHES
    if min(h["T"] for h in halves.values()) - STITCH_UP < 4:
        problems.append("the case's side at the fold is too low for the stitches beside the hinge tube")
    checks = [
        {"id": "size", "status": "pass", "detail": f"closed {closed[0]:g} x {closed[1]:g} x {closed[2]:g} mm over everything that stands out; the two cases by themselves are {body:.1f} mm, and "
         f"the two phones alone {bare:.1f} mm" + (f"; over the cameras {sum(h['bump_at'] or h['T'] for h in halves.values()) + g:.1f} mm" if len(blind) < 2 else "")},
        swing,
        {"id": "brackets_miss", "status": "fail" if hits else "pass", "detail": "; ".join(hits) or "the brackets lie clear of the camera, the port and everything listed under clear; the keys are on the other side"},
        {"id": "lies_flat", "status": "fail" if flat else "unknown" if blind else "pass", "detail": "; ".join(flat) or
         (f"no camera bump was given for the {' or the '.join(blind)} phone: measure it, or the half may rock" if blind else
          "the lower half stands on its brackets and on two rubber feet at its outer edge, " + " and ".join(f"{h['foot']:g} mm thick on the {k} half" for k, h in halves.items()) + ", with the camera clear of the table")},
        *_hinge_checks(n["torque"], n["clamp"], n["tap"], d.get("stop"), _tips(d, d["opens"], 0.93)),
        {"id": "glue_holds", "status": "pass" if pull <= PEEL_CASE / 3 else "fail", "detail": f"closing the lid against the hinge's own grip peels the bracket's flat from the case with {pull:.2f} N for each mm of edge. 3M gives no peel figure for its glues on polycarbonate; "
         f"DP420's on steel, scaled by its shear on the two, comes to about {PEEL_CASE:.1f}, and a third of that is counted on. Tape will not do: a lid standing open pulls steadily with {steady * 1000:.0f} kPa, and 3M's 57 cm2 of VHB tape for each kg allows {TAPE_STEADY * 1000:.1f} kPa"},
        {"id": "stitches_hold", "status": "pass" if stitch <= KNOT / 3 else "fail", "detail": f"with the glue counted as nothing, the hinge's grip pulls each of a bracket's {STITCHES} stitches with {stitch:.1f} N; {THREAD:g} mm braided line holds about {KNOT:.0f} N at a knot"},
        *_stop_checks(d),
        *_cable_checks(d),
        *_coil_checks(d),
        {"id": "bracket_holds", "status": "pass" if n["ear"] <= 100 else "fail", "detail": f"a 10 N push along the fold bends the ears to {n['ear']:.0f} MPa; 304 stainless yields above 200"},
        {"id": "case_glues", "status": "unknown", "detail": f"what the case is really made of, and whether it is coated: glue one bracket to a spare case, and after the full cure hang {pushes:.1f} kg on it 50 mm out from the edge for a day, five times the hinge's grip. "
         "Soft TPU and silicone cases do not hold glue"},
        {"id": "case_holds_phone", "status": "unknown", "detail": "the upper phone hangs in its case by the case's own rim: hold it screen down over a cushion and shake it before trusting it"},
        {"id": "radio", "status": "unknown", "detail": "steel brackets sit beside the phones' edges, where the antennas are: compare signal strength with the brackets only taped on before gluing"},
        {"id": "heat", "status": "unknown", "detail": "shut, the two screens face each other a millimetre apart: keep both asleep when it is shut, and read the battery temperature after half an hour's use"},
    ]
    problems += [f"{c['id']}: {c['detail']}" for c in checks if c["status"] == "fail"]
    return {"schema": SCHEMA, "ok": not problems, "opened": False, "problems": problems, "checks": checks, "closed_mm": closed, "cases_only_mm": round(body, 1),
            "over_cameras_mm": round(sum(h["bump_at"] or h["T"] for h in halves.values()) + g, 1), "between_phones_flat_mm": round(2 * axis + sum(p["case"]["wall"] for p in phones.values()), 1),
            "mass_g": {"total": round(sum(h["mass_g"] for h in halves.values()) + 12)}, "upside_down": "upper", "hinge": hinge, "assumed": [str(a) for a in spec.get("assumed") or []],
            "parts": _shut_parts(d), "steps": _shut_steps(d, n["clamp"], pushes), "claim_boundary": BOUNDARY_SHUT, "dims": d}


def _stop_checks(d: dict[str, Any]) -> list[dict[str, Any]]:
    """What a 10 N push at the middle of the upper screen does once the lid rests on its stop, with the deck held in the hand (on a table the rod's feet take it)."""
    st = d.get("stop")
    if not st:
        return []
    up, wall = d["halves"]["upper"], min(p["case"]["wall"] for p in d["phones"].values())
    lever = d["axis"] + up["h"] / 2
    moment = 10 * lever
    on_rod = (moment + up["mass_g"] / 1000 * 9.81 * lever * math.cos(math.radians(180 - st["at"]))) / st["along"]
    arm = on_rod / 2 * (st["foot"] - TAB_R) / (S * BAR ** 2 / 6)
    # the push presses a bracket's flat onto the case's back and slides its upright along the case's side: the glue there works in shear
    slide = moment / 2 / d["leg"]
    glue = slide / (d["length"] * (min(h["T"] for h in d["halves"].values()) - 1))
    bear = slide / (2 * STITCHES * THREAD * wall)
    ok = arm <= 100 and glue <= SHEAR_CASE / 10 and bear <= PC_YIELD / 4
    return [{"id": "stop_holds", "status": "pass" if ok else "fail", "detail": f"past {st['at']:g} degrees the upper brackets rest on the second rod. A 10 N push at the middle of the upper screen, the deck in the hand, puts {on_rod:.0f} N on the rod and {arm:.0f} MPa in the arms that carry it "
             f"(304 stainless yields above 200). It presses the brackets onto the cases and does not peel them: the glue on each case's side sees {glue:.2f} MPa in shear, against {SHEAR_CASE / 10:.2f} counted on, a tenth of 3M's {SHEAR_CASE:g} for DP420; "
             f"the stitches alone would press on their holes with {bear:.0f} MPa, against {PC_YIELD / 4:.0f}, a quarter of polycarbonate's yield"}]


def _cable_checks(d: dict[str, Any]) -> list[dict[str, Any]]:
    """A cable from port to port. The ports face opposite ways, because the upper phone is upside down: it crosses at the lower port's end and runs along the back of the upper half."""
    c = d.get("cable")
    if not c:
        return []
    from .clamshell_hinge import _rot, cable_path_mm

    axis, g = d["axis"], d["apart"] / 2
    low, up = d["halves"]["lower"], d["halves"]["upper"]
    room = low["depth"] + g - c["d"] / 2 - 0.2  # round the hinge's end, above the table
    at = (axis, g)
    clip = {k: (-CLIP, -h["T"] / 2) for k, h in (("lower", low), ("upper", up))}
    ways = [cable_path_mm(clip["lower"], _rot((clip["upper"][0], 2 * g - clip["upper"][1]), at, -a), at, room)[0] for a in range(0, int(d["opens"]) + 1, 5)]
    c["loop"], c["slack"] = max(ways), max(ways) - min(ways)
    ends = [d["halves"][k]["h"] - d["phones"][k]["case"]["wall"] - d["phones"][k]["port"]["at"] - CLIP for k in ("lower", "upper")]
    c["length"] = sum(ends) + c["loop"] + up["T"] + up["w"]
    status = "unknown" if c["bend"] is None else "pass" if c["bend"] <= room else "fail"
    return [{"id": "cable_crosses", "status": status, "detail": f"the two ports face opposite ends. A {c['d']:g} mm cable crosses beside the hinge at the lower phone's port end in a loop of {room:.1f} mm radius, clipped {CLIP:g} mm from the fold on both cases with {c['loop']:.0f} mm between the clips, "
             f"which is enough at every angle and {c['slack']:.0f} mm too much when open; then along the back of the upper half to its port: {c['length']:.0f} mm from port to port, plugs not counted. " +
             ("Ask its maker for the smallest radius for repeated bending" if c["bend"] is None else f"Its maker allows {c['bend']:g} mm")}]


def _coil_checks(d: dict[str, Any]) -> list[dict[str, Any]]:
    """How far the brackets' steel stays from a wireless charging coil, and how far a pad under the half is from the phone."""
    out = []
    for k, p in d["phones"].items():
        coil = p["coil"]
        if not coil:
            continue
        wall, edge = p["case"]["wall"], p["h"] + p["case"]["wall"] - d["leg"]
        off = min(math.hypot(max(a - wall - coil["x"], coil["x"] - (b - wall), 0), max(edge - coil["y"], 0)) for a, b in _spans(d, k)) - coil["d"] / 2
        gap = d["halves"][k]["foot"] + p["case"]["back"]
        out.append({"id": f"coil_clear_{k}", "status": "unknown" if off > 0 and gap <= PAD_GAP else "fail", "detail": f"the steel stays {off:.1f} mm outside the {k} phone's {coil['d']:g} mm coil, and a pad under that half lies {gap:.1f} mm from the phone "
                    f"(Samsung allows a case up to {PAD_GAP:g} mm and no metal between phone and charger)" + ("; steel this near can still heat up or make the pad stop: charge for half an hour with the brackets taped on" if off > 0 else ": move or shorten the brackets")})
    return out


def _starts(d: dict[str, Any], side: str) -> float:
    """Where a half's brackets begin, from the end of the longer phone: the upper ones sit inside the lower."""
    return d["from_end"] + (0 if side == "lower" else S + WASHER)


def tube_length(d: dict[str, Any]) -> float:
    return max(h["w"] for h in d["halves"].values()) - 2 * (d["from_end"] + 2 * S + 3 * WASHER)


def rod_length(d: dict[str, Any]) -> float:
    return max(h["w"] for h in d["halves"].values()) - 2 * (d["from_end"] - (NUT_H + 0.5 if d["opened"] else CAP_IN))


def _parts(d: dict[str, Any]) -> list[dict[str, Any]]:
    names = [p["name"] for p in d["phones"].values()]
    return [
        {"part": "phone, working screen and board, any back", "qty": 2, "what": " and ".join(dict.fromkeys(names)), "from": "used stock; a cracked back does not matter, a swollen battery or bent frame does"},
        {"part": "back cover sheet", "qty": 2, "what": f"FR4 (G10) fibreglass, {d['cover']:g} mm, cut to the cover template", "from": "electronics supply, or blank circuit board with the copper etched off; never bare metal"},
        {"part": "hinge bracket", "qty": 4, "what": f"304 stainless sheet, {S:g} mm, cut to the bracket template and bent twice", "from": "a sheet-metal or laser-cutting shop from the SVG, or by hand with snips and a vice"},
        {"part": "hinge rod", "qty": 1, "what": f"M3 threaded rod, stainless, {rod_length(d):.0f} mm", "from": "hardware shop"},
        {"part": "hinge tube", "qty": 1, "what": f"6 mm outside, 3.2 to 4 mm inside, aluminium, brass or carbon, {tube_length(d):.1f} mm, ends square", "from": "hardware or model shop"},
        {"part": "nyloc nut M3", "qty": 2, "what": "locks where it is set", "from": "hardware shop"},
        {"part": "flat washer M3", "qty": 4, "what": "7 mm across, 0.5 mm", "from": "hardware shop"},
        {"part": "spring washer M3", "qty": 2, "what": "wave type, 6 to 7 mm across, about 0.5 mm when tight", "from": "hardware shop, or the friction stack of a dead laptop hinge"},
        {"part": "matt black spray paint", "qty": 1, "what": "for the outsides of the brackets; keep it off the glued and rubbing faces", "from": "hardware shop"},
        {"part": "two-part epoxy for metal and plastic", "qty": 1, "what": "toughened, with a working time of 15 minutes or more", "from": "shop bench"},
        {"part": "foam tape", "qty": 1, "what": f"double-sided, 2 mm wide, {d['room']:g} mm thick, for the cover's border", "from": "screen and back-cover repair tape"},
        {"part": "polyimide (Kapton) tape", "qty": 1, "what": "over the frame's inside edge and under every bracket", "from": "shop bench"},
        {"part": "bumpers", "qty": 4, "what": f"silicone or felt dots, {d['apart']:g} mm, on the black border of the lower screen", "from": "shop bench"},
    ]


def _steps(d: dict[str, Any], clamp: float) -> list[str]:
    keep = any(p["camera"] for p in d["phones"].values())
    return [
        "Before opening: check that both phones start, charge, and answer touch over the whole screen. Look at the backs edge-on: if a back is lifting or a battery is soft or puffed, stop and send that battery to recycling. Back up, sign out, and turn both off.",
        "Run each battery down below 25 %. Work on a heat-proof surface with sand or a metal bin within reach, wear eye protection, and air the room. If a battery hisses, smells sweet, smokes or gets hot by itself, get it outside and leave it.",
        "Warm the back to about 60 to 70 C with a heat mat, a few minutes at a time; never aim hot air at the battery. Lift an edge with a suction cup and slide plastic picks round it, no deeper than 3 mm beside the battery. Never use a metal blade there.",
        "Take the screws out of the board cover and unplug the battery first, before touching anything else. " + ("Leave the rear cameras in." if keep else "Take out the rear cameras, plug the battery back in, and check that the phone still starts without them; if it does not, put them back and give camera in the spec.") +
        " Leave the battery where it is glued: do not lift, bend, press or drill near it.",
        "Measure the opened phone: thickness of what is left, where the battery's edges are, what lies within 8 mm of the fold side, and the corner radius. Correct the spec and print the templates again. Check the 50 mm line on the printout with a ruler.",
        f"Cut the two covers from FR4 with a score and snap or a fine saw, outdoors or wet and with a dust mask, and round the edges with a file. Cut and bend the four brackets: two as drawn, two mirrored. Each hole is 3.2 mm. Bend a scrap of the same sheet first and check that the ear's hole lands {d['axis']:g} mm from the phone's side.",
        "Hinge first, off the phones. On the rod, from each end inwards: nut, lower ear, washer, upper ear, spring washer, washer, and the tube in the middle. Tighten until the ears turn stiffly and evenly. This also holds the four brackets in line for gluing.",
        "Cover the inside edge of each frame along the fold with polyimide tape, and mask the battery and board with a sheet of FR4 or card while you work. Roughen only the outside of the frame where the brackets go, brush the dust away from the phone, and wipe with alcohol.",
        "Tape the brackets on dry, open and close it, and check signal strength, Wi-Fi and charging against what they were. Then glue: lay both phones face to face with the bumpers between them, put the whole hinge on with epoxy, its brackets round the edges, and clamp lightly over the frame only, never over the battery. Leave it for the full cure at room temperature. No heat to hurry it.",
        "Plug the batteries in. Put the graphite film back on. Fix each cover on its foam border, with the notches round the brackets, so that it touches the frame all round and nothing in the middle.",
        f"Set the nuts so that the upper half stays at 120 to 160 degrees (about {clamp:.0f} N of pull in the rod). Add a drop of threadlocker outside the nut.",
        "Run both phones hard for half an hour with the covers taped, and read the battery temperature. Above 45 C, stop and give the cover vent slots over the board, not over the battery. Look at the gap round the covers every month: if one starts to lift, the battery is swelling and must come out.",
    ]


def _shut_parts(d: dict[str, Any]) -> list[dict[str, Any]]:
    same = {p["part"]: p for p in _parts(d)}
    ps = list(d["phones"].values())
    feet = ", ".join(dict.fromkeys(f"{h['foot']:g} mm thick" for h in d["halves"].values()))
    return [
        {"part": "phone, working", "qty": 2, "what": " and ".join(dict.fromkeys(p["name"] for p in ps)), "from": "used stock; any that lifts at the back or has a puffed battery stays out"},
        {"part": "hard case", "qty": 2, "what": " and ".join(dict.fromkeys(p["case"]["name"] for p in ps)) + ": hard polycarbonate with a plain back and a hard, flat side wall along the fold, not soft TPU or silicone (many cases sold as hard have a soft TPU edge)", "from": "phone accessory stock; buy a third to practise on"},
        same["hinge bracket"], same["hinge rod"],
        {"part": "hinge tube", "qty": 1, "what": f"7 mm outside, 3.2 to 5 mm inside, aluminium, brass or carbon, {tube_length(d):.1f} mm, ends square", "from": "hardware or model shop"},
        {"part": "domed cap nut M3", "qty": 2, "what": "DIN 1587, 5.5 mm across, 6 mm high", "from": "hardware shop"},
        same["flat washer M3"], same["spring washer M3"],
        {"part": "threadlocker, medium strength", "qty": 1, "what": "cap nuts do not lock by themselves", "from": "shop bench"},
        *([{"part": "stop rod", "qty": 1, "what": f"M3 threaded rod, stainless, {rod_length(d):.0f} mm, with two more domed cap nuts M3", "from": "hardware shop"},
           {"part": "stop tube", "qty": 1, "what": f"{2 * STOP_R:g} mm outside, 3.2 to 4 mm inside, aluminium or brass, {max(h['w'] for h in d['halves'].values()) - 2 * (d['from_end'] + S):.1f} mm, ends square", "from": "hardware or model shop"}] if d.get("stop") else []),
        {"part": "two-part structural glue", "qty": 1, "what": "toughened acrylic for plastic and metal, such as 3M DP8425NS (in 3M's shear test the polycarbonate broke before the glue), or toughened epoxy such as DP420, about a third as strong on polycarbonate", "from": "industrial supply; both come in cartridges that need their own gun"},
        {"part": "braided fishing line", "qty": 1, "what": f"polyethylene, PE 2 or 3, about {THREAD:g} mm thick, 2 m", "from": "fishing shop"},
        *([{"part": "USB-C cable", "qty": 1, "what": f"{d['cable']['d']:g} mm thick, right-angled plugs, {math.ceil((d['cable']['length'] + 20) / 50) * 50:g} mm or the next length up, with four small stick-on clips", "from": "phone accessory stock"}] if d.get("cable") else []),
        {"part": "rubber feet", "qty": 4, "what": f"stick-on, {2 * FOOT_R:g} mm across, {feet}", "from": "hardware shop"},
        same["matt black spray paint"],
        {"part": "cling film", "qty": 1, "what": "one layer round each phone while the glue cures", "from": "kitchen"},
    ]


def _shut_steps(d: dict[str, Any], clamp: float, pushes: float) -> list[str]:
    return [
        "Check that both phones start, charge, and answer touch over the whole screen. Look at the backs edge-on: a phone whose back is lifting or whose battery is puffed is not used. Nothing in this job opens, heats or drills a phone.",
        "Fit both phones in their cases and measure: the case's thickness behind the phone and beside it, how far its rim stands above the screen, the height over the camera with the case on, and whether the case's side at the fold is flat. Correct the spec and print the templates again. Check the 50 mm line on the printout with a ruler.",
        f"Test the glue first, on the spare case: roughen a patch, wipe it with isopropyl alcohol (never acetone, which crazes polycarbonate), glue on a strip of the bracket sheet, leave it for the full cure, then hang {pushes:.1f} kg on it 50 mm out from the edge for a day. If it lets go, try another case or an acrylic glue made for polycarbonate.",
        f"Cut and bend the four brackets: two as drawn, two mirrored. The hinge holes are 3.2 mm, the small ones 1 mm. Bend a scrap of the same sheet first and check that the ear's hole lands {d['axis']:g} mm from the case's side. Round every edge with a file. Paint the outsides, not the glued or rubbing faces.",
        "Put the hinge together off the phones. On the rod, from each end inwards: cap nut, lower ear, washer, upper ear, spring washer, washer, and the tube in the middle. Tighten until the ears turn stiffly and evenly. This also holds the four brackets in line for gluing." +
        (" Then the stop rod through the lower ears' other holes, with its tube between them and a cap nut at each end." if d.get("stop") else ""),
        "With the phones in their cases, tape the hinge on dry. Open and close it, press every key, plug in a charger, and compare signal strength and Wi-Fi with what they were. Mark round the brackets with the case template, and push a needle through their small holes to mark the case's side.",
        "Take the phones and the hinge off. Drill the needle marks 1 mm through the case's side, slowly, and smooth both faces. Roughen the marked patches and the insides of the brackets, and wipe both with isopropyl alcohol. Wrap each phone in one layer of cling film and put it back, so that the case keeps its true shape and no glue can reach the phone.",
        f"Lay the two cases face to face with {d['apart']:g} mm of card between their rims. Glue the hinge on, filling the gap where the case's edge is round. Hold it with tape and light clamps, and leave it for the full cure at room temperature.",
        "Take the phones out again" + (", and the stop rod" if d.get("stop") else "") + ". Sew each pair of holes with two turns of the braided line, flat inside and knotted outside, with a drop of the same glue on the knot. The stitches hold the hinge if the glue ever lets go.",
        "Unwrap the phones, fit them, and stick on the rubber feet where the template shows. " + ("Put the stop rod back. " if d.get("stop") else "") + f"Set the nuts so that the upper half stays at 120 to {min(160, d['opens']):g} degrees (about {clamp:.0f} N of pull in the rod), then add a drop of threadlocker, away from the cases: Loctite's older sheets for 243 warn that it can crack such plastics." + (" The upper half must land on the stop tube at both ends at once." if d.get("stop") else ""),
        "Hold it upside down over a cushion and shake it: the case must keep the upper phone in. Use both phones for half an hour and read the battery temperature.",
        "To swap or repair a phone, press it out of its case. To undo everything, throw the two cases away and keep the hinge.",
    ]


# --- 1:1 templates ---------------------------------------------------------------------------------------------------------------------


def _bend_out(R: float = 1.0, k: float = 0.42) -> float:
    """What a 90 degree bend takes off the sum of the two outside lengths."""
    return 2 * (R + S) - math.pi / 2 * (R + k * S)


def templates(d: dict[str, Any]) -> list[dict[str, Any]]:
    """Each template as {name, title, lines: [(kind, [[x, y], ...], closed)], circles: [(x, y, r)], text: [(x, y, words)]}, millimetres, y up."""
    out = []
    for side in ("lower", "upper") if d["opened"] else ():
        p = d["phones"][side]
        w, h, r = p["w"] - 0.6, p["h"] - 0.6, max(p["corner"] - 0.3, 1)
        a = _starts(d, side) - 0.3 - (max(q["w"] for q in d["phones"].values()) - p["w"]) / 2
        a, b = a - 0.5, a + d["length"] + 0.5
        deep = LEG + 0.5
        # from the outer edge's port corner, round; seen from outside, the fold edge on top, a notch for each pair of brackets
        def arc(cx: float, cy: float, a0: int) -> list[list[float]]:
            return [[cx + r * math.cos(math.radians(a0 + i * 9)), cy + r * math.sin(math.radians(a0 + i * 9))] for i in range(11)]  # noqa: B023
        top = [[w - a, h], [w - a, h - deep], [w - b, h - deep], [w - b, h], [b, h], [b, h - deep], [a, h - deep], [a, h]]
        edge = arc(r, r, 180) + arc(w - r, r, 270) + arc(w - r, h - r, 0) + top + arc(r, h - r, 90)
        t: dict[str, Any] = {"name": f"cover_{side}", "title": f"{side} back cover, FR4 {d['cover']:g} mm, 1 off, seen from outside", "lines": [("cut", edge, True)], "circles": [],
                             "text": [(w / 2, h - 14, "fold edge, notches for the brackets"), (w / 2, 5, "outer edge, the side with the keys"), (w - 12, h / 2, "port end")]}
        c = p["camera"]
        if c:
            # seen from outside with the fold edge up and the keys below, the port end is on the right
            u0, u1, v0, v1 = p["w"] - 0.3 - c["x"] - c["w"] - 0.6, p["w"] - 0.3 - c["x"] + 0.6, c["y"] - 0.9, c["y"] + c["h"] + 0.3
            t["lines"].append(("cut", [[u0, v0], [u1, v0], [u1, v1], [u0, v1]], True))
        out.append(t)
    for side in () if d["opened"] else ("lower", "upper"):
        # where things go on a case: its back seen from outside, the fold edge up, the port end on the right
        half, p = d["halves"][side], d["phones"][side]
        w, h, r = half["w"], half["h"], p["corner"] + p["case"]["wall"]
        ring = [[cx + r * math.cos(math.radians(a0 + i * 9)), cy + r * math.sin(math.radians(a0 + i * 9))] for cx, cy, a0 in ((r, r, 180), (w - r, r, 270), (w - r, h - r, 0), (r, h - r, 90)) for i in range(11)]
        t = {"name": f"case_{side}", "title": f"{side} case, marking template: where the brackets and feet go, seen from outside", "lines": [("mark", ring, True)],
             "circles": [(w - x, y + h, FOOT_R, "mark") for x, y in half["feet"]], "text": [(w / 2, h - d["leg"] - 5, "fold edge: glue the brackets inside the boxes"), (w / 2, 3, "outer edge, the side with the keys"),
                                                                                       (w - 14, h / 2, "port end"), *[(w - x, h + y - 0.8, "foot") for x, y in half["feet"]]]}
        t["lines"] += [("mark", [[w - b, h], [w - b, h - d["leg"]], [w - a, h - d["leg"]], [w - a, h]], False) for a, b in _spans(d, side)]
        c = p["camera"]
        if c:
            u, v = w - p["case"]["wall"] - c["x"] - c["w"], p["case"]["wall"] + c["y"]
            t["lines"].append(("mark", [[u, v], [u + c["w"], v], [u + c["w"], v + c["h"]], [u, v + c["h"]]], True))
            t["text"].append((u + c["w"] / 2, v + c["h"] / 2, "camera"))
        out.append(t)
    g, bd = d["apart"] / 2, _bend_out()
    for side in ("lower", "upper"):
        T = d["halves"][side]["depth"]
        n, tall, foot = d["length"], T - 0.3 - bd / 2, d["leg"] + GLUE + S - bd / 2
        off = lambda y: -(y - GLUE - bd / 2)  # noqa: E731 - the ear lies to the left of its bend, its far side furthest
        ear = [[off(max(y, GLUE + bd / 2)), z + T - bd / 2] for y, z in _ear(d, side)]
        # the ear stays joined to the strip along its bend: cut round it, never along x = 0 there (a closed outline had it cut off)
        fold = [y for x, y in ear if abs(x) < 1e-6]
        y0, y1 = min(fold), max(fold)
        first = next(i for i in range(len(ear)) if abs(ear[i][0]) < 1e-6 and abs(ear[i - 1][0]) >= 1e-6)
        turned = ear[first:] + ear[:first]
        last = max(i for i, q in enumerate(turned[:len(fold)]) if abs(q[0]) < 1e-6)
        round_ear = [*turned[last:], turned[0]]
        side_cuts = [("cut", [[0.0, a], [0.0, b]], False) for a, b in (sorted((1.5, y0)), sorted((y1, tall))) if b - a > 0.005]
        t = {"name": f"bracket_{side}", "title": f"{side} hinge bracket, stainless {S:g} mm, 2 off: bend one as drawn and one mirrored",
             "lines": [("cut", [[1.5, 0.0], [0.0, 1.5], *[]], False), ("cut", [[0.0, tall], [n - bd / 2, tall], [n - bd / 2, -foot], [1.5, -foot], [1.5, 0.0]], False), ("cut", round_ear, False), *side_cuts,
                       ("bend", [[1.5, 0.0], [n - bd / 2, 0.0]], False), ("bend", [[0.0, max(y0, 1.5)], [0.0, min(y1, tall)]], False)],
             "circles": [(off(d["axis"]), g + T - bd / 2, SCREW_R + 0.1)],
             "text": [(n / 2, tall / 2 - 1 if d["opened"] else tall - 3, "against the phone's side" if d["opened"] else "against the case's side"), (n / 2, -foot / 2 - 1, "bend 90 inwards: goes under the frame" if d["opened"] else "bend 90 inwards: glued to the case's back"), (4, tall + 9, "ear: bend 90 outwards")]}
        if side == "lower" and d.get("stop"):
            t["circles"].append((off(d["stop"]["y"]), d["stop"]["z"] + T - bd / 2, SCREW_R + 0.1))
        if not d["opened"]:
            t["circles"] += [(x - bd / 2, S + GLUE + STITCH_UP - bd / 2, STITCH_HOLE) for x in _stitches(d)]
        out.append(t)
    return out


INK = {"cut": ('stroke="#d00000"', "0.8 0 0 RG [] 0 d "), "bend": ('stroke="#0040c0" stroke-dasharray="2 1.2"', "0 0.25 0.75 RG [6 3] 0 d "), "mark": ('stroke="#303030"', "0.2 0.2 0.2 RG [] 0 d ")}


def _key(t: dict[str, Any]) -> str:
    return "Do not cut: for marking only" if all(kind == "mark" for kind, _, _ in t["lines"]) else "Red cuts, blue bends"


def _svg(t: dict[str, Any]) -> str:
    pts = [q for _, line, _ in t["lines"] for q in line]
    x0, x1, y0, y1 = min(q[0] for q in pts) - 10, max(max(q[0] for q in pts), 55) + 10, min(q[1] for q in pts) - 16, max(q[1] for q in pts) + 16
    W, H = x1 - x0, y1 - y0
    X, Y = (lambda v: f"{v - x0:.3f}"), (lambda v: f"{y1 - v:.3f}")
    s = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{W:.2f}mm" height="{H:.2f}mm" viewBox="0 0 {W:.2f} {H:.2f}">', f"<title>{t['title']}</title>"]
    for kind, line, closed in t["lines"]:
        style = INK[kind][0]
        s.append(f'<path d="M {" L ".join(X(a) + " " + Y(b) for a, b in line)}{" Z" if closed else ""}" fill="none" stroke-width="0.15" {style}/>')
    s += [f'<circle cx="{X(a)}" cy="{Y(b)}" r="{r:.3f}" fill="none" stroke-width="0.15" {INK[(k or ["cut"])[0]][0]}/>' for a, b, r, *k in t["circles"]]
    s += [f'<text x="{X(a)}" y="{Y(b)}" font-size="2.6" font-family="sans-serif" text-anchor="middle">{w}</text>' for a, b, w in t["text"]]
    s += [f'<text x="{X(x0 + 5)}" y="{Y(y1 - 5)}" font-size="3" font-family="sans-serif">{t["title"]}</text>', f'<path d="M {X(x0 + 5)} {Y(y0 + 5)} h 50" stroke="black" stroke-width="0.3" fill="none"/>',
          f'<text x="{X(x0 + 57)}" y="{Y(y0 + 4)}" font-size="2.6" font-family="sans-serif">50 mm: check this with a ruler. {_key(t)}</text>', "</svg>"]
    return "\n".join(s)


def _plain(text: str) -> str:
    """Words as the PDF's one built-in font can set them: a letter it lacks becomes "?", and brackets are escaped."""
    return text.encode("latin-1", "replace").decode("latin-1").replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")


def _pdf(ts: list[dict[str, Any]]) -> bytes:
    """The same templates on A4 pages, one to a page, true size."""
    k = 72 / 25.4
    objs: list[bytes] = [b"<< /Type /Catalog /Pages 2 0 R >>", b"", b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>"]
    kids = []
    for t in ts:
        pts = [q for _, line, _ in t["lines"] for q in line]
        ox, oy = 148.5 - (min(q[0] for q in pts) + max(q[0] for q in pts)) / 2, 105 - (min(q[1] for q in pts) + max(q[1] for q in pts)) / 2
        P = lambda a, b: f"{(a + ox) * k:.3f} {(b + oy) * k:.3f}"  # noqa: E731, B023
        c = ["0.4 w"]
        for kind, line, closed in t["lines"]:
            c.append(INK[kind][1] + f"{P(*line[0])} m " + " ".join(f"{P(*q)} l" for q in line[1:]) + (" s" if closed else " S"))
        for a, b, r, *kind in t["circles"]:
            ring = [[a + r * math.cos(math.radians(i * 10)), b + r * math.sin(math.radians(i * 10))] for i in range(36)]
            c.append(f"{INK[(kind or ['cut'])[0]][1]}{P(*ring[0])} m " + " ".join(f"{P(*q)} l" for q in ring[1:]) + " s")
        words = [(a - len(w) * 0.6, b, w) for a, b, w in t["text"]]
        c += [f"BT /F 7 Tf {P(a, b)} Td ({_plain(w)}) Tj ET" for a, b, w in words]
        c.append(f"BT /F 11 Tf {15 * k:.2f} {195 * k:.2f} Td ({_plain(t['title'])}) Tj ET 0 0 0 RG [] 0 d 1 w {15 * k:.3f} {12 * k:.3f} m {65 * k:.3f} {12 * k:.3f} l S "
                 f"BT /F 9 Tf {68 * k:.2f} {11 * k:.2f} Td (50 mm: check this with a ruler. Print at 100 %, not fit to page. {_plain(_key(t))}.) Tj ET")
        body = "\n".join(c).encode("latin-1")
        n = len(objs) + 1
        objs += [b"<< /Length %d >>\nstream\n%s\nendstream" % (len(body), body),
                 b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 %.2f %.2f] /Contents %d 0 R /Resources << /Font << /F 3 0 R >> >> >>" % (297 * k, 210 * k, n)]
        kids.append(n + 1)
    objs[1] = b"<< /Type /Pages /Count %d /Kids [%s] >>" % (len(kids), b" ".join(b"%d 0 R" % n for n in kids))
    out, at = b"%PDF-1.4\n", []
    for i, o in enumerate(objs, 1):
        at.append(len(out))
        out += b"%d 0 obj\n%s\nendobj\n" % (i, o)
    x = len(out)
    return out + b"xref\n0 %d\n0000000000 65535 f \n" % (len(objs) + 1) + b"".join(b"%010d 00000 n \n" % a for a in at) + b"trailer << /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (len(objs) + 1, x)


def write_templates(d: dict[str, Any], out: Path) -> list[str]:
    ts = templates(d)
    for t in ts:
        (out / f"{t['name']}.svg").write_text(_svg(t), encoding="utf-8")
    (out / "templates_a4.pdf").write_bytes(_pdf(ts))
    return ["templates_a4.pdf", *[f"{t['name']}.svg" for t in ts]]


# --- solids ----------------------------------------------------------------------------------------------------------------------------

PAINT = {"body": (0.10, 0.105, 0.115), "glass": (0.008, 0.009, 0.012), "screen": (0.02, 0.03, 0.08), "cover": (0.075, 0.08, 0.085), "bracket": (0.09, 0.093, 0.10), "steel": (0.66, 0.67, 0.68), "bumper": (0.05, 0.05, 0.05), "lens": (0.01, 0.01, 0.015),
         "case": (0.085, 0.09, 0.10), "foot": (0.03, 0.03, 0.03)}


def build(got: dict[str, Any], out_dir: Path | str) -> list[str]:
    import cadquery as cq

    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    d = got["dims"]
    g, ax, n, first = d["apart"] / 2, d["axis"], d["length"], d["from_end"]
    LL, opened, leg = max(h["w"] for h in d["halves"].values()), d["opened"], d["leg"]
    stop = d.get("stop")

    def box(x0: float, x1: float, y0: float, y1: float, z0: float, z1: float, r: float = 0.0) -> Any:
        b = cq.Workplane("XY").box(x1 - x0, y1 - y0, z1 - z0, centered=False).translate((x0, y0, z0))
        return b.edges("|Z").fillet(r) if r else b

    def soft(solid: Any, pick: str, r: float) -> Any:
        for size in (r, r * 0.6, r * 0.3):
            try:
                made = solid.faces(pick).edges().fillet(size)
                if made.val().isValid():
                    return made
            except Exception:  # noqa: BLE001 - the geometry kernel raises its own types; looks must never stop a build
                continue
        return solid

    def disc(x0: float, x1: float, r: float, y: float = ax, z: float = g) -> Any:
        return cq.Workplane("YZ").center(y, z).circle(r).extrude(x1 - x0).translate((x0, 0, 0))

    def bracket(side: str, x: float) -> Any:
        """One bracket with its ear at x and its plate running to larger x."""
        T = d["halves"][side]["depth"]
        plate = box(x, x + n, GLUE, GLUE + S, -T, -0.3).union(box(x + 1.5, x + n, -leg, GLUE + S, -T, -T + S))
        ear = cq.Workplane("YZ").polyline([tuple(q) for q in _ear(d, side)]).close().extrude(S).translate((x, 0, 0))
        made = plate.union(ear).cut(disc(x - 1, x + S + 1, SCREW_R + 0.1))
        if side == "lower" and stop:
            made = made.cut(disc(x - 1, x + S + 1, SCREW_R + 0.1, stop["y"], stop["z"]))
        for along in () if opened else _stitches(d):
            made = made.cut(cq.Workplane("XZ").center(x + along, -T + S + GLUE + STITCH_UP).circle(STITCH_HOLE).extrude(-3))
        return made

    def shut_half(side: str) -> dict[str, Any]:
        p, h = d["phones"][side], d["halves"][side]
        c, W, H, T = p["case"], h["w"], h["h"], h["T"]
        off, wall, lip = (LL - W) / 2, c["wall"], c["lip"]
        x0, y0, top, low = off + wall, -H + wall, -lip, -lip - p["t"]
        x1, y1, r = x0 + p["w"], -wall, p["corner"]
        body = soft(soft(box(x0, x1, y0, y1, low, top, r), "<Z", 0.8), ">Z", 0.4)
        e = p["glass_edge"]
        glass = box(x0 + 0.9, x1 - 0.9, y0 + 0.9, y1 - 0.9, top - 0.5, top, r - 0.9)
        lit = box(x0 + e + 0.9, x1 - e - 0.9, y0 + e, y1 - e, top - 0.1, top, max(r - e, 1)).cut(cq.Workplane("XY").circle(1.9).extrude(0.1).translate((x1 - e - 6, y1 - e - 6, top - 0.1)))
        shell = soft(soft(box(off, off + W, -H, 0, -T, 0, r + wall), "<Z", 0.8), ">Z", 0.25).cut(box(x0, x1, y0, y1, low, top, r)).cut(box(x0 + 0.6, x1 - 0.6, y0 + 0.6, y1 - 0.6, top - 0.01, 1, r - 0.6))
        mid = (top + low) / 2
        for a, b in p["keys"]:  # the case is open over the keys and the port
            shell = shell.cut(box(x0 + a - 1.5, x0 + b + 1.5, -H - 1, y0 + 0.01, mid - 2.2, mid + 2.2))
            body = body.union(box(x0 + a, x0 + b, y0 - 0.4, y0 + 0.5, mid - 0.9, mid + 0.9))
        q = p["port"]
        slot = lambda a, b, w_, h_: box(a, b, y0 + q["at"] - w_ / 2, y0 + q["at"] + w_ / 2, mid - h_ / 2, mid + h_ / 2).edges("|X").fillet(h_ / 2 - 0.05)  # noqa: E731
        shell, body = shell.cut(slot(off - 1, x0 + 0.01, q["w"], min(q["h"], p["t"] - 0.4))), body.cut(slot(x0 - 1, x0 + 6, 9, 3.2))
        parts: dict[str, Any] = {}
        cam = p["camera"]
        if cam:
            at = (x0 + cam["x"], x0 + cam["x"] + cam["w"], y0 + cam["y"], y0 + cam["y"] + cam["h"])
            rc = min(cam["w"], cam["h"]) * 0.3
            shell = shell.cut(box(at[0] - 0.8, at[1] + 0.8, at[2] - 0.8, at[3] + 0.8, -T - 1, low + 0.01, rc + 0.8))
            island = soft(box(*at, low - cam["t"], low, rc), "<Z", 0.5)
            size = min(cam["w"], cam["h"]) * 0.2
            for i, f in enumerate((0.3, 0.7), 1):
                lens = cq.Workplane("XY").circle(size).extrude(0.4).translate((at[0] + cam["w"] * f, at[2] + cam["h"] * 0.35, low - cam["t"]))
                island = island.cut(lens)
                parts[f"lens{i}_{side}"] = lens
            body = body.union(island)
        inner = _starts(d, side)
        for i, flip in enumerate((False, True), 1):
            b = bracket(side, inner)
            parts[f"bracket_{side}_{i}"] = b.mirror("YZ").translate((LL, 0, 0)) if flip else b
            # the glue under it, drawn because it is what holds the hinge
            pad = box(inner + 1.5, inner + n, -leg, -1.0, -T - GLUE, -T)
            parts[f"border{i}_{side}"] = pad.mirror("YZ").translate((LL, 0, 0)) if flip else pad
        for i, (x, y) in enumerate(h["feet"], 1):
            parts[f"foot_{i}_{side}"] = cq.Workplane("XY").circle(FOOT_R).extrude(h["foot"]).translate((off + x, y, -T - h["foot"]))
        parts.update({f"body_{side}": body.cut(glass), f"glass_{side}": glass.cut(lit), f"screen_{side}": lit, f"case_{side}": shell})
        return parts

    def half(side: str) -> dict[str, Any]:
        p, T = d["phones"][side], d["halves"][side]["T"]
        x0, x1, h = (LL - p["w"]) / 2, (LL + p["w"]) / 2, p["h"]
        left = -(p["t"] - p["back"])
        body = soft(soft(box(x0, x1, -h, 0, left, 0, p["corner"]), "<Z", 1.0), ">Z", 0.6)
        e = p["glass_edge"]
        glass = box(x0 + 0.9, x1 - 0.9, -h + 0.9, -0.9, -0.5, 0, p["corner"] - 0.9)
        lit = box(x0 + e + 0.9, x1 - e - 0.9, -h + e, -e, -0.1, 0, max(p["corner"] - e, 1)).cut(cq.Workplane("XY").circle(1.9).extrude(0.1).translate((x1 - e - 6, -e - 6, -0.1)))
        for a, b in p["keys"]:
            body = body.union(box(x0 + a, x0 + b, -h - 0.4, -h + 0.5, left * 0.62, left * 0.34))
        q = p["port"]
        body = body.cut(box(x0 - 1, x0 + 6, -h + q["at"] - 4.5, -h + q["at"] + 4.5, left / 2 - 1.6, left / 2 + 1.6).edges("|X").fillet(1.55))
        rim = box(x0 + 0.6, x1 - 0.6, -h + 0.6, -0.6, left - d["room"], left, p["corner"] - 0.6).cut(box(x0 + 2.6, x1 - 2.6, -h + 2.6, -2.6, left - 9, left + 9, p["corner"] - 2.6))
        cover = soft(box(x0 + 0.3, x1 - 0.3, -h + 0.3, -0.3, -T, -T + d["cover"], p["corner"] - 0.3), "<Z", 0.3)
        parts: dict[str, Any] = {}
        inner = _starts(d, side)
        for i, (a, flip) in enumerate(((inner, False), (inner, True)), 1):
            b = bracket(side, a)
            room = box(inner - 0.5, inner + n + 0.5, -LEG - 0.5, 1, -T - 1, left + 0.001)
            if flip:
                b, room = (s.mirror("YZ").translate((LL, 0, 0)) for s in (b, room))
            cover, rim = cover.cut(room), rim.cut(room)
            parts[f"bracket_{side}_{i}"] = b
        c = p["camera"]
        if c:
            at = (x0 + c["x"], x0 + c["x"] + c["w"], -h + c["y"], -h + c["y"] + c["h"])
            cover = cover.cut(box(at[0] - 0.6, at[1] + 0.6, at[2] - 0.6, at[3] + 0.6, -T - 1, left, 5))
            island = soft(box(*at, -p["t"] - c["t"], left, min(c["w"], c["h"]) * 0.3), "<Z", 0.6)
            size = min(c["w"], c["h"]) * 0.2
            for i, f in enumerate((0.3, 0.7), 1):
                lens = cq.Workplane("XY").circle(size).extrude(0.4).translate((at[0] + c["w"] * f, at[2] + c["h"] * 0.35, -p["t"] - c["t"]))
                island = island.cut(lens)
                parts[f"lens{i}_{side}"] = lens
            body = body.union(island)
        parts.update({f"body_{side}": body.cut(glass), f"glass_{side}": glass.cut(lit), f"screen_{side}": lit, f"cover_{side}": cover})
        parts.update({f"border{i}_{side}": cq.Workplane(obj=piece) for i, piece in enumerate(rim.solids().vals(), 1)})
        if side == "upper":  # over the lower one, screen down: turned end for end about its short side, so its keys face outwards too
            parts = over(parts)
        return parts

    def over(parts: dict[str, Any]) -> dict[str, Any]:
        return {k: v.rotate((0, 0, 0), (0, 1, 0), 180).translate((LL, 0, 2 * g)) for k, v in parts.items()}

    made = {side: half(side) for side in ("lower", "upper")} if opened else {"lower": shut_half("lower"), "upper": over(shut_half("upper"))}
    hole = disc(-1, LL + 1, SCREW_R)
    past = NUT_H + 0.5 if opened else CAP_IN
    hardware = {"hinge_rod": disc(first - past, LL - first + past, SCREW_R)}
    at = first + 2 * S + 3 * WASHER
    hardware["hinge_tube_rod"] = disc(at, LL - at, TUBE_R if opened else SHUT_TUBE_R).cut(hole)
    for i, flip in enumerate((False, True), 1):
        some = {f"washer_{k}": disc(first + a, first + a + WASHER, q).cut(hole) for k, (a, q) in enumerate(((S, 3.5), (2 * S + WASHER, 3.3), (2 * S + 2 * WASHER, 3.5)), 1)}
        some["nut"] = cq.Workplane("YZ").center(ax, g).polygon(6, NUT_AF / math.cos(math.pi / 6)).extrude(NUT_H).translate((first - NUT_H, 0, 0)).cut(hole)
        if not opened:  # a dome over the rod's end
            q, tip, end = NUT_AF / 2 - 0.05, first - CAP_H, first - 2.4
            dome = cq.Workplane("XY").moveTo(tip, 0).threePointArc((tip + q * (1 - math.sqrt(0.5)), q * math.sqrt(0.5)), (tip + q, q)).lineTo(end, q).lineTo(end, 0).close().revolve(360, (0, 0, 0), (1, 0, 0)).translate((0, ax, g))
            hexagon = cq.Workplane("YZ").center(ax, g).polygon(6, NUT_AF / math.cos(math.pi / 6)).extrude(2.4).translate((first - 2.4, 0, 0))
            some["nut"] = hexagon.union(dome).cut(disc(first - CAP_IN, first + 1, SCREW_R))
        if stop:
            some["stop_nut"] = some["nut"].translate((0, stop["y"] - ax, stop["z"] - g))
        for name, solid in some.items():
            hardware[f"hinge_{i}_{name}"] = solid.mirror("YZ").translate((LL, 0, 0)) if flip else solid
    if stop:
        hardware["stop_rod"] = hardware["hinge_rod"].translate((0, stop["y"] - ax, stop["z"] - g))
        hardware["stop_tube"] = disc(first + S, LL - first - S, STOP_R, stop["y"], stop["z"]).cut(disc(-1, LL + 1, SCREW_R, stop["y"], stop["z"]))
    low = d["phones"]["lower"]
    for i, (fx, y) in enumerate(() if not opened else ((0.12, -low["h"] + 1.4), (0.88, -low["h"] + 1.4), (0.12, -1.4), (0.88, -1.4)), 1):
        hardware[f"bumper_{i}"] = cq.Workplane("XY").circle(1.2).extrude(2 * g).translate((LL * fx, y, 0))

    def paint(name: str) -> tuple[float, float, float]:
        kind = name.split("_")[0]
        return PAINT["bumper"] if kind.startswith(("border", "bumper")) else PAINT["lens"] if kind.startswith("lens") else PAINT.get(kind, PAINT["steel"])

    files = []
    widest = d["opens"] - 0.2 if stop else 160.0
    for f, deg, turns in (("deck_assembly.step", 0.0, ()), ("deck_open.step", min(135.0, widest), ()), ("deck_wide.step", widest, ()), ("deck_book.step", min(125.0, widest), (((0, 1, 0), -90.0),))):
        asm = cq.Assembly(name=f[:-5])
        for name, solid in {**made["lower"], **hardware, **made["upper"]}.items():
            if name in made["upper"] and deg:
                solid = solid.rotate((0, ax, g), (1, ax, g), -deg)
            for axis_, turn in turns:
                solid = solid.rotate((0, 0, 0), axis_, turn)
            asm.add(solid, name=name, color=cq.Color(*paint(name)))
        asm.export(str(out / f)) if hasattr(asm, "export") else asm.save(str(out / f))
        files.append(f)
    for name in ("cover_lower", "bracket_lower_1", "bracket_upper_1") if opened else ("bracket_lower_1", "bracket_upper_1"):
        solid = made["lower" if "lower" in name else "upper"][name]
        if solid.solids().size() != 1:
            got["problems"].append(f"{name} came out in {solid.solids().size()} pieces")
        cq.exporters.export(solid, str(out / f"{name}.step"))
        files.append(f"{name}.step")
    return files


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--spec", type=Path, required=True)
    ap.add_argument("--out", type=Path, required=True)
    ns = ap.parse_args(argv)
    try:
        got = design(json.loads(ns.spec.read_text(encoding="utf-8")))
    except CaseError as exc:
        print(json.dumps({"schema": SCHEMA, "ok": False, "problems": [str(exc)], "files": [], "claim_boundary": BOUNDARY}))
        return 0
    got["files"] = []
    if got["ok"]:
        got["files"] = build(got, ns.out) + write_templates(got["dims"], ns.out)
    got["ok"] = not got["problems"]
    got.pop("dims")
    print(json.dumps(got))
    return 0


if __name__ == "__main__":
    sys.exit(main())
