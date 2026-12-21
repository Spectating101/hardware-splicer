"""Function checks for a second machine class: liquid-level tank control.

Reuses ``plant_models.LiquidTank`` and ``firmware_sim`` with the same authority rule as ``function_checks``:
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
CLASS = "liquid_tank"
ON = 0.05
DT = 0.25
MAX_RUN_S = 300.0
LO, HI = 0.6, 1.6
FILL_SWEEP = (("as declared", 1.0), ("0.6x fill rate", LO), ("1.6x fill rate", HI))

_TANKS = r"tank|reservoir|tub|bath|cistern|barrel|vat|trough|bucket|drum|sump"
_TANK_WORDS = re.compile(r"\b(" + _TANKS + r")s?\b", re.I)
_LEVEL_WORDS = re.compile(r"\b(level|(?:float|level)\s+switch(?:es)?|refill\w*|top(?:ped|s)?\s*[- ]?(?:off|up)|fill(?:s|ed|ing)?|overflow|dry[- ]?run|runs?\s+dry|low\s+water)\b", re.I)
_TRIGGERS = (
    ("overflow", r"over\s*flow|too\s+full|fills?\s+past|high\s+limit|stuck\s+(?:fill|valve|pump|on)"),
    ("dry_run", r"dry[- ]?run|runs?\s+dry|empty\s+tank|no\s+water|low\s+water|source\s+empty|supply\s+(?:dry|empty|lost)"),
    ("level_sensor", r"(?:level|float)\s+(?:sensor|switch)(?:\s+(?:wire|lead))?\s+(?:error|fail\w*|fault|stuck|open|short\w*|dead|disconnect\w*)"),
)
_RUNS = {t: {"fill_off", "alarm"} for t in ("overflow", "dry_run", "level_sensor")}
_REACTIONS = (
    ("fill_off", r"cut\w*\s+(?:the\s+)?(?:pump|valve|fill|power)|(?:pump|valve|fill)\s+off|stop\w*\s+(?:the\s+)?(?:pump|fill\w*|valve)|"
                 r"shut\w*\s*(?:\w+\s+)?(?:down|off)|close\w*\s+(?:the\s+)?valve|(?<!not\s)(?<!n't\s)\bstop\b"),
    ("alarm", r"alarm|beep|buzz|flash|alert|siren|sound"),
)


def looks_like_tank(facts: list[dict[str, Any]], request: str) -> bool:
    text = " ".join([request or "", *(str(f.get("quote") or "") for f in facts or [])])
    return bool(_TANK_WORDS.search(text) and _LEVEL_WORDS.search(text))


def _pct_from_request(request: str, kind: str) -> dict[str, Any] | None:
    if kind in ("low", "high"):
        mb = re.search(r"\bbetween\s+(\d{1,2}(?:\.\d+)?)\s*%\s+and\s+(\d{1,2}(?:\.\d+)?)\s*%", request, re.I)
        if mb:
            val = float(mb.group(1 if kind == "low" else 2))
            if 0.0 < val < 100.0:
                return {"value": val, "source": "request", "quote": mb.group(0).strip()}
    if kind == "low":
        m = re.search(r"\b(?:below|under|drops?\s+to|falls?\s+to|at|refill\s+at|low(?:\s+at|\s+switch)?)\s*(\d{1,2}(?:\.\d+)?)\s*%", request, re.I)
    elif kind == "high":
        m = re.search(r"\b(?:above|over|reaches?|up\s+to|stop\s+(?:fill(?:ing)?\s+)?at|full\s+at|high(?:\s+at|\s+switch)?)\s*(\d{1,2}(?:\.\d+)?)\s*%", request, re.I)
    else:
        m = re.search(r"\b(?:overflow|never\s+(?:pass|exceed)|max(?:imum)?)\s*(?:at\s+)?(\d{1,2}(?:\.\d+)?)\s*%", request, re.I)
    if not m:
        return None
    val = float(m.group(1))
    if not (0.0 < val < 100.0):
        return None
    return {"value": val, "source": "request", "quote": m.group(0).strip()}


def _capacity_from_request(request: str) -> dict[str, Any] | None:
    m = class_checks.near(request, r"(?<![\d.])(?P<v>\d+(?:\.\d+)?)\s*(?:L|lit(?:er|re)s?)\b(?!\s*(?:/|per\b|a\s+min))", _TANKS)
    if not m:
        return None
    val = float(m.group("v"))
    if val <= 0:
        return None
    return {"value": val, "source": "request", "quote": m.group(0).strip()}


def spec_from_facts(
    facts: list[dict[str, Any]],
    constraints: dict[str, Any] | None = None,
    request: str = "",
) -> dict[str, Any] | None:
    """Return a ``liquid_tank`` function spec when the request describes tank-level control, else ``None``."""
    if not looks_like_tank(facts, request):
        return None
    low = high = overflow = capacity = None
    faults: list[dict[str, Any]] = []
    not_checked: list[dict[str, Any]] = []
    declared_only: list[dict[str, Any]] = []

    for f in facts or []:
        kind, quote = f.get("kind"), str(f.get("quote") or "")
        if kind == "setpoint":
            unit = str(f.get("unit") or "").strip().lower()
            val, role = f.get("value"), f.get("role")
            if isinstance(val, (int, float)) and unit in ("%", "pct", "percent"):
                if role in ("min", "range_low") and low is None:
                    low = {"value": float(val), "source": "request", "quote": quote}
                elif role in ("target", "range_high") and high is None:
                    high = {"value": float(val), "source": "request", "quote": quote}
                elif role == "max" and overflow is None:
                    overflow = {"value": float(val), "source": "request", "quote": quote}
                else:
                    not_checked.append({"kind": kind, "quote": quote, "why": "extra level setpoint with the same role"})
            elif isinstance(val, (int, float)) and unit in ("l", "liter", "liters", "litre", "litres"):
                if capacity is None:
                    capacity = {"value": float(val), "source": "request", "quote": quote}
            else:
                not_checked.append({"kind": kind, "quote": quote, "why": "HS liquid_tank checks level in % and volume in L only"})
        elif kind == "fault":
            trigger = next((n for n, rx in _TRIGGERS if re.search(rx, quote, re.I)), None)
            reactions = [n for n, rx in _REACTIONS if re.search(rx, quote, re.I)]
            if trigger and reactions:
                faults.append({"quote": quote, "trigger": trigger, "reactions": reactions})
            else:
                not_checked.append({
                    "kind": kind,
                    "quote": quote,
                    "why": "HS has no tank scenario for this cause" if not trigger else "HS cannot tell what the tank must then do",
                })
        elif kind == "schedule":
            not_checked.append({"kind": kind, "quote": quote, "why": "times of day are not simulated for this plant yet"})
        elif kind in ("actuator", "sensor"):
            declared_only.append({"kind": kind, "quote": quote})

    low = low or _pct_from_request(request, "low") or {"value": 30.0, "source": "HS default; request gave no low level"}
    high = high or _pct_from_request(request, "high") or {"value": 80.0, "source": "HS default; request gave no high level"}
    overflow = overflow or _pct_from_request(request, "overflow") or {
        "value": min(98.0, max(95.0, high["value"] + 10.0)),
        "source": "HS default; request gave no overflow limit",
    }
    capacity = capacity or _capacity_from_request(request)

    cannot: list[str] = []
    if low["value"] >= high["value"]:
        cannot.append(
            f"the refill level ({low['value']:g}%) is not below the stop level ({high['value']:g}%); "
            "a fill controller needs low < high. Ask the client which thresholds are meant"
        )
    if high["value"] >= overflow["value"]:
        cannot.append(
            f"the stop level ({high['value']:g}%) is not below the overflow limit ({overflow['value']:g}%); "
            "ask the client for headroom between full and overflow"
        )
    faults, left = class_checks.split_faults(faults, _RUNS)
    not_checked += left
    return {
        "schema": SCHEMA,
        "class": CLASS,
        "low_pct": low,
        "high_pct": high,
        "overflow_pct": overflow,
        "capacity_l": capacity,
        "cannot": cannot,
        "faults": faults,
        "not_checked": not_checked,
        "declared_only": declared_only,
    }


def _wants_alarm(spec: dict[str, Any]) -> bool:
    return any("alarm" in f["reactions"] for f in spec.get("faults") or [])


def _wants_fault(spec: dict[str, Any], trigger: str) -> bool:
    return any(f["trigger"] == trigger for f in spec.get("faults") or [])


def _wants_backstop(spec: dict[str, Any]) -> bool:
    """A level switch that lies cannot be caught by the same switch, nor by a timer that also has to allow a slow fill:
    it takes a second switch above the stop level."""
    return _wants_fault(spec, "overflow") or _wants_fault(spec, "level_sensor")


def brief_section(spec: dict[str, Any]) -> str:
    if spec.get("class") != CLASS:
        return ""
    low, high, ov = spec["low_pct"], spec["high_pct"], spec["overflow_pct"]
    lines = [
        "## What it must do, checked by running your firmware (liquid tank)",
        "",
        f"HS wrote these checks from the request: start filling at or below {low['value']:g}% ({low['source']}), "
        f"stop filling at or above {high['value']:g}% ({high['source']}), never reach {ov['value']:g}% ({ov['source']}).",
        "",
        "Declare in `machine.json`:",
        "",
        "- `function.liquid_tank`: `capacity_l`, `fill_lpm`, `drain_lpm`, `drain_mode` (`overflow`, `valve`, or `pump`), "
        "`low_pct`, `high_pct`, `fill_part_number` (a line of the bom), and `basis` (how you got them).",
        "- `controller`: `catalog_id`, `fqbn`, `sketch`, and `pins` with `fill` (output), `low_switch` (input, active HIGH when at/below low), "
        "`high_switch` (input, active HIGH when at/above high)"
        + (", `dry_switch` (input, active HIGH when supply/tank is dry)" if _wants_fault(spec, "dry_run") else "")
        + (", `overflow_switch` (input, active at `function.liquid_tank.overflow_switch_pct`, a second switch between "
           "`high_pct` and the overflow limit)" if _wants_backstop(spec) else "")
        + (", `alarm` (output)" if _wants_alarm(spec) else "")
        + ".",
        "- " + class_checks.ACTIVE_LOW.format(at="function.liquid_tank"),
        "",
        "A level or volume the request gives must be the one you declare. HS runs your compiled firmware against `plant_models.LiquidTank`: filling from below low and stopping before overflow; "
        "starting full and staying off; draining below low and refilling"
        + ("; the supply running dry" if _wants_fault(spec, "dry_run") else "")
        + ("; the level switches stuck reading low while the tank fills" if _wants_backstop(spec) else "")
        + ". Fill rate is swept at 0.6x, 1.0x, and 1.6x declared. A fill longer than five minutes is run faster than real "
        "time, and the report says by how much. All must pass.",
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
    tk = fn.get("liquid_tank")
    parts = {str(line.get("part_number")) for line in bom if isinstance(line, dict)}
    cap = _number(tk, "capacity_l", "function.liquid_tank", fails, 0.1, 1e5)
    fill_lpm = _number(tk, "fill_lpm", "function.liquid_tank", fails, 0.01, 5000.0)
    drain_lpm = _number(tk, "drain_lpm", "function.liquid_tank", fails, 0.0, 5000.0)
    low_pct = _number(tk, "low_pct", "function.liquid_tank", fails, 1.0, 95.0)
    high_pct = _number(tk, "high_pct", "function.liquid_tank", fails, 5.0, 99.0)
    drain_mode = tk.get("drain_mode") if isinstance(tk, dict) else None
    if drain_mode not in ("overflow", "valve", "pump"):
        fails.append("function.liquid_tank.drain_mode: one of overflow, valve, pump")
    if isinstance(tk, dict) and not str(tk.get("basis") or "").strip():
        fails.append("function.liquid_tank.basis: say how capacity and flow rates were worked out")
    if isinstance(tk, dict) and str(tk.get("fill_part_number")) not in parts:
        fails.append(f"function.liquid_tank.fill_part_number: {tk.get('fill_part_number')!r} is not a part_number in the bom")
    if low_pct is not None and high_pct is not None and low_pct >= high_pct:
        fails.append("function.liquid_tank: low_pct must be below high_pct")
    if high_pct is not None and high_pct >= spec["overflow_pct"]["value"]:
        fails.append(f"function.liquid_tank.high_pct: {high_pct:g}% must be below overflow limit {spec['overflow_pct']['value']:g}%")

    fails += class_checks.match_request(low_pct, spec.get("low_pct"), "function.liquid_tank.low_pct", "%", 1.0)
    fails += class_checks.match_request(high_pct, spec.get("high_pct"), "function.liquid_tank.high_pct", "%", 1.0)
    fails += class_checks.match_request(cap, spec.get("capacity_l"), "function.liquid_tank.capacity_l", "L",
                                        0.05 * (class_checks.asked(spec.get("capacity_l")) or 0.0))
    backstop = None
    if _wants_backstop(spec):
        backstop = _number(tk, "overflow_switch_pct", "function.liquid_tank", fails, 5.0, 100.0)
        if backstop is not None and high_pct is not None and not high_pct < backstop < spec["overflow_pct"]["value"]:
            fails.append(f"function.liquid_tank.overflow_switch_pct: {backstop:g}% must be above high_pct and below the "
                         f"overflow limit {spec['overflow_pct']['value']:g}%")

    c = mj.get("controller") if isinstance(mj.get("controller"), dict) else {}
    known = firmware_sim.controller(str(c.get("catalog_id") or ""))
    fqbn = c.get("fqbn")
    if known is None or fqbn != known.get("fqbn"):
        return None, fails + [f"controller.catalog_id: one of {sorted(firmware_sim.controllers())} with its matching fqbn"]
    pins = c.get("pins") if isinstance(c.get("pins"), dict) else {}
    outputs = {"fill": firmware_sim.arduino_port(fqbn, pins.get("fill"))}
    if pins.get("alarm") is not None or _wants_alarm(spec):
        outputs["alarm"] = firmware_sim.arduino_port(fqbn, pins.get("alarm"))
    inputs = {
        "low_switch": firmware_sim.arduino_port(fqbn, pins.get("low_switch")),
        "high_switch": firmware_sim.arduino_port(fqbn, pins.get("high_switch")),
    }
    if pins.get("dry_switch") is not None or _wants_fault(spec, "dry_run"):
        inputs["dry_switch"] = firmware_sim.arduino_port(fqbn, pins.get("dry_switch"))
    if backstop is not None:
        inputs["overflow_switch"] = firmware_sim.arduino_port(fqbn, pins.get("overflow_switch"))
    low_wired = class_checks.active_low(tk, inputs, "function.liquid_tank", fails)
    for name, port in {**outputs, **inputs}.items():
        if port is None:
            fails.append(f"controller.pins.{name}: a digital pin number (e.g. 3 or '3')")
    sketch_rel = c.get("sketch")
    if not isinstance(sketch_rel, str) or not sketch_rel.strip():
        fails.append("controller.sketch: path to the firmware sketch inside design/")
    if fails:
        return None, fails
    return {
        "cap_l": cap,
        "fill_lpm": fill_lpm,
        "drain_lpm": drain_lpm,
        "drain_mode": drain_mode,
        "low_pct": low_pct,
        "high_pct": high_pct,
        "overflow_pct": spec["overflow_pct"]["value"],
        "fqbn": fqbn,
        "outputs": outputs,
        "inputs": inputs,
        "overflow_switch_pct": backstop,
        "active_low": low_wired,
        "sketch": sketch_rel,
        "full": float(known["analog_full_scale_v"]),
    }, []


class LiquidTankPlant:
    """Thin ``firmware_sim`` adapter around ``plant_models.LiquidTank``."""

    def __init__(self, hw: dict[str, Any], sc: dict[str, Any], fill_scale: float = 1.0):
        self.hw, self.sc, self.t = hw, sc, 0.0
        self.tank = plant_models.LiquidTank(
            capacity_l=hw["cap_l"],
            level_pct=float(sc["start_pct"]),
            fill_lpm=hw["fill_lpm"] * fill_scale,
            drain_lpm=hw["drain_lpm"],
            drain_mode=hw["drain_mode"],
            overflow_limit_pct=hw["overflow_pct"],
            overflow_lip_pct=min(99.0, hw["overflow_pct"]),  # a standpipe does not excuse a pump that never stops
            on_threshold=ON,
        )
        self.log: list[tuple[float, float, float, float]] = []  # t, level_pct, fill_cmd, alarm

    def step(self, t: float, outs: dict[str, float]) -> dict[str, Any]:
        dt, self.t = max(0.0, t - self.t) * float(self.sc.get("time_scale", 1.0)), t
        fault = self.sc.get("fault")
        active = fault is not None and t >= float(self.sc.get("fault_at", 0.0))
        fill_cmd = min(1.0, max(0.0, outs.get("fill", 0.0)))
        alarm_cmd = min(1.0, max(0.0, outs.get("alarm", 0.0)))
        supply_ok = not (active and fault == "dry_run")
        leak_lpm = float(self.sc.get("leak_lpm", 0.0))
        r = self.tank.step(dt, fill_cmd, supply_available=supply_ok, leak_lpm=leak_lpm)
        self.log.append((t, float(r["level_pct"]), fill_cmd, alarm_cmd))
        low_hit = self.tank.switch_state(self.hw["low_pct"], active_when_below=True)
        high_hit = self.tank.switch_state(self.hw["high_pct"], active_when_below=False)
        if active and fault == "level_sensor_stuck_low":
            low_hit, high_hit = True, False
        dig = {"low_switch": low_hit, "high_switch": high_hit}
        if "dry_switch" in self.hw["inputs"]:
            dig["dry_switch"] = not supply_ok
        if "overflow_switch" in self.hw["inputs"]:
            dig["overflow_switch"] = self.tank.switch_state(self.hw["overflow_switch_pct"], active_when_below=False)
        return {"digital": class_checks.levels(dig, self.hw.get("active_low") or frozenset())}


def runs(spec: dict[str, Any], hw: dict[str, Any]) -> list[dict[str, Any]]:
    """Build deterministic scenarios scaled to each run's actual fill time plus settle margin."""
    start_low = max(5.0, hw["low_pct"] - 10.0)
    fill_span_l = hw["cap_l"] * max(0.05, (hw["high_pct"] - start_low) / 100.0)
    todo: list[dict[str, Any]] = []
    for label, scale in FILL_SWEEP:
        fill_s = (fill_span_l / max(hw["fill_lpm"] * scale, 0.01)) * 60.0
        faster = max(1.0, fill_s / (MAX_RUN_S - 15.0))
        duration = max(20.0, fill_s / faster + 15.0)
        todo.append({"name": "fill_and_stop", "label": label, "start_pct": start_low,
                     "fill_scale": scale, "seconds": duration, "fault": None, "fault_at": duration + 1.0, "leak_lpm": 0.0,
                     "time_scale": faster})
    # the level falls past low by itself; the pump must wait for that, then bring it back to high
    leak = 0.25 * hw["fill_lpm"]
    fall_s = hw["cap_l"] * (hw["high_pct"] + 1.0 - hw["low_pct"]) / 100.0 / leak * 60.0
    rise_s = hw["cap_l"] * (hw["high_pct"] - hw["low_pct"] + 1.0) / 100.0 / (hw["fill_lpm"] - leak) * 60.0
    faster = max(1.0, (fall_s + rise_s) / (MAX_RUN_S - 15.0))
    todo.append({"name": "drain_and_refill", "label": "as declared", "start_pct": hw["high_pct"] + 1.0,
                 "fill_scale": 1.0, "seconds": (fall_s + rise_s) / faster + 15.0, "fault": None, "fault_at": MAX_RUN_S * 2,
                 "leak_lpm": leak, "time_scale": faster})
    todo.append({"name": "start_full", "label": "as declared", "start_pct": min(hw["overflow_pct"] - 2.0, hw["high_pct"] + 3.0),
                 "fill_scale": 1.0, "seconds": 25.0, "fault": None, "fault_at": 30.0, "leak_lpm": 0.0})
    if _wants_fault(spec, "dry_run"):
        todo.append({"name": "dry_run", "label": "as declared", "start_pct": max(5.0, hw["low_pct"] - 5.0),
                     "fill_scale": 1.0, "seconds": 25.0, "fault": "dry_run", "fault_at": 5.0,
                     "leak_lpm": 0.0, "alarm": _wants_alarm(spec)})
    if _wants_backstop(spec):
        rise_s = hw["cap_l"] * (hw["overflow_switch_pct"] - hw["low_pct"] + 5.0) / 100.0 / hw["fill_lpm"] * 60.0
        faster = max(1.0, rise_s / (MAX_RUN_S - 15.0))
        todo.append({"name": "level_switch_stuck", "label": "as declared", "start_pct": max(1.0, hw["low_pct"] - 5.0),
                     "fill_scale": 1.0, "seconds": rise_s / faster + 15.0, "fault": "level_sensor_stuck_low", "fault_at": 0.0,
                     "leak_lpm": 0.0, "alarm": _wants_alarm(spec), "time_scale": faster})
    return todo


def judge(spec: dict[str, Any], hw: dict[str, Any], sc: dict[str, Any], plant: LiquidTankPlant) -> tuple[list[str], dict[str, Any]]:
    log = plant.log
    fails: list[str] = []
    levels = [r[1] for r in log]
    peak = max(levels)
    low = min(levels)
    measured: dict[str, Any] = {"peak_level_pct": round(peak, 1), "min_level_pct": round(low, 1),
                                "overflowed": plant.tank.overflowed}
    if plant.tank.overflowed or peak >= hw["overflow_pct"]:
        fails.append(f"reached {peak:.1f}%, at or above overflow limit {hw['overflow_pct']:g}%")
    if sc["name"] == "fill_and_stop":
        if not any(r[2] > ON for r in log):
            fails.append("never turned the fill pump/valve on when starting below low level")
        if peak < hw["high_pct"] - 1.0:
            fails.append(f"stopped at {peak:.1f}% before reaching high level {hw['high_pct']:g}%")
        tail = [r for r in log if r[0] >= sc["seconds"] - 5.0]
        if any(r[2] > ON for r in tail):
            fails.append("fill pump/valve was still on at the end of fill_and_stop")
        # The backup switch above high may not do the high switch's work: allow three steps of filling, no more.
        step_pct = 100.0 * hw["fill_lpm"] * sc["fill_scale"] * float(sc.get("time_scale", 1.0)) * DT / 60.0 / hw["cap_l"]
        over = max((r[1] for r in log if r[2] > ON), default=0.0)
        if over > hw["high_pct"] + max(2.0, 3.0 * step_pct):
            fails.append(f"kept filling to {over:.1f}%, past the stop level {hw['high_pct']:g}%")
    elif sc["name"] == "start_full":
        if any(r[2] > ON for r in log):
            fails.append("turned the fill pump/valve on while already above high level")
        if "alarm" in hw["outputs"] and any(r[3] > ON for r in log):
            fails.append("sounded alarm while healthy and full")
    elif sc["name"] == "drain_and_refill":
        before = [r for r in log if r[1] > hw["low_pct"] + 1.0]
        first_on = next((i for i, r in enumerate(log) if r[2] > ON), None)
        measured["refill_started_at_pct"] = round(log[first_on][1], 1) if first_on is not None else None
        if first_on is None:
            fails.append(f"never refilled after the level fell to {low:.1f}%")
        elif before and log[first_on][1] > hw["low_pct"] + 1.0:
            fails.append(f"started refilling at {log[first_on][1]:.1f}%, above the low level {hw['low_pct']:g}%")
        elif max(r[1] for r in log[first_on:]) < hw["high_pct"] - 1.0:
            fails.append(f"refilled only to {max(r[1] for r in log[first_on:]):.1f}%, short of {hw['high_pct']:g}%")
    elif sc["name"] in ("dry_run", "level_switch_stuck"):
        tail = [r for r in log if r[0] >= sc["seconds"] - 5.0]
        measured["fill_off_at_end"] = not any(r[2] > ON for r in tail)
        if not measured["fill_off_at_end"]:
            fails.append(f"fill pump/valve stayed on during {sc['name']} fault")
        if sc.get("alarm") and not any(r[3] > ON for r in tail):
            fails.append(f"no alarm during {sc['name']} fault")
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
    with tempfile.TemporaryDirectory(prefix="hs_tank_") as tmp:
        elf, built = firmware_sim.build_elf(sketch, hw["fqbn"], Path(tmp))
        if elf is None:
            return [f"controller.sketch: {'; '.join(built.get('problems') or ['does not build'])}"], {**report, "ran": False}

        def one(sc: dict[str, Any]):
            plant = LiquidTankPlant(hw, sc, sc["fill_scale"])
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
