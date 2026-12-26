"""Geometry of a routed KiCad board, read straight from its .kicad_pcb: outline, tracks, vias, filled pours, parts.

Used by the workbench to draw a board being built (parts placed, copper routed) from what the file holds. Nothing is
inferred: a board with no tracks returns no tracks. Coordinates are millimetres in KiCad's frame (y grows downward),
with the board outline's bounding box given so a viewer can centre it.
"""
from __future__ import annotations

import math
import re
from pathlib import Path
from typing import Any

_TOKEN = re.compile(r'\(|\)|"(?:[^"\\]|\\.)*"|[^\s()"]+')


def parse_sexp(text: str) -> list[Any]:
    """KiCad s-expression text to nested lists; quoted strings lose their quotes, everything else stays a string."""
    stack: list[list[Any]] = [[]]
    for tok in _TOKEN.findall(text):
        if tok == "(":
            stack.append([])
        elif tok == ")":
            done = stack.pop()
            stack[-1].append(done)
        elif tok.startswith('"'):
            stack[-1].append(tok[1:-1].replace('\\"', '"').replace("\\\\", "\\"))
        else:
            stack[-1].append(tok)
    return stack[0][0] if stack[0] else []


def _kids(node: list[Any], name: str) -> list[list[Any]]:
    return [c for c in node[1:] if isinstance(c, list) and c and c[0] == name]


def _one(node: list[Any], name: str) -> list[Any] | None:
    found = _kids(node, name)
    return found[0] if found else None


def _xy(node: list[Any] | None) -> tuple[float, float] | None:
    return (float(node[1]), float(node[2])) if node and len(node) >= 3 else None


def _layer(node: list[Any]) -> str | None:
    lay = _one(node, "layer")
    return lay[1] if lay and len(lay) > 1 else None


def _net_name(node: list[Any], names: dict[str, str]) -> str | None:
    net = _one(node, "net")
    if not net or len(net) < 2:
        return None
    # KiCad 9 writes (net 3 "/NAME") or (net 3); KiCad 10 may write (net "/NAME").
    if len(net) >= 3:
        return net[2]
    return names.get(net[1], net[1])


FINE = 0.02  # mm: how far a straight piece may leave the curve that it stands for


def _round(middle: tuple[float, float], start: tuple[float, float], sweep: float, least: int = 12) -> list[tuple[float, float]]:
    """Points from ``start`` round ``middle``, ``sweep`` radians far; more than none is clockwise on the board, whose y goes down."""
    r, begin = math.dist(middle, start), math.atan2(start[1] - middle[1], start[0] - middle[0])
    steps = max(least, math.ceil(abs(sweep) / (2 * math.acos(max(0.0, 1 - FINE / r))))) if r else 1
    return [(middle[0] + r * math.cos(begin + sweep * i / steps), middle[1] + r * math.sin(begin + sweep * i / steps)) for i in range(steps + 1)]


def _arc_points(start: tuple[float, float], mid: tuple[float, float], end: tuple[float, float]) -> list[tuple[float, float]]:
    """Points along the circle through start, mid and end (KiCad arcs), from start to end through mid."""
    (x1, y1), (x2, y2), (x3, y3) = start, mid, end
    d = 2 * (x1 * (y2 - y3) + x2 * (y3 - y1) + x3 * (y1 - y2))
    if abs(d) < 1e-9:
        return [start, end]
    ux = ((x1**2 + y1**2) * (y2 - y3) + (x2**2 + y2**2) * (y3 - y1) + (x3**2 + y3**2) * (y1 - y2)) / d
    uy = ((x1**2 + y1**2) * (x3 - x2) + (x2**2 + y2**2) * (x1 - x3) + (x3**2 + y3**2) * (x2 - x1)) / d
    a1, a2, a3 = (math.atan2(p[1] - uy, p[0] - ux) for p in (start, mid, end))

    def ccw(a: float, b: float) -> float:
        return (b - a) % (2 * math.pi)

    sweep = ccw(a1, a3)
    if ccw(a1, a2) > sweep:  # mid lies on the other way round
        sweep -= 2 * math.pi
    return _round((ux, uy), start, sweep)


def _bent(p: list[tuple[float, float]]) -> list[tuple[float, float]]:
    """Points along a Bezier curve, which its four points only pull at."""
    strays = max(math.hypot(*(p[i][k] - 2 * p[i + 1][k] + p[i + 2][k] for k in (0, 1))) for i in (0, 1))
    steps = max(8, math.ceil(math.sqrt(0.75 * strays / FINE)))
    return [tuple(sum(w * q[k] for w, q in zip(((1 - t) ** 3, 3 * t * (1 - t) ** 2, 3 * t * t * (1 - t), t**3), p)) for k in (0, 1)) for t in (i / steps for i in range(steps + 1))]


def _drawn(g: list[Any]) -> list[tuple[float, float]]:
    """The points along one thing drawn on the board (``gr_``) or in a part (``fp_``); none for what is no line, such as a text."""
    kind = str(g[0])[3:]
    a, m, b, c = (_xy(_one(g, k)) for k in ("start", "mid", "end", "center"))
    if kind in ("poly", "curve"):
        spots: list[tuple[float, float]] = []
        for p in _one(g, "pts") or []:
            if isinstance(p, list) and p[:1] == ["xy"]:
                spots.append(_xy(p))
            elif isinstance(p, list) and p[:1] == ["arc"]:
                spots += _arc_points(*(_xy(_one(p, k)) for k in ("start", "mid", "end")))
        return _bent(spots) if kind == "curve" and len(spots) == 4 else [*spots, spots[0]] if kind == "poly" and spots else spots
    if kind == "circle":
        return _round(c, b, 2 * math.pi, 32) if c and b and c != b else []
    if kind not in ("line", "rect", "arc") or not a or not b:
        return []
    if kind == "rect":
        return [a, (b[0], a[1]), b, (a[0], b[1]), a]
    if kind == "arc" and m:
        return _arc_points(a, m, b)
    if kind == "arc" and (turn := _one(g, "angle")):  # KiCad 5 and older: "start" is the middle, "end" is where it begins
        return _round(a, b, math.radians(float(turn[1])))
    return [a, b]


def _turned(spots: list[tuple[float, float]], at: tuple[float, float], turned: float) -> list[tuple[float, float]]:
    """Points of a part where they lie on the board."""
    c, s = math.cos(math.radians(turned)), math.sin(math.radians(turned))
    return [(at[0] + x * c + y * s, at[1] - x * s + y * c) for x, y in spots]


def _room(fp: list[Any], at: tuple[float, float], turned: float) -> list[float] | None:
    """The rectangle a part takes on the board, [x0, y0, x1, y1]: from the outline of its body, else from the room it asks for."""
    for ends in (".Fab", ".CrtYd"):
        spots: list[tuple[float, float]] = []
        for g in [x for kind in ("fp_line", "fp_rect", "fp_arc", "fp_poly", "fp_curve") for x in _kids(fp, kind)]:
            if str(_layer(g) or "").endswith(ends):
                spots += _drawn(g)
        for g in _kids(fp, "fp_circle"):
            c, e = _xy(_one(g, "center")), _xy(_one(g, "end"))
            if str(_layer(g) or "").endswith(ends) and c and e:
                r = math.dist(c, e)
                spots += [(c[0] - r, c[1] - r), (c[0] + r, c[1] + r)]
        if len(spots) > 1:
            turned_ = _turned(spots, at, turned)
            return [round(v, 3) for v in (min(p[0] for p in turned_), min(p[1] for p in turned_), max(p[0] for p in turned_), max(p[1] for p in turned_))]
    return None


_SHAPE = re.compile(r"\$\{(?:KICAD\d+_3DMODEL_DIR|KISYS3DMOD)\}/([A-Za-z0-9_.+-]+)\.3dshapes/([A-Za-z0-9_.,+()\- ]+)\.(?:step|stp|wrl)$", re.I)


def _shapes(fp: list[Any]) -> list[dict[str, Any]]:
    """The published shapes a part names, each with how it is moved and turned on its footprint; its own files are not looked for."""
    out = []
    for m in _kids(fp, "model"):
        named = _SHAPE.match(str(m[1])) if len(m) > 1 else None
        if named and not _one(m, "hide") and "hide" not in m:
            how = {k: [float(v) for v in (_one(_one(m, k) or [k], "xyz") or ["xyz", *([1, 1, 1] if k == "scale" else [0, 0, 0])])[1:4]] for k in ("offset", "scale", "rotate")}
            if (inches := _one(m, "at")) and not _one(m, "offset"):  # so KiCad 5 and older write it
                how["offset"] = [float(v) * 25.4 for v in _one(inches, "xyz")[1:4]]
            out.append({"name": f"{named[1]}/{named[2]}", **how})
    return out


def _parts(root: list[Any]) -> list[list[Any]]:
    """The parts of a board; KiCad 5 and older call each a module."""
    return _kids(root, "footprint") + _kids(root, "module")


def _edges(root: list[Any]) -> list[list[tuple[float, float]]]:
    """The board's edge and its cut-outs as lines of points, in the order they are written, then those that a part brings with it; what belongs together shares an end."""
    out = [_drawn(g) for g in root[1:] if isinstance(g, list) and g and str(g[0]).startswith("gr_") and _layer(g) == "Edge.Cuts"]
    for fp in _parts(root):
        lines = [_drawn(g) for g in fp[1:] if isinstance(g, list) and g and str(g[0]).startswith("fp_") and _layer(g) == "Edge.Cuts"]
        if lines and (at := _one(fp, "at")):
            out += [_turned(line, _xy(at), float(at[3]) if len(at) > 3 else 0.0) for line in lines]
    return [[(round(x, 4), round(y, 4)) for x, y in line] for line in out if len(line) > 1]


def read_board(pcb_path: Path) -> dict[str, Any]:
    root = parse_sexp(Path(pcb_path).read_text(encoding="utf-8", errors="replace"))
    names = {n[1]: n[2] for n in _kids(root, "net") if len(n) >= 3}

    edges = _edges(root)
    outline = [p for e in edges for p in e]
    if not outline:
        raise ValueError(f"{pcb_path} has no Edge.Cuts outline")
    xs, ys = [p[0] for p in outline], [p[1] for p in outline]
    bbox = {"x": min(xs), "y": min(ys), "w": max(xs) - min(xs), "h": max(ys) - min(ys)}

    tracks = []
    for s in _kids(root, "segment"):
        a, b, w = _xy(_one(s, "start")), _xy(_one(s, "end")), _one(s, "width")
        if a and b and w:
            tracks.append({"layer": _layer(s), "net": _net_name(s, names), "width": float(w[1]), "points": [a, b]})
    for s in _kids(root, "arc"):
        a, m, b, w = _xy(_one(s, "start")), _xy(_one(s, "mid")), _xy(_one(s, "end")), _one(s, "width")
        if a and m and b and w:
            tracks.append({"layer": _layer(s), "net": _net_name(s, names), "width": float(w[1]),
                           "points": [list(p) for p in _arc_points(a, m, b)]})

    vias = []
    for v in _kids(root, "via"):
        at, size, drill = _xy(_one(v, "at")), _one(v, "size"), _one(v, "drill")
        if at and size:
            vias.append({"at": at, "size": float(size[1]), "drill": float(drill[1]) if drill else None,
                         "net": _net_name(v, names)})

    pours = []
    for z in _kids(root, "zone"):
        net = _one(z, "net_name")
        for fp in _kids(z, "filled_polygon"):
            pts = _one(fp, "pts")
            poly = [_xy(p) for p in _kids(pts, "xy")] if pts else []
            if len(poly) >= 3:
                pours.append({"layer": _layer(fp), "net": net[1] if net and len(net) > 1 else None, "points": poly})

    parts = []
    for fp in _parts(root):
        at = _one(fp, "at")
        ref = next((p[2] for p in _kids(fp, "property") if len(p) >= 3 and p[1] == "Reference"), None)
        if ref is None:  # KiCad 6/7 files keep the reference in fp_text
            ref = next((t[2] for t in _kids(fp, "fp_text") if len(t) >= 3 and t[1] == "reference"), None)
        if at and ref:
            turned = float(at[3]) if len(at) > 3 else 0.0
            parts.append({"ref": ref, "at": [float(at[1]), float(at[2])], "rotation": turned, "box": _room(fp, (float(at[1]), float(at[2])), turned),
                          "shapes": _shapes(fp), "layer": _layer(fp), "footprint": fp[1] if len(fp) > 1 and isinstance(fp[1], str) else None})

    thick = _one(_one(root, "general") or [], "thickness")
    return {"schema": "hardware_splicer.board_geometry.v1", "units": "mm", "frame": "KiCad (y down)",
            "bbox": bbox, "thickness": float(thick[1]) if thick else None, "edges": edges, "tracks": tracks, "vias": vias, "pours": pours, "parts": parts,
            "counts": {"tracks": len(tracks), "vias": len(vias), "pours": len(pours), "parts": len(parts)}}
