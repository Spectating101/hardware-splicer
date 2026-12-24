"""A shop's product that is another kind of thing, too short, too small or too few is refused when it is priced; what the title leaves open is said."""
from __future__ import annotations

import json

import pytest

from hardware_splicer import asked_and_sold as a, price_clerk, price_evidence as pe

BOX = {"item": "ABS plastic project box with screwed lid, 120 x 80 x 50 mm", "find": "ABS 塑膠盒 120x80", "part_number": "ABS-120x80x50", "qty": 1, "unit_price_ntd": 100}
WIRE = {"item": "Silicone wire 18 AWG, red and black, 1 m (phone lead)", "find": "18AWG 矽膠線", "part_number": "SIL-18", "qty": 1, "unit_price_ntd": 20}


@pytest.mark.parametrize("line, title, says", [
    (BOX, "PS MALL 塑膠五格內衣收納盒", "household"),
    (BOX, "ABS 防水接線盒 60x40x25mm", "60 x 40 x 25"),
    (WIRE, "3239-18AWG矽膠線端子線長150mm間距3.96mm紅黑", "15 cm long, and the line asks for 1 m"),
    ({"item": "M3 x 8 mm screws, pack of 50", "qty": 1}, "M4 不銹鋼螺絲 50入", "it is M4"),
    ({"item": "Rubber feet, pack of 20", "qty": 1}, "自黏橡膠腳墊 4入", "holds 4"),
])
def test_another_thing_is_wrong(line, title, says):
    state, why = a.compare(line, title)
    assert state == "wrong" and says in why


@pytest.mark.parametrize("line, title", [
    (BOX, "【含稅】* ABS IP55 外殼接線盒可調節 120x80x50mm 防水防風雨"), (WIRE, "18AWG 特軟矽膠線 紅黑 每米"), (WIRE, "18號矽膠線 2米"),
    ({"item": "Lunch box as the case, 120 x 80 x 50 mm", "qty": 1}, "便當盒 120x80x50mm 外殼"), ({"item": "Glass fuse 5 x 20 mm, 2 A fast, pack of 5", "qty": 1}, "(5個) 5*20mm 玻璃保險絲管（0.5A-30A）250V"),
    ({"item": "Stranded control cable 0.5 mm2 x 2 core, 6 m", "qty": 6}, "控制電纜 CONTROL CABLE 0.5MM 2C"), ({"item": "Arduino Nano board", "qty": 1}, "Nano V3 CH340 開發板")])
def test_the_right_thing_is_left_alone(line, title):
    assert a.compare(line, title) == (None, "")


def test_what_the_title_leaves_open_is_a_look_at_the_page():
    assert a.compare(WIRE, "18AWG 矽膠線 紅黑")[0] == "look"
    state, why = a.compare({"item": "Round two-core cable, 2 x 0.75 mm2, 1 m", "qty": 1}, "電源線0.75mm2 2C 1.5米電源線帶插頭")
    assert state == "look" and "plug" in why


def _record(name, number="22645115300874", ntd=100.0, seller="1"):
    return pe._record(f"https://www.ruten.com.tw/item/show?{number}", "product", id=number, name=name, ntd=[ntd, ntd], seller=seller, delivery_ntd=60.0)


def test_the_price_check_refuses_it_and_says_what_to_look_at():
    line = {**BOX, "source": "https://www.ruten.com.tw/item/show?22645115300874"}
    got = pe.judge(line, {"Ruten:22645115300874": _record("PS MALL 塑膠五格內衣收納盒")}, {})
    assert got["state"] == "wrong" and "another thing" in got["why"]
    got = pe.judge(line, {"Ruten:22645115300874": _record("ABS 防水接線盒")}, {})
    assert got["state"] == "found" and got["look"].startswith("Look at the page")


def test_hs_does_not_choose_it_when_it_does_the_shopping():
    right = _record("ABS 防水接線盒 120x80x50mm", "22645115300875", 110.0)
    assert price_clerk._best(BOX, [_record("PS MALL 塑膠五格內衣收納盒"), right]) is right
    assert price_clerk._best(BOX, [_record("PS MALL 塑膠五格內衣收納盒")]) is None


def test_of_two_equal_offers_hs_takes_the_seller_already_on_the_list():
    far, near = _record("ABS 防水接線盒 120x80x50mm", "22645115300876", 100.0, "7"), _record("ABS 防水接線盒 120x80x50mm", "22645115300877", 115.0, "9")
    assert price_clerk._best(BOX, [far, near]) is far
    assert price_clerk._best(BOX, [far, near], {"9"}) is near
