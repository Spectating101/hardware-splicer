"""The faulty part of a broken thing is found by rule: what works clears, what is measured points, and nobody is led to what can kill. The dangerous rules first."""
from __future__ import annotations

import copy

import pytest

from hardware_splicer import find_fault as ff, splice_map

FLAT = {"step": ff.GATE, "outcome": "flat"}


@pytest.fixture(autouse=True)
def state(tmp_path, monkeypatch):
    monkeypatch.setenv("HARDWARE_SPLICER_STATE_DIR", str(tmp_path / "state"))
    splice_map.maps.cache_clear()
    yield
    splice_map.maps.cache_clear()


def _map(name):
    return copy.deepcopy(splice_map.maps()[name])


def _step(**more):
    return {"id": "s", "do": "look", "at": {"module": None}, "say": "Look.", "power": "off", "opens": [], "danger": "none", "most_v": 0, "minutes": 2, "should": None, "by": "agent",
            "outcomes": [{"id": "a", "say": "clean", "clears": ["f"], "points": []}, {"id": "b", "say": "dirty", "clears": [], "points": ["f"]}], **more}


def _fault(id_="f", on="paper_feed", **more):
    return {"id": id_, "on": on, "between": None, "what": "the roller is smooth", "way": "dirty or worn", "stops": [], "may": [on], "likely": "often", "by": "agent", "mend": {"skill": "anyone", "minutes": 5}, **more}


# ------------------------------------------------------------------------------------------------ what nobody is led to

@pytest.mark.parametrize("danger", ff.NEVER)
def test_a_step_into_a_danger_is_never_shown(danger):
    assert ff.refused(_step(danger=danger), _map("wifi-router"))


@pytest.mark.parametrize("missing", ["danger", "power", "opens", "do", "most_v"])
def test_a_step_that_does_not_say_whether_it_is_safe_counts_as_unsafe(missing):
    s = _step()
    del s[missing]
    assert ff.refused(s, _map("wifi-router"))


def test_nothing_fed_from_the_wall_is_opened():
    for name, part in (("wifi-router", "power_brick"), ("laptop", "charger"), ("inkjet-printer", "power_supply"), ("tool-battery-pack", "charger"), ("usb-charger-5v", "charger")):
        if any(m["id"] == part for m in _map(name)["modules"]):
            assert "stays shut" in ff.refused(_step(opens=[part]), _map(name)), name


def test_battery_cells_are_never_opened():
    for name, part in (("laptop", "battery_pack"), ("phone-android-cracked", "battery"), ("tool-battery-pack", "pack")):
        assert "cells" in ff.refused(_step(opens=[part]), _map(name)), name


def test_a_machine_with_its_mains_supply_inside_is_never_open_and_plugged_in():
    printer = _map("inkjet-printer")
    assert ff.mains_inside(printer)
    assert "mains supply" in ff.refused(_step(do="volts", power="on", opens=["main_board"]), printer)
    assert not ff.refused(_step(do="look", power="off", opens=["main_board"]), printer)
    assert not ff.mains_inside(_map("wifi-router"))


def test_where_nobody_knows_where_the_mains_go_they_count_as_inside():
    unknown = {"modules": [{"id": "p1", "name": "Board", "gives": [], "joined": {"how": "screws", "to": []}, "needs": [], "offers": []}]}
    assert ff.mains_inside(unknown) and ff.mains_inside(unknown, "yes") and not ff.mains_inside(unknown, "no")


def test_hs_never_measures_inside_a_machine_with_its_own_mains_supply():
    said = {"carriage_axis": "dead", "paper_feed": "dead", "control_panel": "dead", "main_board": "dead"}
    ways = ff.find(_map("inkjet-printer"), said)["ways"].values()
    assert not [s for s in ways if s["by"] == "map" and s["power"] == "on"]
    assert not [s for s in ways if s["at"].get("module") == "power_supply"]


@pytest.mark.parametrize("should", [{"v": [300, 320]}, {"v": [90, 90]}, {"v_ac": 110}, {"v_mains": 230}])
def test_more_than_sixty_volts_is_not_led_to(should):
    assert ff.refused(_step(do="volts", power="on", should=should), _map("wifi-router"))
    assert ff.refused(_step(most_v=61), _map("wifi-router"))


def test_leads_are_tried_only_with_every_plug_pulled():
    for do in ("ohms", "beep"):
        assert ff.refused(_step(do=do, power="on"), _map("wifi-router"))
    assert ff.refused(_step(do="reseat", power="on", opens=["main_board"]), _map("wifi-router"))


def test_a_part_that_stays_shut_is_neither_opened_nor_measured_and_ends_the_way_at_a_workshop():
    oven = _map("microwave-oven")
    shut = ff.stays(oven)
    assert shut
    part = next(iter(shut))
    assert ff.refused(_step(at={"module": part}), oven) and ff.refused(_step(opens=[part]), oven)
    found = ff.find(oven, {part: "dead"}, faults=[_fault(on=part, stops=[part], may=[], shown=[1])])
    assert not [s for s in found["ways"].values() if s["at"].get("module") == part and not ff.refused(s, oven)]
    assert found["next"] is None or found["next"]["at"].get("module") != part
    one = ff.find(oven, {part: "dead"}, faults=[_fault(on=part, stops=[part], may=[])], steps=[_step(outcomes=[{"id": "a", "say": "x", "clears": [], "points": ["f"]}, {"id": "b", "say": "y", "clears": ["f"], "points": []}])], answers=[{"step": "s", "outcome": "a"}])
    assert one["end"] == "workshop" and "workshop" in one["more"]


def test_no_unsafe_step_is_ever_the_next_one():
    unsafe = [_step(id=f"s{i}", **m) for i, m in enumerate(({"danger": "mains"}, {"opens": ["power_brick"]}, {"most_v": 400}, {"do": "volts", "power": "on", "should": {"v": [310, 310]}}))]
    got = ff.find(_map("wifi-router"), {"wifi_radios": "dead", "ethernet": "works"}, faults=[_fault(on="wifi_radios", stops=["wifi_radios"], may=[])], steps=unsafe)
    assert (got["next"] or {}).get("id") not in {s["id"] for s in unsafe}
    assert {r["id"] for r in got["refused"]} >= {s["id"] for s in unsafe}


# --------------------------------------------------------------------------------------------------- the battery comes first

@pytest.mark.parametrize("name", ["laptop", "phone-android-cracked", "tool-battery-pack"])
def test_where_there_is_a_battery_it_is_asked_after_first(name):
    part = next(m["id"] for m in _map(name)["modules"])
    assert ff.find(_map(name), {part: "dead"})["next"]["id"] == ff.GATE


def test_a_battery_the_map_does_not_have_is_asked_after_when_somebody_saw_one():
    assert ff.find(_map("cordless-drill-dead-battery"), {"motor": "dead"}, battery=True)["next"]["id"] == ff.GATE


@pytest.mark.parametrize("danger", ff.STOPS_ALL)
def test_a_swollen_or_leaking_battery_ends_the_way(danger):
    said = {"screen": "dead"}
    by_word = ff.find(_map("laptop"), said, answers=[{"step": ff.GATE, "outcome": danger}])
    in_picture = ff.find(_map("laptop"), said, seen=[{"danger": danger, "say": "The case gapes.", "sure": "guess", "picture": 2}])
    for got in (by_word, in_picture):
        assert got["end"] == "stop" and got["next"] is None and got["stop"]["danger"] == danger
    assert "Do not" in by_word["says"]
    assert ff.find(_map("laptop"), {}, seen=[{"danger": danger, "say": "x"}])["end"] == "stop"  # also before anybody said what is broken


def test_it_goes_on_when_the_battery_is_out():
    got = ff.find(_map("laptop"), {"screen": "dead"}, answers=[{"step": ff.GATE, "outcome": "swollen battery"}, {"settled": "swollen battery"}])
    assert got["end"] != "stop"


# -------------------------------------------------------------------------------------------------------- what feeds what

def test_the_way_of_the_electricity_comes_out_of_the_map():
    g = ff.graph(_map("inkjet-printer"))
    assert g["sources"] == ["power_supply"]
    assert ff.way_to(g, "carriage_axis") == ["power_supply", "main_board", "carriage_axis"]
    assert g["fed"]["carriage_encoder"] == "print_head"   # the flat lead of the head, not the motor
    assert ("feed_encoder", "paper_feed") in g["data"]
    drill = ff.graph(_map("cordless-drill-dead-battery"), ["brushless_motor", "brushless_board"])
    assert ff.way_to(drill, "motor") == ["battery_foot", "trigger", "motor"]
    assert drill["motion"] == [("motor", "gearbox"), ("gearbox", "clutch"), ("clutch", "chuck")]


def test_what_works_clears_what_it_needs():
    got = ff.find(_map("inkjet-printer"), {"paper_feed": "dead", "carriage_axis": "works"})
    out = {r["id"] for r in got["out"]}
    assert {"part:power_supply", "part:main_board", "power:power_supply>main_board"} <= out
    assert "part:paper_feed" in {r["id"] for r in got["left"]}


def test_trouble_that_comes_and_goes_clears_nothing_by_what_works():
    got = ff.find(_map("inkjet-printer"), {"paper_feed": "dead", "carriage_axis": "works"}, sometimes=True)
    assert "part:main_board" in {r["id"] for r in got["left"]}


def test_one_fault_that_explains_everything_comes_before_two():
    dead = {k: "dead" for k in ("main_board", "wifi_radios", "ethernet", "gpio_lines")}
    assert {r["id"] for r in ff.find(_map("wifi-router"), dead)["left"]} == {"part:power_brick", "weak:power_brick", "power:power_brick>main_board", "part:main_board"}


def test_every_swap_of_a_supply_carries_the_word_about_its_volts():
    """In a documented router case the map's 12 V came from other models; the adapter of that one had a 10 V capacitor on its output."""
    steps = [_step(do="swap", at={"module": "power_brick"}, outcomes=[{"id": "a", "say": "works", "clears": [], "points": ["f"]}, {"id": "b", "say": "does not", "clears": ["f"], "points": []}])]
    fault = _fault(on="power_brick", way="weak", may=["wifi_radios"], mend={"do": "swap", "skill": "anyone", "minutes": 5})
    said = {"wifi_radios": "dead", "gpio_lines": "works"}
    blind = ff.find(_map("wifi-router"), said, faults=[fault], steps=steps, answers=[{"step": "map:volts:power_brick"}, {"step": "map:volts:main_board"}])
    assert blind["next"]["id"] == "s" and "same volts" in blind["next"]["care"] and "has not seen the label" in blind["next"]["care"]
    assert "same volts" in next(r for r in blind["left"] if r["id"] == "f")["care"]
    seen = ff.find(_map("wifi-router"), said, faults=[fault], steps=steps, answers=[{"step": "map:volts:power_brick"}, {"step": "map:volts:main_board"}], labels=[{"module": "power_brick", "v": 5, "says": "OUTPUT 5V 2.5A"}])
    assert "OUTPUT 5V 2.5A" in seen["next"]["care"]


def test_a_board_with_a_socket_is_no_supply_to_be_warned_of():
    fault = _fault(on="charging_board", may=["charging_board"], mend={"do": "swap", "skill": "screwdriver", "minutes": 60})
    got = ff.find(_map("phone-android-cracked"), {"charging_board": "dead"}, faults=[fault], answers=[FLAT])
    assert "care" not in next(r for r in got["left"] if r["id"] == "f")


# ---------------------------------------------------------------------------------------------------------------- readings

ROUTER = {k: "dead" for k in ("main_board", "wifi_radios", "ethernet", "gpio_lines")}


def test_no_volts_at_the_adapter_convicts_it_whatever_the_model():
    got = ff.find(_map("wifi-router"), ROUTER, answers=[{"step": "map:volts:power_brick", "value": 0.02}])
    assert got["end"] == "found" and got["fault"]["on"] == "power_brick" and "stays shut" in got["fault"]["shut"]


def test_a_figure_of_another_model_clears_nothing():
    got = ff.find(_map("wifi-router"), ROUTER, model="Somebody's Router X1", answers=[{"step": "map:volts:power_brick", "value": 12.1}])
    assert "part:power_brick" in {r["id"] for r in got["left"]}
    assert "other models" in ff.judge({"v": [12, 12], "own": False}, 12.1)["says"]


def test_the_same_figure_of_the_persons_own_model_or_label_does():
    for how in ({"model": "Arcadyan WG630223-TC"}, {"model": "?", "labels": [{"module": "power_brick", "v": 12, "a": 1, "dc": True, "picture": 1}]}):
        got = ff.find(_map("wifi-router"), ROUTER, answers=[{"step": "map:volts:power_brick", "value": 12.1}], **how)
        assert "part:power_brick" in {r["id"] for r in got["out"]}, how


def test_an_alternating_label_is_no_figure_for_direct_volts():
    steps = ff.with_labels([_step(do="volts", power="on", at={"module": "power_brick"})], [{"module": "power_brick", "v": 9, "dc": False}])
    assert steps[0]["should"] is None


def test_a_reading_in_between_clears_nothing():
    assert ff.judge({"v": [12, 12], "own": True}, 14.5)["is"] == "off"
    for value in (7.0, 14.5):
        got = ff.find(_map("wifi-router"), ROUTER, model="WG630223", answers=[{"step": "map:volts:power_brick", "value": value}])
        assert len(got["left"]) == 4 and not any(r["sure"] for r in got["left"]), value


def test_an_agents_step_at_a_supply_counts_as_measured_at_its_output():
    dead = {k: "dead" for k in ("main_board", "screen", "keyboard")}
    step = _step(do="volts", power="on", at={"module": "charger"}, outcomes=[{"id": "a", "say": "about the label's figure", "when": "good", "clears": [], "points": []}, {"id": "b", "say": "nothing", "when": "none", "clears": [], "points": ["f"]}])
    fault = _fault(on="charger", way="no power", may=list(dead))
    alive = ff.find(_map("laptop"), dead, faults=[fault], steps=[step], answers=[FLAT, {"step": "s", "outcome": "a"}])
    assert {"f", "part:charger"} <= {r["id"] for r in alive["out"]} and not any(r["points"] for r in alive["left"])
    gone = ff.find(_map("laptop"), dead, faults=[fault], steps=[step], answers=[FLAT, {"step": "s", "outcome": "b"}])
    assert gone["left"][0]["id"] == "f" and gone["left"][0]["sure"]


def test_a_supply_that_gives_its_volts_alone_can_still_be_too_weak():
    alone = ff.find(_map("wifi-router"), ROUTER, model="Arcadyan WG630223-TC", answers=[{"step": "map:volts:power_brick", "value": 12.1}])
    assert "weak:power_brick" in {r["id"] for r in alone["left"]} and "part:power_brick" in {r["id"] for r in alone["out"]}
    under_load = ff.find(_map("wifi-router"), ROUTER, model="Arcadyan WG630223-TC", answers=[{"step": "map:volts:main_board", "value": 12.0}])
    assert "weak:power_brick" in {r["id"] for r in under_load["out"]}
    sags = ff.find(_map("wifi-router"), ROUTER, model="Arcadyan WG630223-TC", answers=[{"step": "map:volts:power_brick", "value": 12.1}, {"step": "map:volts:main_board", "value": 8.0}])
    assert sags["left"][0]["points"] and "weak:power_brick" in {r["id"] for r in sags["left"] if r["points"]} and "part:main_board" not in {r["id"] for r in sags["left"] if r["points"]}


def test_a_lamp_that_lights_does_not_clear_a_weak_supply():
    """The documented end of a router whose power light turned yellow: its adapter had aged."""
    got = ff.find(_map("wifi-router"), {"gpio_lines": "works", "wifi_radios": "dead"})
    assert "weak:power_brick" in {r["id"] for r in got["left"]} and "part:power_brick" in {r["id"] for r in got["out"]}


@pytest.mark.parametrize("way", ff.UNSEEN)
def test_what_looks_whole_is_less_likely_and_not_ruled_out(way):
    steps = [_step(do="look", outcomes=[{"id": "a", "say": "looks whole", "clears": ["f"], "points": []}, {"id": "b", "say": "burnt", "clears": [], "points": ["f"]}])]
    got = ff.find(_map("inkjet-printer"), {"paper_feed": "dead"}, faults=[_fault(way=way)], steps=steps, answers=[{"step": "s", "outcome": "a"}])
    row = next(r for r in got["left"] if r["id"] == "f")
    assert row["weight"] < 4
    worn = ff.find(_map("inkjet-printer"), {"paper_feed": "dead"}, faults=[_fault(way="dirty or worn")], steps=steps, answers=[{"step": "s", "outcome": "a"}])
    assert "f" in {r["id"] for r in worn["out"]}


def test_a_step_that_makes_it_work_again_ends_the_search():
    steps = [_step(do="reseat", outcomes=[{"id": "a", "say": "it works", "clears": [], "points": ["f"], "works_again": True}, {"id": "b", "say": "no change", "clears": ["f"], "points": []}])]
    got = ff.find(_map("inkjet-printer"), {"paper_feed": "dead"}, faults=[_fault()], steps=steps, answers=[{"step": "s", "outcome": "a"}])
    assert got["end"] == "mended" and got["fault"]["id"] == "f"


@pytest.mark.parametrize("value, is_", [(12.0, "good"), (10.9, "good"), (13.1, "good"), (0.0, "none"), (0.4, "none"), (-12.0, "good"), (19.0, "much"), (9.0, "off"), (1.0, "none"), (14.5, "off")])
def test_what_a_reading_is(value, is_):
    assert ff.judge({"v": [12, 12], "own": True}, value)["is"] == is_


def test_without_a_published_figure_there_is_only_something_or_nothing():
    assert ff.judge(None, 5.0)["is"] == "some" and ff.judge(None, 0.1)["is"] == "none"
    assert "Nobody published" in ff.judge(None, 5.0)["says"]


def test_a_broken_winding_shows_in_ohms():
    assert ff.judge({"ohm": [19.7, 28.8], "own": False}, 5000)["is"] == "open"
    assert ff.judge({"ohm": [19.7, 28.8], "own": False}, 24)["is"] == "some"
    assert ff.judge({"ohm": [19.7, 28.8], "own": True}, 24)["is"] == "good"


def test_volts_that_arrive_at_the_board_leave_the_board():
    got = ff.find(_map("wifi-router"), ROUTER, model="Arcadyan WG630223-TC", answers=[{"step": "map:volts:power_brick", "value": 12.1}, {"step": "map:volts:main_board", "value": 12.0}])
    assert got["end"] == "found" and got["fault"]["on"] == "main_board"


def test_a_pack_that_sleeps_is_not_called_dead():
    """Some laptop packs give nothing until the machine wakes them: 0 V proves nothing."""
    dead = {k: "dead" for k in ("main_board", "screen", "keyboard")}
    got = ff.find(_map("laptop"), dead, answers=[FLAT, {"step": "map:volts:battery_pack", "value": 0.0}])
    assert not any(r["points"] for r in got["left"]) and len(got["left"]) > 1


def test_what_the_map_says_a_reading_means_counts_for_the_own_model_only():
    step = {"id": "x", "do": "volts", "at": {"module": "power_brick"}, "side": "gives", "should": {"v": [12, 12], "own": True}, "outcomes": []}
    row = {"v": [0, 0.5], "means": "Asleep, not dead.", "is": "no proof", "models": ["ABC123"]}
    assert ff._meant({**step, "reads": [{**row, "own": True}]}, 0.0)["is"] == "told"
    assert ff._meant({**step, "reads": [{**row, "is": "faulty", "own": True}]}, 0.0)["is"] == "bad"
    other = ff._meant({**step, "reads": [{**row, "is": "faulty", "own": False}]}, 0.0)
    assert other["is"] == "told" and "decides nothing" in other["says"]


# ---------------------------------------------------------------------------------------------------- answers and what is left

def _two(**more):
    return [_fault("f"), _fault("g", what="a gear has lost teeth", way="broken", likely="rare", **more)]


def test_an_answer_that_points_at_one_thing_alone_decides():
    got = ff.find(_map("inkjet-printer"), {"paper_feed": "dead", "carriage_axis": "works"}, faults=_two(), steps=[_step(outcomes=[{"id": "a", "say": "smooth", "clears": [], "points": ["f"]}, {"id": "b", "say": "rough", "clears": ["f"], "points": []}])], answers=[{"step": "s", "outcome": "a"}])
    assert got["end"] == "found" and got["fault"]["id"] == "f"


def test_a_fault_pointed_at_and_cleared_stays_in_as_a_doubt():
    steps = [_step(id="s1"), _step(id="s2")]
    got = ff.find(_map("inkjet-printer"), {"paper_feed": "dead"}, faults=[_fault()], steps=steps, answers=[{"step": "s1", "outcome": "b"}, {"step": "s2", "outcome": "a"}])
    row = next(r for r in got["left"] if r["id"] == "f")
    assert row["doubt"] and not row["sure"] and "disagree" in row["because"][-1]["says"]
    back = ff.find(_map("inkjet-printer"), {"paper_feed": "dead"}, faults=[_fault()], steps=steps, answers=[{"step": "s2", "outcome": "a"}, {"step": "s1", "outcome": "b"}])
    assert next(r for r in back["left"] if r["id"] == "f")["doubt"]


def test_a_step_that_could_not_be_done_changes_nothing_and_is_not_asked_again():
    m, said = _map("inkjet-printer"), {"paper_feed": "dead", "carriage_axis": "works"}
    before = ff.find(m, said, faults=_two(), steps=[_step()])
    after = ff.find(m, said, faults=_two(), steps=[_step()], answers=[{"step": "s", "outcome": None}])
    assert before["next"]["id"] == "s" and (after["next"] or {}).get("id") != "s"
    assert {r["id"] for r in before["left"]} == {r["id"] for r in after["left"]}


def test_the_safe_step_comes_before_the_quick_one_inside():
    inside = _step(id="in", opens=["paper_feed"], minutes=1)
    outside = _step(id="out", minutes=9)
    assert ff.find(_map("inkjet-printer"), {"paper_feed": "dead"}, faults=[_fault()], steps=[inside, outside])["next"]["id"] == "out"


def test_mending_that_did_not_help_goes_on_and_mending_that_did_ends_it():
    m, said, steps, seen = _map("inkjet-printer"), {"paper_feed": "dead"}, [_step()], [{"step": "s", "outcome": "b"}]
    assert ff.find(m, said, faults=_two(), steps=steps, answers=seen)["fault"]["id"] == "f"
    on = ff.find(m, said, faults=_two(), steps=steps, answers=[*seen, {"fault": "f", "helped": False}])
    assert "f" in {r["id"] for r in on["out"]} and on["end"] != "mended"
    assert ff.find(m, said, faults=_two(), steps=steps, answers=[*seen, {"fault": "f", "helped": True}])["end"] == "mended"


def test_when_everything_is_ruled_out_hs_says_that_it_cannot_tell():
    m = {"modules": [{"id": "a", "name": "A", "gives": [], "joined": {"how": "screws", "to": []}, "needs": [], "offers": []}]}
    got = ff.find(m, {"a": "dead"}, faults=[_fault(on="a", may=["a"])], steps=[_step(do="try", outcomes=[{"id": "a", "say": "x", "clears": ["f", "part:a"], "points": []}, {"id": "b", "say": "y", "clears": [], "points": ["f"]}])], answers=[{"step": "s", "outcome": "a"}])
    assert got["end"] == "cannot tell" and "cannot tell" in got["says"]


def test_nothing_is_searched_before_somebody_says_what_does_not_work():
    assert ff.find(_map("wifi-router"), {"ethernet": "works"})["end"] == "nothing"


def test_a_picture_that_shows_a_fault_points_at_it_but_is_no_proof():
    got = ff.find(_map("inkjet-printer"), {"paper_feed": "dead", "carriage_axis": "works"}, faults=[_fault(shown=[1]), _fault("g")])
    row = got["left"][0]
    assert row["id"] == "f" and row["points"] == 1 and not row["sure"]


def test_every_shipped_map_can_be_searched_from_every_part():
    for name, m in splice_map.maps().items():
        for part in m["modules"]:
            got = ff.find(m, {part["id"]: "dead"}, answers=[FLAT])
            assert got["end"] in (None, "one of", "left", "found", "workshop"), (name, part["id"], got["end"])
            assert got["next"] is None or not ff.refused(got["next"], m), (name, part["id"])


def test_smoke_ends_the_way_before_anything_else():
    got = ff.find(_map("inkjet-printer"), {"paper_feed": "dead"}, strange=["smoke or sparks"])
    assert got["end"] == "stop" and "Pull the plug" in got["says"] and got["next"] is None
    assert ff.find(_map("inkjet-printer"), {"paper_feed": "dead"}, strange=["smoke or sparks"], answers=[{"settled": "smoke or sparks"}])["end"] != "stop"


def test_a_thing_that_works_and_whines_can_be_searched_too():
    fault = _fault(on="main_board", may=["wifi_radios"], way="broken")
    assert ff.find(_map("wifi-router"), {"wifi_radios": "works"}, strange=["noise"])["end"] == "nothing"
    got = ff.find(_map("wifi-router"), {"wifi_radios": "works"}, faults=[fault], steps=[_step()], strange=["noise"])
    assert got["next"]["id"] == "s" and [r["id"] for r in got["left"]] == ["f"]


def test_pointing_at_the_part_itself_points_at_what_was_named_there_and_clearing_it_does_not():
    m, said = _map("inkjet-printer"), {"paper_feed": "dead", "carriage_axis": "works"}
    steps = [_step(do="try", outcomes=[{"id": "a", "say": "x", "clears": [], "points": ["part:paper_feed"]}, {"id": "b", "say": "y", "clears": ["part:paper_feed"], "points": []}])]
    named = ff.find(m, said, faults=_two(), steps=steps, answers=[{"step": "s", "outcome": "a"}])
    assert {r["id"] for r in named["left"] if r["points"]} == {"f", "g"}
    cleared = ff.find(m, said, faults=_two(), steps=steps, answers=[{"step": "s", "outcome": "b"}])
    assert {"f", "g"} <= {r["id"] for r in cleared["left"]}


def test_where_all_that_is_left_is_a_workshops_nobody_is_told_to_try():
    shop = {"skill": "workshop", "minutes": 60}
    faults = [_fault(on="paper_feed", stops=["paper_feed"], may=[], mend=shop), _fault("g", on="paper_feed", stops=["paper_feed"], may=[], mend=shop)]
    steps = [_step(do="try", outcomes=[{"id": "a", "say": "x", "clears": [], "points": ["f", "g"]}, {"id": "b", "say": "y", "clears": ["f"], "points": []}])]
    got = ff.find(_map("inkjet-printer"), {"paper_feed": "dead"}, faults=faults, steps=steps, answers=[{"step": "s", "outcome": "a"}], inside="yes")
    assert got["end"] == "one of" and "work for a workshop" in got["says"] and "do not open it" in got["more"] and "cheapest to try" not in got["more"]


def test_what_would_have_mended_it_and_did_not_counts_against_the_fault():
    m, said = _map("inkjet-printer"), {"paper_feed": "dead", "carriage_axis": "works"}

    def after(do):
        steps = [_step(do=do, outcomes=[{"id": "a", "say": "works again", "clears": [], "points": ["f"], "works_again": True}, {"id": "b", "say": "the same", "clears": [], "points": []}])]
        return ff.find(m, said, faults=_two(), steps=steps, answers=[{"step": "s", "outcome": "b"}])
    assert "f" in {r["id"] for r in after("swap")["out"]}
    cleaned = next(r for r in after("clean")["left"] if r["id"] == "f")
    assert cleaned["weight"] == 1.0


def test_who_looked_at_the_thing_itself_knows_more_than_a_picture():
    steps = [_step(outcomes=[{"id": "a", "say": "clean from end to end", "clears": [], "less": ["f"], "points": []}, {"id": "b", "say": "dirty", "clears": [], "points": ["f"]}])]
    got = ff.find(_map("inkjet-printer"), {"paper_feed": "dead", "carriage_axis": "works"}, faults=[_fault(shown=[1]), _fault("g", shown=[2])], steps=steps, answers=[{"step": "s", "outcome": "a"}])
    assert got["left"][0]["id"] == "g" and next(r for r in got["left"] if r["id"] == "f")["points"] == 0


def test_pointed_at_among_others_is_no_finding():
    """The paper feed of a documented Epson: the roller had left its seat, and HS called a spring "most likely" because one answer pointed at the roller's rubber and at the spring, the rubber
    was cleared, and the step that shows the spring had not been done. "I cannot tell from this" was the right end."""
    m, said = _map("inkjet-printer"), {"paper_feed": "dead", "carriage_axis": "works"}
    faults = [_fault("rubber"), _fault("spring", way="broken", likely="sometimes"), _fault("gear", way="broken", likely="rare")]
    steps = [_step(id="turns", do="listen", outcomes=[{"id": "a", "say": "turns and slips", "clears": [], "points": ["rubber", "spring"]}, {"id": "b", "say": "stands", "clears": [], "points": ["gear"]}]),
             _step(id="spring?", outcomes=[{"id": "a", "say": "hangs loose", "clears": [], "points": ["spring"]}, {"id": "b", "say": "sits", "clears": ["spring"], "points": []}]),
             _step(id="wipe", do="clean", outcomes=[{"id": "a", "say": "goes", "clears": [], "points": ["rubber"]}, {"id": "b", "say": "grippy, no change", "clears": ["rubber"], "points": []}])]
    done = [{"step": "turns", "outcome": "a"}, {"step": "spring?"}, {"step": "wipe", "outcome": "b"}]
    got = ff.find(m, said, faults=faults, steps=steps, answers=done)
    assert got["end"] == "left" and got["says"].startswith("HS cannot tell from this.") and got["fault"]["id"] == "spring" and got["undone"] == ["Look."]
    seen = ff.find(m, said, faults=faults, steps=steps, answers=[done[0], {"step": "spring?", "outcome": "a"}, done[2]])
    assert seen["end"] == "found" and seen["fault"]["id"] == "spring"


def test_a_photograph_alone_is_no_finding():
    got = ff.find(_map("inkjet-printer"), {"paper_feed": "dead", "carriage_axis": "works"}, faults=[_fault(shown=[1]), _fault("g")])
    assert got["end"] == "left" and "Only a photograph points at it" in got["more"]


def test_a_meter_says_in_which_part_it_lies_before_anybody_knows_what_in_it():
    faults = [_fault("a", on="main_board", way="broken", stops=["wifi_radios"], may=[]), _fault("b", on="main_board", way="stuck", stops=["wifi_radios"], may=[], likely="rare")]
    got = ff.find(_map("wifi-router"), ROUTER, faults=[{**f, "stops": list(ROUTER)} for f in faults], model="Arcadyan WG630223-TC", answers=[{"step": "map:volts:power_brick", "value": 12.1}, {"step": "map:volts:main_board", "value": 12.0}])
    assert got["end"] == "found" and got["says"].startswith("It lies in the main board.")


def test_a_photograph_does_not_lead_past_the_safe_steps():
    """The drill's motor was in the picture, and HS sent the person into the open case before the battery had been swapped."""
    faults = [_fault(shown=[1]), _fault("g")]
    inside = _step(id="in", opens=["paper_feed"], outcomes=[{"id": "a", "say": "worn", "clears": [], "points": ["f"]}, {"id": "b", "say": "good", "clears": ["f"], "points": []}])
    outside = _step(id="out", do="swap", outcomes=[{"id": "a", "say": "goes", "clears": [], "points": ["g"], "works_again": True}, {"id": "b", "say": "the same", "clears": [], "points": []}])
    got = ff.find(_map("inkjet-printer"), {"paper_feed": "dead", "carriage_axis": "works"}, faults=faults, steps=[inside, outside])
    assert got["next"]["id"] == "out" and got["left"][0]["id"] == "f"


def test_no_volts_somewhere_on_a_board_do_not_clear_the_board():
    """Behind the converter of a documented router nothing arrived because the converter was burnt. Read as "nothing arrives at the board" that would have cleared it."""
    fault = _fault(on="main_board", way="broken", stops=list(ROUTER), may=[])
    outcomes = [{"id": "a", "say": "a steady reading", "when": "some", "clears": ["f"], "points": []}, {"id": "b", "say": "zero", "when": "none", "clears": [], "points": ["f"]}]
    behind = _step(do="volts", power="on", at={"module": "main_board", "contact": "second capacitor", "entry": False}, outcomes=outcomes)
    label = [{"module": "main_board", "v": 9}]
    got = ff.find(_map("wifi-router"), ROUTER, faults=[fault], steps=[behind], labels=label, answers=[{"step": "s", "value": 0.0}])
    assert got["end"] == "found" and got["fault"]["id"] == "f"
    assert next(s for s in got["ways"].values() if s["id"] == "s")["should"] is None  # the label tells the input, not this place
    entry = _step(do="volts", power="on", at={"module": "main_board", "contact": "power socket", "entry": True}, outcomes=[{**o, "clears": [], "points": []} for o in outcomes])
    at_the_door = ff.find(_map("wifi-router"), ROUTER, faults=[fault], steps=[entry], labels=label, answers=[{"step": "s", "value": 0.0}])
    assert "f" in {r["id"] for r in at_the_door["out"]}


def test_one_place_is_measured_once():
    mine = _step(do="volts", power="on", at={"module": "power_brick"}, outcomes=[{"id": "a", "say": "the label's figure", "when": "good", "clears": [], "points": []}, {"id": "b", "say": "nothing", "when": "none", "clears": [], "points": ["f"]}])
    got = ff.find(_map("wifi-router"), ROUTER, faults=[_fault(on="power_brick", way="no power", stops=list(ROUTER), may=[])], steps=[mine], answers=[{"step": "s", "outcome": "a"}])
    assert "map:volts:power_brick" not in got["ways"] and got["next"]["id"] != "map:volts:power_brick"


def test_a_part_that_runs_clears_what_feeds_it_and_not_a_weak_supply():
    """The stranger of 26 December 2026: "the roller turns", and "the motor is dead" and the signals from the board were still not ruled out."""
    m, said = _map("inkjet-printer"), {"paper_feed": "dead"}
    dead_motor = _fault("motor", on=None, between=["main_board", "paper_feed"], way="no signal", stops=["paper_feed"], may=[])
    faults = [_fault(), dead_motor]
    before = {r["id"] for r in ff.find(m, said, faults=faults)["left"]}
    assert {"motor", "part:power_supply"} <= before
    by_words = ff.find(m, said, faults=faults, runs=["paper_feed"])
    assert not {"motor", "signal:main_board>paper_feed", "part:main_board", "part:power_supply", "power:power_supply>main_board"} & {r["id"] for r in by_words["left"]}
    assert {"f", "weak:power_supply"} <= {r["id"] for r in by_words["left"]}
    turns = _step(do="listen", outcomes=[{"id": "a", "say": "it turns", "clears": [], "points": [], "runs": ["paper_feed"]}, {"id": "b", "say": "it stands", "clears": [], "points": ["motor"]}])
    by_answer = ff.find(m, said, faults=faults, steps=[turns], answers=[{"step": "s", "outcome": "a"}])
    assert {r["id"] for r in by_answer["left"]} == {r["id"] for r in by_words["left"]}
    # a fault that comes and goes may just be away: then a part that runs clears nothing, by the words or by an answer
    assert "motor" in {r["id"] for r in ff.find(m, said, faults=faults, runs=["paper_feed"], sometimes=True)["left"]}
    assert "motor" in {r["id"] for r in ff.find(m, said, faults=faults, steps=[turns], answers=[{"step": "s", "outcome": "a"}], sometimes=True)["left"]}


def test_what_was_done_while_looking_is_not_told_again():
    mend = {"do": "swap", "skill": "anyone", "minutes": 50, "steps": [{"say": "Wipe the roller.", "minutes": 10, "step": "s"}, {"say": "Fit a new one.", "minutes": 40, "step": None}]}
    step = _step(do="clean", outcomes=[{"id": "a", "say": "goes", "clears": [], "points": ["f"]}, {"id": "b", "say": "grey cloth, no change", "clears": [], "points": ["f"]}])
    before = ff.find(_map("inkjet-printer"), {"paper_feed": "dead"}, faults=[_fault(mend=mend)], steps=[step])
    after = ff.find(_map("inkjet-printer"), {"paper_feed": "dead"}, faults=[_fault(mend=mend)], steps=[step], answers=[{"step": "s", "outcome": "b"}])
    of = lambda got: next(r for r in got["left"] if r["id"] == "f")["mend"]  # noqa: E731
    assert [s["done"] for s in of(before)["steps"]] == [False, False] and of(before)["minutes"] == 50
    assert [s["done"] for s in of(after)["steps"]] == [True, False] and of(after)["minutes"] == 40
    skipped = ff.find(_map("inkjet-printer"), {"paper_feed": "dead"}, faults=[_fault(mend=mend)], steps=[step], answers=[{"step": "s", "outcome": None}])
    assert not of(skipped)["steps"][0]["done"]
    assert ff.still_to_do(_fault(mend={"steps": ["Old form."], "minutes": 5}), [])["mend"]["steps"][0]["say"] == "Old form."
