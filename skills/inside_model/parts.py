"""Pieces that come back in every device: metal lids over chips, plugs of flat cables, chips, the hundreds of small parts, pin rows, screw terminals, relays, whole modules.
Each takes the plan it is drawn in (kit.Plan), the name of the body it belongs to (made before with kit.unit) and places in millimetres; heights are z. Heights of 1 to 1.5 mm are what makes a board read as a thing and not as print."""
import math, random
import numpy as np
from kit import UNITS, W, box, cyl, put, soft

def inside(q, pts):
    """whether the point lies in the outline"""
    x, y = q; on = False
    for (a, b), (c, d) in zip(pts, pts[1:]+pts[:1]):
        if (b > y) != (d > y) and x < (c-a)*(y-b)/(d-b)+a: on = not on
    return on
def near(q, pts):
    """distance from the point to the outline's edge"""
    p = np.array(q, float); a = np.array(pts, float); d = np.roll(a, -1, 0)-a; t = np.clip(((p-a)*d).sum(1)/np.maximum((d*d).sum(1), 1e-9), 0, 1); return float(np.linalg.norm(a+d*t[:, None]-p, axis=1).min())
def shrunk(pts, by):
    """the outline drawn in towards its middle"""
    n = len(pts); mx, my = sum(p[0] for p in pts)/n, sum(p[1] for p in pts)/n
    return [(x+(by if x < mx else -by), y+(by if y < my else -by)) for x, y in pts]

def shield(p, name, pts, z0, z1, tex=None, mat="nickel", wall=.18, r=.5):
    """a pressed metal lid: hollow, its edge folded down, a low bead along the fold"""
    full = p.poly(pts, z0, z1, r, .22); put(name, full.cut(p.poly(shrunk(pts, wall), z0-.2, z1-wall, r)), mat, tex)
    put(name, p.poly(pts, z1, z1+.05, r).cut(p.poly(shrunk(pts, .75), z1-.1, z1+.2, r)), mat)
def plug(p, name, x0, y0, x1, y1, z, tex=None, lid=True, pitch=.35):
    """a board-to-board plug of a flat cable: under its metal clamp, or open with its two rows of contacts"""
    put(name, p.box(x0+.25, y0+.25, z, x1-.25, y1-.25, z+.54, .2), "black")
    if lid: put(name, p.box(x0, y0, z+.54, x1, y1, z+.94, .35, .12), "tin", tex); put(name, p.box(x0+.45, y0+.45, z+.94, x1-.45, y1-.45, z+.97, .25), "tin", tex)
    else: put(name, [p.box(x0+.5+pitch*k, y, z+.54, x0+.5+pitch*k+pitch*.52, y+.5, z+.66) for k in range(int((x1-x0-1)/pitch)) for y in (y0+.5, y1-1)], "gold")
def chip(p, name, x, y, w, h, z, t, tex, legs=0, pitch=.8):
    """a chip with its print; ``legs``: how many on each long side (none: it sits on balls)"""
    lift = .1 if legs else .04; put(name, p.box(x, y, z+lift, x+w, y+h, z+lift+t, .15, .06), "chip", p.lay(tex, x, y, x+w, y+h) if tex else None)
    if legs:
        o = (w-pitch*(legs-1))/2
        for k in range(legs):
            c = x+o+pitch*k; put(name, [q for a, b in ((y-1.0, y+.05), (y+h-.05, y+h+1.0)) for q in (p.box(c-.17, a, z, c+.17, b, z+.14), p.box(c-.17, y-.3 if a < y else y+h, z, c+.17, y if a < y else y+h+.3, z+lift+t*.5))], "tin")
SIZES = ((.6, .3, .3), (.6, .3, .3), (1.0, .5, .5), (1.0, .5, .45), (1.6, .8, .8), (2, 1.2, .9))
def small_parts(p, name, outline, keep, z, holes=(), tries=5200, seed=11, sizes=SIZES, grid=.3):
    """capacitors, resistors and coils strewn as on such a board: inside ``outline``, off ``keep`` ((x0, y0, x1, y1) or an outline) and off ``holes`` ((x, y, radius)); each with its two tinned ends"""
    rnd = random.Random(seed); xs, ys = [q[0] for q in outline], [q[1] for q in outline]; rects = [k for k in keep if len(k) == 4 and not isinstance(k[0], tuple)]; shapes = [list(k) for k in keep if isinstance(k[0], tuple)]
    out = {"ceramic_tan": [], "ceramic_grey": [], "resistor": [], "tin": []}
    for _ in range(tries):
        w, h, t = rnd.choice(sizes); turn = rnd.random() < .5; a, b = (h, w) if turn else (w, h)
        x, y = round(rnd.uniform(min(xs), max(xs))/grid)*grid, round(rnd.uniform(min(ys), max(ys))/grid)*grid; far = math.hypot(a, b)/2+.1; q = (x-a/2-.1, y-b/2-.1, x+a/2+.1, y+b/2+.1)
        if not inside((x, y), outline) or near((x, y), outline) < far+.7 or any(q[0] < k[2] and q[2] > k[0] and q[1] < k[3] and q[3] > k[1] for k in rects) or any(math.hypot(x-c, y-d) < r+max(a, b)/2 for c, d, r in holes) or any(inside((x, y), s) or near((x, y), s) < far+.25 for s in shapes): continue
        rects.append(q); e = .22*w; m = rnd.choice(("ceramic_tan", "ceramic_tan", "ceramic_grey", "resistor"))
        if turn: out[m].append(p.box(x-a/2, y-b/2+e, z, x+a/2, y+b/2-e, z+t)); out["tin"] += [p.box(x-a/2, y-b/2, z, x+a/2, y-b/2+e, z+t), p.box(x-a/2, y+b/2-e, z, x+a/2, y+b/2, z+t)]
        else: out[m].append(p.box(x-a/2+e, y-b/2, z, x+a/2-e, y+b/2, z+t)); out["tin"] += [p.box(x-a/2, y-b/2, z, x-a/2+e, y+b/2, z+t), p.box(x+a/2-e, y-b/2, z, x+a/2, y+b/2, z+t)]
    for m, o in out.items():
        if o: put(name, o, m)

def pins(p, name, x, y, z, n, rows=1, pitch=2.54, up=6.0, along="x"):
    """a pin row on its black strip, first pin at x, y"""
    at = [(x+pitch*k, y+pitch*r) if along == "x" else (x+pitch*r, y+pitch*k) for k in range(n) for r in range(rows)]
    put(name, [p.box(a-1.2, b-1.2, z, a+1.2, b+1.2, z+2.5) for a, b in at], "black"); put(name, [p.box(a-.32, b-.32, z+2.5, a+.32, b+.32, z+2.5+up) for a, b in at], "gold")
def terminals(p, name, x, y, z, n, pitch=5.08, deep=7.6, high=10, mat="terminal_blue", along="x"):
    """screw terminals in a row, first screw at x, y"""
    for k in range(n):
        a, b = (x+pitch*k, y) if along == "x" else (x, y+pitch*k); w, d = (pitch, deep) if along == "x" else (deep, pitch)
        put(name, p.box(a-w/2+.03, b-d/2+.03, z, a+w/2-.03, b+d/2-.03, z+high, 0, .5).cut(p.cyl(3.9, 9, a, b, z+high-2.2)), mat); put(name, screw_in(p, a, b, z+high-2.0), "steel")
def screw_in(p, x, y, z, d=3.6): return p.cyl(d, .9, x, y, z, .15).cut(p.box(x-d/2, y-.35, z+.45, x+d/2, y+.35, z+2))
def can(p, name, x, y, z, d, h, mat="can_black"):
    """an upright capacitor: sleeve, bare top with its cross"""
    put(name, p.cyl(d, h, x, y, z, min(.8, d*.08)), mat); put(name, p.cyl(d*.8, .06, x, y, z+h).cut(p.box(x-d, y-.12, z+h-.1, x+d, y+.12, z+h+1)).cut(p.box(x-.12, y-d, z+h-.1, x+.12, y+d, z+h+1)), "steel")
def standoffs(p, name, at, z0, z1, d=5.5, mat="brass"): put(name, [p.cyl(d, z1-z0, x, y, z0) for x, y in at], mat); put(name, [p.screw(x, y, z1, 5.4, 1.6) for x, y in at], "steel")
def module(p, name, x0, y0, x1, y1, z, tex, t=1.6, holes=(), mat="solder_mask", d=3.0):
    """a bare board of a bought module, with its drawn upper side"""
    b = p.box(x0, y0, z, x1, y1, z+t, .6)
    for x, y in holes: b = b.cut(p.cyl(d, 9, x, y, z-2))
    put(name, b, mat, p.lay(tex, x0, y0, x1, y1)); return z+t

def lid(p, name, pts, z0, z1, tex=None, mat="nickel", r=.7, step=.34, raised=()):
    """a metal lid as on phones: the fence soldered to the board, the lid pressed over it a step further in, every fold round. ``raised``: outlines pressed up a little"""
    zm = z0+(z1-z0)*.55; low = p.poly(pts, z0, zm, r); low = low.cut(p.poly(shrunk(pts, step*1.6), z0-1, zm+1, r)); put(name, soft(low, ">Z", .16), mat); top = p.poly(shrunk(pts, step), z0+.15, z1, r, .2); put(name, top.cut(p.poly(shrunk(pts, step+.16), z0-1, z1-.14, r)), mat, tex)
    for q in raised: put(name, p.poly(q, z1-.02, z1+.12, .5, .1), mat, tex)
def rf_socket(p, name, x, y, z, a=2.2):
    """the tiny socket a workshop measures the radio at: a square steel frame, a ring in it, a pin in that"""
    k = a/2.2; put(name, p.box(x-a/2, y-a/2, z, x+a/2, y+a/2, z+.5*k, .25*k, .08), "steel"); put(name, p.cyl(1.7*k, .5*k, x, y, z+.5*k).cut(p.cyl(1.15*k, 3, x, y, z+.4)).faces(">Z").edges().fillet(.07*k), "steel"); put(name, p.cyl(1.15*k, .06, x, y, z+.52*k), "black"); put(name, p.cyl(.42*k, .3*k, x, y, z+.5*k, .08*k), "gold"); put(name, [p.box(x+i*a/2-.22*k, y+j*a/2-.22*k, z, x+i*a/2+.22*k, y+j*a/2+.22*k, z+.16) for i, j in ((-1.1, 0), (1.1, 0), (0, -1.1), (0, 1.1))], "tin")
def spring(p, name, x, y, z, w=1.2, long=2.0, high=1.25, gold=True):
    """a bent spring that presses on a contact in the frame"""
    put(name, p.box(x-w/2, y-long/2, z, x+w/2, y+long/2, z+.14, .1), "steel"); k = p.k; pts = [(-long/2, .12), (-long/2-.12, .5), (-long*.3, high), (long*.02, high+.06), (long*.3, high-.28), (long*.36, high-.22), (long*.02, high+.18), (-long*.36, high+.1), (-long/2-.26, .5), (-long/2-.12, .02)]
    put(name, W("YZ", origin=(x-w*.36, k*y, z)).polyline([(k*a, b) for a, b in pts]).close().extrude(w*.72), "gold" if gold else "steel")
def coax_plug(p, name, x, y, z, turn, wire="wire_white"):
    """the plug at the end of an aerial cable: a round cap pressed on its socket, a neck, two pairs of lugs round the cable"""
    def at(s): return s.rotate((0, 0, 0), (0, 0, 1), p.k*turn).translate((x, p.k*y, z))
    put(name, [at(q) for q in (cyl(2.0, .75, 0, 0, .25, .12), box(.7, -.55, .3, 2.5, .55, .85, .1, .1), box(2.3, -.62, .25, 3.0, .62, 1.05, .1, .15), box(3.3, -.7, .2, 4.3, .7, 1.15, .1, .2), box(.2, -.18, .98, 2.4, .18, 1.08))], "gold"); put(name, at(cyl(1.2, .1, 0, 0, .98)), "gold"); put(name, at(box(-1.5, -.75, .1, -.8, .75, .8, .15, .08)), "white")
