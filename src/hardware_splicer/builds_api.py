"""``/v1/builds``: start a build, follow it, and take away what it made. Logic lives in ``builds``."""
from __future__ import annotations

from pathlib import Path
from typing import Any

from fastapi import APIRouter, Body, HTTPException, Query
from fastapi.responses import FileResponse, JSONResponse

from . import build_draft, builds, kept_projects
from .agent_run_receipts import RunUnavailable

ROW = ("id", "title", "state", "stage", "started_at", "finished_at", "error")


def _state(build_id: str) -> dict[str, Any]:
    try:
        return builds.receipts().get(build_id)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail="No build with that id.") from exc
    except (RunUnavailable, OSError) as exc:
        raise HTTPException(status_code=503, detail="This build's record cannot be read.") from exc


def _job(build_id: str) -> Path:
    return Path(_state(build_id)["job_dir"])


def _made(call, *args):
    try:
        return call(*args)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail="That file is not part of this build.") from exc
    except builds.BuildError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except Exception as exc:  # noqa: BLE001 - a converter that fails is reported, with its last line
        raise HTTPException(status_code=502, detail=f"The model could not be converted: {str(exc)[:300]}") from exc


def _public(state: dict[str, Any]) -> dict[str, Any]:
    return {k: v for k, v in state.items() if k != "job_dir"} | {"folder": state["job_dir"], "picture": builds.pictured(state), "picture_state": builds.picture_state(state)}


def create_builds_router() -> APIRouter:
    router = APIRouter(prefix="/v1/builds", tags=["builds"])

    @router.get("")
    def list_builds() -> dict[str, Any]:
        """Every build and kept project in the order to show them; ``fold`` marks old drafts that came to nothing."""
        rows, unreadable = builds.every()
        rows = kept_projects.in_order(rows)
        pictures = {r["id"]: builds.pictured(r) for r in rows}
        return {"designers": list(builds.DESIGNERS), "unreadable": unreadable,
                "builds": [{k: r.get(k) for k in ROW} | {"ok": (r.get("result") or {}).get("ok"), **builds.coverage(r), "picture": pictures[r["id"]], "picture_state": builds.picture_state(r),
                            "pins": [] if pictures[r["id"]] else builds.glance(r),
                            "have": [h["name"] for h in (r.get("request") or {}).get("have") or []],
                            "fold": kept_projects.folded(r), **(kept_projects.row(r) if r.get("kept") else {})} for r in rows]}

    @router.post("")
    def post_build(payload: dict[str, Any] = Body(...)) -> dict[str, Any]:
        try:
            return _public(builds.start(payload))
        except builds.BuildError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        except (RunUnavailable, RuntimeError, OSError) as exc:
            raise HTTPException(status_code=503, detail="The build could not start.") from exc

    @router.post("/keep", response_model=None)
    def post_keep(payload: dict[str, Any] = Body(...)) -> dict[str, Any] | JSONResponse:
        """Keep a finished design made elsewhere: a folder on this machine with ``project.json`` at its top."""
        folder = payload.get("folder")
        if not isinstance(folder, str) or not Path(folder).expanduser().is_absolute():
            raise HTTPException(status_code=422, detail="folder must be the whole path of a folder on this machine.")
        try:
            return _public(kept_projects.keep(folder))
        except kept_projects.NotAProject as exc:
            return JSONResponse({"detail": str(exc), "problems": exc.problems}, status_code=422)
        except (RunUnavailable, OSError) as exc:
            raise HTTPException(status_code=503, detail=f"The project could not be kept: {exc}") from exc

    @router.post("/salvage")
    def post_salvage(payload: dict[str, Any] = Body(...)) -> dict[str, Any]:
        names = payload.get("names")
        if not isinstance(names, list) or len(names) > 40 or not all(isinstance(n, str) and len(n) <= 160 for n in names):
            raise HTTPException(status_code=422, detail="names must be a list of up to 40 short names")
        return {"items": builds.salvage(names)}

    @router.get("/{build_id}")
    def get_build(build_id: str) -> dict[str, Any]:
        return _public(_state(build_id))

    @router.post("/{build_id}/stop")
    def stop_build(build_id: str) -> dict[str, Any]:
        _state(build_id)
        builds.stop(build_id)
        return {"ok": True, "note": "It stops when the step it is on ends."}

    @router.get("/{build_id}/made")
    def get_made(build_id: str) -> dict[str, Any]:
        state = _state(build_id)
        return _made(kept_projects.made, state) if state.get("kept") else builds.deliverables(build_draft.with_last_tests(state))

    @router.get("/{build_id}/progress")
    def get_progress(build_id: str) -> dict[str, Any]:
        """What there is of a design while it is still being made."""
        return build_draft.progress(_state(build_id))

    @router.post("/{build_id}/measured")
    def post_measured(build_id: str, payload: dict[str, Any] = Body(...)) -> dict[str, Any]:
        state = _state(build_id)
        if state["state"] == "running":
            raise HTTPException(status_code=409, detail="Wait for the design to finish; what to measure can still change.")
        return {"measure_first": _made(builds.record_measurements, state, payload.get("values"))}

    @router.get("/{build_id}/file")
    def get_file(build_id: str, path: str = Query(...)) -> FileResponse:
        found = _made(builds.file_path, _job(build_id), path)
        # sent as a download: a design's SVG or HTML must not run as a page of this server
        return FileResponse(found, media_type="application/octet-stream", filename=found.name,
                            headers={"X-Content-Type-Options": "nosniff"})

    @router.get("/{build_id}/model")
    def get_model(build_id: str, path: str = Query(...), draft: bool = Query(False)) -> FileResponse:
        job = _job(build_id)
        return FileResponse(_made(builds.model_glb, job / build_draft.FOLDER if draft else job, path), media_type="model/gltf-binary")

    @router.get("/{build_id}/board")
    def get_board(build_id: str, path: str = Query(...)) -> dict[str, Any]:
        """A circuit board of the build as drawn geometry, for the view that lifts its layers apart."""
        return _made(builds.board_geometry, _job(build_id), path)

    @router.get("/{build_id}/picture")
    def get_picture(build_id: str, path: str = Query(...), small: bool = Query(False)) -> FileResponse:
        if small:
            return FileResponse(_made(builds.card_picture, _job(build_id), path), media_type="image/jpeg")
        found = _made(builds.picture_png, _job(build_id), path)
        return FileResponse(found, media_type=builds.PICTURE_TYPES[found.suffix.lower()])

    @router.get("/{build_id}/cad")
    def get_cad(build_id: str, path: str = Query(...)) -> dict[str, Any]:
        return {"path": path, "document": _made(builds.cad_document, _job(build_id), path)}

    @router.post("/{build_id}/cad")
    def post_cad(build_id: str, payload: dict[str, Any] = Body(...)) -> dict[str, Any]:
        path, document = payload.get("path"), payload.get("document")
        if not isinstance(path, str) or not isinstance(document, str):
            raise HTTPException(status_code=422, detail="path and document are required")
        return _made(builds.save_edit, _job(build_id), path, document)

    @router.get("/{build_id}/bundle")
    def get_bundle(build_id: str) -> FileResponse:
        state = _state(build_id)
        return FileResponse(_made(builds.bundle, state), media_type="application/zip", filename=f"hs-{state['slug'] if state.get('kept') else f'build-{build_id}'}.zip")

    return router
