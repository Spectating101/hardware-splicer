"""What a list costs is the parts and the delivery, by seller; what a shop did not say is an estimate; one parcel less is named."""
from __future__ import annotations

import pytest

from hardware_splicer import price_evidence as pe, whole_bill as wb


@pytest.fixture(autouse=True)
def _no_pages_kept_from_before(tmp_path, monkeypatch):
    """A seller's name is taken from the shop pages this machine has kept; here none are."""
    monkeypatch.setenv("HARDWARE_SPLICER_TMP_ROOT", str(tmp_path))


def _offer(number, name, ntd, seller, delivery=60.0):
    return {f"Ruten:{number}": pe._record(f"https://www.ruten.com.tw/item/show?{number}", "product", id=number, name=name, ntd=[ntd, ntd], seller=seller, delivery_ntd=delivery)}


def _line(number, item, ntd, find, **more):
    return {"item": item, "find": find, "part_number": f"P-{number[-3:]}", "qty": 1, "unit_price_ntd": ntd, "source": f"https://www.ruten.com.tw/item/show?{number}", **more}


OFFERS = {**_offer("22645115300874", "XL4015 降壓 恆流 模組", 41.0, "7"), **_offer("22013376377494", "12V 繼電器模組 1路 光耦", 38.0, "7"), **_offer("22644050722521", "PG7 防水接頭 尼龍", 11.0, "9", 65.0),
          **_offer("22007279186611", "PG7 防水接頭 尼龍 黑", 15.0, "7")}
BOM = [_line("22645115300874", "Step-down converter module", 41, "XL4015 降壓 模組"), _line("22013376377494", "Relay module 12 V", 38, "12V 繼電器模組 1路"), _line("22644050722521", "Waterproof connector PG7", 11, "PG7 防水接頭"),
       {"item": "Battery plug", "qty": 1, "unit_price_ntd": 80, "price_basis": "estimate", "estimate_why": "a guess from repair shops"},
       {"item": "adapter", "origin": "salvaged", "source": "donor:own-1", "unit_price_ntd": 0}]


def test_parts_and_delivery_by_seller_against_the_budget():
    got = wb.bill(BOM, OFFERS, {}, 250)
    assert [(s["name"], s["parts"], s["parts_ntd"], s["delivery_ntd"], s["estimated"]) for s in got["sellers"]] == [("seller 7", 2, 79, 60, False), ("seller 9", 1, 11, 65, False)]
    assert (got["parts_ntd"], got["delivery_ntd"], got["total_ntd"], got["over_ntd"], got["no_shop"]["parts"]) == (170, 125, 295, 45, 1)


def test_a_list_that_says_itself_what_the_sending_costs_is_not_charged_twice():
    got = wb.bill([*BOM, {"part_number": "POST", "item": "Delivery from two sellers", "qty": 1, "unit_price_ntd": 125, "price_basis": "estimate"}], {}, {}, 250)
    assert (got["parts_ntd"], got["delivery_ntd"], got["total_ntd"], got["delivery_estimated"]) == (170, 125, 295, 0)


def test_the_same_thing_at_a_seller_on_the_list_is_named():
    got = wb.bill(BOM, OFFERS, {})["elsewhere"]
    assert [(e["part"], e["name"], e["ntd"], e["saves_ntd"]) for e in got] == [("Waterproof connector PG7", "seller 7", 15.0, 61)]


def test_a_delivery_the_shop_did_not_say_is_an_estimate():
    got = wb.bill([_line("22645115300874", "Converter module", 41, "XL4015")], {}, {})
    assert got["sellers"][0]["estimated"] and got["delivery_estimated"] == 1 and got["delivery_ntd"] == wb.PARCEL_NTD
    abroad = wb.bill([{"item": "chip", "qty": 1, "unit_price_ntd": 5, "source": "https://www.lcsc.com/product-detail/C2040.html"}], {}, {})
    assert abroad["delivery_ntd"] == wb.FROM_ABROAD_NTD
    assert wb.bill([], {}, {}) is None


def test_a_shop_under_tw_in_front_is_no_shop_abroad():
    assert not wb._abroad("tw.bid.yahoo.com") and not wb._abroad("shop.example.tw") and wb._abroad("shop.example.com")
