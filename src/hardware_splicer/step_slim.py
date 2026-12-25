"""A STEP file with the same solids and less text, for a viewer or an editor that takes only so much of it.

CAD kernels write each edge twice more as a curve in the parameter space of the two faces beside it (PCURVE), with points and directions
repeated for every use. Both say nothing the 3D curve and the surface do not say, and make up more than half of the file. ``slim`` leaves
the parameter curves of plain faces out, and says each repeated thing once. No figure is
rounded: a millionth of a millimetre less broke two of 163 bodies of a real box. Names, colours, the tree and
every face, edge and corner stay. It is for looking and editing: the design's own file is never replaced by it.
"""
from __future__ import annotations

import re

_ENTITY = re.compile(r"#(\d+)\s*=\s*(.*?);\s*(?=#\d+\s*=|ENDSEC)", re.S)
_REF = re.compile(r"#(\d+)")
_CURVE = re.compile(r"(?:SURFACE_CURVE|SEAM_CURVE)\s*\(\s*'[^']*'\s*,\s*#(\d+)\s*,\(((?:#\d+,?)*)\)")
_ON = re.compile(r"PCURVE\('[^']*',#(\d+),")
_SIMPLE = ("PLANE(", "CYLINDRICAL_SURFACE(", "CONICAL_SURFACE(")  # on these the curve in space says it all; on a swept or free surface a reader needs the other one too
_TEXT = re.compile(r"('(?:[^']|'')*')")
# what may be said once: pure geometry, which nothing tells apart but its figures. Vertices, edges and faces are things, not figures.
_ONCE = ("CARTESIAN_POINT", "DIRECTION", "VECTOR", "LINE", "AXIS2_PLACEMENT_3D", "AXIS1_PLACEMENT", "CIRCLE", "PLANE", "CYLINDRICAL_SURFACE", "ELLIPSE")


def _tight(body: str) -> str:
    out = []
    for i, piece in enumerate(_TEXT.split(body)):  # a name in quotes stays as it is
        out.append(piece if i % 2 else re.sub(r"\s+", "", piece))
    return "".join(out)


def slim(text: str) -> str:
    """The same model in less text; text that is not STEP as HS knows it comes back unchanged."""
    start = text.find("DATA;")
    end = text.rfind("ENDSEC;")
    if start < 0 or end < start:
        return text
    rows = {int(m[1]): _tight(m[2]) for m in _ENTITY.finditer(text, start + 5, end + 7)}
    if not rows:
        return text
    used = {int(r) for b in rows.values() for r in _REF.findall(b)}

    def plain(pcurves: str) -> bool:
        on = [_ON.match(rows.get(int(p), "")) for p in _REF.findall(pcurves)]
        return all(m and rows.get(int(m[1]), "").startswith(_SIMPLE) for m in on)

    goes = {n: int(m[1]) for n, b in rows.items() if (m := _CURVE.match(b)) and int(m[1]) in rows and plain(m[2])}

    def target(n: int) -> int:
        seen = set()
        while n in goes and n not in seen:
            seen.add(n)
            n = goes[n]
        return n

    def point(body: str) -> str:
        return "".join(p if i % 2 else _REF.sub(lambda m: f"#{target(int(m[1]))}", p) for i, p in enumerate(_TEXT.split(body)))

    rows = {n: point(b) for n, b in rows.items()}
    for _ in range(4):  # points first, then what is made of them
        first: dict[str, int] = {}
        goes = {}
        for n, b in rows.items():
            if b.split("(", 1)[0] in _ONCE and first.setdefault(b, n) != n:
                goes[n] = first[b]
        if not goes:
            break
        rows = {n: point(b) for n, b in rows.items() if n not in goes}
    while True:  # what was used before and is not any more
        now = {int(r) for b in rows.values() for r in _REF.findall(b)}
        left = {n: b for n, b in rows.items() if n in now or n not in used}
        if len(left) == len(rows):
            break
        rows = left
    return f"{text[:start]}DATA;\n" + "\n".join(f"#{n}={b};" for n, b in rows.items()) + f"\n{text[end:]}"
