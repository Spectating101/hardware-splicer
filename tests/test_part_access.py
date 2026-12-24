"""Room for a plug, a finger and a screwdriver. The geometry needs the CAD interpreter."""
import json
import os
import subprocess
from pathlib import Path

import pytest

from hardware_splicer import assembly_quality as aq, buildability_gate as gate, part_access as pa, part_models

SRC = Path(pa.__file__).resolve().parent


def test_every_board_and_button_hs_draws_says_what_has_to_get_at_it():
    points = {"usb": [22, 0, 3], "jack": [0, 0, 8], "cap": [0, 0, 5]}
    for kind in ("arduino_uno", "arduino_nano", "arduino_pro_micro", "esp32_devkit", "barrel_jack", "push_button", "emergency_stop", "screw"):
        assert kind in part_models.KINDS
        got = pa.rooms(kind, part_models.KINDS[kind]["defaults"], points)
        assert got and all(r["to"] in pa.SIDES and r["reach"] > 10 for r in got), kind
    assert pa.rooms("rod", {}, {}) == []


def test_a_room_declared_wrongly_is_refused_with_the_form():
    good = {"for": "plug", "what": "its plug", "at": [0, 0, 5], "to": "+x", "size": [10, 6], "reach": 20}
    assert pa.declared(good, "board")[0]["name"] == "room1"
    for bad in ({**good, "to": "left"}, {**good, "size": [0, 6]}, {**good, "reach": 0}, "x"):
        with pytest.raises(ValueError, match="size: \\[width, height\\]"):
            pa.declared(bad, "board")


def test_an_overlap_as_drawn_is_told_once():
    pair = {"a": "m/a/x", "b": "m/b/y", "kind": "overlap", "overlap_mm3": 40.0}
    new = {**pair, "b": "m/c/z"}
    data = {"fit": {"pairs": [pair]}, "poses": [{"name": "shut", "parts": [], "fit": {"pairs": [pair], "loose_parts": []}}, {"name": "open", "parts": [], "fit": {"pairs": [pair, new], "loose_parts": []}}]}
    got = gate.pose_problems(data, "assembly.step")
    assert len(got) == 1 and '"open"' in got[0] and "1 overlapping solid pair" in got[0] and "c/z" in got[0]


CAD = gate._cad_python()
needs_cad = pytest.mark.skipif(subprocess.run([CAD, "-c", "import cadquery"], capture_output=True).returncode != 0, reason="CAD interpreter missing")


def build(tmp_path, *parts, **more):
    (tmp_path / "spec.json").write_text(json.dumps({"name": "x", "acts_on_nothing": "a test", "parts": list(parts), **more}))
    run = subprocess.run([CAD, "-m", "hardware_splicer.machine_model", "--spec", str(tmp_path / "spec.json"), "--out", str(tmp_path / "assembly.step"), "--root", str(tmp_path)],
                         capture_output=True, text=True, env={**os.environ, "PYTHONPATH": str(SRC.parent)})
    assert (tmp_path / "assembly.parts.json").is_file(), run.stdout + run.stderr
    return json.loads((tmp_path / "assembly.parts.json").read_text())


BOARD = {"name": "pro micro", "part": "arduino_pro_micro", "at": [0, 0, 10]}
WALL = {"name": "back foot", "at": [28, 0, 0], "made": [{"box": [6, 60, 40]}], "material": "#a9814f"}


@needs_cad
def test_a_socket_that_looks_at_a_wall(tmp_path):
    got = build(tmp_path, BOARD, WALL)
    said = got["room_asked"]
    assert not got["no_room"] and len(said) == 1 and "micro-USB plug needs 20 mm" in said[0] and "back_foot is 6." in said[0] and "towards +x" in said[0]
    bodies = [{"file": "assembly.step", "bodies": []}]
    asked = aq.judge(bodies, [], got)
    assert not any("plug" in f for f in asked["failures"]) and any("micro-USB" in u for u in asked["unsure"]), "it may have been programmed before the lid went on"
    used = aq.judge(bodies, [], {**got, "plugged_in": True})
    assert any("micro-USB" in f and "over that socket" in f for f in used["failures"])
    got = build(tmp_path, BOARD, WALL, not_used={"pro micro.usb": "programmed before it goes in"})
    assert got["room_asked"] == [] and "programmed before" in got["room_notes"][0]
    turned = {**BOARD, "turn": [["z", 90]]}
    assert build(tmp_path, turned, WALL)["room_asked"] == []
    plug = {"name": "usb plug", "at": [28, 0, 10], "made": [{"box": [18, 10, 6]}], "material": "#222222"}
    assert build(tmp_path, BOARD, plug)["room_asked"] == [], "the plug itself is what the room is for"


@needs_cad
def test_a_button_under_a_shelf_is_a_fault_and_a_covered_screw_is_only_told(tmp_path):
    shelf = {"name": "shelf", "at": [0, 0, 20], "made": [{"box": [80, 80, 4]}], "material": "#a9814f"}
    got = build(tmp_path, {"name": "start", "part": "push_button", "at": [0, 0, 0]}, {"name": "bolt", "part": "screw", "at": [30, 0, 0]}, shelf)
    assert len(got["no_room"]) == 1 and got["no_room"][0].startswith("start") and "a finger" in got["no_room"][0]
    assert len(got["room_notes"]) == 1 and "only before that goes on" in got["room_notes"][0]
