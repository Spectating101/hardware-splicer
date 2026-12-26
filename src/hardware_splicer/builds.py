"""One build from start to finish: what a person has and wants, HS's reading and tests, the design, and what came out.

``start`` turns a goal and a list of owned (often broken) things into a job folder, reads the request, writes its tests
and lets a designer work until the tests pass or the turns run out. ``deliverables`` reads the finished folder into what
a person needs to make the thing: a parts list, steps, models, files, what was tested and what was not. ``model_glb`` and
``cad_document`` turn any model in the folder into something a browser can show or SolidCraft can edit; ``save_edit``
keeps an edited model beside the design, never in it, because HS's verdict is about the design as it was tested.
"""
from __future__ import annotations

import contextvars
import hashlib
import json
import math
import os
import re
import shutil
import subprocess
import tempfile
import threading
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any, Callable

from .agent_run_receipts import AgentRunReceipts, RunConflict, RunUnavailable
from . import allowance, build_flow, build_time, buy_instead, claude_designer, design_papers, device_names, find_fault_cost, household, idea_reader, not_finished, owned_parts, papers, price_evidence, request_parts, second_reading, splice_ask, splice_facts, splice_joins, splice_lines, splice_record, stoppable, whole_bill
from .build_flow import first_answer as _first
from .state_paths import state_dir

BOUNDARY = ("Designed and checked in software. Nothing here was built, wired or measured: test every reused part first, and "
            "have anything on mains checked by someone qualified before it is powered.")
MODEL_SUFFIXES = (".step", ".stp", ".stl", ".glb", ".kicad_pcb")
CAD_SUFFIXES = (".step", ".stp")
PICTURE_TYPES = {".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg"}
MAX_MODEL_BYTES = 48 * 1024 * 1024
MUCH_COPPER = 5_000_000  # characters of a board file
KINDS = ((".step .stp .stl .glb .3mf .f3d", "model"), (".kicad_pcb .kicad_sch .kicad_pro .gbr .drl", "board"),
         (".ino .cpp .c .h .py .st", "firmware"), (".cir .net", "circuit"), (".md .txt .pdf", "document"), (".svg .png .jpg .jpeg .dxf", "drawing"))
# Neon designs on the main account only: on the other it runs through the browser, which allows about 20 calls an hour, and a
# design's file work needs far more; past the limit that route carries on with Helium without telling the caller (seen 2026-12-23).
# Who reads the request, in the order tried, and who may design. Flat-rate accounts only; none of them bills per call.
READERS = (("claude", "main"), ("cli-helium", "b"), ("cli-helium", "a"), ("neon", "b"), ("neon", "a"), ("cli-helium", "skip"), ("helium", "skip"))
DESIGNERS = ({"id": "gemini-helium-high:skip", "label": "Gemini Helium (skip)"},
             {"id": "gemini-helium-high:b", "label": "Gemini Helium (cms)"},
             {"id": "gemini-helium-high:a", "label": "Gemini Helium (main)"},
             {"id": "gemini-4-neon-high:a", "label": "Gemini Neon (main)"},
             {"id": "web-neon:b", "label": "Gemini Neon, whole files (cms)"},
             {"id": "web-neon:a", "label": "Gemini Neon, whole files (main)"},
             {"id": "web-neon:skip", "label": "Gemini Neon, whole files (skip)"})


def designers() -> list[dict[str, str]]:
    """Who may design now: the owner's Claude plan is among them only after he turned it on."""
    return [*([{"id": claude_designer.LANE, "label": "Claude (your plan)"}] if claude_designer.is_on() else []), *DESIGNERS]


# A request longer than this has been thought about and is taken as it stands.
ROUGH_UP_TO = 700
CANNOT = "Keep the figures as I wrote them and find another way to reach them, for example by cooling instead of heating."
NTD_PER_USD = 32.0


class BuildError(ValueError):
    """Something about the request or a file in the build that the caller can act on."""


class Stopped(Exception):
    pass


def root() -> Path:
    return state_dir() / "builds"


def receipts() -> AgentRunReceipts:
    return AgentRunReceipts(root() / "receipts")


def every() -> tuple[list[dict[str, Any]], int]:
    """All builds, newest first, and how many records could not be read: one bad file must not hide the others."""
    journal, rows, bad = receipts(), [], 0
    for path in sorted(journal.root.glob("*.json"), key=lambda p: p.stat().st_mtime, reverse=True)[:200]:
        try:
            rows.append(journal.get(path.stem))
        except (RunUnavailable, OSError):
            bad += 1
    return sorted(rows, key=lambda r: -float(r.get("started_at") or 0)), bad


# ------------------------------------------------------------------------------------------------ what a person has

def match_donor(name: str, kind: str | None = None) -> dict[str, Any] | None:
    """The catalogue's device for a thing named in a person's words, or None where the name does not say enough or the entry does not hold for this
    maker's version (``device_names``). ``kind`` is what the person said it is. The device in hand is still to be confirmed."""
    from .junk_catalogue import catalogue

    by_id = {str(d["id"]): d for d in catalogue().get("devices") or []}
    if name.strip() in by_id:
        return by_id[name.strip()]
    if made := splice_facts.made_for(name):  # HS looked this very model up
        return splice_facts.as_donor(made)
    got = device_names.recognise(name, kind or None)
    return by_id.get(str(got["donor"] if got["sure"] or got["donor"] else household.battery(name)))


def named(row: Any) -> dict[str, Any]:
    """What HS takes a thing for (``device_names``): a row of ``have``, or only its name. What the person said it is counts before the name."""
    row = row if isinstance(row, dict) else {"name": str(row)}
    return device_names.recognise(str(row.get("name") or ""), row.get("kind") or None)


def donor_of(row: dict[str, Any]) -> dict[str, Any] | None:
    return match_donor(str(row.get("name") or ""), row.get("kind") or None)


def salvage(names: list[Any]) -> list[dict[str, Any]]:
    """What each thing a person has is and usually gives, what to test first and what can hurt them. ``names`` are names, or rows with the ``kind``
    the person picked. Where HS is not sure of the kind it asks, and says nothing about an inside."""
    out = []
    for row in names:
        got, d = named(row), donor_of(row if isinstance(row, dict) else {"name": row})
        out.append({"name": row["name"] if isinstance(row, dict) else row, "is": {k: got[k] for k in ("kind", "say", "sure", "choices", "why", "ask", "note", "said") if k in got}, "match": None if d is None else {
            "id": d["id"], "name": d["name"], "gives": d.get("gives") or {}, "first_tests": d.get("first_tests") or [],
            "hazards": d.get("hazards") or [], "skip_if": d.get("skip_if") or [], "mapped": bool(device_names.map_id(d["id"])), **({"map": device_names.map_id(d["id"])} if device_names.map_id(d["id"]) else {}), **({"made_by": d["made_by"]} if d.get("made_by") else {})}})
    return out


def maps_of(state: dict[str, Any]) -> list[str | None]:
    """For each thing the person has, in their order, the id of the splice map HS has of that kind of device."""
    found = [donor_of(h) for h in (state.get("request") or {}).get("have") or [] if isinstance(h, dict)]
    return [device_names.map_id(d["id"]) if d else None for d in found]


def _have(rows: Any) -> list[dict[str, str]]:
    out = []
    for row in rows if isinstance(rows, list) else []:
        row = row if isinstance(row, dict) else {"name": row}
        name = " ".join(str(row.get("name") or "").split())[:160]
        measured = {str(k)[:120]: float(v) for k, v in (row.get("measured") if isinstance(row.get("measured"), dict) else {}).items()
                    if isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v)}
        kind = " ".join(str(row.get("kind") or "").lower().split())
        if kind and kind not in device_names.names()["kinds"]:
            raise BuildError(f"HS has no kind {kind!r} for {name}. One of: {', '.join(device_names.names()['kinds'])}.")
        if name:
            out.append({"name": name, "condition": " ".join(str(row.get("condition") or "").split())[:240],
                        **({"kind": kind} if kind else {}), **({"measured": measured} if measured else {}), **({"mending": mending} if (mending := find_fault_cost.carried(row.get("mending"))) else {})})
    return out[:40]


def request_text(goal: str, have: list[dict[str, str]], budget_ntd: float | None) -> str:
    """The request as one client message, so the readers and the designer see what the person said and nothing else."""
    text = goal.strip()
    if have:
        text += "\n\nI already have: " + "; ".join(h["name"] + (f", {device_names.names()['kinds'][h['kind']]['say']}" if h.get("kind") not in (None, "", "other") else "") + (f" ({h['condition']})" if h["condition"] else "") for h in have) + "."
    if budget_ntd:
        text += f"\n\nMy budget is NT${budget_ntd:,.0f}."
    return text


def inventory(have: list[dict[str, str]]) -> list[dict[str, Any]]:
    rows = []
    for item, found in zip(have, salvage(have)):
        m, is_ = found["match"], found["is"]
        note = "HS matched this by name; the actual device is not confirmed"
        rows.append({"id": f"own-{len(rows) + 1}", "item": item["name"], **({"measured": item["measured"]} if item.get("measured") else {}),
                      "condition": item["condition"] or "not stated", "tested": False,
                     **({"catalogue_donor": m["id"], "catalogue_name": m["name"], "usually_gives": m["gives"],
                         "test_first": m["first_tests"], "hazards": m["hazards"],
                         **({"splice_map": m["map"]} if m.get("map") else {})} if m else {}),
                     **({"kind": is_["kind"]} if is_["kind"] else {"may_be": is_["choices"]} if is_["choices"] else {}),
                     "note": ". ".join(filter(None, [m and note, fact_of(item) or (None if m or is_["choices"] else "not in HS's donor catalogue: its parts and ratings are unknown"), not_sure(is_)]))})
    return rows


# ------------------------------------------------------------------------------------------------------- the build

def read_request(text: str, lanes: tuple = READERS) -> dict[str, Any]:
    from . import request_reader

    return _first(lambda text, **lane: request_reader.read(text, **_asking(lane), **({"inside": inside} if (inside := request_parts.ASKED.get()) else {})), text, lanes)


def read_rules(text: str, lanes: tuple = (("claude", "main"), ("cli-helium", "b"), ("cli-helium", "a"), ("helium", "b"), ("neon", "a"), ("cli-helium", "skip"), ("helium", "skip"))) -> dict[str, Any]:
    from . import behaviour_reader

    return _first(lambda text, **lane: behaviour_reader.read(text, **_asking(lane)), text, lanes)


def research_design(text: str, lanes: tuple = (("claude", "main"), ("cli-helium", "a"), ("cli-helium", "b"), ("neon", "b"), ("neon", "a"), ("cli-helium", "skip"), ("helium", "skip"))) -> dict[str, Any]:
    from . import design_researcher

    return _first(lambda text, **lane: design_researcher.research(text, **_asking(lane)), text, lanes)


# A reading is one short question. Claude, on the owner's plan, took 22 s and 7,400 tokens for one (24 Dec 2026), next to nothing beside a design, and planned the cat's
# water as a strong agent did; so where he lets HS use the plan it reads first. On the command line it takes about 17 seconds, so an account with too little left for a design is still asked first for that; in
# line for the web page the same question took 12 min 50 s (24 Dec 2026). It is about 18,000 tokens each time: some ten of them used up the last per cent of a week.
_CLI = tuple((f"{build_flow.CLI}helium", account) for account in ("b", "a"))


def read_idea(goal: str, have: str, lanes: tuple = (("claude", "main"), *_CLI, ("helium", "b"), ("helium", "a"), ("cli-helium", "skip"), ("helium", "skip"))) -> dict[str, Any]:
    names = [h for h in have.split("; ") if h]
    # what a map says of this very model comes to the person as lines of its own (``with_devices``); the reader's lines must agree with them
    facts = [row["en"] for thing in owned_things([{"name": n} for n in names], goal)["things"] for row in splice_facts.lines(thing)]
    known = known_of(names) + ([f"HS adds these lines itself. Say nothing that disagrees with them, and do not repeat them: {' '.join(facts)}"] if facts else [])
    return _first(lambda text, **lane: idea_reader.read(text, have, known=known, **_asking(lane), **({"inside": inside} if (inside := request_parts.ASKED.get()) else {})), goal, lanes)


def _asking(lane: dict[str, str]) -> dict[str, Any]:
    """How to ask a lane: a command-line one gets its own way of asking, in an empty folder and read-only; the account of last resort has a minute."""
    if lane["model"] == "claude":
        return {**lane, "ask": claude_designer.answers}
    if not lane["model"].startswith(build_flow.CLI):
        if lane["account"] not in allowance.LAST:
            return lane
        from .salvage_judge import gemini_ask

        return {**lane, "ask": gemini_ask(lane["model"], lane["account"], thinking="medium", timeout_s=allowance.LAST_MOST_S, most_s=allowance.LAST_MOST_S)}
    from . import machine_loop as ml

    def ask(prompt: str) -> str:
        runner, model, account = ml.load_agy_runner(), lane["model"].removeprefix(build_flow.CLI), lane["account"]
        with tempfile.TemporaryDirectory(prefix="hs_reading_") as empty:
            said = runner.run_agy(prompt, runner.resolve_model(model, "medium", account), Path(empty), "read-only", account, allowance.LAST_MOST_S if account in allowance.LAST else 75)
        if not said.get("ok"):
            raise RuntimeError(str(said.get("error") or "it gave no reason")[:300])
        return str(said.get("text") or said.get("result") or "")
    return {**lane, "ask": ask}


NAMED_ONLY = "named in the request, not in the list of what they have"


def things_of(have: list[dict[str, Any]], goal: str) -> list[dict[str, Any]]:
    """The things a design starts from: those the person listed, and a device HS has a map of that only the request names ("a box that runs a Xiaomi 11 Lite 5G")."""
    had = {named(h)["kind"] for h in have}
    return [*have, *({"name": d["written"], "condition": NAMED_ONLY} for d in device_names.named_in(goal) if (device_names.map_id(d["donor"]) or splice_facts.made_for(d["written"])) and d["kind"] not in had)]


def owned_things(have: list[dict[str, Any]], goal: str = "", idea: dict[str, Any] | None = None) -> dict[str, Any]:
    """``owned.json``: the person's things, the catalogue entry of each, what decides a design about it, and what its map says for this request (``splice_facts``).
    A limit out of a map that the person changed or struck out in ``idea`` is no longer held: their own words stand in its place."""
    rows = things_of(have, goal)
    owned = owned_parts.things(rows, [(donor_of(h) or {}).get("id") for h in rows])
    for t in owned["things"]:
        if (m := splice_ask.for_donor(t["donor"])) and m.get("made_by"):
            t.update(gives=splice_facts.gives(m), made_by=m["made_by"])
    mapped = [t for t in owned["things"] if splice_ask.for_donor(t["donor"])]
    lines = {r["id"] for r in (idea or {}).get("lines") or [] if r.get("inside")}
    for thing, h in zip(owned["things"], rows):
        if text := ". ".join(filter(None, [fact_of(h), not_sure(named(h))])):
            thing["known"] = text
        if h.get("condition") == NAMED_ONLY:
            thing["assumed_owned"] = True
        if got := splice_facts.inside(h, thing["donor"], goal, alone=len(mapped) == 1):
            if (idea or {}).get("devices"):
                got["holds"] = [x for x in got["holds"] if f"{thing['id']}-{x['id']}" in lines]
            thing["inside"] = got
    return owned


def tell_parts(state: dict[str, Any], answered: Any = None) -> None:
    """Which modules of each device the request uses and which it leaves out, into the job's ``splice.json``: "not said yet" at once, and as the reading of the
    request answers (``answered``) when it is there. What a person changed there stays. It is said beside the design, so it can never stop a build."""
    req, idea = state["request"], state.get("idea")
    try:
        owned = owned_things(req["have"], req["goal"], idea)
        if isinstance(answered, list):
            state["inside"] = request_parts.held(answered, owned, request_parts.said(req["goal"], idea))
        splice_record.fill(Path(state["job_dir"]), {"by": request_parts.NOT_YET if state.get("inside") is None else request_parts.BY, "devices": request_parts.read(owned, req["goal"], state.get("inside"))})
        (state.get("broke") or {}).pop("parts", None)
    except (OSError, ValueError, KeyError, TypeError, AttributeError, IndexError) as exc:
        from . import own_fault

        state["broke"] = {**(state.get("broke") or {}), "parts": own_fault.said("which parts of the old devices are used", exc, str(state.get("title") or ""))}


def reading(goal: str, have: Any) -> dict[str, Any]:
    """{splice, joins} of a request that is still being typed: nobody has read it, so only what the tests hold it to and what the person chose stands there."""
    from . import splice_joins

    rows = _have(have)
    record = splice_record.checked({"by": request_parts.NOT_YET, "devices": request_parts.read(owned_things(rows, goal), goal)})
    return {"splice": record, "joins": splice_joins.look(record, rows, [(d := donor_of(h)) and device_names.map_id(d["id"]) for h in rows])}


def _ask_parts(state: dict[str, Any]) -> None:
    """What the next reading of the request is asked besides: the parts of the person's devices."""
    try:
        request_parts.ASKED.set(request_parts.question(owned_things(state["request"]["have"], state["request"]["goal"], state.get("idea"))))
    except (ValueError, KeyError, TypeError, AttributeError, IndexError):
        request_parts.ASKED.set("")


def with_devices(idea: dict[str, Any], req: dict[str, Any]) -> dict[str, Any]:
    """The idea with what HS's maps say of the person's devices as assumed lines, each with its source. Once: what the person then changes stays changed."""
    if not idea.get("ran") or idea.get("verdict") == "no" or idea.get("devices"):
        return idea
    rows = [row for thing in owned_things(req["have"], req["goal"])["things"] for row in splice_facts.lines(thing)]
    return {**idea, "devices": True, "lines": [*(idea.get("lines") or []), *rows]} if rows else idea


def not_sure(got: dict[str, Any]) -> str | None:
    """For whoever designs: that the kind is open, and what follows from it."""
    return None if got["sure"] or not got["choices"] else f"HS is not sure what this is: {got['why']} {got['ask']} Do not build on one of them; say which one the design needs, and have the person look first"


def fact_of(row: dict[str, Any]) -> str | None:
    """What decides a design about this thing, from its everyday name or from the kind its model is."""
    got = named(row)
    return household.fact(str(row.get("name") or ""), got["kind"] if got["sure"] else None) or got.get("note")


def known_of(have: list[Any]) -> list[str]:
    """What HS knows of the things a person has, one line each, for whoever plans with them. A name, or a row with the kind they said it is."""
    out = []
    for row in have:
        row = row if isinstance(row, dict) else {"name": row}
        name, got, d = str(row["name"]), named(row), donor_of(row)
        if got["sure"] and got["kind"] != "other" and got["kind"] not in name.lower():
            name += f" ({got['say']})"
        gives = [] if d is None else [*(f"{k.replace('_', ' ')}: {v}" for k, v in (d.get("gives") or {}).items()), *(d.get("hazards") or [])[:2]]
        if m := splice_ask.for_donor(d and d["id"]):
            gives.append("known splices: " + ", ".join(s["function"] for s in m["splices"]))
        if text := "; ".join([*filter(None, [fact_of(row), not_sure(got)]), *gives]):
            out.append(f"{name}: {text}")
    return out


def _chosen(record: Any, have: list[dict[str, str]]) -> dict[str, Any] | None:
    """What the person took out of their old devices and joined before the design began. A join that would destroy something is no way to begin."""
    if not record:
        return None
    try:
        checked = splice_record.checked(record)
    except splice_record.BadRecord as exc:
        raise BuildError(str(exc)) from exc
    if bad := splice_joins.refused(checked, have, maps_of({"request": {"have": have}})):
        raise BuildError(f"{bad[0]['a']} cannot be joined to {bad[0]['b']}: {bad[0]['says']}")
    return checked


def start(payload: dict[str, Any], *, reader: Callable[[str], dict] | None = None, designer: Callable | None = None,
          wait: bool = False, rule_reader: Callable[[str], dict] | None = None, researcher: Callable[[str], dict] | None = None,
          reviewer: Callable[[Path, str, str], tuple[str, str]] | None = None, idea_of: Callable[[str, str], dict] | None = None,
          idea: dict[str, Any] | None = None) -> dict[str, Any]:
    """``rule_reader``, ``researcher``, ``reviewer`` and ``idea_of`` follow ``reader``: a caller that reads the facts itself and gives none gets none.
    ``idea`` is a reading of the request that stands (an earlier version's, with what the person changed in it)."""
    goal = str(payload.get("goal") or "").strip()
    if len(re.findall(r"\w", goal)) < 2:
        raise BuildError("Say in a few words what you want it to do.")
    if len(goal) > 6000:
        raise BuildError("Keep the goal under 6,000 characters.")
    have = _have(payload.get("have"))
    budget = payload.get("budget_ntd")
    if budget in ("", None):
        budget = None
    elif isinstance(budget, bool) or not isinstance(budget, (int, float)) or not 0 < budget < 1e8:
        raise BuildError("The budget must be an amount in NT$.")
    who = str(payload.get("designer") or "")  # none chosen: HS takes the one with allowance left when the design starts
    if designer is None and who and who != build_flow.OWN_AGENT and who not in {d["id"] for d in designers()}:
        raise BuildError("HS does not know that designer. Leave the choice to HS, or pick one from the list.")
    record = _chosen(payload.get("splice"), have)
    build_id = uuid.uuid4().hex[:12]
    job = root() / build_id
    job.mkdir(parents=True, mode=0o700)
    if record:
        splice_record.save(job, record)
    title = " ".join(str(payload.get("title") or "").split())[:80] or _title(goal)
    state: dict[str, Any] = {
        "id": build_id, "kind": "build", "state": "running", "stage": "reading", "title": title, "job_dir": str(job),
        "request": {"goal": goal, "have": have, "budget_ntd": budget}, "model": "" if who == build_flow.OWN_AGENT else who, "chosen": who, "idea": idea, "titled": bool(payload.get("title")), "started_at": time.time(), "turns": [],
        "result": None, "buildability_gate": None, "error": None}
    journal = receipts()
    if re.fullmatch(r"[0-9a-f]{12}", str(payload.get("after") or "")):
        state["after"] = payload["after"]  # the design this one is a new version of
    if payload.get("work") == "session":
        return _on_the_desk(state, journal, record)
    if idea is None and len(goal) <= ROUGH_UP_TO and (idea_of or reader is None):
        state["stage"] = "understanding"
    lease = journal.begin(state)
    (job / "inventory.json").write_text(json.dumps(inventory(things_of(have, goal)), indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    tell_parts(state)
    return _launch(state, journal, lease, {"reader": reader, "rule_reader": rule_reader, "researcher": researcher, "designer": designer,
                                           "reviewer": reviewer, "idea_of": idea_of}, wait)


def _on_the_desk(state: dict[str, Any], journal: AgentRunReceipts, record: dict[str, Any] | None) -> dict[str, Any]:
    """A new project that is worked on live from its first line (``work_session``): its brief and the tests that follow from the words by rule, and an empty design. No model is asked."""
    from . import agent_job

    job, req = Path(state["job_dir"]), state["request"]
    try:
        agent_job.new(job, req["goal"], have=req["have"], budget_ntd=req["budget_ntd"], title=state["title"], self_check=False)
    except agent_job.JobError as exc:
        shutil.rmtree(job, ignore_errors=True)
        raise BuildError(f"{str(exc)[0].upper()}{str(exc)[1:]}.") from exc
    with (job / "brief.md").open("a", encoding="utf-8") as fh:
        fh.write("\n" + buy_instead.ASK + ("\n" + splice_joins.for_brief(record).strip() + "\n" if record else ""))
    state["asked_instead"] = True
    (job / "design").mkdir(exist_ok=True)
    state.update(state="waiting", stage="session", wait={"since": time.time(), "until": None})
    os.close(journal.begin(state))
    return state


def go_on(build_id: str, wait: bool = False, **roles: Callable | None) -> dict[str, Any]:
    """Take up a waiting build again, in its own folder and from where it was."""
    journal = receipts()
    try:
        state, lease = journal.resume(build_id)
    except RunConflict as exc:
        raise BuildError("This one is already going.") from exc
    (Path(state["job_dir"]) / ".stop").unlink(missing_ok=True)
    # what it lay still is no time it was worked on
    if lay := (state.get("wait") or {}).get("since"):
        state["waited_s"] = float(state.get("waited_s") or 0) + max(0.0, time.time() - float(lay))
    state.update(error=None, finished_at=None, wait=None)
    return _launch(state, journal, lease, {**_GIVEN.get(build_id, {}), **roles}, wait)


_GIVEN: dict[str, dict[str, Any]] = {}  # the readers and the designer a caller gave a build, for when it goes on in this same program


def _launch(state: dict[str, Any], journal: AgentRunReceipts, lease: int, given: dict[str, Any], wait: bool) -> dict[str, Any]:
    own = given.get("reader") is not None
    if own or given.get("designer"):
        _GIVEN[state["id"]] = given
    roles = {"reader": given.get("reader") or read_request, "designer": given.get("designer"),
             **{k: given.get(k) or (None if own else default) for k, default in (("rule_reader", read_rules), ("researcher", research_design), ("reviewer", review_design), ("idea_of", read_idea))}}
    worker = threading.Thread(target=_work, args=(state, journal, lease, roles), daemon=True, name=f"hs-build-{state['id']}")
    first = json.loads(json.dumps(state))  # the worker changes ``state`` from here on
    try:
        worker.start()
    except RuntimeError:
        state.update(state="error", error="The build could not start.", finished_at=time.time())
        journal.save(state)
        os.close(lease)
        raise
    if wait:
        worker.join()
        return dict(state)
    return first


def _go_on_from(build_id: str, brief: Path) -> None:
    """A new version of a kept project starts from that project. A build's own earlier versions are not handed on."""
    from . import kept_projects

    try:
        before = receipts().get(build_id)
        said = kept_projects.brief_section(before) if before.get("kept") else ""
    except (FileNotFoundError, RunUnavailable, BuildError, OSError):
        return  # it is gone or was changed by hand; the request stands by itself
    with brief.open("a", encoding="utf-8") as fh:
        fh.write(said)


def _title(goal: str) -> str:
    first = re.split(r"(?<=[.!?])\s|\n", goal, maxsplit=1)[0].strip().rstrip(".")
    return first if len(first) <= 72 else first[:72].rsplit(" ", 1)[0] + "..."


FRESH_CLAUDE = "a fresh Claude, on your plan"
READ_AS_CLAUDE = ("brief.md is a client's request and design/ a proposed design for it, made by somebody else. Read every file in this folder and nothing else; change nothing. Answer from what the files say, "
                  "citing file and line and giving the figures; say plainly when something is wrong. Begin with one line 'Blocking: N', N the number of defects that would stop the machine being built, installed "
                  "or run safely as the brief requires, or that make a stated number false; list those first, numbered, then anything else under 'Polish'.\n\n")


def review_design(view: Path, question: str, designed_by: str = "") -> tuple[str, str]:
    """A second model reads the whole design: (who read it, what it said). Never the model that made it. Where the first
    reader gives no verdict another is asked; if none does, that is what is reported."""
    from . import machine_agent_loop as al

    # A fresh Claude first, where the owner has turned that on: on 2026-12-24 seven of them, each with a turntable's pack and nothing else, brought 40
    # findings that were all accepted, four of them blocking; Neon brought two, both wrong. It may read a design another Claude made: it knows nothing of the making.
    # Then Opus: given two keyboards that passed the suite it found ten faults a builder would meet, where Neon found prices
    # (2026-12-23). The others stand in when it does not answer, and never read their own design.
    meters = allowance.read()

    def on_the_web(model: str) -> str:
        """Asked of each account in turn, one that is signed out left alone, and waited for where all have had their calls for the hour."""
        def ask(_: str, *, model: str, account: str) -> dict[str, Any]:
            if account in allowance.LAST and not build_flow.awake(account):
                return {"ran": False, "why": "no model answered (nothing came back within a minute)"}
            text = al.browser_judge(model, account)(view, question)
            silent = text.startswith("Not read: the judge did not answer")
            return {"ran": al.blocking_count(text) is not None, "text": text, "why": f"no model answered ({text})" if silent else text}
        return str(_first(ask, question, tuple((model, account) for account in ("b", "a", *allowance.LAST))).get("text") or "")

    readers = [*([(FRESH_CLAUDE, "", lambda: claude_designer.reader()(view, READ_AS_CLAUDE + question))] if claude_designer.ready() else []),
               *((who, "opus", lambda name=name, account=account: al.agy_judge(name, account)(view, question)) for who, name, account in (("Claude Opus", "opus", "a"), ("Claude Opus 4.6", "opus46", "b"))
                 if allowance.lane(f"{name}:{account}", meters)["ready"]),
               ("Gemini Neon", "neon", lambda: on_the_web("neon")), ("Gemini Helium", "helium", lambda: on_the_web("helium"))]
    who, text = "", ""
    for who, model, judge in readers:
        if model and model in designed_by:
            continue
        try:
            text = judge()
        except Exception as exc:  # noqa: BLE001 - a reader that cannot be reached is no verdict, and must not end the build
            text = f"Not read: {who} did not answer ({str(exc)[:200]}). No verdict."
        if al.blocking_count(text) is not None:
            break
    return who, re.sub(r"[\w.+-]+@[\w-]+\.[\w.]+", "(account)", text)


def rule_on(case: str, designed_by: str = "") -> tuple[str, str]:
    """A disputed test read by a model that did not make the design: (its answer, who it is)."""
    from . import agent_job_rulings as rl

    if claude_designer.ready():
        return rl.ask(case, "claude")
    return rl.ask(case, "helium" if "neon" in designed_by else "neon")


def _reviewed(row: dict[str, Any] | None, by: str = "") -> dict[str, Any] | None:
    """What the reviewer says of the design as delivered. ``blocking`` None: it was not read, which is not a clean review."""
    if not row:
        return None
    last = row.get("revised") and row.get("revised_passes")
    return {"by": by, "blocking": row.get("blocking_after") if last else row.get("blocking"), "text": str(row.get("text_after" if last else "text") or ""),
            **({"first": {"blocking": row.get("blocking"), "text": str(row.get("text") or "")}} if last else {})}


def recheck(build_id: str) -> dict[str, Any]:
    """Judge a finished design again with HS's tests as they are now. The design is not touched."""
    from . import machine_agent_loop as al, prompt_to_job as ptj

    journal = receipts()
    state = journal.get(build_id)
    job = Path(state["job_dir"])
    if state.get("kept") or state.get("state") != "done" or not (job / "design/machine.json").is_file():
        raise BuildError("Only a finished build with a design can be checked again.")
    ptj.refresh_suite(job)
    al.ask_shops(job, job / "design")
    verdict = al.run_suite(job, job / "design")
    papers.looked_anew(job, "prices", "tests")
    failures = verdict.get("failures") or []
    result = state.get("result") or {}
    state["result"] = {**result, "ok": bool(verdict.get("ok")), "result": verdict,
                       "summary": f"checked again: {'passes' if verdict.get('ok') else f'{len(failures)} failure(s)'}"}
    state["rechecked_at"] = time.time()
    journal.save(state)
    return state


stop = build_flow.stop


DRAFT_AFTER_S, UNDERSTOOD_BY_S, RESEARCH_S = 90.0, 600.0, 600.0


def _understand(state: dict[str, Any], idea_of: Callable | None, stage: Callable[[str], None]) -> None:
    """A rough request completed by stated assumptions, and the questions that have to be answered first. When no model has answered after a minute and a half the
    person sees a plain draft made without one; it is replaced when the reading comes, and stands when none has come after ten minutes."""
    idea, req = state.get("idea"), state["request"]
    if idea is None and idea_of is not None and len(req["goal"]) <= ROUGH_UP_TO:
        said = lambda h: f", {device_names.names()['kinds'][h['kind']]['say']}" if h.get("kind") not in (None, "", "other") else ""  # noqa: E731
        have = [h["name"] + said(h) + (f" ({h['condition']})" if h["condition"] else "") for h in req["have"]]
        _ask_parts(state)
        asked = _side_by_side(req["goal"], {"idea": lambda goal: idea_of(goal, "; ".join(have))})["idea"]
        began = time.time()
        while idea is None:
            try:
                idea = asked(timeout=min(5.0, DRAFT_AFTER_S))
            except TimeoutError:
                waited = time.time() - began
                if waited >= DRAFT_AFTER_S and state["idea"] is None:
                    state["idea"] = idea_reader.plain(req["goal"], have)
                if waited >= UNDERSTOOD_BY_S:
                    idea = state["idea"]
                stage("understanding")  # stops here if the person said so
        if not idea.get("ran"):
            idea = {**idea_reader.plain(req["goal"], have), "why": idea.get("why")}
        idea = with_devices(idea, req)
        answered = idea.pop("inside", None)
        state["idea"] = idea
        tell_parts(state, answered)
        if idea.get("title") and not state.get("titled"):
            state["title"] = idea["title"]
    if (idea or {}).get("questions"):
        raise build_flow.Wait("question")


def _prepare(state: dict[str, Any], job: Path, roles: dict[str, Any], stage: Callable[[str], None]) -> None:
    """The brief, the tests and what the best designs of the kind do: everything a designer starts from."""
    from . import prompt_to_job as ptj

    req, idea = state["request"], state.get("idea")
    stage("reading")
    text = idea_reader.request_text(request_text(req["goal"], req["have"], req["budget_ntd"]), idea)
    (job / "request.txt").write_text(text + "\n", encoding="utf-8")
    _ask_parts(state) if state.get("inside") is None or request_parts.said(req["goal"], idea) != req["goal"].strip() else request_parts.ASKED.set("")  # again where the person has said more since
    made = _side_by_side(text, {what: _kept(job, what, roles[role]) for what, role in (("facts", "reader"), ("rules", "rule_reader"), ("research", "researcher")) if roles[role] is not None})
    reader, rule_reader = lambda _: made["facts"](), (lambda _: made["rules"]()) if "rules" in made else None
    scaffold = ptj.scaffold_job(text, job, name=state["title"], budget_ntd=req["budget_ntd"], reader=reader, rule_reader=rule_reader)
    tell_parts(state, (scaffold.get("request_reading") or {}).get("inside"))
    state["tests"] = {k: (scaffold.get("function_checks") or {}).get(k) for k in ("class", "not_checked", "cannot", "rules", "rules_not_read")}
    for rule in state["tests"]["rules"] or []:
        rule["assumed"] = idea_reader.assumed(str(rule.get("quote") or ""), idea)
    state["reading"] = {k: (scaffold.get("request_reading") or {}).get(k) for k in ("ran", "why", "open")}
    if roles["reader"] is read_request and not state["reading"]["ran"] and int(state.get("unread") or 0) < 2:
        state["unread"] = int(state.get("unread") or 0) + 1  # designed unread, it would have nothing to be tested against
        raise build_flow.Wait("allowance", time.time() + build_flow.TRY_AGAIN_S, "nobody could read the request")
    if not scaffold["ok"]:
        raise BuildError("HS could not prove its own tests catch faults for this request, so nothing was designed.")
    if idea and idea.get("lines"):
        with (job / "brief.md").open("a", encoding="utf-8") as fh:
            fh.write(idea_reader.brief_section(idea))
    if things_of(req["have"], req["goal"]):
        from .junk_catalogue import catalogue

        owned = owned_things(req["have"], req["goal"], idea)
        (job / owned_parts.FILE).write_text(json.dumps(owned, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        with (job / "brief.md").open("a", encoding="utf-8") as fh:
            fh.write(owned_parts.brief(owned, catalogue()))
    with (job / "brief.md").open("a", encoding="utf-8") as fh:
        fh.write("\n" + buy_instead.ASK)
    state["asked_instead"] = True
    if chose := splice_joins.for_brief(splice_record.load(job)):
        with (job / "brief.md").open("a", encoding="utf-8") as fh:
            fh.write(chose)
    if state.get("after"):
        _go_on_from(state["after"], job / "brief.md")
    if state["tests"]["cannot"]:
        if not any(str(row["id"]).startswith("c") for row in (idea or {}).get("lines") or []):
            state["idea"] = {"ran": True, "lines": [], **(idea or {}), "questions": [
                {"id": f"c{i}", "ask": f"This cannot be built as written: {why}.", "why": "Two things in the request rule each other out.",
                 "suggest": CANNOT, "en": CANNOT, "options": []} for i, why in enumerate(state["tests"]["cannot"], 1)]}
            raise build_flow.Wait("question")
        state["tests"].update(cannot=[], not_checked=[*(state["tests"]["not_checked"] or []), *(
            {"kind": "setpoint", "quote": why, "why": "The person was told and answered; HS has no test for how it is solved."} for why in state["tests"]["cannot"])])
    if roles["researcher"] is not None:
        stage("researching")
        # what the best designs of this kind do, before anything is drawn; a build without it goes on, and says so
        try:
            found = made["research"](timeout=RESEARCH_S)
        except TimeoutError:
            found = {"ran": False, "why": "no reader answered in time"}
        (job / "design_research.json").write_text(json.dumps(found, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        state["research"] = {k: found.get(k) for k in ("ran", "why", "kind")} | {"products": len(found.get("products") or [])}
        from .design_researcher import brief_section

        with (job / "brief.md").open("a", encoding="utf-8") as fh:
            fh.write("\n" + brief_section(found))
    state["prepared"] = True


def _kept(job: Path, what: str, read: Callable[[str], dict] | None) -> Callable[[str], dict] | None:
    """A reading that was made is not made again when the build is taken up after a wait or a restart: each takes a call and minutes in line."""
    if read is None:
        return None

    def again(text: str) -> dict:
        at = job / ".readings" / f"{what}-{hashlib.sha256(text.encode()).hexdigest()[:16]}.json"
        if isinstance(had := _json(at), dict):
            return had
        got = read(text)
        if got.get("ran"):
            at.parent.mkdir(exist_ok=True)
            at.write_text(json.dumps(got, ensure_ascii=False), encoding="utf-8")
        return got
    return again


def _side_by_side(text: str, reads: dict[str, Callable[[str], dict]]) -> dict[str, Callable[..., dict]]:
    """The readings of a request at once: each waits minutes for its turn on its account. Each is waited for where it is used."""
    pool = ThreadPoolExecutor(max_workers=len(reads))
    out = {what: pool.submit(contextvars.copy_context().run, read, text).result for what, read in reads.items()}
    pool.shutdown(wait=False)
    return out


def _designers(state: dict[str, Any]) -> list[str]:
    """Who designs, best first, by what each has left now; when none has anything left the build waits."""
    ids = [d["id"] for d in designers()]
    first = state.get("chosen") or None
    meters = allowance.read()
    lanes, until = allowance.order(ids, first, meters)
    if not lanes:
        raise build_flow.Wait("allowance", until)
    was = str(state.get("model") or "") if state.get("turns") else ""
    build_time.moved(state, lanes[0], allowance.lane(was, meters)["says"] if was and was != lanes[0] else "")
    if first and lanes[0] != first:
        state["instead_of"] = {"id": first, "why": allowance.lane(first, meters)["says"]}
    return lanes


def _work(state: dict, journal: AgentRunReceipts, lease: int, roles: dict[str, Any]) -> None:
    from . import buildability_gate, machine_agent_loop as al, machine_loop as ml

    designer, reviewer = roles["designer"], roles["reviewer"]

    job = Path(state["job_dir"])

    def stage(name: str) -> None:
        if (job / ".stop").exists():
            raise Stopped
        state["stage"] = name
        journal.save(state)

    saving = threading.Lock()
    state["line"] = None

    def tell(line: dict[str, Any] | None) -> None:
        """Where the call that is being waited for stands in line, for the person who waits with it."""
        with saving:
            state["line"] = line
            journal.save(state)
    build_flow._TELL.set(tell)

    def used(call: dict[str, Any]) -> None:
        """What a call to Claude took of the owner's plan, added to this build's sum."""
        with saving:
            state["claude"] = claude_designer.add_up(state.get("claude") or {}, call)
            journal.save(state)
    claude_designer.USED.set(used)
    stoppable.STOP.set((job / ".stop").exists)

    def nap(seconds: float) -> None:
        until = time.time() + seconds
        while (left := until - time.time()) > 0:
            if (job / ".stop").exists():
                raise Stopped
            time.sleep(min(left, 5.0))

    def on_turn(row: dict[str, Any]) -> None:
        state["turns"].append({k: row.get(k) for k in ("turn", "kind", "ok", "failures", "designer_ok", "designer_seconds",
                                                       "designer_error", "designer_said") if row.get(k) is not None}
                              | {"tools": _asked(row.get("requests"))})
        journal.save(state)
        if (job / ".stop").exists():
            raise Stopped

    try:
        if not state.get("prepared"):
            if state.get("idea") is None and roles["idea_of"] is not None:
                stage("understanding")
            if (state.get("idea") or {}).get("plain") and not state.get("titled") and state["stage"] == "understanding":
                state["idea"] = None  # cut short while only the plain draft was there: ask again
            _understand(state, roles["idea_of"], stage)
            if (state.get("idea") or {}).get("verdict") == "no":
                state.update(state="done", stage="refused", finished_at=time.time())
                journal.save(state)
                return
            _prepare(state, job, roles, stage)
        if build_flow.to_hand_over(state):
            raise build_flow.Wait("own_agent")
        relay = None
        if designer is None:
            def make(lane: str) -> Callable:
                model, account = lane.rsplit(":", 1)
                if model.startswith("web-"):  # one call a turn, through the browser
                    from . import web_designer

                    return web_designer.web_designer(model=model.removeprefix("web-"), account=account)
                if lane == claude_designer.LANE:
                    return claude_designer.claude_designer()
                return ml.agy_designer(model=model, account=account, timeout_s=1500)

            designer = relay = build_flow.Relay(_designers(state), make, lambda lane: build_time.moved(state, lane, relay.why), sleep=nap, chosen=str(state.get("chosen") or ""))
        stage("designing")

        read_by = [""]

        def second_reader(view: Path, question: str) -> str:
            stage("reviewing")
            read_by[0], text = reviewer(view, question + second_reading.PLAIN_ASK + not_finished.for_the_reader(job, view / "design/machine.json") + second_reading.ask_again(job), str(state.get("model") or ""))
            second_reading.record(job, view, read_by[0], text)  # at once: a run that is stopped later must not take what was found with it
            stage("designing")
            return text
        res = al.run_agent_loop(job, designer, turns=18 if str(state["model"]).startswith("web-") else 12, submissions=4, on_turn=on_turn, resume=bool(state["turns"]), ruler=(lambda case: rule_on(case, str(state.get("model") or ""))) if relay is not None else None, review=second_reader if reviewer is not None else None)
        if relay is not None and relay.out and not res["ok"] and int(state.get("waits") or 0) < build_flow.MOST_WAITS:
            state["waits"] = int(state.get("waits") or 0) + 1  # every account ran dry in the middle: what there is stays, and it goes on when one is back
            _, until = allowance.order([d["id"] for d in designers()], None, allowance.read(fresh=True))
            raise build_flow.Wait("allowance", until or time.time() + build_flow.TRY_AGAIN_S)
        gate = buildability_gate.audit_design(job / "design") if any((job / "design").iterdir()) else None
        state.update(state="done", stage="finished", buildability_gate=gate, finished_at=time.time(), picture_started=time.time(),
                     result={k: res.get(k) for k in ("ok", "summary", "stopped", "turns", "submissions", "result")} | {"review": _reviewed(res.get("review"), read_by[0])})
        journal.save(state)
        _take_picture(state, journal)
    except build_flow.Wait as exc:
        state.update(state="waiting", stage=exc.stage, wait={"since": time.time(), "until": exc.until, "why": exc.why})
        if not _goes_over(state):  # else it is said when the folder is there, not before
            journal.save(state)
    except Stopped:
        state.update(state="done", stage="stopped", error="You stopped this build.", finished_at=time.time())
        if not _goes_over(state):
            journal.save(state)
    except BuildError as exc:
        state.update(state="error", error=str(exc), finished_at=time.time())
        journal.save(state)
    except Exception as exc:  # noqa: BLE001 - a build that dies says so; the folder keeps what it had
        state.update(state="error", error=f"The build stopped on an error: {type(exc).__name__}: {str(exc)[:300]}", finished_at=time.time())
        journal.save(state)
    finally:
        papers.looked_anew(job, "design", "prices", "tests")  # this run made them anew, or HS took them away itself
        try:
            _hand_over(state, journal)
        finally:
            os.close(lease)


def _goes_over(state: dict[str, Any]) -> bool:
    """Whether the run that ends here is handed to the person's own agent now."""
    job = Path(state["job_dir"])
    asked = (job / build_flow.OWN).exists()
    if not asked and state.get("chosen") != build_flow.OWN_AGENT or state["stage"] in ("question", "refused") or state["stage"] == "stopped" and not asked:
        return False
    return (job / "brief.md").is_file() and (job / "acceptance.py").is_file()  # HS could not read it yet: why stands, and there is nothing to hand over


def _hand_over(state: dict[str, Any], journal: AgentRunReceipts) -> None:
    """The end of a run that the person's own agent goes on with, whether that was chosen at the start or while a designer was at work.
    The record says so only when the folder is written: whoever looks finds the line to paste."""
    mark = Path(state["job_dir"]) / build_flow.OWN
    goes, asked = _goes_over(state), mark.exists()
    if asked:
        state["chosen"] = build_flow.OWN_AGENT
    try:
        if goes:
            build_flow.write_handoff(state)
            (mark.parent / ".stop").unlink(missing_ok=True)
            state.update(state="waiting", stage="own_agent", wait={"since": time.time(), "until": None}, error=None, finished_at=None)
    finally:
        mark.unlink(missing_ok=True)
        if goes or asked:
            journal.save(state)


def _asked(requests: Any) -> list[str]:
    """The HS tools a designer's turn used, by name."""
    names: list[str] = []
    for calls in (requests or {}).values() if isinstance(requests, dict) else []:
        for c in (calls.get("calls") if isinstance(calls, dict) else calls) or []:
            if isinstance(c, dict):
                names.append(str(c.get("name") or c.get("tool") or ""))
            elif isinstance(c, str):
                names.append(c)
    return [n for n in dict.fromkeys(names) if n]


# --------------------------------------------------------------------------------------------------- what came out

def _json(path: Path) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def _text(path: Path) -> str | None:
    try:
        return path.read_text(encoding="utf-8", errors="replace")[:200_000] if path.is_file() and not path.is_symlink() else None
    except OSError:
        return None


def _kind(path: Path) -> str:
    return next((kind for ends, kind in KINDS if path.suffix.lower() in ends.split()), "data")


def drawn_by(model: Path, job: Path) -> str | None:
    """"sketch" for a model that HS's own model maker put together, "own" for one that a script of the design drew, "no_script" where that script is gone.
    None where the list of parts beside the model does not say. A sketch serves while parts still change; it is never shown as the finished model."""
    said = _json(model.with_suffix(".parts.json"))
    if not isinstance(said, dict) or not said.get("parts"):
        return None
    if not (script := said.get("made_by")):
        return "sketch"
    at = (job / str(script)).resolve()
    return "own" if at.is_file() and (job / "design").resolve() in at.parents else "no_script"


def files(job: Path) -> list[dict[str, Any]]:
    out = []
    for folder in ("design", "edits"):
        base = job / folder
        for p in sorted(base.rglob("*")) if base.is_dir() and not base.is_symlink() else []:
            if p.is_file() and not p.is_symlink() and base.resolve() in p.resolve().parents:
                out.append({"path": p.relative_to(job).as_posix(), "bytes": p.stat().st_size, "at": int(p.stat().st_mtime), "kind": _kind(p),
                            "shows": p.suffix.lower() in MODEL_SUFFIXES and p.name != design_papers.STAGE, "edits": p.suffix.lower() in CAD_SUFFIXES,
                            "edited": folder == "edits", **({"drawn": d} if p.suffix.lower() in (".step", ".stp", ".glb") and (d := drawn_by(p, job)) else {})})
    return out[:600]


# What the person reads beside a price. A price HS found is a real product at a real shop on the day given; the others are said for what they are.
PRICE_WORDS = {"found": "found at a shop", "estimate": "an estimate", "not_checked": "not checked", "wrong": "not to be trusted"}


def _parts(machine: dict[str, Any], owned: set[str], names: dict[str, str], job: Path | None = None, budget: float | None = None) -> dict[str, Any]:
    """The parts list. Each bought row has ``price``: {state: found, estimate, not_checked or wrong; says; why; shop, shop_name, seen}, and a ``link``
    only where it leads to a product or could not be checked: a link that was made up is not handed on. ``prices`` adds up the bill by state, ``bill`` by seller with
    the delivery (``whole_bill``). ``needed`` marks a bought part that nobody has found for sale and that the thing hangs on, as its list or a reader says."""
    from .junk_catalogue import catalogue

    donors = {d["id"]: str(d.get("name") or "").split(" (")[0] for d in catalogue().get("devices") or []}
    rows, bought = [], 0.0
    bills = {s: {"lines": 0, "ntd": 0.0} for s in PRICE_WORDS}
    answers, checks = price_evidence.recorded(job)
    told = second_reading.parts_told({"job_dir": str(job)}) if job else {}
    for line in machine.get("bom") or []:
        if not isinstance(line, dict):
            continue
        qty = line.get("qty") if isinstance(line.get("qty"), (int, float)) else 1
        price = line.get("unit_price_ntd")
        usd = line.get("unit_usd")
        if price is None and isinstance(usd, (int, float)) and not isinstance(usd, bool):
            price = round(usd * NTD_PER_USD, 1)  # as the job's own budget check converts it
        price = float(price) if isinstance(price, (int, float)) and not isinstance(price, bool) else None
        source = str(line.get("source") or "")
        reused = str(line.get("origin") or "new").lower() == "salvaged"
        if price is not None:
            bought += qty * price
        proof = price_evidence.judge(line, answers, checks) if price_evidence.bought(line) else None
        if proof is not None:
            bills[proof["state"]]["lines"] += 1
            bills[proof["state"]]["ntd"] += qty * (price or 0.0)
        rows.append({"name": str(line.get("item") or line.get("description") or line.get("part") or line.get("part_number") or "part"),
                     "maker": line.get("maker"), "part_number": line.get("part_number"), "qty": qty, "unit_ntd": price,
                     "reused": reused, "donor": line.get("donor"), "donor_name": donors.get(line.get("donor")),
                     "yours": reused and (owned_parts.is_owned(line) or line.get("donor") in owned),
                     "thing": names.get(str(line.get("owned"))),
                     "link": (source if source.startswith(("https://", "http://")) else None) if proof is None else
                     proof["link"] if proof["state"] in ("found", "not_checked") else None,
                     "price": None if proof is None else {"state": proof["state"], "says": PRICE_WORDS[proof["state"]],
                                                          **{k: proof.get(k) for k in ("why", "shop", "shop_name", "seen", "look")}},
                     "needed": proof is not None and proof["state"] in ("estimate", "wrong") and not_finished.surely_needed(line, told),
                     "why_new": None if reused else line.get("why_not_salvaged")})
    return {"rows": rows, "total_ntd": round(bought), "bill": whole_bill.bill(machine.get("bom"), answers, checks, budget), "prices": {s: {"lines": b["lines"], "ntd": round(b["ntd"])} for s, b in bills.items()}, "unpriced": sum(1 for r in rows if r["unit_ntd"] is None),
            "reused": sum(1 for r in rows if r["reused"]), "to_find": sum(1 for r in rows if r["reused"] and not r["yours"])}


def _scenarios(report: dict[str, Any]) -> list[dict[str, Any]]:
    fn = report.get("function") if isinstance(report.get("function"), dict) else {}
    out = []
    for name, cases in (fn.get("scenarios") or {}).items():
        cases = cases if isinstance(cases, dict) else {}
        rows = [c for c in cases.values() if isinstance(c, dict) and "pass" in c] or ([cases] if "pass" in cases else [])
        if rows:
            out.append({"name": name.replace("_", " "), "runs": len(rows), "passed": sum(1 for c in rows if c["pass"])})
    return out


def _rules(report: dict[str, Any]) -> list[dict[str, Any]]:
    """What the machine was asked to do, in words, and what came of each: the rules of ``behaviour_checks``."""
    fn = report.get("function") if isinstance(report.get("function"), dict) else {}
    return [{"says": str(r.get("says") or ""), "quote": str(r.get("quote") or ""), "result": r.get("result"), "runs": r.get("runs") or 0,
             "why": r.get("why") or "; ".join(map(str, (r.get("failed") or [])[:2]))} for r in fn.get("rules") or [] if isinstance(r, dict)]


def _beside(report: dict[str, Any]) -> dict[str, Any] | None:
    """How the design's shape and weight compare with real products, and the designer's reason wherever it stands out."""
    form = report.get("form") if isinstance(report.get("form"), dict) else {}
    if not form.get("ran"):
        return None
    mark = form.get("benchmark") if isinstance(form.get("benchmark"), dict) else {}
    rows = [x for x in [*(form.get("lines") or []), *(mark.get("lines") or [])] if isinstance(x, dict)]
    return {"follows": mark.get("name"), "why": mark.get("why"), "nearest": (form.get("nearest") or {}).get("name"),
            "lines": [{"says": str(x.get("says") or ""), "verdict": str(x.get("verdict") or "unknown"), "reason": x.get("reason")} for x in rows]}


def sentence_of(text: Any) -> str:
    said = " ".join(str(text or "").split()).rstrip(".")
    return f"{said[:1].upper()}{said[1:]}." if said else ""


def _untested(tests: dict[str, Any], report: dict[str, Any]) -> list[dict[str, Any]]:
    """Everything asked for that nothing was run on: what the reading left out, a rule that could not be tried on this design, and
    words HS only looked for a part for (``declared_only``) where no rule comes from the same words."""
    fn = report.get("function") if isinstance(report.get("function"), dict) else {}
    left = [n for n in fn.get("not_checked") or tests.get("not_checked") or [] if isinstance(n, dict)]
    rules = _rules(report)
    plain = lambda t: " ".join(re.findall(r"\w+", str(t).lower()))  # noqa: E731
    said = {plain(n.get("quote")) for n in left}
    left += [{"kind": "behaviour", "quote": r["quote"], "why": r["why"] or "It could not be tried on this design."}
             for r in rules if r["result"] == "not tested" and plain(r["quote"]) not in said]
    left += [{"kind": "owned_part", "quote": str(f.get("thing")), "why": f"The design counts on this: {f.get('what')}, {f.get('assumed'):g} {f.get('unit')}. Nothing HS knows of it and nothing you measured shows that."}
             for f in owned_parts.not_shown(report.get("measure_first"))]
    if (job := not_finished.main_job(report)) and not any(n.get("kind") == "main_job" for n in left):  # it was seen switching on, and the figures it is for were never tried
        same = [n for n in left if plain(n.get("quote")) in {plain(q) for q in not_finished.figures_untried(report)}]
        left = [{"kind": "main_job", "quote": job, "why": "This is what the machine is for, and no test has shown it doing it. " + " ".join(sentence_of(n.get("why")) for n in same)}, *(n for n in left if n not in same)]
    left += splice_lines.not_shown(report.get("splices"))
    left += [x for x in report.get("loads_open") or [] if isinstance(x, dict)]
    delivery, parts, most = (report.get("prices") or {}).get("delivery"), report.get("parts_ntd"), tests.get("budget_ntd")
    if delivery and parts and most and parts <= most < parts + delivery["ntd"]:
        left.append({"kind": "budget", "quote": f"NT${most:,.0f} in all", "why": f"The parts come to NT${parts:,.0f}. Delivery from {delivery['sellers']} sellers adds about NT${delivery['ntd']:,.0f}, "
                     "which takes it over. HS holds only the parts to your limit; buying from fewer sellers costs less."})
    tried = [plain(r["quote"]) for r in rules]
    if tried:  # the older kinds of test do not say which words they answer, so nothing can be concluded there
        left += [{"kind": d.get("kind"), "quote": str(d.get("quote")), "why": "HS checked that the design has a part for this, not that it does it."}
                 for d in fn.get("declared_only") or [] if isinstance(d, dict) and (q := plain(d.get("quote"))) and q not in said
                 and not any(t and (t in q or q in t) for t in tried)]
    return left


def _asked_for(state: dict[str, Any]) -> dict[str, Any]:
    """The tests' own record, with the budget the person gave."""
    return {**(state.get("tests") or {}), "budget_ntd": (state.get("request") or {}).get("budget_ntd")}


def coverage(state: dict[str, Any]) -> dict[str, Any]:
    """What a card says of a design: whether HS had a test for what it must do, how much of the request nothing was run on, whether a
    second model read it (``blocking`` is None when it did not), and which designs answer the same request. ``known_faults`` counts the serious ones known in it as it is
    now, and ``unfinished`` says whether something known keeps it from being finished though its tests pass."""
    tests, result, request = state.get("tests") or {}, state.get("result") or {}, state.get("request") or {}
    review = result.get("review")
    reading = second_reading.of(state)
    words = f"kept {state['slug']}" if state.get("kept") else " ".join(re.findall(r"\w+", str(request.get("goal") or "").lower()))
    points = not_finished.open_points(state, reading)
    return {"tested": bool(tests.get("class")), "untested": len(left := _untested(_asked_for(state), (result.get("result") or {}).get("report") or {})),
            "main_job_untested": any(n.get("kind") == "main_job" for n in left),
            "review": {"blocking": review.get("blocking")} if isinstance(review, dict) else None,
            "known_faults": reading["known"], "unfinished": any(p["blocks"] for p in points), "lost": any(p["kind"] == "papers" for p in points),
            "asks": hashlib.sha256(words.encode()).hexdigest()[:12], "after": state.get("after")}


def deliverables(state: dict[str, Any]) -> dict[str, Any]:
    job = Path(state["job_dir"])
    papers_ = design_papers.load(job)
    design, machine = papers_.folder, papers_.machine
    listed = {} if state.get("kept") and papers_.project.get("parts") else machine  # rows that an older version has on its page stand in the answer once
    last = (state.get("result") or {}).get("result") or {}
    tests = state.get("tests") or {}
    from .prompt_to_job import _named_donors

    request = state.get("request") or {}
    names = {f"own-{i}": n for i, n in enumerate(owned_parts.labels(things_of(request.get("have") or [], request.get("goal") or "")), 1)}
    owned = {m["id"] for h in request.get("have") or [] if (m := donor_of(h))} | set(_named_donors(request.get("goal") or ""))
    return {"id": state["id"], "files": files(job), "parts": _parts(listed, owned, names, job, request.get("budget_ntd")), "measure_first": measure_first(state, machine),
            "wiring": wiring(job, machine), "assembly": _text(design / "assembly.md"), "test_first": _text(design / "test_procedure.md"),
            "decisions": _text(design / "decisions.md"), "research": _json(job / "design_research.json"), "form": _text(design / "form.md"),
            "best_model": best_model(job), "buy_instead": buy_instead.look(machine, *price_evidence.recorded_for(state, job)) if machine and (machine.get("buy_instead") or not state.get("kept")) else None, "tested": _scenarios(last.get("report") or {}), "failures": last.get("failures") or [],
            "rules": _rules(last.get("report") or {}), "beside": _beside(last.get("report") or {}), "not_tested": _untested(_asked_for(state), last.get("report") or {}), "machine_class": tests.get("class"),
            "gate_problems": (state.get("buildability_gate") or {}).get("problems") or [], "claim_boundary": BOUNDARY}


_PIN = re.compile(r"^D?(\d{1,2}|A\d{1,2})(?![0-9A-Z])", re.I)
# What the older checks call their pins. Only these were driven or read in simulation, so only these are given a direction
# and a level; any other pin a design names is listed without either.
_SWITCHED = {"heater", "cutoff", "alarm", "fill", "fwd", "rev", "load_enable"}
_READ = {"low_switch", "high_switch", "dry_switch", "overflow_switch", "home_switch", "end_switch", "jam_switch", "start_button"}
_VOLTAGE = {"temp_probe", "vbus"}
_ROLES = {"fwd": "motor, one way", "rev": "motor, the other way", "fill": "fill pump or valve", "home_switch": "switch at the start of travel",
          "end_switch": "switch at the end of travel", "jam_switch": "jam sensor", "low_switch": "low level switch", "high_switch": "high level switch",
          "dry_switch": "supply empty switch", "overflow_switch": "overflow switch", "temp_probe": "temperature probe", "vbus": "supply voltage",
          "load_enable": "switch for the load", "cutoff": "safety cut-off"}
_ALSO = {"arduino:avr:leonardo": {"0": "RX", "1": "TX", "14": "MISO", "15": "SCK", "16": "MOSI"}, "arduino:avr:uno": {"0": "RX", "1": "TX"}}
_ALSO |= {"arduino:avr:micro": _ALSO["arduino:avr:leonardo"], "arduino:avr:nano": _ALSO["arduino:avr:uno"], "arduino:avr:mega": _ALSO["arduino:avr:uno"]}
_COLOURS = {"BK": "black", "BN": "brown", "RD": "red", "OG": "orange", "OR": "orange", "YE": "yellow", "GN": "green", "BU": "blue", "VT": "violet",
            "GY": "grey", "WH": "white", "WT": "white", "PK": "pink", "TQ": "turquoise"}


def _pin(value: Any) -> str | None:
    """A pin as a board prints it: ``D5``, ``5`` and ``"5"`` are all 5; ``A3`` stays A3."""
    found = _PIN.match(str(value).strip()) if isinstance(value, (int, str)) and not isinstance(value, bool) else None
    return (found[1].upper().lstrip("0") or "0") if found else None


def wiring(job: Path, machine: dict[str, Any]) -> dict[str, Any] | None:
    """Which part goes to which pin, from the design's own declaration (the one its firmware was simulated with), and its
    wire list where it has one. None where the design declares no pins."""
    from . import firmware_sim

    known = firmware_sim.controllers()
    several = machine.get("controllers") if isinstance(machine.get("controllers"), dict) else None
    boards = several or {"": machine.get("controller")}
    out = {key: {"name": key.replace("_", " "), "board": (known.get(str(c.get("catalog_id"))) or {}).get("name", "Controller").split(" (")[0], "pins": [], "tells": [],
                 "also": _ALSO.get(str(c.get("fqbn")), {})} for key, c in boards.items() if isinstance(c, dict)}
    function = machine.get("function") if isinstance(machine.get("function"), dict) else {}
    asked = (_json(job / "function_spec.json") or {}).get("signals") or {}
    bound = (function.get("behaviour") or {}).get("signals") if isinstance(function.get("behaviour"), dict) else None

    def add(key: Any, pin: Any, name: str, what: str, way: str | None, on: str | None) -> None:
        if key in out and _pin(pin) is not None:
            out[key]["pins"].append({"pin": _pin(pin), "also": out[key]["also"].get(_pin(pin)), "signal": name, "what": what, "way": way, "on": on, "to": None})

    for name, row in bound.items() if isinstance(bound, dict) else []:
        if not isinstance(row, dict):
            continue
        said = asked.get(name) if isinstance(asked.get(name), dict) else {}
        what, kind = str(said.get("what") or name.replace("_", " ")), said.get("kind")
        on = row.get("controller", next(iter(out), None))
        for key in on if isinstance(on, list) else [on]:
            pin = row["pin"].get(key) if isinstance(row.get("pin"), dict) else row.get("pin")
            level = "low" if row.get("active_low") is True else "high"
            add(key, pin, name, what, {"output": "out", "event": "in"}.get(kind), level if kind in ("output", "event") else None)
            for s in row.get("sensors") or []:
                if isinstance(s, dict):
                    add(key, s.get("pin"), name, what, "in", "voltage" if s.get("points") is not None else "low" if s.get("active_low") is True else "high")
            if key in out and any(str(k).startswith(("hid", "serial")) for k in row):
                out[key]["tells"].append(what)
    for key, c in boards.items():
        low = next((f["active_low"] for f in function.values() if isinstance(f, dict) and isinstance(f.get("active_low"), list)), [])
        pins = c.get("pins") if isinstance(c, dict) and not isinstance(bound, dict) else None
        for name, pin in pins.items() if isinstance(pins, dict) else []:
            way = "out" if name in _SWITCHED else "in" if name in _READ | _VOLTAGE else None
            what = _ROLES.get(name) or re.sub(r"\bbtn\b", "button", re.sub(r"\bled\b", "LED", name.replace("_", " ")))
            add(key, pin, name, what, way,
                "voltage" if name in _VOLTAGE else ("low" if name in low else "high") if way == "in" else "high" if way else None)
    wires = _wires(design_papers.harness(job)[0], list(out.values()))
    rows = [{k: v for k, v in c.items() if k != "also"} for c in out.values() if c["pins"]]
    return {"controllers": rows, "wires": wires} if rows else None


def glance(state: dict[str, Any]) -> list[dict[str, Any]]:
    """A few pins of the first controller: what a card shows of a finished design that has no picture."""
    job = Path(state["job_dir"])
    found = wiring(job, design_papers.machine(job)) if state.get("stage") == "finished" else None
    return [{k: p[k] for k in ("pin", "what", "way")} for p in found["controllers"][0]["pins"][:6]] if found else []


def _wires(harness: dict[str, Any], controllers: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """The design's wire list in words, and the part at the other end of each controller pin it names."""
    ends = {e.get("endpoint_id"): e for e in harness.get("endpoints") or [] if isinstance(e, dict)}
    out = []
    for w in (harness.get("wires") if ends else None) or []:
        a, b = (w.get(k) if isinstance(w, dict) and isinstance(w.get(k), dict) else {} for k in ("start", "end"))
        if a.get("endpoint_id") not in ends or b.get("endpoint_id") not in ends:
            continue
        said = [{"id": str(e["endpoint_id"]), "part": str((ends[e["endpoint_id"]].get("contract") or {}).get("specification") or e["endpoint_id"]),
                 "terminal": str(e.get("pin_id") or "")} for e in (a, b)]
        out.append({"from": said[0], "to": said[1], "colour": _COLOURS.get(str(w.get("color") or "").upper())})
    if len(controllers) != 1:
        return out  # nothing in a wire list says which of several controllers an endpoint is
    pins = {p["pin"]: p for p in controllers[0]["pins"]}
    at = {i: {_pin(p.get("pin_id")) for p in (e.get("contract") or {}).get("pins") or [] if isinstance(p, dict)} & set(pins) for i, e in ends.items()}
    board = max(at, key=lambda i: len(at[i]), default=None)
    if board is None or len(at[board]) * 2 <= len(pins):
        return out
    for w in out:
        for here, there in ((w["from"], w["to"]), (w["to"], w["from"])):
            pin = pins.get(_pin(here["terminal"]) or "") if here["id"] == board else None
            if pin is not None and pin["to"] is None:
                pin["to"] = {"part": there["part"], "terminal": there["terminal"], "colour": w["colour"]}
    return out


def measure_first(state: dict[str, Any], machine: dict[str, Any] | None = None) -> list[dict[str, Any]]:
    """Every figure the design relies on and only the person can settle, with theirs beside it once given."""
    from .junk_catalogue import catalogue

    job = Path(state["job_dir"])
    owned = _json(job / owned_parts.FILE)
    machine = machine if machine is not None else design_papers.machine(job)
    if not isinstance(owned, dict):
        return []
    bom = machine.get("bom") or machine.get("bom_lines")
    return owned_parts.check(bom if isinstance(bom, list) else [], owned, catalogue())[1]


def record_measurements(state: dict[str, Any], values: Any) -> list[dict[str, Any]]:
    """Keep what the person measured. The design is not touched: a figure outside its range means it does not hold."""
    if state.get("kept"):
        raise BuildError("A kept version is never changed. Say what you measured to whoever works on it.")
    job = Path(state["job_dir"])
    owned = _json(job / owned_parts.FILE)
    if not isinstance(owned, dict) or not isinstance(values, list) or not values:
        raise BuildError("Give at least one measurement.")
    asked = {(r["owned"], r["what"]) for r in measure_first(state)}
    things = {t["id"]: t for t in owned["things"]}
    for row in values:
        row = row if isinstance(row, dict) else {}
        value = row.get("value")
        if (row.get("owned"), row.get("what")) not in asked:
            raise BuildError(f"This design does not ask for {row.get('what')!r}.")
        if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
            raise BuildError(f"{row['what']}: give a number.")
        things[row["owned"]]["measured"][row["what"]] = float(value)
    tmp = job / (owned_parts.FILE + ".tmp")
    tmp.write_text(json.dumps(owned, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    tmp.replace(job / owned_parts.FILE)
    return measure_first(state)


def file_path(job: Path, rel: str) -> Path:
    """A file of the build by the path ``files`` gives it; anything else is unknown."""
    for row in files(job):
        if row["path"] == rel:
            return job / rel
    raise FileNotFoundError(rel)


def bundle(state: dict[str, Any]) -> Path:
    """Everything the build made, with a manifest that says what it is and is not."""
    import zipfile

    job = Path(state["job_dir"])
    rows = files(job)
    if sum(r["bytes"] for r in rows) > 256 * 1024 * 1024:
        raise BuildError("This build is too large to pack; take its files from the folder.")
    out = job / ".view" / "bundle.zip"
    out.parent.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(dir=out.parent) as tmp:
        part = Path(tmp) / "bundle.zip"
        listed = []
        with zipfile.ZipFile(part, "w", zipfile.ZIP_DEFLATED) as zf:
            for rel in [r["path"] for r in rows] + ["request.txt", "brief.md"]:
                p = job / rel
                if p.is_file() and not p.is_symlink():
                    data = p.read_bytes()
                    zf.writestr(rel, data)
                    listed.append({"path": rel, "bytes": len(data), "sha256": hashlib.sha256(data).hexdigest()})
            zf.writestr("BUILD.json", json.dumps({"title": state["title"], "id": state["id"], "tests_passed": (state.get("result") or {}).get("ok"),
                                                  "what_it_must_do_was_tested": bool((state.get("tests") or {}).get("class")),
                                                  **({"standing": state.get("standing")} if state.get("kept") else {}),
                                                  "not_tested": _untested(state.get("tests") or {}, ((state.get("result") or {}).get("result") or {}).get("report") or {}),
                                                  "claim_boundary": BOUNDARY, "files": listed}, indent=2, ensure_ascii=False))
        part.replace(out)
    return out


# ------------------------------------------------------------------------------------------- showing and editing it

_CONVERT = threading.Lock()  # one conversion at a time: they are short and each takes a whole core


def _cached(job: Path, source: Path, suffix: str, make: Callable[[Path], None], lock: threading.Lock = _CONVERT) -> Path:
    if source.stat().st_size > MAX_MODEL_BYTES:
        raise BuildError("The model is too large to show; take it from Files.")
    key = hashlib.sha256(source.read_bytes()).hexdigest()[:24]
    out = job / ".view" / f"{key}{suffix}"
    if out.is_file():  # what is there already does not wait for another build's
        return out
    with lock:
        if not out.is_file():
            for at in (job, out.parent):  # never the folder above: where that is gone somebody took it away, and it does not come back by this
                at.mkdir(exist_ok=True)
            with tempfile.TemporaryDirectory(dir=out.parent) as tmp:
                part = Path(tmp) / f"out{suffix}"
                make(part)
                if not part.is_file() or part.stat().st_size > MAX_MODEL_BYTES:
                    raise BuildError("The model could not be converted, or is too large to show.")
                part.replace(out)
    return out


def board_glb(source: Path, keep: Path) -> Path:
    """A circuit board with the published shapes of its parts, kept under ``keep``."""
    from . import model3d, part_shapes

    if keep.parent == state_dir():  # HS's own folder may be new; the folder of a thing that somebody deleted is not made again
        keep.parent.mkdir(parents=True, exist_ok=True)
    text = source.read_text(encoding="utf-8")
    shapes = part_shapes.for_board(text)
    # of a board with very much copper only the plate, its pads and the parts are drawn: with every track in it the model would be too large to show
    flags = tuple(f for f in model3d.DEFAULT_GLB_FLAGS if not re.search("tracks|zones|silkscreen", f)) if len(text) > MUCH_COPPER else None
    # the count is in the name, so a board drawn while some shapes could not be had is drawn again once they can
    return _cached(keep, source, f".{shapes['have']}of{shapes['wanted']}.shaped{'.plain' if flags else ''}.glb", lambda out: out.write_bytes(model3d.generate_glb(
        shapes["text"], timeout_s=180, max_bytes=MAX_MODEL_BYTES, flags=flags, variables={v: shapes["dir"] for v in shapes["variables"]})) and None)


def model_glb(job: Path, rel: str) -> Path:
    source = file_path(job, rel)
    if source.suffix.lower() not in MODEL_SUFFIXES:
        raise BuildError("That file is not a 3D model.")
    if source.suffix.lower() == ".kicad_pcb":
        return board_glb(source, job)

    if source.suffix.lower() == ".glb":
        return _cached(job, source, ".own.glb", lambda out: _stand_up(source, out))

    def convert(out: Path) -> None:
        from .engineering_toolbelt import _native_function

        _native_function("step_fit", "write_glb", {"source": str(source), "out": str(out)}, timeout=300)
    return _cached(job, source, ".colour.glb", convert)


def _stand_up(source: Path, out: Path) -> None:
    """A GLB as published stands on its Y axis; HS's own, made from STEP, on Z. Turn it, and mark its colours as the
    parts' own as ``step_fit`` does, so that one view shows both."""
    raw = source.read_bytes()
    size = int.from_bytes(raw[12:16], "little")
    try:
        if raw[:4] != b"glTF" or raw[16:20] != b"JSON":
            raise ValueError
        doc = json.loads(raw[20:20 + size])
        nodes = doc.setdefault("nodes", [])
        for scene in doc["scenes"]:
            nodes.append({"name": "world", "rotation": [math.sqrt(0.5), 0, 0, math.sqrt(0.5)], "children": scene["nodes"]})
            scene["nodes"] = [len(nodes) - 1]
        for material in doc.get("materials") or []:
            if {"baseColorFactor", "baseColorTexture"} & set(material.get("pbrMetallicRoughness") or {}):
                material["name"] = f"hs-part-{material.get('name') or 'colour'}"
    except (ValueError, KeyError, TypeError, AttributeError):
        raise BuildError("That file is not a GLB model.") from None
    text = json.dumps(doc, separators=(",", ":"), ensure_ascii=False).encode()
    text += b" " * (-len(text) % 4)
    body = len(text).to_bytes(4, "little") + b"JSON" + text + raw[20 + size:]
    out.write_bytes(raw[:8] + (12 + len(body)).to_bytes(4, "little") + body)


def circuits(job: Path) -> dict[str, Any]:
    """What each component of the design's circuits does, and where every pin goes (``circuit_explain``). Kept until a file it rests on changes."""
    from . import circuit_explain, design_papers

    folder = job / "design"
    if not folder.is_dir():
        return {"circuits": []}
    rests = [p for p in design_papers.files(folder) if p.suffix.lower() in (".kicad_pcb", ".kicad_sch", ".json", ".csv", ".md") and p.stat().st_size < 20_000_000]
    key = hashlib.sha256(b"".join(f"{p.relative_to(folder)} {p.stat().st_size} {p.stat().st_mtime_ns}\n".encode() for p in rests) + Path(circuit_explain.__file__).read_bytes()).hexdigest()[:24]
    kept = job / ".view" / f"{key}.circuits.json"
    if not kept.is_file():
        found = circuit_explain.of_design(folder)
        for c in found:  # as the other files of the build are named
            c["board"] = c["board"] and f"design/{c['board']}"
        got = json.dumps({"circuits": found}, ensure_ascii=False)
        kept.parent.mkdir(exist_ok=True)
        part = kept.with_suffix(f".{os.getpid()}.part")
        part.write_text(got, encoding="utf-8")
        part.replace(kept)
    return json.loads(kept.read_text(encoding="utf-8"))


def board_geometry(job: Path, rel: str) -> dict[str, Any]:
    from .board_geometry import read_board

    source = file_path(job, rel)
    if source.suffix.lower() != ".kicad_pcb":
        raise BuildError("That file is not a circuit board.")
    return {**read_board(source), "source": rel}


_PICTURE = threading.Lock()  # a picture takes about a minute, and must not hold up opening a model


def picture_png(job: Path, rel: str) -> Path:
    """A studio picture of a model's or a circuit board's real parts, or a picture that is in the folder; FileNotFoundError where Blender is not installed."""
    from . import product_render

    source = file_path(job, rel)
    if source.suffix.lower() in PICTURE_TYPES:
        return source
    board = source.suffix.lower() == ".kicad_pcb"
    if not board and source.suffix.lower() not in (*CAD_SUFFIXES, ".glb"):
        raise BuildError("Only STEP and GLB models and circuit boards can be pictured.")

    def take(out: Path) -> None:  # a picture already taken needs no Blender
        if product_render.blender() is None:
            raise FileNotFoundError("Blender")
        product_render.render(model_glb(job, rel), out, y_up=board)
    out = _cached(job, source, ".picture.png", take, _PICTURE)
    if rel == best_model(job):
        (job / ".view" / "pictured").write_text(rel, encoding="utf-8")
    return out


def card_picture(job: Path, rel: str) -> Path:
    """The same picture, small enough for a page of them."""
    from PIL import Image

    full = picture_png(job, rel)

    def shrink(out: Path) -> None:
        with Image.open(full) as image:
            small = image.convert("RGB")
            small.thumbnail((720, 720))
            small.save(out, "JPEG", quality=86)
    return _cached(job, full, ".card.jpg", shrink)


OUTLINED = ".outlined-2.png"  # the number goes up when the drawing's rules change, so that the old ones are not shown


def outlined(job: Path, rel: str) -> Path:
    """The model as an outlined drawing for a card, by the rules of the 3D view (``line_drawing``). Seconds, once for each model; no other program is needed."""
    try:
        from . import line_drawing, photo_match
    except ImportError as exc:
        raise BuildError("HS cannot draw this model: numpy is not installed.") from exc

    source = file_path(job, rel)

    def take(out: Path) -> None:
        from PIL import Image

        prints: dict[Any, Any] = {}
        try:
            bodies = photo_match.bodies(model_glb(job, rel), prints)
        except (photo_match.NoMatch, KeyError, ValueError, IndexError) as exc:  # packed in a way HS does not read
            raise BuildError("HS cannot draw this model.") from exc
        if source.suffix.lower() == ".kicad_pcb":  # a board stands on its Y axis
            bodies = {n: [(t[..., [0, 2, 1]] * (1, -1, 1), c) for t, c in rows] for n, rows in bodies.items()}
        if not bodies or sum(len(t) for rows in bodies.values() for t, _ in rows) > 2_000_000:
            raise BuildError("HS cannot draw this model.")
        Image.fromarray(line_drawing.draw(bodies, (760, 470), prints=prints)).save(out)
    return _cached(job, source, OUTLINED, take, _PICTURE)


def outlines(state: dict[str, Any]) -> str | None:
    """The model a card is drawn from: the first one a kept project names, else the one the build's picture shows."""
    if state.get("kept"):
        from . import kept_projects

        try:
            models = kept_projects.view(state)["models"]
        except BuildError:
            return None
        rel = models[0]["path"] if models else None
    else:
        rel = pictured(state)
    return rel if rel and Path(rel).suffix.lower() in MODEL_SUFFIXES else None


def pictured(state: dict[str, Any]) -> str | None:
    """The model a build's picture shows, if it has been taken: at the end of the build, or when somebody first looked."""
    job = Path(state["job_dir"])
    rel = state.get("picture") or _text(job / ".view" / "pictured")
    return rel if rel and (job / rel).is_file() else None


def picture_state(state: dict[str, Any]) -> dict[str, Any]:
    """{state: ready, being_taken or none, why}. A build is finished before its picture is: that takes one to three minutes more, so a page
    that looks once at the end sees none and should look again while this says ``being_taken``."""
    if pictured(state):
        return {"state": "ready", "why": None}
    if state.get("picture_failed"):
        return {"state": "none", "why": state["picture_failed"]}
    if state.get("state") == "done" and time.time() - float(state.get("picture_started") or 0) < 1200:
        return {"state": "being_taken", "why": None}
    return {"state": "none", "why": None if state.get("state") == "running" else "no picture was taken when this build ended; opening its model's picture takes one"}


def best_model(job: Path) -> str | None:
    """The model that shows a design best: opened up or assembled, if its parts have colours of their own; else its
    circuit board; else the plain assembly, which is often no more than blocks."""
    rows = [f["path"] for f in sorted(files(job), key=lambda f: f.get("drawn") != "own") if f["shows"] and not f["edited"]]  # the finished model before a sketch
    whole = [p for pattern in (r"_open\.(step|stp)$", r"assembl[^/]*\.(step|stp)$") for p in rows if re.search(pattern, p, re.I)]
    boards = [p for p in rows if p.endswith(".kicad_pcb")]
    return next((p for p in whole if b"COLOUR_RGB" in (job / p).read_bytes()), (boards or whole or [None])[0])


def _take_picture(state: dict[str, Any], journal: AgentRunReceipts) -> None:
    """The build is over whether or not there is a picture of it."""
    try:
        rel = best_model(Path(state["job_dir"]))
        if rel:
            picture_png(Path(state["job_dir"]), rel)
            state["picture"] = rel
        else:
            state["picture_failed"] = "the design has no model to picture"
    except FileNotFoundError:
        state["picture_failed"] = "Blender is not installed for Hardware Splicer"
    except Exception as exc:  # noqa: BLE001
        state["picture_failed"] = f"the picture could not be made: {str(exc)[:200]}"
    try:
        journal.save(state)
    except Exception:  # noqa: BLE001
        pass


def _solidcraft() -> str:
    cli = os.environ.get("HARDWARE_SPLICER_SOLIDCRAFT_CLI", "").strip()
    if not cli or not Path(cli).is_file():
        raise BuildError("The CAD editor is not installed: run hs-tools install SolidCraft, then restart hs-serve.")
    return cli


def _run_cad(argv: list[str]) -> None:
    done = subprocess.run([_solidcraft(), "run", *argv, "--quiet"], capture_output=True, text=True, timeout=180,
                          stdin=subprocess.DEVNULL)
    if done.returncode != 0:
        said = [line for line in (done.stderr or done.stdout).splitlines() if line.strip()]
        raise BuildError("The CAD editor could not use this model: " + (said[-1][:300] if said else "no reason given"))


def cad_document(job: Path, rel: str) -> str:
    source = file_path(job, rel)
    if source.suffix.lower() not in CAD_SUFFIXES:
        raise BuildError("Only STEP models open in the CAD editor.")

    def make(out: Path) -> None:  # the editor in the page takes 16 MiB at once, and the document holds the whole STEP text
        from .step_slim import slim

        with tempfile.TemporaryDirectory(dir=job) as tmp:
            less = Path(tmp) / source.name
            less.write_text(slim(source.read_text(encoding="utf-8", errors="replace")), encoding="utf-8")
            _run_cad(["--in", str(less), "--save", str(out)])
    return _cached(job, source, ".slim.json", make).read_text(encoding="utf-8")


def save_edit(job: Path, rel: str, document: str) -> dict[str, Any]:
    """Keep an edited model as a new STEP file beside the design. The design HS tested is never changed."""
    source = file_path(job, rel)
    if source.suffix.lower() not in CAD_SUFFIXES:
        raise BuildError("Only STEP models can be edited.")
    if len(document.encode("utf-8")) > MAX_MODEL_BYTES:
        raise BuildError("The edited model is too large to save.")
    try:
        if not isinstance(json.loads(document), dict):
            raise ValueError
    except ValueError:
        raise BuildError("The CAD editor sent something that is not a model.") from None
    edits = job / "edits"
    edits.mkdir(exist_ok=True)
    stem = re.sub(r"-edit\d+$", "", source.stem)
    with _CONVERT, tempfile.TemporaryDirectory(dir=job) as tmp:
        doc, step = Path(tmp) / "edited.json", Path(tmp) / "edited.step"
        doc.write_text(document, encoding="utf-8")
        _run_cad(["--in", str(doc), "--out", str(step)])
        n = 1
        while (edits / f"{stem}-edit{n}.step").exists():
            n += 1
        target = edits / f"{stem}-edit{n}.step"
        shutil.move(str(step), target)
    return {"path": target.relative_to(job).as_posix(), "fit": check_fit(target),
            "note": "Saved beside the design. HS's tests ran on the original, not on this edit."}


def check_fit(step: Path) -> dict[str, Any]:
    from .engineering_toolbelt import _native_tool

    try:
        res = _native_tool("step_fit", [str(step)], timeout=300)
    except (RuntimeError, ValueError, OSError, subprocess.TimeoutExpired) as exc:
        return {"ran": False, "why": str(exc)[:300]}
    return {"ran": True, **(res.get("summary") or {})}
