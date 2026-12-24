"""Questions to the splice maps: what a device gives, who has a function, what happens without a part, how two devices join.

    python -m hardware_splicer.splice_map device "dead laptop"
    python -m hardware_splicer.splice_map need "a motor with a position sensor"
    python -m hardware_splicer.splice_map without phone-android-cracked battery cameras
    python -m hardware_splicer.splice_map join phone-android-cracked phone-android-cracked --want screen
    python -m hardware_splicer.splice_map ask "Android phone without battery and cameras: does it run?"

An answer holds only what a map says, with the kind of evidence and the model it was seen on. Where no map says it, the answer is "not known"
and the cheapest way to find out. Nothing is concluded from two findings that nobody has seen together, and no language model is asked.
"""
from __future__ import annotations

import re
from typing import Any

from . import household
from .splice_map import GIVES, KINDS, maps

SCHEMA = "hs.splice_answer.v1"
RULE = "From the maps alone, seen on the models named. The device in hand may differ; nothing here was tried on it."

_WORDS = tuple((re.compile(rf"\b(?:{words})\b", re.I), tag) for words, tag in (
    (r"screens?|displays?|monitors?|panels?|lcds?|oleds?", "screen"), (r"touch(?:screen)?|digiti[sz]er", "touch"),
    (r"computers?|main ?boards?|motherboards?|processors?|cpus?|soc|linux|runs? (?:apps?|programs?)", "computer"), (r"wi-?fi|wlan|wireless", "wifi"), (r"bluetooth", "bluetooth"),
    (r"sims?(?: ?cards?)?|modems?|4g|5g|lte|cellular|mobile (?:network|data)", "mobile network"), (r"ethernet|lan|network switch|wired network", "wired network"),
    (r"cameras?|webcams?", "camera"), (r"micro?phones?|mics?", "microphone"), (r"(?:loud)?speakers?", "speaker"), (r"batter(?:y|ies)|cells?|accus?", "battery"),
    (r"charg(?:er|ers|ing|es?)", "battery charger"), (r"(?:power|supply|supplies|electricity|psu)(?! (?:tool|button|key|bank))|fed|powered|runs? (?:on|off|from)|charged", "power supply"), (r"motor (?:driver|controller)s?|h-?bridge|speed control(?:ler)?", "motor driver"),
    (r"motors?(?! (?:driver|controller))", "motor"), (r"position (?:sensor|feedback)s?|encoders?|knows? where it is", "position sensor"), (r"gear ?box(?:es)?|gears?", "gearbox"),
    (r"straight[- ]line|linear (?:motion|axis|rail)|rails?|belts?|lead ?screws?|carriage", "straight-line motion"), (r"keyboards?|keys", "keyboard"), (r"buttons?|triggers?|switches", "buttons"),
    (r"touch ?pads?|track ?pads?|mouse", "pointer"), (r"storage|disks?|ssds?|hard drives?|memory cards?", "storage"), (r"accelerometers?|gyro(?:scope)?s?|motion sensors?|tilt", "motion sensor"),
    (r"light sensors?|optical sensors?|photo ?(?:sensor|interrupter)s?", "light sensor"), (r"lamps?|leds?|flash ?lights?|torch|light(?! sensor)", "light"), (r"fans?|blowers?", "fan"), (r"heat ?(?:sinks?|pipes?)", "heat sink"),
    (r"pumps?", "pump"), (r"hinges?", "hinge"), (r"cases?|frames?|enclosures?|housings?", "case"), (r"antennas?|aerials?", "antenna"), (r"usb (?:ports?|hubs?)", "usb ports"), (r"chucks?", "chuck"),
    (r"paper feed|feed rollers?|rollers?", "paper feed"), (r"vibrat(?:ion|or|ing)(?: motors?)?", "vibration")))
_CHINESE = (("螢幕|屏幕|顯示", "screen"), ("觸控", "touch"), ("電池", "battery"), ("相機|鏡頭|攝影", "camera"), ("喇叭|揚聲器", "speaker"), ("麥克風", "microphone"), ("馬達|電機", "motor"), ("編碼器|位置感測", "position sensor"),
            ("電腦|主機板", "computer"), ("無線網路|無線", "wifi"), ("鍵盤", "keyboard"), ("充電", "battery charger"), ("電源供應|變壓器", "power supply"), ("風扇", "fan"), ("SIM", "mobile network"))
# What the donor catalogue calls the same function, for the devices that have no map yet.
_CATALOGUE = {"screen": ("display",), "camera": ("camera",), "computer": ("wifi_compute", "linux_host", "router_linux"), "wifi": ("wifi_compute", "router_linux"), "wired network": ("router_linux",),
              "speaker": ("speaker_mic",), "microphone": ("speaker_mic",), "battery": ("battery_pack",), "battery charger": ("charger_5v",), "power supply": ("power_supply_mains", "charger_5v", "high_current_dc_12v", "high_current_dc_24v"),
              "motor": ("drive_motors", "drive_motors_encoded", "high_power_drive", "worm_gear_motor_12v", "brushed_gearmotor_tool", "dc_motor_axis"), "position sensor": ("drive_motors_encoded", "dc_motor_axis"), "gearbox": ("drive_motors", "worm_gear_motor_12v", "brushed_gearmotor_tool"),
              "motor driver": ("motor_controller",), "straight-line motion": ("stepper_linear", "dc_motor_axis"), "keyboard": ("keyboard",), "fan": ("cooling_blower", "suction_fan"), "pump": ("pump", "submersible_motor"), "chuck": ("brushed_gearmotor_tool",)}
_DEVICES = (("tool-battery-pack", r"(?:tool|drill|makita|bosch|dewalt|milwaukee|ryobi|1[0-9](?:\.\d)? ?v|20 ?v)(?:'s)? (?:battery|batteries)(?: packs?)?"), ("phone-android-cracked", r"(?:android |cracked |old |smart ?)*(?:phones?|smartphones?|androids?)(?: [ab]\b)?|handys?"),
            ("laptop", r"laptops?|notebooks?(?: computers?)?"), ("inkjet-printer", r"(?:inkjet |photo )?printers?|inkjets?"), ("wifi-router", r"(?:wi-?fi |wireless )?routers?|access points?"), ("cordless-drill-dead-battery", r"(?:cordless )?drills?"))
_LESS = re.compile(r"\b(?:without|leave out|leaving out|left out|remove|removing|take out|takes? off|lose|loses|losing|minus|no)\b(?P<what>[^?:;.]*)", re.I)
_ORDER = ("fits", "depends", "not known", "does not fit")
_FEEDS = frozenset({"power supply", "battery"})  # asked for as one: "gets its power from the other phone" is that phone's battery or its socket
_EASE = {"yes": 0, "with a bought driver": 1, "with its own board": 2, "no": 3}


class AskError(ValueError):
    """A question no map can take, with what can be asked instead."""


def functions(text: str) -> list[str]:
    """The functions a text names, in its order: "a computer with Wi-Fi" is computer, wifi."""
    found = [(m.start(), m.end(), tag) for pattern, tag in _WORDS for m in pattern.finditer(text)]
    found += [(m.start(), m.end(), tag) for words, tag in _CHINESE for m in re.finditer(words, text)]
    found += [(m.start(), m.end(), tag) for tag in GIVES for m in re.finditer(rf"\b{re.escape(tag)}\b", text, re.I)]
    # "touch screen", "battery charger", "light sensor" are one thing to ask for: a word inside a longer name does not count
    found = [f for f in found if not any(o[2] != f[2] and o[0] <= f[0] and f[1] <= o[1] and o[1] - o[0] > f[1] - f[0] for o in found)]
    return list(dict.fromkeys(tag for _, _, tag in sorted(found)))


def _supply(text: str) -> dict[str, Any]:
    """The volts and amps somebody names: "a 24 V supply for 2 A"."""
    v, a = (re.search(rf"(?<![\w.])(\d+(?:\.\d+)?) ?{u}\b", text) for u in ("V", "A"))
    return {"figures": {k: float(m.group(1)) for k, m in (("v", v), ("a_max", a)) if m}}


def device_id(name: str) -> str:
    """The map a person's words mean. AskError where HS has none."""
    from .builds import match_donor

    have, said = maps(), name.strip()
    if said in have:
        return said
    english, found = household.english(said), (match_donor(said) or {}).get("id")
    named = next((d for d, words in _DEVICES if d in have and re.search(rf"\b(?:{words})", english, re.I)), None)
    if found in have and named != "tool-battery-pack":
        return str(found)
    # the catalogue's laptop battery has no map of its own; the laptop's map has it. A 3D printer stays without one.
    if named and found in (None, named, "laptop-battery-pack") or named == "tool-battery-pack":
        return str(named)
    raise AskError(f"HS has no splice map of {said!r}" + (f"; its donor catalogue knows {found} without one" if found else "") + f". Maps: {', '.join(have) or 'none'}")


def for_donor(donor: Any) -> dict[str, Any] | None:
    """The map of a catalogue device, or None."""
    return maps().get(str(donor)) if donor else None


# ------------------------------------------------------------------------------------------------ evidence

def proof(m: dict[str, Any], refs: Any) -> dict[str, Any]:
    """What a claim rests on: the best kind of evidence it has, and each piece with its model and page."""
    rows = [(r, m["evidence"][r]) for r in refs or [] if r in (m.get("evidence") or {})]
    rows.sort(key=lambda x: KINDS.index(x[1]["kind"]))
    return {"rests_on": rows[0][1]["kind"] if rows else "nothing", "evidence": [
        f"{e['kind']}, {e.get('model') or 'general'}: {e['url']}" if e.get("url") else f"{e['kind']}: {e['says']}" for _, e in rows]}


def _claim(m: dict[str, Any], row: dict[str, Any], *keys: str) -> dict[str, Any]:
    return {**{k: row[k] for k in keys if row.get(k) not in (None, [], "")}, **proof(m, row.get("evidence"))}


def _module(m: dict[str, Any], x: dict[str, Any], full: bool = False) -> dict[str, Any]:
    needs = [_claim(m, n, "what", "by", "instead_of", "say", "figures") if full else {k: n[k] for k in ("what", "by", "instead_of", "say", "figures") if n.get(k) not in (None, "", {})} for n in x["needs"]]
    return {"id": x["id"], "name": x["name"], "function": x["function"], "gives": x["gives"], "alone": x["alone"], "say": x["say"], "needs": needs,
            **({"offers": [_claim(m, o, "what", "by", "say", "figures") for o in x.get("offers") or []]} if full else {}),
            "how_out": x["how_out"], "joined": x["joined"], **({"size_mm": x["size_mm"]} if x.get("size_mm") else {}), "models": x["models"], **proof(m, x["evidence"])}


def open_tests(m: dict[str, Any], about: set[str]) -> list[dict[str, Any]]:
    """The open questions about these modules or splices, cheapest first."""
    rows = [q for q in m["open"] if about & set(q["matters_for"])]
    return sorted(rows, key=lambda q: (q["ntd"], q["minutes"]))


def _splice(m: dict[str, Any], s: dict[str, Any]) -> dict[str, Any]:
    tests = open_tests(m, {s["function"]})
    return {**_claim(m, s, "function", "keep", "leave_out", "supply", "control", "limits", "effort"), "done_before": s.get("done_before") or "nobody found",
            **({"first_find_out": [q["question"] for q in tests]} if tests else {})}


# ------------------------------------------------------------------------------------------------ the four questions

def device(name: str, modules: list[str] | tuple[str, ...] = ()) -> dict[str, Any]:
    """What a device gives. With ``modules``: everything the map says of those, with every piece of evidence."""
    m = maps()[device_id(name)]
    head = {"schema": SCHEMA, "asked": "device", "device": m["id"], "name": m["name"], "covers": m["covers"], "examined": [e["model"] for e in m["examined"]]}
    if modules:
        picked, unknown, built_in = pick(m, modules)
        ids = {*picked, *built_in.values()}
        return {**head, "modules": [_module(m, x, True) for x in m["modules"] if x["id"] in ids], "without": [_claim(m, w, "remove", "then", "say", "models") for w in m["without"] if ids & set(w["remove"])],
                "splices": [_splice(m, s) for s in m["splices"] if ids & set(s["keep"])], "open": open_tests(m, ids), "not_in_map": unknown, "rule": RULE}
    return {**head, "modules": [_module(m, x) for x in m["modules"]], "without": [_claim(m, w, "remove", "then", "say", "models") for w in m["without"]],
            "splices": [_splice(m, s) for s in m["splices"]], "hazards": [_claim(m, h, "say", "rule") for h in m["hazards"]], "open": sorted(m["open"], key=lambda q: (q["ntd"], q["minutes"])), "rule": RULE}


def need(words: str) -> dict[str, Any]:
    """Which devices give a function, easiest first: a splice that keeps every module asked for, or the modules by themselves."""
    tags, supply = functions(words), _supply(words)
    if not tags:
        raise AskError(f"no function HS knows in {words!r}; it knows {', '.join(GIVES)}")
    from .junk_catalogue import catalogue

    ways = []
    for m in maps().values():
        by_tag = {t: [x for x in m["modules"] if t in x["gives"]] for t in tags}
        if not all(by_tag.values()):
            continue
        givers = {x["id"] for xs in by_tag.values() for x in xs}
        splices = [s for s in m["splices"] if all(any(x["id"] in s["keep"] for x in xs) for xs in by_tag.values())]
        splices.sort(key=lambda s: -len(set(functions(s["function"])) & set(tags)))
        one = next((x for x in m["modules"] if set(tags) <= set(x["gives"])), None)
        chosen = [one] if one else list({xs[0]["id"]: xs[0] for xs in by_tag.values()}.values())
        best = min(KINDS.index(proof(m, x["evidence"])["rests_on"]) if x["evidence"] else 9 for x in chosen)
        # what hangs on another chosen module has the board it needs
        ids = {x["id"] for x in chosen}
        free = [x for x in chosen if x["alone"] in ("yes", "with a bought driver") or not any(x["id"] in y["joined"]["to"] or y["id"] in x["joined"]["to"] for y in chosen if y is not x)]
        hard = max(free or chosen, key=lambda x: _EASE[x["alone"]])
        given = [{"from": x["id"], **_claim(m, o, "by", "say", "figures"), **dict(zip(("verdict", "why"), fits(supply, o)))} for x in m["modules"] for o in x.get("offers") or [] if o["what"] == "power"] if supply["figures"].get("v") and _FEEDS & set(tags) else []
        given = _ranked(given)
        ways.append(((_ORDER.index(given[0]["verdict"]) if given else 0, _EASE[hard["alone"]], best, len(chosen)), {
            "device": m["id"], "name": m["name"], "modules": [_module(m, x) for x in chosen], **({"also_gives_it": sorted(givers - {x["id"] for x in chosen})} if givers - {x["id"] for x in chosen} else {}),
            "how_hard": {"yes": "it works by itself", "with a bought driver": "it needs a bought driver", "with its own board": "keep it with its own board", "no": "not outside the device"}[hard["alone"]],
            **({"supply": given[:2]} if given else {}), "as_a_splice": [_splice(m, s) for s in splices[:2]], "find_out": open_tests(m, ids)[:3]}))
    ways.sort(key=lambda w: w[0])
    keys = [set(_CATALOGUE.get(t, ())) for t in tags]
    unmapped = [{"device": d["id"], "name": d["name"], "says": "; ".join(f"{k}: {v}" for k, v in d["gives"].items() if any(k in ks for ks in keys))}
                for d in catalogue()["devices"] if d["id"] not in maps() and all(ks & set(d.get("gives") or {}) for ks in keys)]
    return {"schema": SCHEMA, "asked": "need", "functions": tags, "ways": [w for _, w in ways], "catalogue_only": unmapped,
            **({} if ways else {"not_known": f"no mapped device gives {' and '.join(tags)}" + ("" if not unmapped else "; the catalogue names some, without what they need")}), "rule": RULE}


def pick(m: dict[str, Any], words: list[str] | tuple[str, ...]) -> tuple[list[str], list[str], dict[str, str]]:
    """(module ids, what fits none, what is built into a module and cannot be meant by itself) for a person's words: an id, a name, or a function.
    "Wi-Fi" is no part of a phone that somebody can take out; it is on the main board, and taking that for the answer would be another question."""
    ids: list[str] = []
    unknown: list[str] = []
    built_in: dict[str, str] = {}
    flat = lambda t: " ".join(w[:-1] if w.endswith("s") and len(w) > 3 else w for w in re.findall(r"[a-z0-9]+", str(t).lower()))  # noqa: E731
    for word in words:
        said, tags = flat(word), functions(str(word))
        hits = ([x for x in m["modules"] if flat(x["id"]) == said] or [x for x in m["modules"] if len(said) > 2 and said in flat(x["id"])] or [x for x in m["modules"] if tags and tags[0] in x["gives"]]
                or [x for x in m["modules"] if said and re.search(rf"\b{re.escape(said)}\b", flat(x["name"]))])
        within = [x for x in hits if "computer" in x["gives"] and tags and tags[0] != "computer" and said not in flat(x["id"])]
        built_in.update({str(word).strip(): x["id"] for x in within})
        ids += [x["id"] for x in hits if x not in within and x["id"] not in ids]
        if not hits:
            unknown.append(str(word))
    return ids, unknown, built_in


def _seen_on(row: dict[str, Any], model: str) -> bool:
    words = set(re.findall(r"[a-z0-9]+", model.lower()))
    return not words or any(words <= set(re.findall(r"[a-z0-9]+", str(x).lower())) for x in row["models"])


def without(name: str, remove: list[str] | tuple[str, ...], model: str = "") -> dict[str, Any]:
    """Whether the rest runs with these modules taken out, and what has to stay."""
    m = maps()[device_id(name)]
    gone, unknown, inside = pick(m, remove)
    if not gone and not inside:
        raise AskError(f"the map of {m['id']} has no module like {', '.join(map(str, remove)) or 'nothing'}; it has {', '.join(x['id'] for x in m['modules'])}")
    rows = [w for w in m["without"] if set(w["remove"]) <= set(gone)]
    here = [w for w in rows if _seen_on(w, model)]
    exact = [w for w in here if set(w["remove"]) == set(gone)]
    said = {w["then"] for w in exact}
    stops = [w for w in here if w["then"] == "stops"]
    alone = {i for w in here if w["then"] in ("works", "works less well") for i in w["remove"]}
    built_in = [f"{word} (part of {i})" for word, i in inside.items()] + [x["id"] for x in m["modules"] if x["id"] in gone and "part of the main board" in (x["joined"]["how"] if isinstance(x["joined"]["how"], list) else [x["joined"]["how"]])]
    unsure = sorted({i for w in here if w["then"] == "not known" for i in w["remove"]} - alone)
    unsaid = [i for i in gone if i not in alone and i not in unsure]
    if not gone:
        then, why = "cannot come out", f"{' and '.join(built_in)}: it stays, and can at most be switched off"
    elif len(said) == 1:
        then, why = exact[0]["then"], exact[0]["say"]
    elif said:
        then, why = "depends on the model", "; ".join(f"{', '.join(w['models'])}: {w['then']}" for w in exact)
    elif stops and any(set(w["remove"]) == set(stops[0]["remove"]) and w["then"] != "stops" for w in here):
        then, why = "depends on the model", "; ".join(f"without {' and '.join(w['remove'])}, {', '.join(w['models'])}: {w['then']}" for w in here if set(w["remove"]) == set(stops[0]["remove"]))
    elif stops:
        then, why = "stops", f"already without {' and '.join(stops[0]['remove'])}: {stops[0]['say']}"
    elif rows and not here:
        then, why = "not known", f"nothing in the map was seen on {model}; what other models did is under `parts`"
    elif set(gone) <= alone:
        then, why = "not known", f"each of {', '.join(gone)} has been left out on its own; nobody has shown all of them gone at once"
    else:
        then, why = "not known", "; ".join(filter(None, [f"nobody has shown it without {', '.join(unsure)} (see parts)" if unsure else "", f"the map says nothing about running without {', '.join(unsaid)}" if unsaid else ""]))
    tests = open_tests(m, set(gone))
    must = [w for w in m["without"] if len(w["remove"]) == 1 and w["then"] == "stops" and _seen_on(w, model)]
    told = {i for w in m["without"] for i in w["remove"]}
    out: dict[str, Any] = {"schema": SCHEMA, "asked": "without", "device": m["id"], **({"model": model} if model else {}), "removed": gone or list(inside), "then": then, "why": why,
           "parts": [_claim(m, w, "remove", "then", "say", "models") for w in (exact or rows)],
           "must_stay": [_claim(m, w, "remove", "say", "models") for w in must], "nobody_says": [x["id"] for x in m["modules"] if x["id"] not in told and x["id"] not in gone],
           **({"cannot_come_out": built_in} if built_in else {}), **({"not_in_map": unknown} if unknown else {})}
    if gone and (len(said) != 1 or then == "not known" or {proof(m, w["evidence"])["rests_on"] for w in exact} == {"inferred"}):
        out["find_out"] = tests or [{"question": f"Does it start and stay on without {' and '.join(gone)}?", "cheapest_test": "Take them out one at a time and start it after each, on the very device; stop at the first that keeps it from starting.",
                                     "note": "no test for this is written in the map"}]
    return {**out, "rule": RULE}


def _range(figures: dict[str, Any], unit: str) -> list[float]:
    """The lowest and highest supply voltage (or current) in a claim's figures, in V or A. ``v`` and ``a_peak`` are the supply's; ``logic_v`` is not."""
    from .splice_map import unit_of

    found = []
    for name, value in (figures or {}).items():
        scale = {unit: 1.0, "m" + unit: 0.001}.get(name.lower().split("_")[0]) if unit_of(name) else None
        if scale:
            found += [float(v) * scale for v in (value if isinstance(value, list) else [value])]
    return [min(found), max(found)] if found else []


def fits(asked: dict[str, Any], given: dict[str, Any]) -> tuple[str, str]:
    """(fits | does not fit | depends | not known, why) for a supply that is asked for and one that is offered."""
    wants, has = asked.get("figures") or {}, given.get("figures") or {}
    v, w, a, b = _range(wants, "v"), _range(has, "v"), _range(wants, "a"), _range(has, "a")
    if not v or not w:
        return "not known", "no voltage is given for " + ("either" if not v and not w else "what is asked" if not v else "what is offered")
    low, high = (v[0] * 0.95, v[1] * 1.05) if v[0] == v[1] else v
    says = lambda r, u: f"{r[0]:g} {u}" if r[0] == r[1] else f"{r[0]:g} to {r[1]:g} {u}"  # noqa: E731
    if w[0] > high or w[1] < low:
        return "does not fit", f"it asks {says(v, 'V')} and is offered {says(w, 'V')}; it needs a converter"
    if not a or not b:
        return "depends", f"the voltage fits ({says(w, 'V')}); no current is given for " + ("either" if not a and not b else "what is asked" if not a else "what is offered")
    if b[1] < a[1]:
        short = f"it asks up to {a[1]:g} A and is offered {b[1]:g} A at most"
        least = _range({k: x for k, x in wants.items() if "min" in k or "peak" in k}, "a")
        return ("does not fit", short) if least and b[1] < least[1] else ("depends", short + "; whether it gets by on less is not shown")
    if w[0] < low or w[1] > high or b[0] < a[1]:
        return "depends", f"it asks {says(v, 'V')} at up to {a[1]:g} A; it is offered {says(w, 'V')}, {says(b, 'A')}, which is enough only at the right end"
    return "fits", f"it asks {says(v, 'V')} at up to {a[1]:g} A and is offered {says(w, 'V')}, {says(b, 'A')}"


def _ranked(offers: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Best first. An offer without a figure says less than any with one, so it counts only where there is no other."""
    return sorted([o for o in offers if o["verdict"] != "not known"] or offers, key=lambda o: _ORDER.index(o["verdict"]))


def _same_way(a: Any, b: Any) -> bool:
    common = {"a", "the", "or", "and", "port", "socket", "plug", "contacts", "connector", "cable", "2", "3", "0"}
    words = [set(re.findall(r"[a-z0-9]+", str(x or "").lower().replace("wi-fi", "wifi").replace("type-c", "c").replace("usb-c", "usbc").replace("usb-a", "usba").replace("micro-usb", "usbmicro"))) - common for x in (a, b)]
    return bool(words[0] & words[1])


def join(receiver: str, giver: str, want: str) -> dict[str, Any]:
    """``receiver`` gets ``want`` out of ``giver``: what is kept, how they connect, and what nobody knows."""
    a, b = maps()[device_id(receiver)], maps()[device_id(giver)]
    tags = functions(want)
    if not tags:
        raise AskError(f"no function HS knows in {want!r}; it knows {', '.join(GIVES)}")
    if set(tags) <= _FEEDS | {"battery charger"}:
        tags = sorted(_FEEDS)
    givers = [x for x in b["modules"] if set(tags) & set(x["gives"]) or _FEEDS <= set(tags) and any(o["what"] == "power" for o in x.get("offers") or [])]
    if not givers:
        return {"schema": SCHEMA, "asked": "join", "receiver": a["id"], "giver": b["id"], "want": tags, "ways": [], "not_known": [f"no module of {b['id']} gives {' or '.join(tags)}"], "rule": RULE}
    by_id = {x["id"]: x for x in b["modules"]}
    routes = [(s, [by_id[i] for i in s["keep"] if i in by_id]) for s in b["splices"] if {x["id"] for x in givers} & set(s["keep"])]
    # The splice that is about this function first, then the one that others have done. A module kept for something else is not a way to get this one.
    about = [r for r in routes if set(tags) & set(functions(r[0]["function"]))]
    routes = sorted(about or routes, key=lambda r: r[0].get("done_before") is None)[:3]
    ways = [_route(a, b, s, kept, givers) for s, kept in routes] or [_route(a, b, None, [x], givers) for x in givers]
    unknown = [q for w in ways for q in w.pop("_open")]
    feeds = _feeds(a, b) if _FEEDS <= set(tags) else []
    if feeds:
        for w in ways:
            w["links"], w["supply_from_receiver"] = [], "not asked: it is the receiver that is fed"
    return {"schema": SCHEMA, "asked": "join", "receiver": a["id"], "giver": b["id"], "want": tags, **({"feeds": feeds} if feeds else {}), "ways": ways,
            "not_known": list({q["question"]: {k: q[k] for k in ("question", "cheapest_test", "minutes", "ntd", "if_yes", "if_no")} for q in unknown}.values()), "rule": RULE}


def alternatives(needs: list[dict[str, Any]]) -> list[list[dict[str, Any]]]:
    """The needs of one module, those that can stand in for each other together: its socket ``instead_of`` its battery contacts."""
    groups: list[list[dict[str, Any]]] = []
    for n in needs:
        mine = next((g for g in groups if any(n.get("instead_of") and n["instead_of"] == o.get("by") or o.get("instead_of") and o["instead_of"] == n.get("by") for o in g)), None)
        if mine is None:
            groups.append([n])
        else:
            mine.append(n)
    return groups


_WAY_IN = re.compile(r"\b(?:usb|socket|plug|mains|wall|adapter|jack|charger|charging)\b", re.I)


def met_outside(kept: list[dict[str, Any]]) -> list[tuple[dict[str, Any], dict[str, Any]]]:
    """(module, need) for every need the modules kept together do not meet for each other. A map does not say it need by need, so this goes by what it
    does say: a need is met inside where its ``by`` names a kept module, where a kept neighbour offers a supply that may fit, or where the module hangs on
    the kept board and the need is not a way in from outside such as a USB socket. The board the others hang on has to be fed and served from outside.
    A board is met only by a board: a battery pack's contacts are no fuse and no cut-off."""
    ids = {x["id"] for x in kept}
    by_id = {x["id"]: x for x in kept}
    joined = {x["id"]: {i for i in x["joined"]["to"] if i in ids} | {y["id"] for y in kept if x["id"] in y["joined"]["to"]} for x in kept}
    hub = max(ids, key=lambda i: (sum(i in y["joined"]["to"] for y in kept), "computer" in by_id[i]["gives"], len(by_id[i]["joined"]["to"]), i)) if ids else ""

    def inside(x: dict[str, Any], n: dict[str, Any]) -> bool:
        by = str(n.get("by") or "")
        if any(re.search(rf"\b{re.escape(i.replace('_', ' '))}\b", by, re.I) for i in ids - {x["id"]}):
            return True
        if n["what"] == "power" and any(o["what"] == "power" and fits(n, o)[0] != "does not fit" for y in kept if y["id"] in joined[x["id"]] for o in y.get("offers") or []):
            return True
        if n["what"] == "its own board":
            return any({"computer", "motor driver"} & set(by_id[i]["gives"]) or i.endswith("board") for i in joined[x["id"]])
        return x["id"] != hub and bool(joined[x["id"]]) and not (n["what"] == "power" and _WAY_IN.search(by))

    return [(x, n) for x in kept for n in x["needs"] if not inside(x, n)]


def _feeds(a: dict[str, Any], b: dict[str, Any]) -> list[dict[str, Any]]:
    """What the receiver's modules ask as supply, each with what the giver has for it."""
    out = []
    for x in a["modules"]:
        for n in x["needs"]:
            if n["what"] != "power" or not _range(n.get("figures") or {}, "v") or _range(n["figures"], "v")[1] >= 100:
                continue
            offers = [{"from": y["id"], **_claim(b, o, "by", "say", "figures"), **dict(zip(("verdict", "why"), fits(n, o)))} for y in b["modules"] for o in y.get("offers") or [] if o["what"] == "power"]
            out.append({"for": x["id"], "asks": "power", **_claim(a, n, "by", "instead_of", "say", "figures"), "giver_offers": _ranked(offers)[:2]})
    return out


def _route(a: dict[str, Any], b: dict[str, Any], splice: dict[str, Any] | None, kept: list[dict[str, Any]], givers: list[dict[str, Any]]) -> dict[str, Any]:
    ids = {x["id"] for x in kept}
    offers = [(x["id"], o) for x in a["modules"] for o in x.get("offers") or []]
    links = []
    for x, n in met_outside(kept):
        if n["what"] in ("power", "signal"):
            row = {"for": x["id"], "asks": n["what"], **_claim(b, n, "by", "instead_of", "say", "figures")}
            able = [(i, o) for i, o in offers if (o["what"] == "power") == (n["what"] == "power") and (n["what"] != "power" or not n.get("by") or _same_way(n["by"], o["by"]) or _range(o.get("figures") or {}, "v"))]
            if n["what"] == "signal":
                able = [(i, o) for i, o in able if o["what"] in ("picture", "sound", "data", "network") and _same_way(n.get("by") or n["say"], o["by"])]
            met = []
            for i, o in able:
                verdict, why = fits(n, o) if n["what"] == "power" else ("depends", "both name the same kind of link; whether the two ends understand each other is not shown by that")
                if n["what"] == "power" and verdict == "fits" and n.get("by") and not _same_way(n["by"], o["by"]):
                    verdict, why = "depends", why + f"; it goes in by {n['by']} and comes out by {o['by']}, so somebody has to make that link"
                met.append({"from": i, **_claim(a, o, "by", "say", "figures"), "verdict": verdict, "why": why})
            met = _ranked(met)
            links.append({**row, "receiver_offers": met[:3] or f"the map of {a['id']} names nothing for this"})
    # of the ways to feed one thing the best counts, of several things to feed the worst
    power = [min((n["verdict"] for n in g), key=_ORDER.index) for x in dict.fromkeys(link["for"] for link in links)
             for g in alternatives([{**link, "verdict": link["receiver_offers"][0]["verdict"] if isinstance(link["receiver_offers"], list) else "not known"} for link in links if link["asks"] == "power" and link["for"] == x])]
    known = {splice["function"], *(x["id"] for x in givers if x["id"] in ids)} if splice else ids
    return {**(_splice(b, splice) if splice else {"function": f"{kept[0]['name']} by itself", "keep": sorted(ids), "alone": kept[0]["alone"], "say": kept[0]["say"], **proof(b, kept[0]["evidence"])}),
            "supply_from_receiver": max(power, key=_ORDER.index) if power else "not asked: the map names no supply that has to come from outside", "links": links, "_open": open_tests(b, known)}


# ------------------------------------------------------------------------------------------------ in a sentence

def ask(text: str) -> dict[str, Any]:
    """One question in words. ``understood`` in the answer says which of the four questions HS took it for."""
    english = household.english(text) if not re.search(r"[a-z]{3}", text, re.I) else text
    named, rest = [], english
    for ident, words in _DEVICES:
        for hit in re.finditer(rf"\b(?:{words})", rest, re.I):
            named.append((hit.start(), hit.end(), ident))
        rest = re.sub(rf"\b(?:{words})", lambda h: " " * len(h.group(0)), rest, flags=re.I)  # what is left names functions, not devices
    named.sort()
    have = maps()
    known = [n for n in named if n[2] in have]
    less = _LESS.search(rest)
    if less and known and (gone := _listed(less["what"], have[known[0][2]])):
        return {"understood": f"{known[0][2]} without {', '.join(gone)}", **without(known[0][2], gone)}
    tags = functions(rest)
    if len(known) >= 2 and not tags:  # "the router gets a drill battery" names the function in the device
        tags = next((t for k in reversed(known) if (t := functions(english[k[0]:k[1]]))), [])
    if len(known) >= 2 and tags:
        first, second = known[0], known[-1]
        between = english[first[1]:second[0]]
        # "A gets B's screen", "A with the screen of B"; else the thing named first serves the second: "phone as a screen for the laptop"
        takes = re.search(r"\b(?:gets?|takes?|uses?|borrows?|with|has|needs?|from|show(?:s|n)? on|runs? on)\b", between, re.I) and not re.search(r"\b(?:as|for|become|be)\b", between, re.I)
        receiver, giver = (first, second) if takes else (second, first)
        return {"understood": f"{receiver[2]} gets {', '.join(tags)} out of {giver[2]}", **join(receiver[2], giver[2], " and ".join(tags))}
    if known and (not tags or re.search(r"\b(?:what|which)\b.*\b(?:out|give|take|use|inside|parts?)\b", text, re.I)):
        return {"understood": f"what {known[0][2]} gives", **device(known[0][2])}
    if known and tags:
        return {"understood": f"{', '.join(tags)} of {known[0][2]}", **device(known[0][2], tags)}
    if tags:
        return {"understood": f"who gives {' and '.join(tags)}", **need(rest)}
    try:
        return {"understood": "what it gives", **device(text)}
    except AskError as exc:
        raise AskError(f"{exc}. Ask by device, by function, 'DEVICE without PART and PART', or 'DEVICE gets DEVICE's PART'") from None


def _listed(text: str, m: dict[str, Any]) -> list[str]:
    """The modules named in "its battery, cameras and speaker", as this map calls them."""
    ids, _, built_in = pick(m, [w for w in re.split(r",|\band\b|\bor\b|&|/", re.sub(r"\b(?:its|the|a|an|any|all|both|their)\b", " ", text, flags=re.I)) if w.strip()])
    return [*ids, *built_in]


def answer(args: dict[str, Any]) -> dict[str, Any]:
    """The same questions with their fields named, as an agent asks them."""
    listed = lambda v: [str(x) for x in (v if isinstance(v, list) else [v] if v else [])]  # noqa: E731
    if args.get("ask"):
        return ask(str(args["ask"]))
    if args.get("need"):
        return need(str(args["need"]))
    if not args.get("device"):
        raise AskError(f"give ask, need or device; there are maps of {', '.join(maps()) or 'nothing yet'}")
    if args.get("from_device") or args.get("want"):
        if not (args.get("from_device") and args.get("want")):
            raise AskError("joining two devices takes device (the one that gets it), from_device and want")
        return join(str(args["device"]), str(args["from_device"]), str(args["want"]))
    if args.get("without"):
        return without(str(args["device"]), listed(args["without"]), str(args.get("model") or ""))
    return device(str(args["device"]), listed(args.get("modules")))


# ------------------------------------------------------------------------------------------------ for reading

def headline(a: dict[str, Any]) -> str:
    """The finding in a line."""
    if a["asked"] == "device":
        return f"{a['device']}: {', '.join(x['id'] for x in a['modules'])}"
    if a["asked"] == "need":
        return f"{' and '.join(a['functions'])}: " + (", ".join(f"{w['device']} ({w['how_hard']}{'; ' + w['supply'][0]['verdict'] + ', ' + w['supply'][0]['why'] if w.get('supply') else ''})" for w in a["ways"]) or a["not_known"])
    if a["asked"] == "without":
        return f"{a['device']} without {', '.join(a['removed'])}: {a['then']}. {a['why']}"
    return f"{a['receiver']} gets {', '.join(a['want'])} out of {a['giver']}: " + ("; ".join(f"{f['for']}: {f['giver_offers'][0]['verdict']}, {f['giver_offers'][0]['why']}" for f in a.get("feeds") or [] if f["giver_offers"]) or "; ".join(f"{w['function']} (supply from the receiver: {w['supply_from_receiver']})" for w in a["ways"]) or str(a["not_known"][0]))


def plain(answer: dict[str, Any]) -> str:
    """An answer as text for a person: the finding first, then what it rests on, then what nobody knows."""
    out = [f"Understood as: {answer['understood']}"] if answer.get("understood") else []
    asked = answer["asked"]
    figures = lambda f: ", ".join(f"{k} {' to '.join(f'{x:g}' for x in v) if isinstance(v, list) else format(v, 'g')}" for k, v in (f or {}).items())  # noqa: E731
    rests = lambda r: f" [{r['rests_on']}: {'; '.join(r['evidence'][:2])}]"  # noqa: E731

    def module(x: dict[str, Any]) -> None:
        out.append(f"- {x['id']}: {x['function']}. Elsewhere: {x['alone']}. {x['say']}{rests(x)}")
        out.extend(f"    needs {n['what']}{' by ' + n['by'] if n.get('by') else ''}: {n['say']}" + (f" ({figures(n['figures'])})" if n.get("figures") else "") for n in x["needs"])
        out.extend(f"    offers {o['what']} by {o.get('by')}: {o['say']}" + (f" ({figures(o['figures'])})" if o.get("figures") else "") for o in x.get("offers") or [])

    def splice(s: dict[str, Any], pad: str = "") -> None:
        out.append(f"{pad}- {s['function']}: keep {', '.join(s['keep'])}" + (f"; leave out {', '.join(s['leave_out'])}" if s.get("leave_out") else "") + rests(s))
        out.extend(f"{pad}    {k.replace('_', ' ')}: {s[k]}" for k in ("say", "supply", "control", "limits", "effort", "done_before") if s.get(k))

    def tests(rows: list[dict[str, Any]], title: str = "Nobody knows; find out by") -> None:
        if rows:
            out.append(title + ":")
            out.extend(f"- {q['question']} {q['cheapest_test']}" + (f" ({q['minutes']:g} min, NT${q['ntd']:g})" if "minutes" in q else "") for q in rows)

    if asked in ("device",):
        out += [f"{answer['name']} ({answer['device']})", answer["covers"], "Modules:"]
        for x in answer["modules"]:
            module(x)
        out.append("Without:")
        out += [f"- without {' and '.join(w['remove'])}: {w['then']}. {w['say']} ({', '.join(w['models'])}){rests(w)}" for w in answer["without"]]
        out.append("Splices:")
        for s in answer["splices"]:
            splice(s)
        out += [f"Never: {h['rule']} ({h['say']})" for h in answer.get("hazards") or []]
        tests(answer["open"])
    elif asked == "need":
        out.append(f"{' and '.join(answer['functions'])}: {len(answer['ways'])} mapped device(s)")
        for w in answer["ways"]:
            out.append(f"{w['name']} ({w['device']}): {w['how_hard']}")
            out.extend(f"  {o['from']} by {o.get('by')}: {o['verdict']}, {o['why']}" for o in w.get("supply") or [])
            for x in w["modules"]:
                module(x)
            for s in w["as_a_splice"]:
                splice(s, "  ")
            tests(w["find_out"], "  Find out first")
        out += [f"Catalogue only, no map: {d['device']}: {d['says']}" for d in answer["catalogue_only"]]
        out += [f"Not known: {answer['not_known']}"] if answer.get("not_known") else []
    elif asked == "without":
        out.append(f"{answer['device']} without {', '.join(answer['removed'])}: {answer['then'].upper()}. {answer['why']}")
        out += [f"- without {' and '.join(w['remove'])}: {w['then']}. {w['say']} ({', '.join(w['models'])}){rests(w)}" for w in answer["parts"]]
        out += [f"Must stay: {w['remove'][0]} (seen on {', '.join(w['models'])}). {w['say']}{rests(w)}" for w in answer["must_stay"]]
        out += [f"Cannot be taken out by itself: {', '.join(answer['cannot_come_out'])}"] if answer.get("cannot_come_out") else []
        out += [f"The map does not say what happens without: {', '.join(answer['nobody_says'])}"] if answer["nobody_says"] else []
        out += [f"Not in the map: {', '.join(answer['not_in_map'])}"] if answer.get("not_in_map") else []
        tests(answer.get("find_out") or [])
    else:
        out.append(f"{answer['receiver']} gets {', '.join(answer['want'])} out of {answer['giver']}")
        for f in answer.get("feeds") or []:
            out.append(f"- {f['for']} asks power{' by ' + f['by'] if f.get('by') else ''} ({figures(f['figures'])}): {f['say']}")
            out.extend(f"    {o['from']} by {o.get('by')}: {o['verdict']}, {o['why']}" for o in f["giver_offers"])
        for w in answer["ways"]:
            splice(w)
            out.append(f"    supply from {answer['receiver']}: {w['supply_from_receiver']}")
            for link in w["links"]:
                out.append(f"    {link['for']} asks {link['asks']}{' by ' + link['by'] if link.get('by') else ''}: {link['say']}" + (f" ({figures(link['figures'])})" if link.get("figures") else ""))
                got = link["receiver_offers"]
                out.extend([f"      {got}"] if isinstance(got, str) else [f"      {o['from']} by {o.get('by')}: {o['verdict']}, {o['why']}" for o in got])
        questions = [q for q in answer["not_known"] if isinstance(q, dict)]
        out += [f"Not known: {q}" for q in answer["not_known"] if isinstance(q, str)]
        tests(questions)
    return "\n".join([*out, answer["rule"]])
