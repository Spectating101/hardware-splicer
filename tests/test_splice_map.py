"""The splice maps: the checker finds every fault at once, and questions are answered from the map or with "not known". The maps used here are invented."""
from __future__ import annotations

import copy
import json
import shutil
import subprocess
import sys
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from hardware_splicer import engineering_toolbelt as tb, splice_ask as sa, splice_map as sm
from hardware_splicer.splice_map_api import create_splice_map_router

INVENTED = Path(__file__).parent / "fixtures" / "splice_map"
PHONE = "phone-android-cracked"


@pytest.fixture(autouse=True)
def invented_maps(monkeypatch):
    monkeypatch.setattr(sm, "DATA", INVENTED)
    sm.maps.cache_clear()
    yield
    sm.maps.cache_clear()


@pytest.fixture
def phone():
    return copy.deepcopy(sm.read(INVENTED / f"{PHONE}.json"))


def _problems(data):
    return "\n".join(sm.check(data, PHONE)[0])


def test_the_invented_maps_are_in_order():
    for path in INVENTED.glob("*.json"):
        assert sm.check(sm.read(path), path.stem)[0] == []


def test_every_map_hs_ships_is_in_order():
    for path in (Path(sm.__file__).parent / "data" / "splice_map").glob("*.json"):
        assert sm.check(sm.read(path), path.stem)[0] == [], path.name


@pytest.mark.parametrize("spoil, says", [
    (lambda m: m.update(colour="red"), "unknown field 'colour'"),
    (lambda m: m["modules"][0].update(weight=3), "unknown field 'weight'"),
    (lambda m: m["modules"][0]["evidence"].append("e99"), "names evidence e99, which does not exist"),
    (lambda m: m["without"][0].update(evidence=[]), "every claim names the evidence"),
    (lambda m: m["without"][1].update(say="Starts and runs."), "on `inferred` alone without saying so"),
    (lambda m: m["modules"][0]["needs"][0].update(figures={"supply": 4}), "has no unit"),
    (lambda m: m["modules"][0]["needs"][0].update(figures={"v": "3.4 to 4.4"}), "must be a number"),
    (lambda m: m["open"][0].pop("cheapest_test"), "cheapest_test is missing"),
    (lambda m: m["without"][0].update(remove=["antenna"]), "remove names module antenna, which does not exist"),
    (lambda m: m["splices"][0]["keep"].append("lidar"), "keep names module lidar, which does not exist"),
    (lambda m: m["splices"][0]["leave_out"].append("display"), "display is removed and kept at the same time"),
    (lambda m: m["without"][0].update(then="fine"), "then is 'fine'"),
    (lambda m: m["without"][4].update(then="not known"), "no open question has it"),
    (lambda m: m["modules"][1].update(size_mm=[0, 0, 0]), "size_mm must be three figures above 0"),
    (lambda m: m["evidence"]["e1"].pop("url"), "needs the url"),
    (lambda m: m["evidence"]["e4"].update(says="it works"), "must give the reason"),
    (lambda m: m["splices"][1].update(evidence=["e4"]), "rests on `inferred` alone"),
    (lambda m: m.update(id="laptop"), "the file is named phone-android-cracked.json"),
    (lambda m: m["open"][1].update(matters_for=["the weather"]), "neither a module id nor the function of a splice"),
])
def test_each_fault_is_named(phone, spoil, says):
    spoil(phone)
    assert says in _problems(phone)


def test_all_faults_come_at_once(phone):
    phone["modules"][0]["evidence"] = ["e99"]
    phone["without"][0]["remove"] = ["antenna"]
    phone["open"][0].pop("minutes")
    found = _problems(phone)
    assert all(s in found for s in ("e99", "antenna", "minutes is missing"))


@pytest.mark.parametrize("data", [[], {}, {"modules": 3}, {"modules": [None, {"id": 4, "joined": "x", "needs": "y"}], "without": [{}], "splices": [[]], "evidence": [], "open": [1], "hazards": None}])
def test_nonsense_is_a_list_of_problems_and_not_a_crash(data):
    assert sm.check(data)[0]


def test_a_name_given_twice_is_not_lost_in_silence(tmp_path):
    (tmp_path / "x.json").write_text('{"evidence": {"e1": 1, "e1": 2}}')
    with pytest.raises(ValueError, match="'e1' is given twice"):
        sm.read(tmp_path / "x.json")


def test_a_copy_of_the_checker_runs_alone(tmp_path):
    shutil.copy(sm.__file__, tmp_path / "check.py")
    run = subprocess.run([sys.executable, "-I", str(tmp_path / "check.py"), "check", str(INVENTED / f"{PHONE}.json")], capture_output=True, text=True, timeout=60)
    assert run.returncode == 0 and "in order" in run.stdout


# ------------------------------------------------------------------------------------------------ questions

@pytest.mark.parametrize("text, tags", [
    ("a motor with a position sensor", ["motor", "position sensor"]), ("a computer with Wi-Fi", ["computer", "wifi"]), ("a screen", ["screen"]), ("a motor driver", ["motor driver"]),
    ("a battery charger", ["battery charger"]), ("a battery and a charger", ["battery", "battery charger"]), ("the SIM card", ["mobile network"]), ("我需要螢幕", ["screen"]), ("a light sensor", ["light sensor"]), ("a touchscreen and a lamp", ["touch", "light"]), ("fed from the other one", ["power supply"]), ("a cup of tea", [])])
def test_functions_are_found_in_words(text, tags):
    assert sa.functions(text) == tags


def test_two_functions_come_from_one_device_and_its_splice_is_named():
    got = sa.need("a motor with a position sensor")
    assert [w["device"] for w in got["ways"]] == ["inkjet-printer"]
    assert [x["id"] for x in got["ways"][0]["modules"]] == ["carriage_motor", "encoder"]
    assert got["ways"][0]["as_a_splice"][0]["function"] == "motor that knows where it is"
    assert "robot-vacuum" in {d["device"] for d in got["catalogue_only"]}


def test_a_supply_is_held_to_the_volts_and_amps_asked_for():
    got = sa.need("a 24 V supply for 1 A")
    assert [(w["device"], w["supply"][0]["verdict"]) for w in got["ways"]] == [("inkjet-printer", "fits")] and "24 V" in sa.headline(got) and sa.plain(got)
    assert sa.need("a 12 V supply")["ways"][0]["supply"][0]["verdict"] == sa.DESTROYS


def test_what_differs_by_model_is_said_to_differ():
    assert sa.without(PHONE, ["battery"])["then"] == "depends on the model"
    assert sa.without(PHONE, ["battery"], "Model A")["then"] == "stops"
    assert sa.without(PHONE, ["battery"], "Model B")["then"] == "works less well"
    assert sa.without(PHONE, ["cameras", "battery"], "Model A")["then"] == "stops"


def test_a_model_nobody_looked_at_is_not_known():
    got = sa.without(PHONE, ["battery"], "Model C")
    assert got["then"] == "not known" and "Model C" in got["why"] and got["find_out"]


def test_two_parts_that_each_can_go_are_not_said_to_go_together():
    got = sa.without(PHONE, ["cameras", "speaker"])
    assert got["then"] == "not known" and "all of them gone at once" in got["why"] and got["find_out"]


def test_what_must_stay_and_what_nobody_says():
    got = sa.without(PHONE, ["cameras"])
    assert got["then"] == "works" and [w["remove"] for w in got["must_stay"]] == [["battery"], ["display"]] and got["nobody_says"] == ["main_board"]
    assert got["parts"][0]["rests_on"] == "measured" and got["parts"][0]["evidence"] == ["measured, Model A: https://example.org/measured"]


def test_joining_compares_what_is_asked_with_what_is_offered():
    got = sa.join(PHONE, PHONE, "screen")
    way = got["ways"][0]
    assert way["function"] == "second screen of another device" and way["supply_from_receiver"] == "depends"
    offered = {link["by"]: link["receiver_offers"][0] for link in way["links"]}
    assert list(offered) == ["USB-C"] and "0.5 A at most" in offered["USB-C"]["why"]  # the battery contacts are met by the battery that is kept
    assert [q["question"] for q in got["not_known"]] == ["How long is the delay of the picture?"]
    assert sa.join(PHONE, "inkjet-printer", "screen")["not_known"] == ["no module of inkjet-printer gives screen"]


def test_what_a_kept_module_gives_is_not_asked_of_the_outside(phone):
    by_id = {x["id"]: x for x in phone["modules"]}
    asked = lambda *ids: [(x["id"], n.get("by")) for x, n in sa.met_outside([by_id[i] for i in ids])]  # noqa: E731
    assert asked("display", "main_board", "battery") == [("main_board", "USB-C")]
    assert asked("display", "main_board") == [("main_board", "battery contacts"), ("main_board", "USB-C")]
    assert asked("display") == [("display", None), ("display", "MIPI DSI")]


def test_asking_for_power_compares_the_needs_of_the_one_that_is_fed():
    got = sa.ask("the printer gets its power from the phone's battery")
    fed = {f["for"]: f["giver_offers"][0] for f in got["feeds"]}
    assert got["receiver"] == "inkjet-printer" and fed["carriage_motor"]["verdict"] == "does not fit" and fed["encoder"]["verdict"] == "depends"
    assert sa.headline(got) and sa.plain(got)


def test_two_supplies_are_both_needed_unless_one_stands_in_for_the_other(phone):
    needs = phone["modules"][0]["needs"]
    assert len(sa.alternatives(needs)) == 1
    needs[1].pop("instead_of")
    assert len(sa.alternatives(needs)) == 2
    needs[1]["instead_of"] = "a socket it does not have"
    assert "instead_of names the `by` of another need" in _problems(phone)


def test_wifi_is_on_the_main_board_and_is_not_taken_for_the_board():
    got = sa.without(PHONE, ["Wi-Fi"])
    assert got["then"] == "cannot come out" and got["cannot_come_out"] == ["Wi-Fi (part of main_board)"] and sa.headline(got) and sa.plain(got)
    both = sa.ask("can the phone lose its cameras and Wi-Fi?")
    assert both["removed"] == ["rear_cameras"] and both["then"] == "works" and both["cannot_come_out"]


@pytest.mark.parametrize("asked, given, verdict", [
    ({"v": [3.4, 4.4], "a_peak": 3}, {"v": 3.9, "a_max": 5}, "fits"), ({"v": [3.4, 4.4], "a_peak": 3}, {"v": 5, "a_max": 5}, sa.DESTROYS), ({"v": 5, "a_max": 1.5}, {"v": 5.1, "a_max": 0.5}, "depends"),
    ({"v": 5, "a_peak": 1.5}, {"v": 5, "ma_max": 500}, "too weak"), ({"v": [3, 5]}, {"v": 4}, "depends"), ({"v": [10, 20], "a": 1}, {"v": [15, 21], "a": 2}, sa.DESTROYS),
    ({"v": [3.0, 3.6], "limit_v": 4.0}, {"v": [3.4, 4.45]}, sa.DESTROYS), ({"v": [3.0, 3.6], "limit_v": 4.0, "a": 0.2}, {"v": 3.8, "a": 1}, "depends"), ({"v": 12, "a_max": 1.5}, {"v": [12, 21]}, sa.DESTROYS),
    ({"v": [18, 20], "a": 2}, {"v": [15, 20], "a": 5}, "may not run when low"), ({"v": [12, 18], "a": 10, "a_stall": 85}, {"v": 5, "a": 0.5}, "too weak"), ({"v": [12, 24], "a": 2}, {"v": 24, "a": 1.5}, "does not fit"),
    ({"v": 12, "a": 1}, {"v": 5, "a": 3}, "does not fit"), ({"v": 12, "a": 1}, {"v": 5, "a": 2.7}, "too weak"), ({"v": 12, "a": 1}, {"v": 5}, "does not fit"),
    ({"v_by_model": [3.3, 5.5]}, {"v": 5, "a": 1}, sa.DESTROYS), ({"v_by_model": [3.3, 5.5]}, {"v": 3.3, "a": 1}, "depends"), ({"v": [6, 21], "w_max": 3.2}, {"v": 12, "a": 1}, "fits"), ({}, {"v": 5}, "not known"), ({"logic_v": 5}, {"v": 5, "a": 1}, "not known")])
def test_a_supply_fits_only_where_the_figures_say_so(asked, given, verdict):
    assert sa.fits({"figures": asked}, {"figures": given})[0] == verdict


def test_what_can_destroy_names_both_figures_and_the_missing_piece():
    got = sa.compare({"figures": {"v": [3.0, 3.6], "limit_v": 4.0}}, {"figures": {"v": [3.4, 4.45]}})
    assert got["verdict"] == "does not fit: can destroy it" and "step-down converter" in got["missing"]
    assert all(x in got["why"] for x in ("3 to 3.6 V", "stands 4 V at most", "3.4 to 4.45 V", got["missing"]))


def test_a_supply_above_every_make_is_not_said_to_spare_one():
    asked = {"figures": {"v_by_model": [12, 21]}}
    assert "the 12 V one dies" in sa.compare(asked, {"figures": {"v": [15, 21]}})["why"]
    both = sa.compare(asked, {"figures": {"v": [22, 42]}})
    assert both["verdict"] == sa.DESTROYS and "above both" in both["why"] and "one dies" not in both["why"]


def test_too_weak_says_that_no_converter_helps_and_a_converter_is_counted_with_its_loss():
    weak = sa.compare({"figures": {"v": 12, "a": 10}}, {"figures": {"v": 5, "a": 0.5}})
    assert "asks 10 A" in weak["why"] and "given 0.5 A" in weak["why"] and "no converter helps" in weak["why"] and "missing" not in weak
    # 13.5 W go in, 11.5 W come out at 85 %, 12 W are asked: only the loss decides
    loss = sa.compare({"figures": {"v": 12, "a": 1}}, {"figures": {"v": 5, "a": 2.7}})
    assert loss["verdict"] == "too weak" and "85%" in loss["why"]
    helps = sa.compare({"figures": {"v": 12, "a": 1}}, {"figures": {"v": 5, "a": 3}})
    assert "step-up converter to 12 V" in helps["missing"] and "85%" in helps["why"]
    both = sa.compare({"figures": {"v": 12, "a": 5}}, {"figures": {"v": 24, "a": 1}})
    assert both["verdict"] == sa.DESTROYS and "no converter helps" in both["why"] and "missing" not in both


@pytest.mark.parametrize("asked, given, verdict", [({"logic_v": 3.3}, {"logic_v": 5}, sa.DESTROYS), ({"logic_v": 5}, {"logic_v": 3.3}, sa.DESTROYS), ({"control_v": [3.0, 3.24]}, {"logic_v": 3.3}, "depends"), ({"logic_v": 3.3}, {"v": [0, 19]}, sa.DESTROYS), ({}, {"logic_v": 5}, "depends")])
def test_two_signals_at_different_volts_need_a_level_shifter(asked, given, verdict):
    got = sa.compare_signal({"figures": asked}, {"figures": given})
    assert got["verdict"] == verdict and ("level shifter" in got.get("missing", "")) == (verdict == sa.DESTROYS)


def test_a_limit_below_what_a_part_works_with_is_a_mistake_in_the_map(phone):
    phone["modules"][0]["needs"][0]["figures"]["limit_v"] = 4.0
    assert "limit_v" in _problems(phone)
    phone["modules"][0]["needs"][0]["figures"] = {"v_by_model": 5}
    assert "v_by_model" in _problems(phone)


@pytest.mark.parametrize("text, understood", [
    ("what can I take out of a cracked phone", f"what {PHONE} gives"), ("I need a motor with a position sensor", "who gives motor and position sensor"),
    ("Android phone without battery and cameras: does it run, what must stay", f"{PHONE} without battery, rear_cameras"), ("can the printer lose its encoder?", "inkjet-printer without encoder"),
    ("phone A gets phone B's screen", f"{PHONE} gets screen out of {PHONE}"), ("use the phone as a screen for the printer", f"inkjet-printer gets screen out of {PHONE}"),
    ("printer gets the phone's screen", f"inkjet-printer gets screen out of {PHONE}"), ("破手機", f"what {PHONE} gives")])
def test_a_sentence_becomes_one_of_the_four_questions(text, understood):
    got = sa.ask(text)
    assert got["understood"] == understood and sa.plain(got)


def test_a_device_without_a_map_is_said_to_have_none():
    for name in ("3D printer", "hoverboard", "a cup of tea"):
        with pytest.raises(sa.AskError, match="no splice map"):
            sa.device(name)


@pytest.mark.parametrize("text, named", [
    ("motor out of a washing machine", "washing machine"), ("the motor of my old washing machine", "washing machine"), ("the phone gets the washing machine's motor", "washing machine"), ("洗衣機的馬達", "washing machine"),
    ("motor out of a 3D printer", "3D printer"), ("a motor from a zorblax", "zorblax"), ("microwave without a fan", "microwave"), ("the battery of an iPhone", "iPhone")])
def test_a_sentence_about_a_device_without_a_map_says_so_before_it_names_others(text, named):
    got = sa.ask(text)
    assert got["asked"] == "not mapped" and got["named"] == named
    assert sa.headline(got).startswith(f"HS has no splice map of {named}") and "NOT MAPPED" in sa.plain(got).split("OTHER devices")[0]
    env = tb.call("hs_splice_map", {"ask": text})
    assert not env["ok"] and named in env["problems"][0] and env["summary"].startswith("HS has no splice map")


def test_the_others_are_still_named_and_so_is_what_the_catalogue_has():
    got = sa.ask("motor out of a washing machine")
    assert [w["device"] for w in got["instead"]["ways"]] == ["inkjet-printer"] and got["catalogue"]["id"] == "washing-machine-top-load"
    assert sa.answer({"need": "a motor out of a washing machine"})["asked"] == "not mapped"
    assert sm.main(["ask", "motor out of a washing machine"]) == 1


@pytest.mark.parametrize("text", ["I need a motor for a robot", "a motor out of my junk", "I need a motor to open the oven", "a motor with a position sensor", "I want to drive a motor from an Arduino"])
def test_what_somebody_wants_to_make_is_not_taken_for_the_device_asked_about(text):
    assert sa.ask(text)["asked"] == "need"


def test_the_tool_the_api_and_the_command_line_give_the_same_answer(capsys):
    want = sa.without(PHONE, ["battery"], "Model A")
    env = tb.call("hs_splice_map", {"device": PHONE, "without": ["battery"], "model": "Model A"})
    assert env["ok"] and env["result"] == want and env["sources"] == ["https://example.org/reported"] and "stops" in env["summary"]
    app = FastAPI()
    app.include_router(create_splice_map_router())
    web = TestClient(app)
    got = web.post("/v1/splice-maps/ask", json={"device": PHONE, "without": ["battery"], "model": "Model A"}).json()
    assert got.pop("headline") and got == want
    assert sm.main(["without", PHONE, "battery", "--model", "Model A", "--json"]) == 0 and json.loads(capsys.readouterr().out) == want
    assert web.get("/v1/splice-maps/ask", params={"q": "I need a teleporter"}).status_code == 422 and web.get("/v1/splice-maps/nothing").status_code == 404
    assert [m["id"] for m in web.get("/v1/splice-maps").json()["maps"]] == ["inkjet-printer", PHONE] and web.get(f"/v1/splice-maps/{PHONE}").json()["schema"] == sm.SCHEMA
    assert not tb.call("hs_splice_map", {"device": PHONE, "want": "screen"})["ok"]


def test_a_device_that_was_drawn_says_so_and_only_a_known_one_can_be_asked_for(tmp_path, monkeypatch):
    monkeypatch.setenv("HARDWARE_SPLICER_STATE_DIR", str(tmp_path))
    app = FastAPI()
    app.include_router(create_splice_map_router())
    web = TestClient(app)
    assert "drawn" not in web.get(f"/v1/splice-maps/{PHONE}").json() and web.get(f"/v1/splice-maps/{PHONE}/drawn.glb").status_code == 404
    (tmp_path / "device-models").mkdir()
    (tmp_path / "device-models" / f"{PHONE}.glb").write_bytes(b"glTF")
    (tmp_path / "device-models" / "stranger.glb").write_bytes(b"glTF")
    assert list(web.get(f"/v1/splice-maps/{PHONE}").json()["drawn"]) == ["glb"]
    got = web.get(f"/v1/splice-maps/{PHONE}/drawn.glb")
    assert got.content == b"glTF" and got.headers["content-type"] == "model/gltf-binary"
    assert [web.get(f"/v1/splice-maps/{x}").status_code for x in ("stranger/drawn.glb", f"{PHONE}/drawn.webp", f"{PHONE}/drawn.json", "..%2F..%2Fetc/drawn.glb")] == [404] * 4


def test_a_drawn_piece_comes_out_of_the_state_folder_and_nothing_else_does(tmp_path, monkeypatch):
    monkeypatch.setenv("HARDWARE_SPLICER_STATE_DIR", str(tmp_path))
    app = FastAPI()
    app.include_router(create_splice_map_router())
    web = TestClient(app)
    assert web.get("/v1/splice-maps/piece/driver.glb").status_code == 404
    (tmp_path / "device-models" / "pieces").mkdir(parents=True)
    for name in ("pieces/driver", "pieces/stranger", "secret"):
        (tmp_path / "device-models" / f"{name}.glb").write_bytes(b"glTF")
    assert web.get("/v1/splice-maps/piece/driver.glb").content == b"glTF"
    assert [web.get(f"/v1/splice-maps/piece/{x}.glb").status_code for x in ("stranger", "..%2Fsecret")] == [404] * 2
