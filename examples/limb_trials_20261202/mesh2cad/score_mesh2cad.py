"""Score mesh2cad's STEP output for each HS-ARM-A printed part against HS's original STEP (ground truth)."""
import json, sys, os, time
import cadquery as cq
W, O = sys.argv[1], sys.argv[2]
parts = ["base_housing", "turntable", "upper_arm", "forearm", "wrist", "gripper_base", "gripper_jaw"]
rows = []
for p in parts:
    row = {"part": p}
    ref = cq.importers.importStep(f"{W}/projects/hs-arm-a/print/{p}.step").val()
    row["ref_volume_mm3"] = round(ref.Volume(), 1)
    out = f"{O}/{p}.step"
    log = open(f"{O}/{p}.log").read() if os.path.exists(f"{O}/{p}.log") else ""
    row["log_tail"] = log.strip().splitlines()[-1][:200] if log.strip() else ""
    if not os.path.exists(out) or os.path.getsize(out) == 0:
        row["status"] = "no STEP written"; rows.append(row); continue
    got = cq.importers.importStep(out).val()
    row["valid_solid"] = bool(got.isValid())
    row["solids"] = len(got.Solids())
    row["volume_mm3"] = round(got.Volume(), 1)
    row["volume_error_pct"] = round(100 * (got.Volume() - ref.Volume()) / ref.Volume(), 2)
    rb, gb = ref.BoundingBox(), got.BoundingBox()
    row["bbox_max_dev_mm"] = round(max(abs(rb.xmin-gb.xmin), abs(rb.xmax-gb.xmax), abs(rb.ymin-gb.ymin), abs(rb.ymax-gb.ymax), abs(rb.zmin-gb.zmin), abs(rb.zmax-gb.zmax)), 3)
    # Overlap by point sampling (B-rep booleans between near-identical solids are unreliable in OCC).
    import random
    from cadquery import Vector
    random.seed(7)
    bb = ref.BoundingBox(); bb2 = got.BoundingBox()
    lo = [min(bb.xmin, bb2.xmin), min(bb.ymin, bb2.ymin), min(bb.zmin, bb2.zmin)]
    hi = [max(bb.xmax, bb2.xmax), max(bb.ymax, bb2.ymax), max(bb.zmax, bb2.zmax)]
    both = either = 0
    N = 6000
    for _ in range(N):
        pt = Vector(*(random.uniform(a, b) for a, b in zip(lo, hi)))
        a = ref.isInside(pt, 1e-6); b = got.isInside(pt, 1e-6)
        both += a and b; either += a or b
    row["iou_sampled"] = round(both / either, 4) if either else None
    row["iou_samples"] = N
    row["cadquery_script"] = os.path.exists(f"{O}/{p}.py")
    row["status"] = "converted"
    rows.append(row)
json.dump({"tool": "mesh2cad 0.35.0", "ground_truth": "projects/hs-arm-a/print/*.step (HS's own CadQuery output)", "input": "projects/hs-arm-a/print/*.stl", "rows": rows}, open(f"{O}/score.json", "w"), indent=1)
for r in rows: print({k: v for k, v in r.items() if k != "log_tail"}, "|", r.get("log_tail", "")[:90])
