"""Everyday names, in both languages, mean the everyday thing, and what decides a design about it is told to whoever plans."""
from __future__ import annotations

import pytest

from hardware_splicer import builds, household, idea_reader


@pytest.mark.parametrize("name, device", [
    ("old desk fan", None), ("box fan", None), ("server fan", "server-rack-fans"), ("120 mm fan", "server-rack-fans"), ("USB fan", None), ("old printer", "inkjet-printer"), ("broken Ender-3 3D printer", "printer-3d-broken"),
    ("old aquarium pump", None), ("12 V fountain pump", "aquarium-fountain-pump"), ("old vacuum", None), ("Roborock S5", "robot-vacuum-lidar-xiaomi-roborock"), ("掃地機器人", "robot-vacuum"), ("二手手機", "phone-android-cracked"), ("舊筆電", "laptop"), ("舊洗衣機", "washing-machine-top-load"),
    ("舊印表機", "inkjet-printer"), ("吹風機", "hair-dryer-used"), ("舊電風扇", None)])
def test_an_everyday_name_is_not_a_special_device(name, device):
    assert (builds.match_donor(name) or {}).get("id") == device


@pytest.mark.parametrize("name", ["old desk fan", "desk fan that hums but does not turn", "舊電風扇", "old vacuum", "壞掉的吸塵器", "old aquarium pump", "魚缸馬達"])
def test_a_mains_motor_is_said_not_to_run_from_a_battery(name):
    assert "does not run from 12 V" in household.fact(name) and "over Wi-Fi" in household.fact(name) and "{" not in household.fact(name)


def test_what_is_known_reaches_the_plan_the_inventory_and_the_brief_and_never_counts_as_the_persons_words():
    asked = []
    known = builds.known_of(["old desk fan", "wooden chair"])
    got = idea_reader.read("scare pigeons", "old desk fan", known=known, ask=lambda p: asked.append(p) or '{"lines": [{"en": "It runs from the wall socket (110 V AC).", "says": "It runs from the wall socket (110 V AC).", "quote": "110 V AC"}]}')
    assert "does not run from 12 V" in asked[0] and got["lines"][0]["from"] == "assumed" and len(known) == 1
    assert "110 V AC" in builds.inventory([{"name": "old desk fan", "condition": ""}])[0]["note"]
    from hardware_splicer import owned_parts
    owned = {"things": [{"id": "own-1", "name": "old desk fan", "condition": "", "donor": None, "measured": {}, "known": household.fact("old desk fan")}]}
    assert "does not run from 12 V" in owned_parts.brief(owned, {"devices": []})
    assert household.fact("wooden chair") is None and household.fact("USB fan").startswith("It runs from 5 V")


def test_the_way_to_a_plug_that_hs_can_test_comes_first():
    said = household.fact("old aquarium pump")
    assert said.index("by radio") < said.index("over Wi-Fi") and "nothing of it would be tested" in said
