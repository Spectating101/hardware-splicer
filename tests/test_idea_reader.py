"""A rough sentence becomes a request that can be designed and tested, and what was guessed is never passed off as the person's."""
from __future__ import annotations

import json

import pytest

from hardware_splicer import idea_reader as ir

GOAL = "make my old printer open the curtains at 7"
REPLY = {"language": "en", "title": "Curtain opener", "understood": "A motor from your printer opens the curtain.", "verdict": "as_asked", "lines": [
    {"en": "At 07:00 it opens the curtain.", "says": "At 07:00 it opens the curtain.", "quote": "open the curtains at 7"},
    {"en": "At 19:00 it closes the curtain.", "says": "At 19:00 it closes the curtain.", "quote": "open the curtains", "why": "most people close them in the evening"},
    {"en": "It is made from my old printer.", "says": "It is made from my old printer.", "quote": "my old printer"},
    {"en": "Where the light is above 200 lux it stays shut and beeps.", "says": "Where the light is above 200 lux it stays shut and beeps.", "quote": "open the curtains"},
    {"en": "It runs from a mains adapter.", "says": "It runs from a mains adapter.", "quote": "with an adapter please"},
    {"en": "It costs at most NT$500.", "says": "It costs at most NT$500.", "quote": None}]}


def _read(reply, goal=GOAL, have=""):
    return ir.read(goal, have, ask=lambda prompt: "Here:\n" + json.dumps(reply, ensure_ascii=False))


def test_a_line_is_the_persons_only_when_its_words_and_figures_are_theirs():
    got = _read(REPLY)
    assert [line["from"] for line in got["lines"]] == ["said", "assumed", "said", "assumed", "assumed"]  # 19:00 was never said; the adapter's quote is made up
    assert got["left_out"] == ["It costs at most NT$500."]  # a limit nobody gave is never held against a design


def test_the_readers_see_the_persons_words_first_and_then_whose_the_rest_is():
    text = ir.request_text(GOAL, _read(REPLY))
    assert text.startswith(GOAL + "\n\n" + ir.HEADING) and "- At 19:00 it closes the curtain." in text
    assert ir.request_text(GOAL, {"ran": False}) == GOAL


def test_a_rule_that_rests_on_an_assumption_is_known_as_one():
    idea = _read(REPLY)
    assert ir.assumed("At 19:00 it closes", idea) and not ir.assumed("At 07:00 it opens the curtain", idea) and not ir.assumed("no such words", idea)


def test_a_changed_line_becomes_the_persons_and_an_emptied_one_goes():
    idea = ir.change(_read(REPLY), {"a2": "It closes at 22:00.", "a4": "", "a5": ""})
    assert [(line["en"], line["from"]) for line in idea["lines"]] == [
        ("At 07:00 it opens the curtain.", "said"), ("It closes at 22:00.", "said"), ("It is made from my old printer.", "said")]
    assert idea["lines"][1]["was"] == "At 19:00 it closes the curtain."


def test_at_most_two_questions_each_with_an_answer_to_accept():
    ask = {"ask": "Is it for a child?", "why": "Small parts.", "suggest": "No", "en": "It is for an adult.", "options": ["Yes"]}
    got = _read({**REPLY, "questions": [ask, {"ask": "How wide is it?"}, ask, ask]})
    assert [q["id"] for q in got["questions"]] == ["q1", "q2"] and all(q["suggest"] for q in got["questions"])
    took = ir.change(got, answers={"q1": "No", "q2": "Yes, he is 4"})
    assert not took["questions"] and [line["en"] for line in took["lines"][-2:]] == ["It is for an adult.", "Is it for a child? Yes, he is 4"]


def test_what_is_made_instead_is_said_and_a_refusal_has_no_design():
    got = _read({**REPLY, "verdict": "safer", "verdict_why": "Mains on a fence can kill. This sprays water."})
    assert "HS makes something else than was typed: Mains on a fence can kill." in ir.request_text(GOAL, got)
    no = _read({"verdict": "no", "verdict_why": "This is made to hurt people.", "lines": REPLY["lines"]})
    assert no["ran"] and no["lines"] == [] and no["questions"] == []


def test_chinese_words_count_as_the_persons():
    got = _read({**REPLY, "lines": [{"en": "The camera is a used phone.", "says": "用二手手機做監視器。", "quote": "二手手機做監視器"}]}, goal="二手手機做監視器")
    assert got["lines"][0]["from"] == "said"


@pytest.mark.parametrize("reply", ["no json here", '{"lines": []}', '{"lines": [{"says": "x"}]}'])
def test_a_reply_that_holds_nothing_is_no_reading(reply):
    assert ir.read(GOAL, ask=lambda prompt: reply)["ran"] is False
