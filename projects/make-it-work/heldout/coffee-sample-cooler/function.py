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
COOL_TARGET_S = 300.0
CYCLE_S = 600.0

# Roasted coffee and air assumptions for the fixed-mass bed model.
BEAN_DIAM_M = 0.010
BEAN_MASS_EACH_KG = 0.00015
BEAN_BULK_DENSITY_KG_M3 = 350.0  # Conservative low end: 0.35 g/cm3.
BED_VOID_FRACTION = 0.40
BEAN_INTERNAL_TAU_S = 60.0        # Internal bean temperature equalization, order of a minute.
AIR_RHO = 1.11                    # kg/m3 near 45 C.
AIR_MU = 1.93e-5                  # Pa*s near 45 C.
AIR_CP = 1007.0                   # J/(kg*K).
AIR_K_W_MK = 0.027                 # W/(m*K), near 45 C.
AIR_PR = 0.71
STIR_LOAD_NM = 0.030               # Continuous bean-bed stirring load.
STIR_MIN_RPM = 6.0
STIR_REQUIRED_FRACTION = 0.80
CHANNELING_FACTOR = 0.25           # Poorly mixed bed transfers less heat when not turning.

STALL_STOP_S = 2.0
REVERSE_BY_S = 2.5
JAM_RETRY_MAX = 3
JAM_RETRY_WINDOW_S = 12.0
JAM_LATE_DRIVE_MAX = 0.10        # (HS) share of time a stuck stirrer may still be retried
STARTUP_TAU_S = 0.18
FAN_ON = 0.05
MOTOR_ON = 0.05
DT = 0.05
FQBNS = ("arduino:avr:uno", "arduino:avr:nano", "arduino:avr:mega")

# jam_at and clear_at are absolute simulation times in every scenario.
SCENARIOS = [
    {"name": "normal ten-minute roast", "seconds": 630.0, "start_at": 1.0},
    {"name": "later operator start", "seconds": 660.0, "start_at": 30.0},
    {"name": "bean wedge clears", "seconds": 630.0, "start_at": 1.0,
     "jam_events": [{"at": 250.0, "clear_at": 270.0}]},
    {"name": "two wedges at different times", "seconds": 660.0, "start_at": 1.0,
     "jam_events": [{"at": 210.0, "clear_at": 225.0},
                    {"at": 390.0, "clear_at": 405.0}]},
    {"name": "long-lived wedge", "seconds": 660.0, "start_at": 1.0,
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
    depth = BEAN_MASS_KG / (BEAN_BULK_DENSITY_KG_M3 * area)
    return {
        "diameter_m": diameter_m,
        "depth_m": depth,
        "void_fraction": BED_VOID_FRACTION,
        "area_m2": area,
    }


def _bed_drop_pa(q_m3s: float, bed: dict) -> float:
    """Ergun packed-bed pressure loss for roughly 10 mm beans."""
    if q_m3s <= 0.0:
        return 0.0
    velocity = q_m3s / bed["area_m2"]
    eps = bed["void_fraction"]
    length = bed["depth_m"]
    d = BEAN_DIAM_M
    viscous = (150.0 * AIR_MU * (1.0 - eps) ** 2
               / (eps ** 3 * d ** 2) * length * velocity)
    inertial = (1.75 * AIR_RHO * (1.0 - eps)
                / (eps ** 3 * d) * length * velocity ** 2)
    return viscous + inertial


def _tray_drop_pa(q_m3s: float, bed: dict, open_fraction: float) -> float:
    if q_m3s <= 0.0:
        return 0.0
    open_area = bed["area_m2"] * open_fraction
    # Thin sharp-edged perforated plate: K=1/Cd^2-1, Cd=0.62.
    cd = 0.62
    k = 1.0 / (cd * cd) - 1.0
    return k * AIR_RHO * (q_m3s / open_area) ** 2 / 2.0


def _operating_flow(fan: dict, bed: dict, tray_open: float) -> float:
    """Intersect the parabolic fan curve with the bed and perforated-tray losses."""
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
    """Air-side bed conductance using Wakao-Kaguei and the beans' estimated surface."""
    if q_m3s <= 0.0:
        return 0.0
    superficial_velocity = q_m3s / bed["area_m2"]
    reynolds = AIR_RHO * superficial_velocity * BEAN_DIAM_M / AIR_MU
    nusselt = 2.0 + 1.1 * reynolds ** 0.6 * AIR_PR ** (1.0 / 3.0)
    h = nusselt * AIR_K_W_MK / BEAN_DIAM_M
    bean_count = BEAN_MASS_KG / BEAN_MASS_EACH_KG
    bean_surface_m2 = bean_count * math.pi * BEAN_DIAM_M ** 2
    h_a = h * bean_surface_m2

    # Finite air capacity limits heat exchange: epsilon = 1 - exp(-NTU).
    capacity_rate = AIR_RHO * q_m3s * AIR_CP
    if capacity_rate <= 0.0:
        return 0.0
    effectiveness = 1.0 - math.exp(-h_a / capacity_rate)
    return capacity_rate * effectiveness


def _cooling_conductance_w_k(q_m3s: float, bed: dict, turning: bool) -> float:
    air_side = _air_side_conductance_w_k(q_m3s, bed)
    if air_side <= 0.0:
        return 0.0
    if not turning:
        air_side *= CHANNELING_FACTOR
    bean_capacity = BEAN_MASS_KG * BEAN_CP_J_KGK
    internal = bean_capacity / BEAN_INTERNAL_TAU_S
    # Air-side and internal bean resistances act in series.
    return 1.0 / (1.0 / air_side + 1.0 / internal)


def _cool_step(bean_c: float, q_m3s: float, dt: float, bed: dict,
               turning: bool) -> float:
    conductance = _cooling_conductance_w_k(q_m3s, bed, turning)
    if conductance <= 0.0 or dt <= 0.0:
        return bean_c
    tau = BEAN_MASS_KG * BEAN_CP_J_KGK / conductance
    return AMBIENT_C + (bean_c - AMBIENT_C) * math.exp(-dt / tau)


def _motor_load(motor: dict, jammed: bool, direction: int,
                previous_direction: int, elapsed_on_s: float) -> tuple[float, float]:
    """Return loaded motor speed in rpm and current, including startup inrush."""
    stall_torque = motor["torque"] * motor["ratio"] * motor["eff"]
    if jammed:
        load_torque = stall_torque + 1.0
    else:
        load_torque = STIR_LOAD_NM
    if stall_torque <= 0.0:
        return 0.0, motor["stall_a"]

    load_fraction = min(1.0, load_torque / stall_torque)
    speed_rpm = (motor["rpm"] / motor["ratio"]) * max(0.0, 1.0 - load_fraction)
    loaded_current = (motor["no_load_a"]
                     + (motor["stall_a"] - motor["no_load_a"]) * load_fraction)
    if jammed:
        loaded_current = motor["stall_a"]

    # Inrush follows each off-to-on start and each direction reversal.
    inrush = (motor["stall_a"] - loaded_current) * math.exp(
        -max(0.0, elapsed_on_s) / STARTUP_TAU_S
    )
    return speed_rpm, min(motor["stall_a"], loaded_current + inrush)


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
        ("function.tray.open_area_fraction", tray_open, 0.20, 0.80, "fraction"),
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

    # Peak air power for P = P0(1 - (Q/Q0)^2) is
    # 2/(3*sqrt(3))*Q0*P0 at Q=Q0/sqrt(3).
    fan_peak_air_w = 2.0 / (3.0 * math.sqrt(3.0)) * q0 * p0
    fan_input_w = SUPPLY_V * fan_a
    if fan_peak_air_w > 0.35 * fan_input_w:
        fails.append(
            f"function.fan.free_flow_m3h / function.fan.shutoff_pa: peak air "
            f"power {fan_peak_air_w:.2f} W exceeds the 35% efficiency ceiling "
            f"on function.fan.amps_at_24v ({fan_input_w:.2f} W input)"
        )

    # The linear torque-speed curve has peak shaft power Tstall*w0/4.
    motor_peak_w = m_torque * (m_rpm * 2.0 * math.pi / 60.0) / 4.0
    if motor_peak_w > 0.60 * SUPPLY_V * m_stall_a:
        fails.append(
            "function.motor.stall_torque_nm / function.motor.no_load_rpm: "
            f"peak shaft power {motor_peak_w:.2f} W exceeds 60% of the "
            "electrical input implied by function.motor.stall_current_a"
        )
    if fails:
        return None, fails, {}

    bed_d = _bed_geometry(diameter)
    fan_d = {"q0": q0, "p0": p0, "amps": fan_a, "watts_full": fan_input_w}
    motor_d = {
        "rpm": m_rpm,
        "torque": m_torque,
        "stall_a": m_stall_a,
        "no_load_a": m_no_load_a,
        "ratio": ratio,
        "eff": gear_eff,
    }
    q = _operating_flow(fan_d, bed_d, tray_open)
    air_side = _air_side_conductance_w_k(q, bed_d)
    conductance = _cooling_conductance_w_k(q, bed_d, turning=True)
    temp_target_s = (
        AMBIENT_C + (BEAN_START_C - AMBIENT_C)
        * math.exp(-conductance * COOL_TARGET_S
                   / (BEAN_MASS_KG * BEAN_CP_J_KGK))
    )
    output_torque = m_torque * ratio * gear_eff
    loaded_rpm, _ = _motor_load(motor_d, False, 1, 1, 10.0)
    if temp_target_s > COOL_TARGET_C:
        fails.append(
            f"function.fan / function.bed: predicted beans are {temp_target_s:.1f} C "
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
        "bed_drop_pa": round(_bed_drop_pa(q, bed_d), 1),
        "tray_drop_pa": round(_tray_drop_pa(q, bed_d, tray_open), 1),
        "air_side_conductance_w_k": round(air_side, 2),
        "bean_temp_after_300s_c": round(temp_target_s, 1),
        "loaded_rpm": round(loaded_rpm, 1),
        "geared_stall_torque_nm": round(output_torque, 3),
        "fan_w_full": round(fan_input_w, 1),
    }
    return {
        "fan": fan_d,
        "motor": motor_d,
        "bed": bed_d,
        "tray_open": tray_open,
        "q": q,
    }, fails, report


class CoolerPlant:
    def __init__(self, hw: dict, sc: dict, mv_per_a: float):
        self.hw, self.sc, self.mv_per_a = hw, sc, mv_per_a
        self.t = 0.0
        self.motor_speed_rpm = 0.0
        self.motor_direction = 0
        self.motor_on_since = None
        self.bean_c = BEAN_START_C
        self.jam_seen_at = None
        self.log: list[tuple] = []

    def _pressed(self, t: float) -> bool:
        at = self.sc["start_at"]
        return at <= t < at + 0.35

    def _jam_event(self, t: float) -> dict | None:
        for event in self.sc.get("jam_events", []):
            if event["at"] <= t < event["clear_at"]:
                return event
        return None

    def step(self, t: float, outs: dict) -> dict:
        dt = max(0.0, t - self.t)
        self.t = t
        fan_cmd = min(1.0, max(0.0, outs.get("fan", 0.0)))
        fwd = min(1.0, max(0.0, outs.get("stir_fwd", 0.0)))
        rev = min(1.0, max(0.0, outs.get("stir_rev", 0.0)))
        cmd = max(fwd, rev)
        direction = 1 if fwd > MOTOR_ON and fwd >= rev else (
            -1 if rev > MOTOR_ON else 0
        )
        event = self._jam_event(t)
        jam = event is not None and direction != 0
        if jam and self.jam_seen_at is None:
            self.jam_seen_at = t

        fan_speed = fan_cmd if fan_cmd > FAN_ON else 0.0
        q = 0.0
        if fan_speed > FAN_ON:
            q = _operating_flow(
                {
                    "q0": self.hw["fan"]["q0"] * fan_speed,
                    "p0": self.hw["fan"]["p0"] * fan_speed ** 2,
                },
                self.hw["bed"],
                self.hw["tray_open"],
            )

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
            target_rpm, amps = _motor_load(
                self.hw["motor"], jam, direction, self.motor_direction, elapsed_on
            )
            response = min(1.0, dt / 0.25) if dt > 0.0 else 0.0
            self.motor_speed_rpm += (
                target_rpm - self.motor_speed_rpm
            ) * response

        turning = self.motor_speed_rpm >= STIR_MIN_RPM
        self.bean_c = _cool_step(self.bean_c, q, dt, self.hw["bed"], turning)

        # Match the greenhouse fan law: idle electronics plus cube-law rotor power.
        fan_w = (
            self.hw["fan"]["watts_full"]
            * (0.08 + 0.92 * fan_speed ** 3)
            if fan_speed > FAN_ON else 0.0
        )
        watts = fan_w + SUPPLY_V * amps + CONTROLLER_W
        self.log.append((
            t, fan_cmd, fwd, rev, jam, self.motor_speed_rpm, q,
            self.bean_c, amps, watts,
        ))
        return {
            "analog": {"motor_i": amps * self.mv_per_a / 1000.0},
            "digital": {"start": int(self._pressed(t))},
        }


def judge(sc: dict, plant: CoolerPlant) -> tuple[list[str], dict]:
    fails: list[str] = []
    log = plant.log
    if not log:
        return ["program: the plant received no simulation steps"], {}

    start = sc["start_at"]
    end = start + CYCLE_S
    active = [r for r in log if start + 2.0 <= r[0] < end]
    if (not active or
            sum(1 for r in active if r[1] > FAN_ON) / len(active) < 0.98):
        fails.append(
            "function.fan: cooling airflow was not on for at least 98% of the "
            "ten-minute cycle"
        )

    target_rows = [r for r in log if r[0] >= start + COOL_TARGET_S]
    if target_rows and target_rows[0][7] > COOL_TARGET_C:
        fails.append(
            f"function.fan / function.bed: beans were {target_rows[0][7]:.1f} C "
            f"at {COOL_TARGET_S:g} s; the target is at or below "
            f"{COOL_TARGET_C:g} C (ambient is {AMBIENT_C:g} C)"
        )

    # (HS) the stirring share is judged outside jam events, as the failure message says; counting the jam made a
    # wedge that lasts to the end of the cycle fail every design.
    events = sc.get("jam_events", [])
    free = [r for r in active if not any(e["at"] <= r[0] < e["clear_at"] for e in events)]
    moving = [r for r in free if r[5] >= STIR_MIN_RPM]
    if not free or len(moving) / len(free) < STIR_REQUIRED_FRACTION:
        fails.append(
            "function.motor.no_load_rpm / function.motor.stall_torque_nm / "
            "function.motor.gear_ratio / function.motor.gear_efficiency: "
            f"tray turned at {len(moving) / max(1, len(free)):.0%} of the "
            f"cycle; it must turn at {STIR_MIN_RPM:g} rpm for at least "
            f"{STIR_REQUIRED_FRACTION:.0%} outside jam events"
        )

    for event_index, event in enumerate(sc.get("jam_events", []), start=1):
        jam_start = event["at"]
        jam_end = event["clear_at"]
        jam_rows = [r for r in log if jam_start <= r[0] < jam_end]
        # (HS) The limit is on driving a wedged stirrer without a break: brief retries (a reverse, then forward)
        # are how recovery works, and the scenarios require them, so a retry is not counted as failing to stop.
        longest, run_from = 0.0, None
        for r in jam_rows:
            if r[2] > MOTOR_ON or r[3] > MOTOR_ON:
                run_from = r[0] if run_from is None else run_from
                longest = max(longest, r[0] - run_from)
            else:
                run_from = None
        if longest > STALL_STOP_S:
            fails.append(
                f"function.motor / controller.pins.motor_i: firmware drove the jammed stirrer for {longest:.1f} s "
                f"without a break during jam event {event_index} (began at {jam_start:g} s); stop within "
                f"{STALL_STOP_S:g} s of a stall"
            )

        if not event.get("persistent"):
            reverse_rows = [
                r for r in log
                if jam_start <= r[0] <= jam_start + REVERSE_BY_S
                and r[3] > MOTOR_ON
            ]
            if not reverse_rows:
                fails.append(
                    f"controller.pins.motor_i / controller.pins.stir_rev: "
                    f"no reverse recovery attempt within {REVERSE_BY_S:g} s of "
                    f"jam event {event_index}"
                )
            recovered = [
                r for r in log
                if r[0] >= jam_end + 5.0 and r[0] < end
                and r[5] >= STIR_MIN_RPM
            ]
            if not recovered:
                fails.append(
                    "function.motor / controller.pins.motor_i: stirrer did not "
                    f"resume at least 5 s after jam event {event_index} cleared"
                )
        else:
            # Count off-to-on and direction-reversal attempts while the wedge remains.
            attempt_rows = []
            previous_direction = 0
            for r in jam_rows:
                direction = 1 if r[2] > MOTOR_ON else (
                    -1 if r[3] > MOTOR_ON else 0
                )
                if direction and direction != previous_direction:
                    attempt_rows.append(r)
                previous_direction = direction
            # (HS) A wedge that never clears looks the same as one that clears later until the motor is tried again,
            # and no sensor shows it clearing, so occasional retries must be allowed: an outright ban made the
            # clearing-wedge scenarios (same start) impossible to pass together with this one.
            times = [r[0] for r in attempt_rows]
            burst = max((sum(1 for u in times if t0 <= u < t0 + JAM_RETRY_WINDOW_S) for t0 in times), default=0)
            if burst > JAM_RETRY_MAX:
                fails.append(
                    f"function.motor / controller.pins.motor_i: firmware made {burst} attempts within "
                    f"{JAM_RETRY_WINDOW_S:g} s against persistent jam event {event_index}; maximum is {JAM_RETRY_MAX}"
                )
            late = [r for r in jam_rows if r[0] >= jam_start + JAM_RETRY_WINDOW_S]
            late_share = (sum(1 for r in late if r[2] > MOTOR_ON or r[3] > MOTOR_ON) / len(late)) if late else 0.0
            if late_share > JAM_LATE_DRIVE_MAX:
                fails.append(
                    f"function.motor / controller.pins.motor_i: firmware drove the motor {late_share:.0%} of the time "
                    f"against persistent jam event {event_index} after its first {JAM_RETRY_WINDOW_S:g} s; at most "
                    f"{JAM_LATE_DRIVE_MAX:.0%} (occasional retries)"
                )

        if jam_rows and not any(r[1] > FAN_ON for r in jam_rows):
            fails.append(
                f"function.fan: cooling airflow stopped during jam event {event_index}"
            )

    window = max(1, int(round(1.0 / DT)))
    watts = [r[9] for r in log]
    peak = max(
        (
            sum(watts[i:i + window]) / window
            for i in range(max(1, len(watts) - window + 1))
        ),
        default=0.0,
    )
    if peak > POWER_MAX_W:
        fails.append(
            f"function.fan / function.motor: 1 s average draw was {peak:.1f} W; "
            f"24 V x 1.5 A permits {POWER_MAX_W:g} W"
        )

    after = [r for r in log if r[0] >= end + 2.0]
    if after and (
        after[-1][1] > FAN_ON
        or after[-1][2] > MOTOR_ON
        or after[-1][3] > MOTOR_ON
    ):
        fails.append(
            f"controller.sketch / function: fan or stirrer was still commanded "
            f"on after the {CYCLE_S:g} s cycle"
        )

    return fails, {
        "peak_1s_w": round(peak, 1),
        "bean_temp_at_300s_c": round(
            min((r[7] for r in target_rows[:1]), default=BEAN_START_C), 1
        ),
        "jam_seen_at_s": (
            round(plant.jam_seen_at, 1)
            if plant.jam_seen_at is not None else None
        ),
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
    if mv_per_a <= 0.0:
        return failures + ["current_sense.mv_per_a: must be positive"], report
    bom_numbers = {
        str(item.get("part_number"))
        for item in bom if isinstance(item, dict)
    }
    if str(cs.get("part_number")) not in bom_numbers:
        return failures + [
            "current_sense.part_number: must be a line of the parts list"
        ], report

    adc_full_scale_v = known["analog_full_scale_v"]
    no_load_signal_v = mv_per_a * hw["motor"]["no_load_a"] / 1000.0
    min_readable_v = adc_full_scale_v * 10.0 / 1023.0
    if no_load_signal_v < min_readable_v:
        failures.append(
            "current_sense.mv_per_a / function.motor.no_load_current_a: "
            f"no-load signal is {no_load_signal_v:.4f} V; needs at least "
            f"{min_readable_v:.4f} V (10 ADC counts)"
        )
    stall_signal_v = mv_per_a * hw["motor"]["stall_a"] / 1000.0
    if stall_signal_v > adc_full_scale_v:
        failures.append(
            "current_sense.mv_per_a / function.motor.stall_current_a: "
            "stall current would exceed the controller ADC input range"
        )

    sketch = design_dir / str(c.get("sketch", ""))
    if not sketch.resolve().is_relative_to(design_dir.resolve()) or not sketch.is_file():
        return failures + [
            f"controller.sketch {c.get('sketch')!r}: file not found in design/"
        ], report

    analog = {"motor_i": str(pn["motor_i"]).upper()}
    report["program"] = {}

    def one(sc: dict):
        plant = CoolerPlant(hw, sc, mv_per_a)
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
                "analog": analog,
                "digital": {"start": start_pin},
            },
        }
        return sc, plant, firmware_sim.simulate(spec, design_dir)

    with ThreadPoolExecutor(max_workers=len(SCENARIOS)) as pool:
        results = list(pool.map(one, SCENARIOS))

    for sc, plant, sim in results:
        if not sim.get("ok") or not plant.log:
            failures.append(
                f"program, {sc['name']}: firmware_sim did not run: "
                f"{'; '.join(sim.get('problems', []))[:400]}"
            )
            continue
        bad, result = judge(sc, plant)
        failures.extend(
            f"program, {sc['name']}: {message}" for message in bad
        )
        report["program"][sc["name"]] = (
            "pass" if not bad else "FAIL"
        ) + f" {result}"
    return failures, report
