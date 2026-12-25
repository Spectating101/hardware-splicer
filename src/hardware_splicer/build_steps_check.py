"""Can the thing be built from these papers: are the screws in the list and long enough, and is every file there that they name?

Only sizes and file names are read here. Whether a glue holds, and whether every tool and small thing a step uses is there, takes somebody who knows such things:
that is asked of the fresh reader (``buy_reader``). Nothing here says that a joint is strong: a screw of the right length in the wrong place passes.
"""
from __future__ import annotations

import re
from collections import defaultdict
from pathlib import Path
from typing import Any

from .design_papers import Papers, sentences
from .suite_failure import Failure, failure

_M = re.compile(r"(?<![A-Za-z\d])M(\d(?:\.5)?)(?:/M(\d))?\s*(?:mm)?\s*[x×*]\s*(\d{1,3}(?:\.\d)?)\b(?!\s*[x×*]\s*\d)", re.I)
_WOOD = re.compile(r"(?<![\w.×x*-])([2-6](?:\.\d)?)\s*(?:mm)?\s*[x×*]\s*(\d{2,3})\b(?!\s*(?:[x×*]\s*\d|mm2|\.\d|cm|holes?|deep|LED|fuse|slot|pin|tube|perf|strip))")
_SCREW = re.compile(r"\b(?:screw|self-tapp|tapping)", re.I)
_COUNT = {"one": 1, "a": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "eight": 8, "ten": 10, "twelve": 12, "both": 2}
_FROM_OLD = re.compile(r"\b(?:printer|vacuum|scale|drive|pad|machine|salvaged|old|its own|own)(?:'s)?\s+(?:own\s+)?(?:self-tapping\s+)?screws?|come out of|from the (?:printer|vacuum|scale|old)", re.I)

_FILE = re.compile(r"(?<![\w/.-])((?:[\w-]+/)*[\w-]*[A-Za-z][\w-]*\.(?:pdf|dxf|png|jpg|jpeg|svg|step|stp|stl|3mf|ino|csv|sh|py|cpp|xlsx|html))\b")


def _size(d: str, length: str) -> str:
    return f"{float(d):g}x{float(length):g}"


def _sizes(text: str, screws_all: bool = False) -> list[tuple[str, str, int, int]]:
    """(kind, size, start, end) of every fastener a text names with its length; kind M or wood."""
    out = [(("M", _size(d, m[3]), m.start(), m.end())) for m in _M.finditer(text) for d in (m[1], m[2]) if d]
    taken = [(a, b) for _, _, a, b in out]
    for m in _WOOD.finditer(text):
        around = text[max(0, m.start() - 60):m.end() + 60]
        if (screws_all or _SCREW.search(around)) and not any(a <= m.start() < b for a, b in taken) and float(m[2]) >= 2 * float(m[1]):
            out.append(("wood", _size(m[1], m[2]), m.start(), m.end()))
    return out


def _how_many(text: str, start: int, end: int) -> int | None:
    before = text[max(0, start - 26):start]
    if m := re.search(r"\b(\d{1,2}|one|two|three|four|five|six|eight|ten|twelve|both)\s*(?:[x×]\s*)?(?:(?:stainless|wood|long|short|machine|the|of|countersunk)\s+)*$", before, re.I):
        return int(m[1]) if m[1].isdigit() else _COUNT.get(m[1].lower())
    if m := re.match(r"[^,;.()]{0,24}\((\d{1,3})\b(?! ?mm)", text[end:end + 34]):
        return int(m[1])
    return None


def _listed(p: Papers, pages: dict[str, str]) -> dict[tuple[str, str], float | None]:
    """Every fastener of the parts list with how many there are; None where it does not say. A mixed pack holds what its page (``pages``, by the line's name) lists."""
    out: dict[tuple[str, str], float | None] = {}
    for q in p.lines:
        if q.role not in ("part", "spare"):
            continue
        found = _sizes(q.text, bool(_SCREW.search(q.text)))
        if (own := re.search(r"\bM(\d)\b.*\b(?:assorted|mixed|pack|kit)\b", q.name, re.I)) and re.search(r"\bscrews?|bolts?\b", q.name, re.I):
            out |= {("M", _size(*m)): None for m in re.findall(r"(?<!\d)(\d)\s*[x×*]\s*(\d{1,2})(?!\d)", pages.get(q.name, "")) if m[0] == own[1]}
        pack = re.search(r"\b(?:pack|bag|box) of (\d+)|\((\d+) (?:pcs|pieces)", q.text, re.I)
        for kind, size, a, b in found:
            many = _how_many(q.text, a, b) if len(found) > 1 or a or b else None
            many = many if many is not None else q.qty * float(pack[1] or pack[2]) if pack else q.qty if len(found) == 1 and q.qty > 1 else None
            out[(kind, size)] = many
    return out


def _model_lengths(solids: list[dict[str, Any]], listed: dict[tuple[str, str], float | None], text: str) -> tuple[list[Failure], list[str]]:
    """Bolts drawn shorter than they are: the drawing then shows room that is not there. A bolt whose name in the drawing has no length is only asked about."""
    fails: dict[tuple[str, bool], list[tuple[str, float, float, float]]] = defaultdict(list)
    for b in solids:
        name, (short, middle, long) = b["name"].replace("_", " "), sorted(b["size"])
        if re.search(r"\bnut|head\b|terminal|lead ?screw|wing|thumb|eye", name, re.I) or not (m := re.search(r"\bM(\d(?:\.5)?)(?:\s*[x×]\s*(\d{1,3}))?\b", name, re.I)):
            continue
        d = float(m[1])
        headed = middle > 1.35 * d
        if long < 2 * d or not 0.8 * d <= short <= middle <= 2.4 * d:
            continue
        lengths, own = [float(m[2])] if m[2] else [float(s.split("x")[1]) for k, s in listed if k == "M" and float(s.split("x")[0]) == d], False
        if not m[2]:  # "M4 x 40 stop bolt" in the steps, overload_stop_M4 in the drawing
            words = [w for w in re.findall(r"[a-z]{4,}", name.lower()) if w not in ("bolt", "screw", "steel", "left", "right")]
            called = {float(x[3]) for x in _M.finditer(text) if float(x[1]) == d and any(re.search(rf"\b{w}", text[max(0, x.start() - 24):x.end() + 24], re.I) for w in words)}
            lengths, own = (sorted(called), True) if len(called) == 1 else (lengths, False)
        if not lengths:
            continue
        fit = lambda want: want - 0.6 <= long - (0 if not headed else 0.45 * d) <= want + 1.2 * d  # noqa: E731
        if not any(fit(v) for v in lengths):
            near = min(lengths, key=lambda v: abs(v - long))
            fails[(f"M{d:g} x {near:g}", bool(m[2]) or own)].append((b["name"], long, near, d))
    out, look = [], []
    for (size, sure), rows in fails.items():
        name, long, near, d = rows[0]
        off = near + (0.7 * d if sorted(next(b["size"] for b in solids if b["name"] == name))[1] > 1.35 * d else 0) - long
        if abs(off) < 2.5:
            continue
        said = f"screws: the drawing has {name} {long:g} mm long over all, and its {size} is about {abs(off):.0f} mm {'longer' if off > 0 else 'shorter'}" + (f" ({len(rows)} of them)" if len(rows) > 1 else "") + ": look where its end really stands"
        if not sure:
            look.append(said)
            continue
        out.append(failure(said, at="3D model, and the parts list", off=f"{abs(off):.1f} mm", passes="the bolt is drawn as long as the one that is bought, and its end is clear of everything"))
    return out, look


def screws(p: Papers, solids: list[dict[str, Any]], pages: dict[str, str] | None = None) -> tuple[list[Failure], list[str]]:
    listed, fails, look = _listed(p, pages or {}), [], []
    said: dict[tuple[str, str], list[tuple[int, int | None, str]]] = defaultdict(list)
    for i, s in sentences(p.steps):
        for kind, size, a, b in _sizes(s):
            if not _FROM_OLD.search(s) and not re.search(r"\b(?:no|not|without)\s+$", s[:a], re.I):
                said[(kind, size)].append((i, _how_many(s, a, b), s))
    for (kind, size), rows in sorted(said.items()):
        name = f"M{size.replace('x', ' x ')}" if kind == "M" else f"{size.replace('x', ' x ')} mm screws"
        i, _, s = rows[0]
        have = next((k for k in listed if k[1] == size), None)
        if have is None:
            d = size.split("x")[0]
            loose = [q.name for q in p.lines if q.role == "part" and q.kind == "buy" and re.search(rf"\bM{re.escape(d)}\b(?!\s*[x×*]\s*\d)" if kind == "M" else r"\bscrews?\b", q.name, re.I) and re.match(r"\W*(?:[\w-]+ ){0,3}(?:screw|bolt)s?\b", q.name, re.I) and not _sizes(q.text)]
            if loose:
                look.append(f"screws: the steps use {name} ({p.at(i)}), and the list only says \"{_cut(loose[0], 60)}\", without that length")
            else:
                fails.append(failure(f"screws: the steps use {name}, and the parts list has none: \"{_cut(s, 110)}\"", at=f"{p.at(i)}", passes="the list has them, with how many"))
            continue
        used, there = sum(n or 0 for _, n, _ in rows), listed[have]
        if there and used > there:
            fails.append(failure(f"screws: the steps use {used} of {name}, the list has {there:g}", at=", ".join(p.at(r[0]) for r in rows), off=f"{used - there:g} short", passes="as many in the list as the steps use"))
    unsized = [(i, s) for i, s in sentences(p.steps) if re.search(r"\b(?:screw|bolt)(?:s|ed)?\b (?:\w+ ){1,6}(?:to|on|onto|into|from below|under)\b|\b(?:two|three|four|six|eight|\d) (?:\w+ )?screws? (?:each|from)", s, re.I)
               and not _sizes(s) and not re.search(r"\bM\d\b|printer|vacuum|its (?:own )?screws?|tight|terminal|glue|\bset ?screw", s, re.I)]
    if unsized:
        look.append(f"screws: {len(unsized)} joint{'s' * (len(unsized) != 1)} screwed without saying which screw: " + "; ".join(f"{p.at(i)} \"{_cut(s, 70)}\"" for i, s in unsized[:4]))
    drawn, asked = _model_lengths(solids, listed, p.steps + "\n" + "\n".join(q.text for q in p.lines))
    return fails + drawn, look + asked


def _cut(text: str, most: int) -> str:
    text = " ".join(text.split())
    return text if len(text) <= most else text[:most - 3].rsplit(" ", 1)[0] + "..."


def steps(p: Papers) -> list[Failure]:
    """Files the papers send the builder to and that are nowhere."""
    there = {Path(f).name.lower() for f in p.files}
    gone: dict[str, str] = {}
    for name, text in {p.steps_file or "steps": p.steps, **{n: t for n, t in p.texts.items() if n != p.steps_file and n.split("/")[-1].upper().startswith(("DESIGN", "TESTS", "README"))}}.items():
        for i, line in enumerate(text.splitlines(), 1):
            for f in _FILE.findall(re.sub(r"https?://\S+", "", line)):
                if Path(f).name.lower() not in there and not re.search(r"\b(?:rename|save (?:it )?as|make a|creates?|writes?)\b", line, re.I):
                    gone.setdefault(f, f"{name}:{i}")
    return [] if not gone else [failure(f"steps: the papers send the builder to {', '.join(gone)}, and {'they are' if len(gone) > 1 else 'it is'} not in the folder", at=", ".join(dict.fromkeys(gone.values())), passes="the file is there, or the text does without it")]
