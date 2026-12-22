"""A studio picture of a finished model: the parts as they will be made, path-traced in Blender.

    python -m hardware_splicer.product_render model.glb out.png [--size 1600x1100] [--samples 96] [--y-up]

Blender (GPL, https://www.blender.org) runs as a separate program, found at ``HARDWARE_SPLICER_BLENDER`` or
``blender/blender`` in ``HARDWARE_SPLICER_TOOLS_DIR``; without it there is no picture and nothing else changes. The geometry is the
GLB HS makes from the design's STEP file or KiCad board, unaltered: this is a picture of the real parts, not an
impression of them. What lights the screens is a placeholder pattern.
"""
from __future__ import annotations

import argparse
import os
import subprocess
import sys
from pathlib import Path

SCENE = r"""
import bpy, math, sys
from mathutils import Vector
src, out, w, h, samples, y_up = sys.argv[sys.argv.index("--") + 1:]
bpy.ops.wm.read_factory_settings(use_empty=True)
bpy.ops.import_scene.gltf(filepath=src)
sc = bpy.context.scene
parts = [o for o in sc.objects if o.type == "MESH"]
pts = [o.matrix_world @ Vector(c) for o in parts for c in o.bound_box]
lo, hi = (Vector([f(p[i] for p in pts) for i in range(3)]) for f in (min, max))
up = 2
root = bpy.data.objects.new("root", None); sc.collection.objects.link(root)
# the importer reads a GLB as Y up, as KiCad writes a board; HS writes a STEP model Z up, so stand that up again, then put it on the floor at a handy size
tops = [o for o in sc.objects if o.parent is None and o is not root]
for o in tops: o.parent = root
if y_up == "0": root.rotation_euler = (-math.pi / 2, 0, 0)
bpy.context.view_layer.update()
pts = [o.matrix_world @ Vector(c) for o in parts for c in o.bound_box]
lo, hi = (Vector([f(p[i] for p in pts) for i in range(3)]) for f in (min, max))
k = 2.0 / max(hi - lo)
root.scale = (k, k, k)
root.location = (-(lo.x + hi.x) / 2 * k, -(lo.y + hi.y) / 2 * k, -lo.z * k)
bpy.context.view_layer.update()
tall = (hi.z - lo.z) * k
def shade(o):  # how light a part looks, weighed by its size
    m = o.active_material; b = m and m.use_nodes and m.node_tree.nodes.get("Principled BSDF")
    c = b.inputs["Base Color"].default_value if b else (0.8, 0.8, 0.8)
    s = o.dimensions; return 0.21 * c[0] + 0.72 * c[1] + 0.07 * c[2], s.x * s.y + s.y * s.z + s.x * s.z
seen = [shade(o) for o in parts]
through = any(o.active_material and ("clear" in o.active_material.name or "water" in o.active_material.name) for o in parts)  # what is inside a clear tub needs a pale ground behind it
light = not through and sum(v * a for v, a in seen) / max(1e-9, sum(a for _, a in seen)) > 0.30
def nodes(m):
    m.use_nodes = True
    return m.node_tree, m.node_tree.nodes.get("Principled BSDF")
for m in bpy.data.materials:
    t, b = nodes(m)
    if b is None: continue
    if "glass" in m.name or "screen" in m.name:
        b.inputs["Roughness"].default_value = 0.04
        b.inputs["Coat Weight"].default_value = 1.0
        b.inputs["Coat Roughness"].default_value = 0.02
        if "screen" not in m.name: continue
        geo = t.nodes.new("ShaderNodeTexCoord"); ramp = t.nodes.new("ShaderNodeValToRGB"); noise = t.nodes.new("ShaderNodeTexNoise")
        noise.inputs["Scale"].default_value = 1.1; noise.inputs["Detail"].default_value = 0.0; noise.inputs["Distortion"].default_value = 1.4
        t.links.new(geo.outputs["Generated"], noise.inputs["Vector"]); t.links.new(noise.outputs["Fac"], ramp.inputs["Fac"])
        e = ramp.color_ramp.elements
        e[0].position, e[0].color = 0.32, (0.004, 0.02, 0.10, 1)
        e[1].position, e[1].color = 0.72, (0.85, 0.22, 0.12, 1)
        mid = e.new(0.52); mid.color = (0.10, 0.10, 0.42, 1)
        t.links.new(ramp.outputs["Color"], b.inputs["Emission Color"]); b.inputs["Emission Strength"].default_value = 0.9
    elif "clear" in m.name or "water" in m.name:  # see-through without bending the view: more solid where the eye grazes it, as a tub or a glass is
        for link in list(b.inputs["Alpha"].links): t.links.remove(link)
        lo, up_ = (0.08, 0.70) if "clear" in m.name else (0.20, 0.55)
        edge = t.nodes.new("ShaderNodeLayerWeight"); edge.inputs["Blend"].default_value = 0.30
        span = t.nodes.new("ShaderNodeMapRange"); span.inputs["To Min"].default_value = lo; span.inputs["To Max"].default_value = up_
        t.links.new(edge.outputs["Facing"], span.inputs["Value"]); t.links.new(span.outputs["Result"], b.inputs["Alpha"])
        b.inputs["Roughness"].default_value = 0.06
    elif "plastic" in m.name:
        b.inputs["Roughness"].default_value = 0.48
        n = t.nodes.new("ShaderNodeTexNoise"); n.inputs["Scale"].default_value = 900.0
        bump = t.nodes.new("ShaderNodeBump"); bump.inputs["Strength"].default_value = 0.05; bump.inputs["Distance"].default_value = 0.002
        edge = t.nodes.new("ShaderNodeBevel"); edge.samples = 6; edge.inputs["Radius"].default_value = min(0.0035, 0.5 * k)  # no made edge is perfectly sharp: it catches the light
        t.links.new(edge.outputs["Normal"], bump.inputs["Normal"])
        t.links.new(n.outputs["Fac"], bump.inputs["Height"]); t.links.new(bump.outputs["Normal"], b.inputs["Normal"])
for o in parts:
    bpy.context.view_layer.objects.active = o; o.select_set(True)
try: bpy.ops.object.shade_smooth_by_angle(angle=math.radians(32))
except Exception: pass
# a seamless backdrop, dark under a light thing and light under a dark one so its outline reads; a key from one side, a cool rim
bpy.ops.mesh.primitive_plane_add(size=60, location=(0, 0, 0)); floor = bpy.context.object
fm = bpy.data.materials.new("floor"); t, b = nodes(fm); b.inputs["Base Color"].default_value = (0.105, 0.125, 0.155, 1) if light else (0.72, 0.72, 0.71, 1); b.inputs["Roughness"].default_value = 0.55; floor.data.materials.append(fm)
def lamp(at, size, power, colour, aim=(0, 0, 0.4)):
    d = bpy.data.lights.new("a", "AREA"); d.size = size; d.energy = power; d.color = colour
    o = bpy.data.objects.new("a", d); sc.collection.objects.link(o); o.location = at
    o.rotation_euler = (Vector(aim) - Vector(at)).to_track_quat("-Z", "Y").to_euler()
lamp((-2.8, -0.6, 3.4), 1.5, 120 if light else 190, (1.0, 0.96, 0.91)); lamp((2.6, 2.8, 2.4), 1.2, 120, (0.82, 0.91, 1.0)); lamp((1.6, -4.2, 1.4), 2.4, 14 if light else 40, (1, 1, 1))
world = bpy.data.worlds.new("w"); sc.world = world; world.use_nodes = True
world.node_tree.nodes["Background"].inputs[0].default_value = (0.75, 0.80, 0.88, 1); world.node_tree.nodes["Background"].inputs[1].default_value = 0.16 if light else 0.42
cam = bpy.data.objects.new("cam", bpy.data.cameras.new("cam")); sc.collection.objects.link(cam); sc.camera = cam
cam.data.lens = 70
aim = Vector((0.0, 0.0, tall * 0.40)); d = Vector((-0.50, -1.0, 0.62 if tall > 0.6 else 0.85)).normalized()  # a flat thing is seen from higher up
bpy.context.view_layer.update()
from bpy_extras.object_utils import world_to_camera_view as see
sc.render.resolution_x, sc.render.resolution_y = int(w), int(h)
pts = [o.matrix_world @ Vector(c) for o in parts for c in o.bound_box]
far = 3.0
for _ in range(60):  # step back until everything is in frame with a margin
    cam.location = aim + d * far; cam.rotation_euler = (aim - cam.location).to_track_quat("-Z", "Y").to_euler(); bpy.context.view_layer.update()
    v = [see(sc, cam, p) for p in pts]
    if all(0.09 < p.x < 0.91 and 0.09 < p.y < 0.91 for p in v): break
    far *= 1.05
sc.render.engine = "CYCLES"; sc.cycles.samples = int(samples); sc.cycles.use_denoising = True; sc.cycles.time_limit = 150; sc.cycles.transparent_max_bounces = 32; sc.cycles.device = "CPU"
sc.view_settings.view_transform = "AgX"
try: sc.view_settings.look = "AgX - High Contrast"
except Exception: pass
sc.render.image_settings.file_format = "PNG"; sc.render.filepath = out
bpy.ops.render.render(write_still=True)
"""


def blender() -> Path | None:
    tools = os.environ.get("HARDWARE_SPLICER_TOOLS_DIR")
    for cand in (os.environ.get("HARDWARE_SPLICER_BLENDER"), str(Path(tools) / "blender" / "blender") if tools else None):
        if cand and Path(cand).is_file() and os.access(cand, os.X_OK):
            return Path(cand)
    return None


def render(glb: Path, out: Path, size: tuple[int, int] = (1600, 1100), samples: int = 96, timeout_s: int = 900, y_up: bool = False) -> None:
    exe = blender()
    if exe is None:
        raise FileNotFoundError("Blender is not installed for Hardware Splicer")
    script = out.with_suffix(".scene.py")
    script.write_text(SCENE, encoding="utf-8")
    try:
        run = subprocess.run(["nice", "-n", "12", str(exe), "-b", "--factory-startup", "--python-exit-code", "3", "-P", str(script), "--", str(glb), str(out), str(size[0]), str(size[1]), str(samples), str(int(y_up))],
                             capture_output=True, text=True, timeout=timeout_s)
    finally:
        script.unlink(missing_ok=True)
    if run.returncode != 0 or not out.is_file():
        raise RuntimeError(f"the picture could not be made: {(run.stderr or run.stdout).strip()[-400:]}")


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("glb", type=Path)
    ap.add_argument("out", type=Path)
    ap.add_argument("--size", default="1600x1100")
    ap.add_argument("--samples", type=int, default=96)
    ap.add_argument("--y-up", action="store_true", help="the model stands on its Y axis, as a KiCad board's GLB does")
    ns = ap.parse_args(argv)
    render(ns.glb.resolve(), ns.out.resolve(), tuple(int(v) for v in ns.size.split("x")), ns.samples, y_up=ns.y_up)
    return 0


if __name__ == "__main__":
    sys.exit(main())
