"""Do the design's papers and its data say the same? Figures to measure, pins, and sums.

``machine.json`` is what HS tests; ``assembly.md`` and ``test_procedure.md`` are what a person follows. They are written by hand, one after
the other, and drift apart: a limit is mended in one and not in the other, a pin moves, a line is added and the total stays. Nothing here
judges whether a figure is right, only whether it stands in both places. What the words leave unclear is told as unclear, not as a fault.
"""
from __future__ import annotations

import re
from pathlib import Path
from typing import Any

from .suite_failure import Failure, failure

PAPERS = ("assembly.md", "test_procedure.md")
_NUMBER = re.compile(r"(?<![\w.])-?\d+(?:,\d{3})*(?:\.\d+)?(?![\w]*\d)")
_IDLE = set("a an the of to in on for from with and or is are it its by at as no not less plus under over each any other than that this when while every all your".split())
_PIN_LINE = re.compile(r"\bpins?\b", re.I)
_TOTAL = re.compile(r"\b(?:in all|altogether|total|the parts (?:come|add up|cost)|parts cost|sum)\b", re.I)


_THOUSANDS = re.compile(r"(\d+(?:\.\d+)?)\s?(k|M)(?=\s?(?:ohm|Ω|Hz|\b))")
NO_LIMIT = 1e6       # "from 100 kohm up": an upper figure like this stands for none


def _numbers(text: str) -> set[float]:
    """The figures in a text; "100 k" also as 100000."""
    out = {float(m.group(0).replace(",", "")) for m in _NUMBER.finditer(text)}
    return out | {round(float(m.group(1)) * (1e3 if m.group(2) == "k" else 1e6), 6) for m in _THOUSANDS.finditer(text)}


def _words(text: str) -> set[str]:
    return {w.rstrip("s") for w in re.findall(r"[a-z]{3,}", text.lower())} - _IDLE


def _alike(what: str, text: str) -> float:
    mine = _words(what)
    return len(mine & _words(text)) / len(mine) if mine else 0.0


def _rows(text: str) -> list[list[str]]:
    """The cells of every table row that is not a heading or its rule."""
    out, lines = [], text.splitlines()
    for i, line in enumerate(lines):
        if line.lstrip().startswith("|") and not re.fullmatch(r"[\s|:-]+", line) and not (i + 1 < len(lines) and re.fullmatch(r"\s*\|[\s|:-]+", lines[i + 1])):
            out.append([c.strip() for c in line.strip().strip("|").split("|")])
    return out


def measures(bom: list[Any]) -> list[dict[str, Any]]:
    """Every figure the design has a person measure: {part, what, unit, low, high}."""
    num = lambda v: isinstance(v, (int, float)) and not isinstance(v, bool)  # noqa: E731
    return [{"part": str(line.get("part_number") or line.get("item") or "?"), "what": str(m["what"]), "unit": str(m.get("unit") or ""), "low": float(m["works_from"]), "high": float(m["works_to"])}
            for line in bom if isinstance(line, dict) for m in (line.get("measure") if isinstance(line.get("measure"), list) else [])
            if isinstance(m, dict) and m.get("what") and num(m.get("works_from")) and num(m.get("works_to"))]


def _compare_measures(bom: list[Any], text: str) -> tuple[list[Failure], list[str]]:
    at = "design/test_procedure.md"
    want, rows, fails, unsure = measures(bom), _rows(text), [], []
    pieces = [" | ".join(r) for r in rows] + [p for p in re.split(r"\n\s*\n|\n(?=\s*(?:[-*]|\d+[.)])\s)", text) if not p.lstrip().startswith("|")]
    used: set[int] = set()
    for m in want:
        span = f"{m['low']:g} to {m['high']:g} {m['unit']}".rstrip()
        limits = {m["low"]} if m["high"] >= NO_LIMIT else {m["low"], m["high"]}
        near_words = f"{m['what']} {m['part']}"  # the same limits, and a word in common: people do not write a thing twice in the same words
        good = [i for i, p in enumerate(pieces) if limits <= _numbers(p) and _words(near_words) & _words(p)]
        if good:
            used.add(max(good, key=lambda i: _alike(m["what"], pieces[i])))
            continue
        near = max(range(len(pieces)), key=lambda i: _alike(m["what"], pieces[i]), default=None)
        if near is not None and _alike(m["what"], pieces[near]) >= 0.6:
            used.add(near)
            said = sorted(_numbers(pieces[near]))
            fails.append(failure(f"guide: {m['part']}, {m['what']}: machine.json works from {span}, and the guide's line for it gives {', '.join(f'{n:g}' for n in said[:6]) or 'no figure'}", at=f"{at}, or design/machine.json bom {m['part']} measure",
                                 passes="both give the same limits"))
        else:
            fails.append(failure(f"guide: {m['part']}, {m['what']} ({span}) is to be measured, and the guide does not say so", at=at, passes="the guide has a line for it with the same limits"))
    for i, r in enumerate(rows):  # a table of limits in the guide: what is measured, how, from, to
        if i in used or len(r) < 3 or not all(len(_numbers(c)) == 1 for c in r[-2:]) or any(re.search(r"\bpin|->|→", c) for c in r):
            continue
        low, high = (min(_numbers(c)) for c in r[-2:])
        if low < high and not any({m["low"], m["high"]} == {low, high} and _alike(m["what"], r[0]) >= 0.3 for m in want):
            fails.append(failure(f"guide: the guide has \"{r[0][:90]}\" measured, {low:g} to {high:g}, and no part in machine.json has that figure under `measure`", at="design/machine.json bom, or " + at, passes="the figure stands in both"))
    return fails, unsure


def _compare_pins(mj: dict[str, Any], text: str) -> list[Failure]:
    """Each pin the design binds has to come up in the wiring a person follows. Pin 13 is the lamp on the board itself, which nobody wires."""
    fn = mj.get("function") if isinstance(mj.get("function"), dict) else {}
    bound = (fn.get("behaviour") or {}).get("signals") if isinstance(fn.get("behaviour"), dict) else None
    lines = [line for line in text.splitlines() if _PIN_LINE.search(line) or re.search(r"\b[DA]\d{1,2}\b", line)]
    if not isinstance(bound, dict) or not lines:
        return []
    named = {t.upper().lstrip("D") for line in lines for t in re.findall(r"\b(?:[AD])?\d{1,2}\b", line)}
    out = []
    for name, b in bound.items():
        for pin in [b.get("pin"), *(s.get("pin") for s in b.get("sensors") or [] if isinstance(s, dict))] if isinstance(b, dict) else []:
            if str(pin) != "13" and isinstance(pin, (int, str)) and not isinstance(pin, bool) and str(pin) and str(pin).upper().lstrip("D") not in named:
                out.append(failure(f"guide: {name.replace('_', ' ')} is on pin {pin} in machine.json, and the wiring in assembly.md never names pin {pin}", at="design/assembly.md", passes=f"the wiring says what goes to pin {pin}"))
    return out


def _compare_sums(mj: dict[str, Any], bom: list[Any], papers: dict[str, str]) -> tuple[list[Failure], list[str]]:
    fails, unsure = [], []
    lines = [b for b in bom if isinstance(b, dict)]
    num = lambda v: v if isinstance(v, (int, float)) and not isinstance(v, bool) else None  # noqa: E731
    masses = [num(b.get("mass_g")) for b in lines]
    told = num((mj.get("enclosure") or {}).get("total_mass_g")) if isinstance(mj.get("enclosure"), dict) else None
    if lines and told and all(m is not None for m in masses):
        real = sum(m * (num(b.get("qty")) or 1) for m, b in zip(masses, lines))
        if abs(real - told) > max(1.0, 0.005 * real):
            fails.append(failure(f"guide: the parts' own masses add up to {real:g} g, and enclosure.total_mass_g says {told:g} g", at="design/machine.json", off=f"{abs(real - told):g} g", passes="the total is the sum, or every line that is not in it says so"))
    prices = [num(b.get("unit_price_ntd")) for b in lines]
    if lines and all(p is not None for p in prices):
        real = sum(p * (num(b.get("qty")) or 1) for p, b in zip(prices, lines))
        for name, text in papers.items():
            for sentence in re.split(r"(?<=[.!?])\s+|\n", text):
                said = [float(v.replace(",", "")) for v in re.findall(r"NT\$\s?(\d[\d,]*(?:\.\d+)?)", sentence)]
                if len(said) == 1 and _TOTAL.search(sentence) and not re.search(r"deliver|shipping|postage|budget|each|a piece", sentence, re.I) and abs(said[0] - real) > 1:
                    fails.append(failure(f"guide: {name} says \"{sentence.strip()[:120]}\", and the prices in machine.json add up to NT${real:,.0f}", at=f"design/{name}", off=f"NT${abs(said[0] - real):,.0f}", passes="the sum of the lines"))
    return fails, unsure


def check(design: Path, mj: dict[str, Any], bom: list[Any]) -> tuple[list[Failure], list[str]]:
    """(what the papers and the data say differently, what could not be compared)."""
    papers = {n: (design / n).read_text(encoding="utf-8", errors="replace") for n in PAPERS if (design / n).is_file()}
    fails, unsure = _compare_sums(mj, bom, papers)
    if "test_procedure.md" in papers:
        more, tell = _compare_measures(bom, papers["test_procedure.md"])
        fails, unsure = fails + more, unsure + tell
    if "assembly.md" in papers:
        fails += _compare_pins(mj, papers["assembly.md"])
        if not _PIN_LINE.search(papers["assembly.md"]) and isinstance(mj.get("controller"), dict):
            unsure.append("guide: assembly.md names no pins, so HS cannot hold its wiring against machine.json")
    return fails, unsure
