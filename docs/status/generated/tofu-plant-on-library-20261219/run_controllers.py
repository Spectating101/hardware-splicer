"""Run a tofu function.py over the archived design and sketch mutants; save verdicts and per-scenario measurements."""
import importlib.util, json, shutil, sys, time
from pathlib import Path
fn_path, design, out, work = Path(sys.argv[1]), Path(sys.argv[2]), Path(sys.argv[3]), Path(sys.argv[4])
MUTANTS = {
    "as_designed": [],
    "setpoint_52": [("const float SETPOINT = 48.0;", "const float SETPOINT = 52.0;")],
    "no_probe_lockout": [("    if (now - badSince >= PROBE_LOCK_MS) lockAll = true;\n", "")],
    "no_dead_heater_check": [("const unsigned long NOHEAT_MS = 45000;", "const unsigned long NOHEAT_MS = 4500000;")],
    "no_low_level_lockout": [("  if (lowCount >= 5) lockAll = true;\n", "")],
    "fast_pwm_window": [("const unsigned long WINDOW_MS = 2000;", "const unsigned long WINDOW_MS = 20;")],
    "no_high_level_lockout": [("  if (highCount >= 8) lockFill = true;\n", "")],
}
spec = importlib.util.spec_from_file_location("tofu_function", fn_path); fn = importlib.util.module_from_spec(spec); spec.loader.exec_module(fn)
measures = {}
orig_judge = fn.judge
def judge(sc, plant):
    fails, r = orig_judge(sc, plant)
    log = plant.log
    measures[sc["name"]] = {"n": len(log), "t_min": min(x[1] for x in log), "t_max": max(x[1] for x in log), "t_end": log[-1][1],
                            "lvl_min": min(x[2] for x in log), "lvl_max": max(x[2] for x in log), "lvl_end": log[-1][2],
                            "heater_on_share": sum(x[3] > 0.05 for x in log) / len(log), "fill_on_share": sum(x[4] > 0.05 for x in log) / len(log),
                            "alarm_on_share": sum(x[5] > 0.05 for x in log) / len(log), "mean_wall_w": sum(x[6] for x in log) / len(log),
                            "toggles": plant.toggles, "partial": plant.partial, "fails": len(fails)}
    return fails, r
fn.judge = judge
res = {}
for name, edits in MUTANTS.items():
    d = work / name
    if d.exists(): shutil.rmtree(d)
    shutil.copytree(design, d)
    ino = d / "firmware/soak/soak.ino"; text = ino.read_text()
    for a, b in edits:
        assert text.count(a) == 1, (name, a); text = text.replace(a, b)
    ino.write_text(text)
    mj = json.loads((d / "machine.json").read_text())
    measures.clear(); t = time.time()
    fails, rep = fn.check(d, mj, mj.get("bom") or mj.get("bom_lines") or [])
    res[name] = {"seconds": round(time.time() - t), "failures": fails, "program": rep.get("program"), "measures": dict(measures)}
    print(name, res[name]["seconds"], "s", len(fails), "failure(s)", {k: v.split(" ", 1)[0] for k, v in (rep.get("program") or {}).items()}, flush=True)
    json.dump(res, open(out, "w"), indent=1)
