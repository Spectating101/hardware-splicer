"""mesh2cad CLI integration and CadQuery point-sampled STEP geometry scoring.

HS never imports mesh2cad or CadQuery; it runs them as separate programs resolved from
``HARDWARE_SPLICER_MESH2CAD`` / ``HARDWARE_SPLICER_CAD_PYTHON`` or their default ``~/.local/share/hardware-splicer/`` paths.
"""
from __future__ import annotations

import json
import os
import subprocess
import time
from pathlib import Path
from typing import Any


class Mesh2CadError(RuntimeError):
    """Raised when mesh2cad or its CadQuery scorer fails."""


class Mesh2CadUnavailable(Mesh2CadError):
    """Raised when the mesh2cad binary or CadQuery python is not installed."""


def mesh2cad_bin() -> Path | None:
    """Resolve the mesh2cad binary from HARDWARE_SPLICER_MESH2CAD or the default tool venv."""
    env = os.environ.get("HARDWARE_SPLICER_MESH2CAD")
    if env is not None:
        if not env.strip():
            return None
        path = Path(env).expanduser()
        return path if path.is_file() else None
    default = (
        Path.home()
        / ".local"
        / "share"
        / "hardware-splicer"
        / "tools"
        / "mesh2cad-venv"
        / "bin"
        / "mesh2cad"
    )
    return default if default.is_file() else None


def cad_python() -> Path | None:
    """Resolve the CadQuery Python interpreter from HARDWARE_SPLICER_CAD_PYTHON or the default cad-venv."""
    env = os.environ.get("HARDWARE_SPLICER_CAD_PYTHON")
    if env is not None:
        if not env.strip():
            return None
        path = Path(env).expanduser()
        return path if path.is_file() else None
    default = Path.home() / ".local" / "share" / "hardware-splicer" / "cad-venv" / "bin" / "python"
    return default if default.is_file() else None


def _last_output_line(run: subprocess.CompletedProcess[str]) -> str:
    combined = (run.stderr or "") + "\n" + (run.stdout or "")
    lines = [line.strip() for line in combined.splitlines() if line.strip()]
    return lines[-1] if lines else ""


def convert(
    stl: Path | str,
    out_step: Path | str,
    *,
    cadquery_script: Path | str | None = None,
    timeout_s: int = 900,
) -> dict[str, Any]:
    """Run ``mesh2cad convert STL -o OUT [--cadquery SCRIPT]``, retrying once without ``--cadquery`` on failure."""
    exe = mesh2cad_bin()
    if exe is None:
        raise Mesh2CadUnavailable("mesh2cad binary not found; set HARDWARE_SPLICER_MESH2CAD or install mesh2cad")

    stl_path = Path(stl).expanduser().resolve()
    step_path = Path(out_step).expanduser().resolve()
    step_path.parent.mkdir(parents=True, exist_ok=True)
    script_path = Path(cadquery_script).expanduser().resolve() if cadquery_script else None
    if script_path is not None:
        script_path.parent.mkdir(parents=True, exist_ok=True)

    base_cmd = [str(exe), "convert", str(stl_path), "-o", str(step_path)]
    script_refused = False
    timed_out = False
    start = time.monotonic()

    def _run(cmd: list[str]) -> tuple[int | None, str]:
        """Run mesh2cad; a timeout is a result (exit None), never an exception that ends a batch."""
        nonlocal timed_out
        try:
            done = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout_s, check=False)
        except subprocess.TimeoutExpired:
            timed_out = True
            return None, f"timed out after {timeout_s} s"
        return done.returncode, _last_output_line(done)

    if script_path is not None:
        exit_code, message = _run([*base_cmd, "--cadquery", str(script_path)])
        if exit_code != 0 and not timed_out:
            script_refused = True
            exit_code, message = _run(base_cmd)
    else:
        exit_code, message = _run(base_cmd)

    seconds = round(time.monotonic() - start, 3)
    written_step = str(step_path) if step_path.is_file() else None
    written_script = str(script_path) if (script_path is not None and not script_refused and script_path.is_file()) else None

    return {
        "tool": "mesh2cad",
        "stl": str(stl_path),
        "step": written_step,
        "script": written_script,
        "exit_code": exit_code,
        "seconds": seconds,
        "message": message,
        "script_refused": script_refused,
        "timed_out": timed_out,
    }


_SCORE_SCRIPT = """
import json
import random
import sys
import cadquery as cq

ref_path, got_path, n_samples = sys.argv[1], sys.argv[2], int(sys.argv[3])
ref = cq.importers.importStep(ref_path)
got = cq.importers.importStep(got_path)

ref_solids = ref.solids().vals()
got_solids = got.solids().vals()

valid_solid = bool(got_solids) and all(s.isValid() for s in got_solids)
ref_vol = sum(s.Volume() for s in ref_solids)
got_vol = sum(s.Volume() for s in got_solids)
volume_error_pct = round(100.0 * abs(got_vol - ref_vol) / ref_vol, 4) if ref_vol > 0 else None

ref_bb = ref.val().BoundingBox()
got_bb = got.val().BoundingBox()
bbox_max_dev_mm = round(
    max(
        abs(got_bb.xmin - ref_bb.xmin),
        abs(got_bb.xmax - ref_bb.xmax),
        abs(got_bb.ymin - ref_bb.ymin),
        abs(got_bb.ymax - ref_bb.ymax),
        abs(got_bb.zmin - ref_bb.zmin),
        abs(got_bb.zmax - ref_bb.zmax),
    ),
    4,
)

xmin, xmax = min(ref_bb.xmin, got_bb.xmin), max(ref_bb.xmax, got_bb.xmax)
ymin, ymax = min(ref_bb.ymin, got_bb.ymin), max(ref_bb.ymax, got_bb.ymax)
zmin, zmax = min(ref_bb.zmin, got_bb.zmin), max(ref_bb.zmax, got_bb.zmax)

rng = random.Random(0)
inter = 0
union = 0
for _ in range(n_samples):
    pt = cq.Vector(rng.uniform(xmin, xmax), rng.uniform(ymin, ymax), rng.uniform(zmin, zmax))
    in_ref = any(s.isInside(pt) for s in ref_solids)
    in_got = any(s.isInside(pt) for s in got_solids)
    if in_ref and in_got:
        inter += 1
    if in_ref or in_got:
        union += 1

iou_sampled = round(inter / union, 4) if union > 0 else 0.0

print(
    json.dumps(
        {
            "valid_solid": valid_solid,
            "solids": len(got_solids),
            "volume_error_pct": volume_error_pct,
            "bbox_max_dev_mm": bbox_max_dev_mm,
            "iou_sampled": iou_sampled,
        }
    )
)
"""


def score(
    ref_step: Path | str,
    got_step: Path | str,
    *,
    python: Path | str | None = None,
    samples: int = 6000,
) -> dict[str, Any]:
    """Score a reconstructed STEP against a reference STEP using point-sampled IoU (isInside) in CadQuery."""
    py = Path(python).expanduser() if python is not None else cad_python()
    if py is None or not py.is_file():
        raise Mesh2CadUnavailable("CadQuery python not found; set HARDWARE_SPLICER_CAD_PYTHON or install cad-venv")

    ref_path = Path(ref_step).expanduser().resolve()
    got_path = Path(got_step).expanduser().resolve()
    run = subprocess.run(
        [str(py), "-c", _SCORE_SCRIPT, str(ref_path), str(got_path), str(int(samples))],
        capture_output=True,
        text=True,
        timeout=300,
        check=False,
    )
    if run.returncode != 0:
        raise Mesh2CadError(f"mesh2cad score failed (exit {run.returncode}): {_last_output_line(run)}")
    try:
        return json.loads(run.stdout)
    except json.JSONDecodeError as exc:
        raise Mesh2CadError(f"mesh2cad score returned invalid JSON: {run.stdout[:200]}") from exc
