"""A person's pictures stay theirs, what an agent says of them is held to a form, and the interface carries a repair from the first picture to its end. No model and no web here."""
from __future__ import annotations

import contextlib
import copy
import io
import json
import stat
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from urllib.parse import quote

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from PIL import Image

from hardware_splicer import find_fault as ff, find_fault_ask as asks, find_fault_cost, photo_api, photo_circuit, photo_look as pl, photo_store as store, splice_map, work_agents
from hardware_splicer.photo_api import create_repair_router

WORDS = "It switches on and the head moves, but it does not take the paper any more."


@pytest.fixture(autouse=True)
def state(tmp_path, monkeypatch):
    monkeypatch.setenv("HARDWARE_SPLICER_STATE_DIR", str(tmp_path / "state"))
    splice_map.maps.cache_clear()
    yield tmp_path
    for _ in range(100):
        if not store._GOING:
            break
        time.sleep(0.05)
    splice_map.maps.cache_clear()


@pytest.fixture
def web():
    app = FastAPI()
    app.include_router(create_repair_router())
    return TestClient(app)


def _jpeg(size=(800, 600), exif=False):
    im, out = Image.new("RGB", size, (90, 120, 160)), io.BytesIO()
    if exif:
        tags = Image.Exif()
        tags[0x010F] = "SecretPhone"
        tags.get_ifd(0x8825)[1] = "N"
        tags.get_ifd(0x8825)[2] = (24.0, 57.0, 12.0)
        im.save(out, "JPEG", exif=tags)
    else:
        im.save(out, "JPEG")
    return out.getvalue()


def _look(**more):
    return {"thing": {"kind": "inkjet printer", "maker": "Canon", "model": "", "from": "picture", "picture": 1, "sure": "sure", "say": "An inkjet printer."}, "map": "inkjet-printer", "not_in_it": [], "mains_inside": "yes", "battery": "no",
            "parts": [{"id": "p1", "name": "roller", "does": "takes the sheet", "gives": ["paper feed"], "module": "paper_feed", "marking": "", "reads": "not", "picture": 1, "at": [0.1, 0.1, 0.2, 0.2], "sure": "sure"},
                      {"id": "p2", "name": "chip", "does": "", "gives": [], "module": None, "marking": "LM358DR", "reads": "whole", "picture": 1, "at": [0.5, 0.5, 0.1, 0.1], "sure": "likely"}],
            "labels": [], "joins": [], "damage": [], "closer": [], "symptom": {"dead": [{"module": "paper_feed", "words": "it does not take the paper"}], "works": [{"module": "carriage_axis", "words": "the head moves"}], "when": "not said", "since": ""}, **more}


def _causes():
    mend = {"do": "clean", "steps": ["Wipe the roller."], "opens": [], "power": "off", "danger": "none", "most_v": 0, "minutes": 10, "skill": "anyone", "buy": None}
    return {"faults": [{"id": "f1", "on": "paper_feed", "between": None, "what": "the pick-up roller is smooth", "way": "dirty or worn", "stops": [], "may": ["paper_feed"], "likely": "often", "why": "It turns and slips.", "shown": [], "page": None, "mend": mend},
                       {"id": "f2", "on": "paper_feed", "between": None, "what": "something is stuck in the feed", "way": "stuck", "stops": ["paper_feed"], "may": [], "likely": "sometimes", "why": "Paper stays behind.", "shown": [], "page": None, "mend": mend}],
            "steps": [{"id": "s1", "do": "listen", "at": {"module": "paper_feed", "contact": "the roller"}, "say": "Let it try to print and listen.", "power": "on", "opens": [], "danger": "none", "most_v": 0, "minutes": 2, "needs": [], "should": None,
                       "outcomes": [{"id": "a", "say": "The roller turns and slides over the sheet", "clears": ["f2"], "points": ["f1"]}, {"id": "b", "say": "It hums and nothing turns", "clears": ["f1"], "points": ["f2"]}]}],
            "whole": {"what": "used printer", "words": ["二手 印表機"]}}


def _new(pictures=1, words=WORDS, name="Canon iP3600", want="repair"):
    record = store.new(want, words, name)
    for _ in range(pictures):
        store.add_picture(record["id"], _jpeg())
    return record["id"]


def _reply(value):
    return f"Here it is.\n```json\n{json.dumps(value)}\n```"


# ------------------------------------------------------------------------------------------------------- the pictures stay

def test_a_picture_is_kept_without_its_place_and_its_phone_and_for_the_owner_alone():
    id_ = _new(0)
    store.add_picture(id_, _jpeg(exif=True))
    at = store.picture(id_, 1)
    with Image.open(at) as im:
        assert not dict(im.getexif())
    assert b"SecretPhone" not in at.read_bytes()
    assert stat.S_IMODE(at.stat().st_mode) == 0o600
    for f in store.folder(id_).rglob("*"):
        assert stat.S_IMODE(f.stat().st_mode) == (0o700 if f.is_dir() else 0o600), f
    assert stat.S_IMODE(store.root().stat().st_mode) == 0o700


def test_a_picture_is_turned_the_way_it_was_held():
    im, out = Image.new("RGB", (800, 600)), io.BytesIO()
    tags = Image.Exif()
    tags[0x0112] = 6
    im.save(out, "JPEG", exif=tags)
    id_ = _new(0)
    row = store.add_picture(id_, out.getvalue())
    assert (row["w"], row["h"]) == (600, 800)


@pytest.mark.parametrize("data, says", [(b"no picture at all", "cannot open"), (b"\x00\x00\x00\x18ftypheic" + b"\x00" * 40, "HEIC"), (b"", "cannot open"), (b"<svg onload='x'/>", "cannot open")])
def test_what_is_no_picture_is_refused_in_words(data, says):
    with pytest.raises(store.Refused, match=says):
        store.add_picture(_new(0), data)


def test_deleting_a_repair_takes_its_pictures_and_leaves_the_others(web):
    a, b = _new(2), _new(1)
    folder = store.folder(a)
    assert web.delete(f"/v1/repairs/{a}").json() == {"gone": a}
    assert not folder.exists() and store.picture(b, 1).is_file()
    assert web.get(f"/v1/repairs/{a}").status_code == 404
    assert web.get(f"/v1/repairs/{a}/pictures/1").status_code == 404


@pytest.mark.parametrize("bad", ["../../etc", "r-1", "r-20261226-000000-zzzzzz", ".."])
def test_an_id_that_is_none_leads_nowhere(bad):
    with pytest.raises(FileNotFoundError):
        store.folder(bad)


def test_files_keep_a_plain_name_and_only_text_is_taken():
    id_ = _new(0)
    assert store.add_file(id_, "../../x y.kicad_sch", b"(kicad_sch)")["name"] == "x_y.kicad_sch"
    for name, data in (("a.exe", b"x"), ("a.py", b"\xff\xfe\x00")):
        with pytest.raises(store.Refused):
            store.add_file(id_, name, data)


def test_pictures_go_to_the_agent_that_was_named_and_only_when_asked(web, monkeypatch):
    shown = {"one": [], "two": []}

    def plug(id__):
        class P(work_agents.Plug):
            id, label, can, goes_to = id__, id__, {"pictures": True}, "Somebody"

            def ready(self):
                return True, ""

            def think(self, text, files, model, stopped, web=False):
                shown[id__].append([f.name for f in files])
                return _reply(_look() if len(shown[id__]) == 1 else {"print1": {"text": "LM358DR", "reads": "whole"}} if len(shown[id__]) == 2 else _causes() if len(shown[id__]) == 3 else {"1": "cannot", "2": "cannot"})
        return P()
    monkeypatch.setattr(work_agents, "KNOWN", ())
    monkeypatch.setattr(work_agents, "_MADE", {k: plug(k) for k in shown})
    id_ = web.post("/v1/repairs", json={"want": "repair", "words": WORDS, "name": "Canon iP3600", "agent": "two"}).json()["id"]
    web.post(f"/v1/repairs/{id_}/pictures", content=_jpeg())
    assert shown == {"one": [], "two": []}
    assert web.post(f"/v1/repairs/{id_}/look", json={"agent": "nobody"}).status_code == 409
    web.post(f"/v1/repairs/{id_}/look", json={"agent": "two", "web": False})
    for _ in range(1200):
        got = web.get(f"/v1/repairs/{id_}").json()
        if not got["going"]:
            break
        time.sleep(0.05)
    assert got["work"]["failed"] is None and got["asked"]
    assert shown["one"] == [] and shown["two"] == [["picture1.jpg"], ["print1.jpg"], ["picture1.jpg"], []]
    assert {k: v["is"] for k, v in got["said"].items()} == {"paper_feed": "dead", "carriage_axis": "works"}
    assert got["find"]["next"]["id"] == "ask:s1"
    done = web.post(f"/v1/repairs/{id_}/answer", json={"step": "ask:s1", "outcome": "a"}).json()
    assert done["find"]["end"] == "found" and done["find"]["fault"]["id"] == "f1"
    undone = web.post(f"/v1/repairs/{id_}/back", json={"n": 0}).json()
    assert undone["find"]["next"]["id"] == "ask:s1" and undone["answered"] == []


# ----------------------------------------------------------------------------------------------------------------- the form

def test_an_answer_in_order_is_taken():
    assert pl.check(_look(), WORDS, [1]) == []


@pytest.mark.parametrize("change, says", [
    ({"map": "toaster"}, "map is"), ({"battery": "maybe"}, "battery"), ({"not_in_it": ["wings"]}, "not_in_it"),
    ({"damage": [{"what": "swollen", "on": "x", "danger": "none at all", "say": "x", "picture": 1, "at": [0, 0, 1, 1], "sure": "sure"}]}, "danger"),
    ({"symptom": {"dead": [{"module": "paper_feed", "words": "it burst into flames"}], "works": []}}, "not the person's words"),
    ({"symptom": {"dead": [{"module": "paper_feed", "words": "does not take the paper"}], "works": [{"module": "paper_feed", "words": "It switches on"}]}}, "works and that it does not"),
    ({"labels": [{"on": "case", "module": None, "says": "INPUT 100-240V", "v": 12, "a": None, "picture": 1, "at": [0, 0, 1, 1], "sure": "sure"}]}, "does not stand in what the label says"),
])
def test_what_does_not_hold_goes_back(change, says):
    assert any(says in w for w in pl.check(_look(**change), WORDS, [1])), pl.check(_look(**change), WORDS, [1])


def test_a_picture_or_a_place_that_is_not_there_goes_back():
    for key, value in (("picture", 7), ("at", [0.9, 0.9, 0.5, 0.5]), ("at", None), ("module", "wings"), ("sure", "very"), ("reads", "yes")):
        bad = _look()
        bad["parts"][0][key] = value
        assert pl.check(bad, WORDS, [1]), key


def test_a_wrong_answer_is_asked_for_again_and_then_given_up():
    id_ = _new()
    said = []

    def ask(text, files, web):
        said.append(text)
        return _reply(_look(map="toaster"))
    with pytest.raises(RuntimeError, match="cannot be used"):
        pl.look(id_, ask)
    assert len(said) == pl.ROUNDS + 1 and "map is 'toaster'" in said[1]


def test_the_json_is_found_in_whatever_stands_round_it():
    assert pl.answer_in('Sure! {"a": {"b": 1}} Hope it helps {x}') == {"a": {"b": 1}}
    assert pl.answer_in('```json\n{"a": 1}\n```\nand\n```json\n{"a": 2}\n```') == {"a": 2}
    with pytest.raises(ValueError):
        pl.answer_in("I cannot do that.")


# ------------------------------------------------------------------------------------------------------- the second reading

@pytest.mark.parametrize("a, b, how", [("LM358DR", "lm358 dr", "same"), ("LM358DR", "LM358", "one in the other"), ("LM358DR", "LM368DR", "differ"), ("LM3?8DR", "LM358DR", "same"), ("TPS54331", "", "differ")])
def test_two_readings_of_one_print(a, b, how):
    assert pl.alike(a, b) == how


def test_a_marking_that_two_readings_differ_on_is_a_doubt_and_a_closer_picture_is_asked_for():
    id_ = _new()
    replies = iter([_reply(_look()), _reply({"print1": {"text": "LM339DR", "reads": "whole"}})])
    asked = []

    def ask(text, files, web):
        asked.append(text)
        return next(replies)
    seen = pl.look(id_, ask)
    chip = seen["parts"][1]
    assert chip["read_twice"] == "differ" and chip["reads"] == "partly" and chip["sure"] == "guess" and "held" not in chip
    assert any("chip" in c["ask"] for c in seen["closer"])
    assert "LM358DR" not in asked[1]  # the second reader is not told the first reading


def test_when_nobody_read_it_twice_that_is_said():
    id_ = _new()

    def ask(text, files, web):
        if "cut out and made larger" in text:
            raise RuntimeError("no answer")
        return _reply(_look())
    assert pl.look(id_, ask)["parts"][1]["read_twice"] is None


def test_a_marking_hs_knows_is_no_proof_of_the_chip():
    known = pl.held("LM358DR")
    if known is None:
        pytest.skip("KiCad's libraries are not installed here")
    assert "no proof" in known["note"]
    assert pl.held("??358") is None and pl.held("QC PASS 08") is None


# -------------------------------------------------------------------------------------------------- what the thing is taken for

def test_the_persons_name_counts_more_than_the_picture_and_the_difference_is_said():
    record = {"name": "Xiaomi 11 Lite 5G", "kind": None}
    got = pl.known_as(record, _look())
    assert got["map"] == "phone-android-cracked" and "look like an inkjet printer" in got["doubt"]


def test_the_nearest_map_is_said_to_be_only_the_nearest():
    look = _look(map="cordless-drill-dead-battery")
    look["thing"].update(kind="other", maker="", model="")
    got = pl.known_as({"name": "Widget 3000", "kind": None}, look)
    assert got["map"] == "cordless-drill-dead-battery" and got["near"]
    assert not pl.known_as({"name": "Canon iP3600", "kind": None}, _look())["near"]


def test_a_part_the_map_does_not_have_stands_beside_it():
    look = _look()
    look["parts"].append({"id": "p9", "name": "cell", "does": "", "gives": ["battery"], "module": None, "marking": "", "reads": "not", "picture": 1, "at": [0, 0, 0.1, 0.1], "sure": "sure"})
    whole = pl.with_own_parts(splice_map.maps()["inkjet-printer"], look)
    assert whole["modules"][-1]["id"] == "p9" and "cells" in ff.closed(whole)["p9"]
    assert ff.find(whole, {"paper_feed": "dead"})["next"]["id"] == ff.GATE  # a cell that somebody saw is asked after first


def test_what_was_seen_without_a_map_can_be_searched_too():
    look = _look(map=None, joins=[{"from": "p1", "to": "p2", "carries": "power", "picture": 1, "sure": "sure"}])
    whole = pl.as_map(look)
    assert ff.graph(whole)["fed"] == {"p2": "p1"}


# --------------------------------------------------------------------------------------------- what an agent says can be wrong

PRINTER = "inkjet-printer"


def _checked(got, **more):
    return asks.check(got, splice_map.maps()[PRINTER], {"paper_feed"}, {"part:paper_feed"}, **more)


def test_faults_and_steps_in_order_are_taken():
    assert _checked(_causes()) == []


@pytest.mark.parametrize("change, says", [
    ({"danger": "mains"}, "not led to"), ({"opens": ["power_supply"]}, "not led to"), ({"power": "on", "opens": ["main_board"]}, "not led to"), ({"most_v": 325}, "not led to"), ({"most_v": None}, "most_v is missing"),
    ({"say": "Measure the mains side of the board."}, "its danger says 'none'"), ({"say": "It should be 42 V there."}, "stands in the words"), ({"at": {"module": "wings"}}, "does not exist"),
    ({"outcomes": [{"id": "a", "say": "x", "clears": ["f1", "f2"], "points": []}]}, "at least two outcomes"), ({"should": {"v": [5, 5]}, "do": "volts"}, "should needs"),
])
def test_a_step_that_breaks_a_rule_goes_back_and_is_never_used(change, says):
    got = _causes()
    got["steps"][0].update(change)
    wrong = _checked(got)
    assert any(says in w for w in wrong), wrong
    out, left = asks.usable(got, splice_map.maps()[PRINTER], {"paper_feed"}, {"part:paper_feed"})
    assert out["steps"] == [] and left


def test_a_fault_no_step_can_show_goes_back():
    got = _causes()
    got["steps"][0]["outcomes"][1]["points"] = []
    assert any("points at fault f2" in w for w in _checked(got))


def test_a_mend_hs_leads_nobody_to_becomes_a_workshops():
    got = _causes()
    got["faults"][0]["mend"].update(opens=["power_supply"], steps=["Open the supply."])
    assert any("its mend is not led to" in w for w in _checked(got))
    out, _ = asks.usable(got, splice_map.maps()[PRINTER], {"paper_feed"}, {"part:paper_feed"})
    assert out["faults"][0]["mend"]["skill"] == "workshop" and out["faults"][0]["mend"]["steps"] == []


def test_a_figure_stays_only_if_its_line_stands_on_the_page():
    step = {"id": "s", "say": "Measure", "do": "volts", "should": {"v": [3.3, 3.3], "url": "https://a.example/x", "quote": "the encoder reader is fed with 3.3 V from pin one", "model": "Epson C110"}}
    page = "Notes. The encoder reader is fed with 3.3 V from pin one of the plug."
    good = {"steps": [copy.deepcopy(step)], "faults": []}
    assert asks.prove(good, "Epson Stylus C110", lambda u: ("opens", page)) == [] and good["steps"][0]["should"]["own"]
    for text, change in ((page, {"v": [5, 5]}), ("Something else entirely stands here.", {}), (None, {})):
        bad = {"steps": [copy.deepcopy(step)], "faults": []}
        bad["steps"][0]["should"].update(change)
        assert asks.prove(bad, "Epson Stylus C110", lambda u, t=text: ("opens", t) if t else ("gone", "")) and bad["steps"][0]["should"] is None


def test_no_supply_is_looked_for_by_the_volts_of_another_model():
    def got():
        return {"faults": [{"on": "power_brick", "mend": {"buy": {"what": "12 V adapter", "words": ["12V 變壓器", "WRT54GC 變壓器"]}}}, {"on": "main_board", "mend": {"buy": {"what": "16 V part", "words": ["16V 電容"]}}}]}
    blind, own = got(), got()
    asks.no_guessed_volts(blind, ["power_brick"], [])
    assert blind["faults"][0]["mend"]["buy"] == {"what": "adapter", "words": ["WRT54GC 變壓器"]} and blind["faults"][1]["mend"]["buy"]["words"] == ["16V 電容"]
    asks.no_guessed_volts(own, ["power_brick"], [{"module": "power_brick", "v": 12}])
    assert own["faults"][0]["mend"]["buy"]["words"] == ["12V 變壓器", "WRT54GC 變壓器"]


def test_what_an_answer_rules_out_is_asked_a_second_time_without_the_first_opinion():
    got, _ = asks.usable(_causes(), splice_map.maps()[PRINTER], {"paper_feed"}, set())
    told = []

    def ask(text, files, web):
        told.append(text)
        return _reply({"1": "cannot", "2": "perhaps"})
    assert asks.doubt(got, "x", {"f1": "smooth roller", "f2": "something stuck"}, ask) == 1
    first, second = got["steps"][0]["outcomes"]
    assert first["clears"] == ["f2"] and second["clears"] == [] and second["less"] == ["f1"]
    assert "smooth roller" in told[0] and "clears" not in told[0]


def test_when_nobody_looks_twice_nothing_is_ruled_out_by_a_word():
    def silent(*_):
        raise RuntimeError("no answer")
    got, _ = asks.usable(_causes(), splice_map.maps()[PRINTER], {"paper_feed"}, set())
    asks.doubt(got, "x", {}, silent)
    assert all(not o["clears"] and o["less"] for s in got["steps"] for o in s["outcomes"])


def test_a_step_that_mends_must_say_what_it_mended():
    got = _causes()
    got["steps"][0]["outcomes"][0].update(works_again=True, points=[], clears=["f2"])
    assert any("must name what this step mended" in w for w in _checked(got))


def test_without_the_web_no_figure_is_believed():
    got = _causes()
    got["steps"][0].update(do="volts", power="on", should={"v": [5, 5], "url": "https://a.example/x", "quote": "it gives five volts here 5 V", "model": "general"})
    for o, when in zip(got["steps"][0]["outcomes"], ("good", "none")):
        o["when"] = when
    record = store.load(_new())
    whole = splice_map.maps()[PRINTER]
    out = asks.causes(record, whole, {"name": "x", "said": {"paper_feed": "dead"}, "faults": [], "steps": [], "look": {}}, [], lambda *a: _reply(got), web=False)
    assert out["steps"][0]["should"] is None


def test_a_swollen_battery_in_a_picture_stops_everything_before_anybody_is_asked_for_steps(web):
    look = _look(map="phone-android-cracked", battery="yes", damage=[{"what": "swollen", "on": "back", "module": "battery", "danger": "swollen battery", "say": "The back bulges.", "picture": 1, "at": [0, 0, 1, 1], "sure": "guess"}],
                 symptom={"dead": [], "works": [], "when": "not said", "since": ""})
    look["thing"]["kind"] = "phone"
    look["parts"] = []
    id_ = _new(words="It does not charge.", name="Xiaomi 11 Lite 5G")
    got = web.put(f"/v1/repairs/{id_}/look", json=look).json()
    assert got["find"]["end"] == "stop" and got["find"]["next"] is None
    photo_api.work_out(id_, lambda *a: pytest.fail("nobody is asked"), False, lambda _: None)
    on = web.post(f"/v1/repairs/{id_}/answer", json={"settled": "swollen battery"}).json()
    assert on["find"]["end"] == "nothing"


def test_further_steps_are_added_and_the_answers_stay():
    id_ = _new()
    with store.change(id_) as r:
        r["look"] = pl.finish(pl.tidy(_look()))
    photo_api.work_out(id_, lambda *a: _reply(_causes()), False, lambda _: None)
    with store.change(id_) as r:
        r["answers"] = [{"step": "ask:s1", "outcome": None}]
    more = _causes()
    more["faults"] = []
    more["steps"][0].update(id="s1", say="Turn the roller by hand.")
    told = []

    def ask(text, files, web):
        told.append(text)
        return _reply(more)
    photo_api.work_out(id_, ask, False, lambda _: None, more=True)
    record = store.load(id_)
    assert len(record["causes"]["steps"]) == 2 and len({s["id"] for s in record["causes"]["steps"]}) == 2
    assert record["answers"] == [{"step": "ask:s1", "outcome": None}] and "SECOND TIME" in told[0]
    assert photo_api.view(record)["find"]["next"]["say"] == "Turn the roller by hand."


# ------------------------------------------------------------------------------------------------------------------ the cost

def _shop(prices):
    return lambda shop, words, most: [{"state": "product", "name": name, "ntd": [p, p], "url": f"https://x/{words}/{p}"} for name, p in prices.get(words, [])]


def _mend(**more):
    return {"id": "f", "mend": {"minutes": 20, "skill": "screwdriver", "danger": "none", "buy": {"what": "roller", "words": ["roller"]}, **more}}


@pytest.mark.parametrize("part, whole, worth", [(200, 2000, "yes"), (700, 1000, "hardly"), (900, 600, "no"), (None, 600, "not known"), (200, None, "not known")])
def test_whether_mending_is_worth_it_needs_offers_on_both_sides(part, whole, worth):
    shop = _shop({"roller": [("Roller for L3110", part)] if part else [], "used": [("Epson L3110 used", whole)] if whole else []})
    got = find_fault_cost.of(_mend(), {"words": ["used"]}, "Epson L3110", shop)
    assert got["worth"] == worth, got


def test_what_a_shops_search_throws_in_is_neither_counted_nor_shown():
    """Asked for a used Galaxy S5 on 26 December 2026 a shop answered with folding phones for NT$7,417, and HS called a repair worth it by them."""
    shop = _shop({"roller": [("A82 5G 尾插", 400), ("三星S4 S5 G900 尾插排線", 200)], "used": [("二手 Galaxy S22 Ultra", 14895), ("Galaxy Z Flip3 5G", 7417), ("適用 Galaxy S5 保護殼", 90)]})
    got = find_fault_cost.of(_mend(), {"words": ["used"]}, "Samsung Galaxy S5", shop)
    assert [o["ntd"][0] for o in got["part"]] == [200.0] and got["whole"] == [] and got["worth"] == "not known"


def test_the_numbers_that_say_which_model_it_is():
    assert find_fault_cost.codes("Acer Aspire E5-521 15.6吋 8GB 5G") == ["E5-521"]
    assert find_fault_cost.codes("18650 3.6V 2 cells") == ["18650"]
    assert find_fault_cost.for_model("三星 Galaxy S5 尾插", "Samsung Galaxy S5") and not find_fault_cost.for_model("適用vivoS1 S5尾插", "Samsung Galaxy S5")
    assert find_fault_cost.names_one("ACER E5 521G", ["E5-521G"]) and not find_fault_cost.names_one("Galaxy S50", ["S5"]) and not find_fault_cost.names_one("E1-521", ["E5-521"])


def test_where_a_workshop_takes_over_its_work_is_not_in_the_sum():
    shop = _shop({"roller": [("board L3110", 500)], "used": [("Epson L3110", 3000)]})
    got = find_fault_cost.of(_mend(skill="workshop"), {"words": ["used"]}, "Epson L3110", shop)
    assert got["worth"] == "not known" and "ask what it takes" in got["says"]


def test_no_battery_cell_is_offered():
    shop = _shop({"roller": [("18650 7.4V pack for L3110", 130)]})
    got = find_fault_cost.of(_mend(skill="workshop", danger="battery cell"), {}, "Epson L3110", shop)
    assert got["part"] == [] and got["part_ntd"] is None


def test_what_needs_no_part_is_worth_it_and_a_shop_that_is_down_is_said():
    assert find_fault_cost.of(_mend(buy=None), {}, "", _shop({}))["worth"] == "yes"

    def down(*_):
        raise OSError
    assert "did not answer" in find_fault_cost.of(_mend(), {}, "Epson L3110", down)["says"]


def test_a_file_comes_with_its_name_in_a_header_and_not_in_the_address(web):
    id_ = _new(0)
    got = web.post(f"/v1/repairs/{id_}/files", content=b"void loop() {}", headers={"x-file-name": "my%20lamp.ino"})
    assert got.status_code == 200 and got.json()["files"][0]["name"] == "my_lamp.ino" and got.json()["circuits"] == []


def test_a_circuit_file_is_read_and_one_that_cannot_be_is_told_without_its_folder(web, monkeypatch):
    from hardware_splicer import kicad_design_review as review

    monkeypatch.setattr(review, "review_schematic", lambda p: {"components": 9, "nets": 4, "findings": [{"severity": "info", "message": "x"}, {"severity": "warning", "message": "No decoupling"}, {"severity": "error", "message": "VCC is shorted", "refs": ["U1"]}]})
    id_ = _new(0)
    row = web.post(f"/v1/repairs/{id_}/files", content=b"(kicad_sch)", headers={"x-file-name": "a.kicad_sch"}).json()["circuits"][0]
    assert row["parts"] == 9 and [f["severity"] for f in row["findings"]] == ["error", "warning"]

    def broken(p):
        raise review.KicadReviewError(f"cannot open {p}")
    monkeypatch.setattr(review, "review_schematic", broken)
    row = web.post(f"/v1/repairs/{id_}/files", content=b"(kicad_sch)", headers={"x-file-name": "a.kicad_sch"}).json()["circuits"]
    assert len(row) == 1 and row[0]["failed"] and "repairs" not in row[0]["failed"]


@pytest.mark.parametrize("wall, shut", [("yes", True), ("not known", True), ("no", False)])
def test_a_supply_seen_in_a_picture_stays_shut_unless_somebody_says_the_wall_does_not_reach_it(wall, shut):
    look = _look()
    look["parts"].append({"id": "p9", "name": "small board", "does": "", "gives": ["power supply"], "wall": wall, "module": None, "marking": "", "reads": "not", "picture": 1, "at": [0, 0, 0.1, 0.1], "sure": "sure"})
    assert pl.check(look, WORDS, [1]) == []
    assert ("p9" in ff.closed(pl.with_own_parts(splice_map.maps()["wifi-router"], pl.tidy(look)))) is shut
    del look["parts"][-1]["wall"]
    assert "p9" in ff.closed(pl.with_own_parts(splice_map.maps()["wifi-router"], pl.tidy(look)))


def test_wires_and_shells_seen_in_a_picture_are_no_parts_to_search():
    look = _look()
    look["parts"].append({"id": "p9", "name": "wires", "does": "", "gives": ["wires and connectors"], "wall": "no", "module": None, "marking": "", "reads": "not", "picture": 1, "at": [0, 0, 0.1, 0.1], "sure": "sure"})
    assert pl.with_own_parts(splice_map.maps()[PRINTER], look) == splice_map.maps()[PRINTER]


def test_a_supply_seen_beside_the_thing_does_not_put_the_mains_into_it():
    look = _look(mains_inside="no")
    look["parts"].append({"id": "p9", "name": "adapter", "does": "", "gives": ["power supply"], "wall": "yes", "module": None, "marking": "", "reads": "not", "picture": 1, "at": [0, 0, 0.1, 0.1], "sure": "sure"})
    whole = pl.with_own_parts(splice_map.maps()["wifi-router"], look)
    assert "p9" in ff.closed(whole) and not ff.mains_inside(whole, "no") and ff.mains_inside(whole, "not known") and ff.mains_inside(splice_map.maps()[PRINTER], "no")


def test_nobody_is_asked_to_open_a_thing_with_the_mains_in_it_for_a_picture():
    """On 26 December 2026 the agent asked for a photograph of the mains board of a mesh router that plugs straight into the wall."""
    ask = {"picture": 1, "at": [0, 0, 1, 1], "ask": "Unplug it, open the case and photograph the supply board.", "opens": True}
    assert any("mains in it" in w for w in pl.check(_look(closer=[ask]), WORDS, [1]))
    assert any("opens is false" in w for w in pl.check(_look(closer=[{**ask, "opens": False}]), WORDS, [1]))
    assert pl.check(_look(closer=[ask], mains_inside="no"), WORDS, [1]) == []
    assert pl.finish(pl.tidy(_look(closer=[ask])))["closer"] == []


def test_what_it_does_that_it_should_not_is_read_and_can_be_changed(web):
    words = "The unit whines loudly. It switches on and the head moves."
    look = _look(symptom={"dead": [], "works": [], "strange": [{"what": "noise", "words": "whines loudly"}], "when": "not said", "since": ""})
    assert pl.check(look, words, [1]) == [] and any("not the person's words" in w for w in pl.check(look, WORDS, [1]))
    id_ = _new(words=words)
    got = web.put(f"/v1/repairs/{id_}/look", json=look).json()
    assert [s["what"] for s in got["strange"] if s["on"]] == ["noise"]
    got = web.post(f"/v1/repairs/{id_}/said", json={"strange": "smoke or sparks", "on": True}).json()
    assert got["find"]["end"] == "stop"
    got = web.post(f"/v1/repairs/{id_}/said", json={"strange": "smoke or sparks", "on": False}).json()
    assert got["find"]["end"] == "nothing"


def test_damage_that_is_said_to_show_everything_shows_nothing():
    got = _causes()
    got["faults"].append({**got["faults"][0], "id": "f3"})
    for f in got["faults"]:
        f["shown"] = [1]
    out, _ = asks.usable(got, splice_map.maps()[PRINTER], {"paper_feed"}, set(), damage=1)
    assert all(f["shown"] == [] for f in out["faults"])


def test_an_agent_that_points_only_at_the_part_itself_is_asked_to_name_its_own_fault():
    got = _causes()
    got["steps"][0]["outcomes"][0]["points"] = ["part:paper_feed"]
    assert any("name which of your own faults f1, f2" in w for w in _checked(got))


@pytest.mark.parametrize("row, says", [({"says": "x", "rests_on": "picture", "picture": 9}, "give its number"), ({"says": "x", "rests_on": "map", "module": "wings"}, "id of the module"), ({"says": "x", "rests_on": "my feeling"}, "rests_on"), ({"says": "", "rests_on": "usual"}, "says")])
def test_every_sentence_of_an_explanation_says_what_it_rests_on(row, says):
    assert any(says in w for w in pl.check(_look(answer=[row]), WORDS, [1]))
    assert pl.check(_look(answer=[{"says": "x", "rests_on": "usual"}, {"says": "x", "rests_on": "map", "module": "paper_feed"}, {"says": "x", "rests_on": "picture", "picture": 1}]), WORDS, [1]) == []


def test_what_could_be_followed_in_the_pictures_is_shown_with_the_names_of_the_parts():
    look = pl.tidy(_look(joins=[{"from": "p1", "to": "p2", "carries": "power", "picture": 1, "sure": "likely"}]))
    assert photo_api.seen_joins(look) == [{"from": "roller", "to": "chip", "what": "power", "picture": 1, "sure": "likely"}]


def test_every_part_that_is_at_fault_is_left_out_of_what_is_built_from_the_thing():
    """The words HS makes are held to the reader of a new project: whatever the map calls the part, it is not offered there."""
    from hardware_splicer import splice_facts

    missed = []
    for id_, m in splice_map.maps().items():
        record = {"want": "repair", "words": "PRIVATE WORDS", "said": {}, "answers": [], "look": None}
        for part in m["modules"]:
            got = photo_api.onward(record, m, {"name": "Thing", "printed": "", "say": "a thing", "kind": None, "map": id_}, {"end": "found", "fault": {"on": part["id"], "between": None}})
            assert got["out"] == [part["id"]] and "PRIVATE" not in str(got)
            if splice_facts.left_out(m, None, "", got["condition"]) != [part["id"]]:
                missed.append((id_, part["id"], got["condition"]))
    assert not missed, missed


def test_what_goes_along_holds_no_picture_and_none_of_the_persons_words():
    id_ = _new()
    with store.change(id_) as r:
        r["look"] = pl.finish(pl.tidy(_look()))
        r["causes"] = {**_causes(), "for": PRINTER, "left_out": []}
        for f in r["causes"]["faults"]:
            f["by"] = "agent"
    under_way = photo_api.view(store.load(id_))
    assert under_way["onward"] is None
    with store.change(id_) as r:
        r["answers"] = [{"fault": "f1", "helped": True}]
    assert photo_api.view(store.load(id_))["onward"]["condition"] == "It was mended. Seen working: print-head carriage."
    with store.change(id_) as r:
        r["causes"], r["answers"] = None, []
    got = photo_api.view(store.load(id_))["onward"]
    assert got["kind"] == "inkjet printer" and got["condition"].startswith("Without its paper feed, which does not work.") and WORDS not in str(got) and "picture" not in str(got)
    from hardware_splicer import splice_facts
    assert splice_facts.left_out(splice_map.maps()[PRINTER], "inkjet printer", "", got["condition"]) == ["paper_feed"]  # and the new project leaves the same part out


def test_the_question_says_which_way_a_join_goes():
    asked = pl.question(store.load(_new()), ["picture1.jpg"], [])
    assert '"from" is what gives' in asked and "NEVER complete a number" in asked and "Never ask that anything be opened" in asked


# ---------------------------------------------------------------------------------------------------- what a stranger tripped on

def _plugged(monkeypatch, *replies):
    given = []

    class P(work_agents.Plug):
        id, label, can, goes_to = "one", "One", {"pictures": True}, "Somebody"

        def ready(self):
            return True, ""

        def think(self, text, files, model, stopped, web=False):
            given.append([f.name for f in files])
            return replies[min(len(given), len(replies)) - 1]
    monkeypatch.setattr(work_agents, "KNOWN", ())
    monkeypatch.setattr(work_agents, "_MADE", {"one": P()})
    return given


def _rested(web, id_):
    for _ in range(1200):
        got = web.get(f"/v1/repairs/{id_}").json()
        if not got["going"]:
            return got
        time.sleep(0.05)
    raise AssertionError("it never ended")


def test_who_chose_nobody_is_asked_before_anything_goes_to_an_agent(web, monkeypatch):
    given = _plugged(monkeypatch, _reply(_look(parts=[])), _reply(_causes()), _reply({"1": "cannot", "2": "cannot"}))
    id_ = web.post("/v1/repairs", json={"want": "repair", "words": WORDS, "name": "Canon iP3600", "agent": ""}).json()["id"]
    web.post(f"/v1/repairs/{id_}/pictures", content=_jpeg())
    for how in ({}, {"again": True}, {"more": True}):
        no = web.post(f"/v1/repairs/{id_}/look", json={"agent": "one", "web": False, **how})
        assert no.status_code == 403 and "let this one see it" in no.json()["detail"]
    assert given == [] and web.get(f"/v1/repairs/{id_}").json()["let"] == ""
    assert web.post(f"/v1/repairs/{id_}/look", json={"agent": "one", "web": False, "may": True}).status_code == 200
    assert _rested(web, id_)["let"] == "one" and given
    assert web.post(f"/v1/repairs/{id_}/look", json={"agent": "one", "web": False, "again": True}).status_code == 200  # said once
    _rested(web, id_)


def test_a_photograph_that_is_taken_away_is_not_sent_when_the_agent_is_asked_once_more(web, monkeypatch):
    given = _plugged(monkeypatch, "no form at all")
    id_ = web.post("/v1/repairs", json={"want": "understand", "name": "Canon iP3600", "agent": "one"}).json()["id"]
    web.post(f"/v1/repairs/{id_}/pictures", content=_jpeg())
    think = type(work_agents._MADE["one"]).think
    monkeypatch.setattr(type(work_agents._MADE["one"]), "think", lambda *a, **k: (web.delete(f"/v1/repairs/{id_}/pictures/1"), think(*a, **k))[1])
    web.post(f"/v1/repairs/{id_}/look", json={"agent": "one", "web": False})
    assert _rested(web, id_)["work"]["failed"].startswith("You took a photograph away") and len(given) == 1


def test_words_alone_are_read_and_lead_to_a_step(web, monkeypatch):
    look = _look(parts=[])
    look["thing"]["picture"] = None
    given = _plugged(monkeypatch, _reply(look), _reply(_causes()), _reply({"1": "cannot", "2": "cannot"}))
    id_ = web.post("/v1/repairs", json={"want": "repair", "words": WORDS, "name": "Canon iP3600", "agent": "one"}).json()["id"]
    web.post(f"/v1/repairs/{id_}/look", json={"agent": "one", "web": False})
    got = _rested(web, id_)
    assert got["work"]["failed"] is None and given == [[], [], []]
    assert got["said"]["carriage_axis"]["is"] == "works" and got["find"]["next"]["id"] == "ask:s1"
    empty = web.post("/v1/repairs", json={"want": "repair", "words": "", "name": "", "agent": "one"}).json()["id"]
    web.post(f"/v1/repairs/{empty}/look", json={"agent": "one"})
    assert "nothing was said" in _rested(web, empty)["work"]["failed"]


def test_what_the_words_answer_already_is_not_asked(web, monkeypatch):
    words = f"{WORDS} It hums and nothing turns."
    causes = {**_causes(), "known": [{"step": "s1", "outcome": "b", "words": "It hums and nothing turns"}, {"step": "s1", "outcome": "a", "words": "I made this up"}]}
    _plugged(monkeypatch, _reply(_look(parts=[])), _reply(causes), _reply({"1": "cannot", "2": "cannot"}))
    id_ = web.post("/v1/repairs", json={"want": "repair", "words": words, "name": "Canon iP3600", "agent": "one"}).json()["id"]
    web.post(f"/v1/repairs/{id_}/pictures", content=_jpeg())
    web.post(f"/v1/repairs/{id_}/look", json={"agent": "one", "web": False})
    got = _rested(web, id_)
    assert [a["outcome"] for a in got["answered"]] == ["b"] and "You wrote it already" in got["answered"][0]["means"]
    assert (got["find"]["next"] or {}).get("id") != "ask:s1" and got["find"]["fault"]["id"] == "f2"
    assert web.post(f"/v1/repairs/{id_}/back", json={"n": 0}).json()["find"]["next"]["id"] == "ask:s1"


def test_a_part_that_moves_by_the_persons_words_is_told_as_running():
    words = "The rollers turn but the paper stays."
    look = _look(symptom={"dead": [{"module": "paper_feed", "words": "the paper stays"}], "works": [], "runs": [{"module": "paper_feed", "words": "The rollers turn"}], "when": "not said", "since": ""})
    assert pl.check(look, words, [1]) == []
    assert any("symptom.runs" in w for w in pl.check(look, WORDS, [1]))
    record = {**store.load(_new(words=words)), "look": pl.tidy(look)}
    whole, known = photo_api.whole_of(record)
    assert photo_api.said_of(record, whole)["paper_feed"]["runs"] == "The rollers turn"
    assert "part:main_board" not in {r["id"] for r in photo_api.search(record, whole, known)["left"]}


COST = {"worth": "yes", "part_ntd": 242, "whole_ntd": 1500, "seen_on": "2026-12-26", "whole": [{"name": "Epson L3110", "ntd": [1500.0, 1500.0], "url": "https://shop.example/item?1"}], "says": "PRIVATE"}


def test_what_mending_costs_goes_along_as_figures_and_in_hs_own_words():
    got = find_fault_cost.carried(COST)
    assert got["says"] == "Mending it costs about NT$242; a used one that works sells for about NT$1,500, so mending it is worth it." and (got["mend_ntd"], got["used_ntd"]) == (242.0, 1500.0)
    assert find_fault_cost.carried(got) == got  # it comes back from the browser the same
    assert find_fault_cost.brings(got)["ntd"] == 1258
    assert "workshop's work not counted" in find_fault_cost.carried({**COST, "shop": True, "worth": "not known"})["says"] and find_fault_cost.brings({**COST, "shop": True}) is None
    for bad in (None, "x", {}, {**COST, "part_ntd": "242"}, {**COST, "part_ntd": -1}, {**COST, "worth": "buy now!"}, {**COST, "seen_on": "today"}):
        assert find_fault_cost.carried(bad) is None
    assert find_fault_cost.carried({**COST, "whole": [{"name": "x", "ntd": 5, "url": "javascript:alert(1)"}]})["used"] == []


def test_a_new_project_keeps_it_with_the_thing_and_worth_reckons_with_it():
    from hardware_splicer import builds, worth_case

    have = builds._have([{"name": "Epson L3110", "kind": "inkjet printer", "condition": "Without its paper feed.", "mending": {**COST, "says": "anything the browser says"}}, {"name": "Lamp", "mending": {"worth": "yes"}}])
    assert have[0]["mending"]["says"].startswith("Mending it costs about NT$242") and "mending" not in have[1]
    told = worth_case.of_wish("a camera slide", have)
    assert told["own"][0]["ntd"] == 1258 and "NT$1,500" in told["says"]
    listed = worth_case._things([{"own": True, "thing": "own-1"}], have)[0]["listed"]
    assert listed["ntd"] == 1258 and listed["on"] == "2026-12-26"


def test_the_way_on_carries_the_figures_of_the_fault_that_was_found():
    record = {"want": "repair", "words": "PRIVATE", "said": {}, "answers": [], "look": None, "cost": {"f1": COST, "f2": {**COST, "part_ntd": 9}}}
    got = photo_api.onward(record, splice_map.maps()[PRINTER], {"name": "Epson L3110", "printed": "", "say": "", "kind": "inkjet printer", "map": PRINTER}, {"end": "found", "fault": {"id": "f1", "on": "paper_feed", "between": None}})
    assert got["mending"]["mend_ntd"] == 242.0 and "PRIVATE" not in str(got)
    assert got["condition"] == "Without its paper feed, which is at fault."


def test_why_it_ended_is_written_before_it_counts_as_ended(monkeypatch):
    """A page that asked in between saw "not going, nothing failed", stopped asking and never told the reason."""
    id_, seen, real = _new(), [], store.change

    @contextlib.contextmanager
    def watched(repair):
        with real(repair) as record:
            yield record
        if (record.get("work") or {}).get("failed"):
            seen.append(store.going(repair))
    monkeypatch.setattr(store, "change", watched)

    def work(doing, stopped):
        raise RuntimeError("no luck")
    store.begin(id_, work)
    for _ in range(200):
        if not store.going(id_):
            break
        time.sleep(0.02)
    assert seen == [True] and store.load(id_)["work"]["failed"] == "no luck"


# ------------------------------------------------------------------------------------------------------- let go on the page

BOARD = '(kicad_pcb (version 20240108) (generator "pcbnew") (net 0 "") (net 1 "GND"))\n'


def _open(web, name, data, title="", kind="application/octet-stream"):
    return web.post("/v1/repairs/open", content=data, headers={"x-file-name": name, "x-title": title, "content-type": kind})


def test_a_file_that_is_here_already_opens_the_thing_it_has(web):
    first = _open(web, "hub.kicad_pcb", BOARD.encode(), "hub").json()
    assert first["board"] and first["name"] == "hub" and first["let"] is None  # nobody was asked who may see it, so nobody was chosen
    assert _open(web, "new-hub.kicad_pcb", BOARD.encode(), "new hub").json()["id"] == first["id"]  # by what is in it, not by its name
    changed = _open(web, "hub.kicad_pcb", BOARD.replace("GND", "VIN").encode(), "hub").json()
    assert changed["id"] != first["id"] and len(web.get("/v1/repairs").json()["repairs"]) == 2
    photo = _open(web, "a.jpg", _jpeg(exif=True), kind="image/jpeg").json()
    assert not photo["board"] and _open(web, "b.jpg", _jpeg(exif=True), kind="image/jpeg").json()["id"] == photo["id"]


@pytest.mark.parametrize("more", [lambda web, r: web.post(f"/v1/repairs/{r}/words", json={"words": "Where does the power come in?"}), lambda web, r: web.post(f"/v1/repairs/{r}/pictures", content=_jpeg())])
def test_a_thing_somebody_added_to_is_not_taken_for_the_file(web, more):
    first = _open(web, "hub.kicad_pcb", BOARD.encode(), "hub").json()["id"]
    assert more(web, first).status_code == 200
    assert _open(web, "hub.kicad_pcb", BOARD.encode(), "hub").json()["id"] != first


def test_a_file_hs_does_not_take_leaves_nothing_behind(web):
    for name, data in (("a.jpg", b"not a picture"), ("hub.kicad_pcb", b"\xff\xfe\x00bad")):
        assert _open(web, name, data).status_code == 422
    assert web.get("/v1/repairs").json()["repairs"] == []


def test_the_words_say_what_it_is_until_somebody_names_it(web):
    def begun(words):
        return web.post("/v1/repairs", json={"want": "repair", "words": words}).json()
    phone = begun("The phone does not charge any more.")
    assert phone["known"]["kind"] == "phone" and phone["inside"] and phone["which"] == []
    assert next(r for r in web.get("/v1/repairs").json()["repairs"] if r["id"] == phone["id"])["say"] == phone["known"]["say"]
    asked = begun("The router does not light up any more.")
    assert not asked["inside"] and "wifi router" in [w["kind"] for w in asked["which"]]
    assert web.post(f"/v1/repairs/{asked['id']}/words", json={"kind": "wifi router"}).json()["inside"]
    named = web.post(f"/v1/repairs/{phone['id']}/words", json={"name": "Epson L3110"}).json()
    assert named["known"]["kind"] == "inkjet printer"  # the name counts before what HS read in the words


def test_a_board_check_names_what_is_wrong_for_anybody_and_only_counts_what_is_a_makers_own_rule(web, monkeypatch):
    from hardware_splicer.pcb import kicad_cli_drc

    item = lambda text: {"description": text}  # noqa: E731
    runs = []

    def drc(path, **_):
        runs.append(path)
        return {"skipped": False, "report_errors": 3, "kicad_version": "9.0.2", "unconnected_items": [{"type": "unconnected_items", "items": [item("PTH pad S1 [Net-(C3-Pad1)] of J15"), item("Track [Net-(C3-Pad1)] on F.Cu, length 4.0000 mm")]}],
                "violations": [{"type": "shorting_items", "items": [item("Pad 1 [/IN/VIN] of J16 on F.Cu"), item("Track [GND] on F.Cu, length 0.3 mm")]}] * 2 + [{"type": "clearance", "items": []}] * 7 + [{"type": "silk_overlap", "items": []}]}
    monkeypatch.setattr(kicad_cli_drc, "run_kicad_cli_drc", drc)
    repair = _open(web, "hub.kicad_pcb", BOARD.encode(), "hub").json()["id"]
    got = web.get(f"/v1/repairs/{repair}/boards/check", params={"name": "hub.kicad_pcb"}).json()
    assert [f["says"] for f in got["found"]] == ["Pin 1 of J16 (VIN) and a track (GND) touch each other.", "Pin S1 of J15 (wire at C3) and a track (wire at C3) are not joined, and should be."]
    assert got["close"] == 7 and got["found"][0]["refs"] == ["J16"]
    web.get(f"/v1/repairs/{repair}/boards/check", params={"name": "hub.kicad_pcb"})
    assert len(runs) == 1  # the same file is checked once
    monkeypatch.setattr(kicad_cli_drc, "run_kicad_cli_drc", lambda *a, **k: {"skipped": True})
    other = _open(web, "x.kicad_pcb", BOARD.replace("GND", "V").encode()).json()["id"]
    assert web.get(f"/v1/repairs/{other}/boards/check", params={"name": "x.kicad_pcb"}).json()["failed"]


# ----------------------------------------------------------------------------------------------- boards that are not friendly

def _board(pads=2, nets=2):
    rows = "".join(f'(pad "{i}" smd rect (at {i % 100} {i // 100}) (size 1 1) (layers "F.Cu") (net {i % nets + 1} "N{i % nets}"))' for i in range(pads))
    return f'(kicad_pcb (version 20240108) (generator "pcbnew") {"".join(f"""(net {i + 1} "N{i}")""" for i in range(nets))}(footprint "L:B" (layer "F.Cu") (at 0 0) (property "Reference" "U1" (at 0 0)) (property "Value" "BIG" (at 0 0)) {rows}))'.encode()


def test_a_part_with_thousands_of_pads_is_read_in_a_moment():
    from hardware_splicer import circuit_explain

    nodes = [{"ref": "U1", "pin": str(i), "function": "", "type": ""} for i in range(1200)]
    model = {"components": {"U1": {"value": "BIG", "lib": "L", "part": "B", "description": "", "footprint": "", "fields": {}}}, "nets": {"N0": nodes}}
    began = time.process_time()
    assert len(circuit_explain.explain(model)["nets"][0]["ends"]) == 1200
    assert time.process_time() - began < 8  # it was more than a minute


def test_a_board_that_is_read_without_end_is_given_up_and_not_begun_again(web, monkeypatch):
    began = []
    real = photo_circuit._command
    monkeypatch.setattr(photo_circuit, "_command", lambda *a: (began.append(a), [sys.executable, "-c", "import time; time.sleep(60)"])[1])
    monkeypatch.setattr(photo_circuit, "LIMIT_S", 0.5)
    id_ = _open(web, "hub.kicad_pcb", _board()).json()["id"]
    at = time.monotonic()
    with ThreadPoolExecutor(6) as pool:
        got = list(pool.map(lambda _: web.get(f"/v1/repairs/{id_}/boards").json()["circuits"], range(6)))
    assert time.monotonic() - at < 20 and len(began) == 1
    assert all("longer than" in g[0]["failed"] for g in got)
    assert web.get(f"/v1/repairs/{id_}/boards/page", params={"name": "hub.kicad_pcb"}).status_code == 502  # nor read once more for the page
    monkeypatch.setattr(photo_circuit, "_command", real)
    monkeypatch.setattr(photo_circuit, "LIMIT_S", 60)
    other = _open(web, "small.kicad_pcb", _board(3)).json()["id"]
    assert web.get(f"/v1/repairs/{other}/boards").json()["circuits"][0]["parts"][0]["ref"] == "U1"


def test_a_part_with_more_pads_than_any_part_has_is_refused_at_once(web, monkeypatch):
    monkeypatch.setattr(photo_circuit, "_command", lambda *_: pytest.fail("it was read"))
    id_ = _open(web, "hub.kicad_pcb", _board(photo_circuit.MOST_PADS + 1, 1)).json()["id"]
    assert "pads" in web.get(f"/v1/repairs/{id_}/boards").json()["circuits"][0]["failed"]


def _drc(monkeypatch, run):
    from hardware_splicer.pcb import kicad_cli_drc

    monkeypatch.setattr(kicad_cli_drc, "run_kicad_cli_drc", run)


NOTHING = {"skipped": False, "report_errors": 0, "kicad_version": "9", "unconnected_items": [], "violations": []}


def test_a_board_is_checked_once_however_often_it_is_asked_for(web, monkeypatch):
    runs = []
    _drc(monkeypatch, lambda *a, **k: (runs.append(1), time.sleep(0.3), NOTHING)[2])
    id_ = _open(web, "hub.kicad_pcb", _board()).json()["id"]
    with ThreadPoolExecutor(6) as pool:
        assert {r.status_code for r in pool.map(lambda _: web.get(f"/v1/repairs/{id_}/boards/check", params={"name": "hub.kicad_pcb"}), range(6))} == {200}
    assert len(runs) == 1


def test_a_thing_that_is_deleted_while_its_board_is_worked_on_stays_deleted(web, monkeypatch):
    from hardware_splicer import model3d, part_shapes

    monkeypatch.setattr(part_shapes, "_fetch", lambda *_: False)
    here = {}

    def gone(answer):
        assert web.delete(f"/v1/repairs/{here['id']}").status_code == 200
        return answer
    monkeypatch.setattr(model3d, "generate_glb", lambda *a, **k: gone(b"glTF"))
    _drc(monkeypatch, lambda *a, **k: gone(NOTHING))
    real = photo_circuit._command
    monkeypatch.setattr(photo_circuit, "_command", lambda *a: gone(real(*a)))
    for what in ("/boards/model?name=hub.kicad_pcb", "/boards/check?name=hub.kicad_pcb", "/boards"):
        here["id"] = _open(web, "hub.kicad_pcb", _board()).json()["id"]
        assert web.get(f"/v1/repairs/{here['id']}{what}").status_code in (404, 502)
        assert list(store.root().iterdir()) == [], what


def test_copper_areas_that_were_not_filled_are_said_and_not_taken_for_missing_connections(web, monkeypatch):
    zone = '(zone (net {n}) (net_name "{name}") (layer "F.Cu") (fill{yes} (thermal_gap 0.5)) (polygon (pts (xy 0 0) (xy 9 0) (xy 9 9))){filled})'
    text = _board().decode()[:-1] + zone.format(n=1, name="N0", yes="", filled="") + zone.format(n=2, name="N1", yes=" yes", filled='(filled_polygon (layer "F.Cu") (pts (xy 0 0) (xy 9 0) (xy 9 9)))') + '(zone (net 0) (net_name "") (layer "F.Cu") (keepout (tracks not_allowed)) (fill (thermal_gap 0.5)) (polygon (pts (xy 0 0) (xy 1 0) (xy 1 1)))))'
    missing = lambda net: {"type": "unconnected_items", "items": [{"description": f"Pad 1 [{net}] of U1 on F.Cu"}, {"description": f"Pad 2 [{net}] of U1 on F.Cu"}]}  # noqa: E731
    _drc(monkeypatch, lambda *a, **k: {**NOTHING, "unconnected_items": [missing("N0"), missing("N0"), missing("N1")]})
    id_ = _open(web, "hub.kicad_pcb", text.encode()).json()["id"]
    says = [f["says"] for f in web.get(f"/v1/repairs/{id_}/boards/check", params={"name": "hub.kicad_pcb"}).json()["found"]]
    assert says == ["The copper areas of N0 were not filled when this board was saved, so what they join was not checked. Fill them in KiCad, save it and bring it again.", "Pin 1 of U1 (N1) and pin 2 of U1 (N1) are not joined, and should be."]


def test_the_drawing_of_a_board_is_asked_for_anew_when_the_board_is_another(web, monkeypatch, tmp_path):
    from hardware_splicer import builds

    (tmp_path / "b.glb").write_bytes(b"glTF")
    monkeypatch.setattr(builds, "board_glb", lambda *_: tmp_path / "b.glb")
    id_ = _open(web, "hub.kicad_pcb", _board()).json()["id"]
    got = web.get(f"/v1/repairs/{id_}/boards/model", params={"name": "hub.kicad_pcb"})
    assert got.status_code == 200 and got.headers["cache-control"] == "no-cache"


def test_a_file_that_cannot_be_read_leaves_no_empty_thing_behind(web, monkeypatch):
    deep = _open(web, "a.net", b"(" * 200_000)
    assert deep.status_code == 200 and "nested" in deep.json()["circuits"][0]["failed"]
    monkeypatch.setattr(photo_circuit, "read", lambda *_: 1 / 0)
    calm = TestClient(web.app, raise_server_exceptions=False)
    assert _open(calm, "b.net", b"(export)").status_code == 500
    assert [r["name"] for r in web.get("/v1/repairs").json()["repairs"]] == [deep.json()["name"]]


def test_a_name_without_latin_letters_is_taken(web):
    first = _open(web, quote("漢.kicad_pcb"), _board(), quote("漢")).json()
    assert first["name"] == "漢" and first["files"][0]["name"].endswith(".kicad_pcb") and web.get(f"/v1/repairs/{first['id']}/boards").json()["circuits"]
    for name in ("漢.kicad_pcb", "字.kicad_pcb"):
        got = web.post(f"/v1/repairs/{first['id']}/files", content=_board(3), headers={"x-file-name": quote(name)}).json()
    assert len(got["files"]) == 2  # the one it had is replaced, the other stands beside it
    assert _open(web, quote("漢.exe"), b"x").status_code == 422


# ------------------------------------------------------------------------------------------------------- what was worked out before

NO_PAPER = {"want": "repair", "words": "It takes no paper.", "name": "", "kind": "inkjet printer", "said": {"paper_feed": "dead", "carriage_axis": "works", "no_such_part": "dead"}}


def test_a_printer_that_takes_no_paper_has_a_first_step_and_nobody_was_asked(web):
    got = web.post("/v1/repairs", json=NO_PAPER).json()
    assert {k: v["is"] for k, v in got["said"].items()} == {"paper_feed": "dead", "carriage_axis": "works"}
    assert got["asked"] is False and got["let"] is None and got["remembered"]["same"] is False
    step = got["find"]["next"]
    assert "roller" in step["say"] and step["opens"] == [] and step["danger"] == "none" and step["outcomes"]
    assert any("pick-up roller" in f["what"] and "worn" in f["what"] for f in got["find"]["left"])
    worn = next(o for o in step["outcomes"] if "turns" in o["say"] and "not move" in o["say"])  # "mine is worn smooth" has a place
    after = web.post(f"/v1/repairs/{got['id']}/answer", json={"step": step["id"], "outcome": worn["id"]}).json()
    assert len(after["find"]["left"]) < len(got["find"]["left"]) and "roller" in max(after["find"]["left"], key=lambda f: f["points"])["what"]
    # another part is dead instead: what was known of the paper does not stay
    web.post(f"/v1/repairs/{got['id']}/said", json={"module": "paper_feed", "is": ""})
    changed = web.post(f"/v1/repairs/{got['id']}/said", json={"module": "scanner_axis", "is": "dead"}).json()
    assert changed["remembered"] is None and changed["answered"] == []


def test_what_an_agent_works_out_is_there_for_the_next_one_of_its_kind(web, tmp_path):
    from hardware_splicer import worked_out

    dead = ["scanner_axis"]
    causes = {**_causes(), "faults": [{**f, "on": "scanner_axis"} for f in _causes()["faults"]]}
    assert worked_out.of("inkjet-printer", "Canon iP3600", dead) is None
    assert worked_out.keep("inkjet-printer", "Canon iP3600", dead, causes, "Ann")
    assert worked_out.of("inkjet-printer", "my Canon iP3600 printer", dead)["same"] is True
    other = worked_out.of("inkjet-printer", "HP Deskjet 2130", dead)
    assert not any((f["mend"] or {}).get("buy") for f in other["faults"]) and not other["whole"]  # no part of another model is sent for
    assert other["same"] is False and other["by"] == "Ann" and all(not s.get("opens") for s in other["steps"])
    assert worked_out.of("laptop", "x", dead) is None and worked_out.of("../x", "x", dead) is None
    assert not worked_out.keep("inkjet-printer", "x", [], causes, "Ann")
    record = {"causes": {"for": "inkjet-printer", "faults": [1], "steps": [2]}, "answers": [{"step": "ask:s1"}]}
    worked_out.adopt(record, "inkjet-printer", "Canon iP3600", dead, lambda a: [])
    assert record["causes"]["faults"] == [1] and record["answers"]  # what was worked out for this very thing is not touched


def test_a_thing_hs_has_no_map_of_says_so_and_can_be_called_something_else(web):
    got = web.post("/v1/repairs", json={"want": "repair", "words": "it stays cold", "name": "Philips Airfryer"}).json()
    assert got["map"] is None and "plugs into the wall" in got["never"][0]["rule"]
    kinds = {k["kind"] for k in web.get("/v1/repairs").json()["kinds"]}
    assert {"oven", "kettle", "inkjet printer"} <= kinds
    assert web.post(f"/v1/repairs/{got['id']}/words", json={"kind": "microwave"}).json()["map"] == "microwave-oven"
