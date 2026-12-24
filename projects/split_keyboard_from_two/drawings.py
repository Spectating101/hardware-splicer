"""The drawings in BUILD.md, to scale from layout.py. python3 drawings.py   (needs matplotlib; writes into pictures/)"""
import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import Circle, FancyBboxPatch, Rectangle

import layout as L

plt.rcParams.update({"font.family": "DejaVu Sans", "font.size": 11})
INK, GR, RED, BLACK, WHITE, GREEN = "#20242a", "#6a717b", "#c4201d", "#20242a", "#8d95a0", "#2c8a4b"
KEEPL, KEEPR, WASTE, END = "#cfdcec", "#cfe3d4", "#f1f2f4", "#e9c48e"
U, EDGE = L.U, (L.BODY["w"] - 22.5 * L.U) / 2
TOP, FRONT = 13.0, 8.5


def fig(w, h, title, sub=""):
    f = plt.figure(figsize=(w, h), dpi=120)
    f.patch.set_facecolor("white")
    f.text(.03, 1 - .28 / h, title, fontsize=16, weight="bold", color=INK, va="top")
    f.text(.03, 1 - .66 / h, sub, fontsize=11, color=GR, va="top")
    return f


def ax(f, r, x, y):
    a = f.add_axes(r)
    a.axis("off")
    a.set_xlim(*x)
    a.set_ylim(*y)
    a.set_aspect("equal")
    return a


def box(a, x, y, w, h, c, **k):
    a.add_patch(Rectangle((x, y), w, h, **{"fc": c, "ec": "#111", "lw": .8, **k}))


def comp(a, x, y, w, h, t, c="#eef0f2", fs=10, tc=INK, **k):
    a.add_patch(FancyBboxPatch((x, y), w, h, boxstyle="round,pad=0,rounding_size=1.5", fc=c, ec="#333", lw=1, zorder=5))
    a.text(x + w / 2, y + h / 2, t, ha="center", va="center", fontsize=fs, color=tc, zorder=6, **k)


def note(a, p, q, t, ha="left", **k):
    a.annotate(t, p, q, ha=ha, va="center", color=INK, arrowprops=dict(arrowstyle="-", color="#888", lw=.9), zorder=9, **k)


def dim(a, p, q, t, fs=9.5):
    a.annotate("", p, q, arrowprops=dict(arrowstyle="<->", lw=.9, color=INK))
    a.text((p[0] + q[0]) / 2, (p[1] + q[1]) / 2, t, ha="center", va="center", fontsize=fs, color=INK, bbox=dict(fc="white", ec="none", pad=1.2), rotation=90 if p[0] == q[0] else 0)


def save(f, n):
    f.savefig(f"pictures/{n}.png")
    plt.close(f)
    print(n)


REST = [("", x, y, 1) for y, xs in ((0, (15.25, 16.25, 17.25)), (1.25, (15.25, 16.25, 17.25, 18.5, 19.5, 20.5, 21.5)), (2.25, (15.25, 16.25, 17.25, 18.5, 19.5, 20.5)), (3.25, (18.5, 19.5, 20.5)), (4.25, (16.25, 18.5, 19.5, 20.5)), (5.25, (15.25, 16.25, 17.25, 20.5))) for x in xs]


def board(a, oy, side):
    y0, y1 = oy - 6.25 * U - FRONT, oy + TOP
    kept = {k[0] for k in L.keep(side)}
    box(a, -EDGE, y0, L.BODY["w"], y1 - y0, WASTE, lw=1)
    lo, hi = (-EDGE, L.LEFT_CUT * U) if side == "left" else (L.RIGHT_CUT * U, L.RIGHT_END * U)
    box(a, lo, y0, hi - lo, y1 - y0, KEEPL if side == "left" else KEEPR, lw=0)
    ends = [(L.BODY["w"] - EDGE - 30, 30)] if side == "left" else [(-EDGE, 30), (L.BODY["w"] - EDGE - 30, 30)]
    for x, w in ends:
        box(a, x, y0, w, y1 - y0, END, lw=1)
    for name, x, y, w in [*L.KEYS, *REST]:
        on = name in kept
        box(a, x * U + 1, oy - (y + 1) * U + 1, w * U - 2, U - 2, "#3c434d" if on else "none", ec="#3c434d" if on else "#b4bac2", lw=.7)
        if name:
            t = {"Backspace": "Bksp", "LShift": "Shift", "RShift": "Shift", "LCtrl": "Ctrl", "RCtrl": "Ctrl", "LAlt": "Alt", "RAlt": "Alt", "LWin": "Win", "RWin": "Win", "Menu": "Fn"}.get(name, name)
            a.text((x + w / 2) * U, oy - (y + .5) * U, t, ha="center", va="center", fontsize=6.6, color="white" if on else "#9aa1aa")
    c = 6.875 * U
    a.add_patch(Circle((c, oy - 5.75 * U), 2.6, fc="white", ec=RED, lw=1.6, zorder=8))
    for cut in ([L.LEFT_CUT] if side == "left" else [L.RIGHT_CUT, L.RIGHT_END]):
        a.plot([cut * U] * 2, [y0 - 7, y1 + 7], c=RED, lw=2, zorder=7)
    return y0, y1


# 1 where to cut
f = fig(14, 9.9, "Two keyboards, three cuts", "Dark keys stay. Sand-coloured: the finished ends of the plastic case, cut from the waste and used again. Red ring: the middle of the Space switch.")
a = ax(f, [.02, .02, .96, .87], (-14, 452), (-332, 36))
y0, y1 = board(a, 0, "left")
a.text(-EDGE, y1 + 6, "L: keep the left part", fontsize=13, weight="bold", color=INK)
a.text(L.LEFT_CUT * U + 3, y0 - 10, "11.0 mm RIGHT of the ring", color=RED, fontsize=10.5, weight="bold")
note(a, (L.BODY["w"] - EDGE - 15, y0 + 4), (300, y0 - 14), "right-hand end, 30 mm: closes the left half")
y0, y1 = board(a, -178, "right")
a.text(-EDGE, y1 + 6, "R: keep the middle part", fontsize=13, weight="bold", color=INK)
a.text(L.RIGHT_CUT * U - 3, y0 - 10, "11.0 mm LEFT of the ring", color=RED, fontsize=10.5, weight="bold", ha="right")
a.text(L.RIGHT_END * U + 3, y0 - 10, "in the gap behind Enter", color=RED, fontsize=10.5, weight="bold")
save(f, "cut")

# 2 the finder
f = fig(13, 6.0, "How the finder reads a board nobody has a drawing of", "Every key joins two tracks through a diode. Which track goes to which pin does not matter: the program finds out.")
a = ax(f, [.02, .02, .55, .84], (0, 96), (0, 66))
box(a, 2, 6, 60, 54, "#dcebdf", ec=GREEN)
for i, y in enumerate((50, 34, 18)):
    a.plot([6, 58], [y, y], c="#7fb08c", lw=3)
for i, x in enumerate((14, 32, 50)):
    a.plot([x, x], [10, 56], c="#a9c9b1", lw=3)
for (x, y), n in zip(((14, 50), (32, 50), (50, 50), (14, 34), (32, 34), (50, 34), (14, 18), (32, 18), (50, 18)), ("Esc", "F1", "F2", "Q", "W", "E", "A", "S", "D")):
    box(a, x + 1.5, y - 6.5, 8, 5, "#3c434d", zorder=6)
    a.text(x + 5.5, y - 4, n, ha="center", va="center", fontsize=8, color="white", zorder=7)
comp(a, 72, 12, 20, 44, "Pro\nMicro", "#1f6fb2", 11, "white")
for (x, y), py, c in (((15.6, 50), 52, "#d9701a"), ((14, 42), 48, "#7a4bb0"), ((50, 18), 20, "#d9701a"), ((50, 26), 24, "#7a4bb0")):
    a.add_patch(Circle((x, y), 1.1, fc=c, ec="none", zorder=8))
    a.plot([x, x + 3, 66, 72], [y, y + 5 if y > 30 else y - 4, py, py], c=c, lw=2, zorder=7)
a.text(32, 2, "six keys far apart, two thin wires each", ha="center", fontsize=10.5, color=INK)
b = ax(f, [.58, .06, .40, .76], (0, 70), (0, 74))
box(b, 0, 0, 70, 72, "#1b1f26")
for i, (t, c) in enumerate((("> right", "#9fd0ff"), ("press 7", "white"), ("  pins 4 and 9", "#9be3ae"), ("press 8", "white"), ("  pins 4 and 14", "#9be3ae"), ("press 9", "white"), ("> skip", "#9fd0ff"), ("...", "white"), ("not found: 9 0 -", "#ffd08a"), ("free pins: 5 6 A2", "#ffd08a"), ("add a wire, then: go", "white"), ("...", "white"), ("READY", "#9be3ae"))):
    b.text(3, 67.5 - 5.3 * i, t, family="DejaVu Sans Mono", fontsize=11, color=c, va="center")
b.text(35, -4.5, "the talk, shortened", ha="center", fontsize=10, color=GR)
b.set_ylim(-7, 74)
save(f, "finder")

# 3 the joining cable
f = fig(13, 5.3, "The joining cable: the keyboard's own", "Four copper wires. The white one changes from TX to RX. USB goes into the left half only.")
a = ax(f, [.02, .02, .96, .83], (0, 140), (0, 48))
comp(a, 6, 6, 28, 36, "LEFT\nPro Micro", "#1f6fb2", 12, "white", weight="bold")
comp(a, 106, 6, 28, 36, "RIGHT\nPro Micro", "#2c7a58", 12, "white", weight="bold")
for y, l, r, c, t in ((36, "VCC", "VCC", RED, "red: 5 V"), (28, "GND", "GND", BLACK, "black: ground"), (20, "RX (0)", "TX (1)", WHITE, "white: what the right half types")):
    a.plot([34, 106], [y, y], c=c, lw=5, zorder=2)
    a.text(32.6, y, l, ha="right", va="center", color="white", fontsize=9.5, zorder=8)
    a.text(107.4, y, r, va="center", color="white", fontsize=9.5, zorder=8)
    a.text(70, y + 2.6, t, ha="center", fontsize=10.5, color=INK)
a.plot([42, 98], [12, 12], c=GREEN, lw=5)
a.text(70, 14.6, "green: cut short, sleeve over both ends", ha="center", fontsize=10.5, color=INK)
a.plot([0, 6], [24, 24], c="#555", lw=8)
a.text(0, 44.5, "USB to the computer", fontsize=10, color=INK)
a.plot([1.5, 1.5], [26, 43], c="#888", lw=.9)
a.text(120, 2.2, "never a USB plug here while the cable is on", ha="center", fontsize=10, color=RED)
save(f, "cable")

# 4 the ends
f = fig(14, 7.2, "A finished end from the waste", "From outside the case is the same from end to end, so its own last 30 mm can close the sawn side. Drawn for the left half.")
a = ax(f, [.02, .45, .96, .40], (-12, 182), (-9, 47))
w = L.LEFT_CUT * U + EDGE
box(a, 0, 0, w - 30, 3, "#5b626c")
box(a, 0, 0, 3, 17, "#5b626c")
box(a, w - 30, 0, 30, 3, END)
box(a, w - 3, 0, 3, 17, END)
box(a, 0, 17, w, 1.5, "#aeb6bf")
box(a, 6, 10, w - 10, 1.6, "#2c8a4b")
for x in range(8, 140, 19):
    box(a, x + 2, 11.6, 14, 10, "#8d95a0", lw=.5)
    box(a, x, 24, 18, 8, "#3c434d", lw=.5)
box(a, w - 30 - 20, 3, 40, 1.4, RED, lw=.5)
for x in (14, w - 14):
    box(a, x - 5, -2.4, 10, 2.4, "#222")
box(a, 60, 4.4, 33, 4.6, "#1f6fb2")
note(a, (76, 6), (18, -7), "Pro Micro under the board, on tape")
note(a, (w - 32, 3.7), (w - 62, -7), "metal strip, glued inside across the joint")
note(a, (w - 1.5, 9), (w + 6, 9), "the donor's own\nend wall")
note(a, (w - 14, -1.2), (w + 6, -4), "and its rubber foot")
note(a, (w - .5, 17.8), (w + 6, 20), "metal plate, sawn\nand filed flush")
dim(a, (w - 30, 38), (w, 38), "30")
dim(a, (0, 38), (w - 30, 38), "own case")
b = ax(f, [.02, .02, .96, .38], (-12, 182), (-4, 50))
b.text(-10, 46, "From below, before the glue", fontsize=12.5, weight="bold", color=INK)
for x, wd, c, t in ((0, 58, "#5b626c", "left half, its own case"), (66, 15, END, "")):
    box(b, x, 0, wd, 40, c)
b.text(29, 20, "left half,\nits own case", ha="center", va="center", color="white")
b.text(73.5, 20, "30 mm", ha="center", va="center", rotation=90, fontsize=10)
for x, y in ((6, 4), (6, 33), (72, 4), (72, 33)):
    box(b, x, y, 6, 3, "#222")
b.annotate("", (59, 20), (65.5, 20), arrowprops=dict(arrowstyle="->", lw=1.8, color=RED))
for i, t in enumerate(("1  file until the joint is closed", "2  roughen both inside faces", "3  two metal strips, 15 x 40 mm, and epoxy inside", "4  a day under a weight, on glass", "5  scrape flush, sand with 400, black trim restorer")):
    b.text(92, 38 - 8.4 * i, t, fontsize=11, va="center", color=INK)
save(f, "ends")
