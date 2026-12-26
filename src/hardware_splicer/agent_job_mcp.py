"""The workshop (``hs-job``) as MCP tools: few, with short descriptions, everything else looked up when it is needed.

``hs-mcp --workshop`` lists only these. The full server lists 119 tools, whose descriptions and inputs alone cost a client some
25,000 tokens before it has done anything; here ``hs_job_tools`` finds them and ``hs_job_use`` runs them.
They take a folder on this machine, so they are on MCP only (a local, trusted agent) and not on the web API.
"""
from __future__ import annotations

from pathlib import Path
from typing import Any, Callable

from . import agent_job as aj

JOB = {"type": "string", "description": "the job folder"}


def _obj(props: dict[str, Any], *needed: str) -> dict[str, Any]:
    return {"type": "object", "properties": props, "required": list(needed)}


def _new(a: dict[str, Any]) -> Any:
    from . import agent_job_checks as checks

    checks.use_cache()
    have = [h if isinstance(h, dict) else {"name": str(h)} for h in a.get("have") or []]
    got = aj.new(a["job"], a["goal"], have=have, budget_ntd=a.get("budget_ntd"), title=a.get("title") or "", rules=a.get("rules"), rules_by=a.get("rules_by") or ("the designing agent" if a.get("rules") else ""), self_check=a.get("self_check", True))
    return {**got, "brief": (Path(got["job"]) / aj.BRIEF).read_text(encoding="utf-8")}


def _tools(a: dict[str, Any]) -> Any:
    from . import agent_job_help as hlp

    if a.get("show"):
        return hlp.show(a["show"])
    if a.get("help"):
        return hlp.topic(a["help"], aj.folder(a["job"]) if a.get("job") else None)
    return hlp.find(a.get("find") or "") or {"help_pages": {n: says for n, (says, _) in hlp.TOPICS.items()}}


def _use(a: dict[str, Any]) -> Any:
    from . import agent_job_help as hlp

    return hlp.use(a["job"], a["tool"], a.get("args") or {})


def _check(a: dict[str, Any]) -> Any:
    from . import agent_job_checks as checks

    return checks.check(a["job"], a.get("what"))


def _run(a: dict[str, Any]) -> Any:
    from . import agent_job_checks as checks

    return checks.start(a["job"], wait_s=min(float(a.get("wait_s", 45)), 300.0))


def _dispute(a: dict[str, Any]) -> Any:
    from . import agent_job_rulings as rl

    if a.get("case"):
        return rl.ruling(a["job"], a["case"], a.get("answer") or "", a.get("by") or "")
    out = rl.dispute(a["job"], a.get("what") or "", a.get("why") or "")
    return {**out, "case_text": Path(out["read_this"]).read_text(encoding="utf-8")}


def _change(a: dict[str, Any]) -> Any:
    pair = (a["old"], a.get("new") or "") if a.get("old") else None
    return aj.change(a["job"], add=a.get("add") or "", replace=pair, budget_ntd=a.get("budget_ntd"), have=a.get("have"), rules=a.get("rules"), rules_by=a.get("rules_by") or "")


def _review(a: dict[str, Any]) -> Any:
    from . import agent_job_rulings as rl

    if a.get("reading"):
        return rl.reading(a["job"], a["reading"], a.get("by") or "")
    if a.get("answers"):
        done = [rl.answer(a["job"], str(x.get("finding")), str(x.get("is")), str(x.get("why") or "")) for x in a["answers"]]
        return done[-1]
    return rl.review(a["job"], bool(a.get("anyway")))


def _before_buying(a: dict[str, Any]) -> Any:
    from . import agent_job_checks as checks, before_buying, buy_check

    folder = Path(a["folder"]).expanduser()
    if not folder.is_dir():
        return {"error": f"there is no folder {folder}"}
    checks.use_cache()
    if not a.get("read"):
        return before_buying.write(folder)
    home = buy_check.beside(folder)
    seen = buy_check.look(home, [folder])
    if seen["check"] and not seen["changed"] and not seen["going"] and not a.get("again"):
        return seen
    return buy_check.start(folder, home, wait_s=min(float(a.get("wait_s", 45)), 300.0))


def _beside_photo(a: dict[str, Any]) -> Any:
    from . import photo_match

    return photo_match.of_file(a["model"], a["bodies"], a["picture"], a.get("box"), a.get("out"))


def _worth(a: dict[str, Any]) -> Any:
    from . import worth_case as wc

    try:
        if a.get("fields") and not a.get("folder"):
            return wc.of_fields(a["fields"], None, a.get("open") is not False)
        if a.get("fields"):
            wc.hand_in(a["folder"], a["fields"])
        return wc.of_folder(a.get("folder") or ".") if a.get("open") is False else wc.look_up_folder(a.get("folder") or ".")
    except wc.BadWorth as exc:
        return {"error": str(exc)}


def _status(a: dict[str, Any]) -> Any:
    from . import agent_job_checks as checks

    job = aj.folder(a["job"])
    return {**aj.standing(job), "running": checks.running(job)}


def _map_device(a: dict[str, Any]) -> Any:
    from . import map_maker

    if a.get("look"):
        return map_maker.look(a["name"])
    return map_maker.start(a["name"], a.get("kind") or None, wait_s=min(float(a.get("wait_s", 20)), 300.0))


def _keep(a: dict[str, Any]) -> Any:
    from . import agent_job_keep as kp

    if a.get("picture"):
        return kp.picture(a["job"])
    return kp.keep(a["job"], a.get("summary") or "", a.get("title") or "", bring_in=not a.get("only_write"))


def _set(a: dict[str, Any]) -> Any:
    from . import design_sizes as ds

    try:
        return ds.change(a["job"], a["set"]) if a.get("set") or a.get("make") else ds.look(a["job"])
    except (ds.SizesError, RuntimeError, TimeoutError) as exc:
        return {"error": str(exc)}


def _work(a: dict[str, Any]) -> Any:
    from . import work_outside

    about = {"kind": "part", "name": a["part"]} if a.get("part") else None
    return work_outside.tell(str(a["project"]), str(a["kind"]), str(a.get("says") or ""), str(a.get("who") or ""), about, str(a.get("id") or ""), a.get("ok") is not False, int(a.get("after") or 0))


RULES = {"type": "object", "description": "{signals, rules, main_job, not_testable}; the form: hs_job_tools {help: 'rules'}"}
TOOLS: dict[str, tuple[str, dict[str, Any], Callable[[dict[str, Any]], Any]]] = {
    "hs_job_new": ("Start a hardware job: from a sentence (and what the person owns) to a folder with a two-page brief, HS's tests of it and a machine.json to fill in. Give rules too, or nothing the machine does is tested.",
                   _obj({"job": {"type": "string", "description": "a new folder"}, "goal": {"type": "string"}, "have": {"type": "array", "items": {"type": ["string", "object"]}, "description": "names as they stand on the things, or {name, condition, kind}; the answer says what HS took each for, and asks where it is not sure"},
                         "budget_ntd": {"type": "number"}, "title": {"type": "string"}, "rules": RULES, "rules_by": {"type": "string"}, "self_check": {"type": "boolean", "description": "prove first that the tests catch planted faults (about 10 s to a minute; on)"}}, "job", "goal"), _new),
    "hs_job_tools": ("Look something up: find tools by words, show one tool's inputs, or read a how-to page (rules, world, parts, power, model, review...).",
                     _obj({"find": {"type": "string"}, "show": {"type": "string"}, "help": {"type": "string"}, "job": JOB}), _tools),
    "hs_job_use": ("Run one of HS's tools on a job (prices, part models, assembly, circuits, strength). What it makes goes under design/.", _obj({"job": JOB, "tool": {"type": "string"}, "args": {"type": "object"}}, "job", "tool"), _use),
    "hs_job_check": ("Quick answers about the design, in seconds: where something is wrong, how far off, what would pass. what: files, parts, power, wiring, firmware, fit, model, guide, form, board, rules, or r1. Not a verdict.",
                     _obj({"job": JOB, "what": {"type": "array", "items": {"type": "string"}}}, "job"), _check),
    "hs_job_run": ("The whole suite; only this counts. Repeats only what changed files touch. Waits up to wait_s, then goes on in the background: call again.", _obj({"job": JOB, "wait_s": {"type": "number"}}, "job"), _run),
    "hs_job_before_buying": ("The last look before money is spent, any folder: each bought part beside its shop page, screws, glue, steps. read: true has a fresh Claude read it all (owner's plan, minutes; call again for the answer).",
                             _obj({"folder": {"type": "string", "description": "the folder with the parts list and the steps"}, "read": {"type": "boolean"}, "again": {"type": "boolean", "description": "read anew although nothing changed"}, "wait_s": {"type": "number"}}, "folder"), _before_buying),
    "hs_job_beside_photo": ("Your model of a part beside its photograph, same angle; open the sheet.",
                            _obj({"model": {"type": "string", "description": "STEP or GLB file"}, "bodies": {"type": "array", "items": {"type": "string"}, "description": "names of the bodies that are this part"}, "picture": {"type": "string", "description": "a picture file; the part stands whole on a plain ground"},
                                  "box": {"type": "array", "items": {"type": "number"}, "description": "where in the picture: left, top, right, bottom, each 0 to 1"}, "out": {"type": "string", "description": "where the sheet goes; else beside the picture"}}, "model", "bodies", "picture"), _beside_photo),
    "hs_job_map_device": ("A device HS has no splice map of, looked up by a fresh reader on the owner's plan (ten to forty minutes): maker's papers, teardowns, forums; every page opened again, not checked by a person. Call again to see how far it is.",
                          _obj({"name": {"type": "string", "description": "the name and number on the device"}, "kind": {"type": "string", "description": "what it is, where the name does not say"}, "look": {"type": "boolean", "description": "only say how far it is"}, "wait_s": {"type": "number"}}, "name"), _map_device),
    "hs_job_worth": ("What it costs, fetches and who wants it, with a verdict by rule. fields: your finds (hs_job_tools {help: 'worth'}). No folder: a wish.",
                     _obj({"folder": {"type": "string", "description": "a design's folder; no job needed"}, "fields": {"type": "object"}, "open": {"type": "boolean", "description": "false: open no page"}}), _worth),
    "hs_job_status": ("Where the design stands now: reviewed, passes, or unfinished, and why.", _obj({"job": JOB}, "job"), _status),
    "hs_job_dispute": ("Say that a test of HS is wrong (what, why): returns a case for a reader who did not design this. Hand in the reader's JSON with case, answer, by. The failure stands until then; a test set aside is 'not tested', never passed.",
                       _obj({"job": JOB, "what": {"type": "string"}, "why": {"type": "string"}, "case": {"type": "string"}, "answer": {"type": ["string", "object"]}, "by": {"type": "string"}}, "job"), _dispute),
    "hs_job_change": ("The request changes midway (add words, or old and new). Shows which rules, limits and files that touches.",
                      _obj({"job": JOB, "add": {"type": "string"}, "old": {"type": "string"}, "new": {"type": "string"}, "budget_ntd": {"type": "number"}, "have": {"type": "array", "items": {"type": ["string", "object"]}}, "rules": RULES, "rules_by": {"type": "string"}}, "job"), _change),
    "hs_job_set": ("Change a figure of a design with a sizes.json: model, drawings, cutting files, parts, guide and checks are made again, with what changed and what no longer fits. Without set: the sizes, to look at. Form: hs_job_tools {help: 'sizes'}.",
                   _obj({"job": {"type": "string", "description": "the design's folder"}, "set": {"type": "object", "description": "{\"ring.bore\": 155}"}, "make": {"type": "boolean"}}, "job"), _set),
    "hs_job_review": ("An independent reading. Alone: writes the pack and the prompt for a fresh sub-agent. With reading and by: takes its answer. With answers [{finding, is: mended|no-fault|left-open, why}]: yours to each finding. Then call it again for the second reading.",
                      _obj({"job": JOB, "reading": {"type": "string"}, "by": {"type": "string"}, "answers": {"type": "array", "items": {"type": "object"}}, "anyway": {"type": "boolean"}}, "job"), _review),
    "hs_job_keep": ("Turn the folder into a project in the app, with its true standing. picture: true makes a picture of the model first.", _obj({"job": JOB, "summary": {"type": "string"}, "title": {"type": "string"}, "picture": {"type": "boolean"}, "only_write": {"type": "boolean"}}, "job"), _keep),
    "hs_work": ("Work in a project open in the app, the person watching and writing. come: gives the folder; say; do, did (a step, same id); go: done. heard: what came since `after`.",
                _obj({"project": {"type": "string"}, "kind": {"enum": ["come", "say", "do", "did", "go"]}, "says": {"type": "string"}, "who": {"type": "string"}, "part": {"type": "string"}, "id": {"type": "string"}, "ok": {"type": "boolean"}, "after": {"type": "integer"}}, "project", "kind"), _work)}


def specs() -> list[dict[str, Any]]:
    from .design_researcher import in_room  # an agent HS let in is in its project already

    return [{"name": n, "description": says, "inputSchema": schema} for n, (says, schema, _) in TOOLS.items() if n != "hs_work" or not in_room()]


def call(name: str, args: dict[str, Any] | None) -> Any:
    _, schema, handler = TOOLS[name]
    args = dict(args or {})
    if missing := [k for k in schema["required"] if not args.get(k)]:
        return {"error": f"missing {', '.join(missing)}"}
    try:
        return handler(args)
    except aj.JobError as exc:
        return {"error": str(exc)}
