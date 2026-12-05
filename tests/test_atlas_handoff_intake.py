from __future__ import annotations

from datetime import datetime, timedelta, timezone
import json
from pathlib import Path

from hardware_splicer import atlas_handoff_intake as intake


def _make_valid_packet(*, generated_at: str | None = None, target: str = "Hardware-Splicer") -> dict:
    gen = generated_at or datetime.now(timezone.utc).isoformat()
    pkt = {
        "contract_id": intake.HANDOFF_CONTRACT_ID,
        "schema_version": intake.HANDOFF_SCHEMA_VERSION,
        "authority": "candidate_lead_only",
        "evidence_tier": "source_supported_candidate",
        "promotes_engineering_or_truth_claim": False,
        "data_rights": {
            "read_only_export": True,
            "contains_private_pilot_data": False,
            "upstream_provenance_required": True,
        },
        "emitted_at": gen,
        "target_project": target,
        "brief": "PCB design review and routing",
        "focus_terms": ["pcb", "kicad"],
        "overlap_verdict": "actionable_overlap",
        "source_identity": {
            "producer": "cite-refinery.atlas_compass",
            "atlas_view_file": "atlas-view-20261201.json",
            "atlas_view_schema_version": "1.1",
            "atlas_view_generated_at": gen,
            "atlas_view_age_hours": 0.1,
            "atlas_view_lines_count": 120,
            "local_prices_records": 238,
        },
        "completion_gate": {
            "gate_status": "ready",
            "stale_after_days": 7.0,
            "reasons": [],
        },
        "candidate_leads": {
            "tools": [
                {
                    "catalog_id": "github:aklofas/kicad-happy",
                    "cohort": "signals-final60pct",
                    "purpose": "KiCad engineering review",
                    "inputs": ["KiCad schematics"],
                    "outputs": ["Review report"],
                    "limits": None,
                    "evidence_tier": "source_supported_candidate",
                },
                {
                    "catalog_id": "github:oaslananka/kicad-mcp-pro",
                    "cohort": "signals-second20pct",
                    "purpose": "KiCad MCP manufacturing review",
                    "inputs": ["KiCad project"],
                    "outputs": ["DFM notes"],
                    "limits": None,
                    "evidence_tier": "source_supported_candidate",
                },
                {
                    "catalog_id": "github:i2cjak/backplane",
                    "cohort": "signals-final60pct",
                    "purpose": "Local hub for KiCad and FreeCAD",
                    "inputs": ["KiCad project"],
                    "outputs": ["Checkpointed history"],
                    "limits": None,
                    "evidence_tier": "source_supported_candidate",
                },
                {
                    "catalog_id": "github:untracked-org/untested-kicad-tool",
                    "cohort": "signals-final60pct",
                    "purpose": "Untested experimental KiCad helper",
                    "inputs": ["KiCad project"],
                    "outputs": ["Report"],
                    "limits": None,
                    "evidence_tier": "source_supported_candidate",
                },
            ],
            "chains": [
                {
                    "chain_id": "chain-3daa53524161bdaebac3",
                    "title": "End-to-End PCB Design",
                    "products": [
                        {"catalog_id": "github:drandyhaas/kicadroutingtools", "purpose": "PCB routing"},
                        {"catalog_id": "github:ForgeCAD/forgecad-public-kit", "purpose": "CAD MCP"},
                    ],
                }
            ],
            "best_lines": [{"line_id": "line-016", "name": "PCB layout with review"}],
            "academic_hazards": [],
            "practical_gaps": [],
        },
    }
    pkt["packet_sha256"] = intake.canonical_packet_digest(pkt)
    return pkt


def test_ingest_valid_packet_diffs_against_external_tools_and_preserves_non_promotion():
    pkt = _make_valid_packet()
    res = intake.ingest_atlas_handoff(pkt)
    assert res["ok"] is True
    assert res["authority"] == "reference_only_candidate_lead"
    assert res["promotes_electrical_contract"] is False
    assert res["authorizes_fabrication"] is False
    assert res["authorizes_power_on"] is False

    integrated_slugs = {x["slug"] for x in res["already_integrated"]}
    known_slugs = {x["slug"] for x in res["known_candidates"]}
    new_slugs = {x["slug"] for x in res["new_untested_leads"]}

    assert "aklofas/kicad-happy" in integrated_slugs
    assert "drandyhaas/kicadroutingtools" in integrated_slugs
    assert "i2cjak/backplane" in integrated_slugs
    assert "oaslananka/kicad-mcp-pro" in integrated_slugs
    assert "forgecad/forgecad-public-kit" in known_slugs, "a dropped tool is known, not integrated"
    assert "untracked-org/untested-kicad-tool" in new_slugs


def test_ingest_rejects_tampered_escalated_stale_and_wrong_target_packets(tmp_path):
    valid = _make_valid_packet()

    tampered = json.loads(json.dumps(valid))
    tampered["brief"] = "Tampered"
    r_tamp = intake.ingest_atlas_handoff(tampered)
    assert r_tamp["ok"] is False
    assert any("digest_mismatch" in e for e in r_tamp["errors"])

    escalated = json.loads(json.dumps(valid))
    escalated["authority"] = "verified_electrical_contract"
    escalated["promotes_engineering_or_truth_claim"] = True
    escalated["packet_sha256"] = intake.canonical_packet_digest(escalated)
    r_esc = intake.ingest_atlas_handoff(escalated)
    assert r_esc["ok"] is False
    assert any("authority invariant violated" in e for e in r_esc["errors"])

    old_iso = (datetime.now(timezone.utc) - timedelta(days=12)).isoformat()
    stale = _make_valid_packet(generated_at=old_iso)
    assert intake.ingest_atlas_handoff(stale)["ok"] is False
    assert intake.ingest_atlas_handoff(stale, allow_stale=True)["ok"] is True

    wrong = _make_valid_packet(target="nocturnal-oversight")
    r_wrong = intake.ingest_atlas_handoff(wrong, expected_target="Hardware-Splicer")
    assert r_wrong["ok"] is False
    assert any("target_project mismatch" in e for e in r_wrong["errors"])

    f = tmp_path / "pkt.json"
    f.write_text(json.dumps(valid), encoding="utf-8")
    assert intake.main([str(f), "--json"]) == 0
    f.write_text(json.dumps(tampered), encoding="utf-8")
    assert intake.main([str(f), "--json"]) == 1


def test_krt_routing_chain_feedback_record_schema_and_files():
    fb_path = Path("examples/atlas_feedback/krt_routing_chain_tested_20261201.json")
    data = json.loads(fb_path.read_text(encoding="utf-8"))
    assert data["schema"] == "hardware_splicer.atlas_feedback.v1"
    assert data["atlas_entry"]["chain_id"] == "chain-3daa53524161bdaebac3"
    assert data["not_shown"]
    for step in data["results"]:
        if step.get("record"):
            assert Path(step["record"]).is_file(), f"Missing benchmark record {step['record']}"


def test_toolbelt_reads_a_packet_file_and_refuses_a_tampered_one(tmp_path, monkeypatch):
    from hardware_splicer import engineering_toolbelt as tb

    monkeypatch.setattr(tb, "REPO", tmp_path)  # packets are read from the repository or a project, nowhere else

    good = tmp_path / "packet.json"
    good.write_text(json.dumps(_make_valid_packet()), encoding="utf-8")
    env = tb.call("hs_atlas_intake", {"packet": str(good)})
    assert env["ok"], env
    assert env["summary"].endswith("1 new leads to test")
    assert env["result"]["authorizes_fabrication"] is False

    bad_packet = _make_valid_packet()
    bad_packet["brief"] = "Tampered"
    bad = tmp_path / "bad.json"
    bad.write_text(json.dumps(bad_packet), encoding="utf-8")
    env = tb.call("hs_atlas_intake", {"packet": str(bad)})
    assert not env["ok"] and env["summary"].startswith("packet rejected")
