"""HS does the shopping for the designer: a real product where a shop has one, and an estimate that says so where none has."""
from __future__ import annotations

import json
import time

import pytest

from hardware_splicer import price_clerk, price_evidence as pe

GOODS = {"22600000000001": ("TMB12A05 5V 主動式蜂鳴器", 26), "22600000000002": ("5V 主動式蜂鳴器 100入", 20), "22600000000003": ("5V 蜂鳴器 工業警報喇叭", 900),
         "22600000000004": ("黑色 帆布 收納袋", 30)}


@pytest.fixture
def shop(monkeypatch):
    monkeypatch.setenv("HARDWARE_SPLICER_SHOPS", "on")
    asked = []

    def get(url):
        asked.append(url)
        if "search" in url and "rtapi" in url:
            return 200, url, json.dumps({"Rows": [{"Id": n} for n in GOODS]})
        if "rtapi" in url:
            ids = url.split("id=")[1].split(",")
            return 200, url, json.dumps([{"ProdId": n, "ProdName": GOODS[n][0], "PriceRange": [GOODS[n][1]] * 2, "StockQty": 9, "CloseTime": time.strftime("%Y/12/31")} for n in ids if n in GOODS])
        return 200, url, json.dumps({"Prods": []})
    get.asked = asked
    return get


def _settle(tmp_path, get, *lines):
    (tmp_path / "design").mkdir(exist_ok=True)
    at = tmp_path / "design/machine.json"
    at.write_text(json.dumps({"bom": list(lines)}, ensure_ascii=False))
    did = price_clerk.settle(tmp_path, tmp_path / "design", get)
    bom = json.loads(at.read_text())["bom"]
    return did, bom, pe.check(tmp_path, bom)


def test_a_line_with_search_words_gets_a_real_product_and_never_a_pack_or_another_size(tmp_path, shop):
    did, (line,), check = _settle(tmp_path, shop, {"item": "5 V active buzzer", "find": "5V 主動式 蜂鳴器", "qty": 1, "unit_price_ntd": 20, "origin": "new"})
    assert did == {"found": 1, "estimated": 0} and line["source"].endswith("22600000000001") and line["unit_price_ntd"] == 26 and line["priced_by"] == "HS"
    assert check["count"]["found"] == 1 and check["ok"]


def test_a_made_up_link_with_no_product_to_put_in_its_place_becomes_an_estimate_that_says_so(tmp_path, shop):
    did, (line,), check = _settle(tmp_path, shop, {"item": "Friction hinge set", "qty": 1, "unit_price_ntd": 120, "origin": "new", "source": "https://www.ruten.com.tw/item/show?22612345678901"})
    assert did == {"found": 0, "estimated": 1} and "source" not in line and "HS searched the shops" in line["estimate_why"]
    assert check["count"]["estimate"] == 1 and check["ok"]


def test_lines_that_hold_and_salvaged_ones_are_left_alone(tmp_path, shop):
    good = {"item": "5 V active buzzer", "qty": 1, "unit_price_ntd": 25, "origin": "new", "source": "https://www.ruten.com.tw/item/show?22600000000001"}
    own = {"item": "Fan motor", "qty": 1, "origin": "salvaged", "donor": "desk-fan"}
    did, bom, _ = _settle(tmp_path, shop, good, own)
    assert did == {"found": 0, "estimated": 0} and bom == [good, own]


def test_a_line_is_looked_up_once_and_a_shop_that_is_down_is_asked_again(tmp_path, shop):
    def down(url):
        raise OSError("no answer")
    line = {"item": "5 V active buzzer", "find": "5V 主動式 蜂鳴器", "qty": 1, "unit_price_ntd": 20, "origin": "new", "price_basis": "estimate", "estimate_why": "my own guess from memory"}
    did, bom, _ = _settle(tmp_path, down, line)
    assert did == {"found": 0, "estimated": 0} and bom[0]["price_basis"] == "estimate"
    odd = {**line, "item": "Friction hinge set", "find": "阻尼 轉軸"}
    _, bom, _ = _settle(tmp_path, shop, odd)
    before = len(shop.asked)
    assert before and _settle(tmp_path, shop, bom[0])[1] == bom and len(shop.asked) == before


def test_a_code_for_a_name_is_still_matched_by_the_search_words(tmp_path, shop):
    did, (line,), check = _settle(tmp_path, shop, {"item": "BZ-05", "find": "5V 主動式 蜂鳴器", "qty": 1, "unit_price_ntd": 20, "origin": "new"})
    assert did["found"] == 1 and check["count"]["found"] == 1 and check["count"]["not_checked"] == 0


def test_a_line_that_is_only_a_code_is_sent_back():
    got = pe.check(None, [{"part_number": "PSU-12V", "price_basis": "estimate", "estimate_why": "what they cost at PChome"}, {"part_number": "X", "item": "Buzzer", "price_basis": "estimate", "estimate_why": "what they cost at PChome"}])
    assert not got["ok"] and "PSU-12V: only a code" in got["failures"][0] and ", X" not in got["failures"][0]


def test_a_listing_for_one_thing_goes_before_one_with_many_sizes():
    line = {"item": "12 mm push button", "find": "12mm 按鈕開關", "unit_price_ntd": 13}
    many = {"name": "12/16/19/22MM 金屬按鈕開關", "ntd": [13.0, 160.0], "stock": 5}
    one = {"name": "12mm 按鈕開關 自復位", "ntd": [16.0, 16.0], "stock": 5}
    assert price_clerk._best(line, [many, one]) is one


@pytest.mark.parametrize("name, fits", [("XD8-1 8MM 紅色 12V發光二極體", False), ("5V 紅色指示燈", True), ("紅色指示燈 3V5V12V 通用", True), ("指示燈 3~12V", True), ("紅色指示燈 8mm", True), ("指示燈 220V", False)])
def test_a_thing_for_another_voltage_is_not_bought(name, fits):
    line = {"item": "Panel indicator LED 5 V", "find": "5V 紅色 指示燈", "unit_price_ntd": 20}
    assert price_clerk._other_volts(line, name) is not fits


def test_the_choice_passes_over_the_wrong_voltage():
    line = {"item": "12 mm push button", "find": "5V 12mm 按鈕開關", "unit_price_ntd": 13}
    wrong, right = ({"name": f"{v} 12mm 按鈕開關 自復位", "ntd": [ntd, ntd], "stock": 5} for v, ntd in (("12V", 13.0), ("5V", 16.0)))
    assert price_clerk._best({**line, "find": "12mm 按鈕開關"}, [wrong]) is wrong  # only its voltage speaks against it
    assert price_clerk._best(line, [wrong]) is None and price_clerk._best(line, [wrong, right]) is right
