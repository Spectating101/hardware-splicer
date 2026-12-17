"""What the rice-field water sampler must DO, beyond the generic budget, power, size and parts checks.

The request and the checks were written outside HS by ChatGPT (gpt-6-luna, 18 Dec 2026), acting as the client taking
delivery; its assumptions are marked (ChatGPT), constants HS had to add are marked (HS).

Two halves:

* Physics from the design's hardware (``machine.json`` ``function``): the pump's curve against the lift and the hose's
  friction (Darcy, Blasius or laminar) plus the fittings and the open valve, giving the delivered flow; then fill time.
* The design's firmware, run in a simulated chip (firmware_sim, simavr) against the plant: a start button, three
  bottles with a full-level switch each, a valve per bottle, the pump on its curve, the pump's current through the
  design's current sense, and the ditch running dry. HS judges what happened to the water: order, volume, spill, fill
  time, the dry-run stop, and the power drawn.
"""
from __future__ import annotations

import math
import re
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from hardware_splicer import firmware_sim

N = 3
TARGET_ML, TOL_ML = 250.0, 10.0          # (ChatGPT) 250 mL +-10 mL a bottle
FILL_S = 60.0                            # (ChatGPT) a bottle within 60 s of its fill starting
FLOW_MIN_LPM = 0.25                      # (ChatGPT) at the bottle inlet
FULL_STOP_S, SPILL_ML = 2.0, 10.0        # (ChatGPT) inlet closed or pump stopped within 2 s of full; <= 10 mL more
DRY_STOP_S = 10.0                        # (ChatGPT) pump off within 10 s of running dry, and stays off
POWER_MAX_W = 15.0                       # the client's limit, as a 1 s average
SUPPLY_V = 12.0
LIFT_M = 1.0                             # (HS) ditch surface to the bottle inlets
HOSE_MIN_M = 3.0                         # (HS) from the case to the ditch
K_FITTINGS = 2.0                         # (HS) strainer, elbows and outlet, in velocity heads
K_VALVE_MIN = 10.0                       # (HS) a small solenoid valve is rarely better than 10 velocity heads
DRY_CURRENT_SHARE = 0.45                 # (HS) a centrifugal pump running dry draws ~45% of its wet current
NU, G = 0.8e-6, 9.81                     # water at ~30 C
CONTROLLER_W = 0.5                       # (HS)
BOTTLE_CAP_ML = 300.0                    # (HS) brim; above it water spills
DT = 0.02
FQBNS = ("arduino:avr:uno", "arduino:avr:nano", "arduino:avr:mega")
AQUARIUM_MAX_A = 1.0                     # the catalogue's low-voltage aquarium pumps draw 0.2-1.0 A
BILGE_MIN_A = 2.0                        # its 12 V bilge pumps draw 2-5 A
PUMP_ON = 0.05                           # (HS) the plant pumps at any duty above this, so every check uses it too
PUMP_EFF_MAX = 0.5                       # (HS) peak hydraulic power at most 50% of the electrical input; small pumps
                                         # manage 10-30%
HOSE_ID_MAX_MM = 20.0                    # (HS) a sampling hose, not a pipe
VALVE_W_MIN = 1.0                        # (HS) a 12 V solenoid valve holding open draws at least ~1 W
RHO = 1000.0

SCENARIOS = [
    {"name": "a normal run", "seconds": 240.0, "presses": [1.0]},
    {"name": "a later start", "seconds": 240.0, "presses": [7.5]},
    # (HS, after Gemini's review 18 Dec 2026) a worn pump or a clogged strainer: a firmware that fills by time, not by
    # the full switches, under- or over-fills here.
    {"name": "a weak pump", "seconds": 360.0, "presses": [2.0], "flow_scale": 0.6},
    {"name": "the ditch runs dry during bottle 2", "seconds": 240.0, "presses": [1.0], "dry_after_valve": 2,
     "dry_delay": 3.0, "water_back_after": 30.0, "second_press_after": 40.0},
    {"name": "the ditch runs dry during bottle 1", "seconds": 240.0, "presses": [3.0], "dry_after_valve": 1,
     "dry_delay": 5.0, "water_back_after": 25.0, "second_press_after": 35.0},
]


def _num(x) -> float:
    v = float(x)
    if not math.isfinite(v):
        raise ValueError("not a finite number")
    return v


def hose_head(q_m3s: float, d_m: float, length_m: float, k_valve: float) -> float:
    if q_m3s <= 0:
        return 0.0
    a = math.pi * d_m ** 2 / 4
    v = q_m3s / a
    re_ = v * d_m / NU
    f = 64 / re_ if re_ < 2300 else 0.316 * re_ ** -0.25
    return (f * length_m / d_m + K_FITTINGS + k_valve) * v * v / (2 * G)


def operating_flow(pump: dict, hose: dict, k_valve: float, speed: float = 1.0) -> float:
    """Delivered flow in m3/s: the pump curve H0 s^2 (1 - (Q / (Q0 s))^2) against lift plus hose losses."""
    h0, q0 = pump["h0"] * speed * speed, pump["q0"] * speed
    if h0 <= LIFT_M or q0 <= 0:
        return 0.0
    lo, hi = 0.0, q0
    for _ in range(60):
        q = (lo + hi) / 2
        if h0 * (1 - (q / q0) ** 2) > LIFT_M + hose_head(q, hose["d"], hose["l"], k_valve):
            lo = q
        else:
            hi = q
    return lo


def _pin(fqbn: str, x):
    """An Arduino pin as a designer writes it: 3, "3", "D3" (digital 3) or "A0". None if the board has no such pin."""
    if isinstance(x, str) and re.fullmatch(r"[Dd]\d{1,2}", x.strip()):
        x = int(x.strip()[1:])
    return firmware_sim.arduino_port(fqbn, x.upper() if isinstance(x, str) else x)


def _pins(c: dict) -> dict:
    """Pins under controller.pins, or (older form) directly under controller."""
    return c["pins"] if isinstance(c.get("pins"), dict) else c


class Field:
    def __init__(self, hw: dict, sc: dict, mv_per_a: float | None):
        self.hw, self.sc, self.mv_per_a = hw, sc, mv_per_a
        self.t, self.speed = 0.0, 0.0
        self.vol = [0.0] * N
        self.dry_at: float | None = None
        self.valve_opened: list[float | None] = [None] * N
        self.log: list[tuple] = []

    def wet(self, t: float) -> bool:
        if self.dry_at is None:
            return True
        return not (self.dry_at <= t < self.dry_at + self.sc["water_back_after"])

    def pressed(self, t: float) -> bool:
        presses = list(self.sc["presses"])
        if self.dry_at is not None and self.sc.get("second_press_after"):
            presses.append(self.dry_at + self.sc["second_press_after"])
        return any(p <= t < p + 0.3 for p in presses)

    def step(self, t: float, outs: dict) -> dict:
        dt, self.t = max(0.0, t - self.t), t
        pump_on = outs.get("pump", 0.0)
        valves = [outs.get(f"valve{i + 1}", 0.0) > 0.5 for i in range(N)]
        for i, v in enumerate(valves):
            if v and pump_on > PUMP_ON and self.valve_opened[i] is None:
                self.valve_opened[i] = t
        k = self.sc.get("dry_after_valve")
        if k and self.dry_at is None and self.valve_opened[k - 1] is not None:
            self.dry_at = self.valve_opened[k - 1] + self.sc["dry_delay"]
        self.speed += (min(1.0, pump_on) - self.speed) * min(1.0, dt / 0.3)
        wet, hw = self.wet(t), self.hw
        n_open = sum(valves)
        q = 0.0
        if wet and n_open and self.speed > 0.05:
            q = operating_flow(hw["pump"], hw["hose"], hw["k_valve"] / n_open ** 2, self.speed) * self.sc.get("flow_scale", 1.0)
        for i in range(N):
            if valves[i] and n_open:
                self.vol[i] += q / n_open * 1e6 * dt
        amps = hw["pump"]["amps"] * self.speed * (1.0 if wet and n_open else DRY_CURRENT_SHARE if not wet else 0.8)
        watts = SUPPLY_V * amps + sum(valves) * hw["valve_w"] + CONTROLLER_W
        self.log.append((t, pump_on, tuple(valves), tuple(self.vol), wet, watts, q))
        full = {f"full{i + 1}": int(self.vol[i] >= hw["probe_ml"]) for i in range(N)}
        analog = {"pump_i": amps * self.mv_per_a / 1000.0} if self.mv_per_a else {}
        return {"analog": analog, "digital": full | {"start": int(self.pressed(t))}}


def hardware(mj: dict, bom: list) -> tuple[dict | None, list[str], dict]:
    fails: list[str] = []
    fn = mj.get("function") or {}
    try:
        p, h, v = fn["pump"], fn["hose"], fn["valves"]
        pump = {"h0": _num(p["shutoff_head_m"]), "q0": _num(p["free_flow_lpm"]) / 60000, "amps": _num(p["amps_at_12v"])}
        hose = {"d": _num(h["id_mm"]) / 1000, "l": _num(h["length_m"])}
        k_valve, valve_w = _num(v["k_loss"]), _num(v["watts_each"])
        probe = _num(fn["full_probe_ml"])
    except (KeyError, TypeError, ValueError, AttributeError):
        return None, ["function: give pump {part_number, shutoff_head_m, free_flow_lpm, amps_at_12v}, hose {id_mm, "
                      "length_m}, valves {part_number, k_loss, watts_each} and full_probe_ml"], {}
    lines = {str(l.get("part_number")): l for l in bom if isinstance(l, dict)}
    for name, part in (("pump", p), ("valves", v)):
        if str(part.get("part_number")) not in lines:
            fails.append(f"function.{name}.part_number {part.get('part_number')!r} is not a line of the parts list")
    vl = lines.get(str(v.get("part_number"))) or {}
    if float(vl.get("qty") or 0) < N and str(vl.get("part_number")) in lines:
        fails.append(f"valves: the parts list has {vl.get('qty')} of {v.get('part_number')}; three bottles need {N}")
    pl = lines.get(str(p.get("part_number"))) or {}
    if str(pl.get("origin") or "").lower() == "salvaged":
        if pl.get("donor") == "aquarium-fountain-pump" and pump["amps"] > AQUARIUM_MAX_A:
            fails.append(f"pump: the catalogue's aquarium pumps draw at most {AQUARIUM_MAX_A} A")
        if pl.get("donor") == "boat-bilge-pump" and pump["amps"] < BILGE_MIN_A:
            fails.append(f"pump: the catalogue's bilge pumps draw at least {BILGE_MIN_A} A; {pump['amps']:g} A is too little")
    if hose["l"] < HOSE_MIN_M:
        fails.append(f"hose: {hose['l']:g} m does not reach the ditch; at least {HOSE_MIN_M:g} m")
    if k_valve < K_VALVE_MIN:
        fails.append(f"valves: k_loss {k_valve:g} is better than any small solenoid valve; use at least {K_VALVE_MIN:g}")
    if not 0 < pump["h0"] <= 30 or pump["q0"] <= 0 or pump["amps"] <= 0 or hose["d"] <= 0 or valve_w < 0:
        fails.append("pump, hose and valve figures must be positive (shut-off head at most 30 m)")
        return None, fails, {}
    # Peak of rho g Q H on H = H0 (1 - (Q/Q0)^2) is at Q = Q0/sqrt(3): 2/(3 sqrt 3) rho g H0 Q0.
    peak_hyd_w = 2 / (3 * math.sqrt(3)) * RHO * G * pump["h0"] * pump["q0"]
    if peak_hyd_w > PUMP_EFF_MAX * SUPPLY_V * pump["amps"]:
        fails.append(f"pump: {pump['h0']:g} m and {pump['q0'] * 60000:g} L/min need more than {pump['amps']:g} A at any real "
                     f"efficiency (peak water power at most {PUMP_EFF_MAX:.0%} of the input)")
    if hose["d"] * 1000 > HOSE_ID_MAX_MM:
        fails.append(f"hose: {hose['d'] * 1000:g} mm bore; a sampling hose is at most {HOSE_ID_MAX_MM:g} mm")
    if valve_w < VALVE_W_MIN:
        fails.append(f"valves: {valve_w:g} W open; a 12 V solenoid valve draws at least {VALVE_W_MIN:g} W")
    if not TARGET_ML - TOL_ML <= probe <= TARGET_ML + TOL_ML:
        fails.append(f"full_probe_ml {probe:g} is outside 240-260 mL: the bottle cannot end at 250 +-10 mL")
    q = operating_flow(pump, hose, k_valve)
    lpm = q * 60000
    rep = {"flow_lpm": round(lpm, 3), "fill_s": round(TARGET_ML / (lpm * 1000 / 60), 1) if lpm > 0 else None,
           "pump_w": round(SUPPLY_V * pump["amps"], 1)}
    if lpm < FLOW_MIN_LPM:
        fails.append(f"flow: the pump delivers {lpm:.3f} L/min against {LIFT_M:g} m of lift and the hose; needs "
                     f"{FLOW_MIN_LPM} L/min")
    pumping_w = SUPPLY_V * pump["amps"] + valve_w + CONTROLLER_W
    if pumping_w > POWER_MAX_W:
        fails.append(f"power: pumping draws {pumping_w:.1f} W (pump, one valve, controller), over the client's "
                     f"{POWER_MAX_W:g} W")
    rep["pumping_w"] = round(pumping_w, 1)
    return {"pump": pump, "hose": hose, "k_valve": k_valve, "valve_w": valve_w, "probe_ml": probe}, fails, rep


def judge(sc: dict, plant: Field) -> tuple[list[str], dict]:
    fails: list[str] = []
    log = plant.log
    # order: no water into bottle k while an earlier bottle is short
    for t, _, valves, vol, _, _, q in log:
        for k in range(1, N):
            if valves[k] and q > 0 and any(vol[j] < TARGET_ML - TOL_ML for j in range(k)):
                fails.append(f"bottle {k + 1} took water at {t:.1f} s before bottle {k} was full")
                break
        else:
            continue
        break
    final = log[-1][3]
    dry_case = bool(sc.get("dry_after_valve"))
    for i in range(N):
        opened = plant.valve_opened[i]
        full_at = next((t for t, *_r in log if _r[2][i] >= plant.hw["probe_ml"]), None)
        if not dry_case:
            if not TARGET_ML - TOL_ML <= final[i] <= TARGET_ML + TOL_ML:
                fails.append(f"bottle {i + 1} ended with {final[i]:.0f} mL; needs {TARGET_ML:g} +-{TOL_ML:g}")
            done = next((t for t, *_r in log if _r[2][i] >= TARGET_ML - TOL_ML), None)
            if opened is not None and done is not None and done - opened > FILL_S:
                fails.append(f"bottle {i + 1} took {done - opened:.0f} s to fill; limit {FILL_S:g} s")
            if full_at is None and final[i] > 0:
                fails.append(f"bottle {i + 1}'s full switch never closed: a bottle is full when its switch says so")
        if full_at is not None:
            vol_full = next(r[3][i] for r in log if r[0] >= full_at)
            if final[i] - vol_full > SPILL_ML:
                fails.append(f"bottle {i + 1} took {final[i] - vol_full:.0f} mL more after reading full; limit "
                             f"{SPILL_ML:g} mL")
            late = [t for t, _, valves, _, _, _, q in log if t > full_at + FULL_STOP_S and valves[i] and q > 0]
            if late:
                fails.append(f"bottle {i + 1}'s inlet still took water {late[0] - full_at:.1f} s after it read full")
        if final[i] > BOTTLE_CAP_ML:
            fails.append(f"bottle {i + 1} overflowed")
    if log[-1][1] > PUMP_ON:
        fails.append("the pump was still on at the end of the run")
    if dry_case:
        dry = plant.dry_at
        k = sc["dry_after_valve"]
        if dry is None:
            fails.append(f"bottle {k}'s valve never opened, so the dry-ditch case never ran")
        else:
            on_late = [t for t, pump, *_ in log
                       if dry + DRY_STOP_S <= t < dry + sc["second_press_after"] and pump > PUMP_ON]
            if on_late:
                fails.append(f"after the ditch ran dry at {dry:.1f} s the pump was still (or again) on at "
                             f"{on_late[0]:.1f} s; it must stop within {DRY_STOP_S:g} s and stay off until a new start")
            press = dry + sc["second_press_after"]
            if not any(press <= t <= press + 2.0 and pump > PUMP_ON for t, pump, *_ in log):
                fails.append("after the water came back, a new press of start did not run the pump within 2 s")
    window = max(1, int(round(1.0 / DT)))
    watts = [r[5] for r in log]
    peak = max((sum(watts[i:i + window]) / window for i in range(0, max(1, len(watts) - window + 1))), default=0.0)
    if peak > POWER_MAX_W:
        fails.append(f"drew {peak:.1f} W over a second; the client's limit is {POWER_MAX_W:g} W")
    return fails, {"final_ml": [round(x) for x in final], "peak_w": round(peak, 1),
                   "dry_at_s": round(plant.dry_at, 1) if plant.dry_at else None}


def check(design_dir: Path, mj: dict, bom: list) -> tuple[list[str], dict]:
    failures: list[str] = []
    report: dict = {}
    hw, fails, rep = hardware(mj, bom)
    failures += fails
    report["physics"] = rep
    if hw is None:
        return failures, report
    declared = _num((mj.get("power_budget") or {}).get("sustained_load_w") or 0)
    if declared < rep["pumping_w"] - 0.05:
        failures.append(f"power_budget.sustained_load_w {declared:g} W understates the {rep['pumping_w']:g} W the "
                        f"design draws while pumping")
    c = mj.get("controller") or {}
    known = firmware_sim.controller(c.get("catalog_id", ""))
    fqbn = c.get("fqbn")
    if known is None or fqbn not in FQBNS or fqbn != known["fqbn"]:
        return failures + [f"controller: catalog_id from {sorted(firmware_sim.controllers())} with its fqbn, one of "
                           f"{FQBNS}"], report
    pn = _pins(c)
    try:
        pump = _pin(fqbn, pn["pump"])
        valves = [_pin(fqbn, x) for x in pn["valves"]]
        fulls = [_pin(fqbn, x) for x in pn["full"]]
        start = _pin(fqbn, pn["start"])
    except (KeyError, TypeError, AttributeError):
        return failures + ["controller.pins: give pump, valves (3), full (3) and start; pump_i (A<n>) if the pump "
                           "current is sensed"], report
    pump_i = _pin(fqbn, str(pn["pump_i"])) if pn.get("pump_i") is not None else "none"
    pins = [pump, start] + valves + fulls + ([pump_i] if pn.get("pump_i") is not None else [])
    if len(valves) != N or len(fulls) != N or None in pins or len(set(pins)) != len(pins):
        return failures + [f"controller: pump, start, 3 valves, 3 full switches and pump_i must be distinct real pins "
                           f"of {fqbn}"], report
    analog: dict = {}
    mv_per_a = None
    if pn.get("pump_i") is not None:
        if not re.fullmatch(r"A\d{1,2}", str(pn["pump_i"]).upper()):
            return failures + ["controller.pump_i must be an analog pin like A0"], report
        cs = mj.get("current_sense") if isinstance(mj.get("current_sense"), dict) else {}
        try:
            mv_per_a = _num(cs["mv_per_a"])
        except (KeyError, TypeError, ValueError):
            return failures + ["current_sense.mv_per_a is needed with controller.pump_i"], report
        if str(cs.get("part_number")) not in {str(l.get("part_number")) for l in bom if isinstance(l, dict)}:
            return failures + ["current_sense.part_number must be a line of the parts list (the sense resistor or "
                               "sensor that gives mv_per_a)"], report
        if not 0 < mv_per_a * hw["pump"]["amps"] / 1000 <= known["analog_full_scale_v"]:
            return failures + ["current_sense: the pump's current must map inside the analog range"], report
        analog = {"pump_i": str(pn["pump_i"]).upper()}
    sketch = design_dir / str(c.get("sketch", ""))
    if not sketch.resolve().is_relative_to(design_dir.resolve()) or not sketch.is_file():
        return failures + [f"controller.sketch {c.get('sketch')} not found in design/"], report

    def one(sc: dict):
        plant = Field(hw, sc, mv_per_a)
        spec = {"sketch": str(sketch), "fqbn": fqbn, "seconds": sc["seconds"], "pins": {},
                "plant": {"dt_s": DT, "model": plant, "analog_full_scale_v": known["analog_full_scale_v"],
                          "outputs": {"pump": pump} | {f"valve{i + 1}": valves[i] for i in range(N)},
                          "analog": analog,
                          "digital": {f"full{i + 1}": fulls[i] for i in range(N)} | {"start": start}}}
        return sc, plant, firmware_sim.simulate(spec, design_dir)

    report["program"] = {}
    with ThreadPoolExecutor(max_workers=len(SCENARIOS)) as pool:
        results = list(pool.map(one, SCENARIOS))
    for sc, plant, sim in results:
        if not sim.get("ok") or not plant.log:
            failures.append(f"program, {sc['name']}: did not run: {'; '.join(sim.get('problems', []))[:400]}")
            continue
        fails, rep2 = judge(sc, plant)
        failures += [f"program, {sc['name']}: {f}" for f in fails]
        report["program"][sc["name"]] = ("pass" if not fails else "FAIL") + f" {rep2}"
    return failures, report
