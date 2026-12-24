"""The tools of the older engine that an agent is no longer offered (24 Dec 2026), and that nothing HS says to an agent still sends it there.

Tried one by one on that day: hs_splice_build, "the primary splice path", gave a USB socket and an ESP32 for a fan, an Arduino and a 24 V supply;
hs_splice_golden_loop authorized power on readings it had made up; hs_compose got no module out of a sentence. Agents that pick by name landed there.
"""
from __future__ import annotations

import json
import re
from pathlib import Path

import pytest

from hardware_splicer import agent_job, agent_job_help, agent_job_mcp, engineering_toolbelt as tb, sdk, sdk_tools
from hardware_splicer.machine_agent_loop import ALLOWED_HS_TOOLS

ROOT = Path(__file__).resolve().parents[1]
OFFERED = set(sdk_tools.NAMES) | set(tb.TOOLS) | set(agent_job_mcp.TOOLS)
GONE = re.compile(r"\b(?:" + "|".join(sorted(sdk_tools.WITHDRAWN, key=len, reverse=True)) + r")\b")


def test_none_of_them_is_in_a_list():
    assert not set(sdk_tools.WITHDRAWN) & (OFFERED | ALLOWED_HS_TOOLS)
    assert {"hs_splice_build", "hs_splice_golden_loop", "hs_salvage_bringup", "hs_plan_salvage", "hs_compose", "hs_jarvis_build", "hs_synthesize_circuit"} <= set(sdk_tools.WITHDRAWN)


@pytest.mark.parametrize("name", sorted(sdk_tools.WITHDRAWN))
def test_a_call_by_name_runs_nothing_and_names_tools_that_are_offered(name, monkeypatch):
    for attribute in ("splice_build", "splice_golden_loop", "salvage_bringup", "plan_salvage", "compose_design", "jarvis_build", "synthesize_circuit"):
        monkeypatch.setattr(sdk, attribute, lambda *a, **k: pytest.fail("the old engine ran"))
    said, env = sdk_tools.call(name, {}), tb.call(name, {})
    assert said["ok"] is False and said["use_instead"] and set(said["use_instead"]) <= OFFERED
    assert not env["ok"] and all(tool in env["problems"][0] for tool in said["use_instead"])
    with pytest.raises(agent_job.JobError, match="no longer offered"):
        agent_job_help.show(name)


def test_the_web_api_says_so_too():
    pytest.importorskip("fastapi")
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from hardware_splicer.engineering_toolbelt_api import create_engineering_toolbelt_router

    app = FastAPI()
    app.include_router(create_engineering_toolbelt_router())
    web = TestClient(app)
    for path in ("/v1/toolbelt/hs_splice_build", "/v1/toolbelt/jobs/hs_splice_build"):
        got = web.post(path, json={})
        assert got.status_code == 410 and "hs_splice_map" in got.json()["detail"]
    assert web.post("/v1/toolbelt/hs_no_such_tool", json={}).status_code == 404


def test_no_description_and_no_card_sends_an_agent_there():
    told = {s["name"]: json.dumps(s) for s in [*sdk_tools.specs(), *agent_job_mcp.specs()]} | {t.name: t.description + json.dumps(t.schema) for t in tb.tool_specs()}
    assert {name: GONE.findall(text) for name, text in told.items() if GONE.search(text)} == {}
    card = sdk.sdk_info()["agent_handoff"]
    assert set(card["primary_tools"]) <= OFFERED and not GONE.search(json.dumps([card["recommended_flow"], card["primary_tools"]]))


def test_the_examples_of_the_quickstart_name_offered_tools_and_run():
    text = (ROOT / "docs" / "AGENT_QUICKSTART.md").read_text(encoding="utf-8")
    after = text[text.index("## 1. Start the API"):]
    assert not GONE.search(after)
    ran = 0
    for name, section in re.findall(r"### MCP \d+ — `(hs_\w+)`\n(.*?)(?=\n### |\n---)", after, re.S):
        assert name in OFFERED
        for example in re.findall(r"```json\n(.*?)```", section, re.S):
            env = tb.call(name, json.loads(example))
            assert env["ok"], (name, env["problems"])
            ran += 1
    assert ran >= 4
    body = json.loads(re.search(r"/v1/splice-maps/ask .*?-d '(\{.*?\})'", after, re.S).group(1))
    from hardware_splicer import splice_ask

    assert "can destroy it" in splice_ask.headline(splice_ask.answer(body))
