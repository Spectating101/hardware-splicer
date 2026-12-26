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


def _arc_points(start: tuple[float, float], mid: tuple[float, float], end: tuple[float, float], steps: int = 12):
    """Points along the circle through start, mid and end (KiCad arcs), from start to end through mid."""
    (x1, y1), (x2, y2), (x3, y3) = start, mid, end
    d = 2 * (x1 * (y2 - y3) + x2 * (y3 - y1) + x3 * (y1 - y2))
    if abs(d) < 1e-9:
        return [start, end]
    ux = ((x1**2 + y1**2) * (y2 - y3) + (x2**2 + y2**2) * (y3 - y1) + (x3**2 + y3**2) * (y1 - y2)) / d
    uy = ((x1**2 + y1**2) * (x3 - x2) + (x2**2 + y2**2) * (x1 - x3) + (x3**2 + y3**2) * (x2 - x1)) / d
    r = math.hypot(x1 - ux, y1 - uy)
    a1, a2, a3 = (math.atan2(p[1] - uy, p[0] - ux) for p in (start, mid, end))

    def ccw(a: float, b: float) -> float:
        return (b - a) % (2 * math.pi)

    sweep = ccw(a1, a3)
    if ccw(a1, a2) > sweep:  # mid lies on the other way round
        sweep -= 2 * math.pi
    return [(ux + r * math.cos(a1 + sweep * i / steps), uy + r * math.sin(a1 + sweep * i / steps)) for i in range(steps + 1)]


def _room(fp: list[Any], at: tuple[float, float], turned: float) -> list[float] | None:
    """The rectangle a part takes on the board, [x0, y0, x1, y1]: from the outline of its body, else from the room it asks for."""
    for ends in (".Fab", ".CrtYd"):
        spots: list[tuple[float, float]] = []
        for g in [x for kind in ("fp_line", "fp_rect", "fp_arc") for x in _kids(fp, kind)]:
            if str(_layer(g) or "").endswith(ends):
                spots += [p for p in (_xy(_one(g, "start")), _xy(_one(g, "mid")), _xy(_one(g, "end"))) if p]
        for g in _kids(fp, "fp_circle"):
            c, e = _xy(_one(g, "center")), _xy(_one(g, "end"))
            if str(_layer(g) or "").endswith(ends) and c and e:
                r = math.dist(c, e)
                spots += [(c[0] - r, c[1] - r), (c[0] + r, c[1] + r)]
        for g in _kids(fp, "fp_poly"):
            if str(_layer(g) or "").endswith(ends) and (pts := _one(g, "pts")):
                spots += [p for x in _kids(pts, "xy") if (p := _xy(x))]
        if len(spots) > 1:
            c, s = math.cos(math.radians(turned)), math.sin(math.radians(turned))
            turned_ = [(at[0] + x * c + y * s, at[1] - x * s + y * c) for x, y in spots]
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
            out.append({"name": f"{named[1]}/{named[2]}", **how})
    return out


def _edges(root: list[Any]) -> list[list[tuple[float, float]]]:
    """The board's edge and its cut-outs as lines of points, in the order they are written; what belongs together shares an end."""
    out: list[list[tuple[float, float]]] = []
    for kind in ("gr_line", "gr_rect", "gr_arc", "gr_poly", "gr_circle", "gr_curve"):
        for g in _kids(root, kind):
            if _layer(g) != "Edge.Cuts":
                continue
            a, m, b, c = (_xy(_one(g, k)) for k in ("start", "mid", "end", "center"))
            if kind in ("gr_poly", "gr_curve"):
                spots = [_xy(p) for p in _kids(_one(g, "pts") or ["pts"], "xy")]
                line = [*spots, spots[0]] if kind == "gr_poly" and spots else spots
            elif kind == "gr_circle":
                r = math.dist(c, b) if c and b else 0
                line = [(c[0] + r * math.cos(math.pi * i / 16), c[1] + r * math.sin(math.pi * i / 16)) for i in range(33)] if r else []
            elif not a or not b:
                line = []
            elif kind == "gr_rect":
                line = [a, (b[0], a[1]), b, (a[0], b[1]), a]
            else:
                line = _arc_points(a, m, b) if kind == "gr_arc" and m else [a, b]
            if len(line) > 1:
                out.append([(round(x, 4), round(y, 4)) for x, y in line])
    return out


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
    for fp in _kids(root, "footprint"):
        at = _one(fp, "at")
        ref = next((p[2] for p in _kids(fp, "property") if len(p) >= 3 and p[1] == "Reference"), None)
        if ref is None:  # KiCad 6/7 files keep the reference in fp_text
            ref = next((t[2] for t in _kids(fp, "fp_text") if len(t) >= 3 and t[1] == "reference"), None)
        if at and ref:
            turned = float(at[3]) if len(at) > 3 else 0.0
            parts.append({"ref": ref, "at": [float(at[1]), float(at[2])], "rotation": turned, "box": _room(fp, (float(at[1]), float(at[2])), turned),
                          "shapes": _shapes(fp), "layer": _layer(fp), "footprint": fp[1] if len(fp) > 1 and isinstance(fp[1], str) else None})

    return {"schema": "hardware_splicer.board_geometry.v1", "units": "mm", "frame": "KiCad (y down)",
            "bbox": bbox, "edges": edges, "tracks": tracks, "vias": vias, "pours": pours, "parts": parts,
            "counts": {"tracks": len(tracks), "vias": len(vias), "pours": len(pours), "parts": len(parts)}}
