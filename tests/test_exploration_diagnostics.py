"""A scenario that cannot clear because CadQuery is unusable must say so, not only "claimable=False"."""

import importlib.util
import json
import stat
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture(scope="module")
def harness(tmp_path_factory):
    out = tmp_path_factory.mktemp("exploration")
    with pytest.MonkeyPatch.context() as patch:
        patch.setenv("HARDWARE_SPLICER_EXPLORATION_OUT", str(out))
        spec = importlib.util.spec_from_file_location("exploration_test_under_test", ROOT / "scripts" / "exploration_test.py")
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
    return module


def _python(tmp_path, *, exit_code, stderr=""):
    script = tmp_path / "fake-python"
    script.write_text(f"#!/bin/sh\necho '{stderr}' >&2\nexit {exit_code}\n", encoding="utf-8")
    script.chmod(script.stat().st_mode | stat.S_IXUSR)
    return script


def _result(tmp_path, *, compile_ok=True, claimable=False, blockers=()):
    path = tmp_path / "SCENARIO_RESULT.json"
    authority = {"claimable": claimable, "blockers": None if blockers is None else list(blockers)}
    path.write_text(json.dumps({"compile_ok": compile_ok, "project_authority": authority}), encoding="utf-8")
    return path


def _proc(code):
    return subprocess.CompletedProcess(args=[], returncode=code, stdout="", stderr="")


def test_a_failing_scenario_names_the_cadquery_import_error(harness, tmp_path, monkeypatch):
    monkeypatch.setenv("SPLICER3D_PYTHON", str(_python(tmp_path, exit_code=1, stderr="ImportError: libGL.so.1: cannot open shared object file")))
    ok, detail = harness._scenario_passes(Path("closed_pan_tilt_mechatronics_project.json"), _result(tmp_path), _proc(1))
    assert not ok
    assert "compile_ok=True claimable=False exit=1" in detail
    assert "cannot import cadquery: ImportError: libGL.so.1: cannot open shared object file" in detail


def test_a_failing_scenario_adds_nothing_when_cadquery_imports(harness, tmp_path, monkeypatch):
    monkeypatch.setenv("SPLICER3D_PYTHON", str(_python(tmp_path, exit_code=0)))
    ok, detail = harness._scenario_passes(Path("some_scenario.json"), _result(tmp_path), _proc(1))
    assert not ok
    assert detail == "compile_ok=True claimable=False exit=1"


def test_a_passing_scenario_is_not_probed(harness, tmp_path, monkeypatch):
    monkeypatch.setenv("SPLICER3D_PYTHON", str(tmp_path / "does-not-exist"))
    ok, detail = harness._scenario_passes(Path("some_scenario.json"), _result(tmp_path, claimable=True), _proc(0))
    assert ok
    assert detail == "compile_ok=True claimable=True exit=0"


def _held(harness, name, *, drop=(), add=(), numbers=None):
    blockers = [b for b in sorted(harness.HELD_SCENARIOS[name]) if not any(words in b for words in drop)] + list(add)
    if numbers:
        blockers = [b.replace("#", numbers) for b in blockers]
    return blockers


ROVER = Path("rover_project.json")
PAN_TILT = Path("closed_pan_tilt_mechatronics_project.json")


def test_a_scenario_held_by_exactly_its_recorded_blockers_passes(harness, tmp_path):
    ok, detail = harness._scenario_passes(ROVER, _result(tmp_path, blockers=_held(harness, "rover_project", numbers="1")), _proc(1))
    assert ok and detail.startswith("held as recorded")
    blockers = _held(harness, "closed_pan_tilt_mechatronics_project", numbers="5000")
    assert any("fails KiCad DRC: 5000 error(s)" in b for b in blockers), "a changed count is the same blocker"
    ok, _ = harness._scenario_passes(PAN_TILT, _result(tmp_path, blockers=blockers), _proc(1))
    assert ok


def test_a_held_scenario_with_a_new_blocker_fails_and_names_it(harness, tmp_path, monkeypatch):
    monkeypatch.setenv("SPLICER3D_PYTHON", str(_python(tmp_path, exit_code=0)))
    new = "robotics simulation: Available wheel speed 220.0 rpm cannot reach required 734.6 rpm."
    ok, detail = harness._scenario_passes(ROVER, _result(tmp_path, blockers=_held(harness, "rover_project", add=[new])), _proc(1))
    assert not ok
    assert "held, but not as recorded" in detail and "new: ['robotics simulation: Available wheel speed # rpm" in detail


def test_a_held_scenario_with_a_blocker_gone_fails_and_names_it(harness, tmp_path, monkeypatch):
    monkeypatch.setenv("SPLICER3D_PYTHON", str(_python(tmp_path, exit_code=0)))
    blockers = _held(harness, "closed_pan_tilt_mechatronics_project", drop=["fails KiCad DRC"])
    ok, detail = harness._scenario_passes(PAN_TILT, _result(tmp_path, blockers=blockers), _proc(1))
    assert not ok and "gone: [" in detail and "fails KiCad DRC" in detail


def test_a_held_scenario_that_did_not_compile_or_exited_oddly_fails(harness, tmp_path, monkeypatch):
    monkeypatch.setenv("SPLICER3D_PYTHON", str(_python(tmp_path, exit_code=0)))
    blockers = _held(harness, "rover_project")
    ok, _ = harness._scenario_passes(ROVER, _result(tmp_path, compile_ok=False, blockers=blockers), _proc(1))
    assert not ok
    ok, _ = harness._scenario_passes(ROVER, _result(tmp_path, blockers=blockers), _proc(2))
    assert not ok
    ok, _ = harness._scenario_passes(ROVER, _result(tmp_path, blockers=None), _proc(1))
    assert not ok


def test_a_held_scenario_that_turns_claimable_fails_until_someone_takes_it_off_the_list(harness, tmp_path):
    ok, detail = harness._scenario_passes(ROVER, _result(tmp_path, claimable=True), _proc(0))
    assert not ok and "check what cleared it" in detail


def test_the_held_list_names_only_positive_scenarios_that_still_ask_for_a_production_release(harness):
    for name in harness.HELD_SCENARIOS:
        scenario = json.loads((ROOT / "examples" / "scenarios" / f"{name}.json").read_text(encoding="utf-8"))
        assert scenario["expected"]["minimum_authority_level"] == "production_robotics_project_release"
        assert scenario["expected"]["mechanical_release"] is True and scenario["acceptance"]["allowed_blockers"] == 0
        assert not scenario.get("negative_test") and "bad" not in name, "a negative test is judged by the rule below, not held"
