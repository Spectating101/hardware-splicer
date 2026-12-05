"""Background tool runs: the panel starts a job and reads its progress while a long check runs."""
from __future__ import annotations

import threading
import time

from fastapi import FastAPI
from fastapi.testclient import TestClient

from hardware_splicer import engineering_toolbelt as tb
from hardware_splicer.engineering_toolbelt_api import ToolJobs, create_engineering_toolbelt_router


def _client(jobs: ToolJobs) -> TestClient:
    app = FastAPI()
    app.include_router(create_engineering_toolbelt_router(jobs))
    return TestClient(app)


def _wait(client: TestClient, job_id: str, state: str = "done") -> dict:
    for _ in range(200):
        job = client.get(f"/v1/toolbelt/jobs/{job_id}").json()
        if job["state"] != "running":
            return job
        time.sleep(0.01)
    raise AssertionError("job did not finish")


def test_a_job_reports_progress_while_running_then_its_envelope(monkeypatch):
    gate = threading.Event()

    def slow(args, project):
        tb._progress_sink()({"event": "mesh_start", "index": 1, "of": 2, "mesh_size_mm": 2.5})
        gate.wait(5)
        tb._progress_sink()({"event": "mesh_done", "index": 1, "of": 2, "mesh_size_mm": 2.5, "peak_mpa": 8.2})
        return tb._envelope(True, "peak 8.2 MPa", {"peak": 8.2})

    spec = tb.TOOLS["hs_fem_link_check"]
    monkeypatch.setitem(tb.TOOLS, "hs_fem_link_check", tb.ToolSpec(spec.name, spec.description, spec.schema, slow))
    client = _client(ToolJobs())
    started = client.post("/v1/toolbelt/jobs/hs_fem_link_check", json={"step": "a.step", "axis_mm": [0, 0, 0]}).json()
    assert started["state"] == "running"
    for _ in range(200):
        running = client.get(f"/v1/toolbelt/jobs/{started['id']}").json()
        if running["events"]:
            break
        time.sleep(0.01)
    assert running["state"] == "running" and [e["event"] for e in running["events"]] == ["mesh_start"]
    assert "t" in running["events"][0]
    gate.set()
    done = _wait(client, started["id"])
    assert done["state"] == "done" and done["envelope"]["summary"] == "peak 8.2 MPa"
    assert [e["event"] for e in done["events"]] == ["mesh_start", "mesh_done"]


def test_jobs_refuse_unknown_tools_and_ids():
    client = _client(ToolJobs())
    assert client.post("/v1/toolbelt/jobs/hs_no_such_tool", json={}).status_code == 404
    assert client.get("/v1/toolbelt/jobs/nope").status_code == 404


def test_a_tool_called_without_a_runner_sends_no_progress():
    assert tb._progress_sink() is None
    seen = []
    tb.call("hs_external_tools", {}, progress=seen.append)
    assert tb._progress_sink() is None  # reset after the call
