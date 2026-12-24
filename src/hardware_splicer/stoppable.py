"""A call that is given up when the person presses Stop.

A question to a model behind a web page can stand in line for twenty minutes. ``STOP`` holds, for the work going on now, the way to ask
whether it has been stopped; ``run`` is ``subprocess.run`` that looks every two seconds and ends the program if so. Where nothing was set
it is ``subprocess.run`` and nothing else.
"""
from __future__ import annotations

import contextvars
import os
import signal
import subprocess
import time
from typing import Any, Callable

STOP: contextvars.ContextVar[Callable[[], bool] | None] = contextvars.ContextVar("hs_stop", default=None)
LOOK_S = 2.0
STOPPED = "stopped by the person"


def run(cmd: list[str], *, input: str | None = None, timeout: float, env: dict[str, str] | None = None) -> subprocess.CompletedProcess:  # noqa: A002 - as subprocess.run has it
    stopped = STOP.get()
    if stopped is None:
        return subprocess.run(cmd, input=input, capture_output=True, text=True, timeout=timeout, env=env)
    end = time.monotonic() + timeout
    with subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, env=env, start_new_session=True) as proc:
        said = {"input": input}  # given once: a later look only goes on listening
        try:
            while True:
                try:
                    out, err = proc.communicate(**said, timeout=LOOK_S)
                    return subprocess.CompletedProcess(cmd, proc.returncode, out, err)
                except subprocess.TimeoutExpired:
                    said = {}
                    if stopped():
                        raise RuntimeError(STOPPED) from None
                    if time.monotonic() > end:
                        raise subprocess.TimeoutExpired(cmd, timeout) from None
        finally:
            if proc.poll() is None:
                try:
                    os.killpg(proc.pid, signal.SIGKILL)
                except (OSError, ProcessLookupError):
                    pass
