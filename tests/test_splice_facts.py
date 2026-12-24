"""What HS's map knows of the very device a person has reaches the brief, the lines HS assumed, and the tests a parts list is held to."""
from __future__ import annotations

import copy
import json

import pytest

from hardware_splicer import agent_job, builds, idea_reader, splice_facts, splice_lines, splice_map

GOAL = "A small box that runs a Xiaomi 11 Lite 5G without its battery, from a 12 V adapter. It gives the phone 4.0 V up to 3 A."
HAVE = [{"name": "Xiaomi 11 Lite 5G", "condition": "dead"}]
LINE = {"part_number": "PHONE", "item": "the phone, without its battery", "qty": 1, "origin": "salvaged", "owned": "own-1", "unit_price_ntd": 0,
        "modules": ["main_board", "charging_board", "display", "sim_board", "antennas", "fingerprint_key"], "leaves_out": ["battery"], "meets": [
            {"module": "main_board", "need": "power", "at": "battery connector", "by": "BUCK-1", "v": 4.05, "a": 3.2, "how": "through fuse and lead", "in_the_way": [{"part": "FUSE-1", "mohm": 30}, {"part": "LEAD-1", "mohm": 25}]},
            {"module": "main_board", "need": "signal", "at": "identity contact", "by": "R-ID", "ohm": 7500, "how": "from that contact to minus"}]}
BOM = [LINE, {"part_number": "BUCK-1", "item": "step-down converter, set to 4.05 V"}, {"part_number": "FUSE-1", "item": "fuse 4 A"}, {"part_number": "LEAD-1", "item": "battery lead 10 cm"},
       {"part_number": "RELAY-1", "item": "relay 5 V, 10 A"}, {"part_number": "R-ID", "item": "resistor 7.5k 1 %"}]


@pytest.fixture
def owned():
    return builds.owned_things(HAVE, GOAL)


def _held(owned, change=None):
    bom = copy.deepcopy(BOM)
    if change:
        change(bom)
    fails, open_ = splice_facts.check(bom, owned)
    return " | ".join(f[0] for f in fails), " | ".join(o[1] for o in open_)


@pytest.mark.parametrize("name, model", [
    ("Xiaomi 11 Lite 5G", "Xiaomi 11 Lite 5G (renoir)"), ("小米 11 Lite 5G", "Xiaomi 11 Lite 5G (renoir)"), ("Mi 11 Lite 5G cracked", "Xiaomi 11 Lite 5G (renoir)"),
    ("Xiaomi 11 Lite 5G NE", ""), ("Xiaomi 11 Lite", ""), ("Redmi Note 9", ""), ("Galaxy S8+", ""), ("Galaxy S8 cracked", "Samsung Galaxy S8")])
def test_figures_of_a_model_are_for_that_model_only(name, model):
    assert splice_facts.model_of(splice_map.maps()["phone-android-cracked"], name) == model


def test_the_brief_holds_the_figures_the_source_and_what_is_never_done(owned):
    said = splice_facts.section(owned)
    for word in ("3.6 and 4.45 V", "2 to 14 kohm", "renoir", "Not known", "NT$600", "Never cut", "adb shell", "maker's own papers or firmware", "https://"):
        assert word in said, word


def test_another_phone_gets_no_figure_of_this_one():
    owned = builds.owned_things([{"name": "Redmi Note 9", "condition": ""}], "Run my Redmi Note 9 without its battery.")
    got = owned["things"][0]["inside"]
    assert got["leaves_out"] == ["battery"] and got["holds"] == [] and "not known" in splice_facts.section(owned)


@pytest.mark.parametrize("goal, gone", [
    (GOAL, ["battery"]), ("Use my phone as a clock on the wall", []), ("Run my phone without its battery and rear cameras", ["battery", "rear_cameras"]), ("A stand for my phone, no glue and no tools", []),
    ("讓手機在沒有電池時運作", ["battery"])])
def test_what_the_request_leaves_out(goal, gone):
    assert splice_facts.left_out(splice_map.maps()["phone-android-cracked"], "phone", goal) == gone


def test_without_means_the_device_it_is_said_of():
    owned = builds.owned_things([{"name": "ThinkPad X230", "condition": ""}, {"name": "Xiaomi 11 Lite 5G", "condition": ""}], "The laptop feeds the Xiaomi 11 Lite 5G, which runs without its battery.")
    laptop, phone = owned["things"]
    assert not (laptop.get("inside") or {}).get("leaves_out") and phone["inside"]["leaves_out"] == ["battery"]


def test_a_design_inside_the_limits_holds_and_says_what_it_did_not_count(owned):
    fails, open_ = _held(owned)
    assert fails == "" and "RELAY-1" in open_


def _drop(bom):
    bom[0]["meets"][0]["in_the_way"].append({"part": "RELAY-1", "mohm": 100})


@pytest.mark.parametrize("change, says", [
    (_drop, "only 3.50 V are left"),
    (lambda b: b[0]["meets"][0].update(v=4.4), "can get 4.49 V"),
    (lambda b: b[0]["meets"][0].update(a=2.0), "gives 2 A"),
    (lambda b: b[0]["meets"][0].pop("in_the_way"), "in_the_way"),
    (lambda b: b[0]["meets"][0]["in_the_way"][0].update(mohm=0), "above 0"),
    (lambda b: b[0]["meets"].pop(1), "no resistor is given"),
    (lambda b: b[0]["meets"][1].update(ohm=100000), "outside 2000 to 14000"),
    (lambda b: b[0]["meets"][1].update(by="R-NOT-THERE"), "is no part of the list"),
    (lambda b: b[5].update(item="resistor 100k"), "100000 ohm in the parts list"),
    (lambda b: b[5].update(item="a resistor"), "no stated value"),
    (lambda b: b[0].update(leaves_out=[]), "no line of the parts list"),
    (lambda b: b.pop(0), "no line of the parts list")])
def test_a_design_outside_them_fails_and_says_by_how_much(owned, change, says):
    assert says in _held(owned, change)[0]


def test_the_jobs_own_suite_reads_the_limits(owned, tmp_path):
    (tmp_path / "owned.json").write_text(json.dumps(owned), encoding="utf-8")
    bom = copy.deepcopy(BOM)
    bom[0]["meets"].pop(1)
    assert any("no resistor is given" in f for f in map(str, splice_lines.for_acceptance(tmp_path, bom)[0]))


def test_what_hs_understood_shows_them_as_assumed_with_their_source_and_the_person_rules():
    idea = {"ran": True, "lines": [{"id": "a1", "en": "It has a switch.", "says": "It has a switch.", "from": "assumed", "why": "usual"}], "questions": []}
    req = {"goal": GOAL, "have": HAVE, "budget_ntd": 600}
    got = builds.with_devices(idea, req)
    mine = {r["id"]: r for r in got["lines"] if r.get("inside")}
    assert "2 to 14 kohm" in mine["own-1-d2"]["en"] and mine["own-1-d2"]["from"] == "assumed" and "HS's map" in mine["own-1-d2"]["why"] and mine["own-1-d2"]["pages"]
    assert builds.with_devices(got, req) == got
    # its prices are no budget and its limits no wish
    assert "NT$" not in idea_reader.request_text(GOAL, got) and "It has a switch" in idea_reader.request_text(GOAL, got)
    changed = idea_reader.change(got, {"own-1-d1": "The phone gets 4.2 V.", "own-1-d2": ""})
    assert builds.owned_things(HAVE, GOAL, changed)["things"][0]["inside"]["holds"] == [] and "4.2 V" in idea_reader.request_text(GOAL, changed)
    assert len(builds.owned_things(HAVE, GOAL, got)["things"][0]["inside"]["holds"]) == 2


def test_a_device_only_the_request_names_counts_and_hs_says_that_it_assumes_the_person_has_it():
    owned = builds.owned_things([], GOAL)
    assert owned["things"][0]["name"] == "Xiaomi 11 Lite 5G" and owned["things"][0]["inside"]["leaves_out"] == ["battery"]
    assert "You have the Xiaomi 11 Lite 5G already." == splice_facts.lines(owned["things"][0])[0]["en"]
    assert builds.owned_things([], "A lamp that lights when I press a button.")["things"] == []


def test_whoever_reads_the_request_knows_them_and_does_not_guess_another_resistor(monkeypatch):
    seen = {}
    monkeypatch.setattr(builds, "_first", lambda ask, text, lanes: ask(text, model="claude", account="main"))
    monkeypatch.setattr(idea_reader, "read", lambda goal, have, known, **_: seen.update(known=known))
    builds.read_idea(GOAL, "Xiaomi 11 Lite 5G (dead); 12 V adapter")
    assert "2 to 14 kohm" in seen["known"][-1] and "do not repeat" in seen["known"][-1]


def test_an_agents_brief_holds_them_too(tmp_path):
    agent_job.new(tmp_path / "job", GOAL, have=HAVE, budget_ntd=600, self_check=False)
    brief = (tmp_path / "job/brief.md").read_text(encoding="utf-8")
    assert "2 to 14 kohm" in brief and "3.6 and 4.45 V" in brief and "in_the_way" in brief


def test_a_limit_in_a_map_names_its_models_and_rests_on_more_than_reasoning():
    m = copy.deepcopy(splice_map.maps()["phone-android-cracked"])
    need = next(n for x in m["modules"] if x["id"] == "main_board" for n in x["needs"] if n.get("holds"))
    assert splice_map.check(m, m["id"])[0] == []
    need["holds"][0].update(models=[], v=[4.45, 3.6])
    need["evidence"] = ["i2"]
    said = " ".join(splice_map.check(m, m["id"])[0])
    assert "never for a kind" in said and "least and the most" in said and "own reasoning" in said
