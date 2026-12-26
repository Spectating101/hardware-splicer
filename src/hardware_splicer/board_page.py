"""A circuit board as one page: its 3D model, a walk through how it works, and what every component does, in a single file.

The page needs neither HS nor a network, so it can be sent to somebody or put on a site. It says what ``circuit_explain`` works out of the connections,
and nothing about the thing on a table. The interface's build makes the empty page (``board-page.html``, beside the app); here the board is put into it.

    PYTHONPATH=src python -m hardware_splicer.board_page board.kicad_pcb [--out board.html] [--title "Motor driver"]
    ... --data board.json        only what the page says of the board, without its 3D model: Python alone makes it, and the stand-alone page shows it as its example
"""
from __future__ import annotations

import base64
import gzip
import html
import json
import re
import sys
import tempfile
import time
from pathlib import Path
from typing import Any

EMPTY = "board-page.html"
MOST_BYTES = 60_000_000


class NoPage(RuntimeError):
    """Said to a person: why there is no page."""


def _empty() -> str:
    from .api import ui_dist_candidates

    at = next((p / EMPTY for p in ui_dist_candidates() if (p / EMPTY).is_file()), None)
    if at is None:
        raise NoPage("The interface has not been built with this page. Run npm run build in apps/splice-ui.")
    return at.read_text(encoding="utf-8")


def _size(geometry: dict[str, Any]) -> list[float] | None:
    box = geometry.get("bbox") or {}
    return [round(float(box["w"]), 2), round(float(box["h"]), 2)] if box.get("w") and box.get("h") else None


def fill(empty: str, board: dict[str, Any], model: bytes) -> str:
    """The empty page with the board in it. Names in a board file are somebody else's text: none of it can end the place it stands in, or run."""
    said = json.dumps(board, ensure_ascii=False).replace("<", "\\u003c").replace("\u2028", "\\u2028").replace("\u2029", "\\u2029")
    put = {"HS-TITLE": html.escape(str(board["title"])), "HS-BOARD": said, "HS-MODEL": base64.b64encode(gzip.compress(model, 9, mtime=0)).decode("ascii")}
    for mark in put:
        if empty.count(f">{mark}<") != 1:
            raise NoPage(f"The empty page has no place for {mark}.")
    return re.sub(r">(HS-TITLE|HS-BOARD|HS-MODEL)<", lambda m: f">{put[m.group(1)]}<", empty)


PARTS_ARE_FOOTPRINTS = 20201115  # the board format from which on a part is written as a "footprint"; KiCad 5 and older call it a "module"


def _geometry(board: Path, text: str, version: int) -> dict[str, Any]:
    from .board_geometry import read_board

    try:
        if version >= PARTS_ARE_FOOTPRINTS:
            return read_board(board)
        with tempfile.TemporaryDirectory() as folder:
            as_now = Path(folder) / "board.kicad_pcb"
            as_now.write_text(re.sub(r"\(module(?=\s)", "(footprint", text), encoding="utf-8")
            return read_board(as_now)
    except ValueError as exc:
        if "Edge.Cuts" in str(exc):
            raise NoPage("This board has no edge yet: nothing is drawn on its layer Edge.Cuts. Draw the edge in KiCad and save it again.") from exc
        raise


def told(board: Path, *, title: str = "", circuit: dict[str, Any] | None = None) -> dict[str, Any]:
    """What the page says of a ``.kicad_pcb``: its circuit, its copper and its size. Python alone does this, so a browser can (``apps/splice-ui/open-board.html``)."""
    from . import circuit_explain

    board = Path(board)
    text = board.read_text(encoding="utf-8", errors="replace")
    began = re.match(r"\ufeff?\s*\(kicad_pcb\s*(?:\(version\s+(\d+))?", text)
    if not began:
        raise NoPage("This is not a KiCad board, whatever its name says.")
    if not text.rstrip().endswith(")"):
        raise NoPage("This file stops in the middle. Copy or save it once more.")
    circuit = circuit or circuit_explain.of_board(board)
    if not circuit.get("parts"):
        raise NoPage("There are no components on this board, so there is nothing to explain.")
    geometry = _geometry(board, text, int(began[1] or 0))
    chips = [p for p in circuit["parts"] if len(p["pins"]) > 3 and p["kind"] in ("chip", "controller")]
    unnamed = bool(chips) and not any(x["name"] and x["name"] != x["pin"] for p in chips for x in p["pins"])
    title = " ".join(title.split())[:120] or board.stem.replace("_", " ").replace("-", " ")
    return {"title": title, "from": board.name, "at": f"{int(time.strftime('%d'))} {time.strftime('%B %Y')}", "size_mm": _size(geometry), "unnamed": unnamed,
            "circuit": {**circuit, "name": title, "board": board.name}, "geometry": {k: v for k, v in geometry.items() if k != "source"}}


def answered(board: Path) -> str:
    """``told`` for the page that reads a board in the browser: {"board"}, or {"failed"} with a sentence for the person and, for whoever looks into it, {"why"}."""
    try:
        return json.dumps({"board": told(board)})
    except NoPage as exc:
        return json.dumps({"failed": str(exc)})
    except MemoryError:
        return json.dumps({"failed": "This board is too large for a browser."})
    except Exception as exc:  # noqa: BLE001 - whatever is wrong with a stranger's file, a stranger reads a sentence
        return json.dumps({"failed": "This board could not be read. The file may be damaged. Open it in KiCad, save it and try again.", "why": f"{type(exc).__name__}: {exc}"[:300]})


def page(board: Path, *, title: str = "", circuit: dict[str, Any] | None = None, keep: Path | None = None) -> str:
    """The page of a ``.kicad_pcb``. ``circuit``: what was already worked out of it."""
    from . import builds
    from .state_paths import state_dir

    says = told(board, title=title, circuit=circuit)
    model = builds.board_glb(Path(board), keep or state_dir() / "board-pages").read_bytes()
    if len(model) > MOST_BYTES:
        raise NoPage("The 3D model of this board is too large for a page.")
    return fill(_empty(), says, model)


def answer(board: Path, **how: Any) -> Any:
    """The page as a server hands it over: to be saved, not opened in HS's own place, where it could ask HS for things."""
    from fastapi import HTTPException
    from fastapi.responses import Response

    try:
        text = page(board, **how)
    except Exception as exc:  # noqa: BLE001 - without KiCad, or with a file it does not read, that is said and the board stays as it is
        raise HTTPException(status_code=502, detail=f"The page could not be made: {str(exc)[:200]}") from exc
    name = re.sub(r"[^A-Za-z0-9._-]+", "-", Path(board).stem).strip("-.") or "board"
    return Response(text, media_type="text/html; charset=utf-8", headers={"Content-Disposition": f'attachment; filename="{name}.html"', "Cache-Control": "private, no-store"})


def main(argv: list[str] | None = None) -> int:
    import argparse

    ap = argparse.ArgumentParser(description="A circuit board as one page that opens anywhere.")
    ap.add_argument("board", type=Path)
    ap.add_argument("--out", type=Path)
    ap.add_argument("--data", type=Path)
    ap.add_argument("--title", default="")
    n = ap.parse_args(argv)
    if n.board.suffix.lower() != ".kicad_pcb" or not n.board.is_file():
        print("Give a KiCad board (.kicad_pcb).", file=sys.stderr)
        return 2
    out = n.data or n.out or n.board.with_suffix(".html")
    try:
        out.write_text(json.dumps(told(n.board, title=n.title), separators=(",", ":")) if n.data else page(n.board, title=n.title), encoding="utf-8")
    except (NoPage, RuntimeError, OSError) as exc:
        print(f"No page: {exc}", file=sys.stderr)
        return 1
    print(f"{out} ({out.stat().st_size / 1e6:.1f} MB)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
