"""What voltage a part stands, and whether a schematic gives one of them more.

    PYTHONPATH=src python -m hardware_splicer.part_limits board.net

A 3.3 V sensor drawn on +5 V passed the schematic review with "0 to stop" on 24 Dec 2026, because only a language model was asked. No judgement is needed to
see it, only the part's limit. Where a limit comes from, in this order:

1. ``data/part_limits.json``: one maker's document for each part, its words quoted; then the ``limits`` in ``board_facts``, the library of whole boards;
2. KiCad's own library, whose descriptions give the supply range of most sensors, radios, memories and controllers ("I2C and SPI interface, 1.71-3.6V").

A part neither knows is counted and named: "0 to stop" with four parts of unknown limit is not the same as "0 to stop".

* ``supply_above_limit``: a supply pin on a net whose voltage HS knows (a rail's name, a battery, a fixed regulator, a divider) above the part's limit;
* ``signal_above_limit``: a signal pin of a part whose pin limit is known, pulled up to more, tied to more, or driven straight by an output on 4.5 V or more.

A ready-made board is not its chip: a sensor board may carry a regulator, so its chip's figure is not held against it. Where ``board_facts`` knows the board, its
pins are held to that (``board_wiring``): a level, two outputs on a net, a missing pull-up or ground.
"""
from __future__ import annotations

import functools
import json
import re
import sys
from pathlib import Path
from typing import Any

SCHEMA = "hardware_splicer.part_limits.v1"
_DESCRIBED = re.compile(r"^(?:Sensor|MCU_(?!Module)|RF_|Memory_|Timer_RTC)")
_RANGE = re.compile(r"(?<![\d.])(\d+(?:\.\d+)?)\s*V?\s*(?:-|–|to|\.\.\.?)\s*\+?(\d+(?:\.\d+)?)\s*V(?![A-Za-z]*\s*(?:out|bus|prog))\b", re.I)
_SUPPLY_NAME = re.compile(r"^(?:V_?CC\w*|V_?DD\w*|[ADP]VDD\w*|VDD?A|VS|V\+|\+?V|VIN|VBAT|IOVDD\d*|3V3|3\.3V|VLOGIC)$", re.I)
_NOT_THE_CHIPS = re.compile(r"^(?:VIN|VBUS|VUSB|VSYS|\+?5V\w*|RAW|USB\w*|VM\w*|VBB\w*|VOUT\w*)$", re.I)
# a net named after a rail that only tells about it: VBUS_SENSE behind a divider, PG_15V_N, VBUS_FET_OFF
_ABOUT_A_RAIL = re.compile(r"SENSE|SNS|DET|PRES|GOOD|(?:^|[_/])PG|(?:^|_)EN(?:_|$)|_?(?:ON|OFF)$|FET|MON|ADC|DIV|FAULT|FLT|STAT|VALID|_OK|ALERT|_N$|CTRL|SEL|SW$", re.I)
_CLAMPS = re.compile(r"\bTVS\b|\bESD\b|USBLC|suppress", re.I)
_FIVE_VOLT_BOARD = re.compile(r"arduino[ _]?(?:uno|nano(?!.{0,6}(?:33|esp|every.{0,3}33))|mega|leonardo|micro)", re.I)


@functools.lru_cache(maxsize=1)
def library() -> list[dict[str, Any]]:
    from .board_facts import limits

    own = json.loads((Path(__file__).with_name("data") / "part_limits.json").read_text(encoding="utf-8"))["parts"]
    return own + [p for p in limits() if p["id"] not in {q["id"] for q in own}]


def named(text: str, first: bool = False) -> dict[str, Any] | None:
    """The entry of HS's own library a text names, with ``is_board`` where its words say that it is a ready-made board. ``first``: only where the text
    begins with it, as a part's marking does; "PiBot Pro (ESP32)" is not an ESP32."""
    for p in library():
        if m := re.search(rf"{'^' if first else ''}(?<![A-Za-z0-9])(?:{p['match']})(?![A-Za-z0-9])", text, re.I):
            rest = text[:m.start()] + " " + text[m.end():]
            return {**p, "is_board": bool(p.get("board") and re.search(rf"(?<![A-Za-z0-9])(?:{p['board']})(?![A-Za-z0-9])", rest if p["id"] != "RP2040" else text, re.I))}
    return None


def from_description(library_name: str, name: str, description: str) -> dict[str, Any] | None:
    """The supply range a KiCad library writes of a part, if it writes exactly one."""
    if not _DESCRIBED.match(library_name or ""):
        return None
    ranges = {(float(a), float(b)) for a, b in _RANGE.findall(description or "") if 1.0 <= float(a) < float(b) <= 60}
    if len(ranges) != 1:
        return None
    top = ranges.pop()[1]
    return {"id": name, "what": "part", "kind": "chip", "supply": {"work_v": top}, "is_board": False, "source": {"url": f"KiCad's library, {library_name}:{name}", "quote": description}}


def quoted_of(comp: dict[str, Any]) -> dict[str, Any] | None:
    """HS's own entry for a drawn part, with whose word it is: a maker's sheet, or the library of ready-made boards."""
    fields = comp.get("fields") or {}
    marks = [str(x).strip().replace("_", " ") for x in (comp.get("value"), *(v for k, v in fields.items() if re.search(r"mpn|part ?n", k, re.I)), comp.get("part")) if x]
    hit = next((h for m in marks if (h := named(m, first=True))), None)
    return {**hit, "sure": "board" if hit["is_board"] else "quoted"} if hit else None


def of(comp: dict[str, Any]) -> dict[str, Any] | None:
    """What HS knows of a part drawn in a schematic: its own quoted entry with all its pins, else what ``part_facts`` answers."""
    from . import part_facts

    if hit := quoted_of(comp):
        return hit
    rails = part_facts.answers(comp)
    if not any(what.split("@")[0] in part_facts.LIMITS for what in rails):
        return None
    first = next(iter(rails.values()))
    return {"id": first["of"], "what": "part", "kind": "facts", "rails": rails, "supply": {"work_v": first["value"]}, "is_board": False, "sure": first["sure"], "source": first["source"]}


_INPUT_NAME = re.compile(r"^(?:[AP]?V_?IN\w*|IN|VI|VBUS|VUSB|VSYS|\+?5V\w*|RAW)$", re.I)
_MOTOR_NAME = re.compile(r"^(?:VM\w*|VBB\w*|VMOT\w*|VS|PVDD\w*)$", re.I)
_SIDE = {"supply_a": re.compile(r"^V_?(?:CC|DD)_?\(?A\)?$", re.I), "supply_b": re.compile(r"^V_?(?:CC|DD)_?\(?B\)?$", re.I)}
_LOW_SIDE = re.compile(r"^(?:V-|V_?EE|[AD]?V_?SS\w*|VS-|-V|-VS|VCC-|VDD-)$", re.I)


def _rail_of(fn: str, all_of_it: set[str], rails: dict[str, Any], low: float) -> dict[str, Any] | None:
    """Which of a part's limits a supply pin is held to, by the pin's own name. None where the figure could be about another pin: one "supply voltage" of a chip
    with VDD, VDDIO and VBAT is the figure of one of them, and nobody says of which."""
    if named_pin := next((a for what, a in rails.items() if what.lower() == f"supply@{fn}".lower()), None):
        return named_pin
    for side, name in _SIDE.items():
        if side in rails and name.match(fn):
            return rails[side]
    if "motor" in rails and _MOTOR_NAME.match(fn):
        return rails["motor"]
    inputs = {f for f in all_of_it if _INPUT_NAME.match(f)}
    if "input" in rails:
        return rails["input"] if fn in inputs and len(inputs) == 1 else None
    if len(all_of_it) != 1:
        return None
    if low < 0:  # between a plus and a minus rail only a figure for the whole span says anything
        return rails.get("both") or (rails["supply"] if "supply" in rails and rails["supply"].get("span") else None)
    return rails.get("supply") or rails.get("both")


def described(comp: dict[str, Any]) -> dict[str, Any] | None:
    """The supply range KiCad's library writes of a drawn part."""
    if hit := from_description(str(comp.get("lib") or ""), str(comp.get("part") or ""), str(comp.get("description") or "")):
        return hit
    from . import part_lookup

    if re.fullmatch(r"(?=.*[A-Za-z]{2,}\d{2,})\S{4,40}", str(comp.get("value") or "")) and part_lookup.libraries_available():
        match = next((m for m in part_lookup.lookup_part(comp["value"])["matches"] if m["tier"] == "exact"), None)
        if match:
            return from_description(match["library"], match["name"], match["description"])
    return None


def _volts(net: str, volts: dict[str, dict[str, Any]]) -> float | None:
    got = volts.get(net)
    if got is None or got["kind"] == "rail" and _ABOUT_A_RAIL.search(net.split("/")[-1]):
        return None
    return max(got["v"], got.get("max") or got["v"])


def _pulled_to(net: str, comps: dict[str, Any], nets: dict[str, Any], ends: dict[tuple[str, str], str], volts: dict[str, dict[str, Any]]) -> tuple[float, str] | None:
    """(the voltage a net rests at, the resistor) where resistors only pull it up. With one to ground or to a lower rail it is a divider, left to ``net_voltages``."""
    from .kicad_design_review import _kind

    seen = []
    for n in nets[net]:
        them = comps.get(n["ref"], {})
        if not them or them.get("not_fitted") or _kind(them, n["ref"]) != "resistor":
            continue
        far = next((ends.get((n["ref"], p)) for p in ("1", "2") if p != n["pin"]), None)
        if far is None or far == net:
            continue
        if (v := _volts(far, volts)) is None:
            return None  # it leads somewhere HS cannot follow
        seen.append((v, n["ref"]))
    return max(seen) if seen and min(v for v, _ in seen) > 0 and len({v for v, _ in seen}) == 1 else None


def _source(limit: dict[str, Any]) -> str:
    return f"{limit['source']['url']}: \"{limit['source']['quote']}\""


def review(model: dict[str, Any]) -> dict[str, Any]:
    """{findings, powered, unknown, no_voltage}: what stands on too much, and how many parts HS cannot say it of."""
    from .kicad_design_review import GROUND, _is_connector, _kind
    from .kicad_level_check import NOT_PUSH_PULL, _part_text, _role, supplies
    from .net_voltages import infer

    comps, nets = model["components"], model["nets"]
    volts, level = infer(model), supplies(comps, nets)
    findings: list[dict[str, Any]] = []
    powered, unknown, dark, asked = [], [], [], []
    ends = {(n["ref"], n["pin"]): net for net, nodes in nets.items() for n in nodes}
    pins: dict[str, list[tuple[str, dict[str, str]]]] = {}
    for net, nodes in nets.items():
        for n in nodes:
            pins.setdefault(n["ref"], []).append((net, n))

    def say(severity: str, rule: str, message: str, basis: str, refs: list[str], net: str) -> None:
        findings.append({"severity": severity, "rule": rule, "message": message, "basis": basis, "components": refs, "net": net})

    for ref, comp in comps.items():
        if comp.get("not_fitted") or ref.startswith("#") or _is_connector(comp) or _kind(comp, ref) in ("resistor", "capacitor", "pmos", "nmos", "usb_c") or _CLAMPS.search(f"{comp.get('value')} {comp.get('part')} {comp.get('description')}") or re.match(r"(?:R|C|L|D|J|P|SW|TP|JP|F|FB|H|Q|BT|Y|X)\d", ref):
            continue
        fed = [(net, n) for net, n in pins.get(ref, []) if not GROUND.search(net) and not GROUND.search(n["function"] or "")
               and (n["type"].startswith("power_in") or n["type"] in ("passive", "unspecified", "input", "bidirectional") and _SUPPLY_NAME.match(n["function"] or "")) and len(nets[net]) > 1]
        if not fed:
            continue
        powered.append(ref)
        limit = of(comp)
        who = f"{ref} ({comp.get('value') or comp.get('part')})"
        if limit is None or limit["is_board"]:
            unknown.append(ref)
            continue
        ways = [(limit.get("pins"), limit["supply"])] + ([(limit["logic"]["pins"], limit["logic"])] if limit.get("logic") else [])
        told = held = False
        if limit["kind"] == "facts":
            low = _low_side(pins[ref], volts, GROUND)
            supplies_of_it = {m["function"] or "" for at, m in pins[ref] if (m["type"].startswith("power_in") or (at, m) in fed) and not GROUND.search(m["function"] or "") and not _LOW_SIDE.match(m["function"] or "")}
            for net, n in fed:
                fn, v = n["function"] or "", _volts(net, volts)
                if v is None or low is None or fn not in supplies_of_it:
                    continue
                rail = _rail_of(fn, supplies_of_it, limit["rails"], low)
                if rail is None:
                    continue
                told, over, judge = True, v - low, rail["judge"]
                held = held or judge is not None
                if over <= rail["value"] * 1.02:
                    continue
                gets = f"{who} pin {n['pin']} ({fn or 'supply'}) is on {net}, {v:g} V" + (f", with {low:g} V on its other side" if low else "")
                if judge is not None and over > judge["value"] * 1.02:
                    dies = (limit["rails"].get(rail["what"].replace("supply", "supply_abs", 1)) or {}).get("judge") if rail["what"].split("@")[0] == "supply" else None
                    most = dies["value"] if dies and dies["value"] >= judge["value"] else None
                    say("error" if over > (most or judge["value"] * 1.1) else "warning", "supply_above_limit",
                        f"{gets}, and " + (f"never survives more than {most:g} V" if most and over > most else f"is made for {judge['value']:g} V at the most") + ". Feed it from a lower rail, or through a regulator.",
                        _source(dies if most and over > most else judge), [ref], net)
                elif judge is None or judge["sure"] != "quoted":  # a figure quoted from the maker's sheet is not put in question by a shop's list
                    say("warning", "supply_limit_to_check", f"{gets}. {rail['says']}. Look into the maker's sheet before you order.", rail["source"].get("sheet") or rail["source"]["url"], [ref], net)
            if not told:
                dark.append(ref)
            elif not held:
                asked.append(ref)
            if any(w.split("@")[0] in ("pin_abs", "pin_over_supply") for w in limit["rails"]):
                own = [_volts(net, volts) for net, _ in fed]
                _signals(ref, who, _pin_limits(limit["rails"], max(own) if own and None not in own else None), comps, nets, pins[ref], volts, level, ends, say, (GROUND, NOT_PUSH_PULL, _part_text, _role))
            continue
        for net, n in fed:
            fn = n["function"] or ""
            way = next((s for rx, s in ways if (re.fullmatch(rx, fn, re.I) if rx else limit["kind"] == "converter" or not _NOT_THE_CHIPS.match(fn))), None)
            v = _volts(net, volts)
            if way is None or v is None:
                continue
            told = True
            work, most = way["work_v"], way.get("abs_v")
            if v <= work * 1.02:
                continue
            say("error" if v > (most or work * 1.1) else "warning", "supply_above_limit",
                f"{who} pin {n['pin']} ({fn or 'supply'}) is on {net}, {v:g} V, and " + (f"never survives more than {most:g} V" if most and v > most else f"is made for {work:g} V at the most") + ". Feed it from a lower rail, or through a regulator.",
                _source(limit), [ref], net)
        if not told:
            dark.append(ref)
        if limit.get("pin_v"):
            _signals(ref, who, lambda fn: (limit["pin_v"], _source(limit)), comps, nets, pins[ref], volts, level, ends, say, (GROUND, NOT_PUSH_PULL, _part_text, _role))
    from . import board_wiring

    told = {(f["components"][0], f["net"]) for f in findings}
    for r in board_wiring.of_schematic(model, volts):
        if r["level"] != "wrong" or any(ref == q for ref, _ in told for q in r["refs"]) and r["rule"] == "supply_too_high":
            continue
        net = next((n for n, nodes in nets.items() if len({x["ref"] for x in nodes} & set(r["refs"])) == len(r["refs"]) and n in r["says"]), next((n for n, nodes in nets.items() if set(r["refs"]) <= {x["ref"] for x in nodes}), ""))
        say("error", f"board_{r['rule']}", f"{r['says']} ({r['on']}). It passes when {r['passes_when']}.", r["from"] or "board_facts", r["refs"], net)
    unknown = [ref for ref in unknown if not board_wiring.knows({**comps[ref], "ref": ref})]
    return {"findings": findings, "powered": powered, "unknown": sorted(unknown), "no_voltage": sorted(dark), "only_asked": sorted(asked)}


def _low_side(mine: list[tuple[str, dict[str, str]]], volts: dict[str, dict[str, Any]], ground: re.Pattern[str]) -> float | None:
    """What a part's lower supply pin is on: 0 V on ground or without such a pin, a negative rail, or None where HS cannot tell."""
    for net, n in mine:
        if _LOW_SIDE.match(n["function"] or "") and not ground.search(net):
            v = _volts(net, volts)
            return v if v is not None and v <= 0 else None
    return 0.0


# Pins that carry logic by their names. A sheet's one figure for "any other pin" is held against these only: a sense input, a switch node or an analog
# input of the same chip often stands far more, or less, and has a row of its own.
_LOGIC_NAME = re.compile(r"^[~/n]?\{?(?:SDA|SCL|SCK|SCLK|CLK|MOSI|MISO|SDI|SDO|DIN|CS|NCS|CE|OE\d?|OE[AB]?|DIR\d?|EN\d?|ENABLE|SHDN|RESET|RST|NRST|INT[AB]?|ALERT|ADDR|LE|SEL\d?|SLEEP|NSLEEP|STEP|TXD?|RXD?|DE|RE|WP|HOLD|ON)\}?(?:/\w+)?$", re.I)


def _pin_limits(rails: dict[str, Any], own: float | None) -> Any:
    """What a signal pin stands, by quoted lines only: a fixed voltage, or so much above the part's own supply (``own``, None where HS cannot tell it)."""
    by_name = {w.lower(): a["judge"] for w, a in rails.items() if a["judge"]}

    def most(fn: str) -> tuple[float, str] | None:
        named = [by_name.get(f"{w}@{fn}".lower()) for w in ("pin_abs", "pin_over_supply")]
        if not any(named) and not _LOGIC_NAME.match(fn):
            return None
        fixed, over = named if any(named) else (by_name.get("pin_abs"), by_name.get("pin_over_supply"))
        if over and own is None:
            return None
        found = [(fixed["value"], _source(fixed))] if fixed else []
        found += [(own + over["value"], f"{_source(over)}, on its {own:g} V")] if over else []
        return min(found) if found else None
    return most


def _signals(ref: str, who: str, most_of: Any, comps: dict[str, Any], nets: dict[str, Any], mine: list[tuple[str, dict[str, str]]], volts: dict[str, Any], level: dict[str, float], ends: dict[tuple[str, str], str], say: Any, kit: tuple[Any, ...]) -> None:
    ground, not_push_pull, part_text, role = kit
    for net, n in mine:
        fn = n["function"] or ""
        if n["type"].startswith("power") or ground.search(net) or ground.search(fn) or _SUPPLY_NAME.match(fn) or _NOT_THE_CHIPS.match(fn) or re.search(r"\bANT|\bLNA|XTAL|\bRF", fn, re.I):
            continue
        if (found := most_of(fn)) is None:
            continue
        most, source = found
        v, by = _volts(net, volts), (volts.get(net) or {}).get("basis") or "net name"
        if v is None and (up := _pulled_to(net, comps, nets, ends, volts)):
            v, by = up[0], f"{up[1]} pulls it up"
        if v is not None and v > most * 1.02:
            say("error", "signal_above_limit", f"{who} pin {n['pin']} ({fn or 'signal'}) sits at {v:g} V on {net}, and its pins take {most:g} V. Pull it up to the part's own supply, or put a level shifter or a divider between.",
                f"{source}; {by}", [ref], net)
            continue
        if role(n, comps[ref]) not in ("receives", "both"):
            continue
        for other in nets[net]:
            if other["ref"] == ref or other["ref"] not in comps or comps[other["ref"]].get("not_fitted"):
                continue
            them = comps[other["ref"]]
            board = bool(_FIVE_VOLT_BOARD.search(part_text(them).replace("_", " ")))
            at = 5.0 if board else level.get(other["ref"])
            drives = role(other, them) == "drives" and not not_push_pull.search(other["function"] or "") or board and n["type"] == "input"
            if at and at > most * 1.02 and at >= 4.5 and drives:
                say("error", "signal_above_limit", f"{other['ref']} ({them.get('value')}) runs on {at:g} V and drives {who} pin {n['pin']} ({fn or 'input'}) straight, which takes {most:g} V. Put a level shifter or a divider between.",
                    source, [ref, other["ref"]], net)
                break


def in_words(got: dict[str, Any]) -> str:
    """How far "nothing found" goes: the half sentence that stands beside a count."""
    if not got.get("powered"):
        return ""
    names = lambda refs: ", ".join(refs[:6]) + (f" and {len(refs) - 6} more" if len(refs) > 6 else "")  # noqa: E731
    out = []
    if got["unknown"]:
        out.append(f"HS knows no voltage limit for {len(got['unknown'])} of {len(got['powered'])} powered parts ({names(got['unknown'])})")
    if got["no_voltage"]:
        out.append(f"{len(got['no_voltage'])} {'is' if len(got['no_voltage']) == 1 else 'are'} fed from a net whose voltage HS cannot tell ({names(got['no_voltage'])})")
    if got.get("only_asked"):
        out.append(f"for {len(got['only_asked'])} the limit is only what a shop's list says")
    return "; ".join(out) or f"all {len(got['powered'])} powered parts held to a known voltage limit"


def main(argv: list[str] | None = None) -> int:
    from .kicad_design_review import parse_netlist

    args = sys.argv[1:] if argv is None else argv
    if len(args) != 1:
        print(__doc__, file=sys.stderr)
        return 2
    got = review(parse_netlist(Path(args[0]).read_text(encoding="utf-8", errors="replace")))
    print(json.dumps({**got, "says": in_words(got)}, indent=1, ensure_ascii=False))
    return 1 if any(f["severity"] == "error" for f in got["findings"]) else 0


if __name__ == "__main__":
    raise SystemExit(main())
