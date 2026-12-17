"""Size a stepper-driven linear axis (lead screw or belt): force, torque, resolution, speed and a current-set force limit.

    python -m hardware_splicer.linear_axis spec.json

A syringe pump, a plotter or a linear stage turns a stepper's torque into a straight push. This module answers the
questions a designer has to settle with numbers:

* **Screw efficiency** from the thread (first-order power-screw formula, Shigley): lead angle
  ``lambda = atan(lead / (pi d_m))``, friction angle ``phi = atan(mu / cos(alpha))`` with ``alpha`` the thread's half
  angle (30 deg metric/UN V thread, 15 deg trapezoidal, 14.5 deg ACME), ``eta = tan(lambda) / tan(lambda + phi)``. The
  screw holds its load without power (not back-drivable) when ``lambda < phi``. A belt or rack is given its own
  efficiency.
* **Torque for a force**: ``T = F lead / (2 pi eta)``; and the reverse, the force the motor can push at full current.
* **A force limit set by driver current.** Stepper torque near standstill is roughly proportional to phase current.
  A maker's holding torque is measured with both phases at the rated current (a current vector of ``sqrt(2) I_rated``),
  while a chopper driver (DRV8825, A4988, TMC parts) sets the *peak* coil current of its microstep sine, whose vector
  is the peak itself. So under microstepping ``T = T_hold * I_peak / (sqrt(2) I_rated)`` and the peak current that
  stalls at a chosen force is ``I_peak = sqrt(2) I_rated T_needed / T_hold``. Set ``torque_basis`` to
  ``"two_phase_on"`` for full-step drive with both phases on, where ``T = T_hold * I / I_rated``. The module reports
  that current and its share of the rated current, and flags a limit that rests on the current setting alone
  (full-current force far above the limit).
* **Resolution**: travel per microstep ``lead / (steps_per_rev * microsteps)``, and volume per step when a piston area
  is given (a syringe).
* **Speed**: travel speed at the highest step rate the controller can produce, and the torque left at that speed by a
  first-order inductance model: a winding at supply ``V`` with inductance ``L`` reaches current ``I`` only while the
  electrical frequency ``f_e = full_steps_per_s / 4`` stays below ``V / (2 pi L I)``; above it, torque falls as
  ``T_hold * V / (2 pi f_e L I)``. Use the maker's pull-out curve instead when you have one (``pullout_curve``).

Every figure is first-order; each result names its inputs. Friction coefficient defaults to 0.15 (dry steel on steel
or bronze, a common design value) and is an assumption you should replace with a measured one.
"""
from __future__ import annotations

import argparse
import json
import math
import sys
from pathlib import Path
from typing import Any

SCHEMA = "hardware_splicer.linear_axis.v1"
THREAD_HALF_ANGLE_DEG = {"metric": 30.0, "unified": 30.0, "trapezoidal": 15.0, "acme": 14.5}
ASSUMED = {"friction": 0.15, "belt_efficiency": 0.9}
LIMIT_RATIO_WARN = 4.0  # full-current force above this multiple of the limit: the limit rests on the current setting alone


def screw_efficiency(lead_mm: float, pitch_diameter_mm: float, friction: float = ASSUMED["friction"],
                     thread: str = "metric") -> dict[str, Any]:
    """Raising efficiency of a power screw and whether it holds its load unpowered."""
    if lead_mm <= 0 or pitch_diameter_mm <= 0 or friction < 0:
        raise ValueError("lead, pitch diameter must be positive and friction non-negative")
    alpha = math.radians(THREAD_HALF_ANGLE_DEG[thread])
    lam = math.atan(lead_mm / (math.pi * pitch_diameter_mm))
    phi = math.atan(friction / math.cos(alpha))
    eta = math.tan(lam) / math.tan(lam + phi)
    return {"efficiency": round(eta, 4), "lead_angle_deg": round(math.degrees(lam), 3),
            "friction_angle_deg": round(math.degrees(phi), 3), "self_locking": lam < phi,
            "inputs": {"lead_mm": lead_mm, "pitch_diameter_mm": pitch_diameter_mm, "friction": friction, "thread": thread}}


def _torque_per_amp(motor: dict[str, Any], basis: str) -> float:
    """Standstill torque per amp of set current: holding torque over rated current, over sqrt(2) when microstepping."""
    if basis not in ("microstep", "two_phase_on"):
        raise ValueError("torque_basis must be 'microstep' or 'two_phase_on'")
    k = float(motor["holding_torque_nm"]) / float(motor["rated_current_a"])
    return k / math.sqrt(2) if basis == "microstep" else k


def _available_torque(motor: dict[str, Any], current_a: float, full_steps_per_s: float, supply_v: float | None,
                      basis: str = "microstep") -> dict:
    """Torque the motor gives at ``current_a`` and a full-step rate: the pull-out curve if given, else the L/R model."""
    current_a = max(0.0, float(current_a))
    i_max = float(motor["rated_current_a"]) * (math.sqrt(2) if basis == "microstep" else 1.0)
    hold = _torque_per_amp(motor, basis) * min(current_a, i_max)
    curve = motor.get("pullout_curve")  # [[full_steps_per_s, torque_nm], ...] at the rated current
    if curve:
        pts = sorted((float(f), float(t)) for f, t in curve)
        if full_steps_per_s <= pts[0][0]:
            torque = pts[0][1]
        elif full_steps_per_s >= pts[-1][0]:
            torque = pts[-1][1]
        else:
            for (f0, t0), (f1, t1) in zip(pts, pts[1:]):
                if f0 <= full_steps_per_s <= f1:
                    torque = t0 + (t1 - t0) * (full_steps_per_s - f0) / (f1 - f0)
                    break
        scale = min(1.0, current_a / i_max) if i_max > 0 else 0.0
        return {"torque_nm": round(torque * scale, 4), "basis": "maker pull-out curve scaled by current"}
    inductance = motor.get("inductance_mh")
    if not inductance or float(inductance) <= 0 or not supply_v or float(supply_v) <= 0:
        return {"torque_nm": round(hold, 4), "basis": "holding torque only (no inductance or supply given: speed not judged)"}
    if current_a <= 0:
        return {"torque_nm": 0.0, "basis": "zero driver current", "electrical_hz": round(full_steps_per_s / 4.0, 1)}
    f_e = full_steps_per_s / 4.0
    corner = float(supply_v) / (2 * math.pi * float(inductance) * 1e-3 * current_a)
    torque = hold if f_e <= corner else hold * corner / f_e
    return {"torque_nm": round(torque, 4), "basis": f"first-order L/R model, corner {corner:.0f} Hz electrical",
            "electrical_hz": round(f_e, 1)}


def available_torque(motor: dict[str, Any], current_a: float, full_steps_per_s: float, supply_v: float | None,
                     basis: str = "microstep") -> dict:
    """Motor torque at a driver current and full-step rate (maker pull-out curve if given, else the L/R model): the
    same model the axis sizing uses, for any stepper-driven joint."""
    return _available_torque(motor, current_a, full_steps_per_s, supply_v, basis)


def size(spec: dict[str, Any]) -> dict[str, Any]:
    """Check one axis. ``spec`` keys:

    transmission: {"kind": "screw", "lead_mm", "pitch_diameter_mm", "thread", "friction"?} or
                  {"kind": "belt", "travel_per_rev_mm", "efficiency"?}
    motor: {"holding_torque_nm", "rated_current_a", "steps_per_rev", "inductance_mh"?, "pullout_curve"?}
    torque_basis? ("microstep", default: driver_current_a is the chopper's peak; or "two_phase_on")
    microsteps, driver_current_a?, supply_v?, max_step_rate_hz? (microsteps per second the controller can issue)
    force_limit_n? (the force at which the drive should stall, e.g. a pressure limit), working_force_n?,
    piston_area_mm2? or bore_mm? (volume per step), required_speed_mm_s? (fastest travel the design claims)
    """
    tr, motor = spec["transmission"], spec["motor"]
    problems, warnings, notes = [], [], []
    if tr["kind"] == "screw":
        eff = screw_efficiency(float(tr["lead_mm"]), float(tr["pitch_diameter_mm"]),
                               float(tr.get("friction", ASSUMED["friction"])), tr.get("thread", "metric"))
        eta, travel_rev = eff["efficiency"], float(tr["lead_mm"])
        if "friction" not in tr:
            notes.append(f"screw friction assumed {ASSUMED['friction']} (dry steel); replace with a measured value")
    elif tr["kind"] == "belt":
        eta, travel_rev = float(tr.get("efficiency", ASSUMED["belt_efficiency"])), float(tr["travel_per_rev_mm"])
        eff = {"efficiency": eta, "self_locking": False}
    else:
        raise ValueError("transmission.kind must be 'screw' or 'belt'")
    steps = int(motor["steps_per_rev"]) * int(spec.get("microsteps", 1))
    per_step_um = travel_rev / steps * 1000
    rated = float(motor["rated_current_a"])
    basis = spec.get("torque_basis", "microstep")
    k_t = _torque_per_amp(motor, basis)
    # the most current the winding takes: its rating per phase, which as a microstep peak is sqrt(2) times higher
    i_max = rated * (math.sqrt(2) if basis == "microstep" else 1.0)
    hold = k_t * i_max

    def torque_for(force_n: float) -> float:
        return force_n * travel_rev * 1e-3 / (2 * math.pi * eta)

    def force_for(torque_nm: float) -> float:
        return torque_nm * 2 * math.pi * eta / (travel_rev * 1e-3)

    full_force = force_for(hold)
    result: dict[str, Any] = {"schema": SCHEMA, "transmission": eff, "travel_per_rev_mm": travel_rev,
                              "full_current_a": round(i_max, 3), "torque_basis": basis,
                              "steps_per_rev_total": steps, "travel_per_step_um": round(per_step_um, 5),
                              "force_at_full_current_n": round(full_force, 1)}
    area = spec.get("piston_area_mm2")
    if area is None and spec.get("bore_mm"):
        area = math.pi * float(spec["bore_mm"]) ** 2 / 4
    if area:
        result["piston_area_mm2"] = round(float(area), 3)
        result["volume_per_step_nl"] = round(float(area) * per_step_um * 1e-3 * 1e3, 4)  # mm3 = uL; x1000 = nL
    limit = spec.get("force_limit_n")
    if limit:
        t_needed = torque_for(float(limit))
        current = t_needed / k_t
        result["force_limit"] = {"force_n": float(limit), "torque_nm": round(t_needed, 4), "torque_basis": basis,
                                 "driver_current_a": round(current, 3), "share_of_rated_current": round(current / i_max, 3),
                                 "full_current_force_ratio": round(full_force / float(limit), 1)}
        if full_force > LIMIT_RATIO_WARN * float(limit):
            warnings.append(f"the drive pushes {full_force:.0f} N at full current, {full_force / float(limit):.1f}x the "
                            f"{float(limit):.0f} N limit: the limit rests on setting the driver to {current:.2f} A "
                            f"({current / i_max:.0%} of full) and nothing else; a wrong setting or a swapped driver "
                            "removes it. Consider a mechanical limit (slip clutch, spring, load cell or stall detection) "
                            "or a transmission that cannot reach that force.")
        if spec.get("driver_current_a") is not None:
            set_force = force_for(k_t * min(float(spec["driver_current_a"]), i_max))
            result["force_limit"]["force_at_set_current_n"] = round(set_force, 1)
            if set_force > 1.15 * float(limit):
                problems.append(f"at the stated driver current {spec['driver_current_a']} A the drive pushes "
                                f"{set_force:.0f} N, over the {float(limit):.0f} N limit")
    working = spec.get("working_force_n")
    current_set = float(spec["driver_current_a"]) if spec.get("driver_current_a") is not None else i_max
    if working is not None:
        t_work = torque_for(float(working))
        result["working"] = {"force_n": float(working), "torque_nm": round(t_work, 4)}
    max_rate = spec.get("max_step_rate_hz")
    if max_rate:
        speed = float(max_rate) / steps * travel_rev
        full_steps = float(max_rate) / int(spec.get("microsteps", 1))
        avail = _available_torque(motor, current_set, full_steps, spec.get("supply_v"), basis)
        result["top_speed"] = {"step_rate_hz": float(max_rate), "speed_mm_s": round(speed, 3), **avail}
        if working is not None:
            margin = avail["torque_nm"] / max(torque_for(float(working)), 1e-9)
            result["top_speed"]["torque_margin"] = round(margin, 2)
            if margin < 2:
                warnings.append(f"at {speed:.2f} mm/s the motor has {margin:.1f}x the torque the working force needs "
                                "(below 2x a stepper can lose steps, and a pump then under-delivers silently)")
        need = spec.get("required_speed_mm_s")
        if need and speed < float(need):
            problems.append(f"the fastest travel is {speed:.2f} mm/s at {float(max_rate):.0f} steps/s and "
                            f"{spec.get('microsteps', 1)} microsteps; the design claims {float(need):.2f} mm/s")
    if tr["kind"] == "screw" and not eff["self_locking"]:
        notes.append("the screw is back-drivable: a pressurised syringe can push the carriage back when unpowered")
    result.update({"ok": not problems, "problems": problems, "warnings": warnings, "notes": notes})
    return result


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("spec", type=Path, help="JSON file with one axis spec, or a list of them")
    ns = ap.parse_args(argv)
    data = json.loads(ns.spec.read_text())
    out = [size(s) for s in data] if isinstance(data, list) else size(data)
    print(json.dumps(out, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
