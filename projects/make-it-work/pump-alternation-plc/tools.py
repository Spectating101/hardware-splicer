"""The pump PLC job's simulate tool for machine_agent_loop: run the designer's own scenarios against the same plant.

Measurements only, never a verdict: what the pressure did against the band, every start, restarts inside 60 s, the
alarm, and a sampled trace, so the designer can sweep set pressures and demands or stage faults at awkward moments.
"""
from __future__ import annotations

import importlib.util
import json
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from hardware_splicer import plc_sim

_spec = importlib.util.spec_from_file_location("pump_plc_suite", Path(__file__).parent / "acceptance.py")
suite = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(suite)
base = suite.base

SIMULATE_HELP = """# simulate: your own scenarios on the pump plant

{"tool": "simulate", "scenarios": [ {...}, ... ]}   up to 24 at once, run side by side. A scenario:

  "name":       any label
  "seconds":    length, up to 600
  "demand":     [[t, m3/h], ...]  the machine's draw from time t (quoted at 4 bar; it is an orifice)
  "script":     [[t, "SET P 3.0"], ...]  the operator panel writes a set pressure (2.0 to 4.5 bar)
  "power_cuts": [t, ...]          the PLC restarts cold at each t
  "trip_at":    t                 the motor breaker of the pump running then trips
  "low":        [t0, t1]          the supply tank is low from t0 to t1 (the float bounces 3 s at each crossing)
  "open_at":    t                 the pressure sensor wire breaks
  "high_at":    t                 the transmitter fails high (22 mA)
  "sample_s":   seconds between trace rows (default 5)

Each result gives, from 0 s and again after 30 s (start-up excluded): the lowest and highest pressure, seconds spent
under set - 0.8 bar and the longest such stretch, starts per pump, restarts of one pump within 60 s of its last start,
starts closer than 2 s, seconds the alarm was on, the first pump of each start from idle, and a trace
[t, bar, pumps on, alarm, set bar]. These are measurements; only the acceptance suite decides.
"""


def _set_at(sc: dict, t: float) -> float:
    sp = base.SP_DEFAULT
    for ts, line in sc.get("script", []):
        if t >= ts:
            sp = float(str(line).split()[-1])
    return sp


def _measure(sc: dict, log: list[tuple]) -> dict:
    every = float(sc.get("sample_s", 5) or 5)
    trace, next_t = [], 0.0
    starts: list[list[float]] = [[] for _ in range(base.N)]
    firsts, restarts, gaps = [], [], []
    under = {"all": 0.0, "after_30s": 0.0}
    run = longest = 0.0
    alarm_s = 0.0
    lo = {"all": 99.0, "after_30s": 99.0}
    hi = {"all": 0.0, "after_30s": 0.0}
    prev = (False,) * base.N
    last_any = None
    cuts = list(sc.get("power_cuts") or [])
    for t, p, on, alarm, water, tripped in log:
        sp = _set_at(sc, t)
        for k in ("all", "after_30s"):
            if k == "all" or t >= 30:
                lo[k], hi[k] = min(lo[k], p), max(hi[k], p)
        if p < sp - base.BAND:
            under["all"] += base.DT
            if t >= 30:
                under["after_30s"] += base.DT
                run += base.DT
                longest = max(longest, run)
        else:
            run = 0.0
        alarm_s += base.DT if alarm else 0.0
        new = [i for i in range(base.N) if on[i] and not prev[i]]
        if new and not any(prev):
            firsts.append([round(t, 1), new[0] + 1])
        for i in new:
            cut_between = starts[i] and any(starts[i][-1] < c <= t for c in cuts)
            if starts[i] and t - starts[i][-1] < base.RESTART_S and not cut_between:
                restarts.append(f"pump {i + 1} at {t:.1f} s, {t - starts[i][-1]:.1f} s after its last start")
            if last_any is not None and t - last_any[0] < base.START_GAP_S and last_any[1] != i:
                gaps.append(f"pumps {last_any[1] + 1} and {i + 1} {t - last_any[0]:.2f} s apart at {t:.1f} s")
            starts[i].append(t)
            last_any = (t, i)
        if t >= next_t:
            trace.append([round(t, 1), round(p, 2), "".join(str(i + 1) for i in range(base.N) if on[i]) or "-",
                          int(bool(alarm)), sp])
            next_t = t + every
        prev = on
    return {"pressure_bar": {k: [round(lo[k], 2), round(hi[k], 2)] for k in lo},
            "under_band_s": {k: round(v, 1) for k, v in under.items()}, "longest_under_after_30s_s": round(longest, 1),
            "starts": [len(s) for s in starts], "restarts_within_60s": restarts[:10], "starts_closer_than_2s": gaps[:10],
            "alarm_on_s": round(alarm_s, 1), "first_pump_each_start_from_idle": firsts[:30], "trace": trace[:150]}


def _clean(sc: dict) -> dict:
    out = {"name": str(sc.get("name", "scenario"))[:80], "seconds": min(float(sc.get("seconds", 120)), 600.0),
           "demand": [(float(t), float(q)) for t, q in sc.get("demand", [(0, 0)])]}
    if sc.get("script"):
        out["script"] = [[float(t), str(line)] for t, line in sc["script"]]
    if sc.get("power_cuts"):
        out["power_cuts"] = [float(t) for t in sc["power_cuts"]]
    for k in ("trip_at", "open_at", "high_at", "sample_s"):
        if sc.get(k) is not None:
            out[k] = float(sc[k])
    if sc.get("low"):
        out["low"] = (float(sc["low"][0]), float(sc["low"][1]))
    return out


def simulate(design_dir: Path, scenarios: list[dict]) -> list[dict]:
    design_dir = Path(design_dir)
    mj = json.loads((design_dir / "machine.json").read_text())
    c, ps = mj["controller"], mj["pressure_sensor"]
    plc = plc_sim.controller(c["catalog_id"])
    v0, k, full = float(ps["volts_at_0_bar"]), float(ps["volts_per_bar"]), plc["analog_in"]["v_max"]
    pre = float(mj["tank_precharge_bar"])
    exe, problems = plc_sim.build(design_dir / c["program"])
    if exe is None:
        return [{"error": "the program did not build: " + "; ".join(problems)[:800]}]

    def one(raw: dict) -> dict:
        try:
            sc = _clean(raw)
        except (TypeError, ValueError, IndexError) as e:
            return {"name": str(raw.get("name")), "error": f"bad scenario: {e}"}
        plant = base.PumpSet(sc, pre, v0, k, full)
        spec = {"program": c["program"], "controller": c["catalog_id"], "seconds": sc["seconds"],
                "power_cuts": sc.get("power_cuts", []), "hmi": suite._writes(sc, c["hmi"]["set_pressure"]),
                "plant": {"dt_s": base.DT, "model": plant,
                          "outputs": {f"pump{i + 1}": c["pumps"][i] for i in range(base.N)} | {"alarm": c["alarm"]},
                          "analog": {"pressure": c["pressure"]},
                          "digital": {f"ok{i + 1}": c["healthy"][i] for i in range(base.N)} | {"level": c["level"]}}}
        sim = plc_sim.simulate(spec, design_dir)
        if not sim.get("ok") or not plant.log:
            return {"name": sc["name"], "error": "did not run: " + "; ".join(sim.get("problems", []))[:600]}
        return {"name": sc["name"], **_measure(sc, plant.log)}

    with ThreadPoolExecutor(max_workers=8) as pool:
        return list(pool.map(one, scenarios))
