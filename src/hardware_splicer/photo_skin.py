"""A shape that was made from one photograph, in two bodies: what the photograph shows, in its own colours, and what it does not show, in grey.

A maker of shapes invents the far side of a thing. Drawn in one colour nobody can tell which side is which, so HS holds the shape against the photograph
(``photo_match``), lays the photograph on the faces the camera saw, and leaves the rest bare. Numpy only.
"""
from __future__ import annotations

import io
import json
import struct
from pathlib import Path
from typing import Any

import numpy as np

from . import line_drawing, photo_match as pm

SHOWN, GUESSED = "What the photograph shows", "Guessed, not in the photograph"
GREY = (0.56, 0.58, 0.60)
FRONT = 75.0  # degrees: the makers of shapes turn a thing to face the camera, some of them only roughly
SPECK = 0.03  # of the largest piece's faces: smaller loose pieces are crumbs of the making, not parts of the thing


def whole(tri: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """(points, faces) with corners at the same place made one, and the crumbs left out."""
    size = np.ptp(tri.reshape(-1, 3), axis=0).max()
    _, first, to = np.unique(np.round(tri.reshape(-1, 3) / size * 2**20).astype(np.int64), axis=0, return_index=True, return_inverse=True)
    points, faces = tri.reshape(-1, 3)[first], to.reshape(-1, 3)
    faces = faces[(faces[:, 0] != faces[:, 1]) & (faces[:, 1] != faces[:, 2]) & (faces[:, 0] != faces[:, 2])]
    label = np.arange(len(points))
    while True:  # each point takes the least label of its faces until nothing changes
        least = label[faces].min(1)
        new = label.copy()
        for k in range(3):
            np.minimum.at(new, faces[:, k], least)
        new = new[new]
        if (new == label).all():
            break
        label = new
    of, count = np.unique(label[faces[:, 0]], return_counts=True)
    keep = np.isin(label[faces[:, 0]], of[count >= count.max() * SPECK])
    used, to = np.unique(faces[keep], return_inverse=True)
    return points[used], to.reshape(-1, 3)


def _normals(points: np.ndarray, faces: np.ndarray) -> np.ndarray:
    n = np.cross(points[faces[:, 1]] - points[faces[:, 0]], points[faces[:, 2]] - points[faces[:, 0]])
    out = np.zeros_like(points)
    for k in range(3):
        np.add.at(out, faces[:, k], n)
    return out / np.linalg.norm(out, axis=1, keepdims=True).clip(1e-12)


def _coarse(points: np.ndarray, faces: np.ndarray, cells: int = 110) -> np.ndarray:
    """The shape with few faces, to be drawn often."""
    size = np.ptp(points, axis=0).max()
    _, first, to = np.unique(np.round(points / size * cells).astype(np.int64), axis=0, return_index=True, return_inverse=True)
    f = np.sort(to.reshape(-1)[faces], 1)
    f = np.unique(f[(f[:, 0] != f[:, 1]) & (f[:, 1] != f[:, 2])], axis=0)
    return points[first][f]


def _settled(tri: np.ndarray, picture: Any, mask: np.ndarray, starts: list[dict[str, Any]], side: int = 256, rounds: int = 9) -> dict[str, Any]:
    """The angle turned a little until the edges inside the picture lie on those of the shape too: an outline alone leaves some degrees open, and what is printed would lie beside its button.
    Of several ``starts`` the one that agrees best in the end."""
    from PIL import Image, ImageFilter

    def soft(a: np.ndarray, by: float) -> np.ndarray:
        return np.asarray(Image.fromarray(a).filter(ImageFilter.GaussianBlur(float(by))), float)

    def edges(a: np.ndarray, by: float) -> np.ndarray:
        g = soft(a, 0.8)
        gy, gx = np.gradient(g)
        e = np.minimum(np.hypot(gx, gy), 24.0)
        e = soft((e / 24.0 * 255).astype("uint8"), by)
        return (e - e.mean()) / max(e.std(), 1e-6)

    c, r = pm._middle(tri)
    x = (tri - c) / r
    photo = np.asarray(Image.fromarray(pm._photo(picture, mask, side)).convert("L"))
    small = pm._framed(mask, side)[0]

    def drawn(q: np.ndarray, far: float) -> tuple[np.ndarray, np.ndarray]:
        corners = np.stack([a[0].reshape(-1, 3) for a in pm._seen(x.reshape(-1, 3), q[None], np.array([far]), side)], -1).astype(float)
        seen, _ = line_drawing.buffers(corners, side, side)
        n = np.cross(x[:, 1] - x[:, 0], x[:, 2] - x[:, 0]) @ pm._turn(q[None])[0].T
        n /= np.linalg.norm(n, axis=1, keepdims=True).clip(1e-12)
        n = np.where(n[:, 2:] < 0, -n, n)
        shade = 90 + 160 * (n @ pm._LIGHT).clip(0, 1)
        return np.where(seen < 0, 255, shade[seen]).astype("uint8"), seen >= 0

    def turned(q: np.ndarray, by: np.ndarray) -> np.ndarray:
        w, (a, b, d) = 1.0, by / 2
        W, X, Y, Z = q
        out = np.array([w * W - a * X - b * Y - d * Z, w * X + a * W + b * Z - d * Y, w * Y - a * Z + b * W + d * X, w * Z + a * Y - b * X + d * W])
        return out / np.linalg.norm(out)

    def score(q: np.ndarray, far: float, want: np.ndarray, blur: float) -> float:
        got, body = drawn(q, far)
        return float((edges(got, blur) * want).mean()) + 1.2 * float((body & small).sum() / (body | small).sum())

    ends = []
    for start in starts:
        q, far = np.asarray(start["turn"], float), float(start["far"])
        for step, blur in zip(np.geomspace(0.08, 0.006, rounds), np.geomspace(4.0, 1.4, rounds)):
            want = edges(photo, blur)
            best = score(q, far, want, blur)
            for _ in range(2):
                was = best
                for axis in range(3):
                    for sign in (1, -1):
                        by = np.zeros(3)
                        by[axis] = sign * step
                        if (new := score(turned(q, by), far, want, blur)) > best:
                            q, best = turned(q, by), new
                for k in (1 + step * 3, 1 / (1 + step * 3)):
                    if 1.8 <= far * k <= 40 and (new := score(q, far * k, want, blur)) > best:
                        far, best = far * k, new
                if best == was:
                    break
        got, body = drawn(q, far)
        ends.append((score(q, far, edges(photo, 2.0), 2.0), {"turn": q, "far": far, "lines": round(float((edges(got, 2.0) * edges(photo, 2.0))[body & small].mean()), 3)}))
    return max(ends, key=lambda e: e[0])[1]


def laid(points: np.ndarray, faces: np.ndarray, picture: Any, mask: np.ndarray, side: int = 1024) -> dict[str, Any]:
    """{photo, seen: which faces the camera saw, uv: where each point lies in the photo, outline: how well the two outlines agree, of 1}."""
    tri = points[faces]
    found = pm.angles([(tri, np.array(GREY))], mask, picture, front=FRONT)
    if not found or found[0]["outline"] < pm.FAIR:
        raise pm.NoMatch("the shape does not have the outline of the photograph")
    angle = _settled(_coarse(points, faces), picture, mask, [{"turn": np.array([1.0, 0.0, 0.0, 0.0]), "far": 5.0}, *found[:2]])
    c, r = pm._middle(tri)
    u, v, z = (x[0] for x in pm._seen((points - c) / r, angle["turn"][None], np.array([angle["far"]]), side))
    corners = np.stack([x[faces] for x in (u, v, z)], -1).astype(float)
    _, near = line_drawing.buffers(corners, side, side)
    turned = ((points - c) / r) @ pm._turn(angle["turn"][None])[0].T
    n = np.cross(turned[faces[:, 1]] - turned[faces[:, 0]], turned[faces[:, 2]] - turned[faces[:, 0]])
    n /= np.linalg.norm(n, axis=1, keepdims=True).clip(1e-12)
    look = np.array([0, 0, angle["far"]]) - turned[faces].mean(1)
    facing = (n * look).sum(1) / np.linalg.norm(look, axis=1)
    inside = ~pm._grown(~pm._framed(mask, side)[0], max(2, side // 220))  # the rim of a cut-out is half background
    fu, fv, fz = (np.concatenate([x[faces], x[faces].mean(1, keepdims=True)], 1) for x in (u, v, z))
    iu, iv = fu.astype(int).clip(0, side - 1), fv.astype(int).clip(0, side - 1)
    free = np.zeros(fz.shape, bool)
    for dx in (-1, 0, 1):
        for dy in (-1, 0, 1):  # a face of a pixel or less has its place taken by its neighbours
            at = near[(iv + dy).clip(0, side - 1), (iu + dx).clip(0, side - 1)]
            free |= (at <= 0) | (fz <= 1 / np.maximum(at, 1e-9) + 0.02)
    seen = (facing > 0.18) & (free.sum(1) >= 3) & (inside[iv, iu].sum(1) >= 3)
    return {"photo": pm._photo(picture, mask, side), "seen": seen, "uv": np.stack([u, v], -1) / side, "outline": found[0]["outline"], "angle": angle}


def glb(points: np.ndarray, faces: np.ndarray, skin: dict[str, Any] | None) -> bytes:
    """The two bodies as a GLB, its longest side 1. Without ``skin`` everything is a guess."""
    from PIL import Image

    points = (points - (points.min(0) + points.max(0)) / 2) / np.ptp(points, axis=0).max()
    normals, blob = _normals(points, faces), io.BytesIO()
    doc: dict[str, Any] = {"asset": {"version": "2.0", "generator": "hardware_splicer"}, "scene": 0, "scenes": [{"nodes": [0]}], "nodes": [{"name": "world", "children": []}],
                           "meshes": [], "materials": [], "accessors": [], "bufferViews": []}

    def put(data: bytes, target: int | None = None) -> int:
        blob.write(b"\0" * (-blob.tell() % 4))
        doc["bufferViews"].append({"buffer": 0, "byteOffset": blob.tell(), "byteLength": len(data), **({"target": target} if target else {})})
        blob.write(data)
        return len(doc["bufferViews"]) - 1

    def row(a: np.ndarray, kind: str, target: int) -> int:
        a = np.ascontiguousarray(a)
        doc["accessors"].append({"bufferView": put(a.tobytes(), target), "componentType": 5125 if a.dtype == np.uint32 else 5126, "count": len(a), "type": kind,
                                 **({"min": a.min(0).tolist(), "max": a.max(0).tolist()} if kind == "VEC3" else {})})
        return len(doc["accessors"]) - 1

    seen = skin["seen"] if skin else np.zeros(len(faces), bool)
    for name, which in ((SHOWN, seen), (GUESSED, ~seen)):
        if not which.any():
            continue
        used, to = np.unique(faces[which], return_inverse=True)
        at = {"POSITION": row(points[used].astype(np.float32), "VEC3", 34962), "NORMAL": row(normals[used].astype(np.float32), "VEC3", 34962)}
        paint: dict[str, Any] = {"baseColorFactor": [*GREY, 1.0], "metallicFactor": 0.0, "roughnessFactor": 0.85}
        if name == SHOWN:
            at["TEXCOORD_0"] = row(skin["uv"][used].astype(np.float32), "VEC2", 34962)
            im = io.BytesIO()
            Image.fromarray(skin["photo"]).save(im, "JPEG", quality=90)
            doc["images"], doc["textures"] = [{"mimeType": "image/jpeg", "bufferView": put(im.getvalue())}], [{"source": 0}]
            paint = {"baseColorTexture": {"index": 0}, "metallicFactor": 0.0, "roughnessFactor": 0.85}
        doc["materials"].append({"name": "photo" if name == SHOWN else "guess", "pbrMetallicRoughness": paint})
        doc["meshes"].append({"primitives": [{"attributes": at, "indices": row(to.reshape(-1).astype(np.uint32), "SCALAR", 34963), "material": len(doc["materials"]) - 1}]})
        doc["nodes"].append({"name": name, "mesh": len(doc["meshes"]) - 1})
        doc["nodes"][0]["children"].append(len(doc["nodes"]) - 1)
    data = blob.getvalue() + b"\0" * (-blob.tell() % 4)
    doc["buffers"] = [{"byteLength": len(data)}]
    said = json.dumps(doc, ensure_ascii=False).encode()
    said += b" " * (-len(said) % 4)
    return b"glTF" + struct.pack("<II", 2, 28 + len(said) + len(data)) + struct.pack("<I", len(said)) + b"JSON" + said + struct.pack("<I", len(data)) + b"BIN\0" + data


def dressed(shape: Path, picture: Path, mask: Path) -> tuple[bytes, dict[str, Any]]:
    """(the GLB in its two bodies, {seen: the share of its surface that the photograph shows, outline, sides: its three sides, the longest 1})."""
    from PIL import Image

    points, faces = whole(np.concatenate([t for v in pm.bodies(shape).values() for t, _ in v]))
    with Image.open(picture) as im, Image.open(mask) as m:
        im, cut = im.convert("RGB"), np.asarray(m.convert("L").resize(im.size)) > 127
    try:
        skin = laid(points, faces, im, cut)
    except pm.NoMatch:
        skin = None
    area = np.linalg.norm(np.cross(points[faces[:, 1]] - points[faces[:, 0]], points[faces[:, 2]] - points[faces[:, 0]]), axis=1)
    return glb(points, faces, skin), {"seen": round(float(area[skin["seen"]].sum() / area.sum()), 3) if skin else 0.0, "outline": skin["outline"] if skin else None, "faces": len(faces)}


def sized(shape: bytes, longest_mm: float | None) -> bytes:
    """The GLB with its longest side as long as somebody measured it, in the metres a GLB is in; as it was where nobody did."""
    if not longest_mm:
        return shape
    size = struct.unpack_from("<I", shape, 12)[0]
    doc, rest = json.loads(shape[20:20 + size]), shape[20 + size:]
    doc["nodes"][0]["scale"] = [longest_mm / 1000] * 3
    said = json.dumps(doc, ensure_ascii=False).encode()
    said += b" " * (-len(said) % 4)
    return b"glTF" + struct.pack("<II", 2, 20 + len(said) + len(rest)) + struct.pack("<I", len(said)) + b"JSON" + said + rest


def sides(shape: Path) -> list[float]:
    """The three sides of the box it lies in, turned so that the box is smallest; the longest is 1."""
    at = np.concatenate([t.reshape(-1, 3) for v in pm.bodies(shape).values() for t, _ in v])
    rng = np.random.default_rng(1)
    at = np.concatenate([at[rng.choice(len(at), min(4000, len(at)), replace=False)], at[at.argmax(0)], at[at.argmin(0)]])
    q, least, best = np.array([1.0, 0, 0, 0]), np.inf, np.ones(3)
    for step in np.geomspace(0.8, 0.004, 50):
        turns = np.concatenate([q[None], q + rng.normal(size=(100, 4)) * step])
        spans = np.ptp(np.einsum("nij,pj->npi", pm._turn(turns), at), axis=1)
        i = int(np.argmin(spans.prod(1)))
        if spans[i].prod() < least:
            least, best, q = spans[i].prod(), spans[i], turns[i] / np.linalg.norm(turns[i])
    best = np.sort(best)[::-1]
    return [round(float(v), 3) for v in best / best[0]]
