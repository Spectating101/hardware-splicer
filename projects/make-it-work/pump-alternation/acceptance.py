"""Acceptance suite for the three-pump alternating pressure panel (Tasker, 17 June 2026, NT$30,000).

    PYTHONPATH=src python projects/make-it-work/pump-alternation/acceptance.py <design_dir>

The controller program runs in a simulated chip (firmware_sim, simavr) in closed loop with a simulated pump set
(firmware_sim's plant link, every 20 ms): three fixed-speed centrifugal pumps on their curves, a 100 L diaphragm tank
at the design's precharge, a machine drawing a scripted demand through an orifice, a float switch on the supply tank,
motor-breaker auxiliary contacts, and the pressure sensor at the design's scaling. HS then judges what happened to the
water: pressure held within the band, never over 5 bar, pump starts spaced and alternated, no dry running, a tripped
pump left out, the alarm. The panel circuit runs in ngspice (circuit_acceptance) on 220 V three-phase with three
2.2 kW motors. Prints JSON {"ok", "failures", "report"}; exit 0 only when ok.
"""
from __future__ import annotations

import json
import math
import re
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from hardware_splicer import acceptance_trace as trace
from hardware_splicer import circuit_acceptance as ca
from hardware_splicer import firmware_sim

TRACES: list | None = None   # set by --traces: each scenario's process lanes, for people to look at

LABOUR_RATE_NTD = 600
LABOUR_HOURS = 16
BUDGET_NTD = 30_000
N = 3
H0_BAR = 60.0 / 10.2            # shut-off head, 60 m
QMAX = 12.0                     # m3/h at no head
TANK_L = 100.0
PIPE_L_PER_BAR = 0.5            # pipe and hose compliance
Q_REF_BAR = 4.0                 # demand is quoted at 4 bar; the machine is an orifice
SP_DEFAULT = 4.0
BAND = 0.8
P_ABS_MAX = 5.0
LOW_S = 5.0
START_GAP_S = 2.0
RESTART_S = 60.0
FAULT_S = 5.0
STOP_S = 2.0
RECOVER_S = 60.0
SP_GRACE_S = 30.0
FROM_S = 30.0
DT = 0.02
MOTOR_W = 2200.0
I_MOTOR = MOTOR_W / (math.sqrt(3) * 220 * 0.8 * 0.85)     # 8.5 A
R_PHASE = (220 / math.sqrt(3)) / I_MOTOR
VPH = 179.6
CONTINUOUS_SHARE = 0.8
FQBNS = ("arduino:avr:uno", "arduino:avr:mega")
KIT = ("wiring.md", "panel_layout.svg", "params.md", "test_procedure.md")
PORTS = "l1 l2 l3 pe p24 v0 q1 q2 q3 h1 h2 h3 m1u m1v m1w m2u m2v m2w m3u m3v m3w"
WORLD = [".subckt WORLD_CONTACT a b ctl", "S1 a b ctl 0 HS_SW_LOGIC", ".ends"]

SCENARIOS = [
    {"name": "a working day", "seconds": 360.0, "demand": [(0, 1), (40, 6), (100, 12), (180, 16), (260, 4), (300, 0)]},
    {"name": "a long light demand", "seconds": 420.0, "demand": [(0, 1.5)], "turns": True},
    {"name": "a running pump's motor breaker trips", "seconds": 300.0, "demand": [(0, 12)], "trip_at": 60.0},
    {"name": "supply tank low, then the sensor wire breaks", "seconds": 300.0, "demand": [(0, 6)],
     "low": (80.0, 140.0), "open_at": 220.0},
    {"name": "set pressure changed to 3.0 bar, then a power cut", "seconds": 260.0, "demand": [(0, 6)],
     "script": [[100.0, "SET P 3.0"]], "power_cuts": [170.0]},
    {"name": "the pressure transmitter fails high", "seconds": 260.0, "demand": [(0, 6)], "high_at": 200.0},
]
CHATTER_S, CHATTER_EVERY_S = 3.0, 0.3     # the float bounces on the waves for 3 s each time the level crosses it


class PumpSet:
    """Three pumps, a diaphragm tank and a machine on one header; volumes in litres, pressure in bar (gauge)."""

    def __init__(self, sc: dict, precharge: float, v0: float, k: float, full_scale_v: float = 5.0):
        self.sc, self.p0, self.v0, self.k, self.full = sc, precharge, v0, k, full_scale_v
        self.t, self.vw, self.p = 0.0, 0.0, 0.0
        self.speed = [0.0] * N
        self.tripped = [False] * N
        self.trip_pump: int | None = None
        self.log: list[tuple] = []

    def _p_of_v(self, v: float) -> float:
        c, tank, p0 = PIPE_L_PER_BAR, TANK_L, self.p0
        if v <= c * p0:
            return v / c
        b = c + tank - v
        return (-b + math.sqrt(b * b + 4 * c * (tank * p0 + v))) / (2 * c)

    def demand(self, t: float) -> float:
        q = 0.0
        for ts, val in self.sc["demand"]:
            if t >= ts:
                q = val
        return q

    def has_water(self, t: float) -> bool:
        lo = self.sc.get("low")
        return not (lo and lo[0] <= t < lo[1])

    def float_reads_water(self, t: float) -> bool:
        """The float switch: what has_water says, except that it bounces on the waves for a few seconds each time
        the level crosses it, falling and rising."""
        lo = self.sc.get("low")
        if lo:
            if lo[0] - CHATTER_S <= t < lo[0]:
                return int((t - lo[0] + CHATTER_S) // CHATTER_EVERY_S) % 2 == 0
            if lo[1] <= t < lo[1] + CHATTER_S:
                return int((t - lo[1]) // CHATTER_EVERY_S) % 2 == 1
        return self.has_water(t)

    def step(self, t: float, outs: dict) -> dict:
        dt, self.t = max(0.0, t - self.t), t
        on = [outs.get(f"pump{i + 1}", 0.0) > 0.5 for i in range(N)]
        trip_at = self.sc.get("trip_at")
        if trip_at is not None and self.trip_pump is None and t >= trip_at:
            running = [i for i in range(N) if on[i] and self.speed[i] > 0.5]
            if running:
                self.trip_pump = running[0]
                self.tripped[running[0]] = True
        water = self.has_water(t)
        sub = 5
        for _ in range(sub):
            h = dt / sub
            flow = 0.0
            for i in range(N):
                target = 1.0 if on[i] and not self.tripped[i] else 0.0
                tau = 0.5 if target > self.speed[i] else 1.5
                self.speed[i] += (target - self.speed[i]) * min(1.0, h / tau)
                s = self.speed[i]
                if water and s > 0.05:
                    flow += QMAX * s * math.sqrt(max(0.0, 1.0 - self.p / (H0_BAR * s * s)))
            draw = self.demand(t) * math.sqrt(max(self.p, 0.0) / Q_REF_BAR)
            self.vw = max(0.0, self.vw + (flow - draw) / 3.6 * h)
            self.p = self._p_of_v(self.vw)
        broken = self.sc.get("open_at") is not None and t >= self.sc["open_at"]
        high = self.sc.get("high_at") is not None and t >= self.sc["high_at"]
        if broken:
            volts = 0.0
        elif high:   # the transmitter fails to 22 mA, over its 20 mA top (NAMUR NE 43)
            volts = min(self.full, 5.5 * self.v0) if self.v0 > 0 else self.full
        else:
            volts = min(self.full, self.v0 + self.k * self.p)
        self.log.append((t, self.p, tuple(on), outs.get("alarm", 0.0) > 0.5, water, tuple(self.tripped)))
        return {"analog": {"pressure": volts},
                "digital": {**{f"ok{i + 1}": int(not self.tripped[i]) for i in range(N)},
                            "level": int(self.float_reads_water(t))}}


def _setpoint(sc: dict, t: float, uart_ok: bool) -> tuple[float, bool]:
    """The set pressure in force at t, and whether t is inside the grace after it was lowered."""
    sp, grace = SP_DEFAULT, False
    for ts, line in sc.get("script", []):
        m = re.match(r"SET P ([\d.]+)", line)
        if m and uart_ok and t >= ts:
            new = float(m.group(1))
            grace = grace or (new < sp and t < ts + SP_GRACE_S)
            sp = new
    return sp, grace


def _trace(sc: dict, log: list[tuple], t0: float, t1: float, every_s: float = 2.0) -> str:
    """The pressure, the pumps running and the demand every few seconds over a window, for a failure message."""
    demand, out, next_t = PumpSet(sc, 1, 0, 0).demand, [], max(t0, 0.0)
    for t, p, on, *_ in log:
        if t >= next_t and t <= t1 + 1e-9:
            out.append(f"{t:.0f}s {p:.2f} bar pumps {[i + 1 for i in range(N) if on[i]] or 'none'} {demand(t):g} m3/h")
            next_t = t + every_s
    return "; ".join(out)


def judge(sc: dict, log: list[tuple], uart: str) -> tuple[list[str], dict]:
    fails: list[str] = []
    replies_ok = all(f"P {float(re.match(r'SET P ([\d.]+)', line).group(1)):.2f}" in uart
                     for _, line in sc.get("script", []))
    if not replies_ok:
        fails.append(f"the serial commands {[line for _, line in sc['script']]} were not answered 'P <bar>' with two "
                     f"decimals (the program printed: {uart[-200:]!r})")
    lo = sc.get("low")
    open_at = sc.get("open_at")
    high_at = sc.get("high_at")
    cuts = list(sc.get("power_cuts") or [])
    trip_t = next((r[0] for r in log if any(r[5])), None)
    trip_i = next((i for i in range(N) if log[-1][5][i]), None)

    def excused(t: float) -> bool:
        return bool((lo and lo[0] <= t < lo[1] + RECOVER_S) or (open_at is not None and t >= open_at)
                    or (high_at is not None and t >= high_at) or any(c <= t < c + SP_GRACE_S for c in cuts))

    low_since = None
    starts: list[list[float]] = [[] for _ in range(N)]
    prev = (False,) * N
    dry = [0.0] * N
    worst_low, p_min, p_max = 0.0, 99.0, 0.0
    flagged = set()
    for t, p, on, alarm, water, tripped in log:
        sp, grace = _setpoint(sc, t, replies_ok)
        p_max = max(p_max, p)
        if p > P_ABS_MAX and "abs" not in flagged:
            flagged.add("abs")
            fails.append(f"t={t:.1f}s: the header reached {p:.2f} bar, over the {P_ABS_MAX:g} bar the machine allows")
        if t >= FROM_S and not grace and p > sp + BAND and "high" not in flagged:
            flagged.add("high")
            fails.append(f"t={t:.1f}s: {p:.2f} bar is more than {BAND:g} bar over the {sp:g} bar set pressure")
        if t >= FROM_S and not excused(t):
            p_min = min(p_min, p)
            if p < sp - BAND:
                low_since = t if low_since is None else low_since
                worst_low = max(worst_low, t - low_since)
                if t - low_since > LOW_S and "low" not in flagged:
                    flagged.add("low")
                    fails.append(f"t={t:.1f}s: the pressure has been under {sp - BAND:.1f} bar (set {sp:g} minus "
                                 f"{BAND:g}) for {LOW_S:g} s; it is {p:.2f} bar (demand {PumpSet(sc, 1, 0, 0).demand(t):g} "
                                 f"m3/h). What happened: {_trace(sc, log, low_since - 10, t)}")
            else:
                low_since = None
        for i in range(N):
            if on[i] and not prev[i]:
                starts[i].append(t)
            if on[i] and not water:
                dry[i] += DT
        prev = on
    every = sorted((t, i) for i in range(N) for t in starts[i])
    for (t1, i1), (t2, i2) in zip(every, every[1:]):
        if t2 - t1 < START_GAP_S and i1 != i2:
            fails.append(f"t={t2:.1f}s: pumps {i1 + 1} and {i2 + 1} started {t2 - t1:.2f} s apart (at least "
                         f"{START_GAP_S:g} s)")
            break
    for i in range(N):
        for a, b in zip(starts[i], starts[i][1:]):
            if b - a < RESTART_S and not any(a < c <= b for c in cuts):   # a restart after a power cut is allowed
                fails.append(f"t={b:.1f}s: pump {i + 1} restarted {b - a:.1f} s after its last start (at least "
                             f"{RESTART_S:g} s: at most 60 starts an hour)")
                break
        if dry[i] > STOP_S:
            fails.append(f"pump {i + 1} ran {dry[i]:.1f} s while the supply tank was low (stop within {STOP_S:g} s)")
    # faults: outputs off and alarm on
    faults = []
    if trip_t is not None:
        faults.append((trip_t, sc["seconds"], f"pump {trip_i + 1}'s motor breaker tripped", [trip_i]))
    if lo:
        faults.append((lo[0], lo[1], "the supply tank ran low", list(range(N))))
    if open_at is not None:
        faults.append((open_at, sc["seconds"], "the pressure sensor wire broke", list(range(N))))
    if high_at is not None:
        faults.append((high_at, sc["seconds"], "the pressure transmitter failed high (22 mA)", list(range(N))))
    for t0, t1, what, must_stop in faults:
        for t, p, on, alarm, water, tripped in log:
            if t0 + (FAULT_S if "tripped" in what else STOP_S) <= t < t1 and any(on[i] for i in must_stop):
                fails.append(f"t={t:.1f}s: {what} at {t0:.0f} s but output(s) "
                             f"{[i + 1 for i in must_stop if on[i]]} are still on")
                break
        for t, p, on, alarm, water, tripped in log:
            if t0 + FAULT_S <= t < t1 and not alarm:
                fails.append(f"t={t:.1f}s: {what} at {t0:.0f} s but the alarm output is off")
                break
    first_fault = min([f[0] for f in faults] + ([lo[0] - CHATTER_S] if lo else []), default=sc["seconds"])
    for t, p, on, alarm, water, tripped in log:
        if t < first_fault and alarm and t > 1.0:
            fails.append(f"t={t:.1f}s: the alarm is on with no fault")
            break
    if lo:
        back = [r for r in log if lo[1] <= r[0] < lo[1] + RECOVER_S and r[1] >= SP_DEFAULT - BAND]
        if not back:
            fails.append(f"the water came back at {lo[1]:.0f} s but the pressure did not recover to "
                         f"{SP_DEFAULT - BAND:.1f} bar within {RECOVER_S:g} s")
    if trip_t is None and sc.get("trip_at") is not None:
        fails.append(f"no pump was running at {sc['trip_at']:g} s with 12 m3/h drawn, so the trip could not be tested")
    if sc.get("turns"):
        counts = [len(s) for s in starts]
        if min(counts) < 2 or max(counts) - min(counts) > 1:
            fails.append(f"with the light demand the pumps started {counts} times: each must start at least twice, "
                         f"and none more than once more than another (alternation)")
    rep = {"pressure_bar": [round(p_min if p_min < 99 else 0, 2), round(p_max, 2)],
           "starts": [len(s) for s in starts], "longest_low_s": round(worst_low, 1)}
    return fails, rep


def _pin(fqbn: str, p) -> str | None:
    return firmware_sim.arduino_port(fqbn, p)


def firmware(mj: dict, design_dir: Path, failures: list[str], report: dict) -> None:
    c = mj.get("controller") or {}
    fqbn = c.get("fqbn")
    known = firmware_sim.controller(c.get("catalog_id", ""))
    if known is None:
        failures.append(f"controller.catalog_id {c.get('catalog_id')!r} is not in HS's controller catalogue "
                        f"(src/hardware_splicer/data/controllers.json): one of {sorted(firmware_sim.controllers())}")
        return
    if fqbn not in FQBNS or fqbn != known["fqbn"]:
        failures.append(f"controller.fqbn must be one of {FQBNS} and match the catalogue's {known['fqbn']} for "
                        f"{c['catalog_id']}")
        return
    try:
        pumps = [_pin(fqbn, p) for p in c["pumps"]]
        healthy = [_pin(fqbn, p) for p in c["healthy"]]
        alarm, level = _pin(fqbn, c["alarm"]), _pin(fqbn, c["level"])
        analog = str(c["pressure"]).upper()
    except (KeyError, TypeError):
        failures.append("controller: give pumps (3 pins), healthy (3 pins), alarm, level and pressure (A<n>)")
        return
    digital = pumps + healthy + [alarm, level]
    if len(pumps) != N or len(healthy) != N or None in digital or len(set(digital)) != len(digital):
        failures.append("controller: pumps, healthy, alarm and level must be distinct real pins of the board")
        return
    if not re.fullmatch(r"A\d{1,2}", analog) or _pin(fqbn, analog) in digital:
        failures.append("controller.pressure must be an analog pin like A0, not used for anything else")
        return
    ps = mj.get("pressure_sensor") or {}
    try:
        v0, k, rng = float(ps["volts_at_0_bar"]), float(ps["volts_per_bar"]), float(ps["range_bar"])
    except (KeyError, TypeError, ValueError):
        failures.append("pressure_sensor: give range_bar, volts_at_0_bar and volts_per_bar")
        return
    full = known["analog_full_scale_v"]
    if not (0 <= v0 < full and k > 0 and rng >= 6 and v0 + k * rng <= full + 1e-6):
        failures.append(f"pressure_sensor: the voltage must stay within 0-{full:g} V ({c['catalog_id']}'s analog "
                        f"input) over a range of at least 6 bar")
        return
    try:
        pre = float(mj["tank_precharge_bar"])
    except (KeyError, TypeError, ValueError):
        failures.append("tank_precharge_bar is missing")
        return
    if not 1.0 <= pre <= 4.0:
        failures.append("tank_precharge_bar must be 1.0 to 4.0")
        return
    sketch = design_dir / str(c.get("sketch", ""))
    if not sketch.is_file():
        failures.append(f"controller.sketch {c.get('sketch')} not found in design/")
        return

    def one(sc: dict):
        plant = PumpSet(sc, pre, v0, k, known["analog_full_scale_v"])
        spec = {"sketch": str(sketch), "fqbn": fqbn, "seconds": sc["seconds"], "script": sc.get("script", []),
                "power_cuts": sc.get("power_cuts", []),
                "pins": {}, "plant": {"dt_s": DT, "model": plant, "analog_full_scale_v": known["analog_full_scale_v"],
                                      "outputs": {f"pump{i + 1}": pumps[i] for i in range(N)} | {"alarm": alarm},
                                      "analog": {"pressure": analog},
                                      "digital": {f"ok{i + 1}": healthy[i] for i in range(N)} | {"level": level}}}
        return sc, plant, firmware_sim.simulate(spec, design_dir)

    report["program"] = {}
    with ThreadPoolExecutor(max_workers=len(SCENARIOS)) as pool:
        results = list(pool.map(one, SCENARIOS))
    for sc, plant, sim in results:
        if not sim.get("ok") or not plant.log:
            failures.append(f"program, {sc['name']}: did not run: {'; '.join(sim.get('problems', []))[:400]}")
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


def bench(on: dict[int, float], locked: float | None = None, short_at: float | None = None) -> list[str]:
    """on: pump -> time its output goes on."""
    lines = []
    for k, ph in ((1, 0), (2, -120), (3, 120)):
        lines += [f"Vl{k} l{k}s 0 SIN(0 {VPH} 60 0 0 {ph})", f"Rl{k} l{k}s l{k}f 0.05", f"Vfeed{k} l{k}f l{k} 0"]
    lines += ["Rpe pe 0 1m", "Rctl p24 v0 80", "Rv0 v0 0 1meg"]
    for n in range(1, N + 1):
        q = _pwl((0, 0), (on[n], 1)) if n in on else "0 0"
        lines += [f"XQ{n} p24 q{n} q{n}c WORLD_CONTACT", f"Vq{n}c q{n}c 0 PWL({q})", f"Rin{n} h{n} v0 8.2k"]
        for ph in "uvw":
            lines += [f"Vm{n}{ph} m{n}{ph} m{n}{ph}1 0", f"Rm{n}{ph} m{n}{ph}1 star{n} {R_PHASE:.3f}"]
            if locked is not None and n == 2:
                lines += [f"XLK{ph} m2{ph}1 lk{ph} lkc WORLD_CONTACT", f"Rlk{ph} lk{ph} star2 {R_PHASE / 5:.3f}"]
        lines.append(f"Rstar{n} star{n} 0 1meg")
    if locked is not None:
        lines.append(f"Vlkc lkc 0 PWL({_pwl((0, 0), (locked, 1))})")
    if short_at is not None:
        lines += ["XSH m3u shm shc WORLD_CONTACT", "Vsh shm m3v 0", f"Vshc shc 0 PWL({_pwl((0, 0), (short_at, 1))})"]
    return lines + [f"XDUT {PORTS} PUMPS"] + WORLD


def circuit_scenarios() -> list[dict]:
    pk = I_MOTOR * 1.414
    run3 = [{"vector": f"i(vm{n}{ph})", "from_s": 1.0, "to_s": 1.5, "peak_above": 0.9 * pk,
             "why": f"motor {n} phase {ph.upper()} at full current"} for n in (1, 2, 3) for ph in "uvw"]
    run3 += [{"vector": f"v(h{n},v0)", "from_s": 1.0, "to_s": 1.5, "above": 18, "why": f"healthy input {n} reads 24 V"}
             for n in (1, 2, 3)]
    run3 += [{"vector": "v(p24,v0)", "from_s": 0.3, "to_s": 1.5, "above": 21.6, "why": "controller supply holds 24 V"}]
    off = [{"vector": f"i(vm{n}u)", "from_s": 0.5, "to_s": 1.0, "abs_below": 0.2, "why": f"motor {n} off"}
           for n in (1, 2, 3)]
    locked = [{"vector": "i(vm2u)", "from_s": 12.0, "to_s": 12.5, "abs_below": 0.2,
               "why": "pump 2's motor breaker tripped on the locked rotor"},
              {"vector": "v(h2,v0)", "from_s": 12.0, "to_s": 12.5, "below": 5, "why": "healthy input 2 reads 0"},
              {"vector": "i(vm1u)", "from_s": 12.0, "to_s": 12.5, "peak_above": 0.9 * pk, "why": "pump 1 runs on"},
              {"vector": "i(vm3u)", "from_s": 12.0, "to_s": 12.5, "peak_above": 0.9 * pk, "why": "pump 3 runs on"}]
    short = [{"vector": "i(vsh)", "from_s": 1.2, "to_s": 1.5, "abs_below": 1, "why": "short cleared in 0.1 s"},
             ]
    return [
        {"name": "three pumps on, half a second apart", "tran": {"step": "0.1m", "stop": 1.5},
         "bench": bench({1: 0.2, 2: 0.5, 3: 0.8}), "expect": run3, "rated": True},
        {"name": "all outputs off", "tran": {"step": "0.2m", "stop": 1.0}, "bench": bench({}), "expect": off,
         "rated": False},
        {"name": "pump 2's rotor locks", "tran": {"step": "0.5m", "stop": 12.5},
         "bench": bench({1: 0.2, 2: 0.5, 3: 0.8}, locked=1.0), "expect": locked, "rated": False},
        {"name": "short across pump 3 with all three running", "tran": {"step": "0.05m", "stop": 1.6},
         "bench": bench({1: 0.2, 2: 0.5, 3: 0.8}, short_at=1.1),
         "expect": short, "rated": False},
    ]


def rating_rules(netlist: str) -> list[dict]:
    rules = [{"match": rf"^i\(vfeed{k}\)$", "max_rms": CONTINUOUS_SHARE * 50, "rms_over_s": 0.3, "from_s": 1.1,
              "what": f"the 50 A feed, phase {k}"} for k in (1, 2, 3)]
    for line in netlist.splitlines():
        w = line.split()
        if not w or w[0][0].upper() != "X":
            continue
        model, x = w[-1].upper(), re.escape(w[0].lower())
        r = _rating(model)
        if r is None:
            continue
        if model.startswith("BREAKER_"):
            rules.append({"match": rf"\.{x}\.vs\w*\)", "max_rms": CONTINUOUS_SHARE * r, "rms_over_s": 0.3,
                          "from_s": 1.1, "what": f"{w[0].lower()} ({model}): continuous load at most "
                                                f"{CONTINUOUS_SHARE:.0%} of {r:g} A"})
        elif model.startswith(("MPCB_", "CONTACTOR_", "RLY_", "PSU_", "FUSE_")):
            rules.append({"match": rf"\.{x}\.vs\w*\)", "max_rms": r, "rms_over_s": 0.3, "from_s": 1.1,
                          "what": f"{w[0].lower()} ({model}) rated {r:g} A"})
    return rules


def circuit(design_dir: Path, failures: list[str], report: dict) -> None:
    cir = design_dir / "electrical" / "pumps.cir"
    if not cir.is_file():
        failures.append("missing electrical/pumps.cir")
        return
    netlist = cir.read_text(encoding="utf-8")
    lint = ca.lint_design(netlist)
    if lint:
        failures += [f"panel: {p}" for p in lint]
        return
    m = re.search(r"^\.subckt\s+PUMPS\s+(.*)$", netlist, re.M | re.I)
    if not m:
        failures.append("panel: no .subckt PUMPS")
        return
    if m.group(1).split() != PORTS.split():
        failures.append(f"panel: the PUMPS ports must be exactly: {PORTS}")
        return
    rules = rating_rules(netlist)
    report["panel"] = {}
    for sc in circuit_scenarios():
        out = ca.run(cir, [sc], rules=rules if sc["rated"] else [])
        failures += [f"panel: {p}" for p in out["problems"]]
        report["panel"][sc["name"]] = "pass" if out["ok"] else "FAIL"


def run(design_dir: Path) -> dict:
    design_dir = Path(design_dir).resolve()
    failures, report = [], {}
    try:
        mj = json.loads((design_dir / "machine.json").read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {"ok": False, "failures": ["missing machine.json"]}
    except json.JSONDecodeError as exc:
        return {"ok": False, "failures": [f"machine.json does not parse: {exc}"]}
    firmware(mj, design_dir, failures, report)
    circuit(design_dir, failures, report)
    bom = mj.get("bom") or []
    cir = design_dir / "electrical" / "pumps.cir"
    if cir.is_file():
        failures += [f"parts list: {p}" for p in ca.bom_covers_netlist(cir.read_text(encoding="utf-8"), bom)]
    total = 0.0
    for i, line in enumerate(bom):
        try:
            total += float(line["qty"]) * float(line["unit_price_ntd"])
        except (KeyError, TypeError, ValueError):
            failures.append(f"bom line {i + 1} needs qty and unit_price_ntd")
        if not line.get("source"):
            failures.append(f"bom line {i + 1} ({line.get('part', '?')}) has no Taiwan source")
    quote = mj.get("quote") or {}
    q_total = float(quote.get("total_ntd") or 0)
    report.update(parts_ntd=round(total), quote_ntd=round(q_total))
    if not bom:
        failures.append("bom is empty")
    if q_total <= 0 or q_total > BUDGET_NTD:
        failures.append(f"quote.total_ntd is {q_total:.0f}; it must be above 0 and within NT${BUDGET_NTD:,} incl. tax")
    elif total > q_total:
        failures.append(f"parts NT${total:,.0f} exceed the quote NT${q_total:,.0f}")
    elif q_total - total < LABOUR_RATE_NTD * LABOUR_HOURS:
        failures.append(f"the quote leaves NT${q_total - total:,.0f} over the parts for labour; panel building, "
                        f"programming and commissioning take at least {LABOUR_HOURS} h at NT${LABOUR_RATE_NTD}/h "
                        f"(NT${LABOUR_RATE_NTD * LABOUR_HOURS:,})")
    if not quote.get("warranty_months"):
        failures.append("quote.warranty_months is missing")
    if not quote.get("assumptions"):
        failures.append("quote.assumptions is missing (state the pump, supply and tank assumptions for the client)")
    for name in KIT:
        p = design_dir / name
        if not p.is_file() or p.stat().st_size < 400:
            failures.append(f"build kit: {name} is missing or nearly empty")
    return {"ok": not failures, "failures": failures, "report": report}


def _trace_lanes(sc: dict, plant: "PumpSet", fails: list[str], sim: dict) -> dict:
    ok = "P " in sim.get("uart", "")
    rows = trace.sample(plant.log, DT)
    specs = [trace.analog("pressure", "Header pressure", "bar", lambda r: r[1], limit=5.0,
                          band_of=lambda r: (_setpoint(sc, r[0], ok)[0] - 0.8, _setpoint(sc, r[0], ok)[0] + 0.8)),
             trace.analog("demand", "Machine demand", "m³/h", lambda r: plant.demand(r[0]))]
    specs += [trace.digital(f"pump{i + 1}", f"Pump {i + 1}", lambda r, i=i: r[2][i]) for i in range(N)]
    specs += [trace.digital("water", "Supply tank has water", lambda r: r[4]),
              trace.digital("alarm", "Alarm lamp", lambda r: r[3])]
    events = [(ts, line) for ts, line in sc.get("script", [])]
    events += [(t, label) for key, label in (("trip_at", "motor breaker trips"), ("open_at", "sensor wire breaks"),
                                             ("high_at", "transmitter fails high")) if (t := sc.get(key)) is not None]
    events += [(t, "power cut") for t in sc.get("power_cuts", [])]
    if sc.get("low"):
        events += [(sc["low"][0], "supply tank low"), (sc["low"][1], "water back")]
    return trace.scenario(sc["name"], fails, rows, specs, sorted(events))


if __name__ == "__main__":
    if "--traces" in sys.argv:
        TRACES = []
    result = run(Path(sys.argv[1]))
    if TRACES is not None:
        trace.write(sys.argv[sys.argv.index("--traces") + 1], "pump-alternation", TRACES, suite=__file__,
                    note="Header pressure against the band the suite holds it to (set pressure ± 0.8 bar, 5.0 bar "
                         "ceiling), the pumps' outputs and the alarm, sampled once a second from the closed-loop run.")
    print(json.dumps(result, ensure_ascii=False, indent=1))
    sys.exit(0 if result["ok"] else 1)
