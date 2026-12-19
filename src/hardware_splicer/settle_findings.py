"""Settle every upheld model-read finding in a folder of boards, and score the verdicts against judged answers.

    PYTHONPATH=src python -m hardware_splicer.settle_findings BOARDS_DIR --out RESULT.json [--answers ADJUDICATION.json] [--jobs 3]

BOARDS_DIR holds one folder per board with board.net (KiCad netlist), review.json or review.frozen.json (a model read),
optionally board.kicad_pcb, and meta.json ({"repo", "ref"}). Each upheld finding is checked against the PCB and then
settled by finding_evidence.settle. With --answers (a list of {"board", "finding", "verdict"} as in
examples/schematic_bug_benchmark/shipped_board_adjudication_20261207.json), the result says how often HS's own verdict
matches the judged one.
"""
from __future__ import annotations

import argparse
import concurrent.futures
import json
import sys
from pathlib import Path

from . import finding_evidence as fe
from .kicad_board_check import board_view, check_finding
from .kicad_design_review import parse_netlist

# A judged verdict and the HS verdict that agrees with it.
AGREES = {"real defect": {"confirmed defect"},
          "real in schematic, not in the built board": {"schematic only"},
          "true but harmless by design": {"harmless by design"},
          "false positive": {"not on the board", "not a defect"}}


def _review(folder: Path) -> dict:
    for name in ("review.json", "review.frozen.json"):
        if (folder / name).is_file():
            return json.loads((folder / name).read_text())
    return {}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("boards", type=Path)
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--answers", type=Path)
    ap.add_argument("--jobs", type=int, default=3)
    ap.add_argument("--model", default="sonnet")
    ap.add_argument("--all", action="store_true", help="also settle findings the board check moved to schematic only")
    ap.add_argument("--facts-index", type=Path, help="optional part_facts_index JSON to persist verified manufacturer quotes")
    a = ap.parse_args(argv)

    work = []
    for folder in sorted(p for p in a.boards.iterdir() if (p / "board.net").is_file()):
        model = parse_netlist((folder / "board.net").read_text(encoding="utf-8", errors="replace"))
        board = board_view(folder / "board.kicad_pcb") if (folder / "board.kicad_pcb").is_file() else None
        meta = json.loads((folder / "meta.json").read_text()) if (folder / "meta.json").is_file() else {}
        for finding in _review(folder).get("findings") or []:
            # A finding the second look disputed is settled too: on shipped boards half of those withdrawals were real
            # defects, and evidence is a better judge than the model's doubt.
            if finding.get("standing") not in ("upheld", "disputed") and not a.all:
                continue
            check = check_finding(finding, model["components"], board, model["nets"]) if board else None
            work.append((folder.name, finding, model, check, meta))

    def one(item):
        name, finding, model, check, meta = item
        settled = fe.settle(finding, model=model, board_check=check, repo=meta.get("repo"), ref=meta.get("ref"),
                            model_name=a.model)
        return {"board": name, "standing": finding.get("standing"), "components": finding.get("components") or [], **settled}

    with concurrent.futures.ThreadPoolExecutor(max_workers=max(1, a.jobs)) as pool:
        rows = list(pool.map(one, work))

    if a.facts_index:
        from . import part_facts_index as pfi

        idx = pfi.load_index(a.facts_index)
        models_by_board = {name: model for name, _finding, model, _check, _meta in work}
        for row in rows:
            m = models_by_board.get(row["board"]) or {}
            pfi.ingest_settled_review(idx, [row], components=m.get("components"))
        pfi.save_index(idx, a.facts_index)

    result = {"schema": "hardware_splicer.settled_findings.v1", "boards": str(a.boards.name), "findings": rows,
              "verdicts": {v: sum(r["verdict"] == v for r in rows) for v in fe.FINAL_VERDICTS}}
    if a.answers:
        answers = json.loads(a.answers.read_text())
        answers = answers.get("findings", answers) if isinstance(answers, dict) else answers
        import re

        def words(text: str) -> set[str]:
            return set(re.findall(r"[a-z0-9]{3,}", str(text).lower()))

        scored = []
        for row in rows:
            # the judged row on the same board whose wording overlaps the finding's title most
            same = [r for r in answers if r["board"] == row["board"]]
            if not same:
                continue
            best = max(same, key=lambda r: len(words(r["finding"]) & words(row["title"])))
            expected = best["verdict"]
            scored.append({"board": row["board"], "title": row["title"], "judged": expected, "hs": row["verdict"],
                           "agrees": row["verdict"] in AGREES.get(expected, set())})
        result["score"] = {"compared": len(scored), "agree": sum(s["agrees"] for s in scored), "rows": scored}
    a.out.write_text(json.dumps(result, indent=1, ensure_ascii=False) + "\n")
    print(json.dumps({"verdicts": result["verdicts"], **({"agree": f"{result['score']['agree']} of {result['score']['compared']}"}
                                                         if a.answers else {})}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
