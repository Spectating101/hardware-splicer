"""The shipped-board adjudication record: every finding has evidence, and the totals match the rows."""
from __future__ import annotations

import collections
import json
from pathlib import Path

RECORD = Path(__file__).resolve().parents[1] / "examples/schematic_bug_benchmark/shipped_board_adjudication_20261207.json"


def test_totals_match_the_rows_and_every_finding_carries_its_evidence():
    record = json.loads(RECORD.read_text())
    rows = record["findings"]
    assert len(rows) == 8
    counted = collections.Counter(row["verdict"] for row in rows)
    assert {k: v for k, v in record["verdicts"].items() if v} == dict(counted)
    for row in rows:
        assert row["schematic_evidence"] and row["datasheet_evidence"] and row["confidence"] in ("high", "medium", "low")
        assert row["second_judge_verdict"]
    assert sum(row["judges_agree"] for row in rows) == 7
    assert "no maintainer has been contacted" in record["limits"]
