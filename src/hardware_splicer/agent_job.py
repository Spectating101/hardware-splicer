"""A job a strong agent works on by itself: a folder, a short brief, and what has been shown of the design so far.

``hs-job`` (``agent_job_cli``) and the MCP tools (``agent_job_mcp``) are the two doors to it. The folder is the one
``prompt_to_job`` writes, with ``acceptance.py`` as the judge; this adds a brief that can be read in two minutes, the request
that can change midway, and a record of what HS's tests, a second reader and a reviewer have said of the design as it is now.

Nothing here raises a design's standing by itself. ``standing`` reads the last full run, the rulings and the reviews, and each
counts only for the design files it was made on.
"""
from __future__ import annotations

import contextlib
import hashlib
import json
import os
import re
import shutil
import tempfile
import time
from pathlib import Path
from typing import Any, Callable

from . import design_papers, run_cache, splice_facts

SCHEMA = "hardware_splicer.agent_job.v1"
META, REQUEST, RULES, SPEC, BRIEF, LOG = ".hs-job.json", "request.txt", "rules.json", "function_spec.json", "brief.md", "job_log.jsonl"
RESULT, RULINGS = "result.json", "rulings.json"
OF_THE_TESTS = ("acceptance.py", SPEC, "job_spec.json", REQUEST)  # what HS wrote and the designer must not change by hand
NOTHING_BUILT = "Checked in software. Nothing was built, wired or measured by hand."


class JobError(ValueError):
    """Something the caller can put right; the text says how."""


def load(path: Path) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def save(path: Path, value: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=".new-")
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        json.dump(value, fh, indent=1, ensure_ascii=False, default=str)
        fh.write("\n")
    os.chmod(tmp, 0o644)
    os.replace(tmp, path)


def folder(path: Path | str | None) -> Path:
    """The job folder at or above ``path``."""
    start = Path(path or ".").expanduser().resolve()
    for p in (start, *start.parents):
        if (p / "acceptance.py").is_file() and (p / "job_spec.json").is_file():
            return p
    raise JobError(f"{start} is not in a job folder. Make one: hs-job new FOLDER \"what is wanted\"")


def digest(files: list[Path], base: Path) -> str:
    return hashlib.sha256(json.dumps(run_cache.of_files(files, base)).encode()).hexdigest()[:16]


def design_mark(job: Path) -> str:
    """A mark of the design as it is now; every answer about it carries the mark it was given for. A picture of it changes nothing in it,
    and no more does the model that the page shows coming together."""
    return digest([p for p in (job / "design").rglob("*") if p.is_file() and job / "design/pictures" not in p.parents and p != job / "design" / design_papers.STAGE], job)


def tests_mark(job: Path) -> str:
    return digest([job / n for n in OF_THE_TESTS], job)


def seal(job: Path) -> None:
    """Record HS's own test files as HS wrote them."""
    meta = load(job / META) or {"schema": SCHEMA}
    save(job / META, {**meta, "tests": tests_mark(job)})


def touched_by_hand(job: Path) -> bool:
    sealed = (load(job / META) or {}).get("tests")
    return bool(sealed) and sealed != tests_mark(job)


def note(job: Path, did: str, seconds: float, **more: Any) -> None:
    """One line in the job's log: what was asked of HS, how long it took, what came of it."""
    with contextlib.suppress(OSError), (job / LOG).open("a", encoding="utf-8") as fh:
        fh.write(json.dumps({"at": time.strftime("%Y-%m-%d %H:%M:%S"), "did": did, "seconds": round(seconds, 1), **more}, ensure_ascii=False) + "\n")


def machine(job: Path) -> dict[str, Any]:
    got = load(job / "design/machine.json")
    return got if isinstance(got, dict) else {}


def bom_of(mj: dict[str, Any]) -> list[Any]:
    got = mj.get("bom") or mj.get("bom_lines") or []
    return got if isinstance(got, list) else []


# --------------------------------------------------------------------------------------------------------------- a new job

def new(path: Path | str, goal: str, *, have: Any = None, budget_ntd: float | None = None, title: str = "", rules: dict[str, Any] | None = None,
        rules_by: str = "", reader: Callable[[str], dict[str, Any]] | None = None, self_check: bool = True) -> dict[str, Any]:
    """Write the job folder. ``rules``: what the machine must do, written by whoever reads the request (``hs-job help rules``); HS
    keeps only those whose words and figures are in it. ``reader``: ask a model for them instead. With neither, no rule is tested."""
    from . import builds, prompt_to_job as ptj

    goal = goal.strip()
    if len(goal) < 12:
        raise JobError("say what is wanted in a sentence or two")
    job = Path(path).expanduser().resolve()
    if (job / "acceptance.py").exists():
        raise JobError(f"{job} already holds a job; to change what is asked: hs-job change")
    have_rows = builds._have(have)
    text = builds.request_text(goal, have_rows, budget_ntd)
    said: dict[str, Any] = {"ran": False, "why": "nobody has written the rules yet"}
    if rules is not None:
        said = {**rules, "ran": True}
    elif reader is not None:
        said, rules_by = reader(text), rules_by or "a model HS asked"
    job.mkdir(parents=True, exist_ok=True)
    made = ptj.scaffold_job(text, job, name=title or builds._title(goal), budget_ntd=budget_ntd, rule_reader=lambda _: said, verify_mutants=self_check)
    (job / REQUEST).write_text(text + "\n", encoding="utf-8")
    owned = own(job, have_rows, goal)
    if said.get("ran"):
        save(job / RULES, {k: v for k, v in said.items() if k in ("signals", "rules", "main_job", "not_testable", "aside", "read_by")})
    save(job / META, {"schema": SCHEMA, "title": made["title"], "goal": goal, "have": have_rows, "budget_ntd": budget_ntd, "made": time.strftime("%Y-%m-%d %H:%M:%S"),
                      "rules_by": rules_by if said.get("ran") else "", "self_check": (made["mutation_check"] or {}).get("ok") if self_check else None})
    if not (job / "notes.md").exists():
        (job / "notes.md").write_text("# Notes\n\nWhat was tried, what was learned, what somebody may want to change.\n", encoding="utf-8")
    write_brief(job, owned)
    save(job / "machine.example.json", example(job))
    seal(job)
    spec = load(job / SPEC) or {}
    mutants = made["mutation_check"] or {}
    return {"job": str(job), "title": made["title"], "ok": bool(made["ok"]), "rules": [{k: r[k] for k in ("id", "says", "quote")} for r in spec.get("rules") or []],
            "not_tested": spec.get("not_checked") or [] if spec else [], "rules_missing": "" if spec.get("rules") else str(said.get("why") or "none of the rules could be used"),
            "have": [{"name": h["name"], **{k: got[k] for k in ("kind", "say", "sure", "choices", "ask", "note") if k in got}} for h in have_rows for got in [builds.named(h)]],
            "limits": limits(job), "brief_words": len((job / BRIEF).read_text(encoding="utf-8").split()),
            **({"self_check": f"HS's tests caught {mutants.get('caught')} of {mutants.get('total')} planted faults"
                + ("" if mutants.get("reference_passed") else f", and refused a sound example: {'; '.join(mutants.get('reference_failures') or [])[:300]}")} if mutants else {})}


def own(job: Path, rows: list[dict[str, Any]], goal: str = "") -> str:
    """What the person has, as the tests and the designer read it; returns the page about it."""
    from . import builds, owned_parts
    from .junk_catalogue import catalogue

    if not builds.things_of(rows, goal):
        for name in ("inventory.json", owned_parts.FILE, "owned.md"):
            (job / name).unlink(missing_ok=True)
        return ""
    save(job / "inventory.json", builds.inventory(builds.things_of(rows, goal)))
    things = builds.owned_things(rows, goal)
    save(job / owned_parts.FILE, things)
    return owned_parts.brief(things, catalogue())


# --------------------------------------------------------------------------------------------------------------- the brief

def limits(job: Path) -> list[dict[str, Any]]:
    """Each figure the design is held to, in words, and whether the client said it."""
    spec = load(job / "job_spec.json") or {}
    c, domains = spec.get("constraints") or {}, set(spec.get("domains") or [])
    out = []

    def add(key: str, says: str) -> None:
        source = str(c[key].get("source") or "")
        out.append({"what": key, "says": says, "from": "the request" if source.startswith(("prompt", "argument", "second reader", "two readers")) else "HS's own assumption" if not source.startswith("none") else "",
                    "source": source})

    v = {k: row.get("value") for k, row in c.items() if isinstance(row, dict)}
    if "budget_ntd" in v:
        add("budget_ntd", f"parts cost at most NT${v['budget_ntd']:,.0f}")
    if "budget_usd" in v:
        add("budget_usd", f"parts cost at most US${v['budget_usd']:,.2f}")
    if "max_load_w" in v:
        add("max_load_w", f"it draws at most {v['max_load_w']:g} W")
    if "power_battery" in domains and "rail_v" in v:
        add("rail_v", f"the {v['rail_v']:g} V supply stays within 5 % at {v.get('load_w', 5.0):g} W")
    if "min_runtime_h" in v and "power_battery" in domains:
        add("min_runtime_h", f"it runs {v['min_runtime_h']:g} h on its battery")
    if "thermal" in domains and "max_temp_c" in v:
        add("max_temp_c", f"its electronics stay under {v['max_temp_c']:g} C in a room at {v['ambient_c']:g} C")
    if "mcad_enclosure" in domains:
        d = v.get("max_dims_mm") or []
        if d and not str(c["max_dims_mm"].get("source")).startswith("none"):
            add("max_dims_mm", f"it fits in {d[0]:g} x {d[1]:g} x {d[2]:g} mm")
        if "max_mass_g" in v and not str(c["max_mass_g"].get("source")).startswith("none"):
            add("max_mass_g", f"it weighs at most {v['max_mass_g']:g} g")
    if "clamshell_hinge" in domains:
        add("min_open_deg", f"it opens to {v['min_open_deg']:g} degrees with nothing overlapping")
    return out


def deliverables(job: Path) -> list[tuple[str, str, str]]:
    """(file under design/, what it is, the help topic that says how)."""
    spec = load(job / "job_spec.json") or {}
    domains = set(spec.get("domains") or [])
    rows = [("machine.json", "parts list, power, size, and how the firmware meets the world; start from machine.example.json", "parts, world, wiring"),
            ("assembly.md", "first `## What can still go wrong`: the three things most likely to make it fail in reality, each with the cheapest test and what it costs; then how to build it: cutting, wiring pin by pin, first power-up", ""),
            ("test_procedure.md", "what to measure on the first one, with the figures that pass", "")]
    if (load(job / SPEC) or {}).get("rules"):
        rows.insert(1, ("firmware/<name>/<name>.ino", "the firmware HS runs is the one that is flashed", "world"))
    if "power_battery" in domains:
        rows.append(("electrical/power_path.cir", "the supply as an ngspice deck that measures vout_min and vout_max", "power"))
    if "mcad_enclosure" in domains:
        rows.append(("cad/assembly.step", "the whole machine as a model: a quick sketch with hs_machine_model while parts still change, the finished one drawn by a script of your own that stays beside it", "model"))
    if spec.get("form"):
        rows.append(("form.md", "the real product it follows, and what it gives up", "form"))
    if any(d in domains for d in ("ecad_pcb", "mcu_rp2040", "cm5_carrier")):
        rows.append(("electrical/*.kicad_pcb", "a circuit board, only if the design needs one", "board"))
    return rows


def write_brief(job: Path, owned: str = "") -> None:
    """``brief.md``: what is asked, what will be tested and how, what cannot be, and where things go. About two pages; the rest is help."""
    from . import behaviour_checks as bc

    spec, fn, meta = load(job / "job_spec.json") or {}, load(job / SPEC) or {}, load(job / META) or {}
    out = [f"# {spec.get('title') or 'Job'}", "", "## What is asked", "", *("> " + line for line in str(spec.get("prompt") or "").splitlines() if line.strip()), ""]
    if meta.get("have"):
        out += ["What they own is used first, on figures they can measure (`hs-job help owned`).", ""]
    if facts := splice_facts.section(load(job / "owned.json") or {}):
        out += [facts.strip(), ""]
    out += ["## What HS will test", "", "Only the program, the fit, the prices and the power. Passing says little about whether the thing works: name what is most likely to make it fail (physics, the inside of an old device, a shop part, the person) and try that first, by your own simulation if need be.", ""]
    if fn.get("rules"):
        out += [f"HS compiles the firmware and runs it in a simulated machine: it presses the buttons (with bounce), moves the quantities, and looks at the outputs. Rules read from the request by {meta.get('rules_by') or 'the designer'}:", ""]
        for r in fn["rules"]:
            out.append(f"- **{r['id']}** {r['says']}. \"{r.get('quote', '')}\"")
            if (again := bc.starts_after(r, fn) if fn.get("class") == bc.CLASS else None):
                out.append(f"  After {bc._say(r['until'], fn['signals'])} it may start by itself or wait for {' and '.join(n.replace('_', ' ') for n in again)}; say which in assembly.md.")
        out += ["", "Signals, to be bound by these names in machine.json (`hs-job help world`): "
                + "; ".join(f"`{n}` ({s['kind']}{', ' + s['unit'] if s.get('unit') else ''}{', a push' if s.get('momentary') else ''})" for n, s in (fn.get("signals") or {}).items()) + ".", ""]
        if job_ := fn.get("main_job"):
            out += [f"What it is for: {job_.get('does') or job_['quote']}. " + (f"Tried in {', '.join(job_['rules'])}." if job_.get("rules") else "**No rule shows it doing this.**"), ""]
        if open_ := [n for n, _ in bc.open_figures(fn)] if fn.get("class") == bc.CLASS else []:
            out += ["The request gives no figure for these; choose each and say why (`function.behaviour.figures`): " + ", ".join(f"`{n}`" for n in open_) + ".", ""]
    elif fn.get("class"):
        out += [f"The firmware, as a {fn['class'].replace('_', ' ')}: `hs-job help world` says what to declare.", ""]
    else:
        out += ["**No behaviour is tested yet.** Write the rules (`hs-job help rules`), then `hs-job change --rules rules.json`. Until then a pass says nothing about what the machine does.", ""]
    out += ["The parts list, the power figures and the model are held to:", ""]
    out += [f"- {row['says']}" + (f" ({row['from']}; say so if it is wrong: `hs-job dispute {row['what']} \"why\"`)" if row["from"].startswith("HS") else "") for row in limits(job)]
    out += ["- every price is one a shop asks, with its page, or says that it is an estimate", "- salvaged parts name their donor, or the design says why nothing is reused",
            *(["- no two parts of the model overlap, and nothing hangs loose, in every position"] if "mcad_enclosure" in (spec.get("domains") or []) else []), ""]
    left = [n for n in fn.get("not_checked") or [] if n.get("quote")]
    out += ["## What HS cannot test", "", "It is still asked for. Say in test_procedure.md how a person sees each one:" if left else "Nothing in the request was set aside; form, feel and noise are for a person and the review.", ""]
    out += [f"- \"{n['quote']}\": {n.get('why', '')}" for n in left[:14]] + ([f"- and {len(left) - 14} more in {SPEC}"] if len(left) > 14 else []) + ([""] if left else [])
    out += ["## Where things go", "", "Everything of the design goes under `design/`:", ""]
    out += [f"- `{name}`: {what}" + (f" (`hs-job help {topic.split(',')[0]}`)" if topic else "") for name, what, topic in deliverables(job)]
    out += ["", "## How to work", "",
            "1. `hs-job tools find WORDS` finds a tool (parts and prices, part models, circuits, fits); `hs-job use TOOL '{...}'` runs it here.",
            "2. `hs-job check` after each change takes seconds and says where, how far off and what would pass. `hs-job check r2` runs one rule and shows its moments.",
            "3. `hs-job run` is the whole suite. Only it counts, and it repeats only what the changed files touch.",
            "4. If a test is wrong, `hs-job dispute r2 \"why\"`: a reader who is not you decides. Do not bend the design to a wrong test, and do not edit HS's files.",
            "5. `hs-job review` writes a pack for a reader who did not design this. Answer each finding, then have it read again.",
            "6. `hs-job keep` turns the folder into a project in the app, with its true standing.", ""]
    (job / BRIEF).write_text("\n".join(out), encoding="utf-8")
    if owned:
        (job / "owned.md").write_text(owned.strip() + "\n", encoding="utf-8")


def example(job: Path) -> dict[str, Any]:
    """machine.json with every field this job is asked for, to be filled in: a blank fails its check and says so."""
    from . import behaviour_checks as bc

    spec, fn = load(job / "job_spec.json") or {}, load(job / SPEC) or {}
    domains, c = set(spec.get("domains") or []), spec.get("constraints") or {}
    out: dict[str, Any] = {"name": spec.get("title"), "bom": [
        {"part_number": "BOUGHT-1", "item": "what it is, with its size", "maker": "", "qty": 1, "origin": "new", "unit_price_ntd": None, "source": "https://… the product's own page", "why_not_salvaged": "only if a common donor has one", "mass_g": None,
         "draws": {"rail": "5V", "a": None, "basis": ""}},
        {"part_number": "SALVAGED-1", "item": "", "maker": "salvaged", "qty": 1, "origin": "salvaged", "unit_price_ntd": 0,
         **({"owned": "own-1", "source": "donor:own-1"} if (job / "owned.json").is_file() else {"donor": "id from hs_junk_lookup", "source": "donor:<id>", "provides": "key from the donor", "requires": {}}),
         "feeds": {"rail": "5V", "a": None, "basis": ""}, "measure": [{"what": "", "unit": "mm", "assumed": None, "works_from": None, "works_to": None, "how": ""}]},
        {"part_number": "MADE-UP-PRICE", "item": "a share of a pack, or made to order", "maker": "", "qty": 1, "unit_price_ntd": None, "price_basis": "estimate", "estimate_why": "what the figure rests on"}],
        "salvage_rejected_because": "only if nothing is salvaged",
        "connections": []}
    if "power_battery" in domains or "max_load_w" in c:
        out["power_budget"] = {"sustained_load_w": None, "peak_load_w": None, **({"usable_energy_wh": None, "boost_efficiency": None} if "min_runtime_h" in c else {}), "basis": ""}
    if "thermal" in domains:
        out["thermal"] = {"ambient_c": (c.get("ambient_c") or {}).get("value"), "sustained_power_w": None, "effective_r_th_ja_k_per_w": None, "basis": ""}
    if "mcad_enclosure" in domains:
        out["enclosure"] = {"closed_dimensions_mm": {"w": None, "d": None, "h": None}, "min_wall_thickness_mm": None, "total_mass_g": None}
    if fn.get("class") == bc.CLASS:
        signals: dict[str, Any] = {}
        states: dict[str, Any] = {}
        for name, s in fn["signals"].items():
            of = {"part_number": "<from your bom>", "how": "how that part makes the level, or acts on it"}
            if s["kind"] == "event":
                signals[name] = {"pin": None, "active_low": True, **of}
            elif s["kind"] == "output":
                signals[name] = {"pin": None, "active_low": False, **of}
            elif s["kind"] == "report":
                signals[name] = {"hid": "what the phone or computer is sent: key 4, button 1, consumer 233 (needs a board with its own USB, as below)", "or serial": "text the firmware prints"}
            else:
                signals[name] = {"state": name, "sensors": [{"pin": "A0", "points": [["<quantity>", "<volts>"], ["<quantity>", "<volts>"]]}], **of}
                states[name] = {"start": None, "min": None, "max": None, "rest": None, "leak_per_s": 0, "drain_per_s": 0, "basis": "", "unit (not read)": s.get("unit")}
        own_usb = any(s["kind"] == "report" for s in fn["signals"].values())
        out["controller"] = {**({"catalog_id": "arduino_leonardo", "fqbn": "arduino:avr:leonardo"} if own_usb else {"catalog_id": "arduino_uno", "fqbn": "arduino:avr:uno"}), "sketch": "firmware/<name>/<name>.ino"}
        out["function"] = {"behaviour": {"signals": signals, "states": states, "flows": [{"output": "<an output>", "state": "<a state it moves>", "per_s": None, "part_number": "<from your bom>", "basis": ""}] if states else [],
                                         **({"figures": {n: {"value": None, "basis": ""} for n, _ in bc.open_figures(fn)}} if bc.open_figures(fn) else {})}}
    return out


# -------------------------------------------------------------------------------------------------- the request changes

_SAME = ("type", "when", "then", "cond", "until", "finally", "signal", "value", "tol", "event", "events", "output", "n", "every_s", "time", "fault", "within_s", "held_s", "after_s", "for_s", "only", "once")


def _rule_key(r: dict[str, Any]) -> str:
    return json.dumps({k: r[k] for k in _SAME if r.get(k) is not None}, sort_keys=True)


def _mentions(job: Path, words: list[str]) -> list[str]:
    """The design's own text files that speak of any of these."""
    hits = []
    pats = [re.compile(rf"(?<![\w]){re.escape(w)}(?![\w])", re.I) for w in words if len(w) > 2]
    for p in sorted((job / "design").rglob("*")):
        if p.is_file() and p.suffix.lower() in (".md", ".ino", ".h", ".cpp", ".c", ".cir", ".json") and not p.name.endswith((".parts.json", ".spec.json")):
            text = p.read_text(encoding="utf-8", errors="replace")
            if any(pat.search(text) for pat in pats):
                hits.append(p.relative_to(job).as_posix())
    return hits


_NUMBER = re.compile(r"\d+(?:[.,]\d+)?")
_WORTH = (1.0, 60.0, 3600.0, 0.001, 24 * 3600.0)  # "2 minutes" stands in a rule as 120 s


def _span(quote: str, text: str) -> tuple[int, int] | None:
    """Where a quote stands in a text, whatever its case and punctuation."""
    words = re.findall(r"[^\W_]+", quote)
    m = re.search(r"[\W_]+".join(map(re.escape, words)), text, re.I) if words else None
    return m.span() if m else None


def _moved(quote: str, text: str, old: str, new: str) -> tuple[str, dict[float, float] | None] | None:
    """(the quote as it reads after ``old`` became ``new``, old figure -> new figure). None when the change does not touch it; figures None when more than
    figures changed, so nobody but a reader can say whether the rule still holds."""
    at, i = _span(quote, text), text.find(old)
    j = i + len(old)
    if at is None or i < 0 or at[1] <= i or at[0] >= j:
        return None
    a, b = min(at[0], i), max(at[1], j)
    reads = (text[a:i] + new + text[j:b]).strip()
    was, now = _NUMBER.findall(old), _NUMBER.findall(new)
    plain = lambda s: re.sub(r"[\W_]+", " ", _NUMBER.sub("#", s)).strip().lower()  # noqa: E731
    same = len(was) == len(now) and re.sub(r"\s+", " ", _NUMBER.sub("#", old)).strip().lower() == re.sub(r"\s+", " ", _NUMBER.sub("#", new)).strip().lower() and plain(old) == plain(new)
    value = lambda s: float(s.replace(",", "") if re.fullmatch(r"\d{1,3}(?:,\d{3})+", s) else s.replace(",", "."))  # noqa: E731
    return reads, {value(x): value(y) for x, y in zip(was, now) if value(x) != value(y)} if same else None


def _refigured(node: Any, figures: dict[float, float], signal: str | None = None) -> Any:
    """A rule with each changed figure in its place, times in their own unit included. ``signal``: only that signal's values."""
    if isinstance(node, list):
        return [_refigured(x, figures, signal) for x in node]
    if not isinstance(node, dict):
        return node
    out = {}
    for k, v in node.items():
        if isinstance(v, (int, float)) and not isinstance(v, bool) and (k in ("value", "n", "tol") or k.endswith("_s")):
            if signal is None or k == "value" and node.get("signal") == signal:
                worth = _WORTH if k.endswith("_s") else (1.0, -1.0)
                hit = next((new * w for old, new in figures.items() for w in worth if abs(old * w - v) < 1e-9), None)
                v = v if hit is None else int(hit) if float(hit).is_integer() else round(hit, 6)
        elif k not in ("quote", "says"):
            v = _refigured(v, figures, signal)
        out[k] = v
    return out


def carry(kept: dict[str, Any], text: str, old: str, new: str) -> tuple[dict[str, Any], dict[str, str], list[dict[str, str]]]:
    """The rules kept from before, after ``old`` became ``new`` in the request: (rules, old quote -> new quote, what could not be carried and why).

    Only the figures changed: every rule on those words takes the new figure, and so does a rule elsewhere that relies on it for the same signal. More
    changed: the rule rests on words that are gone, and is given back with the words that stand there now."""
    moved: dict[str, str] = {}
    lost: list[dict[str, str]] = []
    rules, shifts = [], []
    for r in kept.get("rules") or []:
        quote = str(r.get("quote") or "") if isinstance(r, dict) else ""
        got = _moved(quote, text, old, new) if quote else None
        if got is None:
            rules.append(r)
            continue
        reads, figures = got
        if not re.search(r"\w", new) and not re.search(r"\w", reads):
            continue  # the words are gone, and the rule with them
        if figures is None:
            lost.append({"quote": quote, "reads_now": reads, "why": "more than a figure changed in its words, so HS cannot say that it still means the same: write it again"})
            continue
        if re.fullmatch(r"\d\d?:\d\d", str(r.get("time") or "")):
            lost.append({"quote": quote, "reads_now": reads, "why": "it is a rule for a time of day; write it again with the new time"})
            continue
        after = _refigured(r, figures)
        if figures and set(figures) & {float(x.replace(",", ".")) for x in _NUMBER.findall(quote)} and after == r:
            lost.append({"quote": quote, "reads_now": reads, "why": "the figure that changed stands in its words and nowhere in the rule HS kept: write it again"})
            continue
        moved[quote] = reads
        said = [r, *(a for part in ("when", "cond", "then", "until") for a in _atoms(r.get(part)))]
        shifts += [(a["signal"], figures) for a in said if a.get("signal") and isinstance(a.get("value"), (int, float)) and any(abs(abs(a["value"]) - f) < 1e-9 for f in figures)]
        rules.append({**after, "quote": reads})
    for signal, figures in shifts:
        # "if overheated" leans on the figure another sentence gave; one whose own words still say the old figure keeps it
        rules = [r if not isinstance(r, dict) or r.get("quote") in moved.values() or set(figures) & {float(x.replace(",", ".")) for x in _NUMBER.findall(str(r.get("quote") or ""))} else _refigured(r, figures, signal) for r in rules]
    again = lambda q: (_moved(q, text, old, new) or (q,))[0]  # noqa: E731
    out = {**kept, "rules": rules, "not_testable": [{**n, "quote": again(str(n.get("quote") or ""))} if isinstance(n, dict) else n for n in kept.get("not_testable") or []]
           + [{"quote": x["reads_now"], "why": f"not carried over from \"{x['quote']}\": {x['why']}"} for x in lost]}
    if isinstance(kept.get("main_job"), dict):
        out["main_job"] = {**kept["main_job"], "quote": again(str(kept["main_job"].get("quote") or ""))}
    elif isinstance(kept.get("main_job"), str):
        out["main_job"] = again(kept["main_job"])
    return out, moved, lost


def _atoms(cond: Any) -> list[dict[str, Any]]:
    from .behaviour_checks import atoms

    return [a for a in atoms(cond) if isinstance(a, dict)] if isinstance(cond, dict) else []


def change(path: Path | str, *, add: str = "", replace: tuple[str, str] | None = None, budget_ntd: float | None = None, have: Any = None, rules: dict[str, Any] | None = None,
           rules_by: str = "", reader: Callable[[str], dict[str, Any]] | None = None, title: str = "") -> dict[str, Any]:
    """The request changes midway. The tests are written again from the new words; what stayed the same keeps its number. Says which
    rules, figures and files the change touches. ``rules``: for the whole new request, or only for the words that are new."""
    from . import agent_job_rulings as rulings, behaviour_reader as br, prompt_to_job as ptj

    job = folder(path)
    meta = load(job / META) or {}
    meta |= {"title": title} if title else {}
    old_text = (job / REQUEST).read_text(encoding="utf-8").strip() if (job / REQUEST).is_file() else str((load(job / "job_spec.json") or {}).get("prompt") or "")
    goal = str(meta.get("goal") or old_text)
    if replace:
        if goal.count(replace[0]) != 1:
            raise JobError(f"the request says \"{replace[0]}\" {goal.count(replace[0])} times; give words that are in it once")
        goal = goal.replace(replace[0], replace[1])
    if add.strip():
        goal = goal.rstrip() + " " + add.strip()
    if goal == meta.get("goal") and budget_ntd is None and have is None and rules is None and reader is None and not title:
        raise JobError("nothing to change: give new words, --replace, --budget, --have or --rules")
    from . import builds

    have_rows = builds._have(have) if have is not None else meta.get("have") or []

    budget = budget_ntd if budget_ntd is not None else meta.get("budget_ntd")
    text = builds.request_text(goal, have_rows, budget)
    before = {"rules": (load(job / SPEC) or {}).get("rules") or [], "limits": {r["what"]: r["says"] for r in limits(job)}, "signals": (load(job / SPEC) or {}).get("signals") or {}}
    kept_rules, moved, lost = load(job / RULES) or {}, {}, []
    if replace and reader is None:
        kept_rules, moved, lost = carry(kept_rules, str(meta.get("goal") or old_text), *replace)
    reading = reader(text) if reader is not None else rules
    if reading is None:
        reading = kept_rules
    elif rules is not None and kept_rules and len({br._flat(str(r.get("quote"))) for r in rules.get("rules") or []} & {br._flat(str(r.get("quote"))) for r in kept_rules.get("rules") or []}) == 0 and goal != meta.get("goal"):
        # rules for the new words only: they join those that were there
        reading = {**kept_rules, "signals": {**(kept_rules.get("signals") or {}), **(rules.get("signals") or {})}, "rules": [*(kept_rules.get("rules") or []), *(rules.get("rules") or [])],
                   "not_testable": [*(kept_rules.get("not_testable") or []), *(rules.get("not_testable") or [])], **({"main_job": rules["main_job"]} if rules.get("main_job") else {})}
    with tempfile.TemporaryDirectory(prefix="hs-job-change-") as tmp:
        fresh = Path(tmp) / "job"
        ptj.scaffold_job(text, fresh, name=str(meta.get("title") or ""), budget_ntd=budget, rule_reader=(lambda _: {**reading, "ran": True}) if reading.get("rules") else None, verify_mutants=False)
        spec = load(fresh / SPEC)
        renumber(spec, [{**r, "quote": moved.get(str(r.get("quote")), r.get("quote"))} for r in rulings.as_first_read(job, before["rules"])])
        for name in ("acceptance.py", "job_spec.json"):
            shutil.copy2(fresh / name, job / name)
        if spec:
            save(job / SPEC, spec)
        else:
            (job / SPEC).unlink(missing_ok=True)
    (job / REQUEST).write_text(text + "\n", encoding="utf-8")
    if any(reading.get(k) for k in ("rules", "main_job", "not_testable")):  # where nothing can be tested, who set it aside and why is still to be known
        save(job / RULES, reading)
    stood = rulings.apply_again(job)
    owned = own(job, have_rows, goal)
    save(job / META, {**meta, "goal": goal, "budget_ntd": budget, "have": have_rows, **({"rules_by": rules_by} if rules_by else {}),
                      "changes": [*(meta.get("changes") or []), {"at": time.strftime("%Y-%m-%d %H:%M:%S"), "from": old_text, "to": text}]})
    write_brief(job, owned)
    save(job / "machine.example.json", example(job))
    seal(job)
    spec = load(job / SPEC) or {}
    now = {r["id"]: r for r in spec.get("rules") or []}
    was = {r["id"]: r for r in before["rules"]}
    said = {r["what"]: r["says"] for r in limits(job)}
    new_rules = [r for i, r in now.items() if i not in was]
    changed = [(was[i], r) for i, r in now.items() if i in was and _rule_key(was[i]) != _rule_key(r)]
    gone = [r for i, r in was.items() if i not in now]
    from . import rule_timeline
    from .request_reader import _flat as flat

    names = {n for r in [*new_rules, *(r for _, r in changed), *gone] for n in rule_timeline._signals(r)}
    bound = (((machine(job).get("function") or {}).get("behaviour") or {}).get("signals") or {})
    words = sorted(names | {str(bound[n].get("part_number")) for n in names if isinstance(bound.get(n), dict) and bound[n].get("part_number")})
    covered = {flat(str(r.get("quote") or "")) for r in spec.get("rules") or []}
    lost = [x for x in lost if flat(x["reads_now"]) not in covered]  # given anew with --rules
    unread = list(dict.fromkeys([*_unread(sentences(goal), sentences(str(meta.get("goal") or "")), spec, before), *(x["reads_now"] for x in lost)]))
    told = {flat(x["quote"]): x["why"] for x in lost}
    if replace:  # its own words still stand, but the figure it leaned on went with the others
        for r in gone:
            q = flat(str(r.get("quote") or ""))
            if q not in told and q in flat(text) and rules is None:
                told[q] = "; ".join(str(n.get("why")) for n in spec.get("not_checked") or [] if flat(str(n.get("quote") or "")) == q) or "HS could not use it any more"
                unread += [str(r["quote"])] if str(r["quote"]) not in unread else []
    return {"job": str(job), "request": text, "rules": {"new": [_said(r) for r in new_rules], "changed": [{"id": b["id"], "was": a["says"], "now": b["says"]} for a, b in changed], "gone": [{**_said(r), **({"not_carried_over": told[q]} if (q := flat(str(r.get("quote") or ""))) in told else {})} for r in gone],
                                                       "same": [i for i in now if i in was and _rule_key(was[i]) == _rule_key(now[i])]},
            "limits": {"changed": [{"what": k, "was": before["limits"].get(k), "now": said.get(k)} for k in sorted({*said, *before["limits"]}) if said.get(k) != before["limits"].get(k)]},
            "files": _mentions(job, words) if words else [], "signals_to_bind": sorted(n for n in spec.get("signals") or {} if n not in bound), "rulings_dropped": stood,
            "not_covered": unread, "next": (f"{len(told)} rule{'s' if len(told) > 1 else ''} could not be carried over; " if told else "") + ("write rules for the words above and give them with --rules" if unread else "hs-job check")}


def sentences(text: str) -> list[str]:
    return [s.strip() for s in re.split(r"(?<=[.!?;])\s+|\n+", text) if s.strip()]


def _unread(now: list[str], was: list[str], spec: dict[str, Any], before: dict[str, Any]) -> list[str]:
    """The new or reworded sentences no rule quotes. One that no rule quoted before it was reworded is about something else than behaviour."""
    from difflib import SequenceMatcher

    from .request_reader import _flat

    def covered(q: str, rules: list[dict[str, Any]]) -> bool:
        return any(len(w := _flat(str(r.get("quote") or ""))) > 2 and w in _flat(q) for r in rules)

    out = []
    for q in now:
        if q in was or covered(q, [*(spec.get("rules") or []), *(spec.get("not_checked") or [])]):
            continue
        near = max(was, key=lambda w: SequenceMatcher(None, w, q).ratio(), default="")
        if near and near not in now and SequenceMatcher(None, near, q).ratio() > 0.6 and not covered(near, before["rules"]):
            continue
        out.append(q)
    return out


def _said(r: dict[str, Any]) -> dict[str, Any]:
    return {"id": r["id"], "says": r["says"], "quote": r.get("quote", "")}


def renumber(spec: dict[str, Any] | None, old: list[dict[str, Any]]) -> None:
    """A rule that is as it was, or comes from the same words, keeps its number, so notes and answers about r3 go on being about r3."""
    if not spec or not spec.get("rules"):
        return
    names, free = {}, list(old)
    for same in (lambda a, b: _rule_key(a) == _rule_key(b) and a.get("quote") == b.get("quote"), lambda a, b: _rule_key(a) == _rule_key(b), lambda a, b: a.get("quote") == b.get("quote") and a["type"] == b["type"]):
        for r in spec["rules"]:
            if r["id"] in names:
                continue
            if hit := next((o for o in free if same(r, o)), None):
                names[r["id"]] = hit["id"]
                free.remove(hit)
    taken = max([int(m.group(1)) for r in old if (m := re.match(r"r(\d+)", r["id"]))] + [0])
    for r in spec["rules"]:
        if r["id"] not in names:
            taken += 1
            names[r["id"]] = f"r{taken}"
    for r in spec["rules"]:
        r["id"] = names[r["id"]]
    if job := spec.get("main_job"):
        job["rules"] = [names.get(i, i) for i in job.get("rules") or []]


# --------------------------------------------------------------------------------------------------------------- the standing

def standing(path: Path | str) -> dict[str, Any]:
    """What has been shown of the design as it is now, in the words of the kept-project contract: reviewed, design or unfinished."""
    from . import agent_job_rulings as rulings, not_finished, price_evidence, second_reading

    job = folder(path)
    mark, tests = design_mark(job), tests_mark(job)
    result = load(job / RESULT) or {}
    current = result.get("design") == mark and result.get("tests") == tests
    ruled = rulings.every(job)
    review = rulings.review_state(job, mark)
    why = []
    if not result:
        why.append("the whole suite has not run")
    elif not current:
        why.append("the design or the tests changed after the last full run")
    elif not result.get("ok"):
        why.append(f"{len(result.get('failures') or [])} test(s) fail")
    if touched_by_hand(job):
        why.append("HS's own test files were changed by hand")
    if not (load(job / SPEC) or {}).get("rules") and not (load(job / SPEC) or {}).get("class"):
        why.append("no rule says what the machine must do, so nothing was tested of it")
    if gone := not_finished.without_product(bom_of(load(job / "design/machine.json") or {}), *price_evidence.recorded(job), second_reading.parts_told({"job_dir": str(job)})):
        why.append(f"nobody has found {'this part' if len(gone) == 1 else 'these parts'} for sale, and no reader has said that any shop has {'it' if len(gone) == 1 else 'them'}: {'; '.join(p['part'] for p in gone)}")
    passed = bool(result.get("ok")) and current and not touched_by_hand(job)
    if passed and not why:
        state = "reviewed" if review["done"] else "design"
        if state == "design":
            why.append(review["why"])
    else:
        state = "unfinished"
    aside = [r for r in ruled if r.get("ruling") == "test_wrong"]
    if state == "reviewed":
        why.append(f"read {review['readings']} time{'s' if review['readings'] > 1 else ''}, last by {review['by']}")
    if aside:
        why.append(f"{len(aside)} of HS's tests set aside or corrected by a second reader")
    if state == "reviewed" and review.get("smaller"):
        why.append(f"{len(review['smaller'])} smaller point(s) are left open")
    if state != "unfinished" and result.get("risks"):  # before all that passed
        why.insert(0, "not covered by any test of HS: " + "; ".join(r.split(" -> ")[0].rstrip(".") for r in result["risks"][:3]))
    says = {"reviewed": "Reviewed, not built", "design": "Passes HS's tests, not reviewed, not built", "unfinished": "Not finished"}[state]
    if state == "design":  # it passes, and what is known all the same is said in the same line
        known, untried = len(review.get("open_blocking") or []), not_finished.main_job(result.get("report") or {})
        if known:
            says = f"{known} serious fault{'' if known == 1 else 's'} known, not built"
        elif untried:
            says = "Passes HS's tests but its main job was not tested, not reviewed, not built"
    return {"state": state, "says": says, "why": "; ".join(w for w in why if w) or "the whole suite passes and a reader who did not design it has no open objection", "tests_pass": passed, "current": current,
            "last_run": {k: result.get(k) for k in ("at", "ok", "seconds", "kept", "done")} if result else None, "review": review, "set_aside": aside, "nothing_built": NOTHING_BUILT}
