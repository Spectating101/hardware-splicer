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
    assert b["parts"][0] == {"ref": "R1", "at": [15.0, 25.0], "rotation": 90.0, "box": None, "layer": "F.Cu", "footprint": "R:R_0603"}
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
