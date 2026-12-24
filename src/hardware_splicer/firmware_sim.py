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

A machine's axes can be modelled too (``axes``): each step pulse moves the axis by 1/steps_per_mm in the direction its
DIR pin gives, and an endstop pin reads active while the axis is at or below its position, so homing runs as on the
machine. ``inputs`` drive levels onto input pins from set times (a start button, a part sensor). ``reactions`` model
another device answering the firmware: ``{"in": "C1", "out": "C0", "delay_s": 0.5, "values": [1, 0, 1]}`` means each
time the firmware raises C0, C1 takes the next value after 0.5 s and drops back to 0 when C0 falls (a tester's PASS line
answering START; the last value repeats). ``gates`` model a sensor that sees a load only while the firmware switches it
on: ``{"in": "A0", "out": "D22", "delay_s": 0.2, "demand": [[0, 1], [60, 0]]}`` means A0 reads D22's level AND the
scripted demand (a heater's thermostat), 0.2 s after either changes (a current transformer's relay). A demand value
above 1 is the seconds of switched-on time the load needs before its thermostat opens (``[[5, 30]]``: from 5 s it calls
for heat until it has been on for 30 s), so who calls when depends on what the firmware did.
Their checks:

* ``{"axis": "x", "at_s": 2.0, "mm": 120, "tol": 0.2}``: where the axis is at a time;
* ``{"at_pin_change": "grip", "to": 1, "nth": 1, "axes_mm": {"x": 120, "z": 8}, "tol": 0.3}``: where the axes are
  when a pin changes (the gripper closes over the pick point);
* ``{"axis": "x", "within_mm": [0, 300]}``: the axis never leaves its travel;
* ``{"axis": "x", "max_speed_mm_s": 150}``: no faster than the drive can go.

A physical plant can run in closed loop with the firmware (``plant``): ``{"dt_s": 0.01, "outputs": {"pump1": "H3"},
"analog": {"pressure": "A0"}, "digital": {"float_low": "C1"}, "model": obj}``. Every ``dt_s`` of simulated time HS
calls ``obj.step(t, {"pump1": duty})``, each duty the fraction of the interval the output was high (a level, or a PWM
duty), and ``obj`` answers ``{"analog": {"pressure": volts}, "digital": {"float_low": 0}}``: the voltages the
voltages at the controller's terminals and the levels its input pins read until the next step. An industrial
controller's input stage divides a terminal voltage before the chip sees it: ``"analog_full_scale_v"`` (default 5,
the bare chip; see ``controller()``) is the terminal voltage that reads 1023. The model, not the harness,
holds the physics (pump curves, tank levels, heat), so a test can let the firmware fight a real-looking process and
judge what happened to the process. A caller that cannot pass an object gives ``"library"`` in place of ``"model"``:
a plant from ``plant_models`` described in JSON (``{"kind": "heated_tank", ...}``, faults included), and the result
carries the plant's own summary under ``"plant"``.

``"rtc": "2026-12-18T05:59:30"`` puts a DS3231 real-time clock on the I2C bus (address 0x68, SDA/SCL as on the
board) reading that time at power-on and counting with simulated time; writing its time registers sets it, and it keeps
counting through power cuts, as on its coin cell. Firmware that schedules by the time of day can then be run around the
moment that matters instead of for a whole day.

``answer["skip_s"]`` from the model jumps that many seconds ahead before the next step: the firmware's ``millis()``, the
DS3231 and the plant's clock move together with the outputs held (time-lapse), so hours pass in minutes. A firmware
without the Arduino clock ignores it. ``answer["next_s"]`` asks for the next step sooner than ``dt_s`` this once (a contact
bouncing for a few milliseconds).

``"wiring"`` puts keys and shift registers between the chip's pins, worked out inside the simulator on every write to a port, so
a matrix scan sees its keys within microseconds: ``{"chips": [{"kind": "595", "data": "B2", "clock": "B1", "latch": "B6",
"count": 1, "cable": 0}, {"kind": "165", ...}], "keys": [["D1", "B4", ">"]], "tied": {"d1.7": 0}, "resistors": {"B3": 0}}``.
A key joins two nodes (a pin like ``D1``, a 595's output ``q0.3``, a 165's input ``d1.5``, ``gnd``, ``vcc``; the number before
the dot is the chip row's place in ``chips``); ``>`` is a diode that lets current go from the first node to the second, ``<``
the other way, ``-`` none. The plant holds them: in ``plant.digital`` ``"Y0"`` is the first key (1: held down) and ``"X0"`` the
cable numbered 0 (1: pulled out, its chips gone). An input nothing drives or pulls floats: it wanders. ``run["clashes"]`` lists
outputs that drove against each other through closed keys, ``run["pins_used"]`` every pin the firmware drove or pulled up.
``"links"`` are the ends of serial wires to other boards run at the same time (``serial_pins``; ``behaviour_checks`` sets them up).

``"usb": true`` plugs an ATmega32U4 board (Leonardo, Micro, Pro Micro) into a simulated USB host: the run carries
``usb``, the HID descriptors and every report the firmware sent with its time (``usb_hid`` reads them), and text from its
USB serial port appears in ``uart`` and ``uart_lines``.

``"power_cuts": [t, ...]`` restarts the chip from reset at each time with its EEPROM kept (the supply drops and comes
back): settings the firmware keeps in EEPROM survive, anything it holds only in RAM starts over.

``"keep_run": true`` puts the whole run in the answer under ``run``: for each pin named, ``rises`` (the time of every rising edge) and ``states``
(``[time, level]`` at every change). Without it the answer has only how often each pin rose.

The simulator models the CPU, timers, ports, ADC and UART of the chip, not the board around it: a passing run says the
firmware drives its pins as intended, not that the motor turns (unless a plant model says what the motor does).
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
from datetime import datetime
from pathlib import Path
from typing import Any

from . import bounded_process, firmware_compile

SCHEMA = "hardware_splicer.firmware_sim.v1"
BUILD_S = 300
BOARDS = {"arduino:avr:uno": ("atmega328p", 16_000_000), "arduino:avr:nano": ("atmega328p", 16_000_000),
          "arduino:avr:mega": ("atmega2560", 16_000_000), "arduino:avr:leonardo": ("atmega32u4", 16_000_000),
          "arduino:avr:micro": ("atmega32u4", 16_000_000)}
PIN_RE = re.compile(r"^[A-L][0-7]$")
# Arduino pin numbers (and A0.. analog names) to the chip's PORTbit, for the boards in BOARDS
_UNO = {**{n: f"D{n}" for n in range(8)}, **{n: f"B{n - 8}" for n in range(8, 14)}, **{n: f"C{n - 14}" for n in range(14, 20)}}
_MEGA = dict(enumerate("E0 E1 E4 E5 G5 E3 H3 H4 H5 H6 B4 B5 B6 B7 J1 J0 H1 H0 D3 D2 D1 D0 A0 A1 A2 A3 A4 A5 A6 A7 "
                       "C7 C6 C5 C4 C3 C2 C1 C0 D7 G2 G1 G0 L7 L6 L5 L4 L3 L2 L1 L0 B3 B2 B1 B0".split()))
_MEGA.update({54 + i: f"F{i}" for i in range(8)} | {62 + i: f"K{i}" for i in range(8)})
# The ATmega32U4 boards (Leonardo, Micro, Pro Micro): digital pins 0-17, then A0.. from 18 (A6-A11 share digital pins)
_LEO = dict(enumerate("D2 D3 D1 D0 D4 C6 D7 E6 B4 B5 B6 B7 D6 C7 B3 B1 B2 B0 F7 F6 F5 F4 F1 F0 D4 D7 B4 B5 B6 D6".split()))
_LEO_ADC = (7, 6, 5, 4, 1, 0, 8, 10, 11, 12, 13, 9)  # A0.. -> the chip's ADC channel
ARDUINO_PINS = {"arduino:avr:uno": (_UNO, 14), "arduino:avr:nano": (_UNO, 14), "arduino:avr:mega": (_MEGA, 54),
                "arduino:avr:leonardo": (_LEO, 18), "arduino:avr:micro": (_LEO, 18)}
_ANALOG_ONLY = {"arduino:avr:nano": ("A6", "A7")}  # wired to the ADC alone: no port, so no level, no pull-up and no output


def arduino_port(fqbn: str, pin: int | str) -> str | None:
    """The PORTbit (like "A0") behind an Arduino pin number (22, "D22") or analog name ("A3"); None when the board has no such pin,
    or one that is an analog input and nothing else (A6 and A7 of a Nano: ``analog_channel`` knows those)."""
    table, analog0 = ARDUINO_PINS.get(fqbn, ({}, 0))
    text = str(pin).strip().upper()
    if re.fullmatch(r"A\d{1,2}", text):
        return table.get(analog0 + int(text[1:]))
    if re.fullmatch(r"D?\d{1,2}", text):  # boards and wiring notes print digital 4 as D4
        return table.get(int(text.lstrip("D")))
    return None


# (transmit pin, receive pin, the chip's UART) of each board's hardware serial ports
_SERIAL = {"atmega328p": ((1, 0, "0"),), "atmega2560": ((1, 0, "0"), (18, 19, "1"), (16, 17, "2"), (14, 15, "3")), "atmega32u4": ((1, 0, "1"),)}


def serial_pins(fqbn: str) -> tuple[tuple[int, int, str], ...]:
    """The board's hardware serial ports as (TX pin, RX pin, UART number)."""
    return _SERIAL.get(BOARDS.get(fqbn, ("",))[0], ())


def analog_channel(fqbn: str, pin: Any) -> int | None:
    """The chip's ADC channel behind an Arduino analog pin ("A0"); they differ on the ATmega32U4 boards."""
    m = re.fullmatch(r"A(\d{1,2})", str(pin).strip().upper())
    if m is None or arduino_port(fqbn, pin) is None and m.group(0) not in _ANALOG_ONLY.get(fqbn, ()):
        return None
    n = int(m.group(1))
    return _LEO_ADC[n] if BOARDS.get(fqbn, ("",))[0] == "atmega32u4" else n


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
    try:
        proc = subprocess.run([str(cli), *firmware_compile._config(cli), "compile", "--fqbn", fqbn, "--output-dir",
                               str(out_dir / "build"), str(work)], capture_output=True, text=True, timeout=BUILD_S)
    except subprocess.TimeoutExpired:
        return None, {"ok": False, "problems": [bounded_process.too_slow(f"compiling {ino.name}", BUILD_S)]}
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


def _axis_at(trace: list[list[float]], t: float) -> float:
    """Axis position at time t from its trace (samples at least every 0.1 mm of travel and at each reversal)."""
    pos = trace[0][1] if trace else 0.0
    for when, mm in trace:
        if when > t:
            break
        pos = mm
    return pos


def _pin_change(states: list[list[float]], to: int, nth: int) -> float | None:
    hits = [t for t, v in states if int(v) == int(to)]
    return hits[nth - 1] if len(hits) >= nth else None


def _check_axis(run: dict[str, Any], e: dict[str, Any], row: dict[str, Any]) -> None:
    axes = run.get("axes", {})
    if "at_pin_change" in e:
        states = run.get("pins", {}).get(e["at_pin_change"], {}).get("states")
        if states is None:
            row.update(ok=False, measured=f"pin {e['at_pin_change']} was not recorded")
            return
        t = _pin_change(states, int(e.get("to", 1)), int(e.get("nth", 1)))
        if t is None:
            row.update(ok=False, measured=f"{e['at_pin_change']} never went to {e.get('to', 1)} that many times")
            return
        tol = float(e.get("tol", 0.2))
        where = {a: round(_axis_at(axes[a]["trace"], t), 3) for a in e["axes_mm"] if a in axes}
        missing = [a for a in e["axes_mm"] if a not in axes]
        row.update(at_s=round(t, 4), measured=where,
                   ok=not missing and all(abs(where[a] - float(v)) <= tol + 0.1 for a, v in e["axes_mm"].items()))
        return
    a = axes.get(e["axis"])
    if a is None:
        row.update(ok=False, measured=f"axis {e['axis']} was not modelled")
        return
    trace = a["trace"]
    if "at_s" in e:
        mm = _axis_at(trace, float(e["at_s"]))
        row.update(measured=round(mm, 3), ok=abs(mm - float(e["mm"])) <= float(e.get("tol", 0.2)) + 0.1)
    elif "within_mm" in e:
        lo, hi = (float(v) for v in e["within_mm"])
        span = [min(mm for _, mm in trace), max(mm for _, mm in trace)]
        row.update(measured=[round(v, 3) for v in span], ok=span[0] >= lo - 0.1 and span[1] <= hi + 0.1)
    elif "max_speed_mm_s" in e:
        fastest = 0.0
        for (t0, m0), (t1, m1) in zip(trace, trace[1:]):
            if t1 - t0 > 1e-4 and abs(m1 - m0) >= 0.09:
                fastest = max(fastest, abs(m1 - m0) / (t1 - t0))
        row.update(measured=round(fastest, 1), ok=fastest <= float(e["max_speed_mm_s"]) * 1.02)
    else:
        row.update(ok=False, measured="unknown axis expectation")


def check(run: dict[str, Any], expect: list[dict[str, Any]], min_high_us: dict[str, float] | None = None) -> list[dict]:
    """Compare a harness run with expectations; each row comes back with ``ok`` and what was measured."""
    rows = []
    pins = run.get("pins", {})
    for e in expect:
        row = dict(e)
        if "axis" in e or "at_pin_change" in e:
            _check_axis(run, e, row)
        elif "uart_contains" in e:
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


def _adc_channel(name: Any) -> int | None:
    text = str(name).strip().upper()
    if re.fullmatch(r"A?\d{1,2}", text):
        ch = int(text.lstrip("A"))
        return ch if ch < 16 else None
    return None


CONTROLLERS = Path(__file__).with_name("data") / "controllers.json"


def controller(catalog_id: str) -> dict[str, Any] | None:
    """A controller from HS's catalogue (``data/controllers.json``) by its exact id, or None; ``controllers()`` lists them."""
    return controllers().get(str(catalog_id))


def controllers() -> dict[str, dict[str, Any]]:
    return json.loads(CONTROLLERS.read_text(encoding="utf-8"))["controllers"]


_NODE = re.compile(r"[A-L][0-7]|[qd]\d\.\d{1,2}|gnd|vcc")


def _wiring_spec(w: dict[str, Any]) -> tuple[str, str | None]:
    """The harness's wiring argument, or a problem."""
    rows, nodes = [], []
    for c in w.get("chips") or []:
        nodes += [str(c.get(k)) for k in ("data", "clock", "latch")]
        if str(c.get("kind")) not in ("595", "165") or not all(PIN_RE.match(n) for n in nodes[-3:]) or not 1 <= int(c.get("count", 1)) <= 4:
            return "", "wiring.chips: kind 595 or 165, data, clock and latch as chip ports (like B2), count from 1 to 4"
        rows.append(f"{'o' if str(c['kind']) == '595' else 'i'}:{int(c.get('cable', 7))}:{':'.join(nodes[-3:])}:{int(c.get('count', 1))}")
    for a, b, way in w.get("keys") or []:
        nodes += [a, b]
        rows.append(f"k:{a}:{b}:{way}")
        if way not in ("<", ">", "-"):
            return "", "wiring.keys: [node, node, '>' or '<' or '-']"
    for key, mark in (("tied", "t"), ("resistors", "r")):
        for n, level in (w.get(key) or {}).items():
            nodes.append(n)
            rows.append(f"{mark}:{n}:{1 if level else 0}")
    bad = [n for n in nodes if not _NODE.fullmatch(str(n))]
    if bad or len(w.get("chips") or []) > 8 or len(w.get("keys") or []) + len(w.get("tied") or {}) > 160:
        return "", f"wiring: nodes are like D2, q0.3, d1.7, gnd or vcc, with at most 8 chip rows and 160 keys: {', '.join(map(str, bad))}"
    return ";".join(rows), None


def _plant_spec(plant: dict[str, Any]) -> tuple[str | None, str | None]:
    """The harness's plant argument for ``plant``, or a problem."""
    if not callable(getattr(plant.get("model"), "step", None)):
        return None, "plant.model must have a step(t, outputs) method"
    if not 1.0 <= float(plant.get("analog_full_scale_v", 5.0)) <= 50.0:
        return None, "plant.analog_full_scale_v must be between 1 and 50 V"
    dt = float(plant.get("dt_s", 0.01))
    if not 0.0005 <= dt <= 1:
        return None, "plant.dt_s must be between 0.0005 and 1"
    outs, ins = dict(plant.get("outputs") or {}), dict(plant.get("digital") or {})
    bad = [p for p in outs.values() if not PIN_RE.match(str(p))] + [p for p in ins.values() if not re.fullmatch(r"[A-L][0-7]|Y\d{1,3}|X[0-7]", str(p))]
    chans = {n: _adc_channel(c) for n, c in (plant.get("analog") or {}).items()}
    bad += [str(plant["analog"][n]) for n, c in chans.items() if c is None]
    if bad or len(outs) > 32 or len(ins) > 200 or len(chans) > 32:
        return None, f"plant pins must be like H3 and analog channels like A0, at most 32 each (200 inputs, keys counted): {', '.join(bad)}"
    return f"{dt}|{','.join(outs.values())}|{','.join(str(c) for c in chans.values())}|{','.join(ins.values())}", None


def _run_with_plant(cmd: list[str], plant: dict[str, Any], timeout: float, links: list[dict[str, Any]] | None = None) -> tuple[int, str, str]:
    """Run the harness, answering each plant exchange with the model; returns (returncode, final JSON, stderr)."""
    model = plant["model"]
    pin_per_terminal = 5.0 / float(plant.get("analog_full_scale_v", 5.0))
    out_names, ana_names, in_names = list(plant.get("outputs") or {}), list(plant.get("analog") or {}), list(plant.get("digital") or {})
    with tempfile.TemporaryFile(mode="w+") as err:
        socks = {k["socket"] for k in links or []}
        proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=err, text=True, bufsize=1, pass_fds=[s.fileno() for s in socks])
        for s in socks:  # the harness holds this end now; ours would keep the other board waiting after it had gone
            s.close()
        final = ""
        try:
            for line in proc.stdout:
                if not line.startswith("P "):
                    final += line
                    continue
                words = line.split()
                t = float(words[1])
                duties = {n: float(v) for n, v in zip(out_names, words[2:])}
                answer = model.step(t, duties) or {}
                analog, digital = answer.get("analog") or {}, answer.get("digital") or {}
                mv = " ".join(f"{max(0.0, min(5.0, float(analog.get(n, 0.0)) * pin_per_terminal)) * 1000:.1f}"
                              for n in ana_names)
                lv = " ".join(str(1 if digital.get(n) else 0) for n in in_names)
                skip = float(answer.get("skip_s") or 0.0)  # time-lapse: jump the firmware's clock and the plant on together
                soon = float(answer.get("next_s") or 0.0)
                proc.stdin.write(f"{mv} ; {lv}" + (f" ; {max(skip, 0.0):.3f} ; {soon:.4f}" if skip > 0 or soon > 0 else "") + "\n")
                proc.stdin.flush()
            proc.wait(timeout=timeout)
        except BaseException:
            proc.kill()
            raise
        err.seek(0)
        return proc.returncode, final, err.read()


def simulate(spec: dict[str, Any], base: Path | None = None) -> dict[str, Any]:
    """Run one simulation (``_simulate`` says what ``spec`` holds). One that runs out of time comes back not ok, saying so."""
    try:
        return _simulate(spec, base)
    except (subprocess.TimeoutExpired, TimeoutError):
        return {"schema": SCHEMA, "ok": False, "problems": [bounded_process.too_slow("the firmware's simulation")]}


def _simulate(spec: dict[str, Any], base: Path | None = None) -> dict[str, Any]:
    """``spec``: sketch, fqbn, seconds, script [[t_s, "line"], ...], pins {name: "D2"}, expect [...], min_high_us {},
    axes {name: {step, dir, steps_per_mm, start_mm, endstop?, endstop_at_mm?, endstop_active?}}, inputs {pin: [[t, level]]} or [{pin, at_s, level}]."""
    base = base or Path.cwd()
    # A plant description that is refused is refused first, whether or not the simulator is installed.
    if isinstance(spec.get("plant"), dict) and spec["plant"].get("library") is not None and "model" not in spec["plant"]:
        from . import plant_models

        try:
            spec = {**spec, "plant": {**spec["plant"], "model": plant_models.from_spec(spec["plant"]["library"])}}
        except ValueError as exc:
            return {"schema": SCHEMA, "ok": False, "problems": [f"plant.library: {exc}"]}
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
        meant = [f"{n}: Arduino pin {p} is {port} here" for n, p in pins.items() if not PIN_RE.match(str(p)) and (port := arduino_port(fqbn, p))]
        return {"schema": SCHEMA, "ok": False, "problems": [
            f"pins must be chip ports, a port letter and a bit from 0 to 7, not Arduino numbers: {', '.join(bad)}" + (f" ({'; '.join(meant)})" if meant else "")]}
    axes = dict(spec.get("axes") or {})
    axis_specs = []
    for name, a in axes.items():
        pins_used = [a.get("step"), a.get("dir")] + ([a["endstop"]] if a.get("endstop") else [])
        if not re.match(r"^\w{1,15}$", name) or not all(PIN_RE.match(str(p or "")) for p in pins_used) \
                or float(a.get("steps_per_mm", 0)) <= 0:
            return {"schema": SCHEMA, "ok": False, "problems": [f"axis {name}: give step, dir (like D2), steps_per_mm > 0"]}
        row = f"{name}:{a['step']}:{a['dir']}:{float(a['steps_per_mm'])}:{float(a.get('start_mm', 0))}"
        if a.get("endstop"):
            row += f":{a['endstop']}:{float(a.get('endstop_at_mm', 0))}:{int(a.get('endstop_active', 0))}"
        axis_specs.append(row)
    input_specs = []
    inputs = spec.get("inputs") or {}
    if isinstance(inputs, list):  # one row per change, [{pin, at_s, level}], is the other way people write this
        rows, inputs = inputs, {}
        for r in rows:
            if not isinstance(r, dict) or "pin" not in r or "level" not in r:
                return {"schema": SCHEMA, "ok": False, "problems": ["inputs: {'D2': [[t_s, level], ...]} or [{pin, at_s, level}, ...]"]}
            inputs.setdefault(str(r["pin"]), []).append([r.get("at_s", 0), r["level"]])
        inputs = {pin: sorted(events, key=lambda e: float(e[0])) for pin, events in inputs.items()}
    for pin, events in inputs.items():
        if not PIN_RE.match(str(pin)):
            return {"schema": SCHEMA, "ok": False, "problems": [f"input pin {pin} must be like B2"]}
        input_specs.append(f"{pin}:" + "/".join(f"{float(t)}={int(v)}" for t, v in events))
    react_specs = []
    for r in spec.get("reactions") or []:
        vals = [int(v) for v in r.get("values", [1])] or [1]
        if not PIN_RE.match(str(r.get("in", ""))) or not PIN_RE.match(str(r.get("out", ""))):
            return {"schema": SCHEMA, "ok": False, "problems": ["reaction pins must be like C0"]}
        react_specs.append(f"{r['in']}<{r['out']}:{float(r.get('delay_s', 0))}:" + "/".join(str(v) for v in vals))
    gate_specs = []
    for g in spec.get("gates") or []:
        if not PIN_RE.match(str(g.get("in", ""))) or not PIN_RE.match(str(g.get("out", ""))):
            return {"schema": SCHEMA, "ok": False, "problems": ["gate pins must be like C0"]}
        events = g.get("demand") or [[0, 1]]
        gate_specs.append(f"{g['in']}&{g['out']}:{float(g.get('delay_s', 0))}:"
                          + "/".join(f"{float(t)}={int(v)}" for t, v in events))
    sketch = Path(spec["sketch"])
    if not sketch.is_absolute():  # relative to base; a caller that already joined base on gets its path kept
        sketch = base / sketch if (base / sketch).exists() or not sketch.exists() else sketch.resolve()
    seconds = float(spec.get("seconds", 5))
    cuts = spec.get("power_cuts") or []
    if len(cuts) > 16 or any(not 0 < float(t) < seconds for t in cuts):
        return {"schema": SCHEMA, "ok": False, "problems": ["power_cuts: at most 16 times, each inside the run"]}
    rtc_arg = ""
    if spec.get("rtc"):
        try:
            start = datetime.fromisoformat(str(spec["rtc"]))
        except ValueError:
            return {"schema": SCHEMA, "ok": False, "problems": ["rtc: a time like 2026-12-18T05:59:30"]}
        if not 2000 <= start.year <= 2099:
            return {"schema": SCHEMA, "ok": False, "problems": ["rtc: the DS3231 counts years 2000-2099"]}
        rtc_arg = f"{(start.replace(tzinfo=None) - datetime(2000, 1, 1)).total_seconds():.0f}"
    wiring_arg, problem = _wiring_spec(spec.get("wiring") or {})
    if problem:
        return {"schema": SCHEMA, "ok": False, "problems": [problem]}
    links = spec.get("links") or []
    links_arg = ";".join(f"{k['socket'].fileno()}:{k['id']}:{k['way']}:{k['uart']}:{k['pin']}:{k['cable']}" for k in links)
    plant_arg = ""
    if spec.get("plant"):
        plant_arg, problem = _plant_spec(spec["plant"])
        if problem:
            return {"schema": SCHEMA, "ok": False, "problems": [problem]}
    with tempfile.TemporaryDirectory(prefix="hs_sim_") as tmp:
        # A caller running one sketch through many scenarios builds it once and passes the ELF.
        elf, built = (Path(spec["elf"]), {"ok": True}) if spec.get("elf") and Path(spec["elf"]).is_file() \
            else build_elf(sketch, fqbn, Path(tmp))
        if elf is None:
            return {"schema": SCHEMA, "ok": False, **built}
        script = Path(tmp) / "script.txt"
        script.write_text("".join(f"{float(t):.6f} {str(line).strip()}\n" for t, line in spec.get("script", [])))
        cmd = [str(harness), str(elf), mcu, str(hz), f"{seconds}", str(script),
               ",".join(f"{n}={p}" for n, p in pins.items()), ";".join(axis_specs),
               ";".join(input_specs), ";".join(react_specs), ";".join(gate_specs), plant_arg,
               ",".join(f"{float(t):.6f}" for t in spec.get("power_cuts") or []), rtc_arg, "1" if spec.get("usb") else "", wiring_arg, links_arg]
        if plant_arg:
            code, stdout, stderr = _run_with_plant(cmd, spec["plant"], timeout=max(120, seconds * 60), links=links)
        else:
            proc = subprocess.run(cmd, capture_output=True, text=True, timeout=max(120, int(seconds * 60)))
            code, stdout, stderr = proc.returncode, proc.stdout, proc.stderr
    if code != 0 or not stdout.strip():
        return {"schema": SCHEMA, "ok": False, "problems": [f"simulator failed: {stderr.strip()[-300:]}"]}
    run = json.loads(stdout)
    if (wiring_arg or links_arg) and "clashes" not in run:
        return {"schema": SCHEMA, "ok": False, "problems": ["this simavr step harness is older than keys, shift registers and serial links: "
                "build third_party/simavr_step_harness again"]}
    rows = check(run, spec.get("expect", []), spec.get("min_high_us"))
    summary_pins = {n: {"rise_count": p["rise_count"], "final": p["final"]} for n, p in run["pins"].items()}
    summary_axes = {n: {"steps": a["steps"], "final_mm": a["final_mm"],
                        "range_mm": [min(m for _, m in a["trace"]), max(m for _, m in a["trace"])]}
                    for n, a in run.get("axes", {}).items()}
    failed = [r for r in rows if not r["ok"]]
    return {"schema": SCHEMA, "fqbn": fqbn, "mcu": mcu, "hz": hz, "seconds": run["seconds"], "uart": run["uart"],
            "pins": summary_pins, "axes": summary_axes, "checks": rows, "ok": not failed,
            **({"run": run} if spec.get("keep_run") else {}),
            **({"plant": spec["plant"]["model"].summary()}
               if plant_arg and callable(getattr(spec["plant"]["model"], "summary", None)) else {}),
            "problems": [f"expected {json.dumps({k: v for k, v in r.items() if k not in ('ok',)})}" for r in failed],
            "claim_boundary": "Simulated chip (CPU, timers, ports, UART); axes follow the step pulses exactly (no missed "
                              "steps, inertia or load); the board, drivers and motors are not modelled."}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("spec", type=Path)
    ns = ap.parse_args(argv)
    from .outside_tools_setup import load_tools_env

    load_tools_env()  # run by hand it finds the simulator as hs-job does
    res = simulate(json.loads(ns.spec.read_text()), ns.spec.parent)
    print(json.dumps(res, indent=2))
    return 0 if res["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
