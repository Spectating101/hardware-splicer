"""Three tabs, one sum: "Parts and cost", "Checks" and "Worth" of a project never say three things, whatever form its papers have. And finds handed in for a version that is kept change nothing else about it."""
from __future__ import annotations

import datetime as dt
import json
import shutil
import time

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from hardware_splicer import builds, kept_projects, price_evidence as pe, worth_case as wc
from hardware_splicer.builds_api import create_builds_router

RUTEN = "https://www.ruten.com.tw/item/show?"
DAY = time.strftime("%Y-%m-%d")


def shop(number, price, **more):
    """A shop's answer as HS keeps it."""
    return {f"Ruten:{number}": {"url": RUTEN + number, "shop": "Ruten", "state": "product", "why": "", "id": number, "name": "motor board", "ntd": [price, price], "at": DAY + " 10:00", **more}}


KNOWN = {**shop("22614394998388", 71.0, seller="1", delivery_ntd=50.0), **shop("21407167816272", 50.0, seller="2", delivery_ntd=45.0)}
NAMELESS = {**shop("22614394998388", 71.0), **shop("21407167816272", 50.0)}
DEARER = {**shop("22614394998388", 95.0, seller="1", delivery_ntd=50.0), **shop("21407167816272", 50.0, seller="2", delivery_ntd=45.0)}
BOM = [{"part_number": "P", "item": "Glass plate", "qty": 1, "origin": "salvaged", "owned": "own-1", "unit_price_ntd": 0}, {"part_number": "M", "item": "motor", "qty": 1, "origin": "new", "unit_price_ntd": 71, "source": RUTEN + "22614394998388"},
       {"part_number": "D", "item": "driver board", "qty": 2, "origin": "new", "unit_price_ntd": 50, "source": RUTEN + "21407167816272"}, {"part_number": "W", "item": "Plywood", "qty": 1, "origin": "new", "unit_price_ntd": 40, "price_basis": "estimate", "estimate_why": "an offcut at a DIY shop"}]
SENT = {"part_number": "S", "item": "Two parcels", "qty": 1, "origin": "new", "unit_price_ntd": 140, "price_basis": "estimate", "estimate_why": "what both sellers ask"}
PAGE = [{"name": "Glass plate", "qty": 1, "from": "own", "donor": "own-1"}, {"name": "motor", "qty": 1, "from": "buy", "unit_ntd": 71, "price": "shop", "link": RUTEN + "22614394998388", "seen_on": "2026-12-24"},
        {"name": "Plywood", "qty": 2, "from": "buy", "unit_ntd": 40, "price": "estimate"}, {"name": "Two old phones", "qty": 2, "from": "salvage", "donor": "a shop's drawer", "unit_ntd": 900, "price": "estimate"}]
PARCEL = {"name": "Delivery from the seller", "qty": 1, "from": "buy", "unit_ntd": 65, "price": "shop", "link": RUTEN + "22614394998388", "seen_on": "2026-12-24"}
# (parts on the project's page, machine.json's list, the shops' answers)
FORMS = {"machine's list, sellers known": (None, BOM, KNOWN), "machine's list, sellers not known": (None, BOM, NAMELESS), "machine's list with its own parcels": (None, [*BOM, SENT], KNOWN), "machine's list, no answers": (None, BOM, {}),
         "machine's list, a price that went up": (None, BOM, DEARER), "nothing bought": (None, BOM[:1], {}), "the page's list without delivery": (PAGE, None, {}), "the page's list with a parcel": ([*PAGE, PARCEL], None, {}), "two lists": ([*PAGE, PARCEL], BOM, KNOWN)}


@pytest.fixture
def web(tmp_path, monkeypatch):
    monkeypatch.setenv("HARDWARE_SPLICER_STATE_DIR", str(tmp_path / "state"))
    monkeypatch.setenv("HARDWARE_SPLICER_SHOPS", "off")
    app = FastAPI()
    app.include_router(create_builds_router())
    return TestClient(app)


def keep(at, form):
    parts, bom, answers = FORMS[form]
    shutil.rmtree(at, ignore_errors=True)
    at.mkdir(parents=True)
    paper = {"schema": "hs.project.v1", "slug": "turner", "title": "A turner", "summary": "It turns.", "standing": {"state": "design", "says": "A design", "why": "Nobody has read it."}, "goal": "Turn a phone round for me.", "budget_ntd": 200,
             "have": [{"name": "a dead microwave oven"}], "steps": [{"title": "Cut the wood", "text": "By hand."}], **({"parts": parts} if parts else {})}
    if bom:
        (at / "design").mkdir()
        (at / "design/machine.json").write_text(json.dumps({"bom": bom}), encoding="utf-8")
        paper["docs"] = [{"path": "design/machine.json", "name": "The design as data"}]
    (at / "project.json").write_text(json.dumps(paper), encoding="utf-8")
    if answers:
        pe._write(at / pe.ANSWERS, answers)
    return kept_projects.keep(at)


def together(web, build_id):
    """What the three tabs are given for one project, held against each other."""
    made, got = web.get(f"/v1/builds/{build_id}/made").json(), web.get(f"/v1/builds/{build_id}/worth").json()
    cost, project, bill = got["cost"], made.get("project"), made["parts"]["bill"]
    shown = project["cost"]["total_ntd"] if project else bill["total_ntd"] if bill else made["parts"]["total_ntd"]
    assert cost["listed"]["ntd"] == shown and (not bill or bill["total_ntd"] == shown)
    assert cost["one"][0] <= cost["point"] <= cost["one"][1] and got["verdict"]["because"][-1]["ntd"] == [cost["point"]] * 2
    if cost["listed"]["delivery"]:
        assert cost["point"] == shown + cost["besides"]  # the same figure to the dollar
    else:
        assert project["cost"]["delivery_ntd"] is None and cost["point"] >= shown  # the others say that delivery is missing, this one reckons it and says how the two belong together
    if bill:
        assert cost["at_least"] == any(s["at_least"] for s in bill["sellers"])
    return got, shown


@pytest.mark.parametrize("form", FORMS)
def test_every_form_of_a_kept_project_has_one_sum(web, tmp_path, form):
    got, shown = together(web, keep(tmp_path / "turner", form)["id"])
    assert shown > 0 or form == "nothing bought"
    assert "known" not in got["verdict"]["says"] or "What making one costs is known" in got["verdict"]["says"]  # it never says that the cost of a list it can see is not known


def test_a_project_without_parts_on_its_page_is_read_from_the_design(web, tmp_path):
    got, shown = together(web, keep(tmp_path / "turner", "machine's list, sellers known")["id"])
    assert shown == 71 + 100 + 40 + 50 + 45 and got["cost"]["parts"] == [201, 221] and got["cost"]["own"][0]["thing"] == "a dead microwave oven"


def test_a_list_that_names_no_shop_is_a_sum_without_delivery():
    from hardware_splicer import worth

    line = {"name": "cabinet", "qty": 1.0, "ntd": 38000.0, "basis": worth.ESTIMATE, "own": False, "thing": None, "link": None, "on": None}
    got = worth.reckon({}, {"lines": [line], "listed": {"ntd": 38000.0, "delivery": True}, "delivery": {"ntd": 0.0, "open": "no shop is named for any part"}}, {}, {}, {})["verdict"]["because"][0]
    assert got["what"] == "Making one without delivery, at least" and "NT$38,000 without delivery" in got["says"]


def test_a_price_that_went_up_widens_the_range_and_leaves_the_sum(web, tmp_path):
    got, shown = together(web, keep(tmp_path / "turner", "machine's list, a price that went up")["id"])
    motor = next(q for q in got["cost"]["from"] if q["name"] == "motor")
    assert (motor["ntd"], motor["now"]) == (71, 95) and got["cost"]["one"][1] == shown + 24 + 10


def test_an_unfinished_change_on_the_desk_shows_the_version_last_kept(web, tmp_path):
    state = keep(tmp_path / "turner", "machine's list, sellers known")
    desk = tmp_path / "desk"
    (desk / "design").mkdir(parents=True)
    (desk / "design/project.json").write_text('{"schema": "hs.project.v1"}', encoding="utf-8")
    got = wc.of_state({**state, "job_dir": str(desk), "live": True})
    assert got["cost"]["point"] == 306 and "middle of a change" in got["broken"]


# ------------------------------------------------------------------------------------------------ finds handed in beside a version

FINDS = {"by": "the test", "sells": [{"item": "a turner", "source": "https://shop.example.tw/products/turner", "unit_price_ntd": 100, "on": DAY, "condition": "new", "does": "all"}]}


def everything(web, build_id):
    said = {k: web.get(f"/v1/builds/{build_id}{k}").json() for k in ("", "/made", "/splice", "/joins")}
    return json.dumps(said, sort_keys=True), json.dumps(web.get("/v1/builds").json()["builds"], sort_keys=True)


def test_finds_handed_in_make_no_new_version_and_change_no_fingerprint(web, tmp_path):
    state = keep(tmp_path / "turner", "machine's list, sellers known")
    before, journal = everything(web, state["id"]), {p.name: p.read_bytes() for p in builds.receipts().root.glob("*.json")}
    design = {p: p.read_bytes() for p in (builds.root() / state["id"] / kept_projects.FOLDER).rglob("*") if p.is_file()}
    assert web.get(f"/v1/builds/{state['id']}/worth").json()["verdict"]["is"] == "not_known"
    got = web.put(f"/v1/builds/{state['id']}/worth", json=FINDS)
    assert got.status_code == 200 and got.json()["verdict"]["is"] == "buy"
    page = lambda url: (200, url, '<script type="application/ld+json">{"@type": "Product", "name": "a turner", "offers": {"price": 100, "priceCurrency": "TWD"}}</script>')  # noqa: E731
    answers = (builds.root() / state["id"] / pe.ANSWERS).read_bytes()
    assert wc.look_up_state(state, page, dt.date.today(), tmp_path / "cache.json")["price"]["buy"]["basis"] == "seen"
    assert (builds.root() / state["id"] / pe.ANSWERS).read_bytes() == answers and not (builds.root() / state["id"] / pe.CHECKS).exists()  # what the other tabs add up from is untouched
    assert everything(web, state["id"]) == before and journal == {p.name: p.read_bytes() for p in builds.receipts().root.glob("*.json")}
    assert design == {p: p.read_bytes() for p in (builds.root() / state["id"] / kept_projects.FOLDER).rglob("*") if p.is_file()}
    assert kept_projects.keep(tmp_path / "turner")["unchanged"] is True  # the same folder is still the same version


def test_a_later_version_takes_the_finds_over_until_it_has_its_own(web, tmp_path):
    first = keep(tmp_path / "turner", "machine's list, sellers known")
    web.put(f"/v1/builds/{first['id']}/worth", json=FINDS)
    page = lambda url: (200, url, '<script type="application/ld+json">{"@type": "Product", "name": "a turner", "offers": {"price": 100, "priceCurrency": "TWD"}}</script>')  # noqa: E731
    wc.look_up_state(first, page, cache=tmp_path / "cache.json")
    second = keep(tmp_path / "turner", "machine's list with its own parcels")
    got = web.get(f"/v1/builds/{second['id']}/worth").json()
    assert second["version"] == 2 and got["from_version"] == 1 and got["verdict"]["is"] == "buy"
    assert got["price"]["buy"]["basis"] == "seen" and got["not_opened"] == 0  # and what HS read on their pages
    web.put(f"/v1/builds/{second['id']}/worth", json={"hours": {"by": "me", "steps": [{"step": "1", "first": 2}]}})
    assert web.get(f"/v1/builds/{second['id']}/worth").json()["from_version"] is None


def test_a_verdict_handed_in_is_refused(web, tmp_path):
    state = keep(tmp_path / "turner", "machine's list, sellers known")
    assert web.put(f"/v1/builds/{state['id']}/worth", json={"verdict": "build_to_sell"}).status_code == 422
    assert not (builds.root() / state["id"] / wc.FILE).exists() and web.put("/v1/builds/none/worth", json=FINDS).status_code == 404
