"""HS-ARM-A's build closes its own design loop: one-piece printable parts, held loads, swept joint limits."""
from __future__ import annotations

import json
import math
import shutil
import subprocess
import xml.etree.ElementTree as ET
from pathlib import Path

import pytest

from hardware_splicer.digital_project import native_python

ROOT = Path(__file__).resolve().parents[1]
PROJECT = ROOT / "projects" / "hs-arm-a"


@pytest.fixture(scope="module")
def built(tmp_path_factory):
    python = native_python()
    probe = subprocess.run([python, "-c", "import cadquery, trimesh"], capture_output=True)
    if probe.returncode:
        pytest.skip("native CAD interpreter lacks cadquery or trimesh")
    out = tmp_path_factory.mktemp("arm")
    shutil.copy(PROJECT / "joint_limits.json", out / "joint_limits.json")
    subprocess.run([python, "-I", str(PROJECT / "build_arm.py"), "--out", str(out)], check=True, capture_output=True, timeout=600)
    return out


def test_every_printed_part_is_one_valid_body_that_fits_the_bed(built) -> None:
    parts = json.loads((built / "verification.json").read_text())["parts"]
    assert set(parts) == {"base_housing", "turntable", "upper_arm", "forearm", "wrist", "gripper_base", "gripper_jaw"}
    for name, part in parts.items():
        assert part["single_body"] and part["valid_solid"] and part["fits_bed"], name
        assert (built / "print" / f"{name}.stl").is_file() and (built / "print" / f"{name}.step").is_file()


def test_pitch_joints_hold_the_payload_within_half_of_stall(built) -> None:
    v = json.loads((built / "verification.json").read_text())
    assert set(v["static_torque"]) == {"shoulder", "elbow", "wrist_pitch"}
    assert all(t["pass"] and t["stall_share"] <= 0.5 for t in v["static_torque"].values())
    assert v["reach_mm"]["tool_from_yaw_axis"] >= 300
    # the turntable ring exists because the horn alone could not carry the overturning moment
    assert v["base_yaw_overturning"]["ratio_if_horn_carried_it"] > 1
    assert v["tip_over"]["free_standing_stable"] is False  # the README says to clamp the base


def test_urdf_limits_are_the_swept_ones(built) -> None:
    limits = json.loads((PROJECT / "joint_limits.json").read_text())
    root = ET.parse(built / "urdf" / "hs_arm_a.urdf").getroot()
    for joint in root.findall("joint"):
        lo, hi = limits[joint.get("name")]
        lim = joint.find("limit")
        assert float(lim.get("lower")) == pytest.approx(math.radians(lo), abs=1e-4)
        assert float(lim.get("upper")) == pytest.approx(math.radians(hi), abs=1e-4)


def test_committed_sweep_found_no_clash_inside_the_limits() -> None:
    sweep = json.loads((PROJECT / "motion_sweep.json").read_text())
    assert len(sweep["sweeps"]) == 6 and all(s["clash_steps"] == 0 for s in sweep["sweeps"])


@pytest.fixture(scope="module")
def built_rev_b(tmp_path_factory):
    python = native_python()
    if subprocess.run([python, "-c", "import cadquery, trimesh"], capture_output=True).returncode:
        pytest.skip("native CAD interpreter lacks cadquery or trimesh")
    out = tmp_path_factory.mktemp("arm_b")
    shutil.copy(PROJECT / "joint_limits.json", out / "joint_limits.json")
    subprocess.run([python, "-I", str(PROJECT / "build_arm.py"), "--servo", "sts3215", "--out", str(out)], check=True,
                   capture_output=True, timeout=600)
    return out


def test_rev_b_is_built_around_the_measured_sts3215_and_reports_its_shoulder_honestly(built_rev_b) -> None:
    v = json.loads((built_rev_b / "verification.json").read_text())
    assert v["servo_geometry"]["body_mm"] == [45.4, 24.8, 35.4] and v["servo_geometry"]["horn_offset_mm"] == 12.5
    assert v["servo_geometry"]["cheek_boss_mm"] == {"horn_side": 3.0, "idler_side": 4.0}
    assert all(p["single_body"] and p["valid_solid"] and p["fits_bed"] for p in v["parts"].values())
    t = v["static_torque"]
    assert t["elbow"]["pass"] and t["wrist_pitch"]["pass"]
    assert not t["shoulder"]["pass"] and 0.5 < t["shoulder"]["stall_share"] < 0.8  # over HS's rule, under SO-101's practice
    assert v["reach_mm"]["tool_from_yaw_axis"] >= 300


def test_rev_b_cuts_every_servo_screw_into_the_part_that_holds_or_is_driven_by_it(built_rev_b) -> None:
    cuts = json.loads((built_rev_b / "verification.json").read_text())["fasteners"]["cut_mm3"]
    driven = {"base_yaw": "turntable", "shoulder": "upper_arm", "elbow": "forearm", "wrist_pitch": "wrist",
              "wrist_roll": "gripper_base", "gripper": "gripper_jaw"}
    holder = {"base_yaw": "base_housing", "shoulder": "turntable", "elbow": "upper_arm", "wrist_pitch": "forearm",
              "wrist_roll": "wrist", "gripper": "gripper_base"}
    for joint in driven:
        assert set(cuts[f"{joint}:horn"]) == {driven[joint]}, joint
        assert set(cuts[f"{joint}:body"]) == {holder[joint]}, joint
    for joint in ("shoulder", "elbow", "wrist_pitch", "gripper"):
        assert set(cuts[f"{joint}:idler"]) == {driven[joint]}
    assert "base_yaw:idler" not in cuts and "wrist_roll:idler" not in cuts


def test_committed_rev_b_sweep_is_clash_free_over_rev_a_ranges_and_cheaper() -> None:
    sweep = json.loads((PROJECT / "rev-b" / "motion_sweep.json").read_text())
    assert len(sweep["sweeps"]) == 6 and all(s["clash_steps"] == 0 for s in sweep["sweeps"])
    bom_a = json.loads((PROJECT / "BOM.json").read_text())
    bom_b = json.loads((PROJECT / "rev-b" / "BOM.json").read_text())
    assert bom_b["total"] < bom_a["total"] / 5


def test_committed_leader_matches_rev_b_kinematics_and_claims_no_torque() -> None:
    leader = json.loads((PROJECT / "leader" / "verification.json").read_text())
    follower = json.loads((PROJECT / "rev-b" / "verification.json").read_text())
    assert leader["role"] == "leader"
    assert leader["servo_geometry"]["body_mm"] == follower["servo_geometry"]["body_mm"]
    assert leader["reach_mm"]["tool_height_mm"] != follower["reach_mm"]["tool_height_mm"]  # the tool point is the handle
    assert leader["servos"] == {"base_yaw": "STS3215-C044", "shoulder": "STS3215-C001", "elbow": "STS3215-C044",
                                "wrist_pitch": "STS3215-C046", "wrist_roll": "STS3215-C046", "gripper": "STS3215-C046"}
    assert all(t["pass"] is None for t in leader["static_torque"].values())  # moved by hand with torque off
    assert all(p["single_body"] and p["valid_solid"] and p["fits_bed"] for p in leader["parts"].values())
    assert leader["parts"]["gripper_base"]["bbox_mm"][2] > follower["parts"]["gripper_base"]["bbox_mm"][2]  # the handle
    sweep = json.loads((PROJECT / "leader" / "motion_sweep.json").read_text())
    assert len(sweep["sweeps"]) == 6 and all(s["clash_steps"] == 0 for s in sweep["sweeps"])
    urdf = ET.parse(PROJECT / "leader" / "urdf" / "hs_arm_a_rev_b_leader.urdf").getroot()
    follower_urdf = ET.parse(PROJECT / "rev-b" / "urdf" / "hs_arm_a_rev_b.urdf").getroot()
    origins = lambda root: {j.get("name"): j.find("origin").get("xyz") for j in root.findall("joint") if j.get("name") != "gripper"}
    assert origins(urdf) == origins(follower_urdf)  # same joint frames: leader angles drive the follower one to one
    bom = json.loads((PROJECT / "leader" / "BOM.json").read_text())
    assert sum(l["qty"] for l in bom["lines"] if "STS3215" in l["item"]) == 6


_ON_ONE_FACE = """
import json, sys
import cadquery as cq
from OCP.BRepBuilderAPI import BRepBuilderAPI_MakeVertex
from OCP.BRepExtrema import BRepExtrema_DistShapeShape
from OCP.gp import gp_Pnt
out = sys.argv[1]
doc = json.load(open(out + "/fea/load_cases.json"))
report = []
for case in doc["cases"]:
    shape = cq.importers.importStep(out + "/" + case["step"]).val()
    for kind in ("clamp_at", "load_at"):
        for pt in case[kind]:
            vertex = BRepBuilderAPI_MakeVertex(gp_Pnt(*pt)).Vertex()
            faces = [i for i, f in enumerate(shape.Faces()) if BRepExtrema_DistShapeShape(vertex, f.wrapped).Value() < 0.05]
            report.append([case["part"], kind, pt, faces])
print(json.dumps(report))
"""


def _points_on_faces(out: Path) -> list:
    run = subprocess.run([native_python(), "-I", "-c", _ON_ONE_FACE, str(out)], check=True, capture_output=True, text=True, timeout=600)
    return json.loads(run.stdout)


@pytest.mark.parametrize("which", ["built", "built_rev_b"])
def test_the_build_writes_stall_load_cases_whose_points_each_sit_on_one_face(which, request) -> None:
    out = request.getfixturevalue(which)
    doc = json.loads((out / "fea" / "load_cases.json").read_text())
    parts = json.loads((out / "verification.json").read_text())["parts"]
    assert {c["part"] for c in doc["cases"]} == set(parts) and doc["skipped"] == []
    for case in doc["cases"]:
        assert ("effort_nm" in case) != ("force_n" in case), case["part"]
        assert case["clamp_at"] and case["load_at"]
    jaw = next(c for c in doc["cases"] if c["part"] == "gripper_jaw")
    assert jaw["force_n"][2] == pytest.approx(jaw["stall_nm"] * 1000 / jaw["lever_mm"], rel=1e-3)
    off_face = [r for r in _points_on_faces(out) if len(r[3]) != 1]
    assert off_face == []  # a point off every face, or on an edge between two, would pick the wrong face
    committed = PROJECT / ("rev-b" if which == "built_rev_b" else "") / "fea" / "load_cases.json"
    assert json.loads(committed.read_text()) == doc


def test_the_leader_has_no_stall_cases_because_it_runs_with_torque_off() -> None:
    doc = json.loads((PROJECT / "leader" / "fea" / "load_cases.json").read_text())
    assert doc["cases"] == [] and "torque off" in doc["skipped"][0]["why"]
