"""Tests for the multi-station salvage factory coordinator linking Stations 1, 2, and 3."""
from __future__ import annotations

from hardware_splicer.factory_coordinator import FactoryCoordinator, factory_summary, validate_dock_link


def test_dock_links_compatible_for_station2_and_station3():
    res = validate_dock_link()
    assert res["ok"] is True, res["failures"]
    assert res["links"]["bay3_fabricator"]["ok"] is True
    assert res["links"]["bay2_testbench"]["ok"] is True
    assert len(res["checks"]) >= 8


def test_factory_summary_shows_three_simulated_and_two_planned_stations():
    summary = factory_summary()
    assert summary["total_stations"] == 5
    assert summary["simulated_stations"] == 3
    assert summary["dock"]["ok"] is True

    by_slug = {s["slug"]: s for s in summary["stations"]}
    for live in ("seed-homelab", "salvage-fabricator", "electronics-test-bench"):
        assert by_slug[live]["status"] == "simulated_pass"
        assert by_slug[live]["ok"] is True
    for planned in ("vision-assembly-cell", "heavy-fab-rig"):
        assert by_slug[planned]["status"] == "planned"
        assert by_slug[planned]["ok"] is False

    boundary = summary["claim_boundary"].lower()
    assert "not assembled" in boundary or "planned" in boundary
    assert "ready" not in boundary
    assert "verified" not in boundary


def test_factory_coordinator_runs_recipes_and_records_manual_handoffs():
    for recipe in ("print_bracket", "mill_pcb_blank", "build_and_test_pcb", "grade_salvage_part"):
        coord = FactoryCoordinator()
        res = coord.run_recipe(recipe)
        assert res["ok"] is True
        assert res["station1"]["bay1_compute"] is True
        assert res["station1"]["bay2_dut"] is False
        assert res["station1"]["bay3_dock_24v"] is False
        assert res["station2"]["heater_on"] is False
        assert res["station2"]["spindle_on"] is False
        assert res["station2"]["mot_on"] is False
        assert res["station3"]["heater_on"] is False
        assert res["station3"]["dut_on"] is False
        assert res["station3"]["load_on"] is False
        assert len(res["handoffs"]) == 1
        if recipe in ("build_and_test_pcb", "grade_salvage_part"):
            assert res["station3"]["last_grade"] == "PASS"


def test_factory_coordinator_cross_station_fault_cascades():
    c_estop = FactoryCoordinator()
    r_estop = c_estop.run_recipe("build_and_test_pcb", inject_fault="station1_estop")
    assert r_estop["ok"] is True
    assert r_estop["station1"]["bay1_compute"] is False
    assert r_estop["station2"]["fault"] == "upstream_estop"
    assert r_estop["station3"]["fault"] == "upstream_estop"

    c_therm = FactoryCoordinator()
    r_therm = c_therm.run_recipe("print_bracket", inject_fault="station2_thermal_runaway")
    assert r_therm["ok"] is True
    assert r_therm["station1"]["bay1_compute"] is True
    assert r_therm["station1"]["bay3_dock_24v"] is False
    assert r_therm["station2"]["fan_on"] is True
    assert r_therm["station2"]["fault"] == "thermal_runaway"

    c_short = FactoryCoordinator()
    r_short = c_short.run_recipe("grade_salvage_part", inject_fault="station3_dut_short")
    assert r_short["ok"] is True
    assert r_short["station1"]["bay1_compute"] is True
    assert r_short["station1"]["bay2_dut"] is False
    assert r_short["station3"]["dut_on"] is False
    assert r_short["station3"]["last_grade"] == "FAIL_OVERCURRENT"
    assert r_short["station3"]["fault"] == "dut_overcurrent"

    c_wd = FactoryCoordinator()
    r_wd = c_wd.run_recipe("build_and_test_pcb", inject_fault="host_watchdog_timeout")
    assert r_wd["ok"] is True
    assert r_wd["station1"]["bay1_compute"] is True
    assert r_wd["station1"]["bay2_dut"] is False
    assert r_wd["station1"]["bay3_dock_24v"] is False
    assert r_wd["station2"]["fault"] == "watchdog_timeout"
    assert r_wd["station3"]["fault"] == "watchdog_timeout"
