"""``/v1/splice-maps``: which devices have a map, what one says, and questions to them. Read-only; answers come from ``splice_ask``."""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Body, HTTPException, Query

from . import device_names, splice_ask
from .splice_map import maps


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
        return {"maps": [{"id": m["id"], "name": m["name"], "start": device_names.start_from(m), "covers": m["covers"], "gives": sorted({g for x in m["modules"] for g in x["gives"]}), "modules": len(m["modules"]),
                          "splices": len(m["splices"]), "open": len(m["open"])} for m in maps().values()]}

    @router.get("/ask")
    def ask(q: str = Query(min_length=3, max_length=400)) -> dict[str, Any]:
        return _answered({"ask": q})

    @router.post("/ask")
    def ask_by_field(question: dict[str, Any] = Body(...)) -> dict[str, Any]:
        """The fields of the tool ``hs_splice_map``: ask, device, modules, without, model, from_device, want, need."""
        return _answered(question)

    @router.get("/{device_id}")
    def one(device_id: str) -> dict[str, Any]:
        """The whole map, as it is written."""
        if device_id not in maps():
            raise HTTPException(status_code=404, detail="HS has no splice map of that device.")
        return {**maps()[device_id], "start": device_names.start_from(maps()[device_id])}

    return router
