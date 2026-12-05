"""Read HS-ARM-A joint kinematics and recorded motion sweeps for the workbench 3D viewer."""
from __future__ import annotations

import json
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any

SCHEMA = "hardware_splicer.arm_kinematics.v1"

REVS: dict[str, tuple[str, str]] = {
    "A": (
        "projects/hs-arm-a/urdf/hs_arm_a.urdf",
        "projects/hs-arm-a/motion_sweep.json",
    ),
    "B": (
        "projects/hs-arm-a/rev-b/urdf/hs_arm_a_rev_b.urdf",
        "projects/hs-arm-a/rev-b/motion_sweep.json",
    ),
}

# URDF link -> GLB node names carried; copied from projects/hs-arm-a/build_arm.py `links`
LINK_PARTS: dict[str, list[str]] = {
    "base_link": ["base_housing", "servo_base_yaw"],
    "turntable_link": ["turntable", "servo_shoulder"],
    "upper_arm_link": ["upper_arm", "servo_elbow"],
    "forearm_link": ["forearm", "servo_wrist_pitch"],
    "wrist_link": ["wrist", "servo_wrist_roll"],
    "gripper_link": ["gripper_base", "servo_gripper"],
    "jaw_link": ["gripper_jaw"],
}

SWEEP_KEYS: tuple[str, ...] = (
    "clear_range",
    "steps",
    "clash_steps",
    "min_clearance_mm",
    "min_clearance_pair",
    "min_clearance_at",
)


def _parse_xyz(text: str) -> list[float]:
    return [float(v) for v in text.split()]


def _single_joint_sweeps(path: Path) -> dict[str, dict[str, Any]]:
    data = json.loads(path.read_text(encoding="utf-8"))
    out: dict[str, dict[str, Any]] = {}
    for entry in data.get("sweeps", []):
        joints = entry.get("joints")
        if isinstance(joints, list) and len(joints) == 1:
            out[joints[0]] = {k: entry.get(k) for k in SWEEP_KEYS}
    return out


def read_kinematics(root: Path, rev: str) -> dict[str, Any]:
    urdf_rel, sweep_rel = REVS[rev]
    urdf_path = root / urdf_rel
    sweep_path = root / sweep_rel

    tree = ET.parse(urdf_path)
    robot = tree.getroot()
    sweeps = _single_joint_sweeps(sweep_path)

    by_parent: dict[str, dict[str, Any]] = {}
    for j_el in robot.findall("joint"):
        origin_el = j_el.find("origin")
        if origin_el is None:
            raise ValueError(f"joint {j_el.attrib.get('name')} missing origin")
        rpy = origin_el.attrib.get("rpy", "0 0 0").strip()
        if rpy != "0 0 0":
            raise ValueError(
                f"joint {j_el.attrib.get('name')} has non-zero rpy {rpy!r}; expected '0 0 0'"
            )
        parent_el = j_el.find("parent")
        child_el = j_el.find("child")
        axis_el = j_el.find("axis")
        limit_el = j_el.find("limit")
        if parent_el is None or child_el is None or axis_el is None or limit_el is None:
            raise ValueError(f"joint {j_el.attrib.get('name')} missing required elements")

        parent = parent_el.attrib["link"]
        by_parent[parent] = {
            "name": j_el.attrib["name"],
            "parent": parent,
            "child": child_el.attrib["link"],
            "origin_m": _parse_xyz(origin_el.attrib["xyz"]),
            "axis": _parse_xyz(axis_el.attrib["xyz"]),
            "lower": float(limit_el.attrib["lower"]),
            "upper": float(limit_el.attrib["upper"]),
        }

    joints: list[dict[str, Any]] = []
    pos = [0.0, 0.0, 0.0]
    cur_link = "base_link"
    while cur_link in by_parent:
        j = by_parent[cur_link]
        pos = [pos[i] + j["origin_m"][i] for i in range(3)]
        joints.append(
            {
                "name": j["name"],
                "parent": j["parent"],
                "child": j["child"],
                "point_mm": [round(v * 1000.0, 3) for v in pos],
                "axis": j["axis"],
                "lower": j["lower"],
                "upper": j["upper"],
                "sweep": sweeps.get(j["name"]),
            }
        )
        cur_link = j["child"]

    return {
        "schema": SCHEMA,
        "rev": rev,
        "units": "mm, radians",
        "frame": "GLB/URDF world, Z up",
        "sources": {
            "urdf": urdf_rel,
            "sweep": sweep_rel,
            "link_parts": "projects/hs-arm-a/build_arm.py:links",
        },
        "joints": joints,
        "links": {k: list(v) for k, v in LINK_PARTS.items()},
    }
