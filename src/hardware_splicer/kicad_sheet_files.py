"""Load a KiCad schematic whole on a case-sensitive file system.

A project drawn on Windows or macOS can name a sub-sheet ``EE_GS_Interface.kicad_sch`` while the file on disk is
``EE_GS_interface.kicad_sch``. Those systems ignore the difference; Linux does not, and ``kicad-cli`` then leaves the
sheet out of the netlist without failing, so a review reads part of the board as if it were all of it (a 770-part
salvage build came through with 582). ``exportable`` finds every sheet a schematic refers to, and when only the case
differs it hands ``kicad-cli`` a mirror of the project folder (links, nothing copied) where the referenced names exist.
A sheet that is not there under any case is reported as missing, so a review can say it saw part of the design.
"""
from __future__ import annotations

import os
import re
import tempfile
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Iterator

SHEETFILE = re.compile(r'\(property\s+"Sheet ?[Ff]ile"\s+"([^"]+)"')


def _find_case(path: Path) -> Path | None:
    """The file on disk whose name matches ``path`` but for case, if exactly one does."""
    folder = path.parent
    if not folder.is_dir():
        return None
    hits = [p for p in folder.iterdir() if p.name.lower() == path.name.lower() and p.is_file()]
    return hits[0] if len(hits) == 1 else None


def sheet_report(root: Path) -> dict[str, Any]:
    """Every sheet ``root`` refers to, down the hierarchy: {"sheets", "case_fixed": [{"ref", "file"}], "missing"}."""
    root = Path(root)
    base = root.parent
    seen: set[Path] = set()
    todo = [root]
    case_fixed: list[dict[str, str]] = []
    missing: list[str] = []
    while todo:
        sheet = todo.pop()
        key = sheet.resolve()
        if key in seen:
            continue
        seen.add(key)
        try:
            text = sheet.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        for ref in dict.fromkeys(SHEETFILE.findall(text)):
            target = sheet.parent / ref
            if target.is_file():
                todo.append(target)
                continue
            actual = _find_case(target)
            rel = os.path.relpath(target, base)
            if actual is None:
                missing.append(rel)
            else:
                case_fixed.append({"ref": rel, "file": os.path.relpath(actual, base)})
                todo.append(actual)
    return {"sheets": len(seen), "case_fixed": case_fixed, "missing": sorted(set(missing))}


def _real_dir(tmp: Path, base: Path, rel: Path) -> Path:
    """Make tmp/rel a real folder whose entries link to base/rel's, turning linked parents into real folders first."""
    here = tmp
    src = base
    for part in rel.parts:
        here, src = here / part, src / part
        if here.is_symlink():
            here.unlink()
        if not here.exists():
            here.mkdir()
            for entry in src.iterdir():
                (here / entry.name).symlink_to(entry)
    return here


@contextmanager
def exportable(root: Path) -> Iterator[tuple[Path, dict[str, Any]]]:
    """Yield a schematic path ``kicad-cli`` can load whole, and the sheet report. Nothing in the project is changed."""
    root = Path(root)
    report = sheet_report(root)
    fixes = [f for f in report["case_fixed"] if not f["ref"].startswith("..")]
    if not fixes:
        yield root, report
        return
    base = root.parent
    with tempfile.TemporaryDirectory(prefix="hs-sheets-") as tmp_name:
        tmp = Path(tmp_name)
        for entry in base.iterdir():
            (tmp / entry.name).symlink_to(entry)
        for fix in fixes:
            ref = Path(fix["ref"])
            folder = _real_dir(tmp, base, ref.parent)
            link = folder / ref.name
            if not link.exists():
                link.symlink_to((base / fix["file"]).resolve())
        yield tmp / root.name, report


def note(report: dict[str, Any]) -> str | None:
    """One line on what the export had to do or could not find, or None when the hierarchy loaded as drawn."""
    parts = []
    if report.get("case_fixed"):
        parts.append(f"{len(report['case_fixed'])} sheet file names differ from the schematic's references only in case "
                     "and were matched")
    if report.get("missing"):
        parts.append(f"{len(report['missing'])} referenced sheets are not in the project ({', '.join(report['missing'][:5])}), "
                     "so the netlist leaves them out")
    return "; ".join(parts) or None
