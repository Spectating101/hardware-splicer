"""Tests for the multi-station salvage factory coordinator and cross-station safety cascades."""
from __future__ import annotations

from hardware_splicer.factory_coordinator import FactoryCoordinator, factory_summary, validate_dock_link


def test_dock_link_compatible_between_seed_homelab_and_fabricator():
    res = validate_dock_link()
    assert res["ok"] is True, res["failures"]
    assert len(res["checks"]) >= 4


def test_factory_summary_distinguishes_live_stations_and_planned_stations():
    summary = factory_summary()
    assert summary["total_stations"] == 5
    assert summary["simulated_stations"] == 2
    assert summary["dock"]["ok"] is True

    by_slug = {s["slug"]: s for s in summary["stations"]}
    assert by_slug["seed-homelab"]["status"] == "simulated_pass"
    assert by_slug["salvage-fabricator"]["status"] == "simulated_pass"
    for planned in ("electronics-test-bench", "vision-assembly-cell", "heavy-fab-rig"):
        assert by_slug[planned]["status"] == "planned"
        assert by_slug[planned]["ok"] is False

    boundary = summary["claim_boundary"].lower()
    assert "not assembled" in boundary or "not physically" in boundary or "planned" in boundary
    assert "ready" not in boundary
    assert "verified" not in boundary


def test_factory_coordinator_runs_recipes_and_records_manual_handoffs():
    for recipe in ("print_bracket", "mill_pcb_blank"):
        coord = FactoryCoordinator()
        res = coord.run_recipe(recipe)
        assert res["ok"] is True
        assert res["station1"]["bay1_compute"] is True
        assert res["station1"]["bay3_dock_24v"] is False
        assert res["station2"]["heater_on"] is False
        assert res["station2"]["spindle_on"] is False
        assert res["station2"]["mot_on"] is False
        assert len(res["handoffs"]) == 1


def test_factory_coordinator_cross_station_fault_cascades():
    # 1. Station 1 E-stop drops both Station 1 bays and Station 2 outputs and stays latched
    c_estop = FactoryCoordinator()
    r_estop = c_estop.run_recipe("print_bracket", inject_fault="station1_estop")
    assert r_estop["ok"] is True
    assert r_estop["station1"]["bay1_compute"] is False
    assert r_estop["station1"]["bay3_dock_24v"] is False
    assert r_estop["station2"]["mot_on"] is False
    assert r_estop["station2"]["heater_on"] is False
    assert r_estop["station2"]["fault"] == "upstream_estop"

    # 2. Station 2 thermal runaway sheds Bay 3 while keeping Station 1 Bay 1 compute alive
    c_therm = FactoryCoordinator()
    r_therm = c_therm.run_recipe("print_bracket", inject_fault="station2_thermal_runaway")
    assert r_therm["ok"] is True
    assert r_therm["station1"]["bay1_compute"] is True
    assert r_therm["station1"]["bay3_dock_24v"] is False
    assert r_therm["station2"]["heater_on"] is False
    assert r_therm["station2"]["fan_on"] is True
    assert r_therm["station2"]["fault"] == "thermal_runaway"

    # 3. Host watchdog freeze sheds Bay 3 + Station 2 toolhead while keeping Bay 1 compute alive
    c_wd = FactoryCoordinator()
    r_wd = c_wd.run_recipe("mill_pcb_blank", inject_fault="host_watchdog_timeout")
    assert r_wd["ok"] is True
    assert r_wd["station1"]["bay1_compute"] is True
    assert r_wd["station1"]["bay3_dock_24v"] is False
    assert r_wd["station2"]["spindle_on"] is False
    assert r_wd["station2"]["fan_on"] is True
    assert r_wd["station2"]["fault"] == "watchdog_timeout"
