"""A designer for ``machine_agent_loop`` that is the installed Claude Code, on the owner's flat Claude plan and on nothing else.

Off until the owner turns it on. How it is paid for, from Anthropic's own pages (read 24 December 2026):
- "when you're signed in with your Claude plan, the Agent SDK and ``claude -p`` still draw from your subscription limits"
  (support.claude.com/en/articles/15036540).
- With usage credits off, "you'll only have access to your plan's included usage" (support.claude.com/en/articles/12429409): at the limit it stops.
- With an API key in the environment ``-p`` always uses the key, and that is billed (code.claude.com/docs/en/authentication).
So before every turn HS checks that the login is a plan login, that usage credits are off by Claude Code's own record, and hands the program an
environment with no key, token or cloud provider in it. If any of that is not certain the turn is not made. The first reply carries
Anthropic's own word on it (``overageStatus``: "rejected" when credits are off); if it says anything else the program is ended at once and
the lane switches itself off. One small call on 24 December 2026 showed: no API key, the plan's five-hour window, "rejected".

Claude gets file tools only, inside the workspace: no shell, no web, no MCP, none of the owner's settings.
"""
from __future__ import annotations

import json
import os
import shutil
import signal
import subprocess
import threading
import time
from pathlib import Path
from typing import Any, Callable

from .state_paths import state_dir

LANE = "claude-opus:main"
TOOLS = "Read,Write,Edit,Glob,Grep"
RECORD_GOOD_FOR_S = 7 * 86400.0
_PASSED = ("PATH", "LANG", "LC_ALL", "USER", "LOGNAME", "SHELL", "TMPDIR", "TERM", "HTTPS_PROXY", "NO_PROXY", "SSL_CERT_FILE")
EXPLAIN = ("Claude Code on this machine designs, on your own Claude plan. It uses up the plan's five-hour and weekly allowance, the same one you use yourself: a design may take a good part of "
           "five hours' worth. With it on, a fresh Claude also reads designs and their circuits for mistakes. It never uses an API key, and HS does not start it unless extra usage is off in your Claude settings, so it cannot cost anything on top.")


def _switch() -> Path:
    return state_dir() / "claude_lane.json"


def about() -> dict[str, Any]:
    """Everything the switch in the app needs to say."""
    on = is_on()
    can, why = certain()
    return {"on": on, "can": can, "why": why or None, "explain": EXPLAIN}


def is_on() -> bool:
    try:
        return json.loads(_switch().read_text(encoding="utf-8")).get("on") is True
    except (OSError, ValueError, AttributeError):
        return False


def turn(on: bool, why: str = "") -> None:
    _switch().parent.mkdir(parents=True, exist_ok=True)
    _switch().write_text(json.dumps({"on": bool(on), "at": time.time(), **({"why": why} if why else {})}) + "\n", encoding="utf-8")


def _home() -> Path:
    return Path(os.environ.get("HARDWARE_SPLICER_CLAUDE_HOME") or os.environ.get("HOME") or Path.home())


def _binary() -> str | None:
    return shutil.which(os.environ.get("HARDWARE_SPLICER_CLAUDE_CLI") or "claude")


def environment() -> dict[str, str]:
    """The few variables the program needs. A key, a token or a cloud provider's settings would change who pays, so nothing else is passed."""
    return {**{k: os.environ[k] for k in _PASSED if k in os.environ}, "HOME": str(_home())}


def certain(now: float | None = None) -> tuple[bool, str]:
    """(whether a turn can only draw on the plan, why not in plain words). Costs no model call."""
    now = time.time() if now is None else now
    binary = _binary()
    if binary is None:
        return False, "Claude Code is not installed on this machine."
    try:
        said = subprocess.run([binary, "auth", "status"], env=environment(), capture_output=True, text=True, timeout=60, stdin=subprocess.DEVNULL)
        login = json.loads(said.stdout)
    except (OSError, ValueError, subprocess.TimeoutExpired):
        return False, "Claude Code did not say who is signed in."
    if not login.get("loggedIn"):
        return False, "Claude Code is not signed in. Run claude once in a terminal and sign in with your plan."
    if login.get("authMethod") != "claude.ai" or login.get("apiProvider") != "firstParty" or login.get("subscriptionType") not in ("pro", "max", "ultra"):
        return False, "Claude Code is signed in with something other than a Claude plan, which could be billed."
    try:
        record = json.loads((_home() / ".claude.json").read_text(encoding="utf-8"))
        usage = record["cachedUsageUtilization"]
        extra, seen = usage["utilization"]["extra_usage"], float(usage["fetchedAtMs"]) / 1000.0
        off = extra["is_enabled"] is False and (record.get("oauthAccount") or {}).get("hasExtraUsageEnabled") is not True
    except (OSError, ValueError, KeyError, TypeError):
        return False, "HS cannot see whether extra usage is off for this Claude account. Open Claude Code, type /usage once, and try again."
    if not off:
        return False, "Extra usage is on for this Claude account, so a design could cost money. Turn it off in Claude's settings under Usage first."
    if now - seen > RECORD_GOOD_FOR_S:
        return False, "What HS knows of this Claude account's extra usage is more than a week old. Open Claude Code, type /usage once, and try again."
    return True, ""


def paid(event: dict[str, Any]) -> bool:
    """Whether a line of the program's output says usage credits are paying, or would once the plan's limit is reached."""
    info = event.get("rate_limit_info") if event.get("type") == "rate_limit_event" else None
    return isinstance(info, dict) and bool(info.get("isUsingOverage") or str(info.get("overageStatus") or "").startswith("allowed"))


def ready() -> bool:
    """Whether the owner has turned this on and a turn can only draw on the plan."""
    return is_on() and certain()[0]


def reader(model: str = "opus", timeout_s: int = 1200) -> Callable[[Path, str], str]:
    """A fresh Claude that reads a folder and changes nothing: no memory of the design's making, and reading tools only."""
    def judge(view: Path, question: str) -> str:
        got = claude_designer(model, timeout_s, max_turns=40, tools="Read,Glob,Grep", most_chars=24_000)(view, question)
        return got["said"] if got["ok"] else f"Not read: Claude did not answer ({got['error']}). No verdict."
    return judge


def claude_designer(model: str = "opus", timeout_s: int = 3000, max_turns: int = 80, tools: str = TOOLS, most_chars: int = 4000) -> Callable[[Path, str], dict[str, Any]]:
    def design(ws: Path, prompt: str) -> dict[str, Any]:
        began = time.time()

        def failed(why: str) -> dict[str, Any]:
            return {"ok": False, "seconds": int(time.time() - began), "said": "", "error": why}

        sure, why = certain()
        if not sure:
            return failed(f"not eligible: {why}")
        argv = [str(_binary()), "-p", "--output-format", "stream-json", "--verbose", "--model", model, "--max-turns", str(max_turns), "--tools", tools,
                "--permission-mode", "acceptEdits", "--permission-prompts", "none", "--strict-mcp-config", "--setting-sources", "", "--disable-slash-commands", "--no-session-persistence"]
        try:
            run = subprocess.Popen(argv, cwd=ws, env=environment(), stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True, start_new_session=True)
        except OSError as exc:
            return failed(f"Claude Code did not start: {type(exc).__name__}")
        end: dict[str, Any] = {}
        limits: dict[str, Any] = {}
        late = threading.Timer(timeout_s, lambda: _kill(run))
        late.start()
        try:
            run.stdin.write(prompt)
            run.stdin.close()
            for line in run.stdout:
                try:
                    event = json.loads(line)
                except ValueError:
                    continue
                if not isinstance(event, dict):
                    continue
                if paid(event):
                    turn(False, "Claude said that extra usage is on for this account, so HS ended the turn and switched this designer off.")
                    return failed("not eligible: extra usage is on for this Claude account; this designer is now off")
                if event.get("type") == "rate_limit_event":
                    limits = event.get("rate_limit_info") or {}
                if event.get("type") == "result":
                    end = event
        except (OSError, BrokenPipeError):
            pass
        finally:
            late.cancel()
            _kill(run)
        if not end:
            return failed("Claude Code ended without an answer" if time.time() - began < timeout_s - 5 else f"Claude Code was still at it after {timeout_s // 60} minutes")
        text = str(end.get("result") or "")
        ok = not end.get("is_error")
        return {"ok": ok, "seconds": int(time.time() - began), "said": text[-most_chars:], "error": None if ok else (text or str(end.get("subtype")))[:400], "limits": limits}
    return design


def _kill(run: subprocess.Popen) -> None:
    if run.poll() is None:
        try:
            os.killpg(run.pid, signal.SIGKILL)
        except (OSError, ProcessLookupError):
            pass
    run.wait()
