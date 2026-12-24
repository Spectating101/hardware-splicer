"""Claude Code as a designer: on the owner's plan or not at all, and off until he says so."""
from __future__ import annotations

import json
import os
import time

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from hardware_splicer import builds, claude_designer as cd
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
    set_up()
    set_up.at = tmp_path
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
