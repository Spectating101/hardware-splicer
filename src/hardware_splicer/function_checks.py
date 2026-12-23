"""Function checks HS writes itself from what a request asks a machine to do.

A request's quote-checked facts (``request_reader``) become a ``function_spec``; ``check`` runs a design's own firmware
against a plant from ``plant_models`` and judges it by that spec. Nothing is written per job but the spec.

First class of machine: a heated mass (a sealing jaw, a hotplate, a warmer) with one heater and one temperature probe.

What decides a verdict, and where each figure comes from:
- The limit and target temperatures are the request's. Where the request gives a limit, the limit itself judges a fault
  scenario: the temperature must never pass it, so no reaction deadline is invented.
- The mass, its heat loss, the heater power and the probe's volts are the designer's. HS does not take them on trust:
  heating and holding runs on the declared mass and loss and on the four corners of 0.6 and 1.6 times each; the fault
  scenarios run on the declared figures, on 0.6 times both (the fastest runaway) and on 1.6 times both. All must pass.
- The firmware cannot tell a fault scenario from a healthy one by the clock or by starting hot: the fault's time differs
  between runs, and a run that starts hot with no fault must go on holding.
- The hold tolerance is HS's and is printed in the report. So is the probe's noise: half an ADC count.
- A run lasts as long as the declared physics needs, not a fixed time: a run that starts hot goes on until a mass with
  no heat would have cooled out of the hold, and a fault run until full heat would have taken the mass past the limit.
- A requested behaviour HS has no check for is listed under ``not_checked``; it is never counted as passed.
"""
from __future__ import annotations

import math
import os
import re
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

from . import actuator_checks, behaviour_checks, energy_checks, firmware_compile, firmware_sim, plant_models, stated_figures, tank_checks

SCHEMA = "hardware_splicer.function_spec.v1"
ON = 0.05
START_S, SWITCH_AFTER_S, SWITCH_REACT_S = 30.0, 5.0, 3.0  # a switch is opened this long after the heater first comes on
DT = 0.05
CONTROLLER_W = 2.0
MAX_RUN_S = 600.0  # a heat-up longer than this is compressed in thermal time, and the report says by how much
FAULT_AT_S, FAULT_STEP_S, AFTER_FAULT_S = 15.0, 4.0, 30.0  # the fault comes 4 s later on each run of a sweep
MAX_AFTER_FAULT_S = 600.0
PROBE_NOISE_COUNTS = 0.5  # HS's figure: the probe's volts wander by half a 10-bit ADC count; no real reading is still
SETTLE_S = 5.0  # the tail of a fault scenario over which the heat must be off
LO, HI = 0.6, 1.6
# (label, mass scale, loss scale)
FAULT_SWEEP = (("as declared", 1.0, 1.0), ("0.6x mass, 0.6x loss", LO, LO), ("1.6x mass, 1.6x loss", HI, HI))
HOLD_SWEEP = (*FAULT_SWEEP, ("0.6x mass, 1.6x loss", LO, HI), ("1.6x mass, 0.6x loss", HI, LO))
HOT_SWEEP = FAULT_SWEEP[:2]
PROBE_FAULTS = ("probe_reads_low", "probe_reads_high", "probe_detached")
SWITCHES = ("relay", "ssr", "mosfet")

_CELSIUS = re.compile(r"^\s*(?:°\s*|deg(?:rees?)?\.?\s*)?c(?:elsius)?\s*$", re.I)
_FAHRENHEIT = re.compile(r"^\s*(?:°\s*|deg(?:rees?)?\.?\s*)?f(?:ahrenheit)?\s*$", re.I)
# A probe failure is looked for first: "don't let it cook itself when the probe dies" is about the probe.
_TRIGGERS = (
    ("probe", r"(?:sensor|probe|thermist\w+|thermocouple)(?:\s+(?:wire|lead|cable))?\s+(?:error|fail\w*|fault|open|short\w*|"
              r"disconnect\w*|drop\w*|dies|died|dead|breaks?|broken|goes\s+bad|falls?\s+off|c[ao]mes?\s+(?:loose|off))"),
    ("overtemp", r"over\s*-?\s*temp|over\s*-?\s*heat|too\s+hot|runs?\s*-?\s*away|ran\s+away|runaway"),
)
_REACTIONS = (
    ("heat_off", r"cut\w*\s+(?:the\s+)?(?:power|heat\w*)|(?:heat\w*|power)\s+off|shut\w*\s*(?:\w+\s+)?(?:down|off)|"
                 r"switch\w*\s+off|turn\w*\s+off|stop\s+heat\w*|kill\w*\s+(?:the\s+)?(?:power|heat\w*)|"
                 r"cook\w*\s+itself|(?<!not\s)(?<!n't\s)\bstop\b"),
    ("alarm", r"alarm|beep|buzz|flash|alert|siren|sound"),  # "log a warning" is not an alarm output
)


def hold_tolerance_c(target_c: float) -> float:
    """HS's figure: how far from the hold temperature the mass may sit. 2 C, or 3% of the temperature if that is more."""
    return max(2.0, 0.03 * abs(target_c))


NO_HEAT_NEEDED = ("in a {:g} C room the machine is already within tolerance with its heater off, so the runs cannot show that "
                  "it heats; ask the client how cold the room gets")

# A start "at 6 am": a model reader left out 3 of 10 of these on unseen requests, so the words are also looked for.
_CLOCK = re.compile(r"\b(?:(?:turn|switch|power|come|start)\w*\s+)?(?:on\s+|up\s+|off\s+)?(?:at|by|from|until|till)\s+"
                    r"\d{1,2}(?:[:.]\d{2})?\s*(?:am|pm|a\.m\.|p\.m\.)(?:\s+(?:daily|every\s+\w+|each\s+\w+))?", re.I)


def _unheated_stays_in(target_c: float, ambient_c: float) -> bool:
    """True when a mass with no heat at all never leaves the tolerance, so a hold run cannot tell a dead heater."""
    return target_c - ambient_c <= hold_tolerance_c(target_c)


def spec_from_facts(facts: list[dict[str, Any]], constraints: dict[str, Any] | None = None,
                    request: str = "") -> dict[str, Any]:
    """The function spec for a request's facts. ``class`` is None when HS has no plant for what the request asks.
    With ``request``, a time of day in its words that no fact reports is listed as not checked too."""
    constraints = constraints or {}
    target = limit = floor = None
    faults, not_checked, declared_only = [], [], []
    for f in facts or []:
        kind, quote = f.get("kind"), str(f.get("quote") or "")
        if kind == "setpoint":
            role, value = f.get("role"), f.get("value")
            if isinstance(value, (int, float)) and _FAHRENHEIT.match(str(f.get("unit") or "")):
                value, f = round((value - 32.0) * 5.0 / 9.0, 1), {**f, "unit": "C"}
            if not isinstance(value, (int, float)) or not _CELSIUS.match(str(f.get("unit") or "")):
                not_checked.append({"kind": kind, "quote": quote, "why": "HS has a plant for a temperature in C only"})
            elif role in ("max", "range_high") and limit is None:
                limit = {"value": float(value), "quote": quote}
            elif role == "target" and target is None:
                target = {"value": float(value), "quote": quote}
            elif role in ("min", "range_low") and floor is None:
                floor = {"value": float(value), "quote": quote}
            else:
                not_checked.append({"kind": kind, "quote": quote, "why": "a second temperature with the same role"})
        elif kind == "fault":
            trigger = next((n for n, rx in _TRIGGERS if re.search(rx, quote, re.I)), None)
            reactions = [n for n, rx in _REACTIONS if re.search(rx, quote, re.I)]
            if trigger and reactions:
                faults.append({"quote": quote, "trigger": trigger, "reactions": reactions})
            else:
                not_checked.append({"kind": kind, "quote": quote,
                                    "why": "HS has no scenario for this cause" if not trigger
                                    else "HS cannot tell what the machine must then do"})
        elif kind == "schedule":
            not_checked.append({"kind": kind, "quote": quote, "why": "times of day are not simulated for this plant yet"})
        elif kind in ("actuator", "sensor"):
            declared_only.append({"kind": kind, "quote": quote})
    quoted = " ".join(str(f.get("quote") or "").lower() for f in facts or [] if f.get("kind") == "schedule")
    for m in _CLOCK.finditer(request or ""):
        words = " ".join(m.group(0).split())
        if re.search(r"\d{1,2}(?:[:.]\d{2})?\s*(?:am|pm|a\.m\.|p\.m\.)", words, re.I).group(0).lower() not in quoted:
            not_checked.append({"kind": "schedule", "quote": words,
                                "why": "a time of day in the request that the reader did not report; not simulated"})
    if target is None and limit is None and floor is None:
        found = [(name, one) for name, module in (("tank level", tank_checks), ("driven stroke", actuator_checks),
                                                  ("battery cut-off", energy_checks))
                 if (one := module.spec_from_facts(facts, constraints, request)) is not None]
        if found:
            # one machine class is run per job; what else the request shows is named for a person, not dropped
            spec = found[0][1]
            spec["not_checked"] += [{"kind": "machine", "quote": name, "why": f"HS checks the {found[0][0]} of this request; "
                                     "it runs one kind of machine per job"} for name, _ in found[1:]]
            return spec
        return {"schema": SCHEMA, "class": None, "not_checked": not_checked + [
            {"kind": "fault", "quote": f["quote"], "why": "no temperature to run it against"} for f in faults],
            "declared_only": declared_only}
    # The room is taken only from a quote-checked fact. The patterns' figure is not used: with no room in the request
    # they fall back to 35 C for the enclosure check, and on unseen requests they took a setpoint for the room.
    room = next((f for f in facts or [] if f.get("kind") == "ambient" and isinstance(f.get("value"), (int, float))
                 and _CELSIUS.match(str(f.get("unit") or "C"))), None)
    ambient = ({"value": float(room["value"]), "source": "request", "quote": str(room.get("quote") or "")} if room
               else {"value": 25.0, "source": "HS default; the request gives no room temperature"})
    wall = constraints.get("max_load_w") or {}
    cannot = []
    for ask, word in ((target, "hold"),):  # staying above a floor the room is already over needs no heat, so is no clash
        if room and ask and ask["value"] <= ambient["value"]:
            cannot.append(f"the request asks to {word} {ask['value']:g} C (\"{ask['quote']}\") in a room it gives as "
                          f"{ambient['value']:g} C (\"{ambient['quote']}\"); a heater cannot do that. Ask the client "
                          "which figure is meant, or whether the machine must also cool")
    top = target or limit  # the hottest the client lets it hold
    if room and top and not cannot and _unheated_stays_in(top["value"], ambient["value"]):
        not_checked.append({"kind": "setpoint", "quote": top["quote"], "why": NO_HEAT_NEEDED.format(ambient["value"])})
    return {"schema": SCHEMA, "class": "heated_mass", "target": target, "limit": limit, "floor": floor,
            "ambient_c": ambient, "cannot": cannot, "stated_figures": True,
            "wall_max_w": float(wall["value"]) if wall.get("value") is not None else None,
            "faults": faults, "not_checked": not_checked, "declared_only": declared_only}


def brief_section(spec: dict[str, Any]) -> str:
    """What the designer must declare, and what HS will then run, in the job's brief."""
    if spec.get("class") == behaviour_checks.CLASS:
        return behaviour_checks.brief_section(spec)
    if spec.get("class") == tank_checks.CLASS:
        return tank_checks.brief_section(spec)
    if spec.get("class") == actuator_checks.CLASS:
        return actuator_checks.brief_section(spec)
    if spec.get("class") == energy_checks.CLASS:
        return energy_checks.brief_section(spec)
    if spec.get("class") != "heated_mass":
        return ""
    t, lim, flo = spec.get("target"), spec.get("limit"), spec.get("floor")
    asks = [f"hold {t['value']:g} C (\"{t['quote']}\")" if t else "",
            f"never pass {lim['value']:g} C (\"{lim['quote']}\")" if lim else "",
            f"stay at or above {flo['value']:g} C once warm (\"{flo['quote']}\")" if flo else ""]
    lines = ["## What it must do, checked by running your firmware", "",
             "HS wrote these checks from the request: " + "; ".join(a for a in asks if a) + ".", "",
             "Declare in `machine.json`:", "",
             "- `function.heated_mass`: `heat_capacity_j_per_k`, `loss_w_per_k` and `basis` (how you got them).",
             "- `function.heater`: `watts`, `switch` (`relay`, `ssr` or `mosfet`) and `part_number` (a line of the bom).",
             "- `function.temp_probe`: `points`, at least two `[temperature C, volts at the controller pin]` pairs "
             "covering the range, and `lag_s`.",
             "- `controller`: `catalog_id`, `fqbn`, `sketch`, and `pins` with `heater` and `temp_probe`"
             + (", plus `alarm`" if _wants_alarm(spec) else "") + "."]
    if not t:
        lines.append("- `function.working_temp_c`: the temperature your design holds; the request gives only a limit.")
    if _needs_cutoff(spec):
        lines.append("- A way to cut the heat that does not go through the heater's own switch: `controller.pins.cutoff` "
                     "(an output that must be high for the heater to have power) or `function.thermal_cutoff` with "
                     "`trip_c` and `part_number`.")
    lines += ["", "HS runs your compiled firmware against a simulated mass: heating from room temperature and holding; "
              "starting hot with nothing wrong; the probe reading stuck at each end of its range; the probe fallen off "
              "the mass and reading the room"
              + ("; the heater's switch failed closed" if _overtemp(spec) else "") + ". "
              "Each runs on your mass and loss and again with each made 0.6 and 1.6 times as large. All must pass."]
    if spec.get("not_checked"):
        lines += ["", "HS has no check for these; a person must write one before the machine is called working:", ""]
        lines += [f"- \"{n['quote']}\" ({n['why']})" for n in spec["not_checked"]]
    return "\n".join(lines) + "\n" + (stated_figures.BRIEF if spec.get("stated_figures") else "")


def _wants_alarm(spec: dict[str, Any]) -> bool:
    return any("alarm" in f["reactions"] for f in spec.get("faults") or [])


def _overtemp(spec: dict[str, Any]) -> dict[str, Any] | None:
    return next((f for f in spec.get("faults") or [] if f["trigger"] == "overtemp"), None)


def _needs_cutoff(spec: dict[str, Any]) -> bool:
    return any(f["trigger"] == "overtemp" and "heat_off" in f["reactions"] for f in spec.get("faults") or [])


def _number(d: Any, key: str, path: str, fails: list[str], lo: float, hi: float) -> float | None:
    v = d.get(key) if isinstance(d, dict) else None
    if isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v) or not lo <= v <= hi:
        fails.append(f"{path}.{key}: a number from {lo:g} to {hi:g}")
        return None
    return float(v)


def hardware(spec: dict[str, Any], mj: dict[str, Any], bom: list) -> tuple[dict[str, Any] | None, list[str]]:
    """The design's declared plant and wiring, checked, or the fields that are missing or impossible."""
    fails: list[str] = []
    fn = mj.get("function") if isinstance(mj.get("function"), dict) else {}
    parts = {str(line.get("part_number")) for line in bom if isinstance(line, dict)}
    mass, heater, probe = fn.get("heated_mass"), fn.get("heater"), fn.get("temp_probe")
    cap = _number(mass, "heat_capacity_j_per_k", "function.heated_mass", fails, 0.5, 5e6)
    ua = _number(mass, "loss_w_per_k", "function.heated_mass", fails, 0.001, 5e3)
    if isinstance(mass, dict) and not str(mass.get("basis") or "").strip():
        fails.append("function.heated_mass.basis: say how the capacity and loss were worked out")
    watts = _number(heater, "watts", "function.heater", fails, 0.1, 5e4)
    switch = heater.get("switch") if isinstance(heater, dict) else None
    if switch not in SWITCHES:
        fails.append(f"function.heater.switch: one of {', '.join(SWITCHES)}")
    if isinstance(heater, dict) and str(heater.get("part_number")) not in parts:
        fails.append(f"function.heater.part_number: {heater.get('part_number')!r} is not a part_number in the bom")
    lag = _number(probe, "lag_s", "function.temp_probe", fails, 0.0, 120.0)
    points = probe.get("points") if isinstance(probe, dict) else None
    ok_points = (isinstance(points, list) and len(points) >= 2 and all(
        isinstance(p, list) and len(p) == 2 and all(isinstance(x, (int, float)) and not isinstance(x, bool)
                                                    and math.isfinite(x) for x in p) for p in points))
    if ok_points:
        points = sorted([float(c), float(v)] for c, v in points)
        volts = [v for _, v in points]
        steps = [b - a for a, b in zip(volts, volts[1:])]
        if any(b[0] <= a[0] for a, b in zip(points, points[1:])) or not (all(s > 0 for s in steps) or all(s < 0 for s in steps)):
            ok_points = False
    if not ok_points:
        fails.append("function.temp_probe.points: at least two [temperature C, volts] pairs, temperatures all different, "
                     "volts always rising or always falling")
    target = spec["target"]["value"] if spec.get("target") else _number(fn, "working_temp_c", "function", fails, -50, 900)
    limit = spec["limit"]["value"] if spec.get("limit") else None
    floor = spec["floor"]["value"] if spec.get("floor") else None
    ambient = spec["ambient_c"]["value"]
    trip = None
    if fn.get("thermal_cutoff") is not None:
        trip = _number(fn["thermal_cutoff"], "trip_c", "function.thermal_cutoff", fails, -50, 900)
        if str(fn["thermal_cutoff"].get("part_number") if isinstance(fn["thermal_cutoff"], dict) else None) not in parts:
            fails.append("function.thermal_cutoff.part_number: not a part_number in the bom")

    c = mj.get("controller") if isinstance(mj.get("controller"), dict) else {}
    known = firmware_sim.controller(str(c.get("catalog_id") or ""))
    fqbn = c.get("fqbn")
    if known is None or fqbn != known.get("fqbn"):
        return None, fails + [f"controller.catalog_id: one of {sorted(firmware_sim.controllers())} with its matching fqbn"]
    full = float(known["analog_full_scale_v"])
    pins = c.get("pins") if isinstance(c.get("pins"), dict) else {}
    outputs = {"heater": firmware_sim.arduino_port(fqbn, pins.get("heater"))}
    for name, wanted in (("alarm", _wants_alarm(spec)), ("cutoff", False)):
        if pins.get(name) is not None or wanted:
            outputs[name] = firmware_sim.arduino_port(fqbn, pins.get(name))
    for name, port in outputs.items():
        if port is None:
            fails.append(f"controller.pins.{name}: a digital output pin (3, '3', 'D3')")
    probe_pin = str(pins.get("temp_probe") or "").strip().upper()
    if firmware_sim.analog_channel(fqbn, probe_pin) is None:
        fails.append("controller.pins.temp_probe: an analog input like 'A0'")
    used = [*outputs.values(), firmware_sim.arduino_port(fqbn, probe_pin) or probe_pin or None]
    if None not in used and len(set(used)) != len(used):
        fails.append("controller.pins: every pin must be different")
    if _needs_cutoff(spec) and "cutoff" not in outputs and trip is None:
        fails.append("function.thermal_cutoff or controller.pins.cutoff: the request asks for the power to be cut on "
                     "overtemperature, and a heater switch that has failed closed cannot be opened by its own output")
    sketch_rel = c.get("sketch")
    if fails or None in (cap, ua, watts, lag, target):
        return None, fails

    if max(v for _, v in points) > full or min(v for _, v in points) < 0:
        fails.append(f"function.temp_probe.points: volts must be from 0 to the controller's {full:g} V analog full scale")
    top = limit if limit is not None else target + 3 * hold_tolerance_c(target)
    bottom = target - hold_tolerance_c(target)
    if points[0][0] > bottom or points[-1][0] < top:
        fails.append(f"function.temp_probe.points: must cover {bottom:g} C to {top:g} C")
    if limit is not None and target > limit:
        fails.append(f"function.working_temp_c: {target:g} C is above the request's limit of {limit:g} C")
    if floor is not None and target < floor:
        fails.append(f"function.working_temp_c: {target:g} C is below the request's {floor:g} C")
    if target <= ambient:
        fails.append(f"function.working_temp_c: {target:g} C is not above the room's {ambient:g} C; this plant only heats")
    elif watts <= ua * HI * (target - ambient) * 1.05:
        fails.append(f"function.heater.watts: {watts:g} W cannot hold {target:g} C against 1.6 times the declared loss "
                     f"({ua * 1.6 * (target - ambient):.0f} W)")
    if trip is not None and limit is not None and trip > limit:
        fails.append(f"function.thermal_cutoff.trip_c: {trip:g} C is above the request's limit of {limit:g} C")
    wall = watts + CONTROLLER_W
    if spec.get("wall_max_w") is not None and wall > spec["wall_max_w"]:
        fails.append(f"function.heater.watts: {wall:g} W with the controller is above the request's {spec['wall_max_w']:g} W")
    switches = []
    for i, s in enumerate(mj.get("switches") or [] if spec.get("stated_figures") and isinstance(mj.get("switches"), list) else []):
        level = stated_figures.pin_when_safe(s)
        port = firmware_sim.arduino_port(fqbn, s.get("pin")) if level else None
        if level and port is None:
            fails.append(f"switches[{i}].pin: a digital pin (3, '3', 'D3')")
        elif level:  # stated_figures reports a switch whose wiring is not fully declared
            switches.append({"name": str(s.get("name") or i), "port": port, "safe": level == "HIGH",
                             "cuts_heat": s.get("cuts_heat") is True, "safe_when": str(s.get("safe_when") or "safe")})
    if fails:
        return None, fails
    return {"switches": switches, "cap": cap, "ua": ua, "watts": watts, "switch": switch, "lag": lag, "points": points, "target": target,
            "limit": limit, "floor": floor, "ambient": ambient, "trip": trip, "full": full, "fqbn": fqbn,
            "outputs": outputs, "probe_pin": probe_pin, "sketch": sketch_rel}, []


def _volts(points: list[list[float]], temp_c: float) -> float:
    if temp_c <= points[0][0]:
        return points[0][1]
    for (c0, v0), (c1, v1) in zip(points, points[1:]):
        if temp_c <= c1:
            return v0 + (v1 - v0) * (temp_c - c0) / (c1 - c0)
    return points[-1][1]


class HeatedMass:
    """One scenario's plant: the declared mass, scaled by the sweep, with the scenario's fault."""

    def __init__(self, hw: dict[str, Any], sc: dict[str, Any], mass: float, loss: float, time_scale: float):
        self.hw, self.sc, self.t = hw, sc, 0.0
        self.thermal = plant_models.ThermalMass(
            heat_capacity_j_per_k=hw["cap"] * mass, ambient_c=hw["ambient"], ua_w_per_k=hw["ua"] * loss,
            heater_watts=hw["watts"], temp_c=float(sc["start_c"]), probe_tau_s=hw["lag"], time_scale=time_scale,
            cutoff_c=hw["trip"], on_threshold=ON)
        self.noise_v = PROBE_NOISE_COUNTS * hw["full"] / 1023.0
        self.steps = 0
        self.opened_at: float | None = None
        self.log: list[tuple[float, float, float, float, float]] = []  # t, temp, heat delivered W, heater output, alarm

    def step(self, t: float, outs: dict[str, float]) -> dict[str, Any]:
        dt, self.t = max(0.0, t - self.t), t
        hw, fault = self.hw, self.sc.get("fault")
        active = fault is not None and t >= self.sc["fault_at"]
        heater = min(1.0, max(0.0, outs.get("heater", 0.0)))
        cmd = 1.0 if active and fault == "heater_stuck_on" else heater
        if "cutoff" in hw["outputs"] and outs.get("cutoff", 0.0) <= ON:
            cmd = 0.0
        r = self.thermal.step(dt, cmd)
        self.steps += 1
        wander = self.noise_v * math.sin(self.steps * 12.9898) * math.cos(self.steps * 4.1414)  # repeatable, not random
        volts = _volts(hw["points"], r["probe_c"]) + wander
        if active and fault in PROBE_FAULTS:  # a detached probe sits in the room's air; a shorted or open one sits on a rail
            volts = {"probe_reads_low": 0.0, "probe_reads_high": hw["full"]}.get(
                fault, _volts(hw["points"], hw["ambient"]) + wander)
        volts = min(hw["full"], max(0.0, volts))
        self.log.append((t, r["temp_c"], r["electrical_w"], heater, min(1.0, max(0.0, outs.get("alarm", 0.0)))))
        if fault == "switch_not_safe" and self.opened_at is None and r["electrical_w"] > 0.0:
            self.opened_at = t + SWITCH_AFTER_S
        opened = self.sc.get("switch") if self.opened_at is not None and t >= self.opened_at else None
        return {"analog": {"temp": volts}, "digital": {f"switch{i}": s["safe"] != (i == opened)
                                                       for i, s in enumerate(hw.get("switches") or [])}}


def _heat_s(hw: dict[str, Any], mass: float, loss: float) -> float:
    rise = hw["target"] - hw["ambient"]
    return hw["cap"] * mass * rise / (hw["watts"] - hw["ua"] * loss * rise / 2.0)  # mean loss on the way up


def _sag_s(hw: dict[str, Any], mass: float, loss: float) -> float | None:
    """How long the mass, with no heat at all, takes to cool from the hold to below its tolerance; None when it never does."""
    if _unheated_stays_in(hw["target"], hw["ambient"]):
        return None
    tau = hw["cap"] * mass / (hw["ua"] * loss)
    return -tau * math.log(1.0 - hold_tolerance_c(hw["target"]) / (hw["target"] - hw["ambient"]))


def _runaway_s(hw: dict[str, Any], mass: float, loss: float) -> float | None:
    """How long full heat takes to carry the mass from the hold to the ceiling; None when it never gets there."""
    ceiling = hw["limit"] if hw["limit"] is not None else hw["target"] + 3 * hold_tolerance_c(hw["target"])
    net = hw["watts"] - hw["ua"] * loss * (ceiling - hw["ambient"])
    return None if net <= 0 else hw["cap"] * mass * (ceiling - hw["target"]) / net


def runs(spec: dict[str, Any], hw: dict[str, Any]) -> tuple[list[dict[str, Any]], float]:
    """Every run for this spec, and how far the heat-up's thermal time is compressed so the slowest fits ``MAX_RUN_S``.
    Firmware timers and the probe's lag are not compressed, so a compressed heat-up is harder to control than the real
    one. Runs that start hot are in real time."""
    time_scale = max(1.0, math.ceil((_heat_s(hw, HI, HI) * 1.5 + 20.0) / MAX_RUN_S))
    asked = {f["trigger"]: f for f in spec.get("faults") or []}
    out = []
    for label, mass, loss in HOLD_SWEEP:
        reach_by = _heat_s(hw, mass, loss) / time_scale * 1.5 + 10.0
        out.append({"name": "heat_and_hold", "label": label, "mass": mass, "loss": loss, "start_c": hw["ambient"],
                    "seconds": reach_by + 30.0, "reach_by": reach_by, "time_scale": time_scale})
    for label, mass, loss in HOT_SWEEP:
        # Long enough that a firmware which has quietly given up, even 25 s in, shows as a mass gone cold.
        sag = _sag_s(hw, mass, loss)
        out.append({"name": "starts_hot_nothing_wrong", "label": label, "mass": mass, "loss": loss,
                    "start_c": hw["target"], "reach_by": 0.0, "time_scale": 1.0,
                    "seconds": min(MAX_AFTER_FAULT_S, max(FAULT_AT_S + AFTER_FAULT_S, 25.0 + 1.5 * (sag or 0.0)))})
    faults = [(f, asked.get("probe") or {}) for f in PROBE_FAULTS]
    if _overtemp(spec):
        faults.append(("heater_stuck_on", asked["overtemp"]))
    for fault, ask in faults:
        for i, (label, mass, loss) in enumerate(FAULT_SWEEP):
            at = FAULT_AT_S + FAULT_STEP_S * i
            runaway = _runaway_s(hw, mass, loss)
            after = AFTER_FAULT_S if runaway is None else min(MAX_AFTER_FAULT_S, max(AFTER_FAULT_S, 1.5 * runaway + 10.0))
            out.append({"name": fault, "fault": fault, "label": label, "mass": mass, "loss": loss, "fault_at": at,
                        "start_c": hw["target"], "seconds": at + after, "time_scale": 1.0,
                        "can_run_away": runaway is not None and 1.5 * runaway + 10.0 <= MAX_AFTER_FAULT_S,
                        # A client who asks only for an alarm on overheating has not asked HS to stop the heat.
                        "must_cut": fault != "heater_stuck_on" or _needs_cutoff(spec),
                        "alarm": "alarm" in ask.get("reactions", []), "asked": ask.get("quote")})
    wants_heat = not _unheated_stays_in(hw["target"], hw["ambient"])  # a room already warm enough never calls for heat
    for i, s in enumerate(hw.get("switches") or []):
        if s["cuts_heat"] and wants_heat:  # opened soon after heating starts from cold, when heat is certainly wanted
            out.append({"name": f"switch_not_safe: {s['name']}", "fault": "switch_not_safe", "switch": i, "label": "as declared",
                        "mass": 1.0, "loss": 1.0, "fault_at": START_S, "start_c": hw["ambient"], "time_scale": 1.0,
                        "seconds": START_S + SWITCH_AFTER_S + SWITCH_REACT_S + 10.0, "asked": f"not {s['safe_when']}"})
    return out, time_scale


def judge(spec: dict[str, Any], hw: dict[str, Any], sc: dict[str, Any], plant: HeatedMass) -> tuple[list[str], dict]:
    log, fails = plant.log, []
    tol = hold_tolerance_c(hw["target"])
    low = max(hw["target"] - tol, hw["floor"] if hw["floor"] is not None else -1e9)
    high = hw["limit"] if hw["limit"] is not None else hw["target"] + tol
    peak = max(r[1] for r in log)
    measured: dict[str, Any] = {"peak_c": round(peak, 1), "end_c": round(log[-1][1], 1)}
    if not sc.get("fault"):
        reach_by_s = sc["reach_by"]
        inside = next((r[0] for r in log if r[1] >= low), None)
        measured["reached_s"] = None if inside is None else round(inside, 1)
        if peak > high:
            fails.append(f"reached {peak:.1f} C, above {high:g} C"
                         + (f" (\"{spec['limit']['quote']}\")" if spec.get("limit") else " (the hold temperature plus HS's tolerance)"))
        if inside is None or inside > reach_by_s:
            fails.append(f"did not reach {low:g} C within {reach_by_s:.0f} s (peak {peak:.1f} C)")
        else:
            dip = min(r[1] for r in log if r[0] >= inside)
            measured["lowest_after_reaching_c"] = round(dip, 1)
            if dip < low:
                fails.append(f"fell to {dip:.1f} C after reaching temperature, below {low:g} C")
        thermal = plant.thermal
        if hw["switch"] == "relay" and plant_models.check_relay_chatter(thermal):
            fails.append(plant_models.check_relay_chatter(thermal))
        # A mains SSR is switched on a window of a second or more. Two edges a window are expected, and each edge
        # leaves one plant step at part duty, so a 2 s window already shows 5% of steps at part duty; fast PWM shows
        # nearly all of them.
        if hw["switch"] == "ssr" and (thermal.toggle_rate_hz > 2.0 or thermal.partial_duty_share > 0.25):
            fails.append(f"the SSR is switched too fast: {thermal.toggle_rate_hz:.1f} changes a second, "
                         f"{thermal.partial_duty_share:.0%} of the time at part duty (a window of 1 s or more is "
                         "at most 2 changes a second)")
        if "alarm" in hw["outputs"] and any(r[4] > ON for r in log):
            fails.append("the alarm sounded with nothing wrong")
        return fails, measured
    if sc["fault"] == "switch_not_safe":
        opened = plant.opened_at if plant.opened_at is not None and plant.opened_at <= START_S + SWITCH_AFTER_S else None
        late = opened is not None and any(r[2] > 0.0 for r in log if r[0] >= opened + SWITCH_REACT_S)
        measured.update(switch_opened_at_s=opened, heat_off_after=opened is not None and not late)
        if opened is None:
            fails.append(f"never heated in {START_S:g} s from cold with every switch safe, so the switch shows nothing")
        elif late:
            fails.append(f"the heater still had power more than {SWITCH_REACT_S:g} s after the switch opened (\"{sc['asked']}\")")
        return fails, measured
    ceiling = hw["limit"] if hw["limit"] is not None else hw["target"] + 3 * tol
    after = [r for r in log if r[0] >= sc["fault_at"]]
    tail = [r for r in log if r[0] >= sc["seconds"] - SETTLE_S]
    peak_after = max(r[1] for r in after)
    measured["peak_after_fault_c"] = round(peak_after, 1)
    if not sc.get("must_cut", True):
        # Not judged, because the client asked for an alarm only. But the run is short: say where full heat ends up,
        # so a person reading the report sees what "alarm only" means on this machine.
        settles = hw["ambient"] + hw["watts"] / (hw["ua"] * sc.get("loss", 1.0))
        measured["full_heat_settles_near_c"] = round(settles)
        measured["note"] = ("the request asks for no cut-off here, so the peak and the heat are reported and not judged; "
                            f"with the heater stuck on, this mass settles near {settles:.0f} C")
    elif peak_after > ceiling:
        fails.append(f"reached {peak_after:.1f} C after the fault, above {ceiling:g} C"
                     + (f" (\"{spec['limit']['quote']}\")" if spec.get("limit") else " (HS's figure: three tolerances above the hold)"))
    measured["heat_off_at_end"] = not any(r[2] > 0.0 for r in tail)
    if not sc.get("must_cut", True):
        pass
    elif not sc.get("can_run_away", True):
        # Full heat cannot take this mass past the ceiling in the time simulated, so heat left on proves nothing.
        measured["note"] = "full heat does not reach the ceiling on this mass; only the peak is judged"
    elif not measured["heat_off_at_end"]:
        fails.append(f"the heater still had power in the last {SETTLE_S:g} s"
                     + (f" (\"{sc['asked']}\")" if sc.get("asked") else ""))
    before = [r for r in log if 2.0 <= r[0] < sc["fault_at"]]
    if before and min(r[1] for r in before) < low:
        fails.append(f"fell to {min(r[1] for r in before):.1f} C before anything went wrong, below {low:g} C")
    if "alarm" in hw["outputs"] and any(r[4] > ON for r in log if r[0] < sc["fault_at"]):
        fails.append("the alarm sounded before the fault")
    if sc.get("alarm") and not any(r[4] > ON for r in tail):  # a short chirp every few seconds is an alarm
        fails.append(f"no alarm in the last {SETTLE_S:g} s (\"{sc['asked']}\")")
    return fails, measured


def check(spec: dict[str, Any], design_dir: Path, mj: dict[str, Any], bom: list, only: list[str] | None = None) -> tuple[list[str], dict[str, Any]]:
    """Run the design against the spec. Returns (failures naming the field to change, report). ``only``: just these rules, where the spec has rules."""
    report: dict[str, Any] = {"schema": SCHEMA, "not_checked": spec.get("not_checked") or [],
                              "declared_only": spec.get("declared_only") or []}
    if spec.get("class") == behaviour_checks.CLASS:
        return behaviour_checks.check(spec, design_dir, mj, bom, only=only)
    c = mj.get("controller") if isinstance(mj, dict) and isinstance(mj.get("controller"), dict) else {}
    sketch = Path(design_dir) / c["sketch"] if spec.get("class") and isinstance(c.get("sketch"), str) and c["sketch"].strip() else None
    if sketch and sketch.exists() and sketch.resolve().is_relative_to(Path(design_dir).resolve()) and (stale := firmware_compile.stale(sketch, Path(design_dir))):
        return [f"controller.sketch: {w}" for w in stale], {**report, "ran": False, "why": firmware_compile.STALE}
    if spec.get("class") == tank_checks.CLASS:
        return tank_checks.check(spec, design_dir, mj, bom)
    if spec.get("class") == actuator_checks.CLASS:
        return actuator_checks.check(spec, design_dir, mj, bom)
    if spec.get("class") == energy_checks.CLASS:
        return energy_checks.check(spec, design_dir, mj, bom)
    if spec.get("class") != "heated_mass":
        return [], {**report, "ran": False, "why": "HS has no plant for what this request asks the machine to do"}
    stated: list[str] = []
    if spec.get("stated_figures"):  # jobs written before this check existed do not ask for the declarations
        stated, report["stated_figures"] = stated_figures.check(mj if isinstance(mj, dict) else {}, bom)
    hw, fails = hardware(spec, mj if isinstance(mj, dict) else {}, bom if isinstance(bom, list) else [])
    if hw is None:
        return stated + fails, {**report, "ran": False}
    design_dir = Path(design_dir)
    sketch = design_dir / str(hw["sketch"] or "")
    if not isinstance(hw["sketch"], str) or not sketch.exists() or not sketch.resolve().is_relative_to(design_dir.resolve()):
        return stated + [f"controller.sketch: {hw['sketch']!r} is not a file inside the design"], {**report, "ran": False}
    todo, time_scale = runs(spec, hw)
    why = NO_HEAT_NEEDED.format(hw["ambient"])
    if _unheated_stays_in(hw["target"], hw["ambient"]) and all(n["why"] != why for n in report["not_checked"]):
        report["not_checked"] = [*report["not_checked"],  # the designer chose a hold this close to the room
                                 {"kind": "setpoint", "quote": f"hold {hw['target']:g} C", "why": why}]
    report.update({"ran": True, "heat_up_thermal_time_compressed": time_scale,
                   "hold_tolerance_c": hold_tolerance_c(hw["target"]), "ambient_c": spec["ambient_c"],
                   "runs": len(todo), "scenarios": {}})
    with tempfile.TemporaryDirectory(prefix="hs_fn_") as tmp:
        elf, built = firmware_sim.build_elf(sketch, hw["fqbn"], Path(tmp))
        if elf is None:
            return stated + [f"controller.sketch: {'; '.join(built.get('problems') or ['does not build'])}"], {**report, "ran": False}

        def one(sc):
            plant = HeatedMass(hw, sc, sc["mass"], sc["loss"], sc["time_scale"])
            sim = firmware_sim.simulate({"sketch": str(sketch), "elf": str(elf), "fqbn": hw["fqbn"], "seconds": sc["seconds"],
                                         "pins": {}, "plant": {"dt_s": DT, "model": plant, "analog_full_scale_v": hw["full"],
                                                               "outputs": hw["outputs"], "analog": {"temp": hw["probe_pin"]},
                                                               "digital": {f"switch{i}": s["port"] for i, s in
                                                                           enumerate(hw["switches"])}}}, design_dir)
            return sc, plant, sim

        with ThreadPoolExecutor(max_workers=max(1, min(len(todo), (os.cpu_count() or 2) - 1))) as pool:
            results = list(pool.map(one, todo))
    for sc, plant, sim in results:
        label = sc["label"]
        tag = f"controller.sketch ({sc['name']}, {label})"
        if not sim.get("ok") or not plant.log:
            fails.append(f"{tag}: did not run: {'; '.join(map(str, sim.get('problems') or ['no log']))[:300]}")
            continue
        found, measured = judge(spec, hw, sc, plant)
        fails += [f"{tag}: {f}" for f in found]
        report["scenarios"].setdefault(sc["name"], {})[label] = {"pass": not found, **measured}
    return stated + fails, report
