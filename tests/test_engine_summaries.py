"""Engine tools say what they found in their own terms, from the fields their payload carries."""
from __future__ import annotations

import pytest

from hardware_splicer import engine_summaries as es
from hardware_splicer import engineering_toolbelt as tb
from hardware_splicer import sdk_tools


def _row(name, module_id=None):
    return {"part_name": name, "module_id": module_id}


def test_catalog_and_module_tools_count_by_kind_and_name_items():
    builds = {"build_ids": ["a", "b", "c", "d", "e", "f"], "count": 6}
    assert es.summarize("hs_list_catalog_builds", builds) == "6 catalog builds: a, b, c, d and 2 more"
    mods = {"modules": [{"category": "sensor"}] * 3 + [{"category": "power"}] * 2 + [{"category": "mcu"}]}
    assert es.summarize("hs_modules_catalog", mods) == "6 modules: 3 sensor, 2 power, 1 mcu"
    pick = {"module_ids": ["esp32-devkit", "dht22"], "hints": ["x"]}
    assert es.summarize("hs_suggest_modules", pick) == "2 starter modules: esp32-devkit, dht22; 1 hints"


def test_salvage_planning_names_the_unresolved_parts_and_never_invents_a_verdict():
    plan = {"resolved_modules": [_row("Old phone"), _row("ESP32", "esp32-devkit")], "power_topology": "unresolved",
            "recommended_build_id": None, "verdict": None}
    out = es.summarize("hs_plan_salvage", plan)
    assert out == "1 of 2 parts matched to modules (unresolved: Old phone); power topology unresolved"
    assert "verdict" not in out
    res = es.summarize("hs_resolve_parts", {"resolved_modules": [_row("A", "m1"), _row("B", "m2")], "power_topology": "usb_5v"})
    assert res == "2 of 2 inventory rows resolved to modules; power topology usb_5v"


def test_intent_tools_report_questions_and_missing_evidence():
    clar = {"needs_clarification": True, "questions": [{"id": "power_source"}, {"id": "controller"}]}
    assert es.summarize("hs_clarify_hardware_intent", clar) == "2 clarifying questions before planning: power_source, controller"
    synth = {"candidate_id": "h_bridge", "result": "blocked", "missing_evidence": ["controller", "load", "current", "x"]}
    assert es.summarize("hs_plan_circuit_synthesis", synth) == (
        "candidate h_bridge: blocked; 4 items of evidence missing: controller, load, current and 1 more")
    built = {"candidate": synth, "compiled": False, "ok": False}
    assert es.summarize("hs_synthesize_circuit", built).endswith("; compiled: no")


def test_build_gates_report_the_payloads_own_flags_and_open_blockers():
    dq = {"build_id": "b1", "build_ready": True, "fabrication_ready": False, "kicad_drc_errors": 0,
          "kicad_drc_warnings": 6, "copper_tier": "cosmetic_preview", "violations": []}
    assert es.summarize("hs_design_quality", dq) == (
        "build b1; build ready: yes; fabrication ready: no; KiCad DRC 0 errors, 6 warnings; copper cosmetic_preview")
    bench = {"readiness": "bench_gates_open", "gate_count": 3, "closed_gate_count": 1, "critical_open_count": 2,
             "power_on_authorized": False}
    assert es.summarize("hs_splice_bench_status", bench) == (
        "bench bench_gates_open: 1 of 3 gates closed, 2 critical open; power-on authorized: no")
    pkg = {"gates": {"verdict": "BLOCKED", "blockers": ["compile_not_ready"]}, "artifacts": {"a": 1, "b": 2}}
    assert es.summarize("hs_render_project_package", pkg) == "project package BLOCKED, blocked by compile_not_ready; 2 artifacts written"
    ver = {"verified": 1, "total": 2, "rows": [{"build_id": "ok1", "ok": True, "kicad_drc_errors": 0},
                                              {"build_id": "bad", "ok": False, "kicad_drc_errors": 3}]}
    assert es.summarize("hs_verify_engine", ver) == "1 of 2 builds verified; failed: bad; 3 KiCad DRC errors across them"


def test_simulated_bench_readings_are_named_as_simulated():
    loop = {"authorization_outcome": "authorized", "drc_pass": True, "authority_gates_remaining": 0, "simulate_bench": True}
    out = es.summarize("hs_splice_golden_loop", loop)
    assert "simulated, not measured" in out and "authorization authorized" in out
    assert "simulated" not in es.summarize("hs_splice_golden_loop", {**loop, "simulate_bench": False})


def test_unfit_payloads_and_unknown_tools_fall_back_to_none():
    assert es.summarize("hs_compose", {"ok": False, "error": "no modules"}) is None  # the error text stays the summary
    assert es.summarize("hs_splice_build", {"ok": True}) is None
    assert es.summarize("hs_inspect_fab", {"summary": "x"}) is None  # keeps its own summary line
    assert es.summarize("hs_no_such_tool", {"count": 3}) is None
    assert es.summarize("hs_modules_catalog", ["not", "a", "dict"]) is None


def test_every_formatter_names_a_registered_engine_tool():
    assert set(es.FORMATTERS) <= set(sdk_tools.NAMES)


@pytest.mark.parametrize("name, args, expect", [
    ("hs_list_catalog_builds", {}, "catalog builds: "),
    ("hs_modules_catalog", {}, " modules: "),
    ("hs_suggest_modules", {"goal": "temperature logger with an OLED display"}, "starter modules: "),
])
def test_toolbelt_envelope_carries_the_specific_summary_for_offline_engine_tools(name, args, expect):
    env = tb.call(name, args)
    assert env["ok"] is True
    assert expect in env["summary"]
    assert "found" not in env["summary"]


def test_toolbelt_falls_back_to_the_generic_line_when_a_payload_does_not_fit(monkeypatch):
    monkeypatch.setattr(sdk_tools, "call", lambda name, args: {"items": [1, 2, 3]})
    env = tb.call("hs_modules_catalog", {})
    assert env["summary"] == "3 items"
