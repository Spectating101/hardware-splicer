"""The plugs: how each kind of agent is started, spoken to, understood, stopped and gone on with. All that HS knows of any one agent is in its plug.

A plug says what its agent can do and what it draws on; ``work_session`` does the rest, the same for all of them. To add an agent, write a ``Plug`` and name
it in ``KNOWN``. An agent HS does not start (one in somebody's own terminal, or over MCP) needs no plug: it writes its events through ``work_api``.
"""
from __future__ import annotations

import importlib
import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

# module and class of each plug, in the order they are offered
KNOWN = (("hardware_splicer.work_agent_claude", "ClaudeCode"), ("hardware_splicer.work_agent_codex", "Codex"), ("hardware_splicer.work_agent_web", "GeminiWeb"))


@dataclass
class Turn:
    """What a plug gets to start its program with."""
    model: str = ""
    resume: str = ""                       # the agent's own name of its session, from an act {"do": "session"}
    orders: str = ""                       # HS's standing orders for whoever works here
    desk: Path = field(default_factory=Path)
    hs_mcp: list[str] = field(default_factory=list)  # the command that serves HS's workshop over MCP inside the room


class Plug:
    id = ""
    label = ""
    models: tuple[str, ...] = ()           # the first is taken when nobody chooses
    pays = ""                              # what it draws on, in a sentence
    goes_to = ""                           # whose computers read what it is given: said before a photograph is handed to it
    can: dict[str, bool] = {}              # shell, web, pictures, resume, hears (takes a sentence in while it works)
    stays = False                          # its program stays open between sentences; else it is started for each one
    orders_by_itself = False               # it is given the standing orders when it starts; else HS puts them before the first sentence

    def ready(self) -> tuple[bool, str]:
        """(whether it can be let in now without costing anything, why not in plain words)."""
        return False, "not made"

    def left(self) -> dict[str, Any]:
        """{"says": how much of its allowance is left, "resets_at"}, empty where nobody can see it."""
        return {}

    def argv(self, turn: Turn) -> list[str]:
        raise NotImplementedError

    def env(self) -> dict[str, str]:
        return {}

    def files(self) -> dict[str, bytes]:
        """What its program finds in its home, in memory only: a pass to the person's plan that opens nothing else."""
        return {}

    def memory(self) -> tuple[str, ...]:
        """Folders of its home that are kept with the project, so that it can go on the next day."""
        return ()

    def reads(self) -> list[Path]:
        """Where its program lies."""
        return []

    def stale(self, since: float) -> bool:
        """Whether its pass is about to end, so that its program must be started again before the next sentence."""
        return False

    def say(self, text: str, pictures: list[Path]) -> bytes:
        """A sentence of the person as the program takes it on its input."""
        return text.encode()

    def think(self, text: str, files: list[Path], model: str, stopped: Any, web: bool = False) -> str:
        """Its reply to one question about some files, outside any project: it changes nothing and has no shell. For a model that only chats this is also how it works in a project,
        where HS asks it when the program inside says {"do": "ask"}. ``web``: it may read the open web for this one."""
        raise RuntimeError("this agent cannot be asked about files where there is no project")

    def interrupt(self) -> bytes | None:
        """What ends a turn and leaves the program open; None where only ending the program does it."""
        return None

    def read(self, line: str) -> list[dict[str, Any]]:
        """One line of the program's output as acts (``work_words``), and {"do": "session", "id"}, {"do": "used", ...}, {"do": "pays", "says"} (it would cost
        money: HS ends it at once), {"do": "renew"} (its pass has ended: HS starts it again with a new one, in the same turn), {"do": "end", "ok", "text"}."""
        raise NotImplementedError


def parsed(line: str) -> dict[str, Any]:
    try:
        said = json.loads(line)
        return said if isinstance(said, dict) else {}
    except ValueError:
        return {}


_MADE: dict[str, Plug] = {}


def add(plug: Plug) -> None:
    _MADE[plug.id] = plug


def every() -> list[Plug]:
    known, made = KNOWN, _MADE  # the two that belong together: a thread left over from before must not put its agents among another's
    for module, cls in known:
        if any(type(p).__name__ == cls for p in list(made.values())):
            continue
        try:
            plug = getattr(importlib.import_module(module), cls)()
        except ImportError:
            continue
        made[plug.id] = plug
    return list(made.values())


def get(plug_id: str) -> Plug | None:
    return next((p for p in every() if p.id == plug_id), None)


def about(plug: Plug) -> dict[str, Any]:
    """What the page says under "Who works on it"."""
    can, why = plug.ready()
    return {"id": plug.id, "label": plug.label, "models": list(plug.models), "can": plug.can, "pays": plug.pays, "goes_to": plug.goes_to, "ready": can, "why": why or None, "left": plug.left() if can else {}}


def can_look(plug: Plug) -> bool:
    """Whether it can be shown pictures where there is no project yet."""
    return bool(plug.can.get("pictures")) and type(plug).think is not Plug.think


def first() -> Plug | None:
    """The first one that is really there and may work now."""
    return next((p for p in every() if p.ready()[0]), None)
