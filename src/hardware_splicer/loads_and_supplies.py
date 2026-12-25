"""Would this design burn something, or starve? Read from its parts list and wiring, before anything runs or is bought.

    PYTHONPATH=src python -m hardware_splicer.loads_and_supplies design/machine.json

HS runs the firmware with pins that never tire and supplies that never sag, so on 24 Dec 2026 four designs passed that would have failed on the bench: a 0.4 A fan
straight on an Arduino pin, 45 V into a converter for 40 V, a 1.2 W supply for a 2.3 W machine, and a printer's mains supply out of its case. Four rules:

* ``pins``: what an output pin feeds without a driver between takes no more than the pin gives (20 mA advised, 40 mA absolute on an Arduino);
* ``inputs``: no converter, driver or module gets more volts than it stands, at the highest voltage the design itself accepts from its supply;
* ``power``: the supply gives what the design says it draws, and a converter does not give more than it takes;
* ``cases``: a mains supply stays in its closed case.

Each gives failures, and what is **not tested** as a question the designer can answer ("how is PUMP-1 driven?"). Silence means the rule was applied and held. Figures come
from the design's own lines (``draws``, ``feeds``, ``measure``, ``requires``), limits from ``part_limits`` or the line's own words.
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path
from typing import Any

from . import part_limits, signal_match
from .suite_failure import failure

AT = "design/machine.json bom"
PIN_MA = (20, 40)
_LOAD = re.compile(r"\b(?:pumps?|motors?|fans?|blowers?|coolers?|solenoids?|(?:electric|solenoid|water|air|gas|pinch) valves?|heaters?|heating (?:pad|element|mat|film|cartridge|wire)s?|bulbs?|electromagnets?|(?:electric|magnetic|door) locks?|LED strips?"
                   r"|peltiers?|TEC1\S*|horns?|sirens?)\b|水泵|馬達|马达|風扇|风扇|電磁閥|电磁阀|加熱|加热|燈條|灯条", re.I)
_NOT_THE_LOAD = re.compile(r"\b(?:brackets?|mounts?|damper|screws?|bolts?|cables?|couplers?|couplings?|pulleys?|gears?|heat ?sinks?|covers?|belts?|guards?|grilles?|filters?|holders?|clamps?|hoses?|tubes?|tubing|sensors?|thermostats?|thermistors?|probes?|fuses?|breakers?|capacitors?|diodes?|varistors?|housings?|hulls?|fixtures?|ducts?|plenums?|wheels?|insulation|terminals?|lever-?nuts?|toggles?|switch(?:es)?|buttons?|liners?|"
                          r"enclosures?|box(?:es)?|labels?|knobs?|resistors?|power supply|adapters?|converters?|plates?|wires?|leads?|connectors?|cut-?(?:off|out)s?|shafts?|mounting|controllers?|boards?|modules?|kits?)\b", re.I)
_SWITCH = re.compile(r"mosfet|transistor|\bBJT\b|\bSSR\b|solid[- ]state relay|triac|h[- ]?bridge|\bdrivers?\b|\bESC\b|speed controller|contactor|smart (?:plug|socket|outlet)|remote socket|motor (?:shield|control)|relay (?:module|board|shield)|optocoupler|PC817"
                     r"|\b(?:DRV88\d\d|TB6612\w*|L29[38]\w*|ULN2\d{3}\w*|IR[LF]\w*\d+\w*|AO[34D]\d+\w*|2N[37]\d+\w*|TIP1\d\d|S8050|BC\d{3}|LR7843|A4988|TMC\d{4}|TB6[56]\d\d|DM\d{3}|BTS7960\w*)\b|繼電器模|继电器模|場效|场效|電晶體|晶体管|驅動|驱动|開關模組|开关模块", re.I)
_RELAY = re.compile(r"\brelays?\b|繼電器|继电器", re.I)
_BOARD = re.compile(r"\b(?:modules?|boards?|shields?|channels?|\d-?ch)\b|模組|模块", re.I)
_TAKES_A_SIGNAL = re.compile(r"\bservos?\b|\bESC\b|WS281\d|SK6812|neopixel|addressable|\bdisplay\b|\bLCD\b|\bOLED\b|\bPWM fan\b|4[- ]?(?:wire|pin)\b.{0,12}\bfan|\bmodules?\b|\bremote\b|optocoupler|PC817|模組|模块", re.I)
_SMALL = re.compile(r"\bLED\b(?!.{0,6}(?:strip|tape|bulb|lamp))|\bbuzzers?\b|\bpiezo|\bbeeper\b|indicator|蜂鳴器|蜂鸣器", re.I)
_DIRECT = re.compile(r"\b(?:straight|direct(?:ly)?)\b|\b(?:wires?|leads?|red|plus|positive|anode|\+)\b[^.;]{0,30}\b(?:on|to|from|at|in|into)\s+(?:the\s+)?(?:pin\s*|GPIO\s*|IO|D|A)\d+\b", re.I)
_NOT_DIRECT = re.compile(r"\b(?:not|never|no)\b[^.;]{0,20}\b(?:straight|direct)", re.I)
_DIODE = re.compile(r"\bdiodes?\b|1N400\d|1N58\d\d|SS\d4|二極體|二极管", re.I)
_NOT_A_CONVERTER = re.compile(r"\bair\b|pneumatic|pressure|\bgas\b|\bvacuum\b|mosfet|transistor|diode|schottky|inductor|capacitor|controller|\bsignal\b|analog|logic level|level (?:shifter|converter)|\bPWM to\b|heat ?sink|\bUSB\b[^,;]{0,12}\b(?:serial|UART|TTL)|氣壓|空氣", re.I)
_MAINS_LOAD = re.compile(r"(?<![\d.])(?:1[0-2]\d|2[0-4]\d)\s*V(?:A\.?C)?\b|\bA\.?C\.? (?:SSR|motor|heater|mains|load|power)|\bmains\b|triac|\bSSR\b|solid[- ]state relay", re.I)
_CONVERTER = re.compile(r"step[- ]?(?:up|down)|\bbuck\b|\bboost\b|\bDC-?DC\b|\bconverter\b|\bregulator\b|降壓|降压|升壓|升压", re.I)
_SOURCE = re.compile(r"\bsuppl(?:y|ies)\b|\bAC-?DC\b|\bPSU\b|(?:\bpower|\bA\.?C\.?|\bwall|plug-?in|\bmains|\bDC|\d ?V)\b(?:[^.;,]|\.\d){0,40}\badapt[eo]r|\badapt[eo]r\b[^.;,]{0,12}\d ?V|(?:phone|wall|USB|laptop|mains) charger|power brick|\bbatter(?:y|ies)\b|power ?bank|電源|变压器|變壓器|充電器|充电器", re.I)
_NOT_A_SOURCE = re.compile(r"\bBQ\d+|\bIC\b|breakout|OTG|USB-?C?\w* (?:plug|socket)|\bto USB|\bholder\b|\bcables?\b|\bcharger (?:board|module|chip)|TP4056|protection|breakers?\b|terminals?\b|\bwires?\b|\bhull\b|filters?\b|controller|\bleads?\b(?!-?acid)|\bconnectors?\b|\bsockets?\b|\bjack\b|plug adapt", re.I)
_MAINS = re.compile(r"mains|\bA\.?C\.?\b|1[01]0 ?(?:-|to|~)? ?\d* ?V|2[23]0 ?V|printer|laptop|\bATX\b|\bPC\b|router|phone charger|wall charger|USB charger|adapt[eo]r|power brick|\bPSU\b|power supply", re.I)
_BARE = re.compile(r"\b(?:bare|naked|exposed|opened|stripped|de-?cased|uncased|caseless)\b|\bopen(?:ed)? up\b|\b(?:without|no) (?:its |the |a )?(?:case|casing|housing|cover|enclosure|shell)\b"
                   r"|\b(?:out of|removed from|taken from|freed from) (?:its |the )?(?:(?:closed |plastic )?(?:case|casing|housing|shell|enclosure))\b|\b(?:circuit )?board (?:taken )?(?:out of|from|of) (?:the|a|an|its)\b[^.;]{0,40}\b(?:supply|adapt[eo]r|charger|PSU)\b"
                   r"|\b(?:case|casing|housing|shell) (?:is )?(?:removed|taken off|cut open|opened)\b", re.I)
_SHUT = re.compile(r"\b(?:never|not|don'?t|do not|must not|nobody|without) (?:be )?(?:\w+ )?(?:open\w*|bare|exposed|taken? (?:out|apart)|remov\w+)|\bstays? (?:shut|closed|in)\b|\b(?:un)?opened: ?false|\bunopened\b", re.I)
_VOLTS = re.compile(r"(?<![\d.])(\d+(?:\.\d+)?)\s*V(?:DC)?\b(?!\s*A\.?C)", re.I)
_RANGE_IN = re.compile(r"(?<![\d.])(\d+(?:\.\d+)?)\s*V?\s*(?:-|–|~|to)\s*(\d+(?:\.\d+)?)\s*V(?:DC)?\s*(?:in\b|input)|input\D{0,12}(\d+(?:\.\d+)?)\s*V?\s*(?:-|–|~|to)\s*(\d+(?:\.\d+)?)\s*V", re.I)


def _words(line: dict[str, Any]) -> str:
    return " ".join(str(line.get(k) or "") for k in ("part_number", "item", "part", "name", "description", "function"))


def _head(line: dict[str, Any]) -> str:
    """What a line calls the thing itself: "Schottky diode, across the fan" is a diode."""
    said = str(line.get("item") or line.get("part") or line.get("name") or line.get("description") or line.get("part_number") or "")
    parts = [x for x in re.split(r"[,;()]| (?:for|to|with|from|across|on|in|that|which|under|beside|driven|against) ", said) if x.strip()]
    first = next((i for i, x in enumerate(parts) if re.search(r"[A-Za-z]{4,}|[\u4e00-\u9fff]{2}", x)), 0)  # "12 V DC 5 A, power supply": the figures come first
    return " ".join(parts[:first + 1])


def _name(line: dict[str, Any]) -> str:
    return str(line.get("part_number") or line.get("item") or line.get("part") or "a part")


def _number(value: Any) -> float | None:
    return float(value) if isinstance(value, (int, float)) and not isinstance(value, bool) else None


def _rows(line: dict[str, Any], key: str) -> list[dict[str, Any]]:
    got = line.get(key)
    return [r for r in (got if isinstance(got, list) else [got]) if isinstance(r, dict)]


def _measured(line: dict[str, Any], unit: str) -> dict[str, float] | None:
    """{assumed, from, to} of what the person will measure on the part, in V or A. The first that is the part's own output or label, not a small internal one."""
    for r in _rows(line, "measure"):
        scale = {unit: 1.0, "m" + unit: 1e-3}.get(str(r.get("unit") or "").strip())
        mid = _number(r.get("assumed"))
        if scale is None or mid is None or re.search(r"stand-?by|control|signal|drop|ripple|\bleak", str(r.get("what") or ""), re.I):
            continue
        ends = [_number(r.get(k)) for k in ("works_from", "works_to")]
        return {"assumed": mid * scale, "from": (mid if ends[0] is None else ends[0]) * scale, "to": (mid if ends[1] is None else ends[1]) * scale}
    return None


def takes_a(line: dict[str, Any]) -> float | None:
    """The amps one piece takes, by its own line: ``draws``, a measurement, or its words ("5 V 0.4 A fan")."""
    if drawn := [a for r in _rows(line, "draws") if (a := _number(r.get("a"))) is not None]:
        return max(drawn)
    if got := _measured(line, "A"):
        return got["assumed"]
    said = re.findall(r"(?<![\d.])(\d+(?:\.\d+)?)\s*(m)?A\b(?!h)", _words(line))
    return float(said[0][0]) * (1e-3 if said[0][1] else 1.0) if len(said) == 1 else None


def is_load(line: dict[str, Any]) -> bool:
    """Something that turns, pumps, heats or pulls; its bracket, driver or supply is not."""
    text, head = _words(line), _head(line)
    return bool(_LOAD.search(head)) and not _NOT_THE_LOAD.search(_LOAD.sub(" ", head)) and not _SWITCH.search(head) and not _RELAY.search(head) and not _TAKES_A_SIGNAL.search(text)


def switches(line: dict[str, Any]) -> bool:
    """A part that stands between a pin and a load. A bare relay does not: its own coil takes more than a pin gives."""
    text = _words(line)
    return bool(_SWITCH.search(text)) or bool(_RELAY.search(text) and _BOARD.search(text))


# ------------------------------------------------------------------------------------------------------------------------ what a pin feeds

def _controller(mj: dict[str, Any], bom: list[dict[str, Any]], key: Any) -> tuple[str, tuple[float, float], set[str]] | None:
    """(name, (advised, absolute) mA of a pin, the words it is known by). None for a controller with outputs made for loads (a PLC, 24 V I/O)."""
    from . import firmware_sim

    several = mj.get("controllers") if isinstance(mj.get("controllers"), dict) else {}
    c = several.get(key) if several else mj.get("controller")
    cat = str((c or {}).get("catalog_id") or (c or {}).get("fqbn") or "") if isinstance(c, dict) else ""
    known = firmware_sim.controller(cat) if cat else None
    if known is not None:
        if float(known.get("analog_full_scale_v") or 5) > 5:
            return None
        return known["name"].split("(")[0].strip(), PIN_MA, set()
    if re.search(r"plc|delta_|mitsubishi|siemens", cat, re.I):
        return None
    for text in [cat.replace("_", " ").replace(":", " "), *(_words(b) for b in bom)]:
        if (hit := part_limits.named(text)) and hit.get("pin_ma"):
            return hit["what"], tuple(hit["pin_ma"]), set()  # type: ignore[return-value]
    return "the controller", PIN_MA, set()


def _between(how: str, line: dict[str, Any], bom: list[dict[str, Any]]) -> bool:
    """Whether the wiring (or the load's own ``driven_by``) names something in the list that switches it."""
    others = [b for b in bom if b is not line and switches(b)]
    if not others:
        return False
    by = line.get("driven_by")
    said = f"{how} {by.get('by') if isinstance(by, dict) else by or ''}"
    return bool(_SWITCH.search(said) or _RELAY.search(said)) or any(str(b.get("part_number") or "\0").lower() in said.lower() for b in others)


def _missing(line: dict[str, Any], bom: list[dict[str, Any]], volts: float) -> str:
    turns = bool(re.search(r"motor|pump|fan|blower|cooler|solenoid|valve|lock|relay|magnet|馬達|泵|風扇", _words(line), re.I))
    diode = " and a diode across it (1N4007 or 1N5819, stripe to plus)" if turns and not any(_DIODE.search(_words(b)) for b in bom) else " and the diode across it" if turns else ""
    return (f"Missing between them: a transistor that a {volts:g} V pin switches fully (a logic-level MOSFET such as IRLZ44N), or a ready-made MOSFET, relay or motor driver board{diode}. "
            "List and price it, and name it in the signal's `how`")


def pins(mj: dict[str, Any], bom: Any, spec: dict[str, Any] | None = None) -> tuple[list[str], list[dict[str, str]]]:
    """(failures, not tested) for every output of the controller and every load in the list."""
    lines = [b for b in bom if isinstance(b, dict)] if isinstance(bom, list) else []
    fn = mj.get("function") if isinstance(mj.get("function"), dict) else {}
    b = fn.get("behaviour") if isinstance(fn.get("behaviour"), dict) else {}
    bound = b.get("signals") if isinstance(b.get("signals"), dict) else {}
    kinds = (spec or {}).get("signals") or {}
    by_number = {str(x.get("part_number")): x for x in lines if x.get("part_number")}
    fails: list[str] = []
    open_: list[dict[str, str]] = []
    met: set[str] = set()
    first = next(iter(mj["controllers"]), None) if isinstance(mj.get("controllers"), dict) else None
    ask = lambda what, why: open_.append({"kind": "drive", "quote": what, "why": why})  # noqa: E731
    everything = json.dumps([fn, [{k: v for k, v in x.items() if k in ("meets", "driven_by")} for x in lines]], ensure_ascii=False).lower()
    for name, row in bound.items():
        if not isinstance(row, dict) or "pin" not in row or "sensors" in row or isinstance(row.get("pin"), dict) or (kinds.get(name) or {"kind": "output"}).get("kind") != "output":
            continue
        if any(k in row for k in ("state", "key", "keys", "cable")):
            continue
        line, how = by_number.get(str(row.get("part_number"))), str(row.get("how") or "")
        if line is None:
            continue  # ``behaviour_checks.unsourced`` says so
        met.add(_name(line))
        ctl = _controller(mj, lines, row.get("controller", first))
        text = _words(line)
        if ctl is None or switches(line) or signal_match._CONTACT.search(text) or _TAKES_A_SIGNAL.search(text) or part_limits.named(text) and (part_limits.named(text) or {}).get("pin_ma"):
            continue
        board, (advised, most), _ = ctl
        amps, at = takes_a(line), f"function.behaviour.signals.{name}"
        if _between(how, line, lines) or (amps is not None and amps * 1000 <= advised):
            continue
        if amps is None and _SMALL.search(text):
            continue
        others = [_name(x) for x in lines if x is not line and switches(x)]
        if not others and (said := _SWITCH.search(how) or _RELAY.search(how)):
            fails.append(failure(f"{at}: its wiring says \"{said[0]}\" stands between pin {row['pin']} and {_name(line)}, and no line of the parts list is one. List and price it", at=f"design/machine.json {at}, {AT}", passes="the driver the wiring names is a line of the list"))
            continue
        direct = bool(_DIRECT.search(how)) and not _NOT_DIRECT.search(how)
        coil = bool(_RELAY.search(text))
        drain = f"takes {amps:g} A" if amps is not None else "is a relay's coil, which takes 30 to 90 mA," if coil else "takes far more than a pin gives"
        if (amps is not None or is_load(line) or coil) and (direct or not others):
            fails.append(failure(f"{at}: {_name(line)} {drain} and hangs straight on pin {row['pin']} of {board}, which gives {advised:g} mA and is destroyed above {most:g} mA. {_missing(line, lines, 5 if advised == 20 and most == 40 and 'ESP' not in board else 3.3)}",
                                 at=f"design/machine.json {at}, {AT}", off=f"{amps * 1000 - advised:.0f} mA too much" if amps is not None else "", passes="the pin only switches a listed driver, and the driver carries the load"))
        elif amps is not None or is_load(line) or coil:
            ask(f"how is {_name(line)} driven?", f"It {drain if amps is not None or coil else 'needs a driver'}, pin {row['pin']} of {board} gives {advised:g} mA, and its wiring (\"{how[:80]}\") names nothing between them. "
                f"The list has {', '.join(others[:3])}: say in `how` which of them switches it")
        else:
            ask(f"what does {_name(line)} take from pin {row['pin']}?", f"Nothing in the list says, and the pin gives {advised:g} mA. Write `draws` on its line, from its data sheet")
    if mj.get("controller") or mj.get("controllers"):
        loose = [x for x in lines if is_load(x) and _name(x) not in met and not _between("", x, lines) and str(x.get("part_number") or "\0").lower() not in everything]
        if loose and _controller(mj, lines, first) is not None:
            ask(f"how {'is' if len(loose) == 1 else 'are'} {', '.join(_name(x) for x in loose[:5])} driven?", "The list has it and the wiring never names it, so HS cannot tell what switches it or what carries its current. Name it in a signal's `how`, or write \"driven_by\": "
                "\"<part number of the driver, relay or switch>\" on its line")
    return fails, open_


# --------------------------------------------------------------------------------------------------------------- volts and watts of the supply

def _rail_volts(rail: str) -> float | None:
    m = re.search(r"(?<![\d.])(\d+)(?:[Vv](\d+)|\.(\d+)\s*V|\s*V)", str(rail))
    return float(f"{m[1]}.{m[2] or m[3] or 0}") if m else None


def is_converter(line: dict[str, Any]) -> bool:
    text, head = _words(line), _head(line)
    known = part_limits.named(text)
    if known:
        return known["kind"] == "converter" and known["id"] != "TP4056"
    return bool(_CONVERTER.search(head)) and not _NOT_A_CONVERTER.search(text)


def is_source(line: dict[str, Any]) -> bool:
    if is_converter(line):
        return False
    head = _head(line)
    return str(line.get("provides") or "") == "power_supply_mains" or bool(_SOURCE.search(head)) and not _NOT_A_SOURCE.search(head)


def volts_of(line: dict[str, Any]) -> tuple[float, float, float] | None:
    """(lowest, expected, highest) volts a supply gives, by what the design accepts of it."""
    if got := _measured(line, "V"):
        return got["from"], got["assumed"], got["to"]
    for key in ("select", "requires"):
        v = (line.get(key) or {}).get("v_out") if isinstance(line.get(key), dict) else None
        vs = [x for y in (v if isinstance(v, list) else [v]) if (x := _number(y)) is not None]
        if vs:
            return min(vs), vs[0] if len(vs) == 1 else sum(vs) / len(vs), max(vs)
    if rails := [v for r in _rows(line, "feeds") if (v := _rail_volts(str(r.get("rail")))) is not None]:
        return min(rails), rails[0], max(rails)
    from .net_voltages import _match_battery_text

    text = _words(line)
    if cell := _match_battery_text(text):
        return cell[0], cell[0], cell[1]
    said = {float(v) for v in _VOLTS.findall(text) if float(v) < 100}
    return (v := said.pop(), v, v) if len(said) == 1 else None


def _by_facts(line: dict[str, Any]) -> dict[str, Any] | None:
    """What ``part_facts`` answers of a bought part that HS's own library does not name: its input's limit, else its supply's."""
    from . import part_facts

    if not line.get("part_number") or part_limits.named(_words(line)):
        return None
    got = part_facts.answers({"value": str(line["part_number"]), "fields": {"LCSC": str(line["lcsc"])} if line.get("lcsc") else {}})
    return got.get("input") or got.get("supply")


def _limit_in(line: dict[str, Any]) -> tuple[float, str] | None:
    """(the highest volts its input takes, where that is from): its maker's figure, or the list's own words where they say less."""
    text, found = _words(line), []
    known = part_limits.named(text)
    if known and known["kind"] in ("converter", "driver"):
        found.append((known["supply"]["work_v"], f"{known['id']}, {part_limits._source(known)}"))
    if (fact := _by_facts(line)) and fact["judge"]:
        found.append((fact["judge"]["value"], f"{fact['judge']['of']}, {part_limits._source(fact['judge'])}"))
    found += [(float(b or d), "the list's own words") for _, b, _, d in _RANGE_IN.findall(text)]
    if not found:
        found = [(v, f"the line's own `rated`, {r.get('basis') or 'no basis'}") for r in _rows(line, "rated") if (v := _number(r.get("v_max"))) is not None]
    return min(found) if found else None


def _feeder(line: dict[str, Any], lines: list[dict[str, Any]]) -> dict[str, Any] | None:
    """What feeds a line: the part that feeds the rail it draws from, else the only supply there is."""
    rails = {str(r.get("rail")).lower() for r in _rows(line, "draws")}
    if rails:
        return next((x for x in lines if x is not line and rails & {str(r.get("rail")).lower() for r in _rows(x, "feeds")}), None)
    sources = [x for x in lines if x is not line and is_source(x)]
    return sources[0] if len(sources) == 1 else None


def inputs(bom: Any) -> tuple[list[str], list[dict[str, str]]]:
    """Whether every converter, driver and module stands the volts it gets."""
    lines = [b for b in bom if isinstance(b, dict)] if isinstance(bom, list) else []
    fails: list[str] = []
    open_: list[dict[str, str]] = []
    ask = lambda what, why: open_.append({"kind": "power", "quote": what, "why": why})  # noqa: E731
    for line in lines:
        text, name = _words(line), _name(line)
        known = part_limits.named(text)
        converter = is_converter(line)
        if converter:
            by = _feeder(line, lines)
            if by is None:
                ask(f"what feeds {name}?", "The list does not say, so HS cannot tell whether its input stands the voltage. Write \"draws\": {\"rail\": ..., \"a\": ...} on its line and \"feeds\" with the same rail on the supply's")
                continue
            volts = volts_of(by)
            if volts is None:
                ask(f"how many volts does {_name(by)} give to {name}?", "No line says. Write them in the supply's `measure`, or in its name")
                continue
            limit = _limit_in(line)
            if limit is None:
                fact = _by_facts(line)
                ask(f"how many volts does the input of {name} stand?", f"It gets up to {volts[2]:g} V from {_name(by)}. " + (f"{fact['says']}. " if fact else "") + "Write the range from its data sheet or shop page in its item, as in \"4 to 40 V in\"")
            elif volts[2] > limit[0] * 1.02:
                more = f", which you accept up to {volts[2]:g} V" if volts[2] > volts[1] else ""
                fails.append(failure(f"power: {_name(by)} gives {name} {volts[1]:g} V{more}, and its input takes {limit[0]:g} V at the most ({limit[1]})", at=f"{AT} {name} and {_name(by)}", off=f"{volts[2] - limit[0]:g} V too much",
                                     passes=f"the supply is refused above {limit[0]:g} V (works_to), or the converter takes more"))
            continue
        fact = _by_facts(line)
        for r in _rows(line, "draws"):
            v = _rail_volts(str(r.get("rail")))
            if v is not None and fact and not _BOARD.search(text) and v > fact["value"] * 1.02:
                if (judge := fact["judge"]) and v > judge["value"] * 1.02:
                    fails.append(failure(f"power: {name} is on {r.get('rail')}, {v:g} V, and takes {judge['value']:g} V at the most ({part_limits._source(judge)})", at=f"{AT} {name}", off=f"{v - judge['value']:g} V too much", passes=f"it is fed with {judge['value']:g} V or less"))
                elif not judge or judge["sure"] != "quoted":
                    ask(f"does {name} stand {v:g} V?", f"{fact['says']}. That is no maker's word: read the limit in its sheet")
            if v is None or known is None or known["kind"] == "converter":
                continue
            top = known["supply"]["work_v"]
            if v <= top * 1.02:
                continue
            if known.get("is_board") or _BOARD.search(text) and known["kind"] == "chip":
                if known.get("pin_ma") and v <= 5.5:
                    continue  # a controller board on its own 5 V pin
                ask(f"does the board of {name} stand {v:g} V?", f"The chip on it takes {top:g} V; {known.get('board_what') or 'whether the board has a regulator is not in the list'}. Read its shop page or its regulator's marking")
            else:
                fails.append(failure(f"power: {name} is on {r.get('rail')}, {v:g} V, and takes {top:g} V at the most ({part_limits._source(known)})", at=f"{AT} {name}", off=f"{v - top:g} V too much", passes=f"it is fed with {top:g} V or less"))
    return fails, open_


def _gives_a(line: dict[str, Any]) -> tuple[float, float, bool] | None:
    """(expected amps, least accepted, whether that is what it gives and not only what is asked of it)."""
    if got := _measured(line, "A"):
        return got["assumed"], got["from"], True
    if fed := [a for r in _rows(line, "feeds") if (a := _number(r.get("a"))) is not None]:
        return sum(fed), sum(fed), True
    for key in ("select", "requires"):
        a = (line.get(key) or {}).get("i_out_a") if isinstance(line.get(key), dict) else None
        got_a = [x for y in (a if isinstance(a, list) else [a]) if (x := _number(y)) is not None]
        if got_a:
            return min(got_a), min(got_a), key == "select"
    said = {float(v) * (1e-3 if m else 1) for v, m in re.findall(r"(?<![\d.])(\d+(?:\.\d+)?)\s*(m)?A\b(?!h)", _words(line))}
    return (a := said.pop(), a, True) if len(said) == 1 else None


def power(mj: dict[str, Any], bom: Any) -> tuple[list[str], list[dict[str, str]]]:
    """Whether the supplies give the watts the design says it draws, and no converter makes any."""
    lines = [b for b in bom if isinstance(b, dict)] if isinstance(bom, list) else []
    fails: list[str] = []
    open_: list[dict[str, str]] = []
    ask = lambda what, why: open_.append({"kind": "power", "quote": what, "why": why})  # noqa: E731
    for line in lines:
        if not is_converter(line):
            continue
        out = [(v, a * (_number(x.get("qty")) or 1)) for r in _rows(line, "feeds") for x in lines for d in _rows(x, "draws") if str(d.get("rail")).lower() == str(r.get("rail")).lower()
               and (v := _rail_volts(str(r.get("rail")))) is not None and (a := _number(d.get("a"))) is not None]
        into = [(v, a) for d in _rows(line, "draws") if (v := _rail_volts(str(d.get("rail")))) is not None and (a := _number(d.get("a"))) is not None]
        if out and into and (gives := sum(v * a for v, a in out)) > (takes := sum(v * a for v, a in into)) * 1.02:
            fails.append(failure(f"power: {_name(line)} is said to draw {takes:.2g} W and what hangs on it draws {gives:.2g} W: no converter gives more than it takes", at=f"{AT} {_name(line)} draws", passes=f"its draws come to {gives / 0.85:.2g} W or more, at 85 % efficiency"))
    budget = mj.get("power_budget") if isinstance(mj.get("power_budget"), dict) else {}
    steady, peak = _number(budget.get("sustained_load_w")), _number(budget.get("peak_load_w"))
    load = max([w for w in (steady, peak) if w is not None], default=None)
    if load is not None and not any(is_source(x) for x in lines):
        if load <= 2.5 and any(re.search(r"\bUSB\b", _words(x)) for x in lines):  # what every USB port gives: 0.5 A at 5 V
            return fails, open_
        ask("what feeds the machine?", f"It draws {load:g} W, and no line of the list is a supply or a battery HS can tell. List what it hangs on, owned or not, with its volts and amps")
        return fails, open_
    sources = [x for x in lines if is_source(x) and not re.search(r"batter|power ?bank|\bcell\b", _words(x), re.I)]
    if not sources or load is None or any(is_source(x) and x not in sources for x in lines):
        return fails, open_
    rows = [(x, volts_of(x), _gives_a(x)) for x in sources]
    dark = [_name(x) for x, v, a in rows if v is None or a is None]
    if dark:
        ask(f"how much power does {', '.join(dark)} give?", f"The design draws {load:g} W, and no line gives both volts and amps of the supply. Write them in its `measure` (its label) or in `feeds`")
        return fails, open_
    qty = lambda x: _number(x.get("qty")) or 1  # noqa: E731
    has = sum(v[1] * a[0] * qty(x) for x, v, a in rows if v and a)
    least = sum(v[0] * a[1] * qty(x) for x, v, a in rows if v and a)
    names = " and ".join(_name(x) for x, _, _ in rows)
    said = f"{names} {'give' if len(rows) > 1 else 'gives'} {has:.3g} W ({', '.join(f'{v[1]:g} V x {a[0]:g} A' for _, v, a in rows if v and a)})"
    beside = next((_name(x) for x in lines if x not in sources and _MAINS_LOAD.search(_words(x))), None)
    if has * 1.02 < load and (beside or not all(a[2] for _, _, a in rows if a)):
        why = f"{beside} takes its power from the mains and not through it, so HS cannot tell what is left for the supply" if beside else "that is what the design asks of it, not what its label says"
        ask(f"does the supply carry its share of the {load:g} W?", f"{said}; {why}. Write \"draws\" on each line it feeds and \"feeds\" on its own")
    elif has * 1.02 < (steady or load):
        fails.append(failure(f"power: {said} and the design draws {steady or load:g} W", at="design/machine.json power_budget, " + AT, off=f"{(steady or load) - has:.2g} W short", passes=f"the supply gives {load:g} W or more"))
    elif has * 1.02 < load:
        ask(f"does the supply stand the peak of {load:g} W?", f"{said}. Say in power_budget.basis how long the peak lasts and where it is drawn, or take a stronger supply")
    elif least * 1.02 < (steady or load):
        ask(f"would {names} still do at the lowest figures you accept?", f"Your own limits let {least:.2g} W pass, and the design draws {steady or load:g} W. Raise works_from on its volts or amps so that a supply that is too weak is refused")
    return fails, open_


_STORES = re.compile(r"\bbatter(?:y|ies)\b|\b(?:18650|21700|26650|14500|LiFePO4|LiPo|Li-?ion|NiMH|power ?banks?|super-?cap\w*)\b|\bcells?\b|電池|电池|行動電源", re.I)
_ONLY_NEAR = re.compile(r"\b(?:holders?|chargers?|charging|protection|BMS|clips?|snaps?|straps?|connectors?|plugs?|sockets?|leads?|cables?|trays?|box(?:es)?|cases?|boards?|modules?|testers?|gauges?|solar)\b|保護板|座|盒", re.I)


def _wh(line: dict[str, Any]) -> float | None:
    """The watt-hours one piece holds, as its own line says them."""
    for key in ("energy_wh", "capacity_wh", "usable_energy_wh"):
        if v := _number(line.get(key)):
            return v
    text = _words(line)
    volts = volts_of(line)
    volt = 3.7 if re.search(r"power ?bank|行動電源", text, re.I) else volts[1] if volts else 3.7 if re.search(r"18650|21700|26650|14500|LiPo|Li-?ion", text, re.I) else None
    for r in _rows(line, "measure"):
        unit, v = str(r.get("unit") or "").strip().lower(), _number(r.get("assumed"))
        if v and unit == "wh":
            return v
        if v and unit in ("mah", "ah") and volt:
            return v * (1e-3 if unit == "mah" else 1) * volt
    if m := re.search(r"(?<![\d.])(\d+(?:\.\d+)?)\s*Wh\b", text, re.I):
        return float(m[1])
    if (m := re.search(r"(?<![\d.])(\d+(?:\.\d+)?)\s*(m)?Ah\b", text, re.I)) and volt:
        return float(m[1]) * (1e-3 if m[2] else 1) * volt
    return None


def stored(mj: dict[str, Any], bom: Any) -> list[str]:
    """The energy a design counts on is in a battery of its list. A mains box asked for two hours passed on 24 Dec 2026 with 124 Wh "that the adapter delivers in a day"."""
    budget = mj.get("power_budget") if isinstance(mj.get("power_budget"), dict) else {}
    claim = _number(budget.get("usable_energy_wh"))
    if not claim:
        return []  # then the runtime is zero and fails by itself
    at, passes = "design/machine.json power_budget.usable_energy_wh", "a line of the list is the battery, says its mAh and V or its Wh, and holds that much"
    holds = [x for x in bom if isinstance(x, dict) and (str(x.get("provides") or "") == "battery_pack" or _STORES.search(_head(x)) and not _ONLY_NEAR.search(_head(x)))] if isinstance(bom, list) else []
    if not holds:
        return [failure(f"power: power_budget counts on {claim:g} Wh, and nothing in the parts list stores energy. If the machine runs from an adapter or the mains, no runtime applies: say so in notes.md and dispute this test, do not write in a figure", at=at, passes=passes)]
    if dark := [_name(x) for x in holds if _wh(x) is None]:
        return [failure(f"power: power_budget counts on {claim:g} Wh, and the line of {', '.join(dark)} does not say how much it holds", at=at, passes=passes)]
    has = sum((_wh(x) or 0.0) * (_number(x.get("qty")) or 1) for x in holds)
    if claim > has * 1.02:
        return [failure(f"power: power_budget counts on {claim:g} Wh, and {' and '.join(_name(x) for x in holds)} hold{'s' if len(holds) == 1 else ''} {has:.3g} Wh", at=at, off=f"{claim - has:.3g} Wh too much", passes=passes)]
    return []


def from_adapter(mj: dict[str, Any], bom: Any) -> list[str]:
    """For a machine that runs from an adapter: what it draws and its peak at start-up are given, and the adapter's own figures carry both."""
    budget = mj.get("power_budget") if isinstance(mj.get("power_budget"), dict) else {}
    steady, peak = _number(budget.get("sustained_load_w")), _number(budget.get("peak_load_w"))
    at = "design/machine.json power_budget"
    fails = []
    if not steady or not peak or peak < steady:
        fails.append(failure(f"power: this runs from an adapter: power_budget gives sustained_load_w {budget.get('sustained_load_w', 'missing')} and peak_load_w {budget.get('peak_load_w', 'missing')}", at=at,
                             passes="both are above 0, and the peak is the most it draws, the moment it is switched on included"))
    if len(str(budget.get("basis") or "").strip()) < 20:
        fails.append(failure("power: power_budget.basis does not say how the steady draw and the start-up peak were reached", at=at, passes="it names what draws the watts and what happens at switch-on"))
    lines = [x for x in bom if isinstance(x, dict) and is_source(x) and not _STORES.search(_head(x))] if isinstance(bom, list) else []
    if not lines:
        return [*fails, failure("power: this runs from an adapter, and no line of the list is one", at=AT, passes="the adapter is in the list, the client's own or a bought one, with its volts and amps")]
    rows = [(x, volts_of(x), _gives_a(x)) for x in lines]
    if dark := [_name(x) for x, v, a in rows if v is None or a is None]:
        return [*fails, failure(f"power: no line says how many volts and amps {', '.join(dark)} gives", at=AT, passes="its `measure` (what its label says) or its name gives both")]
    has = sum(v[1] * a[0] * (_number(x.get("qty")) or 1) for x, v, a in rows if v and a)
    if steady and peak and steady <= has * 1.02 < peak:
        fails.append(failure(f"power: {' and '.join(_name(x) for x in lines)} gives {has:.3g} W, and the machine takes {peak:g} W at its peak", at=at, off=f"{peak - has:.2g} W short",
                             passes="the adapter carries the start-up peak too, or the peak is made smaller (a soft start, loads switched on one after the other)"))
    return fails


def cases(bom: Any) -> list[str]:
    """Mains supplies that a line takes out of their case."""
    out = []
    for line in bom if isinstance(bom, list) else []:
        if not isinstance(line, dict):
            continue
        text = _words(line) + " " + " ".join(str(r.get("how") or "") for r in _rows(line, "meets"))
        mains = str(line.get("provides") or "") == "power_supply_mains" or _SOURCE.search(text) and _MAINS.search(text) and not re.search(r"batter|power ?bank|TP4056", text, re.I)
        if not mains or is_converter(line):
            continue
        plain = _SHUT.sub(" ", text)
        if m := _BARE.search(plain):
            out.append(failure(f"power: {_name(line)} is a mains supply out of its closed case (\"{m[0]}\"). Mains voltage lies open on such a board, its large capacitor stays charged after the plug is out, and touching it can kill", at=f"{AT} {_name(line)}",
                               passes="the supply is used whole and shut, through its own plug and output lead; otherwise take a closed adapter of the same volts and amps"))
    return out


def check(mj: Any, bom: Any, spec: dict[str, Any] | None = None) -> dict[str, Any]:
    """{failures, not_tested}, all four rules. ``failures`` of the pins start with the signal's name, the others with "power:"."""
    mj = mj if isinstance(mj, dict) else {}
    drive, how = pins(mj, bom, spec)
    volts, ask = inputs(bom)
    watts, more = power(mj, bom)
    return {"failures": [*drive, *volts, *watts, *cases(bom)], "not_tested": [*how, *ask, *more]}


def _by_the_boards(job: Path, mj: dict[str, Any], bom: Any) -> tuple[list[str], list[dict[str, str]]]:
    """The connections of a job's design held to what each board's pins give and stand (``board_wiring``)."""
    from . import board_wiring as bw, design_papers

    lines = [b for b in bom if isinstance(b, dict)] if isinstance(bom, list) else []
    if not bw.known(lines):
        return [], []
    got = bw.of_papers(design_papers.load(job / "design" if (job / "design").is_dir() else job))
    fails, asks = bw.as_failures(got, at="design/machine.json connections, or the wiring table of the guide")
    return list(fails), asks


def for_acceptance(job: Path, mj: Any, bom: Any, already: Any = (), only: tuple[str, ...] = ("pins", "supplies")) -> tuple[list[str], list[dict[str, Any]]]:
    """``check`` for a job's suite, with its function spec. ``already``: failures said of the same signals, which are not said twice."""
    path = Path(job) / "function_spec.json"
    spec = json.loads(path.read_text(encoding="utf-8")) if path.is_file() else None
    mj = mj if isinstance(mj, dict) else {}
    fails: list[str] = []
    asks: list[dict[str, str]] = []
    if "pins" in only:
        drive, asks = pins(mj, bom, spec)
        said = {str(f).split(": ")[0] for f in already}
        fails += [f for f in drive if f.split(": ")[0] not in said]
        wrong, more = _by_the_boards(Path(job), mj, bom)
        fails += [f for f in wrong if f not in already]
        asks = [*asks, *more]
    if "supplies" in only:
        volts, more = inputs(bom)
        watts, also = power(mj, bom)
        fails += [*volts, *watts, *cases(bom)]
        asks = [*asks, *more, *also]
    return fails, asks


def main(argv: list[str] | None = None) -> int:
    args = sys.argv[1:] if argv is None else argv
    if len(args) != 1:
        print(__doc__, file=sys.stderr)
        return 2
    mj = json.loads(Path(args[0]).read_text(encoding="utf-8"))
    got = check(mj, mj.get("bom") or mj.get("bom_lines"))
    print(json.dumps(got, indent=1, ensure_ascii=False, default=str))
    return 1 if got["failures"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
