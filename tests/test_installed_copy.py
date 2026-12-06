"""What changes when HS runs as an installed package with no repository around it."""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from hardware_splicer import engineering_toolbelt as tb

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture()
def installed(tmp_path, monkeypatch):
    """The toolbelt as it sees itself when installed: no checkout, started in the caller's own folder."""
    monkeypatch.setenv("HARDWARE_SPLICER_PROJECTS_ROOT", str(tmp_path / "projects"))
    monkeypatch.delenv("HARDWARE_SPLICER_WORKSPACE", raising=False)
    monkeypatch.setattr(tb, "IS_CHECKOUT", False)
    monkeypatch.setattr(tb, "REPO", tmp_path / "site-packages-parent")
    work = tmp_path / "work"
    work.mkdir()
    (work / "harness.json").write_text((ROOT / "examples/wiring/hs3g_b_receiver.json").read_text())
    monkeypatch.chdir(work)
    return work


def test_the_native_interpreter_is_pointed_at_the_package_this_process_runs():
    assert (tb.PACKAGE_PARENT / "hardware_splicer" / "adapter_bracket.py").is_file()


def test_an_installed_copy_reads_the_callers_file_from_the_folder_it_was_started_in(installed):
    env = tb.call("hs_harness_check", {"specification_file": "harness.json"})
    assert env["result"]["status"] == "unresolved", env["problems"]
    assert "13 unresolved of the harness's own" in env["summary"]
    outside = installed.parent / "elsewhere.json"
    outside.write_text("{}")
    refused = tb.call("hs_harness_check", {"specification_file": str(outside)})
    assert not refused["ok"] and "outside the project, the repository and the workspace" in refused["problems"][0]


def test_a_stated_workspace_is_the_one_used(installed, monkeypatch, tmp_path):
    shared = tmp_path / "shared"
    shared.mkdir()
    (shared / "h.json").write_text((installed / "harness.json").read_text())
    monkeypatch.setenv("HARDWARE_SPLICER_WORKSPACE", str(shared))
    assert tb.call("hs_harness_check", {"specification_file": "h.json"})["result"]["status"] == "unresolved"
    assert not tb.call("hs_harness_check", {"specification_file": "harness.json"})["ok"]  # the start folder no longer counts


def test_in_a_checkout_the_start_folder_is_not_a_way_in(tmp_path, monkeypatch):
    monkeypatch.delenv("HARDWARE_SPLICER_WORKSPACE", raising=False)
    (tmp_path / "x.json").write_text("{}")
    monkeypatch.chdir(tmp_path)
    env = tb.call("hs_harness_check", {"specification_file": str(tmp_path / "x.json")})
    assert not env["ok"] and "outside the project, the repository and the workspace" in env["problems"][0]
    assert tb.call("hs_harness_check", {"specification_file": "examples/wiring/hs3g_b_receiver.json"})["result"]["status"] == "unresolved"


def test_the_capability_search_says_it_needs_a_checkout(installed):
    env = tb.call("hs_capability_search", {"query": "fem screening"})
    assert not env["ok"] and "HARDWARE_SPLICER_REPO_ROOT" in env["problems"][0] and "Traceback" not in env["problems"][0]


def test_tools_that_need_nothing_from_a_repository_work_installed(installed):
    asked = tb.call("hs_measurements_needed", {"parts": [{"part_id": "fan", "origin": "salvaged"}], "needs": ["fan_mount_hole_pitch_mm"]})
    assert asked["ok"] and asked["result"]["to_measure"][0]["instrument"] == "caliper"
    pid = tb.call("hs_project_open", {"objective": "installed copy"})["result"]["project_id"]
    recorded = tb.call("hs_record_readings", {"project_id": pid, "part_id": "fan", "readings": [
        {"key": "fan_mount_hole_pitch_mm", "value": 71.5, "unit": "mm", "instrument": "caliper", "tolerance": 0.2}]})
    assert recorded["ok"]
    spec = json.loads((installed / "harness.json").read_text())
    assert tb.call("hs_harness_check", {"project_id": pid, "specification": spec})["result"]["files_in_project"]
