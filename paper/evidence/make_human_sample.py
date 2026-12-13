"""Draw the 30-case sample for an outside electrical engineer to check by hand (seeded, so it can be redrawn exactly).

17 from held-out set 3 (real bug-fix commits): 8 the model read alone caught, 3 it caught along with other checkers,
4 nobody caught, 2 only other checkers caught. The engineer answers: is the fix commit a real wiring defect, and does
the model read's finding on the buggy board name it?
13 from the blind sets (unknown boards, no answer key): 7 findings the AI judge called real defects, 6 the model said were
defects but the AI judge called harmless or not a defect. The engineer answers: real defect, harmless, or can't tell.
"""
import json, glob, random
from pathlib import Path
R = random.Random(20261213)
HERE = Path(__file__).resolve().parent
KEPT = Path("/home/phyrexian/Downloads/llm_automation/project_portfolio/Hardware-Splicer/.cache/hardware-splicer/kept-20261206/heldout3/hardware-splicer/heldout3")
b = json.loads((HERE / "../../examples/schematic_bug_benchmark/heldout3_benchmark_20261206.json").read_text())
cases = list(enumerate(b["cases"]))
v = lambda c: c["verdict"]
others = lambda c: "C" in (v(c)["kicad_erc"], v(c)["kicad_happy"], v(c)["hs_review_current"])
groups = {
    "model_only_caught": [x for x in cases if v(x[1])["hs_model_read"] == "C" and not others(x[1])],
    "model_and_others_caught": [x for x in cases if v(x[1])["hs_model_read"] == "C" and others(x[1])],
    "nobody_caught": [x for x in cases if v(x[1])["hs_model_read"] != "C" and not others(x[1])],
    "others_only_caught": [x for x in cases if v(x[1])["hs_model_read"] != "C" and others(x[1])],
}
take = {"model_only_caught": 8, "model_and_others_caught": 3, "nobody_caught": 4, "others_only_caught": 2}
rows = []
for g, n in take.items():
    for i, c in sorted(R.sample(groups[g], n)):
        mr = sorted(KEPT.glob(f"model_review/{i:02d}_*.before.frozen.json"))
        found = [f.get("title") for f in json.loads(mr[0].read_text()).get("findings", [])] if mr else []
        rows.append({"sample": len(rows) + 1, "source": "held-out 3", "group": g, "case": i, "repo": c["repo"],
                     "fix_commit": c["fix_commit"], "parent": c["parent"], "schematic": c["root_schematic"],
                     "bug_as_fixed": c["bug_class"], "model_findings_on_buggy_board": found,
                     "check": "Is the fix a real wiring defect? Does any model finding name it?"})
blind = []
for f in sorted(glob.glob(str(HERE / "blind_sets/*/judging/scored_rows.json"))):
    for r in json.loads(Path(f).read_text()):
        blind.append((Path(f).parents[1].name, r))
real = [x for x in blind if x[1].get("judge") == "real defect"]
dismissed = [x for x in blind if x[1].get("judge") in ("not a defect", "harmless by design") and "defect" in str(x[1].get("hs", "")) and "not" not in str(x[1].get("hs", ""))]
for label, pool, n in (("ai_judge_real", real, 7), ("model_says_defect_ai_judge_no", dismissed, 6)):
    for s, r in R.sample(pool, n):
        rows.append({"sample": len(rows) + 1, "source": "blind set", "group": label, "set": s, "board": r.get("board"),
                     "finding_id": r.get("id"), "finding": r.get("title"), "hs_said": r.get("hs"), "ai_judge_said": r.get("judge"),
                     "check": "Real defect, harmless, or can't tell from the schematic?"})
(HERE / "human_check_sample.json").write_text(json.dumps({"seed": 20261213, "pools": {k: len(v) for k, v in groups.items()} |
    {"ai_judge_real": len(real), "model_says_defect_ai_judge_no": len(dismissed)}, "rows": rows}, indent=1))
print(len(rows), {k: len(v) for k, v in groups.items()}, len(real), len(dismissed))
