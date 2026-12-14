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
import re
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from hardware_splicer import acceptance_trace as trace
from hardware_splicer import plc_sim

_spec = importlib.util.spec_from_file_location("pump_base", Path(__file__).parent.parent / "pump-alternation" / "acceptance.py")
base = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(base)

N = base.N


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
    exe, problems = plc_sim.build(program)          # once, before the scenarios run side by side
    if exe is None:
        failures += [f"program: {p}" for p in problems]
        report["program"] = "FAIL"
        return

    def one(sc: dict):
        plant = base.PumpSet(sc, pre, v0, k, full)
        writes = _writes(sc, c["hmi"]["set_pressure"])
        spec = {"program": c["program"], "controller": c["catalog_id"], "seconds": sc["seconds"],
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
    with ThreadPoolExecutor(max_workers=len(base.SCENARIOS)) as pool:
        results = list(pool.map(one, base.SCENARIOS))
    for sc, plant, sim in results:
        if not sim.get("ok") or not plant.log:
            failures.append(f"program, {sc['name']}: did not run: {'; '.join(sim.get('problems', []))[:600]}")
            report["program"][sc["name"]] = "FAIL"
            continue
        fails, rep = base.judge(sc, plant.log, sim["uart"])
        wrote = ", ".join(f"{cbar / 100:.1f} bar ({cbar}) at {ts:g} s" for ts, _, cbar in _writes(sc, ""))
        fails = [f"the operator panel wrote {wrote} into {c['hmi']['set_pressure']}, but "
                 f"{c['hmi']['set_pressure_in_use']} never showed it (it showed {sim['uart'] or 'nothing'})"
                 if f.startswith("the serial commands") else f for f in fails]
        if base.TRACES is not None:
            base.TRACES.append(base._trace_lanes(sc, plant, fails, sim))
        failures += [f"program, {sc['name']}: {f}" for f in fails]
        report["program"][sc["name"]] = ("pass" if not fails else "FAIL") + f" {rep}"


base.firmware = firmware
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
