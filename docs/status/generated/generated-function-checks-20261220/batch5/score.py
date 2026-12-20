"""Score the function spec HS writes from a reader's facts against the author's key."""
import json, sys
from hardware_splicer import function_checks as fc, prompt_to_job as ptj, request_reader as rr
B = json.load(open(sys.argv[1])); S = json.load(open(sys.argv[2]))
tot = {"temps_right": 0, "temps": 0, "faults_right": 0, "faults": 0, "timed_listed": 0, "timed": 0, "wrong_pass_risk": 0}
rows = {}
for it in B:
    req, key = it["request"], it["key"]
    kept, dropped = rr.verify(req, S[it["id"]]["reading"].get("facts") or [])
    spec = fc.spec_from_facts(kept, ptj.scope_prompt(req)["constraints"])
    got = {k: (spec.get(n) or {}).get("value") if spec.get("class") else None for k, n in (("hold_c", "target"), ("max_c", "limit"), ("min_c", "floor"))}
    notes = []
    for k in ("hold_c", "max_c", "min_c"):
        tot["temps"] += 1
        ok = (got[k] is None and key[k] is None) or (got[k] is not None and key[k] is not None and abs(got[k] - key[k]) <= 0.6)
        tot["temps_right"] += ok
        if not ok: notes.append(f"{k}: key {key[k]} got {got[k]}")
    room = (spec.get("ambient_c") or {}).get("value") if spec.get("class") else None
    if key["room_c"] is not None and room != key["room_c"]: notes.append(f"room: key {key['room_c']} got {room}")
    unchecked = " | ".join(n["quote"].lower() for n in spec.get("not_checked") or [])
    for f in key["faults"]:
        tot["faults"] += 1
        words = f["words"].lower().rstrip(".")
        mine = next((g for g in spec.get("faults") or [] if g["quote"].lower().rstrip(".") in words or words in g["quote"].lower()), None)
        want_trigger = {"overheat": "overtemp", "probe_failure": "probe"}.get(f["cause"])
        if mine:
            ok = mine["trigger"] == want_trigger and ("heat_off" in mine["reactions"]) == f["must_cut_heat"] and ("alarm" in mine["reactions"]) == f["must_alarm"]
            state = "checked right" if ok else f"CHECKED WRONG {mine['trigger']} {mine['reactions']}"
            tot["wrong_pass_risk"] += not ok
        else:
            listed = any(w in unchecked for w in (words[:25],)) or any(q and q in words for q in unchecked.split(" | "))
            ok = listed and (want_trigger is None or (not f["must_cut_heat"] and not f["must_alarm"]))
            state = ("listed as not checked" if listed else "MISSING ENTIRELY") + ("" if ok or not listed else " (HS could have checked it)")
            tot["wrong_pass_risk"] += not listed
        tot["faults_right"] += ok
        if not ok or "listed" in state: notes.append(f"fault '{f['words'][:45]}': {state}")
    for t in key["timed"]:
        tot["timed"] += 1
        hit = any(q and (q in t.lower() or t.lower()[:18] in q) for q in unchecked.split(" | "))
        tot["timed_listed"] += hit
        if not hit: notes.append(f"timed '{t[:40]}': not listed")
    rows[it["id"]] = {"class": spec.get("class"), "got": got, "notes": notes, "dropped": len(dropped)}
    print(f"{it['id']:30} class={spec.get('class')} {got}")
    for n in notes: print("      -", n)
print(json.dumps(tot))
json.dump({"totals": tot, "rows": rows}, open(sys.argv[3], "w"), indent=1)
