"""What a bought board or bare part needs, gives and stands, pin by pin, each figure with the paper it was read from.

    PYTHONPATH=src python -m hardware_splicer.board_facts "MAX3232 DB9 module"

The three worst faults of the designs of 24 Dec 2026 sat on the pins of bought boards: 5 V sent into a pin for 3.6 V, a cable that joined output to output, a
motor driver whose current nobody said how to set. HS's wiring check could have seen the first two, but somebody had to look up and type in what every pin does,
and that lookup is where the faults were. ``data/board_facts.json`` holds it once: supply, pins, levels, currents, what has to stand beside the board, what
somebody has to set, and what sellers' copies do differently, with the cheap test.

``board_wiring`` holds a design to it. ``part_limits`` takes the ``limits`` of an entry for the check of a bare chip in a schematic, and ``signal_match`` answers
from here for a part it does not know. What is not here is "not known", never "fine".
"""
from __future__ import annotations

import functools
import json
import re
import sys
from pathlib import Path
from typing import Any

SCHEMA = "hardware_splicer.board_facts.v1"
BOUNDARY = "Figures from data sheets and makers' pages for parts of this name. A copy can differ; where it is known how, the test is given. Nothing here was measured on the part in your hand."
# a line that only goes with the part: its case, cable, book, a shield that sits on it
_GOES_WITH = re.compile(r"\b(?:cables?|cases?|enclosures?|box|holders?|brackets?|mounts?|screws?|standoffs?|heat ?sinks?|books?|shields?|expansion|breakout for|adapters? for|sockets? for|stickers?|leads?|plates?|filament|drill|perf ?board|resistors?|capacitors?"
                        r"|kits?|programmer for|bootloader)\b|擴展|扩展|外殼|外壳|線材|线材|支架|散熱片|散热片", re.I)
_NOT_KNOWN = "HS does not know what the pins of {what} do. Take its maker's data sheet, or for a board without a maker the seller's page; before you wire it, power it alone and meter each pin against GND. The nearest it does know: {near}"
_SAYS = {"power_in": "is fed", "power_out": "gives a supply", "power_io": "gives a supply, or is fed", "ground": "ground", "in": "listens", "out": "sends", "io": "sends or listens, as the program says", "open_drain": "pulls to ground or lets go",
         "analog_out": "gives a voltage that follows the quantity", "analog_in": "takes a voltage", "contact": "a contact", "load": "for the load", "load_coil": "a coil, driven through a transistor", "other": ""}


@functools.lru_cache(maxsize=1)
def library() -> list[dict[str, Any]]:
    return json.loads((Path(__file__).with_name("data") / "board_facts.json").read_text(encoding="utf-8"))["parts"]


@functools.lru_cache(maxsize=1)
def _patterns() -> list[tuple[re.Pattern[str], dict[str, Any]]]:
    return [(re.compile(rf"(?<![A-Za-z0-9])(?:{p['names']})", re.I), p) for p in library()]


def _found(text: str) -> tuple[re.Match[str], dict[str, Any]] | None:
    """The entry a text names first; of two at the same place the longer name, then the earlier entry."""
    hits = [(m.start(), -len(m[0]), i, m, p) for i, (rx, p) in enumerate(_patterns()) if (m := rx.search(text))]
    return min(hits, key=lambda h: h[:3])[3:] if hits else None  # type: ignore[return-value]


def find(text: str) -> dict[str, Any] | None:
    got = _found(text or "")
    return got[1] if got else None


def of_line(line: dict[str, Any]) -> dict[str, Any] | None:
    """The entry a line of a parts list is, or None: a cable for a Nano is no Nano."""
    number = str(line.get("part_number") or "")
    item = str(line.get("item") or line.get("part") or line.get("name") or line.get("description") or "")
    head = re.split(r"[;(]| (?:for|to|with|from|across|that|which|under|beside|against) ", item)[0]
    if _GOES_WITH.search(head) and not find(number):
        return None
    if number and (hit := find(number)):
        return hit
    got = _found(item)
    return got[1] if got and (got[0].start() < len(head) or got[0].start() < 40) else None


def pin(entry: dict[str, Any], words: str, bare: bool = True) -> tuple[dict[str, Any], str] | None:
    """(the pin a wiring table means, the name to say it by), from words such as "D7", "GPIO 9 (TX)", "RS+". ``bare``: a number alone is a controller's pin."""
    text = " ".join(re.sub(r"[`'\"“”*_]", " ", words).split())
    best: tuple[int, int, dict[str, Any], str] | None = None
    for p in entry["pins"]:
        for name in [p["name"], *p.get("aka", [])]:
            m = re.search(rf"(?<![A-Za-z0-9+/-])(?:{re.escape(name.replace('_', ' '))})" + (r"[ _-]?(\d{1,2})(?![\d.])(?! ?(?:V\b|k\b|mm|ohm))" if p.get("number") else r"(?![A-Za-z0-9+])" if name[-1] not in "+-" else ""), text, re.I)
            if m and (best is None or (len(m[0]), -m.start()) > best[:2]):
                best = (len(m[0]), -m.start(), p, f"{name.upper() if len(name) > 1 else name}{m[1]}" if p.get("number") else p["name"])
    if best is None and bare and (m := re.fullmatch(r"\D{0,12}?(\d{1,2})(?!\d)\D*", text)) and (io := next((p for p in entry["pins"] if p.get("number")), None)):
        best = (0, 0, io, f"pin {m[1]}")  # a bare number on a controller
    if best is None:
        return None
    got, name = best[2], best[3]
    if got.get("number") and (n := re.search(r"\d+", name)):
        named = next((p for p in entry["pins"] if p.get("also") == n[0] and not re.match("A", name)), None)
        got = named or got
    return got, name


def evidence(entry: dict[str, Any], by: Any) -> str:
    """Where a figure stands, in one line: the first source, else that it is reasoned."""
    rows = [entry["evidence"][k] for k in (by if isinstance(by, list) else [by]) if k in entry["evidence"]]
    row = next((r for r in rows if r.get("url")), rows[0] if rows else None)
    if row is None:
        return ""
    return f"{row['url']}{', page ' + str(row['page']) if row.get('page') else ''}: \"{row['quote']}\"" if row.get("url") else f"reasoned, no source: {row['quote']}"


def _range(v: list[float]) -> str:
    return f"{v[0]:g} to {v[1]:g} V"


def _level(v: Any) -> str:
    return f"{v:g} V" if isinstance(v, (int, float)) else f"the voltage at {v.replace('|', ' or ')}"


def pin_in_words(p: dict[str, Any]) -> str:
    """One pin in a line: "ECHO: sends, HIGH is the voltage at VCC"."""
    out = [_SAYS.get(p["dir"], p["dir"])]
    if p.get("needs_v"):
        out.append(f"works on {_range(p['needs_v'])}" + (f", dies above {p['never_v']:g} V" if p.get("never_v") else ""))
    if p.get("makes_v"):
        out.append(f"{p['makes_v']:g} V" + (f", {p['gives_ma'][0]:g} mA" if p.get("gives_ma") else ""))
    if p.get("gives") is not None and p["dir"] not in ("in",):
        out.append(f"HIGH is {_level(p['gives'])}" + (f", LOW is {p['low_v']:g} V" if p.get("low_v") else ""))
    if p.get("stands"):
        lo, hi = p["stands"]
        out.append(f"stands {lo:g} to {hi:g} V" if isinstance(hi, (int, float)) else f"stands no more than {hi.replace('+', ' + ').replace('*', ' x ')} V")
    if p.get("high_from"):
        out.append(f"reads HIGH from {p['high_from'].replace('*', ' x ') if isinstance(p['high_from'], str) else format(p['high_from'], 'g')} V")
    if p.get("pulled_to"):
        out.append(f"the board pulls it up to {_level(p['pulled_to'])}")
    if p.get("needs_pull_up"):
        out.append(f"needs a pull-up resistor{' of ' + p['pull_up'] if p.get('pull_up') else ''}")
    if p.get("draws_ma"):
        out.append(f"takes up to {p['draws_ma']:g} mA")
    if p.get("draws_ma_each"):
        out.append(f"takes up to {p['draws_ma_each']:g} mA for each piece")
    if p.get("guess"):
        said = {"needs_v": "supply range", "never_v": "limit", "makes_v": "voltage", "gives": "level", "stands": "limit", "high_from": "threshold", "gives_ma": "current", "draws_ma": "current", "draws_ma_each": "current", "sinks_ma": "current"}
        out.append(f"({' and '.join(dict.fromkeys(said[g] for g in p['guess']))}: HS's estimate, no paper gives it)")
    if p.get("must"):
        out.append({"high": "has to be held HIGH", "tied": "has to be joined to GND or to the supply"}[p["must"]])
    return f"{p['name']}{' + a number' if p.get('number') else ''}: " + ", ".join(x for x in out if x)


def card(entry: dict[str, Any]) -> str:
    """What HS knows of one part, to read beside a drawing."""
    lines = [f"{entry['id']}: {entry['what']}", *(f"- {pin_in_words(p)}" for p in entry["pins"] if p["dir"] != "other" or p.get("wire"))]
    lines += [f"- beside it: {n['what']} ({n['why']})" for n in entry.get("needs", [])]
    if s := entry.get("setting"):
        lines.append(f"- somebody has to set {s['what']}, {s['how']}: {s['formula']}")
    lines += [f"- copies differ: {c['differs']}. Test: {c['test']}" for c in entry.get("copies", [])]
    seen = dict.fromkeys(e["url"] for e in entry["evidence"].values() if e.get("url"))
    return "\n".join([*lines, f"- read from: {', '.join(seen)}"])


def _near(text: str) -> list[str]:
    words = {w.lower() for w in re.findall(r"[A-Za-z]{4,}|[A-Za-z]+\d+", text)} - {"board", "module", "with", "sensor", "driver"}
    scored = sorted(((sum(w in f"{p['id']} {p['what']} {' '.join(p.get('called', []))}".lower() for w in words), p["id"]) for p in library()), reverse=True)
    return [i for n, i in scored[:3] if n]


def look_up(query: str) -> dict[str, Any]:
    """What HS knows of a part by its name, or that it does not, with where to look instead."""
    entry = find(query)
    if entry is None:
        near = _near(query)
        return {"found": False, "says": "Not known. " + _NOT_KNOWN.format(what=query.strip() or "that", near=", ".join(near) if near else "nothing like it"), "near": near}
    return {"found": True, "id": entry["id"], "what": entry["what"], "says": f"{entry['what']}: {len(entry['pins'])} pins known", "card": card(entry),
            **{k: entry[k] for k in ("pins", "needs", "setting", "copies", "evidence") if entry.get(k)}, "claim_boundary": BOUNDARY}


def limits() -> list[dict[str, Any]]:
    """The entries as ``part_limits`` holds them: the figures of the bare chip, one source each."""
    out = []
    for p in library():
        if own := p.get("limits"):
            e = p["evidence"][own["by"]]
            out.append({"id": p["id"].removesuffix("-BOARD").removesuffix("-MODULE"), **{k: v for k, v in own.items() if k != "by"}, "source": {"url": e.get("url", "board_facts.json"), "quote": e["quote"]}})
    return out


def main(argv: list[str] | None = None) -> int:
    args = sys.argv[1:] if argv is None else argv
    if not args:
        print(__doc__, file=sys.stderr)
        return 2
    got = look_up(" ".join(args))
    print(got["card"] if got["found"] else got["says"])
    return 0 if got["found"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
