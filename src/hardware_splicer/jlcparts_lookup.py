"""JLCPCB/LCSC parts, stock and prices from the jlcparts public tables (https://github.com/yaqwsx/jlcparts, MIT).

    python -m hardware_splicer.jlcparts_lookup "FT232RL" "SN74AHCT1G125DBVR" [--qty 5]

jlcparts republishes JLCPCB's parts list daily as small static files: a search index (one line per part: LCSC code,
data shard, lower-case search text) and per-category shards (one JSON array per part). This module downloads the index
and only the shards a query needs into a local cache, so pricing a board costs a few megabytes and no account. Nothing
here is stored in the repository; the cache is regenerable.

A record is ``[lcsc, mpn, _, description, datasheet, price_tiers, _, _, attribute_ids, stock, subcategory_id]``.
Prices are JLCPCB's in USD per unit by quantity break, as published on the manifest's ``created`` date.
"""
from __future__ import annotations

import argparse
import gzip
import json
import sys
import urllib.request
from pathlib import Path
from typing import Any, Iterable

from .state_paths import scratch_dir

BASE = "https://yaqwsx.github.io/jlcparts/data"
SOURCE = "JLCPCB parts list via jlcparts (https://github.com/yaqwsx/jlcparts)"


def cache_dir() -> Path:
    path = scratch_dir() / "jlcparts"
    path.mkdir(parents=True, exist_ok=True)
    return path


def _get(name: str, refresh: bool = False) -> Path:
    path = cache_dir() / name
    if refresh or not path.is_file():
        req = urllib.request.Request(f"{BASE}/{name}", headers={"User-Agent": "hardware-splicer-jlcparts"})
        with urllib.request.urlopen(req, timeout=120) as resp:  # noqa: S310 - fixed https host
            data = resp.read()
        tmp = path.with_suffix(path.suffix + ".part")
        tmp.write_bytes(data)
        tmp.replace(path)
    return path


def manifest(refresh: bool = False) -> dict[str, Any]:
    return json.loads(_get("manifest.json", refresh).read_text())


def _index_rows(refresh: bool = False) -> Iterable[tuple[str, str, str]]:
    with gzip.open(_get(manifest(refresh)["searchIndex"], refresh), "rt", encoding="utf-8") as fh:
        for line in fh:
            parts = line.rstrip("\n").split("\t", 2)
            if len(parts) == 3:
                yield parts[0], parts[1], parts[2]


def _record(lcsc: str, shard: str) -> dict[str, Any] | None:
    with gzip.open(_get(shard), "rt", encoding="utf-8") as fh:
        for line in fh:
            if line.startswith(f'["{lcsc}"'):
                r = json.loads(line)
                return {"lcsc": r[0], "mpn": r[1], "description": r[3], "datasheet": r[4],
                        "price_tiers": r[5] or [], "stock": r[9] if len(r) > 9 else None}
    return None


_UNITS = {"voltage": "V", "current": "A", "power": "W"}
_LUT: list[Any] | None = None
_SHARDS: dict[str, dict[str, list[Any]]] = {}


def _norm(text: Any) -> str:
    return "".join(ch for ch in str(text or "").upper() if ch.isalnum())


def params_of(attribute_ids: Iterable[int]) -> dict[str, str]:
    """A record's attributes by name, as text the rating checks parse ("5.5V", "0.6A"). Where the catalogue gives a
    range or several figures, the name carries the largest and ``name (min)`` the smallest."""
    global _LUT
    if _LUT is None:
        with gzip.open(_get(manifest()["attributesLut"]), "rt", encoding="utf-8") as fh:
            _LUT = json.load(fh)
    out: dict[str, str] = {}
    for i in attribute_ids or []:
        try:
            name, spec = _LUT[i]
            values = list(spec["values"].values())
        except (IndexError, KeyError, TypeError, ValueError):
            continue
        kinds = {v[1] for v in values}
        numbers = [v[0] for v in values if isinstance(v[0], (int, float))]
        if len(kinds) == 1 and next(iter(kinds)) in _UNITS and len(numbers) == len(values):
            unit = _UNITS[next(iter(kinds))]
            # by size, so a part listed for -12 V to 12 V or for -20 V reads as 12 V and 20 V
            out[name] = f"{max(abs(n) for n in numbers):.6g}{unit}"
            if len(numbers) > 1:
                out[f"{name} (min)"] = f"{min(numbers):.6g}{unit}"
        elif values:
            first = spec["values"].get(spec.get("primary"), values[0])[0]
            out[name] = str(first)
    return out


def part_index(refresh: bool = False) -> dict[str, Any]:
    """LCSC code and exact part number to the shard that holds the record, built once per catalogue date (reading the
    half-million-line search index takes most of a minute; the saved index loads in about a second)."""
    created = manifest(refresh)["created"]
    path = cache_dir() / "part-index.json"
    if path.is_file() and not refresh:
        try:
            index = json.loads(path.read_text(encoding="utf-8"))
            if index.get("created") == created:
                return index
        except (OSError, ValueError):
            pass
    shards: list[str] = []
    seen: dict[str, int] = {}
    codes: dict[str, int] = {}
    parts: dict[str, tuple[str, int]] = {}
    for lcsc, shard, text in _index_rows(refresh):
        n = seen.setdefault(shard, len(shards))
        if n == len(shards):
            shards.append(shard)
        code = lcsc.upper()
        codes[code] = n
        words = text.split(None, 2)
        if len(words) > 1:
            key = _norm(words[1])
            if len(key) >= 5:
                parts.setdefault(key, [code, n])
    index = {"created": created, "shards": shards, "codes": codes, "parts": parts}
    tmp = path.with_suffix(".part")
    tmp.write_text(json.dumps(index, separators=(",", ":")), encoding="utf-8")
    tmp.replace(path)
    return index


def _shard_rows(shard: str) -> dict[str, list[Any]]:
    if shard not in _SHARDS:
        rows: dict[str, list[Any]] = {}
        with gzip.open(_get(shard), "rt", encoding="utf-8") as fh:
            for line in fh:
                if line.startswith('["C'):
                    row = json.loads(line)
                    rows[row[0]] = row
        _SHARDS[shard] = rows
    return _SHARDS[shard]


def offline_fetcher() -> Any:
    """A part fetcher for the rating checks that reads the downloaded catalogue: ``fetch("C7554")`` by LCSC code, and
    ``fetch.by_part("LM4871MX/NOPB")`` by exact part number (punctuation and case aside). The record has the shape
    ``distributor_check.lcsc_fetcher`` returns: ``found``, ``mpn``, ``description`` and ``params``."""
    index = part_index()

    def record(code: str, shard_n: int, matched_by: str) -> dict[str, Any] | None:
        row = _shard_rows(index["shards"][shard_n]).get(code)
        if row is None:
            return None
        return {"found": True, "lcsc": row[0], "mpn": row[1], "description": row[3], "datasheet": row[4],
                "params": params_of(row[8] if len(row) > 8 else []), "matched_by": matched_by,
                "source": f"{SOURCE}, list of {index['created'][:10]}"}

    def fetch(code: str) -> dict[str, Any] | None:
        code = str(code or "").strip().upper()
        return record(code, index["codes"][code], "LCSC code") if code in index["codes"] else None

    def by_part(number: str) -> dict[str, Any] | None:
        key = _norm(number)
        hit = index["parts"].get(key)
        found = record(hit[0], hit[1], "part number") if hit else None
        # the index is built from search text; only the record's own part number settles that this is the part
        return found if found and _norm(found["mpn"]) == key else None

    fetch.by_part = by_part  # type: ignore[attr-defined]
    return fetch


def unit_price(tiers: list[dict[str, Any]], qty: int) -> float | None:
    for t in tiers:
        if t["qFrom"] <= qty and (t["qTo"] is None or qty <= t["qTo"]):
            return t["price"]
    return tiers[-1]["price"] if tiers else None


def search(query: str, *, limit: int = 5, qty: int = 1, rows: list[tuple[str, str, str]] | None = None) -> list[dict[str, Any]]:
    """Parts whose search text contains every word of the query, exact manufacturer-number matches first, then by stock."""
    words = query.lower().split()
    hits = [(lcsc, shard) for lcsc, shard, text in (rows or _index_rows()) if all(w in text for w in words)]
    out = []
    for lcsc, shard in hits[:200]:
        rec = _record(lcsc, shard)
        if rec:
            rec["unit_price_usd"] = unit_price(rec["price_tiers"], qty)
            rec["exact_mpn"] = rec["mpn"].lower() == query.lower()
            out.append(rec)
    out.sort(key=lambda r: (not r["exact_mpn"], -(r["stock"] or 0)))
    return out[:limit]


def price_bom(lines: list[dict[str, Any]], *, boards: int = 1) -> dict[str, Any]:
    """Each line: {"refs": [...], "query" (or "part"): "<MPN or words>", "qty_per_board" (or "qty"): n} or {"lcsc": "C8690", ...}.
    Picks the exact MPN if present, else the best-stocked match, and prices it at the total quantity."""
    rows = list(_index_rows())
    by_code = {lcsc: shard for lcsc, shard, _ in rows}
    priced, total, missing = [], 0.0, []
    for line in lines:
        words = line.get("query") or line.get("part") or line.get("mpn") or line.get("part_number")
        if not line.get("lcsc") and not words:
            raise ValueError("each line needs a part (its number or words for it) or an lcsc code")
        qty = int(line.get("qty_per_board") or line.get("qty") or len(line.get("refs", [])) or 1) * boards
        if line.get("lcsc"):
            rec = _record(line["lcsc"], by_code[line["lcsc"]]) if line["lcsc"] in by_code else None
            if rec:
                rec["unit_price_usd"] = unit_price(rec["price_tiers"], qty)
                rec["match"] = "lcsc_code"
        else:
            found = search(str(words), limit=1, qty=qty, rows=rows)
            rec = found[0] if found else None
            if rec:
                # A keyword hit can be the wrong part (a "yellow" query matched a white LED with a yellow lens): say so.
                rec["match"] = "exact_mpn" if rec["exact_mpn"] else "keyword, check the description"
        if not rec or rec["unit_price_usd"] is None:
            missing.append(line)
            continue
        ext = rec["unit_price_usd"] * qty
        total += ext
        priced.append({**{k: line[k] for k in line if k != "qty_per_board"}, "qty": qty, "lcsc": rec["lcsc"], "mpn": rec["mpn"],
                       "stock": rec["stock"], "match": rec["match"], "unit_usd": rec["unit_price_usd"], "extended_usd": round(ext, 4),
                       "description": rec["description"][:120]})
    return {"boards": boards, "lines": priced, "parts_total_usd": round(total, 2), "per_board_usd": round(total / boards, 2),
            "not_found": missing, "source": SOURCE, "prices_as_of": manifest().get("created"),
            "claim_boundary": "JLCPCB unit prices for the parts only: no PCB, assembly, setup, shipping or tax."}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("query", nargs="+")
    ap.add_argument("--qty", type=int, default=1)
    ap.add_argument("--limit", type=int, default=3)
    args = ap.parse_args(argv)
    rows = list(_index_rows())
    for q in args.query:
        for r in search(q, limit=args.limit, qty=args.qty, rows=rows):
            print(f"{q:24s} {r['lcsc']:9s} {r['mpn'][:28]:28s} stock {r['stock']!s:>8s}  ${r['unit_price_usd']}  {r['description'][:60]}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
