"""The plug for the Codex CLI, on the person's ChatGPT plan: started for each sentence, gone on with by its thread's id. Its login is read, never changed; a key is refused."""
from __future__ import annotations

import base64
import json
import os
import shutil
import time
from pathlib import Path
from typing import Any

from . import allowance
from .work_agents import Plug, Turn, parsed

LEAST_WEEK, LEAST_HOURS = 5.0, 15.0
# what its app brings along that reaches into the person's other accounts and programs
OFF = ("apps", "plugins", "browser_use", "browser_use_external", "computer_use", "in_app_browser", "image_generation", "remote_plugin", "daemon_auto_start", "daemon_updates", "hooks", "tool_suggest", "skill_mcp_dependency_install")


class Codex(Plug):
    id, label, models = "codex", "Codex", ("",)
    pays = "your ChatGPT plan, never more than it"
    goes_to = "OpenAI"
    can = {"shell": True, "web": True, "pictures": True, "resume": True, "hears": False}

    def _home(self) -> Path:
        return Path(os.environ.get("HARDWARE_SPLICER_CODEX_HOME") or Path(os.environ.get("HOME") or Path.home()) / ".codex")

    def _login(self) -> dict[str, Any]:
        try:
            return json.loads((self._home() / "auth.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}

    def _ends(self, login: dict[str, Any]) -> float:
        try:
            body = login["tokens"]["access_token"].split(".")[1]
            return float(json.loads(base64.urlsafe_b64decode(body + "=" * (-len(body) % 4)))["exp"])
        except (KeyError, IndexError, TypeError, ValueError):
            return 0.0

    def ready(self) -> tuple[bool, str]:
        if shutil.which("codex") is None:
            return False, "Codex is not installed on this machine."
        login = self._login()
        if login.get("auth_mode") != "chatgpt" or login.get("OPENAI_API_KEY"):
            return False, "Codex is not signed in with a ChatGPT plan alone, so it could be billed."
        if self._ends(login) < time.time() + 900:
            return False, "Codex's login has run out. Open codex once in a terminal."
        if os.environ.get("HARDWARE_SPLICER_TRY_CODEX") != "1":
            return False, "Not tried here yet: HS knows how to start it, and nobody has seen it work in a project."
        has = self._has()
        if not has:
            return False, "HS cannot see how much of Codex is left, so it leaves it alone."
        for label, least, words in (("week", LEAST_WEEK, "week"), ("session", LEAST_HOURS, "five hours")):
            if label in has and has[label]["left"] < least and (has[label].get("resets_at") or 0) > time.time():
                return False, f"Only {round(has[label]['left'])}% of Codex's {words} is left; full again {allowance.clock(has[label]['resets_at'])}."
        return True, ""

    def _has(self) -> dict[str, Any]:
        return allowance.read().get("codex:.codex") or {}

    def left(self) -> dict[str, Any]:
        has = self._has()
        return {"says": f"{round(has['week']['left'])}% of the week left."} if has.get("week") else {}

    def reads(self) -> list[Path]:
        return [Path(str(shutil.which("codex"))).resolve().parents[1]]

    def files(self) -> dict[str, bytes]:
        login = self._login()
        return {".codex/auth.json": json.dumps({**login, "tokens": {**login["tokens"], "refresh_token": ""}}).encode()}

    def memory(self) -> tuple[str, ...]:
        return (".codex/sessions",)

    def env(self) -> dict[str, str]:
        return {"CODEX_HOME": "/hs/agent/.codex"}

    def argv(self, turn: Turn) -> list[str]:
        node = Path(str(shutil.which("node") or "/usr/local/bin/node")).resolve()
        flags = ["--json", "--skip-git-repo-check", "--ignore-user-config", "--dangerously-bypass-approvals-and-sandbox",  # its flag for a place that is walled from outside, as this one is
                 "-c", 'web_search="live"', "-c", 'cli_auth_credentials_store="file"', *(x for f in OFF for x in ("--disable", f)), *(["-m", turn.model] if turn.model else [])]
        return [str(node), str(Path(str(shutil.which("codex"))).resolve()), "exec", *(["resume", *flags, turn.resume] if turn.resume else flags), "-"]

    def read(self, line: str) -> list[dict[str, Any]]:
        e = parsed(line)
        kind, item = e.get("type"), e.get("item") if isinstance(e.get("item"), dict) else {}
        what, step = item.get("type"), str(item.get("id"))
        if kind == "thread.started":
            return [{"do": "session", "id": e.get("thread_id")}]
        if kind == "item.started" and what == "command_execution":
            return [{"do": "step", "id": step, "what": "run", "command": item.get("command")}]
        if kind == "item.completed":
            if what == "agent_message":
                return [{"do": "text", "text": item.get("text") or ""}]
            if what == "command_execution":
                return [{"do": "done", "id": step, "ok": item.get("exit_code") in (0, None), "out": item.get("aggregated_output") or ""}]
            if what == "file_change":
                return [a for n, c in enumerate(item.get("changes") or []) for a in ({"do": "step", "id": f"{step}-{n}", "what": "write", "path": c.get("path")}, {"do": "done", "id": f"{step}-{n}", "ok": item.get("status") != "failed", "out": ""})]
            if what == "web_search":
                return [{"do": "step", "id": step, "what": "search", "query": item.get("query")}, {"do": "done", "id": step, "ok": True, "out": ""}]
        if kind == "turn.completed":
            use = e.get("usage") or {}
            return [{"do": "used", "read": int(use.get("input_tokens") or 0), "written": int(use.get("output_tokens") or 0), "seconds": 0}, {"do": "end", "ok": True, "text": ""}]
        if kind == "turn.failed":
            return [{"do": "end", "ok": False, "text": str((e.get("error") or {}).get("message") or "Codex could not go on")[:300]}]
        return []
