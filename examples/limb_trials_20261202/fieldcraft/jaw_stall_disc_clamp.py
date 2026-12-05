"""Gripper jaw at stall, clamped only where the horn (+Y cheek) and idler (-Y cheek) discs hold it.
usage: jaw_disc.py ROOT STEP OUT.json SIZE CLAMP_FACE CLAMP_FACE CONTACT_FACE AXIS_X AXIS_Z TIP_X DISC_R TORQUE_NMM [--face-clamp]
The contact face is horizontal, so the object's reaction is vertical and its lever is the horizontal distance TIP_X - AXIS_X."""
import csv, json, math, sys, time
from hardware_splicer.integrations.fieldcraft import FieldCraftSession, probe_chunks, _update_probe_extrema
root, step, out, size = sys.argv[1], sys.argv[2], sys.argv[3], float(sys.argv[4])
clamp_faces, contact = [int(sys.argv[5]), int(sys.argv[6])], int(sys.argv[7])
face_clamp = "--face-clamp" in sys.argv
ax, az, tip_x, disc_r, torque = (float(v) for v in sys.argv[8:13])
F = torque / (tip_x - ax)
with FieldCraftSession(root) as fc:
    ex = fc.execute
    ex("model.units", {"system": "mm-t-s-N-MPa"})
    ex("geometry.open", {"path": step, "model": "new"})
    body = ex("geometry.bodies", {})[0]["name"]
    ex("model.material.create", {"name": "PLA", "elastic": {"type": "isotropic", "young": 2300, "poisson": 0.35}, "density": 1.24e-9})
    ex("mesh.tet.generate", {"body": body, "order": "quadratic", "size": size})
    n = int(ex("model.info", {})["nodes"])
    ex("model.set.create", {"name": "all", "geometry": [{"body": body}]})
    ex("model.set.create", {"name": "cheeks", "geometry": [{"body": body, "face": f"F1:face:{i}"} for i in clamp_faces]})
    ex("model.set.create", {"name": "contact", "geometry": [{"body": body, "face": f"F1:face:{contact}"}]})
    ex("model.section.create", {"name": "solid", "set": "all", "material": "PLA", "kind": {"type": "solid"}})
    ex("model.boundary_condition.create", {"name": "cheeks", "type": "fixed", "target": {"set": "cheeks"}})
    ex("model.load.create", {"name": "grip", "type": "force", "target": {"set": "contact"}, "vector": [0.0, 0.0, F], "distribution": "total"})
    ex("model.step.create", {"name": "Face", "procedure": {"type": "static"}})
    ex("model.step.activate", {"step": "Face", "boundary_conditions": ["cheeks"], "loads": ["grip"], "active": True})
    t = time.time(); ex("solve.static", {"step": "Face", "max_factor_entries": 1_500_000_000})
    use, clamp = "Face", "cheeks"
    if not face_clamp:
        rows = []
        for k, face in enumerate(clamp_faces):   # one export per face: a probe reads at most 10,000 nodes
            ex("model.set.create", {"name": f"cheek{k}", "geometry": [{"body": body, "face": f"F1:face:{face}"}]})
            ex("results.export.csv", {"what": "probe", "path": f"{root}/cheek_nodes_{k}.csv", "step": "Face", "set": f"cheek{k}"})
            rows += list(csv.DictReader(open(f"{root}/cheek_nodes_{k}.csv")))
        disc = [int(r["node"]) for r in rows if math.hypot(float(r["x [mm]"]) - ax, float(r["z [mm]"]) - az) <= disc_r]
        ex("model.set.create", {"name": "disc", "nodes": disc})
        ex("model.boundary_condition.create", {"name": "disc", "type": "fixed", "target": {"set": "disc"}})
        ex("model.step.create", {"name": "Disc", "procedure": {"type": "static"}})
        ex("model.step.activate", {"step": "Disc", "boundary_conditions": ["disc"], "loads": ["grip"], "active": True})
        ex("solve.static", {"step": "Disc", "max_factor_entries": 1_500_000_000})
        use, clamp = "Disc", "disc"
    secs = round(time.time() - t, 1)
    vm, node, disp = 0.0, None, 0.0
    for a, b in probe_chunks(n):
        vm, node, disp = _update_probe_extrema(ex("solve.probe", {"step": use, "nodes": list(range(a, b + 1))}), vm, node, disp)
    ex("results.export.csv", {"what": "probe", "path": f"{root}/peak.csv", "step": use, "nodes": [node]})
    pk = next(csv.DictReader(open(f"{root}/peak.csv")))
    rx = ex("results.reactions", {"step": use, "sets": [clamp], "about": [ax, 0, az]})
fz = rx["sets"][0]["force"][2]
res = {"step_file": step.rsplit("/", 1)[-1], "torque_nmm": torque, "lever_mm": round(tip_x - ax, 2),
       "clamp": f"horn and idler discs r {disc_r} mm" if not face_clamp else "whole inner cheek faces",
       "clamp_nodes": None if face_clamp else len(disc), "mesh_size_mm": size, "nodes": n, "force_n": round(F, 2), "solve_seconds": secs,
       "max_von_mises_mpa": round(vm, 3), "peak_node": node, "peak_xyz_mm": [round(float(pk[k + " [mm]"]), 2) for k in "xyz"],
       "max_displacement_mm": round(disp, 4), "factor_of_safety": round(51.0 / vm, 2), "force_balance_error_pct": round(100 * abs(fz + F) / F, 4)}
json.dump(res, open(out, "w"), indent=1); print(json.dumps(res), flush=True)
