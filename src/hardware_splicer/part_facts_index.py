"""Verified part-facts index for schematic review and part-rating checks.

Stores manufacturer-verified electrical facts keyed by normalized part number so verified
quotes from ``finding_evidence.settle()`` and curated entries in ``data/part_cautions.json``
are reused across reviews instead of discarded after a single run (see ``docs/HANDOFF_20261210.md``).

Design invariants:
  - **Verified-only ingestion:** ``ingest_settled_finding()`` only stores facts backed by
    quotes with ``verified=True`` and non-empty quote text + source URL. Unverified or
    unquoted claims are rejected.
  - **Deterministic provenance:** every fact carries ``part_number``, ``param``, ``value``,
    ``unit``, ``quote``, ``source_url``, ``as_of``, and ``provenance``; deduplicated by
    content digest so repeated ingestion is idempotent.
  - **Ratings bridge:** ``to_ratings_fetcher()`` exposes a ``part_ratings_check.records_for``
    compatible lookup (supporting ``by_part``) so verified ratings immediately feed exact
    schematic checks without live network calls.
"""
from __future__ import annotations

import hashlib
import json
import math
from pathlib import Path
import re
from typing import Any, Callable


SCHEMA = "hardware_splicer.part_facts_index.v1"
DEFAULT_CAUTIONS = Path(__file__).resolve().parent / "data" / "part_cautions.json"

# Maps normalized fact parameter names to the keys ``part_ratings_check`` parses.
_RATINGS_PARAM_MAP = {
    "v_supply_max": "Supply Voltage",
    "v_input_max": "Input Voltage",
    "v_reverse_max": "Reverse Voltage (Vr)",
    "v_ds_max": "Drain to Source Voltage",
    "v_ce_max": "Collector-Emitter Voltage (VCEO)",
    "v_cap_max": "Voltage Rating",
    "p_res_max": "Power(Watts)",
    "i_inductor_rated": "Rated Current",
    "i_inductor_sat": "Saturation Current (Isat)",
    "i_reg_out_max": "Output Current",
}

_UNIT_SUFFIX = {"V": "V", "A": "A", "W": "W", "mA": "mA", "mW": "mW", "uA": "uA", "kV": "kV"}


def normalize_part(part_number: str) -> str:
    """Canonical uppercase alphanumeric part key."""
    return "".join(ch for ch in str(part_number or "").upper() if ch.isalnum())


def _fact_id(norm_part: str, param: str, quote: str, source_url: str) -> str:
    payload = f"{norm_part}|{param.strip().lower()}|{quote.strip()}|{source_url.strip()}".encode("utf-8")
    return hashlib.sha256(payload).hexdigest()[:16]


def empty_index() -> dict[str, Any]:
    return {"schema_version": SCHEMA, "parts": {}}


def load_index(path: Path) -> dict[str, Any]:
    if not path.is_file():
        return empty_index()
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict) or not isinstance(data.get("parts"), dict):
        raise ValueError(f"invalid part-facts index at {path}")
    return data


def save_index(index: dict[str, Any], path: Path) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(index, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    tmp.replace(path)
    return path


def add_fact(
    index: dict[str, Any],
    *,
    part_number: str,
    param: str,
    value: float | str | bool,
    unit: str = "",
    quote: str,
    source_url: str,
    source_label: str = "",
    section: str = "",
    as_of: str = "",
    provenance: str = "verified_datasheet",
    verified: bool = True,
) -> dict[str, Any]:
    """Insert or deduplicate one verified part fact into ``index``."""
    if not verified:
        raise ValueError("refusing to store unverified part fact")
    norm = normalize_part(part_number)
    if not norm:
        raise ValueError("part_number is required")
    param_key = str(param or "").strip()
    if not param_key:
        raise ValueError("param is required")
    quote_clean = str(quote or "").strip()
    url_clean = str(source_url or "").strip()
    if not quote_clean or not url_clean:
        raise ValueError("verified fact requires both non-empty quote and source_url")
    if isinstance(value, float) and not math.isfinite(value):
        raise ValueError(f"non-finite numeric value: {value!r}")

    entry = index.setdefault("parts", {}).setdefault(
        norm, {"canonical_part": str(part_number).strip(), "aliases": [], "facts": []}
    )
    raw_label = str(part_number).strip()
    if raw_label and raw_label not in entry["aliases"] and raw_label != entry["canonical_part"]:
        entry["aliases"].append(raw_label)

    fid = _fact_id(norm, param_key, quote_clean, url_clean)
    for existing in entry["facts"]:
        if existing.get("id") == fid:
            return existing

    fact = {
        "id": fid,
        "param": param_key,
        "value": value,
        "unit": str(unit or "").strip(),
        "quote": quote_clean,
        "source_url": url_clean,
        "source_label": str(source_label or "").strip(),
        "section": str(section or "").strip(),
        "as_of": str(as_of or "").strip(),
        "provenance": str(provenance or "verified_datasheet").strip(),
    }
    entry["facts"].append(fact)
    return fact


def ingest_settled_finding(
    index: dict[str, Any],
    settled: dict[str, Any],
    *,
    part_number: str,
    param: str,
    value: float | str | bool,
    unit: str = "",
    as_of: str = "",
) -> list[dict[str, Any]]:
    """Persist verified manufacturer quotes from a ``finding_evidence.settle()`` result."""
    stored: list[dict[str, Any]] = []
    for src in settled.get("sources") or []:
        if not isinstance(src, dict) or not src.get("verified"):
            continue
        kind = str(src.get("kind") or "manufacturer").strip().lower()
        if kind == "project":
            # Project files describe one board, not general part datasheet facts.
            continue
        quote = str(src.get("quote") or "").strip()
        url = str(src.get("url") or "").strip()
        if not quote or not url:
            continue
        stored.append(
            add_fact(
                index,
                part_number=part_number,
                param=param,
                value=value,
                unit=unit,
                quote=quote,
                source_url=url,
                source_label=str(src.get("label") or src.get("title") or ""),
                section=str(src.get("section") or src.get("heading") or ""),
                as_of=as_of,
                provenance=f"finding_evidence:{settled.get('verdict') or 'settled'}",
                verified=True,
            )
        )
    return stored


def ingest_part_cautions(index: dict[str, Any], cautions_path: Path = DEFAULT_CAUTIONS) -> int:
    """Seed the index with verified datasheet quotes from ``data/part_cautions.json``."""
    data = json.loads(cautions_path.read_text(encoding="utf-8"))
    added = 0
    for item in data.get("entries") or []:
        patterns = item.get("names") or []
        if not patterns:
            continue
        # Extract literal prefix part token from regex like "^MCP7383[12](?!\\d)" -> "MCP7383"
        raw_pat = str(patterns[0]).lstrip("^")
        m = re.match(r"([A-Za-z0-9_-]+)", raw_pat)
        if not m:
            continue
        part_key = m.group(1)
        for caution in item.get("cautions") or []:
            src = caution.get("source") or {}
            quote = str(caution.get("quote") or "").strip()
            url = str(src.get("url") or "").strip()
            if not quote or not url:
                continue
            before = len(index.get("parts", {}).get(normalize_part(part_key), {}).get("facts", []))
            add_fact(
                index,
                part_number=part_key,
                param="datasheet_caution",
                value=str(caution.get("text") or "").strip(),
                quote=quote,
                source_url=url,
                source_label=str(src.get("label") or ""),
                as_of=str(src.get("as_of") or ""),
                provenance="part_cautions",
                verified=True,
            )
            after = len(index["parts"][normalize_part(part_key)]["facts"])
            if after > before:
                added += 1
    return added


def lookup(index: dict[str, Any], part_number: str) -> list[dict[str, Any]]:
    """Return verified facts matching exact normalized part number, or longest family prefix."""
    norm = normalize_part(part_number)
    if not norm:
        return []
    parts = index.get("parts") or {}
    if norm in parts:
        return list(parts[norm].get("facts") or [])
    # Prefix match for package suffixes (e.g. "CH340C" or "LM358DR2G" matching "LM358").
    matches = [k for k in parts if len(k) >= 4 and norm.startswith(k)]
    if not matches:
        return []
    best = max(matches, key=len)
    return list(parts[best].get("facts") or [])


def to_ratings_fetcher(index: dict[str, Any]) -> Callable[[str], dict[str, Any] | None]:
    """Return a ``part_ratings_check.records_for``-compatible fetcher backed by verified facts."""
    def _by_part(part_number: str) -> dict[str, Any] | None:
        facts = lookup(index, part_number)
        if not facts:
            return None
        params: dict[str, str] = {}
        for f in facts:
            mapped = _RATINGS_PARAM_MAP.get(str(f.get("param") or "").lower())
            if not mapped:
                continue
            val = f.get("value")
            unit = _UNIT_SUFFIX.get(str(f.get("unit") or ""), str(f.get("unit") or ""))
            if isinstance(val, (int, float)) and not isinstance(val, bool):
                params[mapped] = f"{val:g}{unit}"
            elif isinstance(val, str) and val.strip():
                params[mapped] = val.strip()
        if not params:
            return None
        return {
            "found": True,
            "mpn": str(part_number).strip(),
            "source": "verified part-facts index",
            "matched_by": "part number",
            "params": params,
        }

    def _fetch(code: str) -> dict[str, Any] | None:
        return _by_part(code)

    _fetch.by_part = _by_part  # type: ignore[attr-defined]
    return _fetch


def chain_fetchers(
    *fetchers: Callable[[str], dict[str, Any] | None] | None,
) -> Callable[[str], dict[str, Any] | None] | None:
    """Layer multiple ratings fetchers in priority order (preserving ``by_part`` fallback)."""
    active = [f for f in fetchers if f is not None]
    if not active:
        return None
    if len(active) == 1:
        return active[0]

    def _fetch(code: str) -> dict[str, Any] | None:
        for fn in active:
            rec = fn(code)
            if rec and rec.get("found"):
                return rec
        return None

    def _by_part(part_number: str) -> dict[str, Any] | None:
        for fn in active:
            bp = getattr(fn, "by_part", None)
            if bp is None:
                continue
            rec = bp(part_number)
            if rec and rec.get("found"):
                return rec
        return None

    if any(getattr(fn, "by_part", None) is not None for fn in active):
        _fetch.by_part = _by_part  # type: ignore[attr-defined]
    return _fetch


def ingest_settled_review(
    index: dict[str, Any],
    settled_rows: list[dict[str, Any]],
    *,
    components: dict[str, dict[str, Any]] | None = None,
    as_of: str = "",
) -> int:
    """Persist verified manufacturer quotes from settled review rows into ``index``.

    Each row is keyed by the first cited component's MPN/value (from ``components`` when provided,
    or ``row['part_number']``). Unverified quotes and project-only sources are skipped.
    """
    added = 0
    for row in settled_rows:
        if not isinstance(row, dict):
            continue
        part_name = str(row.get("part_number") or "").strip()
        if not part_name and components:
            refs = list(row.get("components") or [])
            for ref in refs:
                comp = components.get(ref) or {}
                fields = comp.get("fields") or {}
                mpn = next(
                    (str(v).strip() for k, v in fields.items()
                     if re.search(r"mpn|part[ _-]?number|manufacturer", str(k), re.I) and str(v or "").strip()),
                    "",
                )
                cand = mpn or str(comp.get("value") or "").strip()
                if cand and len(normalize_part(cand)) >= 4:
                    part_name = cand
                    break
        if not part_name:
            continue
        before = len(index.get("parts", {}).get(normalize_part(part_name), {}).get("facts", []))
        ingest_settled_finding(
            index,
            row,
            part_number=part_name,
            param="settled_finding",
            value=str(row.get("title") or row.get("verdict") or "settled"),
            as_of=as_of,
        )
        after = len(index.get("parts", {}).get(normalize_part(part_name), {}).get("facts", []))
        added += max(0, after - before)
    return added
