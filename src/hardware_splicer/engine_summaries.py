"""One-line summaries for the engine tools, in each tool's own terms.

The engine tools (``sdk_tools``) return their SDK payloads unchanged, and the toolbelt used to label them all alike
("18 found"). Each formatter here reads fields the payload actually carries and says what the tool found: counts by
kind, the named item, the open blocker. A formatter returns None when the payload lacks the fields it needs (an
error payload, an unfamiliar shape), and the caller then falls back to the generic line. Nothing here computes a
verdict: a gate or flag is reported as the payload states it, never upgraded, and simulated bench readings are named
as simulated.
"""
from __future__ import annotations

from collections import Counter
from typing import Any, Callable

_MAX_NAMES = 4


def _names(items: list[Any], limit: int = _MAX_NAMES) -> str:
    shown = [str(i) for i in items[:limit]]
    more = len(items) - len(shown)
    return ", ".join(shown) + (f" and {more} more" if more > 0 else "")


def _yn(value: Any) -> str:
    return "yes" if value else "no"


def _sdk_info(p: dict[str, Any]) -> str | None:
    strengths, not_yet = p.get("strengths"), p.get("not_yet")
    if not isinstance(strengths, list) or not isinstance(not_yet, list):
        return None
    ver = f" {p['package_version']}" if p.get("package_version") else ""
    return f"engine capability card{ver}: {len(strengths)} stated strengths, {len(not_yet)} stated gaps"


def _engine_doctor(p: dict[str, Any]) -> str | None:
    deps = p.get("dependencies")
    if not isinstance(deps, dict):
        return None
    missing = sorted(k for k, v in deps.items() if not v)
    state = f"headless ready: {_yn(p.get('headless_ready'))}, fab export ready: {_yn(p.get('fab_export_ready'))}"
    return f"{state}; " + (f"missing {_names(missing)}" if missing else f"all {len(deps)} dependencies present")


def _catalog_builds(p: dict[str, Any]) -> str | None:
    ids = p.get("build_ids")
    if not isinstance(ids, list):
        return None
    return f"{len(ids)} catalog builds: {_names(ids)}"


def _modules_catalog(p: dict[str, Any]) -> str | None:
    mods = p.get("modules")
    if not isinstance(mods, list):
        return None
    kinds = Counter(str(m.get("category") or "other") for m in mods if isinstance(m, dict))
    top = ", ".join(f"{n} {k}" for k, n in kinds.most_common(4))
    return f"{len(mods)} modules: {top}" + (f" and {len(kinds) - 4} more kinds" if len(kinds) > 4 else "")


def _suggest_modules(p: dict[str, Any]) -> str | None:
    ids = p.get("module_ids")
    if not isinstance(ids, list):
        return None
    hints = p.get("hints") if isinstance(p.get("hints"), list) else []
    tail = f"; {len(hints)} hints" if hints else ""
    return (f"{len(ids)} starter modules: {_names(ids)}{tail}" if ids else "no starter modules matched the goal" + tail)


def _resolved_rows(rows: Any) -> tuple[int, list[str]] | None:
    if not isinstance(rows, list):
        return None
    done = sum(1 for r in rows if isinstance(r, dict) and r.get("module_id"))
    open_names = [str(r.get("part_name") or r.get("part_index")) for r in rows if isinstance(r, dict) and not r.get("module_id")]
    return done, open_names


def _resolve_parts(p: dict[str, Any]) -> str | None:
    res = _resolved_rows(p.get("resolved_modules"))
    if res is None:
        return None
    done, open_names = res
    out = f"{done} of {done + len(open_names)} inventory rows resolved to modules"
    if open_names:
        out += f" (unresolved: {_names(open_names)})"
    if p.get("power_topology"):
        out += f"; power topology {p['power_topology']}"
    return out


def _clarify(p: dict[str, Any]) -> str | None:
    qs = p.get("questions")
    if not isinstance(qs, list):
        return None
    if not p.get("needs_clarification") and not qs:
        return "intent is specific enough, no clarifying questions"
    ids = [str(q.get("id")) for q in qs if isinstance(q, dict) and q.get("id")]
    return f"{len(qs)} clarifying questions before planning" + (f": {_names(ids)}" if ids else "")


def _vision_capabilities(p: dict[str, Any]) -> str | None:
    hs = p.get("hardware_splicer")
    if not isinstance(hs, dict) or not isinstance(hs.get("sdk_entrypoints"), list):
        return None
    ca = p.get("circuit_ai") if isinstance(p.get("circuit_ai"), dict) else {}
    endpoints = ca.get("api_endpoints") if isinstance(ca.get("api_endpoints"), list) else []
    return f"vision map: {len(hs['sdk_entrypoints'])} SDK entry points, {len(endpoints)} Circuit-AI API endpoints"


def _drc(p: dict[str, Any]) -> str:
    errs, warns = p.get("kicad_drc_errors"), p.get("kicad_drc_warnings")
    if errs is None and warns is None:
        return ""
    return f"KiCad DRC {errs if errs is not None else '?'} errors, {warns if warns is not None else '?'} warnings"


def _design_quality(p: dict[str, Any]) -> str | None:
    if "build_ready" not in p and "drc_pass" not in p:
        return None
    parts = [f"build {p['build_id']}" if p.get("build_id") else "", f"build ready: {_yn(p.get('build_ready'))}",
             f"fabrication ready: {_yn(p.get('fabrication_ready'))}", _drc(p)]
    if p.get("copper_tier"):
        parts.append(f"copper {p['copper_tier']}")
    if isinstance(p.get("violations"), list) and p["violations"]:
        parts.append(f"{len(p['violations'])} violations listed")
    return "; ".join(x for x in parts if x)


def _verify_engine(p: dict[str, Any]) -> str | None:
    if "verified" not in p or "total" not in p:
        return None
    rows = [r for r in p.get("rows") or [] if isinstance(r, dict)]
    bad = [str(r.get("build_id")) for r in rows if not r.get("ok")]
    out = f"{p['verified']} of {p['total']} builds verified"
    out += f"; failed: {_names(bad)}" if bad else ""
    errs = sum(int(r.get("kicad_drc_errors") or 0) for r in rows)
    if rows:
        out += f"; {errs} KiCad DRC errors across them"
    return out


def _bench_state(p: dict[str, Any]) -> str | None:
    if "readiness" not in p:
        return None
    out = f"bench {p['readiness']}"
    if "gate_count" in p:
        out += f": {p.get('closed_gate_count', 0)} of {p['gate_count']} gates closed, {p.get('critical_open_count', 0)} critical open"
    out += f"; power-on authorized: {_yn(p.get('power_on_authorized'))}"
    return out


def _capture_template(p: dict[str, Any]) -> str | None:
    t = p.get("template")
    if not isinstance(t, dict) or "open_measurement_count" not in t:
        return None
    return (f"bench capture template: {t['open_measurement_count']} measurements and "
            f"{t.get('open_contract_action_count', 0)} contract actions open")


def _render_package(p: dict[str, Any]) -> str | None:
    g = p.get("gates")
    if not isinstance(g, dict) or not g.get("verdict"):
        return None
    blockers = g.get("blockers") if isinstance(g.get("blockers"), list) else []
    out = f"project package {g['verdict']}"
    if blockers:
        out += f", blocked by {_names(blockers, 3)}"
    arts = p.get("artifacts")
    if isinstance(arts, dict):
        out += f"; {len(arts)} artifacts written"
    return out


FORMATTERS: dict[str, Callable[[dict[str, Any]], str | None]] = {
    "hs_sdk_info": _sdk_info,
    "hs_engine_doctor": _engine_doctor,
    "hs_list_catalog_builds": _catalog_builds,
    "hs_modules_catalog": _modules_catalog,
    "hs_suggest_modules": _suggest_modules,
    "hs_resolve_parts": _resolve_parts,
    "hs_clarify_hardware_intent": _clarify,
    "hs_vision_capabilities": _vision_capabilities,
    "hs_design_quality": _design_quality,
    "hs_verify_engine": _verify_engine,
    "hs_splice_bench_status": _bench_state,
    "hs_splice_bench_submit": _bench_state,
    "hs_splice_bench_capture_template": _capture_template,
    "hs_render_project_package": _render_package,
    # hs_inspect_fab already returns a specific "summary" line of its own, which the generic path keeps.
}


def summarize(name: str, payload: Any) -> str | None:
    """The tool-specific summary line, or None when there is no formatter or the payload does not fit it."""
    fn = FORMATTERS.get(name)
    if fn is None or not isinstance(payload, dict):
        return None
    try:
        text = fn(payload)
    except (TypeError, ValueError, AttributeError, KeyError):
        return None
    return text[:300] if text else None
