"""Believable solids of the parts machines are built from: motors, pumps, switches, boards, fans, extrusion, tanks and the rest.

    python -m hardware_splicer.part_models list
    python -m hardware_splicer.part_models make submersible_pump --params '{"outlet": 8}' --out pump.step

Each kind gives solids with real sizes, and named, coloured sub-parts. A shape comes from one of four places, and the result says which:

* ``drawn``: HS draws it from the figures in its ``figures`` line. Each figure has a page it was read from, or says ``estimated``.
* ``kicad``: parts on circuit boards, from KiCad's own library (CC-BY-SA 4.0 with KiCad's exception for designs made with it), fetched
  one by one through ``part_shapes``. One that cannot be had is left out and listed under ``left_out``.
* ``licensed``: another maker's CAD named in ``data/part_model_files.json`` with its licence, fetched when first wanted and refused if
  its SHA-256 differs. Nothing of theirs is kept in this repository.
* ``cq_warehouse`` (Apache-2.0), for screws, nuts and ball bearings, where it is installed; HS's plainer drawing where it is not.

``stand_in`` is true when the shape is typical of its kind and not of the part that was asked for: its name in the model then ends in
``stand-in``. A picture of a stand-in shows roughly what goes there. It is not evidence that the bought part fits.

Units are millimetres. The bodies of one part touch on flat faces and never overlap, so ``step_fit`` can judge a machine made of them.
The catalogue can be read without CadQuery; making a solid needs it.
"""
from __future__ import annotations

import argparse
import functools
import hashlib
import json
import math
import os
import re
import sys
import urllib.request
from pathlib import Path
from typing import Any, Callable

SCHEMA = "hardware_splicer.part_models.v1"
BOUNDARY = ("Shapes to show and to lay out a machine with. A stand-in is only typical of its kind, and a figure marked estimated was not read anywhere: "
            "measure the real part before anything is cut to fit it. A better picture is not evidence that something works.")
DATA = Path(__file__).with_name("data") / "part_model_files.json"
GAP = 0.1  # between round things, one inside the other: they are drawn as polygons when checked, and would seem to clash

STEEL, DARK_STEEL, ALUMINIUM, BRASS, COPPER, GOLD = (.70, .71, .73), (.27, .28, .30), (.80, .81, .83), (.79, .62, .30), (.80, .45, .28), (.86, .70, .34)
BLACK, DARK, GREY, LIGHT, WHITE, IVORY = (.055, .055, .06), (.14, .145, .155), (.45, .46, .48), (.74, .75, .76), (.93, .93, .91), (.88, .85, .76)
RED, GREEN, BLUE, YELLOW, ORANGE = (.78, .08, .07), (.10, .50, .24), (.08, .30, .66), (.93, .74, .10), (.90, .42, .10)
PCB_GREEN, PCB_BLUE, PCB_TEAL, PCB_BLACK = (.03, .27, .15), (.03, .17, .42), (.0, .37, .43), (.05, .06, .07)
RUBBER, CLEAR, WATER = (.09, .09, .095), (.86, .91, .93), (.42, .68, .80)
COLOURS = {k.lower(): v for k, v in globals().items() if k.isupper() and isinstance(v, tuple) and len(v) == 3 and all(isinstance(x, float) for x in v)}


class PartError(ValueError):
    """A part or a figure this file cannot make, in words for whoever asked."""


# --- drawing -----------------------------------------------------------------------------------------------------------------------
def _cq():
    import cadquery

    return cadquery


def _val(s: Any) -> Any:
    return s.val() if hasattr(s, "val") else s


def _where(at=(0, 0, 0), axis: str = "Z") -> Any:
    cq = _cq()
    turn = {"Z": None, "X": ((0, 1, 0), 90), "Y": ((1, 0, 0), -90), "-Z": ((1, 0, 0), 180), "-X": ((0, 1, 0), -90), "-Y": ((1, 0, 0), 90)}[axis.upper()]
    return cq.Location(cq.Vector(*at), cq.Vector(*turn[0]), turn[1]) if turn else cq.Location(cq.Vector(*at))


def moved(s: Any, at=(0, 0, 0), axis: str = "Z") -> Any:
    """Stand something drawn along Z along ``axis`` (X, Y, Z, or -X, -Y, -Z), then move it to ``at``."""
    return _val(s).moved(_where(at, axis))


def _soften(w: Any, which: str, r: float, how: str = "fillet") -> Any:
    """Round or bevel edges, less if the full radius will not go, and leave them sharp if none will."""
    for f in (1.0, 0.6, 0.3):
        if r <= 0:
            break
        try:
            out = getattr(w.edges(which) if which else w.edges(), how)(r * f)
            if out.val().isValid():
                return out
        except Exception:  # noqa: BLE001 - the kernel raises its own kinds
            continue
    return w


def box(w, d, h, at=(0, 0, 0), r=0.0, edge=0.0, axis="Z", both=True) -> Any:
    """A block standing on ``at``: r rounds its upright edges, edge the top (and, with both, the bottom) ones."""
    b = _cq().Workplane("XY").box(w, d, h, centered=(True, True, False))
    b = _soften(b, "|Z", min(r, w / 2 - 0.01, d / 2 - 0.01)) if r else b
    if edge:
        b = _soften(b, ">Z", edge)
        b = _soften(b, "<Z", edge) if both else b
    return moved(b, at, axis)


def cyl(d, h, at=(0, 0, 0), axis="Z", bore=0.0, edge=0.0, both=False) -> Any:
    c = _cq().Workplane("XY").circle(d / 2)
    c = (c.circle(bore / 2) if bore else c).extrude(h)
    if edge:
        c = _soften(c, ">Z", edge, "chamfer")
        c = _soften(c, "<Z", edge, "chamfer") if both else c
    return moved(c, at, axis)


def prism(sides, across, h, at=(0, 0, 0), axis="Z", bore=0.0) -> Any:
    p = _cq().Workplane("XY").polygon(sides, across / math.cos(math.pi / sides))
    return moved((p.circle(bore / 2) if bore else p).extrude(h), at, axis)


def flat(points, h, at=(0, 0, 0), axis="Z") -> Any:
    return moved(_cq().Workplane("XY").polyline([tuple(p) for p in points]).close().extrude(h), at, axis)


def turned(points, at=(0, 0, 0), axis="Z") -> Any:
    """A turned part from its half profile: points are (radius, height)."""
    return moved(_cq().Workplane("XZ").polyline([tuple(p) for p in points]).close().revolve(360, (0, 0, 0), (0, 1, 0)), at, axis)


def cut(s: Any, *tools: Any) -> Any:
    """Cut and keep one solid where one is left."""
    s = _val(s)
    tools = [_val(t) for t in tools if t is not None]
    return _one(s.cut(*tools)) if tools else s


def join(*things: Any) -> Any:
    first, *rest = (_val(t) for t in things)
    return _one(first.fuse(*rest).clean()) if rest else first


def _one(s: Any) -> Any:
    solids = s.Solids()
    return solids[0] if len(solids) == 1 else s


def along(points, d: float, bend: float = 0.0, bore: float = 0.0) -> Any:
    """A round tube or cable through ``points``, its corners bent with a radius (three times d if none is given)."""
    cq = _cq()
    p = [cq.Vector(*q) for q in points]
    if len(p) < 2 or any((b - a).Length < 0.01 for a, b in zip(p, p[1:])):
        raise PartError("a tube or cable needs at least two points, none on top of the next")
    bend, edges, start = bend or 3 * d, [], p[0]
    for a, b, c in zip(p, p[1:], p[2:]):
        u, v = (a - b).normalized(), (c - b).normalized()
        angle = math.acos(max(-1.0, min(1.0, u.dot(v))))
        if angle > math.pi - 0.01:
            continue
        reach = min(bend / math.tan(angle / 2), 0.48 * (a - b).Length, 0.48 * (c - b).Length)
        one, two, r = b + u * reach, b + v * reach, reach * math.tan(angle / 2)
        mid = b + (u + v).normalized() * (r / math.sin(angle / 2) - r)
        if (one - start).Length > 0.01:
            edges.append(cq.Edge.makeLine(start, one))
        edges.append(cq.Edge.makeThreePointArc(one, mid, two))
        start = two
    if (p[-1] - start).Length > 0.01:
        edges.append(cq.Edge.makeLine(start, p[-1]))
    path = cq.Workplane(obj=cq.Wire.assembleEdges(edges))
    plane = cq.Plane(origin=p[0], normal=(p[1] - p[0]).normalized())
    ring = cq.Workplane(plane).circle(d / 2)
    solid = ring.sweep(path)
    return _val(solid.cut(cq.Workplane(plane).circle(bore / 2).sweep(path))) if bore else _val(solid)


# --- one part ----------------------------------------------------------------------------------------------------------------------
class Part:
    def __init__(self) -> None:
        self.bodies: list[tuple[str, Any, tuple[float, float, float] | None, list | None]] = []  # name, solid, colour, [(face, colour)]
        self.points: dict[str, list[float]] = {}  # where other things go
        self.left_out: list[str] = []
        self.credits: list[str] = []

    def add(self, name: str, solid: Any, colour: tuple[float, float, float] | None, faces: list | None = None) -> None:
        solids = _val(solid).Solids()
        if len(solids) > 1:  # a cut can leave slivers; what is left of the part is one body, and a file's colour is kept only for single bodies
            solids.sort(key=lambda s: -s.Volume())
            whole = sum(s.Volume() for s in solids)
            solids = [s for s in solids if s.Volume() > 0.01 * whole]
        for i, s in enumerate(solids, 1):
            self.bodies.append((name if i == 1 else f"{name}_{i}", s, colour, faces))

    def move(self, at=(0, 0, 0), axis: str = "Z") -> "Part":
        loc = _where(at, axis)  # one and the same for a solid and its faces: the kernel takes two equal ones for different places, and the colours are lost
        self.bodies = [(n, s.moved(loc), c, [(f.moved(loc), k) for f, k in fs] if fs else None) for n, s, c, fs in self.bodies]
        return self

    def take(self, other: "Part", prefix: str = "") -> None:
        self.bodies += [(prefix + n, s, c, f) for n, s, c, f in other.bodies]
        self.left_out += other.left_out
        self.credits += [c for c in other.credits if c not in self.credits]


KINDS: dict[str, dict[str, Any]] = {}


def kind(name: str, title: str, words: str, figures: str, exact: str = "", group: str = "", frame: str = "", **defaults: Any) -> Callable:
    """Register a kind. ``figures`` says where its sizes come from; ``exact`` lists the part numbers it is drawn for."""
    def keep(make: Callable[[Part, dict[str, Any]], None]) -> Callable:
        KINDS[name] = {"title": title, "words": [w.strip() for w in words.split(",") if w.strip()], "figures": figures, "group": group, "frame": frame,
                       "exact": [w.strip().lower() for w in exact.split(",") if w.strip()], "defaults": defaults, "make": make}
        return make
    return keep


# --- shapes made elsewhere ----------------------------------------------------------------------------------------------------------
def _files() -> dict[str, dict[str, Any]]:
    return json.loads(DATA.read_text(encoding="utf-8"))["files"]


def _tools() -> Path:
    tools = os.environ.get("HARDWARE_SPLICER_TOOLS_DIR", "").strip()
    return Path(tools) if tools else Path.home() / ".cache" / "hardware-splicer"


def licensed_file(key: str) -> Path | None:
    """The file named in ``part_model_files.json``, fetched once; None when it cannot be had. A file with another hash is refused."""
    row = _files()[key]
    target = Path(os.environ.get("HARDWARE_SPLICER_PART_MODELS") or _tools() / "part-models") / f"{row['sha256'][:16]}.step"
    if not target.is_file():
        try:
            with urllib.request.urlopen(row["url"], timeout=30) as answer:  # noqa: S310 - fixed https addresses in this repository's own data
                data = answer.read(20 * 1024 * 1024)
        except (OSError, ValueError):
            return None
        if hashlib.sha256(data).hexdigest() != row["sha256"]:
            return None
        target.parent.mkdir(parents=True, exist_ok=True)
        part = target.with_suffix(f".{os.getpid()}")
        part.write_bytes(data)
        part.replace(target)
    return target if hashlib.sha256(target.read_bytes()).hexdigest() == row["sha256"] else None


def _here(module: str) -> Any:
    import importlib

    return importlib.import_module(f"hardware_splicer.{module}")


def step_bodies(path: Path) -> list[tuple[str, Any, tuple | None, list | None]]:
    """(name, solid, colour, face colours) for each solid of a STEP file, placed as the file places them."""
    return [(n.split("/")[-1], s, c, faces or None) for n, s, c, faces in _here("step_fit")._painted(Path(path)) if s is not None]


@functools.lru_cache(maxsize=None)
def _kicad(rel: str) -> tuple | None:
    part_shapes = _here("part_shapes")
    target = part_shapes.folder() / f"{rel}.step"
    if not part_shapes._fetch(f"{rel}.step", target):
        return None
    p = Part()
    p.bodies = step_bodies(target)
    if len(p.bodies) > 1:
        _untangle(p)
    return tuple(p.bodies)


KICAD_CREDIT = "Board parts: KiCad packages3D, CC-BY-SA 4.0 with the KiCad libraries exception, https://www.kicad.org/libraries/license/"


def board(p: Part, outline: Any, t: float, colour, on: list[tuple], holes: list[tuple] = (), name: str = "board") -> None:
    """A bare board from z = 0 up with real parts on it. ``on``: (sub-part name, KiCad library/shape, x, y, turn[, height]). Parts that go through the board get
    a hole round each leg."""
    cq, legs, placed = _cq(), [], []
    for label, rel, x, y, turn, *up in on:
        got = _kicad(rel)
        if got is None:
            p.left_out.append(f"{label} ({rel})")
            continue
        loc = cq.Location(cq.Vector(x, y, t + (up[0] if up else 0)), cq.Vector(0, 0, 1), turn)
        for i, (_, solid, plain, faces) in enumerate(got):
            placed.append((label if len(got) == 1 else f"{label}_{i + 1}", solid.moved(loc), plain or LIGHT, [(f.moved(loc), c) for f, c in faces] if faces else None))
    for _, solid, _, _ in placed:
        b = solid.BoundingBox()
        if b.zmin < t - 0.3:
            slab = cq.Workplane("XY").box(b.xlen + 2, b.ylen + 2, t).translate((b.center.x, b.center.y, t / 2 - 0.02)).val()
            for leg in solid.intersect(slab).Solids():
                q = leg.BoundingBox()
                legs.append(box(q.xlen + 0.24, q.ylen + 0.24, t + 2, (q.center.x, q.center.y, -1)))
    bare = cut(outline, *[cyl(d, t + 2, (x, y, -1)) for x, y, d in holes], *legs)
    sunk = [s for _, s, _, _ in placed if s.BoundingBox().zmin < t - 0.02 and bare.intersect(s).Volume() > 0.2]
    p.add(name, cut(bare, *[_grown(s, 0.06) for s in sunk]), colour)
    for row in placed:
        p.add(*row)
    if placed:
        p.credits.append(KICAD_CREDIT)


def header(p: Part, n: int, at, name: str, along_: str = "X", down: float = 0.0, socket: bool = False, rows: int = 1) -> None:
    """A strip of n pins, 2.54 mm apart, starting at ``at``: a black strip with gold pins, or a socket strip 8.5 mm high."""
    x, y, z = at
    length = n * 2.54
    size = (length, 2.5 * rows) if along_ == "X" else (2.5 * rows, length)
    mid = (x + (n - 1) * 1.27 if along_ == "X" else x, y if along_ == "X" else y + (n - 1) * 1.27)
    places = [(x + i * 2.54 if along_ == "X" else x, y if along_ == "X" else y + i * 2.54) for i in range(n)]
    if socket:
        strip = box(*size, 8.5, (*mid, z))
        slots = [box(0.9, 0.9, 4, (a, b, z + 4.5)) for a, b in places]
        p.add(f"{name}_plastic", cut(strip, *slots), BLACK)
        return
    rise = z if down <= 0 else z - 2.5 - down
    strip = box(*size, 2.5, (*mid, z if down <= 0 else z - 2.5))
    pins = [box(0.64, 0.64, 8.5 if down <= 0 else 2.5 + down, (a, b, rise)) for a, b in places]
    p.add(f"{name}_plastic", cut(strip, *[box(0.66, 0.66, 40, (a, b, z - 20)) for a, b in places]), BLACK)
    for i, q in enumerate(pins, 1):
        p.add(f"{name}_pin{i}_brass", q, GOLD)


# --- motors ------------------------------------------------------------------------------------------------------------------------
NEMA = {17: dict(face=42.3, pitch=31.0, boss=22.0, shaft=5.0, screw=3.0), 23: dict(face=56.4, pitch=47.14, boss=38.1, shaft=6.35, screw=5.0)}


@kind("stepper", "Stepper motor, NEMA 17 or 23", "nema17, nema 17, nema23, nema 23, stepper motor, 17hs", "NEMA 17 face 42.3, holes 31, boss 22, shaft 5 mm: "
      "https://www.hta3d.com/en/nema-17-stepper-motor-17hs3401-42hs34-42-34-5mm-d-shaft; NEMA 23 from memory of NEMA ICS 16, estimated", exact="nema17, nema 17, 17hs", group="motion",
      frame="front face at z = 0, shaft up +Z, body below; mounting holes at (+-pitch/2, +-pitch/2)", size=17, length=40.0, shaft_length=24.0)
def _stepper(p: Part, a: dict[str, Any]) -> None:
    n = NEMA.get(int(a["size"]))
    if n is None:
        raise PartError("size must be 17 or 23")
    f, L, half = n["face"], a["length"], n["pitch"] / 2
    corner = f * 0.105
    spots = [(x * half, y * half) for x in (-1, 1) for y in (-1, 1)]
    block = lambda w, h, z, c: _val(_soften(_cq().Workplane("XY").box(w, w, h, centered=(True, True, False)), "|Z", c, "chamfer").translate((0, 0, z)))  # noqa: E731
    front, rear = 8.0, 9.5
    cap = join(block(f, front, -front, corner), cyl(n["boss"], 2, (0, 0, 0)))
    cap = cut(cap, cyl(n["shaft"] + 4, 20, (0, 0, -10)), *[cyl(n["screw"], 4.5, (x, y, -4.5)) for x, y in spots])
    p.add("front_cap_aluminium", cap, ALUMINIUM)
    p.add("bearing_steel", cyl(n["shaft"] + 4 - 2 * GAP, front, (0, 0, -front), bore=n["shaft"] + 2 * GAP), STEEL)
    stack = block(f - 0.3, L - front - rear, -(L - rear), f * 0.17)
    p.add("stack_black", stack, DARK)
    back = cut(block(f, rear, -L, corner), *[cyl(5.6, 3.2, (x, y, -L)) for x, y in spots])
    socket = box(16.2, 6.2, 5.6, (0, -f / 2 + 3, -L + 2.6))
    p.add("rear_cap_aluminium", cut(back, socket), ALUMINIUM)
    p.add("plug_white", cut(box(16, 6.8, 5.6, (0, -f / 2 + 2.6 - 0.1, -L + 2.6)), box(14, 5, 4, (0, -f / 2 + 0.6, -L + 3.4))), WHITE)
    for i, (x, y) in enumerate(spots, 1):
        p.add(f"screw{i}", cut(cyl(5.3, 2.8, (x, y, -L + 0.4)), prism(6, 2.5, 1.6, (x, y, -L + 0.3))), STEEL)
    s = cyl(n["shaft"], a["shaft_length"] + front, (0, 0, -front), edge=0.4)
    p.add("shaft_steel", cut(s, box(n["shaft"], 2, max(a["shaft_length"] - 5, 1), (0, n["shaft"] / 2 + 0.5, 5))), STEEL)
    p.points.update(shaft=[0, 0, a["shaft_length"]], face=[0, 0, 0], plug=[0, -f / 2, -L + 5])


@kind("gearmotor", "Small DC gear motor, round", "gearmotor, gear motor, geared motor, jga25, 25ga, ga25, dc gear motor, worm gear motor", "JGA25-370: gearbox 25 mm, can 24.4 x 30.8 mm, 4 mm D shaft: "
      "https://rcdrone.top/products/jga25-370-dc-gear-motor; face screws 17 mm apart estimated", exact="jga25-370, jga25", group="motion", frame="front face at z = 0, shaft up +Z, gearbox and motor below",
      gearbox_d=25.0, gearbox_length=21.0, can_d=24.4, can_length=30.8, shaft_d=4.0, shaft_length=9.5, shaft_offset=0.0)
def _gearmotor(p: Part, a: dict[str, Any]) -> None:
    D, G, o = a["gearbox_d"], a["gearbox_length"], a["shaft_offset"]
    spots = [(D * 0.34 * s, 0) for s in (-1, 1)]
    gear = cut(cyl(D, G, (0, 0, -G), edge=0.4, both=True), cyl(a["shaft_d"] + 2 * GAP, 12, (0, o, -11)), *[cyl(2.5, 4, (x, y, -4)) for x, y in spots],
               *[cut(cyl(D + 2, 0.5, (0, 0, -z)), cyl(D - 0.6, 0.5, (0, 0, -z))) for z in (3.2, G - 2.5)])
    p.add("gearbox_steel", gear, STEEL)
    p.add("boss_brass", cyl(a["shaft_d"] + 3, 2.4, (0, o, 0), bore=a["shaft_d"] + 2 * GAP), BRASS)
    p.add("shaft_steel", cut(cyl(a["shaft_d"], a["shaft_length"] + 11, (0, o, -11), edge=0.3), box(a["shaft_d"], 2, a["shaft_length"] - 1.8, (0, o + a["shaft_d"] / 2 + 0.5, 2.6))), STEEL)
    _can(p, a["can_d"], a["can_length"], -G)
    p.points.update(shaft=[0, o, a["shaft_length"]], face=[0, 0, 0])


def _can(p: Part, d: float, L: float, top: float, colour=STEEL) -> None:
    """A brushed motor's can hanging from z = top: two flats, vents, a plastic end with two tabs."""
    end = min(3.0, L * 0.12)
    can = cut(cyl(d, L - end, (0, 0, top - L + end), edge=min(1.0, d * 0.05)), *[box(d, d, L + 2, (0, s * (d / 2 + d * 0.43), top - L - 1)) for s in (-1, 1)],
              *[box(2.2, 3, L * 0.2, (s * d / 2, 0, top - L * 0.45)) for s in (-1, 1)])
    p.add("can_steel", can, colour)
    p.add("end_plastic", cut(cyl(d * 0.92, end, (0, 0, top - L), edge=0.0), *[box(d, d, end + 2, (0, s * (d / 2 + d * 0.43), top - L - 1)) for s in (-1, 1)]), BLACK)
    for i, s in enumerate((-1, 1), 1):
        p.add(f"tab{i}_brass", cut(box(2.4, 0.5, 4.5, (s * d * 0.3, 0, top - L - 4.5)), cyl(1.0, 2, (s * d * 0.3, 1, top - L - 3), "-Y")), BRASS)


@kind("dc_motor", "Brushed DC motor, can type", "dc motor, brushed motor, carriage motor, 130 motor, 370 motor, 385 motor, 550 motor, 775 motor", "outside sizes are what the caller gives; 28 x 38 mm with a 3 mm "
      "shaft is estimated for a printer's carriage motor", group="motion", frame="front face at z = 0, shaft up +Z, can below", d=28.0, length=38.0, shaft_d=3.0, shaft_length=12.0, boss_d=10.0)
def _dc_motor(p: Part, a: dict[str, Any]) -> None:
    d, bore = a["d"], cyl(a["shaft_d"] + 2 * GAP, 12, (0, 0, -8))
    _can(p, d, a["length"], 0)
    name, can, colour, _ = p.bodies[0]
    p.bodies[0] = (name, cut(join(can, cyl(a["boss_d"], 1.8, (0, 0, 0), edge=0.4)), bore, *[cyl(2.5, 3, (s * d * 0.31, 0, -3)) for s in (-1, 1)]), colour, None)
    p.add("shaft_steel", cyl(a["shaft_d"], a["shaft_length"] + 8, (0, 0, -8), edge=0.3), STEEL)
    p.points.update(shaft=[0, 0, a["shaft_length"]], face=[0, 0, 0])


def _grown(s: Any, by: float) -> Any:
    """The same solid a little larger, about its own middle: what is cut with it clears it."""
    cq, b = _cq(), s.BoundingBox()
    c = b.center
    return s.moved(cq.Location(cq.Vector(-c.x, -c.y, -c.z))).scale(1 + by / max(b.xlen, b.ylen, b.zlen)).moved(cq.Location(c))


def _untangle(p: Part, ease: float = 0.05, least: float = 0.05) -> None:
    """Where two bodies of a licensed file run into each other, the larger one gives way."""
    order = sorted(range(len(p.bodies)), key=lambda i: p.bodies[i][1].Volume())
    for k, small in enumerate(order):
        for big in order[k + 1:]:
            n, s, c, f = p.bodies[big]
            other = p.bodies[small][1]
            if s.intersect(_grown(other, ease)).Volume() > least:
                left = s.cut(_grown(other, ease)).Solids()
                if left:  # a face the cut changed takes the colour most of the body has
                    most = max({k for _, k in f}, key=lambda k: sum(q.Area() for q, j in f if j == k)) if f else c
                    p.bodies[big] = (n, max(left, key=lambda q: q.Volume()), c or most, f)


def _outside(p: Part, key: str, paint: list[tuple[str, tuple]], ease: float = 0.08) -> None:
    """A licensed file's solids, named and coloured in the order given (the largest first)."""
    path = licensed_file(key)
    if path is None:
        raise PartError(f"the licensed model for {key} could not be fetched, and HS does not draw one in its place; try again with a network")
    got = sorted(step_bodies(path), key=lambda b: -b[1].Volume())
    for i, (_, s, own, _f) in enumerate(got):
        name, colour = paint[min(i, len(paint) - 1)]
        p.add(name if i < len(paint) else f"{name}{i + 1}", s, colour or own or LIGHT)
    _untangle(p, ease, 0.0)
    p.credits.append(_files()[key]["credit"])


@kind("stepper_28byj48", "28BYJ-48 geared stepper motor", "28byj-48, 28byj48, 28byj", "licensed CAD file, see part_model_files.json", exact="28byj-48, 28byj48", group="motion", frame="as in the maker's file; the result gives its outside box")
def _byj(p: Part, a: dict[str, Any]) -> None:
    _outside(p, "28byj48", [("can_steel", STEEL), ("cover_plastic", BLUE), ("shaft_brass", BRASS)], ease=0.3)


@kind("gearmotor_tt", "Yellow TT gear motor for small robots", "tt motor, tt gear, yellow gear motor, robot car motor", "licensed CAD file, see part_model_files.json", exact="tt", group="motion", frame="as in the maker's file; the result gives its outside box")
def _tt(p: Part, a: dict[str, Any]) -> None:
    path = licensed_file("tt_gearmotor")
    if path is None:
        raise PartError("the licensed model of the TT motor could not be fetched; use gearmotor, or try again with a network")
    paint = {"yellow": ("gearbox_yellow", YELLOW), "metal": ("can_steel", STEEL), "plastic": ("end_plastic", BLACK), "axis": ("shaft_steel", STEEL), "white": ("output_white", WHITE), "transparent": ("strap_clear", CLEAR)}
    for name, s, own, _ in step_bodies(path):
        label, colour = paint.get(name.lower(), (name, own or LIGHT))
        p.add(label, s, colour)
    _untangle(p, 0.15)
    p.credits.append(_files()["tt_gearmotor"]["credit"])


@kind("servo", "Hobby servo", "servo, sg90, mg90, mg996", "SG90 https://static.rapidonline.com/pdf/37-1330t.pdf; MG996R https://core-electronics.com.au/mg996r-metal-gear-servo-11-kg-cm.html; heights estimated",
      exact="sg90, mg996", group="motion", frame="mounting ears' underside at z = 0, output shaft up +Z over (0, 0)", big=False)
def _servo(p: Part, a: dict[str, Any]) -> None:
    L, W, F, hole, up, down, ex = (40.7, 19.7, 54.0, 4.3, 10.0, 27.0, 10.0) if a["big"] else (22.6, 12.0, 32.2, 2.2, 6.5, 16.0, 5.9)
    colour, x = (DARK if a["big"] else BLUE), -(L / 2 - ex)
    p.add("case_plastic", box(L, W, down, (x, 0, -down), r=0.8), colour)
    rows = (-5, 5) if a["big"] else (0,)
    ears = cut(box(F, W, 2.5, (x, 0, 0), r=0.8), *[cyl(hole, 6, (x + s * (F + L) / 4, y, -1)) for s in (-1, 1) for y in rows])
    p.add("ears_plastic", ears, colour)
    p.add("lid_plastic", join(box(L, W, up, (x, 0, 2.5), r=0.8, edge=0.5, both=False), cyl(W, up + 3.5, (0, 0, 2.5), edge=0.4)), colour)
    z = 2.5 + up + 3.5
    p.add("spline_brass", cyl(W * 0.4, 3, (0, 0, z), edge=0.3), WHITE if not a["big"] else BRASS)
    p.add("horn_plastic", join(cyl(W * 0.58, 2.6, (0, 0, z + 3)), cut(box(W * 1.4, W * 0.36, 2.0, (W * 0.7, 0, z + 3), r=W * 0.17), *[cyl(1.2, 9, (W * (0.6 + 0.22 * i), 0, z)) for i in range(4)])), WHITE)
    p.points.update(horn=[0, 0, z + 5.6])


# --- moving parts --------------------------------------------------------------------------------------------------------------------
def _teeth(n: int, d: float, w: float, bottom: float) -> Any:
    """GT2 pulley teeth: a wheel with n round grooves 2 mm apart."""
    wheel = cyl(d, w, (0, 0, bottom))
    r = d / 2 - 0.15
    return cut(wheel, *[cyl(1.1, w + 2, (r * math.cos(2 * math.pi * i / n), r * math.sin(2 * math.pi * i / n), bottom - 1)) for i in range(n)])


@kind("gt2_pulley", "GT2 timing pulley with set screws", "gt2 pulley, drive pulley, timing pulley, gt2 20t, gt2-20t, belt pulley, pulley", "20 teeth: flange 16, hub to flange 16, teeth 7 wide: https://www.hta3d.com/en/powge-gt2-20t-drive-pulley-for-6-mm-belt-5-mm-bore; other "
      "sizes worked out from the 2 mm pitch", exact="gt2", group="motion", frame="axis Z, hub from z = 0, the belt runs round z = belt_z in the result", teeth=20, bore=5.0, belt=6.0)
def _pulley(p: Part, a: dict[str, Any]) -> None:
    n, bore = int(a["teeth"]), a["bore"]
    if n < 12 or bore > n * 2 / math.pi - 4:
        raise PartError("a GT2 pulley needs at least 12 teeth and a bore that leaves metal round it")
    od, w = n * 2 / math.pi - 0.51, a["belt"] + 1
    fl = od + 3.8
    hub = 16 - 1 - 1 - w if w < 9 else 7
    body = join(cyl(fl, hub, (0, 0, 0), edge=0.5, both=True), cyl(fl, 1, (0, 0, hub)), _teeth(n, od, w, hub + 1), cyl(fl, 1, (0, 0, hub + 1 + w)))
    screw = cyl(3.08, fl, (0, 0, hub / 2), "X")
    p.add("pulley_aluminium", cut(body, cyl(bore, 60, (0, 0, -5)), screw), ALUMINIUM)
    p.add("setscrew_steel", cut(cyl(3.0, 3, (fl / 2 - 3.4, 0, hub / 2), "X"), prism(6, 1.5, 2, (fl / 2 - 2, 0, hub / 2), "X")), DARK_STEEL)
    p.points.update(belt=[0, 0, hub + 1 + w / 2], top=[0, 0, hub + 2 + w])


@kind("gt2_idler", "GT2 idler pulley on a bearing", "idler, idler pulley, gt2 idler", "20 teeth: flange 18, 8.5 wide, bore 5: https://www.handsontec.com/dataspecs/linear%20motion/GT2-pulley.pdf", exact="gt2", group="motion", frame="axis Z, z = 0 to 8.5, belt at 4.25", teeth=20, bore=5.0, smooth=False)
def _idler(p: Part, a: dict[str, Any]) -> None:
    n = int(a["teeth"])
    od = n * 2 / math.pi - 0.51
    wheel = cyl(od, 6.5, (0, 0, 1)) if a["smooth"] else _teeth(n, od, 6.5, 1)
    p.add("wheel_aluminium", cut(join(cyl(18 if n == 20 else od + 5.8, 1, (0, 0, 0)), wheel, cyl(18 if n == 20 else od + 5.8, 1, (0, 0, 7.5))), cyl(9.6, 30, (0, 0, -5))), ALUMINIUM)
    p.add("bearing_steel", cyl(9.6 - 2 * 0.04, 8.5, (0, 0, 0), bore=a["bore"]), STEEL)
    p.points.update(belt=[0, 0, 4.25])


@kind("gt2_belt", "GT2 timing belt round two pulleys", "gt2 belt, timing belt, gt2-6mm, gt2 6 mm, open belt, belt loop, belt", "2 mm pitch, 6 mm wide, about 1.5 mm thick with teeth, the common GT2 belt; estimated", exact="gt2", group="motion",
      frame="pulley axes along Z at (0, 0) and (distance, 0), belt centred on z = 0; gap: [from, to] leaves the lower run open for a clamp", distance=200.0, teeth=20, teeth_far=20, width=6.0, gap=None)
def _belt(p: Part, a: dict[str, Any]) -> None:
    cq, L, w = _cq(), a["distance"], a["width"]
    r1, r2 = (int(n) / math.pi - 0.255 + 0.06 for n in (a["teeth"], a["teeth_far"]))  # just clear of the tips of the pulley's teeth
    if L < r1 + r2 + 5:
        raise PartError("the pulleys are too close together for a belt")

    def loop(grow: float) -> Any:
        q1, q2 = r1 + grow, r2 + grow
        if abs(q1 - q2) >= L:
            raise PartError("the pulleys are too close together for their sizes")
        s = math.asin((q1 - q2) / L)
        n = (math.sin(s), math.cos(s))
        return (cq.Workplane("XY").moveTo(q1 * n[0], q1 * n[1]).lineTo(L + q2 * n[0], q2 * n[1]).threePointArc((L + q2, 0), (L + q2 * n[0], -q2 * n[1]))
                .lineTo(q1 * n[0], -q1 * n[1]).threePointArc((-q1, 0), (q1 * n[0], q1 * n[1])).close().extrude(w).translate((0, 0, -w / 2)))
    band = loop(1.35).cut(loop(0.0))
    notches = [box(1.0, 0.7, w + 2, (r1 + 4 + 2 * i, side * (r1 + 0.1), -w / 2 - 1)) for side in (-1, 1) for i in range(int((L - r1 - r2 - 8) / 2))] if abs(r1 - r2) < 0.1 and L <= 260 else []
    solid = cut(band, *notches)
    if a["gap"]:
        lo, hi = a["gap"]
        solid = cut(solid, box(hi - lo, 6, w + 2, ((lo + hi) / 2, -r1 - 0.7, -w / 2 - 1)))
    p.add("belt_rubber", solid, RUBBER)
    p.points.update(upper_run=[L / 2, r1 + 1.35, 0], lower_run=[L / 2, -r1 - 1.35, 0])


@kind("rod", "Smooth steel rod or shaft", "smooth rod, linear rod, steel rod, shaft, axle, guide rod", "diameter and length as given", exact="rod, shaft", group="motion", frame="along +Z from z = 0", d=8.0, length=200.0)
def _rod(p: Part, a: dict[str, Any]) -> None:
    p.add("rod_steel", cyl(a["d"], a["length"], edge=min(0.6, a["d"] * 0.08), both=True), STEEL)


@kind("leadscrew", "T8 lead screw with its brass nut", "lead screw, leadscrew, t8, trapezoidal screw", "8 mm screw; nut flange 22, body 10.2 x 15, four 3.5 mm holes on 16 mm: the common T8 nut, estimated; the thread is shown as shallow rings",
      group="motion", frame="along +Z from z = 0; nut flange's underside at nut_z", length=200.0, nut_z=60.0)
def _leadscrew(p: Part, a: dict[str, Any]) -> None:
    L, n = a["length"], a["nut_z"]
    step = max(2.0, L / 90)
    rings = [cyl(9, step * 0.4, (0, 0, 2 + i * step), bore=7.1) for i in range(int((L - 4) / step))]
    p.add("screw_steel", cut(cyl(8, L, edge=0.6, both=True), *rings), STEEL)
    nut = join(cyl(22, 3.5, (0, 0, n)), cyl(10.2, 15, (0, 0, n - 1.5)))
    p.add("nut_brass", cut(nut, cyl(8.05, 30, (0, 0, n - 8)), *[cyl(3.5, 9, (8 * math.cos(q), 8 * math.sin(q), n - 2)) for q in (math.pi / 4 + i * math.pi / 2 for i in range(4))]), BRASS)
    p.points.update(nut=[0, 0, n])


@kind("bearing", "Deep groove ball bearing", "608, 625, 688, 6001, 6202, ball bearing, bearing", "608: 22 x 8 x 7 https://www.skf.com/hr/products/rolling-bearings/ball-bearings/deep-groove-ball-bearings/productid-608; others as given", exact="608", group="motion",
      frame="axis Z, z = 0 to width", od=22.0, bore=8.0, width=7.0)
def _bearing(p: Part, a: dict[str, Any]) -> None:
    D, d, w = a["od"], a["bore"], a["width"]
    if D - d < 4:
        raise PartError("od must be at least 4 mm more than bore")
    t = (D - d) / 2
    p.add("outer_steel", cyl(D, w, bore=D - t * 0.5, edge=0.0), STEEL)
    p.add("inner_steel", cyl(d + t * 0.5, w, bore=d), STEEL)
    p.add("seal_rubber", cyl(D - t * 0.5, w - 0.6, (0, 0, 0.3), bore=d + t * 0.5), DARK)


@kind("linear_bearing", "Linear ball bearing LM8UU", "lm8uu, linear bearing", "15 x 24 x 8: THK LM sheet named in data/donor_geometry.json", exact="lm8uu", group="motion", frame="axis Z, z = 0 to 24", od=15.0, bore=8.0, length=24.0)
def _lm(p: Part, a: dict[str, Any]) -> None:
    D, L = a["od"], a["length"]
    rings = [cyl(D + 1, 1.1, (0, 0, z), bore=D - 0.7) for z in (2.2, L - 3.3)]
    p.add("sleeve_steel", cut(cyl(D, L, bore=D - 2.4, edge=0.3, both=True), *rings), STEEL)
    p.add("seal_rubber", cyl(D - 2.4, L - 1, (0, 0, 0.5), bore=a["bore"] + 2 * GAP), DARK)


@kind("pillow_block", "Pillow block bearing KP08", "kp08, pillow block, bearing block", "KP08: 55 long, holes 42 apart, shaft 15 above the base; the usual seller's figures, estimated", exact="kp08", group="motion", frame="base on z = 0, shaft along Y at height 15", bore=8.0)
def _pillow(p: Part, a: dict[str, Any]) -> None:
    foot = cut(box(55, 13, 5, r=3), *[box(7, 4.8, 9, (s * 21, 0, -2), r=2.3) for s in (-1, 1)])
    body = cut(join(foot, cyl(29, 13, (0, -6.5, 15), "Y"), box(26, 13, 10, (0, 0, 4))), cyl(22, 20, (0, -10, 15), "Y"))
    p.add("housing_zinc", body, LIGHT)
    p.add("bearing_steel", cyl(22 - 0.08, 13, (0, -6.5, 15), "Y", bore=a["bore"] + 2 * GAP), STEEL)


@kind("coupler", "Shaft coupler, cut-spiral", "coupler, coupling, shaft coupling", "19 x 25 mm, the common 5 to 8 mm coupler, estimated", group="motion", frame="axis Z, z = 0 to 25", d=19.0, length=25.0, bore_low=5.0, bore_high=8.0)
def _coupler(p: Part, a: dict[str, Any]) -> None:
    D, L = a["d"], a["length"]
    cuts = [cut(cyl(D + 2, 0.9, (0, 0, L * 0.36 + i * L * 0.09)), box(D * 0.35, D * 0.5, 3, (D * 0.5 * (-1) ** i, 0, L * 0.36 + i * L * 0.09 - 1))) for i in range(4)]
    p.add("coupler_aluminium", cut(cyl(D, L, edge=0.6), cyl(a["bore_low"] + 2 * GAP, L / 2, (0, 0, 0)), cyl(a["bore_high"] + 2 * GAP, L / 2 + 1, (0, 0, L / 2)), *cuts,
                                   *[cyl(3.4, D, (0, 0, z), "Y") for z in (L * 0.15, L * 0.85)]), ALUMINIUM)


# --- frame and fixings -------------------------------------------------------------------------------------------------------------
@kind("extrusion", "Aluminium slot extrusion", "2020, 2040, 3030, 4040, v-slot, t-slot, extrusion, aluminium profile, aluminum profile, aluminium rail", "20 mm grid with 6 mm slots, the shape of the 2020 profile HS checks salvage against; corner detail estimated", exact="2020, 2040, 3030, 4040, extrusion", group="frame",
      frame="along +Z from z = 0, centred on the axis", size=[20, 20], length=200.0)
def _extrusion(p: Part, a: dict[str, Any]) -> None:
    w, d = a["size"]
    grid = 30 if w % 30 == 0 and d % 30 == 0 else 40 if (w, d) == (40, 40) else 20
    L, k = a["length"], grid / 20
    s = box(w, d, L, r=1.2)
    cutters = []
    mouth, neck, wide, deep = 6.0 * min(k, 1.35), 1.8 * k, 11.0 * k, 6.1 * k
    def slot(x, y, turn):
        t = _cq().Workplane("XY").polyline([(-mouth / 2, 1), (-mouth / 2, -neck), (-wide / 2, -neck), (-wide / 2, -neck - 1.4 * k), (-3.0 * k, -deep), (3.0 * k, -deep), (wide / 2, -neck - 1.4 * k), (wide / 2, -neck), (mouth / 2, -neck), (mouth / 2, 1)]).close().extrude(L + 2)
        cutters.append(_val(t.rotate((0, 0, 0), (0, 0, 1), turn).translate((x, y, -1))))
    nx, ny = int(w / grid), int(d / grid)
    for i in range(nx):
        x = (i - (nx - 1) / 2) * grid
        slot(x, d / 2, 0)
        slot(x, -d / 2, 180)
        for j in range(ny):
            cutters.append(cyl(4.3 * k, L + 2, (x, (j - (ny - 1) / 2) * grid, -1)))
    for j in range(ny):
        y = (j - (ny - 1) / 2) * grid
        slot(w / 2, y, -90)
        slot(-w / 2, y, 90)
    p.add("profile_aluminium", cut(s, *cutters), ALUMINIUM)


HEADS = {"socket": (1.72, 1.0), "button": (1.9, 0.55), "pan": (1.95, 0.62), "hex": (1.7, 0.68), "countersunk": (1.9, 0.55)}


def _warehouse(what: str, **kw: Any) -> Any:
    """A solid from cq_warehouse, or None where it is not installed or has no such size."""
    try:
        if what == "nut":
            from cq_warehouse.fastener import HexNut as C
        else:
            from cq_warehouse import fastener
            C = getattr(fastener, what)
        s = C(simple=True, **kw)
        s = s.cq_object if hasattr(s, "cq_object") else s
        s = _val(s)
        return s.Solids()[0] if s.Solids() and s.isValid() else None
    except Exception:  # noqa: BLE001 - its sizes come from tables and fail in many ways
        return None


PITCH = {2: 0.4, 2.5: 0.45, 3: 0.5, 4: 0.7, 5: 0.8, 6: 1.0, 8: 1.25, 10: 1.5}


@kind("screw", "Machine screw", "screw, bolt, socket head, shcs, m3x, m4x, m5x, m3 x, m5 x", "ISO 4762, 7380, 7045, 4017 and 10642 through cq_warehouse, or the usual proportions of those heads where it is not installed; plain shank, thread not drawn", exact="screw, bolt, m2, m3, m4, m5, m6, m8", group="fixing",
      frame="underside of the head at z = 0, shank down -Z (a countersunk head's top is at z = 0)", d=3.0, length=10.0, head="socket", colour="steel")
def _screw(p: Part, a: dict[str, Any]) -> None:
    d, L, head = float(a["d"]), a["length"], str(a["head"])
    if head not in HEADS:
        raise PartError("head must be one of " + ", ".join(HEADS))
    maker = {"socket": ("SocketHeadCapScrew", "iso4762"), "button": ("ButtonHeadScrew", "iso7380_1"), "pan": ("PanHeadScrew", "iso14583"), "hex": ("HexHeadScrew", "iso4017"), "countersunk": ("CounterSunkScrew", "iso10642")}[head]
    s = _warehouse(maker[0], size=f"M{d:g}-{PITCH[d]:g}", length=L, fastener_type=maker[1]) if d in PITCH else None
    if s is not None:
        p.credits.append("Screws and nuts: cq_warehouse, Apache-2.0, https://github.com/gumyr/cq_warehouse")
        if s.BoundingBox().zmin > -0.5 * L:  # drawn the other way up in some versions
            s = moved(s, (0, 0, 0), "-Z")
    else:
        D, H = (d * HEADS[head][0], d * HEADS[head][1])
        shank = cyl(d, L, (0, 0, -L))
        if head == "countersunk":
            s = cut(join(shank, turned([(0, -H), (d / 2, -H), (D / 2, 0), (0, 0)])), prism(6, d * 0.6, d * 0.35, (0, 0, -d * 0.35)))
        elif head == "hex":
            s = join(shank, prism(6, D, H))
        elif head == "socket":
            s = cut(join(shank, cyl(D, H, edge=d * 0.08)), prism(6, d * 0.83, H * 0.6, (0, 0, H * 0.45)))
        else:
            s = cut(join(shank, _val(_soften(_cq().Workplane("XY").circle(D / 2).extrude(H), ">Z", H * 0.75))), prism(6, d * 0.62, H, (0, 0, H * 0.35)))
    p.add("screw_steel", s, _colour(a["colour"]))
    p.points.update(tip=[0, 0, -L])


@kind("nut", "Hexagon nut", "hex nut, m3 nut, m5 nut, nut", "ISO 4032 through cq_warehouse, or its usual proportions", exact="nut", group="fixing", frame="z = 0 to its height, axis Z", d=3.0)
def _nut(p: Part, a: dict[str, Any]) -> None:
    d = float(a["d"])
    af = {3: 5.5, 4: 7, 5: 8, 6: 10, 8: 13}.get(d, d * 1.7)
    p.add("nut_steel", prism(6, af, {3: 2.4, 4: 3.2, 5: 4.7, 6: 5.2, 8: 6.8}.get(d, d * 0.8), bore=d + 2 * GAP), STEEL)  # heights: ISO 4032


@kind("washer", "Flat washer", "washer", "ISO 7089 proportions, estimated", exact="washer", group="fixing", frame="z = 0 to 0.1 d, axis Z", d=3.0)
def _washer(p: Part, a: dict[str, Any]) -> None:
    d = float(a["d"])
    p.add("washer_steel", cyl(d * 2.2, max(0.5, d * 0.18), bore=d * 1.07), STEEL)


@kind("tnut", "T-slot nut for 2020 extrusion", "t-nut, t nut, tnut, slot nut, hammer nut", "the common 2020 sliding nut, estimated", group="fixing", frame="its face against the inside of the slot at z = 0, body below -Z, 1.8 mm under the extrusion's surface", d=5.0)
def _tnut(p: Part, a: dict[str, Any]) -> None:
    body = join(box(9.6, 10, 1.3, (0, 0, -1.3)), box(5.6, 10, 4.0, (0, 0, -4.0)))
    p.add("nut_steel", cut(body, cyl(a["d"] + 2 * GAP, 20, (0, 0, -10))), STEEL)


@kind("standoff", "Standoff or spacer", "standoff, spacer, pillar", "hexagon 5.5 mm for M3; length as given", exact="standoff, spacer", group="fixing", frame="z = 0 to its length, axis Z", d=3.0, length=6.0, colour="brass")
def _standoff(p: Part, a: dict[str, Any]) -> None:
    d = a["d"]
    p.add("standoff_brass" if a["colour"] == "brass" else "standoff_plastic", prism(6, d * 1.83, a["length"], bore=d + 2 * GAP), _colour(a["colour"]))


@kind("corner_bracket", "Angle bracket with slots", "corner bracket, l-bracket, l bracket, angle bracket, slotted aluminum, slotted aluminium", "sheet angle of the size given, estimated", group="frame", frame="inside corner's outer edge along X at the origin; one leg lies on z = 0 towards +Y, the other stands up +Z", legs=[28, 28], width=20.0, t=2.5, hole=5.2, slot=10.0)
def _corner(p: Part, a: dict[str, Any]) -> None:
    ly, lz = a["legs"]
    w, t, h, s = a["width"], a["t"], a["hole"], max(a["slot"], a["hole"] + 0.1)
    ell = _cq().Workplane("YZ").polyline([(0, 0), (ly, 0), (ly, t), (t, t), (t, lz), (0, lz)]).close().extrude(w).translate((-w / 2, 0, 0))
    ell = _soften(_soften(ell, "|Z and >Y", 3), "|Y and >Z", 3)
    p.add("bracket_aluminium", cut(ell, moved(box(h, s, 9, r=h / 2 - 0.05), (0, ly * 0.6, -3)), moved(box(h, s, 9, r=h / 2 - 0.05), (0, 6, lz * 0.6), "-Y")), ALUMINIUM)
    p.points.update(flat_hole=[0, ly * 0.6, t], upright_hole=[0, t, lz * 0.6])


@kind("din_rail", "DIN rail, TS 35 x 7.5", "din rail, ts35, ts 35", "35 x 7.5 x 1 mm, slots 25 apart: https://www.mouser.com/datasheet/3/864/1/8000006721_TS35X7.5_ST_KTB3526_HOR_en.pdf", exact="din rail, ts35", group="frame", frame="back on z = 0, along X from x = 0, open side +Z", length=200.0)
def _din(p: Part, a: dict[str, Any]) -> None:
    L = a["length"]
    prof = [(-17.5, 7.5), (-17.5, 6.5), (-13.5, 6.5), (-13.5, 0), (13.5, 0), (13.5, 6.5), (17.5, 6.5), (17.5, 7.5), (12.5, 7.5), (12.5, 1), (-12.5, 1), (-12.5, 7.5)]
    rail = _val(_cq().Workplane("YZ").polyline(prof).close().extrude(L))
    p.add("rail_steel", cut(rail, *[box(15, 6.2, 5, (12.5 + 25 * i, 0, -2), r=3) for i in range(int(L // 25))]), STEEL)


@kind("foot", "Rubber foot", "rubber foot, feet, bumper", "as given", group="fixing", frame="top against z = 0, hangs down", d=12.0, h=5.0)
def _foot(p: Part, a: dict[str, Any]) -> None:
    p.add("foot_rubber", cyl(a["d"], a["h"], (0, 0, 0), "-Z", edge=1.0), RUBBER)


@kind("wheel", "Wheel with a rubber tyre", "wheel, caster, tyre", "as given", group="motion", frame="axis Y, centred on the origin", d=65.0, width=26.0, bore=5.0)
def _wheel(p: Part, a: dict[str, Any]) -> None:
    D, w = a["d"], a["width"]
    treads = [box(2.2, w + 2, 3, (0, 0, 0)).rotate(_cq().Vector(0, 0, 0), _cq().Vector(0, 1, 0), 15 * i).moved(_cq().Location(_cq().Vector(math.sin(math.radians(15 * i)) * (D / 2 - 1), 0, math.cos(math.radians(15 * i)) * (D / 2 - 1)))) for i in range(24)]
    p.add("tyre_rubber", cut(cyl(D, w, (0, -w / 2, 0), "Y", bore=D * 0.76), *treads), RUBBER)
    rim = cyl(D * 0.76, w * 0.8, (0, -w * 0.4, 0), "Y", bore=a["bore"])
    holes = [cyl(D * 0.17, w * 2, (D * 0.24 * math.cos(q), -w, D * 0.24 * math.sin(q)), "Y") for q in (i * math.pi / 2.5 for i in range(5))]
    p.add("rim_plastic", cut(rim, *holes), YELLOW)


# --- water --------------------------------------------------------------------------------------------------------------------------
def _barb(d: float, L: float, at, axis: str, bore: float) -> Any:
    n = max(2, int(L // 4))
    pts = [(bore / 2, 0), (d / 2 - 0.5, 0)]
    for i in range(n):
        z = L * i / n
        pts += [(d / 2, z + 0.3), (d / 2 - 0.6, z + L / n)]
    return turned([*pts, (bore / 2, L)], at, axis)


@kind("submersible_pump", "Small brushless submersible pump", "submersible, jt-160, jt160, jt-180, fountain pump, aquarium pump, water pump, bilge pump", "outlet 8 mm, as sellers of the 240 L/h kind give it (https://electrokit.com/en/vattenpump-12v-240l/h); the maker's "
      "drawing was not found, so the body, 50 x 42 x 40 mm, is estimated", group="water", frame="stands on z = 0 on its suckers, inlet grille towards -X, outlet up +Z", size=[50, 42, 40], outlet=8.0, outlet_length=14.0)
def _submersible(p: Part, a: dict[str, Any]) -> None:
    w, d, h = a["size"]
    foot = 4.0
    for i, (x, y) in enumerate(((s * w * 0.33, t * d * 0.32) for s in (-1, 1) for t in (-1, 1)), 1):
        p.add(f"sucker{i}_rubber", turned([(0, 1), (3, 1), (6, 0), (6.4, 0.4), (3, foot - 1), (3, foot), (0, foot)], (x, y, 0)), GREY)
    front = w * 0.34
    p.add("motor_plastic", join(box(w - front, d, h, (front / 2, 0, foot), r=6, edge=2.5), box(4, d, h, (-w / 2 + front + 2, 0, foot))), DARK)
    grille = [box(front * 0.72, d + 2, 1.7, (-w / 2 + front * 0.42, 0, foot + 6 + 4.6 * i)) for i in range(int((h - 10) / 4.6))]
    core = box(front - 3, d - 5, h, (-w / 2 + front / 2 + 1.5, 0, foot))
    cover = join(cut(box(front, d, h, (-w / 2 + front / 2, 0, foot), r=4, edge=2), *grille), cut(core, box(200, 200, 2.5, (0, 0, foot)), box(200, 200, 9, (0, 0, foot + h - 2.5))))
    hub = cyl(15, 5, (-w / 2 + front / 2, 0, foot + h - 2.5))
    outlet = _barb(a["outlet"], a["outlet_length"], (-w / 2 + front / 2, 0, foot + h + 2.5), "Z", a["outlet"] - 2.6)
    p.add("cover_plastic", cut(join(cover, hub, outlet), cyl(a["outlet"] - 2.6, 9, (-w / 2 + front / 2, 0, foot + h - 3))), BLACK)
    p.add("gland_rubber", cyl(8, 6, (w / 2, 0, foot + h * 0.7), "X", edge=1), RUBBER)
    p.points.update(outlet=[-w / 2 + front / 2, 0, foot + h + 2.5 + a["outlet_length"]], cable=[w / 2 + 6, 0, foot + h * 0.7])


@kind("diaphragm_pump", "Small diaphragm pump on a brushed motor", "diaphragm pump, r385, rs-385, self-priming pump, 385 pump", "the common R385 pump, about 90 x 40 x 35 mm with 8 mm barbs; estimated", group="water", frame="motor axis along X, pump head at +X, centred on Y, base at z = 0", outlet=8.0)
def _diaphragm(p: Part, a: dict[str, Any]) -> None:
    q = Part()
    _can(q, 27.7, 38, 0)
    q.move((0, 0, 17.5), "X")
    p.take(q, "motor_")
    p.add("plate_steel", box(2, 36, 35, (1, 0, 0), r=0.0), STEEL)
    p.add("chamber_plastic", box(12, 36, 35, (8, 0, 0)), DARK)
    head = cut(box(14, 40, 35, (21, 0, 0), edge=0.0), *[cyl(4.4, 6, (22.4, s * 16.5, t), "X") for s in (-1, 1) for t in (4, 31)])
    p.add("head_plastic", join(head, *[_barb(a["outlet"], 14, (28, s * 9, 17.5), "X", 5) for s in (-1, 1)]), BLACK)
    for i, (s, t) in enumerate(((s, t) for s in (-1, 1) for t in (4, 31)), 1):
        p.add(f"screw{i}", cyl(4.0, 4, (22.4, s * 16.5, t), "X"), STEEL)
    p.points.update(inlet=[42, -9, 17.5], outlet=[42, 9, 17.5])


@kind("peristaltic_pump", "Peristaltic dosing pump", "peristaltic, dosing pump, kamoer, nkp", "Kamoer NKP: about 67 x 55 x 41 mm outside, two-hole plate, from sellers' pages (https://www.directindustry.com/prod/kamoer-fluid-tech-shanghai-co-ltd/product-242598-2511427.html); inside detail estimated", group="water",
      frame="mounting plate's back on z = 0, pump head up +Z, motor below, tubes towards -Y", head_d=40.0, plate=[55, 24], tube=4.0)
def _peristaltic(p: Part, a: dict[str, Any]) -> None:
    D, (pw, pd), t = a["head_d"], a["plate"], a["tube"]
    q = Part()
    _can(q, 27.7, 38, 0)
    p.take(q, "motor_")
    p.add("plate_plastic", cut(join(cyl(D, 2.5), box(pw, pd * 0.6, 2.5, r=5)), *[cyl(3.4, 9, (s * (pw / 2 - 4), 0, -2)) for s in (-1, 1)]), DARK)
    body = join(cyl(D, 20, (0, 0, 2.5)), box(D * 0.72, D / 2, 20, (0, -D / 4, 2.5)))
    room = cyl(D - 5, 30, (0, 0, 5))
    way = [box(t + 0.6, D, t + 0.04, (s * (D / 2 - 2.7 - t / 2), -D / 2, 12 - t / 2 - 0.02)) for s in (-1, 1)]
    p.add("head_plastic", cut(body, room, *way), DARK)
    r = D / 2 - 5 - t / 2 + 2.3
    hose = along([(-r, -D / 2 - 14, 12), (-r, r, 12), (r, r, 12), (r, -D / 2 - 14, 12)], t, r * 0.98, t / 2)
    p.add("tube_clear", hose, IVORY)
    rotor = r - t / 2 - 0.15
    p.add("rotor_white", cut(cyl(rotor * 1.5, 3, (0, 0, 5)), *[]), WHITE)
    for i in range(3):
        c = (rotor - 3.4) * math.cos(math.radians(90 + 120 * i)), (rotor - 3.4) * math.sin(math.radians(90 + 120 * i))
        p.add(f"roller{i + 1}_white", cyl(6.4, 9.5, (*c, 8)), WHITE)
    p.add("spider_white", cyl(rotor * 1.5, 2, (0, 0, 17.5)), WHITE)
    p.add("window_clear", cut(join(cyl(D, 2, (0, 0, 22.5)), box(D * 0.72, D / 2, 2, (0, -D / 4, 22.5))), cyl(D * 0.3, 1, (0, 0, 23.8))), CLEAR)
    p.points.update(inlet=[-r, -D / 2 - 14, 12], outlet=[r, -D / 2 - 14, 12])


@kind("tube", "Tubing or hose along a path", "tubing, silicone tube, hose, tube, pipe, pvc pipe", "diameters as given", exact="tube, tubing, hose, pipe", group="water", frame="through points, in the machine's own coordinates", points=[[0, 0, 0], [0, 0, 100]], od=10.0, id=8.0, bend=0.0, colour="clear")
def _tube(p: Part, a: dict[str, Any]) -> None:
    if not 0 <= a["id"] < a["od"]:
        raise PartError("id must be less than od")
    p.add("tube_clear" if a["colour"] in ("clear", "ivory") else "tube_plastic", along(a["points"], a["od"], a["bend"], a["id"]), IVORY if a["colour"] == "clear" else _colour(a["colour"]))
    p.points.update(start=list(a["points"][0]), end=list(a["points"][-1]))


@kind("cable", "Cable or wire along a path", "cable, wire, lead, harness", "diameter as given", exact="cable, wire", group="electrical", frame="through points, in the machine's own coordinates", points=[[0, 0, 0], [0, 0, 100]], d=4.0, bend=0.0, colour="black")
def _cable(p: Part, a: dict[str, Any]) -> None:
    p.add("cable_rubber", along(a["points"], a["d"], a["bend"]), _colour(a["colour"]))


@kind("solenoid_valve", "Plastic solenoid valve, 1/2 inch", "solenoid valve, water valve, inlet valve, valve", "the common 12 V 1/2 inch valve, about 85 x 57 x 35 mm; estimated", group="water", frame="ports along X, coil up +Z, pipe axis at z = 0")
def _valve(p: Part, a: dict[str, Any]) -> None:
    rings = [cyl(24, 1.2, (s * (30 + 2.4 * i) - (0.6 if s > 0 else 0.6), 0, 0), "X", bore=19) for s in (-1, 1) for i in range(5)]
    body = join(cyl(20.5, 85, (-42.5, 0, 0), "X"), box(38, 35, 14, (0, 0, -7), r=4), cyl(33, 13, (0, 0, 0)))
    p.add("body_white", cut(body, cyl(14, 90, (-45, 0, 0), "X"), *rings), WHITE)
    p.add("yoke_steel", box(26, 32, 2, (0, 0, 13)), STEEL)
    p.add("coil_plastic", box(24, 30, 24, (0, 0, 15), r=5, edge=1), BLACK)
    for i, s in enumerate((-1, 1), 1):
        p.add(f"tab{i}_brass", box(0.8, 6.3, 9, (s * 5, 0, 39)), BRASS)


@kind("float_switch", "Vertical float switch", "float switch, level switch, zpc4, zp4510, reed float", "M10 thread as sold; stem 45 and float 18 x 16 mm estimated", exact="", group="water", frame="hangs down: the nut's face against the lid at z = 0, stem below -Z, thread and wires above", stem=45.0, float_d=18.0, float_h=16.0, thread=10.0, at_top=False, panel=3.0)
def _float(p: Part, a: dict[str, Any]) -> None:
    L, D, H, T = a["stem"], a["float_d"], a["float_h"], a["thread"]
    low = -L + 3.0 if not a["at_top"] else -6 - H
    up = a["panel"] + 9
    ridges = [cyl(T + 1, 0.5, (0, 0, a["panel"] + 5.6 + 1.2 * i), bore=T - 0.9) for i in range(int((up - a["panel"] - 5.6) / 1.2))]
    p.add("stem_white", cut(join(prism(6, T + 6, 4, (0, 0, -4)), cyl(T, up, (0, 0, 0)), cyl(7, L, (0, 0, -L)), cyl(11, 2, (0, 0, -L))), *ridges), WHITE)
    p.add("nut_white", prism(6, T + 6, 5, (0, 0, a["panel"]), bore=T + 2 * GAP), WHITE)
    ball = _soften(_soften(_cq().Workplane("XY").circle(D / 2).circle(3.5 + GAP).extrude(H), ">Z", 2.5), "<Z", 2.5)
    p.add("float_white", moved(ball, (0, 0, low - 1 if not a["at_top"] else low)), WHITE)
    for i, s in enumerate((-1, 1), 1):
        p.add(f"wire{i}_rubber", cyl(1.6, 14, (s * 1.7, 0, up)), RED if s < 0 else BLACK)
    p.points.update(wires=[0, 0, up + 14])


def _tub(w: float, d: float, h: float, wall: float, r: float, taper: float) -> tuple[Any, Any]:
    """An open tub and the room inside it, narrower at the foot by ``taper`` on each side."""
    cq = _cq()
    def body(grow: float, z: float, top: float) -> Any:
        f = lambda at: 2 * taper * (1 - at / h)  # noqa: E731
        def ring(at):
            k = f(at)
            return cq.Sketch().rect(w - k + 2 * grow, d - k + 2 * grow).vertices().fillet(max(1.0, r + grow))
        return cq.Workplane("XY").workplane(offset=z).placeSketch(ring(z), ring(top).moved(cq.Location(cq.Vector(0, 0, top - z)))).loft()
    return body(0, 0, h), body(-wall, wall, h + 0.01)


@kind("tank", "Reservoir or tub, with its contents and a lid", "reservoir, tank, tub, water box, container, basin", "outside size as given, or worked out from the litres", group="water", frame="stands on z = 0, centred on x and y; lid's top at the result's lid point", litres=None, size=None, wall=2.5, corner=22.0, taper=8.0, level=None, lid=True, holes=[], clear=True, colour="clear", lid_colour="dark")
def _tank(p: Part, a: dict[str, Any]) -> None:
    size = a["size"]
    if size is None:
        v = float(a["litres"] or 10) * 1e6 / 0.93
        s = (v / (1.55 * 0.82)) ** (1 / 3)  # a household storage tub's proportions
        size = [round(1.55 * s), round(s), round(0.82 * s)]
    w, d, h = size
    outer, room = _tub(w, d, h, a["wall"], a["corner"], a["taper"])
    rim = cut(box(w + 12, d + 12, 5, (0, 0, h - 5), r=a["corner"] + 6), box(w - 1, d - 1, 9, (0, 0, h - 7), r=a["corner"]))
    tub = cut(join(outer, rim), room)
    p.add("tub_clear" if a["clear"] else "tub_plastic", tub, CLEAR if a["colour"] == "clear" else _colour(a["colour"]))
    if a["level"]:
        if not 0 < a["level"] <= 1:
            raise PartError("level is the share of the height that is full, from 0 to 1")
        _, wet = _tub(w, d, h, a["wall"] + 0.12, a["corner"], a["taper"])
        inside = h - a["wall"]
        top = a["wall"] + inside * a["level"]
        wet = cut(wet, box(w * 2, d * 2, h * 2, (0, 0, top)))
        p.add("water", moved(wet, (0, 0, -0.12)), WATER)
        p.points["surface"] = [0, 0, round(top - 0.12, 2)]
    if a["lid"]:
        lid = join(box(w + 16, d + 16, 3, (0, 0, h), r=a["corner"] + 8, edge=0.8, both=False), cut(box(w + 16, d + 16, 7, (0, 0, h - 7), r=a["corner"] + 8), box(w + 12.3, d + 12.3, 9, (0, 0, h - 8), r=a["corner"] + 6.1)))
        ribs = [box(w * 0.8, 3, 1, (0, y * d * 0.33, h + 3)) for y in (-1, 1)]
        p.add("lid_plastic", cut(join(lid, *ribs), *[cyl(q[2], 30, (q[0], q[1], h - 10)) for q in a["holes"]]), _colour(a["lid_colour"]))
        p.points["lid"] = [0, 0, h + 3]
    p.points["rim"] = [0, 0, h]
    p.points["size"] = [w, d, h]


@kind("bucket", "Bucket with a handle, and its water", "bucket, pail", "a household bucket worked out from the litres, estimated", group="water", frame="stands on z = 0, centred", litres=10.0, wall=2.0, level=None, colour="blue", clear=False)
def _bucket(p: Part, a: dict[str, Any]) -> None:
    # frustum with a foot 0.76 of the rim's width and as high as the rim is wide
    q = 0.76
    D = (a["litres"] * 1.12e6 * 12 / (math.pi * (1 + q + q * q))) ** (1 / 3)
    R, r, h, w = D / 2, D * q / 2, D, a["wall"]
    side = lambda z, less: r + (R - r) * z / h - less  # noqa: E731
    shell = turned([(0, 0), (r, 0), (side(h - 34, 0), h - 34), (side(h - 34, 0) + 3, h - 34), (side(h - 31, 0) + 3, h - 31), (side(h - 31, 0), h - 31), (R, h - 6), (R + 6, h - 6), (R + 6, h), (R - w, h), (side(w, w), w), (0, w)])
    ears = [cyl(20, 10, (s * (side(h - 20, 0) + 4) - 5, 0, h - 20), "X") for s in (-1, 1)]
    inner = turned([(0, w), (side(w, w), w), (R - w, h), (0, h)])
    p.add("bucket_clear" if a["clear"] else "bucket_plastic", cut(join(shell, *ears), inner, *[cyl(4.05, 9, (s * (side(h - 20, 0) + 6) - (0 if s > 0 else 9), 0, h - 20), "X") for s in (-1, 1)]), _colour(a["colour"]))
    if a["level"]:
        z = w + (h - w) * a["level"]
        p.add("water", turned([(0, w), (side(w, w + 0.8), w), (side(z, w + 0.8), z), (0, z)]), WATER)
        p.points["surface"] = [0, 0, round(z, 2)]
    x, y = R + 15, h * 0.62
    p.add("handle_steel", along([(-x + 9, 0, h - 20), (-x, 0, h - 20), (-x, -y * 0.55, h - 60), (-x * 0.6, -y * 1.25, h - 95), (x * 0.6, -y * 1.25, h - 95), (x, -y * 0.55, h - 60), (x, 0, h - 20), (x - 9, 0, h - 20)], 4.0, 40), STEEL)
    p.points.update(rim=[0, 0, h], size=[round(D, 1), round(D, 1), round(h, 1)], floor=[0, 0, w])


@kind("bottle", "Bottle or jar with a cap", "bottle, jar, flask, vial, can", "as given", group="water", frame="stands on z = 0, centred", d=70.0, h=150.0, neck=34.0, wall=1.5, level=0.7, colour="clear", cap="white")
def _bottle(p: Part, a: dict[str, Any]) -> None:
    R, H, n, w = a["d"] / 2, a["h"], a["neck"] / 2, a["wall"]
    s = H - 14 - (R - n) * 0.8
    p.add("bottle_clear" if a["colour"] == "clear" else "body_plastic", turned([(0, 0), (R - 2, 0), (R, 2), (R, s), (n, H - 14), (n, H), (n - w, H), (n - w, H - 14), (R - w, s), (R - w, w), (0, w)]), CLEAR if a["colour"] == "clear" else _colour(a["colour"]))
    if a["level"]:
        p.add("water", turned([(0, w), (R - w - 0.12, w), (R - w - 0.12, w + (s - w) * a["level"]), (0, w + (s - w) * a["level"])]), WATER)
    if a["cap"]:
        grip = [cyl(1.4, 14, ((n + 2.4) * math.cos(q), (n + 2.4) * math.sin(q), H - 11.5)) for q in (math.radians(12 * i) for i in range(30))]
        p.add("cap_plastic", cut(cyl(2 * n + 4, 13.5, (0, 0, H - 11.5), edge=0.8), cyl(2 * n + 0.3, 11.5, (0, 0, H - 11.5)), *grip), _colour(a["cap"]))
    p.points.update(mouth=[0, 0, H])


# --- switches, lamps, sound ----------------------------------------------------------------------------------------------------------
@kind("limit_switch", "Snap-action limit switch, V-less small size (Omron SS)", "limit switch, microswitch, micro switch, ss-5gl, ss-5, end stop, endstop, kw12, snap action", "19.8 x 6.4 x 10.2 mm, two 2.4 mm holes 9.5 apart: Omron SS datasheet (https://assets.rs-online.com/v1698873054/Datasheets/20d33f5abdafd256ddcf6033fa8ebd3d.pdf); lever and terminals estimated", exact="ss-5, kw12", group="control",
      frame="mounting holes along X at z = 0, at x = -4.75 and 4.75, through Y; lever up +Z", roller=False)
def _limit(p: Part, a: dict[str, Any]) -> None:
    z0 = -2.9
    case = _soften(_cq().Workplane("XY").box(19.8, 6.4, 10.2, centered=(True, True, False)), "|Y", 0.6)
    seam = cut(box(20, 7, 0.25, (0, 0, 0)), box(19.4, 6.0, 1, (0, 0, -0.3)))
    p.add("case_plastic", cut(moved(case, (0, 0, z0)), *[cyl(2.4, 9, (s * 4.75, -4.5, 0), "Y") for s in (-1, 1)], moved(seam, (0, 0, z0 + 7.4)), box(1.7, 3.2, 2, (2.0, 0, z0 + 9.2))), BLACK)
    p.add("button_red", box(1.5, 3.0, 2.0, (2.0, 0, z0 + 9.2)), RED)
    top = z0 + 10.2
    lever = flat([(-7.6, top), (-6.8, top), (-6.8, top + 1.0), (11.8, top + 4.4), (11.8, top + 4.8), (-7.6, top + 1.35)], 3.6, (0, 1.8, 0), "-Y")
    lever = _val(_cq().Workplane("XZ").polyline([(-7.6, top), (-6.8, top), (-6.8, top + 1.0), (11.8, top + 4.4), (11.8, top + 4.8), (-7.6, top + 1.35)]).close().extrude(3.6).translate((0, 1.8, 0)))
    if a["roller"]:
        lever = join(lever, box(3, 3.6, 2.2, (10.4, 0, top + 4.2)))
        lever = cut(lever, box(5, 2.2, 4, (10.4, 0, top + 4.95)))
        p.add("roller_plastic", cyl(4.8, 2.0, (10.4, -1.0, top + 7.4), "Y"), DARK)
    p.add("lever_steel", lever, STEEL)
    for i, x in enumerate((-8.1, 0.7, 8.1), 1):
        p.add(f"terminal{i}_brass", cut(box(0.6, 3.2, 6.4, (x, 0, z0 - 6.4)), cyl(1.4, 4, (x - 2, 0, z0 - 4), "X")), BRASS)
    p.points.update(lever=[11.8, 0, top + 4.8], holes=[4.75, 0, 0])


@kind("keycap", "Keyboard keycap", "keycap, key cap", "19.05 mm from key to key, the usual spacing; width in keys, height by row; estimated", group="control", frame="foot at z = 0, middle of the key at the origin, back of the keyboard +Y; one key: "
      "repeat it with copies, 19.05 mm apart; units: 1, 1.25, 1.5, 1.75, 2, 2.25, 2.75 or 6.25", units=1.0, h=9.0, colour="grey")
def _keycap(p: Part, a: dict[str, Any]) -> None:
    w, h = 19.05 * a["units"] - 0.95, a["h"]
    cap = _cq().Workplane("XY").rect(w, 18.1).workplane(offset=h).center(0, 0.8).rect(w - 5.6, 13.6).loft(combine=True)
    dish = cyl(60, w + 2, (-w / 2 - 1, 0.8, h + 29.0), "X")
    p.add("cap_plastic", cut(_soften(cap, "not #Z and not |X and not |Y", 0.8), dish), _colour(a["colour"]))


@kind("push_button", "Panel push button", "push button, pushbutton, momentary, pbs-110, start button, reset button, 12 mm button, 16 mm button, 22 mm button, button", "hole size as given; bezel, cap and depth in the usual proportion, estimated", group="control", frame="panel's front at z = 0, cap up +Z, thread and terminals behind; panel: its thickness", hole=12.0, colour="red", panel=2.5, bezel="plastic")
def _button(p: Part, a: dict[str, Any]) -> None:
    h, t = a["hole"], a["panel"]
    c = STEEL if a["bezel"] == "metal" else BLACK
    leaf = "steel" if a["bezel"] == "metal" else "plastic"
    p.add(f"bezel_{leaf}", cut(join(cyl(h * 1.35, h * 0.2, edge=h * 0.06), cyl(h - 0.3, h * 1.5, (0, 0, -h * 1.5))), cyl(h * 0.92, h, (0, 0, h * 0.02))), c)
    p.add("cap_plastic", cyl(h * 0.92 - 0.2, h * 0.42, (0, 0, h * 0.02), edge=h * 0.05), _colour(a["colour"]))
    p.add(f"nut_{leaf}", prism(6, h * 1.3, h * 0.2, (0, 0, -t - h * 0.2), bore=h + 0.1), c)
    for i, s in enumerate((-1, 1), 1):
        p.add(f"terminal{i}_brass", box(0.6, 2.6, h * 0.45, (s * h * 0.25, 0, -h * 1.95)), BRASS)
    p.points.update(cap=[0, 0, h * 0.44], back=[0, 0, -h * 1.95])


@kind("emergency_stop", "Emergency stop, mushroom head", "emergency stop, e-stop, estop, mushroom", "22 mm hole, 40 mm head, the usual size; estimated", group="control", frame="panel's front at z = 0, head up +Z", hole=22.0, head=40.0, panel=2.5)
def _estop(p: Part, a: dict[str, Any]) -> None:
    h, D = a["hole"], a["head"]
    p.add("collar_yellow", cyl(h * 1.35, 9, edge=1.0), YELLOW)
    p.add("head_red", turned([(0, 9), (D * 0.32, 9), (D * 0.36, 15), (D / 2, 17), (D / 2, 24), (D * 0.42, 28), (D * 0.2, 30), (0, 30.4)]), RED)
    p.add("neck_plastic", cyl(h - 0.4, 24, (0, 0, -24)), BLACK)
    p.add("nut_plastic", prism(8, h * 1.4, 5, (0, 0, -a["panel"] - 5), bore=h - 0.33), BLACK)
    p.add("contact_plastic", box(28, 40, 20, (0, 0, -44), r=1.5), GREY)


@kind("pilot_light", "Panel indicator lamp", "pilot light, pilot lamp, indicator lamp, signal lamp, status led, led indicator", "hole size as given; estimated", group="control", frame="panel's front at z = 0, lens up +Z", hole=22.0, colour="green", panel=2.5)
def _pilot(p: Part, a: dict[str, Any]) -> None:
    h = a["hole"]
    p.add("bezel_plastic", join(cyl(h * 1.32, h * 0.14, edge=0.5), cyl(h - 0.4, h * 1.2, (0, 0, -h * 1.2))), BLACK)
    p.add("lens", _val(_soften(_cq().Workplane("XY").circle(h * 0.56).extrude(h * 0.3), ">Z", h * 0.18).translate((0, 0, h * 0.14))), _colour(a["colour"]))
    p.add("nut_plastic", prism(8, h * 1.35, h * 0.2, (0, 0, -a["panel"] - h * 0.2), bore=h), BLACK)


@kind("buzzer", "Active piezo buzzer, 12 mm", "buzzer, tmb12a, sounder, beeper", "KiCad's Buzzer_12x9.5RM7.6", exact="tmb12a, 12x9.5", group="control", frame="stands on z = 0, sound hole up +Z, pins below")
def _buzzer(p: Part, a: dict[str, Any]) -> None:
    got = _kicad("Buzzer_Beeper.3dshapes/Buzzer_12x9.5RM7.6")
    if got is None:
        p.add("case_plastic", cut(cyl(12, 9.5, edge=0.4), cyl(2, 4, (0, 0, 7))), BLACK)
        p.left_out.append("KiCad's buzzer could not be fetched: drawn instead")
        return
    cq = _cq()
    for i, (_, s, c, f) in enumerate(got, 1):
        b = s.BoundingBox()
        loc = cq.Location(cq.Vector(-b.center.x, -b.center.y, 0))
        p.add("case_plastic" if len(got) == 1 else f"case{i}_plastic", s.moved(loc), c or BLACK, [(q.moved(loc), k) for q, k in f] if f else None)
    p.credits.append(KICAD_CREDIT)


@kind("probe", "Steel temperature probe on a cable", "ds18b20, temperature probe, thermistor probe, pt100, thermocouple, temperature sensor, ntc", "6 x 50 mm steel tube, the common waterproof DS18B20; estimated", group="control", frame="tip at z = 0, cable up +Z", d=6.0, length=50.0, cable=40.0)
def _probe(p: Part, a: dict[str, Any]) -> None:
    d, L = a["d"], a["length"]
    p.add("tube_steel", _val(_soften(_cq().Workplane("XY").circle(d / 2).extrude(L), "<Z", d * 0.3)), STEEL)
    p.add("sleeve_rubber", cyl(d + 1, 12, (0, 0, L), edge=0.8), BLACK)
    p.add("cable_rubber", cyl(4, a["cable"], (0, 0, L + 12)), BLACK)
    p.points.update(cable=[0, 0, L + 12 + a["cable"]])


@kind("thermal_cutoff", "Bimetal thermostat KSD301", "ksd301, thermal cutoff, thermal cut-off, thermostat, thermal fuse, bimetal, overheat", "16 mm cap, 24 mm between holes: the usual KSD301; estimated", exact="ksd301", group="control", frame="its sensing face on z = 0, terminals up +Z")
def _ksd(p: Part, a: dict[str, Any]) -> None:
    p.add("flange_aluminium", cut(join(cyl(16, 4.5), box(32, 9, 0.8, (0, 0, 3.7), r=4)), *[cyl(3.6, 9, (s * 12, 0, -1)) for s in (-1, 1)]), ALUMINIUM)
    p.add("body_plastic", cyl(15, 9, (0, 0, 4.5), edge=0.5), BLACK)
    for i, s in enumerate((-1, 1), 1):
        p.add(f"tab{i}_brass", box(0.8, 6.3, 9, (s * 4, 0, 13.5)), BRASS)


# --- power and switching ------------------------------------------------------------------------------------------------------------
@kind("power_brick", "Desktop power adapter", "gst25, gst40, gst60, gst90, power adapter, power brick, dc adapter, wall adapter, adaptor, adapter, power supply 12 v, psu", "Mean Well GST25A 93 x 54 x 36 and GST40A 125 x 50 x 31.5 mm: https://www.meanwell.com/Upload/PDF/GST25A/GST25A-SPEC.PDF, https://www.meanwell.com/Upload/PDF/GST40A/GST40A-SPEC.PDF; others as given", exact="gst25a, gst40a", group="electrical",
      frame="lies on z = 0 along X, mains inlet at -X, output cable at +X", size=[93, 54, 36], model="")
def _brick(p: Part, a: dict[str, Any]) -> None:
    if "gst40" in str(a["model"]).lower() and list(a["size"]) == KINDS["power_brick"]["defaults"]["size"]:
        a["size"] = [125, 50, 31.5]  # what is reported is what is drawn
    size = a["size"]
    L, W, H = size
    seam = H * 0.52
    low = _soften(_soften(_cq().Workplane("XY").box(L, W, seam - 0.4, centered=(True, True, False)), "|Z", 6), "<Z", 2.5)
    top = _soften(_soften(_cq().Workplane("XY").box(L, W, H - seam, centered=(True, True, False)), "|Z", 6), ">Z", 2.5)
    inlet = box(14, 28, 20.5, (-L / 2 + 6.9, 0, seam - 10.2), r=0)
    p.add("lower_plastic", cut(low, inlet), DARK)
    p.add("seam_plastic", cut(box(L - 1.2, W - 1.2, 0.4, (0, 0, seam - 0.4), r=5.5), inlet), BLACK)
    p.add("upper_plastic", cut(moved(top, (0, 0, seam)), inlet, box(L * 0.62, W * 0.7, 0.3, (4, 0, H - 0.3))), DARK)
    p.add("label_white", box(L * 0.62 - 0.1, W * 0.7 - 0.1, 0.3, (4, 0, H - 0.3)), LIGHT)
    socket = cut(box(13.8, 27.6, 20.0, (-L / 2 + 6.9, 0, seam - 9.95)), box(12, 24, 16, (-L / 2 + 5, 0, seam - 7.95), r=0))
    p.add("inlet_plastic", socket, BLACK)
    for i, (y, z) in enumerate(((-7, 0), (0, 3.6), (7, 0)), 1):
        p.add(f"pin{i}_brass", box(10, 2, 4, (-L / 2 + 6, y, seam + z - 3)), BRASS)
    relief = turned([(0, 0), (5.5, 0), (5.5, 3), (4.4, 4), (4.4, 5.5), (5, 6), (5, 8), (4, 9), (4, 10.5), (4.5, 11), (4.5, 13), (3, 16), (0, 16)], (L / 2, 0, seam * 0.96), "X")
    p.add("relief_rubber", relief, RUBBER)
    p.points.update(cable=[L / 2 + 16, 0, seam * 0.96], inlet=[-L / 2, 0, seam])


@kind("power_supply", "Enclosed switching power supply", "lrs-, se-, s-350, enclosed power supply, switching power supply, meanwell lrs, mean well lrs, 24 v power supply", "LRS-350 215 x 115 x 30 mm: https://www.meanwell.com/Upload/PDF/LRS-350/LRS-350-SPEC.PDF; others as given", exact="lrs-350", group="electrical", frame="lies on z = 0 along X, terminals at -X", size=[215, 115, 30], ways=9)
def _enclosed(p: Part, a: dict[str, Any]) -> None:
    L, W, H = a["size"]
    holes, step, bay = [], 6.5, 24.0
    nx, ny = int((L - bay - 24) / step), int((W - 20) / step)
    while nx * ny > 260:
        step += 1.0
        nx, ny = int((L - bay - 24) / step), int((W - 20) / step)
    holes = [prism(6, step * 0.62, 4, (-L / 2 + bay + 14 + step * (i + 0.5 * (j % 2)), (j - (ny - 1) / 2) * step, H - 2)) for i in range(nx) for j in range(ny)]
    p.add("case_steel", cut(box(L, W, H, edge=0.0), box(bay, W - 4, H, (-L / 2 + bay / 2, 0, 1.5)), *holes), LIGHT)
    n = int(a["ways"])
    pitch = min(9.5, (W - 10) / n)
    strip = box(bay - 6, pitch * n + 2, 11, (-L / 2 + (bay - 6) / 2 + 4, 0, 1.5))
    x = -L / 2 + (bay - 6) / 2 + 2
    ys = [(i - (n - 1) / 2) * pitch for i in range(n)]
    p.add("terminals_plastic", cut(strip, *[box(10, pitch - 1.6, 5, (x - 1, y, 8)) for y in ys]), BLACK)
    for i, y in enumerate(ys, 1):
        p.add(f"screw{i}", cut(cyl(min(6, pitch - 2.2), 2.6, (x, y, 8)), box(5, 0.8, 1, (x, y, 10))), STEEL)


@kind("solid_state_relay", "Solid state relay, panel type", "ssr, solid state relay, ssr-25, ssr-40, fotek", "62 x 45 x 22.5 mm, holes 47 apart: Fotek SSR-DA datasheet https://cdn.shopify.com/s/files/1/0672/9409/files/SSR-DA-datasheet.pdf", exact="ssr", group="electrical", frame="metal base on z = 0, long side along X, centred")
def _ssr(p: Part, a: dict[str, Any]) -> None:
    slots = [cyl(4.8, 40, (s * 23.5, 0, -1)) for s in (-1, 1)] + [box(9, 4.8, 40, (s * 28, 0, -1)) for s in (-1, 1)]
    p.add("base_aluminium", cut(box(62, 45, 3.5, r=1), *slots), ALUMINIUM)
    pockets = [box(12.2, 13.2, 9, (s * 24.4, t * 14.2, 15.5)) for s in (-1, 1) for t in (-1, 1)]
    p.add("case_plastic", cut(box(60, 45, 19, (0, 0, 3.5), r=1, edge=0.0), *slots, *[box(14, 9.6, 30, (s * 26, 0, 9)) for s in (-1, 1)], *pockets, box(33, 41, 0.3, (0, 0, 22.2))), IVORY)
    p.add("label_white", box(32.8, 40.8, 0.3, (0, 0, 22.2)), WHITE)
    for i, (s, t) in enumerate(((s, t) for s in (-1, 1) for t in (-1, 1)), 1):
        p.add(f"screw{i}", cut(cyl(8.5, 3, (s * 24.4, t * 14.2, 15.5)), box(6, 1, 1, (s * 24.4, t * 14.2, 17.7)), box(1, 6, 1, (s * 24.4, t * 14.2, 17.7))), BRASS)


@kind("terminal_block", "Screw terminal block", "terminal block, screw terminal, barrier strip, din terminal, terminal strip", "drawn as a barrier strip with 9.5 mm pitch, estimated", group="electrical", frame="stands on z = 0, row along X, centred", ways=6, pitch=9.5)
def _terminal(p: Part, a: dict[str, Any]) -> None:
    n, s = int(a["ways"]), a["pitch"]
    if not 1 <= n <= 30:
        raise PartError("ways must be 1 to 30")
    L, xs = n * s + 12, [(i - (n - 1) / 2) * s for i in range(n)]
    pockets = [box(s - 1.6, 30, 8, (x, 0, 7)) for x in xs]
    p.add("body_plastic", cut(box(L, 22, 14), *pockets, *[cyl(4, 40, (t * (L / 2 - 3.2), 0, -1)) for t in (-1, 1)]), BLACK)
    for i, x in enumerate(xs, 1):
        p.add(f"bar{i}_brass", box(s - 2.4, 20, 1, (x, 0, 7)), BRASS)
        for j, y in enumerate((-5.5, 5.5), 1):
            p.add(f"screw{i}_{j}", cut(cyl(5.6, 2.4, (x, y, 8)), box(7, 0.9, 1, (x, y, 9.7))), STEEL)


@kind("din_device", "DIN-rail device: relay, breaker, contactor, supply or controller", "circuit breaker, mcb, rcd, contactor, din relay, din power supply, hdr-, ndr-, edr-, dvp, plc, safety relay, time relay, energy meter", "outside size as given; the face is typical, estimated", group="electrical", frame="clips on a DIN rail lying along X: rail's front at z = 0, face up +Z, centred", size=[36, 90, 60], ways=4, colour="light", face="dark")
def _din_device(p: Part, a: dict[str, Any]) -> None:
    w, h, d = a["size"]
    n = max(1, int(a["ways"]))
    back = cut(box(w, h, d * 0.62, edge=0.0), box(w + 2, 35.4, 0.01, (0, 0, -1)))
    pockets = [box(w / n * 0.62, 7, 7, ((i - (n - 1) / 2) * w / n, t * (h / 2 - 7.5), d * 0.62 - 6)) for i in range(n) for t in (-1, 1)]
    p.add("body_plastic", cut(back, *pockets), _colour(a["colour"]))
    p.add("front_plastic", cut(box(w, h * 0.5, d * 0.38, (0, 0, d * 0.62), edge=0.8, both=False), box(w * 0.72, h * 0.3, 0.6, (0, 0, d - 0.6))), _colour(a["colour"]))
    p.add("face_plastic", box(w * 0.72 - 0.1, h * 0.3 - 0.1, 0.6, (0, 0, d - 0.6)), _colour(a["face"]))
    for k, (i, t) in enumerate(((i, t) for i in range(n) for t in (-1, 1)), 1):
        r = min(5.0, w / n * 0.5)
        p.add(f"screw{k}", cut(cyl(r, 4, ((i - (n - 1) / 2) * w / n, t * (h / 2 - 7.5), d * 0.62 - 6)), box(r, 0.8, 1, ((i - (n - 1) / 2) * w / n, t * (h / 2 - 7.5), d * 0.62 - 2.7))), STEEL)
    p.points["face"] = [0, 0, d]


@kind("battery", "Round cell or pack of cells", "18650, battery, li-ion, lithium, cell pack", "18650: 18.65 x 65.3 mm, https://cdn.shopify.com/s/files/1/0721/2761/1190/files/LG-MJ1.pdf", exact="18650", group="electrical", frame="cells stand on z = 0, side by side along X then Y, centred", cells=[1, 1], d=18.4, length=65.0, colour="blue")
def _battery(p: Part, a: dict[str, Any]) -> None:
    nx, ny = (int(v) for v in a["cells"])
    if nx * ny > 40:
        raise PartError("at most 40 cells")
    D, L, k = a["d"], a["length"], 0
    for i in range(nx):
        for j in range(ny):
            k += 1
            at = ((i - (nx - 1) / 2) * (D + 0.02), (j - (ny - 1) / 2) * (D + 0.02))
            p.add(f"cell{k}_plastic", cut(cyl(D, L - 1, (*at, 0), edge=0.6, both=True), cyl(D + 2, 0.8, (*at, L - 4.2), bore=D - 1.0)), _colour(a["colour"]))
            p.add(f"cap{k}_steel", cyl(D * 0.42, 1.2, (*at, L - 1)), STEEL)


@kind("solar_panel", "Framed solar panel", "solar panel, pv panel, photovoltaic", "size as given; frame and cells typical, estimated", group="electrical", frame="lies on z = 0 face up, centred", size=[350, 280, 17], cells=[6, 4])
def _solar(p: Part, a: dict[str, Any]) -> None:
    w, d, h = a["size"]
    nx, ny = (int(v) for v in a["cells"])
    p.add("frame_aluminium", cut(box(w, d, h, edge=0.0), box(w - 20, d - 20, h, (0, 0, h - 3.2)), box(w - 6, d - 6, h - 5, (0, 0, -0.01))), ALUMINIUM)
    p.add("back_white", box(w - 20.2, d - 20.2, 1.2, (0, 0, h - 3.2)), WHITE)
    cx, cy = (w - 24) / nx, (d - 24) / ny
    for k, (i, j) in enumerate(((i, j) for i in range(nx) for j in range(ny)), 1):
        p.add(f"cell{k}_glass", box(cx - 2, cy - 2, 0.6, ((i - (nx - 1) / 2) * cx, (j - (ny - 1) / 2) * cy, h - 2.0), r=2), (.03, .06, .16))


@kind("barrel_jack", "Panel DC socket, 5.5 x 2.1 mm", "barrel jack, dc jack, dc socket, dc-jack, dc022", "8 mm hole, 11 mm flange, the usual DC-022 size; estimated", group="electrical", frame="panel's front at z = 0, mouth up +Z", hole=8.0, panel=2.5)
def _jack(p: Part, a: dict[str, Any]) -> None:
    h = a["hole"]
    p.add("body_plastic", cut(join(cyl(h + 3, 1.6), cyl(h - 0.3, 14, (0, 0, -14))), cyl(5.6, 11, (0, 0, -9))), BLACK)
    p.add("pin_brass", cyl(2.0, 8.5, (0, 0, -9), edge=0.3), BRASS)
    p.add("nut_steel", prism(6, h + 3, 2, (0, 0, -a["panel"] - 2), bore=h + 0.1), STEEL)


@kind("cable_gland", "Cable gland", "cable gland, gland, pg7, pg9, m16 gland, grommet, strain relief", "PG7: 12.5 mm hole, estimated", group="electrical", frame="outside of the wall at z = 0, dome up +Z", hole=12.5, cable=5.0, panel=2.5)
def _gland(p: Part, a: dict[str, Any]) -> None:
    h, c = a["hole"], a["cable"]
    p.add("body_plastic", join(prism(6, h * 1.25, h * 0.4, bore=c + 0.6), cyl(h - 0.3, h * 0.7, (0, 0, -h * 0.7), bore=c + 0.6)), BLACK)
    dome = _soften(_cq().Workplane("XY").circle(h * 0.58).circle(c / 2 + 0.3).extrude(h * 0.75), ">Z and %CIRCLE", h * 0.18)
    p.add("dome_plastic", moved(dome, (0, 0, h * 0.4)), BLACK)
    p.add("nut_plastic", prism(6, h * 1.25, h * 0.35, (0, 0, -a["panel"] - h * 0.35), bore=h + 0.05), BLACK)


# --- circuit boards -----------------------------------------------------------------------------------------------------------------
UNO = "68.6 x 53.3 mm with its four holes: https://docs.arduino.cc/resources/datasheets/A000066-datasheet.pdf page 10; parts from KiCad's library, placed by eye from the same sheet"


@kind("arduino_uno", "Arduino Uno R3", "arduino uno, uno r3, ks0001, uno-r3", UNO, exact="uno, a000066, ks0001", group="board", frame="board's underside at z = 0, corner by the USB socket at (0, 0), USB towards -X; mounting holes in the result")
def _uno(p: Part, a: dict[str, Any]) -> None:
    t = 1.6
    edge = [(0, 0), (66.04, 0), (66.04, 2.5), (68.58, 5.1), (68.58, 37.8), (66.04, 40.3), (66.04, 51.8), (64.5, 53.34), (0, 53.34)]
    holes = [(15.24, 50.8), (66.04, 35.56), (66.04, 7.62), (13.97, 2.54)]
    on = [("jack", "Connector_BarrelJack.3dshapes/BarrelJack_Horizontal", 12.3, 7.6, 180), ("mcu", "Package_DIP.3dshapes/DIP-28_W7.62mm_Socket", 30.0, 10.2, 90),
          ("mcu_chip", "Package_DIP.3dshapes/DIP-28_W7.62mm", 30.0, 10.2, 90, 4.6), ("usb_chip", "Package_QFP.3dshapes/TQFP-32_7x7mm_P0.8mm", 29.0, 38.0, 0), ("crystal", "Crystal.3dshapes/Crystal_SMD_HC49-SD", 19.0, 30.5, 90), ("capacitor1", "Capacitor_SMD.3dshapes/CP_Elec_6.3x5.4", 17.5, 20.9, 0),
          ("capacitor2", "Capacitor_SMD.3dshapes/CP_Elec_6.3x5.4", 24.6, 20.9, 0), ("regulator", "Package_TO_SOT_SMD.3dshapes/SOT-223", 7.0, 21.5, 90), ("reset", "Button_Switch_THT.3dshapes/SW_PUSH_6mm", 3.2, 49.6, 0),
          ("icsp", "Connector_PinHeader_2.54mm.3dshapes/PinHeader_2x03_P2.54mm_Vertical", 64.8, 25.4, 180), ("led", "LED_SMD.3dshapes/LED_0805_2012Metric", 56.5, 40.0, 90)]
    board(p, flat(edge, t), t, PCB_TEAL, on, [(x, y, 3.2) for x, y in holes])
    can = cut(box(16.4, 12.0, 10.9, (1.8, 38.1, t), r=0), box(9, 8.6, 8.0, (-3.0, 38.1, t + 1.5)))  # KiCad has no USB B socket: 12 x 16 x 10.9 mm, estimated
    p.add("usb_steel", can, STEEL)
    p.add("usb_tongue_plastic", box(7.9, 5.6, 3.2, (-2.45, 38.1, t + 3.8)), WHITE)
    for name, n, x, y in (("socket_digital1", 10, 18.8, 50.8), ("socket_digital2", 8, 45.72, 50.8), ("socket_power", 8, 27.94, 2.54), ("socket_analog", 6, 50.8, 2.54)):
        header(p, n, (x, y, t), name, socket=True)
    p.points.update({f"hole{i}": [x, y, 0] for i, (x, y) in enumerate(holes, 1)}, usb=[-6.4, 38.1, 7], jack=[-1.8, 7.6, 8], top=[34, 26, 12])


@kind("arduino_nano", "Arduino Nano", "arduino nano, nano v3, nano", "43.2 x 18 mm, holes 40.64 x 15.24, header strips 2.5 mm: https://docs.arduino.cc/resources/datasheets/A000005-datasheet.pdf page 11; parts from KiCad's library, placed by eye", exact="nano", group="board", frame="board's underside at z = 0, centred, USB towards +X; pins below when pins is true", pins=True)
def _nano(p: Part, a: dict[str, Any]) -> None:
    t = 1.6
    on = [("usb", "Connector_USB.3dshapes/USB_Mini-B_Lumberg_2486_01_Horizontal", 18.4, 0, 90), ("mcu", "Package_QFP.3dshapes/TQFP-32_7x7mm_P0.8mm", 4, 0, 45), ("reset", "Button_Switch_SMD.3dshapes/SW_SPST_TL3342", -5.5, 0, 90),
          ("icsp", "Connector_PinHeader_2.54mm.3dshapes/PinHeader_2x03_P2.54mm_Vertical", -20.0, 2.54, 0), ("led1", "LED_SMD.3dshapes/LED_0603_1608Metric", -11.5, 3.9, 0), ("led2", "LED_SMD.3dshapes/LED_0603_1608Metric", -11.5, 1.3, 0), ("led3", "LED_SMD.3dshapes/LED_0603_1608Metric", -11.5, -1.3, 0), ("led4", "LED_SMD.3dshapes/LED_0603_1608Metric", -11.5, -3.9, 0)]
    pads = [(-17.78 + 2.54 * i, s * 7.62, 1.0) for i in range(15) for s in (-1, 1)] if not a["pins"] else []
    board(p, box(43.2, 18, t), t, PCB_BLUE, on, [(x * 20.32, y * 7.62, 1.8) for x in (-1, 1) for y in (-1, 1)] + pads)
    if a["pins"]:
        for s, n in ((-1, "left"), (1, "right")):
            header(p, 15, (-17.78, s * 7.62, 0), f"pins_{n}", down=6)
    p.points.update(usb=[22, 0, 3.5], hole=[20.32, 7.62, 0])


@kind("arduino_pro_micro", "Arduino Pro Micro (ATmega32U4)", "pro micro, promicro, 32u4", "33 x 18 mm, twelve pins a side: the usual seller's size, estimated; parts from KiCad's library, placed by eye", exact="pro micro", group="board", frame="board's underside at z = 0, centred, USB towards +X", pins=True)
def _promicro(p: Part, a: dict[str, Any]) -> None:
    t = 1.6
    on = [("usb", "Connector_USB.3dshapes/USB_Micro-B_Molex_47346-0001", 14.3, 0, 90), ("mcu", "Package_QFP.3dshapes/TQFP-44_10x10mm_P0.8mm", -2.0, 0, 45), ("crystal", "Crystal.3dshapes/Crystal_SMD_3225-4Pin_3.2x2.5mm", -12.5, 0, 0)]
    board(p, box(33, 18, t), t, PCB_BLUE, on)
    if a["pins"]:
        for s, n in ((-1, "left"), (1, "right")):
            header(p, 12, (-14.6, s * 7.62, 0), f"pins_{n}", down=6)


@kind("esp32_devkit", "ESP32 development board", "esp32-devkitc, esp32 devkit, esp32 dev, esp32 board, nodemcu-32, esp32", "48.3 x 27.9 mm, 19 pins a side: ESP32-DevKitC V4 in data/device_modules.json; parts from KiCad's library, placed by eye", exact="esp32-devkitc", group="board", frame="board's underside at z = 0, centred, USB towards +X, antenna past -X", pins=True)
def _esp32(p: Part, a: dict[str, Any]) -> None:
    t = 1.6
    on = [("module", "RF_Module.3dshapes/ESP32-WROOM-32E", -17.5, 0, 90), ("usb", "Connector_USB.3dshapes/USB_Micro-B_Molex_47346-0001", 22.2, 0, 90), ("usb_chip", "Package_DFN_QFN.3dshapes/QFN-28-1EP_5x5mm_P0.5mm_EP3.35x3.35mm", 8.5, 3.5, 0), ("regulator", "Package_TO_SOT_SMD.3dshapes/SOT-223", 9.5, -5.0, 0),
          ("button_en", "Button_Switch_SMD.3dshapes/SW_SPST_TL3342", 20.5, 8.0, 0), ("button_boot", "Button_Switch_SMD.3dshapes/SW_SPST_TL3342", 20.5, -8.0, 0)]
    board(p, box(48.26, 27.94, t), t, PCB_BLACK, on)
    if a["pins"]:
        for s, n in ((-1, "left"), (1, "right")):
            header(p, 19, (-22.86, s * 12.7, 0), f"pins_{n}", down=6)
    p.points.update(usb=[25, 0, 3])


@kind("circuit_module", "Small breakout or module board", "breakout, module, brushed motor driver, stepper driver, drv8871, l298, a4988, tmc2209, tb6612, lm2596, buck converter, step-down, step down, motor driver, driver board, mosfet module, sensor board", "outside size as given or typical; what sits on it is typical of its look, estimated", group="board",
      frame="board's underside at z = 0, centred, terminals towards -X, header towards +X", size=[43, 21, 1.6], look="buck", colour=None)
def _module(p: Part, a: dict[str, Any]) -> None:
    w, d, t = a["size"]
    look = str(a["look"])
    P, S = "Package_TO_SOT_SMD.3dshapes/", "Capacitor_SMD.3dshapes/"
    screw = "TerminalBlock_Phoenix.3dshapes/TerminalBlock_Phoenix_MKDS-1,5-{0}-5.08_1x{0:0>2}_P5.08mm_Horizontal"
    looks: dict[str, tuple[list, tuple]] = {
        # laid out after shop photographs of the usual 43 x 21 mm module, IN at the left: the screw stands on the edge the chip's legs point away from
        "buck": ([("input_cap", S + "CP_Elec_6.3x7.7", -w * 0.40, -d * 0.04, 90), ("chip", P + "TO-263-5_TabPin3", -w * 0.16, d * 0.13, 90), ("inductor", "Inductor_SMD.3dshapes/L_Bourns_SRR1260", w * 0.15, -d * 0.11, 0), ("output_cap", S + "CP_Elec_6.3x7.7", w * 0.40, -d * 0.04, 90),
                  ("trimmer", "Potentiometer_THT.3dshapes/Potentiometer_Bourns_3296W_Vertical", w * 0.15, d * 0.375, 180)], PCB_BLUE),
        "driver": ([("chip", "Package_SO.3dshapes/SOIC-8_3.9x4.9mm_P1.27mm", w * 0.17, 0, 90), ("terminal", screw.format(2), -w * 0.5 + 5.2, 2.54, 270), ("cap1", S + "C_1206_3216Metric", w * 0.14, d * 0.36, 0), ("resistor1", "Resistor_SMD.3dshapes/R_0805_2012Metric", w * 0.14, -d * 0.36, 0)], PCB_BLACK),
        "sensor": ([("chip", "Package_SO.3dshapes/SOIC-8_3.9x4.9mm_P1.27mm", -w * 0.1, 0, 90), ("cap1", S + "C_0805_2012Metric", w * 0.15, d * 0.25, 0), ("resistor1", "Resistor_SMD.3dshapes/R_0805_2012Metric", w * 0.15, -d * 0.25, 0)], PCB_BLUE),
        "relay": ([("relay", "Relay_THT.3dshapes/Relay_SPDT_SANYOU_SRD_Series_Form_C", -w * 0.1 + 7.1, 0, 180), ("terminal", screw.format(3), -w * 0.5 + 5.2, 5.08, 270), ("led", "LED_SMD.3dshapes/LED_0805_2012Metric", w * 0.38, -d * 0.35, 0), ("diode", "Diode_SMD.3dshapes/D_SMA", w * 0.3, d * 0.35, 0)], PCB_BLUE)}
    if look not in looks:
        raise PartError("look must be one of " + ", ".join(looks))
    on, colour = looks[look]
    corner = min(2.4, w * 0.06)
    holes = [(-w * 0.34, d * 0.36, 3.0), (w * 0.34, -d * 0.36, 3.0)] if look == "buck" else [(x * (w / 2 - corner), y * (d / 2 - corner), corner * 1.05) for x, y in (((1, 1), (-1, -1)) if look != "relay" else ((1, 1), (1, -1), (-1, 1), (-1, -1)))]
    board(p, box(w, d, t, r=1.0), t, _colour(a["colour"]) if a["colour"] else colour, on, holes)
    if look in ("driver", "sensor", "relay"):
        n = min(4, max(3, int((d - 4) // 2.54)))
        header(p, n, (w / 2 - 2.2, -(n - 1) * 1.27, t), "header", "Y")


@kind("relay_module", "Relay module, one or more channels", "relay module, relay board, srd-05, 5v relay, relay", "50 x 26 mm for one channel, the usual size, estimated; relay and terminals from KiCad's library", group="electrical", frame="board's underside at z = 0, centred", size=[50, 26, 1.6])
def _relay_module(p: Part, a: dict[str, Any]) -> None:
    _module(p, {"size": a["size"], "look": "relay", "colour": None})


@kind("lcd_character", "Character display, 16 x 2, with bezel", "1602, lcd, 16x2, character display, hd44780", "80 x 36 mm board, 71 x 24 mm bezel, holes 75 x 31: the usual 1602 module, estimated", exact="1602, 16x2", group="control", frame="board's underside at z = 0, centred, screen up +Z")
def _lcd(p: Part, a: dict[str, Any]) -> None:
    p.add("board", cut(box(80, 36, 1.6), *[cyl(3, 9, (s * 37.5, t * 15.5, -3)) for s in (-1, 1) for t in (-1, 1)], *[cyl(1, 9, (-36 + 2.54 * i + 4, 15.5, -3)) for i in range(16)]), PCB_GREEN)
    p.add("bezel_steel", cut(box(71.3, 24.2, 7.4, (0, 0, 1.6), r=1, edge=0.6, both=False), box(64.6, 14.6, 9, (0, 0, 2.6))), DARK_STEEL)
    p.add("glass", box(64.4, 14.4, 5.6, (0, 0, 2.6)), (.10, .26, .62))
    n = 0
    for row in (0, 1):  # the 32 character cells, faintly
        for i in range(16):
            n += 1
            p.add(f"cell{n}", box(2.95, 5.5, 0.15, ((i - 7.5) * 3.55, (0.5 - row) * 5.95, 8.2)), (.17, .36, .74))


@kind("oled", "Small OLED module", "oled, ssd1306, sh1106, 0.96", "27.5 mm square, lit area 21.7 x 10.9: data/device_modules.json", exact="ssd1306, 0.96", group="control", frame="board's underside at z = 0, centred, screen up +Z, header along +Y edge")
def _oled(p: Part, a: dict[str, Any]) -> None:
    p.add("board", cut(box(27.5, 27.5, 1.2, r=1), *[cyl(2.2, 9, (s * 11.5, t * 11.5, -3)) for s in (-1, 1) for t in (-1, 1)], *[cyl(1, 9, (-3.81 + 2.54 * i, 12.2, -3)) for i in range(4)]), PCB_BLUE)
    p.add("glass", cut(box(26.7, 19.3, 1.6, (0, -1.0, 1.2)), box(21.8, 11.0, 1, (0, 0.6, 2.6))), (.03, .03, .04))
    p.add("screen", box(21.7, 10.9, 0.2, (0, 0.6, 2.6)), (.02, .05, .12))


# --- heat and air -------------------------------------------------------------------------------------------------------------------
FAN = {40: (32.0, 3.5, 10), 60: (50.0, 4.3, 15), 80: (71.5, 4.3, 25), 92: (82.5, 4.3, 25), 120: (105.0, 4.3, 25)}


@kind("fan", "Axial fan", "axial fan, cooling fan, blower fan, 120 mm fan, 80 mm fan, 40 mm fan, fan", "hole pitch 32, 50, 71.5, 82.5 and 105 mm for 40, 60, 80, 92 and 120 mm fans: the drawings named in data/donor_geometry.json; depth as given, blades typical", exact="fan", group="heat", frame="lies on z = 0, centred, air along Z", size=80, depth=None, blades=7, colour="black")
def _fan(p: Part, a: dict[str, Any]) -> None:
    S = int(a["size"])
    if S not in FAN:
        raise PartError("size must be one of " + ", ".join(map(str, FAN)))
    cq, (pitch, hole, usual) = _cq(), FAN[S]
    h, t = float(a["depth"] or usual), min(4.0, S * 0.05)
    bore = S * 0.95
    spots = [(x * pitch / 2, y * pitch / 2) for x in (-1, 1) for y in (-1, 1)]
    ring = cyl(S, h)
    frame = join(box(S, S, t, r=S * 0.06), box(S, S, t, (0, 0, h - t), r=S * 0.06), ring)
    keep = box(S, S, h, r=S * 0.06)
    frame = cut(frame.intersect(keep), cyl(bore, h + 2, (0, 0, -1)), *[cyl(hole, h + 2, (x, y, -1)) for x, y in spots])
    hub = S * 0.36
    struts = [box(bore / 2 + 1, 2.2, 2, (bore / 4 + 0.5, 0, 0)).rotate(cq.Vector(0, 0, 0), cq.Vector(0, 0, 1), 45 + 90 * i) for i in range(4)]
    struts = [cut(s, cyl(S * 3, 9, (0, 0, -3), bore=bore + 0.4)) for s in struts]
    p.add("frame_plastic", join(frame, cyl(hub, 2.0), *struts), _colour(a["colour"]))
    n, r0, r1 = int(a["blades"]), hub / 2 - 0.4, bore / 2 - 0.8
    blade_h = h - 2.0 - 1.6
    blades = []
    for i in range(n):
        lean = 360 / n * 0.55
        rows = [[(r * math.cos(q), r * math.sin(q)) for r, q in ((r0, q0), (r1, q0 + 0.10), (r1, q0 + 0.10 + 1.4 / r1), (r0, q0 + 1.4 / r0))] for q0 in (0.0, math.radians(lean))]
        b = cq.Workplane("XY").polyline(rows[0]).close().workplane(offset=blade_h).polyline(rows[1]).close().loft(ruled=True)
        blades.append(_val(b.rotate((0, 0, 0), (0, 0, 1), 360 * i / n).translate((0, 0, 2.8))))
    p.add("rotor_plastic", join(cyl(hub, h - 2.0 - 0.8, (0, 0, 2.0), edge=0.8), *blades), tuple(min(1, c * 1.6 + 0.02) for c in _colour(a["colour"])))
    p.add("badge", cyl(hub * 0.78, 0.3, (0, 0, h - 0.8)), LIGHT)
    p.points.update({f"hole{i}": [x, y, h] for i, (x, y) in enumerate(spots, 1)})


@kind("heater_cartridge", "Cartridge heater", "cartridge heater, heater cartridge, heating rod", "size as given; 6 x 20 mm is the common one in 3D printers, estimated", exact="6x20", group="heat", frame="along +Z from z = 0, leads up", d=6.0, length=20.0)
def _cartridge(p: Part, a: dict[str, Any]) -> None:
    d, L = a["d"], a["length"]
    p.add("tube_steel", cyl(d, L, edge=0.3, both=True), STEEL)
    for i, s in enumerate((-1, 1), 1):
        p.add(f"lead{i}_rubber", cyl(d * 0.3, 25, (s * d * 0.22, 0, L)), RED)


@kind("heater_pad", "Silicone heater mat", "silicone heater, heater pad, heating pad, heat mat, heating mat, heating film, heater mat, film heater, polyimide heater", "size as given; about 1.5 mm thick, estimated", group="heat", frame="lies on z = 0, centred, leads towards +X", size=[150, 100], t=1.5)
def _pad(p: Part, a: dict[str, Any]) -> None:
    (w, d), t = a["size"], a["t"]
    p.add("mat_orange", box(w, d, t, r=4), (.74, .27, .10))
    rows = max(3, min(9, int(d // 14)))
    y = [(i - (rows - 1) / 2) * (d - 16) / (rows - 1) for i in range(rows)]
    tracks = [box(w - 16, 1.6, 0.15, (0, v, t)) for v in y] + [box(1.6, (d - 16) / (rows - 1), 0.15, ((w / 2 - 8.8) * (-1) ** i, (y[i] + y[i + 1]) / 2, t)) for i in range(rows - 1)]
    p.add("element", join(*tracks), (.42, .16, .07))
    p.add("lead_cover", box(14, 18, 2.2, (w / 2 - 7, 0, t + 0.15), r=2), (.62, .20, .08))
    for i, s in enumerate((-1, 1), 1):
        p.add(f"lead{i}_rubber", cyl(2.2, 30, (w / 2, s * 3, t + 1.25), "X"), RED if s < 0 else BLACK)


@kind("ptc_heater", "PTC air heater with fins", "ptc heater, ptc, air heater", "size as given, fins typical, estimated", group="heat", frame="stands on z = 0, air along Y, centred", size=[120, 26, 50])
def _ptc(p: Part, a: dict[str, Any]) -> None:
    w, d, h = a["size"]
    p.add("bar_aluminium", box(w - 16, d, 5, (0, 0, h / 2 - 2.5)), ALUMINIUM)
    n = max(8, min(36, int((w - 20) / 3.2)))
    high = h / 2 - 2.5
    for name, z, hh in (("lower", 0, high), ("upper", h / 2 + 2.5, high)):
        fins = [box(0.8, d, hh, ((i - (n - 1) / 2) * (w - 20) / (n - 1), 0, z)) for i in range(n)]
        cap = box(w - 16, d, 1.2, (0, 0, 0 if name == "lower" else h - 1.2))
        p.add(f"fins_{name}_aluminium", join(cap, *fins), ALUMINIUM)
    for s, n_ in ((-1, "left"), (1, "right")):
        p.add(f"end_{n_}_plastic", cut(box(8, d + 4, h, (s * (w / 2 - 4), 0, 0), r=1.5), cyl(4.2, 60, (s * (w / 2 - 4), -30, h * 0.8), "Y")), BLACK)


# --- cases and things a machine acts on ---------------------------------------------------------------------------------------------
@kind("project_box", "Plastic project box with a screwed lid", "project box, abs box, abs-box, project enclosure, abs enclosure, junction box, plastic enclosure, instrument case", "outside size as given; wall 2.5 mm, corner screws typical, estimated", group="frame",
      frame="back on z = 0, long side along X, centred, lid up +Z. holes: [[side, u, v, diameter], ...]: on the lid u, v are x, y; on +x or -x u is y and v is z; on +y or -y u is x and v is z", size=[158, 90, 60], wall=2.5, colour="light", lid_colour=None, vents=True, holes=[], clear_lid=False)
def _case(p: Part, a: dict[str, Any]) -> None:
    w, d, h = a["size"]
    t, lid = a["wall"], max(8.0, h * 0.16)
    base = h - lid
    drills: dict[str, list] = {"lid": [], "base": []}
    for side, u, v, dia in a["holes"]:
        side = str(side).lower()
        if side == "lid":
            drills["lid"].append(cyl(dia, 30, (u, v, h - 15)))
        elif side in ("+x", "-x", "+y", "-y"):
            s = 1 if side[0] == "+" else -1
            drills["base"].append(cyl(dia, 24, (s * w / 2 - 12, u, v), "X") if side[1] == "x" else cyl(dia, 24, (u, s * d / 2 - 12, v), "Y"))
        else:
            raise PartError("a hole's side must be lid, +x, -x, +y or -y")
    corners = [(x * (w / 2 - 6), y * (d / 2 - 6)) for x in (-1, 1) for y in (-1, 1)]
    room = box(w - 2 * t, d - 2 * t, h, (0, 0, t), r=3)
    posts = [box(9, 9, base - t, (x, y, t)) for x, y in corners]
    slots = [box(2.2, 30, min(base * 0.45, 26), ((i - 3.5) * 6, s * d / 2, base * 0.28), r=1.05) for i in range(8) for s in (-1, 1)] if a["vents"] else []
    body = join(cut(box(w, d, base, r=5, edge=0.0), room), *posts)
    body = _val(_soften(_cq().Workplane(obj=body), "<Z", 1.2))
    p.add("base_plastic", cut(body, *[cyl(2.6, 16, (x, y, base - 15)) for x, y in corners], *slots, *drills["base"]), _colour(a["colour"]))
    top = cut(box(w, d, lid, (0, 0, base), r=5, edge=1.4, both=False), box(w - 2 * t, d - 2 * t, lid, (0, 0, base - t), r=3))
    top = join(top, *[box(9, 9, lid - t, (x, y, base)) for x, y in corners])
    step = cut(box(w + 2, d + 2, 0.6, (0, 0, base)), box(w - 1.0, d - 1.0, 3, (0, 0, base - 1), r=4.6))  # the shadow line where lid meets box
    p.add("lid_clear" if a["clear_lid"] else "lid_plastic", cut(top, step, *[cyl(3.4, 40, (x, y, base - 9)) for x, y in corners], *[cyl(6.4, 9, (x, y, h - 3.4)) for x, y in corners], *drills["lid"]), CLEAR if a["clear_lid"] else _colour(a["lid_colour"] or a["colour"]))
    for i, (x, y) in enumerate(corners, 1):
        p.add(f"screw{i}", cut(cyl(5.8, 2.2, (x, y, h - 3.4)), box(4, 0.8, 1, (x, y, h - 1.9)), box(0.8, 4, 1, (x, y, h - 1.9))), STEEL)
    p.points.update(lid=[0, 0, h], inside=[0, 0, t])


@kind("curtain", "Curtain on gliders", "curtain, drape, blind", "a stand-in for the client's own curtain: width, drop and folds as given", group="acted on", frame="hangs down from z = 0, along X from x = 0, folds towards +-Y; gliders above", width=600.0, drop=900.0, folds=9, depth=46.0, t=1.6, colour="fabric", carrier=True)
def _curtain(p: Part, a: dict[str, Any]) -> None:
    cq, w, n, amp, t = _cq(), a["width"], int(a["folds"]), a["depth"] / 2, a["t"]
    pts = [(w * i / (4 * n), amp * math.sin(2 * math.pi * i / 4)) for i in range(4 * n + 1)]
    pts = [(x, y * (0.86 + 0.14 * math.cos(1.7 * i))) for i, (x, y) in enumerate(pts)]  # no two folds hang quite alike
    line = cq.Edge.makeSpline([cq.Vector(x, y, 0) for x, y in pts])
    sides: list[list] = [[], []]
    for i in range(24 * n + 1):  # the cloth's two faces, half its thickness either side of the line
        at, along_it = line.positionAt(i / (24 * n)), line.tangentAt(i / (24 * n))
        for k, s in enumerate((-1, 1)):
            sides[k].append((at.x - s * along_it.y * t / 2, at.y + s * along_it.x * t / 2))
    a_side, b_side = sides[0], sides[1][::-1]
    cloth = cq.Workplane("XY").moveTo(*a_side[0]).spline(a_side[1:], includeCurrent=True).lineTo(*b_side[0]).spline(b_side[1:], includeCurrent=True).close().extrude(-a["drop"])
    p.add("cloth_fabric", cloth, FABRIC if a["colour"] == "fabric" else _colour(a["colour"]))
    for i in range(n + 1):
        x = min(max(w * i / n, 4), w - 4)
        p.add(f"glider{i + 1}_white", join(box(7, 7, 6, (x, 0, 0)), cyl(4, 8, (x, 0, 6)), cyl(9, 3, (x, 0, 14))), WHITE)
    p.points.update(lead_edge=[0, 0, 0], far_edge=[w, 0, 0], glider_top=[0, 0, 17])


FABRIC = (.62, .66, .70)
COLOURS["fabric"] = FABRIC


@kind("curtain_rail", "Curtain rail, slotted C channel", "curtain rail, curtain track", "a stand-in for the client's own rail: 22 x 24 mm aluminium channel", group="acted on", frame="along X from x = 0; the gliders' heads run on z = 0 inside it, slot down", length=1200.0)
def _curtain_rail(p: Part, a: dict[str, Any]) -> None:
    prof = [(-11, -2), (-3.2, -2), (-3.2, 0), (-9, 0), (-9, 9), (9, 9), (9, 0), (3.2, 0), (3.2, -2), (11, -2), (11, 11), (-11, 11)]
    p.add("rail_aluminium", _val(_cq().Workplane("YZ").polyline(prof).close().extrude(a["length"])), WHITE)
    for s, x in (("start", -4), ("end", a["length"])):
        p.add(f"cap_{s}_plastic", box(4, 24, 14.5, (x + 2, 0, -2.75), r=0, edge=0.0), LIGHT)
    p.points.update(top=[0, 0, 11], end=[a["length"], 0, 0])


@kind("plant", "Potted herb in a net cup", "herb, plant, seedling, net pot", "a stand-in to show what the machine is for", group="acted on", frame="the cup hangs in a hole of diameter cup with its rim on z = 0, leaves above", cup=48.0, height=110.0, leaves=14, seed=1)
def _plant(p: Part, a: dict[str, Any]) -> None:
    cq, D, H = _cq(), a["cup"], a["height"]
    slots = [box(3, D, 24, (0, D / 2, -32)).rotate(cq.Vector(0, 0, 0), cq.Vector(0, 0, 1), 30 * i) for i in range(12)]
    cup = turned([(0, -45), (D * 0.33, -45), (D * 0.47, 0), (D * 0.58, 0), (D * 0.58, 2), (D * 0.44, 2), (D * 0.30, -43), (0, -43)])
    p.add("cup_plastic", cut(cup, *slots), BLACK)
    p.add("pebbles", turned([(0, -43), (D * 0.29, -43), (D * 0.415, -2), (D * 0.3, 1.5), (0, 2.5)]), (.45, .30, .20))
    base, k = 2.4, int(a["seed"])
    n, stem, leaves = int(a["leaves"]), cyl(3.2, H * 0.8, (0, 0, base)), []
    for i in range(n):
        f = i / max(1, n - 1)
        z, size = base + H * (0.16 + 0.60 * f), D * (0.66 - 0.32 * f) * (0.9 + 0.2 * ((i * 7 + k) % 5) / 4)
        blade = cq.Workplane("XY").polyline([(-1.0, -0.8), (size * 0.18, -size * 0.17), (size * 0.42, -size * 0.25), (size * 0.72, -size * 0.17), (size, 0), (size * 0.72, size * 0.17), (size * 0.42, size * 0.25), (size * 0.18, size * 0.17), (-1.0, 0.8)]).close().extrude(0.8)
        blade = _soften(blade, "|Z", size * 0.05)
        leaves.append(_val(blade.rotate((0, 0, 0), (0, 1, 0), -(14 + 40 * f)).rotate((0, 0, 0), (0, 0, 1), 137.5 * i + 40 * k).translate((0, 0, z))))
    whole = stem.fuse(*leaves)
    p.add("herb_leaves", max(whole.Solids(), key=lambda s: s.Volume()), (.20, .46, .16))


# --- asking for one -----------------------------------------------------------------------------------------------------------------
def _colour(name: Any) -> tuple[float, float, float]:
    if isinstance(name, (list, tuple)) and len(name) == 3:
        return tuple(max(0.0, min(1.0, float(v))) for v in name)
    text = str(name).lower().strip()
    if re.fullmatch(r"#[0-9a-f]{6}", text):
        return tuple(int(text[i:i + 2], 16) / 255 for i in (1, 3, 5))
    text = {"natural": "ivory", "fabric": "fabric", "gray": "grey", "aluminum": "aluminium", "petg": "dark", "pla": "light", "abs": "ivory", "wood": "wood"}.get(text, text)
    if text == "wood":
        return (.68, .50, .31)
    if text not in COLOURS:
        raise PartError(f"no colour called {name}; give one of {', '.join(sorted(COLOURS))}, or #rrggbb")
    return COLOURS[text]


def _plain(text: str) -> str:
    return re.sub(r"[\s_/,;()]+", " ", str(text).lower()).strip()


def match(text: str) -> str | None:
    """The kind a parts-list line describes, by the longest of the kinds' own words in it (the earliest of equals)."""
    text = f" {_plain(text)} "
    best: tuple[int, int, str] | None = None
    for name, k in KINDS.items():
        for w in (name.replace("_", " "), *k["words"]):
            at = re.search(rf"(?<![a-z0-9]){re.escape(_plain(w))}" + (r"s?(?![a-z0-9])" if w[-1].isalpha() and len(w) < 9 else ""), text)
            if at:
                score = (len(w), -at.start(), name)
                best = max(best, score) if best else score
    return best[2] if best else None


def catalogue() -> list[dict[str, Any]]:
    return [{"part": n, "is": k["title"], "group": k["group"], "sizes": {a: v for a, v in k["defaults"].items()}, "placed": k["frame"], "figures": k["figures"]} for n, k in KINDS.items()]


def _params(name: str, given: dict[str, Any]) -> dict[str, Any]:
    out = json.loads(json.dumps(KINDS[name]["defaults"]))
    for key, v in (given or {}).items():
        if key not in out:
            raise PartError(f"{name} has no size called {key}; it takes {', '.join(out) or 'none'}")
        old = out[key]
        if isinstance(old, (int, float)) and not isinstance(old, bool):
            if isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v) or not -5000 < v < 5000:
                raise PartError(f"{name}: {key} must be a number of millimetres (or a count), not {v!r}")
        elif isinstance(old, list) and old and all(isinstance(x, (int, float)) for x in old):
            if not isinstance(v, list) or len(v) != len(old) or not all(isinstance(x, (int, float)) and 0 < x < 5000 for x in v):
                raise PartError(f"{name}: {key} must be {len(old)} numbers above 0")
        out[key] = v
    for key, v in out.items():
        if isinstance(v, (int, float)) and not isinstance(v, bool) and v <= 0 and key not in ("shaft_offset", "bend", "gap", "level", "id", "cable", "seed", "bore", "nut_z"):
            raise PartError(f"{name}: {key} must be above 0")
    return out


def _part_company(p: Part) -> None:
    """At sizes the part was not drawn for, two of its own bodies may run into each other. The later one gives way: a designer cannot mend HS's part, and was failed for
    3 mm3 of a pump inside itself (24 Dec 2026)."""
    for j in range(1, len(p.bodies)):
        for i in range(j):
            n, body, colour, faces = p.bodies[j]
            other = p.bodies[i][1]
            a, b = _bounds([body]), _bounds([other])
            if not all(a[k] < b[k + 3] and b[k] < a[k + 3] for k in range(3)) or body.intersect(other).Volume() < 0.05:
                continue
            cut = body.cut(other)
            if cut.isValid() and cut.Volume() > 0.2 * body.Volume():
                p.bodies[j] = (n, cut, colour, None if faces else faces)


def make(name: str, params: dict[str, Any] | None = None, part_number: str = "") -> tuple[Part, dict[str, Any]]:
    """The part's bodies and what is known about it. ``part_number`` is what the parts list calls it: a kind drawn for that very part
    is not a stand-in, unless its own sizes were changed."""
    wanted = str(name).strip().lower().replace("-", "_").replace(" ", "_")
    if wanted not in KINDS:
        guess = match(name)
        raise PartError(f"no part called {name}" + (f"; did you mean {guess}?" if guess else "; ask for the list"))
    k, a, p = KINDS[wanted], _params(wanted, params or {}), Part()
    if wanted == "power_brick" and not a["model"]:
        a["model"] = part_number
    k["make"](p, a)
    if params:
        _part_company(p)
    bad = [n for n, s, _, _ in p.bodies if not s.isValid() or s.Volume() <= 0]
    if bad:
        raise PartError(f"{wanted} did not come out as sound solids with these sizes ({', '.join(bad)}); try sizes nearer the usual ones")
    asked = _plain(part_number)
    stand_in = not any(re.search(rf"(?<![a-z0-9]){re.escape(_plain(e))}", asked) for e in k["exact"])
    stand_in = stand_in or wanted == "stepper" and int(a["size"]) != 17  # only the NEMA 17 is from a drawing
    why = None if not stand_in else ("no part number was given, so the shape is the usual one of its kind" if not asked else f"HS has no drawing of {part_number}; the shape is the usual one of its kind") \
        + (", at the sizes given" if params else "")
    b = _bounds([s for _, s, _, _ in p.bodies])
    return p, {"part": wanted, "is": k["title"], "sizes": a, "stand_in": stand_in, "stand_in_because": why, "figures": k["figures"], "placed": k["frame"], "points": p.points, "box_mm": b,
               "size_mm": [round(b[i + 3] - b[i], 2) for i in range(3)], "bodies": [n for n, _, _, _ in p.bodies], "left_out": p.left_out, "credits": p.credits}


def extent(solid: Any) -> Any:
    """A solid's exact box, worked out once: it takes 20 ms and more, and the room check asked again for every body at every socket and button (24 Dec 2026)."""
    known = getattr(solid, "_hs_box", None)
    if known is None:
        known = solid._hs_box = solid.BoundingBox()
    return known


def _bounds(solids: list) -> list[float]:
    bs = [extent(s) for s in solids]
    return [round(v, 2) for v in (min(b.xmin for b in bs), min(b.ymin for b in bs), min(b.zmin for b in bs), max(b.xmax for b in bs), max(b.ymax for b in bs), max(b.zmax for b in bs))]


def assembly(name: str, bodies: list) -> Any:
    """A CadQuery assembly of (name, solid, colour, face colours), which its STEP export keeps."""
    cq, asm, seen = _cq(), None, {}
    asm = cq.Assembly(name=name)
    for n, s, c, faces in bodies:
        seen[n] = seen.get(n, 0) + 1
        node = cq.Assembly(s, name=n if seen[n] == 1 else f"{n}{seen[n]}", color=cq.Color(*c) if c else None)
        for f, k in faces or []:
            try:
                node.addSubshape(f, color=cq.Color(*k))
            except (ValueError, KeyError):  # a face the move did not carry over keeps the part's own colour
                continue
        asm.add(node)
    return asm


def write(part: str, out: str, params: dict[str, Any] | None = None, part_number: str = "", name: str = "") -> dict[str, Any]:
    """One part as a STEP file, for looking at on its own or for another CAD program."""
    p, about = make(part, params, part_number)
    label = re.sub(r"[^A-Za-z0-9_-]+", "_", name or about["part"]) + ("_stand-in" if about["stand_in"] else "")
    target = Path(out)
    target.parent.mkdir(parents=True, exist_ok=True)
    assembly(label, p.bodies).export(str(target))
    return {"schema": SCHEMA, **about, "name": label, "file": str(target), "claim_boundary": BOUNDARY}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest="what", required=True)
    sub.add_parser("list")
    one = sub.add_parser("make")
    one.add_argument("part")
    one.add_argument("--params", default="{}")
    one.add_argument("--part-number", default="")
    one.add_argument("--out", required=True)
    ns = ap.parse_args(argv)
    try:
        print(json.dumps(catalogue() if ns.what == "list" else write(ns.part, ns.out, json.loads(ns.params), ns.part_number), indent=1))
    except (PartError, json.JSONDecodeError) as exc:
        print(json.dumps({"ok": False, "problems": [str(exc)]}))
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
