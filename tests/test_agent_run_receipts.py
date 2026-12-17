import json
import os
import subprocess
import sys
import time

import pytest

from hardware_splicer.agent_run_receipts import AgentRunReceipts, RunConflict, fcntl

pytestmark = pytest.mark.skipif(fcntl is None, reason="POSIX agent leases required")


def record(job, run_id="0123456789ab"):
    return {"id": run_id, "job_dir": str(job), "state": "running",
            "model": "fixture", "started_at": time.time(), "turns": [],
            "result": None, "buildability_gate": None, "error": None}


def test_two_stores_see_live_receipt_and_completed_result(tmp_path):
    job = tmp_path / "job"
    job.mkdir()
    writer = AgentRunReceipts(tmp_path / "receipts")
    reader = AgentRunReceipts(writer.root)
    state = record(job)
    lease = writer.begin(state)
    try:
        assert reader.get(state["id"])["state"] == "running"
        state["turns"].append({"turn": 1, "kind": "submission", "ok": False})
        writer.save(state)
        assert reader.get(state["id"])["turns"] == state["turns"]
        with pytest.raises(RunConflict):
            reader.begin(record(job, "abcdef012345"))
        state.update(state="done", result={"ok": False}, finished_at=time.time())
        writer.save(state)
    finally:
        os.close(lease)
    assert reader.list()[0]["result"] == {"ok": False}
    assert reader.get(state["id"])["state"] == "done"
    with pytest.raises(RunConflict):
        reader.begin(record(job, "abcdef012345"))


def test_process_exit_preserves_progress_without_claiming_completion(tmp_path):
    job = tmp_path / "job"
    job.mkdir()
    root = tmp_path / "receipts"
    state = record(job)
    child = """
import json, os, sys
from pathlib import Path
from hardware_splicer.agent_run_receipts import AgentRunReceipts
store = AgentRunReceipts(Path(sys.argv[1]))
state = json.loads(sys.argv[2])
lease = store.begin(state)
state["turns"].append({"turn": 1, "kind": "submission", "ok": True})
store.save(state)
os._exit(0)
"""
    subprocess.run([sys.executable, "-c", child, str(root), json.dumps(state)],
                   check=True, timeout=15)
    reader = AgentRunReceipts(root)
    recovered = reader.get(state["id"])
    assert recovered["state"] == "interrupted"
    assert recovered["turns"][0]["ok"] is True
    assert recovered["result"] is None and recovered["buildability_gate"] is None
    assert recovered["finished_at"] <= recovered["updated_at"]
    assert reader.get(state["id"]) == recovered
    with pytest.raises(RunConflict):
        reader.begin(record(job, "abcdef012345"))
    with pytest.raises(FileNotFoundError):
        reader.get("../outside")


def test_corrupt_receipt_is_not_silently_upgraded(tmp_path):
    from hardware_splicer.agent_run_receipts import RunUnavailable
    (tmp_path / "0123456789ab.json").write_text('{"state":"done"}')
    with pytest.raises(RunUnavailable):
        AgentRunReceipts(tmp_path).get("0123456789ab")
