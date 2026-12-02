"""Stall-torque proof check of an HS-ARM-A printed link in FieldCraft (via its MCP server).
Clamp the shoulder cheeks, apply the elbow servo's URDF effort as a moment about the elbow axis through the
servo pocket, solve linear static, report max von Mises vs printed PLA yield (Prusament TDS v1.1)."""
import json, sys, time
sys.path.insert(0, ".")
from fcmcp import FC
S, step, effort_nm, label = sys.argv[1], sys.argv[2], float(sys.argv[3]), sys.argv[4]
size = float(sys.argv[5]) if len(sys.argv) > 5 else 2.5
cfg = json.loads(sys.argv[6]) if len(sys.argv) > 6 else {"clamp": [4, 10], "pocket": [26, 27, 28, 29, 30], "axis": [110.0, 0.0, 89.95]}
fc = FC(S); log = []
def ex(cmd, params):
    t = time.time(); r = fc.call("execute", {"command": cmd, "params": params})
    log.append({"cmd": cmd, "secs": round(time.time() - t, 2), "error": r.get("isError") or ("error" in r)})
    if r.get("isError") or "error" in r: raise SystemExit(f"{cmd} failed: {str(r)[:600]}")
    return r["out"]
ex("model.units", {"system": "mm-t-s-N-MPa"})
ex("geometry.open", {"path": step, "model": "new"})
body = ex("geometry.bodies", {})[0]["name"]
ex("model.material.create", {"name": "PLA", "elastic": {"type": "isotropic", "young": 2300, "poisson": 0.35}, "density": 1.24e-9})
m = ex("mesh.tet.generate", {"body": body, "size": size, "order": "quadratic"})
ex("model.set.create", {"name": "all", "geometry": [{"body": body}]})
ex("model.section.create", {"name": "solid", "set": "all", "material": "PLA", "kind": {"type": "solid"}})
ex("model.set.create", {"name": "shoulder", "geometry": [{"body": body, "face": f"F1:face:{i}"} for i in cfg["clamp"]]})
ex("model.set.create", {"name": "pocket", "geometry": [{"body": body, "face": f"F1:face:{i}"} for i in cfg["pocket"]]})
ex("model.reference_point.create", {"name": "elbow_axis", "xyz": cfg["axis"]})
ex("model.coupling.create", {"name": "servo_body", "reference_point": "elbow_axis", "set": "pocket", "kind": "distributing"})
ex("model.boundary_condition.create", {"name": "clamp", "type": "fixed", "target": {"set": "shoulder"}})
ex("model.load.create", {"name": "stall", "type": "moment", "target": {"reference_point": "elbow_axis"}, "vector": [0.0, effort_nm * 1000.0, 0.0]})
ex("model.step.create", {"name": "Stall", "procedure": {"type": "static"}})
ex("model.step.activate", {"step": "Stall", "boundary_conditions": ["clamp"], "loads": ["stall"], "active": True})
t = time.time(); sol = ex("solve.static", {"step": "Stall", "max_factor_entries": int(__import__("os").environ.get("FC_FACTOR", "400000000"))}); solve_s = round(time.time() - t, 1)
nn = ex("model.info", {}).get("nodes", 0)
pr = {"nodes": [], "max_von_mises": None}
for a in range(1, nn + 1, 9999):
    part = ex("solve.probe", {"step": "Stall", "nodes": list(range(a, min(a + 9999, nn + 1)))})
    pr["nodes"] += part.get("nodes", [])
    mv = part.get("max_von_mises")
    v = mv.get("value") if isinstance(mv, dict) else mv
    best = pr["max_von_mises"]
    bv = best.get("value") if isinstance(best, dict) else best
    if v is not None and (bv is None or v > bv): pr["max_von_mises"] = mv
react = ex("results.reactions", {"step": "Stall", "sets": ["shoulder"], "about": [cfg["axis"][0] - 110.0, 0, cfg["axis"][2]]})
info = ex("model.info", {})
mvm = pr.get("max_von_mises") if isinstance(pr, dict) else None
# max displacement magnitude over nodes
dmax = None
try:
    dmax = max((sum(c*c for c in n["displacement"]) ** 0.5) for n in pr["nodes"])
except Exception:
    pass
yield_mpa = 51.0
out = {"label": label, "config": cfg, "step_file": step, "effort_nm": effort_nm, "mesh_size_mm": size,
       "nodes": info.get("nodes") if isinstance(info, dict) else None, "elements": info.get("elements") if isinstance(info, dict) else None,
       "solve_seconds": solve_s, "max_von_mises_mpa": mvm, "max_displacement_mm": dmax,
       "pla_yield_mpa": yield_mpa, "factor_of_safety": round(yield_mpa / mvm["value"], 2) if isinstance(mvm, dict) and mvm.get("value") else (round(yield_mpa / mvm, 2) if isinstance(mvm, (int, float)) and mvm else None),
       "reactions": react, "log": log}
json.dump(out, open(f"fea_{label}.json", "w"), indent=1, default=str)
print(json.dumps({k: v for k, v in out.items() if k not in ("log", "reactions")}, default=str)[:1500])
print("reactions:", json.dumps(react, default=str)[:600])
