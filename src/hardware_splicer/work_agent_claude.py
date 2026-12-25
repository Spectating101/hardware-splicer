"""The plug for Claude Code, on the person's Claude plan and on nothing else. Who pays is settled by ``claude_designer``: its switch, its floor and its checks hold here too."""
from __future__ import annotations

import hashlib
import json
import shutil
import tempfile
import time
from pathlib import Path
from typing import Any

from . import allowance, claude_designer as plan, stoppable
from .work_agents import Plug, Turn, parsed
from .work_wall import AGENT_HOME

TOOLS = "Bash,Read,Write,Edit,Glob,Grep,WebSearch,WebFetch,Task,TodoWrite"
PASS_LEFT_S = 900.0
THINK_S = 900           # one question about some files
_WHAT = {"Read": "read", "Write": "write", "Edit": "write", "NotebookEdit": "write", "Bash": "run", "Glob": "find", "Grep": "find", "WebFetch": "open", "WebSearch": "search", "Task": "help", "Agent": "help"}
_QUIET = {"TodoWrite", "TaskCreate", "TaskUpdate", "TaskList", "BashOutput", "TaskOutput"}


class ClaudeCode(Plug):
    id, label, models = "claude-code", "Claude Code", ("opus", "sonnet", "fable", "haiku")
    pays = "your Claude plan, never more than it"
    goes_to = "Anthropic"
    can = {"shell": True, "web": True, "pictures": True, "resume": True, "hears": True}
    stays = orders_by_itself = True

    def __init__(self) -> None:
        self.passes: dict[str, bool] = {}      # marks of the passes given out, never the passes

    def ready(self) -> tuple[bool, str]:
        if not plan.is_on():
            return False, "Claude is switched off here. Let it in on the first page."
        may, why = plan.enough()
        return (False, why) if not may else plan.certain()

    def left(self) -> dict[str, Any]:
        has = plan.left()
        return {"says": f"{has['left']}% of your five hours and {has['week']}% of your week are left; HS stops at {plan.floor()}% of the five hours.", "resets_at": has["resets_at"],
                **({"full_again": allowance.clock(has["resets_at"])} if has["resets_at"] else {})} if has["left"] is not None else {}

    def reads(self) -> list[Path]:
        binary = plan._binary()
        return [Path(binary).resolve().parents[1]] if binary else []

    def argv(self, turn: Turn) -> list[str]:
        binary = Path(str(plan._binary())).resolve()
        # its home holds only its pass; the commands it runs never see that home, and its own reading tools are told to leave it
        rules = {"permissions": {"deny": [f"Read(/{AGENT_HOME}/**)", f"Edit(/{AGENT_HOME}/**)", "Read(//proc/**)", "WebFetch(domain:localhost)"]}}
        return [str(binary), "-p", "--input-format", "stream-json", "--output-format", "stream-json", "--verbose", "--model", turn.model or self.models[0], "--tools", TOOLS, "--allowedTools", f"{TOOLS},mcp__hs",
                "--permission-mode", "dontAsk", "--settings", json.dumps(rules), "--strict-mcp-config", "--mcp-config", json.dumps({"mcpServers": {"hs": {"command": turn.hs_mcp[0], "args": turn.hs_mcp[1:]}}}),
                "--setting-sources", "", "--disable-slash-commands", "--no-chrome", "--append-system-prompt", turn.orders, *(["--resume", turn.resume] if turn.resume else [])]

    def env(self) -> dict[str, str]:
        return {"CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC": "1", "DISABLE_AUTOUPDATER": "1", "ENABLE_CLAUDEAI_MCP_SERVERS": "false", "CLAUDE_CODE_DISABLE_AUTO_MEMORY": "1", "BASH_DEFAULT_TIMEOUT_MS": "300000", "BASH_MAX_TIMEOUT_MS": "1800000"}

    def _login(self) -> dict[str, Any]:
        try:
            return json.loads((plan._home() / ".claude/.credentials.json").read_text(encoding="utf-8"))["claudeAiOauth"]
        except (OSError, ValueError, KeyError, TypeError):
            return {}

    def files(self) -> dict[str, bytes]:
        """A pass that ends by itself within hours: the login without what renews it, and without any of the other logins kept in the same file."""
        login = self._login()
        if float(login.get("expiresAt") or 0) / 1000 - time.time() < PASS_LEFT_S:
            plan.answers("Say ok.", "haiku", 60)  # Claude Code renews its own login, outside, as it always does
            login = self._login()
        if not login.get("accessToken"):
            raise RuntimeError("Claude Code is not signed in")
        self.passes = {self._mark(login): True}
        return {".claude/.credentials.json": json.dumps({"claudeAiOauth": {**{k: v for k, v in login.items() if not k.startswith("refreshToken")}, "refreshToken": None}}).encode()}

    @staticmethod
    def _mark(login: dict[str, Any]) -> str:
        return hashlib.sha256(str(login.get("accessToken")).encode()).hexdigest()[:16]

    def stale(self, since: float) -> bool:
        return self._mark(self._login()) not in self.passes or float(self._login().get("expiresAt") or 0) / 1000 - time.time() < PASS_LEFT_S or time.time() - since > 6 * 3600

    def memory(self) -> tuple[str, ...]:
        return (".claude/projects",)

    def say(self, text: str, pictures: list[Path]) -> bytes:
        return (json.dumps({"type": "user", "message": {"role": "user", "content": [{"type": "text", "text": text}]}}, ensure_ascii=False) + "\n").encode()

    def think(self, text: str, files: list[Path], model: str, stopped: Any, web: bool = False) -> str:
        """A fresh Claude on the plan, with reading tools only, in a folder that holds these files and nothing else."""
        with tempfile.TemporaryDirectory(prefix="hs-look-") as folder:
            for f in files:
                shutil.copy2(f, Path(folder) / f.name)
            token = stoppable.STOP.set(stopped)
            try:
                more = "WebSearch,WebFetch" if web else ""
                got = plan.claude_designer(model or self.models[0], THINK_S, max_turns=60 if web else 30, tools=f"Read{',' + more if more else ''}", most_chars=120_000, what="a look at pictures", allow=more)(Path(folder), text)
            finally:
                stoppable.STOP.reset(token)
        if not got["ok"]:
            raise RuntimeError(f"Claude did not answer: {str(got['error'])[:300]}")
        return got["said"]

    def interrupt(self) -> bytes | None:
        return (json.dumps({"type": "control_request", "request_id": f"hs-{time.time_ns()}", "request": {"subtype": "interrupt"}}) + "\n").encode()

    def read(self, line: str) -> list[dict[str, Any]]:
        e = parsed(line)
        kind = e.get("type")
        if plan.paid(e):
            plan.turn(False, "Claude said that extra usage is on for this account, so HS ended the work and switched Claude off.")
            return [{"do": "pays", "says": "Extra usage is on for this Claude account, so going on could cost money. HS ended it and switched Claude off."}]
        if kind == "system" and e.get("subtype") == "init" and e.get("session_id"):
            return [{"do": "session", "id": e["session_id"]}]
        if kind == "assistant" and e.get("error") == "authentication_failed":  # the login was renewed outside, which ends every pass given out before
            return [{"do": "renew"}]
        inner = bool(e.get("parent_tool_use_id"))  # a helper's own steps: its answer is what counts
        blocks = (e.get("message") or {}).get("content") if isinstance(e.get("message"), dict) else None
        out: list[dict[str, Any]] = []
        for b in blocks if isinstance(blocks, list) and not inner else []:
            if not isinstance(b, dict):
                continue
            if kind == "assistant" and b.get("type") == "text":
                out.append({"do": "text", "text": b.get("text") or ""})
            elif kind == "assistant" and b.get("type") == "tool_use" and b.get("name") not in _QUIET:
                given = b.get("input") if isinstance(b.get("input"), dict) else {}
                what = _WHAT.get(str(b.get("name")), "tool")
                if what != "find":  # looking for a file is not news
                    out.append({"do": "step", "id": b.get("id"), "what": what, "name": b.get("name"), "path": given.get("file_path"), "command": given.get("command"), "url": given.get("url"), "query": given.get("query"), "says": given.get("description")})
            elif kind == "user" and b.get("type") == "tool_result":
                said = b.get("content")
                text = said if isinstance(said, str) else "\n".join(str(x.get("text") or "") for x in said or [] if isinstance(x, dict))
                out.append({"do": "done", "id": b.get("tool_use_id"), "ok": not b.get("is_error"), "out": text})
        if kind == "result":
            use = e.get("usage") if isinstance(e.get("usage"), dict) else {}
            seconds = float(e.get("duration_ms") or 0) / 1000
            plan._write_down("work in a project", e, seconds, None)
            out.append({"do": "used", "read": sum(int(use.get(k) or 0) for k in plan._COUNTED[:3]), "written": int(use.get("output_tokens") or 0), "seconds": seconds})
            out.append({"do": "end", "ok": not e.get("is_error"), "text": str(e.get("result") or "")[:400]})
        return out
