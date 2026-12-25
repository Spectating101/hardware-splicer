"""Xiaomi 11 Lite, inside and out. Places: read off iFixit's photographs of the Mi 11 Lite (the 4G sister; the 5G board differs in detail), straightened to 75.7 x 160.5 mm: 1 mm or better near
the middle, 2 mm at the rims. Thickness: screen 1.2, battery 4.0, back glass 0.7 measured by eWiseTech; everything else in height is assumed so that it fits 6.81 mm.
x to the right and y down as seen from the back, camera end up; z from the front glass (0) to the back (6.81)."""
from kit import *
import art, parts, board
WW, HH = 75.73, 160.53
SEEN = "seen on iFixit's photographs of the 4G sister"; ASSUMED = "assumed"; EW = "measured in eWiseTech's teardown"
p = Plan(down=True); B, C, P, F, T, K, S = p.box, p.cyl, p.poly, p.band, p.lay, p.cable, p.screw

BOSS = [(5.2, 5.2), (21.8, 7.3), (57.5, 12), (3.6, 19), (18.6, 21), (47.2, 18.2), (71.2, 33.4), (36.6, 42.6), (12.2, 41.8), (63, 43.8), (71, 14.2)]
SHIELD_A = [(20.6, 25), (23.2, 19.4), (30, 19.2), (39.5, 19.4), (48.6, 20.8), (48.6, 39.6), (9, 38.8), (9, 31.2), (20.6, 30.9)]
SHIELD_B = [(49.6, 21.6), (52, 19.2), (61.2, 19.6), (61.6, 22.6), (62.6, 36.6), (59, 39.6), (49.6, 39.6)]
BOARD = [(3.4, 9), (9, 3.4), (66.5, 3.4), (72.2, 9), (72.2, 44.6), (66, 46), (4.6, 46), (4.6, 30.6), (3.4, 30.6)]
CAMS = [(15.0, 13.1, 12.2, "Main camera, 64 megapixel"), (16.2, 25.9, 9.2, "Close-up camera, 5 megapixel"), (31.6, 14.2, 10.2, "Wide camera, 8 megapixel")]

HOLES = [(x-s/2-.4, y-s/2-.4, x+s/2+.4, y+s/2+.4) for x, y, s, _ in CAMS]; WAYS = []; BOARD_PPM = [16]
def surfaces():
    A = {}
    A["board"], WAYS[:] = (lambda f: (f[0], list(f[1].items())))(board.face(BOARD_PPM[0], BOARD, BOSS, HOLES)); A["smd"] = board.atlas(); A["tiny"] = art.chip(1.4, 1.5, 90, (("SB", .5), ("?", .3)), seed=4); A["xtal"] = art.printed(1.4, 2.1, 90, (204, 196, 176), [("n", .5, 1.1, .5, (120, 112, 98), "-Bold")], .45); A["mesh"] = art.mesh(11, 12, 40)
    A["sub"] = art.board(20.4, 19, 26, [(0, 0), (20.4, 0), (20.4, 13), (15, 19), (0, 19)], [], [(2.4, 2.4, 4), (18, 2.4, 4), (2.4, 16.4, 4)], [], [("SUB", 8, 1, .8, 0)], seed=8)
    A["battery"] = art.battery(64, 86, 20)
    def tracks(x0, x1, y0, y1, n): return [[(x0+(x1-x0)*(k+.5)/n, y0), (x0+(x1-x0)*(k+.5)/n, y1)] for k in range(n)]
    A["flex_main"] = art.flex(9, 91, 18, (190, 98, 28), (222, 136, 58), tracks(.6, 8.4, 0, 91, 14), texts=[("MAIN", 2.1, 9, 1.7, 0, (244, 238, 226)), ("SUB", 2.8, 78, 1.7, 0, (244, 238, 226))])
    A["flex_coax"] = art.flex(8, 91, 18, (27, 28, 31), (47, 48, 52), tracks(.8, 7.2, 0, 91, 6), texts=[("MAIN", 1.9, 9, 1.6, 0, (200, 200, 200))])
    A["flex_flash"] = art.flex(26, 11, 22, (207, 110, 24), (236, 152, 66), [[(1, 2.4+k*.62), (19+k*.5, 2.4+k*.62), (21.6-k*.55, 0)] for k in range(6)], texts=[("FLASH 11L", 5, 6.6, 1.3, 0, (244, 238, 226))])
    path = lambda o: [(56.2+o, 45), (56.2+o, 57), (60.8+o, 66), (60.8+o, 85), (54.8+o, 97), (54.8+o, 110), (60+o, 121), (60+o, 140)]
    A["flex_sim"] = art.flex(16, 100, 18, (196, 100, 26), (226, 142, 62), [[(x-50, y-42) for x, y in art.bent(path(o))] for o in (-1.7, -1.25, -.8, -.35, .1, .55, 1.0, 1.45)], weave=True)
    coil = []
    for k in range(5):
        a = 1.6+k*.75; coil.append([(a, a), (22-a, a), (22-a, 27-a), (a, 27-a), (a, a+.4)])
    A["nfc"] = art.flex(23, 29, 22, (28, 29, 32), (62, 58, 50), coil, texts=[("NFC", 9.2, 11, 1.7, 0, (196, 196, 194))])
    A["cover"] = art.cover(70, 45, 20, [[(38, 2), (46, 2), (46, 12), (44, 12), (44, 5), (38, 5)], [(56.5, 2.2), (68, 2.2), (68, 10), (62, 10), (62, 6), (56.5, 6)], [(1.5, 6), (4, 6), (4, 20), (1.5, 20)], [(66, 22), (68.5, 22), (68.5, 40), (62, 40), (62, 37), (66, 37)]], [("COVER 11L", 15.4, 40.2, 1.0, 0), ("ANT 3", 47.4, 3.2, .9, 0), ("ANT 1", 60.4, 16.5, .8, 0)])
    A["spk_box"] = art.cover(43, 20, 20, [[(7.8, 14.4), (23.4, 14.4), (23.4, 16.6), (7.8, 16.6)], [(5.8, 4.5), (7.8, 4.5), (7.8, 16.6), (5.8, 16.6)], [(29.4, 14.4), (39.6, 14.4), (39.6, 16.2), (29.4, 16.2)]], [("SPK 11L", 2.6, 2.6, 1.1, 0), ("ANT 0", 24, 15, .8, 0)])
    A["shield_a"] = art.etched(41, 21, 22, (176, 168, 150), [("A", 38, 18, 1, (120, 114, 98), "")], dimples=(1, 1, 40, 20.4, .74, .075)); A["shield_b"] = art.etched(14, 21, 22, (176, 168, 150), [], seed=5, dimples=(1, 1, 13, 20.4, .74, .075))
    A["strips"] = art.strips(16, 86, 20); A["plate"] = art.brushed(34, 40, 16); A["plate2"] = art.brushed(43, 20, 16, seed=33); A["sheet"] = art.sheet(42, 48, 18); A["lidtin"] = art.brushed(70, 46, 14, (172, 172, 168), 51, .36); A["foil"] = art.copper_sheet(36, 34, 14); A["plug"] = art.plate_grey(70, 46, 16)
    A["sim_lid"] = art.etched(21, 21, 22, (164, 162, 154), [], seed=6, rough=.36); A["label"] = art.label(11.8, 6.2, 34)
    A["motor"] = art.etched(8.6, 8.6, 34, (196, 197, 196), [("11L", 2.6, 2.3, 1.2, (96, 97, 98), ""), ("X-AXIS", 1.9, 4.4, .8, (96, 97, 98), "")], seed=7, rough=.33)
    for n, w, h, l in (("soc", 11.5, 11.5, (("Snapdragon", 1.0), ("780G 5G", 1.0), ("SM7350", 1.1), ("place assumed", .6))), ("ufs", 11.5, 13, (("FLASH", 1.1), ("128 GB", 1.1), ("place assumed", .6))), ("pmic", 5.6, 5.6, (("PMIC", .9), ("assumed", .5))), ("charger", 4.2, 4.2, (("CHG", .8), ("assumed", .45))), ("rf", 7, 6, (("RF", 1.0), ("assumed", .5))), ("wifi", 6, 6, (("Wi-Fi", .9), ("assumed", .5)))): A[n] = art.chip(w, h, 40, l, seed=len(n)+int(w))
    return A

L = p.way
def phone(cameras=False, lids=True, screen=None, frame="anodised", film=True):
    UNITS.clear()
    # ---- outside
    unit("Phone frame", "The phone's own frame, with its keys' slots and the aerial breaks", "outline published; shape after photographs", 5, "frame")
    ring = B(0, 0, .55, WW, HH, 6.35, 9.6).faces(">Z or <Z").edges().fillet(1.25).cut(B(1.45, 1.45, -1, WW-1.45, HH-1.45, 9, 8.3))
    port = W("XZ", origin=(WW/2, -HH-1, 3.4)).slot2D(9.0, 3.2).extrude(-4)
    ring = ring.cut(port)
    for k in range(6): ring = ring.cut(W("XZ", origin=(WW/2-11.5-2.6*k, -HH-1, 3.4)).circle(.65).extrude(-4))
    brk = [(0, 22), (0, 139), (WW, 22), (WW, 136)]; cuts = [box(x-2, -y-.55, 0, x+2, -y+.55, 7) for x, y in brk]
    ins = [ring.intersect(c) for c in cuts]
    for c in cuts: ring = ring.cut(c)
    put("Phone frame", ring, frame); put("Phone frame", ins, "black")
    unit("Volume key", "Two keys in one", SEEN, 5, "frame"); put("Volume key", W("YZ", origin=(-.32, -47.5, 3.45)).slot2D(22, 2.0).extrude(.9), frame)
    unit("Power key", "Wakes and unlocks: the fingerprint reader is in it", SEEN, 5, "fingerprint_key"); put("Power key", W("YZ", origin=(-.28, -71.5, 3.45)).slot2D(13, 2.3).extrude(.85), frame)
    unit("Back glass", "The phone's own back, 0.7 mm", EW, 0, "frame", True)
    g = B(1.25, 1.25, 6.11, WW-1.25, HH-1.25, 6.81, 8.5, .35)
    hole = P([(7, 9), (13, 3.6), (31, 3.6), (38.6, 9), (38.6, 20), (31, 21.6), (24.4, 24), (23.4, 34.2), (16, 36.6), (7, 32)], 5, 8, 3)
    put("Back glass", g.cut(hole), "glass_back")
    unit("Plug in the camera hole", "Glass-fibre board, cut to the hole the cameras leave", "from the design", 0, "frame", True); put("Plug in the camera hole", g.intersect(hole.faces("<Z").workplane().rect(200, 400).extrude(-.001, combine=False) if False else hole).translate((0, 0, -.02)), "fr4")
    if film: unit("Film on the back", "Matt film, 0.12 mm", "from the design", 0, "frame", True); put("Film on the back", B(1.6, 1.6, 6.82, WW-1.6, HH-1.6, 6.93, 8.2), "film")
    unit("Back-glass glue", "The bead the back is stuck down with", SEEN, 0, "frame"); put("Back-glass glue", B(1.5, 1.5, 5.95, WW-1.5, HH-1.5, 6.10, 8.2).cut(B(2.9, 2.9, 5, WW-2.9, HH-2.9, 7, 7)), "glue")
    # ---- screen, from the front
    unit("Front glass", "Glass over the screen", EW, 6, "display"); put("Front glass", B(1.1, 1.1, 0, WW-1.1, HH-1.1, .55, 8.7).faces("<Z").edges().fillet(.42), "glass_front")
    unit("Screen", "AMOLED panel, 6.55 inch, with its touch layer", EW, 6, "display"); put("Screen", B(2, 2, .56, WW-2, HH-2, 1.2, 8), "black")
    if screen: put("Screen", B(WW/2-34.1-screen[3], HH/2-75.8, -.012, WW/2+34.1-screen[3], HH/2+75.8, -.002, 6.3), "glass_front", (screen[0], "down", screen[1], screen[2]))
    unit("Front camera", "It stays where it is", SEEN, 6, "front_camera"); put("Front camera", [C(3.4, .02, WW-9.6, 8.4, -.025)], "lens")
    # ---- midframe
    unit("Middle plate", "Cast light metal: the screen is glued to one side, everything else sits in the other", SEEN+"; thickness assumed", 5, "frame")
    mid = B(1.46, 1.46, 1.25, WW-1.46, HH-1.46, 1.75, 8.3).cut(B(52, 121, 0, 66, 124.5, 3, 1))
    rim = B(1.46, 1.46, 1.75, WW-1.46, HH-1.46, 5.9, 8.3).cut(B(2.95, 2.95, 1, WW-2.95, HH-2.95, 9, 7)).cut(port)
    bay = B(5.2, 47, 1.75, 71.2, 137.4, 4.4, 2).cut(B(6, 47.8, 1, 70.4, 136.6, 9, 1.4))
    for x0, x1 in ((16.8, 26.2), (36.4, 45)): bay = bay.cut(B(x0, 46, 1.7, x1, 49, 9))
    for x0, x1 in ((19, 30.6), (47, 57.6)): bay = bay.cut(B(x0, 135, 1.7, x1, 139, 9))
    put("Middle plate", [mid, bay], "magnesium"); put("Middle plate", rim, "black_soft")
    put("Middle plate", [C(3.6, 1.0, x, y, 1.75) for x, y in BOSS], "brass")
    unit("Aerial contacts", "Gold springs that press the aerials in the frame", SEEN, 3, "antennas")
    put("Aerial contacts", [q for x, y in ((22.6, 3.4), (26.4, 3.4), (34.6, 3.6), (51.8, 4.6), (72.2, 18), (72.4, 29.6), (47, 156.6), (52.4, 153)) for q in (B(x-1.1, y-.8, 2.8, x+1.1, y+.8, 3.3), B(x-.8, y-.6, 3.3, x+.8, y+.2, 4.3, .2))], "gold")
    # ---- battery
    unit("Battery", "BP42, 4250 mAh, 3.87 V. It never leaves its tray; never cut, bend, press or pierce it", "size and label: eWiseTech, iFixit", 2, "battery")
    put("Battery", B(6.4, 48.6, 1.85, 70, 134.6, 5.85, 2.2, .7), "cell", T("battery", 6.2, 48.6, 70.2, 134.6))
    put("Battery", B(6.8, 47.9, 3.0, 69.6, 48.8, 5.2, .3), "black")
    unit("Pull strips under the battery", "Orange strips: pulled, they let the battery go", SEEN, 2, "battery")
    put("Pull strips under the battery", P([(6.9, 49.5), (9, 49.5), (20.8, 70), (16.6, 80), (20.6, 84), (21.6, 129), (18, 130), (11, 131), (6.9, 134)], 5.87, 5.92), "flex", T("strips", 6.5, 49, 22.5, 135))
    unit("Battery plug and its flat cable", "Plus, minus, identity and temperature: the one place the phone takes its power from", SEEN, 3, "battery", runs=[{"is": "battery", "from": "battery", "to": "main_board", "at": L((15, 49.6, 4.6), (16.4, 48.2, 4.4), (20, 45.4, 4.35), (20, 41.7, 4.8)), "tag": .1}])
    put("Battery plug and its flat cable", [F([(20, 41.7), (20, 46.6), (16, 48.4)], 5.4, 4.02, 4.18)], "flex_black"); put("Battery plug and its flat cable", B(15.6, 39.8, 4.18, 21.9, 44.1, 4.62, .5, .12), "tin", T("plug", 3, 2, 73, 48))
    # ---- main board
    unit("Main board", "Processor, memory, radios, charger and motion sensors sit on it", SEEN+"; the 5G board differs in detail", 4, "main_board", contact=True)
    pcb = P(BOARD, 2.75, 3.45).intersect(B(3.2, 3.2, 0, WW-3.2, HH, 9, 6.6))
    for x, y, s, _ in CAMS:            # the board keeps a round lobe for a screw seat that comes near a camera
        hole = B(x-s/2-.4, y-s/2-.4, 0, x+s/2+.4, y+s/2+.4, 9, .6)
        for a, b in BOSS:
            if abs(a-x) < s/2+3.2 and abs(b-y) < s/2+3.2: hole = hole.cut(C(5.3, 9, a, b, 0))
        pcb = pcb.cut(hole)
    for x, y in BOSS: pcb = pcb.cut(C(1.9, 9, x, y, 0))
    pcb = pcb.cut(C(8.9, 9, 67.8, 23.7, 0))
    put("Main board", pcb, "solder_mask", T("board", 3.4, 3.4, 72.4, 46.4))
    unit("Small parts on the board", "Capacitors, coils and resistors; which is which is not known", SEEN+", each at its place", 4, "main_board"); keep = lambda x, y: not any(abs(x-a) < c/2+.5 and abs(y-b) < c/2+.5 for a, b, c, _ in CAMS)
    put("Small parts on the board", board.seen(3.46, keep), "tin", ("smd",))
    unit("Parts under the lids, for the look", "Nobody has looked under the lids of this board", "assumed, for the look", 4, None, look=True); put("Parts under the lids, for the look", board.strewn(3.46, [(21, 20, 48, 39), (50, 21, 61.5, 39), (10, 32, 21, 38)], [(34.6, 21.2, 47.3, 33.9), (49.8, 22, 61.6, 36.2), (23.6, 24, 30.4, 30.8), (12.8, 32.4, 18.2, 37.8), (19, 31.4, 27.2, 38.6), (37.4, 33.6, 44.6, 39.4), (47.6, 19, 50.6, 40)])[0], "tin", ("smd",))
    unit("Test sockets and springs", "A workshop measures the radio at the sockets; the springs press on contacts in the cover", SEEN, 4, "main_board"); TS = "Test sockets and springs"
    for x, y, a_ in ((50.0, 13.1, 2.3), (61.5, 39.3, 2.2), (69.5, 29.3, 1.4)): parts.rf_socket(p, TS, x, y, 3.46, a_)
    for x, y in ((40.2, 17.6), (43.2, 17.8)): parts.spring(p, TS, x, y, 3.46)
    unit("Small chips and crystals", "What each one does is not known", SEEN, 4, "main_board"); SC = "Small chips and crystals"
    parts.chip(p, SC, 61.4, 22.8, 1.2, 1.6, 3.46, .5, "tiny"); parts.chip(p, SC, 63.5, 27.5, 1.4, 1.5, 3.46, .5, "tiny")
    for x, y in ((66.7, 29.2), (63.6, 35.3)): put(SC, B(x-.7, y-1.05, 3.46, x+.7, y+1.05, 4.1, .12, .05), "ivory", T("xtal", x-.7, y-1.05, x+.7, y+1.05))
    put(SC, B(61.4, 25.7, 3.46, 63.6, 27.1, 4.2, .1, .05), "led"); put(SC, B(61.9, 26.1, 4.2, 62.6, 26.6, 4.24), "silicon")
    unit("Glue and gasket", "Blue glue at the feet of the earpiece, red foam between the cameras", SEEN, 4, "main_board"); put("Glue and gasket", [C(.9, .5, x, y, 3.5, .2) for x, y in ((36.4, 13.4), (36.9, 13.9), (46.2, 14.3), (45.8, 14.0), (6.8, 21.8))]+[C(1.3, .14, 2.9+1.2, 15.8, 3.42)], "glue_blue"); put("Glue and gasket", P([(10.9, 19), (11.8, 19), (12.0, 18.2), (14.6, 18.2), (14.8, 19), (15.7, 19), (15.7, 21.4), (10.9, 21.4)], 3.46, 4.3, .3, .15), "foam_red")
    def ic(name, says, src, x, y, w, h, t, tex): unit(name, says, src, 4, "main_board"); parts.chip(p, name, x, y, w, h, 3.46, t, tex)
    for name, sets in WAYS:            # what can glow: from contact to contact, on the way drawn for it
        n = f"Way on the board: {name}"; unit(n, "; ".join(t for _, _, t in sets), "route assumed", 4, None, look=True, glow=dict(name=name, **board.GLOWS[name]))
        for lines, w, _ in sets: put(n, path([[(x+3.4, y+3.4) for x, y in q] for q in lines], max(w*2.6, .5), 3.475), "path")
    where = "that it is there: published; its place under the lid: assumed"
    ic("Processor, with the memory on top", "Snapdragon 780G; the RAM is stacked on it", where, 35.2, 21.8, 11.5, 11.5, 1.05, "soc"); ic("Flash memory", "Where Android and all files live", where, 50.4, 22.6, 10.6, 13, .95, "ufs")
    ic("Power manager", "Makes the many small voltages the board needs", where, 24.2, 24.6, 5.6, 5.6, .8, "pmic"); ic("Charger", "Takes the 5 V from the USB-C socket and fills the battery up to 4.45 V", where, 13.4, 33, 4.2, 4.2, .7, "charger"); ic("Radio chips", "Mobile network", where, 19.6, 32, 7, 6, .75, "rf"); ic("Wi-Fi and Bluetooth", "Both phones talk to each other through it", where, 38, 34.2, 6, 4.6, .7, "wifi"); UNITS["Wi-Fi and Bluetooth"]["more"]["radio"] = True
    for name, pts, tex in (("Metal lid over the processor", SHIELD_A, ("shield_a", 8, 19, 49, 40)), ("Metal lid over the flash memory", SHIELD_B, ("shield_b", 49, 19, 63, 40))):
        unit(name, "Nickel silver; keeps radio noise in, and carries heat away", SEEN, 3, "main_board", lids); parts.lid(p, name, pts, 3.46, 5.0, T(*tex), raised=[[(43.4, 32.6), (47.2, 32.6), (47.2, 38.2), (43.4, 38.2)]] if name.endswith("processor") else [])
    unit("Heat-spreading sheets", "Graphite and copper on the lids", SEEN, 2, "main_board", lids)
    put("Heat-spreading sheets", [P([(27.6, 20.3), (39.6, 20.4), (47.8, 21.6), (47.8, 30.6), (21.8, 30.6), (21.8, 24.6), (26, 24.6)], 5.01, 5.06, .3), P([(50.6, 22.8), (61, 22.8), (61.8, 36), (51, 36.8)], 5.01, 5.06, .3)], "graphite"); put("Heat-spreading sheets", [B(35.4, 31.6, 5.01, 44.4, 38.6, 5.06, .3), P([(62.8, 6), (65, 5.4), (69.4, 6), (69.6, 13), (68.2, 13.4), (68.2, 18.4), (66.4, 18.4), (66.4, 13.4), (63.4, 13)], 4.4, 4.46)], "copper_foil", T("foil", 34, 5, 70, 39))
    # ---- plugs along the board
    unit("Plugs of the flat cables", "Board-to-board plugs: screen, lower board, SIM board", SEEN, 3, "main_board")
    plug = lambda x0, y0, x1, y1, lid=True: parts.plug(p, "Plugs of the flat cables", x0, y0, x1, y1, 3.46, T("plug", 3, 2, 73, 48), lid)
    plug(25, 40.4, 34, 43.8); plug(41.6, 40.6, 52.6, 44); plug(5.4, 40.2, 10.8, 43)
    if not cameras: plug(26.8, 5.4, 34.8, 8.6, False); plug(22.2, 10.2, 25.8, 18, False); plug(5, 22, 8.2, 29, False)
    unit("Socket of the main battery plug", "Where the battery's plug sits", SEEN, 4, "main_board"); put("Socket of the main battery plug", B(16.8, 40.2, 3.46, 23.2, 43.2, 3.98, .3), "black"); put("Socket of the main battery plug", [B(17.4+.8*k, y, 3.98, 17.8+.8*k, y+.8, 4.05) for k in range(7) for y in (40.5, 42.1)], "gold")
    unit("Flat cable to the lower board", "Carries the 5 V from the USB-C socket up to the charger, and USB data", SEEN+"; what runs in it: the phone's map", 3, "charging_board", runs=[{"is": "usb", "from": "charging_board", "to": "main_board", "at": L((37.86, 157.6, 3.8), (37.86, 152, 3.8), (36, 142, 2.6), (31, 137, 2.1), (28, 122, 2.0), (26.5, 90, 2.0), (25.8, 56, 2.0), (28.4, 48, 2.4), (29.5, 45.6, 4.1), (29.5, 42.1, 4.6)), "tag": .42}])
    put("Flat cable to the lower board", F([(29.5, 43), (29.5, 46.4)], 8.4, 3.75, 3.9), "flex"); put("Flat cable to the lower board", P([(17.4, 46.2), (33.8, 46.2), (33.8, 48.4), (31.6, 57), (30.6, 90), (33.5, 118), (38, 136), (38, 138.6), (22.6, 138.6), (22.6, 135), (24.8, 128), (22.4, 90), (17.4, 58)], 1.77, 1.84), "flex", T("flex_main", 21, 47, 34, 138))
    unit("Second flat cable to the lower end", "Black; which signals run in it is not known", SEEN, 3, "charging_board")
    put("Second flat cable to the lower end", F([(47, 43), (47, 46.4)], 9.6, 3.75, 3.9), "flex_black"); put("Second flat cable to the lower end", P([(36.8, 46.2), (46.8, 46.2), (46.8, 56), (55, 90), (61, 126), (61.6, 138.6), (49.4, 138.6), (49.4, 128), (47, 92), (38, 57)], 1.77, 1.84), "flex_black", T("flex_coax", 37, 47, 61, 138))
    unit("Long flat cable of the SIM board", "Crosses over the battery to the main board", SEEN, 2, "sim_board", runs=[{"is": "sim", "from": "sim_board", "to": "main_board", "says": "SIM and memory card", "at": L((60, 143, 5.6), (60, 138, 6.1), (60, 121, 6.1), (54.8, 110, 6.1), (54.8, 97, 6.1), (60.8, 85, 6.1), (60.8, 66, 6.1), (56.2, 57, 6.1), (56.2, 46, 6.1), (56.2, 42.2, 5.0)), "tag": .5}])
    over_cell = [(56.2, 41), (56.2, 57), (60.8, 66), (60.8, 85), (54.8, 97), (54.8, 110), (60, 121), (60, 140.6)]
    put("Long flat cable of the SIM board", F(art.bent(over_cell), 4.0, 5.94, 6.03), "flex", T("flex_sim", 50, 42, 66, 142)); put("Long flat cable of the SIM board", B(53.5, 39.9, 4.42, 62, 43.5, 4.9, .7, .1), "tin", T("plug", 3, 2, 73, 48))
    # ---- things on the board
    unit("Flash board", "Lamp, light sensor and colour sensor behind the back glass", SEEN, 3, "main_board"); put("Flash board", B(26.6, 22.2, 5.08, 35.8, 30.8, 5.5, 1).cut(C(1.2, 3, 28, 23.4, 4)).cut(C(1.2, 3, 34.6, 29.8, 4)), "opal"); put("Flash board", [B(32.2, 26, 5.5, 33.8, 27.6, 5.62)], "led"); put("Flash board", [B(29, 25.6, 5.5, 31.4, 27.8, 5.75)], "silicon")
    put("Flash board", P([(8.8, 31.8), (28.6, 31.8), (29.2, 30.8), (33, 30.8), (33, 33.6), (30.8, 36), (8.8, 35.6)], 5.08, 5.14, .4), "flex", T("flex_flash", 8, 26.4, 34, 37.4)); put("Flash board", B(5.2, 31, 4.0, 8.8, 35.6, 4.5, .3), "tin", T("plug", 3, 2, 73, 48))
    unit("Vibration motor", "A linear one: it wants a short alternating drive, not plain DC", SEEN, 3, "earpiece_motor"); put("Vibration motor", C(8.6, 3.4, 67.8, 23.7, 1.8, .35), "steel", T("motor", 63.5, 19.4, 72.1, 28)); put("Vibration motor", C(9.0, .5, 67.8, 23.7, 3.3).cut(C(8.6, 2, 67.8, 23.7, 3)), "steel")
    unit("Upper loudspeaker and earpiece", "An aerial is printed on its box, so it stays", SEEN, 3, "earpiece_motor"); put("Upper loudspeaker and earpiece", P([(35.6, 5.6), (36.6, 2.9), (45.2, 3.2), (46.6, 5.6), (46.8, 12.6), (45.2, 14.4), (36.9, 13.9), (35.4, 12.4)], 3.5, 5.0, .4, .22), "steel", T("lidtin", 3, 2, 73, 48))
    put("Upper loudspeaker and earpiece", [P([(x, y), (x+3.5, y), (x+3.5, y+3.4), (x, y+3.4)], 5.0, 5.05, .9) for x in (36.6, 41.9) for y in (3.4, 10.2)], "mesh_black", T("mesh", 36, 3, 47, 15)); put("Upper loudspeaker and earpiece", F([(36.4, 13.7), (37.2, 14.8), (45.2, 15.1), (46.2, 14.4)], .8, 3.6, 3.75), "flex"); put("Upper loudspeaker and earpiece", F([(43, 14.6), (43, 16.3)], 1.1, 3.6, 3.75), "flex"); put("Upper loudspeaker and earpiece", B(32.6, 8, 3.5, 35.2, 15.2, 4.3, .2), "foil_silver")
    unit("Aerial cable", "White thin coaxial cable down the side, with its two gold plugs", SEEN, 3, "antennas"); put("Aerial cable", K([(69.0, 40.4, 4.1), (70.6, 42.4, 4.6), (72.0, 47, 4.9), (72.2, 60, 4.9), (72.2, 95, 4.9), (72.2, 130, 4.9), (71, 137.6, 5.2), (65, 137.9, 5.2)], .8), "wire_white"); [parts.coax_plug(p, "Aerial cable", x, y, 3.5, a) for x, y, a in ((66.0, 31.6, 60), (66.0, 37.4, 45))]; put("Aerial cable", K([(68.3, 35.4, 4.1), (69.6, 38.2, 4.4), (71.6, 42.4, 4.6)], .7), "wire_black")
    unit("Cable of the side keys", "Flat cable along the edge to the volume and power keys", SEEN, 4, "fingerprint_key"); put("Cable of the side keys", B(3.05, 33, 1.8, 4.6, 86, 4.6, .3), "black_soft"); put("Cable of the side keys", [B(3.0, y, 4.6, 4.9, y+1.8, 4.68) for y in (41, 59.6)]+[B(5, 42.6, 3.7, 9, 46.4, 3.8)], "flex")
    # ---- cover over the board
    unit("Main board cover", "Black plastic over the board with aerials printed on it; eleven screws hold it", SEEN, 1, "antennas", True)
    cov = P([(4, 9.6), (9.6, 4), (66, 4), (71.8, 9.6), (71.8, 45.6), (62, 45.6), (62, 50.4), (42.4, 50.4), (42.4, 47.4), (8, 47.4), (5.4, 45), (5.4, 31), (4, 30.4)], 5.14, 5.62, .8, .15)
    cov = cov.cut(P([(8.6, 8), (13, 5.4), (19.6, 6.6), (22, 12), (22, 30), (18, 33.4), (12, 33.2), (8.6, 29)], 4, 8, 2)).cut(C(9.6, 9, 31.6, 14.2, 3)).cut(B(26.4, 22, 4, 36, 31, 9, .6))
    for x, y in BOSS: cov = cov.cut(C(3.4, 3, x, y, 4.9))
    put("Main board cover", cov, "black", T("cover", 3, 3, 73, 48))
    unit("Steel plate of the cover", "Stiffens the cover round the cameras", SEEN, 1, "antennas", True)
    pl = P([(26.8, 5.4), (33.6, 5.4), (38.6, 9.4), (41, 14), (41, 43.6), (30.2, 43.6), (30.2, 39.6), (12, 39.4), (8, 35), (9.4, 33.8), (18, 34.2), (22.8, 30.4), (24, 21.4), (24, 11)], 5.62, 5.80, .7)
    pl = pl.cut(C(9.6, 9, 31.6, 14.2, 3)).cut(B(26.4, 22, 4, 36, 31, 9, .6)).cut(C(3.6, 9, 36.6, 42.6, 3)).cut(C(2.8, 9, 33.2, 38.2, 3)).cut(C(3.4, 9, 21.8, 7.3, 3)); put("Steel plate of the cover", pl, "steel", T("plate", 7.6, 4.8, 41.6, 44.8))
    unit("NFC coil", "Black flat coil: pay and pair by touching", SEEN+"; that it is the NFC coil: assumed", 1, "antennas", True); put("NFC coil", P([(41.8, 21.4), (67.6, 21.4), (67.6, 32), (63.4, 32), (63.4, 50), (41.8, 50)], 5.63, 5.72, .5).cut(C(4, 9, 57.6, 27.4, 3)), "flex_black", T("nfc", 42, 21.4, 65, 50.4))
    unit("Screws of the cover", "Eleven, 3.4 mm long", SEEN, 1, None, True); put("Screws of the cover", [S(x, y, 5.16) for x, y in BOSS], "gold")
    unit("Graphite sheet over the battery", "Spreads the heat of the board over the battery", SEEN, 1, "battery", lids); put("Graphite sheet over the battery", P([(12.6, 47.6), (42.6, 47.6), (42.6, 53), (53, 53.6), (52.6, 70), (49, 93), (15.6, 84.6), (20.8, 69)], 5.90, 5.93, .5), "graphite", T("sheet", 12, 47, 54, 95))
    # ---- lower end
    unit("Lower loudspeaker box", "An aerial is printed on it, so it stays", SEEN, 1, "loudspeaker", contact=True)
    spk = P([(3.4, 138.6), (43.6, 138.6), (43.6, 146), (49, 146), (49, 151), (43.8, 151), (43.8, 157.4), (9.6, 157.4), (3.4, 151)], 1.8, 5.5, .8, .3).cut(port).cut(C(2.8, 3, 49, 140.8, 4.6)); put("Lower loudspeaker box", spk, "black", T("spk_box", 3.2, 138.4, 46.2, 158.4)); put("Lower loudspeaker box", B(8.4, 141.4, 5.5, 25.6, 152.4, 5.62, 1.2), "tin", T("plate2", 5, 138.4, 48, 158.4)); put("Lower loudspeaker box", P([(28, 139.4), (46.6, 139.4), (46.6, 150), (44.6, 150), (44.6, 151.6), (33, 151.6), (33, 149.6), (28, 149.6)], 5.5, 5.64, .5).cut(B(35, 146, 5, 38.8, 147.6, 7, .7)).cut(B(40.4, 146, 5, 44, 147.6, 7, .7)).cut(C(1.2, 3, 33, 147, 5)), "steel", T("plate2", 5, 138.4, 48, 158.4)); put("Lower loudspeaker box", C(3.4, .5, 43, 141.2, 5.6, .2), "opal")
    unit("Lower board", "Carries the USB-C socket and a microphone", SEEN, 4, "charging_board"); sub = P([(49.6, 138.8), (70, 138.8), (70, 151.6), (64.6, 157.4), (49.6, 157.4)], 2.4, 3.1).cut(C(2, 9, 53, 154, 0)).cut(C(2, 9, 68, 140.6, 0)).cut(port); put("Lower board", sub, "solder_mask", T("sub", 49.6, 138.6, 70, 157.6)); put("Lower board", B(29, 152, 1.8, 46, 157.6, 2.4), "solder_mask")
    unit("USB-C socket", "Charging and data; each phone keeps its own", "place: SEEN", 4, "charging_board"); UNITS["USB-C socket"]["source"] = SEEN
    us = W("XZ", origin=(WW/2, -HH+.9, 3.4)).slot2D(8.9, 3.1).extrude(-7.4).cut(W("XZ", origin=(WW/2, -HH+.8, 3.4)).slot2D(8.3, 2.5).extrude(-6.8)); put("USB-C socket", us, "steel"); put("USB-C socket", box(WW/2-3.2, -HH+1.8, 3.05, WW/2+3.2, -HH+7.4, 3.75), "black"); put("USB-C socket", [box(WW/2-2.9+.5*k, -HH+1.9, z, WW/2-2.62+.5*k, -HH+6, z+.03) for k in range(12) for z in (3.03, 3.74)], "gold")
    unit("SIM board and its lid", "It holds down the screen's plug, so it stays", SEEN, 2, "sim_board", lids); put("SIM board and its lid", P([(50.2, 138.4), (71.6, 138.4), (71.6, 151.6), (66, 157.2), (50.2, 157.2), (50.2, 151.6), (49.6, 151.4), (49.6, 146), (50.2, 145.6)], 3.2, 5.35, .7, .2).cut(P([(50.6, 138.8), (71.2, 138.8), (71.2, 151.4), (65.8, 156.8), (50.6, 156.8)], 3, 5.1)).cut(C(1.2, 9, 52.6, 142.8, 3)).cut(C(1.2, 9, 52.6, 149, 3)).cut(C(1, 9, 64.6, 142, 3)).cut(B(62, 150, 3, 63.6, 154.2, 9, .6)), "tin", T("sim_lid", 50, 138, 71.6, 158)); put("SIM board and its lid", B(53.6, 143.2, 5.35, 65.4, 149.4, 5.41, .3), "white", T("label", 53.6, 143.2, 65.4, 149.4)); put("SIM board and its lid", C(2.8, .06, 58.3, 155.8, 5.35), "white")
    unit("Plug of the screen, and its flat cable", "The screen's only connection; it lies under the SIM board", SEEN, 4, "display", contact=True, way="picture: its way is not known"); put("Plug of the screen, and its flat cable", B(52, 126, 1.78, 64, 139.4, 1.86), "flex"); put("Plug of the screen, and its flat cable", B(52.6, 139.6, 3.12, 63, 142.6, 3.5, .3), "black"); put("Plug of the screen, and its flat cable", B(52.4, 139.4, 3.5, 63.2, 142.8, 3.8, .35, .1), "tin")
    unit("Screws of the lower end", "", SEEN, 1, None); put("Screws of the lower end", [S(5.2, 140.9, 5.5), S(5.6, 155, 5.5), S(29.4, 153.6, 5.5), S(45.6, 153, 5.2), S(68.2, 140.6, 5.36), S(68.2, 155.4, 5.0)], "gold")
    if cameras:
        for x, y, s, n in CAMS:
            unit(n, "", SEEN, 2, "rear_cameras"); d = s*.74; put(n, B(x-s/2, y-s/2, 1.8, x+s/2, y+s/2, 5.5, .9, .2).cut(C(d, 6, x, y, 4.6)), "nickel"); put(n, C(d-.1, 2.2, x, y, 4.6, .3).cut(C(d*.7, 1, x, y, 6.2)).cut(C(d*.5, 2, x, y, 5.7)), "black"); put(n, C(d*.5-.05, .12, x, y, 5.7), "lens")
    else: UNITS["Middle plate"]["parts"].append((solid([B(x-s/2-.3, y-s/2-.3, 1.755, x+s/2+.3, y+s/2+.3, 1.8, .5) for x, y, s, _ in CAMS]), "graphite", None))
    return dict(UNITS)
