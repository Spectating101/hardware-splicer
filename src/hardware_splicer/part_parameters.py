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
  plain instruction for taking each reading, what instrument it needs and any safety warning. For a part marked
  salvaged or off-brand it also lists, under ``to_verify``, the measurable numbers that were taken from a listing or
  given without a reading: a listing describes a type of part, not the unit in hand.
* ``measurements_for_substitution`` builds the same list from the ``unknown`` findings of a part-substitution report.
* ``apply_readings`` checks typed readings (unit, shape, plausible range, stated conditions) and returns a new part
  with those parameters recorded.

What this does not do: it never passes a check. A check that was unknown stays unknown until it is run again on the
new numbers, and a project treats checks that ran before a reading as open until they are run again. A reading is what the operator typed, not attested bench evidence, and it grants no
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
# Where a part came from, when its numbers may not be those of the part its listing describes.
UNIT_MAY_DIFFER = ("salvaged", "off-brand")
BOUNDARY = ("Readings and declarations as typed by the operator, checked only for unit, shape and plausible range. "
            "They are not attested bench evidence and change no check result: run each check again on the new numbers.")
MEASURED_ONLY = ("instrument", "tolerance", "conditions", "sample_count")
# Part-parameters keys mapped to part_substitution PartProfile / Port field names.
# Port-scoped keys (port_load_current_a, supply_voltage_range_v) bind as <port_id>.<field>.
DEFAULT_SUBSTITUTION_FIELDS: dict[str, str] = {
    "part_envelope_mm": "dimensions_mm",
    "part_mass_g": "mass_g",
    "port_load_current_a": "current_a",
    "supply_voltage_range_v": "voltage_range_v",
}
_SUBSTITUTION_FIELD_SHAPES: dict[str, str] = {
    "dimensions_mm": "xyz",
    "position_mm": "xyz",
    "mass_g": "scalar",
    "energy_wh": "scalar",
    "usable_fraction": "scalar",
    "shared_output_limit_a": "scalar",
    "current_a": "scalar",
    "voltage_range_v": "range",
}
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
    if basis != "measured":
        extra = sorted(set(record) & set(MEASURED_ONLY))
        if extra:
            raise ValueError(f"{key}: {', '.join(extra)} belong to a measured value only")
    if basis == "unknown":
        if record.get("value") is not None:
            raise ValueError(f"{key}: an unknown parameter carries no value")
        if spec and record.get("unit") not in (None, spec["unit"]):
            raise ValueError(f"{key}: unit must be {spec['unit']!r}, not {record.get('unit')!r}")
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
        if spec["unit"] == "enum_id":  # a name or a mapping of names: a connector family, a protocol, pin functions
            value = record["value"]
            if isinstance(value, bool) or not isinstance(value, (str, list, dict)) or not value or value == " " * len(value):
                raise ValueError(f"{key}: give the name (or the list or mapping of names) this entry asks for")
        else:
            out["value"] = _shaped(record["value"], spec["shape"], key)
            if spec["measurable"]:  # whatever its basis, a number far outside the plausible range is a typing error
                for number in _flat(out["value"]):
                    if not spec["plausible_min"] <= number <= spec["plausible_max"]:
                        raise ValueError(f"{key}: {number:g} {unit} is outside the plausible {spec['plausible_min']:g} to "
                                         f"{spec['plausible_max']:g} {unit}; check the value and the unit (nothing is clamped)")
    source = record.get("source")
    if basis == "datasheet" and not (isinstance(source, str) and source.strip()):
        raise ValueError(f"{key}: a datasheet value must name its source (document, label or URL)")
    if source:
        out["source"] = str(source)
    if basis != "measured":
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
    conditions = record.get("conditions", {})
    if not isinstance(conditions, Mapping):
        raise ValueError(f"{key}: conditions must be an object")

    def stated(value: Any) -> bool:
        if isinstance(value, bool):
            return False
        return (isinstance(value, (int, float)) and math.isfinite(value)) or (isinstance(value, str) and bool(value.strip()))

    missing = [name for name in spec["conditions_required"] if not stated(conditions.get(name))]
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


def _port_id(port_id: Any, name: str) -> str:
    if not isinstance(port_id, str) or not port_id.strip() or port_id != port_id.strip() or "." in port_id:
        raise ValueError(f"{name}: port_id must be a non-empty name without dots or surrounding spaces")
    return port_id


def _split_name(name: Any) -> tuple[str | None, str]:
    """A parameter is named ``key`` on a part and ``port_id.key`` on one of its ports."""
    if not isinstance(name, str) or not name:
        raise ValueError("a parameter name must be a non-empty string")
    port_id, _, key = name.rpartition(".")
    spec = table().get(key)
    if spec and spec["applies_to"] == "port" and not port_id:
        raise ValueError(f"{key} belongs to a port: name it as <port_id>.{key}")
    if spec and spec["applies_to"] == "part" and port_id:
        raise ValueError(f"{key} belongs to the part, not to a port: name it as {key}")
    return (_port_id(port_id, name) if port_id else None), key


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
    to_verify = sorted((r for r in unique if r.get("verify")), key=lambda r: (r["part_id"], r["key"]))
    to_measure = [r for r in to_measure if not r.get("verify")]
    return {"schema": SCHEMA, "to_measure": to_measure, "to_look_up": to_look_up, "to_verify": to_verify,
            "instruments": [name for name in INSTRUMENTS if any(r["instrument"] == name for r in to_measure)],
            "safety": sorted({r["safety"] for r in unique if r.get("safety")}), "claim_boundary": BOUNDARY}


def required_measurements(parts: Iterable[Mapping[str, Any]], needs: Iterable[str] | Mapping[str, Iterable[str]]) -> dict[str, Any]:
    """The parameters in ``needs`` (a list for every part, or ``{part_id: [keys]}``) that are missing, unknown or
    assumed on each part: what to measure, and what can only be looked up."""
    parts = list(parts)
    ids = [str(part.get("part_id") or "") for part in parts]
    if not all(ids):
        raise ValueError("every part needs a part_id")
    if isinstance(needs, Mapping):
        strangers = sorted(set(needs) - set(ids))
        if strangers:
            raise ValueError(f"needs names parts that were not given: {', '.join(strangers)}")
        wanted = {part_id: list(needs.get(part_id, [])) for part_id in ids}
    else:
        shared = list(needs)
        wanted = {part_id: shared for part_id in ids}
    rows = []
    for part, part_id in zip(parts, ids):
        parameters = part.get("parameters") or {}
        for name in wanted[part_id]:
            port_id, key = _split_name(name)
            record = parameters.get(name)
            basis = record.get("basis") if isinstance(record, Mapping) else None
            extra = {"port_id": port_id} if port_id else {}
            if record is None:
                rows.append(_request(key, part_id, "missing", **extra))
            elif basis in NEEDS_CLEARING:
                rows.append(_request(key, part_id, basis, **extra))
            elif basis not in BASES:  # a bare number, or a record that does not say where its value came from
                rows.append(_request(key, part_id, "no basis stated", **extra))
            elif (basis in ("datasheet", "given") and str(part.get("origin") or "").lower() in UNIT_MAY_DIFFER
                  and (table().get(key) or {}).get("measurable")):
                rows.append(_request(key, part_id, f"{basis} value for a {str(part['origin']).lower()} part: the "
                                     "figure describes the type, so check it on this unit", verify=True,
                                     stated={"value": record.get("value"), "source": record.get("source")}, **extra))
    return _grouped(rows)


def measurements_for_substitution(report: Mapping[str, Any]) -> dict[str, Any]:
    """What to measure or look up to resolve each ``unknown`` finding (and any assumed dependency holding back a
    check) of a part-substitution report. Findings are matched by their ``code``; one with no entry in the table
    is listed under ``uncovered_codes``."""
    by_code: dict[str, list[str]] = {}
    for key, spec in table().items():
        for code in spec["finding_codes"]:
            by_code.setdefault(code, []).append(key)
    inverse = {field: key for key, field in DEFAULT_SUBSTITUTION_FIELDS.items()}
    rows, uncovered = [], []
    for check in report.get("checks") or []:
        assumed = check.get("assumed_dependencies") or []
        for dep in assumed:
            part_id, sep, field_name = str(dep).rpartition(":")
            if not sep:
                part_id, field_name = "(assembly)", str(dep)
            port_id, port_sep, sub_field = field_name.rpartition(".")
            if not port_sep:
                port_id, sub_field = None, field_name
            mapped_key = inverse.get(sub_field)
            extra: dict[str, Any] = {"check_ids": [check.get("check_id")], "finding_codes": [check.get("code")]}
            if port_id is not None:
                extra["port_id"] = port_id
            if mapped_key is not None:
                rows.append(_request(mapped_key, part_id, "assumed dependency", **extra))
            else:
                rows.append({"part_id": part_id, "key": sub_field, "why": "assumed dependency", "measurable": False,
                             "instrument": None,
                             "ask": "HS has no instruction for this parameter; find it in the part's documentation.",
                             **extra})
        if check.get("status") != "unknown":
            continue
        keys = by_code.get(check.get("code"))
        if not keys:
            if not assumed:
                uncovered.append(str(check.get("code") or f"(no code on {check.get('check_id') or 'a check'})"))
            continue
        for part_id in check.get("part_ids") or ["(assembly)"]:
            for key in keys:
                on_port = table()[key]["applies_to"] == "port" and check.get("port_id")
                rows.append(_request(key, str(part_id), "unknown finding", check_ids=[check.get("check_id")],
                                     finding_codes=[check.get("code")],
                                     **({"port_id": check["port_id"]} if on_port else {})))
    out = _grouped(rows)
    out["uncovered_codes"] = sorted(set(uncovered))
    out["note"] = ("Several parameters may be listed for one finding; which of them applies depends on the part "
                   "(a fan, a motor, a supply). Recording them does not change the finding: evaluate again.")
    return out


def _values_equal(left: Any, right: Any) -> bool:
    if isinstance(left, bool) or isinstance(right, bool):
        return type(left) is type(right) and left == right
    if isinstance(left, (int, float)) and isinstance(right, (int, float)):
        return math.isfinite(left) and math.isfinite(right) and float(left) == float(right)
    if isinstance(left, (list, tuple)) and isinstance(right, (list, tuple)):
        return len(left) == len(right) and all(_values_equal(a, b) for a, b in zip(left, right))
    return left == right


def _map_parameter_name(name: str, field_map: Mapping[str, str]) -> tuple[str | None, str] | None:
    if "." in name:
        port_id, _, key = name.rpartition(".")
        if name in field_map:
            target = field_map[name]
            t_port, sep, t_field = target.rpartition(".")
            return (t_port if sep else port_id), t_field
        if key in field_map:
            spec = table().get(key)
            if spec is not None and spec["applies_to"] == "part":
                return None
            target = field_map[key]
            if "." in target:
                t_port, _, t_field = target.rpartition(".")
                return t_port, t_field
            return port_id, target
        return None
    if name in field_map:
        spec = table().get(name)
        if spec is not None and spec["applies_to"] == "port":
            return None
        target = field_map[name]
        t_port, sep, t_field = target.rpartition(".")
        return (t_port if sep else None), t_field
    return None


def _fit_field_value(value: Any, field: str) -> tuple[bool, Any]:
    shape = _SUBSTITUTION_FIELD_SHAPES.get(field)
    if shape is None:
        return True, copy.deepcopy(value)
    try:
        return True, _shaped(value, shape, field)
    except ValueError:
        return False, None


def bind_part_parameters(
    specification: dict[str, Any],
    parts: dict[str, dict[str, Any]],
    mapping: dict[str, str] | None = None,
) -> dict[str, Any]:
    """Return a deep copy of a part-substitution specification with ``parameter_basis`` bound from ``parts``.

    Each entry in ``parts`` has the shape returned under ``"part"`` by ``apply_readings``:
    ``{"part_id", "parameters": {name: record}}``. Both assembly parts and the candidate are bound when their
    ``part_id`` appears in ``parts``. Only parameter names mapped by ``mapping`` (defaulting to
    ``DEFAULT_SUBSTITUTION_FIELDS``) are bound; unmapped parameters are ignored.

    When the specification's mapped field is missing (or ``None``) and the record carries a value of the right shape,
    the value is filled in too. When the specification already has a different value, raises ``ValueError`` naming
    the part, the field, and both values (never silently overwrites).
    """
    field_map = DEFAULT_SUBSTITUTION_FIELDS if mapping is None else mapping
    out = copy.deepcopy(specification)
    targets: list[dict[str, Any]] = []
    for row in out.get("parts") or []:
        if isinstance(row, dict):
            targets.append(row)
    if isinstance(out.get("candidate"), dict):
        targets.append(out["candidate"])
    for spec_part in targets:
        part_id = spec_part.get("part_id")
        if part_id not in parts:
            continue
        part_data = parts[part_id]
        if not isinstance(part_data, Mapping):
            raise ValueError(f"{part_id}: part record must be an object")
        parameters = part_data.get("parameters") or {}
        if not isinstance(parameters, Mapping):
            raise ValueError(f"{part_id}: parameters must be an object")
        bound: dict[str, str] = {}
        for name, record in parameters.items():
            if not isinstance(name, str):
                continue
            mapped = _map_parameter_name(name, field_map)
            if mapped is None:
                continue
            target_port_id, target_field = mapped
            if not isinstance(record, Mapping):
                raise ValueError(f"{part_id}: parameter record for {name!r} must be an object")
            basis = record.get("basis")
            if basis not in BASES:
                raise ValueError(f"{part_id}: {name} basis must be one of {', '.join(BASES)}, not {basis!r}")
            if target_port_id is not None:
                port_obj = next((p for p in (spec_part.get("ports") or [])
                                 if isinstance(p, dict) and p.get("port_id") == target_port_id), None)
                if port_obj is None:
                    raise ValueError(f"{part_id}: port {target_port_id!r} not found in specification for {name!r}")
                container = port_obj
                target_key = f"{target_port_id}.{target_field}"
            else:
                container = spec_part
                target_key = target_field
            rec_value = record.get("value")
            existing = container.get(target_field)
            if rec_value is not None:
                if existing is None:
                    ok, shaped_value = _fit_field_value(rec_value, target_field)
                    if ok:
                        container[target_field] = shaped_value
                elif not _values_equal(existing, rec_value):
                    raise ValueError(
                        f"{part_id}: {target_key} has specification value {existing!r}, "
                        f"which conflicts with recorded value {rec_value!r}"
                    )
            bound[target_key] = basis
        if bound:
            pb = spec_part.get("parameter_basis")
            if pb is None:
                pb = {}
                spec_part["parameter_basis"] = pb
            pb.update(bound)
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
            if "." in key:
                raise ValueError(f"{key}: a key has no dots; give the port as port_id")
            spec = table().get(key)
            if spec and spec["applies_to"] == "port" and port_id is None:
                raise ValueError(f"{key}: port_id is required, this parameter belongs to a port")
            if spec and spec["applies_to"] == "part" and port_id is not None:
                raise ValueError(f"{key}: belongs to the part, not to a port; leave port_id out")
            name = f"{_port_id(port_id, key)}.{key}" if port_id is not None else key
            if name in seen:
                raise ValueError(f"{name}: given twice in one batch")
            seen.add(name)
            record = check_record(key, {"basis": "measured", **{k: v for k, v in reading.items() if k not in ("key", "port_id")}})
            if record["basis"] == "unknown":
                raise ValueError(f"{name}: a reading cannot record an unknown")
            current = parameters.get(name)
            same = isinstance(current, Mapping) and {k: v for k, v in current.items() if k != "superseded"} == record
            if same:
                record = dict(current)  # the same reading again changes nothing and keeps the earlier history
            elif isinstance(current, Mapping) and current.get("basis") in ("datasheet", "measured"):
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
                                     if not isinstance(record, Mapping) or record.get("basis") not in BASES
                                     or record.get("basis") in NEEDS_CLEARING)}
