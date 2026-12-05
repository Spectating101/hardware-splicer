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


_USB_AND_ETH = {
    "nets": [
        {"netName": "/USB_DP", "routeLengthNm": 46854742, "viaCount": 2, "usedLayers": ["F.Cu"]},
        {"netName": "/USB_DM", "routeLengthNm": 21694673, "viaCount": 3, "usedLayers": ["F.Cu"]},
        {"netName": "/ETH_TX_P", "routeLengthNm": 30000000, "viaCount": 1, "usedLayers": ["F.Cu"]},
        {"netName": "/ETH_TX_N", "routeLengthNm": 26000000, "viaCount": 1, "usedLayers": ["F.Cu"]},
    ]
}


def _pairs(res):
    return {p["pair"]: p for p in res["differential_pairs"]}


def test_unknown_interface_is_an_observation_naming_each_class_limit_not_a_warning():
    res = prm.analyze_route_metrics(_USB_AND_ETH)
    assert res["summary"]["skew_warnings"] == 0
    assert res["summary"]["skew_observations"] == 2
    usb = _pairs(res)["USB"]
    assert usb["interface_class"] is None and usb["limit_mm"] is None
    assert usb["limit_basis"] == "unknown_interface"
    assert usb["exceeds_skew_limit"] is False
    obs = [f for f in res["findings"] if f["rule"] == "diff_pair_skew_interface_unknown" and f["pair"] == "USB"][0]
    assert obs["severity"] == "info"
    assert obs["would_apply"]["usb_high_speed"] == "3.81 mm"
    assert "no sourced length limit" in obs["would_apply"]["usb_full_speed"]
    assert "usb_high_speed 3.81 mm" in obs["message"]


def test_full_speed_class_has_no_invented_limit_and_gives_context_only():
    res = prm.analyze_route_metrics(_USB_AND_ETH, pair_classes={"USB*": "usb_full_speed"})
    usb = _pairs(res)["USB"]
    assert usb["interface_class"] == "usb_full_speed"
    assert usb["limit_mm"] is None
    assert usb["exceeds_skew_limit"] is False
    assert usb["limit_basis"] == "interface_class"
    obs = [f for f in res["findings"] if f["rule"] == "diff_pair_skew_no_sourced_limit"]
    assert len(obs) == 1 and obs[0]["pair"] == "USB" and obs[0]["severity"] == "info"
    assert "7.1.13.1.1" in obs[0]["message"]
    # the other pair stays unclassed and unjudged
    assert _pairs(res)["ETH_TX"]["interface_class"] is None
    assert res["summary"]["skew_warnings"] == 0


def test_high_speed_class_warns_at_the_sourced_limit():
    res = prm.analyze_route_metrics(_USB_AND_ETH, interface_class="usb_high_speed")
    for pair in _pairs(res).values():
        assert pair["limit_mm"] == 3.81
        assert "SPRABT8A" in pair["limit_source"]
        assert pair["exceeds_skew_limit"] is True
    assert res["summary"]["skew_warnings"] == 2
    warn = [f for f in res["findings"] if f["rule"] == "diff_pair_length_skew"][0]
    assert warn["severity"] == "warning" and warn["interface_class"] == "usb_high_speed"

    near = {"nets": [
        {"netName": "/D_P", "routeLengthNm": 20000000, "viaCount": 0, "usedLayers": ["F.Cu"]},
        {"netName": "/D_N", "routeLengthNm": 23800000, "viaCount": 0, "usedLayers": ["F.Cu"]},
    ]}
    assert prm.analyze_route_metrics(near, interface_class="usb_high_speed")["summary"]["skew_warnings"] == 0  # 3.8 <= 3.81


def test_explicit_override_wins_over_class_and_applies_to_every_pair():
    res = prm.analyze_route_metrics(_USB_AND_ETH, max_diff_skew_mm=5.0, pair_classes={"USB*": "usb_full_speed"})
    usb = _pairs(res)["USB"]
    assert usb["limit_mm"] == 5.0 and usb["limit_basis"] == "caller_override"
    assert usb["exceeds_skew_limit"] is True
    assert _pairs(res)["ETH_TX"]["exceeds_skew_limit"] is False  # 4.0 mm
    assert res["summary"]["skew_warnings"] == 1


def test_pair_class_glob_matches_net_names_case_insensitively_and_first_match_wins():
    res = prm.analyze_route_metrics(
        _USB_AND_ETH, interface_class="usb_high_speed", pair_classes={"/usb_dp": "usb_full_speed"}
    )
    assert _pairs(res)["USB"]["interface_class"] == "usb_full_speed"
    assert _pairs(res)["ETH_TX"]["interface_class"] == "usb_high_speed"


def test_unknown_class_is_rejected_before_anything_runs(monkeypatch):
    with pytest.raises(prm.PrismMetricsError):
        prm.analyze_route_metrics(_USB_AND_ETH, interface_class="generic")
    with pytest.raises(prm.PrismMetricsError):
        prm.analyze_route_metrics(_USB_AND_ETH, pair_classes={"USB*": "usb_ultra"})
    monkeypatch.setenv("HARDWARE_SPLICER_PRISM_BIN", "/nonexistent/prism-kicad-missing")
    with pytest.raises(prm.PrismMetricsError, match="unknown interface_class"):
        prm.extract_prism_route_metrics(Path("x.kicad_pro"), interface_class="nope")


def test_toolbelt_passes_classes_through_and_hs_bus_a_catalog_call_is_full_speed(monkeypatch):
    import re
    from hardware_splicer import engineering_toolbelt as tb

    seen = {}

    def fake_extract(proj, **kwargs):
        seen.update(kwargs)
        out = prm.analyze_route_metrics(
            _USB_AND_ETH, None,
            max_diff_skew_mm=kwargs.get("max_diff_skew_mm"),
            interface_class=kwargs.get("interface_class"),
            pair_classes=kwargs.get("pair_classes"),
        )
        out["project_file"] = "hs_bus_a.kicad_pro"
        return out

    monkeypatch.setattr(prm, "extract_prism_route_metrics", fake_extract)
    env = tb.call("hs_prism_route_metrics", {"project": "projects/hs-bus-a/kicad/hs_bus_a.kicad_pro",
                                            "pair_classes": {"USB*": "usb_full_speed"}})
    assert seen["max_diff_skew_mm"] is None and seen["pair_classes"] == {"USB*": "usb_full_speed"}
    assert env["ok"] is True and env["problems"] == []
    assert "observations" in env["summary"]

    catalog = (ROOT / "apps/splice-ui/src/bench/catalog.js").read_text(encoding="utf-8")
    line = re.search(r"hs_prism_route_metrics: \{[^\n]*\}", catalog).group(0)
    assert '"USB*": "usb_full_speed"' in line and "hs_bus_a.kicad_pro" in line
