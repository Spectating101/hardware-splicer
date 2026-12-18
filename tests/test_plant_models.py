"""Physics conservation, fault-injection, and actuator-guard tests for reusable plant models."""
from __future__ import annotations

import math

import pytest

from hardware_splicer import plant_models as pm


def test_finite_rejects_booleans_nan_inf_and_out_of_bounds():
    for bad in (True, False, float("nan"), float("inf"), float("-inf"), "not-a-number"):
        with pytest.raises(ValueError):
            pm.finite(bad, "x")
    with pytest.raises(ValueError):
        pm.finite(-1.0, "x", lo=0.0)
    with pytest.raises(ValueError):
        pm.finite(11.0, "x", hi=10.0)
    assert pm.finite(3.5, "x", lo=0.0, hi=10.0) == 3.5


def test_thermal_mass_energy_balance_cutoff_chatter_and_ssr_pwm():
    # Adiabatic check (UA=0): 1000 W for 10 s into 10,000 J/K must raise temperature by exactly +1.0 C.
    adiabatic = pm.ThermalMass(heat_capacity_j_per_k=10_000.0, ambient_c=25.0, ua_w_per_k=0.0, heater_watts=1000.0, temp_c=25.0, probe_tau_s=0.0)
    for _ in range(100):
        out = adiabatic.step(0.1, 1.0)
    assert out["temp_c"] == pytest.approx(26.0, abs=1e-6)
    assert out["probe_c"] == pytest.approx(26.0, abs=1e-6)
    assert pm.check_relay_chatter(adiabatic) is None
    assert pm.check_ssr_pwm(adiabatic) is None

    # Thermal cutoff latches permanently once exceeded, even if heater stays commanded on.
    cutoff = pm.ThermalMass(heat_capacity_j_per_k=500.0, ambient_c=25.0, ua_w_per_k=0.0, heater_watts=1000.0, temp_c=80.0, cutoff_c=85.0)
    for _ in range(50):
        res = cutoff.step(0.1, 1.0)
    assert cutoff.cutoff_tripped is True
    assert res["electrical_w"] == 0.0
    assert res["temp_c"] == pytest.approx(85.0, abs=0.25)

    # Relay chatter & SSR partial-duty detectors flag violations.
    chatter = pm.ThermalMass(heat_capacity_j_per_k=5000.0, heater_watts=500.0)
    for i in range(40):
        chatter.step(0.1, 1.0 if i % 2 == 0 else 0.0)
    assert pm.check_relay_chatter(chatter, max_toggles_per_s=0.5) is not None

    fast_pwm = pm.ThermalMass(heat_capacity_j_per_k=5000.0, heater_watts=500.0)
    for _ in range(20):
        fast_pwm.step(0.05, 0.5)
    assert pm.check_ssr_pwm(fast_pwm, max_partial_share=0.05) is not None


def test_liquid_tank_overflow_standpipe_drain_stall_and_dry_run():
    # Standpipe holds level near 80% when fill <= drain, then overflows once drain stalls.
    tank = pm.LiquidTank(capacity_l=10.0, level_pct=78.0, fill_lpm=0.6, drain_lpm=1.0, drain_mode="overflow", overflow_lip_pct=80.0)
    for _ in range(600):
        tank.step(0.5, fill_cmd=1.0)
    assert 79.5 <= tank.level_pct <= 84.0
    assert tank.overflowed is False

    # Stalling the drain while fill stays open must trigger overflow.
    for _ in range(600):
        tank.step(0.5, fill_cmd=1.0, drain_stalled=True)
    assert tank.overflowed is True

    # Running pump when tank is empty accumulates dry_run_s.
    empty = pm.LiquidTank(capacity_l=5.0, level_pct=0.0, fill_lpm=0.0, drain_lpm=1.0, drain_mode="pump")
    for _ in range(10):
        empty.step(0.5, fill_cmd=0.0, drain_cmd=1.0)
    assert empty.dry_run_s == pytest.approx(5.0)
    assert empty.switch_state(20.0, active_when_below=True) is True


def test_geared_actuator_shoot_through_endstop_and_reversible_jam():
    act = pm.GearedActuator(travel_mm=100.0, max_speed_mm_s=50.0, run_current_a=1.0, stall_current_a=5.0)
    # Normal move to 50 mm in 1.0 s.
    for _ in range(20):
        st = act.step(0.05, fwd_cmd=1.0, rev_cmd=0.0)
    assert st["position_mm"] == pytest.approx(50.0, abs=1e-6)
    assert st["current_a"] == pytest.approx(1.0)
    assert act.shoot_through_events == 0

    # Single-step overlap (direction reversal inside 1 step) is tolerated; 2 consecutive steps trigger shoot-through.
    act.step(0.05, fwd_cmd=1.0, rev_cmd=1.0)
    assert act.shoot_through_events == 0
    act.step(0.05, fwd_cmd=1.0, rev_cmd=1.0)
    assert act.shoot_through_events == 1

    # Reversible jam spikes stall current while pushing forward, clears after 0.25 s reverse pulse.
    st_jam = act.step(0.05, fwd_cmd=1.0, rev_cmd=0.0, jam_active=True, jam_clearable_by_reverse_s=0.25)
    assert st_jam["jammed"] is True and st_jam["current_a"] == pytest.approx(5.0)
    for _ in range(5):
        st_rev = act.step(0.05, fwd_cmd=0.0, rev_cmd=1.0, jam_active=True, jam_clearable_by_reverse_s=0.25)
    assert st_rev["jammed"] is False


def test_energy_budget_discharge_cutoff_hysteresis_and_solar_recharge():
    bat = pm.EnergyBudget(capacity_wh=12.0, nominal_v=12.0, v_full=12.8, v_empty=10.4, r_internal_ohm=0.1, soc_pct=50.0, cutoff_v=10.8, reconnect_v=11.5)
    # 6 W load for 1 hour consumes 6 Wh -> 50% down to ~0% and engages cutoff.
    for _ in range(60):
        res = bat.step(60.0, load_w=6.0, pv_charge_w=0.0)
    assert res["cutoff_active"] is True
    assert bat.soc_pct < 20.0

    # Solar recharge (10 W @ 90% eff = 9 W net) brings OCV above reconnect_v and releases cutoff.
    for _ in range(60):
        res = bat.step(60.0, load_w=0.0, pv_charge_w=10.0)
    assert res["cutoff_active"] is False
    assert bat.soc_pct > 50.0


def test_analog_channel_namur_faults_frozen_sensor_and_bouncing_switch():
    # 4-20 mA pressure transmitter (0..10 bar) across 250 Ohm shunt -> 1.0..5.0 V.
    ch = pm.AnalogChannel(eng_min=0.0, eng_max=10.0, v_at_min=1.0, v_at_max=5.0, full_scale_v=5.5, is_4_20ma=True, shunt_ohm=250.0, startup_grace_s=0.5)
    assert ch.read_volts(5.0, t_s=0.1) == 0.0  # startup grace
    v_mid = ch.read_volts(5.0, t_s=1.0)
    assert v_mid == pytest.approx(3.0)
    assert ch.is_namur_fault(v_mid) is None

    v_open = ch.read_volts(5.0, t_s=2.0, fault="open_wire")
    assert ch.is_namur_fault(v_open) == "failed_low"

    v_high = ch.read_volts(5.0, t_s=3.0, fault="failed_high")
    assert ch.is_namur_fault(v_high) == "failed_high"

    # Frozen sensor latches its first reading despite changing process value.
    v_frz1 = ch.read_volts(4.0, t_s=4.0, fault="frozen")
    v_frz2 = ch.read_volts(9.0, t_s=5.0, fault="frozen")
    assert v_frz1 == pytest.approx(v_frz2)

    # Bouncing switch oscillates inside bounce_duration_s then settles cleanly.
    sw = pm.BouncingSwitch(bounce_duration_s=0.08, bounce_period_s=0.02, initial_state=False)
    reads = [sw.read(True, t_s=round(1.0 + i * 0.02, 4)) for i in range(6)]
    assert reads[:4] == [False, True, False, True]
    assert reads[4:] == [True, True]
    assert sw.read(True, t_s=2.0, fault="stuck_low") is False
