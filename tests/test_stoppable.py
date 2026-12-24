"""Stop means now, also for a call that stands in line."""
from __future__ import annotations

import subprocess
import sys
import time

import pytest

from hardware_splicer import build_flow, stoppable

SLEEP = [sys.executable, "-c", "import sys, time; sys.stdin.read(); time.sleep(30)"]


@pytest.fixture(autouse=True)
def clean(monkeypatch):
    monkeypatch.setattr(stoppable, "LOOK_S", 0.1)
    token = stoppable.STOP.set(None)
    yield
    stoppable.STOP.reset(token)


def test_a_waiting_call_ends_when_it_is_stopped():
    began = time.time()
    stoppable.STOP.set(lambda: time.time() - began > 0.3)
    with pytest.raises(RuntimeError, match="stopped"):
        stoppable.run(SLEEP, input="x", timeout=20)
    assert time.time() - began < 5


def test_a_call_nobody_stops_answers_as_before():
    stoppable.STOP.set(lambda: False)
    got = stoppable.run([sys.executable, "-c", "import sys, time; time.sleep(0.3); print(sys.stdin.read().upper()); sys.exit(3)"], input="hello", timeout=20)
    assert (got.returncode, got.stdout.strip()) == (3, "HELLO")
    with pytest.raises(subprocess.TimeoutExpired):
        stoppable.run(SLEEP, input="x", timeout=0.2)


def test_a_stopped_call_is_not_taken_to_the_next_account(tmp_path, monkeypatch):
    monkeypatch.setenv("HARDWARE_SPLICER_STATE_DIR", str(tmp_path))
    asked = []
    got = build_flow.first_answer(lambda text, model, account: asked.append(account) or {"ran": False, "why": f"no model answered (RuntimeError: {stoppable.STOPPED})"}, "x", (("helium", "a"), ("helium", "b")))
    relay = build_flow.Relay(["web-neon:a", "web-neon:b"], lambda lane: lambda ws, p: {"ok": False, "error": stoppable.STOPPED}, lambda lane: None)
    assert len(asked) == 1 and not got["ran"] and relay(tmp_path, "x")["error"] == stoppable.STOPPED and len(relay.left) == 2
