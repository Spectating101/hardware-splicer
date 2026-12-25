"""Copper for a board that is drawn: a small router that finds ways between points without crossing what is there, and the board's face painted over it: mask, pours, tracks, vias, bare metal, print, wear.
The real tracks of a board nobody has traced are not known. What comes out of here is "route assumed": it may look right, it may glow between two contacts that are known, it is never a fact about the board."""
import heapq, math, random
import numpy as np
from PIL import Image, ImageDraw, ImageFilter
from art import font, normal

class Router:
    def __init__(s, w, h, step=.2): s.w, s.h, s.step = w, h, step; s.nx, s.ny = int(w/step)+1, int(h/step)+1; s.shut = np.zeros((s.nx, s.ny), bool); X, Y = np.mgrid[0:s.nx, 0:s.ny]; s.X, s.Y = X*step, Y*step
    def disc(s, x, y, r): s.shut |= (s.X-x)**2+(s.Y-y)**2 < r*r
    def rect(s, x0, y0, x1, y1): s.shut |= (s.X > x0) & (s.X < x1) & (s.Y > y0) & (s.Y < y1)
    def outside(s, pts):
        im = Image.new("L", (s.nx, s.ny), 1); ImageDraw.Draw(im).polygon([(x/s.step, y/s.step) for x, y in pts], fill=0); s.shut |= np.asarray(im).T.astype(bool)
    def way(s, a, b, wide=.3, free=1.2, straight=.6):
        """[(x, y)] from a to b in straight and 45 degree lengths, ``wide`` mm kept clear for it; None where there is no room"""
        k = lambda p: (min(s.nx-1, max(0, round(p[0]/s.step))), min(s.ny-1, max(0, round(p[1]/s.step)))); A, B = k(a), k(b)
        grow = max(0, int(round(wide/2/s.step))); shut = s.shut
        if grow: shut = np.asarray(Image.fromarray((s.shut*255).astype("uint8")).filter(ImageFilter.MaxFilter(2*grow+1))) > 0
        shut = shut.copy()
        for p in (a, b): shut &= (s.X-p[0])**2+(s.Y-p[1])**2 > free**2
        D = [(1, 0), (1, 1), (0, 1), (-1, 1), (-1, 0), (-1, -1), (0, -1), (1, -1)]; far = lambda c: (lambda u, v: max(u, v)+.414*min(u, v))(abs(c[0]-B[0]), abs(c[1]-B[1]))
        best = {(A, -1): 0}; came = {}; q = [(far(A), 0, A, -1)]
        while q:
            _, g, c, d = heapq.heappop(q)
            if c == B: break
            if g > best.get((c, d), 1e9): continue
            for e in range(8) if d < 0 else (d, (d+1) % 8, (d-1) % 8):
                n = (c[0]+D[e][0], c[1]+D[e][1])
                if not (0 <= n[0] < s.nx and 0 <= n[1] < s.ny) or shut[n]: continue
                t = g+(1.414 if e % 2 else 1)+(straight*3 if e != d and d >= 0 else 0)
                if t < best.get((n, e), 1e9): best[(n, e)] = t; came[(n, e)] = (c, d); heapq.heappush(q, (t+far(n), t, n, e))
        else: return None
        out = [(c, d)]
        while out[-1] in came: out.append(came[out[-1]])
        p = [np.array(c) for c, _ in out[::-1]]; keep = [p[0]]+[y for x, y, z in zip(p, p[1:], p[2:]) if tuple(y-x) != tuple(z-y)]+[p[-1]]; line = [(float(c[0]*s.step), float(c[1]*s.step)) for c in keep]; line[0], line[-1] = tuple(a), tuple(b); return line
    def take(s, line, wide):
        im = Image.new("L", (s.nx, s.ny), 0); ImageDraw.Draw(im).line([(x/s.step, y/s.step) for x, y in line], fill=1, width=max(1, int(round(wide/s.step)))); s.shut |= np.asarray(im).T.astype(bool)
def beside(line, by):
    """the same way, ``by`` mm to the side"""
    q = np.array(line, float); d = np.diff(q, axis=0); L = np.linalg.norm(d, axis=1); q = q[np.concatenate([[True], L > 1e-9])]; d = np.diff(q, axis=0); d /= np.linalg.norm(d, axis=1)[:, None]; n = np.stack([-d[:, 1], d[:, 0]], 1); m = np.vstack([n[:1], n[:-1]+n[1:], n[-1:]]); m[1:-1] /= np.maximum((m[1:-1]*n[1:]).sum(1), .35)[:, None]; return [tuple(p) for p in q+m*by]
def bundle(line, n, pitch): return [beside(line, (k-(n-1)/2)*pitch) for k in range(n)]

def face(w, h, S, tracks, pads, rings, vias, print_, codes=(), pour=True, bare=(), residue=(), base=(43, 41, 46), seed=5, wear=True):
    """the face of a board. tracks: [(points, width)]; pads (tinned): (x, y, w, h, turn); rings (bare gold): (x, y, outer, hole); vias: (x, y, r); bare: outlines of bare gold; print_: (text, x, y, mm, turn); codes: (x, y, size, cells); residue: outlines where something was stuck"""
    q = np.random.default_rng(seed); size = (int(w*S), int(h*S)); L = lambda v=0: Image.new("L", size, v); at = lambda pts: [(x*S, y*S) for x, y in pts]
    def noise(cells, amp): a = np.asarray(Image.fromarray(q.integers(0, 255, (max(2, int(h*cells)), max(2, int(w*cells)))).astype("uint8")).resize(size, Image.BICUBIC), "f4"); return (a/127.5-1)*amp
    trk, gap = L(), L(); T, G_ = ImageDraw.Draw(trk), ImageDraw.Draw(gap)
    for pts, wd in tracks: G_.line(at(pts), fill=255, width=max(1, int((wd+.22)*S)), joint="curve")
    for pts, wd in tracks: T.line(at(pts), fill=255, width=max(1, int(wd*S)), joint="curve")
    for x, y, r in vias:
        for D, k in ((G_, r+.14), (T, r+.05)): D.ellipse([(x-k)*S, (y-k)*S, (x+k)*S, (y+k)*S], fill=255 if D is T or r > .12 else 0)
    trk = np.asarray(trk.filter(ImageFilter.GaussianBlur(S*.012)), "f4")/255; gap = np.asarray(gap.filter(ImageFilter.GaussianBlur(S*.014)), "f4")/255; copper = np.maximum(trk, (1-gap) if pour else 0)
    col = np.array(base, "f4")[None, None]*(1+.02*noise(3, 1)+.012*noise(14, 1))[..., None]; col = col*(.80+.24*copper[..., None])+np.array((3, 2, 0), "f4")*copper[..., None]
    hgt = 90+44*copper+noise(9, 2.2); rough = 118-10*copper+noise(2, 7); metal = np.zeros(size[::-1], "f4")
    dot = L(); D = ImageDraw.Draw(dot)
    for x, y, r in vias: D.ellipse([(x-r*.55)*S, (y-r*.55)*S, (x+r*.55)*S, (y+r*.55)*S], fill=255)
    k = np.asarray(dot.filter(ImageFilter.GaussianBlur(S*.02)), "f4")/255; hgt -= 34*k; col *= (1-.16*k)[..., None]
    def lay(mask, colour, m, ro, up, soft=.008):
        nonlocal col, hgt, rough, metal
        a = np.asarray(mask.filter(ImageFilter.GaussianBlur(S*soft)) if soft else mask, "f4")/255; col = col*(1-a[..., None])+np.asarray(colour, "f4")*a[..., None]; metal = metal*(1-a)+m*255*a; rough = rough*(1-a)+ro*a; hgt = hgt*(1-a)+up*a
    for shapes in residue:             # where a pad of glue sat: a duller skin with an edge, torn
        m = L(); d = ImageDraw.Draw(m); d.polygon(at(shapes), fill=150); a = np.asarray(m.filter(ImageFilter.GaussianBlur(S*.12)), "f4")*np.clip(.6+noise(.7, .5)+noise(4, .25), 0, 1)/255; col = col*(1-.5*a[..., None])+np.array((112, 108, 100), "f4")*.5*a[..., None]; rough += a*46; hgt += a*14
    g = L(); d = ImageDraw.Draw(g)
    for x, y, o, i in rings: d.ellipse([(x-o/2)*S, (y-o/2)*S, (x+o/2)*S, (y+o/2)*S], fill=255)
    for pts in bare: d.polygon(at(pts), fill=255)
    turn = noise(26, 1)*.45+noise(9, 1)*.3+noise(1.5, 1)*.3; tan = np.array((206, 172, 108), "f4")[None, None]*(1+.055*turn[..., None]); lay(g, tan, .92, 96+turn*16, 108+turn*3)
    d = ImageDraw.Draw(s1 := L())
    for x, y, o, i in rings:
        if i: d.ellipse([(x-i/2-.22)*S, (y-i/2-.22)*S, (x+i/2+.22)*S, (y+i/2+.22)*S], fill=200)
    lay(s1, (150, 118, 66), .9, 120, 92, .05)
    t = L(); d = ImageDraw.Draw(t)
    for x, y, a, b, turned in pads: c, s_ = math.cos(math.radians(turned)), math.sin(math.radians(turned)); d.polygon(at([(x+u*c-v*s_, y+u*s_+v*c) for u, v in ((-a/2, -b/2), (a/2, -b/2), (a/2, b/2), (-a/2, b/2))]), fill=255)
    lay(t, np.array((196, 196, 194), "f4")*(1+.05*turn[..., None]), .95, 74, 128, .02)
    if wear:                           # fine dust, and hair scratches that only show where light grazes
        z = L(); d = ImageDraw.Draw(z)
        for _ in range(int(w*h*.5)): x, y, r = q.uniform(0, size[0]), q.uniform(0, size[1]), q.uniform(.008, .03)*S; d.ellipse([x-r, y-r, x+r, y+r], fill=int(q.uniform(40, 130)))
        lay(z, (128, 124, 118), 0, 190, 126, .006); z = L(); d = ImageDraw.Draw(z)
        for _ in range(int(w*h/90)): x, y, l, a = q.uniform(0, size[0]), q.uniform(0, size[1]), q.uniform(.6, 4)*S, q.uniform(0, 3.14); d.line([x, y, x+l*math.cos(a), y+l*math.sin(a)], fill=70, width=max(1, int(S*.012)))
        a = np.asarray(z, "f4")/255; hgt -= a*22; rough += a*30
    ink = L(); d = ImageDraw.Draw(ink)
    for text, x, y, mm, turned in print_:
        f = font(mm*S*1.3); b = f.getbbox(text)
        g2 = Image.new("L", (b[2]+4, b[3]+4), 0); ImageDraw.Draw(g2).text((1, 1), text, font=f, fill=235); g2 = g2.rotate(turned, expand=True); ink.paste(g2, (int(x*S), int(y*S)), g2)
    r = random.Random(seed)
    for x, y, sz, n in codes:
        u = sz/n
        for i in range(n):
            for j in range(n):
                if i == 0 or j == n-1 or (j == 0 and i % 2 == 0) or (i == n-1 and j % 2) or (0 < i < n-1 and 0 < j < n-1 and r.random() < .5): d.rectangle([(x+i*u)*S, (y+j*u)*S, (x+(i+.94)*u)*S, (y+(j+.94)*u)*S], fill=225)
    lay(ink, (186, 184, 178), 0, 150, 140, .006)
    u8 = lambda a: Image.fromarray(np.clip(a, 0, 255).astype("uint8")); return u8(col), dict(normal=normal(u8(hgt), 1.5*S/30), mr=Image.merge("RGB", (L(255), u8(rough), u8(metal))), bump=.9)
