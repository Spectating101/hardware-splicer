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


def test_failed_initial_save_releases_claim_and_lease(tmp_path, monkeypatch):
    job = tmp_path / "job"
    job.mkdir()
    store = AgentRunReceipts(tmp_path / "receipts")
    state = record(job)
    marker = job / ".hs-agent-run.claim"
    lock = store.root / (state["id"] + ".lock")

    def fail_save(*args, **kwargs):
        assert marker.is_file()
        assert lock.is_file()
        raise OSError("injected receipt write failure")

    with monkeypatch.context() as patch:
        patch.setattr(store, "save", fail_save)
        with pytest.raises(OSError, match="injected receipt write failure"):
            store.begin(state)

    assert not marker.exists()
    assert not lock.exists()
    assert not (store.root / (state["id"] + ".json")).exists()
    lease = store.begin(record(job))
    try:
        assert store.get(state["id"])["state"] == "running"
    finally:
        os.close(lease)


def test_run_id_collision_preserves_existing_run_and_releases_new_claim(tmp_path):
    first = tmp_path / "first"
    second = tmp_path / "second"
    first.mkdir()
    second.mkdir()
    store = AgentRunReceipts(tmp_path / "receipts")
    state = record(first)
    lease = store.begin(state)
    try:
        lock = store.root / (state["id"] + ".lock")
        inode = lock.stat().st_ino
        with pytest.raises(FileExistsError):
            store.begin(record(second))
        assert not (second / ".hs-agent-run.claim").exists()
        assert lock.stat().st_ino == inode
        assert store.get(state["id"])["job_dir"] == str(first)
        next_lease = store.begin(record(second, "abcdef012345"))
        os.close(next_lease)
    finally:
        os.close(lease)
