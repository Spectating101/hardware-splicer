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

from . import kept_projects, splice_joins, splice_record
from .project_store import _atomic_write_json

_ONE = threading.Lock()
SINCE = "changed since"


def _state(session: Any) -> dict[str, Any]:
    from . import builds

    return builds.receipts().get(session.meta["build"])


def _row(what: str, faults: list[str], clear: str, says: str = "") -> dict[str, Any]:
    n = len(faults)
    return {"what": what, "state": "faults" if n else "clear", "says": says or (f"{n} fault{'' if n == 1 else 's'}" if n else clear), "faults": faults[:20]}


def _unknown(what: str, why: str) -> dict[str, Any]:
    return {"what": what, "state": "not_known", "says": why, "faults": []}


def _papers(folder: Path) -> dict[str, Any]:
    try:
        kept_projects.read(folder / "design")
    except kept_projects.NotAProject as exc:
        return _row("Papers", exc.problems, "")
    return _row("Papers", [], "parts, steps and pictures are in order")


def _wiring(folder: Path) -> dict[str, Any]:
    from . import board_wiring

    try:
        got = board_wiring.for_page(folder)
    except Exception as exc:  # noqa: BLE001 - papers of any form come in here; one HS cannot read is "not known", never "clear"
        return _unknown("Wiring", f"HS could not read the connections: {str(exc)[:160]}")
    wrong = [str(w.get("says") or w.get("what") or w) if isinstance(w, dict) else str(w) for w in got.get("wrong") or []]
    if not wrong and not got.get("connections"):
        return _unknown("Wiring", "The design lists no connections HS can hold to the boards' figures.")
    asks = len(got.get("ask") or [])
    return _row("Wiring", wrong, f"nothing against the makers' figures{f'; {asks} left to settle' if asks else ''}")


def _joins(folder: Path, state: dict[str, Any]) -> dict[str, Any]:
    from . import builds

    bad = splice_joins.refused(splice_record.load(folder), (state.get("request") or {}).get("have"), builds.maps_of(state))
    return _row("Joins", [f"{b['a']} is joined to {b['b']}: {b['says']}" for b in bad], "none that would destroy something")


def _sized(folder: Path, rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """What the fit rests on is looked at anew each time: the parts list and the shops' pages change while the model stays."""
    from . import part_sizes, price_evidence

    def read(at: Path) -> dict[str, Any]:
        with contextlib.suppress(OSError, ValueError):
            got = json.loads(at.read_text(encoding="utf-8"))
            return got if isinstance(got, dict) else {}
        return {}

    if not rows:
        return rows
    model = _model(folder)
    got = part_sizes.held(read(folder / "design/machine.json").get("bom"), read(model.with_suffix(".parts.json")) if model else {}, *price_evidence.recorded(folder))
    return [part_sizes.on(r, got) if r["what"] == "Fit" else r for r in rows]


def _model(folder: Path) -> Path | None:
    papers = work_papers(folder)
    named = [folder / "design" / str(m.get("path")) for m in papers.get("models") or [] if isinstance(m, dict) and str(m.get("path") or "").lower().endswith((".step", ".stp"))]
    return next((p for p in [*named, folder / "design/cad/assembly.step"] if p.is_file() and folder.resolve() in p.resolve().parents), None)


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
        if said["of"] == mark:
            return [said["row"]]
    python = os.environ.get("HARDWARE_SPLICER_CAD_PYTHON") or read_env_file().get("HARDWARE_SPLICER_CAD_PYTHON")
    if not python or not Path(python).exists():
        return [_unknown("Fit", "HS's CAD tools are not installed here, so nothing was measured.")]
    try:
        run = subprocess.run(["nice", "-n", "12", python, str(Path(__file__).with_name("step_fit.py")), str(model)], capture_output=True, text=True, timeout=900, stdin=subprocess.DEVNULL, env={**os.environ, "PYTHONPATH": ""})
        got = json.loads(run.stdout)
        solids, clashes = got["summary"]["parts"], [p for p in got["fit"]["pairs"] if p.get("kind") == "overlap"]
    except (OSError, ValueError, KeyError, TypeError, subprocess.TimeoutExpired):
        return [_unknown("Fit", "HS could not measure the 3D model.")]
    short = lambda name: str(name).rsplit("/", 1)[-1].replace("_", " ")  # noqa: E731
    loose = len(got["fit"].get("loose_parts") or [])
    row = _unknown("Fit", "There is no solid in the 3D model to measure.") if not solids else _row(
        "Fit", [f"In the 3D model {short(c.get('a'))} runs into {short(c.get('b'))}" + (f", by {c['overlap_mm3']:g} mm3" if isinstance(c.get("overlap_mm3"), (int, float)) else "") for c in clashes],
        f"no two of the {solids} solids in the model run into each other" + (f"; {loose} touch{'es' if loose == 1 else ''} nothing" if loose else ""))
    _atomic_write_json(kept, {"of": mark, "row": row})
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
                said = json.loads(Path(out.name).read_text(encoding="utf-8"))
            except (OSError, ValueError, subprocess.TimeoutExpired):
                rows.append(_unknown(name, "KiCad could not read it."))
                continue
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


def _rules(folder: Path, job: Path) -> str:
    """Rules of behaviour the agent wrote for the request, taken into HS's own tests: HS keeps only those whose words and figures are in what the person asked. Nobody
    else's rules are ever replaced by them, and the answer says who wrote them. Returns what was wrong with them."""
    from . import agent_job as aj

    new, meta = aj.load(folder / aj.RULES), aj.load(job / aj.META) or {}
    if not isinstance(new, dict) or not any(new.get(k) for k in ("rules", "main_job", "not_testable")) or not meta or new == aj.load(job / aj.RULES) or meta.get("rules_by") not in (None, "", BY_THE_DESIGNER):
        return ""
    try:
        aj.change(job, rules=new, rules_by=BY_THE_DESIGNER)
    except (aj.JobError, KeyError, TypeError, ValueError) as exc:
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


def _suite(folder: Path, job: Path) -> tuple[dict[str, Any], dict[str, Any] | None]:
    """HS's own copy of the job's tests on the design; the one on the desk is not run."""
    from . import agent_job, build_flow, machine_agent_loop as al

    unusable = _rules(folder, job)
    if not (folder / "design/machine.json").is_file():
        return _unknown("Tests", "There is no parts list to test yet."), None
    verdict = al.run_suite(job, folder / "design")
    failed = [str(f) for f in verdict.get("failures") or []]
    if gone := next((f for f in failed if build_flow.NO_TOOL.search(f)), None):
        return _unknown("Tests", f"HS's own tools were not found: {gone[:160]}"), None
    ruled = (agent_job.load(job / agent_job.SPEC) or {}).get("rules")
    theirs = (agent_job.load(job / agent_job.META) or {}).get("rules_by") == BY_THE_DESIGNER
    about = unusable or ("what it does is not tested: nobody has written rules for that" if not ruled else "the rules for what it does were written by the one who designed it, from the person's words" if theirs else "")
    return _row("Tests", failed, "all of HS's tests pass on the computer" + (f"; {about}" if about else ""), f"{len(failed)} fault{'' if len(failed) == 1 else 's'}; {about}" if failed and about else ""), verdict


def look(session: Any) -> dict[str, Any]:
    """One look at a time in a project; what is new in it is said in the conversation."""
    with _ONE:
        state, began, folder = _state(session), time.time(), Path(tempfile.mkdtemp(prefix="look-", dir=session.own))
        try:
            with session.lock:
                shutil.copytree(session.own / "seen", folder, dirs_exist_ok=True, ignore=shutil.ignore_patterns(".*"))
            verdict = None
            if state.get("kept"):
                rows = [_papers(folder), _wiring(folder), _joins(folder, state)]
            else:
                tests, verdict = _suite(folder, Path(state["job_dir"])) if (Path(state["job_dir"]) / "acceptance.py").is_file() else (_unknown("Tests", "HS has no tests for this one."), None)
                rows = [tests, _wiring(folder), _joins(folder, state)]
            rows += _kicad(folder) + _sized(folder, _fit(folder, session.own))
        finally:
            shutil.rmtree(folder, ignore_errors=True)
        before = {f for r in (session.about()["judged"] or {}).get("checks", []) for f in r["faults"]}
        out = {"at": time.time(), "seconds": round(time.time() - began, 1), "after": session.events[-1]["n"] if session.events else 0, "checks": rows, "result": verdict, "set_aside": None if state.get("kept") else set_aside(Path(state["job_dir"])),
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


def honest(before: dict[str, Any], now: dict[str, Any], version: int) -> dict[str, Any]:
    """The project's papers as the agent left them, with everything that says how good it is taken from the version before. What passed then has not passed now."""
    said = lambda rows: {str(r.get("says")) for r in rows if isinstance(r, dict)}  # noqa: E731
    old_tests = [r for r in before.get("tests") or [] if isinstance(r, dict)]
    tests = [{**r, "result": "not_tested", "note": " ".join(filter(None, [f"Passed on version {version}; the design has {SINCE}.", r.get("note")]))} if r.get("result") == "passed" else r for r in old_tests]
    tests += [{"says": str(r["says"]), "result": "not_tested", "note": "Asked for by the agent that changed the design; HS has not tested it."} for r in now.get("tests") or [] if isinstance(r, dict) and r.get("says") and str(r["says"]) not in said(old_tests)]
    left = [r for r in now.get("open") or [] if isinstance(r, dict)]
    left += [{**r, "says": f"{r['says']} (Open in version {version}; the agent took it off the list. Look whether it is settled.)"} for r in before.get("open") or [] if isinstance(r, dict) and r.get("blocks") and str(r.get("says")) not in said(left)]
    was = before.get("standing") or {}
    standing = {"state": "unfinished" if was.get("state") == "unfinished" else "design", "says": f"Changed since version {version}, not tested again", "why": f"Version {version} was: {str(was.get('says') or 'not said').rstrip('.')}. What it passed does not count for what was changed after it."}
    return {**now, "schema": before.get("schema"), "slug": kept_projects.slug_of(before), "goal": before.get("goal"), "tests": tests, "reviews": before.get("reviews") or [], "open": left, "standing": standing}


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
            (folder / kept_projects.FILE).write_text(json.dumps(honest(before, now, state.get("version") or 1), ensure_ascii=False, indent=1), encoding="utf-8")
            new = kept_projects.keep(folder)
        record = splice_record.load(session.own / "seen")
        if any(record.get(k) for k in splice_record.LISTS):
            splice_record.save(Path(new["job_dir"]), record)
        kept_projects.warm(new)
    else:
        new = build_flow.hand_back(state["id"], wait=False, folder=session.own / "seen", by=str(session.about()["agent"]["label"] if session.about()["agent"] else "an agent"))
    with session.lock:
        session.meta.update(build=new["id"], changed=False)
        session.save()
        session.tell("hs", "state", f"Kept as version {new['version']}." if new.get("version") else "Taken into the project; HS tests it now.", state="resting", build=new["id"])
    return new
