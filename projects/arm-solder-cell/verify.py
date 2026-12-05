"""Replay the exported joint samples in a second kinematics engine."""
from pathlib import Path
from tempfile import TemporaryDirectory
import xml.etree.ElementTree as ET

import pybullet as bullet

from cell import JOINTS, ORIENTATION, ROOT, TOOL, Rotation, header_targets, np, read, targets, write


def replay(r, trace):
    model = ET.parse(ROOT / "so101.urdf")
    # Keep all link, joint and inertial frames. Mesh geometry is outside this study.
    for link in model.findall("link"):
        for element in link.findall("visual") + link.findall("collision"):
            link.remove(element)
    positions, angles, poses = [], [], []
    client = bullet.connect(bullet.DIRECT)
    try:
        with TemporaryDirectory() as folder:
            path = Path(folder) / "chain.urdf"
            model.write(path)
            arm = bullet.loadURDF(str(path), useFixedBase=True, physicsClientId=client)
        indices = {}
        for i in range(bullet.getNumJoints(arm, physicsClientId=client)):
            info = bullet.getJointInfo(arm, i, physicsClientId=client)
            indices[info[1].decode()] = (i, info[8], info[9])
        for sample, (phase, goal) in zip(trace["arm"], targets(r), strict=True):
            if sample["phase"] != phase or sample["target_mm"] != goal:
                raise ValueError("Trace differs from requested pallet route")
            for joint, value in zip(JOINTS, sample["joints_rad"], strict=True):
                i, low, high = indices[joint]
                if not low <= value <= high:
                    raise ValueError("Joint outside URDF travel")
                bullet.resetJointState(arm, i, value, physicsClientId=client)
            links = [bullet.getLinkState(arm, indices[j][0], computeForwardKinematics=True,
                                         physicsClientId=client) for j in (*JOINTS, TOOL)]
            points = np.array([link[4] for link in links]) * 1000
            poses.append(points)
            positions.append(np.linalg.norm(points[-1] - goal))
            frame = Rotation.from_quat(links[-1][5]).as_matrix()
            angles.append(np.degrees(Rotation.from_matrix(ORIENTATION.T @ frame).magnitude()))
    finally:
        bullet.disconnect(client)
    expected = [{"pin": pin, "phase": phase, "fixture_xyz_mm": [x, y, z]}
                for pin, x, y in header_targets()
                for phase, z in (("approach", 5.), ("align", 0.), ("retract", 5.))]
    if trace["cold_head"] != expected or trace["heat_enabled"] is not False:
        raise ValueError("Cold head trace differs from the revision-bound connector pattern")
    metrics = {"arm_samples": len(poses), "max_position_error_mm": round(float(max(positions)), 5),
               "max_orientation_error_deg": round(float(max(angles)), 5), "header_positions": len(expected) // 3}
    constraints = [{"id": key, "actual": metrics[key], "limit": limit, "passed": metrics[key] <= limit}
                   for key, limit in (("max_position_error_mm", .5), ("max_orientation_error_deg", 1.))]
    return ({"case_id": "arm-solder-cell", "requirements": r, "metrics": metrics,
             "constraints": constraints, "requirements_met": all(c["passed"] for c in constraints)}, poses)


def preview(poses):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    figure = plt.figure(figsize=(10, 4.6), layout="constrained")
    arm = figure.add_subplot(121, projection="3d")
    for i, label, color in ((0, "Pick", "#915728"), (-1, "Withdraw", "#116e65")):
        arm.plot(*poses[i].T, marker="o", label=label, color=color)
    arm.plot(*np.array([p[-1] for p in poses]).T, color="#34495e", linestyle="--", label="Tool path")
    arm.set(xlabel="X (mm)", ylabel="Y (mm)", zlabel="Z (mm)", title="SO-101 pallet transfer")
    arm.legend(fontsize=8)
    header = figure.add_subplot(122)
    header.add_patch(plt.Rectangle((0, 0), 90, 50, color="#cae4da"))
    for pin, x, y in header_targets():
        header.plot(x, y, ".", color="#784215")
        header.text(x-2, y, pin, fontsize=7, ha="right", va="center")
    header.set(xlim=(-3, 95), ylim=(-3, 55), xlabel="Fixture X (mm)", ylabel="Fixture Y (mm)",
               title="Cold approach points  ·  J1 underside", aspect="equal")
    figure.savefig(ROOT / "preview.png", dpi=145)
    plt.close(figure)


if __name__ == "__main__":
    import cadquery as cq
    import trimesh
    pallet, = cq.importers.importStep(str(ROOT / "pallet.step")).solids().vals()
    mesh = trimesh.load_mesh(ROOT / "pallet.stl")
    if not (pallet.isValid() and mesh.is_volume and abs(pallet.Volume() - mesh.volume) < 2
            and np.allclose([pallet.BoundingBox().xlen, pallet.BoundingBox().ylen,
                             pallet.BoundingBox().zlen], [114, 58, 6])):
        raise ValueError("Reopened pallet differs from the expected solid")
    report, poses = replay(read("requirements.json"), read("trajectory.json"))
    if (ROOT / "engineering.json").exists() and report != read("engineering.json"):
        raise ValueError("Replayed motion differs from the recorded engineering results")
    write("engineering.json", report)
    preview(poses)
    write("verification.json", {"artifact_integrity": True, "engine": "PyBullet DIRECT joint-state replay",
                                "physical_validation_performed": False})
