from scipy.optimize import least_squares

from cell import ORIENTATION, Rotation, chain, forward, header_targets, np, read, targets, write


def simulate():
    requirements = read("requirements.json")
    origins, bounds = chain()
    q = np.zeros(5)
    arm = []
    for action, point in targets(requirements):
        def residual(angles):
            frame = forward(origins, angles)
            twist = Rotation.from_matrix(ORIENTATION.T @ frame[:3, :3]).as_rotvec()
            return np.r_[frame[:3, 3] - point, 75 * twist]

        q = least_squares(residual, q, bounds=bounds, max_nfev=55).x
        arm.append({"phase": action, "target_mm": point, "joints_rad": q.tolist()})
    head = []
    for pin, x, y in header_targets():
        for phase, z in (("approach", 5.), ("align", 0.), ("retract", 5.)):
            head.append({"pin": pin, "phase": phase, "fixture_xyz_mm": [x, y, z]})
    write("trajectory.json", {"arm": arm, "cold_head": head, "heat_enabled": False})


if __name__ == "__main__":
    simulate()
