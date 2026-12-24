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


def test_the_sealed_circuit_test_is_read_from_its_record():
    table = bench_api.measures()["checkers_sealed"]
    assert (table["boards"], table["cases"]) == (21, 33)
    assert [(r["caught"], r["wrong"]) for r in table["rows"]] == [(26, 0.3), (11, 0.3), (8, 2.3), (7, 0.0), (4, 3.9), (4, 9.5), (3, 2.3), (0, 6.2)]
    assert "second use" in table["limits"][0]


def test_measures_include_december_61_board_ai_benchmark():
    m = bench_api.measures()
    dec = m["checkers_dec"]
    assert dec["cases"] == 61
    assert dec["captured"] == "2026-12-06"
    rows = {r["name"]: r["caught"] for r in dec["rows"]}
    assert rows["HS with an AI reading the circuit"] == 29
    assert dec["unique_model_catches"] == 16
    assert dec["shipped_boards"]["total"] == 33
    assert dec["shipped_boards"]["clean"] == 26


def test_a_question_goes_to_the_signed_in_page_and_says_which_account_answers(monkeypatch):
    client = _client()
    asked = []
    monkeypatch.setattr(bench_api.allowance, "read", lambda fresh=False: {})
    monkeypatch.setattr(bench_api.salvage_judge, "gemini_page", lambda env=None: Path(__file__))
    monkeypatch.setattr(bench_api.salvage_judge, "gemini_ask", lambda model, account="", **kw: lambda prompt: asked.append((model, account, prompt)) or {"text": "Add 5.1k Rd on CC1 and CC2."})
    st = client.get("/v1/bench/ai-status").json()
    assert st["configured"] and st["answers"] == "Gemini Neon (cms)" and "nothing is charged" in st["cost_model"]
    assert client.post("/v1/bench/ai-assist", json={"question": "   "}).status_code == 400
    body = client.post("/v1/bench/ai-assist", json={"question": "Fix USB-C CC", "action": "diagnose_findings", "context": {"board": "x"}}).json()
    assert body["ok"] and "5.1k Rd" in body["answer"] and body["provider"] == "Gemini Neon (cms)" and "not simulated" in body["claim_boundary"]
    assert asked[0][:2] == ("neon", "b") and "Fix USB-C CC" in asked[0][2]


def test_a_question_with_every_account_used_up_or_silent_says_so(monkeypatch):
    client = _client()
    monkeypatch.setattr(bench_api.allowance, "order", lambda lanes, *a: ([], None))
    said = client.post("/v1/bench/ai-assist", json={"question": "Why?"}).json()
    assert not said["ok"] and "used up" in said["message"]
    monkeypatch.setattr(bench_api.allowance, "order", lambda lanes, *a: (list(lanes), None))

    def silent(*a, **kw):
        def ask(prompt):
            raise RuntimeError("the page did not open")
        return ask
    monkeypatch.setattr(bench_api.salvage_judge, "gemini_ask", silent)
    said = client.post("/v1/bench/ai-assist", json={"question": "Why?"}).json()
    assert not said["ok"] and "the page did not open" in said["message"]


def test_no_button_can_spend_paid_api_credit_unless_whoever_started_hs_allowed_it(tmp_path, monkeypatch):
    from hardware_splicer import builds, machine_agent_loop

    job = tmp_path / "repo/projects/make-it-work/arm"
    (job / "design").mkdir(parents=True)
    (job / "brief.md").write_text("# Job: arm")
    trial = tmp_path / "state/agent-jobs/arm-1"
    trial.mkdir(parents=True)
    (trial / "brief.md").write_text("# Job: arm")
    (trial / "acceptance.py").write_text("")
    monkeypatch.setattr(bench_api, "repo_root", lambda: tmp_path / "repo")
    monkeypatch.setattr(bench_api, "state_dir", lambda: tmp_path / "state")
    monkeypatch.delenv(bench_api.PAID_API, raising=False)
    monkeypatch.setenv("ANTHROPIC_API_KEY", "set-but-not-allowed")
    keys = []
    monkeypatch.setattr(machine_agent_loop, "_resolve_claude_api_key", lambda: keys.append(1))
    monkeypatch.setattr(machine_agent_loop, "claude_api_judge", lambda **kw: keys.append(kw) or (lambda ws, q: "Blocking: 0"))
    monkeypatch.setattr(builds, "review_design", lambda view, question, designed_by="": ("Gemini Neon", "Blocking: 1\n1. The fuse is missing."))
    c = _client()
    for road, ask in (("judge", {"job": "arm", "paid": True}), ("judge", {"job": "arm", "model": "claude-api:opus"}), ("run", {"job_dir": str(trial), "model": "x", "judge_model": "claude-api:sonnet"})):
        said = c.post(f"/v1/bench/agent/{road}", json=ask)
        assert said.status_code == 403 and "nothing was spent" in said.json()["detail"], (road, ask)
    assert keys == []
    free = c.post("/v1/bench/agent/judge", json={"job": "arm"}).json()
    assert free["ok"] and free["provider"] == "Gemini Neon" and "fuse" in free["answer"] and keys == []
    monkeypatch.setenv(bench_api.PAID_API, "1")
    assert c.post("/v1/bench/agent/judge", json={"job": "arm", "paid": True}).json()["provider"] == "claude-api" and len(keys) == 1


def test_a_run_takes_the_designer_with_allowance_left_and_no_reader_that_costs(tmp_path, monkeypatch):
    trial = tmp_path / "agent-jobs/arm-1"
    trial.mkdir(parents=True)
    (trial / "brief.md").write_text("# Job: arm")
    (trial / "acceptance.py").write_text("")
    monkeypatch.setattr(bench_api, "state_dir", lambda: tmp_path)
    monkeypatch.setattr(bench_api.allowance, "order", lambda lanes, *a: ([], None))
    said = _client().post("/v1/bench/agent/run", json={"job_dir": str(trial)})
    assert said.status_code == 409 and "used up" in said.json()["detail"]


def test_fork_recorded_job_and_recover_isolated_agent_run(tmp_path, monkeypatch):
    import threading
    import time
    from hardware_splicer import machine_agent_loop, machine_loop, buildability_gate
    root = tmp_path / "repo"
    source = root / "projects/make-it-work/arm"
    (source / "design").mkdir(parents=True)
    (source / "brief.md").write_text("# Job: arm")
    (source / "acceptance.py").write_text("# trusted suite")
    (source / "design/machine.json").write_text("original")
    (source / "loop_log.jsonl").write_text("original receipt")
    monkeypatch.setattr(bench_api, "repo_root", lambda: root)
    monkeypatch.setattr(bench_api, "state_dir", lambda: tmp_path / "state")
    started, release = threading.Event(), threading.Event()
    monkeypatch.setattr(machine_loop, "agy_designer", lambda **kw: None)
    monkeypatch.setattr(bench_api.allowance, "read", lambda fresh=False: {})
    def run(job, designer, **kw):
        started.set()
        assert release.wait(5)
        (job / "design").mkdir()
        kw["on_turn"]({"turn": 1, "kind": "submission", "ok": False, "failures": 1, "grouped": ["missing evidence"]})
        return {"ok": False, "summary": "candidate not passing"}
    monkeypatch.setattr(machine_agent_loop, "run_agent_loop", run)
    monkeypatch.setattr(buildability_gate, "audit_design", lambda p: {"ok": False, "problems": ["missing evidence"]})
    c = _client()
    assert c.post("/v1/bench/agent/fork-job", json={"job":"missing"}).status_code == 404
    fork = c.post("/v1/bench/agent/fork-job", json={"job":"arm"}).json()
    target = Path(fork["job_dir"])
    assert target.parent == tmp_path / "state/agent-jobs"
    assert sorted(p.name for p in target.iterdir()) == ["acceptance.py", "brief.md"]
    assert (target / "acceptance.py").read_bytes() == (source / "acceptance.py").read_bytes()
    assert c.post("/v1/bench/agent/run", json={"job_dir":str(source)}).status_code == 400
    try:
        response = c.post("/v1/bench/agent/run", json={"job_dir":str(target)})
        assert response.status_code == 200
        run_id = response.json()["id"]
        assert started.wait(3)
        assert c.post("/v1/bench/agent/run", json={"job_dir":str(target)}).status_code == 409
        assert c.get("/v1/bench/agent/runs").json()["runs"][0]["id"] == run_id
    finally:
        release.set()
    for _ in range(100):
        result = c.get(f"/v1/bench/agent/runs/{run_id}").json()
        if result["state"] != "running":
            break
        time.sleep(.02)
    assert result["state"] == "done" and result["result"]["ok"] is False
    assert result["turns"][0]["grouped"] == ["missing evidence"]
    assert result["buildability_gate"]["ok"] is False
    recovered = _client().get(f"/v1/bench/agent/runs/{run_id}").json()
    assert recovered == result
    assert _client().post("/v1/bench/agent/run", json={"job_dir":str(target)}).status_code == 409
    assert (source / "design/machine.json").read_text() == "original"
    assert (source / "loop_log.jsonl").read_text() == "original receipt"


def test_agent_scaffold_second_reader_parity_and_run_bundle_zip(tmp_path, monkeypatch):
    import hashlib
    import io
    import time
    import zipfile
    from hardware_splicer import buildability_gate, machine_agent_loop, prompt_to_job, request_reader

    monkeypatch.setenv("HARDWARE_SPLICER_STATE_DIR", str(tmp_path / "state"))
    c = _client()

    # Reject identical reader and tiebreak models.
    bad = c.post("/v1/bench/agent/scaffold", json={
        "prompt": "Hold 1 L water at 60 C",
        "second_reader": True,
        "reader_model": "neon",
        "tiebreak_model": "neon",
    })
    assert bad.status_code == 400

    seen: dict[str, object] = {}

    def fake_scaffold(prompt, out_dir, **kwargs):
        seen["reader_called"] = kwargs.get("reader") is not None
        seen["tiebreak_called"] = kwargs.get("tiebreak") is not None
        if kwargs.get("reader"):
            kwargs["reader"](prompt)
        if kwargs.get("tiebreak"):
            kwargs["tiebreak"](prompt)
        return {"ok": True, "slug": "wax", "job_dir": str(out_dir), "domains": ["thermal"]}

    monkeypatch.setattr(prompt_to_job, "scaffold_job", fake_scaffold)
    monkeypatch.setattr(request_reader, "read", lambda text, model="neon": {"model": model, "facts": []})
    ok_resp = c.post("/v1/bench/agent/scaffold", json={
        "prompt": "Hold 1 L wax at 65 C",
        "second_reader": True,
        "reader_model": "neon",
        "tiebreak_model": "haiku",
    })
    assert ok_resp.status_code == 200
    assert seen == {"reader_called": True, "tiebreak_called": True}

    # Bundle export streams a SHA-256-manifested ZIP with claim boundary and skips symlinks.
    jobs_root = tmp_path / "state" / "agent-jobs"
    job = jobs_root / "bundle-job"
    (job / "design").mkdir(parents=True)
    (job / "brief.md").write_text("# Brief\n", encoding="utf-8")
    (job / "design" / "machine.json").write_text('{"name":"demo"}', encoding="utf-8")
    outside = tmp_path / "secret.txt"
    outside.write_text("nope", encoding="utf-8")
    (job / "design" / "leak.txt").symlink_to(outside)

    monkeypatch.setattr(machine_agent_loop, "run_agent_loop", lambda *a, **kw: {"ok": True, "summary": "passed"})
    monkeypatch.setattr(bench_api.allowance, "read", lambda fresh=False: {})
    from hardware_splicer import machine_loop
    monkeypatch.setattr(machine_loop, "agy_designer", lambda **kw: (lambda *a, **k: ""))
    monkeypatch.setattr(buildability_gate, "audit_design", lambda p: {"ok": True, "problems": []})
    (job / "acceptance.py").write_text("print('{}')\n", encoding="utf-8")

    started = c.post("/v1/bench/agent/run", json={"job_dir": str(job)})
    assert started.status_code == 200
    run_id = started.json()["id"]
    for _ in range(100):
        st = c.get(f"/v1/bench/agent/runs/{run_id}").json()
        if st["state"] != "running":
            break
        time.sleep(0.02)
    assert st["state"] == "done", st

    bundle = c.get(f"/v1/bench/agent/runs/{run_id}/bundle")
    assert bundle.status_code == 200
    assert bundle.headers["content-type"] == "application/zip"
    assert bundle.headers["x-hs-claim-boundary"] == "software_evidence_only"
    with zipfile.ZipFile(io.BytesIO(bundle.content)) as zf:
        names = set(zf.namelist())
        assert {"BUNDLE_MANIFEST.json", "brief.md", "design/machine.json", "run_receipt.json"} <= names
        assert "design/leak.txt" not in names
        manifest = json.loads(zf.read("BUNDLE_MANIFEST.json"))
        assert manifest["acceptance_ok"] is True
        assert manifest["buildability_gate_ok"] is True
        assert "not physically built" in manifest["claim_boundary"]
        for entry in manifest["files"]:
            assert hashlib.sha256(zf.read(entry["path"])).hexdigest() == entry["sha256"]
