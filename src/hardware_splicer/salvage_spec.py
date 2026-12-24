"""Deterministic validation of salvaged BOM lines against donor capability ranges and first-test IDs.

Every ``origin: "salvaged"`` line in a design's BOM must name a valid ``donor`` from ``data/junk_devices.json``,
specify which ``provides`` entry it draws from that donor, and declare ``requires`` ratings on power/motion/thermal
parts. Requirements are checked against the worst end of the donor's expected range (never optimistic upper bounds).

A line may narrow a donor range with ``select: {param: [lo, hi]}``: the builder accepts only a donor whose label or
pickup measurement falls inside it (a 220 V toaster, a heater reading 32-40 ohm cold). Checks then use the narrowed
worst case, and each selection becomes a required pickup check ``PICKUP-<part>-<param>`` in test_procedure.md, so
choosing a donor is an acceptance test the builder runs, never a free assumption.
"""
from __future__ import annotations

import re
from typing import Any

from .junk_catalogue import catalogue as load_catalogue

POWER_MOTION_THERMAL_KINDS = frozenset({
    "psu",
    "battery",
    "charger",
    "motor",
    "stepper",
    "servo",
    "pump",
    "motion",
    "fan",
    "blower",
    "thermal",
    "heater",
})

HIGHER_IS_WORSE_PARAMS = frozenset({
    "i_draw_a",
    "i_in_a",
    "i_stall_a",
    "p_in_w",
    "p_draw_w",
    "r_esr_ohm",
    "r_on_ohm",
    "r_th_ja",
    "r_th_k_per_w",
    "v_drop_v",
    "mass_g",
    "noise_db",
})

VOLTAGE_PARAMS = frozenset({"v_out", "v_nom", "v_in"})

# Ratings a power/motion/thermal line must state whenever its donor specifies them: the ones the design's
# electrical checks depend on. Declaring only a count or a trivially met value checks nothing.
CORE_RATINGS = frozenset({"v_out", "i_out_a", "v_nom", "i_draw_a", "i_phase_a", "i_stall_a", "r_winding_ohm",
                          "r_cold_ohm"})
# A resistive heater's cold resistance runs a little under its hot resistance; allow that much over rating.
HEATER_POWER_MARGIN = 1.10

# Words that name a separately listed donor part whose own checks a bundled line would skip: rated parts
# (supplies, steppers, batteries) and the frame (geometry). A salvaged line whose text names another such part of
# its donor bundles two parts into one line; list each on its own line. Keys sharing a pattern with the line's
# own key (the outputs of one ATX supply) are not flagged, and donor-condition phrases ("dead battery",
# "cracked screen") are ignored.
_PSU = r"\b(psu|power supply)\b"
_PART_WORDS = {
    "aluminum_frame": r"\b(extrusions?|2020|2040|frame|gantry)\b",
    "stepper_linear": r"\bsteppers?\b",
    "psu_24v": _PSU, "psu_12v": _PSU, "psu_atx_12v": _PSU, "psu_atx_5v": _PSU, "psu_atx_3v3": _PSU,
    "power_supply_mains": _PSU,
    "battery_pack": r"\b(battery|batteries|cells?)\b",
}
_CONDITION = re.compile(r"\b(dead|cracked|broken|swollen|missing|removed|failed|bad|no|without)[- ]+[a-z0-9]+")

_FT_ID_RE = re.compile(r"^\[([A-Za-z0-9][A-Za-z0-9_-]*)\]")
_TOL = 1e-9


_SELECT_HINT = (" ; if the builder can choose the donor at pickup (label rating or a meter reading), narrow it with "
                "select: {param: [lo, hi]} and add the PICKUP check to test_procedure.md")


def _resolve_catalogue(catalogue: dict[str, Any] | None) -> dict[str, dict[str, Any]]:
    cat = catalogue if catalogue is not None else load_catalogue()
    devices: dict[str, dict[str, Any]] = {}
    for dev in cat.get("devices") or []:
        if not isinstance(dev, dict) or not dev.get("id"):
            continue
        if "always" in (dev.get("skip_if") or []):
            continue
        devices[str(dev["id"])] = dev
    return devices


def _provides_map(device: dict[str, Any]) -> dict[str, dict[str, Any]]:
    out: dict[str, dict[str, Any]] = {}
    for item in device.get("provides") or []:
        if isinstance(item, dict) and item.get("key"):
            out[str(item["key"])] = item
    return out


def worst_end(param: str, bounds: list[Any] | tuple[Any, Any]) -> float:
    """Return the worst-case value from a donor ``[lo, hi]`` range."""
    lo, hi = float(bounds[0]), float(bounds[1])
    if param in HIGHER_IS_WORSE_PARAMS:
        return hi
    return lo


def _is_number(val: Any) -> bool:
    return isinstance(val, (int, float)) and not isinstance(val, bool)


def _part_id(line: dict[str, Any], idx: int) -> str:
    raw = str(line.get("part_number") or line.get("ref") or f"LINE{idx}")
    return re.sub(r"[^A-Za-z0-9_-]+", "-", raw).strip("-").upper() or f"LINE{idx}"


def _selection(line: dict[str, Any], params: dict[str, Any], where: str) -> tuple[dict[str, tuple[float, float]], list[str]]:
    """Validated ``select`` narrowing for one line: {param: (lo, hi)} intersected with the donor range, and failures."""
    sel = line.get("select")
    if sel is None:
        return {}, []
    if not isinstance(sel, dict):
        return {}, [f"{where}: 'select' must be an object of param -> [lo, hi]"]
    out: dict[str, tuple[float, float]] = {}
    fails: list[str] = []
    for pkey, rng in sel.items():
        if (not isinstance(rng, (list, tuple)) or len(rng) != 2 or not (_is_number(rng[0]) and _is_number(rng[1]))
                or float(rng[0]) > float(rng[1])):
            fails.append(f"{where}: select {pkey!r} must be a numeric [lo, hi] range, got {rng!r}")
            continue
        bounds = params.get(pkey)
        if not (isinstance(bounds, (list, tuple)) and len(bounds) == 2 and _is_number(bounds[0]) and _is_number(bounds[1])):
            fails.append(f"{where}: select {pkey!r} is not a rating this donor specifies (known params: {sorted(params)})")
            continue
        lo, hi = max(float(rng[0]), float(bounds[0])), min(float(rng[1]), float(bounds[1]))
        if lo > hi + _TOL:
            fails.append(f"{where}: select {pkey!r} {list(rng)} lies outside the donor range "
                         f"[{float(bounds[0]):g}, {float(bounds[1]):g}]; no such donor is expected")
            continue
        out[str(pkey)] = (lo, hi)
    return out, fails


def first_test_id(entry: str | dict[str, Any]) -> str:
    """Extract the stable test ID from a catalogue ``first_tests`` entry."""
    if isinstance(entry, dict):
        return str(entry.get("id") or entry.get("text") or "").strip()
    text = str(entry).strip()
    m = _FT_ID_RE.match(text)
    return m.group(1) if m else text


_CELL = re.compile(r"\b(?:18650|21700|26650|14500)s?\b|\b(?:battery|lithium|li-?ion|lipo|pouch|loose|bare|round|cylindrical|flat|harvested|reclaimed|recovered)[\w ,-]{0,20}\bcells?\b|\bcells?\b[^.;]{0,30}\b(?:battery|batteries|packs?|power bank)\b", re.I)
_CLOSED = re.compile(r"\b(?:whole|closed|unopened|complete)\b", re.I)
WHOLE_PACK = "battery cells are never opened, cut out or soldered: take the whole closed pack through its own contacts and its own protection, or buy a new one"


def moved(donor: Any, key: Any) -> str:
    """What to use instead of an entry the catalogue had until 24 Dec 2026, for a design made with it."""
    if key == "battery_cells":
        return {"phone-android-cracked": "the battery stays in the phone: take 5 V from the phone's own socket (`provides`: charger_5v), or another donor's whole pack",
                "laptop": "use the whole pack: `donor`: laptop-battery-pack (or `provides`: battery_pack where the laptop is owned)"}.get(str(donor), "use the whole pack: `provides`: battery_pack, with its volts in `requires`")
    if key == "stepper_linear" and donor == "inkjet-printer":
        return "a printer's carriage has a DC motor and an encoder strip, no stepper: `provides`: dc_motor_axis, with an H-bridge and a program that counts the encoder"
    return ""


def loose_cells(line: dict[str, Any]) -> str:
    """What is wrong with a reused line that takes cells out of a battery, or nothing. HS once told people to do that (until 24 Dec 2026)."""
    said = " ".join(str(line.get(k) or "") for k in ("part", "item", "description", "part_number"))
    if line.get("provides") == "battery_cells" or _CELL.search(said) and not _CLOSED.search(said):
        instead = moved(line.get("donor") or str(line.get("source") or "").removeprefix("donor:"), "battery_cells")
        return f"{line.get('part_number') or line.get('item') or 'a salvaged line'}: {WHOLE_PACK}. Instead: {instead}"
    return ""


def check_salvaged_bom(
    bom: list[dict[str, Any]],
    catalogue: dict[str, Any] | None = None,
) -> list[str]:
    """Validate every ``origin: salvaged`` BOM line against donor ``provides`` ranges and ``requires`` rules."""
    devices = _resolve_catalogue(catalogue)
    failures: list[str] = []

    for idx, line in enumerate(bom or [], 1):
        if not isinstance(line, dict):
            failures.append(f"bom line {idx}: entry must be a JSON object")
            continue
        if str(line.get("origin") or "").lower() != "salvaged":
            continue
        if cells := loose_cells(line):
            failures.append(f"bom line {idx}: {cells}")
            continue

        donor = line.get("donor")
        if not isinstance(donor, str) or donor not in devices:
            failures.append(
                f"bom line {idx}: unknown or disallowed salvage donor {donor!r} (must be in data/junk_devices.json)"
            )
            continue

        dev = devices[donor]
        pmap = _provides_map(dev)
        provides_key = line.get("provides")
        if not isinstance(provides_key, str) or provides_key not in pmap:
            failures.append(
                f"bom line {idx} ({donor}): missing or unknown 'provides' key {provides_key!r} "
                f"(valid keys: {sorted(pmap)})" + (f". Instead: {instead}" if (instead := moved(donor, provides_key)) else "")
            )
            continue

        spec = pmap[provides_key]
        text = _CONDITION.sub(" ", " ".join(str(line.get(k) or "") for k in ("part", "item", "description")).lower())
        own = _PART_WORDS.get(provides_key)
        bundled = sorted(k for k in pmap if k != provides_key and _PART_WORDS.get(k) and _PART_WORDS[k] != own
                         and re.search(_PART_WORDS[k], text))
        if bundled:
            failures.append(f"bom line {idx} ({donor}/{provides_key}): text also names the donor's {bundled}; "
                            "list each salvaged part on its own line with its own provides and requires")
        kind = str(spec.get("kind") or "").lower()
        params = dict(spec.get("params") or {})
        requires = line.get("requires")
        selected, sel_fails = _selection(line, params, f"bom line {idx} ({donor}/{provides_key})")
        failures.extend(sel_fails)
        params.update({k: [lo, hi] for k, (lo, hi) in selected.items()})

        if kind in POWER_MOTION_THERMAL_KINDS and (not isinstance(requires, dict) or not requires):
            failures.append(
                f"bom line {idx} ({donor}/{provides_key}): missing 'requires' ratings on {kind} salvaged part"
            )
            continue

        if requires is None:
            continue
        if not isinstance(requires, dict):
            failures.append(f"bom line {idx} ({donor}/{provides_key}): 'requires' must be an object")
            continue
        requires = dict(requires)
        where = f"bom line {idx} ({donor}/{provides_key})"
        if kind in POWER_MOTION_THERMAL_KINDS:
            missing = sorted((CORE_RATINGS & set(params)) - set(requires))
            if missing:
                failures.append(f"{where}: must state the donor ratings the design relies on: {missing}")
        v_supply = requires.pop("v_supply", None)
        if kind == "heater":
            r_rng, p_rng = params.get("r_cold_ohm"), params.get("p_out_w")
            if not _is_number(v_supply) or float(v_supply) <= 0:
                failures.append(f"{where}: heater must state requires.v_supply, the voltage it is run from")
            elif (isinstance(r_rng, (list, tuple)) and isinstance(p_rng, (list, tuple))
                  and _is_number(r_rng[0]) and _is_number(p_rng[1]) and float(r_rng[0]) > 0):
                p_worst = float(v_supply) ** 2 / float(r_rng[0])
                if p_worst > HEATER_POWER_MARGIN * float(p_rng[1]):
                    failures.append(
                        f"{where}: at {float(v_supply):g} V the lowest-resistance donor ({float(r_rng[0]):g} ohm) "
                        f"dissipates {p_worst:.0f} W, over its {float(p_rng[1]):g} W rating (a lower-voltage unit "
                        "would burn out); select the resistance a unit rated for this supply has" + _SELECT_HINT)

        for pkey, req_raw in requires.items():
            if not _is_number(req_raw):
                failures.append(
                    f"bom line {idx} ({donor}/{provides_key}): requirement {pkey!r} must be numeric, got {req_raw!r}"
                )
                continue
            if pkey not in params:
                failures.append(
                    f"bom line {idx} ({donor}/{provides_key}): donor does not specify rating {pkey!r} "
                    f"(known params: {sorted(params)})"
                )
                continue
            bounds = params[pkey]
            if (
                not isinstance(bounds, (list, tuple))
                or len(bounds) != 2
                or not (_is_number(bounds[0]) and _is_number(bounds[1]))
                or float(bounds[0]) > float(bounds[1])
            ):
                failures.append(
                    f"bom line {idx} ({donor}/{provides_key}): malformed donor range for {pkey!r}: {bounds!r}"
                )
                continue

            lo, hi = float(bounds[0]), float(bounds[1])
            req = float(req_raw)
            worst = worst_end(pkey, bounds)

            if pkey in HIGHER_IS_WORSE_PARAMS:
                if worst > req + _TOL:
                    failures.append(
                        f"bom line {idx} ({donor}/{provides_key}): {pkey} worst-case {worst:g} "
                        f"exceeds design limit {req:g} (donor range [{lo:g}, {hi:g}])" + _SELECT_HINT
                    )
            elif pkey in VOLTAGE_PARAMS:
                if req < lo - _TOL or req > worst + _TOL:
                    failures.append(
                        f"bom line {idx} ({donor}/{provides_key}): {pkey} requires {req:g} V, "
                        f"incompatible with donor worst-case {worst:g} V (range [{lo:g}, {hi:g}])" + _SELECT_HINT
                    )
            else:
                if req > worst + _TOL:
                    failures.append(
                        f"bom line {idx} ({donor}/{provides_key}): {pkey} requires {req:g}, "
                        f"exceeds donor worst-case {worst:g} (range [{lo:g}, {hi:g}])" + _SELECT_HINT
                    )

    return failures


def worst_case_params(
    bom: list[dict[str, Any]],
    catalogue: dict[str, Any] | None = None,
) -> dict[int, dict[str, Any]]:
    """Return worst-case donor parameters keyed by 0-based BOM line index for salvaged lines."""
    devices = _resolve_catalogue(catalogue)
    out: dict[int, dict[str, Any]] = {}

    for idx, line in enumerate(bom or []):
        if not isinstance(line, dict) or str(line.get("origin") or "").lower() != "salvaged":
            continue
        donor = line.get("donor")
        if not isinstance(donor, str) or donor not in devices:
            continue
        pmap = _provides_map(devices[donor])
        provides_key = line.get("provides")
        if not isinstance(provides_key, str) or provides_key not in pmap:
            continue
        spec = pmap[provides_key]
        raw_params = dict(spec.get("params") or {})
        selected, _ = _selection(line, raw_params, "")
        raw_params.update({k: [lo, hi] for k, (lo, hi) in selected.items()})
        worst = {
            pkey: worst_end(pkey, bounds)
            for pkey, bounds in raw_params.items()
            if isinstance(bounds, (list, tuple))
            and len(bounds) == 2
            and _is_number(bounds[0])
            and _is_number(bounds[1])
        }
        try:
            qty = float(line.get("qty") or 1)
        except (TypeError, ValueError):
            qty = 1.0
        out[idx] = {
            "donor": donor,
            "provides": provides_key,
            "kind": str(spec.get("kind") or "").lower(),
            "qty": qty,
            "params": worst,
            "basis": str(spec.get("basis") or ""),
            "selected": {k: [lo, hi] for k, (lo, hi) in selected.items()},
        }

    return out


def first_tests(
    bom: list[dict[str, Any]],
    catalogue: dict[str, Any] | None = None,
) -> list[str]:
    """Return the deduplicated list of stable ``first_tests`` IDs required by salvaged donors in ``bom``: those of the parts it takes.

    A donor's ``first_tests_of`` says which of its parts a test is about ({test ID: [provides keys]}); a test it does not name is for every
    part. A part that is left with no test of its own, or a line that does not say which part it takes, needs all of them."""
    devices = _resolve_catalogue(catalogue)
    seen: set[str] = set()
    ids: list[str] = []

    for line in bom or []:
        if not isinstance(line, dict) or str(line.get("origin") or "").lower() != "salvaged":
            continue
        donor = line.get("donor")
        if not isinstance(donor, str) or donor not in devices:
            continue
        about, takes = devices[donor].get("first_tests_of") or {}, line.get("provides")
        every = [first_test_id(entry) for entry in devices[donor].get("first_tests") or []]
        mine = [t for t in every if t not in about or takes in about[t]] if isinstance(takes, str) and takes in _provides_map(devices[donor]) else []
        for tid in mine or every:
            if tid and tid not in seen:
                seen.add(tid)
                ids.append(tid)

    return ids


# Salvage is not free: each donor device must be stripped and each part taken from it first-tested.
TEARDOWN_H_PER_DONOR = 2.0
FIRST_TEST_H_PER_LINE = 0.5
LABOUR_RATE_NTD = 600


def salvage_labour(bom: list[dict[str, Any]]) -> dict[str, Any]:
    """Hours salvage itself adds: TEARDOWN_H_PER_DONOR per donor device (``donor`` or ``source: "donor:<id>"``,
    plus ``donor_unit``) and FIRST_TEST_H_PER_LINE per salvaged line. A salvaged line naming no donor counts as its
    own device. Returns {"donor_units", "salvaged_lines", "hours", "ntd"} (``ntd`` at LABOUR_RATE_NTD)."""
    units: set[tuple[str, str]] = set()
    lines = 0
    for line in bom or []:
        if not isinstance(line, dict) or str(line.get("origin") or "").lower() != "salvaged":
            continue
        lines += 1
        source = str(line.get("source") or "")
        donor = line.get("donor") or (source.removeprefix("donor:") if source.startswith("donor:") else "")
        units.add((str(donor or f"(line {lines})"), str(line.get("donor_unit") or 1)))
    hours = TEARDOWN_H_PER_DONOR * len(units) + FIRST_TEST_H_PER_LINE * lines
    return {"donor_units": len(units), "salvaged_lines": lines, "hours": hours, "ntd": hours * LABOUR_RATE_NTD}


def salvage_share(bom: list[dict[str, Any]], catalogue: dict[str, Any] | None = None) -> dict[str, Any]:
    """Salvage share counted by donor device, not BOM line.

    Each physical donor (``donor`` id plus optional ``donor_unit``, default 1) counts once however many of its
    parts the design lists, so splitting one phone into camera, display and speaker lines cannot inflate the share.
    New-part lines count one each.
    """
    devices = _resolve_catalogue(catalogue)
    units: set[tuple[str, str]] = set()
    new = 0
    for line in bom or []:
        if not isinstance(line, dict):
            continue
        if str(line.get("origin") or "").lower() == "salvaged" and line.get("donor") in devices:
            units.add((str(line["donor"]), str(line.get("donor_unit") or 1)))
        else:
            # a line naming several bought parts ("A + B + C") counts as each of them
            new += max(1, len([x for x in re.split(r"\s*\+\s*", str(line.get("part_number") or "")) if x]))
    total = len(units) + new
    return {"donor_units": len(units), "new_lines": new, "share": (len(units) / total) if total else 0.0,
            "units": sorted(f"{d}#{u}" for d, u in units)}


# What a bought line is, from its text, in the donor catalogue's part kinds. Matching only asks the designer for a
# reason; it never decides that a donor fits.
BOUGHT_KIND_PATTERNS = {
    "psu": (r"\bpsus?\b|\bsuppl(?:y|ies)\b|\bsmps\b|\bLRS-?\d|\bac-dc\b"
            r"|\b(?:power|wall|ac|dc|laptop)[ -]adapters?\b|\b\d+(?:\.\d+)? ?V\b.*\badapters?\b"),
    "charger": r"\bchargers?\b|\bcharg(?:e|ing) (?:board|module|controller)s?\b|\btp4056\b",
    "fan": r"\bfans?\b|\bblowers?\b",
    "motion": (r"\bstepper|\bnema ?1[47]\b|\blinear rails?\b|\bmgn ?\d+|\bguide rods?\b|\bsmooth rods?\b"
               r"|\blinear bearings?\b|\blm\d+uu\b"),
    "motor": r"\b(?:gear)?motors?\b|\bspindles?\b|\bbldc\b",
    "pump": r"\bpumps?\b",
    "sensor": r"\bcameras?\b|\bwebcams?\b|\blidar\b|\bcliff sensors?\b",
    "compute": r"\braspberry pi\b|\bmini[- ]?pcs?\b|\bsingle[- ]board computers?\b|\brouters?\b|\blinux host\b",
    "display": (r"\bdisplays?\b|\blcds?\b|(?<!current )(?<!voltage )(?<!power )\bmonitors?\b|\btouch ?screens?\b"
                r"|\boled\b|\btft\b"),
    "input": r"\bkeyboards?\b|\bkeypads?\b",
    "battery": r"\bbatter(?:y|ies)\b|\b18650s?\b|\bli-?ion\b|\blipo\b",
    "structure": (r"\bextrusions?\b|(?<!smd )\b20[24]0\b(?! ?(?:rgb|leds?|mm ptfe))|\b4040\b|\b(?:20|40) ?x ?(?:20|40)\b"
                  r"|\b[vt]-slot\b|\balumin(?:ium|um) profiles?\b"),
    # A joint, bearing or motor housing is a machined part of a mechanism, not a box a dead device could supply.
    "enclosure": (r"\benclosures?\b|\bcabinets?\b|\bchassis\b|(?<!joint[ -])(?<!joints[ -])(?<!bearing[ -])"
                  r"(?<!motor[ -])(?<!reducer[ -])(?<!gear[ -])(?<!gearbox[ -])(?<!wrist[ -])(?<!elbow[ -])"
                  r"(?<!shoulder[ -])(?<!spindle[ -])(?<!pump[ -])\bhousings?\b"),
    "heater": r"\bheaters?\b|\bhot ?plates?\b|\breflow ovens?\b|\btoasters?\b",
    "servo": r"\bservos?\b",
    "audio": r"\bspeakers?\b|\bbuzzers?\b|\bmicrophones?\b",
    # Appliance and vehicle donors (18 Dec 2026). Narrow on purpose: check and ball valves, power and limit switches,
    # current fuses, stepper drivers and MOSFET "controllers" are not parts any donor gives.
    "valve": r"\b(?:solenoid|water|inlet)[ -]valves?\b",
    "level_switch": r"\b(?:float|liquid[ -]?level|water[ -]?level|level)[ -]switch(?:es)?\b|\bfloat[ -]sensors?\b",
    # A bimetal disc or a thermal fuse, not a thermostat module that switches a relay (W1209, smart, Wi-Fi, digital).
    "thermal_cutoff": (r"\b(?:thermal|bimetal(?:lic)?)[ -]switch(?:es)?\b"
                       r"|\b(?:bimetal(?:lic)?|snap[- ]action|disc|ksd ?\d+\w*)[ -](?:disc[ -])?thermostats?\b"
                       r"|\bthermal[ -](?:cutoffs?|cut-offs?|cutouts?|fuses?)\b"),
    "driver": (r"\b(?:bldc|brushless(?:[ -]dc)?)(?:[ -](?:hub|motor))?[ -]controllers?\b"
               r"|\b(?:hub[ -]?motor|e-?bike|scooter)[ -]controllers?\b|\bv?escs?\b"),
}
# These kinds are named by a word that otherwise marks a part as not a donor's ("float switch", "thermal fuse",
# "BLDC controller"): their match may end exactly where that word does.
_KINDS_ENDING_ON_AN_EXCLUDED_WORD = {"level_switch", "thermal_cutoff", "driver"}
WHY_NOT_MIN_CHARS = 20


# Parts that switch, protect, drive, hold or connect a load: naming the load ("heater relay", "fan guard", "stepper
# driver", "NEMA17 bracket") does not make them that kind of part. The part is what its name ends on, so such a
# word only excludes a segment when it comes after every donor-kind word in it ("4-wire stepper motor" is a motor).
_NOT_A_DONOR_PART = re.compile(
    r"\b(relays?|contactors?|fuses?|breakers?|ptc|drivers?|shields?|controllers?|switch(?:es)?|buttons?|terminals?|"
    r"connectors?|cables?|wires?|harness(?:es)?|holders?|sockets?|brackets?|mounts?|screws?|bolts?|nuts?|washers?|"
    r"dowels?|filament|guards?|grilles?|filters?|caps?|lens(?:es)?|straps?|carriers?|amps?|amplifiers?|shunts?|"
    r"encoders?|couplers?|pulleys?|"
    # Discrete parts named for the load they serve: "motor current sense resistor", "fan flyback diode" (18 Dec 2026).
    # A divider reads a load's voltage: "battery sense divider 47k/12k" is two resistors (18 Dec 2026).
    r"resistors?|diodes?|capacitors?|inductors?|chokes?|mosfets?|transistors?|snubbers?|varistors?|optocouplers?|"
    r"dividers?)\b",
    re.I)


def _line_heads(line: dict[str, Any]) -> list[str]:
    """What the part is: its name up to the first clause break (not the loads or uses described after it), split
    where one line names several parts (" + "), plus the part number."""
    text = next((str(line.get(k)) for k in ("part", "item", "description")
                 if isinstance(line.get(k), str) and line.get(k).strip()), "")
    text = re.sub(r"^\s*\([^)]*\)\s*", "", text)  # "(New) 120 mm fan"
    # "Power: Mean Well PSU" is a label, but "Schottky diode: 4 motor flyback" names the part before the colon.
    label = re.match(r"^\s*[A-Za-z][A-Za-z ]{0,24}:\s+", text)
    if label and not _NOT_A_DONOR_PART.search(label.group(0)):
        text = text[label.end():]
    text = re.sub(r"\bAC[ -]?to[ -]?DC\b", "AC-DC", text, flags=re.I)
    # Where a part sits is not what it is: "diode across the pump", "fuse at the battery" (18 Dec 2026). Short
    # place words need a determiner after them, so "4 in fan", "12 V at 5 A power supply" and "Plug in PSU" keep
    # their part.
    head = re.split(r"[(:;,]| - | for | on the | feeding | to | with | including | across | near | between | beside "
                    r"| (?:in|at|on|from|into|inside) (?:the|a|an|each|both|its|their|this|that) ", text, maxsplit=1)[0]
    heads = [" ".join(seg.split()[:20]) for seg in re.split(r"\s[+&/]\s|\s+and\s+", head) if seg.strip()]
    number = str(line.get("part_number") or "")
    if number.strip():
        heads.append(number.replace("_", "-"))
    return heads


def _segment_kinds(seg: str) -> set[str]:
    last_excluded = max((m.end() for m in _NOT_A_DONOR_PART.finditer(seg)), default=-1)
    kinds = set()
    for kind, pat in BOUGHT_KIND_PATTERNS.items():
        ends = [m.end() for m in re.finditer(pat, seg, re.I)]
        if ends and (max(ends) > last_excluded
                     or (kind in _KINDS_ENDING_ON_AN_EXCLUDED_WORD and max(ends) == last_excluded)):
            kinds.add(kind)
    return kinds


def bought_line_kinds(line: dict[str, Any]) -> set[str]:
    kinds: set[str] = set()
    for seg in _line_heads(line):
        kinds |= _segment_kinds(seg)
    return kinds


def check_bought_lines(bom: list[dict[str, Any]], catalogue: dict[str, Any] | None = None) -> list[str]:
    """Salvage first, line by line: a bought part of a kind some catalogued donor provides must say why no donor
    was used (``why_not_salvaged``). This replaces a share threshold, which rewards adding donors a design does not
    need; whether each salvaged part is needed, and whether each reason holds, is left to the independent review.
    """
    devices = _resolve_catalogue(catalogue)
    donors_by_kind: dict[str, list[str]] = {}
    for dev_id, dev in devices.items():
        for prov in dev.get("provides") or []:
            kind = str(prov.get("kind") or "").strip().lower()
            if kind and dev_id not in donors_by_kind.setdefault(kind, []):
                donors_by_kind[kind].append(dev_id)
    failures = []
    for idx, line in enumerate(bom or [], 1):
        if not isinstance(line, dict) or str(line.get("origin") or "").lower() == "salvaged":
            continue
        kinds = sorted(k for k in bought_line_kinds(line) if k in donors_by_kind)
        reason = line.get("why_not_salvaged")
        if kinds and (not isinstance(reason, str) or len(reason.strip()) < WHY_NOT_MIN_CHARS):
            offer = {k: donors_by_kind[k][:4] for k in kinds}
            failures.append(f"salvage-first: bom line {idx} ({_part_id(line, idx)}) is bought, but catalogued donors "
                            f"provide {', '.join(kinds)} parts {offer}: salvage one, or state why not in "
                            f"why_not_salvaged")
    return failures


def pickup_checks(bom: list[dict[str, Any]]) -> list[str]:
    """IDs of the pickup checks implied by ``select`` narrowings: ``PICKUP-<part>-<param>``."""
    ids: list[str] = []
    for idx, line in enumerate(bom or [], 1):
        if (isinstance(line, dict) and str(line.get("origin") or "").lower() == "salvaged"
                and isinstance(line.get("select"), dict)):
            ids += [f"PICKUP-{_part_id(line, idx)}-{re.sub(r'[^A-Za-z0-9_]+', '_', str(k)).upper()}"
                    for k in line["select"]]
    return ids


def check_first_tests(
    bom: list[dict[str, Any]],
    catalogue: dict[str, Any] | None,
    test_procedure_text: str,
) -> list[str]:
    """Return failures for each donor ``first_tests`` ID missing from ``test_procedure.md``."""
    required = first_tests(bom, catalogue) + pickup_checks(bom)
    failures: list[str] = []
    for tid in required:
        pat = re.compile(rf"(?<![A-Za-z0-9_-]){re.escape(tid)}(?![A-Za-z0-9_-])")
        if not pat.search(test_procedure_text or ""):
            what = "pickup check (donor selection)" if tid.startswith("PICKUP-") else "donor first test"
            failures.append(f"test_procedure.md missing required {what} {tid!r}")
    return failures
