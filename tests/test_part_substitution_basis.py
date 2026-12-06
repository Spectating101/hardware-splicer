"""Parameter-basis propagation in part substitution and binding from part_parameters."""
from copy import deepcopy
import json
from pathlib import Path

import pytest

from hardware_splicer.part_parameters import (
    apply_readings,
    bind_part_parameters,
    measurements_for_substitution,
)
from hardware_splicer.part_substitution import evaluate_substitution


EXAMPLES = Path(__file__).resolve().parents[1] / "examples/part_substitution"
BASIS_ROW_KEYS = {"depends_on", "weakest_basis", "assumed_dependencies", "on_the_numbers_given"}


def spec():
    return json.loads((EXAMPLES / "telemetry-sensor-replacement.json").read_text())


def check(report, code, *, part_id=None, scenario_id=None):
    for row in report["checks"]:
        if row["code"] != code:
            continue
        if part_id is not None and part_id not in row["part_ids"]:
            continue
        if scenario_id is not None and row.get("scenario_id") != scenario_id:
            continue
        return row
    raise AssertionError(f"no check {code!r} found for part_id={part_id!r}, scenario_id={scenario_id!r}")


@pytest.mark.parametrize("entry", json.loads((EXAMPLES / "fixture-index.json").read_text())["examples"],
                         ids=lambda entry: entry["file"])
def test_bundled_examples_without_parameter_basis_are_identical_and_have_no_new_keys(entry):
    raw = json.loads((EXAMPLES / entry["file"]).read_text())
    with_empty = deepcopy(raw)
    for part in with_empty["parts"]:
        part["parameter_basis"] = {}
    with_empty["candidate"]["parameter_basis"] = {}
    report = evaluate_substitution(raw)
    report_empty = evaluate_substitution(with_empty)
    assert report == report_empty
    assert json.dumps(report, sort_keys=True) == json.dumps(report_empty, sort_keys=True)
    assert report["status"] == entry["expected_status"]
    for row in report["checks"]:
        assert not (BASIS_ROW_KEYS & set(row)), row


def test_assumed_dimension_turns_fit_check_unknown_and_blocks_overall_pass():
    value = spec()
    value["candidate"]["parameter_basis"] = {"dimensions_mm": "assumed"}
    report = evaluate_substitution(value)
    fit = check(report, "enclosure_fit", part_id="node:south#7")
    assert fit["status"] == "unknown"
    assert fit["on_the_numbers_given"] == "pass"
    assert fit["weakest_basis"] == "assumed"
    assert fit["depends_on"] == ["node:south#7:dimensions_mm", "node:south#7:position_mm"]
    assert fit["assumed_dependencies"] == ["node:south#7:dimensions_mm"]
    assert fit["message"].startswith("Depends on assumed node:south#7:dimensions_mm; on the numbers given: ")
    assert report["status"] == "unresolved"
    assert report["direct_replacement_within_declared_scope"] is False
    assert fit in report["unresolved"]
    # Unrelated parts without basis entries get no new keys on their rows.
    unrelated = check(report, "enclosure_fit", part_id="rail/42")
    assert unrelated["status"] == "pass"
    assert not (BASIS_ROW_KEYS & set(unrelated))


def test_unknown_basis_entry_also_holds_back_passing_check():
    value = spec()
    value["candidate"]["parameter_basis"] = {"dimensions_mm": "unknown"}
    report = evaluate_substitution(value)
    fit = check(report, "enclosure_fit", part_id="node:south#7")
    assert fit["status"] == "unknown"
    assert fit["on_the_numbers_given"] == "pass"
    assert fit["weakest_basis"] == "unknown"
    assert fit["assumed_dependencies"] == ["node:south#7:dimensions_mm"]
    assert fit["message"].startswith("Depends on assumed node:south#7:dimensions_mm; on the numbers given: ")
    assert report["status"] == "unresolved"


@pytest.mark.parametrize("basis", ["measured", "datasheet"])
def test_measured_or_datasheet_dimension_leaves_pass_and_records_weakest_basis(basis):
    value = spec()
    value["candidate"]["parameter_basis"] = {"dimensions_mm": basis}
    report = evaluate_substitution(value)
    fit = check(report, "enclosure_fit", part_id="node:south#7")
    assert fit["status"] == "pass"
    assert "on_the_numbers_given" not in fit
    # position_mm carries no explicit entry, so it counts as "given".
    assert fit["weakest_basis"] == "given"
    assert fit["assumed_dependencies"] == []
    assert report["status"] == "passes_declared_checks"

    both = spec()
    both["candidate"]["parameter_basis"] = {"dimensions_mm": basis}
    both["parts"][1]["parameter_basis"] = {"position_mm": basis}
    report_both = evaluate_substitution(both)
    fit_both = check(report_both, "enclosure_fit", part_id="node:south#7")
    assert fit_both["status"] == "pass"
    assert "on_the_numbers_given" not in fit_both
    assert fit_both["weakest_basis"] == basis
    assert fit_both["assumed_dependencies"] == []
    assert report_both["status"] == "passes_declared_checks"


def test_failing_check_stays_fail_with_assumed_dependency():
    value = spec()
    value["candidate"]["dimensions_mm"] = [200, 20, 8]
    value["candidate"]["parameter_basis"] = {"dimensions_mm": "assumed"}
    report = evaluate_substitution(value)
    fit = check(report, "enclosure_fit", part_id="node:south#7")
    assert fit["status"] == "fail"
    assert "on_the_numbers_given" not in fit
    assert not fit["message"].startswith("Depends on assumed")
    assert fit["weakest_basis"] == "assumed"
    assert fit["assumed_dependencies"] == ["node:south#7:dimensions_mm"]
    assert report["status"] == "blocked"


def test_existing_unknown_check_is_unchanged_by_assumed_dependency():
    value = spec()
    value["candidate"]["dimensions_mm"] = None
    value["candidate"]["parameter_basis"] = {"dimensions_mm": "assumed"}
    report = evaluate_substitution(value)
    env = check(report, "mechanical_envelope_unknown", part_id="node:south#7")
    assert env["status"] == "unknown"
    assert "on_the_numbers_given" not in env
    assert not env["message"].startswith("Depends on assumed")
    assert env["weakest_basis"] == "assumed"
    assert env["assumed_dependencies"] == ["node:south#7:dimensions_mm"]


@pytest.mark.parametrize("bad_key", [
    "no_such_field",
    "dc.no_such_field",
    "missing_port.current_a",
    "parameter_basis",
    "ports",
    "dc.port_id",
    "",
])
def test_bad_parameter_basis_key_raises_naming_the_key(bad_key):
    value = spec()
    value["candidate"]["parameter_basis"] = {bad_key: "assumed"}
    with pytest.raises(ValueError) as exc_info:
        evaluate_substitution(value)
    assert repr(bad_key) in str(exc_info.value)

    assembly = spec()
    assembly["parts"][0]["parameter_basis"] = {bad_key: "assumed"}
    with pytest.raises(ValueError) as exc_info:
        evaluate_substitution(assembly)
    assert repr(bad_key) in str(exc_info.value)


def test_bad_parameter_basis_literal_raises():
    value = spec()
    value["candidate"]["parameter_basis"] = {"dimensions_mm": "guessed"}
    with pytest.raises(ValueError):
        evaluate_substitution(value)


def test_specification_sha256_changes_when_parameter_basis_changes():
    base = spec()
    assumed = deepcopy(base)
    assumed["candidate"]["parameter_basis"] = {"dimensions_mm": "assumed"}
    measured = deepcopy(base)
    measured["candidate"]["parameter_basis"] = {"dimensions_mm": "measured"}
    hashes = {
        evaluate_substitution(base)["specification_sha256"],
        evaluate_substitution(assumed)["specification_sha256"],
        evaluate_substitution(measured)["specification_sha256"],
    }
    assert len(hashes) == 3


def test_electrical_and_mount_assumed_dependencies_and_structural_exclusions():
    # Power current budget + shared supply budget
    current_spec = spec()
    current_spec["candidate"]["parameter_basis"] = {"dc.current_a": "assumed"}
    current_report = evaluate_substitution(current_spec)
    assert current_report["status"] == "unresolved"
    budget = check(current_report, "power_current_budget", scenario_id="declared")
    assert budget["status"] == "unknown" and budget["on_the_numbers_given"] == "pass"
    assert budget["assumed_dependencies"] == ["node:south#7:dc.current_a"]
    shared = check(current_report, "shared_supply_budget", scenario_id="declared")
    assert shared["status"] == "unknown" and shared["on_the_numbers_given"] == "pass"
    assert shared["assumed_dependencies"] == ["node:south#7:dc.current_a"]

    # Supply voltage containment
    voltage_spec = spec()
    voltage_spec["parts"][0]["parameter_basis"] = {"dc.voltage_range_v": "assumed"}
    voltage_report = evaluate_substitution(voltage_spec)
    assert voltage_report["status"] == "unresolved"
    vc = check(voltage_report, "supply_voltage_containment", part_id="node:south#7", scenario_id="declared")
    assert vc["status"] == "unknown" and vc["on_the_numbers_given"] == "pass"
    assert vc["assumed_dependencies"] == ["rail/42:dc.voltage_range_v"]

    # Signal voltage containment
    sig_spec = spec()
    sig_spec["candidate"]["parameter_basis"] = {"serial.voltage_range_v": "assumed"}
    sig_report = evaluate_substitution(sig_spec)
    assert sig_report["status"] == "unresolved"
    sc = check(sig_report, "signal_voltage_containment", part_id="node:south#7")
    assert sc["status"] == "unknown" and sc["on_the_numbers_given"] == "pass"
    assert sc["assumed_dependencies"] == ["node:south#7:serial.voltage_range_v"]

    # Mount pattern (assumed on original part)
    mount_spec = spec()
    mount_spec["parts"][1]["parameter_basis"] = {"mount": "assumed"}
    mount_report = evaluate_substitution(mount_spec)
    assert mount_report["status"] == "unresolved"
    mp = check(mount_report, "mount_pattern", part_id="node:south#7")
    assert mp["status"] == "unknown" and mp["on_the_numbers_given"] == "pass"
    assert mp["assumed_dependencies"] == ["node:south#7:mount"]

    # Purely structural finding gets no invented dependencies
    missing_port = spec()
    missing_port["candidate"]["ports"] = [missing_port["candidate"]["ports"][1]]
    missing_port["candidate"]["parameter_basis"] = {"dimensions_mm": "assumed"}
    mp_report = evaluate_substitution(missing_port)
    structural = check(mp_report, "replacement_port_missing")
    assert not (BASIS_ROW_KEYS & set(structural))


def test_bind_part_parameters_carries_measured_envelope_to_evaluator():
    value = spec()
    value["parts"][1]["parameter_basis"] = {"position_mm": "measured"}
    value["candidate"]["parameter_basis"] = {"dimensions_mm": "assumed"}
    before_spec = deepcopy(value)
    before_report = evaluate_substitution(value)
    assert check(before_report, "enclosure_fit", part_id="node:south#7")["status"] == "unknown"

    measured = apply_readings(
        {"part_id": "candidate:theta.99"},
        [{"key": "part_envelope_mm", "value": [30, 20, 8], "unit": "mm", "instrument": "caliper", "tolerance": 0.2}],
    )["part"]
    bound = bind_part_parameters(value, {"candidate:theta.99": measured})
    assert value == before_spec
    assert bound["candidate"]["parameter_basis"]["dimensions_mm"] == "measured"

    after_report = evaluate_substitution(bound)
    fit = check(after_report, "enclosure_fit", part_id="node:south#7")
    assert fit["status"] == "pass"
    assert fit["weakest_basis"] == "measured"
    assert fit["assumed_dependencies"] == []
    assert after_report["status"] == "passes_declared_checks"


def test_bind_part_parameters_refuses_conflicting_value():
    value = spec()
    before = deepcopy(value)
    measured = apply_readings(
        {"part_id": "candidate:theta.99"},
        [{"key": "part_envelope_mm", "value": [31, 20, 8], "unit": "mm", "instrument": "caliper", "tolerance": 0.2}],
    )["part"]
    with pytest.raises(ValueError) as exc_info:
        bind_part_parameters(value, {"candidate:theta.99": measured})
    msg = str(exc_info.value)
    assert "candidate:theta.99" in msg
    assert "dimensions_mm" in msg
    assert "[30, 20, 8]" in msg
    assert "[31.0, 20.0, 8.0]" in msg
    assert value == before


def test_measurements_for_substitution_lists_assumed_dependencies():
    value = spec()
    value["candidate"]["parameter_basis"] = {
        "dimensions_mm": "assumed",
        "dc.current_a": "assumed",
        "mount": "assumed",
    }
    report = evaluate_substitution(value)
    reqs = measurements_for_substitution(report)
    to_measure = {(row["part_id"], row["key"], row.get("port_id")) for row in reqs["to_measure"]}
    assert ("node:south#7", "part_envelope_mm", None) in to_measure
    assert ("node:south#7", "port_load_current_a", "dc") in to_measure
    mount = next(row for row in reqs["to_look_up"] if row["part_id"] == "node:south#7" and row["key"] == "mount")
    assert "no instruction" in mount["ask"]
    assert reqs["uncovered_codes"] == []


def _candidate_port(value, port_id):
    return next(row for row in value["candidate"]["ports"] if row["port_id"] == port_id)


def test_an_assumed_field_that_no_check_names_still_stands_in_the_way_of_a_pass():
    assert evaluate_substitution(spec())["status"] == "passes_declared_checks"
    port_id = spec()["candidate"]["ports"][0]["port_id"]
    for key in (f"{port_id}.direction", f"{port_id}.kind", "manufacturer", "mpn", "mass_g"):
        value = spec()
        value["candidate"]["parameter_basis"] = {key: "assumed"}
        report = evaluate_substitution(value)
        assert report["status"] == "unresolved", key
        named = [name for row in report["checks"] for name in row.get("assumed_dependencies", [])]
        assert any(name.endswith(":" + key) for name in named), key
    value = spec()
    value["candidate"]["parameter_basis"] = {f"{port_id}.direction": "measured", "mass_g": "datasheet"}
    report = evaluate_substitution(value)
    assert report["status"] == "passes_declared_checks"
    assert not any(row["code"] == "assumed_input_not_examined" for row in report["checks"])


def test_a_rail_whose_check_is_held_at_unknown_does_not_read_pass_in_the_scenario():
    value = spec()
    power = [(part, port) for part in [*value["parts"], value["candidate"]] for port in part["ports"]
             if port.get("kind") == "power" and port.get("current_a") is not None]
    assert power, "the example needs a power port with a declared current"
    for part, port in power:
        part.setdefault("parameter_basis", {})[f"{port['port_id']}.current_a"] = "assumed"
    report = evaluate_substitution(value)
    held = [row for row in report["checks"] if row["code"] == "power_current_budget" and row["status"] == "unknown"]
    assert held and all(row["on_the_numbers_given"] == "pass" for row in held)
    rails = [rail for scenario in report["scenarios"] for rail in scenario["after"]["rails"]]
    assert rails and not any(rail["status"] == "pass" for rail in rails if rail.get("current_a") is not None)


def test_the_position_and_its_basis_are_the_originals_and_a_one_sided_basis_is_not_overstated():
    value = spec()
    value["candidate"]["position_mm"] = [0.0, 0.0, 0.0]  # ignored: the replacement sits where the original sat
    value["candidate"]["parameter_basis"] = {"position_mm": "assumed"}
    report = evaluate_substitution(value)
    assert report["status"] == "passes_declared_checks"
    assert not any("position_mm" in name for row in report["checks"] for name in row.get("assumed_dependencies", []))
    value = spec()
    target = next(part for part in value["parts"] if part["part_id"] == value["replace_part_id"])
    target["parameter_basis"] = {"position_mm": "assumed"}
    report = evaluate_substitution(value)
    fit = [row for row in report["checks"] if row["code"] in ("enclosure_fit", "envelope_collision")
           and target["part_id"] in row["part_ids"]]
    assert fit and all(row["status"] == "unknown" and any("position_mm" in n for n in row["assumed_dependencies"])
                       for row in fit if row.get("on_the_numbers_given") == "pass")
    assert report["status"] == "unresolved"
    value = spec()
    assert value["candidate"].get("mount") is not None
    value["candidate"]["parameter_basis"] = {"mount": "datasheet"}
    mount = check(evaluate_substitution(value), "mount_pattern")
    assert mount["weakest_basis"] == "given"  # the original's pattern states no basis
    value = spec()
    value["candidate"]["parameter_basis"] = {"functions": "datasheet"}
    assert check(evaluate_substitution(value), "required_functions")["weakest_basis"] == "given"


@pytest.mark.parametrize("key", ["source", "name"])
def test_a_label_or_a_provenance_binding_takes_no_basis(key):
    value = spec()
    value["candidate"]["parameter_basis"] = {key: "assumed"}
    with pytest.raises(ValueError, match="does not name a real field"):
        evaluate_substitution(value)


# Digests taken from the code as it stood before parameter_basis existed (main at ace498a5): the specification digest
# stored with every report, and a digest of the whole report. A specification that states no basis must keep both.
BEFORE_THE_FIELD_EXISTED = {
    "cyberdeck-controller-replacement.json": [
        "sha256:85bd0967a1bdcaa94aabcc7fef99711bb02024b951eee300285883fc0db0c7db",
        "4cc27c3adc0db869f22900ff9255adab7c081d78a88a7612e13a895122f59983"
    ],
    "cyberdeck-display-replacement.json": [
        "sha256:a4efacc6b1b9f14ad4f195c133e915b2eef7d3f379d1f7045b4b1faa9d73cf89",
        "7875d851b2dc22c73ca3f510e9196d5203c381a970f81a773340d26114630f38"
    ],
    "cyberdeck-power-replacement.json": [
        "sha256:c6076684dcf2d0036b5127fb151281c8fdc950507f9a88063099647fa944178a",
        "6c5cdbdddb9d4598265288e092013710c8f95fe95bb12455dd29df396a8afa62"
    ],
    "telemetry-sensor-replacement.json": [
        "sha256:2128607ef8638f44b69c43996fa0c9a298bee23ce6a44f5f9231ed1ceb856673",
        "6be9b682626da59648a5b84f6ec97c5b2129b1e7a06e53aa099b704eabca6cef"
    ],
    "unidentified-donor.json": [
        "sha256:38e0748826e9d5967657d6f1a39ecdedbfb579e860e84bff6b0312bf8515b9fc",
        "507b6d1dd82d3900769da0d1bd93a45e26252633ffa4d41f95ad8bdfe02cec96"
    ]
}


@pytest.mark.parametrize("name", sorted(BEFORE_THE_FIELD_EXISTED))
def test_a_specification_without_basis_keeps_the_digests_it_had_before_the_field_existed(name):
    import hashlib

    path = Path(__file__).resolve().parents[1] / "examples/part_substitution" / name
    report = evaluate_substitution(json.loads(path.read_text()))
    whole = hashlib.sha256(json.dumps(report, sort_keys=True, default=str).encode()).hexdigest()
    assert [report["specification_sha256"], whole] == BEFORE_THE_FIELD_EXISTED[name]
    assert "parameter_basis" not in json.dumps(report)

