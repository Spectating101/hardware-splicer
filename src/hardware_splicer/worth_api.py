"""``/v1/builds/{id}/worth``: what a project is worth, its named pages opened again, and what the person counts for an hour. Logic lives in ``worth`` and ``worth_case``."""
from __future__ import annotations

import threading
from typing import Any, Callable

from fastapi import APIRouter, Body, HTTPException

from . import worth_case as wc


def create_worth_router(live: Callable[[str], dict[str, Any]]) -> APIRouter:
    """``live``: the project as it lies on the desk now."""
    router = APIRouter()
    looking = threading.Lock()  # shops are asked one page a second, whoever asks

    @router.post("/worth")
    def post_wish(payload: dict[str, Any] = Body(...)) -> dict[str, Any]:
        """Before anything is made: what HS can say of a wish and of what somebody has, at once. Nothing is kept and nobody is asked."""
        goal, have = payload.get("goal") or "", payload.get("have") or []
        if not isinstance(goal, str) or len(goal) > 6000 or not isinstance(have, list) or len(have) > 40 or not all(isinstance(h, dict) and isinstance(h.get("name"), str) for h in have):
            raise HTTPException(status_code=422, detail="goal must be a text, and have a list of things with their names")
        return wc.of_wish(goal, have)

    @router.put("/worth/hour")
    def put_hour(payload: dict[str, Any] = Body(...)) -> dict[str, Any]:
        """What the person counts for an hour of their own, for every project; null takes it away."""
        try:
            return {"rate_ntd_h": wc.set_rate(payload.get("rate_ntd_h"))}
        except wc.BadWorth as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc

    @router.get("/{build_id}/worth")
    def get_worth(build_id: str) -> dict[str, Any]:
        """Reckoned from what is written down. Asks nobody."""
        return wc.of_state(live(build_id))

    @router.put("/{build_id}/worth")
    def put_worth(build_id: str, payload: dict[str, Any] = Body(...)) -> dict[str, Any]:
        """Hand in what was found, in the fields of ``worth.json`` (``hs-job help worth``). It lies beside the version: no new version, no other fingerprint. A field given again replaces what stood there."""
        state = live(build_id)
        try:
            wc.hand_in_state(state, payload)
        except wc.BadWorth as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        return wc.of_state(state)

    @router.post("/{build_id}/worth/look")
    def post_look(build_id: str) -> dict[str, Any]:
        """Open the pages that the design names, one a second, and reckon again."""
        state = live(build_id)
        if not looking.acquire(blocking=False):
            raise HTTPException(status_code=409, detail="HS is opening shop pages already. Try again in a minute.")
        try:
            return wc.look_up_state(state)
        finally:
            looking.release()

    return router
