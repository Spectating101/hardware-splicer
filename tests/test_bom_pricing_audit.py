"""Tests for industrial distributor pricing/lifecycle audits and Design-Loop LCSC pricing."""
from __future__ import annotations

from pathlib import Path

from fastapi import FastAPI
from fastapi.testclient import TestClient

from hardware_splicer import bench_api, bom_pricing_audit, engineering_toolbelt


def test_industrial_bom_audits_active_as200_plcs_and_flags_dvp_obsolescence():
    # Live hydrogen-control-plc job migrated to active Delta AS218RX-A + AS06XA-A
    live = bom_pricing_audit.audit_job_by_name("hydrogen-control-plc")
    s_live = live["summary"]
    assert live["schema"] == bom_pricing_audit.SCHEMA
    assert live["kind"] == "industrial_bom"
    assert s_live["matched_lines"] >= 4
    assert s_live["lifecycle_alerts"] == 0

    # Legacy DVP BOM fixture verifies obsolescence, distributor price drift, and cross-job spread detection
    dvp_bom = [
        {"part_number": "DVP20EX200R", "part": "Delta PLC CPU", "qty": 1, "unit_price_ntd": 8500},
        {"part_number": "DVP06XA-E2", "part": "Delta Analog Module", "qty": 1, "unit_price_ntd": 6200},
    ]
    res = bom_pricing_audit.audit_industrial_bom(
        dvp_bom,
        job_name="legacy-dvp-job",
        peer_boms={"sibling-dvp-job": [{"part_number": "DVP20EX200R", "qty": 1, "unit_price_ntd": 11200}]},
    )
    s = res["summary"]
    assert s["matched_lines"] == 2
    assert s["lifecycle_alerts"] == 2

    eol_parts = {w["part_number"]: w["lifecycle"] for w in res["lifecycle_warnings"]}
    assert eol_parts["DVP20EX200R"] == "obsolete"
    assert eol_parts["DVP06XA-E2"] == "mixed_distributor_status"

    drift_parts = {d["part_number"]: d for d in res["price_drifts"]}
    assert "DVP06XA-E2" in drift_parts
    assert drift_parts["DVP06XA-E2"]["delta_pct"] > 40.0
    assert s["adjusted_parts_ntd"] > s["designer_parts_ntd"]

    spread_parts = {sp["part_number"] for sp in res["cross_job_spreads"]}
    assert "DVP20EX200R" in spread_parts


def test_design_board_bom_handles_fetcher_and_offline_cache_miss(tmp_path: Path, monkeypatch):
    monkeypatch.setattr(bom_pricing_audit.jlcparts_lookup, "cache_dir", lambda: tmp_path)
    spec = {
        "name": "sample-board",
        "parts": [
            {"ref": "U1", "value": "CYPD3177-24LQXQ", "footprint": "QFN-24"},
            {"ref": "R1", "value": "5.1k", "footprint": "0603"},
            {"ref": "R2", "value": "5.1k", "footprint": "0603"},
            {"ref": "TP1", "value": "TestPoint", "footprint": "TP"},
        ],
    }

    offline = bom_pricing_audit.audit_design_board_bom(spec, allow_network=False)
    assert offline["status"] == "cache_unavailable"
    assert offline["summary"]["total_groups"] == 2
    assert offline["summary"]["matched_groups"] == 0

    def fake_fetcher(group, qty):
        if "CYPD3177" in group["value"]:
            return {"lcsc": "C123456", "mpn": "CYPD3177-24LQXQ", "stock": 420, "unit_usd": 1.25, "match": "value_mpn", "description": "USB-C PD"}
        return None

    res = bom_pricing_audit.audit_design_board_bom(spec, boards=2, fetcher=fake_fetcher, prices_as_of="2026-12-14")
    assert res["status"] == "ok"
    assert res["summary"]["matched_groups"] == 1
    assert res["summary"]["unmatched_groups"] == 1
    assert res["summary"]["matched_parts_usd"] == 2.5
    assert res["summary"]["per_board_usd"] == 1.25
    assert res["lines"][0]["lcsc"] == "C123456"


def test_toolbelt_and_bench_api_pricing_routes(monkeypatch, tmp_path: Path):
    env = engineering_toolbelt.call("hs_bom_pricing_audit", {"job": "pump-alternation-plc"})
    s = env["result"]["summary"]
    assert s["matched_lines"] >= 2 and env["ok"] is (s["matched_lines"] == s["total_lines"])
    assert len(env["problems"]) == s["total_lines"] - s["matched_lines"]

    # a part nobody has heard of is not an audited part
    odd = engineering_toolbelt.call("hs_bom_pricing_audit", {"bom": [{"part_number": "XQ-MADEUP-9921", "part": "relay", "qty": 1, "unit_price_ntd": 10}]})
    assert odd["ok"] is False and "XQ-MADEUP-9921" in odd["problems"][0] and "not checked" in odd["summary"]
    known = engineering_toolbelt.call("hs_bom_pricing_audit", {"bom": [{"part_number": "DVP20EX200R", "part": "PLC", "qty": 1, "unit_price_ntd": 8500}]})
    assert known["ok"] is True and known["problems"] == []
    assert engineering_toolbelt.call("hs_bom_pricing_audit", {"bom": []})["ok"] is False

    monkeypatch.setattr(bom_pricing_audit.jlcparts_lookup, "cache_dir", lambda: tmp_path)
    app = FastAPI()
    app.include_router(bench_api.create_bench_router())
    client = TestClient(app)

    r1 = client.get("/v1/bench/jobs/hydrogen-control-plc/pricing")
    assert r1.status_code == 200
    assert r1.json()["summary"]["matched_lines"] >= 4

    r2 = client.get("/v1/bench/design-boards/catsink-usbc-pd/pricing")
    assert r2.status_code == 200
    assert r2.json()["status"] == "cache_unavailable"

    assert client.get("/v1/bench/jobs/nonexistent-job/pricing").status_code == 404
    assert client.get("/v1/bench/design-boards/nonexistent-board/pricing").status_code == 404
