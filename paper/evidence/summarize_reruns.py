"""Summarise the reruns: findings on the fixed (after-fix) boards of all 61 held-out 3 cases, and run-to-run spread.

A finding on a fixed board is a candidate false alarm, not a proven one: the fix commit removed one defect, the board
may still hold others. So this reports counts; the human sample decides how many are real.
"""
import json, glob, sys
from pathlib import Path
HERE = Path(__file__).resolve().parent
KEPT = Path("/home/phyrexian/Downloads/llm_automation/project_portfolio/Hardware-Splicer/.cache/hardware-splicer/kept-20261206/heldout3/hardware-splicer/heldout3")
cases = json.loads((HERE / "../../examples/schematic_bug_benchmark/heldout3_benchmark_20261206.json").read_text())["cases"]

def findings(rv):
    return [f for f in rv.get("findings", []) if isinstance(f, dict)]

def load_new(tag):
    out = {}
    for f in glob.glob(str(HERE / "runs" / tag / "*.json")):
        d = json.loads(Path(f).read_text()); rv = d.get("review", {})
        if rv.get("ran"):
            out[int(Path(f).name[:2])] = rv
    return out

fixed = {}
for f in glob.glob(str(KEPT / "model_review/*.after.frozen.json")):
    fixed[int(Path(f).name[:2])] = ("6 Dec", json.loads(Path(f).read_text()))
for i, rv in load_new(sys.argv[1] if len(sys.argv) > 1 else "fixed-20261213b").items():
    fixed[i] = ("13 Dec", rv)
rows = []
for i, (when, rv) in sorted(fixed.items()):
    fs = findings(rv)
    rows.append({"case": i, "caught_on_6_dec": cases[i]["verdict"]["hs_model_read"] == "C", "reviewed": when,
                 "findings": len(fs), "upheld": sum(f.get("standing") == "upheld" for f in fs),
                 "high": sum(f.get("confidence") == "high" for f in fs), "model": rv.get("model")})
n = len(rows)
summary = {"fixed_boards_reviewed": n, "of": len(cases),
           "boards_with_any_finding": sum(r["findings"] > 0 for r in rows),
           "boards_with_upheld_finding": sum(r["upheld"] > 0 for r in rows),
           "total_findings": sum(r["findings"] for r in rows), "total_upheld": sum(r["upheld"] for r in rows),
           "by_group": {g: {"boards": len(rs), "with_upheld": sum(r["upheld"] > 0 for r in rs), "upheld": sum(r["upheld"] for r in rs)}
                        for g, rs in (("caught", [r for r in rows if r["caught_on_6_dec"]]), ("missed", [r for r in rows if not r["caught_on_6_dec"]]))}}
rep = {}
for tag in ("repeat1-20261213", "repeat2-20261213"):
    rep[tag] = {}
    for f in glob.glob(str(HERE / "runs" / tag / "*.before.json")):
        d = json.loads(Path(f).read_text()); rv = d.get("review", {})
        if rv.get("ran"):
            rep[tag][int(Path(f).name[:2])] = [x.get("title") for x in findings(rv)]
summary["repeat_runs"] = {t: len(v) for t, v in rep.items()}
(HERE / "rerun_summary.json").write_text(json.dumps({"summary": summary, "fixed_rows": rows, "repeat_titles": rep}, indent=1))
print(json.dumps(summary, indent=1))
