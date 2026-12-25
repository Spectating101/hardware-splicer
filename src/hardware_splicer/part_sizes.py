"""Where the sizes of the bought things in a 3D model come from.

"No two solids run into each other" is as good as the sizes the solids are drawn at. Two live heatsinks were drawn 11 mm wide, stood clear of each other in
the model, and touch at the size on their shop page (25 Dec 2026). A size counts as known only where the parts list quotes it (``size_mm`` and
``size_page_says``), HS finds those very words in what it read of that page, and the model is not drawn smaller. Everything else is assumed, and is said to be.
"""
from __future__ import annotations

import json
import re
from typing import Any

from . import price_evidence as pe

_NUMBER = re.compile(r"\d+(?:\.\d+)?")
SLACK_MM, SLACK = 0.5, 0.03


def _name(line: dict[str, Any]) -> str:
    from .not_finished import _named

    return _named(line, 60)


def of_page(line: dict[str, Any], answers: dict[str, Any], checks: dict[str, Any]) -> list[float] | None:
    """The part's three sizes, largest first, where its shop page says them in the words the line quotes."""
    from . import shop_card

    size, quote = line.get("size_mm"), line.get("size_page_says")
    if not (isinstance(size, list) and len(size) == 3 and all(isinstance(v, (int, float)) and not isinstance(v, bool) and v > 0 for v in size)) or not isinstance(quote, str) or len(quote.strip()) < 3:
        return None
    if {float(v) for v in size} - {float(n) for n in _NUMBER.findall(quote)}:
        return None
    link = pe.link_of(line)
    page = [pe.record_of(line, answers, checks) or {}, (shop_card.kept(link, ask=False) or {}) if link else {}]
    return sorted((float(v) for v in size), reverse=True) if quote.strip() in json.dumps(page, ensure_ascii=False) else None


def held(bom: Any, sidecar: dict[str, Any], answers: dict[str, Any], checks: dict[str, Any]) -> dict[str, list[str]] | None:
    """{known: [names], assumed: [names], smaller: [sentences]} for the bought and owned things drawn in the model; None where the file does not say which piece is which line."""
    lines = {str(q["part_number"]): q for q in bom if isinstance(q, dict) and q.get("part_number")} if isinstance(bom, list) else {}
    pieces: dict[str, list[dict[str, Any]]] = {}
    for p in sidecar.get("parts") or []:
        if isinstance(p, dict) and str(p.get("bom")) in lines:
            pieces.setdefault(str(p["bom"]), []).append(p)
    if not pieces:
        return None
    out: dict[str, list[str]] = {"known": [], "assumed": [], "smaller": []}
    for number, drawn in pieces.items():
        line, name = lines[number], _name(lines[number])
        size = of_page(line, answers, checks)
        sides = [sorted((abs(b[i + 3] - b[i]) for i in range(3)), reverse=True) if isinstance(b := p.get("each_mm") or (p.get("box_mm") if p.get("count") == 1 else None), list) and len(b) == 6 else None for p in drawn]
        if size is None or None in sides:
            out["assumed"].append(name)
        elif all(d >= s - max(SLACK_MM, SLACK * s) for side in sides for d, s in zip(side, size)):
            out["known"].append(name)
        elif len(drawn) == 1:
            out["smaller"].append(f"The model draws {name} as {' x '.join(f'{v:g}' for v in (round(v, 1) for v in sides[0]))} mm; its page says {' x '.join(f'{v:g}' for v in size)} mm. At its real size it may touch what stands beside it")
        else:
            out["assumed"].append(name)
    return out


def on(row: dict[str, Any], got: dict[str, list[str]] | None) -> dict[str, Any]:
    """The answer of the fit check with what it rests on: "clear" only where every size comes from a page."""
    if got and got["smaller"]:
        faults = [*row["faults"], *got["smaller"]][:20]
        row = {**row, "state": "faults", "faults": faults, "says": f"{len(faults)} fault{'' if len(faults) == 1 else 's'}"}
    if row["state"] != "clear" or got and not got["assumed"]:
        return row
    n = len(got["assumed"]) if got else 0
    return {**row, "state": "not_known", "says": "clear in the model; " + (f"the size{'' if n == 1 else 's'} of {n} part{'' if n == 1 else 's'} {'is' if n == 1 else 'are'} assumed" if got else "where the sizes in it come from is not written down"), "assumed": got["assumed"] if got else []}
