"""What HS makes from a design's file of pieces and sizes: the shapes, the files to cut and print, the outlines of the drawings, and what touches what.

``design_sizes`` works out the figures and calls ``make`` here, in the native CAD interpreter. The pieces are drawn by ``machine_model``, the travel is
looked at by ``assembly_travel``. A design that has a model already keeps it: only the pieces that are in the file take the place of the ones they name,
the others stay as they are, and the answer says which.
"""
from __future__ import annotations

import fnmatch
import json
import math
import re
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

from . import assembly_travel, machine_model, part_models as pm, step_fit

OVERLAP_MM3 = 1.0   # below this two round things drawn as polygons only seem to clash
SEARCH_MM = 60.0    # a gap wider than this is not measured further
GAP_ON_SHEET = 5.0
LOOKS = {"front": ((1, 0, 0), (0, 0, 1)), "back": ((-1, 0, 0), (0, 0, 1)), "right": ((0, 1, 0), (0, 0, 1)), "left": ((0, -1, 0), (0, 0, 1)), "top": ((1, 0, 0), (0, 1, 0)), "below": ((1, 0, 0), (0, -1, 0))}
#        what runs to the right on the paper, what runs up; the viewer stands on the side the name says


def _hit(name: str, patterns: list[str]) -> bool:
    return any(fnmatch.fnmatchcase(name, p) for p in patterns)


def _named(patterns: list[str], names: list[str], who: str) -> list[str]:
    for p in patterns:
        if not any(fnmatch.fnmatchcase(n, p) for n in names):
            raise pm.PartError(f"{who}: no piece is called '{p}'")
    return [n for n in names if _hit(n, patterns)]


# ------------------------------------------------------------------------------------------------- the model

def _model(spec: dict[str, Any], out: Path) -> tuple[Path, list[dict[str, Any]], list[str], list[str]]:
    """The whole model as a GLB, a row for each piece of the file, the names that stayed from the design's own model, and what the drawing complained of."""
    import numpy as np
    import trimesh

    side = machine_model.build({"name": spec["name"], "groups": spec["groups"], "parts": spec["pieces"], "acts_on_nothing": "sizes only"}, out / "assembly.step", Path(spec["root"]))
    about = {spec["pieces"][i]["name"]: spec["pieces"][i] for i in range(len(spec["pieces"]))}
    owner = {r["label"] if i == 0 else f"{r['label']}-{i + 1}": r for r in side["parts"] for i in range(r["count"])}
    bodies: dict[str, list[tuple]] = {}
    for path, solid, colour, _ in step_fit._painted(out / "assembly.step"):
        if solid is not None:
            bits = path.split("/")
            bodies.setdefault(bits[1] if len(bits) > 1 else bits[0], []).append((bits[-1], solid, colour))
    scene, stays = trimesh.Scene(), []
    if spec.get("over"):
        old = trimesh.load(Path(spec["root"]) / spec["over"], force="scene")
        names = sorted(old.graph.nodes_geometry)
        gone = {n for t in spec["pieces"] for n in _named(spec["replaces"].get(t["name"]) or [], names, f"{t['name']}, replaces")} | set(_named(spec.get("drop") or [], names, "drop"))
        for n in names:
            if n not in gone:
                place, shape = old.graph[n]
                scene.add_geometry(old.geometry[shape], node_name=n, geom_name=n, transform=place)
                stays.append(n)
    rows: dict[str, dict[str, Any]] = {}
    for label, some in bodies.items():
        who = owner[label]["name"]
        row = rows.setdefault(who, {"name": who, "count": owner[label]["count"], "stand_in": bool(owner[label]["stand_in"]), "nodes": [], "mm3": 0.0, "moment": np.zeros(3), "box": None})
        for body, solid, colour in some:
            node = label.replace("_stand-in", "") + ("" if len(some) == 1 else f".{body}")
            if node in stays:
                raise pm.PartError(f"{who}: the design's own model has a piece called {node} too; say so with replaces, or take another name")
            corners, faces = solid.tessellate(step_fit.TOLERANCE_MM, step_fit.ANGULAR)
            v = np.array([p.toTuple() for p in corners])
            mesh = trimesh.Trimesh(np.column_stack([v[:, 0], v[:, 2], -v[:, 1]]) / 1000, np.array(faces), process=True)
            mesh.visual = trimesh.visual.TextureVisuals(material=step_fit._material(step_fit._surface(body), colour or pm.LIGHT))
            scene.add_geometry(mesh, node_name=node, geom_name=node)
            box, volume = solid.BoundingBox(), solid.Volume()
            row["nodes"].append(node)
            row["mm3"] += volume
            row["moment"] += volume * np.array(solid.Center().toTuple())
            now = [box.xmin, box.ymin, box.zmin, box.xmax, box.ymax, box.zmax]
            row["box"] = now if row["box"] is None else [*map(min, row["box"][:3], now[:3]), *map(max, row["box"][3:], now[3:])]
    glb = out / "model.glb"
    scene.export(str(glb))
    made = []
    for t in spec["pieces"]:
        r = rows[machine_model._called(t["name"])]
        made.append({"name": t["name"], "count": r["count"], "stand_in": r["stand_in"], "nodes": r["nodes"], "cm3": round(r["mm3"] / 1000, 3), "centre": [round(float(v), 2) for v in r["moment"] / r["mm3"]], "box": [round(v, 2) for v in r["box"]], "size": _own_size(about[t["name"]], r["box"])})
    return glb, made, stays, side["problems"]


def _own_size(t: dict[str, Any], box: list[float]) -> list[float]:
    """How large one piece is by itself, before it is turned and put in its place."""
    if not t.get("made"):
        return [round(b - a, 2) for a, b in zip(box[:3], box[3:])]
    b = machine_model._made({**t, "round": 0}, str(t["name"])).BoundingBox()
    return [round(v, 2) for v in (b.xlen, b.ylen, b.zlen)]


# ------------------------------------------------------------------------------------------------- what is cut and printed

def _flat(t: dict[str, Any]) -> tuple[Any, float, bool, float]:
    """A piece out of a sheet, laid flat with its long side level: (its face, thickness, cut right through everywhere, area in mm2)."""
    cq = pm._cq()
    solid = machine_model._made({**t, "round": 0}, str(t["name"]))
    face = max((f for f in solid.Faces() if f.geomType() == "PLANE"), key=lambda f: f.Area())
    plane = cq.Plane(origin=face.Center(), normal=face.normalAt())
    solid, face = (s.transformShape(plane.fG) for s in (solid, face))
    b = solid.BoundingBox()
    if b.ylen > b.xlen + 0.01:
        turn = cq.Location(cq.Vector(0, 0, 0), cq.Vector(0, 0, 1), 90)
        solid, face = solid.moved(turn), face.moved(turn)
        b = solid.BoundingBox()
    face = face.moved(cq.Location(cq.Vector(-b.xmin, -b.ymin, -face.Center().z)))
    return face, b.zlen, abs(solid.Volume() - face.Area() * b.zlen) < 0.002 * solid.Volume(), face.Area()


def _write_dxf(path: Path, put: list[tuple[str, Any, float, float]], sheet: list[float] | None = None) -> None:
    """Outlines in millimetres on the layer CUT, names on NAME (not to be cut), the edge of the sheet on SHEET. Written as DXF R12: lines, arcs and
    circles only, the form every cutter's program reads."""
    rows: list[tuple[int, Any]] = [(0, "SECTION"), (2, "HEADER"), (9, "$ACADVER"), (1, "AC1009"), (9, "$INSUNITS"), (70, 4), (0, "ENDSEC"), (0, "SECTION"), (2, "TABLES"), (0, "TABLE"), (2, "LAYER"), (70, 3)]
    for layer, colour in (("CUT", 1), ("NAME", 5), ("SHEET", 8)):
        rows += [(0, "LAYER"), (2, layer), (70, 0), (62, colour), (6, "CONTINUOUS")]
    rows += [(0, "ENDTAB"), (0, "ENDSEC"), (0, "SECTION"), (2, "ENTITIES")]

    def line(layer: str, x1: float, y1: float, x2: float, y2: float) -> None:
        rows.extend([(0, "LINE"), (8, layer), (10, x1), (20, y1), (30, 0.0), (11, x2), (21, y2), (31, 0.0)])
    for name, face, x, y in put:
        for edge in face.Edges():
            kind = edge.geomType()
            if kind == "CIRCLE":
                c, r = edge.arcCenter(), edge.radius()
                if edge.IsClosed():
                    rows += [(0, "CIRCLE"), (8, "CUT"), (10, c.x + x), (20, c.y + y), (30, 0.0), (40, r)]
                    continue
                ends = [math.degrees(math.atan2(q.y - c.y, q.x - c.x)) % 360 for q in (edge.startPoint(), edge.endPoint())]
                half = edge.positionAt(0.5)
                if (math.degrees(math.atan2(half.y - c.y, half.x - c.x)) - ends[0]) % 360 > (ends[1] - ends[0]) % 360:  # DXF arcs run anticlockwise
                    ends.reverse()
                rows += [(0, "ARC"), (8, "CUT"), (10, c.x + x), (20, c.y + y), (30, 0.0), (40, r), (50, ends[0]), (51, ends[1])]
                continue
            points = [edge.startPoint(), edge.endPoint()] if kind == "LINE" else edge.positions([i / 32 for i in range(33)])
            for p, q in zip(points, points[1:]):
                line("CUT", p.x + x, p.y + y, q.x + x, q.y + y)
        b = face.BoundingBox()
        rows += [(0, "TEXT"), (8, "NAME"), (10, b.xmin + x + 2), (20, b.ymax + y + 1), (30, 0.0), (40, max(2.0, min(6.0, b.xlen / 12))), (1, name)]
    if sheet:
        w, h = sheet
        for q in ((0, 0, w, 0), (w, 0, w, h), (w, h, 0, h), (0, h, 0, 0)):
            line("SHEET", *q)
    rows += [(0, "ENDSEC"), (0, "EOF")]
    path.write_text("".join(f"{code}\n{f'{v:.4f}' if isinstance(v, float) else v}\n" for code, v in rows), encoding="ascii")


def _lay_out(rows: list[dict[str, Any]], sheet: list[float]) -> list[list[tuple[str, Any, float, float]]]:
    """Pieces on sheets, in rows, the deepest first. Not the tightest way; it shows how many sheets are enough."""
    todo = sorted((r for r in rows for _ in range(r["n"])), key=lambda r: (-r["size"][1], -r["size"][0], r["name"]))
    sheets: list[dict[str, Any]] = []
    for r in todo:
        w, d = r["size"][0] + GAP_ON_SHEET, r["size"][1] + GAP_ON_SHEET + 7  # 7: its name stands above it
        if w + GAP_ON_SHEET > sheet[0] or d + GAP_ON_SHEET > sheet[1]:
            raise pm.PartError(f"{r['name']} is {r['size'][0]:g} x {r['size'][1]:g} mm and does not go on a sheet of {sheet[0]:g} x {sheet[1]:g} mm")
        for s in sheets:
            shelf = next((q for q in s["rows"] if q["x"] + w <= sheet[0] and d <= q["d"]), None)
            if shelf is None and s["y"] + d <= sheet[1]:
                shelf = {"x": GAP_ON_SHEET, "y": s["y"], "d": d}
                s["rows"].append(shelf)
                s["y"] += d
            if shelf:
                break
        else:
            shelf = {"x": GAP_ON_SHEET, "y": GAP_ON_SHEET, "d": d}
            s = {"rows": [shelf], "y": GAP_ON_SHEET + d, "put": []}
            sheets.append(s)
        s["put"].append((r["name"], r["face"], shelf["x"], shelf["y"]))
        shelf["x"] += w
    return [s["put"] for s in sheets]


def _cut(spec: dict[str, Any], out: Path) -> tuple[list[dict[str, Any]], dict[str, Any], list[str]]:
    from cadquery import exporters

    rows, wrong = [], []
    (out / "cut").mkdir(parents=True, exist_ok=True)
    for t in spec["pieces"]:
        how = spec["cut"].get(t["name"])
        if not how:
            continue
        name, stuff = t["name"], how["of"]
        t = spec["real"].get(name) or t
        row: dict[str, Any] = {"name": name, "of": stuff, "by": how["by"], "n": 1 + len(t.get("copies") or [])}
        if how["by"] == "print":
            solid = machine_model._made(t, name)
            b = solid.BoundingBox()
            exporters.export(pm._cq().Workplane(obj=solid), str(out / "cut" / f"{name}.stl"), tolerance=0.05)
            exporters.export(pm._cq().Workplane(obj=solid), str(out / "cut" / f"{name}.step"))
            rows.append({**row, "size": [round(v, 2) for v in (b.xlen, b.ylen, b.zlen)], "file": f"{name}.stl", "m2": 0.0})
            continue
        if how.get("cut_to"):  # a stick, or a sheet bent round something: a size to cut it to, and no outline to give
            L, W, T = how["cut_to"]
            rows.append({**row, "size": [round(float(v), 1) for v in (L, W, T)], "file": None, "m2": round(L * W / 1e6, 4) if how.get("bent") else 0.0, "m": round(L / 1000, 3), "bent": bool(how.get("bent"))})
            continue
        face, thick, through, area = _flat(t)
        if how.get("t") and abs(thick - how["t"]) > 0.05:
            wrong.append(f"{name} is drawn {thick:g} mm thick, and {stuff} is {how['t']:g} mm")
        if not through:
            wrong.append(f"{name} is not cut right through everywhere (a sunk hole, a pocket or a slope): its cutting file shows only the outline of its largest face")
        b = face.BoundingBox()
        size = [round(b.xlen, 2), round(b.ylen, 2), round(thick, 2)]
        plain = abs(area - b.xlen * b.ylen) < 0.5
        file = None if plain else f"{name}.dxf"
        if file:
            _write_dxf(out / "cut" / file, [(name, face, 0, 0)])
        rows.append({**row, "size": size, "file": file, "m2": round(area / 1e6, 5), "holes": len(face.innerWires()), "face": face})
    stuffs: dict[str, Any] = {}
    for stuff in dict.fromkeys(r["of"] for r in rows):
        mine = [r for r in rows if r["of"] == stuff]
        got: dict[str, Any] = {"m2": round(sum(r["m2"] * r["n"] for r in mine), 4), "rect_m2": round(sum(r["size"][0] * r["size"][1] * r["n"] for r in mine) / 1e6, 4), "pieces": sum(r["n"] for r in mine), **({"m": round(sum(r["m"] * r["n"] for r in mine), 2)} if any(r.get("m") for r in mine) else {})}
        sheet = spec["sheets"].get(stuff)
        flat = [r for r in mine if r.get("face") is not None]
        if sheet and flat:
            laid = _lay_out(flat, sheet)
            got["sheets"], got["files"] = len(laid), []
            for i, put in enumerate(laid, 1):
                file = f"{stuff}_sheet{i}.dxf"
                _write_dxf(out / "cut" / file, put, sheet)
                got["files"].append(file)
        stuffs[stuff] = got
    for r in rows:
        r.pop("face", None)
    return rows, stuffs, wrong


# ------------------------------------------------------------------------------------------------- what touches what

def _solids(meshes: dict[str, Any]) -> tuple[dict[str, Any], list[str]]:
    import manifold3d as m3
    import numpy as np

    out, open_ = {}, []
    for n, mesh in meshes.items():
        s = m3.Manifold(m3.Mesh(vert_properties=np.asarray(mesh.vertices, dtype=np.float32), tri_verts=np.asarray(mesh.faces, dtype=np.uint32)))
        if s.status() == m3.Error.NoError and not s.is_empty():
            out[n] = s if s.volume() > 0 else m3.Manifold()
        else:
            open_.append(n)
    return out, open_


def _touching(solids: dict[str, Any], meshes: dict[str, Any], mine: set[str], may: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Pieces that stand in one another as drawn, where at least one is in the file."""
    import numpy as np

    names, out = sorted(solids), []
    low, high = np.array([meshes[n].bounds[0] for n in names]), np.array([meshes[n].bounds[1] for n in names])
    own = np.array([n in mine for n in names])
    allowed = [({n for n in names if _hit(n, m["a"])}, {n for n in names if _hit(n, m["b"])}) for m in may]
    for i, a in enumerate(names):
        meet = np.all(np.minimum(high[i], high[i + 1:]) - np.maximum(low[i], low[i + 1:]) > 0.01, axis=1) & (own[i] | own[i + 1:])
        for b in (names[i + 1 + j] for j in np.flatnonzero(meet)):
            if a.split(".")[0] == b.split(".")[0] or any(a in p and b in q or b in p and a in q for p, q in allowed):
                continue
            common = (solids[a] ^ solids[b])
            if common.volume() > OVERLAP_MM3:
                q = common.bounding_box()
                out.append({"a": a, "b": b, "mm3": round(common.volume(), 1), "deep": round(min(q[k + 3] - q[k] for k in range(3)), 2)})
    return sorted(out, key=lambda r: -r["mm3"])


def _turned(move: dict[str, Any], by: float) -> list[list[float]]:
    """The 3 x 4 matrix of a move at a place on its way."""
    import trimesh

    if move.get("slides"):
        k = by / math.dist((0, 0, 0), move["axis"])
        return trimesh.transformations.translation_matrix([v * k for v in move["axis"]])[:3]
    return trimesh.transformations.rotation_matrix(math.radians(by), move["axis"], move.get("through") or [0, 0, 0])[:3]


def _near(spec: dict[str, Any], solids: dict[str, Any], names: list[str]) -> list[dict[str, Any]]:
    """How near named pieces come to others, as drawn or over a move: the figure, where, and between which two."""
    import numpy as np

    moves, out = {m["name"]: m for m in spec["moves"]}, []
    for q in spec["near"]:
        a, b = (_named(q[k], names, f"near, {q['says']}") for k in ("between", "and"))
        a, b = ([n for n in some if n in solids] for some in (a, [n for n in b if n not in a]))
        places = [0.0]
        if q.get("move"):
            if q["move"] not in moves:
                raise pm.PartError(f"near, {q['says']}: there is no move called {q['move']}")
            m = moves[q["move"]]
            low, high = q.get("from", m["from"]), q.get("to", m["to"])
            places = [float(v) for v in np.linspace(low, high, 1 if low == high else int(q.get("steps") or 13))]
        best: tuple[float, Any, Any, float] = (SEARCH_MM, None, None, 0.0)
        for at in places:
            for x in a:
                moved = solids[x].transform(np.array(_turned(moves[q["move"]], at))) if q.get("move") else solids[x]
                p = moved.bounding_box()
                for y in b:
                    r = solids[y].bounding_box()
                    if math.sqrt(sum(max(p[k] - r[k + 3], r[k] - p[k + 3], 0.0) ** 2 for k in range(3))) >= best[0]:
                        continue
                    gap = moved.min_gap(solids[y], best[0])
                    if gap < best[0]:
                        best = (gap, x, y, at)
        out.append({**{k: q.get(k) for k in ("says", "least", "move", "name")}, "mm": round(best[0], 1), "a": best[1], "b": best[2], "at": round(best[3], 1), "more_than": best[1] is None})
    return out


# ------------------------------------------------------------------------------------------------- the outlines of the drawings

def _within(section: Any, window: Any) -> Any:
    return section if window is None else section ^ window


def _posed(spec: dict[str, Any], names: list[str], at: dict[str, float], who: str) -> dict[str, Any]:
    """For each piece that moves, how it gets from where it is drawn to a pose: {move: how far along it}. What a move carries goes with it."""
    import numpy as np

    moves, out = {m["name"]: m for m in spec["moves"]}, {}
    for k in at:
        if k not in moves:
            raise pm.PartError(f"{who}: there is no move called {k}")
    for m in moves.values():
        whole, step = np.eye(4), m
        while step:
            whole = np.vstack([_turned(step, at.get(step["name"], 0.0)), [0, 0, 0, 1]]) @ whole
            step = moves.get(step.get("on"))
        out.update({n: whole[:3] for n in names if _hit(n, m["parts"])})
    return out


def _out_of_reach(spec: dict[str, Any], meshes: dict[str, Any]) -> list[str]:
    """Standing pieces that nothing moving ever comes near: their boxes lie outside all that the moving ones sweep. They need not be looked at step by step."""
    import numpy as np

    low, high, moving = np.full(3, np.inf), np.full(3, -np.inf), set()
    for m in spec["moves"]:
        chain = [m] + [k for k in spec["moves"] if k["name"] == m.get("on")]
        spans = [np.linspace(k["from"], k["to"], 25) for k in chain]
        for at in ([{chain[0]["name"]: float(v)} for v in spans[0]] + ([{chain[0]["name"]: float(v), chain[1]["name"]: float(w)} for v in spans[0][::6] for w in spans[1]] if len(chain) > 1 else [])):
            for n, place in _posed(spec, list(meshes), at, "moves").items():
                corners = np.array([[x, y, z] for x in meshes[n].bounds[:, 0] for y in meshes[n].bounds[:, 1] for z in meshes[n].bounds[:, 2]]) @ place[:, :3].T + place[:, 3]
                low, high = np.minimum(low, corners.min(0)), np.maximum(high, corners.max(0))
                moving.add(n)
    return [n for n, mesh in meshes.items() if n not in moving and (np.any(mesh.bounds[0] > high + 5) or np.any(mesh.bounds[1] < low - 5))]


def _start_travel(spec: dict[str, Any], glb: Path, meshes: dict[str, Any], out: Path) -> tuple[Any, Any]:
    names = list(meshes)
    for m in spec["moves"]:
        _named(m["parts"], names, f"moves, {m['name']}")
    if spec.get("leave_out"):
        _named(spec["leave_out"], names, "leave_out")
    away = [re.sub(r"([*?[])", r"[\1]", n) for n in _out_of_reach(spec, meshes)]
    ask, answer = out / "travel.json", (out / "travel.out").open("w+")
    ask.write_text(json.dumps({"model": str(glb), "moves": spec["moves"], "steps": int(spec.get("steps") or 13), "leave_out": [*(spec.get("leave_out") or []), *away] or None}), encoding="utf-8")
    return subprocess.Popen([sys.executable, "-m", "hardware_splicer.assembly_travel", str(ask)], stdout=answer, stderr=subprocess.PIPE, text=True), answer


def _end_travel(looking: tuple[Any, Any]) -> dict[str, Any]:
    run, answer = looking
    _, wrong = run.communicate()
    with answer:
        answer.seek(0)
        said = answer.read()
    if run.returncode not in (0, 1) or not said.strip():
        raise pm.PartError(f"moves: {([q for q in wrong.strip().splitlines() if q.strip()] or ['the travel check gave no answer'])[-1]}")
    return json.loads(said)


def _views(spec: dict[str, Any], solids: dict[str, Any], meshes: dict[str, Any], paint: dict[str, list[float]]) -> list[dict[str, Any]]:
    import manifold3d as m3
    import numpy as np

    names, out = list(meshes), []
    for v in spec["views"]:
        if v["look"] not in LOOKS:
            raise pm.PartError(f"view {v['name']}: look is one of {', '.join(LOOKS)}")
        right, up = (np.array(q, dtype=float) for q in LOOKS[v["look"]])
        to = np.array([right, up, np.cross(right, up)])  # the third row runs towards the viewer
        shown = _named(v["show"], names, f"view {v['name']}") if v.get("show") else names
        away = set(_named(v["leave_out"], names, f"view {v['name']}, leave_out") if v.get("leave_out") else [])
        cut = None if v.get("cut_at") is None else float(v["cut_at"]) * float(to[2].sum())  # given along the axis itself, whichever way that runs
        posed = _posed(spec, names, v["at"], f"view {v['name']}") if v.get("at") else {}
        window = None
        if v.get("window"):
            u0, v0, u1, v1 = v["window"]
            window = m3.CrossSection([np.array([[u0, v0], [u1, v0], [u1, v1], [u0, v1]])])
        rows = []
        for n in shown:
            if n in away:
                continue
            place = posed.get(n, np.eye(4)[:3])
            here = np.column_stack([to @ place[:, :3], to @ place[:, 3]])
            points = meshes[n].vertices @ here[:, :3].T + here[:, 3]
            front, slice_ = float(points[:, 2].max()), []
            if cut is not None and points[:, 2].min() >= cut:
                continue
            solid = solids[n].transform(here) if n in solids else None
            if cut is not None and front > cut + 1e-6:
                front = cut
                if solid is not None:
                    slice_ = [p.round(2).tolist() for p in _within(solid.slice(cut - 0.005), window).simplify(0.02).to_polygons()]
                    solid = solid.trim_by_plane((0, 0, -1), -cut)
            if solid is not None and not solid.is_empty():
                outline = solid.project()
            else:  # an open surface has no inside: its triangles, laid on the paper
                tri = points[meshes[n].faces][:, :, :2]
                area = np.cross(tri[:, 1] - tri[:, 0], tri[:, 2] - tri[:, 0]) if tri.shape[2] == 3 else (tri[:, 1, 0] - tri[:, 0, 0]) * (tri[:, 2, 1] - tri[:, 0, 1]) - (tri[:, 1, 1] - tri[:, 0, 1]) * (tri[:, 2, 0] - tri[:, 0, 0])
                tri = [t if a > 0 else t[::-1] for t, a in zip(tri, area) if abs(a) > 1e-6]
                outline = m3.CrossSection(tri, m3.FillRule.NonZero)
            flat = [p.round(2).tolist() for p in _within(outline, window).simplify(0.02).to_polygons()]
            if flat:
                rows.append({"name": n, "front": round(front, 2), "cut": slice_, "outline": flat, "paint": paint[n]})
        out.append({"name": v["name"], "pieces": sorted(rows, key=lambda r: (r["front"], bool(r["cut"])))})
    return out


# ------------------------------------------------------------------------------------------------- all of it

def make(spec: dict[str, Any]) -> dict[str, Any]:
    """``spec``: figures only, as ``design_sizes`` writes it. Files go to ``out``; what was found comes back."""
    try:
        return _make(spec)
    except pm.PartError as exc:
        return {"problem": str(exc)}


def _make(spec: dict[str, Any]) -> dict[str, Any]:
    import trimesh

    out, took, began = Path(spec["out"]), {}, time.time()

    def lap(name: str) -> None:
        nonlocal began
        took[name], began = round(time.time() - began, 1), time.time()

    out.mkdir(parents=True, exist_ok=True)
    glb, pieces, stays, said = _model(spec, out)
    lap("model")
    meshes = assembly_travel._parts(glb)
    looking = _start_travel(spec, glb, meshes, out) if spec["moves"] else None  # the slowest look, beside the rest
    cut, stuffs, wrong = _cut(spec, out)
    lap("cutting files")
    mine = {n for p in pieces for n in p["nodes"]}
    solids, open_ = _solids(meshes)
    for key, lists in (("near", [q[k] for q in spec["near"] for k in ("between", "and")]), ("moves", [m["parts"] for m in spec["moves"]]), ("leave_out", [spec["leave_out"]] if spec.get("leave_out") else []), ("views", [v[k] for v in spec["views"] for k in ("show", "leave_out") if v.get(k)])):
        for patterns in lists:  # a name nobody has is said now, not after a minute's work
            _named(patterns, list(meshes), key)
    touching = _touching(solids, meshes, mine, spec["may_touch"])
    lap("touching")
    scene = trimesh.load(str(glb), force="scene")
    paint = {}
    for n in scene.graph.nodes_geometry:
        material = getattr(scene.geometry[scene.graph[n][1]].visual, "material", None)
        base = getattr(material, "baseColorFactor", None)
        paint[str(n)] = [round(float(c) / 255, 3) for c in base[:3]] if base is not None else [0.7, 0.7, 0.7]
    views = _views(spec, solids, meshes, {n: paint.get(n, [0.7, 0.7, 0.7]) for n in meshes})
    lap("drawings")
    near = _near(spec, solids, list(meshes))
    lap("clearances")
    travel = _end_travel(looking) if looking else None
    lap("waited for the travel check")
    return {"pieces": pieces, "stays": stays, "open": sorted(set(open_) & mine), "open_others": sorted(set(open_) - mine), "said": [s for s in said if not re.search(r"acts_on", s)], "cut": cut, "stuffs": stuffs, "wrong": wrong,
            "touching": touching, "near": near, "travel": travel, "views": views, "took": took}
