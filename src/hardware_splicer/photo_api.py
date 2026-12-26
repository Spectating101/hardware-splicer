"""``/v1/repairs``: a thing that does not work, or that somebody wants to understand. Words, pictures and files in; what is in it, what to measure, which part, what it costs to mend out.

Pictures stay in the state folder (``photo_store``) and go to nobody but the agent named in ``POST /{id}/look``. Rules decide (``find_fault``); agents fill in fields (``photo_look``,
``find_fault_ask``). An agent in somebody's own terminal hands its fields in with ``PUT /{id}/look`` and ``PUT /{id}/causes``, in the form ``GET /form`` gives, and is held to the same rules.
"""
from __future__ import annotations

import contextlib
import subprocess
import tempfile
import threading
import time
from pathlib import Path
from typing import Any, Callable
from urllib.parse import unquote

from fastapi import APIRouter, Body, Depends, Header, HTTPException, Query, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import FileResponse, Response

from . import device_names, find_fault as ff, find_fault_ask as asks, find_fault_cost as cost, photo_circuit, photo_look as pl, photo_shape, photo_store as store, splice_facts, splice_map, worked_out
from .work_api import _from_here


def _in_words(record: dict[str, Any]) -> dict[str, Any] | None:
    """What the person's words say it is, as long as nobody gave it a name, said its kind or looked at it: "the phone does not charge" is about a phone."""
    return device_names.recognise(record["words"]) if record["words"] and not (record["name"] or record.get("kind") or record.get("look")) else None


def whole_of(record: dict[str, Any]) -> tuple[dict[str, Any], dict[str, Any]]:
    """(the device from the inside: HS's map of its kind, else what the pictures show; the thing as HS knows it)."""
    got = _in_words(record)
    known = pl.known_as({**record, "kind": got["kind"]} if got and got["sure"] and got["kind"] != "other" else record, record.get("look"))
    if found := splice_map.maps().get(known["map"] or ""):
        return pl.with_own_parts(found, record["look"]) if record.get("look") else found, known
    return pl.as_map(record["look"]) if record.get("look") else {"id": None, "name": "", "modules": []}, known


def board_alone(record: dict[str, Any]) -> bool:
    """Whether it is a circuit board out of a file, and nothing that lies on a table."""
    return record["want"] == "understand" and bool(record["files"]) and not record["pictures"] and all(f["kind"] in ("board", "circuit") for f in record["files"])


def _seen(record: dict[str, Any]) -> list[dict[str, Any]]:
    return [d for d in (record.get("look") or {}).get("damage") or [] if d.get("danger") in ff.STOPS_ALL]


def search(record: dict[str, Any], whole: dict[str, Any], known: dict[str, Any]) -> dict[str, Any]:
    """Where the search stands, by rule, from what lies in the record."""
    look, causes, said = record.get("look") or {}, record.get("causes") or {}, said_of(record, whole)
    fits = causes.get("for") == whole.get("id")
    return ff.find(whole, {k: v["is"] for k, v in said.items()}, faults=causes.get("faults") or [] if fits else [], steps=causes.get("steps") or [] if fits else [], answers=record.get("answers") or [], absent=look.get("not_in_it") or [], model=f"{known['name']} {known['printed']}",
                   labels=look.get("labels") or [], sometimes=record.get("when") == "sometimes" or not record.get("when") and (look.get("symptom") or {}).get("when") == "sometimes", inside=look.get("mains_inside") or "", battery=look.get("battery") == "yes", seen=_seen(record), strange=strange_of(record), runs=[r["module"] for r in (look.get("symptom") or {}).get("runs") or []])


def strange_of(record: dict[str, Any]) -> dict[str, str]:
    """What it does that it should not: {what: the words that say so}, as read in the person's words and changed by them."""
    read = {r["what"]: r["words"] for r in ((record.get("look") or {}).get("symptom") or {}).get("strange") or []}
    own = record.get("strange") or {}
    return {k: read.get(k, "") for k in ff.STRANGE if own.get(k, k in read)}


def said_of(record: dict[str, Any], whole: dict[str, Any]) -> dict[str, dict[str, Any]]:
    """What works and what does not, by module: the person's own word, else what an agent read in their words, with those words."""
    modules = {m["id"] for m in whole.get("modules") or []}
    symptom = (record.get("look") or {}).get("symptom") or {}
    read = {r["module"]: {"is": side, "words": r["words"], "by": "words"} for side in (ff.WORKS, ff.DEAD) for r in symptom.get(side) or [] if r["module"] in modules}
    for r in symptom.get("runs") or []:
        if r["module"] in read:
            read[r["module"]]["runs"] = r["words"]
    own = {k: {"is": v, "by": "you"} for k, v in (record.get("said") or {}).items() if k in modules}
    return {k: v for k, v in {**read, **own}.items() if v["is"] in (ff.DEAD, ff.WORKS)}


UNREAD = [{"rule": "Do not open anything that plugs into the wall.", "say": "Inside, parts can hold a dangerous voltage even with the plug out, and some stay hot. HS does not know this kind of thing from the inside, so try only what can be tried from the outside."},
          {"rule": "Do not open, press or charge a battery that is bulged, hot or leaking.", "say": "Lay it on something that does not burn and take it to a battery collection."}]  # of a thing without a map: an air fryer once stood there without a word of warning


def view(record: dict[str, Any], going: bool | None = None) -> dict[str, Any]:
    """Everything the page shows of one repair. ``going``: whether it was still being looked at when the record was read."""
    whole, known = whole_of(record)
    found = search(record, whole, known) if record["want"] == "repair" else None
    ways = (found or {}).pop("ways", {})
    absent = set((record.get("look") or {}).get("not_in_it") or [])
    open_ = _in_words(record)
    kinds = device_names.names()["kinds"]
    answered = [{**a, "say": (ways.get(a.get("step")) or {}).get("say"), "do": (ways.get(a.get("step")) or {}).get("do"), "at": (ways.get(a.get("step")) or {}).get("at"),
                 "means": f"You wrote it already: {a['words']}" if a.get("words") else ff.means(ways.get(a.get("step")), a)} for a in record.get("answers") or []]
    return {**{k: record.get(k) for k in ("id", "at", "changed_at", "want", "words", "name", "kind", "pictures", "files", "look", "when", "let")}, "work": {k: v for k, v in record["work"].items() if k not in ("job", "by")} if record.get("work") else None, "known": known, "board": board_alone(record), "which": [{"kind": k, "say": kinds[k]["say"]} for k in open_["choices"]] if open_ and not open_["sure"] else [], "going": store.going(record["id"]) if going is None else going,
            "inside": [{"id": m["id"], "name": ff.short(m["name"]), "function": m.get("function") or "", "gone": m["id"] in absent, "stays": (m.get("stays") or {}).get("say")} for m in whole.get("modules") or []], "feeds": feeds(whole, absent), "seen_joins": seen_joins(record.get("look") or {}),
            "map": whole.get("id") if not whole.get("seen") else None, "said": said_of(record, whole), "strange": [{"what": k, "say": say, "on": k in strange_of(record), "words": strange_of(record).get(k) or None} for k, say in ff.STRANGE.items()], "find": found, "answered": answered, "asked": bool((record.get("causes") or {}).get("for") == whole.get("id") and record.get("causes") and not record["causes"].get("remembered")), "remembered": (record.get("causes") or {}).get("remembered"), "left_out": (record.get("causes") or {}).get("left_out") or [],
            "never": [{"rule": h["rule"], "say": h["say"]} for h in whole.get("hazards") or ([] if board_alone(record) else UNREAD)], "onward": onward(record, whole, known, found), "cost": record.get("cost"), "circuits": record.get("circuits") or [], "shape": record.get("shape")}


def onward(record: dict[str, Any], whole: dict[str, Any], known: dict[str, Any], found: dict[str, Any] | None) -> dict[str, Any] | None:
    """The thing as something to build out of: {name, kind, condition}. The condition is made of HS's own words for its parts: what is at fault is left out, what was seen working is said.
    None of the person's words and no photograph goes along. None while the search is under way, or a danger stands first."""
    if record["want"] == "repair" and (not found or found["end"] in (None, "nothing", "stop")) or record["want"] == "understand" and not record.get("look"):
        return None
    ids, said = {m["id"] for m in whole.get("modules") or []}, {k: v["is"] for k, v in said_of(record, whole).items()}
    fault = (found or {}).get("fault") or {}
    if (found or {}).get("end") == "mended":
        bad = []
    elif fault:
        bad = [fault["on"]] if fault.get("on") else [fault["between"][1]]
    else:
        bad = [k for k, v in said.items() if v == ff.DEAD]
    bad += ["battery"] if any(str(a.get("settled") or "").endswith("battery") for a in record.get("answers") or []) else []
    kind = known["kind"] if known["kind"] in device_names.names()["kinds"] else None
    out, words = [], []
    for m in dict.fromkeys(next((x["id"] for x in whole.get("modules") or [] if "battery" in (x.get("gives") or [])), None) if b == "battery" else b for b in bad):
        if m in ids:
            # said in the words by which a new project knows this part again, and held to it: a dead part must not be offered there
            say = next((w for w in (ff.name_of(whole, m).lower(), m.replace("_", " ")) if known["map"] and splice_facts.left_out(splice_map.maps()[known["map"]], kind, "", f"Without its {w}.") == [m]), None)
            out, words = [*out, m], [*words, say or ff.name_of(whole, m).lower()]
    good = [ff.name_of(whole, k).lower() for k, v in said.items() if v == ff.WORKS and k not in out]
    one, sure = len(words) == 1, (found or {}).get("end") == "found"  # "at fault" only where the search came to it; before that it is what does not work
    parts = [f"Without its {' and its '.join(words)}, which {('is' if one else 'are') + ' at fault' if sure else ('does' if one else 'do') + ' not work'}." if words else "It was mended." if (found or {}).get("end") == "mended" else "", f"Seen working: {', '.join(good)}." if good else ""]
    mending = cost.carried((record.get("cost") or {}).get(str(fault.get("id")))) if fault else None
    return {"name": known["name"] or known["printed"] or known["say"], **({"kind": kind} if kind else {}), "condition": " ".join(p for p in parts if p), **({"mending": mending} if mending else {}), "out": out}


def seen_joins(look: dict[str, Any]) -> list[dict[str, Any]]:
    """The leads, belts and traces somebody could follow in the photographs."""
    names = {p["id"]: p["name"] for p in look.get("parts") or []}
    return [{"from": names[j["from"]], "to": names[j["to"]], "what": j["carries"], "picture": j.get("picture"), "sure": j.get("sure")} for j in look.get("joins") or [] if j["from"] in names and j["to"] in names]


def feeds(whole: dict[str, Any], absent: set[str]) -> list[dict[str, Any]]:
    """What feeds, moves or tells what, one line each: worked out from the map, or seen in the pictures."""
    g = ff.graph(whole, absent)
    return [*({"from": u, "to": v, "what": "power" if u in g["sources"] else "power and signals"} for v, u in g["fed"].items()), *({"from": s, "to": v, "what": "power"} for s, v in g["also"]), *({"from": a, "to": b, "what": "what it senses"} for a, b in g["data"]), *({"from": a, "to": b, "what": "motion"} for a, b in g["motion"])]


def causes_state(record: dict[str, Any], whole: dict[str, Any], known: dict[str, Any]) -> dict[str, Any]:
    look, said = record.get("look") or {}, {k: v["is"] for k, v in said_of(record, whole).items()}
    g = ff.graph(whole, look.get("not_in_it") or [])
    faults = ff.from_map(whole, g, [k for k, v in said.items() if v == ff.DEAD])
    model = f"{known['name']} {known['printed']}"
    return {"name": known["name"] if known["name"] == known["printed"] or not known["printed"] else f"{known['name']} (printed on it: {known['printed']})", "said": said, "sometimes": (record.get("when") or (look.get("symptom") or {}).get("when")) == "sometimes", "since": (look.get("symptom") or {}).get("since"), "absent": look.get("not_in_it") or [], "look": look, "strange": strange_of(record), "runs": [ff.name_of(whole, r["module"]) for r in (look.get("symptom") or {}).get("runs") or []],
            "faults": faults, "steps": [s for s in ff.steps_of_map(whole, g, faults, model, look.get("labels") or [], look.get("mains_inside") or "") if not ff.refused(s, whole, look.get("mains_inside") or "")], "inside": look.get("mains_inside") or ""}


def work_out(repair: str, ask: pl.Ask, web: bool, doing: Callable[[str], None], more: bool = False) -> None:
    """The second half: what can be wrong and how to tell it apart. Left out where nobody said yet what does not work, or where a danger comes first.
    ``more``: the steps so far did not settle it; what comes back is added to them."""
    record = store.load(repair)
    whole, known = whole_of(record)
    state = causes_state(record, whole, known)
    if record["want"] != "repair" or ff.DEAD not in state["said"].values() and not state["strange"] or _seen(record) or "smoke or sparks" in state["strange"] or not whole["modules"]:
        return
    so_far = None
    if more and record.get("causes"):
        shown = view(record)
        so_far = {"answered": [f"{a['say']} -> {a['means']}" for a in shown["answered"] if a.get("say")], "left": [f for f in shown["find"]["left"] if f["by"] == "agent"], "out": [f for f in shown["find"]["out"] if f["by"] == "agent"]}
    with tempfile.TemporaryDirectory(prefix="hs-causes-") as tmp:
        files = pl.small(repair, [p["n"] for p in record["pictures"]], Path(tmp))
        got = asks.causes(record, whole, state, files, ask, web=web, so_far=so_far, doing=doing)
    with store.change(repair) as now:
        if so_far:
            was = now["causes"]
            new = {s["id"] for s in was["steps"]}
            now["causes"] = {**was, "faults": [*was["faults"], *got["faults"]], "steps": [*was["steps"], *({**s, "id": s["id"] if s["id"] not in new else f"{s['id']}-{len(new)}"} for s in got["steps"])], "left_out": [*was["left_out"], *got["left_out"]], "rounds": was.get("rounds", 1) + 1}
            return
        now["causes"] = {**got, "for": whole["id"]}
        if not files and not record["pictures"] and not whole.get("seen") and not state["strange"]:  # nothing of the person's is in it
            by = next((a["label"] for a in pl.lookers() if a["id"] == record.get("let")), "") or "an agent"
            worked_out.keep(whole.get("id"), known["name"], [k for k, v in state["said"].items() if v == ff.DEAD], got, by)
        now["answers"] = [*_lasting(now["answers"]), *({**k, "by": "words"} for k in got.get("known") or [])]


def _remember(repair: str) -> None:
    """What HS already worked out for such a thing with these parts dead, as long as nobody was asked about this one."""
    with store.change(repair) as r:
        whole, known = whole_of(r)
        dead = [k for k, v in said_of(r, whole).items() if v["is"] == ff.DEAD] if r["want"] == "repair" else []
        worked_out.adopt(r, whole.get("id") if not whole.get("seen") else None, f"{known['name']} {known['printed']}", dead, _lasting)


def _lasting(answers: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """The answers that belong to the thing itself and not to a list of faults that is made anew."""
    return [a for a in answers if not str(a.get("step") or a.get("fault") or "").startswith(("ask:", "f"))]


FORM = {"look": {"form": pl.FORM.format(), "rules": "The rules stand in the question an agent is asked: GET /v1/repairs/{id}/question. Hand in with PUT /v1/repairs/{id}/look."},
        "causes": {"form": asks.FORM, "rules": "GET /v1/repairs/{id}/question?of=causes. Hand in with PUT /v1/repairs/{id}/causes."}}


def take_up() -> None:
    """When HS starts: what one that was ended in the middle of its work left behind. The page is not kept waiting for the graphics card's answer."""
    def back(repair: str, job: dict[str, Any]) -> None:
        with contextlib.suppress(RuntimeError, OSError, subprocess.SubprocessError):  # then the next start tries again
            photo_shape.give_back(job)
            store.note_job(repair, None)
    with contextlib.suppress(OSError):
        for row in store.broken_off():
            threading.Thread(target=back, args=row, daemon=True, name="hs-give-back").start()


def create_repair_router() -> APIRouter:
    router = APIRouter(prefix="/v1/repairs", tags=["repairs"])
    take_up()
    here = [Depends(_from_here)]

    def held(call: Callable[..., Any], *args: Any, **how: Any) -> Any:
        try:
            return call(*args, **how)
        except FileNotFoundError as exc:
            raise HTTPException(status_code=404, detail="That is not here, or it was taken away.") from exc
        except store.Refused as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc

    def shown(repair: str) -> dict[str, Any]:
        going = store.going(repair)  # asked before the record is read, so that an end is never told without its reason
        return view(held(store.load, repair), going)

    async def body(request: Request, most: int) -> bytes:
        data = b""
        async for chunk in request.stream():
            data += chunk
            if len(data) > most:
                raise HTTPException(status_code=413, detail="That is larger than HS takes.")
        if not data:
            raise HTTPException(status_code=422, detail="Nothing arrived.")
        return data

    @router.get("")
    def every() -> dict[str, Any]:
        """The repairs so far, and who can look at pictures here."""
        rows = [{**{k: r.get(k) for k in ("id", "at", "changed_at", "want", "name", "words")}, "pictures": len(r["pictures"]), "first": r["pictures"][0]["n"] if r["pictures"] else None, "board": board_alone(r), "say": "" if r["name"] else whole_of(r)[1]["say"], "looked": bool(r.get("look")), "going": store.going(r["id"])} for r in store.every()]
        return {"repairs": rows, "lookers": pl.lookers(), "shaper": photo_shape.maker(), "kinds": sorted(({"kind": k, "say": v["say"]} for k, v in device_names.names()["kinds"].items()), key=lambda r: r["say"].split(" ", 1)[-1])}

    @router.get("/form")
    def form() -> dict[str, Any]:
        return FORM

    @router.post("")
    def new(asked: dict[str, Any] = Body(...)) -> dict[str, Any]:
        """``want``: repair or understand; ``words``, ``name``, and ``kind`` where the person picked it. ``agent``: the one that may see it, "" for nobody."""
        made = held(store.new, str(asked.get("want") or ""), str(asked.get("words") or ""), str(asked.get("name") or ""), str(asked.get("kind") or ""), str(asked["agent"])[:40] if isinstance(asked.get("agent"), str) else None)
        if isinstance(asked.get("said"), dict):  # what the person chose with the trouble they began from
            modules = {m["id"] for m in whole_of(made)[0].get("modules") or []}
            with store.change(made["id"]) as r:
                r["said"] = {k: v for k, v in asked["said"].items() if k in modules and v in (ff.DEAD, ff.WORKS)}
            _remember(made["id"])
        return shown(made["id"])

    @router.post("/open")
    async def open_file(request: Request, x_file_name: str = Header(min_length=1, max_length=600), x_title: str = Header("", max_length=600)) -> dict[str, Any]:
        """One file or picture, to be understood: the thing that holds just this already, else a new one with it. A file HS does not take leaves nothing behind. Names come percent-coded."""
        name = unquote(x_file_name)
        data = await body(request, store.MOST_FILE_BYTES if store.is_file(name) else store.MOST_PICTURE_BYTES)
        if there := await run_in_threadpool(held, store.only_with, name, data):
            return shown(there)

        def make() -> str:
            repair = store.new("understand", name=unquote(x_title))["id"]
            try:
                put_file(repair, name, data) if store.is_file(name) else held(store.add_picture, repair, data)
            except BaseException:  # whatever went wrong: an empty thing says nothing to anybody
                store.drop(repair)
                raise
            return repair
        return shown(await run_in_threadpool(make))

    @router.get("/{repair}")
    def one(repair: str) -> dict[str, Any]:
        return shown(repair)

    @router.delete("/{repair}")
    def drop(repair: str) -> dict[str, Any]:
        """The repair and its pictures, for good."""
        store.stop(repair)
        held(store.drop, repair)
        return {"gone": repair}

    @router.post("/{repair}/words")
    def words(repair: str, asked: dict[str, Any] = Body(...)) -> dict[str, Any]:
        """What the person writes anew: ``words``, ``name``, ``kind``, ``want``. What was seen stays; what was read in the old words goes."""
        def put() -> None:
            with store.change(repair) as r:
                for key, most in (("words", 6000), ("name", 120)):
                    if isinstance(asked.get(key), str):
                        if key == "words" and asked[key].strip() != r["words"] and r.get("look"):
                            r["look"]["symptom"] = {"dead": [], "works": [], "strange": [], "when": "not said", "since": ""}
                        r[key] = asked[key].strip()[:most]
                if "kind" in asked:
                    r["kind"] = str(asked["kind"] or "") or None
                if asked.get("want") in store.WANTS:
                    r["want"] = asked["want"]
        held(put)
        _remember(repair)
        return shown(repair)

    @router.post("/{repair}/pictures")
    async def add_picture(repair: str, request: Request) -> dict[str, Any]:
        """One picture as the body of the request, as it came from the camera."""
        held(store.add_picture, repair, await body(request, store.MOST_PICTURE_BYTES))
        return shown(repair)

    @router.get("/{repair}/pictures/{n}")
    def picture(repair: str, n: int, at: str = Query("", max_length=60), side: int = Query(0, ge=0, le=4000)) -> Response:
        """A picture, or one place of it: ``at`` is left,top,width,height in shares."""
        spot = None
        if at:
            try:
                spot = store.place([float(x) for x in at.split(",")])
            except ValueError:
                spot = None
            if spot is None:
                raise HTTPException(status_code=422, detail="at is left,top,width,height, each from 0 to 1")
        return Response(held(store.cut, repair, n, spot, side), media_type="image/jpeg", headers={"Cache-Control": "private, no-store"})

    @router.delete("/{repair}/pictures/{n}")
    def drop_picture(repair: str, n: int) -> dict[str, Any]:
        held(store.drop_picture, repair, n)
        return shown(repair)

    def put_file(repair: str, name: str, data: bytes) -> None:
        row = held(store.add_file, repair, name, data)
        if drawn := photo_circuit.read(store.folder(repair) / "files" / row["name"]):
            with store.change(repair) as r:
                r["circuits"] = [*(c for c in r.get("circuits") or [] if c["name"] != drawn["name"]), drawn]

    @router.post("/{repair}/files")
    async def add_file(repair: str, request: Request, x_file_name: str = Header(min_length=1, max_length=600)) -> dict[str, Any]:
        """A circuit or program of the thing, as the body of the request. Its name comes percent-coded in a header, because addresses are written into logs."""
        await run_in_threadpool(put_file, repair, unquote(x_file_name), await body(request, store.MOST_FILE_BYTES))
        return shown(repair)

    @router.get("/{repair}/boards")
    def boards(repair: str) -> dict[str, Any]:
        """The circuits among its files: what each component does, where its pins go, and how the power runs."""
        held(store.load, repair)
        return {"circuits": held(photo_circuit.told, store.folder(repair) / "files")}

    def board_of(repair: str, name: str) -> Path:
        record = held(store.load, repair)
        if not name.endswith(".kicad_pcb") or name not in {f["name"] for f in record["files"]}:
            raise HTTPException(status_code=404, detail="There is no such board here.")
        return store.folder(repair) / "files" / name

    @router.get("/{repair}/boards/geometry")
    def board_geometry(repair: str, name: str = Query(...)) -> dict[str, Any]:
        from .board_geometry import read_board

        return read_board(board_of(repair, name))

    @router.get("/{repair}/boards/model")
    def board_model(repair: str, name: str = Query(...)) -> FileResponse:
        """The board in 3D, with the published shapes of its parts. It is kept with the repair, and goes when the repair goes."""
        from . import builds

        board = board_of(repair, name)
        try:
            return FileResponse(builds.board_glb(board, store.folder(repair) / "made"), media_type="model/gltf-binary", headers={"Cache-Control": "no-cache"})  # another board may come under the same name
        except Exception as exc:  # noqa: BLE001 - without KiCad, or with a file it does not read, the table stays
            raise HTTPException(status_code=502, detail=f"The board could not be drawn: {str(exc)[:200]}") from exc

    @router.get("/{repair}/boards/page")
    def board_as_page(repair: str, name: str = Query(...)) -> Response:
        """The board as one page that opens anywhere."""
        from . import board_page

        board = board_of(repair, name)
        told = held(photo_circuit.told, board.parent)
        known = next((c for c in told if c.get("board") == name and not c.get("failed")), None)
        if known is None:
            raise HTTPException(status_code=502, detail=f"The page could not be made: {next((c['failed'] for c in told if c.get('failed')), 'there is no circuit in this board that could be told.')}")
        return board_page.answer(board, circuit=known, keep=store.folder(repair) / "made")

    @router.get("/{repair}/boards/check")
    def board_check(repair: str, name: str = Query(...)) -> dict[str, Any]:
        """What is wrong on the board under anybody's rules, found by KiCad on this computer."""
        return held(photo_circuit.check_board, board_of(repair, name), store.folder(repair) / "made")

    @router.post("/{repair}/shape", dependencies=here)
    def make_shape(repair: str, asked: dict[str, Any] = Body(...)) -> dict[str, Any]:
        """Make a 3D shape of photograph ``picture``. It leaves this machine for that, so the person has to say so: ``may``."""
        record = held(store.load, repair)
        n = asked.get("picture")
        if isinstance(n, bool) or n not in {p["n"] for p in record["pictures"]}:
            raise HTTPException(status_code=422, detail="Say which photograph.")
        if asked.get("may") is not True:
            raise HTTPException(status_code=403, detail="The photograph leaves this machine for that. Say first that it may.")
        if not photo_shape.maker()["ready"]:
            raise HTTPException(status_code=409, detail=photo_shape.maker()["why"])

        row = next(p for p in record["pictures"] if p["n"] == n)

        def work(doing: Callable[[str], None], stopped: Callable[[], bool]) -> None:
            try:
                with store.job_folder(repair, n) as at:
                    glb, seen = photo_shape.make(store.cut(repair, n, None, 1600), at, doing, lambda: stopped() or not store.holds(repair, [row]), lambda job: store.note_job(repair, job))
                store.keep_shape(repair, row, glb, seen)
            except (RuntimeError, OSError):
                if not stopped() and not store.holds(repair, [row]):
                    raise store.Refused(store.TAKEN) from None
                raise
        held(store.begin, repair, work, "HS")
        return shown(repair)

    @router.get("/{repair}/shape")
    def get_shape(repair: str) -> Response:
        """The shape as a GLB, as long as the person measured the thing."""
        record = held(store.load, repair)
        at = store.folder(repair) / "made" / "shape.glb"
        if not record.get("shape") or not at.is_file():
            raise HTTPException(status_code=404, detail="No shape was made of it yet.")
        from . import photo_skin  # it needs numpy, which a plain installation does not have

        return Response(photo_skin.sized(at.read_bytes(), record["shape"].get("longest_mm")), media_type="model/gltf-binary", headers={"Cache-Control": "private, no-store"})

    @router.post("/{repair}/shape/size")
    def shape_size(repair: str, asked: dict[str, Any] = Body(...)) -> dict[str, Any]:
        """``longest_mm``: how long the thing is, measured by the person."""
        mm = asked.get("longest_mm")
        if mm is not None and (isinstance(mm, bool) or not isinstance(mm, (int, float)) or not 1 <= mm <= 5000):
            raise HTTPException(status_code=422, detail="Its length is a number of millimetres, from 1 to 5000.")

        def put() -> None:
            with store.change(repair) as r:
                if not r.get("shape"):
                    raise store.Refused("No shape was made of it yet.")
                r["shape"]["longest_mm"] = mm
        held(put)
        return shown(repair)

    @router.post("/{repair}/look", dependencies=here)
    def look(repair: str, asked: dict[str, Any] = Body(...)) -> dict[str, Any]:
        """Hand the pictures to ``agent`` and to nobody else. ``again``: only what can be wrong is worked out anew, from what was seen. ``more``: further steps
        where those so far did not settle it. ``may``: the person said now that this agent may see it; without it only the one they chose before gets anything. ``web``: whether it may look things up."""
        record = held(store.load, repair)
        agent, model, web, more = str(asked.get("agent") or ""), str(asked.get("model") or ""), asked.get("web") is not False, bool(asked.get("more"))
        again = more or bool(asked.get("again"))

        def work(doing: Callable[[str], None], stopped: Callable[[], bool]) -> None:
            asked_of = pl.asker(agent, model, stopped)

            def ask(*what: Any, **how: Any) -> str:
                if not store.holds(repair, record["pictures"]):  # it still has a copy of each to send
                    raise RuntimeError("You took a photograph away while it was looked at. Have it looked at anew.")
                return asked_of(*what, **how)
            if not again:
                seen = pl.look(repair, ask, doing)
                with store.change(repair) as r:
                    r["look"], r["causes"], r["answers"], r["looked_by"] = seen, None, _lasting(r["answers"]), agent
            work_out(repair, ask, web, doing, more)
        try:
            pl.asker(agent, model, lambda: False)
        except RuntimeError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        if agent not in (record.get("let"), record.get("looked_by")) and asked.get("may") is not True:  # said by the person, not by a button that happens to stand there
            raise HTTPException(status_code=403, detail="You have not let this one see it yet. Say first that it may.")
        with store.change(repair) as r:
            r["let"] = agent
        held(store.begin, repair, work)
        return shown(repair)

    @router.post("/{repair}/stop")
    def stop(repair: str) -> dict[str, Any]:
        store.stop(repair)
        return shown(repair)

    @router.get("/{repair}/question", dependencies=here)
    def question(repair: str, of: str = Query("look", pattern="^(look|causes)$")) -> dict[str, Any]:
        """What an agent is asked, for one that HS does not start: read it, look at the pictures under their addresses, hand the fields in."""
        record = held(store.load, repair)
        names = [f"/v1/repairs/{repair}/pictures/{p['n']}" for p in record["pictures"]]
        if of == "look":
            return {"question": pl.question(record, names, [f["name"] for f in record["files"]])}
        whole, known = whole_of(record)
        return {"question": asks.question(record, whole, causes_state(record, whole, known), names, True)}

    @router.put("/{repair}/look", dependencies=here)
    def put_look(repair: str, seen: dict[str, Any] = Body(...)) -> dict[str, Any]:
        record = held(store.load, repair)
        if wrong := pl.check(seen, f"{record['words']} {record['name']}", [p["n"] for p in record["pictures"]]):
            raise HTTPException(status_code=422, detail=wrong[:30])
        with store.change(repair) as r:
            r["look"], r["causes"], r["answers"], r["looked_by"] = pl.finish(pl.tidy(seen)), None, [], "outside"
        return shown(repair)

    @router.put("/{repair}/causes", dependencies=here)
    def put_causes(repair: str, got: dict[str, Any] = Body(...)) -> dict[str, Any]:
        record = held(store.load, repair)
        whole, known = whole_of(record)
        state = causes_state(record, whole, known)
        dead, ids, damage = {k for k, v in state["said"].items() if v == ff.DEAD}, {f["id"] for f in state["faults"]}, len((record.get("look") or {}).get("damage") or [])
        odd = bool(state["strange"])
        if wrong := asks.check(got, whole, dead, ids, state["inside"], damage, strange=odd):
            raise HTTPException(status_code=422, detail=wrong[:30])
        out, left = asks.usable(got, whole, dead, ids, state["inside"], damage, odd)
        left += asks.prove(out, state["name"] or "")
        with store.change(repair) as r:
            r["causes"] = {**out, "left_out": left, "for": whole["id"]}
        return shown(repair)

    @router.post("/{repair}/said")
    def said(repair: str, asked: dict[str, Any] = Body(...)) -> dict[str, Any]:
        """``module`` and ``is``: works, dead or "" (not tried); ``when``: always or sometimes; ``strange`` and ``on``: what it does that it should not."""
        def put() -> None:
            with store.change(repair) as r:
                if asked.get("when") in ("always", "sometimes"):
                    r["when"] = asked["when"]
                if asked.get("strange") in ff.STRANGE:
                    r["strange"] = {**(r.get("strange") or {}), asked["strange"]: asked.get("on") is True}
                if module := str(asked.get("module") or ""):
                    if asked.get("is") not in (ff.DEAD, ff.WORKS, ""):
                        raise store.Refused("is must be works, dead or empty")
                    r["said"] = {**r["said"], module: asked["is"]}
        held(put)
        _remember(repair)
        return shown(repair)

    @router.post("/{repair}/answer")
    def answer(repair: str, asked: dict[str, Any] = Body(...)) -> dict[str, Any]:
        """``step`` with an ``outcome``, a ``value`` or neither (it could not be done); ``fault`` with ``helped``; ``settled`` with a danger that is out of the way."""
        row: dict[str, Any] = {}
        if asked.get("step"):
            value = asked.get("value")
            if value is not None and (isinstance(value, bool) or not isinstance(value, (int, float)) or not abs(value) < 1e9):
                raise HTTPException(status_code=422, detail="A reading is a number.")
            row = {"step": str(asked["step"])[:80], **({"value": float(value)} if value is not None else {"outcome": str(asked["outcome"])[:40] if asked.get("outcome") else None})}
        elif asked.get("fault"):
            row = {"fault": str(asked["fault"])[:120], "helped": asked.get("helped") is True}
        elif asked.get("settled") in ff.STOPS_ALL:
            row = {"settled": asked["settled"]}
        if not row:
            raise HTTPException(status_code=422, detail="Say which step was done, or whether mending helped.")

        def put() -> None:
            with store.change(repair) as r:
                same = lambda a: any(k in row and a.get(k) == row[k] for k in ("step", "fault"))  # noqa: E731
                r["answers"] = [*(a for a in r["answers"] if not same(a)), row]
        held(put)
        return shown(repair)

    @router.post("/{repair}/back")
    def back(repair: str, asked: dict[str, Any] = Body(...)) -> dict[str, Any]:
        """Take one answer back: number ``n`` in their order, from 0. The others stay."""
        def put() -> None:
            with store.change(repair) as r:
                n = asked.get("n")
                if isinstance(n, bool) or not isinstance(n, int) or not 0 <= n < len(r["answers"]):
                    raise store.Refused("There is no such answer.")
                r["answers"] = [a for i, a in enumerate(r["answers"]) if i != n]
        held(put)
        return shown(repair)

    @router.post("/{repair}/cost")
    def costs(repair: str, asked: dict[str, Any] = Body(...)) -> dict[str, Any]:
        """What mending one fault costs, from shop pages seen now, beside what the whole thing sells for used."""
        record = held(store.load, repair)
        fault = next((f for f in (record.get("causes") or {}).get("faults") or [] if f["id"] == asked.get("fault")), None)
        if fault is None:
            raise HTTPException(status_code=422, detail="HS has no words to look for this in a shop.")
        known = pl.known_as(record, record.get("look"))
        found = cost.of(ff.still_to_do(fault, record.get("answers") or []), (record.get("causes") or {}).get("whole") or {}, f"{known['name']} {known['printed']}")

        def put() -> None:
            with store.change(repair) as r:
                r["cost"] = {**(r.get("cost") or {}), fault["id"]: found}
        held(put)
        return shown(repair)

    return router
