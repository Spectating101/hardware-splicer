"""Run Gemini's independent pump suite (SCENARIOS + check) on a pump-alternation PLC design.

    PYTHONPATH=src python projects/make-it-work/pump-alternation-plc/independent/run_independent.py \
        <suite.py> <design_dir> [<design_dir> ...]
"""
import importlib.util
import json
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

HERE = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location("pumpplc", HERE.parent / "acceptance.py")
pumpplc = importlib.util.module_from_spec(spec)
spec.loader.exec_module(pumpplc)
base = pumpplc.base
from hardware_splicer import plc_sim  # noqa: E402

gspec = importlib.util.spec_from_file_location("indep", sys.argv[1])
indep = importlib.util.module_from_spec(gspec)
gspec.loader.exec_module(indep)


def run_design(design: Path):
    mj = json.loads((design / "machine.json").read_text())
    c = mj["controller"]
    ps = mj["pressure_sensor"]
    plc = plc_sim.controller(c["catalog_id"])
    v0, k, full = float(ps["volts_at_0_bar"]), float(ps["volts_per_bar"]), plc["analog_in"]["v_max"]
    pre = float(mj["tank_precharge_bar"])
    in_use = plc_sim.location_name(c["hmi"]["set_pressure_in_use"])
    exe, problems = plc_sim.build(design / c["program"])     # once, before the scenarios run side by side
    if exe is None:
        return {"build": ["did not build: " + "; ".join(problems)[:400]]}

    def one(sc):
        plant = base.PumpSet(sc, pre, v0, k, full)
        s = {"program": c["program"], "controller": c["catalog_id"], "seconds": sc["seconds"],
             "power_cuts": sc.get("power_cuts", []), "hmi": pumpplc._writes(sc, c["hmi"]["set_pressure"]),
             "plant": {"dt_s": base.DT, "model": plant,
                       "outputs": {f"pump{i + 1}": c["pumps"][i] for i in range(base.N)} | {"alarm": c["alarm"]},
                       "analog": {"pressure": c["pressure"]},
                       "digital": {f"ok{i + 1}": c["healthy"][i] for i in range(base.N)} | {"level": c["level"]}}}
        sim = plc_sim.simulate(s, design)
        if not sim.get("ok"):
            return sc["name"], ["did not run: " + "; ".join(sim.get("problems", []))[:400]]
        panel = [(t, m[in_use] / 100.0) for t, m in sim.get("memory", []) if in_use in m]
        try:
            return sc["name"], indep.check(sc, plant.log, panel)
        except Exception as e:  # a crash in the suite is the suite's fault, report it as such
            return sc["name"], [f"SUITE ERROR: {type(e).__name__}: {e}"]

    with ThreadPoolExecutor(max_workers=8) as pool:
        return dict(pool.map(one, indep.SCENARIOS))


out = {}
for d in sys.argv[2:]:
    res = run_design(Path(d))
    out[d] = res
    ok = sum(1 for v in res.values() if not v)
    print(f"== {d}: {ok}/{len(res)} scenarios pass")
    for name, fails in res.items():
        for f in fails[:3]:
            print(f"   [{name}] {f}")
Path(sys.argv[1]).with_suffix(".results.json").write_text(json.dumps(out, indent=1, ensure_ascii=False))
