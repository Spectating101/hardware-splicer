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

# Words that name a separately listed donor part. A salvaged line whose text names another of its donor's
# parts is bundling two parts into one line (one set of ratings checked); list each part on its own line.
# Keys sharing a pattern with the line's own key (the outputs of one ATX supply) are not flagged.
_PART_WORDS = {
    "aluminum_frame": r"\b(extrusions?|2020|2040|frame|gantry)\b",
    "stepper_linear": r"\bsteppers?\b",
    "psu_24v": r"\b(psu|power supply)\b", "psu_12v": r"\b(psu|power supply)\b",
    "psu_atx_12v": r"\b(psu|power supply)\b", "psu_atx_5v": r"\b(psu|power supply)\b",
    "psu_atx_3v3": r"\b(psu|power supply)\b", "power_supply_mains": r"\b(psu|power supply)\b",
    "camera": r"\b(camera|webcam)\b", "display": r"\b(display|screen|touchscreen)\b",
    "speaker_mic": r"\b(speakers?|mic|microphone)\b", "keyboard": r"\bkeyboard\b",
    "battery_cells": r"\b(battery|batteries|cells?)\b", "battery_pack": r"\b(battery|batteries|cells?)\b",
    "lidar_2d": r"\blidar\b",
}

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
                f"(valid keys: {sorted(pmap)})"
            )
            continue

        spec = pmap[provides_key]
        text = " ".join(str(line.get(k) or "") for k in ("part", "item", "description")).lower()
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
    """Return the deduplicated list of stable ``first_tests`` IDs required by salvaged donors in ``bom``."""
    devices = _resolve_catalogue(catalogue)
    seen: set[str] = set()
    ids: list[str] = []

    for line in bom or []:
        if not isinstance(line, dict) or str(line.get("origin") or "").lower() != "salvaged":
            continue
        donor = line.get("donor")
        if not isinstance(donor, str) or donor not in devices:
            continue
        for entry in devices[donor].get("first_tests") or []:
            tid = first_test_id(entry)
            if tid and tid not in seen:
                seen.add(tid)
                ids.append(tid)

    return ids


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
            new += 1
    total = len(units) + new
    return {"donor_units": len(units), "new_lines": new, "share": (len(units) / total) if total else 0.0,
            "units": sorted(f"{d}#{u}" for d, u in units)}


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
