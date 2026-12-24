"""What a design looks like while it is still being made, for the person following it.

The designer works in a folder of its own that is gone when the run ends, so nothing of it could be seen before. After each round
the loop leaves a copy here: ``<job>/draft`` holds the design as it is, the job's own records, and what the last whole run of the
tests said. It is a copy to look at: no test reads it and it is never handed over as the design.
"""
from __future__ import annotations

import json
import shutil
from pathlib import Path
from typing import Any

FOLDER = "draft"


def keep(ws: Path, job: Path, verdict: dict[str, Any] | None, turn: int) -> None:
    """Copy the design as it stands. A person not being able to look on must never stop a run."""
    try:
        draft, new = job / FOLDER, job / ".draft_next"
        shutil.rmtree(new, ignore_errors=True)
        new.mkdir(parents=True)
        for record in job.glob("*.json"):  # what the parts list and the measurements are read against
            if record.is_file() and not record.is_symlink():
                shutil.copy2(record, new / record.name)
        if (ws / "design").is_dir() and not any(p.is_symlink() for p in (ws / "design").rglob("*")):
            shutil.copytree(ws / "design", new / "design")
        said = {"turn": turn, "verdict": verdict}
        before = _read(draft / "suite.json")
        if before and before.get("verdict") == verdict:
            said["turn"] = before["turn"]  # the tests have not run again since
        (new / "suite.json").write_text(json.dumps(said, ensure_ascii=False, default=str), encoding="utf-8")
        if (draft / ".view").is_dir():
            (draft / ".view").rename(new / ".view")  # models already converted, found by their content
        shutil.rmtree(draft, ignore_errors=True)
        new.rename(draft)
    except (OSError, ValueError, TypeError):
        pass


def drop(job: Path) -> None:
    """The run ended by itself: the design it handed over is the one to look at."""
    shutil.rmtree(job / FOLDER, ignore_errors=True)


def _read(path: Path) -> dict[str, Any] | None:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) else None


def with_last_tests(state: dict[str, Any]) -> dict[str, Any]:
    """A build that was stopped has no verdict of its own; what its last test run said is still true of its draft."""
    if state.get("result") or state.get("state") == "running":
        return state
    job = Path(state["job_dir"])
    if had := _read(job / "passed/record.json"):  # the version that passed was put back: what the draft beside it failed or passed is not said of this one
        from .second_reading import mark

        if had.get("verdict") and mark(job / "passed") == mark(job):
            return {**state, "result": {"ok": False, "result": had["verdict"]}}
    said = _read(job / FOLDER / "suite.json")
    return {**state, "result": {"ok": False, "result": said["verdict"]}} if said and said.get("verdict") else state


def progress(state: dict[str, Any]) -> dict[str, Any]:
    """The round, what was looked up, the last test run and the draft itself, each None until it exists. Nothing here is a forecast."""
    from . import builds

    job = Path(state["job_dir"])
    draft = job / FOLDER
    said = _read(draft / "suite.json") or {}
    out: dict[str, Any] = {"round": sum(1 for t in state.get("turns") or [] if t.get("kind") in ("tools", "submission", "designer_failed")),
                           "stopping": state.get("state") == "running" and (job / ".stop").exists(),
                           "research": _read(job / "design_research.json"), "tested_in_round": said.get("turn") if said.get("verdict") else None,
                           "draft": None, "look": None}
    if not (draft / "design").is_dir():
        return out
    try:
        made = builds.deliverables({**state, "job_dir": str(draft), "result": {"ok": False, "result": said.get("verdict") or {}}})
    except Exception:  # noqa: BLE001 - a half-written design is no fault of the person looking
        return out
    out["draft"] = {k: made[k] for k in ("parts", "rules", "tested", "not_tested", "failures", "wiring", "measure_first")} | {"files": len(made["files"])}
    if made["best_model"]:
        seen = (draft / made["best_model"]).stat()
        out["look"] = {"path": made["best_model"], "version": f"{seen.st_mtime_ns:x}-{seen.st_size:x}"}
    return out
