"""Board-specific pallet concept. The board occupies X=0..90, Y=0..50."""
import cadquery as cq

from cell import ROOT


if __name__ == "__main__":
    plate = cq.Workplane("XY").center(45, 25).rect(98, 58).rect(78, 38).extrude(5)
    tab = cq.Workplane("XY").center(101, 25).rect(18, 12).extrude(5)
    pegs = cq.Workplane("XY").workplane(offset=5).pushPoints([(4, 46), (86, 4)]).circle(1.5).extrude(1)
    bores = cq.Workplane("XY").pushPoints([(4, 4), (86, 46)]).circle(1.6).extrude(5)
    part = plate.union(tab).union(pegs).cut(bores)
    for ext in ("step", "stl"):
        cq.exporters.export(part, str(ROOT / f"pallet.{ext}"))
