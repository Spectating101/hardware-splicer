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


# ------------------------------------------------------------------------------------------------ what else a sheet says, and who asks

FULL = SHEET + """
Absolute Maximum Ratings
VDD to GND supply voltage -0.3 4.2 V
SDA, SCL input voltage any logic pin -0.3 4.0 V
VSENSE sense pin voltage to ground -0.3 26 V"""


@pytest.fixture
def read(monkeypatch):
    """The part with everything that was read in its sheet."""
    monkeypatch.setattr(finding_evidence, "fetch_text", lambda url, **k: (FULL, "PDF"))
    got = pf.confirm_all([{"part": "QX9101", "also": ["QX9101DR"], "sheet": "https://maker.example/a.pdf", "facts": [
        {"what": "supply", "value": 3.45, "quote": "VDD Supply voltage 1.8 3.3 3.45 V"}, {"what": "supply_least", "value": 1.8, "quote": "VDD Supply voltage 1.8 3.3 3.45 V"},
        {"what": "supply_abs", "value": 4.2, "quote": "VDD to GND supply voltage -0.3 4.2 V"}, {"what": "pin_abs", "value": 4.0, "quote": "SDA, SCL input voltage any logic pin -0.3 4.0 V", "at": "any logic pin"},
        {"what": "pin_abs", "value": 26, "quote": "VSENSE sense pin voltage to ground -0.3 26 V", "pin": "VSENSE"},
        {"what": "colour", "value": 1.8, "quote": "VDD Supply voltage 1.8 3.3 3.45 V"}, {"what": "pin_abs", "value": 5, "quote": "all pins stand five 5 V here"}]}])
    assert len(got["kept"]) == 5 and [r["why"].split(" ")[0] for r in got["refused"]] == ["the", "this"]


def test_a_quoted_supply_is_not_held_against_the_span_of_two_rails(read):
    """An ADG1206 for 16.5 V, or for 16.5 V on either side, was accused sixteen times on 12 V and -12 V (25 Dec 2026)."""
    got = review(netlist([chip()], [("+3V3", [("U1", "8", "VDD", "power_in"), ("C1", "1", "", "passive")]), ("-3V3", [("U1", "4", "VSS", "power_in"), ("C2", "1", "", "passive")])]))
    assert [f["rule"] for f in got["findings"] if f["rule"].startswith("supply")] == []


def test_a_dry_run_keeps_nothing():
    row = {"part": "QX9101", "sheet": "https://maker.example/a.pdf", "facts": [{"what": "supply", "value": 3.45, "quote": "VDD Supply voltage 1.8 3.3 3.45 V"}]}
    assert len(pf.confirm_all([row], keep=False)["kept"]) == 1 and not pf.quotes_file().exists() and pf.answer("QX9101")["may"] == "ask"


def test_a_supply_over_the_absolute_maximum_is_said_to_kill(read):
    says = lambda rail: [(f["severity"], f["message"]) for f in on(rail)["findings"] if f["rule"] == "supply_above_limit"]  # noqa: E731
    (over,), (dead,) = says("+4V"), says("+5V")
    assert over[0] == "warning" and "is made for 3.45 V" in over[1] and dead[0] == "error" and "never survives more than 4.2 V" in dead[1] and says("+3V3") == []


def test_a_signal_pin_is_held_to_its_own_line_and_other_pins_are_left_alone(read):
    fed = ("+3V3", [("U1", "8", "VDD", "power_in"), ("C1", "1", "", "passive")])
    tied = lambda fn, rail: [f["message"] for f in review(netlist([chip()], [fed, (rail, [("U1", "3", fn, "input"), ("C2", "1", "", "passive")])]))["findings"] if f["rule"] == "signal_above_limit"]  # noqa: E731
    (bad,) = tied("SDA", "+5V")
    assert "sits at 5 V" in bad and "take 4 V" in bad
    assert tied("SDA", "+3V3A") == [] and tied("VSENSE", "+24V") == [] and len(tied("VSENSE", "+36V")) == 1
    assert tied("COMP", "+5V") == []  # the sheet's line for logic pins says nothing of this one


def test_a_pin_that_may_only_be_so_much_above_the_supply_needs_the_supply(monkeypatch):
    monkeypatch.setattr(finding_evidence, "fetch_text", lambda url, **k: (SHEET + "\nInput voltage on any pin relative to VDD -0.3 VDD + 0.3 V", "PDF"))
    pf.confirm_all([{"part": "QX9101", "sheet": "https://maker.example/a.pdf", "facts": [{"what": "supply", "value": 3.45, "quote": "VDD Supply voltage 1.8 3.3 3.45 V"},
                                                                                            {"what": "pin_over_supply", "value": 0.3, "quote": "Input voltage on any pin relative to VDD -0.3 VDD + 0.3 V"}]}])
    look = lambda rail: [f["message"] for f in review(netlist([chip()], [(rail, [("U1", "8", "VDD", "power_in"), ("C1", "1", "", "passive")]), ("+5V", [("U1", "3", "SCL", "input"), ("C2", "1", "", "passive")])]))["findings"] if f["rule"] == "signal_above_limit"]  # noqa: E731
    assert len(look("+3V3")) == 1 and "3.6 V" in look("+3V3")[0] and look("VSOMETHING") == []


def test_the_wiring_of_a_design_asks_for_a_part_nobody_described(read):
    from hardware_splicer import board_wiring as bw

    bom = [{"part_number": "QX9101", "item": "a thing"}]
    look = lambda volts: [(r["level"], r["rule"]) for r in bw.check(bom, [{"from": f"{volts} V rail", "to": "QX9101 VDD"}])["rows"]]  # noqa: E731
    assert ("wrong", "supply_too_high") in look(5) and look(3.3) == []
    for pin in ("IN-", "VIN-", "IN+", "V-"):  # the owner's egg van was told that its converter's supply was on ground (25 Dec 2026)
        assert [r for r in bw.check(bom, [{"from": f"QX9101 {pin}", "to": "GND"}, {"from": "12 V rail", "to": f"QX9101 {pin}"}])["rows"] if r["level"] == "wrong"] == [], pin
    assert [r for r in bw.check([{"part_number": "QX9102DR", "item": "x"}], [{"from": "12 V rail", "to": "QX9102DR VCC"}])["rows"] if r["level"] == "wrong"] == []  # only a shop's list knows it


def test_a_join_is_refused_when_the_piece_between_does_not_stand_its_input(read):
    from hardware_splicer import splice_joins as sj

    def join(gives):
        need = {"key": "phone/main_board/0", "device": "phone", "module": "main_board", "part": "Main board", "what": "power", "by": None, "figures": {"v": [3.6, 4.4], "a": 1.0}, "sources": [
            {"name": "adapter", "device": "adapter", "id": "own-2", "gives_v": gives, "verdict": "fits", "between": False}]}
        bom = [{"part_number": "QX9101", "item": "step-down", "meets": [{"module": "main_board", "need": "power", "by": "QX9101", "v": 4.0, "a": 2, "how": "set to 4.0 V"}]}, {"part_number": "ADAPTER", "owned": "own-2"}]
        return sj.designed(need, bom)
    bad, good = join(12.0), join(3.3)
    assert bad["state"] == "refused" and "gets 12 V and takes 3.45 V at the most" in bad["says"] and bad["input"]["stands_v"] == 3.45
    assert good["state"] != "refused" and good["input"]["gets_v"] == 3.3


def test_two_questions_at_once_do_not_take_each_others_rows(tools):
    from concurrent.futures import ThreadPoolExecutor

    with ThreadPoolExecutor(12) as pool:
        got = list(pool.map(lambda i: pc.by_code("C1001") if i % 2 else pc.by_number("QX9102DR"), range(3000)))
    assert all(r["number"] == "QX9101DR" for r in got[1::2]) and all(how == "exact" and rows[0]["code"] == "C1002" for how, rows in got[::2])
