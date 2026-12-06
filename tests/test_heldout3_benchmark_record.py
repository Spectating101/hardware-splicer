"""The third held-out checker benchmark keeps its tallies equal to its judged cases and its cases file equal to its records."""

import json
from pathlib import Path

DIR = Path(__file__).resolve().parents[1] / "examples/schematic_bug_benchmark"
RECORD = DIR / "heldout3_benchmark_20261206.json"
CASES = DIR / "heldout3_cases_20261206.json"
EARLIER = ("fix_commit_benchmark_20261125.json", "heldout_benchmark_20261127.json")


def test_tallies_match_the_cases():
    record = json.loads(RECORD.read_text(encoding="utf-8"))
    assert record["role"] == "held_out_3"
    cases = record["cases"]
    assert record["cases_judged"] == len(cases) and record["excluded_count"] == len(record["excluded"])
    for checker, counts in record["tally"].items():
        assert counts["caught"] == sum(c["verdict"][checker] == "C" for c in cases), checker
    assert record["caught_by_any"] == sum(any(v == "C" for v in c["verdict"].values()) for c in cases)
    assert all(e["reason"] for e in record["excluded"])
    for c in cases:
        assert c["evidence"] and c["bug_class"] and set(c["verdict"]) == set(record["tally"])
        assert set(c.get("caught_finding", {})) == {k for k, v in c["verdict"].items() if v == "C"}


def test_no_repository_from_an_earlier_record_and_cases_file_covers_every_run_case():
    record = json.loads(RECORD.read_text(encoding="utf-8"))
    earlier = set()
    for name in EARLIER:
        old = json.loads((DIR / name).read_text(encoding="utf-8"))
        earlier |= {c["repo"].lower() for key in ("cases", "excluded") for c in old.get(key, [])}
    ours = {c["repo"].lower() for key in ("cases", "excluded") for c in record[key]}
    assert not ours & earlier
    runnable = {c["sha"] for c in json.loads(CASES.read_text(encoding="utf-8"))}
    assert {c["fix_commit"] for c in record["cases"]} <= runnable
