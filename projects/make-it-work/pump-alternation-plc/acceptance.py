"""Acceptance suite for the three-pump alternating pressure panel on a PLC (the same Tasker job, NT$30,000).

    PYTHONPATH=src python projects/make-it-work/pump-alternation-plc/acceptance.py <design_dir> [--traces out.json]

The same pump set, scenarios, panel circuit and judging as ../pump-alternation/acceptance.py, with the controller a
Mitsubishi FX5U PLC running an IEC 61131-3 structured-text program (plc_sim: compiled by matiec, stepped in simulated
time against the pump set every 20 ms). The set pressure comes from an operator panel writing a memory word, and the
program shows the set pressure in use in another, as an operator panel would read it back.
"""
# suite builds on: ../pump-alternation/acceptance.py
from __future__ import annotations

import importlib.util
import json
import os
import re
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from hardware_splicer import acceptance_trace as trace
from hardware_splicer import delta_st, plc_sim

_spec = importlib.util.spec_from_file_location("pump_base", Path(__file__).parent.parent / "pump-alternation" / "acceptance.py")
base = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(base)

N = base.N

# Added after an independent review (Gemini, 15 Dec 2026) found gaps the base scenarios never staged: a pump restarted
# inside its 60 s lockout at a low set pressure, after a breaker trip and after the water came back; a pump started on
# a broken sensor wire; the first pump repeated after a three-pump spell. Each is a sentence of brief.md.
SCENARIOS = base.SCENARIOS + [
    {"name": "set pressure 2.0 bar with a steady moderate draw", "seconds": 300.0, "demand": [(0, 5.5)],
     "script": [[1.0, "SET P 2.0"]]},
    {"name": "set pressure 4.5 bar with a light draw", "seconds": 300.0, "demand": [(0, 2.0)],
     "script": [[1.0, "SET P 4.5"]]},
    {"name": "set pressure 4.5 bar, full draw, then the machine stops dead", "seconds": 150.0,
     "demand": [(0, 16), (90, 0)], "script": [[1.0, "SET P 4.5"]]},
    {"name": "a breaker trips with a light draw", "seconds": 300.0, "demand": [(0, 2.0)], "trip_at": 45.0},
    {"name": "the supply tank runs low for a moment", "seconds": 200.0, "demand": [(0, 4.5)], "low": (60.0, 67.0)},
    {"name": "the sensor wire breaks while the pressure is falling", "seconds": 150.0, "demand": [(0, 5)],
     "open_at": 55.0},
    {"name": "a full-draw spell, then a light draw", "seconds": 300.0, "demand": [(0, 16), (70, 0), (150, 1.5)]},
]


def extra_checks(sc: dict, log: list[tuple]) -> list[str]:
    """What base.judge does not check: no pump start once the pressure reading is invalid ("they cannot know the
    pressure"), and the first pump of each start from idle changes ("the pump that starts first changes each time"),
    unless every other healthy pump was still inside its 60 s lockout. A power cut restarts the count."""
    bad_from = min([t for t in (sc.get("open_at"), sc.get("high_at")) if t is not None], default=None)
    cuts = list(sc.get("power_cuts") or [])
    last: list[float | None] = [None] * N
    prev_first, prev = None, (False,) * N
    bad_msg = turn_msg = None
    for t, p, on, alarm, water, tripped in log:
        if any(c <= t < c + base.DT for c in cuts):
            prev_first, last = None, [None] * N
        new = [i for i in range(N) if on[i] and not prev[i]]
        if new and bad_from is not None and t >= bad_from and bad_msg is None:
            bad_msg = (f"t={t:.1f}s: pump {new[0] + 1} started after the pressure reading became invalid at "
                       f"{bad_from:g} s (the program cannot know the pressure)")
        if new and not any(prev):
            first = new[0]
            free = [i for i in range(N) if i != first and not tripped[i]
                    and (last[i] is None or t - last[i] >= base.RESTART_S)]
            if prev_first == first and free and turn_msg is None:
                turn_msg = (f"t={t:.1f}s: pump {first + 1} started first again; pump(s) {[i + 1 for i in free]} "
                            f"were free to take the turn (the pump that starts first changes each time)")
            prev_first = first
        for i in new:
            last[i] = t
        prev = on
    return [m for m in (bad_msg, turn_msg) if m]


def _loc(value, prefix: str, kind: str) -> str | None:
    n = plc_sim.location_name(value) if isinstance(value, str) else None
    return n if n and n[0] == prefix and n[1] == kind else None


def _writes(sc: dict, word: str) -> list[list]:
    """The operator panel's writes for a scenario: the base suite's `SET P <bar>` lines, in centibar."""
    out = []
    for ts, line in sc.get("script", []):
        m = re.match(r"SET P ([\d.]+)", line)
        if m:
            out.append([ts, word, round(float(m.group(1)) * 100)])
    return out


def firmware(mj: dict, design_dir: Path, failures: list[str], report: dict) -> None:
    c = mj.get("controller") or {}
    plc = plc_sim.controller(c.get("catalog_id", ""))
    if plc is None:
        failures.append(f"controller.catalog_id {c.get('catalog_id')!r} is not a PLC in HS's catalogue "
                        f"(plcs in src/hardware_splicer/data/controllers.json)")
        return
    try:
        pumps = [_loc(p, "Q", "X") for p in c["pumps"]]
        alarm = _loc(c["alarm"], "Q", "X")
        healthy = [_loc(p, "I", "X") for p in c["healthy"]]
        level = _loc(c["level"], "I", "X")
        pressure = _loc(c["pressure"], "I", "W")
        set_p = _loc(c["hmi"]["set_pressure"], "M", "W")
        in_use = _loc(c["hmi"]["set_pressure_in_use"], "M", "W")
    except (KeyError, TypeError):
        failures.append("controller: give program, pumps (3 %QX), alarm (%QX), healthy (3 %IX), level (%IX), "
                        "pressure (%IW) and hmi {set_pressure, set_pressure_in_use} (%MW)")
        return
    points = pumps + [alarm] + healthy + [level, pressure, set_p, in_use]
    if len(pumps) != N or len(healthy) != N or None in points or len(set(points)) != len(points):
        failures.append("controller: pumps and alarm must be distinct %QX outputs, healthy and level distinct %IX "
                        "inputs, pressure an %IW input, and the two hmi words distinct %MW words")
        return
    latch, note = plc_sim.latch_failures(plc, c.get("hmi_registers") or {}, {"set_pressure": c["hmi"]["set_pressure"]})
    failures += latch
    if note:
        report["latched_registers"] = note
    model = plc["part_number"].split("/")[0]       # FX5U-32MR: the /ES suffix is written several ways
    if not any(model in str(line.get("part_number", "")).upper() for line in mj.get("bom") or []):
        failures.append(f"the parts list does not buy the PLC the program runs on ({plc['name']})")
    failures += plc_sim.price_failures([plc], mj.get("bom") or [],
                                       (mj.get("quote") or {}).get("assumptions"))
    failures += plc_sim.document_failures(design_dir, [plc])
    q_total = float((mj.get("quote") or {}).get("total_ntd") or 0)
    if q_total > CLIENT_BUDGET_NTD:
        report["over_client_budget_ntd"] = round(q_total - CLIENT_BUDGET_NTD)
    failures += plc_sim.common_failures(design_dir, plc, pumps + [alarm])
    ps = mj.get("pressure_sensor") or {}
    try:
        v0, k, rng = float(ps["volts_at_0_bar"]), float(ps["volts_per_bar"]), float(ps["range_bar"])
    except (KeyError, TypeError, ValueError):
        failures.append("pressure_sensor: give range_bar, volts_at_0_bar and volts_per_bar")
        return
    full = plc["analog_in"]["v_max"]
    if not (0 <= v0 < full and k > 0 and rng >= 6 and v0 + k * rng <= full + 1e-6):
        failures.append(f"pressure_sensor: the voltage must stay within 0-{full:g} V (the PLC's analog input) over a "
                        f"range of at least 6 bar")
        return
    try:
        pre = float(mj["tank_precharge_bar"])
    except (KeyError, TypeError, ValueError):
        failures.append("tank_precharge_bar is missing")
        return
    if not 1.0 <= pre <= 4.0:
        failures.append("tank_precharge_bar must be 1.0 to 4.0")
        return
    program = design_dir / str(c.get("program", ""))
    if not program.is_file():
        failures.append(f"controller.program {c.get('program')} not found in design/")
        return
    run_as = c["program"]
    if c["catalog_id"].startswith("delta_as"):     # simulate the program the Delta PLC would run (plc/delta/)
        run_as, bad, notes = delta_st.build_kit(design_dir, c["program"], c.get("device_map"))
        failures += bad
        if run_as is None:
            report["program"] = "FAIL"
            return
        report["delta_ispsoft"] = {"simulated": run_as, "notes": notes}
        program = design_dir / run_as
    exe, problems = plc_sim.build(program)          # once, before the scenarios run side by side
    if exe is None:
        failures += [f"program: {p}" for p in problems]
        report["program"] = "FAIL"
        return

    def one(sc: dict):
        plant = base.PumpSet(sc, pre, v0, k, full)
        writes = _writes(sc, c["hmi"]["set_pressure"])
        spec = {"program": run_as, "controller": c["catalog_id"], "seconds": sc["seconds"],
                "power_cuts": sc.get("power_cuts", []), "hmi": writes,
                "plant": {"dt_s": base.DT, "model": plant,
                          "outputs": {f"pump{i + 1}": c["pumps"][i] for i in range(N)} | {"alarm": c["alarm"]},
                          "analog": {"pressure": c["pressure"]},
                          "digital": {f"ok{i + 1}": c["healthy"][i] for i in range(N)} | {"level": c["level"]}}}
        sim = plc_sim.simulate(spec, design_dir)
        shown = [v for _, m in sim.get("memory", []) for name, v in m.items() if name == in_use]
        sim["uart"] = " ".join(f"P {v / 100:.2f}" for v in shown)   # what the operator panel shows, in the base's form
        return sc, plant, sim

    report["program"] = {}
    only = json.loads(os.environ.get("HS_ONLY_SCENARIOS") or "null")   # a partial run for a designer's tool call
    chosen = [sc for sc in SCENARIOS if not only or sc["name"] in only]
    if only:
        failures += [f"no scenario named {n!r} (the names: {[sc['name'] for sc in SCENARIOS]})"
                     for n in only if n not in {sc["name"] for sc in SCENARIOS}]
    with ThreadPoolExecutor(max_workers=max(1, len(chosen))) as pool:
        results = list(pool.map(one, chosen))
    for sc, plant, sim in results:
        if not sim.get("ok") or not plant.log:
            failures.append(f"program, {sc['name']}: did not run: {'; '.join(sim.get('problems', []))[:600]}")
            report["program"][sc["name"]] = "FAIL"
            continue
        fails, rep = base.judge(sc, plant.log, sim["uart"])
        fails += extra_checks(sc, plant.log)
        wrote = ", ".join(f"{cbar / 100:.1f} bar ({cbar}) at {ts:g} s" for ts, _, cbar in _writes(sc, ""))
        fails = [f"the operator panel wrote {wrote} into {c['hmi']['set_pressure']}, but "
                 f"{c['hmi']['set_pressure_in_use']} never showed it (it showed {sim['uart'] or 'nothing'})"
                 if f.startswith("the serial commands") else f for f in fails]
        if base.TRACES is not None:
            base.TRACES.append(base._trace_lanes(sc, plant, fails, sim))
        failures += [f"program, {sc['name']}: {f}" for f in fails]
        report["program"][sc["name"]] = ("pass" if not fails else "FAIL") + f" {rep}"


base.firmware = firmware
# The owner's call (15 Dec): getting the panel running comes before the client's budget. The quote must still be true
# (real prices, labour included); going over NT$30,000 is reported, not failed.
CLIENT_BUDGET_NTD = base.BUDGET_NTD
base.BUDGET_NTD = float("inf")
base.KIT = base.KIT + ("plc_io.md",)

if __name__ == "__main__":
    if "--traces" in sys.argv:
        base.TRACES = []
    result = base.run(Path(sys.argv[1]))
    if base.TRACES is not None:
        trace.write(sys.argv[sys.argv.index("--traces") + 1], "pump-alternation-plc", base.TRACES, suite=__file__,
                    note="Header pressure against the band the suite holds it to (set pressure ± 0.8 bar, 5.0 bar "
                         "ceiling), the PLC's pump outputs and the alarm, sampled once a second from the closed-loop "
                         "run.")
    print(json.dumps(result, ensure_ascii=False, indent=1))
    sys.exit(0 if result["ok"] else 1)
