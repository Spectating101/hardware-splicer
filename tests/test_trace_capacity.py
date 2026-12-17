"""IPC-2221 track widths: the formula, net classes from currents, and the routed board's narrowest track."""
from pathlib import Path

import pytest

from hardware_splicer import trace_capacity as tc
from hardware_splicer.component_board_pipeline import current_netclasses

BUS_A = Path(__file__).resolve().parents[1] / "projects" / "hs-bus-a" / "kicad" / "hs_bus_a.kicad_pcb"


def test_width_and_rise_invert_each_other():
    for amps in (0.5, 2.5, 5.0, 10.0):
        width = tc.width_for_current(amps, rise_c=10)
        assert tc.temperature_rise(amps, width) <= 10 + 1e-6
        assert tc.temperature_rise(amps, width - 0.05) > 10 or width - 0.05 <= 0
    assert tc.width_for_current(5, 10, external=False) > tc.width_for_current(5, 10)  # inner layers shed heat worse


def test_hs_bus_a_tracks_match_its_own_checks():
    # HS-BUS-A's verification.json: 11.8 C at the 5 A supply limit on 2.5 mm, 8.2 C at the 2.5 A port fuse hold on 1.2 mm.
    report = tc.check_routed(BUS_A, {"*VIN_12V": 5.0, "*DXL_VDD*": 2.5})
    rises = {row["net"]: row["worst_rise_c"] for row in report["nets"]}
    assert rises["/VIN_12V"] == pytest.approx(11.8, abs=0.1)
    assert rises["/DXL_VDD1"] == pytest.approx(8.2, abs=0.1) and report["findings"] == []
    hot = tc.check_routed(BUS_A, {"*VIN_12V": 10.0})
    assert [f["rule"] for f in hot["findings"]] == ["track_too_narrow_for_current"]


def test_currents_become_net_classes_and_explicit_ones_win():
    board = {"net_currents_a": {"*VIN_12V": 5, "VBUS": 0.2}, "netclasses": []}
    classes = current_netclasses(board, {"track": 0.2, "clearance": 0.15})
    assert [(c["patterns"], c["track"]) for c in classes] == [(["*VIN_12V"], 2.8)]  # 0.2 A keeps the default track
    mine = {"name": "VIN", "track": 2.5, "patterns": ["*VIN_12V"]}
    assert current_netclasses(dict(board, netclasses=[mine]), {"track": 0.2}) == [mine]


def test_a_pour_only_net_is_not_judged():
    report = tc.check_routed(BUS_A, {"NO_SUCH_NET": 3.0})
    assert [f["rule"] for f in report["findings"]] == ["current_net_without_tracks"]


def test_the_toolbelt_reports_the_hottest_track():
    from hardware_splicer import engineering_toolbelt as tb

    env = tb.call("hs_trace_current", {"pcb": str(BUS_A), "net_currents_a": {"*VIN_12V": 5.0}})
    assert env["ok"] and "/VIN_12V" in env["summary"]


def _dumbbell(tmp_path, neck_mm: float):
    """Two 6 x 6 mm copper areas joined by a neck, each holding the two pads of a part."""
    h = neck_mm / 2
    outline = [(0, 0), (6, 0), (6, 3 - h), (16, 3 - h), (16, 0), (22, 0), (22, 6), (16, 6), (16, 3 + h), (6, 3 + h), (6, 6), (0, 6)]
    pts = " ".join(f"(xy {x} {y})" for x, y in outline)
    pad = lambda n, y: f'(pad "{n}" smd rect (at 0 {y}) (size 1 1) (layers "F.Cu") (net 1 "/VBUS"))'
    part = lambda ref, x: f'(footprint "X" (layer "F.Cu") (at {x} 3) (property "Reference" "{ref}") {pad(1, -1)} {pad(2, 1)})'
    lone = '(footprint "X" (layer "F.Cu") (at 11 3) (property "Reference" "C1") (pad "1" smd rect (at 0 0) (size 1 1) (layers "F.Cu") (net 1 "/VBUS")))'
    board = tmp_path / "b.kicad_pcb"
    board.write_text(f'(kicad_pcb (net 0 "") (net 1 "/VBUS") {part("Q1", 3)} {part("Q2", 19)} {lone} '
                     f'(zone (net 1) (net_name "/VBUS") (layer "F.Cu") (filled_polygon (layer "F.Cu") (pts {pts}))))')
    return board


def test_a_pour_is_measured_at_its_neck_between_the_parts_that_carry_the_current(tmp_path):
    pytest.importorskip("shapely")
    row = tc.pour_widths(_dumbbell(tmp_path, 2.0))["/VBUS"]
    assert row["pour_min_mm"] == pytest.approx(2.0, abs=0.1) and row["pads_joined"] == 4  # C1's single pad is not held
    assert tc.pour_widths(_dumbbell(tmp_path, 0.6))["/VBUS"]["pour_min_mm"] == pytest.approx(0.6, abs=0.1)
