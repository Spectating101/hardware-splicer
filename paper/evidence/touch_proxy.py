"""Mechanical stand-in for "did the finding name the fixed defect", so repeat runs can be compared without a new AI judge.

A finding touches the fix if it cites a pin whose connections changed between the buggy and fixed netlists, or a part
whose value or symbol changed. It is checked against the 6 Dec AI-judged verdicts first; it is a proxy, not a catch.
"""
import json, glob, sys
from pathlib import Path
sys.path.insert(0, "/home/phyrexian/.cache/hs-paper-20261213-frozen60a7/src")
from hardware_splicer.kicad_model_review import parse_netlist
HERE = Path(__file__).resolve().parent
KEPT = Path("/home/phyrexian/Downloads/llm_automation/project_portfolio/Hardware-Splicer/.cache/hardware-splicer/kept-20261206/heldout3/hardware-splicer/heldout3")
cases = json.loads((HERE / "../../examples/schematic_bug_benchmark/heldout3_benchmark_20261206.json").read_text())["cases"]

def nbrs(m):
    out = {}
    for net, pins in m["nets"].items():
        ids = {(p["ref"], str(p["pin"])) for p in pins}
        for p in ids:
            out[p] = ids - {p}
    return out

def changed(i):
    c = cases[i]
    d = sorted(KEPT.glob(f"out*/{c['repo'].replace('/', '_')}_{c['fix_commit'][:8]}"))[0]
    b, a = (parse_netlist((d / s / "netlist.net").read_text(errors="replace")) for s in ("before", "after"))
    nb, na = nbrs(b), nbrs(a)
    pins = {p for p in set(nb) | set(na) if nb.get(p) != na.get(p)}
    parts = {r for r in set(b["components"]) | set(a["components"])
             if (b["components"].get(r) or {}).get("value") != (a["components"].get(r) or {}).get("value")
             or (b["components"].get(r) or {}).get("part") != (a["components"].get(r) or {}).get("part")}
    return pins, parts

def touches(findings, pins, parts):
    for f in findings:
        for x in f.get("connections", []) or []:
            if (x.get("ref"), str(x.get("pin"))) in pins or x.get("ref") in parts:
                return True
    return False

def main():
    cache, rows = {}, []
    for i, c in enumerate(cases):
        fr = sorted(KEPT.glob(f"model_review/{i:02d}_*.before.frozen.json"))
        if not fr:
            continue
        cache[i] = changed(i)
        rows.append({"case": i, "verdict_caught": c["verdict"]["hs_model_read"] == "C",
                     "dec6_touch": touches(json.loads(fr[0].read_text()).get("findings", []), *cache[i])})
    agree = sum(r["verdict_caught"] == r["dec6_touch"] for r in rows)
    out = {"calibration": {"cases": len(rows), "proxy_agrees_with_ai_verdict": agree,
                           "caught_and_touch": sum(r["verdict_caught"] and r["dec6_touch"] for r in rows),
                           "caught_no_touch": sum(r["verdict_caught"] and not r["dec6_touch"] for r in rows),
                           "missed_but_touch": sum(not r["verdict_caught"] and r["dec6_touch"] for r in rows)}}
    sub = json.loads((HERE / "repeat_subset.json").read_text())
    per = []
    for i in sub:
        row = {"case": i, "verdict_caught": cases[i]["verdict"]["hs_model_read"] == "C",
               "dec6": next(r["dec6_touch"] for r in rows if r["case"] == i)}
        for tag in ("repeat1-20261213", "repeat2-20261213"):
            f = sorted((HERE / "runs" / tag).glob(f"{i:02d}_*.before.json"))
            rv = json.loads(f[0].read_text()).get("review", {}) if f else {}
            row[tag] = touches(rv.get("findings", []), *cache[i]) if rv.get("ran") else None
        per.append(row)
    done = [r for r in per if r["repeat1-20261213"] is not None and r["repeat2-20261213"] is not None]
    out["repeat"] = {"cases_done": len(done),
                     "same_in_all_three_runs": sum(r["dec6"] == r["repeat1-20261213"] == r["repeat2-20261213"] for r in done),
                     "touch_counts": {k: sum(bool(r[k]) for r in done) for k in ("dec6", "repeat1-20261213", "repeat2-20261213")},
                     "rows": per}
    (HERE / "repeat_summary.json").write_text(json.dumps(out, indent=1))
    print(json.dumps({k: v for k, v in out.items() if k != "repeat"} | {"repeat": {k: v for k, v in out["repeat"].items() if k != "rows"}}, indent=1))

main()
