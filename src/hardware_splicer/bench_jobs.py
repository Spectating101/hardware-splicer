"""Client jobs for the workbench: what each make-it-work job asked for, how the design loop went, what the acceptance
suite found, and the kit the design ships with.

Everything is read from the job's tracked records (``brief.md``, ``loop_log.jsonl``, ``design/``, ``traces.json``);
nothing is run or re-judged here. A job whose design never passed shows its last failures, not a verdict.
"""
from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

from .acceptance_trace import suite_fingerprint
from .state_paths import repo_root

JOBS_DIR = Path("projects") / "make-it-work"
KIT_SUFFIXES = {".md": "text/markdown", ".svg": "image/svg+xml", ".cir": "text/plain", ".ino": "text/plain",
                ".st": "text/plain",   # an IEC 61131-3 structured-text PLC program
                ".csv": "text/csv",    # vendor PLC symbol tables (e.g. Delta ISPSoft globals/locals)
                ".json": "application/json"}
SAID_MAX = 1600
GROUPED_MAX = 12
_FILE_LINK = re.compile(r"\[([^\]]+)\]\(file://[^)]*\)")   # the designer's links into its throwaway workspace


def _root(root: Path | None) -> Path:
    return (root or repo_root()) / JOBS_DIR


def _sections(text: str) -> tuple[str, str, list[dict[str, str]]]:
    """The brief's title, its opening paragraph, and every ``## `` section in order."""
    title, intro, sections, cur, buf = "", [], [], None, []
    for line in text.splitlines():
        if line.startswith("# ") and not title:
            title = line[2:].strip()
            continue
        if line.startswith("## "):
            if cur is not None:
                sections.append({"heading": cur, "text": "\n".join(buf).strip()})
            cur, buf = line[3:].strip(), []
            continue
        (buf if cur is not None else intro).append(line)
    if cur is not None:
        sections.append({"heading": cur, "text": "\n".join(buf).strip()})
    first = "\n".join(intro).strip().split("\n\n")[0].replace("\n", " ")
    return title.removeprefix("Job: ").strip(), first, sections


def _rounds(path: Path) -> list[dict[str, Any]]:
    if not path.is_file():
        return []
    rows = []
    for line in path.read_text(encoding="utf-8").splitlines():
        try:
            rows.append(json.loads(line))
        except json.JSONDecodeError:
            continue
    return rows


def _clean(text: str | None) -> str:
    return _FILE_LINK.sub(r"\1", text or "")


def _verdict(value: Any) -> str | None:
    """The verdict word a suite starts a scenario's entry with ("pass" or "FAIL"), else None."""
    if not isinstance(value, str):
        return None
    word = value.split(" ", 1)[0]
    return word if word in ("pass", "FAIL") else None


def _tally(section: Any) -> dict[str, int] | None:
    """Pass count for a section of scenario verdicts; None for a section of measured values."""
    if not isinstance(section, dict) or not section or any(_verdict(v) is None for v in section.values()):
        return None
    passed = sum(1 for v in section.values() if _verdict(v) == "pass")
    return {"passed": passed, "total": len(section)}


def _kit(design: Path) -> list[dict[str, Any]]:
    if not design.is_dir():
        return []
    files = []
    for p in sorted(design.rglob("*")):
        rel_parts = p.relative_to(design).parts
        if p.is_file() and p.suffix.lower() in KIT_SUFFIXES and not any(part.startswith(".") for part in rel_parts):
            rel = "/".join(rel_parts)
            files.append({"path": rel, "bytes": p.stat().st_size, "type": KIT_SUFFIXES[p.suffix.lower()]})
    return files


def _job_dirs(root: Path | None) -> list[Path]:
    base = _root(root)
    if not base.is_dir():
        return []
    return [d for d in sorted(base.iterdir()) if d.is_dir() and (d / "brief.md").is_file()]


def _suite_state(recorded: str | None, current: str | None) -> str:
    """Whether a verdict came from the suite as it is now: current, older, or unrecorded (logged before HS kept it)."""
    if not recorded or not current:
        return "unrecorded"
    return "current" if recorded == current else "older"


def _traces_suite(path: Path) -> str | None:
    try:
        return json.loads(path.read_text(encoding="utf-8")).get("suite")
    except (OSError, json.JSONDecodeError):
        return None


def _summary(d: Path) -> dict[str, Any]:
    title, intro, _ = _sections((d / "brief.md").read_text(encoding="utf-8"))
    rounds = _rounds(d / "loop_log.jsonl")
    last = rounds[-1] if rounds else {}
    report = last.get("report") or {}
    current = suite_fingerprint(d / "acceptance.py")
    traces_path = d / "traces.json"
    designed = [r for r in rounds if not r.get("recheck")]   # a re-check runs the suite only, no designer
    return {"name": d.name, "title": title, "intro": intro, "rounds": len(designed), "ok": bool(last.get("ok")) if rounds else None,
            "rechecked": bool(last.get("recheck")),
            "failures": last.get("failures"), "quote_ntd": report.get("quote_ntd"), "parts_ntd": report.get("parts_ntd"),
            "traces": traces_path.is_file(), "verdict_suite": _suite_state(last.get("suite"), current),
            "traces_suite": _suite_state(_traces_suite(traces_path), current) if traces_path.is_file() else None}


def jobs(root: Path | None = None) -> dict[str, Any]:
    return {"jobs": [_summary(d) for d in _job_dirs(root)], "source": JOBS_DIR.as_posix()}


def _job_dir(name: str, root: Path | None) -> Path:
    for d in _job_dirs(root):
        if d.name == name:
            return d
    raise KeyError(name)


def job(name: str, root: Path | None = None) -> dict[str, Any]:
    d = _job_dir(name, root)
    title, intro, sections = _sections((d / "brief.md").read_text(encoding="utf-8"))
    rounds = _rounds(d / "loop_log.jsonl")
    last = rounds[-1] if rounds else {}
    report = last.get("report") or {}
    try:
        machine = json.loads((d / "design" / "machine.json").read_text(encoding="utf-8"))
    except (FileNotFoundError, json.JSONDecodeError):
        machine = {}
    return {
        **_summary(d),
        "sections": sections,
        "report": report,
        "salvage_review": last.get("judge"),
        "tally": {k: t for k, v in report.items() if (t := _tally(v)) is not None},
        "rounds_detail": [{"round": r.get("round"), "at": r.get("at"), "ok": bool(r.get("ok")),
                           "suite": _suite_state(r.get("suite"), suite_fingerprint(d / "acceptance.py")),
                           "recheck": bool(r.get("recheck")),
                           "failures": r.get("failures"), "designer_seconds": r.get("designer_seconds"),
                           "acceptance_seconds": r.get("acceptance_seconds"),
                           "grouped": [_clean(g) for g in (r.get("grouped") or [])[:GROUPED_MAX]],
                           "said": _clean(r.get("designer_said"))[:SAID_MAX]} for r in rounds],
        "controller": machine.get("controller"),
        "bom": machine.get("bom") or [],
        "quote": machine.get("quote") or {},
        "kit": _kit(d / "design"),
        "source": (JOBS_DIR / d.name).as_posix(),
    }


def traces(name: str, root: Path | None = None) -> dict[str, Any]:
    path = _job_dir(name, root) / "traces.json"
    if not path.is_file():
        raise FileNotFoundError(path)
    return json.loads(path.read_text(encoding="utf-8"))


def kit_file(name: str, rel: str, root: Path | None = None) -> tuple[Path, str]:
    """A kit file by its path inside ``design/``: only files the kit listing shows are served."""
    design = _job_dir(name, root) / "design"
    for f in _kit(design):
        if f["path"] == rel:
            return design / rel, f["type"]
    raise FileNotFoundError(rel)
