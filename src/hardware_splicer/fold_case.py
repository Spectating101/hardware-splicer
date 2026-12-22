"""A foldable phone out of two whole phones: a slim shell round each, joined along the long edge by a two-axis hinge.

    python -m hardware_splicer.fold_case --spec spec.json --out DIR

The phones set the size. Each half is its phone plus a skin; the screens meet at the fold; the cameras, keys and ports stay in
use. Turned one way it is a book, turned the other it is a small laptop with a screen above and one below.

The look and the hinge follow Microsoft's Surface Duo 2, the two-screen phone built the same way: two rigid halves, and near each
end of the fold one short flat link, flush with the faces, whose rounded ends turn on an axis in each half. Between the links the
halves' rounded edges roll on each other, so nothing stands up out of the fold. The Duo's links are 6.7 mm long and 2.7 mm from
the ends (measured on Microsoft's own picture against its 145.2 mm height); these are longer because they are printed. Each axis is an
M2 screw through the frame's end, the link and into the frame, and how tight it is sets how firmly the fold stays put.

``"hinge": "spine"`` is the other family's look: one bar from end to end, lying in the fold as a visible spine as on Google's Pixel
Fold, or the hinge barrel of a Nintendo 3DS. Its screws turn in the frame's ends and hold in the bar.

Each half is a frame and a back. The frame's rim laps the glass on the three outer sides and runs out to nothing at the fold,
so the phone goes in from behind, screen first, and the back snaps in after it, as a phone's own back does.

A phone's keys are nearly always on its right-hand side. In the left half that side would be the fold, so the left phone goes
in upside down and Android turns its picture round; both phones' keys then face outwards.

Frame of one half, millimetres: x along the fold, y from the outer edge (-D) to the fold (0), z = 0 at the faces that meet when
closed, the phone below. ``design`` is arithmetic; ``build`` (needs CadQuery) writes the solids.
"""
from __future__ import annotations

import argparse
import json
import math
import sys
from pathlib import Path
from typing import Any

SCHEMA = "hardware_splicer.fold_case.v1"
BOUNDARY = ("Geometry and arithmetic from the measurements given. Nothing was printed or folded. Print one link and the fold end of one frame first: "
            "how firmly the screws clamp the links decides whether it stays at an angle, and only a print shows that.")
SPEC_HELP = (
    "{left: PHONE, right: PHONE, skin?: 1.6, back?: 1.5, lip?: 0.8, hinge?: 'links' | 'spine'}. PHONE is {name, w, h, t, mass_g?, corner?: 9, camera?: {x, y, w, h, t}, "
    "keys?: [[from, to], ...], port?: {at, w?: 13, h?: 7}, glass_edge?: 1.5}: w its long side, h its short side, t its thickness without the camera bump. x runs along the "
    "long side from the end with the charging port; y across, from the long side that has the keys. camera is the bump seen from the back; keys are the stretches of the key "
    "side to leave open; port.at is the port's middle, measured across from the key side (half of h when left out). skin is the frame's wall, lip the rim over the glass. hinge: links is two short links near the ends of the "
    "fold, spine one bar along all of it.")
G_PER_CM3 = 1.27  # PETG
WALL = 1.2        # the least plastic round a hinge screw
SCREW_R = 1.0     # M2, countersunk, 20 mm long
HOLE_R = 1.05     # where a screw passes through
CORE_R = 0.85     # where it cuts its thread
C = HOLE_R + WALL  # each axis is this far in from the fold and down from the face; the rounded edges and links have this radius
CAP = 2.7         # the frame beyond a link, as on the Duo 2
LINK = 10.0       # a link's length along the fold
SPINE_CAP = 4.0   # the frame beyond the spine, which holds it alone
AXIAL = 0.1       # each side of a link, closed up by the screw
THREAD = 7.0      # of the screw in the frame
FRICTION = 0.2    # the low end for PETG on PETG, so the screw force errs high
PLAY = 0.2        # between the halves, shut and flat
SLACK = 0.3       # round a link
FIT = 0.25        # round a phone
OVER = 1.0        # how far the rim laps the glass
SEAM = 0.12       # round the back
BACK_ROUND = 1.2  # the edges of the back
BEAD = 0.35       # the ridges the back snaps behind


class CaseError(ValueError):
    pass


def _n(d: Any, key: str, at: str, default: float | None = None, lo: float = 0.0, hi: float = 300.0) -> float:
    v = d.get(key, default) if isinstance(d, dict) else None
    if isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v) or not lo <= v <= hi:
        raise CaseError(f"{at}.{key}: a number from {lo:g} to {hi:g}, got {v!r}")
    return float(v)


def _phone(p: Any, at: str) -> dict[str, Any]:
    if not isinstance(p, dict):
        raise CaseError(f"{at}: {{name, w, h, t}}")
    out: dict[str, Any] = {"name": str(p.get("name") or at), "w": _n(p, "w", at, lo=90, hi=220), "h": _n(p, "h", at, lo=45, hi=120), "t": _n(p, "t", at, lo=5, hi=16),
                           "mass_g": _n(p, "mass_g", at, 180, 60, 500), "corner": _n(p, "corner", at, 9, 1, 20), "glass_edge": _n(p, "glass_edge", at, 1.5, 0, 12)}
    if out["w"] < out["h"]:
        raise CaseError(f"{at}: w is the long side ({out['w']:g} is less than h, {out['h']:g})")
    cam = p.get("camera")
    out["camera"] = {k: _n(cam, k, f"{at}.camera") for k in ("x", "y", "w", "h", "t")} if isinstance(cam, dict) else None
    out["keys"] = []
    for i, k in enumerate(p.get("keys") or []):
        if not isinstance(k, list) or len(k) != 2 or not all(isinstance(v, (int, float)) for v in k) or not 0 <= k[0] < k[1] <= out["w"]:
            raise CaseError(f"{at}.keys[{i}]: [from, to] along the long side, 0 to {out['w']:g}")
        out["keys"].append([float(k[0]), float(k[1])])
    port = p.get("port") if isinstance(p.get("port"), dict) else {}
    out["port"] = {"at": _n(port, "at", f"{at}.port", out["h"] / 2, 0, out["h"]), "w": _n(port, "w", f"{at}.port", 13, 4, 40), "h": _n(port, "h", f"{at}.port", 7, 2, 12)}
    return out


def _outline(D: float, T: float, led: float, inner: float, lip: float, at_link: bool) -> list[list[float]]:
    """One half cut across the fold, its phone in place, sharp where the solid is rounded (so never smaller than it)."""
    inner += 5.0 if at_link else 0.0  # a link lies by the phone's rounded corners, where the rim curves in on both sides
    front = [[-D, 0.0], [inner, 0.0], [inner, -lip]]
    if at_link:
        fold = [[-led - 5.0, -lip], [-led - 5.0, 0.0], [-led, 0.0], [-led, -led], [0.0, -led]]
    else:
        fold = [[-led, -lip], [-led, 0.0]] + [[-C + C * math.sin(math.radians(a)), -C + C * math.cos(math.radians(a))] for a in range(0, 91, 6)]
    return front + fold + [[0.0, -T], [-D, -T]]


def _hinge(d: dict[str, Any]) -> dict[str, Any]:
    """The fold's cross-sections for ``clamshell_hinge``: one through a link, one through the frame beside it."""
    off = PLAY / 2
    sections = []
    for name, at_link in (("through a link", True), ("beside the links", False)):
        row: dict[str, Any] = {"name": name}
        for side, sign in (("left", 1), ("right", -1)):
            p, h = d["phones"][side], d["halves"][side]
            pts = _outline(h["D"], h["T"], d["led"], -d["led"] - FIT - p["h"] + OVER, d["lip"], at_link)
            row[side] = [[round(sign * (y - off), 3), round(z, 3)] for y, z in pts]
        if at_link:
            ends = [(x, a) for x, a0 in ((C + off, -90), (-C - off, 90)) for a in range(a0, a0 + 181, 6)]
            row["link"] = [[round(x + C * math.cos(math.radians(a)), 3), round(-C + C * math.sin(math.radians(a)), 3)] for x, a in ends]
        sections.append(row)
    return {"kind": "two_axis", "open_deg": [0, 180], "rod_d_mm": 2 * SCREW_R, "axes": {"left": [-C - off, -C], "right": [C + off, -C]}, "sections": sections}


def _swing(hinge: dict[str, Any]) -> dict[str, Any]:
    from .clamshell_hinge import HingeSpecError, check

    try:
        rep = check(hinge)
    except HingeSpecError as exc:
        return {"id": "folds_clear", "status": "unknown", "detail": str(exc)}
    if not rep["ok"]:
        return {"id": "folds_clear", "status": "fail", "detail": "; ".join(rep["problems"])}
    return {"id": "folds_clear", "status": "pass", "detail": f"both halves and the links stay clear of each other from shut to flat, whichever axis turns first; never closer than {rep['min_gap_when_open_mm']:.2f} mm"}


def design(spec: dict[str, Any]) -> dict[str, Any]:
    if not isinstance(spec, dict):
        raise CaseError(f"spec: {SPEC_HELP}")
    phones = {k: _phone(spec.get(k), k) for k in ("left", "right")}
    skin, back, lip = _n(spec, "skin", "spec", 1.6, 1.2, 4), _n(spec, "back", "spec", 1.5, 1.2, 4), _n(spec, "lip", "spec", 0.8, 0.6, 2)
    led = 2 * C + SLACK  # a link's recess, as deep as it is wide; the phone starts beyond it
    L = max(p["w"] for p in phones.values()) + 2 * (skin + FIT)
    problems: list[str] = []
    kind = spec.get("hinge", "links")
    if kind not in ("links", "spine"):
        raise CaseError(f"spec.hinge: 'links' or 'spine', got {kind!r}")
    cap = CAP if kind == "links" else SPINE_CAP
    link = LINK if kind == "links" else L - 2 * (cap + AXIAL)
    links = [cap + AXIAL, L - cap - AXIAL - link] if kind == "links" else [cap + AXIAL]
    grips = len(links) * link
    halves = {}
    for k, p in phones.items():
        D = led + 2 * FIT + p["h"] + skin
        T = lip + p["t"] + FIT + back
        cam = p["camera"]
        if cam and (cam["x"] + cam["w"] > p["w"] or cam["y"] + cam["h"] > p["h"]):
            problems.append(f"{k}.camera: runs off the phone, which is {p['w']:g} x {p['h']:g} mm")
        frame = (2 * D * (L - p["w"]) / 2 + L * skin) * T * 0.9 + (L + 2 * D) * (OVER + FIT) * lip + L * led * T * 0.93 - grips * led * led
        halves[k] = {"D": D, "T": T, "print_g": (frame + p["w"] * p["h"] * back) / 1000 * G_PER_CM3, "proud": max(0.0, (cam["t"] if cam else 0.0) - back - FIT)}
    deep, tall = max(h["D"] for h in halves.values()), max(h["T"] for h in halves.values())
    thick = sum(h["T"] + h["proud"] for h in halves.values()) + PLAY
    links_g = grips * (2 * C * (2 * C + PLAY) + math.pi * (C * C - 2 * HOLE_R ** 2)) / 1000 * G_PER_CM3
    printed = sum(h["print_g"] for h in halves.values()) + links_g
    mass = printed + 2 + sum(p["mass_g"] for p in phones.values())
    lid = max(phones[k]["mass_g"] + halves[k]["print_g"] for k in halves)
    torque = lid / 1000 * 9.81 * deep / 2 / 1000
    push = 5.0 * deep  # N mm: a finger's push at the outer edge
    stress = push * C / (grips * ((2 * C) ** 3 - (2 * HOLE_R) ** 3) / 12)
    # pushed past flat, the halves' back edges meet and lever the screws out through the frame's thin ends
    pull = push / (min(h["T"] for h in halves.values()) - BACK_ROUND - C)
    tear = pull / (4 if kind == "links" else 2) / (2 * WALL * cap)  # a link is held on both sides, the spine only at its ends
    clamp = 1.3 * torque / (4 * FRICTION * (HOLE_R + C) / 2 / 1000)
    # the frame's two end walls carry the same push to the hinge; the phone inside would share it, and that is left out
    walls = push / (2 * skin * min(h["T"] for h in halves.values()) ** 2 / 6)
    worst = max(stress, tear, walls)
    bend = 1.5 * skin * (BEAD - SEAM) / (tall - lip - back / 2) ** 2 * 100
    between = 2 * (led + FIT) + PLAY + sum(p["glass_edge"] for p in phones.values())
    closed = [round(L, 1), round(deep, 1), round(thick, 1)]
    dims = {"L": L, "skin": skin, "back": back, "lip": lip, "led": led, "phones": phones, "halves": halves, "links": links, "link": link, "cap": cap, "hinge": kind}
    hinge = _hinge(dims)
    checks = [
        {"id": "size", "status": "pass", "detail": f"closed {closed[0]:g} x {closed[1]:g} x {closed[2]:g} mm, open {closed[0]:g} x {sum(h['D'] for h in halves.values()) + PLAY:.1f} x {tall:.1f} mm; "
         f"the phones alone are {sum(p['t'] for p in phones.values()):g} mm of the thickness"},
        _swing(hinge),
        {"id": "links_hold", "status": "pass" if worst <= 12 else "fail", "detail": f"a 5 N push at the outer edge puts {stress:.1f} MPa in the {'two links' if kind == 'links' else 'spine'}, {walls:.1f} MPa in the frame's end walls and, "
         f"pushed past flat, {tear:.1f} MPa in the plastic round the screws; printed PETG across its layers is good for about 25, so by this sum it breaks at about {25 / worst * 5:.0f} N there. Twisting one half against the other is not worked out"},
        {"id": "back_goes_in", "status": "pass" if bend <= 2 else "fail", "detail": f"the frame's walls bend {BEAD - SEAM:.2f} mm to let the back past its ridges, a strain of {bend:.1f} %; PETG takes about 2 again and again"},
        {"id": "back_stays_in", "status": "unknown", "detail": "how hard the snapped-in back holds depends on the print; a strip of thin double-sided tape along its edge makes sure of it"},
        {"id": "stays_open", "status": "unknown", "detail": f"to stay at any angle, each of the four hinge screws must clamp with about {clamp:.0f} N; an M2 screw can, but how long printed plastic keeps it is not known, "
         "so expect to tighten them. No gear ties the two axes together as in the Duo, so one may turn before the other, and nothing latches it shut"},
    ]
    problems += [f"{c['id']}: {c['detail']}" for c in checks if c["status"] == "fail"]
    return {"schema": SCHEMA, "ok": not problems, "problems": problems, "checks": checks, "closed_mm": closed, "open_mm": [closed[0], round(sum(h["D"] for h in halves.values()) + PLAY, 1),
            round(tall, 1)], "between_screens_mm": round(between, 1), "between_phones_mm": round(2 * (led + FIT) + PLAY, 1), "mass_g": {"printed": round(printed), "total": round(mass)},
            "walls_mm": {"frame": skin, "back": back, "round_the_screws": WALL, "rim_over_the_glass": lip}, "upside_down": "left", "hinge_kind": kind, "hinge": hinge,
            "assembly": [
                "Print each frame and back with its back face down, " + ("and the two links standing on end so that their holes come out round." if kind == "links" else "and the spine lying flat.") + " No supports are drawn in.",
                ("Put a link in each end of the fold and drive an M2 x 20 mm countersunk screw through the frame's end and the link into the frame" if kind == "links" else
                 "Lay the spine in the fold and drive an M2 x 20 mm countersunk screw through each end of each frame into it") + ", four in all; they cut their own thread. Tighten them until the fold stays where it is left.",
                "Put each phone in from behind, screen first, until its glass meets the rim. The left phone goes in upside down, so that its keys face outwards.",
                "Hook the back under the ridges at the fold, then press its outer edge in until it clicks. To take it out, lift it at the camera window.",
            ],
            "claim_boundary": BOUNDARY, "dims": dims}


PAINT = {"frame": (0.165, 0.17, 0.178), "back": (0.165, 0.17, 0.178), "link": (0.52, 0.53, 0.55), "device": (0.20, 0.21, 0.23), "glass": (0.008, 0.009, 0.012), "screen": (0.02, 0.03, 0.08), "metal": (0.62, 0.63, 0.65), "lens": (0.01, 0.01, 0.015)}


def build(got: dict[str, Any], out_dir: Path | str) -> list[str]:
    import cadquery as cq

    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    d = got["dims"]
    L, skin, back, lip, led, links, length, cap = (d[k] for k in ("L", "skin", "back", "lip", "led", "links", "link", "cap"))
    spine = d["hinge"] == "spine"
    pitch = 2 * C + PLAY

    def box(x0: float, x1: float, y0: float, y1: float, z0: float, z1: float, r: float = 0.0) -> Any:
        b = cq.Workplane("XY").box(x1 - x0, y1 - y0, z1 - z0, centered=False).translate((x0, y0, z0))
        return b.edges("|Z").fillet(min(r, (x1 - x0) / 2 - 0.01, (y1 - y0) / 2 - 0.01)) if r else b

    def along(x0: float, x1: float, y: float, z: float, r: float) -> Any:
        return cq.Workplane("YZ").circle(r).extrude(x1 - x0).translate((x0, y, z))

    def soft(solid: Any, pick: str, r: float) -> Any:
        for size in (r, r * 0.7, r * 0.4):
            try:
                made = solid.edges(pick).fillet(size) if pick[0] in "|#" else solid.faces(pick).edges().fillet(size)
                if made.val().isValid():
                    return made
            except Exception:  # noqa: BLE001 - the geometry kernel raises its own types; looks must never stop a case
                continue
        return solid

    def rod(x: float, way: int, r: float, a: float, b: float) -> Any:
        """Along a hinge axis, from ``a`` to ``b`` in from the end of the case at ``x``."""
        return along(min(x + way * a, x + way * b), max(x + way * a, x + way * b), -C, -C, r)

    def cone(x: float, way: int, r0: float, r1: float) -> Any:
        return cq.Workplane(obj=cq.Solid.makeCone(r0, r1, 1.2, cq.Vector(x, -C, -C), cq.Vector(way, 0, 0)))

    def ridge(x: float, y: float, run: float, along_x: bool, inward: int, z: float) -> Any:
        """A 45 degree ridge on a wall, ``run`` long, its middle at x, y, pointing ``inward`` (+1 or -1) by BEAD."""
        tri = [(-0.3 * inward, z - BEAD - 0.3), (BEAD * inward, z), (-0.3 * inward, z + BEAD + 0.3)]
        if along_x:
            return cq.Workplane("YZ").polyline(tri).close().extrude(run).translate((x - run / 2, y, 0))
        return cq.Workplane("XZ").polyline(tri).close().extrude(run).translate((x, y + run / 2, 0))

    def half(p: dict[str, Any], h: dict[str, Any]) -> dict[str, Any]:
        D, T = h["D"], h["T"]
        # the outside: a phone's corners away from the fold, eased edges, and round at the fold so the halves roll
        body = box(0, L, -D, 0, -T, 0)
        body = body.edges("|Z and <Y").fillet(p["corner"] + skin).edges("|Z and >Y").fillet(0.5)
        body = soft(soft(body, "<Z", BACK_ROUND), ">Z", 0.5)
        roll = cq.Workplane("YZ").moveTo(0, 1).lineTo(0, -C).threePointArc((-C + C * math.sqrt(0.5), -C + C * math.sqrt(0.5)), (-C, 0)).lineTo(-C, 1).close().extrude(L + 2).translate((-1, 0, 0))
        body = body.cut(roll)
        x0, y1 = (L - p["w"]) / 2, -led - FIT
        x1, y0 = x0 + p["w"], y1 - p["h"]
        z1, z0 = -lip, -lip - p["t"]
        r = p["corner"]
        # the phone's room runs out through the back; the rim laps the glass and dies away at the fold
        room = box(x0 - FIT, x1 + FIT, y0 - FIT, y1 + FIT, -T - 1, z1, r + FIT)
        window = box(x0 + OVER, x1 - OVER, y0 + OVER, y1 + FIT, z1 - 0.01, 1, r)
        frame = body.cut(room).cut(window)
        lid = body.intersect(box(x0 - FIT + SEAM, x1 + FIT - SEAM, y0 - FIT + SEAM, y1 + FIT - SEAM, -T - 1, z0 - FIT, r + FIT - SEAM))
        zr, cx, cy = -T + back / 2, (x0 + x1) / 2, (y0 + y1) / 2
        for f in (-0.25, 0.25):
            for spot in ((cx + f * p["w"], y0 - FIT, p["w"] * 0.16, True, 1, zr), (cx + f * p["w"], y1 + FIT, p["w"] * 0.16, True, -1, zr),
                         (x0 - FIT, cy + f * p["h"], p["h"] * 0.16, False, 1, zr), (x1 + FIT, cy + f * p["h"], p["h"] * 0.16, False, -1, zr)):
                frame = frame.union(ridge(*spot))
                lid = lid.cut(ridge(spot[0], spot[1], spot[2] + 0.6, *spot[3:]))
        phone = soft(soft(box(x0, x1, y0, y1, z0, z1, r), "<Z", 2.0), ">Z", 0.35)
        e = p["glass_edge"]
        glass = box(x0 + 0.7, x1 - 0.7, y0 + 0.7, y1 - 0.7, z1 - 0.5, z1, p["corner"] - 0.7)
        lit = box(x0 + e + 1.2, x1 - e - 1.2, y0 + e, y1 - e, z1 - 0.1, z1, max(p["corner"] - e, 1))
        eye = cq.Workplane("XY").circle(1.9).extrude(0.1).translate((x1 - e - 5.5, (y0 + y1) / 2, z1 - 0.1))
        lit = lit.cut(eye)
        parts = {"phone": phone.cut(glass), "glass": glass.cut(lit), "screen": lit}
        cam = p["camera"]
        if cam:
            cx0, cx1, cy0, cy1 = x0 + cam["x"], x0 + cam["x"] + cam["w"], y0 + cam["y"], y0 + cam["y"] + cam["h"]
            rc = min(cam["w"], cam["h"]) * 0.3
            lid = lid.cut(box(cx0 - 0.6, cx1 + 0.6, cy0 - 0.6, cy1 + 0.6, -T - 1, z0 + 0.01, rc + 0.6))
            island = soft(box(cx0, cx1, cy0, cy1, z0 - cam["t"], z0, rc), "<Z", 0.6)
            n = 2 if max(cam["w"], cam["h"]) > 1.3 * min(cam["w"], cam["h"]) else 1
            size = min(cam["w"], cam["h"]) * 0.3
            for i in range(n):
                f = (i + 0.5) / n
                at = (cx0 + cam["w"] * f, (cy0 + cy1) / 2) if cam["w"] > cam["h"] else ((cx0 + cx1) / 2, cy0 + cam["h"] * f)
                lens = cq.Workplane("XY").circle(size).extrude(0.8).translate((*at, z0 - cam["t"]))
                island = island.cut(lens).cut(soft(cq.Workplane("XY").circle(size + 0.5).extrude(0.35).translate((*at, z0 - cam["t"])), ">Z", 0.3))
                lens = lens.cut(cq.Workplane("XY").circle(size + 1).extrude(0.35).translate((*at, z0 - cam["t"])))
                parts[f"lens{i + 1}"] = lens
            parts["phone"] = parts["phone"].union(island)
        for a, b in p["keys"]:  # an open stretch of the outer edge, its ends eased
            slot = box(x0 + a, x0 + b, -D - 1, y0 + 0.01, z0 + p["t"] * 0.22, z1 - p["t"] * 0.12)
            frame = frame.cut(soft(slot, "|Y", 1.6))
            n = max(1, round((b - a) / 26))
            for i in range(n):  # the keys themselves, standing a little out of the phone
                ka, kb = x0 + a + (b - a) * i / n + 2.5, x0 + a + (b - a) * (i + 1) / n - 2.5
                parts["phone"] = parts["phone"].union(soft(box(ka, kb, y0 - 0.5, y0 + 0.5, z0 + p["t"] * 0.38, z0 + p["t"] * 0.66), "|Y", 0.8))
        q = p["port"]
        py, pz = y0 + q["at"], z0 + p["t"] / 2
        hole = soft(box(-1, x0 + 0.01, py - q["w"] / 2, py + q["w"] / 2, pz - q["h"] / 2, pz + q["h"] / 2), "|X", q["h"] / 2 - 0.05)
        frame = frame.cut(hole)
        parts["phone"] = parts["phone"].cut(soft(box(x0 - 1, x0 + 6, py - 4.5, py + 4.5, pz - 1.6, pz + 1.6), "|X", 1.55))
        for side in (-1, 1):
            for i in range(4):  # speaker and microphone beside the port
                frame = frame.cut(cq.Workplane("YZ").circle(0.9).extrude(x0 + 1).translate((-1, py + side * (q["w"] / 2 + 6 + 3 * i), pz)))
        # the hinge: a recess for each link, open to the phone's own edge, and a screw in from each end
        for x in links:
            frame = frame.cut(box(x - AXIAL, x + length + AXIAL, -led, 1, -led, 1))
        parts["frame"], parts["back"] = frame, soft(lid, "<Z", 0.25)
        # the screw: loose as far as ``free``, then cutting its thread
        free, end = (cap + 2 * AXIAL + length, cap + 2 * AXIAL + length + THREAD) if not spine else (cap + AXIAL, 20.0)
        for i, (x, way) in enumerate(((0.0, 1), (L, -1)), 1):
            parts["frame"] = parts["frame"].cut(rod(x, way, HOLE_R, -1, free)).cut(cone(x, way, 1.95, HOLE_R))
            if not spine:
                parts["frame"] = parts["frame"].cut(rod(x, way, CORE_R, free - 0.1, end + 0.5))
            parts[f"screw_{i}"] = cone(x, way, 1.9, SCREW_R).union(rod(x, way, SCREW_R, 1.2, free)).union(rod(x, way, CORE_R - 0.03, free, end))
        return parts

    made = {k: half(d["phones"][k], d["halves"][k]) for k in ("left", "right")}

    def place(solid: Any, side: str, open_deg: float) -> Any:
        """The right half stays; the left one goes from flat beside it (180) to folded over it (0)."""
        if side == "right":
            return solid
        solid = solid.rotate((0, 0, 0), (0, 0, 1), 180).translate((L, PLAY, 0))  # beside it, faces up
        fold = 180.0 - open_deg
        a = math.radians(fold / 2)
        # half the turn about the right axis carries the left axis with the links; the other half is about the left axis itself
        return solid.rotate((0, C + PLAY, -C), (1, C + PLAY, -C), fold).translate((0, pitch * (math.cos(a) - 1), pitch * math.sin(a)))

    def link(x: float, open_deg: float) -> Any:
        flat = along(x, x + length, -C, -C, C).union(along(x, x + length, C + PLAY, -C, C)).union(box(x, x + length, -C, C + PLAY, -2 * C, 0))
        for y in (-C, C + PLAY):
            if not spine:
                flat = flat.cut(along(x - 1, x + length + 1, y, -C, HOLE_R))
            else:
                flat = flat.cut(along(x - 1, 20.5, y, -C, CORE_R)).cut(along(L - 20.5, L, y, -C, CORE_R))
        return flat.rotate((0, -C, -C), (1, -C, -C), (180.0 - open_deg) / 2)

    names = {"frame": "frame", "back": "back", "phone": "device", "glass": "glass", "screen": "screen", "screw_1": "hinge_screw_1", "screw_2": "hinge_screw_2"}
    files = []
    for f, deg, stand in (("fold_assembly.step", 0.0, False), ("fold_open.step", 128.0, False), ("fold_book.step", 150.0, True), ("fold_flat.step", 180.0, False)):
        asm = cq.Assembly(name=f[:-5])
        rows = [(f"{names.get(n, n)}_{side}", place(s, side, deg), PAINT["device" if n == "phone" else "metal" if n.startswith("screw") else "lens" if n.startswith("lens") else n])
                for side, parts in made.items() for n, s in parts.items()]
        rows += [(f"hinge_{i + 1}", link(x, deg), PAINT["link"]) for i, x in enumerate(links)]
        for name, solid, colour in rows:
            if stand:  # on its short end, like a book on a shelf
                solid = solid.rotate((0, 0, 0), (0, 1, 0), -90)
            asm.add(solid, name=name, color=cq.Color(*colour))
        asm.export(str(out / f)) if hasattr(asm, "export") else asm.save(str(out / f))
        files.append(f)
    printed = {**{f"{n}_{side}": made[side][n] for side in ("left", "right") for n in ("frame", "back")}, ("hinge_spine" if spine else "hinge_link"): link(links[0], 180.0)}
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
