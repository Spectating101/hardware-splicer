"""One assembly STEP of a whole machine, from a written list of what is in it and where.

    python -m hardware_splicer.machine_model --spec spec.json --out design/cad/assembly.step --root design

A designer that may only write files cannot run CadQuery, and used to type STEP by hand: that is why saved designs were made of boxes. Here each entry of
``parts`` is one thing in the machine: a bought or salvaged part from ``part_models``, a STEP file or a routed KiCad board already in
the design, or a part to be made, described by a few shapes. Everything keeps its name and colour in the file.

Beside the STEP goes ``<name>.parts.json``: for each thing its parts-list number, where its shape came from, whether it is a stand-in, and the credits that
must stay with the file. ``assembly_quality`` reads it. It says what the designer declared, never that anything fits or works.
"""
from __future__ import annotations

import argparse
import json
import math
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any

from . import part_access, part_models as pm

SCHEMA = "hardware_splicer.machine_model.v1"
BOUNDARY = pm.BOUNDARY + " Positions are the designer's: nothing was built or measured."
MAX_PARTS = 120
MAX_POSES = 12
SPEC_HELP = (
    "{name, groups?: {name: {at, turn?}} (things that move together: a thing with in: name is placed in the group's own coordinates), parts: [THING, ...], acts_on: [names] (or acts_on_nothing: why there is no such thing), moves: [names], "
    "poses?: {name: {group or thing: {at?, turn?}}} (the machine's other positions: where each group, or thing that moves on its own, is then, in place of its own at and turn; what is not named stays as drawn. "
    "Everything in moves needs the two ends of its travel, one of them as drawn, and any position between where parts come closest; HS looks for clashes and loose parts in each), "
    "one_pose?: {name: why one position shows all of it, such as a rotor inside its housing}, plain: {name: why it really is a plain box or cylinder}, not_shown: {part_number: why it is not drawn}, not_used?: {\"thing.usb\": why nobody has to get at that socket or button in the finished machine}}. THING is {name, bom?: part_number in machine.json, "
    "at?: [x, y, z], turn?: [[axis, degrees], ...] about its own origin, x, y or z, in that order, on?: 'other.point' (put it there: at then counts from that point), my?: 'point' (which of its own points goes there), in?: a group's name, copies?: [[x, y, z], ...] (more of the same: each a place like at itself, NOT an offset from it), "
    "context?: true (the client's own thing or its surroundings, not part of the design), room?: [{for: plug or press, what: 'its USB plug', at: [x, y, z] of the mouth in its own coordinates, to: '+x', size: [width, height], reach: mm}] "
    "(kept free in front of a socket or button; HS knows it for the boards, sockets and buttons of hs_part_model; call a plug a plug in its name)} and one of: "
    "part: a kind from hs_part_model, with params; step: a STEP file in the design, with material?; pcb: a .kicad_pcb in the design, shown with its real parts; made: [SHAPE, ...], with material (a colour or #rrggbb), "
    "surface?: plastic, steel, aluminium, brass, rubber, wood, fabric or clear, and round?: 0.6 (edges broken, mm). SHAPE is joined to the ones before it, or cut from them with cut: true. It is one of {box: [w, d, h], round?: upright corners' radius}, {cylinder: [d, h]}, "
    "{tube: [od, id, h]}, {shell: [w, d, h], wall, open: '+z' or another side or two of them, round?} (a cover or tray), {outline: [[x, y], ...], h, round?}, {turned: [[radius, z], ...]}, {holes: [[x, y], ...], d, depth?, head?: countersink or counterbore diameter}, {slot: [length, width, depth]}, "
    "{seam: [w, d], z} (a parting line 0.6 mm deep round a box), {vents: [count, length, width, pitch], depth}; each with at?: [x, y, z] of the middle of its foot, and axis?: Z, X, Y, -Z, -X, -Y. Millimetres; x and y centred, z up from the foot. "
    "The machine's front faces -y: pictures are taken from the front left, a little above. A wall behind it belongs at +y.")


def _num(v: Any, n: int, what: str) -> list[float]:
    if not isinstance(v, (list, tuple)) or len(v) != n or not all(isinstance(x, (int, float)) and not isinstance(x, bool) and math.isfinite(x) and abs(x) < 20000 for x in v):
        raise pm.PartError(f"{what} must be {n} numbers in millimetres, not {json.dumps(v)}")
    return [float(x) for x in v]


SIDES = {"+x": (1, 0, 0), "-x": (-1, 0, 0), "+y": (0, 1, 0), "-y": (0, -1, 0), "+z": (0, 0, 1), "-z": (0, 0, -1)}
SHAPES = ("box", "cylinder", "tube", "shell", "outline", "turned", "holes", "slot", "seam", "vents")


def _shape(s: dict[str, Any], who: str) -> tuple[Any, bool]:
    """(solid, whether it is cut away)."""
    kind = next((k for k in SHAPES if k in s), None)
    if kind is None:
        raise pm.PartError(f"{who}: a shape must be one of {', '.join(SHAPES)}")
    v, at, axis, r = s[kind], _num(s.get("at") or [0, 0, 0], 3, f"{who}: at"), str(s.get("axis") or "Z"), float(s.get("round") or 0)
    away = bool(s.get("cut"))
    here = f"{who}: {kind}"
    if axis.upper() not in ("X", "Y", "Z", "-X", "-Y", "-Z"):
        raise pm.PartError(f"{here}: axis must be X, Y, Z, -X, -Y or -Z")
    if kind == "box":
        return pm.moved(pm.box(*_num(v, 3, here), r=r), at, axis), away
    if kind == "cylinder":
        return pm.cyl(*_num(v, 2, here), at, axis), away
    if kind == "tube":
        od, bore, h = _num(v, 3, here)
        return pm.cyl(od, h, at, axis, bore=bore), away
    if kind == "outline":
        w = pm._cq().Workplane("XY").polyline([tuple(_num(q, 2, here)) for q in v]).close().extrude(float(s["h"]))
        return pm.moved(pm._soften(w, "|Z", r), at, axis), away
    if kind == "turned":
        return pm.turned([tuple(_num(q, 2, here)) for q in v], at, axis), away
    if kind == "shell":
        w, d, h = _num(v, 3, here)
        t = float(s.get("wall") or 2.0)
        opened = [str(q).strip().lower() for q in (s.get("open") if isinstance(s.get("open"), list) else str(s.get("open") or "+z").split(","))]
        if any(q not in SIDES for q in opened) or not 0 < t < min(w, d, h) / 2:
            raise pm.PartError(f"{here}: open must name sides such as +z or -y, and wall must be thinner than half the size")
        lo, hi = [-w / 2 + t, -d / 2 + t, t], [w / 2 - t, d / 2 - t, h - t]
        for q in opened:
            for i, side in enumerate(SIDES[q]):
                if side > 0:
                    hi[i] += t + 1
                elif side < 0:
                    lo[i] -= t + 1
        room = pm.box(hi[0] - lo[0], hi[1] - lo[1], hi[2] - lo[2], ((lo[0] + hi[0]) / 2, (lo[1] + hi[1]) / 2, lo[2]), r=max(0.0, r - t))
        return pm.moved(pm.cut(pm.box(w, d, h, r=r), room), at, axis), away
    if kind == "holes":
        d, deep, head = float(s["d"]), float(s.get("depth") or 400), s.get("head")
        out = []
        for q in v:
            x, y = _num(q, 2, here)
            out.append(pm.cyl(d, deep, (x, y, 0 if s.get("depth") else -200)))
            if head:
                out.append(pm.cyl(float(head), float(s.get("head_depth") or d * 0.6), (x, y, 0)))
        return pm.moved(_together(out), at, axis), True
    if kind == "slot":
        L, w, deep = _num(v, 3, here)
        return pm.moved(pm.box(max(L, w + 0.02), w, deep, r=w / 2 - 0.005), at, axis), True
    if kind == "seam":
        w, d = _num(v, 2, here)
        ring = pm.cut(pm.box(w + 4, d + 4, 0.6, (0, 0, float(s.get("z") or 0))), pm.box(w - 1.2, d - 1.2, 4, (0, 0, float(s.get("z") or 0) - 2), r=max(0.0, r - 0.6)))
        return pm.moved(ring, at, axis), True
    n, L, w, pitch = _num(v, 4, here)
    return pm.moved(_together([pm.box(w, L, float(s.get("depth") or 20), ((i - (int(n) - 1) / 2) * pitch, 0, 0), r=w / 2 - 0.005) for i in range(int(n))]), at, axis), True


def _together(solids: list[Any]) -> Any:
    return solids[0] if len(solids) == 1 else pm._cq().Compound.makeCompound(solids)


def _break_edges(solid: Any, r: float) -> Any:
    """Bevel the edges a hand would meet (the convex ones; an inside corner stays as drawn). The kernel cannot always do every one, so it tries fewer."""
    faces: dict[int, list] = {}
    for f in solid.Faces():
        for e in f.Edges():
            faces.setdefault(e.hashCode(), []).append((e, f))
    sharp = []
    for pair in faces.values():
        if len(pair) != 2 or pair[0][0].Length() < 3 * r:
            continue
        e, at = pair[0][0], pair[0][0].positionAt(0.5)
        n1, n2 = (f.normalAt(at) for _, f in pair)
        if n1.dot(n2) < 0.8 and not solid.isInside(at + (n1 - n2) * 0.05, 1e-4):
            sharp.append(e)
    sharp.sort(key=lambda e: -e.Length())
    for some, size in ((sharp, r), (sharp, r * 0.5), (sharp[:12], r), (sharp[:4], r)):
        try:
            out = pm._val(solid.fillet(size, some) if r >= 0.9 else solid.chamfer(size, None, some)) if some else solid
            if out.isValid() and len(out.Solids()) == 1:
                return out.Solids()[0]
        except Exception:  # noqa: BLE001 - the kernel raises its own kinds
            continue
    return solid


_DRAWN: dict[str, Any] = {}  # a shape asked for again is the same shape: a wheel with 240 teeth takes seconds


def _made(t: dict[str, Any], who: str) -> Any:
    key = json.dumps([t["made"], t.get("round", 0.6)], sort_keys=True)
    if key not in _DRAWN:
        _DRAWN[key] = _draw(t, who)
    return _DRAWN[key]


def _draw(t: dict[str, Any], who: str) -> Any:
    if not isinstance(t["made"], list) or not t["made"]:
        raise pm.PartError(f"{who}: made must be a list of shapes")
    solid, waiting = None, []
    for s in t["made"]:
        got, away = _shape(s, who)
        if away:
            if solid is None:
                raise pm.PartError(f"{who}: the first shape cannot be one that cuts")
            waiting.append(got)
        else:
            solid = got if solid is None else pm.join(solid, got)
    broken = float(t.get("round", 0.6))
    if waiting:
        solid = pm.cut(solid, *waiting)
    if broken > 0:
        solid = _break_edges(solid, broken)
    if len(solid.Solids()) != 1:
        raise pm.PartError(f"{who}: the shapes make {len(solid.Solids())} separate pieces; make them touch, or give each piece an entry of its own")
    return solid


def _board(path: Path) -> tuple[list[tuple], int]:
    """A routed board's real parts, exported by KiCad, with the shapes its library has."""
    part_shapes = pm._here("part_shapes")

    text = path.read_text(encoding="utf-8")
    got = part_shapes.for_board(text)
    with tempfile.TemporaryDirectory(prefix="hs-board-") as tmp:
        out, drawn = Path(tmp) / "board.step", Path(tmp) / path.name
        drawn.write_text(got.get("text", text).replace("${KIPRJMOD}", path.parent.resolve().as_posix()), encoding="utf-8")
        run = subprocess.run(["kicad-cli", "pcb", "export", "step", "-f", "--no-dnp", "-o", str(out), str(drawn)], capture_output=True, text=True, timeout=300,
                             env={**os.environ, **{v: got["dir"] for v in got["variables"]}})
        if not out.is_file():
            raise pm.PartError(f"KiCad could not export {path.name}: {(run.stderr or run.stdout).strip()[-200:]}")
        rows = pm.step_bodies(out)
    big = max(range(len(rows)), key=lambda i: (rows[i][1].BoundingBox().xlen * rows[i][1].BoundingBox().ylen))
    b = rows[big][1].BoundingBox()
    move = pm._cq().Location(pm._cq().Vector(-b.center.x, -b.center.y, -b.zmin))
    rows = [(n, s.moved(move), c, [(f.moved(move), k) for f, k in fs] if fs else None) for n, s, c, fs in rows]
    bare, top = rows[big][1], b.zlen
    out, kept = [("board", bare, rows[big][2] or pm.PCB_GREEN, None)], 0
    for i, (n, s, c, fs) in enumerate(rows):
        if i == big:
            continue
        # A part's body is set down on the board's face where KiCad draws it a hair above or in it; that hair would read as a floating part
        q = s.BoundingBox()
        if q.zmin > top - 0.02 or q.zmin > top / 2:
            drop = pm._cq().Location(pm._cq().Vector(0, 0, top - q.zmin))
        elif q.zmax < top / 2:
            drop = pm._cq().Location(pm._cq().Vector(0, 0, -q.zmax))
        else:
            drop = None
        kept += 1
        out.append((re.sub(r"[^A-Za-z0-9_]+", "_", n), s.moved(drop) if drop else s, c or pm.LIGHT, [(f.moved(drop), k) for f, k in fs] if fs and drop else fs))
    return out, got["wanted"] - got["have"]


def _turns(t: dict[str, Any], who: str) -> list:
    turn = t.get("turn") or []
    if not all(isinstance(q, list) and len(q) == 2 and str(q[0]).lower() in ("x", "y", "z") and isinstance(q[1], (int, float)) for q in turn):
        raise pm.PartError(f"{who}: turn is a list such as [[\"x\", 90], [\"z\", 180]]")
    return turn


def _place(bodies: list[tuple], turn: list, at: list[float]) -> tuple[list[tuple], Any]:
    cq = pm._cq()
    loc = cq.Location(cq.Vector(*at))
    for axis, degrees in reversed(turn):
        loc = loc * cq.Location(cq.Vector(0, 0, 0), cq.Vector(*{"x": (1, 0, 0), "y": (0, 1, 0), "z": (0, 0, 1)}[str(axis).lower()]), float(degrees))
    return [(n, s.moved(loc), c, [(f.moved(loc), k) for f, k in fs] if fs else None) for n, s, c, fs in bodies], loc


def _inside(root: Path, rel: str) -> Path:
    path = (root / str(rel)).resolve() if not Path(str(rel)).is_absolute() else Path(str(rel)).resolve()
    for base in (root.resolve(), root.resolve().parent):  # "cad/x.step" and "design/cad/x.step" both mean the design's own file
        got = (base / str(rel)).resolve() if not Path(str(rel)).is_absolute() else path
        if got.is_file() and (got == root.resolve() or root.resolve() in got.parents):
            return got
    raise pm.PartError(f"there is no file {rel} in the design")


def _called(name: Any) -> str:
    """A thing's name as it stands in the file."""
    return re.sub(r"[^A-Za-z0-9_-]+", "_", str(name or "")).strip("_")


def _groups(spec: dict[str, Any], pose: dict[str, Any]) -> dict[str, Any]:
    out = {}
    for g, v in (spec.get("groups") or {}).items():
        v = {**v, **pose.get(g, {})}
        out[g] = _place([], _turns(v, f"group {g}"), _num(v.get("at") or [0, 0, 0], 3, f"group {g}: at"))[1]
    return out


def _spots(t: dict[str, Any], who: str, own: dict[str, list[float]], groups: dict[str, Any], near: dict[str, dict[str, list[float]]]) -> list[tuple[Any, Any]]:
    """Where a thing and its copies are, as (in its group, in the machine); its own points are added to ``near``."""
    cq = pm._cq()
    turn, group = _turns(t, who), str(t.get("in") or "")
    if group not in near:
        raise pm.PartError(f"{who}: there is no group called {group}")
    at = _num(t.get("at") or [0, 0, 0], 3, f"{who}: at")
    if t.get("my"):
        if t["my"] not in own:
            raise pm.PartError(f"{who} has no point called {t['my']}; it has {', '.join(own) or 'none'}")
        _, only = _place([], turn, [0, 0, 0])
        q = cq.Vertex.makeVertex(*own[t["my"]]).moved(only).toTuple()
        at = [a - b for a, b in zip(at, q)]
    if t.get("on"):
        if t["on"] not in near[group]:
            raise pm.PartError(f"{who}: there is no point {t['on']}" + (f" in {group}" if group else "") + f"; the points so far are {', '.join(sorted(near[group])) or 'none'}")
        at = [a + b for a, b in zip(at, near[group][t["on"]])]
    spots = [at] + [_num(c, 3, f"{who}: copies") for c in t.get("copies") or []]
    if len(spots) > 60:
        raise pm.PartError(f"{who}: at most 60 copies")
    out = []
    for i, spot in enumerate(spots):
        _, loc = _place([], turn, spot)
        wide = groups[group] * loc if group else loc
        if i == 0:
            for book, where in ((near[group], loc), (near[""], wide)):
                book.update({f"{who}.{k}": [round(v, 3) for v in cq.Vertex.makeVertex(*q).moved(where).toTuple()] for k, q in own.items() if len(q) == 3 and k != "size"})
        out.append((loc, wide))
    return out


def _numbers(loc: Any) -> list[float]:
    """A placement as the 12 numbers of its matrix, row by row."""
    t = loc.wrapped.Transformation()
    return [round(t.Value(i, j), 9) for i in (1, 2, 3) for j in (1, 2, 3, 4)]


def _poses(spec: dict[str, Any], named: list[tuple[dict[str, Any], str, str, dict[str, list[float]]]], drawn: dict[str, Any]) -> list[dict[str, Any]]:
    """Each other position of the machine: how every thing that is then elsewhere got there from where it is drawn. ``named``: (thing, its name, its label, its
    own points); ``drawn``: label -> placement."""
    poses = spec.get("poses") or {}
    if not isinstance(poses, dict) or len(poses) > MAX_POSES or not all(isinstance(v, dict) for v in poses.values()):
        raise pm.PartError(f"poses is {{name of the position: {{group or thing: {{at?, turn?}}}}}}, at most {MAX_POSES} of them")
    known, out = {*(spec.get("groups") or {}), *(who for _, who, _, _ in named)}, []
    of_groups = set(spec.get("groups") or {})
    for name, pose in poses.items():
        pose = {k if k in of_groups else _called(k): v for k, v in pose.items()}
        for k, v in pose.items():
            if k not in known:
                raise pm.PartError(f"poses, {name}: there is no group or thing called {k}")
            if not isinstance(v, dict) or not v or set(v) - {"at", "turn"}:
                raise pm.PartError(f"poses, {name}, {k}: give at, turn or both, as in groups")
        groups, moved = _groups(spec, pose), {}
        near: dict[str, dict[str, list[float]]] = {"": {}, **{g: {} for g in groups}}
        for t, who, label, own in named:
            for i, (_, wide) in enumerate(_spots({**t, **({} if who in of_groups else pose.get(who, {}))}, who, own, groups, near)):
                part = label if i == 0 else f"{label}-{i + 1}"
                step = _numbers(wide * drawn[part].inverse)
                if any(abs(a - b) > (0.01 if n % 4 == 3 else 1e-5) for n, (a, b) in enumerate(zip(step, _STILL))):
                    moved[part] = step
        out.append({"name": str(name), "moved": moved})
    return out


_STILL = [1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1, 0]


def one_position(declared: dict[str, Any]) -> list[str]:
    """What the design says moves, and shows in one position only. ``declared``: moves, poses, one_pose and parts, as in the .parts.json."""
    labels = {str(p.get("name")): str(p.get("label")) for p in declared.get("parts") or [] if isinstance(p, dict)}
    seen = {re.sub(r"-\d+$", "", n) for p in declared.get("poses") or [] if isinstance(p, dict) for n in p.get("moved") or {}}
    why = {k for k, v in (declared.get("one_pose") or {}).items() if str(v).strip()}
    return [str(w) for w in declared.get("moves") or [] if str(w) not in why and re.sub(r"-\d+$", "", labels.get(str(w), str(w))) not in seen]


def ask_for_poses(names: list[str]) -> str:
    """What to tell a designer about ``one_position``."""
    first = names[0]
    return (f"{', '.join(names[:6])}{f' and {len(names) - 6} more' if len(names) > 6 else ''} {'moves' if len(names) == 1 else 'move'}, and the model shows only one position, so nobody has seen whether anything is hit at the other end. "
            f"Give the other end of the travel in the spec of hs_machine_model and build again: \"poses\": {{\"<the other end>\": {{\"{first}\": {{\"at\": [x, y, z], \"turn\": [[\"x\", degrees]]}}, ...}}}}, naming each group or thing that is then elsewhere, "
            f"with the positions between where parts come closest. Where one position shows all of it (a rotor inside its housing, a belt that runs round), say so: \"one_pose\": {{\"{first}\": \"why\"}}")


SURFACES = ("plastic", "steel", "aluminium", "brass", "rubber", "wood", "fabric", "clear")


def look_over(spec: dict[str, Any]) -> list[str]:
    """Everything wrong with a spec that can be seen without drawing it. A designer that hears of one mistake at a time needs a turn for each."""
    wrong, names = [], {_called(t.get("name")) for t in spec["parts"]}
    for t in spec["parts"]:
        who = _called(t.get("name")) or "a thing with no name"

        def tried(check: Any) -> None:
            try:
                check()
            except pm.PartError as exc:
                wrong.append(str(exc) if str(exc).startswith(f"{who}:") else f"{who}: {exc}")
        if t.get("part"):
            kind = str(t["part"]).strip().lower().replace("-", "_").replace(" ", "_")
            if kind in pm.KINDS:
                tried(lambda: pm._params(kind, t.get("params") or {}))
            else:
                guess = pm.match(str(t["part"]))
                wrong.append(f"{who}: no part called {t['part']}; " + (f"did you mean {guess}?" if guess else "take one from the list, or draw it yourself with `made` shapes"))
        tried(lambda: pm._colour(t["material"]) if t.get("material") else None)
        tried(lambda: _turns(t, who))
        tried(lambda: _num(t.get("at") or [0, 0, 0], 3, f"{who}: at"))
        if t.get("on") and str(t["on"]).split(".")[0] not in names:
            wrong.append(f"{who}: on is {t['on']}, but there is no thing called {str(t['on']).split('.')[0]}")
    return wrong


def build(spec: dict[str, Any], out: Path | str, root: Path | str) -> dict[str, Any]:
    cq, root, out = pm._cq(), Path(root), Path(out)
    things = spec.get("parts")
    if not isinstance(things, list) or not things or len(things) > MAX_PARTS or not all(isinstance(t, dict) for t in things):
        raise pm.PartError(f"parts must be a list of 1 to {MAX_PARTS} things. spec: {SPEC_HELP}")
    if len(wrong := look_over(spec)) > 1:
        raise pm.PartError(f"{len(wrong)} things to mend in the spec: " + "; ".join(wrong))
    points: dict[str, list[float]] = {}  # in the machine's coordinates
    near: dict[str, dict[str, list[float]]] = {"": points}  # and in each group's own
    groups = _groups(spec, {})
    near.update({g: {} for g in groups})
    named: list[tuple[dict[str, Any], str, str, dict[str, list[float]]]] = []
    drawn: dict[str, Any] = {}
    top, rows, credits, problems = cq.Assembly(name=re.sub(r"[^A-Za-z0-9_-]+", "_", str(spec.get("name") or "machine"))), [], [], []
    placed: list[tuple[str, list[tuple], dict]] = []
    made: dict[str, tuple] = {}
    needs: list[tuple[str, str, dict[str, Any], Any]] = []  # room that has to stay free
    fat: dict[str, Any] = {}  # hoses and cables a little thicker, to keep water off them
    drawn_already, broken = {}, []
    for t in things:  # everything that cannot be drawn is told at once: a designer that heard of one loose piece at a time needed a run for each (24 Dec 2026)
        if t.get("made") and not any(t.get(k) for k in ("part", "step", "pcb")):
            who = _called(t.get("name"))
            try:
                drawn_already[id(t)] = _made(t, who)
            except pm.PartError as exc:
                broken.append(str(exc))
    if broken:
        raise pm.PartError(broken[0] if len(broken) == 1 else f"{len(broken)} things that cannot be drawn: " + "; ".join(broken))
    for t in things:
        who = _called(t.get("name"))
        if not who or any(who == r["name"] for r in rows):
            raise pm.PartError("every thing in parts needs a name of its own" + (f"; {who} is used twice" if who else ""))
        how = [k for k in ("part", "step", "pcb", "made") if t.get(k)]
        if len(how) != 1:
            raise pm.PartError(f"{who}: give exactly one of part, step, pcb or made")
        row: dict[str, Any] = {"name": who, "bom": t.get("bom"), "from": how[0], "stand_in": False, "context": bool(t.get("context"))}
        own: dict[str, list[float]] = {}
        if how[0] == "part":
            key = json.dumps([t["part"], t.get("params"), t.get("bom")], sort_keys=True)
            if key not in made:
                try:
                    made[key] = pm.make(str(t["part"]), t.get("params"), str(t.get("bom") or t.get("part_number") or ""))
                except pm.PartError as exc:
                    raise pm.PartError(f"{who}: {exc}") from None
            p, about = made[key]
            bodies, own = p.bodies, p.points
            row.update({k: about[k] for k in ("part", "is", "stand_in", "stand_in_because", "figures")})
            credits += [c for c in p.credits if c not in credits]
            problems += [f"{who}: left out {x}" for x in p.left_out]
        elif how[0] == "step":
            path = _inside(root, t["step"])
            got = pm.step_bodies(path)
            colour = pm._colour(t["material"]) if t.get("material") else None
            surface = _surface_word(t, who)
            bodies = [((f"{n}_{surface}" if surface else n), s, colour or c or pm.LIGHT, None if colour else f) for n, s, c, f in got]
            row["file"] = path.relative_to(root.resolve()).as_posix()
            beside = path.with_name(path.name + ".source.json")
            if beside.is_file() and (credit := json.loads(beside.read_text(encoding="utf-8")).get("credit")) and credit not in credits:
                credits.append(credit)
        elif how[0] == "pcb":
            path = _inside(root, t["pcb"])
            bodies, missing = _board(path)
            row["file"] = path.relative_to(root.resolve()).as_posix()
            if missing:
                problems.append(f"{who}: {missing} of the board's part shapes could not be had and are not shown")
            if pm.KICAD_CREDIT not in credits:
                credits.append(pm.KICAD_CREDIT)
        else:
            solid = drawn_already[id(t)]
            bodies = [(_surface_word(t, who) or "plastic", solid, pm._colour(t.get("material") or "light"), None)]
        spots = _spots(t, who, own, groups, near)
        label = who + ("_stand-in" if row["stand_in"] else "")
        named.append((t, who, label, own))
        try:
            keep = part_access.declared(t.get("room"), who) or (part_access.rooms(row["part"], about["sizes"], own) if row.get("part") else [])
        except ValueError as exc:
            raise pm.PartError(str(exc)) from None
        needs += [(label if i == 0 else f"{label}-{i + 1}", who, room, wide) for i, (_, wide) in enumerate(spots) for room in keep]
        for i, (_, wide) in enumerate(spots):
            some = [(n, s.moved(wide), c, [(f.moved(wide), k) for f, k in fs] if fs else None) for n, s, c, fs in bodies]
            drawn[label if i == 0 else f"{label}-{i + 1}"] = wide
            placed.append((label if i == 0 else f"{label}-{i + 1}", some, row))
            if row.get("part") in ("cable", "tube"):
                q = made[key][1]["sizes"]
                fat[placed[-1][0]] = pm.along(q["points"], q.get("d", q.get("od")) + 0.3, q["bend"] or 3 * q.get("d", q.get("od"))).moved(wide)
        row.update(label=label, count=len(spots), each_mm=pm._bounds([s for _, s, _, _ in placed[-len(spots)][1]]) if spots else None, box_mm=pm._bounds([s for _, bs, r in placed if r is row for _, s, _, _ in bs]))
        rows.append(row)
    _displace(placed, fat)
    for label, bodies, _ in placed:
        top.add(pm.assembly(label, bodies), name=label)
    out.parent.mkdir(parents=True, exist_ok=True)
    top.export(str(out))
    names = {r["name"] for r in rows}
    # a part is named in the file with underscores for its spaces; the list may name it either way
    spec = {**spec, **{k: [n if n in names else _called(n) for n in spec.get(k) or []] for k in ("acts_on", "moves")},
            **{k: {n if n in names else _called(n): why for n, why in (spec.get(k) or {}).items()} for k in ("one_pose", "plain")}}
    for key in ("acts_on", "moves", "one_pose"):
        gone = [n for n in spec.get(key) or [] if n not in names]
        if gone:
            problems.append(f"{key} names {', '.join(map(str, gone))}, which is not in parts")
    side = {"schema": SCHEMA, "model": out.name, "parts": rows, "acts_on": list(spec.get("acts_on") or []), "acts_on_nothing": str(spec.get("acts_on_nothing") or ""), "moves": list(spec.get("moves") or []),
            "poses": _poses(spec, named, drawn), "one_pose": dict(spec.get("one_pose") or {}), "plain": dict(spec.get("plain") or {}), "not_shown": dict(spec.get("not_shown") or {}), "credits": credits, "claim_boundary": BOUNDARY}
    if still := one_position(side):
        problems.append(ask_for_poses(still))
    unused = {".".join(_called(w) for w in str(k).split(".")): str(v).strip() for k, v in (spec.get("not_used") or {}).items() if str(v).strip()}
    side["no_room"], side["room_asked"], side["room_notes"], stray = part_access.blocked(placed, needs, unused)
    problems += side["no_room"] + side["room_asked"] + [f"not_used names {n}, and there is no such thing or socket in the model" for n in stray]
    beside = out.with_suffix(".parts.json")
    beside.write_text(json.dumps(side, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    return {**side, "file": str(out), "beside": str(beside), "points": points, "size_mm": [round(b - a, 1) for a, b in zip(*(lambda q: (q[:3], q[3:]))(pm._bounds([s for _, bs, _ in placed for _, s, _, _ in bs])))],
            "stand_ins": [f"{r['name']}: {r['stand_in_because']}" for r in rows if r["stand_in"]], "problems": problems}


def _surface_word(t: dict[str, Any], who: str) -> str:
    """How it is to look; a word HS has no look for (concrete, paint) leaves the colour alone to say it, and is no reason to refuse the model."""
    s = str(t.get("surface") or "").lower().strip()
    return s if s in SURFACES else ""


def _stack(s: Any, low: float, high: float) -> list[Any]:
    """Plain cylinders and boxes, one above the other, that hold a body between two heights."""
    cq, q, out = pm._cq(), s.BoundingBox(), []
    n = max(1, min(8, round((high - low) / 5)))
    step = (high - low) / n
    for i in range(n):
        z = low + i * step
        band = cq.Workplane("XY").box(q.xlen + 1, q.ylen + 1, step).translate((q.center.x, q.center.y, z + step / 2)).val()
        for piece in s.intersect(band).Solids():
            c = piece.BoundingBox()
            foot, area = (c.center.x, c.center.y, z - 0.1), piece.Volume() / step
            round_ = abs(c.xlen - c.ylen) < 0.16 * max(c.xlen, c.ylen) and 0.3 * c.xlen * c.ylen < area < 0.88 * c.xlen * c.ylen
            out.append(pm.cyl(max(c.xlen, c.ylen) + 0.3, step + 0.2, foot) if round_ else pm.box(c.xlen + 0.3, c.ylen + 0.3, step + 0.2, foot))
    return out


def _displace(placed: list[tuple[str, list[tuple], dict]], fat: dict[str, Any]) -> None:
    """Water gives way to whatever stands in it: to an upright round body as a cylinder, to a hose or cable along its own path, to the rest as a box,
    band by band up its height and each a hair larger. Cutting the true shapes took minutes and often failed, and in the water nobody can tell."""
    for k, (_, bodies, _) in enumerate(placed):
        for j, (n, water, colour, faces) in enumerate(bodies):
            if n.split("_")[0] != "water":
                continue
            b, tools = water.BoundingBox(), []
            for other, (label, theirs, _) in enumerate(placed):
                for m, s, _, _ in theirs:
                    q = s.BoundingBox()
                    if other == k or m.startswith("water") or q.xmin > b.xmax or q.xmax < b.xmin or q.ymin > b.ymax or q.ymax < b.ymin or q.zmin > b.zmax or q.zmax < b.zmin:
                        continue
                    if label in fat:
                        tools.append(fat[label])
                        continue
                    tools += _stack(s, max(q.zmin, b.zmin - 0.5), min(q.zmax, b.zmax + 0.5))
            for tool in tools:
                water = water.cut(tool)
            if tools and water.Solids():
                bodies[j] = (n, max(water.Solids(), key=lambda s: s.Volume()), colour, faces)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--spec", type=Path, required=True)
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--root", type=Path, required=True, help="the design folder; step and pcb files must be in it")
    ns = ap.parse_args(argv)
    try:
        got = {"ok": True, **build(json.loads(ns.spec.read_text(encoding="utf-8")), ns.out, ns.root)}
    except pm.PartError as exc:
        got = {"schema": SCHEMA, "ok": False, "problems": [str(exc)], "claim_boundary": BOUNDARY}
    print(json.dumps(got))
    return 0


if __name__ == "__main__":
    sys.exit(main())
