"""Prompt-to-Job Agent Orchestrator: turn a plain-English hardware prompt into a verified HS job,
self-tested acceptance suite, and live tool-using agent build run.

Workflow (authority is never implicitly upgraded — every generated design is judged only by
deterministic HS checkers and physical build remains unverified until bench-tested):

  1. ``scope_prompt``: detect domains, extract explicit numeric constraints (separating prompt-stated
     from defaulted values), and query ``hs_junk_lookup`` for salvage-first donor candidates.
  2. ``scaffold_job``: write ``job_spec.json``, ``brief.md``, and a real executable ``acceptance.py``
     composed from HS's deterministic modules (``buildability_gate``, ``clamshell_hinge``, ``ngspice``,
     ``step_fit``, BOM/salvage rules), then run ``verify_suite_catches_faults`` to prove the suite
     passes a reference candidate and rejects planted faults before any designer runs.
  3. ``run_orchestrated_job``: drive ``machine_agent_loop.run_agent_loop`` (with live ``hs_tool``
     access to HS's engineering toolbelt and optional adversarial ``ask_judge``), followed by a final
     ``buildability_gate.audit_design`` pass.
"""
from __future__ import annotations

import json
import math
import os
import pprint
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any, Callable

from . import asked_for, bounded_process, buildability_gate, engineering_toolbelt as tb, form_check, function_checks, price_clerk, splice_lines
from .state_paths import repo_root


# The directory hardware_splicer is imported from; generated suites fall back to it, never to a guessed checkout.
_PACKAGE_DIR = Path(__file__).resolve().parent
_IMPORT_ROOT = _PACKAGE_DIR.parent
SCHEMA = "hardware_splicer.prompt_to_job.v1"

_DOMAIN_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("power_battery", re.compile(r"\b(battery|lipo|18650|usb[- ]?c|pd\b|charger|boost|buck|5\s*v|12\s*v|24\s*v|power|ups)\b", re.I)),
    ("thermal", re.compile(r"\b(heat|thermal|cool|fan|blower|heatsink|throttl|\d+\s*°?\s*c\b|ambient)\b", re.I)),
    ("clamshell_hinge", re.compile(r"\b(clamshell|foldable|fold(?:ing)?\s+(?:phone|handheld)|hinge|3ds|flip|lid)\b", re.I)),
    ("mcad_enclosure", re.compile(r"\b(enclosure|case|shell|housing|3d[- ]?print|cad|step|stl|pocket|handheld|clamshell|frame|mount)\b", re.I)),
    ("ecad_pcb", re.compile(r"\b(pcb|carrier|board|kicad|schematic|gerber|mcu|rp2040|esp32|stm32|cm5)\b", re.I)),
    ("mcu_rp2040", re.compile(r"\b(rp2040|gp2040|pico)\b", re.I)),
    ("cm5_carrier", re.compile(r"\b(cm5|compute\s+module\s*5)\b", re.I)),
    ("audio_stereo", re.compile(r"\b(speaker|stereo|audio|headphone|dac|i2s|max98357|pcm5102)\b", re.I)),
    ("plc_st", re.compile(r"\b(plc|delta|as218|dvp|ispsoft|structured\s*text|iec\s*61131|hmi)\b", re.I)),
    ("industrial_panel", re.compile(r"\b(panel|contactor|breaker|220\s*v|380\s*v|three[- ]?phase|e[- ]?stop|pump|heater|motor)\b", re.I)),
)

_JUNK_CAPABILITY_RULES: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("battery_pack", re.compile(r"\b(battery|lipo|18650|portable|handheld|ups)\b", re.I)),
    ("charger_5v", re.compile(r"\b(usb[- ]?c|charger|5\s*v|handheld|sensor|esp32|rp2040)\b", re.I)),
    ("display", re.compile(r"\b(display|screen|lcd|oled|touch|handheld|clamshell|hmi)\b", re.I)),
    ("cooling_blower", re.compile(r"\b(fan|blower|cool|thermal|heat|cm5|reflow|cabinet)\b", re.I)),
    ("speaker_mic", re.compile(r"\b(speaker|audio|stereo|sound|voice)\b", re.I)),
    ("linux_host", re.compile(r"\b(linux|cm5|raspberry|homelab|server|edge)\b", re.I)),
    ("wifi_compute", re.compile(r"\b(wifi|wi-fi|esp32|iot|sensor\s+node|wireless)\b", re.I)),
    ("stepper_linear", re.compile(r"\b(stepper|gantry|plotter|cnc|3d[- ]?print|linear|axis|rail|slides?|sliding|shuttles?|carriage)\b", re.I)),
    ("dc_motor_axis", re.compile(r"\b(slides?|sliding|shuttles?|carriage|curtain)\b", re.I)),
    ("drive_motors", re.compile(r"\b(motor|rover|robot|wheel|drive)\b", re.I)),
    # a lab bench, a solar panel, a panel-mounted button and a label printer need no such supply
    ("high_current_dc_12v", re.compile(r"\b(12\s*v|psu|bench\s+(?:power\s+)?supply|cabinet)\b", re.I)),
    ("high_current_dc_24v", re.compile(r"\b(24\s*v|industrial|plc|(?:control|electrical|relay)\s+panel|3[- ]?d[- ]?printer)\b", re.I)),
    ("pump", re.compile(r"\b(pump|water|pressure|irrigation|fluid)\b", re.I)),
    ("camera", re.compile(r"\b(camera|vision|inspect|nozzle)\b", re.I)),
    # Heated-water and level-control jobs (18 Dec 2026): appliance donors give these.
    ("heater_element", re.compile(r"\b(heater|heating|heat\s+(?:the|it|water)|warm[- ]water|kettle|boil\w*|bath|soak\w*)\b", re.I)),
    ("thermal_cutoff", re.compile(r"\b(heater|kettle|over[- ]?heat\w*|dry[- ]fire|runs?\s+dry|cut\s+the\s+heater)\b", re.I)),
    ("level_switch", re.compile(r"\b(level|overflows?|runs?\s+low|float|tub|tank|reservoir)\b", re.I)),
    # "fill" alone is not water ("fill pouches"); a valve, a top-off, a refill or a drain is.
    ("solenoid_valve", re.compile(r"\b(valves?|top(?:ping)?\s+(?:it\s+)?off|refill\w*|drain\w*)\b", re.I)),
    ("humidity_sensor", re.compile(r"\b(humid\w*|dehumid\w*|mist\w*)\b", re.I)),
    ("worm_gear_motor_12v", re.compile(r"\b(wiper|power[- ]window|worm[- ]?gear\w*|gear(?:ed)?[- ]?motors?)\b", re.I)),
    ("aluminum_frame", re.compile(r"\b(frame|extrusion|gantry|cnc|plotter|rack)\b", re.I)),
)


# A number as a client writes it: "2,000", "1,200.5" or "36". The look-behind stops "2,000" matching as "000".
_NUM = r"(?<![\d.,])(\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+(?:\.\d+)?)"
# Words that make a power figure the client's ceiling, not a description of the load.
_CEILING = (r"(?:no\s+more\s+than|not\s+(?:to\s+)?exceed(?:ing)?|below|under|less\s+than|at\s+most|max(?:imum)?|"
            r"up\s+to|within|limited\s+to|capped\s+at)")


# Outer dimensions as clients write them: "400 x 300 x 250 mm", "400×300×250mm" or "400 by 300 by 250 mm".
# Also inches ("24 inches by 18 inches by 20 inches") and a label on each side ("45 cm long, 30 cm wide, and 28 cm tall").
_LEN_UNITS = {"mm": 1.0, "cm": 10.0, "inches": 25.4, "inch": 25.4, "in": 25.4}
_LEN = r"(?:mm|cm|inch(?:es)?|in)"
_SIDE = r"(?:\s*(?:long|wide|deep|tall|high|length|width|depth|height))?"
_BY = r"\s*(?:[x×*]|by|,\s*and|,|and)\s*"
_DIMS = (_NUM + r"\s*(?:" + _LEN + r"\b)?" + _SIDE + _BY + _NUM + r"\s*(?:" + _LEN + r"\b)?" + _SIDE + _BY + _NUM
         + r"\s*(" + _LEN + r")\b")


# Words that say the client has a device to strip ("we have a scrapped car wiper motor on the shelf").
_OWNED = re.compile(r"\b(have|has|own|owns|got|spare|broken|dead|old|scrapped|busted|retired|lying|shelf|junk|leftover)\b", re.I)


SELF_CHECK_S = 300  # one small CAD step takes 2 s on a free machine and over 30 s on a busy one; a build must not die of that


def _named_donors(text: str) -> list[str]:
    """Catalogued donor devices the client names in a sentence that says they have one (18 Dec 2026).

    A device is named by the first two words of its catalogue id ("car wiper", "flatbed scanner", "washing machine").
    """
    from . import device_names, junk_catalogue

    found = [d["donor"] for d in device_names.named_in(text) if d["donor"]]
    for sentence in re.split(r"(?<=[.!?])\s+", text):
        if not _OWNED.search(sentence):
            continue
        for d in junk_catalogue.catalogue().get("devices") or []:
            words = str(d.get("id") or "").split("-")[:2]
            if len(words) == 2 and re.search(r"\b" + r"[ -]".join(map(re.escape, words)) + r"s?\b", sentence, re.I):
                if d["id"] not in found:
                    found.append(d["id"])
    return found


def _num(text: str) -> float:
    return float(text.replace(",", ""))


# Units are read case-sensitively ("5 a day" is not 5 A, a "5G modem" weighs nothing); a lowercase "w" counts unless
# it starts a dimension ("120 w x 80 d").
_W_UNITS = {"kW": 1000.0, "W": 1.0, "w": 1.0, "mW": 0.001}
_A_UNITS = {"mA": 0.001, "A": 1.0, "amps": 1.0, "amp": 1.0}
_G_UNITS = {"kg": 1000.0, "Kg": 1000.0, "KG": 1000.0, "kilograms": 1000.0, "kilogram": 1000.0, "g": 1.0, "grams": 1.0, "gram": 1.0,
            "lb": 453.6, "lbs": 453.6, "pounds": 453.6, "pound": 453.6, "台斤": 600.0, "catties": 600.0, "catty": 600.0}


def _unit_re(units: dict[str, float]) -> str:
    return "(" + "|".join(sorted(map(re.escape, units), key=len, reverse=True)) + r")(?![A-Za-z])(?!\s*[x×])"


# "My phone weighs about 200 g" tells what the person's own thing weighs, and sets no limit for the new one (26 Dec 2026: a slider of 3.7 kg failed over it).
_MINE_WEIGHS = re.compile(r"\b(?:my|our)\s+(?:[\w-]+\s+){1,4}weighs\s+(?:(?:about|around|roughly|some|nearly|almost)\s+)?$", re.I)


def _figures(prompt: str, units: dict[str, float], *, ceiling: bool) -> list[float]:
    """Every figure in these units; with ``ceiling``, only those the client caps: "no more than 15 W",
    "max: 15 W", "<= 15 W" or "15 W max"."""
    unit = _unit_re(units)
    if ceiling:
        pats = [r"(?i:" + _CEILING + r")(?:\s*[:=]\s*|\s+of\s+|\s+)" + _NUM + r"\s*" + unit,
                r"(?:<=|≤|<)\s*" + _NUM + r"\s*" + unit,
                _NUM + r"\s*" + unit + r"\s*(?i:max(?:imum)?|limit|cap)\b",
                r"(?i:\b(?:limit|cap|ceiling)\s+(?:of|is|at)\s+)" + _NUM + r"\s*" + unit]
    else:
        pats = [_NUM + r"\s*" + unit]
    return [_num(m.group(1)) * units[m.group(2)] for pat in pats for m in re.finditer(pat, prompt)]


def _slug(text: str) -> str:
    s = re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")
    return (s[:42].rstrip("-") or "hs-job")


def _money(prompt: str, currency: str) -> float | None:
    """The amount the client will spend in this currency. A price per unit ("US$ 2.40 per kg", "NT$35 each") is what
    something else costs, not a budget; an amount in a sentence that says budget wins over one that does not."""
    found = []
    for m in re.finditer(currency + _NUM + r"(\s?k\b)?", prompt, re.I):  # "NT$9k" is nine thousand
        if re.match(r"\s*(?:per\b|each\b|a\s+(?:kg|kilo|catty|piece|bag|unit|day|month)\b|/)", prompt[m.end():], re.I):
            continue
        sentence = prompt[:m.start()].rsplit(".", 1)[-1] + prompt[m.end():].split(".", 1)[0]
        found.append((not re.search(r"\b(budget|spend|afford|pay)\b", sentence, re.I),
                      _num(m.group(1)) * (1000.0 if m.group(2) else 1.0)))
    return min(found, key=lambda f: f[0])[1] if found else None


# A side named before its figure ("height 190 mm, width 240 mm, depth 210 mm"), and a footprint with a height
# ("Footprint is 52 cm by 34 cm, height 16 cm").
_SIDE_FIRST = r"(?:length|width|depth|height)\s*(?:of|is|:)?\s*" + _NUM + r"\s*(" + _LEN + r")\b"
_LABELLED = _SIDE_FIRST + _BY + _SIDE_FIRST + _BY + _SIDE_FIRST
_FOOTPRINT = (_NUM + r"\s*(?:" + _LEN + r"\b)?\s*(?:[x×*]|by)\s*" + _NUM + r"\s*(" + _LEN + r")\b[\s,;]*(?:and\s+)?"
              r"(?:(?:height|tall|high)\s*(?:of|is|:)?\s*" + _NUM + r"\s*(" + _LEN + r")\b"
              r"|" + _NUM + r"\s*(" + _LEN + r")\s*(?:tall|high)\b)")
# What the client says of a size that is not the new machine's limit, or of having no limit at all.
_NOT_THIS_MACHINE = re.compile(r"\b(old|previous|existing|current|last)\b[^.]*\b(took\s+up|takes\s+up|was|is|measures?d?)\s*$", re.I)
_NO_SIZE_LIMIT = re.compile(r"\bsize\s+(?:really\s+|honestly\s+)?(?:does\s+not|doesn't|will\s+not|won't)\s+matter\b"
                            r"|\bno\s+(?:outer\s+|strict\s+)?size\s+(?:limit|cap|restriction)\b"
                            r"|\b(?:not|n't)\s+have\s+any\s+size\s+(?:limit|cap|restriction)\b", re.I)


def _outer_size(prompt: str) -> list[float] | None:
    """The outer size limit in mm, largest first, or None when the client gave none. A size the request gives for an
    old machine is not the limit, and "size does not matter" means there is none whatever else is measured."""
    if _NO_SIZE_LIMIT.search(prompt):
        return None

    def mm(pairs: list[tuple[str, str]]) -> list[float]:
        return sorted([round(_num(v) * _LEN_UNITS[u.lower()], 1) for v, u in pairs], reverse=True)

    for m in re.finditer(_LABELLED, prompt, re.I):
        g = m.groups()
        return mm([(g[0], g[1]), (g[2], g[3]), (g[4], g[5])])
    for m in re.finditer(_DIMS, prompt, re.I):
        if _NOT_THIS_MACHINE.search(prompt[:m.start()].rsplit(".", 1)[-1]):
            continue
        return mm([(m.group(i), m.group(4)) for i in (1, 2, 3)])
    for m in re.finditer(_FOOTPRINT, prompt, re.I):
        g = m.groups()
        height = (g[3], g[4]) if g[3] else (g[5], g[6])
        return mm([(g[0], g[2]), (g[1], g[2]), height])
    return None


# What a limit reads as when the client set none: anything one person builds on a bench is inside it.
_NO_LIMIT_DIMS_MM = (1500.0, 1500.0, 1500.0)
_NO_LIMIT_MASS_G = 50000.0


# "no mains wiring inside" is no wall outlet
_NO_MAINS = re.compile(r"\b(?:no|without|avoid\w*|not?\s+(?:any|use|using|want))\s+(?:any\s+|the\s+|live\s+)?mains\b", re.I)
# "it takes 12 V from an old laptop adapter": what the machine itself runs from; "charged from an adapter" is a battery machine
_FROM_ADAPTER = re.compile(r"\b(?:takes?|runs?|running|powered|fed|supplied|works?|operates?|gets?|draws?)\b(?:(?!charg|batter)[^.;]){0,40}?\b(?:from|off|by|on|with|via|through)\b"
                           r"(?:(?!charg|batter)[^.;]){0,40}?\b(?:adapt[eo]rs?|power\s+(?:brick|supply)|wall\s+wart)\b", re.I)
# The battery of the thing it runs or tests, or one it does without: "runs a phone without its battery", "at the battery connector". On 24 Dec 2026 such a box was held to
# two hours of battery, and its designer passed by writing in 120 Wh that did not exist.
_NOT_ITS_BATTERY = re.compile(r"\b(?:without|instead\s+of|in\s+place\s+of|replac\w+|no|not)\s+(?:(?:its|the|a|an|any|own)\s+){0,2}batter(?:y|ies)\b"
                              r"|\bbatter(?:y|ies)[ -]+(?:connectors?|plugs?|sockets?|contacts?|pins?|terminals?|leads?|eliminators?)\b", re.I)
_OWN_BATTERY = re.compile(r"\b(?:portable|handheld|cordless|rechargeable|ups|back-?up|power\s+(?:cuts?|failures?|outages?)|outages?|(?:its|built-in|internal|own)\s+batter(?:y|ies))\b", re.I)


def _extract_constraints(
    prompt: str,
    domains: list[str],
    budget_ntd: float | None = None,
    budget_usd: float | None = None,
) -> dict[str, Any]:
    """Deterministically parse numeric constraints from prompt text; mark defaulted values explicitly."""
    c: dict[str, Any] = {}

    if budget_ntd is not None:
        c["budget_ntd"] = {"value": float(budget_ntd), "source": "argument"}
    elif (v := _money(prompt, r"(?:NT\s*\$\s*|TWD\s*)")) is not None:
        c["budget_ntd"] = {"value": v, "source": "prompt"}

    if budget_usd is not None:
        c["budget_usd"] = {"value": float(budget_usd), "source": "argument"}
    elif (v := _money(prompt, r"(?:US\s*\$|(?<![A-Za-z])(?<!NT )\$)\s*")) is not None:  # NT$ is not US$
        c["budget_usd"] = {"value": v, "source": "prompt"}

    # A machine on a wall outlet: the client's limit is the circuit (volts x its amps), and the low-voltage rail the
    # controller runs on is the designer's choice, so a mains figure is never read as that rail (18 Dec 2026).
    mains = re.search(r"\b(100|110|115|120|220|230|240)\s*V(?:\s*AC)?\b", prompt)
    if mains:
        c["mains_v"] = {"value": float(mains.group(1)), "source": "prompt"}
    elif re.search(r"\b(wall\s+(?:outlet|socket|plug)|mains)\b", _NO_MAINS.sub(" ", prompt), re.I):
        c["mains_v"] = {"value": 110.0, "source": "default (Taiwan mains)"}
    circuit_a = [_num(m.group(1)) for m in re.finditer(
        _NUM + r"\s*(?:A|amps?)\b(?:\s+[a-z]+){0,2}\s+(?:circuit|breaker|outlet|socket)", prompt)]
    # "the circuit breaker on that side is only 10 A": the breaker named first, its amps later in the same clause
    circuit_a += [_num(m.group(1)) for m in re.finditer(
        r"\b(?:breaker|fuse)\b[^.;,]{0,40}?" + _NUM + r"\s*(?:A|amps?)\b", prompt)]

    # Supply rail voltage & load power
    if m := re.search(r"\b(3\.3|5|12|24|48)\s*V\b", prompt, re.I):
        v_nom = float(m.group(1))
        c["rail_v"] = {"value": v_nom, "source": "prompt"}
    elif "power_battery" in domains:
        c["rail_v"] = {"value": 5.0, "source": "default"}

    # A figure the client caps ("no more than 60 W") is the one that counts, not the first wattage mentioned.
    # Several capped figures: the tightest is the client's limit ("a brick rated up to 65 W; the box no more than
    # 15 W" caps at 15 W).
    watt_caps = _figures(prompt, _W_UNITS, ceiling=True)
    watt_cap = min(watt_caps) if watt_caps else None
    watts = watt_cap if watt_cap is not None else next(iter(_figures(prompt, _W_UNITS, ceiling=False)), None)
    amp_caps = _figures(prompt, _A_UNITS, ceiling=True)
    amp_cap = min(amp_caps) if amp_caps else None
    amps = amp_cap if amp_cap is not None else next(iter(_figures(prompt, _A_UNITS, ceiling=False)), None)
    if "mains_v" in c and circuit_a:
        # The circuit's amps bound the whole machine at the wall, not the controller's rail.
        circuit_w = round(min(circuit_a) * c["mains_v"]["value"], 2)
        c["max_load_w"] = {"value": circuit_w, "source": "prompt (circuit amps x mains volts)"}
        if amps is not None and amps in circuit_a:
            amps = None
        if amp_cap is not None and amp_cap in circuit_a:
            amp_cap = None
    if "mains_v" in c and c.get("rail_v", {}).get("source") != "prompt" and amp_cap is not None:
        # the only rail is HS's own default, so the client's amps are at the wall
        # "keep draw under 8 A" on a wall outlet with no low-voltage rail named limits the machine at the wall.
        wall_w = round(amp_cap * c["mains_v"]["value"], 2)
        if "max_load_w" not in c or wall_w < c["max_load_w"]["value"]:
            c["max_load_w"] = {"value": wall_w, "source": "prompt (amp limit x mains volts)"}
        amps = amp_cap = None
    if amps is not None:
        c["load_a"] = {"value": amps, "source": "prompt"}
    elif watts is not None and "rail_v" in c:
        c["load_a"] = {"value": round(watts / c["rail_v"]["value"], 3), "source": "derived"}
    elif "power_battery" in domains:
        c["load_a"] = {"value": 1.0, "source": "default"}

    if watts is not None:
        c["load_w"] = {"value": watts, "source": "prompt"}
        if watt_cap is not None and ("max_load_w" not in c or watt_cap < c["max_load_w"]["value"]):
            c["max_load_w"] = {"value": watt_cap, "source": "prompt"}
    elif "rail_v" in c and "load_a" in c:
        c["load_w"] = {"value": round(c["rail_v"]["value"] * c["load_a"]["value"], 2), "source": "derived"}
    if amp_cap is not None and "rail_v" in c:  # "a 24 V adapter limited to 1.5 A" caps the power as a wattage does
        cap = round(amp_cap * c["rail_v"]["value"], 2)
        if "max_load_w" not in c or cap < c["max_load_w"]["value"]:
            c["max_load_w"] = {"value": cap, "source": "prompt (current limit x rail)"}

    fed = _NOT_ITS_BATTERY.sub(" ", prompt)
    adapter = bool(_FROM_ADAPTER.search(fed)) and not _OWN_BATTERY.search(fed)
    battery = re.search(r"\b(battery|batteries|lipo|18650|portable|handheld|ups|cordless)\b", fed, re.I)
    sunless = re.search(_NUM + r"\s*(?:(?:cloudy|overcast|rainy|sunless|grey|gray|dark)\s+days?|days?\s+(?:of\s+)?"
                        r"(?:cloud|rain|overcast)|days?\s+(?:without|with\s+no)\s+(?:sun|sunlight|charging))", prompt, re.I)
    if sunless and "mains_v" not in c:
        # "survive 4 cloudy days" is how long the battery alone must carry the load; a feed's "25 seconds" or a pump's
        # "2 hours a day" is not.
        c["min_runtime_h"] = {"value": _num(sunless.group(1)) * 24.0, "source": "prompt (sunless days x 24 h)"}
    elif (m := re.search(_NUM + r"\s*(?:hours?|hrs?|h\b)", prompt, re.I)) and "mains_v" in c and not battery:
        # On mains, "for 6 hours" is how long the job runs, not a battery's runtime.
        c["run_h"] = {"value": _num(m.group(1)), "source": "prompt"}
    elif m and adapter and not battery:
        c["run_h"] = {"value": _num(m.group(1)), "source": "prompt"}
    elif m:
        c["min_runtime_h"] = {"value": _num(m.group(1)), "source": "prompt"}
    elif "power_battery" in domains and battery and not adapter:  # a battery it tests or charges is not the one it runs from
        c["min_runtime_h"] = {"value": 2.0, "source": "default"}
    if "power_battery" in domains and adapter and "min_runtime_h" not in c:  # what fits such a supply is its watts, and what the machine takes at the moment it starts
        c["supply"] = {"value": "adapter", "source": "prompt"}

    if dims := _outer_size(prompt):
        c["max_dims_mm"] = {"value": dims, "source": "prompt"}
    elif "mcad_enclosure" in domains and re.search(
            r"\b(enclosure|case|shell|housing|3d[- ]?print\w*|cad|stl|pocket[- ]?sized?|pocketable|handheld|clamshell)\b",
            asked_for.wanted(prompt), re.I):
        # The pocket-sized default is for a thing the client calls an enclosure or a handheld, not for any machine
        # whose request says "one step" or "12-pocket tray".
        c["max_dims_mm"] = {"value": [165.0, 95.0, 35.0], "source": "default"}
    elif "mcad_enclosure" in domains:
        # Only a weight was given: a size the client never asked for is not held against the design.
        c["max_dims_mm"] = {"value": list(_NO_LIMIT_DIMS_MM), "source": "none (the client gave no size)"}

    mass_caps = _figures(prompt, _G_UNITS, ceiling=True)
    # Without a capped figure, the first mass counts unless it is material the machine handles ("500 g of rolls",
    # "1.5 kg per run"); "no weight cap" means none.
    loose = [_num(m.group(1)) * _G_UNITS[m.group(2)] for m in re.finditer(_NUM + r"\s*" + _unit_re(_G_UNITS), prompt)
             if not re.match(r"\s+(?:of|per|each|a\s+(?:run|batch|load|day|bag|pouch))\b", prompt[m.end():], re.I) and not _MINE_WEIGHS.search(prompt[:m.start()])]
    no_cap = re.search(r"\bno\s+(?:strict\s+)?(?:(?:size\s+or\s+)?weight|mass)\s+(?:cap|limit|box)\b", prompt, re.I)
    if no_cap and not mass_caps:
        c["max_mass_g"] = {"value": _NO_LIMIT_MASS_G, "source": "none (the client set no weight limit)"}
    elif mass := (min(mass_caps) if mass_caps else next(iter(loose), None)):
        c["max_mass_g"] = {"value": round(mass, 1), "source": "prompt"}
    elif "mcad_enclosure" in domains:  # as for the size: only a thing the client calls a case or a handheld is held to a figure nobody gave
        light = c["max_dims_mm"]["source"] != "none (the client gave no size)"
        c["max_mass_g"] = {"value": 500.0, "source": "default"} if light else {"value": _NO_LIMIT_MASS_G, "source": "none (the client gave no weight)"}

    # The first temperature that is not a setpoint the machine must reach ("hold 48 C", "plus or minus 1.5 C",
    # "reads 0 C") is the room's.
    for m in re.finditer(_NUM + r"\s*°?\s*C\b", prompt):
        # "the shed gets up to 38 C in summer", "ambient heat up to 45 C", "outdoors in full sun up to 38 C"
        lead = prompt[max(0, m.start() - 60):m.start()].rsplit(".", 1)[-1]
        tail = prompt[m.end():m.end() + 30].split(".", 1)[0]
        if (re.search(r"(?i)\b(ambient|room|shed|shop|kitchen|garage|greenhouse|outdoors?|outside|weather|sun|summer)\b"
                      r"[^;]*\b(up\s+to|reach(?:es)?|gets?(?:\s+(?:up\s+)?to)?|hits?|at|of)\s*$", lead)
                or re.search(r"(?i)\bambient\b[^;]*$", lead)
                or re.match(r"(?i)\s+(?:in\s+(?:the\s+)?summer|ambient|outside|outdoors)\b", tail)):
            val = _num(m.group(1))
            if 15.0 <= val <= 60.0:
                c["ambient_c"] = {"value": val, "source": "prompt"}
                break
    for m in ([] if "ambient_c" in c else re.finditer(_NUM + r"\s*°?\s*C\b", prompt)):
        before = prompt[max(0, m.start() - 28):m.start()]
        if re.search(r"(?i)\b(hold|keep|maintain|setpoint|target|heat(?:ed|s)?(?:\s+\w+)?\s+to|warm(?:ed)?\s+to|"
                     r"plus\s+or\s+minus|within|reads?|below|above|between|hits?|reach(?:es)?|drops?\s+to|falls?\s+to|"
                     r"pass(?:es|ing)?|exceed(?:s|ing)?|over|until|(?:hotter|warmer|cooler|colder|higher|lower|more|less|greater)\s+than|under|past|"
                     r"rises?|(?:on|off|starts?|stops?|opens?|closes?|cuts?)(?:\s+\w+)?\s+at)\b[^.;]*$|±\s*$", before):
            continue
        val = _num(m.group(1))
        if 15.0 <= val <= 60.0:
            c["ambient_c"] = {"value": val, "source": "prompt"}
            break
    if "thermal" in domains and "ambient_c" not in c:
        c["ambient_c"] = {"value": 35.0, "source": "default"}
    if "thermal" in domains:
        c["max_temp_c"] = {"value": 85.0, "source": "default"}

    if "clamshell_hinge" in domains:
        m = re.search(r"(\d{3})\s*(?:deg|°)", prompt, re.I)
        c["min_open_deg"] = {"value": float(m.group(1)) if m else 150.0, "source": "prompt" if m else "default"}

    return c


def scope_prompt(
    prompt: str,
    *,
    budget_ntd: float | None = None,
    budget_usd: float | None = None,
) -> dict[str, Any]:
    """Analyse a plain-English hardware goal into HS domains, constraints, salvage donors, and checks."""
    text = prompt.strip()
    if not text:
        raise ValueError("prompt must not be empty")

    # "a dead oven, it does not heat" says what is wrong with a thing they have, and nothing of the machine's own warmth
    domains = [name for name, pat in _DOMAIN_PATTERNS if pat.search(asked_for.wanted(text) if name == "thermal" else text)]
    if not domains:
        domains = ["power_battery", "mcad_enclosure"]
    # What is asked for is an object, whatever words describe it, unless it is itself a board or a program. "Surface mount" and
    # "step-down" do not make an object of a board.
    alone = asked_for.only(text)
    if alone:
        domains = [d for d in domains if d != "mcad_enclosure"]
    # A client who names outer dimensions or a mass limit expects them checked, whatever the thing is called.
    if "mcad_enclosure" not in domains and (
        re.search(_DIMS, text, re.I)
        or _figures(text, _G_UNITS, ceiling=False)
    ):
        domains.append("mcad_enclosure")
    said_so = "mcad_enclosure" in domains
    if not alone and not said_so:
        domains.append("mcad_enclosure")

    constraints = _extract_constraints(text, domains, budget_ntd=budget_ntd, budget_usd=budget_usd)
    if not alone and not said_so and constraints.get("max_mass_g", {}).get("source") == "default":
        # the 500 g default is for a thing the client calls a case or a handheld; a limit nobody set is not held against any other
        constraints["max_mass_g"] = {"value": _NO_LIMIT_MASS_G, "source": "none (the client gave no weight)"}

    # What the machine needs, not what the client has, lacks or works with: "I have no 3D printer" asks for no 24 V supply.
    needs = [cap for cap, pat in _JUNK_CAPABILITY_RULES if pat.search(asked_for.wanted(text))]
    owned = _named_donors(text)
    salvage_donors: list[dict[str, Any]] = []
    if needs or owned:
        env = tb.call("hs_junk_lookup", {"needs": needs[:6], **({"owned": owned} if owned else {})})
        res_data = env.get("result")
        if env.get("ok") and isinstance(res_data, dict):
            hits = res_data.get("donor_plan") or res_data.get("matches") or res_data.get("donors") or []
            for hit in hits[:5]:
                salvage_donors.append(hit)
            if not salvage_donors and env.get("summary"):
                salvage_donors.append({"summary": env["summary"], "needs": needs[:6]})

    checks = ["BOM sourcing (maker, part_number, price, URL) & salvage-first rationale"]
    if "budget_ntd" in constraints or "budget_usd" in constraints:
        checks.append("Strict BOM budget ceiling")
    if "power_battery" in domains:
        checks.append("ngspice power-path regulation (+/-5% rail tolerance) + SPICE fidelity classification")
        if "supply" in constraints:
            checks.append("The adapter carries the machine's steady draw and its peak at start-up")
        if "min_runtime_h" in constraints:
            checks.append(f"Battery usable-energy runtime >= {constraints['min_runtime_h']['value']} h")
    if "thermal" in domains:
        checks.append(
            f"Thermal envelope < {constraints['max_temp_c']['value']} C at {constraints['ambient_c']['value']} C ambient"
        )
    if "mcad_enclosure" in domains:
        checks.append("Enclosure dimensions, >= 1.5 mm print wall, mass ceiling, and step_fit 0-overlap / 0-loose check")
    if "clamshell_hinge" in domains:
        checks.append(f"clamshell_hinge swing >= {constraints['min_open_deg']['value']} deg & rolled FPC bend/slot check")
    if any(d in domains for d in ("ecad_pcb", "mcu_rp2040", "cm5_carrier")):
        checks.append("buildability_gate ECAD check (routed copper, 0 DRC/ERC/unconnected, MCU/CM5 boot & BOM coverage)")

    return {
        "schema": SCHEMA,
        "prompt": text,
        "slug": _slug(text),
        "domains": domains,
        "constraints": constraints,
        "salvage_needs": needs[:6],
        "salvage_donors": salvage_donors,
        "checks": checks,
        "recommended_tools": list(dict.fromkeys([
            "hs_prior_art_search",
            "hs_junk_lookup",
            "hs_what_can_i_build",
            "hs_route_economics",
            "hs_bom_check",
            "hs_bom_pricing_audit",
            "hs_price_parts",
            "hs_identify_part",
            "hs_salvage_fit",
            "hs_salvage_spec_check",
            "hs_buildability_gate",
            "hs_part_model",
            "hs_machine_model",
            "hs_assembly_quality",
            *(["hs_clamshell_case", "hs_fold_case", "hs_fold_deck", "hs_clamshell_hinge"] if "clamshell_hinge" in domains else []),
            *(["hs_adapter_bracket", "hs_step_fit", "hs_print_check", "hs_printed_part_check", "hs_fem_screen"]
              if "mcad_enclosure" in domains else []),
            *(["hs_energy_budget", "hs_battery_runtime", "hs_circuit_acceptance", "hs_harness_check"]
              if "power_battery" in domains else []),
            *(["hs_component_board", "hs_krt_route", "hs_route_copper", "hs_review_kicad_schematic", "hs_circuit_explain", "hs_plan_circuit",
               "hs_circuit_acceptance", "hs_check_board_parts", "hs_check_design_brief",
               "hs_lint_board_design", "hs_trace_current", "hs_harness_check"]
              if any(d in domains for d in ("ecad_pcb", "mcu_rp2040", "cm5_carrier")) else []),
            *(["hs_harness_check", "hs_firmware_compile", "hs_firmware_sim"]
              if any(d in domains for d in ("thermal", "industrial_panel")) else []),
        ])),
    }


PARTS_HOW = (
    "Follow Hardware Splicer's priority order: (1) salvage/adapt parts from discarded devices where safe and economical, "
    "(2) buy standard off-the-shelf modules when cheaper than custom builds, (3) build custom PCBs/CAD only where needed. "
    "A part the whole thing hangs on (a plug that fits one phone, the motor, the converter) must be a product somebody sells, with its page: HS calls no design finished while such a part is an estimate. Where the real one breaks the budget, "
    "take the real one, let the budget test fail, and say so in notes.md: a guessed price that fits is worth nothing to the client. "
    "Every BOM line must cite a real `maker`, `part_number`, price (`unit_price_ntd` or `unit_usd`), and in `source` the product's own page at a shop, or `donor:<device>` for salvaged parts. "
    "Take the link and the price from `hs_price_parts`: `{\"query\": \"...\"}` searches LCSC for electronic parts, and `\"shop\": \"ruten\"` or `\"pchome\"` searches those shops for anything else (Chinese words find more). "
    "HS opens every link: one that leads to no product, to another product, to another price (more than a quarter off), or only to a shop's front page or a search, fails, and the client buys from this list, so "
    "never write a link from memory. " + price_clerk.ASK + " Where you find no real product, and for a share of a pack or work made to order, put `\"price_basis\": \"estimate\"` and `\"estimate_why\"` (what the figure rests on) and leave `source` out: "
    "an estimate is allowed, and the client is told that it is one. "
    "Battery cells are never taken out, cut or soldered: a used battery serves as a whole closed pack, through its own contacts and its own protection, or a new one is bought. For salvaged BOM lines (`\"origin\": \"salvaged\"`), specify `\"donor\"` (device ID from `data/junk_devices.json`), "
    "`\"provides\"` (the donor's `provides[].key`), and `\"requires\"` (a dict of relied-on ratings, e.g. "
    "`{\"v_out\": 24, \"i_out_a\": 10}`, mandatory for power/motion/thermal parts and checked against the worst end of "
    "the donor's expected range). Include each salvaged donor's `first_tests` IDs (e.g. `FT-...`) in "
    "`design/test_procedure.md`, but not those that `first_tests_of` gives only to parts you do not take. "
    "A donor you choose at pickup can be narrowed with `\"select\": {param: [lo, hi]}` (e.g. a 220 V unit); "
    "checks then use the narrowed range and its `PICKUP-<part>-<param>` check must appear in the test procedure. "
    "If no salvaged part is used, set `salvage_rejected_because` in `design/machine.json`. "
    "Mechanical salvage must declare `salvage_interfaces`: {part_number: [interface, ...]}, each interface naming `mates_with` (the BOM "
    "part that engages it); a tapped feature (e.g. nema17.face_mount_m3, Ender extrusion end bores) also names its screw thread "
    "(`\"fastener\": \"M3\"`) and a BOM line must supply those screws; see docs/SALVAGE_FIT.md. List each salvaged part on its own line, and salvage only "
    "parts the brief needs. A bought part of a kind a catalogued donor provides needs `why_not_salvaged` (the "
    "reason no donor was used). "
    "Prefer a registered name from data/donor_geometry.json: e.g. "
    '{"part_key":"aluminum_frame","interface":"extrusion2020.center_bore","mates_with":"<M5 screw line>","fastener":"M5","mate":{"diameter_mm":3,"length_mm":5,"required_clearance_mm":0.2,"insertion_travel_mm":5}}. '
    "Match part_key to the BOM provides key, select a model-specific variant, and supply the actual mate diameter "
    "(and engagement length, radial clearance and insertion travel if different from the registered defaults). "
    "On a tapped feature the gauge is only a placement pin that must clear the threads: give the registered pin's "
    "diameter (3 mm for the M5 bore above), never the screw's own; `fastener` and the screw's BOM line name the screw. "
    "For a named mounting pattern the catalogue supplies all nominal hole centres; confirm the mate has that pitch. "
    "Do not infer thread fit, precision bearing fit, or whole-assembly clearance from these axial gauges. "
    "Where HS has no registered interface for the part (a toy's gear motor, a fan, a wiper motor), do not invent one: leave it out of "
    "`salvage_interfaces` and give its line `measure`: [{what, unit, assumed, works_from, works_to, how}, ...], at least one of them in mm, "
    "design for the whole range, and put those measurements first in `design/test_procedure.md`. With neither, it is a blocking HOLD.")


def _render_brief(scope: dict[str, Any], title: str) -> str:
    c = scope["constraints"]
    lines = [
        f"# Job: {title}",
        "",
        f"Owner request: {scope['prompt']}",
        "",
        "## Strategy (Salvage First)",
        PARTS_HOW,
        "",
    ]
    if scope["salvage_donors"]:
        lines.append("Suggested salvage donors from `hs_junk_lookup` (showing `provides` keys & ranges):")
        for d in scope["salvage_donors"][:4]:
            if isinstance(d, dict) and (d.get("device") or d.get("donor")):
                did = d.get("device") or d.get("donor")
                prov = d.get("provides")
                if isinstance(prov, list) and prov and isinstance(prov[0], dict):
                    p_desc = "; ".join(
                        f"`{p['key']}` ({p.get('kind', '?')}: {json.dumps(p.get('params') or {})})"
                        for p in prov
                    )
                    lines.append(f"- **{did}**: provides {p_desc}")
                else:
                    lines.append(f"- **{did}**: {', '.join(prov or d.get('covers') or d.get('matched') or [])}")
                if inside := splice_lines.in_a_line(did):
                    lines.append(f"  {inside}")
            else:
                lines.append(f"- {json.dumps(d, ensure_ascii=False)[:180]}")
        lines.append("")

    lines.append("## Verifiable Requirements (checked by `acceptance.py`)")
    idx = 1
    if "budget_ntd" in c:
        lines.append(f"{idx}. **Budget:** Total BOM cost <= NT${c['budget_ntd']['value']:,.0f} ({c['budget_ntd']['source']}). "
                     "Salvage build time (2 h per donor device stripped, 0.5 h per salvaged line first-tested) is reported.")
        idx += 1
    if "budget_usd" in c:
        lines.append(f"{idx}. **Budget:** Total BOM cost <= US${c['budget_usd']['value']:,.2f} ({c['budget_usd']['source']}). "
                     "Salvage build time (2 h per donor device stripped, 0.5 h per salvaged line first-tested) is reported.")
        idx += 1
    if "mains_v" in c:
        lines.append(f"{idx}. **Mains supply:** the machine plugs into a {c['mains_v']['value']:g} V AC wall outlet. "
                     "`power_budget` figures are the whole draw at the wall, heater and pumps included. The controller's "
                     "low-voltage rail is the one the power-path deck and the thermal check cover: the thermal check is "
                     "the electronics' own dissipation, not the load they switch.")
        idx += 1
    if "max_load_w" in c:
        lines.append(f"{idx}. **Power limit:** `power_budget.sustained_load_w` in `machine.json`, above 0 and at most "
                     f"{c['max_load_w']['value']:g} W (the client's limit); `peak_load_w`, if given, also within it.")
        idx += 1
    if "power_battery" in scope["domains"]:
        v_nom = c["rail_v"]["value"]
        lines.append(
            f"{idx}. **Power Path (`electrical/power_path.cir`):** ngspice simulation proving main rail stays within "
            f"{v_nom * 0.95:.2f} V .. {v_nom * 1.05:.2f} V (nominal {v_nom:g} V, load {c.get('load_w', {}).get('value', 5.0):g} W). "
            "Export `.measure tran vout_min MIN ...` and `.measure tran vout_max MAX ...`."
        )
        idx += 1
        if "min_runtime_h" in c:
            lines.append(
                f"{idx}. **Battery Runtime:** `power_budget` in `machine.json` gives runtime >= "
                f"{c['min_runtime_h']['value']:g} h (`usable_energy_wh * boost_efficiency / sustained_load_w`)."
            )
            idx += 1
            lines.append(f"{idx}. **The battery itself:** the energy in `power_budget` is that of a battery in the parts list, whose line says its capacity (mAh and V, or Wh). A figure that no line of the list backs fails.")
            idx += 1
        if "supply" in c:
            lines.append(f"{idx}. **The adapter carries it:** this runs from an adapter, so nothing is asked of a battery. `power_budget` gives `sustained_load_w` and `peak_load_w`, the most it draws, the moment it is "
                         "switched on included, with `basis`: how you got both. The adapter's line gives its volts and amps (`measure` where it is the client's own), and they must carry the peak.")
            idx += 1
    if "thermal" in scope["domains"]:
        lines.append(
            f"{idx}. **Thermal:** At {c['ambient_c']['value']:g} C ambient, `ambient_c + sustained_power_w * effective_r_th_ja_k_per_w` "
            f"< {c['max_temp_c']['value']:g} C."
        )
        idx += 1
    if "mcad_enclosure" in scope["domains"]:
        d = c["max_dims_mm"]["value"]
        lines.append(
            f"{idx}. **Enclosure & Fit:** In `machine.json` `enclosure`: `closed_dimensions_mm` "
            f"`{{\"w\", \"d\", \"h\"}}` within {d[0]:g} x {d[1]:g} x {d[2]:g} mm, `min_wall_thickness_mm` >= 1.5, "
            f"`total_mass_g` <= {c['max_mass_g']['value']:g}. Any `*assembly*.step` must pass `step_fit` with 0 overlaps and 0 loose parts."
        )
        idx += 1
    if "clamshell_hinge" in scope["domains"]:
        lines.append(
            f"{idx}. **Clamshell Hinge:** `hinge.spec` in `machine.json` is a side view of the closed halves, x from the front edge (0) to the back edge where the hinge is, y up, so `axis` has the largest x; it passes `clamshell_hinge` from 0 to >= "
            f"{c['min_open_deg']['value']:g} deg with 0 overlap and valid rolling-loop FPC bend radius (a two-axis hinge with no cable across it is judged on its swing). "
            "For a foldable phone, or anything the size of two phones with no controls of its own, `hs_fold_case` makes the slim shells and the "
            "two-axis hinge to print, and `hs_fold_deck` joins the phones themselves with bent brackets when nothing is to be printed (`opened: false` leaves them shut, in bought cases); for one with physical controls (buttons, a D-pad, sticks), `hs_clamshell_case` makes the whole printed case. All three work from the two "
            "devices' measurements and return this spec as `hinge`; copy their files to `design/mechanical/`."
        )
        idx += 1
    if any(d in scope["domains"] for d in ("ecad_pcb", "mcu_rp2040", "cm5_carrier")):
        lines.append(
            f"{idx}. **ECAD Buildability:** Any `.kicad_pcb` / `.kicad_sch` under `design/electrical/` passes "
            "`buildability_gate` (routed copper segments, 0 DRC/ERC/unconnected, MCU/CM5 boot & BOM-to-schematic coverage)."
        )
        idx += 1

    lines.append(
        f"{idx}. **The 3D model:** `design/cad/assembly.step` shows the whole machine in use, with what it acts on (the tank, the curtain, the tray). Build it with `hs_machine_model`; do not write STEP "
        "by hand. Take every bought or salvaged part from `hs_part_model`: one that is missing, or only a plain box or cylinder, fails, unless `plain` gives the reason it really is one. Name in `moves` what moves, and give in `poses` where it is at the other "
        "end of its travel and wherever parts come closest: HS looks for clashes in every one. Give made parts "
        "broken edges, seams, fixings and a colour for each material. Never draw a part as more finished than the design is."
    )
    idx += 1
    lines.extend([
        "",
        "## Deliverables under `design/`",
        "- `design/machine.json`: `bom` (or `bom_lines`), `salvage_rejected_because` (if no salvaged line), `power_budget`, `thermal`, `enclosure`, `hinge` as applicable.",
        *(["- `design/electrical/power_path.cir`: ngspice power simulation deck with `vout_min` / `vout_max` measurements."] if "power_battery" in scope["domains"] else []),
        *(["  Where the list has a surge diode (TVS), its line says what it clamps at, `\"clamp\": {\"rail\": \"24V\", \"v_max\": 49.9, \"basis\": \"...\"}`, and the line of every part on that rail what it stands, "
           "`\"rated\": {\"rail\": \"24V\", \"v_max\": 60, \"basis\": \"...\"}`: the diode must clamp below the lowest of these."] if "power_battery" in scope["domains"] else []),
        "- `design/assembly.md`: step-by-step assembly, wiring, and first power-up notes.",
        "- `design/test_procedure.md`: first-unit bench measurements and pass thresholds.",
        "",
        "## HS Tools Available Inside the Loop",
        "You can call HS deterministic tools directly via `requests/NNN.json` using `{\"tool\": \"hs_tool\", \"name\": \"...\", \"args\": {...}}`:",
        ", ".join(f"`{t}`" for t in scope["recommended_tools"]),
        "Prefer real generated deliverables under `design/` when the brief calls for them: `hs_component_board` for KiCad schematics/PCBs, "
        "`hs_adapter_bracket` for printable brackets (`.step`/`.stl`), `hs_machine_model` for the assembly, `hs_check_board_parts` for LCSC distributor verification, "
        "`hs_harness_check` for point-to-point wiring, and `hs_prior_art_search` before designing custom parts from scratch.",
        "",
    ])
    return "\n".join(lines)


def _render_acceptance_py(job_spec: dict[str, Any]) -> str:
    # A Python literal, not JSON text: a catalogue null (an unknown price) or a boolean must not crash the suite.
    spec_literal = pprint.pformat(job_spec, indent=1, width=110, sort_dicts=False)
    return f'''"""Auto-generated HS acceptance suite (composed from deterministic HS gates).

    PYTHONPATH=src python acceptance.py <design_dir>

Prints JSON {{"ok", "failures", "report"}} and exits 0 only when ok is True.
"""
from __future__ import annotations

import json
import re
import subprocess
import sys
from pathlib import Path
from typing import Any

SPEC: dict[str, Any] = {spec_literal}

# Locate repository src/ cleanly whether run inside the repo or from ~/.cache/hs-agent-jobs/
def _find_src() -> Path | None:
    here = Path(__file__).resolve()
    for p in here.parents:
        if (p / "src" / "hardware_splicer").is_dir():
            return p / "src"
    # Fall back to the HS source tree that generated this suite, never a guessed checkout.
    cand = Path({json.dumps(str(_IMPORT_ROOT))})
    if (cand / "hardware_splicer").is_dir():
        return cand
    return None

_SRC = _find_src()
if _SRC and str(_SRC) not in sys.path:
    sys.path.insert(0, str(_SRC))

from hardware_splicer import buildability_gate, clamshell_hinge
from hardware_splicer.junk_catalogue import catalogue
from hardware_splicer import loads_and_supplies, owned_parts, part_ratings_check, price_evidence, splice_lines
from hardware_splicer.salvage_fit import check_salvaged_geometry
from hardware_splicer.salvage_spec import check_bought_lines, check_first_tests, check_salvaged_bom, salvage_labour
from hardware_splicer.suite_failure import failure

SECTIONS = ("files", "parts", "power", "heat", "fit", "hinge", "board", "rules", "form", "model")
MEAS_RE = re.compile(r"^\\s*([a-z0-9_]+)\\s*=\\s*([-+]?\\d+(?:\\.\\d+)?(?:[eE][-+]?\\d+)?)", re.M)


def run(design_dir: Path, generic_only: bool = False, only: set[str] | None = None, rules: list[str] | None = None) -> dict[str, Any]:
    """``only``: just these SECTIONS (and, of "rules", just ``rules``), for a designer who wants one answer now. That is never a verdict."""
    failures: list[str] = []
    report: dict[str, Any] = {{"domains": SPEC["domains"], **({{"only": sorted(only)}} if only is not None else {{}})}}
    domains = set(SPEC["domains"])
    c = SPEC["constraints"]

    def want(section: str) -> bool:
        return only is None or section in only

    if not design_dir.is_dir():
        return {{"ok": False, "failures": ["design/: directory does not exist"], "report": report}}

    required = ["machine.json", "assembly.md", "test_procedure.md"]
    if "power_battery" in domains:
        required.append("electrical/power_path.cir")
    missing = [rel for rel in required if not (design_dir / rel).is_file()]
    if missing and want("files"):
        failures.append(failure("kit: missing required deliverables: " + ", ".join(missing), at="design/", passes="these files exist"))

    mj_path = design_dir / "machine.json"
    if not mj_path.is_file():
        return {{"ok": False, "failures": failures or ["missing design/machine.json"], "report": report}}
    try:
        mj = json.loads(mj_path.read_text(encoding="utf-8"))
        if not isinstance(mj, dict):
            raise ValueError("machine.json must be a JSON object")
    except Exception as exc:
        return {{"ok": False, "failures": [failure(f"machine.json: invalid JSON ({{exc}})", at="design/machine.json")], "report": report}}

    # 1. BOM & Salvage-First Check
    everything, failures = failures, failures if want("parts") else []  # the totals are wanted below whoever asked
    bom = mj.get("bom") or mj.get("bom_lines") or []
    if not isinstance(bom, list) or len(bom) < 2:
        failures.append(f"bom: expected >= 2 sourced part lines, got {{len(bom) if isinstance(bom, list) else 0}}")
    else:
        total_ntd = 0.0
        total_usd = 0.0
        total_mass_g = 0.0
        salvaged = 0
        for idx, line in enumerate(bom, 1):
            if not isinstance(line, dict):
                failures.append(f"bom: line #{{idx}} is not an object")
                continue
            qty = float(line.get("qty") or 0)
            if qty <= 0:
                failures.append(f"bom: line #{{idx}} qty must be > 0")
            origin = str(line.get("origin") or "new").lower()
            src = str(line.get("source") or "").strip()
            has_price = line.get("unit_usd") is not None or line.get("unit_price_ntd") is not None
            if not (line.get("maker") and line.get("part_number") and has_price):
                failures.append(f"bom: line #{{idx}} missing maker, part_number, or unit price")
            if origin == "salvaged":
                salvaged += 1
                if not src.startswith(("donor:", "http://", "https://")):
                    failures.append(f"bom: salvaged line #{{idx}} `source` must be donor:<device> or a URL")
            u_ntd = line.get("unit_price_ntd")
            u_usd = line.get("unit_usd")
            if any(u is not None and float(u) < 0 for u in (u_ntd, u_usd)):
                failures.append(f"bom: line #{{idx}} has a negative price")
            if u_ntd is not None:
                total_ntd += qty * float(u_ntd)
                total_usd += qty * (float(u_usd) if u_usd is not None else float(u_ntd) / 32.0)
            elif u_usd is not None:
                total_usd += qty * float(u_usd)
                total_ntd += qty * float(u_usd) * 32.0
            total_mass_g += qty * float(line.get("mass_g") or 0)

        reason = str(mj.get("salvage_rejected_because") or "").strip()
        if salvaged == 0 and not reason:
            failures.append("bom: no salvaged part and no salvage_rejected_because rationale recorded")
        # Salvage is cheap in parts, not in hours. The budget here is a parts budget for the builder's own project,
        # with no client quote to charge labour to, so the hours are reported as build time, not gated.
        report["salvage_labour"] = salvage_labour(bom)
        if "budget_ntd" in c and total_ntd > float(c["budget_ntd"]["value"]):
            failures.append(failure(f"bom: total NT${{total_ntd:,.0f}} exceeds budget NT${{c['budget_ntd']['value']:,.0f}}", at="design/machine.json bom, the prices",
                                    off=f"NT${{total_ntd - float(c['budget_ntd']['value']):,.0f}} too much", passes=f"the lines add up to NT${{c['budget_ntd']['value']:,.0f}} or less"))
        if "budget_usd" in c and total_usd > float(c["budget_usd"]["value"]):
            failures.append(failure(f"bom: total US${{total_usd:,.2f}} exceeds budget US${{c['budget_usd']['value']:,.2f}}", at="design/machine.json bom, the prices",
                                    off=f"US${{total_usd - float(c['budget_usd']['value']):,.2f}} too much", passes=f"the lines add up to US${{c['budget_usd']['value']:,.2f}} or less"))
        report["quote_ntd"] = int(round(total_ntd))
        report["parts_ntd"] = int(round(total_ntd))
        report["bom"] = {{
            "lines": len(bom),
            "salvaged_lines": salvaged,
            "total_usd": round(total_usd, 2),
            "total_ntd": int(round(total_ntd)),
            "total_mass_g": round(total_mass_g, 1),
        }}

        # Every price rests on a product a shop has, or says that it is an estimate. This reads what HS's own price answers and its visits to the
        # shops recorded beside this file; it asks nobody, so the verdict is the same with and without a network.
        report["prices"] = price_evidence.check(Path(__file__).resolve().parent, bom)
        failures.extend(report["prices"]["failures"])
        failures.extend(part_ratings_check.surge_diodes(bom))

    if isinstance(bom, list):
        # Parts out of things the client owns are held to measurements the client can take, not to HS's donor drawings.
        others, offered, owned_fails, figures = owned_parts.for_acceptance(Path(__file__).resolve().parent, bom, catalogue())
        failures.extend(owned_fails)
        donor_fails, donor_figures, by_hand = owned_parts.donor_lines(others, catalogue())
        failures.extend(donor_fails)
        report["measure_first"] = figures + donor_figures
        # a donor part held to what the person will measure is not also held to a drawing HS does not have
        failures.extend(check_salvaged_geometry(design_dir, [b for b in others if not (isinstance(b, dict) and str(b.get("part_number") or "") in by_hand)], catalogue(), by_hand))
        failures.extend(check_bought_lines(bom, offered))
        # Every salvaged line names a catalogued donor and part, rated within what that donor gives, and its donor's
        # first tests are in the test procedure: an unknown donor cannot hand over a free part.
        failures.extend(check_salvaged_bom(others, catalogue()))
        proc = design_dir / "test_procedure.md"
        # What a line takes out of a device HS has a map of must get what it needs; what the map does not know is said beside the verdict.
        splice_fails, report["splices"] = splice_lines.for_acceptance(Path(__file__).resolve().parent, bom)
        failures.extend(splice_fails)
        failures.extend(check_first_tests(others, catalogue(), proc.read_text(encoding="utf-8") if proc.is_file() else ""))
    failures = everything

    # 2. Power & ngspice Check
    if "max_load_w" in c and want("power"):
        # The client's ceiling bounds what the design says it draws, whatever kind of machine it is; a missing or
        # non-positive sustained figure cannot pass it, and a declared peak may not exceed it either.
        pb_cap = mj.get("power_budget") if isinstance(mj.get("power_budget"), dict) else {{}}
        lw_max = float(c["max_load_w"]["value"])
        try:
            lw_sus = float(pb_cap.get("sustained_load_w"))
            lw_peak = float(pb_cap.get("peak_load_w") if pb_cap.get("peak_load_w") is not None else lw_sus)
        except (TypeError, ValueError):
            lw_sus = lw_peak = float("nan")
        if not (0 < lw_sus <= lw_max and lw_peak <= lw_max):
            failures.append(f"power: power_budget.sustained_load_w {{pb_cap.get('sustained_load_w', 'missing')}} W "
                            f"(peak {{pb_cap.get('peak_load_w', 'not given')}}) must be above 0 and within the client's "
                            f"{{lw_max:g}} W limit")
        report["load_w"] = {{"declared": pb_cap.get("sustained_load_w"), "peak": pb_cap.get("peak_load_w"),
                            "limit": lw_max}}
    if "power_battery" in domains and want("power"):
        v_nom = float(c["rail_v"]["value"])
        v_lo, v_hi = v_nom * 0.95, v_nom * 1.05
        pb = mj.get("power_budget") or {{}}
        if "min_runtime_h" in c:
            req_h = float(c["min_runtime_h"]["value"])
            wh = float(pb.get("usable_energy_wh") or 0)
            eta = float(pb.get("boost_efficiency") or pb.get("efficiency") or 0.9)
            lw = float(pb.get("sustained_load_w") or pb.get("sustained_emulation_load_w") or 0)
            rt = round((wh * eta) / lw, 2) if lw > 0 else 0.0
            if rt < req_h:
                failures.append(failure(f"power: runtime {{rt:.2f}} h is below {{req_h:g}} h requirement", at="design/machine.json power_budget", off=f"{{req_h - rt:.2f}} h short",
                                        passes=f"usable_energy_wh x boost_efficiency / sustained_load_w is {{req_h:g}} or more; at {{lw:g}} W that is {{req_h * lw / eta:.1f}} Wh"))
            report["battery_runtime_h"] = rt
            failures.extend(loads_and_supplies.stored(mj, bom))
        if "supply" in c:
            failures.extend(loads_and_supplies.from_adapter(mj, bom))

        cir = design_dir / "electrical/power_path.cir"
        if cir.is_file():
            proc = subprocess.run(["ngspice", "-b", str(cir)], capture_output=True, text=True, timeout=120)
            out = proc.stdout + "\\n" + proc.stderr
            meas = {{m.group(1): float(m.group(2)) for m in MEAS_RE.finditer(out)}}
            vmin = meas.get("vout_min", meas.get("v5_min_active"))
            vmax = meas.get("vout_max", meas.get("v5_max_active"))
            if proc.returncode != 0 or vmin is None or vmax is None:
                absent = [n for n, v in (("vout_min", vmin), ("vout_max", vmax)) if v is None]
                told = [line.strip() for line in out.splitlines() if re.search(r"\\b(error|failed|unknown|no such|singular)\\b", line, re.I)][:3]
                failures.append(failure(f"ngspice: simulation failed or missing vout_min/vout_max (rc={{proc.returncode}}): " + ("; ".join(told) or f"no figure for {{' and '.join(absent)}}"), at="design/electrical/power_path.cir",
                                        passes="the deck runs and prints both; .measure takes the voltage of one node, v(rail), not of a pair"))
            elif not (v_lo <= vmin <= v_hi and v_lo <= vmax <= v_hi):
                failures.append(failure(
                    f"ngspice: rail [{{vmin:.3f}}, {{vmax:.3f}}] V outside [{{v_lo:.2f}}, {{v_hi:.2f}}] V (+/-5% of {{v_nom:g}} V)", at="design/electrical/power_path.cir",
                    off=f"{{max(v_lo - vmin, vmax - v_hi):.3f}} V", passes=f"vout_min is {{v_lo:.2f}} V or more and vout_max {{v_hi:.2f}} V or less"
                ))
            report["power_sim"] = {{"vout_min": vmin, "vout_max": vmax, "bounds_v": [round(v_lo, 2), round(v_hi, 2)]}}
            report["spice_fidelity"] = buildability_gate.audit_spice_fidelity(design_dir)["decks"]

    # What the supplies give, what their load stands, and that nothing of the mains lies open: from the parts list alone.
    if want("power") and isinstance(bom, list):
        supply_fails, asks = loads_and_supplies.for_acceptance(Path(__file__).resolve().parent, mj, bom, only=("supplies",))
        failures.extend(supply_fails)
        report["loads_open"] = asks

    # 3. Thermal Check
    if "thermal" in domains and want("heat"):
        th = mj.get("thermal") or {{}}
        amb = float(th.get("ambient_c") or 0)
        p_w = float(th.get("sustained_power_w") or th.get("cm5_sustained_power_w") or 0)
        r_th = float(th.get("effective_r_th_ja_k_per_w") or 0)
        lim = float(c["max_temp_c"]["value"])
        req_amb = float(c["ambient_c"]["value"])
        pred = round(amb + p_w * r_th, 1)
        if amb < req_amb or p_w <= 0 or r_th <= 0 or pred >= lim:
            failures.append(failure(f"thermal: predicted {{pred}} C at {{amb}} C ambient fails < {{lim}} C (need ambient >= {{req_amb}} C)", at="design/machine.json thermal",
                                    off=f"{{pred - lim:.1f}} C too hot" if pred >= lim else "a figure is missing, zero or below what is asked",
                                    passes="ambient_c + sustained_power_w x effective_r_th_ja_k_per_w stays under the limit, all three given"))
        report["thermal"] = {{"ambient_c": amb, "predicted_c": pred, "limit_c": lim}}

    # 4. Enclosure / Mechanical & STEP Fit
    if "mcad_enclosure" in domains and want("fit"):
        enc = mj.get("enclosure") or {{}}
        dims_d = enc.get("closed_dimensions_mm") or {{}}
        dims = sorted([float(v) for v in dims_d.values()], reverse=True) if isinstance(dims_d, dict) and len(dims_d) == 3 else []
        lim_dims = c["max_dims_mm"]["value"]
        wall = float(enc.get("min_wall_thickness_mm") or 0)
        mass = float(enc.get("total_mass_g") or (report.get("bom") or {{}}).get("total_mass_g") or 0)
        if len(dims) != 3 or any(a > b for a, b in zip(dims, lim_dims)) or min(dims) <= 0:
            failures.append(failure(f"enclosure.closed_dimensions_mm: {{dims or 'missing'}}; give w, d and h in mm, "
                                    f"within {{lim_dims}} mm", at="design/machine.json enclosure.closed_dimensions_mm",
                                    off=", ".join(f"{{a - b:g}} mm over" for a, b in zip(dims, lim_dims) if a > b), passes=f"the three sides, largest first, are within {{lim_dims}} mm"))
        if wall < 1.5:
            failures.append(failure(f"enclosure.min_wall_thickness_mm: {{wall or 'missing'}}; at least 1.5 mm", at="design/machine.json enclosure.min_wall_thickness_mm",
                                    off=f"{{1.5 - wall:g}} mm too thin" if wall else "", passes="1.5 mm or more"))
        if mass <= 0 or mass > float(c["max_mass_g"]["value"]):
            failures.append(failure(f"enclosure.total_mass_g: {{mass or 'missing'}}; must be above 0 and at most "
                                    f"{{c['max_mass_g']['value']}} g", at="design/machine.json enclosure.total_mass_g",
                                    off=f"{{mass - float(c['max_mass_g']['value']):g}} g too heavy" if mass > 0 else "", passes=f"above 0 and at most {{c['max_mass_g']['value']:g}} g"))
        cad_rep = buildability_gate.audit_cad(design_dir)
        if not cad_rep.get("assemblies"):
            failures.append("enclosure: missing *assembly*.step artifact (cannot verify 0-overlap / 0-loose fit vacuously)")
        failures.extend(cad_rep["problems"])
        report["mechanical"] = {{"dims_mm": dims, "wall_mm": wall, "mass_g": mass, "cad": cad_rep["assemblies"]}}

    # 5. Clamshell Hinge Check
    if "clamshell_hinge" in domains and want("hinge"):
        hspec = (mj.get("hinge") or {{}}).get("spec")
        if not hspec:
            failures.append("hinge: missing hinge.spec in machine.json")
        else:
            hrep = clamshell_hinge.check(hspec)
            if hrep["angles_deg"][1] < float(c["min_open_deg"]["value"]):
                failures.append(f"hinge: max open angle {{hrep['angles_deg'][1]}} < {{c['min_open_deg']['value']}} deg")
            if not hrep["ok"]:
                failures.extend(f"hinge: {{p}}" for p in hrep["problems"])
            report["hinge"] = {{"ok": hrep["ok"], "angles_deg": hrep["angles_deg"], "max_overlap_mm2": hrep["max_overlap_mm2"]}}

    # 6. ECAD Buildability Gate (whenever PCBs/schematics exist; required only when explicit PCB/schematic/layout is requested)
    pcbs = [p for p in sorted(design_dir.rglob("*.kicad_pcb")) if "copper" not in p.parts]
    explicit_pcb_req = bool(re.search(r"\\b(pcb|kicad|schematic|gerber|carrier\\s+board)\\b", SPEC.get("prompt", ""), re.I))
    if explicit_pcb_req and not pcbs and want("board"):
        failures.append("ecad: expected at least one .kicad_pcb under design/ (cannot pass ECAD check vacuously)")
    if pcbs and want("board"):
        gate = buildability_gate.audit_design(design_dir)
        for r in gate["pcbs"]:
            failures.extend(r["problems"])
        failures.extend(gate["bom_coverage"]["problems"])
        report["ecad"] = gate["pcbs"]

    # 7. What the machine must do: checks HS wrote from the request's own words (function_spec.json beside this file),
    #    run on the design's compiled firmware. --generic-only is for the suite's self-check, whose synthetic candidate
    #    has no firmware; a design is never accepted without this step.
    fn_spec_path = Path(__file__).resolve().parent / "function_spec.json"
    if fn_spec_path.is_file() and not generic_only and want("rules"):
        from hardware_splicer import behaviour_checks, function_checks
        fn_fails, report["function"] = function_checks.check(
            json.loads(fn_spec_path.read_text(encoding="utf-8")), design_dir, mj, bom if isinstance(bom, list) else [], **({{"only": rules}} if rules else {{}}))
        failures.extend(fn_fails)
        failures.extend(behaviour_checks.unsourced(json.loads(fn_spec_path.read_text(encoding="utf-8")), mj, bom if isinstance(bom, list) else []))
    if want("rules") and isinstance(bom, list):  # with or without rules: a load on a bare pin burns it whatever the firmware does
        pin_fails, asks = loads_and_supplies.for_acceptance(Path(__file__).resolve().parent, mj, bom, failures, only=("pins",))
        failures.extend(pin_fails)
        report["loads_open"] = [*(report.get("loads_open") or []), *asks]
    if fn_spec_path.is_file() and "function" not in report:
        report["function"] = {{"ran": False, "why": "left out by --generic-only" if generic_only else "not asked for"}}

    # 8. Form: size, mass, reach and edges beside real products of its kind. The self-check's synthetic candidate is no real object.
    if SPEC.get("form") and not generic_only and want("form"):
        from hardware_splicer import form_check
        form_fails, report["form"] = form_check.check(design_dir, mj, SPEC["form"])
        failures.extend(form_fails)

    # 9. The 3D model: the parts bought, what moves and what it acts on, not blocks in their place. As above, the synthetic candidate is no machine.
    if not generic_only and want("model"):
        from hardware_splicer import assembly_quality
        report["model"] = assembly_quality.check(design_dir, mj, SPEC.get("prompt", ""), must_declare=True)
        failures.extend(f"model: {{q}}" for q in report["model"]["failures"])
        if "mcad_enclosure" not in domains:  # section 4 has not looked at its overlaps and loose parts
            failures.extend(buildability_gate.audit_cad(design_dir)["problems"])

    return {{"ok": not failures, "failures": failures, "report": report}}


if __name__ == "__main__":
    from hardware_splicer.outside_tools_setup import load_tools_env

    load_tools_env()  # run by hand or by a person's own agent, it finds HS's compiler and simulator all the same
    try:
        res = run(Path(sys.argv[1]), generic_only="--generic-only" in sys.argv[2:])
    except (subprocess.TimeoutExpired, TimeoutError) as exc:
        from hardware_splicer import bounded_process
        res = {{"ok": False, "failures": [bounded_process.out_of_time(exc)], "report": {{}}}}
    print(json.dumps(res, ensure_ascii=False, indent=1))
    raise SystemExit(0 if res["ok"] else 1)
'''


def refresh_suite(job_dir: Path | str) -> bool:
    """Write a job's ``acceptance.py`` again as HS writes it today, so a finished design is judged by today's checks. A subject HS now sees in the
    request (that it is an object at all) and the limits that come with it are added; nothing the client asked for is taken away, only a supply
    or a runtime that HS itself had assumed and would no longer assume."""
    job = Path(job_dir)
    try:
        spec = json.loads((job / "job_spec.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return False
    if not isinstance(spec, dict) or spec.get("schema") != SCHEMA or not (job / "acceptance.py").is_file():
        return False
    now = scope_prompt(spec["prompt"])
    if added := [d for d in now["domains"] if d not in spec["domains"]]:
        spec["domains"] = [*spec["domains"], *added]
        spec["constraints"] = {**now["constraints"], **spec["constraints"]}
    for k in ("mains_v", "min_runtime_h"):
        if k not in now["constraints"] and str((spec["constraints"].get(k) or {}).get("source")).startswith("default"):
            del spec["constraints"][k]
    if "supply" in now["constraints"] and "min_runtime_h" not in spec["constraints"]:
        spec["constraints"].setdefault("supply", now["constraints"]["supply"])
    if not spec.get("form"):
        room = spec["constraints"].get("max_dims_mm") or {}
        room = None if str(room.get("source", "default")).startswith(("default", "none")) else room["value"]
        if form := form_check.spec_for(spec["prompt"], spec["domains"], room):
            spec["form"] = form
    (job / "job_spec.json").write_text(json.dumps(spec, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    (job / "acceptance.py").write_text(_render_acceptance_py(spec), encoding="utf-8")
    return True


def _write_reference_candidate(design_dir: Path, job_spec: dict[str, Any]) -> None:
    """Build a minimal synthetic reference design solely to prove acceptance.py passes valid inputs and catches faults."""
    design_dir.mkdir(parents=True, exist_ok=True)
    domains = set(job_spec["domains"])
    c = job_spec["constraints"]

    # Keep unit costs safely under budget if any budget is given
    usd_cap = float(c["budget_usd"]["value"]) if "budget_usd" in c else 200.0
    if "budget_ntd" in c:
        usd_cap = min(usd_cap, float(c["budget_ntd"]["value"]) / 32.0)
    unit_usd = round(max(1.0, min(8.0, usd_cap * 0.25)), 2)

    mj: dict[str, Any] = {
        "project": job_spec["slug"],
        "bom": [
            {
                "item": "Primary Controller / Power Module",
                "maker": "ReferenceMaker",
                "part_number": "REF-MOD-01",
                "qty": 1,
                "unit_usd": unit_usd,
                "unit_price_ntd": int(round(unit_usd * 32)),
                "origin": "new",
                "mass_g": 45.0,
                "source": "https://www.lcsc.com/product-detail/C2040.html",
            },
            {
                "item": "Salvaged keyboard switches",
                "maker": "DonorSalvage",
                "part_number": "DONOR-PART-01",
                "donor": "usb-keyboard",
                "provides": "keyboard",
                "qty": 1,
                "unit_usd": 0.0,
                "unit_price_ntd": 0,
                "origin": "salvaged",
                "mass_g": 60.0,
                "source": "donor:usb-keyboard",
            },
        ],
    }
    if "power_battery" in domains:
        v_nom = float(c["rail_v"]["value"])
        req_h = float(c.get("min_runtime_h", {}).get("value", 2.0))
        load_w = float(c.get("load_w", {}).get("value", 5.0))
        mj["power_budget"] = {
            "usable_energy_wh": round(load_w * req_h * 1.35 / 0.92, 2),
            "boost_efficiency": 0.92,
            "sustained_load_w": load_w,
            "peak_load_w": load_w,
            "basis": "a reference figure: the load the brief names, drawn from the first moment",
        }
        feeds = {"item": f"{v_nom:g} V adapter, {round(load_w / v_nom * 1.3 + 0.1, 1):g} A", "part_number": "REF-PSU-01"} if "supply" in c else \
            {"item": "Battery pack", "part_number": "REF-BAT-01", "capacity_wh": round(load_w * req_h * 1.5 / 0.92, 1)}
        mj["bom"].append({**feeds, "maker": "ReferenceMaker", "qty": 1, "unit_usd": 0.0, "unit_price_ntd": 0, "origin": "new", "mass_g": 45.0, "price_basis": "estimate",
                          "estimate_why": "a reference line, with no price of its own", "why_not_salvaged": "the self-check needs a supply whose figures it knows"})
        (design_dir / "electrical").mkdir(parents=True, exist_ok=True)
        (design_dir / "electrical/power_path.cir").write_text(
            f"* Reference power deck\n"
            f".model SW_REG SW(Vt=2.0 Ron=0.015 Roff=1Meg)\n"
            f"V_SRC n_in 0 DC {v_nom * 1.01:.3f}\n"
            f"S_PASS n_in n_sw n_in 0 SW_REG\n"
            f"L_OUT n_sw n_out 1.0u IC=0.5\n"
            f"C_OUT n_out 0 220u IC={v_nom:.3f}\n"
            f"R_LOAD n_out 0 {max(1.0, (v_nom * v_nom) / max(load_w, 0.5)):.2f}\n"
            f".tran 0.2m 10m UIC\n"
            f".measure tran vout_min MIN V(n_out) FROM=1m TO=10m\n"
            f".measure tran vout_max MAX V(n_out) FROM=1m TO=10m\n"
            f".end\n",
            encoding="utf-8",
        )
    if "max_load_w" in c and "power_budget" not in mj:
        # A wall or watt limit with no battery still needs the declared draw the suite checks against it.
        mj["power_budget"] = {"sustained_load_w": round(min(float(c.get("load_w", {}).get("value", 5.0)),
                                                             float(c["max_load_w"]["value"]) * 0.5), 2)}
    if "thermal" in domains:
        mj["thermal"] = {
            "ambient_c": float(c["ambient_c"]["value"]),
            "sustained_power_w": 3.0,
            "effective_r_th_ja_k_per_w": 8.0,
        }
    if "mcad_enclosure" in domains:
        d = c["max_dims_mm"]["value"]
        mj["enclosure"] = {
            "closed_dimensions_mm": {"w": d[0] * 0.9, "d": d[1] * 0.9, "h": d[2] * 0.9},
            "min_wall_thickness_mm": 1.8,
            "total_mass_g": min(105.0, float(c["max_mass_g"]["value"]) * 0.5),
        }
        (design_dir / "mechanical").mkdir(parents=True, exist_ok=True)
        step_out = design_dir / "mechanical/ref_assembly.step"
        cad_py = os.environ.get("HARDWARE_SPLICER_CAD_PYTHON") or "/home/phyrexian/.local/share/hardware-splicer/tools/cad-venv/bin/python"
        if Path(cad_py).is_file():
            b1_p = design_dir / "mechanical/_b1.step"
            b2_p = design_dir / "mechanical/_b2.step"
            code = (
                "import cadquery as cq\n"
                f"cq.exporters.export(cq.Workplane('XY').box(30, 20, 10), {str(b1_p)!r})\n"
                f"cq.exporters.export(cq.Workplane('XY').box(10, 10, 4).translate((0, 0, 7)), {str(b2_p)!r})\n"
                "assy = cq.Assembly()\n"
                f"assy.add(cq.importers.importStep({str(b1_p)!r}), name='base_box')\n"
                f"assy.add(cq.importers.importStep({str(b2_p)!r}), name='top_part')\n"
                f"assy.save({str(step_out)!r})\n"
            )
            subprocess.run([cad_py, "-c", code], check=False, capture_output=True, text=True, timeout=SELF_CHECK_S)
            b1_p.unlink(missing_ok=True)
            b2_p.unlink(missing_ok=True)
    if "clamshell_hinge" in domains:
        mj["hinge"] = {
            "spec": {
                "lower": {"outline": [[0, 0], [88, 0], [88, 14], [0, 14]]},
                "upper": {"outline": [[0, 16], [88, 16], [88, 24], [0, 24]]},
                "axis": [90, 15],
                "open_deg": [0, max(155, int(c["min_open_deg"]["value"]))],
                "cable": {
                    "lower_anchor": [80, 11],
                    "upper_anchor": [80, 19],
                    "barrel_radius_mm": 3.5,
                    "length_mm": 64.0,
                    "min_bend_radius_mm": 3.0,
                    "bend_radius_source": "IPC-2223C dynamic flex rule",
                    "loop_gap_mm": 6.4,
                    "loop_slot_mm": 18.0,
                },
            }
        }

    (design_dir / "machine.json").write_text(json.dumps(mj, indent=2) + "\n", encoding="utf-8")
    (design_dir / "assembly.md").write_text("# Assembly\nReference build steps.\n", encoding="utf-8")
    (design_dir / "test_procedure.md").write_text(
        "# Test Procedure\nReference bench checks.\n\n- [FT-USBKBD-KEYS] every key registers.\n", encoding="utf-8")


def _run_acc(acc_path: Path, design_dir: Path) -> tuple[int, dict[str, Any]]:
    # The self-check's synthetic candidate carries no firmware, so it proves the generic gates only.
    try:
        proc = subprocess.run([sys.executable, str(acc_path), str(design_dir), "--generic-only"], capture_output=True,
                              text=True, timeout=SELF_CHECK_S)
    except subprocess.TimeoutExpired:
        return 1, {"ok": False, "failures": [bounded_process.too_slow("the suite's check of itself", SELF_CHECK_S)]}
    try:
        data = json.loads(proc.stdout)
    except json.JSONDecodeError:
        data = {"ok": False, "crashed": True, "failures": [proc.stderr.strip() or proc.stdout.strip()]}
    return proc.returncode, data


def verify_suite_catches_faults(job_dir: Path, job_spec: dict[str, Any]) -> dict[str, Any]:
    """Prove the generated acceptance.py passes a valid candidate and rejects planted broken variants."""
    acc = job_dir / "acceptance.py"
    domains = set(job_spec["domains"])
    c = job_spec["constraints"]
    results: list[dict[str, Any]] = []

    with tempfile.TemporaryDirectory(prefix="hs_mutant_") as tmp_s:
        tmp = Path(tmp_s)
        # 0. Reference candidate must pass
        # Generate the deterministic reference fixture once. Keep the seed
        # separate from *every* acceptance execution: a checker or mutant
        # that writes to its input cannot contaminate a subsequent test.
        seed = tmp / "seed"
        _write_reference_candidate(seed, job_spec)
        ref = tmp / "ref"
        shutil.copytree(seed, ref)
        rc_ref, data_ref = _run_acc(acc, ref)
        ref_ok = rc_ref == 0 and data_ref.get("ok") is True and not data_ref.get("failures")

        def test_mutant(label: str, mutate: Callable[[Path], None]) -> None:
            m_dir = tmp / re.sub(r"[^a-z0-9_]+", "_", label.lower())
            shutil.copytree(seed, m_dir)
            mutate(m_dir)
            rc, data = _run_acc(acc, m_dir)
            # A crashing suite rejects everything, and so does one that ran out of time; that is not a catch.
            caught = (rc != 0 and data.get("ok") is False and bool(data.get("failures"))
                      and not data.get("crashed") and not all(bounded_process.TOO_SLOW in f for f in data["failures"]))
            results.append({"fault": label, "caught": caught, "first_failure": (data.get("failures") or [""])[0][:140]})

        test_mutant("empty_design", lambda d: [p.unlink() for p in d.rglob("*") if p.is_file()])

        def drop_url(d: Path) -> None:
            mj = json.loads((d / "machine.json").read_text())
            mj["bom"][0]["source"] = "local shop"
            (d / "machine.json").write_text(json.dumps(mj))

        test_mutant("unsourced_bom_price", drop_url)

        def price_from(source: str | None, **more: Any) -> Callable[[Path], None]:
            def change(d: Path) -> None:
                mj = json.loads((d / "machine.json").read_text())
                mj["bom"][0] |= {"source": source, **more}
                (d / "machine.json").write_text(json.dumps(mj))
            return change

        test_mutant("price_from_a_front_page", price_from("https://www.ruten.com.tw/"))
        test_mutant("price_from_a_made_up_link", price_from("https://www.ruten.com.tw/item/show?22012345678901"))
        test_mutant("estimate_with_a_link", price_from("https://www.lcsc.com/product-detail/C2040.html", price_basis="estimate", estimate_why="a usual price"))

        def drop_salvage(d: Path) -> None:
            mj = json.loads((d / "machine.json").read_text())
            mj["bom"][1]["origin"] = "new"
            mj["bom"][1]["source"] = "https://example.com/part"
            (d / "machine.json").write_text(json.dumps(mj))

        test_mutant("no_salvage_or_rationale", drop_salvage)

        def missing_salvage_geometry(d: Path) -> None:
            mj = json.loads((d / "machine.json").read_text())
            mj["bom"][1]["item"] = "Salvaged mechanical bracket"
            (d / "machine.json").write_text(json.dumps(mj))

        test_mutant("missing_salvage_geometry", missing_salvage_geometry)

        if "budget_ntd" in c or "budget_usd" in c:
            def over_budget(d: Path) -> None:
                mj = json.loads((d / "machine.json").read_text())
                mj["bom"][0]["unit_usd"] = 99999.0
                mj["bom"][0]["unit_price_ntd"] = 9999999
                (d / "machine.json").write_text(json.dumps(mj))

            test_mutant("budget_overrun", over_budget)

        if "power_battery" in domains:
            def bad_rail(d: Path) -> None:
                cir = d / "electrical/power_path.cir"
                v_nom = float(c["rail_v"]["value"])
                cir.write_text(cir.read_text().replace(f"DC {v_nom * 1.01:.3f}", f"DC {v_nom * 0.75:.3f}"))

            test_mutant("power_rail_brownout", bad_rail)

            def no_source(d: Path) -> None:  # the figures stay, and what they rest on is gone from the list
                mj = json.loads((d / "machine.json").read_text())
                mj["bom"] = [line for line in mj["bom"] if line["part_number"] not in ("REF-PSU-01", "REF-BAT-01")]
                (d / "machine.json").write_text(json.dumps(mj))

            if "supply" in c or "min_runtime_h" in c:
                test_mutant("power_from_nowhere", no_source)

        if "thermal" in domains:
            def thermal_runaway(d: Path) -> None:
                mj = json.loads((d / "machine.json").read_text())
                mj["thermal"]["effective_r_th_ja_k_per_w"] = 40.0
                (d / "machine.json").write_text(json.dumps(mj))

            test_mutant("thermal_over_throttle", thermal_runaway)

        if "mcad_enclosure" in domains:
            def thin_wall(d: Path) -> None:
                mj = json.loads((d / "machine.json").read_text())
                mj["enclosure"]["min_wall_thickness_mm"] = 0.8
                (d / "machine.json").write_text(json.dumps(mj))

            test_mutant("wall_too_thin", thin_wall)

            def missing_step(d: Path) -> None:
                for p in d.rglob("*assembly*.step"):
                    p.unlink()

            if (seed / "mechanical/ref_assembly.step").is_file():
                test_mutant("missing_step_assembly", missing_step)

        if "clamshell_hinge" in domains:
            def hinge_crash(d: Path) -> None:
                mj = json.loads((d / "machine.json").read_text())
                mj["hinge"]["spec"]["upper"]["outline"] = [[0, 10], [88, 10], [88, 24], [0, 24]]
                (d / "machine.json").write_text(json.dumps(mj))

            test_mutant("hinge_halves_overlap", hinge_crash)

    caught_n = sum(1 for r in results if r["caught"])
    return {
        "reference_passed": ref_ok,
        "reference_failures": data_ref.get("failures") or [],
        "caught": caught_n,
        "total": len(results),
        "ok": ref_ok and caught_n == len(results),
        "mutants": results,
    }


# Limits a second reading may supply when the patterns read nothing for them. Never the supply rail: that is the
# designer's choice unless the patterns saw the client name it.
_ADOPTABLE = ("budget_ntd", "budget_usd", "max_dims_mm", "max_mass_g", "max_load_w", "min_runtime_h", "ambient_c")



def _tightens(field: str, new: Any, current: Any) -> bool:
    """Whether a design that meets ``new`` also meets ``current``. A second reading may add a limit or tighten
    one; it never loosens what HS already enforces, a default included."""
    if current is None:
        return True
    if field == "max_dims_mm":
        return all(n <= c for n, c in zip(sorted(new, reverse=True), sorted(current, reverse=True)))
    if field in ("min_runtime_h", "ambient_c"):  # a longer runtime and a hotter room are the harder ask
        return new >= current
    return new <= current


_BEYOND_LABELS = (
    ("owned_device", "The client says they own"),
    ("schedule", "Times of day it acts"),
    ("setpoint", "A figure it must reach, hold or stay within"),
    ("actuator", "It must move, heat, pump, light or sound"),
    ("sensor", "It must measure or detect"),
    ("fault", "When something goes wrong"),
)


def _render_second_reading(rec: dict[str, Any]) -> str:
    """The brief's section for the second reader. It adds what the request's own words say and what the two
    readers disagree on; the limits the acceptance suite enforces stay the pattern reader's."""
    lines = [
        "",
        "## What a second reader found in the request",
        "",
        "A language model read the request again. HS kept a fact only when its words are in the request and its "
        "figure is in those words. Where the two readers disagree, the limit above is the patterns' and stays "
        "enforced.",
        "",
    ]
    majority = [r for r in rec.get("open") or [] if r.get("adopted") and r.get("majority") == "model"]
    if majority:
        lines.append("**Limits where the patterns and the second reader disagreed and a third reader settled it. The "
                     "figure two readers gave is the harder ask; it is in the list above and `acceptance.py` enforces "
                     "it in place of what the patterns read.**")
        lines.append("")
        lines += [f"- `{r['field']}`: {json.dumps(r['model'])}, not the patterns' {json.dumps(r['pattern'])} "
                  f"(second reader: \"{r['quote']}\"; third reader: \"{r['third_quote']}\")" for r in majority]
        lines.append("")
    confirmed = [r for r in rec.get("open") or [] if r.get("closed") and not r.get("adopted")]
    if confirmed:
        lines.append("**Limits where the second reader disagreed with the patterns and a third reader gave the "
                     "patterns' figure. Nothing changed.**")
        lines.append("")
        lines += [f"- `{r['field']}`: {json.dumps(r['pattern'])} stays; the second reader alone read {json.dumps(r['model'])}"
                  for r in confirmed]
        lines.append("")
    adopted = [r for r in rec.get("open") or [] if r.get("adopted") and r.get("majority") != "model"]
    if adopted:
        lines.append("**Limits the patterns did not read, taken from the request's own words. They are in the list "
                     "above and `acceptance.py` enforces them.**")
        lines.append("")
        lines += [f"- `{r['field']}`: {json.dumps(r['model'])} (\"{r['quote']}\")" for r in adopted]
        lines.append("")
    looser = [r for r in rec.get("open") or [] if r.get("looser_majority")]
    if looser:
        lines.append("**Confirm these first: two readers of three read a looser limit than the patterns did. HS still "
                     "enforces the patterns' figure, so a design sized to the readers' figure fails until a person "
                     "confirms it.**")
        lines.append("")
        lines += [f"- `{r['field']}`: two readers read {json.dumps(r['model'])} (\"{r['quote']}\"; \"{r['third_quote']}\"); "
                  f"the patterns read {json.dumps(r['pattern'])}, which stays enforced" for r in looser]
        lines.append("")
    open_rows = [r for r in rec.get("open") or [] if not r.get("adopted") and not r.get("closed") and not r.get("looser_majority")]
    unreadable = list(rec.get("unreadable") or [])
    if open_rows or unreadable:
        lines.append("**Open: the two readers do not agree. Say in `design/assembly.md` which reading the design follows.**")
        lines.append("")
        for r in open_rows:
            quote = f' ("{r["quote"]}")' if r.get("quote") else ""
            pattern = "nothing" if r.get("pattern") is None else json.dumps(r["pattern"])
            model = "nothing" if r.get("model") is None else json.dumps(r["model"])
            kept = (f". HS's default {json.dumps(r['default_kept'])} is tighter and stays enforced until a person "
                    "confirms the request's figure") if "default_kept" in r else ""
            third = (f"; a third reader read {'nothing' if r.get('third') is None else json.dumps(r['third'])}, so no two agree"
                     if "majority" in r else "")
            lines.append(f"- `{r['field']}`: the patterns read {pattern}, the second reader {model}{quote}{kept}{third}")
        for u in unreadable:
            fact = u.get("fact") or {}
            quote = f' ("{fact["quote"]}")' if fact.get("quote") else ""
            lines.append(f"- `{u.get('field') or fact.get('kind')}`: {u.get('why')}{quote}")
        lines.append("")
    partial = [d["row"] for d in rec.get("dropped") or []
               if isinstance(d.get("row"), dict) and d["row"].get("kind") in ("size", "mass", "budget", "power_limit",
                                                                                "runtime", "ambient", "wall_limit")
               and d.get("why") != "the quoted words are not in the request" and d["row"].get("quote")]
    if partial:
        lines.append("**In the request's words, but not in a form HS can enforce (a size with one or two sides, a "
                     "figure it could not find in the words). No check covers these; the design must still respect "
                     "them.**")
        lines.append("")
        lines += [f"- {row.get('what') or row['kind']} (\"{row['quote']}\")" for row in partial]
        lines.append("")
    beyond = rec.get("beyond_patterns") or {}
    if any(beyond.get(kind) for kind, _ in _BEYOND_LABELS):
        lines.append("**Stated in the request, with no generated check behind it yet. The design must still do these.**")
        lines.append("")
        for kind, label in _BEYOND_LABELS:
            for f in beyond.get(kind) or []:
                figure = ""
                if f.get("value") is not None:
                    figure = f": {json.dumps(f['value'])}" + (f" {f['unit']}" if f.get("unit") else "")
                    figure += f" ({f['role']})" if f.get("role") else ""
                lines.append(f"- {label}: {f.get('what') or kind}{figure} (\"{f['quote']}\")")
        lines.append("")
    if rec.get("settled"):
        lines.append("Both readers agree on: " + ", ".join(f"`{x}`" for x in rec["settled"]) + ".")
        lines.append("")
    return "\n".join(lines)


def scaffold_job(
    prompt: str,
    out_dir: Path | str,
    *,
    name: str | None = None,
    budget_ntd: float | None = None,
    budget_usd: float | None = None,
    verify_mutants: bool = True,
    reader: Callable[[str], dict[str, Any]] | None = None,
    tiebreak: Callable[[str], dict[str, Any]] | None = None,
    rule_reader: Callable[[str], dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Create a complete, self-verified HS job directory from a plain-English hardware prompt.

    ``reader`` is a second, independent reading of the request (``request_reader.read``). When given, its
    quote-checked facts and its disagreements with the patterns go into ``request_reading.json`` and the brief.
    It supplies a limit only where the patterns read nothing for it, the reader's figure is in the request's own
    words (checked again here) and the figure adds a limit or tightens HS's default. A looser figure, and any
    disagreement between the two readers, changes nothing enforced and is listed as open.

    ``tiebreak`` is a third, independent reading, asked for only when the patterns and the second reader both read
    a limit and differ. Where the third reading gives the second reader's figure, both figures are in the
    request's own words (checked here) and the figure is the harder ask, it replaces the patterns' and the brief
    says so with both quotes. A figure two readers give that is looser than the patterns' changes nothing enforced:
    the row stays open and the brief puts it first for a person to confirm. Where the third reading gives the
    patterns' figure the row is closed with nothing changed. Where it gives neither, the row stays open. The supply
    rail is never taken from a reader.

    ``rule_reader`` (``behaviour_reader.read``) writes down what the machine must do as rules HS runs on the design's
    firmware, whatever kind of machine it is. Without it, or when it finds no rule, HS falls back to the four kinds of
    machine it knows by name (``function_checks``)."""
    scope = scope_prompt(prompt, budget_ntd=budget_ntd, budget_usd=budget_usd)
    slug = _slug(name) if name else scope["slug"]
    job_dir = Path(out_dir).resolve()
    job_dir.mkdir(parents=True, exist_ok=True)
    (job_dir / "design").mkdir(exist_ok=True)

    title = name.strip() if name else prompt.strip().splitlines()[0][:76]
    files = ["job_spec.json", "brief.md", "acceptance.py"]
    second = rec = reading = None
    if reader is not None:
        from . import request_reader

        def checked(reading: dict[str, Any]) -> dict[str, Any]:
            if not reading.get("ran"):
                return reading
            # Whatever the reader says it checked, HS checks here: the words are in this request, the figures are
            # in those words, and the limits are HS's own conversion of the facts that survive.
            kept, dropped = request_reader.verify(prompt, reading.get("facts") or [])
            constraints, unreadable = request_reader.normalise(kept)
            return {**reading, "facts": kept, "dropped": [*(reading.get("dropped") or []), *dropped],
                    "constraints": constraints, "unreadable": unreadable}

        reading = checked(reader(prompt))
        rec = request_reader.reconcile(scope, reading)
        adopted = []
        third = None
        if tiebreak is not None and any(r["status"] == "differ" for r in rec.get("open", [])):
            third = checked(tiebreak(prompt))
            request_reader.tiebreak(rec, scope, third)
            for r in rec.get("open", []):
                if r["status"] != "differ" or not r.get("majority"):
                    continue
                if r["majority"] == "pattern":
                    r["closed"] = "the third reader gives the patterns' figure"
                    continue
                # Two readings of three give this figure, each from words that are in the request. Only then does a
                # figure replace one the patterns read, never the supply rail, and only when it is the harder ask:
                # two models agreeing can be wrong together, and a looser limit lets a design pass that the
                # patterns' reading would have stopped. A looser majority is shown to the person and stays open.
                if r["field"] not in _ADOPTABLE or not r.get("quote") or not r.get("third_quote"):
                    continue
                if not _tightens(r["field"], r["model"], r["pattern"]):
                    r["looser_majority"] = True
                    continue
                was = scope["constraints"].get(r["field"])
                scope["constraints"][r["field"]] = {
                    "value": r["model"], "source": "two readers of three (their words and figures are in the request)",
                    "quote": r["quote"], "third_quote": r["third_quote"], **({"replaces": was} if was else {})}
                r["adopted"] = True
                r["closed"] = "two readers of three give this figure"
                adopted.append(r["field"])
        for r in rec.get("open", []):
            # Only where the patterns read nothing from the request and the second reader's figure is in the
            # request's own words, and only to add a limit or tighten HS's default. Where both read the request and
            # differ, HS does not pick: the patterns' limit stays enforced and the row stays open.
            if r["status"] != "model_only" or r["field"] not in _ADOPTABLE or not r.get("quote"):
                continue
            was = scope["constraints"].get(r["field"])
            default = None if was is None or str(was.get("source", "")).startswith("none") else was["value"]
            if not _tightens(r["field"], r["model"], default):
                r["default_kept"] = default
                continue
            scope["constraints"][r["field"]] = {
                "value": r["model"], "source": "second reader (its words and figure are in the request)",
                "quote": r["quote"], **({"replaces": was} if was else {})}
            r["adopted"] = True
            adopted.append(r["field"])
        (job_dir / "request_reading.json").write_text(
            json.dumps({"reading": reading, "reconciled": rec, **({"third_reading": third} if third is not None else {})},
                       indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        files.append("request_reading.json")
        second = {"ran": bool(rec.get("ran")), "why": rec.get("why"), "settled": rec.get("settled", []),
                  "adopted": adopted,
                  "open": [r["field"] for r in rec.get("open", []) if not r.get("adopted") and not r.get("closed")]
                  + [str(u.get("field") or (u.get("fact") or {}).get("kind")) for u in rec.get("unreadable", [])],
                  "beyond_patterns": {k: len(v) for k, v in (rec.get("beyond_patterns") or {}).items() if v}}
    job_spec = {**scope, "slug": slug, "title": title}
    room = scope["constraints"].get("max_dims_mm") or {}
    room = None if str(room.get("source", "default")).startswith(("default", "none")) else room["value"]  # only a size the client gave
    if form := form_check.spec_for(prompt, scope["domains"], room):  # of a kind HS has real products of: the suite sets the design beside them
        job_spec["form"] = form
    (job_dir / "job_spec.json").write_text(json.dumps(job_spec, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    brief = _render_brief(job_spec, title) + (
        form_check.brief_section(prompt, kinds=form["kinds"] if form else [], limit_mm=room) if "mcad_enclosure" in scope["domains"] else "")
    if rec is not None and rec.get("ran"):
        brief += _render_second_reading(rec)
    function = None
    behaves = rule_reader(prompt) if rule_reader is not None else None
    if behaves is not None and behaves.get("ran") and not (reading is not None and reading.get("ran")):
        reading = {**(reading or {}), "ran": True, "facts": []}  # the rules stand on their own words, with or without the facts
    if reading is not None and reading.get("ran"):
        # What the machine must do, as checks HS writes from the facts whose words it found in the request.
        fn_spec = function_checks.spec_from_facts(reading.get("facts") or [], scope["constraints"], request=prompt)
        if behaves is not None and behaves.get("ran"):
            from . import behaviour_reader

            again = behaviour_reader.verify(prompt, behaves)  # as with the facts, HS checks here whatever the reader says it checked
            ruled = behaviour_reader.spec({**again, "aside": [*(behaves.get("aside") or []), *again["aside"]]}, reading.get("facts") or [], prompt)
            if ruled["class"]:
                fn_spec = {**ruled, "cannot": fn_spec.get("cannot") or []}
        function = {"class": fn_spec.get("class"),
                    **({"rules": [{k: r.get(k) for k in ("id", "says", "quote")} for r in fn_spec["rules"]]} if fn_spec.get("rules") else {}),
                    **({"rules_not_read": behaves.get("why")} if behaves is not None and not behaves.get("ran") else {}), "not_checked": fn_spec.get("not_checked") or [],
                    "declared_only": len(fn_spec.get("declared_only") or []),
                    "cannot": fn_spec.get("cannot") or [],
                    "self_checked": False}  # no reference firmware is generated yet, so no seeded-fault proof per job
        if fn_spec.get("class"):
            (job_dir / "function_spec.json").write_text(json.dumps(fn_spec, indent=2, ensure_ascii=False) + "\n",
                                                        encoding="utf-8")
            files.append("function_spec.json")
            brief += "\n" + function_checks.brief_section(fn_spec)
    (job_dir / "brief.md").write_text(brief, encoding="utf-8")
    (job_dir / "acceptance.py").write_text(_render_acceptance_py(job_spec), encoding="utf-8")

    mutation_check = verify_suite_catches_faults(job_dir, job_spec) if verify_mutants else None
    return {
        "schema": SCHEMA,
        "ok": bool(mutation_check["ok"]) if mutation_check is not None else True,
        "job_dir": str(job_dir),
        "slug": slug,
        "title": title,
        "domains": scope["domains"],
        "constraints": scope["constraints"],
        "salvage_donors": scope["salvage_donors"],
        "checks": scope["checks"],
        "recommended_tools": scope["recommended_tools"],
        "mutation_check": mutation_check,
        "request_reading": second,
        "function_checks": function,
        "files": files,
        "claim_boundary": (
            "Generates a deterministic acceptance suite and verifies it catches planted faults. "
            "No hardware has been designed, fabricated, or bench-tested yet."
        ),
    }


def run_orchestrated_job(
    prompt: str,
    out_dir: Path | str,
    *,
    name: str | None = None,
    budget_ntd: float | None = None,
    budget_usd: float | None = None,
    designer: Callable[[Path, str], dict] | None = None,
    model: str = "gemini-4-hydrogen-high",
    account: str = "a",
    judge_model: str = "",
    judge_account: str = "a",
    turns: int = 8,
    submissions: int = 3,
    timeout_s: int = 600,
    on_turn: Callable[[dict], None] | None = None,
    reader: Callable[[str], dict[str, Any]] | None = None,
    tiebreak: Callable[[str], dict[str, Any]] | None = None,
    review: Callable[[Path, str], str] | None = None,
    rule_reader: Callable[[str], dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """End-to-end Mode B orchestrator: prompt -> verified job/suite -> live tool-using agent loop -> buildability audit.
    With ``reader`` the request is also read by a model, so the job gets its second reading and the function checks HS
    writes from it; without one the suite holds the generic gates only."""
    from . import machine_agent_loop as al
    from . import machine_loop as ml

    scaffold = scaffold_job(prompt, out_dir, name=name, budget_ntd=budget_ntd, budget_usd=budget_usd, verify_mutants=True,
                            reader=reader, tiebreak=tiebreak, rule_reader=rule_reader)
    if not scaffold["ok"]:
        return {"ok": False, "stage": "scaffold_mutation_check", "scaffold": scaffold}
    cannot = (scaffold.get("function_checks") or {}).get("cannot") or []
    if cannot:  # no design can pass, so no designer is asked: the question goes back to the client
        return {"ok": False, "stage": "request_cannot_be_met", "cannot": cannot, "scaffold": scaffold}

    job_dir = Path(scaffold["job_dir"])
    active_designer = designer or ml.agy_designer(model=model, account=account, timeout_s=timeout_s)
    active_judge = al.agy_judge(judge_model, judge_account, timeout_s=min(timeout_s, 300)) if judge_model else None

    loop_res = al.run_agent_loop(
        job_dir,
        active_designer,
        turns=turns,
        submissions=submissions,
        judge=active_judge,
        on_turn=on_turn,
        review=review,
    )
    gate_audit = buildability_gate.audit_design(job_dir / "design") if (job_dir / "design").is_dir() else None
    return {
        "schema": SCHEMA,
        "ok": bool(loop_res.get("ok")) and (gate_audit["ok"] if gate_audit else True),
        "scaffold": scaffold,
        "loop": loop_res,
        "buildability_gate": gate_audit,
        "claim_boundary": (
            "Software-verified design loop output (simulation + deterministic HS gates). "
            "Not physically fabricated, assembled, or bench-tested."
        ),
    }


NOT_COVERED = (
    "A pass means the firmware did what the request's function section lists, in simulation, and the parts list, power "
    "budget and circuit checks hold. It does not mean the parts fit each other, that every part number is right, that "
    "switches other than the ones tested are wired the right way round, or that the designer's own arithmetic is "
    "correct. Nothing was built.")


def plain_result(res: dict[str, Any]) -> str:
    """What happened, in a few lines a person can act on."""
    scaffold = res.get("scaffold") or res
    lines = [f"Job folder: {scaffold.get('job_dir', '')}"]
    checks = scaffold.get("function_checks") or {}
    if checks.get("rules"):
        lines.append("HS will test the design's firmware against these rules, read from the request:")
        lines += [f"  {r['id']}: {r['says']}" for r in checks["rules"]]
    elif checks.get("class"):
        lines.append(f"HS wrote function tests from the request (machine type: {checks['class']}).")
    elif "function_checks" in scaffold:
        reading = scaffold.get("request_reading") or {}
        lines.append("HS wrote no function tests: " + (
            "it does not recognise this machine type." if checks
            else f"the request could not be read ({reading.get('why')})." if reading
            else "the request was not read by a model (add --second-reader).")
            + " A pass only means the parts, files and circuit checks hold.")
    for item in checks.get("not_checked") or []:
        lines.append("  not tested: " + (item if isinstance(item, str) else
                                         f"\"{item.get('quote', '')}\" ({item.get('why', '')})"))
    if res.get("stage") == "request_cannot_be_met":
        lines.append("STOPPED before any design: the request cannot be met as written.")
        lines += [f"  {c if isinstance(c, str) else c.get('why', c)}" for c in res.get("cannot", [])]
    elif res.get("stage"):
        lines.append(f"STOPPED at {res['stage']}: HS could not prove its own tests catch faults; nothing was designed.")
    elif "loop" in res:
        loop = res["loop"]
        lines.append(("PASS: " if res["ok"] else "NOT PASSING: ") + str(loop.get("summary", "")))
        if not res["ok"]:
            last = (loop.get("result") or {}).get("failures") or []
            lines += [f"  {str(f)[:200]}" for f in last[:8]]
            gate = res.get("buildability_gate") or {}
            if gate and not gate.get("ok"):
                lines.append("  the design is not buildable as described (see buildability_gate in --json)")
        odd = (((loop.get("result") or {}).get("report") or {}).get("form") or {}).get("shown_to_person") or []
        if odd:  # never hidden behind a pass
            lines += ["Its size, weight or shape is unlike real products of its kind:", *(f"  {s}" for s in odd)]
        review = loop.get("review")
        if review:
            lines.append(f"A second model read the passing design: {review.get('blocking')} blocking claim(s) "
                         "(claims to check, not part of the verdict; see review in --json)")
        if res["ok"]:
            lines.append(NOT_COVERED)
    else:
        lines.append("Job written; no design was asked for (add --run).")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    import argparse

    ap = argparse.ArgumentParser(
        prog="hs-request",
        description="Turn a client's request in plain words into a job HS can check: a brief, an acceptance suite, and "
                    "(with --second-reader) function tests HS writes from the request. With --run a model then designs "
                    "the machine and HS simulates it until it passes or stops with a reason. " + NOT_COVERED,
        epilog="The designer and readers are models reached through your own sign-ins; HS ships none. "
               "Example: hs-request 'Hold 2 L of soy wax at 65 C in a steel pot; cut the heat if the probe fails' "
               "--out jobs/wax --second-reader --run")
    ap.add_argument("--json", action="store_true", help="print the whole result as JSON instead of a short summary")
    ap.add_argument("prompt", help="Plain-English hardware goal")
    ap.add_argument("--out", required=True, help="Output job directory")
    ap.add_argument("--name", default=None)
    ap.add_argument("--budget-ntd", type=float, default=None)
    ap.add_argument("--budget-usd", type=float, default=None)
    ap.add_argument("--run", action="store_true", help="Also run live machine_agent_loop after scaffolding")
    ap.add_argument("--model", default="gemini-4-hydrogen-high")
    ap.add_argument("--account", default="a")
    ap.add_argument("--judge-model", default="")
    ap.add_argument("--second-reader", action="store_true",
                    help="also read the request with a model; quote-checked facts and disagreements go in the brief")
    ap.add_argument("--reader-model", default="neon")
    ap.add_argument("--tiebreak-model", default="",
                    help="with --second-reader: a model from a different maker than the second reader, asked only when "
                         "the patterns and the second reader both read a limit and differ; a figure two of the three "
                         "give is enforced when it is the harder ask, and shown for confirmation when it is looser")
    ap.add_argument("--review-model", default="",
                    help="with --run: Gemini model (neon) that reads a passing design whole in the owner's browser; its "
                         "blocking claims go back to the designer once, and are reported beside HS's verdict")
    ap.add_argument("--turns", type=int, default=6)
    ap.add_argument("--submissions", type=int, default=2)
    args = ap.parse_args(argv)

    reader = None
    if args.second_reader:
        from . import request_reader

        def reader(text: str) -> dict[str, Any]:
            return request_reader.read(text, model=args.reader_model)
    rule_reader = None
    if args.second_reader:
        from . import behaviour_reader

        def rule_reader(text: str) -> dict[str, Any]:
            return behaviour_reader.read(text, model=args.reader_model)
    tiebreak = None
    if reader is not None and args.tiebreak_model:
        if args.tiebreak_model == args.reader_model:
            ap.error("--tiebreak-model must differ from --reader-model: the same model asked twice is one reader")

        def tiebreak(text: str) -> dict[str, Any]:
            return request_reader.read(text, model=args.tiebreak_model)
    if args.run:
        from . import machine_agent_loop

        res = run_orchestrated_job(
            args.prompt, args.out, name=args.name, budget_ntd=args.budget_ntd, budget_usd=args.budget_usd,
            model=args.model, account=args.account, judge_model=args.judge_model,
            turns=args.turns, submissions=args.submissions, reader=reader, tiebreak=tiebreak, rule_reader=rule_reader,
            review=machine_agent_loop.browser_judge(args.review_model) if args.review_model else None,
        )
    else:
        res = scaffold_job(args.prompt, args.out, name=args.name, budget_ntd=args.budget_ntd, budget_usd=args.budget_usd,
                           reader=reader, tiebreak=tiebreak, rule_reader=rule_reader)
    print(json.dumps(res, indent=2, ensure_ascii=False) if args.json else plain_result(res))
    return 0 if res["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
