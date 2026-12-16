"""Bounded digital fit of a donor and a declared axial mating gauge.

No automatic alignment, scale, material removal, physical identity or assembly
approval. Interface coordinates are millimetres in the donor file's own frame.
See docs/SALVAGE_FIT.md for the contract and limits.
"""
from __future__ import annotations

import hashlib
import json
import math
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
from urllib.request import urlopen

from .integrations import mesh2cad

DATA = Path(__file__).with_name("data") / "donor_geometry.json"
VOLUME_TOL_MM3 = 0.05
MESH_TOL_MM = 0.05
CLAIM = "Digital axial gauge only; donor instance, full assembly, loads and physical fit unverified."


def _hold(reason, **evidence):
    return {"status": "hold", "reason": reason, "claim_boundary": CLAIM, **evidence}


def _sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def _vector(value):
    if not isinstance(value, (list, tuple)) or len(value) != 3:
        raise ValueError("expected 3-vector")
    result = tuple(float(x) for x in value)
    if not all(math.isfinite(x) for x in result):
        raise ValueError("non-finite vector")
    return result


def _unit(value):
    v = _vector(value)
    n = math.sqrt(sum(x*x for x in v))
    if n < 1e-9:
        raise ValueError("zero direction")
    return tuple(x/n for x in v)


def _spec(interface):
    kind = interface["kind"]
    if kind not in {"hole", "pin", "shaft", "slot"}:
        raise ValueError("unsupported interface kind")
    s = {"kind": kind, "origin_mm": _vector(interface["origin_mm"]),
         "axis": _unit(interface["axis"]), "insertion_direction": _unit(interface["insertion_direction"])}
    for key in ("diameter_mm", "length_mm", "required_clearance_mm", "insertion_travel_mm"):
        s[key] = float(interface[key])
        if not math.isfinite(s[key]) or s[key] <= 0:
            raise ValueError(f"{key} must be positive and finite")
    if abs(abs(sum(a*b for a,b in zip(s["axis"], s["insertion_direction"]))) - 1) > 1e-8:
        raise ValueError("insertion must be parallel to the declared axis")
    if s["insertion_travel_mm"] < s["length_mm"]:
        raise ValueError("insertion travel must cover engagement length")
    if s["kind"] in {"pin", "shaft"} and s["required_clearance_mm"] >= s["diameter_mm"]/2:
        raise ValueError("clearance consumes the mating bore")
    if kind == "slot":
        s["slot_wall_axis"] = _unit(interface["slot_wall_axis"])
        if abs(sum(a*b for a,b in zip(s["axis"], s["slot_wall_axis"]))) > 1e-8:
            raise ValueError("slot wall axis must be perpendicular to insertion axis")
    return s


def check_fit(donor_geometry, interface, *, timeout_s=120):
    """Public API. STEP or STL in a declared common mm frame; fail closed."""
    try:
        path = Path(donor_geometry).resolve(strict=True)
        spec = _spec(interface)
        if interface.get("frame") != "donor_native_mm":
            return _hold("explicit donor_native_mm frame required")
        cad = mesh2cad.cad_python()
        if cad is None:
            return _hold("CAD interpreter unavailable")
        with tempfile.TemporaryDirectory(prefix="hs-salvage-fit-") as tmp:
            step = path
            if path.suffix.lower() == ".stl":
                step = Path(tmp) / "reconstruction.step"
                conversion = mesh2cad.convert(path, step, timeout_s=timeout_s)
                if conversion["exit_code"] != 0 or not step.is_file():
                    return _hold("mesh2cad conversion failed", conversion=conversion)
            elif path.suffix.lower() not in {".step", ".stp"}:
                return _hold("unsupported geometry format; STEP or STL required")
            cmd = [str(cad), "-m", "hardware_splicer.salvage_fit", "--native", str(path), str(step), json.dumps(spec)]
            env = {**os.environ, "PYTHONPATH": str(Path(__file__).resolve().parents[1]),
                   "OPENBLAS_NUM_THREADS": "1", "OMP_NUM_THREADS": "1", "PYTHONDONTWRITEBYTECODE": "1"}
            run = subprocess.run(cmd, env=env, capture_output=True, text=True, timeout=timeout_s, check=False)
            if run.returncode:
                return _hold("native fit execution failed", diagnostic=run.stderr[-500:])
            result = json.loads(run.stdout.splitlines()[-1])
            return {**result, "source_sha256": _sha(path), "claim_boundary": CLAIM}
    except (OSError, ValueError, TypeError, KeyError, subprocess.SubprocessError, RuntimeError) as exc:
        return _hold(f"fit evidence unavailable: {type(exc).__name__}: {exc}")


def _classify(rows, support, registration_ok):
    if not registration_ok or any(r["mesh_mm3"] is None or abs(r["cad_mm3"]-r["mesh_mm3"]) > VOLUME_TOL_MM3
                                  or (r["cad_mm3"] > VOLUME_TOL_MM3) != (r["mesh_mm3"] > VOLUME_TOL_MM3) for r in rows):
        return "hold", "registration or CAD/mesh overlap disagreement"
    if any(r["cad_mm3"] > VOLUME_TOL_MM3 for r in rows):
        return "fail", "seated or swept clearance envelope intersects donor"
    if not support:
        return "hold", "declared mating feature not supported by material probes"
    return "pass", "seated and continuous axial clearance envelopes clear in both kernels"


def _native(source, step, spec):
    import cadquery as cq
    import numpy as np
    import trimesh
    import manifold3d
    from . import step_fit, scene_fit

    def mesh_of(shape):
        v, f = shape.tessellate(MESH_TOL_MM, step_fit.ANGULAR)
        m = trimesh.Trimesh(vertices=[p.toTuple() for p in v], faces=f, process=True)
        m.merge_vertices(digits_vertex=5)
        m.update_faces(m.nondegenerate_faces())
        m.remove_unreferenced_vertices()
        return m

    def valid(m):
        if not m.is_volume:
            return False
        native = manifold3d.Manifold(manifold3d.Mesh(vert_properties=np.asarray(m.vertices, dtype=np.float32),
                                                    tri_verts=np.asarray(m.faces, dtype=np.uint32)))
        return native.status() == manifold3d.Error.NoError

    solids = [solid for _, solid in step_fit._solids(Path(step)) if solid is not None]
    if len(solids) != 1 or not solids[0].isValid():
        return _hold("one valid donor solid required")
    donor = solids[0]
    cadmesh = mesh_of(donor)
    mesh = trimesh.load(str(source), force="mesh") if Path(source).suffix.lower() == ".stl" else cadmesh
    if not valid(mesh) or not valid(cadmesh):
        return _hold("donor or tessellation is not a closed valid manifold")
    bb = donor.BoundingBox()
    bounds = np.array([[bb.xmin, bb.ymin, bb.zmin], [bb.xmax, bb.ymax, bb.zmax]])
    bbox_error = float(np.max(np.abs(mesh.bounds - bounds)))
    volume_error = abs(float(mesh.volume)-donor.Volume()) / donor.Volume()
    # Identity only: no implicit best-fit rotation or translation. For STL, compare
    # original and reconstructed surfaces in both directions, without moving either.
    surface_error = 0.0
    if Path(source).suffix.lower() == ".stl":
        def directed(a, b):
            pts = scene_fit._surface_points(a, 0.5)
            # bounded batches of exact point-to-triangle queries (no rtree dependency)
            return max(float(trimesh.proximity.closest_point_naive(b, pts[i:i+8])[1].max())
                       for i in range(0, len(pts), 8))
        surface_error = max(directed(mesh, cadmesh), directed(cadmesh, mesh))
    registration = {"transform": "identity", "bbox_max_error_mm": bbox_error,
                    "relative_volume_error": volume_error, "sampled_surface_max_error_mm": surface_error,
                    "bbox_tolerance_mm": 0.1, "relative_volume_tolerance": 0.01, "surface_tolerance_mm": 0.1}
    registration_ok = bbox_error <= 0.1 and volume_error <= 0.01 and surface_error <= 0.1
    o, a, direction = map(np.array, (spec["origin_mm"], spec["axis"], spec["insertion_direction"]))
    length, travel = spec["length_mm"], spec["insertion_travel_mm"]
    radius, clearance = spec["diameter_mm"]/2, spec["required_clearance_mm"]
    female = spec["kind"] in {"hole", "slot"}
    v = lambda p: cq.Vector(*map(float,p))
    def cylinder(r, start, span):
        return cq.Solid.makeCylinder(r, span, v(start), v(a))
    # For a moving cylindrical gauge, its exact swept solid is one longer cylinder.
    # For a donor shaft moving into a fixed bore, move the bore's annular obstacle
    # in the opposite direction in the donor frame. Bound the outside by donor size.
    shift = (-1 if female else 1)*float(np.dot(direction,a))*travel
    swept_start = o + min(0, shift)*a
    outer = max(float(np.linalg.norm(p-o)) for p in mesh.bounding_box.vertices) + travel + 1
    def gauge(r, start, span):
        if female:
            return cylinder(r, start, span)
        return cylinder(outer, start, span).cut(cylinder(r, start, span))
    def compare(name, shape):
        gm = mesh_of(shape)
        if not valid(gm):
            return {"check": name, "cad_mm3": float(donor.intersect(shape).Volume()), "mesh_mm3": None}
        return {"check": name, "cad_mm3": float(donor.intersect(shape).Volume()),
                "mesh_mm3": scene_fit._overlap_volume(mesh, gm)}
    # A guard of one mesh tessellation tolerance avoids claiming a sub-resolution margin.
    guarded = radius + (clearance + MESH_TOL_MM)*(1 if female else -1)
    if guarded <= 0:
        return _hold("clearance below resolvable bore radius", registration=registration)
    rows = [compare("seated", gauge(radius, o, length)),
            compare("seated_clearance", gauge(guarded, o, length)),
            compare("insertion_sweep", gauge(guarded, swept_start, length+travel))]
    # Reject vacuous free-space checks. These probes establish only local mating
    # material, not that the donor is a certified hole/shaft or full-length bearing.
    basis = np.eye(3)[int(np.argmin(np.abs(a)))]
    u = np.cross(a,basis); u /= np.linalg.norm(u)
    w = np.cross(a,u)
    if spec["kind"] == "slot":
        wall = np.array(spec["slot_wall_axis"])
        radial = [wall, -wall]
    else:
        radial = [math.cos(t)*u+math.sin(t)*w for t in np.arange(8)*math.pi/4]
    hits = []
    for z in (0.1, 0.5, 0.9):
        center = o+z*length*a
        if female:
            # Require surrounding material at a bounded distance outside the clearance envelope.
            hits.extend(any(donor.isInside(v(center+d*r)) for r in np.linspace(guarded+0.05, guarded+max(1.0,radius), 12)) for d in radial)
        else:
            hits.append(donor.isInside(v(center)))
    support = all(hits)
    status, reason = _classify(rows, support, registration_ok)
    # CAD distance is exact for the nominal seated solid. Mesh sampled distance is
    # an upper estimate, not a certified bound; the guarded overlap is the gate.
    seated = gauge(radius, o, length)
    gap = float(donor.distance(seated))
    status = "hold" if status == "pass" and gap < clearance else status
    if status == "hold" and reason.startswith("seated"):
        reason = "CAD seated distance below required clearance"
    return {"status": status, "reason": reason, "registration": registration,
            "seated_clearance_mm": gap, "required_clearance_mm": clearance,
            "insertion_travel_mm": travel, "swept_length_mm": length+travel,
            "overlap_tolerance_mm3": VOLUME_TOL_MM3, "mesh_tolerance_mm": MESH_TOL_MM,
            "material_probes": {"hits": sum(hits), "total": len(hits)}, "checks": rows}


if __name__ == "__main__":
    if len(sys.argv) != 5 or sys.argv[1] != "--native":
        raise SystemExit("use check_fit()")
    print(json.dumps(_native(sys.argv[2], sys.argv[3], json.loads(sys.argv[4]))))
