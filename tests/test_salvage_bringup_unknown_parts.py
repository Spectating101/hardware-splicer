"""A board is not ready to build when HS did not recognise the parts it was asked to use (24 Dec 2026: a fan and an Arduino gave a USB socket and an ESP32)."""
from __future__ import annotations

import shutil
from pathlib import Path

import pytest

from hardware_splicer.design_quality import build_design_quality_gate
from hardware_splicer.salvage_bringup import run_salvage_bringup

CLEAN = {"build_graph_compiled": True, "electrical_safety_pass": True, "drc_pass": True, "build_ready": True, "circuit_readiness": "build_ready"}


def test_parts_nobody_recognised_hold_a_clean_board_back():
    assert build_design_quality_gate(CLEAN, request_fidelity={"not_recognised": []})["build_ready"] is True
    gate = build_design_quality_gate(CLEAN, request_fidelity={"not_recognised": ["24 V fan"]})
    assert gate["build_ready"] is False and "did not recognise 24 V fan" in " ".join(gate["blockers"])


@pytest.mark.skipif(not shutil.which("node"), reason="node not available")
def test_a_part_hs_does_not_know_leaves_no_ready_board_behind(tmp_path: Path):
    parts = [{"name": "gelatine warmer from a sweet factory", "type": "unknown"}, {"name": "Arduino Nano", "type": "microcontroller"}]
    report = run_salvage_bringup({"project_name": "fan", "goal": "warm the gelatine from an Arduino below 30 C", "available_parts": parts, "salvage_mode": True}, out_dir=tmp_path)
    assert report["quality_summary"]["build_ready"] is False and report["design_quality_gate"]["build_ready"] is False
    assert report["ok"] is False
