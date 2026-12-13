"""Rerun the frozen model read (kicad_model_review at 60a7e154) on held-out set 3 boards, for the paper.

  fixed  : review the fixed board ("after") of every counted case that has no frozen after-review yet,
           so the false-alarm side of the benchmark is measured for all 61 cases, not only the 29 caught.
  repeat : review the boards named in a subset file again, to measure how much one run varies.

Sequential, low priority, a pause between boards (PAPER_GAP_SECONDS), Claude Code's headless mode on the owner's plan only (no fallback to another model,
no paid API). A fresh response cache per run, so nothing is replayed. Stops at the first usage-limit refusal.
Resumable: a board whose output exists is skipped.
Input is the netlist.net saved beside each board on 6 Dec (the same netlist the original read used), else the flattened schematic.
"""
from __future__ import annotations
import argparse, glob, json, os, subprocess, sys, time
from pathlib import Path

KEPT = Path("/home/phyrexian/Downloads/llm_automation/project_portfolio/Hardware-Splicer/.cache/hardware-splicer/kept-20261206/heldout3/hardware-splicer/heldout3")
FROZEN_SRC = Path("/home/phyrexian/.cache/hs-paper-20261213-frozen60a7/src")
BENCH = Path("/home/phyrexian/.cache/hs-paper-20261213/examples/schematic_bug_benchmark/heldout3_benchmark_20261206.json")
HERE = Path(__file__).resolve().parent

def case_dir(case):
    name = case["repo"].replace("/", "_") + "_" + case["fix_commit"][:8]
    hits = sorted(glob.glob(str(KEPT / "out*" / name)))
    return Path(hits[0]) if hits else None, name

def one(schematic: Path, out: Path, run_dir: Path) -> dict:
    env = {**os.environ, "PYTHONPATH": str(FROZEN_SRC), "HARDWARE_SPLICER_LLM_PROVIDER": "claude_cli",
           "HARDWARE_SPLICER_LLM_CACHE_DIR": str(run_dir / "llm-cache"), "HARDWARE_SPLICER_KICAD_CLI": str(HERE / "kicad10-cli"),
           "TMPDIR": str(run_dir / "tmp"), "HOME": os.environ.get("PAPER_CLAUDE_HOME", os.environ["HOME"])}
    (run_dir / "tmp").mkdir(parents=True, exist_ok=True)
    t0 = time.time()
    done = subprocess.run(["nice", "-n", "19", sys.executable, "-m", "hardware_splicer.kicad_model_review", str(schematic)],
                          capture_output=True, text=True, env=env, timeout=1800)
    rec = {"schematic": str(schematic), "seconds": round(time.time() - t0, 1), "exit": done.returncode,
           "hs_code": "60a7e154 kicad_model_review.py (frozen)", "ran_at": time.strftime("%Y-%m-%dT%H:%M:%S%z"), "claude_home": env["HOME"]}
    try:
        rec["review"] = json.loads(done.stdout)
    except ValueError:
        rec["stdout_tail"] = done.stdout[-2000:]
    rec["stderr_tail"] = done.stderr[-2000:]
    out.write_text(json.dumps(rec, indent=1))
    return rec

def limited(rec: dict) -> bool:
    text = json.dumps(rec).lower()
    return ("usage limit" in text or "usage_limit" in text or "rate limit" in text) and not rec.get("review", {}).get("ran")

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("mode", choices=["fixed", "repeat"])
    ap.add_argument("--tag", required=True)
    ap.add_argument("--subset", help="JSON list of case indexes (repeat mode)")
    ap.add_argument("--sides", default="before,after")
    a = ap.parse_args()
    bench = json.loads(BENCH.read_text())
    cases = bench["cases"]
    run_dir = HERE / "runs" / a.tag
    run_dir.mkdir(parents=True, exist_ok=True)
    todo = []
    if a.mode == "fixed":
        for i, c in enumerate(cases):
            d, name = case_dir(c)
            if not list((KEPT / "model_review").glob(f"{i:02d}_*{c['fix_commit'][:8]}.after.frozen.json")):
                todo.append((i, c, "after"))
    else:
        for i in json.loads(Path(a.subset).read_text()):
            for side in a.sides.split(","):
                todo.append((i, cases[i], side))
    log = open(run_dir / "progress.log", "a")
    print(f"{time.strftime('%F %T')} start {a.mode} {len(todo)} boards", file=log, flush=True)
    for i, c, side in todo:
        d, name = case_dir(c)
        out = run_dir / f"{i:02d}_{name}.{side}.json"
        if out.exists():
            continue
        if d is None:
            print(f"{time.strftime('%F %T')} {i:02d} {name} {side}: no checkout", file=log, flush=True)
            continue
        net = d / side / "netlist.net"
        src = net if net.exists() else d / side / "src" / Path(c["root_schematic"]).name
        rec = one(src, out, run_dir)
        rv = rec.get("review", {})
        print(f"{time.strftime('%F %T')} {i:02d} {name} {side}: ran={rv.get('ran')} findings={len(rv.get('findings', []))} "
              f"dropped={len(rv.get('dropped', [])) if isinstance(rv.get('dropped'), list) else rv.get('dropped')} {rec['seconds']}s", file=log, flush=True)
        time.sleep(int(os.environ.get("PAPER_GAP_SECONDS", "20")))
        if limited(rec):
            (run_dir / "STOPPED_USAGE_LIMIT").write_text(time.strftime("%F %T"))
            print(f"{time.strftime('%F %T')} stopped: usage limit", file=log, flush=True)
            return 3
    print(f"{time.strftime('%F %T')} done", file=log, flush=True)
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
