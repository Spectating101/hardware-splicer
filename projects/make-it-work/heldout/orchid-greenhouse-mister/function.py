"""What the orchid greenhouse misting and airflow unit must DO, beyond the generic budget, size, mass, runtime and
parts checks.

Two halves:

* Physics from the design's declared hardware (``machine.json`` ``function``):
  - Pump curve against lift, tubing friction (Darcy-Weisbach, Blasius or laminar) plus fittings and the misting
    nozzle orifice law, verifying atomizing pressure (an aquarium pump's shut-off head is too small to atomize),
    delivered mist flow, and hydraulic efficiency.
  - Fan curve(s) against the finger-guard/grille loss (Idelchik) and housing outlet, giving bench air speed and
    checking aerodynamic efficiency and salvaged server-fan catalogue bounds.
  - 6-hour summer reservoir endurance against shaded greenhouse bench evaporation.
* The design's firmware, run in a simulated chip (firmware_sim, simavr) in closed loop with the propagation bench:
  - Wetness and canopy relative humidity respond to Tetens/Dalton evaporation (at ambient temperature, ambient RH,
    and live bench air speed) and mist deposition (when nozzle pressure reaches atomization).
  - Scenarios span a 38 C dry summer afternoon, a 24 C humid morning, an unannounced midday heat surge, an already-wet
    start, and a dry-reservoir fault with refill, so timer-only or boot-only sketches fail.
  - Checks wetness bounds (damp without standing water), bench airflow, dry-reservoir pump cutoff and recovery, and
    the client's 2.5 A / 30 W limits on the 1 s rolling average in every scenario.
"""
from __future__ import annotations

import math
import re
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from hardware_splicer import firmware_sim

# Client electrical limits (from brief: 12 V DC battery rail, <= 2.5 A, <= 30 W, 6 hours)
SUPPLY_V = 12.0                      # client's 12 V DC battery rail
CURRENT_MAX_A = 2.5                  # client's 1 s average current limit
POWER_MAX_W = 30.0                   # client's 1 s average power limit
RUNTIME_HOURS = 6.0                  # client's continuous runtime requirement
CONTROLLER_W = 0.5                   # AVR board + moisture/level sensors quiescent draw

# Water and hydraulics constants (at ~38 C summer greenhouse water temperature)
RHO_W = 993.0                        # kg/m3, liquid water at 38 C
NU_W = 0.68e-6                       # m2/s, kinematic viscosity of water at 38 C
G = 9.81                             # m/s2
LIFT_M = 0.30                        # internal reservoir bottom to misting nozzle bar over bench
K_FITTINGS = 2.0                     # inlet strainer, check valve and elbows in velocity heads
NOZZLE_CD = 0.62                     # discharge coefficient of a sharp-edged micro-misting orifice
NOZZLE_MIN_PA = 150_000.0            # 1.5 bar minimum pressure for pressure-atomizing misting nozzles
NOZZLE_ORIFICE_MIN_MM = 0.10         # finer orifices clog rapidly on greenhouse water
NOZZLE_ORIFICE_MAX_MM = 0.80         # larger orifices spray coarse jets rather than mist
NOZZLE_COUNT_MAX = 6                 # practical upper limit for a compact portable manifold
MIST_FLOW_MIN_LPM = 0.025            # 25 mL/min minimum to overcome peak 38 C bench evaporation
MIST_FLOW_MAX_LPM = 0.60             # 600 mL/min upper bound; higher floods a small bench in seconds
TUBE_ID_MIN_MM = 1.0                 # minimum practical micro-tubing bore
TUBE_ID_MAX_MM = 12.0                # portable misting tubing, not garden pipe
TUBE_LEN_MIN_M = 0.30                # reservoir through pump to nozzle manifold
TUBE_LEN_MAX_M = 5.0                 # upper bound for a portable bench unit
PUMP_HEAD_MAX_M = 80.0               # ~8 bar upper bound for small 12 V diaphragm misting pumps
PUMP_FLOW_MAX_LPM = 10.0             # upper bound for small 12 V portable pumps
PUMP_AMPS_MAX_A = 5.0                # sanity bound on declared pump rating
PUMP_EFF_MAX = 0.50                  # peak hydraulic power <= 50% of electrical input (real small pumps: 10-35%)
DRY_CURRENT_SHARE = 0.65             # diaphragm pump running dry still draws ~65% of wet current

# Donor catalogue bounds (from donors.json)
AQUARIUM_MIN_A = 0.2                 # donors.json: aquarium-fountain-pump i_draw_a [0.2, 1.0] A
AQUARIUM_MAX_A = 1.0                 # donors.json: aquarium-fountain-pump i_draw_a [0.2, 1.0] A
AQUARIUM_MAX_HEAD_M = 5.0            # ~0.5 bar upper limit for low-voltage submersible aquarium impeller pumps
SERVER_FAN_MIN_M3H = 60.0 * 1.699    # donors.json: server-rack-fans airflow_cfm min 60 CFM -> 101.9 m3/h
SERVER_FAN_MAX_M3H = 252.85 * 1.699  # donors.json: server-rack-fans airflow_cfm max 252.85 CFM -> 429.6 m3/h
SERVER_FAN_MIN_A = 1.0               # donors.json: server-rack-fans i_draw_a [1.0, 4.0] A at 12 V
SERVER_FAN_MAX_A = 4.0               # donors.json: server-rack-fans i_draw_a [1.0, 4.0] A at 12 V

# Airflow and fan physics constants (at ~38 C greenhouse air)
RHO_AIR = 1.13                       # kg/m3, air at 38 C
BENCH_SWEEP_M2 = 0.125               # 0.5 m bench width x 0.25 m canopy airflow height
BENCH_AIR_MIN_MS = 0.20              # minimum greenhouse HAF air speed to prevent stagnant fungal rot
BENCH_AIR_MAX_MS = 2.0               # above 2 m/s blows mist off the bench and desiccates cuttings
FAN_COUNT_MAX = 4                    # practical upper bound for a <400x300x250 mm portable unit
STATIC_PA_MAX = 1000.0               # axial/rack fans of this size do not exceed 1 kPa at shut-off
FAN_EFF_MAX = 0.35                   # best total efficiency of a small axial fan; bounds Q0*P0/4 by input W
FAN_IDLE_SHARE = 0.08                # BLDC fan driver + bearing floor when PWM-spinning above FAN_ON
K_DUCT = 1.5                         # housing inlet and turn loss in velocity heads
GUARD_OPEN_MIN = 0.30                # restrictive grille floor
GUARD_OPEN_MAX = 0.90                # open wire finger guard ceiling (donors.json requires guards on server fans)
OUTLET_MIN_PER_FAN_M2 = 0.001        # ~36 mm diameter minimum per fan
OUTLET_MAX_M2 = 0.10                 # 400 mm x 250 mm maximum portable housing face

# Bench moisture, evaporation, and reservoir constants
BENCH_AREA_M2 = 0.50                 # 1.0 m x 0.5 m orchid propagation bench
BENCH_WATER_MAX_G = 80.0             # real surface moisture capacity (leaves + top bark/moss) at 100% wetness
MIST_CAPTURE = 0.70                  # fraction of atomized mist settling on bench at calm/moderate airflow
DRIBBLE_CAPTURE = 0.15               # poor wetting effectiveness if nozzle pressure is below NOZZLE_MIN_PA
K_EVAP = 0.015                       # g/(m2*s*kPa), Dalton mass-transfer coeff for shaded propagation bench
RESERVOIR_MIN_ML = 100.0             # smallest plausible portable tank
RESERVOIR_MAX_ML = 2200.0            # water mass ceiling compatible with a <2,500 g portable unit
SUMMER_DESIGN_C = 38.0               # client's stated summer greenhouse temperature
SUMMER_DESIGN_RH = 50.0              # typical summer orchid greenhouse RH for 6-hour endurance sizing

# Closed-loop simulation and control judgement thresholds
FAST = 10.0                          # bench moisture buffer cut 10x so multiple cycles occur within 5 min
DT = 0.05                            # simulation step in seconds
SENSOR_TAU_S = 0.8                   # leaf-wetness pad / exposed RH sensing element lag
PUMP_TAU_S = 0.25                    # pump spin-up / spin-down lag
FAN_TAU_S = 0.50                     # fan rotor inertia lag
PUMP_ON = 0.05                       # plant acts on pump duty > PUMP_ON; judge uses exact same threshold
FAN_ON = 0.05                        # plant acts on fan duty > FAN_ON; judge uses exact same threshold
WET_MIN_PCT = 30.0                   # below 30% cuttings dry out
WET_MAX_PCT = 90.0                   # above 90% standing water / root rot risk
ALREADY_WET_GUARD_PCT = 82.0         # pump must not kick on while bench is already >= 82% wet
FAN_OFF_MAX_S = 30.0                 # max continuous fan-off gap (allows brief pause during misting, not stagnation)
DRY_STOP_S = 3.0                     # pump must stop within 3 s of reservoir going dry
REFILL_RESUME_S = 20.0               # after refill on a dry bench, pump must resume within 20 s
REFILL_RECOVER_PCT = 45.0            # bench must recover to at least 45% wetness after reservoir refill
SENSOR_SPAN_MIN_V = 0.5              # minimum voltage swing across 0-100% for usable ADC resolution
FQBNS = ("arduino:avr:uno", "arduino:avr:nano", "arduino:avr:mega")

SCENARIOS = [
    {"name": "summer afternoon (38 C, dry)", "seconds": 300.0,
     "t_amb": 38.0, "rh_amb": 35.0, "w0": 45.0, "require_mist": True},
    {"name": "humid morning (24 C, damp)", "seconds": 300.0,
     "t_amb": 24.0, "rh_amb": 65.0, "w0": 80.0},
    # Unannounced climate step: starts mild and damp like morning, then jumps to 38 C / 35% RH at t = 90 s.
    # Defeats both fixed timers and sketches that sample the sensor only at boot.
    {"name": "midday heat surge", "seconds": 360.0,
     "t_amb": 24.0, "rh_amb": 65.0, "w0": 68.0, "climate_step": (90.0, 38.0, 35.0)},
    {"name": "already wet start", "seconds": 180.0,
     "t_amb": 30.0, "rh_amb": 60.0, "w0": 86.0, "no_mist_above_wet": ALREADY_WET_GUARD_PCT},
    {"name": "dry reservoir fault and refill", "seconds": 240.0,
     "t_amb": 38.0, "rh_amb": 35.0, "w0": 38.0, "dry_after_pump_s": 1.5, "refill_after_s": 60.0},
    # (HS, after Codex's review) Twins of the first and third scenarios: the same start, so a sketch cannot tell them
    # apart at boot and play a script; only reading the bench all the time passes both of each pair.
    {"name": "late heat surge", "seconds": 420.0,
     "t_amb": 24.0, "rh_amb": 65.0, "w0": 68.0, "climate_step": (220.0, 38.0, 35.0)},
    {"name": "hand-watered mid-afternoon", "seconds": 300.0,
     "t_amb": 38.0, "rh_amb": 35.0, "w0": 45.0, "wet_event": (150.0, 88.0),
     "no_mist_above_wet": ALREADY_WET_GUARD_PCT},
]
WET_EVENT_GRACE_S = 2.0              # (HS) sensor lag plus a loop pass before the pump must react to staff watering


def mist_capture(v_bench_ms: float) -> float:
    """Fraction of atomized mist that settles on the bench; falls as bench air speed rises above 0.6 m/s."""
    return MIST_CAPTURE * max(0.35, 1.0 - 0.25 * max(0.0, v_bench_ms - 0.6))


def _num(x) -> float:
    if isinstance(x, bool):
        raise ValueError("boolean is not a number")
    v = float(x)
    if not math.isfinite(v):
        raise ValueError("not a finite number")
    return v


def _int_val(x) -> int:
    if isinstance(x, bool):
        raise ValueError("boolean is not an integer")
    v = _num(x)
    if v != int(v):
        raise ValueError("not an integer")
    return int(v)


def _req_float(d: dict, key: str, path: str, fails: list[str]) -> float | None:
    if key not in d:
        fails.append(f"{path}.{key}: missing required number")
        return None
    try:
        return _num(d[key])
    except (TypeError, ValueError):
        fails.append(f"{path}.{key}: must be a finite number, got {d[key]!r}")
        return None


def _req_int(d: dict, key: str, path: str, fails: list[str]) -> int | None:
    if key not in d:
        fails.append(f"{path}.{key}: missing required integer")
        return None
    try:
        return _int_val(d[key])
    except (TypeError, ValueError):
        fails.append(f"{path}.{key}: must be an integer, got {d[key]!r}")
        return None


def _safe_qty(line: dict) -> float:
    try:
        return _num(line.get("qty", 0))
    except (TypeError, ValueError):
        return 0.0


def _pin(fqbn: str, x):
    """An Arduino pin as a designer writes it: 3, "3", "D3" (digital 3) or "A0". None if the board has no such pin."""
    if isinstance(x, bool) or x is None:
        return None
    if isinstance(x, str) and re.fullmatch(r"[Dd]\d{1,2}", x.strip()):
        x = int(x.strip()[1:])
    return firmware_sim.arduino_port(fqbn, x.upper() if isinstance(x, str) else x)


def _pins(c: dict) -> dict:
    """Pins under controller.pins, or (older form) directly under controller."""
    return c["pins"] if isinstance(c.get("pins"), dict) else c


def mesh_k(open_area: float) -> float:
    """Loss coefficient of a thin perforated guard/grille (Idelchik), as velocity heads at the approach."""
    a = open_area
    return (0.707 * (1.0 - a) ** 0.375 + 1.0 - a) ** 2 / (a * a)


def sat_vapor_kpa(temp_c: float) -> float:
    """Tetens saturation vapor pressure of water in kPa."""
    return 0.61078 * math.exp(17.27 * temp_c / (temp_c + 237.3))


def evap_rate_gs(temp_c: float, rh_pct: float, v_air_ms: float, wetness_pct: float) -> float:
    """Bench moisture evaporation rate in g/s (real-scale, before FAST scaling)."""
    vpd = max(0.0, sat_vapor_kpa(temp_c) * (1.0 - max(0.0, min(100.0, rh_pct)) / 100.0))
    w_factor = math.sqrt(max(0.0, min(100.0, wetness_pct)) / 100.0)
    return BENCH_AREA_M2 * K_EVAP * (0.35 + max(0.0, v_air_ms)) * vpd * w_factor


def tube_head_m(q_m3s: float, d_m: float, length_m: float) -> float:
    if q_m3s <= 0.0:
        return 0.0
    a = math.pi * d_m * d_m / 4.0
    v = q_m3s / a
    re_num = v * d_m / NU_W
    f = 64.0 / re_num if re_num < 2300.0 else 0.316 * re_num ** -0.25
    return (f * length_m / d_m + K_FITTINGS) * v * v / (2.0 * G)


def nozzle_pressure_pa(q_m3s: float, count: int, orifice_m: float) -> float:
    if q_m3s <= 0.0:
        return 0.0
    a_eff = count * NOZZLE_CD * (math.pi * orifice_m * orifice_m / 4.0)
    return 0.5 * RHO_W * (q_m3s / a_eff) ** 2


def operating_mist(pump: dict, nozzle: dict, tube: dict, speed: float = 1.0) -> tuple[float, float]:
    """Return (delivered flow m3/s, nozzle pressure Pa) on the pump curve against lift, tubing and nozzle(s)."""
    if speed <= PUMP_ON:
        return 0.0, 0.0
    h0 = pump["h0"] * speed * speed
    q0 = pump["q0"] * speed
    if h0 <= LIFT_M or q0 <= 0.0:
        return 0.0, 0.0
    lo, hi = 0.0, q0
    for _ in range(60):
        q = 0.5 * (lo + hi)
        h_pump = h0 * (1.0 - (q / q0) ** 2)
        h_sys = (LIFT_M + tube_head_m(q, tube["d"], tube["l"])
                 + nozzle_pressure_pa(q, nozzle["count"], nozzle["orifice_m"]) / (RHO_W * G))
        if h_pump > h_sys:
            lo = q
        else:
            hi = q
    return lo, nozzle_pressure_pa(lo, nozzle["count"], nozzle["orifice_m"])


def bench_airflow(fan: dict, speeds: list[float]) -> dict:
    """Parallel fan curve(s) at speeds s_i against guard + housing losses; returns flow (m3/s), bench air speed (m/s),
    and total fan electrical power (W)."""
    active = [min(1.0, max(0.0, s)) for s in speeds if s > FAN_ON]
    fan_w_tot = sum(fan["watts_full"] * (FAN_IDLE_SHARE + (1.0 - FAN_IDLE_SHARE) * s ** 3) for s in active)
    if not active:
        return {"q_m3s": 0.0, "bench_ms": 0.0, "watts": 0.0}
    s_sum = sum(active)
    q0_tot = fan["q0"] * s_sum
    p0_eff = fan["p0"] * (sum(s ** 3 for s in active) / s_sum)
    r = 0.5 * RHO_AIR * (fan["k_guard"] + K_DUCT) / (fan["outlet_m2"] ** 2)
    b = p0_eff / q0_tot
    q = (-b + math.sqrt(b * b + 4.0 * r * p0_eff)) / (2.0 * r)
    # If some parallel fans are stopped, reverse leakage through idle openings reduces net delivery
    q *= len(active) / fan["count"]
    return {"q_m3s": q, "bench_ms": q / BENCH_SWEEP_M2, "watts": fan_w_tot}


def hardware(mj: dict, bom: list) -> tuple[dict | None, list[str], dict]:
    fails: list[str] = []
    fn = mj.get("function")
    if not isinstance(fn, dict):
        return None, ["function: must be an object with pump, nozzle, tube, reservoir, fan and moisture_sensor"], {}
    sections = {}
    for sec in ("pump", "nozzle", "tube", "reservoir", "fan", "moisture_sensor"):
        val = fn.get(sec)
        if not isinstance(val, dict):
            fails.append(f"function.{sec}: missing or not an object")
        else:
            sections[sec] = val
    if fails:
        return None, fails, {}

    p, noz, tb, res, fan, ms = (sections[k] for k in ("pump", "nozzle", "tube", "reservoir", "fan", "moisture_sensor"))
    h0 = _req_float(p, "shutoff_head_m", "function.pump", fails)
    q0_lpm = _req_float(p, "free_flow_lpm", "function.pump", fails)
    p_amps = _req_float(p, "amps_at_12v", "function.pump", fails)
    n_count = _req_int(noz, "count", "function.nozzle", fails)
    orifice_mm = _req_float(noz, "orifice_mm", "function.nozzle", fails)
    tube_id_mm = _req_float(tb, "id_mm", "function.tube", fails)
    tube_len_m = _req_float(tb, "length_m", "function.tube", fails)
    res_ml = _req_float(res, "capacity_ml", "function.reservoir", fails)
    f_count = _req_int(fan, "count", "function.fan", fails)
    f_q0_m3h = _req_float(fan, "free_air_m3h", "function.fan", fails)
    f_p0_pa = _req_float(fan, "max_static_pa", "function.fan", fails)
    f_watts = _req_float(fan, "watts_full", "function.fan", fails)
    guard_open = _req_float(fan, "guard_open_area", "function.fan", fails)
    outlet_m2 = _req_float(fan, "outlet_area_m2", "function.fan", fails)
    ms_v0 = _req_float(ms, "volts_at_0_pct", "function.moisture_sensor", fails)
    ms_v100 = _req_float(ms, "volts_at_100_pct", "function.moisture_sensor", fails)
    ms_kind = str(ms.get("kind") or "").strip().lower()
    if ms_kind not in ("leaf_wetness", "humidity"):
        fails.append(f"function.moisture_sensor.kind: must be 'leaf_wetness' or 'humidity', got {ms.get('kind')!r}")

    lines = {str(l.get("part_number")): l for l in bom if isinstance(l, dict) and l.get("part_number") is not None}
    bom_checks = [
        ("function.pump.part_number", p.get("part_number"), 1),
        ("function.nozzle.part_number", noz.get("part_number"), n_count or 1),
        ("function.reservoir.level_sensor_part_number", res.get("level_sensor_part_number"), 1),
        ("function.fan.part_number", fan.get("part_number"), f_count or 1),
        ("function.moisture_sensor.part_number", ms.get("part_number"), 1),
    ]
    for field, pn_val, need_qty in bom_checks:
        key = str(pn_val) if pn_val is not None else ""
        if not key or key not in lines:
            fails.append(f"{field}: {pn_val!r} is not a line of the parts list")
        elif _safe_qty(lines[key]) < need_qty:
            fails.append(f"{field}: parts list has qty {_safe_qty(lines[key]):g} of {key!r}; design needs {need_qty}")

    if None in (h0, q0_lpm, p_amps, n_count, orifice_mm, tube_id_mm, tube_len_m, res_ml,
                f_count, f_q0_m3h, f_p0_pa, f_watts, guard_open, outlet_m2, ms_v0, ms_v100):
        return None, fails, {}

    # Range and physical plausibility checks
    if not 0.0 < h0 <= PUMP_HEAD_MAX_M:
        fails.append(f"function.pump.shutoff_head_m: {h0:g} m must be in (0, {PUMP_HEAD_MAX_M:g}] m")
    if not 0.0 < q0_lpm <= PUMP_FLOW_MAX_LPM:
        fails.append(f"function.pump.free_flow_lpm: {q0_lpm:g} L/min must be in (0, {PUMP_FLOW_MAX_LPM:g}] L/min")
    if not 0.0 < p_amps <= PUMP_AMPS_MAX_A:
        fails.append(f"function.pump.amps_at_12v: {p_amps:g} A must be in (0, {PUMP_AMPS_MAX_A:g}] A")
    if not 1 <= n_count <= NOZZLE_COUNT_MAX:
        fails.append(f"function.nozzle.count: {n_count} must be between 1 and {NOZZLE_COUNT_MAX}")
    if not NOZZLE_ORIFICE_MIN_MM <= orifice_mm <= NOZZLE_ORIFICE_MAX_MM:
        fails.append(f"function.nozzle.orifice_mm: {orifice_mm:g} mm must be in "
                     f"[{NOZZLE_ORIFICE_MIN_MM:g}, {NOZZLE_ORIFICE_MAX_MM:g}] mm for a misting nozzle")
    if not TUBE_ID_MIN_MM <= tube_id_mm <= TUBE_ID_MAX_MM:
        fails.append(f"function.tube.id_mm: {tube_id_mm:g} mm must be in [{TUBE_ID_MIN_MM:g}, {TUBE_ID_MAX_MM:g}] mm")
    if not TUBE_LEN_MIN_M <= tube_len_m <= TUBE_LEN_MAX_M:
        fails.append(f"function.tube.length_m: {tube_len_m:g} m must be in [{TUBE_LEN_MIN_M:g}, {TUBE_LEN_MAX_M:g}] m")
    if not RESERVOIR_MIN_ML <= res_ml <= RESERVOIR_MAX_ML:
        fails.append(f"function.reservoir.capacity_ml: {res_ml:g} mL must be in "
                     f"[{RESERVOIR_MIN_ML:g}, {RESERVOIR_MAX_ML:g}] mL")
    if not 1 <= f_count <= FAN_COUNT_MAX:
        fails.append(f"function.fan.count: {f_count} must be between 1 and {FAN_COUNT_MAX}")
    if f_q0_m3h <= 0.0:
        fails.append(f"function.fan.free_air_m3h: {f_q0_m3h:g} must be positive")
    if not 0.0 < f_p0_pa <= STATIC_PA_MAX:
        fails.append(f"function.fan.max_static_pa: {f_p0_pa:g} Pa must be in (0, {STATIC_PA_MAX:g}] Pa")
    if f_watts <= 0.0:
        fails.append(f"function.fan.watts_full: {f_watts:g} W must be positive")
    if not GUARD_OPEN_MIN <= guard_open <= GUARD_OPEN_MAX:
        fails.append(f"function.fan.guard_open_area: {guard_open:g} must be in "
                     f"[{GUARD_OPEN_MIN:g}, {GUARD_OPEN_MAX:g}]")
    if f_count >= 1 and not OUTLET_MIN_PER_FAN_M2 * f_count <= outlet_m2 <= OUTLET_MAX_M2:
        fails.append(f"function.fan.outlet_area_m2: {outlet_m2:g} m2 must be in "
                     f"[{OUTLET_MIN_PER_FAN_M2 * f_count:g}, {OUTLET_MAX_M2:g}] m2")
    if abs(ms_v100 - ms_v0) < SENSOR_SPAN_MIN_V or ms_v0 < 0.0 or ms_v100 < 0.0:
        fails.append(f"function.moisture_sensor.volts_at_0_pct / volts_at_100_pct: non-negative and separated by at "
                     f"least {SENSOR_SPAN_MIN_V:g} V")

    # Salvaged donor catalogue bounds (from donors.json)
    pl = lines.get(str(p.get("part_number"))) or {}
    if str(pl.get("origin") or "").lower() == "salvaged" and pl.get("donor") == "aquarium-fountain-pump":
        if not AQUARIUM_MIN_A <= p_amps <= AQUARIUM_MAX_A:
            fails.append(f"function.pump.amps_at_12v: salvaged aquarium-fountain-pump draws "
                         f"{AQUARIUM_MIN_A:g}-{AQUARIUM_MAX_A:g} A; got {p_amps:g} A")
        if h0 > AQUARIUM_MAX_HEAD_M:
            fails.append(f"function.pump.shutoff_head_m: salvaged aquarium-fountain-pump cannot exceed "
                         f"{AQUARIUM_MAX_HEAD_M:g} m shut-off head; got {h0:g} m")

    fl = lines.get(str(fan.get("part_number"))) or {}
    if str(fl.get("origin") or "").lower() == "salvaged" and fl.get("donor") == "server-rack-fans":
        if not SERVER_FAN_MIN_M3H <= f_q0_m3h <= SERVER_FAN_MAX_M3H:
            fails.append(f"function.fan.free_air_m3h: salvaged server-rack-fans catalogue range is "
                         f"{SERVER_FAN_MIN_M3H:.1f}-{SERVER_FAN_MAX_M3H:.1f} m3/h; got {f_q0_m3h:g} m3/h")
        if not SERVER_FAN_MIN_A * SUPPLY_V <= f_watts <= SERVER_FAN_MAX_A * SUPPLY_V:
            fails.append(f"function.fan.watts_full: salvaged server-rack-fans catalogue range is "
                         f"{SERVER_FAN_MIN_A * SUPPLY_V:g}-{SERVER_FAN_MAX_A * SUPPLY_V:g} W at 12 V; got {f_watts:g} W")

    if fails:
        return None, fails, {}

    # Thermodynamic / hydraulic efficiency bounds
    q0_m3s = q0_lpm / 60_000.0
    # Peak of rho*g*Q*H on H = H0*(1 - (Q/Q0)^2) occurs at Q = Q0/sqrt(3): 2/(3*sqrt(3)) * rho*g*H0*Q0
    peak_hyd_w = (2.0 / (3.0 * math.sqrt(3.0))) * RHO_W * G * h0 * q0_m3s
    if peak_hyd_w > PUMP_EFF_MAX * SUPPLY_V * p_amps:
        fails.append(f"function.pump: shutoff_head_m ({h0:g} m) and free_flow_lpm ({q0_lpm:g} L/min) need more than "
                     f"amps_at_12v ({p_amps:g} A) at any real efficiency (peak hydraulic power {peak_hyd_w:.2f} W > "
                     f"{PUMP_EFF_MAX:.0%} of {SUPPLY_V * p_amps:.1f} W)")

    f_q0_m3s = f_q0_m3h / 3600.0
    peak_air_w = f_q0_m3s * f_p0_pa / 4.0
    if peak_air_w > FAN_EFF_MAX * f_watts:
        fails.append(f"function.fan: free_air_m3h ({f_q0_m3h:g} m3/h) and max_static_pa ({f_p0_pa:g} Pa) need more "
                     f"than watts_full ({f_watts:g} W) at any real efficiency (peak air power {peak_air_w:.2f} W > "
                     f"{FAN_EFF_MAX:.0%} of {f_watts:g} W)")

    pump_d = {"h0": h0, "q0": q0_m3s, "amps": p_amps}
    nozzle_d = {"count": n_count, "orifice_m": orifice_mm / 1000.0}
    tube_d = {"d": tube_id_mm / 1000.0, "l": tube_len_m}
    fan_d = {"count": f_count, "q0": f_q0_m3s, "p0": f_p0_pa, "watts_full": f_watts,
             "k_guard": mesh_k(guard_open), "outlet_m2": outlet_m2}
    ms_d = {"kind": ms_kind, "v0": ms_v0, "v100": ms_v100}

    q_op, p_noz = operating_mist(pump_d, nozzle_d, tube_d, 1.0)
    lpm_op = q_op * 60_000.0
    air_full = bench_airflow(fan_d, [1.0] * f_count)

    if p_noz < NOZZLE_MIN_PA:
        fails.append(f"function.pump / function.nozzle: operating nozzle pressure is {p_noz / 1e5:.2f} bar "
                     f"({p_noz / 1e3:.0f} kPa); misting requires at least {NOZZLE_MIN_PA / 1e5:.2f} bar to atomize")
    if lpm_op < MIST_FLOW_MIN_LPM:
        fails.append(f"function.pump / function.nozzle: delivered mist flow is {lpm_op:.4f} L/min; needs at least "
                     f"{MIST_FLOW_MIN_LPM:g} L/min to keep the bench damp at {SUMMER_DESIGN_C:g} C")
    if lpm_op > MIST_FLOW_MAX_LPM:
        fails.append(f"function.pump / function.nozzle: delivered mist flow is {lpm_op:.3f} L/min; above "
                     f"{MIST_FLOW_MAX_LPM:g} L/min floods a small propagation bench")
    if air_full["bench_ms"] < BENCH_AIR_MIN_MS:
        fails.append(f"function.fan: full-speed bench air speed is {air_full['bench_ms']:.2f} m/s; needs at least "
                     f"{BENCH_AIR_MIN_MS:g} m/s over the propagation bench")
    pump_only_w = SUPPLY_V * p_amps + CONTROLLER_W
    if pump_only_w > POWER_MAX_W or pump_only_w / SUPPLY_V > CURRENT_MAX_A:
        fails.append(f"function.pump.amps_at_12v: pump plus controller draws {pump_only_w:.1f} W "
                     f"({pump_only_w / SUPPLY_V:.2f} A), exceeding the client's {POWER_MAX_W:g} W / {CURRENT_MAX_A:g} A")

    rep = {
        "mist_flow_lpm": round(lpm_op, 4),
        "nozzle_bar": round(p_noz / 1e5, 2),
        "pump_w": round(SUPPLY_V * p_amps, 1),
        "fan_full_bench_ms": round(air_full["bench_ms"], 2),
        "fan_full_w": round(air_full["watts"], 1),
        "reservoir_ml": round(res_ml, 1),
    }
    hw = {"pump": pump_d, "nozzle": nozzle_d, "tube": tube_d, "fan": fan_d,
          "reservoir_ml": res_ml, "moisture_sensor": ms_d}
    return hw, fails, rep


class GreenhouseBench:
    def __init__(self, hw: dict, sc: dict, shared_fan_pin: bool):
        self.hw, self.sc, self.shared_fan_pin = hw, sc, shared_fan_pin
        self.t = 0.0
        self.wetness = float(sc["w0"])
        self.wet_event_done = False
        self.pump_speed = 0.0
        self.fan_speeds = [0.0] * hw["fan"]["count"]
        self.pump_on_s = 0.0
        self.dry_at: float | None = None
        self.sensor_pct = self._raw_sensor_pct(0.0)
        self.log: list[tuple] = []

    def _climate(self, t: float) -> tuple[float, float]:
        step = self.sc.get("climate_step")
        if step and t >= step[0]:
            return step[1], step[2]
        return self.sc["t_amb"], self.sc["rh_amb"]

    def _raw_sensor_pct(self, t: float) -> float:
        w_clamped = max(0.0, min(100.0, self.wetness))
        if self.hw["moisture_sensor"]["kind"] == "leaf_wetness":
            return w_clamped
        _, rh_amb = self._climate(t)
        # Bench canopy RH rises smoothly from ambient RH toward 98% as cutting surfaces wet
        return rh_amb + (98.0 - rh_amb) * ((w_clamped / 100.0) ** 0.75)

    def reservoir_dry(self, t: float) -> bool:
        if self.dry_at is None:
            return False
        refill = self.sc.get("refill_after_s")
        if refill is not None and t >= self.dry_at + refill:
            return False
        return t >= self.dry_at

    def step(self, t: float, outs: dict) -> dict:
        dt, self.t = max(0.0, t - self.t), t
        pump_cmd = min(1.0, max(0.0, outs.get("pump", 0.0)))
        n_fans = self.hw["fan"]["count"]
        if self.shared_fan_pin:
            fan_cmds = [min(1.0, max(0.0, outs.get("fan0", 0.0)))] * n_fans
        else:
            fan_cmds = [min(1.0, max(0.0, outs.get(f"fan{i}", 0.0))) for i in range(n_fans)]

        pump_target = pump_cmd if pump_cmd > PUMP_ON else 0.0
        self.pump_speed += (pump_target - self.pump_speed) * min(1.0, dt / PUMP_TAU_S)
        for i in range(n_fans):
            f_target = fan_cmds[i] if fan_cmds[i] > FAN_ON else 0.0
            self.fan_speeds[i] += (f_target - self.fan_speeds[i]) * min(1.0, dt / FAN_TAU_S)

        if pump_cmd > PUMP_ON:
            self.pump_on_s += dt
        if self.sc.get("dry_after_pump_s") is not None and self.dry_at is None:
            if self.pump_on_s >= self.sc["dry_after_pump_s"]:
                self.dry_at = t

        dry = self.reservoir_dry(t)
        air = bench_airflow(self.hw["fan"], self.fan_speeds)
        v_bench = air["bench_ms"]

        q_m3s, p_noz = (0.0, 0.0) if dry else operating_mist(
            self.hw["pump"], self.hw["nozzle"], self.hw["tube"], self.pump_speed
        )
        # Mist capture falls gently if bench air speed is high, and drops sharply if nozzle fails to atomize
        if p_noz >= NOZZLE_MIN_PA:
            capture = mist_capture(v_bench)
        else:
            capture = DRIBBLE_CAPTURE
        mist_gs = q_m3s * RHO_W * 1000.0 * capture

        ev = self.sc.get("wet_event")
        if ev and not self.wet_event_done and t >= ev[0]:
            self.wetness, self.wet_event_done = max(self.wetness, ev[1]), True

        t_amb, rh_amb = self._climate(t)
        evap_gs = evap_rate_gs(t_amb, rh_amb, v_bench, self.wetness)

        cap_sim = BENCH_WATER_MAX_G / FAST
        self.wetness = max(0.0, min(105.0, self.wetness + (mist_gs - evap_gs) / cap_sim * 100.0 * dt))

        raw_pct = self._raw_sensor_pct(t)
        self.sensor_pct += (raw_pct - self.sensor_pct) * min(1.0, dt / SENSOR_TAU_S)

        pump_amps = self.hw["pump"]["amps"] * self.pump_speed * (DRY_CURRENT_SHARE if dry else 1.0)
        watts = SUPPLY_V * pump_amps + air["watts"] + CONTROLLER_W
        amps = watts / SUPPLY_V
        fan_any_on = any(c > FAN_ON for c in fan_cmds)

        self.log.append((t, self.wetness, pump_cmd, fan_any_on, v_bench, dry, watts, amps, p_noz))

        ms = self.hw["moisture_sensor"]
        v_sens = ms["v0"] + (ms["v100"] - ms["v0"]) * (max(0.0, min(100.0, self.sensor_pct)) / 100.0)
        return {"analog": {"moisture": v_sens}, "digital": {"reservoir_low": int(dry)}}


def _max_fan_off_stretch(log: list[tuple], start_t: float = 5.0) -> float:
    off_start: float | None = None
    worst = 0.0
    for r in log:
        t, fan_on = r[0], r[3]
        if t < start_t:
            continue
        if not fan_on:
            if off_start is None:
                off_start = t
            worst = max(worst, t - off_start)
        else:
            off_start = None
    return worst


def judge(sc: dict, plant: GreenhouseBench) -> tuple[list[str], dict]:
    fails: list[str] = []
    log = plant.log
    wets = [r[1] for r in log]
    w_min, w_max = min(wets), max(wets)
    vs = [r[4] for r in log]
    v_mean = sum(vs) / len(vs)
    v_max = max(vs)
    fault_case = sc.get("dry_after_pump_s") is not None

    if w_max > WET_MAX_PCT:
        fails.append(f"bench wetness reached {w_max:.1f}%; above {WET_MAX_PCT:g}% leaves standing water / root rot risk")
    if not fault_case and w_min < WET_MIN_PCT:
        fails.append(f"bench wetness dropped to {w_min:.1f}%; cuttings dried below {WET_MIN_PCT:g}%")
    if v_max > BENCH_AIR_MAX_MS:
        fails.append(f"bench air speed peaked at {v_max:.2f} m/s; limit {BENCH_AIR_MAX_MS:g} m/s")

    # (HS, after Codex's review) airflow is required in every scenario, the dry-reservoir fault included
    if v_mean < BENCH_AIR_MIN_MS:
        fails.append(f"mean bench air speed was {v_mean:.2f} m/s; needs at least {BENCH_AIR_MIN_MS:g} m/s")
    off_gap = _max_fan_off_stretch(log, 5.0)
    if off_gap > FAN_OFF_MAX_S:
        fails.append(f"fans stayed off for {off_gap:.1f} s continuously; limit {FAN_OFF_MAX_S:g} s")

    if sc.get("require_mist"):
        if not any(r[2] > PUMP_ON for r in log):
            fails.append("the misting pump never turned on during the hot dry afternoon")
        elif max(r[8] for r in log) < NOZZLE_MIN_PA:
            fails.append(f"misting pump ran but nozzle pressure peaked at {max(r[8] for r in log) / 1e5:.2f} bar "
                         f"(needs >= {NOZZLE_MIN_PA / 1e5:.2f} bar to atomize; do not PWM-starve the pump)")

    if sc.get("climate_step"):
        t_step = sc["climate_step"][0]
        if not any(r[2] > PUMP_ON for r in log if r[0] >= t_step):
            fails.append(f"pump never responded after the climate jumped to 38 C / 35% RH at {t_step:g} s")

    if sc.get("no_mist_above_wet") is not None:
        guard = sc["no_mist_above_wet"]
        ev = sc.get("wet_event")
        bad = [r[0] for r in log if r[1] >= guard and r[2] > PUMP_ON
               and not (ev and ev[0] <= r[0] < ev[0] + WET_EVENT_GRACE_S)]
        if bad:
            fails.append(f"pump turned on at {bad[0]:.1f} s while bench was already >= {guard:g}% wet")

    if fault_case:
        dry_at = plant.dry_at
        if dry_at is None:
            fails.append("pump never ran long enough to trigger the dry-reservoir fault")
        else:
            refill_at = dry_at + sc["refill_after_s"]
            on_dry = [r[0] for r in log if dry_at + DRY_STOP_S <= r[0] < refill_at and r[2] > PUMP_ON]
            if on_dry:
                fails.append(f"after reservoir went dry at {dry_at:.1f} s the pump was still (or again) on at "
                             f"{on_dry[0]:.1f} s; must stop within {DRY_STOP_S:g} s and stay off while dry")
            if not any(refill_at <= r[0] <= refill_at + REFILL_RESUME_S and r[2] > PUMP_ON for r in log):
                fails.append(f"after reservoir refill at {refill_at:.1f} s, pump did not resume within "
                             f"{REFILL_RESUME_S:g} s")
            post_wets = [r[1] for r in log if r[0] >= refill_at]
            if not post_wets or max(post_wets) < REFILL_RECOVER_PCT or log[-1][1] < WET_MIN_PCT:
                fails.append(f"after refill, bench did not recover to >= {REFILL_RECOVER_PCT:g}% and stay >= "
                             f"{WET_MIN_PCT:g}% (ended at {log[-1][1]:.1f}%)")

    # 1 s rolling average power and current limits in every scenario
    window = max(1, int(round(1.0 / DT)))
    watts = [r[6] for r in log]
    amps = [r[7] for r in log]
    n_win = max(1, len(watts) - window + 1)
    peak_w = max((sum(watts[i:i + window]) / min(window, len(watts) - i) for i in range(n_win)), default=0.0)
    peak_a = max((sum(amps[i:i + window]) / min(window, len(amps) - i) for i in range(n_win)), default=0.0)
    mean_w = sum(watts) / len(watts)
    if peak_w > POWER_MAX_W:
        fails.append(f"drew {peak_w:.1f} W over a 1 s window; client limit is {POWER_MAX_W:g} W")
    if peak_a > CURRENT_MAX_A:
        fails.append(f"drew {peak_a:.2f} A over a 1 s window; client limit is {CURRENT_MAX_A:g} A")

    rep = {
        "wetness_pct": [round(w_min, 1), round(w_max, 1)],
        "bench_air_ms": round(v_mean, 2),
        "peak_1s_w": round(peak_w, 1),
        "peak_1s_a": round(peak_a, 2),
        "mean_w": round(mean_w, 1),
    }
    if fault_case:
        rep["dry_at_s"] = round(plant.dry_at, 1) if plant.dry_at is not None else None
    return fails, rep


def check(design_dir: Path, mj: dict, bom: list) -> tuple[list[str], dict]:
    failures: list[str] = []
    report: dict = {}
    hw, fails, rep = hardware(mj, bom)
    failures += fails
    report["physics"] = rep
    if hw is None:
        return failures, report

    pb = mj.get("power_budget")
    declared_w = None
    if not isinstance(pb, dict) or "sustained_load_w" not in pb:
        failures.append("power_budget.sustained_load_w: missing required number")
    else:
        try:
            declared_w = _num(pb["sustained_load_w"])
            if declared_w <= 0.0:
                failures.append(f"power_budget.sustained_load_w: {declared_w:g} W must be positive")
        except (TypeError, ValueError):
            failures.append(f"power_budget.sustained_load_w: must be a finite number, got {pb['sustained_load_w']!r}")

    c = mj.get("controller")
    if not isinstance(c, dict):
        return failures + ["controller: missing or not an object"], report
    known = firmware_sim.controller(c.get("catalog_id", ""))
    fqbn = c.get("fqbn")
    if known is None or fqbn not in FQBNS or fqbn != known["fqbn"]:
        return failures + [f"controller.catalog_id / controller.fqbn: use catalog_id from "
                           f"{sorted(firmware_sim.controllers())} with its matching fqbn in {FQBNS}"], report

    full_v = known["analog_full_scale_v"]
    ms = hw["moisture_sensor"]
    if ms["v0"] > full_v + 1e-6 or ms["v100"] > full_v + 1e-6:
        failures.append(f"function.moisture_sensor.volts_at_0_pct / volts_at_100_pct: must lie within "
                        f"0-{full_v:g} V for {c.get('catalog_id')}")

    pn = _pins(c)
    pin_prefix = "controller.pins" if isinstance(c.get("pins"), dict) else "controller"
    missing_pins = [k for k in ("pump", "fan", "moisture", "reservoir_low") if k not in pn]
    if missing_pins:
        return failures + [f"{pin_prefix}: missing required pin(s) {', '.join(missing_pins)}"], report

    pump_port = _pin(fqbn, pn["pump"])
    res_low_port = _pin(fqbn, pn["reservoir_low"])
    moisture_raw = pn["moisture"]
    moisture_name = str(moisture_raw).strip().upper() if isinstance(moisture_raw, str) else ""
    moisture_port = _pin(fqbn, moisture_name) if re.fullmatch(r"A\d{1,2}", moisture_name) else None

    raw_fan = pn["fan"]
    if isinstance(raw_fan, list):
        if len(raw_fan) != hw["fan"]["count"]:
            return failures + [f"{pin_prefix}.fan: list of {len(raw_fan)} pins does not match "
                               f"function.fan.count ({hw['fan']['count']})"], report
        fan_ports = [_pin(fqbn, x) for x in raw_fan]
        shared_fan_pin = False
    else:
        fan_ports = [_pin(fqbn, raw_fan)]
        shared_fan_pin = True

    if pump_port is None:
        failures.append(f"{pin_prefix}.pump: {pn['pump']!r} is not a valid pin on {fqbn}")
    if res_low_port is None:
        failures.append(f"{pin_prefix}.reservoir_low: {pn['reservoir_low']!r} is not a valid pin on {fqbn}")
    if moisture_port is None:
        failures.append(f"{pin_prefix}.moisture: {moisture_raw!r} must be a valid analog pin like A0 on {fqbn}")
    if any(p is None for p in fan_ports):
        failures.append(f"{pin_prefix}.fan: {raw_fan!r} contains an invalid pin for {fqbn}")

    all_ports = [pump_port, res_low_port, moisture_port] + fan_ports
    if None in all_ports:
        return failures, report
    if len(set(all_ports)) != len(all_ports):
        return failures + [f"{pin_prefix}: pump, fan, moisture and reservoir_low must be distinct pins on {fqbn}"], report

    sketch_rel = c.get("sketch")
    if not isinstance(sketch_rel, str) or not sketch_rel.strip():
        return failures + ["controller.sketch: missing sketch path"], report
    sketch = design_dir / sketch_rel
    if not sketch.resolve().is_relative_to(design_dir.resolve()) or not sketch.is_file():
        return failures + [f"controller.sketch: {sketch_rel!r} not found in design/"], report

    outputs_map = {"pump": pump_port} | {f"fan{i}": port for i, port in enumerate(fan_ports)}

    def one(sc: dict):
        plant = GreenhouseBench(hw, sc, shared_fan_pin)
        spec = {
            "sketch": str(sketch),
            "fqbn": fqbn,
            "seconds": sc["seconds"],
            "pins": {},
            "plant": {
                "dt_s": DT,
                "model": plant,
                "analog_full_scale_v": full_v,
                "outputs": outputs_map,
                "analog": {"moisture": moisture_name},
                "digital": {"reservoir_low": res_low_port},
            },
        }
        return sc, plant, firmware_sim.simulate(spec, design_dir)

    report["program"] = {}
    with ThreadPoolExecutor(max_workers=len(SCENARIOS)) as pool:
        results = list(pool.map(one, SCENARIOS))

    summer_air_ms = None
    worst_mean_w, worst_name = None, ""
    for sc, plant, sim in results:
        if not sim.get("ok") or not plant.log:
            failures.append(f"program, {sc['name']}: did not run: {'; '.join(sim.get('problems', []))[:400]}")
            continue
        fails, rep2 = judge(sc, plant)
        failures += [f"program, {sc['name']}: {f}" for f in fails]
        report["program"][sc["name"]] = ("pass" if not fails else "FAIL") + f" {rep2}"
        if sc["name"] == SCENARIOS[0]["name"]:
            summer_air_ms = rep2["bench_air_ms"]
        if worst_mean_w is None or rep2["mean_w"] > worst_mean_w:
            worst_mean_w, worst_name = rep2["mean_w"], sc["name"]

    # Check 6-hour summer reservoir endurance using the simulated bench air speed (or minimum 0.20 m/s)
    v_design = max(BENCH_AIR_MIN_MS, summer_air_ms if summer_air_ms is not None else BENCH_AIR_MIN_MS)
    e_design = evap_rate_gs(SUMMER_DESIGN_C, SUMMER_DESIGN_RH, v_design, 60.0)
    need_6h_ml = e_design * (RUNTIME_HOURS * 3600.0) / mist_capture(v_design)
    report["physics"]["reservoir_6h_need_ml"] = round(need_6h_ml, 1)
    if hw["reservoir_ml"] < need_6h_ml:
        failures.append(f"function.reservoir.capacity_ml: {hw['reservoir_ml']:g} mL is too small for "
                        f"{RUNTIME_HOURS:g} h at {SUMMER_DESIGN_C:g} C / {SUMMER_DESIGN_RH:g}% RH "
                        f"({v_design:.2f} m/s airflow needs {need_6h_ml:.0f} mL)")

    # (HS, after Codex's review) the battery runtime rests on this figure, so it must cover the hungriest scenario
    if declared_w is not None and worst_mean_w is not None and declared_w < worst_mean_w - 0.5:
        failures.append(f"power_budget.sustained_load_w: {declared_w:g} W understates the {worst_mean_w:g} W "
                        f"average draw simulated in the {worst_name} scenario")

    return failures, report
