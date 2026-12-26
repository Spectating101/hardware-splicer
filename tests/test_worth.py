"""What a thing is worth: the rules, and the ways somebody could be fooled by a price."""
from __future__ import annotations

import datetime as dt
import json

import pytest

from hardware_splicer import price_evidence as pe, worth, worth_case as wc

TODAY = dt.date(2026, 12, 26)
SHOP = "https://shop.example.tw/products/"


def page(name, low, high=None, **more):
    """What HS wrote down of a shop's page."""
    return {"url": SHOP + name, "shop": "shop.example.tw", "state": "product", "why": "", "name": name, "ntd": [low, high or low], "at": "2026-12-26 10:00", **more}


def find(name="turner", price=2000, does="all", **more):
    return {"item": f"a {name}", "source": SHOP + name, "unit_price_ntd": price, "does": does, "on": "2026-12-26", "condition": "new", **more}


def line(name="parts", ntd=500, **more):
    return {"name": name, "qty": 1.0, "ntd": ntd, "basis": worth.SEEN, "own": False, "thing": None, "link": SHOP + name, "on": "2026-12-26", **more}


HOURS = {"by": "the test", "steps": [{"step": "1", "first": 2, "again": 1}]}
FEE = {"where": "a shop", "share": 0.1, "source": "https://shop.example.tw/fees", "on": "2026-12-20"}


def reckon(said=None, pages=(), lines=None, quotes=None, **more):
    design = {"title": "a turner", "lines": [line()] if lines is None else lines, "delivery": {"ntd": 60.0, "estimated": False}, "steps": ["Make it"], **more}
    return worth.reckon(said or {}, design, {}, {p["url"]: p for p in pages}, quotes or {}, today=TODAY)


def quote(name, words, stands=True):
    return {SHOP + name: {"quotes": {worth.flat(words): stands}}}


def sold(name, price, n=5, **more):
    return find(name, price, price_is="sold", sold=n, quote="已售出 5 件", **more)


# ------------------------------------------------------------------------------------------------------------ the verdicts

def test_nothing_known_is_said_as_such_and_names_the_one_thing_to_find_out():
    got = reckon()
    assert got["verdict"]["is"] == "not_known" and "finished one costs" in got["verdict"]["next"]
    assert got["price"]["ntd"] is None and got["demand"]["level"] == "not_looked" and got["hours"]["first"] is None
    assert reckon(lines=[])["cost"]["one"] is None


def test_a_finished_one_that_costs_no_more_is_bought():
    got = reckon({"sells": [find(price=600)]}, [page("turner", 600)])
    assert got["verdict"]["is"] == "buy" and [b["ntd"] for b in got["verdict"]["because"]] == [[660, 660], [560, 560]]  # both at the door
    assert got["verdict"]["because"][0]["basis"] == "seen" and got["verdict"]["because"][0]["from"][0]["on"] == "2026-12-26"


def test_a_third_dearer_is_a_tie_and_beyond_it_one_builds_for_oneself():
    assert reckon({"sells": [find(price=680)]}, [page("turner", 680)])["verdict"]["is"] == "buy"
    got = reckon({"sells": [find(price=2000)], "hours": HOURS}, [page("turner", 2000)])
    assert got["verdict"]["is"] == "build_for_yourself" and "NT$1,500" in got["verdict"]["says"]


def test_somebody_who_wants_it_for_himself_reads_nothing_about_selling():
    got = reckon({"for": "own", "sells": [find(price=2000)]}, [page("turner", 2000)])
    assert got["verdict"]["is"] == "build_for_yourself" and got["verdict"]["says"].endswith("whose hours nobody has said.")


def test_the_persons_own_rate_counts_and_turns_the_answer():
    said = {"sells": [find(price=2000)], "hours": {"by": "x", "steps": [{"step": "1", "first": [9, 11]}]}}
    design = {"lines": [line()], "delivery": {"ntd": 60.0}, "steps": ["Make it"]}
    one = lambda rate: worth.reckon(said, design, {}, {SHOP + "turner": page("turner", 2000)}, {}, rate, TODAY)  # noqa: E731
    assert one(None)["verdict"]["is"] == "build_for_yourself" and one(200)["verdict"]["is"] == "buy"
    assert one(200)["yardstick"]["ntd"] == 200 and one(None)["yardstick"]["link"].startswith("https://www.mol.gov.tw")


def test_none_on_sale_after_a_search_is_not_the_same_as_nobody_looked():
    assert reckon(searched=["turner"])["verdict"]["is"] == "build_for_yourself"
    assert reckon()["verdict"]["is"] == "not_known"


def test_to_sell_needs_a_sale_and_a_market_that_hs_saw():
    said = {"for": "sell", "sells": [sold("a", 2000), sold("b", 2200)], "hours": HOURS, "fee": FEE}
    pages, both = [page("a", 2000), page("b", 2200)], {**quote("a", "已售出 5 件"), **quote("b", "已售出 5 件")}
    got = reckon(said, pages, quotes=both)
    assert got["verdict"]["is"] == "build_to_sell" and got["demand"]["level"] == "market" and got["price"]["seen_sold"]
    for less in ({"fee": {}}, {"hours": {}}, {"sells": [sold("a", 2000)]}):  # what the place keeps, the hours, or a second page is missing
        assert reckon({**said, **less}, pages, quotes=both)["verdict"]["is"] == "not_known"


def test_what_costs_more_than_it_fetches_is_not_built_to_sell():
    got = reckon({"for": "sell", "sells": [find(price=400)]}, [page("turner", 400)])
    assert got["verdict"]["is"] == "do_not" and got["left"]["ten"]["pays"] == "no" and got["left"]["ten"]["ntd"][1] <= 0
    few = reckon({"for": "sell", "sells": [find(price=900)], "hours": {"steps": [{"step": "1", "first": 10}]}}, [page("turner", 900)])
    assert few["verdict"]["is"] == "do_not" and few["left"]["ten"]["ntd"][1] > 0 and few["left"]["needs_ntd"] > 2000  # something is left, and far too little for ten hours


def test_guessed_costs_and_told_buyers_never_make_it_pay():
    said = {"for": "sell", "sells": [sold("a", 2000), sold("b", 2200)], "hours": HOURS, "fee": FEE}
    pages, both = [page("a", 2000), page("b", 2200)], {**quote("a", "已售出 5 件"), **quote("b", "已售出 5 件")}
    guessed = reckon(said, pages, [line(basis=worth.ESTIMATE)], both)
    assert guessed["verdict"]["is"] == "not_known" and "guessed parts" in guessed["verdict"]["next"]
    asks = [{"is": "request", "says": "wants one", "source": f"https://jobs.example.tw/case/{n}", "on": "2026-12-01", "does": "all"} for n in range(5)]
    assert reckon({"demand": asks})["demand"]["level"] == "some"  # five pages that HS has not read


def test_a_find_that_does_not_say_what_it_does_is_left_out_and_two_variants_are_two_finds():
    assert "does the job" in reckon({"sells": [find(does=None)]}, [page("turner", 2000)])["left_out"][0]["why"]
    many = page("turner", 199, 2400, variants=[{"name": "small", "ntd": 199.0}, {"name": "large", "ntd": 2400.0}])
    got = reckon({"sells": [find(price=199, variant="small"), find(price=2400, variant="large")]}, [many], finds=[find(price=199)])["price"]
    assert [r["ntd"] for r in got["rows"]] == [199, 2400]


ASKED = {"is": "request", "says": "wants one", "source": "https://jobs.example.tw/case/1", "on": "2026-12-01", "pays_ntd": 9000, "does": "all", "quote": "徵求一台轉盤機", "open": True}


def test_an_open_request_is_one_customer_and_only_where_hs_saw_it():
    seen = {ASKED["source"]: {"quotes": {worth.flat(ASKED["quote"]): True}}}
    got = reckon({"for": "sell", "demand": [ASKED], "hours": HOURS}, quotes=seen)
    assert got["verdict"]["is"] == "build_to_sell" and "One piece" in got["verdict"]["says"] and "before you buy a part" in got["verdict"]["next"]
    told = reckon({"for": "sell", "demand": [ASKED], "hours": HOURS})
    assert told["verdict"]["is"] == "not_known" and told["demand"]["customer"] is None


def test_what_was_asked_for_once_is_not_built_before_somebody_orders_it():
    got = reckon({"for": "sell", "demand": [{**ASKED, "open": False}], "hours": HOURS})
    assert got["verdict"]["is"] == "do_not" and "before somebody orders it" in got["verdict"]["says"]
    dear = reckon({"for": "sell", "demand": [{**ASKED, "pays_ntd": 300}], "hours": HOURS})
    assert dear["verdict"]["is"] == "do_not" and dear["left"]["one"]["ntd"] == [-260, -260]


def test_a_design_may_say_itself_that_it_must_not_be_made():
    got = reckon({"must_not": {"why": "It opens lithium cells."}, "sells": [sold("a", 9000)]}, [page("a", 9000)], quotes=quote("a", "已售出 5 件"))
    assert got["verdict"]["is"] == "do_not" and got["verdict"]["says"] == "It opens lithium cells."


# ------------------------------------------------------------------------------------------------------------- the ways to be fooled

def test_a_price_of_another_variant_carries_nothing():
    many = page("turner", 199, 2400, variants=[{"name": "plate only", "ntd": 199.0}, {"name": "with motor", "ntd": 2400.0}])
    said = lambda **more: reckon({"sells": [find(price=199, **more)]}, [many])  # noqa: E731
    assert said()["price"]["ntd"] is None and "sells several things" in said()["left_out"][0]["why"]
    assert "costs NT$2,400" in said(variant="with motor")["left_out"][0]["why"]
    assert "nothing called" in said(variant="deluxe")["left_out"][0]["why"]
    assert reckon({"sells": [find(price=2400, variant="with motor")]}, [many])["price"]["buy"]["ntd"] == 2400


def test_a_price_without_delivery_is_made_one_with_delivery():
    got = reckon({"sells": [find(price=500)]}, [page("turner", 500)])["price"]["buy"]
    assert got["door_ntd"] == 560 and got["delivery_said"] is False
    assert reckon({"sells": [find(price=500)]}, [page("turner", 500, delivery_ntd=150.0)])["price"]["buy"]["door_ntd"] == 650
    far = {**find(price=500), "source": "https://shop.example.com/products/turner"}
    assert reckon({"sells": [far]})["price"]["buy"]["door_ntd"] == 800  # from abroad
    unknown = reckon({"sells": [find(price=5000)]}, [page("turner", 5000)], delivery={"ntd": 60.0, "estimated": True, "open": "HS does not know yet who sells 9 of the parts"})
    assert unknown["cost"]["at_least"] and unknown["verdict"]["is"] == "not_known" and "parcels" in unknown["verdict"]["next"]


def test_a_listing_is_no_demand_and_one_buyer_no_market():
    offer = {"is": "listing", "says": "one for sale", "source": SHOP + "x", "on": "2026-12-26", "does": "all"}
    got = reckon({"demand": [offer], "looked_for_demand": ["a board"]})["demand"]
    assert got["level"] == "none" and got["people"] == 0
    one = {"is": "request", "says": "wants one", "source": "https://jobs.example.tw/case/1", "on": "2026-12-01", "does": "all"}
    assert reckon({"demand": [one, dict(one)]})["demand"]["people"] == 1  # the same page twice
    crowd = reckon({"demand": [{**one, "people": 500}]})["demand"]
    assert crowd["people"] == 1 and crowd["level"] == "some"  # a number that no page was seen to give
    boast = {**one, "people": 500, "quote": "徵求一台轉盤機"}
    assert reckon({"demand": [boast]}, quotes={one["source"]: {"quotes": {worth.flat(boast["quote"]): True}}})["demand"]["people"] == 1  # the words are there, the number is not in them
    near = reckon({"demand": [{**one, "does": "part"}, {**one, "source": one["source"] + "2", "where": "abroad"}]})["demand"]
    assert near["level"] == "near" and near["people"] == 0
    assert reckon({"demand": [{**one, "on": "2025-01-01"}]})["demand"]["signs"] == []


def test_what_a_finished_one_needs_beside_it_is_part_of_its_price():
    load = {**{k: v for k, v in find("load", 300).items() if k != "does"}}
    got = reckon({"sells": [find(price=500, **{"with": [load]})]}, [page("turner", 500), page("load", 300)])["price"]["buy"]
    assert got["door_ntd"] == 560 + 360 and got["with"][0]["ntd"] == 300
    assert "carries no price" in reckon({"sells": [find(price=500, **{"with": [{**load, "source": ""}]})]}, [page("turner", 500)])["left_out"][0]["why"]


def test_the_shops_own_count_of_sales_counts_without_a_word_of_the_design():
    got = reckon({"sells": [find(price=500)]}, [page("turner", 500, sold=128)])
    assert got["price"]["sold"] == 128 and not got["price"]["at_most"] and got["demand"]["people"] == 128 and got["demand"]["level"] == "some"


def test_sales_of_one_half_are_no_sales_of_the_set():
    load = {k: v for k, v in find("load", 300).items() if k != "does"}
    row = reckon({"sells": [find(price=500, **{"with": [load]})]}, [page("turner", 500, sold=128), page("load", 300)])["price"]["rows"][0]
    assert row["price_is"] == "asked" and row["sold"] == 0 and "128 of the first" in row["note"]


def test_where_the_pages_name_does_not_show_that_it_is_this_hs_does_not_vouch_for_it():
    motor = {**find(price=500), "item": "Motor for a plate"}
    got = reckon({"sells": [motor]}, [page("turner", 500, sold=9) | {"name": "攝影 相機 電池"}])["price"]
    assert got["buy"]["basis"] == "told" and got["buy"]["page_name"] == "攝影 相機 電池" and not got["seen_sold"]


def test_an_asking_price_is_not_taken_for_a_sale():
    unproven = reckon({"for": "sell", "sells": [sold("a", 2000)], "hours": HOURS}, [page("a", 2000)])
    assert unproven["price"]["at_most"] and unproven["price"]["sold"] == 0 and unproven["price"]["rows"][0]["price_is"] == "asked"
    denied = reckon({"sells": [sold("a", 2000)]}, [page("a", 2000)], quotes=quote("a", "已售出 5 件", False))
    assert "does not say so" in denied["price"]["rows"][0]["note"]
    assert reckon({"sells": [sold("a", 2000)]}, [page("a", 2000)], quotes=quote("a", "已售出 5 件"))["price"]["sold"] == 5


@pytest.mark.parametrize("change, why", [({"source": ""}, "no page"), ({"on": ""}, "no day"), ({"on": "2027-02-01"}, "not come yet"), ({"on": "2026-01-01"}, "too long ago"), ({"unit_price_ntd": None}, "price"), ({"source": "https://shop.example.tw/search?q=turner"}, "search")])
def test_no_figure_without_page_and_day(change, why):
    got = reckon({"sells": [{**find(), **change}]})
    assert got["price"]["ntd"] is None and why in got["left_out"][0]["why"]


def test_what_hs_read_on_the_page_goes_before_what_is_told():
    other = reckon({"sells": [find(price=200)]}, [page("turner", 2000)])["price"]["buy"]
    assert other["ntd"] == 2000 and other["basis"] == "seen" and other["note"] == "NT$200 was written down, the page says NT$2,000"
    told = reckon({"sells": [find(price=700)]})
    assert told["price"]["buy"]["basis"] == "told" and "Look at its page yourself" in reckon({"sells": [find(price=500)]})["verdict"]["next"]


def test_only_doing_a_part_of_it_needs_what_it_lacks():
    assert reckon({"sells": [find(price=500, does="part")]}, [page("turner", 500)])["verdict"]["is"] == "buy"
    part = reckon({"sells": [find(price=500, does="part", lacks="it takes no pictures")]}, [page("turner", 500)])
    assert part["price"]["buy"] is None and part["price"]["part"][0]["lacks"]


def test_an_estimate_is_a_range_and_a_pack_that_lasts_moves_only_the_low_end():
    got = reckon({"lasts": {"kit": 10}}, lines=[line("resistor kit", 100, basis=worth.ESTIMATE), line("motor", 200)])["cost"]
    assert got["one"] == [335, 385] and got["basis"] == worth.ESTIMATE and got["estimated_ntd"] == 100
    assert got["each_of_ten"] == [round((75 + 2000 + 60) / 10), round((1250 + 2000 + 60) / 10)]


def test_ten_of_them_need_ten_of_what_one_had():
    oven = {**line("glass plate", None), "own": True, "thing": "own-1", "basis": None}
    got = reckon(lines=[line(), oven], things=[{"name": "a dead oven"}])
    assert got["cost"]["one"] == [560, 560] and got["cost"]["ten_at_least"] and got["cost"]["again_unknown"] == ["a dead oven"]
    own = {"own": [{"thing": "dead oven", **{k: v for k, v in find("oven", 200).items() if k != "does"}}]}
    known = reckon(own, [page("oven", 200)], lines=[line(), oven], things=[{"name": "a dead oven"}])["cost"]
    assert known["own"][0]["brings"] == [200, 200] and known["each_of_ten"] == [round((5000 + 60 + 1800) / 10)] * 2
    left_over = reckon({"own": [{"thing": "dead oven", "comes_with": "parts"}]}, lines=[line(), oven], things=[{"name": "a dead oven"}])["cost"]
    assert not left_over["own"] and not left_over["ten_at_least"]


def test_a_tool_is_paid_once():
    got = reckon({"tools": [{"line": "tap"}]}, lines=[line(), line("screw tap", 100)])["cost"]
    assert got["one"] == [660, 660] and got["each_of_ten"] == [round((5000 + 60 + 100) / 10)] * 2 and got["once"] == ["screw tap"]


def test_steps_without_a_time_leave_the_hours_open():
    got = reckon({"hours": {"by": "x", "steps": [{"step": "Make it", "first": [1, 2], "again": 1}]}}, steps=["Make it", "Try it"])["hours"]
    assert got["first"] == [1, 2] and got["untimed"] == ["Try it"] and got["at_least"]


def test_the_figure_that_moves_it_most_is_named():
    got = reckon({"sells": [find("a", 900), find("b", 3000, condition="used")], "hours": HOURS}, [page("a", 900), page("b", 3000)])["moves"]
    assert got["is"] in ("p", "c", "h") and got["swing"] > 0 and got["left"][0] < got["left"][1]


def test_what_stands_in_the_way_is_asked_and_not_answered():
    way = reckon({"way": {"radio": True, "mains": False}})["way"]
    assert [a["is"] for a in way["ask"]] == ["radio", "always", "always"] and all(a["ask"].endswith("?") for a in way["ask"]) and way["unsaid"] == ["battery"]


# ------------------------------------------------------------------------------------------------------------------- mending

def mend(works, as_is=None, known=True, for_="own", **more):
    said = {"kind": "mend", "for": for_, "hours": HOURS, "fee": FEE, "mend": {"fault_known": known, "works": [sold("good", works)], **({"as_is": [find("broken", as_is, condition="used")]} if as_is else {})}, **more}
    return reckon(said, [page("good", works), page("broken", as_is or 1)], quotes=quote("good", "已售出 5 件"))["verdict"]


def test_a_repair_is_held_against_one_that_works():
    assert mend(2000)["is"] == "mend" and "less than one that works" in mend(2000)["says"]
    assert mend(400)["is"] == "do_not"
    assert mend(400, as_is=300)["is"] == "sell_parts"
    unknown = mend(2000, known=False)
    assert unknown["is"] == "not_known" and "at fault" in unknown["next"]
    assert mend(400, known=False)["is"] == "do_not"  # whatever the fault is, it already costs too much


def test_mending_to_sell_counts_what_it_brings_unmended():
    assert mend(3000, as_is=500, for_="sell")["is"] == "mend"
    assert mend(1000, as_is=900, for_="sell")["is"] == "sell_parts"


# ------------------------------------------------------------------------------------------------------- reading a design

@pytest.fixture
def job(tmp_path, monkeypatch):
    monkeypatch.setenv("HARDWARE_SPLICER_STATE_DIR", str(tmp_path / "state"))
    folder = tmp_path / "job"
    (folder / "design").mkdir(parents=True)
    (folder / "design/machine.json").write_text(json.dumps({"bom": [
        {"item": "Glass plate", "qty": 1, "origin": "salvaged", "owned": "own-1", "unit_price_ntd": 0},
        {"item": "a motor", "qty": 2, "unit_price_ntd": 100, "source": SHOP + "motor", "origin": "new"},
        {"item": "wood", "qty": 1, "unit_price_ntd": 40, "price_basis": "estimate", "estimate_why": "an offcut at a DIY shop"}],
        "buy_instead": {"answer": "build", "searched": ["轉盤"], "found": [{"item": "a turner", "source": SHOP + "turner", "unit_price_ntd": 1900, "on": "2026-12-26", "condition": "new", "does": "all"}]}}), encoding="utf-8")
    (folder / "design/assembly.md").write_text("# How\n\n## 1. Cut the wood\n\n## 2. Fit the motor\n", encoding="utf-8")
    (folder / ".hs-job.json").write_text(json.dumps({"have": [{"name": "a dead microwave oven"}]}), encoding="utf-8")
    return folder


def shop(url):
    if url.endswith("/motor"):
        return 200, url, '<script type="application/ld+json">{"@type": "Product", "name": "a motor", "offers": {"price": 100, "priceCurrency": "TWD"}}</script>'
    if url.endswith("/turner"):
        return 200, url, '<script type="application/ld+json">{"@type": "Product", "name": "a turner", "offers": {"price": 1900, "priceCurrency": "TWD"}}</script><script>{"n":"\\u5df2\\u552e\\u51fa 7 \\u4ef6"}</script>'
    raise OSError("nobody answers")


def test_a_job_folder_with_the_finds_that_were_made_before_it_was_drawn(job, tmp_path, monkeypatch):
    record = pe._record
    monkeypatch.setattr(pe, "_record", lambda *a, **k: record(*a, **k) | {"at": f"{TODAY} 12:00"})  # its pages are opened on the test's day, whatever day it is here
    got = wc.of_folder(job, TODAY)
    assert got["cost"]["one"] == [225, 375] and got["cost"]["own"][0]["thing"] == "a dead microwave oven" and got["hours"]["untimed"] == ["Cut the wood", "Fit the motor"]
    assert got["price"]["buy"]["basis"] == "told" and got["not_opened"] == 1
    wc.hand_in(job, {"sells": [{"item": "a turner", "source": SHOP + "turner", "unit_price_ntd": 1900, "on": "2026-12-26", "condition": "new", "does": "all", "price_is": "sold", "sold": 7, "quote": "已售出 7 件"}]})
    got = wc.look_up_folder(job, shop, TODAY, tmp_path / "cache.json")
    assert (job / "design/worth.json").is_file() and got["not_opened"] == 0
    assert len(got["price"]["rows"]) == 1 and got["price"]["buy"]["basis"] == "seen" and got["price"]["sold"] == 7  # one find, though it stands in both places
    assert got["cost"]["one"] == [275, 325]  # the motor's page was opened, the wood and the parcel stay a guess
    assert "BUILD IT FOR YOURSELF" in wc.say(got)[0]


def test_a_part_that_costs_something_else_today_is_counted_as_listed_and_the_range_takes_in_today(job, tmp_path):
    dearer = lambda url: (200, url, shop(url)[2].replace('"price": 100', '"price": 160'))  # noqa: E731
    got = wc.look_up_folder(job, dearer, TODAY, tmp_path / "cache.json")["cost"]
    assert [(q["ntd"], q["now"], q["basis"]) for q in got["from"] if q["name"] == "a motor"] == [(100.0, 160.0, "seen")]
    assert got["point"] == 300 and got["one"] == [275, 445]


def test_a_kept_projects_papers_are_read_too(job):
    (job / "design/project.json").write_text(json.dumps({"title": "A turner", "budget_ntd": 700, "have": [{"name": "a dead oven"}], "steps": [{"title": "Cut"}], "parts": [
        {"name": "plate", "qty": 1, "from": "own", "donor": "own-1"}, {"name": "motor", "qty": 1, "from": "buy", "unit_ntd": 71, "price": "shop", "link": SHOP + "motor", "seen_on": "2026-12-24"},
        {"name": "Delivery from both", "qty": 1, "from": "buy", "unit_ntd": 130, "price": "shop", "link": SHOP + "motor", "seen_on": "2026-12-24"}]}), encoding="utf-8")
    got = wc.of_folder(job, TODAY)["cost"]
    assert got["one"] == [201, 201] and got["delivery"] == [130, 130] and [q["on"] for q in got["from"]] == [None, "2026-12-24"] and got["own"][0]["thing"] == "a dead oven"


def test_every_seller_nobody_knows_yet_is_a_parcel_that_may_come(job):
    m = json.loads((job / "design/machine.json").read_text(encoding="utf-8"))
    m["bom"] = [{"item": f"part {n}", "qty": 1, "unit_price_ntd": 50, "source": f"https://www.ruten.com.tw/item/show?2261439499838{n}", "origin": "new"} for n in range(3)]
    (job / "design/machine.json").write_text(json.dumps(m), encoding="utf-8")
    got = wc.of_folder(job, TODAY)
    assert got["cost"]["at_least"] and "3 of the parts" in got["cost"]["delivery_open"]


def test_on_a_live_desk_only_what_hs_read_itself_counts_as_seen(job, monkeypatch):
    from hardware_splicer import builds

    pe._write(job / pe.CHECKS, {SHOP + "turner": page("turner", 1900, sold=500)})  # as an agent could write it on its desk
    state = {"id": "abc", "job_dir": str(job), "title": "A turner", "request": {}, "live": True}
    assert wc.of_state(state, TODAY)["price"]["buy"]["basis"] == "told" and wc.of_state(state, TODAY)["price"]["sold"] == 0
    pe._write(builds.root() / "abc" / pe.CHECKS, {SHOP + "turner": page("turner", 1900, sold=5)})
    assert wc.of_state(state, TODAY)["price"]["buy"]["basis"] == "seen" and wc.of_state(state, TODAY)["price"]["sold"] == 5


def test_a_wish_before_anything_is_designed(monkeypatch, tmp_path):
    monkeypatch.setenv("HARDWARE_SPLICER_STATE_DIR", str(tmp_path))
    got = wc.of_fields({"thing": "a turner", "rough": {"ntd": 900, "counts": "motor, board, wood"}, "sells": [find(price=700)]}, None, False, today=TODAY)
    assert got["verdict"]["is"] == "buy" and got["cost"]["one"] == [675, 1125] and got["cost"]["basis"] == worth.ESTIMATE
    line_ = wc.of_wish("Make me a camera", [{"name": "cracked Android phone"}, {"name": "an odd thing"}])
    assert "NT$" in line_["says"] and "Nov 2026" in line_["says"] and "not known yet" in line_["says"] and line_["own"][1]["ntd"] is None
    assert wc.of_wish("", [])["says"] == ""


def test_a_verdict_of_ones_own_is_refused():
    for bad in ({"verdict": "build_to_sell"}, {"sells": "many"}, {"kind": "steal"}, {"hours": 7}, []):
        with pytest.raises(wc.BadWorth):
            wc.checked(bad)


def test_the_web_routes(monkeypatch, tmp_path, job):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from hardware_splicer import worth_api

    app = FastAPI()
    app.include_router(worth_api.create_worth_router(lambda i: {"id": i, "job_dir": str(job), "title": "A turner", "request": {"have": [{"name": "a dead microwave oven"}]}}), prefix="/v1/builds")
    web = TestClient(app)
    monkeypatch.setattr(pe, "allowed", lambda: False)
    got = web.get("/v1/builds/abc/worth").json()
    assert got["verdict"]["is"] == "build_for_yourself" and got["rate_ntd_h"] is None
    assert web.put("/v1/builds/worth/hour", json={"rate_ntd_h": 250}).json() == {"rate_ntd_h": 250.0}
    assert web.get("/v1/builds/abc/worth").json()["yardstick"]["ntd"] == 250
    assert web.put("/v1/builds/worth/hour", json={"rate_ntd_h": "much"}).status_code == 422
    assert web.put("/v1/builds/worth/hour", json={"rate_ntd_h": None}).json() == {"rate_ntd_h": None}
    assert web.post("/v1/builds/worth", json={"goal": "a lamp", "have": []}).json()["says"].startswith("What the new thing is worth")
    assert web.post("/v1/builds/worth", json={"goal": 7}).status_code == 422
