#!/usr/bin/env python3
"""Live HTTP smoke for Splice Agent v1 — health, UI, async splice-build job.

Spawns local uvicorn unless VERIFY_LIVE_BASE_URL is set.
"""

from __future__ import annotations

import json
import os
import signal
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
INTAKE_PATH = ROOT / "examples" / "intakes" / "splice_robot_drive_brief.json"
POLL_SEC = 2.0
JOB_TIMEOUT_SEC = 180.0


def _fetch(method: str, url: str, payload: dict | None = None) -> tuple[int, str]:
    data = None
    headers = {"Accept": "*/*"}
    if payload is not None:
        data = json.dumps(payload).encode("utf-8")
        headers["Content-Type"] = "application/json"
    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    with urllib.request.urlopen(req, timeout=120) as resp:
        return resp.status, resp.read().decode("utf-8")


def _fetch_json(method: str, url: str, payload: dict | None = None) -> tuple[int, dict]:
    status, text = _fetch(method, url, payload)
    return status, json.loads(text) if text else {}


def _wait_health(base: str, timeout: float = 45.0) -> None:
    deadline = time.time() + timeout
    last_error: Exception | None = None
    while time.time() < deadline:
        try:
            status, body = _fetch_json("GET", f"{base}/health")
            if status == 200 and body.get("ok"):
                return
        except (urllib.error.URLError, TimeoutError, json.JSONDecodeError) as exc:
            last_error = exc
        time.sleep(0.5)
    raise RuntimeError(f"health check failed for {base}/health: {last_error}")


def _run_smoke(base: str) -> None:
    print(f"==> live smoke: {base}")

    status, health = _fetch_json("GET", f"{base}/health")
    if status != 200 or not health.get("ok"):
        raise RuntimeError(f"health failed: {status} {health}")
    print(f"    health ok version={health.get('version')}")

    status, examples = _fetch_json("GET", f"{base}/v1/examples/splice-intakes")
    if status != 200 or not examples.get("ok") or not examples.get("examples"):
        raise RuntimeError(f"examples failed: {status} {examples}")
    print(f"    examples ok count={len(examples['examples'])}")

    status, catalog = _fetch_json("GET", f"{base}/v1/integrations/catalog")
    if status != 200 or not catalog.get("ok") or not catalog.get("integrations"):
        raise RuntimeError(f"integrations catalog failed: {status} {catalog}")
    print(f"    integrations catalog ok wired={catalog.get('wired_count')}")

    status, fixtures = _fetch_json("GET", f"{base}/v1/examples/netlist-fixtures")
    if status != 200 or not fixtures.get("ok") or not fixtures.get("fixtures"):
        raise RuntimeError(f"netlist fixtures failed: {status} {fixtures}")
    print(f"    netlist fixtures ok count={len(fixtures['fixtures'])}")

    status, html = _fetch("GET", f"{base}/")
    if status != 200 or "<title>Hardware Splicer</title>" not in html:
        raise RuntimeError(f"UI root failed: status={status}")
    print("    UI root ok")

    status, modules = _fetch_json("GET", f"{base}/v1/modules/catalog")
    if status != 200 or not modules.get("ok") or int(modules.get("count") or 0) < 50:
        raise RuntimeError(f"modules catalog failed: {status} {modules}")
    print(f"    modules catalog ok count={modules.get('count')}")

    sys.path.insert(0, str(ROOT / "src"))
    from hardware_splicer.project_intake import _donor_context_from_intake, load_project_intake

    salvage_intake = load_project_intake(INTAKE_PATH)
    status, salvage_agent = _fetch_json(
        "POST",
        f"{base}/v1/compose/agent-loop",
        {
            "goal": salvage_intake["goal"],
            "parts": salvage_intake["available_parts"],
            "constraints": salvage_intake.get("constraints") or {},
            "donor_context": _donor_context_from_intake(salvage_intake),
            "salvage_mode": True,
            "export_gerber": False,
            "allow_llm_first": False,
            "max_manual_retries": 1,
            "finalize_package": True,
            "project_name": "live_smoke_salvage_agent_loop",
        },
    )
    if status != 200:
        raise RuntimeError(f"salvage agent-loop failed: {status} {salvage_agent}")
    salvage_loop = salvage_agent.get("agent_loop") or {}
    if salvage_agent.get("mode") != "salvage_catalog":
        raise RuntimeError(f"salvage agent-loop wrong mode: {salvage_agent.get('mode')}")
    if not salvage_loop.get("resolved") or salvage_loop.get("final_kicad_drc_errors") != 0:
        raise RuntimeError(f"salvage agent-loop not resolved: {salvage_loop}")
    if not salvage_agent.get("project_package") or not salvage_agent.get("salvage_package"):
        raise RuntimeError("salvage agent-loop package missing")
    print(
        f"    salvage agent-loop ok build_id={salvage_agent.get('build_id')} "
        f"drc_errors={salvage_loop.get('final_kicad_drc_errors')}"
    )

    agent_request_id = f"live-agent-{int(time.time())}"
    status, agent_job = _fetch_json(
        "POST",
        f"{base}/v1/jobs/compose-agent-loop",
        {
            "phrase": "live smoke async agent loop",
            # A supply is part of the request: a controller with nothing feeding it is refused,
            # correctly, by the electrical checks and by KiCad ERC.
            "canvas_nodes": [
                {"id": "m0", "moduleId": "usb-power-5v"},
                {"id": "m1", "moduleId": "esp32-devkit"},
                {"id": "m2", "moduleId": "dht22"},
            ],
            "export_gerber": False,
            "allow_llm_first": False,
            "max_manual_retries": 1,
            "finalize_package": True,
            "project_name": "live_smoke_agent_loop",
            "request_id": agent_request_id,
        },
    )
    if status not in {200, 202}:
        raise RuntimeError(f"agent-loop job submit failed: {status} {agent_job}")
    agent_job_id = agent_job.get("job_id") or agent_request_id
    agent_deadline = time.time() + JOB_TIMEOUT_SEC
    agent_terminal = None
    while time.time() < agent_deadline:
        status, polled = _fetch_json("GET", f"{base}/v1/jobs/{agent_job_id}")
        if status != 200:
            raise RuntimeError(f"agent-loop job poll failed: {status} {polled}")
        if polled.get("status") in {"succeeded", "failed", "cancelled"}:
            agent_terminal = polled
            break
        time.sleep(POLL_SEC)
    if agent_terminal is None or agent_terminal.get("status") != "succeeded":
        raise RuntimeError(f"agent-loop job failed: {agent_terminal}")
    status, agent_result = _fetch_json("GET", f"{base}/v1/jobs/{agent_job_id}/result")
    if status != 200 or not agent_result.get("ok"):
        raise RuntimeError(f"agent-loop result missing: {status} {agent_result}")
    agent_body = agent_result.get("result") or {}
    if not (agent_body.get("agent_loop") or {}).get("resolved"):
        raise RuntimeError(f"agent-loop not resolved: {agent_body.get('agent_loop')}")
    if not agent_body.get("project_package"):
        raise RuntimeError("agent-loop project_package missing")
    print(
        f"    compose-agent-loop job ok drc_errors="
        f"{(agent_body.get('agent_loop') or {}).get('final_kicad_drc_errors')}"
    )

    intake = json.loads(INTAKE_PATH.read_text(encoding="utf-8"))
    request_id = f"live-smoke-{int(time.time())}"
    status, submitted = _fetch_json(
        "POST",
        f"{base}/v1/jobs/splice-build",
        {"intake": intake, "export_gerber": False, "request_id": request_id},
    )
    if status not in {200, 202}:
        raise RuntimeError(f"job submit failed: {status} {submitted}")
    job_id = submitted.get("job_id") or request_id
    print(f"    job submitted id={job_id} status={submitted.get('status')}")

    deadline = time.time() + JOB_TIMEOUT_SEC
    terminal = None
    while time.time() < deadline:
        status, job = _fetch_json("GET", f"{base}/v1/jobs/{job_id}")
        if status != 200:
            raise RuntimeError(f"job poll failed: {status} {job}")
        job_status = job.get("status")
        if job_status in {"succeeded", "failed", "cancelled"}:
            terminal = job
            break
        time.sleep(POLL_SEC)

    if terminal is None:
        raise RuntimeError(f"job timed out after {JOB_TIMEOUT_SEC}s")

    if terminal.get("status") != "succeeded":
        raise RuntimeError(f"job failed: {terminal}")

    status, result_payload = _fetch_json("GET", f"{base}/v1/jobs/{job_id}/result")
    if status != 200 or not result_payload.get("ok") or not result_payload.get("result"):
        raise RuntimeError(f"job result missing: {status} {result_payload}")

    result = result_payload["result"]
    package = result.get("project_package") or {}
    gates = package.get("gates") or {}
    if not package.get("info"):
        raise RuntimeError("project_package.info missing")
    print(
        f"    job succeeded package={package.get('info', {}).get('project_name')} "
        f"gates_open={gates.get('open_gate_count')}"
    )
    print("verify_product_live_smoke: passed")


def _stop_server(proc: subprocess.Popen | None) -> None:
    if proc and proc.poll() is None:
        proc.terminate()
        try:
            proc.wait(timeout=10)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait(timeout=5)


def main() -> int:
    base = os.environ.get("VERIFY_LIVE_BASE_URL", "").rstrip("/")
    proc: subprocess.Popen | None = None
    stderr_log = None
    if not base:
        port = int(os.environ.get("VERIFY_LIVE_PORT", "8798"))
        base = f"http://127.0.0.1:{port}"
        env = os.environ.copy()
        env["PYTHONPATH"] = str(ROOT / "src")
        env["HARDWARE_SPLICER_SERVE_UI"] = "1"
        env["HARDWARE_SPLICER_AUTOROUTE"] = "0"
        env["HARDWARE_SPLICER_DRC_FIX_LOOP"] = "1"
        env["HARDWARE_SPLICER_SKIP_VISION_LIVE"] = "1"
        env["HARDWARE_SPLICER_OFFLINE_SALVAGE"] = "1"
        env["HARDWARE_SPLICER_OFFLINE_COMPOSE"] = "1"
        venv_python = ROOT / ".venv" / "bin" / "python"
        python = str(venv_python if venv_python.is_file() else sys.executable)
        # Write server stderr to a temp file rather than an unread PIPE so uvicorn
        # cannot block on a full pipe buffer or deadlock stderr.read() on error.
        stderr_log = tempfile.TemporaryFile(mode="w+b")
        proc = subprocess.Popen(
            [
                python,
                "-m",
                "uvicorn",
                "hardware_splicer.product_api:app",
                "--host",
                "127.0.0.1",
                "--port",
                str(port),
            ],
            cwd=ROOT,
            env=env,
            stdout=subprocess.DEVNULL,
            stderr=stderr_log,
        )

        def _terminate(*_args: object) -> None:
            if proc and proc.poll() is None:
                proc.send_signal(signal.SIGTERM)

        signal.signal(signal.SIGTERM, _terminate)
        signal.signal(signal.SIGINT, _terminate)

    try:
        _wait_health(base)
        _run_smoke(base)
        return 0
    except Exception as exc:
        _stop_server(proc)
        if stderr_log is not None:
            stderr_log.seek(0)
            err = stderr_log.read().decode("utf-8", errors="replace")
            if err.strip():
                print(err, file=sys.stderr)
        print(f"verify_product_live_smoke: FAILED — {exc}", file=sys.stderr)
        return 1
    finally:
        _stop_server(proc)
        if stderr_log is not None:
            stderr_log.close()


if __name__ == "__main__":
    raise SystemExit(main())
