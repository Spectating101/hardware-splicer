"""Claude through Claude Code's headless mode: on the plan (never the API), lean, and first in HS's default chain."""
from __future__ import annotations

import json
import subprocess

from hardware_splicer.integrations import claude_cli_text_client as cc
from hardware_splicer.integrations import llm_text_client as llm


def _fake_run(seen, payload, code=0):
    def run(argv, **kw):
        seen.update(argv=argv, env=kw["env"], cwd=kw["cwd"])
        return subprocess.CompletedProcess(argv, code, stdout=json.dumps(payload), stderr="")
    return run


def test_call_strips_the_api_key_and_loads_no_tools_or_settings(monkeypatch):
    seen = {}
    monkeypatch.setenv("ANTHROPIC_API_KEY", "would-bill")
    monkeypatch.setattr(cc.shutil, "which", lambda _: "/usr/bin/claude")
    monkeypatch.setattr(cc.subprocess, "run", _fake_run(seen, {"result": '{"a": 1}', "usage": {"input_tokens": 3}}))
    out = cc.call_claude_cli_chat("q", json_mode=True)
    assert out["ok"] and out["provider"] == "claude_cli" and out["model"] == "haiku"
    assert "ANTHROPIC_API_KEY" not in seen["env"]
    argv = seen["argv"]
    for flag in ("--strict-mcp-config", "--disable-slash-commands", "--no-session-persistence"):
        assert flag in argv
    assert argv[argv.index("--tools") + 1] == "" and argv[argv.index("--setting-sources") + 1] == ""


def test_a_usage_limit_is_an_error_the_chain_can_pass_over(monkeypatch):
    monkeypatch.setattr(cc.shutil, "which", lambda _: "/usr/bin/claude")
    monkeypatch.setattr(cc.subprocess, "run", _fake_run({}, {"is_error": True, "result": "Usage limit reached"}, 1))
    out = cc.call_claude_cli_chat("q")
    assert out == {"ok": False, "error": "claude_cli_usage_limit", "detail": "usage limit reached"}
    assert llm._should_try_next_provider(out)


def test_the_default_chain_is_claude_then_agy_and_never_qwen(monkeypatch):
    monkeypatch.delenv("HARDWARE_SPLICER_LLM_PROVIDER", raising=False)
    monkeypatch.setattr(llm, "load_env_local", lambda: False)
    assert llm._provider_chain() == ["claude_cli", "agy"]
    monkeypatch.setenv("HARDWARE_SPLICER_LLM_PROVIDER", "qwen_then_agy")
    assert llm._provider_chain() == ["qwen", "agy"]  # only when named explicitly
