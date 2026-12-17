"""Compile an Arduino sketch with arduino-cli and report whether it builds and how much flash and RAM it uses.

    python -m hardware_splicer.firmware_compile path/to/sketch.ino --fqbn arduino:avr:uno

HS writes and reviews firmware but, until this module, never compiled any. arduino-cli (Apache-2.0 for the CLI,
cores under their own licences) runs as a separate program from ``HARDWARE_SPLICER_ARDUINO_CLI`` (default: ``arduino-cli/`` in
``HARDWARE_SPLICER_TOOLS_DIR``), with its own config file beside it so cores and libraries stay out of the user's Arduino folders. The check
installs nothing: a core or library the sketch needs and the tools folder lacks is reported, not fetched.

A sketch that compiles is not proof the firmware works: it only rules out syntax, missing symbols and a build that does
not fit the board.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any

SCHEMA = "hardware_splicer.firmware_compile.v1"
RAM_WARN = 0.75  # an AVR with globals over 75% of RAM leaves little for the stack; the IDE warns from about this point


def cli_path() -> Path | None:
    env = os.environ.get("HARDWARE_SPLICER_ARDUINO_CLI")
    tools = os.environ.get("HARDWARE_SPLICER_TOOLS_DIR")
    cands = [Path(env)] if env else []
    cands += [Path(tools) / "arduino-cli" / "arduino-cli"] if tools else []
    cands += [Path(shutil.which("arduino-cli") or "/nonexistent")]
    for cand in cands:
        if cand.is_file() and os.access(cand, os.X_OK):
            return cand
    return None


def _config(cli: Path) -> list[str]:
    cfg = cli.parent / "arduino-cli.yaml"
    return ["--config-file", str(cfg)] if cfg.is_file() else []


def _usage(text: str) -> dict[str, Any]:
    out: dict[str, Any] = {}
    flash = re.search(r"Sketch uses (\d+) bytes \((\d+)%\) of program storage space\. Maximum is (\d+)", text)
    ram = re.search(r"Global variables use (\d+) bytes \((\d+)%\) of dynamic memory.*?Maximum is (\d+)", text, re.S)
    if flash:
        out["flash_bytes"], out["flash_max"] = int(flash[1]), int(flash[3])
        out["flash_share"] = round(int(flash[1]) / int(flash[3]), 3)
    if ram:
        out["ram_bytes"], out["ram_max"] = int(ram[1]), int(ram[3])
        out["ram_share"] = round(int(ram[1]) / int(ram[3]), 3)
    return out


def compile_sketch(sketch: Path | str, fqbn: str, *, timeout_s: int = 300) -> dict[str, Any]:
    """Build ``sketch`` (a .ino file or its folder) for ``fqbn``. The folder is copied so its name matches the .ino."""
    cli = cli_path()
    if cli is None:
        return {"schema": SCHEMA, "ok": False, "compiled": False,
                "problems": ["arduino-cli not found: set HARDWARE_SPLICER_ARDUINO_CLI"]}
    sketch = Path(sketch)
    ino = sketch if sketch.suffix == ".ino" else next(iter(sorted(sketch.glob("*.ino"))), None)
    if ino is None or not ino.is_file():
        return {"schema": SCHEMA, "ok": False, "compiled": False, "problems": [f"no .ino sketch at {sketch}"]}
    with tempfile.TemporaryDirectory(prefix="hs_fw_") as tmp:
        work = Path(tmp) / ino.stem
        shutil.copytree(ino.parent, work)
        proc = subprocess.run([str(cli), *_config(cli), "compile", "--fqbn", fqbn, str(work)],
                              capture_output=True, text=True, timeout=timeout_s)
    text = proc.stdout + proc.stderr
    errors = [ln.replace(str(work), ino.stem) for ln in text.splitlines() if re.search(r"error:|Error|not found", ln)]
    result: dict[str, Any] = {"schema": SCHEMA, "fqbn": fqbn, "sketch": str(ino), "compiled": proc.returncode == 0,
                              **_usage(text), "errors": errors[:40]}
    problems, warnings = [], []
    if proc.returncode != 0:
        missing_core = re.search(r"[Pp]latform '([^']+)' not found", text)
        missing_lib = re.findall(r"fatal error: ([\w./]+\.h): No such file", text)
        if missing_core:
            problems.append(f"the {missing_core[1]} core is not installed in the HS tools folder")
        for header in sorted(set(missing_lib)):
            problems.append(f"{header} not found: the library that provides it is not installed (HS installs nothing)")
        if not problems:
            problems.append(f"does not compile: {errors[0] if errors else text.strip().splitlines()[-1:]}")
    if result.get("ram_share", 0) > RAM_WARN:
        warnings.append(f"globals use {result['ram_share']:.0%} of RAM, leaving {result['ram_max'] - result['ram_bytes']} "
                        "bytes for the stack and locals")
    result.update({"ok": not problems, "problems": problems, "warnings": warnings,
                   "claim_boundary": "Compiles for the named board; not run on hardware or in an emulator."})
    return result


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("sketch", type=Path)
    ap.add_argument("--fqbn", required=True)
    ns = ap.parse_args(argv)
    res = compile_sketch(ns.sketch, ns.fqbn)
    print(json.dumps(res, indent=2))
    return 0 if res["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
