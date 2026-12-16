"""Deterministic validation of salvaged BOM lines against donor capability ranges and first-test IDs.

Every ``origin: "salvaged"`` line in a design's BOM must name a valid ``donor`` from ``data/junk_devices.json``,
specify which ``provides`` entry it draws from that donor, and declare ``requires`` ratings on power/motion/thermal
parts. Requirements are checked against the worst end of the donor's expected range (never optimistic upper bounds).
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

_FT_ID_RE = re.compile(r"^\[([A-Za-z0-9][A-Za-z0-9_-]*)\]")
_TOL = 1e-9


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
        kind = str(spec.get("kind") or "").lower()
        params = spec.get("params") or {}
        requires = line.get("requires")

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
                        f"exceeds design limit {req:g} (donor range [{lo:g}, {hi:g}])"
                    )
            elif pkey in VOLTAGE_PARAMS:
                if req < lo - _TOL or req > worst + _TOL:
                    failures.append(
                        f"bom line {idx} ({donor}/{provides_key}): {pkey} requires {req:g} V, "
                        f"incompatible with donor worst-case {worst:g} V (range [{lo:g}, {hi:g}])"
                    )
            else:
                if req > worst + _TOL:
                    failures.append(
                        f"bom line {idx} ({donor}/{provides_key}): {pkey} requires {req:g}, "
                        f"exceeds donor worst-case {worst:g} (range [{lo:g}, {hi:g}])"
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
        raw_params = spec.get("params") or {}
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


def check_first_tests(
    bom: list[dict[str, Any]],
    catalogue: dict[str, Any] | None,
    test_procedure_text: str,
) -> list[str]:
    """Return failures for each donor ``first_tests`` ID missing from ``test_procedure.md``."""
    required = first_tests(bom, catalogue)
    failures: list[str] = []
    for tid in required:
        pat = re.compile(rf"(?<![A-Za-z0-9_-]){re.escape(tid)}(?![A-Za-z0-9_-])")
        if not pat.search(test_procedure_text or ""):
            failures.append(f"test_procedure.md missing required donor first test {tid!r}")
    return failures
