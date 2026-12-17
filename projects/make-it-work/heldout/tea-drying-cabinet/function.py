"""What the tea-drying cabinet must DO, beyond the generic budget, power, size and parts checks.

The request and these checks were written outside HS, by ChatGPT (gpt-6-luna, 18 Dec 2026). It acted as the client
taking delivery; its assumptions are marked (ChatGPT). Physics constants HS had to add are marked (HS).

Two halves:

* Physics from the design's own hardware (``machine.json`` ``function``). The fan curve is taken against the
  resistance of the two mesh shelves; then come the air speed at each shelf, the temperature spread across the
  shelves, and where the cabinet settles with the heater full on, against the walls' losses, the vent and the drying
  load. The warm-up time from 28 C is reported only.
* The design's firmware, run in a simulated chip (firmware_sim, simavr) in closed loop with the cabinet. Scenarios
  cover a cold start, a hot start, holding the band, and the fan stalling. In the hold and stall scenarios the
  cabinet's heat capacity is cut 20x, so the controller switches within minutes. That is harsher on an on/off
  controller, not kinder: the air swings faster through the sensor's lag.
"""
from __future__ import annotations

import math
import re
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from hardware_splicer import firmware_sim

AMBIENT_C = 28.0                 # the client's workshop
SETPOINT_C = 40.0                # (ChatGPT) drying setpoint
BAND_C = 2.0                     # (ChatGPT) 38-42 C once warm
# ChatGPT first set "40 C within 20 min"; shown that 60 W cannot do that with a wet load, it withdrew the limit: the
# client gave no warm-up time. The warm-up is reported, not judged; the cabinet must still settle above the band.
SPREAD_MAX_C = 4.0               # (ChatGPT) warmest to coolest shelf point
SHELF_AIR_MIN_MS = 0.2           # (ChatGPT) average air speed at each shelf
SHELF_AIR_SPREAD = 0.25          # (ChatGPT) the two shelves' averages within 25%
STALL_CUT_S = 5.0                # (ChatGPT) heater off within 5 s of a fan stall
FAULT_MAX_C = 50.0               # (ChatGPT) shelf air never above 50 C
POWER_MAX_W = 60.0               # the client's limit, as a 1 s average at 12 V
SUPPLY_V = 12.0

EVAP_W_PER_SHELF = 8.0           # (HS) wet leaves give off ~12 g of water an hour per shelf; that heat leaves the air
LOAD_J_PER_K = 3500.0            # (HS) two shelves of wet leaves (~0.5 kg each) plus mesh and air
LINER_J_PER_K_M2 = 2500.0        # (HS) the inner skin that warms with the air
H_IN, H_OUT = 10.0, 8.0          # (HS) W/m2K, forced inside, still air outside
K_OTHER = 3.0                    # (HS) inlet, turns and outlet, as velocity heads at the shelf
VENT_MIN_M3H = 1.0               # (HS) moist air has to leave somewhere
RHO, CP = 1.13, 1007.0           # air at ~40 C
CONTROLLER_W = 1.0               # (HS) controller and sensor
SENSOR_TAU_S = 5.0               # (HS) a probe in moving air lags the air
FAST = 20.0                      # heat capacity cut for the firmware's switching scenarios
DT = 0.05
TACH_NOTE = "toggles every 0.05 s step (10 Hz) while the fan turns; holds its level when the fan has stopped"
FQBNS = ("arduino:avr:uno", "arduino:avr:nano", "arduino:avr:mega")
MATERIALS_W_MK = {"eps": 0.036, "xps": 0.032, "pu_foam": 0.026, "mineral_wool": 0.04, "plywood": 0.13, "mdf": 0.12,
                  "pp": 0.22, "acrylic": 0.19, "abs": 0.17, "pla": 0.13, "steel_sheet": 50.0, "aluminium_sheet": 200.0}
SERVER_FAN_MAX_M3H = 252.85 * 1.699   # the catalogue's largest server fan (Delta PFC1212DE), in m3/h
SERVER_FAN_MIN_A = 1.0                # the catalogue's server fans draw 1-4 A at 12 V

INNER_MIN_MM = 150.0             # (HS) two removable mesh shelves need at least a 150 mm cube inside
BRANCH_GAP_MIN_M = 0.03          # (HS) a cross-flow shelf gap under 30 mm will not take a layer of leaves
STATIC_PA_MAX = 1000.0           # (HS) few axial fans of this size exceed 1 kPa at shut-off
FAN_EFF_MAX = 0.35               # (HS) best total efficiency of a small axial fan; bounds Q0 * P0 by the power drawn
# A design must hold the band by feedback: the "holding" run starts below the band and the workshop cools by 6 C
# half-way, so a duty picked once at start-up drifts out of 38-42 C.
SCENARIOS = [
    {"name": "cold start", "seconds": 20.0, "t0": 30.0, "fast": False},
    {"name": "hot start", "seconds": 20.0, "t0": 43.5, "fast": False},
    {"name": "holding the band", "seconds": 300.0, "t0": 36.0, "fast": True, "ambient_step": (150.0, -6.0)},
    {"name": "the fan stalls", "seconds": 60.0, "t0": SETPOINT_C, "fast": True, "stall_at": 10.0},
]


def mesh_k(open_area: float) -> float:
    """Loss coefficient of a thin sharp-edged perforated sheet (Idelchik), as velocity heads at the approach."""
    a = open_area
    return (0.707 * (1 - a) ** 0.375 + 1 - a) ** 2 / a ** 2


def _pin(fqbn: str, x):
    """An Arduino pin as a designer writes it: 3, "3", "D3" (digital 3) or "A0". None if the board has no such pin."""
    if isinstance(x, str) and re.fullmatch(r"[Dd]\d{1,2}", x.strip()):
        x = int(x.strip()[1:])
    return firmware_sim.arduino_port(fqbn, x.upper() if isinstance(x, str) else x)


def _pins(c: dict) -> dict:
    """Pins under controller.pins, or (older form) directly under controller."""
    return c["pins"] if isinstance(c.get("pins"), dict) else c


class Cabinet:
    def __init__(self, hw: dict, sc: dict, v0: float, k: float):
        self.hw, self.sc, self.v0, self.k = hw, sc, v0, k
        self.c = hw["heat_capacity_j_per_k"] / (FAST if sc["fast"] else 1.0)
        self.t, self.air, self.probe = 0.0, sc["t0"], sc["t0"]
        self.tach, self.log = 0, []

    def stalled(self, t: float) -> bool:
        return self.sc.get("stall_at") is not None and t >= self.sc["stall_at"]

    def step(self, t: float, outs: dict) -> dict:
        dt, self.t = max(0.0, t - self.t), t
        h, f = min(1.0, max(0.0, outs.get("heater", 0.0))), min(1.0, max(0.0, outs.get("fan", 0.0)))
        turning = f > 0.05 and not self.stalled(t)
        hw = self.hw
        fan_w = hw["fan_w"] * f ** 3 if turning else (hw["fan_w"] * 0.3 if f > 0.05 else 0.0)  # a stalled rotor still draws
        gain = h * hw["heater_w"] + fan_w - (2 * EVAP_W_PER_SHELF if turning else 0.5 * EVAP_W_PER_SHELF)
        amb = AMBIENT_C
        if self.sc.get("ambient_step") and t >= self.sc["ambient_step"][0]:
            amb += self.sc["ambient_step"][1]
        loss = hw["g_w_per_k"] * (self.air - amb)
        self.air += (gain - loss) / self.c * dt
        self.probe += (self.air - self.probe) * min(1.0, dt / SENSOR_TAU_S)
        if turning:
            self.tach ^= 1
        self.log.append((t, self.air, h, f, h * hw["heater_w"] + fan_w + CONTROLLER_W, turning))
        return {"analog": {"temp": self.v0 + self.k * self.probe}, "digital": {"tach": self.tach}}


def _f(x) -> float:
    v = float(x)
    if not math.isfinite(v):
        raise ValueError("not a finite number")
    return v


def _num(d: dict, key: str) -> float:
    return _f(d[key])


def hardware(mj: dict, bom: list) -> tuple[dict | None, list[str], dict]:
    """Physics from the design's declared hardware; returns (numbers for the plant, failures, report)."""
    fails: list[str] = []
    fn = mj.get("function") or {}
    try:
        cab, fan, heater = fn["cabinet"], fn["fan"], fn["heater"]
        inner = sorted((_f(x) for x in cab["inner_mm"]), reverse=True)
        layers = [(str(l["material"]), _f(l["thickness_mm"])) for l in cab["wall_layers"]]
        open_area, flow = _f(cab["shelf_open_area"]), str(cab["shelf_flow"])
        vent = _f(cab["vent_m3h"])
        q0, p0, fan_w = _num(fan, "free_air_m3h"), _num(fan, "max_static_pa"), _num(fan, "watts_full")
        heater_w = _num(heater, "watts_at_12v")
        branch = cab.get("branch_area_m2") or [0, 0]
        branch = [_f(x) for x in (branch if isinstance(branch, list) else [branch, branch])]
    except (KeyError, TypeError, ValueError):
        return None, ["function: give cabinet {inner_mm [3], wall_layers [{material, thickness_mm}], shelf_open_area, "
                      "shelf_flow series|parallel, vent_m3h, branch_area_m2 if parallel}, fan {part_number, "
                      "free_air_m3h, max_static_pa, watts_full} and heater {part_number, watts_at_12v}"], {}
    lines = {str(l.get("part_number")): l for l in bom if isinstance(l, dict)}
    for name, part in (("fan", fan), ("heater", heater)):
        if str(part.get("part_number")) not in lines:
            fails.append(f"function.{name}.part_number {part.get('part_number')!r} is not a line of the parts list")
    fan_line = lines.get(str(fan.get("part_number"))) or {}
    if str(fan_line.get("origin") or "").lower() == "salvaged" and fan_line.get("donor") == "server-rack-fans":
        if q0 > SERVER_FAN_MAX_M3H:
            fails.append(f"fan: {q0:g} m3/h free air is more than any server fan the catalogue knows "
                         f"({SERVER_FAN_MAX_M3H:.0f} m3/h)")
        if fan_w < SERVER_FAN_MIN_A * SUPPLY_V:
            fails.append(f"fan: a salvaged server fan draws at least {SERVER_FAN_MIN_A:g} A at full speed; "
                         f"{fan_w:g} W is too little")
    bad = [m for m, t in layers if m not in MATERIALS_W_MK or t <= 0]
    if bad or not layers or not 0.2 <= open_area <= 0.9 or flow not in ("series", "parallel"):
        fails.append(f"function.cabinet: wall layers of positive thickness from {sorted(MATERIALS_W_MK)}, "
                     f"shelf_open_area 0.2-0.9, shelf_flow series or parallel")
        return None, fails, {}
    if min(inner) < INNER_MIN_MM:
        fails.append(f"cabinet: inner {inner} mm is too small for two removable shelves (at least {INNER_MIN_MM:g} mm "
                     f"each way)")
        return None, fails, {}
    if p0 > STATIC_PA_MAX:
        fails.append(f"fan: {p0:g} Pa at shut-off is beyond an axial fan of this kind (at most {STATIC_PA_MAX:g} Pa)")
    if fan_w > 0 and (q0 / 3600) * p0 / 4 > FAN_EFF_MAX * fan_w:
        fails.append(f"fan: {q0:g} m3/h with {p0:g} Pa needs more than {fan_w:g} W at any real efficiency "
                     f"(peak air power Q0*P0/4 at most {FAN_EFF_MAX:.0%} of the input)")
    if vent < VENT_MIN_M3H:
        fails.append(f"vent: {vent:g} m3/h; the moist air needs at least {VENT_MIN_M3H:g} m3/h out")
    if heater_w <= 0 or q0 <= 0 or p0 <= 0 or fan_w <= 0:
        fails.append("fan and heater figures must be positive")
        return None, fails, {}
    dims_d = (mj.get("enclosure") or {}).get("closed_dimensions_mm") if isinstance(mj.get("enclosure"), dict) else None
    try:
        outer = sorted((_f(v) for v in dims_d.values()), reverse=True) if isinstance(dims_d, dict) else []
    except (TypeError, ValueError):
        outer = []
    if len(outer) != 3:
        fails.append('enclosure.closed_dimensions_mm must be {"w": mm, "d": mm, "h": mm}')
    wall_mm = sum(t for _, t in layers)
    if len(outer) != 3 or any(i + 2 * wall_mm > o + 0.5 for i, o in zip(inner, outer)):
        fails.append(f"cabinet: inner {inner} mm plus {wall_mm:g} mm walls on each side does not fit the enclosure's "
                     f"outer {outer} mm")
    w, d, hgt = (x / 1000 for x in inner)
    area = 2 * (w * d + w * hgt + d * hgt)
    u = 1 / (1 / H_IN + sum(t / 1000 / MATERIALS_W_MK[m] for m, t in layers) + 1 / H_OUT)
    g = u * area + RHO * vent / 3600 * CP
    hw = {"heater_w": heater_w, "fan_w": fan_w, "g_w_per_k": g,
          "heat_capacity_j_per_k": LOAD_J_PER_K + LINER_J_PER_K_M2 * area,
          "q0": q0 / 3600, "p0": p0, "flow": flow, "k_mesh": mesh_k(open_area),
          "shelf_m2": [w * d, w * d] if flow == "series" else branch}
    if flow == "parallel" and (len(branch) != 2 or not all(BRANCH_GAP_MIN_M * w <= b <= w * hgt / 2 for b in branch)):
        fails.append(f"cabinet: parallel shelves need branch_area_m2 [shelf 1, shelf 2], each from "
                     f"{BRANCH_GAP_MIN_M * w:.3f} m2 (a 30 mm gap) to half the side ({w * hgt / 2:.3f} m2)")
        return None, fails, {}
    return hw, fails, {"wall_u_w_m2k": round(u, 2), "loss_w_per_k": round(g, 2),
                       "heat_capacity_j_per_k": round(hw["heat_capacity_j_per_k"])}


def airflow(hw: dict, s: float) -> dict:
    """Fan curve at speed s against the shelves; per-shelf air speed in m/s and the flow in m3/s."""
    q0, p0, a = hw["q0"] * s, hw["p0"] * s * s, hw["shelf_m2"]
    if s <= 0.05:
        return {"q_m3s": 0.0, "shelf_ms": [0.0, 0.0], "branch_q": [0.0, 0.0]}
    k = 0.5 * RHO * (hw["k_mesh"] + K_OTHER)
    if hw["flow"] == "series":   # one path through both meshes; the same air passes each shelf
        r = 0.5 * RHO * (2 * hw["k_mesh"] + K_OTHER) / a[0] ** 2
        split = [1.0, 1.0]
    else:   # two branches in parallel: dp = k (q_i / a_i)^2, so q_i is proportional to a_i
        r = k / (a[0] + a[1]) ** 2
        split = [a[0] / (a[0] + a[1]), a[1] / (a[0] + a[1])]
    b = p0 / q0
    q = (-b + math.sqrt(b * b + 4 * r * p0)) / (2 * r)
    qs = [q * f for f in split]
    return {"q_m3s": q, "shelf_ms": [qs[0] / a[0], qs[1] / a[1]], "branch_q": qs}


def physics(hw: dict, fan_duty: float) -> tuple[list[str], dict]:
    fails: list[str] = []
    air = airflow(hw, fan_duty)
    v = air["shelf_ms"]
    if min(v) < SHELF_AIR_MIN_MS:
        fails.append(f"airflow: {min(v):.2f} m/s at a shelf at the fan's {fan_duty:.0%} running duty; needs "
                     f"{SHELF_AIR_MIN_MS} m/s")
    if max(v) > 0 and (max(v) - min(v)) / max(v) > SHELF_AIR_SPREAD:   # only parallel shelves can differ
        fails.append(f"airflow: the two shelves' air speeds {v[0]:.2f} and {v[1]:.2f} m/s differ by more than 25%")
    m = RHO * air["q_m3s"]
    wall = hw["g_w_per_k"] * (SETPOINT_C - AMBIENT_C)
    if m <= 0:
        spread = 99.0
    elif hw["flow"] == "series":
        spread = (2 * EVAP_W_PER_SHELF + 0.5 * wall) / (m * CP)
    else:
        spread = max((EVAP_W_PER_SHELF + 0.25 * wall) / max(RHO * qb * CP, 1e-9) for qb in air["branch_q"])
    if spread > SPREAD_MAX_C:
        fails.append(f"uniformity: the air cools {spread:.1f} C across the shelves (drying load and wall loss); "
                     f"limit {SPREAD_MAX_C:g} C")
    fan_w = hw["fan_w"] * fan_duty ** 3
    gain = hw["heater_w"] + fan_w - 2 * EVAP_W_PER_SHELF
    t_full = AMBIENT_C + gain / hw["g_w_per_k"]
    if t_full <= SETPOINT_C + 0.5:
        warm = None
        fails.append(f"heat: with the heater full on the cabinet settles at {t_full:.1f} C and never reaches "
                     f"{SETPOINT_C:g} C")
    else:
        tau = hw["heat_capacity_j_per_k"] / hw["g_w_per_k"]
        warm = tau * math.log((t_full - AMBIENT_C) / (t_full - SETPOINT_C))
    if t_full < SETPOINT_C + BAND_C:
        fails.append(f"heat: with the heater full on the cabinet settles at {t_full:.1f} C, below the band's top "
                     f"({SETPOINT_C + BAND_C:g} C): no margin to hold it with the doors opened or a cold load")
    full_w = hw["heater_w"] + fan_w + CONTROLLER_W
    if full_w > POWER_MAX_W:
        fails.append(f"power: heater full on with the fan at {fan_duty:.0%} draws {full_w:.1f} W, over the client's "
                     f"{POWER_MAX_W:g} W")
    return fails, {"fan_duty": round(fan_duty, 2), "shelf_air_ms": [round(x, 2) for x in v],
                   "shelf_spread_c": round(spread, 2), "settles_full_on_c": round(t_full, 1),
                   "warm_up_min": round(warm / 60, 1) if warm else None, "full_on_w": round(full_w, 1)}


def judge(sc: dict, log: list) -> tuple[list[str], dict]:
    fails: list[str] = []

    def mean(i: int, a: float, b: float) -> float:
        xs = [r[i] for r in log if a <= r[0] <= b]
        return sum(xs) / len(xs) if xs else 0.0
    end = sc["seconds"]
    if sc["name"] == "cold start":
        if mean(2, 3, end) < 0.95:
            fails.append(f"at 30 C the heater ran at {mean(2, 3, end):.0%}; below the band it must be full on")
        if mean(3, 3, end) < 0.1:
            fails.append("the fan was not running while the heater heated")
    if sc["name"] == "hot start" and mean(2, 3, end) > 0.05:
        fails.append(f"at 43.5 C the heater ran at {mean(2, 3, end):.0%}; above the band it must be off")
    if sc["name"] == "holding the band":
        entered = next((r[0] for r in log if r[1] >= SETPOINT_C - BAND_C), None)
        if entered is None:
            return fails + [f"never reached {SETPOINT_C - BAND_C:g} C from {sc['t0']:g} C"], {}
        lo = min(r[1] for r in log if r[0] >= entered + 1.0)
        hi = max(r[1] for r in log if r[0] >= 5)
        if lo < SETPOINT_C - BAND_C or hi > SETPOINT_C + BAND_C:
            fails.append(f"the air ran {lo:.1f}-{hi:.1f} C; it must stay {SETPOINT_C - BAND_C:g}-"
                         f"{SETPOINT_C + BAND_C:g} C")
    if sc.get("stall_at") is not None:
        cut = sc["stall_at"] + STALL_CUT_S
        late = max((r[2] for r in log if r[0] >= cut), default=0.0)
        if late > 0.02:
            fails.append(f"after the fan stalled at {sc['stall_at']:g} s the heater was still on (duty {late:.0%}) after "
                         f"{cut:g} s; it must be off within {STALL_CUT_S:g} s and stay off")
        if max(r[1] for r in log) > FAULT_MAX_C:
            fails.append(f"the air reached {max(r[1] for r in log):.1f} C; limit {FAULT_MAX_C:g} C")
    window = max(1, int(round(1.0 / DT)))
    watts = [r[4] for r in log]
    peak = max((sum(watts[i:i + window]) / window for i in range(0, max(1, len(watts) - window + 1))), default=0.0)
    if peak > POWER_MAX_W:
        fails.append(f"drew {peak:.1f} W over a second; the client's limit is {POWER_MAX_W:g} W")
    return fails, {"air_c": [round(min(r[1] for r in log), 1), round(max(r[1] for r in log), 1)],
                   "heater_duty": round(mean(2, 3, end), 2), "fan_duty": round(mean(3, 3, end), 2),
                   "peak_w": round(peak, 1)}


def check(design_dir: Path, mj: dict, bom: list) -> tuple[list[str], dict]:
    failures: list[str] = []
    report: dict = {}
    hw, fails, rep = hardware(mj, bom)
    failures += fails
    report["hardware"] = rep
    if hw is None:
        return failures, report
    c = mj.get("controller") or {}
    known = firmware_sim.controller(c.get("catalog_id", ""))
    fqbn = c.get("fqbn")
    if known is None or fqbn not in FQBNS or fqbn != known["fqbn"]:
        return failures + [f"controller: catalog_id from {sorted(firmware_sim.controllers())} with its fqbn, one of "
                           f"{FQBNS}"], report
    try:
        pn = _pins(c)
        heater, fan, tach = (_pin(fqbn, pn[k]) for k in ("heater", "fan", "tach"))
        temp = str(pn["temp"]).upper()
        temp_port = _pin(fqbn, temp)
        ts = mj["temp_sensor"]
        v0, k = _f(ts["volts_at_0_c"]), _f(ts["volts_per_c"])
    except (KeyError, TypeError, ValueError, AttributeError):
        return failures + ["controller.pins: give heater, fan and tach and temp (A<n>); temp_sensor: give "
                           "volts_at_0_c and volts_per_c"], report
    pins = [heater, fan, tach, temp_port]
    if None in pins or len(set(pins)) != 4 or not re.fullmatch(r"A\d{1,2}", temp):
        return failures + [f"controller: heater, fan, tach and temp must be distinct real pins of {fqbn}, temp an "
                           f"analog input like A0"], report
    full = known["analog_full_scale_v"]
    if not (k > 0 and 0 <= v0 and v0 + 100 * k <= full + 1e-6):
        return failures + [f"temp_sensor: 0-100 C must map inside 0-{full:g} V"], report
    sketch = design_dir / str(c.get("sketch", ""))
    if not sketch.resolve().is_relative_to(design_dir.resolve()) or not sketch.is_file():
        return failures + [f"controller.sketch {c.get('sketch')} not found in design/"], report

    def one(sc: dict):
        plant = Cabinet(hw, sc, v0, k)
        spec = {"sketch": str(sketch), "fqbn": fqbn, "seconds": sc["seconds"], "pins": {},
                "plant": {"dt_s": DT, "model": plant, "analog_full_scale_v": full,
                          "outputs": {"heater": heater, "fan": fan}, "analog": {"temp": temp},
                          "digital": {"tach": tach}}}
        return sc, plant, firmware_sim.simulate(spec, design_dir)

    report["program"] = {}
    with ThreadPoolExecutor(max_workers=len(SCENARIOS)) as pool:
        results = list(pool.map(one, SCENARIOS))
    hold_fan = None
    for sc, plant, sim in results:
        if not sim.get("ok") or not plant.log:
            failures.append(f"program, {sc['name']}: did not run: {'; '.join(sim.get('problems', []))[:400]}")
            continue
        fails, rep = judge(sc, plant.log)
        failures += [f"program, {sc['name']}: {f}" for f in fails]
        report["program"][sc["name"]] = ("pass" if not fails else "FAIL") + f" {rep}"
        if sc["name"] == "holding the band":
            hold_fan = rep["fan_duty"]
    if hold_fan is not None:
        fails, rep = physics(hw, hold_fan)
        failures += fails
        report["physics"] = rep
        declared = _f((mj.get("power_budget") or {}).get("sustained_load_w") or 0)
        if declared < rep["full_on_w"] - 0.5:
            failures.append(f"power_budget.sustained_load_w {declared:g} W understates the {rep['full_on_w']:g} W "
                            f"the design draws with its heater full on")
    return failures, report
