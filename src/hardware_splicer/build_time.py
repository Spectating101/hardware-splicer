"""How long a design has been worked on, what past ones took, and who works on it now.

The start page said "about an hour" and the design took two (24 Dec 2026). A guess here comes only from designs this HS has made: the time from the request to the end,
without the time a request lay waiting for an allowance or an answer. One that was stopped counts as "at least that long". With fewer than three there is no guess.
"""
from __future__ import annotations

import re
import time
from typing import Any

LATELY = 8      # the last so many: designers, tests and the second reader change, and with them the time
LEAST = 3


def says(seconds: float) -> str:
    minutes = max(1, round(seconds / 60))
    return f"{minutes} min" if minutes < 60 else f"{minutes // 60} h" + (f" {minutes % 60} min" if minutes % 60 else "")


def worked(state: dict[str, Any], now: float | None = None) -> float:
    """Seconds from the request to its end, or until now, without what it lay waiting."""
    began = float(state.get("started_at") or 0)
    if not began:
        return 0.0
    now = time.time() if now is None else now
    end = float(state.get("finished_at") or 0) or now
    wait = state.get("wait") if state.get("state") == "waiting" and isinstance(state.get("wait"), dict) else None
    if wait:
        end = min(end, float(wait.get("since") or end))
    return max(0.0, end - began - float(state.get("waited_s") or 0))


def past(states: list[dict[str, Any]]) -> dict[str, Any]:
    """{n, low_s, high_s, half_s, says} of the last designs that got as far as a design handed in, newest first in ``states``."""
    took = []
    for s in states:
        if s.get("kept") or s.get("kind") != "build" or s.get("state") != "done" or s.get("stage") not in ("finished", "stopped") or "own agent" in str(s.get("model")):
            continue
        if not any(t.get("kind") == "submission" for t in s.get("turns") or []) or (s.get("wait") and "waited_s" not in s):  # how long it waited was not kept
            continue
        took.append((worked(s), s["stage"] == "stopped" and not (s.get("result") or {}).get("ok")))
        if len(took) == LATELY:
            break
    if len(took) < LEAST:
        return {"n": len(took), "low_s": None, "high_s": None, "half_s": None, "short": "It can take from half an hour to more than two hours.", "says": "It can take from half an hour to more than two hours; HS has made too few designs here to say more."}
    each = sorted(t for t, _ in took)
    low, high, half = each[0], each[-1], each[len(each) // 2]
    cut = any(stopped for t, stopped in took if t == high)
    return {"n": len(took), "low_s": round(low), "high_s": round(high), "half_s": round(half), "short": f"The last {len(took)} took {says(low)} to {says(high)}{' or more' if cut else ''}.",
            "says": f"The last {len(took)} designs took between {says(low)} and {says(high)}{', and that one was stopped before its end' if cut else ''}. One that the second reader sends back takes the longest."}


def so_far(state: dict[str, Any], before: dict[str, Any], now: float | None = None) -> str:
    """One line for the page of a design that is being made: the time it has taken, and what that means beside the others."""
    gone = worked(state, now)
    line = f"{says(gone)} so far." if gone >= 60 else "Just begun."
    lay = float(state.get("waited_s") or 0)
    if lay >= 300:
        line = f"{line[:-1]}, besides {says(lay)} of waiting."
    if before.get("n", 0) >= LEAST and gone > before["high_s"]:
        return f"{line} That is longer than any of the last {before['n']} took."
    return f"{line} {before.get('says') or ''}".strip()


def plain(designer: str) -> str:
    """The name a person knows, without the account."""
    from .builds import designers

    label = next((d["label"] for d in designers() if d["id"] == designer), "")
    return re.sub(r"\s*\([^)]*\)\s*$", "", label) or ("Claude" if designer.startswith("claude") else designer.rpartition(":")[0] or designer)


def reason(words: str) -> str:
    """Why a designer stopped being asked, from its own complaint, as a clause."""
    from .build_flow import CAPPED, SPENT
    from .claude_designer import SHORT, floor

    if SHORT in words or "under the floor" in words:
        return f"your five hours of Claude are down to the {floor()}% you keep for yourself"
    if re.search(r"signed out|not signed in|not logged in|log ?in\b|sign in|verif\w+ (?:your )?account|not eligible|unauthenticated", words, re.I):
        return "its account is not signed in"
    if CAPPED.search(words):
        return "it has had its calls for this hour"
    if SPENT.search(words) or re.search(r"Only \d+% of the", words):
        return "its allowance is used up"
    return "it did not answer twice running"


def moved(state: dict[str, Any], to: str, words: str) -> None:
    """Note that another designer goes on. The same one on another account is no change to a person."""
    was = str(state.get("model") or "")
    state["model"] = to
    if was and to and plain(was) != plain(to):
        state["moves"] = [*(state.get("moves") or []), {"at": time.time(), "from": plain(was), "to": plain(to), "why": reason(words)}][-20:]


def move_says(state: dict[str, Any]) -> str | None:
    rows = [m for m in state.get("moves") or [] if isinstance(m, dict) and m.get("to")]
    if not rows:
        return None
    m = rows[-1]
    from .allowance import clock

    return f"{m['to']} has gone on with it in place of {m['from']} since {clock(float(m['at']), time.time())}: {m['why']}."
