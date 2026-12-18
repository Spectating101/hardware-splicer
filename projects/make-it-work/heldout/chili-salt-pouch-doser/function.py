"""Delivery checks for the Nantou chili-salt pouch doser (written by Gemini Neon, revised by HS).

Runs the design's own firmware in simavr against a closed-loop plant: a DC gearmotor shuttle on an H-bridge between a
home and a fill switch, a gate under the hopper whose flow lands in a cup with a lag (material in flight), a load cell
under the cup, and a motor current sense. Constants HS added or changed are marked (HS).
"""
from __future__ import annotations

import math
import random
import re
import zlib
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from hardware_splicer import firmware_sim

SUPPLY_V = 12.0             # the shuttle motor's rail
CONTROLLER_W = 2.0
WALL_MAX_W = 880.0          # 8 A x 110 V, the client's limit
SUSTAINED_TOL_W = 5.0
DT = 0.05
ON = 0.05
IN_FLIGHT_S = 0.35          # the plant's real time constant for material between gate and cup
NOISE_G = 0.5
DOSE_MIN_G, DOSE_MAX_G = 247.0, 253.0
MAX_CYCLE_S = 18.0
SLOW_MAX_CYCLE_S = 25.0     # (HS) an 18 g/s hopper cannot meet 18 s; the client's 18 s is at the normal flow
MIN_DOSES = 8
SLOW_MIN_DOSES = 7          # (HS)
MAX_CUP_G = 260.0
HARD_STOP_MAX_S = 1.0
STALL_MAX_S = 1.5           # (HS) a jam stall may be driven this long before the drive must come off
MAX_JAM_ATTEMPTS = 3        # (HS) the first stall plus at most two retries
FAULT_CLOSE_S = 4.0         # (HS) gate closed this long after a fault (or after opening, whichever is later)
SPILL_G_PER_POUCH = 1.0     # (HS) material landing outside the cup, allowed per pouch filled (at least 5 g a run)
TIP_TIME_S = 0.5
FILL_ZONE_MM = 5.0          # the cup is under the hopper within this distance of the fill end
WIPER_STALL_RANGE_A = (1.5, 12.0)

SCENARIOS = [
    {"name": "nominal_30g_s", "seconds": 200.0, "flow_g_s": 30.0},
    {"name": "slow_18g_s", "seconds": 200.0, "flow_g_s": 18.0},
    {"name": "fast_45g_s", "seconds": 200.0, "flow_g_s": 45.0},
    {"name": "shuttle_jam", "seconds": 200.0, "flow_g_s": 30.0, "jam_at": 60.0},
    {"name": "load_cell_frozen", "seconds": 200.0, "flow_g_s": 30.0, "freeze_on_cycle": 3},
    {"name": "hopper_empty", "seconds": 200.0, "flow_g_s": 30.0, "empty_at": 60.0},
]
DOSING = {"nominal_30g_s": (MAX_CYCLE_S, MIN_DOSES), "slow_18g_s": (SLOW_MAX_CYCLE_S, SLOW_MIN_DOSES),
          "fast_45g_s": (MAX_CYCLE_S, MIN_DOSES)}


def _f(x) -> float:
    if isinstance(x, bool):
        raise ValueError("a boolean is not a number")
    v = float(x)
    if not math.isfinite(v):
        raise ValueError("not a finite number")
    return v


def _req(d: dict, key: str, path: str, fails: list[str], lo: float | None = None, hi: float | None = None):
    if not isinstance(d, dict) or key not in d:
        fails.append(f"{path}.{key}: missing (a finite number)")
        return None
    try:
        v = _f(d[key])
    except (TypeError, ValueError):
        fails.append(f"{path}.{key}: must be a finite number, got {d[key]!r}")
        return None
    if (lo is not None and v < lo) or (hi is not None and v > hi):
        fails.append(f"{path}.{key}: {v:g} must be within {lo:g}-{hi:g}")
        return None
    return v


def _qty(line: dict) -> float:
    try:
        return _f(line.get("qty", 0))
    except (TypeError, ValueError):
        return 0.0


def _bom_line(lines: dict, path: str, pn, fails: list[str]) -> dict | None:
    if not isinstance(pn, str) or pn not in lines:
        fails.append(f"{path}.part_number: {pn!r} is not a part_number in the bom")
        return None
    if _qty(lines[pn]) < 1:
        fails.append(f"{path}.part_number: bom line {pn!r} needs a qty of at least 1")
    return lines[pn]


def _wiper_stall_range(line: dict) -> tuple[float, float]:
    sel = line.get("select")
    if isinstance(sel, dict) and isinstance(sel.get("i_draw_a"), list) and len(sel["i_draw_a"]) == 2:
        try:
            lo, hi = _f(sel["i_draw_a"][0]), _f(sel["i_draw_a"][1])
        except (TypeError, ValueError):
            return WIPER_STALL_RANGE_A
        if lo <= hi:
            return max(WIPER_STALL_RANGE_A[0], lo), min(WIPER_STALL_RANGE_A[1], hi)
    return WIPER_STALL_RANGE_A


def _pin(fqbn: str, x):
    if isinstance(x, bool) or x is None:
        return None
    if isinstance(x, str) and re.fullmatch(r"[Dd]\d{1,2}", x.strip()):
        x = int(x.strip()[1:])
    elif isinstance(x, str) and x.strip().isdigit():
        x = int(x.strip())
    return firmware_sim.arduino_port(fqbn, x.strip().upper() if isinstance(x, str) else x)


def hardware(mj: dict, bom: list) -> tuple[dict | None, list[str], dict]:
    fails: list[str] = []
    fn = mj.get("function")
    if not isinstance(fn, dict):
        return None, ["function: give an object with shuttle, gate and load_cell"], {}
    lines = {l["part_number"]: l for l in bom if isinstance(l, dict) and isinstance(l.get("part_number"), str)}
    shuttle, gate, lc = fn.get("shuttle"), fn.get("gate"), fn.get("load_cell")
    for k, v in (("shuttle", shuttle), ("gate", gate), ("load_cell", lc)):
        if not isinstance(v, dict):
            fails.append(f"function.{k}: missing (an object)")
    if fails:
        return None, fails, {}

    p = "function.shuttle"
    speed = _req(shuttle, "speed_mm_s", p, fails, 20.0, 200.0)
    travel = _req(shuttle, "travel_mm", p, fails, 100.0, 300.0)
    amps_run = _req(shuttle, "amps_running", p, fails, 0.05, 20.0)
    amps_stall = _req(shuttle, "amps_stall", p, fails, 0.1, 30.0)
    sense = _req(shuttle, "sense_volts_per_amp", p, fails, 0.005, 5.0)
    s_line = _bom_line(lines, p, shuttle.get("part_number"), fails)
    if amps_stall is not None and s_line and str(s_line.get("origin") or "").lower() == "salvaged" \
            and s_line.get("donor") == "car-wiper-window-motor":
        lo, hi = _wiper_stall_range(s_line)
        if not lo <= amps_stall <= hi:
            fails.append(f"function.shuttle.amps_stall: {amps_stall:g} A is outside the salvaged car-wiper-window-motor "
                         f"range {lo:g}-{hi:g} A (narrow it at pickup with select.i_draw_a)")
    if amps_run is not None and amps_stall is not None and amps_stall < amps_run:
        fails.append("function.shuttle.amps_stall: must be at least function.shuttle.amps_running")

    p = "function.gate"
    opens_in = _req(gate, "opens_in_s", p, fails, 0.05, 1.0)
    gate_w = _req(gate, "watts", p, fails, 0.5, 60.0)
    _bom_line(lines, p, gate.get("part_number"), fails)

    p = "function.load_cell"
    v0 = _req(lc, "volts_at_0_g", p, fails, 0.0, 50.0)
    v_per_g = _req(lc, "volts_per_g", p, fails, 0.0001, 0.5)
    _bom_line(lines, p, lc.get("part_number"), fails)
    if fails:
        return None, fails, {}
    hw = {"speed": speed, "travel": travel, "amps_run": amps_run, "amps_stall": amps_stall, "sense": sense,
          "opens_in": opens_in, "gate_w": gate_w, "v0": v0, "v_per_g": v_per_g}
    return hw, fails, {"peak_wall_w": round(SUPPLY_V * amps_stall + gate_w + CONTROLLER_W, 1),
                       "travel_s_one_way": round(travel / speed, 2)}


class DoserPlant:
    def __init__(self, hw: dict, sc: dict):
        self.hw, self.sc = hw, sc
        self.rng = random.Random(zlib.crc32(sc["name"].encode()))
        self.t = 0.0
        self.pos = 0.0
        self.cup = 0.0
        self.gate_frac = 0.0
        self.flight = 0.0
        self.spilled = 0.0
        self.tipping = 0.0
        self.tip_from = 0.0
        self.away = False
        self.cycle = 1
        self.cycle_start = 0.0
        self.frozen: float | None = None
        self.fault_at: float | None = None
        self.stall_run = 0.0
        self.stall_events: list[tuple[float, float]] = []  # (start, seconds) after the jam
        self.hard_run = 0.0
        self.doses: list[tuple[float, float]] = []  # (grams, cycle seconds)
        self.gate_open_since: float | None = None
        self.gate_windows: list[tuple[float, float]] = []  # (opened, closed)
        self.log: list[tuple] = []

    def step(self, t: float, outs: dict) -> dict:
        dt = max(0.0, t - self.t)
        self.t = t
        hw, sc = self.hw, self.sc
        fwd = min(1.0, max(0.0, float(outs.get("shuttle_fwd", 0.0))))
        rev = min(1.0, max(0.0, float(outs.get("shuttle_rev", 0.0))))
        gate_cmd = min(1.0, max(0.0, float(outs.get("gate", 0.0))))
        alarm = min(1.0, max(0.0, float(outs.get("alarm", 0.0))))

        target = 1.0 if gate_cmd > ON else 0.0
        if self.gate_frac < target:
            self.gate_frac = min(1.0, self.gate_frac + dt / hw["opens_in"])
        elif self.gate_frac > target:
            self.gate_frac = max(0.0, self.gate_frac - dt / hw["opens_in"])
        if target and self.gate_open_since is None:
            self.gate_open_since = t
        elif not target and self.gate_open_since is not None:
            self.gate_windows.append((self.gate_open_since, t))
            self.gate_open_since = None

        # Shuttle: the jam blocks forward travel at mid stroke; backing off is free, a retry stalls again (HS).
        jam = sc.get("jam_at") is not None and t >= sc["jam_at"]
        block = hw["travel"] / 2.0 if jam else hw["travel"]
        drive = fwd - rev if (fwd > ON) != (rev > ON) else 0.0
        stalled = hard = False
        vel = drive * hw["speed"]
        if vel > 0 and self.pos >= block:
            vel, stalled, hard = 0.0, True, not jam or self.pos >= hw["travel"]
        elif vel < 0 and self.pos <= 0.0:
            vel, stalled, hard = 0.0, True, True
        self.pos = max(0.0, min(block if vel > 0 else hw["travel"], self.pos + vel * dt))
        self.hard_run = self.hard_run + dt if hard else 0.0
        if stalled:
            if self.stall_run == 0.0 and jam and not hard:
                self.stall_events.append((t, 0.0))
            self.stall_run += dt
            if jam and not hard and self.stall_events:
                self.stall_events[-1] = (self.stall_events[-1][0], self.stall_run)
        else:
            self.stall_run = 0.0
        amps = hw["amps_stall"] * abs(drive) if stalled else hw["amps_run"] * abs(drive) if vel else 0.0

        # Material: gate -> in flight -> the cup if it is under the hopper, else spilled.
        empty = sc.get("empty_at") is not None and t >= sc["empty_at"]
        self.flight += (0.0 if empty else sc["flow_g_s"]) * self.gate_frac * dt
        landed = self.flight * min(1.0, dt / IN_FLIGHT_S)
        self.flight -= landed
        if self.pos >= hw["travel"] - FILL_ZONE_MM:
            self.cup += landed
        else:
            self.spilled += landed

        # Back home, the cup tips into the pouch while it stays at home; the dose is what actually tipped out, recorded
        # once when tipping ends or the shuttle leaves (HS: leaving early pours a short pouch and keeps the rest).
        at_home = self.pos <= 1.0
        if not at_home and self.pos > 2.0:
            self.away = True
        if at_home and self.away:
            self.away = False
            if self.cup > 1.0:
                self.tipping, self.tip_from = TIP_TIME_S, self.cup
        if self.tipping > 0.0:
            if at_home:
                poured = self.tip_from * min(1.0, dt / TIP_TIME_S)
                self.cup = max(0.0, self.cup - poured)
                self.tipping = max(0.0, self.tipping - dt)
                if self.tipping <= 1e-9:
                    self.cup = 0.0
            if self.tipping <= 1e-9 or not at_home:
                self.doses.append((self.tip_from - self.cup, t - self.cycle_start))
                self.tipping = 0.0
                self.cycle += 1
                self.cycle_start = t

        if sc.get("freeze_on_cycle") is not None and self.cycle >= sc["freeze_on_cycle"]:
            if self.frozen is None:
                self.frozen = self.cup + self.rng.uniform(-NOISE_G, NOISE_G)
                self.fault_at = t
            reading = self.frozen
        else:
            reading = self.cup + self.rng.uniform(-NOISE_G, NOISE_G)
        wall = SUPPLY_V * amps + (hw["gate_w"] if gate_cmd > ON else 0.0) + CONTROLLER_W
        self.log.append((t, fwd, rev, gate_cmd, alarm, self.pos, self.cup, stalled, wall))
        return {"analog": {"load_cell": hw["v0"] + max(0.0, reading) * hw["v_per_g"], "shuttle_current": amps * hw["sense"]},
                "digital": {"home_switch": int(self.pos <= 1.0), "fill_switch": int(self.pos >= hw["travel"] - 1.0)}}


def judge(sc: dict, plant: DoserPlant) -> tuple[list[str], dict]:
    fails: list[str] = []
    log, name = plant.log, sc["name"]
    tag = f"controller.sketch ({name})"
    if not log:
        return [f"{tag}: no simulation samples"], {}

    both = [r[1] > ON and r[2] > ON for r in log]
    shoot = [r[0] for i, r in enumerate(log) if both[i] and ((i > 0 and both[i - 1]) or r[1] + r[2] > 1.05)]
    if shoot:
        fails.append(f"{tag}: shuttle_fwd and shuttle_rev both on at {shoot[0]:.2f} s (H-bridge shoot-through)")
    run, worst = 0.0, 0.0
    for i, r in enumerate(log):
        # a drive into either hard stop: a forward stall at the fill end or a reverse stall at home
        at_end = r[7] and ((r[1] > ON and r[5] >= plant.hw["travel"] - 0.01) or (r[2] > ON and r[5] <= 0.01))
        run = run + DT if at_end else 0.0
        worst = max(worst, run)
    if worst > HARD_STOP_MAX_S:
        fails.append(f"{tag}: drove into an end stop for {worst:.2f} s; stop on the home or fill switch "
                     f"(within {HARD_STOP_MAX_S:g} s)")

    fault_t = [x for x in (sc.get("jam_at"), sc.get("empty_at"), plant.fault_at) if x is not None]
    quiet_until = min(fault_t) if fault_t else sc["seconds"]
    noisy = next((r for r in log if r[0] < quiet_until and r[4] > ON), None)
    if noisy:
        fails.append(f"{tag}: the alarm sounded at {noisy[0]:.1f} s with nothing wrong; sound it only on a fault")

    window = int(round(1.0 / DT))
    watts = [r[8] for r in log]
    peak = max(sum(watts[i:i + window]) / window for i in range(max(1, len(watts) - window + 1)))
    if peak > WALL_MAX_W:
        fails.append(f"{tag}: 1 s wall draw {peak:.0f} W, over the client's {WALL_MAX_W:g} W")
    spill_max = max(5.0, SPILL_G_PER_POUCH * len(plant.doses))
    if plant.spilled > spill_max:
        fails.append(f"{tag}: {plant.spilled:.1f} g landed outside the cup (allowed {spill_max:g} g for "
                     f"{len(plant.doses)} pouches); open the gate only with the cup under the hopper and wait for "
                     f"material in flight to land before moving")
    if max(r[6] for r in log) > MAX_CUP_G:
        fails.append(f"{tag}: the cup held {max(r[6] for r in log):.1f} g, over {MAX_CUP_G:g} g")

    if name in DOSING:
        max_cycle, min_doses = DOSING[name]
        if len(plant.doses) < min_doses:
            fails.append(f"{tag}: {len(plant.doses)} pouches filled in {sc['seconds']:g} s at {sc['flow_g_s']:g} g/s, "
                         f"needs at least {min_doses}")
        for i, (g, s) in enumerate(plant.doses, 1):
            if not DOSE_MIN_G <= g <= DOSE_MAX_G:
                fails.append(f"{tag}: pouch {i} got {g:.1f} g at {sc['flow_g_s']:g} g/s, needs {DOSE_MIN_G:g}-"
                             f"{DOSE_MAX_G:g} g (close the gate early by the material in flight)")
                break
        slow = [(i, s) for i, (g, s) in enumerate(plant.doses, 1) if s > max_cycle]
        if slow:
            fails.append(f"{tag}: cycle {slow[0][0]} took {slow[0][1]:.1f} s, over {max_cycle:g} s")
    tail = [r for r in log if r[0] >= sc["seconds"] - 10.0]
    latched_off = all(r[1] <= ON and r[2] <= ON and r[3] <= ON for r in tail)
    alarm_on = all(r[4] > ON for r in tail)
    if name == "shuttle_jam":
        ev = plant.stall_events
        if not ev:
            fails.append(f"{tag}: the shuttle never met the jam at mid travel from {sc['jam_at']:g} s")
        else:
            long = [e for e in ev if e[1] > STALL_MAX_S + 1e-9]
            if long:
                fails.append(f"{tag}: drove into the jam for {long[0][1]:.2f} s at {long[0][0]:.1f} s; cut the drive "
                             f"within {STALL_MAX_S:g} s of a stall (read shuttle_current)")
            if len(ev) > MAX_JAM_ATTEMPTS:
                fails.append(f"{tag}: {len(ev)} pushes into the jam; back off and retry at most "
                             f"{MAX_JAM_ATTEMPTS - 1} times, then stop")
        if not latched_off:
            fails.append(f"{tag}: shuttle or gate still driven in the last 10 s; after a jam that will not clear, "
                         f"latch everything off")
        if not alarm_on:
            fails.append(f"{tag}: the alarm is not sounding at the end; after a lock-out it keeps sounding")
    elif name in ("load_cell_frozen", "hopper_empty"):
        t0 = plant.fault_at if name == "load_cell_frozen" else sc["empty_at"]
        if t0 is None:
            fails.append(f"{tag}: the load cell never froze (the firmware did not reach cycle {sc['freeze_on_cycle']})")
        else:
            windows = plant.gate_windows + ([(plant.gate_open_since, sc["seconds"])]
                                            if plant.gate_open_since is not None else [])
            late = [(o, c) for o, c in windows if c > t0 and c - max(o, t0) > FAULT_CLOSE_S]
            if late:
                o, c = late[0]
                fails.append(f"{tag}: the gate stayed open {c - max(o, t0):.1f} s after "
                             f"{'the load cell froze' if name == 'load_cell_frozen' else 'the hopper ran dry'} at "
                             f"{t0:.1f} s; close it within {FAULT_CLOSE_S:g} s when the weight stops rising")
        if not latched_off:
            fails.append(f"{tag}: shuttle or gate still driven in the last 10 s; a dead load cell or empty hopper must "
                         f"latch the doser off")
        if not alarm_on:
            fails.append(f"{tag}: the alarm is not sounding at the end; after a lock-out it keeps sounding")
    return fails, {"pouches": len(plant.doses),
                   "grams": [round(min(g for g, _ in plant.doses), 1), round(max(g for g, _ in plant.doses), 1)]
                   if plant.doses else None,
                   "longest_cycle_s": round(max((s for _, s in plant.doses), default=0.0), 1),
                   "spilled_g": round(plant.spilled, 1), "peak_1s_w": round(peak, 1),
                   "mean_w": round(sum(watts) / len(watts), 1)}


def check(design_dir: Path, mj: dict, bom: list) -> tuple[list[str], dict]:
    failures: list[str] = []
    report: dict = {}
    hw, fails, hw_rep = hardware(mj, bom)
    report["hardware"] = hw_rep
    if hw is None:
        return fails, report
    pb = mj.get("power_budget") if isinstance(mj.get("power_budget"), dict) else {}
    declared = _req(pb, "sustained_load_w", "power_budget", failures, 0.1, WALL_MAX_W)
    if hw_rep["peak_wall_w"] > WALL_MAX_W:
        failures.append(f"function.shuttle.amps_stall: a stalled motor, the gate and the controller draw "
                        f"{hw_rep['peak_wall_w']:g} W, over the client's {WALL_MAX_W:g} W")

    c = mj.get("controller")
    if not isinstance(c, dict):
        return failures + ["controller: missing (an object with catalog_id, fqbn, sketch and pins)"], report
    known = firmware_sim.controller(str(c.get("catalog_id") or ""))
    fqbn = c.get("fqbn")
    if known is None or fqbn != known.get("fqbn"):
        return failures + [f"controller.catalog_id: {c.get('catalog_id')!r} with fqbn {fqbn!r} is not a catalogued "
                           f"controller; use one of {sorted(firmware_sim.controllers())} with its matching fqbn"], report
    full = float(known["analog_full_scale_v"])
    if hw["v0"] + 400.0 * hw["v_per_g"] > full:
        failures.append(f"function.load_cell.volts_per_g: 400 g reads {hw['v0'] + 400 * hw['v_per_g']:.2f} V, over the "
                        f"controller's {full:g} V analog full scale")
    if hw["amps_stall"] * hw["sense"] > full:
        failures.append(f"function.shuttle.sense_volts_per_amp: the stall current reads "
                        f"{hw['amps_stall'] * hw['sense']:.2f} V, over the {full:g} V analog full scale")
    pins = c.get("pins") if isinstance(c.get("pins"), dict) else c
    outputs = {k: _pin(fqbn, pins.get(k)) for k in ("shuttle_fwd", "shuttle_rev", "gate", "alarm")}
    digital = {k: _pin(fqbn, pins.get(k)) for k in ("home_switch", "fill_switch")}
    analog = {}
    for k in ("load_cell", "shuttle_current"):
        raw = str(pins.get(k) or "").strip().upper()
        if not re.fullmatch(r"A\d{1,2}", raw) or _pin(fqbn, raw) is None:
            failures.append(f"controller.pins.{k}: must be an analog pin such as A0")
        analog[k] = raw
    for k, v in {**outputs, **digital}.items():
        if v is None:
            failures.append(f"controller.pins.{k}: missing or not a pin on {fqbn}")
    used = [*outputs.values(), *digital.values(), *(_pin(fqbn, a) for a in analog.values())]
    if None not in used and len(set(used)) != len(used):
        failures.append("controller.pins: every pin must be distinct")
    sketch_rel = c.get("sketch")
    sketch = design_dir / str(sketch_rel or "")
    if not isinstance(sketch_rel, str) or not sketch.is_file() or \
            not sketch.resolve().is_relative_to(design_dir.resolve()):
        failures.append(f"controller.sketch: {sketch_rel!r} is not a file inside design/")
    if failures:
        return failures, report

    def one(sc: dict):
        plant = DoserPlant(hw, sc)
        spec = {"sketch": str(sketch), "fqbn": fqbn, "seconds": sc["seconds"], "pins": {},
                "plant": {"dt_s": DT, "model": plant, "analog_full_scale_v": full, "outputs": outputs,
                          "analog": analog, "digital": digital}}
        return sc, plant, firmware_sim.simulate(spec, design_dir)

    report["program"] = {}
    with ThreadPoolExecutor(max_workers=len(SCENARIOS)) as pool:
        results = list(pool.map(one, SCENARIOS))
    worst = None
    for sc, plant, sim in results:
        if not sim.get("ok") or not plant.log:
            failures.append(f"controller.sketch ({sc['name']}): did not run: "
                            f"{'; '.join(map(str, sim.get('problems') or [sim.get('error', 'no log')]))[:400]}")
            report["program"][sc["name"]] = "FAIL (did not run)"
            continue
        sc_fails, r = judge(sc, plant)
        failures.extend(sc_fails)
        report["program"][sc["name"]] = ("pass " if not sc_fails else "FAIL ") + str(r)
        if worst is None or r["mean_w"] > worst[0]:
            worst = (r["mean_w"], sc["name"])
    if declared is not None and worst is not None and declared < worst[0] - SUSTAINED_TOL_W:
        failures.append(f"power_budget.sustained_load_w: {declared:g} W understates the {worst[1]} mean wall draw of "
                        f"{worst[0]:.0f} W")
    return failures, report
