"""Standalone point-to-point wiring harness checks and the hs_harness_check tool."""
from __future__ import annotations

from copy import deepcopy
import json
from pathlib import Path

import pytest

from hardware_splicer import engineering_toolbelt as tb
from hardware_splicer import wiring_harness as wh
from hardware_splicer.objective_project import ObjectiveProject

ROOT = Path(__file__).resolve().parents[1]
RECEIVER_EXAMPLE = ROOT / "examples" / "wiring" / "hs3g_b_receiver.json"


@pytest.fixture(autouse=True)
def _projects(tmp_path, monkeypatch):
    monkeypatch.setenv("HARDWARE_SPLICER_PROJECTS_ROOT", str(tmp_path / "projects"))


def _clean_power_harness() -> dict:
    source = {
        "manufacturer": "Fixture",
        "mpn": "SUPPLY-5V",
        "pin_view": "terminal labels, front",
        "pins": [
            {"pin_id": "1", "label": "+5V", "role": "power_out", "reference_pin": "2",
             "voltage": {"minimum": "4.9", "maximum": "5.1"}, "current_a": "2"},
            {"pin_id": "2", "label": "GND", "role": "ground"},
        ],
    }
    load = {
        "manufacturer": "Fixture",
        "mpn": "LOAD-5V",
        "pin_view": "terminal labels, front",
        "pins": [
            {"pin_id": "1", "label": "VIN", "role": "power_in", "reference_pin": "2",
             "voltage": {"minimum": "4.75", "maximum": "5.25"}, "current_a": "0.5", "required": "yes"},
            {"pin_id": "2", "label": "GND", "role": "ground", "required": "yes"},
        ],
    }
    wire_contract = {
        "manufacturer": "Fixture",
        "mpn": "WIRE-22",
        "gauge_awg": 22,
        "ampacity_a": "1",
        "insulation_voltage_v": "30",
    }
    return {
        "description": "Clean two-endpoint power harness",
        "endpoints": [
            {"endpoint_id": "supply", "material_id": "supply", "contract": source},
            {"endpoint_id": "load", "material_id": "load", "contract": load},
        ],
        "wires": [
            {"wire_id": "positive", "material_id": "wire", "start": {"endpoint_id": "supply", "pin_id": "1"},
             "end": {"endpoint_id": "load", "pin_id": "1"}, "length_m": "0.2", "color": "RD",
             "contract": wire_contract},
            {"wire_id": "return", "material_id": "wire", "start": {"endpoint_id": "supply", "pin_id": "2"},
             "end": {"endpoint_id": "load", "pin_id": "2"}, "length_m": "0.2", "color": "BK",
             "contract": wire_contract},
        ],
    }


def test_bundled_receiver_example_runs_standalone_and_never_passes():
    spec = json.loads(RECEIVER_EXAMPLE.read_text(encoding="utf-8"))
    res = wh.assess_standalone(spec)
    assert res["schema"] == "hardware_splicer.harness_check.v1"
    assert res["status"] == res["report"]["status"] == "unresolved"
    assert res["status"] != "passes_declared_checks"
    assert res["report"]["construction_ready"] is False
    assert res["report"]["physical_authority_granted"] is False
    assert "fc_tx_to_receiver_rx" in res["cut_list_csv"]
    assert json.loads(res["wireviz_document"])["metadata"]["title"] == "DIGITAL REVIEW: unresolved"
    assert len(res["not_assessed"]) >= 4 and res["claim_boundary"]
    from_model = wh.assess_standalone(wh.HarnessSpecification.model_validate(spec))
    assert from_model["status"] == res["status"]


def test_clean_two_endpoint_harness_is_unresolved_and_names_missing_material_assessment():
    res = wh.assess_standalone(_clean_power_harness())
    assert res["status"] == "unresolved"
    assert res["status"] != "passes_declared_checks"
    assert res["report"]["summary"]["blocked_count"] == 0
    material_issues = [i for i in res["report"]["issues"] if i["code"] == "material_assessment_has_open_issues"]
    assert len(material_issues) == 4
    assert all("No material assessment exists" in i["material_issues"][0] for i in material_issues)
    assert all("harness's own declaration" in i["material_issues"][0] for i in material_issues)
    assert {i["code"] for i in res["report"]["issues"]} == {
        "material_assessment_has_open_issues", "contract_source_unbound"
    }


def test_standalone_downgrades_if_assess_harness_returns_passing_status(monkeypatch):
    def fake_assess(spec, material_lines, source_checks):
        return {
            "schema_version": "hardware_splicer.harness_check.v1",
            "status": "passes_declared_checks",
            "issues": [],
            "nets": [],
            "summary": {"endpoint_count": len(spec.endpoints), "wire_count": len(spec.wires),
                        "net_count": 0, "blocked_count": 0, "unresolved_count": 0},
        }

    monkeypatch.setattr(wh, "assess_harness", fake_assess)
    res = wh.assess_standalone(_clean_power_harness())
    assert res["status"] == "unresolved" and res["report"]["status"] == "unresolved"
    assert res["report"]["summary"]["unresolved_count"] == 1
    assert res["report"]["issues"][0]["code"] == "standalone_check_cannot_pass"
    assert "material assessment" in res["report"]["issues"][0]["reason"]


def test_shared_material_id_mismatch_is_caught_and_endpoint_wire_collision_raises():
    spec = _clean_power_harness()
    spec["wires"][1]["contract"] = {**spec["wires"][1]["contract"], "mpn": "OTHER-WIRE"}
    res = wh.assess_standalone(spec)
    assert res["status"] == "blocked"
    assert any(i["severity"] == "blocked" and i["code"] == "contract_material_identity_mismatch"
               and i["target"] == "return" for i in res["report"]["issues"])

    mixed = _clean_power_harness()
    mixed["wires"][0]["material_id"] = "supply"
    with pytest.raises(ValueError, match="endpoint.*wire"):
        wh.assess_standalone(mixed)


def test_source_binding_stays_unbound_with_standalone_reason():
    spec = _clean_power_harness()
    spec["endpoints"][0]["source"] = {
        "source_id": "src-1",
        "content_hash": "sha256:" + "a" * 64,
        "pointer": "/supply",
    }
    res = wh.assess_standalone(spec)
    assert res["status"] == "unresolved"
    supply_check = next(row for row in res["source_checks"] if row["target"] == "supply")
    assert supply_check["status"] == "unbound_declaration"
    assert "registered sources" in supply_check["reason"]
    supply_issue = next(i for i in res["report"]["issues"]
                        if i["code"] == "contract_source_unbound" and i["target"] == "supply")
    assert "registered sources" in supply_issue["reason"]


def test_supply_wired_to_ground_is_blocked_and_tool_envelope_is_not_ok():
    spec = _clean_power_harness()
    spec["wires"][0]["end"]["pin_id"] = "2"
    spec["wires"][1]["end"]["pin_id"] = "1"
    env = tb.call("hs_harness_check", {"specification": spec})
    assert not env["ok"]
    assert env["result"]["status"] == "blocked"
    assert any(i["severity"] == "blocked" and i["code"] == "incompatible_pin_roles"
               for i in env["result"]["report"]["issues"])
    assert any(p.startswith("blocked incompatible_pin_roles ") for p in env["problems"])
    assert env["claim_boundary"] == env["result"]["claim_boundary"]


def test_toolbelt_receiver_example_with_and_without_project_writes_files_and_stays_open(monkeypatch):
    monkeypatch.setenv("HARDWARE_SPLICER_WIREVIZ_EXECUTABLE", "/no-such-wireviz")
    standalone = tb.call("hs_harness_check", {"specification_file": "examples/wiring/hs3g_b_receiver.json"})
    assert not standalone["ok"]
    assert standalone["result"]["status"] == "unresolved"
    assert standalone["result"]["status"] != "passes_declared_checks"
    assert "files_in_project" not in standalone["result"]
    assert standalone["problems"]
    assert all(p.startswith(("blocked ", "unresolved ")) for p in standalone["problems"][:-1])
    assert standalone["problems"][-1] == "unresolved: materials and contract sources are not assessed by a standalone check"
    # What every standalone check carries is said once; the lines above it are this harness's own issues.
    assert len(standalone["problems"]) == 1 + len(standalone["result"]["harness_issues"]) == 14
    assert not any("material_assessment" in p or "contract_source_unbound" in p for p in standalone["problems"])

    pid = tb.call("hs_project_open", {"objective": "receiver harness review"})["result"]["project_id"]
    on_project = tb.call("hs_harness_check", {
        "project_id": pid,
        "specification_file": str(RECEIVER_EXAMPLE),
        "name": "rx_uart1",
    })
    assert not on_project["ok"]
    assert on_project["result"]["status"] == "unresolved"
    expected_files = [
        "artifacts/wiring/rx_uart1/harness.wireviz.yml",
        "artifacts/wiring/rx_uart1/harness_check.json",
        "artifacts/wiring/rx_uart1/harness_cut_list.csv",
    ]
    assert on_project["result"]["files_in_project"] == expected_files
    project = ObjectiveProject.load(pid)
    for rel in expected_files:
        assert (project.root / rel).is_file()
    wiring_dir = project.root / "artifacts" / "wiring" / "rx_uart1"
    assert (wiring_dir / "harness_cut_list.csv").read_text(encoding="utf-8") == on_project["result"]["cut_list_csv"]
    assert (wiring_dir / "harness.wireviz.yml").read_text(encoding="utf-8") == on_project["result"]["wireviz_document"]
    saved = json.loads((wiring_dir / "harness_check.json").read_text(encoding="utf-8"))
    assert saved["status"] == "unresolved"

    status = tb.call("hs_project_status", {"project_id": pid})["result"]
    assert any(row["check"] == "harness:rx_uart1" for row in status["open"])
    assert not any(row["check"] == "harness:rx_uart1" for row in status["software_checked"])


def test_toolbelt_rejects_both_or_neither_specification_and_bad_names():
    spec = _clean_power_harness()
    with pytest.raises(ValueError, match="exactly one"):
        tb._harness_check({"specification": spec, "specification_file": "examples/wiring/hs3g_b_receiver.json"}, None)
    with pytest.raises(ValueError, match="exactly one"):
        tb._harness_check({}, None)
    both = tb.call("hs_harness_check", {"specification": spec, "specification_file": "examples/wiring/hs3g_b_receiver.json"})
    neither = tb.call("hs_harness_check", {})
    assert not both["ok"] and "exactly one" in both["problems"][0]
    assert not neither["ok"] and "exactly one" in neither["problems"][0]
    for bad in ("../escape", "bad/name", "has space", "", "a" * 65):
        with pytest.raises(ValueError, match="name"):
            tb._harness_check({"specification": spec, "name": bad}, None)
        env = tb.call("hs_harness_check", {"specification": spec, "name": bad})
        assert not env["ok"] and "name" in env["problems"][0]


def test_toolbelt_caps_problems_at_40_lines_with_count_of_rest():
    pins = [{"pin_id": f"G{i}", "role": "ground"} for i in range(1, 46)]
    wire_contract = {"manufacturer": "Fixture", "mpn": "WIRE-UNKNOWN", "ampacity_a": "1", "insulation_voltage_v": "30"}
    spec = {
        "description": "Large ground bundle",
        "endpoints": [
            {"endpoint_id": "a", "material_id": "conn_a",
             "contract": {"manufacturer": "Fixture", "mpn": "CONN-25", "pin_view": "front", "pins": deepcopy(pins)}},
            {"endpoint_id": "b", "material_id": "conn_b",
             "contract": {"manufacturer": "Fixture", "mpn": "CONN-25", "pin_view": "front", "pins": deepcopy(pins)}},
        ],
        "wires": [
            {"wire_id": f"w{i}", "material_id": "wire", "start": {"endpoint_id": "a", "pin_id": f"G{i}"},
             "end": {"endpoint_id": "b", "pin_id": f"G{i}"}, "length_m": "0.1", "contract": wire_contract}
            for i in range(1, 46)
        ],
    }
    env = tb.call("hs_harness_check", {"specification": spec})
    total = sum(i["severity"] in ("blocked", "unresolved") for i in env["result"]["harness_issues"])
    assert total > 40
    assert len(env["problems"]) == 40
    assert str(total - 38) in env["problems"][-2] and "not assessed by a standalone check" in env["problems"][-1]


@pytest.mark.parametrize("first, second", [
    ({"manufacturer": "Fixture", "mpn": "C1"}, {"manufacturer": "Fixture", "mpn": "C1", "specification": "REV-B"}),
    ({"manufacturer": "Fixture", "mpn": "C1"}, {"manufacturer": "Other", "mpn": "C1"}),
])
def test_two_parts_under_one_material_id_are_blocked_in_either_order(first, second):
    for a, b in ((first, second), (second, first)):
        spec = _clean_power_harness()
        for endpoint, identity in zip(spec["endpoints"], (a, b)):
            endpoint["material_id"] = "conn"
            for field in ("manufacturer", "mpn", "specification"):
                endpoint["contract"].pop(field, None)
            endpoint["contract"].update(identity)
        res = wh.assess_standalone(spec)
        assert res["status"] == "blocked", (a, b)
        own = [i for i in res["harness_issues"] if i["code"] == "contract_material_identity_mismatch"]
        assert own and own[0]["severity"] == "blocked"
        assert res["report"]["summary"]["blocked_count"] >= 1


def test_a_specification_in_the_wrong_form_is_refused_in_a_line_per_fault():
    spec = _clean_power_harness()
    spec["endpoints"][0]["contract"]["pins"][0]["pin_id"] = "V+"
    spec["endpoints"][1]["contract"]["pins"][0]["voltage_v"] = {"minimum": "7", "maximum": "13"}
    env = tb.call("hs_harness_check", {"specification": spec})
    assert not env["ok"]
    text = env["problems"][0]
    assert "not in the expected form" in text and "endpoints.0.contract.pins.0.pin_id" in text and "(got 'V+')" in text
    assert "endpoints.1.contract.pins.0.voltage_v: Extra inputs are not permitted" in text
    assert "errors.pydantic.dev" not in text and "\n" not in text


def test_the_schema_tells_a_first_time_caller_the_shape():
    text = tb.TOOLS["hs_harness_check"].schema["properties"]["specification"]["description"]
    for phrase in ("pin_id", "power_out", "voltage?: {minimum, maximum}", "reference_pin", "length_m", "material_id",
                   "not V+", "examples/wiring/hs3g_b_receiver.json"):
        assert phrase in text, phrase

