import json, sys, collections
sys.path.insert(0, ".")
from fcmcp import FC
S = sys.argv[1]; fc = FC(S)
for step in sys.argv[2:]:
    fc.call("execute", {"command": "geometry.open", "params": {"path": step, "model": "new"}})
    b = fc.call("execute", {"command": "geometry.bodies", "params": {}})["out"][0]
    pts = collections.defaultdict(list)
    for v in b["vertices"]:
        for f in v["name"].split("|"): pts[f.split("~")[0]].append(v["point"])
    print("##", step.split("/projects/")[-1], "bbox", [[round(c, 1) for c in p] for p in b["bbox"]], "faces", len(b["faces"]))
    for f in sorted(pts, key=lambda s: int(s.split(":")[-1])):
        P = pts[f]; r = lambda i: "%.1f..%.1f" % (min(p[i] for p in P), max(p[i] for p in P))
        print(" ", f.split(":")[-1], "x", r(0), "y", r(1), "z", r(2))
