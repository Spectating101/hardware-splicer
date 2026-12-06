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
    # This one names its fields itself (assumed_dependencies), and they are asked for one by one.
    codes.discard("assumed_input_not_examined")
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
                                           "pwr.fan_supply_voltage_v", "torque_limit_nm"])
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
    again = tb.call("hs_record_readings", {"project_id": pid, "part_id": "fan", "readings": [PITCH]})
    assert again["ok"] and again["result"]["changed"] == []


def _sized(pid):
    return tb.call("hs_size_rover_drive", {"project_id": pid, "mass_kg": 2, "wheel_mm": 65, "speed_m_s": 0.3, "slope_deg": 5})


def test_a_reading_makes_earlier_checks_open_until_they_are_run_again():
    pid = tb.call("hs_project_open", {"objective": "rover"})["result"]["project_id"]
    tb.call("hs_project_record", {"project_id": pid, "kind": "research", "title": "prior art", "sources": ["https://example.org"]})
    assert _sized(pid)["ok"]
    tb.call("hs_measurements_needed", {"project_id": pid, "parts": [{"part_id": "fan"}], "needs": ["part_mass_g"]})
    before = tb.call("hs_project_status", {"project_id": pid})["result"]
    assert before["recheck_after_readings"] == []
    assert "hs_size_rover_drive" in {row["check"] for row in before["software_checked"]}
    recorded = tb.call("hs_record_readings", {"project_id": pid, "part_id": "fan", "readings": [PITCH]})
    assert recorded["result"]["stales"] == "every earlier check on the project"
    after = tb.call("hs_project_status", {"project_id": pid})["result"]
    assert not any("readings" in row["check"] or "measurements" in row["check"] or row["check"] == "hs_size_rover_drive"
                   for row in after["software_checked"])
    stale = next(row for row in after["open"] if row["check"] == "hs_size_rover_drive")
    assert stale["problems"][0].startswith("stale: ran at step")
    assert [row["check"] for row in after["recheck_after_readings"]] == ["hs_size_rover_drive"]
    assert _sized(pid)["ok"]
    final = tb.call("hs_project_status", {"project_id": pid})["result"]
    assert final["recheck_after_readings"] == []
    assert "hs_size_rover_drive" in {row["check"] for row in final["software_checked"]}


def test_readings_that_name_the_checks_they_affect_leave_the_others_alone():
    pid = tb.call("hs_project_open", {"objective": "rover"})["result"]["project_id"]
    tb.call("hs_project_record", {"project_id": pid, "kind": "research", "title": "prior art", "sources": ["https://example.org"]})
    _sized(pid)
    tb.call("hs_record_readings", {"project_id": pid, "part_id": "fan", "readings": [PITCH], "affects": ["adapter_bracket"]})
    status = tb.call("hs_project_status", {"project_id": pid})["result"]
    assert status["recheck_after_readings"] == []
    assert "hs_size_rover_drive" in {row["check"] for row in status["software_checked"]}
    mass = {"key": "part_mass_g", "value": 95.0, "unit": "g", "instrument": "scale", "tolerance": 1.0}
    tb.call("hs_record_readings", {"project_id": pid, "part_id": "fan", "readings": [mass], "affects": ["hs_size_rover_drive"]})
    status = tb.call("hs_project_status", {"project_id": pid})["result"]
    assert [row["check"] for row in status["recheck_after_readings"]] == ["hs_size_rover_drive"]
    bad = tb.call("hs_record_readings", {"project_id": pid, "part_id": "fan", "readings": [mass], "affects": "all"})
    assert not bad["ok"] and "affects must be a list" in bad["problems"][0]


def test_a_number_with_no_stated_basis_is_not_taken_as_known():
    fan = {"part_id": "fan", "parameters": {"part_mass_g": 95.0, "fan_mount_hole_pitch_mm": {"value": 71.5, "unit": "mm"}}}
    res = pp.required_measurements([fan], ["part_mass_g", "fan_mount_hole_pitch_mm"])
    assert {r["why"] for r in res["to_measure"]} == {"no basis stated"} and len(res["to_measure"]) == 2
    assert pp.summary(fan)["needs_clearing"] == ["fan_mount_hole_pitch_mm", "part_mass_g"]


def test_port_parameters_are_named_by_port_and_found_again():
    current = {"key": "port_load_current_a", "port_id": "dc", "value": 0.4, "unit": "A", "instrument": "multimeter",
               "tolerance": 0.05, "conditions": {"supply_v": 12.0, "load_state": "worst_case_load"}}
    part = pp.apply_readings({"part_id": "fan"}, [current])["part"]
    assert pp.required_measurements([part], ["dc.port_load_current_a"])["to_measure"] == []
    asked = pp.required_measurements([{"part_id": "fan"}], ["dc.port_load_current_a"])["to_measure"][0]
    assert asked["port_id"] == "dc" and asked["instrument"] == "multimeter" and asked["safety"]
    with pytest.raises(ValueError, match="belongs to a port"):
        pp.required_measurements([part], ["port_load_current_a"])
    with pytest.raises(ValueError, match="belongs to the part"):
        pp.required_measurements([part], ["dc.part_mass_g"])
    for bad in ("a.b", " ", 123, ""):
        with pytest.raises(ValueError, match="port_id"):
            pp.apply_readings({"part_id": "fan"}, [{**current, "port_id": bad}])
    with pytest.raises(ValueError, match="leave port_id out"):
        pp.apply_readings({"part_id": "fan"}, [{**PITCH, "port_id": "p1"}])
    for conditions in ([], "", {"supply_v": " ", "load_state": "stall"}, {"supply_v": True, "load_state": "stall"}):
        with pytest.raises(ValueError):
            pp.apply_readings({"part_id": "fan"}, [{**current, "conditions": conditions}])


def test_declared_values_are_checked_too():
    rating = {"key": "power_source_capacity_a", "port_id": "out", "unit": "A", "basis": "datasheet", "source": "label"}
    with pytest.raises(ValueError, match="finite number"):
        pp.apply_readings({"part_id": "brick"}, [{**rating, "value": "plenty"}])
    with pytest.raises(ValueError, match="outside the plausible"):
        pp.apply_readings({"part_id": "fan"}, [{"key": "fan_mount_hole_pitch_mm", "value": -500, "unit": "mm", "basis": "given"}])
    for value in (123, "", "  ", True):
        with pytest.raises(ValueError, match="give the name"):
            pp.apply_readings({"part_id": "x"}, [{"key": "signal_protocol", "port_id": "d", "value": value, "unit": "enum_id",
                                                  "basis": "given"}])
    with pytest.raises(ValueError, match="unit must be"):
        pp.check_record("part_mass_g", {"basis": "unknown", "unit": "kg"})
    with pytest.raises(ValueError, match="measured value only"):
        pp.check_record("part_mass_g", {"basis": "unknown", "instrument": "scale"})


def test_the_same_reading_again_changes_nothing_even_after_an_override():
    first = pp.apply_readings({"part_id": "fan"}, [PITCH])["part"]
    second = pp.apply_readings(first, [{**PITCH, "value": 72.0}], allow_override=True)["part"]
    again = pp.apply_readings(second, [{**PITCH, "value": 72.0}])
    assert again["changed"] == [] and again["part"] == second
    forced = pp.apply_readings(second, [{**PITCH, "value": 72.0}], allow_override=True)
    assert len(forced["part"]["parameters"]["fan_mount_hole_pitch_mm"]["superseded"]) == 1


def test_needs_are_not_silently_dropped():
    two = [{"part_id": "a"}, {"part_id": "b"}]
    res = pp.required_measurements(two, (key for key in ["part_mass_g"]))
    assert [(r["part_id"], r["key"]) for r in res["to_measure"]] == [("a", "part_mass_g"), ("b", "part_mass_g")]
    with pytest.raises(ValueError, match="parts that were not given: c"):
        pp.required_measurements(two, {"a": ["part_mass_g"], "c": ["part_mass_g"]})
    report = {"checks": [{"status": "unknown", "check_id": "c1"},
                         {"status": "unknown", "check_id": "c2", "code": "mechanical_envelope_unknown", "part_ids": ["psu"],
                          "port_id": "out"}]}
    res = pp.measurements_for_substitution(report)
    assert res["uncovered_codes"] == ["(no code on c1)"]
    assert all("port_id" not in row for row in res["to_measure"])  # an envelope belongs to the part, not to a port


def test_table_review_corrections_hold():
    table = pp.table()
    assert "lithium_cell_open_circuit_v" not in table and table["battery_pack_open_circuit_v"]["plausible_min"] == 0.0
    assert "same side of each hole" in table["mount_hole_pitch_mm"]["ask"]
    assert "shaft still" in table["dc_motor_winding_resistance_ohm"]["ask"]
    assert table["part_envelope_mm"]["instrument"] == "ruler"  # which a caliper may stand in for
    big = {"key": "part_envelope_mm", "value": [300.0, 200.0, 80.0], "unit": "mm", "tolerance": 1.0}
    for instrument in ("ruler", "caliper"):
        assert pp.apply_readings({"part_id": "case"}, [{**big, "instrument": instrument}])["changed"]
    plug = {"key": "barrel_plug_diameters_mm", "port_id": "dc", "value": [2.1, 5.5], "unit": "mm", "instrument": "caliper",
            "tolerance": 0.1}
    assert pp.apply_readings({"part_id": "brick"}, [plug])["changed"] == ["dc.barrel_plug_diameters_mm"]
    assert all(table[key]["safety"] for key in ("part_position_mm", "enclosure_available_space_mm"))


def test_bind_part_parameters_binds_mapped_fields_fills_missing_and_ignores_unmapped():
    spec = json.loads((ROOT / "examples/part_substitution/telemetry-sensor-replacement.json").read_text())
    spec["candidate"].pop("dimensions_mm")
    spec["candidate"].pop("mass_g", None)
    before = json.dumps(spec, sort_keys=True)

    cand = pp.apply_readings({"part_id": "candidate:theta.99"}, [
        {"key": "part_envelope_mm", "value": [30, 20, 8], "unit": "mm", "instrument": "caliper", "tolerance": 0.2},
        {"key": "part_mass_g", "value": 12.5, "unit": "g", "instrument": "scale", "tolerance": 0.5},
        {"key": "port_load_current_a", "port_id": "dc", "value": 0.08, "unit": "A", "instrument": "multimeter",
         "tolerance": 0.01, "conditions": {"supply_v": 5.0, "load_state": "worst_case_load"}},
        PITCH,  # unmapped in DEFAULT_SUBSTITUTION_FIELDS
    ])["part"]
    supply = pp.apply_readings({"part_id": "rail/42"}, [
        {"key": "supply_voltage_range_v", "port_id": "dc", "value": [4.9, 5.1], "unit": "V",
         "instrument": "multimeter", "tolerance": 0.05, "conditions": {"load_state": "worst_case_load"}},
    ])["part"]

    bound = pp.bind_part_parameters(spec, {"candidate:theta.99": cand, "rail/42": supply})
    assert json.dumps(spec, sort_keys=True) == before
    assert bound["candidate"]["dimensions_mm"] == [30.0, 20.0, 8.0]
    assert bound["candidate"]["mass_g"] == 12.5
    assert bound["candidate"]["parameter_basis"] == {
        "dimensions_mm": "measured",
        "mass_g": "measured",
        "dc.current_a": "measured",
    }
    assert bound["parts"][0]["parameter_basis"] == {"dc.voltage_range_v": "measured"}
    assert "parameter_basis" not in bound["parts"][1]
    assert pp.DEFAULT_SUBSTITUTION_FIELDS == {
        "part_envelope_mm": "dimensions_mm",
        "part_mass_g": "mass_g",
        "port_load_current_a": "current_a",
        "supply_voltage_range_v": "voltage_range_v",
    }


def test_bind_part_parameters_rejects_conflict_and_skips_wrong_shape_fill():
    spec = json.loads((ROOT / "examples/part_substitution/telemetry-sensor-replacement.json").read_text())
    conflict = {"part_id": "candidate:theta.99", "parameters": {
        "dc.port_load_current_a": {"value": 0.25, "unit": "A", "basis": "assumed"}}}
    with pytest.raises(ValueError, match=r"candidate:theta\.99.*dc\.current_a.*0\.08.*0\.25"):
        pp.bind_part_parameters(spec, {"candidate:theta.99": conflict})

    spec["candidate"]["dimensions_mm"] = None
    bad_shape = {"part_id": "candidate:theta.99", "parameters": {
        "part_envelope_mm": {"value": 30.0, "unit": "mm", "basis": "assumed"}}}
    bound = pp.bind_part_parameters(spec, {"candidate:theta.99": bad_shape})
    assert bound["candidate"]["dimensions_mm"] is None
    assert bound["candidate"]["parameter_basis"] == {"dimensions_mm": "assumed"}


def test_measurements_for_substitution_maps_assumed_dependencies_and_keeps_unknowns():
    report = {
        "checks": [
            {"check_id": "c1", "code": "enclosure_fit", "status": "unknown", "part_ids": ["node:south#7"],
             "on_the_numbers_given": "pass",
             "assumed_dependencies": ["node:south#7:dimensions_mm", "node:south#7:position_mm"]},
            {"check_id": "c2", "code": "supply_voltage_containment", "status": "unknown",
             "part_ids": ["rail/42", "node:south#7"], "on_the_numbers_given": "pass",
             "assumed_dependencies": ["rail/42:dc.voltage_range_v"]},
            {"check_id": "c3", "code": "connector_unknown", "status": "unknown", "part_ids": ["node:south#7"]},
        ]
    }
    res = pp.measurements_for_substitution(report)
    measured = {(r["part_id"], r["key"], r.get("port_id")) for r in res["to_measure"]}
    assert ("node:south#7", "part_envelope_mm", None) in measured
    assert ("rail/42", "supply_voltage_range_v", "dc") in measured
    assert ("node:south#7", "connector_pitch_mm", None) in measured
    pos = next(r for r in res["to_look_up"] if r["part_id"] == "node:south#7" and r["key"] == "position_mm")
    assert "no instruction" in pos["ask"]
    assert res["uncovered_codes"] == []


def test_a_listed_figure_for_a_salvaged_or_off_brand_part_is_returned_for_checking_on_the_unit():
    shaft = {"motor_shaft_diameter_mm": {"value": 6.0, "unit": "mm", "basis": "datasheet", "source": "seller listing"},
             "motor_shaft_flat_thickness_mm": {"value": 5.4, "unit": "mm", "basis": "given"},
             "stepper_step_angle_deg": {"value": 1.8, "unit": "deg", "basis": "datasheet", "source": "listing"}}
    needs = list(shaft)
    off_brand = pp.required_measurements([{"part_id": "motor", "origin": "off-brand", "parameters": shaft}], needs)
    assert off_brand["to_measure"] == [] and off_brand["instruments"] == []
    verify = {row["key"]: row for row in off_brand["to_verify"]}
    assert set(verify) == {"motor_shaft_diameter_mm", "motor_shaft_flat_thickness_mm"}  # the step angle cannot be measured
    assert "check it on this unit" in verify["motor_shaft_diameter_mm"]["why"]
    assert verify["motor_shaft_diameter_mm"]["stated"] == {"value": 6.0, "source": "seller listing"}
    assert verify["motor_shaft_diameter_mm"]["instrument"] == "caliper"
    for origin in ("new", None):
        assert pp.required_measurements([{"part_id": "motor", "origin": origin, "parameters": shaft}], needs)["to_verify"] == []
    measured = pp.apply_readings({"part_id": "motor", "origin": "salvaged", "parameters": shaft}, [
        {"key": "motor_shaft_diameter_mm", "value": 5.98, "unit": "mm", "instrument": "caliper", "tolerance": 0.02}],
        allow_override=True)["part"]
    left = pp.required_measurements([measured], needs)["to_verify"]
    assert [row["key"] for row in left] == ["motor_shaft_flat_thickness_mm"]
    env = tb.call("hs_measurements_needed", {"parts": [{"part_id": "motor", "origin": "salvaged", "parameters": shaft}], "needs": needs})
    assert "2 listed figures to check on the unit" in env["summary"]


def test_entries_the_replay_showed_were_missing_are_there():
    table = pp.table()
    for key in ("duct_outside_diameter_mm", "duct_inside_diameter_mm", "bore_diameter_mm", "hole_depth_mm",
                "hex_across_flats_mm", "shaft_protrusion_mm", "printed_test_hole_mm", "printed_length_check_mm"):
        assert table[key]["measurable"] and table[key]["note"], key
    assert "name, not a dimension" in table["duct_outside_diameter_mm"]["note"]
    duct = pp.apply_readings({"part_id": "duct"}, [{"key": "duct_outside_diameter_mm", "value": [100.4, 103.0], "unit": "mm",
                                                    "instrument": "ruler", "tolerance": 1.0}])
    assert duct["changed"] == ["duct_outside_diameter_mm"]
    with pytest.raises(ValueError, match="must state drawn_mm"):
        pp.apply_readings({"part_id": "plate"}, [{"key": "printed_length_check_mm", "value": 308.2, "unit": "mm",
                                                  "instrument": "ruler", "tolerance": 0.3}])

