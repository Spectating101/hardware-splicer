"""The playback holds what HS's simulation computed and nothing else: true moments, named bodies, and what was not simulated by name."""
from __future__ import annotations

import json
import shutil

import pytest

from hardware_splicer import behaviour_checks as bc, firmware_compile, firmware_sim, playback
from tests.behaviour_cases import BOM, CASES

needs_sim = pytest.mark.skipif(firmware_sim.harness_path() is None or firmware_compile.cli_path() is None, reason="simavr harness or arduino-cli missing")
PARTS = {"schema": "hardware_splicer.machine_model.v1", "model": "assembly.step", "moves": ["cat"], "parts": [
    {"name": "pump_body", "bom": "PART-1", "label": "pump_body_stand-in", "count": 2}, {"name": "pump_hose", "bom": "PART-1"}, {"name": "red_lamp", "bom": "LAMP-1"}, {"name": "box", "bom": "BOX-1"}, {"name": "cat"}]}


def folder(tmp_path, name="plant waterer", broken=None, bind=None, parts=PARTS):
    """A job folder of one of the known machines, with its right or a broken firmware."""
    c = json.loads(json.dumps({k: CASES[name][k] for k in ("signals", "rules", "machine")}))
    text = CASES[name]["sketch"]
    if broken:
        old, new = next(m[1:3] for m in CASES[name]["mutants"] if m[0] == broken)
        text = text.replace(old, new)
    for signal, more in (bind if bind is not None else {"pump": {"part_number": "PART-1"}, "warning": {"part_number": "LAMP-1"}}).items():
        c["machine"]["function"]["behaviour"]["signals"][signal].update(more)
    fw = tmp_path / "design/firmware/fw/fw.ino"
    fw.parent.mkdir(parents=True)
    fw.write_text(text)
    (tmp_path / "design/machine.json").write_text(json.dumps({"name": name, **c["machine"], "bom": [*BOM, {"part_number": "LAMP-1"}, {"part_number": "BOX-1"}]}))
    (tmp_path / "function_spec.json").write_text(json.dumps(bc.make_spec(c["signals"], c["rules"])))
    if parts:
        (tmp_path / "design/cad").mkdir()
        (tmp_path / "design/cad/assembly.parts.json").write_text(json.dumps(parts))
    return tmp_path


def at(track, t):
    """What a step track says at a moment."""
    return [v for s, v in track["steps"] if s <= t + 1e-9][-1]


@needs_sim
def test_every_rule_is_played_with_its_bodies_and_the_rest_is_named_as_not_simulated(tmp_path):
    got = playback.write(folder(tmp_path))
    assert got["ran"] and [r["result"] for r in got["rules"]] == ["passed"] * 4 and not any(r["faults"] for r in got["runs"])
    assert got["signals"]["pump"]["bodies"] == ["pump_body", "pump_hose"] and got["signals"]["pump"]["from"] == "firmware" and got["signals"]["pump"]["body"] == "acts"
    assert got["signals"]["reservoir"]["from"] == "world" and got["signals"]["reservoir"]["basis"] == ["2 L"] and got["signals"]["reservoir"]["no_body"] == "the design names no part for it"
    away = {b["name"]: b["why"] for b in got["not_simulated"]["bodies"]}
    assert set(away) == {"box", "cat"} and "computes no place" in away["cat"]
    assert not {"position", "moved", "motion"} & set(json.dumps(got).replace('"', " ").split())
    assert playback.kept(tmp_path)["older"] is False


@needs_sim
def test_a_fault_stands_at_the_moment_it_was_computed_and_on_the_part_that_broke_the_rule(tmp_path):
    got = playback.write(folder(tmp_path, broken="runs the pump dry"))
    never = next(r["id"] for r in got["rules"] if "never" in r["says"].lower() or r["id"] == "r4")
    hits = [(run, f) for run in got["runs"] for f in run["faults"] if f["rule"] == never]
    assert hits and next(r for r in got["rules"] if r["id"] == never)["result"] == "failed"
    for run, f in hits:
        assert "pump_body" in f["bodies"] and at(run["tracks"]["pump"], f["t"]) == 1  # the pump really runs then
        line = run["tracks"]["reservoir"]["line"]
        near = min(line, key=lambda p: abs(p[0] - f["t"]))
        assert near[1] < 10.5  # and the reservoir really is under its 10 %


@needs_sim
def test_what_never_came_is_a_fault_when_its_time_was_up(tmp_path):
    got = playback.write(folder(tmp_path, broken="no warning"))
    failed = [r for r in got["rules"] if r["result"] == "failed"]
    assert [r["id"] for r in failed] == ["r3"]
    run = got["runs"][failed[0]["played"][0]]
    fault = next(f for f in run["faults"] if f["rule"] == "r3")
    assert "not seen within" in fault["says"] and 0 < fault["t"] <= run["seconds"] and "red_lamp" in fault["bodies"]
    assert run["tracks"]["warning"]["steps"] == [[0.0, 0]]


@needs_sim
def test_the_verdict_is_the_one_of_the_tests(tmp_path):
    home = folder(tmp_path, broken="never stops")
    spec, design, mj = playback.home_of(home)
    fails, report = bc.check(spec, design, mj, mj["bom"])
    got = playback.make(spec, design, mj)
    assert fails and [(r["id"], r["result"]) for r in got["rules"]] == [(r["id"], r["result"]) for r in report["rules"]]
    assert {f["rule"] for run in got["runs"] for f in run["faults"]} == {r["id"] for r in report["rules"] if r["result"] == "failed"}


@needs_sim
def test_time_that_was_jumped_over_is_marked(tmp_path):
    got = playback.write(folder(tmp_path, "egg incubator", bind={}))
    jumped = [run for run in got["runs"] if run.get("skipped")]
    assert jumped, "a rule of every four hours is run in time-lapse"
    for run in jumped:
        assert all(b - a > playback.SKIPPED_S for a, b in run["skipped"]) and run["skipped"][-1][1] <= run["seconds"]


@needs_sim
def test_a_changed_design_makes_the_file_older(tmp_path):
    home = folder(tmp_path)
    playback.write(home)
    fw = home / "design/firmware/fw/fw.ino"
    fw.write_text(fw.read_text() + "\n// changed\n")
    assert playback.kept(home)["older"] is True


def test_where_nothing_can_be_simulated_there_are_no_tracks(tmp_path):
    home = folder(tmp_path)
    mj = json.loads((home / "design/machine.json").read_text())
    del mj["function"]
    (home / "design/machine.json").write_text(json.dumps(mj))
    got = playback.write(home)
    assert got["bodies"]["pump_body"] == {"label": "pump_body_stand-in", "count": 2, "bom": "PART-1"} and got["bodies"]["cat"]["label"] == "cat"
    assert not got["ran"] and got["why"] and got["runs"] == [] and {b["why"] for b in got["not_simulated"]["bodies"]} == {"nothing was simulated"}
    assert playback.kept(tmp_path / "nowhere") is None
    inner = tmp_path / "project"  # as the app keeps it: one folder further in, and without the rules
    shutil.copytree(home / "design", inner / "design/design")
    shutil.copy2(home / playback.FILE, inner)
    assert playback.kept(inner)["older"] is False
    (inner / "design/design/machine.json").write_text("{}")
    assert playback.kept(inner)["older"] is True
    with pytest.raises(ValueError, match="function_spec.json is not in this folder"):
        playback.write(tmp_path / "nowhere")


def test_the_page_gets_the_kept_file_or_why_there_is_none(tmp_path, monkeypatch, capsys):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from hardware_splicer import agent_job_cli, builds_api

    monkeypatch.setenv("HARDWARE_SPLICER_AUTOSTART", "0")
    monkeypatch.setenv("HARDWARE_SPLICER_STATE_DIR", str(tmp_path / "state"))
    home = folder(tmp_path / "job")
    monkeypatch.setattr(builds_api, "_job", lambda build_id: home)
    app = FastAPI()
    app.include_router(builds_api.create_builds_router())
    ask = lambda: TestClient(app).get("/v1/builds/aaaaaaaaaa01/playback").json()  # noqa: E731
    assert ask() == {"ran": False, "why": "HS has kept no run of this design"}
    mj = json.loads((home / "design/machine.json").read_text())
    del mj["function"]  # so that the command has nothing to simulate and is quick
    (home / "design/machine.json").write_text(json.dumps(mj))
    assert agent_job_cli.main(["playback", "--job", str(home)]) == 0 and "Nothing was simulated" in capsys.readouterr().out
    assert ask()["ran"] is False and ask()["schema"] == playback.SCHEMA and ask()["older"] is False
    (home / playback.FILE).write_text("{torn")
    assert "HS's own check of the playback broke" in ask()["broke"]


def test_a_body_the_model_does_not_have_is_not_made_up():
    hw = {"outputs": {"pump": {}}, "events": {}, "quantities": {}, "states": {}, "flows": [], "told": {}}
    spec = {"signals": {"pump": {"kind": "output", "what": "the pump"}}}
    mj = {"function": {"behaviour": {"signals": {"pump": {"part_number": "PART-1", "bodies": ["pump_body", "ghost"]}}}}}
    signals, odd = playback._signals(spec, hw, mj, PARTS["parts"])
    assert signals["pump"]["bodies"] == ["pump_body"] and odd == ["pump: the model has no body called ghost"]


def test_a_thinned_curve_stays_near_what_was_computed():
    points = [(i / 100, 100 * 2.718 ** (-i / 300)) for i in range(2000)]
    thin = playback._thin(points, 0.4)
    assert len(thin) < 40 and thin[0][0] == 0 and thin[-1][0] == 19.99
    for t, v in points[::37]:
        i = max(k for k, p in enumerate(thin) if p[0] <= t + 1e-9)
        (t0, v0), (t1, v1) = thin[i], thin[min(i + 1, len(thin) - 1)]
        assert abs(v - (v0 + (v1 - v0) * (t - t0) / (t1 - t0) if t1 > t0 else v0)) <= 0.41
    assert playback._settled([[0.0, 0], [2.0, 1], [2.002, 0], [2.004, 1], [5.0, 0]]) == [[0.0, 0], [2.0, 1], [5.0, 0]]
