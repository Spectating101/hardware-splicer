"""What a splice map says about the very device a person has, for the very thing they want of it.

On 24 December 2026 HS's own map held that a Xiaomi 11 Lite 5G starts on a 2 to 14 kohm resistor and 3.6 V, and a box designed by HS to run that phone gave no
resistor and 3.58 V: the map was a page, and nobody carried it to the designer. ``inside`` picks out of a map what belongs to the model named and to
what the request leaves out ("without its battery"): the needs somebody else now has to meet, the limits a design is held to (``holds`` in the map), what
has to be bought, what is never done. It goes into the brief, into the lines HS assumed, and into ``owned.json``, where the tests read it (``splice_lines``).

Figures seen on one model are given for that model only. For another of the same kind it is said that nobody knows them.
"""
from __future__ import annotations

import datetime
import re
from typing import Any

from . import device_names, splice_ask

SAYS = {"measured": "measured by somebody", "maker": "from the maker's own papers or firmware", "teardown": "seen in a teardown", "reported": "reported by somebody", "inferred": "HS's own reasoning"}
_SUFFIX = {"ne", "pro", "plus", "ultra", "max", "mini", "se", "fe", "lite", "4g", "5g", "s", "t", "e", "i", "a"}
_LESS = re.compile(r"\b(?:without|no longer has|has no|with no|minus|leav(?:e|es|ing) out|no)\b\s+(?P<what>[^.;:()]*)|沒有(?P<zh>[^。；，,]*)", re.I)


def model_of(m: dict[str, Any], name: str) -> str:
    """The examined model a name means, or "". "11 Lite 5G NE" is not the 11 Lite 5G."""
    makers = {"mi", *(w for name_ in device_names.names()["makers"] for w in name_.split())}
    plain = lambda t: [w for w in re.findall(r"[a-z0-9]+", device_names.flat(t).replace("+", " plus")) if w not in makers]  # noqa: E731
    said = plain(name)
    for e in m["examined"]:
        own = plain(e["model"].split("(")[0])
        for i in range(len(said) - len(own) + 1):
            if own and any(re.search(r"\d", w) for w in own) and said[i:i + len(own)] == own and (said[i + len(own):] or [""])[0] not in _SUFFIX:
                return str(e["model"])
    return ""


def made_for(name: str) -> dict[str, Any] | None:
    """The map HS made itself for the model a name means (``map_maker``), or None. It holds for the models it was made on, not for their kind."""
    if not str(name).strip():
        return None
    made = [m for m in splice_ask.maps().values() if m.get("made_by")]
    return next((m for m in made if device_names.flat(name) in (device_names.flat(m.get("for_name") or ""), m["id"]) or model_of(m, name)), None)


def gives(m: dict[str, Any]) -> dict[str, str]:
    """What a thing with such a map gives: what it is good for as it stands, then the parts that work elsewhere."""
    whole = [s["function"] for s in m["splices"] if len(s["keep"]) > 2]
    return {**({"used_whole": "; ".join(whole)} if whole else {}), **{x["id"]: x["function"] for x in m["modules"] if x["alone"] != "no"}}


def as_donor(m: dict[str, Any]) -> dict[str, Any]:
    """Such a map in the form of a donor catalogue entry, for whoever asks what a thing gives."""
    return {"id": m["id"], "name": m["name"], "made_by": m["made_by"], "gives": gives(m),
            "first_tests": [f"{q['question']} {q['cheapest_test']}" for q in sorted(m["open"], key=lambda q: (q["ntd"], q["minutes"]))[:4]], "hazards": [f"{h['say'].rstrip('.')}. {h['rule']}" for h in m["hazards"]], "skip_if": []}


def left_out(m: dict[str, Any], kind: str | None, goal: str, condition: str = "", alone: bool = True) -> list[str]:
    """The modules the request leaves out of this device. ``alone``: no other device with a map is in the request, so "without the battery" can only mean this one."""
    out: list[str] = []
    for text, own in ((goal, False), (condition, True)):
        for hit in _LESS.finditer(text):
            if not own and not alone:
                before = [f for f in device_names._hits(device_names.flat(text[:hit.start()]))[0] if f[2] not in device_names.PARTS]
                if not before or max(before, key=lambda f: f[1])[2] != kind:
                    continue
            for word in re.split(r",|\band\b|\bor\b|&|/|\bfrom\b|\bon\b|\bwith\b|、|和|及", hit["what"] or hit["zh"] or ""):
                word = re.sub(r"\b(?:its|the|a|an|any|own|their|his|her)\b", " ", word, flags=re.I).strip()
                ids = splice_ask.pick(m, [word])[0] if word and len(word.split()) <= 3 else []
                if not ids:
                    break
                out += [i for i in ids if i not in out]
    return out


def _rests(m: dict[str, Any], refs: list[str]) -> dict[str, Any]:
    """In words what a claim rests on, best first, and the page to open."""
    rows = sorted((m["evidence"][r] for r in refs if r in m["evidence"]), key=lambda e: splice_ask.KINDS.index(e["kind"]))
    seen = max((e.get("seen_on") or "" for e in rows), default="")
    day = datetime.date.fromisoformat(seen).strftime("%-d %b %Y") if seen else ""
    return {"source": f"HS's map of {m['id']}: " + ", ".join(dict.fromkeys(SAYS[e["kind"]] for e in rows)) + (f", seen {day}" if day else ""),
            "pages": list(dict.fromkeys(e["url"] for e in rows if e.get("url")))[:3]}


def inside(row: dict[str, Any], donor: str | None, goal: str, alone: bool = True) -> dict[str, Any] | None:
    """What the map of ``donor`` says of this device under this request, or None where there is no map."""
    m = splice_ask.for_donor(donor)
    if m is None:
        return None
    name = str(row.get("name") or "")
    model = model_of(m, name) or (model_of(m, goal) if alone else "")  # "my old phone", and the request says which
    gone = left_out(m, device_names.recognise(name, row.get("kind") or None)["kind"], goal, str(row.get("condition") or ""), alone)
    if not model and not gone:
        return None
    out: dict[str, Any] = {"map": m["id"], "model": model, "seen_on": [e["model"] for e in m["examined"]], "leaves_out": gone, "holds": [], "needs": [], "buy": [], "never": [], "open": [],
                           **({"made_by": m["made_by"]} if m.get("made_by") else {})}
    refs: set[str] = set()
    own = lambda models: not models or model in models  # noqa: E731
    for x in m["modules"]:
        if x["id"] in gone:
            continue
        for n in x["needs"]:
            hold = next((h for h in n.get("holds") or [] if set(h["without"]) <= set(gone) and own(h.get("models"))), None) if model else None
            # what the part that is left out used to give: it goes by that part's name ("battery connector")
            instead = any(re.search(rf"\b{re.escape(i.split('_')[0])}", str(n.get("by") or ""), re.I) for i in gone)
            if not hold and not instead:
                continue
            refs |= set(n["evidence"])
            if hold:
                out["holds"].append({"id": f"d{len(out['holds']) + 1}", "module": x["id"], "need": n["what"], "by": n.get("by"), **{k: hold[k] for k in ("v", "a", "ohm", "say") if k in hold}, **_rests(m, n["evidence"])})
            out["needs"].append({"module": x["id"], "need": n["what"], "by": n.get("by"), "say": n["say"], **_rests(m, n["evidence"])})
    done = [s for s in m["splices"] if gone and set(gone) <= set(s["leave_out"])]
    for s in done[:1]:
        refs |= set(s["evidence"])
        out["splice"] = {k: s[k] for k in ("function", "supply", "limits", "effort")}
        out["buy"] = [{**b, **_rests(m, b["evidence"])} for b in s.get("buy") or []]
    out["never"] = [h["rule"] for h in m["hazards"] if refs & set(h["evidence"])]
    known = splice_ask.without(m["id"], gone, model) if gone else {}
    out["then"] = {k: known[k] for k in ("then", "why") if k in known}
    out["open"] = [f"{q['question']} {q['cheapest_test']}" for q in known.get("find_out") or [] if "minutes" in q][:4]
    return out


def lines(thing: dict[str, Any]) -> list[dict[str, Any]]:
    """The same as lines HS assumed (``idea_reader``), each with its source; the person can change or drop any of them."""
    got = thing.get("inside") or {}
    named = got.get("model") or thing["name"]
    out = [{"id": f"{thing['id']}-{h['id']}", "en": h["say"], "why": f"{h['source']}. Seen on: {named}", "pages": h["pages"]} for h in got.get("holds") or []]
    out += [{"id": f"{thing['id']}-b{i}", "en": f"To buy: {b['say']}", "why": b["source"], "pages": b["pages"]} for i, b in enumerate(got.get("buy") or [], 1)]
    if out and got.get("never"):
        out.append({"id": f"{thing['id']}-n", "en": "What is never done: " + " ".join(got["never"][:3]), "why": f"HS's map of {got['map']}, what can hurt", "pages": []})
    if thing.get("assumed_owned"):
        out.insert(0, {"id": f"{thing['id']}-o", "en": f"You have the {thing['name']} already.", "why": "The request names it, and it is not in the list of what you have", "pages": []})
    return [{**r, "says": r["en"], "from": "assumed", "inside": thing["id"]} for r in out]


def section(owned: dict[str, Any]) -> str:
    """For the brief: the facts of the very device, what the design is held to, and how it says that it keeps to them."""
    out: list[str] = []
    for t in owned.get("things") or []:
        got = t.get("inside")
        if not got:
            continue
        gone = " and ".join(got["leaves_out"])
        out += ["", f"## What HS knows of this very device: `{t['id']}`, {t['name']}" + (f", without its {gone}" if gone else ""), ""]
        if got.get("made_by"):
            out += [f"**This map was {got['made_by']}. Check what the design rests on.**", ""]
        if got["model"]:
            out += [f"HS's map was made on this model ({got['model']}). Look on the thing itself that it is this one: a name with more behind it (NE, Pro, 4G) is another device with other figures.", ""]
        else:
            out += [f"HS's map was made on {', '.join(got['seen_on'][:5])}, not on this one. Figures that differ from model to model, such as resistors and the lowest voltage, are **not known** here: "
                    "take none of them from the map, have them measured first, and leave room for them.", ""]
        if got.get("then"):
            out += [f"Does it run without its {gone}? **{got['then']['then'][0].upper()}{got['then']['then'][1:]}.** {got['then']['why']}", ""]
        if got["holds"]:
            out += ["**The design is held to this** (HS's tests read it from the parts list):", ""]
            out += [f"- {h['say']} ({h['source']}{'; ' + h['pages'][0] if h['pages'] else ''})" for h in got["holds"]]
            out += ["", how(t), ""]
        if got["needs"]:
            out += ["What the rest needs in place of what is left out:" if gone else "What it needs:", ""] + [f"- {n['module']}, {n['need']}{', ' + n['by'] if n.get('by') else ''}: {n['say']} ({n['source']})" for n in got["needs"]] + [""]
        if s := got.get("splice"):
            out += [f"Done like this before, or closest to it: {s['function']}. Supply: {s['supply']} Limits: {s['limits']} Effort: {s['effort']}.", ""]
        out += [f"- To buy: {b['say']} ({b['source']}{'; ' + b['pages'][0] if b['pages'] else ''})" for b in got["buy"]]
        out += [f"- {r}" if r.lower().startswith(("never", "do not")) else f"- Always: {r}" for r in got["never"]] + ([""] if got["buy"] or got["never"] else [])
        if got["open"]:
            out += ["Nobody knows yet; put these first in `design/test_procedure.md`:", ""] + [f"- {q}" for q in got["open"]] + [""]
    return "\n".join(out).rstrip() + "\n" if out else ""


def how(t: dict[str, Any]) -> str:
    """How a parts list says that it keeps to the limits: one line for the device, with a row for each."""
    rows = []
    for h in t["inside"]["holds"]:
        at = f"\"module\": \"{h['module']}\", \"need\": \"{h['need']}\", \"at\": \"{h['by']}\", \"by\": "
        rows.append("{" + at + ("\"BUCK-1\", \"v\": 4.05, \"a\": 3, \"in_the_way\": [{\"part\": \"FUSE-1\", \"mohm\": 30}, {\"part\": \"LEAD-1\", \"mohm\": 25}], \"how\": \"...\"}" if "v" in h else "\"R-1\", \"ohm\": 7500, \"how\": \"soldered from that contact to minus\"}"))
    v = next((h for h in t["inside"]["holds"] if "v" in h), None)
    return (f"The parts list has a line for the device: `\"owned\": \"{t['id']}\", \"modules\": [...what stays], \"leaves_out\": {str(t['inside']['leaves_out']).replace(chr(39), chr(34))}, \"meets\": [{', '.join(rows)}]`."
            + (f" `v` is what the supply is set to. `in_the_way` names every part the current goes through between supply and plug (fuse, relay or switch, wires there and back, plugs), each with its resistance as sold or measured. HS takes off "
               f"{v['a']:g} A times their sum and 2 % for the setting (or your `v_off_pct`), and what is left at the plug must be at least {v['v'][0]:g} V; at no load it must stay under {v['v'][1]:g} V. Give a row of `in_the_way` `\"measured\": true` or its `page` where it is no guess. "
               f"Where the supply comes from something that gives more than {v['v'][1]:g} V, say in the same row what protects the device when the converter breaks and lets it all through: `\"if_it_fails\": {{\"by\": \"CLAMP-1\", \"stops_at_v\": 4.4, \"how\": \"...\"}}`, `by` a part of the list; a fuse alone stops no voltage." if v else "")
            + (" The resistor is a line of its own, with its value in its name." if any("ohm" in h for h in t["inside"]["holds"]) else ""))


# ------------------------------------------------------------------------------------------------ the parts list held to it

_OHM = re.compile(r"(?<![\w.])(\d+(?:\.\d+)?)\s*(k|M)?\s*(?:Ω|ohms?\b|歐姆)|(?<![\w.])(\d+(?:\.\d+)?)\s*([kKM])(?:Ω|\b)|(?<![\w.])(\d+)[kK](\d)\b", re.I)
_CARRIES = re.compile(r"\b(?:fuses?|relays?|switch(?:es)?|mosfets?|ideal diodes?|diodes?|leads?|wires?|cables?|connectors?|plugs?|shunts?)\b|保險絲|繼電器|開關|線", re.I)


def ohms(text: str) -> float | None:
    """The value a resistor's name gives: "7.5k", "10 kohm", "4k7", "220 Ω"."""
    m = _OHM.search(text)
    if not m:
        return None
    if m[5]:
        return float(f"{m[5]}.{m[6]}") * 1000
    return float(m[1] or m[3]) * {"k": 1e3, "m": 1e6}.get((m[2] or m[4] or "").lower(), 1.0)


def _number(v: Any) -> float | None:
    return float(v) if isinstance(v, (int, float)) and not isinstance(v, bool) else None


def check(bom: list[dict[str, Any]], owned: dict[str, Any] | None) -> tuple[list[tuple[str, str]], list[tuple[str, str, str]]]:
    """([what fails, what would pass], [part, what is not shown, why]) for every limit of a device the request uses."""
    fails: list[tuple[str, str]] = []
    open_: list[tuple[str, str, str]] = []
    by_part = {str(x.get("part_number")): x for x in bom if x.get("part_number")}
    words = lambda x: " ".join(str(x.get(k) or "") for k in ("part_number", "item", "name", "description"))  # noqa: E731
    for t in (owned or {}).get("things") or []:
        got = t.get("inside") or {}
        holds, gone = got.get("holds") or [], set(got.get("leaves_out") or [])
        if not holds:
            continue
        line = next((x for x in bom if str(x.get("owned")) == t["id"] and gone <= set(x.get("leaves_out") or [])), None)
        if line is None:
            fails.append((f"{t['name']} is to run without its {' and '.join(sorted(gone))}, and no line of the parts list says what stands in for it", how(t)))
            continue
        part = str(line.get("part_number") or t["id"])
        rows = [r for r in line.get("meets") or [] if isinstance(r, dict) and r.get("need")]
        for h in holds:
            at = str(h.get("by") or "")
            mine = [r for r in rows if r["need"] == h["need"] and str(r.get("module") or h["module"]) == h["module"]]
            if "ohm" in h:
                key = at.split(",")[-1].split()[0].lower()[:5]
                row = next((r for r in mine if key in f"{r.get('at')} {r.get('how')}".lower()), None)
                low, high = h["ohm"]
                held = f"a resistor of {low / 1000:g} to {high / 1000:g} kohm at the {at}, as a line of the parts list, with `ohm` in the row of `meets` whose `at` names the contact"
                value, of = _number((row or {}).get("ohm")), by_part.get(str((row or {}).get("by")))
                if value is None:
                    fails.append((f"{part}: no resistor is given for the {at}. {h['say']}", held))
                elif not low <= value <= high:
                    fails.append((f"{part}: {value:g} ohm at the {at} is outside {low:g} to {high:g} ohm. {h['say']}", held))
                elif of is None:
                    fails.append((f"{part}: the resistor at the {at} ({row.get('by')!r}) is no part of the list", held))
                elif (sold := ohms(words(of))) is None or abs(sold - value) > 0.06 * value:
                    fails.append((f"{part}: {of.get('part_number')} is {'of no stated value' if sold is None else f'{sold:g} ohm'} in the parts list, and {value:g} ohm at the {at}", held))
            if "v" in h:
                row = next((r for r in mine if _number(r.get("v")) is not None), None)
                low, high = h["v"]
                held = f"{low:g} to {high:g} V at the {at}, no load and {h['a']:g} A"
                if row is None:
                    fails.append((f"{part}: the parts list does not say what feeds the {at}. {h['say']}", how(t)))
                    continue
                way = row.get("in_the_way")
                each = [_number(w.get("mohm")) for w in way if isinstance(w, dict)] if isinstance(way, list) else []
                if not each or any(r is None or r <= 0 for r in each):
                    fails.append((f"{part}: say what the current goes through between {row.get('by')} and the {at} (`in_the_way`), each with its resistance in mohm above 0. Nothing has none", how(t)))
                    continue
                if strange := [str(w.get("part")) for w in way if isinstance(w, dict) and str(w.get("part")) not in by_part]:
                    fails.append((f"{part}: {', '.join(strange)} in `in_the_way` is no part of the list", "`part` is a part_number of the list"))
                off = min(max(_number(row.get("v_off_pct")) if _number(row.get("v_off_pct")) is not None else 2.0, 0.5), 10.0) / 100
                v, amps, total = float(row["v"]), h["a"], sum(each) / 1000
                least, most = v * (1 - off) - amps * total, v * (1 + off)
                if (gives := _number(row.get("a"))) is None or gives < amps:
                    fails.append((f"{part}: {row.get('by')} gives {'an unstated current' if gives is None else f'{gives:g} A'}, and the {at} asks {amps:g} A for moments", held))
                if least < low:
                    fails.append((f"{part}: at {amps:g} A only {least:.2f} V are left at the {at}: {v:g} V, less {off * 100:g} % for the setting, less {amps:g} A through {total * 1000:g} mohm. {h['say']}", held))
                if most > high:
                    fails.append((f"{part}: the {at} can get {most:.2f} V ({v:g} V and {off * 100:g} % for the setting). {h['say']}", held))
                told = {str(w.get("part")) for w in way if isinstance(w, dict)} | {str(row.get("by")), part}
                if missing := [str(x.get("part_number")) for x in bom if x.get("part_number") and str(x["part_number"]) not in told and _CARRIES.search(words(x)) and not re.search(r"\b(?:signal|jumper|dupont|dummy|heat)\b", words(x), re.I)]:
                    open_.append((part, f"that {', '.join(missing[:6])} carries none of the current to the {at}", "Each looks like something current goes through and is not in `in_the_way`; what it takes away is not in the sum."))
    return fails, open_
