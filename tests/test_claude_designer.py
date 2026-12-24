"""Claude Code as a designer: on the owner's plan or not at all, and off until he says so."""
from __future__ import annotations

import json
import os
import time

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from hardware_splicer import allowance, build_flow, builds, circuit_read, claude_designer as cd, stoppable
from hardware_splicer.builds_api import create_builds_router

PLAN = {"loggedIn": True, "authMethod": "claude.ai", "apiProvider": "firstParty", "subscriptionType": "max"}
OFF = {"type": "rate_limit_event", "rate_limit_info": {"status": "allowed", "overageStatus": "rejected", "isUsingOverage": False}}
END = {"type": "result", "subtype": "success", "is_error": False, "result": "wrote it"}


@pytest.fixture
def claude(tmp_path, monkeypatch):
    """A stand-in for the program: it says who is signed in, writes a file, and prints the lines it is given."""
    monkeypatch.setenv("HARDWARE_SPLICER_STATE_DIR", str(tmp_path / "state"))
    monkeypatch.setenv("HARDWARE_SPLICER_AUTOSTART", "0")
    monkeypatch.setenv("HARDWARE_SPLICER_ALLOWANCE", "")
    monkeypatch.setenv("HARDWARE_SPLICER_CLAUDE_HOME", str(tmp_path))
    monkeypatch.setenv("ANTHROPIC_API_KEY", "would-bill")
    monkeypatch.setenv("CLAUDE_CODE_USE_BEDROCK", "1")
    program = tmp_path / "claude"
    monkeypatch.setenv("HARDWARE_SPLICER_CLAUDE_CLI", str(program))

    def set_up(login=PLAN, extra=False, seen=None, lines=(OFF, END)):
        (tmp_path / "login.json").write_text(json.dumps(login))
        (tmp_path / "lines").write_text("".join(json.dumps(x) + "\n" for x in lines))
        (tmp_path / ".claude.json").write_text(json.dumps({"oauthAccount": {"hasExtraUsageEnabled": extra}, "cachedUsageUtilization": {
            "fetchedAtMs": 1000 * (seen or time.time()), "utilization": {"extra_usage": {"is_enabled": extra}}}}))
        program.write_text(f'#!/bin/sh\nif [ "$1" = auth ]; then cat {tmp_path}/login.json; exit; fi\nenv > {tmp_path}/env; echo "$@" > {tmp_path}/argv; cat > /dev/null; mkdir -p design; echo x > design/a.md; cat {tmp_path}/lines\n')
        program.chmod(0o755)
    def meter(hours=80.0, week=60.0, seen=None):
        table = {cd.METER: {"session": {"left": hours, "resets_at": time.time() + 3600, "seen": seen or time.time()}, "week": {"left": week, "resets_at": time.time() + 9e4, "seen": seen or time.time()}}}
        monkeypatch.setattr(allowance, "read", lambda fresh=False: table)
        return table
    set_up()
    meter()
    set_up.at, set_up.meter = tmp_path, meter
    return set_up


def _turn(claude):
    ws = claude.at / "ws"
    ws.mkdir(exist_ok=True)
    return cd.claude_designer()(ws, "design it"), ws


def test_a_turn_runs_with_file_tools_only_and_nothing_that_could_be_billed(claude):
    said, ws = _turn(claude)
    assert said["ok"] and said["said"] == "wrote it" and (ws / "design/a.md").is_file()
    env, argv = (claude.at / "env").read_text(), (claude.at / "argv").read_text()
    assert "would-bill" not in env and "BEDROCK" not in env
    assert "--tools Read,Write,Edit,Glob,Grep" in argv and "Bash" not in argv and "--strict-mcp-config" in argv


@pytest.mark.parametrize("how, why", [
    ({"login": {"loggedIn": False}}, "not signed in"), ({"login": {**PLAN, "authMethod": "api_key"}}, "could be billed"),
    ({"extra": True}, "Extra usage is on"), ({"seen": 1.0}, "more than a week old")])
def test_no_turn_is_made_unless_it_is_certain_who_pays(claude, how, why):
    claude(**how)
    said, _ = _turn(claude)
    assert not said["ok"] and why in said["error"] and not (claude.at / "argv").exists()


@pytest.mark.parametrize("info", [{"isUsingOverage": True}, {"overageStatus": "allowed", "isUsingOverage": False}])
def test_a_reply_that_speaks_of_extra_usage_ends_it_and_switches_the_lane_off(claude, info):
    cd.turn(True)
    claude(lines=({"type": "rate_limit_event", "rate_limit_info": info}, END))
    said, _ = _turn(claude)
    assert not said["ok"] and "extra usage is on" in said["error"] and not cd.is_on()


def test_the_lane_is_off_until_the_owner_turns_it_on(claude):
    app = FastAPI()
    app.include_router(create_builds_router())
    client = TestClient(app)
    ids = lambda: [d["id"] for d in client.get("/v1/builds").json()["designers"]]  # noqa: E731
    assert cd.LANE not in ids() and client.get("/v1/builds/designers/claude").json()["on"] is False
    claude(extra=True)
    refused = client.post("/v1/builds/designers/claude", json={"on": True})
    assert refused.status_code == 409 and "cost money" in refused.json()["detail"] and cd.LANE not in ids()
    claude()
    assert client.post("/v1/builds/designers/claude", json={"on": True}).json()["on"] and ids()[0] == cd.LANE
    assert builds._designers({"chosen": ""})[0] == cd.LANE  # the strongest one designs first once it is allowed
    client.post("/v1/builds/designers/claude", json={"on": False})
    assert cd.LANE not in ids() and os.environ["ANTHROPIC_API_KEY"] == "would-bill"


@pytest.mark.parametrize("how, why", [({"hours": 24.0}, "24% left, and HS stops at 25%"), ({"seen": 1.0}, "cannot see"), ({"week": 3.0}, "3% of Claude's week")])
def test_the_owners_part_of_the_five_hours_is_left_alone(claude, how, why):
    cd.turn(True)
    claude.meter(**how)
    said, _ = _turn(claude)
    assert not said["ok"] and why in said["error"] and not (claude.at / "argv").exists() and not cd.ready()
    assert build_flow.SPENT.search(said["error"]) and not allowance.SIGNED_OUT.search(said["error"])  # the next designer takes over, and nobody is called signed out
    row = allowance.lane(cd.LANE, allowance.read())
    assert not row["ready"] and why in row["says"] and why in circuit_read.fresh_claude()[1] and why in cd.about()["rests"]


def test_the_floor_is_the_owners_to_change_and_survives_the_switch(claude):
    app = FastAPI()
    app.include_router(create_builds_router())
    client = TestClient(app)
    send = lambda **body: client.post("/v1/builds/designers/claude", json=body)  # noqa: E731
    assert send(on=True).json()["floor"] == 25 and cd.ready()
    got = send(floor=85).json()
    assert got["on"] and got["floor"] == 85 and "80% left, and HS stops at 85%" in got["rests"] and not cd.ready()
    send(on=False)
    assert send(on=True).json()["floor"] == 85
    assert send(floor=120).status_code == 422 and send(floor="all").status_code == 422 and send(floor=True).status_code == 422 and cd.floor() == 85


def test_a_turn_ends_when_the_five_hours_fall_under_the_floor(claude, monkeypatch):
    slow = claude.at / "claude"
    slow.write_text(slow.read_text() + "sleep 60\n")
    use = {"input_tokens": 1000, "cache_read_input_tokens": 5000, "output_tokens": 200}
    claude_lines = [OFF, {"type": "assistant", "message": {"id": "m1", "usage": use}}, {"type": "assistant", "message": {"id": "m1", "usage": use}}]
    (claude.at / "lines").write_text("".join(json.dumps(x) + "\n" for x in claude_lines))
    monkeypatch.setattr(cd, "WATCH_S", 0.0)
    drops = {"n": 0}
    real = allowance.read

    def read(fresh=False):
        drops["n"] += fresh
        return claude.meter(20.0) if fresh else real()
    monkeypatch.setattr(allowance, "read", read)
    began = time.time()
    said, ws = _turn(claude)
    assert not said["ok"] and "20% left" in said["error"] and time.time() - began < 40 and drops["n"]
    row = json.loads((claude.at / "state/claude_used.jsonl").read_text())
    assert (row["read"], row["written"]) == (6000, 200)  # one reply printed twice is counted once


def test_stop_ends_a_turn_of_claude_too(claude):
    (claude.at / "claude").write_text((claude.at / "claude").read_text() + "sleep 60\n")
    (claude.at / "lines").write_text(json.dumps(OFF) + "\n")
    token = stoppable.STOP.set(lambda: True)
    try:
        assert stoppable.STOPPED in _turn(claude)[0]["error"]
    finally:
        stoppable.STOP.reset(token)


def test_what_a_design_took_is_added_up_and_said(claude):
    calls = []
    token = cd.USED.set(calls.append)
    try:
        claude(lines=(OFF, {**END, "usage": {"input_tokens": 20_000, "cache_read_input_tokens": 380_000, "output_tokens": 12_000}}))
        _turn(claude)
        claude.meter(55.0)
        _turn(claude)
    finally:
        cd.USED.reset(token)
    total = cd.add_up(cd.add_up({}, calls[0]), calls[1])
    says = cd.spent_says(total)
    assert "asked 2 times" in says and "800,000 tokens read, 24,000 written" in says and "from 80% to 55% left" in says and "your own use" in says
    full = cd.add_up(total, {**calls[1], "left_before": 100, "left_after": 98})
    assert "five hours went" not in cd.spent_says(full)  # they were filled up in between, so the two figures say nothing together
    assert cd.spent_says(None) is None and cd.spent_says({}) is None


def test_claude_reads_first_when_it_may_and_not_at_all_otherwise(claude, monkeypatch):
    asked = []
    read = lambda text, model, account, **k: asked.append(model) or {"ran": model != "claude", "why": "the model's reply was not the JSON asked for"}  # noqa: E731
    cd.turn(True)
    assert build_flow.first_answer(read, "x", builds.READERS)["read_by"] == "cli-helium:b" and asked == ["claude", "cli-helium"]
    asked.clear()
    claude.meter(10.0)
    build_flow.first_answer(read, "x", builds.READERS)
    assert asked == ["cli-helium"]
    claude.meter()
    assert cd.answers("say it") == "wrote it" and "--max-turns 1" in (claude.at / "argv").read_text()
