#!/usr/bin/env python3
"""Parse ``docs/DATA_SOURCES.md`` tables into ``src/hardware_splicer/data/data_sources.json``.

Verifies that every source name referenced by ``examples/source_router/eval_queries_20261210.json``
exists in the generated catalogue, failing loudly if any name is missing.
"""

from __future__ import annotations

import argparse
import json
import re
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_MD_PATH = REPO_ROOT / "docs" / "DATA_SOURCES.md"
DEFAULT_OUT_PATH = REPO_ROOT / "src" / "hardware_splicer" / "data" / "data_sources.json"
DEFAULT_EVAL_PATH = REPO_ROOT / "examples" / "source_router" / "eval_queries_20261210.json"

_URL_RE = re.compile(
    r"(?:https?://)?[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)*\.[A-Za-z]{2,}(?:/[A-Za-z0-9._~/?=&%+-]+)?"
)
_NON_URL_SUFFIXES = frozenset(
    {
        "py",
        "pretty",
        "md",
        "json",
        "txt",
        "pdf",
        "csv",
        "xml",
        "svg",
        "png",
        "zip",
        "stl",
        "step",
        "wrl",
        "kicad_pcb",
        "kicad_sch",
        "kicad_mod",
        "kicad_sym",
    }
)
_SEPARATOR_CELL_RE = re.compile(r"^:?-{2,}:?$")


def extract_name(cell: str) -> str:
    """Apply the catalogue NAME RULE to a table's first cell.

    Take the first cell, remove a leading ``"✓ "``, cut at the first ``" ("``
    if present, and strip whitespace.
    """
    text = cell.strip().removeprefix("✓ ")
    cut = text.find(" (")
    if cut != -1:
        text = text[:cut]
    return text.strip()


def extract_urls(cell: str) -> list[str]:
    """Return unique domains or domain/paths found in the first cell."""
    urls: list[str] = []
    seen: set[str] = set()
    for match in _URL_RE.finditer(cell):
        candidate = match.group(0).rstrip(".,;:)")
        has_scheme = candidate.startswith(("http://", "https://"))
        bare = candidate.split("://", 1)[1] if has_scheme else candidate
        if not has_scheme and "/" not in bare:
            suffix = bare.rsplit(".", 1)[-1].lower()
            if suffix in _NON_URL_SUFFIXES:
                continue
        if candidate not in seen:
            seen.add(candidate)
            urls.append(candidate)
    return urls


def _normalize_header(header: str) -> str:
    key = header.strip().lower().replace("-", "_").replace(" ", "_")
    if key == "license":
        return "licence"
    return key


def _split_table_row(line: str) -> list[str]:
    stripped = line.strip()
    if stripped.startswith("|"):
        stripped = stripped[1:]
    if stripped.endswith("|"):
        stripped = stripped[:-1]
    return [cell.strip() for cell in stripped.split("|")]


def _is_separator_row(cells: list[str]) -> bool:
    return bool(cells) and all(_SEPARATOR_CELL_RE.match(c) for c in cells)


def parse_data_sources_markdown(text: str) -> list[dict[str, Any]]:
    """Parse markdown tables under ``##`` and ``###`` headings into source dicts."""
    entries: list[dict[str, Any]] = []
    group = ""
    subgroup = ""
    headers: list[str] | None = None

    for raw_line in text.splitlines():
        line = raw_line.strip()
        if line.startswith("### "):
            subgroup = line[4:].strip()
            headers = None
            continue
        if line.startswith("## "):
            group = line[3:].strip()
            subgroup = ""
            headers = None
            continue
        if not line.startswith("|"):
            headers = None
            continue

        cells = _split_table_row(line)
        if headers is None:
            headers = [_normalize_header(c) for c in cells]
            continue
        if _is_separator_row(cells):
            continue

        row = {
            headers[idx]: (cells[idx] if idx < len(cells) else "")
            for idx in range(len(headers))
        }
        cell = row.get("source", cells[0] if cells else "")
        if not cell:
            continue

        entries.append(
            {
                "name": extract_name(cell),
                "cell": cell,
                "group": group,
                "subgroup": subgroup,
                "gives": row.get("gives", ""),
                "scale": row.get("scale", ""),
                "access": row.get("access", ""),
                "automated_use": row.get("automated_use", ""),
                "licence": row.get("licence", ""),
                "checked": cell.startswith("✓"),
                "urls": extract_urls(cell),
            }
        )

    return entries


def verify_eval_names(entries: list[dict[str, Any]], eval_path: Path) -> None:
    """Raise ``ValueError`` if any name in ``eval_path`` is missing from ``entries``."""
    known = {entry["name"] for entry in entries}
    eval_items = json.loads(eval_path.read_text(encoding="utf-8"))
    missing: list[str] = []
    for idx, item in enumerate(eval_items):
        best = item.get("best")
        if best and best not in known:
            missing.append(f"query[{idx}] best={best!r}")
        for rel in item.get("relevant", []):
            if rel not in known:
                missing.append(f"query[{idx}] relevant={rel!r}")
    if missing:
        raise ValueError(
            "Eval file references source names not found in parsed data_sources.json:\n  "
            + "\n  ".join(missing)
        )


def build_data_sources_json(
    md_path: Path = DEFAULT_MD_PATH,
    out_path: Path = DEFAULT_OUT_PATH,
    eval_path: Path | None = DEFAULT_EVAL_PATH,
) -> list[dict[str, Any]]:
    """Parse ``md_path``, validate against ``eval_path`` if provided, and write ``out_path``."""
    entries = parse_data_sources_markdown(md_path.read_text(encoding="utf-8"))
    if eval_path is not None:
        verify_eval_names(entries, eval_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(
        json.dumps(entries, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    return entries


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, default=DEFAULT_MD_PATH)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUT_PATH)
    parser.add_argument("--eval", type=Path, default=DEFAULT_EVAL_PATH)
    parser.add_argument("--no-check-eval", action="store_true")
    args = parser.parse_args(argv)

    entries = build_data_sources_json(
        md_path=args.input,
        out_path=args.output,
        eval_path=None if args.no_check_eval else args.eval,
    )
    print(f"Wrote {len(entries)} sources to {args.output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
