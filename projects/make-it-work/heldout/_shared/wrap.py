"""Run a held-out job's generated suite (generic_acceptance.py), then its function checks (function.py)."""
from __future__ import annotations

import importlib.util
import json
from pathlib import Path


def _no_constant(name: str):
    raise ValueError(f"machine.json holds {name}; every figure must be a finite number")


def _load(path: Path, name: str):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def run(job_dir: Path, design_dir: Path) -> dict:
    res = _load(job_dir / "generic_acceptance.py", f"{job_dir.name}_generic").run(design_dir)
    try:
        mj = json.loads((design_dir / "machine.json").read_text(encoding="utf-8"), parse_constant=_no_constant)
    except (OSError, ValueError):
        mj = {}
    if not isinstance(mj, dict):
        mj = {}
    bom = mj.get("bom") or mj.get("bom_lines") or []
    if not isinstance(bom, list):
        bom = []
    try:
        fails, rep = _load(job_dir / "function.py", f"{job_dir.name}_function").check(design_dir, mj, bom)
    except Exception as exc:  # a malformed design must fail with a reason the designer can act on, not crash the suite
        fails, rep = [f"function: could not read the design ({type(exc).__name__}: {exc}); "
                      "check machine.json against brief.md's 'What ... must do' section"], {}
    res["failures"] = list(res.get("failures") or []) + fails
    res.setdefault("report", {})["function"] = rep
    res["ok"] = not res["failures"]
    return res
