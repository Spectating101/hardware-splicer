"""Every row where the patterns and the second reader both read a limit and differ: what each of three readers says, and the key."""
import json, sys, tempfile, importlib.util
from pathlib import Path
from hardware_splicer import prompt_to_job as ptj, request_reader as rr
B = json.load(open(sys.argv[1])); S = json.load(open(sys.argv[2])); T = json.load(open(sys.argv[3])); label = sys.argv[4]
spec = importlib.util.spec_from_file_location("sc", "docs/status/generated/request-reading-batch3-20261219/score_enforced_limits.py")
src = Path(spec.origin).read_text().split("tot = {}")[0].replace("B = json.load(open(sys.argv[1]))", "B = []").replace("L = json.load(open(sys.argv[2])) if len(sys.argv) > 2 else None", "L = None").replace("T = json.load(open(sys.argv[3])) if len(sys.argv) > 3 else None", "T = None")
ns = {}; exec(src, ns); want, grade = ns["want"], ns["grade"]
def chk(req, reading):
    if not reading.get("ran"): return reading
    k, d = rr.verify(req, reading.get("facts") or []); c, u = rr.normalise(k); return {**reading, "facts": k, "constraints": c, "unreadable": u}
tally = {"rows": 0, "third_ran": 0, "majority_model": 0, "majority_pattern": 0, "no_majority": 0,
         "model_right": 0, "pattern_right": 0, "majority_model_right": 0, "majority_model_wrong": 0, "majority_model_looser": 0, "looser_right": 0, "looser_wrong": 0, "tighter_right": 0, "tighter_wrong": 0}
for it in B:
    req = it["request"]; scope = ptj.scope_prompt(req); w = want(it["key"])
    rec = rr.reconcile(scope, chk(req, S[it["id"]]["reading"]))
    third = chk(req, T.get(it["id"], {}).get("reading", {"ran": False}))
    rr.tiebreak(rec, scope, third)
    for r in rec.get("fields", []):
        if r["status"] != "differ" or r["field"] not in w: continue
        tally["rows"] += 1; key = w[r["field"]]
        gp, gm = grade(r["field"], r["pattern"], key), grade(r["field"], r["model"], key)
        tally["model_right"] += gm == "right"; tally["pattern_right"] += gp == "right"
        maj = r.get("majority") if third.get("ran") else "third did not run"
        tally["third_ran"] += bool(third.get("ran"))
        if maj == "model":
            tally["majority_model"] += 1; tally["majority_model_right" if gm == "right" else "majority_model_wrong"] += 1
            loose = not ptj._tightens(r["field"], r["model"], r["pattern"])
            tally["majority_model_looser"] += loose
            tally[("looser_" if loose else "tighter_") + ("right" if gm == "right" else "wrong")] += 1
        elif maj == "pattern": tally["majority_pattern"] += 1
        elif third.get("ran"): tally["no_majority"] += 1
        print(f"{it['id'][:28]:28} {r['field']:13} key={key!s:18} patterns={r['pattern']!s:22}({gp[:5]}) second={r['model']!s:20}({gm[:5]}) third={r.get('third')!s:20} majority={maj}")
print(label, json.dumps(tally))
