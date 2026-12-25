"""Is a design wired so that no pin gets what it does not stand? From its parts list and its connections, with the figures from ``board_facts``.

    PYTHONPATH=src python -m hardware_splicer.board_wiring DESIGN FOLDER

Nobody types a pin's voltage. A connection is ``{"from": "ESP32-S3 GPIO9", "to": "MAX3232 RX"}``, with ``"through": "1 k"`` where a resistor stands in the line;
a design has them as ``connections`` in machine.json or project.json, in wiring.csv, or as a table with the columns From and To in its guide. An end HS does not know
(a terminal, a splice, a resistor's leg) still joins what hangs on it. What is looked for:

* a level too high for the pin it reaches (or below ground, as RS-232 has it), by an output, by a pull-up, by a supply;
* two outputs on one wire; a pin that only pulls down and nothing that pulls it up; a pin that has to be held and hangs loose;
* two boards that talk and share no ground; more current than a pin or a supply pin gives; a transistor's base straight on a pin; a coil without a diode;
* a value somebody has to set, a stepper driver's current above all, and nobody said what.

``wrong`` is what the makers' figures rule out. ``ask`` is what they leave open, with the cheap test. A part HS does not know is named as unknown and never passed.
A design may bring facts of its own part: ``"pins": [{"name": "3", "dir": "out", "gives": 9, "low_v": -9, "basis": "maker's guide, page 82"}]`` on its line.
"""
from __future__ import annotations

import json
import re
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from . import board_facts as bf
from .suite_failure import Failure, failure

BOUNDARY = "Holds the written connections to makers' figures for parts of these names. It does not see how the thing is really wired, and a seller's copy can differ."
FORM = "\"connections\": [{\"from\": \"<part> <pin>\", \"to\": \"<part> <pin>\", \"through\": \"1 k\"}] in design/machine.json, or a table with the columns From and To in the guide"
_TICKS = re.compile(r"[`*'\"“”]")
_GROUND = re.compile(r"^(?:common |main |signal |power )?(?:GND|0 ?V|ground|gnd)(?: (?:wire|bus|rail|line|plane|strip)\b.*)?$", re.I)
_RAIL = re.compile(r"^(?:the )?\+?(?:(\d+(?:\.\d+)?) ?V(?:DC)?|(\d)V(\d))(?: ?(?:rail|bus|supply|line|wire|strip|\+|plus)\b.*)?$", re.I)
_RAIL_IN = re.compile(r"\+?(?:(\d+(?:\.\d+)?) ?V(?:DC)?|(\d)V(\d))\b", re.I)
_OHMS = re.compile(r"(?<![\w.])(\d+(?:\.\d+)?) ?(k|M|ohm|Ω|R)(?![A-Za-z])\w*", re.I)
_FEED = re.compile(r"^\+?(\d+(?:\.\d+)?) ?V(?:DC)? (?:adapter|adaptor|charger|supply|battery|power|PSU|USB)\b", re.I)
_MINUS = re.compile(r"\bGND\b|minus|negative|sleeve|(?:^|\s)-$|\bN\b|\bblack\b", re.I)
_BOARDLIKE = re.compile(r"\b(?:modules?|boards?|drivers?|sensors?|breakout|IC|controller|amplifier|receiver)\b|模組|模块|感測|传感", re.I)
_BLOCK = re.compile(r"^(W(?:AGO)? ?\d+)[.:-]\d+$", re.I)      # the holes of one splice connector: W5.1, W5.2
_SEVERAL = re.compile(r"^(.*?)((?:[A-Z]{0,4}[_-]?\d+)(?:(?:, ?(?:and )?| and )[A-Z]{0,4}[_-]?\d+)+)$", re.I)
_CHAIN = re.compile(r"\s*(?:->|→)\s*(?![^(]*\))")
_LIST = re.compile(r"\s*(?:[,;]|&| and )\s*(?![^(]*\))")
_LEG = re.compile(r"[,;]?\s*\b(?:top|bottom|one|other|near|far|either|end|leg|lead|side|the|1|2)\b", re.I)
_THROUGH = re.compile(r"^(?P<r>[^,;]*?\d ?(?:k|ohm|Ω|R)\b[^,;]*?)[,;]? then (?P<to>.+)$", re.I)
_RESISTOR_TO = re.compile(r"^(?:also )?(?:an? |the )?(?P<r>\d+(?:\.\d+)? ?(?:k|ohm|Ω|R)\w*(?: resistor)?) to (?P<to>.+)$", re.I)
_DIODE = re.compile(r"\bdiodes?\b|1N400\d|1N58\d\d|1N4148|\bSS[1-5]4\b|SR5?\d{2}|SMBJ|二極體|二极管", re.I)
_COIL = re.compile(r"\b(?:motors?|pumps?|solenoids?|electromagnets?|relays?|(?:solenoid|electric|water|air) valves?|door locks?)\b|馬達|马达|水泵|電磁|电磁|繼電器|继电器", re.I)
_NO_COIL = re.compile(r"\b(?:driver|module|board|bracket|mount|pulley|coupler|coupling|screws?|cable|holder|gear|plate|socket|shield|set|servo|brushless|BLDC)\b", re.I)
_SENDS, _LISTENS = {"out", "analog_out"}, {"in", "analog_in"}
_RESISTOR = re.compile(r"resistor|電阻|电阻|passives|\bohm\b", re.I)


@dataclass
class Part:
    key: str
    who: str
    entry: dict[str, Any]
    line: dict[str, Any]
    at: dict[str, int] = field(default_factory=dict)      # pin name as written -> node
    facts: dict[str, dict[str, Any]] = field(default_factory=dict)


@dataclass
class Net:
    pins: list[tuple[Part, str, dict[str, Any]]] = field(default_factory=list)
    words: list[str] = field(default_factory=list)
    volts: list[tuple[float, str]] = field(default_factory=list)      # what the design's own words, or a source, put on it
    ground: bool = False
    pulls: list[tuple[float, str, float | None]] = field(default_factory=list)  # (volts, words, ohms) of resistors to a supply
    downs: list[float | None] = field(default_factory=list)                     # ohms of those to ground

    def rests_at(self, volts: float, ohms: float | None) -> float | None:
        """Where a pull-up leaves the wire: lower with a resistor to ground on it, None where that cannot be worked out."""
        if not self.downs:
            return volts
        if ohms is None or None in self.downs:
            return None
        low = 1 / sum(1 / d for d in self.downs if d)
        return volts * low / (low + ohms)


def _text(line: dict[str, Any]) -> str:
    return " ".join(str(line.get(k) or "") for k in ("part_number", "item", "part", "name", "description", "note", "ref"))


def _title(line: dict[str, Any]) -> str:
    return str(line.get("part_number") or line.get("item") or line.get("name") or "a part")


def _clean(words: Any) -> str:
    return " ".join(_TICKS.sub("", str(words or "")).replace("\u2212", "-").split())


def _rail(words: str) -> float | None:
    m = _RAIL.match(words)
    return None if not m else float(m[1]) if m[1] else float(f"{m[2]}.{m[3]}")


def _ohms(words: str) -> float | None:
    m = _OHMS.search(words)
    return float(m[1]) * {"k": 1e3, "m": 1e6}.get(m[2].lower(), 1.0) if m else None


def _own(line: dict[str, Any]) -> dict[str, Any] | None:
    """The facts a design writes on its own line, marked as its own words."""
    pair = lambda p: {**p, "needs_v": [p["needs_v"]] * 2} if isinstance(p.get("needs_v"), (int, float)) and not isinstance(p.get("needs_v"), bool) else p  # noqa: E731 - one figure is a range of one
    pins = [{"by": "own", "aka": [], **pair(p), "name": str(p["name"])} for p in line.get("pins") or [] if isinstance(p, dict) and p.get("name") and p.get("dir")] if isinstance(line.get("pins"), list) else []
    if not pins:
        return None
    basis = next((str(p["basis"]) for p in pins if p.get("basis")), "")
    return {"id": str(line.get("part_number") or line.get("item") or line.get("name")), "what": "a part the design describes itself", "form": "own", "pins": pins,
            "evidence": {"own": {"kind": "the design's own words", "quote": basis or "the design gives no basis"}}}


# What a part's one supply pin is called where its reader gave no name. "IN" is not among them: IN+ and IN- of a current sensor are no supply, and IN- of a converter is its ground.
_ANY_SUPPLY = ["VCC", "VDD", "V+", "VS", "VIN"]


def _by_facts(line: dict[str, Any]) -> dict[str, Any] | None:
    """The supply pins of a bought part that no library of HS describes, from lines quoted out of its maker's sheet (``part_facts``). What only a shop's list says is left out."""
    from . import part_facts

    if not line.get("part_number"):
        return None
    got = {w: a["judge"] for w, a in part_facts.answers({"value": str(line["part_number"])}).items() if a["judge"] and a["judge"]["sure"] == "quoted"}
    pins, evidence = [], {}
    for what, top in got.items():
        kind, _, pin = what.partition("@")
        if kind not in ("supply", "input") or not pin and any(w.startswith("supply@") for w in got):
            continue
        tail = f"@{pin}" if pin else ""
        least, dies = got.get(f"supply_least{tail}"), got.get(f"supply_abs{tail}")
        key = f"s{len(evidence)}"
        evidence[key] = {"kind": "data sheet", "url": top["source"]["url"], "quote": top["source"]["quote"]}
        pins.append({"name": pin or _ANY_SUPPLY[0], "aka": [] if pin else _ANY_SUPPLY[1:], "dir": "power_in", "needs_v": [least["value"] if least else 0.0, top["value"]], **({"never_v": dies["value"]} if dies else {}), "by": [key]})
    if not pins:
        return None
    pins.append({"name": "GND", "aka": ["VSS", "ground"], "dir": "ground", "by": [next(iter(evidence))]})
    pins.append({"name": "VIN-", "aka": ["IN-", "VS-", "VCC-", "V-"], "dir": "not judged", "by": [next(iter(evidence))]})  # the longer name wins, so that none of these is taken for the supply
    return {"id": str(line["part_number"]), "what": "a part whose maker's sheet was read", "form": "facts", "pins": pins, "evidence": evidence}


def known(bom: Any) -> list[tuple[dict[str, Any], dict[str, Any]]]:
    """(line, entry) of every line HS has pins for."""
    return [(b, e) for b in bom or [] if isinstance(b, dict) and (e := b.get("_entry") or _own(b) or bf.of_line(b) or _by_facts(b))]


def _makes(line: dict[str, Any], entry: dict[str, Any], words: str = "") -> float | None:
    """The volts a converter is set to, by its line: "set to 5.00 V", "12 V to 5 V", what it feeds."""
    for r in line.get("feeds") if isinstance(line.get("feeds"), list) else [line.get("feeds")]:
        if isinstance(r, dict) and (m := _RAIL_IN.search(str(r.get("rail")))):
            return float(m[1]) if m[1] else float(f"{m[2]}.{m[3]}")
    text = _text(line)
    m = re.search(r"\bset (?:to|at|for) (\d+(?:\.\d+)?) ?V", text, re.I) or re.search(r"\d ?V\s*(?:to|轉|转|->|→|降|升)\s*(\d+(?:\.\d+)?) ?V", text, re.I) or re.search(r"(?<![\d.])(\d+(?:\.\d+)?) ?V out", text, re.I)
    return float(m[1]) if m else None


def _ends(words: str) -> list[str]:
    """The ends one cell names: "gate; EARTH", "Pro Micro pins 4, 5, 6, 7"."""
    if ";" in words:
        return words.split(";")
    m = _SEVERAL.match(_clean(words))
    return [f"{m[1]}{n}" for n in re.split(r", ?(?:and )?| and ", m[2])] if m else [words]


class Wiring:
    """The connections as nets, each end resolved to a known pin where HS can."""

    def __init__(self, bom: Any, connections: list[dict[str, Any]]):
        self.known = known(bom)
        self.bom = [b for b in bom or [] if isinstance(b, dict)]
        self.parts: dict[str, Part] = {}
        self.up: list[int] = []
        self.name: list[str] = []
        self.pin: list[tuple[Part, str, dict[str, Any]] | None] = []
        self.opaque: dict[str, int] = {}
        self.series: list[tuple[int, int, str]] = []
        self.unknown_pins: list[str] = []
        self.links = 0
        self.rows: list[tuple[int, int]] = []
        self.cells: list[str] = []
        for c in connections:
            if not isinstance(c, dict):
                continue
            a, b = str(c.get("from") or ""), str(c.get("to") or "")
            self.cells += [_clean(a), _clean(b)]
            left, right = _ends(a), _ends(b)
            for x, y in zip(left, right) if len(left) == len(right) else [(a, b)]:
                self._row(x, y, c)
        self.nets = self._nets()

    # -- nodes
    def _node(self, name: str, pin: tuple[Part, str, dict[str, Any]] | None = None) -> int:
        self.up.append(len(self.up))
        self.name.append(name)
        self.pin.append(pin)
        return len(self.up) - 1

    def root(self, i: int) -> int:
        while self.up[i] != i:
            i = self.up[i]
        return i

    def _match(self, text: str) -> tuple[str, dict[str, Any], dict[str, Any], str] | None:
        """(where the part's name stands, its line, its entry, the text without it)."""
        best = None
        for line, entry in self.known:
            number, called = str(line.get("part_number") or line.get("name") or line.get("item") or ""), [str(line[k]) for k in ("ref", "called") if line.get(k)]
            ways = [re.escape(w) for w in [*called, number] if len(w) > 1] + ([entry["names"]] if entry.get("names") else [])
            ways += [re.escape(w) + r"\b" for w in entry.get("called", []) if sum(w in e.get("called", []) for _, e in self.known) == 1]
            for w in ways:
                m = re.search(rf"(?<![A-Za-z0-9])(?:{w})", text, re.I)
                if m and (best is None or (m.start(), -len(m[0])) < best[0]):
                    best = ((m.start(), -len(m[0])), m, line, entry)
        if best is None:
            return None
        _, m, line, entry = best
        rest = text[:m.start()] + " " + text[m.end():]
        if bf.pin(entry, rest) is None and bf.pin(entry, text, bare=False) is not None:
            rest = text
        return m[0], line, entry, rest

    def _end(self, words: str) -> int:
        text = _clean(words)
        if self.known and not _GROUND.match(text) and _rail(text) is None and (hit := self._match(text)):
            name, line, entry, rest = hit
            got = bf.pin(entry, rest)
            many = (line.get("qty") or 1) not in (1, "1", 1.0)
            pin_words = re.compile("|".join(sorted((re.escape(n) for n in ([got[1], got[0]["name"], *got[0].get("aka", [])] if got else [])), key=len, reverse=True)) or r"$^", re.I)
            label = re.sub(r"[^\w]+", " ", pin_words.sub(" ", re.sub(r"\(.*?\)", " ", rest), count=1)).strip().lower() if many else ""
            key = f"{id(line)}:{label}"
            if key not in self.parts:
                shown = str(line.get("part_number") or name)
                self.parts[key] = Part(key, f"{shown} ({label})" if label else shown, entry, line)
            part = self.parts[key]
            if got is None:
                self.unknown_pins.append(f"{part.who}: \"{text}\"")
                return self.opaque.setdefault(text.lower(), len(self.up)) if text.lower() in self.opaque else self._remember(text)
            fact, said = got
            if said not in part.at:
                part.at[said], part.facts[said] = self._node(f"{part.who} {said}", (part, said, fact)), fact
            return part.at[said]
        return self.opaque[text.lower()] if text.lower() in self.opaque else self._remember(text)

    def _remember(self, text: str) -> int:
        self.opaque[text.lower()] = i = self._node(text)
        return i

    def _row(self, a: str, b: str, c: dict[str, Any]) -> None:
        """One row of a table: a chain ("fuse -> diode -> driver VM") is several wires in a row, a list of pins ("driver VM & converter IN+") several from one point."""
        chain = [*(p for p in _CHAIN.split(a)), *(p for p in _CHAIN.split(b))]
        if len(chain) == 2:
            for one, other in ((a, b), (b, a)):
                named = [p for p in _LIST.split(_clean(one)) if p.strip()] if not re.search(r"\b(?:then|to)\b", one) else []
                known_ends = [p for p in named if (hit := self._match(p)) and bf.pin(hit[2], hit[3])]
                if len(known_ends) > 1 or len(named) > 2 and known_ends:
                    for p in known_ends:
                        self._row(p, other, c)
                    return
            self._join(a, b, c)
            return
        last, by = chain[0], ""
        for piece in chain[1:]:
            if re.match(r"\W*\d+(?:\.\d+)? ?(?:k|M|ohm|Ω|R)", _clean(piece), re.I) and piece is not chain[-1]:
                by = _clean(piece)
                continue
            self._row(last, piece, {**c, **({"through": by} if by else {})})
            last, by = piece, ""

    def _join(self, a: str, b: str, c: dict[str, Any]) -> None:
        a, b, by = (re.split(r"[,;] (?:its |the )?other\b", _clean(x))[0] for x in (a, b, c.get("through") or c.get("via")))
        for one, other in ((a, b), (b, a)):  # "47 ohm resistor, then + of the beeper; - of the beeper to GND" is two connections
            first, _, more = one.partition("; ")
            if more:
                if m := re.match(r"^(.+?) to (.+)$", more):
                    self._join(m[1], m[2], {})
                a, b = (first, other) if one is a else (other, first)
        for one, other in ((a, b), (b, a)):
            if not by and (m := _THROUGH.match(one) or _RESISTOR_TO.match(one)):
                a, b, by = m["to"], other, m["r"]
                break
        if not a or not b:
            return
        self.links += 1
        i, j = self._end(a), self._end(b)
        self.rows.append((i, j))
        if by:
            self.series.append((i, j, by))
        else:
            self.up[self.root(i)] = self.root(j)
        if (net := _clean(c.get("net"))) and (_GROUND.match(net) or _rail(net) is not None):
            k = self.opaque[net.lower()] if net.lower() in self.opaque else self._remember(net)
            self.up[self.root(k)] = self.root(i)

    # -- nets
    def _nets(self) -> dict[int, Net]:
        grounds = [i for i, n in enumerate(self.name) if self.pin[i] is None and _GROUND.match(n)]
        for g in grounds[1:]:
            self.up[self.root(g)] = self.root(grounds[0])
        blocks: dict[str, int] = {}
        for i, n in enumerate(self.name):
            if self.pin[i] is None and (m := _BLOCK.match(n)):
                self.up[self.root(i)] = self.root(blocks.setdefault(m[1].lower(), i))
        rails: dict[float, int] = {}
        for i, n in enumerate(self.name):
            if self.pin[i] is None and (v := _rail(n)) is not None and v > 0:
                self.up[self.root(i)] = self.root(rails.setdefault(v, i))
        nets: dict[int, Net] = {}
        legs: dict[str, set[int]] = {}
        for i, name in enumerate(self.name):
            net = nets.setdefault(self.root(i), Net())
            if hit := self.pin[i]:
                net.pins.append(hit)
                net.ground = net.ground or hit[2]["dir"] == "ground" and not hit[2].get("isolated")
                continue
            net.words.append(name)
            net.ground = net.ground or bool(_GROUND.match(name))
            if (v := _rail(name)) is not None and v > 0:
                net.volts.append((v, f"\"{name}\" in the wiring"))
            elif m := re.search(rf"{_OHMS.pattern}[^,;]*? to (?:the )?{_RAIL_IN.pattern}", name, re.I):  # "node A: 10k to 5 V"
                net.pulls.append((float(m[3]) if m[3] else float(f"{m[4]}.{m[5]}"), name, _ohms(name)))
            elif re.search(rf"{_OHMS.pattern}[^,;]*? to (?:the )?(?:GND|ground|0 ?V)\b", name, re.I):
                net.downs.append(_ohms(name))
            elif (m := _FEED.match(name)) and not _MINUS.search(name):
                net.volts.append((float(m[1]), f"\"{name}\" in the wiring"))
            if re.match(r"R\d", name) or _OHMS.search(name):
                legs.setdefault(re.sub(r"\W+", " ", _LEG.sub("", name)).strip().lower(), set()).add(self.root(i))
            for line in self.bom:
                number = str(line.get("part_number") or "")
                if len(number) > 3 and number.lower() in name.lower() and not line.get("_entry") and not bf.of_line(line) and (volts := self._source(line, name)) is not None:
                    net.volts.append((volts, f"{number} gives it"))
        for net in nets.values():
            for part, _, fact in net.pins:
                if fact["dir"] == "power_out" and (v := fact.get("makes_v") or _makes(part.line, part.entry)):
                    net.volts.append((float(v), f"{part.who} makes it"))
        for net in nets.values():  # a board that feeds itself, where nothing else does
            if not net.volts:
                net.volts += [(float(f["makes_v"]), f"{p.who} makes it") for p, _, f in net.pins if f["dir"] == "power_io" and f.get("makes_v")][:1]
        pairs = [(a, b, by) for by, where in legs.items() if len(where) == 2 for a, b in [sorted(where)]] + [(self.root(i), self.root(j), by) for i, j, by in self.series]
        for a, b, by in pairs:
            for x, y in ((nets[a], nets[b]), (nets[b], nets[a])):
                if x.volts or x.ground:
                    continue
                if y.ground:
                    x.downs.append(_ohms(by))
                elif y.volts:
                    x.pulls.append((y.volts[0][0], by, _ohms(by)))
        return nets

    @staticmethod
    def _source(line: dict[str, Any], name: str) -> float | None:
        from . import loads_and_supplies as ls

        if ls.is_converter(line) and re.search(r"\bV?OUT\b(?! ?-)", name, re.I):
            return _makes(line, {})
        if not ls.is_source(line) or _MINUS.search(name):
            return None
        got = ls.volts_of(line)
        return got[2] if got else None

    def blind(self) -> int:
        """Connections with no pin at either end that HS has figures for."""
        return sum(self.pin[i] is None and self.pin[j] is None for i, j in self.rows)

    def strangers(self) -> list[str]:
        """Boards of the list that are wired and that HS has no pins for."""
        have = {id(b) for b, _ in self.known}
        out = []
        for line in self.bom:
            number = str(line.get("part_number") or next(iter(re.findall(r"\b(?=\w*[A-Z]{2})(?=\w*\d)[A-Z]\w{4,}\b", _text(line))), ""))
            if id(line) in have or len(number) < 4 or not _BOARDLIKE.search(_text(line)) or re.search(r"\b(?:cable|shield|perf|bracket|enclosure|screws?|switch|button)\b|box", _text(line).split(",")[0], re.I):
                continue
            if any(self.pin[i] is None and number.lower() in n.lower() for i, n in enumerate(self.name)):
                out.append(number)
        return out

    def net_of(self, part: Part, pin_name: str) -> Net | None:
        for said, fact in part.facts.items():
            if fact["name"] == pin_name or pin_name in fact.get("aka", []):
                return self.nets[self.root(part.at[said])]
        return None

    def volts(self, part: Part, rail: str) -> float | None:
        """The voltage at a part's own supply pin; of "VDD|VCC" the first that is wired."""
        rail = next((r for r in rail.split("|") if self.net_of(part, r) is not None), rail.split("|")[-1])
        net = self.net_of(part, rail)
        if net is not None and net.volts:
            return max(v for v, _ in net.volts)
        fact = next((p for p in part.entry["pins"] if p["name"] == rail or rail in p.get("aka", [])), None)
        return float(fact["makes_v"]) if fact and fact.get("makes_v") else None

    def value(self, part: Part, said: Any) -> float | None:
        """A figure of the library: 3.6, "VCC", "VCC+0.3", "0.7*VCC"."""
        if said is None or isinstance(said, (int, float)):
            return said
        m = re.fullmatch(r"(?:(\d*\.?\d+)\*)?(.+?)([+-]\d+(?:\.\d+)?)?", said)
        rail = self.volts(part, m[2]) if m else None
        return None if rail is None else rail * float(m[1] or 1) + float(m[3] or 0)


# ------------------------------------------------------------------------------------------------------------------------ the rules

class _Found:
    def __init__(self) -> None:
        self.rows: list[dict[str, Any]] = []

    def say(self, level: str, rule: str, says: str, *, why: str = "", passes: str = "", parts: list[Part] | None = None, source: str = "", pins: list[tuple[Part, str]] | None = None, gets: float | None = None, stands: float | None = None, unit: str = "V",
            lines: list[dict[str, Any]] | None = None) -> None:
        """``gets`` against ``stands``, in ``unit``: the figure that arrives at the last of ``pins`` and the one its maker allows or asks for."""
        if any(r["says"] == says for r in self.rows):
            return
        test = re.search(r"Test: (.+)$", why)
        at = [{"part": p.who, "line": p.line, "pin": s} for p, s in pins or []] or [{"part": p.who, "line": p.line, "pin": None} for p in parts or []] or [{"part": _title(b), "line": b, "pin": None} for b in lines or []]
        self.rows.append({"level": level, "rule": rule, "says": says, "why": why, "passes_when": passes, "do": passes or (test[1] if test else ""), "at": at, "gets": None if gets is None else round(gets, 2), "stands": None if stands is None else round(stands, 2), "unit": unit if gets is not None or stands is not None else "", "keys": [p.key for p in parts or []], "from": source})


def _name(part: Part, said: str) -> str:
    return f"{part.who} {said}"


def _src(part: Part, fact: dict[str, Any]) -> str:
    return bf.evidence(part.entry, fact["by"])


def _mend(high: float, most: float, sender: Part, rail: Any) -> str:
    fed = sender.entry["pins"] and next((p for p in sender.entry["pins"] if p["name"] == rail and p.get("needs_v")), None)
    if fed and fed["needs_v"][0] <= most and fed["dir"] == "power_in":
        return f"{sender.who} is fed {max(fed['needs_v'][0], min(3.3, most)):g} V, or a level shifter or divider stands between"
    return "a level shifter or a divider (1 k and 2 k) stands between"


def _supplies(w: Wiring, out: _Found) -> None:
    for net in w.nets.values():
        real = [(p, s, f) for p, s, f in net.pins if f["dir"] == "power_out"]
        for part, said, fact in net.pins:
            if fact["dir"] not in ("power_in", "power_io") or not fact.get("needs_v"):
                continue
            if net.ground:
                out.say("wrong", "supply_on_ground", f"{_name(part, said)} is a supply pin, and the wiring joins it to ground", pins=[(part, said)], parts=[part], passes="it is joined to its supply", source=_src(part, fact))
                continue
            given = [(v, by) for v, by in net.volts if not by.startswith(f"{part.who} makes")]
            if not given:
                continue
            v, by = max(given)
            low, high = fact["needs_v"]
            if v > high * 1.02:
                if fact.get("varies_v") and v <= fact["varies_v"]:
                    copy = next((c for c in part.entry.get("copies", []) if fact["name"] in c.get("pins", [])), None)
                    out.say("ask", "supply_too_high", f"does {part.who} stand {v:g} V at {said}?", why=f"{high:g} V is what it takes for sure. {copy['differs'][0].upper() + copy['differs'][1:] if copy else 'Boards differ'}. {'Test: ' + copy['test'] if copy else ''}", pins=[(part, said)], gets=v, stands=high, parts=[part], source=_src(part, fact))
                else:
                    dies = fact.get("never_v")
                    out.say("wrong", "supply_too_high", f"{_name(part, said)} gets {v:g} V ({by}), and it " + (f"never survives more than {dies:g} V" if dies and v > dies else f"is made for {high:g} V at the most"), pins=[(part, said)], gets=v, stands=high, parts=[part], passes=f"it is fed {low:g} to {high:g} V", source=_src(part, fact))
            elif fact.get("sure_from_v") and low * 0.95 <= v < fact["sure_from_v"]:
                copy = next((c for c in part.entry.get("copies", []) if fact["name"] in c.get("pins", [])), None)
                out.say("ask", "supply_too_low", f"is {v:g} V at {_name(part, said)} enough?", why=f"Not on every copy, {fact['sure_from_v']:g} V is" + (f": {copy['differs']}. Test: {copy['test']}" if copy else ""), pins=[(part, said)], gets=v, stands=fact['sure_from_v'], parts=[part], source=_src(part, fact))
            elif v < low * 0.95:
                out.say("wrong", "supply_too_low", f"{_name(part, said)} gets {v:g} V ({by}), and it needs {low:g} V", pins=[(part, said)], gets=v, stands=low, parts=[part], passes=f"it is fed {low:g} to {high:g} V", source=_src(part, fact))
        levels = sorted({round(v, 1) for p, s, f in real if (v := f.get("makes_v") or _makes(p.line, p.entry))})
        if len(levels) > 1 and levels[-1] - levels[0] > 0.6:
            out.say("wrong", "supplies_joined", f"{' and '.join(_name(p, s) for p, s, _ in real)} are joined, and they make {' and '.join(f'{v:g} V' for v in levels)}", pins=[(p, s) for p, s, _ in real], parts=[p for p, _, _ in real], passes="each supply has a wire of its own")
        for part, said, fact in net.pins:
            if fact["dir"] in ("power_out", "power_io") and fact.get("gives_ma") and part.entry.get("form") != "own":
                fed = [(p, f["draws_ma"] * (1 if "draws_ma" in f else 0)) for p, _, f in net.pins if p is not part and f["dir"] in ("power_in", "power_io") and f.get("draws_ma")]
                total = sum(ma for _, ma in fed)
                if total > fact["gives_ma"][1]:
                    guessed = any("draws_ma" in f.get("guess", []) for p, _, f in net.pins if p is not part and f.get("draws_ma")) or "gives_ma" in fact.get("guess", [])
                    out.say("ask" if guessed else "wrong", "supply_current", f"{_name(part, said)} gives {fact['gives_ma'][1]:g} mA, and what hangs on it takes up to {total:g} mA ({', '.join(f'{p.who} {ma:g}' for p, ma in fed)})", pins=[(part, said)], gets=total, stands=fact['gives_ma'][1], unit="mA", parts=[part, *(p for p, _ in fed)], why="Some of these figures are HS's own estimates. A supply of their own, with its ground joined, settles it" if guessed else "", passes="they get a supply of their own, with its ground joined", source=_src(part, fact))


def _signals(w: Wiring, out: _Found, pulled: bool | None) -> None:
    resistors = any(_RESISTOR.search(_text(b)) for b in w.bom)
    for root, net in w.nets.items():
        live = [(p, s, f) for p, s, f in net.pins if f["dir"] in _SENDS | _LISTENS | {"io", "open_drain"} and not f.get("isolated")]
        if not live:
            continue
        senders = [x for x in live if x[2]["dir"] in _SENDS]
        listeners = [x for x in live if x[2]["dir"] in _LISTENS]
        ios = [x for x in live if x[2]["dir"] == "io" and not x[2].get("open_drain") and not x[2].get("shifts")]
        # two outputs
        firm = [x for x in senders if not x[2].get("tri")]
        if len({id(p) for p, _, _ in firm}) > 1 or len(firm) > 1 and len({s for _, s, _ in firm}) > 1:
            who = " and ".join(_name(p, s) for p, s, _ in firm)
            vary = next(((p, f) for p, _, f in firm if f.get("marks_vary")), None)
            if vary:
                copy = next((c for c in vary[0].entry.get("copies", []) if vary[1]["name"] in c.get("pins", [])), None)
                out.say("ask", "outputs_joined", f"do {who} both send?", why=f"By their papers they do, and two outputs on one wire hear nothing and can harm each other: swap the two data wires. Boards of the kind differ, so meter first. {('Test: ' + copy['test']) if copy else ''}", pins=[(p, s) for p, s, _ in firm], parts=[p for p, _, _ in firm], source=_src(*vary))
            else:
                out.say("wrong", "outputs_joined", f"{who} are joined, and both send: one pulls up while the other pulls down", pins=[(p, s) for p, s, _ in firm], parts=[p for p, _, _ in firm], passes="each output goes to an input: TX to RX, both ways round", source=_src(firm[0][0], firm[0][2]))
        # what reaches each pin that listens
        towards = [(s, r) for s in senders for r in [*listeners, *ios, *(x for x in live if x[2]["dir"] in ("io", "open_drain") and x not in ios)] if r[0] is not s[0]]
        towards += [(s, r) for s in ios for r in listeners if r[0] is not s[0]]
        for (ps, ss, fs), (pr, sr, fr) in towards:
            stands = fr.get("stands") or [None, None]
            most = w.value(pr, stands[1])
            if most is None and isinstance(stands[1], str) and pr.entry.get("controller") is None:
                rail = next((p for p in pr.entry["pins"] if p["name"] == re.sub(r"[+*].*|^[\d.]+\*", "", stands[1])), None)
                most = None if rail is None or not rail.get("needs_v") else rail["needs_v"][1] + 0.5
            high = w.value(ps, fs.get("gives")) if fs.get("gives") is not None else None
            by = _src(pr, fr)
            if fs["dir"] == "analog_out" and fs.get("over_v"):
                continue  # it reaches so high only with more current than it is used for; said in its card
            if high is None and isinstance(fs.get("gives"), str) and most is not None and most < 4.4:
                rail = next((p for p in ps.entry["pins"] if p["name"] in fs["gives"].split("|") and p.get("needs_v")), None)
                if rail and rail["needs_v"][1] > most:
                    out.say("ask", "level_too_high", f"on which voltage does {ps.who} run?", why=f"Its {ss} rises to its own supply, and {_name(pr, sr)} takes {most:.3g} V. On 5 V it would be too much; {_mend(5, most, ps, fs['gives'])}", pins=[(ps, ss), (pr, sr)], stands=most, parts=[ps, pr], source=by)
                continue
            if high is not None and most is not None and high > most * 1.02:
                out.say("wrong", "level_too_high", f"{_name(ps, ss)} puts {high:g} V on {_name(pr, sr)}, which stands {most:.3g} V", pins=[(ps, ss), (pr, sr)], gets=high, stands=most, parts=[ps, pr], passes=_mend(high, most, ps, fs.get("gives")), source=by)
                continue
            if fs.get("low_v") is not None and isinstance(stands[0], (int, float)) and fs["low_v"] < stands[0] - 0.1:
                out.say("wrong", "level_below_ground", f"{_name(ps, ss)} swings down to {fs['low_v']:g} V, and {_name(pr, sr)} stands {stands[0]:g} V at the least: RS-232 on a logic pin", pins=[(ps, ss), (pr, sr)], gets=fs['low_v'], stands=stands[0], parts=[ps, pr], passes="an RS-232 board stands between them", source=by)
                continue
            need = w.value(pr, fr.get("high_from"))
            if fr.get("base"):
                if not fs.get("wire"):
                    out.say("wrong", "base_without_resistor", f"{_name(ps, ss)} goes straight to the base of {pr.who}: it is a diode to ground and takes whatever the pin gives", pins=[(ps, ss), (pr, sr)], parts=[ps, pr], passes="about 1 k stands in the line", source=by)
            elif high is not None and need is not None and fs["dir"] != "analog_out" and high < need * 0.98:
                off = fr.get("surely_off_v")
                if off and high <= off:
                    out.say("wrong", "level_too_low", f"{_name(ps, ss)} gives {high:g} V, and {pr.who} may not even begin to switch below {off:g} V; its paper promises it fully on from {need:g} V", pins=[(ps, ss), (pr, sr)], gets=high, stands=need, parts=[ps, pr], passes="a logic-level type (IRLB8721, AO3400A) or a driver before its gate", source=by)
                else:
                    out.say("ask", "level_too_low", f"is {high:g} V enough for {_name(pr, sr)}?", why=f"Its paper promises HIGH{' (fully on)' if off else ''} only from {need:.2g} V. It may work on the bench and fail in the cold or on a long wire" + (": keep the current small, and feel whether it gets warm" if off else ""), pins=[(ps, ss), (pr, sr)], gets=high, stands=need, parts=[ps, pr], source=by)
        # two controllers whose pins could each send
        for i, (pa, sa, fa) in enumerate(ios):
            for pb, sb, fb in ios[i + 1:]:
                if pa is pb:
                    continue
                for (ps, ss, fs), (pr, sr, fr) in (((pa, sa, fa), (pb, sb, fb)), ((pb, sb, fb), (pa, sa, fa))):
                    high, most = w.value(ps, fs.get("gives")), w.value(pr, (fr.get("stands") or [0, None])[1])
                    if high and most and high > most * 1.02:
                        out.say("ask", "level_too_high", f"does {_name(ps, ss)} ever send to {_name(pr, sr)}?", why=f"It gives {high:g} V, and the other stands {most:.3g} V. A level shifter between them settles it", pins=[(ps, ss), (pr, sr)], gets=high, stands=most, parts=[ps, pr], source=_src(pr, fr))
        # what holds the wire up
        pulls = [(w.value(p, f["pulled_to"]), f"{p.who} pulls it up", f) for p, _, f in live if f.get("pulled_to") is not None and (not p.entry.get("controller") or f["dir"] == "io")] + [(net.rests_at(v, ohms), f"{by} pulls it up", {}) for v, by, ohms in net.pulls]
        for v, by, f in pulls:
            for pr, sr, fr in live:
                most = w.value(pr, (fr.get("stands") or [0, None])[1])
                if v is None or most is None or v <= most * 1.02 or f is fr or by.startswith(pr.who + " "):
                    continue
                if f.get("relay_in"):
                    out.say("ask", "level_too_high", f"does the relay board let go at {w.value(pr, fr.get('gives')) or 3.3:g} V from {_name(pr, sr)}?", why=f"Its input rests at {v:g} V through its own lamp. Take the jumper VCC to JD-VCC off, give VCC 3.3 V and JD-VCC 5 V, or put a transistor between", pins=[(pr, sr)], gets=v, stands=most, parts=[pr])
                else:
                    out.say("wrong", "pulled_too_high", f"{by} to {v:g} V, and {_name(pr, sr)} on the same wire stands {most:.3g} V", pins=[(pr, sr)], gets=v, stands=most, parts=[pr], passes=f"it is pulled up to {pr.who}'s own supply, or a level shifter stands between", source=_src(pr, fr))
        for p, s, f in live:
            if not f.get("needs_pull_up") or pulls:
                continue
            if any(x[2]["dir"] == "io" and x[0].entry.get("controller") for x in live) and f["dir"] == "open_drain" and not f.get("pull_up") or pulled:
                continue  # the controller's own weak pull-up will do
            what = f"{_name(p, s)} only pulls down, and nothing in the wiring pulls it up"
            if resistors or f.get("own_high_v"):
                out.say("ask", "no_pull_up", f"what holds {_name(p, s)} up?", why=f"It only pulls to ground, and the wiring shows no resistor to a supply. It wants {f.get('pull_up') or 'about 10 kohm'}, or the controller's own pull-up where the wire is short", pins=[(p, s)], parts=[p], source=_src(p, f))
            else:
                out.say("wrong", "no_pull_up", what + ", nor is there a resistor in the parts list", pins=[(p, s)], parts=[p], passes=f"{f.get('pull_up') or '10 kohm'} from it to the supply of the controller", source=_src(p, f))
        for p, s, f in live:
            if f.get("own_high_v"):
                for pr, sr, fr in ios:
                    most = w.value(pr, (fr.get("stands") or [0, None])[1])
                    if most and f["own_high_v"] > most * 1.02:
                        out.say("ask", "level_too_high", f"at how many volts does {_name(p, s)} rest?", why=f"Its maker measured about {f['own_high_v']:g} V, and {_name(pr, sr)} stands {most:.3g} V. A divider or a level shifter between them settles it", pins=[(p, s), (pr, sr)], gets=f['own_high_v'], stands=most, parts=[p, pr], source=_src(p, f))
        # a load on a signal pin
        for ps, ss, fs in ios + [x for x in senders if x[2].get("gives_ma")]:
            for pr, sr, fr in net.pins:
                if pr is not ps and fr["dir"] == "power_in" and fr.get("draws_ma") and fs.get("gives_ma") and fr["draws_ma"] > fs["gives_ma"][0]:
                    out.say("wrong" if fr["draws_ma"] > fs["gives_ma"][1] else "ask", "pin_current", f"{_name(ps, ss)} feeds {_name(pr, sr)}, which takes up to {fr['draws_ma']:g} mA; the pin gives {fs['gives_ma'][0]:g} mA and never more than {fs['gives_ma'][1]:g}", why="Let the pin switch a transistor", pins=[(ps, ss), (pr, sr)], gets=fr['draws_ma'], stands=fs['gives_ma'][0], unit="mA", parts=[ps, pr], passes="a transistor or a supply pin feeds it", source=_src(ps, fs))
        # pins of the controller that are not free
        for p, s, f in ios:
            n = int(m[0]) if f.get("number") and (m := re.search(r"\d+", s)) else None
            taken = f.get("taken")
            if taken and n in taken["pins"] and (not taken.get("when") or re.search(taken["when"], _text(p.line), re.I)):
                out.say("wrong", "pin_taken", f"{_name(p, s)} is not free: {taken['why']}", pins=[(p, s)], parts=[p], passes="another pin is used", source=bf.evidence(p.entry, taken["by"]))
            if n in (f.get("only_in") or []) and listeners and not senders:
                out.say("wrong", "pin_only_listens", f"{_name(p, s)} can only listen, and it is to drive {_name(listeners[0][0], listeners[0][1])}", pins=[(p, s)], parts=[p], passes="a pin that can send is used", source=_src(p, f))


def _through(w: Wiring, out: _Found) -> None:
    """A resistor in the line does not lower the voltage by itself: that takes a second one to ground."""
    for i, j, words in w.series:
        for a, b in ((w.nets[w.root(i)], w.nets[w.root(j)]), (w.nets[w.root(j)], w.nets[w.root(i)])):
            for ps, ss, fs in a.pins:
                high = w.value(ps, fs.get("gives")) if fs["dir"] in _SENDS else None
                for pr, sr, fr in b.pins if high else []:
                    most = w.value(pr, (fr.get("stands") or [0, None])[1])
                    if fr["dir"] not in _LISTENS | {"io"} or fr.get("series_ok") or most is None or high <= most * 1.02:
                        continue
                    got = b.rests_at(high, _ohms(words))
                    if got is None or got > most * 1.02:
                        out.say("ask" if got is None or not b.downs else "wrong", "level_too_high", f"what lowers the {high:g} V from {_name(ps, ss)} before {_name(pr, sr)}?", why=f"That pin stands {most:.3g} V. {words} in the line alone does not lower it: a divider has a second resistor from the pin to ground"
                                + (f"; as written it leaves {got:.2g} V" if got and b.downs else ""), pins=[(ps, ss), (pr, sr)], gets=got if b.downs else high, stands=most, parts=[ps, pr], passes="1 k in the line and 2 k from the pin to ground", source=_src(pr, fr))


def _grounds(w: Wiring, out: _Found) -> None:
    grounded = lambda p: {w.root(i) for s, i in p.at.items() if p.facts[s]["dir"] == "ground" and not p.facts[s].get("isolated")}  # noqa: E731
    any_ground = any(n.ground for n in w.nets.values())
    asked: list[str] = []
    for net in w.nets.values():
        if net.ground:
            continue
        talk = {p.key: p for p, _, f in net.pins if f["dir"] in _SENDS | _LISTENS | {"io", "open_drain"} and not f.get("isolated") and any(x["dir"] == "ground" for x in p.entry["pins"])}
        both = list(talk.values())
        for a, b in zip(both, both[1:]):
            ga, gb = grounded(a), grounded(b)
            if ga & gb:
                continue
            if not any_ground:
                asked.append(f"{a.who} and {b.who}")
                continue
            loose = [p for p, g in ((a, ga), (b, gb)) if not g]
            if any(re.search(rf"(?:{'|'.join([re.escape(p.who), p.entry.get('names') or '(?!)', *map(re.escape, p.entry.get('called', []))])}).*\\b(?:GND|ground|0 ?V)\\b", cell, re.I) for p in loose for cell in w.cells):
                continue  # named together with ground in words HS could not take apart
            out.say("wrong", "no_common_ground", f"{a.who} and {b.who} share a signal wire and no ground" + (f": GND of {' and of '.join(p.who for p in loose)} is in no connection" if loose else ""), parts=[a, b], passes="their GND pins are joined")
    if asked:
        out.say("ask", "no_common_ground", "where are the grounds joined?", why=f"The wiring names no GND at all, and {'; '.join(dict.fromkeys(asked))} share signal wires. Every board that talks to another needs its GND joined to the other's")


def _loose(w: Wiring, out: _Found) -> None:
    for p in w.parts.values():
        wired = {f["name"] for f in p.facts.values()}
        for f in p.entry["pins"] if len(wired) > 2 else []:
            if f.get("must") and f["name"] not in wired:
                need = next((n for n in p.entry.get("needs", []) if f["name"].split("/")[0] in n["what"] or any(a in n["what"] for a in f.get("aka", []))), None)
                out.say("ask", "pin_left_open", f"what holds {_name(p, f['name'])}?", why=f"No connection names it. {(need['what'] + ': ' + need['why']) if need else 'It has to be held HIGH'}", pins=[(p, f['name'])], parts=[p], source=_src(p, f))
        for c in p.entry.get("copies", []):
            if c.get("matters") and wired & set(c["pins"]) and not any(p.key in r["keys"] and r["rule"] == "outputs_joined" for r in out.rows):
                out.say("ask", "copies_differ", f"which kind of {p.who} is it?", why=f"Copies differ: {c['differs']}. Test: {c['test']}", parts=[p], source=bf.evidence(p.entry, c["by"]))


def _named(entry: dict[str, Any], line: dict[str, Any], words: str) -> bool:
    s = entry["setting"]
    if not s.get("near"):
        return bool(re.search(s["named"], f"{_text(line)}\n{words}", re.I))
    if _makes(line, entry) is not None:
        return True
    called = "|".join([entry["names"], *map(re.escape, entry.get("called", []))])
    return any(re.search(called, x, re.I) and re.search(s["named"], x) or re.search(r"\b(?:turn|set)\b[^.]{0,80}\b(?:screw|OUT\w*|until)\b[^.]{0,80}\d(?:[.,]\d+)? ?V\b", x, re.I) for x in re.split(r"\n|(?<=[.!?]) ", words))


def _settings(bom: Any, words: str, steps: bool, drawn: str, out: _Found) -> None:
    """What somebody has to set, and whether the design says to what."""
    for line, entry in known(bom):
        s = entry.get("setting")
        if not s or _named(entry, line, words):
            continue
        who = str(line.get("part_number") or line.get("item") or line.get("name") or entry["id"])
        amps = next((float(m[1]) for x in re.split(r"\n|\.(?!\d)", f"{words}\n{drawn}") if re.search(r"driver|motor|" + entry["names"], x, re.I) and (m := re.search(r"(?<![\d.])(\d(?:\.\d+)?) ?A\b", x))), None) if s.get("v_per_a") else None
        example = f". The papers speak of {amps:g} A: that is {amps * s['v_per_a']:.2g} V" if amps else ""
        says, source = f"nobody says to what {s['what']} of {who} is set. It is set {s['how']}: {s['formula']}{example}", bf.evidence(entry, s["by"])
        if steps and not s.get("near") and s.get("v_per_a"):
            out.say("wrong", "setting_unnamed", says, passes="the guide gives the figure, where to measure it, and that it is done before the motor runs", source=source, lines=[line])
        else:
            out.say("ask", "setting_unnamed", f"to what is {s['what']} of {who} set?", why=f"It is set {s['how']}. {s['formula'][0].upper() + s['formula'][1:]}{example}", source=source, lines=[line])


def _coils(bom: Any, words: str, out: _Found) -> None:
    """A bare transistor, something with a coil, and no diode anywhere."""
    lines = [b for b in bom or [] if isinstance(b, dict)]
    pairs = known(lines)
    bare = [str(b.get("part_number") or e["id"]) for b, e in pairs if e.get("switch") and e["form"] == "part"]
    ready = any(e["form"] == "board" and (e.get("switch") or any(p["dir"] == "load" for p in e["pins"])) for _, e in pairs) or any(re.search(r"\b(?:driver|relay|MOSFET)\b[^,;]{0,20}\b(?:board|module|shield)\b", _text(b), re.I) for b in lines)
    head = lambda b: re.split(r"[,;(]| (?:for|to|with|from) ", str(b.get("item") or b.get("name") or b.get("part_number") or ""))[0]  # noqa: E731
    coils = [str(b.get("part_number") or b.get("name") or b.get("item")) for b in lines if _COIL.search(head(b)) and not _NO_COIL.search(head(b))]
    if not bare or not coils or any(_DIODE.search(_text(b)) for b in lines) or _DIODE.search(words):
        return
    diode = "1N4007 or 1N5819 across it, stripe to plus"
    if ready:
        out.say("ask", "no_diode", f"does {' or '.join(bare)} switch {', '.join(coils)}?", why=f"No diode is in the list. A coil that a bare transistor lets go gives a spike that kills the transistor: {diode}")
    else:
        out.say("wrong", "no_diode", f"{' or '.join(bare)} switches {', '.join(coils)}, and no diode is in the list: a coil that is let go gives a spike that kills the transistor", passes=diode)


def _by_parts(bom: Any, words: str, drawn: str, out: _Found) -> None:
    """Without connections: what the parts of the list, taken together, make worth asking."""
    pairs = known(bom)
    weak = next(((b, e) for b, e in pairs if e.get("controller") and any(p["name"] == "3V3" and p["dir"] in ("power_io", "power_out") for p in e["pins"]) and any(p.get("gives") == "3V3" for p in e["pins"])), None)
    shifter = any(e["id"] == "LEVEL-SHIFTER-4" for _, e in pairs) or re.search(r"\bdivider\b|level shifter", words, re.I)
    for line, entry in pairs:
        who = str(line.get("part_number") or line.get("item") or line.get("name"))
        for p in entry["pins"]:
            rail = next((q for q in entry["pins"] if q["name"] in str(p.get("gives")).split("|") and q["dir"] == "power_in" and q.get("needs_v")), None)
            if weak is None or entry.get("controller") or p["dir"] not in ("out", "io", "analog_out") or p.get("tri") and p["dir"] == "io" or p.get("seldom") or not rail or rail["needs_v"][1] < 4.4 or p.get("shifts"):
                continue
            name = rf"(?:{entry['names']}" + "".join(f"|{re.escape(c)}" for c in entry.get("called", [])) + ")"
            near = [x for x in re.split(r"\n|(?<=[.!?;]) ", words) if re.search(name, x, re.I)]
            seen = next((d for d in drawn.split("\n") if re.search(name, d.split(" | ")[0], re.I) and re.search(r"(?<!never )(?<!not )(?<!no )(?<![\d.])5(?:\.0+)? ?V(?![\w]| to)", d)), None)
            if not seen and any(re.search(r"(?<![\d.])3[.,]3 ?V|3V3", x) for x in near) or rail["needs_v"][0] > 3.6 and shifter:
                break
            ctl = str(weak[0].get("part_number") or weak[0].get("item") or weak[0].get("name"))
            must = rail["needs_v"][0] > 3.6
            out.say("ask", "level_too_high", f"{'what stands between' if must else 'on which voltage does'} {who} {'and ' + ctl + '?' if must else 'run?'}",
                    why=(f"A drawing says \"{seen.strip()[:90]}\". " if seen else "") + f"Its {p['name']} rises to its own supply" + (f", {rail['needs_v'][0]:g} V or more" if must else f"; fed 5 V it sends 5 V") + f", and the pins of {ctl} stand 3.6 V: "
                    + ("a level shifter or a divider belongs between them" if must else "feed it 3.3 V, or put a level shifter between"), source=bf.evidence(entry, p["by"]), lines=[line])
            break
        for c in entry.get("copies", []):
            if c.get("matters") and not (c.get("settled") and re.search(c["settled"], words, re.I)):
                cable = re.search(r"(?!\W*no\b)[^.\n|]*\bcross(?:ed|over)?\b[^.\n|]*\bcable\b[^.\n|]*|[^.\n|]*\bcable\b[^.\n|]*\bcrossed\b[^.\n|]*", f"{words}\n{drawn}", re.I) if any("DB9" in x for x in c["pins"]) else None
                out.say("ask", "copies_differ", f"is a crossed cable right for {who}?" if cable else f"which kind of {who} is it?", why=(f"The papers say \"{cable[0].strip()[:100]}\". " if cable else "") + f"Copies differ: {c['differs']}. Test: {c['test']}", source=bf.evidence(entry, c["by"]), lines=[line])


def _estimates(w: Wiring) -> list[str]:
    """The volts the check leaned on that no paper gives: a wire that passes on one of these is not known to be right."""
    said = {"needs_v": "supply range", "never_v": "limit", "stands": "limit", "gives": "level", "makes_v": "voltage"}
    return list(dict.fromkeys(f"{_name(p, s)}: its {' and '.join(dict.fromkeys(said[g] for g in f['guess'] if g in said))} is not known from any paper; HS took a careful estimate ({bf.pin_in_words({k: v for k, v in f.items() if k in ('name', 'dir', 'aka') or k in said and k in f['guess']}).split(': ', 1)[1]})"
                              for p in w.parts.values() for s, f in p.facts.items() if set(f.get("guess", [])) & set(said)))


def check(bom: Any, connections: list[dict[str, Any]] | None = None, *, words: str = "", steps: bool = False, drawn: str = "", pulled: bool | None = None) -> dict[str, Any]:
    """``words``: the design's texts and program; ``steps``: whether it has a guide yet; ``drawn``: the words of its drawings; ``pulled``: the program switches pull-ups on."""
    connections = [c for c in connections or [] if isinstance(c, dict)]
    w, out = Wiring(bom, connections), _Found()
    pairs = known(bom)
    met = {id(p.line) for p in w.parts.values()}
    if w.parts:
        _supplies(w, out)
        _signals(w, out, pulled)
        _through(w, out)
        _grounds(w, out)
        _loose(w, out)
    if not w.links and len(pairs) > 1:
        out.say("ask", "connections_missing", "which pin goes to which?", why=f"HS knows the pins of {', '.join(_title(b) for b, _ in pairs[:5])}, and finds no connections to hold them to, so nothing was checked there. Write them: {FORM}")
    if strange := w.strangers():
        out.say("ask", "part_not_known", f"what do the pins of {', '.join(strange[:6])}{f' and {len(strange) - 6} more' if len(strange) > 6 else ''} give and stand?", why="They are wired, and HS has no figures for them: nothing was checked there. Hold each wire to their data sheet or shop page: the volts of the supply, the level an input needs, the level an output gives")
    _settings(bom, words, steps, drawn, out)
    _coils(bom, words, out)
    _by_parts([b for b, _ in pairs if id(b) not in met or b.get("part_number") is None and not w.parts] + [b for b, e in pairs if e.get("controller") and id(b) in met], words, drawn, out)
    order = {"wrong": 0, "ask": 1}
    rows = sorted(out.rows, key=lambda r: order[r["level"]])
    place = {id(b): i for i, b in enumerate(bom or [])}
    for r in rows:
        r["at"] = [{**a, "line": place.get(id(a["line"]))} for a in r["at"]]
    return {"schema": "hardware_splicer.board_wiring.v1", "connections": w.links, "unjudged": w.blind(), "parts": [{"part": _title(b), "line": place.get(id(b)), "id": e["id"], "wired": id(b) in met} for b, e in pairs], "rows": [{k: v for k, v in r.items() if k != "keys"} for r in rows],
            "wrong": sum(r["level"] == "wrong" for r in rows), "ask": sum(r["level"] == "ask" for r in rows), "pins_not_known": w.unknown_pins, "not_confirmed": _estimates(w), "claim_boundary": BOUNDARY}


# --------------------------------------------------------------------------------------------------------- where a design writes it down

def tables(text: str) -> list[dict[str, str]]:
    """The connections of every table in a text that has the columns From and To."""
    out, head = [], None
    lines = text.splitlines()
    for i, line in enumerate(lines):
        if not line.strip().startswith("|"):
            head = None
            continue
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if head is None:
            low = [c.lower() for c in cells]
            head = low if i + 1 < len(lines) and re.fullmatch(r"[\s|:-]+", lines[i + 1]) else []
            continue
        if re.fullmatch(r"[\s|:-]+", line) or "from" not in head or "to" not in head or len(cells) < len(head):
            continue
        row = dict(zip(head, cells))
        out.append({"from": row["from"], "to": row["to"], **({"net": row["net"]} if row.get("net") else {})})
    return out


def connections_of(mj: dict[str, Any], texts: dict[str, str] | None = None, wiring: list[dict[str, str]] | None = None) -> list[dict[str, Any]]:
    """The connections a design writes down: its own list first, then wiring.csv, then the tables of its guide."""
    if isinstance(mj.get("connections"), list) and mj["connections"]:
        return [c for c in mj["connections"] if isinstance(c, dict)]
    low = [{k.strip().lower(): v for k, v in r.items()} for r in wiring or []]
    if rows := [r for r in low if r.get("from") and r.get("to")]:
        return rows
    return [c for t in (texts or {}).values() for c in tables(t)]


def _drawn(folder: Path, files: list[str]) -> str:
    """The words of a design's drawings, each box's together: from an SVG, or from the program that draws it."""
    out = []
    for rel in files:
        at = folder / rel
        if at.suffix.lower() not in (".svg", ".py") or not at.is_file() or at.stat().st_size > 300_000:
            continue
        text = at.read_text(encoding="utf-8", errors="replace")
        if at.suffix.lower() == ".svg":
            said = [re.sub(r"<[^>]+>", "", m) for m in re.findall(r"<text\b[^>]*>(.*?)</text>", text, re.S)]
            out += [" | ".join(said[i:i + 3]) for i in range(len(said))]
        else:
            for call in re.findall(r"\b\w+\(([^()\n]*(?:\([^()\n]*\)[^()\n]*)*)\)", text):  # box(x, y, w, h, "title", "line", "line")
                said = re.findall(r"\"([^\"\n]{2,90})\"", call)
                out += [" | ".join(said[i:i + 3]) for i in range(len(said))]
    return "\n".join(x for x in out if x)


def of_papers(p: Any) -> dict[str, Any]:
    """``check`` for any design folder, from its papers (``design_papers``), with ``read_from``: where the connections stood. Only without written ``connections`` are
    the guide's table and the words of the drawings taken apart, and then that is said."""
    mj, bom = _bom_of(p)
    written = isinstance(mj.get("connections"), list) and bool(mj["connections"])
    tabled = [n for n, t in p.texts.items() if tables(t)] if not written and not p.wiring else []
    program = "\n".join(s.read_text(encoding="utf-8", errors="replace") for s in p.sketches if s.is_file())
    got = check(bom, connections_of(mj, p.texts, p.wiring), words=f"{p.all_text}\n{program}", steps=bool(p.steps.strip()), drawn="" if written else _drawn(p.folder, p.files), pulled=bool(re.search(r"INPUT_PULLUP", program)) or None)
    return {**got, "read_from": "connections" if written else "wiring.csv" if got["connections"] and not tabled else f"the table in {', '.join(tabled)}" if tabled else None}


_BARE = re.compile(r"WROOM|WROVER|-MINI-|-PICO-|-SOLO", re.I)
def of_harness(spec: Any) -> dict[str, Any]:
    """``check`` of a harness specification (``wiring_harness``): a known board by its library, any other end by the levels its contract declares."""
    as_dir = {"power_out": "power_out", "power_in": "power_in", "ground": "ground", "signal_out": "out", "signal_in": "in"}
    bom, says = [], {}
    for ep in spec.endpoints:
        c = ep.contract
        line = {"part_number": ep.endpoint_id, "ref": ep.endpoint_id, "item": c.mpn or c.description or c.specification}
        entry = next((e for t in (c.mpn, c.description, c.specification, ep.material_id) if t and (e := bf.find(t.replace("_", " ")))), None)
        if entry:
            line["_entry"] = {**entry, "names": r"(?!)", "called": []}
        else:
            line["pins"] = [{"name": p.pin_id, "aka": [p.label] if p.label else [], "dir": as_dir[p.role], "basis": c.specification, **({"makes_v": float(p.voltage.maximum)} if p.voltage and p.role == "power_out" else {}), **({"needs_v": [float(p.voltage.minimum), float(p.voltage.maximum)]} if p.voltage and p.role == "power_in" else {}),
                             **({"gives": float(p.high.maximum), "low_v": float(p.low.minimum) if p.low else 0} if p.high and p.role == "signal_out" else {}), **({"stands": [float(p.low.minimum) if p.low else None, float(p.high.maximum)]} if p.high and p.role == "signal_in" else {})} for p in c.pins if p.role in as_dir]
        bom.append(line)
        says.update({(ep.endpoint_id, p.pin_id): (p.label if entry and p.label and bf.pin(entry, p.label, bare=False) else p.pin_id).replace("_", " " if entry else "_") for p in c.pins})
    end = lambda t: f"{t.endpoint_id} {says[t.endpoint_id, t.pin_id]}"  # noqa: E731
    return check(bom, [{"from": end(x.start), "to": end(x.end)} for x in spec.wires])


_AS_BOARD = re.compile(r"\b(?:module|board|breakout|carrier|dev ?kit\w*|devkitc?|silent ?step ?stick|step ?stick|shield|GY-\w+)\b|^Module|Arduino|NodeMCU|WEMOS|LOLIN|D1[_ ]?mini|Pro[_ ]?Micro|\bPico\b|XIAO|模組|模块", re.I)


def knows(comp: dict[str, Any]) -> dict[str, Any] | None:
    """The entry of a ready-made board drawn in a schematic, or None."""
    text = " ".join(str(comp.get(k) or "") for k in ("value", "part", "lib", "description", "footprint")).replace("_", " ")
    value, part = (str(comp.get(k) or "").replace("_", " ") for k in ("value", "part"))
    entry = bf.find(value)
    if value.lower() in part.lower() or entry is None and not re.search(r"[A-Za-z]{2,}\d", value):  # "ESP32" drawn as ESP32-S3-DevKitC; but an STM32 board drawn with an Arduino's symbol is no Arduino
        entry = bf.find(part) or entry
    if str(comp.get("ref") or "").endswith("?") or re.match(r"(?:SW|J|P|H|TP|R|C|L|D|Q|F|K|BT|X|Y|M)\d", str(comp.get("ref") or "")):
        return None
    return entry if entry and entry["form"] == "board" and _AS_BOARD.search(text) and not comp.get("not_fitted") else None


def of_schematic(model: dict[str, Any], volts: dict[str, dict[str, Any]]) -> list[dict[str, Any]]:
    """The rows of ``check`` for the ready-made boards drawn in a schematic. ``volts``: what HS knows of each net (``net_voltages``). A bare chip is ``part_limits``' work."""
    from .kicad_design_review import GROUND, _kind

    comps, bom = model["components"], []
    for ref, c in comps.items():
        if entry := knows({**c, "ref": ref}):
            bom.append({"part_number": ref, "ref": ref, "item": str(c.get("value") or c.get("part")), "_entry": {**entry, "called": [], "names": r"(?!)"}})
    if not bom:
        return []
    boards, out, ends = {b["ref"] for b in bom}, [], {}
    for net, nodes in model["nets"].items():
        got = volts.get(net) or {}
        hub = f"GND of {net}" if GROUND.search(net) else f"{got['v']:g} V supply, net {net}" if got.get("v") and got.get("kind") in ("rail", "battery", "regulator") else f"net {net}"
        if GROUND.search(net):
            out.append({"from": hub, "to": "GND"})
        for n in nodes:
            if n["ref"] in boards:
                if n["function"] and len(nodes) > 1:  # a pin without a name could be any
                    out.append({"from": f"{n['ref']} {n['function']}", "to": hub})
            elif n["ref"] in comps and _kind(comps[n["ref"]], n["ref"]) == "resistor":
                ends.setdefault(n["ref"], []).append(hub)
    out += [{"from": a, "to": b, "through": f"{comps[r].get('value')} ohm" if re.fullmatch(r"\d+(?:\.\d+)?", str(comps[r].get("value"))) else str(comps[r].get("value") or "resistor")} for r, at in ends.items() if len(at) == 2 for a, b in [at] if a != b]
    w, found = Wiring(bom, out), _Found()
    _supplies(w, found)
    _signals(w, found, None)
    _through(w, found)
    _grounds(w, found)
    names = {b["ref"]: b["item"] for b in bom}
    chips = {b["ref"] for b in bom if _BARE.search(b["item"]) and not re.search(r"dev ?kit|dev ?board|NodeMCU", b["item"], re.I)}
    for r in found.rows:
        r["refs"] = sorted({ref for ref in boards if any(k.startswith(f"{id(b)}:") for b in bom if b["ref"] == ref for k in r["keys"])})
        r["says"] = re.sub(r"\bnet (\S+)\"", r"\1\"", r["says"])
        r["on"] = ", ".join(f"{x} is {names[x]}" for x in r["refs"])
    return [r for r in found.rows if not chips & set(r["refs"]) or r["rule"].startswith("pin_")]  # the levels of a bare radio module are held by ``part_limits``


def as_failures(got: dict[str, Any], at: str = "the wiring") -> tuple[list[Failure], list[dict[str, str]]]:
    """(failures, not tested) as the job's checks speak."""
    tail = lambda r: f" ({r['from']})" if r["from"] else ""  # noqa: E731
    return ([failure(f"wiring: {r['says']}{tail(r)}", at=at, passes=r["passes_when"]) for r in got["rows"] if r["level"] == "wrong"],
            [{"kind": "wiring", "quote": r["says"], "why": r["why"] + "."} for r in got["rows"] if r["level"] == "ask"])


def _bom_of(p: Any) -> tuple[dict[str, Any], list[Any]]:
    """(the design's machine.json or project.json, its parts list)."""
    from .design_papers import _json

    mj = _json(p.folder / "machine.json")
    if bom := mj.get("bom") or mj.get("bom_lines"):
        return mj, bom
    project = _json(p.folder / "project.json") or _json(p.folder.parent / "project.json")
    return project, project.get("parts") or [{"item": q.name, "note": q.note, "qty": q.qty} for q in p.lines]


def for_page(folder: Path | str) -> dict[str, Any]:
    """``check`` of a design folder with what HS knows of each board in it, for the app: ``facts`` by the entry's id."""
    from . import design_papers

    p = design_papers.load(folder)
    facts = {}
    for _, e in known(_bom_of(p)[1]):
        facts[e["id"]] = {"id": e["id"], "what": e["what"], "pins": [{"pin": q["name"], "says": bf.pin_in_words(q).split(": ", 1)[1], "from": bf.evidence(e, q["by"]), "estimated": q.get("guess", [])} for q in e["pins"]],
                          "needs": [{"what": n["what"], "why": n["why"]} for n in e.get("needs", [])], "copies": [{k: c[k] for k in ("differs", "test")} for c in e.get("copies", [])],
                          "setting": {k: e["setting"][k] for k in ("what", "how", "formula")} if e.get("setting") else None}
    return {**of_papers(p), "facts": facts}


def cards_of(p: Any) -> str:
    """What HS knows of every board in a design's list, to hold a drawing against."""
    bom = _bom_of(p)[1]
    return "\n\n".join(dict.fromkeys(bf.card(e) for _, e in known(bom) if e["form"] != "own"))


def main(argv: list[str] | None = None) -> int:
    from . import design_papers

    args = sys.argv[1:] if argv is None else argv
    if len(args) != 1:
        print(__doc__, file=sys.stderr)
        return 2
    got = of_papers(design_papers.load(args[0]))
    print(json.dumps(got, ensure_ascii=False, indent=1))
    return 1 if got["wrong"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
