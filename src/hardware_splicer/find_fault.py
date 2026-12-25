"""Which part of a broken thing is at fault: cut down by rule, one cheap and safe step after the other, until one part is left or HS says that it cannot tell.

What works and what does not is given by module of the device's map. From the map come the things that can be wrong anywhere (``from_map``): a part itself, or what one
part gives to the next. A strong agent adds what goes wrong with this kind of thing (``find_fault_ask``), in the same fields. From there on nothing is judged by a model:

- a fault that would stop something the person sees working is out, unless the trouble comes and goes;
- one fault is looked for that explains everything. Only when none is left does HS think of two;
- a reading counts only against a figure somebody published, or that stands on the person's own label. The figure of another model tells volts from no volts, no more;
- good volts at a part clear what lies before it on its way, none clear the part itself. A reading in between clears nothing and is said to be a doubt;
- a supply that lights a lamp can still be too weak for the rest: only a reading taken while it carries its load clears it (``weak``);
- what merely looks, sounds or feels whole is less likely, not ruled out, where the fault is one that nobody can see;
- "it cannot be this" weighs more than "it is one of these". Where one answer points at one fault alone and another clears it, it stays in, with the word that the answers disagree.

The next step is the safest that still tells faults apart, then the one that tells most, then the quickest (``next_step``). What HS never leads to, whoever proposes it (``refused``):
the inside of anything fed from the wall, a machine open while its built-in mains supply is plugged in, battery cells, charged capacitors, lasers, more than 60 V. Where there is a
battery the first question is whether it is swollen, and a swollen or leaking one ends the way.
"""
from __future__ import annotations

import re
from collections import deque
from typing import Any, Iterable

from . import bench_run

SCHEMA = "hs.find_fault.v1"
DEAD, WORKS = "dead", "works"
WAYS = ("no power", "weak", "short", "no signal", "stuck", "dirty or worn", "broken", "program", "empty")
DO = ("look", "listen", "feel", "try", "leave out", "swap", "reseat", "clean", "volts", "ohms", "beep")
STOPS_ALL = ("swollen battery", "leaking battery", "smoke or sparks")   # seen in a picture or by the person: nothing else is done first
STRANGE = {"noise": "makes a noise", "hot": "gets hot", "burnt smell": "smells burnt", "smoke or sparks": "smokes or sparks", "leaks": "leaks", "shakes": "shakes", "wrong result": "works, but not as it should"}
NEVER = (*STOPS_ALL, "mains", "charged capacitor", "battery cell", "laser", "high voltage", "microwave")
DANGERS = ("none", *NEVER, "hot", "sharp", "spring")
MOST_V = 60.0          # direct current above this is not led to
NEAR = 0.10            # a reading this near to the figure is the figure: HS's own margin, nobody published it
NOTHING_V = 0.5        # below this, and below a tenth of what should be there, is no volts
UNSEEN = ("no power", "weak", "short", "no signal", "program")   # nobody sees, hears or feels these from their absence
LIKELY = {"often": 4.0, "sometimes": 2.0, "rare": 1.0}
_CARRIES = ("press connector", "spring contacts", "socket", "solder", "part of the main board")
_WALL = ("power supply", "battery charger")
_SENSORS = {"position sensor", "light sensor", "motion sensor"}

WHY_CLOSED = {
    "mains": "It is fed from the wall. Its case stays shut: inside, parts hold a dangerous voltage even with the plug out. It is changed as a whole.",
    "battery": "It is a battery. Its cells are never opened, cut or soldered. It is changed as a whole.",
}
STOP_WORDS = {
    "swollen battery": "The battery is swollen. Do not charge it, press it, bend it or stick anything into it. Switch the thing off, pull its charger, lay it on something that does not burn, away from people, and take it to a battery collection or a repair shop today.",
    "smoke or sparks": "Pull the plug now and do not switch it on again. Do not touch the thing where it was hot, and leave it where nothing burns until it is cold.",
    "leaking battery": "The battery leaks. Do not touch what came out, do not charge it, open a window. Take it to a battery collection or a repair shop.",
}
GATE = "gate:battery"
FIRST = {"id": GATE, "do": "look", "at": {}, "power": "off", "opens": [], "danger": "none", "minutes": 1, "needs": [], "should": None, "by": "HS", "gate": True,
         "say": "First the battery. Look at it, or at the case over it, without opening anything: is it bulged, does the case gape or rock on the table, does it smell sweet, is it hot?",
         "outcomes": [{"id": "flat", "say": "It is flat and cool", "clears": [], "points": []}, {"id": "swollen battery", "say": "It is bulged, or the case gapes", "clears": [], "points": []},
                      {"id": "leaking battery", "say": "Something came out, or it smells", "clears": [], "points": []}]}


# ------------------------------------------------------------------------------------------------------- the device as a graph

def _how(m: dict[str, Any]) -> set[str]:
    how = (m.get("joined") or {}).get("how")
    return set(how if isinstance(how, list) else [how] if how else [])


def _of(m: dict[str, Any], side: str, *what: str) -> list[dict[str, Any]]:
    return [n for n in m.get(side) or [] if n.get("what") in what]


def _gives(m: dict[str, Any], *what: str) -> bool:
    return bool(set(what) & set(m.get("gives") or []))


def _board(m: dict[str, Any]) -> bool:
    """A part that hands on power and signals by its own electronics."""
    return _gives(m, "computer", "motor driver")


def _entry(m: dict[str, Any]) -> bool:
    """A socket through which electricity comes in from outside and goes out again, such as the charging board of a phone."""
    outside = {str(n.get("by")).lower() for n in _of(m, "needs", "power") if n.get("by")}
    return not _board(m) and any(str(n.get("by")).lower() in outside for n in _of(m, "offers", "power"))


def _source(m: dict[str, Any]) -> bool:
    if _gives(m, "computer") or not _of(m, "offers", "power"):
        return False
    return _gives(m, *_WALL, "battery") or _entry(m) or not _of(m, "needs", "power") and not _board(m) and "part of the main board" not in _how(m)


def _mains(m: dict[str, Any]) -> bool:
    """Whether it is fed from the wall. Of a part only seen in a picture somebody has said so, or said no; where nobody knows, a supply counts as fed from it."""
    if "wall" in m:
        return m["wall"] == "yes" or m["wall"] != "no" and _gives(m, *_WALL)
    if any({"v_ac", "v_mains"} & set(n.get("figures") or {}) for n in m.get("needs") or []):
        return True
    return _source(m) and _gives(m, *_WALL) and not _gives(m, "battery")


def closed(whole: dict[str, Any]) -> dict[str, str]:
    """{module: why} of the parts HS never opens and never leads a probe into."""
    out = {}
    for m in whole.get("modules") or []:
        if m.get("stays"):
            out[m["id"]] = str(m["stays"].get("say") or "This part stays shut.")
        elif _mains(m):
            out[m["id"]] = WHY_CLOSED["mains"]
        elif _gives(m, "battery"):
            out[m["id"]] = WHY_CLOSED["battery"]
    return out


def stays(whole: dict[str, Any]) -> dict[str, str]:
    return {m["id"]: str(m["stays"].get("say") or "This part stays shut.") for m in whole.get("modules") or [] if m.get("stays")}


def mains_inside(whole: dict[str, Any], said: str = "") -> bool:
    """Whether the thing has its mains supply in its own case. ``said``: what somebody saw, "yes" or "no". Where nobody knows it counts as inside."""
    modules = whole.get("modules") or []
    supplies = [m for m in modules if _mains(m)]
    if said == "yes" or stays(whole) or any(not _how(m) <= {"socket", "spring contacts"} for m in supplies if said != "no" or "wall" not in m):  # a supply seen in a picture may be the one beside the thing
        return True
    return said != "no" and not any(_source(m) for m in modules)


def graph(whole: dict[str, Any], absent: Iterable[str] = ()) -> dict[str, Any]:
    """What feeds what: {"sources", "fed": {part: the part its power and signals come from}, "also": [(other source, the part it feeds)], "data": [(sensor, part)], "motion": [(from, to)],
    "boards"}, worked out from what the map says is joined to what, needs what and offers what. ``absent``: modules of the map that this one does not have."""
    absent = set(absent)
    mods = {m["id"]: m for m in whole.get("modules") or [] if m["id"] not in absent}
    near: dict[str, set[str]] = {k: set() for k in mods}
    for k, m in mods.items():
        for other in (m.get("joined") or {}).get("to") or []:
            if other in mods:
                near[k].add(other)
                near[other].add(k)
    sources = [k for k, m in mods.items() if _source(m)]
    electric = lambda m: bool(_of(m, "needs", "power", "signal", "its own board") or _of(m, "offers", "power") or "part of the main board" in _how(m) or _how(m) & set(_CARRIES) and m.get("needs"))  # noqa: E731
    passes = lambda k: k in sources or _board(mods[k]) or bool(_how(mods[k]) & set(_CARRIES)) or bool(_of(mods[k], "offers", "power"))  # noqa: E731
    fed: dict[str, str] = {}
    line, been = deque(sorted(sources, key=lambda k: not _gives(mods[k], "battery"))), set(sources)
    while line:
        u = line.popleft()
        for v in sorted(near[u], key=lambda x: (not _board(mods[x]), x)):
            if not electric(mods[v]) or v in sources or v in been and (passes(fed[v]) or not passes(u)):
                continue
            fed[v] = u
            if v not in been:
                been.add(v)
                line.append(v)
    for v, u in list(fed.items()):  # a lead that lies along a motor does not come out of the motor
        while not passes(u) and u in fed:
            u = fed[u]
        fed[v] = u
    also = [(s, v) for s in sources for v in sorted(near[s]) if v in fed and fed[v] in sources and fed[v] != s]
    data = [(n, k) for k, m in mods.items() if _of(m, "needs", "signal") for n in sorted(near[k]) if _of(mods[n], "offers", "data") and _gives(mods[n], *_SENSORS) and not _board(mods[n])]
    motion = []
    line = deque(k for k, m in mods.items() if _gives(m, "motor"))
    been = set(line)
    while line:
        u = line.popleft()
        for v in sorted(near[u]):
            if v not in been and _of(mods[u], "offers", "motion") and (_of(mods[v], "offers", "motion") or "shaft or gear" in _how(mods[v]) and not _of(mods[v], "offers", "data")):
                motion.append((u, v))
                been.add(v)
                line.append(v)
    return {"sources": sources, "fed": fed, "also": also, "data": data, "motion": motion, "boards": [k for k, m in mods.items() if _board(m)]}


def way_to(g: dict[str, Any], part: str) -> list[str]:
    """The parts its electricity comes through, from the source to itself."""
    out = [part]
    while out[0] in g["fed"] and g["fed"][out[0]] not in out:
        out.insert(0, g["fed"][out[0]])
    return out


def behind(g: dict[str, Any], part: str) -> set[str]:
    """Everything that is fed or moved through this part."""
    out: set[str] = set()
    line = [part]
    while line:
        u = line.pop()
        for v in [*(v for v, f in g["fed"].items() if f == u), *(b for a, b in g["also"] if a == u), *(b for a, b in g["motion"] if a == u)]:
            if v not in out and v != part:
                out.add(v)
                line.append(v)
    return out


# --------------------------------------------------------------------------------------------------- what can be wrong anywhere

def short(name: str) -> str:
    """The name of a part without what is told of it."""
    return re.split(r"[:(,]| with ", name)[0].strip()


def name_of(whole: dict[str, Any], part: str) -> str:
    return next((short(m["name"]) for m in whole.get("modules") or [] if m["id"] == part), part.replace("_", " "))


def the(name: str) -> str:
    first = name.split(" ")[0]
    return f"the {name[0].lower()}{name[1:]}" if first[1:].islower() else f"the {name}"


def _all(whole: dict[str, Any], ids: Iterable[str]) -> str:
    names = [the(name_of(whole, i)) for i in sorted(ids)]
    return names[0] if len(names) == 1 else f"{', '.join(names[:-1])} and {names[-1]}"


def _does(ids: Iterable[str], yes: bool) -> str:
    one = len(set(ids)) == 1
    return ("works" if one else "work") if yes else ("does not" if one else "do not")


def from_map(whole: dict[str, Any], g: dict[str, Any], dead: Iterable[str]) -> list[dict[str, Any]]:
    """The faults the map alone knows of: each part on the way to what does not work, and what each of them gives to the next."""
    mods = {m["id"]: m for m in whole.get("modules") or []}
    dead = [d for d in dead if d in mods]
    parts: dict[str, None] = {}
    links: dict[tuple[str, str], None] = {}
    for d in dead:
        movers = [a for a, b in g["motion"] if b == d or d in behind({**g, "fed": {}, "also": []}, b)]
        for u in [d, *movers, *(a for a, b in g["data"] if b == d)]:
            way = way_to(g, u)
            parts.update(dict.fromkeys(way))
            links.update(dict.fromkeys(zip(way, way[1:])))
            for s, v in g["also"]:
                if v in way or s == u:
                    parts[s] = links[(s, v)] = None
            if u in g["sources"]:
                links.update({(u, v): None for v, f in g["fed"].items() if f == u})
    alone = len(g["sources"]) < 2
    out = []
    for k in parts:
        down, source = behind(g, k), k in g["sources"]
        sure = {k} | (down if k in g["boards"] or source and alone else set())
        if source and down:
            out.append({"id": f"weak:{k}", "on": k, "between": None, "way": "weak", "what": f"{the(short(mods[k]['name']))}, which gives its volts but too little when much is asked of it", "stops": [], "may": sorted(down), "by": "map", "likely": "rare"})
        out.append({"id": f"part:{k}", "on": k, "between": None, "way": "no power" if source else "broken", "what": f"{the(short(mods[k]['name']))} itself", "stops": sorted(sure),
                    "may": sorted((down | {b for a, b in g["data"] if a == k}) - sure), "by": "map", "likely": "rare"})
    for u, v in links:
        down, source = behind(g, v), u in g["sources"]
        all_ = {v} | (down if v in g["boards"] else set())
        for way, asks in (("no power", ("power",)), ("no signal", ("signal", "its own board", "firmware"))):
            if way == "no power" and not (source or _of(mods[v], "needs", *asks)) or way == "no signal" and (source or not _of(mods[v], "needs", *asks)):
                continue
            sure = all_ if not source or alone else set()
            what = "power" if way == "no power" else "signals"
            out.append({"id": f"{way.split()[1]}:{u}>{v}", "on": None, "between": [u, v], "way": way, "what": f"the {what} from {the(short(mods[u]['name']))} to {the(short(mods[v]['name']))}: the lead, a plug, or the place on either side of it",
                        "stops": sorted(sure), "may": sorted((all_ | down | ({u} if source and not alone else set())) - sure), "by": "map", "likely": "rare"})
    return out


# ------------------------------------------------------------------------------------------------------- steps out of the map

def same_model(seen_on: Any, mine: str) -> bool:
    """Whether a figure was seen on this very model: its number stands in the name of the person's own."""
    own = re.sub(r"[^a-z0-9]", "", mine.lower())
    codes = [w for w in re.findall(r"[a-z0-9]+", str(seen_on or "").lower()) if len(w) >= 4 and re.search(r"\d", w) and re.search(r"[a-z]", w)]
    return any(c in own for c in codes)


def _known_for(row: dict[str, Any], model: str) -> bool:
    return any(same_model(e.get("model"), model) for e in row.get("from") or [])


def _should(row: dict[str, Any] | None, own: dict[str, Any] | None, model: str, needs: list[dict[str, Any]]) -> dict[str, Any]:
    if own:
        return {"v": [float(own["v"])] * 2, "own": True, "from": [{"who": "the label on your own part", "model": "yours", "url": None, "picture": own.get("picture")}]}
    figures = next((n.get("figures") or {} for n in needs if n.get("what") == "power" and (n.get("by") or "") == ((row or {}).get("by") or "")), {})
    return {"v": bench_run._pair(figures.get("v")) or bench_run._pair(figures.get("v_by_model")), "own": _known_for(row or {}, model), "from": (row or {}).get("from") or []}


def _way_of_reading(row: dict[str, Any], does: str, model: str) -> list[dict[str, Any]]:
    """The map's rows for one way of measuring a contact, those of the person's own model first; readings taken in two ways are never mixed."""
    unit = "ohm" if does == "ohms" else "v"
    ways: dict[str, list[dict[str, Any]]] = {}
    for x in row.get("reads") or []:
        if x.get(unit) and (unit == "v" or x.get("power") == "off"):
            ways.setdefault(str(x["when"]), []).append({**x, "own": "general" in (x.get("models") or []) or any(same_model(one, model) for one in x.get("models") or [])})
    return max(ways.values(), key=lambda rows: (any(x["own"] for x in rows), sum(x["is"] != "no proof" for x in rows)), default=[])


def steps_of_map(whole: dict[str, Any], g: dict[str, Any], faults: list[dict[str, Any]], model: str = "", labels: Iterable[dict[str, Any]] = (), inside: str = "") -> list[dict[str, Any]]:
    """Where to put the probes: the output of each source in doubt, the supply contacts of each part, the winding of a motor. Only where the map or the person's own label has a figure."""
    labels, shut, inside_ = list(labels), closed(whole), mains_inside(whole, inside)
    mods = {m["id"]: m for m in whole.get("modules") or []}
    out = []

    def add(part: str, row: dict[str, Any], does: str, should: dict[str, Any], say: str, opens: bool, loaded: bool, wakes: str = "") -> None:
        reads = _way_of_reading(row, does, model)
        if reads:  # the map says how this contact is measured, and what a reading taken that way means
            say = f"Set the meter to {'ohms' if does == 'ohms' else 'direct volts'} and measure at {the(short(mods[part]['name']))}, {row.get('by') or 'its plug'}: {reads[0]['when']}."
        out.append({"id": f"map:{does}:{part}", "do": does, "at": {"module": part, "contact": row.get("by") or "its plug"}, "side": row.get("is"), "say": say, "power": reads[0]["power"] if reads else "off" if does == "ohms" else "on", "opens": [part] if opens else [], "danger": "none",
                    "minutes": 10 if opens else 3, "needs": ["multimeter"], "should": should, "loaded": loaded, "outcomes": [], "by": "map", **({"wakes": wakes} if wakes else {}),
                    **({"reads": reads} if reads else {})})

    for part in sorted({f["on"] for f in faults if f["on"]} | {p for f in faults for p in f["between"] or []}):
        m = mods.get(part)
        if m is None or m.get("stays") or _mains(m) and inside_:
            continue
        name = the(short(m["name"]))
        own = next((x for x in labels if x.get("module") == part and isinstance(x.get("v"), (int, float)) and not isinstance(x.get("v"), bool) and x.get("dc") is not False), None)
        rows = [r for r in bench_run.meter(whole, part) or [] if not r["mains"]]
        if part in g["sources"]:
            row = next((r for r in rows if r["is"] == "gives" and r["what"] == "power"), None)
            should = _should(row, own, model, m.get("offers") or [])
            if own or should["v"]:
                free = part in shut
                add(part, row or {"by": "its plug", "is": "gives"}, "volts", should, f"Set the meter to direct volts. Red probe on plus, black probe on minus, at the output of {name}{': ' + row['by'] if row else ''}. "
                    + (f"Measure {name} by itself, with nothing joined to it." if free else "The battery or adapter that belongs to it is in its place."), False, not free, next((str(n.get("say") or "") for n in _of(m, "needs", "signal")), ""))
            continue
        if _gives(m, "motor"):  # its wires carry pulses while it runs: volts show nothing to judge by, its winding does
            figures = next(((n, n["figures"]) for n in m.get("needs") or [] if (n.get("figures") or {}).get("coil_ohm")), None)
            row = next((r for r in rows if any("ohm" in s for s in r["shows"])), None)
            if figures and row:
                add(part, row, "ohms", {"ohm": bench_run._pair(figures[1]["coil_ohm"]), "own": _known_for(row, model), "from": row["from"]}, f"Unplug the wires of {name} from the board. Set the meter to ohms, one probe on each of its two wires.", True, False)
            continue
        row = next((r for r in rows if r["is"] == "takes" and r["what"] == "power" and r["known"]), None)
        feeders = [mods[u] for u in (g["fed"].get(part), *(a for a, b in g["also"] if b == part)) if u in mods]
        if row and not inside_ and any(_how(u) & {"socket", "spring contacts"} for u in feeders):  # nobody is sent with two probes into a live plug of thirty pins
            add(part, row, "volts", _should(row, None, model, m.get("needs") or []), f"Set the meter to direct volts. With everything joined and switched on, black probe on minus and red probe on plus where {name} takes its power: {row['by']}.", True, True)
    return out


# ---------------------------------------------------------------------------------------------------------------- readings

def _span(pair: Iterable[float], unit: str) -> str:
    a, b = pair
    return f"{a:g} {unit}" if a == b else f"{a:g} to {b:g} {unit}"


def judge(should: dict[str, Any] | None, value: float) -> dict[str, str]:
    """What a reading says: {"is": good | none | some | off | much | open, "says"}. ``some``: something is there, and nobody published how much it should be on this model."""
    should = should or {}
    if ohm := should.get("ohm"):
        if value > ohm[1] * 10:
            return {"is": "open", "says": f"{value:g} ohm: the winding or its lead is broken."}
        if not should.get("own"):
            return {"is": "some", "says": f"{value:g} ohm. On other models it is {_span(ohm, 'ohm')}; nobody published the figure for yours."}
        if ohm[0] * 0.8 <= value <= ohm[1] * 1.2:
            return {"is": "good", "says": f"{value:g} ohm is what should be there ({_span(ohm, 'ohm')})."}
        return {"is": "none" if value < ohm[0] * 0.2 else "off", "says": f"{value:g} ohm, and {_span(ohm, 'ohm')} should be there."}
    size, pair = abs(value), should.get("v")
    swapped = " Plus and minus are the other way round, on the probes or on the thing; HS counts the size." if value < 0 and size >= NOTHING_V else ""
    if size < NOTHING_V or pair and size < pair[0] * 0.1:
        return {"is": "none", "says": f"{value:g} V: nothing arrives there."}
    if not pair or not should.get("own"):
        known = f" On other models it is {_span(pair, 'V')}; nobody published the figure for yours, so hold it against the label." if pair else " Nobody published what should be there."
        return {"is": "some", "says": f"{value:g} V: something arrives.{known}{swapped}"}
    if pair[0] * (1 - NEAR) <= size <= pair[1] * (1 + NEAR):
        return {"is": "good", "says": f"{size:g} V is what should be there ({_span(pair, 'V')}).{swapped}"}
    if size > pair[1] * 1.3:
        return {"is": "much", "says": f"{size:g} V is far more than the {_span(pair, 'V')} that should be there. Pull the plug: it can destroy what is joined to it."}
    return {"is": "off", "says": f"{size:g} V is neither the {_span(pair, 'V')} that should be there nor nothing. HS clears and blames nothing by it.{swapped}"}


def _meant(step: dict[str, Any], value: float) -> dict[str, str] | None:
    """What the map says such a reading means, where it says it of this very contact: "whole" is good, "faulty" speaks against the part, "no proof" decides nothing, and nor does a row seen on another model."""
    unit = "ohm" if step["do"] == "ohms" else "v"
    row = next((r for r in step.get("reads") or [] if bench_run._pair(r.get(unit)) and bench_run._pair(r[unit])[0] <= abs(value) <= bench_run._pair(r[unit])[1]), None)
    if row is None:
        return None
    says = f"{value:g} {'ohm' if unit == 'ohm' else 'V'}: {row.get('means')}"
    if not row.get("own"):
        return {"is": "told", "says": f"{says} That was seen on {', '.join(map(str, row.get('models') or ['another model']))}, so HS decides nothing by it."}
    return {"is": {"whole": "good", "faulty": "bad"}.get(str(row.get("is")), "told"), "says": says}


def fed(parts: Iterable[str], faults: list[dict[str, Any]], g: dict[str, Any]) -> set[str]:
    """The faults that cannot be where these parts are seen running: they get their power and their signals, so whatever lies before them on that way is whole. A weak supply is not cleared by it."""
    out: set[str] = set()
    for part in parts:
        way = set(way_to(g, part))
        before = way - {part}
        out |= {f["id"] for f in faults if f["way"] != "weak" and (f["by"] == "map" and f["on"] in before or f["between"] and f["between"][1] in way and f["way"] in ("no power", "no signal", "short", "broken")
                                                                or f["by"] != "map" and f["on"] in before and f["way"] in ("no power", "short"))}
    return out


def _by_reading(step: dict[str, Any], got: str, faults: list[dict[str, Any]], g: dict[str, Any]) -> tuple[set[str], set[str], set[str]]:
    """(out, pointed at, less likely): what a reading at one place says about every fault, by the way the electricity takes."""
    part, none = step["at"].get("module"), (set(), set(), set())
    if not part or step["do"] == "volts" and not step.get("side"):
        return none
    pick = lambda want: {f["id"] for f in faults if f.get("in", True) and want(f)}  # noqa: E731
    before = set(way_to(g, part)[:-1])
    itself, short_ = pick(lambda f: f["on"] == part), pick(lambda f: f["way"] == "short")
    if got == "bad":
        return set(), itself, set()
    if step["do"] == "ohms":
        winding = pick(lambda f: f["on"] == part and f["way"] in ("broken", "short", "no power"))
        return {"open": (set(), winding, set()), "none": (set(), winding, set()), "good": (set(), set(), winding)}.get(got, none)
    if step.get("side") == "gives":
        if got == "none" and (step.get("wakes") or not itself):
            return none
        weak = pick(lambda f: f["on"] == part and f["way"] == "weak")
        if got == "none":  # a weak one gives its volts: this one is dead
            return weak if step.get("loaded") else weak | pick(lambda f: f["on"] != part), itself - weak, set()
        if got == "low":
            return set(), itself, set()
        return {"good": (pick(lambda f: f["on"] == part and f["way"] in ("no power", "empty", *(["weak"] if step.get("loaded") else []))), set(), set()), "some": (set(), set(), itself), "much": (set(), itself, set())}.get(got, none)
    if got == "low":  # it carries its load and falls: the supply is weak, something on it takes too much, or a contact on the way is bad
        return set(), short_ | pick(lambda f: f["way"] == "weak" and f["on"] in before or f["way"] == "no power" and bool(f["between"]) and f["between"][1] in before | {part}), set()
    feeding = pick(lambda f: f["way"] in ("no power", "weak") and (f["on"] in before or bool(f["between"]) and f["between"][1] in before | {part}) or f["by"] == "map" and f["on"] in before)
    return {"good": (feeding, itself - pick(lambda f: f["way"] == "program"), set()), "some": (set(), set(), feeding), "none": (itself - short_, feeding, set()), "much": (set(), feeding, set())}.get(got, none)


# ----------------------------------------------------------------------------------------------------------- cutting down

def refused(step: dict[str, Any], whole: dict[str, Any], inside: str = "") -> str:
    """Why HS does not lead to a step; empty where it may be shown. Every step goes through here, whoever wrote it, and a field that is missing counts as unsafe."""
    shut, part = closed(whole), (step.get("at") or {}).get("module")
    opens, danger, power = step.get("opens"), step.get("danger"), step.get("power")
    if danger in NEVER:
        return f"It leads to a danger HS leads nobody to: {danger}."
    if danger not in DANGERS or step.get("do") not in DO or power not in ("on", "off") or not isinstance(opens, list) or step.get("by") == "agent" and not isinstance(step.get("most_v"), (int, float)):
        return "Its fields do not say whether it is safe."
    if (step.get("most_v") or 0) > MOST_V:
        return f"There can be {step['most_v']:g} V where hands or probes go."
    if hit := next((p for p in opens if p in shut), None):
        return f"It opens {the(name_of(whole, hit))}. {shut[hit]}"
    if part in stays(whole):
        return f"{name_of(whole, part)}: {shut[part]}"
    should = step.get("should") or {}
    if {"v_ac", "v_mains"} & set(should) or should.get("v") and max(should["v"]) > MOST_V:
        return f"There can be more than {MOST_V:g} V."
    if power == "on" and opens and mains_inside(whole, inside):
        return "The machine would be open while its mains supply is plugged in."
    if power == "on" and step["do"] in ("ohms", "beep") or power == "on" and opens and step["do"] in ("leave out", "swap", "reseat", "clean"):
        return "Parts are taken out and leads are tried only with every plug pulled."
    if part in shut and step["do"] in ("ohms", "beep", "clean") and WHY_CLOSED["battery"] != shut[part]:
        return shut[part]
    return ""


def tier(step: dict[str, Any]) -> int:
    """0 nothing opened, nothing measured; 1 a swap, or a probe from outside; 2 open, every plug pulled; 3 open, with low volts on."""
    if step.get("opens"):
        return 3 if step["power"] == "on" else 2
    return 1 if step["do"] in ("volts", "ohms", "beep", "swap", "clean", "reseat") else 0


def _effect(step: dict[str, Any], answer: dict[str, Any], faults: list[dict[str, Any]], g: dict[str, Any], sometimes: bool = False) -> tuple[set[str], set[str], set[str], str]:
    """(out, pointed at, less likely, what it says) of one answer. ``sometimes``: the fault comes and goes, so a part that runs just now clears nothing."""
    known = {f["id"] for f in faults}
    out, at, less = set(), set(), set()
    if isinstance(answer.get("value"), (int, float)) and not isinstance(answer["value"], bool):
        got = _meant(step, float(answer["value"])) or judge(step.get("should"), float(answer["value"]))
        if got["is"] == "off" and step.get("side") and step["do"] == "volts" and abs(float(answer["value"])) < step["should"]["v"][0]:
            much = f"{abs(float(answer['value'])):g} V, and {_span(step['should']['v'], 'V')} should be there: "
            got = {"is": "low", "says": much + ("the supply gives in, or something takes too much, or a contact on the way is bad." if step["side"] == "takes" else "this supply is not right." if not step.get("loaded") else "it is not right, or something on it takes too much.")}
        says = got["says"] + (f" That decides nothing: some of this kind give nothing until the machine wakes them. {step['wakes']}" if got["is"] == "none" and step.get("wakes") else "")
        if step["do"] in ("volts", "ohms"):
            out, at, less = _by_reading(step, got["is"], faults, g)
        chosen = next((o for o in step.get("outcomes") or [] if o.get("when") == got["is"]), None)
    else:
        chosen = next((o for o in step.get("outcomes") or [] if o["id"] == answer.get("outcome")), None)
        says = chosen["say"] if chosen else "You could not do this one."
        if chosen and chosen.get("when") and step["do"] in ("volts", "ohms"):  # the person held it against the label themselves
            out, at, less = _by_reading(step, "low" if chosen["when"] == "off" else chosen["when"], faults, g)
    if chosen:
        clears = set(chosen.get("clears") or [])
        unseen = {f["id"] for f in faults if f["id"] in clears and f["way"] in UNSEEN or f["id"] in clears and f["by"] == "map"} if step["do"] in ("look", "listen", "feel") else set()
        out, at, less = out | clears - unseen, at | set(chosen.get("points") or []), less | unseen | set(chosen.get("less") or [])
        whole_way = fed(chosen.get("runs") or [], faults, g) - at
        out, less = (out, less | whole_way) if sometimes else (out | whole_way, less)
        if not chosen.get("works_again"):  # the step would have mended these, and it did not: another part in its place clears the old one, cleaning may have been done badly
            tried = {i for o in step.get("outcomes") or [] if o.get("works_again") for i in o.get("points") or []} - at
            out, less = (out | tried, less) if step["do"] in ("swap", "leave out") else (out, less | tried)
    # "the part itself" is whatever somebody named there; pointing goes over to that, clearing does not
    place = {f["id"]: f["on"] or tuple(f["between"] or ()) for f in faults}
    whole = {place[i] for i in at if i in place and i.startswith(("part:", "power:", "signal:"))}
    at |= {f["id"] for f in faults if f["by"] != "map" and place[f["id"]] in whole and f["id"] not in out}
    return out & known, at & known, less & known, says


def means(step: dict[str, Any] | None, answer: dict[str, Any]) -> str:
    """What one answer says, in words, for the list of what was done."""
    if step is None:
        return "You mended it, and it works." if answer.get("helped") else "You mended it, and it did not help." if answer.get("fault") else "It is out of the way."
    return _effect(step, answer, [], {"fed": {}})[3]


def stand(faults: list[dict[str, Any]], said: dict[str, str], steps: list[dict[str, Any]], answers: list[dict[str, Any]], g: dict[str, Any], whole: dict[str, Any], sometimes: bool = False, two: bool = False, runs: Iterable[str] = ()) -> list[dict[str, Any]]:
    """Every fault with where it stands: {..., "in", "points": how many answers point at it, "sure": one pointed at it alone, "weight", "doubt", "because": [{says, for, step?}]}.
    ``two``: a fault that explains only a part of what does not work stays in as well."""
    dead, good = {k for k, v in said.items() if v == DEAD}, {k for k, v in said.items() if v == WORKS}
    rows = {f["id"]: {**f, "in": True, "points": 0, "sure": False, "doubt": False, "weight": LIKELY.get(str(f.get("likely")), 1.0), "because": []} for f in faults}
    moving = [k for k in runs if not sometimes]
    alive_way = fed(moving, faults, g)
    whole_story = any(dead <= {*f["stops"], *f["may"]} for f in faults)

    def note(r: dict[str, Any], says: str, for_: bool = False, step: str | None = None) -> None:
        r["because"].append({"says": says, "for": for_, **({"step": step} if step else {})})

    for r in rows.values():
        stops, may = set(r["stops"]), set(r["may"])
        hit = stops & good or (may & good if r["by"] == "map" and r["way"] == "no power" and not (set(r["between"] or [r["on"]]) & dead) else set())
        if hit and sometimes:
            r["weight"] /= 2
            note(r, f"It would stop {_all(whole, hit)}, and that works at times.")
        elif hit:
            r["in"] = False
            note(r, f"Then {_all(whole, hit)} could not work, and you say {'it does' if len(hit) == 1 else 'they do'}." if hit & stops else f"{_all(whole, hit).capitalize()} {_does(hit, True)}, so power comes that far.")
        elif r["id"] in alive_way:
            r["in"] = False
            note(r, f"{_all(whole, moving).capitalize()} {'runs' if len(moving) == 1 else 'run'}, so what feeds {'it' if len(moving) == 1 else 'them'} is whole.")
        elif left := dead - stops - may:
            note(r, f"It would not explain why {_all(whole, left)} {_does(left, False)} work.")
            if whole_story and not two:
                r["in"], r["part"] = False, True
            else:
                r["weight"] /= 4
    for r in rows.values():
        if r["in"] and r.get("shown"):  # a picture shows it: that points at it as an answer would, and is no proof
            r["points"], r["pictured"], r["weight"] = 1, True, r["weight"] * 2
            note(r, "A picture shows it.", True)
    by_id = {s["id"]: s for s in steps}
    for a in answers:
        step = by_id.get(a.get("step"))
        if step is None:
            continue
        alive = {i for i, r in rows.items() if r["in"]}
        out, at, less, says = _effect(step, a, list(rows.values()), g, sometimes)
        one = _places([rows[i] for i in at & alive])
        alone = len(one) == 1
        for i in (out | at | less) & alive | {i for i in at if rows[i].get("ruled") and len(at) == 1}:
            r = rows[i]
            note(r, says, i in at, step["id"])
            if i in less:
                r["weight"] /= 8 if r.get("pictured") else 4
                if r.pop("pictured", False):  # who looked at the thing itself knows more than a picture
                    r["points"] -= 1
            if i in at:
                r["points"] += 1
                r["read"] = r.get("read") or step["do"] in ("volts", "ohms") and r["on"] is not None and r["on"] == step["at"].get("module")
                r["sure"] = r["sure"] or alone or len(at) == 1
                if i in out or r.get("ruled"):  # seen by itself now, and ruled out before
                    r.update({"doubt": True, "in": True})
            elif i in out:  # "it cannot be this" weighs more than "it is one of these", and not more than "it is this"
                r["ruled"], r["doubt"], r["in"] = True, r["doubt"] or r["sure"], r["sure"]
    for a in answers:
        if a.get("fault") in rows and a.get("helped") is False:
            rows[a["fault"]].update({"in": False, "points": 0, "doubt": False})
            note(rows[a["fault"]], "You mended this, and it did not help.")
    for r in rows.values():
        r.pop("ruled", None)
        if r["doubt"]:
            r["sure"] = False
            note(r, "Your answers disagree about this one, so it stays in.")
    return list(rows.values())


def _places(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Each place once: where an agent named what goes wrong with a part, "the part itself" says nothing more."""
    named = {r["on"] for r in rows if r["by"] != "map" and r["on"]} | {tuple(r["between"]) for r in rows if r["by"] != "map" and r["between"]}
    return [r for r in rows if r["by"] != "map" or (r["on"] or tuple(r["between"])) not in named]


def left_over(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """The faults still in, what the answers point at first."""
    return sorted(_places([r for r in rows if r["in"]]), key=lambda r: (not r["sure"], -r["points"], -r["weight"], r["id"]))


def _focus(left: list[dict[str, Any]], out: set[str] = frozenset(), at: set[str] = frozenset(), pictures: bool = True) -> list[dict[str, Any]]:
    """What the search comes down to: what most answers point at, or all that is left where none does. Without ``pictures``: a photograph makes a fault likelier and does not narrow the search."""
    stay = [(r, r["points"] - (not pictures and bool(r.get("pictured"))) + (r["id"] in at)) for r in left if r["id"] not in out - at]
    most = max((n for _, n in stay), default=0)
    return [r for r, n in stay if n == most]


def _bands(step: dict[str, Any]) -> list[dict[str, Any]]:
    """The answers a step can get, to see beforehand what each would leave."""
    if step["do"] in ("volts", "ohms") and step.get("should"):
        pair = step["should"].get("v") or step["should"].get("ohm")
        mid = sum(pair) / 2 if pair else 5.0
        return [{"step": step["id"], "value": v} for v in (mid, 0.0 if step["do"] == "volts" else mid * 1000 + 1)]
    return [{"step": step["id"], "outcome": o["id"]} for o in step.get("outcomes") or []]


def next_step(rows: list[dict[str, Any]], steps: list[dict[str, Any]], answers: list[dict[str, Any]], g: dict[str, Any], whole: dict[str, Any], inside: str = "", sometimes: bool = False) -> dict[str, Any] | None:
    """The safest step that still tells what is left apart, then the one that tells most, then the quickest; None where no step does."""
    left = left_over(rows)
    now, asked, best = _focus(left, pictures=False), {a.get("step") for a in answers}, None
    weigh = lambda some: sum(r["weight"] for r in some)  # noqa: E731
    for s in steps:
        if s["id"] in asked or s.get("gate") or refused(s, whole, inside):
            continue
        expect = share = 0.0
        useful = False
        for band in _bands(s):
            out, at, _, _ = _effect(s, band, rows, g, sometimes)
            then = _focus(left, out, at, pictures=False)
            useful = useful or {r["id"] for r in then} != {r["id"] for r in now} and (not then or weigh(then) < weigh(now)) or len(now) == 1 and bool(at & {now[0]["id"]})
            chance = weigh([r for r in now if r["id"] in at]) or weigh([r for r in now if r["id"] not in out]) / 2 + 0.1
            expect, share = expect + chance * weigh(then), share + chance
        if not useful:
            continue
        told = 1 - expect / (share * weigh(now)) if share and now else 0.0
        key = (tier(s), -round(told, 1), s.get("minutes") or 5, s["id"])
        if best is None or key < best[0]:
            best = (key, s)
    return best[1] if best else None


def with_labels(steps: Iterable[dict[str, Any]], labels: Iterable[dict[str, Any]]) -> list[dict[str, Any]]:
    """Steps that measure a supply whose figure stands on the person's own label, with that figure."""
    by = {x["module"]: x for x in labels if x.get("module") and isinstance(x.get("v"), (int, float)) and x.get("dc") is not False}
    here = lambda s: s["do"] == "volts" and s.get("side") and not s.get("should") and (s.get("at") or {}).get("module") in by  # noqa: E731
    return [{**s, "should": _should(None, by[s["at"]["module"]], "", [])} if here(s) else s for s in steps]


def supply_care(part: str | None, supplies: Iterable[str], labels: Iterable[dict[str, Any]]) -> str:
    """What HS says to every swap of a supply or a battery, whoever proposed it: the wrong one destroys the thing. Empty where the part is none."""
    if part not in supplies:
        return ""
    own = next((x for x in labels if x.get("module") == part and x.get("v")), None)
    same = "Only with one that has the same volts, at least the same amps, the same plug and the same pole in its middle as its own label says. The wrong volts destroy the thing."
    return f"{same} On yours it says: {own['says']}." if own else f"{same} HS has not seen the label of yours: read it first."


def placed(steps: Iterable[dict[str, Any]], g: dict[str, Any]) -> list[dict[str, Any]]:
    """Steps that measure volts, with the side they are taken on: at the output of a source by itself, or where a part takes in its power (``entry``) while everything is on. Anywhere else
    on a part, behind a converter on a board for one, HS does not know what volts or none of them mean, and only the step's own outcomes count."""
    side = lambda at: "gives" if at.get("module") in g["sources"] else "takes" if at.get("module") and at.get("entry") is True else None  # noqa: E731
    return [{**s, "side": side(s["at"]), "loaded": side(s["at"]) != "gives"} if s["do"] == "volts" and not s.get("side") and s.get("at") else s for s in steps]


def still_to_do(fault: dict[str, Any], answers: Iterable[dict[str, Any]]) -> dict[str, Any]:
    """The fault with its mend as it stands now: what the person did already while looking for it is marked, and the minutes are those that are left."""
    mend = fault.get("mend")
    if not mend:
        return fault
    did = {a["step"] for a in answers if a.get("step") and (a.get("outcome") or a.get("value") is not None)}
    steps = [{"say": s, "minutes": None, "step": None} if isinstance(s, str) else s for s in mend.get("steps") or []]
    steps = [{**s, "done": s.get("step") in did} for s in steps]
    timed = [s["minutes"] for s in steps if s.get("minutes") is not None]
    return {**fault, "mend": {**mend, "steps": steps, "minutes": round(sum(s["minutes"] for s in steps if not s["done"] and s.get("minutes") is not None)) or mend.get("minutes") if timed and any(s["done"] for s in steps) else mend.get("minutes")}}


def cheapest(rows: list[dict[str, Any]], whole: dict[str, Any]) -> list[dict[str, Any]]:
    """What is left, in the order to try it: what needs no part and the least skill first."""
    skill = {"anyone": 0, "screwdriver": 1, "soldering iron": 2}
    return sorted(rows, key=lambda r: (skill.get(((r.get("mend") or {}).get("skill")), 3), bool((r.get("mend") or {}).get("buy")), (r.get("mend") or {}).get("minutes") or 999, -r["weight"]))


def find(whole: dict[str, Any], said: dict[str, str], *, faults: Iterable[dict[str, Any]] = (), steps: Iterable[dict[str, Any]] = (), answers: Iterable[dict[str, Any]] = (), absent: Iterable[str] = (), model: str = "", labels: Iterable[dict[str, Any]] = (),
         sometimes: bool = False, inside: str = "", battery: bool = False, seen: Iterable[dict[str, Any]] = (), strange: Iterable[str] = (), runs: Iterable[str] = ()) -> dict[str, Any]:
    """The state of the search: {"end", "says", "next", "fault", "left", "out", "refused", "stop"}.

    ``answers``: [{step, outcome | value}] in their order, {settled: danger} when a dangerous part is out, {fault, helped: true | false} after mending. ``seen``: damage somebody saw,
    [{danger, say}]. ``runs``: parts that move or light though their job is not done. ``strange``: what the thing does that it should not (``STRANGE``), where nothing has stopped working. ``battery``: there is one, whatever the map says. ``end`` is None while there is a next step, else one of: nothing (nobody said what does not work), stop (a danger comes
    first), found (an answer points at this one alone, or nothing else is left beside it), left (one comes first, and nothing has shown it: HS cannot tell), workshop (it lies where HS leads nobody), one of (several HS cannot tell apart), cannot tell, mended."""
    answers, faults, steps = list(answers), list(faults), list(steps)
    base: dict[str, Any] = {"schema": SCHEMA, "end": None, "says": "", "more": "", "next": None, "fault": None, "stop": None, "left": [], "out": [], "refused": [], "two": False}
    settled = {a["settled"] for a in answers if a.get("settled")}
    gate = next((a for a in answers if a.get("step") == GATE), None)
    strange = list(strange)
    risks = [*seen, *([{"danger": "smoke or sparks", "say": "You said that it smokes or sparks."}] if "smoke or sparks" in strange else []), *([{"danger": gate["outcome"], "say": "You said so."}] if gate and gate.get("outcome") in STOPS_ALL else [])]
    if stop := next((s for s in risks if s.get("danger") in STOPS_ALL and s["danger"] not in settled), None):
        return {**base, "end": "stop", "says": STOP_WORDS[stop["danger"]], "stop": {k: stop.get(k) for k in ("danger", "say", "picture", "at", "sure")}}
    dead = [k for k, v in said.items() if v == DEAD]
    if not dead and not (strange and faults):
        return {**base, "end": "nothing", "says": "Say first what does not work." if not strange else "Nobody has worked out yet what can be behind it."}
    if gate is None and not settled and (battery or any(_gives(m, "battery") for m in whole.get("modules") or [])):
        return {**base, "says": "One thing comes before everything else.", "next": FIRST}
    g = graph(whole, absent)
    every = [*from_map(whole, g, dead), *faults]
    labels = list(labels)
    ways = [*steps_of_map(whole, g, every, model, labels, inside), *(mine := with_labels(placed(steps, g), labels))]
    same = {(s["do"], s["at"].get("module"), s.get("side")) for s in mine if s["do"] in ("volts", "ohms")}
    ways = [s for s in ways if s.get("by") != "map" or (s["do"], s["at"].get("module"), s.get("side")) not in same]  # one place is measured once: the step that says it in more words stays
    two = False
    runs = [k for k in runs if k in {m["id"] for m in whole.get("modules") or []}]
    rows = stand(every, said, ways, answers, g, whole, sometimes, runs=runs)
    if not any(r["in"] for r in rows) and any(r.get("part") for r in rows):
        two, rows = True, stand(every, said, ways, answers, g, whole, sometimes, two=True, runs=runs)
    left, shut = left_over(rows), closed(whole)
    for r in left:
        r.update(still_to_do(r, answers))
        if r["on"] in shut:
            r["shut"] = shut[r["on"]]
        if (r.get("mend") or {}).get("do") == "swap" and (care := supply_care(r["on"], shut, labels)):
            r["care"] = care
    base |= {"left": left, "out": [r for r in rows if not r["in"]], "refused": [{"id": s["id"], "say": s["say"], "why": why} for s in ways if (why := refused(s, whole, inside))], "two": two, "ways": {s["id"]: s for s in (FIRST, *ways)}}
    if won := next((a for a in answers if a.get("helped")), None):
        return {**base, "end": "mended", "says": "It works again.", "fault": next((r for r in rows if r["id"] == won.get("fault")), None)}
    if any(o["id"] == a.get("outcome") and o.get("works_again") for s in ways for a in answers if a.get("step") == s["id"] for o in s.get("outcomes") or []):
        return {**base, "end": "mended", "says": "It works again.", "fault": next(iter(_focus(left)), None)}
    if not left:
        return {**base, "end": "cannot tell", "says": "HS cannot tell from this.", "more": "Everything it thought of is ruled out by what you saw and measured: it is something else, or one answer is not as it seemed."}
    one = left[0] if left[0]["sure"] and not (len(left) > 1 and left[1]["sure"] and left[1]["points"] >= left[0]["points"]) else None
    step = None if one else next_step(rows, ways, answers, g, whole, inside, sometimes)
    if step and step["do"] == "swap" and (care := supply_care((step.get("at") or {}).get("module"), shut, labels)):
        step = {**step, "care": care}
    if step:
        return {**base, "says": f"{len(left)} things can still be at fault." if len(left) > 1 else "One thing is left. One more step shows whether it is that.", "next": step}
    top = _focus(left)
    if one is None and (len(top) == 1 or top and all(r.get("read") and r["on"] == top[0]["on"] for r in top)):
        one = top[0]
    if one is None and all((r.get("mend") or {}).get("skill") == "workshop" or r["on"] in shut for r in top):
        wall = "The wall's voltage is inside: do not open it. " if mains_inside(whole, inside) else ""
        return {**base, "end": "one of", "says": f"It is one of these {len(top)}, and all of them are work for a workshop.", "more": f"{wall}Take this list along, with what you found."}
    if one is None:
        return {**base, "end": "one of", "left": [*cheapest(top, whole), *(r for r in left if r not in top)], "says": f"HS cannot tell these {len(top)} apart from here.", "more": "Begin with the one that is cheapest to try."}
    if one["on"] in stays(whole):
        return {**base, "end": "workshop", "fault": one, "says": f"At fault, as far as HS can tell from outside: {one['what']}.", "more": f"{shut[one['on']]} A workshop takes over here, or the collection for old appliances."}
    others = len(left) - 1
    rest = f"{others} other thing{' is' if others == 1 else 's are'} not ruled out." if others else ""
    if one["sure"] or one["points"] and not others:
        return {**base, "end": "found", "says": f"{'Most likely' if others else 'At fault'}: {one['what']}.", "more": rest, "fault": one}
    told = [r for r in left if any(b.get("for") and b.get("step") for b in r["because"])]
    if one.get("read") and all(r["on"] == one["on"] for r in told):  # a meter says that it is this part, and not yet what in it
        return {**base, "end": "found", "says": f"It lies in {the(name_of(whole, one['on']))}. First in line there: {one['what']}.", "more": rest, "fault": one}
    # pointed at together with others, or by a photograph alone, is no finding: on 26 December 2026 HS called a spring "most likely" that way, and it was the roller
    why = "Your answers point at it among others, and none at it alone." if any(b.get("for") and b.get("step") for b in one["because"]) else "Only a photograph points at it." if one["points"] else "Nothing you saw or measured points at it."
    skipped = [s_["say"] for s_ in ways if any(a.get("step") == s_["id"] and a.get("value") is None and not a.get("outcome") for a in answers) and any(one["id"] in [*(o.get("points") or []), *(o.get("clears") or []), *(o.get("less") or [])] for o in s_.get("outcomes") or [])]
    return {**base, "end": "left", "says": f"{'HS cannot tell from this. First in line' if others else 'Only this is left'}: {one['what']}.", "more": " ".join(x for x in (why, rest or "It is what remains.", "A step you could not do would show it." if skipped else "") if x), "undone": skipped, "fault": one}
