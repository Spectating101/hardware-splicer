"""Does a price rest on something real? The shops' answers here were recorded on 23 Dec 2026, shortened; no test asks a shop anything.

First run, before anything was tuned, over the bought lines of the six finished builds (105) and of the saved jobs under projects/ (358): 39 and 69 found, 4 and 14
not checked, 27 and 31 only a shop's front page or a search, 20 and 0 no product at the link, 4 and 0 a Ruten number Ruten does not know, 1 and 0 a dead page, 9 and 3
a price more than a quarter off, 1 and 1 another product, and 240 saved lines with a supplier's name and no link. Two false alarms: a real 32 GB card was called "another
kind of thing", and all four unknown Ruten numbers were called made up, though Ruten had also forgotten 29 of 40 real listings from 2012 to 2017. One miss: a link for
another chip (MAX706 for a TPS61089) was only reported as a wrong price.
"""
from __future__ import annotations

import json
import time
from pathlib import Path

import pytest

from hardware_splicer import builds, engineering_toolbelt as tb, machine_agent_loop as al, price_evidence as pe

RUTEN = "https://rtapi.ruten.com.tw/api/prod/v2/index.php/prod?id="
PCHOME = "https://ecapi.pchome.com.tw/ecshop/prodapi/v2/prod?id={}&fields=Id,Name,Nick,Price,Qty"
LCSC = "https://wmsc.lcsc.com/ftps/wm/product/detail?productCode="
FRONT = "<title>iCShop 電子材料商城</title>"
PAGE = '<title>x</title><script type="application/ld+json">{"@type":"Product","name":"%s","sku":3190,"offers":{"@type":"Offer","price":"%s","priceCurrency":"%s"}}</script>'
SAID = {
    RUTEN + "22644045850820": (200, "", json.dumps([{"ProdId": "22644045850820", "ProdName": "TP5100鋰電池充電模組1A 2A可調 Type-C雙節", "PriceRange": [25, 26], "StockQty": 3000, "CloseTime": ""}])),
    RUTEN + "21619691632860": (200, "", json.dumps([{"ProdId": "21619691632860", "ProdName": "Lowe Alpine 背包", "PriceRange": [2360, 2360], "StockQty": 0, "CloseTime": "2025/04/12 08:20:35"}])),
    RUTEN + "21830404156606": (200, "", "[]"), RUTEN + "22011345678901": (200, "", "[]"),
    PCHOME.format("DYBE49-A900J83X6"): (200, "", json.dumps({"DYBE49-A900J83X6-000": {"Name": "【Kinyo】18650充電式鋰電池 USB雙槽充電器", "Nick": "", "Price": {"M": 299, "P": 249, "Low": None}, "Qty": 0}})),
    PCHOME.format("DCAC85-A900G1XYZ"): (200, "", "[]"), PCHOME.format("DCAC85-A900G1KQ7"): (200, "", "[]"),
    LCSC + "C78711": (200, "", json.dumps({"code": 200, "result": {"productModel": "SN74HC595N", "brandNameEn": "TI", "catalogName": "Shift Registers", "productPriceList": [
        {"ladder": 1, "usdPrice": 0.9901}, {"ladder": 25, "usdPrice": 0.5}], "stockNumber": 464}})),
    LCSC + "C143579": (200, "", json.dumps({"code": 200, "result": {"productModel": "MAX706SCSA+", "brandNameEn": "MAXIM", "catalogName": "Supervisors", "productPriceList": [{"ladder": 1, "usdPrice": 3.84}]}})),
    LCSC + "C999999999": (200, "", json.dumps({"code": 200, "result": None})),
    "https://www.icshop.com.tw/product-page.php?id=27147": (200, "https://www.icshop.com.tw/", FRONT),
    "https://www.adafruit.com/product/3190": (200, "", PAGE % ("Adafruit DRV8871 DC Motor Driver Breakout Board", "7.50", "USD")),
    "https://core.example.com/bms": (200, "", PAGE % ("3-Cell 18650 BMS Module", "2.10", "AUD")),
    "https://www.mouser.tw/ProductDetail/X/SS-5GL": (200, "", "<title>Access to this page has been denied.</title>"),
    "https://www.digikey.tw/en/products/detail/x/1": (403, "", "<title>Just a moment...</title>"),
    "https://shopee.tw/product/1/2": (200, "", "<html>" + "x" * 30000),
    "https://www.taiwaniot.com.tw/product/pump/": (404, "", "<title>找不到符合條件的頁面</title>"),
    "https://www.meanwell.com/productPdf.aspx?i=523": (404, "", ""),
    "https://archive.org/wayback/available?url=www.meanwell.com%2FproductPdf.aspx%3Fi%3D523": (200, "", json.dumps({"archived_snapshots": {"closest": {"status": "200", "timestamp": "20161109120000"}}})),
}


def shops(url):
    if url not in SAID:
        raise OSError("nobody answers")
    status, final, text = SAID[url]
    return status, final or url, text


def line(item="Part", number="P-1", price=100, source="", **more):
    return {"item": item, "part_number": number, "qty": 1, "unit_price_ntd": price, "origin": "new", "source": source, **more}


def seen(tmp_path, *lines):
    return pe.refresh(tmp_path / "job", list(lines), get=shops, cache=tmp_path / "cache.json")


@pytest.mark.parametrize("row, state, says", [
    (line("TP5100 2-cell charger module", "TP5100", 25, "https://www.ruten.com.tw/item/show?22644045850820"), "found", "the part number is in"),
    (line("Two-slot 18650 charger", "KINYO-2", 249, "https://24h.pchome.com.tw/prod/DYBE49-A900J83X6"), "found", "same kind"),
    (line("Shift register", "SN74HC595N", 31.7, "https://www.lcsc.com/product-detail/C78711.html"), "found", "part number"),
    (line("DRV8871 motor driver breakout", "ADA3190", 240, "https://www.adafruit.com/product/3190"), "found", "drv8871"),
    (line("FR-4 sheet", price=55, source="https://www.ruten.com.tw/item/show?22011345678901"), "wrong", "made up: no product has the number 22011345678901"),
    (line("Cat6 cable", price=60, source="https://24h.pchome.com.tw/prod/DCAC85-A900G1XYZ"), "wrong", "ends in a filler"),
    (line("Cat6 cable", price=60, source="https://24h.pchome.com.tw/prod/DCAC85-A900G1KQ7"), "wrong", "HS cannot tell whether it was made up or is long gone"),
    (line("Pro Micro board", price=195, source="https://www.ruten.com.tw/item/show?21830404156606"), "wrong", "HS cannot tell whether it was made up or is long gone"),
    (line("Backpack", price=2360, source="https://www.ruten.com.tw/item/show?21619691632860"), "wrong", "the link is dead: the listing ended on 2025/04/12"),
    (line("Adapter", price=195, source="https://www.meanwell.com/productPdf.aspx?i=523"), "wrong", "the link is dead: the page does not exist (404); the Internet Archive has a copy of 2016-11-09"),
    (line("RJ45 breakout", price=40, source="https://www.icshop.com.tw/product-page.php?id=27147"), "wrong", "leads to the shop's front page"),
    (line("Pump", price=150, source="https://www.taiwaniot.com.tw/product/pump/"), "wrong", "does not exist (404)"),
    (line("Resistor", price=1, source="https://www.lcsc.com/product-detail/C999999999.html"), "wrong", "LCSC has no part C999999999"),
    (line("TPS61089 boost converter IC", "TPS61089RNRT", 123, "https://jlcpcb.com/partdetail/TexasInstruments-TPS61089RNRT/C143579"), "wrong", "another part number"),
    (line("SN74HC595N shift register module", "SN74HC595N", 31.7, "https://www.lcsc.com/product-detail/C78711.html"), "wrong", "the bare chip, not a module"),
    (line("Water pump, 12 V", price=25, source="https://www.ruten.com.tw/item/show?22644045850820"), "wrong", "another kind of thing"),
    (line("TP5100 charger module", "TP5100", 60, "https://www.ruten.com.tw/item/show?22644045850820"), "wrong", "the price is NT$60, but Ruten asks NT$25 to NT$26"),
    (line("Filament", price=100, source="https://www.ruten.com.tw/"), "wrong", "only Ruten's front page"),
    (line("Filament", price=100, source="https://www.ruten.com.tw/find/?q=PETG"), "wrong", "only Ruten's search"),
    (line("Filament", price=100, source="https://jlcpcb.com/parts"), "wrong", "list of products"),
    (line("Filament", price=100, source="a shop in Taoyuan"), "wrong", "no shop link"),
    (line("Microswitch", "SS-5GL", 25, "https://www.mouser.tw/ProductDetail/X/SS-5GL"), "not_checked", "turns programs away"),
    (line("Relay", price=160, source="https://www.digikey.tw/en/products/detail/x/1"), "not_checked", "turns programs away"),
    (line("Relay", price=160, source="https://shopee.tw/product/1/2"), "not_checked", "cannot read a product"),
    (line("Relay", price=160, source="https://nobody.example.com/product/1"), "not_checked", "no answer"),
    (line("18650 BMS board", price=44, source="https://core.example.com/bms"), "not_checked", "no price HS can compare (2.1 AUD)"),
    (line("Laser-cut plate", price=300, price_basis="estimate", estimate_why="two local quotes for 3 mm acrylic"), "estimate", "two local quotes"),
    (line("Laser-cut plate", price=300, price_basis="estimate", estimate_why="usual"), "wrong", "without estimate_why"),
    (line("Laser-cut plate", price=300, price_basis="estimate", estimate_why="two local quotes for it", source="https://www.adafruit.com/product/3190"), "wrong", "an estimate has no link"),
])
def test_what_each_kind_of_price_rests_on(tmp_path, row, state, says):
    got = seen(tmp_path, row)["lines"][0]
    assert (got["state"], says in got["why"]) == (state, True), got


def test_a_salvaged_part_is_asked_about_only_when_it_is_to_be_bought_from_a_page(tmp_path):
    old = {"origin": "salvaged"}
    rows = [line("Broken toy car", price=200, source="https://www.ruten.com.tw/item/show?22011345678901", **old), line("Old motor", price=0, source="donor:x", **old),
            line("Used supply", price=450, source="https://www.ruten.com.tw/", **old)]
    assert [r["part"] for r in seen(tmp_path, *rows)["lines"]] == ["Broken toy car"] and not seen(tmp_path, *rows)["ok"]
    assert "sold out" in seen(tmp_path, line("Two-slot 18650 charger", price=249, source="https://24h.pchome.com.tw/prod/DYBE49-A900J83X6"))["lines"][0]["why"]


def test_a_search_page_that_calls_itself_a_product_is_none(tmp_path):
    """A comparison site's search page says it is one Product with offers from 199 to 99999: a bench supply at any price was "seen" on it (25 Dec 2026)."""
    from hardware_splicer import buy_instead

    page = lambda low, high: (200, "https://shop.example.com/psu", '<script type="application/ld+json">{"@type":"Product","name":"ATTEN APS15-3A bench supply","offers":{"@type":"AggregateOffer","lowPrice":"%s","highPrice":"%s","priceCurrency":"TWD","offerCount":442}}</script>' % (low, high))  # noqa: E731
    link = "https://shop.example.com/psu"
    many = pe.look(link, lambda url: page(199, 99999))
    assert many["state"] == "not_checked" and "that is a list, not one product" in many["why"]
    assert pe.look(link, lambda url: page(1000, 8000))["state"] == "product"  # one product with its variants
    named = {"item": "ATTEN APS15-3A bench supply", "source": link, "unit_price_ntd": 3029, "does": "part"}
    assert buy_instead.look({"buy_instead": {"answer": "build", "found": [named]}}, {}, {link: many})["state"] == "unseen"
    for url in ("https://feebee.com.tw/bid/%E9%9B%BB/", "https://feebee.com.tw/s/psu/", "https://biggo.com.tw/s/psu/"):
        assert pe.read_link(url)["kind"] == "search"
        old = {"url": url, "state": "product", "name": "ATTEN APS15-3A bench supply", "ntd": [199.0, 99999.0]}  # as it was written down before
        assert buy_instead.look({"buy_instead": {"answer": "build", "found": [{**named, "source": url}]}}, {}, {url: old})["state"] == "unseen"


def test_a_shop_that_does_not_answer_is_never_a_pass_and_never_an_accusation(tmp_path):
    rows = [line("Relay", source="https://nobody.example.com/product/1"), line("Switch", "SS-5GL", 25, "https://www.mouser.tw/ProductDetail/X/SS-5GL")]
    got = seen(tmp_path, *rows)
    assert not got["ok"] and got["failures"] == [] and got["says"] == "2 of 2 pages not opened" and got["count"] == {"found": 0, "estimate": 0, "not_checked": 2, "wrong": 0}


def test_what_was_recorded_is_judged_the_same_without_a_network_and_a_page_is_asked_for_once(tmp_path):
    rows = [line("TP5100 charger module", "TP5100", 25, "https://www.ruten.com.tw/item/show?22644045850820"), line("RJ45 breakout", price=40, source="https://www.icshop.com.tw/product-page.php?id=27147")]
    first = seen(tmp_path, *rows)
    assert pe.check(tmp_path / "job", rows) == first and not first["ok"]

    def never(url):
        raise AssertionError(url)
    again = pe.refresh(tmp_path / "other", rows, get=never, cache=tmp_path / "cache.json")
    assert [r["state"] for r in again["lines"]] == ["found", "wrong"]
    assert [r["state"] for r in pe.check(tmp_path / "nothing", rows)["lines"]] == ["not_checked", "not_checked"]


def test_a_shop_that_is_down_today_does_not_undo_what_it_said(tmp_path):
    row = line("TP5100 charger module", "TP5100", 25, "https://www.ruten.com.tw/item/show?22644045850820")
    seen(tmp_path, row)

    def down(url):
        raise OSError("down")
    assert pe.refresh(tmp_path / "job", [row], get=down, cache=tmp_path / "empty.json")["lines"][0]["state"] == "found"


def test_a_number_of_this_past_year_that_ruten_does_not_know_never_was(monkeypatch):
    monkeypatch.setattr(time, "localtime", lambda *a: time.struct_time((2026, 12, 23, 9, 0, 0, 2, 357, 0)))
    monkeypatch.setattr(time, "strftime", lambda f, *a: "52" if f == "%V" else "2026-12-23 09:00")
    assert "of this past year" in pe._made_up("Ruten", "22644045850829")
    assert "no such week" in pe._made_up("Ruten", "22677045850829")
    assert pe._made_up("Ruten", "21830404156606") is None and pe._made_up("PChome", "DYBE49-A900J83X6") is None


def test_the_tools_own_answer_settles_a_price_and_its_absence_does_not(tmp_path):
    offer = pe.search("ruten", "TP5100", 2, get=lambda url: (200, url, json.dumps({"Rows": [{"Id": 22644045850820}]})) if "/search/" in url else SAID[RUTEN + "22644045850820"])
    assert offer[0]["ntd"] == [25.0, 26.0] and offer[0]["url"].endswith("?22644045850820")
    pe.remember(tmp_path, offer)
    pe.remember(tmp_path, [{"lcsc": "C78711", "mpn": "SN74HC595N", "description": "shift register", "unit_price_usd": 0.99, "price_tiers": [{"qFrom": 1, "qTo": 9, "price": 0.99}]}])
    row = line("Charger module TP5100", "TP5100", 25, offer[0]["url"])
    assert "HS found it at Ruten" in pe.check(tmp_path, [row])["lines"][0]["why"]
    assert pe.check(tmp_path, [line("Shift register", "SN74HC595N", 31.7, "https://jlcpcb.com/partdetail/C78711")])["lines"][0]["state"] == "found"
    assert pe.check(tmp_path, [{**row, "source": "https://www.ruten.com.tw/item/show?22644045850821"}])["lines"][0]["state"] == "not_checked"


def test_the_price_tool_searches_the_shops_and_says_when_one_is_shut(monkeypatch):
    got = tb.call("hs_price_parts", {"query": "玻纖板", "shop": "ruten"})
    assert not got["ok"] and "switched off" in got["problems"][0], "tests never ask a shop"
    monkeypatch.setattr(pe, "search", lambda shop, query, limit: [pe._record("https://24h.pchome.com.tw/prod/A", "product", id="A", name="板", ntd=[9.0, 9.0])])
    got = tb.call("hs_price_parts", {"query": "玻纖板", "shop": "pchome"})
    assert got["ok"] and got["result"][0]["page"] == "https://24h.pchome.com.tw/prod/A"
    ok = tb.call("hs_bom_check", {"lines": [{"item": "plate", "qty": 1, "unit_usd": 3, "price_basis": "estimate"}], "salvage_rejected_because": "none fits"})
    assert not ok["problems"] and "1 estimated" in ok["summary"]


def test_the_loop_asks_only_for_a_suite_that_reads_the_answers_and_keeps_the_tools(tmp_path, monkeypatch):
    job = tmp_path / "job"
    (job / "design").mkdir(parents=True)
    (job / "brief.md").write_text("x")
    (job / "acceptance.py").write_text("print('{}')")
    (job / "design/machine.json").write_text(json.dumps({"bom": [line(source="https://www.icshop.com.tw/product-page.php?id=27147")]}))
    asked = []
    monkeypatch.setattr(pe, "refresh", lambda job, bom: asked.append(len(bom)))
    al.ask_shops(job, job / "design")
    assert asked == []
    (job / "acceptance.py").write_text("# price_evidence")
    al.ask_shops(job, job / "design")
    assert asked == [1]
    monkeypatch.setattr(tb, "call", lambda name, args: {"ok": True, "result": [{"lcsc": "C1", "mpn": "M", "unit_price_usd": 1.0}]})
    run = al._Run(job, [], None)
    try:
        run.call({"tool": "hs_tool", "name": "hs_price_parts", "args": {"query": "M"}})
        assert "LCSC:C1" in json.loads((job / pe.ANSWERS).read_text()) and not list(run.ws.rglob(pe.ANSWERS)), "the designer cannot write its own answers"
    finally:
        run.close()


def test_the_parts_list_says_what_each_price_is_and_hands_on_no_made_up_link(tmp_path):
    rows = [line("TP5100 charger module", "TP5100", 25, "https://www.ruten.com.tw/item/show?22644045850820"), line("FR-4 sheet", price=55, source="https://www.ruten.com.tw/item/show?22011345678901"),
            line("Plate", price=300, price_basis="estimate", estimate_why="two local quotes for it"), line("Relay", price=160, source="https://www.digikey.tw/en/products/detail/x/1"),
            {"item": "Old motor", "origin": "salvaged", "unit_price_ntd": 0, "qty": 1, "source": "donor:x"}]
    pe.refresh(tmp_path, rows, get=shops, cache=tmp_path / "c.json")
    got = builds._parts({"bom": rows}, set(), {}, tmp_path)
    assert [(r["price"] or {}).get("state") for r in got["rows"]] == ["found", "wrong", "estimate", "not_checked", None]
    assert [bool(r["link"]) for r in got["rows"]] == [True, False, False, True, False]
    assert got["rows"][0]["price"]["shop_name"].startswith("TP5100") and got["prices"]["estimate"] == {"lines": 1, "ntd": 300}


def test_no_address_inside_the_house_is_opened(monkeypatch):
    monkeypatch.setenv("HARDWARE_SPLICER_SHOPS", "on")
    with pytest.raises(OSError, match="cannot be reached"):
        pe.web_get("http://127.0.0.1:8799/v1/builds")


def test_a_price_that_is_a_range_says_what_each_variant_costs(tmp_path):
    """A strong agent had to fetch the pages itself to learn which variant costs what (24 Dec 2026)."""
    asked = []

    def get(url):
        asked.append(url)
        if "/search/" in url:
            return 200, url, json.dumps({"Rows": [{"Id": "1"}, {"Id": "2"}]})
        if "rapi.ruten" in url:
            leaf = lambda i, n, p, **k: {"spec_id": i, "parent_id": "0", "spec_name": n, "spec_num": 5, "spec_price": p, "spec_status": "Y", "childs": [], **k}  # noqa: E731
            return 200, url, json.dumps({"data": [{"id": "1", "spec_info": {"specs": {"a": leaf("a", "Y25-V", 140), "b": leaf("b", "Y25-NPN", 180), "c": leaf("c", "colour", 0, childs=["d"]), "d": leaf("d", "red", 190, parent_id="c")}}}]})
        row = lambda i, low, high: {"ProdId": i, "ProdName": f"level sensor {i}", "PriceRange": [low, high], "SellerId": "77", "ShippingCost": 60, "StockQty": 3}  # noqa: E731
        return 200, url, json.dumps([row("1", 140, 190), row("2", 90, 90)])
    got = pe.search("ruten", "level", get=get)
    assert got[0]["variants"] == [{"name": "Y25-V", "ntd": 140.0, "stock": 5}, {"name": "Y25-NPN", "ntd": 180.0, "stock": 5}, {"name": "colour / red", "ntd": 190.0, "stock": 5}]
    assert "variants" not in got[1] and got[1]["seller"] == "77" and got[1]["delivery_ntd"] == 60 and "gno=1&" in asked[-1]
    plain = pe.search("ruten", "level", get=lambda url: (500, url, "") if "rapi.ruten" in url else get(url))
    assert len(plain) == 2 and "variants" not in plain[0]


def test_delivery_is_counted_once_for_each_seller(tmp_path):
    """"Within NT$800" passed with parts from five sellers, each of whom charges delivery (24 Dec 2026)."""
    from hardware_splicer import builds

    said = {f"Ruten:2264404585082{n}": {"url": "x", "shop": "Ruten", "state": "product", "id": f"2264404585082{n}", "name": "relay module", "ntd": [90.0, 90.0], "seller": who, "delivery_ntd": cost}
            for n, who, cost in ((1, "a", 60.0), (2, "a", 45.0), (3, "b", 70.0))}
    (tmp_path / pe.ANSWERS).write_text(json.dumps(said))
    rows = [line("Relay module", "R1", 90, f"https://www.ruten.com.tw/item/show?2264404585082{n}") for n in (1, 2, 3)]
    got = pe.check(tmp_path, rows)
    assert got["delivery"] == {"sellers": 2, "ntd": 130, "silent": 0} and pe.check(tmp_path / "nobody", rows)["delivery"] is None
    left = lambda most: [n for n in builds._untested({"budget_ntd": most}, {"prices": got, "parts_ntd": 270}) if n["kind"] == "budget"]  # noqa: E731
    assert "takes it over" in left(300)[0]["why"] and not left(500) and not left(None)


def test_an_answer_that_names_no_seller_is_filled_up_from_the_page(tmp_path, monkeypatch):
    url = "https://www.ruten.com.tw/item/show?22644045850820"
    monkeypatch.setitem(SAID, RUTEN + "22644045850820", (200, "", json.dumps([{**json.loads(SAID[RUTEN + "22644045850820"][2])[0], "SellerId": "7", "ShippingCost": 60}])))
    row, job = line("TP5100 charger", "TP5100", 25, url), tmp_path / "job"
    job.mkdir()
    (job / pe.ANSWERS).write_text(json.dumps({"Ruten:22644045850820": {"url": url, "shop": "Ruten", "state": "product", "why": "", "at": "2026-12-24 05:59", "id": "22644045850820", "name": "TP5100", "ntd": [25, 26]}}))
    pe.refresh(job, [row], get=shops, cache=tmp_path / "cache.json")
    got = pe.record_of(row, *pe.recorded(job))
    assert (got["seller"], got["delivery_ntd"], got["at"]) == ("7", 60.0, "2026-12-24 05:59")
