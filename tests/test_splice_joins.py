"""The joins of a project: refused where something would die, with the missing piece; never better known than the maps."""
from hardware_splicer import splice_joins
from hardware_splicer.splice_record import checked

PHONE, ADAPTER = "a Xiaomi 11 Lite 5G", "12 V 3 A adapter"
HAVE = [{"name": PHONE}, {"name": ADAPTER}]


def record(**more):
    return checked({"devices": [{"name": PHONE, "map": "phone-android-cracked", "modules": [{"module": "main_board", "state": "used"}, {"module": "display", "state": "used"}, {"module": "battery", "state": "out"}]}, {"name": ADAPTER, "map": None}], **more})


def power(found):
    return next(n for n in found["needs"] if n["what"] == "power" and n["module"] == "main_board")


def test_twelve_volts_on_the_battery_contacts_is_refused_with_the_converter_that_is_missing():
    found = splice_joins.look(record(), HAVE)
    source = next(s for s in power(found)["sources"] if s["name"] == ADAPTER)
    assert source["state"] == "refused" and "can destroy" in source["verdict"]
    assert source["missing"]["figures"] == {"v": [3.7, 4.4], "a": 3.0}
    assert any("identity" in (n["by"] or "") for n in found["needs"])
    assert found["without"][0]["removed"] == ["battery"]


def test_a_join_that_would_destroy_is_named_and_a_written_fits_does_not_stand():
    need = power(splice_joins.look(record(), HAVE))["key"]
    bad = splice_joins.refused(record(joins=[{"a": ADAPTER, "b": "Main board", "need": need, "state": "fits"}]), HAVE)
    assert len(bad) == 1 and bad[0]["state"] == "refused"


def test_the_piece_between_can_be_joined_and_is_not_known_to_fit_before_one_is_chosen():
    piece = next(s for s in power(splice_joins.look(record(), HAVE))["sources"] if s["name"] == ADAPTER)["missing"]
    found = splice_joins.look(record(made=[piece]), HAVE)
    got = next(s for s in power(found)["sources"] if s["name"] == piece["name"])
    assert got["between"] and got["state"] == "not_known" and "no product" in got["verdict"]


def test_nothing_is_said_of_a_device_nobody_has_read():
    found = splice_joins.look(checked({}), HAVE, ["phone-android-cracked", None])
    assert found["needs"] == [] and found["unsaid"] == [PHONE]


def test_take_this_makes_the_needs_of_the_part_open():
    found = splice_joins.look(checked({"taken": [{"name": "Main board", "device": PHONE, "map": "phone-android-cracked", "module": "main_board"}]}), HAVE, ["phone-android-cracked", None])
    assert power(found)["device"] == PHONE


def test_a_design_does_not_begin_with_a_join_that_destroys(monkeypatch, tmp_path):
    import pytest

    from hardware_splicer import builds

    monkeypatch.setenv("HARDWARE_SPLICER_STATE_DIR", str(tmp_path))
    monkeypatch.setattr(builds, "_launch", lambda state, *a: state)
    taken = {"taken": [{"name": "Main board", "device": PHONE, "map": "phone-android-cracked", "module": "main_board"}]}
    need = power(splice_joins.look(checked(taken), HAVE, ["phone-android-cracked", None]))["key"]
    ask = {"goal": "run the phone without its battery", "have": HAVE}
    with pytest.raises(builds.BuildError, match="cannot be joined"):
        builds.start({**ask, "splice": {**taken, "joins": [{"a": ADAPTER, "b": "Main board", "need": need}]}})
    assert not (tmp_path / "builds").exists() or not any((tmp_path / "builds").glob("*/splice.json"))
    state = builds.start({**ask, "splice": taken})
    from pathlib import Path

    assert (Path(state["job_dir"]) / "splice.json").is_file()


def test_the_designer_is_told_what_the_person_chose_and_nothing_when_they_chose_nothing():
    piece = {"name": "Step-down converter, 3.7 to 4.4 V, 3 A", "buy": True, "figures": {"v": [3.7, 4.4], "a": 3}}
    said = splice_joins.for_brief(checked({"taken": [{"name": "Main board", "device": PHONE, "map": "phone-android-cracked", "module": "main_board"}], "made": [piece],
                                           "joins": [{"a": piece["name"], "b": "Main board", "need": "x", "says": "no product is chosen yet"}]}))
    assert "Main board out of a Xiaomi" in said and piece["name"] in said and "no product is chosen yet" in said
    assert splice_joins.for_brief(checked({})) == ""


def test_what_the_design_says_meets_a_need_is_held_to_its_own_figures():
    need = power(splice_joins.look(record(), HAVE))
    owned = {"things": [{"name": PHONE, "inside": {"holds": [{"module": "main_board", "by": need["by"], "need": "power", "v": [3.6, 4.45], "a": 3.0}, {"module": "main_board", "by": "battery connector, identity contact", "need": "signal", "ohm": [2000, 14000]}]}}]}

    def bom(mohm, v=4.1, ohm=7500):
        return [{"part_number": "PHONE-1", "meets": [{"module": "main_board", "need": "power", "at": need["by"], "by": "BUCK-1", "v": v, "a": 3, "in_the_way": [{"part": "LEAD-1", "mohm": mohm}], "how": "through the lead"},
                                                     {"module": "main_board", "need": "signal", "at": "battery connector, identity contact", "by": "R-1", "ohm": ohm}]}, {"part_number": "BUCK-1", "item": "XL4015 converter"}]

    def join(b, what="power"):
        found = splice_joins.look(record(), HAVE, bom=b, owned=owned)
        key = next(n["key"] for n in found["needs"] if n["what"] == what)
        return next((j for j in found["joins"] if j["need"] == key), None)

    good = join(bom(117))
    assert good["state"] == "reckoned" and good["a"] == "XL4015 converter" and good["figures"]["least_v"] == 3.67  # 4.1 V less 2 %, less 3 A through 117 mohm
    assert join(bom(200))["state"] == "refused"  # the relay of 24 Dec 2026: 3.4 V are left at the plug
    assert join(bom(50, v=4.5))["state"] == "refused"
    assert join(bom(117), "signal")["state"] == "reckoned" and join(bom(117, ohm=30000), "signal")["state"] == "refused"
    assert join([]) is None


def test_a_need_the_design_only_names_is_not_known():
    need = power(splice_joins.look(record(), HAVE))
    found = splice_joins.look(record(), HAVE, bom=[{"part_number": "PHONE-1", "meets": [{"module": "main_board", "need": "power", "at": need["by"], "by": "BUCK-1"}]}])
    assert found["joins"][0]["state"] == "not_known"


def test_a_fit_that_only_the_design_claims_stays_not_known():
    found = splice_joins.look(record(joins=[{"a": "WIRE-1", "b": "LEAD-1", "state": "fits", "says": "soldered"}, {"a": "x", "b": "y", "state": "refused"}]), HAVE)
    assert [(j["state"], j.get("claimed")) for j in found["joins"]] == [("not_known", "fits"), ("refused", None)]


def test_a_part_taken_from_a_device_named_by_its_id_is_no_new_device():
    r = record(taken=[{"name": "phone", "device": "own-1", "map": "phone-android-cracked", "module": "main_board"}])
    r["devices"][0]["id"] = "own-1"
    assert {n["device"] for n in splice_joins.look(r, HAVE)["needs"]} == {PHONE}


def test_a_part_that_only_stays_in_its_device_asks_for_nothing():
    r = record()
    r["devices"][0]["modules"].append({"module": "charging_board", "state": "stays"})
    assert {n["module"] for n in splice_joins.look(r, HAVE)["needs"]} == {"main_board"}
    r["joins"] = [{"a": "a charger", "b": "Bottom board", "need": f"{PHONE}/charging_board/0", "says": "from the shop"}]
    assert "charging_board" in {n["module"] for n in splice_joins.look(r, HAVE)["needs"]}


def test_the_sum_at_full_load_names_what_it_assumes_and_the_setting_with_more_room():
    way = [{"part": "fuse", "mohm": 35.0, "basis": "typical"}, {"part": "boot lead", "mohm": 60.0, "basis": "assumed"}, {"part": "wire", "mohm": 22.0, "basis": "its page", "page": "https://example.org/wire"}]
    f = splice_joins.load_sum(4.1, 3.0, way, (3.6, 4.45), {"v": 4.0, "a": 3.0})
    assert (f["least_v"], f["most_v"], f["mohm"], f["holds_up_to_mohm"]) == (3.67, 4.18, 117, 139)
    assert len(f["assumed"]) == 3 and "boot lead: 60 mohm (assumed)" in f["assumed"] and not any("wire" in a for a in f["assumed"])
    assert f["better"] == {"set_v": 4.2, "least_v": 3.76, "most_v": 4.28} and f["wanted"]["v"] == 4.0
    assert "better" not in splice_joins.load_sum(4.2, 3.0, way, (3.6, 4.45))


def test_a_request_nobody_set_a_test_for_is_the_first_thing_said(tmp_path, monkeypatch):
    import json

    from hardware_splicer import not_finished, splice_record

    monkeypatch.setenv("HARDWARE_SPLICER_STATE_DIR", str(tmp_path))
    (tmp_path / "design").mkdir()
    need = power(splice_joins.look(record(), HAVE))
    meets = {"module": "main_board", "need": "power", "at": need["by"], "by": "BUCK-1", "v": 4.1, "a": 3, "in_the_way": [{"part": "LEAD-1", "mohm": 117, "basis": "assumed"}]}
    machine = {"bom": [{"part_number": "BUCK-1", "item": "converter", "qty": 1, "source": "donor:own-1"}, {"part_number": "PHONE-1", "item": "phone", "source": "donor:own-1", "qty": 1, "meets": [meets]}]}
    (tmp_path / "design/machine.json").write_text(json.dumps(machine))
    splice_record.save(tmp_path, record())
    state = {"id": "x", "stage": "session", "state": "waiting", "job_dir": str(tmp_path), "request": {"goal": "Run the phone without its battery: 4.0 V up to 3 A", "have": HAVE}, "result": None}
    point = next(p for p in not_finished.open_points(state, {}) if p["kind"] == "main_job")
    assert point["first"] and point["says"].startswith("the main thing you asked for was not tested") and "3.67 V" in point["says"] and "You asked for 4 V" in point["says"]
    meets["in_the_way"] = []
    (tmp_path / "design/machine.json").write_text(json.dumps(machine))
    assert next(p for p in not_finished.open_points(state, {}) if p["kind"] == "main_job")["blocks"] is True  # no sum, no test: it stops the design


def test_a_part_behind_a_converter_asks_what_happens_when_it_breaks():
    from hardware_splicer import not_finished

    need = power(splice_joins.look(record(), HAVE))

    def fails(said, v=4.2):
        row = {"module": "main_board", "need": "power", "at": need["by"], "by": "BUCK-1", "v": v, "a": 3, "in_the_way": [{"part": "LEAD-1", "mohm": 100}], **({"if_it_fails": said} if said else {})}
        bom = [{"part_number": "PHONE-1", "meets": [row]}, {"part_number": "BUCK-1"}, {"part_number": "FUSE-1"}, {"part_number": "CLAMP-1", "item": "overvoltage cut-off"}]
        return splice_joins.look(record(), HAVE, bom=bom)["joins"][0]["fails"]

    assert fails(None) == {"gives_v": 12.0, "from": ADAPTER, "stands_v": 4.45, "answered": False, "why": "The design does not say."}
    assert not fails({"by": "a fuse", "stops_at_v": 4.4})["answered"] and not fails({"by": "FUSE-1"})["answered"]  # no part of the list; a fuse has no voltage it stops at
    assert not fails({"by": "BUCK-1", "stops_at_v": 4.4})["answered"]  # the part that has failed cannot be what stops it
    assert not fails({"by": "CLAMP-1", "stops_at_v": 5.1})["answered"] and "nothing is wrong" in fails({"by": "CLAMP-1", "stops_at_v": 4.25})["why"]
    good = fails({"by": "CLAMP-1", "stops_at_v": 4.4, "how": "opens the line"})
    assert good["answered"] and good["by_name"] == "overvoltage cut-off" and "Nobody has tried it" in good["why"]
    five = [{"name": PHONE}, {"name": "4 V 3 A supply"}]
    r = record()
    r["devices"][1]["name"] = "4 V 3 A supply"
    assert splice_joins.look(r, five, bom=[{"part_number": "P", "meets": [{"module": "main_board", "need": "power", "at": need["by"], "by": "S"}]}, {"part_number": "S"}])["joins"][0].get("fails") is None
    r = record()
    r["devices"][1]["id"] = "own-2"  # an adapter that lies there and is not used in the design asks nothing
    bom = [{"part_number": "P", "meets": [{"module": "main_board", "need": "power", "at": need["by"], "by": "S"}]}, {"part_number": "S"}]
    assert splice_joins.look(r, HAVE, bom=bom)["joins"][0].get("fails") is None
    assert splice_joins.look(r, HAVE, bom=[*bom, {"part_number": "ADAPTER-1", "owned": "own-2"}])["joins"][0]["fails"]["gives_v"] == 12.0
    assert not_finished._joins({"job_dir": "/nowhere"}) == []


PRINTER = {"devices": [{"id": "own-1", "name": "dead inkjet printer", "map": "inkjet-printer", "modules": [{"module": "paper_feed", "by": "person", "state": "used"}]}, {"id": "own-2", "name": "a router's plug", "modules": []}]}
FAN = [{"part_number": "PSU", "item": "router supply", "origin": "salvaged", "owned": "own-2", "source": "donor:own-2"}, {"part_number": "FAN-1", "item": "12 V fan", "origin": "new", "source": "https://shop.example.com/fan"}]


def test_what_the_design_leaves_out_asks_for_nothing_any_more(tmp_path):
    import json

    from hardware_splicer import not_finished, splice_record

    (tmp_path / "design").mkdir()
    (tmp_path / "splice.json").write_text(json.dumps(PRINTER), encoding="utf-8")
    state = {"id": "x", "job_dir": str(tmp_path), "state": "done", "stage": "session", "request": {"goal": "a shelf fan"}}

    def after(bom):
        (tmp_path / "design/machine.json").write_text(json.dumps({"bom": bom, "buy_instead": {"searched": ["fan"], "found": []}}), encoding="utf-8")
        return splice_joins.of_job(state, ["inkjet-printer", None]), splice_record.shown(tmp_path)["dropped"], [p for p in not_finished.open_points(state) if p["kind"] == "left_out"]

    joins, dropped, points = after([])  # nothing is designed yet: it is taken, and asks
    assert any(n["module"] == "paper_feed" for n in joins["needs"]) and dropped == [] and points == []
    joins, dropped, points = after(FAN)
    assert joins["needs"] == [] and joins["unsaid"] == []
    assert [(x["device"], x["module"]) for x in dropped] == [("dead inkjet printer", "paper_feed")]
    assert len(points) == 1 and not points[0]["blocks"] and "paper feed" in points[0]["says"].lower() and "dead inkjet printer" in points[0]["says"]
    for uses in ({"owned": "own-1"}, {"source": "donor:own-1"}, {"source": "donor:inkjet-printer"}):  # one line from it: then it is not HS's to say that it is left out
        joins, dropped, points = after([*FAN, {"part_number": "FEED", "item": "roller and motor", "origin": "salvaged", **uses}])
        assert dropped == [] and points == [] and any(n["module"] == "paper_feed" for n in joins["needs"])
    assert after([{"item": "something"}, *FAN])[1] == []  # a line that does not say where it comes from: not known
