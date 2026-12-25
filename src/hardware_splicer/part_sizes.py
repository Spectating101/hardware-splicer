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


_TRIPLE = re.compile(r"(?<![\d.*x×])(\d+(?:\.\d+)?)\s*[*x×]\s*(\d+(?:\.\d+)?)\s*[*x×]\s*(\d+(?:\.\d+)?)\s*(mm|cm|公分|公釐)(?![A-Za-z])", re.I)


def _in_title(line: dict[str, Any], record: dict[str, Any]) -> list[float] | None:
    """The one size "15*10*20MM" in the shop's own name of the product or of the kind that is chosen. Two sizes in it are none: the page sells several."""
    for text in (str(line.get("variant") or "") if str(line.get("variant") or "") in [str(v.get("name")) for v in record.get("variants") or [] if isinstance(v, dict)] else "", str(record.get("name") or "")):
        found = {tuple(sorted((float(n) * (10 if m[4].lower() in ("cm", "公分") else 1) for n in m.groups()[:3]), reverse=True)) for m in _TRIPLE.finditer(text)}
        if len(found) == 1:
            return list(found.pop())
    return None


def of_page(line: dict[str, Any], answers: dict[str, Any], checks: dict[str, Any]) -> list[float] | None:
    """The part's three sizes, largest first, where its shop page says them: in the words the line quotes, or as the one size in the product's own name."""
    from . import shop_card

    record = pe.record_of(line, answers, checks) or {}
    size, quote = line.get("size_mm"), line.get("size_page_says")
    if not (isinstance(size, list) and len(size) == 3 and all(isinstance(v, (int, float)) and not isinstance(v, bool) and v > 0 for v in size)) or not isinstance(quote, str) or len(quote.strip()) < 3:
        return _in_title(line, record)
    if {float(v) for v in size} - {float(n) for n in _NUMBER.findall(quote)}:
        return _in_title(line, record)
    link = pe.link_of(line)
    page = [record, (shop_card.kept(link, ask=False) or {}) if link else {}]
    return sorted((float(v) for v in size), reverse=True) if quote.strip() in json.dumps(page, ensure_ascii=False) else _in_title(line, record)


TIGHT_MM = 1.5


def held(bom: Any, sidecar: dict[str, Any], answers: dict[str, Any], checks: dict[str, Any], bodies: dict[str, list[float]] | None = None, pairs: list[dict[str, Any]] | None = None) -> dict[str, list[str]] | None:
    """{known: [names], assumed: [names], smaller: [sentences]} for the bought and owned things drawn in the model; None where the file does not say which piece is which line.
    ``bodies`` and ``pairs`` are what HS measured on the model itself; then nothing the design says of its own sizes is needed, and ``tight`` names the things that
    stand closer than 1.5 mm to each other while a size of theirs is only assumed."""
    from . import live_gaps

    lines = {str(q["part_number"]): q for q in bom if isinstance(q, dict) and q.get("part_number")} if isinstance(bom, list) else {}
    pieces: dict[str, list[dict[str, Any]]] = {}
    for p in sidecar.get("parts") or []:
        if isinstance(p, dict) and str(p.get("bom")) in lines:
            pieces.setdefault(str(p["bom"]), []).append(p)
    if not pieces:
        return None
    out: dict[str, list[str]] = {"known": [], "assumed": [], "smaller": [], "tight": []}
    things = live_gaps._things(bodies, sidecar) if bodies else []
    for number, drawn in pieces.items():
        line, name = lines[number], _name(lines[number])
        size = of_page(line, answers, checks)
        sides = [sorted((abs(b[i + 3] - b[i]) for i in range(3)), reverse=True) if isinstance(b := p.get("each_mm") or (p.get("box_mm") if p.get("count") == 1 else None), list) and len(b) == 6 else None for p in drawn]
        if mine := [t["box"] for t in things if t["line"] == number]:
            sides = [sorted((b[i + 3] - b[i] for i in range(3)), reverse=True) for b in mine]
        if size is None or None in sides:
            out["assumed"].append(name)
        elif all(d >= s - max(SLACK_MM, SLACK * s) for side in sides for d, s in zip(side, size)):
            out["known"].append(name)
        elif len(drawn) == 1:
            out["smaller"].append(f"The model draws {name} as {' x '.join(f'{v:g}' for v in (round(v, 1) for v in sides[0]))} mm; its page says {' x '.join(f'{v:g}' for v in size)} mm. At its real size it may touch what stands beside it")
        else:
            out["assumed"].append(name)
    assumed = {n for n in pieces if of_page(lines[n], answers, checks) is None}
    at = {b: t for t in things for b in t["bodies"]}
    gaps: dict[tuple[str, str], float] = {}
    for p in pairs or []:
        a, b = at.get(str(p.get("a"))), at.get(str(p.get("b")))
        if a and b and a is not b and a["line"] != b["line"]:
            key = tuple(sorted((a["name"], b["name"])))
            gaps[key] = min(gaps.get(key, 9.0), 0.0 if p.get("kind") in ("overlap", "touching") else float(p.get("gap_mm") or 9.0))
            if not {a["line"], b["line"]} & assumed:
                gaps[key] = 9.0
    out["tight"] = [f"{a} and {b}, {g:.1f} mm" for (a, b), g in sorted(gaps.items(), key=lambda x: x[1]) if 0.05 < g < TIGHT_MM]
    return out


def on(row: dict[str, Any], got: dict[str, list[str]] | None) -> dict[str, Any]:
    """The answer of the fit check with what it rests on: "clear" only where every size comes from a page. ``look`` names what stands so close that a part a little larger
    than drawn runs into its neighbour: a jack whose tail is longer, a board with a taller terminal."""
    if row["state"] not in ("clear", "faults"):
        return row
    faults = [*row["faults"], *(got["smaller"] if got else [])][:20]
    n, close = len(got["assumed"]) if got else 0, (got or {}).get("tight") or []
    rests = "" if got and not n else f"the size{'' if n == 1 else 's'} of {n} part{'' if n == 1 else 's'} {'is' if n == 1 else 'are'} assumed" if got else "where the sizes in it come from is not written down"
    if rests and close:
        rests += f". Measure first what stands close: {'; '.join(close[:3])}" + (f", and {len(close) - 3} more" if len(close) > 3 else "")
    more = {**({"assumed": got["assumed"] if got else []} if rests else {}), **({"look": close} if rests and close else {})}
    if faults:
        return {**row, "state": "faults", "faults": faults, "says": f"{len(faults)} fault{'' if len(faults) == 1 else 's'}" + (f"; {rests}" if rests else ""), **more}
    return {**row, "state": "not_known", "says": f"clear in the model; {rests}", **more} if rests else row
