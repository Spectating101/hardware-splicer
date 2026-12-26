"""HS's own look at what an agent left on the desk. It runs outside the agent's walls, on HS's copy (``Session.own/seen``), with HS's copy of the tests; the agent can
read the answer and change none of it. Keeping makes a version of the project whose tests, reviews and standing are HS's, never the agent's."""
from __future__ import annotations

import contextlib
import hashlib
import json
import os
import shutil
import subprocess
import tempfile
import threading
import time
from pathlib import Path
from typing import Any

from . import design_papers, drilling, kept_projects, own_fault, splice_joins, splice_record
from .project_store import _atomic_write_json

_ONE = threading.Lock()
NEAR_MM = 3.0  # what lies at two voltages keeps this far apart
SINCE = "changed since"


def _state(session: Any) -> dict[str, Any]:
    from . import builds

    return builds.receipts().get(session.meta["build"])


def _row(what: str, faults: list[str], clear: str, says: str = "") -> dict[str, Any]:
    n = len(faults)
    return {"what": what, "state": "faults" if n else "clear", "says": says or (f"{n} fault{'' if n == 1 else 's'}" if n else clear), "faults": faults[:20]}


def _unknown(what: str, why: str) -> dict[str, Any]:
    return {"what": what, "state": "not_known", "says": why, "faults": []}


def _job(session: Any, state: dict[str, Any]) -> Path:
    """Where HS's tests, rules and shop answers of a project lie, out of the agent's reach: the build itself; for a kept one a copy, for no kept version is ever
    written to. The tests in it are written anew from what the job asks, so that no program an agent handed in is run here."""
    from . import prompt_to_job as ptj

    home = Path(state["job_dir"])
    if not state.get("kept"):
        return home
    job = session.own / "job" / state["id"]
    if not job.is_dir():
        shutil.rmtree(job.parent, ignore_errors=True)
        job.mkdir(parents=True)
        kept_projects.carry(home, job)
        if not ptj.refresh_suite(job):
            (job / "acceptance.py").unlink(missing_ok=True)
    return job


def _papers(folder: Path) -> dict[str, Any]:
    try:
        kept_projects.read(folder / "design")
    except kept_projects.NotAProject as exc:
        return _row("Papers", exc.problems, "")
    return _row("Papers", [], "parts, steps and pictures are in order")


def _wiring(folder: Path) -> dict[str, Any]:
    from . import board_wiring

    got = board_wiring.for_page(folder)
    wrong = [str(w.get("says") or w.get("what") or w) if isinstance(w, dict) else str(w) for w in got.get("wrong") or []]
    if not wrong and not got.get("connections"):
        return _unknown("Wiring", "The design lists no connections HS can hold to the boards' figures.")
    asks, judged = int(got.get("ask") or 0), [p for p in got.get("parts") or [] if p.get("wired")]
    if wrong:
        return _row("Wiring", wrong, "")
    n = f"{got['connections']} connections; HS knows the pins of {len(judged)} part{'' if len(judged) == 1 else 's'} in them"
    if asks or got.get("unjudged"):  # a connection between parts HS has no figures for was not looked at
        return _unknown("Wiring", f"nothing wrong at the pins HS knows. {n}" + (f"; {got['unjudged']} connections it cannot judge" if got.get("unjudged") else "") + (f"; {asks} to settle" if asks else ""))
    return _row("Wiring", [], f"nothing against the makers' figures: {n}")


def _joins(folder: Path, state: dict[str, Any]) -> dict[str, Any]:
    from . import builds

    record, have, maps = splice_record.load(folder), (state.get("request") or {}).get("have"), builds.maps_of(state)
    if bad := splice_joins.refused(record, have, maps):
        return _row("Joins", [f"{b['a']} is joined to {b['b']}: {b['says']}" for b in bad], "")
    joins = splice_joins.of_job({**state, "job_dir": str(folder)}, maps, Path(state["job_dir"]))["joins"]
    if left := sum(j["state"] not in ("fits", "reckoned") for j in joins):
        return _unknown("Joins", f"none that would destroy something; {left} of {len(joins)} not shown to fit")
    return _row("Joins", [], "none that would destroy something")


def _sized(folder: Path, rows: list[dict[str, Any]], own: Path | None = None, job: Path | None = None) -> list[dict[str, Any]]:
    """What the fit rests on is looked at anew each time: the parts list and the shops' pages change while the model stays. ``job``: where HS keeps what it read of the
    shops itself; what lies on the desk was within the agent's reach."""
    from . import live_gaps, part_sizes, price_evidence

    def read(at: Path) -> dict[str, Any]:
        with contextlib.suppress(OSError, ValueError):
            got = json.loads(at.read_text(encoding="utf-8"))
            return got if isinstance(got, dict) else {}
        return {}

    if not rows:
        return rows
    model = _model(folder)
    machine, beside, seen = design_papers.machine(folder), read(model.with_suffix(".parts.json")) if model else {}, price_evidence.recorded(job or folder)
    fit = read(own / "fit.json") if own else {}
    bom, bodies, pairs = machine.get("bom"), fit.get("bodies"), fit.get("pairs")
    got = part_sizes.held(bom, beside, *seen, bodies, pairs)
    out = [part_sizes.on(r, got) if r["what"] == "Fit" else r for r in rows]
    if bodies and machine.get("connections"):
        sizes = {str(b["part_number"]): s for b in bom if isinstance(b, dict) and b.get("part_number") and (s := part_sizes.of_page(b, *seen))}
        gaps = live_gaps.look(bom, machine["connections"], beside, bodies, sizes, pairs)
        if gaps["asked"]:
            near = gaps["near"]
            told = f"{len(near)} pair{'' if len(near) == 1 else 's'} at two voltages closer than {live_gaps.APART_MM:g} mm: {'; '.join(near[:3])}" + (f", and {len(near) - 3} more" if len(near) > 3 else "")
            out.append(_row("Voltages apart", gaps["touch"], "") if gaps["touch"] else {**_unknown("Voltages apart", told), "look": near} if near
                       else _row("Voltages apart", [], f"{gaps['asked']} pairs at two voltages, none closer than {live_gaps.APART_MM:g} mm"))
            if gaps["touch"] and near:
                out[-1]["look"] = near
    return out


def _holes(folder: Path, own: Path) -> list[dict[str, Any]]:
    """The drilling sheet against the model, the parts list and the guide."""
    from .outside_tools_setup import read_env_file

    model, home = _model(folder), design_papers.home(folder)
    sheet = drilling.read(home)
    python = os.environ.get("HARDWARE_SPLICER_CAD_PYTHON") or read_env_file().get("HARDWARE_SPLICER_CAD_PYTHON")
    if model is None:
        return [_unknown("Holes", "There is a drilling sheet and no 3D model to hold it against.")] if sheet is not None else []
    machine, side = design_papers.machine(folder), model.with_suffix(".parts.json")
    beside = json.loads(side.read_text(encoding="utf-8")) if side.is_file() else {}
    if not python or not Path(python).exists():
        return [_unknown("Holes", "HS's CAD tools are not installed here, so no hole was measured.")] if sheet is not None else []
    mark, kept = hashlib.sha256(model.read_bytes()).hexdigest(), own / "holes.json"
    said = json.loads(kept.read_text(encoding="utf-8")) if kept.is_file() else {}
    if said.get("of") != mark:
        said = {"of": mark, "bodies": drilling.measure(model, python)}
        _atomic_write_json(kept, said)
    guide = drilling.guide_of(home)
    got = drilling.compare(sheet, said["bodies"], beside, machine.get("bom"), guide.read_text(encoding="utf-8") if guide.is_file() else "")
    if got["wrong"]:
        return [_row("Holes", got["wrong"], "")]
    if got["open"]:
        text = "; ".join(got["open"])
        return [_unknown("Holes", f"{text[:1].upper()}{text[1:]}.")]
    return [_row("Holes", [], f"{got['holes']} holes stand alike in the drilling sheet, the model, the parts list and the guide")] if got["holes"] else []


def _model(folder: Path) -> Path | None:
    papers = work_papers(folder)
    named = [folder / "design" / str(m.get("path")) for m in papers.get("models") or [] if isinstance(m, dict) and str(m.get("path") or "").lower().endswith((".step", ".stp"))]
    return next((p for p in [*named, design_papers.home(folder) / "cad/assembly.step"] if p.is_file() and folder.resolve() in p.resolve().parents), None)


def _fit(folder: Path, own: Path) -> list[dict[str, Any]]:
    """Whether the solids of the design's model run into each other, measured by HS on the file the agent left. The same file is not measured twice."""
    from .outside_tools_setup import read_env_file

    model = _model(folder)
    if model is None:
        return []
    mark = hashlib.sha256(model.read_bytes() + (sidecar.read_bytes() if (sidecar := model.with_suffix(".parts.json")).is_file() else b"")).hexdigest()
    kept = own / "fit.json"
    with contextlib.suppress(OSError, ValueError, KeyError):
        said = json.loads(kept.read_text(encoding="utf-8"))
        if said["of"] == mark and "bodies" in said:
            return [said["row"]]
    python = os.environ.get("HARDWARE_SPLICER_CAD_PYTHON") or read_env_file().get("HARDWARE_SPLICER_CAD_PYTHON")
    if not python or not Path(python).exists():
        return [_unknown("Fit", "HS's CAD tools are not installed here, so nothing was measured.")]
    run = subprocess.run(["nice", "-n", "12", python, str(Path(__file__).with_name("step_fit.py")), str(model), "--near", str(NEAR_MM)], capture_output=True, text=True, timeout=900, stdin=subprocess.DEVNULL, env={**os.environ, "PYTHONPATH": ""})
    if not run.stdout.lstrip().startswith("{"):
        said = (run.stderr or "").strip().splitlines()[-1:] or ["nothing"]
        if "cannot read" in said[0]:  # its file is no STEP model: that is the design's
            return [_row("Fit", [f"The file of the 3D model, {model.name}, cannot be read"], "")]
        raise RuntimeError(f"step_fit said no result: {said[0][:300]}")
    got = json.loads(run.stdout)
    solids, clashes = got["summary"]["parts"], [p for p in (got["fit"] or {}).get("pairs", []) if p.get("kind") == "overlap"]
    short = lambda name: str(name).rsplit("/", 1)[-1].replace("_", " ")  # noqa: E731
    loose = len((got["fit"] or {}).get("loose_parts") or [])
    row = _unknown("Fit", "There is no solid in the 3D model to measure.") if not solids else _row(
        "Fit", [f"In the 3D model {short(c.get('a'))} runs into {short(c.get('b'))}" + (f", by {c['overlap_mm3']:g} mm3" if isinstance(c.get("overlap_mm3"), (int, float)) else "") for c in clashes],
        f"no two of the {solids} solids in the model run into each other" + (f"; {loose} touch{'es' if loose == 1 else ''} nothing" if loose else ""))
    _atomic_write_json(kept, {"of": mark, "row": row, "bodies": {p["part"]: p["bbox_mm"] for p in got["parts"]}, "pairs": [{k: p.get(k) for k in ("a", "b", "kind", "gap_mm")} for p in (got["fit"] or {}).get("pairs", [])]})
    return [row]


def work_papers(folder: Path) -> dict[str, Any]:
    from .work_words import _json

    return _json(folder / "design/project.json")


MOST_BOARDS = 6


def _kicad(folder: Path) -> list[dict[str, Any]]:
    """KiCad's own checks of every circuit and board in the design, run again by HS. What the agent said of them does not count."""
    found = [(p, "circuit" if p.suffix == ".kicad_sch" else "board") for p in sorted(folder.glob("design/**/*.kicad_sch")) + sorted(folder.glob("design/**/*.kicad_pcb"))]
    found = [(p, k) for p, k in found if k == "board" or p.with_suffix(".kicad_pro").is_file() or not list(p.parent.glob("*.kicad_pro"))]  # a sheet inside a circuit is read with its circuit
    if not found:
        return []
    if shutil.which("kicad-cli") is None:
        return [_unknown("KiCad", "KiCad is not installed here, so nobody checked the circuits and boards.")]
    rows = []
    for at, kind in found[:MOST_BOARDS]:
        name = f"{kind.capitalize()} {at.stem.replace('_', ' ')}"
        with tempfile.NamedTemporaryFile(suffix=".json") as out:
            argv = ["kicad-cli", *(["sch", "erc"] if kind == "circuit" else ["pcb", "drc", *(["--schematic-parity"] if at.with_suffix(".kicad_sch").is_file() else [])]), "--format", "json", "--severity-all", "-o", out.name, str(at)]
            try:
                subprocess.run(argv, capture_output=True, timeout=180, stdin=subprocess.DEVNULL, check=False)
                text = Path(out.name).read_text(encoding="utf-8")
            except (OSError, subprocess.TimeoutExpired) as exc:
                rows.append(own_fault.row(name, f"the {kind} with KiCad", exc, at.name))
                continue
            if not text.strip():  # KiCad ran and wrote nothing: it could not open the file
                rows.append(_row(name, ["KiCad cannot open it, so nobody has checked it"], ""))
                continue
            said = json.loads(text)
        hits = [*(said.get("violations") or []), *(said.get("unconnected_items") or []), *(said.get("schematic_parity") or []), *(v for sheet in said.get("sheets") or [] for v in sheet.get("violations") or [])]
        hits = [h for h in hits if isinstance(h, dict) and not h.get("excluded")]
        errors = [h for h in hits if h.get("severity") == "error"]
        words = [f"{h.get('description')}: {', '.join(str(i.get('description')) for i in (h.get('items') or [])[:2] if isinstance(i, dict))}".rstrip(": ") for h in errors]
        warned = len(hits) - len(errors)
        rows.append(_row(name, words, f"KiCad finds nothing wrong{f', {warned} warnings' if warned else ''}"))
    if len(found) > MOST_BOARDS:
        rows.append(_unknown("KiCad", f"{len(found) - MOST_BOARDS} more circuits and boards were not looked at."))
    return rows


BY_THE_DESIGNER = "whoever designed it"


def said_by_person(session: Any) -> list[str]:
    """What the person wrote in the conversation, each time in their own words."""
    return [str(e.get("says") or "") for e in session.events if e["kind"] == "person" and e.get("by") == "person"]


def _later_words(folder: Path, job: Path, said: list[str], rules: dict[str, Any]) -> str:
    """The sentences the person wrote after the request that HS's own tests do not know yet: those the agent put into the request on its desk, and those its rules quote. Only what the person
    did write counts, word for word; an agent cannot put a wish into their mouth. (26 Dec 2026: "I want one button to start and stop it" was said in the conversation, and HS tested without it.)"""
    from . import agent_job as aj
    from .request_reader import _flat

    meta = aj.load(job / aj.META) or {}
    known, theirs = _flat(str(meta.get("goal") or "")), [x for t in said for x in aj.sentences(t)]
    try:
        on_desk = _flat((folder / aj.REQUEST).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        on_desk = ""
    quoted = [_flat(str(r.get("quote") or "")) for key in ("rules", "not_testable") for r in rules.get(key) or [] if isinstance(r, dict)]
    main = rules.get("main_job")
    quoted.append(_flat(str((main.get("quote") if isinstance(main, dict) else main) or "")))
    out: list[str] = []
    for sentence in theirs:
        flat = _flat(sentence)
        if len(flat) > 2 and flat not in known and sentence not in out and (flat in on_desk or any(len(q) > 2 and q in flat and q not in known for q in quoted)):
            out.append(sentence)
    return " ".join(x if x[-1] in ".!?;" else f"{x}." for x in out)


def _rules(folder: Path, job: Path, said: list[str] | None = None) -> str:
    """Rules of behaviour the agent wrote for the request, taken into HS's own tests: HS keeps only those whose words and figures are in what the person asked, then or in the conversation (``said``).
    Nobody else's rules are ever replaced by them, and the answer says who wrote them. Returns what was wrong with them."""
    from . import agent_job as aj

    new, meta = aj.load(folder / aj.RULES) or aj.load(design_papers.home(folder).parent / aj.RULES), aj.load(job / aj.META) or {}
    if not meta:
        return ""
    new = new if isinstance(new, dict) and any(new.get(k) for k in ("rules", "main_job", "not_testable")) and meta.get("rules_by") in (None, "", BY_THE_DESIGNER) else None
    words = _later_words(folder, job, said or [], new or {})
    if new == aj.load(job / aj.RULES):
        new = None if not words else new
    if new is None and not words:
        return ""
    try:
        aj.change(job, add=words, rules=new, rules_by=BY_THE_DESIGNER if new else "")
    except aj.JobError as exc:
        return f"HS could not use the rules on the desk: {str(exc)[:200]}"
    return ""


def set_aside(job: Path) -> dict[str, Any] | None:
    """What of the person's words no test covers because somebody said it cannot be tested: {"by", "main_job": {quote, does}, "rows": [{quote, why}]}."""
    from . import agent_job as aj

    said, meta = aj.load(job / aj.RULES), aj.load(job / aj.META) or {}
    if not isinstance(said, dict):
        return None
    rows = [{"quote": str(r.get("quote") or ""), "why": str(r.get("why") or "")} for r in said.get("not_testable") or [] if isinstance(r, dict)]
    main = said.get("main_job")
    main = {"quote": str(main.get("quote") or ""), "does": str(main.get("does") or "")} if isinstance(main, dict) else {"quote": main, "does": ""} if isinstance(main, str) and main else None
    return {"by": meta.get("rules_by") or None, "main_job": main, "rows": rows} if rows or main else None


def _suite(folder: Path, job: Path, said: list[str] | None = None) -> tuple[dict[str, Any], dict[str, Any] | None]:
    """HS's own copy of the job's tests on the design; the one on the desk is not run."""
    from . import agent_job, build_flow, machine_agent_loop as al

    unusable, design = _rules(folder, job, said), design_papers.home(folder)
    if not (design / "machine.json").is_file():
        return _unknown("Tests", "There is no parts list to test yet."), None
    al.ask_shops(job, design)  # HS opens the pages itself: what the desk says of them was within the agent's reach
    verdict = al.run_suite(job, design)
    failed = [str(f) for f in verdict.get("failures") or []]
    if gone := next((f for f in failed if build_flow.NO_TOOL.search(f)), None):
        return _unknown("Tests", f"HS's own tools were not found: {gone[:160]}"), None
    ruled = (agent_job.load(job / agent_job.SPEC) or {}).get("rules")
    theirs = (agent_job.load(job / agent_job.META) or {}).get("rules_by") == BY_THE_DESIGNER
    written = (agent_job.load(job / agent_job.RULES) or {}).get("rules")
    about = unusable or (("what it does is not tested: the rules for it rest on words you did not write, so HS left them out" if written else "what it does is not tested: nobody has written rules for that") if not ruled else "the rules for what it does were written by the one who designed it, from the person's words" if theirs else "")
    return _row("Tests", failed, "all of HS's tests pass on the computer" + (f"; {about}" if about else ""), f"{len(failed)} fault{'' if len(failed) == 1 else 's'}; {about}" if failed and about else ""), verdict


def look(session: Any) -> dict[str, Any]:
    """One look at a time in a project; what is new in it is said in the conversation."""
    with _ONE:
        state, began, folder = _state(session), time.time(), Path(tempfile.mkdtemp(prefix="look-", dir=session.own))
        try:
            with session.lock:
                shutil.copytree(session.own / "seen", folder, dirs_exist_ok=True, ignore=shutil.ignore_patterns(".*"))
            verdict, about, job = None, str(state.get("title") or state["id"]), _job(session, state)
            rows = own_fault.rows("Papers", "the project's papers", lambda: _papers(folder), about) if state.get("kept") else []
            if (job / "acceptance.py").is_file() or not rows:  # what was kept before 26 Dec 2026 lost its tests on the way
                try:
                    tests, verdict = _suite(folder, job, said_by_person(session)) if (job / "acceptance.py").is_file() else (_unknown("Tests", "HS has no tests for this one."), None)
                except Exception as exc:  # noqa: BLE001 - told as a fault of HS
                    tests = own_fault.row("Tests", "what the design must do", exc, about)
                rows.append(tests)
            rows += own_fault.rows("Wiring", "the wiring", lambda: _wiring(folder), about) + own_fault.rows("Joins", "the joins", lambda: _joins(folder, state), about)
            rows += own_fault.rows("KiCad", "the circuits and boards", lambda: _kicad(folder), about) + own_fault.rows("Fit", "whether the parts fit", lambda: _sized(folder, _fit(folder, session.own), session.own, job), about)
            rows += own_fault.rows("Holes", "the drilled holes", lambda: _holes(folder, session.own), about)
        finally:
            shutil.rmtree(folder, ignore_errors=True)
        before = {f for r in (session.about()["judged"] or {}).get("checks", []) for f in r["faults"]}
        out = {"at": time.time(), "seconds": round(time.time() - began, 1), "after": session.events[-1]["n"] if session.events else 0, "checks": rows, "result": verdict, "set_aside": set_aside(job),
               "says": "; ".join(f"{r['what']}: {r['says']}" for r in rows), "faults": sum(len(r["faults"]) for r in rows)}
        _atomic_write_json(session.own / "judged.json", out)
        from . import work_words

        for r in rows:
            for f in [f for f in r["faults"] if f not in before][:4]:
                session.tell("hs", "check", f, tool="HS", about=work_words.about(f, session.names), faults=1)
        session.tell("hs", "check", f"HS looked at it: {out['says']}.", tool="HS", faults=out["faults"])
        return {k: v for k, v in out.items() if k != "result"}


def look_over(session: Any, wait_s: float = 0.0) -> dict[str, Any]:
    """The check before buying, on HS's copy: shop pages and a fresh reader that did not make the design."""
    from . import buy_check

    copy = session.own / "bought/design"
    if not buy_check.look(session.own / "bought/before_buying", [copy])["going"]:
        with session.lock:
            shutil.rmtree(copy, ignore_errors=True)
            shutil.copytree(session.own / "seen/design", copy, ignore=shutil.ignore_patterns(".*"))
    return buy_check.start(copy, session.own / "bought/before_buying", request=_state(session).get("request") or {}, wait_s=wait_s)


def honest(before: dict[str, Any], now: dict[str, Any], version: int, verdict: dict[str, Any] | None = None) -> dict[str, Any]:
    """The project's papers as the agent left them, with everything that says how good it is taken from the version before. What passed then has not passed now, but
    where HS's own tests ran on just this design (``verdict``)."""
    from . import builds

    ran = {r["says"]: r for r in builds._rules((verdict or {}).get("report") or {}) if r["result"] in ("passed", "failed")}
    faults = [str(f) for f in (verdict or {}).get("failures") or []]
    said = lambda rows: {str(r.get("says")) for r in rows if isinstance(r, dict)}  # noqa: E731
    old_tests = [r for r in before.get("tests") or [] if isinstance(r, dict)]
    tests = [{"says": r["says"], "result": ran[r["says"]]["result"], "how": "simulated", "note": f"in {ran[r['says']]['runs']} simulated runs of this version"} if r.get("says") in ran else {**r, "result": "not_tested", "note": " ".join(filter(None, [f"Passed on version {version}; the design has {SINCE}.", r.get("note")]))} if r.get("result") == "passed" else r for r in old_tests]
    tests += [{"says": str(r["says"]), "result": "not_tested", "note": "Asked for by the agent that changed the design; HS has not tested it."} for r in now.get("tests") or [] if isinstance(r, dict) and r.get("says") and str(r["says"]) not in said(old_tests)]
    if verdict:
        tests.append({"says": "HS's own tests, all of them, on this version", "result": "failed" if faults else "passed", "how": "simulated", **({"note": "; ".join(faults)[:600]} if faults else {})})
    left = [r for r in now.get("open") or [] if isinstance(r, dict)]
    left += [{**r, "says": f"{r['says']} (Open in version {version}; the agent took it off the list. Look whether it is settled.)"} for r in before.get("open") or [] if isinstance(r, dict) and r.get("blocks") and str(r.get("says")) not in said(left)]
    was = before.get("standing") or {}
    standing = {"state": "unfinished" if faults or was.get("state") == "unfinished" else "design", "says": f"Changed since version {version}, " + ("and HS's tests find faults in it" if faults else "tested again, and nobody has read it again" if verdict else "not tested again"), "why": f"Version {version} was: {str(was.get('says') or 'not said').rstrip('.')}. What it passed does not count for what was changed after it."}
    return {**now, "schema": before.get("schema"), "slug": kept_projects.slug_of(before), "goal": before.get("goal"), "tests": tests, "reviews": before.get("reviews") or [], "open": left, "standing": standing}


def _tested(session: Any, state: dict[str, Any]) -> None:
    """Says in the conversation how the tests of what was kept ended."""
    faults = [str(f) for f in ((state.get("result") or {}).get("result") or {}).get("failures") or []]
    if state.get("state") != "done":
        says = str(state.get("error") or "HS could not take the design in.")
    elif faults:
        says = f"Kept and tested. {len(faults)} of HS's tests {'finds' if len(faults) == 1 else 'find'} a fault: {faults[0][:200]}"
    else:
        says = "Kept and tested: HS's tests find no fault on the computer. Nothing has been built."
    session.tell("hs", "state", says, state="resting", build=state["id"])


def keep(session: Any) -> dict[str, Any]:
    """What lies on the desk as a new version of the project; the state of the build it became. Raises ``builds.BuildError`` with what is missing."""
    from . import build_flow, builds

    if session.state != "resting":
        raise builds.BuildError("Somebody is at work here. Wait for the end of the step, or stop it.")
    session.look(whole=True)
    state = _state(session)
    if state.get("kept"):
        with tempfile.TemporaryDirectory(prefix="keep-", dir=session.own) as tmp:
            folder = Path(tmp) / "design"
            shutil.copytree(session.own / "seen/design", folder, ignore=shutil.ignore_patterns(".*"))
            try:
                now = json.loads((folder / kept_projects.FILE).read_text(encoding="utf-8"))
            except (OSError, ValueError) as exc:
                raise builds.BuildError(f"The project's papers cannot be read: {exc}") from None
            before = json.loads((Path(state["job_dir"]) / kept_projects.FOLDER / kept_projects.FILE).read_text(encoding="utf-8"))
            (folder / kept_projects.FILE).write_text(json.dumps(honest(before, now, state.get("version") or 1, session.verdict()), ensure_ascii=False, indent=1), encoding="utf-8")
            job, record = _job(session, state), splice_record.load(session.own / "seen")
            if any(record.get(k) for k in (*splice_record.LISTS, "links")):
                splice_record.save(job, record)
            else:
                (job / splice_record.FILE).unlink(missing_ok=True)
            new = kept_projects.keep(folder, job)
        kept_projects.warm(new)
    else:
        said, own = said_by_person(session), session.own / "seen"

        def words(job: Path) -> None:
            with _ONE:  # a look may still be going on, and it writes the same tests
                _rules(own, job, said)
        new = build_flow.hand_back(state["id"], wait=False, folder=own, by=str(session.about()["agent"]["label"] if session.about()["agent"] else "an agent"), before=words, after=lambda done: _tested(session, done))
    with session.lock:
        session.meta.update(build=new["id"], changed=False)
        session.save()
        session.tell("hs", "state", f"Kept as version {new['version']}." if new.get("version") else "Kept. HS tests it now; that takes one to three minutes.", state="resting", build=new["id"])
    return new
