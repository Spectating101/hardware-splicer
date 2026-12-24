# Blender 5.2 Headless Studio Render Skill

Use `blender` (headless Blender 5.2 is on PATH inside `/hs/bin`) to turn any exported `.glb` or `.stl` assembly into clean, high-contrast studio pictures and exploded views before showing the user.

## Fast recipe (CPU-safe, deterministic, works headless)
1. Export your parametric CadQuery / build123d assembly to `.glb` (preserving per-part names and source colors) or `.stl`.
2. Run `blender -b --factory-startup --python render_views.py -- design/assembly.glb design/pictures` using a script that:
   - Clears default cube/light/camera, sets `scene.render.engine = 'BLENDER_EEVEE_NEXT'` (fallback `'CYCLES'` with `cycles.samples = 32`, `use_denoising = True` if GPU/EGL is absent in headless container).
   - Imports GLB via `bpy.ops.import_scene.gltf(filepath=...)` (or `bpy.ops.wm.stl_import`).
   - Computes world-space bounding box of all imported meshes, centers the target at origin, places a neutral matte studio backdrop/shadow catcher (`Roughness = 0.85`), and adds a 3-point softbox rig (key 45° top-front-right, cool fill left, subtle rim behind).
   - Frames the camera automatically to fill ~75% of a `1280x960` frame (`lens = 50 mm`) and renders:
     - `hero_iso.png` (3/4 hero angle)
     - `front_detail.png` (ports/controls/interfaces)
     - `exploded.png` (shift non-base parts outward along assembly axes by `0.35 * bbox_diag` so internal salvage parts and fasteners are clearly legible).
   - Inspect every saved PNG (check for clipping, black frames, or camera-inside-wall) before calling the render done.

## Rules
- Never fabricate details in Blender that do not exist in the STEP/CAD model — Blender renders the real exported CAD geometry.
- Keep renders as "Computer picture. Nothing has been built."
