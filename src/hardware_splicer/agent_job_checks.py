"""Quick answers about a job's design, and the whole suite.

``check`` runs one part of the job's own ``acceptance.py`` (or one rule in the simulator) and says for each thing wrong: where it
is, how far off, and what would pass. A quick check is information. ``run`` is the whole suite, the only thing that counts; the
slow steps under both are kept by content (``run_cache``), so a step is done again only when something it reads has changed.
"""
from __future__ import annotations

import importlib.util
import json
import os
import re
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

from . import agent_job as aj, loads_and_supplies, run_cache, splice_lines
from .suite_failure import failure, row

WHAT = {"files": "the files asked for are there and can be read", "parts": "parts, prices and salvage; the parts alone, without delivery, are within the budget", "power": "the supply, runtime, what each rail carries, and the volts each input stands",
        "heat": "the heat estimate", "wiring": "each signal has a pin, a part and a use in the sketch, and no pin carries a load", "firmware": "the sketch is what ships and compiles",
        "fit": "size, weight, clashes and loose parts, in every position", "hinge": "the hinge", "board": "circuit boards", "form": "size and shape beside real products", "model": "the 3D model shows the machine, and there is room at its sockets and buttons",
        "guide": "the build papers and machine.json give the same measurements, pins and sums", "buying": "the last look before money is spent: risks nobody tried, each bought part beside its page, screws, glue, steps"}
QUICK = tuple(WHAT)
AT = {"files": "design/", "parts": "design/machine.json bom", "power": "design/machine.json power_budget", "heat": "design/machine.json thermal", "fit": "design/cad/assembly.step", "hinge": "design/machine.json hinge",
      "board": "design/electrical", "form": "design/machine.json", "model": "design/cad/assembly.step", "wiring": "design/machine.json function.behaviour", "firmware": "design/firmware", "guide": "design/assembly.md, test_procedure.md", "buying": "design/"}
_RULE = re.compile(r"r\d+\w*")
PACKAGE = Path(__file__).resolve().parent  # a run in a process of its own imports the HS this one does


def use_cache() -> None:
    if run_cache.folder() is None:
        os.environ[run_cache.ENV] = str(run_cache.default_folder())


def _suite(job: Path) -> Any:
    spec = importlib.util.spec_from_file_location(f"hs_job_suite_{abs(hash(str(job)))}", job / "acceptance.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    if "only" not in module.run.__code__.co_varnames:
        raise aj.JobError("this job's acceptance.py is from an older HS and has no quick checks; write it again: hs-job refresh")
    return module


def rails(bom: list[Any]) -> tuple[list[Any], list[dict[str, Any]]]:
    """What each supply rail carries against what feeds it, from ``draws`` and ``feeds`` on the parts' lines: (failures, rows)."""
    draws: dict[str, list[tuple[str, float]]] = {}
    feeds: dict[str, list[tuple[str, float]]] = {}
    bad: list[Any] = []
    for line in bom:
        if not isinstance(line, dict):
            continue
        name, qty = str(line.get("part_number") or line.get("item") or "?"), float(line.get("qty") or 1)
        for key, into in (("draws", draws), ("feeds", feeds)):
            for one in line[key] if isinstance(line.get(key), list) else [line[key]] if line.get(key) else []:
                amps = one.get("a") if isinstance(one, dict) else None
                if not isinstance(amps, (int, float)) or isinstance(amps, bool) or amps < 0 or not one.get("rail"):
                    bad.append(failure(f"power: {name}.{key}: give the rail and the amps, {{\"rail\": \"5V\", \"a\": 0.2, \"basis\": \"data sheet\"}}", at=f"design/machine.json bom {name}"))
                    continue
                into.setdefault(str(one["rail"]), []).append((name, amps * (qty if key == "draws" else 1)))
    rows = []
    for rail, users in sorted(draws.items()):
        load, give = sum(a for _, a in users), sum(a for _, a in feeds.get(rail, []))
        most = max(users, key=lambda u: u[1])
        rows.append({"rail": rail, "draws_a": round(load, 3), "feeds_a": round(give, 3) if rail in feeds else None, "most": f"{most[0]} {most[1]:g} A"})
        if rail not in feeds:
            bad.append(failure(f"power: the parts draw {load:.2f} A from {rail} and no part says it feeds {rail}", at="design/machine.json bom", passes=f"the part that makes {rail} has \"feeds\": {{\"rail\": \"{rail}\", \"a\": ...}}"))
        elif load > give:
            bad.append(failure(f"power: {rail}: the parts draw {load:.2f} A, its supply gives {give:.2f} A; most of it is {most[0]} ({most[1]:g} A)", at="design/machine.json bom, draws and feeds", off=f"{load - give:.2f} A too much",
                               passes=f"the draws add up to {give:g} A or less"))
    return bad, rows


_PIN_CALL = re.compile(r"\b(pinMode|digitalWrite|digitalRead|analogRead|analogWrite|tone|noTone|pulseIn|shiftOut|attachInterrupt|digitalPinToInterrupt|attach)\s*\(\s*([^,()]+)")


def sketch_pins(sketch: Path) -> tuple[set[str], bool]:
    """(the pins the sketch names, as Arduino numbers; whether every use could be read)."""
    from . import firmware_compile as fc

    home, code, macros = sketch.parent if sketch.is_file() else sketch, "", {}
    for p in sorted(home.rglob("*")):
        if p.suffix.lower() in (".ino", ".h", ".hpp", ".cpp", ".c"):
            code += fc._bare(p.read_text(encoding="utf-8", errors="replace"))[0] + "\n"
    macros = {m.group(1): m.group(2).strip() for m in re.finditer(r"(?m)^[ \t]*#[ \t]*define[ \t]+(\w+)[ \t]+(\S[^\n]*)$", code)}
    known, pins, sure = fc._constants(code, macros), set(), True
    for m in re.finditer(r"\b(?:const|constexpr)\s+[\w ]+?\b(\w+)\s*=\s*(A\d+)\s*;", code):
        known[m.group(1)] = m.group(2)
    for m in _PIN_CALL.finditer(code):
        arg = m.group(2).strip()
        arg = macros.get(arg, arg)
        if re.fullmatch(r"A?\d+", arg):
            pins.add(arg)
        elif arg in known:
            pins.add(str(known[arg]))
        else:
            sure = False
    if re.search(r"\b(?:PORT|DDR|PIN)[A-L]\b", code):
        sure = False
    return pins, sure


def _asked(rows: list[dict[str, Any]]) -> list[str]:
    return [f"not tested: {r['quote']} {r['why']}" for r in rows]


def wiring(job: Path, mj: dict[str, Any], bom: list[Any]) -> tuple[list[Any], list[str]]:
    """The declared world, checked without running it, and against the pins the sketch uses: (failures, what could not be told)."""
    from . import behaviour_checks as bc, firmware_sim, signal_match

    spec = aj.load(job / aj.SPEC) or {}
    if spec.get("class") != bc.CLASS:
        bare, asks = loads_and_supplies.for_acceptance(job, mj, bom, only=("pins",))
        return bare, ["no rules, so no signals to bind", *_asked(asks)]
    at = "design/machine.json "
    resolved, open_, _ = bc.resolve(spec, mj)
    fails: list[Any] = [failure(w, at=at + w.split(":")[0]) for w in open_]
    hw = None
    if not open_:
        hw, found = bc.hardware(resolved, mj, bom)
        fails += [failure(w, at=at + w.split(": ")[0]) for w in found]
    fails += [failure(w, at=at + w.split(": ")[0]) for w in [*bc.unsourced(spec, mj, bom), *signal_match.check(spec, mj, bom, job / "design")["failures"]]] + [failure(w, at=at + "bom") for w in [*bc.undriven(bom), *bc.bare_chips(job / "design", bom)]]
    bare, asks = loads_and_supplies.for_acceptance(job, mj, bom, fails, only=("pins",))
    fails += bare
    unsure = _asked(asks)
    bound = (((mj.get("function") or {}).get("behaviour") or {}).get("signals") or {}) if isinstance(mj.get("function"), dict) else {}
    c = mj.get("controller") if isinstance(mj.get("controller"), dict) else {}
    sketch = job / "design" / str(c.get("sketch") or "-")
    if hw is not None and sketch.exists() and c.get("fqbn"):
        pins, sure = sketch_pins(sketch)
        port = lambda p: firmware_sim.arduino_port(c["fqbn"], int(p) if str(p).isdigit() else p) or str(p)  # noqa: E731
        used = {port(p): p for p in pins}
        here: dict[str, tuple[str, Any]] = {}
        for name, b in bound.items():
            for p in [b.get("pin"), *(s.get("pin") for s in b.get("sensors") or [] if isinstance(s, dict))] if isinstance(b, dict) else []:
                if isinstance(p, (int, str)) and p != "":
                    here[port(p)] = (name, p)
        if sure:
            fails += [failure(f"wiring: {name} is on pin {p} in machine.json, and the sketch never uses pin {p}", at=f"{at}function.behaviour.signals.{name}.pin, or {sketch.relative_to(job).as_posix()}",
                              passes="the pin in machine.json is the pin in the sketch") for q, (name, p) in sorted(here.items()) if q not in used]
        else:
            unsure.append("the sketch reaches some pins through an array or a register, so HS cannot tell every pin it uses")
        if loose := sorted((str(p) for q, p in used.items() if q not in here), key=lambda p: p.zfill(3)):
            unsure.append(f"the sketch uses pin{'s' if len(loose) > 1 else ''} {', '.join(loose)} and machine.json does not say what is on {'them' if len(loose) > 1 else 'it'}: HS tries nothing there")
    return fails, unsure


def firmware(job: Path, mj: dict[str, Any]) -> tuple[list[Any], dict[str, Any]]:
    from . import firmware_compile as fc

    boards = mj.get("controllers") if isinstance(mj.get("controllers"), dict) and mj["controllers"] else {"": mj.get("controller")} if mj.get("controller") else {}
    if not boards:
        return ([failure("controller: machine.json names no controller and sketch", at="design/machine.json controller")] if (aj.load(job / aj.SPEC) or {}).get("class") else []), {}
    fails, seen = [], {}
    for name, c in boards.items():
        where = f"controllers.{name}" if name else "controller"
        sketch = job / "design" / str((c or {}).get("sketch") or "-") if isinstance(c, dict) else None
        if sketch is None or not sketch.exists():
            fails.append(failure(f"{where}.sketch: {(c or {}).get('sketch') if isinstance(c, dict) else None!r} is not a file under design/", at=f"design/machine.json {where}.sketch"))
            continue
        at = sketch.relative_to(job).as_posix()
        fails += [failure(w, at=at) for w in fc.stale(sketch, job / "design")]
        key = run_cache.key("compile", ("firmware_compile.py",), str(fc.cli_path()), c.get("fqbn"), run_cache.of_files((sketch.parent if sketch.is_file() else sketch).rglob("*"), sketch.parent))
        got = run_cache.through(key, lambda s=sketch, f=c.get("fqbn"): fc.compile_sketch(s, str(f)), lambda g: bool(g.get("ok")))
        if got.get("cannot_compile_here"):
            seen.setdefault("cannot", []).append(f"not tested: {at} {got['problems'][0]}")
        elif got.get("ok"):
            seen[name or "controller"] = {k: v for k, v in got.items() if k.startswith(("flash", "ram"))}
        else:
            fails += [failure(f"firmware: {p}", at=at, passes="it compiles") for p in list(dict.fromkeys([*(got.get("problems") or ["it does not compile"]), *(got.get("errors") or [])[1:5]]))]
    return fails, seen


def _prices(job: Path, bom: list[Any]) -> dict[str, Any]:
    from . import price_evidence

    got = price_evidence.check(job, bom)
    return {"found at a shop": got["count"][price_evidence.FOUND], "estimates": got["count"][price_evidence.ESTIMATE], "link not opened yet": [r["part"] for r in got["lines"] if r["state"] == price_evidence.NOT_CHECKED]}


def rule_row(job: Path, rule: dict[str, Any], failed: list[str], runs: list[dict[str, Any]], mj: dict[str, Any]) -> dict[str, Any]:
    from . import rule_timeline

    first = next((r for r in runs if r["wrong"]), None)
    return {"check": rule["id"], "wrong": f"{rule['says']}: {failed[0]}" if failed else rule["says"], "where": rule_timeline.where(rule, mj), **({"off_by": off} if first and (off := rule_timeline.off_by(first)) else {}),
            "passes_when": rule["says"], "quote": rule.get("quote", "")}


def check(path: Path | str, what: list[str] | None = None) -> dict[str, Any]:
    """Quick answers. ``what``: names from ``WHAT`` and rule numbers; nothing means every part that is not a rule. Never a verdict."""
    use_cache()
    job = aj.folder(path)
    asked = [w.strip().lower() for w in what or [] if w.strip()] or list(QUICK)
    moments = "rules" not in asked  # of a rule that passes, only when it was asked for by its number
    if "rules" in asked:
        asked = [w for w in asked if w != "rules"] + [r["id"] for r in (aj.load(job / aj.SPEC) or {}).get("rules") or []]
    unknown = [w for w in asked if w not in WHAT and not _RULE.fullmatch(w)]
    if unknown:
        raise aj.JobError(f"no check named {', '.join(unknown)}; there are {', '.join(WHAT)}, rules, and one rule by its number (r1)")
    began = time.time()
    mj, spec = aj.machine(job), aj.load(job / aj.SPEC) or {}
    bom = aj.bom_of(mj)
    fails: list[dict[str, Any]] = []
    fine: list[str] = []
    unsure: list[str] = []
    out: dict[str, Any] = {"job": str(job), "times": {}}
    if not mj and set(asked) - {"files"}:
        asked = ["files"]
        unsure.append("the rest waits for a design/machine.json that can be read; job folder has machine.example.json to start from")
    suite = _suite(job) if set(asked) & set(WHAT) - {"wiring", "firmware", "guide", "buying"} else None

    def one(name: str) -> dict[str, Any]:
        start = time.time()
        got = {"found": [], "skip": "", "unsure": [], "out": {}} | _one(job, spec, mj, bom, suite, name, moments)
        return {**got, "seconds": round(time.time() - start, 2)}

    names = list(dict.fromkeys(asked))
    parts = [n for n in names if n in WHAT]
    with ThreadPoolExecutor(max_workers=3) as pool:  # each slow step is a program of its own; a rule's runs take every core by themselves
        done = dict(zip(parts, pool.map(one, parts)))
    for name in names:
        got = done.get(name) or one(name)
        fails += got["found"]
        unsure += got["unsure"]
        for k, v in got["out"].items():
            out[k] = {**out[k], **v} if k == "rules" and k in out else v
        if not got["found"] and not got["skip"]:
            fine.append(name)
        elif got["skip"] and not got["found"] and (what or not got["skip"].startswith("not asked")):
            unsure.append(f"{name}: {got['skip']}")
        out["times"][name] = got["seconds"]
    out |= {"wrong": fails, "fine": fine, "not_told": unsure, "seconds": round(time.time() - began, 2), "note": "a quick check is information, not a pass; hs-job run decides"}
    aj.note(job, "check " + " ".join(what or ["all"]), out["seconds"], wrong=len(fails), fine=len(fine))
    return out


def _one(job: Path, spec: dict[str, Any], mj: dict[str, Any], bom: list[Any], suite: Any, name: str, moments: bool) -> dict[str, Any]:
    """One check: what is wrong (``found``), why it says nothing (``skip``), what it could not tell (``unsure``), what it measured (``out``)."""
    out: dict[str, Any] = {}
    unsure: list[str] = []
    if name not in WHAT:
        found, more = _rule(job, spec, mj, bom, name, moments)
        return {"found": found, "out": {"rules": {name: more}}, "skip": f"not tested: {more.get('why')}" if more["result"] == "not tested" else ""}
    if name == "wiring":
        got, unsure = wiring(job, mj, bom)
        return {"found": [row(f, name, AT[name]) for f in got], "unsure": unsure}
    if name == "guide":
        from . import guide_check

        got, unsure = guide_check.check(job / "design", mj, bom)
        return {"found": [row(f, name, AT[name]) for f in got], "unsure": unsure, "skip": "" if (job / "design/assembly.md").is_file() or (job / "design/test_procedure.md").is_file() else "there are no build papers yet"}
    if name == "buying":
        from . import before_buying

        last = before_buying.check(job / "design", ask=False)
        unread = [f"{len(last['not_read'])} shop pages are not read: hs-job before-buying opens them"] if last["not_read"] else []
        return {"found": last["wrong"], "unsure": [f"nobody has tried: {r}" for r in last["risks"]] + last["look"] + unread, "skip": last.get("why") or ""}
    if name == "firmware":
        got, sizes = firmware(job, mj)
        cannot = sizes.pop("cannot", [])
        return {"found": [row(f, name, AT[name]) for f in got], "out": {"memory": sizes} if sizes else {}, "unsure": cannot, "skip": "" if sizes or got else "it was not compiled" if cannot else "there is no firmware"}
    got = suite.run(job / "design", only={name})
    found, report, domains = [row(f, name, AT[name]) for f in got["failures"]], got["report"], suite.SPEC["domains"]
    if name == "power":
        more, carried = rails(bom)
        volts, asks = loads_and_supplies.for_acceptance(job, mj, bom, only=("supplies",))
        have = {r["wrong"] for r in found}  # a job made before HS had this check runs it from here
        found += [row(f, name, AT[name]) for f in [*more, *(f for f in volts if str(f) not in have)]]
        unsure += _asked(asks)
        if carried:
            out["rails"] = carried
        elif bom:
            unsure.append("what each rail carries: no part says what it draws or feeds (hs-job help power)")
        out["power"] = {k: report[k] for k in ("power_sim", "battery_runtime_h", "load_w") if report.get(k) is not None}
    elif name == "parts" and bom:
        unsure += [f"{n['part']}: {n['what']}. {n['why']}" + (f" Find out: {n['find_out'][0]}" if n["find_out"] else "") for n in report.get("splices") or []]
        out["parts"] = {"total_ntd": report.get("parts_ntd"), "lines": len(bom), "prices": _prices(job, bom)}
    elif name == "fit" and report.get("mechanical"):
        seen = report["mechanical"]
        out["size"] = {"dims_mm": seen["dims_mm"], "mass_g": seen["mass_g"], "models": [{k: a.get(k) for k in ("step", "parts", "overlaps", "loose", "size_mm")} for a in seen.get("cad") or []]}
    elif name == "model":
        unsure = [f"model: {u}" for u in (report.get("model") or {}).get("unsure") or []]
    skip = ""
    if {"hinge": "clamshell_hinge", "heat": "thermal", "fit": "mcad_enclosure"}.get(name, domains[0] if domains else "") not in domains:
        skip = "not asked for in this job"
    elif name == "form" and not suite.SPEC.get("form"):
        skip = "HS has no products of this kind to compare with"
    elif name == "board" and not next((job / "design").rglob("*.kicad_pcb"), None):
        skip = "the design has no circuit board"
    return {"found": found, "out": out, "unsure": unsure, "skip": skip}


def _rule(job: Path, spec: dict[str, Any], mj: dict[str, Any], bom: list[Any], rule_id: str, moments: bool) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    from . import behaviour_checks as bc, rule_timeline

    rule = next((r for r in spec.get("rules") or [] if r["id"] == rule_id), None)
    if rule is None or spec.get("class") != bc.CLASS:
        raise aj.JobError(f"there is no rule {rule_id}; this job has {', '.join(r['id'] for r in spec.get('rules') or []) or 'none'}")
    fails, report, runs = rule_timeline.runs_of(spec, job / "design", mj, bom, rule_id)
    mine = next((r for r in report.get("rules") or [] if r["id"] == rule_id), None)
    if mine is None:  # it never ran: the wiring or the sketch is what is wrong
        return [row(f, rule_id, AT["wiring"]) for f in fails], {"says": rule["says"], "result": "did not run", "why": "; ".join(map(str, fails))[:300]}
    said = {**rule, "says": mine["says"]}
    more = {"says": mine["says"], "quote": rule.get("quote", ""), "result": mine["result"], "runs": mine["runs"], **({"why": mine["why"]} if mine.get("why") else {})}
    show = [r for r in runs if r["wrong"]][:2] or (runs[:1] if moments else [])
    more["moments"] = ["\n".join(rule_timeline.lines(r)) for r in show]
    other = [f for f in fails if not str(f).startswith(f"behaviour {rule_id} ")]
    return ([rule_row(job, said, mine["failed"], runs, mj)] if mine["failed"] else []) + [row(f, rule_id, AT["wiring"]) for f in other], more


# --------------------------------------------------------------------------------------------------------- the whole suite

def group(said: str) -> str:
    """Which quick check a failure of the suite belongs to."""
    head = said.lower()
    if m := re.match(r"behaviour (r\d+\w*) ", said):
        return m.group(1)
    for start, name in (("kit:", "files"), ("machine.json", "files"), ("bom", "parts"), ("price:", "parts"), ("surge:", "parts"), ("power", "power"), ("ngspice", "power"), ("thermal", "heat"), ("enclosure", "fit"), ("hinge", "hinge"),
                        ("ecad", "board"), ("function", "wiring"), ("controller", "firmware"), ("form", "form"), ("model:", "model"),
                        ("risks:", "buying"), ("bought part:", "buying"), ("screws:", "buying"), ("glue:", "buying"), ("steps:", "buying")):
        if head.startswith(start):
            return name
    return "fit" if "step_fit" in head or "overlapping" in head or "loose/floating" in head else "parts"


def run(path: Path | str, *, colab: bool = False) -> dict[str, Any]:
    """The whole suite on the design as it is now, written to ``result.json`` with the mark of the design it was run on."""
    from . import agent_job_rulings as rulings, before_buying, machine_agent_loop as al, price_clerk

    use_cache()
    job = aj.folder(path)
    lock = job / ".hs-running.json"
    began = time.time()
    aj.save(lock, {"pid": os.getpid(), "since": began})
    try:
        bought = price_clerk.says(price_clerk.settle(job, job / "design")).strip()  # what it puts in is part of the design that is tested
        mark, tests = aj.design_mark(job), aj.tests_mark(job)
        al.ask_shops(job, job / "design")
        before = _kept_files()
        env = dict(os.environ)
        if colab:
            os.environ["HARDWARE_SPLICER_SUITE_COMMAND"] = f"{sys.executable} {al.REPO / 'scripts/colab_suite.py'} run"
        try:
            verdict = al.run_suite(job, job / "design", timeout_s=3600)
        finally:
            os.environ.clear()
            os.environ.update(env)
        failures = [f for f in verdict.get("failures") or [] if not f.startswith("the acceptance suite exited with code") or len(verdict["failures"]) == 1]
        last = before_buying.check(job / "design")
        mj = aj.machine(job)
        burns, asks = loads_and_supplies.for_acceptance(job, mj, aj.bom_of(mj), failures)
        failures += [f for f in burns if f not in failures] + [r["wrong"] for r in last["wrong"]]
        failures, set_aside = rulings.sift(job, failures)
        report = verdict.get("report") or {}
        fn = report.get("function") or {}
        out = {"schema": aj.SCHEMA, "risks": last["risks"], "at": time.strftime("%Y-%m-%d %H:%M:%S"), "seconds": round(time.time() - began, 1), "ok": not failures and (bool(verdict.get("ok")) or bool(set_aside)), "design": mark, "tests": tests,
               "failures": failures, "set_aside": set_aside, "rules": [{k: r.get(k) for k in ("id", "says", "quote", "result", "runs", "why") if r.get(k) is not None} for r in fn.get("rules") or []],
               "not_tested": [*(fn.get("not_checked") or []), *splice_lines.not_shown(report.get("splices")), *asks], "simulated_runs": fn.get("runs"), "new_steps": None if colab else _kept_files() - before, "where": "Colab" if colab else "here", **({"prices_put_in": bought} if bought else {}), "report": report}
        aj.save(job / aj.RESULT, out)
        aj.note(job, "run", out["seconds"], ok=out["ok"], wrong=len(failures), new_steps=out["new_steps"])
        run_cache.trim()
        return {**{k: v for k, v in out.items() if k != "report"}, "standing": aj.standing(job)}
    finally:
        lock.unlink(missing_ok=True)


def _kept_files() -> int:
    root = run_cache.folder()
    return sum(1 for _ in root.glob("??/*")) if root and root.is_dir() else 0


def running(job: Path) -> dict[str, Any] | None:
    """The full run under way in this folder, if its process still lives."""
    lock = aj.load(job / ".hs-running.json")
    if not lock:
        return None
    try:
        os.kill(int(lock["pid"]), 0)
    except (OSError, KeyError, ValueError):
        return None
    return {"seconds_so_far": round(time.time() - float(lock.get("since") or 0), 1)}


def start(path: Path | str, wait_s: float = 45.0, colab: bool = False) -> dict[str, Any]:
    """``run`` in a process of its own, for a caller that must not wait: the result if it is there within ``wait_s``, else that it runs."""
    use_cache()
    job = aj.folder(path)
    if running(job) is None:
        with (job / ".hs-run.log").open("w", encoding="utf-8") as fh:
            subprocess.Popen([sys.executable, "-m", "hardware_splicer.agent_job_cli", "run", "--job", str(job), "--json", *(["--colab"] if colab else [])], stdin=subprocess.DEVNULL, stdout=fh, stderr=subprocess.STDOUT,
                             start_new_session=True, env={**os.environ, "PYTHONPATH": str(PACKAGE.parent)}, cwd=job)
        time.sleep(0.5)
    end = time.time() + wait_s
    while time.time() < end:
        if (now := running(job)) is None:
            try:
                text = (job / ".hs-run.log").read_text(encoding="utf-8")
                return json.loads(text[text.index("{"):])
            except (OSError, ValueError):
                return {"ok": False, "failures": ["the run stopped without a result: " + (job / ".hs-run.log").read_text(encoding="utf-8")[-400:]]}
        time.sleep(0.4)
    return {"running": True, **(running(job) or {}), "note": "still running; ask again with hs_job_run or hs_job_status"}
