"""REST surface for the engineering toolbelt: the same tools and envelope as the MCP server.

``POST /v1/toolbelt/{tool}`` runs a tool and answers when it is done. ``POST /v1/toolbelt/jobs/{tool}`` starts it in
the background instead and returns a job id; ``GET /v1/toolbelt/jobs/{id}`` then gives its progress events so far
and, once it is done, its envelope. Jobs live in this process's memory only (the last ``MAX_JOBS``).
"""
from __future__ import annotations

import threading
import time
import uuid
from collections import OrderedDict
from pathlib import Path
from typing import Any

from fastapi import APIRouter, HTTPException

from . import engineering_toolbelt, sdk_tools

MAX_JOBS = 50
MAX_EVENTS = 500


class ToolJobs:
    """Background tool runs with their progress events, newest last."""

    def __init__(self, max_jobs: int = MAX_JOBS) -> None:
        self._jobs: OrderedDict[str, dict[str, Any]] = OrderedDict()
        self._lock = threading.Lock()
        self._max = max_jobs

    def start(self, tool: str, arguments: dict[str, Any], folder: Path | None = None) -> dict[str, Any]:
        job_id = uuid.uuid4().hex[:12]
        job = {"id": job_id, "tool": tool, "state": "running", "started": time.time(), "finished": None,
               "events": [], "envelope": None, "error": None}
        with self._lock:
            self._jobs[job_id] = job
            while len(self._jobs) > self._max:
                oldest = next(iter(self._jobs))
                if self._jobs[oldest]["state"] == "running":
                    break
                self._jobs.pop(oldest)

        def progress(event: dict[str, Any]) -> None:
            with self._lock:
                job["events"].append({"t": round(time.time() - job["started"], 1), **event})
                del job["events"][:-MAX_EVENTS]

        def run() -> None:
            try:
                envelope = engineering_toolbelt.call(tool, arguments, progress=progress, **({"folder": folder} if folder else {}))
                with self._lock:
                    job.update(state="done", envelope=envelope, finished=time.time())
            except Exception as exc:  # noqa: BLE001 - a bad project id and the like; reported on the job
                with self._lock:
                    job.update(state="error", error=f"{type(exc).__name__}: {exc}", finished=time.time())

        threading.Thread(target=run, name=f"hs-tool-{tool}-{job_id}", daemon=True).start()
        return self.get(job_id)

    def get(self, job_id: str) -> dict[str, Any]:
        with self._lock:
            job = self._jobs.get(job_id)
            if job is None:
                raise KeyError(job_id)
            end = job["finished"] or time.time()
            return {**job, "events": list(job["events"]), "seconds": round(end - job["started"], 1)}


def _known(tool: str) -> None:
    if tool in engineering_toolbelt.TOOLS:
        return
    if tool in sdk_tools.WITHDRAWN:
        raise HTTPException(status_code=410, detail=sdk_tools.sent_on(tool)["error"])
    raise HTTPException(status_code=404, detail=f"unknown tool {tool}")


def _build_folder(build_id: str) -> Path:
    from .builds_api import _job

    return _job(build_id)


def create_engineering_toolbelt_router(jobs: ToolJobs | None = None) -> APIRouter:
    router = APIRouter(prefix="/v1/toolbelt", tags=["engineering-toolbelt"])
    jobs = jobs or ToolJobs()

    @router.get("/tools")
    def list_tools() -> list[dict[str, Any]]:
        return [{"name": t.name, "description": t.description, "input_schema": t.schema} for t in engineering_toolbelt.tool_specs()]

    @router.post("/jobs/{tool}")
    def start_job(tool: str, arguments: dict[str, Any] | None = None, build: str | None = None) -> dict[str, Any]:
        """``build``: the design the tool is opened on. Its files are given as the build lists them."""
        _known(tool)
        return jobs.start(tool, arguments or {}, _build_folder(build) if build else None)

    @router.get("/jobs/{job_id}")
    def get_job(job_id: str) -> dict[str, Any]:
        try:
            return jobs.get(job_id)
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=f"no job {job_id} (jobs are kept in memory until the engine restarts)") from exc

    @router.post("/{tool}")
    def call_tool(tool: str, arguments: dict[str, Any] | None = None) -> dict[str, Any]:
        _known(tool)
        try:
            return engineering_toolbelt.call(tool, arguments or {})
        except (FileNotFoundError, ValueError) as exc:  # bad project id
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    return router
