"""screw_drive: power-screw lift sizing against hand calculations."""
import pytest

from hardware_splicer import screw_drive as sd

LOAD = 22_600.0  # 2,000 kg payload plus a 300 kg carriage, N


def _ball(**screw):
    return {"load_n": LOAD, "speed_mm_s": 20, "stroke_mm": 2000,
            "screw": {"kind": "ball", "nominal_d_mm": 40, "root_d_mm": 34.5, "lead_mm": 10, "length_mm": 2400,
                      "mounting": "fixed-pinned", "load_case": "tension", "Ca_n": 60_000, "C0a_n": 120_000, **screw},
            "gear_motor": {"ratio": 12.5, "rated_torque_nm": 5.0, "rated_speed_rpm": 1500, "power_w": 750,
                           "brake_torque_nm": 7.5, "brake_time_s": 0.15},
            "duty": {"cycles_per_day": 5, "years": 10}}


def test_euler_buckling_and_whirl_match_hand_values():
    out = sd.size(_ball(load_case="compression"))
    assert out["buckling"]["critical_n"] == pytest.approx(49_092, rel=0.01)   # 2 pi^2 E I / L^2, root d 34.5
    assert out["critical_speed"]["rpm"] == pytest.approx(1129, rel=0.01)
    assert any("buckles" in p for p in out["problems"])                     # 27.1 kN design load > 24.5 kN
    assert sd.size(_ball())["ok"], sd.size(_ball())["problems"]             # hung from the top: tension, no buckling


def test_a_ball_screw_needs_a_brake_that_holds_twice_the_back_driving_torque():
    spec = _ball()
    spec["gear_motor"].pop("brake_torque_nm")
    assert any("back-drives" in p for p in sd.size(spec)["problems"])
    spec["gear_motor"]["brake_torque_nm"] = 3.0
    out = sd.size(spec)
    # back-driving torque at the motor: 22600 N x 10 mm x 0.8 / 2 pi / 12.5 x 0.9 = 2.07 N m
    assert out["holding"]["back_driving_torque_at_motor_nm"] == pytest.approx(2.07, rel=0.01)
    assert any("holds under 2x" in p for p in out["problems"])
    assert out["holding"]["stop_distance_mm"] == 3.0


def test_a_trapezoidal_screw_self_locks_and_its_nut_pressure_and_power_follow():
    spec = _ball()
    spec["screw"] = {"kind": "trapezoidal", "nominal_d_mm": 40, "root_d_mm": 32, "pitch_d_mm": 36.5, "lead_mm": 7,
                     "length_mm": 2400, "mounting": "fixed-pinned", "load_case": "tension", "nut_length_mm": 80}
    spec["gear_motor"] = {"ratio": 10, "rated_torque_nm": 14, "rated_speed_rpm": 1700, "power_w": 2200}
    out = sd.size(spec)
    assert out["self_locking"] and out["back_efficiency"] == 0
    assert out["efficiency"] == pytest.approx(0.327, abs=0.005)
    assert out["nut"]["pressure_mpa"] == pytest.approx(5.9, abs=0.1)
    assert out["motor"]["power_needed_w"] == pytest.approx(1843, rel=0.01)
    assert out["ok"], out["problems"]
    spec["gear_motor"]["power_w"] = 750
    assert any("takes 1843 W" in p for p in sd.size(spec)["problems"])


def test_ball_nut_life_counts_both_directions_of_every_cycle():
    out = sd.size(_ball())
    # (60000 / (1.2 x 22600))^3 x 1e6 rev; 5 cycles x 2 x 2000 mm / 10 mm = 2000 rev a day
    assert out["life"]["revolutions"] == pytest.approx(10.83e6, rel=0.01)
    assert out["life"]["years_at_duty"] == pytest.approx(14.8, abs=0.2)


def test_the_toolbelt_tool_reports_a_missing_brake_and_section_properties():
    from hardware_splicer import engineering_toolbelt as tb
    spec = _ball()
    spec["gear_motor"].pop("brake_torque_nm")
    env = tb.call("hs_screw_drive", spec)
    assert env["ok"] is False and "back-drives" in env["summary"]
    assert tb.call("hs_screw_drive", _ball())["ok"] is True
    sec = tb.call("hs_steel_section", {"kind": "h_beam", "h": 300, "b": 300, "tw": 10, "tf": 15})
    assert sec["ok"] is True and "kg/m" in sec["summary"]
    assert tb.call("hs_steel_section", {"kind": "h_beam", "h": 300})["ok"] is False
