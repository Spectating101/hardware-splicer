"""Readers who did not design the thing: one who rules on a disputed test, and one who reviews the whole design.

**A dispute.** The designer says one of HS's tests is wrong. HS lays the client's words, its rule, the moments of the test and what
was measured beside each other, and somebody who is not the designer rules. "The design is wrong" leaves the failure standing.
"The test is wrong" takes the test away: what it covered is then **not tested**, never passed, unless the reader also writes a
corrected rule from the client's own words, which is run like any other. A ruling is for one test as it stands, is shown with
the result for as long as it counts, and cannot be asked for again and again: two readings of one test, the second told of the first.

**A review.** HS writes a pack (the brief, the design's own files, what was tested) and the question. A reader without the
designer's notes or excuses answers with findings; the designer answers each one, mended or no fault and why; a reader then goes
through the answers. A finding is a claim, not a verdict, but one that says it blocks holds back "reviewed" until a reader closes it.

Who read it is what the designer says it was, unless HS asked the model itself; the record says which.
"""
from __future__ import annotations

import hashlib
import json
import re
import shutil
import tempfile
import time
from pathlib import Path
from typing import Any

from . import agent_job as aj

RULED = ("test_wrong", "design_wrong", "cannot_tell")
READINGS = 2
BEST = "best"
_NUMBERS = re.compile(r"-?\d[\d,.]*")


def _now() -> str:
    return time.strftime("%Y-%m-%d %H:%M:%S")


def every(job: Path) -> list[dict[str, Any]]:
    got = aj.load(job / aj.RULINGS)
    return got if isinstance(got, list) else []


def _put(job: Path, case: dict[str, Any]) -> None:
    aj.save(job / aj.RULINGS, [*(c for c in every(job) if c["id"] != case["id"]), case])


def _sign(said: str) -> str:
    """A failure without its figures: the same test failing by another amount is the same test."""
    return _NUMBERS.sub("#", said)


def _claims_design(name: str) -> bool:
    return bool(re.search(r"\b(?:me|myself|self|the designer|designer)\b", name, re.I))


# --------------------------------------------------------------------------------------------------------------- disputes

ASK_RULING = """You are the second reader of a disputed test. Somebody designed a machine; Hardware Splicer (HS) wrote a test from the client's
words, and the design fails it. The designer says the test is wrong. You did not design the machine and you did not write the test.

Decide from what is below only. The client's words are the measure, not what would be convenient:
- "test_wrong": the test asks for something the client's words do not ask for, or tries it in a way that no reasonable reading of them allows.
- "design_wrong": the words, read as the client would mean them, ask for what the test tries. A design that is good otherwise is still wrong here.
- "cannot_tell": the words allow both. The failure then stands until the client says which.
That the design is hard to change, or safer in the designer's opinion, is no reason for "test_wrong" unless the client's words leave it open.

Answer with JSON only:
{"case": "%(key)s", "ruling": "test_wrong" | "design_wrong" | "cannot_tell", "because": "<two or three sentences>", "quote": "<the client's words you rest on, copied exactly>"%(more)s}
"""
FORMS = """## The forms a rule can take, and what HS makes of each

- `when`: {"type": "when", "quote", "when": COND, "then": COND, "within_s"?, "for_s"?, "until"?}. Once "then" is so, it has to stay so for five seconds without a break, unless `for_s` or `until` says otherwise.
- `repeats`: {"type": "repeats", "quote", "when": COND, "then": COND, "n": 5}. It comes on n times in a row, with breaks, and then no more. n stands in the quote.
- `never`: {"type": "never", "quote", "cond": COND}. Watched in every run.
- `toggle` (event, output), `count` (on the n-th event), `every` (every_s, for_s), `hold` (a quantity at a value), `always`, `fault`.
COND is {"all": [{"signal": "<name>", "op": "on" | "off"}]}, for a quantity "above" or "below" with a "value". Names, figures and times only from the rule below and the client's words.
"""
CORRECTED = """,
 "corrected_rule": <only with "test_wrong", and only if the words do ask for something that can be tested: the rule as it should be, in the same form as HS's rule below, with its "quote">"""


def _limit_case(job: Path, what: str) -> dict[str, Any] | None:
    return next((r for r in aj.limits(job) if r["what"] == what), None)


def dispute(path: Path | str, what: str, why: str) -> dict[str, Any]:
    """Open a case. ``what``: a rule's number, one of HS's own assumed limits by name, or words of a failure of the last full run."""
    from . import agent_job_checks as checks, rule_timeline

    job = aj.folder(path)
    what, why = what.strip(), " ".join(why.split())
    if len(why) < 20:
        raise aj.JobError("say why the test is wrong, in a sentence: the reader decides on it")
    spec, mj = aj.load(job / aj.SPEC) or {}, aj.machine(job)
    request = (job / aj.REQUEST).read_text(encoding="utf-8").strip()
    rule = next((r for r in spec.get("rules") or [] if r["id"] == what), None)
    body: list[str] = []
    if rule is not None:
        checks.use_cache()
        fails, report, runs = rule_timeline.runs_of(spec, job / "design", mj, aj.bom_of(mj), what)
        row = next((r for r in report.get("rules") or [] if r["id"] == what), None)
        if row is None:
            raise aj.JobError(f"{what} did not run: {'; '.join(map(str, fails))[:300]}. Put that right first; a test that has not run cannot be disputed")
        if row["result"] != "failed":
            raise aj.JobError(f"{what} is {row['result']}; only a test that fails can be disputed")
        test, said = {"kind": "rule", "rule": {k: v for k, v in rule.items() if k != "says"}}, "; ".join(row["failed"])
        moments = ["\n".join(rule_timeline.lines(r)) for r in runs if r["wrong"]][:3]
        body = [FORMS, "## HS's rule", "", f"{what}: {rule['says']}", f"From the words: \"{rule.get('quote', '')}\"", "", "```json", json.dumps(test["rule"], ensure_ascii=False), "```",
                "Signals: " + "; ".join(f"{n} = {s.get('what') or s['kind']}" for n, s in spec["signals"].items()), "", "## The test, and what was measured", "", "Times in seconds of the machine's own time. \"machine\" is what its outputs did.", "",
                *(x for m in moments for x in ("```", m, "```", "")), "HS says: " + said, ""]
    elif limit := _limit_case(job, what):
        if not limit["from"].startswith("HS"):
            raise aj.JobError(f"{what} comes from the request ({limit['source']}); a client's own figure is changed with hs-job change, not disputed")
        test, said = {"kind": "limit", "limit": what}, f"HS assumed: {limit['says']}"
        body = ["## HS's limit", "", f"HS holds the design to this: {limit['says']}. The client gave no such figure; HS assumed it ({limit['source']}).", ""]
    else:
        last = aj.load(job / aj.RESULT) or {}
        hits = [f for f in last.get("failures") or [] if what.lower() in f.lower()]
        if len(hits) != 1:
            raise aj.JobError(f"\"{what}\" fits {len(hits)} of the {len(last.get('failures') or [])} failures of the last full run; give a rule number, or words that are in one failure only")
        test, said = {"kind": "failure", "sign": _sign(hits[0])}, hits[0]
        body = ["## What HS says is wrong", "", hits[0], "", f"This comes from HS's \"{checks.group(hits[0])}\" checks: {checks.WHAT.get(checks.group(hits[0]), '')}.", ""]
    mark = json.dumps(test, sort_keys=True, ensure_ascii=False)
    earlier = [c for c in every(job) if c["mark"] == mark]
    waiting = next((c for c in earlier if c.get("ruling") is None), None)  # nobody has ruled: the case is written again, as the design is now
    earlier = [c for c in earlier if c is not waiting]
    if len([c for c in earlier if c.get("ruling")]) >= READINGS:
        raise aj.JobError(f"two readers have ruled on this test ({', '.join(c['id'] + ': ' + c['ruling'] for c in earlier)}). It is settled: change the design, or ask the client and use hs-job change")
    number = waiting["id"] if waiting else f"D{1 + max([int(c['id'][1:]) for c in every(job)] or [0])}"
    key = hashlib.sha256((mark + aj.design_mark(job) + number).encode()).hexdigest()[:10]
    text = [ASK_RULING % {"key": key, "more": CORRECTED if test["kind"] == "rule" else ""}, "", f"# Case {number}", "", "## The client's request, whole", "", *("> " + line for line in request.splitlines()), "", *body, "## The designer says", "", why, ""]
    for c in earlier:
        text += [f"## An earlier reader ({c['by']}) ruled {c['ruling']}", "", c["because"], ""]
    case = {"id": number, "key": key, "mark": mark, "test": test, "what": what, "said": said, "why": why, "quote": (rule or {}).get("quote", ""), "opened": _now(), "design": aj.design_mark(job), "ruling": None}
    folder = job / "disputes" / number
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "case.md").write_text("\n".join(text), encoding="utf-8")
    _put(job, case)
    aj.note(job, f"dispute {what}", 0.0, case=number)
    return _open(job, case, "")


def _open(job: Path, case: dict[str, Any], note: str) -> dict[str, Any]:
    path = job / "disputes" / case["id"] / "case.md"
    return {"case": case["id"], "what": case["what"], "read_this": str(path), **({"note": note} if note else {}),
            "next": f"Give {path} to a reader who did not design this (a fresh sub-agent that gets this file only), save its JSON answer, and hand it in: hs-job ruling {case['id']} ANSWER.json --by \"who read it\". Without sub-agents, have HS ask: hs-job ruling {case['id']} --ask",
            "until_then": "the failure stands"}


def answer_json(text: str | dict[str, Any]) -> dict[str, Any]:
    if isinstance(text, dict):
        return text
    blocks = re.findall(r"```(?:json)?\s*(\{.*?\})\s*```", text, re.S)
    for cand in [*reversed(blocks), text[text.find("{"):text.rfind("}") + 1]]:
        try:
            got = json.loads(cand)
        except ValueError:
            continue
        if isinstance(got, dict):
            return got
    raise aj.JobError("the answer holds no JSON object")


def ruling(path: Path | str, case_id: str, answer: str | dict[str, Any], by: str, asked_by_hs: bool = False) -> dict[str, Any]:
    """Take a reader's answer and do what it says."""
    from .request_reader import _flat

    job = aj.folder(path)
    case = next((c for c in every(job) if c["id"].lower() == case_id.strip().lower()), None)
    if case is None:
        raise aj.JobError(f"there is no case {case_id}; open one with hs-job dispute")
    if case.get("ruling"):
        raise aj.JobError(f"{case['id']} is ruled: {case['ruling']} ({case['by']})")
    by = " ".join(by.split())
    if len(by) < 3 or _claims_design(by):
        raise aj.JobError("say who read the case (--by); it must be somebody who did not design this")
    got = answer_json(answer)
    if got.get("case") != case["key"]:
        raise aj.JobError(f"the answer is not for this case: its \"case\" must be {case['key']}, as case.md says")
    verdict, because, quote = str(got.get("ruling") or ""), " ".join(str(got.get("because") or "").split()), str(got.get("quote") or "")
    if verdict not in RULED or len(because) < 30:
        raise aj.JobError(f"the answer needs \"ruling\" ({', '.join(RULED)}) and \"because\" in a sentence or two")
    request = (job / aj.REQUEST).read_text(encoding="utf-8")
    if verdict != "cannot_tell" and case["test"]["kind"] == "rule" and (len(_flat(quote)) < 3 or _flat(quote) not in _flat(request)):
        raise aj.JobError("the answer's \"quote\" is not in the client's request; a ruling rests on the client's words")
    row = {**case, "ruling": verdict, "because": because, "words": quote, "by": by, "asked_by_hs": asked_by_hs, "ruled": _now()}
    if verdict == "test_wrong" and case["test"]["kind"] == "rule" and got.get("corrected_rule"):
        row["corrected_rule"] = _corrected(job, case, got["corrected_rule"])
    (job / "disputes" / case["id"]).mkdir(parents=True, exist_ok=True)
    aj.save(job / "disputes" / case["id"] / "answer.json", got)
    _put(job, row)
    effect = _apply(job, row)
    aj.note(job, f"ruling {case['id']}", 0.0, ruling=verdict, by=by)
    return {"case": case["id"], "ruling": verdict, "because": because, "by": by, "effect": effect}


def _corrected(job: Path, case: dict[str, Any], rule: Any) -> dict[str, Any]:
    from . import behaviour_checks as bc, behaviour_reader as br

    spec = aj.load(job / aj.SPEC) or {}
    held = br.verify((job / aj.REQUEST).read_text(encoding="utf-8"), {"signals": spec.get("signals") or {}, "rules": [rule]})
    if not held["rules"]:
        raise aj.JobError("the corrected rule cannot be used: " + "; ".join(str(a["why"]) for a in held["aside"])[:400])
    new = held["rules"][0]
    if new["type"] == case["test"]["rule"]["type"] and aj._rule_key(new) == aj._rule_key(case["test"]["rule"]):
        raise aj.JobError("the corrected rule is the rule that was disputed")
    new = bc.filled(new, spec["signals"])
    return {**new, "id": case["what"], "says": bc.plain(new, spec["signals"])}


def _apply(job: Path, row: dict[str, Any]) -> str:
    """What a ruling does to HS's tests, in words."""
    from . import behaviour_checks as bc

    if row["ruling"] != "test_wrong":
        return "the failure stands: change the design" if row["ruling"] == "design_wrong" else "the failure stands until the client says which is meant; then hs-job change"
    kind = row["test"]["kind"]
    if kind == "limit":
        spec = aj.load(job / "job_spec.json")
        if row["test"]["limit"] == "min_runtime_h":
            spec["constraints"].pop("min_runtime_h", None)
        elif row["test"]["limit"] in ("max_mass_g", "max_dims_mm"):
            from .prompt_to_job import _NO_LIMIT_DIMS_MM, _NO_LIMIT_MASS_G

            spec["constraints"][row["test"]["limit"]] = {"value": _NO_LIMIT_MASS_G if row["test"]["limit"] == "max_mass_g" else list(_NO_LIMIT_DIMS_MM), "source": f"none (HS's own figure, set aside in {row['id']})"}
        elif row["test"]["limit"] == "rail_v":
            spec["domains"] = [d for d in spec["domains"] if d != "power_battery"]
        elif row["test"]["limit"] == "max_temp_c":
            spec["domains"] = [d for d in spec["domains"] if d != "thermal"]
        else:
            return "HS cannot take this limit away by itself; the failure stands"
        aj.save(job / "job_spec.json", spec)
        from .prompt_to_job import _render_acceptance_py

        (job / "acceptance.py").write_text(_render_acceptance_py(spec), encoding="utf-8")
        said = "HS no longer holds the design to its own assumption; it is listed as not tested"
    elif kind == "failure":
        said = "this failure no longer counts against the design; what it covered is listed as not tested, never as passed"
    else:
        spec = aj.load(job / aj.SPEC)
        rule = row.get("corrected_rule")
        spec["rules"] = [r if r["id"] != row["what"] else {**rule, "corrected_in": row["id"]} for r in spec["rules"] if r["id"] != row["what"] or rule]
        if not rule:
            spec["not_checked"] = [*(spec.get("not_checked") or []), {"kind": "disputed", "quote": row["quote"], "why": f"HS's test of this was found wrong by a second reader ({row['by']}, case {row['id']}), so nothing tests it"}]
        if job_ := spec.get("main_job"):
            job_["rules"] = bc.does(job_.get("signals") or [], spec["rules"])
        aj.save(job / aj.SPEC, spec)
        said = f"HS's rule is replaced by the reader's: {rule['says']}. It counts as passed only when the design passes it" if rule else f"{row['what']} is taken away; its words are listed as not tested, never as passed"
    aj.write_brief(job)
    aj.save(job / "machine.example.json", aj.example(job))
    aj.seal(job)
    return said + ". Run hs-job run again"


def as_first_read(job: Path, rules: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """The rules as they stood before any ruling, by number: what a changed request is compared with."""
    was = {c["what"]: c["test"]["rule"] for c in every(job) if c.get("ruling") == "test_wrong" and c["test"]["kind"] == "rule" and not c.get("over")}
    return [*(r for r in rules if r["id"] not in was), *({**r, "id": i} for i, r in was.items())]


def apply_again(job: Path) -> list[str]:
    """After the tests were written again: rulings on tests that are still there count on, the others are dropped. Returns those."""
    from . import behaviour_checks as bc

    spec = aj.load(job / aj.SPEC) or {}
    rows, dropped = every(job), []
    for row in rows:
        if row.get("ruling") != "test_wrong" or row.get("over"):
            continue
        kind = row["test"]["kind"]
        same = kind != "rule" or any(aj._rule_key(r) == aj._rule_key(row["test"]["rule"]) and r.get("quote") == row["test"]["rule"].get("quote") for r in spec.get("rules") or [])
        if kind == "limit" and not any(r["what"] == row["test"]["limit"] and r["from"].startswith("HS") for r in aj.limits(job)):
            same = False
        if same:
            if kind == "rule":
                row["what"] = next(r["id"] for r in spec["rules"] if aj._rule_key(r) == aj._rule_key(row["test"]["rule"]))
                if row.get("corrected_rule"):
                    row["corrected_rule"] = {**bc.filled(row["corrected_rule"], spec["signals"]), "id": row["what"]}
            _apply(job, row)
            spec = aj.load(job / aj.SPEC) or {}
        else:
            row["over"] = "the test it was about is gone from the changed request"
            dropped.append(row["id"])
    if rows:
        aj.save(job / aj.RULINGS, rows)
    return dropped


def sift(job: Path, failures: list[str]) -> tuple[list[str], list[dict[str, Any]]]:
    """(the failures that count, those a second reader set aside with who and why)."""
    aside = {c["test"]["sign"]: c for c in every(job) if c.get("ruling") == "test_wrong" and c["test"]["kind"] == "failure" and not c.get("over")}
    count = [f for f in failures if _sign(f) not in aside]
    return count, [{"said": f, "case": aside[_sign(f)]["id"], "by": aside[_sign(f)]["by"], "because": aside[_sign(f)]["because"], "now": "not tested"} for f in failures if _sign(f) in aside]


# ---------------------------------------------------------------------------------------------------------------- reviews

HOW_TO_READ = """You are reading a hardware design that somebody else made, before anybody builds it. You did not design it, and you have not been told
why it is as it is. Everything you may use is in this folder:

- `brief.md`: what the client asked, and what HS tests
- `design/`: the design's own files, whole
- `tested.md`: what HS tested in simulation and what it did not, and the size and place of every part of the 3D model
%(claims_line)s
Read only this folder. Work figures out yourself (a calculator, Python or ngspice is fine); do not change anything. Say plainly when something is wrong, with
file and line and the figures. A finding you cannot point to in the files is no finding. Few real ones are worth more than many small ones.

"""
HOW_TO_ANSWER = """

End with this JSON, and nothing after it:
```json
{"review": "%(key)s", "blocking": N, "summary": "<one or two sentences: could this be built as it is, and what decides it>",%(earlier)s
 "findings": [{"blocking": true, "where": "design/file, line or part", "claim": "<what is wrong, with the figures>", "would_mend": "<the smallest change that would>"}]}
```
"blocking" is true only for what would stop the machine being built, installed, or run safely as the client asked, or makes a stated figure false.
"""
SECOND_LOOK = """This is a second reading. `claims.md` holds what an earlier reader found and what the designer answered to each. First go through every one: look
in the files whether it is really mended, or whether "no fault" is right. The designer's word is not evidence. Then look for what the changes broke, and for what is
still wrong. """


def rounds(job: Path) -> list[dict[str, Any]]:
    rows = [aj.load(p) for p in sorted((job / "reviews").glob("R*/review.json"), key=lambda p: int(p.parent.name[1:]))]
    return [r for r in rows if isinstance(r, dict)]


def _save_round(job: Path, r: dict[str, Any]) -> None:
    aj.save(job / "reviews" / r["id"] / "review.json", r)


def unanswered(job: Path) -> list[dict[str, Any]]:
    return [f for r in rounds(job)[-1:] for f in r.get("findings") or [] if not f.get("answer")]


def _tested(job: Path) -> str:
    """What HS tested, for a reader: results without HS's praise, and the model as figures."""
    result, spec = aj.load(job / aj.RESULT) or {}, aj.load(job / aj.SPEC) or {}
    mark = aj.design_mark(job)
    out = ["# What HS tested of this design", "", "Simulated and calculated only. " + aj.NOTHING_BUILT, ""]
    if not result:
        out += ["The whole suite has not been run.", ""]
    elif result.get("design") != mark:
        out += ["The design has changed since the last whole run, so these results may be out of date.", ""]
    for r in result.get("rules") or []:
        out.append(f"- {r['id']} {r['says']}: **{r.get('result')}**" + (f" in {r['runs']} runs" if r.get("runs") else "") + (f" ({r['why']})" if r.get("why") else ""))
    out += ["", "Fails now:" if result.get("failures") else "No other test fails.", *(f"- {f}" for f in result.get("failures") or []), ""]
    left = [n for n in (result.get("not_tested") or spec.get("not_checked") or []) if n.get("quote")]
    out += ["Not tested:", *(f"- \"{n['quote']}\": {n.get('why', '')}" for n in left), ""] if left else []
    if aside := [c for c in every(job) if c.get("ruling") == "test_wrong" and not c.get("over")]:
        out += ["Tests a second reader set aside or corrected (look at these yourself):", *(f"- {c['what']} ({c['said'][:200]}): {c['because']} ({c['by']})" for c in aside), ""]
    report = result.get("report") or {}
    prices = report.get("prices") or {}
    if prices.get("count"):
        out += ["Prices: " + ", ".join(f"{n} {k.replace('_', ' ')}" for k, n in prices["count"].items() if n), ""]
    if report.get("parts_ntd"):  # a reader added them up to NT$889, and called that blocking; they were 794
        sent = prices.get("delivery")
        out += [f"HS added the parts up: NT${report['parts_ntd']:,}, without delivery" + (f"; {sent['sellers']} sellers ask about NT${sent['ntd']:,} for that" if sent else "") + ". No need to add them again.", ""]
    out += _bodies(job)
    return "\n".join(out)


def _bodies(job: Path, most: int = 160) -> list[str]:
    """The size and place of every part of the 3D model: as ``hs_machine_model`` listed them, or as the fit check that already ran measured them."""
    from . import buildability_gate as gate, run_cache

    rows: list[str] = []
    for step in sorted((job / "design").rglob("*assembly*.step")):
        beside = aj.load(step.with_suffix(".parts.json"))
        parts = [(p.get("name"), p.get("box_mm")) for p in beside.get("parts") or [] if isinstance(p, dict)] if isinstance(beside, dict) and beside.get("model") == step.name else []
        data = run_cache.get_bytes(run_cache.key("step_fit", gate.FIT_SOURCE, run_cache.of_files([step, step.with_suffix(".parts.json")])))
        fit = json.loads(data) if data else {}
        parts = parts or [(p.get("part"), p.get("bbox_mm")) for p in fit.get("parts") or []]
        name = step.relative_to(job).as_posix()
        rows += [f"The 3D model `{name}` is too large for this folder. " + (f"HS measured it: {fit['summary'].get('overlaps')} pairs of parts overlap, {fit['summary'].get('loose')} hang loose"
                 + "".join(f"; in the position \"{n}\", {q.get('overlaps')} and {q.get('loose')}" for n, q in (fit["summary"].get("poses") or {}).items()) + "." if fit.get("summary") else "HS has not measured it as it is now."), ""]
        rows += ["Each part's box in millimetres, x, y, z from low to high; the model's own zero:", ""] if parts else []
        for what, box in parts[:most]:
            rows.append(f"- {what}" + (": " + ", ".join(f"{lo:g} to {hi:g}" for lo, hi in zip(box[:3], box[3:])) if isinstance(box, list) and len(box) == 6 else ""))
        rows += ([f"- and {len(parts) - most} more"] if len(parts) > most else []) + [""]
    return rows


def review(path: Path | str, anyway: bool = False) -> dict[str, Any]:
    """Write the next pack and its question. Refused while a finding of the last reading has no answer, and while the design as it is
    now fails HS's own suite: that reading would be void as soon as the failure is mended (``anyway`` writes it all the same)."""
    from . import agent_job_checks as checks, machine_agent_loop as al, not_finished

    checks.use_cache()
    job = aj.folder(path)
    past = rounds(job)
    if past and past[-1].get("read") is None:
        r = past[-1]
        if r["design"] == aj.design_mark(job):
            return _hand_out(job, r)
        shutil.rmtree(job / "reviews" / r["id"], ignore_errors=True)  # nobody read it, and the design has moved on
        past = past[:-1]
    if left := unanswered(job):
        raise aj.JobError(f"{len(left)} finding(s) have no answer yet: {', '.join(f['id'] for f in left)}. For each: hs-job answer {left[0]['id']} mended \"what changed\", no-fault \"why\", or left-open \"what to do about it\"")
    if not (job / "design/machine.json").is_file():
        raise aj.JobError("there is no design to read yet")
    ran = aj.load(job / aj.RESULT) or {}
    if not anyway and ran.get("design") == aj.design_mark(job) and not ran.get("ok"):
        raise aj.JobError(f"the design fails {len(ran.get('failures') or [])} of HS's tests, and mending that would void the reading. Mend it first, or --anyway: {'; '.join(ran.get('failures') or [])[:300]}")
    n = len(past) + 1
    home = job / "reviews" / f"R{n}"
    pack = home / "pack"
    shutil.rmtree(home, ignore_errors=True)
    pack.mkdir(parents=True)
    shutil.copy2(job / aj.BRIEF, pack / "brief.md")
    for p in sorted((job / "design").rglob("*")):
        if p.is_file() and not p.is_symlink() and not p.name.endswith((".parts.json", ".spec.json")) and p.stat().st_size < (4_000_000 if p.suffix.lower() in (".png", ".jpg", ".pdf") else 400_000) and p.suffix.lower() in (
                ".md", ".json", ".ino", ".h", ".c", ".cpp", ".cir", ".txt", ".csv", ".st", ".py", ".png", ".jpg", ".svg", ".pdf", ".kicad_sch"):
            to = pack / p.relative_to(job)
            to.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(p, to)
    (pack / "tested.md").write_text(_tested(job), encoding="utf-8")
    key = hashlib.sha256(f"{aj.design_mark(job)}R{n}".encode()).hexdigest()[:10]
    claims = [f for r in past for f in r.get("findings") or [] if not f.get("closed")]
    if claims:
        said = ["# What an earlier reader found, and what the designer answered", ""]
        for f in claims:
            said += [f"## {f['id']}{' (blocking)' if f['blocking'] else ''}: {f['where']}", "", f["claim"], "", f"The designer: **{f['answer']['is'].replace('_', ' ')}**. {f['answer']['why']}", ""]
        (pack / "claims.md").write_text("\n".join(said), encoding="utf-8")
    earlier = "\n \"earlier\": [{\"id\": \"" + claims[0]["id"] + "\", \"closed\": true | false, \"why\": \"<what you saw in the files>\"}, ... one for every claim]," if claims else ""
    prompt = HOW_TO_READ % {"claims_line": "- `claims.md`: what an earlier reader found and the designer's answers\n" if claims else ""} + (SECOND_LOOK if claims else "") + al.REVIEW_QUESTION + not_finished.for_the_reader(job, job / "design/machine.json") + HOW_TO_ANSWER % {"key": key, "earlier": earlier}
    (home / "prompt.md").write_text(prompt, encoding="utf-8")
    r = {"id": f"R{n}", "key": key, "design": aj.design_mark(job), "made": _now(), "read": None, "looks_at": [f["id"] for f in claims]}
    _save_round(job, r)
    aj.note(job, f"review {r['id']}", 0.0)
    return _hand_out(job, r)


def _hand_out(job: Path, r: dict[str, Any]) -> dict[str, Any]:
    home = job / "reviews" / r["id"]
    current = (aj.load(job / aj.RESULT) or {}).get("design") == r["design"]
    return {"review": r["id"], "pack": str(home / "pack"), "prompt": str(home / "prompt.md"), "files": sum(1 for p in (home / "pack").rglob("*") if p.is_file()),
            **({} if current else {"note": "the whole suite has not run on the design as it is now; the reader is told so. hs-job run first is better"}),
            "next": f"Give a fresh sub-agent this and no more: \"Read {home / 'prompt.md'} and do what it says. The folder it speaks of is {home / 'pack'}.\" Save its whole answer, then: hs-job reading ANSWER.md --by \"who read it\". Without sub-agents, have HS ask: hs-job review --ask"}


def _numbered(text: str) -> list[dict[str, Any]]:
    """Findings from an answer that has no JSON: its numbered paragraphs, those before "Polish" as blocking."""
    from .machine_agent_loop import blocking_count

    left = blocking_count(text)
    if left is None:
        raise aj.JobError("the answer has neither the JSON asked for nor a line 'Blocking: N'; it is no reading")
    head = re.split(r"(?im)^\W*polish\W*$", text, maxsplit=1)
    rows = []
    for part, blocks in ((head[0], True), (head[1] if len(head) > 1 else "", False)):
        for m in re.finditer(r"(?ms)^\s*(?:\*\*)?(\d{1,2})[.)]\s+(.*?)(?=^\s*(?:\*\*)?\d{1,2}[.)]\s|\Z)", part):
            rows.append({"blocking": blocks, "where": "", "claim": " ".join(m.group(2).split())[:1500], "would_mend": ""})
    if left and not any(r["blocking"] for r in rows):
        rows.append({"blocking": True, "where": "", "claim": f"The reader counts {left} blocking; its words: " + " ".join(text.split())[:1500], "would_mend": ""})
    return rows


def reading(path: Path | str, answer: str, by: str, asked_by_hs: bool = False) -> dict[str, Any]:
    """Take a reader's answer to the open pack: its findings become a list the designer answers one by one."""
    from . import not_finished

    job = aj.folder(path)
    past = rounds(job)
    if not past or past[-1].get("read"):
        raise aj.JobError("no pack is waiting for a reading; write one with hs-job review")
    r, by = past[-1], " ".join(by.split())
    if len(by) < 3 or _claims_design(by):
        raise aj.JobError("say who read it (--by); it must be somebody who did not design this")
    if r["design"] != aj.design_mark(job):
        kept = job / "reviews" / r["id"] / "reading-of-the-design-before.md"  # a reading takes minutes: what it found is worth having, though it closes nothing
        kept.write_text(answer if isinstance(answer, str) else json.dumps(answer, indent=1, ensure_ascii=False), encoding="utf-8")
        raise aj.JobError(f"design/ changed while it was being read, so the reading is of another design and does not count. What it found is kept in {kept}. Mend what is still true, then write a new pack with hs-job review "
                          "(and leave design/ alone while it is read)")
    try:
        got = answer_json(answer)
        found = got.get("findings")
        if got.get("review") != r["key"]:
            raise aj.JobError(f"the answer is not for this pack: its \"review\" must be {r['key']}")
        if not isinstance(found, list):
            raise aj.JobError("the answer's JSON has no \"findings\" list")
        closed = {str(c.get("id")): c for c in got.get("earlier") or [] if isinstance(c, dict)}
        if missing := [i for i in r["looks_at"] if i not in closed]:
            raise aj.JobError(f"the reader did not go through {', '.join(missing)}; its JSON needs a row in \"earlier\" for each")
        summary = str(got.get("summary") or "")
    except aj.JobError as exc:
        if "no JSON object" not in str(exc) or r["looks_at"]:
            raise
        found, closed, summary = _numbered(answer), {}, ""
    rows = []
    for i, f in enumerate(f for f in found if isinstance(f, dict) and str(f.get("claim") or "").strip()):
        rows.append({"id": f"{r['id']}-{i + 1}", "blocking": f.get("blocking") is True, "where": str(f.get("where") or ""), "claim": str(f["claim"]).strip(), "would_mend": str(f.get("would_mend") or "")})
    for old in past[:-1]:
        for f in old.get("findings") or []:
            if c := closed.get(f["id"]):
                f["closed"] = c.get("closed") is True
                f["looked_at"] = {"in": r["id"], "by": by, "why": str(c.get("why") or "")}
                if not f["closed"]:  # it stands: the designer has to answer it again
                    rows.append({"id": f"{r['id']}-{len(rows) + 1}", "blocking": f["blocking"], "where": f["where"], "claim": f"{f['claim']} (still open from {f['id']}: {c.get('why') or ''})", "would_mend": f.get("would_mend", "")})
                    f["closed"], f["carried_to"] = True, rows[-1]["id"]
        _save_round(job, old)
    r |= {"read": _now(), "by": by, "asked_by_hs": asked_by_hs, "summary": summary, "findings": rows, "parts": not_finished.told(job, job / "design/machine.json", answer if isinstance(answer, str) else "")}
    (job / "reviews" / r["id"] / "reading.md").write_text(answer if isinstance(answer, str) else json.dumps(answer, indent=1), encoding="utf-8")
    _save_round(job, r)
    aj.note(job, f"reading {r['id']}", 0.0, by=by, blocking=sum(f["blocking"] for f in rows), findings=len(rows))
    return {"review": r["id"], "by": by, "summary": summary, "blocking": sum(f["blocking"] for f in rows), "findings": rows,
            "next": "answer each: hs-job answer ID mended \"what changed\" | no-fault \"why\"; then hs-job run, and hs-job review for the second reading" if rows else "nothing found; hs-job keep"}


def answer(path: Path | str, finding: str, how: str, why: str) -> dict[str, Any]:
    """The designer's answer to one finding. "mended" is not taken while nothing under design/ has changed since the reading."""
    job = aj.folder(path)
    how, why = how.strip().lower().replace("-", "_").replace(" ", "_"), " ".join(why.split())
    if how not in ("mended", "no_fault", "left_open"):
        raise aj.JobError("the answer is mended, no-fault, or left-open (true, and not mended: it goes with the design as an open point)")
    if len(why) < 15:
        raise aj.JobError("say what changed, or why it is no fault, in a sentence; the next reader checks it")
    past = rounds(job)
    if len(past) > 1 and past[-1].get("read") is None:  # an answer put right after the next pack was written: nobody has read that pack, so it is written again
        shutil.rmtree(job / "reviews" / past.pop()["id"], ignore_errors=True)
    r = past[-1] if past else {}
    f = next((f for f in r.get("findings") or [] if f["id"].lower() == finding.strip().lower()), None)
    if f is None:
        raise aj.JobError(f"no finding {finding} in the last reading; it has {', '.join(f['id'] for f in r.get('findings') or []) or 'none'}")
    if how == "mended" and aj.design_mark(job) == r["design"]:
        raise aj.JobError("nothing under design/ has changed since this was read, so nothing is mended yet")
    f["answer"] = {"is": how, "why": why, "on": _now()}
    _save_round(job, r)
    return {"finding": f["id"], "answer": how, "left": [x["id"] for x in unanswered(job)]}


def review_state(job: Path, mark: str) -> dict[str, Any]:
    """Whether a reader has gone through the design as it is now and nothing that blocks is open."""
    read = [r for r in rounds(job) if r.get("read")]
    if not read:
        return {"done": False, "readings": 0, "why": "nobody who did not design it has read it"}
    last = read[-1]
    open_ = [f for f in last["findings"] if f["blocking"] and not (f.get("closed"))]
    base = {"readings": len(read), "by": last["by"], "found": sum(len(r["findings"]) for r in read), "open_blocking": [f["id"] for f in open_],
            "smaller": [f["id"] for f in last["findings"] if not f["blocking"] and not f.get("closed") and (f.get("answer") or {}).get("is") != "no_fault"]}
    if open_:
        return {**base, "done": False, "why": f"{len(open_)} blocking finding(s) are not closed by a reader: {', '.join(f['id'] for f in open_)}"}
    if last["design"] != mark:
        return {**base, "done": False, "why": f"the design changed after its last reading ({last['id']})"}
    return {**base, "done": True, "why": ""}


def _reason(said: str) -> str:
    """A browser or runner's complaint without its noise, and without an account's address."""
    kept = [line.strip() for line in said.splitlines() if line.strip() and not re.search(r"trace-deprecation|url\.parse|DeprecationWarning|CVEs", line)]
    told = next((line for line in kept if re.search(r"quota|cap reached|signed in|not available|unknown|refus|timed? ?out", line, re.I)), (kept or ["no reason given"])[-1])
    return re.sub(r"\S+@\S+", "(an account)", told)[:160]


def ask(prompt: str, model: str = BEST, files: Path | None = None) -> tuple[str, str]:
    """Let HS have it read: (the answer, who gave it), or a JobError. ``best`` begins with a fresh Claude on the owner's plan, where the owner has
    turned that on, then Opus and Neon: seven fresh Claudes brought 40 findings on one design, all accepted, and Neon two that were wrong (2026-12-24)."""
    from . import builds, claude_designer

    if model not in (BEST, "claude"):
        return _ask_one(prompt, model, files), f"Claude {model.capitalize()}" if model.startswith(("opus", "sonnet")) else f"Gemini {model.capitalize()}"
    said = []
    if claude_designer.ready():
        with tempfile.TemporaryDirectory(prefix="hs-reader-") as tmp:
            view = Path(tmp) / "view"
            shutil.copytree(files, view) if files is not None else view.mkdir()
            text = claude_designer.reader()(view, prompt)
        if "{" in text and not text.startswith("Not read:"):
            return text, builds.FRESH_CLAUDE
        said.append(_reason(text))
    else:
        said.append("Claude is not turned on as a lane of HS (the switch is in the app, under the designers), or HS cannot be sure that it only draws on the plan")
    for other in ("opus", "neon") if model == BEST else ():
        try:
            return ask(prompt, other, files)
        except aj.JobError as exc:
            said.append(str(exc))
    raise aj.JobError("nobody read it: " + "; ".join(said) + ". Give the file to a fresh sub-agent of your own instead")


def _ask_one(prompt: str, model: str, files: Path | None = None, wait_s: float = 2700.0) -> str:
    """One model, one account after another: its answer or a JobError, never a made-up reading. ``opus`` goes through the
    agy runner, on a copy of what it may read; the others through the owner's signed-in browser, which takes about 20 calls an hour."""
    from . import allowance, build_flow, machine_agent_loop as al, salvage_judge

    if model.startswith(("opus", "sonnet")):
        with tempfile.TemporaryDirectory(prefix="hs-reader-") as tmp:
            view = Path(tmp) / "view"
            shutil.copytree(files, view) if files is not None else view.mkdir()
            for name, account in ((model, "a"), (f"{model}46", "b")):
                text = al.agy_judge(name, account, most_chars=al.JUDGE_ANSWER_CHARS)(view, prompt)
                if "{" in text:
                    break
        if not text.strip() or "{" not in text:
            raise aj.JobError(f"{model} gave no answer: {_reason(text)}. Give the file to a fresh sub-agent instead")
        return text
    end, left, gone = time.time() + wait_s, list(allowance.accounts()), []
    while True:
        said = []
        for account in left:
            try:
                last = account in allowance.LAST
                if files is None:
                    return str(salvage_judge.gemini_ask(model, account, **({"timeout_s": allowance.LAST_MOST_S, "most_s": allowance.LAST_MOST_S} if last else {}))(prompt)["text"])
                if last and not build_flow.awake(account):
                    said.append(f"{account}: nothing came back within a minute")
                    continue
                text = al.browser_judge(model, account)(files, prompt)
                if not text.startswith("Not read:"):
                    return text
                said.append(text)
            except Exception as exc:  # noqa: BLE001 - a model that does not answer is no ruling
                said.append(str(exc))
        slots = [re.search(r"next slot in about (\d+) min", t) for t in said]
        gone += [t for t, m in zip(said, slots) if not m]
        left = [a for a, m in zip(left, slots) if m]  # only one that is merely at its hourly limit is worth asking again
        free = [int(m.group(1)) for m in slots if m]
        pause = 60.0 * (min(free) + 0.5) if free else 0.0
        if not free or time.time() + pause > end:
            raise aj.JobError(f"{model} did not answer: " + "; ".join(_reason(t) for t in dict.fromkeys([*gone, *said])) + ". Give the file to a fresh sub-agent instead, or try --ask opus")
        time.sleep(pause)
