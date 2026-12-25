"""A device named as people name it is its kind, a maker alone decides nothing, and where HS is not sure it asks."""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from hardware_splicer import agent_job, agent_job_cli, builds, device_names, engineering_toolbelt, prompt_to_job, splice_ask

LIST = json.loads((Path(__file__).parent / "fixtures" / "device_names.json").read_text(encoding="utf-8"))


def _said(name: str) -> str:
    got = device_names.recognise(name)
    return got["kind"] if got["sure"] else "unsure" if got["choices"] else "unknown"


@pytest.mark.parametrize("half", ["rules", "set aside", "set aside, hard"])
def test_real_names_are_their_kind_and_no_name_is_surely_another(half):
    rows = [r for r in LIST["names"] if r["half"] == half]
    said = {r["name"]: (r["kind"], _said(r["name"])) for r in rows}
    # a charger is a thing HS has nothing about; the hard list calls it open
    wrong = {n: s for n, s in said.items() if s[1] not in (s[0], "unsure", "unknown") and s != ("unsure", "other")}
    assert not wrong and len(rows) >= 60
    assert sum(a == b for a, b in said.values()) >= 0.95 * len(rows)


@pytest.mark.parametrize("maker", sorted(device_names.names()["makers"]))
def test_a_maker_by_itself_never_decides(maker):
    names = device_names.names()["makers"][maker]["names"].split("|")
    for name in [n for n in names if n.replace(" ", "").replace("-", "").isalnum() and n not in ("redmi", "紅米", "moto")]:
        got = device_names.recognise(name)
        assert not got["sure"] and got["kind"] is None and builds.match_donor(name) is None, name


@pytest.mark.parametrize("name, kind, donor", [
    ("Xiaomi 11 Lite 5G", "phone", "phone-android-cracked"), ("小米 11 Lite 5G", "phone", "phone-android-cracked"), ("iPhone 11", "phone", None), ("MacBook Air", "laptop", None),
    ("Makita DHP482", "cordless drill", "cordless-drill-dead-battery"), ("Makita DTD153", "other power tool", None), ("Casio XJ-A142", "projector", None), ("Casio fx-991ES", "calculator", None),
    ("laptop with a dead keyboard", "laptop", "laptop"), ("小米 11 螢幕破", "phone", "phone-android-cracked"), ("Makita BL1040B", "tool battery", None)])
def test_the_kind_and_whether_what_hs_knows_holds_for_it(name, kind, donor):
    got = device_names.recognise(name)
    assert (got["kind"], got["donor"]) == (kind, donor) and (builds.match_donor(name) or {}).get("id") == donor
    assert donor or got["kind"] in ("projector", "calculator", "other power tool") or got["map_does_not_hold"]


@pytest.mark.parametrize("name", ["MacBook Pro charger", "iPhone 11 battery", "Samsung TV remote"])
def test_a_part_named_by_itself_is_not_the_whole_device(name):
    got = device_names.recognise(name)
    assert not got["sure"] and "part" in got["why"] and builds.match_donor(name) is None


def test_what_the_person_picked_counts_and_is_kept():
    row = {"name": "Xiaomi 4C", "condition": "dead", "kind": "wifi router"}
    (asked, picked) = builds.salvage(["Xiaomi 4C", row])
    assert asked["match"] is None and "a phone" in asked["is"]["ask"] and "a Wi-Fi router" in asked["is"]["ask"]
    assert picked["match"]["id"] == "wifi-router" and picked["is"]["said"]
    have = builds._have([row])
    assert have == [row] and "Xiaomi 4C, a Wi-Fi router (dead)" in builds.request_text("x", have, None)
    with pytest.raises(builds.BuildError, match="no kind"):
        builds._have([{"name": "x", "kind": "spaceship"}])


def test_whoever_designs_is_told_that_hs_is_not_sure_and_gets_no_guess():
    row = builds.inventory([{"name": "Xiaomi", "condition": ""}])[0]
    assert "catalogue_donor" not in row and "phone" in row["may_be"] and "not sure" in row["note"]
    assert "not sure" in builds.known_of(["old Dyson"])[0]
    assert "not sure" in builds.owned_things([{"name": "Xiaomi", "condition": ""}])["things"][0]["known"]


def test_the_map_is_asked_by_the_name_on_the_device():
    got = splice_ask.answer({"ask": "Does a Xiaomi 11 Lite 5G run without its battery?"})
    assert got["device"] == "phone-android-cracked" and got["model"].startswith("Xiaomi 11 Lite") and got["then"] == "not known" and "2 to 14 kohm" in got["why"]
    assert splice_ask.answer({"device": "TP-Link Archer C7"})["device"] == "wifi-router"
    assert splice_ask.answer({"ask": "Casio XJ-A142: what is inside"})["asked"] == "not mapped"
    for name, why in (("iPhone 11", "does not hold for iPhones"), ("MacBook Air", "does not hold for Apple"), ("Xiaomi", "not sure"), ("Casio projector", "no splice map")):
        with pytest.raises(splice_ask.AskError, match=why):
            splice_ask.device_id(name)


def test_the_junk_catalogue_takes_the_name_too():
    got = engineering_toolbelt._junk_lookup({"needs": ["camera"], "owned": ["Redmi Note 9"]}, None)
    assert "phone-android-cracked" in str(got)


def test_the_request_names_a_device():
    assert "phone-android-cracked" in prompt_to_job._named_donors("A small box that runs a Xiaomi 11 Lite 5G without its battery.")
    assert prompt_to_job._named_donors("When I press switch 2 the hue changes and pixel 5 lights up.") == []


def test_an_agents_job_says_what_each_thing_was_taken_for(tmp_path):
    have = agent_job_cli._have(["Xiaomi 4C = wifi router: adapter works", "Xiaomi: dead"])
    assert have[0] == {"name": "Xiaomi 4C", "condition": "adapter works", "kind": "wifi router"}
    got = agent_job.new(tmp_path / "job", "A lamp that lights when I press a button.", have=have, self_check=False)
    first, second = got["have"]
    assert first["kind"] == "wifi router" and second["kind"] is None and "phone" in second["choices"]
    assert "not sure" in " ".join(agent_job_cli.say_new(got))


def test_an_entry_that_comes_later_is_used_as_soon_as_the_catalogue_has_it(monkeypatch):
    assert device_names.recognise("iPad Air 2")["donor"] is None and device_names.recognise("iPhone 11")["map_does_not_hold"]
    monkeypatch.setattr(device_names, "_entries", lambda: {"iphone-ipad-broken-screen", "lcd-monitor-tv", "laptop"})
    assert device_names.recognise("iPad Air 2")["donor"] == device_names.recognise("iPhone 11")["donor"] == "iphone-ipad-broken-screen"
    assert "note" not in device_names.recognise("iPhone 11") and device_names.recognise("Dell U2415")["donor"] == "lcd-monitor-tv"


def test_a_family_shares_one_map(monkeypatch):
    from hardware_splicer import splice_map

    had = splice_map.maps()
    assert device_names.map_id("robot-vacuum-lidar-neato") is None
    monkeypatch.setattr(splice_map, "maps", lambda: {**had, "robot-vacuum": {**had["wifi-router"], "id": "robot-vacuum"}})
    assert device_names.map_id("robot-vacuum-lidar-neato") == "robot-vacuum" and builds.salvage(["Roborock S5"])[0]["match"]["map"] == "robot-vacuum"


def test_a_phone_charger_is_a_charger_and_not_a_phone():
    for name in ("old 5 V phone chargers with USB sockets", "iPhone charger", "USB charger", "手機充電器", "豆腐頭"):
        got = device_names.recognise(name)
        assert (got["kind"], got["donor"]) == ("usb charger", "usb-charger-5v"), name
    assert device_names.recognise("cracked phone")["kind"] == device_names.recognise("iPhone 11 with charger")["kind"] == "phone"
    assert device_names.recognise("laptop charger")["kind"] is None  # 19 V: not this one
