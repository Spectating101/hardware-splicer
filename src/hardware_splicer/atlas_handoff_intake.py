"""Fail-closed intake adapter for Cite-Refinery Atlas capability-lead handoff packets.

Verifies ``cite-refinery.atlas-lead-handoff.v1`` packets (contract ID, schema version,
canonical SHA-256 digest, non-promotion authority invariants, completion gate, and
freshness) and cross-references incoming candidate tools against HS's ``external_tools``
registry.

Authority invariant (docs/INTEGRATION_STACK.md):
Importing or inspecting an Atlas handoff packet never promotes an engineering claim,
never establishes an electrical contract, and never authorizes fabrication or power-on.

    PYTHONPATH=src python -m hardware_splicer.atlas_handoff_intake <packet.json> [--json]
"""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import hashlib
import json
import re
from pathlib import Path
from typing import Any

from . import external_tools

HANDOFF_CONTRACT_ID = "cite-refinery.atlas-lead-handoff.v1"
HANDOFF_SCHEMA_VERSION = "1.0"


def canonical_packet_digest(packet: dict[str, Any]) -> str:
    """Compute canonical SHA-256 digest over the packet excluding ``packet_sha256``."""
    body = {k: v for k, v in packet.items() if k != "packet_sha256"}
    raw = json.dumps(body, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


def _normalize_repo_slug(ref: str | None) -> str:
    s = str(ref or "").strip().lower()
    if not s:
        return ""
    if s.startswith("github:"):
        return s.split(":", 1)[1].strip("/")
    m = re.match(r"^https?://(?:www\.)?github\.com/([^/?#]+/[^/?#]+?)(?:\.git)?/?$", s)
    if m:
        return m.group(1).strip("/")
    return s


def _registry_by_slug(reg_tools: list[dict[str, Any]] | None = None) -> dict[str, dict[str, Any]]:
    items = reg_tools if reg_tools is not None else external_tools.tools()
    by_slug: dict[str, dict[str, Any]] = {}
    for item in items:
        slug = _normalize_repo_slug(item.get("source"))
        if slug:
            by_slug[slug] = item
        for alias in (item.get("aliases") or []):
            a_slug = _normalize_repo_slug(alias)
            if a_slug:
                by_slug[a_slug] = item
    return by_slug


def ingest_atlas_handoff(
    packet: dict[str, Any],
    *,
    expected_target: str | None = "Hardware-Splicer",
    max_age_days: float = 7.0,
    allow_stale: bool = False,
    registry_tools: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Verify a Cite-Refinery handoff packet fail-closed and diff leads against HS's tool registry."""
    errors: list[str] = []
    warnings: list[str] = []

    boundary = {
        "authority": "reference_only_candidate_lead",
        "promotes_electrical_contract": False,
        "authorizes_fabrication": False,
        "authorizes_power_on": False,
    }

    if not isinstance(packet, dict):
        return {
            "ok": False,
            **boundary,
            "errors": ["packet must be a JSON object"],
            "warnings": [],
        }

    if packet.get("contract_id") != HANDOFF_CONTRACT_ID:
        errors.append(f"unexpected contract_id: {packet.get('contract_id')!r}")
    if packet.get("schema_version") != HANDOFF_SCHEMA_VERSION:
        errors.append(f"unexpected schema_version: {packet.get('schema_version')!r}")

    if expected_target:
        got_target = str(packet.get("target_project") or "").strip()
        if got_target.lower() != expected_target.strip().lower():
            errors.append(f"target_project mismatch: got {got_target!r}, expected {expected_target!r}")

    if packet.get("authority") != "candidate_lead_only":
        errors.append(f"authority invariant violated: {packet.get('authority')!r}")
    if packet.get("promotes_engineering_or_truth_claim") is not False:
        errors.append("authority invariant violated: promotes_engineering_or_truth_claim must be False")
    if packet.get("evidence_tier") != "source_supported_candidate":
        errors.append(f"unexpected evidence_tier: {packet.get('evidence_tier')!r}")

    claimed_sha = packet.get("packet_sha256")
    computed_sha = canonical_packet_digest(packet)
    if not isinstance(claimed_sha, str) or claimed_sha != computed_sha:
        errors.append("digest_mismatch: packet_sha256 does not match canonical payload")

    gate = packet.get("completion_gate") if isinstance(packet.get("completion_gate"), dict) else {}
    gate_status = gate.get("gate_status")
    if gate_status in ("missing_atlas", "empty_leads"):
        errors.append(f"gate_blocked: {gate_status}")
    elif gate_status == "stale_atlas":
        if allow_stale:
            warnings.append("stale_atlas accepted under allow_stale=True")
        else:
            errors.append("gate_blocked: stale_atlas")
    elif gate_status != "ready":
        errors.append(f"invalid gate_status: {gate_status!r}")

    src_id = packet.get("source_identity") if isinstance(packet.get("source_identity"), dict) else {}
    gen_at = src_id.get("atlas_view_generated_at")
    if isinstance(gen_at, str) and gen_at and max_age_days > 0:
        try:
            dt = datetime.fromisoformat(gen_at.replace("Z", "+00:00"))
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=timezone.utc)
            age_d = (datetime.now(timezone.utc) - dt).total_seconds() / 86400.0
            if age_d > float(max_age_days):
                if allow_stale:
                    warnings.append(f"source atlas view is {round(age_d, 2)}d old (> {max_age_days}d)")
                else:
                    errors.append(f"stale_source: atlas view is {round(age_d, 2)}d old (> {max_age_days}d)")
        except ValueError:
            errors.append("invalid atlas_view_generated_at timestamp")

    leads = packet.get("candidate_leads") if isinstance(packet.get("candidate_leads"), dict) else {}
    raw_tools = leads.get("tools") if isinstance(leads.get("tools"), list) else []
    raw_chains = leads.get("chains") if isinstance(leads.get("chains"), list) else []
    raw_lines = leads.get("best_lines") if isinstance(leads.get("best_lines"), list) else []
    if not (raw_tools or raw_chains or raw_lines):
        errors.append("empty_candidate_leads: packet contains no tools, chains, or best_lines")

    if errors:
        return {
            "ok": False,
            **boundary,
            "contract_id": packet.get("contract_id"),
            "target_project": packet.get("target_project"),
            "packet_sha256": claimed_sha,
            "errors": errors,
            "warnings": warnings,
        }

    reg_map = _registry_by_slug(registry_tools)

    seen_slugs: dict[str, dict[str, Any]] = {}
    for t in raw_tools:
        if not isinstance(t, dict):
            continue
        slug = _normalize_repo_slug(t.get("catalog_id"))
        if slug and slug not in seen_slugs:
            seen_slugs[slug] = {
                "catalog_id": t.get("catalog_id"),
                "slug": slug,
                "purpose": t.get("purpose"),
                "inputs": t.get("inputs") or [],
                "outputs": t.get("outputs") or [],
                "limits": t.get("limits"),
                "origin": "tool_lead",
            }
    for ch in raw_chains:
        if not isinstance(ch, dict):
            continue
        for p in (ch.get("products") or []):
            if not isinstance(p, dict):
                continue
            slug = _normalize_repo_slug(p.get("catalog_id"))
            if slug and slug not in seen_slugs:
                seen_slugs[slug] = {
                    "catalog_id": p.get("catalog_id"),
                    "slug": slug,
                    "purpose": p.get("purpose"),
                    "inputs": [],
                    "outputs": [],
                    "limits": None,
                    "origin": "chain_product",
                }

    already_integrated: list[dict[str, Any]] = []
    known_candidates: list[dict[str, Any]] = []
    new_untested_leads: list[dict[str, Any]] = []

    for slug, info in seen_slugs.items():
        reg = reg_map.get(slug)
        if reg is not None:
            status = str(reg.get("status") or "").lower()
            entry = {
                **info,
                "hs_name": reg.get("name"),
                "hs_role": reg.get("role"),
                "hs_status": status,
                "hs_licence": reg.get("licence"),
                "hs_measured": reg.get("measured"),
                "hs_record": reg.get("record"),
            }
            if status == "integrated":
                already_integrated.append(entry)
            else:
                known_candidates.append(entry)
        else:
            new_untested_leads.append({
                **info,
                "hs_status": "untracked",
                "required_before_reliance": [
                    "verify upstream licence (copyleft vs permissive)",
                    "run isolated benchmark on an HS reference board or fixture",
                ],
            })

    return {
        "ok": True,
        **boundary,
        "contract_id": HANDOFF_CONTRACT_ID,
        "target_project": packet.get("target_project"),
        "packet_sha256": computed_sha,
        "source_identity": src_id,
        "summary": {
            "already_integrated": len(already_integrated),
            "known_candidates": len(known_candidates),
            "new_untested_leads": len(new_untested_leads),
            "chains_received": len(raw_chains),
            "deliverable_lines_received": len(raw_lines),
        },
        "already_integrated": already_integrated,
        "known_candidates": known_candidates,
        "new_untested_leads": new_untested_leads,
        "chains": raw_chains,
        "deliverable_lines": raw_lines,
        "academic_hazards": leads.get("academic_hazards") or [],
        "practical_gaps": leads.get("practical_gaps") or [],
        "errors": [],
        "warnings": warnings,
    }


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Verify and diff a Cite-Refinery Atlas handoff packet against HS's tool registry.")
    ap.add_argument("packet_json", type=Path, help="Path to cite-refinery.atlas-lead-handoff.v1 JSON file")
    ap.add_argument("--target", default="Hardware-Splicer", help="Expected target_project (empty disables check)")
    ap.add_argument("--max-age-days", type=float, default=7.0)
    ap.add_argument("--allow-stale", action="store_true")
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args(argv)

    raw = json.loads(args.packet_json.read_text(encoding="utf-8"))
    res = ingest_atlas_handoff(
        raw,
        expected_target=args.target or None,
        max_age_days=args.max_age_days,
        allow_stale=args.allow_stale,
    )
    if args.json:
        print(json.dumps(res, indent=2, ensure_ascii=False))
    elif not res["ok"]:
        print(f"REJECTED ({res.get('target_project')}):")
        for err in res["errors"]:
            print(f"  ERROR: {err}")
    else:
        s = res["summary"]
        print(
            f"ACCEPTED [{res['authority']}] sha256={res['packet_sha256'][:16]}... | "
            f"integrated={s['already_integrated']} known_candidate={s['known_candidates']} new_lead={s['new_untested_leads']}"
        )
        for item in res["already_integrated"]:
            print(f"  [integrated] {item['slug']} ({item['hs_role']}): {item['hs_measured']}")
        for item in res["known_candidates"]:
            print(f"  [candidate ] {item['slug']} ({item['hs_role']}): {item['hs_status']}")
        for item in res["new_untested_leads"]:
            print(f"  [new lead  ] {item['slug']}: {str(item.get('purpose') or '')[:100]}")
    return 0 if res["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
