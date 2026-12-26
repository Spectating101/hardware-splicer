"""The 3D shapes of the parts on one KiCad board, fetched one by one from KiCad's own library and kept.

KiCad's full model library is several gigabytes; a board uses a few dozen files of it. They come from
https://gitlab.com/kicad/libraries/kicad-packages3D at a fixed release (CC-BY-SA 4.0 with KiCad's design exception) and
are used only to draw the board on this machine. A shape that cannot be had is left out and counted, never replaced.

Only names that KiCad's own footprint library on this computer has are asked for: what somebody called a part of their own stays here. And a board
gets no other 3D file than KiCad's published ones: a path in it to a file of this computer is taken out before anything draws it.
"""
from __future__ import annotations

import os
import re
import tempfile
import urllib.error
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from functools import lru_cache
from pathlib import Path

RELEASE = "9.0.2"
SOURCE = f"https://gitlab.com/kicad/libraries/kicad-packages3D/-/raw/{RELEASE}"
MAX_SHAPES, MAX_BYTES = 120, 12 * 1024 * 1024
# KISYS3DMOD is what KiCad 5 and older call the folder; before version 6 the name of a file needs no quotes
_MODEL = re.compile(r'\(model\s+("?)\$\{(KICAD\d+_3DMODEL_DIR|KISYS3DMOD)\}/([A-Za-z0-9_.+-]+\.3dshapes)/([A-Za-z0-9_.,+()\- ]+?)\.(step|stp|wrl)\1(?=[\s()]|$)', re.I)

# the pieces of a board file as KiCad's own reader takes them: a line that begins with # is a remark, and a quote opens a text only where a piece begins
_PIECE = re.compile(r'(?m)(?P<remark>^[ \t\r\0]*#[^\n]*)|(?P<text>"(?:[^"\\\n]|\\[^\n])*"?)|(?P<way>[()])|(?P<word>[^ \t\r\n\0()"][^ \t\r\n\0()]*)')
_WITHIN = re.compile(r'\(model\s+"kicad-embed://')  # a file that lies in the board itself


def folder() -> Path:
    explicit = os.environ.get("HARDWARE_SPLICER_KICAD_3DMODELS", "").strip()
    if explicit:
        return Path(explicit).expanduser()
    tools = os.environ.get("HARDWARE_SPLICER_TOOLS_DIR", "").strip()
    return (Path(tools) if tools else Path.home() / ".cache" / "hardware-splicer") / f"kicad-3dmodels-{RELEASE}"


@lru_cache(maxsize=512)
def _listed(lib: str, root: Path) -> frozenset[str]:
    """The shapes that KiCad's own library ``lib`` names ("Resistor_SMD.3dshapes/R_0603_1608Metric"), read from the footprints installed here."""
    out = set()
    for at in (root / f"{lib}.pretty").glob("*.kicad_mod"):
        try:
            out |= {f"{m[2]}/{m[3]}" for m in _MODEL.findall(at.read_text(encoding="utf-8", errors="replace"))}
        except OSError:
            continue
    return frozenset(out)


def published(rel: str) -> bool:
    """Whether ``rel`` ("Resistor_SMD.3dshapes/R_0603_1608Metric.step") is a name of KiCad's, and not one that somebody gave a part of their own."""
    from .kicad_component_board import footprint_dir

    return rel.removesuffix(".step") in _listed(rel.split(".3dshapes/")[0], footprint_dir())


def library_only(pcb_text: str) -> str:
    """The board without the 3D files that are not KiCad's published ones: their paths lead into this computer."""
    if "model" not in _MODEL.sub("", pcb_text).lower():  # as in nearly every board
        return pcb_text
    out, done, opened, deep = [], 0, None, 0  # opened: where a bracket has just been opened; deep: how far inside an entry that is left out
    for m in _PIECE.finditer(pcb_text):
        if m.lastgroup == "remark":
            if not deep:
                out.append(pcb_text[done:m.start()])
            done = m.end()
        elif deep:
            deep += {"(": 1, ")": -1}.get(m[0], 0)
            done = m.end()
        elif opened is not None and m[0].lower() == "model" and not (_MODEL.match(pcb_text, opened) or _WITHIN.match(pcb_text, opened)):
            out.append(pcb_text[done:opened])
            done, deep, opened = m.end(), 1, None
        else:
            opened = m.start() if m[0] == "(" else None
    return "".join([*out, "" if deep else pcb_text[done:]])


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
    """{dir, variables, wanted, have, text}: the folder to give KiCad, the variable names the board uses for it, the counts, and the board's text to draw:
    a shape it names as .wrl is named as the .step that was fetched, because KiCad puts the one for the other only where both lie in the folder."""
    pcb_text = library_only(pcb_text)
    found = {(m[2], m[3]) for m in _MODEL.findall(pcb_text) if ".." not in m[3]}
    variables = sorted({m[1] for m in _MODEL.findall(pcb_text)})
    base, wanted = folder(), sorted(f"{lib}/{name}.step" for lib, name in found)[:MAX_SHAPES]
    with ThreadPoolExecutor(max_workers=6) as pool:
        there = {rel for rel, ok in zip(wanted, pool.map(lambda rel: ((base / rel).is_file() or published(rel)) and _fetch(rel, base / rel), wanted)) if ok}

    def named(m: re.Match[str]) -> str:
        rel = f"{m[3]}/{m[4]}.step"
        return f'(model "${{{m[2]}}}/{rel}"' if rel in there else m[0]
    return {"dir": str(base), "variables": variables, "wanted": len(wanted), "have": len(there), "text": _MODEL.sub(named, pcb_text)}
