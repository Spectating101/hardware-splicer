"""A missing paper never improves a design's standing. Every file of a design is taken away in turn, wherever it lies, and the page may never say less against it."""
from __future__ import annotations

import json
import os
import shutil
import time
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from hardware_splicer import build_flow, builds, buy_check, kept_projects, papers, second_reading, work_session
from hardware_splicer.builds_api import create_builds_router

FOUND = "Blocking: 2\n\n1. **The relay may ignore the switch.** The jumper is never set.\n2. **The plug gets too little.** 3.58 V arrive.\n"
LEAD = "https://www.ruten.com.tw/item/show?22150464310873"


@pytest.fixture
def web(tmp_path, monkeypatch):
    monkeypatch.setenv("HARDWARE_SPLICER_STATE_DIR", str(tmp_path / "state"))
    monkeypatch.setenv("HARDWARE_SPLICER_AUTOSTART", "0")
    app = FastAPI()
    app.include_router(create_builds_router())
    yield TestClient(app)
    work_session.close_all()


def built(build_id, *, faults=True, ok=True, **more):
    """A finished build as it lies on the disk, with everything that can speak against it."""
    from test_splice_joins import ADAPTER, HAVE, power, record  # the join of a phone behind a converter, with nobody saying what happens when that fails

    from hardware_splicer import splice_joins

    job = builds.root() / build_id
    (job / "design").mkdir(parents=True)
    write = lambda name, value: ((job / name).parent.mkdir(parents=True, exist_ok=True), (job / name).write_text(value if isinstance(value, str) else json.dumps(value)))  # noqa: E731
    bom = [{"part_number": "PLUG-1", "item": "Female board-to-board battery plug that mates with the Xiaomi 11 Lite 5G", "qty": 1, "unit_price_ntd": 80, "source": LEAD},
           {"part_number": "BUCK-1", "item": "Step-down converter module", "qty": 1, "unit_price_ntd": 41, "source": LEAD + "1"}, {"part_number": "ADAPTER-1", "item": ADAPTER, "owned": "own-2", "origin": "salvaged"},
           {"part_number": "PHONE-1", "item": "a Xiaomi 11 Lite 5G", "owned": "own-1", "origin": "salvaged", "meets": [{"module": "main_board", "need": "power", "at": power(splice_joins.look(record(), HAVE))["by"], "by": "BUCK-1", "v": 4.2, "a": 3, "in_the_way": []}]}]
    write("design/machine.json", {"bom": bom if faults else []})
    write("design/assembly.md", "# Build it")
    if faults:
        write("splice.json", record())
        write("price_checks.json", {LEAD: {"state": "missing", "why": "the shop says so", "at": "2026-12-25"}})
        write("price_answers.json", {})
        write("readings.json", [{"at": time.time(), "by": "a fresh Claude", "blocking": 2, "of": second_reading.mark(job), "text": FOUND, "earlier": {}}])
        write("before_buying/check.json", {"at": "2026-12-25 07:39", "wrong": [{"title": "Two live heatsinks touch", "harm": "danger"}], "of": buy_check.fingerprint([job / "design", job / "edits", job / "owned.json"])})
    state = {"id": build_id, "kind": "build", "state": "running", "stage": "checking", "title": "A box", "job_dir": str(job), "request": {"goal": "Run the phone without its battery", "have": HAVE, "budget_ntd": 600},
             "started_at": time.time(), "turns": [], "tests": {"class": "supply"}, "model": "opus"}
    os.close(builds.receipts().begin(state))
    state.update(state="done", stage="finished", finished_at=time.time(), result={"ok": ok, "result": {"ok": ok, "failures": [], "report": {}}, "review": None})
    state.update(more)
    builds.receipts().save(state)
    return job


def against(web, build_id):
    """(whether it is called finished, what is held against it, whether a paper is said to be gone)"""
    b = web.get(f"/v1/builds/{build_id}").json()
    row = next(r for r in web.get("/v1/builds").json()["builds"] if r["id"] == build_id)
    buying = (web.get(f"/v1/builds/{build_id}/before-buying").json().get("check") or {}).get("wrong") or []
    gone = [p for p in b["open_points"] if p["kind"] == "papers"]
    assert row["lost"] == bool(gone) and all(p["blocks"] and p["next"] for p in gone)
    assert not gone or row["unfinished"] and b["status"]["kind"] != "finished"
    return b["status"]["kind"] == "finished", (b["reading"]["known"] or 0) + sum(p["blocks"] for p in b["open_points"] if p["kind"] != "papers") + len(buying), bool(gone)


def files_of(*folders):
    return [p for folder in folders for p in sorted(folder.rglob("*")) if p.is_file() and not any(part.startswith(".") for part in p.relative_to(folder).parts)]


def no_better_without(web, build_id, *folders):
    """Take each file away, look, and put it back. Returns the names of those whose loss is said."""
    before, said = against(web, build_id), []
    assert not before[2]
    for p in files_of(*folders):
        had = p.read_bytes()
        p.unlink()
        now = against(web, build_id)
        assert not now[0] or before[0], f"{p.name}: finished without it"
        assert now[1] >= before[1] or now[2], f"{p.name}: {before[1]} against it, {now[1]} without it, and nothing says so"
        if now[2]:
            said.append(p.name)
        p.write_bytes(had)
        assert against(web, build_id) == before, f"{p.name}: it is back and the design does not stand as before"
    return said


def test_no_file_of_a_build_makes_it_better_by_being_gone(web):
    job = built("aaaaaaaaaa01")
    finished, held, _ = against(web, "aaaaaaaaaa01")
    kinds = {p["kind"] for p in web.get("/v1/builds/aaaaaaaaaa01").json()["open_points"]}
    assert not finished and held >= 5 and kinds >= {"fault", "part", "failure"}  # two of a reader, a part nobody found, the converter's failure, the check before buying
    assert set(no_better_without(web, "aaaaaaaaaa01", job)) >= {"machine.json", "readings.json", "price_checks.json", "check.json", "splice.json"}
    shutil.move(job, job.with_name("elsewhere"))
    assert against(web, "aaaaaaaaaa01")[::2] == (False, True)  # the whole folder


def test_a_sound_build_stays_as_it_is_and_loses_its_word_with_its_design(web):
    job = built("aaaaaaaaaa02", faults=False)
    assert against(web, "aaaaaaaaaa02") == (True, 0, False)
    assert no_better_without(web, "aaaaaaaaaa02", job) == ["machine.json"]


@pytest.mark.parametrize("more", [{"ok": False}, {"stage": "stopped"}])
def test_a_design_that_failed_or_was_stopped_is_not_told_to_have_never_been_there(web, more):
    job = built("aaaaaaaaaa09", **more)
    before = web.get("/v1/builds/aaaaaaaaaa09").json()["status"]
    assert no_better_without(web, "aaaaaaaaaa09", job)
    (job / "design/machine.json").unlink()
    got = web.get("/v1/builds/aaaaaaaaaa09").json()["status"]
    assert before["kind"] != "finished" and got["kind"] == "unfinished" and "The design itself cannot be found" in got["says"] and "no design yet" not in got["says"]


def own_agents_folder(build_id, rounds=2):
    home = build_flow.handoff_folder({"id": build_id})
    for n in range(1, rounds + 1):
        (home / f"reviews/R{n}/pack").mkdir(parents=True)
        (home / f"reviews/R{n}/pack/big.txt").write_text("what the reader was given")
        (home / f"reviews/R{n}/review.json").write_text(json.dumps({"id": f"R{n}", "read": f"2026-12-24 1{n}:04:01", "by": "Gemini Neon", "design": "another", "findings": [{"id": f"R{n}-{i}", "blocking": True, "claim": c} for i, c in enumerate(("The lead is too short. It has 65 cm.", "The pump can stay on."), 1)]}))
    return home


def test_readings_in_the_folder_of_ones_own_agent_come_home_once_and_stay_there_too(web):
    job = built("aaaaaaaaaa03", faults=False, model="your own agent")
    home = own_agents_folder("aaaaaaaaaa03")
    assert against(web, "aaaaaaaaaa03")[1] >= 2
    before = files_of(home)
    assert papers.at_start() == 1 and papers.at_start() == 0
    assert sorted(p.name for p in (job / "reviews").iterdir()) == ["R1", "R2"] and not (job / "reviews/R1/pack").exists() and files_of(home) == before
    shutil.rmtree(home)
    finished, held, gone = against(web, "aaaaaaaaaa03")
    assert not finished and held >= 2 and not gone
    assert set(no_better_without(web, "aaaaaaaaaa03", job)) >= {"review.json"}  # one of two readings


def test_a_build_that_was_handed_out_and_whose_folder_is_gone_is_not_called_unread(web):
    built("aaaaaaaaaa04", faults=False, model="your own agent")
    b = web.get("/v1/builds/aaaaaaaaaa04").json()
    assert b["status"]["kind"] == "unfinished" and "The readings of this design cannot be found" in b["status"]["says"]
    assert "Nobody has read" not in b["reading"]["says"] and b["reading"]["lost"] and b["reading"]["known"] is None
    built("aaaaaaaaaa05", faults=False, model="your own agent")
    build_flow.handoff_folder({"id": "aaaaaaaaaa05"}).mkdir(parents=True)  # its folder is there, and holds no reading: nobody has read it
    assert against(web, "aaaaaaaaaa05")[::2] == (True, False) and "Nobody has read" in web.get("/v1/builds/aaaaaaaaaa05").json()["reading"]["says"]


def test_the_folder_gone_before_it_came_home_is_told(web):
    built("aaaaaaaaaa06", faults=False, model="your own agent")
    home = own_agents_folder("aaaaaaaaaa06")
    assert against(web, "aaaaaaaaaa06")[1] >= 2
    shutil.rmtree(home)
    assert against(web, "aaaaaaaaaa06")[::2] == (False, True)


def test_a_fresh_reading_of_the_whole_design_settles_what_was_lost(web):
    job = built("aaaaaaaaaa07")
    against(web, "aaaaaaaaaa07")
    (job / "readings.json").unlink()
    assert against(web, "aaaaaaaaaa07")[2]
    second_reading.record(job, job, "a fresh Claude", "Blocking: 0\n\nNothing stops it.")
    b = web.get("/v1/builds/aaaaaaaaaa07").json()
    assert not b["reading"]["lost"] and b["reading"]["known"] == 0


def test_no_file_of_a_kept_project_makes_it_better_by_being_gone(web, tmp_path):
    from test_kept_projects import GOOD, _glb
    from PIL import Image

    at = tmp_path / "lamp"
    for sub in ("pictures", "cad", "drawings"):
        (at / sub).mkdir(parents=True)
    Image.new("RGB", (100, 60)).save(at / "pictures/lamp.png")
    (at / "cad/lamp.glb").write_bytes(_glb())
    for name in ("DESIGN.md", "review.md", "drawings/arm.dxf"):
        (at / name).write_text(name)
    (at / "project.json").write_text(json.dumps(GOOD))
    kept = kept_projects.keep(at)
    job = Path(kept["job_dir"])
    (job / "before_buying").mkdir()
    (job / "before_buying/check.json").write_text(json.dumps({"at": "2026-12-25 07:39", "wrong": [{"title": "x", "harm": "stops"}], "of": "y"}))
    assert set(no_better_without(web, kept["id"], job)) == {"project.json", "check.json"}


def test_what_lies_only_on_the_desk_is_missed_and_what_was_given_up_is_not(web):
    asked = {"goal": "A box that runs an old phone without its battery", "have": [{"name": "Xiaomi 11 Lite 5G"}], "work": "session"}
    build_id = builds.start(asked)["id"]
    state = builds.receipts().get(build_id)
    s = work_session.of(state)
    s.set_up(state)
    (s.desk / "design").mkdir(exist_ok=True)
    (s.desk / "design/machine.json").write_text(json.dumps({"bom": [{"part_number": "PLUG-1", "item": "Female board-to-board battery plug that mates with the Xiaomi 11 Lite 5G", "qty": 1, "unit_price_ntd": 80, "source": LEAD}]}))
    (s.desk / "price_checks.json").write_text(json.dumps({LEAD: {"state": "missing", "why": "the shop says so", "at": "2026-12-25"}}))
    s.look(whole=True)
    (s.own / "judged.json").write_text(json.dumps({"at": time.time(), "says": "Fit: 1 fault", "faults": 1, "checks": [{"what": "Fit", "state": "faults", "says": "1 fault", "faults": ["lid runs into knob"]}], "result": None}))
    said = lambda: [p["says"] for p in web.get(f"/v1/builds/{build_id}").json()["open_points"]]  # noqa: E731
    assert any("no product is found" in x for x in said()) and not any("cannot be found" in x for x in said())
    (s.desk / "price_checks.json").unlink()  # the agent did it, or a hand on the disk: it is all one
    s.look(whole=True)
    assert any("what the shops said of its parts cannot be found" in x for x in said())
    (s.own / "judged.json").unlink()
    assert any("what HS found on the desk" in x for x in said())
    s.drop(state)
    assert not any("cannot be found" in x for x in said())


def test_a_folder_that_is_only_looked_at_gets_no_record(tmp_path, web):
    (tmp_path / "x/design").mkdir(parents=True)
    assert papers.missing({"id": "aaaaaaaaaa08", "state": "done", "job_dir": str(tmp_path / "x"), "result": {"ok": True}}) == []
    assert not (builds.root() / "receipts").exists()


STAGES = {  # how far whoever works on it has got when the person stops it and keeps what is there
    "parts only": ({"bom": [{"part_number": "NANO-V3", "item": "Arduino Nano V3.0 ATmega328P", "qty": 1}, {"part_number": "4-RELAY-5V", "item": "relay board, 4 channels, 5 V", "qty": 1}]}, {}, "It has 2 parts.", "a 3D model, the building steps and what to measure first"),
    "parts, wiring and a program": ({"controller": {"catalog_id": "nano"}, "connections": [{"from": "NANO-V3 D4", "to": "4-RELAY-5V IN1"}]}, {"firmware/box/box.ino": "void setup() {}"}, "It has 2 parts, the wiring and a program.", "a 3D model, the building steps and what to measure first"),
    "all": ({}, {"cad/assembly.step": "ISO-10303-21;", "assembly.md": "## Screw it\n\nOne screw.\n", "test_procedure.md": "Measure it."}, "", ""),
}


def test_a_design_kept_at_any_stage_is_found_and_says_what_it_has_and_what_is_missing(web, monkeypatch):
    from hardware_splicer import buildability_gate, machine_agent_loop as al, work_judge

    monkeypatch.setattr(al, "ask_shops", lambda job, design: None)
    monkeypatch.setattr(buildability_gate, "audit_design", lambda design: {"ok": False, "problems": []})
    monkeypatch.setattr(al, "run_suite", lambda job, design, **_: {"ok": False, "failures": ["kit: missing required deliverables: assembly.md"], "report": {}})
    monkeypatch.setattr(builds, "_take_picture", lambda state, journal: None)
    build_id = builds.start({"goal": "A box that switches four lamps", "have": [{"name": "old Wi-Fi router"}], "work": "session"})["id"]
    state = builds.receipts().get(build_id)
    s = work_session.of(state)
    s.set_up(state)
    ask = lambda: web.get(f"/v1/builds/{build_id}").json()  # noqa: E731
    with pytest.raises(builds.BuildError, match="nothing to keep yet"):
        work_judge.keep(s)
    assert not [p for p in ask()["open_points"] if p["kind"] == "papers"]
    machine = {}
    for stage, (more, files, has, lacks) in STAGES.items():
        machine |= more
        (s.desk / "design").mkdir(exist_ok=True)
        (s.desk / "design/machine.json").write_text(json.dumps(machine))
        for rel, text in files.items():
            (s.desk / "design" / rel).parent.mkdir(parents=True, exist_ok=True)
            (s.desk / "design" / rel).write_text(text)
        (s.desk / "splice.json").write_text(json.dumps({"made": [{"name": f"What is joined by hand, {stage}"}]}))
        (s.desk / "price_checks.json").write_text("{}")
        s.look(whole=True)
        (s.own / "judged.json").write_text(json.dumps({"at": time.time(), "says": "", "faults": 0, "checks": [], "result": None}))
        ask(), web.get("/v1/builds")  # the page is open while it is worked on: HS writes down what it sees
        work_judge.keep(s)
        end = time.time() + 20
        while ask()["state"] == "running" and time.time() < end:
            time.sleep(0.05)
        got, row = ask(), next(r for r in web.get("/v1/builds").json()["builds"] if r["id"] == build_id)
        assert got["state"] == "done" and not [p for p in got["open_points"] if p["kind"] == "papers"] and not row["lost"], stage
        assert has in got["status"]["says"] and (f"Not made yet: {lacks}." in got["status"]["says"] if lacks else "Not made yet" not in got["status"]["says"]), (stage, got["status"]["says"])
        made = web.get(f"/v1/builds/{build_id}/made").json()
        assert len(made["parts"]["rows"]) == 2 and web.get(f"/v1/builds/{build_id}/splice").json()["made"][0]["name"].endswith(stage)  # what was joined on the desk came along
    (builds.root() / build_id / "design/machine.json").unlink()
    assert [p["says"] for p in ask()["open_points"]] == ["the design itself cannot be found"]  # and what is really gone is still said to be gone


def test_nothing_is_called_untested_before_there_is_anything_to_test(web):
    build_id = builds.start({"goal": "Move a small camera to and fro along a shelf", "have": [{"name": "old Wi-Fi router"}], "work": "session"})["id"]
    s = work_session.of(builds.receipts().get(build_id))
    s.set_up(builds.receipts().get(build_id))
    (s.desk / "design").mkdir(exist_ok=True)
    kinds = lambda: [p["kind"] for p in web.get(f"/v1/builds/{build_id}").json()["open_points"]]  # noqa: E731
    for machine, untested in (({"buy_instead": {"answer": "build", "why": "Too dear."}}, False), ({"bom": [{"part_number": "NANO-V3", "item": "Arduino Nano"}]}, True)):
        (s.desk / "design/machine.json").write_text(json.dumps(machine))
        s.look(whole=True)
        assert ("main_job" in kinds()) is untested
