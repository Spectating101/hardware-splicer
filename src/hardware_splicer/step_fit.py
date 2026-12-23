"""Fit check of any STEP assembly, from any CAD program: interference, clearance, loose parts, size and volumes.

SolidWorks, Fusion 360, Onshape, FreeCAD and KiCad all export STEP. HS's own fit engine (``scene_fit``) measured only the
scenes HS drew; this reads someone's edited assembly instead, keeps each part's name from the STEP product tree, meshes
every solid, and hands the result to ``scene_fit``. Runs as a standalone script in the native CAD interpreter (CadQuery,
trimesh, manifold3d), like ``scene_fit``:

    python step_fit.py ASSEMBLY.step [--near 2.0] [--density PART=g_per_cm3 ...]

It prints JSON:

* ``parts``: each solid's path in the assembly tree (``demo/arm/hub``), volume and bounding box; with ``--density`` (a part
  name or ``*`` for all), its mass;
* ``fit``: ``scene_fit``'s report on those parts: overlapping pairs with their exact intersection volume, touching, tight
  and near pairs, and loose parts that touch nothing;
* ``poses``: where the ``.parts.json`` that ``machine_model`` writes beside the file gives the machine's other positions, the clashes and loose
  parts in each. Only what moved is measured again. Hoses, cables and water give way in a real machine and are left out of these;
* ``summary``: counts of overlaps, tight gaps and loose parts.

What it measures is the CAD model as exported, meshed to about 0.05 mm: an overlap may be a deliberate press fit or a
thread drawn as a plain cylinder, and nothing here was built or measured. A part that exports with no solid (a surface
body, a sketch) is listed under ``skipped``.
"""
from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import math
import re
import sys
import tempfile
from pathlib import Path

VERSION = "step-fit.v1"
TOLERANCE_MM = 0.05
ANGULAR = 0.2


def _scene_fit():
    spec = importlib.util.spec_from_file_location("hs_scene_fit", Path(__file__).with_name("scene_fit.py"))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _solids(step: Path):
    """(path, solid) for every solid in the assembly, with its placement applied. A single-part file with several bodies
    gives each body its own name (part#1, part#2)."""
    for name, solid, _ in _coloured(step):
        yield name, solid


def _coloured(step: Path):
    """The same with the colour the file gives each part (r, g, b from 0 to 1), or None."""
    for name, solid, colour, _ in _painted(step):
        yield name, solid, colour


def _single(step: Path) -> list:
    """[(solid, colour, face colours)] of a file with no assembly round its shape, as KiCad's own part files are."""
    from cadquery import Shape
    from OCP.IFSelect import IFSelect_RetDone
    from OCP.Quantity import Quantity_ColorRGBA
    from OCP.STEPCAFControl import STEPCAFControl_Reader
    from OCP.TCollection import TCollection_ExtendedString
    from OCP.TDF import TDF_LabelSequence
    from OCP.TDocStd import TDocStd_Document
    from OCP.XCAFDoc import XCAFDoc_ColorGen, XCAFDoc_ColorSurf, XCAFDoc_DocumentTool
    from cadquery import Color

    reader, doc = STEPCAFControl_Reader(), TDocStd_Document(TCollection_ExtendedString("hs"))
    reader.SetColorMode(True)
    if reader.ReadFile(str(step)) != IFSelect_RetDone or not reader.Transfer(doc):
        raise ValueError(f"cannot read {step.name}")
    shapes, colours = XCAFDoc_DocumentTool.ShapeTool_s(doc.Main()), XCAFDoc_DocumentTool.ColorTool_s(doc.Main())

    def colour(shape):
        got = Quantity_ColorRGBA()
        for kind in (XCAFDoc_ColorSurf, XCAFDoc_ColorGen):
            if colours.GetColor(shape, kind, got):
                rgb = got.GetRGB()
                return tuple(Color(rgb.Red(), rgb.Green(), rgb.Blue(), 1.0, False).toTuple()[:3])
        return None

    labels, out = TDF_LabelSequence(), []
    shapes.GetFreeShapes(labels)
    for i in range(1, labels.Length() + 1):
        whole = shapes.GetShape_s(labels.Value(i))
        plain = colour(whole)
        for solid in Shape.cast(whole).Solids():
            own = [(f, c) for f in solid.Faces() if (c := colour(f.wrapped)) is not None]
            out.append((solid, colour(solid.wrapped) or plain, own))
    return out


def _painted(step: Path):
    """The same with the colours the file gives single faces, as [(face, colour)]: how KiCad colours a circuit board's parts."""
    import cadquery as cq

    try:
        root = cq.Assembly.importStep(str(step))
    except ValueError as exc:  # most single parts: a shape with no assembly round it
        if "assembly" not in str(exc):
            raise
        rows = _single(step)
        for i, (solid, colour, faces) in enumerate(rows):
            yield step.stem + (f"#{i + 1}" if len(rows) > 1 else ""), solid, colour, faces
        if not rows:
            yield step.stem, None, None, []
        return

    def walk(node, loc, path, colour=None):
        loc = loc * node.loc
        colour = tuple(node.color.toTuple()[:3]) if node.color is not None else colour
        here = path + [node.name]
        if node.obj is not None:
            shape = node.obj.val() if hasattr(node.obj, "val") else node.obj
            solids = shape.Solids() if hasattr(shape, "Solids") else []
            if not solids:
                yield "/".join(here), None, colour, []
            faces = {f.hashCode(): tuple(c.toTuple()[:3]) for f, c in (getattr(node, "_subshape_colors", None) or {}).items()}
            for i, solid in enumerate(solids):
                name = "/".join(here) + (f"#{i + 1}" if len(solids) > 1 else "")
                own = [(f.moved(loc), faces[f.hashCode()]) for f in solid.Faces() if f.hashCode() in faces] if faces else []
                yield name, solid.moved(loc), colour, own
        for child in node.children:
            yield from walk(child, loc, here, colour)

    yield from walk(root, cq.Location(), [])


def _in_poses(step: Path, bodies: dict[str, dict], fit: dict) -> list[dict]:
    """The clashes and loose parts of each position ``machine_model`` recorded beside the file: [{name, moved, parts, fit}]."""
    import cadquery as cq
    import numpy as np
    from OCP.gp import gp_Trsf

    beside = step.with_suffix(".parts.json")
    try:
        said = json.loads(beside.read_text(encoding="utf-8")) if beside.is_file() else {}
    except ValueError:
        return []
    poses = said.get("poses") if isinstance(said, dict) and said.get("model") == step.name else None
    if not poses:
        return []
    sf = _scene_fit()
    soft = {str(p.get("label")) for p in said.get("parts") or [] if p.get("part") in ("cable", "tube")}
    thing = {n: (n.split("/") + [n])[1] for n in bodies}
    bends = {n for n in bodies if n.split("/")[-1].startswith("water") or thing[n] in soft or re.sub(r"-\d+$", "", thing[n]) in soft}

    def held(pairs: list[dict]) -> set[str]:
        return {t for q in pairs if q["kind"] in ("overlap", "touching") and thing[q["a"]] != thing[q["b"]] for t in (thing[q["a"]], thing[q["b"]])}

    out = []
    for pose in poses:
        moved = {n: tuple(pose["moved"][thing[n]]) for n in bodies if thing[n] in pose["moved"] and n not in bends}
        there, solids = {}, {}
        for n, m in moved.items():
            mesh = bodies[n]["mesh"].copy()
            mesh.apply_transform(np.vstack([np.array(m).reshape(3, 4), [0, 0, 0, 1]]))
            t = gp_Trsf()
            t.SetValues(*m)
            there[n] = {**{k: bodies[n][k] for k in ("part", "solid")}, "mesh": mesh, "bounds": mesh.bounds.tolist()}
            solids[n] = bodies[n]["shape"].moved(cq.Location(t))
        # what stands as it stood, and what moved together, stands to each other as before
        pairs = [q for q in fit["pairs"] if moved.get(q["a"]) == moved.get(q["b"])]
        for i, a in enumerate(moved):
            for b in bodies:
                if b in bends or moved.get(b) == moved[a] or b in moved and list(moved).index(b) < i:
                    continue
                other = there.get(b) or bodies[b]
                row = sf.pair(there[a], other, sf.TIGHT_MM)
                if row and row["kind"] == "overlap":  # a round pin turned in its hole reads as an overlap of the two meshes' corners: ask the solids
                    try:
                        real = solids[a].intersect(solids.get(b) or bodies[b]["shape"]).Volume()
                    except Exception:  # noqa: BLE001 - the kernel raises its own kinds; the meshes' answer stands
                        real = row["overlap_mm3"]
                    row = {**row, "overlap_mm3": round(real, 2)} if real > sf.OVERLAP_MM3 else {**row, "kind": "touching", "overlap_mm3": round(real, 2)}
                if row:
                    pairs.append(row)
        # inside a thing nothing has changed (a switch's own roller), so ask only which things nothing else holds any more
        _, seated = sf.loose_parts({n: (there.get(n) or b)["bounds"] for n, b in bodies.items()}, pairs)
        lost = held(fit["pairs"]) - held(pairs) - {thing[q["part"]] for q in seated}
        loose = [max((n for n in bodies if thing[n] == t), key=lambda n: math.prod(b - a for a, b in zip(*bodies[n]["bounds"]))) for t in sorted(lost) if not all(n in bends for n in bodies if thing[n] == t)]
        out.append({"name": pose["name"], "moved": len(moved), "gone": sorted(set(pose["moved"]) - set(thing.values())),
                    "parts": [{"part": n, "bbox_mm": [round(v, 2) for q in (there.get(n) or b)["bounds"] for v in q]} for n, b in bodies.items()],
                    "fit": {"pairs": sorted((q for q in pairs if q["kind"] == "overlap"), key=lambda q: -q["overlap_mm3"]), "loose_parts": loose}})
    return out


def analyse(step: Path | str, near: float = 2.0, density: dict[str, float] | None = None) -> dict:
    import numpy as np
    import trimesh

    step, density = Path(step), density or {}
    parts, skipped, scene = [], [], trimesh.Scene()
    bodies: dict[str, dict] = {}
    seen: dict[str, int] = {}
    for name, solid in _solids(step):
        if solid is None:
            skipped.append({"part": name, "why": "no solid body in the STEP file"})
            continue
        seen[name] = seen.get(name, 0) + 1
        node = name if seen[name] == 1 else f"{name}~{seen[name]}"
        vertices, triangles = solid.tessellate(TOLERANCE_MM, ANGULAR)
        mesh = trimesh.Trimesh(np.array([v.toTuple() for v in vertices]), np.array(triangles), process=True)
        scene.add_geometry(mesh, node_name=node, geom_name=node)
        bodies[node] = {"part": {"part_id": node, "geometry_basis": "step_import"}, "mesh": mesh, "bounds": mesh.bounds.tolist(), "solid": bool(mesh.is_watertight), "shape": solid}
        bb = solid.BoundingBox()
        row = {"part": node, "volume_mm3": round(solid.Volume(), 1),
               "bbox_mm": [round(x, 2) for x in (bb.xmin, bb.ymin, bb.zmin, bb.xmax, bb.ymax, bb.zmax)]}
        leaf = node.split("/")[-1]
        rho = density.get(node, density.get(leaf, density.get("*")))
        if rho is not None:
            row["mass_g"] = round(solid.Volume() / 1000 * rho, 2)
        parts.append(row)
    result = {"schema": "hardware_splicer.step_fit.v1", "version": VERSION, "source": step.name,
              "source_sha256": hashlib.sha256(step.read_bytes()).hexdigest(), "mesh_tolerance_mm": TOLERANCE_MM,
              "parts": parts, "skipped": skipped, "fit": None,
              "claim_boundary": "Measures the exported CAD model; overlaps may be deliberate press fits or simplified threads. "
                                "Nothing was built or measured."}
    if not parts:
        result["summary"] = {"parts": 0, "overlaps": 0, "tight": 0, "loose": 0}
        return result
    with tempfile.TemporaryDirectory() as tmp:
        glb, sidecar = Path(tmp) / "assembly.glb", Path(tmp) / "parts.json"
        scene.export(str(glb))
        sidecar.write_text(json.dumps({"glb_scale_to_mm": 1.0, "parts": [
            {"node_name": p["part"], "part_id": p["part"], "geometry_basis": "step_import"} for p in parts]}))
        fit = _scene_fit().analyse(glb, sidecar, near=near)
    for key in ("glb_sha256", "parts_sha256"):
        fit.pop(key, None)
    result["fit"] = fit
    kinds = [pair.get("kind") or pair.get("classification") for pair in fit.get("pairs", [])]
    result["summary"] = {"parts": len(parts), "overlaps": kinds.count("overlap"), "tight": kinds.count("tight"),
                         "loose": len(fit.get("loose_parts", [])), "size_mm": fit.get("size_mm")}
    if poses := _in_poses(step, bodies, fit):
        result["poses"] = poses
        result["summary"]["poses"] = {q["name"]: {"overlaps": len(q["fit"]["pairs"]), "loose": len(q["fit"]["loose_parts"])} for q in poses}
    if "mass_g" in parts[0] or any("mass_g" in p for p in parts):
        result["summary"]["mass_g"] = round(sum(p.get("mass_g", 0) for p in parts), 1)
    return result


_METAL = {"screw", "washer", "washer1", "washer2", "bolt", "nut", "shaft", "switch", "rod", "link", "steel", "aluminium", "aluminum", "brass", "copper", "zinc", "metal"}


def _surface(name: str) -> str:
    """How a part should shine, from its own name in the file: a word for what it is made of, or for what it is."""
    leaf = [w.rstrip("0123456789~#") or w for w in name.lower().split("/")[-1].replace("-", "_").split("_")]
    words = set(leaf) | set(name.lower().split("/")[-1].replace("-", "_").split("_"))
    if words & {"water", "liquid"}:
        return "water"
    if "clear" in words:
        return "clear"
    if words & {"plastic", "rubber", "fabric"}:
        return "plastic"
    return "screen" if "screen" in words else "glass" if words & {"glass", "lens", "lens1", "lens2"} else "metal" if words & _METAL else "plastic"


def _material(what: str, colour):
    import trimesh

    linear = [c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4 for c in colour]
    see_through = {"clear": 0.28, "water": 0.55}.get(what)
    return trimesh.visual.material.PBRMaterial(
        name=f"hs-part-{what}", baseColorFactor=[*linear, see_through or 1.0], metallicFactor=1.0 if what == "metal" else 0.0,
        roughnessFactor={"glass": 0.05, "screen": 0.05, "clear": 0.08, "water": 0.05, "metal": 0.35}.get(what, 0.55),
        **({"alphaMode": "BLEND"} if see_through else {}))


def write_glb(source: str, out: str) -> dict:
    """A STEP or STL model as a GLB for a browser, one named node per solid (or per colour of a solid that has several)."""
    import numpy as np
    import trimesh

    def mesh_of(shape):
        vertices, triangles = shape.tessellate(TOLERANCE_MM, ANGULAR)
        return trimesh.Trimesh(np.array([v.toTuple() for v in vertices]), np.array(triangles), process=True)

    src, scene = Path(source), trimesh.Scene()
    if src.suffix.lower() == ".stl":
        scene.add_geometry(trimesh.load(src, force="mesh"), node_name=src.stem, geom_name=src.stem)
    else:
        seen: dict[str, int] = {}
        for name, solid, colour, faces in _painted(src):
            if solid is None:
                continue
            seen[name] = seen.get(name, 0) + 1
            node = name if seen[name] == 1 else f"{name}~{seen[name]}"
            if faces:
                groups: dict[tuple, list] = {}
                painted = {f.hashCode() for f, _ in faces}
                for f, c in faces:
                    groups.setdefault(tuple(round(v, 3) for v in c), []).append(f)
                rest = [f for f in solid.Faces() if f.hashCode() not in painted]
                if rest:
                    groups.setdefault(tuple(round(v, 3) for v in colour) if colour else (0.75, 0.75, 0.75), []).extend(rest)
                for i, (c, some) in enumerate(groups.items(), 1):
                    mesh = trimesh.util.concatenate([mesh_of(f) for f in some])
                    grey = max(c) - min(c) < 0.06 and 0.70 < max(c) < 0.87  # the colour KiCad gives bare metal legs
                    mesh.visual = trimesh.visual.TextureVisuals(material=_material("metal" if grey else _surface(name), c))
                    scene.add_geometry(mesh, node_name=f"{node}.{i}" if len(groups) > 1 else node, geom_name=f"{node}.{i}")
                continue
            mesh = mesh_of(solid)
            if colour is not None:  # the page keeps a colour only from a material of this name
                mesh.visual = trimesh.visual.TextureVisuals(material=_material(_surface(name), colour))
            scene.add_geometry(mesh, node_name=node, geom_name=node)
    if not scene.geometry:
        raise ValueError("the model holds no solid body")
    scene.export(out)
    return {"parts": len(scene.geometry)}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("step", type=Path)
    ap.add_argument("--near", type=float, default=2.0)
    ap.add_argument("--density", action="append", default=[], help="PART=g_per_cm3, or *=g_per_cm3 for every part")
    args = ap.parse_args(argv)
    density = {}
    for item in args.density:
        name, _, value = item.partition("=")
        density[name] = float(value)
    print(json.dumps(analyse(args.step, args.near, density), indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
