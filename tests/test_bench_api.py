"""The workbench data API reports the recorded run and measured comparisons without upgrading anything."""
from __future__ import annotations

import json
from pathlib import Path

from fastapi import FastAPI
from fastapi.testclient import TestClient

from hardware_splicer import bench_api

REGISTRY = json.loads((Path(bench_api.__file__).parent / "data" / "external_tools.json").read_text())


def _client() -> TestClient:
    app = FastAPI()
    app.include_router(bench_api.create_bench_router())
    return TestClient(app)


def test_spine_lists_fourteen_steps_with_four_gates():
    body = _client().get("/v1/bench/spine").json()
    assert [s["n"] for s in body["steps"]] == list(range(1, 15))
    assert body["gates"] == [2, 4, 5, 11]


def test_spine_reads_the_recorded_run_without_inventing_steps():
    steps = {s["key"]: s for s in bench_api.spine()["steps"]}
    assert steps["erc"]["run"] == {"line": "0 errors · 0 warnings", "outcome": "clean"}
    assert steps["drc"]["run"]["outcome"] == "clean"
    assert steps["krt"]["run"]["outcome"] == "not_run"
    assert steps["decoupling"]["run"]["outcome"] == "unknown"
    assert all(s["run"]["outcome"] in {"clean", "failed", "recorded", "not_run", "unknown"} for s in steps.values())


def test_spine_run_carries_its_not_checked_list_and_claim_boundary():
    run = bench_api.spine()["run"]
    assert run["not_checked"] and "not been fabricated" in run["claim_boundary"]


def test_outside_tools_named_by_steps_exist_in_the_registry():
    names = {t["name"] for t in (REGISTRY["tools"] if isinstance(REGISTRY, dict) else REGISTRY)}
    named = {r for s in bench_api.SPINE for r in s["runs"] if not r.startswith(("HS", "KiCad symbol", "pcbnew"))}
    assert named <= names, named - names


def test_measures_quote_the_held_out_numbers():
    rows = {r["name"]: r["caught"] for r in bench_api.measures()["checkers"]["rows"]}
    assert rows["KiCad ERC"] == 9 and rows["HS review (rules fixed before this set)"] == 4 and rows["All three together"] == 14


def test_renders_are_whitelisted():
    client = _client()
    assert client.get("/v1/bench/renders/top").headers["content-type"] == "image/png"
    assert client.get("/v1/bench/renders/..%2Fverification").status_code == 404


def test_records_follow_the_configured_repo_root(tmp_path, monkeypatch):
    monkeypatch.setenv("HARDWARE_SPLICER_REPO_ROOT", str(tmp_path))
    body = bench_api.spine()
    assert body["run"] is None
    assert {s["run"]["outcome"] for s in body["steps"]} == {"unknown"}
    assert bench_api.measures() == {}


def test_board_geometry_matches_the_run_record():
    client = _client()
    body = client.get("/v1/bench/board").json()
    record = json.loads((bench_api.repo_root() / "projects" / "hs-bus-a" / "verification.json").read_text())
    assert body["counts"]["tracks"] == record["board"]["track_segments"]
    assert body["counts"]["vias"] == record["board"]["vias"]
    assert body["counts"]["parts"] == record["board"]["footprints"]
    assert [round(body["bbox"]["w"]), round(body["bbox"]["h"])] == [round(v) for v in record["board"]["size_mm"]]
    assert sorted({t["width"] for t in body["tracks"]}) == sorted(record["board"]["track_widths_mm"])


def test_model_is_served_as_binary_gltf():
    response = _client().get("/v1/bench/model")
    assert response.headers["content-type"] == "model/gltf-binary"
    assert response.content[:4] == b"glTF"


def test_every_step_says_what_it_does():
    steps = bench_api.spine()["steps"]
    assert all(isinstance(s.get("does"), str) and len(s["does"]) > 40 for s in steps)


def test_machine_story():
    resp = _client().get("/v1/bench/machine")
    assert resp.status_code == 200
    body = resp.json()
    assert body["schema"] == "hardware_splicer.machine_story.v1"
    assert len(body["stages"]) == 7


def test_machine_model_revisions():
    for rev in ("A", "B"):
        resp = _client().get(f"/v1/bench/machine/model/{rev}")
        assert resp.status_code == 200
        assert resp.content.startswith(b"glTF")


def test_machine_model_unknown_rev():
    resp = _client().get("/v1/bench/machine/model/C")
    assert resp.status_code == 404


def test_design_boards_listing_and_files():
    client = _client()
    resp = client.get("/v1/bench/design-boards")
    assert resp.status_code == 200
    boards = resp.json()["boards"]
    assert len(boards) >= 5
    assert any(b["name"] == "catsink-usbc-pd" for b in boards)

    design_resp = client.get("/v1/bench/design-boards/catsink-usbc-pd/file/design.json")
    assert design_resp.status_code == 200
    assert design_resp.headers["content-type"].startswith("application/json")
    assert design_resp.json()["board"]

    assert client.get("/v1/bench/design-boards/catsink-usbc-pd/file/secret.txt").status_code == 404
    assert client.get("/v1/bench/design-boards/../file/design.json").status_code == 404


def test_measures_include_december_61_board_ai_benchmark():
    m = bench_api.measures()
    dec = m["checkers_dec"]
    assert dec["cases"] == 61
    assert dec["captured"] == "2026-12-06"
    rows = {r["name"]: r["caught"] for r in dec["rows"]}
    assert rows["HS model read (AI netlist review + refutation)"] == 29
    assert dec["unique_model_catches"] == 16
    assert dec["shipped_boards"]["total"] == 33
    assert dec["shipped_boards"]["clean"] == 26


def test_ai_status_and_assist_endpoints(monkeypatch):
    client = _client()
    st = client.get("/v1/bench/ai-status")
    assert st.status_code == 200
    assert st.json()["mode"] == "live"
    assert "claim_boundary" in st.json()

    assert client.post("/v1/bench/ai-assist", json={"question": "   "}).status_code == 400

    monkeypatch.setattr(
        bench_api.llm_text_client,
        "call_llm_chat",
        lambda prompt, **kwargs: {
            "ok": True,
            "provider": "claude_cli",
            "model": "sonnet",
            "content": "Add 5.1k Rd on CC1 and CC2.",
            "cached": False,
        },
    )
    resp = client.post("/v1/bench/ai-assist", json={"question": "Fix USB-C CC", "action": "diagnose_findings", "context": {"board": "x"}})
    assert resp.status_code == 200
    body = resp.json()
    assert body["ok"] is True
    assert "5.1k Rd" in body["answer"]
    assert body["provider"] == "claude_cli"
    assert "not simulated" in body["claim_boundary"]
