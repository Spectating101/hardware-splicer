"""Client jobs for the workbench: what each make-it-work job asked for, how the design loop went, what the acceptance
suite found, and the kit the design ships with.

Everything is read from the job's tracked records (``brief.md``, ``loop_log.jsonl``, ``design/``, ``traces.json``);
nothing is run or re-judged here. A job whose design never passed shows its last failures, not a verdict.
"""
from __future__ import annotations

import ast
import json
import math
import re
from collections import Counter
from pathlib import Path
from typing import Any

from .acceptance_trace import suite_fingerprint
from .state_paths import repo_root

JOBS_DIR = Path("projects") / "make-it-work"
KIT_SUFFIXES = {".md": "text/markdown", ".svg": "image/svg+xml", ".png": "image/png", ".cir": "text/plain", ".ino": "text/plain",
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


def _picture(design: Path) -> str | None:
    """The kit file that shows the design best: its layout drawing, else a board seen at an angle."""
    paths = [f["path"] for f in _kit(design) if f["type"].startswith("image/")]
    return next((p for want in (r"[^/]*layout\.svg", r".*_iso\.png") for p in paths if re.fullmatch(want, p)), None)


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
            "picture": _picture(d / "design"),
            "traces": traces_path.is_file(), "verdict_suite": _suite_state(last.get("suite"), current),
            "traces_suite": _suite_state(_traces_suite(traces_path), current) if traces_path.is_file() else None}


def jobs(root: Path | None = None) -> dict[str, Any]:
    return {"jobs": [_summary(d) for d in _job_dirs(root)], "heldout_jobs": heldout_jobs(root),
            "source": JOBS_DIR.as_posix()}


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


# Held-out delivery evidence is not a runnable job. Never add these directories to
# _job_dirs: live trial, audit and kit endpoints intentionally cannot address them.
_HELDOUT = JOBS_DIR / "heldout"
_ARCHIVES = Path("docs/status/generated")
_MAX_HELDOUT_LOG_BYTES = 20 * 1024 * 1024
_SLUG = re.compile(r"[a-z0-9][a-z0-9_-]*\Z")
_LOG = re.compile(r"loop_log(?:\.[a-zA-Z0-9_-]+)?\.jsonl\Z")
_FIELD_ROOTS = ("function", "controller", "temp_sensor", "current_sense", "enclosure",
                "bom", "power_budget", "thermal", "mechanical", "hinge", "quote")
_FIELD = re.compile(r"\b(?:" + "|".join(_FIELD_ROOTS) + r")(?:\.[a-zA-Z_][a-zA-Z_0-9]*)+\b")


def _safe_dir(path: Path, root: Path) -> bool:
    """Only real directories below the trusted repository root, not symlink aliases."""
    try:
        parts = path.relative_to(root).parts
        return bool(parts) and path.is_dir() and all(not (root / Path(*parts[:i])).is_symlink()
                                                     for i in range(1, len(parts) + 1))
    except (OSError, ValueError):
        return False


def _heldout_dirs(root: Path) -> dict[str, tuple[Path, list[Path]]]:
    jobs_dir, archives = root / _HELDOUT, root / _ARCHIVES
    if not (_safe_dir(jobs_dir, root) and _safe_dir(archives, root)):
        return {}
    try:
        batches = [p for p in sorted(archives.iterdir())
                   if p.name.startswith("heldout-outside-") and _safe_dir(p, root)]
        job_dirs = sorted(jobs_dir.iterdir())
    except OSError:
        return {}
    found = {}
    for job_dir in job_dirs:
        if not _SLUG.fullmatch(job_dir.name) or not _safe_dir(job_dir, root):
            continue
        dirs = [batch / job_dir.name for batch in batches if _safe_dir(batch / job_dir.name, root)]
        if dirs:
            found[job_dir.name] = (job_dir, dirs)
    return found


def _heldout_title(slug: str) -> str:
    # The scaffold heading can be a truncated sentence from the prompt.
    return slug.replace("-", " ").replace("_", " ").capitalize()


def _heldout_brief(job_dir: Path) -> tuple[str, str, str]:
    brief = job_dir / "brief.md"
    try:
        text = brief.read_text(encoding="utf-8") if brief.is_file() and not brief.is_symlink() else ""
    except (OSError, UnicodeError):
        text = ""
    _, intro, _ = _sections(text)
    return _heldout_title(job_dir.name), intro, text


def heldout_jobs(root: Path | None = None) -> list[dict[str, Any]]:
    root = (root or repo_root()).resolve()
    return [{"name": slug, "title": _heldout_title(slug)} for slug in _heldout_dirs(root)]


def _recorded_number(value: Any) -> int | None:
    return value if type(value) is int and value >= 0 else None


def _scenario(name: str, raw: Any) -> dict[str, Any]:
    """Extract the suite's literal verdict and measurements, NEVER judge the numbers."""
    verdict, metrics, clock = None, None, None
    if isinstance(raw, str):
        word, _, rest = raw.partition(" ")
        # A suite whose runs start at a time of day writes it before the measurements: "pass 05:59:40 {...}".
        if (m := re.fullmatch(r"((?:[01]\d|2[0-3]):[0-5]\d:[0-5]\d) (\{.*\})", rest, re.S)):
            clock, rest = m.group(1), m.group(2)
        if word in ("pass", "FAIL"):
            if not rest:
                verdict = word
            elif rest.startswith("{") and rest.endswith("}") and len(rest) <= 8192:
                try:
                    value = ast.literal_eval(rest)
                    # Only JSON-compatible, finite dictionaries are displayed as structured measurements.
                    if isinstance(value, dict):
                        metrics = json.loads(json.dumps(value, allow_nan=False))
                        verdict = word
                except (ValueError, SyntaxError, TypeError, OverflowError, MemoryError, RecursionError):
                    pass
    entry = {"name": name, "verdict": verdict, "metrics": metrics, "recorded": raw}
    if clock is not None and verdict is not None:
        entry["clock_start"] = clock
    if raw is None:
        entry["unreadable"] = True  # explicit null, unlike an absent scenario entry
    return entry


def _failure(message: str, brief: str) -> dict[str, Any]:
    fields = list(dict.fromkeys(_FIELD.findall(message)))
    section = message.partition(":")[0]
    if not fields and section in _FIELD_ROOTS:
        fields = [section]
    if "bom line " in message.lower() and re.search(r"\bwhy_not_salvaged\b", message):
        fields.append("why_not_salvaged")  # the original message identifies the BOM line
    # Older generic messages did not name these keys. A current brief reference
    # is separate context, not a claimed historical field or historical value.
    brief_fields = []
    for prefix, field in (("enclosure: min wall", "min_wall_thickness_mm"),
                          ("enclosure: dimensions", "closed_dimensions_mm"),
                          ("enclosure: mass", "total_mass_g")):
        if message.startswith(prefix) and re.search(r"`" + field + r"`", brief):
            brief_fields.append("enclosure." + field)
    return {"message": message, "named_fields": fields, "current_brief_fields": brief_fields}


def _recorded_judges(value: Any) -> tuple[list[dict[str, Any]], int]:
    """Validate display-only per-judge summaries; never reconstruct merged objections."""
    entries = []
    seen = set()
    if not isinstance(value, list):
        return entries, 1  # a supplied but unreadable summary container
    for entry in value:
        if not isinstance(entry, dict):
            continue
        name = entry.get("judge")
        items = _recorded_number(entry.get("items"))
        objections = _recorded_number(entry.get("objections"))
        cost = entry.get("usd")
        if (not isinstance(name, str) or not name.strip() or items is None or objections is None
                or items > 2**53 - 1 or objections > 2**53 - 1 or type(cost) not in (int, float)):
            continue
        try:
            if cost < 0 or not math.isfinite(cost):
                continue
        except OverflowError:
            continue
        name = name.strip()
        if name in seen:
            continue
        seen.add(name)
        entries.append({"judge": name, "items": items, "objections": objections, "usd": cost})
    return entries, len(value) - len(entries)


def _heldout_round(row: dict[str, Any], line: int, brief: str) -> dict[str, Any]:
    report = row.get("report")
    function = report.get("function") if isinstance(report, dict) else None
    function = function if isinstance(function, dict) else {}
    program = function.get("program")
    program_present = "program" in function
    program_unreadable = program_present and not isinstance(program, dict)
    scenarios = [_scenario(name, raw) for name, raw in program.items()] if isinstance(program, dict) else []
    grouped = row.get("grouped")
    failures = [_failure(g, brief) for g in grouped] if isinstance(grouped, list) and all(
        isinstance(g, str) for g in grouped) else None
    for failure in failures or []:
        m = re.match(r"program, (.+?): did not run:", failure["message"])
        if m and not any(s["name"] == m[1] for s in scenarios):
            scenarios.append({"name": m[1], "verdict": None, "metrics": None,
                              "recorded": failure["message"], "not_run": True})
    judge = row.get("judge")
    review = None
    if isinstance(judge, dict):
        objections = judge.get("objections")
        review = {"items": _recorded_number(judge.get("items")),
                  "objections": [{"message": objection,
                                  "judge": m[1] if (m := re.match(r"^\[([^\]]+)\] ", objection)) else None}
                                 for objection in objections] if isinstance(objections, list)
                                 and all(isinstance(o, str) for o in objections) else None}
        if "judges" in judge:
            review["judges"] = judge["judges"]  # sanitized before the round-wide JSON check
            review["judges_unreadable"] = judge["judges_unreadable"]
            counts = Counter(o["judge"] for o in review["objections"] or [])
            review["judges_disagree"] = [
                entry["judge"] for entry in review["judges"]
                if review["objections"] is None or entry["objections"] != counts[entry["judge"]]]
    return {"line": line, "round": row["round"], "at": row.get("at") if isinstance(row.get("at"), str) else None,
            "ok": row.get("ok") if type(row.get("ok")) is bool else None,
            "failure_count": _recorded_number(row.get("failures")), "failures": failures,
            "suite": row.get("suite") if isinstance(row.get("suite"), str) else None,
            "recheck": row.get("recheck") is True,
            "scenarios": scenarios, "_program_present": program_present, "program_unreadable": program_unreadable,
            "measurements": {k: v for k, v in function.items() if k != "program"},
            "judge": review, "designer_statement": _clean(row["designer_said"])
            if isinstance(row.get("designer_said"), str) else None}


def _heldout_run(path: Path, root: Path, brief: str) -> dict[str, Any]:
    rows, malformed = [], 0
    with path.open("rb") as stream:
        for line_number, line in enumerate(stream, 1):
            if not line.strip():
                continue
            try:
                if len(line) > 1_000_000:
                    raise ValueError("oversized record")
                row = json.loads(line)
                if not isinstance(row, dict) or _recorded_number(row.get("round")) is None:
                    raise ValueError("not a round record")
                judge = row.get("judge")
                if isinstance(judge, dict) and "judges" in judge:
                    # Invalid optional summaries must not erase the authoritative
                    # merged objections or the rest of the recorded round.
                    judge["judges"], judge["judges_unreadable"] = _recorded_judges(judge["judges"])
                json.dumps(row, allow_nan=False)  # reject non-finite or unserializable records
                rows.append(_heldout_round(row, line_number, brief))
            except (ValueError, UnicodeError, TypeError, OverflowError, RecursionError):
                malformed += 1
    # A scenario observed in another round is not a verdict for this round.
    names = list(dict.fromkeys(sc["name"] for row in rows for sc in row["scenarios"]))
    for row in rows:
        recorded = {s["name"]: s for s in row["scenarios"]}
        # This recorded controller validation error stops the held-out function
        # before simulation. Only label absent scenarios as not run with that
        # positive evidence; other missing entries remain simply unrecorded.
        program_present = row.pop("_program_present")
        stopped_before_sim = row["ok"] is False and not program_present and not recorded and any(
            f["message"].startswith(("controller.catalog_id / controller.fqbn:", "controller: catalog_id from ["))
            for f in row["failures"] or [])
        missing = {"verdict": None, "metrics": None, "recorded": None}
        if stopped_before_sim:
            missing["not_run"] = True
        elif row["program_unreadable"]:
            missing["unreadable"] = True
        row["scenarios"] = [recorded.get(name, {"name": name, **missing}) for name in names]
    return {"source": path.relative_to(root).as_posix(), "archive": path.parent.parent.name,
            "log": path.name, "malformed_lines": malformed, "rounds": rows}


def heldout_delivery(slug: str, root: Path | None = None) -> dict[str, Any]:
    """Read only named archived log files for a slug present under BOTH roots."""
    if not _SLUG.fullmatch(slug):
        raise KeyError(slug)
    root = (root or repo_root()).resolve()
    found = _heldout_dirs(root)
    if slug not in found:
        raise KeyError(slug)
    job_dir, archives = found[slug]
    title, intro, brief = _heldout_brief(job_dir)
    runs = []
    unreadable_logs = unreadable_archives = oversized_logs = 0
    for archive in archives:
        try:
            paths = sorted(archive.iterdir())
        except OSError:
            unreadable_archives += 1
            continue
        for path in paths:
            try:
                if not _LOG.fullmatch(path.name) or path.is_symlink() or not path.is_file():
                    continue
                if path.stat().st_size > _MAX_HELDOUT_LOG_BYTES:
                    oversized_logs += 1
                    continue
                runs.append(_heldout_run(path, root, brief))
            except OSError:
                unreadable_logs += 1
    return {"name": slug, "title": title, "intro": intro, "brief_source": (job_dir / "brief.md").relative_to(root).as_posix(),
            "runs": runs, "unreadable_logs": unreadable_logs, "unreadable_archives": unreadable_archives,
            "oversized_logs": oversized_logs}
