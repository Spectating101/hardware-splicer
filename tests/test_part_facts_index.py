"""Tests for the verified part-facts index and its integration with part_ratings_check."""
from __future__ import annotations

import pytest

from hardware_splicer import part_facts_index as pfi
from hardware_splicer import part_ratings_check as prc
from hardware_splicer.kicad_design_review import parse_netlist


def _single_ic_netlist(value: str, rail: str) -> dict:
    return parse_netlist(
        f'(export (version "E") '
        f'(components (comp (ref "U1") (value "{value}") (libsource (lib "IC") (part "{value}") (description "")))) '
        f'(libparts (libpart (lib "IC") (part "{value}") (pins '
        f'(pin (num "1") (name "VCC") (type "power_in")) '
        f'(pin (num "2") (name "GND") (type "power_in"))))) '
        f'(nets '
        f'(net (code "1") (name "{rail}") (node (ref "U1") (pin "1") (pinfunction "VCC") (pintype "power_in"))) '
        f'(net (code "2") (name "GND") (node (ref "U1") (pin "2") (pinfunction "GND") (pintype "power_in")))))'
    )


def test_add_fact_enforces_verification_and_deduplicates_idempotently(tmp_path):
    idx = pfi.empty_index()
    with pytest.raises(ValueError, match="unverified"):
        pfi.add_fact(idx, part_number="HLK-LD2420", param="v_supply_max", value=3.6, unit="V",
                     quote="3.0 V~3.6 V", source_url="datasheet:HLK-LD2420-V1.0", verified=False)
    with pytest.raises(ValueError, match="quote and source_url"):
        pfi.add_fact(idx, part_number="HLK-LD2420", param="v_supply_max", value=3.6, unit="V",
                     quote="", source_url="datasheet:HLK-LD2420-V1.0")

    f1 = pfi.add_fact(
        idx, part_number="HLK-LD2420", param="v_supply_max", value=3.6, unit="V",
        quote="The power supply input voltage range is 3.0 V~3.6 V",
        source_url="datasheet:HLK-LD2420-V1.0",
        section="Power Supply Notes", as_of="2026-12-19",
    )
    f2 = pfi.add_fact(
        idx, part_number="HLK_LD2420", param="v_supply_max", value=3.6, unit="V",
        quote="The power supply input voltage range is 3.0 V~3.6 V",
        source_url="datasheet:HLK-LD2420-V1.0",
    )
    assert f1["id"] == f2["id"]
    assert len(pfi.lookup(idx, "HLK-LD2420")) == 1

    saved = pfi.save_index(idx, tmp_path / "part_facts.json")
    reloaded = pfi.load_index(saved)
    assert reloaded == idx


def test_ingest_settled_finding_keeps_only_verified_manufacturer_quotes():
    idx = pfi.empty_index()
    settled = {
        "verdict": "confirmed defect",
        "sources": [
            {
                "kind": "manufacturer",
                "verified": True,
                "quote": "Recommended operating supply voltage: 3.0 V to 3.6 V",
                "url": "datasheet:ESP32-C3-v1.5",
                "label": "ESP32-C3 Datasheet",
            },
            {
                "kind": "manufacturer",
                "verified": False,
                "quote": "Unverified hallucinated quote",
                "url": "datasheet:unverified",
            },
            {
                "kind": "project",
                "verified": True,
                "quote": "README says board uses 3.3V",
                "url": "project:board-readme",
            },
        ],
    }
    stored = pfi.ingest_settled_finding(
        idx, settled, part_number="ESP32-C3", param="v_supply_max", value=3.6, unit="V", as_of="2026-12-19"
    )
    assert len(stored) == 1
    assert stored[0]["provenance"] == "finding_evidence:confirmed defect"
    # Family prefix lookup matches package variants like ESP32-C3FN4.
    assert len(pfi.lookup(idx, "ESP32-C3FN4")) == 1


def test_ingest_part_cautions_seeds_real_repo_datasheet_quotes():
    idx = pfi.empty_index()
    added = pfi.ingest_part_cautions(idx)
    assert added >= 3
    # Repeating ingestion is idempotent (0 new facts added).
    assert pfi.ingest_part_cautions(idx) == 0
    assert len(pfi.lookup(idx, "MCP73831")) >= 1


def test_part_facts_index_feeds_part_ratings_check_offline():
    idx = pfi.empty_index()
    pfi.add_fact(
        idx, part_number="HLK-LD2420", param="v_supply_max", value=3.6, unit="V",
        quote="The power supply input voltage range is 3.0 V~3.6 V",
        source_url="datasheet:HLK-LD2420-V1.0",
        as_of="2026-12-19",
    )
    fetcher = pfi.to_ratings_fetcher(idx)

    bad_board = _single_ic_netlist("HLK-LD2420", "+5V")
    recs = prc.records_for(bad_board, fetcher)
    assert "U1" in recs and recs["U1"]["params"]["Supply Voltage"] == "3.6V"
    found = prc.check(bad_board, recs)
    assert [f["rule"] for f in found] == ["supply_voltage_above_rated"]
    assert "verified part-facts index" in found[0]["message"]

    good_board = _single_ic_netlist("HLK-LD2420", "+3V3")
    assert prc.check(good_board, prc.records_for(good_board, fetcher)) == []


def test_kicad_model_review_consumes_part_facts_index_and_chains_with_upstream_parts(tmp_path):
    import json
    from hardware_splicer import kicad_model_review as kmr

    idx = pfi.empty_index()
    pfi.add_fact(
        idx, part_number="HLK-LD2420", param="v_supply_max", value=3.6, unit="V",
        quote="The power supply input voltage range is 3.0 V~3.6 V",
        source_url="datasheet:HLK-LD2420-V1.0",
        as_of="2026-12-19",
    )
    saved_path = pfi.save_index(idx, tmp_path / "facts.json")

    def quiet_ask(prompt: str) -> dict:
        if prompt.startswith("Another engineer reviewed"):
            rows = [{"n": i, "verdict": "upheld", "reason": "verified"} for i in range(1, 10)]
            return {"ok": True, "content": json.dumps({"verdicts": rows})}
        return {"ok": True, "model": "stand-in", "provider": "test", "content": json.dumps({"findings": []})}

    model = _single_ic_netlist("HLK-LD2420", "+5V")
    # Without part_facts, review sees no rating finding; with part_facts (as Path), it flags supply_voltage_above_rated.
    plain = kmr.review(model, ask=quiet_ask, power=False)
    assert plain["findings"] == []

    with_facts = kmr.review(model, ask=quiet_ask, power=False, part_facts=saved_path)
    assert [f["rule"] for f in with_facts["findings"]] == ["supply_voltage_above_rated"]

    # chain_fetchers prefers the first fetcher and falls back to the second for other parts.
    def fallback(code: str):
        return {"found": True, "mpn": code, "params": {"Supply Voltage": "12V"}} if code == "C99999" else None

    chained = pfi.chain_fetchers(pfi.to_ratings_fetcher(idx), fallback)
    assert chained is not None
    assert chained.by_part("HLK-LD2420")["params"]["Supply Voltage"] == "3.6V"
    assert chained("C99999")["params"]["Supply Voltage"] == "12V"


def test_ingest_settled_review_persists_verified_quotes_keyed_by_component_value():
    idx = pfi.empty_index()
    model = _single_ic_netlist("HLK-LD2420", "+5V")
    rows = [
        {
            "title": "U1 supply exceeds 3.6 V",
            "verdict": "confirmed defect",
            "components": ["U1"],
            "sources": [
                {"kind": "manufacturer", "verified": True, "quote": "3.0 V~3.6 V", "url": "datasheet:HLK-LD2420-V1.0"},
                {"kind": "manufacturer", "verified": False, "quote": "unverified", "url": "datasheet:bad"},
            ],
        }
    ]
    added = pfi.ingest_settled_review(idx, rows, components=model["components"], as_of="2026-12-19")
    assert added == 1
    facts = pfi.lookup(idx, "HLK-LD2420")
    assert len(facts) == 1 and facts[0]["param"] == "settled_finding"
