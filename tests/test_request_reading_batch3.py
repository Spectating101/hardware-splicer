"""Forms the third unseen batch showed HS could not convert (19 Dec 2026). The batch's first-read scores are in its
archive's README; these tests hold the fixes, they do not measure unseen reading."""
from __future__ import annotations

import json
from pathlib import Path

from hardware_splicer import prompt_to_job as ptj
from hardware_splicer import request_reader

ARCHIVE = Path(__file__).resolve().parents[1] / "docs/status/generated/request-reading-batch3-20261219"
REQUESTS = {r["id"]: r["request"] for r in json.loads((ARCHIVE / "requests.json").read_text(encoding="utf-8"))}
RECORDED = json.loads((ARCHIVE / "second_reader_sonnet.json").read_text(encoding="utf-8"))


def _rows(job: str) -> list[dict]:
    """Everything the model said on first read: the facts HS kept then and the rows it dropped."""
    reading = RECORDED[job]["reading"]
    return reading["facts"] + [d["row"] for d in reading["dropped"] if isinstance(d.get("row"), dict)]


def _limits(job: str) -> dict:
    kept, _ = request_reader.verify(REQUESTS[job], _rows(job))
    constraints, unreadable = request_reader.normalise(kept)
    assert not [u for u in unreadable if "fact" in u], unreadable
    return {k: v["value"] for k, v in constraints.items()}


def test_a_thousands_k_is_the_figure_the_client_wrote() -> None:
    assert _limits("mushroom-spawn-bag-sealer")["budget_ntd"] == 8500.0     # "probly around NT$8.5k max"
    kept, dropped = request_reader.verify("Budget about NT$12k.", [
        {"kind": "budget", "quote": "Budget about NT$12k", "value": 12000, "unit": "NT$"},
        {"kind": "budget", "quote": "Budget about NT$12k", "value": 1200, "unit": "NT$"}])
    assert [f["value"] for f in kept] == [12000.0] and len(dropped) == 1, "only the figure the words give"


def test_a_number_written_as_a_word_is_a_figure() -> None:
    kept, _ = request_reader.verify(REQUESTS["glass-vial-label-roller"], _rows("glass-vial-label-roller"))
    assert [f["value"] for f in kept if f["quote"] == "misses three vials in a row"] == [3.0]
    kept, dropped = request_reader.verify("Count out a dozen leaves, or half a kilo.", [
        {"kind": "setpoint", "quote": "Count out a dozen leaves", "value": 12, "unit": "leaves", "role": "target"},
        {"kind": "setpoint", "quote": "half a kilo", "value": 0.5, "unit": "kilo", "role": "target"},
        {"kind": "setpoint", "quote": "Count out a dozen leaves", "value": 13, "unit": "leaves", "role": "target"}])
    assert [f["value"] for f in kept] == [12.0, 0.5] and len(dropped) == 1


def test_a_size_with_a_unit_for_each_side_is_converted_side_by_side() -> None:
    assert _limits("coconut-husk-fiber-comber")["max_dims_mm"] == [800.0, 500.0, 420.0]   # "0.8 m by 500 mm by 420 mm"
    _, unreadable = request_reader.normalise([{"kind": "size", "quote": "q", "value": [1.0, 2.0, 3.0], "unit": "m, mm"}])
    assert unreadable and "not known" in unreadable[0]["why"], "two units for three sides is not guessed at"


def test_a_size_given_in_one_or_two_sides_reaches_the_designer_and_is_not_enforced(tmp_path) -> None:
    job = "mushroom-spawn-bag-sealer"

    def reader(text: str) -> dict:
        return {**RECORDED[job]["reading"], "facts": _rows(job)}

    res = ptj.scaffold_job(REQUESTS[job], tmp_path / job, name=job, verify_mutants=False, reader=reader)
    assert "max_dims_mm" not in res["request_reading"]["adopted"]
    brief = (tmp_path / job / "brief.md").read_text(encoding="utf-8")
    assert "not in a form HS can enforce" in brief
    assert '"needs to fit thru a 60 cm hatchway"' in brief and '"sit on a 35 cm deep bench"' in brief


def test_the_patterns_wrong_readings_stay_enforced_and_open_when_the_second_reader_differs(tmp_path) -> None:
    """Known and deliberate: HS does not pick between two readers. The brief shows both."""
    job = "boba-pearl-rinsing-spinner"
    res = ptj.scaffold_job(REQUESTS[job], tmp_path / job, name=job, verify_mutants=False,
                           reader=lambda text: RECORDED[job]["reading"])
    assert res["constraints"]["ambient_c"]["value"] == 45.0 and "ambient_c" in res["request_reading"]["open"]
    brief = (tmp_path / job / "brief.md").read_text(encoding="utf-8")
    assert "`ambient_c`: the patterns read 45.0, the second reader 39.0" in brief
