"""Inspect exported parts and the seated assembly against the requested dimensions."""
import json
from math import isclose, pi

import cadquery as cq
import trimesh

from build import BASE_H, PLATE_H, check_fit, cylinder
from pack import check_shoulders
from study_build import ROOT, mounting_holes


def require(condition, message):
    if not condition:
        raise ValueError(message)


def check_study():
    r = json.loads((ROOT / "requirements.json").read_text())
    out = ROOT / "exports"
    (dock,) = cq.importers.importStep(str(out / "dock.step")).solids().vals()
    (carrier,) = cq.importers.importStep(str(out / "carrier.step")).solids().vals()
    for name, solid in (("dock", dock), ("carrier", carrier)):
        mesh = trimesh.load_mesh(out / f"{name}.stl")
        require(solid.isValid() and mesh.is_volume and len(mesh.split()) == 1
                and isclose(mesh.volume, solid.Volume(), rel_tol=0.002), f"Invalid {name} export")
    solids = cq.importers.importStep(str(out / "assembly.step")).solids().vals()
    require(len(solids) == 3 and all(s.isValid() for s in solids), "Expected three valid assembly solids")
    dock_seated, carrier_seated, pcb = sorted(solids, key=lambda s: s.BoundingBox().zmin)
    for expected, observed in ((dock, dock_seated), (carrier.translate((0, 0, BASE_H)), carrier_seated)):
        require(expected.cut(observed).Volume() + observed.cut(expected).Volume() < 1e-5,
                "Assembly differs from delivered parts")
    holes = mounting_holes(r)
    box = pcb.BoundingBox()
    expected_area = r["board_width_mm"] * r["board_depth_mm"] - len(holes) * pi * (r["hole_diameter_mm"] / 2)**2
    require(all(isclose(v, w, abs_tol=1e-5) for v, w in (
        (box.xlen, r["board_width_mm"]), (box.ylen, r["board_depth_mm"]), (box.zlen, 1.6),
        (box.center.x, 0), (box.center.y, 0), (pcb.Volume(), expected_area * 1.6))),
        "PCB outline, thickness or hole area differs from requested geometry")
    clearance = round(box.zmin - BASE_H - PLATE_H, 5)
    for x, y, diameter in holes:
        require(pcb.intersect(cylinder(x, y, box.zmin, diameter, 1.6)).Volume() < 1e-5,
                "Mounting hole differs from the requested center or diameter")
    fit = check_fit(dock, carrier, holes, (box.xlen, box.ylen), r["underside_clearance_mm"])
    contact = check_shoulders(carrier_seated, pcb, holes)
    metrics = {"underside_clearance_mm": clearance, "support_contact_mm2": contact,
               "reversed_dock_intersection_mm3": fit["reversed_dock_intersection_mm3"],
               "seated_overlap_mm3": max(fit["seated_intersections_mm3"]),
               "carrier_volume_mm3": round(carrier.Volume(), 3)}
    constraints = [{"id": "underside_clearance", "label": "Board clearance above carrier",
                    "actual": clearance, "limit": r["underside_clearance_mm"], "unit": "mm",
                    "passed": isclose(clearance, r["underside_clearance_mm"], abs_tol=1e-5)}]
    return {"case_id": "rectangular-pcb-nest", "requirements": r, "metrics": metrics,
            "constraints": constraints, "requirements_met": all(c["passed"] for c in constraints)}


if __name__ == "__main__":
    report = check_study()
    path = ROOT / "reports/engineering.json"
    if path.exists() and report != json.loads(path.read_text()):
        raise ValueError("Saved engineering report differs from the exported geometry")
    path.parent.mkdir(exist_ok=True)
    path.write_text(json.dumps(report, indent=2) + "\n")
    (path.parent / "verification.json").write_text(json.dumps({"artifact_integrity": True}) + "\n")
