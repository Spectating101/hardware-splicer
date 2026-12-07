"""Settling a finding: the board check decides what it can, and an agent's sources count only when HS finds the quote."""
from __future__ import annotations

import json

import pytest

from hardware_splicer import finding_evidence as fe

FINDING = {"title": "EEPROM U5 has no supply", "message": "VCC pin 6 has no net", "why": "pin 6 is VCC",
           "components": ["U5"], "connections": [{"ref": "U5", "pin": "4", "net": "VDD"}]}
DATASHEET = "Table 2-1: Pin Function Table. SOT-23 pin 6 is VCC, the +1.8V to 5.5V power supply. Pin 4 is A1."
PAGES = {"https://maker.example/ds.pdf": (DATASHEET, "PDF"), "https://dead.example/x": (None, "HTTP 404"),
         "https://github.example/bom.csv": ("U5,24AA025UIDT-I/OT,C2061498,SOT-23-6", "text")}


def fetch(url):
    return PAGES.get(url, (None, "not in the test pages"))


def proven(prompt):
    return {"ok": True, "content": json.dumps({"facts": [{"fact": "pin 6 is VCC", "established_by": "quote 1"}],
                                               "proven": True, "missing": []})}


def unproven(prompt):
    unproven.prompt = prompt
    return {"ok": True, "content": json.dumps({"facts": [{"fact": "the off-board supply drives SBU", "established_by": "none"}],
                                               "proven": False, "missing": ["the off-board supply drives SBU"]})}


def agent(verdict, sources):
    def ask(prompt):
        ask.prompt = prompt
        return {"ok": True, "content": json.dumps({"verdict": verdict, "reason": "r", "sources": sources})}
    return ask


MAKER = {"kind": "manufacturer", "url": "https://maker.example/ds.pdf", "quote": "SOT-23 pin 6 is VCC, the +1.8V to 5.5V power supply"}
WRONG = {"kind": "manufacturer", "url": "https://maker.example/ds.pdf", "quote": "pin 6 is a no-connect on all packages"}
DEAD = {"kind": "manufacturer", "url": "https://dead.example/x", "quote": "SOT-23 pin 6 is VCC, the supply"}
BOM = {"kind": "project", "url": "https://github.example/bom.csv", "quote": "U5,24AA025UIDT-I/OT,C2061498,SOT-23-6"}
AGREES = {"status": "board agrees", "details": ["4 cited connections match"]}


def test_the_board_check_decides_without_an_agent_when_it_can():
    def never(prompt):
        raise AssertionError("no agent call expected")
    off = fe.settle(FINDING, board_check={"status": "not on the board", "details": ["Q1 is marked DNP"]}, ask=never, fetch=fetch, entail=proven)
    differs = fe.settle(FINDING, board_check={"status": "board differs", "details": ["footprint"]}, ask=never, fetch=fetch, entail=proven)
    assert off["verdict"] == "not on the board" and differs["verdict"] == "schematic only"


def test_a_defect_is_confirmed_only_by_a_maker_quote_hs_finds_on_the_page():
    good = fe.settle(FINDING, board_check=AGREES, ask=agent("real defect", [MAKER]), fetch=fetch, entail=proven)
    assert good["verdict"] == "confirmed defect" and good["sources"][0]["verified"] is True
    for sources in ([WRONG], [DEAD], [BOM], []):
        res = fe.settle(FINDING, board_check=AGREES, ask=agent("real defect", sources), fetch=fetch, entail=proven)
        assert res["verdict"] == "unconfirmed", sources
    assert "quote is not on the page" in fe.settle(FINDING, board_check=AGREES, ask=agent("real defect", [WRONG]),
                                                    fetch=fetch, entail=proven)["sources"][0]["check"]


def test_other_verdicts_need_their_own_kind_of_verified_source():
    assert fe.settle(FINDING, board_check=AGREES, ask=agent("harmless by design", [BOM]), fetch=fetch, entail=proven)["verdict"] == "harmless by design"
    assert fe.settle(FINDING, board_check=AGREES, ask=agent("schematic only", [BOM]), fetch=fetch, entail=proven)["verdict"] == "schematic only"
    assert fe.settle(FINDING, board_check=AGREES, ask=agent("schematic only", [MAKER]), fetch=fetch, entail=proven)["verdict"] == "unconfirmed"
    assert fe.settle(FINDING, board_check=AGREES, ask=agent("not a defect", [MAKER]), fetch=fetch, entail=proven)["verdict"] == "not a defect"
    assert fe.settle(FINDING, board_check=AGREES, ask=agent("cannot verify", [MAKER]), fetch=fetch, entail=proven)["verdict"] == "unconfirmed"
    assert fe.settle(FINDING, board_check=AGREES, ask=agent("certainly broken", [MAKER]), fetch=fetch, entail=proven)["verdict"] == "unconfirmed"


def test_no_answer_or_an_unreadable_one_is_unconfirmed():
    assert fe.settle(FINDING, board_check=AGREES, ask=lambda p: {"ok": False, "error": "claude_cli_timeout"},
                     fetch=fetch, entail=proven)["verdict"] == "unconfirmed"
    assert fe.settle(FINDING, board_check=AGREES, ask=lambda p: {"ok": True, "content": "I think so"},
                     fetch=fetch, entail=proven)["verdict"] == "unconfirmed"


def test_the_prompt_carries_the_finding_the_board_and_the_project():
    ask = agent("real defect", [MAKER])
    fe.settle(FINDING, board_check=AGREES, ask=ask, fetch=fetch, repo="apfaudio/eurorack-pmod", ref="release/hw-r3.3", entail=proven)
    assert "EEPROM U5 has no supply" in ask.prompt and "board agrees" in ask.prompt
    assert "apfaudio/eurorack-pmod at release/hw-r3.3" in ask.prompt and "raw.githubusercontent.com" in ask.prompt
    fe.settle(FINDING, board_check=AGREES, ask=ask, fetch=fetch, entail=proven)
    assert "rely on the manufacturer's documents only" in ask.prompt


@pytest.mark.parametrize("quote, page, found", [
    ("SOT-23 pin 6 is VCC, the supply", "sot‑23  pin 6 is VCC,\nthe supply", True),
    ("PRE-TERM programs the termination", "PRE‐TERM programs  the termination", True),
    ("Pin C1 PRETERM programs the termination current", "PinC1PRETERMprogramsthe terminationcurrent", True),
    ("pin 6", "pin 6 is VCC", False),  # too short to count
    ("pin 6 is ground on every package", "pin 6 is VCC", False),
])
def test_quote_matching_survives_pdf_spacing_but_not_different_words(quote, page, found):
    assert fe.quote_found(quote, page) is found


def test_links_the_verified_quotes_do_not_establish_are_named_beside_the_verdict():
    res = fe.settle(FINDING, board_check=AGREES, ask=agent("real defect", [MAKER]), fetch=fetch, entail=unproven)
    # the verdict stands; the links nothing establishes are named next to it
    assert res["verdict"] == "confirmed defect" and "open links" in res["why"] and "off-board supply" in res["why"]
    assert res["entailment"]["proven"] is False
    assert 'SOT-23 pin 6 is VCC' in unproven.prompt and "nothing else" in unproven.prompt


def test_a_fact_with_nothing_behind_it_is_unproven_even_if_the_model_says_proven():
    def sloppy(prompt):
        return {"ok": True, "content": json.dumps({"facts": [{"fact": "D8 points from PPG to SBU", "established_by": "none"}],
                                                   "proven": True, "missing": []})}
    res = fe.check_entailment(FINDING, "real defect", [{**MAKER, "verified": True}], ask=sloppy)
    assert res["proven"] is False and res["missing"] == ["D8 points from PPG to SBU"]
    assert fe.check_entailment(FINDING, "real defect", [{**MAKER, "verified": False}], ask=proven)["proven"] is False
    assert fe.check_entailment(FINDING, "real defect", [{**MAKER, "verified": True}],
                               ask=lambda p: {"ok": False, "error": "x"})["proven"] is False


def test_the_research_prompt_has_the_fitted_part_checked_not_the_symbol_pin_names():
    seen = {}

    def ask(prompt):
        seen["prompt"] = prompt
        return {"ok": True, "content": json.dumps({"verdict": "cannot verify", "reason": "r", "sources": []})}

    fe.settle(FINDING, board_check=AGREES, ask=ask, fetch=fetch, entail=proven)
    assert "a plug symbol for a receptacle" in seen["prompt"] and "by pin number" in seen["prompt"]


def test_a_clearance_without_proof_stays_open_as_probably_fine_unproven():
    for said, src in (("harmless by design", [BOM]), ("not a defect", [MAKER]), ("schematic only", [BOM])):
        res = fe.settle(FINDING, board_check=AGREES, ask=agent(said, src), fetch=fetch, entail=unproven)
        assert res["verdict"] == "probably fine, unproven", said
        assert "only on proof" in res["why"] and fe.holds_open(res)
        cleared = fe.settle(FINDING, board_check=AGREES, ask=agent(said, src), fetch=fetch, entail=proven)
        assert cleared["verdict"] == said and not fe.holds_open(cleared)
    # a confirmed defect keeps its verdict with the open links named; it holds the project open either way
    res = fe.settle(FINDING, board_check=AGREES, ask=agent("real defect", [MAKER]), fetch=fetch, entail=unproven)
    assert res["verdict"] == "confirmed defect" and fe.holds_open(res)
    # the board check's own verdicts are read from the files and clear without a model
    assert not fe.holds_open({"verdict": "not on the board"}) and not fe.holds_open(None)
    assert fe.holds_open({"verdict": "unconfirmed"})


MODEL_NET = """(export (version "E")
  (components
    (comp (ref "U5") (value "24AA025UID") (libsource (lib "Memory_EEPROM") (part "24AA02-OT") (description "EEPROM"))))
  (nets
    (net (code "1") (name "GND") (node (ref "U5") (pin "2")))))"""


def test_settle_review_settles_upheld_and_disputed_findings_with_the_netlist():
    from hardware_splicer.kicad_design_review import parse_netlist
    MODEL = parse_netlist(MODEL_NET)
    seen = []

    def ask(prompt):
        seen.append(prompt)
        return {"ok": True, "content": json.dumps({"verdict": "cannot verify", "reason": "r", "sources": []})}

    review = {"findings": [{**FINDING, "standing": "upheld", "board_check": AGREES},
                           {**FINDING, "standing": "disputed", "board_check": AGREES},
                           {**FINDING, "standing": "schematic only", "board_check": AGREES}]}
    fe.settle_review(review, MODEL, ask=ask, fetch=fetch)
    assert [("settled" in f) for f in review["findings"]] == [True, True, False]
    assert all("(not given)" not in p for p in seen)

