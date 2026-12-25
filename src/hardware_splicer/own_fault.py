"""When a check of HS breaks, that is said as what it is: a fault in HS, red, with the trace in a file. It is never "not known" and never "nothing found".

On 25 Dec 2026 the wiring check crashed on a real design ("'float' object is not subscriptable") and the page said "not known", in the same grey as a
question nobody can answer. A person reads that as the world's doubt; it was HS that had not looked. ``not known`` stays for what HS looked at and could not
settle, and for tools that are not installed.
"""
from __future__ import annotations

import contextlib
import re
import time
import traceback
from pathlib import Path
from typing import Any, Callable

from .state_paths import state_dir

STATE = "broke"
KEEP = 200


def folder() -> Path:
    return state_dir() / "broken"


def write_down(what: str, exc: BaseException, about: str = "") -> str:
    """The trace in a file of its own; its name, or "" where the disk does not take it."""
    text = f"{time.strftime('%Y-%m-%d %H:%M:%S')}\nHS's own check broke: {what}\n{f'About: {about}' if about else ''}\n\n" + "".join(traceback.format_exception(type(exc), exc, exc.__traceback__))
    with contextlib.suppress(OSError):
        home = folder()
        home.mkdir(parents=True, exist_ok=True)
        slug = re.sub(r"[^a-z0-9]+", "-", what.lower()).strip("-")[:40] or "check"
        at = home / f"{time.strftime('%Y%m%d-%H%M%S')}-{slug}-{abs(hash((what, about, str(exc)))) % 10**6:06d}.txt"
        at.write_text(text, encoding="utf-8")
        for old in sorted(home.glob("*.txt"))[:-KEEP]:
            old.unlink(missing_ok=True)
        return at.name
    return ""


def said(what: str, exc: BaseException, about: str = "") -> str:
    """One sentence for the page. The trace is on the disk, not in the sentence."""
    name = write_down(what, exc, about)
    return f"HS's own check of {what} broke, so nobody looked. That is a fault in HS, not in the design" + (f" (noted in {name})" if name else "")


def row(name: str, what: str, exc: BaseException, about: str = "") -> dict[str, Any]:
    """A row of ``work_judge``: it counts as a fault until HS is mended or the check has run."""
    says = said(what, exc, about)
    return {"what": name, "state": STATE, "says": says, "faults": [says]}


def rows(name: str, what: str, check: Callable[[], Any], about: str = "") -> list[dict[str, Any]]:
    """The rows of one check, or the one that says that it broke. No check takes the others with it."""
    try:
        got = check()
        return got if isinstance(got, list) else [got]
    except Exception as exc:  # noqa: BLE001 - this is the place where a broken check is told
        return [row(name, what, exc, about)]
