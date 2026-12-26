"""board_geometry reads a .kicad_pcb into drawable geometry without inferring anything."""
from __future__ import annotations

import math

import pytest

from hardware_splicer.board_geometry import _arc_points, parse_sexp, read_board

BOARD = """(kicad_pcb (version 20241229)
  (net 0 "") (net 1 "/VIN")
  (gr_rect (start 10 20) (end 40 45) (layer "Edge.Cuts"))
  (footprint "R:R_0603" (layer "F.Cu") (at 15 25 90) (property "Reference" "R1"))
  (segment (start 12 22) (end 30 22) (width 1.2) (layer "F.Cu") (net 1) (uuid "a"))
  (arc (start 30 22) (mid 32.12 22.88) (end 33 25) (width 1.2) (layer "F.Cu") (net 1) (uuid "b"))
  (via (at 33 25) (size 0.6) (drill 0.3) (layers "F.Cu" "B.Cu") (net 1) (uuid "c"))
  (zone (net 1) (net_name "/VIN") (layer "B.Cu")
    (filled_polygon (layer "B.Cu") (pts (xy 11 21) (xy 20 21) (xy 20 30))))
)"""


def test_reads_every_kind_of_item(tmp_path):
    pcb = tmp_path / "b.kicad_pcb"
    pcb.write_text(BOARD)
    b = read_board(pcb)
    assert b["bbox"] == {"x": 10.0, "y": 20.0, "w": 30.0, "h": 25.0}
    assert b["counts"] == {"tracks": 2, "vias": 1, "pours": 1, "parts": 1}
    assert {t["net"] for t in b["tracks"]} == {"/VIN"}
    assert b["parts"][0] == {"ref": "R1", "at": [15.0, 25.0], "rotation": 90.0, "box": None, "shapes": [], "layer": "F.Cu", "footprint": "R:R_0603"}
    assert b["pours"][0]["net"] == "/VIN" and len(b["pours"][0]["points"]) == 3


def test_arc_passes_through_its_mid_point():
    pts = _arc_points((30, 22), (32.12, 22.88), (33, 25))
    assert pts[0] == pytest.approx((30, 22)) and pts[-1] == pytest.approx((33, 25))
    assert min(math.dist(p, (32.12, 22.88)) for p in pts) < 0.3


def test_a_board_without_an_outline_is_refused(tmp_path):
    pcb = tmp_path / "b.kicad_pcb"
    pcb.write_text('(kicad_pcb (net 0 ""))')
    with pytest.raises(ValueError):
        read_board(pcb)


def test_quoted_strings_keep_their_spaces():
    assert parse_sexp('(a "b c" d)') == ["a", "b c", "d"]


def test_a_part_says_how_much_room_it_takes_turned_as_it_lies(tmp_path):
    board = tmp_path / "b.kicad_pcb"
    board.write_text('(kicad_pcb (gr_rect (start 0 0) (end 40 30) (layer "Edge.Cuts")) (footprint "X:SOT" (layer "F.Cu") (at 10 20 90) (property "Reference" "Q1") (fp_line (start -2 -1) (end 2 1) (layer "F.Fab")))'
                     ' (footprint "X:None" (layer "F.Cu") (at 5 5) (property "Reference" "J1")))', encoding="utf-8")
    from hardware_splicer.board_geometry import read_board as read

    assert {p["ref"]: p["box"] for p in read(board)["parts"]} == {"Q1": [9.0, 18.0, 11.0, 22.0], "J1": None}


def _read(tmp_path, text):
    board = tmp_path / "b.kicad_pcb"
    board.write_text(text, encoding="utf-8")
    return read_board(board)


KICAD_5 = """(kicad_pcb (version 20171130) (host pcbnew 5.1.5) (general (thickness 0.8) (drawings 4))
  (net 0 "") (net 1 GND)
  (gr_line (start 0 0) (end 30 0) (angle 90) (layer Edge.Cuts) (width 0.1))
  (gr_arc (start 30 10) (end 30 0) (angle 90) (layer Edge.Cuts) (width 0.1))
  (module Resistor_SMD:R_1206_3216Metric (layer B.Cu) (tedit 5B301BBD) (at 10 5 90)
    (fp_text reference R1 (at 0 -1.8) (layer B.SilkS)) (fp_text value 1k (at 0 1.8) (layer B.Fab))
    (fp_line (start -1.6 -0.8) (end 1.6 0.8) (layer B.Fab) (width 0.1))
    (model ${KISYS3DMOD}/Resistor_SMD.3dshapes/R_1206_3216Metric.wrl (at (xyz 0.1 0 0)) (scale (xyz 1 1 1)) (rotate (xyz 0 0 0)))))"""


def test_a_board_of_kicad_5_has_its_parts_its_round_corners_and_its_thickness(tmp_path):
    b = _read(tmp_path, KICAD_5)
    line, arc = b["edges"]
    assert line == [(0, 0), (30, 0)]  # the "angle" of a straight line says nothing
    assert arc[0] == (30, 0) and arc[-1] == pytest.approx((40, 10)) and all(math.dist(p, (30, 10)) == pytest.approx(10, abs=1e-3) for p in arc)  # its "start" is the middle it goes round
    part, = b["parts"]
    assert (part["ref"], part["layer"], part["box"]) == ("R1", "B.Cu", [9.2, 3.4, 10.8, 6.6])
    assert part["shapes"] == [{"name": "Resistor_SMD/R_1206_3216Metric", "offset": pytest.approx([2.54, 0, 0]), "scale": [1, 1, 1], "rotate": [0, 0, 0]}]  # "at" is written in inches
    assert b["thickness"] == 0.8 and _read(tmp_path, BOARD)["thickness"] is None


def test_a_cut_out_that_is_drawn_inside_a_part_belongs_to_the_edge(tmp_path):
    b = _read(tmp_path, """(kicad_pcb (version 20241229) (gr_rect (start 0 0) (end 40 30) (layer "Edge.Cuts"))
      (footprint "J:USB" (layer "F.Cu") (at 28 20 30) (property "Reference" "J1") (fp_circle (center 6 0) (end 7 0) (layer "Edge.Cuts")) (fp_line (start 0 0) (end 1 0) (layer "F.SilkS"))))""")
    assert len(b["edges"]) == 2
    xs, ys = zip(*b["edges"][1])
    assert (min(xs), min(ys), max(xs), max(ys)) == pytest.approx((32.196, 16.0, 34.196, 18.0), abs=0.02)  # where KiCad 9 cuts it


def test_a_large_round_edge_is_round_and_a_bent_line_is_no_corner(tmp_path):
    b = _read(tmp_path, """(kicad_pcb (gr_circle (center 0 0) (end 60 0) (layer "Edge.Cuts")) (gr_curve (pts (xy 0 0) (xy 0 10) (xy 10 20) (xy 20 20)) (layer "Edge.Cuts"))
      (gr_poly (pts (xy 0 0) (xy 10 0) (arc (start 10 0) (mid 15 5) (end 10 10)) (xy 0 10)) (layer "Edge.Cuts")))""")
    ring, bent, tab = b["edges"]
    assert all(60 - math.dist((0, 0), [(p[0] + q[0]) / 2, (p[1] + q[1]) / 2]) < 0.05 for p, q in zip(ring, ring[1:]))
    assert bent[0] == (0, 0) and bent[-1] == (20, 20) and min(math.dist(p, (6.25, 13.75)) for p in bent) < 0.5  # the middle of that curve; its second point lies beside it
    assert max(p[0] for p in tab) == pytest.approx(15, abs=0.05) and tab[0] == tab[-1]
