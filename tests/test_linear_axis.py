import math

import pytest

from hardware_splicer.linear_axis import screw_efficiency, size

NEMA17 = {"holding_torque_nm": 0.45, "rated_current_a": 1.5, "steps_per_rev": 200}
M5 = {"kind": "screw", "lead_mm": 0.8, "pitch_diameter_mm": 4.48, "thread": "metric"}


def test_a_fine_metric_screw_matches_the_power_screw_formula_and_holds_its_load():
    eff = screw_efficiency(0.8, 4.48, 0.15, "metric")
    lam = math.atan(0.8 / (math.pi * 4.48))
    phi = math.atan(0.15 / math.cos(math.radians(30)))
    assert eff["efficiency"] == pytest.approx(math.tan(lam) / math.tan(lam + phi), abs=1e-4)
    assert eff["self_locking"] is True


def test_a_steep_lead_screw_is_back_drivable():
    assert screw_efficiency(8.0, 7.0, 0.1, "trapezoidal")["self_locking"] is False


def test_volume_per_step_follows_travel_per_microstep_and_bore():
    r = size({"transmission": M5, "motor": NEMA17, "microsteps": 32, "bore_mm": 4.78})
    assert r["travel_per_step_um"] == pytest.approx(0.125)
    assert r["volume_per_step_nl"] == pytest.approx(math.pi * 4.78 ** 2 / 4 * 0.125e-3 * 1e3, rel=1e-3)


def test_a_force_limit_far_below_full_current_force_is_flagged_as_resting_on_the_current_setting():
    r = size({"transmission": M5, "motor": NEMA17, "microsteps": 32, "force_limit_n": 72})
    assert r["force_limit"]["share_of_rated_current"] < 0.1
    assert any("rests on setting the driver" in w for w in r["warnings"])


def test_a_stated_driver_current_that_overshoots_the_limit_is_a_problem():
    r = size({"transmission": M5, "motor": NEMA17, "microsteps": 32, "force_limit_n": 72, "driver_current_a": 0.5})
    assert not r["ok"]
    assert "over the 72 N limit" in r["problems"][0]


def test_a_claimed_speed_the_step_rate_cannot_reach_is_a_problem():
    r = size({"transmission": M5, "motor": NEMA17, "microsteps": 32, "max_step_rate_hz": 4000,
              "required_speed_mm_s": 5.0})
    assert r["top_speed"]["speed_mm_s"] == pytest.approx(0.5)
    assert not r["ok"]


def test_torque_falls_above_the_winding_corner_frequency():
    motor = {**NEMA17, "inductance_mh": 4.0}
    slow = size({"transmission": M5, "motor": motor, "microsteps": 1, "supply_v": 12, "max_step_rate_hz": 200,
                 "working_force_n": 50})
    fast = size({"transmission": M5, "motor": motor, "microsteps": 1, "supply_v": 12, "max_step_rate_hz": 4000,
                 "working_force_n": 50})
    assert slow["top_speed"]["torque_nm"] == pytest.approx(0.45)
    assert fast["top_speed"]["torque_nm"] < slow["top_speed"]["torque_nm"]


def test_a_belt_uses_its_own_travel_and_efficiency():
    r = size({"transmission": {"kind": "belt", "travel_per_rev_mm": 40, "efficiency": 0.9}, "motor": NEMA17,
              "microsteps": 16})
    assert r["travel_per_step_um"] == pytest.approx(40 / 3200 * 1000)
    assert r["force_at_full_current_n"] == pytest.approx(0.45 * 2 * math.pi * 0.9 / 0.04, rel=1e-3)


def test_the_toolbelt_tool_reports_the_current_set_limit_as_a_problem():
    from hardware_splicer import engineering_toolbelt as tb
    env = tb.call("hs_linear_axis", {"transmission": M5, "motor": NEMA17, "microsteps": 32, "force_limit_n": 72,
                                     "bore_mm": 4.78})
    assert env["ok"] is False
    assert "nL a step" in env["summary"]


def test_microstepping_needs_root_two_more_peak_current_than_two_phase_on_for_the_same_force():
    micro = size({"transmission": M5, "motor": NEMA17, "microsteps": 32, "force_limit_n": 72})
    full = size({"transmission": M5, "motor": NEMA17, "microsteps": 1, "force_limit_n": 72, "torque_basis": "two_phase_on"})
    assert micro["force_limit"]["driver_current_a"] == pytest.approx(full["force_limit"]["driver_current_a"] * math.sqrt(2), rel=1e-2)
    assert micro["force_at_full_current_n"] == pytest.approx(full["force_at_full_current_n"], rel=1e-3)


def test_pullout_curve_scales_against_microstep_peak_full_current_not_rms():
    motor = {**NEMA17, "pullout_curve": [[200, 0.40], [1000, 0.20]]}
    # At I_peak = rated_current_a (1.5 A), microstep peak is 1/sqrt(2) of full current (1.5 * sqrt(2))
    micro = size({"transmission": M5, "motor": motor, "microsteps": 16, "driver_current_a": 1.5, "max_step_rate_hz": 3200})
    full = size({"transmission": M5, "motor": motor, "microsteps": 1, "driver_current_a": 1.5, "max_step_rate_hz": 200,
                 "torque_basis": "two_phase_on"})
    assert full["top_speed"]["torque_nm"] == pytest.approx(0.40, abs=1e-3)
    assert micro["top_speed"]["torque_nm"] == pytest.approx(0.40 / math.sqrt(2), abs=1e-3)
    zero = size({"transmission": M5, "motor": {**NEMA17, "inductance_mh": 4.0}, "microsteps": 16, "driver_current_a": 0.0,
                 "supply_v": 12, "max_step_rate_hz": 1600})
    assert zero["top_speed"]["torque_nm"] == 0.0
