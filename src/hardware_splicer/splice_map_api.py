"""``/v1/splice-maps``: which devices have a map, what one says, and questions to them. Answers come from ``splice_ask``; ``/making`` has a device looked up (``map_maker``)."""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Body, HTTPException, Query
from fastapi.responses import FileResponse

from . import claude_designer, device_names, map_maker, splice_ask
from .splice_map import drawn, drawn_piece, maps


def _answered(args: dict[str, Any]) -> dict[str, Any]:
    try:
        found = splice_ask.answer(args)
    except splice_ask.AskError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from None
    return {**found, "headline": splice_ask.headline(found)}


def create_splice_map_router() -> APIRouter:
    router = APIRouter(prefix="/v1/splice-maps", tags=["splice maps"])

    @router.get("")
    def list_maps() -> dict[str, Any]:
        return {"maps": [{"id": m["id"], **({"made_by": m["made_by"]} if m.get("made_by") else {}), "name": m["name"], "start": device_names.start_from(m), "covers": m["covers"], "gives": sorted({g for x in m["modules"] for g in x["gives"]}), "modules": len(m["modules"]),
                          "splices": len(m["splices"]), "open": len(m["open"])} for m in maps().values()]}

    @router.get("/ask")
    def ask(q: str = Query(min_length=3, max_length=400)) -> dict[str, Any]:
        return _answered({"ask": q})

    @router.post("/ask")
    def ask_by_field(question: dict[str, Any] = Body(...)) -> dict[str, Any]:
        """The fields of the tool ``hs_splice_map``: ask, device, modules, without, model, from_device, want, need."""
        return _answered(question)

    @router.get("/making")
    def making(name: str = Query(min_length=2, max_length=120)) -> dict[str, Any]:
        """How far the map of a device is that HS has looked up: {going, failed, made, claude}."""
        return map_maker.look(name)

    @router.post("/making")
    def make(asked: dict[str, Any] = Body(...)) -> dict[str, Any]:
        """Have a device looked up by a fresh Claude, on the owner's plan and only where he turned that on. ``name`` and, where the name does not say it, ``kind``."""
        name, kind = str(asked.get("name") or "").strip(), str(asked.get("kind") or "") or None
        if not 2 <= len(name) <= 120:
            raise HTTPException(status_code=422, detail="Give the name and number that stand on the device.")
        if why := claude_designer.why_not():
            raise HTTPException(status_code=409, detail=why)
        try:
            return map_maker.start(name, kind, wait_s=1.0)
        except device_names.KindError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from None

    @router.post("/joins")
    def joins_before_a_project(payload: dict[str, Any] = Body(...)) -> dict[str, Any]:
        """{record, have}: what the parts taken so far still need, before there is a project to ask."""
        from . import builds, splice_joins, splice_record

        have = payload.get("have")
        if not isinstance(have, list) or len(have) > 40 or not all(isinstance(h, dict) and isinstance(h.get("name"), str) for h in have):
            raise HTTPException(status_code=422, detail="have must be a list of up to 40 things, each with its name")
        try:
            return splice_joins.look(splice_record.checked(payload.get("record") or {}), have, builds.maps_of({"request": {"have": have}}))
        except splice_record.BadRecord as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc

    @router.get("/{device_id}/meter/{module}")
    def meter(device_id: str, module: str) -> dict[str, Any]:
        """What a meter should show at the contacts of one part, and who says so."""
        from . import bench_run

        found = bench_run.meter(maps().get(device_id) or {}, module)
        if found is None:
            raise HTTPException(status_code=404, detail="HS has no map of that part.")
        shut = next((x["stays"]["say"] for x in maps()[device_id]["modules"] if x["id"] == module and x.get("stays")), None)
        return {"device": device_id, "module": module, "contacts": found, **({"stays": shut} if shut else {}), "rule": "Volts between the contact and ground unless it says otherwise; ohms only with every plug out."}

    @router.get("/{device_id}")
    def one(device_id: str) -> dict[str, Any]:
        """The whole map, as it is written."""
        if device_id not in maps():
            raise HTTPException(status_code=404, detail="HS has no splice map of that device.")
        found = {kind: f"{path.stat().st_mtime_ns:x}" for kind in ("glb", "webp") if (path := drawn(device_id, kind))}
        return {**maps()[device_id], "start": device_names.start_from(maps()[device_id]), **({"drawn": found} if found else {})}

    @router.get("/piece/{kind}.glb")
    def piece_model(kind: str) -> Any:
        """A bought piece that belongs between two devices, drawn. 404 where nobody has: then it is shown as a plain board."""
        if not (path := drawn_piece(kind)):
            raise HTTPException(status_code=404, detail="Nobody has drawn that piece yet.")
        return FileResponse(path, media_type="model/gltf-binary", headers={"Cache-Control": "no-cache"})

    @router.get("/{device_id}/drawn.{kind}")
    def model(device_id: str, kind: str) -> FileResponse:
        """The device drawn whole, to be looked into (``glb``), or a still picture of it (``webp``). ``drawn`` in its map says which there are, and changes when they do."""
        if not (path := drawn(device_id, kind)):
            raise HTTPException(status_code=404, detail="Nobody has drawn that device yet.")
        return FileResponse(path, media_type="model/gltf-binary" if kind == "glb" else "image/webp", headers={"Cache-Control": "private, max-age=604800"})

    return router
