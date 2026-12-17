"""Get an outside STEP part ready for meshing and slicing: heal it, optionally fill holes too small to mesh, tessellate it.

Published part files often carry faces a mesher refuses (SO-101's moving jaw has a planar face whose boundary crosses
itself) and holes so small that meshing around them needs billions of solver entries (its 0.75-1 mm pin and pad holes).
OpenCascade's ShapeFix heals the first; its defeaturing algorithm removes the faces of small cylinders, filling the holes,
which is the usual simplification before an FEA (it drops their local stress raisers, and the result says so). Runs in
HS's CAD interpreter (CadQuery), as a separate process.
"""
from __future__ import annotations

import json
import subprocess
from pathlib import Path
from typing import Any

_SCRIPT = r"""
import json, sys
import cadquery as cq
from OCP.ShapeFix import ShapeFix_Shape
from OCP.ShapeUpgrade import ShapeUpgrade_UnifySameDomain
src, out_step, out_stl, below = sys.argv[1], sys.argv[2], sys.argv[3], float(sys.argv[4])
SLIVER_MM = 0.3
s = cq.importers.importStep(src).val()
before = {"faces": len(s.Faces()), "volume_cm3": round(s.Volume() / 1000, 4), "valid": s.isValid()}
fix = ShapeFix_Shape(s.wrapped); fix.Perform()
u = ShapeUpgrade_UnifySameDomain(fix.Shape(), True, True, True); u.Build()
t = cq.Shape.cast(u.Shape())
filled = 0
if below > 0:
    from OCP.BRepAlgoAPI import BRepAlgoAPI_Defeaturing
    from OCP.TopTools import TopTools_ListOfShape
    from OCP.BRepAdaptor import BRepAdaptor_Surface
    from OCP.GeomAbs import GeomAbs_Cylinder

    def radius(face):
        a = BRepAdaptor_Surface(face.wrapped)  # also reads a cylinder healing left trimmed
        return a.Cylinder().Radius() if a.GetType() == GeomAbs_Cylinder else None

    small = [f for f in t.Faces() if (r := radius(f)) is not None and r <= below + 1e-6]
    if small:
        lst = TopTools_ListOfShape()
        for f in small:
            lst.Append(f.wrapped)
        d = BRepAlgoAPI_Defeaturing(); d.SetShape(t.wrapped); d.AddFacesToRemove(lst); d.Build()
        if d.IsDone():
            t, filled = cq.Shape.cast(d.Shape()), len(small)
# A face narrower than SLIVER_MM (a 0.1 mm ledge where two boxes nearly line up) forces elements that small around it,
# so the mesh, and the solver's memory, grow without anything physical to show for it. Width = 2 * area / perimeter
# (exact for a long thin strip). Reported, not removed: the part's author decides which face was meant.
slivers = []
for f in t.Faces():
    perimeter = sum(e.Length() for e in f.Edges())
    width = 2 * f.Area() / perimeter if perimeter > 0 else 0.0
    if 0 < width < SLIVER_MM:
        b = f.BoundingBox()
        slivers.append({"width_mm": round(width, 3), "near_mm": [[round(b.xmin, 2), round(b.ymin, 2), round(b.zmin, 2)],
                                                                 [round(b.xmax, 2), round(b.ymax, 2), round(b.zmax, 2)]]})
after = {"faces": len(t.Faces()), "volume_cm3": round(t.Volume() / 1000, 4), "valid": t.isValid(), "solids": len(t.Solids()),
         "small_cylinder_faces_removed": filled, "slivers": slivers}
cq.exporters.export(cq.Workplane().add(t), out_step)
cq.exporters.export(t, out_stl, tolerance=0.02, angularTolerance=0.1)
print(json.dumps({"before": before, "after": after}))
"""


def prepare_step(step: Path | str, out_dir: Path | str, *, fill_holes_below_mm: float = 0.0,
                 timeout_s: int = 600) -> dict[str, Any]:
    """Heal ``step`` (and fill holes of radius <= ``fill_holes_below_mm``); write a STEP and an STL in ``out_dir``.

    Returns {step, stl, before, after}: face counts and volumes, so a change in volume from filled holes shows, and
    ``after['slivers']``: faces under 0.3 mm wide, which make a fine mesh run out of solver memory."""
    from .integrations.mesh2cad import cad_python

    py = cad_python()
    if py is None:
        raise ValueError("preparing a STEP part needs HS's CAD interpreter (HARDWARE_SPLICER_CAD_PYTHON)")
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    stem = Path(step).stem
    out_step, out_stl = out_dir / f"{stem}_prepared.step", out_dir / f"{stem}_prepared.stl"
    proc = subprocess.run([str(py), "-c", _SCRIPT, str(step), str(out_step), str(out_stl), str(float(fill_holes_below_mm))],
                          capture_output=True, text=True, timeout=timeout_s, stdin=subprocess.DEVNULL)
    if proc.returncode != 0 or not out_step.is_file():
        tail = (proc.stderr or proc.stdout or "").strip().splitlines()[-2:]
        raise ValueError(f"could not prepare {Path(step).name}: {' '.join(tail) or proc.returncode}")
    report = json.loads(proc.stdout.strip().splitlines()[-1])
    if not report["after"]["valid"] or report["after"]["solids"] != 1:
        raise ValueError(f"{Path(step).name} is not one valid solid after healing: {report['after']}")
    return {"step": out_step, "stl": out_stl, **report}
