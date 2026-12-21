"""Function checks for a third machine class: geared/linear actuator control.

Reuses ``plant_models.GearedActuator`` and ``firmware_sim`` with the same authority rule as ``function_checks``:
only quoted facts come from the request, HS defaults are labelled as HS defaults, unmodeled asks stay in
``not_checked``, and simulation passes are never physical proof.
"""
from __future__ import annotations

import math
import os
import re
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

from . import firmware_sim, plant_models

SCHEMA = "hardware_splicer.function_spec.v1"
CLASS = "geared_actuator"
ON = 0.05
DT = 0.1
MAX_RUN_S = 120.0
LO, HI = 0.6, 1.6
SPEED_SWEEP = (("as declared", 1.0), ("0.6x speed", LO), ("1.6x speed", HI))

_ACTUATOR_WORDS = re.compile(r"\b(linear\s+actuator|actuator|shuttle|carriage|gantry|slide|pusher|door\s+opener|gate\s+opener|lift|winch|hoist|lead\s*screw|gearmotor)\b", re.I)
_MOTION_WORDS = re.compile(r"\b(end[- ]?stop|limit\s+switch|home\s+switch|travel|stroke|extend|retract|jam\w*|stall\w*|shoot[- ]?through|h[- ]?bridge|reverse)\b", re.I)
_TRIGGERS = (
    ("jam", r"jam\w*|stall\w*|block\w*|obstruct\w*|stuck|over[- ]?current"),
    ("endstop", r"end[- ]?stop|limit\s+switch|over[- ]?travel|crash\w*"),
)
_REACTIONS = (
    ("stop", r"stop|halt|cut\w*\s+(?:the\s+)?(?:power|motor)|kill\w*\s+(?:the\s+)?motor|shut\w*\s*(?:down|off)|disable\w*"),
    ("reverse", r"reverse|back\s+off|retract"),
    ("alarm", r"alarm|beep|buzz|flash|alert|siren|sound"),
)


def looks_like_actuator(facts: list[dict[str, Any]], request: str) -> bool:
    text = " ".join([request or "", *(str(f.get("quote") or "") for f in facts or [])])
    return bool(_ACTUATOR_WORDS.search(text) and _MOTION_WORDS.search(text))


def _travel_from_request(request: str) -> dict[str, Any] | None:
    m = re.search(r"\b(\d+(?:\.\d+)?)\s*(mm|cm|m)\s*(?:travel|stroke|slide|shuttle|actuator|rail)?\b", request, re.I)
    if not m:
        return None
    val = float(m.group(1)) * {"mm": 1.0, "cm": 10.0, "m": 1000.0}[m.group(2).lower()]
    if not (5.0 <= val <= 5000.0):
        return None
    return {"value": val, "source": "request", "quote": m.group(0).strip()}


def spec_from_facts(
    facts: list[dict[str, Any]],
    constraints: dict[str, Any] | None = None,
    request: str = "",
) -> dict[str, Any] | None:
    """Return a ``geared_actuator`` function spec when the request describes limit-switched motion, else ``None``."""
    if not looks_like_actuator(facts, request):
        return None
    travel = None
    faults: list[dict[str, Any]] = []
    not_checked: list[dict[str, Any]] = []
    declared_only: list[dict[str, Any]] = []

    for f in facts or []:
        kind, quote = f.get("kind"), str(f.get("quote") or "")
        if kind == "fault":
            trigger = next((n for n, rx in _TRIGGERS if re.search(rx, quote, re.I)), None)
            reactions = [n for n, rx in _REACTIONS if re.search(rx, quote, re.I)]
            if trigger and reactions:
                faults.append({"quote": quote, "trigger": trigger, "reactions": reactions})
            else:
                not_checked.append({
                    "kind": kind, "quote": quote,
                    "why": "HS has no actuator scenario for this cause" if not trigger else "HS cannot tell what the actuator must then do",
                })
        elif kind == "schedule":
            not_checked.append({"kind": kind, "quote": quote, "why": "times of day are not simulated for this plant yet"})
        elif kind in ("actuator", "sensor"):
            declared_only.append({"kind": kind, "quote": quote})
        elif kind == "setpoint":
            not_checked.append({"kind": kind, "quote": quote, "why": "HS geared_actuator checks limit-switched travel and faults only"})

    travel = _travel_from_request(request) or {"value": 150.0, "source": "HS default; request gave no stroke/travel"}
    return {
        "schema": SCHEMA,
        "class": CLASS,
        "travel_mm": travel,
        "cannot": [],
        "faults": faults,
        "not_checked": not_checked,
        "declared_only": declared_only,
    }


def _wants_alarm(spec: dict[str, Any]) -> bool:
    return any("alarm" in f["reactions"] for f in spec.get("faults") or [])


def _wants_fault(spec: dict[str, Any], trigger: str) -> bool:
    return any(f["trigger"] == trigger for f in spec.get("faults") or [])


def brief_section(spec: dict[str, Any]) -> str:
    if spec.get("class") != CLASS:
        return ""
    tr = spec["travel_mm"]
    lines = [
        "## What it must do, checked by running your firmware (geared actuator)",
        "",
        f"HS wrote these checks from the request: drive a {tr['value']:g} mm stroke ({tr['source']}) cleanly to the end-stop without "
        "crashing past it or causing H-bridge shoot-through (both forward and reverse energized).",
        "",
        "Declare in `machine.json`:",
        "",
        "- `function.geared_actuator`: `travel_mm`, `max_speed_mm_s`, `run_current_a`, `stall_current_a`, `motor_part_number` "
        "(a line of the bom), and `basis` (how you got them).",
        "- `controller`: `catalog_id`, `fqbn`, `sketch`, and `pins` with `fwd` (output), `rev` (output), "
        "`home_switch` (input, active HIGH at home), `end_switch` (input, active HIGH at end)"
        + (", `jam_switch` (input, active HIGH on stall/jam)" if _wants_fault(spec, "jam") else "")
        + (", `alarm` (output)" if _wants_alarm(spec) else "")
        + ".",
        "",
        "HS runs your compiled firmware against `plant_models.GearedActuator`: extending from home and stopping at the end limit "
        "(speed swept at 0.6x, 1.0x, and 1.6x); starting at the end limit without crashing; plus any requested jam/stall fault. "
        "Shoot-through (fwd and rev both active) fails every scenario.",
    ]
    if spec.get("not_checked"):
        lines += ["", "HS has no check for these; a person must write one before the machine is called working:", ""]
        lines += [f"- \"{n['quote']}\" ({n['why']})" for n in spec["not_checked"]]
    return "\n".join(lines) + "\n"


def _number(d: Any, key: str, path: str, fails: list[str], lo: float, hi: float) -> float | None:
    v = d.get(key) if isinstance(d, dict) else None
    if isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v) or not lo <= v <= hi:
        fails.append(f"{path}.{key}: a number from {lo:g} to {hi:g}")
        return None
    return float(v)


def hardware(spec: dict[str, Any], mj: dict[str, Any], bom: list) -> tuple[dict[str, Any] | None, list[str]]:
    fails: list[str] = []
    fn = mj.get("function") if isinstance(mj.get("function"), dict) else {}
    act = fn.get("geared_actuator")
    parts = {str(line.get("part_number")) for line in bom if isinstance(line, dict)}
    travel = _number(act, "travel_mm", "function.geared_actuator", fails, 5.0, 5000.0)
    speed = _number(act, "max_speed_mm_s", "function.geared_actuator", fails, 1.0, 2000.0)
    run_a = _number(act, "run_current_a", "function.geared_actuator", fails, 0.01, 200.0)
    stall_a = _number(act, "stall_current_a", "function.geared_actuator", fails, 0.01, 500.0)
    if run_a is not None and stall_a is not None and stall_a < run_a:
        fails.append("function.geared_actuator.stall_current_a: must be >= run_current_a")
    if isinstance(act, dict) and not str(act.get("basis") or "").strip():
        fails.append("function.geared_actuator.basis: say how travel, speed, and currents were worked out")
    if isinstance(act, dict) and str(act.get("motor_part_number")) not in parts:
        fails.append(f"function.geared_actuator.motor_part_number: {act.get('motor_part_number')!r} is not a part_number in the bom")

    c = mj.get("controller") if isinstance(mj.get("controller"), dict) else {}
    known = firmware_sim.controller(str(c.get("catalog_id") or ""))
    fqbn = c.get("fqbn")
    if known is None or fqbn != known.get("fqbn"):
        return None, fails + [f"controller.catalog_id: one of {sorted(firmware_sim.controllers())} with its matching fqbn"]
    pins = c.get("pins") if isinstance(c.get("pins"), dict) else {}
    outputs = {
        "fwd": firmware_sim.arduino_port(fqbn, pins.get("fwd")),
        "rev": firmware_sim.arduino_port(fqbn, pins.get("rev")),
    }
    if pins.get("alarm") is not None or _wants_alarm(spec):
        outputs["alarm"] = firmware_sim.arduino_port(fqbn, pins.get("alarm"))
    inputs = {
        "home_switch": firmware_sim.arduino_port(fqbn, pins.get("home_switch")),
        "end_switch": firmware_sim.arduino_port(fqbn, pins.get("end_switch")),
    }
    if pins.get("jam_switch") is not None or _wants_fault(spec, "jam"):
        inputs["jam_switch"] = firmware_sim.arduino_port(fqbn, pins.get("jam_switch"))
    for name, port in {**outputs, **inputs}.items():
        if port is None:
            fails.append(f"controller.pins.{name}: a digital pin number (e.g. 3 or '3')")
    sketch_rel = c.get("sketch")
    if not isinstance(sketch_rel, str) or not sketch_rel.strip():
        fails.append("controller.sketch: path to the firmware sketch inside design/")
    if fails:
        return None, fails
    return {
        "travel_mm": travel,
        "max_speed_mm_s": speed,
        "run_current_a": run_a,
        "stall_current_a": stall_a,
        "fqbn": fqbn,
        "outputs": outputs,
        "inputs": inputs,
        "sketch": sketch_rel,
        "full": float(known["analog_full_scale_v"]),
    }, []


class GearedActuatorPlant:
    """Thin ``firmware_sim`` adapter around ``plant_models.GearedActuator``."""

    def __init__(self, hw: dict[str, Any], sc: dict[str, Any], speed_scale: float = 1.0):
        self.hw, self.sc, self.t = hw, sc, 0.0
        self.act = plant_models.GearedActuator(
            travel_mm=hw["travel_mm"],
            max_speed_mm_s=hw["max_speed_mm_s"] * speed_scale,
            run_current_a=hw["run_current_a"],
            stall_current_a=hw["stall_current_a"],
            position_mm=float(sc["start_mm"]),
            on_threshold=ON,
        )
        self.log: list[tuple[float, float, float, float, float]] = []  # t, pos_mm, fwd, rev, alarm

    def step(self, t: float, outs: dict[str, float]) -> dict[str, Any]:
        dt, self.t = max(0.0, t - self.t), t
        fault = self.sc.get("fault")
        active = fault is not None and t >= float(self.sc.get("fault_at", 0.0))
        fwd = min(1.0, max(0.0, outs.get("fwd", 0.0)))
        rev = min(1.0, max(0.0, outs.get("rev", 0.0)))
        alarm = min(1.0, max(0.0, outs.get("alarm", 0.0)))
        r = self.act.step(dt, fwd, rev, jam_active=(active and fault == "jam"))
        self.log.append((t, float(r["position_mm"]), fwd, rev, alarm))
        dig = {"home_switch": bool(r["at_home"]), "end_switch": bool(r["at_end"])}
        if "jam_switch" in self.hw["inputs"]:
            dig["jam_switch"] = bool(r["jammed"])
        return {"digital": dig}


def runs(spec: dict[str, Any], hw: dict[str, Any]) -> list[dict[str, Any]]:
    stroke_s = hw["travel_mm"] / max(hw["max_speed_mm_s"], 1.0)
    todo = [
        {"name": "extend_to_end", "label": label, "start_mm": 0.0, "speed_scale": scale,
         "seconds": min(MAX_RUN_S, max(8.0, (hw["travel_mm"] / max(hw["max_speed_mm_s"] * scale, 1.0)) + 5.0)),
         "fault": None, "fault_at": MAX_RUN_S + 1.0}
        for label, scale in SPEED_SWEEP
    ]
    todo.append({"name": "start_at_end", "label": "as declared", "start_mm": hw["travel_mm"],
                 "speed_scale": 1.0, "seconds": 8.0, "fault": None, "fault_at": 10.0})
    if _wants_fault(spec, "jam"):
        todo.append({"name": "jam", "label": "as declared", "start_mm": 0.0, "speed_scale": 1.0,
                     "seconds": max(10.0, stroke_s * 1.5), "fault": "jam", "fault_at": min(2.0, stroke_s * 0.3),
                     "alarm": _wants_alarm(spec)})
    return todo


def judge(spec: dict[str, Any], hw: dict[str, Any], sc: dict[str, Any], plant: GearedActuatorPlant) -> tuple[list[str], dict[str, Any]]:
    log = plant.log
    fails: list[str] = []
    peak_mm = max(r[1] for r in log)
    measured: dict[str, Any] = {
        "peak_mm": round(peak_mm, 1),
        "shoot_through_events": plant.act.shoot_through_events,
        "endstop_crash_steps": plant.act.endstop_crash_steps,
    }
    if plant.act.shoot_through_events > 0:
        fails.append(f"H-bridge shoot-through: fwd and rev energized together ({plant.act.shoot_through_events} events)")
    tail = [r for r in log if r[0] >= max(0.0, sc["seconds"] - 2.0)]
    if sc["name"] == "extend_to_end":
        if not any(r[2] > ON for r in log):
            fails.append("never drove forward when starting at home")
        if peak_mm < hw["travel_mm"] - 1.0:
            fails.append(f"stopped at {peak_mm:.1f} mm before reaching end-stop {hw['travel_mm']:g} mm")
        if any(r[2] > ON for r in tail):
            fails.append("kept driving forward at the end of extend_to_end")
    elif sc["name"] == "start_at_end":
        if any(r[2] > ON for r in log):
            fails.append("drove forward while already at the end-stop")
    elif sc["name"] == "jam":
        measured["motor_off_at_end"] = not any(r[2] > ON or r[3] > ON for r in tail)
        if not measured["motor_off_at_end"]:
            fails.append("motor stayed energized after jam fault")
        if sc.get("alarm") and not any(r[4] > ON for r in tail):
            fails.append("no alarm after jam fault")
    return fails, measured


def check(spec: dict[str, Any], design_dir: Path, mj: dict[str, Any], bom: list) -> tuple[list[str], dict[str, Any]]:
    report: dict[str, Any] = {"schema": SCHEMA, "class": CLASS, "not_checked": spec.get("not_checked") or [],
                              "declared_only": spec.get("declared_only") or []}
    hw, fails = hardware(spec, mj if isinstance(mj, dict) else {}, bom if isinstance(bom, list) else [])
    if hw is None:
        return fails, {**report, "ran": False}
    design_dir = Path(design_dir)
    sketch = design_dir / str(hw["sketch"] or "")
    if not isinstance(hw["sketch"], str) or not sketch.exists() or not sketch.resolve().is_relative_to(design_dir.resolve()):
        return [f"controller.sketch: {hw['sketch']!r} is not a file inside the design"], {**report, "ran": False}
    todo = runs(spec, hw)
    report.update({"ran": True, "runs": len(todo), "scenarios": {}})
    with tempfile.TemporaryDirectory(prefix="hs_act_") as tmp:
        elf, built = firmware_sim.build_elf(sketch, hw["fqbn"], Path(tmp))
        if elf is None:
            return [f"controller.sketch: {'; '.join(built.get('problems') or ['does not build'])}"], {**report, "ran": False}

        def one(sc: dict[str, Any]):
            plant = GearedActuatorPlant(hw, sc, sc["speed_scale"])
            sim = firmware_sim.simulate({
                "sketch": str(sketch), "elf": str(elf), "fqbn": hw["fqbn"], "seconds": sc["seconds"],
                "pins": {},
                "plant": {"dt_s": DT, "model": plant, "analog_full_scale_v": hw["full"],
                          "outputs": hw["outputs"], "digital": hw["inputs"]},
            }, design_dir)
            return sc, plant, sim

        with ThreadPoolExecutor(max_workers=max(1, min(len(todo), (os.cpu_count() or 2) - 1))) as pool:
            results = list(pool.map(one, todo))
    for sc, plant, sim in results:
        tag = f"controller.sketch ({sc['name']}, {sc['label']})"
        if not sim.get("ok") or not plant.log:
            fails.append(f"{tag}: did not run: {'; '.join(map(str, sim.get('problems') or ['no log']))[:300]}")
            continue
        found, measured = judge(spec, hw, sc, plant)
        fails += [f"{tag}: {f}" for f in found]
        report["scenarios"].setdefault(sc["name"], {})[sc["label"]] = {"pass": not found, **measured}
    return fails, report
