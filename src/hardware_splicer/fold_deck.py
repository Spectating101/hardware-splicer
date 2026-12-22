"""Two opened phones joined into one folding machine, Nintendo DS style: two rigid screens on an ordinary friction hinge, nothing printed.

    python -m hardware_splicer.fold_deck --spec spec.json --out DIR

Each phone keeps its screen, frame, board and battery together; only the back cover comes off. In its place goes a flat sheet of
FR4 fibreglass, held off the battery by a foam border. Along the fold each frame gets two small brackets of 1 mm sheet, glued round its
edge, and the brackets of the two halves meet on one M3 rod with spring washers: plates pressed together by a spring, which is what
a bought friction hinge has inside. A 6 mm tube on the rod keeps the two ends apart and in line, fills the gap and looks like the DS's
hinge barrel. How tight the end nuts are sets how firmly the lid stays. Nothing is drilled into a phone.

The left (upper) phone goes in upside down, so that both phones' keys face outwards; Android turns the picture round.

Frame of one half, millimetres: x along the fold, y from the outer edge (-h) to the phone's side at the fold (0), z = 0 at the screen,
the phone below. The hinge axis lies behind the fold, halfway between the closed screens. ``design`` is arithmetic and writes the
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
SPEC_HELP = (
    "{lower: PHONE, upper: PHONE, cover?: 0.8, room?: 0.75, screens_apart?: 0.5, axis?: 5, bracket?: {length?: 45, from_end?: 14}, assumed?: [text, ...]}. PHONE is "
    "{name, w, h, t, mass_g?, corner?, keys?: [[from, to], ...], port?: {at, w?, h?}, glass_edge?, back?: 0.8, battery_t?: 4.2, camera?: {x, y, w, h, t}}: w its long side, h its "
    "short side, t its thickness without the camera bump, back the thickness of the back cover and its glue that come off, battery_t the battery's own thickness. x runs along the long "
    "side from the end with the charging port, y across from the long side with the keys. Give camera only to keep the rear cameras and cut a window for them; left out, they are taken "
    "off so that the cover is flat. cover is the FR4 sheet, room the space between battery and cover, screens_apart the gap the bumpers keep, axis how far behind the phones the hinge "
    "turns. assumed lists what was estimated rather than measured; it comes back with the result.")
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
FRICTION = 0.15    # steel on steel, the low end
FR4 = (22000.0, 1.85)      # MPa, g/cm3
STEEL_G = 7.9
BOND = 1.0         # MPa counted on for epoxy on a cleaned, roughened frame in peel; the makers' figures for shear on metal are over ten times this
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


def _sections(d: dict[str, Any]) -> list[dict[str, Any]]:
    """The hinge's cross-sections as ``clamshell_hinge`` takes them: at the lower half's ear, and at the upper half's."""
    from shapely.geometry import Polygon, box
    from shapely.ops import unary_union

    g = d["apart"] / 2
    out = []
    for name, with_ear in (("at the lower brackets", "lower"), ("at the upper brackets", "upper")):
        row: dict[str, Any] = {"axis": [d["axis"], g], "open_deg": [0, d["opens"]], "step_deg": 2.0}
        for side in ("lower", "upper"):
            p, T = d["phones"][side], d["halves"][side]["T"]
            parts = [box(-p["h"], -T, 0, 0), box(-LEG, -T, GLUE + S, -T + S), box(-0.1, -T, GLUE + S, -0.3)]
            if side == with_ear:
                parts.append(Polygon(_eye(d["axis"], g, T, False)).buffer(0))
            shape = unary_union(parts).buffer(0.01).buffer(-0.01)
            pts = [[round(y, 3), round(z, 3)] for y, z in shape.exterior.coords[:-1]]
            row[side] = {"outline": pts if side == "lower" else [[y, round(2 * g - z, 3)] for y, z in pts]}
        out.append({"name": name, "spec": row})
    return out


def design(spec: dict[str, Any]) -> dict[str, Any]:
    if not isinstance(spec, dict):
        raise CaseError(f"spec: {SPEC_HELP}")
    phones = {}
    for k in ("lower", "upper"):
        phones[k] = _phone(spec.get(k), k)
        phones[k]["back"] = _n(spec[k], "back", k, 0.8, 0.3, 3)
        phones[k]["battery_t"] = _n(spec[k], "battery_t", k, 4.2, 2, 8)
    cover, room = _n(spec, "cover", "spec", 0.8, 0.5, 2), _n(spec, "room", "spec", 0.75, 0.2, 3)
    apart, axis = _n(spec, "screens_apart", "spec", 0.5, 0.3, 4), _n(spec, "axis", "spec", 5.0, 5.0, 12)
    br = spec.get("bracket") if isinstance(spec.get("bracket"), dict) else {}
    length, from_end = _n(br, "length", "bracket", 45, 25, 80), _n(br, "from_end", "bracket", 14, 8, 60)
    L = min(p["w"] for p in phones.values())
    problems: list[str] = []
    if 2 * (from_end + length + 2 * S) > L:
        problems.append(f"bracket: two of {length:g} mm, {from_end:g} mm from each end, do not fit along {L:g} mm")
    halves = {}
    for k, p in phones.items():
        T = p["t"] - p["back"] + room + cover
        bump = max(0.0, p["camera"]["t"] - (T - p["t"])) if p["camera"] else 0.0
        sheet = p["w"] * p["h"] * cover / 1000 * FR4[1]
        plates = 2 * (length * (T - 0.3 + LEG + S) + 90) * S / 1000 * STEEL_G
        halves[k] = {"T": T, "bump": bump, "mass_g": p["mass_g"] + sheet + plates}
    if min(h["T"] for h in halves.values()) + apart / 2 < R_FOOT + 0.1:
        problems.append(f"the brackets' feet reach {R_FOOT:g} mm from the hinge, below a half this thin: raise room or cover by {R_FOOT + 0.1 - apart / 2 - min(h['T'] for h in halves.values()):.1f} mm")
    deep = max(p["h"] for p in phones.values()) + axis + max(R_EYE, R_FOOT * math.cos(math.radians(FOOT_FROM)))
    thick = sum(h["T"] for h in halves.values()) + apart
    bumps = sum(h["bump"] for h in halves.values())
    dims: dict[str, Any] = {"phones": phones, "halves": halves, "cover": cover, "room": room, "apart": apart, "axis": axis, "L": L, "length": length, "from_end": from_end, "opens": 165}
    lever = {k: axis + p["h"] / 2 for k, p in phones.items()}
    torque = halves["upper"]["mass_g"] / 1000 * 9.81 * lever["upper"] / 1000  # N m, the lid level
    each = 1.5 * torque / 2
    clamp = each / (FRICTION * 0.5 * (SCREW_R + 0.1 + 3.5) / 1000)
    bond = 6 * each * 1000 / (length * min(h["T"] - 0.3 for h in halves.values()) ** 2)
    # (one rubbing face at each end: the tube and the spring washers turn with the upper half)
    ear = 5 * (axis - S - GLUE) / (2 * R_EYE * S ** 2 / 6)  # a 10 N push along the fold, half to each hinge, bends the ears sideways
    tap = {}
    for deg in (120, 140, 160):
        back = lever["upper"] * math.cos(math.radians(180 - deg)) * halves["upper"]["mass_g"]
        tap[deg] = (lever["lower"] * halves["lower"]["mass_g"] - back) / 1000 * 9.81 / (lever["upper"] + halves["lower"]["T"] * math.sin(math.radians(180 - deg)))
    span = max(p["h"] for p in phones.values()) - 4
    sag = 0.0056 * 10 * span ** 2 / (FR4[0] * cover ** 3 / (12 * (1 - 0.14 ** 2)))
    swell = SWELL * max(p["battery_t"] for p in phones.values())
    closed = [round(max(p["w"] for p in phones.values()), 1), round(deep, 1), round(thick, 1)]
    swing: dict[str, Any] = {"id": "opens_clear", "status": "unknown", "detail": "shapely is not installed here, so the swing was not worked out"}
    hinge = None
    try:
        from .clamshell_hinge import check

        rows = _sections(dims)
        hinge = rows[1]["spec"]
        reps = [(r["name"], check(r["spec"])) for r in rows]
        bad = [f"{n}: {p}" for n, r in reps for p in r["problems"]]
        swing = {"id": "opens_clear", "status": "fail" if bad else "pass", "detail": "; ".join(bad) or f"nothing touches from shut to {dims['opens']} degrees, at the lower brackets or the upper"}
    except ImportError:
        pass
    checks = [
        {"id": "size", "status": "pass", "detail": f"closed {closed[0]:g} x {closed[1]:g} x {closed[2]:g} mm" + (f", {thick + bumps:.1f} mm over the cameras" if bumps else "") +
         f"; as they left the factory the two phones alone make {sum(p['t'] for p in phones.values()):.1f} mm"},
        swing,
        {"id": "lid_stays", "status": "pass" if clamp <= 400 else "fail", "detail": f"the upper half needs {torque * 1000:.0f} mN m to stay level; with half as much again, the two end nuts must press with about {clamp:.0f} N, which M3 does easily. "
         "The spring washers keep the pressure as the plates wear in"},
        {"id": "stands", "status": "pass" if tap[140] > 0.1 else "fail", "detail": "on a table, a push at the middle of the upper screen tips it over backwards from " + ", ".join(f"{v:.2f} N at {k} degrees" for k, v in tap.items()) +
         ": it stands by itself, but hold it in the hand to press the upper screen hard"},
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


def _starts(d: dict[str, Any], side: str) -> float:
    """Where a half's brackets begin, from the end of the longer phone: the upper ones sit inside the lower."""
    return d["from_end"] + (0 if side == "lower" else S + WASHER)


def tube_length(d: dict[str, Any]) -> float:
    return max(p["w"] for p in d["phones"].values()) - 2 * (d["from_end"] + 2 * S + 3 * WASHER)


def rod_length(d: dict[str, Any]) -> float:
    return max(p["w"] for p in d["phones"].values()) - 2 * (d["from_end"] - NUT_H - 0.5)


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


# --- 1:1 templates ---------------------------------------------------------------------------------------------------------------------


def _bend_out(R: float = 1.0, k: float = 0.42) -> float:
    """What a 90 degree bend takes off the sum of the two outside lengths."""
    return 2 * (R + S) - math.pi / 2 * (R + k * S)


def templates(d: dict[str, Any]) -> list[dict[str, Any]]:
    """Each template as {name, title, lines: [(kind, [[x, y], ...], closed)], circles: [(x, y, r)], text: [(x, y, words)]}, millimetres, y up."""
    out = []
    for side in ("lower", "upper"):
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
    g, bd = d["apart"] / 2, _bend_out()
    for side in ("lower", "upper"):
        T = d["halves"][side]["T"]
        n, tall, foot = d["length"], T - 0.3 - bd / 2, LEG + GLUE + S - bd / 2
        off = lambda y: -(y - GLUE - bd / 2)  # noqa: E731 - the ear lies to the left of its bend, its far side furthest
        ear = [[off(max(y, GLUE + bd / 2)), z + T - bd / 2] for y, z in _eye(d["axis"], g, T, False)]
        t = {"name": f"bracket_{side}", "title": f"{side} hinge bracket, stainless {S:g} mm, 2 off: bend one as drawn and one mirrored",
             "lines": [("cut", [[1.5, 0.0], [0.0, 1.5], *[]], False), ("cut", [[0.0, tall], [n - bd / 2, tall], [n - bd / 2, -foot], [1.5, -foot], [1.5, 0.0]], False), ("cut", ear, True),
                       ("bend", [[1.5, 0.0], [n - bd / 2, 0.0]], False), ("bend", [[0.0, 1.5], [0.0, tall]], False)],
             "circles": [(off(d["axis"]), g + T - bd / 2, SCREW_R + 0.1)],
             "text": [(n / 2, tall / 2 - 1, "against the phone's side"), (n / 2, -foot / 2 - 1, "bend 90 inwards: goes under the frame"), (4, tall + 9, "ear: bend 90 outwards")]}
        out.append(t)
    return out


def _svg(t: dict[str, Any]) -> str:
    pts = [q for _, line, _ in t["lines"] for q in line]
    x0, x1, y0, y1 = min(q[0] for q in pts) - 10, max(max(q[0] for q in pts), 55) + 10, min(q[1] for q in pts) - 16, max(q[1] for q in pts) + 16
    W, H = x1 - x0, y1 - y0
    X, Y = (lambda v: f"{v - x0:.3f}"), (lambda v: f"{y1 - v:.3f}")
    s = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{W:.2f}mm" height="{H:.2f}mm" viewBox="0 0 {W:.2f} {H:.2f}">', f"<title>{t['title']}</title>"]
    for kind, line, closed in t["lines"]:
        style = 'stroke="#d00000"' if kind == "cut" else 'stroke="#0040c0" stroke-dasharray="2 1.2"'
        s.append(f'<path d="M {" L ".join(X(a) + " " + Y(b) for a, b in line)}{" Z" if closed else ""}" fill="none" stroke-width="0.15" {style}/>')
    s += [f'<circle cx="{X(a)}" cy="{Y(b)}" r="{r:.3f}" fill="none" stroke-width="0.15" stroke="#d00000"/>' for a, b, r in t["circles"]]
    s += [f'<text x="{X(a)}" y="{Y(b)}" font-size="2.6" font-family="sans-serif" text-anchor="middle">{w}</text>' for a, b, w in t["text"]]
    s += [f'<text x="{X(x0 + 5)}" y="{Y(y1 - 5)}" font-size="3" font-family="sans-serif">{t["title"]}</text>', f'<path d="M {X(x0 + 5)} {Y(y0 + 5)} h 50" stroke="black" stroke-width="0.3" fill="none"/>',
          f'<text x="{X(x0 + 57)}" y="{Y(y0 + 4)}" font-size="2.6" font-family="sans-serif">50 mm: check this with a ruler. Red cuts, blue bends</text>', "</svg>"]
    return "\n".join(s)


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
            c.append(("0.8 0 0 RG [] 0 d " if kind == "cut" else "0 0.25 0.75 RG [6 3] 0 d ") + f"{P(*line[0])} m " + " ".join(f"{P(*q)} l" for q in line[1:]) + (" s" if closed else " S"))
        for a, b, r in t["circles"]:
            ring = [[a + r * math.cos(math.radians(i * 10)), b + r * math.sin(math.radians(i * 10))] for i in range(36)]
            c.append(f"0.8 0 0 RG [] 0 d {P(*ring[0])} m " + " ".join(f"{P(*q)} l" for q in ring[1:]) + " s")
        words = [(a - len(w) * 0.6, b, w) for a, b, w in t["text"]]
        c += [f"BT /F 7 Tf {P(a, b)} Td ({w}) Tj ET" for a, b, w in words]
        c.append(f"BT /F 11 Tf {15 * k:.2f} {195 * k:.2f} Td ({t['title']}) Tj ET 0 0 0 RG [] 0 d 1 w {15 * k:.3f} {12 * k:.3f} m {65 * k:.3f} {12 * k:.3f} l S "
                 f"BT /F 9 Tf {68 * k:.2f} {11 * k:.2f} Td (50 mm: check this with a ruler. Print at 100 %, not fit to page. Red cuts, blue bends.) Tj ET")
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

PAINT = {"body": (0.10, 0.105, 0.115), "glass": (0.008, 0.009, 0.012), "screen": (0.02, 0.03, 0.08), "cover": (0.075, 0.08, 0.085), "bracket": (0.09, 0.093, 0.10), "steel": (0.66, 0.67, 0.68), "bumper": (0.05, 0.05, 0.05), "lens": (0.01, 0.01, 0.015)}


def build(got: dict[str, Any], out_dir: Path | str) -> list[str]:
    import cadquery as cq

    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    d = got["dims"]
    g, ax, n, first = d["apart"] / 2, d["axis"], d["length"], d["from_end"]
    LL = max(p["w"] for p in d["phones"].values())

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

    def disc(x0: float, x1: float, r: float) -> Any:
        return cq.Workplane("YZ").center(ax, g).circle(r).extrude(x1 - x0).translate((x0, 0, 0))

    def bracket(T: float, x: float) -> Any:
        """One bracket with its ear at x and its plate running to larger x."""
        plate = box(x, x + n, GLUE, GLUE + S, -T, -0.3).union(box(x + 1.5, x + n, -LEG, GLUE + S, -T, -T + S))
        ear = cq.Workplane("YZ").polyline([tuple(q) for q in _eye(ax, g, T, False)]).close().extrude(S).translate((x, 0, 0))
        return plate.union(ear).cut(disc(x - 1, x + S + 1, SCREW_R + 0.1))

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
            b = bracket(T, a)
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
            parts = {k: v.rotate((0, 0, 0), (0, 1, 0), 180).translate((LL, 0, 2 * g)) for k, v in parts.items()}
        return parts

    made = {side: half(side) for side in ("lower", "upper")}
    hole = disc(-1, LL + 1, SCREW_R)
    hardware = {"hinge_rod": disc(first - NUT_H - 0.5, LL - first + NUT_H + 0.5, SCREW_R)}
    at = first + 2 * S + 3 * WASHER
    hardware["hinge_tube_rod"] = disc(at, LL - at, TUBE_R).cut(hole)
    for i, flip in enumerate((False, True), 1):
        some = {f"washer_{k}": disc(first + a, first + a + WASHER, q).cut(hole) for k, (a, q) in enumerate(((S, 3.5), (2 * S + WASHER, 3.3), (2 * S + 2 * WASHER, 3.5)), 1)}
        some["nut"] = cq.Workplane("YZ").center(ax, g).polygon(6, NUT_AF / math.cos(math.pi / 6)).extrude(NUT_H).translate((first - NUT_H, 0, 0)).cut(hole)
        for name, solid in some.items():
            hardware[f"hinge_{i}_{name}"] = solid.mirror("YZ").translate((LL, 0, 0)) if flip else solid
    low = d["phones"]["lower"]
    for i, (fx, y) in enumerate(((0.12, -low["h"] + 1.4), (0.88, -low["h"] + 1.4), (0.12, -1.4), (0.88, -1.4)), 1):
        hardware[f"bumper_{i}"] = cq.Workplane("XY").circle(1.2).extrude(2 * g).translate((LL * fx, y, 0))

    def paint(name: str) -> tuple[float, float, float]:
        kind = name.split("_")[0]
        return PAINT["bumper"] if kind.startswith(("border", "bumper")) else PAINT["lens"] if kind.startswith("lens") else PAINT.get(kind, PAINT["steel"])

    files = []
    for f, deg, turns in (("deck_assembly.step", 0.0, ()), ("deck_open.step", 135.0, ()), ("deck_wide.step", 160.0, ()), ("deck_book.step", 125.0, (((0, 1, 0), -90.0),))):
        asm = cq.Assembly(name=f[:-5])
        for name, solid in {**made["lower"], **hardware, **made["upper"]}.items():
            if name in made["upper"] and deg:
                solid = solid.rotate((0, ax, g), (1, ax, g), -deg)
            for axis_, turn in turns:
                solid = solid.rotate((0, 0, 0), axis_, turn)
            asm.add(solid, name=name, color=cq.Color(*paint(name)))
        asm.export(str(out / f)) if hasattr(asm, "export") else asm.save(str(out / f))
        files.append(f)
    for name in ("cover_lower", "bracket_lower_1", "bracket_upper_1"):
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
