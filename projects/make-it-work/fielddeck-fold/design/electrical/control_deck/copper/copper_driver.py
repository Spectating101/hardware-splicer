
import json, sys, time
sys.path.insert(0, sys.argv[1])
from copper_kicad.tools import pcb_tools
t0 = time.time()
try:
    r = pcb_tools.pcb_route(project=sys.argv[2], render=False, timeout=900, ignore_nets=json.loads(sys.argv[3]) or None)
    out = {"route": r.data if hasattr(r, "data") else r}
    pour = sys.argv[4] if len(sys.argv) > 4 else ""
    if pour:   # Copper's 2-layer flow: the ground net is left to a pour on both layers, stitched
        p = pcb_tools.pcb_pour(project=sys.argv[2], net=pour, layers=["F.Cu", "B.Cu"], stitch=True, render=False)
        out["pour"] = p.data if hasattr(p, "data") else p
except Exception as exc:
    out = {"error": f"{type(exc).__name__}: {exc}"[:800]}
out["seconds"] = round(time.time() - t0, 1)
print("COPPER_RESULT " + json.dumps(out, default=str))
