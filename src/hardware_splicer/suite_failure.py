"""A failure of a job's suite that also says where to look, how far off it is and what would pass.

It is a plain string everywhere a failure was one before (a verdict, a log, a comparison); ``hs-job check`` reads the rest.
"""
from __future__ import annotations

from typing import Any


class Failure(str):
    at: str = ""
    off: str = ""
    passes: str = ""


def failure(text: str, at: str = "", off: str = "", passes: str = "") -> Failure:
    out = Failure(text)
    out.at, out.off, out.passes = at, off, passes
    return out


def row(said: str, section: str, at: str = "") -> dict[str, Any]:
    """The failure as a row a designer can act on."""
    return {"check": section, "wrong": str(said), "where": getattr(said, "at", "") or at,
            **({"off_by": said.off} if getattr(said, "off", "") else {}), **({"passes_when": said.passes} if getattr(said, "passes", "") else {})}
