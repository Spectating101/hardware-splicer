"""The 3D shapes of the parts on one KiCad board, fetched one by one from KiCad's own library and kept.

KiCad's full model library is several gigabytes; a board uses a few dozen files of it. They come from
https://gitlab.com/kicad/libraries/kicad-packages3D at a fixed release (CC-BY-SA 4.0 with KiCad's design exception) and
are used only to draw the board on this machine. A shape that cannot be had is left out and counted, never replaced.
"""
from __future__ import annotations

import os
import re
import tempfile
import urllib.error
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

RELEASE = "9.0.2"
SOURCE = f"https://gitlab.com/kicad/libraries/kicad-packages3D/-/raw/{RELEASE}"
MAX_SHAPES, MAX_BYTES = 120, 12 * 1024 * 1024
_MODEL = re.compile(r'\(model\s+"\$\{(KICAD\d+_3DMODEL_DIR)\}/([A-Za-z0-9_.+-]+\.3dshapes)/([A-Za-z0-9_.,+()\- ]+)\.(?:step|stp|wrl)"', re.I)


def folder() -> Path:
    explicit = os.environ.get("HARDWARE_SPLICER_KICAD_3DMODELS", "").strip()
    if explicit:
        return Path(explicit).expanduser()
    tools = os.environ.get("HARDWARE_SPLICER_TOOLS_DIR", "").strip()
    return (Path(tools) if tools else Path.home() / ".cache" / "hardware-splicer") / f"kicad-3dmodels-{RELEASE}"


def _fetch(rel: str, target: Path) -> bool:
    if target.is_file():
        return True
    try:
        with urllib.request.urlopen(f"{SOURCE}/{urllib.parse.quote(rel)}", timeout=20) as answer:  # noqa: S310 - fixed https host
            data = answer.read(MAX_BYTES + 1)
    except (urllib.error.URLError, OSError, ValueError):
        return False
    if len(data) > MAX_BYTES or not data.lstrip().startswith(b"ISO-10303-21"):
        return False
    target.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=target.parent, delete=False) as tmp:
        tmp.write(data)
    os.replace(tmp.name, target)
    return True


def for_board(pcb_text: str) -> dict:
    """{dir, variables, wanted, have}: the folder to give KiCad, the variable names the board uses for it, and the counts."""
    found = {(lib, name) for _, lib, name in _MODEL.findall(pcb_text) if ".." not in name}
    variables = sorted({v for v, _, _ in _MODEL.findall(pcb_text)})
    base, wanted = folder(), sorted(f"{lib}/{name}.step" for lib, name in found)[:MAX_SHAPES]
    with ThreadPoolExecutor(max_workers=6) as pool:
        have = sum(pool.map(lambda rel: _fetch(rel, base / rel), wanted))
    return {"dir": str(base), "variables": variables, "wanted": len(wanted), "have": have}
