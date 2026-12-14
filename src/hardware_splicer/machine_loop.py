"""Drive a design to working: a designer writes it, the job's acceptance suite runs it, the failures go back, repeat.

HS runs the loop itself. Each round the designer (a model with file tools and nothing else) gets a clean workspace
holding the job's brief, its acceptance suite, the files the brief points to, and the current design; it edits the
design. HS then runs the acceptance suite on the result in its own environment and, unless everything passes, hands
the designer exactly what failed, grouped so that twenty identical slot failures read as one line. The loop stops
when the suite passes or the rounds run out, and writes a log of every round next to the design.

A job folder holds ``brief.md``, ``acceptance.py`` (prints JSON with ``ok``, ``failures`` and a ``report``; takes the
design folder as its argument) and, after a run, ``design/`` and ``loop_log.jsonl``. ``extra_files`` lists repository
files the designer must be able to read (a parts library), copied to the same relative path in its workspace.

Designers: ``agy`` (the owner's Antigravity CLI through grok-muscle's runner, which denies commands, web and MCP and
keeps the model inside the workspace), or ``command`` (any program run in the workspace with the prompt on stdin, for
tests and other tools).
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
from collections import OrderedDict
from pathlib import Path
from typing import Any, Callable

from .acceptance_trace import suite_fingerprint
from .state_paths import repo_root

REPO = repo_root()
DEFAULT_ROUNDS = 5
FEEDBACK_LINES = 40
Designer = Callable[[Path, str], dict]

FIRST_ROUND = """You are designing a machine for a paying client. Read brief.md: it is the client's request and the
acceptance suite that decides whether your design works. Write the whole design into the folder design/ as the brief
asks. Use only the parts and interfaces the brief allows. HS will run acceptance.py on design/ after you finish; you
cannot run it yourself, so check your own work against the brief before you stop. Write only inside design/."""

NEXT_ROUND = """Round {round}. HS ran the acceptance suite on your design in design/ and it does not pass yet.
What failed (grouped; "slot N" stands for every slot listed):

{failures}

What HS measured: {report}

Fix the design in design/ so that these pass, without breaking what already passes. Do not weaken anything to pass a
check: every part must still be a part the client can buy and every number true. Write only inside design/."""


def group_failures(failures: list[str], limit: int = FEEDBACK_LINES) -> list[str]:
    """Collapse failures that differ only in a slot or index number into one line naming the numbers."""
    groups: OrderedDict[str, dict] = OrderedDict()
    for line in failures:
        nums = re.findall(r"(?:slot |i\(v[a-z]+|fan )(\d+)", line)
        key = re.sub(r"(slot |i\(v[a-z]+|fan )\d+", r"\1N", line)
        key = re.sub(r"measured -?[\d.e+-]+", "measured {m}", key)
        measured = re.findall(r"measured (-?[\d.e+-]+)", line)
        g = groups.setdefault(key, {"nums": [], "measured": []})
        g["nums"] += nums[:1]
        g["measured"] += measured[:1]
    out = []
    for key, g in groups.items():
        vals = [float(v) for v in g["measured"] if re.fullmatch(r"-?[\d.]+(e[+-]?\d+)?", v)]
        m = (f"{min(vals):.3g}" if len(set(vals)) <= 1 else f"{min(vals):.3g} to {max(vals):.3g}") if vals else ""
        text = key.replace("{m}", m)
        if len(g["nums"]) > 1:
            text += f"  [N = {_ranges(sorted({int(n) for n in g['nums']}))}]"
        out.append(text)
    if len(out) > limit:
        out = out[:limit] + [f"... and {len(out) - limit} more kinds of failure"]
    return out


def _ranges(nums: list[int]) -> str:
    parts, start = [], None
    for i, n in enumerate(nums):
        if start is None:
            start = n
        if i == len(nums) - 1 or nums[i + 1] != n + 1:
            parts.append(str(start) if start == n else f"{start}-{n}")
            start = None
    return ", ".join(parts)


def _workspace(job: Path, extra_files: list[str]) -> Path:
    ws = Path(tempfile.mkdtemp(prefix="hs_loop_ws_"))
    for name in ("brief.md", "acceptance.py"):
        if (job / name).is_file():
            shutil.copy2(job / name, ws / name)
    if (job / "design").is_dir():
        shutil.copytree(job / "design", ws / "design")
    else:
        (ws / "design").mkdir()
    for rel in extra_files:
        src = REPO / rel
        if src.is_file():
            (ws / rel).parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(src, ws / rel)
    return ws


def design_files(design: Path, limit: int = 200) -> list[str]:
    """The design's files as workspace paths (design/...), so a designer with only read and write tools can find them."""
    if not design.is_dir():
        return []
    return sorted(str(Path("design") / p.relative_to(design)) for p in design.rglob("*") if p.is_file())[:limit]


def run_acceptance(job: Path, timeout_s: int = 1800) -> dict:
    env = {**os.environ, "PYTHONPATH": str(REPO / "src")}
    try:
        proc = subprocess.run([sys.executable, str(job / "acceptance.py"), str(job / "design")], capture_output=True,
                              text=True, timeout=timeout_s, env=env, cwd=REPO, stdin=subprocess.DEVNULL)
    except subprocess.TimeoutExpired:
        return {"ok": False, "failures": [f"the acceptance suite did not finish in {timeout_s} s"]}
    try:
        return json.loads(proc.stdout)
    except json.JSONDecodeError:
        tail = (proc.stderr or proc.stdout or "").strip().splitlines()[-5:]
        return {"ok": False, "failures": ["the acceptance suite crashed: " + " | ".join(tail)]}


def load_agy_runner(tools_dir: str | None = None):
    """grok-muscle's agy runner module (``run_agy``), which denies commands, web and MCP to the model."""
    root = Path(tools_dir or os.environ.get("HARDWARE_SPLICER_AGY_TOOLS_DIR")
                or Path.home() / "Downloads/llm_automation/tools/grok-muscle-mcp")
    if not (root / "agy_tools.py").is_file():  # a session HOME can differ from the account's home
        import pwd

        real = Path(pwd.getpwuid(os.getuid()).pw_dir) / "Downloads/llm_automation/tools/grok-muscle-mcp"
        root = real if (real / "agy_tools.py").is_file() else root
    spec = importlib.util.spec_from_file_location("hs_agy_tools", root / "agy_tools.py")
    if spec is None or spec.loader is None or not (root / "agy_tools.py").is_file():
        raise RuntimeError(f"agy runner not found at {root} (set HARDWARE_SPLICER_AGY_TOOLS_DIR)")
    sys.path.insert(0, str(root))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def agy_designer(model: str = "gemini-4-hydrogen-high", account: str = "a", timeout_s: int = 1800,
                 tools_dir: str | None = None) -> Designer:
    """A designer backed by the owner's agy CLI through grok-muscle's runner (file tools only, workspace-bound)."""
    module = load_agy_runner(tools_dir)

    def design(ws: Path, prompt: str) -> dict:
        r = module.run_agy(prompt, model, ws, "accept-edits", account, timeout_s, goal=True)
        return {"ok": bool(r.get("ok")), "seconds": r.get("seconds"), "said": str(r.get("text") or r.get("result") or "")[:4000],
                "error": r.get("error")}
    return design


def command_designer(argv: list[str], timeout_s: int = 1800) -> Designer:
    def design(ws: Path, prompt: str) -> dict:
        started = time.time()
        p = subprocess.run(argv, input=prompt, capture_output=True, text=True, cwd=ws, timeout=timeout_s)
        return {"ok": p.returncode == 0, "seconds": int(time.time() - started), "said": p.stdout[-4000:],
                "error": p.stderr[-2000:] if p.returncode else None}
    return design


def run_loop(job: Path | str, designer: Designer, *, rounds: int = DEFAULT_ROUNDS, extra_files: list[str] | None = None,
             on_round: Callable[[dict], None] | None = None) -> dict:
    """Run the loop on a job folder until its acceptance suite passes or ``rounds`` run out."""
    job = Path(job).resolve()
    log_path = job / "loop_log.jsonl"
    last: dict | None = None
    history = []
    for n in range(1, rounds + 1):
        if last is None and not (job / "design").is_dir():
            prompt = FIRST_ROUND
        elif last is None:  # resuming on an existing design: say what fails now
            started = time.time()
            last = run_acceptance(job)
            if last.get("ok"):
                # logged, so the record shows the design was judged by the suite as it is now, with no designer work
                row = {"round": 0, "recheck": True, "at": time.strftime("%Y-%m-%d %H:%M:%S"),
                       "acceptance_seconds": int(time.time() - started), "ok": True, "failures": 0, "grouped": [],
                       "report": last.get("report", {}), "suite": suite_fingerprint(job / "acceptance.py")}
                with log_path.open("a", encoding="utf-8") as fh:
                    fh.write(json.dumps(row, ensure_ascii=False) + "\n")
                return {"ok": True, "rounds": 0, "result": last, "summary": "the design already passes"}
            prompt = NEXT_ROUND.format(round=n, failures="\n".join(group_failures(last.get("failures", []))),
                                       report=json.dumps(last.get("report", {}), ensure_ascii=False))
        else:
            prompt = NEXT_ROUND.format(round=n, failures="\n".join(group_failures(last.get("failures", []))),
                                       report=json.dumps(last.get("report", {}), ensure_ascii=False))
        ws = _workspace(job, extra_files or [])
        present = design_files(ws / "design")
        if present:
            prompt += "\n\nThe design's files now (paths from the workspace): " + ", ".join(present)
        if extra_files:
            prompt += ("\n\nReference files HS copied into this workspace for you (read them; do not copy them into "
                       "design/): " + ", ".join(extra_files))
        try:
            said = designer(ws, prompt)
            if said.get("ok") and (ws / "design").is_dir():
                staged = job / ".design_next"
                if staged.exists():
                    shutil.rmtree(staged)
                shutil.copytree(ws / "design", staged)
                if (job / "design").exists():
                    shutil.rmtree(job / "design")
                staged.rename(job / "design")
        finally:
            shutil.rmtree(ws, ignore_errors=True)
        started = time.time()
        last = run_acceptance(job)
        row = {"round": n, "at": time.strftime("%Y-%m-%d %H:%M:%S"), "designer_ok": said.get("ok"),
               "designer_seconds": said.get("seconds"), "designer_error": said.get("error"),
               "acceptance_seconds": int(time.time() - started), "ok": bool(last.get("ok")),
               "failures": len(last.get("failures", [])), "grouped": group_failures(last.get("failures", []), 15),
               "report": last.get("report", {}), "designer_said": (said.get("said") or "")[:1500],
               "suite": suite_fingerprint(job / "acceptance.py")}
        with log_path.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(row, ensure_ascii=False) + "\n")
        history.append(row)
        if on_round:
            on_round(row)
        if last.get("ok"):
            break
    ok = bool(last and last.get("ok"))
    return {"ok": ok, "rounds": len(history), "result": last, "history": history,
            "summary": (f"passes after {len(history)} round(s)" if ok else
                        f"still failing after {len(history)} round(s): {len((last or {}).get('failures', []))} failures")}


def main(argv: list[str] | None = None) -> int:
    import argparse

    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("job", help="job folder with brief.md and acceptance.py")
    ap.add_argument("--rounds", type=int, default=DEFAULT_ROUNDS)
    ap.add_argument("--model", default="gemini-4-hydrogen-high")
    ap.add_argument("--account", default="a")
    ap.add_argument("--timeout", type=int, default=1800, help="seconds per designer round")
    ap.add_argument("--extra", action="append", default=[], help="repository file the designer must read")
    args = ap.parse_args(argv)
    designer = agy_designer(args.model, args.account, args.timeout)
    out = run_loop(args.job, designer, rounds=args.rounds, extra_files=args.extra,
                   on_round=lambda r: print(json.dumps({k: r[k] for k in ("round", "ok", "failures", "designer_seconds",
                                                                          "acceptance_seconds")}), flush=True))
    print(out["summary"])
    return 0 if out["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
