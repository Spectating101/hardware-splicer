"""How a used or broken device comes apart for its functions: the file format, its reader and its checker.

A splice map (``data/splice_map/<id>.json``) says for one device which modules it has, what each needs to work, what happens to the rest
without it, which splices are worth doing, what nobody knows and how to find out cheaply, each with the kind of evidence behind it.

    python -m hardware_splicer.splice_map check FILE...

lists everything wrong at once, in plain words. It checks that a claim has evidence and what kind; whether the evidence says what the claim
says is for a reader who opens it. Among the figures ``v`` is a range in which every voltage does, ``v_by_model`` the voltages of different makes, and
``limit_v`` the absolute limit above which the part dies. ``holds`` of a need are the
limits HS tests a design against that leaves out the modules ``without`` names, for the models it names and no other: ``v`` [least, most] at that contact while ``a`` flow, or
``ohm`` [least, most] from that contact to minus. ``reads`` of a need or an offer says what a meter's reading there means: ``is`` whole, faulty, or no proof of either. ``buy`` of a splice is what has to be bought for it, with the prices seen. A map never says that a design works or that the device in somebody's hand is whole. Questions to the map
are in ``splice_ask``. ``first`` of a hazard says that it is told before the first join is made. ``stays`` of a module is the reason why nobody opens it or takes it out: then it offers nothing, and no splice keeps it without all it is joined to. This file uses the standard library only, so a copy of it runs anywhere.
"""
from __future__ import annotations

import argparse
import datetime
import json
import re
import sys
from functools import lru_cache
from pathlib import Path
from typing import Any

SCHEMA = "hs.splice_map.v1"
DATA = Path(__file__).resolve().parent / "data" / "splice_map"

KINDS = ("measured", "maker", "teardown", "reported", "inferred")
IS = ("whole", "faulty", "no proof")  # what a reading says of the part; "no proof": it looks like a fault, or like health, and is neither yet
THEN = ("works", "works less well", "stops", "not known")
HOW = ("press connector", "spring contacts", "socket", "screws", "clips", "glue", "solder", "part of the main board", "shaft or gear", "pipe or hose")
NEEDS = ("power", "signal", "its own board", "firmware", "cooling", "antenna", "mechanical")
ALONE = ("yes", "with its own board", "with a bought driver", "no")
GIVES = {
    "screen": "a screen", "touch": "a touch panel", "computer": "a computer that runs programs", "wifi": "Wi-Fi", "bluetooth": "Bluetooth", "mobile network": "a mobile network link",
    "wired network": "an Ethernet port or switch", "camera": "a camera", "microphone": "a microphone", "speaker": "a speaker", "battery": "a rechargeable battery",
    "battery charger": "charging of a battery, with its cut-offs", "power supply": "a DC supply", "motor": "a motor", "motor driver": "electronics that drive a motor",
    "position sensor": "a sensor that tells how far something moved", "gearbox": "gears that slow and strengthen a motor", "straight-line motion": "a rail, belt or screw",
    "keyboard": "a keyboard", "buttons": "buttons or a trigger", "pointer": "a touchpad or mouse", "storage": "a disk or memory card slot", "motion sensor": "tilt or movement sensing",
    "light sensor": "an optical sensor", "light": "a lamp or LED", "fan": "a fan", "heat sink": "a heat sink or heat pipe", "pump": "a pump", "hinge": "a hinge", "case": "a case or frame",
    "antenna": "an antenna", "usb ports": "USB ports", "chuck": "a chuck or tool holder", "paper feed": "rollers that move a sheet", "vibration": "a vibration motor", "wires and connectors": "cables, contacts, sockets"}
WHAT = {"power": "electricity", "picture": "an image for a screen", "sound": "audio", "data": "bytes, commands, files", "network": "a network link", "motion": "movement", "cooling": "moving air or a heat path"}
UNITS = frozenset("v mv a ma ua w mw wh mwh ah mah ohm kohm mohm hz khz mhz ghz mm cm m um g kg n nm ncm rpm s ms min h c lm nit nits db dbm dbi mb gb tb kb mbps gbps kbps "
                  "in px dpi cpi lpi pct bar kpa l ml lpm bit bits ntd usd".split())
COUNTS = frozenset("count pins lanes cells poles teeth ports keys wires steps cores version sdk ratio channels lines contacts cycles times stages".split())
NOT_TRIED = re.compile(r"\b(?:inferred|not (?:been )?(?:tried|tested|shown)|nobody (?:has )?(?:tried|tested|shown)|reason(?:ing|ed)|untested|untried)\b", re.I)
_QUOTE = re.compile(r"[\"“”]([^\"“”]{20,}?)[\"“”]")
_ID = re.compile(r"^[a-z0-9]+(?:[_-][a-z0-9]+)*$")

MOVES = ("brushed", "stepper", "brushless", "either")  # the motor behind a motion; "either" where models differ
# field: must it be there. A field that may be left out is left out when it is not known, never filled with a placeholder.
_FIELDS = {
    "the file": {"schema": True, "id": True, "name": True, "covers": True, "examined": True, "modules": True, "without": True, "splices": True, "hazards": True, "open": True, "evidence": True,
                 "made_by": False, "for_name": False, "kind": False},
    "examined": {"model": True, "why": True, "sources": True},
    "module": {"id": True, "name": True, "function": True, "gives": True, "joined": True, "needs": True, "offers": False, "alone": True, "say": True, "size_mm": False, "how_out": True, "stays": False, "models": True, "evidence": True},
    "stays": {"say": True, "evidence": True},
    "joined": {"how": True, "to": True, "say": False},
    "need": {"what": True, "say": True, "by": False, "instead_of": False, "figures": False, "holds": False, "reads": False, "evidence": True},
    "reads": {"when": True, "power": True, "means": True, "is": True, "v": False, "ohm": False, "models": True, "evidence": True},
    "holds": {"without": True, "models": True, "v": False, "a": False, "ohm": False, "say": True},
    "buy": {"what": True, "ntd": True, "say": True, "evidence": True},
    "offer": {"what": True, "say": True, "by": True, "figures": False, "moves": False, "reads": False, "evidence": True},
    "without": {"remove": True, "then": True, "say": True, "models": True, "evidence": True},
    "splice": {"function": True, "keep": True, "leave_out": True, "supply": True, "control": True, "limits": True, "done_before": False, "effort": True, "buy": False, "evidence": True},
    "hazard": {"say": True, "rule": True, "first": False, "evidence": True},
    "open": {"question": True, "matters_for": True, "cheapest_test": True, "minutes": True, "ntd": True, "if_yes": True, "if_no": True},
    "evidence": {"kind": True, "says": True, "model": False, "url": False, "seen_on": False},
}
_TEXT = frozenset("name covers model why function say how_out supply control limits effort rule question cheapest_test if_yes if_no says when means".split())


class _Read:
    """One reading of a file: problems to fix, and notes to look at again."""

    def __init__(self) -> None:
        self.problems: list[str] = []
        self.notes: list[str] = []
        self.used: set[str] = set()
        self.evidence: dict[str, Any] = {}

    def bad(self, at: str, what: str) -> None:
        self.problems.append(f"{at}: {what}")

    def fields(self, value: Any, kind: str, at: str) -> dict[str, Any]:
        if not isinstance(value, dict):
            self.bad(at, f"must be an object with {', '.join(k for k, must in _FIELDS[kind].items() if must)}; it is {type(value).__name__}")
            return {}
        known = _FIELDS[kind]
        for key in value:
            if key not in known:
                self.bad(at, f"unknown field {key!r}; known are {', '.join(known)}")
        for key, must in known.items():
            if must and key not in value:
                self.bad(at, f"{key} is missing")
        for key in _TEXT & set(value) & set(known):
            if not isinstance(value[key], str) or len(value[key].strip()) < 2 or value[key].strip() == "...":
                self.bad(at, f"{key} must say something in words")
        return value

    def rows(self, value: dict[str, Any], key: str, at: str, empty: str = "") -> list[Any]:
        got = value.get(key)
        if key not in value:
            return []
        if not isinstance(got, list):
            self.bad(at, f"{key} must be a list")
            return []
        if not got and empty:
            self.bad(at, f"{key} is empty; {empty}")
        return got

    def names(self, value: dict[str, Any], key: str, at: str, empty: str = "") -> list[str]:
        got = self.rows(value, key, at, empty)
        if any(not isinstance(x, str) or not x.strip() or x == "..." for x in got):
            self.bad(at, f"{key} must be a list of names")
        return [x for x in got if isinstance(x, str) and x.strip() and x != "..."]

    def proof(self, value: dict[str, Any], at: str, key: str = "evidence") -> list[str]:
        """The kinds of evidence a claim rests on."""
        kinds = []
        for ref in self.names(value, key, at, "every claim names the evidence it rests on, `inferred` with its reason if it is your own reasoning"):
            self.used.add(ref)
            if ref not in self.evidence:
                self.bad(at, f"names evidence {ref}, which does not exist")
            elif isinstance(self.evidence[ref], dict):
                kinds.append(str(self.evidence[ref].get("kind")))
        return kinds

    def modules(self, value: dict[str, Any], key: str, at: str, known: set[str], empty: str = "") -> list[str]:
        got = self.names(value, key, at, empty)
        for name in got:
            if name not in known:
                self.bad(at, f"{key} names module {name}, which does not exist; the modules are {', '.join(sorted(known)) or 'none'}")
        for name in sorted({n for n in got if got.count(n) > 1}):
            self.bad(at, f"{key} names {name} twice")
        return got

    def figures(self, value: dict[str, Any], at: str) -> None:
        figures = value.get("figures")
        if figures is None:
            return
        if not isinstance(figures, dict):
            self.bad(at, "figures must be an object such as {\"v\": [3.4, 4.4], \"a_peak\": 3.0}")
            return
        for name, figure in figures.items():
            if unit_of(name) is None:
                self.bad(at, f"the figure {name!r} has no unit; the unit is part of its name, such as v, a_peak, logic_v, size_mm, temp_c, or a count such as pins")
            numbers = figure if isinstance(figure, list) else [figure]
            if not numbers or any(isinstance(n, bool) or not isinstance(n, (int, float)) for n in numbers):
                self.bad(at, f"the figure {name!r} must be a number, or two numbers from low to high; words belong in `say`")
            elif isinstance(figure, list) and (len(figure) != 2 or figure[0] > figure[1]):
                self.bad(at, f"the figure {name!r} must be two numbers from low to high")


    def volts(self, value: dict[str, Any], at: str) -> None:
        """``limit_v`` is what kills a part, so it lies above what it works with; ``v_by_model`` is one voltage for each of two makes."""
        figures = value.get("figures")
        if not isinstance(figures, dict):
            return
        numbers = lambda x: [n for n in (x if isinstance(x, list) else [x]) if isinstance(n, (int, float)) and not isinstance(n, bool)]  # noqa: E731
        limit, works = numbers(figures.get("limit_v")), numbers(figures.get("v"))
        if limit and works and min(limit) < max(works):
            self.bad(at, f"limit_v is {min(limit):g}, below the {max(works):g} V it is said to work with; limit_v is the absolute limit, above which the part dies")
        if "v_by_model" in figures and (not isinstance(figures["v_by_model"], list) or "v" in figures):
            self.bad(at, "v_by_model holds the lowest and the highest voltage of different makes, [3.3, 5.5], in place of v; v is a range in which every voltage does")


def unit_of(name: str) -> str | None:
    """The unit in the name of a figure (``a_peak`` is in a), or None where it has none."""
    parts = str(name).lower().split("_")
    # the unit stands first or last; "supply_c_v" is in volts
    return next((p for p in (parts[-1], parts[0], *parts) if p in UNITS or p in COUNTS), None)


def _one_of(read: _Read, value: Any, allowed: Any, at: str, what: str) -> None:
    if value is not None and value not in allowed:
        read.bad(at, f"{what} is {value!r}; use one of: {', '.join(allowed)}")


def _repeated(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    seen: dict[str, Any] = {}
    for key, value in pairs:
        if key in seen:
            raise ValueError(f"the name {key!r} is given twice in the same object, so the first one is lost")
        seen[key] = value
    return seen


def read(path: Path | str) -> dict[str, Any]:
    """The file as it stands. ValueError in plain words if it is not JSON or gives a name twice."""
    try:
        value = json.loads(Path(path).read_text(encoding="utf-8"), object_pairs_hook=_repeated)
    except json.JSONDecodeError as exc:
        raise ValueError(f"not readable as JSON: {exc.msg} at line {exc.lineno}, column {exc.colno}") from exc
    if not isinstance(value, dict):
        raise ValueError("the file must hold one JSON object")
    return value


def check(data: Any, file_id: str = "") -> tuple[list[str], list[str]]:
    """(problems, notes). A map with problems is not used; a note is something a person should look at again."""
    r = _Read()
    top = r.fields(data, "the file", "the file")
    if not top:
        return r.problems, r.notes
    if top.get("schema") != SCHEMA:
        r.bad("the file", f"schema must be {SCHEMA!r}")
    if file_id and top.get("id") != file_id:
        r.bad("the file", f"id is {top.get('id')!r}, but the file is named {file_id}.json")
    evidence = top.get("evidence")
    r.evidence = evidence if isinstance(evidence, dict) else {}
    if evidence is not None and not isinstance(evidence, dict):
        r.bad("evidence", "must be an object of e1, e2, ...")
    _evidence(r)

    examined = r.rows(top, "examined", "the file", "name the models you looked at")
    shown_on = set()
    for i, row in enumerate(examined, 1):
        at = f"examined {i}"
        row = r.fields(row, "examined", at)
        shown_on.add(str(row.get("model")))
        r.proof(row, at, "sources")

    rows = r.rows(top, "modules", "the file", "a map without modules says nothing")
    ids = [str(m.get("id")) for m in rows if isinstance(m, dict) and m.get("id")]
    known = set(ids)
    for name in sorted({n for n in ids if ids.count(n) > 1}):
        r.bad(f"module {name}", "this id is used twice")
    modules = {}
    for i, row in enumerate(rows, 1):
        at = f"module {row.get('id') or i}" if isinstance(row, dict) else f"module {i}"
        modules[at] = _module(r, r.fields(row, "module", at), at, known)

    removed: dict[tuple[str, ...], dict[str, Any]] = {}
    for i, row in enumerate(r.rows(top, "without", "the file", "say what happens without the modules people want to leave out"), 1):
        at = f"without {i}"
        row = r.fields(row, "without", at)
        gone = tuple(sorted(r.modules(row, "remove", at, known, "name what is removed")))
        at = f"without {' and '.join(gone) or i}"
        if gone and gone in removed and set(map(str, row.get("models") or [])) & set(map(str, removed[gone].get("models") or [])):
            r.bad(at, "is said twice for the same model")
        removed[gone] = row
        _one_of(r, row.get("then"), THEN, at, "then")
        r.names(row, "models", at, "say on which models this was seen")
        kinds = r.proof(row, at)
        if row.get("then") in THEN[:3] and kinds and set(kinds) == {"inferred"} and not NOT_TRIED.search(str(row.get("say"))):
            r.bad(at, f"says {row['then']!r} on `inferred` alone without saying so; write in `say` that nobody has tried it, or use 'not known' and an open question")
    functions = _splices(r, top, known, modules, removed)

    for i, row in enumerate(r.rows(top, "hazards", "the file", "say what may hurt somebody"), 1):
        row = r.fields(row, "hazard", f"hazard {i}")
        r.proof(row, f"hazard {i}")
        if "first" in row and row["first"] is not True:
            r.bad(f"hazard {i}", "first is true, or it is left out")
    asked = _open(r, top, known | functions)
    for gone, row in removed.items():
        if row.get("then") == "not known" and gone and not asked & set(gone):
            r.bad(f"without {' and '.join(gone)}", "is 'not known' and no open question has it under matters_for; add one with its cheapest test")

    named = {str(m) for row in [*rows, *(top.get("without") or [])] if isinstance(row, dict) for m in (row.get("models") if isinstance(row.get("models"), list) else [])}
    named_by_evidence = {str(e.get("model")) for e in r.evidence.values() if isinstance(e, dict)}
    for model in sorted(named - shown_on - named_by_evidence):
        r.notes.append(f"the model {model!r} is neither under examined nor the model of any evidence")
    for name in sorted(set(r.evidence) - r.used):
        r.notes.append(f"evidence {name} is not used by any claim")
    return r.problems, r.notes


def _evidence(r: _Read) -> None:
    if not r.evidence:
        r.bad("evidence", "is empty")
    for name, row in r.evidence.items():
        at = f"evidence {name}"
        row = r.fields(row, "evidence", at)
        kind = row.get("kind")
        _one_of(r, kind, KINDS, at, "kind")
        if kind != "inferred":
            if not re.match(r"https?://[^\s/]+\.[^\s/]+", str(row.get("url") or "")):
                r.bad(at, f"is {kind!r} and needs the url of the page you opened")
            if not row.get("model"):
                r.bad(at, "model is missing; say which model it is about, or 'general' where it is about none in particular")
            try:
                datetime.date.fromisoformat(str(row.get("seen_on")))
            except ValueError:
                r.bad(at, "seen_on must be the day you opened it, such as 2026-12-24")
        elif len(str(row.get("says") or "").split()) < 6:
            r.bad(at, "is 'inferred' and must give the reason, not only the conclusion")
        for quote in _QUOTE.findall(str(row.get("says") or "")):
            if len(quote.split()) >= 15:
                r.bad(at, f"quotes {len(quote.split())} words; say it in your own words, a quotation stays under 15")


def _module(r: _Read, m: dict[str, Any], at: str, known: set[str]) -> dict[str, Any]:
    if m.get("id") and not _ID.match(str(m["id"])):
        r.bad(at, "id is made of small letters, digits, _ and -")
    for tag in r.names(m, "gives", at):
        _one_of(r, tag, GIVES, at, "gives")
    joined = r.fields(m["joined"], "joined", f"{at}, joined") if "joined" in m else {}
    how = joined.get("how")
    for one in how if isinstance(how, list) else [how]:
        _one_of(r, one, HOW, f"{at}, joined", "how")
    to = r.modules(joined, "to", f"{at}, joined", known)
    if m.get("id") in to:
        r.bad(f"{at}, joined", "is joined to itself")
    for key, kind, allowed in (("needs", "need", NEEDS), ("offers", "offer", tuple(WHAT))):
        for i, row in enumerate(r.rows(m, key, at, "a module that needs nothing is rare; say what it takes to work" if key == "needs" and m.get("alone") != "yes" else ""), 1):
            here = f"{at}, {kind} {i}"
            row = r.fields(row, kind, here)
            _one_of(r, row.get("what"), allowed, here, "what")
            if "by" in row and not (isinstance(row["by"], str) and row["by"].strip()):
                r.bad(here, "by names the socket, contacts or radio it goes through, such as USB-C")
            if "moves" in row and (row.get("what") != "motion" or row["moves"] not in MOVES):
                r.bad(here, f"moves says of a motion which motor makes it: {', '.join(MOVES)}")
            if "instead_of" in row and row["instead_of"] not in [n.get("by") for n in m[key] if isinstance(n, dict) and n is not row]:
                r.bad(here, "instead_of names the `by` of another need of this module, the one it can stand in for")
            r.figures(row, here)
            r.volts(row, here)
            if "reads" in row:
                _reads(r, row, here)
            if "holds" in row:
                _holds(r, row, here, known, str(m.get("id")))
            r.proof(row, here)
    _one_of(r, m.get("alone"), ALONE, at, "alone")
    if "stays" in m:
        r.proof(r.fields(m["stays"], "stays", f"{at}, stays"), f"{at}, stays")
        if m.get("alone") != "no" or m.get("offers"):
            r.bad(at, "stays where it is, so alone is 'no' and it offers nothing")
    size = m.get("size_mm")
    if size is not None and (not isinstance(size, list) or len(size) != 3 or any(isinstance(x, bool) or not isinstance(x, (int, float)) or x <= 0 for x in size)):
        r.bad(at, "size_mm must be three figures above 0; leave it out where the size is not known")
    r.names(m, "models", at, "say on which models this was seen")
    r.proof(m, at)
    if m.get("alone") == "with its own board" and not any(isinstance(n, dict) and n.get("what") == "its own board" for n in m.get("needs") or []):
        r.notes.append(f"{at}: alone is 'with its own board', but its needs do not say which board")
    return m


def _pair(value: Any) -> bool:
    return isinstance(value, list) and len(value) == 2 and all(isinstance(n, (int, float)) and not isinstance(n, bool) for n in value) and 0 <= value[0] < value[1]


def _holds(r: _Read, need: dict[str, Any], at: str, known: set[str], module: str) -> None:
    for i, row in enumerate(r.rows(need, "holds", at, "leave it out where nothing is held"), 1):
        here = f"{at}, holds {i}"
        row = r.fields(row, "holds", here)
        if module in r.modules(row, "without", here, known, "name the module this contact stands in for"):
            r.bad(here, f"{module} cannot be left out and fed at the same time")
        r.names(row, "models", here, "a limit is held for models it was seen on, never for a kind")
        if ("v" in row) == ("ohm" in row):
            r.bad(here, "give either v (with a) or ohm")
        for key in ("v", "ohm"):
            if key in row and not _pair(row[key]):
                r.bad(here, f"{key} must be two numbers, the least and the most")
        if "v" in row and not (isinstance(row.get("a"), (int, float)) and not isinstance(row.get("a"), bool) and row["a"] > 0):
            r.bad(here, "a must say how many amps flow while v is kept")
        if {str(r.evidence.get(e, {}).get("kind")) for e in need.get("evidence") or [] if isinstance(r.evidence.get(e), dict)} <= {"inferred", "None"}:
            r.bad(here, "a limit a design is held to needs more behind it than your own reasoning")


def _reads(r: _Read, contact: dict[str, Any], at: str) -> None:
    """What a meter's reading at a contact means. Two rows that hold for the same model, measured the same way, may not say different things of one reading."""
    seen: list[tuple[str, Any, set[str], list[float], Any]] = []
    for i, row in enumerate(r.rows(contact, "reads", at, "leave it out where nobody says what a reading means"), 1):
        here = f"{at}, reads {i}"
        row = r.fields(row, "reads", here)
        _one_of(r, row.get("is"), IS, here, "is")
        _one_of(r, row.get("power"), ("on", "off"), here, "power")
        if "ohm" in row and row.get("power") == "on":
            r.bad(here, "ohms are measured only with everything off")
        models = set(r.names(row, "models", here, "say on which models this was seen"))
        unit = next((u for u in ("v", "ohm") if u in row), None)
        if ("v" in row) == ("ohm" in row) or not _pair(row.get(unit)):
            r.bad(here, "give either v or ohm, as two numbers, the least and the most")
            continue
        if set(r.proof(row, here)) <= {"inferred"} and row.get("is") == "faulty":
            r.bad(here, "calls a part faulty on nobody's word but your own; say 'no proof'")
        for unit2, when, others, span, said in seen:
            if unit2 == unit and when == row.get("when") and others & models and row[unit][0] < span[1] and span[0] < row[unit][1]:
                r.bad(here, f"overlaps another row measured the same way, which says {said!r}")
        seen.append((str(unit), row.get("when"), models, row[unit], row.get("is")))


def _splices(r: _Read, top: dict[str, Any], known: set[str], modules: dict[str, dict[str, Any]], removed: dict[tuple[str, ...], dict[str, Any]]) -> set[str]:
    functions = set()
    for i, row in enumerate(r.rows(top, "splices", "the file", "say what the device or its modules can become"), 1):
        at = f"splice {i}"
        row = r.fields(row, "splice", at)
        name = str(row.get("function") or "")
        if name in functions:
            r.bad(at, f"the function {name!r} is given twice; open questions point to it by name")
        functions.add(name)
        at = f"splice {name!r}" if name else at
        keep = r.modules(row, "keep", at, known, "name the modules it uses")
        out = r.modules(row, "leave_out", at, known)
        for j, b in enumerate(r.rows(row, "buy", at), 1):
            b = r.fields(b, "buy", f"{at}, buy {j}")
            r.proof(b, f"{at}, buy {j}")
            if not _pair(b.get("ntd")) and not (isinstance(b.get("ntd"), (int, float)) and not isinstance(b.get("ntd"), bool)):
                r.bad(f"{at}, buy {j}", "ntd is a price in NT$, or the lowest and the highest seen")
        for both in sorted(set(keep) & set(out)):
            r.bad(at, f"{both} is removed and kept at the same time")
        if "done_before" in row and row["done_before"] is not None and not (isinstance(row["done_before"], str) and row["done_before"].strip()):
            r.bad(at, "done_before says by whom, or is null")
        if "done_before" not in row:
            r.bad(at, "done_before is missing; null if you found nobody who did it")
        kinds = r.proof(row, at)
        if row.get("done_before") and kinds and set(kinds) == {"inferred"}:
            r.bad(at, "says somebody did it before, but its evidence is `inferred` alone; name the page that shows it")
        elif kinds and set(kinds) == {"inferred"} and not NOT_TRIED.search(" ".join(str(row.get(k)) for k in ("limits", "control", "supply"))):
            r.bad(at, "rests on `inferred` alone without saying so; write in `limits` that nobody has tried it")
        for gone, said in removed.items():
            if gone and set(gone) <= set(out) and said.get("then") in ("stops", "not known"):
                r.notes.append(f"{at} leaves out {' and '.join(gone)}, and {'the device stops without that' if said['then'] == 'stops' else 'nobody knows what the device does without that'}: does what is kept still work?")
        for one in keep:
            m = modules.get(f"module {one}") or {}
            if "stays" in m and (apart := set((m.get("joined") or {}).get("to") or []) - set(keep)):
                r.bad(at, f"keeps {one}, which must stay where it is, without {', '.join(sorted(apart))}")
            if m.get("alone") == "with its own board" and not set(keep) & set((m.get("joined") or {}).get("to") or []):
                r.notes.append(f"{at} keeps {one}, which works only with its own board, and none of what it is joined to")
        silent = known - set(keep) - set(out)
        if silent:
            r.notes.append(f"{at} says neither keep nor leave out for {', '.join(sorted(silent))}")
    return functions


def _open(r: _Read, top: dict[str, Any], known: set[str]) -> set[str]:
    asked: set[str] = set()
    for i, row in enumerate(r.rows(top, "open", "the file"), 1):
        at = f"open question {i}"
        row = r.fields(row, "open", at)
        for name in r.names(row, "matters_for", at, "say which module or splice it decides"):
            asked.add(name)
            if name not in known:
                r.bad(at, f"matters_for names {name!r}, which is neither a module id nor the function of a splice")
        for key in ("minutes", "ntd"):
            if key in row and (isinstance(row[key], bool) or not isinstance(row[key], (int, float)) or row[key] < 0):
                r.bad(at, f"{key} must be a number, 0 or more")
    return asked


def made_folder() -> Path:
    """Where the maps lie that HS made itself (``map_maker``): the state folder, never the program's own data."""
    from .state_paths import state_dir

    return Path(state_dir()) / "splice_maps"


def drawn(device_id: str, kind: str = "glb") -> Path | None:
    """The model of a device seen from the inside (``glb``), or a still picture of it (``webp``), where one lies there: the state folder, never the program's own data nor Git."""
    from .state_paths import state_dir

    if device_id not in maps() or kind not in ("glb", "webp"):  # only a device HS has a map of, so no path can be asked for
        return None
    path = Path(state_dir()) / "device-models" / f"{device_id}.{kind}"
    return path if path.is_file() else None


PIECES = ("driver",)  # the kinds of bought pieces the engine asks for between two devices


def drawn_piece(kind: str) -> Path | None:
    """The model of a bought piece that belongs between two devices, where one lies in the state folder."""
    from .state_paths import state_dir

    path = Path(state_dir()) / "device-models" / "pieces" / f"{kind}.glb"
    return path if kind in PIECES and path.is_file() else None


def _made() -> dict[str, dict[str, Any]]:
    """Maps HS made. Their mark stands in the name, so that no answer can lose it; one that breaks a rule or lost its mark is not used."""
    out = {}
    try:
        folder = made_folder()
        files = sorted(folder.glob("*.json")) if folder.is_dir() else []
    except (ImportError, OSError):  # a copy of this file that runs by itself has none
        return out
    for path in files:
        try:
            m = read(path)
        except (OSError, ValueError):
            continue
        if m.get("made_by") and not check(m, path.stem)[0]:
            out[path.stem] = {**m, "name": f"{m['name']} [{m['made_by']}]"}
    return out


@lru_cache(maxsize=1)
def _maps(mark: tuple[Any, ...]) -> dict[str, dict[str, Any]]:
    shipped = {path.stem: read(path) for path in sorted(DATA.glob("*.json"))} if DATA.is_dir() else {}
    return {**_made(), **shipped} if mark else shipped


def maps() -> dict[str, dict[str, Any]]:
    """Every map HS has, by device id: those it ships, then those it made here (``made_by`` says so)."""
    try:
        mark = tuple((p.name, p.stat().st_mtime_ns) for p in sorted(made_folder().glob("*.json")))
    except (ImportError, OSError):
        mark = ()
    got = _maps(mark)
    return dict(sorted(got.items(), key=lambda r: (bool(r[1].get("made_by")), r[0])))


maps.cache_clear = _maps.cache_clear  # type: ignore[attr-defined]


def _ask(argv: list[str]) -> int:
    """The questions of ``splice_ask``, from a command line."""
    from . import splice_ask

    ap = argparse.ArgumentParser(prog="splice_map")
    sub = ap.add_subparsers(dest="do", required=True)
    for name, says in (("device", "what a device gives"), ("need", "which devices give a function"), ("without", "does the rest run without these parts"), ("join", "a device gets a function out of another"), ("ask", "any of these, in a sentence")):
        p = sub.add_parser(name, help=says)
        p.add_argument("words", nargs="+")
        p.add_argument("--json", action="store_true")
        if name == "without":
            p.add_argument("--model", default="")
        if name == "join":
            p.add_argument("--want", required=True)
    a = ap.parse_args(argv)
    try:
        if a.do == "device":
            answer = splice_ask.device(a.words[0], a.words[1:])
        elif a.do == "need":
            answer = splice_ask.need(" ".join(a.words))
        elif a.do == "without":
            answer = splice_ask.without(a.words[0], a.words[1:], a.model)
        elif a.do == "join":
            answer = splice_ask.join(a.words[0], a.words[-1], a.want)
        else:
            answer = splice_ask.ask(" ".join(a.words))
    except splice_ask.AskError as exc:
        print(exc, file=sys.stderr)
        return 1
    print(json.dumps(answer, indent=1, ensure_ascii=False) if a.json else splice_ask.plain(answer))
    return 1 if answer["asked"] == "not mapped" else 0


def main(argv: list[str] | None = None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    if argv and argv[0] in ("device", "need", "without", "join", "ask"):
        return _ask(argv)
    ap = argparse.ArgumentParser(prog="splice_map", description="Check splice map files: everything wrong at once, in plain words. Questions to the maps: device, need, without, join, ask.")
    ap.add_argument("do", choices=["check", "words"], help="check: read files; words: the words a map may use for gives, how, needs, offers, units")
    ap.add_argument("files", nargs="*", type=Path, help="map files; without any, the ones HS has")
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args(argv)
    if args.do == "words":
        words = {"gives": GIVES, "how": HOW, "needs.what": NEEDS, "offers.what": WHAT, "alone": ALONE, "then": THEN, "evidence.kind": KINDS, "units": sorted(UNITS), "counts": sorted(COUNTS)}
        print(json.dumps(words, indent=1, ensure_ascii=False) if args.json else "\n".join(f"{k}: {', '.join(v)}" for k, v in words.items()))
        return 0
    files = args.files or sorted(DATA.glob("*.json"))
    result = []
    for path in files:
        try:
            problems, notes = check(read(path), path.stem)
        except (OSError, ValueError) as exc:
            problems, notes = [str(exc)], []
        result.append({"file": str(path), "ok": not problems, "problems": problems, "look_again": notes})
    if args.json:
        print(json.dumps(result, indent=1, ensure_ascii=False))
    else:
        for row in result:
            print(f"{row['file']}: " + ("in order" if row["ok"] else f"{len(row['problems'])} to fix"))
            print("".join(f"  - {p}\n" for p in row["problems"]) + "".join(f"  look again: {n}\n" for n in row["look_again"]), end="")
        if not files:
            print("no map files")
    return 0 if files and all(r["ok"] for r in result) else 1


if __name__ == "__main__":
    sys.exit(main())
