"""HS's engineering tools for any agent, over MCP or REST, each working on one objective project.

Every tool returns the same envelope:

    {"tool", "ok", "summary", "problems": [...], "result": {...}, "sources": [...], "claim_boundary", "project_step"}

``problems`` lists what the tool itself found wrong or refused (a failed check, an unsupported input, a missing source);
``ok`` is false whenever it is not empty. ``claim_boundary`` says what only a physical build can show. When a call names
a ``project_id``, the step is recorded on that project (see ``objective_project``), so an agent's research, decisions and
checks stay on one project and ``hs_project_status`` can separate software-checked, open and physical-only items.

Tools that need CAD or simulation libraries run in the native interpreter named by HARDWARE_SPLICER_DIGITAL_PYTHON.
"""
from __future__ import annotations

import contextvars
import html
import json
import os
import re
import shutil
import subprocess
import sys
import urllib.parse
import urllib.request
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable

from . import bounded_process
from .objective_project import ObjectiveProject
from .state_paths import repo_root

REPO = repo_root()
# Where the hardware_splicer package itself sits: ``src`` in a checkout, ``site-packages`` when installed. The native
# interpreter is given this, so the tools it runs are the ones this process is running.
PACKAGE_DIR = Path(__file__).resolve().parent
PACKAGE_PARENT = PACKAGE_DIR.parent
IS_CHECKOUT = (REPO / "src" / "hardware_splicer").is_dir()


# The folder of the design a person has open, when a tool is run from inside it (see ``call``); else None.
_FOLDER: contextvars.ContextVar[Path | None] = contextvars.ContextVar("hs_tool_folder", default=None)


def _workspace() -> Path | None:
    """A folder a caller's own files may be read from: the design the tool was opened on, else
    ``HARDWARE_SPLICER_WORKSPACE`` when set, and for an installed copy (which has no repository around it) the folder the
    program was started in."""
    if _FOLDER.get() is not None:
        return _FOLDER.get()
    explicit = os.environ.get("HARDWARE_SPLICER_WORKSPACE")
    if explicit:
        return Path(explicit).expanduser().resolve()
    return None if IS_CHECKOUT else Path.cwd().resolve()


def _native_cwd() -> str:
    return str(REPO if REPO.is_dir() and IS_CHECKOUT else Path.cwd())

# A long tool reports progress through this when a job runner set one (see engineering_toolbelt_api); else None.
_PROGRESS: contextvars.ContextVar[Callable[[dict[str, Any]], None] | None] = contextvars.ContextVar("hs_tool_progress", default=None)


def _progress_sink() -> Callable[[dict[str, Any]], None] | None:
    return _PROGRESS.get()


@dataclass(frozen=True)
class ToolSpec:
    name: str
    description: str
    schema: dict[str, Any]
    handler: Callable[[dict[str, Any], ObjectiveProject | None], dict[str, Any]]
    check_key: Callable[[dict[str, Any]], str] | None = None
    category: str = "check"  # check: verifies something; research: finds information; artifact: writes a deliverable


BOARD_DESIGN_FORM = (
    "{name, title?, parts: [{ref, lib_id: 'Device:R', value, footprint: 'Resistor_SMD:R_0603_1608Metric', sch_xy: [mm, mm], "
    "pcb_xy?: [mm, mm] (left out, HS places the part), pcb_rot?, fields?: {MPN, LCSC}}], nets: {VIN: ['J1.1', 'R1.1']} "
    "(ref.pin), unused?: ['U1.7'], power_flag_nets?: ['VIN', 'GND'], board?: {outline_mm: [x0, y0, x1, y1] (needed for the "
    "pcb stage), rules?, netclasses?, gnd_net?, net_currents_a?: {'*VIN_12V': 5} (sets and checks track widths), "
    "placement_hints?: {C3: ['U1']}, pours?}}. lib_id and footprint are names from KiCad's own libraries; "
    "hs_lint_board_design names the nearest real one when a name is wrong")


def _obj(props: dict[str, Any], required: list[str] | None = None) -> dict[str, Any]:
    needed = "project_id" in (required or [])
    props = {"project_id": {"type": "string", "description": "Objective project to record this step on"
                            + (" (required: this tool keeps its files or records there; open one with hs_project_open)."
                               if needed else " (optional).")}, **props}
    return {"type": "object", "properties": props, "required": required or []}


def _envelope(ok: bool, summary: str, result: Any, *, problems: list[str] | None = None, sources: list[str] | None = None,
              boundary: str | None = None) -> dict[str, Any]:
    problems = list(problems or [])
    return {"ok": ok and not problems, "summary": summary, "problems": problems, "result": result,
            "sources": sorted(set(sources or [])), "claim_boundary": boundary}


def _findings_problems(result: dict[str, Any]) -> list[str]:
    return [f"{f.get('rule')}: {f.get('message')}" for f in result.get("findings", []) if f.get("severity") == "error"]


def _project_path(project: ObjectiveProject | None, sub: str) -> Path:
    folder = _FOLDER.get()
    if project is None and folder is None:
        raise ValueError("this tool writes files: give a project_id (open one with hs_project_open)")
    # run on a design, a tool leaves what it makes beside it: the design and the tests that ran on it stay as they were
    path = project.artifacts_dir / sub if project is not None else folder / "edits" / "tools" / sub
    path.mkdir(parents=True, exist_ok=True)
    return path


def _output_dir(project: ObjectiveProject | None, sub: str) -> Path:
    """Output folder for generator tools: the project's artifacts, or <ws>/design/<sub> during an isolated agent run."""
    if project is not None:
        return _project_path(project, sub)
    if os.environ.get("HARDWARE_SPLICER_AGENT_DESIGN_OUTPUT") == "1":
        ws = _workspace()
        if ws is not None:
            base = (ws / "design").resolve()
            target = (base / sub).resolve()
            if target != base and base not in target.parents:
                raise ValueError(f"output path escapes design/: {sub!r}")
            target.mkdir(parents=True, exist_ok=True)
            return target
    return _project_path(None, sub)


def _base(project: ObjectiveProject | None) -> Path:
    """Where a relative input path starts: the project, the workspace of an isolated run, or this repository."""
    return project.root if project else (_workspace() or REPO)


def _shown(path: Path, project: ObjectiveProject | None) -> str:
    """A written file as the caller can name it: relative to its project, or to the workspace of an isolated run."""
    root = project.root if project is not None else _workspace()
    if root is None:
        return str(path)
    path, root = Path(path).resolve(), root.resolve()
    return str(path.relative_to(root)) if root in path.parents else str(path)


def _files_under(out: Path, project: ObjectiveProject | None) -> list[str]:
    return sorted(_shown(p, project) for p in out.rglob("*") if p.is_file())


def _readable(path: str, project: ObjectiveProject | None) -> Path:
    """Inputs may come from the project's own artifacts, from this repository, or from the workspace (see
    ``_workspace``), nowhere else."""
    workspace = _workspace()
    roots = ([project.root.resolve()] if project else []) + ([REPO.resolve()] if IS_CHECKOUT else []) + (
        [workspace] if workspace else [])
    p = Path(path)
    if not p.is_absolute():
        # the first root that has the file; else the first root, so the error names a sensible place
        candidates = [root / p for root in roots] or [REPO / p]
        p = next((c for c in candidates if c.is_file()), candidates[0])
    p = p.resolve()
    if not any(p == a or a in p.parents for a in roots):
        raise ValueError(f"path outside the project, the repository and the workspace: {path}"
                         + ("" if workspace or IS_CHECKOUT else
                            " (set HARDWARE_SPLICER_WORKSPACE to the folder your files are in)"))
    if not p.is_file():
        raise FileNotFoundError(path)
    return p


def _native_python() -> str:
    py = os.environ.get("HARDWARE_SPLICER_DIGITAL_PYTHON")
    if not py or not Path(py).is_file():
        # A caller that did not come through hs-mcp or hs-serve (this module's own command line, a script) has not
        # read hs-tools' tools.env yet.
        from .outside_tools_setup import load_tools_env

        load_tools_env()
        py = os.environ.get("HARDWARE_SPLICER_DIGITAL_PYTHON")
    if not py or not Path(py).is_file():
        raise RuntimeError("no interpreter with cadquery/pybullet/gmsh: set HARDWARE_SPLICER_DIGITAL_PYTHON, or let "
                           "hs-tools write it to tools.env")
    return py


# ---------------------------------------------------------------------------------------------------- project


def _project_open(args, _project):
    p = ObjectiveProject.open(str(args.get("objective") or ""), constraints=args.get("constraints"), acceptance=args.get("acceptance"))
    return _envelope(True, f"opened {p.project_id}", {"project_id": p.project_id, "objective": p.objective()})


def _project_record(args, project):
    if project is None:
        raise ValueError("project_id is required")
    kind = str(args.get("kind") or "note")
    if kind not in ("research", "decision", "note"):
        raise ValueError("kind must be research, decision or note (tool steps are recorded by the tools themselves)")
    if kind == "decision" and not (args.get("choice") and args.get("because")):
        raise ValueError("a decision needs a choice and the reason for it")
    payload = {k: args[k] for k in ("sources", "choice", "because", "alternatives", "details") if k in args}
    step = project.record(kind, str(args.get("title") or kind), payload)
    return _envelope(True, f"recorded step {step['seq']}", step)


def _recorded_parts(project) -> dict[str, dict]:
    """Each part's parameters as the project's accepted hs_record_readings steps leave them, replayed in order."""
    from . import part_parameters as pp

    parts: dict[str, dict] = {}
    for step in project.steps() if project else []:
        if step.get("kind") == "tool" and step.get("title") == "hs_record_readings" and step.get("ok"):
            inputs = step.get("inputs") or {}
            part_id = str(inputs.get("part_id") or "")
            try:
                parts[part_id] = pp.apply_readings(parts.get(part_id) or {"part_id": part_id}, inputs.get("readings") or [],
                                                   allow_override=bool(inputs.get("allow_override")))["part"]
            except ValueError:
                continue
    return parts


def _assess_substitution(args, _project):
    """Pure declared-assembly screening, no saved workbench project writes."""
    from .part_substitution import SubstitutionSpecification, evaluate_substitution
    from .part_parameters import measurements_for_substitution
    spec = SubstitutionSpecification.model_validate(args["specification"])
    report = evaluate_substitution(spec)
    measurements = measurements_for_substitution(report)
    status = report["status"]
    problems = [f"{row['code']}: {row['message']}" for row in report["checks"]
                if row["status"] in ("fail", "unknown")]
    if status == "requires_adaptation":
        problems.append("Required adaptations are not applied or validated.")
    return _envelope(status == "passes_declared_checks",
                     f"Declared substitution: {status}; {len(report['checks'])} checks.",
                     {"report": report, "measurements_needed": measurements,
                      "handoff": {"schema": "hardware_splicer.substitution_handoff.v1",
                                  "specification": spec.model_dump(mode="json", by_alias=True)}},
                     problems=problems,
                     boundary="Declared screening only; no source binding, physical fit, project revision, or manufacturing authority verified. Import handoff into a saved project and reassess before proposing.")

def _measurements_needed(args, project):
    """What to measure or look up: for named parameters of named parts, and for a substitution report's unknowns."""
    from . import part_parameters as pp

    recorded = _recorded_parts(project)
    parts = []
    for part in args.get("parts") or []:
        part_id = str(part.get("part_id") or "")
        known = (recorded.get(part_id) or {}).get("parameters") or {}
        parts.append({"part_id": part_id, "origin": part.get("origin"),
                      "parameters": {**(part.get("parameters") or {}), **known}})
    if not parts and not args.get("substitution_report"):
        raise ValueError("give parts ([{part_id, parameters?}] with needs) or a substitution_report")
    res = pp.required_measurements(parts, args.get("needs") or []) if parts else None
    if args.get("substitution_report"):
        from_report = pp.measurements_for_substitution(args["substitution_report"])
        if res is None:
            res = from_report
        else:
            merged = pp._grouped(res["to_measure"] + res["to_look_up"] + from_report["to_measure"] + from_report["to_look_up"])
            res = {**from_report, **merged}
    verify = len(res.get("to_verify") or [])
    return _envelope(True, f"{len(res['to_measure'])} to measure ({', '.join(res['instruments']) or 'no instrument'}), "
                     f"{len(res['to_look_up'])} to look up" + (f", {verify} listed figures to check on the unit" if verify else ""),
                     res, boundary=res["claim_boundary"])


def _record_readings(args, project):
    """Typed readings and declarations for one part, kept on the project. No check result changes."""
    from . import part_parameters as pp

    if project is None:
        raise ValueError("project_id is required: readings are kept on a project")
    part_id = str(args.get("part_id") or "")
    current = _recorded_parts(project).get(part_id) or {"part_id": part_id}
    affects = args.get("affects")
    if affects is not None and not (isinstance(affects, list) and all(isinstance(a, str) and a for a in affects)):
        raise ValueError("affects must be a list of check names (as hs_project_status lists them)")
    res = pp.apply_readings(current, args.get("readings") or [], allow_override=bool(args.get("allow_override")))
    res["stales"] = "every earlier check on the project" if affects is None else affects
    return _envelope(True, f"{part_id}: {len(res['changed'])} parameters recorded "
                     f"({', '.join(f'{n} {b}' for b, n in res['summary']['counts'].items() if n)}); "
                     + ("every earlier check is now open until it is run again" if affects is None else
                        f"open until run again: {', '.join(affects) or 'none named'}"), res, boundary=res["claim_boundary"])


def _project_link_design(args, project):
    if project is None:
        raise ValueError("project_id is required")
    summary = project.link_design(str(args.get("design_project_id") or ""))
    return _envelope(True, f"linked {summary['project_id']} rev {summary['revision']}: achieved {summary['achieved_state']}, "
                     f"{len(summary['release_blockers'])} release blockers", summary, boundary=summary["authority"])


def _write_artifact(args, project):
    """A text deliverable the agent wrote (firmware, config, wiring list, procedure), kept on the project."""
    if project is None:
        raise ValueError("project_id is required")
    rel = Path(str(args.get("path") or ""))
    if not str(rel) or rel.is_absolute() or ".." in rel.parts:
        raise ValueError("path must be relative inside the project's artifacts")
    content = str(args.get("content") or "")
    if len(content.encode()) > 512_000:
        raise ValueError("artifact over 512 kB; write it in parts")
    target = project.artifacts_dir / rel
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(content, encoding="utf-8")
    return _envelope(True, f"wrote artifacts/{rel} ({len(content)} chars)", {"path": f"artifacts/{rel}", "purpose": args.get("purpose")},
                     sources=list(args.get("sources") or []),
                     boundary=args.get("claim_boundary") or "Written, not run on hardware.")


def _project_status(args, project):
    if project is None:
        raise ValueError("project_id is required")
    st = project.status()
    return _envelope(True, f"{st['steps']} steps; {len(st['software_checked'])} checked, {len(st['open'])} open", st)


# ---------------------------------------------------------------------------------------------------- prior art


UA = {"User-Agent": "hardware-splicer-prior-art"}


def _get(url: str, timeout: int = 30) -> str:
    with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=timeout) as resp:  # noqa: S310 - fixed hosts
        return resp.read().decode("utf-8", "replace")


def _boardrepo(query: str, limit: int) -> list[dict[str, Any]]:
    page = _get("https://boardrepo.com/browse?q=" + urllib.parse.quote(query))
    skip = {"brand", "docs", "about", "guides", "_next", "api", "connect", "browse", "contact", "dashboard", "changelog"}
    slugs = []
    for m in re.finditer(r'href="/([a-z0-9_.-]+)/([a-z0-9_.-]+)"', page):
        if m.group(1) not in skip and f"{m.group(1)}/{m.group(2)}" not in slugs:
            slugs.append(f"{m.group(1)}/{m.group(2)}")
    out = []
    for slug in slugs[:limit]:
        entry: dict[str, Any] = {"board": slug, "url": f"https://boardrepo.com/{slug}"}
        try:
            md = _get(f"https://boardrepo.com/{slug}.md")
            for key in ("title", "description"):
                m = re.search(rf'^{key}: "(.*)"$', md, re.M)
                if m:
                    entry[key] = html.unescape(m.group(1))[:160]
            for key, rx in (("copper_layers", r"\| Copper layers \| (\d+)"), ("size", r"\| Size \| ([^|]+)\|"),
                            ("contents", r"## Contents\n\n((?:- .*\n)+)")):
                m = re.search(rx, md)
                if m:
                    entry[key] = m.group(1).strip().replace("\n- ", ", ").lstrip("- ")
        except Exception as exc:  # noqa: BLE001 - one unreadable board must not sink the search
            entry["error"] = type(exc).__name__
        out.append(entry)
    return out


def _github_code(query: str, extension: str, limit: int) -> list[dict[str, Any]]:
    gh = shutil.which("gh")
    if not gh:
        return [{"error": "gh CLI not available"}]
    run = subprocess.run([gh, "search", "code", query, "--extension", extension, "--limit", str(limit), "--json", "repository,path"],
                         capture_output=True, text=True, timeout=60)
    if run.returncode != 0:
        return [{"error": run.stderr.strip()[:200]}]
    hits, licences = json.loads(run.stdout or "[]"), {}
    out = []
    for h in hits:
        repo = h["repository"]["nameWithOwner"]
        if repo not in licences:
            info = subprocess.run([gh, "api", f"repos/{repo}", "--jq", ".license.spdx_id // \"NONE\""], capture_output=True, text=True, timeout=30)
            licences[repo] = info.stdout.strip() or "unknown"
        out.append({"repo": repo, "path": h["path"], "licence": licences[repo], "url": f"https://github.com/{repo}/blob/HEAD/{h['path']}"})
    return out


def _github_repos(query: str, limit: int) -> list[dict[str, Any]]:
    """Whole projects (apps, firmware, robot platforms), most-starred first: prior art that has no KiCad file. GitHub's
    repository search matches description words exactly ("smartphone" misses "smartphones"), so the query's words are
    also tried as topics, which is how OpenBot (topics smartphone, robot) is found."""
    gh = shutil.which("gh")
    if not gh:
        return [{"error": "gh CLI not available"}]
    fields = "fullName,description,stargazersCount,license,pushedAt,url"
    words = [w.lower() for w in re.findall(r"[A-Za-z][A-Za-z0-9-]{3,}", query)][:3]
    runs = [[gh, "search", "repos", query, "--sort", "stars", "--limit", str(limit), "--json", fields]]
    if words:
        runs.append([gh, "search", "repos", "--sort", "stars", "--limit", str(limit), "--json", fields]
                    + [a for w in words for a in ("--topic", w)])
    found: dict[str, dict[str, Any]] = {}
    errors = []
    for cmd in runs:
        run = subprocess.run(cmd, capture_output=True, text=True, timeout=60)
        if run.returncode != 0:
            errors.append(run.stderr.strip()[:200]); continue
        for r in json.loads(run.stdout or "[]"):
            found.setdefault(r["fullName"], {"repo": r["fullName"], "stars": r.get("stargazersCount"),
                                             "licence": (r.get("license") or {}).get("key") or "none", "pushed": (r.get("pushedAt") or "")[:10],
                                             "description": (r.get("description") or "")[:200], "url": r["url"]})
    out = sorted(found.values(), key=lambda r: -(r["stars"] or 0))[:limit]
    if not out and errors:
        return [{"error": "; ".join(errors)}]
    return out


OWN_DIRS = ("docs", "examples", "projects")
URL_RX = re.compile(r"https?://[^\s\"'<>)\]]+")


def _generated_map(f: Path, root: Path) -> bool:
    """The generated capability map repeats every module description, so it would match every query; modules are searched below."""
    rel = f.relative_to(root).as_posix() if root in f.parents else ""
    return rel in ("docs/CAPABILITY_MAP.md", "docs/capability_map.json") or rel.startswith("docs/capability_map/")


def _hs_own(query: str, limit: int) -> list[dict[str, Any]]:
    """What HS has already found: its own docs, examples and project records, and the weekly landscape register.
    Prior findings are worthless if the next project cannot see them (OpenBot was recorded on 2026-11-26 and then
    missed the same day)."""
    words = [w.lower() for w in re.findall(r"[A-Za-z0-9][A-Za-z0-9+_-]{2,}", query)]
    if not words:
        return []
    root = REPO
    files = [f for d in OWN_DIRS for f in (root / d).rglob("*") if f.suffix in (".md", ".json", ".jsonl") and f.is_file()
             and f.stat().st_size < 2_000_000 and not _generated_map(f, root)]
    register = Path(os.path.expanduser("~/.local/share/hs-landscape/register.json"))
    if register.is_file():
        files.append(register)
    hits = []
    for f in files:
        try:
            text = f.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        low = text.lower()
        matched = [w for w in words if w in low]
        if not matched:
            continue
        urls = []
        for m in URL_RX.finditer(text):
            window = low[max(0, m.start() - 300): m.end() + 300]
            if any(w in window for w in matched) and m.group(0) not in urls:
                urls.append(m.group(0))
        name = str(f.relative_to(root)) if root in f.parents else str(f)
        hits.append({"file": name, "matched": matched, "score": len(matched) / len(words), "urls": urls[:12]})
    # HS's own source: every module's name and description, so a capability HS already has is found before it is
    # rebuilt (on 2026-11-26 FEM, thermal review and arm kinematics were called "missing" while 600 modules sat unread)
    pkg = Path(__file__).resolve().parent
    for f in pkg.rglob("*.py"):
        if "__pycache__" in f.parts or f.name == "__init__.py":
            continue
        try:
            head = f.read_text(encoding="utf-8", errors="replace")[:3000]
        except OSError:
            continue
        m = re.search(r'^\s*(?:"""|\'\'\')(.*?)(?:"""|\'\'\')', head, re.S)
        doc = (m.group(1) if m else "").strip()
        text = (f.stem.replace("_", " ") + " " + doc).lower()
        matched = [w for w in words if w in text]
        if matched:
            hits.append({"file": str(f.relative_to(root)) if root in f.parents else str(f), "matched": matched,
                         "score": len(matched) / len(words), "urls": [], "module": f.stem, "about": " ".join(doc.split())[:240]})
    # At an equal score HS's own modules come first: the point is to find what HS can already do, and records and
    # notes that merely mention the words grow with every dated file added.
    hits.sort(key=lambda h: (-h["score"], "module" not in h, -len(h["urls"])))
    return hits[:limit]


def _junk_lookup(args, _project):
    from . import junk_catalogue
    needs = [str(n) for n in (args.get("needs") or [])]
    from .builds import match_donor
    said = [str(n) for n in (args.get("owned") or [])]
    owned = [str((match_donor(n) or {}).get("id") or n) for n in said]
    if not needs and not owned:
        raise ValueError("needs is required: capabilities such as drive_motors, camera, wifi_compute, battery_pack")
    res = junk_catalogue.lookup(needs, owned)
    plan = ", ".join(f"{d['device']} ({'/'.join(d['covers'])})" for d in res["donor_plan"]) or "none"
    problems = [f"no junk in the catalogue gives {n}: buy or build it" for n in res["not_covered_by_junk"]]
    sources = sorted({u for d in res["donor_plan"] for u in d.get("reuse", [])})
    return _envelope(True, f"donors: {plan}", res, problems=problems, sources=sources,
                     boundary="Typical contents of discarded devices; a donor's parts are unknown until it is opened and tested.")


def _splice_map(args, _project):
    from . import splice_ask

    answer = splice_ask.answer(args)
    sources = re.findall(r"https?://[^\s\"']+", json.dumps(answer, ensure_ascii=False))
    # an answer about other devices is no answer to the question: it is said first, and the call is not ok
    return _envelope(True, splice_ask.headline(answer), answer, problems=[answer["why"]] if answer["asked"] == "not mapped" else [], sources=sources, boundary=splice_ask.RULE)


def _prior_art(args, _project):
    query = str(args.get("query") or "").strip()
    if not query:
        raise ValueError("query is required")
    limit = int(args.get("limit") or 8)
    sources = args.get("sources") or ["hs_own", "github_repos", "boardrepo", "github"]
    result: dict[str, Any] = {"query": query}
    if "hs_own" in sources:
        result["hs_own"] = _hs_own(query, limit)
    if "github_repos" in sources:
        result["github_repos"] = _github_repos(query, limit)
    if "boardrepo" in sources:
        result["boardrepo"] = _boardrepo(query, limit)
    if "github" in sources:
        result["github_kicad"] = _github_code(query, str(args.get("extension") or "kicad_sch"), limit)
    ok_lic = ("MIT", "Apache-2.0", "BSD-2-Clause", "BSD-3-Clause", "CC-BY-4.0", "mit", "apache-2.0", "bsd-2-clause", "bsd-3-clause", "cc-by-4.0")
    reusable = [g for g in result.get("github_kicad", []) + result.get("github_repos", []) if g.get("licence") in ok_lic]
    result["reuse_note"] = ("MIT, Apache, BSD and CC BY work can be adopted with attribution; GPL/AGPL/CERN-OHL-S and "
                            "unlicensed ones are reference only or run as separate programs. A published design is not evidence "
                            "that it was built or works. Consumer marketplaces (Shopee, AliExpress, Amazon) are not searched "
                            "here: check them for a finished product too.")
    seen = [u for h in result.get("hs_own", []) for u in h["urls"]]
    return _envelope(True, f"{len(result.get('hs_own', []))} of HS's own records, {len(result.get('github_repos', []))} GitHub projects, "
                     f"{len(result.get('boardrepo', []))} BoardRepo boards, {len(result.get('github_kicad', []))} GitHub KiCad files "
                     f"({len(reusable)} with a reusable licence)", result,
                     sources=["https://boardrepo.com/browse?q=" + urllib.parse.quote(query)] + [g["url"] for g in result.get("github_repos", []) if g.get("url")] + seen[:10])


def _model_search(args, project):
    """Look for an existing 3D model, or take one the search found (see ``model_library`` for what each licence allows)."""
    from . import model_library as ml

    if args.get("take"):
        out = _output_dir(project, "models")
        try:
            got = ml.take(str(args["take"]), out, str(args.get("use") or ml.ADAPT))
        except (ml.Refused, OSError) as exc:
            return _envelope(False, "not taken", {"take": args["take"]}, problems=[str(exc)], boundary=ml.BOUNDARY)
        try:
            got["measured"] = _native_function("model_library", "look", {"path": got["file"]}, timeout=300)
        except (RuntimeError, OSError, subprocess.SubprocessError) as exc:
            got["measured"] = {"opens": False, "why": str(exc)[:200]}
        m = got["measured"]
        problems = [] if m.get("valid") else [f"the file is not one HS could open as a valid closed solid: {m.get('why') or 'its surface has gaps or errors'}"]
        if m.get("plain_block"):
            problems.append("the file is a plain rectangular block, not the shape its name says")
        size = " x ".join(map(str, m["size_mm"])) + " mm" if m.get("size_mm") else "size unknown"
        return _envelope(True, f"took {got['title']} ({size}). Put this credit in the design's files: {got['credit']}", got, problems=problems,
                         sources=[got["page"]], boundary=ml.BOUNDARY)
    if not str(args.get("query") or "").strip():
        raise ValueError("query is required (or take, with an id from an earlier search)")
    res = ml.find(str(args["query"]), args.get("contents") or [], limit=int(args.get("limit") or 12))
    return _envelope(True, f"{len(res['building_blocks'])} ready-made building blocks and {len(res['models'])} models ({res['usable']} HS may use)", res,
                     sources=[m["page"] for m in res["building_blocks"] + res["models"]], boundary=res["claim_boundary"])


def _read_board(args, _project):
    slug = str(args.get("board") or "")
    if not re.fullmatch(r"[a-z0-9_.-]+/[a-z0-9_.-]+", slug):
        raise ValueError("board must be handle/slug as listed by hs_prior_art_search")
    md = _get(f"https://boardrepo.com/{slug}.md")
    return _envelope(True, f"read {slug}", {"board": slug, "markdown": md[: int(args.get("max_chars") or 6000)]},
                     sources=[f"https://boardrepo.com/{slug}"])


# ---------------------------------------------------------------------------------------------------- sizing and checks


def _arm(args, _project):
    from . import arm_actuator_sizing as aas
    links = [float(x) for x in args["links_mm"]]
    rows = aas.cited_servo_rows(float(args["supply_v"]))
    res = aas.pick(links, float(args["payload_kg"]), float(args.get("safety_factor", 1.5)), rows,
                   float(args["max_stall_share"]), args.get("link_g_per_m"))
    problems = [f"joint {j['joint']}: {j['status']}" for j in res["joints"] if j["status"] != "picked"]
    return _envelope(res["feasible"], "feasible" if res["feasible"] else "no cited actuator holds every joint", res,
                     problems=problems, sources=[r["source"] for r in rows], boundary=res["claim_boundary"])


def _drive(args, _project):
    from . import drive_sizing
    res = drive_sizing.size(float(args["mass_kg"]), float(args["wheel_mm"]), int(args.get("driven", 2)), float(args["speed_m_s"]),
                            float(args.get("slope_deg", 0)), **{k: float(args[k]) for k in ("crr", "accel_m_s2") if k in args})
    best = res["passing"][0] if res["passing"] else None
    summary = (f"{len(res['passing'])} of {res['options_checked']} gearmotor options pass; best {best['family']} {best['ratio']}:1"
               if best else "no cited gearmotor passes")
    return _envelope(bool(best), summary, res, problems=[] if best else ["no cited gearmotor meets speed, torque and current limits"],
                     sources=res["sources"], boundary=res["claim_boundary"])


def _propulsion(args, _project):
    from . import propulsion_check
    res = propulsion_check.check_propulsion(args["spec"], args.get("table"))
    return _envelope(True, f"{res['summary']['errors']} errors, {res['summary']['warnings']} warnings", res,
                     problems=_findings_problems(res), sources=[str(res.get("table", {}).get("source") or "")], boundary=res["claim_boundary"])


def _pick_propulsion(args, _project):
    from . import propulsion_check
    res = propulsion_check.pick(args["spec"])
    best = res["passing"][0] if res["passing"] else None
    summary = (f"{len(res['passing'])} of {res['options_checked']} cited motor and prop options pass; best {best['motor']} with "
               f"{best['prop']}, {best['hover_time_min']} min hover ({best['hover_power_method']})" if best else "no cited motor and prop passes")
    return _envelope(bool(best), summary, res, problems=[] if best else ["no cited motor and prop meets the mass, fit, voltage and limits"],
                     sources=res["sources"], boundary=res["claim_boundary"])


def _krt_route(args, project):
    from . import krt_route
    pcb = Path(str(args["pcb"])).expanduser()
    from .state_paths import scratch_dir
    out_dir = _output_dir(project, "pcb/krt_route") if (project is not None or os.environ.get("HARDWARE_SPLICER_AGENT_DESIGN_OUTPUT") == "1") else Path(scratch_dir()) / "krt_route" / pcb.stem
    out_dir.mkdir(parents=True, exist_ok=True)
    out_pcb = out_dir / f"{pcb.stem}_routed.kicad_pcb"
    try:
        res = krt_route.route_with_krt(pcb, out_pcb, power_widths=args.get("power_widths"), rules=args.get("rules"))
    except krt_route.KrtRouteError as exc:
        return _envelope(False, str(exc), None, problems=[str(exc)], boundary=krt_route.BOUNDARY)
    return _envelope(True, f"routed {out_pcb.name} in {res['seconds']} s", res, boundary=res["claim_boundary"])


def _route_copper(args, project):
    from . import copper_route
    pcb = Path(str(args["pcb"])).expanduser()
    from .state_paths import scratch_dir
    out = _output_dir(project, "pcb/copper_route") if (project is not None or os.environ.get("HARDWARE_SPLICER_AGENT_DESIGN_OUTPUT") == "1") else Path(scratch_dir()) / "copper_route" / pcb.stem
    try:
        res = copper_route.route_with_copper(pcb, out, ignore_nets=args.get("ignore_nets"))
    except copper_route.CopperRouteError as exc:
        return _envelope(False, str(exc), {"error": str(exc)}, problems=[str(exc)])
    problems = [] if res["complete"] else [f"{res['unrouted_after']} connections unrouted, {res['drc_errors']} DRC errors after Copper"]
    return _envelope(res["complete"], f"Copper routed {res['unrouted_before']} connections, {res['unrouted_after']} left, "
                     f"{res['drc_errors']} DRC errors, {res['vias_added']} vias ({res['kicad_format']} board)", res, problems=problems,
                     sources=["https://github.com/claynicholson/copper-kicad-mcp"], boundary=res["claim_boundary"])


def _rocker_bogie(args, _project):
    from . import rocker_bogie
    res = rocker_bogie.analyse(args["spec"])
    climb = ", ".join(f"mu {mu}: {c['max_step_mm']} mm" for mu, c in res["step_climb"].items())
    best = ((res.get("drive") or {}).get("options") or [None])[0]
    summary = f"wheel shares {res['share_of_side_weight']}; step climb {climb}" + (
        f"; best drive {best['family']} {best['ratio']}:1 at {best['step_torque_share_of_stall']} of stall on the step" if best else "")
    return _envelope(True, summary, res, problems=res["problems"], sources=(res.get("drive") or {}).get("sources", []),
                     boundary=res["claim_boundary"])


def _step_fit(args, project):
    path = _readable(str(args["step"]), project)
    res = _native_function("step_fit", "analyse", {"step": str(path), "near": float(args.get("near_mm", 2.0)),
                                                   "density": args.get("density_g_cm3") or {}})
    s = res["summary"]
    overlaps = [p for p in (res.get("fit") or {}).get("pairs", []) if p.get("kind") == "overlap"]
    problems = [f"{p['a']} overlaps {p['b']} by {p.get('overlap_mm3')} mm3" for p in overlaps]
    for gap in (res.get("fit") or {}).get("not_computed", []):
        if gap.get("what") == "knife edge":
            problems.append(f"{gap['parts'][0]} has a knife edge near {gap.get('near_mm')} mm: {gap['why']}")
        elif gap.get("what") == "overlap volume":
            problems.append(f"overlaps not measured for {', '.join(gap['parts'])}: {gap['why']} "
                            "(a part touching only these can show as loose)")
    return _envelope(True, f"{s['parts']} parts, {s['overlaps']} overlaps, {s['tight']} tight gaps, {s['loose']} loose parts, size {s.get('size_mm')} mm",
                     res, problems=problems, boundary=res["claim_boundary"])


def _external_tools(args, _project):
    from . import external_tools
    rows = external_tools.tools(args.get("role"), args.get("status"))
    s = external_tools.summary()
    return _envelope(True, f"{len(rows)} of {s['tools']} outside tools" + (f" ({args['role']})" if args.get("role") else ""),
                     {"summary": s, "tools": rows}, boundary="A registry of outside tools and their measured results; it authorises nothing.")


def _trace_current(args, project):
    from . import trace_capacity
    res = trace_capacity.check_routed(_readable(str(args["pcb"]), project), args["net_currents_a"],
                                      max_rise_c=float(args.get("max_rise_c", 20)), copper_um=float(args.get("copper_um", 35)))
    worst = max(res["nets"], key=lambda r: r["worst_rise_c"], default=None)
    summary = f"{len(res['nets'])} nets checked" + (f"; hottest {worst['net']} +{worst['worst_rise_c']} C at {worst['current_a']:g} A" if worst else "")
    problems = [f["message"] for f in res["findings"] if f["severity"] == "warning"]
    return _envelope(not problems, summary, res, problems=problems, boundary=res["claim_boundary"])


def _fet_switching_loss(args, _project):
    from . import fet_switching_loss
    res = fet_switching_loss.estimate(args["fet"], args["driver"], vin_v=float(args["vin_v"]), current_a=float(args["current_a"]),
                                      f_khz=float(args["f_khz"]), vout_v=args.get("vout_v"), ambient_c=float(args.get("ambient_c", 40)))
    problems = [res["message"]] + res["notes"] if res["verdict"] != "ok" else []
    return _envelope(res["verdict"] == "ok", res["message"], res, problems=problems, boundary=res["claim_boundary"])


def _firmware_compile(args, project):
    from . import firmware_compile
    base = _base(project)
    res = firmware_compile.compile_sketch(_resolve_in(args["sketch"], base), str(args["fqbn"]))
    if res.get("compiled"):
        summary = f"compiles for {res['fqbn']}" + (f": flash {res['flash_share']:.0%}, RAM {res['ram_share']:.0%}" if "flash_share" in res and "ram_share" in res else "")
    else:
        summary = res["problems"][0]
    return _envelope(res["ok"], summary, res, problems=res["problems"] + res.get("warnings", []),
                     boundary=res.get("claim_boundary", "Compile only."))


def _firmware_sim(args, project):
    from . import firmware_sim
    base = _base(project)
    res = firmware_sim.simulate(args, base)
    if "checks" in res:
        passed = sum(1 for r in res["checks"] if r["ok"])
        summary = f"ran {res['seconds']:g} s on a simulated {res['mcu']}: {passed} of {len(res['checks'])} checks pass"
        if temp := (res.get("plant") or {}).get("temp_c"):
            summary += f"; the process went from {temp['min']:g} to {temp['max']:g} C and ended at {temp['end']:g} C"
    else:
        summary = res["problems"][0]
    return _envelope(res["ok"], summary, res, problems=res["problems"],
                     boundary=res.get("claim_boundary", "Simulated chip only."))


def _linear_axis(args, _project):
    from . import linear_axis
    try:
        res = linear_axis.size(args)
    except (KeyError, ValueError) as exc:
        msg = f"linear axis spec: {exc}"
        return _envelope(False, msg, {"error": msg}, problems=[msg])
    summary = (f"{res['travel_per_step_um']:g} um a step, {res['force_at_full_current_n']:g} N at full current"
               + (f", {res['volume_per_step_nl']:g} nL a step" if "volume_per_step_nl" in res else "")
               + (f"; stall limit needs {res['force_limit']['driver_current_a']:g} A" if "force_limit" in res else ""))
    return _envelope(res["ok"], summary, res, problems=res["problems"] + res["warnings"],
                     boundary="First-order power-screw and stepper model; friction and torque curve are inputs, not measured.")


def _screw_drive(args, _project):
    from . import screw_drive
    try:
        res = screw_drive.size(args)
    except (KeyError, ValueError, TypeError) as exc:
        msg = f"screw drive spec: {exc}"
        return _envelope(False, msg, {"error": msg}, problems=[msg])
    if res["ok"]:
        summary = f"screw drive holds: {len(res['warnings'])} warnings"
    else:
        summary = res["problems"][0]
    return _envelope(res["ok"], summary, res, problems=res["problems"] + res["warnings"],
                     boundary="Handbook formulas (Euler buckling, whirl, L10 nut life, nut pressure, motor and brake "
                              "torque); the catalogue ratings are inputs, not checked against the vendor.")


def _steel_section(args, _project):
    from . import steel_section
    try:
        res = steel_section.properties(args)
    except (KeyError, ValueError, TypeError) as exc:
        msg = f"steel section: {exc}"
        return _envelope(False, msg, {"error": msg}, problems=[msg])
    summary = (f"{args.get('kind')}: A {res['area_mm2']:g} mm2, I {res['i_mm4']:g} mm4, Z {res['z_mm3']:g} mm3, "
               f"{res['kg_per_m']:g} kg/m")
    return _envelope(True, summary, res, boundary="Thin-wall section formulas from the stated dimensions; root radii "
                                                  "and corner radii ignored (slightly conservative).")


def _circuit_acceptance(args, project):
    from . import circuit_acceptance
    base = _base(project)
    design = Path(args["design"])
    if not design.is_absolute():
        design = base / design
    if not design.is_file():
        msg = f"no netlist at {design}"
        return _envelope(False, msg, {"error": msg}, problems=[msg])
    lint = circuit_acceptance.lint_design(design.read_text(encoding="utf-8", errors="replace"))
    if lint:
        return _envelope(False, lint[0], {"lint": lint}, problems=lint)
    res = circuit_acceptance.run(design, args["scenarios"], rules=args.get("rules"),
                                 timeout_s=int(args.get("timeout_s", circuit_acceptance.DEFAULT_TIMEOUT_S)))
    return _envelope(res["ok"], res["summary"], res, problems=res["problems"],
                     boundary="ngspice transient with HS's behavioural world parts (relays, contactors, breakers, "
                              "supplies, loads); not a substitute for a wired bench test.")


def _prism_route_metrics(args, project):
    from . import prism_route_metrics as prm
    proj_path = _readable(str(args["project"]), project)
    raw_skew = args.get("max_diff_skew_mm")
    max_skew = float(raw_skew) if raw_skew is not None else None
    try:
        res = prm.extract_prism_route_metrics(
            proj_path, source_root=proj_path.parent, max_diff_skew_mm=max_skew,
            interface_class=args.get("interface_class") or None, pair_classes=args.get("pair_classes") or None,
        )
    except prm.PrismMetricsError as exc:
        return _envelope(False, str(exc), {"error": str(exc)}, problems=[str(exc)], boundary=prm.BOUNDARY)
    s = res["summary"]
    summary = (
        f"{s['nets_count']} nets, {s['total_route_length_mm']} mm copper, {s['total_vias']} vias, "
        f"{s['differential_pairs_checked']} diff pairs ({s['skew_warnings']} skew warnings"
        + (f", {s['skew_observations']} observations" if s.get("skew_observations") else "") + ")"
    )
    problems = [f["message"] for f in res["findings"] if f["severity"] == "warning"]
    return _envelope(
        not problems,
        summary,
        res,
        problems=problems,
        sources=["https://github.com/krishna-swaroop/KiCAD-Prism"],
        boundary=res["claim_boundary"],
    )


def _atlas_intake(args, project):
    """Verify a Cite-Refinery lead packet and sort its tools into integrated, known candidates and new leads."""
    import json as _json
    from . import atlas_handoff_intake as intake
    path = _readable(str(args["packet"]), project)
    try:
        packet = _json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        return _envelope(False, f"cannot read {path.name}: {exc}", {"error": str(exc)}, problems=[str(exc)])
    res = intake.ingest_atlas_handoff(packet, expected_target=args.get("target", "Hardware-Splicer") or None,
                                      max_age_days=float(args.get("max_age_days", 7.0)),
                                      allow_stale=bool(args.get("allow_stale", False)))
    boundary = "A lead packet is a reference: it promotes no engineering claim and authorises no fabrication or power-on."
    if not res["ok"]:
        return _envelope(False, "packet rejected: " + "; ".join(res["errors"]), res, problems=res["errors"], boundary=boundary)
    s = res["summary"]
    summary = (f"{s['already_integrated']} already integrated, {s['known_candidates']} known candidates, "
               f"{s['new_untested_leads']} new leads to test")
    return _envelope(True, summary, res, problems=res.get("warnings") or [], boundary=boundary)


def _join_check(module, args, say):
    """Run one of the checks on joined devices: the arguments are its spec, and a spec it cannot read is an answer, not a crash."""
    try:
        res = module.check({k: v for k, v in args.items() if k != "project_id"})
    except (KeyError, TypeError, ValueError) as exc:
        msg = f"the figures given do not make a case: {f'{exc} is missing' if isinstance(exc, KeyError) else exc}"
        return _envelope(False, msg, {"error": msg}, problems=[msg])
    return _envelope(res["ok"], say(res), res, problems=res["problems"], boundary=res["claim_boundary"])


def _delay_chain(args, _project):
    from . import delay_chain
    return _join_check(delay_chain, args, lambda r: "; ".join(f"{c['name']}: {c['least_ms']:.0f} to {c['most_ms']:.0f} ms" for c in r["chains"]))


def _shared_supply(args, _project):
    from . import shared_supply
    return _join_check(shared_supply, args, lambda r: "; ".join(f"{m['mode']}: {m['source_w']:g} W" for m in r["modes"]))


def _projected_light(args, _project):
    from . import projected_light
    return _join_check(projected_light, args, lambda r: f"{r['straightened']['width_m']:.2f} m wide when straight" + (f", {r['light']['mean_lux']:.0f} lux" if "light" in r else ""))


def _tip_over(args, _project):
    from . import tip_over
    return _join_check(tip_over, args, lambda r: f"tips at {r['weakest_push']['push_to_tip_n']:.0f} N or a {r['weakest_slope']['tips_at_slope_deg']:.1f} degree slope")


def _web_part(args, project):
    from . import web_part_check
    start = str(args.get("start") or "index.html")
    try:
        page = _readable(str(Path(str(args["app"])) / start), project)
    except (KeyError, ValueError, FileNotFoundError) as exc:
        return _envelope(False, f"no page to open: {exc}", None, problems=[f"no page to open: {exc}"])
    spec = {k: v for k, v in args.items() if k not in ("picture", "browser_args")} | {"app": str(page.parents[len(Path(start).parts) - 1]), "start": start}
    return _join_check(web_part_check, spec, lambda r: f"opened {len(r['screens'])} times and pressed" if r["tested"] else "read, not opened")


def _travel_check(args, project):
    model = _readable(str(args["model"]), project)
    try:
        res = _native_function("assembly_travel", "check", {"model": str(model), **{k: args[k] for k in ("moves", "steps", "pairs", "leave_out") if args.get(k) is not None}})
    except RuntimeError as exc:
        return _envelope(False, str(exc), {"error": str(exc)}, problems=[str(exc)])
    return _envelope(res["ok"], f"{len(res['travel'])} moves, {sum(1 for r in res['travel'] if r['clash_positions'])} run into something", res, problems=res["problems"], boundary=res["claim_boundary"])


def _energy(args, _project):
    from . import energy_budget
    res = energy_budget.check_energy(args["spec"])
    return _envelope(True, f"{res['summary']['errors']} errors, {res['summary']['warnings']} warnings", res,
                     problems=_findings_problems(res), boundary=res["claim_boundary"])


def _price(args, _project):
    from . import jlcparts_lookup, price_evidence
    shop = str(args.get("shop") or "lcsc").lower()
    if shop != "lcsc":
        try:
            hits = price_evidence.search(shop, str(args.get("query") or ""), int(args.get("limit", 5)))
        except OSError as exc:
            return _envelope(False, f"{shop} did not answer", [], problems=[f"{shop} did not answer: {exc}. Declare the price an estimate if no shop can be asked."])
        hits = [{**h, "page": h["url"]} for h in hits]
        return _envelope(bool(hits), f"{len(hits)} products", hits, problems=[] if hits else [f"{shop} has nothing for these words; try fewer, or Chinese ones"],
                         boundary="Prices in NT$ (ntd: lowest and highest variant; variants: what each costs, name the one you mean in the line's item), without delivery: every seller charges it once (delivery_ntd), so fewer sellers cost less. " + price_evidence.BOUNDARY)
    if args.get("lines"):
        res = jlcparts_lookup.price_bom(list(args["lines"]), boards=int(args.get("boards", 1)))
        problems = [f"not found: {m.get('query') or m.get('lcsc')}" for m in res["not_found"]]
        notes = [f"{','.join(l.get('refs', []))}: keyword match {l['lcsc']} {l['mpn']}, check: {l['description']}"
                 for l in res["lines"] if l["match"].startswith("keyword")]
        res["check_these"] = notes
        return _envelope(True, f"US${res['per_board_usd']} per board ({res['boards']} boards), {len(res['not_found'])} not found", res,
                         problems=problems, sources=[jlcparts_lookup.SOURCE], boundary=res["claim_boundary"])
    hits = jlcparts_lookup.search(str(args["query"]), limit=int(args.get("limit", 5)), qty=int(args.get("qty", 1)))
    hits = [{**h, "page": f"https://www.lcsc.com/product-detail/{h['lcsc']}.html"} for h in hits]
    return _envelope(bool(hits), f"{len(hits)} parts", hits, problems=[] if hits else ["no JLCPCB part matches"],
                     sources=[jlcparts_lookup.SOURCE])


REVIEW_NAMES = {"kicad_erc": "KiCad ERC", "kicad_happy": "kicad-happy", "model_read": "model read"}


def _review_schematic(args, project):
    """HS's rules plus, by default, KiCad's ERC and kicad-happy: on the held-out benchmark the three together caught
    14 of 35 real bugs against 9 for the best alone, so the combined review is the default; also: [] runs HS's alone.
    model_read is opt-in: on a later 61-bug set it caught 29 and the three others 20 together (36 with it), but it spends model usage."""
    from . import kicad_design_review
    wanted = args["also"] if "also" in args else list(kicad_design_review.ALSO)
    also = tuple(a for a in (wanted or []) if a in kicad_design_review.ALSO)
    schematic = _readable(str(args["schematic"]), project)
    res = kicad_design_review.review_schematic(schematic, args.get("mates"), also)
    short = ask = None
    settle = "settle" in (wanted or [])
    reading = "model_read" in (wanted or []) and not settle
    if also or reading:
        from . import circuit_check
        ask, why = circuit_check.fresh_claude() if reading else (None, "not asked for: put model_read in also")
        short = circuit_check.check(schematic, done=res.get("also"), ask=ask, not_asked=why)
        res["circuit_check"] = short
    if settle or (reading and ask is None):
        # Asked for by name only: it spends model usage, and its findings are a model's judgement on verified connections.
        from . import kicad_model_review
        pcb = schematic.with_suffix(".kicad_pcb")
        try:
            read = kicad_model_review.review_schematic(schematic, board_path=pcb if pcb.is_file() else None,
                                                       settle=settle)
        except (kicad_design_review.KicadReviewError, OSError) as exc:
            read = {"ran": False, "why": str(exc)[:200], "findings": []}
        res.setdefault("also", {})["model_read"] = read
    findings = res.get("findings", [])
    problems = [f"{f.get('rule')}: {f.get('message') or f.get('detail')}" for f in findings if f.get("severity", "error") == "error"]
    parts = [f"HS {len(findings)} findings"]
    if short:
        stops = [f for f in short["lines"] if f["tier"] == "stop"]
        problems = [f"{f['says']} (found by {', '.join(f['found_by'])})" for f in stops] + [p for p in problems if not any(f["says"] in p for f in stops)]
        parts.insert(0, f"{len(stops)} to stop and look at, {short['counts']['look']} worth a look")
    if known := (res.get("voltage_limits") or {}).get("says"):
        parts.insert(1 if short else 0, known)  # "0 to stop" must not stand alone where nobody knew what the parts stand
        parts += [f"{r['check']} not run ({r['why']})" for r in short["not_run"] if r["check"] in ("akcli", "pcbkit")]
    for name, other in (res.get("also") or {}).items():
        label = REVIEW_NAMES.get(name, name)
        if not other.get("ran"):
            parts.append(f"{label} not run ({other.get('why')})")
            continue
        counts = other.get("counts") or {}
        if name == "model_read":
            parts.append(f"{label} {counts.get('upheld', 0)} upheld on a second look, {counts.get('disputed', 0)} disputed, "
                         f"{counts.get('dropped_unverified', 0)} dropped for citing connections the netlist lacks")
            # Every settled finding keeps this check open on the project until a later run no longer raises it,
            # unless the board files or proof clear it (finding_evidence.holds_open): a defect wrongly called fine
            # reaches the built board, a finding wrongly held open costs a person a look. Unsettled, an upheld finding
            # holds it open.
            from .finding_evidence import holds_open
            for f in other.get("findings", []):
                settled_f = f.get("settled")
                verdict = (settled_f or {}).get("verdict")
                if settled_f and holds_open(settled_f):
                    tag = {"confirmed defect": "confirmed defect", "failed on the bench": "failed on the bench",
                           "unconfirmed": "unconfirmed, look at it"}.get(verdict, f"{verdict}, look at it")
                    check = settled_f.get("bench_check") or {}
                    test = (f" (bench check: {check['measure']}; passes if {check['pass_if']})"
                            if check.get("measure") and check.get("pass_if") else "")
                    problems.append(f"{label}: {tag}: {f.get('title')}{test}")
                elif not settled_f and f.get("standing") == "upheld":
                    problems.append(f"{label}: {f.get('title')}")
            settled = [(f.get("settled") or {}).get("verdict") for f in other.get("findings", []) if f.get("settled")]
            if settled:
                parts.append("settled on verified sources: " + ", ".join(f"{settled.count(v)} {v}" for v in dict.fromkeys(settled)))
            continue
        parts.append(f"{label} " + ", ".join(f"{n} {sev}{'s' if n != 1 else ''}" for sev, n in counts.items()))
        problems += [f"{label} {f.get('rule') or f.get('type')}: {f.get('message')}" for f in other.get("findings", [])
                     if f.get("severity") == "error"]
    return _envelope(True, "; ".join(parts), res, problems=problems)


def _lint_board_design(args, project):
    from . import design_lint
    res = design_lint.lint(args["design"])
    room = res.get("fit") or {}
    summary = (f"{args['design'].get('name', 'design')}: " + ("ready for hs_component_board" if res["ok"] else
               f"{len(res['problems'])} problem(s) at the {res.get('stage', 'design')} stage")
               + (f"; parts cover {room['fill']:.0%} of the board" if room else ""))
    return _envelope(res["ok"], summary, res, problems=list(res["problems"]),
                     boundary="Names, pins, pads, KiCad's read-back netlist, ERC and board fill only. It does not judge the "
                              "circuit: review the built schematic with hs_component_board's review option.")


def _check_design_brief(args, project):
    from . import brief_check
    res = brief_check.check(args["brief"], args["design"], notes=args.get("notes") or "")
    if not res.get("ran"):
        return _envelope(False, f"brief check did not run: {res.get('why')}", res, problems=[str(res.get("why"))],
                         boundary=res["claim_boundary"])
    c = res["counts"]
    open_rows = [f"{r['status'].replace('_', ' ')}: {r['requirement']} ({r['why']})" for r in res["requirements"]
                 if r["status"] == "not_met"]
    return _envelope(res["ok"], f"{c['met']} requirement(s) met, {c['not_met']} not met, {c['cannot_tell']} cannot be told "
                     f"from the design", res, problems=open_rows, boundary=res["claim_boundary"])


def _read_request(args, project):
    from . import prompt_to_job, request_reader
    text = str(args["request"])
    reading = request_reader.read(text, model=str(args.get("model") or "neon"), account=str(args.get("account") or ""))
    rec = request_reader.reconcile(prompt_to_job.scope_prompt(text), reading)
    res = {"reading": reading, "reconciled": rec}
    if not reading.get("ran"):
        return _envelope(False, f"the request was not read: {reading.get('why')}", res, problems=[str(reading.get("why"))],
                         boundary=reading["claim_boundary"])
    open_rows = [f"{r['field']}: the pattern reader has {r['pattern']!r}, the model {r['model']!r}"
                 + (f" (\"{r['quote']}\")" if r.get("quote") else "") for r in rec["open"]]
    open_rows += [f"{u.get('field') or u['fact']['kind']}: {u['why']}" for u in rec["unreadable"]]
    return _envelope(True, f"{len(reading['facts'])} fact(s) kept, {len(reading['dropped'])} dropped; "
                     f"{len(rec['settled'])} field(s) settled, {len(rec['open'])} open", res, problems=open_rows,
                     boundary=reading["claim_boundary"])


def _component_board(args, project):
    from . import component_board_pipeline as cbp
    spec = args["design"]
    stages = tuple(args.get("stages") or ["schematic"])
    out = _output_dir(project, f"boards/{spec['name']}")
    res = cbp.run(spec, out, stages=stages)
    res["files_in_project"] = _files_under(out, project)
    problems = list(res["problems"])
    summary = f"{spec['name']}: " + ", ".join(f"{k} {'ok' if v['ok'] else 'FAILED'}" for k, v in res["stages"].items())
    review = args.get("review") or []
    sch = (res["stages"].get("schematic") or {}).get("schematic")
    if review and sch and Path(sch).is_file():
        # The board HS just drew is reviewed like any other: with "settle", a confirmed defect, or an upheld finding the
        # evidence cannot clear, keeps this board open until it is fixed and built again.
        rel = str(Path(sch).relative_to(project.root)) if project and project.root in Path(sch).parents else sch
        checked = _review_schematic({"schematic": rel, "also": list(review)}, project)
        res["review"] = checked["result"]
        problems += [f"review: {p}" for p in checked["problems"]]
        summary += f"; review: {checked['summary']}"
    return _envelope(res["ok"], summary, res, problems=problems,
                     boundary="Schematic, layout and files checked in software only; nothing fabricated, assembled or powered.")


def _capability_search(args, _project):
    """HS's own modules, from the generated capability map: search by words, or show one module's wiring."""
    from . import capability_map as cmap
    if not IS_CHECKOUT:
        raise ValueError("the capability map is built from a source checkout (its tests, scripts and docs); this is an "
                         "installed copy. Set HARDWARE_SPLICER_REPO_ROOT to a checkout to search it")
    m = cmap.build()
    if args.get("module"):
        rows = {r["module"]: r for r in m["rows"]}
        row = rows.get(str(args["module"]))
        if row is None:
            raise ValueError(f"no module {args['module']}; search with query first")
        keep = ("module", "area", "status", "direct", "tool", "lines", "tests", "test_files", "importers", "imports", "scripts", "about")
        return _envelope(True, f"{row['module']}: {row['status']}, {row['tests']} tests", {k: row[k] for k in keep})
    words = re.findall(r"[A-Za-z0-9_]{2,}", str(args.get("query") or ""))
    if not words:
        raise ValueError("query (words) or module is required")
    hits = [{k: r[k] for k in ("module", "area", "status", "tool", "tests", "lines", "about")}
            for r in cmap.find(m, words, int(args.get("limit") or 15))]
    unshipped = [h["module"] for h in hits if h["status"] != "product"]
    return _envelope(True, f"{len(hits)} HS modules match" + (f"; {len(unshipped)} not reached by any shipped entry point" if unshipped else ""),
                     {"matches": hits, "status_meaning": cmap.STATUS_MEANING},
                     boundary="A module's description is its author's claim; tests and reach are measured from the code.")


def _device_review(args, _project):
    from . import device_engineering, device_plan
    spec = args.get("spec")
    if spec is None and args.get("example"):
        examples = device_plan.example_specs()
        if args["example"] not in examples:
            raise ValueError(f"no example {args['example']!r}; examples: {', '.join(sorted(examples))}")
        spec = examples[args["example"]]
    if spec is None:
        raise ValueError("spec (a device spec) or example is required; examples: " + ", ".join(sorted(device_plan.example_specs())))
    repaired = []
    plan = device_plan.build_device_plan(spec)
    if plan["counts"]["errors"]:
        # the planner's own suggestions are candidate repairs: apply the first of each, re-plan, and hand the result back
        from .device_suggestions import apply_first_suggestions
        candidate = spec
        for _ in range(6):
            errors = [f"{f['rule']}: {f.get('message', '')}" for f in plan["findings"] if f["severity"] == "error"]
            if not errors:
                break
            repaired.append(errors)
            candidate, changed = apply_first_suggestions(candidate, plan)
            if not changed:
                break
            plan = device_plan.build_device_plan(candidate)
        if plan["counts"]["errors"]:
            raise ValueError("the device plan has errors the planner's suggestions do not fix: "
                             + "; ".join(f"{f['rule']}: {f.get('message', '')}" for f in plan["findings"] if f["severity"] == "error"))
        spec = candidate
    res = device_engineering.build_engineering_review(spec)
    over = [c for d in res["domains"] for c in d["checks"] if c["status"] == device_engineering.EXCEEDS]
    if repaired:
        res = {**res, "suggested_spec": spec, "repaired_errors": repaired[0]}
    counts = res["counts"]
    return _envelope(True, ", ".join(f"{v} {k}" for k, v in counts.items()), res,
                     problems=[f"{c['title']}: {c['summary']}" for c in over]
                     + ([f"the given spec had {len(repaired[0])} plan errors; this review is of suggested_spec, the planner's "
                         "first suggestions applied: re-run with it as spec to accept it"] if repaired else []),
                     sources=[i.get("url") or i.get("source") or "" for i in res["sourced_inputs"] if i.get("url") or i.get("source")],
                     boundary=device_engineering.AUTHORITY)


def _route_economics(args, _project):
    """Per-unit expected value of each route for one candidate asset (salvage and resell, refurbish, part out...)."""
    from . import commercial_value_routing as cvr
    res = cvr.evaluate_commercial_case(dict(args["case"]))
    routes = res.get("routes") or []
    problems = [f"{r.get('route_id')}: {e}" for r in routes for e in (r.get("errors") or [])]
    best = res.get("best_screening_route")
    priced = {r.get("route_id"): r.get("net_value") for r in routes}
    return _envelope(True, f"best screening route {best}; net value per unit {priced}", res, problems=problems,
                     boundary="Screening only: unconfirmed prices and success probabilities stay HYPOTHESIS; no purchase, "
                              "build or sale is authorized, and currencies are never converted.")


def _what_can_i_build(args, _project):
    """Salvage first, at bench scale: which devices the parts already on hand make, and the one part that unlocks most."""
    from . import device_lab
    have = [str(h) for h in (args.get("have") or [])]
    if not have:
        raise ValueError("have is required: device-planner module ids such as esp32-devkitc-v4, adafruit-bh1750-stemma-qt")
    res = device_lab.what_can_i_build(have)
    return _envelope(True, f"{len(res['ready'])} ready to build, {len(res['one_part_away'])} one part away", res,
                     boundary="Plans with no errors or warnings in software; a salvaged module works only once tested.")


def _device_lab(args, project):
    """Pack a device spec into a lab folder on the project: plan, engineering review, case files, firmware, status ladder."""
    from . import device_lab, device_plan
    spec = args.get("spec")
    if spec is None and args.get("example"):
        spec = device_plan.example_specs()[str(args["example"])]
    if spec is None:
        raise ValueError("spec (a device spec, e.g. hs_device_review's suggested_spec) or example is required")
    name = re.sub(r"[^a-z0-9_-]+", "-", str(args.get("name") or "device").lower())
    out = _project_path(project, f"lab/{name}")
    res = device_lab.build_lab(spec, out, host_test=bool(args.get("host_test")))
    files = sorted(str(p.relative_to(project.root)) for p in out.rglob("*") if p.is_file())
    return _envelope(True, f"lab pack with {len(files)} files; status {res.get('status')}", {**res, "files_in_project": files},
                     boundary=res.get("claim_boundary"))


def _check_board_parts(args, project):
    """Every LCSC-coded part on a KiCad board against LCSC's own listing: package and value mismatches, missing codes."""
    from . import distributor_check
    from .state_paths import scratch_dir
    path = _readable(str(args["board"]), project)
    if path.suffix not in (".net", ".kicad_sch"):
        raise ValueError("board must be a KiCad netlist (.net) or schematic (.kicad_sch)")
    cache = scratch_dir() / "lcsc-records.json"
    cache.parent.mkdir(parents=True, exist_ok=True)
    res = distributor_check.check_netlist(path, distributor_check.lcsc_fetcher(cache, offline=bool(args.get("offline"))))
    problems = [f"{f['rule']}: {', '.join(f['components'])}: {f['message']}" for f in res["findings"] if f["severity"] == "error"]
    return _envelope(True, f"{res['parts_with_codes']} parts with LCSC codes checked, {len(problems)} errors", res, problems=problems,
                     sources=["https://www.lcsc.com"], boundary=res.get("claim_boundary"))


def _import_eagle_module(args, project):
    """Draft a device-planner module from a maker's Eagle board, pinned to the commit it was read from."""
    from . import eagle_board_import
    path = _readable(str(args["brd"]), project)
    draft = eagle_board_import.draft_entry(path.read_bytes(), module_id=str(args["module_id"]), url=str(args["url"]),
                                           name=str(args.get("name") or ""), kind=str(args.get("kind") or "i2c_breakout"),
                                           mirror=bool(args.get("mirror")))
    gaps = (draft.get("draft") or {}).get("gaps") or []
    return _envelope(True, f"draft {args['module_id']}: geometry from the board file, {len(gaps)} gaps", draft,
                     problems=[f"fill from a cited page: {g['field']}: {g['reason']}" for g in gaps],
                     sources=[str(args["url"])], boundary="Geometry only, from the maker's file; electrical facts must be cited "
                                                           "before the entry joins the module library.")


def _record_outcome(args, project):
    """A measured sale or job on the project's append-only outcome ledger, beside hs_route_economics' estimates."""
    from . import commercial_outcomes as co
    if project is None:
        raise ValueError("project_id is required: the outcome ledger is kept on the project")
    path = _project_path(project, "commercial") / "outcomes.json"
    ledger = json.loads(path.read_text()) if path.is_file() else {"schema_version": co.SCHEMA, "transactions": []}
    res = co.append_outcome(ledger, dict(args["transaction"]))
    if res.get("status") == "RECORDED":
        path.write_text(json.dumps(res["ledger"], indent=1, ensure_ascii=False))
    return _envelope(res.get("status") == "RECORDED", f"{res.get('status')}: {len((res.get('ledger') or ledger)['transactions'])} "
                     "transactions on the ledger", res, problems=list(res.get("errors") or []),
                     boundary="Only receipts and settled payments count as measured; estimates are never upgraded.")


def _salvage_resources(args, project):
    """Donors on the linked design project and the bench tools at hand, side by side by stable id."""
    from .project_store import ProjectStore
    from .salvage_resource_graph import build_salvage_resource_graph, resource_index
    design_id = args.get("design_project_id") or (project.objective().get("design_project_id") if project else None)
    if not design_id:
        raise ValueError("link a design first (hs_project_link_design) or give design_project_id")
    graph = build_salvage_resource_graph(project_store=ProjectStore(), project_id=str(design_id),
                                         donor_references=list(args.get("donors") or []),
                                         fabrication_resources=list(args.get("lab_tools") or []))
    index = resource_index(graph)
    unready = [k for k, v in index.items() if k.startswith("donor:") and not v.get("verified_for_ready")]
    return _envelope(True, f"{len(index)} resources; {len(unready)} donors not yet verified", graph,
                     problems=[f"{k}: not verified for ready (contract {index[k].get('contract_state')})" for k in unready],
                     boundary="A donor is usable only once its contract is evidenced on the design project; lab tools are "
                              "caller-described and never confirmed.")


def _identify_part(args, _project):
    from . import part_lookup
    res = part_lookup.lookup_part(args.get("marking"), int(args.get("limit") or part_lookup.MAX_MATCHES))
    problems = [] if res["matches"] else [res.get("reason") or "no KiCad library part matches this marking"]
    return _envelope(bool(res["matches"]), f"{len(res['matches'])} KiCad library parts for {res['query']}", res, problems=problems,
                     sources=[u for u in [(res.get("source") or {}).get("url")] if u],
                     boundary="A library name match, not an identification: confirm with the package, pin count and datasheet.")


def _battery_runtime(args, _project):
    from . import battery_runtime
    phases = [{"label": str(p.get("label") or f"phase {i + 1}"), "ma": float(p["ma"]), "seconds": float(p["seconds"]), "basis": "given"}
              for i, p in enumerate(args.get("phases") or [])]
    sd = args.get("self_discharge_pct_month")
    res = battery_runtime.runtime(float(args["capacity_mah"]), float(args["period_s"]), phases, float(args["sleep_ua"]),
                                  tuple(float(x) for x in sd) if sd else None)
    low, high = res["runtime_days"]["with_self_discharge"]
    return _envelope(True, f"average {res['average_ma']} mA; {low}-{high} days with self-discharge", res,
                     sources=[c["source"] for c in battery_runtime.CITED.values()], boundary=res["claim_boundary"])


def _prop_hover(args, project):
    from . import prop_static
    path = args.get("propdb_zip") or os.environ.get("HARDWARE_SPLICER_UIUC_PROPDB")
    if not path:
        raise ValueError("give propdb_zip or set HARDWARE_SPLICER_UIUC_PROPDB to the UIUC Propeller Database zip "
                         "(download from https://m-selig.ae.illinois.edu/props/propDB.html; it is not redistributed)")
    zip_path = Path(os.path.expanduser(str(path))) if not args.get("propdb_zip") else _readable(str(path), project)
    res = prop_static.hover(zip_path, str(args["prop"]), float(args["thrust_g"]))
    return _envelope(True, f"{res['prop']}: {res['rpm']} rpm, {res['shaft_power_w']} W shaft for {res['thrust_g']} g", res,
                     sources=["https://m-selig.ae.illinois.edu/props/propDB.html"], boundary=res["claim_boundary"])


CIRCUIT_KINDS = ("battery_power", "power_rail", "level_shift", "analog_conditioning", "sensor_interface", "relay_switch")


def _plan_circuit(args, _project):
    """A bounded circuit topology from structured intent. The calling agent picks the planner, so HS makes no model call
    of its own (the model-first path would ask a paid provider); the planner is deterministic and blocks on missing facts."""
    from .circuit_synthesis import SynthesisCandidate, evaluate_topology_authority
    from .circuit_synthesis.semantic_planner_selector import PLANNER_REGISTRY, plan_circuit_from_semantic_selection
    from .intent_clarifier import analyze_intent_clarifications, apply_clarification_answers
    planner = str(args.get("planner") or "")
    if planner in ("motor_driver", "h_bridge"):
        # HS's catalogue rates the output current of none of its motor drivers, so these two end blocked whatever is asked
        raise ValueError(f"{planner} is no longer offered: HS's catalogue has no current rating for any driver or transistor, so it never gives an answer. Use hs_splice_map for what a motor out of an "
                         "old device asks, hs_circuit_acceptance to simulate the driver circuit you choose, and hs_job_new for the whole design")
    if planner not in CIRCUIT_KINDS:
        raise ValueError("planner must be one of: " + "; ".join(f"{k} ({PLANNER_REGISTRY[k]['purpose']})" for k in CIRCUIT_KINDS))
    intent = dict(args["intent"])
    clarifier = analyze_intent_clarifications(intent)
    trace = plan_circuit_from_semantic_selection(apply_clarification_answers(intent), {
        "selected_planner": planner, "rationale": str(args.get("rationale") or "chosen by the calling agent")})
    candidate = dict(trace.candidate or {})
    authority = evaluate_topology_authority(SynthesisCandidate.from_dict(candidate)) if candidate else None
    blocked = [c for c in candidate.get("constraints", []) if c.get("status") == "blocked"]
    problems = [f"{c.get('constraint_id')}: {c.get('requirement') or c.get('notes') or c.get('status')}" for c in blocked]
    problems += [f"missing evidence: {m}" for m in candidate.get("missing_evidence", []) if isinstance(m, str)]
    return _envelope(True, f"{planner}: {candidate.get('result')}, {len(candidate.get('selected_modules') or [])} modules, "
                     f"{len(blocked)} blocked constraints", {"candidate": candidate, "topology_authority": authority,
                                                              "clarifier": clarifier}, problems=problems,
                     boundary="A reviewable topology from catalogue contracts; it compiles nothing and authorizes no build "
                              "or power-on. Build it with hs_component_board or the catalogue compile path.")


def _native_function(module: str, function: str, kwargs: dict[str, Any], timeout: int = 1800) -> Any:
    """Call any HS function in the native interpreter through ``native_call`` (JSON in, JSON out)."""
    import tempfile
    with tempfile.TemporaryDirectory(prefix="hs-native-") as tmp:
        out = Path(tmp) / "result.json"
        try:
            run = subprocess.run([_native_python(), "-m", "hardware_splicer.native_call", f"hardware_splicer.{module}", function,
                                  "--out", str(out)], input=json.dumps(kwargs), capture_output=True, text=True, timeout=timeout,
                                 env={**os.environ, "PYTHONPATH": str(PACKAGE_PARENT)}, cwd=_native_cwd())
        except subprocess.TimeoutExpired:
            raise TimeoutError(bounded_process.too_slow(f"{module}.{function}", timeout)) from None
        if run.returncode != 0 or not out.is_file():
            # the exception line, not the whole traceback: that is what the agent can act on
            last = [line for line in run.stderr.strip().splitlines() if line.strip()][-1:] or ["no output"]
            raise RuntimeError(f"{module}.{function} failed: {last[0]}")
        return json.loads(out.read_text(encoding="utf-8"))


FEM_SUMMARY = ("status", "element_count", "node_count", "max_displacement_m", "max_von_mises_pa", "yield_safety_factor",
               "screening_verdict", "conservative", "screening_blockers", "warnings", "force_equilibrium_residual_n")


def _fem_screen(args, project):
    """Linear-elastic screening of one CAD part under one load case; the full field goes to the project, not the agent."""
    cad = _readable(str(args["cad_file"]), project)
    planes = ("x_min", "x_max", "y_min", "y_max", "z_min", "z_max")
    if args["fixed_plane"] not in planes or args["loaded_plane"] not in planes:
        raise ValueError(f"fixed_plane and loaded_plane must be one of {', '.join(planes)}")
    force = [float(x) for x in args["force_n"]]
    if len(force) != 3:
        raise ValueError("force_n is [Fx, Fy, Fz] in newtons")
    common = {"path": str(cad), "stl_units": "mm" if cad.suffix.lower() == ".stl" else None,
              "fixed_plane": args["fixed_plane"], "loaded_plane": args["loaded_plane"], "total_force_n": force,
              "youngs_modulus_pa": float(args["youngs_pa"]), "poisson_ratio": float(args["poisson"]),
              "yield_strength_pa": float(args["yield_pa"]) if args.get("yield_pa") is not None else None}
    study = [float(x) for x in args.get("mesh_study_mm") or []]
    if study:
        res = _native_function("mechanical_cad_convergence", "run_cad_mesh_sensitivity", {**common, "mesh_sizes_mm": study})
        blockers = list(res.get("sensitivity_blockers") or []) + list(res.get("screening_blockers") or [])
        analysis = dict((res.get("levels") or [{}])[-1])  # the finest mesh
        analysis["yield_safety_factor"] = analysis.get("raw_yield_safety_factor")
    else:
        try:
            res = _native_function("mechanical_cad_fem", "run_cad_screening", {**common, "mesh_target_mm": float(args.get("mesh_size_mm") or 8.0)})
        except RuntimeError as exc:
            if "element count" in str(exc) or "node count" in str(exc):
                raise RuntimeError(f"{exc}. This bounded solver takes up to 5,000 elements and 2,000 nodes: screen one "
                                   "bracket, boss or plate cut from the part, or raise mesh_size_mm") from exc
            raise
        analysis = res.get("analysis") or {}
        blockers = list(res.get("screening_blockers") or [])
    full = None
    if project is not None:
        out = _project_path(project, "fem")
        full = out / f"{cad.stem}-{'study' if study else 'screen'}.json"
        full.write_text(json.dumps(res, indent=1, default=str))
    summary = {k: analysis.get(k) for k in FEM_SUMMARY if k in analysis}
    summary.update({"mesh_study": bool(study), "status": res.get("status"), "blockers": blockers,
                    "full_result": str(full.relative_to(project.root)) if full and project else None})
    sf = analysis.get("yield_safety_factor")
    problems = [f"blocker: {b}" for b in blockers]
    if isinstance(sf, (int, float)) and sf < float(args.get("min_safety_factor") or 2.0):
        problems.append(f"yield safety factor {sf:.2f} is under {float(args.get('min_safety_factor') or 2.0):g}")
    vm = analysis.get("max_von_mises_pa")
    return _envelope(True, f"peak von Mises {vm / 1e6:.2f} MPa" + (f", yield safety factor {sf:.2f}" if isinstance(sf, (int, float)) else "")
                     if isinstance(vm, (int, float)) else str(res.get("status")), summary, problems=problems,
                     boundary="Linear-elastic screening of one load case on the given material values; printed parts are "
                              "anisotropic and layer adhesion is weaker. Not a strength proof: test the part.")


DEFAULT_PLA_MATERIAL = {
    "young": 2300,
    "poisson": 0.35,
    "density": 1.24e-9,
    "yield_mpa": 51,
    "layer_mpa": 17,
    "source": "Prusament PLA TDS v1.1 (27 Jul 2022): tensile yield 51 +/- 3 MPa on printed specimens (horizontal, ISO 527-1), "
              "interlayer adhesion 17 +/- 3 MPa (Prusa Polymers method); poisson assumed",
}
FEM_LINK_BOUNDARY = (
    "Linear static, solid (100% infill) idealisation of the printed part; a real print with sparse infill is weaker. "
    "Layers: peak tension across them is compared with the data sheet's interlayer adhesion for each build direction; "
    "shear between layers is not checked. The clamp and load are idealised (no bolts, screws or contact); "
    "not a print-quality or fatigue check."
)
DEFAULT_MIN_SAFETY_FACTOR = 2.0
MESH2CAD_BOUNDARY = "Geometry round trip only; scan noise and real-world meshes not covered by this score."
DEADBOARD_BOUNDARY = (
    "Repair exercises generated by DEADBOARD's simulator from HS's board file "
    "and the supply and objectives given; not a measurement of a physical board."
)


def _resolve_in(raw: Any, base: Path) -> Path:
    path = Path(str(raw)).expanduser()
    if path.is_absolute():
        return path
    found = next((root / path for root in (base, REPO) if (root / path).exists()), None)
    return found if found is not None else base / path


def _stall_case(args: dict[str, Any], step: Path, on_progress=None) -> tuple[dict[str, Any] | None, list[str], str]:
    """One stall check: (result, problems, summary). A tool or input error returns no result and one problem."""
    from .integrations import fieldcraft

    material = {**DEFAULT_PLA_MATERIAL, **dict(args.get("material") or {})}
    min_fos = float(args.get("min_safety_factor", DEFAULT_MIN_SAFETY_FACTOR))
    if "mesh_study_mm" in args:
        study = list(args["mesh_study_mm"])
    elif "mesh_size_mm" in args:
        study = [args["mesh_size_mm"]]
    else:
        study = list(fieldcraft.DEFAULT_MESH_STUDY_MM)
    # A servo set to a torque limit (LeRobot runs SO-101's gripper at 50%) loads the part by that share of its stall.
    scale = float(args.get("load_scale", 1.0))
    if not 0 < scale <= 1:
        return None, ["load_scale must be in (0, 1]"], "load_scale must be in (0, 1]"
    printed: dict[str, Any] = {}
    spec = args.get("as_printed")
    if spec:
        from . import print_layout

        up = str(spec.get("up") or "")
        fill = str(spec.get("fill_density") or "15%")
        stl = Path(spec["stl"]) if spec.get("stl") else step.with_suffix(".stl")
        try:
            layout, sliced = print_layout.layout_for(stl, up, fill_density=fill, overrides=spec.get("overrides"))
        except (ValueError, OSError, KeyError) as exc:
            return None, [f"as printed: {exc}"], f"as printed: {exc}"
        rho = float(spec.get("relative_density") or float(fill.rstrip("%")) / 100)
        core = print_layout.core_properties(float(material["young"]), float(material["yield_mpa"]), rho)
        printed = {"layout": layout, "core": core}
        args = {**args, "print_up": up[1]}
    try:
        res = fieldcraft.stall_check(
            step,
            axis_mm=list(args["axis_mm"]),
            material=material,
            clamp_faces=args.get("clamp_faces"),
            clamp_at=args.get("clamp_at"),
            load_faces=args.get("load_faces"),
            load_at=args.get("load_at"),
            effort_nm=float(args["effort_nm"]) * scale if args.get("effort_nm") is not None else None,
            force_n=[float(c) * scale for c in args["force_n"]] if args.get("force_n") is not None else None,
            mesh_study_mm=study,
            moment_axis=list(args.get("moment_axis") or (0, 1, 0)),
            clamp_radius_mm=args.get("clamp_radius_mm"),
            clamp_centre_mm=args.get("clamp_centre_mm"),
            clamp_axis=args.get("clamp_axis"),
            clamp_edge_band_mm=args.get("clamp_edge_band_mm"),
            print_up=args.get("print_up"),
            pick_tolerance_mm=float(args.get("pick_tolerance_mm", fieldcraft.DEFAULT_PICK_TOLERANCE_MM)),
            on_progress=on_progress,
            **printed,
        )
    except (fieldcraft.FieldCraftUnavailable, fieldcraft.FieldCraftError, ValueError, FileNotFoundError) as exc:
        return None, [str(exc)], str(exc)
    problems = []
    fos = res.get("factor_of_safety")
    if isinstance(fos, (int, float)) and fos < min_fos:
        problems.append(f"factor of safety {fos} is below the required {min_fos:g} ({res['governs']})")
    rows = res.get("by_print_up")
    if rows and not res.get("print_up"):
        weak = [a for a, r in rows.items() if isinstance(r["factor_of_safety"], (int, float)) and r["factor_of_safety"] < min_fos]
        if weak and isinstance(fos, (int, float)) and fos >= min_fos:
            problems.append(
                f"holds only if printed the right way: with {' or '.join(a + ' up' for a in weak)} the layers give "
                f"{', '.join(str(rows[a]['factor_of_safety']) for a in weak)}; print with {res['best_print_up']} up "
                f"({fos}) and give print_up")
    if not res["converged"]:
        problems.append(f"not converged: {res['reading']}")
    chosen = res.get("print_up") or res.get("best_print_up")
    row = (rows or {}).get(chosen)
    if row and res["converged"] and row["governs"] == "layer bond" and not row["tension_converged"]:
        problems.append(f"tension across the layers ({chosen} up) not converged: {row['tension_reading']}")
    ap = res.get("as_printed")
    if ap and isinstance(ap.get("core_fos"), (int, float)) and ap["core_fos"] < min_fos:
        problems.append(f"the sparse core may crush: its peak {max(ap['core_peaks_mpa'])} MPa gives {ap['core_fos']} "
                        f"(bending-dominated) to {ap.get('core_fos_if_stretch_dominated')} (stretch-dominated)")
    if ap and ap.get("core_converged") is False:
        problems.append(f"the core's peak moved with the mesh ({', '.join(str(v) for v in ap['core_peaks_mpa'])} MPa)")
    if ap:
        res["as_printed"]["slice"] = {**sliced, "fill_density": fill, "overrides": spec.get("overrides") or {}}
    if res["equilibrium_error_pct"] > 1.0:
        problems.append(f"the clamp reaction misses the applied load by {res['equilibrium_error_pct']}%")
    if res.get("stopped"):
        problems.append(f"the {res['stopped']['mesh_size_mm']} mm mesh did not run: {res['stopped']['error']}")
    sizes = ", ".join(f"{r['mesh_size_mm']:g}" for r in res["mesh_series"])
    faces = lambda nums: ", ".join(str(n) for n in nums)
    held = f" within {args['clamp_radius_mm']:g} mm of the axis" if args.get("clamp_radius_mm") is not None else ""
    summary = (
        f"peak von Mises {res['max_von_mises_mpa']} MPa, factor of safety {fos} (required {min_fos:g}; {res['governs']}); "
        f"meshes {sizes} mm, {'converged' if res['converged'] else 'not converged'}; "
        f"held on face {faces(res['clamp_faces'])}{held}, loaded on face {faces(res['load_faces'])}"
    )
    edge = res.get("clamp_edge")
    if edge and edge.get("peak_on_edge_in"):
        summary += f"; the clamp rim's {edge['raw_peak_mpa']} MPa is left out (rigid-clamp artefact)"
    if scale != 1.0:
        summary = f"at {scale:.0%} of the servo's stall: " + summary
    if ap:
        summary = (f"as printed {ap['print_up']} up at {fill} infill: " + summary
                   + f"; sparse core peak {max(ap['core_peaks_mpa'])} MPa against {round(ap['core']['strength_mpa'], 2)} MPa")
    return res, problems, summary


def _fem_link_check(args, project):
    """Stall-load proof check of a printed part via FieldCraft CLI, over a mesh study."""
    step = _resolve_in(args["step"], _base(project))
    res, problems, summary = _stall_case(args, step, on_progress=_progress_sink())
    if res is None:
        return _envelope(False, summary, {"error": summary}, problems=problems, boundary=FEM_LINK_BOUNDARY)
    sources = [str(res["material_source"])] if res.get("material_source") else []
    return _envelope(True, summary, res, problems=problems, sources=sources, boundary=FEM_LINK_BOUNDARY)


# What a build's load case may set; anything else in a case (part, why, servo) is description.
STALL_CASE_KEYS = ("axis_mm", "moment_axis", "effort_nm", "force_n", "clamp_at", "clamp_faces", "clamp_radius_mm",
                   "clamp_centre_mm", "clamp_axis", "clamp_edge_band_mm", "load_at", "load_faces", "mesh_study_mm", "print_up")


def _fem_build_cases(args, project):
    """Run the stall checks a build wrote for its printed parts (fea/load_cases.json), one after another."""
    path = _resolve_in(args["cases"], _base(project))
    try:
        spec = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        msg = f"cannot read load cases {path}: {exc}"
        return _envelope(False, msg, {"error": msg}, problems=[msg], boundary=FEM_LINK_BOUNDARY)
    wanted = set(args.get("parts") or [])
    cases = [c for c in spec.get("cases", []) if not wanted or c["part"] in wanted]
    if not cases:
        msg = "no load case matches " + (", ".join(sorted(wanted)) if wanted else str(path))
        return _envelope(False, msg, {"error": msg}, problems=[msg], boundary=FEM_LINK_BOUNDARY)
    sink = _progress_sink()
    overrides = {k: args[k] for k in ("mesh_study_mm", "min_safety_factor", "material", "print_up", "load_scale") if k in args}
    root = path.parent.parent  # the build's output folder: cases name their STEP files relative to it
    printed = dict(args.get("as_printed") or {})
    planned: dict[str, str] = {}
    if printed.get("plan"):
        plan_path = _resolve_in(printed["plan"], _base(project))
        try:
            plan = json.loads(plan_path.read_text(encoding="utf-8"))
            block = plan["revisions"][printed["revision"]] if "revisions" in plan else plan
            planned = {p["part"]: p["print_up"] for p in block["parts"] if p.get("print_up")}
        except (OSError, json.JSONDecodeError, KeyError) as exc:
            msg = f"cannot read the print plan {plan_path}: {exc}"
            return _envelope(False, msg, {"error": msg}, problems=[msg], boundary=FEM_LINK_BOUNDARY)
    rows, details, problems = [], [], []
    for i, case in enumerate(cases, 1):
        label = f"{case['part']} · {case['case']}"
        if sink:
            sink({"event": "case_start", "index": i, "of": len(cases), "case": label})
        call_args = {k: case[k] for k in STALL_CASE_KEYS if k in case} | overrides
        if printed:
            up = planned.get(case["part"]) or printed.get("up")
            if not up:
                problems.append(f"{label}: no print direction for it in the plan")
                continue
            call_args["as_printed"] = {k: v for k, v in printed.items() if k in ("fill_density", "overrides", "relative_density")} | {"up": up}

        def forward(ev, label=label, i=i):
            sink({**ev, "case": label, "case_index": i, "cases": len(cases)})

        res, case_problems, summary = _stall_case(call_args, (root / case["step"]).resolve(), on_progress=forward if sink else None)
        problems += [f"{label}: {p}" for p in case_problems]
        rows.append({
            "part": case["part"], "case": case["case"],
            "factor_of_safety": res["factor_of_safety"] if res else None,
            "peak_mpa": res["max_von_mises_mpa"] if res else None,
            "governs": res["governs"] if res else None,
            "best_print_up": res.get("best_print_up") if res else None,
            "as_printed": ({k: res["as_printed"][k] for k in ("print_up", "core_fos", "core_peaks_mpa")}
                           if res and res.get("as_printed") else None),
            "converged": res["converged"] if res else None,
            "flags": len(case_problems),
        })
        details.append({"part": case["part"], "case": case["case"], "summary": summary, "problems": case_problems, "result": res})
        if sink:
            sink({"event": "case_done", "index": i, "of": len(cases), "case": label, "factor_of_safety": rows[-1]["factor_of_safety"]})
    ran = [r for r in rows if isinstance(r["factor_of_safety"], (int, float))]
    weakest = min(ran, key=lambda r: r["factor_of_safety"]) if ran else None
    summary = (f"{len(cases)} load cases from {spec.get('design') or root.name}: "
               + (f"weakest {weakest['part']} ({weakest['case']}) at factor of safety {weakest['factor_of_safety']}; "
                  if weakest else "none ran; ")
               + f"{sum(1 for r in rows if r['flags'])} flagged")
    result = {"cases_file": str(path), "design": spec.get("design"), "skipped": spec.get("skipped"),
              "cases": rows, "details": details}
    return _envelope(bool(ran), summary, result, problems=problems, sources=[DEFAULT_PLA_MATERIAL["source"]],
                     boundary=FEM_LINK_BOUNDARY)


PRINT_CHECK_BOUNDARY = (
    "PrusaSlicer 2.9.2 with Prusa's own MK4S profiles (0.4 mm nozzle, 0.20 mm STRUCTURAL, Prusament PLA), supports "
    "generated automatically: support share is filament the G-code lays as support. Not checked: whether supports come "
    "off cleanly (inside a pocket they may not), warping, bed adhesion beyond first-layer contact, or another printer."
)


CORE_SOURCE = ("M. F. Ashby, 'Cellular Solids - Scaling of Properties' (Wiley-VCH 2002): sparse core E = E_s rho^2, "
               "collapse 0.3 rho^1.5 sigma_y (bending) to rho/3 sigma_y (stretch); shell + smeared core after Porter et al. 2018")
PRINT_SUPPORT_TIE = 0.02  # support shares this close count as equal: then less support on the part, then strength


def _strength_by_axis(record: Any, revision: str | None) -> dict[str, dict[str, dict[str, Any]]]:
    """part -> axis -> {fos: lowest factor of safety over its cases, settled: every case's figure settled}.

    A layer figure counts as settled when its tension converged or when von Mises, not the layer bond, sets it."""
    rows = record
    if isinstance(record, dict):
        if "revisions" in record:
            if not revision or revision not in record["revisions"]:
                raise ValueError(f"the strength record has revisions {', '.join(record['revisions'])}: give revision")
            rows = record["revisions"][revision]["rows"]
        else:
            rows = record.get("rows") or (record.get("result") or {}).get("details") or []
    layer_mpa = float(((record.get("material") or {}) if isinstance(record, dict) else {}).get("layer_mpa") or 17)
    out: dict[str, dict[str, dict[str, Any]]] = {}
    for row in rows:
        by = row.get("by_print_up") or (row.get("result") or {}).get("by_print_up") or {}
        for axis, v in by.items():
            fos = v.get("factor_of_safety")
            if fos is None:
                continue
            tension = v.get("tension_across_layers_mpa") or 0
            layer_governs = tension > 0 and layer_mpa / tension <= fos * 1.0005
            settled = bool(v.get("tension_converged", True)) or not layer_governs
            cur = out.setdefault(row["part"], {}).setdefault(axis, {"fos": fos, "settled": settled})
            cur["fos"] = min(cur["fos"], fos)
            cur["settled"] = cur["settled"] and settled
    return out


def _on_part(b: dict[str, Any]) -> str:
    on = b.get("support_on_part_g")
    return f"{on:g} g of support on the part, " if on is not None else ""


def _choose_direction(best: dict[str, dict[str, Any]], axes: dict[str, dict[str, Any]], min_fos: float) -> dict[str, Any]:
    """Pick the build direction: one that holds at ``min_fos`` (settled figures first), with least support (near-ties go
    to less support standing on the part, then to strength). ``best``: the slicer's best sign per axis; ``axes``: per
    axis {fos, settled}. Returns {factor_of_safety_by_axis, unsettled_axes, holds, choice, note, passed_unsettled?}."""
    fos = {a: v["fos"] for a, v in axes.items()}
    out: dict[str, Any] = {"factor_of_safety_by_axis": fos,
                           "unsettled_axes": sorted(a for a, v in axes.items() if not v["settled"])}
    holds = [a for a in best if fos.get(a, 0) >= min_fos]
    out["holds"] = holds
    if not holds:
        out["choice"] = None
        out["note"] = (f"no sliceable direction reaches factor of safety {min_fos:g} "
                       f"({', '.join(f'{a} up {fos.get(a)}' for a in sorted(fos))})")
        return out
    # A settled figure is preferred over a larger one that kept moving with the mesh.
    pool = [a for a in holds if axes[a]["settled"]] or holds
    least = min(best[a]["support_share"] for a in pool)
    tied = [a for a in pool if best[a]["support_share"] <= least + PRINT_SUPPORT_TIE]
    # Among near-equal support, support standing on the part (it scars the part and may not come out) decides first,
    # then strength.
    fewest = min(best[a]["on_part_share"] for a in tied)
    tied = [a for a in tied if best[a]["on_part_share"] <= fewest + PRINT_SUPPORT_TIE]
    pick = max(tied, key=lambda a: (fos[a], best[a]["bed_contact_mm2"]))
    strongest = max(fos, key=lambda a: fos[a])
    passed = [a for a in holds if a not in pool and best[a]["support_share"] < best[pick]["support_share"] - PRINT_SUPPORT_TIE]
    out["choice"] = {**best[pick], "axis": pick, "factor_of_safety": fos[pick]}
    out["note"] = (
        f"print {best[pick]['up']} up: factor of safety {fos[pick]}, {_on_part(best[pick])}{best[pick]['support_share']:.0%} "
        f"support ({best[pick]['support_g']} g of {best[pick]['grams']} g)"
        + (f"; the strongest way, {strongest} up ({fos[strongest]}"
           + ("" if axes[strongest]["settled"] else ", a figure that did not settle")
           + f"), takes {best[strongest]['support_share']:.0%} support"
           + (f", {best[strongest]['support_on_part_g']:g} g of it on the part" if best[strongest].get("support_on_part_g") else "")
           if strongest != pick and strongest in best and strongest not in passed else "")
        + ("; the only way up that holds" if len(holds) == 1 else "")
        + "".join(f"; {a} up would take {best[a]['support_share']:.0%} support"
                  + (f" ({best[a]['support_on_part_g']:g} g on the part)" if best[a].get("support_on_part_g") is not None else "")
                  + f" at {fos[a]}, but that figure did not settle" for a in passed)
        + ("; this direction's figure did not settle either" if not axes[pick]["settled"] else "")
    )
    if passed:
        out["passed_unsettled"] = passed
    return out


def _axes_from_result(res: dict[str, Any], layer_mpa: float) -> dict[str, dict[str, Any]]:
    """{axis: {fos, settled}} from one stall check's by_print_up, as _strength_by_axis reads a record."""
    return _strength_by_axis({"material": {"layer_mpa": layer_mpa}, "rows": [{"part": "p", "by_print_up": res.get("by_print_up") or {}}]},
                             None).get("p", {})


def _print_check(args, project):
    """Slice printed parts in each direction they could stand; with a stall record, pick a direction that holds."""
    from .integrations import prusaslicer

    base = _base(project)
    target = _resolve_in(args["stl"], base)
    if target.is_dir():
        stls = sorted(target.glob("*.stl"))
    else:
        stls = [target]
    only = set(args.get("parts") or [])
    stls = [s for s in stls if not only or s.stem in only]
    if not stls or not all(s.is_file() for s in stls):
        msg = f"no STL to slice at {target}" + (f" for {', '.join(sorted(only))}" if only else "")
        return _envelope(False, msg, {"error": msg}, problems=[msg], boundary=PRINT_CHECK_BOUNDARY)
    strength: dict[str, dict[str, float]] = {}
    if args.get("strength"):
        path = _resolve_in(args["strength"], base)
        try:
            strength = _strength_by_axis(json.loads(path.read_text(encoding="utf-8")), args.get("revision"))
        except (OSError, json.JSONDecodeError, ValueError, KeyError) as exc:
            msg = f"cannot read the strength record {path}: {exc}"
            return _envelope(False, msg, {"error": msg}, problems=[msg], boundary=PRINT_CHECK_BOUNDARY)
    min_fos = float(args.get("min_safety_factor", DEFAULT_MIN_SAFETY_FACTOR))
    directions = tuple(args.get("directions") or prusaslicer.DIRECTIONS)
    sink = _progress_sink()
    parts, problems = [], []
    for i, stl in enumerate(stls, 1):
        if sink:
            sink({"event": "case_start", "index": i, "of": len(stls), "case": stl.stem})
        try:
            sliced = prusaslicer.slice_directions(stl, directions, fill_density=str(args.get("fill_density", prusaslicer.DEFAULT_FILL)))
        except (prusaslicer.PrusaSlicerMissing, ValueError, OSError) as exc:
            msg = f"{stl.stem}: {exc}"
            return _envelope(False, msg, {"error": msg}, problems=[msg], boundary=PRINT_CHECK_BOUNDARY)
        failed = {up: r["error"] for up, r in sliced["directions"].items() if not r.get("ok")}
        problems += [f"{stl.stem} {up} up: {err}" for up, err in failed.items()]
        best = prusaslicer.best_per_axis(sliced["directions"])
        shown = stl.relative_to(base) if stl.is_relative_to(base) else stl
        part: dict[str, Any] = {"part": stl.stem, "stl": str(shown), "directions": sliced["directions"], "best_per_axis": best}
        axes = strength.get(stl.stem)
        if axes:
            chosen_dir = _choose_direction(best, axes, min_fos)
            part.update(chosen_dir)
            if part["choice"] is None:
                problems.append(f"{stl.stem}: {part['note']}")
        elif strength:
            part["note"] = "no stall case for this part in the strength record"
        parts.append(part)
        if sink:
            sink({"event": "case_done", "index": i, "of": len(stls), "case": stl.stem,
                  "note": part.get("note") or ", ".join(f"{a}: {b['up']} {b['support_share']:.0%} support" for a, b in best.items())})
    chosen = [p for p in parts if p.get("choice")]
    support_g = round(sum(p["choice"]["support_g"] or 0 for p in chosen), 1)
    hours = round(sum(p["choice"]["seconds"] for p in chosen) / 3600, 1)
    summary = (f"{len(parts)} part{'s' if len(parts) != 1 else ''} sliced {len(directions)} ways"
               + (f"; printed the ways that hold: {support_g} g of support, {hours} h" if chosen else "")
               + (f"; {len(problems)} flagged" if problems else ""))
    sl = parts[0]["directions"][next(iter(parts[0]["directions"]))].get("settings") if parts else None
    rule = (f"directions that hold: factor of safety >= {min_fos:g}, settled figures first; of those, least support "
            f"(within {PRINT_SUPPORT_TIE:.0%} of the filament counts as equal), then least support standing on the "
            "part, then the strongest")
    return _envelope(bool(parts), summary, {"parts": parts, "min_safety_factor": min_fos, "rule": rule, "settings": sl},
                     problems=problems, sources=["PrusaSlicer 2.9.2 vendor bundle PrusaResearch.ini"],
                     boundary=PRINT_CHECK_BOUNDARY)


PRINT_PROFILES = {
    "default": {"fill_density": "15%", "overrides": {},
                "label": "Prusa MK4S 0.20mm STRUCTURAL as shipped: 2 perimeters, 15% grid"},
    "4_perimeters": {"fill_density": "15%", "overrides": {"perimeters": 4},
                     "label": "4 perimeters, 15% grid (perimeters add strength per gram faster than infill)"},
    "so101": {"fill_density": "30%",
              "overrides": {"perimeters": 4, "fill_pattern": "gyroid", "top_solid_layers": 5, "bottom_solid_layers": 5},
              "label": "SO-101's own print file: 4 walls, 30% gyroid, 5 top / 5 bottom layers"},
}
PRINTED_PART_BOUNDARY = (
    "Linear static at the given load. As printed: the slice's solid shell is solid PLA, its sparse core smeared by "
    "Gibson-Ashby scaling (bending-dominated stiffness); the factor of safety is the shell's, against in-plane yield "
    "and the layer bond along the build direction; the core's crush figure is a range. Elements larger than the "
    "perimeters mix shell and core by share. Not checked: fatigue, creep, impact, screws and contact, a physical print."
)


def _printed_part_check(args, project):
    """Will this printed part hold? Solid stress by build direction, a slice six ways, then the chosen direction
    checked as printed under each print profile; the lightest profile that holds is recommended."""
    import tempfile

    from .integrations import prusaslicer

    base = _base(project)
    step = _resolve_in(args["step"], base)
    if not step.is_file():
        msg = f"no STEP file at {step}"
        return _envelope(False, msg, {"error": msg}, problems=[msg], boundary=PRINTED_PART_BOUNDARY)
    min_fos = float(args.get("min_safety_factor", DEFAULT_MIN_SAFETY_FACTOR))
    names = list(args.get("profiles") or ["default", "4_perimeters", "so101"])
    bad = [n for n in names if n not in PRINT_PROFILES]
    if bad:
        msg = f"unknown print profile {', '.join(bad)}; known: {', '.join(PRINT_PROFILES)}"
        return _envelope(False, msg, {"error": msg}, problems=[msg], boundary=PRINTED_PART_BOUNDARY)
    sink = _progress_sink()
    stages = 2 + len(names)
    material = {**DEFAULT_PLA_MATERIAL, **dict(args.get("material") or {})}
    stall_args = {k: v for k, v in args.items() if k not in ("step", "stl", "profiles", "as_printed", "print_up", "prepare", "up",
                                                             "fill_holes_below_mm")}

    def stage(i, label, run):
        if sink:
            sink({"event": "case_start", "index": i, "of": stages, "case": label})

        def fwd(ev):
            sink({**ev, "case": label, "case_index": i, "cases": stages})

        out = run(fwd if sink else None)
        return out

    given = step
    prepared = None
    with tempfile.TemporaryDirectory(prefix="hs_part_") as tmp:
        try:
            if args.get("prepare") or args.get("fill_holes_below_mm"):
                from .cad_prepare import prepare_step

                prepared = prepare_step(step, tmp, fill_holes_below_mm=float(args.get("fill_holes_below_mm") or 0))
                step = prepared["step"]
            if args.get("stl"):
                stl = _resolve_in(args["stl"], base)
            elif prepared:
                stl = prepared["stl"]
            else:
                stl = prusaslicer.step_to_stl(step, Path(tmp) / f"{step.stem}.stl")
        except (ValueError, OSError) as exc:
            return _envelope(False, str(exc), {"error": str(exc)}, problems=[str(exc)], boundary=PRINTED_PART_BOUNDARY)
        solid, solid_problems, solid_summary = stage(1, "solid model, every build direction",
                                                     lambda fwd: _stall_case(stall_args, step, on_progress=fwd))
        if sink:
            sink({"event": "case_done", "index": 1, "of": stages, "case": "solid model, every build direction",
                  "factor_of_safety": solid.get("factor_of_safety") if solid else None})
        slivers = ((prepared or {}).get("after") or {}).get("slivers") or []
        sliver_note = (f"{len(slivers)} face(s) under 0.3 mm wide (narrowest {min(x['width_mm'] for x in slivers)} mm, near "
                       f"{slivers[0]['near_mm']} mm): a sliver forces a mesh that fine around it; line the faces up or "
                       "separate them") if slivers else None
        if solid is None:
            problems = list(solid_problems) + ([sliver_note] if sliver_note else [])
            return _envelope(False, solid_summary + (f"; {sliver_note}" if sliver_note else ""),
                             {"error": solid_summary, "slivers": slivers}, problems=problems, boundary=PRINTED_PART_BOUNDARY)

        def slice_all(_fwd):
            return prusaslicer.slice_directions(stl, fill_density=PRINT_PROFILES[names[0]]["fill_density"],
                                                overrides=PRINT_PROFILES[names[0]]["overrides"])
        try:
            sliced = stage(2, "slice six ways", slice_all)
        except (prusaslicer.PrusaSlicerMissing, ValueError, OSError) as exc:
            return _envelope(False, str(exc), {"error": str(exc)}, problems=[str(exc)], boundary=PRINTED_PART_BOUNDARY)
        best = prusaslicer.best_per_axis(sliced["directions"])
        direction = _choose_direction(best, _axes_from_result(solid, float(material.get("layer_mpa") or 17)), min_fos)
        if args.get("up"):  # the user's build direction (a published part's own), checked as given
            up_given = str(args["up"])
            row = sliced["directions"].get(up_given) or {}
            fos_axis = (solid.get("by_print_up") or {}).get(up_given[1], {}).get("factor_of_safety")
            direction["choice"] = {**{k: row.get(k) for k in ("support_share", "support_g", "support_on_part_g", "grams", "seconds",
                                                             "bed_contact_mm2", "height_mm")},
                                   "up": up_given, "axis": up_given[1], "factor_of_safety": fos_axis}
            direction["note"] = f"print {up_given} up as given: factor of safety {fos_axis} solid; " + direction["note"]
        if sink:
            sink({"event": "case_done", "index": 2, "of": stages, "case": "slice six ways", "note": direction["note"]})
        result: dict[str, Any] = {"step": str(given.relative_to(base) if given.is_relative_to(base) else given),
                                  "prepared": prepared and {"before": prepared["before"], "after": prepared["after"]},
                                  "solid": {"factor_of_safety": solid.get("factor_of_safety"), "summary": solid_summary,
                                            "flags": solid_problems},
                                  "direction": {k: direction[k] for k in direction if k != "choice"} | {"choice": direction["choice"]},
                                  "profiles": [], "min_safety_factor": min_fos, "load_scale": args.get("load_scale", 1.0)}
        problems: list[str] = [sliver_note] if sliver_note else []
        if direction["choice"] is None:
            problems.append(f"even as a solid part, {direction['note']}")
            return _envelope(False, f"does not hold even as a solid part: {direction['note']}", result, problems=problems,
                             boundary=PRINTED_PART_BOUNDARY)
        up = direction["choice"]["up"]
        for k, name in enumerate(names, 3):
            prof = PRINT_PROFILES[name]
            label = f"as printed {up} up, {name}"
            spec = {"up": up, "fill_density": prof["fill_density"], "overrides": prof["overrides"], "stl": str(stl)}
            res, probs, summ = stage(k, label, lambda fwd, spec=spec: _stall_case({**stall_args, "as_printed": spec}, step, on_progress=fwd))
            row: dict[str, Any] = {"profile": name, "label": prof["label"], "summary": summ, "flags": probs}
            if res:
                ap = res["as_printed"]
                row.update(factor_of_safety=res["factor_of_safety"], governs=res["governs"],
                           core_fos_range=[ap.get("core_fos"), ap.get("core_fos_if_stretch_dominated")],
                           part_g=round(ap["slice"]["grams"] - ap["slice"]["support_g"], 1), support_g=ap["slice"]["support_g"],
                           hours=round(ap["slice"]["seconds"] / 3600, 2), converged=res["converged"])
            result["profiles"].append(row)
            if sink:
                sink({"event": "case_done", "index": k, "of": stages, "case": label, "factor_of_safety": row.get("factor_of_safety")})
    holding = [r for r in result["profiles"] if isinstance(r.get("factor_of_safety"), (int, float)) and r["factor_of_safety"] >= min_fos]
    pick = min(holding, key=lambda r: r["part_g"]) if holding else None
    result["recommended"] = pick and {k: pick[k] for k in ("profile", "label", "factor_of_safety", "part_g", "support_g", "hours")}
    # the solid figure in the direction printed, not the best direction's
    solid_fos = (direction["choice"] or {}).get("factor_of_safety") or solid.get("factor_of_safety")
    if pick:
        summary = (f"print {up} up with {pick['profile']} ({pick['label']}): factor of safety {pick['factor_of_safety']} as printed "
                   f"(solid {solid_fos}), {pick['part_g']} g plus {pick['support_g']} g support, {pick['hours']} h")
        filled = (prepared or {}).get("after", {}).get("small_cylinder_faces_removed")
        if filled:
            summary += f"; {filled} small hole faces filled before meshing (their local stress raisers are not checked)"
        core = pick.get("core_fos_range") or [None, None]
        if isinstance(core[0], (int, float)) and core[0] < min_fos:
            problems.append(f"{pick['profile']}: the sparse core may crush, {core[0]} to {core[1]}")
    else:
        top = max((r for r in result["profiles"] if isinstance(r.get("factor_of_safety"), (int, float))),
                  key=lambda r: r["factor_of_safety"], default=None)
        summary = (f"no print profile holds at {min_fos:g} printed {up} up (solid {solid_fos})"
                   + (f"; best {top['profile']} at {top['factor_of_safety']}" if top else ""))
        problems.append(summary)
    return _envelope(pick is not None, summary, result, problems=problems,
                     sources=[DEFAULT_PLA_MATERIAL["source"], CORE_SOURCE], boundary=PRINTED_PART_BOUNDARY)


def _mesh_to_cad(args, project):
    """Convert an STL mesh to STEP via mesh2cad and optionally score against a reference STEP."""
    from .integrations import mesh2cad

    try:
        stl = _confined(str(args["stl"]), project)
        out_step = _confined(str(args["out_step"]), project)
        script = _confined(str(args["cadquery_script"]), project) if args.get("cadquery_script") else None
        ref_step = _confined(str(args["reference_step"]), project) if args.get("reference_step") else None
    except ValueError as exc:
        return _envelope(False, str(exc), {"error": str(exc)}, problems=[str(exc)], boundary=MESH2CAD_BOUNDARY)
    try:
        res = mesh2cad.convert(stl, out_step, cadquery_script=script)
    except (mesh2cad.Mesh2CadUnavailable, mesh2cad.Mesh2CadError) as exc:
        return _envelope(False, str(exc), {"error": str(exc)}, problems=[str(exc)], boundary=MESH2CAD_BOUNDARY)

    problems = []
    if res["exit_code"] != 0 or not res.get("step"):
        problems.append(f"mesh2cad failed (exit {res['exit_code']}): {res['message'] or 'no STEP written'}")
    if ref_step is not None and res.get("step"):
        try:
            res["score"] = mesh2cad.score(ref_step, res["step"])
        except (mesh2cad.Mesh2CadUnavailable, mesh2cad.Mesh2CadError) as exc:
            problems.append(str(exc))

    summary = (
        f"wrote {res['step']} in {res['seconds']} s"
        + (f"; IoU {res['score']['iou_sampled']}" if isinstance(res.get("score"), dict) else "")
        if res.get("step")
        else f"mesh2cad failed (exit {res['exit_code']})"
    )
    return _envelope(not problems, summary, res, problems=problems, boundary=MESH2CAD_BOUNDARY)


def _repair_scenario(args, project):
    """Generate checked board-repair exercises from a KiCad .kicad_pcb via DEADBOARD."""
    from .integrations import deadboard

    try:
        pcb = _confined(str(args["pcb"]), project)
        out_dir = _confined(str(args["out_dir"]), project)
    except ValueError as exc:
        return _envelope(False, str(exc), {"error": str(exc)}, problems=[str(exc)], boundary=DEADBOARD_BOUNDARY)
    supply = None
    if args.get("supply_net") is not None or args.get("supply_volts") is not None:
        if not args.get("supply_net") or args.get("supply_volts") is None:
            msg = "supply_net and supply_volts must be provided together"
            return _envelope(False, msg, {"error": msg}, problems=[msg], boundary=DEADBOARD_BOUNDARY)
        supply = {
            "net": str(args["supply_net"]),
            "volts": float(args["supply_volts"]),
            "why": f"HS caller: {args['supply_volts']} V on {args['supply_net']}",
        }

    try:
        res = deadboard.make_repair_scenarios(
            pcb,
            supply=supply,
            objectives=list(args["objectives"]),
            problems=int(args.get("problems", 5)),
            faults=int(args.get("faults", 2)),
            seed=int(args.get("seed", 1)),
            out_dir=out_dir,
        )
    except (deadboard.DeadboardUnavailable, deadboard.DeadboardError) as exc:
        return _envelope(False, str(exc), {"error": str(exc)}, problems=[str(exc)], boundary=DEADBOARD_BOUNDARY)

    objectives_pass = bool(res.get("objectives_pass"))
    generated = list(res.get("problems") or [])
    problems = []
    if not objectives_pass:
        problems.append("the good board fails its own objectives")
    if not generated:
        problems.append("no repair problems were generated")
    for err in res.get("errors") or []:
        if err:
            problems.append(str(err))

    ok = objectives_pass and len(generated) > 0
    summary = (
        f"{len(generated)} repair problem(s) generated in {res.get('seconds', 0)} s"
        if ok
        else "; ".join(problems)
    )
    return _envelope(ok, summary, res, problems=problems, boundary=DEADBOARD_BOUNDARY)


def _kicad_live_edit(args, project):
    """Edit a copy of a board in a live KiCad through kicad-mcp-pro (headless), then recheck it with HS's own checks."""
    from .integrations import kicad_mcp_pro as kmp

    try:
        res = kmp.live_edit(_readable(str(args["pcb"]), project), [{"tool": c["tool"], "args": c.get("args") or {}} for c in args["calls"]],
                            work_dir=Path(_engine_dir(str(args["out_dir"]), project)), profile=str(args.get("profile") or "full"))
    except (kmp.KiCadMcpUnavailable, kmp.KiCadMcpError, ValueError, FileNotFoundError) as exc:
        return _envelope(False, str(exc), {"error": str(exc)}, problems=[str(exc)], boundary=kmp.BOUNDARY)
    problems = [f"{c['tool']}: {c.get('error') or c.get('text') or 'failed'}" for c in res["calls"] if not c.get("ok")]
    if not res["session_ok"]:
        problems.append(str(res.get("session_error") or "the live session failed"))
    before, after = res["drc_before"], res["drc_after"]
    if before.get("ok") and after.get("ok") and after["violations"] + after["unconnected"] > before["violations"] + before["unconnected"]:
        problems.append(f"the edit added DRC findings: {before['violations']} violation(s) and {before['unconnected']} unconnected "
                        f"before, {after['violations']} and {after['unconnected']} after")
    summary = (f"{len(res['calls'])} call(s) in a live KiCad in {res['seconds']} s; DRC {before.get('violations')} -> "
               f"{after.get('violations')} violation(s), {before.get('unconnected')} -> {after.get('unconnected')} unconnected")
    return _envelope(not problems, summary, res, problems=problems, boundary=kmp.BOUNDARY)


def _firmware_c3_check(args, project):
    """Run a hardware-free MicroPython module on an emulated ESP32-C3 and on the host, and line the outputs up."""
    from .integrations import qemu_esp32 as q

    try:
        res = q.compare([_readable(str(m), project) for m in args["modules"]], _readable(str(args["script"]), project))
    except (q.Esp32QemuUnavailable, q.Esp32QemuError, ValueError, FileNotFoundError) as exc:
        return _envelope(False, str(exc), {"error": str(exc)}, problems=[str(exc)], boundary=q.BOUNDARY)
    problems = [f"line {r['line']} differs on the board: host {r['host']!r}, board {r['target']!r}" for r in res["differing"]
                if r["kind"] == "differs"]
    summary = (f"{res['lines']} result line(s) on {res['micropython']} in {res['seconds']} s: {res['identical']} identical, "
               f"{res['float_or_order_only']} differ only in float digits or key order, {res['differs']} differ")
    return _envelope(not problems, summary, res, problems=problems, boundary=q.BOUNDARY)


def _arm_kinematics(args, project):
    """Typed arm proposal: reach and payload torque checks, a URDF on the project, and PyBullet FK/IK/workspace checks."""
    from . import robot_arm_design as rad, robot_arm_kinematics as rak
    arm_name = str(args.get("name") or "hs_arm")
    if not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", arm_name):
        raise ValueError("name must match [A-Za-z0-9_-]{1,64}: it names the URDF file")
    proposal = rad.RobotArmDesignProposal.model_validate(dict(args["proposal"]))
    inventory, sources = [], []
    if args.get("supply_v") is not None and args.get("max_stall_share") is not None:
        # the same cited servos and usable share of stall torque hs_size_arm_actuators picks from
        from . import arm_actuator_sizing as aas
        share = float(args["max_stall_share"])
        for row in aas.cited_servo_rows(float(args["supply_v"])):
            inventory.append({"component_id": row["component_id"], "continuous_torque_nm": round(row["stall_torque_nm"] * share, 4),
                              "torque_basis": f"stall {row['stall_torque_nm']} N m x declared share {share:g}", "source": row["source"]})
            sources.append(row["source"])
    evaluation = rad.evaluate_robot_arm_design(proposal, requirements=dict(args.get("requirements") or {}), inventory=inventory)
    urdf = rak.generate_robot_arm_urdf(proposal, robot_name=arm_name)
    out = _output_dir(project, "arm")
    urdf_path = out / f"{arm_name}.urdf"
    urdf_path.write_text(urdf.text)
    physical_only = {"PHYSICAL_VALIDATION_REQUIRED"}  # only a build closes it: reported in the boundary, not left open
    problems = [f"{f.code}: {f.message}" for f in evaluation.findings if f.blocking and f.code not in physical_only]
    try:
        kin = _native_function("robot_arm_kinematics", "check_arm_proposal",
                               {"proposal": proposal.model_dump(mode="json"), "urdf_path": str(urdf_path)})
    except (RuntimeError, ValueError, OSError) as exc:  # no native interpreter: report, keep the static checks
        kin = {"status": "not_run", "reason": str(exc)}
        problems.append(f"kinematics not run: {exc}")
    if kin.get("status") not in ("pass", "not_run"):
        problems.append(f"kinematics: {kin.get('status')}")
    required = (args.get("requirements") or {}).get("required_reach_mm")
    sampled = kin.get("workspace_max_radius_m")
    closed = []
    if kin.get("status") == "pass" and required is not None and isinstance(sampled, (int, float)) and sampled * 1000 >= float(required):
        # the link-length sum is only an upper bound; PyBullet's sampled workspace is the measured reach on the proxy model
        problems = [p for p in problems if not p.startswith("WORKSPACE_NOT_VERIFIED")]
        closed.append(f"WORKSPACE_NOT_VERIFIED closed by PyBullet workspace sampling: {sampled * 1000:.0f} mm >= {float(required):g} mm")
    rel = _shown(urdf_path, project)
    result = {"evaluation": {"status": evaluation.status, "summary": evaluation.summary,
                             "findings": [f.model_dump(mode="json") for f in evaluation.findings]},
              "kinematics": kin, "urdf": rel, "closed_by_kinematics": closed, "actuator_inventory": inventory,
              "next": f"hs_motion_sweep with urdf {rel} sweeps every joint for link collisions"}
    return _envelope(True, f"{len(proposal.joints)} joints, reach {sum(j.link_length_mm for j in proposal.joints):g} mm; "
                     f"evaluation {evaluation.status}, kinematics {kin.get('status')}", result, problems=problems, sources=sources,
                     boundary="Kinematics on proxy links only: masses, stiffness, transmission and real collision meshes are "
                              "not modelled, and nothing here authorizes motion.")


def _native_tool(module: str, argv: list[str], timeout: int = 900) -> dict[str, Any]:
    try:
        run = subprocess.run([_native_python(), "-m", f"hardware_splicer.{module}", *argv], capture_output=True, text=True,
                             timeout=timeout, env={**os.environ, "PYTHONPATH": str(PACKAGE_PARENT)}, cwd=_native_cwd())
    except subprocess.TimeoutExpired:
        raise TimeoutError(bounded_process.too_slow(module, timeout)) from None
    if run.returncode != 0:
        raise RuntimeError(f"{module} failed: {run.stderr[-1200:]}")
    return json.loads(run.stdout)


def _motion(args, project):
    urdf = _readable(str(args["urdf"]), project)
    res = _native_tool("motion_sweep", ["--urdf", str(urdf), "--steps", str(int(args.get("steps", 31)))])
    sweeps = res.get("sweeps") or []
    clashes = [(",".join(s["joints"]), s["clash_steps"], s.get("clashing_pairs")) for s in sweeps if s.get("clash_steps")]
    return _envelope(True, f"{len(sweeps)} sweeps, {len(clashes)} with clashes", res,
                     problems=[f"{j}: {n} clash steps {pairs}" for j, n, pairs in clashes], boundary=res.get("claim_boundary"))


def _rover_chassis(args, project):
    out = _project_path(project, "cad/rover_chassis")
    params = out / "params.json"
    params.write_text(json.dumps(args.get("params") or {}))
    res = _native_tool("rover_chassis", ["--params", str(params), "--out", str(out)])
    if project:
        res["files_in_project"] = sorted(str(p.relative_to(project.root)) for p in out.rglob("*") if p.is_file())
    return _envelope(True, res.get("summary", "chassis built"), res, problems=res.get("problems", []),
                     sources=res.get("sources", []), boundary=res.get("claim_boundary"))


def _pattern_from_part(part_id: str, parts: dict[str, dict]) -> dict[str, Any]:
    """A side's hole pattern from the readings recorded for a part: its measured hole positions, or the square
    pattern of a fan's hole pitch. The basis recorded with the reading travels with the pattern."""
    from . import part_parameters as pp

    parameters = (parts.get(part_id) or {}).get("parameters") or {}
    record = parameters.get("mount_holes_mm")
    if isinstance(record, dict) and record.get("value"):
        return {"value": record["value"], "basis": record["basis"]}
    record = parameters.get("fan_mount_hole_pitch_mm")
    if isinstance(record, dict) and record.get("value"):
        pitch = float(record["value"])
        return {"value": [[0.0, 0.0], [pitch, 0.0], [pitch, pitch], [0.0, pitch]], "basis": record["basis"]}
    asks = pp.required_measurements([{"part_id": part_id, "parameters": parameters}], ["mount_holes_mm"])["to_measure"]
    raise ValueError(f"no hole pattern is recorded for part {part_id!r}: record mount_holes_mm (or, for a fan, "
                     f"fan_mount_hole_pitch_mm) with hs_record_readings. {asks[0]['ask'] if asks else ''}".strip())


def _adapter_bracket(args, project):
    from . import adapter_bracket as ab

    out = _output_dir(project, "cad/adapter_bracket")
    given = json.loads(json.dumps(args.get("spec") or {}))
    recorded = None
    named = [(name, given.get(name)) for name in ("side_a", "side_b")]
    named += [(f"sides[{i}]", side) for i, side in enumerate(given.get("sides") or [])] if isinstance(given.get("sides"), list) else []
    for side_name, side in named:
        if isinstance(side, dict) and side.get("from_part") is not None:
            if "holes" in side:
                raise ValueError(f"{side_name}: give holes or from_part, not both")
            recorded = _recorded_parts(project) if recorded is None else recorded
            side["holes"] = _pattern_from_part(str(side.pop("from_part")), recorded)
    ab.design(given)  # a bad spec is refused here, in plain words, before the CAD interpreter is started
    spec = out / "spec.json"
    spec.write_text(json.dumps(given))
    res = _native_tool("adapter_bracket", ["--spec", str(spec), "--out", str(out)])
    res["files_in_project"] = _files_under(out, project)
    open_items = [f"{c['id']}: {c['detail']}" for c in res["checks"] if c["status"] == "unknown"]
    if res["assumed_inputs"]:
        open_items.append("assumed inputs, measure them: " + ", ".join(res["assumed_inputs"]))
    res["open_items"] = open_items
    res["built"] = "bracket.step" in res["files"]
    # Anything short of a pass stays open on the project: an unknown is not a software-checked bracket.
    return _envelope(True, res["summary"], res, problems=res["problems"] + (open_items if res["verdict"] != "pass" else []),
                     sources=list(res["sources"].values()), boundary=res["claim_boundary"])


from .clamshell_case import SPEC_HELP as _CLAMSHELL_SPEC  # noqa: E402 - beside its only user


def _clamshell_case(args, project):
    """A printable clamshell case round two flat devices, with controls, hinge and assembly."""
    from . import clamshell_case as cc

    out = _output_dir(project, "cad/clamshell_case")
    given = json.loads(json.dumps(args.get("spec") or {}))
    try:
        cc.design(given)  # a bad spec is refused here, in plain words, before the CAD interpreter is started
    except cc.CaseError as exc:
        raise ValueError(f"{exc}. spec: {cc.SPEC_HELP}") from None
    spec = out / "spec.json"
    spec.write_text(json.dumps(given, indent=1))
    res = _native_tool("clamshell_case", ["--spec", str(spec), "--out", str(out)])
    res["files_in_project"] = _files_under(out, project)
    size = " x ".join(f"{v:g}" for v in res.get("closed_mm") or [])
    return _envelope(res["ok"], f"closed {size} mm, {(res.get('mass_g') or {}).get('total')} g; " + (f"{len(res['files'])} files" if res["files"] else "nothing written"),
                     res, problems=res["problems"], boundary=res["claim_boundary"])


def _form_check(args, project):
    """A design's size, mass, grip, reach and edges beside real products of its kind; without a size, what to read before drawing."""
    from . import form_check as fc

    request, kind, limit, raw = str(args.get("request") or ""), args.get("kind"), args.get("limit_mm"), str(args.get("design_dir") or "").strip()
    kinds = [str(kind)] if kind else fc.kinds_for(request, limit)
    if raw:
        base = _workspace() or REPO
        root = (base / raw).resolve()
        if not (root == base.resolve() or base.resolve() in root.parents) or not (root / "machine.json").is_file():
            raise ValueError(f"design_dir: a folder with a machine.json inside {base}")
        machine = json.loads((root / "machine.json").read_text(encoding="utf-8"))
        named = machine.get("form") if isinstance(machine.get("form"), dict) else {}
        fails, rep = fc.check(root, machine, {"kinds": kinds or [named.get("kind")], "limit_mm": limit})
        summary = "; ".join(f"{x['id']} {x['verdict']}" for x in rep.get("lines") or []) or str(rep.get("why"))
        return _envelope(not fails, summary, rep, problems=fails, sources=[rep["nearest"]["source"]] if rep.get("nearest") else [], boundary=fc.BOUNDARY)
    if args.get("size_mm") is None:
        text = fc.brief_section(request, args.get("contents"), kinds=kinds, limit_mm=limit)
        return _envelope(True, f"form references for {', '.join(kinds)}" if kinds else "HS has no products of this kind: general guidance only", {"brief": text, "kinds": kinds}, boundary=fc.BOUNDARY)
    rows = [{"item": c.get("name"), "owned": "stated", **c} for c in args.get("contents") or [] if isinstance(c, dict)]
    inside, left = fc.contents(rows, None)
    size = args["size_mm"]
    rep = fc.compare(kinds[0] if kinds else None, size, mass_g=args.get("mass_g"), inside=inside, left_out=left, controls=args.get("controls"),
                     stands=dict(zip("wdh", map(float, size))) if isinstance(size, list) and len(size) == 3 else None)
    out = [f"{x['id']}: {x['says']}" for x in rep["lines"] if x["verdict"] == fc.OUT]
    if args.get("benchmark"):
        refused, beside = fc.follow(args["benchmark"], kinds, rep, inside, limit_mm=limit)
        rep["benchmark"] = {"name": args["benchmark"], "refused": refused, "lines": [{k: x[k] for k in ("id", "verdict", "says")} for x in beside]}
        out += [f"benchmark: {refused}"] if refused else []
    return _envelope(not out, "; ".join(f"{x['id']} {x['verdict']}" for x in rep["lines"]), rep, problems=out,
                     sources=[rep["nearest"]["source"]] if rep["nearest"] else [], boundary=fc.BOUNDARY + " The parts inside are as stated in the call, not checked in a model.")


from .fold_case import SPEC_HELP as _FOLD_SPEC  # noqa: E402 - beside its only user
from .fold_deck import SPEC_HELP as _DECK_SPEC  # noqa: E402 - beside its only user


def _fold_case(args, project):
    """A foldable phone from two whole phones: a frame and a back round each, a two-axis hinge and the assembly."""
    from . import fold_case as fc

    return _two_phones(args, project, fc, "fold_case", "folds_clear")


def _fold_deck(args, project):
    """Two opened phones joined by a friction hinge of bent sheet, with templates, parts and steps."""
    from . import fold_deck as fd

    return _two_phones(args, project, fd, "fold_deck", "opens_clear")


def _two_phones(args, project, fc, name, swing):
    out = _output_dir(project, f"cad/{name}")
    given = json.loads(json.dumps(args.get("spec") or {}))
    try:
        planned = fc.design(given)  # a bad spec is refused here, in plain words, before the CAD interpreter is started
    except fc.CaseError as exc:
        raise ValueError(f"{exc}. spec: {fc.SPEC_HELP}") from None
    spec = out / "spec.json"
    spec.write_text(json.dumps(given, indent=1))
    res = _native_tool(name, ["--spec", str(spec), "--out", str(out)])
    # the CAD interpreter may lack shapely, which the hinge sweep needs: this one's answer stands
    swept = {c["id"]: c for c in planned["checks"]}
    res["checks"] = [swept[c["id"]] if c["id"] == swing else c for c in res.get("checks") or []]
    res["hinge"] = planned["hinge"]
    res["problems"] += [p for p in planned["problems"] if p not in res["problems"]]
    res["ok"] = not res["problems"]
    res["files_in_project"] = _files_under(out, project)
    size = " x ".join(f"{v:g}" for v in res.get("closed_mm") or [])
    return _envelope(res["ok"], f"closed {size} mm, {(res.get('mass_g') or {}).get('total')} g; " + (f"{len(res['files'])} files" if res["files"] else "nothing written"),
                     res, problems=res["problems"], boundary=res["claim_boundary"])


from .machine_model import SPEC_HELP as _MACHINE_SPEC  # noqa: E402 - beside its only user


def _part_model(args, project):
    """The catalogue of real parts, or one of them as a STEP file (see ``part_models``)."""
    from . import part_models as pm

    if not args.get("part"):
        named = [str(q) for q in args.get("find") or []]
        rows = [{k: v for k, v in row.items() if k != "figures"} for row in pm.catalogue()]
        if named:
            got = {q: pm.match(q) for q in named}
            rows = [r for r in rows if r["part"] in got.values()]
            return _envelope(True, f"{sum(v is not None for v in got.values())} of {len(got)} have a kind", {"kinds": got, "parts": rows},
                             problems=[f"no kind fits {q}: draw it with made shapes, or look with hs_model_search" for q, v in got.items() if v is None], boundary=pm.BOUNDARY)
        return _envelope(True, f"{len(rows)} kinds of part", {"parts": rows}, boundary=pm.BOUNDARY)
    out = _output_dir(project, "cad/parts")
    name = re.sub(r"[^A-Za-z0-9_-]+", "_", str(args.get("name") or args["part"]))
    try:
        res = _native_function("part_models", "write", {"part": str(args["part"]), "out": str(out / f"{name}.step"), "params": args.get("params") or {},
                                                       "part_number": str(args.get("part_number") or ""), "name": name}, timeout=600)
    except RuntimeError as exc:
        raise ValueError(re.sub(r"^.*?PartError: ", "", str(exc))) from None
    res["file"] = _shown(Path(res["file"]), project)
    size = " x ".join(f"{v:g}" for v in res["size_mm"])
    return _envelope(True, f"{res['name']}, {size} mm" + (f"; a stand-in: {res['stand_in_because']}" if res["stand_in"] else ""), res,
                     problems=[f"left out: {q}" for q in res["left_out"]], sources=res["credits"], boundary=res["claim_boundary"])


def _machine_model(args, project):
    """The whole machine as one assembly, then its fit and what it leaves out (see ``machine_model``, ``step_fit``, ``assembly_quality``)."""
    from . import assembly_quality as aq, model_settle
    from .buildability_gate import pose_problems

    out = _output_dir(project, "cad")
    name = re.sub(r"[^A-Za-z0-9_-]+", "_", str(args.get("name") or "assembly"))
    name = name if "assembly" in name.lower() else f"{name}_assembly"
    spec = out / f"{name}.spec.json"

    def build(what: dict) -> tuple[dict, dict]:
        spec.write_text(json.dumps(what, indent=1), encoding="utf-8")
        made = _native_tool("machine_model", ["--spec", str(spec), "--out", str(out / f"{name}.step"), "--root", str(out.parent)], timeout=900)
        if not made["ok"]:
            raise ValueError(made["problems"][0])
        return made, _native_function("step_fit", "analyse", {"step": str(out / f"{name}.step")}, timeout=900)

    given, moved = args.get("spec") or {}, []
    res, fit = build(given)
    if args.get("settle") and ((start := model_settle.measured(res, fit))["faults"] or model_settle.panels_off(given, start)):
        best, moved = model_settle.settle(given, lambda q: model_settle.measured(*build(q)), start)
        res, fit = build(best)  # the last one tried may not be the one that stands
    model_settle.stamp(spec, out / f"{name}.parts.json")
    clash = [f"{q['a'].split('/', 1)[-1]} runs into {q['b'].split('/', 1)[-1]} by {q['overlap_mm3']} mm3" for q in fit["fit"]["pairs"] if q["kind"] == "overlap"]
    loose = [q.split("/", 1)[-1] for q in fit["fit"]["loose_parts"]]
    elsewhere = pose_problems(fit, f"{name}.step")
    shown = aq.check(out.parent) if (out.parent / "machine.json").is_file() else None
    problems = clash[:20] + ([f"{len(clash) - 20} more overlaps"] if len(clash) > 20 else []) + ([f"nothing holds: {', '.join(loose[:12])}"] if loose else []) + elsewhere
    left_out = [q for q in res["problems"] if "left out" in q or "not shown" in q]  # shapes KiCad's library lacks: nothing a designer can mend
    problems = list(dict.fromkeys(problems + [q for q in res["problems"] if q not in left_out] + ((shown or {}).get("failures") or [])))
    problems = [q for q in problems if not any(o != q and o.startswith(q) for o in problems)]  # told once, in its longer form
    result = {"file": _shown(Path(res["file"]), project), "size_mm": res["size_mm"], "room": res.get("room_notes") or [], "fit": {"parts": fit["summary"]["parts"], "overlaps": len(clash), "loose": loose, **({"poses": fit["summary"]["poses"]} if fit["summary"].get("poses") else {})}, "stand_ins": res["stand_ins"],
              "points": res["points"], "parts": [{k: r.get(k) for k in ("name", "bom", "from", "count", "box_mm")} for r in res["parts"]], "credits": res["credits"], "shows": shown, "left_out": left_out,
              **({"moved": moved, "note": f"HS put these where they fit and wrote it into {spec.name}; start from that file if you change the model"} if moved else {})}
    return _envelope(not clash and not loose and not elsewhere and not res.get("no_room") and (shown is None or shown["ok"]), f"{len(res['parts'])} things in {fit['summary']['parts']} bodies, {len(clash)} overlaps, {len(loose)} loose, {len(res['stand_ins'])} stand-ins",
                     result, problems=problems, sources=res["credits"], boundary=res["claim_boundary"])


def _assembly_quality(args, project):
    """What a design's 3D model leaves out, or shows only as a block."""
    from . import assembly_quality as aq

    where = _readable(str(Path(str(args["design_dir"])) / "machine.json"), project).parent
    res = aq.check(where, request=str(args.get("request") or ""))
    return _envelope(res["ok"], f"{len(res['failures'])} things missing or only blocks; {res['bodies']} bodies", res, problems=res["failures"], boundary=res["claim_boundary"])


def _circuit_explain(args, project):
    """What each component of a circuit is there for, and how the power runs, from the connections alone (see ``circuit_explain``)."""
    from . import circuit_explain as ce

    if args.get("file"):
        path = _readable(str(args["file"]), project)
        if path.suffix.lower() not in (".kicad_sch", ".kicad_pcb"):
            raise ValueError("file is a .kicad_sch or .kicad_pcb; for something wired by hand give parts and connections")
        res = ce.of_board(path) if path.suffix.lower() == ".kicad_pcb" else ce.of_schematic(path)
    elif isinstance(args.get("connections"), list) and args["connections"]:
        parts = [{"item": p} if isinstance(p, str) else p for p in args.get("parts") or []]
        res = ce.explain(*ce.model_of_wiring(parts, args["connections"]))
    else:
        raise ValueError("give file, or connections ([{\"from\": \"Q1 drain\", \"to\": \"F1 side terminal\"}]) with parts")
    said = {p["ref"]: p["does"] or p["says"] for p in res["parts"]}
    way = "; ".join(f"{s['by']} {ce.short(s['net'])}" for s in res["way"]) or "not settled by the connections"
    short = [{"group": b["name"], "parts": {r: said[r] for r in b["parts"]}} for b in res["blocks"]]
    return _envelope(bool(res["parts"]), f"{len(res['parts'])} parts, {len(res['parts']) - len(res['not_told'])} told; power: {way}", {**res, "read_first": short},
                     problems=[f"the connections do not settle what {', '.join(res['not_told'])} is for"] if res["not_told"] else [], boundary=res["claim_boundary"])


def _boards_check(args):
    """A parts list and its connections held to what each board's pins give and stand (see ``board_wiring``)."""
    from . import board_wiring as bw

    parts, wires = args.get("parts"), args.get("connections")
    if not isinstance(parts, list) or not parts or not isinstance(wires, list) or not wires:
        raise ValueError(f"parts is a parts list, [{{\"part_number\": \"MAX3232\", \"item\": \"...\"}}], and connections its wires: {bw.FORM}")
    res = bw.check([{"item": p} if isinstance(p, str) else p for p in parts], wires, words=str(args.get("words") or ""))
    problems = [f"{'WRONG' if r['level'] == 'wrong' else 'ASK'}: {r['says']}" + (f" {r['why']}" if r["why"] else "") + (f" Passes when {r['passes_when']}." if r["passes_when"] else "") for r in res["rows"]]
    named = ", ".join(p["part"] for p in res["parts"]) or "none"
    return _envelope(bool(res["parts"]), f"{res['connections']} connections, {res['wrong']} wrong, {res['ask']} to ask; boards HS knows: {named}", res,
                     problems=problems + [f"the pin is not known: {p}" for p in res["pins_not_known"]] + [f"NOT KNOWN: {x}" for x in res["not_confirmed"]], sources=[r["from"].split(",")[0].split(": ")[0] for r in res["rows"] if r["from"].startswith("http")], boundary=res["claim_boundary"])


def _harness_check(args, project):
    """Standalone point-to-point wiring harness check, without a stored machine project or KiCad board."""
    from pydantic import ValidationError

    from . import wiring_harness as wh

    raw_name = args.get("name")
    name = "harness" if raw_name is None else raw_name
    if not isinstance(name, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", name):
        raise ValueError("name must match [A-Za-z0-9_-]{1,64}")
    spec = args.get("specification")
    spec_file = args.get("specification_file")
    if args.get("connections") is not None:
        if spec is not None or spec_file is not None:
            raise ValueError("give connections with parts, or a specification, not both")
        return _boards_check(args)
    if (spec is None) == (spec_file is None):
        raise ValueError("give exactly one of specification or specification_file, or parts with connections")
    if spec_file is not None:
        if not isinstance(spec_file, str) or not spec_file.strip():
            raise ValueError("specification_file must be a file path")
        path = _readable(spec_file, project)
        try:
            spec = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError) as exc:
            raise ValueError(f"cannot read harness specification {path.name}: {exc}") from exc
    try:
        res = wh.assess_standalone(spec)
    except ValidationError as exc:
        # say where the specification is wrong in a line each, not as a validator's dump
        lines = [f"{'.'.join(str(part) for part in err['loc']) or 'specification'}: {err['msg']}"
                 + (f" (got {err['input']!r})" if isinstance(err.get("input"), (str, int, float)) else "")
                 for err in exc.errors()[:12]]
        more = len(exc.errors()) - len(lines)
        raise ValueError("the harness specification is not in the expected form: " + "; ".join(lines)
                         + (f"; and {more} more" if more > 0 else "")) from None
    if project is not None:
        out = _project_path(project, f"wiring/{name}")
        (out / "harness_cut_list.csv").write_text(res["cut_list_csv"], encoding="utf-8")
        (out / "harness.wireviz.yml").write_text(res["wireviz_document"], encoding="utf-8")
        (out / "harness_check.json").write_text(
            json.dumps(res, indent=2, sort_keys=True, ensure_ascii=False) + "\n", encoding="utf-8"
        )
        res["files_in_project"] = sorted(str(p.relative_to(project.root)) for p in out.rglob("*") if p.is_file())
    problems = [
        f"{row['severity']} {row['code']} {row['target']}" + (f": {row['reason']}" if row["code"].startswith("board_") else "")
        for row in sorted(res["harness_issues"], key=lambda r: (r["severity"] != "blocked", not r["code"].startswith("board_")))
        if row.get("severity") in ("blocked", "unresolved")
    ]
    if len(problems) > 39:
        rest = len(problems) - 38
        problems = problems[:38] + [f"... and {rest} more issues"]
    # One line for what no standalone check assesses, so the check stays open without burying the harness's own issues.
    problems.append("unresolved: materials and contract sources are not assessed by a standalone check")
    s = res["report"]["summary"]
    own = res["harness_issues"]
    summary = (
        f"{res['status']}: {s['endpoint_count']} endpoints, {s['wire_count']} wires, {s['net_count']} nets; "
        f"{sum(i['severity'] == 'blocked' for i in own)} blocked and "
        f"{sum(i['severity'] == 'unresolved' for i in own)} unresolved of the harness's own, plus what a standalone "
        "check never assesses"
    )
    return _envelope(False, summary, res, problems=problems, boundary=res["claim_boundary"])


def _part_signal(args, _project):
    from . import board_facts as bf
    from .signal_match import look_up

    query = str(args.get("query") or "")
    got = look_up(query, str(args.get("senses") or ""), str(args.get("reads") or ""))
    if not query:
        return got | _envelope(got["found"], f"{len(got['parts'])} parts fit" if got["found"] else "Not known: no part HS knows fits. Ask with fewer words", got)
    pins = bf.look_up(query)
    from . import part_facts

    stands = [a["says"] + ("" if a["judge"] else ". HS may only ask by this: read the line in the maker's sheet and hand it in with hs_part_confirm") for a in part_facts.answers({"value": query}).values()]
    if stands and not got["found"] and not pins["found"]:
        return got | {"found": True} | _envelope(True, stands[0], {"stands": stands}, boundary=bf.BOUNDARY)
    if not got["found"] and not pins["found"]:
        return got | _envelope(False, pins["says"], {"found": False, "near": pins["near"]})
    says = "; ".join(g["means"] for g in got.get("gives", [])) if got["found"] else ""
    return got | {"found": True} | _envelope(True, f"{pins['what'] if pins['found'] else got.get('what')}" + (f": {says}" if says else ""), {**({"signal": got} if got["found"] else {}), **({"stands": stands} if stands else {}), **({"pins": pins["card"].splitlines()} if pins["found"] else {"pins": [f"not known: {pins['says']}"]})},
                     boundary=bf.BOUNDARY)


def _part_confirm(args, _project):
    from . import part_facts

    try:
        kept = part_facts.confirm(str(args["part"]), str(args.get("limit") or "supply"), float(args["value"]), str(args["quote"]), str(args["sheet"]), pin=args.get("pin") or None, also=tuple(args.get("also") or ()))
    except (ValueError, OSError) as exc:
        return _envelope(False, f"not kept: {exc}", {}, problems=[str(exc)])
    return _envelope(True, f"kept: {args['part']} {kept['param']} {kept['value']:g} V, by the maker's own line", kept)


def _worth(args, _project):
    from . import worth_case
    try:
        got = worth_case.of_fields(args["fields"], args.get("design_dir"), args.get("open_pages") is not False)
    except worth_case.BadWorth as exc:
        return _envelope(False, "not in the form HS reads", {}, problems=[str(exc)])
    return _envelope(True, f"{got['verdict']['title']}: {got['verdict']['says']}", got, sources=[r["link"] for r in got["price"]["rows"] if r["counts"] and r["link"]], boundary=got["claim_boundary"])


def _bom_check(args, _project):
    """A parts list against a budget: every line must name where its price came from, and the list must show what was
    salvaged. HS exists to turn junk into working hardware, so a list with no reused part needs a recorded reason."""
    lines = list(args.get("lines") or [])
    if not lines:
        raise ValueError("lines are required: [{item, qty, unit_usd, source, origin?}]")
    budget = args.get("budget_usd")
    problems, rows, total = [], [], 0.0
    new_spend, salvaged, diverted_g, replaced_usd = 0.0, [], 0.0, 0.0
    estimated: list[Any] = []
    for i, line in enumerate(lines):
        qty, unit = float(line.get("qty", 1)), line.get("unit_usd")
        origin = str(line.get("origin") or "new").lower()
        if origin not in ("new", "used", "salvaged"):
            problems.append(f"{line.get('item', i)}: origin must be new, used or salvaged")
            origin = "new"
        if unit is None:
            problems.append(f"{line.get('item', i)}: no price (a salvaged part is priced at what it costs to get, often 0)")
            continue
        ext = qty * float(unit)
        total += ext
        source = str(line.get("source") or "")
        if origin == "salvaged":
            # a salvaged part is cited by the donor it comes out of, not a shop page
            if not source.startswith(("donor:", "http://", "https://")):
                problems.append(f"{line.get('item', i)}: a salvaged part must name its donor (source 'donor:<what it comes out of>')")
            salvaged.append(line.get("item", i))
            diverted_g += qty * float(line.get("mass_g") or 0)
            replaced_usd += qty * float(line.get("new_equivalent_usd") or 0)
        else:
            new_spend += ext
            if str(line.get("price_basis") or "").lower() == "estimate":
                estimated.append(line.get("item", i))
            elif not source.startswith(("http://", "https://")):
                problems.append(f"{line.get('item', i)}: price has no source URL (declared, not cited); if it is an estimate, say price_basis: 'estimate'")
        rows.append({**line, "origin": origin, "extended_usd": round(ext, 2)})
    if budget is not None and total > float(budget):
        problems.append(f"total US${total:.2f} is over the US${float(budget):.2f} budget")
    reason = str(args.get("salvage_rejected_because") or "").strip()
    if not salvaged and not reason:
        problems.append("no salvaged part: HS's first strategy is reuse, so name the donors, or say why salvage does not fit "
                        "(salvage_rejected_because)")
    share = len(salvaged) / len(rows) if rows else 0.0
    salvage = {"salvaged_lines": len(salvaged), "salvage_share_of_lines": round(share, 2), "new_spend_usd": round(new_spend, 2),
               "mass_diverted_g": round(diverted_g, 1), "new_equivalent_replaced_usd": round(replaced_usd, 2),
               "salvage_rejected_because": reason or None}
    summary = (f"US${total:.2f} for {len(rows)} lines" + (f" against US${float(budget):.2f}" if budget is not None else "")
               + f"; {len(salvaged)} salvaged, US${new_spend:.2f} new" + (f"; {len(estimated)} estimated" if estimated else ""))
    return _envelope(True, summary, {"lines": rows, "total_usd": round(total, 2), "budget_usd": budget, "salvage": salvage},
                     problems=problems,
                     sources=[str(l.get("source")) for l in lines if str(l.get("source") or "").startswith("http")],
                     boundary="Shop prices on the day they were read; shipping, tax and stock change. A salvaged part is "
                              "assumed to work until the donor is opened and the part is tested.")


def _buildability_gate(args, project):
    """Deterministic hardware buildability gate on a design directory (routing, DRC, MCU/CM5 boot, BOM coverage, STEP fit, SPICE fidelity)."""
    from . import buildability_gate

    raw = str(args.get("design_dir") or "").strip()
    if not raw:
        raise ValueError("design_dir is required")
    p = Path(raw)
    if not p.is_absolute():
        ws = _workspace()
        roots = [ws] if ws else []
        roots.append(REPO)
        p = next((r / p for r in roots if (r / p).is_dir()), roots[0] / p)
    p = p.resolve()
    if not p.is_dir():
        raise FileNotFoundError(f"design_dir not found: {raw}")
    rep = buildability_gate.audit_design(p)
    n_pcb = len(rep.get("pcbs") or [])
    n_prob = len(rep.get("problems") or [])
    summary = f"{p.name}: {'PASS' if rep['ok'] else f'FAIL ({n_prob} problem(s))'} across {n_pcb} PCB(s)"
    return _envelope(rep["ok"], summary, rep, problems=rep.get("problems") or [], boundary=rep["claim_boundary"])


def _clamshell_hinge(args, _project):
    """Check clamshell lid swing clearance and rolling-loop FPC bend radius/slot travel."""
    from . import clamshell_hinge

    rep = clamshell_hinge.check(dict(args["spec"]))
    lo, hi = rep["angles_deg"]
    n_prob = len(rep.get("problems") or [])
    status = "PASS" if rep["ok"] else f"FAIL ({n_prob} problem(s))"
    summary = f"0-{hi:g} deg: {status}, max overlap {rep['max_overlap_mm2']} mm2"
    return _envelope(rep["ok"], summary, rep, problems=rep.get("problems") or [], boundary=rep["authority"])


def _salvage_spec_check(args, _project):
    """Check salvaged BOM lines against donor worst-case ranges and list the donors' first tests."""
    from . import salvage_spec, splice_lines
    from .junk_catalogue import catalogue

    bom = list(args.get("bom") or [])
    cat = catalogue()
    problems = salvage_spec.check_salvaged_bom(bom, cat)
    if args.get("test_procedure") is not None:
        problems += salvage_spec.check_first_tests(bom, cat, str(args["test_procedure"]))
    unmet, not_shown = splice_lines.check(bom)
    problems += unmet
    rep = {"worst_case": salvage_spec.worst_case_params(bom, cat), "splices_not_shown": not_shown,
           "first_tests": salvage_spec.first_tests(bom, cat),
           "pickup_checks": salvage_spec.pickup_checks(bom), "problems": problems}
    n = sum(1 for line in bom if isinstance(line, dict) and str(line.get("origin") or "").lower() == "salvaged")
    summary = f"{n} salvaged line(s): " + ("PASS" if not problems else f"FAIL ({len(problems)} problem(s))")
    return _envelope(not problems, summary, rep, problems=problems,
                     boundary="Catalogue ranges for a typical donor of that class; the actual donor is unmeasured "
                              "until its first tests are run.")


def _salvage_fit(args, _project):
    """Check that a salvaged donor part's hole, shaft or slot takes its mating part (seated and inserted)."""
    import json as _json
    from . import salvage_fit

    interface = dict(args["interface"])
    if args.get("geometry_path"):
        rep = salvage_fit.check_fit(args["geometry_path"], interface)
    else:
        try:
            records = _json.loads(salvage_fit.DATA.read_text())["donors"]
            rep = salvage_fit.check_catalogue_fit(records, args["donor"], interface)
        except (OSError, ValueError, KeyError, TypeError) as exc:
            rep = salvage_fit._hold(f"catalogue unavailable: {exc}")
    ok = rep.get("status") == "pass"
    summary = f"{rep.get('status', 'hold').upper()}: {rep.get('reason', '')}"
    return _envelope(ok, summary, rep, problems=[] if ok else [summary], boundary=rep.get("claim_boundary", ""))


def _prompt_to_job(args, _project):
    """Turn a plain-English hardware goal into a scoped HS job folder with a mutation-tested acceptance.py."""
    from . import prompt_to_job

    prompt = str(args.get("prompt") or "").strip()
    if not prompt:
        raise ValueError("prompt is required")
    slug = prompt_to_job._slug(str(args.get("name") or prompt))
    out_raw = str(args.get("out_dir") or "").strip()
    out_dir = Path(out_raw) if out_raw else (Path.home() / ".cache" / "hs-agent-jobs" / slug)
    reader = rule_reader = None
    if args.get("second_reader"):
        from . import behaviour_reader, request_reader

        def rule_reader(text):
            return behaviour_reader.read(text, model=str(args.get("reader_model") or "neon"),
                                         account=str(args.get("reader_account") or ""))

        def reader(text):
            return request_reader.read(text, model=str(args.get("reader_model") or "neon"),
                                       account=str(args.get("reader_account") or ""))
    res = prompt_to_job.scaffold_job(
        prompt,
        out_dir,
        name=args.get("name"),
        budget_ntd=args.get("budget_ntd"),
        budget_usd=args.get("budget_usd"),
        verify_mutants=bool(args.get("verify_mutants", True)),
        reader=reader,
        rule_reader=rule_reader,
    )
    mc = res.get("mutation_check") or {}
    second = res.get("request_reading") or {}
    summary = (
        f"{res['slug']} ({', '.join(res['domains'])}): scaffolded {len(res['files'])} files"
        + (f"; mutants caught {mc.get('caught')}/{mc.get('total')}" if mc else "")
        + (f"; second reader: {len(second.get('settled', []))} field(s) agreed, {len(second.get('open', []))} open"
           if second.get("ran") else f"; second reader did not run: {second.get('why')}" if second else "")
    )
    probs = [] if res["ok"] else ["generated acceptance.py failed its own mutation self-check"]
    return _envelope(res["ok"], summary, res, problems=probs, boundary=res["claim_boundary"])


def _bom_pricing_audit(args, _project):
    """Audit an industrial job BOM or Design-Loop PCB spec against distributor pricing, stock, and lifecycle data."""
    from . import bom_pricing_audit

    root = repo_root()
    allow_net = bool(args.get("allow_network", False))

    def lines_of(res):
        """(all known, what is not): a price nobody could look up is not an audited price."""
        lost = [f"{x['part_number'] or 'line ' + str(x['index'] + 1)}: HS has no distributor record of it, so its price, stock and lifecycle are not checked" for x in res["lines"] if not x["matched_part"]]
        return bool(res["lines"]) and not lost, lost or ([] if res["lines"] else ["there is no line to check"])

    if args.get("job"):
        res = bom_pricing_audit.audit_job_by_name(str(args["job"]), root)
        s = res["summary"]
        summary = (
            f"{args['job']}: {s['matched_lines']}/{s['total_lines']} lines matched, "
            f"{s['lifecycle_alerts']} lifecycle alerts, {s['price_drift_count']} price drift"
        )
        ok, lost = lines_of(res)
        return _envelope(ok, summary + (f"; {len(lost)} unknown, not checked" if lost else ""), res, problems=lost, boundary=res["claim_boundary"])
    if args.get("bom") is not None:
        res = bom_pricing_audit.audit_industrial_bom(list(args["bom"]))
        s = res["summary"]
        summary = f"Industrial BOM: {s['matched_lines']}/{s['total_lines']} lines matched, {s['lifecycle_alerts']} lifecycle alerts"
        ok, lost = lines_of(res)
        return _envelope(ok, summary + (f"; {len(lost)} unknown, not checked" if lost else ""), res, problems=lost, boundary=res["claim_boundary"])
    if args.get("design_board") or isinstance(args.get("design"), dict):
        if args.get("design_board"):
            bname = str(args["design_board"])
            design_path = root / "projects" / "design-loop" / bname / "design.json"
            if not design_path.is_file():
                raise ValueError(f"unknown design_board {bname}")
            spec = json.loads(design_path.read_text(encoding="utf-8"))
        else:
            spec = dict(args["design"])
        res = bom_pricing_audit.audit_design_board_bom(
            spec,
            boards=int(args.get("boards", 1) or 1),
            allow_network=allow_net,
        )
        s = res["summary"]
        summary = (
            f"PCB BOM ({res.get('status')}): {s['matched_groups']}/{s['total_groups']} groups matched"
            + (f", US${s['per_board_usd']}/board" if s.get("per_board_usd") is not None else "")
        )
        lost = [f"{', '.join(g['refs'][:6])} ({g['value'] or g['mpn'] or g['lcsc'] or 'no value'}): not found in the catalogue, so its price and stock are not checked" for g in res["unmatched"]]
        if res.get("status") != "ok":
            lost = ["the parts catalogue is not on this machine, so nothing was looked up: call again with allow_network"]
        return _envelope(not lost and bool(res["lines"]), summary, res, problems=lost, sources=[res["source"]] if res.get("source") else [],
                         boundary=res["claim_boundary"])
    raise ValueError("Provide job, bom, design_board, or design.")


# ---------------------------------------------------------------------------------------------------- registry


TOOLS: dict[str, ToolSpec] = {t.name: t for t in [
    ToolSpec("hs_project_open", "Open an objective project: the one place an engineering objective's research, decisions, "
             "checks and artifacts are kept. Returns project_id.",
             {"type": "object", "properties": {"objective": {"type": "string"}, "constraints": {"type": "object"},
                                               "acceptance": {"type": "array", "items": {"type": "string"}}}, "required": ["objective"]},
             _project_open),
    ToolSpec("hs_project_record", "Record research (with sources), a decision (choice, because, alternatives) or a note on a project.",
             _obj({"kind": {"type": "string", "enum": ["research", "decision", "note"]}, "title": {"type": "string"},
                   "sources": {"type": "array", "items": {"type": "string"}}, "choice": {"type": "string"},
                   "because": {"type": "string"}, "alternatives": {"type": "array"}, "details": {"type": "object"}},
                  ["project_id", "kind", "title"]), _project_record),
    ToolSpec("hs_assess_substitution", "Screen an explicit declared assembly and candidate using the substitution evaluator. "
             "Returns checks, missing measurements and a JSON handoff for the Workbench. No native CAD, source validation, "
             "saved project change or physical approval. Missing facts stay unknown; adaptation or unresolved checks are not a pass.",
             _obj({"specification": {"type": "object", "description": "Full SubstitutionSpecification: parts, connections, replace_part_id, candidate, optional enclosure and scenarios. See /v1/engineering/parts/substitution/schema."}}, ["specification"]),
             _assess_substitution, check_key=lambda a: f"substitution:{a.get('specification', {}).get('replace_part_id', 'unknown')}"),
    ToolSpec("hs_measurements_needed", "What to measure on a part, or look up, before a check can be trusted: for the named "
             "parameters that are missing, unknown or assumed, and for every unknown finding of a part-substitution "
             "report. Each item says what to measure and how, the instrument, the conditions to state and any safety "
             "warning; readings that could rule the part out come first. Values only a datasheet can give are listed "
             "separately.",
             _obj({"parts": {"type": "array", "items": {"type": "object"}, "description": "[{part_id, origin?: new | salvaged | "
                   "off-brand, parameters?: {key: {value, unit, basis}}}]; readings already recorded on the project are "
                   "taken into account. For a salvaged or off-brand part, measurable figures taken from a listing are "
                   "returned under to_verify"},
                   "needs": {"description": "parameter keys every part needs, or {part_id: [keys]}; a parameter of a "
                             "port is named <port_id>.<key>, for example pwr.fan_running_current_a"},
                   "substitution_report": {"type": "object", "description": "a part-substitution report with its checks"}}, []),
             _measurements_needed, category="research"),
    ToolSpec("hs_record_readings", "Record caliper, ruler, scale or multimeter readings (and label or datasheet values) for one "
             "part on the project. Each is checked for unit, shape, plausible range and the conditions it must state; one "
             "bad reading rejects the batch. A value only a datasheet can give cannot be recorded as measured. Recording "
             "never passes a check: earlier checks become open until they are run again (all of them, unless affects names "
             "the ones that used these numbers).",
             _obj({"part_id": {"type": "string"},
                   "readings": {"type": "array", "items": {"type": "object"}, "description": "[{key, value, unit, port_id?, "
                                "basis?: measured (default) | datasheet | given | assumed, instrument, tolerance, conditions?, "
                                "sample_count?, source?}]"},
                   "allow_override": {"type": "boolean", "description": "replace an earlier datasheet or measured value, "
                                      "keeping the earlier record"},
                   "affects": {"type": "array", "items": {"type": "string"}, "description": "the checks that used these "
                               "numbers, by the names hs_project_status gives them; left out, every earlier check on "
                               "the project becomes open until it is run again"}}, ["project_id", "part_id", "readings"]),
             _record_readings, check_key=lambda a: f"readings:{a.get('part_id')}", category="artifact"),
    ToolSpec("hs_project_write_artifact", "Save a text deliverable (software, config, wiring list, procedure) on the project, "
             "with its purpose, sources and what it has not been tested on.",
             _obj({"path": {"type": "string"}, "content": {"type": "string"}, "purpose": {"type": "string"},
                   "sources": {"type": "array", "items": {"type": "string"}}, "claim_boundary": {"type": "string"}},
                  ["project_id", "path", "content"]), _write_artifact, check_key=lambda a: f"artifact:{a.get('path')}",
             category="artifact"),
    ToolSpec("hs_project_link_design", "Link this objective to a stored machine project (HS's engineering design spine, saved "
             "through the product API): hs_project_status then shows the design's revision, achieved release state and "
             "release blockers beside the objective's own checks. Read-only on the design.",
             _obj({"design_project_id": {"type": "string"}}, ["project_id", "design_project_id"]), _project_link_design,
             category="research"),
    ToolSpec("hs_project_status", "Where a project stands: software-checked items, open problems, what only a physical build "
             "can show, decisions, research and artifacts.", _obj({}, ["project_id"]), _project_status),
    ToolSpec("hs_junk_lookup", "Salvage first: which discarded devices (phones, robot vacuums, toy cars, laptop batteries, "
             "hoverboards, printers...) give the modules a design needs, the fewest donors that cover them, what to test first, "
             "hazards and prices last seen in Taiwan.",
             _obj({"needs": {"type": "array", "items": {"type": "string"}},
                   "owned": {"type": "array", "items": {"type": "string"},
                             "description": "catalogue device ids the client already has; offered first"}}, ["needs"]),
             _junk_lookup, category="research"),
    ToolSpec("hs_splice_map", "Take a used or broken device apart for its functions: what its modules are, what each needs to work elsewhere, whether the rest runs without a "
             "part, which device gives a function, and how one device gets a part of another (supply, signal, control): fits, may not run when low, too weak or can "
             "destroy it, with both figures and the piece that is missing. Each answer has its evidence and the model it was "
             "seen on, or says that nobody knows and how to find out. Phones, laptops, inkjet printers, routers, cordless drills.",
             _obj({"ask": {"type": "string", "description": "the question in a sentence, instead of the fields below"},
                   "device": {"type": "string", "description": "a device by name or map id; alone: everything it gives"},
                   "modules": {"type": "array", "items": {"type": "string"}, "description": "with device: all that is known of these modules"},
                   "without": {"type": "array", "items": {"type": "string"}, "description": "with device: does it run without these, what must stay"},
                   "model": {"type": "string", "description": "with without: only what was seen on this model"},
                   "from_device": {"type": "string", "description": "with device and want: the device whose module it gets"},
                   "want": {"type": "string", "description": "the function to get out of from_device, such as screen"},
                   "need": {"type": "string", "description": "a function in words, such as a motor with a position sensor: which devices give it"}}),
             _splice_map, category="research"),
    ToolSpec("hs_prior_art_search", "Search what already exists before building: HS's own past findings (docs, examples, "
             "project records, the weekly landscape register), GitHub projects by stars, BoardRepo boards and GitHub KiCad files, "
             "with licences.",
             _obj({"query": {"type": "string"}, "limit": {"type": "integer"}, "sources": {"type": "array", "items": {"type": "string"}},
                   "extension": {"type": "string"}}, ["query"]), _prior_art, category="research"),
    ToolSpec("hs_model_search", "Look for an existing 3D model before drawing a part: ready-made parametric parts (screws, heat-set inserts, "
             "bearings, threads, gears, hinges), open CAD libraries, KiCad's connectors and GitHub, each with its licence and what may be done with it "
             "(adapt, use unchanged, look only). Then call again with take to download one, measured and recorded. When a model is used, its credit "
             "line must stand in the design's files.",
             _obj({"query": {"type": "string", "description": "what to look for; up to three names for the same thing with | between them, as in fan duct | fan shroud"},
                   "contents": {"type": "array", "items": {"type": ["string", "object"]}, "description": "what the part has to hold or fit, by name; files naming one come first"},
                   "limit": {"type": "integer"},
                   "take": {"type": "string", "description": "the id of a model from an earlier search, to download it"},
                   "use": {"type": "string", "enum": ["adapt", "use unchanged"], "description": "what you will do with the file taken; adapt when left out"}}),
             _model_search, category="research"),
    ToolSpec("hs_part_model", "Believable solids of the parts machines are made of, with real sizes and named, coloured sub-parts: stepper, gear, DC and servo motors, pumps, tubing, "
             "limit switches, buttons, buzzers, relays, terminal blocks, Arduino, ESP32 and module boards, power adapters and supplies, fans, heaters, extrusion, rods, lead screws, belts, pulleys, "
             "bearings, screws, project boxes, tanks, buckets, bottles, curtains. With no part it lists the kinds, their sizes and how each lies; with find it names the kind for each line of a parts "
             "list. Each says where its figures come from, and is marked a stand-in when it is only typical of its kind. To put parts together use hs_machine_model.",
             _obj({"part": {"type": "string", "description": "the kind; leave out for the list"},
                   "find": {"type": "array", "items": {"type": "string"}, "description": "lines of a parts list, to learn which kind each is"},
                   "params": {"type": "object", "description": "sizes to change, by the names in the list"},
                   "part_number": {"type": "string", "description": "the part number in the parts list"}, "name": {"type": "string"}}), _part_model),
    ToolSpec("hs_machine_model", "Build the 3D model of the whole machine, design/cad/assembly.step, from a written list: bought parts by kind, the design's own STEP files and routed boards, and "
             "made parts from simple shapes, each with a place, a turn and a colour. No CAD code is needed. Then it checks overlaps, loose parts and whether everything in machine.json's parts list is "
             "shown, and returns named points (shafts, outlets, holes) to place the next part by.",
             _obj({"spec": {"type": "object", "description": _MACHINE_SPEC}, "name": {"type": "string", "description": "the file's name, assembly when left out"},
                   "settle": {"type": "boolean", "description": "true: where bought parts overlap or float, HS puts them on the floor of their box, through its lid or clear of each other, and says what it moved"}}, ["spec"]), _machine_model,
             check_key=lambda a: "machine_model"),
    ToolSpec("hs_assembly_quality", "Does a design's 3D model show the machine, or only blocks? Compares its *assembly*.step with machine.json's parts list: bought parts with no body or only a plain "
             "box, moving parts and the thing the machine acts on left out, made parts with no name or colour. It does not judge beauty.",
             _obj({"design_dir": {"type": "string"}, "request": {"type": "string", "description": "the client's words, to know what the machine acts on"}}, ["design_dir"]), _assembly_quality,
             check_key=lambda a: "assembly_quality"),
    ToolSpec("hs_read_board", "Read a public BoardRepo board (README, size, layers, contents) as markdown.",
             _obj({"board": {"type": "string"}, "max_chars": {"type": "integer"}}, ["board"]), _read_board, category="research"),
    ToolSpec("hs_capability_search", "Search HS's own 600+ modules before building anything: each match's status (shipped, "
             "script-only, tests-only), tests and what it says it does; or give module to see what imports it and what it imports.",
             _obj({"query": {"type": "string"}, "module": {"type": "string"}, "limit": {"type": "integer"}}), _capability_search,
             category="research"),
    ToolSpec("hs_device_review", "Quantified review of a device plan (one microcontroller board, sensors, display, power, "
             "case): I2C bus, supply and power-bank runtime, thermal, antenna, mechanical fit and printing, every figure "
             "sourced or a listed assumption. Give spec, or example for a built-in device.",
             _obj({"spec": {"type": "object"}, "example": {"type": "string"}}), _device_review),
    ToolSpec("hs_route_economics", "Expected value per unit of each commercial route for one candidate asset (repair and "
             "sell, part out, refurbish...): success probability, failure proceeds and every expense class, break-even and "
             "bid ceiling at a target margin. A missing expense stays missing, never zero.",
             _obj({"case": {"type": "object", "description": "{candidate_id, currency, market, routes: [{route_id, action, "
                            "currency, success_probability, probability_evidence, sale_proceeds, failure_proceeds, expenses: "
                            "{acquisition, material_and_fab, engineering, labor, quality, freight_and_tax, sales_and_payment, "
                            "warranty_and_returns}}]}; money is {amount, evidence_class}"}}, ["case"]), _route_economics),
    ToolSpec("hs_what_can_i_build", "From the modules already on the bench (salvaged or owned): every controller, display and "
             "sensor combination that plans cleanly, the ones one part away, and the single part that unlocks the most.",
             _obj({"have": {"type": "array", "items": {"type": "string"}, "description": "device-planner module ids"}}, ["have"]),
             _what_can_i_build, category="research"),
    ToolSpec("hs_device_lab", "Pack a device spec into a lab folder on the project a person can build from: plan, engineering "
             "review, printable case, firmware (optionally host-tested) and a status ladder HS ticks only as far as software goes.",
             _obj({"spec": {"type": "object"}, "example": {"type": "string"}, "name": {"type": "string"},
                   "host_test": {"type": "boolean"}}, ["project_id"]), _device_lab,
             check_key=lambda a: f"lab:{a.get('name') or 'device'}", category="artifact"),
    ToolSpec("hs_check_board_parts", "Check every LCSC-coded part on a KiCad schematic or netlist (e.g. from hs_component_board) "
             "against LCSC's listing: package and value mismatches, codes not found, out of stock.",
             _obj({"board": {"type": "string"}, "offline": {"type": "boolean"}}, ["board"]), _check_board_parts,
             check_key=lambda a: f"board_parts:{a.get('board')}"),
    ToolSpec("hs_import_eagle_module", "Draft a device-planner module (outline, header pads, nets, mounting holes) from a maker's "
             "Eagle .brd file pinned to a GitHub commit URL; electrical facts are listed as gaps to fill from a cited page.",
             _obj({"brd": {"type": "string"}, "url": {"type": "string", "description": "https://github.com/<o>/<r>/blob/<commit>/..."},
                   "module_id": {"type": "string"}, "name": {"type": "string"}, "kind": {"type": "string"},
                   "mirror": {"type": "boolean"}}, ["brd", "url", "module_id"]), _import_eagle_module, category="research"),
    ToolSpec("hs_record_outcome", "Record a measured sale or job (acceptance, settled payment, receipted revenue and costs) on "
             "the project's append-only outcome ledger, separate from hs_route_economics' estimates.",
             _obj({"transaction": {"type": "object", "description": "{transaction_id, candidate_id, route_id, currency, "
                                   "acceptance_status, acceptance_reference, payment_status, payment_reference, revenue, costs}"}},
                  ["project_id", "transaction"]), _record_outcome, check_key=lambda a: "commercial_outcome", category="artifact"),
    ToolSpec("hs_salvage_resources", "Donors on the linked design project and the bench tools at hand (printer, meter...) as one "
             "graph by stable id: each donor's contract state, what it can do, and whether it is verified for a build.",
             _obj({"donors": {"type": "array", "items": {"type": "object"}, "description": "[{donor_id, label}]"},
                   "lab_tools": {"type": "array", "items": {"type": "object"}, "description": "[{operator_id, kind, display_name, "
                                 "capabilities, limits, available, simulated_only}]"},
                   "design_project_id": {"type": "string"}}, ["project_id"]), _salvage_resources, category="research"),
    ToolSpec("hs_identify_part", "Look a chip or module marking up in KiCad's ~20,000 library symbols (offline): exact, "
             "variant and family matches with datasheet links and default footprints. For salvaged boards.",
             _obj({"marking": {"type": "string"}, "limit": {"type": "integer"}}, ["marking"]), _identify_part, category="research"),
    ToolSpec("hs_battery_runtime", "How long a device that sleeps and wakes runs on a battery: average current from its "
             "phases (mA and seconds per wake-up) and sleep current, as a range with cited self-discharge.",
             _obj({"capacity_mah": {"type": "number"}, "period_s": {"type": "number"},
                   "phases": {"type": "array", "items": {"type": "object"}, "description": "[{label, ma, seconds}] per wake-up"},
                   "sleep_ua": {"type": "number"}, "self_discharge_pct_month": {"type": "array", "items": {"type": "number"}}},
                  ["capacity_mah", "period_s", "phases", "sleep_ua"]), _battery_runtime),
    ToolSpec("hs_prop_hover", "Static thrust and shaft power of a small propeller at a target thrust from the UIUC "
             "Propeller Database's measured coefficients (refuses to extrapolate past the measured range).",
             _obj({"prop": {"type": "string", "description": "UIUC name such as gwsdd_3x3"}, "thrust_g": {"type": "number"},
                   "propdb_zip": {"type": "string"}}, ["prop", "thrust_g"]), _prop_hover),
    ToolSpec("hs_size_arm_actuators", "Pick the lightest cited servo per arm joint for a payload, counting the servos' own weight, "
             "against a stated share of stall torque.",
             _obj({"links_mm": {"type": "array", "items": {"type": "number"}}, "payload_kg": {"type": "number"},
                   "safety_factor": {"type": "number"}, "supply_v": {"type": "number"}, "max_stall_share": {"type": "number"},
                   "link_g_per_m": {"type": "number"}}, ["links_mm", "payload_kg", "supply_v", "max_stall_share"]), _arm),
    ToolSpec("hs_size_rover_drive", "Which cited Pololu gearmotors drive a wheeled rover: speed, torque and current against the maker's limits.",
             _obj({"mass_kg": {"type": "number"}, "wheel_mm": {"type": "number"}, "driven": {"type": "integer"},
                   "speed_m_s": {"type": "number"}, "slope_deg": {"type": "number"}, "crr": {"type": "number"},
                   "accel_m_s2": {"type": "number"}}, ["mass_kg", "wheel_mm", "speed_m_s"]), _drive),
    ToolSpec("hs_check_propulsion", "Multirotor hover power, time, thrust-to-weight and margins from a cited motor bench table "
             "(a table object, or the id of one in HS's library such as tmotor-f1404-3800kv-4s).",
             _obj({"spec": {"type": "object"}, "table": {"type": ["object", "string"]}}, ["spec"]), _propulsion),
    ToolSpec("hs_pick_propulsion", "Try every cited motor and prop for a multirotor: spec gives rotors, mass_without_motors_g, "
             "battery, esc_continuous_a and optionally frame.wheelbase_mm or max_prop_diameter_mm; ranks those that pass. "
             "Then hs_check_propulsion with the chosen table id and prop.",
             _obj({"spec": {"type": "object"}}, ["spec"]), _pick_propulsion),
    ToolSpec("hs_krt_route", "Route a placed .kicad_pcb with KiCadRoutingTools (MIT) using explicit power-net widths; "
             "returns the routed board path. Needs HARDWARE_SPLICER_KRT_SRC and HARDWARE_SPLICER_KRT_PYTHON.",
             _obj({"pcb": {"type": "string"}, "power_widths": {"type": "object", "description": "track width in mm by net name or pattern, e.g. {'*VIN_12V': 2.5}"}, "rules": {"type": "object", "description": "mm: {track?, clearance?, via_d?, via_drill?}"}}, ["pcb"]), _krt_route),
    ToolSpec("hs_route_copper", "Route a placed .kicad_pcb with Copper (copper-kicad-mcp, MIT: Freerouting plus its guided finisher) "
             "in KiCad 10's container; returns unrouted count, DRC and the routed KiCad 10 board. Needs HARDWARE_SPLICER_COPPER_* set.",
             _obj({"pcb": {"type": "string"}, "ignore_nets": {"type": "array", "items": {"type": "string"}}}, ["pcb"]), _route_copper),
    ToolSpec("hs_step_fit", "Fit check of any STEP assembly (SolidWorks, Fusion 360, Onshape, FreeCAD, KiCad export): part names from "
             "the STEP tree, overlapping pairs with their volume, tight gaps, loose parts, size, volumes, and masses from density_g_cm3 "
             "({part or '*': g/cm3}). Runs in the native CAD interpreter.",
             _obj({"step": {"type": "string"}, "near_mm": {"type": "number"}, "density_g_cm3": {"type": "object"}}, ["step"]), _step_fit),
    ToolSpec("hs_external_tools", "The outside tools HS plugs in (routers, checkers, CAD, interface, fab, data): licence, how HS "
             "uses each, status and what it measured. Filter by role or status.",
             _obj({"role": {"type": "string"}, "status": {"type": "string"}}), _external_tools),
    ToolSpec("hs_trace_current", "Check a routed .kicad_pcb's narrowest track on each net against a stated current (IPC-2221 "
             "chart fit): temperature rise per net, and the width that keeps it under max_rise_c (default 20 C).",
             _obj({"pcb": {"type": "string"}, "net_currents_a": {"type": "object"}, "max_rise_c": {"type": "number"},
                   "copper_um": {"type": "number"}}, ["pcb", "net_currents_a"]), _trace_current),
    ToolSpec("hs_firmware_compile", "Compile an Arduino sketch with arduino-cli for a board (fqbn, e.g. arduino:avr:uno): "
             "whether it builds, its errors, flash and RAM use. Installs nothing; names a missing core or library and how to get it. "
             "Needs HARDWARE_SPLICER_ARDUINO_CLI or arduino-cli in HARDWARE_SPLICER_TOOLS_DIR.",
             _obj({"sketch": {"type": "string"}, "fqbn": {"type": "string"}}, ["sketch", "fqbn"]), _firmware_compile),
    ToolSpec("hs_firmware_sim", "Run an Arduino AVR sketch in simavr: type serial commands at set times (script "
             "[[t_s, line]]), record pins (name: 'D2'), and check step rates, edge counts, levels and replies (expect) "
             "and minimum pulse widths (min_high_us). With plant, the sketch runs in closed loop against a process: "
             "plant.library describes a heated tank (thermal mass, optional tank, probe and level sensors, timed faults "
             "such as heater_failed_open, supply_cut, leak, probe_reads_zero) and the result says what happened to it. "
             "Needs arduino-cli and the simavr step harness.",
             _obj({"sketch": {"type": "string"}, "fqbn": {"type": "string"}, "seconds": {"type": "number"},
                   "script": {"type": "array"}, "pins": {"type": "object", "description":
                   "{name: chip port and bit}, e.g. {led: 'B5'} for an Uno's pin 13; not Arduino numbers"},
                   "inputs": {"type": "array", "description": "levels HS puts on input pins: [{pin: 'D2', at_s: 1.5, level: 1}] (chip ports)"},
                   "expect": {"type": "array", "description": "[{pin: a name from pins, at_s, level} or {pin, from_s, to_s, rate_hz, "
                              "tolerance} or {pin, from_s, to_s, rises} or {uart_contains}]"},
                   "min_high_us": {"type": "object"}, "mcu": {"type": "string"}, "hz": {"type": "integer"},
                   "plant": {"type": "object", "description": "dt_s, outputs {heater|fill|drain: pin}, analog {name: 'A0'}, "
                             "digital {name: pin}, analog_full_scale_v, library {kind: 'heated_tank', thermal, tank, probe, "
                             "level_switches, level_analog, inlet_c, dry_below_pct, faults}"}},
                  ["sketch", "fqbn", "pins"]), _firmware_sim),
    ToolSpec("hs_screw_drive", "Size a heavy screw drive (ball or trapezoidal screw, gear motor, brake) for a lift or "
             "press: Euler buckling, critical speed, ball-nut life and static safety or bronze-nut pressure, "
             "self-locking, motor torque and power, and whether the brake holds the back-driving load.",
             _obj({"load_n": {"type": "number"}, "speed_mm_s": {"type": "number"}, "screw": {"type": "object"},
                   "gear_motor": {"type": "object"}, "duty": {"type": "object"}, "stroke_mm": {"type": "number"}},
                  ["load_n", "speed_mm_s", "screw", "gear_motor"]), _screw_drive),
    ToolSpec("hs_steel_section", "Area, second moment, section modulus and weight of a steel section from its "
             "dimensions (kind rect_tube {b,h,t}, h_beam {h,b,tw,tf}, round_tube {d,t}, solid_rect {b,h}; mm).",
             _obj({"kind": {"type": "string"}}, ["kind"]), _steel_section),
    ToolSpec("hs_circuit_acceptance", "Run a control or power circuit (SPICE subcircuit built from HS's world parts: "
             "relays, contactors, breakers, E-stops, supplies, motor loads) through acceptance scenarios in ngspice: "
             "each scenario has a bench, expectations on node voltages and branch currents, and rating rules.",
             _obj({"design": {"type": "string", "description": "an ngspice netlist file (.cir) defining the circuit as a subcircuit"}, "scenarios": {"type": "array", "description": ("[{name, bench: 'netlist lines' or [lines] placing the subcircuit in its world, tran?: {step, stop}, expect: [{vector: "
                                  "'v(out)' or 'i(vsense)', at_s (one reading) or from_s and to_s (every reading in the window), one of above | "
                                  "below | abs_below | peak_above: number, why?}]}]")}, "rules": {"type": "array", "description": ("limits held in every scenario: [{match: 'regular expression over vector names', max_abs or max_rms: number, "
                              "rms_over_s?, from_s?, to_s?, what?}]")},
                   "timeout_s": {"type": "integer"}}, ["design", "scenarios"]), _circuit_acceptance),
    ToolSpec("hs_linear_axis", "Size a stepper-driven linear axis (lead screw or belt): screw efficiency and self-locking, "
             "travel and volume per microstep, force at full current, the driver current that stalls at a force limit "
             "(flags a limit that rests on the current setting alone), and top speed with the torque left there.",
             _obj({"transmission": {"type": "object"}, "motor": {"type": "object"}, "microsteps": {"type": "integer"},
                   "driver_current_a": {"type": "number"}, "supply_v": {"type": "number"}, "max_step_rate_hz": {"type": "number"},
                   "force_limit_n": {"type": "number"}, "working_force_n": {"type": "number"}, "bore_mm": {"type": "number"},
                   "piston_area_mm2": {"type": "number"}, "required_speed_mm_s": {"type": "number"}},
                  ["transmission", "motor"]), _linear_axis),
    ToolSpec("hs_fet_switching_loss", "Estimate a hard-switched power MOSFET's transition and conduction loss and junction "
             "temperature from datasheet figures: fet {qgd_nc, qgs_nc, ciss_pf, rds_on_mohm, rth_ja_c_w, tj_max_c}, driver "
             "{drive_current_a} or {rated_time_ns, rated_load_pf, swing_v}. First-order; flags a part within 25 C of its limit.",
             _obj({"fet": {"type": "object"}, "driver": {"type": "object"}, "vin_v": {"type": "number"}, "current_a": {"type": "number"},
                   "f_khz": {"type": "number"}, "vout_v": {"type": "number"}, "ambient_c": {"type": "number"}},
                  ["fet", "driver", "vin_v", "current_a", "f_khz"]), _fet_switching_loss),
    ToolSpec("hs_prism_route_metrics", "Read-only per-net copper length, via spans, stackup, and differential-pair length skew "
             "via KiCAD-Prism's standalone Rust CLI (prism-kicad, Apache-2.0; zero KiCad dependency). The skew limit depends on the "
             "interface: pass interface_class (usb_high_speed 3.81 mm; usb_full_speed has no sourced length limit) for every pair, "
             "or pair_classes ({glob on pair stem or net name: class}); with no class a pair is only an observation. "
             "max_diff_skew_mm overrides both. Needs prism-kicad on PATH or HARDWARE_SPLICER_PRISM_BIN set.",
             _obj({"project": {"type": "string"}, "max_diff_skew_mm": {"type": "number"},
                   "interface_class": {"type": "string", "enum": ["usb_high_speed", "usb_full_speed"]},
                   "pair_classes": {"type": "object", "additionalProperties": {"type": "string", "enum": ["usb_high_speed", "usb_full_speed"]}}},
                  ["project"]), _prism_route_metrics),
    ToolSpec("hs_atlas_intake", "Read a Cite-Refinery atlas lead packet (cite-refinery.atlas-lead-handoff.v1): check its digest, "
             "target and age, and sort its tools into those HS already integrates, known candidates and new leads to test.",
             _obj({"packet": {"type": "string"}, "target": {"type": "string"}, "max_age_days": {"type": "number"},
                   "allow_stale": {"type": "boolean"}}, ["packet"]), _atlas_intake),
    ToolSpec("hs_rocker_bogie", "Six-wheel rocker-bogie: wheel load split from the link geometry, highest step the front wheels "
             "climb (quasi-static edge model up to one wheel radius, then a wall-friction phase), and with spec.drive the cited "
             "gearmotors ranked by step-torque margin.",
             _obj({"spec": {"type": "object"}}, ["spec"]), _rocker_bogie),
    ToolSpec("hs_delay_chain", "Add the delays between joined devices, cause to effect, and hold them to a limit: a stage is a fixed time, a range or a wait for a "
             "clock tick; two effects of one cause are compared, also as a distance at a speed. Names what starting earlier can mend and what it cannot.",
             _obj({"chains": {"type": "array", "description": "[{name, stages: [{name, ms: 4 | [2, 10] | [2, 5, 10], or every_ms: 16.7, basis: measured | published | calculated | assumed, source?}], "
                              "ahead_ms?: started this much earlier on purpose, limit?: 'sound_and_picture' or {late_ms?, early_ms?}}]"},
                   "together": {"type": "array", "description": "[{first, second: chain names, apart_ms?: most allowed, speed?, unit?, off_by?: most distance allowed}]"}}, ["chains"]), _delay_chain),
    ToolSpec("hs_shared_supply", "One adapter, port or socket for several devices: does it carry them in every way they are used together, with their peaks, the "
             "converters between and the drop in the cable? For a battery's runtime use hs_energy_budget.",
             _obj({"source": {"type": "object", "description": "{name?, v, a, cable?: {awg, m}}"},
                   "converters": {"type": "array", "description": "[{name, from: 'source' or another converter, v, a?, efficiency}]"},
                   "loads": {"type": "array", "description": "[{name, on: 'source' or a converter, w or a, peak_w? or peak_a?, min_v?, cable?: {awg, m}}]"},
                   "modes": {"type": "object", "description": "{mode: [load names that run together]}; left out: all at once"}, "margin": {"type": "number", "description": "share of the limit to keep free, 0.2 if left out"}},
                  ["source", "loads"]), _shared_supply),
    ToolSpec("hs_projected_light", "A projector's picture on a surface, straight on or slanted, by way of a mirror or not: its size from the throw ratio, corners and "
             "keystone, the largest upright picture left, lux and contrast against the room, and the mirror it takes to catch the beam.",
             _obj({"projector": {"type": "object", "description": "{throw_ratio, pixels: [w, h], lumens?, lens_shift?: 0.5 when the picture's lower edge is level with the lens}"},
                   "distance_m": {"type": "number", "description": "the whole way of the light, by the mirror"}, "turn_deg": {"type": "number", "description": "surface turned sideways from square on"},
                   "rise_deg": {"type": "number", "description": "surface tilted from square on; light thrown 30 degrees above level at a ceiling is 60"},
                   "keeps": {"type": "array", "description": "shares of the light each mirror or filter lets on, such as [0.9]"}, "room_lux": {"type": "number"}, "round": {"type": "boolean", "description": "only a circle as tall as the frame is used"},
                   "mirror": {"type": "object", "description": "{from_lens_m, size_mm: [along the slope, across], meets_deg?: 45, lens_mm?: 30, off_axle_mm?: glass moved along itself, away from the lens}"},
                   "wants": {"type": "object", "description": "{min_lux?, min_contrast?, min_width_m?, max_pixel_mm?}"}}, ["projector", "distance_m"]), _projected_light),
    ToolSpec("hs_tip_over", "Does a standing thing fall over: the push that tips it at a height, the slope it goes at, whether it slides first, and with a mass that "
             "moves its worst place. Says how much wider or heavier would do.",
             _obj({"masses": {"type": "array", "description": "[{name, kg, at: [x, y, z] mm with z up from the floor, moves_to?: [[x, y, z], ...]}]"},
                   "feet": {"description": "[[x, y], ...] corners of what touches the floor, or {round_mm, at?: [x, y]}"}, "height_mm": {"type": "number"}, "push_at_mm": {"type": "number"},
                   "must_hold_n": {"type": "number"}, "slope_deg": {"type": "number"}, "friction": {"type": "number", "description": "0.3 smooth floor to 0.6 rubber feet"},
                   "use": {"type": "string", "enum": ["walked_past"], "description": "holds it to 10 degrees and a fifth of its weight"}}, ["masses", "feet", "height_mm"]), _tip_over),
    ToolSpec("hs_web_part_check", "A web or phone page that is part of a machine: opened headless at phone size under a small device's own address, with a stand-in for the "
             "machine on its WebSocket. Names requests to the outside, browser features that plain http does not get (microphone, USB, wake lock), page errors, small "
             "buttons, and which of the given steps (tap, hold, type, machine gone) failed or came too late.",
             _obj({"app": {"type": "string", "description": "folder with the page"}, "start": {"type": "string"}, "served_as": {"type": "string", "enum": ["device", "https", "localhost"], "description": "device: plain http from the machine"},
                   "screens": {"type": "array", "description": "[[width, height], ...], a 390 x 844 phone if left out"}, "min_touch_px": {"type": "number"}, "needs_secure": {"type": "array", "description": "features the machine cannot do without, such as 'microphone and camera'"},
                   "partner": {"type": "object", "description": "{path: '/ws', says: [{send, after_ms? | every_ms? | when?: pattern of what the page said; $1 in send}]}"},
                   "steps": {"type": "array", "description": "[{says?, tap?: selector, hold_ms?, type?: [selector, text], wait_ms?, partner?: 'away' | 'back', expect_sent?, not_sent?, expect_text?, within_ms?}]"},
                   "timeout_s": {"type": "number"}}, ["app"]), _web_part),
    ToolSpec("hs_travel_check", "Turn or slide named parts of a STEP or GLB assembly through their travel: what runs into what, from which angle, and how near the rest "
             "comes. Use it on any design with a hinge, a tilting or turning head, a drawer or a lift; hs_step_fit only sees the position as drawn.",
             _obj({"model": {"type": "string", "description": "a .step or .glb with named parts"},
                   "moves": {"type": "array", "description": "[{name, parts: [names, * allowed], axis: [x, y, z], through: [x, y, z] mm with z up, from, to: degrees from the position as drawn (0 between them), "
                             "slides?: true for mm along the axis, on?: the move that carries this one}]"},
                   "steps": {"type": "integer", "description": "positions of each move, 19 if left out"}, "pairs": {"type": "array", "description": "[[move, move]] to run together on a grid"},
                   "leave_out": {"type": "array", "description": "parts to ignore, such as cables"}}, ["model", "moves"]), _travel_check),
    ToolSpec("hs_energy_budget", "Battery energy budget: loads, runtime, surge, DC current and fuse window.",
             _obj({"spec": {"type": "object", "description": ("{session_hours, battery: {chemistry: 'lifepo4' | 'li_ion' | 'lead_acid', nominal_v, capacity_ah, max_continuous_a?, "
                             "usable_fraction?}, loads: [{name, watts, hours, quantity?, surge_watts?, ac? (default true: set false for a DC load)}], "
                             "inverter?: {continuous_w, surge_w, efficiency?, idle_w?, certified?} (needed for AC loads), fuse_a?}")}}, ["spec"]), _energy),
    ToolSpec("hs_price_parts", "Real products with their page and price. JLCPCB/LCSC parts, stock and price breaks (jlcparts), for one query or a whole parts list; "
             "or, with shop, anything sold on Ruten or PChome in Taiwan. A parts list takes its links and prices from these answers.",
             _obj({"query": {"type": "string"}, "shop": {"type": "string", "enum": ["lcsc", "ruten", "pchome"], "description": "where to look for query; lcsc when left out. Chinese words find more on Ruten and PChome."}, "lines": {"type": "array", "description":
                   "[{part: 'part number or words', qty: how many per board} or {lcsc: 'C8690', qty}]"}, "boards": {"type": "integer"},
                   "qty": {"type": "integer"}, "limit": {"type": "integer"}}), _price),
    ToolSpec("hs_worth", "What a thing or a wish is worth, by rule: what one costs with delivery and hours, what a finished one fetches, who wants it, what is left on one and on each of ten, "
             "and a verdict (build it to sell, for yourself, buy it, mend it, sell the parts, do not, not enough known) with the one thing to find out next. HS opens the named pages itself.",
             _obj({"fields": {"type": "object", "description": "the form of worth.json: {for, sells: [{item, source, unit_price_ntd, on, condition, does}], demand, hours, own, fee, way, rough, mend}; hs-job help worth has all of it"},
                   "design_dir": {"type": "string", "description": "a design's folder, for its parts list and steps; left out for a wish"}, "open_pages": {"type": "boolean", "description": "true when left out"}}, ["fields"]), _worth, category="research"),
    ToolSpec("hs_part_signal", "What a part's pins do, with the source: for some 80 boards every pin (volts it needs, gives and stands, what stands beside it, what has to be set, how copies differ), for a sensor or switch what it puts on its signal wire. Ask before choosing or wiring one. "
             "query: a part or a shop's title. Or senses (distance, motion, level, current, temperature, ...) with reads (on_off, analog, pulses): the parts that fit.",
             _obj({"query": {"type": "string"}, "senses": {"type": "string"}, "reads": {"type": "string", "enum": ["on_off", "analog", "pulses"]}}), _part_signal),
    ToolSpec("hs_part_confirm", "Hand in a voltage limit you read in a maker's data sheet, so that HS may judge by it. HS fetches the sheet itself and keeps the figure only if your quoted line stands in it, with the figure. "
             "limit: supply (default), input, motor, supply_a, supply_b, both (plus and minus rail together). pin: for a chip with several supply pins, the one the line is about. also: other numbers of the same part.",
             _obj({"part": {"type": "string"}, "limit": {"type": "string"}, "value": {"type": "number"}, "quote": {"type": "string"}, "sheet": {"type": "string"}, "pin": {"type": "string"},
                   "also": {"type": "array", "items": {"type": "string"}}}, ["part", "value", "quote", "sheet"]), _part_confirm),
    ToolSpec("hs_bom_check", "Total a parts list against a budget and report what was salvaged: every bought line needs a price "
             "and the URL it came from, every salvaged line (origin 'salvaged') the donor it comes out of; a list with no "
             "salvaged part needs salvage_rejected_because.",
             _obj({"lines": {"type": "array"}, "budget_usd": {"type": "number"}, "salvage_rejected_because": {"type": "string"}},
                  ["lines"]), _bom_check,
             check_key=lambda a: "bom_check"),
    ToolSpec("hs_bom_pricing_audit", "Audit an industrial make-it-work job BOM or Design-Loop PCB against distributor "
             "pricing, JLCPCB/LCSC stock, component obsolescence/lifecycle status, and cross-job pricing spreads. ok only when every part was known; the others are named in problems.",
             _obj({"job": {"type": "string"}, "bom": {"type": "array"}, "design_board": {"type": "string"},
                   "design": {"type": "object"}, "boards": {"type": "integer"}, "allow_network": {"type": "boolean"}}),
             _bom_pricing_audit),
    ToolSpec("hs_buildability_gate", "Run HS's deterministic buildability gate on a design directory: routed copper "
             "segments, KiCad 9/10 DRC, RP2040/CM5 pinout & stereo MAX98357A checks, BOM-to-schematic coverage, "
             "STEP assembly 0-overlap/0-loose fit, and SPICE fidelity classification.",
             _obj({"design_dir": {"type": "string"}}, ["design_dir"]), _buildability_gate,
             check_key=lambda a: f"buildability:{a.get('design_dir')}"),
    ToolSpec("hs_clamshell_hinge", "Check clamshell lid swing clearance across opening angles and a flat display "
             "cable's rolling-loop bend radius, slack, and slot travel. A foldable phone's two-axis hinge goes in as "
             "{kind: 'two_axis', axes: {left, right}, rod_d_mm, open_deg, sections: [{name, left, right, link?}]}, outlines drawn open and flat.",
             _obj({"spec": {"type": "object"}}, ["spec"]), _clamshell_hinge,
             check_key=lambda a: "clamshell_hinge"),
    ToolSpec("hs_clamshell_case", "Make a printable clamshell (3DS style, flip or laptop style) round two flat devices such as phones, from "
             "their measurements: base, lid, both decks with screen windows, friction hinge on M3 screws, button, D-pad, stick and shoulder "
             "caps, power-key rods, boards in place, as STEP and STL plus clamshell_assembly.step. Works out the closed size, mass, whether "
             "it tips over open, how tight the hinge must be and the wires' path, and returns `hinge`, the spec hs_clamshell_hinge and "
             "machine.json's hinge.spec take. Nothing is written until every check holds.",
             _obj({"spec": {"type": "object", "description": _CLAMSHELL_SPEC}}, ["spec"]), _clamshell_case,
             check_key=lambda a: "clamshell_case"),
    ToolSpec("hs_form_check", "Is it the size, weight and shape people would put up with? Compares a design with real products of its kind (phones, "
             "consoles, remotes, meters, keyboards, desk and countertop machines, lab, workshop, wall and garden devices) and with published guidance on hands, "
             "lifting, worktops and walls. Each line is in line, an outlier or unknown; beside the one product the design follows it is matched or different. Call it with only "
             "request (and contents) BEFORE drawing: it returns the products, what the good ones share, one to start from and what to write in design/form.md. "
             "With size_mm it judges stated sizes; with design_dir it reads machine.json and the STEP assembly. A request of no known kind gets general guidance "
             "only. It cannot judge beauty.",
             _obj({"request": {"type": "string", "description": "the client's words, to know the kind of product"},
                   "kind": {"type": "string", "enum": ["foldable_phone", "flip_phone", "slab_phone", "clamshell_console", "slab_console", "game_controller", "remote", "handheld_tool", "desk_box", "wearable", "countertop_appliance",
                                                      "lab_bench", "workshop_bench", "wall_unit", "outdoor_unit", "speaker_display", "keyboard"]},
                   "size_mm": {"type": "array", "description": "outside box [w, d, h], folded shut if it folds"}, "mass_g": {"type": "number"},
                   "limit_mm": {"type": "array", "description": "the biggest box the client allows, if they gave one"},
                   "benchmark": {"type": "string", "description": "with size_mm: the product the design follows, as named in the brief"},
                   "contents": {"type": "array", "description": "what goes inside: [{name, size_mm: [w, d, h], mass_g?, qty?, display?: true for a screen, bendable?}]"},
                   "controls": {"type": "array", "description": "[{name, x, y, size, use?: main or occasional}], mm along the long side and across from one corner"},
                   "design_dir": {"type": "string"}}), _form_check,
             check_key=lambda a: "form_check"),
    ToolSpec("hs_fold_case", "Make a foldable phone out of two whole phones, from their measurements: a slim printed frame and snap-in back round each, "
             "joined along the long edge by a two-axis hinge on M2 screws (short flush links near the ends as on the Surface Duo, or one bar as a visible spine) that turns from shut to flat. Sized by the phones, "
             "with no controls: for buttons or sticks use hs_clamshell_case. Writes STEP and STL plus fold_assembly.step, and the same open, standing "
             "like a book and flat. Works out the closed size, mass, the gap between the screens and the hinge's strength, sweeps the hinge, and "
             "returns `hinge`, which hs_clamshell_hinge and machine.json's hinge.spec take. Nothing is written until every check holds.",
             _obj({"spec": {"type": "object", "description": _FOLD_SPEC}}, ["spec"]), _fold_case,
             check_key=lambda a: "fold_case"),
    ToolSpec("hs_fold_deck", "Join two phones into one folding machine, Nintendo DS style, with nothing printed: four small bent steel brackets on an M3 rod make a friction "
             "hinge beside the fold. With opened: false the phones stay shut and working, each in a bought hard case that carries the hinge: the simpler, reversible first build. "
             "By default they are opened: the back covers come off and flat FR4 sheets go on with room for the batteries to swell, which is thinner. For a repair bench without a printer. Writes the assembly in STEP shut and open, 1:1 cutting and bending templates (PDF and SVG), the parts list and the assembly steps with "
             "their safety. Works out thickness, whether the brackets hit the camera or port, how tight the hinge must be, when it tips over, the glue and the battery's room, and returns `hinge` "
             "for hs_clamshell_hinge. Nothing is written until every check holds.",
             _obj({"spec": {"type": "object", "description": _DECK_SPEC}}, ["spec"]), _fold_deck,
             check_key=lambda a: "fold_deck"),
    ToolSpec("hs_salvage_spec_check", "Check salvaged BOM lines (origin: salvaged, donor, provides, requires) against "
             "the donor catalogue's worst-case ranges; returns worst-case parameters to design and simulate with and "
             "the donors' first tests (FT-... ids) the test procedure must include. A line may narrow a donor range "
             "with select: {param: [lo, hi]} (chosen at pickup); that adds a PICKUP-<part>-<param> check.",
             _obj({"bom": {"type": "array"}, "test_procedure": {"type": "string"}}, ["bom"]), _salvage_spec_check,
             check_key=lambda a: "salvage_spec"),
    ToolSpec("hs_salvage_fit", "Check that a salvaged donor part's hole, shaft, pin or slot accepts its mating part: "
             "seated clearance and a straight insertion sweep from outside the part, in both CAD and mesh kernels "
             "(disagreement or missing evidence = HOLD). Give geometry_path (STEP/STL) or a donor id whose "
             "interface.part_key is registered in donor_geometry.json; interface coordinates are in the donor's "
             "native mm frame, or name a catalogue standard interface and provide mate dimensions.",
             _obj({"interface": {"type": "object", "description": ("with donor: {part_key: 'stepper_linear', interface: 'nema17.shaft_5mm', mate: {diameter_mm, length_mm?, "
                                  "required_clearance_mm?, insertion_travel_mm?}}; with geometry_path: {kind: 'hole', origin_mm: [x, y, z], axis: [x, y, z], "
                                  "diameter_mm, length_mm, required_clearance_mm, insertion_direction: [x, y, z], insertion_travel_mm} in the file's own frame")}, "geometry_path": {"type": "string"}, "donor": {"type": "string"}},
                  ["interface"]), _salvage_fit,
             check_key=lambda a: f"salvage_fit:{a.get('donor') or a.get('geometry_path')}"),
    ToolSpec("hs_prompt_to_job", "Turn a plain-English hardware prompt into a scoped HS job folder (brief.md, "
             "job_spec.json, executable acceptance.py) with salvage donor suggestions and a planted-fault mutation "
             "self-check proving acceptance.py catches broken designs before any builder runs.",
             _obj({"prompt": {"type": "string"}, "name": {"type": "string"}, "out_dir": {"type": "string"},
                   "budget_ntd": {"type": "number"}, "budget_usd": {"type": "number"},
                   "verify_mutants": {"type": "boolean"},
                   "second_reader": {"type": "boolean", "description": "also read the request with a model and put "
                                     "its quote-checked facts and its disagreements with the patterns in the brief"},
                   "reader_model": {"type": "string", "description": "Gemini web model (default neon)"},
                   "reader_account": {"type": "string"}}, ["prompt"]), _prompt_to_job),
    ToolSpec("hs_review_kicad_schematic", "Review any KiCad schematic from KiCad's own netlist (UART crossings, power pins on the "
             "wrong rail, I2C pull-ups and SDA/SCL names, MOSFET and BJT orientation, diodes across rails, USB-C CC, datasheet "
             "pull-ups, pinouts against KiCad's library). circuit_check in the result is the short list to read first: what HS "
             "confirms in the netlist, with the names of every checker that saw it (KiCad ERC, kicad-happy, akcli, pcbkit). also: [\"kicad_erc\", \"kicad_happy\"] adds their findings beside HS's "
             "(the default); adding \"model_read\" has a language model read the whole netlist for defects no rule lists (wrong pinouts, swapped signals, reversed parts: ask once the circuit is whole) "
             "and reports only findings whose cited connections HS found in the netlist: a fresh Claude on the owner's plan where the owner allows it, merged into circuit_check; otherwise "
             "another model, which also checks each against the .kicad_pcb beside the schematic. \"settle\" adds, for every upheld or disputed finding, datasheet and project sources that "
             "HS fetches and checks itself, and a verdict per finding, sorted by margin rather than strict compliance: a defect "
             "(an absolute limit or a requirement missed), 'reduced margin' (only a recommendation missed, which HS must "
             "prove), or 'decide on the bench', each open finding with a proposed bench check. Every settled finding stays "
             "open on the project unless the board files or proof clear it (an agent's 'harmless' or 'not a defect' without "
             "proof becomes 'probably fine, unproven'); unsettled, upheld findings "
             "the evidence cannot clear stay open on the project until a later run no longer raises them.",
             _obj({"schematic": {"type": "string"}, "mates": {"type": "object"},
                   "also": {"type": "array", "items": {"type": "string",
                                                         "enum": ["kicad_erc", "kicad_happy", "model_read", "settle"]}}},
                  ["schematic"]),
             _review_schematic),
    ToolSpec("hs_circuit_explain", "Say what every component of a circuit is there for, where each pin goes, what each wire carries and how the power "
             "runs from the socket on: for a KiCad schematic or board (file), or for something wired by hand (parts and connections). Worked out from the "
             "connections alone, no model asked; a part whose purpose they do not settle is listed as not told. Read it to understand a board you did not "
             "draw, and to check your own: a component that is told otherwise than you meant it is wired otherwise. read_first in the result is the short form.",
             _obj({"file": {"type": "string"}, "parts": {"type": "array"}, "connections": {"type": "array"}}),
             _circuit_explain),
    ToolSpec("hs_lint_board_design", "Check a component-level JSON design before hs_component_board: every wrong symbol, "
             "footprint or pin comes back with the nearest real names or the symbol's actual pins, symbol pins with no pad "
             "in the footprint, then pin coverage, read-back parity, ERC and how much of the board the parts cover.",
             _obj({"design": {"type": "object", "description": BOARD_DESIGN_FORM}}, ["design"]), _lint_board_design,
             check_key=lambda a: f"board_lint:{(a.get('design') or {}).get('name')}"),
    ToolSpec("hs_read_request", "Read a client's plain-language request twice: HS's patterns, and a model whose facts "
             "(limits, setpoints, schedule, fault behaviours, devices the client owns) HS keeps only if their words and "
             "figures are in the request. Fields both readers agree on are settled; the rest stay open with both values.",
             _obj({"request": {"type": "string"}, "model": {"type": "string", "description": "Gemini web model (default neon)"},
                   "account": {"type": "string"}}, ["request"]), _read_request),
    ToolSpec("hs_check_design_brief", "Check a component-level JSON design against the brief it was made from: every stated "
             "requirement, in the brief's own words, judged met, not met or not tellable from the design, with the parts cited. "
             "HS drops requirements whose words are not in the brief and parts that are not in the design.",
             _obj({"brief": {"type": "string"}, "design": {"type": "object", "description": BOARD_DESIGN_FORM},
                   "notes": {"type": "string", "description": "the designer's own account (chosen current, ratings)"}},
                  ["brief", "design"]), _check_design_brief,
             check_key=lambda a: f"brief:{(a.get('design') or {}).get('name')}"),
    ToolSpec("hs_component_board", "Build a board from a component-level JSON design: schematic from the KiCad libraries with "
             "read-back parity and ERC; optionally the PCB (parts without pcb_xy are placed by HS by connectivity, steered by "
             "board.placement_hints; FreeRouted, re-routed until DRC and schematic parity pass, up to 6 tries), and fab files.",
             _obj({"design": {"type": "object", "description": BOARD_DESIGN_FORM}, "stages": {"type": "array", "items": {"type": "string", "enum": ["schematic", "pcb", "fab"]}},
                   "review": {"type": "array", "items": {"type": "string",
                                                          "enum": ["kicad_erc", "kicad_happy", "model_read", "settle"]},
                              "description": "review the drawn schematic as hs_review_kicad_schematic does; 'settle' "
                                             "checks each model finding against the PCB and verified datasheet quotes, and "
                                             "a confirmed defect keeps the board open"}},
                  ["project_id", "design"]), _component_board, check_key=lambda a: f"board:{(a.get('design') or {}).get('name')}"),
    ToolSpec("hs_plan_circuit", "Bounded circuit topology from structured intent (supply rails, loads, signals, allowed "
             "catalogue modules) with one of HS's deterministic planners: battery_power, power_rail, level_shift, "
             "analog_conditioning, sensor_interface, relay_switch. Missing ratings stay blockers. Not for motors: for those "
             "simulate the driver with hs_circuit_acceptance.",
             _obj({"intent": {"type": "object", "description": "{goal, supply_rails, load_requirements, signal_requirements, "
                              "allowed_modules, required_evidence}"},
                   "planner": {"type": "string", "description": "battery_power, power_rail, level_shift, "
                               "analog_conditioning, sensor_interface or relay_switch", "enum": list(CIRCUIT_KINDS)},
                   "rationale": {"type": "string"}}, ["intent", "planner"]), _plan_circuit,
             check_key=lambda a: f"circuit:{a.get('planner')}"),
    ToolSpec("hs_fem_screen", "Linear-elastic FEM screening of a STEP or STL part (from hs_rover_chassis or any CAD) for one "
             "load case: fixed face, loaded face, force, material; optional mesh study (3-4 decreasing sizes) for convergence. "
             "Returns peak stress, displacement and yield safety factor; the full field is saved on the project.",
             _obj({"cad_file": {"type": "string"}, "fixed_plane": {"type": "string", "enum": ["x_min", "x_max", "y_min", "y_max", "z_min", "z_max"]},
                   "loaded_plane": {"type": "string", "enum": ["x_min", "x_max", "y_min", "y_max", "z_min", "z_max"]},
                   "force_n": {"type": "array", "items": {"type": "number"}, "description": "[Fx, Fy, Fz] N on the loaded face"},
                   "youngs_pa": {"type": "number"}, "poisson": {"type": "number"}, "yield_pa": {"type": "number"},
                   "mesh_size_mm": {"type": "number"}, "mesh_study_mm": {"type": "array", "items": {"type": "number"}},
                   "min_safety_factor": {"type": "number", "description": "default 2"}},
                  ["cad_file", "fixed_plane", "loaded_plane", "force_n", "youngs_pa", "poisson"]), _fem_screen,
             check_key=lambda a: f"fem:{a.get('cad_file')}"),
    ToolSpec("hs_fem_link_check", "Linear-static stall-load proof check of a printed STEP part via FieldCraft CLI "
             "(quadratic tetrahedra), run over a mesh study (2.5, 1.8, 1.4 mm by default) and judged converged when the peak "
             "moves under 10% between the two finest meshes. Load: a stall torque about the joint axis spread over the load "
             "faces, or a total force on them (a gripper jaw: stall torque over the lever). Clamp: whole faces, or with "
             "clamp_radius_mm only the clamp-face nodes within that radius of the axis (where a servo horn grips). Faces by "
             "number or by points on them (clamp_at, load_at). Flags a factor of safety below min_safety_factor (default 2), "
             "an unconverged peak and an unbalanced reaction. Defaults to printed PLA, including the tension across its layers "
             "against the data sheet's interlayer adhesion for each build direction.",
             _obj({"step": {"type": "string"},
                   "axis_mm": {"type": "array", "items": {"type": "number"}, "description": "[x, y, z] mm: a point on the joint axis"},
                   "clamp_faces": {"type": "array", "items": {"type": "integer"}},
                   "clamp_at": {"type": "array", "items": {"type": "array", "items": {"type": "number"}},
                                "description": "[[x, y, z], ...] mm: a point on each clamp face, instead of clamp_faces"},
                   "load_faces": {"type": "array", "items": {"type": "integer"}},
                   "load_at": {"type": "array", "items": {"type": "array", "items": {"type": "number"}},
                               "description": "[[x, y, z], ...] mm: a point on each load face, instead of load_faces"},
                   "effort_nm": {"type": "number", "description": "stall torque about the axis, N.m"},
                   "force_n": {"type": "array", "items": {"type": "number"}, "description": "[Fx, Fy, Fz] N on the load faces, instead of effort_nm"},
                   "moment_axis": {"type": "array", "items": {"type": "number"}, "description": "joint axis direction, default [0, 1, 0]"},
                   "clamp_radius_mm": {"type": "number", "description": "hold only clamp-face nodes this close to the axis line"},
                   "clamp_centre_mm": {"type": "array", "items": {"type": "number"}, "description": "a point on the clamp axis, default axis_mm"},
                   "mesh_study_mm": {"type": "array", "items": {"type": "number"}, "description": "mesh sizes, default [2.5, 1.8, 1.4]"},
                   "mesh_size_mm": {"type": "number", "description": "one mesh only: reported as not converged"},
                   "clamp_edge_band_mm": {"type": "number", "description": "with clamp_radius_mm: leave nodes this close to "
                                          "the held disc's rim out of the judged peak (default: the coarsest mesh size)"},
                   "clamp_axis": {"type": "array", "items": {"type": "number"},
                                  "description": "direction of the clamp disc's axis (the driving horn's), default moment_axis"},
                   "load_scale": {"type": "number", "description": "share of the stall load, e.g. 0.5 for a torque-limited servo"},
                   "as_printed": {"type": "object", "description": "judge the part as sliced: {up: '+z', fill_density: '15%', "
                                  "overrides: {perimeters: 4, fill_pattern: 'gyroid'}, stl?} (skin solid, core by Gibson-Ashby)"},
                   "print_up": {"type": "string", "enum": ["x", "y", "z"],
                                "description": "build direction; without it the result gives each direction and flags a part "
                                               "that does not hold every way up"},
                   "min_safety_factor": {"type": "number", "description": "default 2"},
                   "pick_tolerance_mm": {"type": "number", "description": "how far a point may be from its face, default 0.5"},
                   "material": {"type": "object", "description": "{young, poisson, density, yield_mpa, layer_mpa?, source?}"}},
                  ["step", "axis_mm"]), _fem_link_check,
             check_key=lambda a: f"fem_link:{a.get('step')}"),
    ToolSpec("hs_fem_build_cases", "Run the stall checks a build wrote for its printed parts (fea/load_cases.json: each part "
             "held where its driving horn grips, loaded by the next servo's stall torque, faces given as points), one after "
             "another with hs_fem_link_check's mesh study and flags. Returns one row per case, weakest first in the summary.",
             _obj({"cases": {"type": "string", "description": "path to a build's fea/load_cases.json"},
                   "parts": {"type": "array", "items": {"type": "string"}, "description": "only these parts (default all)"},
                   "mesh_study_mm": {"type": "array", "items": {"type": "number"}, "description": "override every case's study"},
                   "print_up": {"type": "string", "enum": ["x", "y", "z"], "description": "one build direction for every part"},
                   "min_safety_factor": {"type": "number", "description": "default 2"},
                   "material": {"type": "object", "description": "{young, poisson, density, yield_mpa, layer_mpa?, source?}"},
                   "load_scale": {"type": "number", "description": "share of each case's stall load, e.g. 0.5 for a servo "
                                  "torque-limited to half (default 1)"},
                   "as_printed": {"type": "object", "description": "judge each part as sliced: {plan: print_plan.json, revision, "
                                  "fill_density: '15%', overrides: {perimeters: 4, ...}} or {up: '+z', ...}"}},
                  ["cases"]), _fem_build_cases,
             check_key=lambda a: f"fem_cases:{a.get('cases')}"),
    ToolSpec("hs_print_check", "Slice printed parts with PrusaSlicer (Prusa MK4S profiles) standing each of six ways "
             "and measure support filament, time, mass and first-layer bed contact; with a stall record "
             "(build_stall_cases.json or hs_fem_build_cases output) pick, per part, the direction that holds at the "
             "minimum factor of safety with least support.",
             _obj({"stl": {"type": "string", "description": "an STL, or a folder of them (a build's print/)"},
                   "parts": {"type": "array", "items": {"type": "string"}, "description": "only these STL names"},
                   "strength": {"type": "string", "description": "stall record with by_print_up per part"},
                   "revision": {"type": "string", "description": "which revision in a multi-revision record"},
                   "min_safety_factor": {"type": "number", "description": "default 2"},
                   "fill_density": {"type": "string", "description": "default 100% (what the strength data assumes)"},
                   "directions": {"type": "array", "items": {"type": "string", "enum": ["+x", "-x", "+y", "-y", "+z", "-z"]}}},
                  ["stl"]), _print_check,
             check_key=lambda a: f"print_check:{a.get('stl')}"),
    ToolSpec("hs_printed_part_check", "Will this printed part hold? Give a STEP part, where it is held and what loads it "
             "(points on faces, as hs_fem_link_check). HS checks it solid for each build direction, slices it six ways and "
             "picks the direction that holds with least support, then checks that direction as printed (solid shell from the "
             "G-code, sparse core by Gibson-Ashby) under each print profile, and recommends the lightest that holds.",
             _obj({"step": {"type": "string"}, "stl": {"type": "string", "description": "same frame as the STEP (default: tessellated from it)"},
                   "axis_mm": {"type": "array", "items": {"type": "number"}},
                   "clamp_at": {"type": "array", "items": {"type": "array", "items": {"type": "number"}}},
                   "load_at": {"type": "array", "items": {"type": "array", "items": {"type": "number"}}},
                   "effort_nm": {"type": "number"}, "force_n": {"type": "array", "items": {"type": "number"}},
                   "moment_axis": {"type": "array", "items": {"type": "number"}},
                   "clamp_radius_mm": {"type": "number"}, "clamp_axis": {"type": "array", "items": {"type": "number"}},
                   "clamp_centre_mm": {"type": "array", "items": {"type": "number"}},
                   "load_scale": {"type": "number", "description": "share of the load, e.g. 0.5 for a servo torque-limited to half"},
                   "profiles": {"type": "array", "items": {"type": "string", "enum": list(PRINT_PROFILES)},
                                "description": "print profiles to try, lightest first (default all)"},
                   "mesh_study_mm": {"type": "array", "items": {"type": "number"}},
                   "up": {"type": "string", "enum": ["+x", "-x", "+y", "-y", "+z", "-z"],
                          "description": "print this way up instead of the one HS picks (e.g. a published part's own)"},
                   "prepare": {"type": "boolean", "description": "heal the STEP first (an outside part whose faces the mesher refuses)"},
                   "fill_holes_below_mm": {"type": "number", "description": "also fill holes of this radius or less, too small "
                                           "to mesh (drops their local stress raisers; the result says how many)"},
                   "min_safety_factor": {"type": "number", "description": "default 2"}},
                  ["step", "axis_mm"]), _printed_part_check,
             check_key=lambda a: f"printed_part:{a.get('step')}"),
    ToolSpec("hs_mesh_to_cad", "Convert an STL mesh to a B-rep STEP solid via mesh2cad (retrying once without --cadquery "
             "if script generation is refused), and optionally score against a reference STEP using point-sampled IoU.",
             _obj({"stl": {"type": "string"}, "out_step": {"type": "string"},
                   "cadquery_script": {"type": "string"}, "reference_step": {"type": "string"}},
                  ["stl", "out_step"]), _mesh_to_cad,
             check_key=lambda a: f"mesh2cad:{a.get('stl')}", category="artifact"),
    ToolSpec("hs_repair_scenario", "Generate checked board-repair exercises from a KiCad .kicad_pcb via DEADBOARD "
             "(adding a bench supply and voltage objectives when needed).",
             _obj({"pcb": {"type": "string"}, "supply_net": {"type": "string"},
                   "supply_volts": {"type": "number"},
                   "objectives": {"type": "array", "items": {"type": "object"},
                                  "description": "[{type: 'voltage', a: '<ref>', min, max}]"},
                   "problems": {"type": "integer"}, "faults": {"type": "integer"},
                   "seed": {"type": "integer"}, "out_dir": {"type": "string"}},
                  ["pcb", "objectives", "out_dir"]), _repair_scenario,
             check_key=lambda a: f"repair_scenario:{a.get('pcb')}", category="artifact"),
    ToolSpec("hs_kicad_live_edit", "Edit a copy of a KiCad board in a running KiCad (headless, sandboxed, via kicad-mcp-pro) and recheck "
             "it: kicad-cli DRC before and after, HS's structural diff, and the item kinds the diff does not read. The original "
             "board is not touched; nothing is approved.",
             _obj({"pcb": {"type": "string", "description": ".kicad_pcb to copy and edit"},
                   "calls": {"type": "array", "items": {"type": "object"},
                             "description": "[{tool: 'pcb_move_footprint', args: {reference: 'D4', x_mm: 148, y_mm: 148}}, ...]; "
                                            "pcb_save is added at the end"},
                   "out_dir": {"type": "string", "description": "work folder, inside the project, the repository or HS's output root: the edited project copy and the DRC reports land here"},
                   "profile": {"type": "string", "description": "kicad-mcp-pro profile (default full)"}},
                  ["pcb", "calls", "out_dir"]), _kicad_live_edit,
             check_key=lambda a: f"kicad_live_edit:{a.get('pcb')}", category="artifact"),
    ToolSpec("hs_firmware_c3_check", "Run a hardware-free MicroPython module (the logic that decides) on an emulated ESP32-C3 "
             "(Espressif QEMU, MicroPython 1.29) and on the host Python, and line up the two outputs: identical, float digits or "
             "key order only, or different. No Wi-Fi, PWM or ADC is emulated.",
             _obj({"modules": {"type": "array", "items": {"type": "string"}, "description": "the .py files to put on the board"},
                   "script": {"type": "string", "description": "test script: prints '@@HS|<result>' lines and a final '@@HS|END'"}},
                  ["modules", "script"]), _firmware_c3_check,
             check_key=lambda a: f"firmware_c3:{a.get('script')}"),
    ToolSpec("hs_arm_kinematics", "Check a typed robot-arm proposal (joints with axis, link length, limits, actuator): reach and "
             "payload torque against requirements, a URDF saved on the project, and PyBullet forward/inverse kinematics, "
             "workspace and self-collision. Feed the URDF to hs_motion_sweep.",
             _obj({"proposal": {"type": "object", "description": "{joints: [{joint_id, axis, link_length_mm, lower_limit_deg, "
                                "upper_limit_deg, actuator_part_id}], end_effector}"},
                   "requirements": {"type": "object", "description": "{required_reach_mm, payload_mass_kg, "
                                    "minimum_static_torque_safety_factor, max_joint_count}"},
                   "supply_v": {"type": "number", "description": "with max_stall_share: joints may name the cited servos "
                                "hs_size_arm_actuators picks (actuator_part_id)"},
                   "max_stall_share": {"type": "number"},
                   "name": {"type": "string"}}, ["project_id", "proposal"]), _arm_kinematics,
             check_key=lambda a: f"arm:{a.get('name') or 'hs_arm'}"),
    ToolSpec("hs_motion_sweep", "Sweep every joint of a URDF through its range and report collisions between links.",
             _obj({"urdf": {"type": "string"}, "steps": {"type": "integer"}}, ["urdf"]), _motion),
    ToolSpec("hs_rover_chassis", "Parametric printable rover chassis around cited gearmotor and camera dimensions, with tip-over, "
             "ground-clearance and print-bed checks.", _obj({"params": {"type": "object"}}, ["project_id"]), _rover_chassis,
             check_key=lambda a: "rover_chassis"),
    ToolSpec("hs_adapter_bracket", "Printable adapter between parts described by their measured mounting holes: a flat plate "
             "carrying two to six hole patterns, an L bracket (side_a on the base leg, side_b on the upright leg), or a "
             "spacer two parts share one pattern through. A side may have a round opening (a fan's air path) and, on a "
             "plate, a round collar for a duct or hose. Holes are drawn 0.2 mm over the ISO clearance because printed "
             "holes come out small. Falling short of a rule of thumb (edge distance, web, rim, screw-head clearance) is "
             "reported as unknown with the plastic left, not refused; only geometry that cannot be made, a screw head "
             "inside a part's declared body, or a too-thin part stops the solid. Also writes a 1:1 paper template "
             "(template.svg) to lay on the parts before printing. Checks bed fit and, when a load and an allowable "
             "stress are given, root bending. Writes STEP and STL to the project unless a check fails. ok is "
             "true only when the verdict is pass: a bracket that was built but still has an unknown check or an assumed "
             "input comes back with ok false, result.built true and the open points under problems, and stays open on "
             "the project.",
             _obj({"spec": {"type": "object", "description":
                   "{form: 'plate' | 'angle' | 'spacer', side_a: {...}, side_b: {...} (or, on a plate, sides: [2..6 sides, "
                   "each with name? and at_mm: [x, y] placing its centroid; the first may omit at_mm]), offset_mm?, "
                   "outline_mm?: [width, height] to fix a plate's or spacer's outline, thickness_mm? (a spacer's height), "
                   "printed_hole_allowance_mm? (default 0.2), material?, bed_mm?, load_n?, lever_mm?, allowable_mpa?}. A "
                   "spacer takes side_a only. A side may add collar: {outer_mm, length_mm, wall_mm?, taper_mm?} around "
                   "its aperture, and a side with a collar may have holes: [] (a duct end). A side is {holes: [[x, y], ...] in mm in the part's own frame "
                   "(any origin: only the pattern's shape is used, placed by its centroid), screw: 'M2' | 'M2.5' | 'M3' | "
                   "'M4' | 'M5', keepout?: [width, height] of the part's body around the pattern centroid, aperture_mm?: "
                   "diameter of a round opening centred on the pattern centroid}. Instead of holes a side may give "
                   "from_part: a part_id whose hole pattern was recorded with hs_record_readings (mount_holes_mm, or a "
                   "fan's fan_mount_hole_pitch_mm); its basis comes with it. plate: offset_mm [dx, dy] places side_b's "
                   "centroid from side_a's (a default keeps the patterns apart). angle: x runs along the bend line, y "
                   "away from it; both patterns are centred on the width; offset_mm is not used. bed_mm is the printer bed "
                   "[x, y]; left out, 220 x 220 is assumed and the verdict cannot be pass. To "
                   "state a basis write a number as {value, basis}, or a whole pattern as {value: [[x, y], ...], basis}, "
                   "with basis measured | datasheet | given | assumed."}}, ["project_id", "spec"]),
             _adapter_bracket, check_key=lambda a: "adapter_bracket"),
    ToolSpec("hs_harness_check", "Check a declared point-to-point harness (endpoints with pin contracts, wires between pins) "
             "for shorted supplies, missing references, voltage and current limits on whole nets and single-driver signals, "
             "without a KiCad board; writes a cut list and a WireViz document. A standalone check never passes because "
             "materials and contract sources are not assessed. Short form: parts (a parts list) with connections "
             "([{from: 'ESP32-S3 GPIO9', to: 'MAX3232 RX', through?: '1 k'}]); HS knows the levels of some 80 common boards, "
             "so no pin voltage has to be typed.",
             _obj({"parts": {"type": "array", "description": "parts list for the short form: [{part_number, item, qty?, pins?}]"},
                   "connections": {"type": "array", "description": "the wires for the short form"},
                   "words": {"type": "string", "description": "the text of the guide, where settings such as VREF are named"},
                   "specification": {"type": "object", "description":
                                     "{description?, endpoints: [2..50], wires: [1..200]}; give this or specification_file, "
                                     "not both. An endpoint is {endpoint_id, material_id, contract: {manufacturer?, mpn?, "
                                     "specification?, pin_view?, pins: [...]}}. A pin is {pin_id, role: power_out | power_in | "
                                     "ground | signal_out | signal_in | unknown, label?, voltage?: {minimum, maximum} (the "
                                     "supply range of a power pin, in volts), current_a? (what an output can supply, or an "
                                     "input's worst-case demand), reference_pin? (a ground pin of the same endpoint), "
                                     "required?: 'yes' | 'no', signal?, high?/low?: {minimum, maximum} (logic levels)}. A "
                                     "wire is {wire_id, material_id, start: {endpoint_id, pin_id}, end: {endpoint_id, "
                                     "pin_id}, length_m, color?, contract: {manufacturer?, mpn?, specification?, gauge_awg?, "
                                     "ampacity_a?, insulation_voltage_v?}}. Ids are letters, digits, '_', '.', '-' and start "
                                     "with a letter or digit (write VPLUS, not V+). Numbers may be given as strings. "
                                     "Endpoints and wires that are the same part share a material_id. A worked example is "
                                     "examples/wiring/hs3g_b_receiver.json."},
                   "specification_file": {"type": "string", "description": "Path to a harness JSON file inside the project or "
                                          "repository; give this or specification, not both"},
                   "name": {"type": "string", "description": "Folder name under artifacts/wiring/ when project_id is given "
                            "(default 'harness'; [A-Za-z0-9_-]{1,64})"}}),
             _harness_check, check_key=lambda a: f"harness:{a.get('name') or 'harness'}"),
]}


# HS's original engine tools (sdk_tools: modules, bench gates, fab inspection) join the same
# registry, so the workbench and REST reach them as MCP always has. Three stay on MCP only, for a local trusted agent:
# they call vision or text model APIs when a key is configured, or read photos from arbitrary paths.
ENGINE_MCP_ONLY = frozenset({"hs_donor_board_vision", "hs_vision_enrich_intake",
                             "hs_bench_capture_vision_assist"})
ENGINE_BOUNDARY = ("Compiled and checked in software only: a clean DRC, a package or a gate closed with simulated readings "
                   "is not a built, measured or powered board.")


def _engine_dir(path: str, project: ObjectiveProject | None) -> str:
    """A build folder the engine wrote: in the repository, the project, or HS's output root, nowhere else."""
    from .state_paths import output_root
    p = Path(path)
    if not p.is_absolute():
        p = (project.root / p) if project else (REPO / p)
    p = p.resolve()
    allowed = [REPO.resolve(), output_root().resolve()] + ([project.root.resolve()] if project else [])
    if not any(p == a or a in p.parents for a in allowed):
        raise ValueError(f"path outside the project, the repository and HS's output root: {path}")
    return str(p)


def _confined(path: str, project: ObjectiveProject | None) -> Path:
    """A file or folder a tool may read or write: in the project, the repository or HS's output root, nowhere else."""
    return Path(_engine_dir(str(Path(path).expanduser()), project))


def _engine_handler(name: str):
    def run(args, project):
        from . import sdk_tools
        a = {k: v for k, v in args.items() if k != "project_id"}
        if "out_dir" in a or project is not None:
            # outputs go into the project when there is one, else to the engine's own output root
            a.pop("out_dir", None)
            if project is not None:
                a["out_dir"] = str(_project_path(project, f"engine/{name}"))
        if a.get("build_dir"):
            a["build_dir"] = _engine_dir(str(a["build_dir"]), project)
        payload = sdk_tools.call(name, a)
        ok = bool(payload.get("ok", True)) if isinstance(payload, dict) else True
        from .engine_summaries import summarize
        summary = summarize(name, payload) or ""
        if not summary and isinstance(payload, dict):
            for key in ("summary", "message", "status", "verdict", "error"):
                if isinstance(payload.get(key), str) and payload[key].strip():
                    summary = payload[key].strip()[:300]
                    break
        if not summary and isinstance(payload, dict):
            if isinstance(payload.get("count"), int):
                summary = f"{payload['count']} found"
            else:
                lists = [(k, v) for k, v in payload.items() if isinstance(v, list)]
                if lists:
                    summary = ", ".join(f"{len(v)} {k.replace('_', ' ')}" for k, v in lists[:3])
        summary = summary or f"{name.removeprefix('hs_').replace('_', ' ')}: {'done' if ok else 'not ok'}"
        return _envelope(ok, summary, payload, problems=[] if ok else [summary], boundary=ENGINE_BOUNDARY)
    return run


def _engine_specs() -> list[ToolSpec]:
    from . import sdk_tools
    out = []
    for spec in sdk_tools.specs():
        if spec["name"] in ENGINE_MCP_ONLY or spec["name"] in TOOLS:
            continue
        schema = dict(spec["inputSchema"])
        schema["properties"] = {"project_id": {"type": "string", "description": "Objective project to record this step on "
                                               "and write into (optional)."}, **schema.get("properties", {})}
        out.append(ToolSpec(spec["name"], spec["description"], schema, _engine_handler(spec["name"]),
                            category="artifact" if "out_dir" in schema["properties"] else "check"))
    return out


TOOLS.update({t.name: t for t in _engine_specs()})


def tool_specs() -> list[ToolSpec]:
    return list(TOOLS.values())


def call(name: str, args: dict[str, Any] | None, *, progress: Callable[[dict[str, Any]], None] | None = None,
         folder: Path | None = None) -> dict[str, Any]:
    """Run one tool; errors and refusals come back in the envelope, never as a bare exception.

    ``progress``, if given, receives the tool's progress events (only long tools send any). ``folder``, if given, is the
    design the tool runs on: relative paths start there, and what the tool writes goes to its ``edits/tools``."""
    token = _PROGRESS.set(progress)
    inside = _FOLDER.set(folder.resolve() if folder else None)
    try:
        return _call(name, args)
    finally:
        _FOLDER.reset(inside)
        _PROGRESS.reset(token)


def _call(name: str, args: dict[str, Any] | None) -> dict[str, Any]:
    args = dict(args or {})
    spec = TOOLS.get(name)
    if spec is None:
        from . import sdk_tools
        if name in sdk_tools.WITHDRAWN:
            gone = sdk_tools.sent_on(name)
            return {"tool": name, **_envelope(False, gone["error"], gone, problems=[gone["error"]])}
        raise KeyError(f"unknown tool {name}")
    project = ObjectiveProject.load(args["project_id"]) if args.get("project_id") else None
    missing = [k for k in spec.schema.get("required", []) if k != "project_id" and args.get(k) in (None, "", [])]
    try:
        if missing:
            # say which inputs are missing and what they are, instead of a bare KeyError from inside the tool
            props = spec.schema.get("properties", {})
            raise ValueError("missing required input " + ", ".join(
                f"{k}" + (f" ({props[k].get('description')})" if props.get(k, {}).get("description") else "") for k in missing))
        env = spec.handler(args, project)
    except Exception as exc:  # noqa: BLE001 - reported to the agent, and recorded as an open problem
        env = _envelope(False, f"{type(exc).__name__}: {exc}", None, problems=[f"{type(exc).__name__}: {exc}"])
    env = {"tool": name, **env}
    if project and name not in ("hs_project_open", "hs_project_record", "hs_project_status", "hs_project_link_design"):
        inputs = {k: v for k, v in args.items() if k != "project_id"}
        step = project.record("tool", name, {"check_key": spec.check_key(args) if spec.check_key else name, "category": spec.category,
                                             "ok": env["ok"],
                                             "summary": env["summary"], "problems": env["problems"], "sources": env["sources"],
                                             "claim_boundary": env["claim_boundary"],
                                             "inputs": json.loads(json.dumps(inputs, default=str))})
        env["project_step"] = step["seq"]
    return env


if __name__ == "__main__":  # quick CLI: python -m hardware_splicer.engineering_toolbelt TOOL '{"json": "args"}'
    print(json.dumps(call(sys.argv[1], json.loads(sys.argv[2] if len(sys.argv) > 2 else "{}")), indent=1, default=str))
