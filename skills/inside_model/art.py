"""The surfaces, drawn here: board, flexes, battery label, cover, etched metal. No photograph is used. Every picture is (image, options)."""
import math, random
import numpy as np
from PIL import Image, ImageDraw, ImageFont, ImageFilter, ImageChops
F = "/usr/share/fonts/truetype/dejavu/DejaVuSans%s.ttf"
def font(px, kind=""): return ImageFont.truetype(F % kind, max(6, round(px)))
def han(px): return ImageFont.truetype("/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc", max(6, round(px)))
def bent(pts, times=3):
    """the corners of a line of points taken round, the ends left where they are"""
    for _ in range(times): pts = [pts[0]]+[q for a, b in zip(pts, pts[1:]) for q in ((a[0]*.75+b[0]*.25, a[1]*.75+b[1]*.25), (a[0]*.25+b[0]*.75, a[1]*.25+b[1]*.75))]+[pts[-1]]
    return pts
def normal(h, k=2.0):
    a = np.asarray(h.convert("L"), float)/255; gx = np.roll(a, -1, 1)-np.roll(a, 1, 1); gy = np.roll(a, -1, 0)-np.roll(a, 1, 0)
    n = np.dstack([-gx*k, gy*k, np.ones_like(a)]); n /= np.linalg.norm(n, axis=2, keepdims=True); return Image.fromarray(((n*.5+.5)*255).astype("uint8"))
def mr(size, rough, metal): return Image.merge("RGB", (Image.new("L", size, 255), Image.new("L", size, int(rough*255)), Image.new("L", size, int(metal*255))))
def grain(size, base, amp, seed=1, blur=0):
    r = np.random.default_rng(seed).normal(0, amp, (size[1], size[0])); a = np.clip(np.array(base, float)[None, None]+r[..., None], 0, 255).astype("uint8"); i = Image.fromarray(a); return i.filter(ImageFilter.GaussianBlur(blur)) if blur else i
def qr(d, x, y, s, n=21, on=(230, 230, 226), seed=3):
    r = random.Random(seed); c = s/n
    for i in range(n):
        for j in range(n):
            f = [(a, b) for a, b in ((0, 0), (n-7, 0), (0, n-7)) if a <= i < a+7 and b <= j < b+7]
            if f: u, v = i-f[0][0], j-f[0][1]; v_ = max(abs(u-3), abs(v-3)); k = v_ != 2
            else: k = r.random() < .48
            if k: d.rectangle((x+i*c, y+j*c, x+(i+1)*c-.4, y+(j+1)*c-.4), fill=on)

def board(w, h, S, outline, keep, bosses, pads, texts, seed=5, base=(15, 19, 29), density=1.0, track=.07, stitch=True):
    """solder mask with tracks under it, vias, gold where metal lies bare, white print. outline in mm from the corner; keep: rectangles where nothing is drawn. density, track, stitch: a phone's board as it stands; a hobby module has about .06, .4 mm and no vias round its edge"""
    r = random.Random(seed); size = (int(w*S), int(h*S)); im = grain(size, base, 1.6, seed, .6); d = ImageDraw.Draw(im); metal = Image.new("L", size, 25); rough = Image.new("L", size, 92); hgt = Image.new("L", size, 120); M, R, H = ImageDraw.Draw(metal), ImageDraw.Draw(rough), ImageDraw.Draw(hgt)
    lt = tuple(min(255, int(c*1.9+12)) for c in base)
    for _ in range(int(w*h*.16*density)):      # bundles of tracks: straight, then 45 degrees, as a router lays them
        x, y = r.uniform(0, w), r.uniform(0, h); n = r.choice((1, 2, 3, 4, 6)); gap = .16*track/.07; a = r.choice((0, 90)); L1, L2, L3 = r.uniform(1, 7), r.uniform(.5, 2.5), r.uniform(1, 7); t = r.choice((-45, 45))
        for k in range(n):
            nx, ny = -math.sin(math.radians(a))*k*gap, math.cos(math.radians(a))*k*gap; p = [(x+nx, y+ny)]
            for ang, l in ((a, L1), (a+t, L2), (a, L3)): q = p[-1]; p.append((q[0]+l*math.cos(math.radians(ang)), q[1]+l*math.sin(math.radians(ang))))
            pts = [(u*S, v*S) for u, v in p]; d.line(pts, fill=lt, width=max(1, int(track*S))); H.line(pts, fill=150, width=max(1, int(track*S)))
    def gold(shape, box):
        getattr(d, shape)(box, fill=(214, 170, 82)); getattr(M, shape)(box, fill=255); getattr(R, shape)(box, fill=70); getattr(H, shape)(box, fill=100)
    for _ in range(int(w*h*.7*density)):
        x, y = r.uniform(0, w)*S, r.uniform(0, h)*S; q = .07*S; d.ellipse((x-q, y-q, x+q, y+q), fill=tuple(int(c*1.9+10) for c in base)); H.ellipse((x-q, y-q, x+q, y+q), fill=70)
    n = len(outline) if stitch else 0
    for i in range(n):                 # stitching vias and a bare copper rim along the edge
        (x0, y0), (x1, y1) = outline[i], outline[(i+1) % n]; L = math.hypot(x1-x0, y1-y0); k = int(L/.7)
        for j in range(k):
            t = (j+.5)/k; x, y = x0+(x1-x0)*t, y0+(y1-y0)*t; cx, cy = w/2, h/2; u = .45/math.hypot(cx-x, cy-y); x, y = (x+(cx-x)*u)*S, (y+(cy-y)*u)*S; q = .11*S; gold("ellipse", (x-q, y-q, x+q, y+q))
    for x0, y0, x1, y1 in pads: gold("rectangle", (x0*S, y0*S, x1*S, y1*S))
    for x, y, dia in bosses:
        q = dia/2*S; gold("ellipse", (x*S-q, y*S-q, x*S+q, y*S+q))
    for t, x, y, mm, rot in texts:
        f = font(mm*S*1.3); b = f.getbbox(t); g = Image.new("L", (b[2]+4, b[3]+4), 0); ImageDraw.Draw(g).text((1, 1), t, font=f, fill=235); g = g.rotate(rot, expand=True); im.paste((222, 224, 222), (int(x*S), int(y*S)), g)
    return im, dict(mr=Image.merge("RGB", (Image.new("L", size, 255), rough, metal)), normal=normal(hgt, 1.4), bump=.8)

def etched(w, h, S, base, lines, seed=1, dimples=None, brushed=True, rough=.3):
    """rolled sheet metal: fine lines one way, a few scratches, brighter and duller patches where hands were"""
    size = (int(w*S), int(h*S)); rr = np.random.default_rng(seed); a = rr.normal(0, 1, (size[1], size[0])); a = np.apply_along_axis(lambda v: np.convolve(v, np.ones(23)/23, "same"), 1, a); a /= a.std()
    im = Image.fromarray(np.clip(np.array(base, float)[None, None]+a[..., None]*4.5, 0, 255).astype("uint8")); H = Image.fromarray(np.clip(128+a*9, 0, 255).astype("uint8")); d = ImageDraw.Draw(im); hd = ImageDraw.Draw(H)
    for _ in range(int(w*h/60)): x, y, l, t = rr.uniform(0, size[0]), rr.uniform(0, size[1]), rr.uniform(20, 130), rr.uniform(0, 3.14); p = (x, y, x+l*math.cos(t), y+l*math.sin(t)); d.line(p, fill=tuple(min(255, c+16) for c in base)); hd.line(p, fill=100)
    spots = np.asarray(Image.fromarray(rr.integers(0, 255, (7, 9)).astype("uint8")).resize(size, Image.BICUBIC), float)/255
    if dimples:
        x0, y0, x1, y1, p, q = dimples; y = y0
        while y < y1:
            x = x0
            while x < x1: hd.ellipse(((x-q)*S, (y-q)*S, (x+q)*S, (y+q)*S), fill=92); x += p
            y += p
    for t, x, y, mm, col, kind in lines: d.text((x*S, y*S), t, font=font(mm*S*1.35, kind), fill=col)
    return im, dict(normal=normal(H, 2.0), mr=Image.merge("RGB", (Image.new("L", size, 255), Image.fromarray(np.clip((rough-.07+.16*spots)*255, 0, 255).astype("uint8")), Image.new("L", size, 255))))

def chip(w, h, S, lines, seed=2, tone=26):
    size = (int(w*S), int(h*S)); im = grain(size, (tone, tone+1, tone+3), 2.6, seed); d = ImageDraw.Draw(im); y = .16*h
    for t, mm in lines: d.text((.10*w*S, y*S), t, font=font(mm*S*1.35), fill=(150, 153, 156)); y += mm*1.75
    q = .055*min(w, h)*S; d.ellipse((.06*w*S, h*S-.06*h*S-2*q, .06*w*S+2*q, h*S-.06*h*S), outline=(96, 98, 100), width=max(1, int(q/4)))
    return im, {}

def flex(w, h, S, base, line, path_fn, n=9, texts=(), seed=4, weave=False):
    size = (int(w*S), int(h*S)); im = grain(size, base, 2.2, seed, .7); d = ImageDraw.Draw(im); H = Image.new("L", size, 128); hd = ImageDraw.Draw(H)
    if weave:                         # the layers lie over one another here and apart there: darker and lighter lengths, never one flat orange
        q = np.random.default_rng(seed); v = np.asarray(Image.fromarray(q.integers(0, 255, (9, 2)).astype("uint8")).resize(size, Image.BICUBIC), float)/255
        im = Image.fromarray(np.clip(np.asarray(im, float)*(.74+.34*v[..., None]), 0, 255).astype("uint8")); d = ImageDraw.Draw(im)
    for pts in path_fn: p = [(x*S, y*S) for x, y in pts]; d.line(p, fill=line, width=max(1, int(.13*S)), joint="curve"); hd.line(p, fill=175, width=max(1, int(.13*S)), joint="curve")
    for t, x, y, mm, rot, col in texts:
        f = font(mm*S*1.35, "-Bold"); b = f.getbbox(t); g = Image.new("L", (b[2]+4, b[3]+4), 0); ImageDraw.Draw(g).text((1, 1), t, font=f, fill=240); g = g.rotate(rot, expand=True); im.paste(col, (int(x*S), int(y*S)), g)
    shine = H.point(lambda v: 190 if v > 140 else 30); dull = H.point(lambda v: 82 if v > 140 else 108)      # copper under its yellow film
    return im, dict(normal=normal(H, 2.6), mr=Image.merge("RGB", (Image.new("L", size, 255), dull, shine)))

def battery(w, h, S):
    """the label as a cell of this type carries it: what is printed here is known of the BP42 (its label, read on photographs); the arrangement is mine"""
    size = (int(w*S), int(h*S)); im = grain(size, (30, 32, 37), 1.5, 9, .5); d = ImageDraw.Draw(im); W_ = (214, 216, 218); G = (150, 153, 157)
    def t(x, y, s, mm, c=W_, k=""): d.text((x*S, y*S), s, font=font(mm*S*1.35, k), fill=c)
    z = lambda x, y, u, mm, c=W_: d.text((x*S, y*S), u, font=han(mm*S*1.35), fill=c)
    t(24, 5.4, "BP42", 3.0, W_, "-Bold"); t(24, 10.4, "Rechargeable Li-ion Polymer Battery", 1.3); z(24, 12.6, "锂离子聚合物电池", 1.3); t(43, 12.8, "1ICP5/65/86", 1.2)
    d.line((24*S, 15.6*S, 60*S, 15.6*S), fill=G, width=max(1, int(.12*S)))
    for i, u in enumerate(("Nominal Voltage: 3.87 Vdc", "Limited Charge Voltage: 4.45 Vdc", "Rated Capacity: 4150 mAh  16.0 Wh", "Typical Capacity: 4250 mAh  16.4 Wh")): t(24, 16.8+i*2.1, u, 1.12)
    for i, u in enumerate(("标称电压 3.87 V", "充电限制电压 4.45 V", "额定容量 4150 mAh", "典型容量 4250 mAh")): z(51.6, 16.6+i*2.1, u, .98, G)
    d.line((24*S, 26*S, 60*S, 26*S), fill=G, width=max(1, int(.12*S)))
    for i, u in enumerate(("WARNING: do not open, crush, bend, pierce or heat this battery.", "Charge it only inside the phone it belongs to.", "ACHTUNG: nicht öffnen, quetschen, biegen, anstechen oder erhitzen.", "ATTENTION : ne pas ouvrir, écraser, plier, percer ni chauffer.", "PERINGATAN: jangan dibuka, ditekan, ditekuk, atau dipanaskan.")): t(24, 27.2+i*1.75, u, .84, G)
    for i, u in enumerate(("警告：请勿拆开、挤压、弯折、刺穿或加热本电池。", "仅可在原来的手机内充电。废旧电池请分类回收。")): z(24, 36.3+i*2.1, u, 1.05)
    t(24, 41.4, "Drawn by HS from what such a label says; not a photograph.", .84, G)
    d.line((24*S, 44*S, 60*S, 44*S), fill=G, width=max(1, int(.12*S)))
    c = (31, 55)                       # the crossed-out bin
    x, y = c; q = S; d.line([((x-3)*q, (y-3)*q), ((x-2.3)*q, (y+4)*q), ((x+2.3)*q, (y+4)*q), ((x+3)*q, (y-3)*q), ((x-3)*q, (y-3)*q)], fill=W_, width=int(.35*q)); d.line(((x-4.5)*q, (y-5)*q, (x+4.5)*q, (y+6)*q), fill=W_, width=int(.35*q)); d.line(((x+4.5)*q, (y-5)*q, (x-4.5)*q, (y+6)*q), fill=W_, width=int(.35*q))
    for k in range(3):                 # three arrows in a round
        a = math.radians(120*k-90); R_ = 4.2; cx, cy = 45*S, 55.5*S; d.arc((cx-R_*S, cy-R_*S, cx+R_*S, cy+R_*S), 120*k-80, 120*k+10, fill=W_, width=int(.9*S)); b = math.radians(120*k+14); px, py = cx+R_*S*math.cos(b), cy+R_*S*math.sin(b); d.regular_polygon((px, py, 1.25*S), 3, rotation=-(120*k+14)-180, fill=W_)
    t(24, 64.5, "Li-ion 00", 2.5, W_, "-Bold"); qr(d, 46*S, 64.6*S, 5.4*S); t(24, 69.4, "S/N: drawn, not real", 1.0, G)
    return im, dict(mr=mr(size, .42, .15), normal=normal(grain(size, (128,)*3, 7, 11, 1.2), 1.2))

def cover(w, h, S, traces, texts):
    """black plastic with aerials printed on it: rough where the laser went, then plated"""
    size = (int(w*S), int(h*S)); im = grain(size, (24, 25, 28), 2.4, 6, .5); d = ImageDraw.Draw(im); m = Image.new("L", size, 0); r = Image.new("L", size, 142); H = Image.new("L", size, 128); D = [ImageDraw.Draw(q) for q in (m, r, H)]
    for pts in traces:
        p = [(x*S, y*S) for x, y in pts]; d.polygon(p, fill=(46, 47, 50)); D[0].polygon(p, fill=70); D[1].polygon(p, fill=104); D[2].polygon(p, fill=165)
    for t, x, y, mm, rot in texts:
        f = font(mm*S*1.35, "-Bold"); b = f.getbbox(t); g = Image.new("L", (b[2]+4, b[3]+4), 0); ImageDraw.Draw(g).text((1, 1), t, font=f, fill=225); g = g.rotate(rot, expand=True); im.paste((205, 206, 208), (int(x*S), int(y*S)), g)
    return im, dict(mr=Image.merge("RGB", (Image.new("L", size, 255), r, m)), normal=normal(H, 2))

def label(w, h, S):
    size = (int(w*S), int(h*S)); im = grain(size, (238, 238, 234), 1.5, 8); d = ImageDraw.Draw(im); qr(d, .9*S, .9*S, (h-1.8)*S, on=(24, 24, 26), seed=6); d.text(((h+.3)*S, 1.2*S), "SIM", font=font(1.2*S*1.35, "-Bold"), fill=(30, 30, 32)); d.text(((h+.3)*S, 3.2*S), "drawn", font=font(.8*S*1.35), fill=(60, 60, 62)); return im, {}

def strips(w, h, S):
    """the orange pull strips: film with rows of dots, two tabs marked A, one B, and what they warn of, in my own words"""
    size = (int(w*S), int(h*S)); im = grain(size, (204, 104, 50), 3.2, 21, .8); d = ImageDraw.Draw(im); H = Image.new("L", size, 128); hd = ImageDraw.Draw(H)
    y = 1.0
    while y < h:
        x = 1.0
        while x < w:
            if not (30 < y < 58 and x < 6.4): d.ellipse(((x-.42)*S, (y-.42)*S, (x+.42)*S, (y+.42)*S), fill=(150, 78, 40)); hd.ellipse(((x-.42)*S, (y-.42)*S, (x+.42)*S, (y+.42)*S), fill=88)
            x += 1.62
        y += 1.62
    d.rectangle((0, 30*S, 6.4*S, 58*S), fill=(92, 58, 42))
    for t, x, y in (("A", 3.6, 9.4), ("B", 9.6, 43), ("A", 5, 78)): q = 1.7*S; d.ellipse((x*S-q, y*S-q, x*S+q, y*S+q), outline=(246, 238, 228), width=int(.22*S)); d.text((x*S, y*S), t, font=font(1.7*S*1.35), fill=(246, 238, 228), anchor="mm")
    for i, t in enumerate(("Pull A, then B.", "Never lever", "the battery.")): d.text((1.2*S, (62+i*2)*S), t, font=font(1.0*S*1.35), fill=(246, 238, 228))
    return im, dict(normal=normal(H, 1.6), mr=mr(size, .34, .05))
def brushed(w, h, S, base=(188, 190, 193), seed=31, rough=.34, along=True):
    r = np.random.default_rng(seed); n = (int(h*S), int(w*S)); a = r.normal(0, 1, n); k = 41
    a = np.apply_along_axis(lambda v: np.convolve(v, np.ones(k)/k, "same"), 1 if along else 0, a); a = a/a.std(); im = np.clip(np.array(base)[None, None]+a[..., None]*5, 0, 255).astype("uint8")
    return Image.fromarray(im), dict(normal=normal(Image.fromarray(np.clip(128+a*20, 0, 255).astype("uint8")), 1.1), mr=Image.merge("RGB", (Image.new("L", (n[1], n[0]), 255), Image.fromarray(np.clip(rough*255+a*14, 0, 255).astype("uint8")), Image.new("L", (n[1], n[0]), 255))))
def sheet(w, h, S, seed=41):
    """graphite film: matt and even, rolled in one direction, with a few creases where it was pressed on by hand. No wide waves: they mirror as clouds"""
    r = np.random.default_rng(seed); s = (int(w*S), int(h*S)); rolled = np.asarray(Image.fromarray(r.normal(128, 26, (s[1]//5+1, s[0])).clip(0, 255).astype("uint8")).resize(s, Image.BICUBIC), float); fine = r.normal(0, 5, (s[1], s[0]))
    fold = Image.new("L", s, 0); d = ImageDraw.Draw(fold)
    for _ in range(9): x, y, a, l = r.uniform(0, s[0]), r.uniform(0, s[1]), r.uniform(0, math.pi), r.uniform(3, 14)*S; d.line([(x+math.cos(a+.05*k)*l*k/6, y+math.sin(a+.05*k)*l*k/6) for k in range(7)], fill=int(r.uniform(50, 120)), width=max(1, int(.09*S)))
    crease = np.asarray(fold.filter(ImageFilter.GaussianBlur(.05*S)), float); hgt = Image.fromarray((128+(rolled-128)*.22+fine+crease*.5).clip(0, 255).astype("uint8"))
    return grain(s, (35, 36, 38), 1.8, seed, .4), dict(normal=normal(hgt, .5), mr=Image.merge("RGB", (Image.new("L", s, 255), Image.fromarray((142+(rolled-128)*.25+crease*.15).clip(0, 255).astype("uint8")), Image.new("L", s, 70))))

def foil(w, h, S, seed=61):
    """copper foil, pressed on: creases, finger marks, a little tarnish"""
    r = np.random.default_rng(seed); s = (int(w*S), int(h*S)); a = np.asarray(Image.fromarray(r.integers(0, 255, (18, 19)).astype("uint8")).resize(s, Image.BICUBIC), float); b = np.asarray(Image.fromarray(r.integers(0, 255, (90, 95)).astype("uint8")).resize(s, Image.BICUBIC), float)
    c = np.array((206, 132, 92), float)[None, None]*(.88+.2*a[..., None]/255); return Image.fromarray(np.clip(c, 0, 255).astype("uint8")), dict(normal=normal(Image.fromarray((a*.55+b*.45).astype("uint8")), 1.1), mr=Image.merge("RGB", (Image.new("L", s, 255), Image.fromarray(np.clip(62+a*.22, 0, 255).astype("uint8")), Image.new("L", s, 255))))
def perfboard(w, h, S, pitch=2.54, base=(24, 92, 52), first=None):
    """a prototype board: a plated ring round every hole, rows and columns printed at the edge"""
    size = (int(w*S), int(h*S)); im = grain(size, base, 2, 71, .6); d = ImageDraw.Draw(im); metal = Image.new("L", size, 20); M = ImageDraw.Draw(metal); hgt = Image.new("L", size, 120); H = ImageDraw.Draw(hgt)
    nx, ny = int((w-4)/pitch), int((h-4)/pitch); x0, y0 = first or ((w-(nx-1)*pitch)/2, (h-(ny-1)*pitch)/2)
    for i in range(nx):
        for j in range(ny):
            x, y = (x0+i*pitch)*S, (y0+j*pitch)*S; q, k = .95*S, .5*S
            for D, f in ((d, (206, 196, 170)), (M, 235), (H, 150)): D.ellipse((x-q, y-q, x+q, y+q), fill=f)
            for D, f in ((d, (20, 24, 20)), (M, 10), (H, 10)): D.ellipse((x-k, y-k, x+k, y+k), fill=f)
    return im, dict(mr=Image.merge("RGB", (Image.new("L", size, 255), Image.new("L", size, 105), metal)), normal=normal(hgt, 1.6))
def screen_text(w, h, S, lines, base=(28, 66, 214), ink=(236, 244, 255), cols=16):
    """a character display as it stands lit: every character on its own 5 x 8 field"""
    size = (int(w*S), int(h*S)); im = Image.new("RGB", size, base); d = ImageDraw.Draw(im); mx, my = w*.045, h*.12; cw, ch = (w-2*mx)/cols, (h-2*my)/len(lines)
    for j, t in enumerate(lines):
        for i in range(cols):
            x, y = (mx+i*cw)*S, (my+j*ch)*S; d.rectangle((x+.12*cw*S, y+.06*ch*S, x+.88*cw*S, y+.94*ch*S), fill=tuple(min(255, int(c*1.12+6)) for c in base))
            if i < len(t) and t[i] != " ": d.text((x+cw*S/2, y+ch*S/2), t[i], font=ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSansMono-Bold.ttf", int(ch*S*.74)), fill=ink, anchor="mm")
    return im, dict(glow=.9)
def printed(w, h, S, base, lines, rough=.5, amp=2.0, seed=81):
    """a plain face with print on it: (text, x, y, height in mm, colour, "" or "-Bold")"""
    size = (int(w*S), int(h*S)); im = grain(size, base, amp, seed, .5); d = ImageDraw.Draw(im)
    for t, x, y, mm, col, kind in lines: d.text((x*S, y*S), t, font=font(mm*S*1.35, kind), fill=col)
    return im, dict(mr=mr(size, rough, 0))
def mesh(w, h, S, pitch=.22, seed=91):
    """woven cloth over a sound hole"""
    size = (int(w*S), int(h*S)); y, x = np.mgrid[0:size[1], 0:size[0]]/S; a = (np.sin(x/pitch*2*np.pi)*np.sin(y/pitch*2*np.pi)*.5+.5); c = np.array((30, 30, 32), float)[None, None]*(.7+.6*a[..., None]); return Image.fromarray(np.clip(c, 0, 255).astype("uint8")), dict(normal=normal(Image.fromarray((a*255).astype("uint8")), .8), mr=mr(size, .75, .1))
def plate_grey(w, h, S, base=(128, 125, 122), seed=95):
    """the grainy grey plate on the back of a plug"""
    size = (int(w*S), int(h*S)); q = np.random.default_rng(seed); a = np.asarray(Image.fromarray(q.integers(0, 255, (int(h*9), int(w*9))).astype("uint8")).resize(size, Image.BICUBIC), float)/127.5-1; b = np.asarray(Image.fromarray(q.integers(0, 255, (int(h*3), int(w*3))).astype("uint8")).resize(size, Image.BICUBIC), float)/127.5-1
    c = np.array(base, float)[None, None]*(1+.06*a[..., None]+.05*b[..., None]); return Image.fromarray(np.clip(c, 0, 255).astype("uint8")), dict(normal=normal(Image.fromarray(np.clip(128+a*30+b*16, 0, 255).astype("uint8")), 1.1), mr=mr(size, .56, .55))
def copper_sheet(w, h, S, seed=61):
    """thin copper tape laid flat: pale, matt, a few soft waves and finger marks"""
    r = np.random.default_rng(seed); s = (int(w*S), int(h*S)); f = lambda n: np.asarray(Image.fromarray(r.integers(0, 255, (int(h/n)+2, int(w/n)+2)).astype("uint8")).resize(s, Image.BICUBIC), float)/127.5-1; a, b = f(4), f(1.2)
    c = np.array((214, 154, 126), float)[None, None]*(1+.05*a[..., None]+.02*b[..., None]); return Image.fromarray(np.clip(c, 0, 255).astype("uint8")), dict(normal=normal(Image.fromarray(np.clip(128+a*40+b*10, 0, 255).astype("uint8")), 1.0), mr=Image.merge("RGB", (Image.new("L", s, 255), Image.fromarray(np.clip(104+a*18+b*8, 0, 255).astype("uint8")), Image.new("L", s, 215))))
def fine(fn, S_at):
    """drawn at twice the size and brought down, so that slanting lines are smooth"""
    def made(*a, **k):
        a = list(a); a[S_at] = a[S_at]*2; im, o = fn(*a, **k); half = (im.size[0]//2, im.size[1]//2); small = lambda q: q.resize(half, Image.LANCZOS)
        return small(im), {n: small(v) if isinstance(v, Image.Image) else v for n, v in o.items()}
    return made
board, flex, battery, cover, label, strips, chip, perfboard, printed = (fine(f, 2) for f in (board, flex, battery, cover, label, strips, chip, perfboard, printed))
