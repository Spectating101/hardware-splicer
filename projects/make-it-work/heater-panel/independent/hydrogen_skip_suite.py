"""Acceptance suite for the six-suite water-heater load-sharing panel (Tasker, 21 October 2026, NT$120,000-150,000).

    PYTHONPATH=src python3 task/acceptance.py <design_dir>

The controller program runs in a simulated ATmega2560 (firmware_sim, simavr) in closed loop with a simulated six-heater
plant (every 20 ms): six 220 V, 4 kW resistive water heaters, each with an internal thermostat that calls for heat until
satisfied (scaled down to tens of seconds so a scenario runs in minutes) and an AC current-sensing relay with a 0.2 s
response lag. HS checks concurrency limits, queue fairness and in-order resumption, satisfaction of all suites, serial
SET MAX <n> commands, dead-heater and welded-contactor faults, and power-cut recovery. The panel circuit runs in ngspice
(circuit_acceptance) on a 220 V 60 Hz feed across all six channels, two-pole isolation, thermostat drop-out, short-circuit
clearing, and steady-state part ratings. Prints JSON {"ok", "failures", "report"}; exits 0.
"""
from __future__ import annotations

import json
import math
import re
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from xml.etree import ElementTree

from hardware_splicer import acceptance_trace as trace
from hardware_splicer import circuit_acceptance as ca
from hardware_splicer import firmware_sim

TRACES: list | None = None

N = 6
DT = 0.02
HEATER_W = 4000.0
MAINS_V = 220.0
I_HEATER_RMS = HEATER_W / MAINS_V                 # 18.18 A
I_HEATER_PK = I_HEATER_RMS * math.sqrt(2)         # 25.71 A
R_HEATER = MAINS_V ** 2 / HEATER_W                # 12.1 ohm
CT_DELAY_S = 0.2                                  # CTR_AC_2A response lag in world_models.lib
DEFAULT_MAX = 2
SWITCH_OVERLAP_S = 0.2                            # break-before-make / scan transition grace
CT_GRACE_S = 0.6                                  # current-sensor lag + reaction grace
LIMIT_CHANGE_GRACE_S = 5.0                        # time to shed excess load after SET MAX lowers limit
FAULT_GRACE_S = 5.0                               # time to react after a contactor welds shut
IDLE_HOLD_MAX_S = 10.0                            # max continuous hold on a contactor with zero sense current
CONTINUOUS_SHARE = 0.8                            # 80% continuous load limit on enclosed breakers

FQBN = "arduino:avr:mega"
BUDGET_NTD = 150_000
LABOUR_RATE_NTD = 600
LABOUR_HOURS = 24                                 # panel design, build, programming, Taoyuan install & commissioning
KIT = ("wiring.md", "panel_layout.svg", "params.md", "test_procedure.md")
PORTS = "l n pe p24 v0 q1 q2 q3 q4 q5 q6 i1 i2 i3 i4 i5 i6 h1l h1n h2l h2n h3l h3n h4l h4n h5l h5n h6l h6n"
WORLD = [".subckt WORLD_CONTACT a b ctl", "S1 a b ctl 0 HS_SW_LOGIC", ".ends"]

SCENARIOS = [
    {
        "name": "all six suites call for heat (morning peak)",
        "seconds": 240.0,
        "init_need": [20.0] * N,
    },
    {
        "name": "staggered queue, fairness, and idle re-demand",
        "seconds": 300.0,
        "init_need": [15.0, 15.0, 0.0, 0.0, 0.0, 0.0],
        "events": [
            (10.0, 2, 25.0), (10.0, 3, 25.0), (10.0, 4, 25.0), (10.0, 5, 25.0),
            (40.0, 0, 15.0),
            (160.0, 1, 15.0), (160.0, 4, 15.0),
        ],
        "check_queue_order": True,
    },
    {
        "name": "changing MAX over serial: SET MAX 1 then SET MAX 3",
        "seconds": 240.0,
        "init_need": [25.0] * N,
        "script": [[5.0, "SET MAX 1"], [90.0, "SET MAX 3"]],
        "events": [(90.0, i, 15.0) for i in range(N)],
        "check_progress_window": (10.0, 90.0),
        "check_reaches_max": (95.0, 3),
    },
    {
        "name": "heater 2 draws no current (tripped breaker or open element)",
        "seconds": 200.0,
        "init_need": [20.0] * N,
        "dead": [1],
    },
    {
        "name": "heater 1 contactor welds shut while heating",
        "seconds": 240.0,
        "init_need": [20.0] * N,
        "events": [(30.0, 0, 100.0)],
        "welded": (0, 30.0),
    },
    {
        "name": "power cut mid-heating, then recovery",
        "seconds": 240.0,
        "init_need": [20.0] * N,
        "power_cuts": [35.0],
    },
]


class HeaterPlant:
    """Six 220 V 4 kW resistive water heaters, each with an internal thermostat and 0.2 s current-sensing relay."""

    def __init__(self, sc: dict):
        self.sc = sc
        self.t = 0.0
        self.need = list(sc["init_need"])
        self.heated = [0.0] * N
        self.sense = [False] * N
        self.ct_elapsed = [0.0] * N
        self.fired_events: set[int] = set()
        self.log: list[tuple] = []

    def step(self, t: float, outs: dict) -> dict:
        dt = max(0.0, t - self.t)
        self.t = t
        for idx, (ev_t, h_idx, val) in enumerate(self.sc.get("events", [])):
            if idx not in self.fired_events and t >= ev_t:
                self.fired_events.add(idx)
                self.need[h_idx] = max(self.need[h_idx], float(val))

        dead = set(self.sc.get("dead", []))
        welded = self.sc.get("welded")
        q_on = [outs.get(f"q{i + 1}", 0.0) > 0.5 for i in range(N)]
        energized = [
            q_on[i] or (welded is not None and welded[0] == i and t >= welded[1])
            for i in range(N)
        ]
        drawing = [energized[i] and self.need[i] > 0.0 and i not in dead for i in range(N)]

        for i in range(N):
            if drawing[i]:
                self.need[i] = max(0.0, self.need[i] - dt)
                self.heated[i] += dt
            if drawing[i] != self.sense[i]:
                self.ct_elapsed[i] += dt
                if self.ct_elapsed[i] >= CT_DELAY_S - 1e-9:
                    self.sense[i] = drawing[i]
                    self.ct_elapsed[i] = 0.0
            else:
                self.ct_elapsed[i] = 0.0

        self.log.append((t, tuple(q_on), tuple(drawing), tuple(self.sense), tuple(self.need), tuple(self.heated)))
        return {"analog": {}, "digital": {f"i{i + 1}": int(self.sense[i]) for i in range(N)}}


def _limit_at(sc: dict, t: float, uart_ok: bool) -> tuple[int, bool]:
    """Active MAX limit at t and whether t is inside a lowered-limit grace window."""
    limit = DEFAULT_MAX
    grace = False
    for ts, line in sc.get("script", []):
        m = re.match(r"SET MAX (\d+)", line)
        if m and uart_ok and t >= ts:
            new = int(m.group(1))
            if new < limit and t < ts + LIMIT_CHANGE_GRACE_S:
                grace = True
            limit = new
    return limit, grace


def judge(sc: dict, log: list[tuple], uart: str) -> tuple[list[str], dict]:
    fails: list[str] = []
    script = sc.get("script", [])
    uart_ok = all(f"MAX {int(re.match(r'SET MAX (\d+)', line).group(1))}" in uart for _, line in script)
    if script and not uart_ok:
        fails.append(
            f"serial commands {[line for _, line in script]} were not answered with 'MAX <n>' "
            f"(the owner cannot tell whether the limit changed; program printed: {uart[-200:]!r})"
        )

    dead = set(sc.get("dead", []))
    welded = sc.get("welded")
    cuts = list(sc.get("power_cuts") or [])
    over_q_since: float | None = None
    over_draw_since: float | None = None
    idle_hold_since: list[float | None] = [None] * N
    flagged: set[str] = set()
    peak_q = 0
    peak_draw = 0

    for t, q_on, drawing, sense, need, heated in log:
        limit, grace = _limit_at(sc, t, uart_ok)
        fault_grace = welded is not None and welded[1] <= t < welded[1] + FAULT_GRACE_S
        cut_grace = any(c <= t < c + 0.5 for c in cuts)
        n_q = sum(q_on)
        n_draw = sum(drawing)
        peak_q = max(peak_q, n_q)
        peak_draw = max(peak_draw, n_draw)

        if not grace and not cut_grace and n_q > limit:
            over_q_since = t if over_q_since is None else over_q_since
            if t - over_q_since > SWITCH_OVERLAP_S and "over_q" not in flagged:
                flagged.add("over_q")
                active = [i + 1 for i in range(N) if q_on[i]]
                fails.append(
                    f"t={t:.1f}s: {n_q} heater outputs {active} are on at once (limit {limit}): "
                    f"too many contactors closed, risking a main-breaker trip"
                )
        else:
            over_q_since = None

        if not grace and not fault_grace and not cut_grace and n_draw > limit:
            over_draw_since = t if over_draw_since is None else over_draw_since
            if t - over_draw_since > CT_GRACE_S and "over_draw" not in flagged:
                flagged.add("over_draw")
                active = [i + 1 for i in range(N) if drawing[i]]
                fails.append(
                    f"t={t:.1f}s: {n_draw} heaters {active} are drawing current simultaneously (limit {limit}): "
                    f"total current ({n_draw * I_HEATER_RMS:.1f} A) would overload the feed"
                )
        else:
            over_draw_since = None

        for i in range(N):
            if cut_grace:
                idle_hold_since[i] = None
                continue
            if q_on[i] and not sense[i]:
                idle_hold_since[i] = t if idle_hold_since[i] is None else idle_hold_since[i]
                if t - idle_hold_since[i] > IDLE_HOLD_MAX_S and f"hold_{i}" not in flagged:
                    flagged.add(f"hold_{i}")
                    fails.append(
                        f"t={t:.1f}s: output {i + 1} was held closed for {IDLE_HOLD_MAX_S:g} s while current sensor "
                        f"{i + 1} read 0 (wasting a heating slot on a satisfied or disconnected heater)"
                    )
            else:
                idle_hold_since[i] = None

    final_need = log[-1][4]
    final_heated = log[-1][5]
    for i in range(N):
        if i in dead:
            continue
        if final_need[i] > 0.1:
            fails.append(
                f"by t={sc['seconds']:g}s, heater {i + 1} still needed {final_need[i]:.1f} s of heat "
                f"(suite {i + 1} would be left with cold water)"
            )

    if "check_progress_window" in sc:
        t0, t1 = sc["check_progress_window"]
        r0 = next((r for r in log if r[0] >= t0), log[0])
        r1 = next((r for r in reversed(log) if r[0] <= t1), log[-1])
        delivered = sum(b - a for a, b in zip(r0[5], r1[5]))
        if delivered < 10.0:
            fails.append(
                f"from t={t0:g}s to {t1:g}s under SET MAX 1, only {delivered:.1f} s of heating happened "
                f"(lowering the limit stalled heating)"
            )

    if "check_reaches_max" in sc:
        t_from, want = sc["check_reaches_max"]
        peak_after = max((sum(r[2]) for r in log if r[0] >= t_from), default=0)
        if peak_after < want:
            fails.append(
                f"after SET MAX {want} at {t_from - 5:g}s, at most {peak_after} heaters heated at once "
                f"(the owner raised the limit to {want}, but the controller never allowed {want} heaters together)"
            )

    if sc.get("check_queue_order"):
        r40 = next((r for r in log if r[0] >= 40.0), None)
        if r40 is not None:
            h1_at_40 = r40[5][0]
            h1_resumed_row = next((r for r in log if r[0] >= 40.0 and r[5][0] - h1_at_40 > 2.0), None)
            if h1_resumed_row is not None:
                t_res = h1_resumed_row[0]
                starved = [i + 1 for i in (4, 5) if h1_resumed_row[5][i] < 5.0]
                if starved:
                    fails.append(
                        f"t={t_res:.1f}s: suite 1's second call at 40 s jumped ahead of waiting suites {starved} "
                        f"queued since 10 s (queues are not served in fair order)"
                    )

    rep = {
        "heated_s": [round(x, 1) for x in final_heated],
        "remaining_need_s": [round(x, 1) for x in final_need],
        "peak_outputs": peak_q,
        "peak_drawing": peak_draw,
    }
    return fails, rep


def firmware(mj: dict, design_dir: Path, failures: list[str], report: dict) -> None:
    c = mj.get("controller")
    if not isinstance(c, dict):
        failures.append("machine.json controller object is missing: no controller definition to compile or simulate")
        return
    if not str(c.get("part") or "").strip():
        failures.append("machine.json controller.part is missing (name the industrial ATmega2560 controller)")
    if c.get("fqbn") != FQBN:
        failures.append(f"machine.json controller.fqbn is {c.get('fqbn')!r}; must be {FQBN!r} for the ATmega2560")
        return

    outputs_raw = c.get("outputs")
    sense_raw = c.get("sense")
    if not isinstance(outputs_raw, list) or len(outputs_raw) != N or not isinstance(sense_raw, list) or len(sense_raw) != N:
        failures.append(
            f"machine.json controller must list {N} output pins in 'outputs' and {N} current-sensor pins in 'sense' "
            f"(Arduino Mega pin numbers)"
        )
        return

    out_ports = [firmware_sim.arduino_port(FQBN, p) for p in outputs_raw]
    sense_ports = [firmware_sim.arduino_port(FQBN, p) for p in sense_raw]
    if None in out_ports or None in sense_ports:
        bad_out = [p for p, port in zip(outputs_raw, out_ports) if port is None]
        bad_in = [p for p, port in zip(sense_raw, sense_ports) if port is None]
        failures.append(f"machine.json controller has invalid {FQBN} pin(s): outputs={bad_out}, sense={bad_in}")
        return
    if len(set(out_ports + sense_ports)) != 2 * N:
        failures.append("machine.json controller.outputs and controller.sense must be 12 distinct Arduino Mega pins")
        return

    sketch_rel = str(c.get("sketch") or "").strip()
    sketch = design_dir / sketch_rel if sketch_rel else None
    if not sketch_rel or sketch is None or not sketch.is_file():
        failures.append(f"controller.sketch {c.get('sketch')!r} not found in design/: cannot compile firmware")
        return

    def one(sc: dict):
        plant = HeaterPlant(sc)
        spec = {
            "sketch": str(sketch),
            "fqbn": FQBN,
            "seconds": sc["seconds"],
            "script": sc.get("script", []),
            "power_cuts": sc.get("power_cuts", []),
            "pins": {},
            "plant": {
                "dt_s": DT,
                "model": plant,
                "outputs": {f"q{i + 1}": out_ports[i] for i in range(N)},
                "analog": {},
                "digital": {f"i{i + 1}": sense_ports[i] for i in range(N)},
            },
        }
        return sc, plant, firmware_sim.simulate(spec, design_dir)

    report["program"] = {}
    with ThreadPoolExecutor(max_workers=len(SCENARIOS)) as pool:
        results = list(pool.map(one, SCENARIOS))
    for sc, plant, sim in results:
        if not sim.get("ok") or not plant.log:
            failures.append(
                f"program, {sc['name']}: simulation did not run ({'; '.join(sim.get('problems', []))[:400]})"
            )
            report["program"][sc["name"]] = "FAIL"
            continue
        fails, rep = judge(sc, plant.log, sim.get("uart", ""))
        if TRACES is not None:
            TRACES.append(_trace_lanes(sc, plant, fails, sim))
        failures += [f"program, {sc['name']}: {f}" for f in fails]
        report["program"][sc["name"]] = ("pass" if not fails else "FAIL") + f" {rep}"


def _rating(model: str) -> float | None:
    m = re.search(r"_(\d+)A(\d*)$", model.upper())
    return float(f"{m.group(1)}.{m.group(2) or 0}") if m else None


def _pwl(*pairs: tuple[float, float]) -> str:
    out, last = ["0", str(pairs[0][1])], pairs[0][1]
    for t, lvl in pairs[1:]:
        out += [f"{t}", f"{last}", f"{t + 0.001}", f"{lvl}"]
        last = lvl
    return " ".join(out)


def bench(
    on: dict[int, float],
    *,
    th_open: dict[int, float] | None = None,
    short_at: tuple[int, float] | None = None,
    probe: bool = False,
) -> list[str]:
    """Test bench for the 220 V 60 Hz water-heater panel: six 4 kW resistive heaters, 0.25 A 24 V load, 8.2 k inputs."""
    vpk = MAINS_V * math.sqrt(2)
    lines = [
        f"Vl ls 0 SIN(0 {vpk:.2f} 60)",
        "Rl ls lf 0.05",
        "Vfeed lf l 0",
        "Rn n 0 1m",
        "Rpe pe 0 1m",
        "Rctl p24 v0 96",
        "Rv0 v0 0 1meg",
    ]
    if probe:
        lines.append("Vprobe probe 0 DC 12")
    for n in range(1, N + 1):
        q = _pwl((0, 0), (on[n], 1)) if n in on else "0 0"
        lines += [
            f"XQ{n} p24 q{n} q{n}c WORLD_CONTACT",
            f"Vq{n}c q{n}c 0 PWL({q})",
            f"Rin{n} i{n} v0 8.2k",
            f"Vh{n} h{n}l h{n}m 0",
        ]
        if th_open and n in th_open:
            t_op = th_open[n]
            lines += [
                f"XTH{n} h{n}m h{n}t thc{n} WORLD_CONTACT",
                f"Vthc{n} thc{n} 0 PWL({_pwl((0, 1), (t_op, 0))})",
                f"Rh{n} h{n}t h{n}n {R_HEATER:.3f}",
            ]
        else:
            lines.append(f"Rh{n} h{n}m h{n}n {R_HEATER:.3f}")
        lines.append(f"Rhref{n} h{n}n 0 1meg")
        if probe:
            lines.append(f"Rprobe{n} probe h{n}n 100k")
    if short_at is not None:
        h_sh, t_sh = short_at
        lines += [
            f"XSH h{h_sh}l shm shc WORLD_CONTACT",
            f"Vsh shm h{h_sh}n 0",
            f"Vshc shc 0 PWL({_pwl((0, 0), (t_sh, 1))})",
        ]
    return lines + [f"XDUT {PORTS} PANEL"] + WORLD


def _pair_expect(a: int, b: int) -> list[dict]:
    expect = [
        {"vector": "v(p24,v0)", "from_s": 0.3, "to_s": 1.6, "above": 21.6,
         "why": "24 V controller supply drops below 21.6 V (controller would reset or contactors chatter)"},
    ]
    for n in range(1, N + 1):
        if n in (a, b):
            expect += [
                {"vector": f"i(vh{n})", "from_s": 1.0, "to_s": 1.6, "peak_above": 0.9 * I_HEATER_PK,
                 "why": f"heater {n} does not reach full 4 kW current (suite {n} gets no heat)"},
                {"vector": f"v(i{n},v0)", "from_s": 1.0, "to_s": 1.6, "above": 18.0,
                 "why": f"current-sensor input i{n} does not read 24 V while heater {n} runs"},
            ]
        else:
            expect += [
                {"vector": f"i(vh{n})", "from_s": 0.5, "to_s": 1.6, "abs_below": 0.2,
                 "why": f"heater {n} draws current when output q{n} is off"},
                {"vector": f"v(i{n},v0)", "from_s": 1.0, "to_s": 1.6, "below": 5.0,
                 "why": f"current-sensor input i{n} reads high while heater {n} is off"},
            ]
    return expect


def circuit_scenarios() -> list[dict]:
    off = [
        {"vector": "v(p24,v0)", "from_s": 0.3, "to_s": 1.0, "above": 21.6,
         "why": "24 V controller supply drops below 21.6 V at idle"},
    ]
    for n in range(1, N + 1):
        off += [
            {"vector": f"i(vh{n})", "from_s": 0.4, "to_s": 1.0, "abs_below": 0.2,
             "why": f"heater {n} carries current when all outputs are off"},
            {"vector": f"v(i{n},v0)", "from_s": 0.5, "to_s": 1.0, "below": 5.0,
             "why": f"sense input i{n} reads high when all heaters are off"},
            {"vector": f"v(h{n}n,n)", "from_s": 0.5, "to_s": 1.0, "above": 8.0,
             "why": f"heater {n} return leg h{n}n stays tied to mains neutral when q{n} is off (missing two-pole contactor isolation)"},
        ]

    thermostat = [
        {"vector": "i(vh1)", "from_s": 0.5, "to_s": 0.85, "peak_above": 0.9 * I_HEATER_PK,
         "why": "heater 1 does not heat before its thermostat opens"},
        {"vector": "v(i1,v0)", "from_s": 0.65, "to_s": 0.85, "above": 18.0,
         "why": "sense input i1 does not read 24 V before heater 1's thermostat opens"},
        {"vector": "i(vh1)", "from_s": 1.0, "to_s": 1.8, "abs_below": 0.2,
         "why": "heater 1 still draws current after its thermostat opens"},
        {"vector": "v(i1,v0)", "from_s": 1.4, "to_s": 1.8, "below": 5.0,
         "why": "sense input i1 stays high after heater 1's thermostat opens (controller would never see completion)"},
        {"vector": "i(vh2)", "from_s": 1.4, "to_s": 1.8, "peak_above": 0.9 * I_HEATER_PK,
         "why": "heater 2 stopped when heater 1's thermostat opened"},
        {"vector": "v(i2,v0)", "from_s": 1.4, "to_s": 1.8, "above": 18.0,
         "why": "sense input i2 dropped when heater 1's thermostat opened"},
    ]

    short = [
        {"vector": "i(vsh)", "from_s": 1.0, "to_s": 1.6, "abs_below": 1.0,
         "why": "bolted short across heater 2 did not clear within 0.1 s (breaker missing or undersized for fault)"},
    ]

    return [
        {"name": "heaters 1 and 2 on, 0.4 s apart", "tran": {"step": "0.1m", "stop": 1.6},
         "bench": bench({1: 0.2, 2: 0.6}), "expect": _pair_expect(1, 2), "rated": True},
        {"name": "heaters 3 and 4 on, 0.4 s apart", "tran": {"step": "0.1m", "stop": 1.6},
         "bench": bench({3: 0.2, 4: 0.6}), "expect": _pair_expect(3, 4), "rated": True},
        {"name": "heaters 5 and 6 on, 0.4 s apart", "tran": {"step": "0.1m", "stop": 1.6},
         "bench": bench({5: 0.2, 6: 0.6}), "expect": _pair_expect(5, 6), "rated": True},
        {"name": "all six outputs off (two-pole isolation)", "tran": {"step": "0.2m", "stop": 1.0},
         "bench": bench({}, probe=True), "expect": off, "rated": False},
        {"name": "heater 1 thermostat opens while heater 2 runs", "tran": {"step": "0.2m", "stop": 1.8},
         "bench": bench({1: 0.2, 2: 0.3}, th_open={1: 0.9}), "expect": thermostat, "rated": False},
        {"name": "short across heater 2 while heaters 1 and 2 run", "tran": {"step": "0.05m", "stop": 1.6},
         "bench": bench({1: 0.2, 2: 0.4}, short_at=(2, 0.9)), "expect": short, "rated": False},
    ]


def rating_rules(netlist: str) -> list[dict]:
    rules: list[dict] = []
    for line in netlist.splitlines():
        w = line.split()
        if not w or w[0][0].upper() != "X":
            continue
        model, x = w[-1].upper(), re.escape(w[0].lower())
        r = _rating(model)
        if r is None:
            continue
        if model.startswith("BREAKER_"):
            rules.append({
                "match": rf"\.{x}\.vs\w*\)",
                "max_rms": CONTINUOUS_SHARE * r,
                "rms_over_s": 0.3,
                "from_s": 1.0,
                "what": f"{w[0].lower()} ({model}): enclosed continuous load exceeds {CONTINUOUS_SHARE:.0%} of {r:g} A",
            })
        elif model.startswith(("MPCB_", "CONTACTOR_", "RLY_", "PSU_", "FUSE_")):
            rules.append({
                "match": rf"\.{x}\.vs\w*\)",
                "max_rms": r,
                "rms_over_s": 0.3,
                "from_s": 1.0,
                "what": f"{w[0].lower()} ({model}) carries more than its {r:g} A rating",
            })
    return rules


def circuit(design_dir: Path, failures: list[str], report: dict) -> None:
    cir = design_dir / "electrical" / "panel.cir"
    if not cir.is_file():
        failures.append("missing electrical/panel.cir: panel power and control circuit cannot be simulated")
        return
    netlist = cir.read_text(encoding="utf-8")
    lint = ca.lint_design(netlist)
    if lint:
        failures += [f"panel: {p}" for p in lint]
        return
    m = re.search(r"^\.subckt\s+PANEL\s+(.*)$", netlist, re.M | re.I)
    if not m:
        failures.append("panel: electrical/panel.cir has no '.subckt PANEL ...'")
        return
    if m.group(1).split() != PORTS.split():
        failures.append(f"panel: .subckt PANEL ports must be exactly: {PORTS}")
        return
    rules = rating_rules(netlist)
    report["panel"] = {}
    for sc in circuit_scenarios():
        out = ca.run(cir, [sc], rules=rules if sc["rated"] else [])
        failures += [f"panel, {sc['name']}: {p}" for p in out["problems"]]
        report["panel"][sc["name"]] = "pass" if out["ok"] else "FAIL"


def commercial(mj: dict, failures: list[str], report: dict) -> None:
    bom = mj.get("bom")
    if not isinstance(bom, list) or not bom:
        failures.append("machine.json bom is missing or empty: no parts list to verify cost or Taiwan sourcing")
        bom = []
    total = 0.0
    for i, line in enumerate(bom):
        if not isinstance(line, dict):
            failures.append(f"bom line {i + 1} is not an object")
            continue
        for key in ("part", "maker", "part_number"):
            if not str(line.get(key) or "").strip():
                failures.append(f"bom line {i + 1} is missing {key}")
        try:
            qty = float(line["qty"])
            unit = float(line["unit_price_ntd"])
            if qty <= 0 or unit < 0:
                failures.append(f"bom line {i + 1} ({line.get('part', '?')}) must have qty > 0 and unit_price_ntd >= 0")
            else:
                total += qty * unit
        except (KeyError, TypeError, ValueError):
            failures.append(f"bom line {i + 1} ({line.get('part', '?')}) needs numeric qty and unit_price_ntd")
        if not str(line.get("source") or "").strip():
            failures.append(f"bom line {i + 1} ({line.get('part', '?')}) has no Taiwan source")

    quote = mj.get("quote")
    if not isinstance(quote, dict):
        failures.append("machine.json quote is missing: client cannot see itemised price, warranty, or exclusions")
        report.update(parts_ntd=round(total), quote_ntd=0)
        return

    try:
        q_total = float(quote.get("total_ntd") or 0)
    except (TypeError, ValueError):
        q_total = 0.0
    report.update(parts_ntd=round(total), quote_ntd=round(q_total))

    if q_total <= 0 or q_total > BUDGET_NTD:
        failures.append(
            f"quote.total_ntd is NT${q_total:,.0f}; must be above 0 and within client's NT${BUDGET_NTD:,} incl. tax"
        )
    elif bom and total > q_total:
        failures.append(f"parts cost NT${total:,.0f} exceeds quote.total_ntd NT${q_total:,.0f}")
    elif bom and q_total - total < LABOUR_RATE_NTD * LABOUR_HOURS:
        failures.append(
            f"quote leaves NT${q_total - total:,.0f} above parts for labour and tax; panel design, build, "
            f"programming, and Taoyuan installation/commissioning require at least {LABOUR_HOURS} h at "
            f"NT${LABOUR_RATE_NTD}/h (NT${LABOUR_RATE_NTD * LABOUR_HOURS:,})"
        )

    has_lines = any(
        isinstance(v, (list, dict)) and len(v) > 0
        for k, v in quote.items()
        if k != "excludes"
    )
    if not has_lines:
        failures.append("quote has no itemised lines (client requested an itemised breakdown)")

    try:
        warranty = float(quote.get("warranty_months") or 0)
    except (TypeError, ValueError):
        warranty = 0.0
    if warranty <= 0:
        failures.append("quote.warranty_months is missing or <= 0 (client asked for warranty period)")

    excludes = quote.get("excludes")
    if not excludes or (isinstance(excludes, str) and not excludes.strip()):
        failures.append("quote.excludes is missing (state that field wiring runs are excluded or priced separately)")


def build_kit(design_dir: Path, failures: list[str]) -> None:
    for name in KIT:
        p = design_dir / name
        if not p.is_file() or p.stat().st_size < 400:
            failures.append(f"build kit: {name} is missing or under 400 bytes")
            continue
        if name == "panel_layout.svg":
            try:
                root = ElementTree.parse(p).getroot()
                if not root.tag.endswith("svg"):
                    failures.append("build kit: panel_layout.svg root element is not <svg>")
            except ElementTree.ParseError as exc:
                failures.append(f"build kit: panel_layout.svg does not parse as XML/SVG ({exc})")
        if name == "params.md":
            if "SET MAX" not in p.read_text(encoding="utf-8", errors="replace"):
                failures.append("build kit: params.md does not document the SET MAX serial command")


def run(design_dir: Path) -> dict:
    design_dir = Path(design_dir).resolve()
    failures: list[str] = []
    report: dict = {}

    mj_path = design_dir / "machine.json"
    mj: dict | None = None
    if not mj_path.is_file():
        failures.append("missing machine.json: controller pin mapping, BOM, and quote cannot be checked")
    else:
        try:
            loaded = json.loads(mj_path.read_text(encoding="utf-8"))
            if not isinstance(loaded, dict):
                failures.append("machine.json top-level value must be a JSON object")
            else:
                mj = loaded
        except json.JSONDecodeError as exc:
            failures.append(f"machine.json does not parse: {exc}")

    if mj is not None:
        firmware(mj, design_dir, failures, report)
        commercial(mj, failures, report)
    circuit(design_dir, failures, report)
    build_kit(design_dir, failures)
    return {"ok": not failures, "failures": failures, "report": report}


def _trace_lanes(sc: dict, plant: HeaterPlant, fails: list[str], sim: dict) -> dict:
    rows = trace.sample(plant.log, DT)
    uart_ok = "MAX " in sim.get("uart", "")
    specs = [
        trace.analog(
            "active_draw", "Heaters drawing current", "heaters",
            lambda r: sum(r[2]),
            band_of=lambda r: (0.0, float(_limit_at(sc, r[0], uart_ok)[0])),
        ),
        trace.analog("outputs_on", "Contactors closed", "outputs", lambda r: sum(r[1])),
    ]
    specs += [trace.digital(f"q{i + 1}", f"Output q{i + 1}", lambda r, i=i: r[1][i]) for i in range(N)]
    specs += [trace.digital(f"i{i + 1}", f"Sense i{i + 1}", lambda r, i=i: r[3][i]) for i in range(N)]
    events = [(ts, line) for ts, line in sc.get("script", [])]
    events += [(t, "power cut") for t in sc.get("power_cuts", [])]
    if sc.get("welded"):
        events.append((sc["welded"][1], f"heater {sc['welded'][0] + 1} contactor welds"))
    return trace.scenario(sc["name"], fails, rows, specs, sorted(events))


if __name__ == "__main__":
    if "--traces" in sys.argv:
        TRACES = []
    result = run(Path(sys.argv[1]))
    if TRACES is not None:
        trace.write(
            sys.argv[sys.argv.index("--traces") + 1],
            "water-heater-load-sharing",
            TRACES,
            suite=__file__,
            note="Active heaters drawing current against the SET MAX concurrency limit, contactor outputs, and "
                 "current-sensor inputs sampled once a second from the closed-loop run.",
        )
    print(json.dumps(result, ensure_ascii=False, indent=1))
    sys.exit(0)
