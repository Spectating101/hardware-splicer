"""Claude as a text model through Claude Code's headless mode, on the owner's Claude plan (no API billing).

``claude -p`` signed in with a Pro or Max plan draws on the plan's usage limits. Two things keep it that way and keep it
small:
- ANTHROPIC_API_KEY is removed from the child's environment: in -p mode a set key always wins and bills the API.
- No tools, no MCP servers, no settings, skills or CLAUDE.md files, a short system prompt and no saved session: a bare
  call carries Claude Code's whole setup (about 100k tokens); this one carries about 600.
The reply is a proposal like any model text; it passes HS's checks before it counts for anything.
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import tempfile
from typing import Any

DEFAULT_CLAUDE_MODEL = "haiku"
_SYSTEM = "You answer engineering questions for a hardware tool. Reply with the answer only."


def claude_cli_binary() -> str:
    return os.getenv("HARDWARE_SPLICER_CLAUDE_CLI") or "claude"


def claude_cli_configured() -> bool:
    return shutil.which(claude_cli_binary()) is not None


def claude_model(model: str | None = None) -> str:
    return model or os.getenv("HARDWARE_SPLICER_CLAUDE_MODEL") or DEFAULT_CLAUDE_MODEL


def call_claude_cli_chat(prompt: str, *, model: str | None = None, stage: str | None = None, temperature: float = 0,
                         json_mode: bool = False, timeout_s: int = 120, system: str | None = None) -> dict[str, Any]:
    binary = claude_cli_binary()
    if shutil.which(binary) is None:
        return {"ok": False, "error": "claude_cli_unavailable", "message": "claude (Claude Code) not on PATH."}
    selected = claude_model(model)
    text = prompt
    if json_mode:
        text += "\n\nReturn ONLY a single valid JSON object. No Markdown fences or explanatory prose."
    argv = [binary, "-p", text, "--output-format", "json", "--max-turns", "1", "--model", selected, "--tools", "",
            "--strict-mcp-config", "--setting-sources", "", "--disable-slash-commands", "--no-session-persistence",
            "--system-prompt", system or _SYSTEM]
    env = {k: v for k, v in os.environ.items() if k != "ANTHROPIC_API_KEY"}  # a set key would bill the API
    try:
        with tempfile.TemporaryDirectory(prefix="hs-claude-text-") as workspace:
            done = subprocess.run(argv, cwd=workspace, env=env, stdin=subprocess.DEVNULL, capture_output=True, text=True,
                                  timeout=max(int(timeout_s), 1), check=False)
    except subprocess.TimeoutExpired:
        return {"ok": False, "error": "claude_cli_timeout"}
    except OSError as exc:
        return {"ok": False, "error": "claude_cli_spawn_failed", "message": type(exc).__name__}
    try:
        payload = json.loads(done.stdout)
    except ValueError:
        return {"ok": False, "error": "claude_cli_nonzero_exit" if done.returncode else "claude_cli_bad_output"}
    if payload.get("is_error") or done.returncode:
        detail = str(payload.get("result") or payload.get("subtype") or "").lower()
        limited = any(w in detail for w in ("limit", "quota", "usage"))
        return {"ok": False, "error": "claude_cli_usage_limit" if limited else "claude_cli_error", "detail": detail[:200]}
    content = str(payload.get("result") or "").strip()
    if content.startswith("```"):
        content = "\n".join(content.splitlines()[1:-1]).strip()
    if not content:
        return {"ok": False, "error": "claude_cli_empty_response"}
    if json_mode:
        try:
            if not isinstance(json.loads(content), dict):
                raise ValueError("not a JSON object")
        except ValueError:
            return {"ok": False, "error": "claude_cli_invalid_json"}
    usage = payload.get("usage") or {}
    return {"ok": True, "provider": "claude_cli", "model": selected, "content": content,
            "usage": {"input_tokens": usage.get("input_tokens"), "output_tokens": usage.get("output_tokens"),
                      "billing": "Claude plan usage limits, not API billing"}}


RESEARCH_TOOLS = ("WebSearch", "WebFetch")


def call_claude_cli_research(prompt: str, *, model: str | None = None, max_turns: int = 30, timeout_s: int = 900,
                             system: str | None = None) -> dict[str, Any]:
    """Claude with web search and fetch and nothing else (no files, no shell), on the plan, for gathering sources.

    Whatever it returns is a claim: callers fetch the sources themselves before any of it counts."""
    binary = claude_cli_binary()
    if shutil.which(binary) is None:
        return {"ok": False, "error": "claude_cli_unavailable", "message": "claude (Claude Code) not on PATH."}
    selected = claude_model(model)
    tools = ",".join(RESEARCH_TOOLS)
    argv = [binary, "-p", prompt + "\n\nReturn ONLY a single valid JSON object. No Markdown fences or explanatory prose.",
            "--output-format", "json", "--max-turns", str(int(max_turns)), "--model", selected, "--tools", tools,
            "--allowedTools", tools, "--strict-mcp-config", "--setting-sources", "", "--disable-slash-commands",
            "--no-session-persistence", "--system-prompt", system or _SYSTEM]
    env = {k: v for k, v in os.environ.items() if k != "ANTHROPIC_API_KEY"}  # a set key would bill the API
    try:
        with tempfile.TemporaryDirectory(prefix="hs-claude-research-") as workspace:
            done = subprocess.run(argv, cwd=workspace, env=env, stdin=subprocess.DEVNULL, capture_output=True, text=True,
                                  timeout=max(int(timeout_s), 1), check=False)
    except subprocess.TimeoutExpired:
        return {"ok": False, "error": "claude_cli_timeout"}
    except OSError as exc:
        return {"ok": False, "error": "claude_cli_spawn_failed", "message": type(exc).__name__}
    try:
        payload = json.loads(done.stdout)
    except ValueError:
        return {"ok": False, "error": "claude_cli_nonzero_exit" if done.returncode else "claude_cli_bad_output"}
    if payload.get("is_error") or done.returncode:
        detail = str(payload.get("result") or payload.get("subtype") or "").lower()
        limited = any(w in detail for w in ("limit", "quota", "usage"))
        return {"ok": False, "error": "claude_cli_usage_limit" if limited else "claude_cli_error", "detail": detail[:200]}
    content = str(payload.get("result") or "").strip()
    if content.startswith("```"):
        content = "\n".join(content.splitlines()[1:-1]).strip()
    return {"ok": bool(content), "provider": "claude_cli", "model": selected, "content": content,
            "turns": payload.get("num_turns"), **({} if content else {"error": "claude_cli_empty_response"})}
