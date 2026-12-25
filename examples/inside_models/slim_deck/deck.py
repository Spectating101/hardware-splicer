"""The slim deck: two whole Xiaomi 11 Lite 5G on a spine of 5 mm tubes with two friction shafts. Sizes from DESIGN.md and spec/sums.py (24 December 2026): 14.3 mm shut, spine 5 mm.
cad-python deck.py OUT_DIR SCREENS_DIR [angle] [--step]   writes slimdeck_inside.glb, and slimdeck_live.glb for the running view; SCREENS_DIR holds what the two screens show, top.png and low.png"""
import sys, math, time
from pathlib import Path
HERE = Path(__file__).resolve().parent; sys.path[:0] = [str(HERE), str(HERE.parents[2]/"skills/inside_model")]
import numpy as np
from PIL import Image
import kit, phone
from kit import *
OUT, SPEC = sys.argv[1:3]; DEG = float(sys.argv[3]) if len(sys.argv) > 3 and not sys.argv[3].startswith("-") else 125
AXY, G = 3.2, .2; WW, HH = phone.WW, phone.HH; FROM = "from the design (DESIGN.md, hinge)"
def M(cols, t): m = np.eye(4); m[:3, 0], m[:3, 1], m[:3, 2] = cols; m[:3, 3] = t; return m
LOWER = M(((0, 1, 0), (1, 0, 0), (0, 0, -1)), (HH/2, -AXY-WW, -G))
a = math.radians(-DEG); TURN = np.eye(4); TURN[1:3, 1:3] = [[math.cos(a), -math.sin(a)], [math.sin(a), math.cos(a)]]
UPPER = TURN @ M(((0, 1, 0), (-1, 0, 0), (0, 0, 1)), (-HH/2, -AXY-WW, G))
t = time.time(); pw, pd = 151.6, 68.2
A = phone.surfaces()
for n in ("top", "low"): A["screen_"+n] = (Image.open(f"{SPEC}/{n}.png").convert("RGB"), {"glow": 1.0})
low = phone.phone(lids=True, screen=("screen_low", (0, 1/pw, (HH/2+pw/2)/pw), (-1/pd, 0, (WW/2+pd/2-.8)/pd), .8))
top = phone.phone(lids=False, screen=("screen_top", (0, -1/pw, (-HH/2+pw/2)/pw), (1/pd, 0, -(WW/2-pd/2-.8)/pd), .8))
print("two phones", round(time.time()-t), "s")
# ------------------------------------------------------------------ the spine: lower half's parts, upper half's parts
def tubex(d, i, x0, x1, y=0, z=0):
    s = W("YZ", origin=(x0, y, z)).circle(d/2).extrude(x1-x0); return s.cut(W("YZ", origin=(x0-1, y, z)).circle(i/2).extrude(x1-x0+2)) if i else s
def spine():
    UNITS.clear()
    unit("Brass tube of the spine, middle", "Belongs to the lower phone. 5 mm outside, 4 inside", FROM, None, None, True); put("Brass tube of the spine, middle", tubex(5, 4, -20.9, 20.9), "black"); put("Brass tube of the spine, middle", [tubex(4.98, 4.02, x, x+.05) for x in (-20.94, 20.89)], "brass")
    unit("Friction shaft", "4 x 15 mm, turns stiffly at 0.1 N m: two of them hold the lid at any angle", FROM, None)
    for s in (-1, 1):
        x = s*21; put("Friction shaft", tubex(3.96, 0, x-2.3, x+2.3).faces("<X or >X").edges().chamfer(.25), "steel")
        for x0, x1 in ((x-7.5, x-2.3), (x+2.3, x+7.5)): put("Friction shaft", box(x0, -1.95, -.75, x1, 1.95, .75, 0).edges("|X").fillet(.3).cut(W("XY", origin=((x0+x1)/2, 0, -2)).circle(1).extrude(4)), "steel")
    unit("Brass pin", "2 mm, pinned through tube and shaft end, and glued", FROM, None); put("Brass pin", [cyl(1.96, 4.9, s*21+k*4.9, 0, -2.45) for s in (-1, 1) for k in (-1, 1)], "brass")
    unit("Heel under the spine", "Keeps the deck from tipping backwards", FROM, None); put("Heel under the spine", box(-21, -3.0, -7.85, 21, 1.6, -2.62, .6), "rubber")
    unit("Brass foil, lower phone", "0.1 mm; runs under the back glass, over the rim, down the side and round the tube", FROM, None); foil("Brass foil, lower phone", -1, ((-20.8, 20.8),))
    unit("Rubber foot", "Silicone, out of the shop's scrap", FROM, None, None, True); put("Rubber foot", [cyl(7, .7, x, y, -G-6.93-.7).edges("<Z").fillet(.3) for x in (-HH/2+14, HH/2-14) for y in (-AXY-7, -AXY-WW+8)], "rubber")
    lo = dict(UNITS); UNITS.clear()
    unit("Brass tubes of the spine, outer", "Belong to the upper phone", FROM, None, None, True); put("Brass tubes of the spine, outer", [tubex(5, 4, x, x+11) for x in (-32.1, 21.1)], "black")
    unit("Plastic ends of the spine", "Plastic, so that no metal lies past the aerials", FROM, None); put("Plastic ends of the spine", [tubex(5, 3.4, x0, x1).faces("<X or >X").edges().chamfer(.2) for x0, x1 in ((-71, -32.3), (32.3, 71))], "black"); put("Plastic ends of the spine", [tubex(3.4, 0, x, x+3) for x in (-71.02, 68.02)], "black_soft")
    unit("Brass foil, upper phone", "0.1 mm; runs under the back glass, over the rim, down the side and round the tubes", FROM, None); foil("Brass foil, upper phone", 1, ((-32, -21.2), (21.2, 32)))
    return lo, dict(UNITS)
def foil(name, s, tabs):
    y0 = -AXY; th = .1; put(name, box(-32, y0+.02, min(s*2.4, s*6.4), 32, y0+.02+th, max(s*2.4, s*6.4)), "gold"); z = s*(G+6.0); put(name, box(-32, y0-5.2, z-.05, 32, y0+.1, z+.05), "gold")
    for x0, x1 in tabs:
        arc = [(2.53*math.cos(math.radians(v)), 2.53*math.sin(math.radians(v))) for v in range(180, 34, -12)]; out = [(2.63*math.cos(math.radians(v)), 2.63*math.sin(math.radians(v))) for v in range(36, 181, 12)]
        put(name, W("YZ", origin=(x0, 0, 0)).polyline([(p, q*s) for p, q in arc+out]).close().extrude(x1-x0), "gold")
lo, up = spine(); I = np.eye(4)
glue = {}
groups = [(", lower", LOWER, low), (", upper", UPPER, top), ("", I, lo), ("", TURN, up)]
says = {"says": f"Two Xiaomi 11 Lite 5G, opened to {DEG:g} degrees", "drawn": "HS, 25 December 2026, from iFixit's and eWiseTech's photographs and the design's own sizes; nothing was built or measured by hand"}
# how it lies to be looked into: opened flat and turned onto its faces (GLB places: x along the fold, y up, z towards the user)
says["inside"] = {"turn": {"units": ", upper", "also": list(up), "at": [0, 0, 0], "dir": [1, 0, 0], "deg": -(180-DEG), "shut": DEG}, "over": True, "from": [-.32, .78, 1]}
kit.export(f"{OUT}/slimdeck_inside.glb", groups, A, "Slim deck", extras=says)
# the same model for the running view: which scene it is, which contact HS is asked about, and the figures the scene shows, each with where it is from
MAP = "HS's map of cracked Android phones"
live = {"stage": "slim-deck", "contact": {"goal": "run the phone without its battery, up to 3 A at the battery connector", "device": "Xiaomi 11 Lite 5G", "by": "battery connector", "amps": 3},
        "figures": {"shut_mm": {"is": 14.3, "from": "DESIGN.md, the table of sizes"}, "shaft_nm": {"is": .1, "from": "DESIGN.md: as sold"}, "pack_v": {"is": 3.87, "from": MAP+": printed on the pack"},
                    "charge_v": {"is": 5.0, "from": MAP+": plain USB-C"}, "converter_v": {"is": 4.0, "from": MAP+": what a converter is set to"}}}
kit.told(f"{OUT}/slimdeck_inside.glb", f"{OUT}/slimdeck_live.glb", live)
if "--step" in sys.argv: kit.step(f"{OUT}/slimdeck_inside.step", groups)
print(round(time.time()-t), "s")
