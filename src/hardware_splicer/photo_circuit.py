"""What a circuit file shows by itself, where somebody has one of the board that does not work: how many parts it has, and what HS's review finds wrong in the drawing.

A fault in the drawing is in every board made from it. A drawing in which nothing is found says nothing about the board on the table: that one may still have a bad joint or a dead part.
"""
from __future__ import annotations

import json
import os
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


def told(files: Path) -> list[dict[str, Any]]:
    """The circuits among somebody's files, each component with what it does (``circuit_explain``). Worked out once for the files as they are."""
    from . import circuit_explain

    if not files.is_dir():
        return []
    has = [[p.name, p.stat().st_size, p.stat().st_mtime_ns] for p in sorted(files.iterdir()) if p.suffix in (".kicad_pcb", ".kicad_sch")]
    if not has:
        return []
    kept = files.parent / "circuits.json"
    try:
        was = json.loads(kept.read_text(encoding="utf-8"))
        if was["of"] == [circuit_explain.SCHEMA, *has]:
            return was["circuits"]
    except (OSError, ValueError, KeyError):
        pass
    found = circuit_explain.of_design(files)
    part = kept.with_suffix(f".{os.getpid()}.part")
    part.write_text(json.dumps({"of": [circuit_explain.SCHEMA, *has], "circuits": found}, ensure_ascii=False), encoding="utf-8")
    part.replace(kept)
    return found
