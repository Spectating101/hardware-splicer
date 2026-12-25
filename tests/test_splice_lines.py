"""The splice map in a design: what a designer is told, and a parts list held to what a module needs. The maps used here are invented."""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from hardware_splicer import agent_job, builds, engineering_toolbelt as tb, junk_catalogue, owned_parts, splice_lines as sl, splice_map as sm

INVENTED = Path(__file__).parent / "fixtures" / "splice_map"
PHONE = "phone-android-cracked"
OWNED = {"things": [{"id": "own-1", "name": "old phone", "condition": "", "donor": PHONE, "measured": {}}]}
SUPPLY = {"part_number": "BUCK-1", "origin": "new"}


@pytest.fixture(autouse=True)
def invented_maps(monkeypatch):
    maps = sm.maps
    monkeypatch.setattr(sm, "DATA", INVENTED)
    maps.cache_clear()
    yield
    maps.cache_clear()


def line(**more):
    return {"part_number": "SCREEN-1", "origin": "salvaged", "owned": "own-1", "source": "donor:own-1", "modules": ["display", "main_board", "battery"],
            "meets": [{"need": "power", "by": "BUCK-1", "v": 5, "a": 2, "how": "USB-C plug"}], **more}


def check(**more):
    return sl.check([SUPPLY, line(**more)], OWNED)


def test_a_line_whose_needs_are_met_passes_with_nothing_open():
    assert check() == ([], [])


@pytest.mark.parametrize("more, says", [
    ({"meets": []}, "nothing meets what main_board needs: power"),
    ({"meets": [{"need": "power", "by": "PSU-9", "v": 5, "a": 2}]}, "is no part of the list"),
    ({"meets": [{"need": "power", "by": "BUCK-1"}]}, "say with how many volts and amps"),
    ({"meets": [{"need": "power", "by": "BUCK-1", "v": 12, "a": 2}]}, "BUCK-1 does not feed main_board"),
    ({"modules": ["lidar"]}, "has no module lidar"),
    ({"leaves_out": ["battery"]}, "taken and left out at the same time"),
    ({"modules": ["battery"], "meets": []}, "battery is of no use outside"),
    ({"modules": ["display", "main_board"], "leaves_out": ["battery", "display"], "meets": []}, "display is taken and left out"),
    ({"modules": ["display"], "meets": []}, "nothing meets what display needs: its own board"),
])
def test_what_is_known_not_to_work_fails(more, says):
    fails, _ = check(**more)
    assert any(says in f for f in fails), fails


def test_a_device_that_stops_without_a_part_fails():
    fails, _ = check(modules=["main_board", "battery"], leaves_out=["display"])
    assert any("stops without display" in f for f in fails)


@pytest.mark.parametrize("more, what, find", [
    ({"modules": ["display", "main_board"], "leaves_out": ["battery"]}, "that it runs without battery", "Bench supply at 3.9 V"),
    ({"leaves_out": ["speaker"]}, "that it runs without speaker", "one at a time"),
    ({"meets": [{"need": "power", "by": "BUCK-1", "v": 5, "a": 1}]}, "that BUCK-1 feeds main_board", ""),
    ({"modules": []}, "which modules it takes", ""),
])
def test_what_nobody_knows_is_said_and_not_failed(more, what, find):
    fails, open_ = check(**more)
    assert fails == [] and [o["what"] for o in open_] == [what] and find in " ".join(open_[0]["find_out"])
    assert sl.not_shown(open_)[0]["kind"] == "splice"


def test_a_line_from_before_the_map_and_a_device_without_one_are_judged_as_before():
    old = {"part_number": "CAM-1", "origin": "salvaged", "donor": PHONE, "provides": "camera", "source": f"donor:{PHONE}"}
    fails, open_ = sl.check([old, {"part_number": "M", "origin": "salvaged", "donor": "robot-vacuum", "provides": "drive_motors"}, {"part_number": "N"}, "text"])
    assert fails == [] and [o["part"] for o in open_] == ["CAM-1"]


def test_the_designer_is_told_a_few_hundred_words_and_not_the_file():
    text = sl.brief(PHONE)
    assert len(text.split()) < sl.MOST_WORDS + 90 and sl.brief("robot-vacuum") == ""
    for said in ("`display`: shows a picture", "Needs its own board; signal by MIPI DSI", "without battery: stops (reported, Model A)", "second screen of another device (", "Nobody knows, cheapest test first", "hs_splice_map"):
        assert said in text


def test_the_last_section_is_never_pushed_out_by_a_long_map(monkeypatch):
    m = json.loads((INVENTED / f"{PHONE}.json").read_text())
    m["without"] = m["without"] * 40
    m["hazards"] = m["hazards"] * 40
    monkeypatch.setattr(sm, "maps", lambda: {PHONE: m})
    monkeypatch.setattr(sl.splice_ask, "maps", lambda: {PHONE: m})
    text = sl.brief(PHONE)
    assert len(text.split()) < sl.MOST_WORDS + 90 and "Bench supply at 3.9 V" in text and "more in the map" in text


def test_the_map_reaches_the_inventory_the_page_on_owned_things_and_the_donor_lookup():
    rows = builds.inventory([{"name": "old android phone", "condition": ""}, {"name": "hoverboard", "condition": ""}])
    assert rows[0]["splice_map"] == PHONE and "splice_map" not in rows[1]
    page = owned_parts.brief(OWNED, junk_catalogue.catalogue())
    assert "### Inside `own-1`" in page and '"meets"' in page
    assert "splice_map" in junk_catalogue.lookup(["camera"], [PHONE])["donor_plan"][0]
    assert "known splices: second screen" in builds.known_of(["old android phone"])[0]


def test_the_salvage_tool_and_a_real_job_hold_a_line_to_the_map(tmp_path):
    env = tb.call("hs_salvage_spec_check", {"bom": [SUPPLY, {**line(meets=[]), "owned": None, "donor": PHONE, "provides": "display"}]})
    assert any("nothing meets what main_board needs" in p for p in env["problems"])
    made = agent_job.new(tmp_path / "job", "A second screen beside my desk that shows the time in large figures.", have=["old android phone"], self_check=False)
    job = Path(made["job"])
    assert "### Inside `own-1`" in (job / "owned.md").read_text()
    (job / "design").mkdir(exist_ok=True)
    measure = [{"what": "phone length", "unit": "mm", "assumed": 150, "works_from": 140, "works_to": 170, "how": "calipers along the long side"}]
    from hardware_splicer import agent_job_checks as checks

    def parts(**more):
        (job / "design/machine.json").write_text(json.dumps({"name": "x", "bom": [{**SUPPLY, "item": "5 V supply", "maker": "x", "qty": 1, "unit_price_ntd": 100, "price_basis": "estimate", "estimate_why": "a common part"},
                                                                                    {**line(**more), "item": "phone", "maker": "salvaged", "qty": 1, "unit_price_ntd": 0, "measure": measure}]}))
        return checks.check(job, ["parts"])
    assert "nothing meets what main_board needs" in json.dumps(parts(meets=[]))
    said = json.dumps(parts(leaves_out=["speaker"]))
    assert "nothing meets" not in said and "that it runs without speaker" in said


def test_the_real_maps_fit_too(monkeypatch):
    real = Path(sm.__file__).parent / "data" / "splice_map"
    monkeypatch.setattr(sm, "DATA", real)
    sm.maps.cache_clear()
    for name in sm.maps():
        text = sl.brief(name)
        assert 150 < len(text.split()) < sl.MOST_WORDS + 130 and "cheapest test first" in text and "Splices:" in text, name


def test_a_tool_pack_without_fuse_and_cut_off_fails(monkeypatch):
    monkeypatch.setattr(sm, "DATA", Path(sm.__file__).parent / "data" / "splice_map")
    sm.maps.cache_clear()
    owned = {"things": [{"id": "own-1", "name": "Makita battery", "donor": "tool-battery-pack"}]}
    pack = {"part_number": "PACK", "origin": "salvaged", "owned": "own-1", "modules": ["pack", "power_contacts"]}
    row = lambda need, by, module="pack": {"module": module, "need": need, "by": by, "how": "in the plus wire"}  # noqa: E731
    parts = [{"part_number": n, "origin": "new"} for n in ("FUSE-20A", "CUT-15V", "CHARGER")]
    held = [row("mechanical", "a bought holder", "power_contacts"), row("power", "CHARGER")]
    fails, _ = sl.check([*parts, {**pack, "meets": [*held, row("its own board", "FUSE-20A")]}], owned)
    assert len(fails) == 1 and "its own board" in fails[0]
    assert sl.check([*parts, {**pack, "meets": [*held, row("its own board", "FUSE-20A"), row("its own board", "CUT-15V")]}], owned)[0] == []


def test_a_supply_that_can_destroy_or_is_too_weak_fails_the_design(monkeypatch):
    monkeypatch.setattr(sm, "DATA", Path(sm.__file__).parent / "data" / "splice_map")
    sm.maps.cache_clear()

    def router(volts, amps):
        row = {"module": "main_board", "need": "power", "by": "PSU", "v": volts, "a": amps, "how": "round plug"}
        return sl.check([{"part_number": "PSU", "origin": "new"}, {"part_number": "ROUTER", "origin": "salvaged", "donor": "wifi-router", "modules": ["main_board"], "meets": [row]}])[0]

    assert "does not feed main_board" in router(19, 3)[0] and "asks 12 V and is given 19 V" in router(19, 3)[0]
    assert "no converter helps" in router(12, 0.5)[0]
    assert not any("does not feed" in f for f in router(12, 1.5))


def test_a_part_that_differs_by_make_is_open_at_a_voltage_that_suits_one_of_them(monkeypatch):
    """A paper sensor is for 3.3 V in one printer and for 5.5 V in another: 5.5 V is no mistake, but somebody has to look which one it is."""
    monkeypatch.setattr(sm, "DATA", Path(sm.__file__).parent / "data" / "splice_map")
    sm.maps.cache_clear()

    def sensor(volts):
        row = {"module": "paper_sensors", "need": "power", "by": "PSU", "v": volts, "a": 0.1, "how": "three wires"}
        return sl.check([{"part_number": "PSU", "origin": "new"}, {"part_number": "SENSOR", "origin": "salvaged", "donor": "inkjet-printer", "modules": ["paper_sensors"], "meets": [row]}])

    fails, open_ = sensor(5.5)
    assert not any("does not feed" in f for f in fails) and any("the make that takes 5.5 V" in o["what"] and "the 3.3 V one dies" in o["why"] for o in open_)
    assert any("does not feed paper_sensors" in f for f in sensor(12)[0])


def test_a_line_a_designer_counted_is_the_line_that_stands_there_and_no_name_that_begins_with_the_same_figure(tmp_path):
    from hardware_splicer import splice_record as sr

    (tmp_path / "design").mkdir()
    bom = [{"part_number": "SALV-1", "item": "Carriage of the printer", "origin": "salvaged"}, {"part_number": "PSU-1", "item": "Router's adapter", "origin": "salvaged"}, {"part_number": "SCR-1", "item": "10 x M3 screws", "origin": "new"}]
    said = {"schema": sr.BY_NUMBER, "devices": [{"name": "Printer", "row": "1", "bodies": ["case"], "modules": [{"module": "carriage", "state": "used", "line": "1"}, {"module": "feed", "state": "out"}]}],
            "made": [{"name": "Plate", "of": ["3"]}], "joins": [{"a": "2", "b": "1", "state": "not_known"}, {"a": "Printer", "b": "PSU-1", "state": "fits"}], "links": {"case": "1", "table": "-", "screw_*": "3"}, "steps": [{"step": "1. Measure", "parts": ["1", "2"]}], "about": [{"says": "Slow", "on": ["9"]}]}

    def read(rows):
        (tmp_path / "design/machine.json").write_text(json.dumps({"bom": rows}))
        sr.save(tmp_path, said)
        return sr.load(tmp_path)
    got = read(bom)
    assert got["devices"][0]["row"] == "SALV-1" and [m.get("line") for m in got["devices"][0]["modules"]] == ["SALV-1", None]
    assert [(j["a"], j["b"]) for j in got["joins"]] == [("PSU-1", "SALV-1"), ("Printer", "PSU-1")] and got["made"][0]["of"] == ["SCR-1"]
    assert got["links"] == {"case": "SALV-1", "table": "-", "screw_*": "SCR-1"} and got["steps"][0]["parts"] == ["SALV-1", "PSU-1"]
    assert got["about"][0]["on"] == ["9"]  # there is no ninth line: it stays as it was said
    assert read([{**r, "part_number": str(i)} for i, r in enumerate(bom, 5)])["devices"][0]["row"] == "1"  # a list whose own numbers are figures is not counted
