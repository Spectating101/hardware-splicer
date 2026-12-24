"""The bodies of a design's 3D models as plain figures: name, where it stands and how large. Kept by the file's content."""
from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path
from typing import Any

from . import run_cache

PACKAGE = Path(__file__).resolve().parent


def _read(path: Path) -> list[dict[str, Any]]:
    from . import part_models

    out = []
    for name, solid, *_ in part_models.step_bodies(path):
        b = solid.BoundingBox()
        out.append({"name": name, "at": [round(v, 2) for v in (b.xmin, b.ymin, b.zmin)], "to": [round(v, 2) for v in (b.xmax, b.ymax, b.zmax)], "size": [round(v, 2) for v in (b.xlen, b.ylen, b.zlen)]})
    return out


def of(path: Path) -> list[dict[str, Any]] | None:
    """None where the CAD tools are missing or the file cannot be read."""
    from .buildability_gate import _cad_python

    def work() -> Any:
        env = {**os.environ, "PYTHONPATH": str(PACKAGE.parent)}
        try:
            got = subprocess.run([_cad_python(), "-m", "hardware_splicer.design_solids", str(path)], capture_output=True, text=True, timeout=300, env=env)
            return json.loads(got.stdout.splitlines()[-1]) if got.returncode == 0 and got.stdout.strip() else None
        except (OSError, ValueError, subprocess.TimeoutExpired):
            return None

    return run_cache.through(run_cache.key("solids", ("design_solids.py", "step_fit.py"), run_cache.of_files([path])), work, lambda g: g is not None)


def longest(models: list[Path]) -> tuple[Path | None, list[dict[str, Any]]]:
    """The model with the most bodies: the whole thing, where a design also has files of single parts."""
    best: tuple[Path | None, list[dict[str, Any]]] = (None, [])
    for p in models:
        got = of(p) or []
        if len(got) > len(best[1]):
            best = (p, got)
    return best


if __name__ == "__main__":
    print(json.dumps(_read(Path(sys.argv[1]))))
