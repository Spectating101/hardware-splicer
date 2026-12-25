"""Does the 3D model show the machine that was designed, or only blocks in its place?

    python -m hardware_splicer.assembly_quality design [--request request.txt]

``step_fit`` finds overlaps and loose parts; a few plain boxes pass it. This compares the assembly with the parts list and the request, and fails, naming the part:

* a physical machine with no ``*assembly*.step`` at all;
* a bought or salvaged part that has no body in the model, or is only plain boxes or cylinders;
* many of a thing drawn as one block: a row of keys, a bank of valves, or fewer than half of the keys, buttons or drawers the request counts;
* what moves, shown in one position only (``step_fit`` looks for clashes in the others);
* a socket with no room for its plug, or a button nobody can reach (``part_access``);
* a motor, pump, belt or anything else that moves the machine and is not there; and the thing the machine acts on (the tank, the curtain);
* made parts with no colour, and bodies with no name of their own.

What is left out on purpose is listed under ``not_asked`` with the reason: wire, glue and the like, fixings, and small parts that sit on a circuit board. Some
things really are plain: rods, tubes, sheets and mats are let through by their name, and anything else by a reason in ``plain``. Which body is which is read from
the ``.parts.json`` that ``machine_model`` writes, from ``model`` in machine.json, or else from the names in the file.

It does not judge beauty, or whether a shape is true to the real part: a stand-in with enough faces passes, and is listed as a stand-in when the model says so.
"""
from __future__ import annotations

import argparse
import json
import math
import re
import sys
from pathlib import Path
from typing import Any

from . import asked_for, design_papers, machine_model, part_models, run_cache

SCHEMA = "hardware_splicer.assembly_quality.v1"
BOUNDARY = ("Compares the model with the parts list and the request, by name and by the kind of faces. It does not judge beauty, nor whether a shape is that of the real part, "
            "and a complete model is not evidence that the machine works.")


# --- what the file holds (needs the CAD interpreter) ---------------------------------------------------------------------------------
def _plain(solid: Any) -> str | None:
    """'box' or 'cylinder' when a solid is no more than that, its edges broken or not."""
    faces = solid.Faces()
    if len(faces) > 30 or any(f.innerWires() for f in faces):
        return None
    volume, area = solid.Volume(), sum(f.Area() for f in faces) or 1.0
    flats, rounds = [], []
    for f in faces:
        kind = f.geomType()
        if kind == "PLANE":
            n, c = f.normalAt(), f.Center()
            flats.append((f.Area(), n, c.dot(n)))
        elif kind == "CYLINDER":
            surface = f._geomAdaptor()
            surface = surface.BasisSurface() if hasattr(surface, "BasisSurface") else surface  # a face cut out of a longer cylinder
            rounds.append((f.Area(), surface.Cylinder().Radius()))
    pairs, left = [], sorted(flats, key=lambda q: -q[0])
    while left:
        a, n, at = left.pop(0)
        other = next((q for q in left if q[1].dot(n) < -0.9999 and abs(q[0] - a) < 0.02 * a), None)
        if other:
            left.remove(other)
            pairs.append((a, n, at + other[2]))
    pairs.sort(key=lambda q: -q[0])
    for i in range(1, len(pairs) - 1):
        three = [pairs[0], pairs[i], pairs[i + 1]]
        if all(abs(p[1].dot(q[1])) < 0.001 for p, q in ((three[0], three[1]), (three[0], three[2]), (three[1], three[2]))):
            sides = [abs(p[2]) for p in three]
            # the volume says that it is a box; well-rounded edges take area from its six flats (a 9 mm keycap bar kept 0.76 of it), so ask for half
            if volume >= 0.9 * math.prod(sides) and sum(2 * p[0] for p in three) >= 0.5 * area:
                return "box"
    if rounds:
        r = max(rounds)[1]
        ends = [abs(p[2] + q[2]) for i, p in enumerate(flats) for q in flats[i + 1:] if p[1].dot(q[1]) < -0.9999 and min(p[0], q[0]) >= 0.4 * math.pi * r * r and max(p[0], q[0]) <= 1.01 * math.pi * r * r]
        if ends and volume >= 0.9 * math.pi * r * r * max(ends):
            return "cylinder"
    return None


def measure(step: str) -> dict[str, Any]:
    from . import step_fit

    rows = []
    for name, solid, colour, faces in step_fit._painted(Path(step)):
        if solid is None:
            rows.append({"body": name, "solid": False})
            continue
        b = solid.BoundingBox()
        rows.append({"body": name, "solid": True, "plain": _plain(solid), "coloured": colour is not None or bool(faces), "faces": len(solid.Faces()),
                     "size_mm": [round(v, 1) for v in (b.xlen, b.ylen, b.zlen)]})
    return {"file": Path(step).name, "bodies": rows}


# --- what the parts list asks for ----------------------------------------------------------------------------------------------------
_SUPPLIES = re.compile(r"\b(wires?|wiring|cables?|cords?|harness|hook-?up|cable ties?|zip ties?|heat.?shrink|solder|glue|adhesive|epoxy|tape|thermal paste|grease|lubricant|paint|filament|varnish|coating|labels?|stickers?|ferrules?|crimps?|dupont|"
                       r"passives|sealant|thread ?lock\w*|consumables?|sd card|shipping|delivery|licen[cs]e|cleaning|sleeving|silica gel|connector kit|connectors?|cable set|power cord|mains cord|usb cable|jumper)\b", re.I)
_FIXINGS = re.compile(r"\b(screws?|bolts?|nuts?|washers?|fasteners?|standoffs?|spacers?|t-?nuts?|(heat-?set )?inserts?|rivets?|fixings?|hardware kit|fastener kit|clips?|clamps?|magnets?|grommets?|glands?|dowels?|circlips?|shims?)\b", re.I)
_ON_BOARD = re.compile(r"\b(resistors?|capacitors?|diodes?|mosfets?|transistors?|sot-?\d*\w*|tqfp\w*|tssop\w*|soic\w*|dip-?\d+|qfn\w*|smd|0402|0603|0805|1206|crystal|inductors?|optocouplers?|optoisolators?|comparators?|op-?amps?|"
                       r"regulators?|tvs|zener|schottky|ferrite|ldo|ics?|triacs?|gate driver|fuses?|fuse ?holders?|polyfuse|ptc fuse|trim(mer|pot)s?|headers?|shunts?|snubber|varistors?|movs?|level shifter|eeprom|flash|breadboard|perfboard|stripboard|"
                       r"passive|sense resistor|flyback|leds?|amplifiers?|tactile|proto(?:type|typing)? ?boards?)\b", re.I)
_WHOLE = re.compile(r"\b(modules?|breakouts?|boards?|assembly|unit|enclosed|panel|din|kits?|strip light|led strip|display|relay)\b", re.I)
_NOT_THE_MOVER = re.compile(r"\b(guards?|grilles?|drivers?|controllers?|cables?|mounts?|brackets?|relays?|switch(es)?|sensors?|shields?|hoods?|ducts?|breakers?|contactors?|holders?|filters?|protect\w*|probes?|starters?|cover)\b", re.I)
_MOVES = re.compile(r"\b(motors?|gear ?motors?|steppers?|servos?|pumps?|fans?|blowers?|actuators?|solenoids?|valves?|belts?|pulleys?|lead ?screws?|ball ?screws?|conveyors?|wheels?|rotors?|augers?|impellers?|winch|propellers?|linear (rail|guide)s?|vibrators?|compressors?)\b", re.I)
# things that really are that plain, by the shape they are
_BARE = {"cylinder": re.compile(r"\b(rods?|shafts?|tubes?|tubing|pipes?|hoses?|bars?|dowels?|magnets?|discs?|disks?|plates?|18650|round cells?|hubs?|rollers?|pucks?)\b", re.I),
         "box": re.compile(r"\b(sheets?|plates?|bars?|foam|cork|felt|mats?|pads?|films?|foils?|acrylic|perspex|plywood|mdf|wood(en)?|timber|insulat\w*|rubber|strips?|glass|magnets?|wool|blocks?|tiles?|mesh|cloth|fabric|pouch|lipo|xps|eps)\b", re.I)}
_SOLID = re.compile(r"\b(enclosure|case|housing|cabinet|frame|bracket|extrusion|profile|chassis|heater|heating|element|mat|tank|reservoir|tray|plate|rail|bearing|door|lid|hopper|phone|box)\b", re.I)

# words that name the same thing in a parts list and in a model
_SAME = [set(w.split()) for w in (
    "psu adapter adaptor supply brick charger", "mcu controller uno nano arduino esp32 esp pico microcontroller teensy stm32 rp2040 atmega328p devkit micro32u4", "plc dvp controller", "pump", "motor stepper servo nema17 nema23 nema gearmotor gearbox 28byj",
    "fan blower", "heater heating element cartridge ptc mat film", "switch microswitch endstop limit", "button pushbutton", "estop emergency mushroom", "buzzer beeper sounder alarm siren", "relay", "ssr solid", "contactor", "terminal terminals",
    "enclosure box case housing cabinet shell casing", "display lcd oled screen hmi", "sensor probe thermistor ntc ds18b20 pt100 pt1000 thermocouple rtd", "rail extrusion profile 2020 2040 3030 4040 frame", "tube tubing hose pipe", "reservoir tank tub",
    "valve solenoid", "cutoff thermostat ksd301 ksd bimetal", "battery cell cells 18650", "lamp led light beacon indicator pilot", "insulation foam cork felt wool", "bracket mount angle holder", "belt", "pulley idler", "bearing", "rod shaft",
    "leadscrew", "coupler coupling", "pcb perfboard protoboard", "driver breakout", "buck converter", "float level", "solar pv", "camera", "phone smartphone handset device glass", "plate platen", "lid cover hood", "knob encoder potentiometer", "wheel caster",
    "hopper funnel", "inlet iec jack", "loadcell", "breaker mcb rcd", "meter ammeter voltmeter", "gauge", "hinge", "handle", "tray pan", "drum", "nozzle", "filter", "spring")]
_COMMON = set("with from for and the mm new used generic type style black white small large mini pack pcs set kit size only wide long low high power volt watt dc ac v2 rev model maker standard salvaged donor bought body part assembly plastic steel "
              "aluminium aluminum brass rubber clear module board unit bottom top left right front rear upper lower side".split())
_NAMELESS = re.compile(r"^(solid|part|body|shape|compound|component|object|mesh|feature|unnamed|none|null|asm|assembly|open cascade.*|=>.*|step|union|fusion|product|cut|extrude|\d*|(?=\w*\d)(box|cylinder))[\s_\-#~]*\d*(_part)?$", re.I)

# what a request may say a machine works on, and what a model may call it
_ACTED = [set(w.split()) for w in (
    "reservoir tank tub water", "bucket pail", "curtain curtains drape blind blinds", "door gate", "window louver vent", "drawer", "tray trays pan", "jar jars bottle bottles vial vials flask", "bag bags pouch pouches sleeve sleeves sack sacks",
    "platen plate", "crate crates carton cartons bin", "pot pots plant plants seedling seedlings herbs herb", "cup cups mug jug", "drum", "vat bath kettle cauldron", "dish dishes petri", "mold molds mould", "leaves leaf tea", "beans nibs", "eggs egg", "pond",
    "tins tin", "basket", "pipettes pipette")]


# Things that come in numbers, where each one can be seen: a block in the place of several shows none of them.
_MANY = [set(w.split()) for w in (
    "key keycap", "button pushbutton", "switch", "knob dial", "valve", "relay", "breaker", "fan", "pump", "motor", "servo", "wheel", "roller", "blade slat vane fin louver", "finger", "jar", "bottle", "cup", "vial", "tin", "pot", "egg", "pouch", "bag",
    "tray", "drawer", "shelf", "plate", "nozzle", "peg hook", "lamp led light", "gear", "spring")]
_COUNTED = [{"key", "keycap"}, {"button", "pushbutton"}, {"knob", "dial"}, {"drawer"}, {"shelf"}, {"wheel"}]  # parts of the thing itself, so a count in the request is of these
_TOGETHER = set("row rows bank banks array grid matrix layer column columns cluster group field pack".split())
_NOT_THEM = set("plate tray rack holder holders pcb board boards frame guide guides mount mounts bracket brackets mat strip case lid cover housing rail base deck panel bar cable wire driver drivers membrane plunger guard bezel".split())
_NUMBERS = {w: i for i, w in enumerate("three four five six seven eight nine ten eleven twelve".split(), 3)}


def _single(word: str) -> str:
    return {"shelves": "shelf", "switches": "switch", "pouches": "pouch", "knives": "knife"}.get(word) or (word[:-1] if len(word) > 3 and word.endswith("s") and not word.endswith("ss") else word)


def _plural(word: str) -> str:
    return "shelves" if word == "shelf" else word + ("es" if word.endswith(("ch", "s", "x")) else "s")


def _said_count(text: str, kind: set[str]) -> int:
    """The most of these the text counts ("60 to 68 keys" is 60, "a 104-key keyboard" 104), or 0."""
    most, names = 0, "|".join(sorted(kind))
    for m in re.finditer(rf"\b(\d{{1,3}}|{'|'.join(_NUMBERS)})(?:\s*(?:to|-|–)\s*\d{{1,3}})?(?:\s+(?:[a-z]+\s+)?(?:{names}|shelve)s\b|-(?:{names})\b(?!\s*roll))", text, re.I):
        most = max(most, _NUMBERS.get(m[1].lower()) or int(m[1]))
    return most


def _as_one(things: dict[str, list[dict]], context: set[str], request: str) -> list[str]:
    """Many of a thing drawn as one block. By what the design calls its bodies (``left_keycap_row_1``, ``SHELF valves``), and by the counts in the request:
    a body with few faces is one thing however long it is."""
    out, blocks = [], {}
    few = lambda b: bool(b["plain"]) or b.get("faces", 0) <= 30  # noqa: E731
    base = lambda n: re.sub(r"-\d+$", "", n)  # noqa: E731
    alike: dict[str, int] = {}
    for n, bs in things.items():
        alike[base(n)] = alike.get(base(n), 0) + len(bs)
    for n, bs in things.items():
        words = _words(re.sub(r"_?stand-in", "", base(n)))
        if n in context or words & _NOT_THEM or len(bs) > 2 or not all(few(b) for b in bs):
            continue
        for kind in _MANY:
            one, several = words & kind, {w for w in words - kind if _single(w) in kind}
            if (one or several) and words & _TOGETHER or several and alike[base(n)] < 3:
                blocks.setdefault(sorted(_single(w) for w in one | several)[0], []).append(n)
                break
    for word, names in blocks.items():
        out.append(f"{_listed(names, 4)}: {'one block stands' if len(names) == 1 else f'{len(names)} blocks, each standing'} for several {_plural(word)}; draw every {word} by itself (copies in hs_machine_model repeats one)")
    counted = asked_for.wanted(request)
    keyboard = bool(re.search(r"\bkeyboards?\b", counted, re.I)) and bool(_wants_keyboard(counted))
    for kind in _COUNTED:
        said = _said_count(request if keyboard and "key" in kind else counted, kind) or (40 if keyboard and "key" in kind else 0)
        if said < 3:
            continue
        shown = sum(1 if few(b) else max(1, b["faces"] // 10) for n, bs in things.items() if n not in context for b in bs
                    if (w := {_single(q) for q in _words(b["body"].split("/", 1)[-1])}) & kind and not w & _NOT_THEM)
        word = sorted(kind)[0]
        if shown * 2 < said:
            out.append(f"the machine has {said} {_plural(word)} or more, and the model shows {shown or 'none'}: draw every {word} by itself, where it is")
    return out


def _wants_keyboard(request: str) -> bool:
    from . import form_check

    return "keyboard" in form_check.kinds_for(request) and not re.search(r"\bmacro\s?pad\b", request, re.I)


def _text(line: dict[str, Any]) -> str:
    return str(line.get("item") or line.get("description") or line.get("name") or line.get("part") or line.get("part_number") or "")


def _head(text: str) -> str:
    """What the line is, before it says what it is for."""
    return re.split(r"\s*[(,;:]|\s+(?:for|with|from|on|in|at|of|across|between|near|incl\w*|plus|via|c/w)\s+|\s\+\s", re.sub(r"^\(.*?\)\s*", "", text), maxsplit=1)[0]


def _words(text: str) -> set[str]:
    return {w for w in re.split(r"[^a-z0-9]+", re.sub(r"([a-z])([A-Z])", r"\1 \2", text).lower()) if len(w) > 1}


def asks(line: dict[str, Any], has_board: bool = True) -> tuple[bool, str]:
    """(must the model show this line, why not)."""
    text, head = _text(line), _head(_text(line))
    if design_papers.is_delivery(text):
        return False, "what the sending costs has no body"
    if _mover(text) and (not _FIXINGS.search(head) or re.search(r"screw", head, re.I)):
        return True, ""
    if _SUPPLIES.search(head):
        return False, "wire, glue and other supplies need no body"
    if _FIXINGS.search(head) and not re.search(r"\b(bracket|enclosure|plate|frame)\b", head, re.I):
        return False, "screws and other fixings: welcome in the model, not asked for"
    if _ON_BOARD.search(text) and not _WHOLE.search(head):
        return False, "a small part that sits on a circuit board"
    if len(head) < len(text) and _SUPPLIES.search(text) and not _words(head) & set().union(*_SAME):
        return False, "wire, glue and other supplies need no body"
    return True, ""


def _thing(body: str) -> str:
    """The part a body belongs to: the first level under the file's own name."""
    path = body.split("/")
    return path[1] if len(path) > 1 else re.sub(r"[#~]\d+$", "", path[0])


def _stem(words: set[str]) -> set[str]:
    more = {w[:-1] for w in words if len(w) > 3 and w.endswith("s")} | {w[:-3] + "f" for w in words if len(w) > 4 and w.endswith("ves")}
    known = set().union(*_SAME)
    return words | more | {k for w in words if w not in known for k in known if len(k) > 3 and w.endswith(k)}  # heatplate is a plate


def _mover(text: str) -> bool:
    """Whether the line is a thing that moves the machine, not one that guards, drives or holds it."""
    head = _head(text)
    return bool(_MOVES.search(head)) and not _NOT_THE_MOVER.search(head) and not _ON_BOARD.search(head) or bool(re.search(r"\b(lead|ball|trapezoidal) ?screw", text, re.I))


def _match(line: dict[str, Any], names: dict[str, set[str]]) -> tuple[list[str], bool]:
    """(the things in the model whose names fit this line, whether that is certain enough to judge them). First its part number, then what kind of thing it
    is, then a telling word of its own; words further on in the line speak of other things too, so what they find is only a guess."""
    number = re.sub(r"[^a-z0-9]", "", str(line.get("part_number") or "").lower())
    if len(number) >= 4:
        got = [n for n in names if number in re.sub(r"[^a-z0-9]", "", n.lower())]
        if got:
            return got, True
    every = set().union(*_SAME)
    head, text = _stem(_words(_head(_text(line)))), _stem(_words(_text(line)))
    kind = part_models.match(_text(line))
    if kind and not head & every:
        head |= _words(part_models.KINDS[kind]["title"].split(",")[0]) & every
    for words, sure in ((head, True), (text, False)):
        groups = [g for g in _SAME if g & words]
        got = [n for n, w in names.items() if any(g & w for g in groups)]
        if len(got) > 1:  # of several, those that share a telling word as well
            got = [n for n in got if (names[n] & text) - _COMMON - {"controller"}] or got
        if got:
            return got, sure
        own = {w for w in words if (len(w) > 3 or len(w) > 2 and re.search(r"[a-z]\d|\d[a-z]", w)) and not re.fullmatch(r"\d+\w{0,3}", w)} - _COMMON
        got = [n for n, w in names.items() if own & w]
        if got:
            return got, sure
    return [], True


def _listed(names: list[str], most: int = 6) -> str:
    names = list(dict.fromkeys(names))
    return ", ".join(names[:most]) + (f" and {len(names) - most} more" if len(names) > most else "")


def physical(bom: list[dict[str, Any]], machine: dict[str, Any]) -> bool:
    """A machine with parts outside a circuit board: something that moves, heats, holds or encloses."""
    if machine.get("enclosure"):
        return True
    return any(_mover(_text(q)) or _SOLID.search(_head(_text(q))) for q in bom)


def judge(measured: list[dict[str, Any]], bom: list[dict[str, Any]], declared: dict[str, Any], request: str = "", must_declare: bool = False) -> dict[str, Any]:
    """What is missing or only a block, from each assembly's bodies as ``measure`` gives them. ``declared``: parts (as machine_model writes them), shows, plain,
    not_shown, acts_on or acts_on_nothing, moves, poses, one_pose."""
    failures, notes, not_asked, unsure = [], [], [], []
    bodies = [b for m in measured for b in m["bodies"] if b["solid"]]
    things: dict[str, list[dict]] = {}
    for b in bodies:
        things.setdefault(_thing(b["body"]), []).append(b)
    names = {n: _stem(set().union(*(_words(q["body"].split("/", 1)[-1]) for q in bs))) for n, bs in things.items()}
    listed = {str(p.get("label") or p.get("name")): p for p in declared.get("parts") or []}
    copy = lambda n: re.sub(r"-\d+$", "", n)  # noqa: E731
    by_bom: dict[str, list[str]] = {}
    for n in things:
        row = listed.get(copy(n)) or listed.get(n)
        if row and row.get("bom"):
            by_bom.setdefault(str(row["bom"]), []).append(n)
    for number, where in (declared.get("shows") or {}).items():
        where = where if isinstance(where, list) else [where]
        # the name the designer gave, with or without the "_stand-in" HS adds to it; a name that is not there undoes no link that is
        found = [n for n in things if any(str(w) in (n, copy(n), copy(n).removesuffix("_stand-in")) or str(w) in names[n] or any(str(w) == q["body"].split("/")[-1] for q in things[n]) for w in where)]
        if found:
            by_bom[str(number)] = found
    plain_why = {str(k): str(v) for k, v in (declared.get("plain") or {}).items() if str(v).strip()}
    left_out = {str(k): str(v) for k, v in (declared.get("not_shown") or {}).items() if str(v).strip()}
    context = {n for n in things if (listed.get(copy(n)) or {}).get("context")}

    bought: set[str] = set()
    for line in bom:
        if not isinstance(line, dict):
            continue
        number, item = str(line.get("part_number") or ""), _text(line)
        short = item if len(item) <= 80 else item[:77].rsplit(" ", 1)[0] + "..."
        got, sure = (by_bom[number], True) if by_bom.get(number) else _match(line, names)
        got = [n for n in got if n not in context or number in by_bom]
        needed, why = asks(line)
        moves = _mover(item)
        if not got:
            if not needed:
                not_asked.append({"part": short, "why": why})
            elif number in left_out and not moves:
                not_asked.append({"part": short, "why": f"the designer says: {left_out[number]}"})
            else:
                failures.append(f"{short}: it is in the parts list" + (" and moves the machine" if moves else "") + ", but nothing in the model shows it"
                                + ("; if a body has it under another name, say which in model.shows in machine.json" if must_declare else ""))
            continue
        if not sure:
            if needed and must_declare:
                failures.append(f"{short}: say which body shows it (bom in hs_machine_model, or model.shows in machine.json); HS cannot tell by the names")
            elif needed:
                unsure.append(f"{short}: may be {_listed(got, 3)}; the names do not say")
            else:
                not_asked.append({"part": short, "why": why})
            continue
        made = bool(re.search(r"\b(3d[- ]?print\w*|printed|in-house|custom|laser[- ]?cut|machined|bent|made)\b", f"{item} {line.get('maker')}", re.I))
        if not made and (needed or number in by_bom or _FIXINGS.search(" ".join(names[got[0]]))):
            bought.update(got)
        if not needed or made and not moves:  # a bracket somebody cuts may be a plain block; a pump is not one, whoever makes it
            continue
        mine = [b for n in got for b in things[n]]
        qty = line.get("qty")
        if number in by_bom and isinstance(qty, (int, float)) and qty > len(got) > 0:
            notes.append(f"{short}: {qty:g} in the parts list, {len(got)} in the model")
        ours = all((listed.get(copy(n)) or {}).get("from") == "part" for n in got)  # hs_part_model's own shape: a heater cartridge is three cylinders
        if all(b["plain"] for b in mine) and (len(mine) < 3 or not ours):
            shape = " and a ".join(sorted({b["plain"] for b in mine})) + (f" ({len(mine)} of them)" if len(mine) > 2 else "")
            reason = next((plain_why[k] for k in (number, item, *got, *(copy(n) for n in got), *(str((listed.get(copy(n)) or {}).get("name")) for n in got)) if k in plain_why), None)
            bare = next((q for q in (_BARE[k].search(_head(item)) for k in {b["plain"] for b in mine}) if q), None)
            if reason:
                notes.append(f"{short}: a plain {shape}, because {reason}")
            elif bare:
                notes.append(f"{short}: a plain {shape}, as {bare.group(0).lower()} is")
            else:
                failures.append(f"{short}: only a plain {shape} in the model ({_listed(got, 3)}). Use hs_part_model for its real shape, or say in plain why it really is one")

    failures += _as_one(things, context, request)

    # what the machine works on
    wanted = [str(w) for w in declared.get("acts_on") or []]
    labels = {str(p.get("name")): str(p.get("label")) for p in declared.get("parts") or []}
    gone = [w for w in wanted if not (labels.get(w, w) in things or w in names or any(_stem(_words(w)) <= n for n in names.values()))]
    if gone:
        failures.append(f"the design says the machine acts on {_listed(gone)}, but the model does not show it")
    if not wanted:
        said = _stem(_words(request))
        asked = [g for g in _ACTED if g & said]
        shown = [g for g in asked if any(g & n and not n & {"pcb", "board"} for n in names.values())]
        if asked and not shown:
            word = [next(w for w in re.findall(r"[a-z0-9]+", request.lower()) if w in g or w.rstrip("s") in g) for g in asked]
            failures.append(f"the request is about {_listed(word, 3)}, but nothing in the model shows what the machine acts on")
        elif must_declare and not asked and str(declared.get("acts_on_nothing") or "").strip():
            notes.append(f"acts on nothing outside itself: {declared['acts_on_nothing']}")
        elif must_declare and not asked:
            failures.append("say what the machine acts on (acts_on in hs_machine_model, or model.acts_on in machine.json) and show it in the model; if there is no such thing, give the reason in acts_on_nothing")
        elif not asked:
            unsure.append("what the machine acts on: neither the request's words nor the design say it in a way HS can read")
    still = [w for w in declared.get("moves") or [] if not (labels.get(str(w), str(w)) in things or any(_stem(_words(str(w))) <= n for n in names.values()))]
    if still:
        failures.append(f"the design says {_listed([str(w) for w in still])} moves, but the model does not show it")
    elif idle := machine_model.one_position(declared):
        (failures if must_declare else unsure).append(machine_model.ask_for_poses(idle))
    failures += [str(f) for f in declared.get("no_room") or []]
    needed = [str(f) for f in declared.get("room_asked") or [] if declared.get("plugged_in") and ".usb:" in str(f)]
    failures += [f"{f} (this machine speaks to a phone or computer over that socket)" for f in needed]
    unsure += [str(f) for f in declared.get("room_asked") or [] if str(f) not in needed]
    notes += [str(n) for n in declared.get("room_notes") or []]
    notes += [f"{n} is tried in one position only, because {w}" for n, w in (declared.get("one_pose") or {}).items() if str(w).strip()]

    # names and colours of what is made
    nameless = [b["body"] for b in bodies if all(_NAMELESS.match(re.sub(r"[#~]\d+$", "", q)) for q in (b["body"].split("/")[1:] or [b["body"]]))]
    if nameless:
        failures.append(f"{len(nameless)} of {len(bodies)} bodies have no name that says what they are ({_listed([n.split('/')[-1] for n in nameless], 4)})")
    own = [b for n, bs in things.items() if n not in bought and n not in context for b in bs]
    grey = [b["body"].split("/", 1)[-1] for b in own if not b["coloured"]]
    if grey:
        failures.append(f"{len(grey)} made parts have no colour ({_listed(grey, 5)}): give each the colour of its material")
    blocks = [b["body"].split("/", 1)[-1] for b in own if b["plain"]]
    if len(blocks) > 1 and len(blocks) > 0.5 * len(own):
        notes.append(f"{len(blocks)} of {len(own)} made parts are plain blocks ({_listed(blocks, 5)}): real ones have broken edges, seams and fixings")
    stand_ins = [n for n in things if "stand-in" in n or (listed.get(copy(n)) or {}).get("stand_in")]
    return {"schema": SCHEMA, "ok": not failures, "failures": failures, "notes": notes, "unsure": unsure, "not_asked": not_asked, "stand_ins": list(dict.fromkeys(copy(n) for n in stand_ins)),
            "bodies": len(bodies), "things": len(things), "claim_boundary": BOUNDARY}


def _load(path: Path) -> dict[str, Any]:
    try:
        got = json.loads(path.read_text(encoding="utf-8"))
        return got if isinstance(got, dict) else {}
    except (OSError, ValueError):
        return {}


def check(design_dir: Path | str, machine: dict[str, Any] | None = None, request: str = "", must_declare: bool = False) -> dict[str, Any]:
    """The whole check of a design folder."""
    from .engineering_toolbelt import _native_function

    design = Path(design_dir).resolve()
    machine = machine if machine is not None else _load(design / "machine.json")
    bom = [q for q in (machine.get("bom") or machine.get("bom_lines") or []) if isinstance(q, dict)]
    steps = sorted(p for p in design.rglob("*") if p.is_file() and re.search(r"assembly[^/]*\.(step|stp)$", p.name, re.I))
    if not steps:
        if not bom:
            return {"schema": SCHEMA, "ok": not must_declare, "failures": ["there is no parts list in machine.json and no 3D model"] if must_declare else [], "notes": [], "unsure": ["whether this is a machine: machine.json has no parts list"],
                    "not_asked": [], "stand_ins": [], "bodies": 0, "things": 0, "claim_boundary": BOUNDARY}
        if not physical(bom, machine):
            return {"schema": SCHEMA, "ok": True, "failures": [], "notes": ["circuit parts only: no assembly asked for"], "unsure": [], "not_asked": [], "stand_ins": [], "bodies": 0, "things": 0, "claim_boundary": BOUNDARY}
        return {"schema": SCHEMA, "ok": False, "failures": ["there is no 3D model of the machine: make design/cad/assembly.step with hs_machine_model"], "notes": [], "unsure": [], "not_asked": [], "stand_ins": [], "bodies": 0, "things": 0,
                "claim_boundary": BOUNDARY}
    declared: dict[str, Any] = {}
    for extra in [_load(p.with_suffix(".parts.json")) for p in steps] + [machine.get("model") if isinstance(machine.get("model"), dict) else {}]:
        for k, v in extra.items():
            if isinstance(v, dict) and isinstance(declared.get(k), dict):
                declared[k] = {**declared[k], **v}
            elif isinstance(v, list) and isinstance(declared.get(k), list):
                declared[k] = declared[k] + v
            else:
                declared[k] = v
    try:
        measured = [run_cache.through(run_cache.key("measure", ("assembly_quality.py", "step_fit.py"), run_cache.of_files([p])),
                                      lambda p=p: _native_function("assembly_quality", "measure", {"step": str(p)}, timeout=300)) for p in steps]
    except (RuntimeError, OSError, ValueError) as exc:
        return {"schema": SCHEMA, "ok": False, "failures": [str(exc) if isinstance(exc, TimeoutError) else f"the assembly could not be read: {str(exc)[:200]}"], "notes": [], "unsure": [], "not_asked": [], "stand_ins": [], "bodies": 0, "things": 0, "claim_boundary": BOUNDARY}
    signals = ((machine.get("function") or {}).get("behaviour") or {}).get("signals") if isinstance(machine.get("function"), dict) else None
    declared["plugged_in"] = isinstance(signals, dict) and any(isinstance(s, dict) and any(str(k).startswith("hid") for k in s) for s in signals.values())
    return {**judge(measured, bom, declared, request, must_declare), "files": [p.relative_to(design).as_posix() for p in steps]}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("design", type=Path)
    ap.add_argument("--request", default="", help="the client's words, or a file with them")
    ns = ap.parse_args(argv)
    words = Path(ns.request).read_text(encoding="utf-8") if ns.request and len(ns.request) < 300 and Path(ns.request).is_file() else ns.request
    got = check(ns.design, request=words)
    print(json.dumps(got, indent=1, ensure_ascii=False))
    return 0 if got["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
