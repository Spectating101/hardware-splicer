"""How well each number about a part is known, and what to measure to know it better.

A catalog part and a part pulled from a dead device are described the same way: a map of parameters, each a record

    {"value": 71.5, "unit": "mm", "basis": "measured", "instrument": "caliper", "tolerance": 0.2,
     "conditions": {}, "sample_count": 1}

``basis`` is one of:

* ``datasheet``: taken from a maker's document or the part's own label; ``source`` must say which.
* ``measured``: read off the part with a hand instrument; ``instrument`` and ``tolerance`` are required.
* ``given``: supplied by the caller with no citation (the word the sizing tools already use).
* ``assumed``: a guess, a nominal figure, or a number inherited from a similar part.
* ``unknown``: no value.

Three things are done with these records:

* ``required_measurements`` lists the parameters a check depends on that are missing, unknown or assumed, with the
  plain instruction for taking each reading, what instrument it needs and any safety warning.
* ``measurements_for_substitution`` builds the same list from the ``unknown`` findings of a part-substitution report.
* ``apply_readings`` checks typed readings (unit, shape, plausible range, stated conditions) and returns a new part
  with those parameters recorded.

What this does not do: it never changes the result of any check. A check that was unknown stays unknown until it is
run again on the new numbers. A reading is what the operator typed, not attested bench evidence, and it grants no
physical authority. A value that only a datasheet can give (a current rating, a protocol, a safe voltage range) cannot
be recorded as measured. Plausible ranges catch typing errors and are not ratings.
"""
from __future__ import annotations

import copy
import hashlib
import json
import math
from functools import lru_cache
from pathlib import Path
from typing import Any, Iterable, Mapping

SCHEMA = "hardware_splicer.part_parameters.v1"
BASES = ("datasheet", "measured", "given", "assumed", "unknown")
NEEDS_CLEARING = ("assumed", "unknown")
INSTRUMENTS = ("caliper", "ruler", "scale", "multimeter")
# A finer instrument may stand in for a coarser one, never the reverse.
ACCEPTED_INSTRUMENTS = {"ruler": ("ruler", "caliper"), "caliper": ("caliper",), "scale": ("scale",),
                        "multimeter": ("multimeter",)}
SHAPE_LENGTH = {"scalar": None, "range": 2, "xyz": 3}
# A current reading taken with the load idle says nothing about the demand a supply must meet.
LOAD_STATES_FOR_DEMAND = ("worst_case_load", "peak_load", "stall")
BOUNDARY = ("Readings and declarations as typed by the operator, checked only for unit, shape and plausible range. "
            "They are not attested bench evidence and change no check result: run each check again on the new numbers.")
_DATA = Path(__file__).resolve().parent / "data" / "part_measurements.json"


@lru_cache(maxsize=1)
def table() -> dict[str, dict[str, Any]]:
    """The measurable and look-up parameters HS knows how to ask for, by key."""
    return {row["key"]: row for row in json.loads(_DATA.read_text(encoding="utf-8"))["parameters"]}


def _number(value: Any, name: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        raise ValueError(f"{name} must be a finite number")
    return float(value)


def _shaped(value: Any, shape: str, name: str) -> Any:
    """The value in the shape the parameter has: a number, a [low, high] range, [x, y, z], or a list of [x, y]."""
    if shape == "scalar":
        return _number(value, name)
    if shape == "points":
        if not isinstance(value, (list, tuple)) or not value:
            raise ValueError(f"{name} must be a list of [x, y] points")
        points = []
        for i, point in enumerate(value):
            if not isinstance(point, (list, tuple)) or len(point) != 2:
                raise ValueError(f"{name}[{i}] must be [x, y]")
            points.append([_number(v, f"{name}[{i}]") for v in point])
        return points
    length = SHAPE_LENGTH[shape]
    if not isinstance(value, (list, tuple)) or len(value) != length:
        raise ValueError(f"{name} must be a list of {length} numbers ({shape})")
    numbers = [_number(v, name) for v in value]
    if shape == "range" and numbers[0] > numbers[1]:
        raise ValueError(f"{name} must be [low, high] with low <= high")
    return numbers


def _flat(value: Any) -> list[float]:
    if isinstance(value, list):
        return [x for item in value for x in _flat(item)]
    return [value]


def check_record(key: str, record: Mapping[str, Any]) -> dict[str, Any]:
    """Validate one parameter record against the rules above and return it normalised. Raises ValueError."""
    if not isinstance(record, Mapping):
        raise ValueError(f"{key}: a parameter record must be an object")
    basis = record.get("basis")
    if basis not in BASES:
        raise ValueError(f"{key}: basis must be one of {', '.join(BASES)}, not {basis!r}")
    spec = table().get(key)
    if basis == "unknown":
        if record.get("value") is not None:
            raise ValueError(f"{key}: an unknown parameter carries no value")
        return {"value": None, "unit": record.get("unit") or (spec or {}).get("unit"), "basis": "unknown"}
    if record.get("value") is None:
        raise ValueError(f"{key}: a value is required unless basis is unknown")
    unit = record.get("unit")
    if not isinstance(unit, str) or not unit:
        raise ValueError(f"{key}: unit is required")
    out: dict[str, Any] = {"value": record["value"], "unit": unit, "basis": basis}
    if spec is not None:
        if unit != spec["unit"]:
            raise ValueError(f"{key}: unit must be {spec['unit']!r}, not {unit!r} (no conversion is done)")
        # A look-up entry may hold a name (a connector family, a protocol); anything numeric takes the entry's shape.
        if spec["unit"] != "enum_id" and (spec["measurable"] or not isinstance(record["value"], str)):
            out["value"] = _shaped(record["value"], spec["shape"], key)
    source = record.get("source")
    if basis == "datasheet" and not (isinstance(source, str) and source.strip()):
        raise ValueError(f"{key}: a datasheet value must name its source (document, label or URL)")
    if source:
        out["source"] = str(source)
    if basis != "measured":
        extra = sorted(set(record) & {"instrument", "tolerance", "conditions", "sample_count"})
        if extra:
            raise ValueError(f"{key}: {', '.join(extra)} belong to a measured value only")
        return out
    if spec is None:
        raise ValueError(f"{key}: no measurement is defined for this parameter, so it cannot be recorded as measured")
    if not spec["measurable"]:
        raise ValueError(f"{key}: a hand instrument cannot give this; record it from a label or datasheet "
                         f"(basis datasheet, with its source) or as given. {spec['note'] or ''}".strip())
    instrument = record.get("instrument")
    if instrument not in ACCEPTED_INSTRUMENTS[spec["instrument"]]:
        raise ValueError(f"{key}: instrument must be {' or '.join(ACCEPTED_INSTRUMENTS[spec['instrument']])}, "
                         f"not {instrument!r}")
    tolerance = _number(record.get("tolerance"), f"{key}: tolerance")
    if tolerance < 0:
        raise ValueError(f"{key}: tolerance must not be negative")
    for number in _flat(out["value"]):
        if not spec["plausible_min"] <= number <= spec["plausible_max"]:
            raise ValueError(f"{key}: {number:g} {unit} is outside the plausible {spec['plausible_min']:g} to "
                             f"{spec['plausible_max']:g} {unit}; check the reading and the unit (nothing is clamped)")
    conditions = record.get("conditions") or {}
    if not isinstance(conditions, Mapping):
        raise ValueError(f"{key}: conditions must be an object")
    missing = [name for name in spec["conditions_required"] if conditions.get(name) in (None, "")]
    if missing:
        raise ValueError(f"{key}: the reading must state {', '.join(missing)} under conditions")
    if key == "port_load_current_a" and conditions.get("load_state") not in LOAD_STATES_FOR_DEMAND:
        raise ValueError(f"{key}: load_state must be one of {', '.join(LOAD_STATES_FOR_DEMAND)}; a current read with "
                         "the load idle is not the demand a supply has to meet")
    samples = record.get("sample_count", 1)
    if isinstance(samples, bool) or not isinstance(samples, int) or samples < 1:
        raise ValueError(f"{key}: sample_count must be a whole number of at least 1")
    out.update({"instrument": instrument, "tolerance": tolerance, "conditions": dict(conditions), "sample_count": samples})
    return out


def _request(key: str, part_id: str, why: str, **extra: Any) -> dict[str, Any]:
    spec = table().get(key)
    if spec is None:
        return {"part_id": part_id, "key": key, "why": why, "measurable": False, "instrument": None,
                "ask": "HS has no instruction for this parameter; find it in the part's documentation.", **extra}
    row = {"part_id": part_id, "key": key, "why": why, "measurable": spec["measurable"], "applies_to": spec["applies_to"],
           "ask": spec["ask"], "instrument": spec["instrument"], "unit": spec["unit"], "shape": spec["shape"],
           "rule_out_first": spec["rule_out_first"], "safety": spec["safety"], "note": spec["note"], **extra}
    if spec["measurable"]:
        row["conditions_required"] = list(spec["conditions_required"])
        row["typical_tolerance"] = spec["typical_tolerance"]
    return row


def _grouped(rows: list[dict[str, Any]]) -> dict[str, Any]:
    """Readings that could rule a part out come first; then one instrument at a time, so the meter is set up once."""
    seen: dict[tuple, dict[str, Any]] = {}
    for row in rows:
        mark = (row["part_id"], row["key"], row.get("port_id"))
        if mark in seen:
            for name in ("check_ids", "finding_codes"):
                if name in row:
                    merged = seen[mark].setdefault(name, [])
                    merged.extend(x for x in row[name] if x not in merged)
            continue
        seen[mark] = row
    unique = list(seen.values())
    order = {name: i for i, name in enumerate(INSTRUMENTS)}
    to_measure = sorted((r for r in unique if r["measurable"]),
                        key=lambda r: (not r["rule_out_first"], order.get(r["instrument"], 9), r["part_id"], r["key"]))
    to_look_up = sorted((r for r in unique if not r["measurable"]), key=lambda r: (r["part_id"], r["key"]))
    return {"schema": SCHEMA, "to_measure": to_measure, "to_look_up": to_look_up,
            "instruments": [name for name in INSTRUMENTS if any(r["instrument"] == name for r in to_measure)],
            "safety": sorted({r["safety"] for r in unique if r.get("safety")}), "claim_boundary": BOUNDARY}


def required_measurements(parts: Iterable[Mapping[str, Any]], needs: Iterable[str] | Mapping[str, Iterable[str]]) -> dict[str, Any]:
    """The parameters in ``needs`` (a list for every part, or ``{part_id: [keys]}``) that are missing, unknown or
    assumed on each part: what to measure, and what can only be looked up."""
    rows = []
    for part in parts:
        part_id = str(part.get("part_id") or "")
        if not part_id:
            raise ValueError("every part needs a part_id")
        keys = needs.get(part_id, []) if isinstance(needs, Mapping) else needs
        parameters = part.get("parameters") or {}
        for key in keys:
            record = parameters.get(key)
            basis = record.get("basis") if isinstance(record, Mapping) else None
            if record is None:
                rows.append(_request(key, part_id, "missing"))
            elif basis in NEEDS_CLEARING:
                rows.append(_request(key, part_id, basis))
    return _grouped(rows)


def measurements_for_substitution(report: Mapping[str, Any]) -> dict[str, Any]:
    """What to measure or look up to resolve each ``unknown`` finding of a part-substitution report. Findings are
    matched by their ``code``; one with no entry in the table is listed under ``uncovered_codes``."""
    by_code: dict[str, list[str]] = {}
    for key, spec in table().items():
        for code in spec["finding_codes"]:
            by_code.setdefault(code, []).append(key)
    rows, uncovered = [], []
    for check in report.get("checks") or []:
        if check.get("status") != "unknown":
            continue
        keys = by_code.get(check.get("code"))
        if not keys:
            uncovered.append(check.get("code"))
            continue
        for part_id in check.get("part_ids") or ["(assembly)"]:
            for key in keys:
                rows.append(_request(key, str(part_id), "unknown finding", check_ids=[check.get("check_id")],
                                     finding_codes=[check.get("code")],
                                     **({"port_id": check["port_id"]} if check.get("port_id") else {})))
    out = _grouped(rows)
    out["uncovered_codes"] = sorted({c for c in uncovered if c})
    out["note"] = ("Several parameters may be listed for one finding; which of them applies depends on the part "
                   "(a fan, a motor, a supply). Recording them does not change the finding: evaluate again.")
    return out


def apply_readings(part: Mapping[str, Any], readings: Iterable[Mapping[str, Any]], *, allow_override: bool = False) -> dict[str, Any]:
    """Record readings (basis measured) or declarations (basis datasheet, given or assumed) on a copy of ``part``.

    Each reading is ``{"key", "value", "unit", ...}`` with the fields its basis needs, and ``port_id`` when the
    parameter belongs to a port. The whole batch is checked before anything is recorded; one bad reading rejects all.
    A datasheet or measured value already on the part is not overwritten unless ``allow_override`` is set, and then
    the earlier record is kept under ``superseded``.
    """
    part_id = str(part.get("part_id") or "")
    if not part_id:
        raise ValueError("the part needs a part_id")
    readings = list(readings)
    if not readings:
        raise ValueError("no readings given")
    new = copy.deepcopy(dict(part))
    parameters = new.setdefault("parameters", {})
    staged, problems, seen = [], [], set()
    for i, reading in enumerate(readings):
        try:
            if not isinstance(reading, Mapping) or not isinstance(reading.get("key"), str) or not reading["key"]:
                raise ValueError(f"reading {i}: key is required")
            key, port_id = reading["key"], reading.get("port_id")
            spec = table().get(key)
            if spec and spec["applies_to"] == "port" and not port_id:
                raise ValueError(f"{key}: port_id is required, this parameter belongs to a port")
            name = f"{port_id}.{key}" if port_id else key
            if name in seen:
                raise ValueError(f"{name}: given twice in one batch")
            seen.add(name)
            record = check_record(key, {"basis": "measured", **{k: v for k, v in reading.items() if k not in ("key", "port_id")}})
            if record["basis"] == "unknown":
                raise ValueError(f"{name}: a reading cannot record an unknown")
            current = parameters.get(name)
            if isinstance(current, Mapping) and current.get("basis") in ("datasheet", "measured") and current != record:
                if not allow_override:
                    raise ValueError(f"{name}: already recorded as {current['basis']} ({current.get('value')}); "
                                     "pass allow_override to replace it, and the earlier record is kept")
                record = {**record, "superseded": [*current.get("superseded", []),
                                                   {k: v for k, v in current.items() if k != "superseded"}]}
            staged.append((name, record))
        except ValueError as exc:
            problems.append(str(exc))
    if problems:
        raise ValueError("no reading was recorded: " + "; ".join(problems))
    changed = []
    for name, record in staged:
        if parameters.get(name) != record:
            parameters[name] = record
            changed.append(name)
    digest = hashlib.sha256(json.dumps({n: parameters[n] for n in sorted(changed)}, sort_keys=True).encode()).hexdigest()
    return {"schema": SCHEMA, "part": new, "changed": sorted(changed), "changed_digest": digest if changed else None,
            "summary": summary(new), "claim_boundary": BOUNDARY}


def summary(part: Mapping[str, Any]) -> dict[str, Any]:
    """How many of a part's parameters stand on each basis, and which still need clearing."""
    parameters = part.get("parameters") or {}
    counts = {basis: 0 for basis in BASES}
    for record in parameters.values():
        counts[record.get("basis") if isinstance(record, Mapping) and record.get("basis") in BASES else "unknown"] += 1
    return {"part_id": part.get("part_id"), "counts": counts,
            "needs_clearing": sorted(name for name, record in parameters.items()
                                     if not isinstance(record, Mapping) or record.get("basis") in NEEDS_CLEARING)}
