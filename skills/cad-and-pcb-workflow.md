# CAD, Electronics & Verification Workflow (HS Live Bench)

You have full real engineering tools in `/hs/bin`: `cad-python` (CadQuery, `trimesh`, `gmsh`, `ezdxf`), `blender`, `kicad-cli`, `ngspice`, `arduino-cli`, `avr-harness` (`simavr`), `qemu-system-riscv32`, `freerouting`, `prusa-slicer`, and `hs-job` / `hs-ask`.

## Core loop (do not downgrade to hand-waving)
1. **Salvage & constraints first:** Check donor hazards and real mechanical/electrical limits (`hs-job use hs_splice_map ...` or `hs-ask map "<model>"`). Never open/cut lithium cells or work on live mains.
2. **Real parametric CAD:** Write one parametric script (`design/cad/build.py`) driven by explicit dimensions (`sizes.json` where used) so one changed number regenerates STEP, GLB, drawings, and clearances cleanly.
3. **The model a person looks into:** read `/hs/skills/hs/device-inside-model.md` before you draw the final model: named bodies with a source each, real heights and materials, leads only where they are known.
4. **Visual quality:** Render `.glb` / `.step` via headless Blender (see `/hs/skills/hs/blender-studio-render.md`) and inspect the images before showing the user.
5. **Strict structured JSON — never rely on prose parsing:**
   - In `design/machine.json`, write explicit structured `connections` (`from`, `to`, optional `through`) and explicit BOM fields (`critical: true|false`, `commodity: true|false`, `origin: "salvaged"|"used"|"new"`, verified shop URL or `"estimate"`).
   - Never hide unverified assumptions in prose; list the top 3 real-world failure risks and their cheapest physical test under `## What can still go wrong`.
6. **Real checks, not self-grading:**
   - Electronics: run `kicad-cli` ERC/DRC + `hs-job use hs_review_kicad_schematic ...` / `hs-job check wiring`.
   - Firmware: compile with `arduino-cli` and verify real behavior in `simavr` (`hs-ask check`). Never comment out code or add bench-only shortcuts.
   - Independent review: finish with `hs-ask look-over` so a fresh reader checks your design and shop pages.
