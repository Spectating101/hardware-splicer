"""A machine that moves is looked at in every position its model names: a rod that hits its crank only at the other end passed on 24 Dec 2026."""
from __future__ import annotations

import json
import subprocess

import pytest

from hardware_splicer import assembly_quality as aq, buildability_gate as bg, engineering_toolbelt as tb, machine_model as mm

needs_cad = pytest.mark.skipif(subprocess.run([bg._cad_python(), "-c", "import cadquery, trimesh, manifold3d"], capture_output=True).returncode != 0, reason="no CAD interpreter")


def swing(peg_y=75, rider_in="arm", **more):
    """An arm on a pin, with something riding on it, and a peg that it meets, or does not, once it has swung a quarter turn."""
    return {"name": "swing", "groups": {"arm": {"at": [0, 0, 5]}}, "acts_on_nothing": "a test piece", "moves": ["arm_plate"], "poses": {"shut": {}, "open": {"arm": {"turn": [["z", 90]]}}}, "parts": [
        {"name": "base", "material": "grey", "made": [{"box": [200, 200, 5]}]},
        {"name": "pin", "material": "light", "round": 0, "made": [{"cylinder": [8, 12]}], "at": [0, 0, 5]},
        {"name": "peg", "material": "light", "round": 0, "made": [{"box": [6, 6, 20]}], "at": [0, peg_y, 5]},
        {"name": "arm_plate", "in": "arm", "material": "red", "round": 0, "made": [{"box": [70, 10, 5], "at": [25, 0, 0]}, {"cylinder": [8, 20], "at": [0, 0, -5], "cut": True}]},
        {"name": "rider", "material": "blue", "round": 0, "made": [{"box": [6, 6, 4]}], **({"in": "arm", "at": [55, 0, 5]} if rider_in else {"at": [55, 0, 10]})}], **more}


def made(folder, spec):
    return tb.call("hs_machine_model", {"spec": spec}, folder=folder), next(folder.rglob("assembly.step"), None)


@needs_cad
def test_a_clash_at_the_other_end_is_found_and_said_to_be_there(tmp_path):
    got, step = made(tmp_path / "good", swing())
    assert got["ok"] and got["result"]["fit"]["poses"] == {"shut": {"overlaps": 0, "loose": 0}, "open": {"overlaps": 0, "loose": 0}}, got["problems"]
    assert bg.audit_cad(step.parent)["ok"]
    got, step = made(tmp_path / "bad", swing(peg_y=45))
    assert not got["ok"] and got["result"]["fit"]["overlaps"] == 0  # as drawn there is nothing to see
    said = bg.audit_cad(step.parent)
    assert not said["ok"] and len(said["problems"]) == 1 and 'assembly.step, in the position "open": 1 overlapping solid pair(s): ' in said["problems"][0], said
    assert "arm_plate" in said["problems"][0] and "peg" in said["problems"][0] and said["problems"][0] in got["problems"]


@needs_cad
def test_what_is_left_behind_when_its_support_moves_is_loose_there(tmp_path):
    _, step = made(tmp_path, swing(rider_in=""))
    said = bg.audit_cad(step.parent)["problems"]
    assert len(said) == 1 and 'in the position "open": 1 loose/floating part(s), held where it is drawn and not here: rider' in said[0], said


@needs_cad
def test_a_thing_set_on_another_ones_point_goes_with_it_and_bad_poses_are_refused_in_words(tmp_path):
    spec = {"name": "t", "groups": {"arm": {}}, "poses": {"up": {"arm": {"at": [0, 0, 50]}}}, "parts": [
        {"name": "motor", "part": "stepper", "in": "arm"}, {"name": "pulley", "part": "gt2_pulley", "on": "motor.face", "at": [0, 0, 4], "in": "arm"}, {"name": "foot", "made": [{"box": [9, 9, 9]}], "at": [90, 0, 0]}]}
    _, step = made(tmp_path, spec)
    moved = json.loads(step.with_suffix(".parts.json").read_text())["poses"][0]["moved"]
    assert {n.split("_stand-in")[0] for n in moved} == {"motor", "pulley"} and all(m == [1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1, 50] for m in moved.values())
    for pose, words in (({"up": {"leg": {"at": [0, 0, 1]}}}, "no group or thing called leg"), ({"up": {"arm": {"shift": 3}}}, "give at, turn or both"), ([1], "poses is")):
        got = tb.call("hs_machine_model", {"spec": {**spec, "poses": pose}}, folder=tmp_path)
        assert not got["ok"] and words in " ".join(map(str, [got.get("summary"), *got.get("problems", []), got.get("error")])), got


def _judged(must=True, **declared):
    body = {"body": "machine/arm_plate/plastic", "solid": True, "plain": None, "coloured": True, "faces": 40, "size_mm": [1, 1, 1]}
    said = {"parts": [{"name": "arm_plate", "label": "arm_plate"}], "moves": ["arm_plate"], "acts_on_nothing": "a test piece", **declared}
    return aq.judge([{"file": "assembly.step", "bodies": [body]}], [], said, must_declare=must)


def test_what_moves_must_be_shown_at_both_ends_and_an_old_design_is_told_what_to_write():
    old = _judged()  # a .parts.json from before there were poses
    assert not old["ok"] and len(old["failures"]) == 1
    for words in ("arm_plate moves", "only one position", '"poses": {"<the other end>": {"arm_plate": {"at"', "hs_machine_model", '"one_pose": {"arm_plate": "why"}'):
        assert words in old["failures"][0]
    assert _judged(poses=[{"name": "open", "moved": {"arm_plate": [0] * 12}}])["ok"]
    assert not _judged(poses=[{"name": "open", "moved": {"peg": [0] * 12}}])["ok"]
    round_ = _judged(one_pose={"arm_plate": "it is a disc on its own axis"})
    assert round_["ok"] and "because it is a disc" in round_["notes"][-1]
    assert not _judged(one_pose={"arm_plate": " "})["ok"]
    assert _judged(must=False)["ok"] and "only one position" in _judged(must=False)["unsure"][-1]  # asked outside a job, it only says so
    assert mm.one_position({"moves": ["fan"], "poses": [{"moved": {"fan_stand-in-2": []}}], "parts": [{"name": "fan", "label": "fan_stand-in"}]}) == []


@needs_cad
def test_every_loose_piece_is_told_in_one_run(tmp_path):
    """One at a time cost a designer a run of up to a minute for each (24 Dec 2026)."""
    apart = [{"box": [10, 10, 5]}, {"box": [10, 10, 5], "at": [40, 0, 0]}]
    spec = {"name": "bits", "acts_on_nothing": "a test piece", "parts": [{"name": "feet", "made": apart}, {"name": "base", "made": [{"box": [200, 200, 5]}]}, {"name": "tape", "made": apart}]}
    got, _ = made(tmp_path, spec)
    assert not got["ok"] and "2 things that cannot be drawn" in str(got) and "feet" in str(got) and "tape" in str(got)
