"""One answer for a part's limits: who says it, whether HS may judge by it, and what is never taken for a fact."""
from __future__ import annotations

import pytest

from hardware_splicer import engineering_toolbelt as tb, finding_evidence, loads_and_supplies as ls, part_catalogue as pc, part_facts as pf
from hardware_splicer.kicad_design_review import review
from tests.test_kicad_design_review import netlist

ROWS = [
    ("C1001", "QX9101DR", "https://maker.example/qx9101.pdf", {"Supply Voltage": [None, 3.6]}),
    ("C1002", "QX9102DR", "", {"Supply Voltage": [None, 5.5]}), ("C1003", "QX9102DR-CLONE", "", {"Supply Voltage": [None, 3.6]}),
    ("C1004", "QX358DR", "", {"Dual Supply": [-15.0, 15.0]}), ("C1005", "QX4LVDR", "", {"Supply Voltage": [None, 0.0]}),
    ("C1006", "SN74QX245N", "", {"Supply Voltage": [None, 5.25]}), ("C1007", "QXS0108PW", "", {"Voltage - Supply(Vcca)": [1.4, 3.6], "Voltage - Supply(Vccb)": [1.65, 5.5]}),
    ("C1008", "QXR3300", "", {"Input Voltage": [2.5, 6.0]})]
SHEET = "QX9101 low power thing\n6.3 Recommended Operating Conditions\nVDD   Supply voltage    1.8   3.3   3.45  V\nVDDIO  I/O supply voltage  1.2  5.5 V"


@pytest.fixture(autouse=True)
def tools(tmp_path, monkeypatch):
    monkeypatch.setenv("HARDWARE_SPLICER_TOOLS_DIR", str(tmp_path))
    monkeypatch.delenv("HARDWARE_SPLICER_PART_CATALOGUE", raising=False)
    pc.path().parent.mkdir(parents=True)
    pc.store(pc.path(), ROWS, "2026-12-22T00:00:00")
    monkeypatch.setattr(finding_evidence, "fetch_text", lambda url, **k: (SHEET, "PDF") if "maker.example" in url else (None, "HTTP 403"))
    return tmp_path


def chip(value="QX9101", **fields):
    return ("U1", value, "Local", value, "a thing", fields) if fields else ("U1", value, "Local", value, "a thing")


def on(rail, value="QX9101", *more):
    return review(netlist([chip(value)], [(rail, [("U1", "8", "VDD", "power_in"), ("C1", "1", "", "passive")]), *more]))


def test_the_shops_list_makes_hs_ask_and_never_clears_or_accuses():
    got = pf.answer("QX9101")
    assert got["known"] and got["value"] == 3.6 and got["sure"] == "catalogue" and got["may"] == "ask" and got["judge"] is None and got["source"]["sheet"].endswith("qx9101.pdf")
    high, fine = on("+5V"), on("+3V3")
    (f,) = [f for f in high["findings"] if "U1" in f["components"] and f["rule"].startswith("supply")]
    assert f["rule"] == "supply_limit_to_check" and f["severity"] == "warning" and "3.6 V at the most, by a field of the shop's parts list" in f["message"] and "maker's sheet" in f["message"]
    assert not [f for f in fine["findings"] if f["rule"].startswith("supply")]
    assert "only what a shop's list says" in fine["voltage_limits"]["says"]


def test_a_line_read_in_the_makers_sheet_may_judge_once_hs_found_it_there():
    for wrong, why in (({"quote": "VDD Supply voltage 1.8 3.3 3.9 V", "value": 3.9}, "does not stand in the sheet"), ({"quote": "VDD Supply voltage 1.8 3.3 3.45 V", "value": 3.6}, "3.6 does not stand in the quoted line"),
                       ({"quote": "VDD Supply voltage 1.8 3.3 3.45 V", "value": 3.45, "sheet": "https://shut.example/a.pdf"}, "could not be read"), ({"quote": "VDD Supply voltage 1.8 3.3 3.45 V", "value": 3.45, "part": "ZZ777"}, "does not name")):
        with pytest.raises(ValueError, match=why):
            pf.confirm(**{"part": "QX9101", "what": "supply", "sheet": "https://maker.example/a.pdf", **wrong})
    assert pf.answer("QX9101")["may"] == "ask"
    got = tb.call("hs_part_confirm", {"part": "QX9101", "value": 3.45, "quote": "VDD Supply voltage 1.8 3.3 3.45 V", "sheet": "https://maker.example/a.pdf"})
    assert got["ok"], got
    said = pf.answer("QX9101")
    assert said["may"] == "judge" and said["value"] == 3.45 and said["conflict"] and "the shop's parts list says 3.6 V" in said["says"]  # both are shown
    (f,) = [f for f in on("+5V")["findings"] if f["rule"].startswith("supply")]
    assert f["rule"] == "supply_above_limit" and f["severity"] == "error" and "maker.example" in f["basis"]
    assert pf.answer("QX9101LV")["judge"] is None  # another number is another part


def test_a_chip_with_several_supplies_is_held_only_where_the_pin_is_named():
    io = ("+5V", [("U1", "9", "VDDIO", "power_in"), ("C2", "1", "", "passive")])
    assert not [f for f in on("+3V3", "QX9101", io)["findings"] if f["rule"].startswith("supply")]  # 3.6 V of which of the two?
    pf.confirm("QX9101", "supply", 3.45, "VDD Supply voltage 1.8 3.3 3.45 V", "https://maker.example/a.pdf", pin="VDD")
    pf.confirm("QX9101", "supply", 5.5, "VDDIO I/O supply voltage 1.2 5.5 V", "https://maker.example/a.pdf", pin="VDDIO")
    assert pf.answer("QX9101", pin="VDDIO")["value"] == 5.5 and not pf.answer("QX9101", pin="VBAT")["known"]
    assert not [f for f in on("+3V3", "QX9101", io)["findings"] if f["rule"].startswith("supply")]
    assert [f["net"] for f in on("+12V", "QX9101", io)["findings"] if f["rule"] == "supply_above_limit"] == ["+12V"]


def test_parts_of_one_number_that_differ_are_shown_and_the_lower_counts():
    got = pf.answer("QX9102")
    assert got["value"] == 3.6 and got["conflict"] and "3.6, 5.5 V" in got["says"] and got["may"] == "ask"


def test_an_order_code_for_another_part_is_no_answer():
    got = pf.answer({"value": "QX9102DR", "fields": {"LCSC": "C1001"}})
    assert got["of"] == "QX9102DR" and "the order code C1001 is for QX9101DR" in got["says"]
    assert pf.answer({"value": "whatever", "fields": {"LCSC": "C1001"}})["of"] == "QX9101DR"


def test_fields_mean_what_they_are_called():
    assert pf.answer("QX358", "both")["value"] == 30  # 15 V on either side
    assert not pf.answer("QX4LV")["known"]  # a chip for 0 V
    assert pf.answer("74QX245")["value"] == 5.25  # the maker's letters in front of a common number
    sides = pf.answers({"value": "QXS0108"})
    assert (sides["supply_a"]["value"], sides["supply_b"]["value"]) == (3.6, 5.5) and "supply" not in sides
    assert not pf.answer("mystery")["known"] and pc.by_number("QX9")[0] == "none"
    assert pc.figures([0, 1, 2], [["Supply Voltage", {"values": {"voltage": [5.5, "voltage"]}}], ["Supply Voltage", {"values": {"a": ["5 V", "string"]}}], ["Colour", {"values": {}}]]) == {"Supply Voltage": [None, 5.5]}


def test_between_two_rails_only_a_figure_for_the_span_counts():
    amp = lambda value, up, down: review(netlist([chip(value)], [(up, [("U1", "8", "V+", "power_in"), ("C1", "1", "", "passive")]), (down, [("U1", "4", "V-", "power_in"), ("C2", "1", "", "passive")])]))  # noqa: E731
    rules = lambda got: [f["rule"] for f in got["findings"] if f["rule"].startswith("supply")]  # noqa: E731
    assert rules(amp("QX358", "+12V", "-12V")) == [] and rules(amp("QX358", "+18V", "-18V")) == ["supply_limit_to_check"]
    assert rules(amp("QX9102", "+5V", "-5V")) == []  # "supply voltage 5.5" of a part between two rails: of one side or of both?


def test_a_parts_list_asks_by_the_shop_and_fails_by_the_sheet():
    bom = [{"part_number": "QX9101", "item": "a thing", "draws": {"rail": "5V", "a": 0.01}}]
    fails, asks = ls.inputs(bom)
    assert not fails and any("does" in a["quote"] and "5 V" in a["quote"] and "no maker's word" in a["why"] for a in asks)
    pf.confirm("QX9101", "supply", 3.45, "VDD Supply voltage 1.8 3.3 3.45 V", "https://maker.example/a.pdf")
    assert any("takes 3.45 V at the most" in str(f) for f in ls.inputs(bom)[0])


def test_without_the_index_nothing_is_known_and_nothing_breaks(tools):
    pc.path().unlink()
    pc._open.cache_clear()
    assert not pf.answer("QX9101")["known"] and pc.by_code("C1001") is None
    assert pf.answer("LM2596")["may"] == "judge"  # what HS has quoted itself needs no index
