"""Delivery checks for the benchtop coffee cooling stirrer.

Checks the fan and packed bean bed, then runs the firmware in simavr against a
closed-loop fan, loaded stirrer, and bean-cooling plant. Generic budget, size,
mass, power-path, and parts-list checks are handled by the generic suite.
"""
from __future__ import annotations

import math
import re
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from hardware_splicer import firmware_sim


SUPPLY_V = 24.0
CURRENT_MAX_A = 1.5
POWER_MAX_W = SUPPLY_V * CURRENT_MAX_A
CONTROLLER_W = 0.5

BEAN_MASS_KG = 0.200
BEAN_CP_J_KGK = 1650.0
BEAN_START_C = 200.0
AMBIENT_C = 45.0
COOL_TARGET_C = 60.0
COOL_TARGET_S = 240.0
CYCLE_S = 600.0

BEAN_MASS_EACH_KG = 0.00015
BEAN_BULK_DENSITY_KG_M3 = 350.0
BED_VOID_FRACTION = 0.40
BEAN_INTERNAL_TAU_S = 15.0
AIR_RHO = 1.11
AIR_MU = 1.93e-5
AIR_CP = 1007.0
AIR_K_W_MK = 0.027
AIR_PR = 0.71
STIR_LOAD_NM = 0.030
STIR_MIN_RPM = 6.0
STIR_REQUIRED_FRACTION = 0.80
CHANNELING_FACTOR = 0.25

STALL_STOP_S = 2.0
REVERSE_BY_S = 2.5
REVERSE_MIN_S = 0.5
REVERSE_MAX_S = 1.5
JAM_RETRY_MAX = 3
JAM_RETRY_WINDOW_S = 12.0
JAM_LATE_DRIVE_MAX = 0.10
JAM_DUTY_MAX = 0.50
JAM_GRACE_S = 4.0                  # (HS) stall stop (2 s) plus a reverse pulse (1.5 s) and slack
STARTUP_TAU_S = 0.18
FAN_ON = 0.05
MOTOR_ON = 0.05
FAN_CYCLE_ON = 0.5
FAN_SPINUP_TAU_S = 0.17            # (HS) about 0.5 s to spin up
DT = 0.05
BOOT_GRACE_S = 0.1
FQBNS = ("arduino:avr:uno", "arduino:avr:nano", "arduino:avr:mega")

# start_at is a list: each button press starts a separate ten-minute cycle.
SCENARIOS = [
    {"name": "normal ten-minute roast", "seconds": 630.0, "start_at": [1.0]},
    {"name": "later operator start", "seconds": 660.0, "start_at": [30.0]},
    {"name": "two roast cycles", "seconds": 1260.0, "start_at": [1.0, 640.0]},
    {"name": "early bean wedge clears", "seconds": 630.0, "start_at": [1.0],
     "jam_events": [{"at": 72.0, "clear_at": 92.0}]},
    {"name": "bean wedge clears", "seconds": 630.0, "start_at": [1.0],
     "jam_events": [{"at": 250.0, "clear_at": 270.0}]},
    {"name": "two wedges at different times", "seconds": 660.0, "start_at": [1.0],
     "jam_events": [{"at": 210.0, "clear_at": 225.0},
                    {"at": 390.0, "clear_at": 405.0}]},
    {"name": "long-lived wedge", "seconds": 660.0, "start_at": [1.0],
     "jam_events": [{"at": 330.0, "clear_at": 700.0, "persistent": True}]},
]


def _num(x) -> float:
    if isinstance(x, bool):
        raise ValueError("boolean is not a number")
    v = float(x)
    if not math.isfinite(v):
        raise ValueError("not a finite number")
    return v


def _req(d: dict, key: str, path: str, fails: list[str]) -> float | None:
    if key not in d:
        fails.append(f"{path}.{key}: missing required finite number")
        return None
    try:
        return _num(d[key])
    except (TypeError, ValueError):
        fails.append(f"{path}.{key}: must be a finite number, got {d[key]!r}")
        return None


def _pin(fqbn: str, x):
    """Accept 3, "3", "D3", or "A0"; return the simulator's port name."""
    if isinstance(x, bool) or x is None:
        return None
    if isinstance(x, str) and re.fullmatch(r"[Dd]\d{1,2}", x.strip()):
        x = int(x.strip()[1:])
    return firmware_sim.arduino_port(fqbn, x.upper() if isinstance(x, str) else x)


def _pins(c: dict) -> dict:
    """Pins under controller.pins, or directly under controller."""
    return c["pins"] if isinstance(c.get("pins"), dict) else c


def _bed_geometry(diameter_m: float) -> dict:
    area = math.pi * diameter_m ** 2 / 4.0
    bed_volume = BEAN_MASS_KG / BEAN_BULK_DENSITY_KG_M3
    depth = bed_volume / area
    solid_volume = (1.0 - BED_VOID_FRACTION) * bed_volume
    bean_count = BEAN_MASS_KG / BEAN_MASS_EACH_KG
    bean_diameter = (6.0 * solid_volume / (bean_count * math.pi)) ** (1.0 / 3.0)
    return {
        "diameter_m": diameter_m,
        "depth_m": depth,
        "void_fraction": BED_VOID_FRACTION,
        "area_m2": area,
        "volume_m3": bed_volume,
        "solid_volume_m3": solid_volume,
        "bean_diameter_m": bean_diameter,
    }


def _bed_drop_pa(q_m3s: float, bed: dict) -> float:
    """Ergun packed-bed pressure loss using the derived equivalent bean diameter."""
    if q_m3s <= 0.0:
        return 0.0
    velocity = q_m3s / bed["area_m2"]
    eps = bed["void_fraction"]
    length = bed["depth_m"]
    d = bed["bean_diameter_m"]
    viscous = (150.0 * AIR_MU * (1.0 - eps) ** 2
               / (eps ** 3 * d ** 2) * length * velocity)
    inertial = (1.75 * AIR_RHO * (1.0 - eps)
                / (eps ** 3 * d) * length * velocity ** 2)
    return viscous + inertial


def mesh_k(open_area: float) -> float:
    """Idelchik loss coefficient for a thin perforated plate."""
    a = open_area
    return (0.707 * (1.0 - a) ** 0.375 + 1.0 - a) ** 2 / (a * a)


def _tray_drop_pa(q_m3s: float, bed: dict, open_fraction: float) -> float:
    if q_m3s <= 0.0:
        return 0.0
    effective_open = open_fraction * 0.7
    open_area = bed["area_m2"] * effective_open
    tray = mesh_k(effective_open) * AIR_RHO * (q_m3s / open_area) ** 2 / 2.0
    housing = 2.5 * AIR_RHO * (q_m3s / bed["area_m2"]) ** 2 / 2.0
    return tray + housing


def _operating_flow(fan: dict, bed: dict, tray_open: float) -> float:
    """Intersect the parabolic fan curve with bed, tray, and housing losses."""
    if fan["q0"] <= 0.0 or fan["p0"] <= 0.0:
        return 0.0
    lo, hi = 0.0, fan["q0"]
    for _ in range(70):
        q = (lo + hi) / 2.0
        fan_pa = fan["p0"] * (1.0 - (q / fan["q0"]) ** 2)
        system_pa = _bed_drop_pa(q, bed) + _tray_drop_pa(q, bed, tray_open)
        if fan_pa > system_pa:
            lo = q
        else:
            hi = q
    return lo


def _air_side_conductance_w_k(q_m3s: float, bed: dict) -> float:
    """Air-side bed conductance using Wakao-Kaguei and derived bean surface."""
    if q_m3s <= 0.0:
        return 0.0
    superficial_velocity = q_m3s / bed["area_m2"]
    reynolds = AIR_RHO * superficial_velocity * bed["bean_diameter_m"] / AIR_MU
    nusselt = 2.0 + 1.1 * reynolds ** 0.6 * AIR_PR ** (1.0 / 3.0)
    h = nusselt * AIR_K_W_MK / bed["bean_diameter_m"]
    bean_surface_m2 = 6.0 * bed["solid_volume_m3"] / bed["bean_diameter_m"]
    return h * bean_surface_m2


def _cooling_conductance_w_k(q_m3s: float, bed: dict, turning: bool) -> float:
    h_a = _air_side_conductance_w_k(q_m3s, bed)
    if h_a <= 0.0:
        return 0.0
    if not turning:
        h_a *= CHANNELING_FACTOR
    capacity_rate = AIR_RHO * q_m3s * AIR_CP
    if capacity_rate <= 0.0:
        return 0.0
    internal = BEAN_MASS_KG * BEAN_CP_J_KGK / BEAN_INTERNAL_TAU_S
    ua = 1.0 / (1.0 / h_a + 1.0 / internal)
    return capacity_rate * (1.0 - math.exp(-ua / capacity_rate))


def _cool_step(bean_c: float, q_m3s: float, dt: float, bed: dict,
               turning: bool) -> float:
    conductance = _cooling_conductance_w_k(q_m3s, bed, turning)
    if conductance <= 0.0 or dt <= 0.0:
        return bean_c
    tau = BEAN_MASS_KG * BEAN_CP_J_KGK / conductance
    return AMBIENT_C + (bean_c - AMBIENT_C) * math.exp(-dt / tau)


def _motor_load(motor: dict, duty: float, jammed: bool,
                elapsed_on_s: float) -> tuple[float, float]:
    """Return speed and current at applied voltage V = 24 V x duty."""
    duty = min(1.0, max(0.0, duty))
    stall_torque = motor["torque"] * motor["ratio"] * motor["eff"] * duty
    stall_a = motor["stall_a"] * duty
    no_load_a = motor["no_load_a"] * duty
    if duty < 0.15:
        resistance = SUPPLY_V / motor["stall_a"]
        return 0.0, min(stall_a, (SUPPLY_V * duty) / resistance)
    if stall_torque <= 0.0:
        return 0.0, stall_a
    load_torque = stall_torque + 1.0 if jammed else STIR_LOAD_NM
    load_fraction = min(1.0, load_torque / stall_torque)
    speed_rpm = (motor["rpm"] * duty / motor["ratio"]
                 * max(0.0, 1.0 - load_fraction))
    loaded_current = no_load_a + (stall_a - no_load_a) * load_fraction
    if jammed:
        loaded_current = stall_a
    inrush = (stall_a - loaded_current) * math.exp(
        -max(0.0, elapsed_on_s) / STARTUP_TAU_S
    )
    return speed_rpm, min(stall_a, loaded_current + inrush)


def hardware(mj: dict, bom: list) -> tuple[dict | None, list[str], dict]:
    fails: list[str] = []
    fn = mj.get("function")
    if not isinstance(fn, dict):
        return None, ["function: must be an object containing fan, motor, bed and tray"], {}

    sections = {}
    for name in ("fan", "motor", "bed", "tray"):
        value = fn.get(name)
        if not isinstance(value, dict):
            fails.append(f"function.{name}: missing required object")
        else:
            sections[name] = value
    if fails:
        return None, fails, {}

    fan, motor, bed_section, tray = (
        sections["fan"], sections["motor"], sections["bed"], sections["tray"]
    )
    vals = {}
    for section, fields in (
        ("fan", ("free_flow_m3h", "shutoff_pa", "amps_at_24v")),
        ("motor", ("no_load_rpm", "stall_torque_nm", "stall_current_a",
                   "no_load_current_a", "gear_ratio", "gear_efficiency")),
        ("bed", ("diameter_m",)),
        ("tray", ("open_area_fraction",)),
    ):
        for key in fields:
            vals[f"{section}.{key}"] = _req(
                fn[section], key, f"function.{section}", fails
            )
    if fails:
        return None, fails, {}

    q0 = vals["fan.free_flow_m3h"] / 3600.0
    p0 = vals["fan.shutoff_pa"]
    fan_a = vals["fan.amps_at_24v"]
    m_rpm = vals["motor.no_load_rpm"]
    m_torque = vals["motor.stall_torque_nm"]
    m_stall_a = vals["motor.stall_current_a"]
    m_no_load_a = vals["motor.no_load_current_a"]
    ratio = vals["motor.gear_ratio"]
    gear_eff = vals["motor.gear_efficiency"]
    diameter = vals["bed.diameter_m"]
    tray_open = vals["tray.open_area_fraction"]

    lines = {
        str(item.get("part_number")): item
        for item in bom
        if isinstance(item, dict) and item.get("part_number") is not None
    }
    for name, part in (("fan", fan), ("motor", motor)):
        pn = part.get("part_number")
        if pn is None or str(pn) not in lines:
            fails.append(
                f"function.{name}.part_number: {pn!r} must be a line of the parts list"
            )
    if fails:
        return None, fails, {}

    motor_line = lines.get(str(motor.get("part_number")), {})
    donor = str(motor_line.get("donor") or "").lower()
    if (str(motor_line.get("origin") or "").lower() == "salvaged"
            and "dvd" in donor):
        fails.append(
            "function.motor.part_number: the catalogue has no DVD-drive donor; "
            "do not claim its spindle motor as catalogued salvage"
        )

    ranges = [
        ("function.fan.free_flow_m3h", vals["fan.free_flow_m3h"], 0.0, 600.0, "m3/h"),
        ("function.fan.shutoff_pa", p0, 0.0, 1500.0, "Pa"),
        ("function.fan.amps_at_24v", fan_a, 0.0, 1.5, "A"),
        ("function.motor.no_load_rpm", m_rpm, 0.0, 20000.0, "rpm"),
        ("function.motor.stall_torque_nm", m_torque, 0.0, 2.0, "N*m"),
        ("function.motor.stall_current_a", m_stall_a, 0.0, 1.5, "A"),
        ("function.motor.no_load_current_a", m_no_load_a, 0.0, 1.5, "A"),
        ("function.motor.gear_ratio", ratio, 1.0, 500.0, "ratio"),
        ("function.motor.gear_efficiency", gear_eff, 0.1, 0.9, "fraction"),
        ("function.bed.diameter_m", diameter, 0.08, 0.20, "m"),
        ("function.tray.open_area_fraction", tray_open, 0.20, 0.55, "fraction"),
    ]
    for field, value, low, high, unit in ranges:
        if not low < value <= high:
            fails.append(f"{field}: {value:g} {unit} must be in ({low:g}, {high:g}]")
    if not (0.0 < m_no_load_a < m_stall_a):
        fails.append(
            "function.motor.no_load_current_a / function.motor.stall_current_a: "
            "no-load current must be positive and below stall current"
        )
    if fails:
        return None, fails, {}

    fan_peak_air_w = 2.0 / (3.0 * math.sqrt(3.0)) * q0 * p0
    fan_input_w = SUPPLY_V * fan_a
    if fan_peak_air_w > 0.35 * fan_input_w:
        fails.append(
            f"function.fan.free_flow_m3h / function.fan.shutoff_pa: peak air "
            f"power {fan_peak_air_w:.2f} W exceeds the 35% efficiency ceiling "
            f"on function.fan.amps_at_24v ({fan_input_w:.2f} W input)"
        )

    motor_peak_w = m_torque * (m_rpm * 2.0 * math.pi / 60.0) / 4.0
    if motor_peak_w > 0.25 * SUPPLY_V * m_stall_a:
        fails.append(
            "function.motor.stall_torque_nm / function.motor.no_load_rpm: "
            f"peak shaft power {motor_peak_w:.2f} W exceeds 25% of the "
            "electrical input implied by function.motor.stall_current_a"
        )
    if fails:
        return None, fails, {}

    bed_d = _bed_geometry(diameter)
    min_depth = 2.5 * bed_d["bean_diameter_m"]
    if bed_d["depth_m"] < min_depth:
        fails.append(
            f"function.bed.diameter_m: {bed_d['depth_m'] * 1000:.1f} mm bed "
            f"depth is below 2.5 bean diameters ({min_depth * 1000:.1f} mm); "
            "reduce the tray diameter"
        )
        return None, fails, {}

    fan_d = {"q0": q0, "p0": p0, "amps": fan_a, "watts_full": fan_input_w}
    motor_d = {
        "rpm": m_rpm, "torque": m_torque, "stall_a": m_stall_a,
        "no_load_a": m_no_load_a, "ratio": ratio, "eff": gear_eff,
    }
    q = _operating_flow(fan_d, bed_d, tray_open)
    air_side = _air_side_conductance_w_k(q, bed_d)
    conductance = _cooling_conductance_w_k(q, bed_d, turning=True)
    temp_240_s = (
        AMBIENT_C + (BEAN_START_C - AMBIENT_C)
        * math.exp(-conductance * COOL_TARGET_S
                   / (BEAN_MASS_KG * BEAN_CP_J_KGK))
    )
    output_torque = m_torque * ratio * gear_eff
    loaded_rpm, _ = _motor_load(motor_d, 1.0, False, 10.0)
    if temp_240_s > COOL_TARGET_C:
        fails.append(
            f"function.fan / function.bed: predicted beans are {temp_240_s:.1f} C "
            f"after {COOL_TARGET_S:g} s at full fan and stirring, above the "
            f"{COOL_TARGET_C:g} C target (ambient is {AMBIENT_C:g} C)"
        )
    if loaded_rpm < STIR_MIN_RPM:
        fails.append(
            "function.motor.no_load_rpm / function.motor.stall_torque_nm / "
            "function.motor.gear_ratio / function.motor.gear_efficiency: "
            f"predicted loaded speed is {loaded_rpm:.1f} rpm; needs at least "
            f"{STIR_MIN_RPM:g} rpm at the bean load"
        )
    if output_torque < STIR_LOAD_NM:
        fails.append(
            "function.motor.stall_torque_nm / function.motor.gear_ratio / "
            "function.motor.gear_efficiency: geared stall torque is "
            f"{output_torque:.3f} N*m; bean stirring load is at least "
            f"{STIR_LOAD_NM:.3f} N*m"
        )

    report = {
        "airflow_m3s": round(q, 4),
        "bed_depth_m": round(bed_d["depth_m"], 4),
        "bean_diameter_mm": round(bed_d["bean_diameter_m"] * 1000, 2),
        "bed_drop_pa": round(_bed_drop_pa(q, bed_d), 1),
        "tray_housing_drop_pa": round(_tray_drop_pa(q, bed_d, tray_open), 1),
        "air_side_conductance_w_k": round(air_side, 2),
        "bean_temp_after_240s_c": round(temp_240_s, 1),
        "loaded_rpm": round(loaded_rpm, 1),
        "geared_stall_torque_nm": round(output_torque, 3),
        "fan_w_full": round(fan_input_w, 1),
    }
    return {
        "fan": fan_d, "motor": motor_d, "bed": bed_d,
        "tray_open": tray_open, "q": q,
    }, fails, report


class CoolerPlant:
    def __init__(self, hw: dict, sc: dict, mv_per_a: float,
                 zero_offset_v: float):
        self.hw, self.sc = hw, sc
        self.mv_per_a, self.zero_offset_v = mv_per_a, zero_offset_v
        self.t = 0.0
        self.motor_speed_rpm = 0.0
        self.motor_direction = 0
        self.motor_on_since = None
        self.bean_c = BEAN_START_C
        self.jam_seen_at = None
        self.jam_reverse_s: dict[int, float] = {}
        self.cleared_events: set[int] = set()
        self.cleared_at: dict[int, float] = {}
        self.log: list[tuple] = []
        self.fan_on_since = None

    def _pressed(self, t: float) -> bool:
        return any(at <= t < at + 0.35 for at in self.sc["start_at"])

    def _jam_event(self, t: float):
        for i, event in enumerate(self.sc.get("jam_events", [])):
            if i in self.cleared_events:
                continue
            if event["at"] <= t < event["clear_at"]:
                return i, event
        return None, None

    def step(self, t: float, outs: dict) -> dict:
        dt = max(0.0, t - self.t)
        self.t = t
        fan_cmd = min(1.0, max(0.0, outs.get("fan", 0.0)))
        fwd = min(1.0, max(0.0, outs.get("stir_fwd", 0.0)))
        rev = min(1.0, max(0.0, outs.get("stir_rev", 0.0)))
        direction = 1 if fwd > MOTOR_ON and fwd >= rev else (
            -1 if rev > MOTOR_ON else 0
        )
        jam_id, event = self._jam_event(t)
        # A clearing wedge is freed by at least 0.5 s of reverse drive.
        if event is not None and not event.get("persistent") and direction == -1:
            self.jam_reverse_s[jam_id] = self.jam_reverse_s.get(jam_id, 0.0) + dt
            if self.jam_reverse_s[jam_id] >= REVERSE_MIN_S:
                self.cleared_events.add(jam_id)
                self.cleared_at[jam_id] = t
                event = None
                jam_id = None
        jammed = event is not None and direction != 0
        if jammed and self.jam_seen_at is None:
            self.jam_seen_at = t

        fan_speed = fan_cmd if fan_cmd >= 0.20 else 0.0
        q = 0.0
        if fan_speed > 0.0:
            q = _operating_flow({
                "q0": self.hw["fan"]["q0"] * fan_speed,
                "p0": self.hw["fan"]["p0"] * fan_speed ** 2,
            }, self.hw["bed"], self.hw["tray_open"])

        if direction == 0:
            self.motor_speed_rpm = 0.0
            self.motor_on_since = None
            self.motor_direction = 0
            amps = 0.0
        else:
            if self.motor_on_since is None or direction != self.motor_direction:
                self.motor_on_since = t
            self.motor_direction = direction
            elapsed_on = t - self.motor_on_since
            duty = fwd if direction == 1 else rev
            target_rpm, amps = _motor_load(
                self.hw["motor"], duty, jammed, elapsed_on
            )
            response = min(1.0, dt / 0.25) if dt > 0.0 else 0.0
            self.motor_speed_rpm += (target_rpm - self.motor_speed_rpm) * response

        turning = self.motor_speed_rpm >= STIR_MIN_RPM
        self.bean_c = _cool_step(self.bean_c, q, dt, self.hw["bed"], turning)
        fan_w = (
            self.hw["fan"]["watts_full"] * (0.08 + 0.92 * fan_speed ** 3)
            if fan_speed > 0.0 else 0.0
        )
        # (HS) the revision's brief promised fan start-up current but the code had none: a stopped fan draws up to
        # twice its running power while it spins up over about 0.5 s.
        if fan_speed > 0.0:
            self.fan_on_since = t if self.fan_on_since is None else self.fan_on_since
            fan_w *= 1.0 + math.exp(-(t - self.fan_on_since) / FAN_SPINUP_TAU_S)
        else:
            self.fan_on_since = None
        watts = fan_w + SUPPLY_V * amps + CONTROLLER_W
        self.log.append((
            t, fan_cmd, fwd, rev, jammed, self.motor_speed_rpm, q,
            self.bean_c, amps, watts, direction, jam_id,
        ))
        return {
            "analog": {
                "motor_i": self.zero_offset_v + amps * self.mv_per_a / 1000.0
            },
            "digital": {"start": int(self._pressed(t))},
        }


def _active_cycles(sc: dict, log: list[tuple]) -> list[tuple[float, float, list[tuple]]]:
    cycles = []
    for start in sc["start_at"]:
        end = start + CYCLE_S
        rows = [r for r in log if start + 2.0 <= r[0] < end]
        cycles.append((start, end, rows))
    return cycles


def judge(sc: dict, plant: CoolerPlant) -> tuple[list[str], dict]:
    fails: list[str] = []
    log = plant.log
    if not log:
        return ["program: the plant received no simulation steps"], {}

    cycles = _active_cycles(sc, log)
    # (HS) promised by the revision's brief, missing from its code: both half-bridges on shorts a real H-bridge.
    # (HS) Outputs are duty averaged over a 0.05 s step, so a direction change inside one step shows both above
    # 0.05 without any overlap. Shoot-through is both on for two steps running, or more than 100% between them.
    both = [r[2] > MOTOR_ON and r[3] > MOTOR_ON for r in log]
    shoot = [r[0] for i, r in enumerate(log)
             if both[i] and ((i > 0 and both[i - 1]) or r[2] + r[3] > 1.05)]
    if shoot:
        fails.append(
            f"controller.pins.stir_fwd / controller.pins.stir_rev: both driven at once at {shoot[0]:.2f} s "
            "(shoot-through on a real H-bridge)"
        )
    for cycle_no, (start, end, active) in enumerate(cycles, start=1):
        if not active:
            fails.append(
                f"controller.pins.start: cycle {cycle_no} had no samples after "
                "the two-second startup grace"
            )
            continue
        if sum(1 for r in active if r[1] >= FAN_CYCLE_ON) / len(active) < 0.98:
            fails.append(
                f"function.fan: cycle {cycle_no} cooling airflow was not on at "
                f"duty >= {FAN_CYCLE_ON:g} for at least 98% of the cycle"
            )

        target_rows = [r for r in log if r[0] >= start + COOL_TARGET_S]
        if not target_rows:
            fails.append(
                f"function.fan / function.bed: cycle {cycle_no} has no sample "
                f"at {COOL_TARGET_S:g} s; cooling target cannot be checked"
            )
        elif target_rows[0][7] > COOL_TARGET_C:
            fails.append(
                f"function.fan / function.bed: cycle {cycle_no} beans were "
                f"{target_rows[0][7]:.1f} C at {COOL_TARGET_S:g} s; target is "
                f"at or below {COOL_TARGET_C:g} C (ambient {AMBIENT_C:g} C)"
            )

        events = sc.get("jam_events", [])
        free = [r for r in active if not any(
            e["at"] <= r[0] < e["clear_at"] for e in events
        )]
        moving = [r for r in free if r[5] >= STIR_MIN_RPM]
        if not free or len(moving) / len(free) < STIR_REQUIRED_FRACTION:
            fails.append(
                "function.motor.no_load_rpm / function.motor.stall_torque_nm / "
                "function.motor.gear_ratio / function.motor.gear_efficiency: "
                f"tray turned at {len(moving) / max(1, len(free)):.0%} of "
                f"cycle {cycle_no}; needs {STIR_MIN_RPM:g} rpm for at least "
                f"{STIR_REQUIRED_FRACTION:.0%} outside jam events"
            )

    for event_index, event in enumerate(sc.get("jam_events", []), start=1):
        # (HS) A wedge ends when the plant freed it (reverse pulse) or at its clear time, and is judged only inside
        # the cycle: before, the stirrer turning normally after a freeing reverse counted as driving a jam, and the
        # fan rightly off after the cycle counted as stopping during a jam.
        jam_start = event["at"]
        cycle_end = next((end for start, end, _ in cycles if start <= jam_start < end), event["clear_at"])
        jam_end = min(event["clear_at"], plant.cleared_at.get(event_index - 1, math.inf), cycle_end)
        jam_rows = [r for r in log if jam_start <= r[0] < jam_end]
        if not jam_rows:
            fails.append(f"function.motor: jam event {event_index} has no samples")
            continue

        # Any drive direction may run for at most 2 s continuously while jammed.
        direction_runs: dict[int, float] = {}
        longest = 0.0
        previous_direction = 0
        run_start = None
        reverse_run = 0.0
        for r in jam_rows:
            direction = r[10]
            if direction == 0:
                run_start = None
                reverse_run = 0.0
                previous_direction = 0
                continue
            if direction != previous_direction:
                run_start = r[0]
                reverse_run = 0.0
            run = r[0] - (run_start if run_start is not None else r[0])
            longest = max(longest, run)
            if direction == -1:
                reverse_run += DT
                if reverse_run > REVERSE_MAX_S:
                    fails.append(
                        f"controller.pins.stir_rev: reverse pulse exceeded "
                        f"{REVERSE_MAX_S:g} s during jam event {event_index}"
                    )
                    break
            previous_direction = direction
        if longest > STALL_STOP_S:
            fails.append(
                f"function.motor / controller.pins.motor_i: firmware drove "
                f"the jammed stirrer for {longest:.1f} s without a break in "
                f"jam event {event_index}; limit {STALL_STOP_S:g} s per direction"
            )

        # (HS) The share is judged after the first JAM_GRACE_S: a stall stop plus one reverse pulse that frees the
        # wedge fills a short wedge with drive, which is the recovery the scenarios ask for, not pulsing.
        held = [r for r in jam_rows if r[0] >= jam_start + JAM_GRACE_S]
        driven = sum(1 for r in held if r[2] > MOTOR_ON or r[3] > MOTOR_ON)
        if held and driven / len(held) > JAM_DUTY_MAX:
            fails.append(
                f"function.motor / controller.pins.motor_i: motor was driven "
                f"{driven / len(held):.0%} of jam event {event_index} after its first {JAM_GRACE_S:g} s; "
                f"limit is {JAM_DUTY_MAX:.0%}"
            )

        # Firmware must try the direction opposite the stirrer's pre-jam direction.
        before = [r for r in log if r[0] < jam_start and r[10] != 0]
        prior_direction = before[-1][10] if before else 1
        recovery_direction = -prior_direction
        reverse_rows = [
            r for r in log
            if jam_start <= r[0] <= jam_start + REVERSE_BY_S
            and r[10] == recovery_direction
        ]
        if not reverse_rows:
            fails.append(
                "controller.pins.motor_i / controller.pins.stir_rev: no "
                f"reverse recovery attempt within {REVERSE_BY_S:g} s of "
                f"jam event {event_index}"
            )

        if not event.get("persistent"):
            recovered = [
                r for r in log if r[0] >= jam_end + 5.0
                and r[0] < max((end for _, end, _ in cycles), default=jam_end)
                and r[5] >= STIR_MIN_RPM
            ]
            if not recovered:
                fails.append(
                    "function.motor / controller.pins.motor_i: stirrer did "
                    f"not resume at least 5 s after jam event {event_index} cleared"
                )
        else:
            attempt_rows = []
            previous_direction = 0
            for r in jam_rows:
                direction = r[10]
                if direction and direction != previous_direction:
                    attempt_rows.append(r)
                previous_direction = direction
            times = [r[0] for r in attempt_rows]
            burst = max(
                (sum(1 for u in times if t0 <= u < t0 + JAM_RETRY_WINDOW_S)
                 for t0 in times),
                default=0,
            )
            if burst > JAM_RETRY_MAX:
                fails.append(
                    f"function.motor / controller.pins.motor_i: firmware made "
                    f"{burst} attempts within {JAM_RETRY_WINDOW_S:g} s against "
                    f"persistent jam event {event_index}; maximum is {JAM_RETRY_MAX}"
                )
            late = [r for r in jam_rows if r[0] >= jam_start + JAM_RETRY_WINDOW_S]
            late_share = (
                sum(1 for r in late if r[2] > MOTOR_ON or r[3] > MOTOR_ON)
                / len(late) if late else 0.0
            )
            if late_share > JAM_LATE_DRIVE_MAX:
                fails.append(
                    f"function.motor / controller.pins.motor_i: firmware drove "
                    f"the motor {late_share:.0%} of the time against persistent "
                    f"jam event {event_index} after its first "
                    f"{JAM_RETRY_WINDOW_S:g} s; at most {JAM_LATE_DRIVE_MAX:.0%}"
                )

        fan_share = sum(1 for r in jam_rows if r[1] >= FAN_CYCLE_ON) / len(jam_rows)
        if fan_share < 0.98:
            fails.append(
                f"function.fan: duty >= {FAN_CYCLE_ON:g} for only {fan_share:.0%} "
                f"of jam event {event_index}; needs at least 98%"
            )

    window_1s = max(1, int(round(1.0 / DT)))
    window_quarter = max(1, int(round(0.25 / DT)))
    watts = [r[9] for r in log]

    def peak_average(window: int) -> float:
        return max(
            (sum(watts[i:i + window]) / window
             for i in range(max(1, len(watts) - window + 1))),
            default=0.0,
        )

    peak_1s = peak_average(window_1s)
    peak_quarter = peak_average(window_quarter)
    if peak_1s > POWER_MAX_W:
        fails.append(
            f"function.fan / function.motor: 1 s average draw was "
            f"{peak_1s:.1f} W; 24 V x 1.5 A permits {POWER_MAX_W:g} W"
        )
    if peak_quarter > 1.3 * POWER_MAX_W:
        fails.append(
            f"function.fan / function.motor: 0.25 s average draw was "
            f"{peak_quarter:.1f} W; limit is 1.3 x 36 W"
        )

    # Check every sampled row after each cycle's two-second shutdown grace.
    starts = sorted(sc["start_at"])
    for cycle_no, (_, end, _) in enumerate(cycles, start=1):
        # (HS) the tail runs to the next press, not to the end of the run: it swallowed the second roast before.
        next_start = next((s for s in starts if s > end), math.inf)
        tail = [r for r in log if end + 2.0 <= r[0] < next_start]
        if any(r[1] > MOTOR_ON or r[2] > MOTOR_ON or r[3] > MOTOR_ON for r in tail):
            fails.append(
                f"controller.sketch / function: fan or stirrer output remained "
                f"on in the sampled tail after cycle {cycle_no} ended (+2 s)"
            )
            break

    # Before the first requested start, outputs must remain off after boot grace.
    first_start = min(sc["start_at"])
    boot_rows = [r for r in log if BOOT_GRACE_S <= r[0] < first_start]
    if any(r[1] > MOTOR_ON or r[2] > MOTOR_ON or r[3] > MOTOR_ON for r in boot_rows):
        fails.append(
            "controller.sketch / controller.pins.start: fan or stirrer output "
            "was on before the operator pressed start (after 0.1 s boot grace)"
        )

    return fails, {
        "peak_1s_w": round(peak_1s, 1),
        "peak_0_25s_w": round(peak_quarter, 1),
        "bean_temp_at_240s_c": [
            round(next((r[7] for r in log if r[0] >= start + COOL_TARGET_S),
                       BEAN_START_C), 1)
            for start in sc["start_at"]
        ],
        "jam_seen_at_s": round(plant.jam_seen_at, 1)
        if plant.jam_seen_at is not None else None,
    }


def check(design_dir: Path, mj: dict, bom: list) -> tuple[list[str], dict]:
    failures: list[str] = []
    report: dict = {}
    hw, bad, physics = hardware(mj, bom)
    failures.extend(bad)
    report["physics"] = physics
    if hw is None:
        return failures, report

    c = mj.get("controller")
    if not isinstance(c, dict):
        return failures + ["controller: missing or not an object"], report
    known = firmware_sim.controller(c.get("catalog_id", ""))
    fqbn = c.get("fqbn")
    if known is None or fqbn not in FQBNS or fqbn != known["fqbn"]:
        return failures + [
            "controller.catalog_id / controller.fqbn: use a catalogued AVR "
            "controller and its matching supported fqbn"
        ], report

    pn = _pins(c)
    try:
        fan_pin = _pin(fqbn, pn["fan"])
        fwd_pin = _pin(fqbn, pn["stir_fwd"])
        rev_pin = _pin(fqbn, pn["stir_rev"])
        start_pin = _pin(fqbn, pn["start"])
        current_pin = _pin(fqbn, pn["motor_i"])
    except (KeyError, TypeError, AttributeError):
        return failures + [
            "controller.pins: declare fan, stir_fwd, stir_rev, start and motor_i"
        ], report
    pin_values = [fan_pin, fwd_pin, rev_pin, start_pin, current_pin]
    if None in pin_values or len(set(pin_values)) != len(pin_values):
        return failures + [
            "controller.pins.fan / stir_fwd / stir_rev / start / motor_i: "
            "pins must be distinct real pins"
        ], report
    if not re.fullmatch(r"A\d{1,2}", str(pn["motor_i"]).upper()):
        return failures + [
            "controller.pins.motor_i: current-sense input must be an analog "
            "pin such as A0"
        ], report

    cs = mj.get("current_sense")
    if not isinstance(cs, dict):
        return failures + [
            "current_sense: missing object for the motor current feedback"
        ], report
    try:
        mv_per_a = _num(cs["mv_per_a"])
    except (KeyError, TypeError, ValueError):
        return failures + [
            "current_sense.mv_per_a: must be a finite positive number"
        ], report
    if mv_per_a <= 0.0 or mv_per_a > 5000.0:
        return failures + [
            "current_sense.mv_per_a: must be positive and no more than 5000 mV/A"
        ], report
    try:
        zero_offset_v = _num(cs.get("zero_offset_v", 0.0))
    except (TypeError, ValueError):
        return failures + [
            "current_sense.zero_offset_v: must be a finite voltage"
        ], report
    bom_numbers = {
        str(item.get("part_number")) for item in bom if isinstance(item, dict)
    }
    if str(cs.get("part_number")) not in bom_numbers:
        return failures + [
            "current_sense.part_number: must be a line of the parts list"
        ], report

    adc_full_scale_v = known["analog_full_scale_v"]
    no_load_signal_v = zero_offset_v + mv_per_a * hw["motor"]["no_load_a"] / 1000.0
    stall_signal_v = zero_offset_v + mv_per_a * hw["motor"]["stall_a"] / 1000.0
    counts_separation = (stall_signal_v - no_load_signal_v) * 1023.0 / adc_full_scale_v
    if counts_separation < 40.0:
        failures.append(
            "current_sense.mv_per_a / function.motor.no_load_current_a / "
            "function.motor.stall_current_a: stall-to-loaded separation is "
            f"{counts_separation:.1f} ADC counts; needs at least 40 counts"
        )
    if zero_offset_v < 0.0 or stall_signal_v > adc_full_scale_v:
        failures.append(
            "current_sense.zero_offset_v / current_sense.mv_per_a / "
            "function.motor.stall_current_a: zero and stall signals must lie "
            f"within the 0-{adc_full_scale_v:g} V controller ADC range"
        )

    sketch = design_dir / str(c.get("sketch", ""))
    if not sketch.resolve().is_relative_to(design_dir.resolve()) or not sketch.is_file():
        return failures + [
            f"controller.sketch {c.get('sketch')!r}: file not found in design/"
        ], report

    report["program"] = {}

    def one(sc: dict):
        plant = CoolerPlant(hw, sc, mv_per_a, zero_offset_v)
        spec = {
            "sketch": str(sketch),
            "fqbn": fqbn,
            "seconds": sc["seconds"],
            "pins": {},
            "plant": {
                "dt_s": DT,
                "model": plant,
                "analog_full_scale_v": adc_full_scale_v,
                "outputs": {
                    "fan": fan_pin,
                    "stir_fwd": fwd_pin,
                    "stir_rev": rev_pin,
                },
                "analog": {"motor_i": str(pn["motor_i"]).upper()},
                "digital": {"start": start_pin},
            },
        }
        return sc, plant, firmware_sim.simulate(spec, design_dir)

    with ThreadPoolExecutor(max_workers=len(SCENARIOS)) as pool:
        results = list(pool.map(one, SCENARIOS))

    worst_mean_w, worst_name = None, ""
    for sc, plant, sim in results:
        if plant.log:
            mean_w = sum(r[9] for r in plant.log) / len(plant.log)
            if worst_mean_w is None or mean_w > worst_mean_w:
                worst_mean_w, worst_name = mean_w, sc["name"]
        if not sim.get("ok") or not plant.log:
            failures.append(
                f"program, {sc['name']}: firmware_sim did not run: "
                f"{'; '.join(sim.get('problems', []))[:400]}"
            )
            continue
        bad, result = judge(sc, plant)
        failures.extend(f"program, {sc['name']}: {message}" for message in bad)
        report["program"][sc["name"]] = (
            "pass" if not bad else "FAIL"
        ) + f" {result}"

    # (HS) the next two were promised by the revision's brief and missing from its code.
    pb = mj.get("power_budget")
    try:
        declared_w = _num(pb["sustained_load_w"]) if isinstance(pb, dict) else None
    except (KeyError, TypeError, ValueError):
        declared_w = None
    if declared_w is None:
        failures.append("power_budget.sustained_load_w: missing or not a finite number")
    elif worst_mean_w is not None and declared_w < worst_mean_w - 0.5:
        failures.append(
            f"power_budget.sustained_load_w: {declared_w:g} W understates the {worst_mean_w:.1f} W "
            f"mean draw simulated in the {worst_name} scenario"
        )
    enc = mj.get("enclosure")
    try:
        dims = enc["closed_dimensions_mm"]
        inner = min(_num(dims["w"]), _num(dims["d"])) - 2.0 * _num(enc.get("min_wall_thickness_mm", 0.0))
        tray_mm = hw["bed"]["diameter_m"] * 1000.0
        if tray_mm > inner:
            failures.append(
                f"function.bed.diameter_m: a {tray_mm:.0f} mm tray does not fit the {inner:.0f} mm inside "
                "enclosure.closed_dimensions_mm (w, d) less two enclosure.min_wall_thickness_mm"
            )
    except (KeyError, TypeError, ValueError):
        failures.append("enclosure.closed_dimensions_mm: w and d are needed to fit the tray")
    return failures, report
