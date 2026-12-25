from __future__ import annotations

from contextlib import asynccontextmanager
import hashlib
import json
import logging
import os
import re
import threading
import uuid
from dataclasses import replace
from pathlib import Path
from typing import Any, Dict, List

from fastapi import FastAPI, HTTPException, Query
from fastapi.responses import FileResponse, JSONResponse
from pydantic import BaseModel, Field

from .build_verdict import agent_verdict
from .compose_dispatch import compose_dispatch
from .build_files import (
    build_package_archive,
    export_circuit_json,
    find_primary_pcb,
    list_build_artifacts,
    list_kicad_files,
    read_artifact_file,
    read_build_bom,
    read_build_file,
    read_design_quality_summary,
    resolve_build_dir,
)
from .build_files_security import assert_file_size
from .state_paths import repo_root
from .integrations.kibot_reference import fab_output_manifest
from .pcb.kicad_cli_views import export_human_views
from .integrations.oss_catalog import integration_catalog
from .build_compiler import CATALOG_BUILD_IDS, compile_catalog_build, resolve_build_id
from .circuit_synthesis import (
    compile_synthesis_candidate,
    plan_analog_conditioning,
    plan_battery_power,
    plan_circuit,
    plan_h_bridge,
    plan_level_shift,
    plan_motor_driver,
    plan_power_rail,
    plan_relay_switch,
    plan_sensor_interface,
    topology_library_card,
)
from .compiler import _resolve_board_design_files, compile_hardware_bundle
from .design_quality import build_design_quality_gate
from .material_modes import resolve_material_mode
from .jobs import JobBackend, artifact_manifest, build_output_archive
from .mechatronics_authority import build_mechatronics_authority
from .mechanical_authority import build_mechanical_authority
from .project_intake import plan_project_from_intake, run_project_intake, splice_and_build_from_intake
from .splice_bench import bench_status, submit_bench_measurements
from .robotics_actuation import build_robotics_actuation_packet
from .robotics_platform_authority import build_robotics_platform_authority
from .robotics_simulation import build_robotics_simulation_packet
from .runtime import ServiceStartError, client_status, headless_status, runtime_status
from .scenario_runner import run_hardware_scenario, scenario_to_compile_spec
from .schemas import HardwareCompileSpec
from .validation import raise_for_validation_errors, validate_compile_spec, validation_errors


class CompileRequest(BaseModel):
    spec: Dict[str, Any]
    out_dir: str | None = Field(default=None)
    request_id: str | None = None
    start_splicer: bool = True
    splicer_port: int = 0


class ValidateRequest(BaseModel):
    spec: Dict[str, Any]


class ScenarioRunRequest(BaseModel):
    scenario: Dict[str, Any]
    out_dir: str | None = Field(default=None)
    request_id: str | None = None
    start_splicer: bool = True
    splicer_port: int = 0


class IntakeRunRequest(BaseModel):
    intake: Dict[str, Any]
    out_dir: str | None = Field(default=None)
    request_id: str | None = None
    start_splicer: bool = True
    splicer_port: int = 0


class CompileBuildRequest(BaseModel):
    build_id: str | None = None
    archetype: str | None = None
    out_dir: str | None = Field(default=None)
    request_id: str | None = None
    export_gerber: bool = True


class SpliceAndBuildRequest(BaseModel):
    intake: Dict[str, Any]
    out_dir: str | None = Field(default=None)
    request_id: str | None = None
    export_gerber: bool = True
    compact: bool = Field(
        default=False,
        description="Return only the agent verdict (build_ready, blockers, repairable findings, notes) instead of the full result.",
    )


class SpliceBenchStatusRequest(BaseModel):
    build_dir: str


class SpliceBenchSubmitRequest(BaseModel):
    build_dir: str
    measurements: list[Dict[str, Any]] = Field(default_factory=list)


class VisionEnrichRequest(BaseModel):
    intake: Dict[str, Any]
    apply: bool | None = None
    live: bool | None = None


class DonorBoardVisionRequest(BaseModel):
    intake: Dict[str, Any]


class SpliceBenchCaptureRequest(BaseModel):
    build_dir: str
    capture: Dict[str, Any]


class SpliceBenchTemplateRequest(BaseModel):
    build_dir: str


class BenchCaptureVisionAssistRequest(BaseModel):
    build_dir: str
    attachments: list[Dict[str, Any]] = Field(default_factory=list)
    live: bool = False
    operator_id: str = ""
    device_hint: str = ""
    goal: str = ""


class BuildFilesListRequest(BaseModel):
    build_dir: str


class BuildBomRequest(BaseModel):
    build_dir: str
    enrich: bool = False


class BuildFilesContentRequest(BaseModel):
    build_dir: str
    relative: str


class BuildFilesAutorouteRequest(BaseModel):
    build_dir: str
    confirm: bool = Field(default=False, description="Must be true to run opt-in autoroute")
    engine: str = Field(
        default="freerouting",
        description="Autoroute engine: freerouting (default) or tscircuit",
    )


class BuildFilesRecheckRequest(BaseModel):
    build_dir: str
    refresh_package: bool = True
    export_views: bool = True


class BuildFilesKikitRequest(BaseModel):
    build_dir: str
    confirm: bool = False
    preset: str = "jlcpcb"


class BuildFilesLcscLibRequest(BaseModel):
    build_dir: str
    lcsc_id: str
    confirm: bool = False


class SpliceGoldenLoopRequest(BaseModel):
    intake: Dict[str, Any]
    out_dir: str | None = Field(default=None)
    request_id: str | None = None
    export_gerber: bool = False
    simulate_bench: bool = True


class ComposeRequest(BaseModel):
    phrase: str | None = None
    module_ids: list[str] | None = None
    netlist: Dict[str, Any] | None = None
    canvas_nodes: list[Dict[str, Any]] | None = None
    canvas_wires: list[Dict[str, Any]] | None = None
    constraints: Dict[str, Any] | None = None
    material_mode: str | None = Field(default=None, description="scratch | salvage (auto if omitted)")
    strategy_mode: str | None = Field(default=None, description="open | constrained")
    salvage_mode: bool = False
    allowed_purchases: list[str] | None = None
    out_dir: str | None = Field(default=None)
    request_id: str | None = None
    export_gerber: bool = True
    compact: bool = Field(default=False, description="Return only the agent verdict instead of the full result.")
    wire_only: bool = Field(
        default=False,
        description="Return wired graph only (skip KiCad compile). For editor auto-wire.",
    )
    allow_llm_first: bool = Field(
        default=False,
        description="When phrase is set, try Qwen LLM-first compose before heuristic scratch.",
    )
    drc_fixup: Dict[str, float] | None = Field(
        default=None,
        description="Geometry fixup hints from prior DRC loop — applied to canvas graph compile.",
    )
    donor_context: Dict[str, Any] | None = Field(
        default=None,
        description="Salvage donor circuit / functional_salvage / donor_boards for agent-loop compose.",
    )
    parts: list[Dict[str, Any]] | None = Field(
        default=None,
        description="Inventory parts list (salvage compose when donor_context or salvage_mode).",
    )
    goal: str | None = Field(
        default=None,
        description="Project goal for salvage compose (defaults to phrase when omitted).",
    )


class ComposeAgentLoopRequest(ComposeRequest):
    max_manual_retries: int = Field(
        default=2,
        ge=0,
        le=6,
        description="Extra compose rounds with bumped drc_fixup when KiCad DRC errors remain.",
    )
    finalize_package: bool = Field(
        default=False,
        description="When true, emit PROJECT_PACKAGE + bench_session like a compose job.",
    )
    project_name: str | None = Field(default=None, description="Package name when finalize_package=true.")


class ComposeCanvasRequest(BaseModel):
    nodes: list[Dict[str, Any]]
    wires: list[Dict[str, Any]] | None = None
    constraints: Dict[str, Any] | None = None
    material_mode: str | None = None
    strategy_mode: str | None = None
    salvage_mode: bool = False
    allowed_purchases: list[str] | None = None
    out_dir: str | None = Field(default=None)
    request_id: str | None = None
    export_gerber: bool = True
    compact: bool = Field(default=False, description="Return only the agent verdict instead of the full result.")
    wire_only: bool = False


class NetlistCompileRequest(BaseModel):
    netlist: Dict[str, Any] | None = None
    circuit_json: list[Dict[str, Any]] | None = None
    kicad_netlist_text: str | None = None
    build_id: str = "generic_low_voltage_build"
    out_dir: str | None = Field(default=None)
    request_id: str | None = None
    export_gerber: bool = True


class ComposeJobRequest(ComposeRequest):
    pass


class ComposeAgentLoopJobRequest(ComposeAgentLoopRequest):
    pass


class ComposeAgentBenchLoopRequest(ComposeAgentLoopRequest):
    simulate_bench: bool = Field(
        default=True,
        description="When true (and capture omitted), submit simulated pass readings for open gates.",
    )
    capture: Dict[str, Any] | None = Field(
        default=None,
        description="bench_topology_capture.v1 packet — overrides simulate_bench when set.",
    )
    operator_id: str | None = Field(default=None, description="Operator id recorded on capture submit.")


class SpliceBuildJobRequest(SpliceAndBuildRequest):
    pass


class EngineVerifyRequest(BaseModel):
    build_ids: list[str] | None = None
    max_kicad_drc_warnings: int = 500


class MechanicalAuthorityRequest(BaseModel):
    spec: Dict[str, Any]
    engineering: Dict[str, Any] | None = None


class RoboticsActuationRequest(BaseModel):
    spec: Dict[str, Any]
    engineering: Dict[str, Any] | None = None


class MechatronicsAuthorityRequest(BaseModel):
    spec: Dict[str, Any]
    engineering: Dict[str, Any] | None = None
    mechanical_authority: Dict[str, Any] | None = None
    robotics_actuation: Dict[str, Any] | None = None


class RoboticsPlatformAuthorityRequest(BaseModel):
    spec: Dict[str, Any]
    engineering: Dict[str, Any] | None = None
    mechanical_authority: Dict[str, Any] | None = None
    robotics_actuation: Dict[str, Any] | None = None
    mechatronics_authority: Dict[str, Any] | None = None
    robotics_simulation: Dict[str, Any] | None = None


class RoboticsSimulationRequest(BaseModel):
    spec: Dict[str, Any]
    engineering: Dict[str, Any] | None = None
    robotics_actuation: Dict[str, Any] | None = None
    mechatronics_authority: Dict[str, Any] | None = None


class CircuitMotorDriverPlanRequest(BaseModel):
    intent: Dict[str, Any]


class CircuitPowerRailPlanRequest(BaseModel):
    intent: Dict[str, Any]


class CircuitLevelShiftPlanRequest(BaseModel):
    intent: Dict[str, Any]


class CircuitSensorInterfacePlanRequest(BaseModel):
    intent: Dict[str, Any]


class CircuitHBridgePlanRequest(BaseModel):
    intent: Dict[str, Any]


class CircuitRelaySwitchPlanRequest(BaseModel):
    intent: Dict[str, Any]


class CircuitAnalogConditioningPlanRequest(BaseModel):
    intent: Dict[str, Any]


class CircuitBatteryPowerPlanRequest(BaseModel):
    intent: Dict[str, Any]


class CircuitSynthesisPlanRequest(BaseModel):
    intent: Dict[str, Any]


class CircuitSynthesisCompileRequest(BaseModel):
    intent: Dict[str, Any]
    out_dir: str | None = Field(default=None)
    request_id: str | None = None
    export_gerber: bool = False


class IntentClarifyRequest(BaseModel):
    intent: Dict[str, Any]


class ProjectPackageRequest(BaseModel):
    build_dir: str
    source: str = "api"


def _compose_constraints(request: ComposeRequest | ComposeCanvasRequest) -> Dict[str, Any]:
    body = dict(getattr(request, "constraints", None) or {})
    if getattr(request, "strategy_mode", None):
        body["strategy_mode"] = request.strategy_mode
    if getattr(request, "allowed_purchases", None):
        body["allowed_purchases"] = list(request.allowed_purchases or [])
    salvage_intake = bool(getattr(request, "salvage_mode", False)) or bool(
        getattr(request, "donor_context", None)
    )
    if isinstance(request, ComposeCanvasRequest) or getattr(request, "canvas_nodes", None):
        body.setdefault("graph_mode", "canvas")
    elif not salvage_intake:
        body.setdefault("graph_mode", "scratch")
    return body


def _netlist_from_request(request: NetlistCompileRequest):
    from .netlist.import_kicad import parse_kicad_netlist
    from .netlist.ingest import load_netlist_payload

    if request.kicad_netlist_text:
        return parse_kicad_netlist(request.kicad_netlist_text)
    if request.circuit_json is not None:
        return load_netlist_payload({"documents": request.circuit_json}, netlist_format="circuit_json")
    if request.netlist is not None:
        return load_netlist_payload(request.netlist, netlist_format="ir_json")
    raise ValueError("netlist, circuit_json, or kicad_netlist_text is required")


def _slug(value: str) -> str:
    slug = re.sub(r"[^A-Za-z0-9_.-]+", "-", value.strip()).strip("-._")
    return slug[:80] or "hardware-splicer-build"


def _netlist_fixture_description(row: Dict[str, Any]) -> str:
    description = str(row.get("description") or "").strip()
    if description:
        return description
    modules = [str(m) for m in (row.get("module_ids") or []) if m]
    if modules:
        return " + ".join(modules)
    if row.get("type") == "kicad_netlist":
        return "KiCad netlist fixture"
    return str(row.get("id") or "fixture")


def _api_output_root() -> Path:
    from .state_paths import output_root

    return output_root().resolve()


def _allow_arbitrary_out_dir() -> bool:
    return os.getenv("HARDWARE_SPLICER_ALLOW_ARBITRARY_OUT_DIR", "").lower() in {"1", "true", "yes"}


def _request_id(value: str | None) -> str:
    if value is None or not value.strip():
        return uuid.uuid4().hex
    request_id = value.strip()
    if not re.fullmatch(r"[A-Za-z0-9_.-]{1,96}", request_id):
        raise ValueError("request_id must contain only letters, numbers, dot, underscore, or dash and be at most 96 characters")
    return request_id


def _attach_inline_graph(payload: Dict[str, Any]) -> Dict[str, Any]:
    """Include build_graph.json inline for editor clients (gate 1.5)."""
    graph_path = payload.get("build_graph_file")
    if not graph_path:
        paths = payload.get("paths") or {}
        if isinstance(paths, dict):
            graph_path = paths.get("build_graph")
    if not graph_path or payload.get("graph"):
        return payload
    path = Path(str(graph_path))
    if not path.is_file():
        return payload
    try:
        body = dict(payload)
        body["graph"] = json.loads(path.read_text(encoding="utf-8"))
        return body
    except (OSError, json.JSONDecodeError):
        return payload


def _resolve_api_out_dir(request: CompileRequest, spec: HardwareCompileSpec, request_id: str) -> Path:
    root = _api_output_root()
    root.mkdir(parents=True, exist_ok=True)
    if request.out_dir:
        target = Path(request.out_dir)
        if not target.is_absolute():
            target = root / target
    else:
        target = root / _slug(spec.project_name) / request_id
    resolved = target.resolve()
    if not _allow_arbitrary_out_dir() and resolved != root and root not in resolved.parents:
        raise ValueError(
            f"out_dir must be inside HARDWARE_SPLICER_OUTPUT_ROOT ({root}); "
            "set HARDWARE_SPLICER_ALLOW_ARBITRARY_OUT_DIR=1 for trusted local development"
        )
    return resolved


def _error(status_code: int, error_type: str, message: str, *, request_id: str | None = None) -> HTTPException:
    payload: Dict[str, Any] = {"type": error_type, "message": message}
    if request_id:
        payload["request_id"] = request_id
    return HTTPException(status_code=status_code, detail={"error": payload})


def _start_runtime_prewarm() -> threading.Thread | None:
    """Probe the digital study runtimes in the background at startup (off with
    HARDWARE_SPLICER_PREWARM_RUNTIME=0). Until a probe finishes, a request still runs it itself."""
    if os.environ.get("HARDWARE_SPLICER_PREWARM_RUNTIME", "1").strip().lower() in {"0", "false", "no", "off"}:
        return None

    def prewarm() -> None:
        try:
            from .digital_project import prewarm_runtimes

            prewarm_runtimes()
        except Exception:  # pragma: no cover - startup must never fail on a probe
            logging.getLogger(__name__).debug("digital runtime prewarm failed", exc_info=True)

    thread = threading.Thread(target=prewarm, name="hs-runtime-prewarm", daemon=True)
    thread.start()
    return thread


def create_app(*, ui_dist: str | Path | None = None) -> FastAPI:
    job_backend = JobBackend.from_env()

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        if app.state.ui_error:
            raise RuntimeError(app.state.ui_error)
        try:
            job_backend.start()
            _start_runtime_prewarm()
            yield
        finally:
            job_backend.stop()

    from ._version import __version__

    app = FastAPI(
        title="Hardware-Splicer Splice Agent",
        version=__version__,
        description="Splice agent API: donor intake → KiCad carrier → bench gates → project package.",
        lifespan=lifespan,
    )
    app.state.job_backend = job_backend

    from fastapi.middleware.cors import CORSMiddleware

    from .front_door import FrontDoor

    app.add_middleware(
        CORSMiddleware,
        allow_origins=[
            "http://127.0.0.1:5178",
            "http://localhost:5178",
            "http://127.0.0.1:5177",
            "http://localhost:5177",
        ],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )
    app.add_middleware(FrontDoor)  # added last, so it stands before everything else: routes, mounts and streams

    @app.get("/health")
    def health() -> Dict[str, Any]:
        from ._version import __version__
        from .integrations.llm_policy import llm_policy_summary

        # Clients get states, never filesystem paths; hs-doctor and the startup log
        # carry the paths. No subprocess runs here.
        status = headless_status()
        return {
            "ok": bool(status["ok"]),
            "headless_ready": bool(status["headless_ready"]),
            "version": __version__,
            "app_roots": {name: {"available": bool(row["is_dir"])}
                          for name, row in status["app_roots"].items()},
            "llm_policy": llm_policy_summary(),
            "ui": app.state.ui,
        }

    @app.get("/v1/examples/splice-intakes")
    def splice_intake_examples() -> Dict[str, Any]:
        root = repo_root() / "examples" / "intakes"
        examples: List[Dict[str, Any]] = []
        for path in sorted(root.glob("splice_*.json")):
            try:
                intake = json.loads(path.read_text(encoding="utf-8"))
            except (json.JSONDecodeError, OSError):
                continue
            if not isinstance(intake, dict):
                continue
            examples.append(
                {
                    "id": path.stem,
                    "label": str(intake.get("project_name") or path.stem),
                    "goal": str(intake.get("goal") or ""),
                    "intake": intake,
                }
            )
        return {"ok": True, "examples": examples}

    @app.get("/v1/examples/donor-fixtures")
    def donor_fixture_examples() -> Dict[str, Any]:
        root = repo_root() / "examples" / "fixtures"
        fixtures: List[Dict[str, Any]] = []
        for path in sorted(root.glob("splice_donor_*.json")):
            try:
                payload = json.loads(path.read_text(encoding="utf-8"))
            except (json.JSONDecodeError, OSError):
                continue
            if not isinstance(payload, dict):
                continue
            blocks = payload.get("reusable_blocks") or []
            headline = ""
            if blocks and isinstance(blocks[0], dict):
                headline = str(blocks[0].get("name") or blocks[0].get("block_id") or "")
            fixtures.append(
                {
                    "id": path.stem,
                    "board_id": str(payload.get("board_id") or path.stem),
                    "label": str(payload.get("board_role") or payload.get("board_id") or path.stem).replace("_", " "),
                    "headline": headline,
                    "verdict": str(payload.get("verdict") or ""),
                    "intake_path": f"@examples/fixtures/{path.name}",
                    "suggested_uses": list(blocks[0].get("suggested_uses") or [])[:4]
                    if blocks and isinstance(blocks[0], dict)
                    else [],
                }
            )
        return {"ok": True, "fixtures": fixtures}

    @app.get("/v1/examples/netlist-fixtures")
    def netlist_fixture_catalog() -> Dict[str, Any]:
        manifest = repo_root() / "examples" / "netlist_fixtures" / "manifest.json"
        if not manifest.is_file():
            return {"ok": True, "fixtures": []}
        data = json.loads(manifest.read_text(encoding="utf-8"))
        fixtures = [
            {
                "id": row.get("id"),
                "type": row.get("type"),
                "description": _netlist_fixture_description(row),
                "module_ids": list(row.get("module_ids") or []),
            }
            for row in data.get("fixtures") or []
            if isinstance(row, dict) and row.get("id")
        ]
        return {"ok": True, "fixtures": fixtures}

    @app.get("/v1/examples/netlist-fixtures/{fixture_id}")
    def netlist_fixture_payload(fixture_id: str) -> Dict[str, Any]:
        from .integrations.circuit_json_adapter import netlist_to_circuit_json
        from .netlist.ir import CircuitNetlist

        manifest = repo_root() / "examples" / "netlist_fixtures" / "manifest.json"
        if not manifest.is_file():
            raise _error(404, "fixture_not_found", f"Unknown netlist fixture: {fixture_id}")
        data = json.loads(manifest.read_text(encoding="utf-8"))
        row = next((f for f in data.get("fixtures") or [] if f.get("id") == fixture_id), None)
        if not row:
            raise _error(404, "fixture_not_found", f"Unknown netlist fixture: {fixture_id}")
        rel = str(row.get("path") or "")
        path = repo_root() / "examples" / "netlist_fixtures" / rel
        if not path.is_file():
            raise _error(404, "fixture_file_missing", f"Fixture file missing: {rel}")
        if row.get("type") == "kicad_netlist":
            from .netlist.import_kicad import parse_kicad_netlist

            text = path.read_text(encoding="utf-8")
            netlist = parse_kicad_netlist(text)
            extra = {"kicad_netlist_text": text}
        else:
            netlist = CircuitNetlist.from_dict(json.loads(path.read_text(encoding="utf-8")))
            extra = {}
        circuit_json = netlist_to_circuit_json(netlist, source_build_id=fixture_id)
        return {
            "ok": True,
            "fixture_id": fixture_id,
            "description": row.get("description"),
            "module_ids": list(row.get("module_ids") or []),
            "type": row.get("type"),
            "netlist": netlist.to_dict(),
            "circuit_json": circuit_json,
            **extra,
        }

    @app.post("/v1/build-files/list")
    def build_files_list(request: BuildFilesListRequest) -> Dict[str, Any]:
        try:
            files = list_kicad_files(request.build_dir)
            return {"ok": True, "build_dir": str(resolve_build_dir(request.build_dir)), "files": files}
        except ValueError as exc:
            raise _error(422, "validation_error", str(exc)) from exc

    @app.post("/v1/build-files/content")
    def build_files_content(request: BuildFilesContentRequest) -> Dict[str, Any]:
        try:
            payload = read_build_file(request.build_dir, request.relative)
            return {"ok": True, **payload}
        except ValueError as exc:
            raise _error(422, "validation_error", str(exc)) from exc

    @app.post("/v1/build-files/design-quality")
    def build_files_design_quality(request: BuildFilesListRequest) -> Dict[str, Any]:
        try:
            return read_design_quality_summary(request.build_dir)
        except ValueError as exc:
            raise _error(422, "validation_error", str(exc)) from exc

    @app.get("/v1/modules/catalog")
    def modules_catalog(
        q: str | None = Query(default=None, description="Keep parts whose id or label contains this text (case-insensitive). Returns the compact form."),
        compact: bool = Query(default=False, description="List each part as id, label, category and any sourced I2C addresses only."),
    ) -> Dict[str, Any]:
        from .i2c_addresses import i2c_addresses_for
        from .pcb.module_registry import list_canvas_modules

        modules = list_canvas_modules()
        if q:
            needle = q.strip().lower()
            modules = [m for m in modules if needle in str(m.get("id", "")).lower() or needle in str(m.get("label", "")).lower()]
        if compact or q:
            slim = []
            for m in modules:
                row = {"id": m.get("id"), "label": m.get("label"), "category": m.get("category")}
                addresses = i2c_addresses_for(str(m.get("id")))
                if addresses:
                    row["i2c_addresses"] = addresses["addresses"]
                slim.append(row)
            modules = slim
        return {
            "ok": True,
            "count": len(modules),
            "modules": modules,
        }

    @app.get("/v1/integrations/catalog")
    def integrations_catalog() -> Dict[str, Any]:
        return integration_catalog()

    @app.post("/v1/build-files/artifacts")
    def build_files_artifacts(request: BuildFilesListRequest) -> Dict[str, Any]:
        try:
            root = resolve_build_dir(request.build_dir)
            return {
                "ok": True,
                "build_dir": str(root),
                "artifacts": list_build_artifacts(root),
            }
        except ValueError as exc:
            raise _error(422, "validation_error", str(exc)) from exc

    @app.post("/v1/build-files/circuit-json")
    def build_files_circuit_json(request: BuildFilesListRequest) -> Dict[str, Any]:
        try:
            return export_circuit_json(request.build_dir)
        except ValueError as exc:
            raise _error(422, "validation_error", str(exc)) from exc

    @app.post("/v1/build-files/bom")
    def build_files_bom(request: BuildBomRequest) -> Dict[str, Any]:
        try:
            return read_build_bom(request.build_dir, enrich=bool(request.enrich))
        except ValueError as exc:
            raise _error(422, "validation_error", str(exc)) from exc

    @app.post("/v1/build-files/fab-manifest")
    def build_files_fab_manifest(request: BuildFilesListRequest) -> Dict[str, Any]:
        try:
            return fab_output_manifest(request.build_dir)
        except ValueError as exc:
            raise _error(422, "validation_error", str(exc)) from exc

    @app.post("/v1/build-files/export-views")
    def build_files_export_views(request: BuildFilesListRequest) -> Dict[str, Any]:
        try:
            return export_human_views(request.build_dir)
        except ValueError as exc:
            raise _error(422, "validation_error", str(exc)) from exc

    @app.post("/v1/build-files/recheck")
    def build_files_recheck(request: BuildFilesRecheckRequest) -> Dict[str, Any]:
        from .kicad_sidecar_recheck import recheck_build_after_kicad_edit

        try:
            return recheck_build_after_kicad_edit(
                request.build_dir,
                refresh_package=request.refresh_package,
                export_views=request.export_views,
                source="api_kicad_sidecar",
            )
        except ValueError as exc:
            raise _error(422, "validation_error", str(exc)) from exc

    @app.post("/v1/build-files/artifact")
    def build_files_artifact(request: BuildFilesContentRequest) -> Dict[str, Any]:
        try:
            return read_artifact_file(request.build_dir, request.relative)
        except ValueError as exc:
            raise _error(422, "validation_error", str(exc)) from exc

    @app.post("/v1/build-files/download")
    def build_files_download(request: BuildFilesContentRequest) -> FileResponse:
        try:
            root = resolve_build_dir(request.build_dir)
            rel = request.relative.strip().lstrip("/")
            if not rel or ".." in Path(rel).parts:
                raise ValueError("invalid relative path")
            target = (root / rel).resolve()
            target.relative_to(root)
            if not target.is_file():
                raise ValueError(f"file not found: {rel}")
            from .build_files import DOWNLOAD_SUFFIXES

            if target.suffix.lower() not in DOWNLOAD_SUFFIXES:
                raise ValueError(f"download type not allowed: {target.suffix}")
            assert_file_size(target)
            return FileResponse(target, filename=target.name)
        except ValueError as exc:
            raise _error(422, "validation_error", str(exc)) from exc

    @app.get("/v1/build-files/package-archive")
    def build_files_package_archive_get(build_dir: str) -> FileResponse:
        """Download a zip of an already-generated build/package directory (no recompile)."""
        try:
            archive = build_package_archive(build_dir)
            return FileResponse(
                archive,
                media_type="application/zip",
                filename=f"{Path(build_dir).name}-project-package.zip",
            )
        except ValueError as exc:
            raise _error(422, "validation_error", str(exc)) from exc

    @app.post("/v1/build-files/package-archive")
    def build_files_package_archive_post(request: BuildFilesListRequest) -> FileResponse:
        try:
            archive = build_package_archive(request.build_dir)
            return FileResponse(
                archive,
                media_type="application/zip",
                filename=f"{Path(request.build_dir).name}-project-package.zip",
            )
        except ValueError as exc:
            raise _error(422, "validation_error", str(exc)) from exc

    @app.post("/v1/build-files/autoroute")
    def build_files_autoroute(request: BuildFilesAutorouteRequest) -> Dict[str, Any]:
        if not request.confirm:
            raise _error(
                422,
                "confirmation_required",
                "Set confirm=true to run opt-in autoroute on this build.",
            )
        engine = str(request.engine or "freerouting").strip().lower()
        try:
            if engine == "tscircuit":
                from .integrations.tscircuit_autorouter_bridge import run_tscircuit_autorouter

                result = run_tscircuit_autorouter(request.build_dir)
            else:
                from .integrations.freerouting_bridge import run_freerouting_pipeline

                pcb = find_primary_pcb(request.build_dir)
                if not pcb:
                    raise ValueError("no .kicad_pcb found under build_compilation/")
                result = run_freerouting_pipeline(pcb)
                result = {**result, "engine": "freerouting"}
            quality = read_design_quality_summary(request.build_dir)
            return {
                "ok": bool(result.get("ok")),
                "engine": engine,
                "autoroute": result,
                "design_quality": quality,
            }
        except ValueError as exc:
            raise _error(422, "validation_error", str(exc)) from exc

    @app.post("/v1/build-files/oss-exports")
    def build_files_oss_exports(request: BuildFilesListRequest) -> Dict[str, Any]:
        try:
            from .integrations.oss_export_bundle import run_oss_export_bundle

            root = resolve_build_dir(request.build_dir)
            return run_oss_export_bundle(root, enforce_roots=False)
        except ValueError as exc:
            raise _error(422, "validation_error", str(exc)) from exc

    @app.post("/v1/build-files/kikit-fab")
    def build_files_kikit_fab(request: BuildFilesKikitRequest) -> Dict[str, Any]:
        if not request.confirm:
            raise _error(
                422,
                "confirmation_required",
                "Set confirm=true to run opt-in KiKit fab export on this build.",
            )
        try:
            from .integrations.kikit_bridge import run_kikit_fab

            pcb = find_primary_pcb(request.build_dir)
            if not pcb:
                raise ValueError("no .kicad_pcb found under build_compilation/")
            root = resolve_build_dir(request.build_dir)
            out = root / "build_compilation" / "exports" / "kikit"
            return run_kikit_fab(pcb, out_dir=out, preset=request.preset)
        except ValueError as exc:
            raise _error(422, "validation_error", str(exc)) from exc

    @app.post("/v1/build-files/lcsc-lib")
    def build_files_lcsc_lib(request: BuildFilesLcscLibRequest) -> Dict[str, Any]:
        if not request.confirm:
            raise _error(
                422,
                "confirmation_required",
                "Set confirm=true to fetch an LCSC part via easyeda2kicad.",
            )
        try:
            from .integrations.easyeda2kicad_bridge import fetch_lcsc_to_kicad

            root = resolve_build_dir(request.build_dir)
            out = root / "build_compilation" / "exports" / "lcsc_lib"
            return fetch_lcsc_to_kicad(request.lcsc_id, out_dir=out)
        except ValueError as exc:
            raise _error(422, "validation_error", str(exc)) from exc

    @app.get("/v1/status")
    def status() -> Dict[str, Any]:
        return {**client_status(runtime_status()), "jobs": job_backend.store.stats()}

    @app.post("/v1/validate")
    def validate_spec(request: ValidateRequest) -> Dict[str, Any]:
        try:
            spec = HardwareCompileSpec.from_dict(request.spec)
            resolved = replace(spec, board_design_files=_resolve_board_design_files(spec.board_design_files))
            issues = validate_compile_spec(resolved)
            errors = validation_errors(issues)
            return {"ok": not errors, "issue_count": len(issues), "issues": issues}
        except ValueError as exc:
            raise _error(422, "validation_error", str(exc)) from exc

    @app.post("/v1/mechanical-authority")
    def mechanical_authority(request: MechanicalAuthorityRequest) -> Dict[str, Any]:
        try:
            spec = HardwareCompileSpec.from_dict(request.spec)
            return build_mechanical_authority(spec.to_dict(), engineering=request.engineering or {})
        except ValueError as exc:
            raise _error(422, "validation_error", str(exc)) from exc

    @app.post("/v1/robotics-actuation")
    def robotics_actuation(request: RoboticsActuationRequest) -> Dict[str, Any]:
        try:
            spec = HardwareCompileSpec.from_dict(request.spec)
            return build_robotics_actuation_packet(spec.to_dict(), engineering=request.engineering or {})
        except ValueError as exc:
            raise _error(422, "validation_error", str(exc)) from exc

    @app.post("/v1/robotics-simulation")
    def robotics_simulation(request: RoboticsSimulationRequest) -> Dict[str, Any]:
        try:
            spec = HardwareCompileSpec.from_dict(request.spec)
            return build_robotics_simulation_packet(
                spec.to_dict(),
                engineering=request.engineering or {},
                robotics_actuation=request.robotics_actuation,
                mechatronics_authority=request.mechatronics_authority,
            )
        except ValueError as exc:
            raise _error(422, "validation_error", str(exc)) from exc

    @app.post("/v1/mechatronics-authority")
    def mechatronics_authority(request: MechatronicsAuthorityRequest) -> Dict[str, Any]:
        try:
            spec = HardwareCompileSpec.from_dict(request.spec)
            return build_mechatronics_authority(
                spec.to_dict(),
                engineering=request.engineering or {},
                mechanical_authority=request.mechanical_authority,
                robotics_actuation=request.robotics_actuation,
            )
        except ValueError as exc:
            raise _error(422, "validation_error", str(exc)) from exc

    @app.post("/v1/robotics-platform-authority")
    def robotics_platform_authority(request: RoboticsPlatformAuthorityRequest) -> Dict[str, Any]:
        try:
            spec = HardwareCompileSpec.from_dict(request.spec)
            return build_robotics_platform_authority(
                spec.to_dict(),
                engineering=request.engineering or {},
                mechanical_authority=request.mechanical_authority,
                robotics_actuation=request.robotics_actuation,
                mechatronics_authority=request.mechatronics_authority,
                robotics_simulation=request.robotics_simulation,
            )
        except ValueError as exc:
            raise _error(422, "validation_error", str(exc)) from exc

    @app.post("/v1/circuit-synthesis/motor-driver")
    def circuit_synthesis_motor_driver(request: CircuitMotorDriverPlanRequest) -> Dict[str, Any]:
        try:
            return plan_motor_driver(request.intent).to_dict()
        except ValueError as exc:
            raise _error(422, "validation_error", str(exc)) from exc

    @app.post("/v1/circuit-synthesis/power-rail")
    def circuit_synthesis_power_rail(request: CircuitPowerRailPlanRequest) -> Dict[str, Any]:
        try:
            return plan_power_rail(request.intent).to_dict()
        except ValueError as exc:
            raise _error(422, "validation_error", str(exc)) from exc

    @app.post("/v1/circuit-synthesis/level-shift")
    def circuit_synthesis_level_shift(request: CircuitLevelShiftPlanRequest) -> Dict[str, Any]:
        try:
            return plan_level_shift(request.intent).to_dict()
        except ValueError as exc:
            raise _error(422, "validation_error", str(exc)) from exc

    @app.post("/v1/circuit-synthesis/sensor-interface")
    def circuit_synthesis_sensor_interface(request: CircuitSensorInterfacePlanRequest) -> Dict[str, Any]:
        try:
            return plan_sensor_interface(request.intent).to_dict()
        except ValueError as exc:
            raise _error(422, "validation_error", str(exc)) from exc

    @app.post("/v1/circuit-synthesis/h-bridge")
    def circuit_synthesis_h_bridge(request: CircuitHBridgePlanRequest) -> Dict[str, Any]:
        try:
            return plan_h_bridge(request.intent).to_dict()
        except ValueError as exc:
            raise _error(422, "validation_error", str(exc)) from exc

    @app.post("/v1/circuit-synthesis/relay-switch")
    def circuit_synthesis_relay_switch(request: CircuitRelaySwitchPlanRequest) -> Dict[str, Any]:
        try:
            return plan_relay_switch(request.intent).to_dict()
        except ValueError as exc:
            raise _error(422, "validation_error", str(exc)) from exc

    @app.post("/v1/circuit-synthesis/analog-conditioning")
    def circuit_synthesis_analog_conditioning(request: CircuitAnalogConditioningPlanRequest) -> Dict[str, Any]:
        try:
            return plan_analog_conditioning(request.intent).to_dict()
        except ValueError as exc:
            raise _error(422, "validation_error", str(exc)) from exc

    @app.post("/v1/circuit-synthesis/battery-power")
    def circuit_synthesis_battery_power(request: CircuitBatteryPowerPlanRequest) -> Dict[str, Any]:
        try:
            return plan_battery_power(request.intent).to_dict()
        except ValueError as exc:
            raise _error(422, "validation_error", str(exc)) from exc

    @app.get("/v1/circuit-synthesis/capability")
    def circuit_synthesis_capability() -> Dict[str, Any]:
        return topology_library_card()

    @app.post("/v1/circuit-synthesis/plan")
    def circuit_synthesis_plan(request: CircuitSynthesisPlanRequest) -> Dict[str, Any]:
        try:
            from .sdk import plan_circuit_synthesis

            return plan_circuit_synthesis(request.intent)
        except ValueError as exc:
            raise _error(422, "validation_error", str(exc)) from exc

    @app.post("/v1/intent/clarify")
    def intent_clarify(request: IntentClarifyRequest) -> Dict[str, Any]:
        from .sdk import clarify_hardware_intent

        return clarify_hardware_intent(request.intent)

    @app.post("/v1/project-package/render")
    def project_package_render(request: ProjectPackageRequest) -> Dict[str, Any]:
        from .sdk import render_project_package

        return render_project_package(request.build_dir, source=request.source)

    @app.post("/v1/circuit-synthesis/compile")
    def circuit_synthesis_compile(request: CircuitSynthesisCompileRequest) -> Dict[str, Any]:
        request_id: str | None = None
        try:
            request_id = _request_id(request.request_id)
            root = _api_output_root()
            root.mkdir(parents=True, exist_ok=True)
            if request.out_dir:
                target = Path(request.out_dir)
                if not target.is_absolute():
                    target = root / target
            else:
                target = root / "circuit-synthesis" / request_id
            resolved = target.resolve()
            if not _allow_arbitrary_out_dir() and resolved != root and root not in resolved.parents:
                raise ValueError(
                    f"out_dir must be inside HARDWARE_SPLICER_OUTPUT_ROOT ({root}); "
                    "set HARDWARE_SPLICER_ALLOW_ARBITRARY_OUT_DIR=1 for trusted local development"
                )
            candidate = plan_circuit(request.intent)
            return compile_synthesis_candidate(
                candidate,
                out_dir=resolved,
                export_gerber=bool(request.export_gerber),
                request_id=request_id,
            )
        except ValueError as exc:
            raise _error(422, "validation_error", str(exc), request_id=request_id) from exc

    @app.post("/v1/compile")
    def compile_bundle(request: CompileRequest) -> Dict[str, Any]:
        request_id: str | None = None
        try:
            request_id = _request_id(request.request_id)
            spec = HardwareCompileSpec.from_dict(request.spec)
            out_dir = _resolve_api_out_dir(request, spec, request_id)
            result = compile_hardware_bundle(
                spec,
                out_dir=out_dir,
                start_splicer=bool(request.start_splicer),
                splicer_port=int(request.splicer_port or 0),
                request_id=request_id,
            )
            return result.to_dict()
        except ValueError as exc:
            raise _error(422, "validation_error", str(exc), request_id=request_id) from exc
        except (TimeoutError, ConnectionError, ServiceStartError) as exc:
            raise _error(503, "dependency_unavailable", str(exc), request_id=request_id) from exc
        except Exception as exc:
            raise _error(500, "compile_error", str(exc), request_id=request_id) from exc

    @app.post("/v1/scenario-run")
    def scenario_run(request: ScenarioRunRequest) -> Dict[str, Any]:
        request_id: str | None = None
        try:
            request_id = _request_id(request.request_id)
            scenario = dict(request.scenario)
            spec = scenario_to_compile_spec(scenario)
            out_dir = _resolve_api_out_dir(request, spec, request_id)
            return run_hardware_scenario(
                scenario,
                out_dir=out_dir,
                start_splicer=bool(request.start_splicer),
                splicer_port=int(request.splicer_port or 0),
                request_id=request_id,
            )
        except ValueError as exc:
            raise _error(422, "validation_error", str(exc), request_id=request_id) from exc
        except (TimeoutError, ConnectionError, ServiceStartError) as exc:
            raise _error(503, "dependency_unavailable", str(exc), request_id=request_id) from exc
        except Exception as exc:
            raise _error(500, "scenario_run_error", str(exc), request_id=request_id) from exc

    @app.post("/v1/compile-build")
    def compile_build(request: CompileBuildRequest) -> Dict[str, Any]:
        request_id: str | None = None
        try:
            request_id = _request_id(request.request_id)
            build_id = resolve_build_id(archetype=request.archetype, explicit=request.build_id)
            if not build_id:
                raise ValueError("build_id or archetype mapping to a catalog build is required")
            root = _api_output_root()
            root.mkdir(parents=True, exist_ok=True)
            if request.out_dir:
                target = Path(request.out_dir)
                if not target.is_absolute():
                    target = root / target
            else:
                target = root / "builds" / _slug(build_id) / request_id
            resolved = target.resolve()
            if not _allow_arbitrary_out_dir() and resolved != root and root not in resolved.parents:
                raise ValueError(
                    f"out_dir must be inside HARDWARE_SPLICER_OUTPUT_ROOT ({root}); "
                    "set HARDWARE_SPLICER_ALLOW_ARBITRARY_OUT_DIR=1 for trusted local development"
                )
            result = compile_catalog_build(build_id, resolved, export_gerber=bool(request.export_gerber))
            gate = build_design_quality_gate(result.design_quality)
            gate_path = resolved / "DESIGN_QUALITY_GATE.json"
            gate_path.write_text(json.dumps(gate, indent=2), encoding="utf-8")
            fd_path = resolved / "FUNCTIONAL_DELIVERY.json"
            insp_path = resolved / "FABRICATION_INSPECTION.json"
            return _attach_inline_graph(
                {
                    "ok": bool(result.ok and gate.get("build_ready")),
                    "request_id": request_id,
                    "build_id": build_id,
                    **result.to_dict(),
                    "design_quality_gate": gate,
                    "artifacts": {
                        "design_quality": result.design_quality_file,
                        "design_quality_gate": str(gate_path),
                        "kicad_pcb": result.kicad_pcb_file,
                        "gerber_package_dir": result.gerber_package_dir,
                        "functional_delivery": str(fd_path) if fd_path.is_file() else None,
                        "fabrication_inspection": str(insp_path) if insp_path.is_file() else None,
                    },
                }
            )
        except ValueError as exc:
            raise _error(422, "validation_error", str(exc), request_id=request_id) from exc
        except Exception as exc:
            raise _error(500, "compile_build_error", str(exc), request_id=request_id) from exc

    @app.post("/v1/compose")
    def compose(request: ComposeRequest) -> Dict[str, Any]:
        request_id: str | None = None
        try:
            os.environ["HARDWARE_SPLICER_AUTOROUTE"] = "0"
            request_id = _request_id(request.request_id)
            root = _api_output_root()
            root.mkdir(parents=True, exist_ok=True)
            if request.out_dir:
                target = Path(request.out_dir)
                if not target.is_absolute():
                    target = root / target
            else:
                target = root / "compose" / request_id
            resolved = target.resolve()
            if not _allow_arbitrary_out_dir() and resolved != root and root not in resolved.parents:
                raise ValueError(
                    f"out_dir must be inside HARDWARE_SPLICER_OUTPUT_ROOT ({root}); "
                    "set HARDWARE_SPLICER_ALLOW_ARBITRARY_OUT_DIR=1 for trusted local development"
                )

            constraints = _compose_constraints(request)
            material_mode = request.material_mode or resolve_material_mode(
                constraints=constraints,
                salvage_mode=bool(request.salvage_mode),
            )

            payload = compose_dispatch(
                out_dir=str(resolved),
                phrase=request.phrase,
                module_ids=request.module_ids,
                canvas_nodes=request.canvas_nodes,
                canvas_wires=request.canvas_wires,
                netlist=request.netlist,
                constraints=constraints,
                material_mode=material_mode,
                salvage_mode=bool(request.salvage_mode),
                export_gerber=bool(request.export_gerber),
                wire_only=bool(request.wire_only),
                allow_llm_first=bool(request.allow_llm_first),
                drc_fixup=request.drc_fixup,
                request_id=request_id,
            )
            if payload.get("wire_only"):
                return payload
            payload = _attach_inline_graph(payload)
            return agent_verdict(payload) if request.compact else payload
        except ValueError as exc:
            raise _error(422, "validation_error", str(exc), request_id=request_id) from exc
        except Exception as exc:
            raise _error(500, "compose_error", str(exc), request_id=request_id) from exc

    @app.post("/v1/compose-canvas")
    def compose_canvas(request: ComposeCanvasRequest) -> Dict[str, Any]:
        """Editor/canvas nodes → same compile engine (material_mode explicit)."""
        wrapped = ComposeRequest(
            canvas_nodes=request.nodes,
            canvas_wires=request.wires,
            constraints=request.constraints,
            material_mode=request.material_mode,
            strategy_mode=request.strategy_mode,
            salvage_mode=request.salvage_mode,
            allowed_purchases=request.allowed_purchases,
            out_dir=request.out_dir,
            request_id=request.request_id,
            export_gerber=request.export_gerber,
            wire_only=request.wire_only,
            compact=request.compact,
        )
        return compose(wrapped)

    @app.post("/v1/compose/agent-loop")
    def compose_agent_loop_route(request: ComposeAgentLoopRequest) -> Dict[str, Any]:
        """Agent orchestration: compose → KiCad DRC → bounded manual fixup rounds → optional PROJECT_PACKAGE."""
        request_id: str | None = None
        try:
            os.environ["HARDWARE_SPLICER_AUTOROUTE"] = "0"
            from .compose_agent_loop import compose_agent_loop

            request_id = _request_id(request.request_id)
            root = _api_output_root()
            root.mkdir(parents=True, exist_ok=True)
            if request.out_dir:
                target = Path(request.out_dir)
                if not target.is_absolute():
                    target = root / target
            else:
                target = root / "compose" / request_id
            resolved = target.resolve()
            if not _allow_arbitrary_out_dir() and resolved != root and root not in resolved.parents:
                raise ValueError(
                    f"out_dir must be inside HARDWARE_SPLICER_OUTPUT_ROOT ({root}); "
                    "set HARDWARE_SPLICER_ALLOW_ARBITRARY_OUT_DIR=1 for trusted local development"
                )

            constraints = _compose_constraints(request)
            material_mode = request.material_mode or resolve_material_mode(
                constraints=constraints,
                salvage_mode=bool(request.salvage_mode),
            )

            payload = compose_agent_loop(
                out_dir=str(resolved),
                phrase=request.phrase,
                module_ids=request.module_ids,
                canvas_nodes=request.canvas_nodes,
                canvas_wires=request.canvas_wires,
                netlist=request.netlist,
                constraints=constraints,
                material_mode=material_mode,
                salvage_mode=bool(request.salvage_mode),
                export_gerber=bool(request.export_gerber),
                allow_llm_first=bool(request.allow_llm_first),
                drc_fixup=request.drc_fixup,
                request_id=request_id,
                max_manual_retries=int(request.max_manual_retries),
                finalize_package=bool(request.finalize_package),
                goal=request.goal or request.phrase,
                project_name=request.project_name,
                donor_context=request.donor_context,
                parts=request.parts,
            )
            return _attach_inline_graph(payload)
        except ValueError as exc:
            raise _error(422, "validation_error", str(exc), request_id=request_id) from exc
        except Exception as exc:
            raise _error(500, "compose_agent_loop_error", str(exc), request_id=request_id) from exc

    @app.post("/v1/compose/bench-loop")
    def compose_agent_bench_loop_route(request: ComposeAgentBenchLoopRequest) -> Dict[str, Any]:
        """Compose agent-loop + PROJECT_PACKAGE + bench capture closure on same build_dir."""
        request_id: str | None = None
        try:
            os.environ["HARDWARE_SPLICER_AUTOROUTE"] = "0"
            from .sdk import compose_agent_bench_loop

            request_id = _request_id(request.request_id)
            root = _api_output_root()
            root.mkdir(parents=True, exist_ok=True)
            if request.out_dir:
                target = Path(request.out_dir)
                if not target.is_absolute():
                    target = root / target
            else:
                target = root / "compose" / request_id
            resolved = target.resolve()
            if not _allow_arbitrary_out_dir() and resolved != root and root not in resolved.parents:
                raise ValueError(
                    f"out_dir must be inside HARDWARE_SPLICER_OUTPUT_ROOT ({root}); "
                    "set HARDWARE_SPLICER_ALLOW_ARBITRARY_OUT_DIR=1 for trusted local development"
                )

            constraints = _compose_constraints(request)
            material_mode = request.material_mode or resolve_material_mode(
                constraints=constraints,
                salvage_mode=bool(request.salvage_mode),
            )

            payload = compose_agent_bench_loop(
                out_dir=str(resolved),
                phrase=request.phrase,
                module_ids=request.module_ids,
                canvas_nodes=request.canvas_nodes,
                canvas_wires=request.canvas_wires,
                constraints=constraints,
                material_mode=material_mode,
                salvage_mode=bool(request.salvage_mode),
                export_gerber=bool(request.export_gerber),
                allow_llm_first=bool(request.allow_llm_first),
                drc_fixup=request.drc_fixup,
                max_manual_retries=int(request.max_manual_retries),
                goal=request.goal or request.phrase,
                project_name=request.project_name,
                donor_context=request.donor_context,
                parts=request.parts,
                request_id=request_id,
                simulate_bench=bool(request.simulate_bench),
                capture_packet=request.capture,
                operator_id=request.operator_id or "bench_loop_http",
            )
            return _attach_inline_graph(payload)
        except ValueError as exc:
            raise _error(422, "validation_error", str(exc), request_id=request_id) from exc
        except Exception as exc:
            raise _error(500, "compose_bench_loop_error", str(exc), request_id=request_id) from exc

    @app.post("/v1/netlist-compile")
    def netlist_compile(request: NetlistCompileRequest) -> Dict[str, Any]:
        request_id: str | None = None
        try:
            os.environ["HARDWARE_SPLICER_AUTOROUTE"] = "0"
            request_id = _request_id(request.request_id)
            root = _api_output_root()
            root.mkdir(parents=True, exist_ok=True)
            if request.out_dir:
                target = Path(request.out_dir)
                if not target.is_absolute():
                    target = root / target
            else:
                target = root / "netlist" / request_id
            resolved = target.resolve()
            if not _allow_arbitrary_out_dir() and resolved != root and root not in resolved.parents:
                raise ValueError(
                    f"out_dir must be inside HARDWARE_SPLICER_OUTPUT_ROOT ({root}); "
                    "set HARDWARE_SPLICER_ALLOW_ARBITRARY_OUT_DIR=1 for trusted local development"
                )
            netlist = _netlist_from_request(request)
            payload = compose_dispatch(
                out_dir=str(resolved),
                netlist=netlist.to_dict(),
                export_gerber=bool(request.export_gerber),
                allow_llm_first=False,
                request_id=request_id,
                build_id=request.build_id,
            )
            return _attach_inline_graph(payload)
        except ValueError as exc:
            raise _error(422, "validation_error", str(exc), request_id=request_id) from exc
        except Exception as exc:
            raise _error(500, "netlist_compile_error", str(exc), request_id=request_id) from exc

    @app.post("/v1/engine-verify")
    def engine_verify(request: EngineVerifyRequest) -> Dict[str, Any]:
        """Compile catalog builds headlessly (no FreeRouting) for agent/CI verify backends."""
        request_id = _request_id(None)
        os.environ["HARDWARE_SPLICER_AUTOROUTE"] = "0"
        os.environ["HARDWARE_SPLICER_JLC_ENRICH"] = "0"
        build_ids = list(request.build_ids or CATALOG_BUILD_IDS)
        root = _api_output_root() / "engine_verify" / request_id
        rows = []
        for build_id in build_ids:
            out = root / build_id
            result = compile_catalog_build(build_id, str(out), export_gerber=False)
            q = result.design_quality or {}
            warn = int(q.get("kicad_drc_warnings") or 0)
            rows.append(
                {
                    "build_id": build_id,
                    "ok": bool(result.ok),
                    "kicad_drc_errors": int(q.get("kicad_drc_errors") or 0),
                    "kicad_drc_warnings": warn,
                    "copper_tier": q.get("copper_tier"),
                    "fab_recommendation": q.get("fab_recommendation"),
                    "warnings_over_budget": warn > int(request.max_kicad_drc_warnings),
                    "error": result.error,
                }
            )
        clean = [r for r in rows if r.get("ok") and r.get("kicad_drc_errors", 1) == 0]
        return {
            "ok": len(clean) == len(rows),
            "request_id": request_id,
            "autoroute": False,
            "verified": len(clean),
            "total": len(rows),
            "rows": rows,
        }

    @app.post("/v1/splice-and-build")
    def splice_and_build(request: SpliceAndBuildRequest) -> Dict[str, Any]:
        request_id: str | None = None
        try:
            request_id = _request_id(request.request_id)
            root = _api_output_root()
            root.mkdir(parents=True, exist_ok=True)
            if request.out_dir:
                target = Path(request.out_dir)
                if not target.is_absolute():
                    target = root / target
            else:
                project_slug = _slug(
                    str(
                        request.intake.get("project_name")
                        or request.intake.get("goal")
                        or request.intake.get("name")
                        or "splice_build"
                    )
                )
                target = root / "splice_builds" / project_slug / request_id
            resolved = target.resolve()
            if not _allow_arbitrary_out_dir() and resolved != root and root not in resolved.parents:
                raise ValueError(
                    f"out_dir must be inside HARDWARE_SPLICER_OUTPUT_ROOT ({root}); "
                    "set HARDWARE_SPLICER_ALLOW_ARBITRARY_OUT_DIR=1 for trusted local development"
                )
            built = splice_and_build_from_intake(
                request.intake,
                out_dir=resolved,
                export_gerber=bool(request.export_gerber),
                request_id=request_id,
            )
            return agent_verdict(built) if request.compact else built
        except ValueError as exc:
            raise _error(422, "validation_error", str(exc), request_id=request_id) from exc
        except Exception as exc:
            raise _error(500, "splice_and_build_error", str(exc), request_id=request_id) from exc

    @app.post("/v1/splice-bench/status")
    def splice_bench_status_route(request: SpliceBenchStatusRequest) -> Dict[str, Any]:
        try:
            build_dir = Path(request.build_dir).resolve()
            if not build_dir.is_dir():
                raise ValueError(f"build_dir not found: {build_dir}")
            session = bench_status(build_dir)
            return {"ok": True, **session}
        except ValueError as exc:
            raise _error(422, "validation_error", str(exc)) from exc
        except Exception as exc:
            raise _error(500, "splice_bench_status_error", str(exc)) from exc

    @app.post("/v1/splice-bench/submit")
    def splice_bench_submit_route(request: SpliceBenchSubmitRequest) -> Dict[str, Any]:
        try:
            build_dir = Path(request.build_dir).resolve()
            if not build_dir.is_dir():
                raise ValueError(f"build_dir not found: {build_dir}")
            session = submit_bench_measurements(build_dir, request.measurements)
            return {"ok": True, **session}
        except ValueError as exc:
            raise _error(422, "validation_error", str(exc)) from exc
        except Exception as exc:
            raise _error(500, "splice_bench_submit_error", str(exc)) from exc

    @app.get("/v1/vision/capabilities")
    def vision_capabilities_route() -> Dict[str, Any]:
        from .sdk import vision_capabilities

        return vision_capabilities()

    @app.post("/v1/vision/enrich-intake")
    def vision_enrich_intake_route(request: VisionEnrichRequest) -> Dict[str, Any]:
        from .sdk import vision_enrich_intake

        try:
            return vision_enrich_intake(
                request.intake,
                apply=request.apply,
                live=request.live,
            )
        except ValueError as exc:
            raise _error(422, "validation_error", str(exc)) from exc
        except Exception as exc:
            raise _error(500, "vision_enrich_error", str(exc)) from exc

    @app.post("/v1/donor-board-vision")
    def donor_board_vision_route(request: DonorBoardVisionRequest) -> Dict[str, Any]:
        from .sdk import donor_board_vision_enrich

        try:
            return donor_board_vision_enrich(request.intake)
        except ValueError as exc:
            raise _error(422, "validation_error", str(exc)) from exc
        except Exception as exc:
            raise _error(500, "donor_board_vision_error", str(exc)) from exc

    @app.post("/v1/splice-bench/submit-capture")
    def splice_bench_submit_capture_route(request: SpliceBenchCaptureRequest) -> Dict[str, Any]:
        from .sdk import splice_bench_submit_capture

        try:
            build_dir = Path(request.build_dir).resolve()
            if not build_dir.is_dir():
                raise ValueError(f"build_dir not found: {build_dir}")
            return splice_bench_submit_capture(build_dir, request.capture)
        except ValueError as exc:
            raise _error(422, "validation_error", str(exc)) from exc
        except Exception as exc:
            raise _error(500, "splice_bench_capture_error", str(exc)) from exc

    @app.post("/v1/splice-bench/capture-template")
    def splice_bench_capture_template_route(request: SpliceBenchTemplateRequest) -> Dict[str, Any]:
        from .sdk import splice_bench_capture_template

        try:
            build_dir = Path(request.build_dir).resolve()
            if not build_dir.is_dir():
                raise ValueError(f"build_dir not found: {build_dir}")
            return splice_bench_capture_template(build_dir)
        except ValueError as exc:
            raise _error(422, "validation_error", str(exc)) from exc
        except Exception as exc:
            raise _error(500, "splice_bench_template_error", str(exc)) from exc

    @app.post("/v1/splice-bench/vision-assist")
    def splice_bench_vision_assist_route(request: BenchCaptureVisionAssistRequest) -> Dict[str, Any]:
        from .sdk import bench_capture_vision_assist

        try:
            build_dir = Path(request.build_dir).resolve()
            if not build_dir.is_dir():
                raise ValueError(f"build_dir not found: {build_dir}")
            return bench_capture_vision_assist(
                build_dir,
                attachments=request.attachments,
                live=bool(request.live),
                operator_id=request.operator_id,
                device_hint=request.device_hint,
                goal=request.goal,
            )
        except ValueError as exc:
            raise _error(422, "validation_error", str(exc)) from exc
        except Exception as exc:
            raise _error(500, "bench_capture_vision_error", str(exc)) from exc

    @app.post("/v1/splice-golden-loop")
    def splice_golden_loop_route(request: SpliceGoldenLoopRequest) -> Dict[str, Any]:
        from .sdk import splice_golden_loop

        request_id: str | None = None
        try:
            request_id = _request_id(request.request_id)
            root = _api_output_root()
            root.mkdir(parents=True, exist_ok=True)
            if request.out_dir:
                target = Path(request.out_dir)
                if not target.is_absolute():
                    target = root / target
            else:
                project_slug = _slug(
                    str(
                        request.intake.get("project_name")
                        or request.intake.get("goal")
                        or request.intake.get("name")
                        or "splice_golden_loop"
                    )
                )
                target = root / "splice_golden_loops" / project_slug / request_id
            resolved = target.resolve()
            if not _allow_arbitrary_out_dir() and resolved != root and root not in resolved.parents:
                raise ValueError(
                    f"out_dir must be inside HARDWARE_SPLICER_OUTPUT_ROOT ({root}); "
                    "set HARDWARE_SPLICER_ALLOW_ARBITRARY_OUT_DIR=1 for trusted local development"
                )
            return splice_golden_loop(
                request.intake,
                out_dir=resolved,
                export_gerber=bool(request.export_gerber),
                simulate_bench=bool(request.simulate_bench),
                request_id=request_id,
            )
        except ValueError as exc:
            raise _error(422, "validation_error", str(exc), request_id=request_id) from exc
        except Exception as exc:
            raise _error(500, "splice_golden_loop_error", str(exc), request_id=request_id) from exc

    @app.post("/v1/intake-run")
    def intake_run(request: IntakeRunRequest) -> Dict[str, Any]:
        request_id: str | None = None
        try:
            request_id = _request_id(request.request_id)
            intake = dict(request.intake)
            plan = plan_project_from_intake(intake)
            spec = HardwareCompileSpec.from_dict(plan["scenario"]["compile_spec"])
            out_dir = _resolve_api_out_dir(request, spec, request_id)
            return run_project_intake(
                intake,
                out_dir=out_dir,
                start_splicer=bool(request.start_splicer),
                splicer_port=int(request.splicer_port or 0),
                request_id=request_id,
            )
        except ValueError as exc:
            raise _error(422, "validation_error", str(exc), request_id=request_id) from exc
        except (TimeoutError, ConnectionError, ServiceStartError) as exc:
            raise _error(503, "dependency_unavailable", str(exc), request_id=request_id) from exc
        except Exception as exc:
            raise _error(500, "intake_run_error", str(exc), request_id=request_id) from exc

    @app.post("/v1/jobs", status_code=202)
    def submit_job(request: CompileRequest) -> Dict[str, Any]:
        try:
            request_id = _request_id(request.request_id)
            spec = HardwareCompileSpec.from_dict(request.spec)
            spec = replace(spec, board_design_files=_resolve_board_design_files(spec.board_design_files))
            raise_for_validation_errors(validate_compile_spec(spec))
            out_dir = _resolve_api_out_dir(request, spec, request_id)
            job = job_backend.submit(
                job_id=request_id,
                request_id=request_id,
                spec=spec,
                output_dir=out_dir,
                start_splicer=bool(request.start_splicer),
                splicer_port=int(request.splicer_port or 0),
            )
            status_code = 200 if job.status != "queued" else 202
            return JSONResponse(status_code=status_code, content=job.to_dict(include_result=False))
        except ValueError as exc:
            raise _error(422, "validation_error", str(exc)) from exc
        except Exception as exc:
            raise _error(500, "job_submit_error", str(exc)) from exc

    @app.post("/v1/jobs/compose", status_code=202)
    def submit_compose_job(request: ComposeJobRequest) -> Dict[str, Any]:
        try:
            request_id = _request_id(request.request_id)
            root = _api_output_root()
            root.mkdir(parents=True, exist_ok=True)
            if request.out_dir:
                target = Path(request.out_dir)
                if not target.is_absolute():
                    target = root / target
            else:
                target = root / "compose" / request_id
            resolved = target.resolve()
            if not _allow_arbitrary_out_dir() and resolved != root and root not in resolved.parents:
                raise ValueError(
                    f"out_dir must be inside HARDWARE_SPLICER_OUTPUT_ROOT ({root}); "
                    "set HARDWARE_SPLICER_ALLOW_ARBITRARY_OUT_DIR=1 for trusted local development"
                )
            constraints = _compose_constraints(request)
            material_mode = request.material_mode or resolve_material_mode(
                constraints=constraints,
                salvage_mode=bool(request.salvage_mode),
            )
            payload = {
                "phrase": request.phrase,
                "module_ids": request.module_ids,
                "canvas_nodes": request.canvas_nodes,
                "canvas_wires": request.canvas_wires,
                "netlist": request.netlist,
                "constraints": constraints,
                "material_mode": material_mode,
                "salvage_mode": bool(request.salvage_mode),
                "export_gerber": bool(request.export_gerber),
                "wire_only": bool(request.wire_only),
                "allow_llm_first": bool(request.allow_llm_first),
            }
            project_name = request.phrase or "-".join(request.module_ids or []) or "compose"
            job = job_backend.submit_task(
                job_id=request_id,
                request_id=request_id,
                project_name=_slug(project_name)[:80],
                output_dir=resolved,
                job_type="compose",
                payload=payload,
            )
            status_code = 200 if job.status != "queued" else 202
            return JSONResponse(status_code=status_code, content=job.to_dict(include_result=False))
        except ValueError as exc:
            raise _error(422, "validation_error", str(exc)) from exc
        except Exception as exc:
            raise _error(500, "job_submit_error", str(exc)) from exc

    @app.post("/v1/jobs/compose-agent-loop", status_code=202)
    def submit_compose_agent_loop_job(request: ComposeAgentLoopJobRequest) -> Dict[str, Any]:
        """Async agent-loop compose — poll GET /v1/jobs/{id}/result for agent_loop + package."""
        try:
            request_id = _request_id(request.request_id)
            root = _api_output_root()
            root.mkdir(parents=True, exist_ok=True)
            if request.out_dir:
                target = Path(request.out_dir)
                if not target.is_absolute():
                    target = root / target
            else:
                target = root / "compose" / request_id
            resolved = target.resolve()
            if not _allow_arbitrary_out_dir() and resolved != root and root not in resolved.parents:
                raise ValueError(
                    f"out_dir must be inside HARDWARE_SPLICER_OUTPUT_ROOT ({root}); "
                    "set HARDWARE_SPLICER_ALLOW_ARBITRARY_OUT_DIR=1 for trusted local development"
                )
            constraints = _compose_constraints(request)
            material_mode = request.material_mode or resolve_material_mode(
                constraints=constraints,
                salvage_mode=bool(request.salvage_mode),
            )
            payload = {
                "phrase": request.phrase,
                "module_ids": request.module_ids,
                "canvas_nodes": request.canvas_nodes,
                "canvas_wires": request.canvas_wires,
                "netlist": request.netlist,
                "constraints": constraints,
                "material_mode": material_mode,
                "salvage_mode": bool(request.salvage_mode),
                "export_gerber": bool(request.export_gerber),
                "allow_llm_first": bool(request.allow_llm_first),
                "drc_fixup": request.drc_fixup,
                "max_manual_retries": int(request.max_manual_retries),
                "finalize_package": bool(request.finalize_package),
                "project_name": request.project_name,
                "goal": request.goal or request.phrase,
                "donor_context": request.donor_context,
                "parts": request.parts,
            }
            project_name = request.project_name or request.phrase or "-".join(request.module_ids or []) or "compose-agent"
            job = job_backend.submit_task(
                job_id=request_id,
                request_id=request_id,
                project_name=_slug(project_name)[:80],
                output_dir=resolved,
                job_type="compose_agent_loop",
                payload=payload,
            )
            status_code = 200 if job.status != "queued" else 202
            return JSONResponse(status_code=status_code, content=job.to_dict(include_result=False))
        except ValueError as exc:
            raise _error(422, "validation_error", str(exc)) from exc
        except Exception as exc:
            raise _error(500, "job_submit_error", str(exc)) from exc

    @app.post("/v1/jobs/splice-build", status_code=202)
    def submit_splice_build_job(request: SpliceBuildJobRequest) -> Dict[str, Any]:
        try:
            request_id = _request_id(request.request_id)
            root = _api_output_root()
            root.mkdir(parents=True, exist_ok=True)
            if request.out_dir:
                target = Path(request.out_dir)
                if not target.is_absolute():
                    target = root / target
            else:
                target = root / "splice" / request_id
            resolved = target.resolve()
            if not _allow_arbitrary_out_dir() and resolved != root and root not in resolved.parents:
                raise ValueError(
                    f"out_dir must be inside HARDWARE_SPLICER_OUTPUT_ROOT ({root}); "
                    "set HARDWARE_SPLICER_ALLOW_ARBITRARY_OUT_DIR=1 for trusted local development"
                )
            intake = dict(request.intake)
            project_name = str(intake.get("project_name") or intake.get("goal") or "splice-build")
            job = job_backend.submit_task(
                job_id=request_id,
                request_id=request_id,
                project_name=_slug(project_name)[:80],
                output_dir=resolved,
                job_type="splice_build",
                payload={"intake": intake, "export_gerber": bool(request.export_gerber)},
            )
            status_code = 200 if job.status != "queued" else 202
            return JSONResponse(status_code=status_code, content=job.to_dict(include_result=False))
        except ValueError as exc:
            raise _error(422, "validation_error", str(exc)) from exc
        except Exception as exc:
            raise _error(500, "job_submit_error", str(exc)) from exc

    @app.get("/v1/jobs")
    def list_jobs(status: str | None = None, limit: int = 100) -> Dict[str, Any]:
        jobs = job_backend.store.list_jobs(status=status, limit=limit)
        return {
            "ok": True,
            "jobs": [job.to_dict(include_result=False) for job in jobs],
            "stats": job_backend.store.stats(),
        }

    @app.get("/v1/jobs/{job_id}")
    def get_job(job_id: str) -> Dict[str, Any]:
        job = job_backend.store.get_job(job_id)
        if not job:
            raise _error(404, "job_not_found", f"Job not found: {job_id}")
        return job.to_dict(include_result=False)

    @app.get("/v1/jobs/{job_id}/result")
    def get_job_result(job_id: str) -> Dict[str, Any]:
        job = job_backend.store.get_job(job_id)
        if not job:
            raise _error(404, "job_not_found", f"Job not found: {job_id}")
        if job.status != "succeeded" or not job.result:
            return {"ok": False, "job": job.to_dict(include_result=False)}
        return {"ok": True, "job_id": job.job_id, "result": job.result}

    @app.get("/v1/jobs/{job_id}/artifacts")
    def get_job_artifacts(job_id: str) -> Dict[str, Any]:
        job = job_backend.store.get_job(job_id)
        if not job:
            raise _error(404, "job_not_found", f"Job not found: {job_id}")
        return artifact_manifest(job)

    @app.get("/v1/jobs/{job_id}/bundle")
    def get_job_bundle(job_id: str) -> FileResponse:
        job = job_backend.store.get_job(job_id)
        if not job:
            raise _error(404, "job_not_found", f"Job not found: {job_id}")
        try:
            archive = build_output_archive(job)
        except FileNotFoundError as exc:
            raise _error(409, "bundle_not_available", str(exc)) from exc
        return FileResponse(
            archive,
            media_type="application/zip",
            filename=f"{job.project_name}-{job.request_id}.zip",
        )

    @app.post("/v1/jobs/{job_id}/cancel")
    def cancel_job(job_id: str) -> Dict[str, Any]:
        if not job_backend.store.get_job(job_id):
            raise _error(404, "job_not_found", f"Job not found: {job_id}")
        cancelled = job_backend.store.cancel_job(job_id)
        job = job_backend.store.get_job(job_id)
        return {"ok": cancelled, "job": job.to_dict(include_result=False) if job else None}

    @app.post("/v1/jobs/{job_id}/retry")
    def retry_job(job_id: str) -> Dict[str, Any]:
        if not job_backend.store.get_job(job_id):
            raise _error(404, "job_not_found", f"Job not found: {job_id}")
        retried = job_backend.store.retry_job(job_id)
        if not retried:
            raise _error(409, "job_not_retryable", f"Job {job_id} is not in a terminal status.")
        job_backend.start()
        job = job_backend.store.get_job(job_id)
        return {"ok": True, "job": job.to_dict(include_result=False) if job else None}

    from .project_scene_api import project_scene_router

    app.include_router(project_scene_router)
    _maybe_mount_splice_ui(app, ui_dist=ui_dist)
    return app


UI_MODES_ON = {"1", "true", "yes", "on"}


def ui_dist_candidates(ui_dist: str | Path | None = None) -> list[Path]:
    """UI build locations in lookup order: explicit, environment, packaged, checkout."""

    package = Path(__file__).resolve().parent
    raw = [
        ui_dist,
        os.environ.get("HARDWARE_SPLICER_UI_DIST", "").strip() or None,
        package / "ui_dist",
        repo_root() / "apps" / "splice-ui" / "dist",
    ]
    return [Path(item).expanduser().resolve() for item in raw if item not in (None, "")]


def _ui_dist_source(dist: Path, ui_dist: str | Path | None = None) -> str:
    """Name where the served build came from without revealing its path."""

    explicit, environment, packaged, checkout = (
        Path(item).expanduser().resolve() if item not in (None, "") else None
        for item in (ui_dist, os.environ.get("HARDWARE_SPLICER_UI_DIST", "").strip() or None,
                     Path(__file__).resolve().parent / "ui_dist", repo_root() / "apps" / "splice-ui" / "dist")
    )
    if dist == explicit:
        return "argument"
    if dist == environment:
        return "environment"
    if dist == packaged:
        return "packaged"
    return "checkout" if dist == checkout else "other"


def _resolve_ui_dist(ui_dist: str | Path | None = None) -> Path:
    candidates = ui_dist_candidates(ui_dist)
    for directory in candidates:
        if (directory / "index.html").is_file():
            return directory
    raise RuntimeError(
        "UI serving requested, but no index.html was found. Tried: "
        + ", ".join(str(directory / "index.html") for directory in candidates)
        + ". Run make ui-package (or make splice-ui-build) or set HARDWARE_SPLICER_UI_DIST / --ui-dist."
    )


def _maybe_mount_splice_ui(app: FastAPI, *, ui_dist: str | Path | None = None) -> None:
    """Serve the built UI when HARDWARE_SPLICER_SERVE_UI asks for it.

    ``1``/``true``/``yes``/``on`` require a build and fail startup without one;
    ``auto`` serves a build when one is found; anything else leaves the UI off.
    """

    # /health returns app.state.ui; the directory stays server-side in app.state.ui_dist.
    app.state.ui = {"served": False, "source": None, "index_sha256": None}
    app.state.ui_dist = None
    app.state.ui_error = None
    flag = os.environ.get("HARDWARE_SPLICER_SERVE_UI", "").strip().lower()
    if flag not in UI_MODES_ON and flag != "auto":
        return
    try:
        dist = _resolve_ui_dist(ui_dist)
    except RuntimeError as exc:
        if flag != "auto":
            app.state.ui_error = str(exc)
        return
    index_path = dist / "index.html"
    app.state.ui = {
        "served": True,
        "source": _ui_dist_source(dist, ui_dist),
        "index_sha256": hashlib.sha256(index_path.read_bytes()).hexdigest(),
    }
    app.state.ui_dist = str(dist)
    logging.getLogger("uvicorn.error").info("Serving the UI build from %s", dist)

    assets_dir = dist / "assets"
    if assets_dir.is_dir():
        from fastapi.staticfiles import StaticFiles

        class CachedAssets(StaticFiles):
            async def get_response(self, path: str, scope):
                response = await super().get_response(path, scope)
                if response.status_code in {200, 304} and re.search(
                    r"[-.][A-Za-z0-9_-]{8,}\.", Path(path).name
                ):
                    response.headers["Cache-Control"] = "public, max-age=31536000, immutable"
                return response

        app.mount("/assets", CachedAssets(directory=assets_dir), name="splice-ui-assets")

    reserved = ("api", "v1", "health", "openapi.json", "docs", "redoc", "assets")

    def index_response() -> FileResponse:
        return FileResponse(index_path, headers={"Cache-Control": "no-cache"})

    @app.get("/", include_in_schema=False)
    def splice_ui_root() -> FileResponse:
        return index_response()

    @app.get("/{spa_path:path}", include_in_schema=False)
    def splice_ui_spa(spa_path: str) -> FileResponse:
        if spa_path.split("/", 1)[0] in reserved:
            raise HTTPException(status_code=404, detail="Not found")
        candidate = (dist / spa_path).resolve()
        if not candidate.is_relative_to(dist):
            raise HTTPException(status_code=404, detail="Not found")
        if candidate.is_file():
            if candidate == index_path:
                return index_response()
            return FileResponse(candidate)
        return index_response()


app = create_app()
