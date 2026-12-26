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



def margin_agent(verdict, sources, *, margin=None, check=None):
    def ask(prompt):
        ask.prompt = prompt
        return {"ok": True, "content": json.dumps({"verdict": verdict, "reason": "r", "sources": sources,
                                                   "margin": margin, "bench_check": check})}
    return ask


MARGIN = {"board_value": "10 nF", "recommended": "0.1 uF", "absolute_limit": None, "cost": "BOOT droops at high duty"}
CHECK = {"setup": "full load", "measure": "BOOT-PH voltage on a scope", "pass_if": "stays above 4.5 V"}


def test_the_agent_is_asked_to_sort_by_margin_and_to_propose_a_bench_check():
    ask = margin_agent("cannot verify", [])
    fe.settle(FINDING, board_check=AGREES, ask=ask, fetch=fetch, entail=proven)
    assert "salvaged" in ask.prompt and '"reduced margin"' in ask.prompt and '"depends on conditions"' in ask.prompt
    assert "bench check" in ask.prompt and "absolute maximum" in ask.prompt


def test_reduced_margin_needs_proof_that_only_a_recommendation_is_missed():
    ok = fe.settle(FINDING, board_check=AGREES, ask=margin_agent("reduced margin", [MAKER], margin=MARGIN, check=CHECK),
                   fetch=fetch, entail=proven)
    assert ok["verdict"] == "reduced margin" and fe.holds_open(ok) and not fe.stops(ok)
    assert ok["margin"]["recommended"] == "0.1 uF" and "absolute_limit" not in ok["margin"]
    assert ok["bench_check"]["pass_if"] == "stays above 4.5 V" and "not run" in ok["bench_check"]["status"]
    unproven.prompt = ""
    held = fe.settle(FINDING, board_check=AGREES, ask=margin_agent("reduced margin", [MAKER], margin=MARGIN, check=CHECK),
                     fetch=fetch, entail=unproven)
    assert held["verdict"] == "confirmed defect" and fe.stops(held)
    assert "could not prove the rule missed is only a recommendation" in held["why"]
    assert "recommendation, not a requirement" in unproven.prompt


def test_a_part_run_outside_its_own_supply_range_is_a_defect_not_a_margin():
    # Tiliqua, fifth blind set: a 74AUC1G79 (0.8-2.7 V operating) on 3.3 V, below its 3.6 V absolute maximum, was settled
    # as reduced margin; the judge called it a defect. The agent is told so, and softening must prove the supply in range.
    ask = margin_agent("reduced margin", [MAKER], margin=MARGIN, check=CHECK)
    unproven.prompt = ""
    held = fe.settle(FINDING, board_check=AGREES, ask=ask, fetch=fetch, entail=unproven)
    assert "own supply voltage is outside its recommended operating range" in ask.prompt
    assert "supply voltage is inside its recommended operating range" in unproven.prompt
    assert held["verdict"] == "confirmed defect"
    no_maker = fe.settle(FINDING, board_check=AGREES, ask=margin_agent("reduced margin", [BOM]), fetch=fetch, entail=proven)
    assert no_maker["verdict"] == "unconfirmed"


def test_a_question_only_a_measurement_answers_goes_to_the_bench():
    def never(prompt):
        raise AssertionError("no entailment call expected")
    res = fe.settle(FINDING, board_check=AGREES, ask=margin_agent("depends on conditions", [BOM], check=CHECK),
                    fetch=fetch, entail=never)
    assert res["verdict"] == "decide on the bench" and fe.holds_open(res) and "margin" not in res
    assert res["bench_check"]["measure"] == "BOOT-PH voltage on a scope"
    nothing = fe.settle(FINDING, board_check=AGREES, ask=margin_agent("depends on conditions", [DEAD], check=CHECK),
                        fetch=fetch, entail=never)
    assert nothing["verdict"] == "unconfirmed" and nothing["bench_check"]["pass_if"] == "stays above 4.5 V"
    half = fe.settle(FINDING, board_check=AGREES, ask=margin_agent("depends on conditions", [BOM], check={"setup": "x"}),
                     fetch=fetch, entail=never)
    assert "bench_check" not in half  # a check without a measurement and a pass reading is not a check


def test_a_bench_pass_clears_a_margin_but_never_a_defect_and_a_fail_stops_the_board():
    margin = fe.settle(FINDING, board_check=AGREES, ask=margin_agent("reduced margin", [MAKER], check=CHECK),
                       fetch=fetch, entail=proven)
    passed = fe.record_bench_result(margin, passed=True, measured="BOOT-PH 4.9 V min at 2 A", by="owner")
    assert passed["verdict"] == "passed on the bench" and not fe.holds_open(passed)
    assert passed["before_bench"] == "reduced margin" and passed["bench"]["check"]["pass_if"] == "stays above 4.5 V"
    failed = fe.record_bench_result(margin, passed=False, measured="BOOT-PH 3.8 V at 2 A", by="owner")
    assert failed["verdict"] == "failed on the bench" and fe.holds_open(failed) and fe.stops(failed)
    defect = fe.settle(FINDING, board_check=AGREES, ask=agent("real defect", [MAKER]), fetch=fetch, entail=proven)
    with pytest.raises(ValueError):
        fe.record_bench_result(defect, passed=True, measured="it works", by="owner")
    assert fe.record_bench_result(defect, passed=False, measured="U5 hot", by="owner")["verdict"] == "failed on the bench"
    with pytest.raises(ValueError):
        fe.record_bench_result(margin, passed=True, measured="", by="owner")


TABLES = ("6.1 Absolute Maximum Ratings VIN input voltage -0.3 30 V EN -0.3 7 V "
          "6.3 Recommended Operating Conditions VIN input voltage 4.5 28 V BOOT capacitor 0.1 uF "
          "6.5 Electrical Characteristics shutdown current 2 uA")


def test_a_quote_counts_as_under_a_heading_only_when_no_other_ratings_table_lies_between():
    row = "VIN input voltage 4.5 28 V"
    assert fe.section_found("Recommended Operating Conditions", row, TABLES)
    assert not fe.section_found("Absolute Maximum Ratings", row, TABLES)  # another table starts in between
    assert fe.section_found("Absolute Maximum Ratings", "VIN input voltage -0.3 30 V", TABLES)
    assert not fe.section_found("Recommended Operating Conditions", "VIN input voltage -0.3 30 V", TABLES)  # it comes after
    assert not fe.section_found("Thermal Information", row, TABLES)
    assert fe.section_kind("6.3 Recommended Operating Conditions") == "recommendation"
    assert fe.section_kind("Absolute Maximum Ratings (1)") == "limit"


def test_a_checked_heading_reaches_the_proof_step_and_a_wrong_one_does_not():
    PAGES["https://maker.example/tps.pdf"] = (TABLES, "PDF")
    rec = {"kind": "manufacturer", "url": "https://maker.example/tps.pdf", "quote": "BOOT capacitor 0.1 uF",
           "section": "Recommended Operating Conditions"}
    wrong = {**rec, "quote": "VIN input voltage -0.3 30 V"}
    seen = {}

    def entail(prompt):
        seen["prompt"] = prompt
        return proven(prompt)
    res = fe.settle(FINDING, board_check=AGREES, ask=margin_agent("reduced margin", [rec, wrong], check=CHECK),
                    fetch=fetch, entail=entail)
    assert res["verdict"] == "reduced margin"
    assert [s["section_verified"] for s in res["sources"]] == [True, False]
    assert res["sources"][0]["section_kind"] == "recommendation"
    assert '[under the heading "Recommended Operating Conditions", checked]' in seen["prompt"]
    assert seen["prompt"].count("checked]") == 1 and "a figure under Recommended" in seen["prompt"]
    ask = margin_agent("cannot verify", [])
    fe.settle(FINDING, board_check=AGREES, ask=ask, fetch=fetch, entail=proven)
    assert '"section"' in ask.prompt and "Recommended Operating Conditions" in ask.prompt


def test_paid_work_stops_at_a_redirect_to_a_source_that_bars_it(monkeypatch):
    import httpx

    from hardware_splicer import design_researcher

    monkeypatch.setattr(design_researcher, "_public", lambda url: True)  # made-up names, looked up nowhere
    asked = []

    def answer(request):
        asked.append(str(request.url))
        to = {"https://short.example/a": "/b", "https://short.example/b": "https://www.ifixit.com/Guide/1"}.get(str(request.url))
        return httpx.Response(302, headers={"location": to}) if to else httpx.Response(200, text="Remove the screw.")

    client = httpx.Client
    monkeypatch.setattr(httpx, "Client", lambda **how: client(transport=httpx.MockTransport(answer), **how))
    monkeypatch.delenv("HARDWARE_SPLICER_PAID_WORK", raising=False)
    assert fe.fetch_text("https://short.example/a") == ("Remove the screw.", "text")
    asked.clear()
    monkeypatch.setenv("HARDWARE_SPLICER_PAID_WORK", "1")
    text, note = fe.fetch_text("https://short.example/a")
    assert text is None and "iFixit" in note and asked == ["https://short.example/a", "https://short.example/b"]


def test_a_page_that_leads_on_without_end_is_left(monkeypatch):
    import httpx

    from hardware_splicer import design_researcher

    monkeypatch.setattr(design_researcher, "_public", lambda url: True)  # made-up names, looked up nowhere
    client = httpx.Client
    monkeypatch.setattr(httpx, "Client", lambda **how: client(transport=httpx.MockTransport(lambda r: httpx.Response(302, headers={"location": "/again"})), **how))
    assert fe.fetch_text("https://round.example/") == (None, "could not fetch (TooManyRedirects)")


def test_no_link_leads_into_this_computer(monkeypatch):
    import httpx

    from hardware_splicer import design_researcher

    asked = []
    client = httpx.Client

    def answer(request):
        asked.append(str(request.url))
        return httpx.Response(302, headers={"location": "http://127.0.0.1:8799/v1/repairs"})

    monkeypatch.setattr(httpx, "Client", lambda **how: client(transport=httpx.MockTransport(answer), **how))
    for url in ("http://127.0.0.1:8799/v1/repairs", "http://localhost/", "http://192.168.1.1/", "http://[::1]/"):
        assert fe.fetch_text(url) == (None, "not an address on the open web")
    assert asked == []
    real = design_researcher._public
    monkeypatch.setattr(design_researcher, "_public", lambda url: "outside.example" in url or real(url))
    assert fe.fetch_text("http://outside.example/") == (None, "not an address on the open web") and asked == ["http://outside.example/"]
