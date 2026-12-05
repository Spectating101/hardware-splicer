"""Tests for arm_kinematics URDF/sweep parsing and bench API route."""
from __future__ import annotations

import json
import struct
import xml.etree.ElementTree as ET
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from hardware_splicer import bench_api
from hardware_splicer.arm_kinematics import LINK_PARTS, REVS, read_kinematics
from hardware_splicer.state_paths import repo_root

GLBS = {
    "A": "projects/hs-arm-a/cad/HS_ARM_A_ASSEMBLY.glb",
    "B": "projects/hs-arm-a/rev-b/cad/HS_ARM_A_REV_B_ASSEMBLY.glb",
}


def _client() -> TestClient:
    app = FastAPI()
    app.include_router(bench_api.create_bench_router())
    return TestClient(app)


def _glb_node_names(path: Path) -> set[str]:
    data = path.read_bytes()
    magic, _version, _length = struct.unpack_from("<4sII", data, 0)
    assert magic == b"glTF"
    chunk_len, chunk_type = struct.unpack_from("<I4s", data, 12)
    assert chunk_type == b"JSON"
    gltf = json.loads(data[20 : 20 + chunk_len].decode("utf-8"))
    return {node["name"] for node in gltf.get("nodes", []) if "name" in node}


def test_rev_a_joints_in_chain_order():
    kin = read_kinematics(repo_root(), "A")
    assert [j["name"] for j in kin["joints"]] == [
        "base_yaw",
        "shoulder",
        "elbow",
        "wrist_pitch",
        "wrist_roll",
        "gripper",
    ]


def test_rev_a_elbow_point_equals_shoulder_plus_urdf_origin():
    root = repo_root()
    kin = read_kinematics(root, "A")
    joints = {j["name"]: j for j in kin["joints"]}

    urdf_root = ET.parse(root / REVS["A"][0]).getroot()
    elbow_el = urdf_root.find("joint[@name='elbow']/origin")
    assert elbow_el is not None
    elbow_origin_mm = [float(v) * 1000.0 for v in elbow_el.attrib["xyz"].split()]

    expected = [
        round(joints["shoulder"]["point_mm"][i] + elbow_origin_mm[i], 3)
        for i in range(3)
    ]
    assert joints["elbow"]["point_mm"] == expected


@pytest.mark.parametrize("rev", ["A", "B"])
def test_link_parts_exist_in_urdf_and_glb(rev: str):
    root = repo_root()
    urdf_root = ET.parse(root / REVS[rev][0]).getroot()
    urdf_links = {el.attrib["name"] for el in urdf_root.findall("link")}
    glb_nodes = _glb_node_names(root / GLBS[rev])

    for link, nodes in LINK_PARTS.items():
        assert link in urdf_links
        for node in nodes:
            assert node in glb_nodes


@pytest.mark.parametrize("rev", ["A", "B"])
def test_sweep_clear_range_matches_motion_sweep(rev: str):
    root = repo_root()
    kin = read_kinematics(root, rev)
    sweep_doc = json.loads((root / REVS[rev][1]).read_text(encoding="utf-8"))
    expected = {
        entry["joints"][0]: entry["clear_range"]
        for entry in sweep_doc["sweeps"]
        if len(entry["joints"]) == 1
    }
    for joint in kin["joints"]:
        assert joint["sweep"] is not None
        assert joint["sweep"]["clear_range"] == expected[joint["name"]]


def test_rev_b_loads_and_unknown_rev_raises_key_error():
    kin_b = read_kinematics(repo_root(), "B")
    assert kin_b["rev"] == "B"
    assert len(kin_b["joints"]) == 6

    with pytest.raises(KeyError):
        read_kinematics(repo_root(), "C")


def test_kinematics_route_status_codes():
    client = _client()
    ok = client.get("/v1/bench/machine/kinematics/A")
    assert ok.status_code == 200
    assert ok.json()["rev"] == "A"

    missing = client.get("/v1/bench/machine/kinematics/C")
    assert missing.status_code == 404
    assert "detail" in missing.json()
