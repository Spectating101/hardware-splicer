"""The round holes in the solids of a STEP file: where each opens on the outside of its solid, how wide it is, and which way it goes.

    python step_holes.py assembly.step

Run by the CAD interpreter (cadquery). A hole is a round face that turns inwards; faces on one axis with one width are one hole (a hole is often drawn as two
halves, and goes through two walls). Only what is measured on the shape is given; what the hole is for nobody can see in it.
"""
from __future__ import annotations

import json
import math
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))


def holes_of(solid) -> list[dict]:
    """[{d, axis, at, from, to}] of one solid, in the file's millimetres."""
    from OCP.BRepAdaptor import BRepAdaptor_Surface
    from OCP.GeomAbs import GeomAbs_Cylinder
    from OCP.TopAbs import TopAbs_REVERSED

    found: dict[tuple, dict] = {}
    for face in solid.Faces():
        surface = BRepAdaptor_Surface(face.wrapped)
        if surface.GetType() != GeomAbs_Cylinder or face.wrapped.Orientation() != TopAbs_REVERSED:
            continue
        cylinder = surface.Cylinder()
        way, point = cylinder.Axis().Direction(), cylinder.Axis().Location()
        d = [way.X(), way.Y(), way.Z()]
        main = max(range(3), key=lambda i: abs(d[i]))
        if abs(abs(d[main]) - 1) > 1e-3:  # a slanting hole is measured by hand
            continue
        turn = abs(surface.LastUParameter() - surface.FirstUParameter())
        box = face.BoundingBox()
        ends = ((box.xmin, box.xmax), (box.ymin, box.ymax), (box.zmin, box.zmax))[main]
        at = [point.X(), point.Y(), point.Z()]
        key = (main, round(cylinder.Radius(), 2), *(round(at[i], 2) for i in range(3) if i != main))
        row = found.setdefault(key, {"d": round(2 * cylinder.Radius(), 3), "axis": "xyz"[main], "at": [None if i == main else round(at[i], 3) for i in range(3)], "from": ends[0], "to": ends[1], "turn": 0.0})
        row.update({"from": min(row["from"], ends[0]), "to": max(row["to"], ends[1]), "turn": row["turn"] + turn})
    return [{**{k: v for k, v in r.items() if k != "turn"}, "from": round(r["from"], 3), "to": round(r["to"], 3)} for r in found.values() if r["turn"] > 1.9 * math.pi]


def look(step: Path) -> dict:
    from step_fit import _solids

    out = []
    for name, solid in _solids(step):
        if solid is not None:
            b = solid.BoundingBox()
            out.append({"body": name, "box": [round(v, 3) for v in (b.xmin, b.ymin, b.zmin, b.xmax, b.ymax, b.zmax)], "holes": holes_of(solid)})
    return {"schema": "hardware_splicer.step_holes.v1", "bodies": out}


if __name__ == "__main__":
    print(json.dumps(look(Path(sys.argv[1]))))
