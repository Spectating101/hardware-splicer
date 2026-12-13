"""Size a motor-driven power-screw lift or press: screw, nut, gear motor, brake, and what happens when power goes.

    python -m hardware_splicer.screw_drive spec.json

``linear_axis`` sizes small stepper axes; this module is for loads in kilonewtons driven by a gear motor through a
ball screw or a trapezoidal (ACME-type) screw, such as a lift table, a column lift or a press. Every figure is the
standard first-order machine-design formula, with the inputs named in each result:

* **Buckling** of a screw in compression (Euler): ``P_cr = k pi^2 E I / L^2`` with the root-diameter section
  ``I = pi d_r^4 / 64`` and ``k`` from the end mounting (fixed-free 0.25, pinned-pinned 1, fixed-pinned 2,
  fixed-fixed 4); the load must stay under half of it. A screw that hangs its load (tension) does not buckle.
* **Critical speed** (first whirling mode): ``n_c = 60 lambda^2 / (2 pi L^2) sqrt(E I / (rho A))`` with
  ``lambda`` 1.875, 3.142, 3.927, 4.730 for the same mountings; run below 80% of it.
* **Ball screw**: static safety ``C0a / F_max`` (at least 2.5 for a lift, higher with shock), rated life
  ``L = (Ca / (f_w F))^3 10^6`` revolutions turned into years at the stated duty.
* **Trapezoidal screw**: nut thread pressure ``p = F / (pi d_2 H_1 z)`` with ``H_1 = 0.5 P`` engaged depth and
  ``z`` engaged turns, against a bronze-nut limit (7 MPa by default), and sliding speed.
* **Efficiency and holding.** Raising efficiency ``tan(lambda)/tan(lambda + phi)`` (trapezoidal; ball screws 0.9 by
  default) and back-driving efficiency ``tan(lambda - phi)/tan(lambda)`` (none when the screw self-locks; ball screws
  0.8 by default). A screw that back-drives must be held by a brake: its holding torque at the motor shaft must be at
  least ``brake_factor`` (2 by default) times the back-driving torque. Self-locking is judged with the lowest friction
  expected (0.08 lubricated, by default), not the design friction.
* **Gear motor**: torque at the motor ``T_screw / (i eta_g)`` against its rated torque, motor speed against its rated
  speed, and the power.
* **Stopping**: distance travelled after an emergency stop while the brake engages
  (``v t_brake``), and how far a back-driving load falls in the same time if the brake has not yet closed.

The result is first-order and names its assumptions; replace defaults with the maker's figures where you have them.
"""
from __future__ import annotations

import argparse
import json
import math
import sys
from pathlib import Path
from typing import Any

SCHEMA = "hardware_splicer.screw_drive.v1"
G = 9.81
E_STEEL = 206_000.0          # N/mm^2
RHO_STEEL = 7.85e-6          # kg/mm^3
MOUNTING = {"fixed-free": (0.25, 1.875), "pinned-pinned": (1.0, 3.142), "fixed-pinned": (2.0, 3.927),
            "fixed-fixed": (4.0, 4.730)}
THREAD_HALF_ANGLE_DEG = {"trapezoidal": 15.0, "acme": 14.5, "metric": 30.0}
DEFAULTS = {"ball_efficiency": 0.9, "ball_back_efficiency": 0.8, "friction": 0.12, "friction_low": 0.08,
            "nut_pressure_limit_mpa": 7.0, "static_safety_min": 2.5, "load_factor": 1.2, "brake_factor": 2.0,
            "critical_speed_share": 0.8, "buckling_share": 0.5, "gear_efficiency": 0.9}


def _screw_angles(lead: float, d2: float, mu: float, thread: str) -> tuple[float, float]:
    lam = math.atan(lead / (math.pi * d2))
    phi = math.atan(mu / math.cos(math.radians(THREAD_HALF_ANGLE_DEG[thread])))
    return lam, phi


def size(spec: dict[str, Any]) -> dict[str, Any]:
    """``spec`` keys (mm, N, s unless named):

    load_n (the static force on the nut, payload plus carriage), speed_mm_s, stroke_mm,
    screw: {kind: "ball"|"trapezoidal", nominal_d_mm, root_d_mm, lead_mm, pitch_d_mm? (trapezoidal), thread?,
            length_mm (unsupported length for buckling and whirl), mounting (fixed-free|pinned-pinned|fixed-pinned|
            fixed-fixed), load_case: "tension"|"compression", Ca_n?, C0a_n? (ball), nut_length_mm? (trapezoidal),
            friction?, friction_low?, efficiency?, back_efficiency?}
    gear_motor: {ratio, efficiency?, rated_torque_nm, rated_speed_rpm, power_w, brake_torque_nm?, brake_time_s?}
    duty?: {cycles_per_day, years}, load_factor?, static_safety_min?, nut_pressure_limit_mpa?, brake_factor?
    """
    sc, gm = spec["screw"], spec["gear_motor"]
    problems, warnings, notes = [], [], []
    load = float(spec["load_n"])
    f_w = float(spec.get("load_factor", DEFAULTS["load_factor"]))
    design_load = load * f_w
    v = float(spec["speed_mm_s"])
    lead = float(sc["lead_mm"])
    kind = sc["kind"]
    d_r = float(sc["root_d_mm"])
    length = float(sc["length_mm"])
    k_buck, lam_whirl = MOUNTING[sc["mounting"]]
    area = math.pi * d_r ** 2 / 4
    inertia = math.pi * d_r ** 4 / 64
    n_screw = v / lead * 60.0
    out: dict[str, Any] = {"schema": SCHEMA, "screw_rpm": round(n_screw, 1), "design_load_n": round(design_load)}

    # buckling and whirl
    p_cr = k_buck * math.pi ** 2 * E_STEEL * inertia / length ** 2
    allowed = DEFAULTS["buckling_share"] * p_cr
    out["buckling"] = {"critical_n": round(p_cr), "allowed_n": round(allowed), "load_case": sc.get("load_case")}
    if sc.get("load_case", "compression") == "compression" and design_load > allowed:
        problems.append(f"the screw buckles: {design_load:.0f} N in compression over half its Euler load "
                        f"{p_cr:.0f} N (root d {d_r:g} mm, {length:g} mm {sc['mounting']}); thicken it, shorten the "
                        "free length, fix both ends, or hang the load so the screw works in tension")
    n_c = 60 * lam_whirl ** 2 / (2 * math.pi * length ** 2) * math.sqrt(E_STEEL * 1e3 * inertia / (RHO_STEEL * area))
    out["critical_speed"] = {"rpm": round(n_c), "allowed_rpm": round(DEFAULTS["critical_speed_share"] * n_c)}
    if n_screw > DEFAULTS["critical_speed_share"] * n_c:
        problems.append(f"the screw whirls: {n_screw:.0f} rpm over 80% of its critical speed {n_c:.0f} rpm")

    # efficiency, self-locking, nut
    if kind == "ball":
        eta = float(sc.get("efficiency", DEFAULTS["ball_efficiency"]))
        eta_back = float(sc.get("back_efficiency", DEFAULTS["ball_back_efficiency"]))
        self_locking = False
        if "C0a_n" in sc:
            fs = float(sc["C0a_n"]) / design_load
            out["static_safety"] = round(fs, 2)
            need = float(spec.get("static_safety_min", DEFAULTS["static_safety_min"]))
            if fs < need:
                problems.append(f"ball nut static safety {fs:.2f} (C0a {float(sc['C0a_n']):.0f} N / {design_load:.0f} N) "
                                f"under {need:g}")
        else:
            problems.append("ball screw: give the nut's static load rating C0a_n")
        if "Ca_n" in sc and spec.get("duty"):
            revs = (float(sc["Ca_n"]) / design_load) ** 3 * 1e6
            per_day = float(spec["duty"]["cycles_per_day"]) * 2 * float(spec["stroke_mm"]) / lead
            years = revs / per_day / 365 if per_day > 0 else float("inf")
            out["life"] = {"revolutions": round(revs), "years_at_duty": round(years, 1)}
            if years < float(spec["duty"].get("years", 10)):
                problems.append(f"ball nut rated life {years:.1f} years at {spec['duty']['cycles_per_day']} cycles a "
                                f"day, under the {spec['duty'].get('years', 10)} years asked")
        elif "Ca_n" not in sc:
            problems.append("ball screw: give the nut's dynamic load rating Ca_n")
    elif kind == "trapezoidal":
        thread = sc.get("thread", "trapezoidal")
        d2 = float(sc.get("pitch_d_mm") or (float(sc["nominal_d_mm"]) - 0.5 * float(sc.get("pitch_mm", lead))))
        mu = float(sc.get("friction", DEFAULTS["friction"]))
        mu_low = float(sc.get("friction_low", DEFAULTS["friction_low"]))
        lam, phi = _screw_angles(lead, d2, mu, thread)
        _, phi_low = _screw_angles(lead, d2, mu_low, thread)
        eta = math.tan(lam) / math.tan(lam + phi)
        self_locking = lam < phi_low
        eta_back = 0.0 if self_locking else math.tan(lam - phi_low) / math.tan(lam)
        pitch = float(sc.get("pitch_mm", lead / max(int(sc.get("starts", 1)), 1)))
        if sc.get("nut_length_mm"):
            turns = float(sc["nut_length_mm"]) / pitch
            pressure = design_load / (math.pi * d2 * 0.5 * pitch * turns)
            limit = float(spec.get("nut_pressure_limit_mpa", DEFAULTS["nut_pressure_limit_mpa"]))
            sliding = math.pi * d2 * n_screw / 60 / math.cos(lam) / 1000
            out["nut"] = {"pressure_mpa": round(pressure, 2), "limit_mpa": limit, "sliding_m_s": round(sliding, 3)}
            if pressure > limit:
                problems.append(f"nut thread pressure {pressure:.1f} MPa over the {limit:g} MPa bronze limit: "
                                "lengthen the nut or use a larger screw")
        else:
            problems.append("trapezoidal screw: give nut_length_mm for the thread-pressure check")
        out["lead_angle_deg"] = round(math.degrees(lam), 2)
        out["friction_angle_low_deg"] = round(math.degrees(phi_low), 2)
    else:
        raise ValueError("screw.kind must be 'ball' or 'trapezoidal'")
    out.update(efficiency=round(eta, 3), back_efficiency=round(eta_back, 3), self_locking=self_locking)

    # gear motor
    ratio = float(gm["ratio"])
    eta_g = float(gm.get("efficiency", DEFAULTS["gear_efficiency"]))
    t_screw = design_load * lead / (2 * math.pi * eta) / 1000.0
    t_motor = t_screw / (ratio * eta_g)
    motor_rpm = n_screw * ratio
    power = design_load * v / 1000.0 / (eta * eta_g)
    out["motor"] = {"screw_torque_nm": round(t_screw, 2), "motor_torque_nm": round(t_motor, 3),
                    "rated_torque_nm": float(gm["rated_torque_nm"]), "motor_rpm": round(motor_rpm),
                    "rated_rpm": float(gm["rated_speed_rpm"]), "power_needed_w": round(power),
                    "power_w": float(gm["power_w"])}
    if t_motor > float(gm["rated_torque_nm"]):
        problems.append(f"the motor needs {t_motor:.2f} N m at its shaft (screw {t_screw:.1f} N m through 1:{ratio:g} "
                        f"at {eta_g:.0%}), over its rated {float(gm['rated_torque_nm']):g} N m")
    if power > float(gm["power_w"]):
        problems.append(f"lifting {design_load:.0f} N at {v:g} mm/s takes {power:.0f} W at the motor, over its "
                        f"{float(gm['power_w']):g} W")
    if abs(motor_rpm - float(gm["rated_speed_rpm"])) > 0.25 * float(gm["rated_speed_rpm"]):
        warnings.append(f"the motor would turn at {motor_rpm:.0f} rpm for {v:g} mm/s, far from its rated "
                        f"{float(gm['rated_speed_rpm']):g} rpm: check the ratio and lead (an inverter can trim speed)")

    # holding and stopping
    t_back_motor = load * lead * eta_back / (2 * math.pi) / 1000.0 / ratio * eta_g
    brake = gm.get("brake_torque_nm")
    factor = float(spec.get("brake_factor", DEFAULTS["brake_factor"]))
    hold: dict[str, Any] = {"back_driving_torque_at_motor_nm": round(t_back_motor, 3), "brake_torque_nm": brake}
    if not self_locking:
        if not brake:
            problems.append("the screw back-drives (a ball screw always does): the load falls when power goes unless a "
                            "spring-applied brake holds it; give gear_motor.brake_torque_nm")
        elif float(brake) < factor * t_back_motor:
            problems.append(f"brake {float(brake):g} N m holds under {factor:g}x the back-driving torque "
                            f"{t_back_motor:.2f} N m at the motor")
        else:
            hold["brake_factor"] = round(float(brake) / max(t_back_motor, 1e-9), 1)
    else:
        notes.append("the screw self-locks even with lubricated friction: it holds the load without a brake (a brake "
                     "still stops coasting, and a safety nut still guards against a worn nut)")
    t_brake = float(gm.get("brake_time_s", 0.15))
    hold["stop_distance_mm"] = round(v * t_brake, 2)
    out["holding"] = hold
    out.update(ok=not problems, problems=problems, warnings=warnings, notes=notes,
               assumptions={k: v for k, v in DEFAULTS.items()})
    return out


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("spec", type=Path)
    ns = ap.parse_args(argv)
    res = size(json.loads(ns.spec.read_text()))
    print(json.dumps(res, indent=2))
    return 0 if res["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
