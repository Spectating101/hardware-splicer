"""The plug for Gemini behind its web page, on the person's Google plan: a model that only chats, with ``work_loop`` as its hands inside the walls."""
from __future__ import annotations

import json
import tempfile
import time
from pathlib import Path
from typing import Any, Callable

from . import allowance, stoppable
from .work_agents import Plug, Turn, parsed

ACCOUNTS = ("b", "a")
FULL, FULL_MOST_S = "hourly cap", 1500.0
MOST_BYTES = 290_000


def small(files: list[Path], folder: Path) -> list[Path]:
    """The files as the page takes them: a large picture made smaller, a long text cut with a word that it is, anything else too large left out."""
    from PIL import Image

    out = []
    for n, p in enumerate(files):
        if p.stat().st_size <= MOST_BYTES:
            out.append(p)
        elif p.suffix.lower() in (".png", ".jpg", ".jpeg"):
            with Image.open(p) as im:
                im = im.convert("RGB")
                for side, quality in ((1600, 85), (1300, 80), (1000, 75), (700, 70)):
                    im.thumbnail((side, side))
                    to = folder / f"{n}_{p.stem}.jpg"
                    im.save(to, quality=quality)
                    if to.stat().st_size <= MOST_BYTES:
                        out.append(to)
                        break
        elif p.suffix.lower() in (".md", ".txt", ".json", ".csv", ".py"):
            to = folder / f"{n}_{p.name}.txt"
            to.write_text(p.read_text(encoding="utf-8", errors="replace")[:MOST_BYTES // 4] + "\n(cut off here: the file goes on)\n", encoding="utf-8")
            out.append(to)
    return out


class GeminiWeb(Plug):
    id, label, models = "gemini-web", "Gemini", ("neon", "helium")
    pays = "your Google plan, through its web page; each reply takes a minute or more"
    goes_to = "Google"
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

    def think(self, text: str, files: list[Path], model: str, stopped: Callable[[], bool], web: bool = False) -> str:  # its page searches the web by itself
        with tempfile.TemporaryDirectory(prefix="hs-look-") as folder:
            return self._ask(text, small(files, Path(folder)), model, stopped)

    def _ask(self, text: str, files: list[Path], model: str, stopped: Callable[[], bool]) -> str:
        from .web_designer import argon_ask

        said: list[str] = []
        token = stoppable.STOP.set(stopped)
        until = time.monotonic() + FULL_MOST_S
        try:
            while True:
                said, full = [], False
                for lane in self._lanes():
                    account = lane.rpartition(":")[2]
                    try:
                        return argon_ask(model or self.models[0], account)(text, files)
                    except RuntimeError as exc:
                        said.append(f"account {account}: {str(exc)[:160]}")
                        full = full or FULL in str(exc)
                        if stopped():
                            raise RuntimeError(stoppable.STOPPED) from None
                if not full or time.monotonic() > until:
                    break
                for _ in range(30):  # the page takes so many questions an hour, from everybody on this machine; the next place comes by itself
                    if stopped():
                        raise RuntimeError(stoppable.STOPPED)
                    time.sleep(2)
        finally:
            stoppable.STOP.reset(token)
        raise RuntimeError(f"Gemini did not answer. {'; '.join(said) or 'No account is ready'}")
