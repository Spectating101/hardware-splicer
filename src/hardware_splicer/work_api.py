"""``/v1/builds/{id}/session``: the person and an agent at work on one project. Everything it says is said for whoever works there; no agent is named here."""
from __future__ import annotations

import json
import time
from typing import Any, Iterator

from fastapi import APIRouter, Body, Depends, HTTPException, Query, Request
from fastapi.responses import StreamingResponse

from . import builds, work_agents, work_judge, work_session
from .agent_run_receipts import RunConflict, RunUnavailable

SPOKEN = {"person", "say", "check", "state", "told", "change"}
STREAM_S = 20.0
_AT = ("part", "device", "join", "fault", "file", "step")


def _state(build_id: str) -> dict[str, Any]:
    try:
        return builds.receipts().get(build_id)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail="No build with that id.") from exc
    except (RunUnavailable, OSError) as exc:
        raise HTTPException(status_code=503, detail="This build's record cannot be read.") from exc


def live(state: dict[str, Any]) -> dict[str, Any]:
    """The project as it lies on the desk, for the pages that show a design, while it has changes that are not kept; else the project as it is."""
    if not work_session.begun(state):
        return state
    s = work_session.of(state)
    if s.meta.get("build") != state["id"] or not s.meta.get("changed") and state.get("stage") != "session":
        return state
    last = {"ok": bool(got.get("ok")), "result": got} if (got := s.verdict()) else None
    return {**state, "job_dir": str(s.own / "seen"), "live": True, **({} if state.get("kept") else {"result": last, "buildability_gate": None})}


def _step(s: work_session.Session) -> dict[str, Any] | None:
    """The step that is under way."""
    over = {e["id"] for e in s.events[-80:] if e["kind"] == "did"}
    return next((e for e in reversed(s.events[-80:]) if e["kind"] == "do" and e.get("id") not in over), None)


def _now(s: work_session.Session) -> str | None:
    if s.state == "resting":
        return None
    return "Stopping" if s.state == "stopping" else (_step(s) or {}).get("says") or "Thinking"


def _doing(s: work_session.Session) -> str | None:
    return (_step(s) or {}).get("doing") if s.state == "working" else None


def may_work() -> list[dict[str, Any]]:
    """The agents of this machine in the order in which HS takes them, each with whether it can begin now, and why not."""
    return [{"id": a["id"], "say": a["label"], "ready": a["ready"], "why": a["why"], "models": a["models"], "can": a["can"], "pays": a["pays"], "goes_to": a["goes_to"], "left": a["left"].get("says")} for a in map(work_agents.about, work_agents.every())]


def _spoken(e: dict[str, Any]) -> dict[str, Any]:
    return {"n": e["n"], "at": e["at"], "by": e["by"], "text": e["says"], "kind": e["kind"], **{k: e[k] for k in ("who", "about", "tool", "faults") if k in e}}


def _whole(state: dict[str, Any], s: work_session.Session | None, choices: bool = True) -> dict[str, Any]:
    if s is None:
        return {"state": "none", "who": None, "now": None, "says": [], "changed": None, **({"choices": may_work()} if choices else {})}
    a = s.about()
    last = next((e for e in reversed(s.events) if e["kind"] == "state"), {})
    who = {"id": a["agent"]["id"], "say": a["agent"]["label"], "model": a["agent"]["model"], "can": a["agent"]["can"]} if a["agent"] and not a["outside"] else {"id": "", "say": a["outside"]} if a["outside"] else None
    return {"state": "working" if s.state != "resting" else "stopped" if last.get("state") == "stopped" else "waiting" if s.events else "none", "who": who, "since": a["since"], "now": _now(s), "doing": _doing(s), "last": a["last"],
            "says": [_spoken(e) for e in s.events if e["kind"] in SPOKEN][-200:], "changed": next((e["n"] for e in reversed(s.events) if e["kind"] in ("file", "change")), 0), "unkept": a["changed"], "build": a["build"], "waiting": a["waiting"], "first": s.meta.get("first"),
            "judged": {k: a["judged"].get(k) for k in ("at", "says", "faults", "checks", "set_aside")} if a["judged"] else None, "used": a["used"], **({"choices": may_work()} if choices else {})}


def _about(said: Any) -> dict[str, Any] | None:
    if said is None:
        return None
    if not isinstance(said, dict) or not isinstance(said.get("name"), str) or not 0 < len(said["name"].strip()) <= 300 or said.get("kind", "part") not in _AT:
        raise HTTPException(status_code=422, detail="about must be {kind, name}: what is chosen on the screen.")
    return {"kind": said.get("kind", "part"), "name": " ".join(said["name"].split())}


def _text(payload: dict[str, Any], key: str = "text", most: int = 6000) -> str:
    value = payload.get(key)
    if not isinstance(value, str) or not value.strip() or len(value) > most:
        raise HTTPException(status_code=422, detail=f"{key} must be a text of at most {most:,} characters.")
    return value


def _from_here(request: Request) -> None:
    """An agent with a shell answers to the person at this machine and to nobody on the network, however the server was started."""
    if request.client and request.client.host not in ("127.0.0.1", "::1", "testclient"):
        raise HTTPException(status_code=403, detail="Agents can be spoken to from this machine only.")


def first_words(state: dict[str, Any], payload: dict[str, Any]) -> dict[str, Any]:
    """Begin the session of a new project with the person's own words. The project is there either way; ``session_waits`` says why nobody has begun."""
    s = work_session.of(state)
    s.set_up(state)
    try:
        s.say(state, state["request"]["goal"], agent=str(payload.get("who") or ""), model=str(payload.get("model") or ""))
        return {"session_waits": None}
    except work_session.NotNow as exc:
        return {"session_waits": str(exc)}


def create_work_router() -> APIRouter:
    router = APIRouter(prefix="/v1/builds/{build_id}/session", tags=["session"], dependencies=[Depends(_from_here)])

    def there(build_id: str) -> tuple[dict[str, Any], work_session.Session | None]:
        state = _state(build_id)
        return state, work_session.of(state) if work_session.begun(state) else None

    def acted(call: Any, *args: Any, **how: Any) -> Any:
        try:
            return call(*args, **how)
        except (work_session.NotNow, builds.BuildError) as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        except RunConflict as exc:
            raise HTTPException(status_code=409, detail="This one is already going.") from exc
        except (RunUnavailable, OSError) as exc:
            raise HTTPException(status_code=503, detail="HS could not do that just now. Try it again.") from exc

    @router.get("")
    def get_session(build_id: str) -> dict[str, Any]:
        """Who works on it, what is being done now, and the conversation."""
        return _whole(*there(build_id))

    @router.post("/say")
    def say(build_id: str, payload: dict[str, Any] = Body(...)) -> dict[str, Any]:
        """A sentence, at any moment; ``about`` is what is chosen on the screen, ``who`` and ``model`` whom it is for. Begins the session where there is none."""
        state = _state(build_id)
        if state.get("state") == "running":
            raise HTTPException(status_code=409, detail="HS is testing what you kept. Send it again in a few minutes." if state.get("stage") == "checking" else "HS is still designing this one. Stop it, or wait until it is done.")
        s = work_session.of(state)
        acted(s.say, state, _text(payload), _about(payload.get("about")), agent=str(payload.get("who") or ""), model=str(payload.get("model") or ""))
        return _whole(state, s, choices=False)

    @router.post("/stop")
    def stop(build_id: str) -> dict[str, Any]:
        state, s = there(build_id)
        if s:
            s.stop()
        return _whole(state, s, choices=False)

    @router.post("/who")
    def who(build_id: str, payload: dict[str, Any] = Body(...)) -> dict[str, Any]:
        """Who works on it from the next sentence on. What was said and done stays with the project, and the new one is given it."""
        state = _state(build_id)
        plug = work_agents.get(str(payload.get("id") or ""))
        if plug is None:
            raise HTTPException(status_code=422, detail="HS does not know that agent.")
        s = work_session.of(state)
        acted(s.choose, state, plug, str(payload.get("model") or ""))
        return _whole(state, s, choices=False)

    @router.post("/keep")
    def keep(build_id: str) -> dict[str, Any]:
        """What lies on the desk as a new version. HS sets its tests and its standing; ``build`` is the id the project has now."""
        state, s = there(build_id)
        if s is None:
            raise HTTPException(status_code=409, detail="Nobody has worked on this one yet.")
        return {"build": acted(work_judge.keep, s)["id"]}

    @router.post("/drop")
    def drop(build_id: str) -> dict[str, Any]:
        """Lay the project as it was last kept on the desk again; the conversation stays."""
        state, s = there(build_id)
        if s:
            acted(s.drop, state)
        return _whole(state, s, choices=False)

    @router.post("/check")
    def check(build_id: str) -> dict[str, Any]:
        _, s = there(build_id)
        if s is None:
            raise HTTPException(status_code=409, detail="Nobody has worked on this one yet.")
        return acted(work_judge.look, s)

    @router.get("/events")
    def events(build_id: str, after: int = Query(0, ge=0), wait: float = Query(0, ge=0, le=25)) -> dict[str, Any]:
        """Every event after number ``after``, small steps and files too. ``wait``: seconds to wait for one."""
        state, s = there(build_id)
        return {"events": s.after(after, wait) if s else [], "state": s.state if s else "none"}

    @router.get("/stream")
    def stream(build_id: str, request: Request, after: int = Query(0, ge=0)) -> StreamingResponse:
        """The same as server-sent events: ``line`` for the conversation, ``now`` for what is being done, ``changed`` when the design's files are new, ``event`` for every one as it is."""
        state, s = there(build_id)
        n = int(request.headers.get("last-event-id") or after)

        def send() -> Iterator[str]:
            at, now, was, until = n, "", "", time.monotonic() + STREAM_S
            if s is None:
                yield "event: state\ndata: {\"state\": \"none\"}\n\n"
                return
            yield "retry: 500\n\n"
            while time.monotonic() < until:  # a browser comes back by itself, from its last event; an endless answer would keep a stopped server from ending
                rows = s.after(at, min(10.0, max(0.1, until - time.monotonic())))
                for e in rows:
                    at = e["n"]
                    yield f"id: {at}\nevent: event\ndata: {json.dumps(e, ensure_ascii=False)}\n\n"
                    if e["kind"] in SPOKEN:
                        yield f"event: line\ndata: {json.dumps(_spoken(e), ensure_ascii=False)}\n\n"
                    if e["kind"] in ("file", "change"):
                        yield f"event: changed\ndata: {json.dumps({'changed': at, 'files': e.get('files') or []}, ensure_ascii=False)}\n\n"
                if (state_ := "working" if s.state != "resting" else "waiting") != was:
                    was = state_
                    yield f"event: state\ndata: {json.dumps({'state': was})}\n\n"
                if (what := _now(s) or "") != now:
                    now = what
                    yield f"event: now\ndata: {json.dumps({'now': now or None}, ensure_ascii=False)}\n\n"
                if not rows:
                    yield ": still here\n\n"
        return StreamingResponse(send(), media_type="text/event-stream", headers={"Cache-Control": "no-store", "X-Accel-Buffering": "no"})

    @router.post("/outside")
    def outside(build_id: str, payload: dict[str, Any] = Body(...)) -> dict[str, Any]:
        """An agent from outside, in its own terminal, tells what it does: ``kind`` come (answers with the folder), say, do, did or go; ``heard`` is what the person wrote meanwhile."""
        state = _state(build_id)
        s = work_session.of(state)
        row = acted(s.outside, state, _text(payload, "who", 60).strip(), str(payload.get("kind") or ""), str(payload.get("says") or "")[:4000], _about(payload.get("about")), str(payload.get("id") or "")[:60], payload.get("ok") is not False)
        since = int(payload.get("after") or 0)
        return {"n": row["n"], "folder": str(s.desk), "heard": [_spoken(e) for e in s.after(since) if e["by"] == "person" or e["kind"] == "check"] if since or payload.get("kind") == "come" else []}

    return router

