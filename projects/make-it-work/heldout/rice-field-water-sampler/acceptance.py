"""Acceptance suite: the generated generic checks (generic_acceptance.py) plus what the machine must do (function.py).

    PYTHONPATH=src python acceptance.py <design_dir>

Prints JSON {"ok", "failures", "report"}; exit 0 only when ok.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "_shared"))
from wrap import run as _run  # noqa: E402


def run(design_dir: Path) -> dict:
    return _run(HERE, Path(design_dir))


if __name__ == "__main__":
    res = run(Path(sys.argv[1]))
    print(json.dumps(res, ensure_ascii=False, indent=1))
    raise SystemExit(0 if res["ok"] else 1)
