import json,time,sys,collections,functools,subprocess
from pathlib import Path
from hardware_splicer import prompt_to_job as ptj,buildability_gate as gate
out=Path(sys.argv[1]); out.mkdir(parents=True,exist_ok=True)
timings=collections.defaultdict(list)
def instrument(obj,name,label):
    orig=getattr(obj,name)
    @functools.wraps(orig)
    def wrapped(*args,**kw):
        t=time.perf_counter()
        try:return orig(*args,**kw)
        finally:
            dt=time.perf_counter()-t;timings[label].append(dt);print(label,round(dt,3),flush=True)
    setattr(obj,name,wrapped)
instrument(ptj,"_write_reference_candidate","reference_generation")
instrument(ptj,"_run_acc","acceptance_subprocess")
instrument(gate,"audit_cad","cad_audit")
instrument(gate,"_run_drc_any_version","kicad_drc")
prompt="Design a compact 5 V 1 A USB-C LiPo battery sensor node with 3 hours runtime, 35 C thermal limit, and 100 x 60 x 25 mm 3D-printed case under 250 g and budget US$45."
t=time.perf_counter()
r=ptj.scaffold_job(prompt,out/"job",verify_mutants=True)
scaffold_s=time.perf_counter()-t
print("SCAFFOLD",round(scaffold_s,3),r["mutation_check"],flush=True)
assert r["ok"],r["mutation_check"]
# Fielddeck is a real checked-out engineering design; run full read-only audit only for baseline.
if "--gate" in sys.argv:
    t=time.perf_counter()
    g=gate.audit_design(Path("projects/make-it-work/fielddeck-fold/design"))
    print("GATE",time.perf_counter()-t,g["ok"],flush=True)
    (out/"gate.json").write_text(json.dumps(g,indent=2))
data={"scaffold_s":scaffold_s,"timings":dict(timings),"mutation_check":r["mutation_check"]}
(out/"receipt.json").write_text(json.dumps(data,indent=2))
