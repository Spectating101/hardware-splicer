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

from . import class_checks, firmware_sim, plant_models

SCHEMA = "hardware_splicer.function_spec.v1"
CLASS = "geared_actuator"
ON = 0.05
DT = 0.1
MAX_RUN_S = 120.0
STALL_S = 2.0  # how long a motor may push against a stop before the firmware has to have noticed
LO, HI = 0.6, 1.6
SPEED_SWEEP = (("as declared", 1.0), ("0.6x speed", LO), ("1.6x speed", HI))

_ACTUATOR_WORDS = re.compile(r"\b(linear\s+actuator|actuator|shuttle|carriage|gantry|slide|pusher|(?:door|gate|curtain|blind|window|shutter|drawer|vent|lid|roof)\s+(?:opener|motor|drive)|opener|lift|winch|hoist|lead\s*screw|gear\s*motor)s?\b", re.I)
_MOTION_WORDS = re.compile(r"\b(end[- ]?stop|(?:limit|home|end)\s+switch(?:es)?|travels?|stroke|extend|retract|jam\w*|stall\w*|shoot[- ]?through|h[- ]?bridge|reverse)\b", re.I)
_TRIGGERS = (
    ("jam", r"jam\w*|stall\w*|block\w*|obstruct\w*|stuck|over[- ]?current"),
    ("endstop", r"end[- ]?stop|(?:limit|end)\s+switch|over[- ]?travel|crash\w*"),
)
_RUNS = {t: {"stop", "reverse", "alarm"} for t in ("jam", "endstop")}
_TRAVEL_WORDS = r"travel|stroke|slide|shuttle|actuator|rail|extends?|opens?"
_REACTIONS = (
    ("stop", r"stop|halt|cut\w*\s+(?:the\s+)?(?:power|motor)|kill\w*\s+(?:the\s+)?motor|shut\w*\s*(?:down|off)|disable\w*"),
    ("reverse", r"reverse|back\s+off|retract"),
    ("alarm", r"alarm|beep|buzz|flash|alert|siren|sound"),
)


_BOTH_WAYS = re.compile(r"\bopens?\s+(?:and|&|/)\s+closes?\b|\bclos\w+\s+(?:and|&|/)\s+open\w*\b|\bextends?\s+(?:and|&|/)\s+retracts?\b|"
                        r"\bback\s+and\s+forth\b|\bup\s+and\s+down\b|\bopening\s+and\s+closing\b|\breturns?\s+(?:to\s+)?(?:home|the\s+start)\b", re.I)


def looks_like_actuator(facts: list[dict[str, Any]], request: str) -> bool:
    text = " ".join([request or "", *(str(f.get("quote") or "") for f in facts or [])])
    return bool(_ACTUATOR_WORDS.search(text) and _MOTION_WORDS.search(text))


def _travel_from_request(request: str) -> dict[str, Any] | None:
    m = class_checks.near(request, r"(?<![\d.])(?P<v>\d+(?:\.\d+)?)\s*(?P<u>mm|cm|m)\b", _TRAVEL_WORDS)
    if not m:
        return None
    val = float(m.group("v")) * {"mm": 1.0, "cm": 10.0, "m": 1000.0}[m.group("u").lower()]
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

    asked_travel = _travel_from_request(request)
    if asked_travel:  # the stroke is held to the request in ``hardware``, so it is not an unchecked figure
        not_checked = [n for n in not_checked if not (n["kind"] == "setpoint" and _travel_from_request(n["quote"]) is not None
                                                      and _travel_from_request(n["quote"])["value"] == asked_travel["value"])]
    travel = asked_travel or {"value": None, "source": "yours to choose; the request gives no stroke"}
    faults, left = class_checks.split_faults(faults, _RUNS)
    not_checked += left
    return {
        "schema": SCHEMA,
        "class": CLASS,
        "travel_mm": travel,
        "both_ways": both.group(0) if (both := _BOTH_WAYS.search(request or "")) else None,
        "cannot": [],
        "faults": faults,
        "not_checked": not_checked,
        "declared_only": declared_only,
    }


def _wants_alarm(spec: dict[str, Any]) -> bool:
    return any("alarm" in f["reactions"] for f in spec.get("faults") or [])


def _wants_fault(spec: dict[str, Any], trigger: str) -> bool:
    return any(f["trigger"] == trigger for f in spec.get("faults") or [])


def _wants_stall_input(spec: dict[str, Any]) -> bool:
    """A failed end switch shows only as the motor stalling against the stop, so it needs the same input a jam does."""
    return _wants_fault(spec, "jam") or _wants_fault(spec, "endstop")


def brief_section(spec: dict[str, Any]) -> str:
    if spec.get("class") != CLASS:
        return ""
    tr = spec["travel_mm"]
    lines = [
        "## What it must do, checked by running your firmware (geared actuator)",
        "",
        "HS wrote these checks from the request: drive "
        + (f"a {tr['value']:g} mm stroke ({tr['source']})" if tr["value"] is not None else f"the stroke ({tr['source']})")
        + " cleanly to the end-stop without "
        "crashing past it or causing H-bridge shoot-through (both forward and reverse energized).",
        "",
        "Declare in `machine.json`:",
        "",
        "- `function.geared_actuator`: `travel_mm`, `max_speed_mm_s`, `run_current_a`, `stall_current_a`, `motor_part_number` "
        "(a line of the bom), and `basis` (how you got them).",
        "- `controller`: `catalog_id`, `fqbn`, `sketch`, and `pins` with `fwd` (output), `rev` (output), "
        "`home_switch` (input, active HIGH at home), `end_switch` (input, active HIGH at end)"
        + (", `jam_switch` (input, active while the motor is stalled, e.g. from a current sense)" if _wants_stall_input(spec) else "")
        + (", `alarm` (output)" if _wants_alarm(spec) else "")
        + (f". The request asks for both directions (\"{spec['both_ways']}\"), so `start_button` (input) is needed: HS presses it for half a "
           "second at the start of each run. From home it must run to the end; from the end it must run back home and stop there."
           if spec.get("both_ways") else ". If the machine waits for a button, add `start_button` (input): HS presses it for half a second "
           "at the start of each run. Without it the stroke must begin at power-up."),
        "- " + class_checks.ACTIVE_LOW.format(at="function.geared_actuator"),
        "",
        "A stroke the request gives must be the one you declare. HS runs your compiled firmware against `plant_models.GearedActuator`: extending from home and stopping at the end limit "
        "(speed swept at 0.6x, 1.0x, and 1.6x); starting at the end limit without crashing"
        + ("; a jam part way" if _wants_fault(spec, "jam") else "")
        + ("; the end switch dead, so the carriage stalls against the stop" if _wants_fault(spec, "endstop") else "")
        + ". A stroke longer than two minutes is run faster than real time, and the report says by how much. "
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

    fails += class_checks.match_request(travel, spec.get("travel_mm"), "function.geared_actuator.travel_mm", "mm",
                                        0.02 * (class_checks.asked(spec.get("travel_mm")) or 0.0))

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
    if pins.get("jam_switch") is not None or _wants_stall_input(spec):
        inputs["jam_switch"] = firmware_sim.arduino_port(fqbn, pins.get("jam_switch"))
    if pins.get("start_button") is not None or spec.get("both_ways"):
        inputs["start_button"] = firmware_sim.arduino_port(fqbn, pins.get("start_button"))
    low_wired = class_checks.active_low(act, inputs, "function.geared_actuator", fails)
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
        "active_low": low_wired,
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
        self.stalled_fwd_s = self.worst_stall_s = self.last_t = 0.0  # how long the motor was held driving into a stop

    def step(self, t: float, outs: dict[str, float]) -> dict[str, Any]:
        dt, self.t = max(0.0, t - self.t) * float(self.sc.get("time_scale", 1.0)), t
        fault = self.sc.get("fault")
        active = fault is not None and t >= float(self.sc.get("fault_at", 0.0))
        fwd = min(1.0, max(0.0, outs.get("fwd", 0.0)))
        rev = min(1.0, max(0.0, outs.get("rev", 0.0)))
        alarm = min(1.0, max(0.0, outs.get("alarm", 0.0)))
        r = self.act.step(dt, fwd, rev, jam_active=(active and fault == "jam"))
        end_dead = active and fault == "endstop"
        stalled = bool(r["jammed"]) or (bool(r["at_end"]) and fwd > ON) or (bool(r["at_home"]) and rev > ON and t > 0.5)
        self.log.append((t, float(r["position_mm"]), fwd, rev, alarm))
        self.stalled_fwd_s = self.stalled_fwd_s + (t - self.last_t) if stalled and fwd > ON else 0.0
        self.worst_stall_s, self.last_t = max(self.worst_stall_s, self.stalled_fwd_s), t
        dig = {"home_switch": bool(r["at_home"]), "end_switch": bool(r["at_end"]) and not end_dead}
        if "jam_switch" in self.hw["inputs"]:
            dig["jam_switch"] = bool(r["jammed"]) or (end_dead and stalled)
        if "start_button" in self.hw["inputs"]:
            dig["start_button"] = 0.5 <= t < 1.0
        return {"digital": class_checks.levels(dig, self.hw.get("active_low") or frozenset())}


def _faster(stroke_s: float) -> float:
    """How much faster than real time a stroke is run so it fits the longest run HS makes."""
    return max(1.0, stroke_s / (MAX_RUN_S - 5.0))


def runs(spec: dict[str, Any], hw: dict[str, Any]) -> list[dict[str, Any]]:
    stroke_s = hw["travel_mm"] / max(hw["max_speed_mm_s"], 1.0)
    jam_at = (1.0 if "start_button" in (hw.get("inputs") or {}) else 0.0) + 0.3 * stroke_s / _faster(stroke_s)
    todo = [
        {"name": "extend_to_end", "label": label, "start_mm": 0.0, "speed_scale": scale,
         "seconds": max(8.0, stroke_s / scale / _faster(stroke_s / scale) + 5.0), "time_scale": _faster(stroke_s / scale),
         "fault": None, "fault_at": MAX_RUN_S + 1.0}
        for label, scale in SPEED_SWEEP
    ]
    todo.append({"name": "start_at_end", "label": "as declared", "start_mm": hw["travel_mm"],
                 "speed_scale": 1.0, "seconds": 8.0, "fault": None, "fault_at": 10.0})
    if spec.get("both_ways"):
        todo.append({"name": "go_back", "label": "as declared", "start_mm": hw["travel_mm"], "speed_scale": 1.0,
                     "seconds": max(8.0, stroke_s / _faster(stroke_s) + 6.0), "time_scale": _faster(stroke_s), "fault": None, "fault_at": MAX_RUN_S + 1.0})
    if _wants_fault(spec, "endstop"):
        todo.append({"name": "end_switch_dead", "label": "as declared", "start_mm": 0.0, "speed_scale": 1.0,
                     "seconds": stroke_s / _faster(stroke_s) + 8.0, "fault": "endstop", "fault_at": 0.0,
                     "alarm": _wants_alarm(spec), "time_scale": _faster(stroke_s)})
    if _wants_fault(spec, "jam"):
        todo.append({"name": "jam", "label": "as declared", "start_mm": 0.0, "speed_scale": 1.0,
                     "seconds": jam_at + 10.0, "fault": "jam", "fault_at": jam_at, "alarm": _wants_alarm(spec),
                     "time_scale": _faster(stroke_s)})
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
    elif sc["name"] == "go_back":
        low = min(r[1] for r in log)
        measured["lowest_mm"] = round(low, 1)
        if low > 1.0:
            fails.append(f"started at the end, was told to go, and came back only to {low:.1f} mm, not home")
        if any(r[3] > ON for r in tail):
            fails.append("kept driving back after reaching home")
        if any(r[2] > ON for r in log):
            fails.append("drove forward although it was already at the end")
    elif sc["name"] in ("jam", "end_switch_dead"):
        what = "a jam" if sc["name"] == "jam" else "the end switch failed"
        reactions = {x for f in spec.get("faults") or [] if f["trigger"] == sc["fault"] for x in f["reactions"]}
        measured["longest_stall_s"] = round(plant.worst_stall_s, 1)
        if plant.worst_stall_s > STALL_S:
            fails.append(f"drove into the stop for {plant.worst_stall_s:.1f} s after {what}; {STALL_S:g} s is allowed")
        if "stop" in reactions and any(r[2] > ON or r[3] > ON for r in tail):
            fails.append(f"motor stayed energized after {what}")
        if "reverse" in reactions and not any(r[3] > ON for r in log if r[0] >= sc["fault_at"]):
            fails.append(f"never reversed after {what}, which the client asked for")
        if "alarm" in reactions and not any(r[4] > ON for r in log if r[0] >= sc["fault_at"]):
            fails.append(f"no alarm after {what}")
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
    report.update({"ran": True, "runs": len(todo), "scenarios": {},
                   "time_compressed": round(max(float(sc.get("time_scale", 1.0)) for sc in todo), 2)})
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
