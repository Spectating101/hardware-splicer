"""Read-only data for the workbench screen: HS's board pipeline (the spine), one recorded run through it, and the
measured comparisons against outside tools.

Everything here is read from tracked records; nothing is computed or upgraded. A step the record does not cover says
so ("not recorded"), and the run's own ``not_checked`` list travels with it.
"""
from __future__ import annotations

import json
import os
import re
import shutil
import threading
import time
import uuid
from pathlib import Path
from typing import Any

from fastapi import APIRouter, Body, HTTPException, Query
from fastapi.responses import FileResponse, Response

from . import allowance, bench_jobs, salvage_judge
from .agent_run_receipts import AgentRunReceipts, RunConflict, RunUnavailable
from .arm_kinematics import read_kinematics
from .board_geometry import read_board
from .machine_story import build_story
from .state_paths import repo_root, state_dir

RENDER_FILES = {"top": "HS_BUS_A_TOP.png", "iso": "HS_BUS_A_ISO.png"}
# Blender pictures of the two shown designs' own models (product_render), for their cards. Not views of a run.
PICTURE_FILES = {"arm": "projects/hs-arm-a/renders/HS_ARM_A_PICTURE.jpg", "board": "projects/hs-bus-a/renders/HS_BUS_A_PICTURE.jpg"}
ARM_MODELS = {
    "A": "projects/hs-arm-a/cad/HS_ARM_A_ASSEMBLY.glb",
    "B": "projects/hs-arm-a/rev-b/cad/HS_ARM_A_REV_B_ASSEMBLY.glb",
}
MODEL_FILE = "HS_BUS_A_PARTS.glb"  # kicad-cli pcb export glb, parts + pads + silk + mask, no copper (see projects/hs-bus-a/README.md)
BOARD_FILE = "kicad/hs_bus_a.kicad_pcb"


def _paths() -> dict[str, Path]:
    root = repo_root()
    run = root / "projects" / "hs-bus-a"
    return {
        "root": root, "run": run,
        "held_out": root / "examples" / "schematic_bug_benchmark" / "heldout_benchmark_20261127.json",
        "sealed": root / "examples" / "schematic_bug_benchmark" / "circuit_check_benchmark_20261224.json",
        "held_out_3": root / "examples" / "schematic_bug_benchmark" / "heldout3_benchmark_20261206.json",
        "krt_vs_copper": root / "examples" / "routing_trial" / "krt_vs_copper_20261128.json",
        "copper_vs_designer": root / "examples" / "routing_trial" / "copper_vs_designer_reference_boards_20261127.json",
        "predictions": root / "examples" / "backtests" / "PREDICTIONS.json",
    }


def _render(name: str) -> Path | None:
    if name in PICTURE_FILES:
        return repo_root() / PICTURE_FILES[name]
    file = RENDER_FILES.get(name)
    return _paths()["run"] / "renders" / file if file else None


# The steps of component_board_pipeline.run, in order. `runs` names entries of the outside-tool registry
# (data/external_tools.json) or HS's own module; `gate` steps stop the pipeline on an error.
SPINE: tuple[dict[str, Any], ...] = (
    {"n": 1, "key": "design",
     "does": ("The board starts as a component-level design: the parts, their footprints, and which pin joins which"
      " net. Every later step is generated from it."),
     "title": "Design", "runs": ["HS component design (JSON)"], "gate": False,
     "stops_on": None, "tool": "hs_component_board"},
    {"n": 2, "key": "pin_coverage",
     "does": ("Every pin of every part must be wired or declared unused. A pin nobody accounted for stops the run "
      "here, before anything is drawn."),
     "title": "Pin coverage", "runs": ["HS"], "gate": True,
     "stops_on": "a pin neither connected nor declared unused", "tool": "hs_component_board"},
    {"n": 3, "key": "schematic",
     "does": ("Writes a KiCad schematic from KiCad's own symbol libraries, so the parts and pin names are KiCad's "
      "rather than HS's."),
     "title": "Schematic", "runs": ["KiCad symbol libraries"], "gate": False,
     "stops_on": None, "tool": "hs_component_board"},
    {"n": 4, "key": "readback",
     "does": ("KiCad reads the schematic back and its netlist is compared with the design, net by net. Any "
      "difference stops the run."),
     "title": "Read-back parity", "runs": ["KiCad ERC and DRC (kicad-cli)"], "gate": True,
     "stops_on": "KiCad's netlist differs from the design", "tool": "hs_component_board"},
    {"n": 5, "key": "erc",
     "does": ("KiCad's electrical rules check: outputs wired together, power pins with no supply and similar wiring"
      " faults. An error stops the run."),
     "title": "ERC", "runs": ["KiCad ERC and DRC (kicad-cli)"], "gate": True,
     "stops_on": "any ERC error", "tool": "hs_review_kicad_schematic"},
    {"n": 6, "key": "placement",
     "does": ("Puts each part on the board (parts without a fixed spot are placed automatically), then lays a "
      "ground pour on both copper layers, stitched with vias every 4 mm."),
     "title": "Placement + pours", "runs": ["HS placer", "pcbnew"], "gate": False,
     "stops_on": None, "tool": "hs_component_board"},
    {"n": 7, "key": "freerouting",
     "does": ("FreeRouting draws the copper between pins. HS first sets each power track's width from the current "
      "it carries, and retries up to six times while KiCad's DRC still finds errors."),
     "title": "Route · FreeRouting", "runs": ["FreeRouting"], "gate": False,
     "stops_on": "DRC errors after every attempt: hand on to the next router", "tool": "hs_component_board"},
    {"n": 8, "key": "krt",
     "does": ("Runs only if every FreeRouting attempt left DRC errors: KiCadRoutingTools routes the same placement "
      "with the same power widths, and its board is kept only if DRC comes back clean."),
     "title": "Route · KRT fallback", "runs": ["KiCadRoutingTools"], "gate": False,
     "stops_on": "DRC errors: hand on to Copper", "tool": "hs_component_board"},
    {"n": 9, "key": "copper",
     "does": ("Runs only if KiCadRoutingTools also left errors: Copper routes the same placement as a last resort."),
     "title": "Route · Copper fallback", "runs": ["Copper (copper-kicad-mcp)"], "gate": False,
     "stops_on": None, "tool": "hs_route_copper"},
    {"n": 10, "key": "finish",
     "does": ("Fills the copper pours, finishes the board in KiCad, and moves any part label that sits on copper, "
      "another part or the board edge."),
     "title": "Finish + labels", "runs": ["HS", "pcbnew"], "gate": False,
     "stops_on": None, "tool": "hs_component_board"},
    {"n": 11, "key": "drc",
     "does": ("KiCad's design rules check: clearances, unconnected pads, and whether the board still matches its "
      "schematic. An error stops the run."),
     "title": "DRC + parity", "runs": ["KiCad ERC and DRC (kicad-cli)"], "gate": True,
     "stops_on": "any DRC error, unconnected item or schematic mismatch", "tool": "hs_component_board"},
    {"n": 12, "key": "track_current",
     "does": ("Checks the narrowest track on each power net against the current it must carry (IPC-2221) and works "
      "out how hot it would run."),
     "title": "Track current", "runs": ["HS (IPC-2221 chart fit)"], "gate": False,
     "stops_on": None, "tool": "hs_trace_current"},
    {"n": 13, "key": "decoupling",
     "does": ("Finds the nearest small capacitor to every chip's power pin. More than 5 mm away is flagged; that "
      "limit is HS's rule of thumb, not a datasheet figure."),
     "title": "Decoupling", "runs": ["HS"], "gate": False,
     "stops_on": None, "tool": "hs_component_board"},
    {"n": 14, "key": "fab",
     "does": ("Writes what a board house needs: Gerbers, drill file, pick-and-place file, bill of materials and a "
      "schematic PDF."),
     "title": "Fab files", "runs": ["KiCad ERC and DRC (kicad-cli)", "jlcparts"], "gate": False,
     "stops_on": None, "tool": "hs_component_board"},
)


def _load(path: Path) -> dict[str, Any] | None:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def _rel(path: Path) -> str:
    return str(path.relative_to(repo_root()))


def _run_values(v: dict[str, Any], quote: dict[str, Any] | None) -> dict[str, dict[str, Any]]:
    """What the recorded run says at each step: a short line, its outcome as the record states it, and detail."""
    design, sch, drc, board = v.get("design", {}), v.get("schematic", {}), v.get("drc", {}), v.get("board", {})
    routing = v.get("routing", {})
    labels = v.get("silk_labels_moved") or {}
    err = sum(drc.get(g, {}).get("errors", 0) for g in ("violations", "unconnected_items", "schematic_parity"))
    warn = sum(drc.get(g, {}).get("warnings", 0) for g in ("violations", "unconnected_items", "schematic_parity"))
    widths = sorted(board.get("track_widths_mm") or [], reverse=True)
    pricing = (v.get("bom_pricing") or {}).get("1_boards") or {}
    out: dict[str, dict[str, Any]] = {
        "design": {"line": f"{design.get('parts')} parts · {design.get('nets')} nets · rev {design.get('revision')}",
                   "outcome": "recorded"},
        "pin_coverage": {"line": f"{sch.get('pins_checked')} pins checked",
                         "outcome": "clean" if sch.get("every_pin_connected_or_declared_unused") else "failed"},
        "schematic": {"line": f"{design.get('name')}.kicad_sch", "outcome": "recorded"},
        "readback": {"line": f"{sch.get('nets_compared')} nets compared",
                     "outcome": "clean" if sch.get("kicad_readback_matches_design") else "failed"},
        "erc": {"line": f"{sch.get('erc_errors')} errors · {sch.get('erc_warnings')} warnings",
                "outcome": "clean" if sch.get("erc_errors") == 0 else "failed"},
        "placement": {"line": f"{board.get('footprints')} footprints · {board.get('copper_layers')} layers · "
                              f"{'×'.join(str(round(s)) for s in board.get('size_mm') or [])} mm", "outcome": "recorded"},
        "freerouting": {"line": str(routing.get("engine")), "outcome": "recorded"},
        "krt": {"line": "not run on this build", "outcome": "not_run"},
        "copper": {"line": "not run on this build", "outcome": "not_run"},
        "finish": {"line": ("labels moved: " + ", ".join(labels)) if labels else "no labels moved", "outcome": "recorded"},
        "drc": {"line": f"{err} errors · {warn} warnings", "outcome": "clean" if err == 0 else "failed"},
        "track_current": {"line": " / ".join(f"{w} mm" for w in widths) + f" · {board.get('vias')} vias",
                          "outcome": "recorded"},
        "decoupling": {"line": "not recorded for this build", "outcome": "unknown"},
        "fab": {"line": f"parts US${pricing.get('per_board_usd')} a board"
                        + (f" · quote US${quote.get('total_usd')} for {quote.get('order', {}).get('boards')}" if quote else ""),
                "outcome": "recorded"},
    }
    return out


def spine() -> dict[str, Any]:
    run_dir = _paths()["run"]
    v = _load(run_dir / "verification.json")
    quote = _load(run_dir / "fab" / "quote_2026-11-26.json")
    values = _run_values(v, quote) if v else {}
    steps = [{**s, "run": values.get(s["key"], {"line": "not recorded", "outcome": "unknown"})} for s in SPINE]
    run = None
    if v:
        d = v.get("design", {})
        run = {"name": d.get("title"), "revision": d.get("revision"), "kicad": v.get("kicad_version"),
               "record": _rel(run_dir / "verification.json"), "not_checked": v.get("not_checked") or [],
               "renders": [k for k in RENDER_FILES if (_render(k) or Path()).is_file()],
               "model": (run_dir / "renders" / MODEL_FILE).is_file(),
               "board": (run_dir / BOARD_FILE).is_file(),
               "claim_boundary": "Software checks on a design that has not been fabricated, assembled or powered."}
    return {"steps": steps, "gates": [s["n"] for s in SPINE if s["gate"]], "run": run}


def _sealed_checkers(record: dict[str, Any], path: Path) -> dict[str, Any] | None:
    """The sealed test of 24 December 2026 as a table a person can read: faults named in a checker's first ten lines, and its wrong lines on a mended board."""
    half, reader = record.get("sealed") or {}, record.get("reader_sealed") or {}
    ten, nine = reader.get("faults_in_first_ten") or {}, reader.get("wrong_or_noise_lines_on_nine_corrected_boards") or {}
    if not half.get("result") or not ten:
        return None
    wrong = half.get("wrong_or_noise_lines_on_a_fixed_board_judged") or {}
    rows = [{"name": "HS rules and Claude reading the circuit", "caught": ten.get("rules_and_reader"), "wrong": round(nine.get("rules_and_reader", 0) / 9, 1)},
            {"name": "HS rules alone", "caught": ten.get("rules_alone"), "wrong": round(nine.get("rules_alone", 0) / 9, 1)}]
    rows += [{"name": name, "caught": half["result"][key]["in_first_ten_lines"], "wrong": wrong.get(key)}
             for name, key in (("hwtool", "hwtool"), ("HS before this work", "HS rules at bcf9fa27"), ("kicad-happy", "kicad_happy"), ("KiCad's own check (ERC)", "kicad_erc"), ("pcbkit", "pcbkit"), ("akcli", "akcli"))
             if key in half["result"]]
    return {"boards": half.get("boards"), "cases": half.get("faults"), "captured": record.get("captured"), "rows": rows, "found_by_nobody": reader.get("found_by_nobody"),
            "says": reader.get("what"), "limits": reader.get("weaknesses") or [], "record": _rel(path)}


def measures() -> dict[str, Any]:
    p = _paths()
    sealed = _load(p["sealed"])
    held = _load(p["held_out"])
    held3 = _load(p["held_out_3"])
    krt = _load(p["krt_vs_copper"])
    designer = _load(p["copper_vs_designer"])
    preds = _load(p["predictions"])
    out: dict[str, Any] = {}
    if sealed and (table := _sealed_checkers(sealed, p["sealed"])):
        out["checkers_sealed"] = table
    if held3:
        t3 = held3.get("tally", {})
        mr = held3.get("model_read", {})
        sb = mr.get("shipped_boards", {})
        out["checkers_dec"] = {
            "question": "Real faults that somebody corrected in a published circuit, on boards nobody had looked at before",
            "cases": held3.get("cases_judged"),
            "repositories": held3.get("repositories_counted"),
            "captured": held3.get("captured"),
            "rows": [
                {"name": "HS with an AI reading the circuit", "caught": t3.get("hs_model_read", {}).get("caught")},
                {"name": "kicad-happy", "caught": t3.get("kicad_happy", {}).get("caught")},
                {"name": "KiCad ERC", "caught": t3.get("kicad_erc", {}).get("caught")},
                {"name": "HS rules alone", "caught": t3.get("hs_review_current", {}).get("caught")},
                {"name": "All of them together", "caught": held3.get("caught_by_any")},
            ],
            "unique_model_catches": mr.get("caught_that_no_other_checker_caught"),
            "shipped_boards": {
                "total": len(sb.get("list") or []),
                "clean": sb.get("boards_with_no_upheld_finding"),
                "upheld": sb.get("upheld_findings"),
                "note": sb.get("note"),
            },
            "says": mr.get("what"),
            "limits": mr.get("limits"),
            "record": _rel(p["held_out_3"]),
        }
    if held:
        t = held.get("tally", {})
        out["checkers"] = {
            "question": "Real schematic bugs caught, on projects HS's rules were not written from",
            "cases": held.get("cases_judged"),
            "rows": [
                {"name": "KiCad ERC", "caught": t.get("kicad_erc", {}).get("caught")},
                {"name": "kicad-happy", "caught": t.get("kicad_happy", {}).get("caught")},
                {"name": "HS review (rules fixed before this set)", "caught": t.get("hs_review_dev_rules", {}).get("caught")},
                {"name": "HS review (one rule added after)", "caught": t.get("hs_review_current", {}).get("caught")},
                {"name": "All three together", "caught": held.get("caught_by_any")},
            ],
            "says": held.get("what_this_says"), "record": _rel(p["held_out"]), "captured": held.get("captured"),
        }
    if krt:
        rows = []
        for b in krt.get("boards", []):
            rows.append({"board": b.get("board"), "krt": b.get("krt"), "copper": b.get("copper"), "designer": b.get("designer")})
        out["routers"] = {"question": krt.get("question"), "rows": rows, "says": krt.get("result"),
                          "limits": krt.get("limits"), "record": _rel(p["krt_vs_copper"]), "captured": krt.get("captured")}
    if designer:
        out["routers_vs_designer"] = {"question": designer.get("question"), "says": designer.get("result"),
                                      "record": _rel(p["copper_vs_designer"])}
    if preds:
        out["predictions"] = {"rule": preds.get("rule"), "record": _rel(p["predictions"]),
                              "rows": [{"id": x.get("id"), "design": x.get("design"), "quantity": x.get("quantity"),
                                        "status": x.get("status")} for x in preds.get("predictions", [])]}
    return out


PAID_API = "HARDWARE_SPLICER_ALLOW_PAID_API"
_WEB_READERS = {"web-neon:b": "Gemini Neon (cms)", "web-neon:a": "Gemini Neon (main)", "web-neon:skip": "Gemini Neon (skip)"}
_NO_CHARGE = "on your Google plan, through Gemini's web page; nothing is charged for a call"


def _refuse_paid(what: str) -> None:
    """Anything that would bill an API key is refused unless whoever started this program allowed it. No key is looked for before that."""
    if os.environ.get(PAID_API) != "1":
        raise HTTPException(status_code=403, detail=f"{what} would spend paid API credit, and that is switched off. Nothing was sent and nothing was spent. "
                                                    f"To allow it, start HS with {PAID_API}=1.")


def _web_reader() -> tuple[str | None, float | None]:
    """The signed-in Gemini page that has allowance left, best first, or when the first is back."""
    ready, until = allowance.order(list(_WEB_READERS))
    return (ready[0] if ready else None), until


def ai_status() -> dict[str, Any]:
    """Who answers a question on the workbench. Only the signed-in Gemini pages do: that road reads no API key, so it cannot bill one."""
    configured = salvage_judge.gemini_page().is_file()
    lane, until = _web_reader() if configured else (None, None)
    return {
        "mode": "live",
        "provider_mode": "gemini_web",
        "configured": configured,
        "ready": bool(lane),
        "until": until,
        "answers": _WEB_READERS[lane] if lane else None,
        "cost_model": _NO_CHARGE,
        "claim_boundary": "An AI's answer is a suggestion. It was not simulated, checked or built.",
    }


def _ai_assist_prompt(question: str, action: str, context: dict[str, Any] | None) -> tuple[str, str]:
    system = (
        "You are the Hardware Splicer AI Co-Engineer. Follow HS's engineering discipline strictly: "
        "never claim anything is verified or build-ready; keep deterministic facts separate from AI hypotheses; "
        "cite concrete part refs, nets, rules, or datasheet limits; for PLCs verify hardware-latched registers, "
        "analog scaling per CPU/module, and distributor lifecycle/obsolescence; check salvage/buy/build alternatives "
        "when scoping; and flag physical-bench or unverified-pricing gaps honestly."
    )
    ctx_json = ""
    if context:
        raw = json.dumps(context, ensure_ascii=False, indent=1)
        if len(raw) > 8000:
            raw = raw[:8000] + "\n... [truncated]"
        ctx_json = f"\n\nActive workbench context (JSON):\n```json\n{raw}\n```"
    prompt = f"Task mode: {action or 'ask'}\nRequest:\n{question.strip()}{ctx_json}"
    return system, prompt


def _project_words(build: Any) -> str:
    """The content of a project's files, for a question about it. "" for no project, or one that is not there."""
    if not isinstance(build, str) or not re.fullmatch(r"[0-9a-f]{12}", build):
        return ""
    from . import builds, project_words

    try:
        return str(project_words.contents(builds.receipts().get(build))["text"])
    except (OSError, RuntimeError):
        return ""


def create_bench_router() -> APIRouter:
    router = APIRouter(prefix="/v1/bench", tags=["bench"])

    @router.get("/spine")
    def get_spine() -> dict[str, Any]:
        return spine()

    @router.get("/measures")
    def get_measures() -> dict[str, Any]:
        return measures()

    @router.get("/board")
    def get_board() -> dict[str, Any]:
        """The run's routed board as drawn geometry: outline, tracks, vias, filled pours and part positions."""
        path = _paths()["run"] / BOARD_FILE
        if not path.is_file():
            raise HTTPException(status_code=404, detail="no routed board recorded for this run")
        return {**read_board(path), "source": _rel(path)}

    @router.get("/tour")
    def get_tour() -> dict[str, Any]:
        """How the run's board works, block by block, and how its design changed: curated from its README and records."""
        path = _paths()["run"] / "tour.json"
        data = _load(path)
        if data is None:
            raise HTTPException(status_code=404, detail="no tour written for this board")
        return {**data, "source": _rel(path)}

    @router.get("/machine")
    def get_machine() -> dict[str, Any]:
        """Seven-stage design and revision story for HS-ARM-A (revs A and B) and HS-BUS-A."""
        return build_story(repo_root())

    @router.get("/machine/model/{rev}")
    def get_machine_model(rev: str) -> FileResponse:
        rel = ARM_MODELS.get(rev)
        if rel is None:
            raise HTTPException(status_code=404, detail=f"unknown arm revision {rev}")
        path = repo_root() / rel
        if not path.is_file():
            raise HTTPException(status_code=404, detail=f"no 3D model recorded for rev {rev}")
        return FileResponse(path, media_type="model/gltf-binary")

    @router.get("/machine/kinematics/{rev}")
    def get_machine_kinematics(rev: str) -> dict[str, Any]:
        try:
            return read_kinematics(repo_root(), rev)
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=f"unknown arm revision {rev}") from exc
        except FileNotFoundError as exc:
            raise HTTPException(
                status_code=404,
                detail=f"kinematics file missing for rev {rev}: {exc.filename}",
            ) from exc

    @router.get("/model")
    def get_model() -> FileResponse:
        path = _paths()["run"] / "renders" / MODEL_FILE
        if not path.is_file():
            raise HTTPException(status_code=404, detail="no 3D model recorded for this run")
        return FileResponse(path, media_type="model/gltf-binary")

    @router.get("/jobs")
    def get_jobs() -> dict[str, Any]:
        """The client jobs HS has designed for: request, rounds, verdict and quote, from each job's records."""
        return bench_jobs.jobs()

    @router.get("/heldout-jobs/{slug}/delivery")
    def get_heldout_delivery(slug: str) -> dict[str, Any]:
        """Archived delivery evidence, never a live job or an acceptance decision."""
        try:
            return bench_jobs.heldout_delivery(slug)
        except KeyError as exc:
            raise HTTPException(status_code=404, detail="No held-out delivery archive for this job") from exc

    @router.get("/jobs/{name}")
    def get_job(name: str) -> dict[str, Any]:
        try:
            return bench_jobs.job(name)
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=f"no job {name}") from exc

    @router.get("/jobs/{name}/traces")
    def get_job_traces(name: str) -> dict[str, Any]:
        try:
            return bench_jobs.traces(name)
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=f"no job {name}") from exc
        except FileNotFoundError as exc:
            raise HTTPException(status_code=404, detail=f"no process traces recorded for {name}") from exc

    @router.get("/jobs/{name}/kit/{rel:path}")
    def get_job_kit(name: str, rel: str) -> FileResponse:
        try:
            path, media = bench_jobs.kit_file(name, rel)
        except (KeyError, FileNotFoundError) as exc:
            raise HTTPException(status_code=404, detail=f"no kit file {rel} in {name}") from exc
        return FileResponse(path, media_type=media)

    @router.get("/jobs/{name}/pricing")
    def get_job_pricing(name: str) -> dict[str, Any]:
        """Distributor spot-checks, lifecycle alerts, and cross-job spread audit for a make-it-work job BOM."""
        from . import bom_pricing_audit

        try:
            return bom_pricing_audit.audit_job_by_name(name, repo_root())
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=f"no job {name}") from exc

    @router.get("/renders/{name}")
    def get_render(name: str) -> FileResponse:
        path = _render(name)
        if path is None or not path.is_file():
            raise HTTPException(status_code=404, detail=f"no render {name}")
        return FileResponse(path, media_type="image/jpeg" if path.suffix == ".jpg" else "image/png")

    @router.get("/design-boards")
    def get_design_boards() -> dict[str, Any]:
        """The boards generated through the design loop under projects/design-loop."""
        from .bench_static_export import DESIGN_LOOP_DIR, _design_boards

        return {"boards": _design_boards(repo_root()), "source": DESIGN_LOOP_DIR.as_posix()}

    @router.get("/design-boards/{name}/file/{rel:path}")
    def get_design_board_file(name: str, rel: str) -> FileResponse:
        allowed = {"design.json": "application/json", "preview.png": "image/png",
                   "RESULT.md": "text/markdown", "brief.md": "text/markdown"}
        if rel not in allowed or "/" in name or "\\" in name or name in ("", ".", ".."):
            raise HTTPException(status_code=404, detail=f"no design board file {rel} in {name}")
        path = repo_root() / "projects" / "design-loop" / name / rel
        if not path.is_file():
            raise HTTPException(status_code=404, detail=f"no design board file {rel} in {name}")
        return FileResponse(path, media_type=allowed[rel])

    told: dict[tuple[str, str], list[dict[str, Any]]] = {}  # the examples do not change while HS runs

    def _example(kind: str, name: str) -> Path | None:
        """The folder an example's boards lie in."""
        if "/" in name or "\\" in name or name in ("", ".", ".."):
            raise HTTPException(status_code=404, detail=f"no example {name}")
        root = repo_root() / "projects"
        at = {"board": root / "design-loop" / name, "job": root / "make-it-work" / name / "design", "example": root / "hs-bus-a" / "kicad" if name == "servo-board" else None}.get(kind)
        return at if at is not None and at.is_dir() else None

    def _example_board(kind: str, name: str, path: str) -> Path:
        folder = _example(kind, name)
        board = (folder / path).resolve() if folder else None
        if board is None or folder.resolve() not in board.parents or board.suffix != ".kicad_pcb" or not board.is_file():
            raise HTTPException(status_code=404, detail=f"no board {path} in {name}")
        return board

    @router.get("/circuits/{kind}/{name}")
    def get_example_circuits(kind: str, name: str) -> dict[str, Any]:
        """The circuits of an example, told as a project's are: a ``board`` of the design loop, a recorded ``job``, or the servo board."""
        from . import circuit_explain

        folder = _example(kind, name)
        if folder is None:
            return {"circuits": []}
        if (kind, name) not in told:
            spec = folder / "design.json"
            if kind == "board" and spec.is_file():
                board = folder / f"{name}.kicad_pcb"
                told[kind, name] = [{**circuit_explain.of_spec(json.loads(spec.read_text(encoding="utf-8")), repo_root()), "board": board.name if board.is_file() else None}]
            else:
                told[kind, name] = circuit_explain.of_design(folder)
        return {"circuits": told[kind, name]}

    @router.get("/circuits/{kind}/{name}/geometry")
    def get_example_geometry(kind: str, name: str, path: str = Query(...)) -> dict[str, Any]:
        from .board_geometry import read_board

        return read_board(_example_board(kind, name, path))

    @router.get("/circuits/{kind}/{name}/model")
    def get_example_model(kind: str, name: str, path: str = Query(...)) -> FileResponse:
        """An example's board in 3D, with the published shapes of its parts."""
        from . import builds
        from .state_paths import state_dir

        board = _example_board(kind, name, path)
        try:
            return FileResponse(builds.board_glb(board, state_dir() / "examples"), media_type="model/gltf-binary", headers={"Cache-Control": "no-cache"})
        except Exception as exc:  # noqa: BLE001 - without KiCad, or with a file it does not read, the picture stays
            raise HTTPException(status_code=502, detail=f"The board could not be drawn: {str(exc)[:200]}") from exc

    @router.get("/shapes/{rel:path}")
    def get_shape_file(rel: str) -> Response:
        """The published shapes of common parts, for a board the browser draws by itself (``shape_files``). Without them it gets an empty list, and KiCad draws the board."""
        from . import shape_files

        at = shape_files.kept() / rel
        if not re.fullmatch(r"(?:[A-Za-z0-9_.+-]+/)?[A-Za-z0-9_.,+()\- ]+", rel) or ".." in rel or not at.is_file():
            if rel == "index.json":
                return Response("{}", media_type="application/json")
            raise HTTPException(status_code=404, detail="no such shape")
        return Response(at.read_bytes(), media_type="application/json" if rel.endswith(".json") else "application/octet-stream", headers={"Cache-Control": "private, max-age=86400"})

    @router.get("/circuits/{kind}/{name}/page")
    def get_example_page(kind: str, name: str, path: str = Query(...)) -> Response:
        """An example's board as one page that opens anywhere."""
        from . import board_page

        board = _example_board(kind, name, path)
        known = next((c for c in get_example_circuits(kind, name)["circuits"] if c.get("board") == path and not c.get("failed")), None)
        return board_page.answer(board, title=name.replace("-", " ").replace("_", " "), circuit=known)

    @router.get("/design-boards/{name}/pricing")
    def get_design_board_pricing(name: str) -> dict[str, Any]:
        """Cached JLCPCB/LCSC real part stock & unit-pricing audit for a Design-Loop board."""
        from . import bom_pricing_audit

        if "/" in name or "\\" in name or name in ("", ".", ".."):
            raise HTTPException(status_code=404, detail=f"no design board {name}")
        path = repo_root() / "projects" / "design-loop" / name / "design.json"
        if not path.is_file():
            raise HTTPException(status_code=404, detail=f"no design board {name}")
        spec = json.loads(path.read_text(encoding="utf-8"))
        return bom_pricing_audit.audit_design_board_bom(spec, allow_network=False)

    @router.post("/circuit-check")
    def post_circuit_check(payload: dict[str, Any] = Body(...)) -> dict[str, Any]:
        """HS and the open circuit checkers on one file, on this computer: see ``circuit_check``. ``read``: a fresh Claude reads it too."""
        from .circuit_check import check_text
        from .kicad_design_review import KicadReviewError

        name, text = str((payload or {}).get("name") or ""), str((payload or {}).get("text") or "")
        if not text.strip():
            raise HTTPException(status_code=400, detail="the file is empty")
        others = {str(k): str(v) for k, v in (payload.get("others") or {}).items() if str(k) != name}
        if len(text) + sum(map(len, others.values())) > 20_000_000:
            raise HTTPException(status_code=413, detail="the files are over 20 MB")
        try:
            return check_text(name, text, others, read=payload.get("read") is True)
        except KicadReviewError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc

    @router.get("/ai-status")
    def get_ai_status() -> dict[str, Any]:
        return ai_status()

    @router.post("/ai-assist")
    def post_ai_assist(payload: dict[str, Any] = Body(...)) -> dict[str, Any]:
        question = str((payload or {}).get("question") or "").strip()
        if not question:
            raise HTTPException(status_code=400, detail="question is required")
        action = str((payload or {}).get("action") or "ask").strip()
        context = payload.get("context") if isinstance(payload.get("context"), dict) else None
        system, prompt = _ai_assist_prompt(question, action, context)
        if words := _project_words(payload.get("build")):
            prompt += f"\n\nWhat the project's files say (their content, as they are now; `[cut here` marks a long one, and models and pictures are not given):\n\n{words}"
        lane, until = _web_reader()
        boundary = "An AI's answer is a suggestion. It was not simulated, checked or built."
        if lane is None:
            back = f" The first is back at {allowance.clock(until)}." if until else ""
            return {"ok": False, "error": "used_up", "message": f"Every Gemini account is used up for now.{back} Copy the prompt and ask another assistant.", "claim_boundary": boundary}
        try:
            said = salvage_judge.gemini_ask("neon", lane.split(":")[1], thinking="medium", timeout_s=600)(f"{system}\n\n{prompt}")
        except Exception as exc:  # noqa: BLE001 - no answer is a reported state
            return {"ok": False, "error": "no_answer", "message": f"{_WEB_READERS[lane]} did not answer ({str(exc)[:200]}). Try again, or copy the prompt and ask another assistant.",
                    "claim_boundary": boundary}
        return {"ok": True, "answer": str(said.get("text") or ""), "provider": _WEB_READERS[lane], "model": _NO_CHARGE, "cached": False, "claim_boundary": boundary}

    def receipts():
        return AgentRunReceipts(state_dir() / "agent-runs")

    @router.post("/agent/audit-job")
    def post_agent_audit_job(payload: dict[str, Any] = Body(...)) -> dict[str, Any]:
        """Run HS's deterministic buildability_gate live on an existing make-it-work job."""
        from . import buildability_gate

        name = str((payload or {}).get("job") or "").strip()
        if not name:
            raise HTTPException(status_code=400, detail="job is required")
        try:
            job_dir = bench_jobs._job_dir(name, repo_root())
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=f"no job {name}") from exc
        design_dir = job_dir / "design"
        if not design_dir.is_dir():
            raise HTTPException(status_code=404, detail=f"no design/ folder in {name}")
        return buildability_gate.audit_design(design_dir)

    @router.post("/agent/scaffold")
    def post_agent_scaffold(payload: dict[str, Any] = Body(...)) -> dict[str, Any]:
        """Convert a plain-English hardware prompt into a scoped HS job + mutation-tested acceptance.py."""
        from . import prompt_to_job

        prompt = str((payload or {}).get("prompt") or "").strip()
        if not prompt:
            raise HTTPException(status_code=400, detail="prompt is required")
        second_reader = bool((payload or {}).get("second_reader", False))
        reader_model = str((payload or {}).get("reader_model") or "neon").strip()
        tiebreak_model = str((payload or {}).get("tiebreak_model") or "").strip()
        reader = None
        tiebreak = None
        rule_reader = None
        if second_reader:
            from . import behaviour_reader, request_reader

            def rule_reader(text: str) -> dict[str, Any]:
                return behaviour_reader.read(text, model=reader_model)

            def reader(text: str) -> dict[str, Any]:
                return request_reader.read(text, model=reader_model)
            if tiebreak_model:
                if tiebreak_model == reader_model:
                    raise HTTPException(status_code=400, detail="tiebreak_model must differ from reader_model")

                def tiebreak(text: str) -> dict[str, Any]:
                    return request_reader.read(text, model=tiebreak_model)
        name = str((payload or {}).get("name") or "").strip() or None
        slug = prompt_to_job._slug(name or prompt)
        run_tag = time.strftime("%Y%m%d-%H%M%S")
        out_dir = Path.home() / ".cache" / "hs-agent-jobs" / f"{slug}-{run_tag}"
        return prompt_to_job.scaffold_job(
            prompt,
            out_dir,
            name=name,
            budget_ntd=(payload or {}).get("budget_ntd"),
            budget_usd=(payload or {}).get("budget_usd"),
            verify_mutants=bool((payload or {}).get("verify_mutants", True)),
            reader=reader,
            tiebreak=tiebreak,
            rule_reader=rule_reader,
        )

    @router.post("/agent/fork-job")
    def fork_agent_job(payload: dict[str, Any] = Body(...)) -> dict[str, Any]:
        """Copy the trusted brief and suite only, never mutate a recorded job."""
        name = str(payload.get("job") or "").strip()
        try:
            source = bench_jobs._job_dir(name, repo_root())
        except KeyError as exc:
            raise HTTPException(status_code=404, detail="Unknown recorded job") from exc
        files = [source / n for n in ("brief.md", "acceptance.py")]
        if not all(p.is_file() and not p.is_symlink() for p in files):
            raise HTTPException(status_code=409, detail="Recorded job has no regular brief and acceptance suite")
        root = (state_dir() / "agent-jobs").resolve()
        root.mkdir(parents=True, exist_ok=True)
        target = root / f"{source.name}-{uuid.uuid4().hex[:12]}"
        target.mkdir()
        try:
            for file in files:
                shutil.copy2(file, target / file.name)
        except OSError:
            shutil.rmtree(target)
            raise
        return {"ok": True, "job_dir": str(target), "slug": target.name, "source_job": name,
                "claim_boundary": "Fresh trial from copied brief and suite; no design or prior verdict copied."}

    @router.post("/agent/run")
    def post_agent_run(payload: dict[str, Any] = Body(...)) -> dict[str, Any]:
        """Launch an asynchronous tool-using machine_agent_loop build on a scaffolded job."""
        from . import buildability_gate, machine_agent_loop as al, machine_loop as ml

        job_dir_raw = str((payload or {}).get("job_dir") or "").strip()
        if not job_dir_raw:
            raise HTTPException(status_code=400, detail="job_dir is required")
        job_dir = Path(job_dir_raw).resolve()
        cache_root = (Path.home() / ".cache" / "hs-agent-jobs").resolve()
        trial_root = (state_dir() / "agent-jobs").resolve()
        if not any(job_dir.parent == root for root in (cache_root, trial_root)):
            raise HTTPException(status_code=400, detail="job_dir must be an isolated agent job")
        if not (job_dir / "brief.md").is_file() or not (job_dir / "acceptance.py").is_file():
            raise HTTPException(status_code=404, detail="job_dir missing brief.md or acceptance.py")

        judge_model = str((payload or {}).get("judge_model") or "").strip()
        if judge_model.startswith("claude-api"):
            _refuse_paid("This reader")
        model, account = (str((payload or {}).get(k) or "").strip() for k in ("model", "account"))
        if not model:
            from . import builds

            ready, until = allowance.order([d["id"] for d in builds.designers() if d["id"].startswith("gemini-")])
            if not ready:
                raise HTTPException(status_code=409, detail="Every designer's account is used up for now." + (f" The first is back at {allowance.clock(until)}." if until else ""))
            model, account = ready[0].rsplit(":", 1)
        account = account or "a"
        turns = max(1, min(12, int((payload or {}).get("turns") or 6)))
        submissions = max(1, min(4, int((payload or {}).get("submissions") or 2)))
        timeout_s = max(60, min(900, int((payload or {}).get("timeout_s") or 480)))
        max_judge_usd = max(0.05, min(1.0, float((payload or {}).get("max_judge_usd") or 0.35)))

        run_id = uuid.uuid4().hex[:12]
        state: dict[str, Any] = {
            "id": run_id,
            "state": "running",
            "job_dir": str(job_dir),
            "model": model,
            "account": account,
            "judge_model": judge_model,
            "started_at": time.time(),
            "turns": [],
            "result": None,
            "buildability_gate": None,
            "error": None,
        }
        state["limits"] = {"turns": turns, "submissions": submissions, "timeout_s": timeout_s, "max_judge_usd": max_judge_usd}
        journal = receipts()
        try:
            lease = journal.begin(state)
        except RunConflict as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        except (RunUnavailable, OSError) as exc:
            raise HTTPException(status_code=503, detail="Unable to retain agent run; no worker started.") from exc

        def _worker() -> None:
            def _on_turn(row: dict[str, Any]) -> None:
                state["turns"].append({
                    "turn": row.get("turn"),
                    "kind": row.get("kind"),
                    "requests": row.get("requests"),
                    "ok": row.get("ok"),
                    "failures": row.get("failures"),
                    "grouped": row.get("grouped"),
                    "designer_seconds": row.get("designer_seconds"),
                })
                journal.save(state)

            try:
                designer = ml.agy_designer(model=model, account=account, timeout_s=timeout_s)
                if judge_model.startswith("claude-api:"):
                    j_mod = judge_model.split(":", 1)[1] or "sonnet"
                    judge = al.claude_api_judge(
                        model=j_mod,
                        max_budget_usd=max_judge_usd,
                        timeout_s=min(timeout_s, 180),
                        purpose=f"HS agent loop adversarial judge ({job_dir.name})",
                    )
                elif judge_model:
                    judge = al.agy_judge(judge_model, account, timeout_s=min(timeout_s, 300))
                else:
                    judge = None
                res = al.run_agent_loop(
                    job_dir, designer, turns=turns, submissions=submissions, judge=judge, on_turn=_on_turn
                )
                gate = buildability_gate.audit_design(job_dir / "design") if (job_dir / "design").is_dir() else None
                state.update(state="done", result=res, buildability_gate=gate, finished_at=time.time())
                journal.save(state)
            except Exception as exc:  # noqa: BLE001
                state.update(state="error", result=None, buildability_gate=None,
                             error=f"{type(exc).__name__}: agent execution did not complete.", finished_at=time.time())
                journal.save(state)
            finally:
                os.close(lease)

        try:
            threading.Thread(target=_worker, daemon=True, name=f"hs-agent-{run_id}").start()
        except RuntimeError as exc:
            try:
                state.update(state="error", error="Worker could not start.", finished_at=time.time())
                journal.save(state)
            finally:
                os.close(lease)
            raise HTTPException(status_code=503, detail="Agent worker could not start.") from exc
        return {"id": run_id, "state": "running", "job_dir": str(job_dir), "model": model, "judge_model": judge_model}

    @router.post("/agent/judge")
    def post_agent_judge(payload: dict[str, Any] = Body(...)) -> dict[str, Any]:
        """A second model reads a client job or scaffolded agent job. It is one on a plan that is paid already; ``paid: true`` asks Claude's API."""
        from . import builds, machine_agent_loop as al

        paid = (payload or {}).get("paid") is True or str((payload or {}).get("model") or "").startswith("claude-api")
        if paid:
            _refuse_paid("This reader")

        job_name = str((payload or {}).get("job") or "").strip()
        job_dir_raw = str((payload or {}).get("job_dir") or "").strip()
        if job_name:
            try:
                target_dir = bench_jobs._job_dir(job_name, repo_root())
            except KeyError as exc:
                raise HTTPException(status_code=404, detail=f"no job {job_name}") from exc
        elif job_dir_raw:
            target_dir = Path(job_dir_raw).resolve()
            cache_root = (Path.home() / ".cache" / "hs-agent-jobs").resolve()
            try:
                target_dir.relative_to(cache_root)
            except ValueError as exc:
                raise HTTPException(status_code=400, detail="job_dir must live under ~/.cache/hs-agent-jobs") from exc
        else:
            raise HTTPException(status_code=400, detail="job or job_dir is required")

        if not (target_dir / "brief.md").is_file() or not (target_dir / "design").is_dir():
            raise HTTPException(status_code=404, detail="target missing brief.md or design/")

        model = str((payload or {}).get("model") or "sonnet").removeprefix("claude-api:").strip()
        max_usd = max(0.05, min(1.0, float((payload or {}).get("max_budget_usd") or 0.35)))
        question = str((payload or {}).get("question") or (
            "Audit brief.md and design/ for real-world hardware defects that passing simulations could miss: "
            "donor mismatches, BOM vs wiring/assembly omissions, electrical/thermal margins, and datasheet violations."
        )).strip()
        if paid:
            who, answer = "claude-api", al.claude_api_judge(model=model, max_budget_usd=max_usd, timeout_s=180, purpose=f"HS workbench adversarial audit ({target_dir.name})")(target_dir, question)
        else:
            who, answer = builds.review_design(target_dir, question)
            model = "on a plan that is paid already"
        return {
            "ok": al.blocking_count(answer) is not None,
            "target": target_dir.name,
            "provider": who,
            "model": model,
            "answer": answer,
            "claim_boundary": "Independent AI adversarial review — findings must be verified against datasheets, tools, or bench tests.",
        }

    @router.get("/agent/runs")
    def list_agent_runs() -> dict[str, Any]:
        try:
            return {"runs": [{k: r.get(k) for k in ("id", "state", "job_dir", "model", "started_at", "finished_at")}
                             for r in receipts().list()]}
        except (RunUnavailable, OSError) as exc:
            raise HTTPException(status_code=503, detail="Agent run history unavailable.") from exc

    @router.get("/agent/runs/{run_id}")
    def get_agent_run(run_id: str) -> dict[str, Any]:
        try:
            state = receipts().get(run_id)
        except FileNotFoundError as exc:
            raise HTTPException(status_code=404, detail="Unknown agent run.") from exc
        except (RunUnavailable, OSError) as exc:
            raise HTTPException(status_code=503, detail="Agent receipt unavailable.") from exc
        end = state.get("finished_at") or time.time()
        return {**state, "seconds": round(max(0, end - state["started_at"]), 1)}

    @router.get("/agent/runs/{run_id}/bundle")
    def get_agent_run_bundle(run_id: str) -> Response:
        """Export a finished (or interrupted) isolated agent job as a SHA-256-manifested ZIP bundle."""
        import hashlib
        import io
        import zipfile

        try:
            state = receipts().get(run_id)
        except FileNotFoundError as exc:
            raise HTTPException(status_code=404, detail="Unknown agent run.") from exc
        except (RunUnavailable, OSError) as exc:
            raise HTTPException(status_code=503, detail="Agent receipt unavailable.") from exc

        job_dir_raw = str(state.get("job_dir") or "").strip()
        if not job_dir_raw:
            raise HTTPException(status_code=404, detail="Agent run has no job directory.")
        job_dir = Path(job_dir_raw).resolve()
        cache_root = (Path.home() / ".cache" / "hs-agent-jobs").resolve()
        trial_root = (state_dir() / "agent-jobs").resolve()
        if not any(job_dir.parent == root for root in (cache_root, trial_root)):
            raise HTTPException(status_code=400, detail="Run job directory is outside isolated agent roots.")
        if not job_dir.is_dir():
            raise HTTPException(status_code=404, detail="Agent job directory no longer exists.")

        max_files = 500
        max_bytes = 64 * 1024 * 1024
        collected: list[tuple[str, bytes]] = []
        total_bytes = 0

        def _add_file(arcname: str, path: Path) -> None:
            nonlocal total_bytes
            if path.is_symlink() or not path.is_file():
                return
            resolved = path.resolve()
            if job_dir not in resolved.parents:
                return
            if len(collected) >= max_files:
                raise HTTPException(status_code=413, detail="Bundle exceeds file count limit.")
            size = resolved.stat().st_size
            if total_bytes + size > max_bytes:
                raise HTTPException(status_code=413, detail="Bundle exceeds 64 MiB export limit.")
            data = resolved.read_bytes()
            total_bytes += len(data)
            collected.append((arcname, data))

        for top_name in ("brief.md", "request_reading.json", "function_spec.json", "design_notes.md", "loop_log.jsonl"):
            _add_file(top_name, job_dir / top_name)
        design_dir = job_dir / "design"
        if design_dir.is_dir() and not design_dir.is_symlink():
            for p in sorted(design_dir.rglob("*")):
                if p.is_file() and not p.is_symlink():
                    rel = p.relative_to(job_dir).as_posix()
                    _add_file(rel, p)

        receipt_bytes = json.dumps(state, indent=2, ensure_ascii=False).encode("utf-8")
        collected.append(("run_receipt.json", receipt_bytes))

        manifest = {
            "schema": "hardware_splicer.agent_run_bundle.v1",
            "run_id": state.get("id") or run_id,
            "state": state.get("state"),
            "model": state.get("model"),
            "judge_model": state.get("judge_model"),
            "acceptance_ok": bool((state.get("result") or {}).get("ok")),
            "buildability_gate_ok": (state.get("buildability_gate") or {}).get("ok"),
            "claim_boundary": "Software evidence only — not physically built, tested, or authorized for fabrication or power-on.",
            "files": [
                {"path": name, "bytes": len(data), "sha256": hashlib.sha256(data).hexdigest()}
                for name, data in sorted(collected, key=lambda item: item[0])
            ],
        }
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, mode="w", compression=zipfile.ZIP_DEFLATED) as zf:
            zf.writestr("BUNDLE_MANIFEST.json", json.dumps(manifest, indent=2, ensure_ascii=False))
            for name, data in sorted(collected, key=lambda item: item[0]):
                zf.writestr(name, data)
        safe_id = "".join(ch for ch in str(state.get("id") or run_id) if ch.isalnum() or ch in "-_") or "run"
        return Response(
            content=buf.getvalue(),
            media_type="application/zip",
            headers={
                "Content-Disposition": f'attachment; filename="hs-run-{safe_id}.zip"',
                "X-HS-Claim-Boundary": "software_evidence_only",
            },
        )

    return router
