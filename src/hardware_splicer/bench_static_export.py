"""Export a read-only static snapshot of the Hardware Splicer workbench for zero-install web hosting.

    PYTHONPATH=src python -m hardware_splicer.bench_static_export [--out apps/splice-ui/public/snapshot]

Reads only tracked records (``bench_api``, ``bench_jobs``, ``engineering_toolbelt``, ``projects/design-loop``) and
writes plain JSON plus static assets so ``apps/splice-ui`` can run on GitHub Pages or Cloudflare Pages without a live
``hs-serve`` backend.
"""
from __future__ import annotations

import argparse
import json
import shutil
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from . import bench_api, bench_jobs, bom_pricing_audit, engineering_toolbelt
from .state_paths import repo_root

DESIGN_LOOP_DIR = Path("projects") / "design-loop"
MAX_MODEL_BYTES = 12 * 1024 * 1024


def _write_json(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")


def _copy_if_exists(src: Path | None, dst: Path, *, max_bytes: int | None = None) -> bool:
    if src is None or not src.is_file():
        return False
    if max_bytes is not None and src.stat().st_size > max_bytes:
        return False
    dst.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(src, dst)
    return True


def _board_headline(result_md: Path) -> str:
    if not result_md.is_file():
        return ""
    for line in result_md.read_text(encoding="utf-8", errors="replace").splitlines():
        s = line.strip()
        if s.startswith("# "):
            return s[2:].strip()
    return ""


def _design_boards(root: Path) -> list[dict[str, Any]]:
    base = root / DESIGN_LOOP_DIR
    if not base.is_dir():
        return []
    boards: list[dict[str, Any]] = []
    for d in sorted(base.iterdir()):
        design_path = d / "design.json"
        if not d.is_dir() or not design_path.is_file():
            continue
        try:
            spec = json.loads(design_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        board = spec.get("board") or {}
        outline = board.get("outline_mm")
        size_mm = None
        if isinstance(outline, list) and len(outline) == 4:
            size_mm = [round(float(outline[2]) - float(outline[0]), 1), round(float(outline[3]) - float(outline[1]), 1)]
        result_path = d / "RESULT.md"
        brief_path = d / "brief.md"
        boards.append({
            "name": d.name,
            "title": spec.get("title") or _board_headline(result_path) or d.name,
            "parts_count": len(spec.get("parts") or []),
            "nets_count": len(spec.get("nets") or {}),
            "size_mm": size_mm,
            "has_preview": (d / "preview.png").is_file(),
            "has_result": result_path.is_file(),
            "has_brief": brief_path.is_file(),
            "source": (DESIGN_LOOP_DIR / d.name).as_posix(),
        })
    return boards


def _export_heldout_deliveries(out: Path, repo: Path, job_listing: dict[str, Any]) -> None:
    for item in job_listing.get("heldout_jobs", []):
        slug = item["name"]
        try:
            delivery = bench_jobs.heldout_delivery(slug, repo)
        except Exception:
            # An optional archive must not block exporting the other jobs. Keep
            # every indexed slug addressable, without exposing filesystem errors.
            delivery = {"name": slug, "title": item["title"], "runs": [],
                        "error": "Archived delivery record unavailable."}
        _write_json(out / "heldout-jobs" / slug / "delivery.json", delivery)


def export_snapshot(
    out_dir: Path | str,
    *,
    root: Path | None = None,
    include_models: bool = True,
    allow_pricing_network: bool = False,
) -> dict[str, Any]:
    """Write a complete static snapshot of workbench records into ``out_dir`` and return its manifest."""
    repo = (root or repo_root()).resolve()
    out = Path(out_dir).resolve()
    if out.exists():
        shutil.rmtree(out)
    out.mkdir(parents=True, exist_ok=True)

    # 1. Tools & external tool registry
    tools = [{"name": t.name, "description": t.description, "input_schema": t.schema}
             for t in engineering_toolbelt.tool_specs()]
    _write_json(out / "tools.json", tools)
    ext_env = engineering_toolbelt.call("hs_external_tools", {})
    external_tools = (ext_env.get("result") or {}).get("tools") or []
    _write_json(out / "external_tools.json", external_tools)

    # 2. Spine, measures, board, tour, machine story, static AI status
    spine_data = bench_api.spine()
    if not include_models and isinstance(spine_data.get("run"), dict):
        spine_data = {**spine_data, "run": {**spine_data["run"], "model": False}}
    _write_json(out / "spine.json", spine_data)
    _write_json(out / "measures.json", bench_api.measures())
    _write_json(out / "ai_status.json", {
        "mode": "static",
        "provider_mode": "static_browser",
        "configured": False,
        "cost_model": "zero-backend browser scoper + copyable AI agent handoff",
        "claim_boundary": "Static showcase mode: local deterministic brief scoping and prompt handoff only. Start hs-serve locally for live Claude/Gemini CLI assistance.",
    })
    paths = bench_api._paths()
    board_path = paths["run"] / bench_api.BOARD_FILE
    if board_path.is_file():
        _write_json(out / "board.json", {**bench_api.read_board(board_path), "source": bench_api._rel(board_path)})
    tour_path = paths["run"] / "tour.json"
    tour_data = bench_api._load(tour_path)
    if tour_data is not None:
        _write_json(out / "tour.json", {**tour_data, "source": bench_api._rel(tour_path)})
    machine_data = {**bench_api.build_story(repo), "models_included": include_models}
    _write_json(out / "machine.json", machine_data)

    for rev in bench_api.ARM_MODELS:
        try:
            _write_json(out / "kinematics" / f"{rev}.json", bench_api.read_kinematics(repo, rev))
        except (KeyError, FileNotFoundError):
            pass
        if include_models:
            _copy_if_exists(repo / bench_api.ARM_MODELS[rev], out / "models" / f"arm-{rev}.glb",
                            max_bytes=MAX_MODEL_BYTES)
    if include_models:
        _copy_if_exists(paths["run"] / "renders" / bench_api.MODEL_FILE, out / "models" / "board.glb",
                        max_bytes=MAX_MODEL_BYTES)
    for rname in (*bench_api.RENDER_FILES, *bench_api.PICTURE_FILES):
        _copy_if_exists(bench_api._render(rname), out / "renders" / f"{rname}.png")

    # 3. Make-it-work client jobs (summaries, full details, traces, kit files, pricing audits)
    job_listing = bench_jobs.jobs(repo)
    _export_heldout_deliveries(out, repo, job_listing)
    _write_json(out / "jobs.json", job_listing)
    peer_boms: dict[str, list[dict[str, Any]]] = {}
    job_details: dict[str, dict[str, Any]] = {}
    for item in job_listing["jobs"]:
        jname = item["name"]
        detail = bench_jobs.job(jname, repo)
        job_details[jname] = detail
        peer_boms[jname] = detail.get("bom") or []

    for item in job_listing["jobs"]:
        jname = item["name"]
        detail = job_details[jname]
        _write_json(out / "jobs" / f"{jname}.json", detail)
        _write_json(
            out / "jobs" / jname / "pricing.json",
            bom_pricing_audit.audit_industrial_bom(detail.get("bom") or [], job_name=jname, peer_boms=peer_boms),
        )
        if detail.get("traces"):
            try:
                _write_json(out / "jobs" / jname / "traces.json", bench_jobs.traces(jname, repo))
            except FileNotFoundError:
                pass
        for kf in detail.get("kit") or []:
            try:
                src, _ = bench_jobs.kit_file(jname, kf["path"], repo)
            except FileNotFoundError:
                continue
            _copy_if_exists(src, out / "jobs" / jname / "kit" / kf["path"])

    # 4. Design-loop generated boards for in-browser preflight & showcase
    boards = _design_boards(repo)
    _write_json(out / "design_boards.json", {"boards": boards, "source": DESIGN_LOOP_DIR.as_posix()})
    for b in boards:
        bname = b["name"]
        bdir = repo / DESIGN_LOOP_DIR / bname
        design_file = bdir / "design.json"
        _copy_if_exists(design_file, out / "design_boards" / bname / "design.json")
        _copy_if_exists(bdir / "preview.png", out / "design_boards" / bname / "preview.png")
        _copy_if_exists(bdir / "RESULT.md", out / "design_boards" / bname / "RESULT.md")
        _copy_if_exists(bdir / "brief.md", out / "design_boards" / bname / "brief.md")
        try:
            spec = json.loads(design_file.read_text(encoding="utf-8"))
            pcb_pricing = bom_pricing_audit.audit_design_board_bom(spec, allow_network=allow_pricing_network)
        except (OSError, json.JSONDecodeError, ValueError, RuntimeError):
            pcb_pricing = None
        if pcb_pricing is not None:
            _write_json(out / "design_boards" / bname / "pricing.json", pcb_pricing)

    manifest = {
        "schema": "hardware_splicer.bench_snapshot.v1",
        "generated_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "jobs": len(job_listing["jobs"]),
        "design_boards": len(boards),
        "tools": len(tools),
        "external_tools": len(external_tools),
        "models_included": include_models,
        "claim_boundary": "Static snapshot of recorded Hardware Splicer runs. Simulated and checked in software, not physically built.",
    }
    _write_json(out / "meta.json", manifest)
    return manifest


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--out", default="apps/splice-ui/public/snapshot", help="Output folder for the static snapshot")
    ap.add_argument("--no-models", action="store_true", help="Skip copying .glb 3D models")
    ap.add_argument("--fetch-jlcparts", action="store_true", help="Fetch live JLCPCB/LCSC catalogue if cache is absent")
    args = ap.parse_args(argv)
    manifest = export_snapshot(args.out, include_models=not args.no_models, allow_pricing_network=args.fetch_jlcparts)
    print(json.dumps(manifest, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
