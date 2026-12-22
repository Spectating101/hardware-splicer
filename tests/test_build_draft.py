"""A person can follow a design while it is being made, and a stopped one still has its draft."""
from __future__ import annotations

import json
import shutil
import sys
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from hardware_splicer import build_draft, builds
from hardware_splicer import machine_agent_loop as al
from hardware_splicer import machine_loop as ml
from hardware_splicer.builds_api import create_builds_router

DESIGN = Path(__file__).resolve().parents[1] / "docs/status/generated/hands-off-heaters-20261222/jobs/screen-frame-dry-box/design"
RULES = [{"id": "r1", "says": "Drying: heater is on", "quote": "dry my frames", "result": "passed", "runs": 1},
         {"id": "r2", "says": "Too hot: heater is off", "quote": "gently at 40 C", "result": "failed", "runs": 1, "failed": ["it stayed on"]},
         {"id": "r3", "says": "It fits a shelf", "quote": "on my shelf", "result": "not tested", "runs": 0}]
VERDICT = {"ok": False, "failures": ["behaviour r2: it stayed on"], "report": {"function": {"rules": RULES, "not_checked": [],
           "declared_only": [{"kind": "actuator", "quote": "Dry my frames"}, {"kind": "actuator", "quote": "stays open at any angle"}]}}}


@pytest.fixture
def client(tmp_path, monkeypatch):
    from hardware_splicer import product_render, prompt_to_job as ptj

    monkeypatch.setenv("HARDWARE_SPLICER_STATE_DIR", str(tmp_path / "state"))
    monkeypatch.setattr(product_render, "blender", lambda: None)
    monkeypatch.setattr(ptj, "verify_suite_catches_faults", lambda *a: {"ok": True, "caught": 1, "total": 1})
    monkeypatch.setattr(al, "run_suite", lambda job, design, only=None: json.loads(json.dumps(VERDICT)))
    app = FastAPI()
    app.include_router(create_builds_router())
    return TestClient(app)


def _start(look):
    return builds.start({"goal": "Dry my screen printing frames gently at 40 C in a box."}, reader=lambda text: {"ran": True, "facts": []}, designer=look, wait=True)


def _draws_then_asks(ws, prompt):
    shutil.copytree(DESIGN, ws / "design", dirs_exist_ok=True)
    n = len(list((ws / "requests").glob("*.json"))) + 1
    (ws / "requests" / f"{n:03d}.json").write_text(json.dumps({"calls": [{"tool": "suite"}]}))
    return {"ok": True, "seconds": 1, "said": ""}


def test_the_draft_its_tests_and_its_model_can_be_seen_before_the_end(client):
    seen = {}

    def look(ws, prompt):
        build_id = client.get("/v1/builds").json()["builds"][0]["id"]
        seen.setdefault("first", client.get(f"/v1/builds/{build_id}/progress").json())
        if list((ws / "requests").glob("*.json")):  # the second round: the first one's draft is there to look at
            seen.setdefault("then", client.get(f"/v1/builds/{build_id}/progress").json())
            builds.stop(build_id)
        return _draws_then_asks(ws, prompt)

    state = _start(look)
    assert seen["first"]["round"] == 0 and seen["first"]["draft"] is None and seen["first"]["look"] is None
    then = seen["then"]
    assert then["round"] == 1 and then["tested_in_round"] == 1 and then["stopping"] is False
    assert [r["result"] for r in then["draft"]["rules"]] == ["passed", "failed", "not tested"]
    assert then["draft"]["parts"]["rows"] and then["draft"]["files"] > 3
    assert then["look"]["path"].endswith(".step") and then["look"]["version"]

    # and it was stopped: the draft is kept, with what the tests last said of it, and it is no pass
    assert state["stage"] == "stopped" and state["result"] is None
    made = client.get(f"/v1/builds/{state['id']}/made").json()
    assert made["files"] and made["failures"] == VERDICT["failures"] and made["rules"][1]["why"] == "it stayed on"
    assert client.get("/v1/builds").json()["builds"][0]["ok"] is None


def test_a_draft_that_cannot_be_read_yet_says_nothing_and_breaks_nothing(tmp_path):
    ws, job = tmp_path / "ws", tmp_path / "job"
    (ws / "design").mkdir(parents=True)
    job.mkdir()
    (ws / "design" / "machine.json").write_text('{"bom": 7')
    state = {"id": "a", "state": "running", "job_dir": str(job), "turns": [{"kind": "tools"}], "tests": {}, "request": {}}
    build_draft.keep(ws, job, None, 1)
    got = build_draft.progress(state)
    assert got["round"] == 1 and got["tested_in_round"] is None and got["draft"]["parts"]["rows"] == []
    build_draft.keep(tmp_path / "gone", job, {"ok": True}, 2)  # no workspace: nothing raised
    build_draft.drop(job)
    assert build_draft.progress(state)["draft"] is None


def test_the_round_the_tests_last_ran_in_does_not_move_when_they_did_not_run(tmp_path):
    ws, job = tmp_path / "ws", tmp_path / "job"
    (ws / "design").mkdir(parents=True)
    job.mkdir()
    state = {"id": "a", "state": "running", "job_dir": str(job), "turns": [], "tests": {}, "request": {}}
    for turn, verdict in ((1, VERDICT), (2, VERDICT), (3, {**VERDICT, "failures": []})):
        build_draft.keep(ws, job, verdict, turn)
        assert build_draft.progress(state)["tested_in_round"] == (1 if turn < 3 else 3)


def test_what_nothing_was_run_on_is_counted_once_and_in_full():
    left = builds._untested({}, VERDICT["report"])
    assert [n["quote"] for n in left] == ["on my shelf", "stays open at any angle"]  # "Dry my frames" has a rule of its own
    assert "not that it does it" in left[1]["why"]


def test_a_card_knows_its_review_and_which_designs_answer_the_same_request(client):
    first = _start(lambda ws, prompt: {"ok": False, "error": "signed out", "seconds": 0})
    second = builds.start({"goal": "dry my screen printing frames, gently, at 40 C in a box", "after": first["id"]}, reader=lambda t: {"ran": True, "facts": []},
                          designer=lambda ws, prompt: {"ok": False, "error": "signed out", "seconds": 0}, wait=True)
    rows = {r["id"]: r for r in client.get("/v1/builds").json()["builds"]}
    assert rows[first["id"]]["asks"] == rows[second["id"]]["asks"] and rows[second["id"]]["after"] == first["id"]
    assert rows[first["id"]]["review"] is None
    assert builds.coverage({"result": {"review": {"blocking": None, "text": "no answer"}}})["review"] == {"blocking": None}
    assert builds.coverage({"result": {"review": {"blocking": 2, "text": "x"}}})["review"] == {"blocking": 2}
