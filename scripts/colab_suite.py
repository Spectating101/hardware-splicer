#!/usr/bin/env python3
"""Run a job's acceptance suite on a Colab CPU machine instead of this one.

The suite compiles the design's firmware and simulates it many times, which loads every core here for minutes. This
sends the same suite, with the same HS source, to one Colab session and prints its verdict.

    python scripts/colab_suite.py start            # one session, HS source and tools installed on it
    export HARDWARE_SPLICER_SUITE_COMMAND="python scripts/colab_suite.py run"
    ...                                            # machine_agent_loop now runs every suite there
    python scripts/colab_suite.py stop             # release the machine (it costs compute units while it is up)

`run JOB DESIGN` prints exactly what `python JOB/acceptance.py DESIGN` prints and exits with its code. Before each run
the session's copy of `src/` is compared with this checkout by hash and replaced when it differs, so the verdict always
comes from the code in this checkout. Needs the `colab` CLI signed in (`colab usage`).
"""
from __future__ import annotations

import fcntl
import hashlib
import io
import json
import os
import shutil
import subprocess
import sys
import tarfile
import tempfile
import time
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
SESSION = os.environ.get("HARDWARE_SPLICER_COLAB_SESSION", "hs-sim")
COLAB = os.environ.get("HARDWARE_SPLICER_COLAB_CLI") or shutil.which("colab") or str(Path.home() / ".local/bin/colab")
ARDUINO_CLI = "1.6.0"      # the versions this machine's suite uses
AVR_CORE = "1.8.8"
MARK = "=====HS-SUITE-RESULT====="
TRIES = 6
RETRY_AFTER_S = 10
SUITE_LIMIT_S = 3600
LOCK = Path(tempfile.gettempdir()) / f"hs-colab-{SESSION}.lock"

BOOTSTRAP = r'''
import json, os, subprocess, tarfile, urllib.request
os.makedirs("/content/hs", exist_ok=True); os.makedirs("/content/tools", exist_ok=True); os.makedirs("/content/jobs", exist_ok=True)
def sh(c): return subprocess.run(c, shell=True, capture_output=True, text=True)
r = sh("apt-get install -y -qq ngspice libelf1 libglu1-mesa libgl1 libxrender1 libxcursor1 libxft2 libxinerama1 libxi6 >/dev/null 2>&1; which ngspice")
cad = "/content/tools/cad-venv/bin/python"
probe = cad + " -c 'import cadquery, gmsh, pybullet, trimesh, numpy, scipy, manifold3d; print(cadquery.__version__)'"
cad_log = ""
if sh(probe).returncode != 0:
    cad_log = sh("pip install -q uv && uv venv --clear --python 3.12 /content/tools/cad-venv && uv pip install --python "
                 + cad + " %(cad)s 2>&1 | tail -5").stdout
cli = "/content/tools/arduino-cli"
if not os.path.exists(cli):
    urllib.request.urlretrieve("https://downloads.arduino.cc/arduino-cli/arduino-cli_%(cli)s_Linux_64bit.tar.gz", "/content/tools/cli.tgz")
    tarfile.open("/content/tools/cli.tgz").extract("arduino-cli", "/content/tools")
core = sh(cli + " core install arduino:avr@%(core)s 2>&1 | tail -1")
os.chmod("/content/tools/step_harness", 0o755)
found = sh(probe)
print(json.dumps({"cadquery": found.stdout.strip(), "cad_problem": "" if found.returncode == 0 else (cad_log + found.stderr)[-600:],
                  "cores": os.cpu_count(), "ngspice": r.stdout.strip(), "core": core.stdout.strip()[-80:],
                  "arduino_cli": sh(cli + " version").stdout.strip()[:60],
                  "harness": sh("/content/tools/step_harness 2>&1 | head -2").stdout.strip()[:120]}))
'''

# The suite runs on the session by itself and leaves its result in files there. Connections to Colab drop, and a suite
# held open in one long call lost its result with the connection and left the caller waiting for up to an hour.
REMOTE_START = r'''
import os, shutil, subprocess, sys, tarfile, time
job = "/content/jobs/%(name)s"
if not os.path.exists(job + "/started"):          # a second start, after a lost reply, changes nothing
    for old in os.scandir("/content/jobs"):
        if time.time() - old.stat().st_mtime > 7200:
            shutil.rmtree(old.path) if old.is_dir() else os.remove(old.path)
    shutil.rmtree(job, ignore_errors=True); os.makedirs(job)
    tarfile.open(job + ".tgz").extractall(job)
    env = dict(os.environ, PYTHONPATH="/content/hs/src", HARDWARE_SPLICER_ARDUINO_CLI="/content/tools/arduino-cli",
               HARDWARE_SPLICER_SIMAVR_HARNESS="/content/tools/step_harness",
               HARDWARE_SPLICER_CAD_PYTHON="/content/tools/cad-venv/bin/python",
               HARDWARE_SPLICER_DIGITAL_PYTHON="/content/tools/cad-venv/bin/python", PYTHONDONTWRITEBYTECODE="1")
    only = %(only)r
    if only: env["HS_ONLY_SCENARIOS"] = only
    open(job + "/started", "w").close()
    subprocess.Popen(["sh", "-c", '"$0" "$1/acceptance.py" "$1/design" > "$1/out" 2> "$1/err"; echo $? > "$1/code.tmp"; '
                      'mv "$1/code.tmp" "$1/code"', sys.executable, job], env=env, cwd="/content/hs", start_new_session=True,
                     stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
print("started")
'''

REMOTE_POLL = r'''
import json, os, time
job = "/content/jobs/%(name)s"
until = time.time() + 40
while time.time() < until and os.path.isdir(job) and not os.path.exists(job + "/code"):
    time.sleep(0.5)
if os.path.exists(job + "/code"):
    print("%(mark)s" + json.dumps({"code": int(open(job + "/code").read()), "stdout": open(job + "/out").read(),
                                   "stderr": open(job + "/err").read()[-3000:]}))
else:
    print("running" if os.path.isdir(job) else "gone")
'''


def colab(*args: str, code: str | None = None, timeout: int = 3600) -> subprocess.CompletedProcess:
    return subprocess.run([COLAB, *args], input=code, capture_output=True, text=True, timeout=timeout)


class ColabFault(SystemExit):
    """A call to Colab failed. It says nothing about the design."""


def execute(code: str, timeout: int = 3600) -> str:
    r = colab("exec", "-s", SESSION, "--timeout", str(timeout), code=code, timeout=timeout + 60)
    if r.returncode != 0:
        raise ColabFault(f"colab exec failed: {(r.stderr or r.stdout).strip()[-600:]}")
    return r.stdout


def again(call, *args):
    """Make one short call to Colab, and make it again when it fails or hangs."""
    for attempt in range(TRIES):
        try:
            return call(*args)
        except (subprocess.TimeoutExpired, ColabFault) as exc:
            if attempt + 1 == TRIES:
                raise ColabFault(f"{exc} ({TRIES} tries)") from exc
            time.sleep(RETRY_AFTER_S)


def source_hash() -> str:
    """One hash over every tracked file of src/ as it is on disk now."""
    files = subprocess.run(["git", "-C", str(REPO), "ls-files", "src"], capture_output=True, text=True, check=True).stdout.split()
    h = hashlib.sha256()
    for name in sorted(files):
        path = REPO / name
        if path.is_file():
            h.update(name.encode() + b"\0" + hashlib.sha256(path.read_bytes()).digest())
    return h.hexdigest()[:16]


def _upload(data: bytes, remote: str) -> None:
    with tempfile.NamedTemporaryFile(suffix=".tgz", delete=False) as fh:
        fh.write(data)
    try:
        r = colab("upload", "-s", SESSION, fh.name, remote, timeout=900)
        if r.returncode != 0:
            raise ColabFault(f"colab upload failed: {(r.stderr or r.stdout).strip()[-400:]}")
    finally:
        os.unlink(fh.name)


def sync_source() -> str:
    """Put this checkout's src/ on the session unless the copy there already has the same hash."""
    want = source_hash()
    have = execute("import os; print(open('/content/hs/HASH').read() if os.path.exists('/content/hs/HASH') else '')", 120).strip()
    if have.endswith(want):
        return want
    files = subprocess.run(["git", "-C", str(REPO), "ls-files", "src"], capture_output=True, text=True, check=True).stdout.split()
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:gz") as tar:
        for name in files:
            if (REPO / name).is_file():
                tar.add(REPO / name, arcname=name)
    _upload(buf.getvalue(), "/content/hs_src.tgz")
    execute("import shutil, tarfile; shutil.rmtree('/content/hs/src', ignore_errors=True); "
            "tarfile.open('/content/hs_src.tgz').extractall('/content/hs'); "
            f"open('/content/hs/HASH', 'w').write('{want}'); print('synced')", 300)
    return want


def start(high_mem: bool = True) -> dict:
    listed = colab("sessions", timeout=120).stdout
    if SESSION not in listed:
        r = colab("new", "-s", SESSION, *(["--high-mem"] if high_mem else []), timeout=600)
        if r.returncode != 0:
            raise SystemExit(f"colab new failed: {(r.stderr or r.stdout).strip()[-600:]}")
    harness = Path(os.environ.get("HARDWARE_SPLICER_SIMAVR_HARNESS") or "")
    if not harness.is_file():
        raise SystemExit("set HARDWARE_SPLICER_SIMAVR_HARNESS (tools.env) so the simulator can be sent")
    execute("import os; os.makedirs('/content/tools', exist_ok=True)", 120)
    colab("upload", "-s", SESSION, str(harness), "/content/tools/step_harness", timeout=600)
    sys.path.insert(0, str(REPO / "src"))
    from hardware_splicer.outside_tools_setup import CAD_PACKAGES
    out = execute(BOOTSTRAP % {"cli": ARDUINO_CLI, "core": AVR_CORE, "cad": " ".join(CAD_PACKAGES)}, 1800)
    info = json.loads(out[out.index("{"):].strip().splitlines()[-1])
    if info["cad_problem"]:                           # without it every design with a CAD assembly fails, however good
        raise SystemExit(f"the CAD tools did not install on the session: {info['cad_problem']}")
    info["source"] = sync_source()
    smoke = execute("import sys; sys.path.insert(0, '/content/hs/src'); "
                    "from hardware_splicer import function_checks, prompt_to_job; print('imports ok')", 300)
    info["imports"] = smoke.strip().splitlines()[-1][:200]
    return info


def run(job: Path, design: Path) -> int:
    name = hashlib.sha256(f"{job}{os.getpid()}".encode()).hexdigest()[:12]
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:gz") as tar:
        for path in sorted(job.iterdir()):
            if path.is_file():
                tar.add(path, arcname=path.name)
        tar.add(design, arcname="design", filter=lambda t: None if "/build" in t.name or t.name.endswith((".elf", ".hex")) else t)
    names = {"name": name, "mark": MARK, "only": os.environ.get("HS_ONLY_SCENARIOS") or ""}
    out = ""
    with LOCK.open("w") as lock:                      # suites from parallel jobs take turns on the machine's cores
        fcntl.flock(lock, fcntl.LOCK_EX)
        try:
            again(sync_source)
            again(_upload, buf.getvalue(), f"/content/jobs/{name}.tgz")
            again(execute, REMOTE_START % names, 120)
            until = time.monotonic() + SUITE_LIMIT_S
            while MARK not in out and "gone" not in out:
                if time.monotonic() > until:
                    raise ColabFault(f"the suite was still running after {SUITE_LIMIT_S} s")
                out = again(execute, REMOTE_POLL % names, 90)
        except ColabFault as exc:
            out = str(exc)
    if MARK not in out:
        sys.stderr.write("the Colab run returned no result: " + out[-800:])
        return 3
    res = json.loads(out[out.index(MARK) + len(MARK):].strip().splitlines()[0])
    sys.stdout.write(res["stdout"])
    sys.stderr.write(res["stderr"])
    return int(res["code"])


def main(argv: list[str]) -> int:
    cmd = argv[0] if argv else ""
    if cmd == "start":
        with LOCK.open("w") as lock:                  # never change the tools under a suite that is running
            fcntl.flock(lock, fcntl.LOCK_EX)
            print(json.dumps(start("--standard" not in argv), indent=1))
        return 0
    if cmd == "run" and len(argv) == 3:
        return run(Path(argv[1]).resolve(), Path(argv[2]).resolve())
    if cmd == "stop":
        r = colab("stop", "-s", SESSION, timeout=300)
        print((r.stdout or r.stderr).strip()[-300:])
        return r.returncode
    if cmd == "status":
        print(colab("sessions", timeout=120).stdout.strip() or "no sessions")
        print(colab("usage", timeout=120).stdout.strip()[-400:])
        return 0
    print(__doc__)
    return 2


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
