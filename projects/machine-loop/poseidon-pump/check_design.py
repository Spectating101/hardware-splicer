"""Shape check for a machine-loop design folder (standard library only).

Usage: python3 check_design.py <design_dir>

Checks that machine.json has every section, that every requirement in the brief is answered, that the files it
names exist and parse, and that its costs add up. It does not judge whether the design works; HS's own checks do
that afterwards.
"""
from __future__ import annotations

import json
import py_compile
import sys
from pathlib import Path

SECTIONS = ("requirements", "architecture", "calculations", "parts", "printed_parts", "assembly", "electrical",
            "firmware", "host", "costs", "assembly_steps", "risks")
REQUIREMENTS = [f"R{i}" for i in range(1, 9)]
LOAD_KEYS = ("description", "force_n", "clamp_at_mm", "load_at_mm", "direction")


def check(folder: Path) -> list[str]:
    problems: list[str] = []
    spec_path = folder / "machine.json"
    if not spec_path.is_file():
        return [f"{spec_path} is missing"]
    try:
        spec = json.loads(spec_path.read_text())
    except json.JSONDecodeError as exc:
        return [f"machine.json does not parse: {exc}"]
    for key in SECTIONS:
        if key not in spec:
            problems.append(f"machine.json has no '{key}' section")
    ids = {r.get("id") for r in spec.get("requirements", [])}
    for rid in REQUIREMENTS:
        if rid not in ids:
            problems.append(f"requirement {rid} is not answered in 'requirements'")
    for r in spec.get("requirements", []):
        if not str(r.get("how_met", "")).strip():
            problems.append(f"requirement {r.get('id')} has no 'how_met'")
    for c in spec.get("calculations", []):
        for key in ("name", "formula", "inputs", "result", "unit"):
            if key not in c:
                problems.append(f"calculation {c.get('name', '?')} has no '{key}'")
    total = 0.0
    for p in spec.get("parts", []):
        for key in ("ref", "name", "spec", "qty_per_pump", "qty_shared", "unit_price_usd", "source"):
            if key not in p:
                problems.append(f"part {p.get('ref', '?')} has no '{key}'")
        try:
            total += float(p.get("unit_price_usd", 0)) * (3 * float(p.get("qty_per_pump", 0))
                                                          + float(p.get("qty_shared", 0)))
        except (TypeError, ValueError):
            problems.append(f"part {p.get('ref', '?')} has a non-numeric price or quantity")
    stated = (spec.get("costs") or {}).get("three_pumps_total_usd")
    if not isinstance(stated, (int, float)):
        problems.append("costs.three_pumps_total_usd is missing or not a number")
    elif abs(stated - total) > max(1.0, 0.02 * total):
        problems.append(f"costs.three_pumps_total_usd {stated} does not match the parts list ({total:.2f})")
    for part in spec.get("printed_parts", []):
        step = part.get("step", "")
        if not step.startswith("cad/out/") or not step.endswith(".step"):
            problems.append(f"printed part {part.get('name')} step path must be cad/out/<name>.step")
        for load in part.get("loads", []):
            for key in LOAD_KEYS:
                if key not in load:
                    problems.append(f"printed part {part.get('name')} load has no '{key}'")
    for rel in ("cad/pump_cad.py", (spec.get("host") or {}).get("program", "host/pump_host.py")):
        path = folder / rel
        if not path.is_file():
            problems.append(f"{rel} is missing")
            continue
        try:
            py_compile.compile(str(path), doraise=True)
        except py_compile.PyCompileError as exc:
            problems.append(f"{rel} does not compile: {exc.msg}")
    sketch = (spec.get("firmware") or {}).get("sketch", "")
    if not sketch or not (folder / sketch).is_file() or (folder / sketch).stat().st_size < 200:
        problems.append(f"firmware sketch '{sketch}' is missing or empty")
    if not (spec.get("firmware") or {}).get("fqbn"):
        problems.append("firmware.fqbn (arduino-cli board id) is missing")
    return problems


if __name__ == "__main__":
    found = check(Path(sys.argv[1]))
    for line in found:
        print("PROBLEM:", line)
    print("ok" if not found else f"{len(found)} problem(s)")
    sys.exit(1 if found else 0)
