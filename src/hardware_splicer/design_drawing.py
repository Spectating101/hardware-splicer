"""A dimensioned drawing from outlines: the same lines as SVG (to print and measure) and as PNG (to look at in the app).

``design_sizes_make`` gives each piece's outline as seen from one side, and what a cut plane goes through. This puts them on paper back to front, with
dimensions outside the shape and numbered marks explained beside it. A dimension of a piece (``of``) is measured from what is drawn, so it cannot say
another figure than the shape has; one between two points says the distance between them.
"""
from __future__ import annotations

import html
import math
from pathlib import Path
from typing import Any

INK, THIN, PAPER, BLUE = "#23272e", "#6b7280", "#fbfaf7", "#1d4e89"
WIDTH, TALLEST, STEP, TEXT = 1500, 1500, 30, 17
FONTS = ("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", "/usr/share/fonts/truetype/noto/NotoSans-Regular.ttf", "/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf")


class Paper:
    """Shapes in the order they are drawn, in pixels, y down."""

    def __init__(self) -> None:
        self.w, self.h, self.rows = 0.0, 0.0, []

    def shape(self, loops: list[list[tuple[float, float]]], fill: str | None, ink: str = INK, width: float = 1.0) -> None:
        self.rows.append(("shape", loops, fill, ink, width))

    def line(self, *points: tuple[float, float], ink: str = THIN, width: float = 1.2) -> None:
        self.rows.append(("line", points, ink, width))

    def text(self, x: float, y: float, words: str, size: float = TEXT, ink: str = INK, at: str = "middle", up: bool = False, bold: bool = False) -> None:
        self.rows.append(("text", x, y, words, size, ink, at, up, bold))

    def dot(self, x: float, y: float, r: float, fill: str) -> None:
        self.rows.append(("dot", x, y, r, fill))

    def svg(self) -> str:
        out = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{self.w:.0f}" height="{self.h:.0f}" viewBox="0 0 {self.w:.0f} {self.h:.0f}" font-family="DejaVu Sans, Noto Sans, sans-serif"><rect width="100%" height="100%" fill="{PAPER}"/>']
        for r in self.rows:
            if r[0] == "shape":
                d = "".join("M" + "L".join(f"{x:.1f} {y:.1f}" for x, y in loop) + "Z" for loop in r[1])
                out.append(f'<path d="{d}" fill="{r[2] or "none"}" fill-rule="evenodd" stroke="{r[3]}" stroke-width="{r[4]}" stroke-linejoin="round"/>')
            elif r[0] == "line":
                out.append(f'<polyline points="{" ".join(f"{x:.1f},{y:.1f}" for x, y in r[1])}" fill="none" stroke="{r[2]}" stroke-width="{r[3]}"/>')
            elif r[0] == "dot":
                out.append(f'<circle cx="{r[1]:.1f}" cy="{r[2]:.1f}" r="{r[3]:.1f}" fill="{r[4]}"/>')
            else:
                _, x, y, words, size, ink, at, up, bold = r
                turn = f' transform="rotate(-90 {x:.1f} {y:.1f})"' if up else ""
                out.append(f'<text x="{x:.1f}" y="{y:.1f}" font-size="{size:g}" fill="{ink}" text-anchor="{at}"{" font-weight=" + chr(34) + "600" + chr(34) if bold else ""}{turn}>{html.escape(words)}</text>')
        return "\n".join([*out, "</svg>"])

    def png(self, path: Path) -> None:
        from PIL import Image, ImageDraw, ImageFont

        k = 2  # drawn twice as large and made smaller, for smooth edges
        im = Image.new("RGB", (round(self.w * k), round(self.h * k)), PAPER)
        d = ImageDraw.Draw(im)
        file = next((f for f in FONTS if Path(f).is_file()), None)

        def font(size: float) -> Any:
            return ImageFont.truetype(file, round(size * k)) if file else ImageFont.load_default(round(size * k))
        for r in self.rows:
            if r[0] == "shape":
                loops = [[(x * k, y * k) for x, y in loop] for loop in r[1] if len(loop) > 2]
                if r[2] and loops:
                    xs, ys = [p[0] for q in loops for p in q], [p[1] for q in loops for p in q]
                    x0, y0 = math.floor(min(xs)), math.floor(min(ys))
                    size = (max(1, math.ceil(max(xs)) - x0 + 1), max(1, math.ceil(max(ys)) - y0 + 1))
                    mask = Image.new("1", size)
                    for loop in loops:  # a loop within a loop is a hole: turn over what it covers
                        one = Image.new("1", size)
                        ImageDraw.Draw(one).polygon([(x - x0, y - y0) for x, y in loop], fill=1)
                        from PIL import ImageChops

                        mask = ImageChops.logical_xor(mask, one)
                    im.paste(r[2], (x0, y0), mask)
                for loop in loops:
                    d.line([*loop, loop[0]], fill=r[3], width=max(1, round(r[4] * k)))
            elif r[0] == "line":
                d.line([(x * k, y * k) for x, y in r[1]], fill=r[2], width=max(1, round(r[3] * k)))
            elif r[0] == "dot":
                d.ellipse([(r[1] - r[3]) * k, (r[2] - r[3]) * k, (r[1] + r[3]) * k, (r[2] + r[3]) * k], fill=r[4])
            else:
                _, x, y, words, size, ink, at, up, _bold = r
                f = font(size)
                w = d.textlength(words, font=f)
                back = {"start": 0, "middle": w / 2, "end": w}[at]
                if not up:
                    d.text((x * k - back, y * k), words, font=f, fill=ink, anchor="ls")
                    continue
                high = round(size * k * 1.5)
                strip = Image.new("L", (max(1, math.ceil(w)), high))
                ImageDraw.Draw(strip).text((0, round(high * 0.75)), words, font=f, fill=255, anchor="ls")
                strip = strip.rotate(90, expand=True)
                im.paste(ink, (round(x * k - high * 0.75), round(y * k - (w - back))), strip)
        im.resize((round(self.w), round(self.h)), Image.LANCZOS).save(path, optimize=True)


def _hex(rgb: list[float], cut: bool) -> str:
    """The model's own colour, paler; what the cut goes through is darker, so that it reads as solid."""
    k = 0.75 if cut else 0.32
    base = [min(1.0, max(0.0, c)) ** (1 / 2.2) for c in rgb]
    return "#" + "".join(f"{round(255 * (1 - k + k * c) * (0.80 if cut else 1.0)):02x}" for c in base)


def _box(piece: dict[str, Any]) -> tuple[float, float, float, float]:
    p = [q for loop in [*piece["outline"], *piece["cut"]] for q in loop]
    return min(q[0] for q in p), min(q[1] for q in p), max(q[0] for q in p), max(q[1] for q in p)


def draw(view: dict[str, Any], pieces: list[dict[str, Any]], figure: Any, foot: str = "") -> Paper:
    """``view``: {title, dims: [{of, along: u or v, side?, says?} or {from, to, along, side?, says?}], marks: [{of or at, says}]}; ``figure`` writes a number."""
    if not pieces:
        raise ValueError(f"view {view['name']}: nothing in it to draw")
    boxes: dict[str, tuple] = {}
    for p in pieces:
        boxes[p["name"]] = _box(p)
    x0, y0, x1, y1 = (f(b[i] for b in boxes.values()) for i, f in enumerate((min, min, max, max)))

    def true(v: float) -> float:
        """A round thing is drawn with straight strokes and measures up to 0.1 mm less than it is."""
        near = round(v * 2) / 2
        return near if abs(v - near) <= 0.1 else v

    def of(name: str) -> tuple:
        import fnmatch

        some = [b for n, b in boxes.items() if fnmatch.fnmatchcase(n, name)]
        if not some:
            raise ValueError(f"view {view['name']}: '{name}' is not in it")
        return tuple(f(b[i] for b in some) for i, f in enumerate((min, min, max, max)))

    sides: dict[str, list] = {"bottom": [], "top": [], "left": [], "right": []}
    for d in view.get("dims") or []:
        level = d.get("along", "u") == "u"
        if d.get("of"):
            b = of(d["of"])
            a, c = ((b[0], b[1]), (b[2], b[1])) if level else ((b[0], b[1]), (b[0], b[3]))
        else:
            a, c = d["from"], d["to"]
        side = d.get("side") or ("bottom" if level else "left")
        if (side in ("top", "bottom")) != level:
            raise ValueError(f"view {view['name']}: a dimension along {d.get('along', 'u')} cannot stand at the {side}")
        sides[side].append((a, c, d.get("says") or "", bool(d.get("of"))))
    notes = view.get("marks") or []
    room = {s: 26 + STEP * len(rows) for s, rows in sides.items()}
    legend = 430 if notes else 20
    scale = min((WIDTH - legend - room["left"] - room["right"] - 40) / max(1e-6, x1 - x0), (TALLEST - 170) / max(1e-6, y1 - y0))
    paper = Paper()
    left, top = 20 + room["left"], 84 + room["top"]
    X, Y = lambda x: left + (x - x0) * scale, lambda y: top + (y1 - y) * scale  # noqa: E731
    paper.w = left + (x1 - x0) * scale + room["right"] + 20 + legend
    paper.h = max(Y(y0) + room["bottom"] + 50, 130 + 25 * sum(1 + len(m["says"]) // 44 for m in notes) + 60)
    paper.text(20, 38, view.get("title") or view["name"], size=25, at="start", bold=True)
    paper.text(20, 62, "Millimetres. Drawn from the sizes file; nothing here has been built." + (" What the cut goes through is darker." if any(p["cut"] for p in pieces) else ""), size=14, ink=THIN, at="start")
    for p in pieces:
        paper.shape([[(X(x), Y(y)) for x, y in loop] for loop in p["outline"]], _hex(p["paint"], False), "#8a8f98", 0.9)
    for p in pieces:  # over everything behind the cut
        if p["cut"]:
            paper.shape([[(X(x), Y(y)) for x, y in loop] for loop in p["cut"]], _hex(p["paint"], True), INK, 1.3)
    for side, rows in sides.items():
        level = side in ("top", "bottom")
        rows.sort(key=lambda r: abs(r[1][0] - r[0][0]) if level else abs(r[1][1] - r[0][1]))  # the shortest nearest to the shape
        for i, (a, c, says, d_of) in enumerate(rows):
            off = 26 + STEP * i
            if level:
                y = Y(y0) + off if side == "bottom" else Y(y1) - off
                p, q = sorted((X(a[0]), X(c[0])))
                for v, z in ((X(a[0]), Y(a[1])), (X(c[0]), Y(c[1]))):
                    paper.line((v, z), (v, y + (4 if side == "bottom" else -4)), width=0.6)
                paper.line((p, y), (q, y))
                for v in (p, q):
                    paper.line((v - 4, y + 4), (v + 4, y - 4), ink=INK, width=1.6)
                words = f"{figure(true(abs(c[0] - a[0])) if d_of else abs(c[0] - a[0]))}{'  ' + says if says else ''}"
                wide = len(words) * 9.2
                if wide < q - p:
                    paper.text((p + q) / 2, y - 5, words)
                else:  # beside the line, on the side with more room
                    right = q + wide < paper.w - legend
                    paper.text(q + 9 if right else p - 9, y + 5, words, at="start" if right else "end")
            else:
                x = X(x0) - off if side == "left" else X(x1) + off
                p, q = sorted((Y(a[1]), Y(c[1])))
                for v, z in ((Y(a[1]), X(a[0])), (Y(c[1]), X(c[0]))):
                    paper.line((z, v), (x + (-4 if side == "left" else 4), v), width=0.6)
                paper.line((x, p), (x, q))
                for v in (p, q):
                    paper.line((x - 4, v + 4), (x + 4, v - 4), ink=INK, width=1.6)
                words = f"{figure(true(abs(c[1] - a[1])) if d_of else abs(c[1] - a[1]))}{'  ' + says if says else ''}"
                wide = len(words) * 9.2 / 2
                at = min(max((p + q) / 2, 80 + wide), paper.h - 40 - wide)
                paper.text(x - 5, at, words, up=True)
    lx, ly, taken = paper.w - legend + 24, 118.0, []
    for i, m in enumerate(notes, 1):
        if m.get("of"):
            b = of(m["of"])
            u, v = (b[0] + b[2]) / 2, (b[1] + b[3]) / 2
        else:
            u, v = m["at"]
        x, y = X(u), Y(v)
        while any(math.hypot(x - p, y - q) < 25 for p, q in taken):  # two marks on one spot: the later one steps aside, with a line back
            x += 26
        if x != X(u):
            paper.line((X(u), y), (x, y), ink=BLUE)
        taken.append((x, y))
        paper.dot(x, y, 11, BLUE)
        paper.text(x, y + 5, str(i), size=14, ink="#ffffff", bold=True)
        paper.dot(lx, ly - 5, 11, BLUE)
        paper.text(lx, ly, str(i), size=14, ink="#ffffff", bold=True)
        words, line = m["says"].split(), ""
        for w in [*words, None]:
            if w is None or len(line) + len(w) > 44:
                paper.text(lx + 20, ly, line, size=16, at="start")
                ly, line = ly + 22, ""
            line = f"{line} {w}".strip() if w else line
        ly += 9
    if foot:
        paper.text(20, paper.h - 14, foot, size=13, ink=THIN, at="start")
    return paper
