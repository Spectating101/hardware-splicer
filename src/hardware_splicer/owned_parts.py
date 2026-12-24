"""Parts out of things the person already owns: used first, on dimensions they will measure, never on ones HS assumes.

HS holds CAD for a few donors only. For any other donor its geometry gate stopped every salvaged motor, belt or bracket,
so a curtain opener for someone with a working printer carriage was designed entirely from new parts (22 Dec 2026).
Someone who owns the thing can measure it. A design may therefore use an owned part it knows only roughly if it says, for
each figure it relies on, what it assumed, over what range the design still works and how to measure it. HS checks that
those are stated and hold together; the figures stay open (``measure_first``) until the person gives them, and a measured
figure outside its range fails the design. Nothing about the part is taken as known because the design passed.
"""
from __future__ import annotations

import json
import math
import re
from pathlib import Path
from typing import Any

from .salvage_spec import loose_cells, moved

SCHEMA = "hardware_splicer.owned_parts.v1"
FILE = "owned.json"
FITS = frozenset({"mm", "cm", "m"})
ELECTRICAL = frozenset({"v", "a", "ma", "w", "ohm", "rpm", "nm", "n", "ah", "mah"})
MOVES_OR_POWERS = frozenset({"motor", "motion", "servo", "pump", "psu", "battery", "charger", "fan", "heater", "driver", "valve"})
JOINS = frozenset({"motor", "motion", "servo", "structure", "enclosure"})


def labels(have: list[dict[str, Any]]) -> list[str]:
    """What to call each thing: its name, and its state too where two have the same name (two phones on one bench)."""
    names = [str(h["name"]) for h in have]
    return [n if names.count(n) == 1 or not h.get("condition") else f"{n}, {re.split(r'[;.]', str(h['condition']))[0].strip()}" for n, h in zip(names, have)]


def things(have: list[dict[str, Any]], donors: list[str | None]) -> dict[str, Any]:
    return {"schema": SCHEMA, "things": [
        {"id": f"own-{i}", "name": h["name"], "label": label, "condition": h.get("condition") or "", "donor": donor,
         "measured": {str(k): v for k, v in (h.get("measured") or {}).items()}}
        for i, (h, donor, label) in enumerate(zip(have, donors, labels(have)), 1)]}


_LOW_VOLTS = re.compile(r"(?<![\d.])(?:3\.3|3\.7|5|6|7\.4|9|12|19|24|36|48)(?:\.0)? ?V\b")


def _key(what: Any) -> str:
    return " ".join(re.findall(r"[a-z0-9]+", str(what).lower()))


def _figure(v: Any) -> float | None:
    return float(v) if isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v) else None


def is_owned(line: Any) -> bool:
    return isinstance(line, dict) and bool(line.get("owned"))


def _measure(line: dict[str, Any], at: str, part: str, thing: dict[str, Any], kind: str, supply: tuple[float, float] | None = None) -> tuple[list[str], list[dict[str, Any]]]:
    """(failures, the figures to measure) of one line's ``measure`` rows."""
    fails: list[str] = []
    figures: list[dict[str, Any]] = []
    rows = line.get("measure")
    if not isinstance(rows, list) or not rows:
        fails.append(f"{at}: measure is a list of the figures the design relies on and nobody has measured yet")
        return fails, figures
    units = set()
    for row in rows:
        row = row if isinstance(row, dict) else {}
        what, unit = str(row.get("what") or "").strip(), str(row.get("unit") or "").strip()
        low, guess, high = (_figure(row.get(k)) for k in ("works_from", "assumed", "works_to"))
        if len(what) < 4 or not unit or None in (low, guess, high) or len(str(row.get("how") or "").strip()) < 12:
            wrong = [k for k, v in (("works_from", low), ("assumed", guess), ("works_to", high)) if v is None] + [f"{k} (missing)" for k, v in (("what", what), ("unit", unit)) if not v] \
                + (["how (say it in a few words, with what tool and where)"] if len(str(row.get("how") or "").strip()) < 12 else [])
            fails.append(f"{at}: each measure row needs what, unit, assumed, works_from, works_to (numbers) and how (how the client measures it); "
                         f"in \"{what or 'a row with no what'}\" it is {', '.join(wrong) or 'what, which is too short'}")
            continue
        if not low <= guess <= high or low == high:
            fails.append(f"{at}: {what}: assumed {guess:g} {unit} must be inside works_from {low:g} to works_to {high:g}, and the "
                         "range must be wider than one value, since nobody has measured it")
            continue
        units.add(unit.lower())
        entry = {"owned": thing["id"], "thing": thing.get("label") or thing["name"], "part": part, "what": what, "unit": unit, "assumed": guess,
                 "works_from": low, "works_to": high, "how": str(row["how"]).strip()}
        # A supply that nothing backs: not the entry for this very thing, not its name, not the person's meter. The design may be right; nothing shows it.
        entry["shown"] = _backed(unit.lower(), guess, thing, supply)
        given = next((_figure(v) for k, v in thing.get("measured", {}).items() if _key(k) in (_key(what), _key(f"{what} {unit}"))), None)
        if given is not None:
            entry.update(measured=given, fits=low <= given <= high, shown=True)
            if not entry["fits"]:
                fails.append(f"{at}: {what}: the client measured {given:g} {unit}; the design works from {low:g} to {high:g} {unit}")
        figures.append(entry)
    if kind in JOINS and not units & FITS:
        fails.append(f"{at}: it has to be joined to something: give at least one dimension to measure, in mm")
    if kind in MOVES_OR_POWERS and not units & ELECTRICAL:
        fails.append(f"{at}: it moves or powers something: give at least one electrical or motion figure to measure (V, A, rpm)")
    return fails, figures


def _backed(unit: str, guess: float, thing: dict[str, Any], supply: tuple[float, float] | None) -> bool:
    if unit not in ELECTRICAL or unit == "v" and 100 <= guess <= 125 and "110 V AC" in str(thing.get("known")):
        return True
    if unit != "v":
        return supply is not None or "V DC" in str(thing.get("known"))
    return supply is not None and supply[0] <= guess <= supply[1] or bool(re.search(rf"(?<![\d.]){guess:g} ?v(?: DC)?\b", f"{thing.get('name')} {thing.get('condition')}", re.I)) or f"from {guess:g} V DC" in str(thing.get("known"))


def not_shown(figures: Any) -> list[dict[str, Any]]:
    """Of the figures to measure, those about a supply that nothing HS knows of the thing and nothing the person measured backs. A design that rests on one has not been
    shown to work, whatever its tests say (a fan for the wall socket on a 12 V rail passed all of them, 24 Dec 2026)."""
    return [f for f in figures if isinstance(f, dict) and f.get("shown") is False] if isinstance(figures, list) else []


def donor_lines(bom: list[Any], catalogue: dict[str, Any]) -> tuple[list[str], list[dict[str, Any]], set[str]]:
    """The same for a part out of a donor still to be found, where the line gives ``measure`` rows: (failures, the figures to
    measure, the part numbers whose fit rests on them). HS has a drawing of few donors; the person will have the thing in hand."""
    kinds = {(d["id"], p.get("key")): str(p.get("kind") or "") for d in catalogue.get("devices") or [] for p in d.get("provides") or []}
    fails, figures, covered = [], [], set()
    for line in bom:
        if not isinstance(line, dict) or is_owned(line) or str(line.get("origin") or "").lower() != "salvaged" or not line.get("measure"):
            continue
        part, donor = str(line.get("part_number") or ""), str(line.get("donor") or str(line.get("source") or "").removeprefix("donor:"))
        bad, rows = _measure(line, f"salvaged part {part}", part, {"id": donor, "name": donor}, kinds.get((donor, line.get("provides")), ""))
        if not bad and not {r["unit"].lower() for r in rows} & FITS:
            bad = [f"salvaged part {part}: give at least one dimension to measure, in mm, that says how it is fixed or what it drives"]
        fails += bad
        figures += rows
        if part and not bad:
            covered.add(part)
    return fails, figures, covered


def check(bom: list[Any], owned: dict[str, Any], catalogue: dict[str, Any]) -> tuple[list[str], list[dict[str, Any]]]:
    """(failures, measure_first). ``measure_first`` holds every figure the design relies on, with the person's own
    figure and whether it is in range when they have given one."""
    known = {t["id"]: t for t in owned.get("things") or []}
    kinds = {(d["id"], p.get("key")): str(p.get("kind") or "") for d in catalogue.get("devices") or [] for p in d.get("provides") or []}
    fails, figures = [], []
    for i, line in enumerate(bom, 1):
        if not is_owned(line):
            continue
        part = str(line.get("part_number") or f"line {i}")
        at = f"owned part {part}"
        thing = known.get(str(line["owned"]))
        if thing is None:
            fails.append(f"{at}: owned is {line['owned']!r}; use the id of a thing in inventory.json ({', '.join(known) or 'none'})")
            continue
        device = next((d for d in catalogue.get("devices") or [] if d.get("id") == thing.get("donor")), None)
        # a thing that must not be opened may still have pieces that lie loose in it; only those, and only by their name
        if device is not None and not device.get("gives") and line.get("provides") not in (device.get("lifts_out") or {}):
            fails.append(f"{at}: nothing may be taken from this thing: {'; '.join(device.get('hazards') or ['it is dangerous to open'])}"
                         + (f". What lifts out without opening it: {'; '.join(f'{k} ({v})' for k, v in device['lifts_out'].items())}; say so with `provides`" if device.get("lifts_out") else ""))
            continue
        if cells := loose_cells(line):
            fails.append(f"{at}: {cells}")
            continue
        if instead := moved(thing.get("donor"), line.get("provides")):
            fails.append(f"{at}: {line['provides']} is not in this thing. Instead: {instead}")
            continue
        if str(line.get("origin") or "").lower() != "salvaged":
            fails.append(f"{at}: origin must be salvaged")
        if _figure(line.get("unit_price_ntd")) != 0.0:
            fails.append(f"{at}: unit_price_ntd is 0 for a part the client owns; what it takes to fit it goes on its own lines")
        relied = json.dumps([line.get(k) for k in ("measure", "provides", "requires")], ensure_ascii=False)
        # "a 12 V pump does NOT fit here" is no plan to run it from 12 V
        relied = " ".join(c for c in re.split(r"[.;\"]|, (?:but|and)\b", relied) if not re.search(r"\b(?:not|cannot|never|nor|neither)\b|n't\b", c, re.I))
        low = next((f"{v:g} V" for r in line.get("measure") or [] if isinstance(r, dict) and str(r.get("unit")).lower() == "v" and (v := _figure(r.get("assumed"))) and v < 60), None)
        low = low or ((m := _LOW_VOLTS.search(relied)) and m.group(0))
        if "does not run from 12 V" in str(thing.get("known")) and low:
            fails.append(f"{at}: the design runs it from {low}. {thing['known']}")
        gives = next((p for p in (device or {}).get("provides") or [] if p.get("key") == line.get("provides")), None)
        volts = ((gives or {}).get("params") or {}).get("v_nom") or ((gives or {}).get("params") or {}).get("v_out")
        bad, entries = _measure(line, at, part, thing, kinds.get((thing.get("donor"), line.get("provides")), ""),
                                (float(min(volts)), float(max(volts))) if volts else (-math.inf, math.inf) if gives else None)
        fails += bad
        figures += entries
    return fails, figures


def for_acceptance(job_dir: Path, bom: list[Any], catalogue: dict[str, Any]) -> tuple[list[Any], dict[str, Any], list[str], list[dict[str, Any]]]:
    """What the generated suite needs: the lines the donor rules still apply to, the donors a bought line may be asked
    about, and this module's own failures and figures. A job with no owned things is judged exactly as before."""
    path = Path(job_dir) / FILE
    if not path.is_file():
        stray = [f"owned part {line.get('part_number')}: this job lists nothing the client owns" for line in bom if is_owned(line)]
        return bom, catalogue, stray, []
    owned = json.loads(path.read_text(encoding="utf-8"))
    mine = {t.get("donor") for t in owned.get("things") or []}
    fails, figures = check(bom, owned, catalogue)
    asked = {**catalogue, "devices": [d for d in catalogue.get("devices") or [] if d.get("id") in mine]}
    return [line for line in bom if not is_owned(line)], asked, fails, figures


def brief(owned: dict[str, Any], catalogue: dict[str, Any]) -> str:
    from . import splice_facts, splice_lines

    devices = {d["id"]: d for d in catalogue.get("devices") or []}
    out = [splice_facts.section(owned), "## What the client already owns (use these first)", "",
           "This section replaces the general salvage rules above for these things.", ""]
    for t in owned["things"]:
        d = devices.get(t["donor"]) or ({"gives": t["gives"]} if t.get("gives") else {})
        out.append(f"- `{t['id']}`: {t['name']}" + (f" ({t['condition']})" if t["condition"] else "")
                   + (". Usually gives: " + "; ".join(f"`{k}` {v}" for k, v in (d.get("gives") or {}).items()) if d.get("gives") else
                      f". {t['known']}" if t.get("known") else ". HS does not know this device; say what you expect inside and have it measured.")
                   + ("" if d.get("gives") or not d else " Do not open it: " + "; ".join(d.get("hazards") or [])
                      + "".join(f". May be used, `provides`: `{k}`: {v}" for k, v in (d.get("lifts_out") or {}).items())))
        if d.get("gives") and t.get("known"):
            out.append(f"  - {t['known']}")
        out += [f"  - measured by the client: {k} = {v:g}. Design for this figure, and keep these words in `what`" for k, v in t["measured"].items()]
    mapped = {t["donor"]: splice_lines.brief(t["donor"]) for t in owned["things"] if t["donor"] and splice_lines.brief(t["donor"])}
    for donor, text in mapped.items():
        out += ["", "### Inside " + " and ".join(f"`{t['id']}`" for t in owned["things"] if t["donor"] == donor), "", text]
    known = {f["fact"]: f["source"] for t in owned["things"] for f in (devices.get(t["donor"]) or {}).get("know") or []}
    if known:
        out += ["", "What HS knows about reusing these, with where it comes from:", "", *(f"- {fact} ({source})" for fact, source in known.items())]
    return "\n".join(out + ["",
        "They own these and do the work themselves. Their time is not a cost: do not price labour, and do not reject a part because "
        "taking it apart takes hours. If one of these can do a job in the machine safely, use it, and design around what is not known "
        "about it. Buy a new part instead only for a reason of safety or function, stated in `why_not_salvaged`.", "",
        "A part from one of these is a BOM line with `\"origin\": \"salvaged\"`, `\"owned\": \"own-1\"`, `\"source\": \"donor:own-1\"`, "
        "`\"unit_price_ntd\": 0`, `provides` (a key above, if listed) and `measure`: every figure you rely on that nobody has measured, as "
        "`{\"what\": \"motor shaft diameter\", \"unit\": \"mm\", \"assumed\": 2.3, \"works_from\": 2.0, \"works_to\": 5.0, \"how\": \"calipers across the "
        "shaft, twice at right angles\"}`. No `salvage_interfaces` and no `hs_salvage_fit` for these. A motor or other moving part needs at "
        "least one dimension in mm and one electrical or motion figure; a supply needs its volts and amps.", "",
        "Make the ranges wide by design: slotted holes, a clamp instead of a bore, an adjustable current limit, a driver and supply "
        "rated above the assumption, firmware that finds its own end stops. The client measures first, and any figure outside its range "
        "means the design does not hold. A battery is used whole and closed, through its own contacts and its own protection: nobody opens it, cuts it or solders to its cells. Put these measurements first in `design/test_procedure.md`.", "", *([splice_lines.HOW, ""] if mapped else [])])
