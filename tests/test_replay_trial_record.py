"""The replay trial record: its frozen outputs still match their digests, and its cases keep the answers out."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

RECORD = Path(__file__).resolve().parents[1] / "examples/replay_trial_20261206"


def test_frozen_outputs_match_the_digests_taken_before_the_answers_were_opened():
    lines = (RECORD / "run/outputs.sha256").read_text().splitlines()
    assert len(lines) == 6
    for line in lines:
        digest, name = line.split()
        assert hashlib.sha256((RECORD / "run" / name).read_bytes()).hexdigest() == digest, name


def test_intakes_carry_no_outcome_and_every_case_has_a_sealed_answer():
    cases = sorted(path.parent.name for path in (RECORD / "cases").glob("*/intake.json"))
    assert cases == ["case01", "case02", "case03", "case04"]
    for case in cases:
        intake = json.loads((RECORD / "cases" / case / "intake.json").read_text())
        sealed = json.loads((RECORD / "sealed" / case / "sealed_outcome.json").read_text())
        text = json.dumps(intake).lower()
        assert sealed["build_url"].lower() not in text
        for word in ("first_attempt", "outcome", "worked", "failed", "v2", "revised"):
            assert word not in text, (case, word)
        assert {"what_was_built", "outcome", "measurements_that_mattered"} <= set(sealed)


def test_the_record_says_what_it_is_and_what_it_found():
    text = (RECORD / "README.md").read_text()
    assert "not physical proof" in text and "could not take any of the four real joints" in text
    assert "cannot be reported as blind again" in text
