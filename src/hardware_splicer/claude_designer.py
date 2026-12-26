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

The owner works with the same allowance. HS makes no call while the plan's five hours stand under the floor he set (25% at first), nor while it cannot see them, and it ends a
turn that is under way when they fall below it: what the turn wrote stays, and the next designer goes on from there. What each call used is written down (``claude_used.jsonl``).

Claude gets file tools only, inside the workspace: no shell, no MCP, none of the owner's settings; the web only where a device is looked up (``map_maker``).
"""
from __future__ import annotations

import contextvars
import json
import os
import shutil
import signal
import subprocess
import tempfile
import threading
import time
from pathlib import Path
from typing import Any, Callable

from . import allowance, stoppable
from .state_paths import state_dir

LANE = "claude-opus:main"
METER = "claude:main"
TOOLS = "Read,Write,Edit,Glob,Grep"
RECORD_GOOD_FOR_S = 7 * 86400.0
FLOOR = 25            # per cent of the plan's five hours that stay the owner's, until he says otherwise
SEEN_FOR_S = 2700.0   # a reading of the five hours older than this says nothing about now
WATCH_S = 180.0       # how often they are looked at while a turn is under way; the meter itself is asked no more often than that
OFF = "Claude is switched off here. To let it in, press New, then Change beside who works on it; it uses your own Claude plan, never more than that."
SHORT = "Claude's five hours are under the floor"
# told of every call that was made: the build that is under way keeps the sum for its page
USED: contextvars.ContextVar[Callable[[dict[str, Any]], None] | None] = contextvars.ContextVar("hs_claude_used", default=None)
_PASSED = ("PATH", "LANG", "LC_ALL", "USER", "LOGNAME", "SHELL", "TMPDIR", "TERM", "HTTPS_PROXY", "NO_PROXY", "SSL_CERT_FILE")
EXPLAIN = ("Claude Code on this machine designs, on your own Claude plan. It uses up the plan's five-hour and weekly allowance, the same one you use yourself: a design may take a good part of "
           "five hours' worth. With it on, a fresh Claude also reads designs and their circuits for mistakes, and looks up a device when you ask it to. It never uses an API key, and HS does not start it unless extra usage is off in your Claude settings, so it cannot cost anything on top.")


def _switch() -> Path:
    return state_dir() / "claude_lane.json"


def about() -> dict[str, Any]:
    """Everything the switch in the app needs to say."""
    on = is_on()
    can, why = certain()
    rests = "" if not on or not can else enough()[1]
    return {"on": on, "can": can, "why": why or None, "explain": EXPLAIN, "floor": floor(), "rests": rests or None, **left()}


def _settings() -> dict[str, Any]:
    try:
        said = json.loads(_switch().read_text(encoding="utf-8"))
        return said if isinstance(said, dict) else {}
    except (OSError, ValueError):
        return {}


def is_on() -> bool:
    return _settings().get("on") is True


def turn(on: bool, why: str = "") -> None:
    _switch().parent.mkdir(parents=True, exist_ok=True)
    kept = {"floor": _settings()["floor"]} if "floor" in _settings() else {}
    _switch().write_text(json.dumps({"on": bool(on), "at": time.time(), **kept, **({"why": why} if why else {})}) + "\n", encoding="utf-8")


def floor() -> int:
    said = _settings().get("floor")
    return said if isinstance(said, int) and not isinstance(said, bool) and 0 <= said <= 95 else FLOOR


def set_floor(per_cent: int) -> None:
    if isinstance(per_cent, bool) or not isinstance(per_cent, int) or not 0 <= per_cent <= 95:
        raise ValueError("The floor is a whole number from 0 to 95.")
    _switch().parent.mkdir(parents=True, exist_ok=True)
    _switch().write_text(json.dumps({**_settings(), "on": is_on(), "floor": per_cent}) + "\n", encoding="utf-8")


def left(now: float | None = None, fresh: bool = False) -> dict[str, Any]:
    """{left, week, resets_at}: per cent of the plan's five hours and of its week, None where HS cannot see them or saw them too long ago."""
    now = time.time() if now is None else now
    seen = allowance.read(fresh=fresh).get(METER) or {}
    hours, week = seen.get("session"), seen.get("week")
    known = lambda w: isinstance(w, dict) and now - float(w.get("seen") or now) <= SEEN_FOR_S  # noqa: E731
    full = lambda w: 100.0 if w.get("resets_at") and w["resets_at"] <= now else w["left"]  # noqa: E731
    return {"left": round(full(hours)) if known(hours) else None, "week": round(full(week)) if known(week) else None, "resets_at": hours.get("resets_at") if known(hours) else None}


def enough(now: float | None = None, fresh: bool = False) -> tuple[bool, str]:
    """(whether HS may make a call now, why not in plain words)."""
    has = left(now, fresh)
    if has["left"] is None:
        return False, "HS cannot see how much of Claude's five hours is left, so it leaves them alone."
    if has["left"] < floor():
        back = f" They are full again at {allowance.clock(has['resets_at'], now)}." if has["resets_at"] else ""
        return False, f"{SHORT} you set: {has['left']}% left, and HS stops at {floor()}%.{back}"
    if has["week"] is not None and has["week"] < 5:
        return False, f"Only {has['week']}% of Claude's week is left, so HS leaves it alone."
    return True, ""


def spent_says(used: dict[str, Any] | None) -> str | None:
    """What a design took of the plan, for its page."""
    if not used or not used.get("calls"):
        return None
    n = lambda v: f"{v / 1e6:.1f} million" if v >= 1e6 else f"{round(v, -3):,}" if v >= 1000 else str(v)  # noqa: E731
    says = f"Claude was asked {used['calls']} time{'' if used['calls'] == 1 else 's'} for this: {n(used['read'])} tokens read, {n(used['written'])} written, {max(1, round(used['seconds'] / 60))} minutes."
    a, z = used.get("left_before"), used.get("left_after")
    if a is not None and z is not None and z <= a and not used.get("filled_up"):
        says += f" Meanwhile your plan's five hours went from {a}% to {z}% left; your own use of Claude in that time is in it."
    return says + " It cost nothing on top of your plan."


def add_up(sum_: dict[str, Any], call: dict[str, Any]) -> dict[str, Any]:
    """One more call in a build's sum."""
    out = {k: sum_.get(k, 0) + call[k] for k in ("read", "written", "seconds")} | {"calls": sum_.get("calls", 0) + 1, "left_before": sum_.get("left_before", call["left_before"]), "left_after": call["left_after"]}
    last = sum_.get("left_after")
    return out | {"filled_up": bool(sum_.get("filled_up") or any(a is not None and z is not None and z > a for a, z in ((last, call["left_before"]), (call["left_before"], call["left_after"]))))}


_COUNTED = ("input_tokens", "cache_read_input_tokens", "cache_creation_input_tokens", "output_tokens")


def _write_down(what: str, end: dict[str, Any], seconds: float, before: int | None) -> None:
    use = end.get("usage") if isinstance(end.get("usage"), dict) else {}
    number = lambda k: int(use[k]) if isinstance(use.get(k), (int, float)) else 0  # noqa: E731
    row = {"at": time.strftime("%Y-%m-%d %H:%M:%S"), "what": what, "seconds": round(seconds), "read": number("input_tokens") + number("cache_read_input_tokens") + number("cache_creation_input_tokens"),
           "new": number("input_tokens") + number("cache_creation_input_tokens"), "written": number("output_tokens"), "left_before": before, "left_after": left()["left"]}
    try:
        state_dir().mkdir(parents=True, exist_ok=True)
        with (state_dir() / "claude_used.jsonl").open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(row) + "\n")
    except OSError:
        pass
    if told := USED.get():
        told(row)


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
    """Whether the owner has turned this on, his five hours are above the floor, and a turn can only draw on the plan."""
    return is_on() and enough()[0] and certain()[0]


def why_not() -> str:
    """Why a fresh Claude cannot read now, in plain words; empty when it can."""
    if not is_on():
        return OFF
    may, why = enough()
    return why if not may else certain()[1]


def answers(prompt: str, model: str = "opus", timeout_s: int = 170) -> str:
    """One question, one answer, with no tools and no files. For a short reading; a RuntimeError says why there is none."""
    with tempfile.TemporaryDirectory(prefix="hs_claude_") as empty:
        got = claude_designer(model, timeout_s, max_turns=1, tools="", most_chars=60_000, what="a reading")(Path(empty), prompt)
    if not got["ok"]:
        raise RuntimeError(str(got["error"])[:300])
    return got["said"]


def reader(model: str = "opus", timeout_s: int = 1200) -> Callable[[Path, str], str]:
    """A fresh Claude that reads a folder and changes nothing: no memory of the design's making, and reading tools only."""
    def judge(view: Path, question: str) -> str:
        got = claude_designer(model, timeout_s, max_turns=40, tools="Read,Glob,Grep", most_chars=24_000, what="a second reading")(view, question)
        return got["said"] if got["ok"] else f"Not read: Claude did not answer ({got['error']}). No verdict."
    return judge


def claude_designer(model: str = "opus", timeout_s: int = 3000, max_turns: int = 80, tools: str = TOOLS, most_chars: int = 4000, what: str = "a design", allow: str = "") -> Callable[[Path, str], dict[str, Any]]:
    def design(ws: Path, prompt: str) -> dict[str, Any]:
        began = time.time()

        def failed(why: str) -> dict[str, Any]:
            return {"ok": False, "seconds": int(time.time() - began), "said": "", "error": why}

        sure, why = certain()
        if not sure:
            return failed(f"not eligible: {why}")
        may, why = enough()
        if not may:
            return failed(why)
        before = left()["left"]
        argv = [str(_binary()), "-p", "--output-format", "stream-json", "--verbose", "--model", model, "--max-turns", str(max_turns), "--tools", tools,
                "--permission-mode", "acceptEdits", "--permission-prompts", "none", "--strict-mcp-config", "--setting-sources", "", "--disable-slash-commands", "--no-session-persistence",
                *(["--allowedTools", allow] if allow else [])]  # tools that would ask first, such as the web; files outside ``ws`` stay closed
        try:
            run = subprocess.Popen(argv, cwd=ws, env=environment(), stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True, start_new_session=True)
        except OSError as exc:
            return failed(f"Claude Code did not start: {type(exc).__name__}")
        end: dict[str, Any] = {}
        said_so_far: dict[str, dict[str, Any]] = {}  # what each reply used, for a turn that is ended before its sum comes
        limits: dict[str, Any] = {}
        late = threading.Timer(timeout_s, lambda: _kill(run))
        late.start()
        over, under = threading.Event(), []

        def watch() -> None:
            stopped = stop
            looked = time.time()
            while not over.wait(2.0):
                if stopped is not None and stopped():
                    under.append(stoppable.STOPPED)
                elif time.time() - looked >= WATCH_S:
                    looked = time.time()
                    if left(fresh=True)["left"] is not None and not (now_ := enough())[0]:
                        under.append(now_[1])
                if under:
                    _kill(run)
                    return
        stop = stoppable.STOP.get()
        threading.Thread(target=watch, daemon=True).start()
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
                if event.get("type") == "assistant" and isinstance(event.get("message"), dict) and isinstance(event["message"].get("usage"), dict):
                    said_so_far[str(event["message"].get("id"))] = event["message"]["usage"]
                if event.get("type") == "result":
                    end = event
        except (OSError, BrokenPipeError):
            pass
        finally:
            over.set()
            late.cancel()
            _kill(run)
        used = end if isinstance(end.get("usage"), dict) else {"usage": {k: sum(u[k] for u in said_so_far.values() if isinstance(u.get(k), (int, float))) for k in _COUNTED}}
        _write_down(what, used, time.time() - began, before)
        if under and not end:
            return failed(under[0])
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
