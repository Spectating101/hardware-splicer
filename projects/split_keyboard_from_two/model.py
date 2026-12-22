"""The two halves as they would come off the saw, with covers on the cut edges, in millimetres. Needs CadQuery.

Outside size from a shop listing, key positions from the standard layout. Inside heights, the plate's thickness and the shell's shape
are estimates from photos until a real CK350 is measured.
"""
import math
import sys

import cadquery as cq

import layout as L

U = L.U
EDGE = (L.BODY["w"] - 22.5 * U) / 2       # shell beside the keys
TOP, FRONT = 13.0, 8.5                     # shell behind the top row and in front of the space bar, from the photo
DEEP = 6.25 * U + TOP + FRONT
SHELL, PLATE, COVER = 17.0, 1.5, 2.0
CAP = {0: (10.4, 0), 1.25: (10.4, 0), 2.25: (8.6, 1), 3.25: (7.8, 2), 4.25: (8.0, 3), 5.25: (8.4, 3)}   # height of a cap by row
LEGEND = {"Backspace": "Bksp", "LShift": "Shift", "RShift": "Shift", "LCtrl": "Ctrl", "RCtrl": "Ctrl", "LAlt": "Alt", "RAlt": "Alt", "LWin": "Win", "RWin": "Win", "Menu": "Fn", "Space": ""}
SMALL = {("left", "Space"): (6.25, 1.25), ("right", "Space"): (6.42, 1.0)}  # the long bar is cut away: each thumb gets a spare cap on the bar's own switch


def cap(w, h):
    a, b = w * U - 0.9, U - 0.9
    body = cq.Workplane("XY").rect(a, b).workplane(offset=h).center(0, 1.0).rect(a - 5.6, b - 5.0).loft(combine=True)
    body = body.edges("not(#Z)").edges("not(|X or |Y)").fillet(1.6)
    if w < 2.4:
        r = 34.0
        dish = cq.Workplane("XZ").center(0, h + r - 0.9).circle(r).extrude(30, both=True).translate((0, 0, 0))
        body = body.cut(dish)
    return body.edges(">Z").fillet(0.35) if w >= 2.4 else body


def half(side):
    x0 = -EDGE if side == "left" else L.RIGHT_CUT * U
    x1 = L.LEFT_CUT * U if side == "left" else L.RIGHT_END * U
    y1, y0 = TOP, -(6.25 * U) - FRONT
    mid = ((x0 + x1) / 2, (y0 + y1) / 2)
    parts = {}
    shell = cq.Workplane("XY").box(x1 - x0, DEEP, SHELL, centered=(True, True, False)).translate((*mid, 0))
    if side == "left":
        shell = shell.edges("|Z and <X").fillet(4)
    shell = shell.faces("<Y").edges(">Z").chamfer(5.0, 3.0)
    parts["plastic_shell"] = shell
    plate = cq.Workplane("XY").box(x1 - x0 - (2 if side == "left" else 0), DEEP - 7, PLATE, centered=(True, True, False)).translate((mid[0] + (1 if side == "left" else 0), mid[1] + 1.5, SHELL))
    if side == "left":
        plate = plate.edges("|Z and <X").fillet(3)
    keys = L.keep(side)
    holes = cq.Workplane("XY").workplane(offset=SHELL - 1).pushPoints([((x + w / 2) * U, -(y + .5) * U) for _, x, y, w in keys]).rect(L.SWITCH, L.SWITCH).extrude(PLATE + 2)
    parts["metal_plate"] = plate.cut(holes)
    for n, cut in enumerate([x1] if side == "left" else [x0 - COVER, x1]):
        parts[f"plastic_cover_{n}"] = cq.Workplane("XY").box(COVER, DEEP, SHELL + PLATE, centered=(False, True, False)).translate((cut, mid[1], 0)).edges("|X").fillet(1.2)
    for name, x, y, w in keys:
        h, _ = CAP[y]
        x, w = SMALL.get((side, name), (x, w))
        cx, cy, z = (x + w / 2) * U, -(y + .5) * U, SHELL + PLATE
        tag = "".join(c if c.isalnum() else f"u{ord(c):x}" for c in name)
        parts[f"switch_{tag}"] = cq.Workplane("XY").box(13.8, 13.8, 5.2, centered=(True, True, False)).translate((cx, cy, z - 0.2))
        accent = name in ("Esc", "Enter", "Space")
        parts[f"plastic_{'accent' if accent else 'key'}_{tag}"] = cap(w, h).translate((cx, cy, z + 5.2))
        text = LEGEND.get(name, name)
        if text:
            size = 5.2 if len(text) == 1 else 3.1
            t = cq.Workplane("XY").text(text, size, 0.35, font="DejaVu Sans", kind="regular", halign="center", valign="center")
            parts[f"ink_{tag}"] = t.translate((cx, cy + 2.0, z + 5.2 + h - (0.95 if w < 2.4 else 0.05)))
    # the handset socket sits in the back wall, near the cut edge
    sx = x1 - 22 if side == "left" else x0 + 22
    parts["metal_socket"] = cq.Workplane("XY").box(12, 3, 9, centered=(True, True, False)).translate((sx, y1 + 0.9, 4))
    return parts, (sx, y1 + 2.4, 8.5)


PAINT = {"plastic_shell": (.035, .037, .042), "metal_plate": (.105, .110, .120), "plastic_cover": (.035, .037, .042), "switch": (.05, .05, .055), "plastic_key": (.060, .063, .070),
         "plastic_accent": (.80, .24, .07), "ink": (.82, .83, .85), "metal_socket": (.30, .30, .31), "plastic_cable": (.03, .03, .033)}


def paint(name):
    return cq.Color(*next(v for k, v in PAINT.items() if name.startswith(k)))


def main(out):
    asm, ends = cq.Assembly(name="split_keyboard"), {}
    turn = {"left": (-(L.LEFT_CUT * U + 34), 7.0), "right": (-(L.RIGHT_CUT * U) + 34, -7.0)}
    for side in ("left", "right"):
        parts, port = half(side)
        dx, deg = turn[side]
        loc = cq.Location(cq.Vector(0, 0, 0), cq.Vector(0, 0, 1), deg) * cq.Location(cq.Vector(dx, 0, 0))
        for name, solid in parts.items():
            asm.add(solid, name=f"{name}_{side}", loc=loc, color=paint(name))
        p = cq.Vertex.makeVertex(*port).moved(loc)
        ends[side] = p.toTuple()
    a, b = ends["left"], ends["right"]
    n, r = 26, 4.2                                       # a coiled handset cord, drawn loosely between the sockets
    top = max(a[1], b[1]) + 26
    pts = [a, (a[0] + 2, a[1] + 12, a[2]), (a[0] + 10, top, 7)]
    x0, x1 = a[0] + 16, b[0] - 16
    for i in range(n * 8 + 1):
        t, ang = i / (n * 8), i * math.pi / 4
        pts.append((x0 + (x1 - x0) * t, top + r * math.cos(ang), 6.2 + r * math.sin(ang)))
    pts += [(b[0] - 10, top, 7), (b[0] - 2, b[1] + 12, b[2]), b]
    path = cq.Workplane("XY").spline([cq.Vector(*p) for p in pts])
    cord = cq.Workplane(cq.Plane(origin=a, xDir=(1, 0, 0), normal=(0.15, 1, 0))).circle(1.3).sweep(path, isFrenet=True)
    asm.add(cord, name="plastic_cable", color=paint("plastic_cable"))
    asm.export(out)
    print("written", out, len(asm.children), "parts")


if __name__ == "__main__":
    main(sys.argv[1])
