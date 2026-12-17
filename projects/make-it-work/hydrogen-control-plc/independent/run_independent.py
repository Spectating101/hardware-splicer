"""Run Gemini's independent hydrogen suite (SCENARIOS + check) on a PLC design.

    PYTHONPATH=src python projects/make-it-work/hydrogen-control-plc/independent/run_independent.py \
        <suite.py> <design_dir> [<design_dir> ...]
"""
import importlib.util
import json
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

HERE = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location("h2plc", HERE.parent / "acceptance.py")
h2plc = importlib.util.module_from_spec(spec)
spec.loader.exec_module(h2plc)
base = h2plc.base
from hardware_splicer import plc_sim  # noqa: E402

gspec = importlib.util.spec_from_file_location("indep", sys.argv[1])
indep = importlib.util.module_from_spec(gspec)
gspec.loader.exec_module(indep)


def panel_of(memory, hmi):
    names = {plc_sim.location_name(v): k for k, v in hmi.items()}
    state = {k: 0 for k in hmi}
    out = []
    for t, changes in memory:
        hit = False
        for loc, v in changes.items():
            if loc in names:
                state[names[loc]] = v
                hit = True
        if hit:
            out.append((t, dict(state)))
    return out


def run_design(design: Path):
    mj = json.loads((design / "machine.json").read_text())
    c = mj["controller"]
    outs, ins, hmi = c["outputs"], c["inputs"], c["hmi"]

    def one(sc):
        plant = base.Electrolyser(sc)
        s = {"program": c["program"], "controller": c["catalog_id"], "modules": c.get("modules", []),
             "seconds": sc["seconds"], "power_cuts": sc.get("power_cuts", []), "hmi": h2plc._writes(sc, hmi),
             "plant": {"dt_s": base.DT, "model": h2plc._ZeroToTen(plant), "outputs": {k: outs[k] for k in base.OUTPUTS},
                       "analog": {k: ins[k] for k in base.ANALOG}, "digital": {k: ins[k] for k in getattr(h2plc, "DIGITAL", base.DIGITAL) if k in ins}}}
        sim = plc_sim.simulate(s, design)
        if not sim.get("ok"):
            return sc["name"], ["did not run: " + "; ".join(sim.get("problems", []))[:300]]
        try:
            return sc["name"], indep.check(sc, plant.log, panel_of(sim.get("memory", []), hmi))
        except Exception as exc:  # a crash in the independent check is the check's problem, reported as such
            return sc["name"], [f"CHECK CRASHED: {type(exc).__name__}: {exc}"]

    with ThreadPoolExecutor(max_workers=8) as pool:
        return list(pool.map(one, indep.SCENARIOS))


report = {}
for d in sys.argv[2:]:
    res = run_design(Path(d).resolve())
    report[d] = {name: fails for name, fails in res}
    passed = sum(1 for _, f in res if not f)
    print(f"== {d}: {passed}/{len(res)} scenarios pass")
    for name, fails in res:
        for f in fails[:4]:
            print(f"   [{name}] {f[:300]}")
json.dump(report, open(Path(sys.argv[1]).with_suffix(".results.json"), "w"), indent=1)
