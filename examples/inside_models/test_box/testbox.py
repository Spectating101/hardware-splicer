"""The phone shop's test box, inside and out, drawn by skills/device-inside-model.md.
Places: the design's own CAD script (spec/model.py) and its drawing of the controller board. Looks: the shops' pictures of the parts. Wires: the design's pin-to-pin table (93 lines); a wire's ends are from there, the way between them is drawn.
cad-python testbox.py OUT.glb [--step]     --running: the box shut, its looms as they lie then, and what moves in bodies of its own"""
import math, sys, time
from pathlib import Path
HERE = Path(__file__).resolve().parent; sys.path[:0] = [str(HERE.parents[2]/"skills/inside_model"), str(HERE/"inside_model")]
import numpy as np
from kit import *
import art, parts
t0 = time.time(); p = Plan(); A = {}
CAD, SHOP, ROOM = "size and place: the design's CAD script", "looks: the shop's picture of it; place: the design's CAD script", "values: the design; that it lies on the controller board: its drawing; the exact holes: assumed"
WAY = "both ends: the design's pin-to-pin table, line %s; its way between them: drawn"
ZB = 15.6                                   # upper side of the controller board
RUNNING = "--running" in sys.argv; OPEN = 0 if RUNNING else -176; FINE = dict(tol=.025, ang=.18, most=9) if RUNNING else dict(tol=.05, ang=.3); cable.turn, cable.sides = (4.5, (12, 20)) if RUNNING else (7, (8, 14))   # the running view goes close
                                # the lid laid back like a book, about its left edge

# ---------------------------------------------------------------- surfaces
G, W_ = (150, 154, 158), (222, 226, 230)
A["perf"] = art.perfboard(90, 70, 14 if not RUNNING else 24)
A["nano"] = art.board(43.2, 17.8, 24 if not RUNNING else 36, [(0, 0), (43.2, 0), (43.2, 17.8), (0, 17.8)], [], [], [(2.17+2.54*k-.75, y-.75, 2.17+2.54*k+.75, y+.75) for k in range(15) for y in (1.3, 16.5)], [("ARDUINO", 5, 3.2, 1.0, 0), ("NANO", 5, 5, 1.0, 0), ("RST", 12, 11.6, .7, 0), ("PWR", 26, 12.8, .7, 0)], seed=3, base=(14, 62, 120), density=.35, track=.16, stitch=False)
A["buck"] = art.board(43, 21, 22 if not RUNNING else 36, [(0, 0), (43, 0), (43, 21), (0, 21)], [], [], [(1, 1, 3.4, 3.4), (1, 17.6, 3.4, 20), (39.6, 1, 42, 3.4), (39.6, 17.6, 42, 20)], [("IN+", 3.8, 1.2, 1.2, 0), ("IN-", 3.8, 18, 1.2, 0), ("OUT+", 35, 1.2, 1.2, 0), ("OUT-", 35, 18, 1.2, 0), ("LM2596S", 17, 18.6, 1.0, 0)], seed=4, base=(18, 70, 150), density=.05, track=.5, stitch=False)
A["sensor"] = art.board(25, 20, 24, [(0, 0), (25, 0), (25, 20), (0, 20)], [], [(4, 4, 3.6), (21, 4, 3.6)], [(5.35+2.54*k, 16.9, 7.0+2.54*k, 18.6) for k in range(6)], [(t, 5.0+2.54*k, 14.9, .72, 0) for k, t in enumerate(("RS+", "GND", "OUT", "SGN", "GND", "RS-"))]+[("GY-471", 9, 1.6, 1.0, 0)], seed=5, base=(58, 30, 88), density=.06, track=.4, stitch=False)
A["relays"] = art.board(75, 55, 18 if not RUNNING else 36, [(0, 0), (75, 0), (75, 55), (0, 55)], [], [(4, 4, 5), (71, 4, 5), (4, 53, 5), (71, 53, 5)], [], [(f"K{k+1}", 8+18.5*k, 34, 1.5, 0) for k in range(4)]+[(f"IN{k+1}", 6+18.5*k, 44.6, 1.0, 0) for k in range(4)]+[("GND IN1 IN2 IN3 IN4 VCC", 27.6, 48.4, .95, 0), ("4 RELAY MODULE", 5, 49.4, 1.3, 0)], seed=6, base=(16, 58, 134), density=.04, track=.6, stitch=False)
A["relay"] = art.printed(15.4, 19, 22, (30, 86, 178), [("5 V DC coil", 1.6, 2, 1.15, W_, "-Bold"), ("10A 250VAC", 1.6, 5.4, .95, W_, ""), ("10A 125VAC", 1.6, 7.1, .95, W_, ""), ("10A  30VDC", 1.6, 8.8, .95, W_, ""), ("SRD-05VDC-SL-C", 1.6, 14, 1.0, W_, "")], .36)
A["lcd_pcb"] = art.board(80, 36, 12, [(0, 0), (80, 0), (80, 36), (0, 36)], [], [(2.5, 2.5, 4.4), (77.5, 2.5, 4.4), (2.5, 33.5, 4.4), (77.5, 33.5, 4.4)], [(8+2.54*k-.8, 1.7, 8+2.54*k+.8, 3.3) for k in range(16)], [], seed=7, base=(20, 74, 44), density=.05, track=.4, stitch=False)
A["lcd"] = art.screen_text(64.5, 14.5, 20, ("OFF  in 12.1V", "limit 0.10A"))
A["i2c"] = art.board(42, 19, 20, [(0, 0), (42, 0), (42, 19), (0, 19)], [], [], [], [("LCM1602 I2C", 10, 14.8, 1.1, 0), ("GND VCC SDA SCL", 27, 2.2, .8, 0)], seed=8, base=(12, 30, 66), density=.12, track=.3, stitch=False)
A["label_box"] = art.printed(60, 34, 12, (232, 232, 226), [("AC ADAPTER", 5, 5, 3, (40, 42, 46), "-Bold"), ("OUTPUT: 12V   1.5A", 5, 13, 3, (40, 42, 46), ""), ("plus in the middle", 5, 20, 2.2, (70, 72, 76), ""), ("drawn by HS", 5, 27, 1.8, (110, 112, 116), "")], .6)
A["heatsink"] = art.brushed(100, 69, 8, (178, 181, 185), 91, .42); A["tin"] = art.brushed(60, 40, 12, (176, 176, 172), 51, .36); A["lcd_frame"] = art.brushed(73, 26, 12, (34, 35, 37), 52, .42)
A["dut"] = art.board(110, 72, 12, [(0, 0), (110, 0), (110, 72), (0, 72)], [], [(4, 4, 6), (106, 4, 6)], [], [("ROUTER BOARD UNDER TEST", 30, 66, 2, 0)], seed=9, base=(18, 84, 52), density=.12, track=.25)
A["cell"] = art.printed(52, 70, 12, (42, 45, 52), [("Li-ion", 6, 10, 4.4, W_, "-Bold"), ("one phone battery,", 6, 20, 2.4, G, ""), ("3.5 to 4.45 V", 6, 24.4, 2.4, G, ""), ("under test", 6, 28.8, 2.4, G, "")], .45)
for n, w, h, l in (("mcu", 7, 7, (("ATMEGA", .75), ("328P", .75))), ("lm", 10, 8.6, (("LM2596S", 1.1), ("-ADJ", 1.1))), ("max", 5, 4, (("MAX471", .7), ("CSA", .7))), ("ptc", 7.5, 5.3, (("PCF8574T", .8),)), ("opto", 4.6, 6.5, (("817C", .8),))): A[n] = art.chip(w, h, 36, l, seed=int(w*7))

def new(name, says, src, layer, bom=None, cover=False, **k): unit(name, says, src, layer, None, cover, **({"bom": bom} if bom else {}), **k); return name
def turned(name, pts, at, axis, mat):
    """a body turned on a lathe: (radius, height) points, standing at ``at`` along ``axis``"""
    s = W("XZ").polyline(pts).close().revolve(360, (0, 0, 0), (0, 1, 0)); put(name, W(obj=s.val().moved(cq.Location(Plane(at, xDir=(0, 0, 1) if abs(axis[2]) < .5 else (1, 0, 0), normal=axis)))), mat)
def along(d, h, at, axis, r=0):
    c = cyl(d, h, 0, 0, 0, r); return W(obj=c.val().moved(cq.Location(Plane(at, xDir=(0, 0, 1) if abs(axis[2]) < .5 else (1, 0, 0), normal=axis))))

# ---------------------------------------------------------------- the box
BOX = "Plastic project box F1"; SX, SY = (-94.5, 94.5), (-54.5, 54.5); sg = lambda v: 1 if v > 0 else -1
new("Box, lower half", "Plastic box 200 x 120 mm, its walls about 4 mm", CAD+"; wall and corner blocks: from a seller's photograph with sizes", 6, BOX, True)
b = p.box(-100, -60, 0, 100, 60, 60, 4).edges("<Z").fillet(1.2).cut(p.box(-96, -56, 4, 96, 56, 70, 2))
for x in SX:
    for y in SY: b = b.union(p.box(sg(x)*93-6, sg(y)*48.25-10.75, 2, sg(x)*93+6, sg(y)*48.25+10.75, 59.5, 1.5).intersect(p.box(-99, -59, 0, 99, 59, 60, 3))).cut(p.cyl(3.05, 20, x, y, 42)).cut(p.box(sg(x)*93-4.2, sg(y)*43.8-4.25, 20.5, sg(x)*93+4.2, sg(y)*43.8+4.25, 60))
for x in (-76, -57, 57, 76): b = b.cut(along(8.2, 12, (x, -66, 42), (0, 1, 0)))
for x, y, z, d in ((-106, -20, 44, 12.4), (-106, 28, 30, 12.2), (94, -26, 44, 12.4)): b = b.cut(along(d, 12, (x, y, z), (1, 0, 0)))
b = b.cut(p.box(-36, 54, 15, 40, 66, 49)); put("Box, lower half", b, "abs_cream")
new("Rubber feet", "Out of the shop's scrap, at least 5 mm high", CAD, 7, "Wire and rubber from scrap"); put("Rubber feet", [turned_ for x, y in ((-85, -48), (85, -48), (-85, 48), (85, 48)) for turned_ in (p.cyl(12, 6, x, y, -6).faces("<Z").edges().fillet(1),)], "rubber")

lid = []                                    # every body that goes with the lid
def inlid(name, *a, **k): lid.append(name); return new(name, *a, **k)
inlid("Lid", "3 mm, on four screws; it opens like a book with its wires at the left", CAD, 1, BOX)
l = p.box(-100, -60, 60.1, 100, 60, 75, 4, 1.0).cut(p.box(-97, -57, 50, 97, 57, 72, 2)).cut(p.box(-74.25, 15.3, 60, -1.75, 40.7, 80))
for x, y, d in ((65, 25, 22.5), (-78, -28, 6.2), (-42, -28, 7.2), (2, -28, 10.2), (34, -28, 12.2), *((x, y, 3.4) for x in SX for y in SY), *((-38+u, 28+v, 3.2) for u in (-37.5, 37.5) for v in (-15.5, 15.5))): l = l.cut(p.cyl(d, 40, x, y, 50))
put("Lid", l, "abs_cream")
inlid("Lid screws", "Four", CAD, 0, "Screws and nuts M3"); put("Lid screws", [p.screw(x, y, 75, 5.6, 1.9) for x in SX for y in SY], "steel"); put("Lid screws", [p.cyl(2.9, 13, x, y, 62) for x in SX for y in SY], "steel")
LCD = "LCD display 16 x 2"
inlid("Display", "Two lines of sixteen signs: volts, amps, the limit and what happened", SHOP, 2, LCD); put("Display", p.box(-78, 10, 64.4, 2, 46, 66), "solder_mask", p.lay("lcd_pcb", -78, 10, 2, 46))
put("Display", p.box(-73.8, 15.9, 66, -2.2, 40.1, 73.6, .6, .5).cut(p.box(-70.4, 19.6, 72.7, -5.6, 34.4, 80)), "black", p.lay("lcd_frame", -74, 15, -1, 41)); put("Display", p.box(-70.2, 19.8, 72.5, -5.8, 34.2, 72.72), "glass_front", p.lay("lcd", -70.2, 19.8, -5.8, 34.2))
inlid("Adapter board of the display", "Brings the display down to four wires: 5 V, GND, SDA, SCL", SHOP, 3, LCD)
put("Adapter board of the display", p.box(-59, 26.5, 54.8, -17, 45.5, 56.4, .4), "solder_mask"); put("Adapter board of the display", p.box(-58, 41.8, 56.4, -18, 44.3, 64.4), "black"); put("Adapter board of the display", p.box(-41, 32, 52.3, -33.5, 37.3, 54.7, .2), "chip"); put("Adapter board of the display", [p.box(-54.5, 32, 50, -45.5, 41, 54.8, .3)], "switch_blue"); put("Adapter board of the display", p.cyl(4, .8, -50, 36.5, 49.4), "brass")
put("Adapter board of the display", [p.box(-20.2, 30.9+2.54*k, 52.3, -17.8, 33.3+2.54*k, 54.8) for k in range(4)], "black"); put("Adapter board of the display", [p.box(-19.3, 31.8+2.54*k, 46.4, -18.7, 32.4+2.54*k, 52.3) for k in range(4)], "gold")
LCDPIN = {n: (-19, 32.1+2.54*k, 47) for k, n in enumerate(("GND", "VCC", "SDA", "SCL"))}
S1 = "Emergency stop button"
inlid("Red stop button", "Takes the 5 V from all relays by itself, without the program. Pressed it stays in; a turn lets it out", SHOP, 0, S1)
turned("Red stop button", [(0, 21), (0, 31), (15.5, 30.6), (19, 28.6), (20, 25.6), (19.6, 22), (15, 20), (11.6, 17.5), (11.6, 12), (0, 12)], (65, 25, 75), (0, 0, 1), "button_red"); turned("Red stop button", [(11.2, 0), (14.6, 0), (14.6, 9.5), (13.4, 12), (11.2, 12)], (65, 25, 75), (0, 0, 1), "yellow")
inlid("Contacts of the red button", "The closed pair feeds the relays; pressing opens it", SHOP, 3, S1)
put("Contacts of the red button", [p.cyl(21.6, 22, 65, 25, 53), p.cyl(29, 4, 65, 25, 67.9, .6)], "black"); put("Contacts of the red button", [p.box(52, 12, 45, 78, 38, 53, 2), p.box(54, 13, 28, 64.6, 37, 45, .8), p.box(65.4, 13, 28, 76, 37, 45, .8)], "bakelite"); put("Contacts of the red button", [p.box(55.4, y-3, 26.8, 63.2, y+3, 28, .3) for y in (17, 33)]+[p.box(66.8, y-3, 26.8, 74.6, y+3, 28, .3) for y in (17, 33)], "brass"); put("Contacts of the red button", [p.cyl(5, 1.2, x, y, 25.7).cut(p.box(x-3, y-.35, 25, x+3, y+.35, 26.2)) for x in (59.3, 70.7) for y in (17, 33)], "steel"); put("Contacts of the red button", p.box(54, 24, 27.8, 64.6, 26, 28.1), "button_red"); put("Contacts of the red button", p.box(65.4, 24, 27.8, 76, 26, 28.1), "button_green")
NC = ((59.3, 17, 25), (59.3, 33, 25))
def button(name, says, x, d, bom):
    inlid(name, says, SHOP, 0, bom); turned(name, [(0, 0), (d/2+2.4, 0), (d/2+2.4, 1.2), (d/2+1.4, 2.2), (d/2-.6, 2.4), (d/2-.8, 1.4), (0, 1.4)], (x, -28, 75), (0, 0, 1), "bakelite"); turned(name, [(0, 0), (d/2-1.2, 0), (d/2-1.2, 4.4), (d/2-2, 5.2), (0, 5.4)], (x, -28, 75.4), (0, 0, 1), "button_green")
    put(name, [p.cyl(d-.2, 9, x, -28, 66), p.box(x-d/2+.8, -28-d/2+.8, 58.5, x+d/2-.8, -28+d/2-.8, 66, 1)], "bakelite"); put(name, p.poly([(x+(d/2+2.2)*math.cos(math.radians(60*k)), -28+(d/2+2.2)*math.sin(math.radians(60*k))) for k in range(6)], 69.6, 71.9).cut(p.cyl(d-.3, 9, x, -28, 66)), "tin"); put(name, [p.box(x+s*2.6-.3, -29, 53, x+s*2.6+.3, -27, 58.6) for s in (-1, 1)], "gold")
    return [(x+s*2.6, -28, 53.6) for s in (-1, 1)]
START = button("START button", "Only this one switches on", 2, 10, "START push button"); RESET = button("RESET button", "Only clears; it never switches on", 34, 12, "RESET push button")
inlid("Switch for POWER or TEST", "Chooses between feeding a board and loading a source", SHOP, 0, "Toggle switch MTS-102"); put("Switch for POWER or TEST", p.box(-82, -34.5, 62, -74, -21.5, 71.8, .5), "switch_blue"); put("Switch for POWER or TEST", [p.box(-82.3, -30, 61.8, -73.7, -26, 72), p.cyl(5.8, 11.5, -78, -28, 71.8)], "steel"); turned("Switch for POWER or TEST", [(0, 0), (1.5, 0), (1.5, 6), (2.2, 9), (2.3, 11.4), (1.6, 12.6), (0, 12.8)], (-78, -28, 83), (0, .2, .98), "steel")
put("Switch for POWER or TEST", p.poly([(-78+4.6*math.cos(math.radians(60*k)), -28+4.6*math.sin(math.radians(60*k))) for k in range(6)], 75, 77).cut(p.cyl(5.7, 9, -78, -28, 72)), "steel"); put("Switch for POWER or TEST", [p.box(-79.1, y-.4, 57, -76.9, y+.4, 62) for y in (-32.7, -28, -23.3)], "gold")
S4 = {"middle": (-78, -28, 57.6), "test": (-78, -32.7, 57.6)}
inlid("Limit knob", "Sets where it cuts off, 0.10 to 1.50 A", SHOP, 0, "Knob for a 6 mm shaft"); turned("Limit knob", [(0, 3), (0, 14), (7.4, 14), (8.4, 13), (9.3, 1), (9.3, 0), (4, 0), (4, 3)], (-42, -28, 78.5), (0, 0, 1), "abs_cream"); put("Limit knob", p.box(-42.5, -23, 92.3, -41.5, -20, 92.7), "black")
inlid("Potentiometer", "10 k; the knob turns it, its middle leg tells the program the limit", SHOP, 2, "Potentiometer 10 k"); put("Potentiometer", [p.cyl(17, 8.4, -42, -28, 63.4, .8)], "tin"); put("Potentiometer", p.cyl(6.9, 9.6, -42, -28, 71.8), "brass"); put("Potentiometer", p.box(-49, -39, 63.6, -35, -29, 64.8, .5), "tan_disc"); put("Potentiometer", [p.box(-42+q-.8, -43.5, 63.9, -42+q+.8, -37, 64.4, .3) for q in (-5, 0, 5)], "gold")
RV = {k: (-42+q, -42.4, 64) for k, q in (("cw", -5), ("mid", 0), ("ccw", 5))}

# ---------------------------------------------------------------- walls
def post(name, x, mat, says):
    new(name, says, SHOP, 5, "4 mm binding posts"); turned(name, [(0, .05), (7, .05), (7, 3), (5.4, 4), (5.4, 7), (6.4, 7.4), (6.4, 17), (5.6, 18), (2.1, 18), (2.1, 9), (0, 9)], (x, -60, 42), (0, -1, 0), mat); turned(name, [(4.1, 0), (6.8, 0), (6.8, 2), (4.1, 2)], (x, -54, 42), (0, -1, 0), mat)
    put(name, along(3.9, 18, (x, -42, 42), (0, -1, 0)), "brass"); put(name, along(7.6, 2.4, (x, -51.5, 42), (0, -1, 0)).cut(along(3.8, 9, (x, -46, 42), (0, -1, 0))), "brass"); put(name, [along(6.6, .8, (x, -48.8, 42), (0, -1, 0)), p.box(x-1.6, -49.6, 36, x+1.6, -48.8, 41)], "tin")
post("OUT red post", -76, "button_red", "Plus of the board under test: 12 V, switched and limited"); post("OUT black post", -57, "bakelite", "Minus of the board under test"); post("TEST red post", 57, "button_red", "Plus of the charger or battery under test"); post("TEST black post", 76, "bakelite", "Minus of the charger or battery under test")
def fuse(name, x, y, s, says):
    new(name, says, SHOP, 5, "Fuse holder for the panel"); ax = (-s, 0, 0); turned(name, [(0, .05), (7.8, .05), (7.8, 3), (6.8, 9), (5.8, 10), (0, 10)], (x, y, 44), (s, 0, 0), "bakelite"); put(name, along(12.2, 30, (x-s*30, y, 44), (s, 0, 0), .6), "bakelite"); put(name, along(8.4, 6, (x-s*36, y, 44), (s, 0, 0)), "bakelite")
    turned(name, [(6.3, 0), (8.8, 0), (8.8, 2.4), (6.3, 2.4)], (x-s*6.6, y, 44), (s, 0, 0), "tin"); a, b_ = sorted((x-s*36, x-s*43)); put(name, p.box(a, y-1.5, 43.6, b_, y+1.5, 44.4, .3), "tin"); a, b_ = sorted((x-s*29, x-s*37)); put(name, p.box(a, y+5.9, 42, b_, y+6.7, 46, .3), "tin")
    return (x-s*42, y, 44), (x-s*36, y+6.4, 44)
F1E, F1S = fuse("Fuse F1", -100, -20, -1, "2 A: guards the box and the adapter"); F2E, F2S = fuse("Fuse F2", 100, -26, 1, "2 A: guards what is on TEST")
new("12 V socket", "For the adapter's plug, plus in the middle", SHOP, 5, "DC socket for the panel"); turned("12 V socket", [(3.2, .05), (7.4, .05), (7.4, 2), (6.6, 2.6), (3.2, 2.6)], (-100, 28, 30), (-1, 0, 0), "bakelite"); put("12 V socket", along(11.8, 13, (-87, 28, 30), (-1, 0, 0)).cut(along(6.4, 20, (-90, 28, 30), (-1, 0, 0))), "bakelite"); put("12 V socket", along(2, 9, (-90, 28, 30), (-1, 0, 0)), "steel"); turned("12 V socket", [(6, 0), (8.4, 0), (8.4, 2.4), (6, 2.4)], (-93.6, 28, 30), (-1, 0, 0), "tin"); put("12 V socket", [p.box(-87, 27, 29.6, -80.5, 29, 30.4, .3), p.box(-87, 31.6, 27, -81, 32.4, 31, .3)], "tin")
J1P, J1M = (-81.4, 28, 30), (-81.8, 32, 29)

# ---------------------------------------------------------------- the load on the back wall
new("Heat sink", "Gives off the heat of the two load resistors; 56 degrees reckoned, not measured", SHOP, 5, "Aluminium heat sink")
put("Heat sink", p.box(-50, 60.1, -2.5, 50, 64.7, 66.5), "aluminium"); put("Heat sink", [p.box(-50, 64.7, -2.5+i*2.623, 50, 96, -1.7+i*2.623) for i in range(27)], "aluminium"); put("Heat sink", [along(5.4, 1.8, (x, 55.9, z), (0, -1, 0), .4) for x in (-45, 45) for z in (8, 54)], "steel")
def load(name, x, says):
    new(name, says, SHOP, 4, "Aluminium-clad power resistor 10 ohm 25 W 5 %"); put(name, p.box(x-14, 57.2, 18, x+14, 60, 46, .6).cut(along(3.4, 9, (x+11, 53, 41.5), (0, 1, 0))).cut(along(3.4, 9, (x-11, 53, 22.5), (0, 1, 0))), "anodised_gold")
    c = p.box(x-8, 46.2, 18.4, x+8, 57.4, 45.6).edges("|Z").fillet(2.4)
    for q in (-5, -2.5, 0, 2.5, 5): c = c.cut(p.box(x+q-.55, 45, 10, x+q+.55, 48.4, 60))
    for q in (49.6, 52, 54.4): c = c.cut(p.box(x-9, q-.5, 10, x-6.4, q+.5, 60)).cut(p.box(x+6.4, q-.5, 10, x+9, q+.5, 60))
    put(name, c, "anodised_gold"); put(name, [along(9, 1.2, (x, 52, z), (0, 0, s)) for z, s in ((45.6, 1), (18.4, -1))], "black"); put(name, [p.cyl(2, 6, x, 52, 46.6), p.cyl(2, 6, x, 52, 11.4), p.box(x-2, 51.6, 51, x+2, 52.4, 57, .3), p.box(x-2, 51.6, 7, x+2, 52.4, 13, .3)], "tin"); put(name, [along(5.4, 1.8, (x+s*11, 57.2, z), (0, -1, 0), .4) for s, z in ((1, 41.5), (-1, 22.5))], "steel")
    return (x, 51.4, 55), (x, 51.4, 9)
RL1A, RL1B = load("Load resistor RL1", -20, "10 ohm: alone it loads anything up to 6.5 V"); RL2A, RL2B = load("Load resistor RL2", 10, "10 ohm: in line with RL1 above 6.5 V")
new("Thermal fuse", "Opens for good at 95 degrees if the heat sink gets too hot", SHOP, 4, "Thermal fuse RH 95 C"); put("Thermal fuse", p.box(28, 55.2, 27, 36, 60, 38, .6), "bakelite"); put("Thermal fuse", [p.cable([(x, 57.4, 27), (x, 57, 20), (x+s*3, 56, 14)], .8) for x, s in ((29.6, -1), (34.4, 1))], "tin"); put("Thermal fuse", [p.box(26, 54.4, 30.5, 38, 55.1, 36.5), p.box(25.6, 54.4, 30.5, 26.3, 60, 36.5), p.box(37.7, 54.4, 30.5, 44, 60, 36.5)], "tin"); TFA, TFB = (37.4, 56, 14), (26.6, 56, 14)

# ---------------------------------------------------------------- the controller board
new("Standoffs", "10 mm, under both boards", CAD, 6, "Standoffs M3"); parts.standoffs(p, "Standoffs", [(-82.5, -46.5), (.5, -46.5), (-82.5, 16.5), (.5, 16.5), (10.5, -50.5), (77.5, -50.5), (10.5, -1.5), (77.5, -1.5)], 4, 14); put("Standoffs", [p.screw(x, y, ZB, 5.4, 1.6) for x, y in ((-82.5, -46.5), (.5, -46.5), (-82.5, 16.5), (.5, 16.5), (10.5, -50.5), (77.5, -50.5), (10.5, -1.5), (77.5, -1.5))], "steel")
CB = "Controller board"; new(CB, "Prototype board 90 x 70 mm that carries controller, supply and sensor", CAD, 5, "Prototype board"); parts.module(p, CB, -86, -50, 4, 20, 14, "perf", holes=[(-82.5, -46.5), (.5, -46.5), (-82.5, 16.5), (.5, 16.5)], d=3.2)
BX, BY = lambda k: -83.4+2.54*k, lambda k: -47.0+2.54*k
NA = "Arduino Nano"; new(NA, "The controller: measures ten times a second, compares and lets go", SHOP, 3, NA); zn = ZB+2.54
parts.module(p, NA, -76.6, -2.9, -33.4, 14.9, zn, "nano"); zn += 1.6
put(NA, [p.box(-74.05, y-1.25, ZB, -35.95, y+1.25, ZB+2.5) for y in (-1.62, 13.62)], "black"); put(NA, [p.cyl(1.5, .7, -72.78+2.54*k, y, zn, .3) for k in range(15) for y in (-1.62, 13.62)], "tin")
put(NA, p.box(-41, 2.1, zn, -31.8, 9.9, zn+3.9, .5), "tin"); put(NA, p.box(-31.9, 3, zn+.6, -31.7, 9, zn+3.3), "black"); parts.chip(p, NA, -58.8, 2.4, 7, 7, zn, 1.0, "mcu"); put(NA, [p.box(-55.3-3.3+.8*k, y, zn, -55.3-3.3+.8*k+.35, y+1, zn+.3) for k in range(8) for y in (1.5, 9.3)], "tin"); put(NA, p.box(-68.5, 4.2, zn, -64.5, 8.2, zn+1.6, .3), "tin"); put(NA, p.cyl(2.2, 1, -66.5, 6.2, zn+1.6), "black"); put(NA, [p.box(-49+3*k, 10.6, zn, -47.4+3*k, 11.4, zn+.7) for k in range(4)], "led"); put(NA, p.box(-47.4, 3.4, zn, -44.2, 7.6, zn+1.3, .5), "steel"); parts.pins(p, NA, -73.6, 3.5, zn, 2, 3, up=5.5)
TOP = {n: (-37.22-2.54*k, 13.62, zn) for k, n in enumerate("D13 3V3 AREF A0 A1 A2 A3 A4 A5 A6 A7 5V RST GND VIN".split())}; BOT = {n: (-37.22-2.54*k, -1.62, zn) for k, n in enumerate("D12 D11 D10 D9 D8 D7 D6 D5 D4 D3 D2 GND RST RX TX".split())}
U1 = "5 V converter"; new(U1, "LM2596: makes 5.00 V out of 12 V for the controller, the display and the relays", SHOP, 3, "LM2596S"); z = parts.module(p, U1, -47.5, -47.5, -4.5, -26.5, ZB+4.6, "buck", holes=[(-40.5, -29.5), (-11.5, -44.5)])
put(U1, [p.box(x-1.2, y-1.2, ZB, x+1.2, y+1.2, ZB+4.6) for x in (-45.3, -6.7) for y in (-45.3, -28.7)], "black"); parts.can(p, U1, -41.5, -39, z+.9, 8, 10.4, "steel"); parts.can(p, U1, -10.5, -34.6, z+.9, 8, 10.4, "steel"); put(U1, [p.box(x-4.2, y-4.2, z, x+4.2, y+4.2, z+.9, .8) for x, y in ((-41.5, -39), (-10.5, -34.6))], "black")
put(U1, p.box(-35.6, -36.4, z, -25.6, -27.8, z+4.4, .4, .2), "chip", p.lay("lm", -35.6, -36.4, -25.6, -27.8)); put(U1, p.box(-36, -28.6, z, -25.2, -27, z+1.3), "tin"); put(U1, [p.box(-34.8+1.7*k, -41.2, z, -33.9+1.7*k, -36.2, z+.6) for k in range(5)], "tin")
put(U1, p.box(-24.3, -43.6, z, -12.3, -31.6, z+6.6, 2.6, .6), "can_black"); put(U1, p.cyl(9.4, .1, -18.3, -37.6, z+6.6), "resistor"); put(U1, p.box(-21, -31, z, -11.6, -26.7, z+10, .3), "switch_blue"); put(U1, p.cyl(2.2, 1.4, -13, -28.8, z+10).cut(p.box(-15, -29.05, z+11, -11, -28.55, z+12)), "brass"); put(U1, p.box(-33, -46.2, z, -26.6, -42.4, z+2.3, .3), "resistor"); put(U1, [p.box(-34.2, -45.2, z, -33, -43.4, z+1.4), p.box(-26.6, -45.2, z, -25.4, -43.4, z+1.4)], "tin")
U1P = {"IN+": (-45.3, -28.7, z), "IN-": (-45.3, -45.3, z), "OUT+": (-6.7, -28.7, z), "OUT-": (-6.7, -45.3, z)}
U2 = "Current sensor"; new(U2, "GY-471: gives 1 V for every amp that goes to the board under test. The whole limit rests on it", SHOP, 3, "GY-471"); z2 = parts.module(p, U2, -29.5, -22, -4.5, -2, ZB+2.5, "sensor", holes=[(-25.5, -6), (-8.5, -6)])
put(U2, p.box(-24.6, -20.7, ZB, -9.4, -18.2, ZB+2.5), "black"); put(U2, [p.cyl(1.5, .7, -23.35+2.54*k, -19.45, z2, .3) for k in range(6)], "tin"); parts.chip(p, U2, -19.5, -13, 5, 4, z2, 1.5, "max", 4, 1.27); parts.small_parts(p, U2, [(-28.5, -17), (-5.5, -17), (-5.5, -9), (-28.5, -9)], [(-21, -14.6, -13, -7.4)], z2, tries=14, seed=5, sizes=((2, 1.2, .6), (1.6, .8, .5)))
U2P = {n: (-23.35+2.54*k, -19.45, z2+.4) for k, n in enumerate(("RS+", "GND", "OUT", "SIGN", "GND2", "RS-"))}
Q1 = "Transistor Q1"; new(Q1, "Lets no current in when the adapter's plus is outside", ROOM.replace("values", "kind"), 3, "P-channel MOSFET"); put(Q1, p.box(-82.2, -25.1, ZB+.5, -75.8, -19, ZB+2.8, .2), "chip"); put(Q1, [p.box(-81.6, -19.4, ZB+.1, -76.4, -17.8, ZB+.7), p.box(-81.7, -28.6, ZB+.1, -80.9, -25, ZB+.7), p.box(-77.1, -28.6, ZB+.1, -76.3, -25, ZB+.7)], "tin")
def lying(name, a, b_, d, L, mat, bands=(), z=ZB):
    """a part with two wire legs, lying between two holes"""
    a, b_ = np.array(a, float), np.array(b_, float); u = (b_-a)/np.linalg.norm(b_-a); m = (a+b_)/2; h = z+d/2+.2; s, e = m-u*L/2, m+u*L/2; ax = (float(u[0]), float(u[1]), 0)
    put(name, along(d, L, (*s, h), ax, min(.5, d*.2)), mat); put(name, [p.cable([(*s, h), (*(a+u*.4), h), (*a, z-.4)], .6), p.cable([(*e, h), (*(b_-u*.4), h), (*b_, z-.4)], .6)], "tin")
    for q, w, m2 in bands: put(name, along(d+.06, w, (*(s+u*q), h), ax), m2)
C1 = "Capacitor C1"; new(C1, "2200 uF: keeps the controller awake through a short circuit", ROOM.replace("values", "size"), 3, "Electrolytic capacitor 2200"); put(C1, along(16, 25, (-75, -34, ZB+8.1), (1, 0, 0), 1.0), "can_black"); put(C1, along(13.4, .1, (-75.1, -34, ZB+8.1), (1, 0, 0)), "steel"); put(C1, along(16.06, 21, (-73, -34, ZB+8.1), (1, 0, 0)).intersect(p.box(-74, -28, 0, -48, -20, 60)), "abs_cream"); put(C1, [p.cable([(-50, y, ZB+8), (-48.8, y, ZB+7), (-48.6, y, ZB)], .8) for y in (-37.7, -30.3)], "tin")
new("Diode D1", "Keeps C1 full when the 12 V falls; silver ring towards C1", ROOM, 3, "Schottky diode 1N5822"); lying("Diode D1", (-72.6, -22.4), (-58.4, -22.4), 5, 9, "bakelite", [(6.8, 1.2, "tin")])
new("Diode DZ1", "15 V: protects the gate of Q1", ROOM, 3, "Zener diode 15 V"); lying("Diode DZ1", (-84, -12.4), (-73.4, -12.4), 2.7, 4.4, "glass_diode", [(.4, .7, "black")])
RS = "Small resistors"; new(RS, "R1, R2 and R4 to R17: dividers and pull-downs that bring every voltage into the controller's range", ROOM, 3, "Resistor kit 1/4 W")
VAL = {"47k": ("yellow", "wire_blue", "black", "button_red"), "10k": ("wire_brown", "black", "black", "button_red"), "1M": ("wire_brown", "black", "black", "yellow"), "100k": ("wire_brown", "black", "black", "wire_orange"), "4k7": ("yellow", "wire_blue", "black", "wire_brown"), "5k1": ("wire_green", "wire_brown", "black", "wire_brown")}
R = {}; row = [("R1", "47k"), ("R7", "10k"), ("R4", "47k"), ("R8", "10k"), ("R15", "47k"), ("R9", "10k"), ("R16", "47k"), ("R10", "10k"), ("R13", "47k"), ("R17", "10k"), ("R14", "5k1"), ("R12", "4k7"), ("R5", "1M"), ("R11", "100k"), ("R6", "10k")]
def resistor(n, v, a, b_): lying(RS, a, b_, 2.4, 6.3, "resistor_blue", [(.55, .55, VAL[v][0]), (1.65, .4, VAL[v][1]), (2.55, .4, VAL[v][2]), (3.45, .4, VAL[v][3]), (5.1, .5, "wire_brown")]); R[n] = ((*a, ZB+.8), (*b_, ZB+.8))
for k, (n, v) in enumerate(row): resistor(n, v, (-69.4+2.54*k, -7.0), (-69.4+2.54*k, -17.2))
resistor("R2", "10k", (-84, -7.4), (-73.8, -7.4))
new("Small capacitors", "C2 to C7, 0.1 uF: calm the readings", ROOM, 3, "Ceramic capacitor 0.1"); 
for k in range(6): put("Small capacitors", p.box(-70+5.08*k, 16.6, ZB+2, -65.8+5.08*k, 19, ZB+6, .9, .5), "tan_disc"); put("Small capacitors", [p.cyl(.5, 2.4, -67.9+q+5.08*k, 17.8, ZB-.2) for q in (-1.27, 1.27)], "tin")
new("Transistor Q2", "Tells the controller that something is on TEST", ROOM, 3, "NPN transistor 2N3904"); put("Transistor Q2", p.cyl(4.6, 4.6, -81, 5, ZB+4, .1).cut(p.box(-90, 6.2, 0, -70, 12, 60)), "bakelite"); put("Transistor Q2", [p.cyl(.5, 4.4, -81+1.27*k, 5, ZB-.2) for k in (-1, 0, 1)], "tin")
new("GND wire", "Thick bare wire under the board: every minus goes there", "place: the drawing of the controller board", 4, "Wire AWG 20"); put("GND wire", p.cable([(-74, -4.8, 12.9), (-40, -4.8, 12.9), (0, -4.8, 12.9)], 1.4), "copper_bare"); GND = lambda x: (x, -4.8, 13)
new("Guard at the OUT posts", "TVS1 swallows spikes, R3 empties the posts; both straight across the two posts", "the guide, step 3", 4, "TVS diode P6KE24CA"); lying("Guard at the OUT posts", (-75, -44.4), (-58, -44.4), 3.4, 7.4, "bakelite", z=40.2); lying("Guard at the OUT posts", (-75, -47.6), (-58, -47.6), 2.4, 6.3, "resistor_blue", [(.55, .55, "button_red"), (1.65, .4, "button_red"), (3.45, .4, "wire_brown")], z=43)

# ---------------------------------------------------------------- the relay board
RB = "Relay board"; new(RB, "Four relays switched by low signals; three are used, the fourth is the spare", SHOP, 4, "4-channel relay module"); zr = parts.module(p, RB, 6.5, -54, 81.5, 1, 14, "relays", holes=[(10.5, -50.5), (77.5, -50.5), (10.5, -1.5), (77.5, -1.5)], d=3.2)
RX = [16.25+18.5*k for k in range(4)]; KP = {}
for k, x in enumerate(RX):
    parts.chip(p, RB, x-2.3, -44, 4.6, 6.5, zr, 3.4, "opto"); put(RB, [p.box(x-6.6, -43, zr, x-4.6, -41.8, zr+.8), p.box(x-6.6, -39.6, zr, x-4.6, -38.4, zr+.8), p.box(x+4.2, -43, zr, x+6.2, -41.8, zr+.8)], "resistor"); put(RB, p.box(x+4.2, -39.6, zr, x+5.8, -38.8, zr+.7), "led" if k else "led"); put(RB, p.box(x-1.5, -36, zr, x+1.5, -34.6, zr+1.1), "chip")
    parts.terminals(p, RB, x-5.08, -6.8, zr, 3); KP[k+1] = {n: (x+q, -1.6, zr+3) for n, q in (("NO", -5.08), ("COM", 0), ("NC", 5.08))}
    n = f"Relay K{k+1}"; new(n, ("Joins 12 V to the red OUT post", "Puts RL1 on the TEST posts, up to 6.5 V", "Puts RL1 and RL2 in line on the TEST posts, above 6.5 V", "Spare: takes over if one of the others welds")[k], SHOP, 3, "4-channel relay module"); put(n, p.box(x-7.7, -32, zr, x+7.7, -13, zr+15.2, .6, .4), "relay_blue", p.lay("relay", x-7.7, -32, x+7.7, -13))
parts.pins(p, RB, 37.65, -50.5, zr, 6); RP = {n: (37.65+2.54*k, -50.5, zr+7.6) for k, n in enumerate(("GND", "IN1", "IN2", "IN3", "IN4", "VCC"))}; put(RB, [p.box(72, -44, zr, 74.4, -36.6, zr+2.5), p.box(71.9, -41.6, zr+2.6, 74.5, -36.5, zr+8, .3)], "switch_blue")

# ---------------------------------------------------------------- what stands round it
kw = dict(around=True)
new("Router adapter 12 V", "Out of a scrapped router, closed as it is; its label decides", CAD, None, "12 V plug-in adapter", **kw); put("Router adapter 12 V", p.box(-251, 94, -6, -179, 136, 24, 5, 3), "bakelite"); put("Router adapter 12 V", p.box(-245, 98, 24, -185, 132, 24.15, 1), "white", p.lay("label_box", -245, 98, -185, 132))
new("Cable of the router adapter", "", CAD, None, "12 V plug-in adapter", **kw); put("Cable of the router adapter", p.cable([(-179, 115, 9), (-160, 113, 3), (-143, 84, 0), (-137, 44, 14), (-129, 29, 29), (-119, 28, 30)], 4), "wire_black"); turned("Cable of the router adapter", [(0, 0), (4.8, 0), (5, 3), (5, 13), (3.4, 18), (0, 18)], (-103, 28, 30), (-1, 0, 0), "bakelite")
DY, DX = (20, 22) if RUNNING else (0, 0)      # running, what is tried lies close to the posts
new("Router board under test", "Whatever is tried on OUT", CAD, None, "-", **kw); parts.module(p, "Router board under test", -165+DX, -186+DY, -55+DX, -114+DY, -6, "dut"); parts.chip(p, "Router board under test", -110+DX, -154+DY, 16, 16, -4.4, 1.5, None); put("Router board under test", p.box(-117+DX, -185+DY, -4.4, -67+DX, -169+DY, 8.6, .4), "tin"); [parts.can(p, "Router board under test", -152+DX, y+DY, -4.4, 8, 11) for y in (-130, -142)]
parts.small_parts(p, "Router board under test", [(-164+DX, -185+DY), (-56+DX, -185+DY), (-56+DX, -115+DY), (-164+DX, -115+DY)], [(-118+DX, -186+DY, -66+DX, -168+DY), (-112+DX, -156+DY, -92+DX, -136+DY), (-158+DX, -148+DY, -146+DX, -124+DY), (-100, -126, -56, -92)], -4.4, tries=260, seed=3, sizes=((2, 1.2, .6), (3.2, 1.6, .9), (1.6, .8, .6)))
new("Phone battery under test", "One cell between 3.5 and 4.45 V, whole and in its own holder", CAD, None, "-", **kw); put("Phone battery under test", p.box(69, -185+DY, -6, 121, -115+DY, -1.8, 3, .6), "cell", p.lay("cell", 69, -185+DY, 121, -115+DY))
def clip(q, x, y, z, mat, at=-1):
    """a crocodile clip that bites a pad, its boot towards the lead"""
    put(q, p.box(x-3.1, y+9, z+.6, x+3.1, y+27, z+7.4, 2.2, 1.2), mat); put(q, [p.poly([(x-2.4, y+10), (x+2.4, y+10), (x+1.3, y-9), (x-1.3, y-9)], z+k, z+k+.7, .4) for k in (.2, 4.2)], "steel"); put(q, [p.box(x-1.2, y-9+1.6*k, z+.9, x+1.2, y-8.4+1.6*k, z+1.5) for k in range(6)], "steel"); put(q, p.cyl(3, 6, x, y+8, z+.6), "steel")
if RUNNING:
    put("Router board under test", [p.box(x-4, -118, -4.4, x+4, -108, -4.25, .6) for x in (-88, -70)], "tin"); put("Phone battery under test", p.box(78, -99, -6, 116, -88, -4.6, .8), "solder_mask"); put("Phone battery under test", [p.box(x-4, -98, -4.6, x+4, -89.6, -4.45, .5) for x in (87, 107)], "gold"); put("Phone battery under test", [p.box(x-1, -103, -4.4, x+1, -95, -3.6, .3) for x in (92, 97, 102)], "flex")
for n, x, x2, y2, zc, m in (("OUT red", -76, -85, -122, -2, "wire_red"), ("OUT black", -57, -70, -122, -2, "wire_black"), ("TEST red", 57, 100, -112, -1, "wire_red"), ("TEST black", 76, 112, -112, -1, "wire_black")):
    q = new(f"Test lead {n}", "4 mm plug to crocodile clip"+("; its fuse F3, 2 A, sits in it" if n == "TEST red" else ""), CAD, None, "Test leads, 4 mm plugs", **kw); turned(q, [(0, 0), (4.6, 0), (4.6, 18), (3, 24), (0, 24)], (x, -77, 42), (0, -1, 0), "button_red" if "red" in n else "bakelite"); put(q, p.cable(LEAD := [(x, -100, 42), (x, -108, 34), ((x+x2)/2, -112, 8), (x2, y2+4, zc+3), (x2, y2-8, zc+1.5)], 3.2), m); LEAD = LEAD if not RUNNING else (lambda a, b, e: [(x, -100, 42), (x, -107, 37), (x*.5+a*.5, -112, 22), (a, e+44-34, 6), (a, e+27, zc+3.4)])({"OUT red": -88, "OUT black": -70, "TEST red": 87, "TEST black": 107}[n], 0, -113 if "OUT" in n else -94); RUNNING and (UNITS[q]["parts"].pop(), clip(q, LEAD[-1][0], LEAD[-1][1]-27, -5, "button_red" if "red" in n else "bakelite"), put(q, p.cable(LEAD, 3.2), m)); UNITS[q]["runs"] = [{"is": n, "wire": "power" if "OUT" in n else "charge", "at": [(x, -62, 42)]+[tuple(map(float, q)) for q in cable(LEAD, 3.2).line(16)], "d": 3.2, "quiet": True}]

# ---------------------------------------------------------------- wires, each from its line in the table
a_ = math.radians(OPEN)
def L(q):
    """a place in the closed lid, where it is when the lid lies open"""
    x, y, z = q[0]+100, q[1], q[2]-60; return (x*math.cos(a_)+z*math.sin(a_)-100, y, -x*math.sin(a_)+z*math.cos(a_)+60)
def wire(name, a, b_, d, mat, is_, kind, line, says=None, figures=None, via=(), of=None, frm=None, to=None, quiet=True, flows=False, open_=False, lift=9):
    a, b_ = tuple(map(float, a)), tuple(map(float, b_)); way = list(via) or [((a[0]*.8+b_[0]*.2), (a[1]*.8+b_[1]*.2), max(a[2], b_[2])+lift), ((a[0]*.2+b_[0]*.8), (a[1]*.2+b_[1]*.8), max(a[2], b_[2])+lift)]; pts = [a, *way, b_]
    unit(name, says or "", WAY % line, 2, None, False, runs=[dict({"is": is_, "wire": kind, "a": frm, "b": to, "at": [tuple(map(float, q)) for q in cable(pts, d).line(96 if RUNNING else 22)], "d": d}, **({"figures": figures} if figures else {}), **({"quiet": True} if quiet else {}), **({"flows": True} if flows else {}))], bom="Wire AWG 20" if d > 1.5 else "Wire and rubber from scrap", **({"when": "open"} if open_ else {}))
    put(name, p.cable(pts, d), mat)
T_, S_ = 1.9, 1.15; IN12, OUTL, SRC = {"v": 12, "a_max": 2}, {"v": 12, "a_max": 1.5}, {"v": [3.5, 21], "a_max": 2}
hot = dict(quiet=False, flows=True)
wire("Red wire, socket to F1", J1P, F1E, T_, "wire_red", "from the adapter through fuse F1", "power", 1, "12 V from the adapter", IN12, [(-70, 26, 36), (-56, 6, 46), (-53, -14, 46)], frm="12 V socket", to="Fuse F1", **hot)
wire("Red wire, F1 to Q1", F1S, (-79, -18.4, ZB+1), T_, "wire_red", "from the adapter through fuse F1", "power", 2, "12 V behind the fuse", IN12, [(-66, -10, 40), (-79, -10, 30), (-80, -14, 20)], frm="Fuse F1", to=Q1, **hot)
wire("Red wire, Q1 to the sensor", (-76.7, -28.4, ZB+1), (-23.35, -19.45, ZB+1), T_, "wire_red", "from the adapter through fuse F1", "power", "3 to 5", "12 V behind the reverse guard; it also feeds D1", IN12, [(-74, -25.4, ZB+1.6), (-56, -24.6, ZB+1.2), (-34, -24.2, ZB+1.2), (-26, -22.6, ZB+1.2)], frm=Q1, to=U2, **hot)
wire("Red wire, D1 to C1 and the converter", (-58.4, -22.4, ZB+1), U1P["IN+"], T_, "wire_red", "held 12 V", "power", "14 and 15", "12 V that stays for a moment when the rest falls", {"v": 12}, [(-54, -23.4, ZB+3), (-49, -26, ZB+7)], frm="Diode D1", to=U1, flows=True)
wire("Red wire, sensor to K1", U2P["RS-"], KP[1]["COM"], T_, "wire_red", "to the board under test, cut at the limit", "power", 9, "12 V, measured", OUTL, [(-8, -12, z2+8), (4, 3, zr+9), (15.5, 5, zr+5)], frm=U2, to="Relay K1", **hot)
wire("Red wire, K1 to OUT", KP[1]["NO"], (-76, -48.2, 37), T_, "wire_red", "to the board under test, cut at the limit", "power", 10, "12 V to the board under test, cut off at the limit set on the knob", OUTL, [(10, 6, zr+6), (2, 2, 40), (-22, -40, 41), (-60, -36, 33), (-75, -40, 32)], frm="Relay K1", to="OUT red post", **hot)
wire("Red wire, TEST to F2", (57, -48.2, 37), F2E, T_, "wire_red", "from the charger or battery under test", "charge", 64, "From the charger or battery under test", SRC, [(56, -42, 34), (54, -34, 38)], frm="TEST red post", to="Fuse F2", **hot)
wire("Red wire, F2 to the thermal fuse", F2S, TFA, T_, "wire_red", "from the charger or battery under test", "charge", 66, "Behind the fuse F2", SRC, [(66, -8, 40), (70, 26, 26), (52, 50, 16)], frm="Fuse F2", to="Thermal fuse", **hot)
wire("Red wire, thermal fuse to K2", TFB, KP[2]["COM"], T_, "wire_red", "from the charger or battery under test", "charge", 67, "To both load relays", SRC, [(24, 44, 11), (32, 18, 14), (34.6, 4, zr+3)], frm="Thermal fuse", to="Relay K2", **hot)
wire("Red wire, K2 to K3", KP[2]["COM"], KP[3]["COM"], T_, "wire_red", "from the charger or battery under test", "charge", 68, "The same point on K3", SRC, [(36, 5, zr+4), (52, 5, zr+4)], frm="Relay K2", to="Relay K3", flows=True)
wire("Red wire, K2 to RL1", KP[2]["NO"], RL1B, T_, "wire_red", "from the charger or battery under test", "charge", 70, "Loads the source with 10 ohm", {"v": [3.5, 6.5], "a_max": .65}, [(27, 10, zr+4), (2, 34, 10), (-18, 45, 6)], frm="Relay K2", to="Load resistor RL1", flows=True)
wire("Red wire, RL1 to RL2", RL1B, RL2B, T_, "wire_red", "from the charger or battery under test", "charge", 71, "Puts both resistors in line", None, [(-16, 47.6, 5.6), (6, 47.6, 5.6)], frm="Load resistor RL2", to="Load resistor RL1", flows=False)
wire("Red wire, K3 to RL2", KP[3]["NO"], RL2A, T_, "wire_red", "from the charger or battery under test", "charge", 73, "Loads the source with 20 ohm", {"v": [6.5, 21], "a_max": 1.05}, [(47, 10, zr+8), (34, 34, 48), (14, 46, 60)], frm="Relay K3", to="Load resistor RL2", flows=True)
for n, a, frm, line, via in (("socket", J1M, "12 V socket", 50, [(-78, 24, 27), (-79, 4, 20), (-77, -4, 13)]), ("OUT black", (-57, -48.2, 37), "OUT black post", 39, [(-54, -44, 32), (-52, -24, 30), (-72.6, -10, 24), (-74.6, -5, 14)]), ("TEST black", (76, -48.2, 37), "TEST black post", 40, [(82, -40, 36), (83.6, 4, 34), (40, 12, 22), (6, 2, 15)]), ("RL1", RL1A, "Load resistor RL1", 41, [(-24, 42, 58), (-22, 26, 40), (-6, 22, 18), (2, 4, 13)])):
    wire(f"Black wire, {n}", a, GND(-74 if n in ("socket", "OUT black") else 0), T_, "wire_black", "GND", "ground", line, "Minus, to the one GND wire", None, via, frm=frm, to="GND wire")
wire("Orange wire, 5 V to the Nano", U1P["OUT+"], TOP["5V"], S_, "wire_orange", "for controller, display and relays", "low", 16, "5.00 V, set with the brass screw", {"v": 5}, [(-2, -24, ZB+14), (-1, 10, ZB+13), (-30, 20, ZB+13), (-60, 18, ZB+9)], frm=U1, to=NA, **hot)
wire("Orange-white wire, D5 to the relays", (R["R6"][0]), RP["VCC"], S_, "wire_orange", "5 V through the red button", "low", "21 to 23", "5 V that the red button cuts: the relays live on it, D5 sees it", {"v": 5}, [(-31, -6, 34), (8, -34, 40), (46, -50, 34)], frm=RS, to=RB, flows=True)
wire("Brown wire, GND of the relays", GND(-2), RP["GND"], S_, "wire_brown", "GND", "ground", 30, "Minus of the relay board", None, [(5, -8, 14), (5, -40, 24), (28, -52, 32)], frm="GND wire", to=RB)
for n, pin, k, m, says in (("Blue wire, D7 to IN1", "D7", "IN1", "wire_blue", "Low: K1 closes, OUT is live"), ("Blue-white wire, D8 to IN2", "D8", "IN2", "wire_blue", "Low: K2 closes, 10 ohm on TEST"), ("Green wire, D9 to IN3", "D9", "IN3", "wire_green", "Low: K3 closes, 20 ohm on TEST")):
    i = int(k[2]); wire(n, BOT[pin], RP[k], S_, m, k, "signal", 86+i, says, None, [(BOT[pin][0]+3, -5, 32+i), (0, -32-i, 38+i), (34, -49, 33+i)], frm=NA, to=RB)
wire("Yellow wire, sensor to A0", U2P["OUT"], R["R12"][1], S_, "yellow", "amps, 1 V for 1 A", "signal", 51, "The measured current as a voltage: 1 V for 1 A", None, [(-19, -23.6, z2+5), (-36, -22.6, z2+4), (-41, -19.4, ZB+4)], frm=U2, to=RS)
hinge = lambda k: [(-101-.2*k, -4+1.3*k, 72-.3*k), (-92, -4+1.3*k, 61), (-86, -3+1.2*k, 42)]           # the looms go over the left edge, in one bundle
looms = [("Orange wire, 5 V to the display", LCDPIN["VCC"], TOP["5V"], "wire_orange", "5 V", "low", 18, "5 V for the display", {"v": 5}, "Adapter board of the display", NA), ("Brown wire, GND of the display", LCDPIN["GND"], TOP["GND"], "wire_brown", "GND", "ground", 31, "Minus of the display", None, "Adapter board of the display", NA),
    ("Blue wire, SDA", LCDPIN["SDA"], BOT["D10"], "wire_blue", "text for the display", "data", 90, "D10: what the display shows", None, NA, "Adapter board of the display"), ("Blue-white wire, SCL", LCDPIN["SCL"], BOT["D11"], "wire_blue", "text for the display", "data", 91, "D11: the beat to it", None, NA, "Adapter board of the display"),
    ("Green wire, knob to A1", RV["mid"], TOP["A1"], "wire_green", "the limit", "signal", "55 to 57", "The limit set on the knob", None, "Potentiometer", NA), ("Orange wire, 5 V to the knob", RV["cw"], TOP["5V"], "wire_orange", "5 V", "low", 19, "5 V for the knob", {"v": 5}, "Potentiometer", NA), ("Brown wire, GND of the knob", RV["ccw"], TOP["GND"], "wire_brown", "GND", "ground", 32, "Minus of the knob", None, "Potentiometer", NA),
    ("Green wire, START to D2", START[0], BOT["D2"], "wire_green", "START", "signal", 84, "Closes D2 to GND", None, "START button", NA), ("Brown wire, START", START[1], BOT["GND"], "wire_brown", "GND", "ground", 33, "", None, "START button", NA), ("Green-white wire, RESET to D3", RESET[0], BOT["D3"], "wire_green", "RESET", "signal", 85, "Closes D3 to GND", None, "RESET button", NA), ("Brown wire, RESET", RESET[1], BOT["GND"], "wire_brown", "GND", "ground", 34, "", None, "RESET button", NA),
    ("Brown-white wire, switch to D4", S4["test"], BOT["D4"], "wire_brown", "POWER or TEST", "signal", 86, "Closes D4 to GND on TEST", None, "Switch for POWER or TEST", NA), ("Brown wire, switch", S4["middle"], BOT["GND"], "wire_brown", "GND", "ground", 35, "", None, "Switch for POWER or TEST", NA),
    ("Orange wire, 5 V to the red button", NC[0], TOP["5V"], "wire_orange", "5 V", "low", 17, "5 V to the closed contact", {"v": 5}, NA, "Contacts of the red button"), ("Orange-white wire, back from the red button", NC[1], R["R6"][0], "wire_orange", "5 V through the red button", "low", 21, "5 V only while the red button is out", {"v": 5}, "Contacts of the red button", RS)]
for k, (n, a, b_, m, is_, kind, line, says, fig, frm, to) in enumerate(looms):
    if RUNNING:                        # shut: from the lid down along the left wall
        wire(n, a, b_, S_, m, is_, kind, line, says, fig, [(a[0], a[1], a[2]-6-.3*k), (a[0]*.72-20, a[1]*.5, 49-.4*k), (-84+.35*k, -3+1.1*k, 43-.4*k), (b_[0]*.5-42, b_[1]*.7, 31+.4*k)], frm=frm, to=to); continue
    out = (a[0], a[1], a[2]-7-.35*k); run_ = (-93, -2+1.1*k*.6, a[2]-9 if a[2] < 60 else 52-.3*k); wire(n, L(a), b_, S_, m, is_, kind, line, says, fig, [L(out), L((max(-90, a[0]*.5-46), a[1]*.4, 50-.35*k)), *hinge(k), (b_[0]*.5-42, b_[1]*.6-1, 36+.4*k)], frm=frm, to=to, open_=True)
if not RUNNING: new("Cable ties", "Two, where the looms pass the edge", "the guide, step 9: tied in one bundle at the left", 2, "Wire and rubber from scrap", when="open"); put("Cable ties", [p.box(-94.5, -6, 62.5, -90.5, 16.6, 64)], "black")
if RUNNING:
    for name, says_, src, k in (("Stop button head", "Pressed, it takes the 5 V from all relays", "Red stop button", 0), ("START cap", "Pressed, it asks for the 12 V", "START button", 1), ("RESET cap", "Pressed, it clears", "RESET button", 1), ("Lever", "To POWER or to TEST", "Switch for POWER or TEST", 2)):
        unit(name, says_, SHOP, 0); UNITS[name]["parts"] = [UNITS[src]["parts"].pop(k)]
    for k in range(4): UNITS.pop(f"Relay K{k+1}")          # the page draws them itself: clear case, coil, armature
BODY = f"Phone shop test box, {len(UNITS)} bodies"
says = {**({"stage": "test-box"} if RUNNING else {}), "says": "The phone shop's test box and what it is joined to", "drawn": "HS, 25 December 2026, from the design's CAD script, its wiring table and the shops' pictures; nothing was built",
    "inside": {"turn": {"units": ", in the lid", "also": lid, "at": [-.1, .06, 0], "dir": [0, 0, 1], "deg": -OPEN}, "over": False, "from": [.10, 1, .92]}}
export(sys.argv[1], [("", np.eye(4), UNITS)], A, "Test box", **FINE, extras=says)
if "--step" in sys.argv: step(sys.argv[1].replace(".glb", ".step"), [("", np.eye(4), UNITS)], "test box")
print(BODY, round(time.time()-t0), "s")
