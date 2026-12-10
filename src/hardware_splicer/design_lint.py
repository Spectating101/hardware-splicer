"""Check a board design JSON before the pipeline runs it, with answers an author can act on.

``component_board_pipeline`` stops at the first thing it cannot build. An agent writing a design from a brief names
symbols, footprints and pin numbers from memory, so the first failures are almost always a library name that does not
exist or a pin that the symbol numbers differently. ``lint`` reports all of them at once, each with the nearest real
names or the symbol's actual pins, then runs the schematic stage (pin coverage, KiCad's read-back netlist, ERC).

    PYTHONPATH=src python -m hardware_splicer.design_lint design.json [--out DIR]

Parts without ``sch_xy`` are laid out on a grid, so an author need not place schematic symbols by hand.
"""
from __future__ import annotations

import argparse
import difflib
import json
import re
import sys
import tempfile
from pathlib import Path
from typing import Any

from . import component_board_pipeline as cbp
from . import kicad_component_board as kb


def grid_schematic(spec: dict[str, Any], pitch: float = 38.1, columns: int = 6) -> dict[str, Any]:
    """The same design with every part that has no ``sch_xy`` put on a grid clear of the placed ones."""
    parts, free = [], 0
    top = max((p["sch_xy"][1] for p in spec["parts"] if p.get("sch_xy")), default=0) + pitch
    for part in spec["parts"]:
        if not part.get("sch_xy"):
            part = {**part, "sch_xy": [50.8 + (free % columns) * pitch, top + (free // columns) * pitch]}
            free += 1
        parts.append(part)
    return {**spec, "parts": parts}


def _near(name: str, names: list[str], n: int = 6) -> list[str]:
    low = {x.lower(): x for x in names}
    hits = difflib.get_close_matches(name.lower(), list(low), n=n, cutoff=0.5)
    hits += [k for k in low if name.lower() in k and k not in hits][: n - len(hits)]
    return [low[h] for h in hits]


def _symbol_problem(lib_id: str) -> str | None:
    lib, _, name = lib_id.partition(":")
    path = kb.library_path(lib)
    if not path.is_file():
        libs = sorted(p.stem for p in kb.symbol_dir().glob("*.kicad_sym")) + sorted(kb._EXTRA_LIBS)
        return f"symbol library '{lib}' does not exist; nearest: {_near(lib, libs)}"
    symbols = kb._library(lib)
    if name not in symbols:
        return f"symbol '{name}' is not in library '{lib}'; nearest there: {_near(name, list(symbols))}"
    return None


def _footprint_problem(footprint: str) -> str | None:
    lib, _, name = footprint.partition(":")
    folder = kb.footprint_dir() / f"{lib}.pretty"
    if not folder.is_dir():
        libs = sorted(p.stem for p in kb.footprint_dir().glob("*.pretty"))
        return f"footprint library '{lib}' does not exist; nearest: {_near(lib, libs)}"
    if not (folder / f"{name}.kicad_mod").is_file():
        return f"footprint '{name}' is not in '{lib}'; nearest there: {_near(name, sorted(p.stem for p in folder.glob('*.kicad_mod')))}"
    return None


def _pad_problem(footprint: str, pins: dict[str, str]) -> str | None:
    """Symbol pin numbers the footprint has no pad for: the part would be built with those pins unconnected."""
    lib, _, name = footprint.partition(":")
    text = (kb.footprint_dir() / f"{lib}.pretty" / f"{name}.kicad_mod").read_text(encoding="utf-8")
    pads = set(re.findall(r'\(pad\s+"?([^"\s)]*)"?\s', text))
    missing = sorted(set(pins) - pads, key=lambda n: (len(n), n))
    if not missing:
        return None
    return (f"symbol pins {', '.join(f'{n}={pins[n]}' for n in missing)} have no pad in footprint '{name}' "
            f"(pads: {', '.join(sorted(pads - {''}, key=lambda n: (len(n), n)))}); use a symbol whose pin numbers match the package")


def lint(spec: dict[str, Any], out: Path | None = None) -> dict[str, Any]:
    problems: list[str] = []
    for key in ("name", "parts", "nets"):
        if key not in spec:
            problems.append(f"design has no '{key}'")
    if problems:
        return {"ok": False, "problems": problems}
    for name, path in (spec.get("symbol_libs") or {}).items():
        try:
            kb.register_symbol_library(name, path)
        except FileNotFoundError as exc:
            problems.append(str(exc))
    refs: dict[str, dict[str, str]] = {}
    for part in spec["parts"]:
        ref = part.get("ref", "?")
        if ref in refs:
            problems.append(f"{ref}: reference used twice")
        bad = _symbol_problem(part.get("lib_id", ""))
        if bad:
            problems.append(f"{ref}: {bad}")
            continue
        refs[ref] = {p.number: p.name for p in kb.symbol_pins(kb.library_symbol(part["lib_id"]))}
        if not part.get("footprint"):
            problems.append(f"{ref}: no footprint")
        elif bad := _footprint_problem(part["footprint"]) or _pad_problem(part["footprint"], refs[ref]):
            problems.append(f"{ref}: {bad}")
    wrong: dict[str, list[str]] = {}
    for net, ends in list(spec["nets"].items()) + [("(unused)", spec.get("unused") or [])]:
        for end in ends:
            ref, _, pin = end.partition(".")
            if ref not in refs:
                if not any(p.get("ref") == ref for p in spec["parts"]):
                    problems.append(f"net {net}: {end} names a part that is not in 'parts'")
            elif pin not in refs[ref]:
                wrong.setdefault(ref, []).append(f"{end} (net {net})")
    for ref, ends in wrong.items():
        pins = ", ".join(f"{n}={name}" for n, name in sorted(refs[ref].items(), key=lambda kv: (len(kv[0]), kv[0])))
        problems.append(f"{ref}: no such pin: {', '.join(ends)}. Endpoints use pin NUMBERS; this symbol has {pins}")
    if problems:
        return {"ok": False, "stage": "names", "problems": problems}
    with tempfile.TemporaryDirectory() as tmp:
        stage = cbp.schematic_stage(cbp.design_from_json(grid_schematic(spec)), Path(out or tmp))
    stage.pop("readback", None)
    return {"ok": stage["ok"], "stage": "schematic", "problems": stage["problems"], "erc": stage.get("erc"),
            "pins": (stage.get("coverage") or {}).get("pins")}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("design")
    parser.add_argument("--out", help="keep the schematic and ERC report here")
    args = parser.parse_args(argv)
    result = lint(json.loads(Path(args.design).read_text()), Path(args.out) if args.out else None)
    print(json.dumps(result, indent=1))
    return 0 if result["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
