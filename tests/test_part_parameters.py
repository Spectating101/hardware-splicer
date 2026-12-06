"""Part parameters: basis rules, what to measure, typed readings, and that no reading changes a check result."""
from __future__ import annotations

import json
import re
from pathlib import Path

import pytest

from hardware_splicer import engineering_toolbelt as tb
from hardware_splicer import part_parameters as pp
from hardware_splicer.part_substitution import evaluate_substitution

ROOT = Path(__file__).resolve().parents[1]
PITCH = {"key": "fan_mount_hole_pitch_mm", "value": 71.5, "unit": "mm", "instrument": "caliper", "tolerance": 0.2}


@pytest.fixture(autouse=True)
def _projects(tmp_path, monkeypatch):
    monkeypatch.setenv("HARDWARE_SPLICER_PROJECTS_ROOT", str(tmp_path / "projects"))


def test_every_unknown_finding_code_of_part_substitution_has_an_entry():
    source = (ROOT / "src/hardware_splicer/part_substitution.py").read_text()
    codes = set(re.findall(r'(?:findings\.add|issue)\("([a-z_]+)",\s*(?:"fail" if [^,]+ else )?"unknown"', source))
    assert len(codes) >= 20
    covered = {code for row in pp.table().values() for code in row["finding_codes"]}
    assert codes <= covered, sorted(codes - covered)


def test_table_rows_are_complete_and_ratings_are_never_measurable():
    for key, row in pp.table().items():
        assert row["ask"].endswith(".") and row["applies_to"] in ("part", "port"), key
        if row["measurable"]:
            assert row["instrument"] in pp.INSTRUMENTS and row["plausible_min"] < row["plausible_max"], key
        else:
            assert row["instrument"] in ("visual", "datasheet_or_declaration_required"), key
    for key in ("power_source_capacity_a", "passive_path_current_rating_a", "load_permitted_voltage_range_v",
                "signal_voltage_range_v", "signal_protocol", "battery_energy_wh"):
        assert not pp.table()[key]["measurable"], key
    assert "DO NOT MEASURE" in pp.table()["mains_and_primary_capacitor_probe"]["safety"]


def test_missing_assumed_and_unknown_parameters_are_asked_for_and_known_ones_are_not():
    fan = {"part_id": "fan", "parameters": {
        "fan_frame_size_mm": {"value": [80, 80, 25], "unit": "mm", "basis": "datasheet", "source": "hub label"},
        "fan_mount_hole_pitch_mm": {"value": 71.5, "unit": "mm", "basis": "assumed"},
        "part_mass_g": {"value": None, "unit": "g", "basis": "unknown"}}}
    res = pp.required_measurements([fan], ["fan_frame_size_mm", "fan_mount_hole_pitch_mm", "part_mass_g",
                                           "fan_supply_voltage_v", "torque_limit_nm"])
    asked = {(r["key"], r["why"]) for r in res["to_measure"]}
    assert asked == {("fan_mount_hole_pitch_mm", "assumed"), ("part_mass_g", "unknown")}
    assert res["to_measure"][0]["key"] == "fan_mount_hole_pitch_mm"  # could rule the part out, so it is asked first
    assert res["instruments"] == ["caliper", "scale"]
    looked_up = {r["key"]: r for r in res["to_look_up"]}
    assert set(looked_up) == {"fan_supply_voltage_v", "torque_limit_nm"}
    assert "no instruction" in looked_up["torque_limit_nm"]["ask"]
    assert any("5 V fans" in s for s in res["safety"])


def test_a_reading_is_recorded_with_its_instrument_and_the_input_part_is_left_alone():
    part = {"part_id": "fan", "parameters": {"fan_mount_hole_pitch_mm": {"value": 71.5, "unit": "mm", "basis": "assumed"}}}
    res = pp.apply_readings(part, [PITCH])
    record = res["part"]["parameters"]["fan_mount_hole_pitch_mm"]
    assert record == {"value": 71.5, "unit": "mm", "basis": "measured", "instrument": "caliper", "tolerance": 0.2,
                      "conditions": {}, "sample_count": 1}
    assert part["parameters"]["fan_mount_hole_pitch_mm"]["basis"] == "assumed"
    assert res["changed"] == ["fan_mount_hole_pitch_mm"] and len(res["changed_digest"]) == 64
    assert res["summary"]["counts"]["measured"] == 1 and res["summary"]["needs_clearing"] == []
    assert "not attested" in res["claim_boundary"]
    again = pp.apply_readings(res["part"], [PITCH])
    assert again["changed"] == [] and again["changed_digest"] is None


@pytest.mark.parametrize("change, message", [
    ({"unit": "cm"}, "no conversion"),
    ({"value": 715}, "outside the plausible"),
    ({"value": True}, "finite number"),
    ({"value": float("nan")}, "finite number"),
    ({"instrument": "ruler"}, "instrument must be caliper"),
    ({"instrument": None}, "instrument must be caliper"),
    ({"tolerance": None}, "tolerance"),
    ({"tolerance": -0.1}, "negative"),
    ({"sample_count": 0}, "sample_count"),
    ({"value": [71.5, 71.5]}, "finite number"),
])
def test_bad_readings_are_refused_not_corrected(change, message):
    with pytest.raises(ValueError, match=message):
        pp.apply_readings({"part_id": "fan"}, [{**PITCH, **change}])


def test_one_bad_reading_rejects_the_batch_and_duplicates_are_refused():
    mass = {"key": "part_mass_g", "value": 95.0, "unit": "g", "instrument": "scale", "tolerance": 1.0}
    with pytest.raises(ValueError, match="no reading was recorded.*outside the plausible"):
        pp.apply_readings({"part_id": "fan"}, [mass, {**PITCH, "value": 0.5}])
    with pytest.raises(ValueError, match="given twice"):
        pp.apply_readings({"part_id": "fan"}, [mass, mass])
    with pytest.raises(ValueError, match="no readings"):
        pp.apply_readings({"part_id": "fan"}, [])


def test_what_only_a_datasheet_gives_cannot_be_measured_but_can_be_cited():
    rating = {"key": "power_source_capacity_a", "port_id": "out", "value": 2.0, "unit": "A"}
    with pytest.raises(ValueError, match="hand instrument cannot give this"):
        pp.apply_readings({"part_id": "brick"}, [{**rating, "instrument": "multimeter", "tolerance": 0.1}])
    with pytest.raises(ValueError, match="must name its source"):
        pp.apply_readings({"part_id": "brick"}, [{**rating, "basis": "datasheet"}])
    with pytest.raises(ValueError, match="measured value only"):
        pp.apply_readings({"part_id": "brick"}, [{**rating, "basis": "given", "instrument": "multimeter"}])
    with pytest.raises(ValueError, match="port_id is required"):
        pp.apply_readings({"part_id": "brick"}, [{"key": "power_source_capacity_a", "value": 2.0, "unit": "A", "basis": "given"}])
    res = pp.apply_readings({"part_id": "brick"}, [{**rating, "basis": "datasheet", "source": "nameplate: 12 V 2 A"}])
    assert res["part"]["parameters"]["out.power_source_capacity_a"]["basis"] == "datasheet"
    named = pp.apply_readings({"part_id": "brick"}, [{"key": "signal_protocol", "port_id": "data", "value": "I2C",
                                                      "unit": "enum_id", "basis": "given"}])
    assert named["part"]["parameters"]["data.signal_protocol"]["value"] == "I2C"
    with pytest.raises(ValueError, match="no measurement is defined"):
        pp.apply_readings({"part_id": "x"}, [{"key": "torque_limit_nm", "value": 1.0, "unit": "N m",
                                              "instrument": "caliper", "tolerance": 0.1}])


def test_a_current_read_with_the_load_idle_is_not_accepted_as_demand_and_conditions_must_be_stated():
    current = {"key": "port_load_current_a", "port_id": "dc", "value": 0.4, "unit": "A", "instrument": "multimeter",
               "tolerance": 0.05}
    with pytest.raises(ValueError, match="must state supply_v, load_state"):
        pp.apply_readings({"part_id": "fan"}, [current])
    with pytest.raises(ValueError, match="load idle"):
        pp.apply_readings({"part_id": "fan"}, [{**current, "conditions": {"supply_v": 12.0, "load_state": "unloaded"}}])
    ok = pp.apply_readings({"part_id": "fan"}, [{**current, "conditions": {"supply_v": 12.0, "load_state": "worst_case_load"}}])
    assert ok["changed"] == ["dc.port_load_current_a"]
    with pytest.raises(ValueError, match=r"list of 2 numbers"):
        pp.apply_readings({"part_id": "psu"}, [{"key": "supply_voltage_range_v", "port_id": "out", "value": 12.0, "unit": "V",
                                               "instrument": "multimeter", "tolerance": 0.1,
                                               "conditions": {"load_state": "worst_case_load"}}])


def test_a_datasheet_or_measured_value_is_not_overwritten_unless_asked_and_then_it_is_kept():
    first = pp.apply_readings({"part_id": "fan"}, [PITCH])["part"]
    with pytest.raises(ValueError, match="already recorded as measured"):
        pp.apply_readings(first, [{**PITCH, "value": 72.0}])
    second = pp.apply_readings(first, [{**PITCH, "value": 72.0}], allow_override=True)["part"]
    record = second["parameters"]["fan_mount_hole_pitch_mm"]
    assert record["value"] == 72.0 and record["superseded"][0]["value"] == 71.5
    assumed = {"part_id": "fan", "parameters": {"fan_mount_hole_pitch_mm": {"value": 70, "unit": "mm", "basis": "assumed"}}}
    assert pp.apply_readings(assumed, [PITCH])["changed"] == ["fan_mount_hole_pitch_mm"]


def _report_with_unknowns():
    spec = json.loads((ROOT / "examples/part_substitution/telemetry-sensor-replacement.json").read_text())
    spec["candidate"].pop("dimensions_mm", None)
    spec["candidate"].pop("mount", None)
    return evaluate_substitution(spec)


def test_a_substitution_reports_unknowns_become_a_measurement_list_and_stay_unknown():
    report = _report_with_unknowns()
    unknown = {c["code"] for c in report["checks"] if c["status"] == "unknown"}
    assert "mechanical_envelope_unknown" in unknown
    before = json.dumps(report, sort_keys=True)
    res = pp.measurements_for_substitution(report)
    assert json.dumps(report, sort_keys=True) == before
    keys = {r["key"] for r in res["to_measure"]}
    assert "part_envelope_mm" in keys and res["uncovered_codes"] == []
    envelope = next(r for r in res["to_measure"] if r["key"] == "part_envelope_mm")
    assert envelope["finding_codes"] == ["mechanical_envelope_unknown"] and envelope["check_ids"]
    assert all(r["instrument"] in ("visual", "datasheet_or_declaration_required") for r in res["to_look_up"])
    assert pp.measurements_for_substitution({"checks": [{"code": "new_code", "status": "unknown"}]})["uncovered_codes"] == ["new_code"]


def test_toolbelt_records_readings_on_the_project_and_asks_only_for_what_is_still_open():
    pid = tb.call("hs_project_open", {"objective": "fan dock"})["result"]["project_id"]
    needs = ["fan_mount_hole_pitch_mm", "part_mass_g"]
    first = tb.call("hs_measurements_needed", {"project_id": pid, "parts": [{"part_id": "fan"}], "needs": needs})
    assert first["ok"] and [r["key"] for r in first["result"]["to_measure"]] == needs
    bad = tb.call("hs_record_readings", {"project_id": pid, "part_id": "fan", "readings": [{**PITCH, "unit": "cm"}]})
    assert not bad["ok"] and "no conversion" in bad["problems"][0]
    good = tb.call("hs_record_readings", {"project_id": pid, "part_id": "fan", "readings": [PITCH]})
    assert good["ok"] and good["result"]["changed"] == ["fan_mount_hole_pitch_mm"]
    assert "not attested" in good["claim_boundary"]
    second = tb.call("hs_measurements_needed", {"project_id": pid, "parts": [{"part_id": "fan"}], "needs": needs})
    assert [r["key"] for r in second["result"]["to_measure"]] == ["part_mass_g"]
    more = tb.call("hs_record_readings", {"project_id": pid, "part_id": "fan", "readings": [
        {"key": "part_mass_g", "value": 95.0, "unit": "g", "instrument": "scale", "tolerance": 1.0}]})
    assert more["result"]["summary"]["counts"]["measured"] == 2  # the earlier reading is replayed from the project
    assert not tb.call("hs_record_readings", {"part_id": "fan", "readings": [PITCH]})["ok"]


def test_a_recorded_reading_is_never_a_software_check_and_flags_earlier_checks_for_rerun():
    pid = tb.call("hs_project_open", {"objective": "rover"})["result"]["project_id"]
    tb.call("hs_project_record", {"project_id": pid, "kind": "research", "title": "prior art", "sources": ["https://example.org"]})
    sizing = tb.call("hs_size_rover_drive", {"project_id": pid, "mass_kg": 2, "wheel_mm": 65, "speed_m_s": 0.3, "slope_deg": 5})
    tb.call("hs_measurements_needed", {"project_id": pid, "parts": [{"part_id": "fan"}], "needs": ["part_mass_g"]})
    before = tb.call("hs_project_status", {"project_id": pid})["result"]
    assert before["recheck_after_readings"] == []
    tb.call("hs_record_readings", {"project_id": pid, "part_id": "fan", "readings": [PITCH]})
    after = tb.call("hs_project_status", {"project_id": pid})["result"]
    names = {row["check"] for row in after["software_checked"]}
    assert not any("readings" in name or "measurements" in name for name in names)
    assert [row["check"] for row in after["recheck_after_readings"]] == ["hs_size_rover_drive"]
    # The earlier result is flagged, not changed: it stays where it was.
    assert ({r["check"] for r in before["software_checked"]} == names) and (sizing["ok"] == ("hs_size_rover_drive" in names))
    tb.call("hs_size_rover_drive", {"project_id": pid, "mass_kg": 2, "wheel_mm": 65, "speed_m_s": 0.3, "slope_deg": 5})
    assert tb.call("hs_project_status", {"project_id": pid})["result"]["recheck_after_readings"] == []
