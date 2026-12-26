"""What a circuit file shows by itself, where somebody has one of the board that does not work: how many parts it has, and what HS's review finds wrong in the drawing.

A fault in the drawing is in every board made from it. A drawing in which nothing is found says nothing about the board on the table: that one may still have a bad joint or a dead part.
"""
from __future__ import annotations

import json
import os
import re
import signal
import subprocess
import sys
import tempfile
import threading
from collections import defaultdict
from pathlib import Path
from typing import Any

from . import kicad_design_review
from .state_paths import import_root

READS = (".kicad_sch", ".net")
MOST = 12
LIMIT_S, MOST_PADS = 60, 12_000  # how long a circuit may take to be read; more pads than the largest package there is
_ONCE: defaultdict[str, threading.Lock] = defaultdict(threading.Lock)  # one at a time works on a file, and whoever asks meanwhile gets the same answer
_GIVEN_UP: dict[str, list[dict[str, Any]]] = {}  # the files that took too long: not begun again until HS starts anew


def read(path: Path) -> dict[str, Any] | None:
    """{name, parts, nets, findings: [{severity, says, refs}], more, failed}; None for a file that is no circuit."""
    if path.suffix.lower() not in READS:
        return None
    try:
        got = kicad_design_review.review_schematic(path)
    except (kicad_design_review.KicadReviewError, OSError, subprocess.SubprocessError, ValueError, RecursionError) as exc:
        why = "It is nested deeper than any circuit." if isinstance(exc, RecursionError) else str(exc).replace(str(path.parent), "").strip()[:300]
        return {"name": path.name, "parts": None, "nets": None, "findings": [], "more": 0, "failed": why}
    rows = [{"severity": f.get("severity"), "says": str(f.get("message") or f.get("says") or "")[:400], "refs": list(f.get("refs") or [])[:8]} for f in got.get("findings") or [] if f.get("severity") in ("error", "warning")]
    rows.sort(key=lambda r: r["severity"] != "error")
    return {"name": path.name, "parts": got.get("components"), "nets": got.get("nets"), "findings": rows[:MOST], "more": max(0, len(rows) - MOST), "failed": None}


def _command(files: Path, out: Path) -> list[str]:
    return [sys.executable, "-P", "-m", "hardware_splicer.photo_circuit", str(files), str(out)]


def _apart(files: Path) -> list[dict[str, Any]]:
    """The circuits of a folder, read in a process of its own that is ended when it takes too long: a file from anywhere must not hold HS up. RuntimeError, in plain words."""
    with tempfile.TemporaryDirectory(prefix="hs-circuit-") as tmp:
        out = Path(tmp) / "circuits.json"
        run = subprocess.Popen(_command(files, out), stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True,
                               env={**os.environ, "PYTHONPATH": os.pathsep.join(x for x in (str(import_root()), os.environ.get("PYTHONPATH")) if x)})
        try:
            run.wait(LIMIT_S)
        except subprocess.TimeoutExpired:
            raise RuntimeError(f"It took longer than {max(1, round(LIMIT_S))} seconds to read, so HS stopped.") from None
        finally:
            if run.poll() is None:  # with the KiCad it may have started
                os.killpg(run.pid, signal.SIGKILL)
                run.wait()
        if run.returncode or not out.is_file():
            raise RuntimeError("HS could not read it.")
        return json.loads(out.read_text(encoding="utf-8"))


def _most_pads(board: Path) -> int:
    """How many pads the largest part of a board has, counted without reading the board."""
    text = board.read_text(encoding="utf-8", errors="replace")
    return max((part.count("(pad ") for part in re.split(r"\((?:footprint|module)\s", text)[1:]), default=0)


def told(files: Path) -> list[dict[str, Any]]:
    """The circuits among somebody's files, each component with what it does (``circuit_explain``). Worked out once for the files as they are. FileNotFoundError where they were taken away meanwhile."""
    with _ONCE[str(files)]:
        return _told(files)


def _told(files: Path) -> list[dict[str, Any]]:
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
    key = json.dumps([str(files), *has])
    if key in _GIVEN_UP:
        return _GIVEN_UP[key]
    try:
        if big := next((name for name, *_ in has if name.endswith("pcb") and _most_pads(files / name) > MOST_PADS), None):
            raise RuntimeError(f"A part of {big} has more than {MOST_PADS:,} pads. No part has as many.")
        found = _apart(files)
    except RuntimeError as exc:
        if not all((files / name).is_file() for name, *_ in has):
            raise FileNotFoundError(files) from exc
        _GIVEN_UP[key] = [{"name": Path(name).stem, "board": None, "failed": str(exc), "parts": [], "nets": [], "blocks": [], "way": []} for name, *_ in has]
        return _GIVEN_UP[key]
    part = kept.with_suffix(f".{os.getpid()}.part")
    part.write_text(json.dumps({"of": [circuit_explain.SCHEMA, *has], "circuits": found}, ensure_ascii=False), encoding="utf-8")
    part.replace(kept)
    return found


# What is wrong on a board whoever made it, in KiCad's words for it. How close two tracks may come is each maker's own rule; it stands in the project file and not in the board, so that is counted and not judged.
WRONG = {"shorting_items": "touch each other", "tracks_crossing": "cross each other", "unconnected_items": "are not joined, and should be"}
SPACING = ("clearance", "hole_clearance", "copper_edge_clearance", "hole_to_hole")
CHECK = "hs.board_check.v2"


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
    have it. Kept in ``keep`` for the file as it is. Nothing found is not a pass. FileNotFoundError where the board was taken away meanwhile."""
    with _ONCE["KiCad's check"]:  # one KiCad at a time, whatever is asked for
        return _checked(board, keep)


def _unfilled(board: Path) -> set[str]:
    """The nets whose copper areas are drawn but were not filled when the board was saved: what they join, KiCad's check calls missing."""
    from .board_geometry import _kids, _one, parse_sexp

    tree = parse_sexp(board.read_text(encoding="utf-8", errors="replace"))
    out = set()
    for zone in [z for holder in (tree, *_kids(tree, "footprint")) for z in _kids(holder, "zone")]:
        name, fill = _one(zone, "net_name") or _one(zone, "net") or ["", ""], _one(zone, "fill") or []
        if not _one(zone, "keepout") and "yes" not in [str(x) for x in fill if not isinstance(x, list)] and not _one(zone, "filled_polygon"):
            out.add(str(name[-1]))
    return out - {"", "0"}


def _checked(board: Path, keep: Path) -> dict[str, Any]:
    from .circuit_explain import short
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
    if not board.is_file():
        raise FileNotFoundError(board)
    rows: dict[str, dict[str, Any]] = {}
    open_ = _unfilled(board) if got["unconnected_items"] else set()
    joins = lambda v: {net for i in v.get("items") or [] for net in re.findall(r"\[(.+?)\]", str(i.get("description") or ""))}  # noqa: E731
    left_out = sorted({short(net) for v in got["unconnected_items"] for net in joins(v) & open_})
    if left_out:
        says = f"The copper areas of {', '.join(left_out[:4])}{f' and {len(left_out) - 4} more' if len(left_out) > 4 else ''} were not filled when this board was saved, so what they join was not checked. Fill them in KiCad, save it and bring it again."
        rows[says] = {"says": says, "refs": []}
    for v in [*got["violations"], *got["unconnected_items"]]:
        if v.get("excluded") or v.get("type") not in WRONG or v.get("type") == "unconnected_items" and joins(v) & open_:
            continue
        ends = [_thing(i) for i in (v.get("items") or [])[:2]]
        says = f"{' and '.join(e[0] for e in ends)} {WRONG[v['type']]}."
        rows.setdefault(says, {"says": says[0].upper() + says[1:], "refs": sorted({e[1] for e in ends if e[1]})})
    found = list(rows.values())
    told = {"found": found[:MOST], "more": max(0, len(found) - MOST), "close": sum(1 for v in got["violations"] if v.get("type") in SPACING and not v.get("excluded")), "ran": f"KiCad {got.get('kicad_version') or ''}".strip(), "failed": None}
    keep.mkdir(exist_ok=True)  # where the thing itself is gone this fails, and nothing of it comes back
    part = kept.with_suffix(f".{os.getpid()}.part")
    part.write_text(json.dumps({"of": of, "told": told}, ensure_ascii=False), encoding="utf-8")
    part.replace(kept)
    return told


def main() -> None:
    """The process of ``_apart``: a folder in, its circuits out. It ends by itself should HS end before it."""
    from . import circuit_explain

    signal.alarm(int(LIMIT_S) + 5)
    Path(sys.argv[2]).write_text(json.dumps(circuit_explain.of_design(Path(sys.argv[1])), ensure_ascii=False), encoding="utf-8")


if __name__ == "__main__":
    main()
