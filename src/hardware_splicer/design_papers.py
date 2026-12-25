"""One view of a design's papers, however its designer wrote them down, and where each fact comes from.

HS's own designs have ``machine.json`` with ``assembly.md``; a person or another agent hands over ``parts.csv`` with ``STEPS.md``, or a project page.
The page, the joins, the live look, the wiring check and the check before buying ask here, so that they speak of one design. A table of wires counts only
in a paper that a builder follows: the wires of a design that was turned down once stood on the page of the one that was made (25 Dec 2026).
"""
from __future__ import annotations

import csv
import json
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

STEPS = ("STEPS.md", "GUIDE.md", "BUILD.md", "assembly.md", "test_procedure.md")
HARNESS = "harness.json"  # a wire list in the form of ``wiring_harness``
STAGE = "stage.glb"      # the model that the page shows coming together; the design's own models stand in its papers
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
    machine: dict[str, Any] = field(default_factory=dict)   # machine.json
    project: dict[str, Any] = field(default_factory=dict)   # project.json, which may stand one folder further out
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
    def parts(self) -> list[Any]:
        """The parts list as its designer wrote it."""
        return self.machine.get("bom") or self.machine.get("bom_lines") or self.project.get("parts") or [{"item": q.name, "note": q.note, "qty": q.qty} for q in self.lines]

    def numbered(self) -> dict[str, tuple[dict[str, Any], Line]]:
        """{the number of a line of the parts list: (the line as its designer wrote it, the same in one form)}. A line without a number is not among them."""
        read = _machine if self.machine.get("bom") or self.machine.get("bom_lines") else _project
        return {str(n): (q, read([q])[0]) for q in self.parts if isinstance(q, dict) and (n := q.get("part_number") or q.get("number"))}

    def connections(self) -> tuple[list[dict[str, Any]], str | None]:
        """The connections the design writes down, and where they stand: its own list, wiring.csv, its wire list, then the tables of what a builder follows."""
        for doc in (self.machine, self.project):
            if isinstance(doc.get("connections"), list) and doc["connections"]:
                return [c for c in doc["connections"] if isinstance(c, dict)], "connections"
        if rows := [r for q in self.wiring if (r := {k.strip().lower(): v for k, v in q.items()}).get("from") and r.get("to")]:
            return rows, "wiring.csv"
        wires, at = harness(self.folder)
        if wires:
            return _of_harness(wires), at
        for names in (STEPS, ("DESIGN.md",)):
            if found := {n: rows for n in names if (rows := tables(self.texts.get(n, "")))}:
                return [c for rows in found.values() for c in rows], f"the table in {', '.join(found)}"
        return [], None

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


def home(folder: Path | str) -> Path:
    """Where the design of a project lies: in its ``design``, one folder further in where a whole job was brought into the app, or in the folder itself."""
    folder = Path(folder)
    if not (folder / "parts.csv").is_file():
        for at in (folder / "design", folder / "design/design", folder):
            if (at / "machine.json").is_file():
                return at
        if (folder / "design").is_dir():
            return folder / "design"
    return folder


def files(design: Path) -> list[Path]:
    """The files of a design: no hidden ones, and none of the folders with older versions and what others said about it."""
    return [p for p in sorted(design.rglob("*")) if p.is_file() and not set((rel := p.relative_to(design)).parts[:-1]) & _SKIP and not any(s.startswith(".") for s in rel.parts)]


def machine(folder: Path | str) -> dict[str, Any]:
    """A project's machine.json, empty where it has none."""
    return _json(home(folder) / "machine.json")


def harness(folder: Path | str) -> tuple[dict[str, Any], str | None]:
    """(a project's wire list, the file it stands in), or nothing."""
    top = home(folder)
    for at in (p for p in files(top) if p.name == HARNESS):
        said = _json(at)
        said = said["specification"] if isinstance(said.get("specification"), dict) else said
        if isinstance(said.get("endpoints"), list) and said.get("wires"):
            return said, at.relative_to(top).as_posix()
    return {}, None


def _of_harness(said: dict[str, Any]) -> list[dict[str, str]]:
    """The wires of a wire list as connections: each end by the number its part has in the parts list, and by its own name too where several are of one kind."""
    called = {e.get("endpoint_id"): str(e.get("material_id") or e.get("endpoint_id")) for e in said["endpoints"] if isinstance(e, dict)}
    kinds = list(called.values())

    def end(at: Any) -> str:
        who = at.get("endpoint_id") if isinstance(at, dict) else None
        return " ".join([called[who], *([str(who)] if kinds.count(called[who]) > 1 else []), str(at.get("pin_id") or "")]) if who in called else ""
    rows = [{"from": end(w.get("start")), "to": end(w.get("end"))} for w in said["wires"] if isinstance(w, dict)]
    return [r for r in rows if r["from"] and r["to"]]


def tables(text: str) -> list[dict[str, str]]:
    """The connections of every table in a text that has the columns From and To."""
    out, head = [], None
    lines = text.splitlines()
    for i, line in enumerate(lines):
        if not line.strip().startswith("|"):
            head = None
            continue
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if head is None:
            low = [c.lower() for c in cells]
            head = low if i + 1 < len(lines) and re.fullmatch(r"[\s|:-]+", lines[i + 1]) else []
            continue
        if re.fullmatch(r"[\s|:-]+", line) or "from" not in head or "to" not in head or len(cells) < len(head):
            continue
        row = dict(zip(head, cells))
        out.append({"from": row["from"], "to": row["to"], **({"net": row["net"]} if row.get("net") else {})})
    return out


def load(folder: Path | str) -> Papers:
    design = home(Path(folder).expanduser().resolve())
    out = Papers(design, machine=_json(design / "machine.json"))
    for p in files(design):
        rel = p.relative_to(design)
        out.files.append(rel.as_posix())
        kind = p.suffix.lower()
        if kind in _TEXT and p.stat().st_size < 400_000 and "firmware" not in rel.parts[:-1] and not re.search(r"_v\d+\.", p.name):
            out.texts[rel.as_posix()] = p.read_text(encoding="utf-8", errors="replace")
        elif kind in (".step", ".stp"):
            out.models.append(p)
        elif kind == ".ino":
            out.sketches.append(p)
    folder = design.parent if design.name == "design" else design
    out.project = _json(design / "project.json") or _json(folder / "project.json")
    if design != folder and (folder / "GUIDE.md").is_file():  # the guide a person works from may stand beside the design
        out.texts["GUIDE.md"] = (folder / "GUIDE.md").read_text(encoding="utf-8", errors="replace")
        out.files += [f.relative_to(folder).as_posix() for f in folder.glob("*/*") if f.is_file() and f.parent.name not in _SKIP] + ["GUIDE.md"]
    if (design / "parts.csv").is_file():
        out.lines = _csv(design / "parts.csv")
    elif bom := out.machine.get("bom") or out.machine.get("bom_lines"):
        out.lines = _machine(bom if isinstance(bom, list) else [])
    else:
        out.lines = _project(out.project.get("parts") or [])
        if not any(n in out.texts for n in STEPS) and isinstance(out.project.get("steps"), list):
            out.steps = "\n".join(f"{i}. " + (s if isinstance(s, str) else " ".join(str(v) for v in s.values() if isinstance(v, str))) for i, s in enumerate(out.project["steps"], 1))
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


def so_far(folder: Path | str) -> tuple[list[str], list[str]]:
    """What there is of a design, and what every design comes to and this one has not got yet, in a few words each. By its papers, whatever they say."""
    p = load(folder)
    n, program, steps = len(p.parts), any("firmware" in Path(f).parts[:-1] for f in p.files), any(s in p.texts for s in STEPS if s != "test_procedure.md") or bool(p.project.get("steps"))
    has = [w for w, there in ((f"{n} part{'' if n == 1 else 's'}", n), ("the wiring", p.connections()[0]), ("a program", program), ("a 3D model", p.models), ("the building steps", steps)) if there]
    lacks = [w for w, there in (("a parts list", n), ("a program", program or not p.machine.get("controller")), ("a 3D model", p.models), ("the building steps", steps), ("what to measure first", "test_procedure.md" in p.texts)) if not there]
    return has, lacks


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
