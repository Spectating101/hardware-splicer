"""S3 splice bench — evidence gate sessions for donor splices (agent-first, no UI required)."""

from __future__ import annotations
import json
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Mapping, MutableMapping, Sequence

SCHEMA_VERSION = "hardware_splicer.splice_bench.v1"
SESSION_FILE = "SPLICE_BENCH_SESSION.json"

_CRITICAL_PATTERNS = (
    "polarity", "ground", "voltage", "current", "short", "continuity",
    "do not connect", "input polarity", "rail voltage", "battery", "mains", "hazard",
)
_NUMERIC_EVIDENCE_GATE_TYPES = {
    "voltage",
    "current",
    "psu_ramp",
}


# A gate that only an invented reading has gone through. It is not closed: it still has to be measured, and it holds back the power like an open one.
REHEARSED = "rehearsed"
_INVENTED_METHODS = {"bench_loop_simulator": "simulated", "public_web_dmm_photo": "read from a picture of another board"}


def not_measured(reading: Mapping[str, Any] | None) -> str:
    """Why a reading says nothing about the board in hand, or "" for one that may be a measurement."""
    row = reading or {}
    if row.get("not_measured"):
        return str(row["not_measured"])
    if row.get("simulated") is True or str(row.get("instrument_id") or "").startswith("sim_"):
        return "simulated"
    if row.get("not_this_board") or row.get("public_web_evidence"):
        return "read from a picture of another board"
    return _INVENTED_METHODS.get(str(row.get("method") or ""), "")


def _closed(gate: Mapping[str, Any]) -> bool:
    return str(gate.get("status") or "open") == "closed" and not not_measured(gate.get("measurement"))


def _settle(gates: Sequence[MutableMapping[str, Any]]) -> None:
    """Sessions written before 24 December 2026 closed gates on simulated readings; those are open again."""
    for gate in gates:
        if str(gate.get("status") or "") == "closed" and not _closed(gate):
            gate["status"] = REHEARSED
            gate["closed_at"] = None


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _slug(text: str, *, limit: int = 48) -> str:
    safe = re.sub(r"[^a-z0-9]+", "_", str(text or "").lower()).strip("_")
    return (safe[:limit] or "gate")


def _read_json(path: Path) -> Dict[str, Any]:
    if not path.is_file():
        return {}
    data = json.loads(path.read_text(encoding="utf-8"))
    return data if isinstance(data, dict) else {}


def _gate(
    *,
    gate_id: str,
    source: str,
    prompt: str,
    stage: str = "before_power_on",
    block_id: str = "",
    board_id: str = "",
    gate_type: str = "",
    critical: bool | None = None,
) -> Dict[str, Any]:
    text = f"{prompt} {gate_type}".lower()
    if critical is None:
        critical = any(token in text for token in _CRITICAL_PATTERNS) or stage == "before_power_on"
    return {
        "gate_id": gate_id,
        "source": source,
        "prompt": prompt,
        "stage": stage,
        "critical": critical,
        "block_id": block_id,
        "board_id": board_id,
        "gate_type": gate_type,
        "status": "open",
        "measurement": None,
        "closed_at": None,
        "notes": [],
    }


def _gates_from_splice_plan(splice_package: Mapping[str, Any]) -> List[Dict[str, Any]]:
    splice_plan = splice_package.get("splice_plan") if isinstance(splice_package.get("splice_plan"), dict) else {}
    gates: List[Dict[str, Any]] = []
    for index, prompt in enumerate(splice_plan.get("required_measurements") or []):
        if not str(prompt).strip():
            continue
        gates.append(_gate(gate_id=f"sp_measure_{index + 1}", source="splice_plan", prompt=str(prompt), stage="before_power_on", gate_type="measurement"))
    for index, prompt in enumerate(splice_plan.get("do_not_connect_until") or []):
        if not str(prompt).strip():
            continue
        gates.append(_gate(gate_id=f"sp_dnc_{index + 1}", source="splice_plan", prompt=str(prompt), stage="before_power_on", gate_type="interconnect_hold"))
    functional = splice_plan.get("functional_reuse_plan") if isinstance(splice_plan.get("functional_reuse_plan"), dict) else {}
    for index, block in enumerate(functional.get("ready_blocks") or []):
        if not isinstance(block, dict):
            continue
        for missing in block.get("missing_evidence") or block.get("required_tests") or []:
            text = str(missing).strip()
            if not text:
                continue
            gates.append(_gate(gate_id=f"fr_{_slug(block.get('block_id', 'block'))}_{index + 1}", source="functional_reuse_plan", prompt=text, stage="before_first_splice", block_id=str(block.get("block_id") or ""), gate_type="functional_check"))
    return gates


def _gates_from_functional_salvage(root: Mapping[str, Any]) -> List[Dict[str, Any]]:
    gates: List[Dict[str, Any]] = []
    boards = []
    circuit = root.get("circuit") if isinstance(root.get("circuit"), dict) else {}
    for board in circuit.get("boards") or []:
        if isinstance(board, dict):
            boards.append(board)
    fs_top = root.get("functional_salvage")
    if isinstance(fs_top, dict):
        boards.append({"board_id": fs_top.get("board_id"), "functional_salvage": fs_top})

    for board in boards:
        fs = board.get("functional_salvage") if isinstance(board.get("functional_salvage"), dict) else {}
        board_id = str(fs.get("board_id") or board.get("board_id") or "donor_board")
        for gate in fs.get("evidence_gates") or []:
            if not isinstance(gate, dict):
                continue
            gate_id = str(gate.get("gate_id") or gate.get("measurement_id") or "").strip()
            if not gate_id:
                gate_id = f"fs_{_slug(board_id)}_{_slug(str(gate.get('prompt') or 'gate'))}"
            gates.append(_gate(gate_id=gate_id, source="functional_salvage", prompt=str(gate.get("prompt") or gate.get("target") or gate_id), stage="before_power_on", board_id=board_id, gate_type=str(gate.get("gate_type") or gate.get("type") or "")))
        for block in fs.get("reusable_blocks") or []:
            if not isinstance(block, dict):
                continue
            block_id = str(block.get("block_id") or "")
            for gate in block.get("evidence_gates") or []:
                if not isinstance(gate, dict):
                    continue
                gate_id = str(gate.get("gate_id") or gate.get("measurement_id") or "").strip()
                if not gate_id:
                    gate_id = f"fs_{_slug(block_id)}_{_slug(str(gate.get('prompt') or 'gate'))}"
                gates.append(_gate(gate_id=gate_id, source="functional_salvage", prompt=str(gate.get("prompt") or gate.get("target") or gate_id), stage="before_power_on", block_id=block_id, board_id=board_id, gate_type=str(gate.get("gate_type") or gate.get("type") or "")))
            for missing in block.get("missing_evidence") or []:
                text = str(missing).strip()
                if not text:
                    continue
                gates.append(_gate(gate_id=f"fs_{_slug(block_id)}_missing_{_slug(text)}", source="functional_salvage", prompt=text, stage="before_power_on", block_id=block_id, board_id=board_id, gate_type="missing_evidence"))
    return gates


def _gates_from_evidence_integrations(splice_package: Mapping[str, Any]) -> List[Dict[str, Any]]:
    """Translate canonical interface packages into the existing Bench gate model."""
    integrations = splice_package.get("evidence_integrations")
    if not isinstance(integrations, Mapping):
        return []
    gates: List[Dict[str, Any]] = []
    for package in integrations.get("interfaces") or []:
        if not isinstance(package, Mapping):
            continue
        contract = package.get("interface_contract") if isinstance(package.get("interface_contract"), Mapping) else {}
        interface_id = str(contract.get("interface_id") or "donor-interface")
        board_id = str(contract.get("board_id") or "")
        block_id = str(contract.get("block_id") or "")
        for blocker in package.get("blockers") or contract.get("unresolved_fields") or []:
            field = str(blocker).strip()
            if not field:
                continue
            gate = _gate(
                gate_id=f"evidence_{_slug(interface_id)}_field_{_slug(field)}",
                source="evidence_interface",
                prompt=f"Resolve donor interface field `{field}` for {interface_id}.",
                stage="before_power_on",
                block_id=block_id,
                board_id=board_id,
                gate_type="interface_contract_field",
                critical=True,
            )
            gate.update({
                "interface_id": interface_id,
                "evidence_field": field,
                "requires_contract_edit": True,
            })
            gates.append(gate)

        recipe = package.get("bench_recipe") if isinstance(package.get("bench_recipe"), Mapping) else {}
        for phase in recipe.get("phases") or []:
            if not isinstance(phase, Mapping):
                continue
            phase_title = str(phase.get("title") or phase.get("phase_id") or "Evidence phase")
            for measurement in phase.get("measurements") or []:
                if not isinstance(measurement, Mapping):
                    continue
                measurement_id = str(measurement.get("measurement_id") or "measurement")
                description = str(measurement.get("description") or measurement_id)
                gate = _gate(
                    gate_id=f"evidence_{_slug(interface_id)}_measurement_{_slug(measurement_id)}",
                    source="evidence_recipe",
                    prompt=f"{phase_title}: {description}",
                    stage="before_power_on",
                    block_id=block_id,
                    board_id=board_id,
                    gate_type="interface_measurement",
                    critical=True,
                )
                gate.update({
                    "interface_id": interface_id,
                    "phase_id": phase.get("phase_id"),
                    "measurement_id": measurement_id,
                    "expected_unit": measurement.get("unit"),
                    "lower": measurement.get("lower"),
                    "upper": measurement.get("upper"),
                    "required": bool(measurement.get("required", True)),
                    "validators": list(measurement.get("validators") or []),
                })
                gates.append(gate)
    return gates


def _gates_from_bringup(bringup: Mapping[str, Any]) -> List[Dict[str, Any]]:
    gates: List[Dict[str, Any]] = []
    for index, check in enumerate(bringup.get("bench_checks") or []):
        text = str(check).strip()
        if not text:
            continue
        gates.append(_gate(gate_id=f"bringup_{index + 1}", source="bringup_card", prompt=text, stage="before_power_on", gate_type="bench_check"))
    return gates


def _dedupe_gates(gates: Sequence[Mapping[str, Any]]) -> List[Dict[str, Any]]:
    kept: List[Dict[str, Any]] = []
    seen: set[str] = set()
    for row in gates:
        gate_id = str(row.get("gate_id") or "").strip()
        prompt_key = str(row.get("prompt") or "").strip().lower()
        key = gate_id or prompt_key
        if not key or key in seen:
            continue
        seen.add(key)
        kept.append(dict(row))
    return kept


def collect_bench_gates(build_dir: Path) -> List[Dict[str, Any]]:
    """Gather open evidence gates from splice output artifacts."""
    root = build_dir.resolve()
    splice_package = _read_json(root / "SPLICE_PLAN.json")
    if not splice_package:
        intake_plan = _read_json(root / "PROJECT_INTAKE.json")
        splice_package = intake_plan.get("salvage_package") if isinstance(intake_plan.get("salvage_package"), dict) else {}

    intake_body = _read_json(root / "PROJECT_INTAKE.json")
    bringup = _read_json(root / "BRINGUP_CARD.json")
    if not bringup and isinstance(splice_package.get("bringup_card"), dict):
        bringup = splice_package["bringup_card"]

    gates: List[Dict[str, Any]] = []
    gates.extend(_gates_from_splice_plan(splice_package))
    gates.extend(_gates_from_functional_salvage(intake_body))
    gates.extend(_gates_from_evidence_integrations(splice_package))
    gates.extend(_gates_from_bringup(bringup))
    gates = _dedupe_gates(gates)
    from .standard_bench_gates import inject_standard_safety_gates

    return inject_standard_safety_gates(gates, intake_body)


def _readiness_summary(gates: Sequence[Mapping[str, Any]]) -> Dict[str, Any]:
    open_gates = [row for row in gates if not _closed(row)]
    closed_gates = [row for row in gates if _closed(row)]
    critical_open = [row for row in open_gates if row.get("critical")]
    rehearsed = [row for row in open_gates if str(row.get("status") or "") in {REHEARSED, "closed"}]
    if not gates:
        level = "no_bench_gates"
    elif rehearsed:
        # any invented reading holds the power back, also on a gate that is not critical
        level = "rehearsed_not_measured" if len(rehearsed) == len(open_gates) else "bench_gates_open"
    elif not open_gates:
        level = "bench_complete"
    elif not critical_open:
        level = "ready_for_power_on"
    else:
        level = "bench_gates_open"
    return {
        "readiness": level,
        "gate_count": len(gates),
        "open_gate_count": len(open_gates),
        "closed_gate_count": len(closed_gates),
        "critical_open_count": len(critical_open),
        "rehearsed_gate_count": len(rehearsed),
        "power_on_authorized": level in {"ready_for_power_on", "bench_complete"},
        "bench_complete": level == "bench_complete",
    }


def settled(session: Mapping[str, Any]) -> Dict[str, Any]:
    """A session with its verdict worked out from its gates again: a flag written into a file or handed in by a caller authorizes nothing."""
    gates = [dict(row) for row in session.get("gates") or [] if isinstance(row, Mapping)]
    if not gates:
        return {**session, "power_on_authorized": False}
    _settle(gates)
    return {**session, "gates": gates, **_readiness_summary(gates)}


def _session_path(build_dir: Path) -> Path:
    return build_dir.resolve() / SESSION_FILE


def load_bench_session(build_dir: str | Path) -> Dict[str, Any]:
    path = _session_path(Path(build_dir))
    if not path.is_file():
        raise FileNotFoundError(f"bench session not found: {path}")
    return json.loads(path.read_text(encoding="utf-8"))


def open_bench_session(build_dir: str | Path, *, force: bool = False) -> Dict[str, Any]:
    """Create or reload SPLICE_BENCH_SESSION.json for a splice build directory."""
    root = Path(build_dir).resolve()
    root.mkdir(parents=True, exist_ok=True)
    path = _session_path(root)
    if path.is_file() and not force:
        session = load_bench_session(root)
        _settle(session.get("gates") or [])
        summary = _readiness_summary(session.get("gates") or [])
        session.update(summary)
        return session

    gates = collect_bench_gates(root)
    splice_package = _read_json(root / "SPLICE_PLAN.json")
    summary = _readiness_summary(gates)
    session = {
        "schema_version": SCHEMA_VERSION,
        "build_dir": str(root),
        "opened_at": _now(),
        "updated_at": _now(),
        "project_name": splice_package.get("project_name") or _read_json(root / "PROJECT_INTAKE.json").get("project_name"),
        "build_id": _read_json(root / "PROJECT_INTAKE.json").get("recommended_build_id"),
        "gates": gates,
        **summary,
        "next_actions": _next_actions(gates, summary),
        "agent_notes": [
            "Submit measurements with splice_bench_submit before claiming power-on is safe.",
            "Close critical gates (voltage, polarity, ground, continuity) first.",
            "Interface-contract field gates require an explicit contract edit; a scalar measurement cannot close them.",
            "Carrier KiCad DRC pass does not replace bench measurements on donor harnesses.",
        ],
    }
    path.write_text(json.dumps(session, indent=2), encoding="utf-8")
    session["session_path"] = str(path)
    return session


def _next_actions(gates: Sequence[Mapping[str, Any]], summary: Mapping[str, Any]) -> List[str]:
    if summary.get("bench_complete"):
        return ["All bench gates closed — supervised power-on and functional check may proceed."]
    actions: List[str] = []
    for row in gates:
        if str(row.get("status") or "open") == "closed":
            continue
        prefix = "CRITICAL" if row.get("critical") else "optional"
        only = f" (so far only {not_measured(row.get('measurement'))}: measure it on this board)" if str(row.get("status")) == REHEARSED else ""
        actions.append(f"[{prefix}] {row.get('gate_id')}: {row.get('prompt')}{only}")
        if len(actions) >= 8:
            break
    if not actions:
        actions.append("No open gates — review BRINGUP_CARD.md before power-on.")
    return actions


def bench_status(build_dir: str | Path) -> Dict[str, Any]:
    """Return bench gate status; opens a session if missing."""
    root = Path(build_dir).resolve()
    try:
        session = load_bench_session(root)
    except FileNotFoundError:
        session = open_bench_session(root)
    gates = list(session.get("gates") or [])
    _settle(gates)
    summary = _readiness_summary(gates)
    session.update(summary)
    session["updated_at"] = _now()
    session["next_actions"] = _next_actions(gates, summary)
    session["open_gates"] = [row for row in gates if str(row.get("status") or "open") != "closed"]
    session["closed_gates"] = [row for row in gates if str(row.get("status") or "") == "closed"]
    session["session_path"] = str(_session_path(root))
    _session_path(root).write_text(json.dumps(session, indent=2), encoding="utf-8")
    return session


def _has_observation(item: Mapping[str, Any]) -> bool:
    value = item.get("value", item.get("measured_value"))
    if value is not None and (not isinstance(value, str) or value.strip()):
        return True
    return any(
        str(item.get(key) or "").strip()
        for key in ("notes", "ramp_observation", "artifact_uri")
    )


def _gate_expects_numeric_evidence(gate: Mapping[str, Any]) -> bool:
    """Return whether a gate's declared schema requires a numeric value with units."""

    gate_type = str(gate.get("gate_type") or "").strip().lower()
    if gate_type in _NUMERIC_EVIDENCE_GATE_TYPES:
        return True
    if gate_type == "interface_measurement":
        return bool(
            str(gate.get("expected_unit") or "").strip()
            or gate.get("lower") is not None
            or gate.get("upper") is not None
        )
    if gate_type == "measurement":
        prompt = str(gate.get("prompt") or "").lower()
        return any(token in prompt for token in ("voltage", "current", "rail", "vmotor"))
    return False


def _validate_evidence_measurement(gate: Mapping[str, Any], item: Mapping[str, Any]) -> tuple[bool, str]:
    """Validate provenance and value evidence before a critical gate may close."""
    gate_type = str(gate.get("gate_type") or "").strip().lower()
    critical = bool(gate.get("critical"))
    operator = str(item.get("operator") or item.get("operator_id") or "").strip()
    method = str(item.get("method") or "").strip()
    value = item.get("value", item.get("measured_value"))

    if critical:
        if not operator:
            return False, "critical gate requires identified operator"
        if not method:
            return False, "critical gate requires measurement or inspection method"
        if not _has_observation(item):
            return False, "critical gate requires recorded observation or value"

        if _gate_expects_numeric_evidence(gate):
            if value is None or (isinstance(value, str) and not value.strip()):
                return False, "numeric critical gate requires measured value"
            if not str(item.get("unit") or "").strip():
                return False, "numeric critical gate requires unit"

    if gate_type != "interface_measurement":
        return True, "evidence recorded"

    required = bool(gate.get("required", True))
    if value is None or (isinstance(value, str) and not value.strip()):
        return (not required), "required measurement missing"
    expected_unit = str(gate.get("expected_unit") or "").strip().lower()
    supplied_unit = str(item.get("unit") or "").strip().lower()
    if expected_unit and supplied_unit and supplied_unit != expected_unit:
        return False, f"unit {supplied_unit!r} does not match expected {expected_unit!r}"
    lower = gate.get("lower")
    upper = gate.get("upper")
    if lower is None and upper is None:
        return True, "recorded"
    try:
        numeric = float(value)
    except (TypeError, ValueError):
        return False, "measurement is not numeric"
    if lower is not None and numeric < float(lower):
        return False, f"{numeric} < lower bound {lower}"
    if upper is not None and numeric > float(upper):
        return False, f"{numeric} > upper bound {upper}"
    return True, "within bounds"


def submit_bench_measurements(
    build_dir: str | Path,
    measurements: Sequence[Mapping[str, Any]],
) -> Dict[str, Any]:
    """Record bench measurements or typed interface updates and close matching gates."""
    root = Path(build_dir).resolve()
    session = bench_status(root)
    gates: List[MutableMapping[str, Any]] = [dict(row) for row in session.get("gates") or []]
    by_id = {str(row.get("gate_id") or ""): row for row in gates}

    applied: List[Dict[str, Any]] = []
    for item in measurements:
        if not isinstance(item, dict):
            continue
        gate_id = str(item.get("gate_id") or "").strip()
        if not gate_id or gate_id not in by_id:
            applied.append({"gate_id": gate_id, "ok": False, "error": "unknown_gate_id"})
            continue
        gate = by_id[gate_id]
        invented = not_measured(item)
        if invented and _closed(gate):
            applied.append({"gate_id": gate_id, "ok": False, "error": "already_measured", "reason": f"a reading that is {invented} does not replace a measurement"})
            continue
        if gate.get("requires_contract_edit"):
            update = item.get("contract_update")
            if not isinstance(update, Mapping):
                gate["status"] = "open"
                gate.setdefault("notes", []).append(
                    "This gate represents interface structure and requires a typed contract_update payload."
                )
                applied.append({"gate_id": gate_id, "ok": False, "error": "contract_edit_required"})
                continue
            from .evidence_contract_store import apply_interface_contract_update

            try:
                result = apply_interface_contract_update(
                    root,
                    interface_id=str(gate.get("interface_id") or update.get("interface_id") or ""),
                    update=update,
                )
            except (FileNotFoundError, ValueError, TypeError) as exc:
                gate["status"] = "open"
                gate.setdefault("notes", []).append(f"Contract update rejected: {exc}")
                applied.append({
                    "gate_id": gate_id,
                    "ok": False,
                    "error": "contract_update_rejected",
                    "reason": str(exc),
                })
                continue

            unresolved = set(str(v) for v in (result.get("unresolved_fields") or []))
            interface_id = str(result.get("interface_id") or gate.get("interface_id") or "")
            closed_ids: List[str] = []
            for candidate in gates:
                if not candidate.get("requires_contract_edit"):
                    continue
                if str(candidate.get("interface_id") or "") != interface_id:
                    continue
                field = str(candidate.get("evidence_field") or "")
                if field and field not in unresolved:
                    candidate["status"] = REHEARSED if invented else "closed"
                    candidate["closed_at"] = None if invented else _now()
                    candidate["measurement"] = {
                        **({"not_measured": invented} if invented else {}),
                        "contract_update": dict(update),
                        "evidence_id": update.get("evidence_id"),
                        "recorded_at": _now(),
                    }
                    closed_ids.append(str(candidate.get("gate_id") or ""))
            session["evidence_integrations"] = result.get("evidence_integrations")
            applied.append({
                "gate_id": gate_id,
                "ok": True,
                "status": "closed" if gate_id in closed_ids else "open",
                "contract_update": True,
                "closed_gate_ids": closed_ids,
                "unresolved_fields": sorted(unresolved),
            })
            continue

        status = str(item.get("status") or "closed").strip().lower()
        validation_ok, validation_reason = _validate_evidence_measurement(gate, item)
        closing_status = status in {"pass", "closed", "ok", "verified"}
        if closing_status and not validation_ok:
            gate["status"] = "blocked"
        elif closing_status:
            gate["status"] = "closed"
        elif status in {"fail", "blocked", "open", "hold"}:
            gate["status"] = "open" if status == "open" else "blocked"
        else:
            gate["status"] = "closed" if validation_ok else "blocked"
        measurement = {
            "value": item.get("value", item.get("measured_value")),
            "unit": item.get("unit"),
            "operator": item.get("operator") or item.get("operator_id"),
            "method": item.get("method"),
            "instrument_id": item.get("instrument_id"),
            "recorded_at": _now(),
            **({"not_measured": invented} if invented else {}),
        }
        if invented and gate["status"] == "closed":
            gate["status"] = REHEARSED
        gate["measurement"] = measurement
        if item.get("notes"):
            gate.setdefault("notes", [])
            gate["notes"].append(str(item["notes"]))
        if gate["status"] == "closed":
            gate["closed_at"] = _now()
        if closing_status and not validation_ok:
            gate.setdefault("notes", []).append(f"Measurement validation failed: {validation_reason}")
            applied.append({
                "gate_id": gate_id,
                "ok": False,
                "status": gate["status"],
                "error": "measurement_validation_failed",
                "reason": validation_reason,
            })
        else:
            applied.append({"gate_id": gate_id, "ok": True, "status": gate["status"]})

    session["gates"] = gates
    summary = _readiness_summary(gates)
    session.update(summary)
    session["updated_at"] = _now()
    session["last_submission"] = {"applied": applied, "recorded_at": _now()}
    session["next_actions"] = _next_actions(gates, summary)
    session["open_gates"] = [row for row in gates if str(row.get("status") or "open") != "closed"]
    session["closed_gates"] = [row for row in gates if str(row.get("status") or "") == "closed"]
    _session_path(root).write_text(json.dumps(session, indent=2), encoding="utf-8")
    session["session_path"] = str(_session_path(root))
    return session