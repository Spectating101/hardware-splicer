"""Brief check: a requirement counts only with the brief's own words and a part the design has."""
from __future__ import annotations

import json

from hardware_splicer import brief_check

BRIEF = "Spring-lever quick terminals for the solar panel (2-way).\nShow charge status (charging, finished).\nBoard outline 54 mm x 38 mm."
SPEC = {"name": "t", "parts": [{"ref": "J1", "value": "PANEL", "lib_id": "Connector_Generic:Conn_01x02",
                                "footprint": "TerminalBlock_Phoenix:MKDS", "fields": {"MPN": "1715721"}},
                               {"ref": "D5", "value": "red", "lib_id": "Device:LED", "footprint": "LED_SMD:LED_0603_1608Metric"}],
        "nets": {"VIN": ["J1.1"], "CHRG": ["D5.1"]}, "board": {"outline_mm": [100, 100, 154, 138], "net_currents_a": {"VIN": 2}}}


def _ask(rows):
    return lambda prompt: {"ok": True, "content": json.dumps({"requirements": rows}), "model": "fake"}


def test_the_digest_carries_parts_nets_outline_and_currents():
    text = brief_check.digest(SPEC)
    assert "J1 | PANEL | Connector_Generic:Conn_01x02 | TerminalBlock_Phoenix:MKDS | 1715721" in text
    assert "VIN: J1.1" in text and "54 x 38 mm" in text and "VIN 2" in text


def test_a_changed_part_type_keeps_the_design_open():
    res = brief_check.check(BRIEF, SPEC, ask=_ask([
        {"quote": "Spring-lever quick terminals for the solar panel", "requirement": "spring terminals", "status": "not_met",
         "parts": ["J1"], "why": "J1 is a screw terminal"},
        {"quote": "Show charge status (charging, finished)", "requirement": "status LEDs", "status": "met", "parts": ["D5"], "why": "LED"}]))
    assert res["ran"] and not res["ok"] and res["counts"] == {"met": 1, "not_met": 1, "cannot_tell": 0, "dropped_unverified": 0}
    assert res["requirements"][0]["status"] == "not_met"  # open rows first


def test_invented_requirements_and_parts_do_not_count():
    res = brief_check.check(BRIEF, SPEC, ask=_ask([
        {"quote": "The board must survive 100 V surges", "requirement": "surge", "status": "not_met", "parts": [], "why": ""},
        {"quote": "Show charge status (charging, finished)", "requirement": "status", "status": "met", "parts": ["D99"], "why": ""},
        {"quote": "board outline 54 mm x 38 mm", "requirement": "size", "status": "met", "parts": ["BOARD", "U7"], "why": ""}]))
    assert [d["why"] for d in res["dropped"]] == ["the quoted words are not in the brief"]
    by = {r["requirement"]: r for r in res["requirements"]}
    assert by["status"]["status"] == "cannot_tell" and by["status"]["downgraded"]
    assert by["size"]["status"] == "met" and by["size"]["parts"] == ["BOARD"] and by["size"]["parts_not_in_design"] == ["U7"]


def test_no_answer_or_a_wrong_reply_is_not_a_pass():
    assert brief_check.check(BRIEF, SPEC, ask=lambda p: {"ok": False, "error": "down"})["ran"] is False
    res = brief_check.check(BRIEF, SPEC, ask=lambda p: {"ok": True, "content": "all good"})
    assert res["ran"] is False and "ok" not in res
    assert brief_check.check(BRIEF, SPEC, ask=_ask([]))["ok"] is False  # nothing verified is not a pass


def test_cannot_tell_rows_keep_ok_false_and_digest_reads_layer_count():
    res = brief_check.check(BRIEF, SPEC, ask=_ask([
        {"quote": "Show charge status (charging, finished)", "requirement": "status", "status": "cannot_tell", "parts": [], "why": "unknown"}]))
    assert res["ran"] and res["ok"] is False
    four_layer = {**SPEC, "board": {**SPEC["board"], "layers": 4}}
    assert "4 copper layers" in brief_check.digest(four_layer)
