"""The plug for Gemini behind its web page, on the person's Google plan: a model that only chats, with ``work_loop`` as its hands inside the walls."""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Callable

from . import allowance, stoppable
from .work_agents import Plug, Turn, parsed

ACCOUNTS = ("b", "a")


class GeminiWeb(Plug):
    id, label, models = "gemini-web", "Gemini", ("neon", "helium")
    pays = "your Google plan, through its web page; each reply takes a minute or more"
    can = {"shell": True, "web": True, "pictures": True, "resume": True, "hears": True}
    stays = True

    def _lanes(self) -> list[str]:
        return allowance.order([f"web-neon:{a}" for a in ACCOUNTS])[0]

    def ready(self) -> tuple[bool, str]:
        meters = allowance.read()
        lanes, until = allowance.order([f"web-neon:{a}" for a in ACCOUNTS], None, meters)
        return (True, "") if lanes else (False, f"Nothing is left of Gemini on its web page{f' until {allowance.clock(until)}' if until else ' now'}.")

    def left(self) -> dict[str, Any]:
        lanes = self._lanes()
        return {"says": allowance.lane(lanes[0], allowance.read())["says"]} if lanes else {}

    def reads(self) -> list[Path]:
        return []

    def argv(self, turn: Turn) -> list[str]:
        return ["/usr/bin/python3", "-I", str(Path(__file__).with_name("work_loop.py"))]

    def memory(self) -> tuple[str, ...]:
        return (".loop",)

    def say(self, text: str, pictures: list[Path]) -> bytes:
        return (json.dumps({"say": text}, ensure_ascii=False) + "\n").encode()

    def read(self, line: str) -> list[dict[str, Any]]:
        act = parsed(line)
        return [act] if act.get("do") else []

    def think(self, text: str, files: list[Path], model: str, stopped: Callable[[], bool]) -> str:
        from .web_designer import argon_ask

        said = "no account is ready"
        token = stoppable.STOP.set(stopped)
        try:
            for lane in self._lanes():
                try:
                    return argon_ask(model or self.models[0], lane.rpartition(":")[2])(text, files)
                except RuntimeError as exc:
                    said = str(exc)
                    if stopped():
                        break
        finally:
            stoppable.STOP.reset(token)
        raise RuntimeError(f"Gemini did not answer: {said[:200]}")
