"""Audit industrial BOMs and Design-Loop PCBs against distributor pricing, stock, and lifecycle data.

For industrial machine/PLC jobs (NTD), checks each BOM line against the source-cited distributor reference ledger
(``data/industrial_parts_market.json``) and compares identical part numbers quoted across sibling jobs to surface
obsolete/EOL components, price drift, and cross-job pricing spreads.

For Design-Loop PCBs (USD), checks grouped board parts against the cached or fetched JLCPCB/LCSC catalogue
(``jlcparts_lookup``) for real stock counts and unit prices.

Nothing here guesses missing distributor quotes or promotes simulation checks into physical proof.
"""
from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any, Callable

from . import bench_jobs, jlcparts_lookup
from .state_paths import repo_root

SCHEMA = "hardware_splicer.bom_pricing_audit.v1"
MARKET_PATH = Path(__file__).resolve().parent / "data" / "industrial_parts_market.json"

_IMPERIAL = ("01005", "0201", "0402", "0603", "0805", "1206", "1210", "1812", "2010", "2512")
_SKIP_REFS = re.compile(r"^(TP|FID|H|MH|NT)\d*$", re.I)


def load_industrial_market(path: Path | None = None) -> dict[str, Any]:
    target = path or MARKET_PATH
    return json.loads(target.read_text(encoding="utf-8"))


def _norm_mpn(text: Any) -> str:
    return re.sub(r"[^A-Z0-9]", "", str(text or "").upper())


def _canonical_pn(line: dict[str, Any]) -> str:
    raw = str(line.get("part_number") or "").strip()
    desc = str(line.get("part") or "").strip()
    if not raw or re.search(r"\b(set|lot|kit|bundle|assorted)\b", f"{raw} {desc}", re.I):
        return ""
    stripped = re.sub(r"\(.*?\)", " ", raw).strip()
    token = stripped.split()[0] if stripped else raw
    norm = _norm_mpn(token)
    return norm if len(norm) >= 5 else ""


def _match_market_entry(line: dict[str, Any], entries: list[dict[str, Any]]) -> dict[str, Any] | None:
    pn_text = str(line.get("part_number") or "").strip()
    desc_text = str(line.get("part") or "").strip()
    maker_text = str(line.get("maker") or "").strip()
    pn_norm = _norm_mpn(pn_text)
    hay_norm = _norm_mpn(f"{pn_text} {desc_text} {maker_text}")

    for entry in entries:
        aliases = [entry.get("part_number", ""), *(entry.get("aliases") or [])]
        for alias in aliases:
            a_str = str(alias or "").strip()
            a_norm = _norm_mpn(a_str)
            if not a_norm:
                continue
            # Match exact/contained in part_number, or explicit MPNs (>= 6 alnum chars or containing letters+digits) in part text
            if pn_norm and (a_norm == pn_norm or a_norm in pn_norm):
                return entry
            if not pn_norm and (re.search(r"[A-Za-z]", a_str) and len(a_norm) >= 5) and a_norm in hay_norm:
                return entry
    return None


def _all_job_boms(root: Path | None = None) -> dict[str, list[dict[str, Any]]]:
    base = (root or repo_root()) / bench_jobs.JOBS_DIR
    out: dict[str, list[dict[str, Any]]] = {}
    if not base.is_dir():
        return out
    for d in sorted(base.iterdir()):
        mj = d / "design" / "machine.json"
        if not d.is_dir() or not mj.is_file():
            continue
        try:
            data = json.loads(mj.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        if isinstance(data.get("bom"), list):
            out[d.name] = data["bom"]
    return out


def audit_industrial_bom(
    bom: list[dict[str, Any]],
    *,
    job_name: str = "",
    peer_boms: dict[str, list[dict[str, Any]]] | None = None,
    market: dict[str, Any] | None = None,
) -> dict[str, Any]:
    mkt = market or load_industrial_market()
    entries = mkt.get("parts") or []

    # Build peer price lookup for cross-job consistency checks
    peer_prices: dict[str, list[tuple[str, float]]] = {}
    for pj_name, pj_bom in (peer_boms or {}).items():
        if pj_name == job_name:
            continue
        for pline in pj_bom or []:
            cpn = _canonical_pn(pline)
            up = pline.get("unit_price_ntd")
            if cpn and isinstance(up, (int, float)) and up > 0:
                peer_prices.setdefault(cpn, []).append((pj_name, float(up)))

    line_reports: list[dict[str, Any]] = []
    lifecycle_warnings: list[dict[str, Any]] = []
    price_drifts: list[dict[str, Any]] = []
    cross_job_spreads: list[dict[str, Any]] = []
    seen_spreads: set[tuple[str, str]] = set()

    designer_parts_ntd = 0.0
    adjusted_parts_ntd = 0.0
    priced_designer_value_ntd = 0.0
    matched_count = 0
    priced_count = 0

    for idx, raw_line in enumerate(bom or []):
        line = raw_line if isinstance(raw_line, dict) else {}
        qty = float(line.get("qty") or 1)
        up_raw = line.get("unit_price_ntd")
        unit_ntd = float(up_raw) if isinstance(up_raw, (int, float)) else 0.0
        line_ext = qty * unit_ntd
        designer_parts_ntd += line_ext

        entry = _match_market_entry(line, entries)
        adjusted_unit = unit_ntd
        price_status = "designer_estimate"
        delta_pct = None
        lifecycle_status = "unchecked"

        if entry is not None:
            matched_count += 1
            lifecycle_status = str(entry.get("lifecycle") or "active")
            if lifecycle_status in ("obsolete", "nrnd", "mixed_distributor_status"):
                lifecycle_warnings.append({
                    "index": idx,
                    "part_number": entry.get("part_number") or line.get("part_number"),
                    "part": line.get("part"),
                    "lifecycle": lifecycle_status,
                    "distributor": entry.get("distributor"),
                    "note": entry.get("lifecycle_note"),
                    "source_url": entry.get("source_url"),
                })

            obs_est = entry.get("price_ntd_est")
            obs_range = entry.get("price_range_ntd")
            if isinstance(obs_est, (int, float)) and obs_est > 0 and unit_ntd > 0:
                priced_count += 1
                priced_designer_value_ntd += line_ext
                delta_pct = round((float(obs_est) - unit_ntd) / unit_ntd * 100.0, 1)

                in_band = False
                if isinstance(obs_range, list) and len(obs_range) == 2:
                    lo, hi = float(obs_range[0]), float(obs_range[1])
                    in_band = (lo * 0.85) <= unit_ntd <= (hi * 1.15)
                    if in_band:
                        adjusted_unit = unit_ntd
                    elif abs(delta_pct) >= 25.0:
                        adjusted_unit = float(obs_est)
                elif abs(delta_pct) >= 25.0:
                    adjusted_unit = float(obs_est)

                if in_band or abs(delta_pct) < 25.0:
                    price_status = "within_band"
                else:
                    price_status = "price_drift"
                    price_drifts.append({
                        "index": idx,
                        "part_number": entry.get("part_number") or line.get("part_number"),
                        "part": line.get("part"),
                        "designer_unit_ntd": round(unit_ntd, 1),
                        "observed_unit_ntd": round(float(obs_est), 1),
                        "delta_pct": delta_pct,
                        "observed_price_native": entry.get("observed_price_native"),
                        "distributor": entry.get("distributor"),
                    })
            else:
                price_status = "catalog_active_only"
        adjusted_parts_ntd += qty * adjusted_unit

        cpn = _canonical_pn(line)
        if cpn and unit_ntd > 0 and cpn in peer_prices:
            for pj_name, pj_price in peer_prices[cpn]:
                lo_p = min(unit_ntd, pj_price)
                hi_p = max(unit_ntd, pj_price)
                spread_pct = round((hi_p - lo_p) / lo_p * 100.0, 1) if lo_p > 0 else 0.0
                if spread_pct >= 20.0 and (cpn, pj_name) not in seen_spreads:
                    seen_spreads.add((cpn, pj_name))
                    cross_job_spreads.append({
                        "index": idx,
                        "part_number": line.get("part_number") or cpn,
                        "this_unit_ntd": round(unit_ntd, 1),
                        "peer_job": pj_name,
                        "peer_unit_ntd": round(pj_price, 1),
                        "spread_pct": spread_pct,
                    })

        line_reports.append({
            "index": idx,
            "part_number": line.get("part_number") or "",
            "matched_part": entry.get("part_number") if entry else None,
            "lifecycle": lifecycle_status,
            "lifecycle_note": entry.get("lifecycle_note") if entry else None,
            "price_status": price_status,
            "designer_unit_ntd": round(unit_ntd, 1) if unit_ntd > 0 else None,
            "observed_unit_ntd": entry.get("price_ntd_est") if entry else None,
            "observed_price_native": entry.get("observed_price_native") if entry else None,
            "delta_pct": delta_pct,
            "distributor": entry.get("distributor") if entry else None,
            "distributor_sku": entry.get("distributor_sku") if entry else None,
            "source_url": entry.get("source_url") if entry else None,
        })

    share_pct = round((priced_designer_value_ntd / designer_parts_ntd) * 100.0, 1) if designer_parts_ntd > 0 else 0.0
    return {
        "schema": SCHEMA,
        "kind": "industrial_bom",
        "job": job_name or None,
        "as_of": mkt.get("as_of"),
        "summary": {
            "total_lines": len(line_reports),
            "matched_lines": matched_count,
            "priced_lines": priced_count,
            "lifecycle_alerts": len(lifecycle_warnings),
            "price_drift_count": len(price_drifts),
            "cross_job_spread_count": len(cross_job_spreads),
            "designer_parts_ntd": round(designer_parts_ntd),
            "adjusted_parts_ntd": round(adjusted_parts_ntd),
            "priced_value_share_pct": share_pct,
        },
        "lifecycle_warnings": lifecycle_warnings,
        "price_drifts": price_drifts,
        "cross_job_spreads": cross_job_spreads,
        "lines": line_reports,
        "claim_boundary": (
            "Spot-checks designer estimates against a source-cited distributor snapshot and sibling job quotes. "
            "Unmatched mechanical/custom lines remain designer estimates; obtain live Taiwan distributor quotes before ordering."
        ),
    }


def audit_job_by_name(name: str, root: Path | None = None) -> dict[str, Any]:
    resolved_root = root or repo_root()
    boms = _all_job_boms(resolved_root)
    if name not in boms:
        # Ensure valid job directory exists even if bom is empty
        jobs = {j["name"] for j in bench_jobs.jobs(resolved_root)["jobs"]}
        if name not in jobs:
            raise KeyError(name)
        bom: list[dict[str, Any]] = []
    else:
        bom = boms[name]
    return audit_industrial_bom(bom, job_name=name, peer_boms=boms)


def _cached_jlcparts_fetcher(allow_network: bool = False) -> tuple[Callable[[dict[str, Any], int], dict[str, Any] | None], str | None] | tuple[None, None]:
    idx_path = jlcparts_lookup.cache_dir() / "part-index.json"
    if not idx_path.is_file() and not allow_network:
        return None, None
    index = jlcparts_lookup.part_index()
    by_code = {code: index["shards"][n] for code, n in index["codes"].items()}

    def _lookup_norm(key: str, qty: int, match_label: str) -> dict[str, Any] | None:
        hit = index["parts"].get(key)
        if not hit:
            return None
        code, shard_n = hit[0], hit[1]
        row = jlcparts_lookup._shard_rows(index["shards"][shard_n]).get(code)
        if not row:
            return None
        return {
            "lcsc": row[0],
            "mpn": row[1],
            "description": row[3],
            "datasheet": row[4],
            "stock": row[9] if len(row) > 9 else None,
            "unit_usd": jlcparts_lookup.unit_price(row[5] or [], qty),
            "match": match_label,
        }

    def fetch(part_group: dict[str, Any], qty: int) -> dict[str, Any] | None:
        lcsc = str(part_group.get("lcsc") or "").strip().upper()
        if lcsc and lcsc in by_code:
            row = jlcparts_lookup._shard_rows(by_code[lcsc]).get(lcsc)
            if row:
                return {
                    "lcsc": row[0],
                    "mpn": row[1],
                    "description": row[3],
                    "datasheet": row[4],
                    "stock": row[9] if len(row) > 9 else None,
                    "unit_usd": jlcparts_lookup.unit_price(row[5] or [], qty),
                    "match": "lcsc_code",
                }

        for field, label in ((part_group.get("mpn"), "exact_mpn"), (part_group.get("value"), "value_mpn")):
            key = _norm_mpn(field)
            if len(key) < 4:
                continue
            res = _lookup_norm(key, qty, label)
            if res is not None:
                return res
            # Strip common tape-and-reel trailing suffixes only after exact miss
            for suf in ("TR", "T", "R", "CT"):
                if len(key) > 6 and key.endswith(suf):
                    res = _lookup_norm(key[: -len(suf)], qty, f"{label}_base")
                    if res is not None:
                        return res
        return None

    return fetch, index.get("created")


def audit_design_board_bom(
    design_spec: dict[str, Any],
    *,
    boards: int = 1,
    allow_network: bool = False,
    fetcher: Callable[[dict[str, Any], int], dict[str, Any] | None] | None = None,
    prices_as_of: str | None = None,
) -> dict[str, Any]:
    parts = [p for p in (design_spec.get("parts") or []) if isinstance(p, dict) and not _SKIP_REFS.match(str(p.get("ref") or ""))]
    grouped: dict[tuple[str, str, str, str], dict[str, Any]] = {}
    for p in parts:
        ref = str(p.get("ref") or "")
        value = str(p.get("value") or "")
        mpn = str(p.get("mpn") or "")
        lcsc = str(p.get("lcsc") or "")
        footprint = str(p.get("footprint") or "")
        key = (lcsc, mpn, value, footprint)
        g = grouped.setdefault(key, {
            "refs": [],
            "lcsc": lcsc,
            "mpn": mpn,
            "value": value,
            "footprint": footprint,
        })
        g["refs"].append(ref)

    as_of = prices_as_of
    if fetcher is None:
        loaded_fetch, cached_date = _cached_jlcparts_fetcher(allow_network=allow_network)
        if loaded_fetch is None:
            return {
                "schema": SCHEMA,
                "kind": "pcb_bom",
                "board": design_spec.get("name") or design_spec.get("title") or "board",
                "status": "cache_unavailable",
                "boards": boards,
                "prices_as_of": None,
                "source": jlcparts_lookup.SOURCE,
                "summary": {
                    "total_groups": len(grouped),
                    "total_parts": len(parts),
                    "matched_groups": 0,
                    "unmatched_groups": len(grouped),
                    "out_of_stock_groups": 0,
                    "matched_parts_usd": None,
                    "per_board_usd": None,
                },
                "lines": [],
                "unmatched": list(grouped.values()),
                "claim_boundary": (
                    "Local JLCPCB/LCSC catalogue cache is not present on this machine yet. "
                    "Run jlcparts_lookup or export with network enabled to fetch unit pricing and stock."
                ),
            }
        fetcher = loaded_fetch
        as_of = as_of or cached_date

    lines: list[dict[str, Any]] = []
    unmatched: list[dict[str, Any]] = []
    total_usd = 0.0
    out_of_stock = 0

    for g in grouped.values():
        qty = len(g["refs"]) * max(1, int(boards))
        rec = fetcher(g, qty)
        if not rec or rec.get("unit_usd") is None:
            unmatched.append(g)
            continue
        unit_usd = float(rec["unit_usd"])
        ext_usd = round(unit_usd * qty, 4)
        total_usd += ext_usd
        stock = rec.get("stock")
        if stock == 0:
            out_of_stock += 1
        lines.append({
            "refs": g["refs"],
            "value": g["value"],
            "footprint": g["footprint"],
            "qty": qty,
            "lcsc": rec.get("lcsc"),
            "mpn": rec.get("mpn"),
            "stock": stock,
            "match": rec.get("match") or "exact_mpn",
            "unit_usd": unit_usd,
            "extended_usd": ext_usd,
            "description": str(rec.get("description") or "")[:120],
        })

    lines.sort(key=lambda r: -(r.get("extended_usd") or 0))
    return {
        "schema": SCHEMA,
        "kind": "pcb_bom",
        "board": design_spec.get("name") or design_spec.get("title") or "board",
        "status": "ok",
        "boards": max(1, int(boards)),
        "prices_as_of": as_of,
        "source": jlcparts_lookup.SOURCE,
        "summary": {
            "total_groups": len(grouped),
            "total_parts": len(parts),
            "matched_groups": len(lines),
            "unmatched_groups": len(unmatched),
            "out_of_stock_groups": out_of_stock,
            "matched_parts_usd": round(total_usd, 2),
            "per_board_usd": round(total_usd / max(1, int(boards)), 2),
        },
        "lines": lines,
        "unmatched": unmatched,
        "claim_boundary": (
            "JLCPCB/LCSC unit prices cover matched electronic parts only: excludes unmatched passives/connectors, "
            "PCB fabrication, SMT assembly, feeders, shipping, and tax."
        ),
    }
