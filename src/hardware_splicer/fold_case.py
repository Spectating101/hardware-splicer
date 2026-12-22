"""A foldable phone out of two whole phones: a slim shell round each, joined along the long edge by a double hinge.

    python -m hardware_splicer.fold_case --spec spec.json --out DIR

The phones set the size. Each half is its phone plus a skin; the screens meet at the fold; the cameras, keys and ports stay in
use. Turned one way it is a book, turned the other it is a small laptop with a screen above and one below.

The hinge has two axes, as the two-screen phones sold do: each half turns on its own rod and short links join the rods. Closed,
the screens face each other; open, the halves lie flat side by side, and their rounded edges roll on each other all the way
between, so nothing stands up out of the fold.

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
BOUNDARY = ("Geometry and arithmetic from the measurements given. Nothing was printed or folded. Print one hinge station first: how firmly the "
            "links grip the rods decides whether it stays at an angle, and only a print shows that.")
SPEC_HELP = (
    "{left: PHONE, right: PHONE, skin?: 1.6, back?: 1.4, lip?: 0.8}. PHONE is {name, w, h, t, mass_g?, corner?: 9, camera?: {x, y, w, h, t}, keys?: [[from, to], ...], "
    "port?: {at, w?: 13, h?: 7}, glass_edge?: 1.5}: w its long side, h its short side, t its thickness without the camera bump. x runs along the long side from the end "
    "with the charging port; y across, from the long side that has the keys. camera is the bump seen from the back; keys are the stretches of the key side to leave open; "
    "port.at is the port's middle, measured across from the key side (half of h when left out).")
G_PER_CM3 = 1.27
C = 2.8          # each axis is this far in from the fold and down from the face; the rounded edges have this radius
LINK_R = 2.55    # a link's round ends
ROD_R = 1.0      # 2 mm steel rod
LINK_W = 6.0
LAND_W = 5.0
SLACK = 0.3
FIT = 0.25       # round a phone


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


def design(spec: dict[str, Any]) -> dict[str, Any]:
    if not isinstance(spec, dict):
        raise CaseError(f"spec: {SPEC_HELP}")
    phones = {k: _phone(spec.get(k), k) for k in ("left", "right")}
    skin, back, lip = _n(spec, "skin", "spec", 1.6, 1.2, 4), _n(spec, "back", "spec", 1.4, 1.0, 4), _n(spec, "lip", "spec", 0.8, 0.5, 2)
    spine = C + LINK_R + SLACK + 0.7  # from the fold to the phone: half the hinge, and a wall
    L = max(p["w"] for p in phones.values()) + 2 * (skin + FIT)
    problems: list[str] = []
    halves = {}
    for k, p in phones.items():
        D = p["h"] + FIT * 2 + spine + skin
        T = lip + p["t"] + FIT + back
        cam = p["camera"]
        if cam and (cam["x"] + cam["w"] > p["w"] or cam["y"] + cam["h"] > p["h"]):
            problems.append(f"{k}.camera: runs off the phone, which is {p['w']:g} x {p['h']:g} mm")
        shell = (L * D * back + 2 * (L + D) * skin * (T - back) * 0.9 + L * (spine - skin) * (T - back) * 0.75) / 1000 * G_PER_CM3
        halves[k] = {"D": D, "T": T, "print_g": shell, "proud": max(0.0, (cam["t"] if cam else 0.0) - back)}
    station = 2 * LINK_W + 3 * LAND_W + 4 * SLACK
    xs = [L * 0.17, L * 0.5, L * 0.83]
    if xs[1] - xs[0] < station + 4:
        problems.append("the phones are too short for three hinge stations")
    links = [(x - station / 2 + LAND_W + SLACK + i * (LINK_W + LAND_W + 2 * SLACK)) for x in xs for i in (0, 1)]
    thick = sum(h["T"] for h in halves.values())
    mass = sum(h["print_g"] + phones[k]["mass_g"] for k, h in halves.items()) + 12
    lid = max(phones[k]["mass_g"] + halves[k]["print_g"] for k in halves)
    torque = lid / 1000 * 9.81 * max(h["D"] for h in halves.values()) / 2 / 1000
    push = 5.0 * max(h["D"] for h in halves.values())  # N mm: a finger's push at the outer edge
    inertia = len(links) * LINK_W * ((2 * LINK_R) ** 3 - (2 * ROD_R + 0.1) ** 3) / 12
    stress = push * LINK_R / inertia
    between = 2 * (spine + FIT) + sum(p["glass_edge"] for p in phones.values())
    closed = [round(L, 1), round(max(h["D"] for h in halves.values()), 1), round(thick, 1)]
    checks = [
        {"id": "size", "status": "pass", "detail": f"closed {closed[0]:g} x {closed[1]:g} x {closed[2]:g} mm, open {closed[0]:g} x {sum(h['D'] for h in halves.values()):.1f} x {max(h['T'] for h in halves.values()):.1f} mm; "
         f"the phones alone are {sum(p['t'] for p in phones.values()):g} mm of the thickness"},
        {"id": "links_hold", "status": "pass" if stress <= 12 else "fail", "detail": f"a 5 N push at the edge puts {stress:.1f} MPa in the links; printed PETG across its layers is good for about 25"},
        {"id": "stays_open", "status": "unknown", "detail": f"to stay at an angle the {len(links)} links must grip the rods with {1.3 * torque * 1000:.0f} mN m together; try it on one printed station and change link_hole_mm"},
    ]
    problems += [f"{c['id']}: {c['detail']}" for c in checks if c["status"] == "fail"]
    return {"schema": SCHEMA, "ok": not problems, "problems": problems, "checks": checks, "closed_mm": closed, "open_mm": [closed[0], round(sum(h["D"] for h in halves.values()), 1),
            round(max(h["T"] for h in halves.values()), 1)], "between_screens_mm": round(between, 1), "mass_g": {"printed": round(sum(h["print_g"] for h in halves.values())), "total": round(mass)},
            "upside_down": "left", "claim_boundary": BOUNDARY,
            "dims": {"L": L, "skin": skin, "back": back, "lip": lip, "spine": spine, "phones": phones, "halves": halves, "links": links, "station": station}}


PAINT = {"shell": (0.115, 0.125, 0.145), "device": (0.20, 0.21, 0.23), "glass": (0.008, 0.009, 0.012), "screen": (0.02, 0.03, 0.08), "metal": (0.62, 0.63, 0.65), "lens": (0.01, 0.01, 0.015)}


def build(got: dict[str, Any], out_dir: Path | str) -> list[str]:
    import cadquery as cq

    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    d = got["dims"]
    L, skin, back, lip, spine, links = (d[k] for k in ("L", "skin", "back", "lip", "spine", "links"))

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

    def half(p: dict[str, Any], h: dict[str, Any]) -> dict[str, Any]:
        D, T = h["D"], h["T"]
        rim = p["corner"] + skin
        # the outside: a phone's corners away from the fold, round over the back, and round at the fold so the halves roll
        body = box(0, L, -D, 0, -T, 0)
        body = body.edges("|Z and <Y").fillet(rim).edges("|Z and >Y").fillet(2.0)
        body = soft(body, "<Z", min(4.0, T / 2 - 0.5))
        roll = cq.Workplane("YZ").moveTo(0, 1).lineTo(0, -C).threePointArc((-C + C * math.sqrt(0.5), -C + C * math.sqrt(0.5)), (-C, 0)).lineTo(-C, 1).close().extrude(L + 2).translate((-1, 0, 0))
        body = body.cut(roll)
        x0, y1 = (L - p["w"]) / 2, -spine - FIT
        x1, y0 = x0 + p["w"], y1 - p["h"]
        z1, z0 = -lip, -lip - p["t"]
        pocket = box(x0 - FIT, x1 + FIT, y0 - FIT, y1 + FIT, z0 - FIT, 1, p["corner"] + FIT)
        pocket = soft(pocket, "<Z", 2.0)
        mouth = box(x0 - FIT, x1 + FIT, y0 - FIT, y1 + FIT, z1, 1, p["corner"] + FIT)
        # the lip that keeps the phone in: 1 mm over the glass at the four corners, nothing along the sides
        keep = box(x0 - FIT, x1 + FIT, y0 - FIT, y1 + FIT, z1, 0, p["corner"] + FIT).cut(box(x0 + 1.0, x1 - 1.0, y0 + 1.0, y1 - 1.0, z1 - 1, 1, p["corner"]))
        for a, b in (((x0 + 13, x1 - 13), (y0 - 2, y1 + 2)), ((x0 - 2, x1 + 2), (y0 + 13, y1 - 13))):
            keep = keep.cut(box(*a, *b, z1 - 1, 1))
        shell = body.cut(pocket).cut(mouth).union(keep.intersect(body))
        phone = soft(soft(box(x0, x1, y0, y1, z0, z1, p["corner"]), "<Z", 2.0), ">Z", 0.35)
        e = p["glass_edge"]
        glass = box(x0 + 0.7, x1 - 0.7, y0 + 0.7, y1 - 0.7, z1 - 0.5, z1, p["corner"] - 0.7)
        lit = box(x0 + e + 1.2, x1 - e - 1.2, y0 + e, y1 - e, z1 - 0.1, z1, max(p["corner"] - e, 1))
        eye = cq.Workplane("XY").circle(1.9).extrude(0.1).translate((x1 - e - 5.5, (y0 + y1) / 2, z1 - 0.1))
        lit = lit.cut(eye)
        parts = {"phone": phone.cut(glass), "glass": glass.cut(lit), "screen": lit}
        cam = p["camera"]
        if cam:
            cx0, cx1, cy0, cy1 = x0 + cam["x"], x0 + cam["x"] + cam["w"], y0 + cam["y"], y0 + cam["y"] + cam["h"]
            r = min(cam["w"], cam["h"]) * 0.3
            hole = box(cx0 - 0.6, cx1 + 0.6, cy0 - 0.6, cy1 + 0.6, -T - 1, z0 + 0.01, r + 0.6)
            shell = shell.cut(hole)
            island = soft(box(cx0, cx1, cy0, cy1, z0 - cam["t"], z0, r), "<Z", 0.6)
            n = 2 if max(cam["w"], cam["h"]) > 1.5 * min(cam["w"], cam["h"]) else 1
            size = min(cam["w"], cam["h"]) * 0.32
            for i in range(n):
                f = (i + 0.5) / n
                at = (cx0 + cam["w"] * f, (cy0 + cy1) / 2) if cam["w"] > cam["h"] else ((cx0 + cx1) / 2, cy0 + cam["h"] * f)
                lens = cq.Workplane("XY").circle(size).extrude(0.8).translate((*at, z0 - cam["t"]))
                island = island.cut(lens)
                parts[f"lens{i + 1}"] = lens
            parts["phone"] = parts["phone"].union(island)
        for a, b in p["keys"]:  # an open stretch of the outer edge, its ends eased
            slot = box(x0 + a, x0 + b, -D - 1, y0 + 0.01, z0 + p["t"] * 0.22, z1 - p["t"] * 0.12)
            shell = shell.cut(soft(slot, "|Y", 1.6))
            n = max(1, round((b - a) / 26))
            for i in range(n):  # the keys themselves, standing a little out of the phone
                ka, kb = x0 + a + (b - a) * i / n + 2.5, x0 + a + (b - a) * (i + 1) / n - 2.5
                parts["phone"] = parts["phone"].union(soft(box(ka, kb, y0 - 0.5, y0 + 0.5, z0 + p["t"] * 0.38, z0 + p["t"] * 0.66), "|Y", 0.8))
        q = p["port"]
        py, pz = y0 + q["at"], z0 + p["t"] / 2
        hole = soft(box(-1, x0 + 0.01, py - q["w"] / 2, py + q["w"] / 2, pz - q["h"] / 2, pz + q["h"] / 2), "|X", q["h"] / 2 - 0.05)
        shell = shell.cut(hole)
        parts["phone"] = parts["phone"].cut(soft(box(x0 - 1, x0 + 6, py - 4.5, py + 4.5, pz - 1.6, pz + 1.6), "|X", 1.55))
        for side in (-1, 1):
            for i in range(4):  # speaker and microphone beside the port
                shell = shell.cut(cq.Workplane("YZ").circle(0.9).extrude(skin + 2).translate((-1, py + side * (q["w"] / 2 + 6 + 3 * i), pz)))
        # the hinge: a slot for each link and the rod through all of it
        for x in links:
            shell = shell.cut(box(x - SLACK, x + LINK_W + SLACK, -C - LINK_R - SLACK, 1, -C - LINK_R - SLACK, 1))
        shell = shell.cut(along(-1, L + 1, -C, -C, ROD_R + 0.05))
        parts["shell"] = shell
        parts["rod"] = along(1.0, L - 1.0, -C, -C, ROD_R)
        return parts

    made = {k: half(d["phones"][k], d["halves"][k]) for k in ("left", "right")}

    def place(solid: Any, side: str, open_deg: float) -> Any:
        """The right half stays; the left one goes from flat beside it (180) to folded over it (0)."""
        if side == "right":
            return solid
        solid = solid.rotate((0, 0, 0), (0, 0, 1), 180).translate((L, 0, 0))  # beside it, faces up
        turn = (180.0 - open_deg) / 2
        a = math.radians(turn)
        # half the turn about the right rod carries the left rod with the links; the other half is about the left rod itself
        ly, lz = -C + 2 * C * math.cos(a), -C + 2 * C * math.sin(a)
        return solid.rotate((0, C, -C), (1, C, -C), 2 * turn).translate((0, ly - C, lz + C))

    def link(x: float, open_deg: float) -> Any:
        turn = (180.0 - open_deg) / 2
        flat = along(x, x + LINK_W, -C, -C, LINK_R).union(along(x, x + LINK_W, C, -C, LINK_R)).union(box(x, x + LINK_W, -C, C, -C - LINK_R, -C + LINK_R - 0.9))
        flat = flat.cut(along(x - 1, x + LINK_W + 1, -C, -C, ROD_R + 0.05)).cut(along(x - 1, x + LINK_W + 1, C, -C, ROD_R + 0.05))
        return flat.rotate((0, -C, -C), (1, -C, -C), turn)

    names = {"shell": "shell", "phone": "device", "glass": "glass", "screen": "screen", "rod": "rod"}
    files = []
    for f, deg, stand in (("fold_assembly.step", 0.0, False), ("fold_open.step", 128.0, False), ("fold_book.step", 150.0, True), ("fold_flat.step", 180.0, False)):
        asm = cq.Assembly(name=f[:-5])
        rows = [(f"{names.get(n, n)}_{side}", place(s, side, deg), PAINT["shell" if n == "shell" else "device" if n == "phone" else "metal" if n == "rod" else "lens" if n.startswith("lens") else n])
                for side, parts in made.items() for n, s in parts.items()]
        rows += [(f"hinge_link_{i + 1}", link(x, deg), PAINT["metal"]) for i, x in enumerate(links)]
        for name, solid, colour in rows:
            if stand:  # on its short end, like a book on a shelf
                solid = solid.rotate((0, 0, 0), (0, 1, 0), -90)
            asm.add(solid, name=name, color=cq.Color(*colour))
        asm.export(str(out / f)) if hasattr(asm, "export") else asm.save(str(out / f))
        files.append(f)
    printed = {"shell_left": made["left"]["shell"], "shell_right": made["right"]["shell"], "hinge_link": link(0.0, 180.0)}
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
