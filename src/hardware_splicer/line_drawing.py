"""A design's 3D model as a drawing: ink lines, heavy round each body and thin along its edges, over pale fills in the body's own colour.

A picture that tries to look like a photograph shows surfaces nobody knows: a stand-in then looks like a toy. A drawing shows what the model does know, which
is where each thing stands, how large it is and what lies in front of what. The 3D view of the app draws by the same rules (``bench/ink.js``).

    python -m hardware_splicer.line_drawing model.glb out.png [--size 1200x800] [--from -0.5,-1,0.62]

Numpy only. ``buffers`` says for every pixel which body is seen there, how far it is and which way it faces; ``inked`` draws from that.
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path
from typing import Any

import numpy as np

PAPER = (251, 251, 250)
INK = np.array([27, 31, 38], float)
FINE = 3  # the drawing is made this many times larger and then reduced
LINES = {"round": 2.6, "between": 1.7, "over": 1.5, "crease": 0.85}  # widths in pixels of a finished picture 1200 wide
EYE = (-0.5, -1.0, 0.62)  # from where the 3D view first looks
CREASE = 0.85  # two faces that meet at more than about 32 degrees


def buffers(corners: np.ndarray, width: int, height: int) -> tuple[np.ndarray, np.ndarray]:
    """(which triangle is seen at each pixel, -1 for none; 1 / its distance). ``corners``: n x 3 x (across, down, distance), in pixels."""
    seen, near = np.full(width * height, -1), np.zeros(width * height)
    u, v, w = corners[..., 0], corners[..., 1], 1 / corners[..., 2].clip(1e-9)
    area = (u[:, 1] - u[:, 0]) * (v[:, 2] - v[:, 0]) - (u[:, 2] - u[:, 0]) * (v[:, 1] - v[:, 0])
    x0, y0 = np.ceil(u.min(1) - 0.5).clip(0, width).astype(int), np.ceil(v.min(1) - 0.5).clip(0, height).astype(int)
    x1, y1 = (np.floor(u.max(1) - 0.5) + 1).clip(0, width).astype(int), (np.floor(v.max(1) - 0.5) + 1).clip(0, height).astype(int)
    wide = np.maximum(x1 - x0, y1 - y0)
    ok = (np.abs(area) > 1e-9) & (x1 > x0) & (y1 > y0)
    low = 0
    for most in (2, 4, 8, 16, 32, 64, 1 << 30):  # triangles of like size together, so that one step does thousands of them
        group = np.flatnonzero(ok & (wide > low) & (wide <= most))
        low = most
        side = most if most < 1 << 30 else 0
        step = max(1, 4_000_000 // (side * side)) if side else 1
        for i in range(0, len(group), step):
            t = group[i:i + step]
            xs = x0[t][:, None, None] + np.arange(side or x1[t[0]] - x0[t[0]])[None, None]
            ys = y0[t][:, None, None] + np.arange(side or y1[t[0]] - y0[t[0]])[None, :, None]
            px, py = xs + 0.5, ys + 0.5
            c = lambda a, k: a[t, k][:, None, None]  # noqa: E731
            a = ((c(u, 1) - px) * (c(v, 2) - py) - (c(u, 2) - px) * (c(v, 1) - py)) / area[t][:, None, None]
            b = ((c(u, 2) - px) * (c(v, 0) - py) - (c(u, 0) - px) * (c(v, 2) - py)) / area[t][:, None, None]
            inside = (a >= -1e-7) & (b >= -1e-7) & (a + b <= 1 + 1e-7) & (xs < x1[t][:, None, None]) & (ys < y1[t][:, None, None])
            where = np.broadcast_to(ys * width + xs, inside.shape)[inside]
            depth = (a * c(w, 0) + b * c(w, 1) + (1 - a - b) * c(w, 2))[inside]
            which = np.broadcast_to(t[:, None, None], inside.shape)[inside]
            over = depth > near[where]
            where, depth, which = where[over], depth[over], which[over]
            order = np.argsort(depth, kind="stable")  # the nearest is written last and stays
            near[where[order]], seen[where[order]] = depth[order], which[order]
    return seen.reshape(height, width), near.reshape(height, width)


def _spread(m: np.ndarray, r: float) -> np.ndarray:
    """A line of one pixel made ``2 r`` wide, round at its ends."""
    n = int(np.ceil(r))
    out = np.zeros_like(m)
    h, w = m.shape
    for dy in range(-n, n + 1):
        for dx in range(-n, n + 1):
            if dx * dx + dy * dy <= r * r + 0.3:
                out[max(0, dy):h + min(0, dy), max(0, dx):w + min(0, dx)] |= m[max(0, -dy):h + min(0, -dy), max(0, -dx):w + min(0, -dx)]
    return out


def weight(width: int) -> float:
    """A small picture gets finer lines."""
    return min(1.15, max(0.6, width / 1200))


def _crowded(m: np.ndarray, r: int) -> np.ndarray:
    """Where so many lines stand close together that they would run into one black patch."""
    s = np.pad(m, ((r + 1, r), (r + 1, r))).astype(np.int32).cumsum(0).cumsum(1)
    k = 2 * r + 1
    return (s[k:, k:] - s[:-k, k:] - s[k:, :-k] + s[:-k, :-k]) > 0.34 * k * k


def lines(body: np.ndarray, near: np.ndarray, normal: np.ndarray, scale: float) -> list[tuple[np.ndarray, float]]:
    """[(mask, how dark)] of every kind of line, the finest first."""
    none = body < 0
    edge = {k: np.zeros(body.shape, bool) for k in LINES}
    for axis in (0, 1):
        a, b = [slice(None)] * 2, [slice(None)] * 2
        a[axis], b[axis] = slice(1, None), slice(None, -1)
        a, b = tuple(a), tuple(b)
        other = body[a] != body[b]
        edge["round"][a] |= other & (none[a] != none[b])
        edge["between"][a] |= other & ~none[a] & ~none[b]
        same = ~other & ~none[a]
        edge["crease"][a] |= same & ((normal[a] * normal[b]).sum(-1) < CREASE)
        # 1 / distance runs evenly over a flat face, so what is left of its second difference is a step: one piece of the body in front of another
        m, p, q = [slice(None)] * 2, [slice(None)] * 2, [slice(None)] * 2
        m[axis], p[axis], q[axis] = slice(1, -1), slice(2, None), slice(None, -2)
        m, p, q = tuple(m), tuple(p), tuple(q)
        step = np.abs(near[p] + near[q] - 2 * near[m]) > 0.0008 * near[m]
        edge["over"][m] |= step & (body[p] == body[m]) & (body[q] == body[m]) & ~none[m]
    dark = {"crease": 0.62, "over": 0.85, "between": 0.92, "round": 1.0}
    crowd = _crowded(edge["round"] | edge["between"] | edge["over"] | edge["crease"], max(2, round(LINES["round"] * scale / 2 + 0.5)))
    out = []
    for k in ("crease", "over", "between", "round"):
        out += [(_spread(edge[k] & crowd, LINES[k] * scale * 0.22), dark[k] * 0.8), (_spread(edge[k] & ~crowd, LINES[k] * scale / 2), dark[k])]
    return out


def tint(colour: np.ndarray, pale: bool = True) -> np.ndarray:
    """A body's own colour as a fill: paler, so that the lines carry the picture, and still told apart from its neighbour's. Beside a photograph nearly as it is."""
    c = np.clip(colour, 0, 1) ** (1 / 2.2)
    grey = c @ np.array([0.3, 0.59, 0.11])
    vivid = c.max(-1) - c.min(-1)
    much = ((0.50 if pale else 0.82) + (0.32 if pale else 0.12) * np.clip(vivid, 0, 1))[..., None]
    return 1 - (1 - (grey[..., None] + (c - grey[..., None]) * 1.05)) * much


def inked(body: np.ndarray, near: np.ndarray, normal: np.ndarray, colour: np.ndarray, scale: float, paper: tuple[int, int, int] = PAPER, light: Any = (-0.45, 0.62, 0.64), pale: bool = True, printed: np.ndarray | None = None) -> np.ndarray:
    """The drawing. ``normal`` and ``light`` as the eye has them: right, up, towards it. Three even tones, no shine. ``printed``: colours that
    are shown as they are (0 to 255, nan where there are none), or nobody could read what stands on a screen."""
    way = np.asarray(light, float) / np.linalg.norm(light)
    lit = normal @ way
    tone = np.where(lit > 0.55, 1.0, np.where(lit > 0.12, 0.93, 0.84))
    out = np.where((body >= 0)[..., None], tint(colour, pale) * tone[..., None] * 255, np.array(paper, float))
    if printed is not None:
        out = np.where(np.isnan(printed), out, printed)
    for mask, dark in lines(body, near, normal, scale):
        out[mask] = out[mask] * (1 - dark) + INK * dark
    return out.clip(0, 255)


def reduced(a: np.ndarray, by: int = FINE) -> np.ndarray:
    h, w = a.shape[0] // by, a.shape[1] // by
    return a[:h * by, :w * by].reshape(h, by, w, by, 3).mean((1, 3)).round().astype("uint8")


def draw(bodies: dict[str, list[tuple[np.ndarray, np.ndarray]]], size: tuple[int, int] = (1200, 800), eye: Any = EYE, leave: float = 0.07, prints: dict[tuple[str, int], tuple[np.ndarray, np.ndarray]] | None = None) -> np.ndarray:
    """All ``bodies`` (``photo_match.bodies``: triangles in mm, Z up) seen from the direction ``eye``, filling the picture."""
    names = list(bodies)
    tri = np.concatenate([t for n in names for t, _ in bodies[n]])
    which = np.concatenate([np.full(len(t), i) for i, n in enumerate(names) for t, _ in bodies[n]])
    paint = np.concatenate([np.tile(c, (len(t), 1)) for n in names for t, c in bodies[n]])
    back = np.asarray(eye, float) / np.linalg.norm(eye)
    right = np.cross([0, 0, 1], back)
    right = right / np.linalg.norm(right) if np.linalg.norm(right) > 1e-6 else np.array([1.0, 0, 0])
    up = np.cross(back, right)
    lo, hi = tri.reshape(-1, 3).min(0), tri.reshape(-1, 3).max(0)
    x = (tri - (lo + hi) / 2) @ np.stack([right, up, back], 1)
    far = np.linalg.norm(hi - lo) * 2.6
    z = far - x[..., 2]
    u, v = x[..., 0] / z, -x[..., 1] / z
    w, h = size[0] * FINE, size[1] * FINE
    k = min(w * (1 - 2 * leave) / np.ptp(u), h * (1 - 2 * leave) / np.ptp(v))
    corners = np.stack([(u - (u.min() + u.max()) / 2) * k + w / 2, (v - (v.min() + v.max()) / 2) * k + h / 2, z / far], -1)
    seen, near = buffers(corners, w, h)
    n = np.cross(x[:, 1] - x[:, 0], x[:, 2] - x[:, 0])
    n /= np.linalg.norm(n, axis=1, keepdims=True).clip(1e-12)
    n = np.where((n * np.stack([-x.mean(1)[:, 0], -x.mean(1)[:, 1], far - x.mean(1)[:, 2]], 1)).sum(1)[:, None] < 0, -n, n)
    none = seen < 0
    return reduced(inked(np.where(none, -1, which[seen]), near, np.where(none[..., None], 0, n[seen]), paint[seen], FINE * weight(size[0]), printed=_printed(bodies, prints, corners, seen) if prints else None))


def _printed(bodies: dict[str, list[tuple[np.ndarray, np.ndarray]]], prints: dict[tuple[str, int], tuple[np.ndarray, np.ndarray]], corners: np.ndarray, seen: np.ndarray) -> np.ndarray:
    """What is printed on the faces, at every pixel."""
    out, first = np.full((*seen.shape, 3), np.nan), 0
    for name, rows in bodies.items():
        for k, (tri, _) in enumerate(rows):
            if (name, k) in prints:
                uv, picture = prints[name, k]
                down, across = np.nonzero((seen >= first) & (seen < first + len(tri)))
                t = seen[down, across]
                (u, v, z), px, py = np.moveaxis(corners[t], -1, 0), across + 0.5, down + 0.5
                area = (u[:, 1] - u[:, 0]) * (v[:, 2] - v[:, 0]) - (u[:, 2] - u[:, 0]) * (v[:, 1] - v[:, 0])
                a = ((u[:, 1] - px) * (v[:, 2] - py) - (u[:, 2] - px) * (v[:, 1] - py)) / area / z[:, 0]
                b = ((u[:, 2] - px) * (v[:, 0] - py) - (u[:, 0] - px) * (v[:, 2] - py)) / area / z[:, 1]
                c = (1 - a * z[:, 0] - b * z[:, 1]) / z[:, 2]
                at = (np.stack([a, b, c], 1)[..., None] * uv[t - first]).sum(1) / (a + b + c)[:, None]
                h, w = picture.shape[:2]
                out[down, across] = picture[(at[:, 1] % 1 * h).astype(int).clip(0, h - 1), (at[:, 0] % 1 * w).astype(int).clip(0, w - 1)]
            first += len(tri)
    return out


def main(argv: list[str] | None = None) -> int:
    from PIL import Image

    from . import photo_match

    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("glb", type=Path)
    ap.add_argument("out", type=Path)
    ap.add_argument("--size", default="1200x800")
    ap.add_argument("--from", dest="eye", default=",".join(map(str, EYE)), help="the direction one looks from: right, back, up")
    ns = ap.parse_args(argv)
    prints: dict = {}
    Image.fromarray(draw(photo_match.bodies(ns.glb, prints), tuple(int(v) for v in ns.size.split("x")), [float(v) for v in ns.eye.split(",")], prints=prints)).save(ns.out)
    return 0


if __name__ == "__main__":
    sys.exit(main())
