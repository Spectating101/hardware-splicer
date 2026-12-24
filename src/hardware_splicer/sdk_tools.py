"""HS's original engine tools (modules, bench gates, fab inspection) as plain functions, and where to go for those no longer offered.

These were defined inside the MCP server only, so the workbench and the REST toolbelt could not see them. Both the
MCP server and ``engineering_toolbelt`` now read them from here: one registry for every surface. Each call returns
the SDK's own payload; callers that face the network constrain the path arguments first (the toolbelt does).

``WITHDRAWN`` names the tools an agent was offered until 24 December 2026 and is not any more: tried one by one on that day, they
gave a board of other parts than the ones asked for, or nothing. Their functions stay in ``sdk`` for the web API, the workbench and
the scripts that call them; an agent that calls one by name is told why, and which tool does the work now.
"""
from __future__ import annotations

from typing import Any

from . import sdk


_JOIN = {"hs_splice_map": "what is inside an old device, what each module needs, and whether one device can feed or serve another", "hs_job_new": "the whole design, from a sentence to a tested job"}
_BOARD = {"hs_job_new": "the whole design, from a sentence to a tested job", "hs_component_board": "a routed board from a list of parts and nets you write"}
_CIRCUIT = {"hs_plan_circuit": "a power rail, level shift, sensor, relay, analogue input or battery supply, by kind", "hs_circuit_acceptance": "a circuit you wrote, simulated against what it must do", "hs_component_board": "a routed board from a list of parts and nets you write"}
_OTHER_PARTS = "it recognises almost no part people name, and fills the board with a USB socket and an ESP32 nobody asked for"
WITHDRAWN: dict[str, tuple[str, dict[str, str]]] = {
    "hs_splice_build": (_OTHER_PARTS, _JOIN),
    "hs_splice_golden_loop": (_OTHER_PARTS + "; its bench readings are made up by HS", _JOIN),
    "hs_salvage_bringup": (_OTHER_PARTS, _JOIN),
    "hs_plan_salvage": ("it recognises almost no part people name", _JOIN),
    "hs_compose": ("a sentence gives it no modules at all, and right lists of modules are refused, a DHT22 beside a 5 V Arduino for one", _BOARD),
    "hs_compose_drc_agent": ("a sentence gives it no modules at all, and its own examples end unresolved", _BOARD),
    "hs_compose_bench_loop": ("a sentence gives it no modules at all, and its bench readings are made up by HS", _BOARD),
    "hs_compose_arbitrary": ("it needs a paid model key and gives nothing without one", _BOARD),
    "hs_jarvis_build": ("it needs a paid model key and gives nothing without one", _BOARD),
    "hs_plan_circuit_synthesis": ("it does not understand plain words, and asks a paid model to choose the kind of circuit", _CIRCUIT),
    "hs_synthesize_circuit": ("it does not understand plain words, and asks a paid model to choose the kind of circuit", _CIRCUIT)}


def sent_on(name: str) -> dict[str, Any]:
    """The answer to a call of a withdrawn tool: why it is not offered, and what to call."""
    why, instead = WITHDRAWN[name]
    return {"ok": False, "withdrawn": True, "error": f"{name} is no longer offered: {why}. Use " + "; or ".join(f"{tool} ({does})" for tool, does in instead.items()) + ".", "use_instead": list(instead)}


def specs() -> list[dict[str, Any]]:
    """name, description and inputSchema of each tool."""
    return [
        dict(
            name="hs_sdk_info",
            description=(
                "Capability card: what Hardware-Splicer engine does vs Flux, default env, "
                "honest limits (cosmetic copper, KiCad truth)."
            ),
            inputSchema={"type": "object", "properties": {}},
        ),
        dict(
            name="hs_engine_doctor",
            description="Check local runtime: Python deps, KiCad/node, app roots.",
            inputSchema={"type": "object", "properties": {}},
        ),
        dict(
            name="hs_list_catalog_builds",
            description="List canned catalog build IDs compileable by the engine.",
            inputSchema={"type": "object", "properties": {}},
        ),
        dict(
            name="hs_resolve_parts",
            description=(
                "Map inventory part rows (name, type, optional module_id, voltage_v) "
                "to module-library IDs and power topology."
            ),
            inputSchema={
                "type": "object",
                "properties": {
                    "parts": {
                        "type": "array",
                        "items": {"type": "object"},
                        "description": "e.g. [{\"name\": \"ESP32 devkit\", \"type\": \"microcontroller\"}]",
                    }
                },
                "required": ["parts"],
            },
        ),
        dict(
            name="hs_suggest_modules",
            description="NL goal → open-catalog module suggestions (scratch mode starter set).",
            inputSchema={
                "type": "object",
                "properties": {
                    "goal": {"type": "string", "description": "e.g. wifi temperature logger"}
                },
                "required": ["goal"],
            },
        ),
        dict(
            name="hs_modules_catalog",
            description=(
                "List KiCad-footprinted modules for canvas compose (same catalog as Design Studio). "
                "hs_what_can_i_build and hs_plan_circuit take these ids."
            ),
            inputSchema={"type": "object", "properties": {}},
        ),
        dict(
            name="hs_design_quality",
            description=(
                "Read KiCad DRC summary, drc_fix_loop, and error violations of a build folder the engine wrote."
            ),
            inputSchema={
                "type": "object",
                "properties": {"build_dir": {"type": "string"}},
                "required": ["build_dir"],
            },
        ),
        dict(
            name="hs_donor_board_vision",
            description=(
                "Donor board photo or embedded board_evidence.v1 → functional_salvage blocks on "
                "circuit.boards (Qwen board vision when live + image path). Use before or inside splice build."
            ),
            inputSchema={
                "type": "object",
                "properties": {
                    "intake": {"type": "object"},
                },
                "required": ["intake"],
            },
        ),
        dict(
            name="hs_vision_capabilities",
            description="Inventory camera/vision/bench-capture modules already in the repo and how to reach them.",
            inputSchema={"type": "object", "properties": {}},
        ),
        dict(
            name="hs_vision_enrich_intake",
            description=(
                "Run intake vision on attachments (Qwen/Gemini when keyed). "
                "Set vision_assistance in intake or pass apply/live flags. "
                "Does not close splice bench gates by itself."
            ),
            inputSchema={
                "type": "object",
                "properties": {
                    "intake": {"type": "object"},
                    "apply": {"type": "boolean", "description": "Apply vision notes into intake evidence"},
                    "live": {"type": "boolean", "description": "Call live vision provider"},
                },
                "required": ["intake"],
            },
        ),
        dict(
            name="hs_splice_bench_capture_template",
            description=(
                "Get BENCH_CAPTURE_TEMPLATE.json for open splice gates — fill measurements "
                "then submit with hs_splice_bench_submit_capture."
            ),
            inputSchema={
                "type": "object",
                "properties": {"build_dir": {"type": "string"}},
                "required": ["build_dir"],
            },
        ),
        dict(
            name="hs_splice_bench_submit_capture",
            description=(
                "Submit bench_topology_capture.v1 packet to close matching splice bench gates. "
                "For a build folder with a bench session. Readings that say they are simulated close nothing."
            ),
            inputSchema={
                "type": "object",
                "properties": {
                    "build_dir": {"type": "string"},
                    "capture": {"type": "object", "description": "bench_topology_capture.v1 packet"},
                },
                "required": ["build_dir", "capture"],
            },
        ),
        dict(
            name="hs_bench_capture_vision_assist",
            description=(
                "Camera-assisted draft for BENCH_CAPTURE_TEMPLATE — attaches photos and suggests "
                "DMM/PSU test points per open gate. Writes BENCH_CAPTURE_VISION_DRAFT.json. "
                "Does not close gates; operator must submit instrument capture afterward."
            ),
            inputSchema={
                "type": "object",
                "properties": {
                    "build_dir": {"type": "string"},
                    "attachments": {
                        "type": "array",
                        "items": {"type": "object"},
                        "description": '[{"kind":"image","path":"photo.jpg"}] or image_base64',
                    },
                    "live": {"type": "boolean", "description": "Call Qwen board vision when keyed"},
                    "operator_id": {"type": "string"},
                    "device_hint": {"type": "string"},
                    "goal": {"type": "string"},
                },
                "required": ["build_dir", "attachments"],
            },
        ),
        dict(
            name="hs_splice_bench_status",
            description=(
                "S3 bench gate status for a splice build directory. "
                "Returns open/closed evidence gates and power_on_authorized flag."
            ),
            inputSchema={
                "type": "object",
                "properties": {
                    "build_dir": {"type": "string", "description": "Splice output directory"},
                },
                "required": ["build_dir"],
            },
        ),
        dict(
            name="hs_splice_bench_submit",
            description=(
                "Submit bench measurements to close evidence gates. "
                "Each item: gate_id, status (closed|pass|fail|open), optional value/unit/notes."
            ),
            inputSchema={
                "type": "object",
                "properties": {
                    "build_dir": {"type": "string"},
                    "measurements": {
                        "type": "array",
                        "items": {"type": "object"},
                        "description": '[{"gate_id":"vmotor_rail","status":"closed","value":6.1,"unit":"V"}]',
                    },
                },
                "required": ["build_dir", "measurements"],
            },
        ),
        dict(
            name="hs_inspect_fab",
            description=(
                "Inspect fabrication package on disk (PCB, BOM, Gerbers) without recompiling. "
                "Pass a catalog build dir or splice output dir."
            ),
            inputSchema={
                "type": "object",
                "properties": {
                    "build_dir": {"type": "string", "description": "Compile or splice output directory"},
                },
                "required": ["build_dir"],
            },
        ),
        dict(
            name="hs_verify_engine",
            description=(
                "Compile catalog builds headlessly and check KiCad DRC errors=0. "
                "Slow (~20s full set). No FreeRouting."
            ),
            inputSchema={
                "type": "object",
                "properties": {
                    "build_ids": {"type": "array", "items": {"type": "string"}},
                    "max_warnings": {"type": "integer", "default": 500},
                    "out_dir": {"type": "string"},
                },
            },
        ),
        dict(
            name="hs_clarify_hardware_intent",
            description=(
                "Blueprint-style front-half clarifier: vague hardware goals → "
                "clarifying questions + enriched intent fields. For a whole design start with hs_job_new."
            ),
            inputSchema={
                "type": "object",
                "properties": {
                    "intent": {
                        "type": "object",
                        "description": "goal, supply_voltage_v, clarification_answers, …",
                    }
                },
                "required": ["intent"],
            },
        ),
        dict(
            name="hs_render_project_package",
            description=(
                "Refresh Blueprint-shaped PROJECT_PACKAGE artifacts from a build dir "
                "(splice or synthesis). Emits PROJECT_PAGE.md, WIRING_GUIDE.md, ASSEMBLY_GUIDE.md."
            ),
            inputSchema={
                "type": "object",
                "properties": {
                    "build_dir": {"type": "string"},
                    "result": {
                        "type": "object",
                        "description": "Optional in-memory build result to merge",
                    },
                    "source": {
                        "type": "string",
                        "default": "auto",
                        "description": "auto | splice_build | circuit_synthesis | …",
                    },
                },
                "required": ["build_dir"],
            },
        ),
    ]


NAMES = frozenset(spec["name"] for spec in specs())


def call(name: str, args: dict[str, Any] | None) -> Any:
    """Run one tool synchronously; raises KeyError for a name that is not one of these."""
    args = args or {}
    if name in WITHDRAWN:
        return sent_on(name)

    if name == "hs_sdk_info":
        return (sdk.sdk_info())
    if name == "hs_engine_doctor":
        return (sdk.engine_doctor())
    if name == "hs_list_catalog_builds":
        return (sdk.list_catalog_builds())
    if name == "hs_resolve_parts":
        return (sdk.resolve_inventory_parts(args.get("parts") or []))
    if name == "hs_suggest_modules":
        return (sdk.suggest_modules(str(args.get("goal") or "")))
    if name == "hs_modules_catalog":
        from .pcb.module_registry import list_canvas_modules

        modules = list_canvas_modules()
        return ({"ok": True, "count": len(modules), "modules": modules})
    if name == "hs_design_quality":
        from .build_files import read_design_quality_summary

        return (read_design_quality_summary(str(args.get("build_dir") or "")))
    if name == "hs_donor_board_vision":
        return (sdk.donor_board_vision_enrich(args.get("intake") or {}))
    if name == "hs_vision_capabilities":
        return (sdk.vision_capabilities())
    if name == "hs_vision_enrich_intake":
        return (
            sdk.vision_enrich_intake(
                args.get("intake") or {},
                apply=args.get("apply"),
                live=args.get("live"),
            )
        )
    if name == "hs_splice_bench_capture_template":
        return (sdk.splice_bench_capture_template(str(args.get("build_dir") or "")))
    if name == "hs_splice_bench_submit_capture":
        return (
            sdk.splice_bench_submit_capture(
                str(args.get("build_dir") or ""),
                args.get("capture") or {},
            )
        )
    if name == "hs_bench_capture_vision_assist":
        return (
            sdk.bench_capture_vision_assist(
                str(args.get("build_dir") or ""),
                attachments=args.get("attachments") or [],
                live=bool(args.get("live")),
                operator_id=str(args.get("operator_id") or ""),
                device_hint=str(args.get("device_hint") or ""),
                goal=str(args.get("goal") or ""),
            )
        )
    if name == "hs_splice_bench_status":
        return (sdk.splice_bench_status(str(args.get("build_dir") or "")))
    if name == "hs_splice_bench_submit":
        return (
            sdk.splice_bench_submit(
                str(args.get("build_dir") or ""),
                args.get("measurements") or [],
            )
        )
    if name == "hs_inspect_fab":
        return (sdk.inspect_fab_build_dir(str(args.get("build_dir") or "")))
    if name == "hs_verify_engine":
        return (
            sdk.verify_engine(
                build_ids=args.get("build_ids"),
                max_warnings=int(args.get("max_warnings") or 500),
                out_dir=args.get("out_dir"),
            )
        )
    if name == "hs_clarify_hardware_intent":
        return (sdk.clarify_hardware_intent(args.get("intent") or {}))
    if name == "hs_render_project_package":
        return (
            sdk.render_project_package(
                str(args.get("build_dir") or ""),
                result=args.get("result"),
                source=str(args.get("source") or "auto"),
            )
        )

    raise KeyError(f"unknown engine tool {name}")
