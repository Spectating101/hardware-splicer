"""Run AVR firmware in a simulator, type serial commands at set times, and check what its pins do.

    python -m hardware_splicer.firmware_sim spec.json

Compiling proves a sketch builds; this runs it. The sketch is compiled with arduino-cli (``firmware_compile``) and its
ELF runs in simavr (GPL-3.0, https://github.com/buserror/simavr) through a small harness program,
``third_party/simavr_step_harness/step_harness.c``, built separately and found at ``HARDWARE_SPLICER_SIMAVR_HARNESS``
or ``simavr/step_harness`` in ``HARDWARE_SPLICER_TOOLS_DIR``. HS runs the harness as a separate program.

The harness sends each script line over the simulated UART at its time and records every change on the pins named.
``expect`` rows then compare pin activity with what the design says should happen:

* ``{"pin": "step0", "from_s": 1, "to_s": 3, "rate_hz": 247.7, "tolerance": 0.01}``: rising edges per second in the
  window (a stepper's step rate);
* ``{"pin": "step0", "from_s": 0.5, "to_s": 2, "rises": 178}``: an exact count (a volume limit);
* ``{"pin": "en", "at_s": 0.4, "level": 0}``: the pin's level at a time;
* ``{"uart_contains": "OK RUN 0"}``: the firmware's reply.

``min_high_us`` checks every recorded pulse on a pin is at least that long (a driver's minimum step pulse).

The simulator models the CPU, timers, ports and UART of the chip, not the board around it: a passing run says the
firmware drives its pins as intended, not that the motor turns.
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

from . import firmware_compile

SCHEMA = "hardware_splicer.firmware_sim.v1"
BOARDS = {"arduino:avr:uno": ("atmega328p", 16_000_000), "arduino:avr:nano": ("atmega328p", 16_000_000),
          "arduino:avr:mega": ("atmega2560", 16_000_000), "arduino:avr:leonardo": ("atmega32u4", 16_000_000)}
PIN_RE = re.compile(r"^[A-L][0-7]$")


def harness_path() -> Path | None:
    env = os.environ.get("HARDWARE_SPLICER_SIMAVR_HARNESS")
    tools = os.environ.get("HARDWARE_SPLICER_TOOLS_DIR")
    for cand in ([Path(env)] if env else []) + ([Path(tools) / "simavr" / "step_harness"] if tools else []):
        if cand.is_file() and os.access(cand, os.X_OK):
            return cand
    return None


def build_elf(sketch: Path, fqbn: str, out_dir: Path) -> tuple[Path | None, dict[str, Any]]:
    """Compile ``sketch`` for ``fqbn`` and return its ELF (None when it does not build) and the compile result."""
    cli = firmware_compile.cli_path()
    if cli is None:
        return None, {"ok": False, "problems": ["arduino-cli not found: set HARDWARE_SPLICER_ARDUINO_CLI"]}
    ino = sketch if sketch.suffix == ".ino" else next(iter(sorted(sketch.glob("*.ino"))), None)
    if ino is None:
        return None, {"ok": False, "problems": [f"no .ino sketch at {sketch}"]}
    work = out_dir / "sketch" / ino.stem
    shutil.copytree(ino.parent, work)
    proc = subprocess.run([str(cli), *firmware_compile._config(cli), "compile", "--fqbn", fqbn, "--output-dir",
                           str(out_dir / "build"), str(work)], capture_output=True, text=True, timeout=300)
    elf = out_dir / "build" / f"{ino.stem}.ino.elf"
    if proc.returncode != 0 or not elf.is_file():
        lines = (proc.stdout + proc.stderr).strip().splitlines()
        return None, {"ok": False, "problems": [f"does not compile: {lines[-1] if lines else 'no output'}"]}
    return elf, {"ok": True}


def _level_at(states: list[list[float]], t: float, initial: int = 0) -> int:
    level = initial
    for when, value in states:
        if when > t:
            break
        level = int(value)
    return level


def check(run: dict[str, Any], expect: list[dict[str, Any]], min_high_us: dict[str, float] | None = None) -> list[dict]:
    """Compare a harness run with expectations; each row comes back with ``ok`` and what was measured."""
    rows = []
    pins = run.get("pins", {})
    for e in expect:
        row = dict(e)
        if "uart_contains" in e:
            row["ok"] = e["uart_contains"] in run.get("uart", "")
        elif "pin" in e and e["pin"] not in pins:
            row.update(ok=False, measured=f"pin {e['pin']} was not recorded")
        elif "rate_hz" in e or "rises" in e:
            p = pins[e["pin"]]
            if p.get("rises_capped"):
                row.update(ok=False, measured="too many edges recorded to count this window; shorten the run")
            else:
                t0, t1 = float(e.get("from_s", 0)), float(e.get("to_s", run["seconds"]))
                n = sum(1 for t in p["rises"] if t0 <= t < t1)
                if "rate_hz" in e:
                    rate = n / (t1 - t0)
                    tol = float(e.get("tolerance", 0.02))
                    row.update(measured_hz=round(rate, 3), ok=abs(rate - float(e["rate_hz"])) <= tol * float(e["rate_hz"]) + 1 / (t1 - t0))
                else:
                    row.update(measured=n, ok=abs(n - int(e["rises"])) <= int(e.get("slack", 1)))
        elif "level" in e:
            lvl = _level_at(pins[e["pin"]]["states"], float(e["at_s"]))
            row.update(measured=lvl, ok=lvl == int(e["level"]))
        else:
            row.update(ok=False, measured="unknown expectation")
        rows.append(row)
    for name, minimum in (min_high_us or {}).items():
        states = pins.get(name, {}).get("states", [])
        highs = [(b[0] - a[0]) * 1e6 for a, b in zip(states, states[1:]) if a[1] == 1 and b[1] == 0]
        shortest = min(highs) if highs else None
        rows.append({"pin": name, "min_high_us": minimum, "measured_us": round(shortest, 2) if shortest else None,
                     "pulses": len(highs), "ok": bool(highs) and shortest >= float(minimum)})
    return rows


def simulate(spec: dict[str, Any], base: Path | None = None) -> dict[str, Any]:
    """``spec``: sketch, fqbn, seconds, script [[t_s, "line"], ...], pins {name: "D2"}, expect [...], min_high_us {}."""
    base = base or Path.cwd()
    harness = harness_path()
    if harness is None:
        return {"schema": SCHEMA, "ok": False, "problems": ["simavr step harness not found: build "
                "third_party/simavr_step_harness and set HARDWARE_SPLICER_SIMAVR_HARNESS"]}
    fqbn = spec["fqbn"]
    mcu, hz = spec.get("mcu"), spec.get("hz")
    if not mcu or not hz:
        if fqbn not in BOARDS:
            return {"schema": SCHEMA, "ok": False, "problems": [f"give mcu and hz for {fqbn}"]}
        mcu, hz = BOARDS[fqbn]
    pins = dict(spec["pins"])
    bad = [f"{n}={p}" for n, p in pins.items() if not PIN_RE.match(str(p)) or not re.match(r"^\w+$", n)]
    if bad:
        return {"schema": SCHEMA, "ok": False, "problems": [f"pins must be name=PORTbit like step0=D2: {', '.join(bad)}"]}
    sketch = Path(spec["sketch"])
    sketch = sketch if sketch.is_absolute() else base / sketch
    seconds = float(spec.get("seconds", 5))
    with tempfile.TemporaryDirectory(prefix="hs_sim_") as tmp:
        elf, built = build_elf(sketch, fqbn, Path(tmp))
        if elf is None:
            return {"schema": SCHEMA, "ok": False, **built}
        script = Path(tmp) / "script.txt"
        script.write_text("".join(f"{float(t):.6f} {str(line).strip()}\n" for t, line in spec.get("script", [])))
        proc = subprocess.run([str(harness), str(elf), mcu, str(hz), f"{seconds}", str(script),
                               ",".join(f"{n}={p}" for n, p in pins.items())],
                              capture_output=True, text=True, timeout=max(120, int(seconds * 60)))
    if proc.returncode != 0:
        return {"schema": SCHEMA, "ok": False, "problems": [f"simulator failed: {proc.stderr.strip()[-300:]}"]}
    run = json.loads(proc.stdout)
    rows = check(run, spec.get("expect", []), spec.get("min_high_us"))
    summary_pins = {n: {"rise_count": p["rise_count"], "final": p["final"]} for n, p in run["pins"].items()}
    failed = [r for r in rows if not r["ok"]]
    return {"schema": SCHEMA, "fqbn": fqbn, "mcu": mcu, "hz": hz, "seconds": run["seconds"], "uart": run["uart"],
            "pins": summary_pins, "checks": rows, "ok": not failed,
            "problems": [f"expected {json.dumps({k: v for k, v in r.items() if k not in ('ok',)})}" for r in failed],
            "claim_boundary": "Simulated chip (CPU, timers, ports, UART); the board, driver and motor are not modelled."}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("spec", type=Path)
    ns = ap.parse_args(argv)
    res = simulate(json.loads(ns.spec.read_text()), ns.spec.parent)
    print(json.dumps(res, indent=2))
    return 0 if res["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
