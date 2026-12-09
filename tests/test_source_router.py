"""Tests for the Hardware Splicer source catalogue builder and source router."""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path
import sys
from typing import Any

import pytest

from hardware_splicer import source_router

ROOT = Path(__file__).resolve().parents[1]
BUILD_SCRIPT_PATH = ROOT / "scripts" / "build_data_sources_json.py"
DATA_SOURCES_MD_PATH = ROOT / "docs" / "DATA_SOURCES.md"
COMMITTED_JSON_PATH = ROOT / "src" / "hardware_splicer" / "data" / "data_sources.json"
EVAL_PATH = ROOT / "examples" / "source_router" / "eval_queries_20261210.json"


def _load_builder_module():
    spec = importlib.util.spec_from_file_location("build_data_sources_json", BUILD_SCRIPT_PATH)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def test_markdown_parser_inline_tables() -> None:
    builder = _load_builder_module()
    md = """# Catalogue

## 1. Electrical part data

### Open or bulk

| Source | Gives | Scale | Access | Automated use | Licence |
|---|---|---|---|---|---|
| ✓ jlcparts (github.com/yaqwsx/jlcparts) | LCSC catalogue | ~500k | Bulk SQLite | allowed | MIT |
| ✓ cmsis-svd-data and ✓ Open-CMSIS-Pack | SVD descriptions | ~1k | Git clone | allowed | Apache-2.0 |

### Paid aggregators

| Source | Gives | Access | Automated use |
|---|---|---|---|
| Octopart / Nexar (nexar.com) | Aggregated parameters | GraphQL API | restricted |

## 2. Models

| Source | Gives | Scale | Access | Automated use | Licence |
|---|---|---|---|---|---|
| Foo (bar.org/baz) | Pin info | | Web | unknown | |
"""
    entries = builder.parse_data_sources_markdown(md)
    assert len(entries) == 4

    assert entries[0] == {
        "name": "jlcparts",
        "cell": "✓ jlcparts (github.com/yaqwsx/jlcparts)",
        "group": "1. Electrical part data",
        "subgroup": "Open or bulk",
        "gives": "LCSC catalogue",
        "scale": "~500k",
        "access": "Bulk SQLite",
        "automated_use": "allowed",
        "licence": "MIT",
        "checked": True,
        "urls": ["github.com/yaqwsx/jlcparts"],
    }
    assert entries[1]["name"] == "cmsis-svd-data and ✓ Open-CMSIS-Pack"
    assert entries[1]["checked"] is True
    assert entries[1]["urls"] == []

    assert entries[2] == {
        "name": "Octopart / Nexar",
        "cell": "Octopart / Nexar (nexar.com)",
        "group": "1. Electrical part data",
        "subgroup": "Paid aggregators",
        "gives": "Aggregated parameters",
        "scale": "",
        "access": "GraphQL API",
        "automated_use": "restricted",
        "licence": "",
        "checked": False,
        "urls": ["nexar.com"],
    }

    assert entries[3]["name"] == "Foo"
    assert entries[3]["group"] == "2. Models"
    assert entries[3]["subgroup"] == ""
    assert entries[3]["scale"] == ""
    assert entries[3]["licence"] == ""
    assert entries[3]["checked"] is False
    assert entries[3]["urls"] == ["bar.org/baz"]


def test_committed_json_matches_markdown_and_covers_eval_names() -> None:
    builder = _load_builder_module()
    parsed = builder.parse_data_sources_markdown(DATA_SOURCES_MD_PATH.read_text(encoding="utf-8"))
    committed = source_router.load_catalogue(COMMITTED_JSON_PATH)
    # load_catalogue adds each source's typical needs from data_sources_use_for.json; the markdown has none.
    assert [{k: v for k, v in entry.items() if k != "use_for"} for entry in committed] == parsed
    builder.verify_eval_names(committed, EVAL_PATH)

    with pytest.raises(ValueError, match="not found"):
        builder.verify_eval_names([{"name": "OnlyOne"}], EVAL_PATH)


def test_tokenizer_keeps_and_splits_mixed_tokens() -> None:
    tokens = source_router.tokenize("5V 18650 C1043 STM32_open_pin_data")
    assert "5v" in tokens
    assert "5" in tokens
    assert "v" in tokens
    assert "18650" in tokens
    assert "c1043" in tokens
    assert "c" in tokens
    assert "1043" in tokens
    assert "stm32" in tokens
    assert "stm" in tokens
    assert "32" in tokens


def test_bm25_ranks_exact_term_document_first() -> None:
    docs = [
        "Generic resistor and capacitor distributor catalogue",
        "JLCPCB LCSC C1043 inductor saturation current ratings",
        "3D printable stepper motor bracket models",
    ]
    index = source_router.BM25Index(docs, k1=1.5, b=0.75)
    ranked = index.rank("LCSC C1043 inductor")
    assert ranked[0][0] == 1
    assert ranked[0][1] > ranked[1][1]


def test_reciprocal_rank_fusion_order() -> None:
    fused = source_router.reciprocal_rank_fusion([[0, 1, 2], [2, 0, 1]], k=60)
    assert [idx for idx, _ in fused] == [0, 2, 1]
    assert fused[0][1] == pytest.approx(1.0 / 61.0 + 1.0 / 62.0)
    assert fused[1][1] == pytest.approx(1.0 / 63.0 + 1.0 / 61.0)
    assert fused[2][1] == pytest.approx(1.0 / 62.0 + 1.0 / 63.0)


def _toy_catalogue() -> list[dict[str, Any]]:
    return [
        {
            "name": "Alpha",
            "group": "1. Electrical part data",
            "subgroup": "Open or bulk",
            "gives": "inductor saturation current lcsc",
            "access": "Bulk SQLite",
            "automated_use": "allowed",
            "licence": "MIT",
            "checked": True,
            "urls": ["example.com/alpha"],
        },
        {
            "name": "Beta",
            "group": "2. Machine-readable manufacturer models",
            "subgroup": "",
            "gives": "stm32 pinout 5v tolerant",
            "access": "Git clone",
            "automated_use": "allowed",
            "licence": "BSD-3-Clause",
            "checked": True,
            "urls": [],
        },
        {
            "name": "Gamma",
            "group": "6. Mechanical and 3D model sources",
            "subgroup": "",
            "gives": "cad step enclosure models",
            "access": "Web",
            "automated_use": "restricted",
            "licence": "proprietary",
            "checked": False,
            "urls": [],
        },
    ]


def test_route_with_fake_deterministic_embedder_and_cache(tmp_path: Path) -> None:
    seen_prompts: list[str] = []

    def fake_embed(prompt: str) -> list[float]:
        seen_prompts.append(prompt)
        low = prompt.lower()
        return [
            1.0 if ("inductor" in low or "lcsc" in low) else 0.0,
            1.0 if ("stm32" in low or "pinout" in low) else 0.0,
            1.0 if ("cad" in low or "step" in low) else 0.0,
        ]

    cache_file = tmp_path / "vectors.json"
    catalogue = _toy_catalogue()

    embed_res = source_router.route(
        "STM32 pinout",
        k=2,
        method="embed",
        catalogue=catalogue,
        embedder=fake_embed,
        cache_path=cache_file,
    )
    assert embed_res["fallback"] is False
    assert embed_res["method"] == "embed"
    assert len(embed_res["results"]) == 2
    assert embed_res["results"][0]["name"] == "Beta"
    assert set(embed_res["results"][0]) == {
        "name",
        "score",
        "group",
        "gives",
        "access",
        "automated_use",
        "licence",
        "checked",
        "urls",
    }

    assert sum(1 for p in seen_prompts if p.startswith("search_document: ")) == 3
    assert sum(1 for p in seen_prompts if p.startswith("search_query: ")) == 1
    assert cache_file.is_file()

    seen_prompts.clear()
    hybrid_res = source_router.route(
        "STM32 pinout",
        k=2,
        method="hybrid",
        catalogue=catalogue,
        embedder=fake_embed,
        cache_path=cache_file,
    )
    assert hybrid_res["fallback"] is False
    assert hybrid_res["method"] == "hybrid"
    assert hybrid_res["results"][0]["name"] == "Beta"
    assert seen_prompts == ["search_query: STM32 pinout"]


@pytest.mark.parametrize("method", ["hybrid", "embed"])
def test_route_falls_back_to_bm25_when_embedder_raises(method: str) -> None:
    def broken_embed(prompt: str) -> list[float]:
        raise ConnectionError("Ollama daemon offline")

    catalogue = _toy_catalogue()
    bm25_only = source_router.route(
        "lcsc inductor",
        k=2,
        method="bm25",
        catalogue=catalogue,
    )
    res = source_router.route(
        "lcsc inductor",
        k=2,
        method=method,
        catalogue=catalogue,
        embedder=broken_embed,
    )
    assert res["fallback"] is True
    assert res["method"] == "bm25"
    assert res["requested_method"] == method
    assert "Ollama daemon offline" in res["fallback_reason"]
    assert res["results"] == bm25_only["results"]
    assert res["results"][0]["name"] == "Alpha"


def test_eval_metrics_on_toy_set_by_hand() -> None:
    catalogue = [
        {"name": "S1", "group": "G", "subgroup": "", "gives": "alpha common", "access": "a", "automated_use": "u", "licence": "l", "checked": False, "urls": []},
        {"name": "S2", "group": "G", "subgroup": "", "gives": "alpha beta common", "access": "a", "automated_use": "u", "licence": "l", "checked": False, "urls": []},
        {"name": "S3", "group": "G", "subgroup": "", "gives": "gamma common", "access": "a", "automated_use": "u", "licence": "l", "checked": False, "urls": []},
        {"name": "S4", "group": "G", "subgroup": "", "gives": "delta", "access": "a", "automated_use": "u", "licence": "l", "checked": False, "urls": []},
        {"name": "S5", "group": "G", "subgroup": "", "gives": "epsilon", "access": "a", "automated_use": "u", "licence": "l", "checked": False, "urls": []},
        {"name": "S6", "group": "G", "subgroup": "", "gives": "zeta", "access": "a", "automated_use": "u", "licence": "l", "checked": False, "urls": []},
    ]
    eval_items = [
        {"query": "beta alpha", "relevant": ["S2", "S1"], "best": "S2"},
        {"query": "gamma", "relevant": ["S1", "S6"], "best": "S1"},
        {"query": "common", "relevant": ["S5"], "best": "S5"},
    ]

    report = source_router.evaluate_queries(
        eval_items,
        methods=("bm25",),
        catalogue=catalogue,
    )
    stats = report["bm25"]
    assert stats["queries"] == 3
    assert stats["hit@1"] == pytest.approx(1.0 / 3.0)
    assert stats["hit@3"] == pytest.approx(2.0 / 3.0)
    assert stats["recall@5"] == pytest.approx((1.0 + 0.5 + 1.0) / 3.0)
    assert stats["mrr"] == pytest.approx((1.0 + 0.5 + 0.2) / 3.0)
    assert stats["misses_at_3"] == ["common"]


def test_cli_route_and_eval_offline(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    rc_route = source_router.main(["route", "18650 discharge curves", "--method", "bm25", "--k", "3"])
    assert rc_route == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["method"] == "bm25"
    assert len(payload["results"]) == 3
    assert payload["results"][0]["name"] == "Lygte-info"

    eval_file = tmp_path / "toy_eval.json"
    eval_file.write_text(
        json.dumps(
            [
                {
                    "query": "18650 discharge curves",
                    "relevant": ["Lygte-info"],
                    "best": "Lygte-info",
                }
            ]
        ),
        encoding="utf-8",
    )
    rc_eval = source_router.main(["eval", str(eval_file), "--methods", "bm25"])
    assert rc_eval == 0
    stdout = capsys.readouterr().out
    assert "[bm25]" in stdout
    assert "hit@1=1.000" in stdout
    assert "hit@3=1.000" in stdout
    assert "recall@5=1.000" in stdout
    assert "MRR=1.000" in stdout


def test_each_source_carries_its_typical_needs_unless_turned_off(monkeypatch):
    from hardware_splicer import source_router as sr

    enriched = sr.load_catalogue()
    assert all(entry.get("use_for") for entry in enriched)
    assert enriched[0]["use_for"] in sr.document_text(enriched[0])
    monkeypatch.setenv("HARDWARE_SPLICER_ROUTER_ENRICH", "0")
    assert not any(entry.get("use_for") for entry in sr.load_catalogue())


def test_heldout_eval_names_exist_in_the_catalogue():
    import json
    from pathlib import Path
    from hardware_splicer import source_router as sr

    names = {entry["name"] for entry in sr.load_catalogue()}
    path = Path(__file__).resolve().parents[1] / "examples" / "source_router" / "eval_queries_heldout_20261210.json"
    queries = json.loads(path.read_text(encoding="utf-8"))
    assert {n for q in queries for n in q["relevant"] + [q["best"]]} <= names
