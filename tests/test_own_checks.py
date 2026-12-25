"""HS's checks on a real design that passed them wrongly on 25 Dec 2026 (fixtures/phone_box), and what is said when a check of HS itself breaks."""
from __future__ import annotations

import contextlib
import json
import shutil
import subprocess
import types
from pathlib import Path

import pytest

from hardware_splicer import board_wiring, builds, drilling, live_gaps, not_finished as nf, own_fault, part_sizes, second_reading, work_judge

BOX = Path(__file__).parent / "fixtures/phone_box"
read = lambda name: json.loads((BOX / name).read_text(encoding="utf-8"))  # noqa: E731


@pytest.fixture
def design(tmp_path, monkeypatch):
    """The design as it lay on the desk, without its model file; what HS measured on that is in the fixture."""
    monkeypatch.setenv("HARDWARE_SPLICER_STATE_DIR", str(tmp_path / "state"))
    at = tmp_path / "desk/design/cad"
    at.mkdir(parents=True)
    shutil.copy2(BOX / "machine.json", at.parent / "machine.json")
    shutil.copy2(BOX / "assembly.parts.json", at / "assembly.parts.json")
    (at / "assembly.step").write_text("the model")
    (tmp_path / "own").mkdir()
    (tmp_path / "own/fit.json").write_text(json.dumps(read("measured.json")))
    return tmp_path


# ------------------------------------------------------------------------------------------------ 1: a check that breaks

def test_the_wiring_of_the_real_design_is_read(design):
    """It crashed here: a pin of the design's own part gave one figure where HS expected two."""
    got = board_wiring.for_page(design / "desk")
    assert got["connections"] == 29 and got["wrong"] == 0 and got["unjudged"] == 20
    row = work_judge._wiring(design / "desk")
    assert row["state"] == "not_known" and "20 connections it cannot judge" in row["says"]  # 2 parts of 13 are no clean bill


CHECKS = {"_wiring": "Wiring", "_joins": "Joins", "_kicad": "KiCad", "_fit": "Fit", "_sized": "Fit", "_holes": "Holes", "_suite": "Tests"}


@pytest.mark.parametrize("check", CHECKS)
def test_a_check_that_breaks_is_red_with_its_trace_in_a_file_and_takes_no_other_with_it(design, monkeypatch, check):
    def breaks(*a, **k):
        raise TypeError("'float' object is not subscriptable")
    job = builds.root() / "aaaaaaaaaa01"
    job.mkdir(parents=True)
    (job / "acceptance.py").write_text("")
    for other in CHECKS:  # the rest is not what is asked about here
        monkeypatch.setattr(work_judge, other, (lambda name: lambda *a, **k: (work_judge._row(CHECKS[name], [], "fine"), None) if name == "_suite" else work_judge._row(CHECKS[name], [], "fine") if name in ("_wiring", "_joins")
                                                else (a[1] if name == "_sized" else [work_judge._row(CHECKS[name], [], "fine")]))(other))
    monkeypatch.setattr(work_judge, check, breaks)
    monkeypatch.setattr(work_judge, "_state", lambda s: {"id": "aaaaaaaaaa01", "title": "A box", "job_dir": str(job), "request": {}})
    told = []
    shutil.copytree(design / "desk", design / "own/seen")
    session = types.SimpleNamespace(own=design / "own", lock=contextlib.nullcontext(), names=[], events=[], about=lambda: {"judged": None}, tell=lambda *a, **k: told.append((a[2], k.get("faults"))))
    out = work_judge.look(session)
    rows = {r["what"]: r for r in out["checks"]}
    assert set(rows) == set(CHECKS.values())
    bad = rows.pop(CHECKS[check])
    assert bad["state"] == own_fault.STATE and "HS's own check" in bad["says"] and "not in the design" in bad["says"] and bad["faults"]
    assert all(r["state"] == "clear" for r in rows.values()) and out["faults"] == 1 and any(n == 1 and "broke" in says for says, n in told)
    trace = next(own_fault.folder().glob("*.txt")).read_text()
    assert "Traceback" in trace and "not subscriptable" in trace and "A box" in trace


def test_no_check_turns_an_exception_of_hs_into_not_known():
    """Whoever writes the next ``except`` in the judge finds this: only what stands in the list may be caught there, each for a reason."""
    import ast

    tree = ast.parse(Path(work_judge.__file__).read_text(encoding="utf-8"))
    caught = {ast.unparse(h.type) for n in ast.walk(tree) if isinstance(n, ast.Try) for h in n.handlers if not any(isinstance(x, ast.Attribute) and x.value.id == "own_fault" for x in ast.walk(h) if isinstance(x, ast.Attribute) and isinstance(x.value, ast.Name))}
    assert caught == {"kept_projects.NotAProject", "aj.JobError", "(OSError, ValueError)"}  # the design's own papers; the last is of ``keep``


def test_open_points_say_when_hs_broke_and_lose_none(design, monkeypatch):
    (design / "desk/price_checks.json").write_text("{}")
    state = {"id": "x", "title": "A box", "state": "done", "stage": "finished", "job_dir": str(design / "desk"), "request": {"goal": "Run it", "budget_ntd": 600}, "result": {"ok": True, "result": {"report": {}}}}
    before = [p["kind"] for p in nf.open_points(state)]
    monkeypatch.setattr(nf, "unshown_mates", lambda *a: {}["gone"])
    after = nf.open_points(state)
    assert [p["kind"] for p in after if p["kind"] != "broke"] == [k for k in before if k != "mate"] and before.count("mate") == 2
    bad = next(p for p in after if p["kind"] == "broke")
    assert bad["blocks"] and "HS's own check of whether what is plugged together fits broke" in bad["says"]
    monkeypatch.setattr(nf, "_points", lambda *a: {}["gone"])
    assert [(p["kind"], p["blocks"]) for p in nf.open_points(state)] == [("broke", True)]


def test_a_reading_hs_cannot_take_apart_is_not_nobody_has_read_it(design, monkeypatch):
    monkeypatch.setattr(second_reading, "_of", lambda state: {}["gone"])
    state = {"id": "x", "state": "done", "stage": "finished", "job_dir": str(design / "desk"), "request": {}, "result": {"ok": True, "result": {"report": {}}}}
    got = second_reading.of(state)
    assert "Nobody has read" not in got["says"] and got["broke"] and got["known"] is None
    assert any(p["kind"] == "broke" and p["blocks"] for p in nf.open_points(state))


def test_the_page_gets_the_word_and_not_an_error(design, monkeypatch):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from hardware_splicer import builds_api

    monkeypatch.setenv("HARDWARE_SPLICER_AUTOSTART", "0")
    monkeypatch.setattr(builds_api, "_job", lambda build_id: design / "desk")
    monkeypatch.setattr(board_wiring, "for_page", lambda folder: {}["gone"])
    app = FastAPI()
    app.include_router(builds_api.create_builds_router())
    got = TestClient(app).get("/v1/builds/aaaaaaaaaa01/wiring")
    assert got.status_code == 200 and "HS's own check of the wiring broke" in got.json()["broke"]


# ------------------------------------------------------------------------------------------------ 3: what the drawing hides

def _look(design, checks=None, job=True):
    if checks is not None:
        (design / "job").mkdir(exist_ok=True)
        (design / "job/price_checks.json").write_text(json.dumps(checks))
    row = work_judge._row("Fit", [], "no two of the 58 solids in the model run into each other")
    return {r["what"]: r for r in work_judge._sized(design / "desk", [row], design / "own", design / "job")}


def test_the_two_live_heatsinks_are_named_by_hs_itself(design):
    rows = _look(design, read("price_checks.json"))
    assert rows["Voltages apart"]["state"] == "faults"
    assert any("The two heatsinks would touch or stand in each other by 2.0 mm" in f and "12 V and 4.21 V" in f for f in rows["Voltages apart"]["faults"])
    fit = rows["Fit"]
    assert fit["state"] == "faults" and "its page says 20 x 15 x 10 mm" in fit["faults"][0]
    assert "DC jack and step-down board, 1.0 mm" in fit["says"] and "sizes of 16 parts are assumed" in fit["says"]  # no page gives the jack's length: that it stands close is said


def test_without_the_page_hs_names_the_pair_as_drawn_and_gives_no_tick(design):
    rows = _look(design, {})
    assert rows["Fit"]["state"] == "not_known" and rows["Voltages apart"]["state"] == "not_known"
    assert any("heatsinks" in x and "as drawn" in x for x in rows["Voltages apart"]["look"])


def test_the_voltages_come_from_the_written_connections():
    machine = read("machine.json")
    nets = live_gaps.Nets(machine["bom"], machine["connections"])
    assert [max(v) for v in nets.of("THY-1")] == [12.0, 4.21] and nets.of("FH-1", "input fuse holder") == [{12.0}] and nets.of("FH-1", "fuse holder") == [{4.21}]  # through the switch and the fuses
    assert nets.of("BAN-2") == [{0.0}] and nets.of("BOX-1") == []


def test_things_at_one_voltage_or_far_apart_are_not_named():
    bom = [{"part_number": "S-1", "feeds": {"rail": "12V", "v": 12}}, {"part_number": "A-1"}, {"part_number": "B-1"}, {"part_number": "C-1"}]
    side = {"parts": [{"name": n, "label": n, "bom": b, "count": 1} for n, b in (("a", "A-1"), ("b", "B-1"), ("c", "C-1"))]}
    joined = [{"from": "S-1 plug", "to": "A-1 pin 1"}, {"from": "S-1 plug", "to": "B-1 pin 1"}, {"from": "C-1 GND", "to": "C-1 minus"}]
    at = lambda x: [x, 0, 0, x + 10, 10, 10]  # noqa: E731
    got = live_gaps.look(bom, joined, side, {"m/a": at(0), "m/b": at(11), "m/c": at(30)}, {})
    assert got == {"touch": [], "near": [], "asked": 2}
    near = live_gaps.look(bom, joined, side, {"m/a": at(0), "m/b": at(11), "m/c": at(23)}, {})
    assert len(near["near"]) == 1 and "B and c come within 2.0 mm" in near["near"][0]
    grown = live_gaps.look(bom, joined, side, {"m/a": at(0), "m/b": at(11), "m/c": at(23)}, {"C-1": [16, 10, 10]})
    assert "would touch or stand in each other by 1.0 mm" in grown["touch"][0]


def test_a_size_in_the_products_own_name_is_known_and_two_of_them_are_none():
    line = {"part_number": "X", "item": "x", "source": "https://shop.example/x"}
    said = lambda name: part_sizes.of_page(line, {}, {line["source"]: {"state": "product", "name": name}})  # noqa: E731
    assert said("散熱片 15*10*20MM 無腳") == [20, 15, 10] and said("盒 10x6.8x5cm") == [100, 68, 50]
    assert said("盒 100*68*50mm / 83*58*33mm") is None and said("TIC106 5A 600V") is None and said("M3*5/6/8/10/12mm") is None


# ------------------------------------------------------------------------------------------------ 4: one truth for the holes

SHEET = {"schema": drilling.SCHEMA, "of": "BOX-1", "holes": [dict(zip(("for", "what", "face", "across_mm", "up_mm", "d_mm"), h)) for h in (
    ("BAN-1", "red banana socket", "front", -40, 20, 8), ("BAN-2", "black banana socket", "front", -26, 20, 8), ("SW-1", "rocker switch", "front", -5, 19, 20), ("FH-1", "output fuse holder", "front", 16, 20, 12),
    ("LEDH-1", "lamp holder", "front", 38, 20, 6), ("JACK-1", "DC jack", "right", 15, 20, 8), ("FH-1", "input fuse holder", "left", -20, 20, 12))]}


def _compare(change=None, guide=None):
    sheet = json.loads(json.dumps(SHEET))
    if change:
        change(sheet)
    machine = read("machine.json")
    if guide is None:
        try:
            made = drilling.table(sheet, machine["bom"])
        except ValueError:  # a sheet of another form has no table
            made = ""
        guide = f"# Build\n{drilling.OPEN}\n{made}\n{drilling.CLOSE}\n"
    return drilling.compare(sheet, read("measured.json")["holes"], read("assembly.parts.json"), machine["bom"], guide)


def test_sheet_model_list_and_guide_that_agree_are_said_to():
    assert _compare() == {"wrong": [], "open": [], "holes": 7}


@pytest.mark.parametrize("change,says", [
    (lambda s: s["holes"][1].update(across_mm=-9), "black banana socket: the hole stands 17.0 mm elsewhere in the model"),
    (lambda s: s["holes"][5].update(across_mm=-15), "DC jack: the hole stands 30.0 mm elsewhere"),
    (lambda s: s["holes"][4].update(d_mm=8), "lamp holder: the sheet drills 8 mm, the model shows 6 mm"),
    (lambda s: s["holes"].pop(2), "The model has a 20 mm hole in the front that the drilling sheet does not have"),
    (lambda s: s["holes"].append({"for": "BAN-9", "face": "back", "across_mm": 0, "up_mm": 20, "d_mm": 8}), "no such line in the parts list"),
    (lambda s: s["holes"][0].update(across_mm="40 left"), "The drilling sheet cannot be used"),
])
def test_a_hole_that_is_not_where_the_model_has_it_is_a_fault(change, says):
    assert any(says in w for w in _compare(change)["wrong"])


def test_a_guide_with_another_table_is_a_fault_and_one_with_none_is_not_known():
    old = drilling.table({**SHEET, "holes": [{**h, "across_mm": h["across_mm"] + 7} for h in SHEET["holes"]]}, read("machine.json")["bom"])
    assert "not the one of the drilling sheet" in _compare(guide=f"{drilling.OPEN}\n{old}\n{drilling.CLOSE}")["wrong"][0]
    got = _compare(guide="| Face | Hole |\n|---|---|\n| Front | 8 mm |")
    assert not got["wrong"] and "no table made from the drilling sheet" in got["open"][0]


def test_holes_without_a_sheet_are_not_known_and_the_table_is_written_from_it(tmp_path):
    machine = read("machine.json")
    got = drilling.compare(None, read("measured.json")["holes"], read("assembly.parts.json"), machine["bom"])
    assert got["holes"] == 7 and "nobody has held the guide's holes against them" in got["open"][0]
    (tmp_path / "machine.json").write_text(json.dumps(machine))
    (tmp_path / drilling.FILE).write_text(json.dumps(SHEET))
    (tmp_path / "assembly.md").write_text("# Build it\n")
    for _ in range(2):
        assert "7 holes" in drilling.write_table(tmp_path)
    text = (tmp_path / "assembly.md").read_text()
    assert text.count(drilling.OPEN) == 1 and "| Front | 8 mm, red banana socket | 40 mm left | 20 mm |" in text and _compare(guide=text)["wrong"] == []


def test_the_holes_of_a_solid_are_measured(tmp_path):
    from hardware_splicer.outside_tools_setup import read_env_file

    python = read_env_file().get("HARDWARE_SPLICER_CAD_PYTHON")
    if not python or not Path(python).exists():
        pytest.skip("native CAD interpreter not configured")
    step = tmp_path / "box.step"
    subprocess.run([python, "-c", f"import cadquery as cq; b=cq.Workplane('XY').box(100,68,42,centered=(True,True,False)).faces('>Z').shell(-2.5); b=b.cut(cq.Workplane('XZ',origin=(-26,-30,20)).circle(4).extrude(10)); cq.Assembly(b,name='box').save({str(step)!r})"], check=True, timeout=60)
    (body,) = drilling.measure(step, python)
    hole = next(h for h in body["holes"] if h["d"] == 8)
    assert hole["axis"] == "y" and hole["at"] == [-26, None, 20] and hole["from"] == -34
