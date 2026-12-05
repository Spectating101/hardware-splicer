"""hs-preflight: one report from every check that can run, saying what ran, what did not and what nothing covers."""

from __future__ import annotations

import json

import pytest

from hardware_splicer import preflight


def project(tmp_path, pcb=True):
    (tmp_path / "amp.kicad_pro").write_text("{}", encoding="utf-8")
    (tmp_path / "amp.kicad_sch").write_text("(kicad_sch)", encoding="utf-8")
    (tmp_path / "power.kicad_sch").write_text("(kicad_sch)", encoding="utf-8")  # a sub-sheet
    if pcb:
        (tmp_path / "amp.kicad_pcb").write_text("(kicad_pcb)", encoding="utf-8")
    return tmp_path


SCHEMATIC = {"findings": [{"severity": "error", "rule": "led_reversed", "message": "D1 can never light", "basis": "diode polarity", "components": ["D1"]},
                          {"severity": "info", "rule": "unannotated", "message": "note", "components": []}],
             "also": {"kicad_erc": {"ran": True, "findings": [{"severity": "warning", "type": "pin_not_driven", "message": "Input pin not driven", "where": ["U1 pin 4"]}]},
                      "kicad_happy": {"ran": False, "why": "kicad-happy is not set up"}}}
PARTS = {"parts_with_codes": 3, "parts_without_codes": 1,
         "findings": [{"severity": "error", "rule": "package_mismatch", "message": "U2: footprint is SOT-23-5, C123 is SOT-23-6", "basis": "LCSC C123", "components": ["U2"]}]}
BOARD = {"violations": {"items": [{"type": "silk_overlap", "severity": "warning", "description": "Silkscreen overlap", "where": []}]},
         "unconnected_items": {"items": [{"type": "unconnected_items", "severity": "error", "description": "Missing connection", "where": ["Pad 1 of R1"]}]},
         "schematic_parity": {"items": []}}
MODEL = {"ran": True, "model": "stand-in", "counts": {"dropped_unverified": 2},
         "findings": [{"title": "Clocks swapped", "message": "BCK on SCKI", "why": "datasheet", "standing": "upheld", "components": ["U4"],
                       "connections": [{"ref": "U4", "pin": "3", "net": "/BCK"}]},
                      {"title": "HOLD floats", "message": "open", "why": "w", "standing": "disputed", "second_look": "internal pull-up", "components": ["U2"],
                       "connections": [{"ref": "U2", "pin": "7", "net": "(unconnected)"}]}]}


def steps(**over):
    base = {"schematic": lambda: SCHEMATIC, "parts": lambda: PARTS, "board": lambda: BOARD, "model": lambda: MODEL}
    return {**base, **over}


def test_the_root_sheet_is_the_one_the_project_file_names_and_the_board_is_found_beside_it(tmp_path):
    found = preflight.find_project(project(tmp_path))
    assert found["schematic"].name == "amp.kicad_sch" and found["pcb"].name == "amp.kicad_pcb"
    assert preflight.find_project(tmp_path / "amp.kicad_pro")["schematic"].name == "amp.kicad_sch"


def test_a_folder_with_no_project_file_and_several_schematics_is_refused(tmp_path):
    (tmp_path / "a.kicad_sch").write_text("x", encoding="utf-8")
    (tmp_path / "b.kicad_sch").write_text("x", encoding="utf-8")
    with pytest.raises(preflight.PreflightError):
        preflight.find_project(tmp_path)


def test_findings_are_sorted_into_stop_and_look_and_worth_a_look_with_their_source(tmp_path):
    rep = preflight.run(project(tmp_path), model_read=True, steps=steps())
    assert [(r["source"], r["title"]) for r in rep["stop_and_look"]] == [
        ("HS rules", "D1 can never light"), ("parts check (LCSC listing)", "U2: footprint is SOT-23-5, C123 is SOT-23-6"),
        ("KiCad DRC, unconnected", "Missing connection"), ("model read, upheld on a second look", "Clocks swapped")]
    assert [(r["source"], r["title"]) for r in rep["worth_a_look"]] == [
        ("KiCad ERC", "Input pin not driven"), ("KiCad DRC", "Silkscreen overlap"), ("model read, disputed", "HOLD floats")]
    assert rep["headline"] == "4 to stop and look at, 3 worth a look"
    assert "internal pull-up" in rep["worth_a_look"][2]["detail"] and "U4 pin 3 on /BCK" in rep["stop_and_look"][3]["detail"]
    assert rep["approved"] is False


def test_it_says_what_ran_what_did_not_and_why(tmp_path):
    rep = preflight.run(project(tmp_path, pcb=False), steps=steps())
    assert {r["check"]: r["found"] for r in rep["ran"]} == {"HS schematic rules": 1, "KiCad ERC": 1, "parts check (LCSC listing)": 1}
    why = {r["check"]: r["why"] for r in rep["not_run"]}
    assert why["kicad-happy"] == "kicad-happy is not set up"
    assert why["KiCad DRC with schematic parity"] == "no amp.kicad_pcb beside the schematic"
    assert "--model-read" in why["model read of the netlist"]
    assert rep["never_checked"] == preflight.NEVER_CHECKED


def test_a_check_that_raises_or_cannot_run_is_listed_and_the_others_still_run(tmp_path):
    def broken():
        raise RuntimeError("kicad-cli not found")

    rep = preflight.run(project(tmp_path), model_read=True,
                        steps=steps(schematic=broken, model=lambda: {"ran": False, "why": "no model answered (claude_cli_usage_limit)"}))
    why = {r["check"]: r["why"] for r in rep["not_run"]}
    assert why["HS schematic rules"] == "RuntimeError: kicad-cli not found"
    assert "claude_cli_usage_limit" in why["model read of the netlist"]
    assert [r["check"] for r in rep["ran"]] == ["parts check (LCSC listing)", "KiCad DRC with schematic parity"]


def test_a_parts_check_that_compared_nothing_is_not_counted_as_run(tmp_path):
    rep = preflight.run(project(tmp_path), steps=steps(parts=lambda: {"parts_with_codes": 0, "parts_without_codes": 9, "findings": []}))
    assert "parts check (LCSC listing)" not in [r["check"] for r in rep["ran"]]
    assert any("no part carries an LCSC code" in r["why"] for r in rep["not_run"])


def test_an_empty_result_never_says_the_board_is_good(tmp_path):
    clean = steps(schematic=lambda: {"findings": [], "also": {}}, parts=lambda: {"parts_with_codes": 2, "findings": []},
                  board=lambda: {"violations": {"items": []}, "unconnected_items": {"items": []}, "schematic_parity": {"items": []}})
    rep = preflight.run(project(tmp_path), steps=clean)
    text = preflight.markdown(rep)
    assert rep["stop_and_look"] == [] and "not a statement that the board is right" in rep["headline"]
    for word in ("passed", "PASS", "board is approved", "ready to order", "looks good", "no problems"):
        assert word not in text


def test_the_report_is_written_as_markdown_and_json(tmp_path):
    out = tmp_path / "out"
    rep = preflight.run(project(tmp_path), model_read=True, out_dir=out, steps=steps())
    assert rep["files"] == ["preflight.md", "preflight.json"]
    text = (out / "preflight.md").read_text(encoding="utf-8")
    assert "## Stop and look (4)" in text and "## What no check here covers" in text and "1. **D1 can never light** (D1)" in text
    saved = json.loads((out / "preflight.json").read_text(encoding="utf-8"))
    assert saved["raw"]["parts"]["parts_with_codes"] == 3 and saved["approved"] is False


def test_the_command_refuses_a_path_with_no_schematic(tmp_path, capsys):
    assert preflight.main([str(tmp_path / "nothing.kicad_sch")]) == 2
    assert "no schematic" in capsys.readouterr().err
    assert preflight.main([]) == 2
