"""Generate the common dock and a carrier from a measured rectangular hole pattern."""
import json
from pathlib import Path

import cadquery as cq

from build import BASE_H, PLATE_H, cylinder, export_solid, make_base, make_carrier
from pack import preview

ROOT = Path(__file__).resolve().parent


def mounting_holes(r):
    return [(i * r["hole_pitch_x_mm"] / 2, j * r["hole_pitch_y_mm"] / 2, r["hole_diameter_mm"])
            for i in (-1, 1) for j in (-1, 1)]


def build_study():
    r = json.loads((ROOT / "requirements.json").read_text())
    holes = mounting_holes(r)
    out = ROOT / "exports"
    out.mkdir(exist_ok=True)
    dock = export_solid(make_base(), out, "dock")
    carrier = export_solid(make_carrier(holes, r["underside_clearance_mm"]), out, "carrier")
    board = cq.Workplane("XY").box(r["board_width_mm"], r["board_depth_mm"], 1.6,
                                  centered=(True, True, False)).val()
    for x, y, diameter in holes:
        board = board.cut(cylinder(x, y, -1, diameter, 4))
    seated = carrier.translate((0, 0, BASE_H))
    board = board.translate((0, 0, BASE_H + PLATE_H + r["underside_clearance_mm"]))
    assembly = cq.Assembly()
    for name, solid, color in (("dock", dock, "gray"), ("carrier", seated, "orange"),
                               ("bare_board_reference", board, "seagreen")):
        assembly.add(solid, name=name, color=cq.Color(color))
    assembly.export(str(out / "assembly.step"))
    preview({"Custom board": (dock, seated.translate((0, 0, 8)), board.translate((0, 0, 18)))},
            out / "device_render.png")


if __name__ == "__main__":
    build_study()
