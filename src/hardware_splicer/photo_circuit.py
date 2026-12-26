"""What a circuit file shows by itself, where somebody has one of the board that does not work: how many parts it has, and what HS's review finds wrong in the drawing.

A fault in the drawing is in every board made from it. A drawing in which nothing is found says nothing about the board on the table: that one may still have a bad joint or a dead part.
"""
from __future__ import annotations

import json
import os
import re
import subprocess
import tempfile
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


# What is wrong on a board whoever made it, in KiCad's words for it. How close two tracks may come is each maker's own rule; it stands in the project file and not in the board, so that is counted and not judged.
WRONG = {"shorting_items": "touch each other", "tracks_crossing": "cross each other", "unconnected_items": "are not joined, and should be"}
SPACING = ("clearance", "hole_clearance", "copper_edge_clearance", "hole_to_hole")
CHECK = "hs.board_check.v1"


def _thing(item: dict[str, Any]) -> tuple[str, str | None]:
    """("pad 1 of J18, GND", "J18") out of KiCad's words for one thing on a board."""
    from .circuit_explain import short

    said = str(item.get("description") or "")
    ref, net, pad = re.search(r" of (\S+)", said), re.search(r"\[(.+?)\]", said), re.match(r"(?:PTH |NPTH )?pad (\S+) ", said, re.I)
    carries = short(net[1]) if net and not re.match(r"unconnected-|<no net>", net[1]) else ""
    name = f"pin {pad[1]} of {ref[1]}" if pad and ref else said.split(" ")[0].lower() or "something"
    return f"{'a ' if not pad or not ref else ''}{name}{f' ({carries})' if carries else ''}", ref[1] if ref else None


def check_board(board: Path, keep: Path) -> dict[str, Any]:
    """What is wrong on a ``.kicad_pcb`` under anybody's rules: {found: [{says, refs}], more, close, ran, failed}. ``close``: how many places are nearer to each other than KiCad's usual rules
    have it. Kept in ``keep`` for the file as it is. Nothing found is not a pass."""
    from .pcb.kicad_cli_drc import run_kicad_cli_drc

    of = [CHECK, board.name, board.stat().st_size, board.stat().st_mtime_ns]
    kept = keep / f"{board.stem}.check.json"
    try:
        was = json.loads(kept.read_text(encoding="utf-8"))
        if was["of"] == of:
            return was["told"]
    except (OSError, ValueError, KeyError):
        pass
    with tempfile.TemporaryDirectory(prefix="hs-check-") as tmp:
        got = run_kicad_cli_drc(board, out_dir=tmp, timeout_s=240)
    if got.get("skipped") or "report_errors" not in got:
        return {"found": [], "more": 0, "close": 0, "ran": None, "failed": "KiCad is not on this computer, and the check is KiCad's." if got.get("skipped") else "KiCad could not check this board."}
    rows: dict[str, dict[str, Any]] = {}
    for v in [*got["violations"], *got["unconnected_items"]]:
        if v.get("excluded") or v.get("type") not in WRONG:
            continue
        ends = [_thing(i) for i in (v.get("items") or [])[:2]]
        says = f"{' and '.join(e[0] for e in ends)} {WRONG[v['type']]}."
        rows.setdefault(says, {"says": says[0].upper() + says[1:], "refs": sorted({e[1] for e in ends if e[1]})})
    found = list(rows.values())
    told = {"found": found[:MOST], "more": max(0, len(found) - MOST), "close": sum(1 for v in got["violations"] if v.get("type") in SPACING and not v.get("excluded")), "ran": f"KiCad {got.get('kicad_version') or ''}".strip(), "failed": None}
    keep.mkdir(parents=True, exist_ok=True)
    part = kept.with_suffix(f".{os.getpid()}.part")
    part.write_text(json.dumps({"of": of, "told": told}, ensure_ascii=False), encoding="utf-8")
    part.replace(kept)
    return told
