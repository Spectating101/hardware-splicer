"""The drawing kit a worker uses for a device inside and out (skills/inside_model): what it writes is what the 3D view reads."""
import json
import os
import re
import struct
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
CAD = next((p for p in (os.environ.get("HARDWARE_SPLICER_CAD_PYTHON"), Path.home() / ".local/share/hardware-splicer/tools/cad-venv/bin/python") if p and Path(p).is_file()), None)
needs_cad = pytest.mark.skipif(CAD is None, reason="HS's CAD Python is not installed here")
SCRIPT = """
import sys; sys.path.insert(0, sys.argv[1])
from kit import *
import numpy as np, art, parts
p = Plan(down=True); board = [(0, 0), (40, 0), (40, 20), (0, 20)]
unit("Main board", "Carries it all", "drawn for a test", 2, "main_board"); put("Main board", p.poly(board, 0, .8), "solder_mask", p.lay("board", 0, 0, 40, 20))
unit("Small parts", "", "assumed", 2, "main_board"); parts.small_parts(p, "Small parts", board, [(20, 2, 38, 18)], .8, tries=60)
unit("Metal lid", "Keeps noise in", "seen on a photograph", 1, "main_board", True); parts.shield(p, "Metal lid", [(21, 3), (37, 3), (37, 17), (21, 17)], .8, 2.2)
unit("Ribbon", "", "seen on a photograph", 1, "screen", runs=[{"is": "data", "from": "screen", "to": "main_board", "at": p.way((0, 25, 1), (10, 10, 1))}])
put("Ribbon", p.band([(5, 30), (5, 12), (12, 8)], 3, .9, 1.0), "flex")
one = dict(UNITS); far = np.eye(4); far[:3, 3] = 0, 60, 0; turn = np.array([[-1, 0, 0, 0], [0, -1, 0, 0], [0, 0, 1, 90], [0, 0, 0, 1.]])
export(sys.argv[2], [(", a", np.eye(4), one), (", b", far, one), (", c", turn, one)], {"board": art.board(40, 20, 8, board, [], [(5, 5, 4)], [], [("MAIN", 8, 3, 1, 0)])}, "Test", extras={"says": "test"})
"""


@pytest.fixture(scope="module")
def drawn(tmp_path_factory):
    at = tmp_path_factory.mktemp("inside")
    (at / "draw.py").write_text(SCRIPT, encoding="utf-8")
    env = {k: v for k, v in os.environ.items() if k != "PYTHONPATH"}
    done = subprocess.run([str(CAD), "-B", str(at / "draw.py"), str(ROOT / "skills/inside_model"), str(at / "m.glb")], capture_output=True, text=True, timeout=240, env=env)
    assert done.returncode == 0, done.stderr[-2000:]
    data = (at / "m.glb").read_bytes()
    size = struct.unpack_from("<I", data, 12)[0]
    return json.loads(data[20:20 + size]), data


@needs_cad
def test_every_body_says_what_it_is_and_where_that_is_from(drawn):
    nodes = drawn[0]["nodes"]
    assert [n["name"] for n in nodes][:4] == ["Main board, a", "Small parts, a", "Metal lid, a", "Ribbon, a"]
    assert all(n["extras"]["source"] for n in nodes)
    lid = next(n for n in nodes if n["name"] == "Metal lid, a")["extras"]
    assert (lid["cover"], lid["layer"], lid["module"], lid["axis"]) == (True, 1, "main_board", [0, 1, 0])
    assert next(n for n in nodes if n["name"] == "Ribbon, a")["extras"]["runs"][0]["at"] == [[0, 0.001, 0.025], [0.01, 0.001, 0.01]]


@needs_cad
def test_the_same_body_in_three_places_is_stored_once(drawn):
    model, data = drawn
    first = [p for m in model["meshes"][:4] for p in m["primitives"]]
    third = [p for m in model["meshes"][8:12] for p in m["primitives"]]
    assert [p["attributes"] for p in first] == [p["attributes"] for p in third]
    assert len(data) < 400_000


@needs_cad
def test_a_turned_body_stands_where_it_was_put(drawn):
    a, b, c = (next(n for n in drawn[0]["nodes"] if n["name"] == f"Main board, {k}") for k in "abc")
    assert a["translation"] == pytest.approx([0.02, 0.0004, 0.01]) and b["translation"] == pytest.approx([0.02, 0.0004, -0.05])
    assert c["translation"] == pytest.approx([-0.02, 0.0904, -0.01])
    assert a["rotation"] != c["rotation"]


def test_the_skill_and_the_pieces_lie_where_a_worker_finds_them():
    says = (ROOT / "skills/device-inside-model.md").read_text(encoding="utf-8")
    kit = (ROOT / "skills/inside_model/parts.py").read_text(encoding="utf-8")
    for name in ("shield", "plug", "chip", "small_parts"):
        assert f"`parts.{name}`" in says and f"def {name}(" in kit
    assert "device-inside-model.md" in (ROOT / "skills/cad-and-pcb-workflow.md").read_text(encoding="utf-8")


@needs_cad
def test_a_body_may_say_what_glows_and_a_finished_model_can_be_told_more(tmp_path):
    script = tmp_path / "glow.py"
    script.write_text("""import sys; sys.path.insert(0, sys.argv[1])
from kit import *; import kit
unit("Chip", "Thinks", "assumed", 1, glow={"touches": ["Board"], "kind": "power"}); put("Chip", box(0, 0, 0, 4, 4, 1, 0), "black")
export("a.glb", [(", a", np.eye(4), dict(UNITS))], {}, "One", extras={"says": "one"}); kit.told("a.glb", "b.glb", {"stage": "somewhere", "figures": {"v": {"is": 5, "from": "a test"}}})
""", encoding="utf-8")
    env = {k: v for k, v in os.environ.items() if k != "PYTHONPATH"}
    done = subprocess.run([str(CAD), "-B", str(script), str(ROOT / "skills/inside_model")], cwd=tmp_path, capture_output=True, text=True, timeout=240, env=env)
    assert done.returncode == 0, done.stderr[-2000:]

    def read(name):
        raw = (tmp_path / name).read_bytes()
        size = struct.unpack_from("<I", raw, 12)[0]
        assert struct.unpack_from("<I", raw, 8)[0] == len(raw)
        return json.loads(raw[20:20 + size]), raw[20 + size:]
    (first, data), (told, same) = read("a.glb"), read("b.glb")
    assert first["nodes"][0]["extras"]["glow"]["touches"] == ["Board, a"]
    assert told["asset"]["extras"] == {"says": "one", "stage": "somewhere", "figures": {"v": {"is": 5, "from": "a test"}}}
    assert data == same


def test_the_skill_for_the_running_view_names_what_is_there():
    says = (ROOT / "skills/running-view.md").read_text(encoding="utf-8")
    kit = ROOT / "apps/splice-ui/src/running/kit"
    assert all((kit / name).is_file() for name in re.findall(r"^- `(\w+\.js)`", says, re.M))
    scenes = (kit.parent / "show.js").read_text(encoding="utf-8")
    assert all(f'"{name}"' in scenes for name in ("test-box", "slim-deck", "flying-light"))
    assert "running-view.md" in (ROOT / "skills/device-inside-model.md").read_text(encoding="utf-8")
