"""A third reader settles a limit only where the patterns and the second reader both read it and differ."""
from __future__ import annotations

import json
from pathlib import Path

from hardware_splicer import prompt_to_job as ptj

RECORD = Path(__file__).resolve().parents[1] / "docs/status/generated/request-reading-batch3-20261219"
REQUESTS = {r["id"]: r for r in json.loads((RECORD / "requests.json").read_text(encoding="utf-8"))}
SECOND = json.loads((RECORD / "second_reader_sonnet.json").read_text(encoding="utf-8"))
BOBA = "boba-pearl-rinsing-spinner"  # patterns read the 45 C rinse water as the room; the second reader read 39 C


def _reading(*facts: dict) -> dict:
    return {"ran": True, "facts": list(facts)}


def _room(value: float, quote: str) -> dict:
    return {"kind": "ambient", "quote": quote, "what": "highest room temperature", "value": value, "unit": "C"}


def _job(tmp_path, tiebreak, calls: list | None = None, job: str = BOBA) -> tuple[dict, dict, str]:
    def third(text: str) -> dict:
        if calls is not None:
            calls.append(text)
        return tiebreak

    res = ptj.scaffold_job(REQUESTS[job]["request"], tmp_path / "job", name=job, verify_mutants=False,
                           reader=lambda text: SECOND[job]["reading"], tiebreak=third if tiebreak is not None else None)
    saved = json.loads((tmp_path / "job" / "request_reading.json").read_text(encoding="utf-8"))
    return res, saved, (tmp_path / "job" / "brief.md").read_text(encoding="utf-8")


def test_without_a_third_reader_the_patterns_figure_stays_and_the_row_is_open(tmp_path):
    res, _saved, _brief = _job(tmp_path, None)
    assert res["constraints"]["ambient_c"]["value"] == 45.0
    assert "ambient_c" in res["request_reading"]["open"] and res["request_reading"]["adopted"] == []


def test_a_looser_figure_two_readers_agree_on_is_shown_first_and_changes_nothing_enforced(tmp_path):
    """The key says the cart's 39 C is right and the patterns' 45 C wrong. HS still does not loosen on two models'
    word: they can be wrong together, and a hotter room is the harder ask."""
    res, saved, brief = _job(tmp_path, _reading(_room(39.0, "cart gets to 39 C at noon")))
    assert res["constraints"]["ambient_c"]["value"] == 45.0
    assert res["request_reading"]["adopted"] == [] and "ambient_c" in res["request_reading"]["open"]
    assert "Confirm these first: two readers of three read a looser limit" in brief
    assert "two readers read 39.0" in brief and brief.count("cart gets to 39 C at noon") >= 2
    assert "the patterns read 45.0, which stays enforced" in brief
    assert saved["third_reading"]["ran"] is True


def test_a_harder_figure_two_readers_agree_on_replaces_the_patterns_and_the_brief_shows_both_quotes(tmp_path):
    job = "mushroom-spawn-bag-sealer"
    request = REQUESTS[job]["request"]
    plain = ptj.scaffold_job(request, tmp_path / "plain", name=job, verify_mutants=False)
    was = plain["constraints"]["max_load_w"]["value"]
    quote = next(line for line in request.splitlines() if "10 A" in line or "10A" in line)
    harder = {"kind": "power_limit", "quote": quote, "what": "most it may draw", "value": 10.0, "unit": "W"}
    second = {"ran": True, "facts": [harder]}
    res = ptj.scaffold_job(request, tmp_path / "job", name=job, verify_mutants=False,
                           reader=lambda text: second, tiebreak=lambda text: second)
    limit = res["constraints"]["max_load_w"]
    assert was > 10.0 and limit["value"] == 10.0 and limit["source"].startswith("two readers of three")
    assert limit["replaces"]["value"] == was, "what the patterns read is kept on record"
    assert res["request_reading"]["adopted"] == ["max_load_w"]
    brief = (tmp_path / "job" / "brief.md").read_text(encoding="utf-8")
    assert "a third reader settled it" in brief and brief.count(quote) >= 2


def test_a_third_reader_that_gives_the_patterns_figure_closes_the_row_and_changes_nothing(tmp_path):
    res, _saved, brief = _job(tmp_path, _reading(_room(45.0, "rinsing water is 45 C")))
    assert res["constraints"]["ambient_c"]["value"] == 45.0
    assert res["request_reading"]["adopted"] == [] and "ambient_c" not in res["request_reading"]["open"]
    assert "a third reader gave the patterns' figure. Nothing changed" in brief


def test_a_third_reader_that_gives_a_third_figure_or_nothing_leaves_the_row_open(tmp_path):
    res, _saved, brief = _job(tmp_path / "a", _reading(_room(12.0, "we run off a 12v deep cycle battery")))
    assert res["constraints"]["ambient_c"]["value"] == 45.0 and "ambient_c" in res["request_reading"]["open"]
    assert "so no two agree" in brief
    res, _saved, _brief = _job(tmp_path / "b", _reading())
    assert res["constraints"]["ambient_c"]["value"] == 45.0 and "ambient_c" in res["request_reading"]["open"]
    res, _saved, _brief = _job(tmp_path / "c", {"ran": False, "why": "no model answered", "facts": []})
    assert res["constraints"]["ambient_c"]["value"] == 45.0 and "ambient_c" in res["request_reading"]["open"]


def test_a_third_readers_figure_that_is_not_in_the_requests_words_counts_for_nothing(tmp_path):
    res, saved, _brief = _job(tmp_path, _reading(_room(39.0, "the cart reaches 39 C in the afternoon")))
    assert res["constraints"]["ambient_c"]["value"] == 45.0 and "ambient_c" in res["request_reading"]["open"]
    assert saved["third_reading"]["dropped"], "HS checks the third reader's words against the request itself"


def test_the_third_reader_is_not_asked_when_the_first_two_do_not_differ(tmp_path):
    calls: list = []
    job = "glass-vial-label-roller"  # the second reader only adds a budget the patterns did not read
    res, saved, _brief = _job(tmp_path, _reading(), calls, job=job)
    assert calls == [] and "third_reading" not in saved
    assert res["request_reading"]["adopted"] == ["budget_usd"]


def test_the_supply_rail_is_never_taken_from_readers_however_many_agree(tmp_path):
    job = "bonsai-wire-bender-jig"
    plain = ptj.scaffold_job(REQUESTS[job]["request"], tmp_path / "plain", name=job, verify_mutants=False)
    second = SECOND[job]["reading"]
    res, _saved, _brief = _job(tmp_path, second, job=job)
    for field in ("rail_v", "mains_v"):
        assert res["constraints"].get(field) == plain["constraints"].get(field)
    assert not {"rail_v", "mains_v"} & set(res["request_reading"]["adopted"])
