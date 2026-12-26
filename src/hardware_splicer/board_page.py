"""A circuit board as one page: its 3D model, a walk through how it works, and what every component does, in a single file.

The page needs neither HS nor a network, so it can be sent to somebody or put on a site. It says what ``circuit_explain`` works out of the connections,
and nothing about the thing on a table. The interface's build makes the empty page (``board-page.html``, beside the app); here the board is put into it.

    PYTHONPATH=src python -m hardware_splicer.board_page board.kicad_pcb [--out board.html] [--title "Motor driver"]
"""
from __future__ import annotations

import base64
import gzip
import html
import json
import re
import sys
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


def told(board: Path, *, title: str = "", circuit: dict[str, Any] | None = None) -> dict[str, Any]:
    """What the page says of a ``.kicad_pcb``: its circuit, its copper and its size. Python alone does this, so a browser can (``apps/splice-ui/open-board.html``)."""
    from . import circuit_explain
    from .board_geometry import read_board

    board = Path(board)
    circuit = circuit or circuit_explain.of_board(board)
    if not circuit.get("parts"):
        raise NoPage("There is no circuit in this board that could be told.")
    geometry = read_board(board)
    title = " ".join(title.split())[:120] or board.stem.replace("_", " ").replace("-", " ")
    return {"title": title, "from": board.name, "at": f"{int(time.strftime('%d'))} {time.strftime('%B %Y')}", "size_mm": _size(geometry),
            "circuit": {**circuit, "name": title, "board": board.name}, "geometry": {k: v for k, v in geometry.items() if k != "source"}}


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
    ap.add_argument("--title", default="")
    n = ap.parse_args(argv)
    if n.board.suffix.lower() != ".kicad_pcb" or not n.board.is_file():
        print("Give a KiCad board (.kicad_pcb).", file=sys.stderr)
        return 2
    out = n.out or n.board.with_suffix(".html")
    try:
        out.write_text(page(n.board, title=n.title), encoding="utf-8")
    except (NoPage, RuntimeError, OSError) as exc:
        print(f"No page: {exc}", file=sys.stderr)
        return 1
    print(f"{out} ({out.stat().st_size / 1e6:.1f} MB)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
