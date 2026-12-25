"""Test what any machine is asked to do, from rules in the request's own words, on the design's compiled firmware.

The four older checks (heated mass, tank, driven stroke, battery) each know one kind of machine. This one knows none. It
puts three things together:

* **Rules**, written from the request before anything is designed (``behaviour_reader``): "when the lid opens, the motor is
  off within 1 s", "hold 37 C", "press the button five times, then the gate opens", "every 6 hours, water for 10 s". A
  rule is over *signals* - an ``event`` that is or is not so (a button pressed, a lid open), a ``quantity`` (a level, a
  temperature, a position), an ``output`` the machine switches, a ``report`` a phone or computer sees (a gamepad button, a
  line of text) - and quotes the words it comes from.
* **A world**, declared by the designer: which pin each signal is on, how each sensor reads, and what each output does to
  each quantity (a state that flows fill, that drains, that leaks towards a resting value, that stops at its ends).
* **Runs**, made by HS from the rules: for each one, bring the machine to where the rule can be broken, cause what the rule
  waits for, and look at what the firmware did. Conditions joined by "and" are also run with each one missing, buttons
  bounce, sensors are cut, and the world is run slower and faster than declared.

Two guards keep a pass from meaning nothing. Every run is also played with *no firmware at all* - outputs all off, all on,
each one alone - and a rule those dummies also satisfy is reported as not tested, never as passed. And a rule HS cannot
bring about (nothing in the request ever turns the thing on that it says must go off) is listed, with why.

What it cannot show: that the declared world is the real one, that a sensor is mounted where it sees what it should, or
anything the rules leave out.
"""
from __future__ import annotations

import bisect
import itertools
import json
import math
import os
import random
import re
import socket
import tempfile
import threading
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any, NamedTuple

from . import firmware_compile, firmware_sim, run_cache, signal_match, usb_hid

_SIGNALLING = re.compile(r"alarm|buzz|beep|siren|horn|chime|bell|warn|lamp|light|led|flash|blink|beacon|indicator", re.I)

SCHEMA = "hardware_splicer.function_spec.v1"
CLASS = "behaviour"
ON = 0.05           # an output that feeds its load more than this share of the time is on
LIT = 0.01          # a lamp is seen to be lit at far less than what turns a motor or warms a heater
CYCLE_S = 0.05      # pulses at least this often are one level to what they feed (PWM); a blink is slower, and is seen as one
FULL = 0.98         # a look in which the output was on throughout
DT = 0.01           # seconds of real firmware time between two looks at the pins
BOOT_S = 2.0
REACT_S = 5.0       # HS's figure where the client gives no time: how soon the machine must act
AT_ONCE_S = 1.0     # what HS takes "at once" and "immediately" to mean
REPORT_S = 0.1      # and how soon a press must reach the phone or computer
STEADY_S = 2.0      # an alarm or a regulated heater on at least once in every such span counts as on (a beep, a slow duty cycle)
DROP_S = 0.1        # anything else may not drop out for longer than this while it is to be on
WATCH_S = 5.0       # how long HS goes on watching that something stays so
PRESS_S = 0.3
FINGERS = 10        # how many keys HS holds down at once where the client only says "several"
BOUNCE = ((0.0, 1), (0.002, 0), (0.004, 1), (0.007, 0), (0.009, 1))  # a contact closing; it bounces the same way when it opens
ROUND_S = 600.0     # the longest "24 pictures, one after the other" HS plays out in full
MAX_SIM_S = 90.0    # firmware seconds one run may take; longer waits are run in time-lapse
# What Linux and Android take each control of a HID Game Pad for: hid-input.c numbers button n as BTN_GAMEPAD + n - 1 and
# Android's Generic.kl names those; the D-pad is the hat switch. (Read in both sources, 22 Dec 2026.)
ANDROID_PAD = {"a": "button 1", "b": "button 2", "x": "button 4", "y": "button 5", "l": "button 7", "l1": "button 7", "r": "button 8", "r1": "button 8",
               "l2": "button 9", "r2": "button 10", "select": "button 11", "start": "button 12", "home": "button 13",
               "up": "hat up", "down": "hat down", "left": "hat left", "right": "hat right"}
KINDS = ("event", "quantity", "output", "report")
TYPES = ("when", "hold", "never", "toggle", "count", "every", "at", "fault", "together", "always", "repeats")
OPS = {"event": ("on", "off"), "output": ("on", "off"), "report": ("on", "off", "above", "below"),
       "quantity": ("above", "below", "within")}
FAULTS = ("sensor_lost", "output_dead", "power_cut")
# how fast the world moves, and how hard the outputs push, against what was declared: a figure is held by looking at it, not by a drive worked out beforehand
SPEEDS = (("as declared", 1.0, 1.0), ("0.6x speed, 15% less drive", 0.6, 0.85), ("1.6x speed, 15% more drive", 1.6, 1.15))
_NUMBER = {w: n for n, w in enumerate("one two three four five six seven eight nine ten eleven twelve".split(), 1)}
_LAMP = re.compile(r"(?:^|_)leds?(?:_|\d|$)|lamp|light|glow|beacon", re.I)
_TIMES_SAID = re.compile(r"\b(?:beep|blink|flash|buzz|chirp|chime|ring)\w*\W+(?:\w+\W+){0,4}?(?:(once|twice|thrice)|(\w+)\s+times)\b", re.I)


# --------------------------------------------------------------------------------------------------------- the rules

def _finite(v: Any) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v)


def atoms(cond: Any) -> list[dict[str, Any]]:
    return list((cond or {}).get("all") or (cond or {}).get("any") or [])


def rule_problem(rule: Any, signals: dict[str, dict[str, Any]]) -> str | None:
    """Why HS cannot use a rule, or None."""
    if not isinstance(rule, dict) or rule.get("type") not in TYPES:
        return f"type must be one of {', '.join(TYPES)}"

    def bad_cond(cond: Any, at: str, kinds: tuple[str, ...]) -> str | None:
        if not isinstance(cond, dict) or set(cond) not in ({"all"}, {"any"}) or not atoms(cond):
            return f"{at}: give {{\"all\": [...]}} or {{\"any\": [...]}}"
        for a in atoms(cond):
            sig = signals.get(a.get("signal")) if isinstance(a, dict) else None
            if sig is None:
                return f"{at}: no signal named {a.get('signal') if isinstance(a, dict) else a!r}"
            if sig["kind"] not in kinds:
                return f"{at}: {a['signal']} is {sig['kind']}; this place takes {', '.join(kinds)}"
            if a.get("op") not in OPS[sig["kind"]]:
                return f"{at}: {a['signal']} ({sig['kind']}) takes {', '.join(OPS[sig['kind']])}"
            if a["op"] in ("above", "below", "within") and not _finite(a.get("value")) and not a.get("open"):
                return f"{at}: {a['signal']} {a['op']} needs a figure"
        return None

    kind = rule["type"]
    for k in ("within_s", "for_s", "after_s", "held_s", "every_s", "tol"):
        if rule.get(k) is not None and (not _finite(rule[k]) or rule[k] < 0):
            return f"{k}: a number of 0 or more"
    if kind in ("when", "count", "fault", "every", "at", "always", "repeats"):
        why = bad_cond(rule.get("then"), "then", ("output", "quantity", "report"))
        if why:
            return why
    if kind == "when":
        return bad_cond(rule.get("when"), "when", ("event", "quantity"))
    if kind == "never":
        return bad_cond(rule.get("cond"), "cond", ("event", "quantity", "output", "report"))
    if kind == "hold":
        sig = signals.get(rule.get("signal"))
        if sig is None or sig["kind"] != "quantity" or not (_finite(rule.get("value")) or rule.get("open")):
            return "hold: a quantity and the figure to hold"
        return bad_cond(rule["when"], "when", ("event", "quantity")) if rule.get("when") else None
    if kind == "toggle":
        if (signals.get(rule.get("event")) or {}).get("kind") != "event" or (signals.get(rule.get("output")) or {}).get("kind") != "output":
            return "toggle: an event and an output"
    if kind == "repeats":
        if not _finite(rule.get("n")) or not 2 <= rule["n"] <= 500 or rule["n"] != int(rule["n"]):
            return "repeats: n from 2 to 500, how many times the machine does it"
        if len(atoms(rule["then"])) != 1 or atoms(rule["then"])[0].get("op") != "on":
            return "repeats: \"then\" is one output or report that comes on"
        if rule.get("finally") and (why := bad_cond(rule["finally"], "finally", ("output", "quantity", "report"))):
            return why
        return bad_cond(rule.get("when"), "when", ("event", "quantity"))
    if kind == "count" and ((signals.get(rule.get("event")) or {}).get("kind") != "event" or not _finite(rule.get("n")) or not 2 <= rule["n"] <= 50):
        return "count: an event and n from 2 to 50"
    if kind == "together" and rule.get("event") and not rule.get("events"):  # keys in general: all of them, and many at once
        if (signals.get(rule["event"]) or {}).get("kind") != "event" or rule.get("n") is not None and not (_finite(rule["n"]) and 2 <= rule["n"] <= 50):
            return "together: an event, and n from 2 to 50 where the client gives a number"
    elif kind == "together" and (not isinstance(rule.get("events"), list) or len(set(map(str, rule["events"]))) < 2
                               or any((signals.get(e) or {}).get("kind") != "event" for e in rule["events"])):
        return "together: at least two events"
    if kind == "every" and not (_finite(rule.get("every_s")) and rule["every_s"] > 0):
        return "every: every_s"
    if kind == "at":
        hh = str(rule.get("time") or "").split(":")
        if len(hh) != 2 or not all(p.isdigit() for p in hh) or int(hh[0]) > 23 or int(hh[1]) > 59:
            return "at: time as HH:MM"
    if kind == "fault":
        f = rule.get("fault") or {}
        want = {"sensor_lost": ("quantity", "event"), "output_dead": ("output",)}.get(f.get("kind"), ())
        if f.get("kind") not in FAULTS or (want and (signals.get(f.get("signal")) or {}).get("kind") not in want):
            return "fault: kind sensor_lost (a quantity or event), output_dead (an output) or power_cut"
    return None


def _say_atom(a: dict[str, Any], signals: dict[str, Any]) -> str:
    sig = signals.get(a["signal"]) or {}
    name, unit = a["signal"].replace("_", " "), str(sig.get("unit") or "")
    if a["op"] in ("on", "off"):
        if sig.get("kind") == "event":
            if a["op"] == "on":
                return name
            head, _, last = name.rpartition(" ")  # "lid closed" -> "lid not closed"
            return f"{head} not {last}" if head and re.search(r"(ed|open|shut|on|off|empty|full|wet|dry|present|low|high)$", last) else f"no {name}"
        return f"{name} is {a['op']}"
    if a.get("open") and a.get("value") is None:
        return f"{name} is " + {"above": "too high", "below": "too low", "within": "right"}[a["op"]] + " (you gave no figure; the designer must choose one)"
    if a["op"] == "within":
        return f"{name} is {a['value']:g} {unit}".rstrip() + (f" (give or take {a['tol']:g})" if a.get("tol") else "")
    return f"{name} is {a['op']} {a['value']:g} {unit}".rstrip()


def _say(cond: Any, signals: dict[str, Any]) -> str:
    return (" and " if "all" in (cond or {}) else " or ").join(_say_atom(a, signals) for a in atoms(cond))


def _span(s: float) -> str:
    return f"{s / 3600:g} h" if s >= 3600 else f"{s / 60:g} min" if s >= 120 else f"{s:g} s"


def plain(rule: dict[str, Any], signals: dict[str, Any]) -> str:
    """The rule as a sentence a person can check against what they meant."""
    k = rule["type"]
    soon = f" within {_span(rule['within_s'])}" + (" (what HS takes \"at once\" to mean)" if rule.get("at_once") else "") if rule.get("within_s") is not None else ""
    tail = soon + (f", for {_span(rule['for_s'])}" if rule.get("for_s") else "") + \
        "".join(f", {a['signal'].replace('_', ' ')} {rule['times']} time{'s' if rule['times'] > 1 else ''}" for a in counted(rule, signals)) + \
        (", briefly" if rule.get("brief") else "") + \
        (f", and stays so until {_say(rule['until'], signals)}" if rule.get("until") else "")
    lead = f"after {_span(rule['after_s'])}, " if rule.get("after_s") else ""
    if k == "when":
        held = f" has been so for {_span(rule['held_s'])}" if rule.get("held_s") else ""
        return f"When {_say(rule['when'], signals)}{held}: {lead}{_say(rule['then'], signals)}{tail}" + (", once for each press" if rule.get("once") else "") + ("; otherwise not" if rule.get("only") else "")
    if k == "hold":
        sig = signals.get(rule["signal"]) or {}
        start = f"When {_say(rule['when'], signals)}: hold" if rule.get("when") else "Hold"
        figure = f"{rule['value']:g}" if _finite(rule.get("value")) else "a figure the designer must choose, in"
        return f"{start} {rule['signal'].replace('_', ' ')} at {figure} {sig.get('unit') or ''}".rstrip() + \
            (f", give or take {rule['tol']:g}" if rule.get("tol") else "") + soon
    if k == "never":
        given = [a for a in atoms(rule["cond"]) if signals.get(a["signal"], {}).get("kind") == "event"]
        rest = [a for a in atoms(rule["cond"]) if a not in given]
        if "all" in rule["cond"] and given and rest:
            return f"Never while {_say({'all': given}, signals)}: {_say({'all': rest}, signals)}"
        return f"Never: {_say(rule['cond'], signals)}"
    if k == "toggle":
        return f"Each {rule['event'].replace('_', ' ')} switches {rule['output'].replace('_', ' ')} on, then off"
    if k == "count":
        return f"On {rule['event'].replace('_', ' ')} number {rule['n']:g}, not before: {_say(rule['then'], signals)}{tail}"
    if k == "repeats":
        long = (rule.get("lasts") or {}).get("value")
        return f"When {_say(rule['when'], signals)}: {_say(rule['then'], signals)} {rule['n']:g} times, no more and no fewer" + (f", and after the last one {_say(rule['finally'], signals)}" if rule.get("finally") else "") + (soon or (f", all within {_span(long)}" if long else ""))
    if k == "together" and rule.get("event"):
        return f"Every {rule['event'].replace('_', ' ')} sends itself and nothing else; {rule.get('n') or FINGERS:g} held at the same time all register, and no others" + \
            ("" if rule.get("n") else " (you gave no number, so HS tries one for each finger)")
    if k == "together":
        return f"These work pressed at the same time: {', '.join(e.replace('_', ' ') for e in rule['events'])}"
    if k == "always":
        return f"Whenever it has power, unless something else here says otherwise: {_say(rule['then'], signals)}"
    if k == "every":
        return f"Every {_span(rule['every_s'])}: {_say(rule['then'], signals)}{tail}"
    if k == "at":
        return f"At {rule['time']}: {_say(rule['then'], signals)}{tail}"
    f = rule["fault"]
    what = {"sensor_lost": f"the {str(f.get('signal')).replace('_', ' ')} sensor is cut off", "power_cut": "the power is cut and comes back",
            "output_dead": f"{str(f.get('signal')).replace('_', ' ')} stops working"}[f["kind"]]
    if f["kind"] == "sensor_lost" and (cable := re.search(r"[a-z_]*?(?:cable|cord)", str(f.get("signal")))):
        what = f"the {cable.group(0).replace('_', ' ')} is pulled out"
    return f"If {what}: {_say(rule['then'], signals)}{tail}"


_AT_ONCE = re.compile(r"\b(?:at once|immediately|instantly|straight ?away|right away)\b", re.I)
_BRIEF_SAID = re.compile(r"\b(?:briefly|momentarily|for a moment|a (?:short|quick|brief) \w+)\b", re.I)


_GUARD_SAID = re.compile(r"\b(?:if|when|whenever|max|maximum|never|too|over\w*|exceed\w*)\b", re.I)
_PAUSE_SAID = re.compile(r"\b(?:paus(?:e|es|ed|ing)|temporarily)\b", re.I)
# how people say of any machine that it is not doing its work just now, and that it is
_HALTED = re.compile(r"\b(?:paus(?:e|es|ed|ing)|suspend(?:s|ed)?|stop(?:s|ped|ping)?|halt(?:s|ed)?|disabled?|inhibit(?:s|ed)?|locked out|muted?|idle|standby|faults?|faulty|errors?|fail(?:s|ed|ure)?)\b", re.I)
_RUNNING = re.compile(r"\b(?:running|active|enabled|armed)\b", re.I)
_NOT_SO = re.compile(r"\b(?:not|never|no|without|don't|doesn't|must ?n[o']t|cannot|can't)\W+(?:\w+\W+)?$", re.I)
ALL_DAY = ("every", "at", "hold", "always", "count")  # rules that say nothing of the state the machine is to be in for them


def halts(rule: dict[str, Any]) -> bool | None:
    """Whether what a rule switches says by its name that the machine is not at work ("cue_paused" on, "timer_running" off), or that it
    is (the other way about); None where the names say neither."""
    for a in atoms(rule.get("then")):
        name = a["signal"].replace("_", " ")
        if a["op"] in ("on", "off") and (_HALTED.search(name) or _RUNNING.search(name)):
            return bool(_HALTED.search(name)) == (a["op"] == "on")
    return None


def halts_said(rule: dict[str, Any]) -> bool:
    """The same from the client's words, where they are about this one thing only: "glows in the dock, pauses when I lift it" is about two."""
    words = re.sub(r"^\W*(?:if|when|whenever|while|once|as long as)\b([^,;.]*),", r"\1", str(rule.get("quote") or ""), flags=re.I).strip(" .,;")
    m = _HALTED.search(words)
    return m is not None and not re.search(r"[,;.]|\b(?:and|but|or|unless|until|otherwise)\b", words, re.I) and not _NOT_SO.search(words[:m.start()])


def times_said(quote: str) -> int | None:
    """How often a signal is to sound or flash: "beep three times" is 3."""
    m = _TIMES_SAID.search(quote or "")
    if m is None:
        return None
    word = (m.group(1) or m.group(2)).lower()
    return {"once": 1, "twice": 2, "thrice": 3}.get(word) or _NUMBER.get(word) or (int(word) if word.isdigit() and 1 <= int(word) <= 50 else None)


def counted(rule: dict[str, Any], signals: dict[str, Any]) -> list[dict[str, Any]]:
    """What a rule asks for a number of times, so that it must not go on."""
    if not rule.get("times"):
        return []
    return [a for a in atoms(rule.get("then")) if a["op"] == "on" and (signals.get(a["signal"]) or {}).get("kind") == "output" and _SIGNALLING.search(a["signal"])]


_ANY_KEY = re.compile(r"\b(?:any|every|each|either)\b[\w\s-]*\b(?:key|button|switch)", re.I)


def same_key(signals: dict[str, dict[str, Any]], rules: list[Any]) -> dict[str, str]:
    """"A key", said of keys in general, is tried on a key the request also names: {general name: named key}. As two buttons
    judged by one report they contradict each other, and no firmware can pass. Only the reading decides this, never the design."""
    def shape(r: Any) -> tuple[set[str], set[str]]:
        ok = isinstance(r, dict) and r.get("type") == "when" and all(isinstance(a, dict) for k in ("when", "then") if isinstance(r.get(k), (dict, type(None))) for a in atoms(r.get(k)))
        return ({str(a.get("signal")) for a in atoms(r.get("when"))}, {str(a.get("signal")) for a in atoms(r.get("then"))}) if ok else (set(), set())

    pushed = {n for n, s in signals.items() if s.get("kind") == "event" and s.get("momentary")}
    general = {n for n in pushed if _ANY_KEY.search(str(signals[n].get("what") or ""))}
    shapes, out = [shape(r) for r in rules], {}
    for g in sorted(general):
        gives = {t for when, then in shapes if when == {g} for t in then}
        named = sorted(e for when, then in shapes if len(when) == 1 and then & gives for e in when if e in pushed - general)
        if named:
            out[g] = named[0]
    return out


def _renamed(x: Any, names: dict[str, str]) -> Any:
    if isinstance(x, dict):
        return {k: names.get(v, v) if k in ("signal", "event") and isinstance(v, str) else [names.get(e, e) if isinstance(e, str) else e for e in v] if k == "events" and isinstance(v, list)
                else _renamed(v, names) for k, v in x.items()}
    return [_renamed(v, names) for v in x] if isinstance(x, list) else x


_PRESSED = re.compile(r"\b(?:press|tap|push|stroke|click|hit)\w*\b", re.I)


def once(rule: Any, signals: dict[str, dict[str, Any]]) -> Any:
    """"One press must give one letter, never two" is no count of presses: it is a press and its report, once. A count of one is read as that."""
    if not isinstance(rule, dict) or rule.get("type") != "count" or rule.get("n") not in (None, 1):
        return rule
    then = atoms(rule.get("then")) if isinstance(rule.get("then"), dict) else []
    if (signals.get(rule.get("event")) or {}).get("kind") != "event" or not then or not _PRESSED.search(str(rule.get("quote") or "")) \
            or not all(isinstance(a, dict) and a.get("op") == "on" and (signals.get(a.get("signal")) or {}).get("kind") == "report" for a in then):
        return rule
    signals[rule["event"]]["momentary"] = True  # it is pressed, so the words say
    return {**{k: v for k, v in rule.items() if k not in ("event", "n")}, "type": "when", "when": {"all": [{"signal": rule["event"], "op": "on"}]}, "once": True}


def does(signals: list[str], rules: list[dict[str, Any]]) -> list[str]:
    """The rules in which one of these signals has to come on or be held: the ones that show the machine doing its job. A rule that
    only tells it to stop, or never to do something, shows nothing of the kind."""
    names = set(signals)
    return [r["id"] for r in rules if (r["type"] == "hold" and r.get("signal") in names) or (r["type"] == "toggle" and r.get("output") in names)
            or (r["type"] not in ("never", "together") and any(a.get("signal") in names and a.get("op") != "off" for a in atoms(r.get("then"))))]


_STEPPER = re.compile(r"\bstepper\b|\bNEMA[ -]?\d\d|\b28BYJ", re.I)
_NOT_A_MOTOR = re.compile(r"\b(?:bracket|mount|damper|(?<!lead[- ])screws?|bolts?|cable|coupl\w+|pulley|gear|heat ?sink|cover|belt)\b", re.I)
_STEPS_IT = re.compile(r"\bdrivers?\b|\bA4988\b|\bDRV88\d\d|\bTMC\d{4}|\bTB6[56]\d\d|\bDM\d{3}\b|\bL29[38]|\bULN2003|\b(?:motor|CNC|stepper) shield\b|\bRAMPS\b"
                       r"|\b(?:printer|motion|CNC|GRBL)\b.{0,24}\b(?:mainboard|control(?:ler)? board|controller)\b", re.I)


def undriven(bom: list) -> list[str]:
    """A stepper turns only when something switches its coils in order; a pin, a relay or a supply cannot."""
    say = lambda b: " ".join(str(b.get(k) or "") for k in ("part_number", "item", "part", "description", "name", "function"))  # noqa: E731
    lines = [say(b) for b in bom if isinstance(b, dict)]
    motors = [b for b, text in zip([b for b in bom if isinstance(b, dict)], lines) if _STEPPER.search(text) and not _NOT_A_MOTOR.search(text) and not _STEPS_IT.search(text)]
    if not motors or any(_STEPS_IT.search(t) for t in lines):
        return []
    return [f"{b.get('part_number') or b.get('item')}: a stepper motor with no stepper driver in the parts list; a pin or a relay cannot turn it. "
            "Add a driver rated for its coil current, wire its STEP and DIR, and have the firmware send the steps" for b in motors[:3]]


_SWITCHES_A_LOAD = re.compile(r"mosfet|transistor|\bBJT\b|relay|contactor|\bSSR\b|triac|h[- ]?bridge|\bdrivers?\b|\bESC\b|speed controller|smart (?:plug|socket|outlet)|remote socket|motor shield"
                             r"|\b(?:DRV88\d\d|TB6612|L29[38]N?|ULN2\d{3}|IRL?[FZ]\w+|IRL\w+|AO34\d\d|2N7\d+|TIP1\d\d|S8050|BC\d{3}|LR7843)|繼電器|继电器|場效|场效|電晶體|晶体管|驅動|驱动|插座|智慧插頭|开关模块|開關模組", re.I)
_A_LOAD = re.compile(r"\bpump\b|\bmotor\b|solenoid|\bvalve\b|heating (?:pad|element|mat)|水泵|馬達|马达|電磁閥|电磁阀", re.I)


def unswitched(name: str, bound: dict[str, Any], bom: list) -> str | None:
    """A pump on a controller's pin with nothing between them passes every simulated run and burns the pin. A cat fountain's wiring named a MOSFET stage
    that its parts list did not hold (24 Dec 2026). What counts is a part in the list, not a word in the wiring or in a line's reasons."""
    say = lambda b: " ".join(str(b.get(k) or "") for k in ("part_number", "item", "part", "name", "description", "function"))  # noqa: E731
    lines = {str(b.get("part_number")): say(b) for b in bom if isinstance(b, dict)}
    how = str(bound.get("how") or "")
    if any(_SWITCHES_A_LOAD.search(t) for t in lines.values()):
        return None
    if (said := _SWITCHES_A_LOAD.search(how)):
        why = f"its wiring says \"{said[0]}\", and no line of the parts list is one"
    elif _A_LOAD.search(lines.get(str(bound.get("part_number")), "")):
        why = "a controller's pin cannot carry what this takes, and nothing in the parts list switches it"
    else:
        return None
    return (f"function.behaviour.signals.{name}: {why}. List and price the ready-made switch or driver module that stands between the pin and the load "
            "(for a motor, pump or coil with its flyback diode), rated for the load's starting current; if a listed part has it built in, say so in that part's item")


def unsourced(spec: dict[str, Any], mj: dict[str, Any], bom: list) -> list[str]:
    """A signal on a pin needs a part that makes it or acts on it. The simulator moves the pin by itself, so firmware that reads
    "fan_jammed" passes although nothing in the design can tell that a fan is jammed."""
    fn = mj.get("function") if isinstance(mj, dict) else None
    bound = ((fn or {}).get("behaviour") or {}).get("signals") if isinstance(fn, dict) and isinstance(fn.get("behaviour"), dict) else None
    parts = {str(b.get("part_number")) for b in bom if isinstance(b, dict) and b.get("part_number")}
    out = []
    own = [n for n, b in bound.items() if n not in (spec.get("signals") or {}) and isinstance(b, dict) and "sensors" in b] if isinstance(bound, dict) else []
    for name in [*(spec.get("signals") or {}), *own]:
        b = bound.get(name) if isinstance(bound, dict) else None
        if not isinstance(b, dict) or not ({"pin", "sensors", "any_of"} & set(b)):
            continue
        kind = (spec["signals"].get(name) or {"kind": "quantity"}).get("kind")
        verb = "switches or drives" if kind == "output" else "senses"
        at = f"function.behaviour.signals.{name}"
        if str(b.get("part_number") or "") not in parts and str(b.get("part_number") or "").strip():
            out.append(f"{at}: {b['part_number']!r} is not the part_number of a line in your bom; list the part, or name the one that {verb} it; HS moves this pin itself, so a pass does not show the part exists")
        elif not str(b.get("part_number") or "").strip():
            out.append(f"{at}: name the part that {verb} it (part_number, from your bom), and list it if it is not there; HS moves this pin itself, so a pass does not show the part exists")
        elif len(str(b.get("how") or "").strip()) < 12:
            out.append(f"{at}: say how {b['part_number']} {'acts on this pin' if kind == 'output' else 'puts this level on the pin'} (how), in a few words")
        elif kind == "output" and (wrong := unswitched(name, b, bom)):
            out.append(wrong)
    return out


def filled(rule: dict[str, Any], signals: dict[str, Any]) -> dict[str, Any]:
    """A sound rule with what HS adds from its words: how often a beeper sounds, "at once", a round whose length the designer has to say."""
    r, words = dict(rule), str(rule.get("quote") or "")
    if r["type"] == "repeats" and r.get("within_s") is None:
        r["lasts"] = {"open": True}  # how long the whole round takes is the designer's to say, and is then held to
    if r["type"] in ("when", "fault") and r.get("within_s") is None and not r.get("after_s") and _AT_ONCE.search(words):
        r |= {"within_s": AT_ONCE_S, "at_once": True}
    if r["type"] in ("when", "count", "fault") and not r.get("for_s"):
        if counted({**r, "times": 1}, signals) and (n := times_said(words)):
            r["times"] = n
        elif _BRIEF_SAID.search(words):
            r["brief"] = True
    return r


def make_spec(signals: dict[str, dict[str, Any]], rules: list[dict[str, Any]], not_checked: list[dict[str, Any]] | None = None,
              declared_only: list[dict[str, Any]] | None = None) -> dict[str, Any]:
    good, left = [], list(not_checked or [])
    signals = {k: dict(v) for k, v in signals.items()}
    rules = [once(r, signals) for r in rules]
    if one := same_key(signals, rules):
        rules = _renamed(rules, one)
    for r in rules:
        why = rule_problem(r, signals)
        if why:
            left.append({"kind": "rule", "quote": str(r.get("quote") or "") if isinstance(r, dict) else "", "why": f"HS cannot run this rule: {why}"})
        else:
            good.append(filled({**r, "id": r.get("id") or f"r{len(good) + 1}"}, signals))
    used = {a["signal"] for r in good for k in ("when", "then", "cond", "until", "finally") for a in atoms(r.get(k))}
    used |= {e for r in good for e in r.get("events") or []}
    used |= {str(r.get(k)) for r in good for k in ("signal", "event", "output") if r.get(k)} | {str((r.get("fault") or {}).get("signal")) for r in good}
    for n, s in signals.items():
        if s.get("assumed") and n in used:
            left.append({"kind": "assumed", "quote": n.replace("_", " "), "why": "you did not say what starts it, so HS assumes a button; say so if it should start another way"})
    return {"schema": SCHEMA, "class": CLASS if good else None, "signals": {k: v for k, v in signals.items() if k in used},
            "rules": [{**r, "says": plain(r, signals)} for r in good], "not_checked": left, "declared_only": declared_only or []}


def open_figures(spec: dict[str, Any]) -> list[tuple[str, dict[str, Any]]]:
    """The figures the client left open: (the name the designer fills in, where it goes)."""
    out = []
    for r in spec["rules"]:
        out += [(f"{r['id']}.{a['signal']}", a) for k in ("when", "then", "cond", "until") for a in atoms(r.get(k)) if a.get("open")]
        if r["type"] == "hold" and r.get("open"):
            out.append((f"{r['id']}.{r['signal']}", r))
        if (r.get("lasts") or {}).get("open"):
            out.append((f"{r['id']}.seconds", r["lasts"]))
    return out


def resolve(spec: dict[str, Any], mj: dict[str, Any]) -> tuple[dict[str, Any], list[str], list[dict[str, Any]]]:
    """The spec with the designer's figures in the places the client left open: (spec, problems, what was chosen)."""
    spec = json.loads(json.dumps(spec))
    given = ((mj.get("function") or {}).get("behaviour") or {}).get("figures") if isinstance(mj.get("function"), dict) else None
    fails, chosen = [], []
    for name, spot in open_figures(spec):
        row = (given or {}).get(name) if isinstance(given, dict) else None
        if not isinstance(row, dict) or not _finite(row.get("value")) or not str(row.get("basis") or "").strip():
            fails.append(f"function.behaviour.figures.{name}: {{\"value\": n, \"basis\": \"...\"}}; the client gave no figure for this, so choose one and say why")
            continue
        spot["value"] = float(row["value"])
        chosen.append({"figure": name, "value": spot["value"], "basis": str(row["basis"])[:300]})
    for r in spec["rules"]:
        if not fails:
            r["says"] = plain(r, spec["signals"])
    return spec, fails, chosen


# ----------------------------------------------------------------------------------------------- the designer's world

HOW = """`function.behaviour` in design/machine.json says how your machine meets the world. HS runs your compiled firmware against it.

```json
"function": {"behaviour": {
  "signals": {
    "<event>":    {"pin": 2, "active_low": true, "part_number": "<from your bom>", "how": "reed switch closes to GND when the door is shut"},
    "<quantity>": {"state": "<state>", "sensors": [{"pin": "A0", "points": [[0, 0.5], [100, 4.5]]},
                                                    {"pin": 3, "above": 80, "active_low": true}]},
    "<output>":   {"pin": 5, "active_low": false},
    "<report>":   {"hid": "button 1"}
  },
  "states": {"<state>": {"start": 20, "min": 0, "max": 120, "rest": 25, "leak_per_s": 0.002, "drain_per_s": 0, "basis": "where these come from"}},
  "flows": [{"output": "<output>", "state": "<state>", "per_s": 1.5, "part_number": "<from your bom>", "basis": "..."}]
}},
"controller": {"catalog_id": "arduino_uno", "fqbn": "arduino:avr:uno", "sketch": "firmware/x/x.ino"}
```

- Every signal on a pin names the part that senses it or that it drives (`part_number`, a line of your bom) and `how` that part makes the level
  or acts on it. A pin gives 20 mA: for anything stronger, `how` names the listed transistor, driver or relay board between them. A fan's tach line gives pulses, not a level; a relay does not turn a stepper; a sensor that is not in the bom senses nothing.
- HS looks up what each sensor and switch really puts on its wire (`hs_part_signal` tells you before you choose one): an ultrasonic module answers with a
  pulse and an INA219 over I2C, so neither can be read as a voltage or a level. HS simulates levels, contacts, voltages and counted pulses; choose parts that give one.
- Bind EVERY signal listed above, by its exact name. You may add your own under new names: outputs (a second relay, a lamp), and what only your
  firmware reads (a knob, a current sensor, marks on a wheel), as a quantity with `state` and `sensors`. HS moves it as declared; no rule is about it.
- More than one controller: give `"controllers": {"top": {...}, "bottom": {...}}` in place of `"controller"`, and `"controller": "top"` on each
  signal; an event wired to several takes `"controller": ["top", "bottom"], "pin": {"top": 2, "bottom": 2}`. HS runs them together in one
  world. A serial wire between them: `"links": [{"from": "far", "tx": 1, "to": "near", "rx": 0, "cable": "<event>", "basis": "..."}]`, on the
  hardware serial pins (`Serial1` on a Leonardo or Pro Micro), one row for each direction used. HS carries every byte, garbled when the speeds
  differ. SoftwareSerial and I2C between two controllers are not simulated.
- The firmware HS tests is the firmware the client flashes. HS refuses code that is switched off (`#ifdef` of a name nothing defines, `#if 0`,
  a flag that never changes), code nothing calls, and a note that says to uncomment something. Bind the real keys, not pins added for the test.
- An output that is something a phone or computer does when told, not a pin: `{"hid_on": "system wake", "hid_off": "system sleep", "start": true}`
  (or `serial_on` / `serial_off`: printed text). It stays as it was last told; `start` is how it is before anything is said.
- An output that one pin switches on and another off, such as a remote control's two keys or a latching relay: `{"on_by": "key_on", "off_by": "key_off",
  "start": false, "press_s": 0.3}`, with `key_on` and `key_off` outputs of your own, each on its pin. A press shorter than `press_s` does nothing.
- event: a pin, or, where it follows from a state, `{"pin": 3, "state": "position", "above": 598}` (or `below`): an end switch.
- quantity: `state` is what the world holds, in the unit given above. `sensors` are how the firmware sees it: `points` are
  [quantity, volts at the terminal] for an analog pin, at least two; `above` or `below` is a switch that closes past that figure;
  `{"pin": 3, "every": 15, "from": 0, "to": 4}` is one that closes again and again as the quantity grows (marks on a wheel, slots, a cam).
  A quantity nothing you switch can change (daylight, a knob, a joystick) needs only `state` with `start`, `min`, `max`.
- report: `{"hid": "button 1"}` (also `key 4`, `x`, `y`, `rx`, `ry`, `hat up`, `consumer 233`, `system sleep`; `key 225 + key 28` for keys held together) from an ATmega32U4 board's own USB,
  or `{"serial": "DOOR OPEN"}`: a line the firmware prints that contains this text.
- state: moves at the sum of its flows, minus `drain_per_s`, minus `leak_per_s` x (value - `rest`), and stops at `min` and `max`.
- flow: `per_s` is the change per second with the output fully on; negative takes away. `"needs": ["<other output>"]` when both must
  be on (a safety contactor in series). `"from": "<state>"` when it is taken from another state (a pump from a reservoir: it moves
  nothing once that one is at its `min`).
- An output is judged by what its load feels. Pulses at least 20 times a second (PWM, by `analogWrite` or in your own code) are one level, their
  average: on when that is above 5% (1% for a lamp that moves no state), off only when no pulse is left. Slower than that, it is a blink.
- `active_low`: true for an input that reads LOW when it is so (a switch to ground with a pull-up), or an output driven LOW to switch on.
- output driven by several pins, such as a stepper's coils: `{"any_of": ["coil_1", "coil_2", "coil_3", "coil_4"], "part_number": "...", "how": "..."}`,
  with each coil an output of your own: on while any of them is.
- Every figure needs a `basis`: the part's datasheet, a calculation, or a measurement still to be made.
"""

# only for a machine with keys or a cable to pull: most have neither, and the brief is long enough
HOW_KEYS = """Keys, and cables that may come out. Bind each as it is wired; HS presses it there.

- event that is a key in a matrix: `{"key": {"read": 2, "strobe": 8}}`: the pin the firmware reads and the one it drives, on `"controller"`
  if there are several. `"diode"`: `"to_strobe"` (the default: current goes from read to strobe, for strobes driven LOW), `"to_read"` (strobes
  driven HIGH, reads pulled down) or false (none; then three keys make a fourth). A switch straight to ground: `"strobe": "gnd"`. A read pin
  needs a pull-up, the firmware's own or a resistor, or it floats.
- keys behind shift registers: `"chains": {"far": {"595": {"data": 16, "clock": 15, "latch": 10}, "165": {"data": 14, "clock": 15, "load": 10,
  "tied": {"D6": 1, "D7": 0}}, "cable": "<event>", "basis": "..."}}`, then `{"key": {"read": "far.D3", "strobe": "far.Q0"}}`. `"chips": 2` for two
  in a row: the second one's are D8 to D15, Q8 to Q15. Every 165 input needs a resistor or a tie.
- `"resistors": [{"at": ["far.D0", "far.D1"], "to": "vcc", "basis": "10k each"}, {"at": 14, "to": "gnd", "basis": "..."}]`.
- event that is a cable: `{"cable": "in"}` if the event means it is plugged in, `{"cable": "out"}` if it means it is out; add `pin` and
  `active_low` if a pin senses it. Give `"cable": "<that event>"` to every chain, link and key it carries: pulled out, all of them are gone.
- event that a "together" rule names for keys in general: `{"keys": [{"read": 2, "strobe": 8, "hid": "key 4"}, ...]}` with EVERY key there is;
  the first is the one the other rules press. `"controller"`, `"diode"` and `"cable"` as for `key`; `"hid": null` for a key that sends nothing (Fn).
"""


def _num(d: Any, key: str, at: str, fails: list[str], default: float | None = None) -> float | None:
    v = d.get(key, default) if isinstance(d, dict) else None
    if not _finite(v):
        fails.append(f"{at}.{key}: a number")
        return None
    return float(v)


def hardware(spec: dict[str, Any], mj: dict[str, Any], bom: list) -> tuple[dict[str, Any] | None, list[str]]:
    """The declared world, checked: (world, problems naming the field to change)."""
    fails: list[str] = []
    root = "function.behaviour"
    fn = mj.get("function") if isinstance(mj.get("function"), dict) else {}
    b = fn.get("behaviour") if isinstance(fn.get("behaviour"), dict) else {}
    parts = {str(line.get("part_number")) for line in bom if isinstance(line, dict)}
    several = mj.get("controllers") if isinstance(mj.get("controllers"), dict) and mj["controllers"] else None
    boards: dict[str, dict[str, Any]] = {}
    for key, c in (several or {"": mj.get("controller")}).items():
        at, c = f"controllers.{key}" if several else "controller", c if isinstance(c, dict) else {}
        known = firmware_sim.controller(str(c.get("catalog_id") or ""))
        if known is None or c.get("fqbn") != known.get("fqbn"):
            return None, [f"{at}.catalog_id: one of {sorted(firmware_sim.controllers())} with its matching fqbn"]
        if not isinstance(c.get("sketch"), str) or not c["sketch"].strip():
            fails.append(f"{at}.sketch: path to the firmware sketch inside design/")
        boards[key] = {"fqbn": c["fqbn"], "sketch": c.get("sketch"), "full": float(known["analog_full_scale_v"]), "name": known["name"].split("(")[0].strip()}
    first = next(iter(boards))
    bind = b.get("signals") if isinstance(b.get("signals"), dict) else {}
    states: dict[str, dict[str, Any]] = {}
    for name, st in (b.get("states") if isinstance(b.get("states"), dict) else {}).items():
        at = f"{root}.states.{name}"
        if not isinstance(st, dict):
            fails.append(f"{at}: an object")
            continue
        row = {"start": _num(st, "start", at, fails), "min": _num(st, "min", at, fails), "max": _num(st, "max", at, fails),
               "leak": _num(st, "leak_per_s", at, fails, 0.0), "drain": _num(st, "drain_per_s", at, fails, 0.0)}
        row["rest"] = _num(st, "rest", at, fails, row["start"])
        if None in row.values():
            continue
        if not row["min"] <= row["start"] <= row["max"] or row["min"] >= row["max"]:
            fails.append(f"{at}: min <= start <= max, with min below max")
        if row["leak"] < 0:
            fails.append(f"{at}.leak_per_s: 0 or more; a leak runs towards rest")
        if not str(st.get("basis") or "").strip():
            fails.append(f"{at}.basis: say where these figures come from")
        states[name] = row

    pins_used: dict[str, str] = {}

    def port(pin: Any, at: str, ctl: str | None = None, of: str | None = None, voltage: bool = False) -> str | None:
        """The chip's port behind a pin, taken for ``of`` (or this one field): two things on one pin are a mistake, two keys are not.
        ``voltage``: it is read as a voltage, which an analog input with no port can do too."""
        ctl, of = here if ctl is None else ctl, of or at
        p = firmware_sim.arduino_port(boards[ctl]["fqbn"], pin)
        ch = firmware_sim.analog_channel(boards[ctl]["fqbn"], pin) if p is None else None
        if ch is not None and voltage:
            p = f"ADC{ch}"
        if p is None:
            fails.append(f"{at}.pin: {pin} of {boards[ctl]['name']} is an analog input only: it takes a sensor's `points`, and cannot switch or be read as a level" if ch is not None
                         else f"{at}.pin: a pin of {boards[ctl]['name']} (e.g. 3 or 'A0'), not {pin!r}")
        elif f"{ctl}/{p}" in pins_used and pins_used[f"{ctl}/{p}"] != of:
            fails.append(f"{at}.pin: {pin} is already used by {pins_used[f'{ctl}/{p}']}")
        else:
            pins_used[f"{ctl}/{p}"] = of
        return p

    here = first
    wiring = _Wiring(b, boards, bind, spec["signals"], port, fails)

    outputs: dict[str, dict[str, Any]] = {}
    inputs: list[dict[str, Any]] = []
    events: dict[str, dict[str, Any]] = {}
    quantities: dict[str, dict[str, Any]] = {}
    reports: dict[str, dict[str, Any]] = {}
    told: dict[str, dict[str, Any]] = {}
    joined: dict[str, list[str]] = {}  # one thing driven by several pins, such as a stepper by its coils
    sigs = spec["signals"]
    for name in sigs:
        if not isinstance(bind.get(name), dict):
            fails.append(f"{root}.signals.{name}: missing; say how your machine meets this {sigs[name]['kind']}")
    for name, row in bind.items():
        if not isinstance(row, dict):
            continue
        # a name the request does not have is the designer's own: an output, or something only the firmware reads (a knob, marks on a wheel)
        at, kind = f"{root}.signals.{name}", (sigs.get(name) or {"kind": "quantity" if "sensors" in row else "output"})["kind"]
        on = row.get("controller", first)
        ons = on if isinstance(on, list) and kind == "event" and on else [on]
        if any(o not in boards for o in ons):
            fails.append(f"{at}.controller: one of {', '.join(boards)}")
            continue
        ctl = here = ons[0]
        if kind == "output" and any(k in row for k in ("hid_on", "hid_off", "serial_on", "serial_off")):
            way = "hid" if "hid_on" in row or "hid_off" in row else "serial"
            pair = [str(row.get(f"{way}_{k}") or "").strip() for k in ("on", "off")]
            if not all(pair) or not isinstance(row.get("start"), bool):
                fails.append(f"{at}: give both `{way}_on` and `{way}_off`, and `start`: true or false, how it is before the firmware says anything")
                continue
            if way == "hid" and firmware_sim.BOARDS[boards[ctl]["fqbn"]][0] != "atmega32u4":
                fails.append(f"{at}: {boards[ctl]['name']} has no USB port of its own; use arduino_leonardo")
            told[name] = {"way": way, "on": " ".join(pair[0].lower().split()) if way == "hid" else pair[0],
                          "off": " ".join(pair[1].lower().split()) if way == "hid" else pair[1], "start": row["start"], "ctl": ctl}
        elif kind == "output" and ("on_by" in row or "off_by" in row):
            press = row.get("press_s", 0.1)
            if not all(isinstance(row.get(k), str) for k in ("on_by", "off_by")) or row["on_by"] == row["off_by"] or not isinstance(row.get("start"), bool) or not _finite(press) or not 0 < press <= 5:
                fails.append(f"{at}: `on_by` and `off_by` name two of your own outputs, `start` is true or false, and `press_s` how long a press has to last (0.1 when left out)")
                continue
            told[name] = {"way": "pins", "on": row["on_by"], "off": row["off_by"], "start": row["start"], "ctl": ctl, "press_s": float(press)}
        elif kind == "output" and "any_of" in row:
            joined[name] = row["any_of"] if isinstance(row["any_of"], list) else []
        elif kind == "output":
            outputs[name] = {"port": port(row.get("pin"), at), "low": row.get("active_low") is True, "ctl": ctl}
        elif kind == "event":
            src = {"wires": [], "low": row.get("active_low") is True}
            if "key" in row or "keys" in row:
                src["keys"] = wiring.keys_of(name, row, ctl, at)
                events[name] = src
                continue
            if name in wiring.cables:
                src["cable"] = row["cable"]
                if row.get("pin") is None:
                    events[name] = src
                    continue
            for ctl in ons:  # one switch may be wired to several controllers, on a pin of each
                pin = row.get("pin")
                src["wires"].append((ctl, port(pin.get(ctl) if isinstance(pin, dict) else pin, at, ctl)))
            if row.get("state") is not None:
                side = [k for k in ("above", "below") if _finite(row.get(k))]
                if row["state"] not in states or len(side) != 1:
                    fails.append(f"{at}: `state` names one of your states, with one of `above` or `below`")
                    continue
                st = states[row["state"]]
                if not (st["min"] < row[side[0]] <= st["max"] if side[0] == "above" else st["min"] <= row[side[0]] < st["max"]):
                    fails.append(f"{at}.{side[0]}: {row['state']} runs from {st['min']:g} to {st['max']:g}, so this never changes")
                src.update(state=row["state"], side=side[0], at=float(row[side[0]]))
            events[name] = src
        elif kind == "quantity":
            if row.get("state") not in states:
                fails.append(f"{at}.state: one of your states ({', '.join(states) or 'none declared'})")
                continue
            quantities[name] = {"state": row["state"]}
            sensors = row.get("sensors") if isinstance(row.get("sensors"), list) else []
            for i, s in enumerate(sensors):
                sat = f"{at}.sensors[{i}]"
                s = s if isinstance(s, dict) else {}
                p = port(s.get("pin"), sat, voltage=s.get("points") is not None)
                if s.get("points") is not None:
                    pts = s["points"]
                    ch = firmware_sim.analog_channel(boards[ctl]["fqbn"], s.get("pin"))
                    if ch is None:
                        fails.append(f"{sat}.pin: points need an analog pin such as A0")
                    if not isinstance(pts, list) or len(pts) < 2 or not all(isinstance(q, list) and len(q) == 2 and all(map(_finite, q)) for q in pts) \
                            or len({q[0] for q in pts}) != len(pts):
                        fails.append(f"{sat}.points: at least two [quantity, volts] pairs, each quantity once")
                        continue
                    pts = sorted([float(q[0]), float(q[1])] for q in pts)
                    if any(not 0 <= v <= boards[ctl]["full"] for _, v in pts):
                        fails.append(f"{sat}.points: volts at the terminal, 0 to {boards[ctl]['full']:g}")
                    inputs.append({"id": f"a{len(inputs)}", "signal": name, "channel": ch, "points": pts, "ctl": ctl, "full": boards[ctl]["full"]})
                else:
                    side = [k for k in ("above", "below", "every") if _finite(s.get(k))]
                    if len(side) != 1:
                        fails.append(f"{sat}: give `points`, or one of `above`, `below` or `every`")
                        continue
                    if side == ["every"]:  # marks on a wheel, slots, a cam: closed over the same stretch of every turn
                        a, z = s.get("from", 0), s.get("to")
                        if s["every"] <= 0 or not _finite(a) or not _finite(z) or not 0 <= a < z <= s["every"] or z - a >= s["every"]:
                            fails.append(f"{sat}: with `every`, `from` and `to` say where in each stretch it is closed: 0 <= from < to <= every")
                            continue
                        inputs.append({"id": f"d{len(inputs)}", "signal": name, "port": p, "side": "every", "at": float(s["every"]), "from": float(a), "to": float(z), "low": s.get("active_low") is True, "ctl": ctl})
                        continue
                    inputs.append({"id": f"d{len(inputs)}", "signal": name, "port": p, "side": side[0], "at": float(s[side[0]]), "low": s.get("active_low") is True, "ctl": ctl})
        else:
            if isinstance(row.get("hid"), str) and row["hid"].strip():
                reports[name] = {"hid": " ".join(row["hid"].lower().split()), "ctl": ctl}
                want = ANDROID_PAD.get(name.lower().split("_")[-1]) if spec.get("gamepad_host") == "android" else None
                axis = any(a["signal"] == name and a["op"] in ("above", "below") for r in spec["rules"] for a in atoms(r.get("then")))
                if want and not axis and reports[name]["hid"] != want:
                    fails.append(f"{at}.hid: an Android phone takes `{want}` for this, not `{reports[name]['hid']}`; send and bind `{want}`")
                if firmware_sim.BOARDS[boards[ctl]["fqbn"]][0] != "atmega32u4":
                    fails.append(f"{at}.hid: {boards[ctl]['name']} has no USB port of its own; use arduino_leonardo, or report over serial")
            elif isinstance(row.get("serial"), str) and row["serial"].strip():
                reports[name] = {"serial": row["serial"].strip(), "ctl": ctl}
            else:
                fails.append(f"{at}: `hid` (\"button 1\") or `serial` (text the firmware prints)")
    for name, r in told.items():
        if r["way"] == "pins" and any(r[k] not in outputs for k in ("on", "off")):
            fails.append(f"{root}.signals.{name}: `on_by` and `off_by` name outputs of your own that have a pin; {', '.join(sorted(outputs)) or 'none'} have one")
    for name, of in joined.items():
        if len(of) < 2 or any(n not in outputs or outputs[n].get("any_of") for n in of):
            fails.append(f"{root}.signals.{name}.any_of: at least two of your other outputs, each with its own pin (a stepper's coils)")
        else:
            outputs[name] = {"port": None, "low": False, "ctl": outputs[of[0]]["ctl"], "any_of": list(of)}
    flows = []
    for i, f in enumerate(b.get("flows") if isinstance(b.get("flows"), list) else []):
        at = f"{root}.flows[{i}]"
        if not isinstance(f, dict) or f.get("output") not in outputs or f.get("state") not in states:
            fails.append(f"{at}: `output` and `state` name one of your outputs and states")
            continue
        rate = _num(f, "per_s", at, fails)
        needs = f.get("needs") or []
        if not isinstance(needs, list) or any(n not in outputs for n in needs):
            fails.append(f"{at}.needs: a list of your outputs")
            needs = []
        if f.get("from") is not None and f["from"] not in states:
            fails.append(f"{at}.from: one of your states")
        if str(f.get("part_number")) not in parts:
            fails.append(f"{at}.part_number: {f.get('part_number')!r} is not a part_number in the bom")
        if not str(f.get("basis") or "").strip():
            fails.append(f"{at}.basis: say where the rate comes from")
        if rate:
            flows.append({"output": f["output"], "state": f["state"], "per_s": rate, "needs": needs, "from": f.get("from")})
    for name, q in quantities.items():
        for r in spec["rules"]:
            for k in ("when", "cond", "then", "until"):
                for a in atoms(r.get(k)):
                    st = states[q["state"]]
                    if a["signal"] == name and a["op"] != "within" and not st["min"] < a["value"] < st["max"]:
                        fails.append(f"{root}.states.{q['state']}: must run past {a['value']:g} on both sides for \"{r.get('quote')}\" to be tried")
    wiring.finish(spec, events, reports)
    if fails:
        return None, list(dict.fromkeys(fails))
    for key, board in boards.items():
        board["bound"] = {p.partition("/")[2] for p in pins_used if p.partition("/")[0] == key}
        board["usb"] = any(r["ctl"] == key and "hid" in r for r in reports.values()) or any(r["ctl"] == key and r["way"] == "hid" for r in told.values())
    return {"boards": boards, "outputs": outputs, "told": told, "events": events, "inputs": inputs, "quantities": quantities,
            "reports": reports, "states": states, "flows": flows, "contacts": wiring.contacts, "chips": wiring.chips, "tied": wiring.tied,
            "resistors": wiring.resistors, "links": wiring.links, "cables": wiring.cables}, []


class _Wiring:
    """Keys, shift registers, resistors, cables and the serial wires between controllers, as the designer declares them."""

    def __init__(self, b: dict[str, Any], boards: dict[str, Any], bind: dict[str, Any], sigs: dict[str, Any], port: Any, fails: list[str]):
        self.boards, self.port, self.fails, self.first = boards, port, fails, next(iter(boards))
        self.contacts: list[dict[str, Any]] = []
        self.chips: dict[str, list[dict[str, Any]]] = {k: [] for k in boards}
        self.tied: dict[str, dict[str, int]] = {k: {} for k in boards}
        self.resistors: dict[str, dict[str, int]] = {k: {} for k in boards}
        self.links: list[dict[str, Any]] = []
        self.cables: dict[str, str] = {}      # event -> whether it means the cable is in or out
        self.chains: dict[str, dict[str, Any]] = {}
        root = "function.behaviour"
        for name, row in bind.items():
            if isinstance(row, dict) and "cable" in row and "key" not in row and (sigs.get(name) or {}).get("kind") == "event":
                if row["cable"] in ("in", "out") and len(self.cables) < 7:
                    self.cables[name] = row["cable"]
                else:
                    fails.append(f"{root}.signals.{name}.cable: \"in\" when the event means it is plugged in, \"out\" when it means it is out")
        for name, c in (b.get("chains") if isinstance(b.get("chains"), dict) else {}).items():
            at, c = f"{root}.chains.{name}", c if isinstance(c, dict) else {}
            ctl = c.get("controller", self.first)
            if ctl not in boards or not re.fullmatch(r"\w+", str(name)) or not (isinstance(c.get("595"), dict) or isinstance(c.get("165"), dict)):
                fails.append(f"{at}: `595` and/or `165` with their pins, and `controller`, one of {', '.join(boards)}")
                continue
            if not str(c.get("basis") or "").strip():
                fails.append(f"{at}.basis: the wiring this follows")
            chain = {"ctl": ctl, "cable": self._cable(c, at)}
            for kind, last in (("595", "latch"), ("165", "load")):
                row = c.get(kind)
                if not isinstance(row, dict):
                    continue
                n = row.get("chips", 1)
                if not isinstance(n, int) or not 1 <= n <= 4:
                    fails.append(f"{at}.{kind}.chips: 1 to 4")
                    continue
                ports = [port(row.get(k), f"{at}.{kind}.{k}", ctl, "the keys' wiring") for k in ("data", "clock", last)]
                chain[kind] = (len(self.chips[ctl]), 8 * n)
                self.chips[ctl].append({"kind": kind, **dict(zip(("data", "clock", "latch"), ports)), "count": n, "cable": self.group(chain["cable"])})
                for pin, level in (row.get("tied") if isinstance(row.get("tied"), dict) else {}).items():
                    if (m := re.fullmatch(r"D(\d+)", str(pin))) and int(m.group(1)) < 8 * n and kind == "165" and level in (0, 1):
                        self.tied[ctl][f"d{chain[kind][0]}.{m.group(1)}"] = int(level)
                    else:
                        fails.append(f"{at}.{kind}.tied: 165 inputs, as {{\"D7\": 0}}")
            self.chains[str(name)] = chain
        for i, r in enumerate(b.get("resistors") if isinstance(b.get("resistors"), list) else []):
            at, r = f"{root}.resistors[{i}]", r if isinstance(r, dict) else {}
            if r.get("to") not in ("vcc", "gnd") or r.get("controller", self.first) not in boards or not str(r.get("basis") or "").strip():
                fails.append(f"{at}: `at` (a pin, \"far.D0\", or a list), `to` \"vcc\" or \"gnd\", and a `basis`")
                continue
            for spot in r["at"] if isinstance(r.get("at"), list) else [r.get("at")]:
                ctl, node = self.node(spot, r.get("controller", self.first), at, taken=False)
                if node:
                    self.resistors[ctl][node] = int(r["to"] == "vcc")
        for i, k in enumerate(b.get("links") if isinstance(b.get("links"), list) else []):
            at, k = f"{root}.links[{i}]", k if isinstance(k, dict) else {}
            a, z = k.get("from"), k.get("to")
            if a not in boards or z not in boards or a == z:
                fails.append(f"{at}: `from` and `to` are two of your controllers ({', '.join(boards)})")
                continue
            tx = {firmware_sim.arduino_port(boards[a]["fqbn"], t): (t, u) for t, _, u in firmware_sim.serial_pins(boards[a]["fqbn"])}
            rx = {firmware_sim.arduino_port(boards[z]["fqbn"], r): (r, u) for _, r, u in firmware_sim.serial_pins(boards[z]["fqbn"])}
            p, q = port(k.get("tx"), f"{at}.tx", a), port(k.get("rx"), f"{at}.rx", z)
            if p not in tx or q not in rx:
                fails.append(f"{at}: a serial wire goes from a transmit pin (`tx`: {', '.join(str(t) for t, _ in tx.values())} on {boards[a]['name']}) to a receive pin "
                             f"(`rx`: {', '.join(str(r) for r, _ in rx.values())} on {boards[z]['name']})")
                continue
            if not str(k.get("basis") or "").strip():
                fails.append(f"{at}.basis: the wiring this follows")
            self.links.append({"from": a, "to": z, "tx": p, "rx": q, "tx_uart": tx[p][1], "rx_uart": rx[q][1], "cable": self._cable(k, at)})

    def group(self, cable: str | None) -> int:
        return list(self.cables).index(cable) if cable in self.cables else 7

    def _cable(self, row: dict[str, Any], at: str) -> str | None:
        name = row.get("cable")
        if name is not None and name not in self.cables:
            self.fails.append(f"{at}.cable: the event that is this cable, bound as `{{\"cable\": \"in\"}}` or `\"out\"`")
        return name if name in self.cables else None

    def node(self, spot: Any, ctl: str, at: str, taken: bool = True) -> tuple[str, str | None]:
        """(controller, the harness's name) of a pin, a shift register's pin such as "far.D3", gnd or vcc."""
        if str(spot).lower() in ("gnd", "vcc"):
            return ctl, str(spot).lower()
        if m := re.fullmatch(r"(\w+)\.([QD])(\d+)", str(spot)):
            chain, kind = self.chains.get(m.group(1)) or {}, "595" if m.group(2) == "Q" else "165"
            if kind not in chain or int(m.group(3)) >= chain[kind][1]:
                self.fails.append(f"{at}: no {'output' if kind == '595' else 'input'} {spot!r}; name one of your chains and a pin of its {kind}")
                return ctl, None
            return chain["ctl"], f"{m.group(2).lower()}{chain[kind][0]}.{int(m.group(3))}"
        if not taken:
            p = firmware_sim.arduino_port(self.boards[ctl]["fqbn"], spot)
            if p is None:
                self.fails.append(f"{at}: a pin of {self.boards[ctl]['name']}, or a shift register's such as \"far.D0\", not {spot!r}")
            return ctl, p
        return ctl, self.port(spot, at, ctl, "the keys' wiring")

    def _contact(self, k: Any, ctl: str, at: str, event: str | None) -> int | None:
        k = k if isinstance(k, dict) else {}
        ctl, way = k.get("controller", ctl), {"to_strobe": ">", True: ">", "to_read": "<", False: "-"}.get(k.get("diode", True))
        if ctl not in self.boards or way is None:
            self.fails.append(f"{at}: `read` and `strobe`, with `diode` \"to_strobe\", \"to_read\" or false, and `controller` one of {', '.join(self.boards)}")
            return None
        (c1, a), (c2, z) = self.node(k.get("read"), ctl, f"{at}.read"), self.node(k.get("strobe"), ctl, f"{at}.strobe")
        if a is None or z is None:
            return None
        on = {c for c, n in ((c1, a), (c2, z)) if n not in ("gnd", "vcc")}
        if len(on) != 1 or a == z:
            self.fails.append(f"{at}: `read` and `strobe` are two different points on one controller")
            return None
        own = self._cable(k, at)
        chained = {self.chains[m.group(1)]["cable"] for s in (k.get("read"), k.get("strobe")) if (m := re.match(r"(\w+)\.", str(s))) and m.group(1) in self.chains}
        hid = " ".join(str(k["hid"]).lower().split()) if k.get("hid") else None
        self.contacts.append({"ctl": on.pop(), "a": a, "b": z, "way": way, "opens": own, "behind": {own, *chained} - {None}, "event": event, "hid": hid, "at": f"{k.get('read')} and {k.get('strobe')}"})
        return len(self.contacts) - 1

    def keys_of(self, name: str, row: dict[str, Any], ctl: str, at: str) -> list[int]:
        if "key" in row:
            got = [self._contact({"cable": row.get("cable"), **row["key"]} if isinstance(row["key"], dict) else None, ctl, f"{at}.key", name)]
        else:
            rows = row["keys"] if isinstance(row["keys"], list) else []
            if len(rows) < 2 or len(rows) > 140 or any(not isinstance(k, dict) or "hid" not in k for k in rows):
                self.fails.append(f"{at}.keys: every key, 2 to 140 of them, each {{\"read\": .., \"strobe\": .., \"hid\": \"key 4\"}}")
                return []
            got = [self._contact(k, ctl, f"{at}.keys[{i}]", name if i == 0 else None) for i, k in enumerate(rows)]
        return [i for i in got if i is not None]

    def finish(self, spec: dict[str, Any], events: dict[str, Any], reports: dict[str, Any]) -> None:
        """What only shows once everything is declared."""
        for k in self.links:   # a controller at the far end of a cable is behind it, and so is all it has
            for c in self.contacts:
                if c["ctl"] == k["from"] and k["cable"] and not any(r["ctl"] == k["from"] for r in reports.values()):
                    c["behind"] = c["behind"] | {k["cable"]}
            if any("serial" in r and r["ctl"] == end and k[u] == "0" for r in reports.values() for end, u in ((k["from"], "tx_uart"), (k["to"], "rx_uart"))):
                self.fails.append("function.behaviour.links: a controller cannot print a report on the serial port that carries the link")
        for name, chain in self.chains.items():
            if "165" in chain:
                row, bits = chain["165"]
                nodes = {f"d{row}.{i}": f"D{i}" for i in range(bits)}
                used = {n for c in self.contacts if c["ctl"] == chain["ctl"] for n in (c["a"], c["b"])}
                loose = [d for n, d in nodes.items() if n not in self.tied[chain["ctl"]] and n not in self.resistors[chain["ctl"]]]
                if loose:
                    self.fails.append(f"function.behaviour.chains.{name}: 74HC165 inputs {', '.join(loose)} read at random when nothing holds them: a key's needs a resistor "
                                      f"(`resistors`), one with no key a tie (`\"tied\": {{\"{next((d for n, d in nodes.items() if n not in used and d in loose), loose[0])}\": 0}}`); wire it so too")
        for r in spec["rules"]:
            if r["type"] == "together" and r.get("event") in events and len(events[r["event"]].get("keys") or []) < 2:
                self.fails.append(f"function.behaviour.signals.{r['event']}: the client speaks of keys in general (\"{r.get('quote')}\"), so list them all: "
                                  "`{\"keys\": [{\"read\": 2, \"strobe\": 8, \"hid\": \"key 4\"}, ...]}`")
            gone = {(r.get("fault") or {}).get("signal")} if r["type"] == "fault" else {a["signal"] for a in atoms(r.get("when"))} if r["type"] == "when" else set()
            for cable in gone & set(self.cables):
                for a in atoms(r.get("then")):
                    key = key_of(spec["rules"], spec["signals"], a["signal"]) if a["op"] == "off" and a["signal"] in reports else None
                    if key in events and not any(cable in self.contacts[i]["behind"] for i in (events[key].get("keys") or [])[:1]):
                        self.fails.append(f"function.behaviour.signals.{key}: \"{r.get('quote')}\" is tried by holding this key and pulling {cable}, so bind it to a key on the "
                                          f"far side of it (`key`, whose chain, link or `cable` is {cable})")


def key_of(rules: list[dict[str, Any]], signals: dict[str, Any], report: str) -> str | None:
    """The one key that brings a report about: a rule says so, or says that letting go of the key ends it."""
    for r in rules:
        when, then = atoms(r.get("when")), atoms(r.get("then"))
        if r["type"] == "when" and len(when) == 1 and signals[when[0]["signal"]]["kind"] == "event" and any(a["signal"] == report and a["op"] == when[0]["op"] for a in then):
            if signals[when[0]["signal"]].get("momentary"):
                return when[0]["signal"]
    return None


# ---------------------------------------------------------------------------------------------------------- the world

def on_level(hw: dict[str, Any], name: str) -> float:
    """The share of the time above which an output is on: less for a lamp, unless it is there to warm or move something."""
    return LIT if _LAMP.search(name) and not any(name in (f["output"], *f["needs"]) for f in hw["flows"]) else ON


def felt(times: list[float], raw: list[float], level: float) -> tuple[list[float], list[float]]:
    """What a load feels of an output at each look: (the average, the highest share of the time it was on), over the whole cycle where the
    output pulses at least every ``CYCLE_S``. A look is as short as 10 ms or less, so the low half of a 30 Hz cycle fills some looks by itself.
    Only what lies between two pulses is joined: from the end of the last pulse the output is off, at once. ``raw`` is the share of each look
    that the output was on; a look that ends in a time-lapse jump counts for the moment the firmware really ran."""
    mean, high = list(raw), list(raw)
    if not raw or max(raw) <= level or min(raw) > level:
        return mean, high
    span = [DT, *(min(b - a, DT) for a, b in zip(times, times[1:]))]
    at, last = list(itertools.accumulate(span)), None
    for j, v in enumerate(raw):
        if v <= level:
            continue
        if last is not None and last < j - 1:
            k = last  # back to the look in which the last pulse began
            if raw[k] < FULL and k and raw[k - 1] > level:
                k -= 1
            while k and raw[k] >= FULL and raw[k - 1] > level and at[j] - at[k] <= CYCLE_S + 1e-6:
                k -= 1
            if at[j] - at[k] <= CYCLE_S + 1e-6:
                share = sum(x * w for x, w in zip(raw[k:j], span[k:j])) / max(sum(span[k:j]), 1e-9)
                mean[k:j], high[k:j] = [share] * (j - k), [max(raw[k:j])] * (j - k)
        last = j
    return mean, high


class World:
    """The declared states, moved by whatever the outputs do, with a script of what happens to the machine."""

    def __init__(self, hw: dict[str, Any], sc: dict[str, Any]):
        self.hw, self.sc, self.t = hw, sc, 0.0
        self.speed, self.drive = float(sc.get("speed", 1.0)), float(sc.get("drive", 1.0))
        self.x = {n: float((sc.get("start") or {}).get(n, s["start"])) for n, s in hw["states"].items()}
        self.said: dict[str, bool] = {n: False for n in hw["events"]}
        self.lost: set[str] = set()
        self.dead: set[str] = set()
        self.frozen: dict[str, float] = {}
        self.down: set[int] = set()     # keys held that are no event of their own
        spots = [(c["ctl"], c["a"], c["b"]) for c in hw["contacts"]]
        self.same = [[j for j, z in enumerate(spots) if z == a] for a in spots]
        self.script = sorted(sc.get("script") or [], key=lambda e: e[0])
        self.next = 0
        self.jumped = False
        self.times: list[float] = []
        self.rows: list[tuple[dict[str, float], dict[str, float], dict[str, bool]]] = []
        self.n = 0

    def _rate(self, name: str, outs: dict[str, float]) -> float:
        s = self.hw["states"][name]
        if name in self.sc.get("still", ()) and self.t >= self.sc.get("still_from", 0.0):
            return 0.0
        r = -s["drain"] - s["leak"] * (self.x[name] - s["rest"])
        for f in self.hw["flows"]:
            if f["output"] in self.dead:
                continue
            duty = min([outs.get(f["output"], 0.0), *(outs.get(n, 0.0) for n in f["needs"])])
            if f["from"] and self.x[f["from"]] <= self.hw["states"][f["from"]]["min"]:
                duty = 0.0
            if f["state"] == name:
                r += f["per_s"] * self.drive * duty
            if f["from"] == name:
                r -= abs(f["per_s"]) * self.drive * duty
        return r * self.speed

    def _move(self, dt: float, outs: dict[str, float]) -> None:
        fastest = max([s["leak"] * self.speed for s in self.hw["states"].values()] + [1e-9])
        n = max(1, min(200, math.ceil(dt * fastest * 10)))
        for _ in range(n):
            rates = {k: self._rate(k, outs) for k in self.x}
            for k, r in rates.items():
                s = self.hw["states"][k]
                self.x[k] = min(s["max"], max(s["min"], self.x[k] + r * dt / n))

    def event(self, name: str) -> bool:
        e = self.hw["events"][name]
        if e.get("state"):
            return self.x[e["state"]] >= e["at"] if e["side"] == "above" else self.x[e["state"]] <= e["at"]
        if e.get("cable"):
            return self.cut(name) == (e["cable"] == "out")
        if e.get("keys"):  # two names for one switch are down together
            return any(self._held(i) for i in self.same[e["keys"][0]])
        return self.said[name]

    def _held(self, i: int) -> bool:
        event = self.hw["contacts"][i]["event"]
        return i in self.down or event is not None and self.said[event]

    def cut(self, cable: str) -> bool:
        return cable in self.lost or self.said[cable] == (self.hw["events"][cable]["cable"] == "out")

    def quantity(self, name: str) -> float:
        return self.x[self.hw["quantities"][name]["state"]]

    def _apply(self, what: dict[str, Any]) -> None:
        for k, v in (what.get("set") or {}).items():
            self.x[k] = float(v)
        self.said.update(what.get("events") or {})
        for i, down in (what.get("keys") or {}).items():
            (self.down.add if down else self.down.discard)(i)
        if what.get("lose"):
            self.lost.add(what["lose"])
        if what.get("kill"):
            self.dead.add(what["kill"])

    def step(self, t: float, pins: dict[str, float]) -> dict[str, Any]:
        outs = {n: (1.0 - pins.get(n, 0.0) if o["low"] else pins.get(n, 0.0)) for n, o in self.hw["outputs"].items()}
        outs |= {n: min(1.0, sum(outs[m] for m in o["any_of"])) for n, o in self.hw["outputs"].items() if o.get("any_of")}
        if t == 0:  # before the firmware has run every pin floats, and nothing is switched
            outs = dict.fromkeys(outs, 0.0)
        self._move(max(0.0, t - self.t), outs)
        self.t = t
        while self.next < len(self.script) and self.script[self.next][0] <= t + 1e-9:
            self._apply(self.script[self.next][1])
            self.next += 1
        self.times.append(t)
        self.rows.append((outs, {q: self.quantity(q) for q in self.hw["quantities"]}, {e: self.event(e) for e in self.hw["events"]}))
        self.n += 1
        soon = self.script[self.next][0] - t if self.next < len(self.script) else 1.0
        # after a jump the firmware gets one ordinary step to act on the new time before HS decides to jump again
        skip = 0.0 if self.jumped or soon < DT else self._skip(t)
        self.jumped = skip > 0
        return {**self._levels(), **({"next_s": max(soon, 0.0005)} if soon < DT else {"skip_s": skip})}

    def _levels(self) -> dict[str, Any]:
        dig: dict[str, bool] = {}
        ana: dict[str, float] = {}
        for n, e in self.hw["events"].items():
            on = self.event(n) and (n not in self.lost or bool(e.get("cable")))  # a cut wire reads as a switch that never closes
            dig[f"e_{n}"] = on != e["low"]
        for i, c in enumerate(self.hw["contacts"]):
            dig[f"k{i}"] = self._held(i) and c["event"] not in self.lost and not (c["opens"] and self.cut(c["opens"]))
        for i, n in enumerate(self.hw["cables"]):
            dig[f"x{i}"] = self.cut(n)
        for s in self.hw["inputs"]:
            v, cut = self.quantity(s["signal"]), s["signal"] in self.lost
            if "points" in s:
                ana[s["id"]] = {"low": 0.0, "high": s["full"]}[self.sc.get("lost_reads", "low")] if cut else \
                    max(0.0, _along(s["points"], v) + (((self.n * 7919) % 11) - 5) / 5 * s["full"] / 2046)
            else:
                on = (v >= s["at"] if s["side"] == "above" else s["from"] <= v % s["at"] < s["to"] if s["side"] == "every" else v <= s["at"]) and not cut
                dig[s["id"]] = on != s["low"]
        return {"digital": dig, "analog": ana}

    def _skip(self, t: float) -> float:
        """How far to jump ahead: nothing near a moment the script or the judge cares about."""
        lapse = float(self.sc["lapse_live"] if t < self.sc.get("still_from", 0.0) else self.sc.get("lapse") or 0.0)
        if lapse <= 0:
            return 0.0
        ahead = [a for a, _ in self.sc["slow"] if a > t]
        if any(a <= t <= b for a, b in self.sc["slow"]):
            return 0.0
        return max(0.0, min([lapse, *(a - t - DT for a in ahead)]))


class Table:
    """Several controllers in one world: each step waits until every one of them has reported its pins."""

    def __init__(self, world: World, names: list[str]):
        self.world, self.here, self.pins, self.round = world, set(names), {}, 0
        self.t, self.answer, self.turn = 0.0, {}, threading.Condition()

    def seated(self, name: str, play: Any) -> Any:
        try:
            return play(_Seat(self, name))
        finally:
            with self.turn:
                self.here.discard(name)
                if self.here and self.here <= set(self.pins):
                    self._deal()

    def _deal(self) -> None:
        merged = {k: v for p in self.pins.values() for k, v in p.items()}
        self.answer = self.world.step(self.t, merged)
        self.pins, self.t, self.round = {}, 0.0, self.round + 1
        self.turn.notify_all()

    def step(self, name: str, t: float, pins: dict[str, float]) -> dict[str, Any]:
        with self.turn:
            now = self.round
            self.pins[name], self.t = pins, max(self.t, t)
            if self.here <= set(self.pins):
                self._deal()
            elif not self.turn.wait_for(lambda: self.round != now, timeout=120):
                raise TimeoutError("another controller of this machine stopped answering")
            return self.answer


class _Seat:
    def __init__(self, table: Table, name: str):
        self.table, self.name = table, name

    def step(self, t: float, pins: dict[str, float]) -> dict[str, Any]:
        return self.table.step(self.name, t, pins)


def _along(points: list[list[float]], x: float) -> float:
    """Volts at ``x`` on the sensor's line; beyond the last point it goes on at the same slope, as most sensors do for a little."""
    i = min(max(bisect.bisect_left([p[0] for p in points], x), 1), len(points) - 1)
    (x0, y0), (x1, y1) = points[i - 1], points[i]
    return y0 + (y1 - y0) * (x - x0) / (x1 - x0)


# -------------------------------------------------------------------------------------------------- what was observed

_HELD = re.compile(r"key|button|consumer|system|hat")


class Seen:
    """Everything one run showed, by signal and time."""

    def __init__(self, spec: dict[str, Any], hw: dict[str, Any], world: World, runs: dict[str, dict[str, Any]] | None):
        self.kinds = {**{n: "output" for n in hw["outputs"]}, **{n: s["kind"] for n, s in spec["signals"].items()}}
        self.told = hw["told"]
        self.level = {n: on_level(hw, n) for n in hw["outputs"]}
        self._felt: dict[str, tuple[list[float], list[float]]] = {}
        kept = {hw["quantities"][r["signal"]]["state"] for r in spec["rules"] if r["type"] == "hold" and r["signal"] in hw["quantities"]}
        works = {f["output"] for f in hw["flows"] if f["state"] in kept} | {n for f in hw["flows"] if f["state"] in kept for n in f["needs"]}
        self.gap = {n: STEADY_S if n in works or _SIGNALLING.search(n) else DROP_S for n in self.kinds}
        self.t, self.rows = world.times, world.rows
        self.edges = {n: p["states"] for run in (runs or {}).values() for n, p in ((run or {}).get("pins") or {}).items() if p.get("states") is not None}
        self.lines: dict[str, list[tuple[float, float]]] = {}
        self.missing: list[str] = []
        host = {k: usb_hid.timeline(((runs or {}).get(k) or {}).get("usb") or {}) if b["usb"] else ({}, set()) for k, b in hw["boards"].items()}

        def control(name: str, ctl: str, what: str) -> list[tuple[float, float]]:
            controls, declared = host[ctl]
            if " + " in what:  # keys held together, such as Shift and a letter: down while all of them are
                lines = [control(name, ctl, w.strip()) for w in what.split(" + ")]
                held, rows = [0.0] * len(lines), []
                for t, k, v in sorted((t, k, v) for k, line in enumerate(lines) for t, v in line):
                    held[k] = v
                    rows.append((t, float(min(held) > 0.5)))
                return rows
            if runs is not None and what not in declared:
                self.missing.append(f"{name}: the device does not declare a control called \"{what}\" "
                                    f"(it has {', '.join(sorted(declared)[:24]) or 'none; is the board seen as a USB device?'})")
            return controls.get(what, [])

        def printed(ctl: str, what: str) -> list[float]:
            return [float(t) for t, text in ((runs or {}).get(ctl) or {}).get("uart_lines") or [] if what in text]

        # every key and button the computer saw go down or up, whether or not a signal is bound to it
        self.moves = sorted((t, what, v > 0.5) for controls, _ in host.values() for what, line in controls.items() if _HELD.match(what) for t, v in line)
        self.bound = {w.strip() for r in hw["reports"].values() if "hid" in r for w in r["hid"].split(" + ")}
        self.contacts = hw["contacts"]
        for name, r in hw["reports"].items():
            # a printed line counts as "on" for a second from when it was printed
            self.lines[name] = control(name, r["ctl"], r["hid"]) if "hid" in r else [e for t in printed(r["ctl"], r["serial"]) for e in ((t, 1.0), (t + 1.0, 0.0))]
        for name, r in hw["told"].items():  # something the host does when told: it stays as it was last told
            if r["way"] == "pins" and any(r[k] not in hw["outputs"] for k in ("on", "off")):
                self.lines[name] = [(0.0, float(r["start"]))]  # the declaration is at fault, and said to be
                continue
            says = {k: self._presses(r[k], r["press_s"]) if r["way"] == "pins" else [t for t, v in control(name, r["ctl"], r[k]) if v > 0.5] if r["way"] == "hid" else printed(r["ctl"], r[k]) for k in ("on", "off")}
            self.lines[name] = [(0.0, float(r["start"])), *sorted([(t, 1.0) for t in says["on"]] + [(t, 0.0) for t in says["off"]])]

    def _presses(self, name: str, least: float) -> list[float]:
        """When an output has been on for ``least`` seconds without a break: from then on a key it presses counts as pressed."""
        out, since = [], None
        for t, row in zip(self.t, self.rows):
            if row[0].get(name, 0.0) > 0.5:
                since = t if since is None else since
                if since >= 0 and t - since >= least - 1e-9:
                    out.append(t)
                    since = -1.0  # this press has counted
            else:
                since = None
        return out

    def held(self, t: float) -> set[str]:
        now: dict[str, bool] = {}
        for at, what, down in self.moves:
            if at > t + 1e-9:
                break
            now[what] = down
        return {what for what, down in now.items() if down}

    def went_down(self, a: float, b: float) -> list[str]:
        up: set[str] = set()
        out = []
        for t, what, down in self.moves:
            if down and what not in up and a <= t <= b:
                out.append(what)
            (up.add if down else up.discard)(what)
        return out

    def _i(self, t: float) -> int:
        return max(0, min(len(self.t) - 1, bisect.bisect_right(self.t, t + 1e-9) - 1))

    def report(self, name: str, t: float) -> float:
        line = self.lines.get(name) or []
        i = bisect.bisect_right([e[0] for e in line], t + 1e-9) - 1
        return line[i][1] if i >= 0 else 0.0

    def fed(self, name: str) -> tuple[list[float], list[float]]:
        """An output over the run, as its load feels it (``felt``)."""
        if name not in self._felt:
            self._felt[name] = felt(self.t, [row[0].get(name, 0.0) for row in self.rows], self.level.get(name, ON))
        return self._felt[name]

    def value(self, name: str, i: int) -> float:
        kind = self.kinds[name]
        _, qs, evs = self.rows[i]
        if name in self.told:
            return self.report(name, self.t[i])
        return self.fed(name)[0][i] if kind == "output" else qs[name] if kind == "quantity" else float(evs[name]) if kind == "event" else self.report(name, self.t[i])

    def true(self, a: dict[str, Any], i: int) -> bool:
        v, op = self.value(a["signal"], i), a["op"]
        if self.kinds[a["signal"]] == "output" and a["signal"] not in self.told:
            # pulses too short to do the work are not "on", and an output that still gives them is not "off" either
            level = self.level.get(a["signal"], ON)
            return v > level if op == "on" else self.fed(a["signal"])[1][i] <= level
        if op in ("on", "off"):
            return (v > 0.5) == (op == "on")
        return v > a["value"] if op == "above" else v < a["value"] if op == "below" else abs(v - a["value"]) <= _tol(a)

    def holds(self, cond: dict[str, Any], i: int) -> bool:
        return (all if "all" in cond else any)(self.true(a, i) for a in atoms(cond))

    def first(self, cond: dict[str, Any], a: float, b: float) -> float | None:
        for i in range(self._i(a), self._i(b) + 1):
            if self.t[i] >= a - 1e-9 and self.holds(cond, i):
                return self.t[i]
        return None

    def broken(self, cond: dict[str, Any], a: float, b: float) -> float | None:
        """When the condition stopped holding between a and b. An output that is asked to be on may pulse, as a beeper does."""
        gap: dict[int, float] = {}
        for i in range(self._i(a), self._i(b) + 1):
            ok = []
            for k, atom in enumerate(atoms(cond)):
                if self.true(atom, i):
                    gap.pop(k, None)
                    ok.append(True)
                else:
                    since = gap.setdefault(k, self.t[i])
                    ok.append(self.kinds[atom["signal"]] == "output" and atom["op"] == "on" and self.t[i] - since < self.gap[atom["signal"]])
            if not (all if "all" in cond else any)(ok):
                return self.t[i]
        return None

    def spells(self, cond: dict[str, Any], a: float, b: float, join: float) -> list[tuple[float, float]]:
        """The stretches in which the condition held, gaps shorter than ``join`` closed."""
        out: list[list[float]] = []
        last = -2
        for i in range(self._i(a), self._i(b) + 1):
            if self.t[i] >= a and self.holds(cond, i):
                if out and (last == i - 1 or self.t[i] - out[-1][1] <= join):  # in time-lapse two looks may be further apart than ``join``
                    out[-1][1] = self.t[i]
                else:
                    out.append([self.t[i], self.t[i]])
                last = i
        return [(p, q) for p, q in out]


def _tol(a: dict[str, Any]) -> float:
    return float(a["tol"]) if a.get("tol") is not None else max(abs(float(a["value"])) * 0.05, 1e-6)


# ----------------------------------------------------------------------------------------------------------- the runs

UNSHOWN = "not shown: "  # a run that could not show anything; it is neither a pass nor a failure


class Untestable(Exception):
    """HS cannot bring this rule about; the message says why, in words for the client."""


def _neg(a: dict[str, Any]) -> dict[str, Any]:
    flip = {"on": "off", "off": "on", "above": "below", "below": "above"}
    return {**a, "op": flip[a["op"]]}


def _round(rule: dict[str, Any]) -> float:
    """Seconds a "repeats" rule's whole round takes: the client's figure, or the designer's."""
    return float(rule["within_s"] if rule.get("within_s") is not None else rule["lasts"]["value"])


def _wait(rule: dict[str, Any]) -> float:
    """How long a rule itself waits, from its cause to when it acts."""
    return float(rule.get("after_s") or 0) + float(rule.get("held_s") or 0)


CLOCK_S = 19.0  # a run that waits for a time of day begins 20 s before it; from this moment the time has all but come


def _before(clock: str) -> str:
    """The clock module's reading at power-on, 20 s before "HH:MM"."""
    h, m = map(int, clock.split(":"))
    mins = (h * 60 + m - 1) % 1440
    return f"2026-06-10T{mins // 60:02d}:{mins % 60:02d}:40"


def starts_after(rule: dict[str, Any], spec: dict[str, Any]) -> list[str]:
    """The buttons that start again what a rule keeps off until somebody presses another one ("off until I press reset"), in the order to press them."""
    sig, ends = spec["signals"], atoms(rule.get("until"))
    if not ends or not all(sig[a["signal"]].get("momentary") and a["op"] == "on" for a in ends):
        return []
    off = {a["signal"] for a in atoms(rule.get("then")) if a["op"] == "off"}
    names = [a["signal"] for r in spec["rules"] if r["id"] != rule["id"] and r["type"] == "when" and any(t["signal"] in off and t["op"] == "on" for t in atoms(r["then"]))
             for a in atoms(r["when"]) if a["op"] == "on" and sig[a["signal"]].get("momentary")]
    return [n for n in dict.fromkeys(names) if n not in {a["signal"] for a in ends}]


class Apart(Exception):
    """The outputs a rule stops cannot be on at one moment, so each needs a run of its own."""


class How(NamedTuple):
    """How an output is got on: what to make true, by when it must be on, how much of that the rule itself waits, and how long it then stays on."""
    conds: list[dict[str, Any]]
    by: float
    wait: float = 0.0
    for_s: float = math.inf


class Planner:
    """``lag``: how long an output of this design was seen to need, by (rule, output), where that is longer than HS reckoned with; ``apart``: the
    rules whose outputs were seen not to be on together. Both come from a first round of runs (``fair``)."""

    def __init__(self, spec: dict[str, Any], hw: dict[str, Any], lag: dict[tuple[str, str], float] | None = None, apart: Any = ()):
        self.spec, self.hw, self.sig = spec, hw, spec["signals"]
        self.lag, self.apart, self.only, self.partly = lag or {}, set(apart), None, {}
        self.rules = spec["rules"]
        self.figures: dict[str, set[float]] = {}
        for r in self.rules:
            for k in ("when", "then", "cond", "until"):
                for a in atoms(r.get(k)):
                    if self.kind(a["signal"]) == "quantity":
                        self.figures.setdefault(a["signal"], set()).add(float(a["value"]))
            if r["type"] == "hold":
                self.figures.setdefault(r["signal"], set()).add(float(r["value"]))
        self.rest = self._rest()

    def kind(self, name: str) -> str:
        return (self.sig.get(name) or {"kind": "output"})["kind"]

    def momentary(self, name: str) -> bool:
        return self.kind(name) == "event" and bool(self.sig[name].get("momentary")) and name not in self.hw["cables"]

    def beyond(self, name: str, figure: float, side: str) -> float:
        """A value clearly past ``figure`` that crosses no other figure the request gives for this quantity."""
        st = self.hw["states"][self.hw["quantities"][name]["state"]]
        others = [st["max"] if side == "above" else st["min"], *(f for f in self.figures.get(name, ()) if (f > figure) == (side == "above") and f != figure)]
        room = min(abs(f - figure) for f in others)
        step = min(0.05 * (st["max"] - st["min"]), room * 0.5)
        return figure + step if side == "above" else figure - step

    def make(self, a: dict[str, Any], so: bool = True) -> dict[str, Any]:
        """The script action that makes a condition true (or not)."""
        a = a if so else ({**a, "op": "above"} if a["op"] == "within" else _neg(a))
        name = a["signal"]
        if self.kind(name) == "event":
            e = self.hw["events"][name]
            if not e.get("state"):
                return {"events": {name: a["op"] == "on"}}
            st = self.hw["states"][e["state"]]
            into = (e["side"] == "above") == (a["op"] == "on")
            step = 0.05 * (st["max"] - st["min"])
            v = min(st["max"], e["at"] + step) if into else max(st["min"], e["at"] - step)
            return {"set": {e["state"]: v}}
        v = float(a["value"]) if a["op"] == "within" else self.beyond(name, float(a["value"]), a["op"])
        return {"set": {self.hw["quantities"][name]["state"]: v}}

    def undo(self, a: dict[str, Any]) -> dict[str, Any]:
        """The script action that ends a condition: back to where the machine rests, where that ends it."""
        if self.kind(a["signal"]) == "quantity":
            st = self.hw["quantities"][a["signal"]]["state"]
            v = self.rest["start"][st]
            if not (v > a["value"] if a["op"] == "above" else v < a["value"] if a["op"] == "below" else abs(v - a["value"]) <= _tol(a)):
                return {"set": {st: v}}
        return self.make(a, False)

    def _between(self, a: dict[str, Any], ends: list[dict[str, Any]]) -> dict[str, Any] | None:
        """For "off above 45 until below 40": a value that is neither, where only firmware that remembers gets it right."""
        for u in ends:
            if u["signal"] == a["signal"] and self.kind(a["signal"]) == "quantity" and {a["op"], u["op"]} == {"above", "below"}:
                return {"set": {self.hw["quantities"][a["signal"]]["state"]: (float(a["value"]) + float(u["value"])) / 2}}
        return None

    def _rest(self) -> dict[str, Any]:
        """Where nothing the rules wait for is happening: the state every run starts from."""
        start = {n: s["start"] for n, s in self.hw["states"].items()}
        whens = [r["when"] for r in self.rules if r.get("when")] + [r["cond"] for r in self.rules if r["type"] == "never"]
        plugged = {n: way == "in" for n, way in self.hw["cables"].items()}
        free = [n for n, s in self.sig.items() if s["kind"] == "event" and not s.get("momentary") and n not in plugged]

        def active(ev: dict[str, bool], q: dict[str, float]) -> int:
            return sum(self._so(w, {**plugged, **ev}, q) for w in whens)

        asked = [n for n in self.hw["quantities"] if n in self.sig]  # what only the firmware reads stays where its state is
        q = {n: start[self.hw["quantities"][n]["state"]] for n in asked}
        for n in asked:
            st = self.hw["states"][self.hw["quantities"][n]["state"]]
            holds = [float(r["value"]) for r in self.rules if r["type"] == "hold" and r["signal"] == n]
            marks = sorted({st["min"], *self.figures.get(n, ()), st["max"]})
            tries = holds + [q[n]] + [(a + b) / 2 for a, b in zip(marks, marks[1:])]
            q[n] = min(tries, key=lambda v: (active(dict.fromkeys(free, False), {**q, n: v}), tries.index(v)))
        ev = dict.fromkeys(free, False)
        if len(free) <= 8:
            ev = min((dict(zip(free, c)) for c in itertools.product((False, True), repeat=len(free))),
                     key=lambda e: (active(e, q), sum(e.values())))
        else:
            for n in free:
                ev[n] = min((False, True), key=lambda v: (active({**ev, n: v}, q), v))
        return self._place(ev, q)

    def _so(self, cond: dict[str, Any], ev: dict[str, bool], q: dict[str, float]) -> bool:
        """Whether a condition is so with the events and quantities like this, and nobody pressing anything."""
        def yes(a: dict[str, Any]) -> bool:
            k = self.kind(a["signal"])
            if k == "event":
                return ev.get(a["signal"], False) == (a["op"] == "on")
            if k != "quantity":
                return a["op"] == "on"  # assume the machine is running, so what forbids it is seen
            v = q[a["signal"]]
            return v > a["value"] if a["op"] == "above" else v < a["value"] if a["op"] == "below" else abs(v - a["value"]) <= _tol(a)
        return (all if "all" in cond else any)(yes(a) for a in atoms(cond))

    def _place(self, ev: dict[str, bool], q: dict[str, float]) -> dict[str, Any]:
        """The state a run starts from, with the lasting events and the quantities like this."""
        events, start = {}, {n: s["start"] for n, s in self.hw["states"].items()}
        used = [a for r in self.rules for k in ("when", "cond") for a in atoms(r.get(k))]
        plugged = {n: way == "in" for n, way in self.hw["cables"].items()}
        for n, v in q.items():
            start[self.hw["quantities"][n]["state"]] = v
        for n, v in ev.items():
            e = self.hw["events"][n]
            if e.get("state"):
                bound = {a["signal"] for a in used if self.kind(a["signal"]) == "quantity"}
                if not any(self.hw["quantities"][b]["state"] == e["state"] for b in bound):
                    start.update(self.make({"signal": n, "op": "on" if v else "off"})["set"])
                    if not v:  # an end switch is off anywhere along the stroke; start in the middle of what is left
                        st = self.hw["states"][e["state"]]
                        others = [o["at"] for m, o in self.hw["events"].items() if o.get("state") == e["state"]]
                        start[e["state"]] = (min([*others, st["max"]]) + max([st["min"], *others])) / 2 if len(others) > 1 else (e["at"] + (st["min"] if e["side"] == "above" else st["max"])) / 2
            else:
                events[n] = v
        return {"events": {**events, **plugged}, "start": start, "ev": ev, "q": q}

    # -- the state the machine is meant to be working in

    def _drivers(self, name: str) -> set[str]:
        """The outputs that move a quantity."""
        st = self.hw["quantities"][name]["state"]
        return {n for f in self.hw["flows"] if f["state"] == st for n in (f["output"], *f["needs"])}

    def wanted(self, rule: dict[str, Any]) -> set[str]:
        """The outputs and reports that have to come on for a rule."""
        asks = [a for a in atoms(rule.get("then")) if a["op"] != "off"] + ([{"signal": rule["signal"]}] if rule["type"] == "hold" else [])
        return {n for a in asks for n in (self._drivers(a["signal"]) if self.kind(a["signal"]) == "quantity" else {a["signal"]})}

    def _modes(self, rule: dict[str, Any]) -> list[tuple[str, list[Any]]]:
        """What the other rules speak of both ways round ("in the dock it glows, out of it the cue is paused"): each with the values it can
        have. Neither way is then "nothing is happening", and counting what is happening cannot say which is the ordinary one. What only one
        rule waits for (a jam, a full tank) stays as it is at rest, and so does what the machine moves by itself."""
        conds = [c for r in self.rules if r["id"] != rule["id"] for c in (r.get("when"), r.get("cond") if r["type"] == "never" else None) if c]
        mine = {a["signal"] for a in atoms(rule.get("when"))}
        moved = {st for f in self.hw["flows"] for st in (f["state"], f["from"]) if st}
        ev, q, out = self.rest["ev"], self.rest["q"], []
        plugged = {n: way == "in" for n, way in self.hw["cables"].items()}

        def heard(n: str, v: Any) -> bool:
            e, x = ({**plugged, **ev, n: v}, q) if n in ev else ({**plugged, **ev}, {**q, n: v})
            return any(self._so(c, e, x) for c in conds if any(a["signal"] == n for a in atoms(c)))

        for n in [*ev, *q]:
            st = (self.hw["events"].get(n) or self.hw["quantities"].get(n) or {}).get("state")
            if n in mine or st in moved or n in ev and st and sum(e.get("state") == st for e in self.hw["events"].values()) > 1:
                continue
            if n in ev:
                values = [ev[n], not ev[n]]
            else:
                marks = sorted({self.hw["states"][st]["min"], *self.figures.get(n, ()), self.hw["states"][st]["max"]})
                values = [q[n], *((a + b) / 2 for a, b in zip(marks, marks[1:]) if not a <= q[n] <= b)]
            values = [v for v in values if heard(n, v)]
            if len(values) > 1:
                out.append((n, values))
        return out

    def grounds(self, rule: dict[str, Any]) -> list[dict[str, Any]]:
        """The states to run a rule in that does not say its own. "Every 45 min" is meant for the machine at work, so what the other rules
        make of a state decides: one in which they have this very output off is out, then one they call paused, stopped or at fault. Where
        more than one is left the client has not said which is meant, and all of them are tried."""
        modes, home = self._modes(rule), self.rest
        if not modes:
            return [home]
        if len(modes) <= 3:
            picks = [dict(zip([n for n, _ in modes], vs)) for vs in itertools.product(*(vs for _, vs in modes))]
        else:
            picks = [{}, *({n: v} for n, vs in modes for v in vs if v != {**home["ev"], **home["q"]}[n])]
        want, names = self.wanted(rule), {n for n, _ in modes}
        plugged = {n: way == "in" for n, way in self.hw["cables"].items()}
        rows = []
        for pick in picks:
            ev, q = {**home["ev"], **{n: v for n, v in pick.items() if n in home["ev"]}}, {**home["q"], **{n: v for n, v in pick.items() if n in home["q"]}}
            now = [r for r in self.rules if r["id"] != rule["id"] and (c := r.get("when") or (r.get("cond") if r["type"] == "never" else None)) and self._so(c, {**plugged, **ev}, q)]
            off = any(a["signal"] in want and a["op"] == ("on" if r["type"] == "never" else "off") for r in now if not r.get("for_s")
                      for a in atoms(r["cond"] if r["type"] == "never" else r.get("then")))
            about = [r for r in now if names & {a["signal"] for a in atoms(r.get("when"))}]
            rows.append((off, any(halts(r) for r in about), any(halts_said(r) and halts(r) is None for r in about), self._place(ev, q)))
        for k in range(3):
            rows = [r for r in rows if not r[k]] or rows
        return [r[3] for r in rows]

    def said(self, ground: dict[str, Any]) -> str:
        """A state in words: how each lasting thing the rules speak of stands."""
        used = {a["signal"] for r in self.rules for k in ("when", "cond") for a in atoms(r.get(k))}
        told = [_say_atom({"signal": n, "op": "on" if v else "off"}, self.sig) for n, v in ground["ev"].items() if n in used]
        moved = {f["state"] for f in self.hw["flows"]}
        told += [f"{n.replace('_', ' ')} at {v:.4g} {self.sig[n].get('unit') or ''}".rstrip() for n, v in ground["q"].items() if n in used and self.hw["quantities"][n]["state"] not in moved]
        return " and ".join(told)

    # -- how long the world takes

    def travel(self, state: str, a: float, b: float, drive: float = 1.0) -> float | None:
        """Seconds for the state to get from a to b with every flow that helps fully on; None when it cannot."""
        s = self.hw["states"][state]
        up = b > a
        push = sum(f["per_s"] for f in self.hw["flows"] if f["state"] == state and (f["per_s"] > 0) == up) * drive
        x, t = a, 0.0
        dt = max(abs(b - a) / max(abs(push), 1e-9) / 400, 1e-3)
        for _ in range(40_000):
            if (x >= b) if up else (x <= b):
                return t
            r = push - s["drain"] - s["leak"] * (x - s["rest"])
            if (r <= 0) if up else (r >= 0):
                return None
            x, t = x + r * dt, t + dt
        return None

    def window(self, rule: dict[str, Any], cond: dict[str, Any], start: dict[str, float]) -> float:
        """How long the machine has: the client's time, or HS's figure, longer where the world itself needs longer."""
        if rule.get("within_s") is not None:
            return max(float(rule["within_s"]), 0.05)
        # a press must reach a phone at once; a printed line, or word that a sensor has failed, is in time with everything else
        pressed = rule["type"] != "fault" and not any(self.kind(a["signal"]) == "quantity" and not self.sig[a["signal"]].get("dial") for a in atoms(rule.get("when")))
        need = REPORT_S if pressed and all("hid" in self.hw["reports"].get(a["signal"], {}) for a in atoms(cond)) else REACT_S
        if (rule.get("fault") or {}).get("kind") == "output_dead":
            need = 60.0
        for a in atoms(cond):
            if self.kind(a["signal"]) == "quantity":
                st = self.hw["quantities"][a["signal"]]["state"]
                took = self.travel(st, start.get(st, self.hw["states"][st]["start"]), float(a["value"]))
                if took is None:
                    raise Untestable(f"with the flows declared, {a['signal'].replace('_', ' ')} can never get to {a['value']:g}")
                need = max(need, 2.0 * took + REACT_S)
        return need

    # -- bringing the machine to where a rule can be broken

    def provider(self, a: dict[str, Any], but: dict[str, Any]) -> How | None:
        """What to do so that an output comes on, from another rule that says it must."""
        for r in self.rules:
            if r is but or r["id"] == but["id"] or r["type"] != "when" or r.get("after_s", 0) and r["after_s"] > 60:
                continue
            if any(t["signal"] == a["signal"] and t["op"] == a["op"] for t in atoms(r["then"])):
                need = atoms(r["when"]) if "all" in r["when"] else atoms(r["when"])[:1]
                wait = _wait(r)
                return How(need, wait * 1.05 + min(self.window(r, {"all": [a]}, self.rest["start"]), 60.0), wait, float(r.get("for_s") or math.inf))
        for r in self.rules:  # "start: heat to 175 C" says when the heater must be on without naming it
            for q in atoms(r["then"]) if r["type"] == "when" and r["id"] != but["id"] and a["op"] == "on" else []:
                if self.kind(q["signal"]) != "quantity":
                    continue
                st = self.hw["quantities"][q["signal"]]["state"]
                up = float(q["value"]) > self.rest["start"][st]
                if any(f["state"] == st and (f["per_s"] > 0) == up and a["signal"] in (f["output"], *f["needs"]) for f in self.hw["flows"]):
                    return How(atoms(r["when"]) if "all" in r["when"] else atoms(r["when"])[:1], _wait(r) * 1.05 + REACT_S, _wait(r))
        for r in self.rules:  # "24 times it turns a little": on for a moment, soon after the round begins
            if r["type"] == "repeats" and r["id"] != but["id"] and a["op"] == "on" and any(t["signal"] == a["signal"] for t in atoms(r["then"])):
                return How(atoms(r["when"]) if "all" in r["when"] else atoms(r["when"])[:1], REACT_S, 0.0, 1.2)  # by then the finger is off the button
        for r in self.rules:
            if r["type"] == "always" and r is not but and any(t["signal"] == a["signal"] and t["op"] == a["op"] for t in atoms(r["then"])):
                return How([], REACT_S)
            if r["type"] == "toggle" and r is not but and r["output"] == a["signal"]:
                return How([{"signal": r["event"], "op": "on"}], REACT_S)
            if r["type"] == "hold" and r is not but and not self.clocked(a, but, "at"):
                st = self.hw["quantities"][r["signal"]]["state"]
                for f in self.hw["flows"]:
                    if f["state"] == st and a["signal"] in (f["output"], *f["needs"]):
                        side = "below" if f["per_s"] > 0 else "above"
                        return How([*atoms(r.get("when")), {"signal": r["signal"], "op": side, "value": r["value"], "far": True}], REACT_S)
        return None

    def clocked(self, a: dict[str, Any], but: dict[str, Any], kind: str) -> dict[str, Any] | None:
        """The "at" or "every" rule that switches an output on."""
        return next((r for r in self.rules if r["type"] == kind and r["id"] != but["id"] and any(t["signal"] == a["signal"] and t["op"] == a["op"] for t in atoms(r["then"]))), None)

    def press(self, name: str, t: float, on_s: float = PRESS_S) -> list[tuple[float, dict[str, Any]]]:
        if self.hw["events"][name].get("state"):
            return [(t, self.make({"signal": name, "op": "on"}))]
        return [(t + d, {"events": {name: bool(v)}}) for d, v in BOUNCE] + [(t + on_s + d, {"events": {name: not v}}) for d, v in BOUNCE]

    def _already(self, a: dict[str, Any], done: list[tuple[float, dict[str, Any]]]) -> bool:
        """Whether a condition is so at rest and nothing done since has touched it."""
        name = a["signal"]
        src = self.hw["quantities"].get(name) or self.hw["events"].get(name) or {}
        if src.get("state"):
            if a.get("far") or any(src["state"] in (w.get("set") or {}) for _, w in done):
                return False
            v = self.rest["start"][src["state"]]
            if self.kind(name) == "event":
                return (v >= src["at"] if src["side"] == "above" else v <= src["at"]) == (a["op"] == "on")
            return a["op"] != "within" and (v > a["value"] if a["op"] == "above" else v < a["value"])
        return self.rest["events"].get(name, False) == (a["op"] == "on") and not any(name in (w.get("events") or {}) for t, w in done if t > 0)

    def cause(self, conds: list[dict[str, Any]], t: float, keep: float | None = None,
              done: list[tuple[float, dict[str, Any]]] | None = None) -> tuple[list[tuple[float, dict[str, Any]]], float]:
        """Make conditions true one after another, what stays so first and a button press last: (script, when the last came true).
        With ``done`` (the script so far), a condition the machine already meets is left as it is."""
        if done is not None and len(conds) > 1:
            conds = [a for a in conds if not self._already(a, done)] or conds
        script: list[tuple[float, dict[str, Any]]] = []
        steady = [a for a in conds if not (self.momentary(a["signal"]) and a["op"] == "on")]
        presses = [a for a in conds if self.momentary(a["signal"]) and a["op"] == "on"]
        for a in steady:
            act = self.make(a)
            if a.get("far"):
                st = self.hw["quantities"][a["signal"]]["state"]
                s = self.hw["states"][st]
                act = {"set": {st: a["value"] + 0.6 * ((s["min"] if a["op"] == "below" else s["max"]) - a["value"])}}
            script.append((t, act))
            t += 0.2
        at = t - 0.2 if steady else t
        for a in presses:
            t = max(t, at + 1.0) if steady else t
            script += self.press(a["signal"], t, keep or PRESS_S)
            at = t
        return script, at

    def base(self, rule: dict[str, Any], name: str, **more: Any) -> dict[str, Any]:
        return {"rule": rule["id"], "name": name, "label": "", "start": dict(self.rest["start"]), "script": [(0.0, {"events": dict(self.rest["events"])})],
                "checks": [], "speed": 1.0, **more}

    def prepare(self, sc: dict[str, Any], rule: dict[str, Any], then: dict[str, Any]) -> float:
        """Get on whatever ``then`` says must go off, so that switching it off is seen; returns when that is done."""
        t, asks = BOOT_S, []
        for a in atoms(then):
            if a["op"] == "off" and self.kind(a["signal"]) == "report" and rule["type"] in ("when", "fault"):  # hold the key that brings it about, and keep holding it
                key = key_of(self.rules, self.sig, a["signal"])
                if key is None or any(w["signal"] == key for w in atoms(rule.get("when"))):
                    continue
                on = {"all": [{"signal": a["signal"], "op": "on"}]}
                wait = max((_wait(r) for r in self.rules if r["type"] == "when" and any(w["signal"] == key for w in atoms(r["when"])) and any(b["signal"] == a["signal"] for b in atoms(r["then"]))), default=0.0)
                sc["script"] += self.press(key, t, 60.0 + wait * 1.05)
                sc["checks"] += [{"do": "becomes", "cond": on, "after": t, "by": t + wait * 1.05 + 1.0, "setup": True}, {"do": "is", "cond": on, "at": t + wait * 1.05 + 1.4, "setup": True}]
                sc["holding"] = key
                t += wait * 1.05 + 1.5
                continue
            if a["op"] != "off" or self.kind(a["signal"]) != "output" or self.only not in (None, a["signal"]):
                continue
            on = {"signal": a["signal"], "op": "on"}
            how = self.provider(on, rule)
            timed = self.clocked(on, rule, "at") if how is None and not sc.get("rtc") else None
            if timed:  # it starts at a time of day, so the run begins just before that
                sc["rtc"] = _before(timed["time"])
                sc["checks"].append({"do": "becomes", "cond": {"all": [on]}, "after": CLOCK_S, "by": CLOCK_S + 10.0, "setup": True})
                t = max(t, CLOCK_S) + 10.0 + min(1.0, float(timed.get("for_s") or 99) / 2)
                sc["checks"].append({"do": "is", "cond": {"all": [on]}, "at": t - 0.05, "setup": True})
                continue
            if how is None and self.clocked(on, rule, "every"):
                continue  # it comes on for a moment now and then; that it no longer does is a run of its own
            if how is None:  # no rule says when it must be on; if the firmware has it on by itself, switching it off can still be seen
                sc["checks"].append({"do": "needs", "cond": {"all": [on]}, "at": t + 0.9, "why": f"nothing the client says tells HS when {a['signal'].replace('_', ' ')} "
                                     "must be on, and this firmware did not have it on by itself, so switching it off could not be shown"})
                t += 1.0
                continue
            clash = [c for c in how.conds if any(c["signal"] == w["signal"] and c["op"] == w["op"] for w in atoms(rule.get("when")))]
            if clash:
                raise Untestable(f"the request says both to start and to stop {a['signal'].replace('_', ' ')} on the same thing")
            asks.append((on, how))
        return self._all_on(sc, rule, asks, t) if asks else t

    def _all_on(self, sc: dict[str, Any], rule: dict[str, Any], asks: list[tuple[dict[str, Any], How]], t: float) -> float:
        """Ask for each output early enough that all of them are on at one moment, a second after the last came on; returns that moment."""
        if any(self._against(x.conds, y.conds) for x, y in itertools.combinations([how for _, how in asks], 2)):
            raise Apart()
        asks = sorted(asks, key=lambda q: -q[1].for_s)  # what stays on for only so long comes last
        need = [how.wait + self.lag.get((rule["id"], on["signal"]), 0.0) for on, how in asks]
        takes = [self.cause(how.conds, 0.0, done=sc["script"])[1] for _, how in asks]
        gaps = [0.0, *(1.0 + d for d in takes[1:])]
        comes = [sum(gaps[:i + 1]) for i in range(len(asks))]
        first = max(t + n + d - c for n, d, c in zip(need, takes, comes))
        ready = first + comes[-1] + min(1.0, asks[-1][1].for_s / 2)
        if len(asks) > 1 and any(ready - first - c > 0.9 * how.for_s for (_, how), c in zip(asks, comes)):
            raise Apart()
        rows = []
        for (on, how), n, d, c in zip(asks, need, takes, comes):
            script, at = self.cause(how.conds, first + c - n - d, done=sc["script"])
            rows.append({"output": on["signal"], "script": script, "asked": at, "wait": how.wait, "by": at + how.by, "at": ready - 0.05})
            sc["script"] += script
        for q in sorted(rows, key=lambda q: q["asked"]):
            sc["checks"].append({"do": "becomes", "cond": {"all": [{"signal": q["output"], "op": "on"}]}, "after": q["asked"], "by": q["by"], "setup": True})
        sc["checks"] += [{"do": "is", "cond": {"all": [{"signal": q["output"], "op": "on"}]}, "at": q["at"], "setup": True} for q in rows]
        sc["asks"] = rows
        return ready

    def _against(self, one: list[dict[str, Any]], two: list[dict[str, Any]]) -> bool:
        """Whether two sets of conditions cannot be so at one time."""
        def of(c: dict[str, Any]) -> Any:
            return (self.hw["events"].get(c["signal"]) or self.hw["quantities"].get(c["signal"]) or {}).get("state")
        return any(c["op"] != d["op"] if c["signal"] == d["signal"] else of(c) is not None and of(c) == of(d) for c in one for d in two)

    def probe(self, sc: dict[str, Any], ask: dict[str, Any]) -> dict[str, Any]:
        """A run that only asks for one output of a set-up and waits for as long as the client gives it, to see how long this design needs."""
        early = [e for e in sc["script"] if e[0] <= 0.0]
        shift = BOOT_S - min([t for t, _ in ask["script"]], default=BOOT_S)
        at, by = ask["asked"] + shift, ask["by"] + shift
        look = {**{k: v for k, v in sc.items() if k not in ("asks", "lapse", "slow", "still", "still_from", "lapse_live", "power_cuts", "holding", "either", "cause")},
                "name": "how long it takes to come on", "script": early + [(t + shift, w) for t, w in ask["script"]],
                "checks": [{"do": "becomes", "cond": {"all": [{"signal": ask["output"], "op": "on"}]}, "after": at, "by": by, "setup": True}],
                "asks": [{**ask, "asked": at, "by": by, "at": by}]}
        return self.finish(look, by + 0.5)

    def finish(self, sc: dict[str, Any], end: float) -> dict[str, Any]:
        sc["seconds"] = round(end + 0.1, 3)
        marks = [t for t, _ in sc["script"]]
        for c in sc["checks"]:
            marks += [c[k] for k in ("after", "by", "at") if isinstance(c.get(k), (int, float))]
        sc["slow"] = sorted((m - 0.5, m + WATCH_S + 1.0) for m in marks if m <= end)
        if sc.get("lapse") is None and sc["seconds"] > MAX_SIM_S * 0.6:
            sc["lapse"] = self.lapse(sc["seconds"], sc["speed"])
        return sc

    def _finish_long(self, sc: dict[str, Any], end: float, rule: dict[str, Any], at: float) -> dict[str, Any]:
        """The same for a run of hours in a world that moves within seconds: the world plays on for as long as HS can afford, then stands still."""
        try:
            return self.finish(sc, end)
        except Untestable:
            if not rule.get("for_s") or any(self.kind(a["signal"]) == "quantity" for k in ("when", "then") for a in atoms(rule.get(k))):
                raise
        fine = min((self.hw["states"][f["state"]]["max"] - self.hw["states"][f["state"]]["min"]) * 0.004 / abs(f["per_s"]) for f in self.hw["flows"])
        live = max(fine / sc["speed"], DT)
        sc.update(still=list(self.hw["states"]), still_from=at + min(float(rule["for_s"]) / 2, live * 1000), lapse_live=live, lapse=self.calm(sc["seconds"], sc["seconds"] * 2 * DT / (MAX_SIM_S * 0.4)))
        return sc

    def lapse(self, seconds: float, speed: float = 1.0, fine: float | None = None) -> float:
        """The jump that fits a long run into the time HS gives it, refused when the world moves too fast for that."""
        want = seconds * 2 * DT / (MAX_SIM_S * 0.5)
        fastest = fine
        if fastest is None:
            moves = [(self.hw["states"][f["state"]]["max"] - self.hw["states"][f["state"]]["min"]) * 0.004 / abs(f["per_s"]) for f in self.hw["flows"]]
            fastest = min(moves, default=want)
        if want > 6 * max(fastest / speed, DT):
            raise Untestable(f"it takes {_span(round(seconds))} to play out while the machine moves within seconds; HS would need hours to run it")
        return self.calm(seconds, want)

    def calm(self, seconds: float, want: float) -> float:
        """A jump shorter than any time the client gives for a cause to last. A jump may land between the firmware noting the time and
        comparing it, and "dry for 4 s" would then come true in a jump of 5."""
        short = min((0.8 * float(r[k]) for r in self.rules for k in ("held_s", "after_s") if r.get(k)), default=want)
        return want if want <= short else max(short, seconds * 2 * DT / (4 * MAX_SIM_S))

    # -- one maker per type of rule

    def runs(self, rule: dict[str, Any]) -> list[dict[str, Any]]:
        make, home = getattr(self, f"_{rule['type']}"), self.rest
        grounds, out = [home], []
        if rule["type"] in ALL_DAY:
            grounds = self.grounds(rule)
        elif by := self._by_the_clock(rule):  # what it stops has to be running first, so begin where that runs
            grounds = self.grounds(by)
            grounds = [home] if home in grounds else grounds[:1]
        try:
            for g in grounds:
                self.rest = g
                told = self.said(g) if rule["type"] in ALL_DAY or g is not home else ""
                out += [{**sc, **({"state": told} if told else {}), **({"either": True} if len(grounds) > 1 else {})} for sc in self._each(rule, make)]
        finally:
            self.rest = home
        return out

    def _each(self, rule: dict[str, Any], make: Any) -> list[dict[str, Any]]:
        """The runs of a rule; where the outputs it stops cannot be on together, the runs with each of them on. What one of them cannot be
        tried with is kept in ``partly``: that is no failure of the design, and no pass either."""
        stops = [a["signal"] for a in atoms(rule.get("then")) if a["op"] == "off" and self.kind(a["signal"]) == "output"]
        if rule["id"] not in self.apart:
            try:
                return make(rule)
            except Apart:
                pass
            except Untestable:
                if len(stops) < 2:
                    raise
        out: list[dict[str, Any]] = []
        why: dict[str, str] = {}
        for name in stops:
            self.only = name
            try:
                for sc in make(rule):
                    alike = {k: v for k, v in sc.items() if k != "label"}
                    if not any(alike == {k: v for k, v in q.items() if k != "label"} for q in out):
                        with_ = f"with {name.replace('_', ' ')} on"
                        out.append({**sc, "label": ", ".join(filter(None, [sc["label"], with_ if sc.get("asks") else ""]))})
            except Untestable as exc:
                why[name] = str(exc)
            finally:
                self.only = None
        if len(why) == len(stops):
            raise Untestable(next(iter(why.values())))
        if why:
            self.partly[rule["id"]] = "; ".join(f"with {n.replace('_', ' ')} on: {w}" for n, w in why.items())
        return out

    def _by_the_clock(self, rule: dict[str, Any]) -> dict[str, Any] | None:
        """The "every" or "at" rule whose output this one switches off."""
        stops = [a for a in atoms(rule.get("then")) if a["op"] == "off"] + [_neg(a) for a in atoms(rule.get("cond")) if a["op"] == "on"]
        return next((by for a in stops if self.kind(a["signal"]) == "output" and self.provider({**a, "op": "on"}, rule) is None
                     for k in ("every", "at") if (by := self.clocked({**a, "op": "on"}, rule, k))), None)

    def _after(self, sc: dict[str, Any], rule: dict[str, Any], then: dict[str, Any], at: float, case: list[dict[str, Any]] | None = None) -> float:
        """The checks on ``then`` from the moment its cause came true; returns when the last one ends."""
        wait = float(rule.get("after_s") or 0.0) + float(rule.get("held_s") or 0.0)
        win = self.window(rule, then, sc["start"])
        if wait > 2:
            sc["checks"].append({"do": "not", "cond": then, "from": at + 0.3, "to": at + wait * 0.95 - 0.5, "why": f"before the {_span(wait)} asked for"})
        lasts, few = self._goes_on(rule, then)
        sc["checks"].append({"do": "becomes", "cond": lasts if few and atoms(lasts) else then, "after": at, "by": at + wait * 1.05 + win})
        end = at + wait * 1.05 + win
        if rule.get("for_s"):
            sc["checks"].append({"do": "lasts", "cond": then, "s": float(rule["for_s"])})
            return end + float(rule["for_s"]) * 1.15 + STEADY_S + 1.0
        steady = 0.15 if all(self.kind(a["signal"]) == "report" for a in atoms(then)) and not sc.get("holding") else WATCH_S
        # what comes again and again has to stay away for longer than from one time to the next
        gaps = [_round(r) / float(r["n"]) for r in self.rules if r["type"] == "repeats" for a in atoms(then) if a["op"] == "off" and a["signal"] in {t["signal"] for t in atoms(r["then"])}]
        steady = max([steady, *(1.5 * g for g in gaps)])
        until = self._until_stopped(rule, sc)
        if rule.get("times"):
            sc["checks"] += [{"do": "times", "cond": {"all": [a]}, "from": at, "to": end + steady, "n": rule["times"]} for a in few if a in counted(rule, self.sig)]
        if few:
            then = lasts
            sc["checks"] += [{"do": "becomes", "cond": {"all": [a]}, "after": at, "by": end, "keep": True} for a in few]
        if not atoms(then):
            return end + steady
        if until and until[0] > steady:  # "water below 30, stop at 60": it has to go on until then, not only start
            steady = until[0]
            sc["checks"].append({"do": "stays", "cond": then, "for": steady, "why": "it is to go on until " + until[1]})
        else:
            # what the machine does may itself end the cause (an open vent cools the air): it need go on only until then
            ends = [a for a in case or [] if self.kind(a["signal"]) == "quantity"] if not rule.get("until") else []
            sc["checks"].append({"do": "stays", "cond": then, "for": steady, **({"while": {"all": ends}} if ends else {})})
        return end + steady

    def _goes_on(self, rule: dict[str, Any], then: dict[str, Any]) -> tuple[dict[str, Any], list[dict[str, Any]]]:
        """What must stay so, and what is asked for only so many times, or briefly ("stop, and beep three times")."""
        few = [a for a in atoms(then) if a["op"] == "on" and self.kind(a["signal"]) == "output"] if rule.get("brief") else counted(rule, self.sig)
        few += [a for a in atoms(then) if "serial" in self.hw["reports"].get(a["signal"], {}) and a["op"] == "on"]  # a line is printed once
        if len(few) == len(atoms(then)) and not (rule.get("brief") or rule.get("times")):
            few = []
        return ({"all": [a for a in atoms(then) if a not in few]}, few) if few else (then, [])

    def _until_stopped(self, rule: dict[str, Any], sc: dict[str, Any]) -> tuple[float, str] | None:
        """Where another rule stops what this one starts at a figure the machine itself moves towards: how long that takes."""
        if rule.get("only") or rule["type"] != "when":
            return None
        put = {k: v for _, w in sc["script"] for k, v in (w.get("set") or {}).items()}
        at = {**sc["start"], **put}
        for a in atoms(rule["then"]):
            if a["op"] != "on" or self.kind(a["signal"]) != "output":
                continue
            for r in self.rules:
                w = atoms(r.get("when"))
                if r["type"] != "when" or len(w) != 1 or w[0]["op"] == "within" or not any(t["signal"] == a["signal"] and t["op"] == "off" for t in atoms(r["then"])):
                    continue
                if self.kind(w[0]["signal"]) == "quantity":
                    st, figure, up = self.hw["quantities"][w[0]["signal"]]["state"], float(w[0]["value"]), w[0]["op"] == "above"
                elif e := self.hw["events"][w[0]["signal"]].get("state") and self.hw["events"][w[0]["signal"]]:  # an end switch
                    st, figure, up = e["state"], e["at"], (e["side"] == "above") == (w[0]["op"] == "on")
                else:
                    continue
                toward = [f for f in self.hw["flows"] if f["state"] == st and f["output"] == a["signal"] and (f["per_s"] > 0) == up]
                # "stops at 2 litres" is where it is going; "if the tank is under 500 mL, stop" is a guard it need never come to
                if st not in put and _GUARD_SAID.search(str(r.get("quote") or "")):
                    continue
                if not toward or (at[st] >= figure) == up or not (took := self.travel(st, at[st], figure)):
                    continue
                try:
                    self.lapse(took, sc["speed"])
                except Untestable:
                    continue  # too long to watch it all the way
                return round(0.9 * took - 1.0, 2), _say_atom(w[0], self.sig)
        return None

    def _when(self, rule: dict[str, Any]) -> list[dict[str, Any]]:
        out = []
        kept = [a for a in atoms(rule["then"]) if a["op"] == "within"] if "all" in rule["then"] and not rule.get("until") else []
        for a in kept:  # "start: seal at 175 C" is a figure to reach and to hold, not one to pass through
            out += self._hold({**rule, **a})
        if kept and len(kept) == len(atoms(rule["then"])):
            return out
        rule = {**rule, "then": {**rule["then"], "all": [a for a in atoms(rule["then"]) if a not in kept]}} if kept else rule
        whole, then = rule["when"], rule["then"]
        reports = all(self.kind(a["signal"]) == "report" for a in atoms(then))
        for case in [atoms(whole)] if "all" in whole else [[a] for a in atoms(whole)]:
            sc = self.base(rule, "does it", label=_say({"all": case}, self.sig) if "any" in whole else "")
            t = self.prepare(sc, rule, then)
            from_start = all(self._already(a, sc["script"]) for a in case)
            for a in [a for a in atoms(then) if a["op"] != "off" and not from_start]:
                every = self.clocked(a, rule, "every")
                if every:  # it may well begin with a round at power-on, so ask for one in the middle of the wait
                    t = max(t, 0.5 * float(every["every_s"]))
                sc["checks"].append({"do": "not_yet", "cond": {"all": [a]}, "from": t - 1.0 if every else BOOT_S - 0.5, "to": t - 0.05, "firm": bool(every)})
            pressed = [a for a in case if self.momentary(a["signal"]) and a["op"] == "on"]
            if from_start:
                # it is so from the start ("when I open the lid, wake up"): end it first, and see that the opposite came
                sc["script"] += [(t, self.make(a, False)) for a in case]
                first = REACT_S
                for a in [a for a in atoms(then) if a["op"] in ("on", "off")]:
                    if (how := self.provider(_neg(a), rule)) is not None:
                        first = max(first, how.by)
                        sc["checks"].append({"do": "becomes", "cond": {"all": [_neg(a)]}, "after": t, "by": t + max(REACT_S, how.by), "setup": True})
                t += first + 0.5
            script, at = self.cause(case, t, 0.4 if reports and pressed else (float(rule["held_s"]) + 2.0) if rule.get("held_s") else None, sc["script"])
            sc["script"] += script
            sc["cause"] = at
            end = self._after(sc, rule, then, at, case)
            if reports and sc.get("holding"):
                sc["checks"].append({"do": "quiet", "from": at, "to": end})
            elif reports:
                sc["checks"].append({"do": "alone", "cond": then, "from": t - 0.5, "to": end + 1.0, "once": bool(pressed)})
            if rule.get("until"):
                back = [(end, self._between(a, atoms(rule["until"])) or self.undo(a)) for a in case if not self.momentary(a["signal"])]
                lasts = self._goes_on(rule, then)[0]
                tries = self._starts_again(rule, then)
                # "until it is cool" outlasts its cause, but not a reason another rule gives to stop: what would be one stays as it is
                back = [b for b in back if not self._told_to_stop(rule, lasts, sc, b, 3.0 + len(tries))]
                sc["script"] += back
                for i, name in enumerate(tries):  # asking for a start does not end it either
                    sc["script"] += self.press(name, end + 1.0 + i)
                rest = 3.0 + len(tries)
                if atoms(lasts):
                    sc["checks"].append({"do": "stays", "cond": lasts, "from": end, "for": rest, "why": "it must stay so until " + _say(rule["until"], self.sig)})
                script, at = self.cause(atoms(rule["until"]), end + rest + 0.2)
                sc["script"] += script
                end, more = at + REACT_S, ""
                if again := starts_after(rule, self.spec):  # a reset may put it on again, or only make it ready to be started: the client's words leave both open
                    for i, name in enumerate(again):
                        sc["script"] += self.press(name, end + i)
                    hows = [how for a in atoms(then) if a["op"] == "off" and (how := self.provider(_neg(a), rule))]
                    end += len(again) - 1 + max((how.by for how in hows), default=REACT_S)
                    more = f", by itself or once {' and '.join(n.replace('_', ' ') for n in again)} is pressed after that"
                sc["checks"].append({"do": "becomes", "cond": {"any": [_neg(a) for a in atoms(lasts) or atoms(then) if a["op"] != "within"]}, "after": at, "by": end,
                                     "why": "it must end on " + _say(rule["until"], self.sig) + more})
            elif (rule.get("only") or reports) and not rule.get("for_s") and not sc.get("holding"):
                last = case[-1]
                if self.momentary(last["signal"]) and last["op"] == "on":  # a press ends by itself; a key let go stays so until it is pressed again, below
                    off = at + 0.4 if reports else None
                else:
                    off = max(end, at + 0.5)
                    sc["script"].append((off, self.undo(last)))
                if off is not None:
                    gone = {"any": [_neg(a) for a in atoms(then) if a["op"] != "within"]}
                    sc["checks"].append({"do": "becomes", "cond": gone, "after": off, "by": off + self.window({**rule, "after_s": None}, then, sc["start"]),
                                         "why": "it must end when " + _say({"all": [last]}, self.sig) + " ends", "unless_demanded": then})
                    end = max(end, off + REACT_S if not reports else off + 0.6)
            out.append(self._finish_long(sc, end + 0.3, rule, at))
            out += self._stays_off(rule, then, case)
        starts = [a for a in atoms(then) if a["op"] != "off" or self.kind(a["signal"]) == "quantity"]
        if "all" in whole and len(atoms(whole)) > 1 and starts:
            # each condition missing in turn: the others alone must not do it. Without the button press always; without
            # another condition only where the client made it one ("only with the guard closed")
            for a in [a for a in atoms(whole) if rule.get("only") or self.momentary(a["signal"])]:
                rest = [b for b in atoms(whole) if b is not a]
                sc = self.base(rule, "one condition missing", label="without: " + _say_atom(a, self.sig))
                if not self.momentary(a["signal"]):
                    sc["script"].append((0.0, self.make(a, False)))
                script, at = self.cause(rest, BOOT_S, done=sc["script"])
                sc["script"] += script
                sc["checks"].append({"do": "not", "cond": then, "from": at, "to": at + 4.0 + _wait(rule), "unless_demanded": then,
                                     "why": "although not everything the request asks for was so"})
                out.append(self.finish(sc, at + 4.2 + _wait(rule)))
        steady = [a for a in atoms(whole) if not self.momentary(a["signal"])]
        if rule.get("held_s") and steady:  # so for a while, but not for as long as the client said: nothing may come of it
            sc = self.base(rule, "not for long enough")
            t = self.prepare(sc, rule, then)
            script, at = self.cause(atoms(whole) if "all" in whole else steady[:1], t, float(rule["held_s"]) * 0.6, sc["script"])
            sc["script"] += script
            off = at + 0.6 * float(rule["held_s"])
            sc["script"] += [(off, self.undo(a)) for a in steady]
            for a in atoms(then):
                sc["checks"].append({"do": "not", "cond": {"all": [a]}, "from": at + 0.1, "to": off + 0.8 * float(rule["held_s"]), "why": f"although it had not been so for {_span(rule['held_s'])}"})
            out.append(self.finish(sc, off + 0.8 * float(rule["held_s"]) + 0.2))
        stops = [a for a in atoms(then) if a["op"] == "off" and self.kind(a["signal"]) == "output"]
        # a pause ends when its reason does, and what runs by the clock goes on by the clock; anything else that was stopped waits for a person
        resumes = any(self.clocked({**a, "op": "on"}, rule, k) for a in stops for k in ("every", "at")) or bool(_PAUSE_SAID.search(str(rule.get("quote") or ""))) or bool(rule.get("until")) and not any(self.momentary(a["signal"]) for a in atoms(rule["until"]))
        # how long the machine has from the moment the reason to stop is there: a start asked for sooner may still be followed
        told = float(rule.get("after_s") or 0) + float(rule.get("held_s") or 0) * 1.05 + (self.window(rule, {"all": stops}, self.rest["start"]) if stops else 0.0)
        if stops and len(steady) == len(atoms(whole)) and not rule.get("for_s"):
            for a in [a for a in stops if self.only in (None, a["signal"])]:  # and with the reason to stop already there, asking for a start must not start it
                how = self.provider({"signal": a["signal"], "op": "on"}, rule)
                if how is not None:  # "start, with the guard closed" is tried here as the start alone, the guard being open
                    how = how._replace(conds=[c for c in how.conds if c["signal"] not in {w["signal"] for w in steady}])
                if how is None or not how.conds or self._same_state(how.conds, steady):
                    continue
                sc = self.base(rule, "asked to start while it must not")
                script, at = self.cause(steady if "all" in whole else steady[:1], BOOT_S)
                more, go = self.cause(how.conds, at + max(1.0, told if rule.get("held_s") or rule.get("after_s") else 1.0))
                sc["script"] += script + more
                on = {"all": [{"signal": a["signal"], "op": "on"}]}
                end = go + how.wait * 1.05 + 4.0
                sc["checks"].append({"do": "not", "cond": on, "from": go, "to": end, "firm": True, "why": "while " + _say(whole, self.sig)})
                if any(self.momentary(c["signal"]) for c in how.conds) and not resumes:  # the press is over; ending the reason to stop is not a start
                    sc["script"] += [(end, self.undo(c)) for c in steady]
                    sc["checks"].append({"do": "not", "cond": on, "from": end, "to": end + 3.0, "firm": True, "why": "by itself, once this had ended: " + _say(whole, self.sig)})
                    end += 3.0
                    two = self.base(rule, "stopped, then the reason to stop goes away")
                    t = self.prepare(two, rule, {"all": [a]})
                    script, at = self.cause(steady if "all" in whole else steady[:1], t)
                    gone = at + max(REACT_S, told)
                    two["script"] += script + [(gone, self.undo(c)) for c in steady]
                    two["checks"].append({"do": "not", "cond": on, "from": gone, "to": gone + 3.0, "firm": True, "why": "by itself, once this had ended: " + _say(whole, self.sig)})
                    out.append(self.finish(two, gone + 3.2))
                out.append(self.finish(sc, end + 0.2))
        return out

    def _told_to_stop(self, rule: dict[str, Any], then: dict[str, Any], sc: dict[str, Any], act: tuple[float, dict[str, Any]], within: float) -> bool:
        """Whether another rule has an output of ``then`` off because of ``act``, and before ``within`` seconds have gone by: "if the louver
        is not open, fan off" where "louver open: fan on until it is cool" has just had the louver shut. Its own run tries that it stops."""
        runs_on = {a["signal"] for a in atoms(then) if a["op"] == "on" and self.kind(a["signal"]) == "output"}

        def stopped(script: list[tuple[float, dict[str, Any]]]) -> set[str]:
            x, said = dict(sc["start"]), {n: way == "in" for n, way in self.hw["cables"].items()}
            for _, w in sorted(script, key=lambda e: e[0]):
                x.update(w.get("set") or {})
                said.update(w.get("events") or {})
            for n, e in self.hw["events"].items():
                if e.get("state"):
                    said[n] = x[e["state"]] >= e["at"] if e["side"] == "above" else x[e["state"]] <= e["at"]
            q = {n: x[row["state"]] for n, row in self.hw["quantities"].items()}
            out = set()
            for r in self.rules:
                if r["id"] == rule["id"] or float(r.get("after_s") or 0) + float(r.get("held_s") or 0) >= within:
                    continue
                off = [a["signal"] for a in atoms(r.get("then")) if a["op"] == "off"] if r["type"] == "when" else \
                    [a["signal"] for a in atoms(r["cond"]) if a["op"] == "on"] if r["type"] == "never" and "all" in r["cond"] else []
                if runs_on & set(off) and self._so(r["when"] if r["type"] == "when" else r["cond"], said, q):
                    out.add(r["id"])
            return out
        return bool(stopped([*sc["script"], act]) - stopped(sc["script"]))

    def _starts_again(self, rule: dict[str, Any], then: dict[str, Any]) -> list[str]:
        """The buttons that switch on what this rule switches off, other than the one that ends the rule."""
        out: list[str] = []
        for a in atoms(then):
            how = self.provider({"signal": a["signal"], "op": "on"}, rule) if a["op"] == "off" and self.kind(a["signal"]) == "output" else None
            out += [c["signal"] for c in (how.conds if how else []) if self.momentary(c["signal"]) and c["op"] == "on"]
        ends = {a["signal"] for a in atoms(rule["until"])}
        return [n for n in dict.fromkeys(out) if n not in ends]

    def _stays_off(self, rule: dict[str, Any], then: dict[str, Any], case: list[dict[str, Any]]) -> list[dict[str, Any]]:
        """What comes on by the clock ("a step every 45 s", "at 08:00") must not while there is a reason to have it off."""
        out = []
        if rule.get("for_s") or any(self.momentary(a["signal"]) for a in case):
            return out
        for a in atoms(then):
            if a["op"] != "off" or self.kind(a["signal"]) != "output" or self.provider({**a, "op": "on"}, rule) is not None:
                continue
            on = {"signal": a["signal"], "op": "on"}
            every, at_ = self.clocked(on, rule, "every"), self.clocked(on, rule, "at")
            if every is None and at_ is None:
                continue
            sc = self.base(rule, "when its time comes round", label=_say({"all": case}, self.sig) if "any" in rule["when"] else "")
            gap = float(every["every_s"]) if every else 0.0
            if every:  # it comes round once, and then there is a reason for it not to
                sc["checks"].append({"do": "becomes", "cond": {"all": [on]}, "after": 0.2, "by": 1.2 * gap + 2.0, "setup": True})
            script, at = self.cause(case, max(BOOT_S, 1.5 * gap))
            sc["script"] += script
            ready = at + float(rule.get("after_s") or 0) + float(rule.get("held_s") or 0) * 1.05 + self.window(rule, {"all": [a]}, sc["start"])
            why = "while " + _say({"all": case}, self.sig)
            if at_ is not None and ready < CLOCK_S - 0.5:
                sc["rtc"] = _before(at_["time"])
                sc["checks"].append({"do": "not", "cond": {"all": [on]}, "from": ready, "to": CLOCK_S + 12.0, "firm": True, "why": why})
                out.append(self.finish(sc, CLOCK_S + 12.2))
            elif every is not None:
                end = ready + 2.2 * gap
                sc["checks"].append({"do": "not", "cond": {"all": [on]}, "from": ready, "to": end, "firm": True, "why": why})
                sc["lapse"] = self.calm(end, end * 2 * DT / (MAX_SIM_S * 0.4)) if end > MAX_SIM_S * 0.5 else 0.0
                sc["still"] = list(self.hw["states"])
                out.append(self.finish(sc, end + 0.2))
        return out

    def _same_state(self, one: list[dict[str, Any]], two: list[dict[str, Any]]) -> bool:
        def states(cs: list[dict[str, Any]]) -> set[str]:
            return {s for c in cs for s in [(self.hw["events"].get(c["signal"]) or self.hw["quantities"].get(c["signal"]) or {}).get("state")] if s}
        return bool(states(one) & states(two))

    def _repeats(self, rule: dict[str, Any]) -> list[dict[str, Any]]:
        """A round of the same thing: played out in full, and a little longer, to see that it comes that many times and then stops."""
        long = _round(rule)
        if long > ROUND_S:
            raise Untestable(f"a round of {_span(long)} is longer than HS plays out in full ({_span(ROUND_S)})")
        sc = self.base(rule, "the whole round")
        script, at = self.cause(atoms(rule["when"]) if "all" in rule["when"] else atoms(rule["when"])[:1], BOOT_S)
        sc["script"] += script
        end = at + long * 1.05
        after = max(WATCH_S, 1.5 * long / float(rule["n"]))
        sc["checks"] += [{"do": "becomes", "cond": rule["then"], "after": at, "by": end},
                         {"do": "times", "cond": rule["then"], "from": at, "to": end, "n": int(rule["n"])},
                         {"do": "not", "cond": rule["then"], "from": end, "to": end + after, "firm": True, "why": f"after the {rule['n']:g} were done"}]
        if rule.get("finally"):
            sc["checks"].append({"do": "finally", "cond": rule["finally"], "of": rule["then"], "n": int(rule["n"]), "from": at, "to": end})
        sc["lapse"] = 0.0
        return [self.finish(sc, end + after)]

    def _never(self, rule: dict[str, Any]) -> list[dict[str, Any]]:
        """Watched in every run; and where it forbids an output under some condition, that condition is caused on purpose."""
        cs = atoms(rule["cond"])
        outs = [a for a in cs if self.kind(a["signal"]) == "output"]
        rest = [a for a in cs if self.kind(a["signal"]) in ("event", "quantity")]
        says = [a for a in cs if self.kind(a["signal"]) == "report"]
        if "all" in rule["cond"] and len(says) == 1 and rest and not outs and says[0]["op"] != "off":
            how = self.provider(says[0], rule)
            if how is None or self._same_state(how.conds, rest):
                raise Untestable(f"nothing HS can run ever brings about {_say_atom(says[0], self.sig)}")
            sc = self.base(rule, "tried while it must not")
            script, at = self.cause(rest, BOOT_S)
            more, go = self.cause([c for c in how.conds if c["signal"] not in {w["signal"] for w in rest}], at + 1.0)
            sc["script"] += script + more
            end = go + how.wait * 1.05 + 1.5
            sc["checks"].append({"do": "not", "cond": {"all": says}, "from": go, "to": end, "firm": True, "why": "while " + _say({"all": rest}, self.sig)})
            return [self.finish(sc, end + 0.2)]
        if "all" in rule["cond"] and len(outs) == 1 and rest and outs[0]["op"] == "on":
            return self._when({**rule, "type": "when", "when": {"all": rest}, "then": {"all": [_neg(outs[0])]}, "within_s": rule.get("within_s") or 1.0})
        return self._to_the_limit(rule, cs[0]) if len(cs) == 1 and cs[0] in rest and self.kind(cs[0]["signal"]) == "quantity" and cs[0]["op"] != "within" else []

    def _to_the_limit(self, rule: dict[str, Any], a: dict[str, Any]) -> list[dict[str, Any]]:
        """"Never above 4 bar": set going whatever drives it there, and let it run for longer than it takes to get there."""
        if any(r["type"] == "hold" and r["signal"] == a["signal"] for r in self.rules):
            return []  # holding it is run for long enough already
        st = self.hw["quantities"][a["signal"]]["state"]
        sc = self.base(rule, "left running for longer than it takes to get there")
        took = self.travel(st, sc["start"][st], float(a["value"]))
        if not took:
            return []
        starts: list[dict[str, Any]] = []
        wait = 0.0
        for f in self.hw["flows"]:
            if f["state"] == st and (f["per_s"] > 0) == (a["op"] == "above"):
                how = next((how for n in (f["output"], *f["needs"]) if (how := self.provider({"signal": n, "op": "on"}, rule))), How([], 0.0))
                starts, wait = starts + how.conds, max(wait, how.wait)
        if not starts:  # the output is the designer's own (a heater behind "start"): begin everything that has a button to begin it
            starts = [c for r in self.rules if r["type"] == "when" and any(t["op"] == "on" for t in atoms(r["then"])) for c in atoms(r["when"])
                      if self.momentary(c["signal"]) and c["op"] == "on"]
        starts = [c for i, c in enumerate(starts) if c not in starts[:i] and not self._same_state([c], [a])]
        at = BOOT_S
        if starts:
            script, at = self.cause(starts, BOOT_S, done=sc["script"])
            sc["script"] += script
        try:
            return [self.finish(sc, at + wait * 1.05 + 1.5 * took + 10.0)]
        except Untestable:
            return []

    def _hold(self, rule: dict[str, Any]) -> list[dict[str, Any]]:
        name, want = rule["signal"], float(rule["value"])
        st = self.hw["quantities"][name]["state"]
        s = self.hw["states"][st]
        start = s["start"]
        cond_a = {"signal": name, "op": "within", "value": want}
        tol = float(rule["tol"]) if rule.get("tol") is not None else max(0.05 * abs(want - s["rest"]), 0.01 * (s["max"] - s["min"]))
        cond = {"all": [{**cond_a, "tol": tol}]}
        if abs(start - want) <= tol and s["leak"] == 0 and s["drain"] == 0:
            raise Untestable(f"the machine starts at {start:g} and nothing moves it away, so holding {want:g} shows nothing")
        took = self.travel(st, start, want) if start != want else 0.0
        if took is None:
            raise Untestable(f"with the flows declared, {name.replace('_', ' ')} can never get from {start:g} to {want:g}")
        pushes = [abs(f["per_s"]) for f in self.hw["flows"] if f["state"] == st]
        fine = tol / 4 / max(pushes) if pushes else 1.0
        out = []
        starter = None if rule.get("when") else self._started_by(rule, st, want > start)
        for label, k, drive in SPEEDS:
            took = self.travel(st, start, want, drive) if start != want else 0.0
            if took is None or drive < 1 and self.travel(st, start, want + math.copysign(tol, want - start), drive * 0.95) is None:
                label, drive, took = label.split(",")[0], 1.0, self.travel(st, start, want) or 0.0  # declared with no such margin
            sc = self.base(rule, "reaches it and holds", label=label, speed=k, drive=drive)
            sc["start"][st] = start
            at = 0.5
            if starter and starter["type"] == "at":
                sc["rtc"], at = _before(starter["time"]), CLOCK_S + 10.0
            elif starter:
                script, at = self.cause([{"signal": starter["event"], "op": "on"}] if starter["type"] == "toggle" else atoms(starter["when"]), BOOT_S, done=sc["script"])
                sc["script"] += script
                at += _wait(starter)
            if rule.get("when"):
                script, at = self.cause(atoms(rule["when"]) if "all" in rule["when"] else atoms(rule["when"])[:1], BOOT_S)
                sc["script"] += script
                at += _wait(rule)
            by = at + (float(rule["within_s"]) if rule.get("within_s") is not None else 2.0 * took / k + 10.0)
            settle = max(5.0, 0.5 * took / k)
            tail = max(20.0, 1.0 * took / k)
            if rule.get("for_s"):
                tail = min(max(tail, float(rule["for_s"])), 40 * max(took / k, 30.0))
            if starter and starter.get("for_s"):  # it runs for only so long, and is held for no longer than that
                tail = min(tail, float(starter["for_s"]) * 0.9 - (by + settle - at))
                if tail <= 0:
                    raise Untestable(f"it runs for {_span(starter['for_s'])}, which is too short to reach {want:g} and hold it")
            sc["checks"] += [{"do": "becomes", "cond": cond, "after": at, "by": by}, {"do": "stays", "cond": cond, "from": by + settle, "for": tail}]
            end = by + settle + tail
            if end > MAX_SIM_S * 0.5:
                sc["lapse"] = min(self.lapse(end, k, fine), 5.0)
            out.append(self.finish(sc, end))
        return out

    def _started_by(self, rule: dict[str, Any], state: str, up: bool) -> dict[str, Any] | None:
        """The rule that starts what holds a figure ("start runs it", "at 08:00"), where the client gave the figure and the start apart."""
        drives = {n for f in self.hw["flows"] if f["state"] == state and (f["per_s"] > 0) == up for n in (f["output"], *f["needs"])}
        found = [r for r in self.rules if (r["type"] in ("when", "at") and any(a["signal"] in drives and a["op"] == "on" for a in atoms(r["then"]))
                                           and not any(self.kind(a["signal"]) == "quantity" for a in atoms(r.get("when"))) and "any" not in (r.get("when") or {}))
                 or (r["type"] == "toggle" and r["output"] in drives)]
        return min(found, key=lambda r: ("when", "toggle", "at").index(r["type"]), default=None)

    def _toggle(self, rule: dict[str, Any]) -> list[dict[str, Any]]:
        sc = self.base(rule, "press, press again, and again")
        on = {"all": [{"signal": rule["output"], "op": "on"}]}
        off = {"all": [{"signal": rule["output"], "op": "off"}]}
        t = BOOT_S
        sc["checks"].append({"do": "not", "cond": on, "from": BOOT_S - 0.5, "to": t - 0.05, "why": "before the first press", "unless_demanded": on})
        for want in (on, off, on):
            sc["script"] += self.press(rule["event"], t)
            sc["checks"] += [{"do": "becomes", "cond": want, "after": t, "by": t + REACT_S}, {"do": "stays", "cond": want, "for": 1.5}]
            t += REACT_S + 2.0
        return [self.finish(sc, t)]

    def _count(self, rule: dict[str, Any]) -> list[dict[str, Any]]:
        sc = self.base(rule, f"{rule['n']:g} in a row")
        t = self.prepare(sc, rule, rule["then"])
        n = int(rule["n"])
        first = t
        for i in range(n):
            at = t + 0.8 * i
            sc["script"] += self.press(rule["event"], at) + ([(at + 0.4, self.make({"signal": rule["event"], "op": "off"}))] if self.hw["events"][rule["event"]].get("state") else [])
        sc["checks"].append({"do": "not", "cond": rule["then"], "from": first, "to": at - 0.05, "why": f"before number {n}"})
        return [self.finish(sc, self._after(sc, rule, rule["then"], at) + 0.3)]

    def _every(self, rule: dict[str, Any]) -> list[dict[str, Any]]:
        e, then = float(rule["every_s"]), rule["then"]
        if any(self.kind(a["signal"]) != "output" for a in atoms(then)):
            raise Untestable("HS times an output that comes on at intervals; this one asks for something else")
        sc = self.base(rule, "comes round on time")
        sc["checks"].append({"do": "period", "cond": then, "every": e, "for": rule.get("for_s")})
        sc["lapse"] = self.calm(3.3 * e, e * 0.004) if e > 20 else 0.0
        sc["lapse_on"] = float(rule["for_s"]) * 0.02 if (rule.get("for_s") or 0) > 20 else 0.0
        sc["watch"] = [a["signal"] for a in atoms(then)]
        # the jumps are far longer than a heater's or a pump's moment, so whatever else the machine regulates stands still
        sc["still"] = [n for n in self.hw["states"] if not any(f["state"] == n and f["output"] in sc["watch"] for f in self.hw["flows"])]
        sc["seconds"], sc["slow"] = round(3.3 * e + float(rule.get("for_s") or 0), 2), [(0.0, 1.0)]
        return [sc]

    def _at(self, rule: dict[str, Any]) -> list[dict[str, Any]]:
        h, m = map(int, rule["time"].split(":"))
        out = []
        for name, shift in (("at that time", 0), ("at another time of day", 5 * 60)):
            mins = (h * 60 + m + shift) % 1440
            sc = self.base(rule, name, rtc=_before(f"{mins // 60}:{mins % 60}"))
            t = self.prepare(sc, rule, rule["then"]) if any(a["op"] == "off" for a in atoms(rule["then"])) else BOOT_S
            if t > CLOCK_S - 1.0:
                raise Untestable(f"what it stops takes {_span(round(t - BOOT_S))} to be on, and HS begins only 20 s before {rule['time']}")
            if shift:
                sc["checks"].append({"do": "not", "cond": rule["then"], "from": t, "to": 35.0, "unless_demanded": rule["then"], "why": "although it is not the time asked for"})
                out.append(self.finish(sc, 35.2))
                continue
            sc["checks"].append({"do": "not", "cond": rule["then"], "from": t, "to": 18.5, "unless_demanded": rule["then"], "why": "before the time asked for"})
            out.append(self.finish(sc, self._after(sc, {**rule, "within_s": rule.get("within_s") or 10.0}, rule["then"], CLOCK_S)))
        return out

    def _fault(self, rule: dict[str, Any]) -> list[dict[str, Any]]:
        f, then, out = rule["fault"], rule["then"], []
        ways = ["low", "high"] if f["kind"] == "sensor_lost" and any(i["signal"] == f["signal"] and "points" in i for i in self.hw["inputs"]) else [None]
        if f["kind"] == "sensor_lost" and self.kind(f["signal"]) == "quantity" and not any(i["signal"] == f["signal"] for i in self.hw["inputs"]):
            raise Untestable(f"the design has no sensor on {f['signal'].replace('_', ' ')} to cut off")
        for way in ways:
            sc = self.base(rule, "when it fails", label=f"reads {way}est" if way else "", lost_reads=way or "low")
            t = self.prepare(sc, rule, then)
            if f["kind"] == "output_dead" and not any(a["signal"] == f["signal"] for a in atoms(then)):
                how = self.provider({"signal": f["signal"], "op": "on"}, rule)
                if how is None:
                    raise Untestable(f"nothing HS can run ever switches {f['signal'].replace('_', ' ')} on, so its failing cannot be shown")
                script, at = self.cause(how.conds, t)
                sc["script"] += [(BOOT_S, {"kill": f["signal"]}), *script]
                t = at + how.wait
            elif f["kind"] == "output_dead":
                sc["script"].append((t, {"kill": f["signal"]}))
            alarms = [a for a in atoms(then) if a["op"] != "off"]
            if alarms:
                sc["checks"].append({"do": "not", "cond": {"any": alarms}, "from": BOOT_S - 0.5, "to": t - 0.05, "why": "before anything had failed", "unless_demanded": {"any": alarms}})
            if f["kind"] == "sensor_lost":
                sc["script"].append((t, {"lose": f["signal"]}))
            elif f["kind"] == "power_cut":
                sc["power_cuts"] = [t]
                t += 1.5
            end = self._after(sc, rule, then, t)
            if sc.get("holding"):
                sc["checks"].append({"do": "quiet", "from": t, "to": end})
            out.append(self.finish(sc, end + 0.3))
        return out

    def _always(self, rule: dict[str, Any]) -> list[dict[str, Any]]:
        sc = self.base(rule, "from power-on")
        return [self.finish(sc, self._after(sc, rule, rule["then"], 0.2))]

    def _keyboard(self, rule: dict[str, Any]) -> list[dict[str, Any]]:
        """Every key by itself, and then as many as the client asks held at once, in several sets."""
        keys, out = self.hw["events"][rule["event"]]["keys"], []
        hold, rest = 0.15, 0.15
        for n in range(0, len(keys), 32):
            sc = self.base(rule, "each key by itself", label=f"keys {n + 1} to {min(len(keys), n + 32)}")
            turns, t = [], BOOT_S
            for i in keys[n:n + 32]:
                sc["script"] += [(t + d, {"keys": {i: bool(v)}}) for d, v in BOUNCE] + [(t + hold + d, {"keys": {i: not v}}) for d, v in BOUNCE]
                turns.append([i, t, t + hold])
                t += hold + rest
            sc["checks"].append({"do": "turns", "turns": turns})
            out.append(self.finish(sc, t + 0.2))
        letters = [i for i in keys if re.fullmatch(r"(?:key|button) \d+", self.hw["contacts"][i]["hid"] or "") and not 224 <= int(self.hw["contacts"][i]["hid"].split()[1]) <= 231]
        many = int(rule.get("n") or min(FINGERS, len(letters)))
        if len({self.hw["contacts"][i]["hid"] for i in letters}) < max(many, 2):
            raise Untestable(f"the design has {len(letters)} keys that send a letter, too few to hold {max(many, 2)} at once")
        sc, t = self.base(rule, f"{many} keys at once"), BOOT_S
        for hand in self._hands(letters, many):
            sc["script"] += [(t + 0.004 * j + d, {"keys": {i: bool(v)}}) for j, i in enumerate(hand) for d, v in BOUNCE]
            up = t + 0.7
            sc["script"] += [(up + d, {"keys": {i: not v}}) for i in hand for d, v in BOUNCE]
            sc["checks"].append({"do": "held", "keys": hand, "from": t, "by": t + 0.004 * many + 2 * REPORT_S, "to": up - 0.01, "gone": up + 2 * REPORT_S})
            t = up + 0.4
        return [*out, self.finish(sc, t)]

    def _hands(self, keys: list[int], many: int) -> list[list[int]]:
        """Sets of keys to hold: first with three corners of a square in each part of the matrix, where a missing diode shows the fourth key; then mixed."""
        at = self.hw["contacts"]
        sides: dict[Any, list[int]] = {}
        for i in keys:
            sides.setdefault((at[i]["ctl"], *sorted(at[i]["behind"])), []).append(i)
        rng, out = random.Random(1), []
        corners, fourth = [], set()
        for side in sides.values():
            spot = {(at[i]["a"], at[i]["b"]): i for i in side}
            square = next(((spot[r, s], spot[r2, s], spot[r, s2], spot[r2, s2]) for (r, s), (r2, s2) in itertools.combinations(spot, 2)
                           if r != r2 and s != s2 and (r2, s) in spot and (r, s2) in spot), None)
            if square:
                corners += square[:3]
                fourth.add(square[3])
        for start, never in ((corners, fourth), ([], set()), ([], set()), ([], set())):
            hand, piles = [], [rng.sample(side, len(side)) for side in sides.values()]
            for i in [*start, *(i for row in itertools.zip_longest(*piles) for i in row if i is not None)]:
                if len(hand) < many and i not in never and at[i]["hid"] not in {at[j]["hid"] for j in hand} | {at[j]["hid"] for j in never}:
                    hand.append(i)
            out.append(hand)
        return out

    def _together(self, rule: dict[str, Any]) -> list[dict[str, Any]]:
        if rule.get("event"):
            return self._keyboard(rule)
        sc = self.chord(set(rule["events"]))
        if sc is None:
            raise Untestable("no two of these have a rule of their own that says what each one does")
        return [{**sc, "rule": rule["id"]}]

    def chord(self, only: set[str] | None = None) -> dict[str, Any] | None:
        """Every button that has its own report, held down together: all must arrive, and all must go."""
        pairs = [(r["when"]["all"][0]["signal"], r["then"]["all"][0]) for r in self.rules if r["type"] == "when" and len(r["when"].get("all") or []) == 1
                 and len(r["then"].get("all") or []) == 1 and r["when"]["all"][0]["op"] == "on" and self.kind(r["when"]["all"][0]["signal"]) == "event"
                 and self.kind(r["then"]["all"][0]["signal"]) == "report" and r["then"]["all"][0]["op"] == "on"
                 and not self.hw["events"][r["when"]["all"][0]["signal"]].get("state")]
        # two opposite directions at once is something firmware may rightly refuse
        pairs = [p for p in pairs if not {"right", "down"} & set(p[0].lower().split("_")) and (only is None or p[0] in only)]
        if len(pairs) < 2:
            return None
        sc = {"rule": None, "name": "every button at once", "label": "", "start": dict(self.rest["start"]), "speed": 1.0, "checks": [],
              "script": [(0.0, {"events": dict(self.rest["events"])}), (2.0, {"events": {e: True for e, _ in pairs}}), (3.0, {"events": {e: False for e, _ in pairs}})]}
        sc["checks"] = [{"do": "becomes", "cond": {"all": [a for _, a in pairs]}, "after": 2.0, "by": 2.0 + 2 * REPORT_S},
                        {"do": "stays", "cond": {"all": [a for _, a in pairs]}, "for": 0.5},
                        {"do": "becomes", "cond": {"all": [_neg(a) for _, a in pairs]}, "after": 3.0, "by": 3.0 + 2 * REPORT_S}]
        return self.finish(sc, 3.6)


# ------------------------------------------------------------------------------------------------------------ judging

def judge(spec: dict[str, Any], sc: dict[str, Any], seen: Seen) -> list[str]:
    """What went wrong in one run, in the request's own terms."""
    sig, fails = spec["signals"], []
    found = None

    def demanded(cond: dict[str, Any], upto: float) -> bool:
        """Whether some other rule asks for this too, given what had happened by then."""
        want = {(a["signal"], a["op"]) for a in atoms(cond)}
        for r in spec["rules"]:
            if r["id"] == sc["rule"]:
                continue
            if r["type"] in ("when", "repeats") and want & {(a["signal"], a["op"]) for a in atoms(r["then"])} and seen.first(r["when"], 0.0, upto) is not None:
                return True
            if r["type"] == "always" and want & {(a["signal"], a["op"]) for a in atoms(r["then"])}:
                return True
            if r["type"] == "toggle" and r["output"] in {s for s, _ in want} and seen.first({"all": [{"signal": r["event"], "op": "on"}]}, 0.0, upto) is not None:
                return True  # its button was pressed; one nobody touched excuses nothing
            if r["type"] == "every" and want & {(a["signal"], a["op"]) for a in atoms(r["then"])}:
                return True  # what comes round by itself may come on in any run, the first time at power-on
        return False

    for c in sc["checks"]:
        cond = c.get("cond")
        why = f"; {c['why']}" if c.get("why") else ""
        said = _say(cond, sig) if cond else ""
        if c["do"] == "becomes":
            was, found = found, seen.first(cond, c["after"], c["by"])
            if c.get("keep") and found is not None:
                found = was  # what follows is about what came before this
            if found is None and not (c.get("unless_demanded") and demanded(c["unless_demanded"], c["by"])):
                fails.append(("could not get the machine running: " if c.get("setup") else "") + f"not seen within {_span(round(c['by'] - c['after'], 2))}: {said}{why}")
                break
        elif c["do"] == "needs":
            if seen.first(cond, c["at"] - 0.5, c["at"]) is None:
                return [UNSHOWN + c["why"]]
        elif c["do"] == "is":
            if seen.first(cond, c["at"] - STEADY_S / 2, c["at"]) is None:
                fails.append(f"stopped by itself before anything told it to: {said}")
                break
        elif c["do"] == "stays":
            a = c.get("from", found)
            upto = a + c["for"]
            if c.get("while"):
                upto = next((seen.t[i] - DT for i in range(seen._i(a), seen._i(upto) + 1) if not seen.holds(c["while"], i)), upto)
            gone = seen.broken(cond, a, upto) if upto > a else None
            if gone is not None:
                fails.append(f"did not last: {said} ended {_span(round(gone - a, 2))} after it began{why}" if "from" not in c else f"not so at {_span(round(gone, 1))}: {said}{why}")
        elif c["do"] == "lasts":
            spell = next(iter(seen.spells(cond, found, seen.t[-1], STEADY_S)), (found, found))
            got = spell[1] - spell[0]
            if abs(got - c["s"]) > 0.1 * c["s"] + 0.5:
                fails.append(f"{said} lasted {_span(round(got, 1))}, asked for {_span(c['s'])}")
        elif c["do"] == "times":
            n = len([s for s in seen.spells(cond, c["from"], c["to"], 0.04)])
            if n != c["n"]:
                fails.append(f"{said} came {n} time{'' if n == 1 else 's'}, asked for {c['n']}")
        elif c["do"] == "finally":
            spells = seen.spells(c["of"], c["from"], c["to"], 0.04)
            if len(spells) >= c["n"]:
                early, came = seen.first(cond, c["from"], spells[c["n"] - 1][0]), seen.first(cond, spells[c["n"] - 1][1], spells[c["n"] - 1][1] + REACT_S)
                if early is not None:
                    fails.append(f"too early: {said} at {_span(round(early, 1))}, before number {c['n']}")
                elif came is None:
                    fails.append(f"not seen within {_span(REACT_S)} of the last one: {said}")
        elif c["do"] in ("not", "not_yet"):
            t = seen.first(cond, c["from"], c["to"]) if c["to"] > c["from"] else None
            if t is not None and (c.get("firm") or not demanded(cond, c["to"])):
                fails.append(f"too early: {said} at {_span(round(t, 1))}, before anything asked for it" if c["do"] == "not_yet" else f"{said}{why or ', which it must not be'}")
        elif c["do"] == "alone":
            mine = {a["signal"] for a in atoms(cond)}
            for a in atoms(cond):
                if c["once"] and a["op"] == "on" and (n := sum(1 for t, v in seen.lines.get(a["signal"], []) if v > 0.5 and c["from"] <= t <= c["to"])) != 1:
                    fails.append(f"one press was reported {n} times: {a['signal'].replace('_', ' ')} (contacts bounce for about 10 ms)")
            stray = [n for n, line in seen.lines.items() if n not in mine and any(abs(v - seen.report(n, c["from"])) > 0.5 and c["from"] < t <= c["to"] for t, v in line)
                     and not demanded({"any": [{"signal": n, "op": "on"}]}, c["to"])]
            if stray:
                fails.append(f"it also reported {', '.join(stray).replace('_', ' ')}")
            if other := sorted(set(seen.went_down(c["from"], c["to"])) - seen.bound):
                fails.append(f"it also reported {_some(other)}, which no signal of this run asks for")
        elif c["do"] == "quiet":
            if other := seen.went_down(c["from"] + 0.02, c["to"]):
                fails.append(f"a key was reported that nobody pressed: {_some(sorted(set(other)))}, after {_say_event(sc, spec)}")
        elif c["do"] == "turns":
            wrong: dict[str, list[str]] = {}
            for i, down, up in c["turns"]:
                key = seen.contacts[i]
                want = sorted(w.strip() for w in (key["hid"] or "").split(" + ") if w.strip())
                got = sorted(seen.went_down(down, up + REPORT_S + 0.04))
                late = sorted(set(want) - seen.held(down + REPORT_S))
                name = f"{key['hid'] or 'a key that sends nothing'} (between {key['at']})"
                if not got and want:
                    wrong.setdefault("pressed and never reported", []).append(name)
                elif sorted(set(got)) != want:
                    wrong.setdefault("sent something else", []).append(f"{name} gave {_some(sorted(set(got)))}")
                elif got != want:
                    wrong.setdefault("one press was reported more than once (contacts bounce for about 10 ms)", []).append(name)
                elif late:
                    wrong.setdefault(f"not reported within {_span(REPORT_S)}", []).append(name)
                if stuck := seen.held(up + REPORT_S + 0.01):
                    wrong.setdefault(f"still reported {_span(REPORT_S)} after it was let go", []).append(f"{name} left {_some(sorted(stuck))}")
            fails += [f"{what}: {len(names)} of {len(c['turns'])} keys: {_some(names)}" for what, names in wrong.items()]
        elif c["do"] == "held":
            want = {w.strip() for i in c["keys"] for w in seen.contacts[i]["hid"].split(" + ")}
            missing = {w for t in [c["by"], *(t for t, _, _ in seen.moves if c["by"] < t < c["to"])] for w in want - seen.held(t)}
            extra = set(seen.went_down(c["from"], c["gone"])) - want
            left = seen.held(c["gone"])
            fails += [f"with {len(c['keys'])} keys held at once, {what}: {_some(sorted(which))}" for what, which in
                      (("these did not register", missing), ("these were reported although nobody pressed them", extra), ("these stayed down after all were let go", left)) if which]
        elif c["do"] == "period":
            spells = seen.spells(cond, 0.0, seen.t[-1], STEADY_S)
            gaps = [b[0] - a[0] for a, b in zip(spells, spells[1:])]
            slack = 0.02 * c["every"] + 2.0
            if len(spells) < 2:
                fails.append(f"came on {len(spells)} time(s) in {_span(round(seen.t[-1]))}: {said}")
            elif any(abs(g - c["every"]) > slack for g in gaps):
                fails.append(f"came round after {', '.join(_span(round(g, 1)) for g in gaps[:3])}, asked for every {_span(c['every'])}: {said}")
            elif c["for"] and any(abs((b - a) - c["for"]) > 0.1 * c["for"] + 0.5 for a, b in spells[:-1]):
                fails.append(f"{said} lasted {_span(round(spells[0][1] - spells[0][0], 1))}, asked for {_span(c['for'])}")
    return fails


def label(sc: dict[str, Any]) -> str:
    """Which run this was, and the state the machine was in for it."""
    return sc["name"] + (f", {sc['label']}" if sc["label"] else "") + (f", with {sc['state']}" if sc.get("state") else "")


def stood_idle(spec: dict[str, Any], hw: dict[str, Any], sc: dict[str, Any], seen: Seen) -> bool:
    """Whether nothing a rule asks for ever came on in a run, as in a machine that is paused."""
    names = Planner(spec, hw).wanted(next(r for r in spec["rules"] if r["id"] == sc["rule"]))
    return not any(seen.true({"signal": n, "op": "on"}, i) for i in range(len(seen.t)) if seen.t[i] >= 0.2 for n in names)


def settle(tried: list[tuple[dict[str, Any], list[str], bool]]) -> tuple[list[tuple[dict[str, Any], str]], str]:
    """One rule, tried in each state the client may have meant: (what is wrong, what to tell the client). ``tried`` is (run, what was
    wrong in it, whether the machine stood idle). It has to do all of it in one of them, and in the others either that or nothing at all."""
    states: dict[str, list[tuple[dict[str, Any], list[str], bool]]] = {}
    for row in tried:
        states.setdefault(row[0].get("state", ""), []).append(row)
    good = [s for s, rows in states.items() if not any(found for _, found, _ in rows)]
    wrong = [(sc, f) for rows in itertools.zip_longest(*states.values()) for row in rows if row for sc, found, idle in [row]  # one of each state first
             for f in found if not good or not idle and not f.startswith(UNSHOWN)]
    still = [s for s in states if s not in good]
    return wrong, "" if wrong or not still else (f"It did this with {' and also with '.join(good)}, and nothing with {' or with '.join(still)}. You did not say which of these it is meant for, "
                                                 "so say so if this is the wrong way round")


def _some(names: list[str]) -> str:
    return ", ".join(names[:4]) + (f" and {len(names) - 4} more" if len(names) > 4 else "")


def _say_event(sc: dict[str, Any], spec: dict[str, Any]) -> str:
    rule = next((r for r in spec["rules"] if r["id"] == sc["rule"]), {})
    return f"{str((rule.get('fault') or {}).get('signal')).replace('_', ' ')} was cut" if rule.get("fault") else _say(rule.get("when"), spec["signals"])


def _grace(rule: dict[str, Any], kinds: dict[str, str]) -> float:
    if any(kinds[a["signal"]] == "event" for a in atoms(rule["cond"])):
        return float(rule.get("within_s") or 1.0)
    return 0.0


def broke_never(spec: dict[str, Any], hw: dict[str, Any], sc: dict[str, Any], seen: Seen, rule: dict[str, Any]) -> str | None:
    """Whether a run broke a "never", in words."""
    since = never_broken_at(spec, hw, sc, seen, rule)
    return None if since is None else f"{_say(rule['cond'], spec['signals'])}, from {_span(round(since, 1))}"


def never_broken_at(spec: dict[str, Any], hw: dict[str, Any], sc: dict[str, Any], seen: Seen, rule: dict[str, Any]) -> float | None:
    """The moment from which a run broke a "never". Where HS itself put the machine past the limit, that one stretch is not held against it."""
    cs = atoms(rule["cond"])
    put: list[float] = []
    for a in cs:
        if seen.kinds[a["signal"]] == "quantity":
            st = hw["quantities"][a["signal"]]["state"]
            for t, v in [(0.0, sc["start"].get(st)), *((t, w["set"][st]) for t, w in sc["script"] if st in (w.get("set") or {}))]:
                if v is not None and (v > a["value"] if a["op"] == "above" else v < a["value"] if a["op"] == "below" else abs(v - a["value"]) <= _tol(a)):
                    put.append(t)
    outs = any(seen.kinds[a["signal"]] in ("output", "report") for a in cs)
    grace, since, count = _grace(rule, seen.kinds), None, 0
    for i in range(len(seen.t)):
        if seen.t[i] >= 0.2 and seen.holds(rule["cond"], i):
            since = seen.t[i] if since is None else since
            count += 1
            if not outs and any(t <= since + 0.3 and since - t <= 0.3 for t in put):
                continue
            if outs and any(t <= seen.t[i] and seen.t[i] - t <= 1.0 for t in put):
                continue  # the firmware gets a second to notice what HS just did to the machine
            if count >= 2 and seen.t[i] - since >= grace:
                return since
        else:
            since, count = None, 0
    return None


class LapseWorld(World):
    """A world for something that comes round: long jumps while it waits, short ones while the output is on."""

    def _skip(self, t: float) -> float:
        if t < 1.0:
            return 0.0
        # over the last whole cycle: the low half of a pulse is not the end of it
        on = any(outs.get(n, 0.0) > on_level(self.hw, n) for outs, _, _ in self.rows[-round(CYCLE_S / DT):] for n in self.sc["watch"])
        return float(self.sc["lapse_on"] if on else self.sc["lapse"])


def _world(hw: dict[str, Any], sc: dict[str, Any]) -> World:
    return (LapseWorld if sc.get("watch") else World)(hw, sc)


def _by_report(rule: dict[str, Any], hw: dict[str, Any]) -> bool:
    return any(a["signal"] in hw["reports"] for a in atoms(rule["cond"]))


def dummies(hw: dict[str, Any]) -> list[tuple[str, dict[str, float]]]:
    """No firmware: outputs that never change."""
    names = list(hw["outputs"])
    pats = [("everything off", dict.fromkeys(names, 0.0)), ("everything on", dict.fromkeys(names, 1.0))]
    if len(names) > 1:
        pats += [(f"only {n} on", {m: float(m == n) for m in names}) for n in names]
    return pats


def play_dummy(spec: dict[str, Any], hw: dict[str, Any], sc: dict[str, Any], outs: dict[str, float]) -> Seen:
    world = _world(hw, sc)
    pins = {n: (1.0 - v if hw["outputs"][n]["low"] else v) for n, v in outs.items()}
    t, dt = 0.0, max(0.05, min(0.5, sc["seconds"] / 1000))
    while t <= sc["seconds"]:
        world.step(t, pins)
        t += dt
    return Seen(spec, hw, world, None)


def plan(spec: dict[str, Any], hw: dict[str, Any], lag: dict[tuple[str, str], float] | None = None, apart: Any = (), only: Any = None) -> tuple[list[dict[str, Any]], dict[str, str]]:
    """(runs, rules HS cannot bring about, or not in full, and why). ``only``: for these rules."""
    p = Planner(spec, hw, lag, apart)
    runs, cannot = [], {}
    for r in spec["rules"]:
        if only is not None and r["id"] not in only:
            continue
        try:
            runs += p.runs(r)
        except Untestable as exc:
            cannot[r["id"]] = str(exc)
        if r["id"] in p.partly:
            cannot[r["id"]] = p.partly[r["id"]]
    if only is not None:
        return runs, cannot
    whole = p.chord()
    if whole and not any(r["type"] == "together" for r in spec["rules"]):
        runs.append(whole)
    if not runs and any(r["type"] == "never" for r in spec["rules"]):
        runs.append(p.finish(p.base({"id": None}, "left alone"), 10.0))
    return runs, cannot


def unready(sc: dict[str, Any], seen: Seen) -> list[dict[str, Any]]:
    """The outputs a run was to begin with, that were not on when it went on to switch them off."""
    return [q for q in sc.get("asks") or [] if seen.first({"all": [{"signal": q["output"], "op": "on"}]}, q["at"] - STEADY_S / 2, q["at"]) is None]


def fair(spec: dict[str, Any], hw: dict[str, Any], todo: list[dict[str, Any]], cannot: dict[str, str], play: Any, look: Any) -> tuple[list[Any], list[Any]]:
    """Play the runs, and give a design all the time it has to get going: HS plans to switch an output off a second after asking for it, and the client
    gives it five seconds or more. Where an output was not on by then, HS sees how long this design needs and runs the rule again with that; where
    two outputs were never on together, it runs the rule with each of them. ``play`` runs a list and gives rows that begin with the run; ``look``
    gives what a row showed, or None. Returns (the rows to judge, rows overtaken by those, of use only for what must never happen)."""
    rows, old = play(todo), []
    lag: dict[tuple[str, str], float] = {}
    apart: set[str] = set()
    asked: set[tuple[str, str]] = set()
    for _ in range(3):
        late: dict[str, dict[str, tuple[dict[str, Any], dict[str, Any]]]] = {}
        many: set[str] = set()
        for row in rows:
            seen = look(row) if row[0].get("asks") else None
            for q in unready(row[0], seen) if seen else []:
                late.setdefault(row[0]["rule"], {})[q["output"]] = (row[0], q)
                many |= {row[0]["rule"]} if len(row[0]["asks"]) > 1 else set()
        probes = []
        for i, outs in late.items():
            for name, (sc, q) in outs.items():
                if (i, name) not in asked:
                    asked.add((i, name))
                    probes.append(Planner(spec, hw).probe(sc, q))
        slow: set[str] = set()
        for row in play(probes) if probes else []:
            q, seen = row[0]["asks"][0], look(row)
            came = seen.first({"all": [{"signal": q["output"], "op": "on"}]}, q["asked"], q["by"]) if seen else None
            if came is not None and came - q["asked"] - q["wait"] > 0.9:
                lag[row[0]["rule"], q["output"]] = came - q["asked"] - q["wait"]
                slow.add(row[0]["rule"])
        apart |= (new := {i for i in late if i not in slow and i in many and i not in apart})
        again = slow | new
        if not again:
            break
        runs, why = plan(spec, hw, lag, apart, again)
        for i in again:
            cannot.pop(i, None)
        cannot.update(why)
        old += [r for r in rows if r[0]["rule"] in again]
        rows = [r for r in rows if r[0]["rule"] not in again] + play(runs)
    return rows, old


def vacuous(spec: dict[str, Any], hw: dict[str, Any], runs: list[dict[str, Any]]) -> dict[str, str]:
    """The rules a machine with no firmware would also satisfy: rule id -> which dummy did."""
    out: dict[str, str] = {}
    left = {r["id"] for r in spec["rules"]}
    broke: set[str] = set()
    states = {i: {sc.get("state") for sc in runs if sc["rule"] == i} for i in left}
    nevers = [r for r in spec["rules"] if r["type"] == "never"]
    for name, outs in dummies(hw):
        good, bad = set(left), set()
        for sc in runs:
            # a rule already told apart from this dummy needs no more of its runs, but every run can still break a "never"
            if (sc["rule"] not in good or (sc["rule"], sc.get("state")) in bad) and not (set(r["id"] for r in nevers) - broke):
                continue
            seen = play_dummy(spec, hw, sc, outs)
            if sc["rule"] in good and judge(spec, sc, seen):
                bad.add((sc["rule"], sc.get("state")))
                if all((sc["rule"], s) in bad for s in states[sc["rule"]]):  # in none of the states it may be meant for
                    good.discard(sc["rule"])
            for r in nevers:
                if r["id"] not in broke and broke_never(spec, hw, sc, seen, r):
                    broke.add(r["id"])
        for r in spec["rules"]:
            if r["type"] != "never" and r["id"] in good and any(sc["rule"] == r["id"] for sc in runs):
                out.setdefault(r["id"], name)
    for r in nevers:
        if r["id"] not in broke and not (_by_report(r, hw) and any(sc["rule"] == r["id"] for sc in runs)):
            out[r["id"]] = "any output"
    return out


_BARE = re.compile(r"ATMEGA\w+-[AM]\w*", re.I)  # surface-mount order codes (ATMEGA32U4-AU, -MU); a DIP part (-PU) can be wired by hand


def bare_chips(design_dir: Path, bom: list) -> list[str]:
    """A controller bought as a surface-mount chip by a design with no circuit board: nobody can wire that."""
    if next(design_dir.rglob("*.kicad_pcb"), None) is not None:
        return []
    return [f"bom {line['part_number']}: a bare chip, and the design has no circuit board to solder it to; list and price the ready-made board the wiring uses"
            for line in bom if isinstance(line, dict) and _BARE.fullmatch(str(line.get("part_number") or "").strip())]


# what of a run only its judging reads; the simulation is the same without it
_JUDGED = ("checks", "rule", "name", "label", "state", "either", "asks")
_SIM_SOURCE = ("behaviour_checks.py", "firmware_sim.py", "firmware_compile.py")


def _sources(sketch: Path) -> list[list[str]]:
    home = sketch if sketch.is_dir() else sketch.parent
    return run_cache.of_files(home.rglob("*"), home)


def _build(sketch: Path, fqbn: str, out: Path) -> tuple[Path | None, dict[str, Any]]:
    """``firmware_sim.build_elf``, or the ELF it made of the same sources."""
    k = run_cache.key("elf", ("firmware_sim.py", "firmware_compile.py"), str(firmware_compile.cli_path()), fqbn, sketch.name, _sources(sketch))
    if data := run_cache.get_bytes(k, ".elf"):
        out.mkdir(parents=True, exist_ok=True)
        (out / "kept.elf").write_bytes(data)
        return out / "kept.elf", {"ok": True}
    elf, built = firmware_sim.build_elf(sketch, fqbn, out)
    if elf is not None:
        run_cache.put_bytes(k, elf.read_bytes(), ".elf")
    return elf, built


def _kept_run(hw: dict[str, Any], firmware: list[Any], sc: dict[str, Any], work: Any) -> tuple[dict[str, Any], Any, dict[str, Any]]:
    """One run, from ``run_cache`` when the same firmware met the same world before."""
    if run_cache.folder() is None:
        return work(sc)
    made: list[Any] = []

    def do() -> dict[str, Any]:
        made.append(work(sc))
        _, world, sims = made[0]
        return {"times": world.times, "rows": world.rows, "sims": {k: {n: sim.get(n) for n in ("run", "problems", "ok")} for k, sim in sims.items()}}

    k = run_cache.key("run", _SIM_SOURCE, firmware, hw, {n: v for n, v in sc.items() if n not in _JUDGED})
    kept = run_cache.through(k, do, lambda got: bool(got["times"]) and all(sim.get("run") for sim in got["sims"].values()))
    if made:
        return made[0]
    world = _world(hw, sc)
    world.times, world.rows = kept["times"], kept["rows"]
    return sc, world, kept["sims"]


def check(spec: dict[str, Any], design_dir: Path, mj: dict[str, Any], bom: list, first_failure: bool = False, only: list[str] | None = None,
          watch: Any = None) -> tuple[list[str], dict[str, Any]]:
    """Run the design against its rules. Returns (failures naming what to change, report). With ``first_failure`` the runs stop once one has
    failed: enough to show that a broken copy is caught, and not a report on the design. ``only``: just these rules, for the designer to look at;
    the others come back as not tested. ``watch`` is given each run as it was played: (run, what was seen in it, what was wrong)."""
    spec, open_, chosen = resolve(spec, mj if isinstance(mj, dict) else {})
    if open_:
        return open_, {"schema": SCHEMA, "class": CLASS, "ran": False, "not_checked": list(spec.get("not_checked") or [])}
    says = {r["id"]: r.get("says") or plain(r, spec["signals"]) for r in spec["rules"]}
    report: dict[str, Any] = {"schema": SCHEMA, "class": CLASS, "not_checked": list(spec.get("not_checked") or []), "declared_only": spec.get("declared_only") or [],
                              **({"figures_the_designer_chose": chosen} if chosen else {})}
    hw, fails = hardware(spec, mj if isinstance(mj, dict) else {}, bom if isinstance(bom, list) else [])
    if hw is None:
        return fails, {**report, "ran": False}
    design_dir = Path(design_dir)
    where = {k: f"controllers.{k}" if k else "controller" for k in hw["boards"]}
    sketches = {k: design_dir / b["sketch"] for k, b in hw["boards"].items()}
    gone = [f"{where[k]}.sketch: {hw['boards'][k]['sketch']!r} is not a file inside the design" for k, p in sketches.items()
            if not p.exists() or not p.resolve().is_relative_to(design_dir.resolve())]
    if gone:
        return gone, {**report, "ran": False}
    # what is tested is what ships: nothing is run for a sketch that holds code the chip would not
    stale = [f"{where[k]}.sketch: {w}" for n, (k, p) in enumerate(sketches.items()) for w in firmware_compile.stale(p, None if n else design_dir)]
    if stale:
        return list(dict.fromkeys(stale)), {**report, "ran": False, "why": firmware_compile.STALE}
    fails += bare_chips(design_dir, bom if isinstance(bom, list) else [])
    fails += undriven(bom if isinstance(bom, list) else [])
    if only is not None:
        if unknown := [i for i in only if i not in says]:
            return [f"there is no rule {', '.join(unknown)}; the rules are {', '.join(says)}"], {**report, "ran": False}
    # what the parts put on the pins, before anything runs: a sensor of the wrong kind passes every run, since HS moves the pin itself
    parts_say = lambda pulled=None: signal_match.check(spec, mj, bom, design_dir, pulled, {k: b["full"] for k, b in hw["boards"].items()})  # noqa: E731
    wrong_kind = parts_say()["failures"] if only is None and not first_failure else []
    # a "never" has no run of its own: it is watched in all of them
    run_for = None if only is None or any(r["type"] == "never" and r["id"] in only for r in spec["rules"]) else only
    todo, cannot = plan(spec, hw, only=run_for)
    empty = {} if first_failure else vacuous(spec, hw, todo)
    enough = threading.Event()
    results: list[tuple[dict[str, Any], World, dict[str, dict[str, Any]]]] = []
    with tempfile.TemporaryDirectory(prefix="hs_beh_") as tmp:
        elfs: dict[str, Path] = {}
        for k, b in hw["boards"].items():
            same = next((d for d in elfs if (hw["boards"][d]["sketch"], hw["boards"][d]["fqbn"]) == (b["sketch"], b["fqbn"])), None)
            elf, built = (elfs[same], {}) if same is not None else _build(sketches[k], b["fqbn"], Path(tmp) / f"b{len(elfs)}")
            if elf is None:
                return [f"{where[k]}.sketch: {'; '.join(built.get('problems') or ['does not build'])}", *wrong_kind], {**report, "ran": False}
            elfs[k] = elf
        firmware = [[k, hw["boards"][k]["fqbn"], _sources(sketches[k])] for k in hw["boards"]] + [str(firmware_sim.harness_path())] if run_cache.folder() else []

        # the four coils of a stepper switch faster than HS looks at the pins: every edge of them is kept, so that its steps can be counted
        coils = [n for o in hw["outputs"].values() if len(o.get("any_of") or []) == 4 for n in o["any_of"] if hw["outputs"][n]["port"]]

        def board(k: str, sc: dict[str, Any], model: Any, links: list[dict[str, Any]]) -> dict[str, Any]:
            b = hw["boards"][k]
            mine = [i for i, c in enumerate(hw["contacts"]) if c["ctl"] == k]
            wiring = {"chips": hw["chips"][k], "keys": [[hw["contacts"][i][n] for n in ("a", "b", "way")] for i in mine], "tied": hw["tied"][k], "resistors": hw["resistors"][k]}
            dig = {f"e_{n}": p for n, e in hw["events"].items() for c, p in e["wires"] if c == k} | {s["id"]: s["port"] for s in hw["inputs"] if "port" in s and s["ctl"] == k}
            dig |= {f"k{i}": f"Y{n}" for n, i in enumerate(mine)} | ({f"x{i}": f"X{i}" for i in range(len(hw["cables"]))} if hw["chips"][k] or links else {})
            return firmware_sim.simulate({
                "sketch": str(sketches[k]), "elf": str(elfs[k]), "fqbn": b["fqbn"], "seconds": sc["seconds"], "pins": {n: hw["outputs"][n]["port"] for n in coils if hw["outputs"][n]["ctl"] == k}, "usb": b["usb"], "keep_run": True,
                **({"wiring": wiring} if any(wiring.values()) else {}), **({"links": links} if links else {}),
                **({"rtc": sc["rtc"]} if sc.get("rtc") else {}), **({"power_cuts": sc["power_cuts"]} if sc.get("power_cuts") else {}),
                "plant": {"dt_s": DT, "model": model, "analog_full_scale_v": b["full"], "outputs": {n: o["port"] for n, o in hw["outputs"].items() if o["ctl"] == k and o["port"]},
                          "analog": {s["id"]: f"A{s['channel']}" for s in hw["inputs"] if "points" in s and s["ctl"] == k}, "digital": dig}}, design_dir)

        def one(sc: dict[str, Any]):
            if enough.is_set():
                return None
            got = _kept_run(hw, firmware, sc, perform)
            if first_failure and (seen := look(got)) and not unready(sc, seen):
                if not sc.get("either") and any(not f.startswith(UNSHOWN) for f in judge(spec, sc, seen)) or any(r["type"] == "never" and broke_never(spec, hw, sc, seen, r) for r in spec["rules"]):
                    enough.set()
            return got

        def look(got: Any) -> Seen | None:
            return Seen(spec, hw, got[1], {k: sim["run"] for k, sim in got[2].items()}) if got[1].times and all(sim.get("run") for sim in got[2].values()) else None

        def perform(sc: dict[str, Any]):
            world = _world(hw, sc)
            if len(hw["boards"]) == 1:
                return sc, world, {k: board(k, sc, world, []) for k in hw["boards"]}
            table, ends = Table(world, list(hw["boards"])), {}
            for pair in {tuple(sorted((k["from"], k["to"]))) for k in hw["links"]}:  # two controllers wired together share one socket, both ways
                ends.update(zip((pair, pair[::-1]), socket.socketpair()))
            cable = {None: 7, **{n: i for i, n in enumerate(hw["cables"])}}

            def seat(k: str) -> dict[str, Any]:
                mine = [{"socket": ends[k, w["to"]], "id": i, "way": "t", "uart": w["tx_uart"], "pin": w["tx"], "cable": cable[w["cable"]]} for i, w in enumerate(hw["links"]) if w["from"] == k]
                mine += [{"socket": ends[k, w["from"]], "id": i, "way": "r", "uart": w["rx_uart"], "pin": w["rx"], "cable": cable[w["cable"]]} for i, w in enumerate(hw["links"]) if w["to"] == k]
                try:
                    return table.seated(k, lambda model: board(k, sc, model, mine))
                finally:  # a board that never started must not leave the other waiting for it
                    for w in mine:
                        w["socket"].close()

            with ThreadPoolExecutor(max_workers=len(hw["boards"])) as seats:
                return sc, world, dict(zip(hw["boards"], seats.map(seat, hw["boards"])))

        def play(runs: list[dict[str, Any]]) -> list[Any]:
            workers = max(1, min(len(runs), 2 if first_failure else 99, ((os.cpu_count() or 2) - 1) // len(hw["boards"]) or 1))
            with ThreadPoolExecutor(max_workers=workers) as pool:
                return [got for got in pool.map(one, runs) if got is not None]

        results, overtaken = fair(spec, hw, todo, cannot, play, look)
    rows: dict[str, dict[str, Any]] = {i: {"id": i, "says": s, "quote": next(r.get("quote") for r in spec["rules"] if r["id"] == i), "runs": 0, "failed": []} for i, s in says.items() if only is None or i in only}
    whole: list[str] = []
    unrun: dict[str | None, str] = {}  # rules with a run that gave no result; that is no pass
    tried: dict[str, list[tuple[dict[str, Any], list[str], bool]]] = {}
    idle: dict[str, set[str]] = {k: set() for k in hw["boards"]}
    watched: set[str] = set()  # boards of which the simulator said which pins the firmware drove or pulled up
    apart: set[str] = set()  # a "never both" of which each half came on in one and the same run
    for sc, world, sims in results:
        name = label(sc)
        dead = [k for k, sim in sims.items() if not sim.get("run")]
        if not world.times or dead:
            lost = ["; ".join(map(str, sims[k].get("problems") or ["no log"]))[:300] for k in dead or sims]
            fails += [f"{where[k]}.sketch ({name}): did not run: {why}" for k, why in zip(dead or sims, lost)]
            unrun.setdefault(sc["rule"], f"a run of it did not finish: {lost[0]}")
            continue
        seen = Seen(spec, hw, world, {k: sim["run"] for k, sim in sims.items()})
        whole += [m for m in seen.missing if m not in whole]
        for k, sim in sims.items():
            idle[k] |= set(sim["run"].get("pins_used") or [])
            watched |= {k} if "pins_used" in sim["run"] else set()
            for _, a, z in sim["run"].get("clashes") or []:
                say = f"{where[k]}: pins {_pin(hw, k, a)} and {_pin(hw, k, z)} drive against each other, one HIGH and one LOW, while keys are held together; make the strobes not in use inputs, or fit diodes"
                whole += [say] if say not in whole else []
        found = judge(spec, sc, seen)
        if watch is not None:
            watch(sc, seen, found)
        if sc["rule"] is None:
            whole += [f"{name}: {f}" for f in found]
        elif sc["rule"] in rows:
            rows[sc["rule"]]["runs"] += 1
            tried.setdefault(sc["rule"], []).append((sc, found, bool(sc.get("either")) and stood_idle(spec, hw, sc, seen)))
        for r in spec["rules"]:
            if r["type"] == "never" and r["id"] in rows and _by_report(r, hw) and "all" in r["cond"] and len(atoms(r["cond"])) > 1 and all(
                    seen.first({"all": [a]}, 0.2, seen.t[-1]) is not None for a in atoms(r["cond"])):
                apart.add(r["id"])
            if r["type"] == "never" and r["id"] in rows and (hit := broke_never(spec, hw, sc, seen, r)):
                rows[r["id"]]["failed"].append(f"while testing \"{says.get(sc['rule'], sc['name'])}\" ({name}): {hit}")
    for sc, world, sims in overtaken:  # what must never happen must not have happened in these either
        if all(sim.get("run") for sim in sims.values()) and world.times:
            seen = Seen(spec, hw, world, {k: sim["run"] for k, sim in sims.items()})
            for r in spec["rules"]:
                if r["type"] == "never" and r["id"] in rows and not rows[r["id"]]["failed"] and (hit := broke_never(spec, hw, sc, seen, r)):
                    rows[r["id"]]["failed"].append(f"while testing \"{says.get(sc['rule'], sc['name'])}\" ({label(sc)}): {hit}")
    for i, row in rows.items():
        wrong, but = settle(tried.get(i, []))
        for sc, f in wrong:
            if f.startswith(UNSHOWN):
                cannot.setdefault(i, f[len(UNSHOWN):])
            else:
                row["failed"].append(f"{label(sc)}: {f}")
        if states := list(dict.fromkeys(sc["state"] for sc, _, _ in tried.get(i, []) if sc.get("state"))):
            row["tried_with"] = states
        if but and not row["failed"]:
            report["not_checked"].append({"kind": "state", "quote": row["quote"] or row["says"], "why": but})
        if row["failed"]:
            row["result"] = "failed"
            fails += [f"behaviour {i} \"{row['says']}\": {f}" for f in row["failed"][:3]]
        elif i in unrun or unrun and not row["runs"]:
            row.update(result="not tested", why=unrun.get(i) or next(iter(unrun.values())))
        elif i in cannot:
            row.update(result="not tested", why=cannot[i])
        elif i in empty and i not in apart:
            never = next(r["type"] == "never" for r in spec["rules"] if r["id"] == i)
            row.update(result="not tested", why="with the figures declared, no output could ever bring this about, so nothing was shown" if never
                       else f"a machine with no firmware ({empty[i]}) would pass this too")
        else:
            row["result"] = "passed"
        if row["result"] == "not tested":
            report["not_checked"].append({"kind": "rule", "quote": row["quote"] or row["says"], "why": row["why"]})
    if only is None and not first_failure:
        fit = parts_say(_pulled_up(hw, mj, {k: v for k, v in idle.items() if k in watched}))
        fails += fit["failures"]
        report["signals"] = fit["rows"]
        report["not_checked"] += fit["not_shown"]
    for k, used in idle.items():  # what the firmware drives and nothing in the declared world is connected to was not tried
        b = hw["boards"][k]
        chip = firmware_sim.BOARDS[b["fqbn"]][0]
        leave = b["bound"] | ({"B0", "D5"} if chip == "atmega32u4" else set())  # a Leonardo's own two traffic lights
        leave |= {"atmega328p": {"C4", "C5"}}.get(chip, {"D0", "D1"}) if any(sc.get("rtc") for sc in todo) else set()
        if loose := sorted(used - leave, key=lambda p: str(_pin(hw, k, p)).zfill(3)):
            names = [str(_pin(hw, k, p)) for p in loose]
            report["not_checked"].append({"kind": "pins", "quote": f"pin{'s' if len(names) > 1 else ''} {', '.join(names)}" + (f" of {k}" if k else ""),
                                          "why": "the firmware uses this and the design does not say what is connected to it, so nothing there was tried"})
    fails += [f"function.behaviour: {w}" for w in whole]
    report.update({"ran": True, "runs": len(results), "rules": list(rows.values()),
                   "scenarios": {r["says"]: {f"{r['runs']} runs" if r["runs"] else "watched in every run": {"pass": r["result"] == "passed"}} for r in rows.values() if r["result"] != "not tested"}})
    if only is not None:
        report["only"] = list(rows)
    elif job := spec.get("main_job"):
        report["main_job"] = {"quote": job["quote"], "does": job.get("does"), "tested": any(rows[i]["result"] != "not tested" for i in job.get("rules") or [] if i in rows)}
        if not report["main_job"]["tested"]:
            report["not_checked"].insert(0, {"kind": "main_job", "quote": job["quote"], "why": f"This is what the machine is for ({job.get('does') or 'its main job'}), and no test shows it doing it"})
    if only is None and not any(r["result"] == "passed" for r in rows.values()) and not fails:
        fails.append("function.behaviour: none of the request's rules could be tried on this design; see report.function.not_checked")
    return fails, report


def _pulled_up(hw: dict[str, Any], mj: dict[str, Any], used: dict[str, set[str]]) -> dict[tuple[str, str], bool]:
    """(signal, pin) -> whether the firmware switched the pull-up of that input on. Not for controllers with inputs of their own for 10 or 24 V."""
    out: dict[tuple[str, str], bool] = {}
    first = next(iter(hw["boards"]))
    for name, row in (((mj.get("function") or {}).get("behaviour") or {}).get("signals") or {}).items():
        ctl = row.get("controller", first) if isinstance(row, dict) else None
        if not isinstance(ctl, str) or ctl not in used or hw["boards"][ctl]["full"] > 5.0:
            continue
        for pin in [row.get("pin"), *(s.get("pin") for s in row.get("sensors") or [] if isinstance(s, dict))]:
            port = firmware_sim.arduino_port(hw["boards"][ctl]["fqbn"], pin) if isinstance(pin, (int, str)) else None
            if port:
                out[name, str(pin)] = port in used[ctl]
    return out


def _pin(hw: dict[str, Any], k: str, port: str) -> Any:
    """The Arduino's name for a chip port."""
    table, analog = firmware_sim.ARDUINO_PINS[hw["boards"][k]["fqbn"]]
    n = next((n for n, p in table.items() if p == port), port)
    return f"A{n - analog}" if isinstance(n, int) and n >= analog else n


def brief_section(spec: dict[str, Any]) -> str:
    """What HS will try, for the designer."""
    lines = ["## What it must do, and how HS will test it", "",
             "HS wrote these rules from the client's words, before any design. It runs your compiled firmware against each one,", "with buttons that bounce and, where time or physics matters, a machine slower and faster than you declare, its drives 15% weaker and stronger.", ""]
    for r in spec["rules"]:
        lines += [f"- **{r['id']}** {r['says']}  \n  (\"{r.get('quote', '')}\")"]
        if again := starts_after(r, spec):
            ends, press = _say(r["until"], spec["signals"]), " and ".join(n.replace("_", " ") for n in again)
            lines += [f"  After {ends} it may come on again by itself, or be ready and wait for {press}: the client did not say which, and HS accepts both. Before {ends}, {press} must do nothing. "
                      "Say in assembly.md which one you built."]
    if job := spec.get("main_job"):
        lines += ["", f"**What the machine is for:** {job.get('does') or job['quote']} (\"{job['quote']}\"). The parts, the firmware, the model and the assembly steps must do this from start to finish; "
                  "the rules are only the moments HS can try. " + (f"HS tries it in {', '.join(job['rules'])}." if job.get("rules") else "HS has no test for it: say in test_procedure.md how a person sees it work.")]
    lines += ["", "Signals the rules use:", ""]
    lines += [f"- `{n}`: {s['kind']}" + (f" in {s['unit']}" if s.get("unit") else "") + (", momentary" if s.get("momentary") else "") + (f". {s['what']}" if s.get("what") else "")
              for n, s in spec["signals"].items()]
    lines += ["", f"Where the client gives no time, HS allows {REACT_S:g} s to act and {REPORT_S:g} s for a press to reach a phone or computer over USB.", "", HOW]
    if any(s["kind"] == "report" for s in spec["signals"].values()) or sum(bool(s.get("momentary")) for s in spec["signals"].values()) > 4 or any(re.search(r"cable|cord|plug|key", n) for n in spec["signals"]):
        lines += [HOW_KEYS]
    if spec.get("gamepad_host") == "android":
        lines += ["The gamepad's host is an Android phone, so each control has one right binding: " + ", ".join(f"{k} `{v}`" for k, v in ANDROID_PAD.items()) + ". The left stick is `x` and `y`.", ""]
    if open_figures(spec):
        lines += ["The client gave no figure for these. Choose each one and say why, as `\"figures\": {\"<name>\": {\"value\": 3.3, \"basis\": \"...\"}}`",
                  "in `function.behaviour`:", "", *(f"- `{n}`" for n, _ in open_figures(spec)), ""]
    if any(r["type"] == "at" for r in spec["rules"]):
        lines += ["A rule at a time of day needs a DS3231 clock module on the I2C pins; HS simulates one at address 0x68.", ""]
    if spec.get("not_checked"):
        lines += ["HS has no test for these; say in test_procedure.md how a person checks each one:", ""]
        lines += [f"- \"{n.get('quote', '')}\" ({n.get('why', '')})" for n in spec["not_checked"]]
    return "\n".join(lines) + "\n"
