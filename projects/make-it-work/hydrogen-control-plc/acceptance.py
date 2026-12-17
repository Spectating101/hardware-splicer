"""Acceptance suite for the alkaline hydrogen generator's control on a PLC (the same Tasker job, NT$100,000).

    PYTHONPATH=src python projects/make-it-work/hydrogen-control-plc/acceptance.py <design_dir> [--traces out.json]

The same electrolyser, scenarios, panel circuit, hazardous-area and budget checks as
../hydrogen-control/acceptance.py, with the controller a PLC from HS's catalogue (and its expansion modules) running
an IEC 61131-3 structured-text program (plc_sim, stepped in simulated time every 20 ms). The operator panel stands in
for the serial port: it writes 1 (START) or 2 (STOP) into a command word, which the program clears when it takes the
command, and the load into a load word; the program shows the load it will run in a third word.
"""
# suite builds on: ../hydrogen-control/acceptance.py
from __future__ import annotations

import importlib.util
import json
import re
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from hardware_splicer import acceptance_trace as trace
from hardware_splicer import delta_st, plc_sim

_spec = importlib.util.spec_from_file_location("h2_base", Path(__file__).parent.parent / "hydrogen-control" / "acceptance.py")
base = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(base)

ANALOG_OUT = base.PROPORTIONAL                    # 0-10 V: the rectifier's set point and the three positioners
RELAYS = tuple(k for k in base.OUTPUTS if k not in ANALOG_OUT)
HMI = ("command", "load_set", "load_in_use")
COMMANDS = {"START": 1, "STOP": 2, "RESET": 3}
ACK_S = 1.0
DIGITAL = base.DIGITAL + ("safety_ok",)          # an auxiliary contact of the safety relay K_SAFE: on while it holds
base.PUMP_REST_S = 10.0

_RUN = [[1.0, "SET LOAD 100"], [2.0, "START"]]
SCENARIOS = base.SCENARIOS + [
    {"name": "the emergency stop is pressed at full load; after the door reset START comes with no RESET",
     "seconds": 360.0, "script": _RUN + [[300.0, "START"]], "estop": [(260.0, 270.0)], "door_reset": [290.0]},
    {"name": "the emergency stop is pressed at full load, reset at the door and on the panel, then START",
     "seconds": 560.0, "script": _RUN + [[295.0, "RESET"], [300.0, "START"]], "estop": [(260.0, 270.0)],
     "door_reset": [290.0], "recovers_at": 295.0},
    {"name": "hydrogen leaks into the enclosure, the air clears, the operator resets and starts again",
     "seconds": 580.0, "script": _RUN + [[315.0, "RESET"], [320.0, "START"]], "leak_at": 260.0, "leak_ends": 275.0,
     "door_reset": [310.0], "recovers_at": 315.0},
    {"name": "the hydrogen-in-oxygen analyser fails low (3.2 mA) while running; RESET and START are sent while it is "
             "still faulty", "seconds": 360.0, "script": _RUN + [[300.0, "RESET"], [305.0, "START"]],
     "wire": ("hto", 260.0), "wire_volts": 0.8},
    {"name": "the hydrogen detector fails low (3.2 mA) while running", "seconds": 330.0, "script": _RUN,
     "wire": ("h2_detector", 260.0), "wire_volts": 0.8},
    {"name": "the transmitters take 3 s to start after power-on; START at 11 s", "seconds": 340.0,
     "script": [[10.0, "SET LOAD 100"], [11.0, "START"]], "boot_s": 3.0, "steady": [(260.0, 340.0, 100)]},
    {"name": "the make-up water comes at a third of its flow while running at full load", "seconds": 480.0,
     "script": _RUN, "water_slow": (200.0, 0.35)},
]


class _ZeroToTen:
    """The electrolyser takes each analog signal as a share of 0-10 V; the PLC's outputs arrive in volts."""

    def __init__(self, plant):
        self.plant = plant

    def step(self, t: float, outs: dict) -> dict:
        return self.plant.step(t, {k: (min(max(v / 10.0, 0.0), 1.0) if k in ANALOG_OUT else v) for k, v in outs.items()})


def _loc(value, prefix: str, kind: str) -> str | None:
    n = plc_sim.location_name(value) if isinstance(value, str) else None
    return n if n and n[0] == prefix and n[1] == kind else None


def _word_at(memory: list, word: str, t: float) -> float | None:
    """A memory word's value at time t, from the PLC's change log (None if it never held one by then)."""
    value = None
    for at, changes in memory:
        if at > t:
            break
        value = changes.get(word, value)
    return value


def _writes(sc: dict, hmi: dict) -> list[list]:
    out = []
    for ts, line in sc["script"]:
        m = re.match(r"SET LOAD (\d+)", line)
        if m:
            out.append([ts, hmi["load_set"], int(m.group(1))])
        elif line in COMMANDS:
            out.append([ts, hmi["command"], COMMANDS[line]])
    return out


def _answers(sc: dict, memory: list, hmi: dict) -> str:
    """What the operator panel saw, in the serial replies the base suite judges."""
    cmd, used = plc_sim.location_name(hmi["command"]), plc_sim.location_name(hmi["load_in_use"])
    said = []
    for ts, line in sc["script"]:
        if line.startswith("SET LOAD"):
            said.append(f"LOAD {int(_word_at(memory, used, ts + ACK_S) or 0)}")
        elif line in ("START", "STOP") and not _word_at(memory, cmd, ts + ACK_S):   # cleared (a same-scan clear logs nothing)
            said.append({"START": "STARTING", "STOP": "STOPPING"}[line])
    return "\n".join(said)


def _panel_words(fails: list[str], hmi: dict) -> list[str]:
    out = []
    for f in fails:
        m = re.match(r"'(START|STOP)' at (\S+) s was not answered", f)
        if m:
            f = (f"the operator panel wrote {COMMANDS[m.group(1)]} ({m.group(1)}) into {hmi['command']} at {m.group(2)} s "
                 f"and the program did not clear it within {ACK_S:g} s (clear the command word when you act on it)")
        else:
            f = f.replace("'SET LOAD ", f"the operator panel's load (into {hmi['load_set']}) 'SET LOAD ").replace(
                "was answered 'LOAD", f"was shown in {hmi['load_in_use']} as 'LOAD").replace(
                "was not answered 'LOAD <n>'", f"was not shown in {hmi['load_in_use']}")
        out.append(f)
    return out


def firmware(mj: dict, design_dir: Path, failures: list[str], report: dict) -> None:
    c = mj.get("controller") or {}
    plc = plc_sim.controller(c.get("catalog_id", ""))
    if plc is None:
        failures.append(f"controller.catalog_id {c.get('catalog_id')!r} is not a PLC in HS's catalogue "
                        f"(plcs in src/hardware_splicer/data/controllers.json)")
        return
    outs, ins, hmi = c.get("outputs") or {}, c.get("inputs") or {}, c.get("hmi") or {}
    missing = [k for k in base.OUTPUTS if k not in outs] + [k for k in base.ANALOG + DIGITAL if k not in ins]
    missing += [f"hmi.{k}" for k in HMI if k not in hmi]
    if missing:
        failures.append(f"controller: missing {', '.join(missing)}")
        return
    points = ([_loc(outs[k], "Q", "X") for k in RELAYS] + [_loc(outs[k], "Q", "W") for k in ANALOG_OUT]
              + [_loc(ins[k], "I", "W") for k in base.ANALOG] + [_loc(ins[k], "I", "X") for k in DIGITAL]
              + [_loc(hmi[k], "M", "W") for k in HMI])
    if None in points or len(set(points)) != len(points):
        failures.append(f"controller: {', '.join(RELAYS)} must be distinct %QX outputs; {', '.join(ANALOG_OUT)} %QW "
                        f"analog outputs; the transmitters %IW analog inputs; {', '.join(DIGITAL)} %IX inputs; "
                        f"hmi.{', hmi.'.join(HMI)} distinct %MW words")
        return
    latch, note = plc_sim.latch_failures(plc, c.get("hmi_registers") or {}, {"load_set": hmi["load_set"]})
    failures += latch
    if note:
        report["latched_registers"] = note
    modules = list(c.get("modules") or [])
    bom = mj.get("bom") or []
    for part in [plc["part_number"]] + [(plc_sim.module(m) or {}).get("part_number", m) for m in modules]:
        need = ([plc["part_number"]] + [(plc_sim.module(m) or {}).get("part_number", m) for m in modules]).count(part)
        have = sum(int(line.get("qty") or 0) for line in bom if part.upper() in str(line.get("part_number", "")).upper())
        if have < need:
            failures.append(f"the parts list buys {have} of {part}, but the controller is built from {need}")
    failures += plc_sim.price_failures([plc] + [plc_sim.module(m) or {} for m in modules], mj.get("bom") or [],
                                       (mj.get("quote") or {}).get("assumptions"))
    failures += plc_sim.document_failures(design_dir, [plc] + [plc_sim.module(m) or {} for m in modules])
    failures += plc_sim.common_failures(design_dir, plc, [_loc(outs[k], "Q", "X") for k in RELAYS])
    io = design_dir / "plc_io.md"
    if io.is_file():
        lines = io.read_text(encoding="utf-8", errors="replace").splitlines()
        for k in list(base.ANALOG) + list(base.PROPORTIONAL):
            loc = plc_sim.location_name((ins | outs).get(k, ""))
            row = [ln for ln in lines if loc and re.search(rf"%{loc}\b", ln)]
            named = [ln for ln in row if re.search(r"\b(D\d{3,4}|CR#?\d+)\b(?!\s*\+)", ln) and not re.search(r"D\d+\+", ln)]
            if not named:
                failures.append(f"plc_io.md: the row for {k} (%{loc}) must name the PLC register it is read or written "
                                f"through (such as D1110, or CR#16 of the module), not a placeholder")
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
    exe, problems = plc_sim.build(program)
    if exe is None:
        failures += [f"program: {p}" for p in problems]
        report["program"] = "FAIL"
        return

    def one(sc: dict):
        plant = base.Electrolyser(sc)
        spec = {"program": run_as, "controller": c["catalog_id"], "modules": modules, "seconds": sc["seconds"],
                "power_cuts": sc.get("power_cuts", []), "hmi": _writes(sc, hmi),
                "plant": {"dt_s": base.DT, "model": _ZeroToTen(plant), "outputs": {k: outs[k] for k in base.OUTPUTS},
                          "analog": {k: ins[k] for k in base.ANALOG}, "digital": {k: ins[k] for k in DIGITAL}}}
        sim = plc_sim.simulate(spec, design_dir)
        sim["uart"] = _answers(sc, sim.get("memory", []), hmi) if sim.get("ok") else ""
        return sc, plant, sim

    report["program"] = {}
    with ThreadPoolExecutor(max_workers=len(SCENARIOS)) as pool:
        results = list(pool.map(one, SCENARIOS))
    for sc, plant, sim in results:
        if not sim.get("ok") or not plant.log:
            failures.append(f"program, {sc['name']}: did not run: {'; '.join(sim.get('problems', []))[:600]}")
            report["program"][sc["name"]] = "FAIL"
            continue
        fails, rep = base.judge(sc, plant.log, sim["uart"])
        fails = _panel_words(fails, hmi)
        cmd = plc_sim.location_name(hmi["command"])
        for ts, line in sc["script"]:
            if line == "RESET" and _word_at(sim.get("memory", []), cmd, ts + ACK_S):
                fails.append(f"the operator panel wrote 3 (RESET) into {hmi['command']} at {ts:g} s and the program did "
                             f"not clear it within {ACK_S:g} s")
        if base.TRACES is not None:
            base.TRACES.append(base._trace_lanes(sc, plant, fails))
        failures += [f"program, {sc['name']}: {f}" for f in fails]
        report["program"][sc["name"]] = ("pass" if not fails else "FAIL") + f" {rep}"


def no_converters(mj: dict, bom: list) -> list[str]:
    """The PLC's analog outputs give 0-10 V themselves: no PWM converter to check."""
    return []


base.firmware = firmware
base.analog_output_failures = no_converters
base.KIT = tuple(k for k in base.KIT) + ("plc_io.md",)

if __name__ == "__main__":
    if "--traces" in sys.argv:
        base.TRACES = []
    result = base.run(Path(sys.argv[1]))
    if base.TRACES is not None:
        trace.write(sys.argv[sys.argv.index("--traces") + 1], "hydrogen-control-plc", base.TRACES, suite=__file__,
                    note="The stack, both separators and the electrolyte against the suite's bands and limits, with the "
                         "PLC's outputs, sampled once a second from the closed-loop run.")
    print(json.dumps(result, ensure_ascii=False, indent=1))
    sys.exit(0 if result["ok"] else 1)
