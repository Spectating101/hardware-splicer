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
