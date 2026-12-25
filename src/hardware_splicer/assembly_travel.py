"""Turn or slide named parts of an assembly through their travel: does anything run into anything on the way?

``step_fit`` measures an assembly as it is drawn, and ``motion_sweep`` moves a mechanism that comes as a URDF. A design usually
has neither: a STEP or GLB with named parts, and someone who knows which of them turn about which axis. This writes the URDF
from that and hands it to ``motion_sweep``, whose measuring it is. Runs in the native CAD interpreter:

    python -m hardware_splicer.assembly_travel SPEC.json

``moves`` name what turns or slides, in millimetres and degrees, z up (a GLB is stood up and scaled from metres):

    {"name": "tilt", "parts": ["mirror*"], "axis": [1, 0, 0], "through": [0, 0, 2135], "from": -31, "to": 17, "on": "turn"}

``on`` is the move that carries this one. ``"slides": true`` makes ``from`` and ``to`` millimetres along the axis. Zero is where the
model is drawn. Each move is run alone, the others as drawn, and any two named in ``pairs`` together.

A bearing or a pin overlaps what it turns in, and touches it at every angle: between parts that a move joins only what is added to
the overlap as drawn counts. So look at the drawn position with ``step_fit`` first. Cables, belts and hoses are not judged.
"""
from __future__ import annotations

import argparse
import fnmatch
import json
import math
import re
import sys
import tempfile
from pathlib import Path
from typing import Any

from . import motion_sweep

SCHEMA = "hardware_splicer.assembly_travel.v1"


def _parts(model: Path) -> dict[str, Any]:
    """Every part by name, as a mesh in millimetres with z up."""
    import numpy as np
    import trimesh

    out: dict[str, Any] = {}

    def add(name: str, mesh: Any) -> None:
        mesh.merge_vertices(merge_tex=True, merge_norm=True)
        n = 2
        base = name
        while name in out:
            name, n = f"{base}~{n}", n + 1
        out[name] = mesh

    if model.suffix.lower() == ".glb":
        scene = trimesh.load(model, force="scene")
        stand = np.array([[1000, 0, 0, 0], [0, 0, -1000, 0], [0, 1000, 0, 0], [0, 0, 0, 1.0]])
        for node in scene.graph.nodes_geometry:
            place, geometry = scene.graph[node]
            mesh = scene.geometry[geometry].copy()
            if hasattr(mesh, "faces"):
                mesh.apply_transform(stand @ place)
                add(str(node), mesh)
    else:
        from . import step_fit
        for name, solid in step_fit._solids(model):
            vertices, triangles = solid.tessellate(step_fit.TOLERANCE_MM, step_fit.ANGULAR)
            add(name, trimesh.Trimesh(np.array([v.toTuple() for v in vertices]), np.array(triangles), process=True))
    if not out:
        raise ValueError(f"{model.name} holds no part with a shape")
    return out


def _named(patterns: list[str], names: list[str]) -> list[str]:
    """Parts a pattern names, by their full path in the assembly or by its last piece."""
    found = [n for n in names if any(fnmatch.fnmatchcase(n, p) or fnmatch.fnmatchcase(n.split("/")[-1], p) for p in patterns)]
    for p in patterns:
        if not any(fnmatch.fnmatchcase(n, p) or fnmatch.fnmatchcase(n.split("/")[-1], p) for n in names):
            raise ValueError(f"no part is called '{p}'; there are {', '.join(names[:12])}{' ...' if len(names) > 12 else ''}")
    return found


def check(model: str, moves: list[dict[str, Any]], steps: int = 19, pairs: list[list[str]] | None = None, leave_out: list[str] | None = None) -> dict[str, Any]:
    path = Path(model)
    parts = _parts(path)
    names = list(parts)
    skipped = _named(leave_out, names) if leave_out else []
    by_name = {}
    for m in moves:
        if not re.fullmatch(r"[A-Za-z][\w-]*", str(m.get("name", ""))) or m["name"] in by_name or m["name"] == "stands":
            raise ValueError("each move needs a name of its own: letters, digits, _ and -")
        lo, hi = float(m["from"]), float(m["to"])
        if not lo <= 0 <= hi or lo == hi:
            raise ValueError(f"move '{m['name']}': from and to are measured from the position as drawn, so 0 lies between them")
        if math.dist((0, 0, 0), [float(v) for v in m["axis"]]) < 1e-9:
            raise ValueError(f"move '{m['name']}': the axis has no direction")
        by_name[m["name"]] = m
    if not by_name:
        raise ValueError("moves: name at least one")
    for m in by_name.values():
        seen, at = {m["name"]}, m.get("on")
        while at is not None:
            if at not in by_name or at in seen:
                raise ValueError(f"move '{m['name']}' is carried by '{at}', which " + ("carries itself" if at in seen else "is no move here"))
            seen.add(at)
            at = by_name[at].get("on")
    home: dict[str, str] = {}
    for m in by_name.values():
        for n in _named(m["parts"], names):
            if n in home:
                raise ValueError(f"'{n}' belongs to both '{home[n]}' and '{m['name']}'")
            home[n] = m["name"]
    with tempfile.TemporaryDirectory(prefix="hs-travel-") as tmp:
        folder, links, joints, shown = Path(tmp), {"stands": ""}, "", {}
        links.update({n: "" for n in by_name})
        origin = {"stands": (0.0, 0.0, 0.0), **{n: tuple(float(v) for v in m.get("through", (0, 0, 0))) for n, m in by_name.items()}}
        open_ = []
        for i, (n, mesh) in enumerate(parts.items()):
            if n in skipped:
                continue
            link = home.get(n, "stands")
            if not mesh.is_watertight:
                open_.append(n)
            mesh.apply_translation([-v for v in origin[link]])
            mesh.apply_scale(0.001)
            mesh.export(folder / f"p{i}.stl")
            shown[f"{link}/p{i}"] = n
            links[link] += f'<collision><geometry><mesh filename="p{i}.stl"/></geometry></collision>'
        for n, m in by_name.items():
            parent, slides = m.get("on") or "stands", bool(m.get("slides"))
            size = math.dist((0, 0, 0), [float(v) for v in m["axis"]])
            unit = 0.001 if slides else math.pi / 180
            joints += (f'<joint name="{n}" type="{"prismatic" if slides else "revolute"}"><parent link="{parent}"/><child link="{n}"/>'
                       f'<origin xyz="{" ".join(f"{(a - b) / 1000:.9g}" for a, b in zip(origin[n], origin[parent]))}" rpy="0 0 0"/>'
                       f'<axis xyz="{" ".join(f"{float(v) / size:.9g}" for v in m["axis"])}"/><limit lower="{float(m["from"]) * unit:.9g}" upper="{float(m["to"]) * unit:.9g}"/></joint>')
        (folder / "travel.urdf").write_text('<robot name="travel">' + "".join(f'<link name="{k}">{v}</link>' for k, v in links.items()) + joints + "</robot>", encoding="utf-8")
        raw = motion_sweep.sweep(folder / "travel.urdf", steps=int(steps), pairs=[tuple(p) for p in pairs or []])

    def part(mesh: str) -> str:
        return shown.get(re.sub(r"#\d+$", "", mesh), mesh)

    def said(pair: str | None) -> str | None:
        return None if pair is None else " and ".join(part(x) for x in pair.split(" / "))

    problems, rows = [], []
    for s in raw["sweeps"]:
        units = [1000 if by_name[j].get("slides") else 180 / math.pi for j in s["joints"]]
        marks = ["mm" if by_name[j].get("slides") else "degrees" for j in s["joints"]]
        put = lambda at: None if at is None else [round(v * u, 2) for v, u in zip(at, units)]
        worst = s["worst_clash"]
        row = {"moves": s["joints"], "unit": marks, "positions": s["steps"], "clash_positions": s["clash_steps"], "touching": [said(p) for p in s["clashing_pairs"]],
               "clear": [round(v * units[0], 2) for v in s["clear_range"]] if s.get("clear_range") else None,
               "worst": {"at": put(worst["at"]), "parts": [part(worst["a"]), part(worst["b"])], "overlap_mm3": worst["over_start_mm3"]} if worst else None,
               "nearest_mm": s["min_clearance_mm"], "nearest": said(s["min_clearance_pair"]), "nearest_at": put(s["min_clearance_at"])}
        rows.append(row)
        if s["clash_steps"]:
            free = f"; clear from {row['clear'][0]:g} to {row['clear'][1]:g} {marks[0]}" if row["clear"] else ""
            problems.append(f"{' with '.join(s['joints'])}: {', '.join(row['touching'][:4])}{' and more' if len(row['touching']) > 4 else ''} run into each other{free}")
    warnings = [f"{n}: its surface is not closed, so an overlap with it cannot be measured" for n in open_ if home.get(n)] + ([f"{len([n for n in open_ if not home.get(n)])} standing parts are not closed solids; overlaps with them are not measured"]
                                                                                                                      if any(not home.get(n) for n in open_) else [])
    return {"schema": SCHEMA, "ok": not problems and not warnings and not skipped, "parts": len(shown), "moving": {n: sum(1 for v in home.values() if v == n) for n in by_name}, "left_out": skipped, "travel": rows, "problems": problems, "warnings": warnings,
            "claim_boundary": "The drawn shapes at the positions sampled. Cables, belts and hoses, play in the bearings and what lies between two samples are not in it."}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("spec", type=Path)
    path = ap.parse_args(argv).spec
    spec = json.loads(path.read_text(encoding="utf-8"))
    spec["model"] = str((path.parent / spec["model"]).resolve())
    res = check(**spec)
    print(json.dumps(res, indent=2))
    return 0 if res["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
