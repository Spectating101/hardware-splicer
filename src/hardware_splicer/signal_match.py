"""Does the part that was bought or salvaged give the signal the firmware reads?

    python -m hardware_splicer.signal_match design/machine.json

HS's simulator moves the controller's pins itself, so firmware that reads a plain voltage passes although the sensor in the parts list answers with a pulse
or over I2C. A cat fountain passed four times that way on 24 Dec 2026, with two sensors of the wrong kind and a float switch standing on the bowl's rim.

For every sensor and switch in ``function.behaviour.signals`` this compares what the part puts on its wire (a level, a contact, a voltage, a pulse, data) with
what the design declares, and with whether the firmware pulls the pin up. Where a fact comes from, in this order:

1. HS's own library: ``data/part_signals.json`` (one source and its words for each part), then ``board_facts``, then the pins of the two part libraries (I2C and SPI);
2. the shop's own title for the part, as the price clerk recorded it: "NPN", "I2C", "low level trigger", "push button";
3. else the signal is **not shown**. That is never a pass and never an accusation: it is listed with what was not tested.

What the design says of its own part is no evidence. A circuit between the part and the pin (a comparator, an inverter) counts only if the parts list holds it;
HS cannot follow a signal through it, so the match is then not shown.
"""
from __future__ import annotations

import argparse
import functools
import json
import re
from pathlib import Path
from typing import Any

from . import price_evidence as pe

SCHEMA = "hardware_splicer.signal_match.v1"
OK, WRONG, NOT_SHOWN = "ok", "wrong", "not_shown"
BOUNDARY = "Compares kinds of signals and levels from data sheets and shop titles. It does not follow the wiring, and it is no measurement of the part in your hand."
SAYS = {"echo": "one pulse, as long as the sound's way there and back, after the firmware has sent a trigger pulse", "i2c": "data over I2C (two wires, SDA and SCL)",
        "spi": "data over SPI", "uart": "serial data", "one_wire": "data on one wire, in its own protocol", "clocked": "data clocked out bit by bit",
        "analog": "a voltage that follows the quantity", "pulses": "a train of pulses", "level": "a HIGH or LOW level", "open_collector": "a pull to ground, or nothing",
        "contact": "a contact that opens and closes", "passive": "a resistance, read as a voltage through a divider"}
DATA = {"echo", "i2c", "spi", "uart", "one_wire", "clocked"}
ON_OFF = {"level", "open_collector", "contact"}
# the circuit that can turn one kind of signal into another
_BETWEEN = re.compile(r"comparator|LM\s?[23]93|LM\s?339|op-?amp|LM\s?358|schmitt|74HC\w*14|inverter|optocoupler|opto-?isolator|PC817|level (?:shifter|converter)|transistor|2N\d{4}|S8050|BC5\d\d|比較器|比较器|光耦|電平轉換|电平转换", re.I)
_RESISTOR = re.compile(r"resistor|電阻|电阻|divider|passives", re.I)
_PULLED = re.compile(r"\bR\d+\b|pull(?:s|ed|ing|-| )*(?:up|down)|\d+(?:\.\d+)?\s?k(?:ohm|Ω)?\b|divider|resistor", re.I)
_CONTACT = re.compile(r"push[- ]?button|\bbuttons?\b|micro ?switch|limit switch|toggle|rocker switch|tactile|emergency stop|e-?stop|float switch|foot switch|key ?switch|lever switch|tilt switch|按鈕|按钮|按鍵|按键|微動|微动|限位開關|限位开关|搖頭開關|"
                      r"摇头开关|船型開關|船型开关|急停|浮球|輕觸|轻触", re.I)
_BY_HAND = re.compile(r"float|浮球|tilt|reed|磁簧", re.I)
_NOT_THE_SWITCH = re.compile(r"\b(?:cap|cover|guard|bracket|holder|label|box|mosfet|driver|sensor|module)\b|模組|模块|感測|传感", re.I)
_TITLE = [("i2c", re.compile(r"\bI2C\b|\bIIC\b|I²C", re.I)), ("spi", re.compile(r"\bSPI\b")), ("uart", re.compile(r"\bUART\b|RS-?485|RS-?232|\bTTL serial\b", re.I)), ("analog", re.compile(r"\banalog(?:ue)?\b|類比|模擬量|模拟量|模擬輸出|模拟输出", re.I))]
_LOW_IN = re.compile(r"low[- ]?(?:level)?[- ]?trigger|low[- ]level|active[- ]low|低電平|低电平", re.I)
_HIGH_IN = re.compile(r"high[- ]?(?:level)?[- ]?trigger|high[- ]level|active[- ]high|高電平|高电平", re.I)
_EITHER_IN = re.compile(r"高[/、]?低電平|高[/、]?低电平|high[/ ]?(?:and |or )?low", re.I)
_ABSENT = re.compile(r"(?:^|[\W_])(?:empty|dry|low|gone|leaves?|left|away|absent|missing|no|not|without|clear|open|lost|out)(?:[\W_]|$)", re.I)
_VESSEL = re.compile(r"(?:^|[\W_])(?:bowls?|tanks?|reservoirs?|buckets?|tubs?|pots?|jars?|jugs?|basins?|vats?|kettles?|cisterns?|bottles?|pails?|barrels?|troughs?|aquariums?|ponds?|sumps?)(?:[\W_]|$)", re.I)
_LEVEL_SENSOR = re.compile(r"float switch|liquid level|water level|level (?:sensor|switch|probe)|浮球|液位|水位", re.I)


@functools.lru_cache(maxsize=1)
def library() -> list[dict[str, Any]]:
    return json.loads((Path(__file__).with_name("data") / "part_signals.json").read_text(encoding="utf-8"))["parts"]


@functools.lru_cache(maxsize=1)
def _pins_library() -> dict[str, tuple[str, str]]:
    """chip marking -> (i2c or spi, which library says so). Other pin roles do not tell enough: an ultrasonic module's ECHO is a "digital out" there too."""
    from .device_plan import module_library
    from .pcb.module_registry import _load_library

    out: dict[str, tuple[str, str]] = {}
    for m in _load_library().values():
        roles = {str(p.get("role")) for p in m.get("pins") or []}
        chip = re.match(r"[a-z]+\d+\w*", str(m.get("id") or ""), re.I)
        kind = "i2c" if "i2c_sda" in roles else "spi" if "spi_miso" in roles else None
        if chip and kind and len(chip[0]) >= 5 and m.get("category") == "sensor":
            out[chip[0].split("_")[0].lower()] = (kind, f"HS's part library, {m.get('id')}")
    for m in module_library()["modules"]:
        for c in m.get("chips") or [] if m.get("i2c") and "breakout" in str(m.get("kind")) else []:
            if mark := re.match(r"[A-Z]+\d+", str(c.get("marking") or "")):
                out[mark[0].lower()] = ("i2c", f"HS's part library, {m['id']}")
    return out


# --------------------------------------------------------------------------------------------------------------- what is known of a part

def _line_text(line: dict[str, Any]) -> str:
    return " ".join(str(line.get(k) or "") for k in ("part_number", "item", "part", "name", "description", "find"))


def title_of(line: dict[str, Any], job: Path | None) -> str:
    """What the shop itself calls the thing at the line's link, as HS recorded it; the ``shop_name`` in the list only when HS has no record."""
    if job is not None:
        answers, checks = pe.recorded(job)
        url = pe.link_of(line)
        for kept in (checks, answers):
            row = kept.get(url) if url and isinstance(kept, dict) else None
            if isinstance(row, dict) and row.get("name"):
                return str(row["name"])
    return str(line.get("shop_name") or "")


def _from_board(text: str, where: str) -> dict[str, Any] | None:
    """What a sensor of ``board_facts`` puts on its signal wire. Only what one pin says plainly: a voltage, or a pull to ground."""
    from . import board_facts as bf

    entry = bf.find(text)
    if entry is None or "sensor" not in entry["what"] and "switch" not in entry["what"] or entry.get("switch"):
        return None
    pins = [p for p in entry["pins"] if p["dir"] in ("analog_out", "open_drain") and not p.get("seldom")]
    if len(pins) != 1 or any(p["dir"] in ("out", "io") for p in entry["pins"]):
        return None
    supply = next((p["needs_v"] for p in entry["pins"] if p["dir"] == "power_in" and p.get("needs_v")), None)
    return {"id": entry["id"], "what": entry["what"], "gives": [{"kind": "analog" if pins[0]["dir"] == "analog_out" else "open_collector", "pin": pins[0]["name"]}], "takes": None, "senses": [], "reach": None, "supply_v": supply, "caution": None,
            "from": bf.evidence(entry, pins[0]["by"]), "named_in": where}


def facts(line: dict[str, Any], title: str = "") -> dict[str, Any] | None:
    """{gives, takes, says, source, reach, caution}, or None when nothing HS knows tells. The shop's title goes first: it is what will arrive."""
    for text, where in ((title, "the shop's title"), (_line_text(line), "the parts list")):
        if not text.strip():
            continue
        for p in library():
            if re.search(rf"(?<![A-Za-z0-9])(?:{p['match']})(?![A-Za-z0-9])", text, re.I):
                takes = p.get("takes")
                if takes and re.search(takes["unless"], text, re.I):
                    continue
                return {"id": p["id"], "what": p["what"], "gives": p["gives"], "takes": (takes or {}).get("active"), "senses": p["senses"], "reach": p.get("reach"), "supply_v": p.get("supply_v"),
                        "caution": p.get("caution"), "from": f"{p['source']['url']}: \"{p['source']['quote']}\"", "named_in": where}
        if known := _from_board(text, where):
            return known
        for word in re.findall(r"[A-Za-z]+\d+\w*", text):
            if hit := next((v for k, v in _pins_library().items() if word.lower().startswith(k)), None):
                return {"id": word, "what": "sensor", "gives": [{"kind": hit[0]}], "takes": None, "senses": [], "from": hit[1], "named_in": where}
    named, own = title or "", _line_text(line)
    where = f"the shop's title, \"{named[:80]}\"" if named else "the parts list's own name for it"
    text = named or own
    out = {"id": None, "what": "part", "gives": [], "takes": None, "senses": [], "from": where, "named_in": where}
    if _EITHER_IN.search(text):
        out["takes"] = "either"
    elif _LOW_IN.search(text):
        out["takes"] = "low"
    elif _HIGH_IN.search(text):
        out["takes"] = "high"
    if re.search(r"\bNPN\b", text) and re.search(r"proximity|photoelectric|接近|光電|光电|感應|感应|sensor|感測", text, re.I):
        return out | {"gives": [{"kind": "open_collector", "active": "low" if not re.search(r"常閉|常闭|\bNC\b", text) else "high"}]}
    if re.search(r"\bPNP\b", text) and re.search(r"proximity|photoelectric|接近|光電|光电|感應|感应|sensor|感測", text, re.I):
        return out | {"gives": [{"kind": "level", "active": "high", "high_v": "supply"}]}
    if kinds := [k for k, rx in _TITLE if named and rx.search(named)]:
        return out | {"gives": [{"kind": k} for k in kinds]}
    for t in filter(None, (own, named)):  # a button is a button in anybody's words
        if _CONTACT.search(t) and not _NOT_THE_SWITCH.search(_CONTACT.sub("", t)):
            return out | {"gives": [{"kind": "contact", "way": "by_hand" if _BY_HAND.search(t) else "pressed"}], "reach": "in" if _LEVEL_SENSOR.search(t) else None}
    if re.search(r"potentiometer|\bpot\b|電位器|电位器|thumbstick|joystick|搖桿|photoresistor|\bLDR\b|光敏", own + " " + named, re.I):
        return out | {"gives": [{"kind": "passive"}]}
    if re.search(r"resistor|電阻", own, re.I):
        return out | {"gives": [{"kind": "passive"}]}
    if re.search(r"\bNPN\b|\bN-?channel\b|2N3904|2N2222|S8050|BC547|optocoupler|PC817", own + " " + named, re.I):
        return out | {"gives": [{"kind": "open_collector", "active": "low"}]}
    if re.search(r"step-?(?:up|down)|boost|buck|converter|adapter|adaptor|charger|supply|battery|升壓|降壓|電源", own, re.I):
        return out | {"gives": [{"kind": "rail"}]}
    return out if out["takes"] else None


# ------------------------------------------------------------------------------------------------------------------------ one signal

def _wants(row: dict[str, Any], event: bool) -> str | None:
    """What the design says the firmware reads: on_off, analog or pulses."""
    if event:
        return "on_off" if "pin" in row else None
    if row.get("points") is not None:
        return "analog"
    return "pulses" if "every" in row else "on_off" if "above" in row or "below" in row else None


_WANTS = {"on_off": "a steady HIGH or LOW", "analog": "a voltage", "pulses": "pulses it can count"}


def _instead(senses: list[str], want: str) -> str:
    kinds = {"on_off": ON_OFF, "analog": {"analog"}, "pulses": {"pulses"}}[want]
    rows = [p for p in library() if set(p["senses"]) & set(senses) and any(g["kind"] in kinds and g.get("active") != "varies" for g in p["gives"])]
    return f" One that does give {_WANTS[want]}: " + " or ".join(f"{p['id'].upper()} ({p['what']})" for p in rows[:2]) + "." if rows else ""


def _name(line: dict[str, Any], known: dict[str, Any] | None) -> str:
    n = str(line.get("part_number") or line.get("item"))
    return f"{n} ({known['id'].upper()})" if known and known.get("id") and known["id"].lower().replace("-", "") not in n.lower().replace("-", "") else n


def one(name: str, row: dict[str, Any], line: dict[str, Any], bom: list[Any], *, event: bool, about: str = "", full_v: float = 5.0, title: str = "", pull_up: bool | None = None,
        resistor: bool = False) -> dict[str, Any]:
    """One sensor or switch against what is declared of it: {verdict, says, from}. ``pull_up``: whether the firmware pulled the pin up in the run (None: no run)."""
    want, known = _wants(row, event), facts(line, title)
    who, how = _name(line, known), str(row.get("how") or "")
    if want is None:
        return {"verdict": OK, "says": "", "from": ""}
    if known is None or not known["gives"]:
        return {"verdict": NOT_SHOWN, "says": f"nothing HS knows tells what {who} puts on its signal wire; the firmware reads {_WANTS[want]}. Read its data sheet or measure it before you wire it", "from": ""}
    source, gives = known["from"], known["gives"]
    say = lambda verdict, says: {"verdict": verdict, "says": says, "from": source}  # noqa: E731
    fits = {"on_off": ON_OFF, "analog": {"analog", "passive", "rail"}, "pulses": ON_OFF | {"pulses"}}[want]
    match = next((g for g in gives if g["kind"] in fits), None)
    between = _BETWEEN.search(how)
    has_between = bool(between) and any(_BETWEEN.search(_line_text(b)) for b in bom if isinstance(b, dict) and b is not line)
    if match is None:
        if has_between:
            return say(NOT_SHOWN, f"{who} gives {SAYS.get(gives[0]['kind'], gives[0]['kind'])}, and the wiring puts a {between[0]} in between; HS cannot follow a signal through that, so measure what reaches the pin")
        need = " and its library in the firmware, which HS cannot try" if gives[0]["kind"] in DATA else ""
        return say(WRONG, f"{who} gives {SAYS.get(gives[0]['kind'], gives[0]['kind'])}, and the firmware reads {_WANTS[want]} on this pin, so it would never see it.{_instead(known['senses'], want)}"
                          f" Take a part that gives {_WANTS[want]}, or list the circuit that makes one of it" + (f"; reading this one takes its own pins{need}" if need else "") + f". Source: {source}")
    if want == "analog":
        volts, pts = match.get("volts"), [q for q in row["points"] if isinstance(q, list) and len(q) == 2 and all(isinstance(v, (int, float)) for v in q)]
        if match["kind"] == "analog" and volts and pts and not has_between:
            top = max(q[1] for q in pts)
            if top > volts[1] * 1.1 + 0.1:
                return say(WRONG, f"the design counts on {top:g} V from {who}, and it gives {volts[1]:g} V at the most. Take the points from its data sheet. Source: {source}")
            first, last = min(pts)[1], max(pts)[1]
            if match.get("slope") and abs(last - first) > 0.2 and (last > first) != (match["slope"] == "rising"):
                return say(WRONG, f"{who}'s voltage is {match['slope']} as the quantity grows, and the points declared go the other way. Take them from its data sheet. Source: {source}")
        if match["kind"] in ("passive", "rail") and not any(_RESISTOR.search(_line_text(b)) or _RESISTOR.search(_line_text(b) + str(b.get("item"))) for b in bom if isinstance(b, dict)) and not re.search(r"potentiometer|thumbstick|joystick|電位器", _line_text(line), re.I):
            return say(NOT_SHOWN, f"{who} is read as a voltage through a divider, and the parts list has no resistor for one")
        return say(OK, f"{who} gives {SAYS.get(match['kind'], 'a supply voltage, read through a divider')}")
    # ---- on or off: the voltage, then what holds the wire while nothing drives it, then which way round
    high = match.get("high_v")
    if match["kind"] == "level" and not has_between:
        volts = high if isinstance(high, (int, float)) else (known.get("supply_v") or [None])[0] if high == "supply" else None
        if volts and volts > full_v + 0.5 and full_v <= 5.0 and not _PULLED.search(how):
            return say(WRONG, f"{who} puts {volts:g} V on its wire and the pin takes {full_v:g} V: a divider or a level converter belongs between them, in the parts list and in `how`. Source: {source}")
    if match["kind"] in ("open_collector", "contact"):
        held = pull_up or resistor or match.get("pulled_up") or (_PULLED.search(how) and any(_RESISTOR.search(_line_text(b)) for b in bom if isinstance(b, dict)))
        if pull_up is False and not held:
            return say(WRONG, f"{who} only connects the pin or lets it go, and nothing holds it while it is let go: the firmware does not switch the pull-up on (INPUT_PULLUP) and no resistor is declared, so it reads whatever noise is there. Source: {source}")
        if match["kind"] == "contact" and pull_up and re.search(r"(?:to|with) (?:the )?(?:\+ ?)?(?:5|3\.3) ?V\b|to VCC", how, re.I) and not _PULLED.search(how):
            return say(WRONG, f"{who} connects the pin to the supply, and the firmware's own pull-up holds it there too: it reads HIGH pressed or not. Let the contact go to GND")
    low = row.get("active_low") is True
    if match["kind"] == "contact":
        if match.get("way") == "by_hand":
            return {**say(OK, f"{who} is {SAYS['contact']}"), "by_hand": f"whether {who} is closed or open when \"{about or name}\" depends on how it is mounted; try it with a meter before you fix it in place"}
        plain = re.search(r"\bGND\b|ground", how, re.I) and not re.search(r"\bNC\b|normally[- ]closed|opens?\b|breaks?\b|\d ?V\b|VCC|常閉", how, re.I)
        if plain and not low and event:
            return say(WRONG, f"{who} joins the pin to GND when it is pressed, so the pin reads LOW then, and the design says HIGH (active_low is missing)")
        return say(OK, f"{who} is {SAYS['contact']}")
    if want == "pulses":  # counted, so which level is "yes" does not matter
        return say(OK, f"{who} gives {SAYS[match['kind']]}, which the firmware can count")
    active = match.get("active")
    if active not in ("high", "low"):
        return say(NOT_SHOWN, f"{who} gives {SAYS[match['kind']]}, but boards sold under this name differ in which level means \"yes\"; measure it both ways before you trust it")
    # which side of the quantity, or which event, is the part's "yes"
    side = "below" if "below" in row else "above" if "above" in row else None
    if side:
        yes = {"distance": "below", "level": "above", "magnet": None}.get(next((s for s in known["senses"] if s in ("distance", "level")), ""), None)
        if yes is None:
            return say(OK if not known["senses"] else NOT_SHOWN, f"{who} gives {SAYS[match['kind']]}; which side of {side} it calls \"yes\" is not in what HS knows")
        absent = side != yes
    else:
        absent = bool(_ABSENT.search(f"{name} {about}"))
    expect_low = (active == "low") != absent
    if expect_low != low and not has_between:
        text = f"{who} is {active.upper()} when it senses something, and the design says the pin is {'LOW' if low else 'HIGH'} when \"{about or name}\""
        return say(NOT_SHOWN if absent and not side else WRONG, text + ("; that may be meant, so try it before you trust it" if absent and not side else f": turn active_low and the firmware round. Source: {source}"))
    if known.get("caution"):
        return {**say(OK, f"{who} gives {SAYS[match['kind']]}, {active.upper()} when it senses something"), "by_hand": f"{who}: {known['caution']}; measure its output once"}
    return say(OK, f"{who} gives {SAYS[match['kind']]}, {active.upper()} when it senses something")


def _switched(name: str, row: dict[str, Any], line: dict[str, Any], title: str) -> dict[str, Any] | None:
    """An output whose part says which level switches it on, or that the shop sells for another voltage than the list asks for."""
    from .price_clerk import _other_volts

    known = facts(line, title)
    if title and _other_volts({"item": _line_text(line)}, title):
        return {"verdict": WRONG, "from": "the shop's title", "says": f"{line.get('part_number')} is asked for at another voltage than the shop sells it for: \"{title[:90]}\". Find one for the voltage it gets"}
    takes = (known or {}).get("takes")
    if takes in ("low", "high") and (takes == "low") != (row.get("active_low") is True) and "pin" in row:
        return {"verdict": WRONG, "from": known["from"], "says": f"{_name(line, known)} switches on with a {takes.upper()} level, and the design drives it {'LOW' if row.get('active_low') is True else 'HIGH'} to switch on: it would be on "
                f"whenever it should be off. Set active_low and turn the firmware round. Source: {known['from']}"}
    if known is None and re.search(r"(?=.*(?:relay|繼電器|继电器))(?=.*(?:module|board|模組|模块))", _line_text(line) + title, re.I | re.S) and "pin" in row:
        return {"verdict": NOT_SHOWN, "from": "", "says": f"nothing HS knows tells whether {line.get('part_number')} switches on with HIGH or with LOW; most relay boards of this kind want LOW. Look at the board or its shop page"}
    return None


# ------------------------------------------------------------------------------------------------------------- where the sensor stands

def _boxes(design: Path | None) -> list[dict[str, Any]]:
    for f in sorted((design / "cad").glob("*.parts.json")) if design is not None and (design / "cad").is_dir() else []:
        try:
            rows = json.loads(f.read_text(encoding="utf-8")).get("parts") or []
        except (OSError, ValueError, AttributeError):
            continue
        return [r for r in rows if isinstance(r, dict) and isinstance(r.get("box_mm"), list) and len(r["box_mm"]) == 6]
    return []


def in_place(name: str, line: dict[str, Any], known: dict[str, Any] | None, boxes: list[dict[str, Any]]) -> dict[str, Any] | None:
    """A sensor of what is in a vessel has to reach into it (or sit on its wall). None when this part senses nothing of the kind, or there is no 3D model."""
    text = _line_text(line)
    reach = (known or {}).get("reach") or ("in" if _LEVEL_SENSOR.search(text) else None)
    if not reach or not boxes:
        return None
    pn = str(line.get("part_number") or "")
    mine = [b for b in boxes if pn and pn in (b.get("bom") if isinstance(b.get("bom"), list) else [b.get("bom")])]
    vessels = [b for b in boxes if b not in mine and (b.get("part") == "tank" or _VESSEL.search(str(b.get("name") or ""))) and not _LEVEL_SENSOR.search(str(b.get("name") or "").replace("_", " "))]
    if not mine or not vessels:
        return {"verdict": NOT_SHOWN, "from": "the 3D model", "says": f"{pn} has to reach what it senses, and the 3D model does not show " + ("where it is" if not mine else "the vessel it is in")}
    best = None
    for s in mine:
        for v in vessels:
            a, b = s["box_mm"], v["box_mm"]
            slack = 4.0 if reach == "wall" else 0.0
            off = max(b[0] - a[3], a[0] - b[3], b[1] - a[4], a[1] - b[4], 0.0)
            above = a[2] - (b[5] - 5.0)  # it has to come at least 5 mm below the rim
            if off <= slack and above <= 0 and a[5] >= b[2]:
                return {"verdict": OK, "from": "the 3D model", "says": f"{pn} reaches into {v['name']}"}
            if best is None or max(off, above) < best[0]:
                best = (max(off, above), off, above, v)
    _, off, above, v = best
    where = f"its lowest point is {above - 5.0:.0f} mm above the rim of {v['name']}" if above > 5.0 else f"it comes only {5.0 - above:.0f} mm below the rim of {v['name']}" if above > 0 else f"it is {off:.0f} mm beside {v['name']}"
    return {"verdict": WRONG, "from": "the 3D model", "says": f"{pn} senses what is in {v['name']}, and in the 3D model {where}, so it never meets it. Move it so that its sensing end is at the height where \"{name}\" is to be seen"}


# --------------------------------------------------------------------------------------------------------------------- the whole design

def check(spec: dict[str, Any], mj: dict[str, Any], bom: Any, design: Path | None = None, pulled: dict[tuple[str, str], bool] | None = None, full_v: dict[str, float] | None = None) -> dict[str, Any]:
    """Every bound sensor and switch: {rows, failures, not_shown}. ``pulled``: (signal, pin) -> the firmware pulled it up, from the simulated runs."""
    fn = mj.get("function") if isinstance(mj, dict) and isinstance(mj.get("function"), dict) else {}
    b = fn.get("behaviour") if isinstance(fn.get("behaviour"), dict) else {}
    bound = b.get("signals") if isinstance(b.get("signals"), dict) else {}
    sigs = spec.get("signals") or {}
    lines = {str(x.get("part_number")): x for x in bom or [] if isinstance(x, dict) and x.get("part_number")}
    job = design.parent if design is not None else None
    boxes, rows, placed = _boxes(design), [], set()
    held = {str(s) for r in b.get("resistors") or [] if isinstance(r, dict) for s in (r["at"] if isinstance(r.get("at"), list) else [r.get("at")])}
    for name, row in bound.items():
        if not isinstance(row, dict):
            continue
        kind = (sigs.get(name) or {"kind": "quantity" if "sensors" in row else "output"}).get("kind")
        about = str((sigs.get(name) or {}).get("what") or name.replace("_", " "))
        ctl = row.get("controller") if isinstance(row.get("controller"), str) else ""
        full = (full_v or {}).get(ctl) or next(iter((full_v or {}).values()), 5.0)
        if kind == "output":
            line = lines.get(str(row.get("part_number")))
            if line is not None and (r := _switched(name, row, line, title_of(line, job))):
                rows.append({"signal": name, "part": row.get("part_number"), **r})
            continue
        if kind not in ("event", "quantity"):
            continue
        parts = [{**{k: row.get(k) for k in ("part_number", "how")}, **s} for s in row.get("sensors") or [] if isinstance(s, dict)] if kind == "quantity" else [row]
        for s in parts:
            line = lines.get(str(s.get("part_number")))
            if line is None:  # behaviour_checks.unsourced says so
                continue
            title = title_of(line, job)
            pin = s.get("pin")
            up = None if pulled is None or isinstance(pin, dict) else pulled.get((name, str(pin)))
            rows.append({"signal": name, "part": line["part_number"], **one(name, s, line, bom, event=kind == "event", about=about, full_v=full, title=title, pull_up=up, resistor=str(pin) in held)})
            if (name, line["part_number"]) not in placed and (r := in_place(about, line, facts(line, title), boxes)):
                placed.add((name, line["part_number"]))
                rows.append({"signal": name, "part": line["part_number"], "place": True, **r})
    says = lambda r: f"function.behaviour.signals.{r['signal']}: {r['says']}"  # noqa: E731
    return {"schema": SCHEMA, "rows": rows, "failures": list(dict.fromkeys(says(r) for r in rows if r["verdict"] == WRONG)),
            "not_shown": [{"kind": "signal", "quote": f"{r['signal'].replace('_', ' ')}: {r['part']}", "why": r["says"]} for r in rows if r["verdict"] == NOT_SHOWN]
            + [{"kind": "signal", "quote": f"{r['signal'].replace('_', ' ')}: {r['part']}", "why": r["by_hand"]} for r in rows if r.get("by_hand")], "claim_boundary": BOUNDARY}


def look_up(query: str = "", senses: str = "", reads: str = "") -> dict[str, Any]:
    """Before a part is chosen: what it puts on its wire, or which parts sense a thing in a way the firmware can read."""
    def row(p: dict[str, Any]) -> dict[str, Any]:
        return {k: p.get(k) for k in ("id", "what", "senses", "supply_v", "caution", "takes") if p.get(k)} | {
            "gives": [{**g, "means": SAYS.get(g["kind"], g["kind"])} for g in p["gives"]], "source": p.get("source", p.get("from")),
            "hs_can_simulate": any(g["kind"] not in DATA for g in p["gives"]) or not p["gives"]}
    if reads and reads not in _WANTS:
        raise ValueError(f"reads: one of {', '.join(_WANTS)}")
    if query:
        known = facts({"item": query}, "")
        if known is None:
            return {"found": False, "says": "HS knows nothing of what this puts on its signal wire. Take its maker's data sheet, or choose a part HS knows: ask with `senses`."}
        return {"found": True, **row(known)}
    fits = {"on_off": ON_OFF, "analog": {"analog", "passive"}, "pulses": {"pulses"}}.get(reads)
    rows = [row(p) for p in library() if (not senses or senses in p["senses"]) and (fits is None or any(g["kind"] in fits for g in p["gives"]))]
    return {"found": bool(rows), "parts": rows, "senses_known": sorted({s for p in library() for s in p["senses"]})}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("machine", type=Path)
    ap.add_argument("--spec", type=Path, help="function_spec.json; beside the design folder by default")
    ns = ap.parse_args(argv)
    design = ns.machine.resolve().parent
    spec_file = ns.spec or design.parent / "function_spec.json"
    mj = json.loads(ns.machine.read_text(encoding="utf-8"))
    out = check(json.loads(spec_file.read_text(encoding="utf-8")) if spec_file.is_file() else {}, mj, mj.get("bom"), design)
    print(json.dumps(out, ensure_ascii=False, indent=1))
    return 1 if out["failures"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
