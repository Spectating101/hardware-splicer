"""The maps HS ships: complete, tied to the donor catalogue, without advice against the battery rule, and able to answer what they were made for."""
from __future__ import annotations

import json
import re

import pytest

from hardware_splicer import splice_ask as sa
from hardware_splicer.junk_catalogue import catalogue
from hardware_splicer.splice_map import DATA, check, maps

DEVICES = ("cordless-drill-dead-battery", "inkjet-printer", "laptop", "microwave-oven", "phone-android-cracked", "tool-battery-pack", "usb-charger-5v", "wifi-router")


def test_the_maps_are_there_in_order_and_in_the_catalogue():
    assert tuple(maps()) == DEVICES
    assert {d["id"] for d in catalogue()["devices"]} >= set(DEVICES)
    for name, m in maps().items():
        assert check(m, name)[0] == [], name
        shut = any(x.get("stays") for x in m["modules"])  # a thing that mostly stays shut becomes fewer things
        assert 4 <= len(m["modules"]) and (3 if shut else 4) <= len(m["splices"]) and m["open"] and m["hazards"], name


def test_what_stays_shut_is_never_offered_joined_or_probed():
    from hardware_splicer import bench_run, splice_joins as sj, splice_lines

    oven = maps()["microwave-oven"]
    shut = {x["id"] for x in oven["modules"] if x.get("stays")}
    assert {x["id"] for x in oven["modules"]} - shut == {"glass_plate", "roller_ring", "plate_coupler"}
    assert all(not shut & set(s["keep"]) for s in oven["splices"])
    for words in ("a fan", "a motor", "a lamp"):
        assert all(w["device"] != "microwave-oven" for w in sa.need(words)["ways"]), words
    assert all(bench_run.meter(oven, i) == [] for i in shut)
    assert "NEVER opened" in splice_lines.brief("microwave-oven")
    have, by = [{"name": "Microwave oven"}, {"name": "USB charger"}], ["microwave-oven", "usb-charger-5v"]
    rec = {"devices": [], "made": [], "joins": [{"a": "USB socket of the charger of USB charger", "b": "Cooling fan", "need": "Microwave oven/fan/0", "state": "fits"}], "links": {}, "about": [], "steps": [],
           "taken": [{"name": "Glass plate", "device": "Microwave oven", "module": "glass_plate", "map": "microwave-oven"}]}
    assert [j["b"] for j in sj.refused(rec, have, by)] == ["Cooling fan"]
    rec["taken"].append({"name": "Cooling fan", "device": "Microwave oven", "module": "fan", "map": "microwave-oven"})
    assert "5,000 V" in sj.refused(rec, have, by)[0]["says"]


def test_a_map_cannot_offer_what_it_says_stays_shut():
    import copy

    m = copy.deepcopy(maps()["usb-charger-5v"])
    inside = next(x for x in m["modules"] if x["id"] == "mains_part")
    inside["alone"] = "yes"
    assert any("stays where it is" in p for p in check(m, m["id"])[0])
    inside["alone"] = "no"
    m["splices"][0].update(keep=["charger", "data_pins", "mains_part"], leave_out=["case"])
    assert any("must stay where it is, without case" in p for p in check(m, m["id"])[0])
    del inside["stays"]["evidence"]
    assert any("mains_part, stays" in p for p in check(m, m["id"])[0])


def test_no_map_tells_anybody_to_touch_a_cell():
    for name, m in maps().items():
        for row in [*m["splices"], *m["modules"], *m["open"]]:
            for sentence in re.split(r"(?<=[.;])\s", " ".join(str(v) for v in row.values() if isinstance(v, str))):
                assert not re.search(r"\b(?:cut|solder|open(?! until)|pierce|desolder)(?:s|ing)?\b (?:open |into |up |to |on )?(?:the )?[^.;]{0,12}\b(?:cells?|the pack|a pack|battery pack)\b", sentence, re.I) or re.search(r"\b(?:never|not|no|without)\b", sentence, re.I), (name, sentence)
    for name in ("phone-android-cracked", "laptop", "tool-battery-pack", "cordless-drill-dead-battery"):
        assert re.search(r"never[^.]{0,60}(?:cut|open)|not opened|do not", " ".join(h["rule"] for h in maps()[name]["hazards"]), re.I), name


def test_nothing_private_is_in_them():
    text = "".join(p.read_text(encoding="utf-8") for p in DATA.glob("*.json"))
    assert not re.search(r"/home/phy|slim deck|gmail|127\.0\.0\.1", text)


@pytest.mark.parametrize("question, understood", [
    ("Can the second phone lose its battery, cameras, speaker, SIM, Wi-Fi?", "phone-android-cracked without battery, rear_cameras, front_camera, loudspeaker, sim_board, Wi-Fi"),
    ("Can the second phone run fed from the first phone?", "phone-android-cracked gets power supply out of phone-android-cracked"),
    ("Can one port charge both phones?", "battery charger of phone-android-cracked"), ("Can the phone be only a screen?", "screen of phone-android-cracked"),
    ("What can I take out of a dead laptop?", "what laptop gives"), ("I need a motor with a position sensor", "who gives motor and position sensor")])
def test_the_questions_it_was_made_for_are_understood_and_answered_with_evidence(question, understood):
    got = sa.ask(question)
    assert got["understood"] == understood
    assert "https://" in json.dumps(got) and sa.plain(got)


def test_what_nobody_showed_is_not_said_to_work():
    got = sa.ask("Android phone without battery and cameras: does it run?")
    assert got["then"] == "not known" and got["find_out"] and all(q["cheapest_test"] for q in got["find_out"])
    assert sa.without("phone-android-cracked", ["Wi-Fi"])["then"] == "cannot come out"
    assert [w["device"] for w in sa.need("a motor with a position sensor")["ways"]] == ["inkjet-printer"]


def test_a_packs_fuse_and_cut_off_are_never_met_by_its_own_contacts():
    pack = {x["id"]: x for x in maps()["tool-battery-pack"]["modules"]}
    asked = [n.get("by") for _, n in sa.met_outside([pack["pack"], pack["power_contacts"]]) if n["what"] == "its own board"]
    assert len(asked) == 2 and any("holder" in by for by in asked)


def test_a_reading_has_a_meaning_and_no_row_contradicts_another():
    import copy

    from hardware_splicer import bench_run

    rows = [(i, c["by"], x) for i, m in maps().items() for part in m["modules"] for c in bench_run.meter(m, part["id"]) or [] for x in c["reads"]]
    assert len(rows) >= 23 and all(x["from"] and x["when"] and x["means"] and x["power"] in ("on", "off") for _, _, x in rows)
    assert all(x["power"] == "off" for _, _, x in rows if "ohm" in x)
    # what looks dead and is not: a laptop pack and a Canon supply before anybody wakes them
    at = lambda device, volts: {x["is"] for i, _, x in rows if i == device and "v" in x and x["v"][0] <= volts <= x["v"][1]}  # noqa: E731
    assert at("laptop", 0.0) == {"no proof"} and at("inkjet-printer", 8.4) == {"no proof"} and "faulty" in at("tool-battery-pack", 9.0)

    m = copy.deepcopy(maps()["tool-battery-pack"])
    reads = next(x for x in m["modules"] if x["id"] == "pack")["offers"][0]["reads"]
    reads.append({**reads[0], "v": [14, 16], "is": "faulty"})
    assert any("overlaps another row" in p for p in check(m, m["id"])[0])
    reads[-1] = {**{k: v for k, v in reads[0].items() if k != "v"}, "ohm": [1, 2], "power": "on"}
    assert any("only with everything off" in p for p in check(m, m["id"])[0])
