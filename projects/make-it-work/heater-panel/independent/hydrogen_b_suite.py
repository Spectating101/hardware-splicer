"""Acceptance suite for the six-suite water-heater load-sharing control panel (Tasker, 21 October 2026, NT$150,000).

    PYTHONPATH=src python task/acceptance.py <design_dir> [--traces out.json]

The controller program runs in a simulated ATmega2560 (firmware_sim, simavr) in closed loop with a simulated bank of
six 220 V, 4 kW water heaters (every 20 ms): each heater has its own thermostat (calling below 50 degC, satisfied at
60 degC, scaled to 30 s of heating) and a current-sensing relay with a 0.2 s delay (matching CTR_AC_2A). The panel
circuit runs in ngspice (circuit_acceptance) on 220 V single-phase with six 4 kW resistive loads. Prints one JSON object
{"ok", "failures", "report"} to stdout and exits 0.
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

BUDGET_NTD = 150_000
LABOUR_MIN_NTD = 9_600       # at least 16 h at NT$600/h for panel build, programming, installation & commissioning
MIN_WARRANTY_MONTHS = 6
FQBN = "arduino:avr:mega"
N = 6
MAX_DEFAULT = 2
DT = 0.02

# Scaled water-heater thermal model (15 degC rise = 30 s of 4 kW heating)
T_SET = 60.0                 # thermostat opens at >= 60 degC
T_HYST = 50.0                # thermostat closes at <= 50 degC
T_COLD = 45.0                # starting / post-draw temperature (30 s heating to 60 degC)
HEAT_RATE_C_S = 0.5
CT_DELAY_S = 0.2             # matches CTR_AC_2A in world_models.lib

# Switching / timing tolerances
OVERLAP_GRACE_S = 0.16       # allows same-loop pin-order transition without exceeding MAX in steady state
SET_MAX_GRACE_S = 3.0        # time allowed to shed an excess heater after SET MAX lowers the limit
MIN_TURN_S = 5.0             # sustained heating time distinguishing a real turn from a brief probe
CHATTER_WINDOW_S = 5.0
CHATTER_MAX_STARTS = 3       # at most 3 turn-ons of the same contactor in 5 s
STUCK_IDLE_S = 15.0          # max time a contactor may stay closed with 0 A while another suite awaits heat

# Electrical constants (single-phase 220 V, 60 Hz, 4 kW heaters)
MAINS_V = 220.0
V_PEAK = MAINS_V * math.sqrt(2)
HEATER_W = 4000.0
I_HEATER = HEATER_W / MAINS_V               # 18.18 A rms
R_HEATER = MAINS_V ** 2 / HEATER_W          # 12.10 ohm
CONTINUOUS_SHARE = 0.8
FEED_LIMIT_A = 50.0                         # 2 * 18.18 A + PSU ~ 36.6 A <= 0.8 * 50 A (40 A)

KIT = ("wiring.md", "params.md", "test_procedure.md")
PORTS = "l n pe p24 v0 q1 q2 q3 q4 q5 q6 i1 i2 i3 i4 i5 i6 h1l h1n h2l h2n h3l h3n h4l h4n h5l h5n h6l h6n"
WORLD = [".subckt WORLD_CONTACT a b ctl", "S1 a b ctl 0 HS_SW_LOGIC", ".ends"]

SCENARIOS = [
    {
        "name": "all six suites call for heat at power-up",
        "seconds": 300.0,
        "init_temp": [T_COLD] * N,
    },
    {
        "name": "queueing and order: early finishers cool again while others wait",
        "seconds": 360.0,
        "init_temp": [T_COLD] * N,
        "retrigger_once": True,
    },
    {
        "name": "idle start, then suites 4 and 6 call later",
        "seconds": 240.0,
        "init_temp": [T_SET] * N,
        "draws": [(30.0, 3, 15.0), (35.0, 5, 15.0)],
    },
    {
        "name": "serial SET MAX 1 then SET MAX 3",
        "seconds": 360.0,
        "init_temp": [T_COLD] * N,
        "script": [[12.0, "SET MAX 1"], [245.0, "SET MAX 3"]],
        "draws": [(240.0, 0, 15.0), (240.0, 1, 15.0), (240.0, 2, 15.0), (240.0, 3, 15.0)],
    },
    {
        "name": "power cut while all six suites need heat",
        "seconds": 300.0,
        "init_temp": [T_COLD] * N,
        "power_cuts": [40.0],
    },
    {
        "name": "heater 2 open or switched off locally while others call",
        "seconds": 240.0,
        "init_temp": [T_COLD] * N,
        "fault_open": [1],
    },
]


class HeaterBank:
    """Six 4 kW water heaters, each with its own thermostat and a CT relay on its feed."""

    def __init__(self, sc: dict):
        self.sc = sc
        self.t = 0.0
        self.temp = [float(x) for x in sc["init_temp"]]
        self.calling = [x <= T_HYST for x in self.temp]
        self.ct_out = [False] * N
        self.ct_timer = [0.0] * N
        self.applied_draws: set[int] = set()
        self.retrigger_at: list[float | None] = [None] * N
        self.retriggered: list[bool] = [False] * N
        self.had_satisfied: list[bool] = [False] * N
        self.fault_open = set(sc.get("fault_open") or [])
        self.log: list[tuple] = []

    def step(self, t: float, outs: dict) -> dict:
        dt, self.t = max(0.0, t - self.t), t
        on = [outs.get(f"h{i + 1}", 0.0) > 0.5 for i in range(N)]

        for idx, (ts, hi, drop) in enumerate(self.sc.get("draws") or []):
            if idx not in self.applied_draws and t >= ts:
                self.applied_draws.add(idx)
                self.temp[hi] = max(20.0, self.temp[hi] - drop)
                if self.temp[hi] <= T_HYST:
                    self.calling[hi] = True

        if self.sc.get("retrigger_once"):
            for i in range(N):
                if self.had_satisfied[i] and not self.retriggered[i] and not on[i]:
                    if self.retrigger_at[i] is None:
                        self.retrigger_at[i] = t + 3.0
                    elif t >= self.retrigger_at[i]:
                        self.retriggered[i] = True
                        self.temp[i] = T_COLD
                        self.calling[i] = True

        drawing = [False] * N
        for i in range(N):
            if on[i] and self.calling[i] and i not in self.fault_open:
                drawing[i] = True
                self.temp[i] += HEAT_RATE_C_S * dt
                if self.temp[i] >= T_SET:
                    self.temp[i] = T_SET
                    self.calling[i] = False
                    self.had_satisfied[i] = True

            if drawing[i] != self.ct_out[i]:
                self.ct_timer[i] += dt
                if self.ct_timer[i] >= CT_DELAY_S:
                    self.ct_out[i] = drawing[i]
                    self.ct_timer[i] = 0.0
            else:
                self.ct_timer[i] = 0.0

        self.log.append((t, tuple(on), tuple(drawing), tuple(self.ct_out), tuple(self.calling),
                         tuple(round(x, 2) for x in self.temp)))
        return {"analog": {}, "digital": {f"s{i + 1}": int(self.ct_out[i]) for i in range(N)}}


def _max_limit_at(sc: dict, t: float, uart_ok: bool) -> tuple[int, bool]:
    """Active concurrent-heater limit at time t, and whether t is inside the shed grace after a drop."""
    lim, grace = MAX_DEFAULT, False
    for ts, line in sc.get("script", []):
        m = re.match(r"SET MAX (\d+)", line)
        if m and uart_ok and t >= ts:
            new = int(m.group(1))
            grace = grace or (new < lim and t < ts + SET_MAX_GRACE_S)
            lim = new
    return lim, grace


def judge(sc: dict, log: list[tuple], uart: str) -> tuple[list[str], dict]:
    fails: list[str] = []
    script = sc.get("script", [])
    pos = 0
    replies_ok = True
    for _, line in script:
        m = re.match(r"SET MAX (\d+)", line)
        if m:
            found = re.search(rf"\bMAX\s+{m.group(1)}\b", uart[pos:])
            if not found:
                replies_ok = False
                break
            pos += found.end()
    if script and not replies_ok:
        fails.append(f"serial commands {[line for _, line in script]} were not answered in order with 'MAX <n>' "
                     f"(controller printed: {uart[-200:]!r}); owner cannot verify or change the heater limit")

    fault_open = set(sc.get("fault_open") or [])
    over_since: float | None = None
    peak_concurrent = 0
    peak_in_max3 = 0
    on_times: list[list[float]] = [[] for _ in range(N)]
    prev_on = (False,) * N
    stuck_since: list[float | None] = [None] * N
    flagged: set[str] = set()

    # Track demand completions & sustained turns for queueing fairness (Scenario 2)
    heat_accum = [0.0] * N
    had_turn = [False] * N
    finished_first = [False] * N
    reentered_after_finish = [False] * N

    for t, on, drawing, _ct, calling, _temp in log:
        lim, grace = _max_limit_at(sc, t, replies_ok)
        n_on = sum(on)
        n_draw = sum(drawing)
        peak_concurrent = max(peak_concurrent, n_draw)
        if lim == 3 and t >= 245.0:
            peak_in_max3 = max(peak_in_max3, n_draw)

        if not grace and (n_on > lim or n_draw > lim):
            over_since = t if over_since is None else over_since
            if t - over_since > OVERLAP_GRACE_S and "max" not in flagged:
                flagged.add("max")
                fails.append(f"t={t:.1f}s: {max(n_on, n_draw)} heaters energized/heating at once (outputs "
                             f"{[i + 1 for i in range(N) if on[i]]}, current on "
                             f"{[i + 1 for i in range(N) if drawing[i]]}) when MAX={lim}; "
                             f"this would overload the 220 V main feed")
        else:
            over_since = None

        for i in range(N):
            if on[i] and not prev_on[i]:
                on_times[i].append(t)
            if drawing[i]:
                heat_accum[i] += DT
                if heat_accum[i] >= MIN_TURN_S:
                    had_turn[i] = True
                if finished_first[i] and not reentered_after_finish[i]:
                    reentered_after_finish[i] = True
                    waiting = [j + 1 for j in range(N) if j != i and j not in fault_open and not had_turn[j]]
                    if sc.get("retrigger_once") and waiting and "queue" not in flagged:
                        flagged.add("queue")
                        fails.append(f"t={t:.1f}s: heater {i + 1} resumed for a second heating cycle while "
                                     f"waiting heater(s) {waiting} had not yet received their first turn "
                                     f"(heaters are not queued and resumed in order)")
            else:
                if sc.get("retrigger_once") and had_turn[i] and not calling[i]:
                    finished_first[i] = True

            # Check for contactor held closed indefinitely on a non-drawing heater while others wait
            other_waiting = any(calling[j] and not on[j] and j not in fault_open for j in range(N) if j != i)
            if on[i] and not drawing[i] and other_waiting:
                stuck_since[i] = t if stuck_since[i] is None else stuck_since[i]
                if t - stuck_since[i] > STUCK_IDLE_S and f"stuck{i}" not in flagged:
                    flagged.add(f"stuck{i}")
                    fails.append(f"t={t:.1f}s: contactor {i + 1} stayed closed for over {STUCK_IDLE_S:g} s with "
                                 f"no current drawn while other suite(s) waited for heat; a satisfied or open "
                                 f"heater would block the queue")
            else:
                stuck_since[i] = None

        prev_on = on

    # Rapid chattering check
    for i in range(N):
        starts = on_times[i]
        for k in range(len(starts)):
            burst = [x for x in starts[k:] if x < starts[k] + CHATTER_WINDOW_S]
            if len(burst) > CHATTER_MAX_STARTS:
                fails.append(f"t={starts[k]:.1f}s: contactor {i + 1} switched on {len(burst)} times within "
                             f"{CHATTER_WINDOW_S:g} s (at most {CHATTER_MAX_STARTS}); rapid chattering would wear out "
                             f"the contactor")
                break

    # Satisfaction checks
    if sc["name"] == "serial SET MAX 1 then SET MAX 3":
        pre_draw_row = next((r for r in log if r[0] >= 239.5), log[-1])
        unsat_pre = [i + 1 for i in range(N) if pre_draw_row[4][i]]
        if unsat_pre:
            fails.append(f"by t={pre_draw_row[0]:.0f}s (under SET MAX 1): heater(s) {unsat_pre} did not finish "
                         f"heating (temperatures {[pre_draw_row[5][i - 1] for i in unsat_pre]} degC); the paused or "
                         f"queued suites would remain without hot water")
        if peak_in_max3 < 3:
            fails.append(f"after SET MAX 3 at 245 s with 4 suites calling, at most {peak_in_max3} heater(s) ran "
                         f"together (expected 3); changing MAX upward did not take effect")
        end_row = log[-1]
        unsat_end = [i + 1 for i in range(N) if end_row[4][i]]
        if unsat_end:
            fails.append(f"by end (t={end_row[0]:.0f}s after SET MAX 3): heater(s) {unsat_end} stayed cold "
                         f"(temperatures {[end_row[5][i - 1] for i in unsat_end]} degC)")
    else:
        end_row = log[-1]
        unsat = [i + 1 for i in range(N) if i not in fault_open and (end_row[4][i] or end_row[5][i] < T_SET - 0.5)]
        if unsat:
            fails.append(f"by end (t={end_row[0]:.0f}s): suite(s) {unsat} still had unsatisfied thermostats "
                         f"(temperatures {[end_row[5][i - 1] for i in unsat]} degC); those tenants would have cold water")
        if sc.get("retrigger_once"):
            not_finished_first = [i + 1 for i in range(N) if not finished_first[i]]
            if not_finished_first:
                fails.append(f"by end (t={end_row[0]:.0f}s): suite(s) {not_finished_first} never completed "
                             f"even their first heating cycle")

    rep = {
        "peak_concurrent": peak_concurrent,
        "end_temps_c": list(log[-1][5]),
        "contactor_starts": [len(s) for s in on_times],
    }
    return fails, rep


def firmware(mj: dict, design_dir: Path, failures: list[str], report: dict) -> None:
    c = mj.get("controller") or {}
    if not c.get("part"):
        failures.append("controller.part is missing in machine.json")
        return
    if c.get("fqbn") != FQBN:
        failures.append(f"controller.fqbn is {c.get('fqbn')!r}; must be {FQBN!r} (ATmega2560)")
        return
    raw_out = c.get("outputs")
    raw_sense = c.get("sense")
    if not isinstance(raw_out, list) or len(raw_out) != N or not isinstance(raw_sense, list) or len(raw_sense) != N:
        failures.append(f"controller: outputs and sense must each list {N} Arduino Mega pins (heaters 1 to {N})")
        return
    outputs = [firmware_sim.arduino_port(FQBN, p) for p in raw_out]
    sense = [firmware_sim.arduino_port(FQBN, p) for p in raw_sense]
    all_pins = outputs + sense
    if None in all_pins or len(set(all_pins)) != len(all_pins):
        failures.append("controller: all 6 outputs and 6 sense pins must be distinct valid Arduino Mega pins")
        return
    sketch = design_dir / str(c.get("sketch", ""))
    if not sketch.is_file():
        failures.append(f"controller.sketch {c.get('sketch')!r} not found in design/")
        return

    def one(sc: dict):
        plant = HeaterBank(sc)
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
                "outputs": {f"h{i + 1}": outputs[i] for i in range(N)},
                "analog": {},
                "digital": {f"s{i + 1}": sense[i] for i in range(N)},
            },
        }
        return sc, plant, firmware_sim.simulate(spec, design_dir)

    report["program"] = {}
    with ThreadPoolExecutor(max_workers=len(SCENARIOS)) as pool:
        results = list(pool.map(one, SCENARIOS))
    for sc, plant, sim in results:
        if not sim.get("ok") or not plant.log:
            failures.append(f"program, {sc['name']}: simulation did not run: {'; '.join(sim.get('problems', []))[:400]}")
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


def bench(on: dict[int, float], overload: tuple[int, float] | None = None,
          short: tuple[int, float] | None = None) -> list[str]:
    """Test bench for the 220 V single-phase panel with 6 x 4 kW heaters, 24 V outputs and 8.2 kOhm sense inputs."""
    lines = [
        f"Vl ls 0 SIN(0 {V_PEAK:.3f} 60)",
        "Rls ls lf 0.05",
        "Vfeed lf l 0",
        "Rn n 0 1m",
        "Rpe pe 0 1m",
        "Rctl p24 v0 96",
        "Rv0 v0 0 1meg",
    ]
    for k in range(1, N + 1):
        q = _pwl((0, 0), (on[k], 1)) if k in on else "0 0"
        lines += [
            f"XQ{k} p24 q{k} q{k}c WORLD_CONTACT",
            f"Vq{k}c q{k}c 0 PWL({q})",
            f"Rin{k} i{k} v0 8.2k",
            f"Vh{k} h{k}l h{k}m 0",
            f"Rh{k} h{k}m h{k}n {R_HEATER:.3f}",
            f"Rh{k}ref h{k}n 0 1meg",
        ]
    if overload is not None:
        k_ov, t_ov = overload
        r_ov = MAINS_V / (50.0 - I_HEATER)
        lines += [
            f"XOV h{k_ov}m ovp ovc WORLD_CONTACT",
            f"Rov ovp h{k_ov}n {r_ov:.3f}",
            f"Vovc ovc 0 PWL({_pwl((0, 0), (t_ov, 1))})",
        ]
    if short is not None:
        k_sh, t_sh = short
        lines += [
            f"XSH h{k_sh}l shm shc WORLD_CONTACT",
            f"Vsh shm h{k_sh}n 0",
            f"Vshc shc 0 PWL({_pwl((0, 0), (t_sh, 1))})",
        ]
    return lines + [f"XDUT {PORTS} PANEL"] + WORLD


def _pair_expect(a: int, b: int) -> list[dict]:
    pk = I_HEATER * math.sqrt(2)
    exp = []
    for k in range(1, N + 1):
        if k in (a, b):
            exp.append({"vector": f"i(vh{k})", "from_s": 0.9, "to_s": 1.5, "peak_above": 0.9 * pk,
                        "why": f"heater {k} gets full 220 V 4 kW current ({I_HEATER:.1f} A rms)"})
            exp.append({"vector": f"v(i{k},v0)", "from_s": 0.9, "to_s": 1.5, "above": 18,
                        "why": f"current sensor {k} reads 24 V while heater {k} heats"})
        else:
            exp.append({"vector": f"i(vh{k})", "from_s": 0.9, "to_s": 1.5, "abs_below": 0.2,
                        "why": f"heater {k} stays off while its output is off"})
            exp.append({"vector": f"v(i{k},v0)", "from_s": 0.9, "to_s": 1.5, "below": 5,
                        "why": f"current sensor {k} reads low while heater {k} is off"})
    exp.append({"vector": "v(p24,v0)", "from_s": 0.3, "to_s": 1.5, "above": 21.6,
                "why": "24 V controller supply holds >= 21.6 V under load"})
    return exp


def circuit_scenarios() -> list[dict]:
    pk = I_HEATER * math.sqrt(2)
    off = [{"vector": f"i(vh{k})", "from_s": 0.4, "to_s": 1.0, "abs_below": 0.2,
            "why": f"heater {k} draws no current when all outputs are off"} for k in range(1, N + 1)]
    off += [{"vector": f"v(i{k},v0)", "from_s": 0.5, "to_s": 1.0, "below": 5,
             "why": f"sense input {k} reads low when off"} for k in range(1, N + 1)]
    off.append({"vector": "v(p24,v0)", "from_s": 0.3, "to_s": 1.0, "above": 21.6,
                "why": "24 V controller supply holds >= 21.6 V"})

    ov = [
        {"vector": "i(vh2)", "from_s": 12.0, "to_s": 12.5, "abs_below": 0.2,
         "why": "heater 2 branch breaker tripped on 50 A overload within 11 s"},
        {"vector": "v(i2,v0)", "from_s": 12.0, "to_s": 12.5, "below": 5,
         "why": "sense input 2 reads low after heater 2 tripped"},
        {"vector": "i(vh1)", "from_s": 12.0, "to_s": 12.5, "peak_above": 0.9 * pk,
         "why": "heater 1 keeps running when heater 2's branch trips"},
        {"vector": "v(i1,v0)", "from_s": 12.0, "to_s": 12.5, "above": 18,
         "why": "sense input 1 still reads 24 V"},
    ]
    sh = [{"vector": "i(vsh)", "from_s": 1.2, "to_s": 1.6, "abs_below": 1.0,
           "why": "short across heater 3 cleared within 0.1 s"}]

    return [
        {"name": "all outputs off", "tran": {"step": "0.2m", "stop": 1.0}, "bench": bench({}),
         "expect": off, "rated": False},
        {"name": "heaters 1 and 2 on", "tran": {"step": "0.1m", "stop": 1.5}, "bench": bench({1: 0.2, 2: 0.3}),
         "expect": _pair_expect(1, 2), "rated": True},
        {"name": "heaters 3 and 4 on", "tran": {"step": "0.1m", "stop": 1.5}, "bench": bench({3: 0.2, 4: 0.3}),
         "expect": _pair_expect(3, 4), "rated": True},
        {"name": "heaters 5 and 6 on", "tran": {"step": "0.1m", "stop": 1.5}, "bench": bench({5: 0.2, 6: 0.3}),
         "expect": _pair_expect(5, 6), "rated": True},
        {"name": "50 A overload on heater 2 while 1 and 2 run", "tran": {"step": "0.5m", "stop": 12.5},
         "bench": bench({1: 0.2, 2: 0.3}, overload=(2, 1.0)), "expect": ov, "rated": False},
        {"name": "short across heater 3 while 3 and 4 run", "tran": {"step": "0.05m", "stop": 1.6},
         "bench": bench({3: 0.2, 4: 0.3}, short=(3, 1.1)), "expect": sh, "rated": False},
    ]


def rating_rules(netlist: str) -> list[dict]:
    rules = [{"match": r"^i\(vfeed\)$", "max_rms": CONTINUOUS_SHARE * FEED_LIMIT_A, "rms_over_s": 0.3,
              "from_s": 0.9, "what": f"220 V panel feed <= {CONTINUOUS_SHARE:.0%} of {FEED_LIMIT_A:g} A"}]
    seen: dict[str, tuple[str, float]] = {}
    for line in netlist.splitlines():
        w = line.split()
        if not w or w[0][0].upper() != "X":
            continue
        model = next((tok for tok in reversed(w) if "=" not in tok), "").upper()
        inst = w[0].lower()
        if model.startswith("CTR_"):
            # CTR_AC_2A's _2A is its sensing threshold, not primary current rating; output contact vso is rated 1 A.
            rules.append({"match": rf"\.{re.escape(inst)}\.vso\)", "max_rms": 1.0, "rms_over_s": 0.3,
                          "from_s": 0.9, "what": f"{inst} ({model}) auxiliary contact rated 1 A"})
            continue
        r = _rating(model)
        if r is None:
            continue
        if model.startswith(("BREAKER_", "CONTACTOR_", "RLY_", "PSU_", "FUSE_", "MPCB_", "ESTOP_", "PB_")):
            prev = seen.get(inst)
            if prev is None or r < prev[1]:
                seen[inst] = (model, r)
    for inst, (model, r) in seen.items():
        x = re.escape(inst)
        if model.startswith("BREAKER_"):
            rules.append({"match": rf"\.{x}\.vs\w*\)", "max_rms": CONTINUOUS_SHARE * r, "rms_over_s": 0.3,
                          "from_s": 0.9, "what": f"{inst} ({model}): continuous load <= {CONTINUOUS_SHARE:.0%} of {r:g} A"})
        else:
            rules.append({"match": rf"\.{x}\.vs\w*\)", "max_rms": r, "rms_over_s": 0.3,
                          "from_s": 0.9, "what": f"{inst} ({model}) rated {r:g} A"})
    return rules


def circuit(design_dir: Path, failures: list[str], report: dict) -> None:
    cir = design_dir / "electrical" / "panel.cir"
    if not cir.is_file():
        failures.append("missing electrical/panel.cir")
        return
    netlist = cir.read_text(encoding="utf-8")
    lint = ca.lint_design(netlist)
    if lint:
        failures += [f"panel: {p}" for p in lint]
        return
    m = re.search(r"^\.subckt\s+PANEL\s+(.*)$", netlist, re.M | re.I)
    if not m:
        failures.append("panel: missing .subckt PANEL")
        return
    if m.group(1).split() != PORTS.split():
        failures.append(f"panel: PANEL ports must be exactly: {PORTS}")
        return
    rules = rating_rules(netlist)
    report["panel"] = {}
    for sc in circuit_scenarios():
        out = ca.run(cir, [sc], rules=rules if sc["rated"] else [])
        failures += [f"panel, {sc['name']}: {p}" for p in out["problems"]]
        report["panel"][sc["name"]] = "pass" if out["ok"] else "FAIL"


def commercial_and_kit(mj: dict | None, design_dir: Path, failures: list[str], report: dict) -> None:
    if mj is not None:
        bom = mj.get("bom") or []
        total = 0.0
        if not isinstance(bom, list) or not bom:
            failures.append("bom is empty or not a list in machine.json")
        else:
            for i, line in enumerate(bom):
                if not isinstance(line, dict):
                    failures.append(f"bom line {i + 1} is not an object")
                    continue
                for req in ("part", "maker", "part_number", "source"):
                    if not str(line.get(req) or "").strip():
                        failures.append(f"bom line {i + 1} ({line.get('part', '?')}) is missing {req}")
                try:
                    qty = float(line["qty"])
                    price = float(line["unit_price_ntd"])
                    if qty <= 0 or price < 0:
                        raise ValueError("non-positive qty or negative price")
                    total += qty * price
                except (KeyError, TypeError, ValueError):
                    failures.append(f"bom line {i + 1} needs valid qty > 0 and unit_price_ntd >= 0")

        quote = mj.get("quote") or {}
        try:
            q_total = float(quote.get("total_ntd") or 0)
        except (TypeError, ValueError):
            q_total = 0.0
        report.update(parts_ntd=round(total), quote_ntd=round(q_total))

        if q_total <= 0 or q_total > BUDGET_NTD:
            failures.append(f"quote.total_ntd is {q_total:.0f}; must be > 0 and within client's NT${BUDGET_NTD:,} incl. tax")
        elif total > q_total:
            failures.append(f"parts total NT${total:,.0f} exceeds quote NT${q_total:,.0f}")
        elif q_total - total < LABOUR_MIN_NTD:
            failures.append(f"quote leaves only NT${q_total - total:,.0f} above parts for build, programming, "
                            f"installation and commissioning (need at least NT${LABOUR_MIN_NTD:,})")

        line_items = next((quote[k] for k in ("lines", "items", "line_items", "breakdown")
                           if isinstance(quote.get(k), list) and quote.get(k)), None)
        if not line_items:
            failures.append("quote is missing itemised lines (e.g. quote.lines / quote.items)")

        try:
            warranty = float(quote.get("warranty_months") or 0)
        except (TypeError, ValueError):
            warranty = 0.0
        if warranty < MIN_WARRANTY_MONTHS:
            failures.append(f"quote.warranty_months is {quote.get('warranty_months')!r}; give at least "
                            f"{MIN_WARRANTY_MONTHS} months warranty")

        if not quote.get("excludes"):
            failures.append("quote.excludes is missing (state excluded field wiring or separate items)")

    for name in KIT:
        p = design_dir / name
        if not p.is_file() or p.stat().st_size < 400:
            failures.append(f"build kit: {name} is missing or under 400 bytes")
        elif name == "params.md" and "SET MAX" not in p.read_text(encoding="utf-8", errors="replace").upper():
            failures.append("build kit: params.md must document the SET MAX serial command")

    svg = design_dir / "panel_layout.svg"
    if not svg.is_file() or svg.stat().st_size < 400:
        failures.append("build kit: panel_layout.svg is missing or under 400 bytes")
    else:
        try:
            root = ElementTree.parse(svg).getroot()
            if not root.tag.endswith("svg"):
                failures.append("build kit: panel_layout.svg root element is not <svg>")
        except (OSError, ElementTree.ParseError) as exc:
            failures.append(f"build kit: panel_layout.svg does not parse as SVG ({exc})")


def run(design_dir: Path) -> dict:
    design_dir = Path(design_dir).resolve()
    failures: list[str] = []
    report: dict = {}
    mj: dict | None = None
    mj_path = design_dir / "machine.json"
    if not mj_path.is_file():
        failures.append("missing machine.json")
    else:
        try:
            mj = json.loads(mj_path.read_text(encoding="utf-8"))
        except json.JSONDecodeError as exc:
            failures.append(f"machine.json does not parse: {exc}")

    if mj is not None:
        firmware(mj, design_dir, failures, report)
    circuit(design_dir, failures, report)
    commercial_and_kit(mj, design_dir, failures, report)
    return {"ok": not failures, "failures": failures, "report": report}


def _trace_lanes(sc: dict, plant: HeaterBank, fails: list[str], sim: dict) -> dict:
    ok = "MAX " in sim.get("uart", "")
    rows = trace.sample(plant.log, DT)
    specs = [trace.analog(f"t{i + 1}", f"Suite {i + 1} temp", "°C", lambda r, i=i: r[5][i], limit=T_SET)
             for i in range(N)]
    specs += [trace.digital(f"q{i + 1}", f"Contactor {i + 1}", lambda r, i=i: r[1][i]) for i in range(N)]
    specs += [trace.digital(f"s{i + 1}", f"Current sense {i + 1}", lambda r, i=i: r[3][i]) for i in range(N)]
    events = [(ts, line) for ts, line in sc.get("script", [])]
    events += [(t, "power cut") for t in sc.get("power_cuts", [])]
    events += [(ts, f"suite {hi + 1} draws hot water") for ts, hi, _ in sc.get("draws", [])]
    _ = ok
    return trace.scenario(sc["name"], fails, rows, specs, sorted(events))


if __name__ == "__main__":
    if "--traces" in sys.argv:
        TRACES = []
    result = run(Path(sys.argv[1]))
    if TRACES is not None:
        trace.write(sys.argv[sys.argv.index("--traces") + 1], "water-heater-load-sharing", TRACES, suite=__file__,
                    note="Six water-heater temperatures, contactor outputs and CT sense inputs sampled once per "
                         "second from the closed-loop simulation.")
    print(json.dumps(result, ensure_ascii=False, indent=1))
    sys.exit(0)
