"""Durable local agent receipts, not a resumable execution queue.

A trial directory is single-use: a later attempt must fork a fresh brief.
A POSIX lease distinguishes live workers from receipts left by a stopped process.
"""
from __future__ import annotations

import json
import os
import re
import time
from pathlib import Path

from .project_store import _atomic_write_json

try:
    import fcntl
except ImportError:
    fcntl = None

_ID = re.compile(r"[a-f0-9]{12}\Z")
_STATES = {"running", "waiting", "done", "error", "interrupted"}  # waiting: nothing runs and no lease is held; ``resume`` goes on


class RunConflict(Exception):
    pass


class RunUnavailable(Exception):
    pass


class AgentRunReceipts:
    def __init__(self, root: Path):
        self.root = root

    def _path(self, run_id, suffix=".json"):
        if not isinstance(run_id, str) or not _ID.fullmatch(run_id):
            raise FileNotFoundError("Unknown agent run.")
        return self.root / (run_id + suffix)

    def begin(self, state):
        if fcntl is None:
            raise RunUnavailable("Agent execution requires POSIX file locking.")
        self.root.mkdir(parents=True, exist_ok=True, mode=0o700)
        marker = Path(state["job_dir"]) / ".hs-agent-run.claim"
        try:
            claim = os.open(marker, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
        except FileExistsError as exc:
            raise RunConflict("This trial has already been launched; prepare a fresh trial.") from exc
        fd = None
        lock_created = False
        published = False
        try:
            with os.fdopen(claim, "w") as stream:
                stream.write(state["id"] + "\n")
                stream.flush()
                os.fsync(stream.fileno())
            fd = os.open(self._path(state["id"], ".lock"), os.O_RDWR | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
            lock_created = True
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            self.save(state, exclusive=True)
            published = True
            return fd
        except BaseException:
            # Only remove a lease we created. Another run may already own this ID.
            try:
                if lock_created and not published:
                    self._path(state["id"], ".lock").unlink(missing_ok=True)
            finally:
                try:
                    if fd is not None:
                        os.close(fd)
                finally:
                    if not published:
                        marker.unlink(missing_ok=True)
            raise

    def resume(self, run_id):
        """Take a waiting run up again in its own folder: (its state, now running, and the lease). Of two that try, one gets it."""
        if fcntl is None:
            raise RunUnavailable("Agent execution requires POSIX file locking.")
        self._load(run_id)
        fd = os.open(self._path(run_id, ".lock"), os.O_RDWR | os.O_NOFOLLOW)
        try:
            try:
                fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError as exc:
                raise RunConflict("This run is already going.") from exc
            state = self._load(run_id)
            if state["state"] != "waiting":
                raise RunConflict("This run is not waiting.")
            state["state"] = "running"
            self.save(state)
            return state, fd
        except BaseException:
            os.close(fd)
            raise

    def save(self, state, *, exclusive=False):
        state["updated_at"] = time.time()
        _atomic_write_json(self._path(state["id"]), state, exclusive=exclusive)

    def _load(self, run_id):
        path = self._path(run_id)
        if path.is_symlink():
            raise RunUnavailable("Unsafe agent receipt.")
        try:
            value = json.loads(path.read_text(encoding="utf-8"))
        except (ValueError, OSError) as exc:
            if isinstance(exc, FileNotFoundError):
                raise
            raise RunUnavailable("Unreadable agent receipt.") from exc
        if not isinstance(value, dict) or value.get("id") != run_id or value.get("state") not in _STATES:
            raise RunUnavailable("Invalid agent receipt.")
        return value

    def get(self, run_id):
        state = self._load(run_id)
        if state["state"] != "running":
            return state
        if fcntl is None:
            raise RunUnavailable("Cannot inspect an active agent lease on this platform.")
        try:
            fd = os.open(self._path(run_id, ".lock"), os.O_RDWR | os.O_NOFOLLOW)
        except FileNotFoundError as exc:
            raise RunUnavailable("Agent run lease is missing.") from exc
        try:
            try:
                fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                return state
            # The worker might have completed between the initial read and acquiring the lease.
            state = self._load(run_id)
            if state["state"] == "running":
                state["state"] = "interrupted"
                state["finished_at"] = state["updated_at"]
                state["result"] = None
                state["buildability_gate"] = None
                state["error"] = "Worker stopped before recording completion. Retained progress is not a final verdict."
                self.save(state)
            return state
        finally:
            os.close(fd)

    def list(self):
        paths = sorted(self.root.glob("*.json"), key=lambda p: p.stat().st_mtime, reverse=True)
        return [self.get(p.stem) for p in paths[:200] if _ID.fullmatch(p.stem)]
