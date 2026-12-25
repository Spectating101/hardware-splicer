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
import time
from urllib.error import HTTPError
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


# The directory hardware_splicer is imported from (src/ in a checkout, site-packages when installed), handed to the
# CAD interpreter so it runs this same code; it is not a checkout lookup.
_PACKAGE_DIR = Path(__file__).resolve().parent
_IMPORT_ROOT = _PACKAGE_DIR.parent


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


def check_fits(donor_geometry, interfaces, *, timeout_s=120):
    """Evaluate multiple axial gauges against one donor geometry in a single CAD subprocess."""
    items = list(interfaces)
    if not items:
        return []
    try:
        path = Path(donor_geometry).resolve(strict=True)
    except (OSError, ValueError, TypeError, RuntimeError) as exc:
        return [_hold(f"fit evidence unavailable: {type(exc).__name__}: {exc}") for _ in items]
    validated: list[tuple[int, dict]] = []
    results: list[dict | None] = [None] * len(items)
    for idx, interface in enumerate(items):
        try:
            spec = _spec(interface)
            if interface.get("frame") != "donor_native_mm":
                results[idx] = _hold("explicit donor_native_mm frame required")
            else:
                validated.append((idx, spec))
        except (OSError, ValueError, TypeError, KeyError, RuntimeError) as exc:
            results[idx] = _hold(f"fit evidence unavailable: {type(exc).__name__}: {exc}")
    if not validated:
        return results
    try:
        cad = mesh2cad.cad_python()
        if cad is None:
            for idx, _ in validated:
                results[idx] = _hold("CAD interpreter unavailable")
            return results
        with tempfile.TemporaryDirectory(prefix="hs-salvage-fit-") as tmp:
            step = path
            if path.suffix.lower() == ".stl":
                step = Path(tmp) / "reconstruction.step"
                conversion = mesh2cad.convert(path, step, timeout_s=timeout_s)
                if conversion["exit_code"] != 0 or not step.is_file():
                    for idx, _ in validated:
                        results[idx] = _hold("mesh2cad conversion failed", conversion=conversion)
                    return results
            elif path.suffix.lower() not in {".step", ".stp"}:
                for idx, _ in validated:
                    results[idx] = _hold("unsupported geometry format; STEP or STL required")
                return results
            specs = [spec for _, spec in validated]
            cmd = [str(cad), "-m", "hardware_splicer.salvage_fit", "--native-batch", str(path), str(step), json.dumps(specs)]
            env = {**os.environ, "PYTHONPATH": str(_IMPORT_ROOT),
                   "OPENBLAS_NUM_THREADS": "1", "OMP_NUM_THREADS": "1", "PYTHONDONTWRITEBYTECODE": "1"}
            # timeout_s is one gauge's budget, as it was when each gauge had its own process.
            run = subprocess.run(cmd, env=env, capture_output=True, text=True,
                                 timeout=timeout_s * len(specs), check=False)
            if run.returncode:
                for idx, _ in validated:
                    results[idx] = _hold("native fit execution failed", diagnostic=run.stderr[-500:])
                return results
            batch_results = json.loads(run.stdout.splitlines()[-1])
            if not isinstance(batch_results, list) or len(batch_results) != len(validated):
                for idx, _ in validated:
                    results[idx] = _hold("native fit batch result length mismatch")
                return results
            digest = _sha(path)
            for (idx, _), result in zip(validated, batch_results):
                results[idx] = {**result, "source_sha256": digest, "claim_boundary": CLAIM}
        return results
    except (OSError, ValueError, TypeError, KeyError, subprocess.SubprocessError, RuntimeError) as exc:
        err = _hold(f"fit evidence unavailable: {type(exc).__name__}: {exc}")
        for idx, _ in validated:
            if results[idx] is None:
                results[idx] = err
        return results


def check_fit(donor_geometry, interface, *, timeout_s=120):
    """Public API. STEP or STL in a declared common mm frame; fail closed."""
    return check_fits(donor_geometry, [interface], timeout_s=timeout_s)[0]


_DEFAULT_CHECK_FIT = check_fit


def _classify(rows, support, registration_ok):
    if not rows or not registration_ok or any(r["mesh_mm3"] is None or not math.isfinite(r["mesh_mm3"])
                                  or not math.isfinite(r["cad_mm3"]) or min(r["cad_mm3"], r["mesh_mm3"]) < 0
                                  or abs(r["cad_mm3"]-r["mesh_mm3"]) > VOLUME_TOL_MM3
                                  or (r["cad_mm3"] > VOLUME_TOL_MM3) != (r["mesh_mm3"] > VOLUME_TOL_MM3) for r in rows):
        return "hold", "registration or CAD/mesh overlap disagreement"
    if any(r["cad_mm3"] > VOLUME_TOL_MM3 for r in rows):
        return "fail", "seated or swept clearance envelope intersects donor"
    if any(r["cad_mm3"] > 1e-5 or r["mesh_mm3"] > 1e-5 for r in rows):
        return "hold", "positive overlap below interference decision threshold"
    if not support:
        return "hold", "declared mating feature not supported by material probes"
    return "pass", "seated and continuous axial clearance envelopes clear in both kernels"


def _native(source, step, spec):
    return _native_batch(source, step, [spec])[0]


def _native_batch(source, step, specs):
    import cadquery as cq
    import numpy as np
    import trimesh
    import manifold3d
    from . import step_fit, scene_fit

    def mesh_of(shape, linear=MESH_TOL_MM, angular=step_fit.ANGULAR):
        v, f = shape.tessellate(linear, angular)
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

    try:
        imported = list(step_fit._solids(Path(step)))
    except ValueError as exc:
        if "does not contain an assembly" not in str(exc):
            raise
        imported = [("single STEP", solid) for solid in cq.importers.importStep(str(step)).solids().vals()]
    if any(solid is None for _, solid in imported):
        return [_hold("STEP contains an unsupported non-solid body") for _ in specs]
    solids = [solid for _, solid in imported]
    if len(solids) != 1 or not solids[0].isValid():
        return [_hold("one valid donor solid required") for _ in specs]
    donor = solids[0]
    cadmesh = mesh_of(donor)
    base_mesh = trimesh.load(str(source), force="mesh") if Path(source).suffix.lower() == ".stl" else cadmesh
    if not valid(base_mesh) or not valid(cadmesh):
        return [_hold("donor or tessellation is not a closed valid manifold") for _ in specs]
    bb = donor.BoundingBox()
    bounds = np.array([[bb.xmin, bb.ymin, bb.zmin], [bb.xmax, bb.ymax, bb.zmax]])
    bbox_error = float(np.max(np.abs(base_mesh.bounds - bounds)))
    volume_error = abs(float(base_mesh.volume)-donor.Volume()) / donor.Volume()
    # Identity only: no implicit best-fit rotation or translation. For STL, compare
    # original and reconstructed surfaces in both directions, without moving either.
    surface_error = None
    if Path(source).suffix.lower() == ".stl":
        def directed(a, b):
            pts = scene_fit._surface_points(a, 0.5)
            # bounded batches of exact point-to-triangle queries (no rtree dependency)
            return max(float(trimesh.proximity.closest_point_naive(b, pts[i:i+8])[1].max())
                       for i in range(0, len(pts), 8))
        surface_error = max(directed(base_mesh, cadmesh), directed(cadmesh, base_mesh))
    registration = {"transform": "identity", "basis": "original STL vs reconstructed STEP" if surface_error is not None else "STEP and its own tessellation", "bbox_max_error_mm": bbox_error,
                    "relative_volume_error": volume_error, "sampled_surface_max_error_mm": surface_error,
                    "bbox_tolerance_mm": 0.1, "relative_volume_tolerance": 0.01, "surface_tolerance_mm": 0.1}
    base_registration_ok = bbox_error <= 0.1 and volume_error <= 0.01 and (surface_error is None or surface_error <= 0.1)
    bb_corners = tuple((x, y, z) for x in (bb.xmin, bb.xmax) for y in (bb.ymin, bb.ymax) for z in (bb.zmin, bb.zmax))
    mesh_bb_vertices = base_mesh.bounding_box.vertices

    # Extract cylindrical faces once across all gauges in the batch.
    cylinder_faces = None
    if any(s["kind"] == "hole" for s in specs):
        from OCP.BRepAdaptor import BRepAdaptor_Surface
        cylinder_faces = []
        for face in donor.Faces():
            if face.geomType() != "CYLINDER":
                continue
            surface = BRepAdaptor_Surface(face.wrapped).Cylinder()
            cylinder_faces.append((
                face,
                np.array(surface.Axis().Location().Coord()),
                np.array(surface.Axis().Direction().Coord()),
                surface.Radius(),
            ))

    fine_cache = None

    def get_fine():
        nonlocal fine_cache
        if fine_cache is None:
            from OCP.BRepTools import BRepTools
            BRepTools.Clean_s(donor.wrapped)
            fine = mesh_of(donor, .002, .02)
            fine_bbox = float(np.max(np.abs(fine.bounds - bounds)))
            fine_volume = abs(float(fine.volume) - donor.Volume()) / donor.Volume()
            refinement = {"linear_mm": .002, "angular_rad": .02,
                          "bbox_max_error_mm": fine_bbox, "relative_volume_error": fine_volume}
            fine_ok = bool(valid(fine) and fine_bbox <= .1 and fine_volume <= .01)
            fine_cache = (fine, fine_ok, refinement)
        return fine_cache

    v = lambda p: cq.Vector(*map(float, p))

    def eval_one(spec):
        mesh = base_mesh
        registration_ok = base_registration_ok
        o, a, direction = map(np.array, (spec["origin_mm"], spec["axis"], spec["insertion_direction"]))
        length, travel = spec["length_mm"], spec["insertion_travel_mm"]
        radius, clearance = spec["diameter_mm"]/2, spec["required_clearance_mm"]
        female = spec["kind"] in {"hole", "slot"}
        def cylinder(r, start, span):
            return cq.Solid.makeCylinder(r, span, v(start), v(a))
        # For a moving cylindrical gauge, its exact swept solid is one longer cylinder.
        # For a donor shaft moving into a fixed bore, move the bore's annular obstacle
        # in the opposite direction in the donor frame. Bound the outside by donor size.
        shift = (-1 if female else 1)*float(np.dot(direction,a))*travel
        swept_start = o + min(0, shift)*a
        # The moving part must start outside the donor: a sweep that begins inside a
        # sealed cavity never crosses the walls it would have to pass through.
        along = [float(np.dot(np.array(p) - o, a)) for p in bb_corners]
        entry_outside = (shift < 0 and shift <= min(along) + 1e-6) or \
                        (shift > 0 and length + shift >= max(along) - 1e-6)
        if not entry_outside:
            return _hold("insertion does not start outside the donor; extend insertion_travel_mm to the approach side",
                         registration=registration)
        outer = max(float(np.linalg.norm(p-o)) for p in mesh_bb_vertices) + travel + 1
        def gauge(r, start, span):
            if female:
                return cylinder(r, start, span)
            return cylinder(outer, start, span).cut(cylinder(r, start, span))
        def compare(name, shape, target_mesh, linear=MESH_TOL_MM, angular=step_fit.ANGULAR):
            gm = mesh_of(shape, linear, angular)
            if not valid(gm):
                return {"check": name, "cad_mm3": float(donor.intersect(shape).Volume()), "mesh_mm3": None}
            return {"check": name, "cad_mm3": float(donor.intersect(shape).Volume()),
                    "mesh_mm3": scene_fit._overlap_volume(target_mesh, gm)}
        # A guard of one mesh tessellation tolerance avoids claiming a sub-resolution margin.
        guarded = radius + (clearance + MESH_TOL_MM)*(1 if female else -1)
        if guarded <= 0:
            return _hold("clearance below resolvable bore radius", registration=registration)
        gauges = [("seated", gauge(radius, o, length)),
                  ("seated_clearance", gauge(guarded, o, length)),
                  ("insertion_sweep", gauge(guarded, swept_start, length+travel))]
        rows = [compare(name, shape, mesh) for name, shape in gauges]
        refinement = None
        # STEP tessellation is derived evidence; improve resolution on disagreement,
        # never change the acceptance threshold or remesh an original STL as evidence.
        if surface_error is None and registration_ok and _classify(rows, True, True)[1].startswith("registration"):
            from OCP.BRepTools import BRepTools
            fine, fine_ok, refinement = get_fine()
            if fine_ok:
                mesh = fine
                for _, shape in gauges:
                    BRepTools.Clean_s(shape.wrapped)
                rows = [compare(name, shape, mesh, .002, .02) for name, shape in gauges]
            else:
                registration_ok = False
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
        support_mode = "surrounding material"
        # A cylindrical bore may be interrupted by transverse slots or holes.
        # Require actual coaxial cylindrical boundary patches, not distant material
        # behind a channel. Opposed patches in two independent directions establish
        # radial confinement at each axial station. Never exempt a missing wall.
        cylinders = {}
        if spec["kind"] == "hole" and cylinder_faces is not None:
            for face, location, normal, r in cylinder_faces:
                if (abs(abs(float(np.dot(normal, a)))-1) < 1e-8
                        and np.linalg.norm(np.cross(location-o, a)) < 1e-5
                        and guarded <= r <= guarded+max(1.0,radius)):
                    cylinders.setdefault(round(r, 6), []).append(face)
        if cylinders:
            support_mode = "coaxial cylindrical boundary"
            radial = [math.cos(t)*u+math.sin(t)*w for t in np.arange(32)*math.pi/16]
            candidates = []
            for r, faces in cylinders.items():
                stations = []
                for z in (0.1, 0.5, 0.9):
                    center = o+z*length*a
                    station = []
                    for d in radial:
                        point = cq.Vertex.makeVertex(*map(float, center+d*r))
                        station.append(
                            not donor.isInside(v(center+d*(r-.02)))
                            and donor.isInside(v(center+d*(r+.02)))
                            and any(face.distance(point) < 1e-4 for face in faces))
                    stations.append(station)
                # Same wall radius across all stations; at least two separated
                # diametric pairs per station (45 degrees or more apart).
                def confined(station):
                    pairs = [i for i in range(16) if station[i] and station[i+16]]
                    return any(min(abs(i-j),16-abs(i-j)) >= 4 for i in pairs for j in pairs)
                candidates.append((all(confined(st) for st in stations),
                                   [hit for st in stations for hit in st]))
            support, hits = max(candidates, key=lambda candidate: (candidate[0],sum(candidate[1])))
        else:
            for z in (0.1, 0.5, 0.9):
                center = o+z*length*a
                if female:
                    hits.extend(any(donor.isInside(v(center+d*r)) for r in np.linspace(guarded+0.05, guarded+max(1.0,radius), 12)) for d in radial)
                else:
                    hits.append(donor.isInside(v(center)))
            support = all(hits)
        status, reason = _classify(rows, support, registration_ok)
        # CAD distance is exact for the nominal seated solid. Mesh sampled distance is
        # an upper estimate, not a certified bound; the guarded overlap is the gate.
        seated = gauges[0][1]
        gap = float(donor.distance(seated))
        status = "hold" if status == "pass" and gap < clearance else status
        if status == "hold" and reason.startswith("seated"):
            reason = "CAD seated distance below required clearance"
        return {"status": status, "reason": reason, "registration": registration,
                "seated_clearance_mm": gap, "required_clearance_mm": clearance,
                "insertion_travel_mm": travel, "swept_length_mm": length+travel,
                "overlap_tolerance_mm3": VOLUME_TOL_MM3, "mesh_tolerance_mm": MESH_TOL_MM,
                "mesh_refinement": refinement,
                "material_probes": {"hits": int(sum(hits)), "total": len(hits), "mode": support_mode, "supported": bool(support)}, "checks": rows}

    return [eval_one(spec) for spec in specs]


MECHANICAL_KINDS = frozenset({"structure", "enclosure", "motion"})

# Match mechanical BOM descriptions, not every capability of a multi-part donor.
_MECHANICAL = re.compile(r"\b(?:frame|gantry|extrusions?|2020|2040|rails?|rods?|shafts?|leadscrews?|gears?|pulleys?|brackets?|chassis|hulls?|housings?|enclosures?|sled|clamps?|bearings?|hinges?|mechanical|mgn12)\b", re.I)


def _geometry_for(record, dest):
    """Fetch a pinned trusted catalogue reference; never vendor restrictive geometry."""
    if record.get("units") != "mm" or not record.get("frame_notes") or not record.get("licence"):
        raise ValueError("missing geometry units, frame or licence")
    expected = record["sha256"]
    if not re.fullmatch(r"[0-9a-f]{64}", expected):
        raise ValueError("invalid geometry hash")
    if record.get("source_type") == "generated":
        relative = record["local_path"]
        if not isinstance(relative, str) or not re.fullmatch(r"[a-z0-9_-]+\.step", relative):
            raise ValueError("invalid packaged geometry path")
        if not record.get("dimensions_mm") or not record.get("tolerances_mm") or not record.get("source_url"):
            raise ValueError("generated geometry lacks dimensional provenance")
        path = DATA.parent / "donor_geometry" / relative
        data = path.read_bytes()
        if hashlib.sha256(data).hexdigest() != expected:
            raise ValueError("packaged geometry hash mismatch")
        dest.write_bytes(data)
        return dest
    url = record["source_url"]
    if not url.startswith("https://"):
        raise ValueError("HTTPS source required")
    # A copy fetched earlier is used only if it still has the pinned hash, so the cache adds no trust; it spares
    # each check a download (a network timeout used to HOLD a design that had not changed).
    cached = _geometry_cache() / expected
    if cached.is_file():
        data = cached.read_bytes()
        if hashlib.sha256(data).hexdigest() == expected:
            dest.write_bytes(data)
            return dest
    # The URL is from the shipped catalogue, never an arbitrary agent declaration.
    data = _fetched(url)
    if len(data) > 50_000_000 or hashlib.sha256(data).hexdigest() != expected:
        raise ValueError("geometry hash mismatch or size limit exceeded")
    try:
        cached.parent.mkdir(parents=True, exist_ok=True)
        tmp = cached.with_suffix(f".{os.getpid()}.part")
        tmp.write_bytes(data)
        tmp.replace(cached)
    except OSError:
        pass  # a cache that cannot be written only costs the next check a download
    dest.write_bytes(data)
    return dest


RETRY_AFTER_S = (1.0, 4.0)


def _fetched(url: str) -> bytes:
    """The file from its maker's page. A server that is busy for a moment is asked again; one that says no is not."""
    for wait in (*RETRY_AFTER_S, None):
        try:
            with urlopen(url, timeout=20) as response:
                return response.read(50_000_001)
        except OSError as exc:
            if wait is None or isinstance(exc, HTTPError) and exc.code < 500 and exc.code != 429:
                raise
            time.sleep(wait)
    raise AssertionError("unreachable")


def _geometry_cache() -> Path:
    root = os.environ.get("HARDWARE_SPLICER_GEOMETRY_CACHE")
    return Path(root) if root else Path(os.environ.get("XDG_CACHE_HOME") or Path.home() / ".cache") / "hardware-splicer" / "donor-geometry"


def _within_generated_scope(record, spec):
    """A simplified local envelope is evidence only for its dimensioned feature."""
    actual = _spec(spec)
    if spec.get("frame") != "donor_native_mm":
        return False
    keys = ("kind", "origin_mm", "axis", "insertion_direction", "slot_wall_axis")
    for standard in record.get("interfaces", {}).values():
        for gauge in standard["gauges"]:
            expected = _spec(gauge)
            if (all(actual.get(k) == expected.get(k) for k in keys)
                    and actual["length_mm"] <= expected["length_mm"]
                    and actual["insertion_travel_mm"] <= expected["insertion_travel_mm"]):
                return True
    return False


def resolve_interface(records, donor, declaration, *, provides=None):
    """Resolve catalogue-owned coordinates; the caller supplies mating dimensions only."""
    key = declaration["part_key"]
    record = records[donor][key]
    if provides is not None and key != provides and record.get("provides") != provides:
        raise ValueError("geometry part_key does not match BOM provides")
    name = declaration.get("interface")
    if "interface" in declaration and (not isinstance(name, str) or not name):
        raise ValueError("nonempty standard interface name required")
    variant = declaration.get("variant")
    if "variants" in record:
        variants = record["variants"]
        if not variants:
            raise ValueError(record.get("hold_reason", "no verified geometry variants"))
        if variant is None and name is not None:
            matches = [k for k, v in variants.items() if name in v.get("interfaces", {})]
            if len(matches) != 1:
                raise ValueError("unknown or ambiguous standard interface; specify a registered variant")
            variant = matches[0]
        if variant is None:
            raise ValueError("explicit coordinates require a registered variant")
        record = variants[variant]
    elif variant is not None:
        raise ValueError("unexpected variant")
    if name is None:
        if record.get("source_type") == "generated" and not _within_generated_scope(record, declaration):
            raise ValueError("explicit gauge outside documented generated feature scope")
        return record, [declaration]
    if set(declaration) - {"part_key", "interface", "variant", "mate"}:
        raise ValueError("standard interface coordinates cannot be overridden")
    standard = record["interfaces"][name]
    mate = declaration["mate"]
    if not isinstance(mate, dict) or set(mate) - {"diameter_mm", "length_mm", "required_clearance_mm", "insertion_travel_mm"}:
        raise ValueError("mate must contain only axial gauge dimensions")
    # Explicit dimensions are evidence, not inferred from a standard-mate example.
    if "diameter_mm" not in mate:
        raise ValueError("mate diameter_mm is required")
    specs = [{**gauge, **mate} for gauge in standard["gauges"]]
    if not specs:
        raise ValueError("empty standard interface")
    if record.get("source_type") == "generated" and not all(_within_generated_scope(record, spec) for spec in specs):
        raise ValueError("gauge outside documented generated feature scope")
    return record, specs


def check_catalogue_fit(records, donor, declaration, *, provides=None):
    try:
        record, specs = resolve_interface(records, donor, declaration, provides=provides)
        fmt = record["format"]
        if fmt not in {"step", "stl"}:
            raise ValueError("unsupported source format")
        with tempfile.TemporaryDirectory(prefix="hs-donor-") as tmp:
            geometry = _geometry_for(record, Path(tmp) / f"donor.{fmt}")
            if len(specs) > 1 and check_fit is _DEFAULT_CHECK_FIT:
                results = check_fits(geometry, specs)
            else:
                results = [check_fit(geometry, spec) for spec in specs]
        if len(results) == 1:
            return results[0]
        status = next((s for s in ("hold", "fail") if any(r["status"] == s for r in results)), "pass")
        return {"status": status, "reason": "standard pattern: " + "; ".join(
            f"{i+1}: {r['status']} ({r['reason']})" for i,r in enumerate(results)),
            "checks": results, "claim_boundary": CLAIM}
    except (OSError, ValueError, TypeError, KeyError, AttributeError, RuntimeError) as exc:
        return _hold(f"missing or invalid donor geometry/interface evidence ({exc})")


TAPPED_AXIS_TOLERANCE_MM = 3.0


def _threaded_feature(records, donor, declaration, provides):
    """The catalogue's thread record for a standard interface, or None when it is not a tapped feature."""
    try:
        record, _ = resolve_interface(records, donor, declaration, provides=provides)
    except (ValueError, TypeError, KeyError, AttributeError):
        return None  # check_catalogue_fit reports the bad declaration
    interfaces = record.get("interfaces") or {}
    if declaration.get("interface") is not None:
        fastener = interfaces.get(declaration.get("interface"), {}).get("fastener")
        return fastener if isinstance(fastener, dict) and fastener.get("kind") == "tapped" else None
    # Explicit coordinates on a tapped feature are still that feature: a gauge whose axis runs along a tapped hole's
    # axis (parallel, within a few millimetres) must name its screw like the registered interface would.
    try:
        spec = {"origin_mm": _vector(declaration["origin_mm"]), "axis": _unit(declaration["axis"])}
    except (ValueError, TypeError, KeyError):
        return None
    for standard in interfaces.values():
        fastener = standard.get("fastener")
        if not (isinstance(fastener, dict) and fastener.get("kind") == "tapped"):
            continue
        for gauge in standard.get("gauges") or []:
            try:
                g = {"origin_mm": _vector(gauge["origin_mm"]), "axis": _unit(gauge["axis"])}
            except (ValueError, TypeError, KeyError):
                continue
            if abs(sum(a * b for a, b in zip(spec["axis"], g["axis"]))) < 0.98:
                continue
            d = [a - b for a, b in zip(spec["origin_mm"], g["origin_mm"])]
            along = sum(a * b for a, b in zip(d, g["axis"]))
            off_axis = sum((di - along * ai) ** 2 for di, ai in zip(d, g["axis"])) ** 0.5
            if off_axis <= TAPPED_AXIS_TOLERANCE_MM:
                return fastener
    return None


def _thread_major_mm(thread):
    """A thread's outside diameter: M5 is 5 mm; numbered inch sizes are 0.060 in plus 0.013 in a number."""
    metric = re.fullmatch(r"M(\d+(?:\.\d+)?)", thread)
    return float(metric.group(1)) if metric else (0.060 + 0.013 * int(thread.split("-")[0])) * 25.4


def _names_screw(line, thread):
    if not isinstance(line, dict):
        return False
    try:
        if float(line.get("qty", 1)) <= 0:
            return False
    except (TypeError, ValueError):
        return False
    # The thread size and the screw must be named together, in the line's own name, as the thing it is.
    for key in ("part", "item", "description"):
        text = str(line.get(key) or "")
        if (re.search(rf"(?<![A-Za-z0-9]){re.escape(thread)}(?![0-9.])", text, re.I)
                and re.search(r"\b(?:cap |socket |button |flat |pan |machine )?(?:screws?|bolts?|SHCS|BHCS|FHCS)\b",
                              text, re.I)
                and not re.search(r"\b(?:not included|no screws?|without screws?)\b", text, re.I)):
            return True
    return False


def check_salvaged_geometry(design_dir, bom, catalogue, measured=frozenset()) -> list[str]:
    """Return failure lines for HOLD/FAIL. machine.json keys are BOM part numbers.

    `catalogue` is the existing junk catalogue dict. Geometry metadata is kept
    separately in donor_geometry.json; a declared interface must name a part key.
    """
    failures = []
    try:
        machine = json.loads((Path(design_dir) / "machine.json").read_text())
        interfaces = machine.get("salvage_interfaces", {})
        if not isinstance(interfaces, dict):
            raise ValueError("salvage_interfaces must be an object")
        records = json.loads(DATA.read_text())["donors"]
        known = {d["id"] for d in catalogue.get("devices", [])}
    except (OSError, ValueError, TypeError, KeyError, AttributeError) as exc:
        return [f"salvage geometry HOLD: {exc}"]
    parts = {str(line.get("part_number")) for line in bom if isinstance(line, dict) and line.get("part_number")}
    for line in bom:
        if not isinstance(line, dict) or str(line.get("origin", "")).lower() != "salvaged":
            continue
        part = str(line.get("part_number") or "")
        donor = line.get("donor") or str(line.get("source", "")).removeprefix("donor:")
        declared = interfaces.get(part)
        has_declaration = part in interfaces
        description = " ".join(str(line.get(k, "")) for k in ("part", "item", "part_number", "location", "category"))
        # The donor catalogue's declared part kind decides first; the flag and the
        # description keywords can only add lines, never exempt one.
        kind = next((str(p.get("kind") or "").lower()
                     for d in catalogue.get("devices", []) if d.get("id") == donor
                     for p in d.get("provides") or [] if p.get("key") == line.get("provides")), "")
        mechanical = bool(kind in MECHANICAL_KINDS or line.get("mechanical") is True
                          or _MECHANICAL.search(description))
        if not has_declaration and not mechanical:
            continue
        label = f"salvage geometry {part or '(unidentified line)'}"
        if not declared:
            failures.append(f"{label} HOLD: mechanical salvage needs geometry and salvage_interfaces declaration")
            continue
        if not part or donor not in known:
            failures.append(f"{label} HOLD: donor or part identity missing from junk catalogue")
            continue
        try:
            if isinstance(declared, dict):  # one interface, written without a list round it
                declared = declared["interfaces"] if isinstance(declared.get("interfaces"), list) else [declared]
            if not isinstance(declared, list) or not declared:
                raise ValueError(f'salvage_interfaces["{part}"] must be a list of interfaces: [{{"part_key": ..., "interface": ..., "mates_with": ...}}]')
            for interface in declared:
                key = interface["part_key"]
                # The mate must be a part the design actually uses, not a gauge invented to pass.
                mate_part = interface.get("mates_with")
                if mate_part not in parts or mate_part == part:
                    failures.append(f"{label}/{key} HOLD: interface must name the other BOM part it mates with "
                                    f"(mates_with: <part_number>), got {mate_part!r}")
                    continue
                fastener = interface.get("fastener")
                # A donor named again in the declaration must be the BOM line's own; it is then only a repeat.
                if "donor" in interface and interface["donor"] != donor:
                    failures.append(f"{label}/{key} HOLD: interface names donor {interface['donor']!r}, but the BOM "
                                    f"line's donor is {donor!r}")
                    continue
                interface = {k: v for k, v in interface.items() if k not in ("mates_with", "fastener", "donor")}
                # Report a declaration the catalogue cannot resolve as itself, not as a missing thread.
                record, _ = resolve_interface(records, donor, interface, provides=line.get("provides"))
                threaded = _threaded_feature(records, donor, interface, line.get("provides"))
                if threaded and fastener != threaded["thread"]:
                    failures.append(f"{label}/{key} HOLD: this is a tapped {threaded['thread']} feature; the gauge "
                                    f"only places it, so name the screw that goes in "
                                    f"(fastener: \"{threaded['thread']}\"), got {fastener!r}")
                    continue
                if threaded and not any(_names_screw(other, threaded["thread"]) for other in bom if other is not line):
                    failures.append(f"{label}/{key} HOLD: no BOM line supplies the {threaded['thread']} screws "
                                    f"this tapped feature needs")
                    continue
                pin = (interface.get("mate") or {}).get("diameter_mm") if isinstance(interface.get("mate"), dict) else None
                if threaded and isinstance(pin, (int, float)) and pin >= _thread_major_mm(threaded["thread"]):
                    failures.append(f"{label}/{key} HOLD: mate.diameter_mm is {pin:g}, the {threaded['thread']} screw's own "
                                    f"size; in a tapped hole the gauge is a placement pin that must clear the threads. "
                                    f"Enter the registered pin, "
                                    f"{record['interfaces'][interface['interface']]['gauges'][0]['diameter_mm']:g} mm; "
                                    f"fastener already names the screw")
                    continue
                if fastener is not None and not threaded:
                    failures.append(f"{label}/{key} HOLD: fastener {fastener!r} named, but the catalogue records "
                                    f"no threaded feature at this interface")
                    continue
                result = check_catalogue_fit(records, donor, interface, provides=line.get("provides"))
                if result["status"] != "pass":
                    failures.append(f"{label}/{key} {result['status'].upper()}: {result['reason']}; "
                                    f"clearance_mm={result.get('seated_clearance_mm')}; checks={result.get('checks')}")
        except (OSError, ValueError, TypeError, KeyError, AttributeError, RuntimeError) as exc:
            failures.append(f"{label} HOLD: missing or invalid donor geometry/interface evidence ({exc})")
    salvaged_numbers = {str(line.get("part_number") or "") for line in bom
                        if isinstance(line, dict) and str(line.get("origin", "")).lower() == "salvaged"}
    for key in sorted(set(interfaces) - salvaged_numbers - set(measured)):
        failures.append(f"salvage geometry {key} HOLD: interface has no matching salvaged BOM line")
    return failures


if __name__ == "__main__":
    if len(sys.argv) == 5 and sys.argv[1] == "--native":
        print(json.dumps(_native(sys.argv[2], sys.argv[3], json.loads(sys.argv[4]))))
    elif len(sys.argv) == 5 and sys.argv[1] == "--native-batch":
        print(json.dumps(_native_batch(sys.argv[2], sys.argv[3], json.loads(sys.argv[4]))))
    else:
        raise SystemExit("use check_fit()")
