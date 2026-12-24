"""Parts of an assembly turned and slid through their travel, on shapes whose first contact is worked out by hand."""
from __future__ import annotations

import json
import subprocess

import pytest

from hardware_splicer.digital_project import native_python

# A bar 100 x 10 x 4 mm on an axle 40 mm above a table. Turned by t, its lower corner stands 50 sin t + 2 cos t under the axle: it meets
# the table when that is 40, at t = 50.8 degrees. A block 20 mm to the side of a sledge that slides 0 to 50 mm meets it at 20 mm.
BUILD = """
import sys, trimesh
def box(size, at):
    m = trimesh.creation.box(extents=size); m.apply_translation(at); return m
s = trimesh.Scene()
parts = {"table": box([200, 40, 10], [0, 0, -5]), "bar": box([100, 10, 4], [0, 0, 40]), "post": box([6, 6, 60], [0, 20, 30]), "pin": trimesh.creation.cylinder(radius=1.5, height=40, sections=32),
         "sledge": box([10, 10, 10], [-60, 60, 5]), "block": box([10, 10, 10], [-30, 60, 5])}
parts["pin"].apply_transform(trimesh.transformations.rotation_matrix(1.5707963, [1, 0, 0])); parts["pin"].apply_translation([0, 8, 40])
if sys.argv[2] == "glb":
    for m in parts.values():   # glTF: metres, y up
        m.apply_transform([[.001, 0, 0, 0], [0, 0, .001, 0], [0, -.001, 0, 0], [0, 0, 0, 1]])
for n, m in parts.items(): s.add_geometry(m, node_name=n, geom_name=n)
s.export(sys.argv[1])
"""


@pytest.fixture(scope="module")
def model(tmp_path_factory):
    python = native_python()
    if subprocess.run([python, "-c", "import trimesh, manifold3d, scipy"], capture_output=True).returncode:
        pytest.skip("needs the native CAD interpreter")
    path = tmp_path_factory.mktemp("travel") / "bench.glb"
    subprocess.run([python, "-c", BUILD, str(path), "glb"], check=True)
    return path


def run(model, **spec):
    from hardware_splicer import engineering_toolbelt as tb
    return tb._native_function("assembly_travel", "check", {"model": str(model), **spec})


TILT = {"name": "tilt", "parts": ["bar", "pin"], "axis": [0, 1, 0], "through": [0, 0, 40], "from": -60, "to": 60}


def test_a_bar_meets_the_table_at_the_angle_worked_out(model):
    res = run(model, moves=[TILT], steps=61)
    row = res["travel"][0]
    assert not res["ok"] and row["clear"] == [-50, 50]
    assert row["touching"] == ["bar and table"] or row["touching"] == ["table and bar"]
    assert run(model, moves=[{**TILT, "from": -50, "to": 50}], steps=21)["ok"]


def test_a_sledge_and_a_carried_move(model):
    slide = {"name": "slide", "parts": ["sledge"], "axis": [1, 0, 0], "from": 0, "to": 50, "slides": True}
    row = run(model, moves=[slide], steps=51)["travel"][0]
    assert row["unit"] == ["mm"] and row["clear"] == [0, 20]
    # carried by a table that turns half round, the bar still meets only what it met before
    turn = {"name": "turn", "parts": ["table", "post"], "axis": [0, 0, 1], "through": [0, 0, 0], "from": 0, "to": 20}
    both = run(model, moves=[turn, {**TILT, "on": "turn", "to": 55}], steps=24)
    assert both["moving"] == {"turn": 2, "tilt": 2}
    assert [r["clash_positions"] > 0 for r in both["travel"]] == [False, True]


@pytest.mark.parametrize("bad, says", [({"parts": ["wheel"]}, "no part is called"), ({"from": 10}, "0 lies between"), ({"on": "tilt"}, "carries itself"), ({"axis": [0, 0, 0]}, "no direction")])
def test_refuses_a_move_that_makes_no_sense(model, bad, says):
    with pytest.raises(RuntimeError, match=says):
        run(model, moves=[{**TILT, **bad}])


def test_the_tool_answers_in_plain_words(model, monkeypatch):
    from hardware_splicer import engineering_toolbelt as tb
    monkeypatch.setenv("HARDWARE_SPLICER_WORKSPACE", str(model.parent))
    res = tb._travel_check({"model": "bench.glb", "moves": [TILT], "steps": 25}, None)
    assert not res["ok"] and "clear from -50 to 50 degrees" in res["problems"][0]
    json.dumps(res)
