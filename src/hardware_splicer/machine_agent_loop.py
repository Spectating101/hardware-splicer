"""Drive a design to working with a designer that explores: it calls tools between turns, HS alone judges the result.

``machine_loop`` is a fixed cycle: the designer writes, HS runs the whole acceptance suite, the failures go back.
The designer there cannot try anything itself. Here it can: between turns it writes a request file, HS runs the tools
named in it and writes the answers back, and the designer takes another turn with them. It can run a few scenarios
of the suite, simulate scenarios of its own (sweeps, faults at awkward moments), save and restore variants of the
design, and ask a different model for a blind opinion. It decides what to try and in which order.

What decides is unchanged. A turn that asks for nothing is a submission: HS copies the design out, runs the full
acceptance suite in its own environment, and only a full pass ends the run. A partial run of the suite, a simulation
or a judge's opinion is information for the designer and never a pass (the designer saying "done" is not either).

The designer has file tools only (no shell, web or MCP: agy's runner denies them), so tools go through files:

    requests/NNN.json   {"calls": [{"tool": "...", ...}, ...]}   written by the designer, then it stops
    results/NNN.json    [{"tool": "...", "result": ...}, ...]    written by HS before the next turn

Each agy call starts a fresh session, so ``notes.md`` in the workspace is the designer's memory between turns.

A job folder holds ``brief.md`` and ``acceptance.py`` as for ``machine_loop``, and may add ``tools.py`` with
``simulate(design_dir: Path, scenarios: list[dict]) -> list[dict]`` and ``SIMULATE_HELP`` (how to write a scenario)
for the ``simulate`` tool, and ``inventory.json`` (what the client already has) for use-or-buy decisions. HS's
fault catalogue (defects found on earlier jobs) is copied in as ``faults.md``. The acceptance suite may honour
``HS_ONLY_SCENARIOS`` (a JSON list of scenario names) for partial runs; one that does not simply runs everything.
"""
from __future__ import annotations

import importlib.util
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from typing import Any, Callable

from .acceptance_trace import suite_fingerprint
from .machine_loop import Designer, agy_designer, design_files, group_failures, load_agy_runner
from .state_paths import repo_root

REPO = repo_root()
FAULTS = Path(__file__).parent / "data" / "fault_catalogue.md"
DEFAULT_TURNS = 14
DEFAULT_SUBMISSIONS = 4
MAX_CALLS = 6
MAX_SCENARIOS = 24
Judge = Callable[[Path, str], str]

TOOLS = """How you work here
- brief.md is the client's request: its sentences are the requirement. acceptance.py is HS's check of it. Your design
  must pass it, but it is a minimum: it may not stage every situation the brief describes. Use the tools to test the
  brief's sentences the suite does not, and fix what you find.
- notes.md is your memory: each turn starts with no memory of the last. Read it first; before you stop, write in it
  what you tried, what you learned and what you plan next.
- faults.md lists defects found in earlier designs. Check yours against each that applies.
- If inventory.json is present it lists what the client already has. For each part of your design decide whether to
  use one of theirs or buy new: use theirs only if it does the job (ratings, size, interfaces) and costs less in all
  (testing it, adapting it, labour at the brief's rate) than a new one. Record each decision and its numbers in
  design/decisions.md.
- Write only inside design/, requests/ and notes.md.

Tools. To use them, write requests/NNN.json (NNN the next free number, starting 001) holding
{"calls": [...]} with at most 6 calls, update notes.md, and stop. HS runs them and writes results/NNN.json; you then
get another turn. Calls:
  {"tool": "suite"}                                  the whole acceptance suite on design/ as it is now
  {"tool": "suite", "only": ["scenario name", ...]}  only the named scenarios (faster)
  {"tool": "simulate", "scenarios": [...]}           your own scenarios (see TOOLS.md if present), up to 24
  {"tool": "simulate", "scenarios": [...], "design": "<snapshot>"}   the same on a saved variant
  {"tool": "snapshot", "name": "<name>"}             save design/ as a variant
  {"tool": "restore", "name": "<name>"}              put a saved variant back into design/
  {"tool": "snapshots"}                              list saved variants
  {"tool": "ask_judge", "question": "..."}           a different model reads brief.md and design/ (not the suite,
                                                     not your notes) and answers; use it for a second opinion.
                                                     It starts 'Blocking: N': fix what blocks; polish only what
                                                     is cheap and stays in budget; at Blocking: 0, submit
When you believe design/ meets the whole brief, stop without writing a new request: that submits it. HS then runs
the full suite; only that decides. Submissions are limited, so test before you submit."""

FIRST_TURN = """You are designing a machine for a paying client. Read brief.md, then the rest of this message.
Write the whole design into design/ as the brief asks, using only the parts and interfaces it allows.

{tools}"""

NEXT_TURN = """Turn {turn}. {news}

{tools}"""


def run_suite(job: Path, design: Path, only: list[str] | None = None, timeout_s: int = 1800) -> dict:
    """The job's acceptance suite on ``design`` (all scenarios, or only the named ones)."""
    env = {**os.environ, "PYTHONPATH": str(REPO / "src")}
    env.pop("HS_ONLY_SCENARIOS", None)
    if only:
        env["HS_ONLY_SCENARIOS"] = json.dumps(only)
    try:
        proc = subprocess.run([sys.executable, str(job / "acceptance.py"), str(design)], capture_output=True,
                              text=True, timeout=timeout_s, env=env, cwd=REPO, stdin=subprocess.DEVNULL)
    except subprocess.TimeoutExpired:
        return {"ok": False, "failures": [f"the acceptance suite did not finish in {timeout_s} s"]}
    try:
        return json.loads(proc.stdout[proc.stdout.index("{"):])
    except (ValueError, json.JSONDecodeError):
        tail = (proc.stderr or proc.stdout or "").strip().splitlines()[-5:]
        return {"ok": False, "failures": ["the acceptance suite crashed: " + " | ".join(tail)]}


def _job_tools(job: Path):
    path = job / "tools.py"
    if not path.is_file():
        return None
    spec = importlib.util.spec_from_file_location(f"hs_job_tools_{abs(hash(str(job)))}", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def agy_judge(model: str = "sonnet", account: str = "a", timeout_s: int = 900, effort: str = "high") -> Judge:
    """A second opinion from a model reading only the brief and the design (read-only, through the agy runner).

    ``model`` is an agy short name (``sonnet``, ``neon``, ``hydrogen``...) or a full agy model id; agy's own table
    resolves it for the account. Pick a different model from the designer's, or the judge grades its own work.
    """
    holder: dict[str, Any] = {}

    def judge(ws: Path, question: str) -> str:
        if "runner" not in holder:
            holder["runner"] = load_agy_runner()
        module = holder["runner"]
        prompt = ("Answer read-only: do not create or edit files; shell commands are denied (never call run_command). "
                  "brief.md is a client's request and design/ a proposed design for it. Answer the question below "
                  "from what the files say, citing file and line; say plainly when something is wrong. Begin with "
                  "one line 'Blocking: N', N the number of defects that would stop the machine being built, "
                  "installed, commissioned or run safely as the brief requires, or that make a stated number "
                  "false; list those first, then anything else under 'Polish'.\n\nThe files "
                  "(listing tools may be unavailable, so read these by path):\n" +
                  "\n".join(f"- {p.relative_to(ws)}" for p in sorted(ws.rglob("*")) if p.is_file()) +
                  "\n\n" + question)
        model_id = module.resolve_model(model, effort, account) if hasattr(module, "resolve_model") else model
        r = module.run_agy(prompt, model_id, ws, "read-only", account, timeout_s)
        return str(r.get("text") or r.get("result") or r.get("error") or "")[:6000]
    return judge


class _Run:
    """One run: a workspace that lives for the whole run, saved variants outside it, and the job's tools."""

    def __init__(self, job: Path, extra_files: list[str], judge: Judge | None):
        self.job, self.judge = job, judge
        self.ws = Path(tempfile.mkdtemp(prefix="hs_agent_ws_"))
        self.variants = Path(tempfile.mkdtemp(prefix="hs_agent_variants_"))
        self.tools = _job_tools(job)
        shutil.copy2(job / "brief.md", self.ws / "brief.md")
        shutil.copy2(job / "acceptance.py", self.ws / "acceptance.py")
        if (job / "design").is_dir():
            shutil.copytree(job / "design", self.ws / "design")
        else:
            (self.ws / "design").mkdir()
        for name in ("requests", "results"):
            (self.ws / name).mkdir()
        (self.ws / "notes.md").write_text("# Notes (yours: read first, update before you stop)\n", encoding="utf-8")
        if FAULTS.is_file():
            shutil.copy2(FAULTS, self.ws / "faults.md")
        if (job / "inventory.json").is_file():
            shutil.copy2(job / "inventory.json", self.ws / "inventory.json")
        if self.tools is not None and getattr(self.tools, "SIMULATE_HELP", ""):
            (self.ws / "TOOLS.md").write_text(self.tools.SIMULATE_HELP, encoding="utf-8")
        for rel in extra_files:
            src = REPO / rel
            if src.is_file():
                (self.ws / rel).parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(src, self.ws / rel)

    def close(self) -> None:
        shutil.rmtree(self.ws, ignore_errors=True)
        shutil.rmtree(self.variants, ignore_errors=True)

    def pending(self) -> list[Path]:
        done = {p.stem for p in (self.ws / "results").glob("*.json")}
        return sorted(p for p in (self.ws / "requests").glob("*.json") if p.stem not in done)

    def _variant(self, name: str) -> Path | None:
        if not re.fullmatch(r"[A-Za-z0-9_.-]{1,40}", name or ""):
            return None
        return self.variants / name

    def call(self, c: dict) -> Any:
        tool = c.get("tool")
        if tool == "suite":
            only = c.get("only") or None
            if only is not None and not (isinstance(only, list) and all(isinstance(x, str) for x in only)):
                return {"error": "only must be a list of scenario names"}
            r = run_suite(self.job, self.ws / "design", only)
            return {"ok": bool(r.get("ok")), "partial": bool(only), "failures": group_failures(r.get("failures", []), 30),
                    "report": r.get("report", {}), "note": "a partial run is information, not a pass" if only else ""}
        if tool == "simulate":
            if self.tools is None or not hasattr(self.tools, "simulate"):
                return {"error": "this job has no simulate tool; use suite"}
            scenarios = c.get("scenarios")
            if not isinstance(scenarios, list) or not scenarios or not all(isinstance(s, dict) for s in scenarios):
                return {"error": "scenarios must be a non-empty list of objects (see TOOLS.md)"}
            design = self.ws / "design"
            if c.get("design") not in (None, "", "current"):
                design = self._variant(str(c["design"]))
                if design is None or not design.is_dir():
                    return {"error": f"no saved variant {c['design']!r}"}
            return self.tools.simulate(design, scenarios[:MAX_SCENARIOS])
        if tool == "snapshot":
            dst = self._variant(str(c.get("name", "")))
            if dst is None:
                return {"error": "name: letters, digits, _ . - only, up to 40"}
            if dst.exists():
                shutil.rmtree(dst)
            shutil.copytree(self.ws / "design", dst)
            return {"saved": c["name"], "files": len(design_files(dst))}
        if tool == "restore":
            src = self._variant(str(c.get("name", "")))
            if src is None or not src.is_dir():
                return {"error": f"no saved variant {c.get('name')!r}"}
            shutil.rmtree(self.ws / "design")
            shutil.copytree(src, self.ws / "design")
            return {"restored": c["name"]}
        if tool == "snapshots":
            return sorted(p.name for p in self.variants.iterdir() if p.is_dir())
        if tool == "ask_judge":
            if self.judge is None:
                return {"error": "no judge in this run"}
            view = Path(tempfile.mkdtemp(prefix="hs_agent_judge_"))
            try:
                shutil.copy2(self.ws / "brief.md", view / "brief.md")
                shutil.copytree(self.ws / "design", view / "design")
                return {"answer": self.judge(view, str(c.get("question", ""))[:4000])}
            finally:
                shutil.rmtree(view, ignore_errors=True)
        return {"error": f"unknown tool {tool!r}"}

    def answer(self, req: Path) -> list[dict]:
        try:
            calls = json.loads(req.read_text(encoding="utf-8")).get("calls", [])
            if not isinstance(calls, list):
                raise ValueError("calls is not a list")
        except (ValueError, AttributeError, json.JSONDecodeError) as e:
            out = [{"error": f"could not read {req.name}: {e}"}]
        else:
            out = []
            for c in calls[:MAX_CALLS]:
                try:
                    out.append({"tool": c.get("tool") if isinstance(c, dict) else None,
                                "result": self.call(c) if isinstance(c, dict) else {"error": "a call must be an object"}})
                except Exception as e:  # a broken tool call is reported to the designer, never fatal to the run
                    out.append({"tool": c.get("tool"), "result": {"error": f"{type(e).__name__}: {e}"[:600]}})
            if len(calls) > MAX_CALLS:
                out.append({"error": f"only the first {MAX_CALLS} calls were run"})
        (self.ws / "results" / req.name).write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
        return out


def _deliver(ws_design: Path, job: Path) -> None:
    staged = job / ".design_next"
    if staged.exists():
        shutil.rmtree(staged)
    shutil.copytree(ws_design, staged)
    if (job / "design").exists():
        shutil.rmtree(job / "design")
    staged.rename(job / "design")


QUOTA = re.compile(r"quota (?:is )?(?:reached|exhausted|exceeded)|resets in \d", re.I)


def run_agent_loop(job: Path | str, designer: Designer, *, turns: int = DEFAULT_TURNS,
                   submissions: int = DEFAULT_SUBMISSIONS, extra_files: list[str] | None = None,
                   judge: Judge | None = None, on_turn: Callable[[dict], None] | None = None) -> dict:
    """Let the designer explore with tools for up to ``turns`` turns; stop when a submission passes the full suite."""
    job = Path(job).resolve()
    log_path = job / "loop_log.jsonl"
    run = _Run(job, extra_files or [], judge)
    history: list[dict] = []
    last: dict | None = None
    submitted = 0
    news = ""
    stopped = ""
    try:
        for turn in range(1, turns + 1):
            prompt = FIRST_TURN.format(tools=TOOLS) if turn == 1 else NEXT_TURN.format(turn=turn, news=news, tools=TOOLS)
            files = design_files(run.ws / "design")
            if files:
                prompt += "\n\nThe design's files now: " + ", ".join(files)
            if extra_files:
                prompt += "\n\nReference files in this workspace (read them; do not copy them into design/): " + \
                          ", ".join(extra_files)
            said = designer(run.ws, prompt)
            row: dict[str, Any] = {"mode": "agent", "turn": turn, "at": time.strftime("%Y-%m-%d %H:%M:%S"),
                                   "designer_ok": said.get("ok"), "designer_seconds": said.get("seconds"),
                                   "designer_error": said.get("error"), "designer_said": (said.get("said") or "")[:1200]}
            new = run.pending()
            if new and said.get("ok"):
                started = time.time()
                answered = {req.name: [a.get("tool") for a in run.answer(req)] for req in new}
                row.update(kind="tools", requests=answered, tool_seconds=int(time.time() - started))
                news = ("HS answered " + ", ".join(f"requests/{n} in results/{n}" for n in answered) +
                        ". Read them (and notes.md), then continue.")
            elif not said.get("ok"):
                row.update(kind="designer_failed")
                news = ("Your last turn ended with an error (" + str(said.get("error") or "")[:300] +
                        "). Read notes.md and continue.")
            else:
                submitted += 1
                started = time.time()
                _deliver(run.ws / "design", job)
                last = run_suite(job, job / "design")
                row.update(kind="submission", submission=submitted, ok=bool(last.get("ok")),
                           failures=len(last.get("failures", [])), grouped=group_failures(last.get("failures", []), 15),
                           report=last.get("report", {}), acceptance_seconds=int(time.time() - started),
                           suite=suite_fingerprint(job / "acceptance.py"))
                news = ("You submitted design/. HS ran the full acceptance suite and it does not pass yet. What failed "
                        "(grouped):\n\n" + "\n".join(group_failures(last.get("failures", []))) +
                        "\n\nWhat HS measured: " + json.dumps(last.get("report", {}), ensure_ascii=False) +
                        f"\n\nSubmissions left: {submissions - submitted}. Fix the design without weakening anything to "
                        "pass a check: every part must be one the client can buy and every number true.")
            with log_path.open("a", encoding="utf-8") as fh:
                fh.write(json.dumps(row, ensure_ascii=False) + "\n")
            history.append(row)
            if on_turn:
                on_turn(row)
            if row.get("kind") == "submission" and (row["ok"] or submitted >= submissions):
                break
            if row.get("kind") == "designer_failed" and QUOTA.search(str(said.get("error") or "")):
                stopped = "the designer's model quota ran out: " + str(said.get("error"))[:200]
                break
        if not (last and last.get("ok")) and history and history[-1].get("kind") != "submission":
            # turns ran out mid-exploration: judge the latest design too, and keep it only if it passes
            final = run_suite(job, run.ws / "design")
            row = {"mode": "agent", "turn": len(history), "kind": "final_check", "ok": bool(final.get("ok")),
                   "failures": len(final.get("failures", [])), "grouped": group_failures(final.get("failures", []), 15),
                   "at": time.strftime("%Y-%m-%d %H:%M:%S"), "suite": suite_fingerprint(job / "acceptance.py")}
            if final.get("ok"):
                _deliver(run.ws / "design", job)
                last = final
            with log_path.open("a", encoding="utf-8") as fh:
                fh.write(json.dumps(row, ensure_ascii=False) + "\n")
            history.append(row)
        if (run.ws / "notes.md").is_file():
            shutil.copy2(run.ws / "notes.md", job / "design_notes.md")
        kept = job / "agent_run"                        # what the designer asked and what HS answered, for audit
        shutil.rmtree(kept, ignore_errors=True)
        for sub in ("requests", "results"):
            if (run.ws / sub).is_dir():
                shutil.copytree(run.ws / sub, kept / sub)
    finally:
        run.close()
    ok = bool(last and last.get("ok"))
    tools_used = sum(len(r.get("requests", {})) for r in history)
    summary = (f"passes after {len(history)} turn(s), {submitted} submission(s), {tools_used} tool request(s)"
               if ok else f"not passing after {len(history)} turn(s) and {submitted} submission(s)")
    return {"ok": ok, "turns": len(history), "submissions": submitted, "tool_requests": tools_used, "result": last,
            "history": history, "stopped": stopped, "summary": summary + (f"; stopped early: {stopped}" if stopped else "")}


def main(argv: list[str] | None = None) -> int:
    import argparse

    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("job", help="job folder with brief.md and acceptance.py (and optionally tools.py, inventory.json)")
    ap.add_argument("--turns", type=int, default=DEFAULT_TURNS)
    ap.add_argument("--submissions", type=int, default=DEFAULT_SUBMISSIONS)
    ap.add_argument("--model", default="gemini-4-hydrogen-high")
    ap.add_argument("--account", default="a")
    ap.add_argument("--judge-model", default="", help="model for ask_judge (empty: no judge)")
    ap.add_argument("--judge-account", default="a",
                    help="agy account for the judge (default a; b's CLI offers only Gemini 4 Hydrogen since Dec 2026)")
    ap.add_argument("--timeout", type=int, default=1800, help="seconds per designer turn")
    ap.add_argument("--extra", action="append", default=[], help="repository file the designer must read")
    args = ap.parse_args(argv)
    designer = agy_designer(args.model, args.account, args.timeout)
    judge = agy_judge(args.judge_model, args.judge_account) if args.judge_model else None
    out = run_agent_loop(args.job, designer, turns=args.turns, submissions=args.submissions, extra_files=args.extra,
                         judge=judge, on_turn=lambda r: print(json.dumps(
                             {k: r.get(k) for k in ("turn", "kind", "requests", "ok", "failures", "designer_seconds")},
                             ensure_ascii=False), flush=True))
    print(out["summary"])
    return 0 if out["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
