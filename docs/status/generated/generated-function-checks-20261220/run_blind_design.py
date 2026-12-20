"""Run Neon's blind design, rounds 1 and 2, alone on the machine and save the verdicts."""
import json, time
from pathlib import Path
from hardware_splicer import function_checks as fc, prompt_to_job as ptj, request_reader as rr
C = Path(__file__).resolve().parent  # run from the repository root with PYTHONPATH=src
B = {r["id"]: r for r in json.load(open("docs/status/generated/request-reading-batch4-20261219/requests.json"))}
S = json.load(open("docs/status/generated/request-reading-batch4-20261219/second_reader_sonnet.json"))
job = "guava-bag-heat-clipper"; req = B[job]["request"]
spec = fc.spec_from_facts(rr.verify(req, S[job]["reading"]["facts"])[0], ptj.scope_prompt(req)["constraints"])
out = {}
for name, d in (("reference", C / "reference-design"), ("round1", C / "blind-design-neon-round1"), ("round2", C / "blind-design-neon-round2")):
    mj = json.loads((d / "machine.json").read_text())
    t = time.time(); fails, rep = fc.check(spec, d, mj, mj.get("bom") or [])
    out[name] = {"seconds": round(time.time() - t, 1), "failures": fails, "runs": rep.get("runs"), "scenarios": rep.get("scenarios")}
    print(name, out[name]["seconds"], "s", len(fails), "failure(s)", flush=True)
    (C / "blind_design_neon.json").write_text(json.dumps(out, indent=1))
