"""Printable clamshell case around two flat devices (phones, tablets, bare displays), with controls beside the lower one.

    python -m hardware_splicer.clamshell_case --spec spec.json --out DIR

Give it what the two devices measure and which controls go in the strip in front of the lower one. It makes the four
printed halves (base, base deck, lid, lid deck), the friction hinge, the button caps, and an assembly with the devices and
boards in place. Everything follows from the measurements, so a different phone is a new run, not a new design.

Frame, closed, millimetres: x from the left edge to the right, y from the front to the hinge at the back, z up. The lower
device lies screen up, the upper one screen down, both landscape.

``design`` works out every dimension and check without CAD; ``build`` (needs CadQuery) writes the solids. Checks: the
closed size, that everything in the strip fits and stays apart, that the open machine does not tip over backwards, how
tight the hinge screws must be for the lid to stay where it is left, and the wires' path round the hinge
(``clamshell_hinge``'s spec comes with the result).
"""
from __future__ import annotations

import argparse
import json
import math
import sys
from pathlib import Path
from typing import Any

SCHEMA = "hardware_splicer.clamshell_case.v1"
BOUNDARY = ("Geometry and arithmetic from the measurements given. Nothing was printed, assembled or dropped; print one hinge "
            "knuckle and one button first and try them.")
G_PER_CM3 = 1.27        # PETG
FRICTION = 0.2          # a steel washer on printed PETG; the low end, so the screw force errs high
SPEC_HELP = (
    "{base: {device: {name, w, h, t, edge?: 4, bump?: {x, y, w, h, t}, power_key_x?}}, lid: {device: {...}}, controls_depth: 36, "
    "controls: [{name, kind: 'button' | 'dpad' | 'stick' | 'shoulder', x, y, d? | size?}], boards?: [{name, w, h, t, x, y, z?}], "
    "openings?: [{name, half: 'base' | 'lid', side: 'left' | 'right' | 'front' | 'back', at, z, w, h}], wall?: 2, deck?: 2, closed_gap?: 2.5, "
    "plug_room?: 12, back_room?: 11, open_deg?: 160, wires?: {od_mm: 1.3, count: 6}, max_mm?: [L, D, H]}. A device is given landscape: w along "
    "the hinge, h across, t thick without the camera bump; edge is how far the case may cover its glass all round; bump is the camera "
    "bump seen from the screen side, x and y from the device's left and front edge in the machine, t how far it stands out; power_key_x is where "
    "the power key sits along the long edge that faces the hinge, for a push rod through the back. Controls' x and y are from the inside left and "
    "front of the strip to their centre; 'shoulder' sits in the back wall and takes x only. Boards lie on the floor of the strip unless z is given.")


class CaseError(ValueError):
    pass


def _n(d: dict[str, Any], key: str, at: str, default: float | None = None, lo: float = 0.0, hi: float = 500.0) -> float:
    v = d.get(key, default)
    if isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v) or not lo <= v <= hi:
        raise CaseError(f"{at}.{key}: a number from {lo:g} to {hi:g}, got {v!r}")
    return float(v)


def _device(half: Any, at: str) -> dict[str, Any]:
    d = half.get("device") if isinstance(half, dict) else None
    if not isinstance(d, dict):
        raise CaseError(f"{at}.device: {{name, w, h, t}}")
    out = {"name": str(d.get("name") or at), "w": _n(d, "w", at, lo=40, hi=300), "h": _n(d, "h", at, lo=30, hi=200), "t": _n(d, "t", at, lo=2, hi=30),
           "edge": _n(d, "edge", at, 4.0, 1.0, 20), "mass_g": _n(d, "mass_g", at, 180.0, 1, 2000)}
    if out["w"] < out["h"]:
        raise CaseError(f"{at}.device: give it landscape, w ({out['w']:g}) at least h ({out['h']:g})")
    b = d.get("bump")
    out["bump"] = {k: _n(b, k, f"{at}.bump", lo=0) for k in ("x", "y", "w", "h", "t")} if isinstance(b, dict) else None
    out["power_key_x"] = _n(d, "power_key_x", at, lo=0, hi=out["w"]) if d.get("power_key_x") is not None else None
    return out


def _overlap(a: tuple[float, float, float, float], b: tuple[float, float, float, float], gap: float) -> bool:
    return a[0] < b[1] + gap and b[0] < a[1] + gap and a[2] < b[3] + gap and b[2] < a[3] + gap


SWITCH = 6.0        # a 6 x 6 mm tactile switch
SWITCH_H = 5.0      # its height over the board, actuator included
PCB_T = 1.6
CLEAR = 0.4         # round a device
CAP_GAP = 0.3       # round a button cap
FLANGE = 1.0
KNUCKLE = 7.0
WASHER = 0.5
BOSS_R = 3.0
RISE = 1.5          # a cap stands this far above the deck


def design(spec: dict[str, Any]) -> dict[str, Any]:
    if not isinstance(spec, dict):
        raise CaseError(f"spec: {SPEC_HELP}")
    low, up = _device(spec.get("base"), "base"), _device(spec.get("lid"), "lid")
    wall, deck = _n(spec, "wall", "spec", 2.0, 1.5, 6), _n(spec, "deck", "spec", 2.0, 1.5, 6)
    gap = _n(spec, "closed_gap", "spec", 2.5, 1.0, 12)
    strip = _n(spec, "controls_depth", "spec", 36.0, 0, 120)
    plug, back = _n(spec, "plug_room", "spec", 12.0, 0, 60), _n(spec, "back_room", "spec", 11.0, 8, 60)
    swing = _n(spec, "open_deg", "spec", 160.0, 90, 175)
    controls = spec.get("controls") if isinstance(spec.get("controls"), list) else []
    problems: list[str] = []
    checks: list[dict[str, Any]] = []

    inner_l = plug + max(low["w"], up["w"]) + 2 * CLEAR
    L = inner_l + 2 * wall
    D = 2 * wall + strip + max(low["h"], up["h"]) + 2 * CLEAR + back
    has_board = any(c.get("kind") != "shoulder" for c in controls if isinstance(c, dict))
    under = lambda d: d["t"] + (d["bump"]["t"] if d["bump"] else 0.0) + 0.6  # noqa: E731 - pads hold it off the floor
    boards_in = [b for b in spec.get("boards") or [] if isinstance(b, dict)]
    tallest = max([_n(b, "t", "boards", lo=0.5, hi=40) for b in boards_in if b.get("z") is None], default=0.0)
    stack = PCB_T + SWITCH_H + FLANGE + 0.4 if has_board else 0.0
    cav_b = math.ceil(max(under(low), stack + (tallest + 3.0 if tallest else 2.0)) * 10) / 10
    cav_l = math.ceil(under(up) * 10) / 10
    zb = wall + cav_b + deck            # top of the base deck
    zl = zb + gap                       # underside of the lid deck, closed
    top = zl + deck + cav_l + wall
    # the hinge: a knuckle's radius is what the wires can bend round, and the axis stands clear of both backs
    wires = spec.get("wires") if isinstance(spec.get("wires"), dict) else {}
    od = _n(wires, "od_mm", "wires", 1.3, 0.3, 8)
    count = int(_n(wires, "count", "wires", 6, 1, 40))
    bend = 5.0 * od
    rk = max(5.0, math.ceil(bend * 2) / 2)
    ay, az = D + rk + 0.5, zb + gap / 2
    closed = [round(L, 1), round(ay + rk, 1), round(top, 1)]

    y_dev = wall + strip + CLEAR
    dev_b = {"x0": wall + plug + CLEAR, "y0": y_dev, "z0": zb - deck - low["t"]}
    dev_l = {"x0": wall + plug + CLEAR, "y0": y_dev, "z0": zl + deck}

    # -- the strip
    cx0, cy0 = wall, wall
    rows, used = [], []
    for i, c in enumerate(controls):
        at = f"controls[{i}]"
        if not isinstance(c, dict) or c.get("kind") not in ("button", "dpad", "stick", "shoulder"):
            raise CaseError(f"{at}.kind: button, dpad, stick or shoulder")
        name = str(c.get("name") or f"{c['kind']}_{i + 1}")
        x = cx0 + _n(c, "x", at, lo=0, hi=inner_l)
        if c["kind"] == "shoulder":
            w = _n(c, "size", at, 18.0, 8, 60)
            rows.append({"name": name, "kind": "shoulder", "x": x, "w": w})
            continue
        y = cy0 + _n(c, "y", at, lo=0, hi=max(strip, 1))
        size = _n(c, "size" if c["kind"] == "dpad" else "d", at, {"button": 9.0, "dpad": 24.0, "stick": 17.0}[c["kind"]], 4, 60)
        half = size / 2 + FLANGE
        box = (x - half, x + half, y - half, y + half)
        rows.append({"name": name, "kind": c["kind"], "x": x, "y": y, "size": size})
        if box[0] < wall + 0.3 or box[1] > L - wall - 0.3 or box[2] < wall + 0.3 or box[3] > wall + strip - 0.3:
            problems.append(f"{at} ({name}): runs out of the strip, which is {inner_l:g} x {strip:g} mm inside")
        for other, obox in used:
            o = next(r for r in rows if r["name"] == other)
            round_ones = c["kind"] != "dpad" and o["kind"] != "dpad"
            if math.dist((x, y), (o["x"], o["y"])) < half + o["size"] / 2 + FLANGE + 0.8 if round_ones else _overlap(box, obox, 0.8):
                problems.append(f"{at} ({name}): less than 0.8 mm from {other}")
        used.append((name, box))
    bosses = [(wall + BOSS_R + 0.4, wall + BOSS_R + 0.4), (L - wall - BOSS_R - 0.4, wall + BOSS_R + 0.4),
              (wall + BOSS_R + 0.4, D - wall - BOSS_R - 0.4), (L - wall - BOSS_R - 0.4, D - wall - BOSS_R - 0.4)]
    for name, box in used:
        if any(_overlap(box, (bx - BOSS_R, bx + BOSS_R, by - BOSS_R, by + BOSS_R), 0.3) for bx, by in bosses):
            problems.append(f"control {name}: sits on a corner screw post (keep {2 * BOSS_R + 1:g} mm clear in both front corners)")
    pcb_top = zb - deck - 0.4 - FLANGE - SWITCH_H
    pcb = None
    if has_board:
        xs = [b[1] for b in used]
        pcb = {"x0": max(min(b[0] for b in xs), wall + 2 * BOSS_R + 1.0), "x1": min(max(b[1] for b in xs), L - wall - 2 * BOSS_R - 1.0),
               "y0": wall + 0.6, "y1": wall + strip - 2.2, "z0": pcb_top - PCB_T}
    placed = []
    for i, b in enumerate(boards_in):
        at = f"boards[{i}]"
        w, h, t = (_n(b, k, at, lo=0.5, hi=300) for k in ("w", "h", "t"))
        x, y = wall + _n(b, "x", at, lo=0, hi=L), wall + _n(b, "y", at, lo=0, hi=D)
        z = wall + (_n(b, "z", at, lo=0, hi=60) if b.get("z") is not None else 2.0)
        name = str(b.get("name") or f"board_{i + 1}")
        lid = b.get("half") == "lid"
        z = zl + deck + (z - wall) if lid else z
        box = (x, x + w, y, y + h)
        ceiling = (top - wall if lid else pcb["z0"] if pcb and _overlap(box, (pcb["x0"], pcb["x1"], pcb["y0"], pcb["y1"]), 0) else zb - deck)
        if box[1] > L - wall or box[3] > D - wall:
            problems.append(f"{at} ({name}): runs through a wall; the inside is {inner_l:g} x {D - 2 * wall:g} mm")
        if z + t > ceiling + 1e-6:
            problems.append(f"{at} ({name}): {t:g} mm thick at {z - wall:g} mm up does not fit under what is above it ({ceiling - z:.1f} mm)")
        dev = dev_l if lid else dev_b
        d = up if lid else low
        dz = (dev["z0"], dev["z0"] + d["t"])
        if _overlap(box, (dev["x0"], dev["x0"] + d["w"], dev["y0"], dev["y0"] + d["h"]), 0) and z < dz[1] and z + t > dz[0]:
            problems.append(f"{at} ({name}): is inside {d['name']}")
        for other in placed:
            if other["lid"] == lid and _overlap(box, other["box"], 0) and z < other["z"] + other["t"] and other["z"] < z + t:
                problems.append(f"{at} ({name}): is inside {other['name']}")
        for bx, by in bosses:
            if _overlap(box, (bx - BOSS_R, bx + BOSS_R, by - BOSS_R, by + BOSS_R), 0):
                problems.append(f"{at} ({name}): sits on a corner screw post")
                break
        placed.append({"name": name, "box": box, "z": z, "t": t, "lid": lid})

    # -- mass, tipping and the hinge's grip
    def shell(cav: float) -> float:
        walls = 2 * (L + D) * wall * (cav + wall)
        return (L * D * wall + walls + 0.55 * L * D * deck) / 1000 * G_PER_CM3

    print_base, print_lid = shell(cav_b), shell(cav_l)
    m_base = print_base + low["mass_g"] + sum(_n(b, "mass_g", "boards", 8.0, 0, 500) for b in boards_in if b.get("half") != "lid") + (25.0 if pcb else 0.0)
    m_lid = print_lid + up["mass_g"] + sum(_n(b, "mass_g", "boards", 8.0, 0, 500) for b in boards_in if b.get("half") == "lid")
    base_y = (print_base * D / 2 + low["mass_g"] * (y_dev + low["h"] / 2) + (m_base - print_base - low["mass_g"]) * (wall + strip / 2)) / m_base
    lid_r = ay - (print_lid * D / 2 + up["mass_g"] * (y_dev + up["h"] / 2)) / (print_lid + up["mass_g"])  # how far the lid's middle is from the axis
    lid_z = (zl + top) / 2 - az

    def overhang(deg: float) -> float:
        a = math.radians(deg)
        y_lid = ay - (lid_r * math.cos(a) - lid_z * math.sin(a))
        return (m_base * base_y + m_lid * y_lid) / (m_base + m_lid)

    feet = D - 3.0
    tips = next((d for d in range(90, int(swing) + 1) if overhang(d) > feet), None)
    checks.append({"id": "stands_open", "status": "pass" if tips is None else "fail",
                   "detail": f"stands with the lid open to {swing:g} degrees" if tips is None else
                   f"tips over backwards from {tips} degrees; move weight to the front, make the strip deeper or stop the lid before that"})
    torque = m_lid / 1000 * 9.81 * lid_r / 1000
    clamp = 1.5 * torque / (FRICTION * 4 * (rk * 0.6) / 1000)
    checks.append({"id": "lid_stays", "status": "pass" if clamp <= 400 else "fail",
                   "detail": f"the lid pulls {torque * 1000:.0f} mN m; four washer faces hold 1.5 times that with each M3 hinge screw at {clamp:.0f} N"
                   + ("" if clamp <= 400 else ", more than printed knuckles should take: use bought friction hinges")})
    limit = spec.get("max_mm")
    if isinstance(limit, list) and len(limit) == 3:
        over = [(a, b) for a, b in zip(sorted(closed, reverse=True), sorted(map(float, limit), reverse=True)) if a > b]
        checks.append({"id": "closed_size", "status": "fail" if over else "pass", "detail": f"closed {closed[0]:g} x {closed[1]:g} x {closed[2]:g} mm"
                       + (f", over the limit {' x '.join(f'{float(v):g}' for v in limit)}" if over else "")})
    problems += [f"{c['id']}: {c['detail']}" for c in checks if c["status"] == "fail"]

    # -- the wires' path round the hinge, in clamshell_hinge's terms
    from . import clamshell_hinge

    la, ua = (D, zb - deck - 2.0), (D, zl + deck + 2.0)
    path = [clamshell_hinge.cable_path_mm(la, clamshell_hinge._rot(ua, (ay, az), -float(d)), (ay, az), rk) [0] for d in range(0, int(swing) + 1, 5)]
    length = math.ceil(max(path) + 2)
    room = strip + max(low["h"], up["h"]) - up["h"] - 1.0
    hinge = {"open_deg": [0, swing], "axis": [round(ay, 3), round(az, 3)], "lower": {"outline": [[0, 0], [D, 0], [D, zb], [0, zb]]},
             "upper": {"outline": [[0, zl], [D, zl], [D, top], [0, top]]},
             "cable": {"lower_anchor": [round(v, 3) for v in la], "upper_anchor": [round(v, 3) for v in ua], "barrel_radius_mm": rk, "length_mm": length,
                       "min_bend_radius_mm": round(bend, 2), "bend_radius_source": f"5 x the wire's {od:g} mm outside diameter, a common rule for stranded silicone "
                       "wire that moves; check the wire's own data", "loop_gap_mm": round(2 * bend + 1, 1), "loop_slot_mm": round(max(room, 0), 1)}}
    # the hinges go near 0.3 and 0.7 of the length, moved to leave the shoulder buttons, the power keys and the wires clear
    reach = 1.5 * KNUCKLE + WASHER + 3.5
    keep = [(r["x"], r["w"] / 2 + 1.5) for r in rows if r["kind"] == "shoulder"] + [(L / 2, max(4.0, count * od / 2 + 1) + 1)]
    keep += [(dev["x0"] + d["power_key_x"], 4.0) for dev, d in ((dev_b, low), (dev_l, up)) if d["power_key_x"] is not None]
    xh = []
    for want, lo, hi in ((0.3 * L, reach, L / 2), (0.7 * L, L / 2, L - reach)):
        free = [x / 2 for x in range(int(lo * 2), int(hi * 2) + 1) if all(abs(x / 2 - k) >= reach + w for k, w in keep)]
        xh.append(min(free, key=lambda x: abs(x - want)) if free else want)
        if not free:
            problems.append(f"no room for the {'left' if lo == reach else 'right'} hinge between the shoulder buttons, power keys and wires on the back edge; move a shoulder button outwards or leave out a power key rod")
    opens = []
    for i, o in enumerate(spec.get("openings") or []):
        at = f"openings[{i}]"
        if not isinstance(o, dict) or o.get("side") not in ("left", "right", "front", "back") or o.get("half", "base") not in ("base", "lid"):
            raise CaseError(f"{at}: half base or lid, side left, right, front or back, at, z, w, h")
        opens.append({"name": str(o.get("name") or f"opening_{i + 1}"), "half": o.get("half", "base"), "side": o["side"],
                      **{k: _n(o, k, at, lo=0) for k in ("at", "z", "w", "h")}})
    for r in rows:
        lo, hi = r["x"] - r.get("w", 0) / 2 - 1, r["x"] + r.get("w", 0) / 2 + 1
        if r["kind"] == "shoulder" and (lo < wall + 2 * BOSS_R + 0.9 or hi > L - wall - 2 * BOSS_R - 0.9):
            problems.append(f"control {r['name']}: runs into a corner screw post; keep its middle {r['w'] / 2 + 2 * BOSS_R + 2:.0f} mm or more from the inside ends")
    total = m_base + m_lid + 15.0
    return {"schema": SCHEMA, "ok": not problems, "problems": problems, "checks": checks, "closed_mm": closed, "open_deg": swing,
            "inside_strip_mm": [round(inner_l, 1), round(strip, 1)], "mass_g": {"printed": round(print_base + print_lid), "total": round(total)},
            "hinge": hinge, "hinge_screw_n": round(clamp), "wire_length_mm": length, "wires": {"od_mm": od, "count": count},
            "claim_boundary": BOUNDARY,
            "dims": {"L": L, "D": D, "wall": wall, "deck": deck, "gap": gap, "zb": zb, "zl": zl, "top": top, "cav_b": cav_b, "cav_l": cav_l, "rk": rk, "axis": [ay, az],
                     "strip": strip, "bosses": bosses, "hinges_x": xh, "low": low, "up": up, "dev_b": dev_b, "dev_l": dev_l, "controls": rows, "pcb": pcb,
                     "pcb_top": pcb_top, "boards": placed, "openings": opens}}


def build(got: dict[str, Any], out_dir: Path | str) -> list[str]:
    """Write the solids. Printed parts as STEP and STL, the whole machine as clamshell_assembly.step."""
    import cadquery as cq

    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    d = got["dims"]
    L, D, W, deck, zb, zl, top, rk = (d[k] for k in ("L", "D", "wall", "deck", "zb", "zl", "top", "rk"))
    (ay, az), bosses = d["axis"], d["bosses"]

    def box(x0: float, x1: float, y0: float, y1: float, z0: float, z1: float) -> Any:
        return cq.Workplane("XY").box(x1 - x0, y1 - y0, z1 - z0, centered=False).translate((x0, y0, z0))

    def post(x: float, y: float, z0: float, z1: float, r: float) -> Any:
        return cq.Workplane("XY").circle(r).extrude(z1 - z0).translate((x, y, z0))

    def rod(x0: float, x1: float, r: float) -> Any:
        return cq.Workplane("YZ").circle(r).extrude(x1 - x0).translate((x0, ay, az))

    def rounded(solid: Any, r: float = 3.0) -> Any:
        return solid.edges("|Z").fillet(r)

    parts: dict[str, Any] = {}
    # shells
    base = rounded(box(0, L, 0, D, 0, zb - deck)).cut(box(W, L - W, W, D - W, W, zb))
    lid = rounded(box(0, L, 0, D, zl + deck, top)).cut(box(W, L - W, W, D - W, zl, top - W))
    base_deck, lid_deck = rounded(box(0, L, 0, D, zb - deck, zb)), rounded(box(0, L, 0, D, zl, zl + deck))
    for bx, by in bosses:
        base = base.union(post(bx, by, W, zb - deck, BOSS_R)).cut(post(bx, by, W + 1, zb, 1.05))
        lid = lid.union(post(bx, by, zl + deck, top - W, BOSS_R)).cut(post(bx, by, zl, top - W - 1, 1.05))
        base_deck = base_deck.cut(post(bx, by, 0, zb + 1, 1.45))
        lid_deck = lid_deck.cut(post(bx, by, zl - 1, zl + deck + 1, 1.45))
    # the devices, their windows and the pads that hold them against the deck
    for dev, at, name in ((d["low"], d["dev_b"], "lower"), (d["up"], d["dev_l"], "upper")):
        x0, y0, z0, e = at["x0"], at["y0"], at["z0"], dev["edge"]
        body = box(x0, x0 + dev["w"], y0, y0 + dev["h"], z0, z0 + dev["t"])
        win = box(x0 + e, x0 + dev["w"] - e, y0 + e, y0 + dev["h"] - e, (zb - deck if name == "lower" else zl) - 1, (zb if name == "lower" else zl + deck) + 1)
        bump = dev["bump"]
        if name == "lower":
            base_deck, floor, under = base_deck.cut(win), W, z0
        else:
            lid_deck, floor, under = lid_deck.cut(win), top - W, z0 + dev["t"]
        if bump:
            bz = (under - bump["t"], under) if name == "lower" else (under, under + bump["t"])
            body = body.union(box(x0 + bump["x"], x0 + bump["x"] + bump["w"], y0 + bump["y"], y0 + bump["y"] + bump["h"], *bz))
        for fx in (0.08, 0.5, 0.92):
            for fy in (0.12, 0.88):
                px, py = x0 + fx * dev["w"], y0 + fy * dev["h"]
                if bump and _overlap((px - 5, px + 5, py - 5, py + 5), (x0 + bump["x"], x0 + bump["x"] + bump["w"], y0 + bump["y"], y0 + bump["y"] + bump["h"]), 0.5):
                    continue
                pad = box(px - 5, px + 5, py - 5, py + 5, min(floor, under), max(floor, under))
                if name == "lower":
                    base = base.union(pad)
                else:
                    lid = lid.union(pad)
        # stops that keep it from sliding, clear of its edges
        for sx, sy, sw, sh in ((x0 + dev["w"] * 0.25, y0 - CLEAR - 1.6, 14, 1.6), (x0 + dev["w"] * 0.75 - 14, y0 - CLEAR - 1.6, 14, 1.6),
                               (x0 + dev["w"] * 0.35, y0 + dev["h"] + CLEAR, 14, 1.6), (x0 + dev["w"] * 0.65 - 14, y0 + dev["h"] + CLEAR, 14, 1.6),
                               (x0 - CLEAR - 1.6, y0 + 6, 1.6, 10), (x0 - CLEAR - 1.6, y0 + dev["h"] - 16, 1.6, 10)):
            z = (W, zb - deck) if name == "lower" else (zl + deck, top - W)
            if name == "lower" and any(_overlap((sx, sx + sw, sy, sy + sh), b["box"], 0.2) for b in d["boards"] if not b["lid"]):
                continue
            key = dev["power_key_x"]
            if key is not None and sy > y0 + dev["h"] and sx - 3.5 < x0 + key < sx + sw + 3.5:
                continue
            stop = box(sx, sx + sw, sy, sy + sh, *z)
            if name == "lower":
                base = base.union(stop)
            else:
                lid = lid.union(stop)
        parts[f"device_{name}"] = body
        if dev["power_key_x"] is not None:  # a rod through the back wall onto the power key
            px, pz = x0 + dev["power_key_x"], z0 + dev["t"] / 2
            y1 = y0 + dev["h"]
            hole = cq.Workplane("XZ").circle(2.3).extrude(-(W + 2)).translate((px, D - W - 1, pz))
            rod_ = cq.Workplane("XZ").circle(2.0).extrude(-(D + 1.0 - y1)).translate((px, y1, pz)).union(
                cq.Workplane("XZ").circle(3.0).extrude(-1.2).translate((px, D - W - 1.4, pz)))
            if name == "lower":
                base = base.cut(hole)
            else:
                lid = lid.cut(hole)
            parts[f"power_key_rod_{name}"] = rod_
    # bumpers that keep the closed halves apart
    for bx in (12.0, L - 12.0):
        lid_deck = lid_deck.union(box(bx - 4, bx + 4, D - 8, D - 4, zb, zl))
        lid_deck = lid_deck.union(box(bx - 4, bx + 4, 0.5, 1.7, zb, zl))
    # controls
    pcb = d["pcb"]
    if pcb:
        parts["control_board"] = box(pcb["x0"], pcb["x1"], pcb["y0"], pcb["y1"], pcb["z0"], pcb["z0"] + PCB_T)
        for px in (pcb["x0"] + 3, pcb["x1"] - 3):
            for py in (pcb["y0"] + 3, pcb["y1"] - 3):
                if not any(_overlap((px - 2, px + 2, py - 2, py + 2), b["box"], 0.2) for b in d["boards"] if not b["lid"]):
                    base = base.union(post(px, py, W, pcb["z0"], 2.0))
        for px in (pcb["x0"] + 3, pcb["x1"] - 3):  # and held down by the deck between the caps
            for py in (pcb["y0"] + 1.5, pcb["y1"] - 1.5):
                if not any(_overlap((px - 1.2, px + 1.2, py - 1.2, py + 1.2), (c["x"] - c["size"] / 2 - 1, c["x"] + c["size"] / 2 + 1, c["y"] - c["size"] / 2 - 1, c["y"] + c["size"] / 2 + 1), 0.2)
                           for c in d["controls"] if c["kind"] != "shoulder"):
                    base_deck = base_deck.union(box(px - 1.2, px + 1.2, py - 1.2, py + 1.2, d["pcb_top"], zb - deck))
    for c in d["controls"]:
        x = c["x"]
        if c["kind"] == "shoulder":
            z = W + (zb - deck - W) / 2
            w, inside = c["w"], D - W
            base = base.cut(box(x - w / 2 - CAP_GAP, x + w / 2 + CAP_GAP, inside - 1, D + 1, z - 3 - CAP_GAP, z + 3 + CAP_GAP))
            cap = box(x - w / 2, x + w / 2, inside - 0.3, D + RISE, z - 3, z + 3).union(box(x - w / 2 - 1, x + w / 2 + 1, inside - 0.3 - FLANGE, inside - 0.3, z - 4, z + 4))
            parts[f"cap_{c['name']}"] = cap
            sw = box(x - SWITCH / 2, x + SWITCH / 2, inside - 0.3 - FLANGE - SWITCH_H, inside - 0.3 - FLANGE, z - SWITCH / 2, z + SWITCH / 2)
            parts[f"switch_{c['name']}"] = sw
            base = base.union(box(x - SWITCH / 2, x + SWITCH / 2, inside - 0.3 - FLANGE - SWITCH_H, inside - 1.6 - FLANGE, W, z - SWITCH / 2))
            continue
        y, s, zc = c["y"], c["size"], d["pcb_top"] + SWITCH_H
        if c["kind"] == "stick":
            base_deck = base_deck.cut(post(x, y, zb - deck - 1, zb + 1, s / 2 + CAP_GAP))
            stem = post(x, y, d["pcb_top"], zb - deck - 0.5, s / 2).union(post(x, y, zb - deck - 0.5, zb + 0.3, 3.0)).union(post(x, y, zb + 0.3, zb + 1.8, s / 2 - 2.5))
            parts[f"stick_{c['name']}"] = stem
            continue
        if c["kind"] == "button":
            base_deck = base_deck.cut(post(x, y, zb - deck - 1, zb + 1, s / 2 + CAP_GAP))
            cap = post(x, y, zc, zb + RISE, s / 2).union(post(x, y, zc, zc + FLANGE, s / 2 + FLANGE))
            spots = [(x, y)]
        else:
            arm = s / 3
            cross = lambda g, z0, z1: box(x - s / 2 - g, x + s / 2 + g, y - arm / 2 - g, y + arm / 2 + g, z0, z1).union(  # noqa: E731
                box(x - arm / 2 - g, x + arm / 2 + g, y - s / 2 - g, y + s / 2 + g, z0, z1))
            base_deck = base_deck.cut(cross(CAP_GAP, zb - deck - 1, zb + 1))
            cap = cross(0, zc, zb + RISE).union(cross(FLANGE, zc, zc + FLANGE))
            r = s / 2 - SWITCH / 2
            spots = [(x + r, y), (x - r, y), (x, y + r), (x, y - r)]
        parts[f"cap_{c['name']}"] = cap
        for i, (sx, sy) in enumerate(spots):
            parts[f"switch_{c['name']}" + (f"_{i + 1}" if len(spots) > 1 else "")] = box(sx - SWITCH / 2, sx + SWITCH / 2, sy - SWITCH / 2, sy + SWITCH / 2, d["pcb_top"], zc)
    for b in d["boards"]:
        x0, x1, y0, y1 = b["box"]
        parts[f"board_{b['name']}"] = box(x0, x1, y0, y1, b["z"], b["z"] + b["t"])
        for px in (x0 + 2, x1 - 2):
            for py in (y0 + 2, y1 - 2):
                if b["lid"]:
                    lid = lid.union(post(px, py, b["z"] + b["t"], top - W, 1.6))
                else:
                    base = base.union(post(px, py, W, b["z"], 1.6)) if b["z"] > W else base
    for o in d["openings"]:
        z0 = (W if o["half"] == "base" else zl + deck) + o["z"]
        a = W + o["at"]
        cut = {"left": (-1, W + 0.01, a - o["w"] / 2, a + o["w"] / 2), "right": (L - W - 0.01, L + 1, a - o["w"] / 2, a + o["w"] / 2),
               "front": (a - o["w"] / 2, a + o["w"] / 2, -1, W + 0.01), "back": (a - o["w"] / 2, a + o["w"] / 2, D - W - 0.01, D + 1)}[o["side"]]
        if o["half"] == "base":
            base = base.cut(box(*cut, z0, z0 + o["h"]))
        else:
            lid = lid.cut(box(*cut, z0, z0 + o["h"]))
    # hinges: base, lid and base knuckles on an M3 screw, a washer each side of the lid's as the brake
    k, w = KNUCKLE, WASHER
    for i, hx in enumerate(d["hinges_x"], 1):
        x = hx - 1.5 * k - w
        spans = [("base", x, x + k), ("lid", x + k + w, x + 2 * k + w), ("base", x + 2 * k + 2 * w, x + 3 * k + 2 * w)]
        for who, a, b in spans:
            knuckle = rod(a, b, rk)
            web = box(a, b, D - 0.5, ay, zb - deck - min(rk, zb - deck - 1), az) if who == "base" else box(a, b, D - 0.5, ay, az, min(az + rk + deck, top - 1))
            whole = knuckle.union(web).cut(rod(a - 1, b + 1, 1.6))
            # the deck on each side stops short of the knuckle it does not belong to
            if who == "base":
                base = base.union(whole.intersect(box(a, b, 0, ay + rk + 1, 0, zb - deck))).union(whole.intersect(box(a, b, D, ay + rk + 1, 0, top)))
            else:
                lid = lid.union(whole.intersect(box(a, b, 0, ay + rk + 1, zl + deck, top))).union(whole.intersect(box(a, b, D, ay + rk + 1, 0, top)))
        for j, a in enumerate((x + k, x + 2 * k + w), 1):
            parts[f"hinge{i}_washer{j}"] = rod(a, a + w, rk - 0.5).cut(rod(a - 1, a + w + 1, 1.6))
        end = x + 3 * k + 2 * w
        parts[f"hinge{i}_screw_m3"] = rod(x - 3, end + 3, 1.5).union(rod(x - 3, x, 2.75)).union(rod(end, end + 3, 2.75))
    # the wires' guide in the middle, and their way in and out
    gx = L / 2
    half_w = max(4.0, d.get("wires_w", got["wires"]["count"] * got["wires"]["od_mm"] / 2 + 1))
    guide = rod(gx - half_w, gx + half_w, rk).union(box(gx - half_w, gx + half_w, D, ay, max(1.0, az - rk - 4), az - rk * 0.6))
    base = base.union(guide.intersect(box(gx - half_w, gx + half_w, D, ay + rk + 1, 0, top)))
    slot = (gx - half_w, gx + half_w)
    base = base.cut(box(*slot, D - W - 1, D + 0.01, zb - deck - 4.0, zb - deck - 0.6))
    lid = lid.cut(box(*slot, D - W - 1, D + 0.01, zl + deck + 0.6, zl + deck + 4.0))
    printed = {"base": base, "base_deck": base_deck, "lid": lid, "lid_deck": lid_deck, **{n: p for n, p in parts.items() if n.startswith(("cap_", "power_key_rod"))}}
    asm = cq.Assembly(name="clamshell")
    colours = {"device": (0.12, 0.13, 0.16), "control": (0.1, 0.4, 0.2), "board": (0.1, 0.4, 0.2), "switch": (0.75, 0.75, 0.78), "cap": (0.85, 0.3, 0.25), "hinge1": (0.7, 0.7, 0.72),
               "hinge2": (0.7, 0.7, 0.72), "stick": (0.2, 0.2, 0.22), "power": (0.85, 0.3, 0.25)}
    for name, solid in {**printed, **{n: p for n, p in parts.items() if n not in printed}}.items():
        r, g, b = colours.get(name.split("_")[0], (0.82, 0.83, 0.85))
        asm.add(solid, name=name, color=cq.Color(r, g, b))
    files = ["clamshell_assembly.step"]
    asm.export(str(out / files[0])) if hasattr(asm, "export") else asm.save(str(out / files[0]))
    for name, solid in printed.items():
        if solid.solids().size() != 1:
            got["problems"].append(f"{name} came out in {solid.solids().size()} pieces")
        for ext in ("step", "stl"):
            cq.exporters.export(solid, str(out / f"{name}.{ext}"))
            files.append(f"{name}.{ext}")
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
    got["files"] = build(got, ns.out) if got["ok"] else []
    got["ok"] = not got["problems"]
    got.pop("dims")
    print(json.dumps(got))
    return 0


if __name__ == "__main__":
    sys.exit(main())
