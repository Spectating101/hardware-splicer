"""hs-preflight: one report from every check that can run, saying what ran, what did not and what nothing covers."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from hardware_splicer import preflight

RECEIVER_EXAMPLE = Path(__file__).resolve().parents[1] / "examples" / "wiring" / "hs3g_b_receiver.json"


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


def test_harness_runs_with_project_and_extends_never_checked(tmp_path):
    rep = preflight.run(project(tmp_path), harness=RECEIVER_EXAMPLE, steps=steps())
    assert rep["approved"] is False
    assert rep["harness"] == "hs3g_b_receiver.json"
    wiring = next(r for r in rep["ran"] if r["check"] == "wiring harness")
    assert wiring["found"] > 0
    assert wiring["counts"]["endpoints"] == 2 and wiring["counts"]["wires"] == 4
    assert wiring["counts"]["unresolved"] > 0
    assert any(r["source"] == "wiring harness" for r in rep["worth_a_look"])
    assert len(rep["never_checked"]) > len(preflight.NEVER_CHECKED)
    assert rep["never_checked"][:len(preflight.NEVER_CHECKED)] == preflight.NEVER_CHECKED
    text = preflight.markdown(rep)
    assert "# Preflight: amp.kicad_sch + hs3g_b_receiver.json" in text
    assert "- wiring harness:" in text


def test_missing_or_invalid_harness_is_listed_under_not_run_without_failing_other_steps(tmp_path):
    rep = preflight.run(project(tmp_path), harness=tmp_path / "missing.json", steps=steps())
    assert any(r["check"] == "HS schematic rules" for r in rep["ran"])
    why = {r["check"]: r["why"] for r in rep["not_run"]}
    assert "wiring harness" in why and "FileNotFoundError" in why["wiring harness"]
    assert rep["approved"] is False

    bad = tmp_path / "bad.json"
    bad.write_text("{not json", encoding="utf-8")
    rep2 = preflight.run(project(tmp_path), harness=bad, steps=steps())
    assert any(r["check"] == "HS schematic rules" for r in rep2["ran"])
    assert "wiring harness" in {r["check"] for r in rep2["not_run"]}


def test_folder_with_no_kicad_files_runs_harness_and_cli_flag_works(tmp_path, capsys):
    rep = preflight.run(tmp_path, harness=RECEIVER_EXAMPLE)
    assert rep["schematic"] is None and rep["harness"] == "hs3g_b_receiver.json"
    assert rep["approved"] is False
    assert [r["check"] for r in rep["ran"]] == ["wiring harness"]
    assert {"HS schematic rules", "parts check (LCSC listing)", "KiCad DRC with schematic parity"} <= {
        r["check"] for r in rep["not_run"]
    }
    assert len(rep["never_checked"]) > len(preflight.NEVER_CHECKED)
    text = preflight.markdown(rep)
    assert "# Preflight: hs3g_b_receiver.json" in text and "# Preflight: None" not in text

    assert preflight.main([str(tmp_path), "--harness", str(RECEIVER_EXAMPLE), "--json"]) == 0
    cli_rep = json.loads(capsys.readouterr().out)
    assert [r["check"] for r in cli_rep["ran"]] == ["wiring harness"]
    assert len(cli_rep["never_checked"]) > len(preflight.NEVER_CHECKED)
    assert cli_rep["approved"] is False


def test_blocked_harness_issue_goes_to_stop_and_look(tmp_path):
    harness_file = tmp_path / "shorted.json"
    harness_file.write_text(json.dumps({
        "description": "Shorted supply to ground",
        "endpoints": [
            {"endpoint_id": "supply", "material_id": "supply", "contract": {
                "manufacturer": "Fixture", "mpn": "SUPPLY-5V", "pin_view": "front",
                "pins": [{"pin_id": "1", "role": "power_out", "reference_pin": "2",
                          "voltage": {"minimum": "4.9", "maximum": "5.1"}, "current_a": "2"},
                         {"pin_id": "2", "role": "ground"}],
            }},
            {"endpoint_id": "load", "material_id": "load", "contract": {
                "manufacturer": "Fixture", "mpn": "LOAD-5V", "pin_view": "front",
                "pins": [{"pin_id": "1", "role": "power_in", "reference_pin": "2",
                          "voltage": {"minimum": "4.75", "maximum": "5.25"}, "current_a": "0.5"},
                         {"pin_id": "2", "role": "ground"}],
            }},
        ],
        "wires": [
            {"wire_id": "short", "material_id": "wire", "start": {"endpoint_id": "supply", "pin_id": "1"},
             "end": {"endpoint_id": "load", "pin_id": "2"}, "length_m": "0.2",
             "contract": {"manufacturer": "Fixture", "mpn": "WIRE-22", "gauge_awg": 22,
                          "ampacity_a": "1", "insulation_voltage_v": "30"}},
        ],
    }), encoding="utf-8")
    rep = preflight.run(tmp_path, harness=harness_file)
    assert any(r["source"] == "wiring harness" and "incompatible_pin_roles" in r["title"] for r in rep["stop_and_look"])
    assert any(r["source"] == "wiring harness" for r in rep["worth_a_look"])
    assert rep["approved"] is False


def test_harness_rows_are_the_harness_own_issues_and_what_is_never_assessed_is_said_once():
    report = preflight.run(None, harness=Path(__file__).resolve().parents[1] / "examples/wiring/hs3g_b_receiver.json")
    titles = [row["title"] for row in report["worth_a_look"]]
    assert len(titles) == 13 and any(title.startswith("wire_gauge_missing") for title in titles)
    assert not any("material_assessment" in title or "contract_source_unbound" in title for title in titles)
    assert any("Materials were not assessed" in line for line in report["never_checked"])
    assert report["approved"] is False


def test_a_clean_harness_alone_does_not_read_as_nothing_found(tmp_path):
    from tests.test_harness_check import _clean_power_harness

    path = tmp_path / "clean.json"
    path.write_text(json.dumps(_clean_power_harness()))
    report = preflight.run(None, harness=path)
    assert report["stop_and_look"] == [] and report["worth_a_look"] == []
    assert "stays unresolved" in report["headline"] and "board or harness" in report["headline"]
    step = next(r for r in report["ran"] if r["check"] == "wiring harness")
    assert step["status"] == "unresolved" and step["counts"]["blocked"] == step["counts"]["unresolved"] == 0
    assert step["counts"]["not_assessed_by_a_standalone_check"] == 8 and "not assessed" in step["note"]


def test_a_harness_that_is_not_a_file_fails_when_it_is_all_there_is(tmp_path):
    with pytest.raises(preflight.PreflightError, match="not a harness file"):
        preflight.run(None, harness=tmp_path)
    assert preflight.main(["--harness", str(tmp_path / "missing.json")]) == 2


def test_model_read_schematic_only_finding_goes_to_worth_a_look_with_board_check_details(tmp_path):
    model_with_board = {
        "ran": True,
        "model": "stand-in",
        "board_checked": True,
        "board": "amp.kicad_pcb",
        "counts": {"reported": 2, "upheld": 1, "disputed": 0, "schematic_only": 1, "dropped_unverified": 0},
        "findings": [
            {
                "title": "Clocks swapped",
                "message": "BCK on SCKI",
                "why": "datasheet",
                "standing": "upheld",
                "components": ["U4"],
                "connections": [{"ref": "U4", "pin": "3", "net": "/BCK"}],
                "board_check": {"status": "board agrees", "details": ["1 cited connection matches on the board."]},
            },
            {
                "title": "Jack footprint wrong",
                "message": "J1 drawn with resistor footprint",
                "why": "needs four pads",
                "standing": "schematic only",
                "second_look": "as stated",
                "components": ["J1"],
                "connections": [{"ref": "J1", "pin": "1", "net": "GND"}],
                "board_check": {
                    "status": "board differs",
                    "details": [
                        "J1 footprint differs: schematic has Resistor_SMD:R_0603; board has Connector_Audio:Jack_4pin"
                    ],
                },
            },
        ],
    }
    rep = preflight.run(project(tmp_path), model_read=True, steps=steps(model=lambda: model_with_board))
    stop_titles = [r["title"] for r in rep["stop_and_look"]]
    assert "Clocks swapped" in stop_titles
    assert not any("Jack footprint wrong" in t for t in stop_titles)
    row = next(r for r in rep["worth_a_look"] if r["title"] == "Schematic only: Jack footprint wrong")
    assert row["source"] == "model read, schematic only"
    assert "schematic has Resistor_SMD:R_0603; board has Connector_Audio:Jack_4pin" in row["detail"]
    assert "A second look disputed it" not in row["detail"]
    model_ran = next(r for r in rep["ran"] if r["check"] == "model read of the netlist")
    assert "1 moved to schematic only by the board check" in model_ran["note"]


def test_preflight_passes_adjacent_pcb_to_model_read(tmp_path, monkeypatch):
    from hardware_splicer import kicad_model_review as kmr

    seen = []

    def fake_review(sch, board_path=None, **kwargs):
        seen.append((sch, board_path))
        return {"ran": True, "model": "stand-in", "board_checked": board_path is not None,
                "counts": {"dropped_unverified": 0, **({"schematic_only": 0} if board_path else {})}, "findings": []}

    monkeypatch.setattr(kmr, "review_schematic", fake_review)
    only_non_model = {k: v for k, v in steps().items() if k != "model"}
    preflight.run(project(tmp_path, pcb=True), model_read=True, steps=only_non_model)
    assert seen[-1] == ((tmp_path / "amp.kicad_sch").resolve(), (tmp_path / "amp.kicad_pcb").resolve())

    no_pcb_dir = tmp_path / "no_pcb"
    no_pcb_dir.mkdir()
    preflight.run(project(no_pcb_dir, pcb=False), model_read=True, steps=only_non_model)
    assert seen[-1] == ((no_pcb_dir / "amp.kicad_sch").resolve(), None)


def test_a_settled_finding_is_sorted_by_its_verdict(tmp_path):
    def finding(title, verdict):
        return {"title": title, "message": "m", "why": "w", "standing": "upheld", "components": ["U1"],
                "connections": [{"ref": "U1", "pin": "1", "net": "VCC"}],
                "settled": {"verdict": verdict, "why": "1 of 1 quoted sources verified by HS",
                            "sources": [{"url": "https://maker.example/ds.pdf", "quote": "pin 1 is VCC", "verified": True}]}}
    res = {"ran": True, "findings": [finding("A", "confirmed defect"), finding("B", "not a defect"),
                                     finding("C", "unconfirmed"), finding("D", "harmless by design")], "counts": {}}
    rows = preflight._model_rows(res)
    stop = [r["title"] for r in rows if r["tier"] == "stop"]
    look = [r["title"] for r in rows if r["tier"] == "look"]
    assert stop == ["Confirmed defect: A", "C"]
    assert look == ["Not a defect: B", "Harmless by design: D"]
    assert 'https://maker.example/ds.pdf: "pin 1 is VCC"' in rows[0]["detail"]



def test_a_margin_is_worth_a_look_with_its_bench_check_and_a_failed_bench_check_stops_the_board():
    def finding(title, verdict, standing="upheld", **extra):
        return {"title": title, "message": "m", "why": "w", "standing": standing, "components": ["U1"],
                "connections": [{"ref": "U1", "pin": "1", "net": "VCC"}],
                "settled": {"verdict": verdict, "why": "w", "sources": [], **extra}}
    check = {"setup": "full load", "measure": "BOOT on a scope", "pass_if": "above 4.5 V", "status": "proposed by the agent; not run"}
    res = {"ran": True, "counts": {}, "findings": [
        finding("M", "reduced margin", margin={"board_value": "10 nF", "recommended": "0.1 uF"}, bench_check=check),
        finding("B", "decide on the bench", bench_check=check), finding("Bd", "decide on the bench", standing="disputed"),
        finding("F", "failed on the bench")]}
    rows = preflight._model_rows(res)
    tiers = {r["title"]: r["tier"] for r in rows}
    assert tiers == {"Reduced margin: M": "look", "Decide on the bench: B": "stop", "Decide on the bench: Bd": "look",
                     "Failed on the bench: F": "stop"}
    assert "recommended 0.1 uF" in rows[0]["detail"] and "pass if above 4.5 V" in rows[0]["detail"]


def test_what_hs_confirmed_comes_first_with_the_tools_that_saw_it(tmp_path):
    (tmp_path / "b.kicad_pro").write_text("{}")
    (tmp_path / "b.kicad_sch").write_text("(kicad_sch)")
    line = {"tier": "stop", "rule": "feedback_open", "says": "U6 feedback pin 5 has no resistor", "pins": [["U6", "5"]], "nets": [], "found_by": ["HS netlist reader", "akcli"]}
    steps = {"schematic": lambda: {"findings": [{"severity": "error", "message": "older", "components": ["U1"]}], "also": {}}, "parts": lambda: {"ran": False, "why": "x"},
             "circuit": lambda: {"lines": [line, {**line, "tier": "note"}], "not_run": [{"check": "pcbkit", "why": "not set up"}]}}
    report = preflight.run(tmp_path, steps=steps)
    assert [r["title"] for r in report["stop_and_look"]] == ["U6 feedback pin 5 has no resistor", "older"]
    assert report["stop_and_look"][0]["source"] == "HS netlist reader, akcli"
    assert {"check": "pcbkit", "why": "not set up"} in report["not_run"]
