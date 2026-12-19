"""The built-in layout's escape lanes keep a via and a neighbouring track apart, however many pads a side escapes.

The lanes beside a module share the half gap to the next one. plotter_motion_stage has a side with eight routed pads;
in the stock 14 mm gap its vias sat 0.12 mm from the next lane's track and KiCad reported 14 clearance errors.
"""
from __future__ import annotations

import json
import math

import pytest

from hardware_splicer.build_compiler import CATALOG_BUILD_IDS
from hardware_splicer.compile_stages import run_graph_stage_node
from hardware_splicer.pcb.build_to_geometry import MODULE_GAP, build_graph_to_geometry

VIA_RADIUS_MM, CLEARANCE_MM = 0.4, 0.2


def _graph(build_id: str, tmp_path) -> dict:
    stage = run_graph_stage_node(build_id, tmp_path / build_id)
    assert stage.paths.build_graph, stage.error
    return json.loads(open(stage.paths.build_graph, encoding="utf-8").read())


def _closest_via_to_foreign_track(geometry: dict) -> float:
    """Smallest copper-to-copper distance from a via to a B.Cu vertical track of another net (its ends included)."""
    tracks = [s for s in geometry["segments"] if s["layer"] == "B.Cu" and abs(s["start"]["x"] - s["end"]["x"]) < 1e-9]
    best = float("inf")
    for via in geometry["vias"]:
        for s in tracks:
            if s["net"]["id"] == via["net"]["id"]:
                continue
            lo, hi = sorted((s["start"]["y"], s["end"]["y"]))
            centre = math.hypot(via["x"] - s["start"]["x"], max(lo - via["y"], 0.0, via["y"] - hi))
            best = min(best, centre - via["size_mm"] / 2 - s["width_mm"] / 2)
    return best


def _closest_via_to_foreign_via(geometry: dict) -> float:
    vias, best = geometry["vias"], float("inf")
    for i, a in enumerate(vias):
        for b in vias[i + 1:]:
            if a["net"]["id"] != b["net"]["id"]:
                best = min(best, math.hypot(a["x"] - b["x"], a["y"] - b["y"]) - a["size_mm"] / 2 - b["size_mm"] / 2)
    return best


def test_a_side_with_eight_routed_pads_gets_a_wider_gap_and_clear_lanes(tmp_path) -> None:
    graph = _graph("plotter_motion_stage", tmp_path)
    geometry = build_graph_to_geometry(graph)
    assert _closest_via_to_foreign_track(geometry) >= CLEARANCE_MM
    assert _closest_via_to_foreign_via(geometry) >= CLEARANCE_MM
    assert geometry == build_graph_to_geometry(graph), "the same graph lays out the same way twice"


def test_the_old_layout_of_that_side_measures_as_colliding(tmp_path, monkeypatch) -> None:
    from hardware_splicer.pcb import build_to_geometry

    monkeypatch.setattr(build_to_geometry, "WIDEN_CROWDED_LANES", False)
    crowded = build_graph_to_geometry(_graph("plotter_motion_stage", tmp_path))
    assert _closest_via_to_foreign_track(crowded) == pytest.approx(0.1194, abs=5e-4), "what kicad-cli reported"


def test_a_gap_hint_from_the_repair_loop_still_moves_modules_and_not_the_lanes(tmp_path) -> None:
    """The repair loop's module_gap_extra_mm spreads modules; it does not stand in for the lanes' own widening."""
    graph = _graph("plotter_motion_stage", tmp_path)
    plain = build_graph_to_geometry(graph)
    hinted = build_graph_to_geometry({**graph, "drc_fixup": {"module_gap_extra_mm": 4.0}})
    assert hinted["board"]["bbox_mm"]["width"] > plain["board"]["bbox_mm"]["width"]
    assert _closest_via_to_foreign_track(hinted) >= CLEARANCE_MM


@pytest.mark.parametrize("build_id", sorted(CATALOG_BUILD_IDS))
def test_every_catalog_board_keeps_its_vias_clear_of_the_next_lane(build_id: str, tmp_path) -> None:
    assert MODULE_GAP == 14
    assert _closest_via_to_foreign_track(build_graph_to_geometry(_graph(build_id, tmp_path))) >= CLEARANCE_MM - 1e-9
