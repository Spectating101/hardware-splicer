"""DEADBOARD board-repair scenario generator integration.

HS never imports DEADBOARD; it copies ``deadboard_scenario.ts`` into a local clone resolved
from ``HARDWARE_SPLICER_DEADBOARD_SRC`` (default ``~/.local/share/hardware-splicer/tools/deadboard``)
and runs ``npx tsx .hs/hs_scenario.ts <args.json>`` there.
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import time
from pathlib import Path
from typing import Any

DRIVER_TS = Path(__file__).resolve().with_name("deadboard_scenario.ts")


class DeadboardError(RuntimeError):
    """Raised when DEADBOARD fails to run or returns invalid output."""


class DeadboardUnavailable(DeadboardError):
    """Raised when the local DEADBOARD clone or npx runner is not available."""


def deadboard_src() -> Path | None:
    """Resolve the DEADBOARD clone from HARDWARE_SPLICER_DEADBOARD_SRC or the default tool path."""
    env = os.environ.get("HARDWARE_SPLICER_DEADBOARD_SRC")
    if env is not None:
        if not env.strip():
            return None
        path = Path(env).expanduser()
        return path if (path / "src" / "io" / "kicad.ts").is_file() else None
    default = Path.home() / ".local" / "share" / "hardware-splicer" / "tools" / "deadboard"
    return default if (default / "src" / "io" / "kicad.ts").is_file() else None


def _last_output_line(run: subprocess.CompletedProcess[str]) -> str:
    combined = (run.stderr or "") + "\n" + (run.stdout or "")
    lines = [line.strip() for line in combined.splitlines() if line.strip()]
    return lines[-1] if lines else ""


def _parse_last_json_line(text: str) -> dict[str, Any] | None:
    for line in reversed((text or "").splitlines()):
        stripped = line.strip()
        if not stripped:
            continue
        try:
            obj = json.loads(stripped)
        except json.JSONDecodeError:
            continue
        if isinstance(obj, dict):
            return obj
    return None


def make_repair_scenarios(
    pcb: Path | str,
    *,
    supply: dict[str, Any] | None = None,
    objectives: list[dict[str, Any]],
    problems: int = 5,
    faults: int = 2,
    seed: int = 1,
    out_dir: Path | str,
    title: str | None = None,
    timeout_s: int = 300,
) -> dict[str, Any]:
    """Run DEADBOARD via ``npx tsx`` to generate repair scenarios for ``pcb``."""
    clone = deadboard_src()
    if clone is None:
        raise DeadboardUnavailable(
            "DEADBOARD clone not found; set HARDWARE_SPLICER_DEADBOARD_SRC or clone DEADBOARD"
        )

    pcb_path = Path(pcb).expanduser().resolve()
    out_path = Path(out_dir).expanduser().resolve()
    out_path.mkdir(parents=True, exist_ok=True)

    hs_dir = clone / ".hs"
    hs_dir.mkdir(parents=True, exist_ok=True)
    driver_dst = hs_dir / "hs_scenario.ts"
    shutil.copyfile(DRIVER_TS, driver_dst)

    payload: dict[str, Any] = {
        "pcb": str(pcb_path),
        "title": title or pcb_path.stem,
        "supply": dict(supply) if supply is not None else None,
        "objectives": list(objectives),
        "problems": int(problems),
        "faults": int(faults),
        "seed": int(seed),
        "out_dir": str(out_path),
    }
    args_file = out_path / "deadboard_args.json"
    args_file.write_text(json.dumps(payload, indent=2), encoding="utf-8")

    start = time.monotonic()
    try:
        run = subprocess.run(
            ["npx", "tsx", ".hs/hs_scenario.ts", str(args_file)],
            cwd=str(clone),
            capture_output=True,
            text=True,
            timeout=timeout_s,
            check=False,
        )
    except FileNotFoundError as exc:
        raise DeadboardUnavailable("npx not found on PATH; install Node.js to run DEADBOARD") from exc
    seconds = round(time.monotonic() - start, 3)

    parsed = _parse_last_json_line(run.stdout)
    if run.returncode != 0:
        detail = _last_output_line(run)
        if parsed is not None and parsed.get("errors"):
            detail = "; ".join(str(e) for e in parsed["errors"])
        raise DeadboardError(f"DEADBOARD failed (exit {run.returncode}): {detail}")
    if parsed is None:
        raise DeadboardError(f"DEADBOARD returned no JSON output: {(run.stdout or '')[:200]}")

    return {**parsed, "tool": "DEADBOARD", "seconds": seconds}
