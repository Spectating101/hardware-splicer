"""``/v1/builds``: start a build, follow it, and take away what it made. Logic lives in ``builds``."""
from __future__ import annotations

import threading
from pathlib import Path
from typing import Any

from fastapi import APIRouter, Body, Depends, HTTPException, Query
from fastapi.responses import FileResponse, JSONResponse, Response

from . import allowance, build_draft, build_flow, build_time, builds, buy_check, claude_designer, design_sizes, device_names, kept_projects, not_finished, own_fault, papers, project_words, second_reading, splice_joins, splice_record, work_api, work_session, worth_api
from .agent_run_receipts import RunConflict, RunUnavailable

ROW = ("id", "title", "state", "stage", "started_at", "finished_at", "error")


def _state(build_id: str) -> dict[str, Any]:
    try:
        return builds.receipts().get(build_id)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail="No build with that id.") from exc
    except (RunUnavailable, OSError) as exc:
        raise HTTPException(status_code=503, detail="This build's record cannot be read.") from exc


def _job(build_id: str) -> Path:
    return Path(_live(build_id)["job_dir"])


def _live(build_id: str) -> dict[str, Any]:
    """The project as an agent and the person have it on the desk now, where that has changes that are not kept yet."""
    return work_api.live(_state(build_id))


def _made(call, *args):
    try:
        return call(*args)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail="That file is not part of this build.") from exc
    except builds.BuildError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except Exception as exc:  # noqa: BLE001 - a converter that fails is reported, with its last line
        raise HTTPException(status_code=502, detail=f"The model could not be converted: {str(exc)[:300]}") from exc


def _looked(what: str, look: Any, none: dict[str, Any], about: str) -> dict[str, Any]:
    """What a check says; where HS breaks over it, that is the answer (``broke``), so that the page can say it in red and nobody takes silence for a clean look."""
    try:
        return look()
    except HTTPException:
        raise
    except Exception as exc:  # noqa: BLE001 - told, with the trace in a file
        return {**none, "broke": own_fault.said(what, exc, about)}


def _public(state: dict[str, Any]) -> dict[str, Any]:
    reading = second_reading.of(state)
    return {k: v for k, v in state.items() if k != "job_dir"} | {"reading": reading, "request_reading": state.get("reading"), "open_points": not_finished.open_points(work_api.live(state), reading), "folder": state["job_dir"], "maps": builds.maps_of(state), "picture": builds.pictured(state), "picture_state": builds.picture_state(state), "status": build_flow.status(state),
        "handed": build_flow.handed(state), "took": build_time.so_far(state, build_time.past(builds.every()[0])) if state.get("state") == "running" else None, "move_says": build_time.move_says(state), "claude_says": claude_designer.spent_says(state.get("claude"))}


def _designers() -> tuple[list[dict[str, Any]], float | None]:
    meters = allowance.read()
    rows = [{**d, **{k: v for k, v in allowance.lane(d["id"], meters).items() if k != "id"}} for d in builds.designers()]
    return rows, allowance.order([d["id"] for d in rows], None, meters)[1]


def _with_sizes(build_id: str) -> Path:
    state = _state(build_id)
    folder = Path(state["job_dir"]) / kept_projects.FOLDER
    if not state.get("kept") or not (folder / design_sizes.FILE).is_file():
        raise HTTPException(status_code=404, detail="This design has no file of its sizes.")
    return folder


def create_builds_router() -> APIRouter:
    router = APIRouter(prefix="/v1/builds", tags=["builds"])
    changing = threading.Lock()  # drawing takes the whole machine: one at a time

    def sized(call, *args):
        try:
            return call(*args)
        except (design_sizes.SizesError, builds.BuildError) as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        except (RuntimeError, TimeoutError, OSError) as exc:
            raise HTTPException(status_code=502, detail=f"The change could not be drawn: {str(exc)[:300]}") from exc

    build_flow.watch()
    router.include_router(worth_api.create_worth_router(_live))

    @router.get("")
    def list_builds() -> dict[str, Any]:
        """Every build and kept project in the order to show them; ``fold`` marks old drafts that came to nothing."""
        rows, unreadable = builds.every()
        rows_by_age = rows
        rows = kept_projects.in_order(rows)
        pictures = {r["id"]: builds.pictured(r) for r in rows}
        designers, can_start_at = _designers()
        return {"designers": designers, "can_start_at": can_start_at, "takes": build_time.past(rows_by_age)["short"], "unreadable": unreadable,
                "builds": [{k: r.get(k) for k in ROW} | {"ok": (r.get("result") or {}).get("ok"), **builds.coverage(r), "picture": pictures[r["id"]], "picture_state": builds.picture_state(r), "outlined": builds.outlines(r), "status": build_flow.status(r),
                            "pins": [] if pictures[r["id"]] else builds.glance(r),
                            "have": [h["name"] for h in (r.get("request") or {}).get("have") or []],
                            "fold": kept_projects.folded(r), **(kept_projects.row(r) if r.get("kept") else {})} for r in rows]}

    @router.post("")
    def post_build(payload: dict[str, Any] = Body(...)) -> dict[str, Any]:
        try:
            state = builds.start(payload)
            return _public(state) | (work_api.first_words(state, payload) if payload.get("work") == "session" else {})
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
            state = kept_projects.keep(folder)
            kept_projects.warm(state)
            return _public(state)
        except kept_projects.NotAProject as exc:
            return JSONResponse({"detail": str(exc), "problems": exc.problems}, status_code=422)
        except (RunUnavailable, OSError) as exc:
            raise HTTPException(status_code=503, detail=f"The project could not be kept: {exc}") from exc

    @router.post("/salvage")
    def post_salvage(payload: dict[str, Any] = Body(...)) -> dict[str, Any]:
        """What each thing is and gives. ``names``: names, or {name, kind} with the kind a person picked; ``kinds`` in the answer is what can be picked."""
        names = payload.get("names")
        named = [n if isinstance(n, dict) else {"name": n} for n in names] if isinstance(names, list) else []
        if not isinstance(names, list) or len(names) > 40 or not all(isinstance(n.get("name"), str) and len(n["name"]) <= 160 and isinstance(n.get("kind") or "", str) for n in named):
            raise HTTPException(status_code=422, detail="names must be a list of up to 40 short names")
        try:
            return {"items": builds.salvage(named), "kinds": device_names.kinds()}
        except device_names.KindError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc

    @router.post("/reading")
    def post_reading(payload: dict[str, Any] = Body(...)) -> dict[str, Any]:
        """What a request and the things a person has come to before anything is started: which parts of each device the tests will hold it to
        be without, and what then joins what. The rest is "not said yet" until the request is read. At once; nothing is kept and no model is asked."""
        goal = payload.get("goal") or ""
        if not isinstance(goal, str) or len(goal) > 6000:
            raise HTTPException(status_code=422, detail="goal must be a text of at most 6,000 characters")
        try:
            return builds.reading(goal, payload.get("have"))
        except builds.BuildError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc

    @router.get("/designers/claude")
    def about_claude() -> dict[str, Any]:
        """Whether Claude Code on the owner's plan may design, whether it can without costing anything, and what turning it on means."""
        return claude_designer.about()

    @router.post("/designers/claude")
    def turn_claude(payload: dict[str, Any] = Body(...)) -> dict[str, Any]:
        if "floor" in payload:  # how much of the five hours stays the person's own
            try:
                claude_designer.set_floor(payload["floor"])
            except ValueError as exc:
                raise HTTPException(status_code=422, detail=str(exc)) from exc
            if "on" not in payload:
                return claude_designer.about()
        if not isinstance(payload.get("on"), bool):
            raise HTTPException(status_code=422, detail="on must be true or false")
        if payload["on"] and not (about := claude_designer.about())["can"]:
            raise HTTPException(status_code=409, detail=about["why"])
        claude_designer.turn(payload["on"])
        return claude_designer.about()

    @router.get("/agents", dependencies=[Depends(work_api._from_here)])
    def get_agents() -> dict[str, Any]:
        """Who can work on a new project here, so that the person sees a name before they begin."""
        return {"agents": work_api.may_work()}

    @router.get("/{build_id}")
    def get_build(build_id: str) -> dict[str, Any]:
        return _public(_state(build_id))

    @router.post("/{build_id}/stop")
    def stop_build(build_id: str) -> dict[str, Any]:
        _state(build_id)
        builds.stop(build_id)
        return {"ok": True, "note": "It stops when the step it is on ends."}

    def acted(call, *args, **how) -> dict[str, Any]:
        try:
            return call(*args, **how)
        except builds.BuildError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        except RunConflict as exc:
            raise HTTPException(status_code=409, detail="This one is already going.") from exc
        except (RunUnavailable, RuntimeError, OSError) as exc:
            raise HTTPException(status_code=503, detail="HS could not do that just now. Try it again.") from exc

    @router.post("/{build_id}/answer")
    def answer_build(build_id: str, payload: dict[str, Any] = Body(...)) -> dict[str, Any]:
        _state(build_id)
        return _public(acted(build_flow.answer, build_id, payload.get("answers"), payload.get("lines")))

    @router.post("/{build_id}/change")
    def change_build(build_id: str, payload: dict[str, Any] = Body(...)) -> dict[str, Any]:
        _state(build_id)
        return _public(acted(build_flow.change, build_id, payload.get("lines")))

    @router.post("/{build_id}/now")
    def go_on_now(build_id: str) -> dict[str, Any]:
        """Go on with a build that waits, was stopped or cut short, or does not pass yet, from where it is."""
        _state(build_id)
        return _public(acted(build_flow.now, build_id))

    @router.post("/{build_id}/own-agent")
    def to_own_agent(build_id: str) -> dict[str, Any]:
        _state(build_id)
        return acted(build_flow.own_agent, build_id)

    @router.post("/{build_id}/hand-back")
    def from_own_agent(build_id: str) -> dict[str, Any]:
        _state(build_id)
        return _public(acted(build_flow.hand_back, build_id, wait=False))

    @router.post("/{build_id}/restore")
    def restore_version(build_id: str) -> dict[str, Any]:
        """Make an older version of a kept project the newest one again."""
        _state(build_id)
        try:
            return _public(kept_projects.restore(build_id))
        except builds.BuildError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc

    @router.get("/{build_id}/made")
    def get_made(build_id: str) -> dict[str, Any]:
        state = _live(build_id)
        if state.get("live"):
            if not state.get("kept"):
                return {**builds.deliverables(state), "live": True}
            try:
                return {**kept_projects.made(state), "live": True}
            except kept_projects.NotAProject as exc:  # in the middle of a change: the version last kept, and why
                return {**_made(kept_projects.made, _state(build_id)), "live": False, "live_problems": exc.problems}
        if state.get("kept"):
            kept_projects.warm(state)
            return _made(kept_projects.made, state)
        return builds.deliverables(build_draft.with_last_tests(state))

    @router.get("/{build_id}/wiring")
    def get_wiring(build_id: str) -> dict[str, Any]:
        """Each connection of the design held to what the boards' pins give and stand, and what HS knows of each board. By rule, in a second."""
        from . import board_wiring

        job = _job(build_id)
        return _looked("the wiring", lambda: board_wiring.for_page(job), {"connections": 0, "rows": [], "parts": [], "facts": {}, "wrong": 0, "ask": 0}, build_id)

    @router.get("/{build_id}/playback")
    def get_playback(build_id: str) -> dict[str, Any]:
        """What HS's own simulation of this design did, as it was written down (``playback``); ``ran`` is false, with why, where there is none. Nothing is simulated here."""
        from . import playback

        job = _job(build_id)
        return _looked("the playback", lambda: playback.kept(job) or {"ran": False, "why": "HS has kept no run of this design"}, {"ran": False}, build_id)

    @router.get("/{build_id}/stage.glb")
    def get_stage(build_id: str) -> FileResponse:
        """The finished design drawn for the stage, its bodies named as in its assembly: ``stage.glb`` in the design's own folder, so that it is kept, copied and restored with it."""
        from .design_papers import home as _design

        path = _design(_job(build_id)) / "stage.glb"
        if not path.is_file():
            raise HTTPException(status_code=404, detail="Nobody has drawn this design for the stage yet.")
        return FileResponse(path, media_type="model/gltf-binary", headers={"Cache-Control": "no-cache"})

    @router.get("/{build_id}/sizes")
    def get_sizes(build_id: str) -> dict[str, Any]:
        """The figures of a design that has a sizes file: which can be set, what follows, and what each piece is called in the model."""
        state = _state(build_id)
        if state.get("kept") and not (Path(state["job_dir"]) / kept_projects.FOLDER / design_sizes.FILE).is_file():
            return {"sizes": [], "says": "This design has no file of its sizes."}  # most have none: that is an answer, not an error
        folder = _with_sizes(build_id)
        return {k: v for k, v in sized(design_sizes.look, folder).items() if k != "folder"}

    @router.post("/{build_id}/sizes")
    def post_sizes(build_id: str, payload: dict[str, Any] = Body(...)) -> dict[str, Any]:
        """Change figures of a kept project. The version asked about stays as it is; the change is its next version."""
        _with_sizes(build_id)
        to = payload.get("set")
        if not isinstance(to, dict) or not to:
            raise HTTPException(status_code=422, detail="Say which figure to change: {\"set\": {\"ring.bore\": 155}}")
        if not changing.acquire(blocking=False):
            raise HTTPException(status_code=409, detail="Another change is being made. Wait for it, then try again.")
        try:
            record, answer = sized(design_sizes.change_kept, _state(build_id), to)
        finally:
            changing.release()
        return {"id": record["id"], "version": record.get("version"), "answer": answer}

    @router.get("/{build_id}/before-buying")
    def get_before_buying(build_id: str) -> dict[str, Any]:
        """The last check before buying of this project, whether it has changed since, and whether one is being made."""
        return buy_check.look_build(_live(build_id), builds.receipts().get)

    @router.get("/{build_id}/before-buying/beside/{name}")
    def get_beside(build_id: str, name: str) -> FileResponse:
        """A bought part's shop photograph with our 3D model of it, from the same angle."""
        at = buy_check.photo_of_build(_live(build_id), name)
        if at is None:
            raise HTTPException(status_code=404, detail="There is no such picture.")
        return FileResponse(at, media_type="image/jpeg", headers={"Cache-Control": "no-cache"})

    @router.post("/{build_id}/before-buying")
    def post_before_buying(build_id: str) -> dict[str, Any]:
        """Hold every bought part against its shop page and have a fresh Claude read the design; minutes, in the background."""
        state = _live(build_id)
        if state["state"] == "running":
            raise HTTPException(status_code=409, detail="Wait for the design to finish; its parts can still change.")
        try:
            buy_check.start_build(state)
        except OSError as exc:
            raise HTTPException(status_code=503, detail="HS could not start the check.") from exc
        return buy_check.look_build(state, builds.receipts().get)

    @router.get("/{build_id}/splice")
    def get_splice(build_id: str) -> dict[str, Any]:
        """What the project says about its own splice: old devices, bodies, parts taken from a map, joins. Empty lists when nobody said."""
        return splice_record.shown(_job(build_id))

    @router.put("/{build_id}/splice")
    def put_splice(build_id: str, payload: dict[str, Any] = Body(...)) -> dict[str, Any]:
        state = _state(build_id)
        try:
            if bad := splice_joins.refused(splice_record.checked(payload), (state.get("request") or {}).get("have"), builds.maps_of(state)):
                raise HTTPException(status_code=409, detail=f"{bad[0]['a']} is not joined to {bad[0]['b']}: {bad[0]['says']}")
            if work_session.begun(state) and (session := work_session.of(state)).meta.get("build") == build_id:
                session.joined(payload)
                return splice_record.shown(session.desk)
            job = Path(state["job_dir"])
            splice_record.save(job, payload)
            papers.looked_anew(job, "joins")
            return splice_record.shown(job)
        except splice_record.BadRecord as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc

    @router.get("/{build_id}/joins")
    def get_joins(build_id: str) -> dict[str, Any]:
        """What the parts out of old devices still need here, who could give it, and whether that fits."""
        state = _live(build_id)
        return splice_joins.of_job(state, builds.maps_of(state), builds.root() / build_id)

    @router.get("/{build_id}/words")
    def get_words(build_id: str) -> dict[str, Any]:
        """What the project's files say, as one text for an assistant that cannot open them, and which files that is."""
        return project_words.contents(_state(build_id))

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
        return FileResponse(_made(builds.model_glb, job / build_draft.FOLDER if draft else job, path), media_type="model/gltf-binary", headers={"Cache-Control": "no-cache"})  # the file behind an address changes while it is worked on

    @router.get("/{build_id}/board")
    def get_board(build_id: str, path: str = Query(...)) -> dict[str, Any]:
        """A circuit board of the build as drawn geometry, for the view that lifts its layers apart."""
        return _made(builds.board_geometry, _job(build_id), path)

    @router.get("/{build_id}/circuits")
    def get_circuits(build_id: str) -> dict[str, Any]:
        """The design's circuits: what each component is for, where its pins go, and how the power runs. Worked out from the connections alone."""
        return _made(builds.circuits, _job(build_id))

    @router.get("/{build_id}/page")
    def get_page(build_id: str, path: str = Query(...)) -> Response:
        """A circuit board of the build as one page that opens anywhere: its 3D model, a walk through it, and what every component does."""
        from . import board_page

        job = _job(build_id)
        _made(builds.board_geometry, job, path)  # says what is wrong with an address that is no board
        known = next((c for c in _made(builds.circuits, job)["circuits"] if c.get("board") == path and not c.get("failed")), None)
        return board_page.answer(builds.file_path(job, path), circuit=known)

    @router.get("/{build_id}/outlined")
    def get_outlined(build_id: str, path: str = Query(...)) -> FileResponse:
        """A model of the build as an outlined drawing, small enough for a page of them."""
        return FileResponse(_made(builds.outlined, _job(build_id), path), media_type="image/png")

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
