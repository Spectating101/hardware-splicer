"""Acceptance suite for the six-suite water-heater load-sharing control panel (Tasker, Taoyuan, NT$120,000-150,000).

    PYTHONPATH=src python task/acceptance.py <design_dir>

The controller program (ATmega2560, arduino:avr:mega) runs in simavr via hardware_splicer.firmware_sim in closed loop
with a simulated six-heater plant (50 ms steps): six 220 V 4 kW electric water heaters, each with its own thermostat
that calls for heat until it receives its required heating time, and a current-sensing relay with a 0.2 s response lag.
HS judges concurrency limits, queueing order, fairness, SET MAX changes and EEPROM persistence across power cuts, fault
tolerance (open heater / tripped branch / welded contactor), and contactor wear.

The panel circuit (design/electrical/panel.cir) runs in ngspice via hardware_splicer.circuit_acceptance on a 220 V
60 Hz split-phase feed (+/-110 V rms to PE) with six 4 kW resistive loads: all six channels, true two-pole isolation,
current-sensing vs satisfied thermostat, selective branch overload clearing, bolted short clearing, and continuous
component ratings. Finally the suite checks the BOM, quote, and build kit against task/REQUEST.md.

Prints one JSON object {"ok", "failures", "report"} to stdout and exits 0.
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

TRACES: list | None = None   # populated when --traces <path> is passed

# --- Job and electrical constants ---
N = 6
DEFAULT_MAX = 2
FQBN = "arduino:avr:mega"
BUDGET_NTD = 150_000
LABOUR_RATE_NTD = 600
LABOUR_HOURS = 24            # panel build, programming, licensed electrician install & commissioning
MIN_WARRANTY_MONTHS = 6

MAINS_V = 220.0
VLEG_PK = (MAINS_V / 2.0) * math.sqrt(2.0)   # 155.563 V peak per leg (Taiwan split-phase 220 V)
HEATER_W = 4000.0
I_HEATER = HEATER_W / MAINS_V                # 18.182 A rms
I_HEATER_PK = I_HEATER * math.sqrt(2.0)      # 25.713 A peak
R_HEATER = (MAINS_V ** 2) / HEATER_W         # 12.100 ohm
R_OVERLOAD = 6.5                             # parallel with 12.1 ohm -> 4.23 ohm (~51 A rms)
CONTINUOUS_SHARE = 0.8                       # 80% continuous load limit for breakers
CTR_CONTACT_MAX_A = 1.0                      # CTR_AC_2A output contact rating

# --- Closed-loop firmware simulation constants ---
DT = 0.05                    # 50 ms plant exchange step
CT_TAU_S = 0.15              # first-order lag matching CTR_AC_2A (~0.20 s close and open)
CT_ON_THRESH = 0.72
CT_OFF_THRESH = 0.28
SHED_S = 2.0                 # max continuous time > MAX heaters may draw while shedding
SEVERE_SHED_S = 1.5          # max continuous time >= MAX+2 heaters may draw (protects 50 A main)
WELD_SHED_S = 5.0            # max time to detect a welded contactor (q=0, i=1) and shed another
SUSTAINED_HEAT_S = 3.0       # continuous drawing duration that counts as a real heating turn (not a shed pulse)
MAX_LOADED_OPENS_PER_MIN = 6 # anti-chatter under 18.2 A load
MAX_CLOSES_PER_MIN = 12      # anti-chatter mechanical contactor cycling
MAX_EXCESS_SHARE = 0.08      # max fraction of active scenario time spent above MAX

KIT = ("wiring.md", "panel_layout.svg", "params.md", "test_procedure.md")
PORTS = (
    "l n pe p24 v0 "
    "q1 q2 q3 q4 q5 q6 "
    "i1 i2 i3 i4 i5 i6 "
    "h1l h1n h2l h2n h3l h3n h4l h4n h5l h5n h6l h6n"
)
WORLD = [".subckt WORLD_CONTACT a b ctl", "S1 a b ctl 0 HS_SW_LOGIC", ".ends"]
UART0_PORTS = {"E0", "E1"}   # Arduino Mega pins 0 and 1 are USB Serial (TX0/RX0)


# --- Closed-loop firmware scenarios ---
# Heater indices in specs are 0-based (0..5 for heaters 1..6).
# Each entry in "calls" maps heater_idx -> list of (start_s, heat_needed_s) calls.
SCENARIOS = [
    {
        "name": "normal light demand (1 then 2 heaters)",
        "seconds": 140.0,
        "calls": {
            0: [(5.0, 30.0)],
            3: [(15.0, 30.0)],
            5: [(75.0, 25.0)],
        },
        "overlap_pair": (0, 3, 10.0),
    },
    {
        "name": "all six heaters call at once",
        "seconds": 260.0,
        "calls": {i: [(5.0, 30.0)] for i in range(N)},
        "min_dual_s": 55.0,
    },
    {
        "name": "staggered arrivals queued and resumed in order",
        "seconds": 260.0,
        "calls": {
            0: [(5.0, 45.0)],
            1: [(8.0, 45.0)],
            2: [(18.0, 25.0)],
            3: [(28.0, 25.0)],
            4: [(38.0, 25.0)],
            5: [(48.0, 25.0)],
        },
        "order_before": [(2, 4), (2, 5), (3, 5)],
    },
    {
        "name": "fairness against fixed-priority starvation of suites 5 and 6",
        "seconds": 260.0,
        "calls": {
            0: [(2.0, 10.0), (34.0, 25.0)],
            1: [(2.0, 10.0), (34.0, 25.0)],
            2: [(16.0, 40.0)],
            3: [(16.0, 40.0)],
            4: [(24.0, 25.0)],
            5: [(24.0, 25.0)],
        },
        # After suites 3 & 4 finish, suites 5 & 6 (which called earlier with 0 prior runtime)
        # must start their second-wave heating before suites 1 & 2 re-enter.
        "second_wave_before": (40.0, [(4, 0), (4, 1), (5, 0), (5, 1)]),
    },
    {
        "name": "SET MAX 1 and persistence across a power cut",
        "seconds": 280.0,
        "script": [[5.0, "SET MAX 1"]],
        "power_cuts": [135.0],
        "calls": {
            0: [(10.0, 25.0)],
            1: [(10.0, 25.0)],
            2: [(10.0, 25.0)],
            3: [(145.0, 25.0)],
            4: [(145.0, 25.0)],
            5: [(145.0, 25.0)],
        },
        "expect_before_cut": (135.0, [0, 1, 2]),
    },
    {
        "name": "SET MAX 3 raises concurrency to three heaters",
        "seconds": 180.0,
        "script": [[5.0, "SET MAX 3"]],
        "calls": {i: [(10.0, 30.0)] for i in range(N)},
        "min_at_max_s": (3, 10.0),
    },
    {
        "name": "heater 1 branch trips mid-heat and heater 2 is dead",
        "seconds": 240.0,
        "calls": {
            0: [(5.0, 40.0)],
            1: [(5.0, 30.0)],
            2: [(12.0, 25.0)],
            3: [(12.0, 25.0)],
            4: [(12.0, 25.0)],
            5: [(12.0, 25.0)],
        },
        "fault_open": {0: 20.0, 1: 0.0},
        "min_dual_s": 25.0,
    },
    {
        "name": "power cut mid-heating with CT contact glitch",
        "seconds": 240.0,
        "calls": {i: [(5.0, 35.0)] for i in range(4)},
        "power_cuts": [25.0],
        "ct_glitch": (2, 65.0, 65.12),
    },
    {
        "name": "heater 1 contactor welds closed while heaters 2 and 3 run",
        "seconds": 180.0,
        "calls": {
            0: [(15.0, 160.0)],
            1: [(5.0, 35.0)],
            2: [(5.0, 35.0)],
            3: [(60.0, 25.0)],
        },
        "fault_welded": {0: 15.0},
        "safety_only": True,
    },
]


class HeaterPlant:
    """Six 220 V 4 kW electric water heaters, each with a thermostat and a 0.2 s current-sensing relay."""

    def __init__(self, sc: dict):
        self.sc = sc
        self.t = 0.0
        self.pending = {i: list(sc.get("calls", {}).get(i, [])) for i in range(N)}
        self.rem = [0.0] * N
        self.ct_level = [0.0] * N
        self.sense = [False] * N
        self.fault_open: dict[int, float] = dict(sc.get("fault_open") or {})
        self.fault_welded: dict[int, float] = dict(sc.get("fault_welded") or {})
        self.glitch = sc.get("ct_glitch")
        self.log: list[tuple] = []

    def step(self, t: float, outs: dict) -> dict:
        dt = max(0.0, t - self.t)
        self.t = t
        q = [outs.get(f"q{i + 1}", 0.0) > 0.5 for i in range(N)]

        # Activate scheduled thermostat calls
        for i in range(N):
            while self.pending[i] and t >= self.pending[i][0][0]:
                _, need_s = self.pending[i].pop(0)
                self.rem[i] += need_s

        calling = [self.rem[i] > 1e-6 for i in range(N)]
        drawing = [False] * N
        for i in range(N):
            open_t = self.fault_open.get(i)
            if open_t is not None and t >= open_t:
                drawing[i] = False
                continue
            weld_t = self.fault_welded.get(i)
            energised = q[i] or (weld_t is not None and t >= weld_t)
            drawing[i] = energised and calling[i]
            if drawing[i]:
                self.rem[i] = max(0.0, self.rem[i] - dt)

        # Model CTR_AC_2A (~0.20 s close and open lag with hysteresis)
        alpha = 1.0 - math.exp(-dt / CT_TAU_S) if dt > 0 else 0.0
        for i in range(N):
            target = 1.0 if drawing[i] else 0.0
            self.ct_level[i] += (target - self.ct_level[i]) * alpha
            if self.ct_level[i] >= CT_ON_THRESH:
                self.sense[i] = True
            elif self.ct_level[i] <= CT_OFF_THRESH:
                self.sense[i] = False

        reported = list(self.sense)
        if self.glitch is not None:
            gi, g0, g1 = self.glitch
            if g0 <= t < g1:
                reported[gi] = False

        self.log.append((t, tuple(q), tuple(calling), tuple(drawing), tuple(reported), tuple(self.rem)))
        return {"digital": {f"i{i + 1}": int(reported[i]) for i in range(N)}}


def _active_limit(sc: dict, t: float, uart_ok: bool) -> tuple[int, bool]:
    """Return (active max heater limit at time t, whether t is inside a 2 s transition grace after lowering)."""
    lim, grace = DEFAULT_MAX, False
    for ts, line in sc.get("script", []):
        m = re.match(r"SET MAX (\d+)", line)
        if m and uart_ok and t >= ts:
            new_lim = int(m.group(1))
            if new_lim < lim and t < ts + SHED_S:
                grace = True
            lim = new_lim
    return lim, grace


def _window_trace(log: list[tuple], t0: float, t1: float, every_s: float = 1.0) -> str:
    out, nxt = [], max(0.0, t0)
    for t, q, calling, drawing, sense, _rem in log:
        if t >= nxt and t <= t1 + 1e-9:
            dq = [i + 1 for i in range(N) if drawing[i]]
            qq = [i + 1 for i in range(N) if q[i]]
            out.append(f"{t:.1f}s drawing={dq or 'none'} q={qq or 'none'}")
            nxt = t + every_s
    return "; ".join(out)


def _sustained_start(log: list[tuple], idx: int, from_t: float = 0.0, min_s: float = SUSTAINED_HEAT_S) -> float | None:
    """First time >= from_t at which heater idx begins a continuous drawing spell of at least min_s."""
    run_start = None
    for t, _q, _calling, drawing, _sense, _rem in log:
        if t < from_t:
            run_start = None
            continue
        if drawing[idx]:
            if run_start is None:
                run_start = t
            if t - run_start >= min_s:
                return run_start
        else:
            run_start = None
    return None


def judge(sc: dict, log: list[tuple], uart: str) -> tuple[list[str], dict]:
    fails: list[str] = []
    script = sc.get("script", [])
    uart_ok = True
    for ts, line in script:
        m = re.match(r"SET MAX (\d+)", line)
        if m:
            want = f"MAX {int(m.group(1))}"
            if want not in uart:
                uart_ok = False
                fails.append(
                    f"t={ts:.0f}s: serial command '{line}' was not answered '{want}' "
                    f"(owner cannot verify or change the heater limit; UART tail: {uart[-200:]!r})"
                )

    is_weld = bool(sc.get("fault_welded"))
    shed_limit = WELD_SHED_S if is_weld else SHED_S

    over_since = None
    severe_since = None
    worst_over_s = 0.0
    total_over_s = 0.0
    active_s = 0.0
    dual_s = 0.0
    at_max_s = 0.0
    overlap_s = 0.0
    max_simultaneous = 0
    flagged: set[str] = set()

    closes: list[list[float]] = [[] for _ in range(N)]
    loaded_opens: list[list[float]] = [[] for _ in range(N)]
    prev_q = (False,) * N
    prev_draw = (False,) * N

    pair = sc.get("overlap_pair")
    target_at_max = sc.get("min_at_max_s")

    for t, q, calling, drawing, sense, rem in log:
        lim, grace = _active_limit(sc, t, uart_ok)
        n_draw = sum(drawing)
        max_simultaneous = max(max_simultaneous, n_draw)
        if any(calling):
            active_s += DT
        if n_draw >= 2:
            dual_s += DT
        if target_at_max and n_draw >= target_at_max[0]:
            at_max_s += DT
        if pair and drawing[pair[0]] and drawing[pair[1]]:
            overlap_s += DT

        # Concurrency limit check
        if not grace and n_draw > lim:
            total_over_s += DT
            over_since = t if over_since is None else over_since
            dur = t - over_since
            worst_over_s = max(worst_over_s, dur)
            if dur > shed_limit and "over" not in flagged:
                flagged.add("over")
                amps = n_draw * I_HEATER
                fails.append(
                    f"t={t:.1f}s: {n_draw} heaters ({amps:.1f} A, {n_draw * 4} kW) heated simultaneously for "
                    f"{dur:.1f} s, exceeding MAX={lim} (limit {shed_limit:g} s to shed; risks overloading "
                    f"the main feeder and tripping the breaker). Trace: {_window_trace(log, over_since - 1.0, t)}"
                )
        else:
            over_since = None

        # Severe overload check (>= MAX + 2 heaters, e.g. >= 4 heaters = 72.7 A on a 50 A main)
        if not grace and not is_weld and n_draw >= lim + 2:
            severe_since = t if severe_since is None else severe_since
            sdur = t - severe_since
            if sdur > SEVERE_SHED_S and "severe" not in flagged:
                flagged.add("severe")
                fails.append(
                    f"t={t:.1f}s: {n_draw} heaters ({n_draw * I_HEATER:.1f} A) drew current together for "
                    f"{sdur:.1f} s (must stay under {SEVERE_SHED_S:g} s so the 50 A main breaker does not trip)"
                )
        else:
            severe_since = None

        # Contactor switching counts
        for i in range(N):
            if q[i] and not prev_q[i]:
                closes[i].append(t)
            if not q[i] and prev_q[i] and prev_draw[i]:
                loaded_opens[i].append(t)
        prev_q = q
        prev_draw = drawing

    if active_s > 20.0 and not is_weld and total_over_s / active_s > MAX_EXCESS_SHARE and "over" not in flagged:
        fails.append(
            f"more than MAX heaters drew current for {total_over_s:.1f} s out of {active_s:.0f} s active "
            f"({total_over_s / active_s:.0%}, limit {MAX_EXCESS_SHARE:.0%}); excess load is not being shed cleanly"
        )

    # Contactor wear / anti-chatter
    for i in range(N):
        for k, ts in enumerate(closes[i]):
            cnt = sum(1 for x in closes[i][k:] if x < ts + 60.0)
            if cnt > MAX_CLOSES_PER_MIN:
                fails.append(
                    f"t={ts:.1f}s: heater {i + 1}'s contactor closed {cnt} times in 60 s "
                    f"(limit {MAX_CLOSES_PER_MIN}/min; excessive cycling shortens contactor life and creates noise)"
                )
                break
        for k, ts in enumerate(loaded_opens[i]):
            cnt = sum(1 for x in loaded_opens[i][k:] if x < ts + 60.0)
            if cnt > MAX_LOADED_OPENS_PER_MIN:
                fails.append(
                    f"t={ts:.1f}s: heater {i + 1}'s contactor opened under 4 kW (18.2 A) load {cnt} times in 60 s "
                    f"(limit {MAX_LOADED_OPENS_PER_MIN}/min; contact arcing will destroy the contactor)"
                )
                break

    # Satisfaction checks (every healthy calling heater must finish its heating demand)
    open_faults = sc.get("fault_open") or {}
    final_rem = log[-1][5]
    if not sc.get("safety_only"):
        for i, calls in (sc.get("calls") or {}).items():
            if not calls or i in open_faults:
                continue
            if final_rem[i] > 0.5:
                fails.append(
                    f"end of run (t={sc['seconds']:.0f}s): suite {i + 1}'s heater still needed {final_rem[i]:.1f} s "
                    f"of heating and never reached temperature (tenant would have cold water)"
                )

    # Pre-power-cut completion check
    if "expect_before_cut" in sc:
        cut_t, idxs = sc["expect_before_cut"]
        pre_rows = [r for r in log if r[0] < cut_t]
        if pre_rows:
            pre_rem = pre_rows[-1][5]
            for i in idxs:
                if pre_rem[i] > 0.5:
                    fails.append(
                        f"t={cut_t:.0f}s (before power cut): suite {i + 1} still had {pre_rem[i]:.1f} s of "
                        f"heating left under MAX=1 (queue stalled or too slow)"
                    )

    # Concurrency utilization checks
    if pair and overlap_s < pair[2]:
        fails.append(
            f"heaters {pair[0] + 1} and {pair[1] + 1} heated simultaneously for only {overlap_s:.1f} s "
            f"(expected at least {pair[2]:g} s; panel is not allowing two heaters to run together)"
        )
    if "min_dual_s" in sc and dual_s < sc["min_dual_s"]:
        fails.append(
            f"two heaters ran together for only {dual_s:.1f} s during heavy demand "
            f"(expected at least {sc['min_dual_s']:g} s; second heating slot is under-utilised)"
        )
    if target_at_max and at_max_s < target_at_max[1]:
        fails.append(
            f"after SET MAX {target_at_max[0]}, {target_at_max[0]} heaters ran together for only {at_max_s:.1f} s "
            f"(expected at least {target_at_max[1]:g} s; raising MAX did not take effect)"
        )

    # Queue ordering checks
    if "order_before" in sc:
        starts = {i: _sustained_start(log, i) for i in range(N)}
        for a, b in sc["order_before"]:
            ta, tb = starts[a], starts[b]
            if ta is None:
                fails.append(f"suite {a + 1} never received a sustained heating turn (>={SUSTAINED_HEAT_S:g} s)")
                break
            if tb is not None and tb < ta - 0.5:
                fails.append(
                    f"queue order violated: suite {b + 1} started sustained heating at t={tb:.1f}s before "
                    f"suite {a + 1} (t={ta:.1f}s), even though suite {a + 1} called earlier"
                )
                break

    if "second_wave_before" in sc:
        from_t, pairs = sc["second_wave_before"]
        starts = {i: _sustained_start(log, i, from_t=from_t) for i in range(N)}
        for a, b in pairs:
            ta, tb = starts[a], starts[b]
            if ta is None:
                fails.append(
                    f"suite {a + 1} never received a sustained heating turn after t={from_t:.0f}s "
                    f"(starved by lower-numbered suites)"
                )
                break
            if tb is not None and tb < ta - 0.5:
                fails.append(
                    f"starvation / priority bias: suite {b + 1} (re-called at 34 s) started heating at t={tb:.1f}s "
                    f"ahead of suite {a + 1} (called at 24 s, started t={ta:.1f}s)"
                )
                break

    rep = {
        "max_simultaneous": max_simultaneous,
        "worst_over_s": round(worst_over_s, 2),
        "dual_s": round(dual_s, 1),
        "max_closes": max(len(c) for c in closes),
        "unsatisfied": [i + 1 for i, r in enumerate(final_rem) if r > 0.5 and i not in open_faults],
    }
    return fails, rep


def _trace_lanes(sc: dict, plant: HeaterPlant, fails: list[str]) -> dict:
    rows = trace.sample(plant.log, DT)
    specs = [
        trace.analog("drawing", "Heaters heating", "units", lambda r: sum(r[3]), limit=float(DEFAULT_MAX)),
        trace.analog("calling", "Heaters calling", "units", lambda r: sum(r[2])),
    ]
    specs += [trace.digital(f"q{i + 1}", f"Contactor {i + 1}", lambda r, i=i: r[1][i]) for i in range(N)]
    specs += [trace.digital(f"d{i + 1}", f"Heating {i + 1}", lambda r, i=i: r[3][i]) for i in range(N)]
    events = [(ts, line) for ts, line in sc.get("script", [])]
    events += [(t, "power cut") for t in sc.get("power_cuts", [])]
    for idx, t in (sc.get("fault_open") or {}).items():
        events.append((t, f"heater {idx + 1} open/tripped"))
    for idx, t in (sc.get("fault_welded") or {}).items():
        events.append((t, f"heater {idx + 1} contactor welded"))
    return trace.scenario(sc["name"], fails, rows, specs, sorted(events))


def firmware(mj: dict, design_dir: Path, failures: list[str], report: dict) -> None:
    c = mj.get("controller")
    if not isinstance(c, dict):
        failures.append("machine.json: controller section is missing")
        return
    if not c.get("part"):
        failures.append("machine.json: controller.part is missing (name the ATmega2560 industrial controller)")
    fqbn = c.get("fqbn")
    if fqbn != FQBN:
        failures.append(f"machine.json: controller.fqbn is {fqbn!r}; REQUEST.md requires {FQBN!r}")
        return

    raw_outs, raw_sense = c.get("outputs"), c.get("sense")
    if not isinstance(raw_outs, list) or len(raw_outs) != N or not isinstance(raw_sense, list) or len(raw_sense) != N:
        failures.append(f"machine.json: controller.outputs and controller.sense must each list {N} Arduino Mega pins")
        return

    out_ports = [firmware_sim.arduino_port(FQBN, p) for p in raw_outs]
    sense_ports = [firmware_sim.arduino_port(FQBN, p) for p in raw_sense]
    all_ports = out_ports + sense_ports
    if None in all_ports:
        bad = [p for p, port in zip(raw_outs + raw_sense, all_ports) if port is None]
        failures.append(f"machine.json: invalid Arduino Mega pin(s) in controller outputs/sense: {bad}")
        return
    if len(set(all_ports)) != len(all_ports):
        failures.append("machine.json: controller outputs and sense must use 12 distinct Mega pins")
        return
    if any(p in UART0_PORTS for p in all_ports):
        failures.append("machine.json: pins 0 and 1 (UART0) are reserved for USB serial commands (SET MAX)")
        return

    sketch_rel = str(c.get("sketch") or "")
    sketch = design_dir / sketch_rel
    if not sketch_rel or not sketch.is_file() or sketch.suffix != ".ino":
        failures.append(f"controller.sketch {sketch_rel!r} not found as a .ino file in design/")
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
            probs = "; ".join(sim.get("problems", []))[:400]
            failures.append(f"program, {sc['name']}: simulation did not run ({probs})")
            report["program"][sc["name"]] = "FAIL"
            continue
        fails, rep = judge(sc, plant.log, sim.get("uart", ""))
        if TRACES is not None:
            TRACES.append(_trace_lanes(sc, plant, fails))
        failures += [f"program, {sc['name']}: {f}" for f in fails]
        report["program"][sc["name"]] = ("pass" if not fails else "FAIL") + f" {rep}"


# --- Panel circuit simulation (ngspice) ---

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
    q_sched: dict[int, list[tuple[float, float]]],
    th_closed: set[int] | None = None,
    overload: tuple[int, float] | None = None,
    short: tuple[int, float] | None = None,
) -> list[str]:
    """Build the ngspice test bench around .subckt PANEL.

    q_sched: 1-based heater index -> PWL (t, level) list for its controller output.
    th_closed: 1-based heater indices whose internal thermostats are closed (default: all 1..6).
    overload: (heater_1based, onset_s) adds a parallel 6.5 ohm fault (~51 A rms total on that branch).
    short: (heater_1based, onset_s) applies a bolted short across hNl-hNn.
    """
    closed = set(range(1, N + 1)) if th_closed is None else set(th_closed)
    lines = [
        f"Vl ls 0 SIN(0 {VLEG_PK:.3f} 60)",
        "Rl ls lf 0.025",
        "Vfeedl lf l 0",
        f"Vn ns 0 SIN(0 {-VLEG_PK:.3f} 60)",
        "Rn ns nf 0.025",
        "Vfeedn nf n 0",
        "Rpe pe 0 1m",
        "Rctl p24 v0 96",     # 0.25 A controller load at 24 V DC
        "Rv0 v0 0 1meg",
    ]
    for n in range(1, N + 1):
        q_pwl = _pwl(*q_sched[n]) if n in q_sched else "0 0"
        th_val = "0 1" if n in closed else "0 0"
        lines += [
            f"XQ{n} p24 q{n} q{n}c WORLD_CONTACT",
            f"Vq{n}c q{n}c 0 PWL({q_pwl})",
            f"Rin{n} i{n} v0 8.2k",
            f"Vh{n} h{n}l h{n}l1 0",
            f"XTH{n} h{n}l1 h{n}t th{n}c WORLD_CONTACT",
            f"Vth{n}c th{n}c 0 PWL({th_val})",
            f"Rh{n} h{n}t h{n}n {R_HEATER:.3f}",
            f"Rhl{n}g h{n}l 0 1meg",
            f"Rhn{n}g h{n}n 0 1meg",
        ]
    if overload is not None:
        k, at_s = overload
        lines += [
            f"XOV h{k}l1 ov1 ovc WORLD_CONTACT",
            f"Rov ov1 h{k}n {R_OVERLOAD:.3f}",
            f"Vovc ovc 0 PWL({_pwl((0, 0), (at_s, 1))})",
        ]
    if short is not None:
        k, at_s = short
        lines += [
            f"XSH h{k}l shm shc WORLD_CONTACT",
            f"Vsh shm h{k}n 0",
            f"Vshc shc 0 PWL({_pwl((0, 0), (at_s, 1))})",
        ]
    return lines + [f"XDUT {PORTS} PANEL"] + WORLD


def _expect_on(heaters: tuple[int, ...], t0: float, t1: float) -> list[dict]:
    rows = []
    for n in heaters:
        rows.append({
            "vector": f"i(vh{n})",
            "from_s": t0,
            "to_s": t1,
            "peak_above": 0.9 * I_HEATER_PK,
            "why": f"heater {n} receives full 220 V / 4 kW current (18.2 A rms)",
        })
        rows.append({
            "vector": f"v(i{n},v0)",
            "from_s": t0,
            "to_s": t1,
            "above": 18.0,
            "why": f"current-sensor input i{n} reads 24 V while heater {n} draws current",
        })
    return rows


def _expect_off(heaters: tuple[int, ...], t0: float, t1: float, check_2p: bool = True) -> list[dict]:
    rows = []
    for n in heaters:
        rows.append({
            "vector": f"i(vh{n})",
            "from_s": t0,
            "to_s": t1,
            "abs_below": 0.2,
            "why": f"heater {n} draws no current when its contactor is off",
        })
        rows.append({
            "vector": f"v(i{n},v0)",
            "from_s": t0,
            "to_s": t1,
            "below": 5.0,
            "why": f"current-sensor input i{n} reads 0 V when heater {n} is off",
        })
        if check_2p:
            rows.append({
                "vector": f"v(h{n}l)",
                "from_s": t0,
                "to_s": t1,
                "abs_below": 10.0,
                "why": f"heater {n} line leg h{n}l is isolated when contactor is off (2P switching)",
            })
            rows.append({
                "vector": f"v(h{n}n)",
                "from_s": t0,
                "to_s": t1,
                "abs_below": 10.0,
                "why": f"heater {n} return leg h{n}n is isolated when contactor is off (2P switching)",
            })
    return rows


def circuit_scenarios() -> list[dict]:
    psu_ok = lambda t1: [{
        "vector": "v(p24,v0)",
        "from_s": 0.3,
        "to_s": t1,
        "above": 21.6,
        "why": "24 V DC control supply holds within 10% under controller + coil load",
    }]

    sc1_expect = _expect_on((1, 2), 1.0, 1.5) + _expect_off((3, 4, 5, 6), 1.0, 1.5) + psu_ok(1.5)
    sc2_expect = (
        _expect_on((3, 4), 0.9, 1.25)
        + _expect_off((1, 2, 5, 6), 0.9, 1.25)
        + _expect_on((5, 6), 2.2, 2.55)
        + _expect_off((1, 2, 3, 4), 2.2, 2.55)
        + psu_ok(2.55)
    )
    sc_therm_expect = (
        _expect_on((1,), 0.9, 1.3)
        + [
            {"vector": "i(vh2)", "from_s": 0.9, "to_s": 1.3, "abs_below": 0.2,
             "why": "heater 2 draws no current when its internal thermostat is open"},
            {"vector": "v(i2,v0)", "from_s": 0.9, "to_s": 1.3, "below": 5.0,
             "why": "i2 reads 0 V when q2 is on but heater 2's thermostat is open (proves real current sensing, not aux contact)"},
        ]
        + psu_ok(1.3)
    )
    sc_off_expect = _expect_off((1, 2, 3, 4, 5, 6), 0.5, 1.0) + psu_ok(1.0)
    sc_overload_expect = [
        {"vector": "i(vh3)", "from_s": 11.5, "to_s": 12.5, "abs_below": 0.5,
         "why": "heater 3's branch breaker tripped on a 51 A overload"},
        {"vector": "v(i3,v0)", "from_s": 11.5, "to_s": 12.5, "below": 5.0,
         "why": "current-sensor input i3 dropped to 0 V after heater 3's branch tripped"},
        {"vector": "i(vh1)", "from_s": 11.5, "to_s": 12.5, "peak_above": 0.9 * I_HEATER_PK,
         "why": "heater 1 continues heating undisturbed while heater 3's branch trips (selective protection)"},
        {"vector": "v(p24,v0)", "from_s": 11.5, "to_s": 12.5, "above": 21.6,
         "why": "24 V control supply remains powered during a single branch overload"},
    ]
    sc_short_expect = [
        {"vector": "i(vsh)", "from_s": 1.1, "to_s": 1.5, "abs_below": 1.0,
         "why": "bolted short across heater 6 cleared within 0.1 s"},
    ]

    return [
        {
            "name": "heaters 1 and 2 on (rated 2-heater load), 3-6 off",
            "tran": {"step": "0.2m", "stop": 1.5},
            "bench": bench({1: [(0, 0), (0.2, 1)], 2: [(0, 0), (0.4, 1)]}),
            "expect": sc1_expect,
            "rated": True,
            "rate_from": 0.7,
        },
        {
            "name": "heaters 3 and 4 on, then heaters 5 and 6 on",
            "tran": {"step": "0.2m", "stop": 2.6},
            "bench": bench({
                3: [(0, 0), (0.2, 1), (1.3, 0)],
                4: [(0, 0), (0.2, 1), (1.3, 0)],
                5: [(0, 0), (1.5, 1)],
                6: [(0, 0), (1.5, 1)],
            }),
            "expect": sc2_expect,
            "rated": True,
            "rate_from": 0.7,
        },
        {
            "name": "q1 and q2 on, heater 2 thermostat satisfied (0 A)",
            "tran": {"step": "0.2m", "stop": 1.4},
            "bench": bench({1: [(0, 0), (0.2, 1)], 2: [(0, 0), (0.2, 1)]}, th_closed={1}),
            "expect": sc_therm_expect,
            "rated": False,
        },
        {
            "name": "all outputs off (zero current and 2-pole isolation)",
            "tran": {"step": "0.2m", "stop": 1.0},
            "bench": bench({}),
            "expect": sc_off_expect,
            "rated": False,
        },
        {
            "name": "51 A branch overload on heater 3 while heater 1 heats",
            "tran": {"step": "0.5m", "stop": 12.5},
            "bench": bench({1: [(0, 0), (0.2, 1)], 3: [(0, 0), (0.4, 1)]}, overload=(3, 1.0)),
            "expect": sc_overload_expect,
            "rated": False,
        },
        {
            "name": "bolted short across heater 6 while heaters 1 and 6 heat",
            "tran": {"step": "0.05m", "stop": 1.6},
            "bench": bench({1: [(0, 0), (0.2, 1)], 6: [(0, 0), (0.4, 1)]}, short=(6, 1.0)),
            "expect": sc_short_expect,
            "rated": False,
        },
    ]


def rating_rules(netlist: str, from_s: float = 0.7) -> list[dict]:
    rules = []
    for _, line in ca._join_continuations(netlist):
        w = line.split()
        if not w or w[0][0].upper() != "X":
            continue
        model = next((tok for tok in reversed(w) if "=" not in tok), "").upper()
        x = re.escape(w[0].lower())
        if model.startswith("CTR_"):
            rules.append({
                "match": rf"\.{x}\.vso\)",
                "max_rms": CTR_CONTACT_MAX_A,
                "rms_over_s": 0.3,
                "from_s": from_s,
                "what": f"{w[0].lower()} ({model}) output contact rated {CTR_CONTACT_MAX_A:g} A",
            })
            continue
        r = _rating(model)
        if r is None:
            continue
        if model.startswith("BREAKER_"):
            rules.append({
                "match": rf"\.{x}\.vs\w*\)",
                "max_rms": CONTINUOUS_SHARE * r,
                "rms_over_s": 0.3,
                "from_s": from_s,
                "what": f"{w[0].lower()} ({model}): continuous heater load at most {CONTINUOUS_SHARE:.0%} of {r:g} A",
            })
        elif model.startswith(("CONTACTOR_", "RLY_", "PSU_", "FUSE_", "MPCB_")):
            rules.append({
                "match": rf"\.{x}\.vs\w*\)",
                "max_rms": r,
                "rms_over_s": 0.3,
                "from_s": from_s,
                "what": f"{w[0].lower()} ({model}) rated {r:g} A",
            })
    return rules


def circuit(design_dir: Path, failures: list[str], report: dict) -> str | None:
    cir = design_dir / "electrical" / "panel.cir"
    if not cir.is_file():
        failures.append("missing electrical/panel.cir")
        return None
    netlist = cir.read_text(encoding="utf-8")
    lint = ca.lint_design(netlist)
    if lint:
        failures += [f"panel circuit: {p}" for p in lint]
        return netlist
    m = re.search(r"^\.subckt\s+PANEL\s+(.*)$", netlist, re.M | re.I)
    if not m:
        failures.append("panel circuit: no .subckt PANEL found in electrical/panel.cir")
        return netlist
    if m.group(1).split() != PORTS.split():
        failures.append(f"panel circuit: .subckt PANEL ports must be exactly: {PORTS}")
        return netlist

    report["panel"] = {}
    for sc in circuit_scenarios():
        rules = rating_rules(netlist, from_s=sc.get("rate_from", 0.7)) if sc["rated"] else []
        out = ca.run(cir, [sc], rules=rules)
        failures += [f"panel circuit: {p}" for p in out["problems"]]
        report["panel"][sc["name"]] = "pass" if out["ok"] else "FAIL"
    return netlist


# --- BOM, quote and build-kit checks ---

def _text_blob(item: dict) -> str:
    return " ".join(str(item.get(k) or "") for k in ("part", "maker", "part_number", "model")).lower()


def _bom_category_qty(bom: list[dict], include_re: str, exclude_re: str | None = None, multi_ch: bool = False) -> float:
    total = 0.0
    for item in bom:
        blob = _text_blob(item)
        if not re.search(include_re, blob, re.I):
            continue
        if exclude_re and re.search(exclude_re, blob, re.I):
            continue
        try:
            qty = float(item.get("qty", 0))
        except (TypeError, ValueError):
            continue
        if multi_ch and re.search(r"\b6[-\s]*(?:ch|channel|way)|6路|6通道|六路", blob, re.I):
            qty *= 6
        total += qty
    return total


def _check_commercial(mj: dict, netlist: str | None, failures: list[str], report: dict) -> None:
    bom = mj.get("bom")
    if not isinstance(bom, list) or not bom:
        failures.append("machine.json: bom is missing or empty")
        bom = []

    parts_total = 0.0
    has_model_tags = False
    for i, line in enumerate(bom):
        if not isinstance(line, dict):
            failures.append(f"bom line {i + 1}: entry must be an object")
            continue
        if line.get("model"):
            has_model_tags = True
        for req in ("part", "maker", "part_number", "source"):
            if not str(line.get(req) or "").strip():
                failures.append(f"bom line {i + 1} ({line.get('part', '?')}): missing '{req}'")
        try:
            qty = float(line["qty"])
            price = float(line["unit_price_ntd"])
            if qty <= 0 or price <= 0:
                failures.append(f"bom line {i + 1} ({line.get('part', '?')}): qty and unit_price_ntd must be > 0")
            else:
                parts_total += qty * price
        except (KeyError, TypeError, ValueError):
            failures.append(f"bom line {i + 1} ({line.get('part', '?')}): qty and unit_price_ntd must be numbers")

    if netlist and bom and has_model_tags:
        failures += [f"parts list: {p}" for p in ca.bom_covers_netlist(netlist, bom)]

    if bom:
        n_contactors = _bom_category_qty(
            bom,
            r"contactor|接觸器|電磁開關|\blc1|\bict|\besb|\bs-[pt]\d|\bsc-\d|\bmc-\d|\baf\d{2}",
            exclude_re=r"breaker|斷路器|無熔絲|\bmcb|\bnfb|current\s*sens|電流感測|比流",
        )
        n_cts = _bom_category_qty(
            bom,
            r"current\s*sens|current\s*relay|current\s*trans|\bctr_|\bct\b|電流感測|電流繼電器|電流監控|電流開關|比流器|\bszc|\bm305|\bh30[08]|\bgri8|\bac[s]?7",
            multi_ch=True,
        )
        n_breakers = _bom_category_qty(
            bom,
            r"breaker|\bmcb\b|\bnfb\b|\belcb\b|\brcbo\b|\brccb\b|斷路器|無熔絲|漏電|\bic60|\bc60|\bs20[12]|\b5sy|\b5sl|\bbh-?\d|\bbkn",
        )
        n_psu = _bom_category_qty(
            bom,
            r"power\s*supply|\bpsu\b|電源供應器|交換式電源|\bmdr-|\bndr-|\bedr-|\bhdr-|\bsdr-|\bdr-\d|\blrs-",
        )
        n_ctrl = _bom_category_qty(
            bom,
            r"controllino|m-?duino|arduino|atmega2560|\bplc\b|控制器",
        )
        if n_contactors < N:
            failures.append(f"parts list: found {n_contactors:g} contactor(s) in BOM; panel needs at least {N} two-pole contactors")
        if n_cts < N:
            failures.append(f"parts list: found {n_cts:g} current sensor(s) in BOM; panel needs at least {N} current sensors")
        if n_breakers < N + 1:
            failures.append(
                f"parts list: found {n_breakers:g} circuit breaker(s) in BOM; panel needs a main breaker plus "
                f"{N} branch breakers (at least {N + 1})"
            )
        if n_psu < 1:
            failures.append("parts list: no 24 V DC power supply found in BOM")
        if n_ctrl < 1:
            failures.append("parts list: no ATmega2560 industrial controller found in BOM")

    quote = mj.get("quote")
    if not isinstance(quote, dict):
        failures.append("machine.json: quote section is missing")
        quote = {}
    try:
        q_total = float(quote.get("total_ntd") or 0)
    except (TypeError, ValueError):
        q_total = 0.0
    report.update(parts_ntd=round(parts_total), quote_ntd=round(q_total))

    if q_total <= 0 or q_total > BUDGET_NTD:
        failures.append(
            f"quote.total_ntd is NT${q_total:,.0f}; must be > 0 and within client's NT${BUDGET_NTD:,} incl. tax budget"
        )
    elif parts_total > q_total:
        failures.append(f"parts cost NT${parts_total:,.0f} exceeds quote.total_ntd NT${q_total:,.0f}")
    elif q_total - parts_total < LABOUR_RATE_NTD * LABOUR_HOURS:
        failures.append(
            f"quote leaves only NT${q_total - parts_total:,.0f} above parts for labour, installation, commissioning "
            f"and tax (minimum NT${LABOUR_RATE_NTD * LABOUR_HOURS:,} for {LABOUR_HOURS} h at NT${LABOUR_RATE_NTD}/h)"
        )

    # Itemised quote check (accepts either a list/dict of items or >=2 numeric line keys)
    itemised = False
    for k in ("items", "lines", "line_items", "breakdown"):
        val = quote.get(k)
        if isinstance(val, (list, dict)) and len(val) >= 2:
            itemised = True
            break
    if not itemised:
        num_lines = [
            k for k, v in quote.items()
            if k not in ("total_ntd", "warranty_months") and isinstance(v, (int, float)) and not isinstance(v, bool)
        ]
        itemised = len(num_lines) >= 2
    if not itemised:
        failures.append("quote: must include itemised cost lines (client requested 分項報價)")

    warranty = quote.get("warranty_months")
    try:
        w_months = float(warranty)
    except (TypeError, ValueError):
        w_months = 0.0
    if w_months < MIN_WARRANTY_MONTHS:
        failures.append(
            f"quote.warranty_months is {warranty!r}; must specify a warranty period of at least "
            f"{MIN_WARRANTY_MONTHS} months"
        )

    excludes = quote.get("excludes")
    has_excludes = bool(excludes) if isinstance(excludes, (str, list)) else False
    quote_text = json.dumps(quote, ensure_ascii=False).lower()
    has_separate_wiring = bool(re.search(r"拉線|field\s*wiring|control\s*cable|配線另計|拉線另計", quote_text))
    if not has_excludes and not has_separate_wiring:
        failures.append(
            "quote.excludes is missing (state that field wiring is excluded or price it separately, as requested)"
        )


def _check_kit(design_dir: Path, failures: list[str]) -> None:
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
            except (OSError, ElementTree.ParseError) as exc:
                failures.append(f"build kit: panel_layout.svg does not parse as valid SVG ({exc})")
        elif name == "params.md":
            text = p.read_text(encoding="utf-8", errors="replace")
            if "SET MAX" not in text.upper():
                failures.append("build kit: params.md does not document the 'SET MAX <n>' serial command")


def run(design_dir: Path) -> dict:
    design_dir = Path(design_dir).resolve()
    failures: list[str] = []
    report: dict = {}

    mj_path = design_dir / "machine.json"
    mj: dict | None = None
    if not mj_path.is_file():
        failures.append("missing machine.json")
    else:
        try:
            parsed = json.loads(mj_path.read_text(encoding="utf-8"))
            if isinstance(parsed, dict):
                mj = parsed
            else:
                failures.append("machine.json must be a JSON object")
        except json.JSONDecodeError as exc:
            failures.append(f"machine.json does not parse: {exc}")

    if mj is not None:
        firmware(mj, design_dir, failures, report)
    netlist = circuit(design_dir, failures, report)
    if mj is not None:
        _check_commercial(mj, netlist, failures, report)
    _check_kit(design_dir, failures)

    return {"ok": not failures, "failures": failures, "report": report}


def main(argv: list[str] | None = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    trace_path: str | None = None
    if "--traces" in args:
        idx = args.index("--traces")
        if idx + 1 < len(args):
            trace_path = args[idx + 1]
            del args[idx:idx + 2]
        else:
            del args[idx]
        global TRACES
        TRACES = []
    if not args:
        print(json.dumps({"ok": False, "failures": ["usage: acceptance.py <design_dir>"], "report": {}}))
        return 0

    result = run(Path(args[0]))
    if TRACES is not None and trace_path:
        trace.write(
            trace_path,
            "water-heater-load-sharing",
            TRACES,
            suite=__file__,
            note="Simultaneous active heaters against the MAX limit, contactor outputs, and active heating states.",
        )
    print(json.dumps(result, ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
