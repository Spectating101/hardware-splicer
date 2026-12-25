"""Check before I buy: the rules, the shop pages, and a fresh Claude that reads them (``buy_reader``), in one answer that is kept.

The answer lies beside the design (``check.json`` in a folder of its own) with the fingerprint of the files it was made from, so a
changed design shows an old answer as old. Claude reads on the owner's plan or not at all (``claude_designer``). Where it does not
read, the answer says so and is the rules' part with the reading matter: never "nothing wrong".

    hs-job before-buying FOLDER --read
"""
from __future__ import annotations

import hashlib
import json
import os
import shutil
import tempfile
import threading
import time
from pathlib import Path
from typing import Any

from . import before_buying, buy_reader, claude_designer, own_fault
from .design_papers import Papers, _json

SCHEMA = "hs.buy_check.v1"
FOLDER = "before_buying"
READER = "a fresh Claude, on your plan"
TIMEOUT_S = 1800
BOUNDARY = "Read from the design's papers and the shops' pages. Nothing was bought, built or measured. What is not listed here is not thereby right."
_RANK = {"danger": 0, "stops": 1, None: 2, "money": 2, "delay": 3}
_UNSEEN = "so nobody has seen the part that will come"
_ONE = threading.Lock()  # one reading at a time: each takes a good part of the owner's five hours
_GOING: set[str] = set()


def fingerprint(folders: list[Path]) -> str:
    """Of every file of the design, by name and content."""
    whole = hashlib.sha256()
    for base in folders:
        for p in [base] if base.is_file() else sorted(base.rglob("*")) if base.is_dir() else []:
            rel = p.relative_to(base).parts
            if p.is_file() and not p.is_symlink() and FOLDER not in rel and "__pycache__" not in rel and not any(s.startswith(".") for s in rel):
                whole.update(f"{'/'.join(rel)}\0{hashlib.sha256(p.read_bytes()).hexdigest()}\n".encode())
    return whole.hexdigest()[:24]


def _about(p: Papers) -> dict[str, Any]:
    return _json(p.folder / "project.json") or _json(p.folder.parent / "project.json")


def _read(p: Papers, solids: list[dict[str, Any]], rows: list[dict[str, Any]], request: dict[str, Any], home: Path) -> tuple[dict[str, Any] | None, str, dict[str, Any]]:
    """(what Claude found with its places looked up, or None; why not; what the call took)."""
    if why := claude_designer.why_not():
        return None, why, {}
    room, took = home / "room", {}
    buy_reader.write_room(p, solids, rows, {**request, **_about(p)}, room)
    told = claude_designer.USED.set(took.update)
    try:
        with tempfile.TemporaryDirectory(prefix="hs_buy_check_") as tmp:  # away from the design's own folder, so that nothing else lies near it
            view = Path(tmp) / "design"
            shutil.copytree(room, view)
            got = claude_designer.claude_designer("opus", TIMEOUT_S, max_turns=120, tools="Read,Glob,Grep", most_chars=120_000, what="a check before buying")(view, buy_reader.PROMPT)
    finally:
        claude_designer.USED.reset(told)
    (home / "answer.txt").write_text(got["said"], encoding="utf-8")
    if not got["ok"]:
        return None, f"Claude did not finish: {got['error']}", took
    try:
        return buy_reader.settle(buy_reader.answer_json(got["said"]), p, rows, room), "", took
    except ValueError as exc:
        return None, f"{exc}. Its words are kept in {home / 'answer.txt'}.", took


def _merge(ruled: dict[str, Any], rows: list[dict[str, Any]], p: Papers, read: dict[str, Any] | None) -> list[dict[str, Any]]:
    """One list, the worst first. What the rules say of a part that Claude names too stands under Claude's; where Claude saw that part as right, both are told."""
    found = list(read["wrong"]) if read else []
    lines = {id(r): i for i, (_, r) in enumerate(buy_reader._pages(p, rows), 1) if r is not None}
    for w in ruled["wrong"]:
        if w["check"] == "risks" or w["wrong"].endswith(_UNSEEN):  # a guide that names no risks is no fault of the thing; a part nobody has seen is told as not checked
            continue
        row = next((r for r in rows if w["wrong"] in r.get("wrong", [])), None)
        part = lines.get(id(row)) if row else None
        says = w["wrong"].split(": ", 1)[-1] if w["check"] == "bought" else w["wrong"]
        if part and (same := next((f for f in found if f["part"] == part and f["by"] == "Claude"), None)):
            same.setdefault("also", []).append(says)
            continue
        found.append({"title": says, "what": "", "harm": None, "part": part, "name": row["part"] if row else None, "where": {"says": "the shop page" if row and row.get("page") else w["where"], **({"link": row["link"]} if row else {})}, "words": "", "found_again": True,
                      "instead": f"What would be right: {w['passes_when']}." if w.get("passes_when") else "", "costs": "", "costs_ntd": None, "sure": "likely", "by": "HS's rules",
                      **({"claude_thinks": read["fits"][part]} if read and part in read["fits"] else {})})
    return sorted(found, key=lambda f: (_RANK[f["harm"]], "claude_thinks" in f, f["sure"] != "certain", not f["found_again"]))


def check(design: Path, home: Path, *, also: list[Path] | None = None, request: dict[str, Any] | None = None, ask: bool = True, read: bool = True) -> dict[str, Any]:
    """The whole check of ``design``, kept in ``home``. ``also``: what else belongs to the project; a change there makes the answer old."""
    began, watched = time.time(), [design, *(also or [])]
    home.mkdir(parents=True, exist_ok=True)
    mark = fingerprint(watched)
    ruled, p, solids, rows = before_buying.gather(design, ask=ask, into=home)
    if ruled.get("why"):
        raise ValueError(ruled["why"][0].upper() + ruled["why"][1:] + ".")
    got, why, took = _read(p, solids, rows, request or {}, home) if read else (None, "Nobody asked Claude to read it.", {})
    unseen = [{"what": q.name, "why": "No shop page is named for it."} for q in p.bought() if not q.link] + [{"what": r["part"], "why": f"Its page could not be read: {r['unread']}."} for r in rows if r.get("unread")]
    dear = buy_reader.dear(p, rows) if ask else {}
    unseen += [{"what": r["part"], "why": " ".join(filter(None, ["The link is a search or a list, so nobody has seen the page of the one that will come.", dear.get(r["part"])]))} for r in rows if any(w.endswith(_UNSEEN) for w in r["wrong"])]
    unseen = ruled.get("asked", []) + unseen  # what the boards' papers leave open about the wiring: a question to settle before money is spent
    if not solids:
        unseen.append({"what": "Sizes in the 3D model", "why": "There is no STEP model HS could measure."})
    if read and not got:
        unseen.insert(0, {"what": "What only reading can find", "why": why})
    named = {u["what"] for u in unseen}
    out = {"schema": SCHEMA, "at": time.strftime("%Y-%m-%d %H:%M"), "of": mark, "read_by": READER if got else None, "why_not_read": None if got else why,
           "wrong": _merge(ruled, rows, p, got), "not_checked": unseen + [u for u in (got or {}).get("not_checked", []) if u["what"] not in named],
           "may_fail": (got or {}).get("may_fail") or [{"what": r} for r in ruled["risks"][:3]], "may_fail_by": "Claude" if got and got["may_fail"] else "the guide", "look": ruled["look"],
           "bought": len(p.bought()), "fits": len((got or {}).get("fits", {})), "dropped": (got or {}).get("dropped", 0), "reading": ruled["reading"], "seconds": round(time.time() - began),
           "took": {k: took[k] for k in ("seconds", "read", "written") if k in took}, "claim_boundary": BOUNDARY}
    _write(home / "check.json", out)
    return out


def _write(at: Path, value: dict[str, Any]) -> None:
    tmp = at.with_suffix(".tmp")
    tmp.write_text(json.dumps(value, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    tmp.replace(at)


def look(home: Path, watched: list[Path]) -> dict[str, Any]:
    """{going, failed, check, changed}: the last answer, whether the design has changed since, and whether one is being made."""
    going, last = _json(home / "going.json"), _json(home / "check.json")
    alive = bool(going) and (str(home) in _GOING if going.get("pid") == os.getpid() else _runs(going.get("pid")))
    return {"going": {"since": going["since"], "does": going.get("does")} if alive else None, "failed": None if alive or not going else going.get("failed") or "HS was stopped while it was at it. Ask again.",
            "check": last or None, "changed": bool(last) and last.get("of") != fingerprint(watched), "claude": claude_designer.why_not() or None}


def _runs(pid: Any) -> bool:
    try:
        os.kill(int(pid), 0)
        return True
    except (OSError, TypeError, ValueError):
        return False


def start(design: Path, home: Path, *, also: list[Path] | None = None, request: dict[str, Any] | None = None, wait_s: float = 0.0) -> dict[str, Any]:
    """Begin a check in the background, or go on with the one that is under way; then ``look``."""
    watched, name = [design, *(also or [])], str(home)
    if not look(home, watched)["going"]:
        home.mkdir(parents=True, exist_ok=True)
        going = {"since": time.time(), "pid": os.getpid(), "does": "reads the shop pages"}
        _GOING.add(name)
        _write(home / "going.json", going)

        def work() -> None:
            try:
                if not _ONE.acquire(blocking=False):
                    _write(home / "going.json", going | {"does": "waits for another check to end"})
                    _ONE.acquire()
                try:
                    _write(home / "going.json", going)
                    check(design, home, also=also, request=request)
                finally:
                    _ONE.release()
                (home / "going.json").unlink(missing_ok=True)
            except Exception as exc:  # noqa: BLE001 - whatever ended it is said on the page
                expected = isinstance(exc, (ValueError, RuntimeError, OSError))  # said in words by whoever raised it; anything else is HS breaking
                _write(home / "going.json", {"failed": str(exc)[:400] or type(exc).__name__} if expected else {"failed": own_fault.said("the design before buying", exc, design.parent.name), "broke": True})
            finally:
                _GOING.discard(name)
        threading.Thread(target=work, daemon=True, name="hs-buy-check").start()
    end = time.monotonic() + wait_s
    while name in _GOING and time.monotonic() < end:
        time.sleep(0.2)
    return look(home, watched)


def _of_build(state: dict[str, Any]) -> tuple[Path, Path, list[Path]]:
    job = Path(state["job_dir"])
    if state.get("live"):  # what lies on the desk is laid out anew at every change, so the answer is kept with the project
        from . import builds

        return job / "design", builds.root() / str(state["id"]) / FOLDER, [job / "edits", job / "owned.json"]
    return job / "design", job / FOLDER, [job / "edits", job / "owned.json"]


def look_build(state: dict[str, Any], get: Any) -> dict[str, Any]:
    """``look`` for a project of the app. One without an answer of its own names the last version that has one."""
    design, home, also = _of_build(state)
    out, before, seen = look(home, [design, *also]), state, {state["id"]}
    while not out["check"] and not out.get("older") and (last := before.get("after")) and last not in seen:
        seen.add(last)
        try:
            before = get(last)
        except (OSError, RuntimeError):
            break
        if had := _json(Path(before["job_dir"]) / FOLDER / "check.json"):
            out["older"] = {"id": last, "at": had["at"], "wrong": len(had["wrong"])}
    return out


def start_build(state: dict[str, Any]) -> dict[str, Any]:
    design, home, also = _of_build(state)
    return start(design, home, also=also, request=state.get("request") or {})


def beside(folder: Path) -> Path:
    """Where the answer about a folder on disk is kept: as ``before_buying.write`` has it."""
    from . import design_papers

    home = design_papers.load(folder).folder
    return (home.parent if home.name == "design" else home) / FOLDER
