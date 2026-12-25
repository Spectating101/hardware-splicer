"""Canonical product API composition: the one app ``hs-serve`` runs.

``create_product_app`` builds on the engine app from :mod:`hardware_splicer.api`
(health, jobs, examples, vision, splice and the project scene routes), adds every
product router, and serves the built UI behind them, so the UI's legacy and product
calls all land on one server.

The core engine factory remains in :mod:`hardware_splicer.api`; this module mounts
product-level routers that own durable workspace state, canonical machine and
electrical models, external interchange, runtime capability truth, capability reuse,
source-agnostic engineering planning, manufacturing and mechanical closure, bounded
execution, unified status, revision comparison, scoped physical evidence, review
evidence, semantic bounded-planner selection, and source-blind dual-agent evaluation.
"""

from __future__ import annotations

from pathlib import Path

from fastapi import FastAPI

from . import route_table
from .ai_project_conversation_api import create_ai_project_conversation_router
from .ai_project_orchestrator_api import create_ai_project_orchestrator_router
from .ai_project_repair_api import create_ai_project_repair_router
from .ai_project_tool_executor_api import create_ai_project_tool_executor_router
from .api import create_app as create_engine_app
from .capability_api import create_capability_router
from .capability_reuse_api import create_capability_reuse_router
from .circuit_json_api import create_circuit_json_router
from .dual_agent_cleanroom_api import create_dual_agent_cleanroom_router
from .document_evidence_api import create_document_evidence_router
from .electrical_design_api import create_electrical_design_router
from .electrical_interchange_api import create_electrical_interchange_router
from .engineering_action_api import create_engineering_action_router
from .change_history_api import create_change_history_router
from .engineering_assurance_api import create_engineering_assurance_router
from .engineering_api import create_engineering_router
from .engineering_execution_anchored_api import (
    _SAVE_PATH as ENGINEERING_EXECUTION_SAVE_PATH,
    create_engineering_execution_router,
)
from .engineering_package_api import create_engineering_package_router
from .engineering_project_source_bundle_api import create_project_source_bundle_router
from .engineering_package_download_api import create_engineering_package_download_router
from .engineering_revision_api import create_engineering_revision_router
from .engineering_review_api import create_engineering_review_router
from .engineering_review_identity_api import create_engineering_review_identity_router
from .engineering_source_ingestion_api import create_engineering_source_ingestion_router
from .source_project_editing_api import create_source_project_editing_router
from .engineering_source_multipart_api import create_engineering_source_multipart_router
from .engineering_source_role_api import create_engineering_source_role_router
from .engineering_status_api import create_engineering_status_router
from .machine_project_api import create_machine_project_router
from .manufacturing_api import create_manufacturing_router
from .mechanical_api import create_mechanical_router
from .physical_evidence_api import create_physical_evidence_router
from .physical_evidence_attested_api import create_physical_evidence_attested_router
from .physical_evidence_hash_api import create_physical_evidence_hash_router
from .physical_evidence_persistence_api import create_physical_evidence_persistence_router
from .artifact_retention import install_at_save_retention
from .project_api import create_project_router
from .project_artifact_api import create_project_artifact_router
from .project_candidates_api import create_project_candidates_router
from .project_review_packet_api import create_project_review_packet_router
from .device_api import create_device_router
from .donor_api import create_donor_router
from .parts_lookup_api import create_parts_lookup_router
from .photo_api import create_repair_router
from .splice_map_api import create_splice_map_router
from .project_assembly_api import create_project_assembly_router
from .project_model3d_api import create_project_model3d_router
from .project_parts_api import create_project_parts_router
from .project_materials_api import create_project_materials_router
from .project_wiring_api import create_project_wiring_router
from .project_findings_api import create_project_findings_router
from .project_compatibility import CompatibleProjectStore
from .project_engineering_plan_api import create_project_engineering_plan_router
from .project_pre_fabrication_plan_api import create_project_pre_fabrication_plan_router
from .project_physical_validation_api import create_project_physical_validation_router
from .project_store import ProjectStore
from .project_events_api import create_project_events_router
from .mission_api import create_mission_router
from .mission_store import MissionStore
from .project_thread_api import create_project_thread_router
from .project_thread_store import ProjectThreadStore
from .semantic_circuit_api import create_semantic_circuit_router
from .source_conflict_api import create_source_conflict_router
from .engineering_toolbelt_api import create_engineering_toolbelt_router
from .bench_api import create_bench_router
from .builds_api import create_builds_router
from .work_api import create_work_router
from .source_storage_operations_api import create_source_storage_operations_router
from .source_upload_session_api import create_source_upload_session_router
from .stored_source_parser_api import create_stored_source_parser_router


def _include_anchored_execution_surface(app: FastAPI, store: ProjectStore) -> None:
    """Mount execution routes and guarantee one anchored persistence path on the app."""
    router = create_engineering_execution_router(store)
    app.include_router(router)
    existing = [
        route
        for route in route_table.every(app)
        if getattr(route, "path", None) == ENGINEERING_EXECUTION_SAVE_PATH
    ]
    if existing:
        return

    anchored = [
        route
        for route in router.routes
        if getattr(route, "path", None) == ENGINEERING_EXECUTION_SAVE_PATH
    ]
    if len(anchored) != 1:
        raise RuntimeError(
            "anchored execution persistence route is missing from its canonical router"
        )
    route = anchored[0]
    app.add_api_route(
        ENGINEERING_EXECUTION_SAVE_PATH,
        route.endpoint,
        methods=sorted(getattr(route, "methods", None) or {"POST"}),
        tags=["engineering", "execution"],
        name=getattr(route, "name", None) or "ingest_and_save_evidence",
    )


def create_product_app(
    project_store: ProjectStore | None = None, *, ui_dist: str | Path | None = None
) -> FastAPI:
    """Build the canonical user-facing API with all product route families."""

    resolved_store = install_at_save_retention(project_store or CompatibleProjectStore())
    app = create_engine_app(ui_dist=ui_dist)
    app.state.project_store = resolved_store
    app.state.job_backend.project_store = resolved_store
    from .digital_project_api import create_digital_project_router
    app.include_router(create_digital_project_router(resolved_store, app.state.job_backend))
    app.include_router(create_project_router(resolved_store))
    app.include_router(create_project_artifact_router(resolved_store))
    app.include_router(create_project_model3d_router(resolved_store))
    app.include_router(create_project_assembly_router(resolved_store))
    app.include_router(create_device_router())
    app.include_router(create_donor_router())
    app.include_router(create_engineering_toolbelt_router())
    app.include_router(create_bench_router())
    app.include_router(create_work_router())
    app.include_router(create_builds_router())
    app.include_router(create_parts_lookup_router())
    app.include_router(create_splice_map_router())
    app.include_router(create_repair_router())
    app.include_router(create_project_parts_router(resolved_store))
    from .project_part_substitutions_api import create_project_part_substitutions_router
    app.include_router(create_project_part_substitutions_router(resolved_store))
    app.include_router(create_project_materials_router(resolved_store))
    app.include_router(create_project_wiring_router(resolved_store))
    app.include_router(create_project_candidates_router(resolved_store))
    app.include_router(create_project_review_packet_router(resolved_store))
    app.include_router(create_project_thread_router(ProjectThreadStore(resolved_store)))
    app.include_router(create_mission_router(MissionStore(resolved_store)))
    app.include_router(create_project_events_router(resolved_store))
    app.include_router(create_project_findings_router(resolved_store))
    app.include_router(create_machine_project_router())
    app.include_router(create_electrical_design_router())
    app.include_router(create_circuit_json_router())
    app.include_router(create_electrical_interchange_router())
    app.include_router(create_capability_router())
    app.include_router(create_capability_reuse_router())
    app.include_router(create_semantic_circuit_router())
    app.include_router(create_engineering_router(resolved_store))
    app.include_router(create_engineering_source_ingestion_router(resolved_store))
    app.include_router(create_source_project_editing_router(resolved_store))
    app.include_router(create_engineering_source_multipart_router(resolved_store))
    app.include_router(create_source_upload_session_router(resolved_store))
    app.include_router(create_source_storage_operations_router(resolved_store))
    app.include_router(create_stored_source_parser_router(resolved_store))
    app.include_router(create_project_source_bundle_router(resolved_store))
    app.include_router(create_document_evidence_router(resolved_store))
    app.include_router(create_engineering_source_role_router(resolved_store))
    app.include_router(create_project_engineering_plan_router(resolved_store))
    app.include_router(create_project_pre_fabrication_plan_router(resolved_store))
    app.include_router(create_project_physical_validation_router(resolved_store))
    app.include_router(create_engineering_assurance_router(resolved_store))
    app.include_router(create_change_history_router(resolved_store))
    app.include_router(create_ai_project_orchestrator_router(resolved_store))
    app.include_router(create_dual_agent_cleanroom_router(resolved_store))
    app.include_router(create_ai_project_tool_executor_router(resolved_store))
    app.include_router(create_ai_project_repair_router(resolved_store))
    app.include_router(create_ai_project_conversation_router(resolved_store))
    app.include_router(create_engineering_package_router(resolved_store))
    app.include_router(create_engineering_package_download_router(resolved_store))
    app.include_router(create_engineering_action_router())
    app.include_router(create_manufacturing_router())
    app.include_router(create_mechanical_router())
    _include_anchored_execution_surface(app, resolved_store)
    app.include_router(create_engineering_status_router())
    app.include_router(create_engineering_revision_router(resolved_store))
    app.include_router(create_physical_evidence_router())
    app.include_router(create_physical_evidence_hash_router())
    app.include_router(create_physical_evidence_attested_router())
    app.include_router(create_physical_evidence_persistence_router(resolved_store))
    app.include_router(create_source_conflict_router())
    app.include_router(create_engineering_review_router())
    app.include_router(create_engineering_review_identity_router())
    from .solidcraft_workspace import mount_editor
    mount_editor(app)
    # The engine mounts the optional SPA before these product routes. Keep its
    # catch-all last so real GET endpoints (including digital assets) can match.
    spa_fallbacks = [route for route in app.router.routes if getattr(route, 'name', '') == 'splice_ui_spa']
    if spa_fallbacks:
        app.router.routes = [route for route in app.router.routes if route not in spa_fallbacks] + spa_fallbacks
    return app


app = create_product_app()
