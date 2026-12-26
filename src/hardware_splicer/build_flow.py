"""What happens to a request around the design itself: who designs it, what it waits for, how it goes on, and what a person is told.

``Relay`` hands the design from one designer to the next when an account is used up or does not answer. ``Wait`` is how a build says it
cannot go on now: the request is kept with the reason and the time, and ``watch`` takes it up again. ``status`` is the one place where a
build's state becomes a sentence a person reads. ``answer``, ``change``, ``now``, ``own_agent`` and ``hand_back`` are what a person can do.
"""
from __future__ import annotations

import contextlib
import contextvars
import importlib.util
import json
import os
import re
import shlex
import shutil
import sys
import threading
import time
from pathlib import Path
from typing import Any, Callable

from . import allowance, claude_designer, idea_reader, owned_parts, stoppable
from .agent_run_receipts import RunConflict, RunUnavailable
from .state_paths import repo_root

SPENT = re.compile(r"quota|under the floor|leaves (?:them|it) alone|exhaust|rate.?limit|usage limit|(?:session|weekly|week) limit|limit reached|session pool|disabled (?:on this|right now)|too many requests|\b429\b"
                   r"|verif\w+ (?:your )?account|not signed in|not logged in|log ?in\b|unauthenticated|not eligible", re.I)
CAPPED = re.compile(r"hourly cap.*?next slot in about (\d+) min", re.I | re.S)
OUT = "quota exhausted: no designer has any allowance left"  # the loop stops at once on these words
TRY_AGAIN_S = 1800.0
MOST_WAITS = 12
INTERRUPTED_S = 6 * 3600.0


def _slot(minutes: str) -> float:
    """Seconds until it is worth asking again. The page says "about N min" for anything from N - 1 to N, others are after the same slot, and
    a refusal costs no call: so be there early and ask often."""
    return max(20.0, 60.0 * (int(minutes) - 1))


CLI = "cli-"        # a reading over the command line: "cli-helium" on "skip" draws on agy:skip, a web one on argon:skip
CALL_S = 105.0      # one short call on a web account with the pause that has to follow it
_TELL: contextvars.ContextVar[Callable[[dict[str, Any] | None], None]] = contextvars.ContextVar("hs_tell", default=lambda line: None)


def _about(seconds: float) -> str:
    return "about a minute" if seconds < 90 else f"about {round(seconds / 60)} minutes"


def _line(ahead: int, who: str = "a reader") -> dict[str, Any]:
    return {"who": who, "ahead": ahead, "at": time.time(), "s": ahead * CALL_S}


def line_says(line: dict[str, Any] | None, now: float) -> str:
    """Where a call stands, as it is now and not as it was when it joined the line."""
    if not line or not {"at", "s"} <= set(line) or now - float(line["at"]) > 3600:
        return ""
    gone, left = now - line["at"], line["s"] - (now - line["at"])
    if line.get("full"):
        return f"Every reader has had its calls for the hour. The next one is free in {_about(max(left, 30))}."
    if not line.get("ahead"):
        return f"{line['who'].capitalize()} has your request."
    if left > 20:
        return f"Standing in line for {line['who']}: {line['ahead']} call{'' if line['ahead'] == 1 else 's'} ahead, {_about(left)}."
    return f"Standing in line for {line['who']} for {_about(gone)} now, longer than usual: others are using the same accounts."


def meter(model: str, account: str) -> str:
    return claude_designer.METER if model == "claude" else f"{'agy' if model.startswith(CLI) else 'argon'}:{account}"


def awake(account: str) -> bool:
    """Whether a web account of last resort answers one word within a minute. Long work is given to it only then: signed out, it hung for ten minutes on every call."""
    from .salvage_judge import gemini_ask

    try:
        ok = bool(str(gemini_ask("helium", account, thinking="low", timeout_s=allowance.LAST_MOST_S, most_s=allowance.LAST_MOST_S)("Answer with the word yes.").get("text") or "").strip())
    except Exception as exc:  # noqa: BLE001 - whatever keeps it from answering, it is not to be waited for
        if stoppable.STOPPED in str(exc):
            raise
        ok = False
    allowance.note(f"argon:{account}", None if ok else "no answer within a minute")
    return ok


def _in_order(lanes: Any) -> list[tuple[str, str]]:
    """Who is asked for a short reading, first to last: a fresh Claude where the owner lets HS use his plan and enough of it is left; the command line, which answers in
    seconds; the web pages, the shortest line first; and the account of last resort, only where it is known to be signed in."""
    known: dict[str, bool] = {}

    def rank(lane: tuple[str, str]) -> tuple[int, int]:
        model, account = lane
        if account in allowance.LAST:
            return 3, 0
        return (0, 0) if model == "claude" else (1, 0) if model.startswith(CLI) else (2, allowance.in_line(account))

    def may(lane: tuple[str, str]) -> bool:
        m = meter(*lane)
        if m not in known:
            known[m] = claude_designer.ready() if lane[0] == "claude" else lane[1] not in allowance.LAST or allowance.signed_in(m)
        return known[m]
    return sorted([lane for lane in lanes if may(lane)] or [lane for lane in lanes if lane[0] != "claude"], key=rank)


OWN_AGENT, OWN = "own", ".own-agent"  # the choice in place of a designer; the mark that a running build is to be handed over
_TAKES_OVER = "HS stops here, and your own agent takes over as soon as the step it is on has ended."
_AFTER_READING = "HS reads your request and writes the job for your own agent. It takes over then."


class Wait(Exception):
    """The build cannot go on now. ``stage`` is ``question``, ``allowance`` or ``own_agent``."""

    def __init__(self, stage: str, until: float | None = None, why: str = ""):
        super().__init__(why or stage)
        self.stage, self.until, self.why = stage, until, why


class Relay:
    """A designer made of several. One whose account is used up is left for good, one that failed twice running for another reason too; one
    that has had its calls for the hour comes back when it may. The workspace holds everything, so the next picks up where the last stopped."""

    def __init__(self, lanes: list[str], make: Callable[[str], Callable], moved: Callable[[str], None], sleep: Callable[[float], None] = time.sleep, chosen: str = ""):
        self.left, self.make, self.moved, self.sleep, self.chosen = list(lanes), make, moved, sleep, chosen
        self.made: dict[str, Callable] = {}
        self.free_at: dict[str, float] = {}
        self.failed = 0
        self.out = False
        self.why = ""  # what the one before said when it was left, for the person who sees another at work

    def _last(self, lane: str) -> bool:
        return lane != self.chosen and lane.rpartition(":")[2] in allowance.LAST

    def _next(self) -> None:
        self.failed = 0
        if self.left:
            self.moved(self.left[0])

    def __call__(self, ws: Path, prompt: str) -> dict:
        while self.left:
            lane = self.left[0]
            if lane.startswith("web-"):  # the turns are whole, so the page with the shortest line takes this one
                lines = {x: allowance.in_line(x.rpartition(":")[2]) for x in self.left if x.startswith("web-") and self.free_at.get(x, 0) <= time.time() and (x == lane or not self._last(x))}
                best = min(lines, key=lines.get, default=lane)
                if lines.get(best, 0) < lines.get(lane, 10**6):
                    self.why = "the other page has the shorter line"
                    self.left.remove(best)
                    self.left.insert(0, best)
                    self._next()
                    lane = best
            if self.free_at.get(lane, 0) > time.time():
                free = next((x for x in self.left if self.free_at.get(x, 0) <= time.time()), None)
                if free is None:
                    self.sleep(max(5.0, min(self.free_at[x] for x in self.left) - time.time()))
                    continue
                self.why = "hourly cap: next slot in about 60 min"
                self.left.remove(free)
                self.left.insert(0, free)
                self._next()
                lane = free
            if lane not in self.made:
                if self._last(lane) and not awake(lane.rpartition(":")[2]):
                    self.why = "no answer within a minute"
                    self.left.remove(lane)
                    self._next()
                    continue
                self.made[lane] = self.make(lane)
            _TELL.get()(_line(ahead, "a designer") if lane.startswith("web-") and (ahead := allowance.in_line(lane.rpartition(":")[2])) else None)
            said = self.made[lane](ws, prompt)
            if said.get("ok"):
                self.failed = 0
                allowance.note(allowance.meter_of(lane), None)
                return said
            if stoppable.STOPPED in str(said.get("error")):
                return said
            words = str(said.get("error") or "") + " " + str(said.get("said") or "")[:400]
            if m := CAPPED.search(words):
                self.free_at[lane] = time.time() + _slot(m[1])
                continue
            self.failed += 1
            spent = bool(SPENT.search(words))
            if self.failed >= 2 or allowance.SIGNED_OUT.search(words):
                allowance.note(allowance.meter_of(lane), words)
            if not spent and (self.failed < 2 or len(self.left) == 1):
                return said
            self.left.pop(0)
            self.why = words
            self._next()
            if not spent:
                return said  # what went wrong is told to the next one, whose turn it is
        self.out = True
        return {"ok": False, "seconds": 0, "said": "", "error": OUT}


def first_answer(read: Callable[..., dict], text: str, lanes: Any, patience_s: float = 1500.0, sleep: Callable[[float], None] = time.sleep) -> dict[str, Any]:
    """The first reader that answers. When all of them have had their calls for the hour that is a wait of minutes, not "no reading": a
    request that went on unread was designed with nothing to test it against (seen 24 Dec 2026)."""
    began = time.time()
    while True:
        tried, waits, got = [], [], {}
        known, now_ = allowance.troubles(), time.time()
        if any(lane[0].startswith(CLI) for lane in lanes):
            lanes = [lane for lane in lanes if not (lane[0].startswith(CLI) and allowance.empty(meter(*lane)))] or lanes  # an empty one takes over a minute to say so
        out = [lane for lane in lanes if (bad := known.get(meter(*lane))) and now_ - bad["at"] < (allowance.SIGNED_OUT_S if bad["signed_out"] else allowance.TROUBLE_S)]
        fresh = [lane for lane in lanes if lane not in out]
        for model, account in [*_in_order(fresh), *(lane for lane in out if lane[1] not in allowance.LAST and lane[0] != "claude")]:  # one that did not answer lately is asked last,
            if waits and (model, account) in out:  # and not at all while another only has to wait its turn: it can hang for minutes
                break
            _TELL.get()(_line(0 if model.startswith(CLI) or model == "claude" else allowance.in_line(account)))
            got = read(text, model=model, account=account)
            if got.get("ran"):
                allowance.note(meter(model, account), None)
                return {**got, "read_by": f"{model}:{account}"}
            tried.append(f"{model}:{account}: {got.get('why')}")
            if stoppable.STOPPED in str(got.get("why")):
                return {**got, "why": stoppable.STOPPED}
            if m := CAPPED.search(str(got.get("why"))):
                waits.append(_slot(m[1]))
            elif "no model answered" in str(got.get("why")):
                allowance.note(meter(model, account), str(got["why"]))
        if not waits or time.time() - began + min(waits) > patience_s:
            return {**got, "why": "; ".join(tried)}
        _TELL.get()({"full": True, "at": time.time(), "s": min(waits)})
        sleep(min(waits))


# ------------------------------------------------------------------------------------------------- what a person is told

_WORKING = {"understanding": "HS is working out what you mean.", "reading": "HS is reading your request and writing the tests for it.",
            "researching": "HS is looking at how the best things of this kind are made.", "designing": "A designer is at work.",
            "checking": "HS is testing the design your agent made.",
            "reviewing": "The design passes its tests. A second reader is looking for what they missed."}


def _failure(error: str) -> tuple[str, str]:
    """(what went wrong, what to do) in plain words; the exact text stays in ``error``."""
    if "could not prove its own tests" in error:
        return "HS stopped before designing: its own tests for this request did not catch planted mistakes.", "Say it in other words, one thing at a time, and start it again."
    if re.search(r"No space left", error):
        return "The disk is full, so the design could not be saved.", "Make room on the disk, then go on with this one."
    if SPENT.search(error):
        return "The designer's account is used up.", "Go on with this one later, or hand it to your own agent."
    return "Something in HS broke while it was working on this. What was made so far is kept.", "Go on with this one. If it breaks again, start it anew in other words."


def status(state: dict[str, Any], now: float | None = None) -> dict[str, Any]:
    """{kind, says, next, until, do}: one short sentence, what the person can do, and which buttons make sense. A record from another version of HS that says less than
    this one expects must not take the page, or the whole list, with it."""
    try:
        said = _status(state, now)
        if said["kind"] == "working":  # the page has a list of steps already; this is the one thing it does not know
            said["line"] = line_says(state.get("line"), time.time() if now is None else now) or None
        return said
    except Exception as exc:  # noqa: BLE001 - one bad record must not take the page, and it is told as what it is
        from . import own_fault

        own_fault.write_down("how this one stands", exc, str(state.get("id") or ""))
        return {"kind": "failed" if state.get("state") != "running" else "working", "says": "HS cannot read all of this one's record; it may be from another version.", "next": "Open it, or start it again.", "until": None, "do": ["open", "again"]}


def _so_far(job: Path) -> tuple[str, bool]:
    """(what a design has and what it has not got yet, whether something is missing)"""
    from . import design_papers

    has, lacks = design_papers.so_far(job)
    listed = lambda rows: rows[0] if len(rows) == 1 else f"{', '.join(rows[:-1])} and {rows[-1]}"  # noqa: E731
    return (f" It has {listed(has)}." if has else "") + (f" Not made yet: {listed(lacks)}." if lacks else ""), bool(lacks)


def _status(state: dict[str, Any], now: float | None = None) -> dict[str, Any]:
    now = time.time() if now is None else now
    where, stage, job = state.get("state"), state.get("stage"), Path(str(state.get("job_dir") or "."))
    from . import not_finished, papers, second_reading

    result, idea = state.get("result") or {}, state.get("idea") or {}
    reading = second_reading.of(state)
    known = f" {second_reading.count(reading['known'], 'serious fault')} {'is' if reading['known'] == 1 else 'are'} known in it." if reading["known"] else f" {second_reading.LOST}" if reading.get("lost") else ""
    has_design = (job / "design/machine.json").is_file()
    wait = state.get("wait") or {}

    def out(kind: str, says: str, next_: str | None, do: list[str], until: float | None = None) -> dict[str, Any]:
        return {"kind": kind, "says": says, "next": next_, "until": until, "do": do}

    if state.get("kept"):
        standing = state.get("standing") or {}
        if gone := not_finished.open_points(state, reading):
            return out("unfinished", f"Not finished. {not_finished.line(gone)}", " ".join(p["next"] for p in gone), ["open", "again"])
        return out("finished", str(standing.get("says") or "Kept.").rstrip(".") + ".", standing.get("why"), ["open", "again"])
    if where == "running":
        if (job / OWN).exists():
            return out("working", _TAKES_OVER if state.get("prepared") else _AFTER_READING, "You can leave this page.", ["stop"])
        if (job / ".stop").exists():
            return out("working", "Stopping when the step it is on ends.", None, [])
        if state.get("chosen") == OWN_AGENT:
            line = line_says(state.get("line"), now)
            return out("working", _AFTER_READING + (f" {line}" if line else ""), "You can leave this page.", ["stop"])
        turns = sum(1 for t in state.get("turns") or [] if t.get("kind") in ("tools", "submission"))
        says = _WORKING.get(str(stage), "HS is at work.")
        line = line_says(state.get("line"), now)
        if stage in ("understanding", "reading", "researching") and line:
            says = f"{says} {line}"
        if stage == "understanding" and idea.get("plain"):
            return out("working", f"{line or 'No reader has answered yet.'} Until then this is only a plain draft: your own words and HS's usual defaults.",
                       "Change any line now if you like, or wait: it is replaced when the reading comes.", ["own_agent", "stop"])
        if stage == "designing" and turns:
            says = f"A designer is at work, round {turns + 1}."
        if stage == "designing" and line:
            says += f" {line}"
        return out("working", says, "You can leave this page.", ["own_agent", "stop"])
    if where == "waiting" and stage == "question" or stage == "question" and not idea.get("questions"):
        n = len(idea.get("questions") or [])
        return out("asking", "HS needs an answer before it starts." if n < 2 else "HS needs two answers before it starts.",
                   "Answer, or take the suggested answer.", ["answer", "accept", "stop"] if n else ["again"])
    if where == "waiting" and stage == "session":
        return out("working_together", "You and an agent work on this one together.", "Write what should happen next.", ["open"])
    if where == "waiting" and stage == "own_agent":
        if state.get("error"):
            return out("waiting", state["error"], "Mend the folder and bring the design back again.", ["hand_back", "now", "stop"])
        return out("waiting", "Handed to your own agent. HS tests the design when it comes back.", "Paste the line below into a terminal. When the agent is done, bring the design back.", ["hand_back", "now", "stop"])
    if where == "waiting":
        until = wait.get("until")
        says = (f"Waiting: every designer account is used up. The first is back at {allowance.clock(until, now)}, and this starts by itself then." if until and until > now
                else "Waiting for a designer. HS looks every few minutes and starts by itself.")
        if wait.get("why"):
            says = f"Nobody could read your request just now. HS tries again at {allowance.clock(until, now)} by itself." if until and until > now else "Nobody could read your request just now. HS tries again by itself."
        elif state.get("turns"):
            says = says.replace("starts by itself", "goes on by itself")
        return out("waiting", says, "Nothing to do. If you are in a hurry, hand it to your own agent.", ["now", "own_agent", "stop"], until)
    if not has_design and (gone := [p for p in papers.missing(state) if p["kind"] == "design"]):
        return out("unfinished", f"Not finished. {gone[0]['says'].replace('t', 'T', 1)}. HS has had one of this.", gone[0]["next"], ["now", "own_agent", "again"])
    if stage == "refused":
        return out("refused", idea.get("verdict_why") or "HS does not make this.", "Ask for something else.", ["again"])
    if stage == "stopped":
        return out("stopped", f"You stopped this. What was designed so far is kept.{_so_far(job)[0]}{known}" if has_design else "You stopped this before there was a design.", "Go on where it stopped, or start it again.", ["now", "own_agent", "again"])
    if _cut_short(state, now):
        return out("waiting", "HS was restarted while this was being made. It goes on by itself within a minute or two.", None, ["now", "stop"])
    if where == "interrupted":
        return out("stopped", f"HS was restarted while this was being made. What was made so far is kept.{known}", "Go on where it stopped.", ["now", "own_agent", "again"])
    if where == "error":
        says, next_ = _failure(str(state.get("error") or ""))
        return out("failed", says, next_, ["now", "own_agent", "again"])
    failures = sum(1 for f in ((result.get("result") or {}).get("failures")) or [] if not str(f).startswith("the acceptance suite exited"))  # that is no test
    if result.get("ok"):
        left = _builds().coverage(state)["untested"]
        untried = f" {left} thing{'' if left == 1 else 's'} you asked for could not be tested." if left else ""
        points = not_finished.open_points(state, reading)
        if any(p["blocks"] for p in points):  # HS's tests saw nothing, and something is known all the same: then it is not said that it passes
            unread = " The second reader did not answer, so nobody has looked for what the tests miss." if _unread(state) else ""
            return out("unfinished", f"Not finished. {not_finished.line(points)}{unread}{untried}", " ".join(dict.fromkeys(p["next"] for p in points if p["blocks"])), ["now", "open", "again", "own_agent"])
        untested = next((f" Its main job, \"{p['quote']}\", was not tested." for p in points if p["kind"] == "main_job"), "")
        rests = next((f for f in owned_parts.not_shown((((result.get("result") or {}).get("report")) or {}).get("measure_first"))), None)
        if rests:
            return out("finished", f"It passes HS's tests on the computer, but only if this is true of your {rests['thing']}: {rests['what']}, {rests['assumed']:g} {rests['unit']}. Nothing shows that yet.{untested}",
                       "Read the label on it, or have it measured, before you buy anything.", ["open", *(["now"] if _unread(state) else []), "again", "own_agent"])
        if _unread(state):
            return out("finished", f"HS's tests on the computer found nothing wrong.{untested}{untried} The second reader did not answer, so nobody has looked for what the tests miss.",
                       "Have it read before you buy anything.", ["now", "open", "again", "own_agent"])
        return out("finished", f"Finished: HS's tests on the computer found nothing wrong.{untried} {not_finished.line(points) + ' ' if points else ''}Nobody has built it yet.", points[0]["next"] if points else "Look at what HS could not test, then at what to buy.", ["open", "again", "own_agent"])
    if has_design:
        short, (so_far, half) = str(result.get("stopped") or ""), _so_far(job)
        return out("unfinished", (f"Not finished.{so_far}" + (f" {failures} of HS's tests {'fails' if failures == 1 else 'fail'} as it is." if failures else "")) if half else (f"There is a design, but {failures} of HS's tests still {'fails' if failures == 1 else 'fail'}." if failures else "There is a design, but it does not pass HS's tests yet.")
                   + (" The designer stopped early." if short else "") + known, "Let a designer go on with it, or hand it to your own agent.", ["now", "own_agent", "open", "again"])
    return out("failed", "No designer answered, so there is no design yet." if result.get("stopped") else "The designers gave nothing HS could use.", "Go on with this one, or hand it to your own agent.", ["now", "own_agent", "again"])


# ---------------------------------------------------------------------------------------------------- what a person can do

def _builds():
    from . import builds
    return builds


def _get(build_id: str) -> dict[str, Any]:
    return _builds().receipts().get(build_id)


def _keep_waiting(state: dict[str, Any], stage: str, until: float | None = None) -> None:
    state.update(state="waiting", stage=stage, wait={"since": time.time(), "until": until}, error=None, finished_at=None)
    _builds().receipts().save(state)


def answer(build_id: str, answers: Any = None, lines: Any = None) -> dict[str, Any]:
    """Answers to what HS asked, an answer left out taking the suggestion, and changed lines; the same build goes on."""
    b = _builds()
    state = _get(build_id)
    idea = state.get("idea") or {}
    if state["state"] != "waiting" or state.get("stage") != "question" or not idea.get("questions"):
        raise b.BuildError("This one is not waiting for an answer.")
    given = answers if isinstance(answers, dict) else {}
    state["idea"] = idea_reader.change(idea, _texts(lines), {q["id"]: str(given.get(q["id"]) or "").strip() or q["suggest"] for q in idea["questions"]})
    b.receipts().save(state)
    return b.go_on(build_id)


def _texts(lines: Any) -> dict[str, str]:
    if lines is None:
        return {}
    if not isinstance(lines, dict) or not all(isinstance(v, str) and len(v) <= 400 for v in lines.values()):
        raise _builds().BuildError("A changed line must be a text of at most 400 characters.")
    return {str(k): v for k, v in lines.items()}


def change(build_id: str, lines: Any, **how: Any) -> dict[str, Any]:
    """A new version of a build with some of its assumptions changed; every other one stands. The old one is stopped if it still ran."""
    b = _builds()
    state = _get(build_id)
    idea = state.get("idea") or {}
    if not idea.get("lines"):
        raise b.BuildError("HS assumed nothing here that could be changed. Change the request itself and start it again.")
    new = idea_reader.change(idea, _texts(lines))
    if new["lines"] == idea["lines"]:
        raise b.BuildError("Nothing was changed.")
    if state["state"] in ("running", "waiting"):
        stop(build_id)
    req = state["request"]
    return b.start({**req, "title": state["title"], "after": build_id, **({"designer": state["chosen"]} if state.get("chosen") else {})}, idea=new, **how)


def stop(build_id: str) -> None:
    b = _builds()
    state = _get(build_id)
    (b.root() / build_id / OWN).unlink(missing_ok=True)  # to stop is to stop, not to hand over
    if state["state"] in ("waiting", "interrupted"):
        state.update(state="done", stage="stopped", error="You stopped this build.", finished_at=time.time(), wait=None)
        b.receipts().save(state)
        return
    (b.root() / build_id / ".stop").touch()


def _unread(state: dict[str, Any]) -> bool:
    """A design that passes and that no second reader gave a verdict on."""
    review = (state.get("result") or {}).get("review")
    return isinstance(review, dict) and review.get("blocking") is None


def now(build_id: str) -> dict[str, Any]:
    """Go on with a build that waits, was stopped, broke or did not pass: in its own folder, from what is there."""
    b = _builds()
    state = _get(build_id)
    if state["state"] == "running":
        raise b.BuildError("This one is already going.")
    if state["state"] == "waiting" and state.get("stage") == "question":
        raise b.BuildError("HS needs an answer first.")
    from .not_finished import open_points

    if (state.get("result") or {}).get("ok") and not _unread(state) and not any(p["blocks"] for p in open_points(state)):
        raise b.BuildError("This one is finished. Change something to get a new version.")
    if state.get("kept"):
        raise b.BuildError("This project was brought in from outside; HS did not design it.")
    job = Path(state["job_dir"])
    draft = job / "draft/design"
    if draft.is_dir() and state["state"] != "waiting":  # stopped or broken in the middle: the draft is newer than anything handed in
        shutil.rmtree(job / "design", ignore_errors=True)
        shutil.copytree(draft, job / "design")
    state.pop("waits", None)
    if state.get("chosen") == OWN_AGENT:  # going on here means that HS designs it after all
        state.update(chosen="", model="")
    if lay := (state.get("wait") or {}).get("since") or state.get("finished_at") or (state.get("updated_at") if state["state"] == "interrupted" else None):
        state["waited_s"] = float(state.get("waited_s") or 0) + max(0.0, time.time() - float(lay))  # nobody worked on it since
    _keep_waiting(state, "allowance")
    return b.go_on(build_id)


# ------------------------------------------------------------------------------------------------------ the person's own agent

START = """# {title}

You are designing this for the person who owns this folder, with Hardware Splicer (HS) as your workshop. HS judges the result; you design it.

1. Read `brief.md` (what is asked, and which lines HS only assumed), `inventory.json` (what the person has) and `faults.md` (mistakes made before).
2. Put the whole design in `design/`. `HS_TOOLS.md` lists HS's checks and makers.{draft}
3. Test as you go, from this folder: `{suite}`. It prints every failure. It is a minimum: also try what the brief says and the suite does not.{workshop}
4. Never weaken a check, never write a shop link from memory, never call something tested that was not. Nothing has been built by hand: say so.
5. When it passes, or when you cannot get further, write what is left in `notes.md` and run: `{done}`. HS tests it again itself and shows it in the app.
"""


def _workshop(run: str) -> str:
    """The quick checks, the dispute of a wrong test and the review by somebody else, where this HS has them."""
    if importlib.util.find_spec("hardware_splicer.agent_job_cli") is None:
        return ""
    guide = repo_root() / "docs/AGENT_WORKSHOP.md"
    return (f" Quicker: `alias hs-job='{run} -m hardware_splicer.agent_job_cli'`, then `hs-job refresh --job .` once, `hs-job check` in seconds, `hs-job run` for all of it, "
            "`hs-job dispute` where a test is wrong and `hs-job review` to have it read by an agent that did not design it" + (f" (all in {guide})." if guide.is_file() else "."))


def own_agent(build_id: str, wait_s: float = 20.0) -> dict[str, Any]:
    """The job as a folder for the person's own agent, and one line to paste. The build waits until the design comes back. One that is being designed is stopped first,
    and what there is of it goes along."""
    b = _builds()
    state = _get(build_id)
    if state["state"] == "running":
        # the record belongs to the thread at work: it is told, and hands over itself when its step has ended
        job = Path(state["job_dir"])
        (job / OWN).touch()
        if state.get("prepared"):  # before that there is no brief to hand over: HS reads on, and then hands over in place of designing
            (job / ".stop").touch()
        until = time.time() + (wait_s if state.get("prepared") else 0)
        while time.time() < until and (state := _get(build_id))["state"] == "running":
            time.sleep(0.25)
        if state["state"] == "running":
            return {"pending": True, "says": _TAKES_OVER if state.get("prepared") else _AFTER_READING}
        (job / OWN).unlink(missing_ok=True)
    if state["state"] == "waiting" and state.get("stage") == "question":
        raise b.BuildError("HS needs an answer first.")
    if state.get("kept"):
        raise b.BuildError("This project was brought in from outside; HS has no brief for it.")
    job = Path(state["job_dir"])
    if not (job / "brief.md").is_file() or not (job / "acceptance.py").is_file():
        raise b.BuildError("HS has not read this request yet, so there is no brief to hand over. Go on with it first.")
    folder = write_handoff(state)
    _keep_waiting(state, "own_agent")
    return _pasted(folder)


def _pasted(folder: Path) -> dict[str, Any]:
    return {"folder": str(folder), "paste": f"cd {shlex.quote(str(folder))} && claude \"Read START.md and do what it says.\"", "says": "Paste this line into a terminal. It starts your own agent on this job."}


def handoff_folder(state: dict[str, Any]) -> Path:
    return Path(os.environ.get("HARDWARE_SPLICER_HANDOFF_DIR") or _builds().root().parent / "handoff") / str(state.get("id"))


def handed(state: dict[str, Any]) -> dict[str, Any] | None:
    """Where the job of a build that is with the person's own agent is, and the line that starts it."""
    folder = handoff_folder(state)
    return _pasted(folder) if state.get("state") == "waiting" and state.get("stage") == "own_agent" and folder.is_dir() else None


def to_hand_over(state: dict[str, Any]) -> bool:
    """Whether this one goes to the person's own agent: chosen when it was asked for, or while it was under way."""
    return state.get("chosen") == OWN_AGENT or (Path(state["job_dir"]) / OWN).exists()


def write_handoff(state: dict[str, Any]) -> Path:
    """The folder with everything an agent needs, written once."""
    from . import machine_agent_loop as al

    b, build_id, job = _builds(), state["id"], Path(state["job_dir"])
    folder = handoff_folder(state)
    if not folder.is_dir():  # handing it over twice must not undo what the agent did
        folder.mkdir(parents=True)
        for name in ("brief.md", "acceptance.py", "inventory.json", "owned.json", "design_research.json", "function_spec.json", "job_spec.json", "request.txt"):
            if (job / name).is_file():
                shutil.copy2(job / name, folder / name)
        shutil.copy2(al.FAULTS, folder / "faults.md")
        (folder / "HS_TOOLS.md").write_text(al.tool_reference(), encoding="utf-8")
        draft = next((d for d in (job / "draft/design", job / "design") if d.is_dir() and any(d.iterdir())), None)
        shutil.copytree(draft, folder / "design") if draft else (folder / "design").mkdir()
        shutil.copy2(job / "design_notes.md", folder / "notes.md") if (job / "design_notes.md").is_file() else (folder / "notes.md").write_text("# Notes\n", encoding="utf-8")
        src = shlex.quote(str(repo_root() / "src"))
        run = f"PYTHONPATH={src} {shlex.quote(sys.executable)}"
        state_at = f"HARDWARE_SPLICER_STATE_DIR={shlex.quote(str(b.root().parent))}"
        (folder / "START.md").write_text(START.format(title=state["title"], workshop=_workshop(run), suite=f"{run} acceptance.py design",
                                                      done=f"{state_at} {run} -m hardware_splicer.build_flow back {build_id}",
                                                      draft=" There is an unfinished design in it already; keep what is good." if draft else ""), encoding="utf-8")
    return folder


def hand_back(build_id: str, wait: bool = True, folder: Path | None = None, by: str = "your own agent", before: Any = None, after: Any = None) -> dict[str, Any]:
    """Take the design out of the handed-over folder (or out of ``folder``), run HS's own copy of the whole suite on it, and finish the build. ``before``: called with the build's
    folder before the suite runs. ``after``: called with the state it ended in."""
    b = _builds()
    state = _get(build_id)
    folder = folder or handoff_folder(state)
    if not (folder / "design/machine.json").is_file():
        raise b.BuildError("There is no design in the handed-over folder yet: design/machine.json is missing." if folder == handoff_folder(state)
                           else "There is nothing to keep yet: nobody has written a parts list. What there is stays on the desk, and you can go on with it.")
    journal = b.receipts()
    if state["state"] != "waiting":
        _keep_waiting(state, "own_agent")
    state, lease = journal.resume(build_id)
    state.update(stage="checking", error=None)
    journal.save(state)
    if not wait:
        first = json.loads(json.dumps(state))
        threading.Thread(target=_check, args=(state, journal, lease, folder, by, before, after), daemon=True, name=f"hs-build-{build_id}").start()
        return first
    _check(state, journal, lease, folder, by, before, after)
    return state


NO_TOOL = re.compile(r"(?:arduino-cli|step harness) not found|this simavr step harness is older")


def _check(state: dict[str, Any], journal: Any, lease: int, folder: Path, by: str = "your own agent", before: Any = None, after: Any = None) -> None:
    from . import buildability_gate, machine_agent_loop as al, papers, splice_record

    job = Path(state["job_dir"])
    try:
        al._deliver(folder / "design", job)
        if (folder / "notes.md").is_file() and not (folder / "notes.md").is_symlink():
            shutil.copy2(folder / "notes.md", job / "design_notes.md")
        if (folder / splice_record.FILE).is_file():  # what was joined there
            splice_record.save(job, splice_record.load(folder))
        if (folder / "reviews").is_dir():  # the readings its agent had made are part of what is known of this design
            papers.copy_readings(folder / "reviews", job)
        if before:
            before(job)
        al.ask_shops(job, job / "design")
        verdict = al.run_suite(job, job / "design")
        papers.looked_anew(job, "prices", "tests", "design")
        failures = verdict.get("failures") or []
        if gone := [f for f in failures if NO_TOOL.search(str(f))]:  # said of this machine, not of the design (a sound one was shown as failing two tests, 24 Dec 2026)
            raise RuntimeError(f"HS's own tools were not found, so nothing was tested: {gone[0]}. The design is as it was; bring it back once that is mended")
        state.update(state="done", stage="finished", model=by, wait=None, error=None, finished_at=time.time(), picture_started=time.time(),
                     buildability_gate=buildability_gate.audit_design(job / "design"),
                     result={"ok": bool(verdict.get("ok")), "summary": f"made by {by}: {'passes' if verdict.get('ok') else f'{len(failures)} failure(s)'}",
                             "stopped": "", "turns": 0, "submissions": 1, "result": verdict, "review": None})
        journal.save(state)
    except Exception as exc:  # noqa: BLE001 - the folder is untouched, so it can be mended and brought back again
        state.update(state="waiting", stage="own_agent", error=f"HS could not take the design in: {str(exc)[:300]}")
        journal.save(state)
        if after:
            after(state)
        return
    finally:
        os.close(lease)
    if after:
        after(state)
    _builds()._take_picture(state, journal)


# --------------------------------------------------------------------------------------------------------- builds that wait

def _cut_short(state: dict[str, Any], now_: float) -> bool:
    """Whether a restart of HS ended this and HS goes on with it: lately, and not for the third time."""
    return state.get("state") == "interrupted" and state.get("kind") == "build" and now_ - float(state.get("updated_at") or 0) < INTERRUPTED_S and int(state.get("restarts") or 0) < 2


def look(now_: float | None = None) -> list[str]:
    """Take up every build that waited for an allowance and can go on, and those a restart of HS cut short. Returns their ids."""
    b = _builds()
    now_ = time.time() if now_ is None else now_
    due, meters = [], None
    for state in b.every()[0]:
        short = _cut_short(state, now_)
        if not short and not (state["state"] == "waiting" and state.get("stage") == "allowance"):
            continue
        meters = allowance.read() if meters is None else meters
        ready, _ = allowance.order([d["id"] for d in b.designers()], None, meters, now_)
        until = (state.get("wait") or {}).get("until")
        if short or ready and (not until or until <= now_ or (state.get("wait") or {}).get("since", 0) < now_ - TRY_AGAIN_S and meters):
            due.append((state, short))
    started = []
    for state, short in reversed(due):  # oldest first
        with contextlib.suppress(RunConflict, RunUnavailable, OSError, b.BuildError):
            if short:
                state["restarts"] = int(state.get("restarts") or 0) + 1
                b.receipts().save(state)
                now(state["id"])
            else:
                b.go_on(state["id"])
            started.append(state["id"])
    return started


_WATCH = threading.Lock()


def watch(every_s: float = 60.0) -> None:
    """Look once a minute, in one thread for the whole program. ``HARDWARE_SPLICER_AUTOSTART=0`` leaves waiting builds alone."""
    if os.environ.get("HARDWARE_SPLICER_AUTOSTART") == "0" or not _WATCH.acquire(blocking=False):
        return

    def loop() -> None:
        from . import papers

        with contextlib.suppress(Exception):
            papers.at_start()
        while True:
            time.sleep(every_s)
            with contextlib.suppress(Exception):  # one bad record must not stop the others from ever starting
                look()

    threading.Thread(target=loop, daemon=True, name="hs-build-watch").start()


def main(argv: list[str] | None = None) -> int:
    import argparse

    ap = argparse.ArgumentParser(description="Bring a design back to Hardware Splicer from the folder it was handed over in.")
    ap.add_argument("what", choices=["back"])
    ap.add_argument("build")
    ns = ap.parse_args(argv)
    from .outside_tools_setup import load_tools_env

    load_tools_env()  # this runs in the agent's own shell, which knows nothing of HS's compiler and simulator
    try:
        state = hand_back(ns.build)
    except (_builds().BuildError, FileNotFoundError, RunConflict) as exc:
        print(str(exc))
        return 2
    if state["state"] != "done":
        print(state.get("error"))
        return 2
    said = status(state)
    print(said["says"], *(f"\n- {f}" for f in ((state["result"]["result"] or {}).get("failures") or [])[:30]))
    print(json.dumps({"id": state["id"], "ok": state["result"]["ok"]}))
    return 0 if state["result"]["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
