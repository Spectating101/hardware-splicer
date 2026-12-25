"""The main board of the Xiaomi 11 Lite as two of iFixit's photographs of the 4G sister show it, straightened to 32 points for a millimetre: every part in SEEN_PARTS lies where it is seen there. What each part is called inside Xiaomi is not known.
Under the metal lids nobody has looked: the chips' places and the parts strewn there are assumed. The copper is drawn: route assumed."""
import math, random
from kit import lot, path
import copper

# (kind, x, y, turn): s 0201 capacitor, m 0402, r resistor, b blue, i coil with pale ends, t two solder dots of a bare place
_h = lambda k, *xy: [(k, x, y, 0) for x, y in xy]; _v = lambda k, *xy: [(k, x, y, 90) for x, y in xy]
SEEN_PARTS = (_h("s", (49.2, 8.4), (49.2, 9.2), (51.6, 8.5), (51.6, 9.2), (52.7, 9.2), (48.7, 11.2), (49.7, 11.4), (50.7, 11.4), (51.8, 14.4), (53.0, 15.3), (52.3, 15.8), (60.9, 21.5), (60.9, 25.6), (63.4, 29.7), (64.0, 29.7), (64.8, 30.1), (65.3, 27.7), (65.3, 28.2), (63.7, 33.7), (64.7, 35.5), (65.6, 38.1), (63.5, 38.4), (63.5, 38.9), (68.7, 28.3), (70.6, 28.2), (70.6, 28.8), (68.5, 30.5), (54.2, 44.2), (55.0, 44.2), (2.8, 12.5), (4.6, 12.6), (5.5, 12.7), (5.0, 13.5), (5.0, 14.2), (5.0, 14.7), (5.0, 15.4), (4.6, 16.1), (5.5, 16.1), (7.9, 19.5), (7.9, 20.1), (7.9, 20.7), (7.9, 21.3), (2.2, 22.9), (2.9, 22.6), (23.0, 43.4))
    + _v("s", (48.5, 7.7), (49.3, 7.7), (50.0, 8.1), (50.0, 8.9), (50.0, 9.6), (50.45, 8.1), (50.45, 8.9), (50.45, 9.6), (50.9, 8.1), (50.9, 8.9), (50.9, 9.6), (52.5, 12.1), (52.6, 14.4), (53.6, 15.3), (60.9, 22.3), (60.9, 23.2), (60.9, 23.9), (62.7, 23.0), (62.6, 28.1), (63.2, 27.7), (65.6, 29.1), (65.2, 29.6), (64.7, 27.2), (67.7, 29.1), (67.7, 29.7), (67.9, 30.4), (67.9, 31.0), (69.3, 30.6), (64.3, 33.9), (64.9, 33.9), (65.3, 34.1), (64.5, 34.8), (63.2, 36.4), (63.2, 37.0), (71.6, 37.3), (71.8, 29.0), (52.6, 40.8), (53.2, 40.8), (52.6, 41.6), (53.2, 41.6), (52.6, 42.4), (53.2, 42.4), (52.6, 43.2), (53.2, 43.9), (5.3, 9.5), (5.75, 9.5), (6.4, 9.3), (6.4, 10.0), (3.0, 12.0), (2.2, 22.1), (2.7, 22.1), (2.1, 24.0), (22.2, 40.5), (22.2, 41.1), (22.2, 42.0), (22.2, 42.7), (22.2, 43.3), (6.1, 30.3), (6.6, 30.3), (7.1, 30.3))
    + _v("m", (51.7, 15.1), (61.2, 24.9), (61.7, 24.9), (62.2, 24.9), (62.7, 24.9), (62.2, 22.3), (60.7, 16.2), (62.0, 15.4)) + _h("m", (60.9, 15.3), (36.8, 17.3), (37.9, 17.4), (36.8, 18.1), (37.9, 18.2), (3.7, 12.6)) + [("s", 48.5, 12.0, 45), ("s", 68.7, 31.5, 45)]
    + _h("b", (49.2, 6.9), (70.8, 29.5), (69.9, 19.7), (71.0, 20.0)) + _v("b", (4.2, 11.7)) + _v("i", (4.1, 14.4), (5.9, 14.5), (7.0, 20.4), (8.7, 20.4), (71.0, 36.3), (72.0, 36.3)) + _h("i", (53.8, 11.3), (53.8, 12.2)))
BARE = {(36.6, 42.6): 0, (71.2, 33.4): 0, (12.2, 41.8): 0, (63, 43.8): 0}        # seats without a gold ring round their hole
GOLD_DOTS = ((36.0, 40.6, 1.1), (38.6, 40.9, 1.0), (34.6, 41.4, 1.15), (34.6, 43.2, 1.1), (5.5, 8.4, .95), (5.5, 10.9, .95), (10.4, 43.0, 1.1), (7.0, 37.5, .8), (8.3, 5.1, 1.7), (68.9, 34.9, 1.4))
PIC = {n: ((k % 4)/4+.01, (k//4)/3+.015, (k % 4+1)/4-.01, (k//4+1)/3-.015) for k, n in enumerate("tan grey resistor blue tin peach ivory chip brown white green black".split())}
KIND = {"s": (.62, .32, .3, .17), "m": (1.0, .52, .5, .25), "b": (1.0, .56, .5, .24), "i": (1.05, .72, .5, .36), "r": (1.0, .5, .32, .22)}

def atlas(S=128):
    """one picture for all the small parts: twelve faces, 1 by 1 each"""
    import numpy as np; from PIL import Image, ImageDraw, ImageFilter; import art
    im = Image.new("RGB", (4*S, 3*S)); mr = Image.new("RGB", im.size); C = {"tan": (150, 116, 84), "grey": (124, 116, 108), "resistor": (24, 24, 26), "blue": (18, 96, 190), "tin": (190, 190, 188), "peach": (222, 176, 156), "ivory": (206, 198, 178), "chip": (30, 30, 33), "brown": (92, 64, 46), "white": (226, 224, 218), "green": (40, 92, 60), "black": (14, 14, 16)}
    for k, (n, c) in enumerate(C.items()):
        a = art.grain((S, S), c, 5, k+3, 1.1); d = ImageDraw.Draw(a); f = art.font(S*.42)
        if n in ("tan", "grey", "brown"): d.rectangle([0, 0, S*.07, S], fill=tuple(int(v*.72) for v in c)); d.rectangle([S*.93, 0, S, S], fill=tuple(int(v*.72) for v in c)); d.line([S*.2, S*.18, S*.8, S*.14], fill=tuple(min(255, int(v*1.16)) for v in c), width=S//30)
        if n == "resistor": d.text((S/2, S/2), "103", font=f, fill=(168, 168, 164), anchor="mm")
        if n == "tin": a = Image.blend(a, a.filter(ImageFilter.GaussianBlur(7)), .6)
        x, y = (k % 4)*S, (k//4)*S; im.paste(a, (x, y)); mr.paste((255, 70 if n == "tin" else 90 if n == "blue" else 150, 240 if n == "tin" else 0), (x, y, x+S, y+S))
    return im, dict(mr=mr)
def part(o, kind, x, y, turn, z, body=None, fillet=True):
    """one small part: its body, its two tinned ends, and the solder that climbs up them"""
    L, w, h, cap = KIND[kind]; c, s = math.cos(math.radians(turn)), math.sin(math.radians(turn)); at = lambda u, v=0: (x+u*c-v*s, y+u*s+v*c); body = body or {"s": "tan", "m": "grey", "b": "blue", "i": "peach", "r": "resistor"}[kind]
    o.box(*at(0), z+.02, L-2*cap+.02, w*.97, h*.96, PIC[body], turn, .03)
    for e in (-1, 1): o.box(*at(e*(L-cap)/2), z+.02, cap, w, h, PIC["white" if kind == "i" else "tin"], turn, .05); fillet and o.solder(*at(e*L/2), z, w*1.02, h*.72, .17, PIC["tin"], turn+(0 if e > 0 else 180))
def seen(z, keep=lambda x, y: True):
    o = lot(down=True)
    for k, (kind, x, y, turn) in enumerate(SEEN_PARTS):
        if keep(x, y): part(o, kind, x, y, turn, z, ("tan", "grey", "brown")[k % 3] if kind in "sm" else None)
    return o
def pads(): return [(x+e*(KIND[k][0]/2+.03)*math.cos(math.radians(t)), y+e*(KIND[k][0]/2+.03)*math.sin(math.radians(t)), KIND[k][3]+.26, KIND[k][1]+.14, t) for k, x, y, t in SEEN_PARTS for e in (-1, 1)]
def strewn(z, areas, keep, seed=7, tries=900):
    """parts for the look only, where nobody has seen: under the lids, round the chips"""
    r = random.Random(seed); o = lot(down=True); took = []; pads_ = []
    for _ in range(tries):
        x0, y0, x1, y1 = r.choice(areas); x, y, t = round(r.uniform(x0, x1)/.25)*.25, round(r.uniform(y0, y1)/.25)*.25, r.choice((0, 90)); k = r.choice("sssmmr")
        L, w = KIND[k][0]+.4, KIND[k][1]+.3; a, b = (L, w) if t == 0 else (w, L)
        if any(abs(x-u) < (a+c)/2 and abs(y-v) < (b+d)/2 for u, v, c, d in took) or any(x+a/2 > k0 and x-a/2 < k2 and y+b/2 > k1 and y-b/2 < k3 for k0, k1, k2, k3 in keep): continue
        took.append((x, y, a, b)); part(o, k, x, y, t, z, r.choice(("tan", "grey", "brown")) if k != "r" else None, fillet=False)
    return o, took

# ---- the ways a click or a verdict can light up. Both ends are contacts the phone's map knows; the way between them is assumed
ENDS = [("battery", (20.0, 41.7), (15.5, 35.1), 1.0, 1, "from the battery's plug to the charger"), ("battery", (15.5, 35.1), (27.0, 27.4), .9, 1, "on to the power manager"), ("battery", (27.0, 27.4), (36.4, 27.5), .8, 1, "on to the processor"),
    ("charging", (29.5, 41.6), (16.8, 36.0), 1.0, 1, "from the lower board's plug to the charger"), ("sim", (56.4, 41.0), (45.4, 32.0), .12, 4, "from the SIM board's plug to the processor"), ("memory", (46.4, 25.0), (50.6, 25.0), .1, 8, "processor to flash memory"),
    ("radio", (44.0, 36.0), (65.4, 37.2), .22, 1, "Wi-Fi chip to an aerial plug; which of the two plugs is not known"), ("cable", (47.0, 41.2), (43.0, 33.0), .11, 6, "from the black cable's plug; what runs in it is not known")]
# what a way says when it glows: which need of the phone's map its first contact is, what it touches, and whether the direction is known
GLOWS = {"battery": dict(kind="power", flows=True, need=["main_board", "battery connector"], touches=["Socket of the main battery plug", "Battery plug and its flat cable", "Battery", "Charger", "Power manager", "Processor, with the memory on top"]),
    "charging": dict(kind="charge", flows=True, need=["charging_board", "USB-C"], touches=["Plugs of the flat cables", "Flat cable to the lower board", "USB-C socket", "Lower board", "Charger"]),
    "sim": dict(kind="data", touches=["Long flat cable of the SIM board", "SIM board and its lid", "Processor, with the memory on top"]), "memory": dict(kind="data", touches=["Flash memory", "Processor, with the memory on top"]),
    "radio": dict(kind="radio", touches=["Wi-Fi and Bluetooth", "Aerial cable"]), "cable": dict(kind="unknown", touches=["Second flat cable to the lower end", "Processor, with the memory on top"])}
def routes(outline, bosses, holes, off=3.4):
    """{name: [(lines, width of one, says)]}, and thin tracks that fill the board, none of them crossing another. Found once and kept beside this script: finding them takes two minutes"""
    import hashlib, json; from pathlib import Path
    kept = Path(__file__).with_name("routes.json"); key = hashlib.sha1(repr((outline, bosses, holes, off, SEEN_PARTS, ENDS)).encode()).hexdigest()
    if kept.is_file() and (d := json.loads(kept.read_text()))["key"] == key: return {n: [([[tuple(p) for p in q] for q in l], w, t) for l, w, t in v] for n, v in d["named"].items()}, [([tuple(p) for p in q], w) for q, w in d["thin"]], [tuple(v) for v in d["vias"]]
    sh = lambda p: (p[0]-off, p[1]-off); R = copper.Router(69, 43); R.outside([sh(p) for p in outline]); named = {}
    for x, y in bosses: R.disc(x-off, y-off, 2.6)
    for x0, y0, x1, y1 in holes: R.rect(x0-off-.5, y0-off-.5, x1-off+.5, y1-off+.5)
    R.disc(67.8-off, 23.7-off, 4.9)
    for name, a, b, w, n, says in ENDS:
        wide = w if n == 1 else w*n*2; line = R.way(sh(a), sh(b), wide+.3, 1.3)
        if line is None: print("  no room for", name, says); continue
        R.take(line, wide+.3); named.setdefault(name, []).append(([line] if n == 1 else copper.bundle(line, n, w*2), w, says))
    r = random.Random(3); thin = []; pts = [sh((x+e*.4*math.cos(math.radians(t)), y+e*.4*math.sin(math.radians(t)))) for k, x, y, t in SEEN_PARTS for e in (-1, 1)]; ends = pts+[(r.uniform(2, 67), r.uniform(2, 41)) for _ in range(220)]; vias = []
    for a in pts*2+ends[len(pts):]:
        near = [b for b in ends if .9 < math.dist(a, b) < 9]
        if not near: continue
        b = r.choice(near); n = r.choice((1, 1, 1, 2, 3, 4)); w = r.choice((.09, .1, .12, .2)); line = R.way(a, b, n*w*2, .45)
        if line is None or len(line) > 9: continue
        R.take(line, n*w*2+.15); thin += [(q, w) for q in copper.bundle(line, n, w*2)]; vias += [(*q[j], .11) for q in copper.bundle(line, n, w*2) for j in (0, -1)]
    near = lambda v: [near(x) for x in v] if isinstance(v, (list, tuple)) else round(v, 3) if isinstance(v, float) else v
    kept.write_text(json.dumps({"key": key, "says": "drawn by board.py: route assumed", "named": {n: near(v) for n, v in named.items()}, "thin": near(thin), "vias": near(vias)}, separators=(",", ":"))); return named, thin, vias
def face(S, outline, bosses, holes, off=3.4):
    named, thin, vias = routes(outline, bosses, holes, off); sh = lambda x, y: (x-off, y-off); r = random.Random(9); n = len(outline)
    tracks = [(q, w) for sets in named.values() for lines, w, _ in sets for q in lines]+thin; rim = []
    for (x0, y0), (x1, y1) in zip(outline, outline[1:]+outline[:1]):
        k = int(math.dist((x0, y0), (x1, y1))/.8); cx, cy = 37.8, 24.7
        for j in range(k): t = (j+.5)/k; x, y = x0+(x1-x0)*t, y0+(y1-y0)*t; u = .5/math.hypot(cx-x, cy-y); rim.append((*sh(x+(cx-x)*u, y+(cy-y)*u), .09))
    vias = vias+rim+[(r.uniform(1, 68), r.uniform(1, 42), .08) for _ in range(900)]
    text = [("HS 11L", 48.0, 13.6, .85, 0), ("route assumed", 48.0, 14.9, .5, 0), ("J2", 18.9, 38.2, .55, 0), ("J3", 36.0, 36.0, .55, 0), ("J4", 47.4, 40.6, .55, 0), ("TP", 30.0, 36.2, .5, 0), ("B+", 10.2, 36.2, .6, 0)]
    pic = copper.face(69, 43, S, tracks, [(*sh(x, y), a, b, t) for x, y, a, b, t in pads()], [(*sh(x, y), 4.7, 1.9) for x, y in bosses if (x, y) not in BARE]+[(*sh(x, y), d, 0) for x, y, d in GOLD_DOTS], vias, text, codes=[(*sh(57.0, 14.8), 2.3, 18)], residue=[[sh(*q) for q in ((x0-1.2, y0-1.1), (x1+1.4, y0-.9), (x1+1.1, y1+1.3), (x0-.9, y1+1.0))] for x0, y0, x1, y1 in holes])
    return pic, named
