"""What a circuit file shows by itself, where somebody has one of the board that does not work: how many parts it has, and what HS's review finds wrong in the drawing.

A fault in the drawing is in every board made from it. A drawing in which nothing is found says nothing about the board on the table: that one may still have a bad joint or a dead part.
"""
from __future__ import annotations

import subprocess
from pathlib import Path
from typing import Any

from . import kicad_design_review

READS = (".kicad_sch", ".net")
MOST = 12


def read(path: Path) -> dict[str, Any] | None:
    """{name, parts, nets, findings: [{severity, says, refs}], more, failed}; None for a file that is no circuit."""
    if path.suffix.lower() not in READS:
        return None
    try:
        got = kicad_design_review.review_schematic(path)
    except (kicad_design_review.KicadReviewError, OSError, subprocess.SubprocessError, ValueError) as exc:
        return {"name": path.name, "parts": None, "nets": None, "findings": [], "more": 0, "failed": str(exc).replace(str(path.parent), "").strip()[:300]}
    rows = [{"severity": f.get("severity"), "says": str(f.get("message") or f.get("says") or "")[:400], "refs": list(f.get("refs") or [])[:8]} for f in got.get("findings") or [] if f.get("severity") in ("error", "warning")]
    rows.sort(key=lambda r: r["severity"] != "error")
    return {"name": path.name, "parts": got.get("components"), "nets": got.get("nets"), "findings": rows[:MOST], "more": max(0, len(rows) - MOST), "failed": None}
