"""What a project's files say, as one text for an assistant that cannot open them.

"Ask an AI about it" promised the files and handed over their names (24 Dec 2026). Here is their content: the papers, the parts list, the program and the circuit
files, the most telling first, cut to what a question can carry. Models, pictures and boards are named and not given. Nothing of this computer goes along: paths
become file names, addresses of people are taken out, and a file that looks like it holds a key is left out.
"""
from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

MOST, EACH = 60_000, 16_000
_TEXT = (".md", ".txt", ".json", ".ino", ".cpp", ".c", ".h", ".py", ".st", ".cir", ".net", ".csv")
_FIRST = ("project.json", "machine.json", "assembly.md", "decisions.md", "test_procedure.md", "design.md", "guide.md", "notes.md")
_NOT = re.compile(r"\.(?:parts|spec|kinematics)\.json$|(?:^|/)(?:node_modules|__pycache__|\.view|pictures)/|price_(?:answers|checks)\.json$", re.I)
_PATH = re.compile(r"(?:file://)?(?:~|/(?:home|Users|root|mnt|media|tmp|var|opt|srv|run))/[^\s\"'`)\]<>,;]*|\b[A-Z]:\\\\?[^\s\"'`)\]<>,;]*")
_MAIL = re.compile(r"[\w.+-]+@[\w-]+\.[\w.]+")
_KEY = re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY|\b(?:sk-[A-Za-z0-9_-]{16,}|gh[pousr]_[A-Za-z0-9]{20,}|AIza[0-9A-Za-z_-]{30,}|xox[abp]-[0-9A-Za-z-]{10,}|AKIA[0-9A-Z]{16})\b"
                  r"|(?:api[_-]?key|secret|passw(?:or)?d|token)\s*[\"']?\s*[:=]\s*[\"'][^\"'\s]{8,}", re.I)


def clean(text: str) -> str:
    """The text without where things lie on this computer and without anybody's address."""
    short = lambda m: name if (name := re.split(r"[\\/]", m[0].rstrip("/\\."))[-1]) and "." in name else "(a folder on this computer)"  # noqa: E731
    return _MAIL.sub("(an address)", _PATH.sub(short, text))


def _machine(text: str) -> str:
    """A machine.json without what only HS's own tools read, one part to a line."""
    try:
        data = json.loads(text)
    except ValueError:
        return text
    if not isinstance(data, dict) or not isinstance(data.get("bom") or data.get("parts"), list):
        return text
    keep = ("item", "name", "part_number", "qty", "unit_price_ntd", "unit_ntd", "price_basis", "price", "estimate_why", "origin", "from", "owned", "donor", "source", "link", "note", "rated", "draws", "feeds")
    key = "bom" if isinstance(data.get("bom"), list) else "parts"
    rows = [json.dumps({k: v for k, v in x.items() if k in keep and v not in (None, "")}, ensure_ascii=False) if isinstance(x, dict) else str(x) for x in data[key]]
    rest = {k: v for k, v in data.items() if k not in (key, "pictures", "models", "docs")}
    return "Parts:\n" + "\n".join(rows) + "\nThe rest:\n" + json.dumps(rest, ensure_ascii=False, indent=1)


def _rank(rel: str) -> tuple[int, int, str]:
    name = rel.rsplit("/", 1)[-1].lower()
    if name in _FIRST:
        return 0, _FIRST.index(name), rel
    return ({".ino": 1, ".cpp": 1, ".st": 1, ".py": 1, ".md": 2, ".cir": 3}.get(Path(name).suffix, 4)), 0, rel


def contents(state: dict[str, Any], most: int = MOST) -> dict[str, Any]:
    """{text, given: [paths], cut: [paths], left_out: [paths]}."""
    from .builds import files

    job = Path(state["job_dir"])
    if state.get("state") == "running" and (job / "draft/design").is_dir():
        job = job / "draft"
    out: dict[str, Any] = {"given": [], "cut": [], "left_out": []}
    parts, room = [], most
    for rel in sorted((f["path"] for f in files(job)), key=_rank):
        path = job / rel
        if path.suffix.lower() not in _TEXT or _NOT.search(rel) or path.stat().st_size > 2_000_000:
            out["left_out"].append(rel)
            continue
        text = path.read_text(encoding="utf-8", errors="replace")
        if _KEY.search(text) or "\x00" in text or room < 400:
            out["left_out"].append(rel)
            continue
        text = clean(_machine(text) if path.name in ("machine.json", "project.json") else text).strip()
        most_here = min(EACH, room - 100)
        if len(text) > most_here:
            text = text[:most_here] + "\n[cut here; the file goes on]"
            out["cut"].append(rel)
        parts.append(f"=== {rel} ===\n{text}")
        room -= len(parts[-1]) + 2
        out["given"].append(rel)
    return out | {"text": "\n\n".join(parts)}
