"""Component-board pipeline: parts the design leaves unplaced are placed by HS, then routed and checked."""
from __future__ import annotations

import dataclasses
import os
import subprocess
import sys
from pathlib import Path

import pytest

from hardware_splicer import component_board_pipeline as cbp
from hardware_splicer.routing_engine import resolve_kicad_python

ROOT = Path(__file__).resolve().parents[1]
BUS_A = ROOT / "projects" / "hs-bus-a"


def _kicad_ready() -> bool:
    py = resolve_kicad_python() or "/usr/bin/python3"
    jar = os.environ.get("HARDWARE_SPLICER_FREEROUTING_JAR")
    return bool(jar and Path(jar).is_file()) and subprocess.run([py, "-c", "import pcbnew"], capture_output=True).returncode == 0


@pytest.mark.skipif(not _kicad_ready(), reason="needs KiCad's pcbnew Python and HARDWARE_SPLICER_FREEROUTING_JAR")
def test_unplaced_parts_are_placed_then_routed_with_retries(tmp_path, monkeypatch):
    monkeypatch.syspath_prepend(str(BUS_A))
    sys.modules.pop("design", None)
    from design import DESIGN  # HS-BUS-A, a board HS built and checked before
    free = [p.ref for p in DESIGN.parts if p.ref.startswith(("C", "R")) and p.pcb_xy][:6]
    design = dataclasses.replace(DESIGN, parts=[dataclasses.replace(p, pcb_xy=None) if p.ref in free else p for p in DESIGN.parts])
    sch = cbp.schematic_stage(design, tmp_path)
    assert sch["ok"], sch["problems"]
    pcb = cbp.pcb_stage(design, sch["readback"], tmp_path, {
        "outline_mm": [100, 100, 170, 156], "gnd_net": "GND",
        "netclasses": [{"name": "VIN", "track": 2.5, "clearance": 0.3, "via_d": 1.0, "via_drill": 0.5, "patterns": ["*VIN_12V"]}]})
    # placement is HS's and deterministic in what it must do
    assert sorted(pcb["placement"]["placed_by_hs"]) == sorted(free)
    assert not set(free) & set(pcb["placement"]["locked"])
    # routing is FreeRouting's and varies (5 of 14 attempts DRC-clean on this board): the stage must retry and report
    # honestly rather than always succeed
    assert 1 <= len(pcb["route_attempts"]) <= 6
    copper_done = bool((pcb.get("copper") or {}).get("complete")) or pcb.get("kicad_format") == "KiCad 10"
    assert pcb["ok"] == (pcb["route_attempts"][-1] == 0 or copper_done) == (not pcb["problems"])
    assert pcb["drc"]["schematic_parity"]["errors"] == 0


def test_a_fully_placed_design_does_not_run_the_placer(monkeypatch, tmp_path):
    calls = []
    monkeypatch.setattr(cbp, "_place_free", lambda *a, **k: calls.append(a))
    design = cbp.design_from_json({"name": "x", "parts": [{"ref": "R1", "lib_id": "Device:R", "pcb_xy": [1, 2]}], "nets": {}})
    assert all(p.pcb_xy for p in design.parts) and not calls



def _stub_stage(monkeypatch, tmp_path, drc_errors):
    from types import SimpleNamespace
    from hardware_splicer import copper_route
    monkeypatch.setattr(cbp.kb, "pcb_spec", lambda *a, **k: {})
    monkeypatch.setattr(cbp, "_netname", lambda readback, plain: "/GND")

    def pcbnew(*args):
        Path(args[-1]).write_text("(kicad_pcb)")
        Path(args[-1]).with_suffix(".kicad_pro").write_text("{}")
    monkeypatch.setattr(cbp, "_pcbnew", pcbnew)
    monkeypatch.setattr(cbp, "route_pcb", lambda *a, **k: SimpleNamespace(text="(kicad_pcb)", stats={"nets_total": 3}))
    item = {"severity": "error", "type": "unconnected_items", "where": ["U1 pad 3"]}
    groups = {g: {"errors": drc_errors if g == "unconnected_items" else 0, "warnings": 0,
                  "items": [item] * drc_errors if g == "unconnected_items" else []}
              for g in ("violations", "unconnected_items", "schematic_parity")}
    monkeypatch.setattr(cbp.kb, "run_drc", lambda pcb, out: groups)
    calls = []

    def fake_copper(placed, out, **kw):
        calls.append(kw)
        return {"complete": True, "routed_board": str(out / "copper_project" / "board.kicad_pcb"), "router": "Freerouting 2.2.3 + guided router",
                "drc_errors": 0, "drc_unconnected": 0, "drc_warnings": 2, "unrouted_before": 9, "unrouted_after": 0}
    monkeypatch.setattr(copper_route, "route_with_copper", fake_copper)
    design = cbp.design_from_json({"name": "x", "parts": [{"ref": "R1", "lib_id": "Device:R", "pcb_xy": [1, 2]}], "nets": {}})
    return design, calls


def test_copper_finishes_when_every_freerouting_attempt_fails(monkeypatch, tmp_path):
    design, calls = _stub_stage(monkeypatch, tmp_path, drc_errors=1)
    res = cbp.pcb_stage(design, {}, tmp_path, {"outline_mm": [0, 0, 50, 40]}, route_attempts=2)
    assert res["ok"] and res["kicad_format"] == "KiCad 10" and res["route_attempts"] == [1, 1]
    assert calls == [{"pour_net": "/GND"}] and res["pcb"].endswith("board.kicad_pcb")


def test_copper_is_not_called_when_freerouting_comes_back_clean(monkeypatch, tmp_path):
    design, calls = _stub_stage(monkeypatch, tmp_path, drc_errors=0)
    res = cbp.pcb_stage(design, {}, tmp_path, {"outline_mm": [0, 0, 50, 40]}, route_attempts=2)
    assert res["ok"] and res["route_attempts"] == [0] and calls == [] and res.get("kicad_format") is None


def _time_out(*a, **k):
    from hardware_splicer.routing_engine import RoutingError
    raise RoutingError("routing timed out")


def test_a_freerouting_timeout_hands_the_placement_to_the_next_router(monkeypatch, tmp_path):
    design, calls = _stub_stage(monkeypatch, tmp_path, drc_errors=0)
    tries = []
    monkeypatch.setattr(cbp, "route_pcb", lambda *a, **k: tries.append(1) or _time_out())
    res = cbp.pcb_stage(design, {}, tmp_path, {"outline_mm": [0, 0, 50, 40]}, route_attempts=6)
    assert tries == [1]  # one timeout ends the FreeRouting attempts
    assert res["ok"] and res["kicad_format"] == "KiCad 10" and calls == [{"pour_net": "/GND"}]


def test_a_freerouting_timeout_with_no_other_router_finishing_is_reported_not_raised(monkeypatch, tmp_path):
    from hardware_splicer import copper_route
    design, _ = _stub_stage(monkeypatch, tmp_path, drc_errors=0)
    monkeypatch.setattr(cbp, "route_pcb", _time_out)
    monkeypatch.setattr(copper_route, "route_with_copper", lambda *a, **k: {"complete": False, "error": "not configured"})
    res = cbp.pcb_stage(design, {}, tmp_path, {"outline_mm": [0, 0, 50, 40]}, route_attempts=2)
    assert not res["ok"] and res["pcb"] is None and res["router_error"] == "FreeRouting: routing timed out"
    assert "FreeRouting: routing timed out" in res["problems"]


def test_control_pins_tied_to_a_rail_are_not_judged_as_supply_pads():
    from hardware_splicer import component_board_pipeline as cbp, kicad_component_board as kb

    design = kb.Design(name="t", title="t", parts=[kb.Part(ref="U1", lib_id="74xx:74HC245", value="74HCT245", footprint="")], nets={})
    skip = cbp._non_supply_ic_pads(design)
    assert ("U1", "1") in skip and ("U1", "19") in skip  # DIR and the output enable
    assert ("U1", "20") not in skip and ("U1", "10") not in skip  # VCC and GND


def test_ground_stitching_keeps_clear_of_power_pours():
    from hardware_splicer import component_board_pipeline as cbp

    pours = [{"net": "/VBUS", "polygon": [(110, 110), (120, 110), (120, 115), (110, 115)], "clearance": 0.25},
             {"net": "/GND", "polygon": [(100, 100), (150, 100), (150, 140), (100, 140)]}]
    avoid = cbp.stitch_avoid_for_pours(pours, "/GND")
    assert len(avoid) == 1 and avoid[0][0] == pytest.approx((109.35, 109.35)) and avoid[0][2] == pytest.approx((120.65, 115.65))


def test_a_board_copper_routed_is_the_one_exported_for_fabrication(monkeypatch, tmp_path):
    from hardware_splicer import copper_route
    copper_board = tmp_path / "copper" / "copper_project" / "board.kicad_pcb"
    monkeypatch.setattr(cbp, "schematic_stage", lambda design, out: {"ok": True, "problems": [], "readback": {}})
    monkeypatch.setattr(cbp, "pcb_stage", lambda *a, **k: {"ok": True, "problems": [], "kicad_format": "KiCad 10",
                                                            "pcb": str(copper_board)})
    monkeypatch.setattr(copper_route, "kicad10_cli", lambda *mounts: ["k10", *map(str, mounts)])
    seen = {}
    monkeypatch.setattr(cbp, "fab_stage", lambda design, out, **kw: seen.update(kw) or {"ok": True})
    spec = {"name": "x", "parts": [{"ref": "R1", "lib_id": "Device:R", "pcb_xy": [1, 2]}], "nets": {}, "board": {}}
    assert cbp.run(spec, tmp_path)["ok"]
    assert seen["pcb"] == copper_board.resolve() and seen["pcb_cli"][0] == "k10"


def test_fab_sends_board_exports_through_the_given_cli_and_schematic_exports_to_the_local_one(monkeypatch, tmp_path):
    calls = []

    def fake_run(cmd, **kw):
        calls.append(cmd)
        if "--output" in cmd:
            Path(cmd[cmd.index("--output") + 1]).write_text("png")
        return subprocess.CompletedProcess(cmd, 0, "", "")
    monkeypatch.setattr(cbp.subprocess, "run", fake_run)
    monkeypatch.setattr(cbp.kb, "kicad_cli", lambda: "kicad9-cli")
    design = cbp.design_from_json({"name": "x", "parts": [{"ref": "R1", "lib_id": "Device:R"}], "nets": {}})
    board = tmp_path / "copper" / "board.kicad_pcb"
    res = cbp.fab_stage(design, tmp_path, pcb=board, pcb_cli=["k10-cli"])
    board_cmds = [c for c in calls if c[1] == "pcb"]
    sch_cmds = [c for c in calls if c[1] == "sch"]
    assert board_cmds and all(c[0] == "k10-cli" and str(board.resolve()) in c for c in board_cmds)
    assert sch_cmds and all(c[0] == "kicad9-cli" for c in sch_cmds)
    assert res["pcb"] == str(board.resolve())
