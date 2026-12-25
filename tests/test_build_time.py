"""The time a design has taken is the true one, a guess comes from past designs only, and a change of designer is told with its reason."""
from __future__ import annotations

import time

from hardware_splicer import allowance, build_flow, build_time as bt, builds, claude_designer

CLAUDE, NEON = claude_designer.LANE, "web-neon:a"


def _done(minutes, **more):
    return {"kind": "build", "state": "done", "stage": "finished", "started_at": 1000.0, "finished_at": 1000.0 + 60 * minutes, "turns": [{"kind": "submission"}], **more}


def test_a_guess_comes_from_past_designs_or_there_is_none():
    assert bt.past([_done(30), _done(40)])["high_s"] is None
    got = bt.past([_done(122, stage="stopped"), _done(36), _done(50), _done(600, kept="x"), _done(5, model="your own agent"), _done(2, turns=[])])
    assert got["n"] == 3 and got["says"].startswith("The last 3 designs took between 36 min and 2 h 2 min, and that one was stopped")


def test_the_time_so_far_leaves_out_what_it_lay_waiting():
    state = {"state": "running", "started_at": 1000.0, "waited_s": 3600.0}
    assert bt.worked(state, now=1000.0 + 3 * 3600) == 2 * 3600
    said = bt.so_far(state, bt.past([_done(30), _done(40), _done(50)]), now=1000.0 + 3 * 3600)
    assert said.startswith("2 h so far, besides 1 h of waiting.") and "longer than any of the last 3" in said


def test_another_designer_is_told_with_the_reason(monkeypatch):
    monkeypatch.setattr(claude_designer, "is_on", lambda: True)
    monkeypatch.setattr(allowance, "in_line", lambda account: 0)
    monkeypatch.setattr(allowance, "note", lambda *a: None)
    monkeypatch.setattr(claude_designer, "floor", lambda: 25)
    state = {"model": CLAUDE}
    relay = build_flow.Relay([CLAUDE, NEON], lambda lane: lambda ws, p: {"ok": lane == NEON, "error": f"{claude_designer.SHORT} you set: 24% left, and HS stops at 25%.", "said": ""},
                             lambda lane: bt.moved(state, lane, relay.why))
    assert relay(None, "x")["ok"]
    assert state["model"] == NEON
    said = bt.move_says(state)
    assert said.startswith("Gemini Neon") and "in place of Claude since" in said and "25% you keep" in said
    bt.moved(state, "web-neon:b", "the other page has the shorter line")
    assert len(state["moves"]) == 1  # the same designer on another account


def test_the_page_and_the_start_page_carry_both(tmp_path, monkeypatch):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from hardware_splicer.builds_api import create_builds_router

    monkeypatch.setenv("HARDWARE_SPLICER_STATE_DIR", str(tmp_path))
    monkeypatch.setenv("HARDWARE_SPLICER_ALLOWANCE", "")
    monkeypatch.setenv("HARDWARE_SPLICER_AUTOSTART", "0")
    app = FastAPI()
    app.include_router(create_builds_router())
    client = TestClient(app)
    assert "more than two hours" in client.get("/v1/builds").json()["takes"]
    build_id = "aaaaaaaaaaaa"
    job = builds.root() / build_id
    job.mkdir(parents=True)
    journal = builds.receipts()
    lease = journal.begin({"id": build_id, "kind": "build", "state": "running", "stage": "designing", "title": "Box", "job_dir": str(job), "request": {"goal": "a box", "have": []}, "turns": [], "result": None,
                           "started_at": time.time() - 7300, "moves": [{"at": time.time(), "from": "Claude", "to": "Gemini Neon", "why": "its allowance is used up"}]})
    got = client.get(f"/v1/builds/{build_id}").json()
    import os
    os.close(lease)
    assert got["took"].startswith("2 h 2 min so far") and "its allowance is used up" in got["move_says"]
