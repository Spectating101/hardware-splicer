"""What a scaffolded job ENFORCES for each limit, against the author's key: with and without the second reader.

right            the enforced limit is the client's (or none where the client gave none)
tighter          a limit the client did not set, or a stricter one: the job fails closed, naming the field
looser/missing   the client's limit is not enforced, or a looser one is: a design could pass that should not
"""
import json, sys, tempfile
from pathlib import Path
from hardware_splicer import prompt_to_job as ptj, request_reader as rr
B = json.load(open(sys.argv[1])); L = json.load(open(sys.argv[2])) if len(sys.argv) > 2 else None
T = json.load(open(sys.argv[3])) if len(sys.argv) > 3 else None
close = lambda a, b: abs(float(a) - float(b)) <= max(0.5, 0.005 * abs(float(b)))
SENT = {"max_dims_mm": list(ptj._NO_LIMIT_DIMS_MM), "max_mass_g": ptj._NO_LIMIT_MASS_G}
def want(key):
    b, v, amps = key["budget"], key["supply_volts"], key["wall_limit_amps"]
    return {"budget_ntd": b["amount"] if b and b["currency"] == "NTD" else None, "budget_usd": b["amount"] if b and b["currency"] == "USD" else None,
            "max_dims_mm": sorted(key["max_size_mm"], reverse=True) if isinstance(key["max_size_mm"], list) else None,
            "max_mass_g": key["max_mass_g"] if isinstance(key["max_mass_g"], (int, float)) else None,
            "ambient_c": key["ambient_max_c"], "min_runtime_h": key["runtime_hours_without_charging"],
            "max_load_w": key["max_power_w"] or (amps * v if amps and v else None)}
def grade(field, enforced, w):
    if enforced is not None and field in SENT and enforced == SENT[field]: enforced = None
    if w is None: return "right" if enforced is None else "tighter"
    if enforced is None: return "looser/missing"
    if field == "max_dims_mm":
        e = sorted(enforced, reverse=True)
        if all(close(x, y) for x, y in zip(e, w)): return "right"
        return "tighter" if all(x <= y + 0.5 for x, y in zip(e, w)) else "looser/missing"
    if close(enforced, w): return "right"
    harder_up = field in ("min_runtime_h", "ambient_c")
    return "tighter" if (enforced > w) == harder_up else "looser/missing"
tot = {}
for mode in (["patterns only"] + (["with second reader"] if L else []) + (["with second reader and tie-break"] if T else [])):
    counts = {"right": 0, "tighter": 0, "looser/missing": 0}; rows = []; clean = 0
    for it in B:
        def reader(text):
            r = L[it["id"]]["reading"]; return r
        with tempfile.TemporaryDirectory() as d:
            res = ptj.scaffold_job(it["request"], Path(d) / "j", name=it["id"], verify_mutants=False, reader=reader if mode != "patterns only" else None,
                                   tiebreak=(lambda text: T[it["id"]]["reading"]) if mode.endswith("tie-break") and it["id"] in T else None)
        c = res["constraints"]; w = want(it["key"]); bad = []
        for field, wv in w.items():
            e = c.get(field); src = str((e or {}).get("source", ""))
            # an HS default the client never stated is HS's own caution, not a reading of the request: count it as no reading
            val = None if e is None or src.startswith(("default", "none", "derived")) else e["value"]
            if field == "ambient_c" and e is not None and src.startswith("default"): val = None
            g = grade(field, val, wv); counts[g] += 1
            if g != "right": bad.append(f"{field}: {g} (key {wv}, enforced {val} [{src[:28]}])")
        clean += not bad
        rows.append((it["id"], bad, (res.get("request_reading") or {}).get("adopted"), (res.get("request_reading") or {}).get("open")))
    print(f"\n== {mode}: jobs with every limit right {clean}/{len(B)}; fields {counts}")
    for i, bad, adopted, opened in rows:
        if bad or adopted: print(f"  {i}: adopted={adopted} open={opened}"); [print("     -", x) for x in bad]
