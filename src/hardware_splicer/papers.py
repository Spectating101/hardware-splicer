"""The papers that say what is wrong with a design, and whether they are still there. A missing paper never improves a design's standing.

A project was copied without the folder of the person's own agent, and with it went four serious faults: its page said "Worked in simulation" and "Nobody
has read this design a second time" (25 Dec 2026). What is not found is not the same as nothing found. So HS writes down which papers it has had of each
design, beside the design's record and not in the design (``receipts/<id>.papers``). One that is gone later is said to be gone, and the design counts as
not finished until it is back or the thing is looked at anew.

``KINDS`` is every place that a fault, a doubt or an open question is read from when HS says how a design stands. A new source belongs in it;
``tests/test_papers.py`` takes away every file of a design in turn and finds one that is missing here.
"""
from __future__ import annotations

import contextlib
import json
import os
import shutil
import threading
import time
from pathlib import Path
from typing import Any

KINDS = {"readings": "the readings of this design", "design": "the design itself", "prices": "what the shops said of its parts", "joins": "what joins what in it",
         "buying": "the check before buying", "judged": "what HS found on the desk where it is worked on", "tests": "its last test run"}
AGAIN = {"readings": "Have it read again before you buy or build anything.", "design": "Bring its folder back; without it nothing can be said of it.", "prices": "Have the prices looked up again.",
         "joins": "Look at the joins again.", "buying": "Check it again before you buy.", "judged": "Have HS look at it again.", "tests": "Have it tested again."}
_LOCK = threading.Lock()


def _root() -> Path:
    from . import builds

    return builds.root()


def _ledger(build_id: str) -> Path:
    return _root() / "receipts" / f"{build_id}.papers"


def _json(at: Path) -> dict[str, Any]:
    try:
        got = json.loads(at.read_text(encoding="utf-8"))
        return got if isinstance(got, dict) else {}
    except (OSError, ValueError):
        return {}


def _ours(state: dict[str, Any]) -> Path | None:
    """The folder of a project of this app. A design that is only looked at (a folder of a test, of an agent) has no record here."""
    if not state.get("id") or not state.get("job_dir"):
        return None
    home = _root() / str(state["id"])
    return home if state.get("live") or Path(str(state["job_dir"])) == home else None


def _there(state: dict[str, Any], home: Path) -> dict[str, int]:
    """{"kind/where/file": how much of it} of every paper there is now."""
    from . import buy_check, price_evidence as pe, second_reading, splice_record, work_api, work_session

    out: dict[str, int] = {}

    def has(kind: str, where: str, folder: Path, *names: str) -> None:
        out.update({f"{kind}/{where}/{n}": 1 for n in names if (folder / n).is_file()})
    record = {**state, "job_dir": str(home)}
    if state.get("kept"):
        has("design", "home", home, "design/project.json")
    else:
        has("design", "home", home, "design/machine.json")
        if n := sum(1 for r in second_reading.readings(record) if r.get("blocking") is not None):
            out["readings/home/all"] = n
        if second_reading.handoff(record).is_dir():
            out["handed/home/folder"] = 1
        if not state.get("result"):  # a build that was stopped is told by its last run
            has("tests", "home", home, "draft/suite.json", "passed/record.json")
    has("prices", "home", home, pe.ANSWERS, pe.CHECKS)
    has("joins", "home", home, splice_record.FILE, "owned.json")
    has("buying", "home", home, f"{buy_check.FOLDER}/check.json")
    if work_session.begun(state):
        s = work_session.of(state)
        if s.meta.get("build") == state["id"]:
            has("judged", "desk", s.own, "judged.json")
            if (seen := work_api.live(record)).get("live"):
                out["live/desk/changes"] = 1
                at = Path(seen["job_dir"])
                has("design", "desk", at, "design/project.json" if state.get("kept") else "design/machine.json")
                has("prices", "desk", at, pe.ANSWERS, pe.CHECKS)
                has("joins", "desk", at, splice_record.FILE, "owned.json")
    return out


def _write(at: Path, value: dict[str, Any]) -> None:
    tmp = at.with_name(f"{at.name}.{os.getpid()}.part")
    tmp.write_text(json.dumps(value, ensure_ascii=False, indent=1), encoding="utf-8")
    tmp.replace(at)


def missing(state: dict[str, Any]) -> list[dict[str, Any]]:
    """[{kind, says, next}] for each kind of paper HS has had of this design and cannot find now. What is there now is written down on the way."""
    home = _ours(state)
    if home is None or state.get("state") == "running":  # while it is made, papers come and go
        return []
    now = _there(state, home)
    # only while the desk has changes that are not kept do papers there belong to this design: once they are kept they lie with it. A design that was kept
    # halfway was called lost for good, because the desk it came from had nothing new on it any more (26 Dec 2026)
    on_desk = bool(now.pop("live/desk/changes", 0)) or state.get("stage") == "session"
    with _LOCK:
        had = _json(_ledger(str(state["id"])))
        known = had.get("papers") if isinstance(had.get("papers"), dict) else {}
        most = {k: max(int(known.get(k) or 0), int(now.get(k) or 0)) for k in {*known, *now}}
        if most != known and home.is_dir():
            with contextlib.suppress(OSError):
                _write(_ledger(str(state["id"])), {"papers": most, "at": time.time()})
    gone = {k.split("/")[0] for k, n in most.items() if int(now.get(k) or 0) < n and not k.startswith("handed/") and (on_desk or k.split("/")[1] != "desk")}
    if not state.get("kept"):
        if (state.get("result") or {}).get("ok") and not any(k.startswith("design/") for k in now):
            gone.add("design")
        if state.get("model") == "your own agent" and "handed/home/folder" not in most and not now.get("readings/home/all"):
            gone.add("readings")  # it was handed out, and neither its folder nor anything of what was read there is to be found
    elif not now.get("design/home/design/project.json"):
        gone.add("design")
    return [{"kind": k, "says": f"{KINDS[k]} cannot be found", "next": AGAIN[k]} for k in KINDS if k in gone]


def forget(build_id: str, *kinds: str, where: str) -> None:
    """HS itself took these away: a person gave up the changes on the desk."""
    with _LOCK:
        at = _ledger(build_id)
        had = _json(at)
        papers = had.get("papers") or {}
        left = {k: v for k, v in papers.items() if not (k.split("/")[1] == where and (not kinds or k.split("/")[0] in kinds))}
        if left != papers:
            with contextlib.suppress(OSError):
                _write(at, {**had, "papers": left})


def looked_anew(job: Path, *kinds: str) -> None:
    """These were made again for the design as it is now, so what was lost of them before is no longer waited for."""
    if job.parent == _root():
        forget(job.name, *kinds, where="home")


def bring_home(state: dict[str, Any]) -> bool:
    """Readings that lie only in the folder of the person's own agent are copied to the build they are about. Nothing is taken away there."""
    from . import second_reading

    home = _ours(state)
    if home is None or not home.is_dir() or state.get("kept") or state.get("state") != "done":
        return False
    there = second_reading.handoff(state) / "reviews"
    if (home / "reviews").exists() or there.is_symlink() or not any(there.glob("R*/review.json")):
        return False
    return copy_readings(there, home)


def copy_readings(source: Path, job: Path) -> bool:
    """Each round as a whole; a round the build already has and the source has not is kept."""
    rounds = [p for p in sorted(source.iterdir()) if p.is_dir() and not p.is_symlink() and (p / "review.json").is_file()]
    for p in rounds:
        part, to = job / f".reviews.{p.name}.part", job / "reviews" / p.name
        shutil.rmtree(part, ignore_errors=True)
        shutil.copytree(p, part, ignore=shutil.ignore_patterns("pack"))
        to.parent.mkdir(exist_ok=True)
        if to.exists():
            shutil.rmtree(to)
        part.rename(to)
    return bool(rounds)


def at_start() -> int:
    """Once when HS starts: bring home what lies elsewhere, and write down what there is of every design."""
    from . import builds

    n = 0
    for state in builds.every()[0]:
        with contextlib.suppress(Exception):  # one bad record must not keep the others from being looked after
            n += bring_home(state)
            missing(state)
    return n
