"""Fit check of an outside STEP assembly: names from the STEP tree, exact overlaps, loose parts, masses."""
import json
import os
import subprocess
from pathlib import Path

import pytest

SRC = Path(__file__).resolve().parents[1] / "src"
DEMO = Path(__file__).resolve().parent / "fixtures" / "step_fit" / "overlap_demo.step"


def _native():
    py = os.environ.get("HARDWARE_SPLICER_DIGITAL_PYTHON")
    if not py or not Path(py).is_file():
        pytest.skip("needs HARDWARE_SPLICER_DIGITAL_PYTHON (CadQuery, trimesh, manifold3d)")


def test_a_step_assembly_reports_its_overlaps_loose_part_and_mass():
    # The fixture (made with CadQuery): a 40x30x5 plate, a 10x10x20 servo sunk 1.5 mm into it, an 8 mm bracket
    # overlapping the servo by 5x8x8 mm, and a hub in a sub-assembly floating 25 mm above everything.
    _native()
    from hardware_splicer import engineering_toolbelt as tb

    env = tb.call("hs_step_fit", {"step": str(DEMO), "density_g_cm3": {"*": 1.24}})
    res = env["result"]
    assert [p["part"] for p in res["parts"]] == ["demo/base_plate", "demo/servo", "demo/bracket", "demo/arm/hub"]
    overlaps = {frozenset((p["a"], p["b"])): p["overlap_mm3"] for p in res["fit"]["pairs"] if p["kind"] == "overlap"}
    assert overlaps[frozenset(("demo/bracket", "demo/servo"))] == pytest.approx(320, rel=0.01)
    assert overlaps[frozenset(("demo/servo", "demo/base_plate"))] == pytest.approx(150, rel=0.01)
    assert res["fit"]["loose_parts"] == ["demo/arm/hub"]
    assert res["summary"]["mass_g"] == pytest.approx((6000 + 2000 + 512 + 113.1) / 1000 * 1.24, abs=0.1)
    assert not env["ok"] or env["problems"]  # overlaps are reported as problems


COLOURED = """
import json, sys
import cadquery as cq
import trimesh
from hardware_splicer import step_fit
box = cq.Workplane().box(10, 10, 10)
demo = cq.Assembly(name="demo")
demo.add(box, name="case", color=cq.Color(0.5, 0.25, 0.0))
demo.add(box, name="m3_screw", loc=cq.Location((20, 0, 0)), color=cq.Color(1.0, 1.0, 1.0))
demo.add(box, name="top_screen", loc=cq.Location((40, 0, 0)), color=cq.Color(0.0, 0.0, 0.0))
demo.save(sys.argv[1])
step_fit.write_glb(sys.argv[1], sys.argv[2])
step_fit.write_glb(sys.argv[3], sys.argv[4])
rows = {}
for path in (sys.argv[2], sys.argv[4]):
    for name, mesh in trimesh.load(path).geometry.items():
        m = getattr(mesh.visual, "material", None)
        rows[name] = [getattr(m, "name", None), [int(v) for v in m.baseColorFactor] if getattr(m, "baseColorFactor", None) is not None else None, getattr(m, "metallicFactor", None)]
print(json.dumps(rows))
"""


def test_a_parts_own_colour_and_shine_reach_the_3d_view(tmp_path):
    _native()
    run = subprocess.run([os.environ["HARDWARE_SPLICER_DIGITAL_PYTHON"], "-c", COLOURED, str(tmp_path / "c.step"), str(tmp_path / "c.glb"), str(DEMO), str(tmp_path / "plain.glb")],
                         capture_output=True, text=True, timeout=300, env={**os.environ, "PYTHONPATH": str(SRC)})
    assert run.returncode == 0, run.stderr[-800:]
    rows = json.loads(run.stdout.strip().splitlines()[-1])
    case, screw, screen, plate = (rows[n] for n in ("demo/case", "demo/m3_screw", "demo/top_screen", "demo/base_plate"))
    assert [case[0], screw[0], screen[0]] == ["hs-part-plastic", "hs-part-metal", "hs-part-screen"] and screw[2] == 1.0
    assert case[1] == pytest.approx([55, 13, 0, 255], abs=2)  # a GLB holds linear light: sRGB 0.5 is 0.214 and 0.25 is 0.051
    assert not str(plate[0] or "").startswith("hs-part-")  # a file that gives no colour is left to the page's own
