"""What is left of each designer's allowance, read before a build starts instead of found out by failing.

The figures come from a command that prints them as JSON (``HARDWARE_SPLICER_ALLOWANCE``, by default ``ai-resources --json`` where it is
installed): ``{"resources": [{"id": "agy:a", "meters": [{"label": "Week", "scope": "general", "remaining": 12, "limit": 100,
"resets_at": 1798358798}]}]}``. Reading them costs no model call. Without such a command nothing is known, a lane counts as ready and is
simply tried.
"""
from __future__ import annotations

import contextlib
import fcntl
import json
import os
import re
import shlex
import shutil
import subprocess
import threading
import time
from datetime import datetime
from pathlib import Path
from typing import Any

from .project_store import _atomic_write_json
from .state_paths import state_dir

KEEP_S = 60.0
# The least a lane must have left to be worth starting a design on: (per cent of the week, per cent of the five hours).
LEAST = {"agy": (8.0, 15.0), "argon": (3.0, 5.0), "claude": (5.0, 10.0)}
_LOCK = threading.Lock()
_LAST: list[Any] = [0.0, {}]


def meter_of(lane: str) -> str:
    """The meter a designer's lane draws on: ``web-neon:b`` and ``gemini-helium-high:b`` are one account with two allowances."""
    model, _, account = lane.rpartition(":")
    return f"{'claude' if model.startswith('claude') else 'argon' if model.startswith('web-') else 'agy'}:{account}"


def _command() -> list[str] | None:
    said = os.environ.get("HARDWARE_SPLICER_ALLOWANCE")
    if said is not None:
        return shlex.split(said) or None
    home = Path(os.environ.get("HOME") or Path.home()) / ".local/bin/ai-resources"
    found = shutil.which("ai-resources") or (str(home) if home.is_file() else None)
    return [found, "--json"] if found else None


def parse(data: Any) -> dict[str, dict[str, Any]]:
    out: dict[str, dict[str, Any]] = {}
    for row in data.get("resources") or [] if isinstance(data, dict) else []:
        windows = {}
        for m in row.get("meters") or [] if isinstance(row, dict) else []:
            label = str(m.get("label") or "").lower()
            left, limit = m.get("remaining"), m.get("limit")
            if m.get("scope", "general") != "general" or label not in ("week", "session") or not isinstance(left, (int, float)) or not limit:
                continue
            windows[label] = {"left": 100.0 * left / limit, "resets_at": m.get("resets_at"), **({"seen": row["observed_at"]} if isinstance(row.get("observed_at"), (int, float)) else {})}
        if windows:
            out[str(row.get("id"))] = windows
    return out


def read(fresh: bool = False) -> dict[str, dict[str, Any]]:
    """{meter: {"week": {"left": per cent, "resets_at": epoch}, "session": {...}}}; empty when nothing can be known."""
    with _LOCK:
        if not fresh and time.time() - _LAST[0] < KEEP_S:
            return _LAST[1]
        meters: dict[str, dict[str, Any]] = {}
        argv = _command()
        if argv:
            try:
                done = subprocess.run(argv, capture_output=True, text=True, timeout=45, stdin=subprocess.DEVNULL)
                meters = parse(json.loads(done.stdout))
            except (OSError, ValueError, subprocess.TimeoutExpired):
                meters = {}
        _LAST[:] = [time.time(), meters]
        return meters


# ------------------------------------------------------------------ what trying a lane showed, which no meter says

SIGNED_OUT = re.compile(r"not signed in|not logged in|unauthenticated|sign in again|verify your account|not eligible", re.I)
_CUT = re.compile(r"exited -\d+")  # HS itself was stopped in the middle of the call: that says nothing about the account
SIGNED_OUT_S, TROUBLE_S = 6 * 3600.0, 1800.0


def _record() -> Path:
    return state_dir() / "lanes.json"


def troubles() -> dict[str, dict[str, Any]]:
    try:
        data = json.loads(_record().read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def note(meter: str, why: str | None) -> None:
    """Remember that a lane did not answer, or (None) that it did. An account that is signed out hung for ten minutes on every call and stood
    first in line for each new request (24 Dec 2026)."""
    with _LOCK:
        known = troubles()
        had = known.get(meter) or {}
        if why is None and not had or why and _CUT.search(why):
            return
        if why and had.get("signed_out") and not SIGNED_OUT.search(why) and time.time() - had["at"] < SIGNED_OUT_S:
            return  # another way of not answering does not mean that it is signed in again
        known.pop(meter, None)
        if why is not None:
            known[meter] = {"at": time.time(), "signed_out": bool(SIGNED_OUT.search(why)) or meter.rpartition(":")[2] in LAST, "why": re.sub(r"\S+@\S+", "(account)", why)[-300:]}
        with contextlib.suppress(OSError):
            _atomic_write_json(_record(), known)


LAST = ("skip",)       # the owner's word (24 Dec 2026): never wait for this one; the two others come first whatever the meters say
LAST_MOST_S = 60       # and a call that gives no answer there in a minute is given up
SIGNED_IN_FOR_S = 86400.0


def signed_in(meter: str, meters: dict[str, dict[str, Any]] | None = None, now: float | None = None) -> bool:
    """Whether an account is KNOWN to be signed in: on the command line its meter can be read, which takes a login; on the web it answered somebody within a day,
    and has not said since that it is signed out. Costs no call."""
    now = time.time() if now is None else now
    kind, _, account = meter.partition(":")
    bad = troubles().get(meter) or {}
    out = float(bad.get("at") or 0) if bad.get("signed_out") else 0.0
    if kind != "argon":
        return bool((read() if meters is None else meters).get(meter)) and not out
    from .salvage_judge import argon_home

    last = 0.0
    try:
        with open(Path(argon_home()) / ".local/share/argon/usage.jsonl", "rb") as fh:
            fh.seek(max(0, fh.seek(0, os.SEEK_END) - 400_000))
            for line in fh.read().decode("utf-8", "replace").splitlines():
                with contextlib.suppress(ValueError, TypeError, AttributeError):
                    row = json.loads(line)
                    if row.get("account") == account and row.get("reply_chars"):
                        last = max(last, float(row.get("ts") or 0))
    except OSError:
        return False
    return last > out and now - last < SIGNED_IN_FOR_S


def accounts() -> tuple[str, ...]:
    """The web accounts in the order HS asks them; one of last resort only where it is known to be signed in."""
    return ("b", "a", *(x for x in LAST if signed_in(f"argon:{x}")))


def empty(meter: str) -> bool:
    """Whether an account has nothing left at all, not even for one short question. Unknown is not empty."""
    now = time.time()
    return any(w["left"] < 0.5 and (w.get("resets_at") or now + 1) > now for w in read().get(meter, {}).values())


def in_line(account: str) -> int:
    """How many calls are at this web account now, the one being answered included. From the running programs themselves: no meter says it."""
    n = 0
    for at in Path("/proc").glob("[0-9]*/cmdline"):
        try:
            words = at.read_bytes().decode("utf-8", "replace").split("\0")
        except OSError:
            continue
        if any(w.endswith("argon.py") for w in words[:3]) and "--account" in words and words[words.index("--account") + 1:][:1] == [account]:
            n += 1
    return n or int(in_use(account))


def in_use(account: str) -> bool:
    """Whether somebody's call is on this web account right now: calls on one account stand in line, so another that is idle answers sooner."""
    home = Path(os.environ.get("HARDWARE_SPLICER_ARGON_HOME") or os.environ.get("HOME") or Path.home())
    try:
        with open(home / ".local/share/argon" / f"gate{'' if account == 'a' else '-' + account}.lock", "rb") as fh:
            fcntl.flock(fh, fcntl.LOCK_EX | fcntl.LOCK_NB)
        return False
    except BlockingIOError:
        return True
    except OSError:
        return False


def clock(at: float, now: float | None = None) -> str:
    """A time as a person says it: "14:00", or "Sunday 27 Dec, 16:06" when it is not within the next 18 hours."""
    now = time.time() if now is None else now
    t = datetime.fromtimestamp(at)
    return t.strftime("%H:%M") if at - now < 18 * 3600 else f"{t.strftime('%A')} {t.day} {t.strftime('%b, %H:%M')}"


def lane(lane_id: str, meters: dict[str, dict[str, Any]], now: float | None = None, known: dict[str, dict[str, Any]] | None = None) -> dict[str, Any]:
    """{"ready": bool, "left": per cent of the week or None, "until": when it is worth trying again, "says": one short sentence}"""
    now = time.time() if now is None else now
    meter = meter_of(lane_id)
    windows = meters.get(meter)
    bad = (troubles() if known is None else known).get(meter) or {}
    if bad.get("signed_out") and now - bad["at"] < SIGNED_OUT_S:
        return {"id": lane_id, "ready": False, "left": None, "until": None, "resets_at": None,
                "says": f"This account is signed out {'of the browser HS uses' if meter.startswith('argon') else 'on this machine'}. Sign in again and it can design."}
    shaky = bool(bad) and now - bad["at"] < TROUBLE_S
    if meter.startswith("claude"):  # the person's own allowance: under the floor they set, or where it cannot be seen, HS leaves it alone
        from . import claude_designer

        may, why = claude_designer.enough(now)
        has = claude_designer.left(now)
        return {"id": lane_id, "ready": may, "left": has["week"], "until": None if may else has["resets_at"], "resets_at": (windows or {}).get("week", {}).get("resets_at"), "shaky": shaky,
                "says": f"{has['left']}% of your five hours and {has['week']}% of your week are left; HS stops at {claude_designer.floor()}% of the five hours." if may else why}
    if not windows:
        return {"id": lane_id, "ready": True, "left": None, "until": None, "resets_at": None, "shaky": shaky, "says": "HS cannot see how much is left here; it is tried."}
    least = dict(zip(("week", "session"), LEAST[meter.split(":")[0]]))
    left = {k: 100.0 if w.get("resets_at") and w["resets_at"] <= now else w["left"] for k, w in windows.items()}
    short = [k for k in windows if left[k] < least[k]]
    until = max((windows[k].get("resets_at") or now + 3600 for k in short), default=None)
    week = round(left.get("week", left.get("session", 0.0)))
    return {"id": lane_id, "ready": not short, "left": week, "until": until, "resets_at": (windows.get("week") or {}).get("resets_at"), "shaky": shaky,
            "says": f"{week}% of the week left." + (" It did not answer a short while ago." if shaky else "") if not short else
                    f"Only {round(left[short[0]])}% of the {'week' if short[0] == 'week' else 'five hours'} is left; full again {clock(until, now)}."}


def _kind(lane_id: str) -> int:
    """Who designs first when the person does not choose. Claude designers with HS did far better than Gemini ones (December 2026 trials);
    a command-line designer works with files over many turns, a web page answers in whole files; Helium is the light model."""
    return next(i for i, start in enumerate(("claude", "gemini-4-neon", "web-", "")) if lane_id.startswith(start))


def order(lanes: list[str], first: str | None = None, meters: dict[str, dict[str, Any]] | None = None, now: float | None = None) -> tuple[list[str], float | None]:
    """(the lanes worth trying now, best first; an account of last resort (``LAST``) stands behind all others and only when it is known to be signed in, unless the person chose it; when none is, the time the first one is again). ``first`` is the person's choice and
    leads if it has enough left. Among equals the one whose week ends soonest: what is left then is lost."""
    meters = read() if meters is None else meters
    known = troubles()
    far = lambda x: x != first and x.rpartition(":")[2] in LAST  # noqa: E731
    rows = [lane(x, meters, now, known) for x in lanes if not far(x) or signed_in(meter_of(x), meters, now)]
    ready = sorted((r for r in rows if r["ready"]), key=lambda r: (far(r["id"]), r["shaky"], r["id"] != first, _kind(r["id"]), r["resets_at"] or 0, lanes.index(r["id"])))
    waits = [r["until"] for r in rows if not r["ready"] and r["until"]]
    return [r["id"] for r in ready], (None if ready else min(waits, default=None))
