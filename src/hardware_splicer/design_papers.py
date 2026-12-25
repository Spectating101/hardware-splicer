"""One view of a design's papers, however its designer wrote them down.

HS's own designs have ``machine.json`` with ``assembly.md``; a person or another agent hands over ``parts.csv`` with ``STEPS.md``, or a project page.
The check before buying reads this view and nothing else, so they work on any of them, with or without a job.
"""
from __future__ import annotations

import csv
import json
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

STEPS = ("STEPS.md", "GUIDE.md", "BUILD.md", "assembly.md", "test_procedure.md")
_TEXT = {".md", ".txt"}
_SKIP = {"reviews", "disputes", "v1", "node_modules", "__pycache__", ".git", "pack", "before_buying"}  # older versions and what others said about it
_TOTAL = re.compile(r"^\W*(?:grand )?(?:total|sum)\b", re.I)
_DELIVERY = re.compile(r"^\W*(?:(?:\w+\s+)?parcels?|postage|shipping|delivery|freight)\b", re.I)
_SPARE = re.compile(r"\bonly if\b|\bnot in the total\b|^\W*(?:spare|optional)\b", re.I)


@dataclass
class Line:
    name: str
    qty: float = 1.0
    kind: str = "buy"            # buy, own or salvage
    price: float | None = None   # NT$, as the list gives it
    link: str = ""
    note: str = ""
    estimate: bool = False
    role: str = "part"           # part, delivery, total, or spare (named, and not counted)

    @property
    def text(self) -> str:
        return f"{self.name}. {self.note}"


@dataclass
class Papers:
    folder: Path
    lines: list[Line] = field(default_factory=list)
    steps: str = ""                  # what the builder follows, in order
    steps_file: str = ""
    parts_of_steps: list[tuple[str, int]] = field(default_factory=list)  # (file, its first line in ``steps``)
    texts: dict[str, str] = field(default_factory=dict)
    wiring: list[dict[str, str]] = field(default_factory=list)
    models: list[Path] = field(default_factory=list)
    sketches: list[Path] = field(default_factory=list)
    files: list[str] = field(default_factory=list)
    whole_lines: bool = False        # a line's price is for its whole quantity, not for one

    def at(self, line: int) -> str:
        """Where a line of ``steps`` stands."""
        name, first = next(((n, a) for n, a in reversed(self.parts_of_steps) if a <= line), (self.steps_file, 1))
        return f"{name}:{line - first + 1}"

    def bought(self) -> list[Line]:
        return [q for q in self.lines if q.kind == "buy" and q.role == "part"]

    @property
    def all_text(self) -> str:
        return "\n".join([self.steps, *(t for n, t in self.texts.items() if n != self.steps_file)])


def _num(v: Any) -> float | None:
    m = re.search(r"\d+(?:\.\d+)?", str(v).replace(",", "")) if v not in (None, "") else None
    return float(m[0]) if m else None


def _line(name: str, qty: Any, kind: str, price: Any, link: Any, note: Any, estimate: bool = False) -> Line:
    link, note, name = str(link or "").strip(), str(note or "").strip(), str(name or "").strip()
    count = _num(qty)
    role = "total" if _TOTAL.search(name) else "delivery" if _DELIVERY.search(name) else "spare" if _SPARE.search(name) or count == 0 else "part"
    kind = kind.lower().strip()
    kind = "buy" if kind in ("buy", "new", "used", "bought", "") else "salvage" if kind.startswith("salv") else "own"
    return Line(name, 1.0 if count is None else count, kind, _num(price), link if link.startswith("http") else "", note, estimate or bool(re.search(r"\bestimate", f"{note} {link}", re.I)), role)


def is_delivery(name: str) -> bool:
    """Whether a line of a parts list is what the sending costs."""
    return bool(_DELIVERY.search(str(name or "").strip()))


def _csv(path: Path) -> list[Line]:
    with path.open(encoding="utf-8-sig", errors="replace", newline="") as fh:
        rows = [{str(k or "").strip().lower(): v for k, v in r.items()} for r in csv.DictReader(fh)]
    get = lambda r, *names: next((r[n] for n in names if r.get(n) not in (None, "")), "")  # noqa: E731
    return [_line(get(r, "name", "item", "part"), get(r, "qty", "quantity"), get(r, "from", "origin", "source"), get(r, "price_ntd", "unit_price_ntd", "price"), get(r, "link", "url"), get(r, "note", "notes"))
            for r in rows if get(r, "name", "item", "part")]


def _machine(bom: list[Any]) -> list[Line]:
    out = []
    for q in bom:
        if isinstance(q, dict):
            link = re.search(r"https?://[^\s;,)\"'<>]+", str(q.get("source") or ""))
            usd = q.get("unit_usd", q.get("price_usd"))
            price = q.get("unit_price_ntd") if q.get("unit_price_ntd") is not None else usd * 32 if isinstance(usd, (int, float)) else None
            out.append(_line(q.get("item") or q.get("description") or q.get("name") or q.get("part_number"), q.get("qty", 1), "own" if q.get("owned") else str(q.get("origin") or "new"), price, link[0] if link else "",
                             " ".join(str(q[k]) for k in ("part_number", "note", "estimate_why") if q.get(k)), q.get("price_basis") == "estimate"))
    return out


def _project(parts: list[Any]) -> list[Line]:
    return [_line(q.get("name"), q.get("qty", 1), str(q.get("from") or "buy"), q.get("unit_ntd"), q.get("link"), q.get("note"), q.get("price") == "estimate") for q in parts if isinstance(q, dict)]


def _json(path: Path) -> dict[str, Any]:
    try:
        got = json.loads(path.read_text(encoding="utf-8"))
        return got if isinstance(got, dict) else {}
    except (OSError, ValueError):
        return {}


def _per_line(lines: list[Line]) -> bool:
    """Whether the prices are for whole lines: the list says so, or only so does it come to its own total."""
    if any(re.search(r"prices? (?:are|is) for (?:the )?whole", q.text, re.I) for q in lines):
        return True
    total = next((q.price for q in lines if q.role == "total" and q.price), None)
    counted = [q for q in lines if q.role in ("part", "delivery") and q.kind == "buy" and q.price]
    if total is None:
        return False
    each, whole = sum(q.price * q.qty for q in counted), sum(q.price for q in counted)
    return abs(whole - total) <= 1.5 and abs(each - total) > 1.5


def load(folder: Path | str) -> Papers:
    folder = Path(folder).expanduser().resolve()
    design = folder / "design" if (folder / "design").is_dir() and not (folder / "parts.csv").is_file() else folder
    out = Papers(design)
    for p in sorted(design.rglob("*")):
        rel = p.relative_to(design)
        if not p.is_file() or set(rel.parts[:-1]) & _SKIP or any(s.startswith(".") for s in rel.parts):
            continue
        out.files.append(rel.as_posix())
        kind = p.suffix.lower()
        if kind in _TEXT and p.stat().st_size < 400_000 and "firmware" not in rel.parts[:-1] and not re.search(r"_v\d+\.", p.name):
            out.texts[rel.as_posix()] = p.read_text(encoding="utf-8", errors="replace")
        elif kind in (".step", ".stp"):
            out.models.append(p)
        elif kind == ".ino":
            out.sketches.append(p)
    if design.name == "design":
        folder = design.parent
    if design != folder and (folder / "GUIDE.md").is_file():  # the guide a person works from may stand beside the design
        out.texts["GUIDE.md"] = (folder / "GUIDE.md").read_text(encoding="utf-8", errors="replace")
        out.files += [f.relative_to(folder).as_posix() for f in folder.glob("*/*") if f.is_file() and f.parent.name not in _SKIP] + ["GUIDE.md"]
    if (design / "parts.csv").is_file():
        out.lines = _csv(design / "parts.csv")
    elif bom := (mj := _json(design / "machine.json")).get("bom") or mj.get("bom_lines"):
        out.lines = _machine(bom if isinstance(bom, list) else [])
    else:
        project = _json(design / "project.json") or _json(folder / "project.json")
        out.lines = _project(project.get("parts") or [])
        if not any(n in out.texts for n in STEPS) and isinstance(project.get("steps"), list):
            out.steps = "\n".join(f"{i}. " + (s if isinstance(s, str) else " ".join(str(v) for v in s.values() if isinstance(v, str))) for i, s in enumerate(project["steps"], 1))
            out.steps_file = "project.json"
    if (design / "wiring.csv").is_file():
        with (design / "wiring.csv").open(encoding="utf-8-sig", errors="replace", newline="") as fh:
            out.wiring = [{str(k or ""): str(v or "") for k, v in r.items()} for r in csv.DictReader(fh)]
    if not out.steps:
        found = [n for n in STEPS if n in out.texts]
        for n in found[:2]:
            out.parts_of_steps.append((n, out.steps.count("\n") + 1))
            out.steps += out.texts[n].rstrip("\n") + "\n\n"
        out.steps_file = found[0] if found else ""
    out.whole_lines = _per_line(out.lines)
    return out


def sentences(text: str) -> list[tuple[int, str]]:
    """(line number, sentence): a table row and a list item are one each."""
    out = []
    for i, line in enumerate(text.splitlines(), 1):
        if not line.strip() or re.fullmatch(r"[\s|:#-]+", line):
            continue
        if line.lstrip().startswith("|"):
            out.append((i, line.strip()))
        else:
            out += [(i, s.strip()) for s in re.split(r"(?<=[.!?:;])\s+(?=[A-Z0-9\"*`])", line) if s.strip()]
    return out
