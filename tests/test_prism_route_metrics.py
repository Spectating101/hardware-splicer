from __future__ import annotations

import json
from pathlib import Path
import pytest

from hardware_splicer import prism_route_metrics as prm

ROOT = Path(__file__).resolve().parents[1]


def test_analyze_route_metrics_flags_usb_diff_skew_and_missing_stackup():
    route_metrics = {
        "schema": "prism.route_metrics.a0",
        "nets": [
            {"netName": "/USB_DP", "routeLengthNm": 46854742, "viaCount": 2, "usedLayers": ["B.Cu", "F.Cu"]},
            {"netName": "/USB_DM", "routeLengthNm": 21694673, "viaCount": 3, "usedLayers": ["B.Cu", "F.Cu"]},
            {"netName": "/VIN_12V", "routeLengthNm": 75136337, "viaCount": 0, "usedLayers": ["F.Cu"]},
            {"netName": "/ETH_TX_P", "routeLengthNm": 18200000, "viaCount": 1, "usedLayers": ["F.Cu"]},
            {"netName": "/ETH_TX_N", "routeLengthNm": 18500000, "viaCount": 1, "usedLayers": ["F.Cu"]},
        ],
    }
    stackup = {
        "schema": "prism.stackup.a0",
        "present": False,
        "boardThicknessNm": 1600000,
        "copperLayers": ["F.Cu", "B.Cu"],
        "viaSpans": [{"viaType": "through", "startLayer": "F.Cu", "stopLayer": "B.Cu", "count": 7}],
    }

    res = prm.analyze_route_metrics(route_metrics, stackup, max_diff_skew_mm=5.0)
    assert res["schema_version"] == prm.SCHEMA
    assert res["authority"] == "evidence_only"
    assert res["summary"]["nets_count"] == 5
    assert res["summary"]["total_vias"] == 7
    assert res["summary"]["differential_pairs_checked"] == 2
    assert res["summary"]["skew_warnings"] == 1

    by_pair = {p["pair"]: p for p in res["differential_pairs"]}
    assert by_pair["USB"]["skew_mm"] == 25.16
    assert by_pair["USB"]["via_delta"] == 1
    assert by_pair["USB"]["exceeds_skew_limit"] is True
    assert by_pair["ETH_TX"]["skew_mm"] == 0.3
    assert by_pair["ETH_TX"]["exceeds_skew_limit"] is False

    rules = {f["rule"] for f in res["findings"]}
    assert "diff_pair_length_skew" in rules
    assert "missing_explicit_stackup" in rules


def test_config_fails_closed_when_prism_binary_missing(monkeypatch):
    monkeypatch.setenv("HARDWARE_SPLICER_PRISM_BIN", "/nonexistent/prism-kicad-missing")
    with pytest.raises(prm.PrismMetricsError):
        prm.config()


def test_benchmark_and_feedback_records_exist_and_validate():
    bench = json.loads((ROOT / "examples/kicad_prism_benchmark/prism_vs_hs_bus_a_20261201.json").read_text(encoding="utf-8"))
    assert bench["schema"] == "hardware_splicer.kicad_prism_benchmark.v1"
    assert bench["boards_tested"][0]["route_metrics_highlights"]["usb_diff_skew_mm"] == 25.16

    fb = json.loads((ROOT / "examples/atlas_feedback/kicad_prism_tested_20261201.json").read_text(encoding="utf-8"))
    assert fb["schema"] == "hardware_splicer.atlas_feedback.v1"
    assert fb["atlas_entry"]["chain_id"] == "chain-001515bb33934507a507"
    assert fb["not_shown"]
    for step in fb["results"]:
        if step.get("record"):
            assert (ROOT / step["record"]).is_file(), f"Missing benchmark record {step['record']}"


def test_toolbelt_hs_prism_route_metrics_handles_missing_binary_and_mocked_report(monkeypatch):
    from hardware_splicer import engineering_toolbelt as tb

    # Graceful fail-closed envelope when prism-kicad is not configured
    monkeypatch.setenv("HARDWARE_SPLICER_PRISM_BIN", "/nonexistent/prism-kicad-missing")
    missing = tb.call("hs_prism_route_metrics", {"project": "projects/hs-bus-a/kicad/hs_bus_a.kicad_pro"})
    assert missing["ok"] is False
    assert missing["problems"]
    assert "not an executable" in missing["problems"][0]

    # Happy path via mocked extraction (keeps unit test offline even without binary)
    sample = prm.analyze_route_metrics(
        {
            "nets": [
                {"netName": "/USB_DP", "routeLengthNm": 46854742, "viaCount": 2, "usedLayers": ["F.Cu", "B.Cu"]},
                {"netName": "/USB_DM", "routeLengthNm": 21694673, "viaCount": 3, "usedLayers": ["F.Cu", "B.Cu"]},
            ]
        },
        {"present": False, "boardThicknessNm": 1600000, "copperLayers": ["F.Cu", "B.Cu"], "viaSpans": []},
        max_diff_skew_mm=5.0,
    )
    sample["project_file"] = "hs_bus_a.kicad_pro"
    monkeypatch.setattr(prm, "extract_prism_route_metrics", lambda *a, **k: sample)

    env = tb.call("hs_prism_route_metrics", {"project": "projects/hs-bus-a/kicad/hs_bus_a.kicad_pro", "max_diff_skew_mm": 5.0})
    assert env["ok"] is False  # warning on 25.16 mm USB skew surfaces in problems
    assert any("25.16 mm" in p for p in env["problems"])
    assert env["result"]["authority"] == "evidence_only"
    assert env["result"]["summary"]["skew_warnings"] == 1
