"""kicad-mcp-pro live edit: the session is mocked here (no KiCad, no sandbox); one test runs it for real when everything is installed."""
from __future__ import annotations

import json
import shutil
from pathlib import Path

import pytest

from hardware_splicer import engineering_toolbelt as tb
from hardware_splicer.integrations import kicad_mcp_pro as kmp

ROOT = Path(__file__).resolve().parents[1]
BOARD = ROOT / "projects/hs-bus-a/kicad/hs_bus_a.kicad_pcb"


def _fake_session(extra_text: str = '\t(gr_text "REV A" (at 135 153 0) (layer "F.SilkS") (uuid "a7cee008-1752-4b2e-9f98-7a83fa004e61"))\n'):
    """A stand-in for the live session: appends one text item to the copied board and reports the calls as made."""
    def run(work, board, calls, *, profile, timeout_s, max_chars):
        text = board.read_text(encoding="utf-8").rstrip()
        assert text.endswith(")")
        board.write_text(text[:-1] + extra_text + ")\n", encoding="utf-8")
        return {"ok": True, "calls": [{"tool": c["tool"], "ok": True, "seconds": 0.1, "text": "done"} for c in calls]}
    return run


def _patch(monkeypatch, run, drc=None):
    monkeypatch.setattr(kmp, "missing_programs", lambda: [])
    monkeypatch.setattr(kmp, "_run_session", run)
    monkeypatch.setattr(kmp, "drc_summary", drc or (lambda board, work, label: {"ok": True, "violations": 2, "by_rule": {"silk_edge_clearance": 2},
                                                                                "unconnected": 0, "parity": 0, "kicad_version": "9.0.2"}))


def _allow(tmp_path, monkeypatch):
    """The toolbelt writes only inside the project, the repository or HS's output root: make the test folder that root."""
    from hardware_splicer import state_paths

    monkeypatch.setattr(state_paths, "output_root", lambda: tmp_path)


def test_the_edit_lands_on_a_copy_and_the_original_is_untouched(tmp_path, monkeypatch):
    _patch(monkeypatch, _fake_session())
    before = BOARD.read_bytes()
    res = kmp.live_edit(BOARD, [{"tool": "pcb_add_text", "args": {"text": "REV A"}}], work_dir=tmp_path)
    assert BOARD.read_bytes() == before
    assert Path(res["edited_board"]).parent == tmp_path / "project"
    assert res["approved"] is False and res["session_ok"]
    assert [c["tool"] for c in res["calls"]] == ["pcb_add_text", "pcb_save"], "the save is appended"


def test_an_added_text_item_shows_in_the_structural_diff_and_in_the_item_kinds(tmp_path, monkeypatch):
    _patch(monkeypatch, _fake_session())
    res = kmp.live_edit(BOARD, [{"tool": "pcb_add_text", "args": {}}], work_dir=tmp_path)
    assert res["diff"]["summary"]["added"] == 1 and res["diff"]["summary"]["changed"] == 0
    assert [row["item_type"] for row in res["diff"]["changes"]] == ["text"]
    assert res["item_kinds_changed"] == {"gr_text": [0, 1]}
    assert "item_kinds_changed" in res["not_in_diff"] and "dimensions" in res["not_in_diff"]


def test_a_missing_program_is_said_not_raised_through_the_toolbelt(tmp_path, monkeypatch):
    _allow(tmp_path, monkeypatch)
    monkeypatch.setattr(kmp, "missing_programs", lambda: ["Xvfb"])
    env = tb.call("hs_kicad_live_edit", {"pcb": str(BOARD), "calls": [{"tool": "pcb_save"}], "out_dir": str(tmp_path)})
    assert not env["ok"] and "Xvfb" in env["problems"][0]
    assert "approves" in env["claim_boundary"] or "approve" in env["claim_boundary"]


def test_only_a_kicad_pcb_is_edited(tmp_path):
    with pytest.raises(kmp.KiCadMcpError):
        kmp.live_edit(ROOT / "README.md", [{"tool": "pcb_save"}], work_dir=tmp_path)


def test_an_edit_that_adds_drc_findings_is_reported_as_a_problem(tmp_path, monkeypatch):
    _allow(tmp_path, monkeypatch)
    state = {"n": 0}

    def drc(board, work, label):
        state["n"] += 1
        return ({"ok": True, "violations": 2, "by_rule": {}, "unconnected": 0, "parity": 0, "kicad_version": "9.0.2"} if state["n"] == 1 else
                {"ok": True, "violations": 6, "by_rule": {"clearance": 2}, "unconnected": 1, "parity": 0, "kicad_version": "9.0.2"})

    _patch(monkeypatch, _fake_session(), drc)
    env = tb.call("hs_kicad_live_edit", {"pcb": str(BOARD), "calls": [{"tool": "pcb_move_footprint", "args": {"reference": "D4"}}],
                                         "out_dir": str(tmp_path)})
    assert not env["ok"]
    assert any("added DRC findings" in p for p in env["problems"])
    assert env["result"]["drc_after"]["unconnected"] == 1


def test_a_failed_tool_call_is_a_problem(tmp_path, monkeypatch):
    _allow(tmp_path, monkeypatch)
    def run(work, board, calls, *, profile, timeout_s, max_chars):
        return {"ok": True, "calls": [{"tool": calls[0]["tool"], "ok": False, "error": "this server does not offer that tool in the live profile"}]}

    _patch(monkeypatch, run)
    env = tb.call("hs_kicad_live_edit", {"pcb": str(BOARD), "calls": [{"tool": "pcb_nope"}], "out_dir": str(tmp_path)})
    assert not env["ok"] and "pcb_nope" in env["problems"][0]


def test_the_session_command_is_sandboxed_without_network(tmp_path):
    cmd = kmp._sandbox(tmp_path, ["/bin/true"])
    assert cmd[0] == "bwrap" and "--unshare-net" in cmd and cmd[cmd.index("--ro-bind") + 1:cmd.index("--ro-bind") + 3] == ["/", "/"]
    assert cmd[cmd.index("--bind") + 1] == str(tmp_path), "only the work folder is writable"


def test_the_live_profile_calls_need_the_recipe_to_name_the_server_environment():
    from hardware_splicer import outside_tools_setup as ots

    recipe = ots.BY_NAME["kicad-mcp-pro"]
    assert kmp.PYTHON_ENV in recipe.env and any("kicad-mcp-pro==" in str(step) for step in recipe.steps)


@pytest.mark.skipif(bool(kmp.missing_programs()), reason="needs kicad-mcp-pro, pcbnew, Xvfb, kicad-cli and bwrap")
def test_a_real_live_edit_moves_a_footprint_and_drc_notices(tmp_path):
    res = kmp.live_edit(BOARD, [{"tool": "pcb_move_footprint", "args": {"reference": "D4", "x_mm": 148.0, "y_mm": 148.0}}], work_dir=tmp_path)
    assert res["session_ok"], res["session_error"]
    assert all(c["ok"] for c in res["calls"]), res["calls"]
    assert res["diff"]["summary"]["changed"] == 1
    assert res["drc_after"]["unconnected"] > res["drc_before"]["unconnected"]
    assert json.dumps(res)
    shutil.rmtree(tmp_path, ignore_errors=True)


def test_the_toolbelt_refuses_paths_outside_the_repository(tmp_path):
    from hardware_splicer import engineering_toolbelt as tb

    outside = tmp_path / "b.kicad_pcb"
    outside.write_text("(kicad_pcb)", encoding="utf-8")
    refused = tb._kicad_live_edit({"pcb": str(outside), "calls": [], "out_dir": str(tmp_path / "w")}, None)
    assert refused["ok"] is False and "outside" in refused["summary"]
    board = "projects/hs-bus-a/kicad/hs_bus_a.kicad_pcb"
    refused = tb._kicad_live_edit({"pcb": board, "calls": [], "out_dir": "/tmp/hs-live-edit-outside"}, None)
    assert refused["ok"] is False and "outside" in refused["summary"]
