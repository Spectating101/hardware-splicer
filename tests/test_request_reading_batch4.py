"""Batch 4 (requests written to make the readers disagree): what the tie-break enforces and what it only shows."""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from hardware_splicer import prompt_to_job as ptj

RECORD = Path(__file__).resolve().parents[1] / "docs/status/generated/request-reading-batch4-20261219"
REQUESTS = {r["id"]: r for r in json.loads((RECORD / "requests.json").read_text(encoding="utf-8"))}
SECOND = json.loads((RECORD / "second_reader_sonnet.json").read_text(encoding="utf-8"))
THIRD = json.loads((RECORD / "third_reader_haiku.json").read_text(encoding="utf-8"))


def _job(tmp_path, job: str) -> tuple[dict, str]:
    res = ptj.scaffold_job(REQUESTS[job]["request"], tmp_path / job, name=job, verify_mutants=False,
                           reader=lambda text: SECOND[job]["reading"], tiebreak=lambda text: THIRD[job]["reading"])
    return res, (tmp_path / job / "brief.md").read_text(encoding="utf-8")


def test_a_stated_power_limit_two_readers_agree_on_replaces_the_breakers_arithmetic(tmp_path):
    """"110 V mains, 10 A circuit, max draw 120 W": the patterns enforced 1100 W. Two readers read 120 W, the harder
    ask, so it is enforced."""
    res, brief = _job(tmp_path, "nori-sheet-humidity-box")
    limit = res["constraints"]["max_load_w"]
    assert limit["value"] == 120.0 and limit["replaces"]["value"] == 1100.0
    assert "max_load_w" in res["request_reading"]["adopted"] and "a third reader settled it" in brief


@pytest.mark.parametrize("job,field,patterns", [
    ("tofu-press-screw-jack", "max_dims_mm", [600.0, 450.0, 400.0]),
    ("dragonfruit-uv-crate-sterilizer", "max_dims_mm", [400.0, 300.0, 200.0]),
    ("sesame-paste-stirrer-arm", "budget_ntd", 11.0),
    ("cassava-starch-sifter-lid", "budget_ntd", 8800.0),
])
def test_a_looser_figure_two_readers_agree_on_is_shown_first_and_not_enforced(tmp_path, job, field, patterns):
    """On each of these the two readers give the key's value and the patterns are wrong. HS still keeps the patterns'
    tighter figure until a person confirms: seven agreeing rows do not show two models are never wrong together."""
    res, brief = _job(tmp_path, job)
    value = res["constraints"][field]["value"]
    assert (sorted(value, reverse=True) if isinstance(value, list) else value) == patterns
    assert field in res["request_reading"]["open"] and field not in res["request_reading"]["adopted"]
    assert "Confirm these first: two readers of three read a looser limit" in brief


def test_no_majority_leaves_the_row_open(tmp_path):
    res, brief = _job(tmp_path, "aquarium-brine-shrimp-hatcher")
    assert res["constraints"]["budget_ntd"]["value"] == 9.0 and "budget_ntd" in res["request_reading"]["open"]
    assert "so no two agree" in brief
