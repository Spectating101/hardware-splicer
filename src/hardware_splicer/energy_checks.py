"""Function checks for a fourth machine class: battery / solar energy management.

Reuses ``plant_models.EnergyBudget`` and ``firmware_sim`` with the same authority rule as ``function_checks``:
only quoted facts come from the request, HS defaults are labelled as HS defaults, unmodeled asks stay in
``not_checked``, time compression is reported explicitly, and simulation passes are never physical proof.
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
CLASS = "energy_battery"
ON = 0.05
DT = 0.1
NOISE_COUNTS = 0.5
LO = 0.6
SWEEP = (("as declared", 1.0), ("0.6x capacity", LO))

_BATTERY_WORDS = re.compile(r"\b(battery|batteries|lipo|lifepo4|18650|lead[- ]?acid|solar\s+(?:panel|charger|node)|power\s+bank|ups|off[- ]?grid)\b", re.I)
_GUARD_WORDS = re.compile(r"\b(low[- ]?volt\w*|lvd|cut\s*-?\s*off|disconnect|reconnect|deep\s+discharge|under[- ]?volt\w*|brown\s*out|load\s+shed|backup|recharge|soc)\b", re.I)
_TRIGGERS = (
    ("low_voltage", r"low[- ]?volt\w*|under[- ]?volt\w*|deep\s+discharge|battery\s+(?:low|dead|empty|drains?)|runs?\s+low|below\s+\d"),
)
_RUNS = {"low_voltage": {"load_off", "alarm"}}
BOOT_S = 1.5
REACT_S = 2.0  # seconds the firmware has, once the bus passes a threshold, to have switched the load
_REACTIONS = (
    ("load_off", r"cut\w*\s*(?:the\s+)?(?:load|power|output)|disconnect|shed|shut\w*\s*(?:down|off)|disable\w*|turn\w*\s+off|stop"),
    ("alarm", r"alarm|beep|buzz|flash|alert|siren|sound"),
)


def looks_like_battery(facts: list[dict[str, Any]], request: str) -> bool:
    text = " ".join([request or "", *(str(f.get("quote") or "") for f in facts or [])])
    return bool(_BATTERY_WORDS.search(text) and _GUARD_WORDS.search(text))


def _v_from_request(request: str, kind: str) -> dict[str, Any] | None:
    if kind == "cutoff":
        m = re.search(r"\b(?:cut\s*-?\s*off|disconnect|shed|shut\s*down|below|under|drops?\s+(?:to|below))\s*(?:at\s+)?(\d+(?:\.\d+)?)\s*V\b", request, re.I)
    else:
        m = re.search(r"\b(?:reconnect|resume|turn\s+back\s+on|above|reaches?)\s*(?:at\s+)?(\d+(?:\.\d+)?)\s*V\b", request, re.I)
    if not m:
        return None
    val = float(m.group(1))
    if not (0.5 <= val <= 100.0):
        return None
    return {"value": val, "source": "request", "quote": m.group(0).strip()}


def spec_from_facts(
    facts: list[dict[str, Any]],
    constraints: dict[str, Any] | None = None,
    request: str = "",
) -> dict[str, Any] | None:
    """Return an ``energy_battery`` function spec when the request describes LVD/reconnect battery control."""
    if not looks_like_battery(facts, request):
        return None
    cutoff_v = _v_from_request(request, "cutoff")
    reconnect_v = _v_from_request(request, "reconnect")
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
                    "why": "HS has no battery scenario for this cause" if not trigger else "HS cannot tell what the battery manager must then do",
                })
        elif kind == "schedule":
            not_checked.append({"kind": kind, "quote": quote, "why": "times of day are not simulated for this plant yet"})
        elif kind in ("actuator", "sensor"):
            declared_only.append({"kind": kind, "quote": quote})
        elif kind == "setpoint":
            unit = str(f.get("unit") or "").strip().lower()
            val, role = f.get("value"), f.get("role")
            if isinstance(val, (int, float)) and unit in ("v", "volt", "volts"):
                if role in ("min", "range_low") and cutoff_v is None:
                    cutoff_v = {"value": float(val), "source": "request", "quote": quote}
                elif role in ("range_high", "target") and reconnect_v is None:
                    reconnect_v = {"value": float(val), "source": "request", "quote": quote}
                elif quote not in {str((v or {}).get("quote")) for v in (cutoff_v, reconnect_v)} and not any(
                        (v or {}).get("value") == float(val) for v in (cutoff_v, reconnect_v)):
                    not_checked.append({"kind": kind, "quote": quote, "why": "a further voltage; HS checks one cutoff and one reconnect"})
            else:
                not_checked.append({"kind": kind, "quote": quote, "why": "HS energy_battery checks bus voltage cutoff/reconnect only"})

    # No default: 10.8 V is right for one battery and absurd for another, and the client has not named theirs.
    cutoff_v = cutoff_v or {"value": None, "source": "yours to choose for the battery; the request gives no cutoff voltage"}
    reconnect_v = reconnect_v or {"value": None, "source": "yours to choose; the request gives no reconnect voltage"}
    faults, left = class_checks.split_faults(faults, _RUNS)
    not_checked += left
    cannot: list[str] = []
    if None not in (cutoff_v["value"], reconnect_v["value"]) and cutoff_v["value"] >= reconnect_v["value"]:
        cannot.append(
            f"the cutoff voltage ({cutoff_v['value']:g} V) is not below the reconnect voltage ({reconnect_v['value']:g} V); "
            "a load-shed controller needs hysteresis (cutoff < reconnect)"
        )
    return {
        "schema": SCHEMA,
        "class": CLASS,
        "cutoff_v": cutoff_v,
        "reconnect_v": reconnect_v,
        "cannot": cannot,
        "faults": faults,
        "not_checked": not_checked,
        "declared_only": declared_only,
    }


def _wants_alarm(spec: dict[str, Any]) -> bool:
    return any("alarm" in f["reactions"] for f in spec.get("faults") or [])


def _said(v: dict[str, Any]) -> str:
    return f"{v['value']:g} V ({v['source']})" if v["value"] is not None else f"a voltage ({v['source']})"


def brief_section(spec: dict[str, Any]) -> str:
    if spec.get("class") != CLASS:
        return ""
    cv, rv = spec["cutoff_v"], spec["reconnect_v"]
    lines = [
        "## What it must do, checked by running your firmware (battery / energy manager)",
        "",
        "HS wrote these checks from the request: disconnect the load at or below " + _said(cv)
        + ", and reconnect it once the battery recovers to " + _said(rv) + ".",
        "",
        "Declare in `machine.json`:",
        "",
        "- `function.energy_battery`: `capacity_wh`, `nominal_v`, `v_full`, `v_empty`, `r_internal_ohm`, `load_w`, "
        "`pv_charge_w`, `cutoff_v`, `reconnect_v`, `divider_ratio` (pin volts / bus volts, <= full scale at `v_full`), "
        "`battery_part_number` (a line of the bom), and `basis`.",
        "- `controller`: `catalog_id`, `fqbn`, `sketch`, and `pins` with `load_enable` (output, HIGH = load connected), "
        "`vbus` (analog input pin reading `v_bus * divider_ratio`)"
        + (", `alarm` (output)" if _wants_alarm(spec) else "")
        + ".",
        "",
        "A voltage the request gives must be the one you declare. HS runs your compiled firmware against "
        "`plant_models.EnergyBudget`, faster than real time (the report says by how much): discharging past cutoff (1.0x and "
        "0.6x capacity), recharging past reconnect, and starting full. The load must go off within "
        f"{REACT_S:g} s of the bus reaching cutoff and not before it, and must stay off until reconnect. Give `pv_charge_w` "
        "as what your charger delivers; at 0 HS charges at 1.5 times the load and says so.",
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
    eb = fn.get("energy_battery")
    parts = {str(line.get("part_number")) for line in bom if isinstance(line, dict)}
    cap_wh = _number(eb, "capacity_wh", "function.energy_battery", fails, 0.5, 5e4)
    nom_v = _number(eb, "nominal_v", "function.energy_battery", fails, 1.0, 100.0)
    v_full = _number(eb, "v_full", "function.energy_battery", fails, 1.0, 120.0)
    v_empty = _number(eb, "v_empty", "function.energy_battery", fails, 0.5, 119.0)
    r_int = _number(eb, "r_internal_ohm", "function.energy_battery", fails, 0.0, 20.0)
    load_w = _number(eb, "load_w", "function.energy_battery", fails, 0.1, 1e4)
    pv_w = _number(eb, "pv_charge_w", "function.energy_battery", fails, 0.0, 1e4)
    cutoff_v = _number(eb, "cutoff_v", "function.energy_battery", fails, 0.5, 120.0)
    reconnect_v = _number(eb, "reconnect_v", "function.energy_battery", fails, 0.5, 120.0)
    divider = _number(eb, "divider_ratio", "function.energy_battery", fails, 0.01, 1.0)
    fails += class_checks.match_request(cutoff_v, spec.get("cutoff_v"), "function.energy_battery.cutoff_v", "V", 0.05)
    fails += class_checks.match_request(reconnect_v, spec.get("reconnect_v"), "function.energy_battery.reconnect_v", "V", 0.05)
    if isinstance(eb, dict) and not str(eb.get("basis") or "").strip():
        fails.append("function.energy_battery.basis: say how battery and divider figures were worked out")
    if isinstance(eb, dict) and str(eb.get("battery_part_number")) not in parts:
        fails.append(f"function.energy_battery.battery_part_number: {eb.get('battery_part_number')!r} is not a part_number in the bom")
    if v_empty is not None and v_full is not None and v_empty >= v_full:
        fails.append("function.energy_battery: v_empty must be below v_full")
    if cutoff_v is not None and reconnect_v is not None and cutoff_v >= reconnect_v:
        fails.append("function.energy_battery: cutoff_v must be below reconnect_v")
    if cutoff_v is not None and v_empty is not None and cutoff_v < v_empty:
        fails.append("function.energy_battery.cutoff_v: cannot be below v_empty")
    if reconnect_v is not None and v_full is not None and reconnect_v > v_full:
        fails.append("function.energy_battery.reconnect_v: cannot exceed v_full")

    c = mj.get("controller") if isinstance(mj.get("controller"), dict) else {}
    known = firmware_sim.controller(str(c.get("catalog_id") or ""))
    fqbn = c.get("fqbn")
    if known is None or fqbn != known.get("fqbn"):
        return None, fails + [f"controller.catalog_id: one of {sorted(firmware_sim.controllers())} with its matching fqbn"]
    full = float(known["analog_full_scale_v"])
    if divider is not None and v_full is not None and v_full * divider > full:
        fails.append(f"function.energy_battery.divider_ratio: v_full * divider ({v_full * divider:.2f} V) exceeds ADC full scale {full:g} V")
    pins = c.get("pins") if isinstance(c.get("pins"), dict) else {}
    outputs = {"load_enable": firmware_sim.arduino_port(fqbn, pins.get("load_enable"))}
    if pins.get("alarm") is not None or _wants_alarm(spec):
        outputs["alarm"] = firmware_sim.arduino_port(fqbn, pins.get("alarm"))
    for name, port in outputs.items():
        if port is None:
            fails.append(f"controller.pins.{name}: a digital pin number (e.g. 3 or '3')")
    vbus_pin = str(pins.get("vbus") or "").strip().upper()
    if not re.fullmatch(r"A\d{1,2}", vbus_pin) or firmware_sim.arduino_port(fqbn, vbus_pin) is None:
        fails.append("controller.pins.vbus: an analog pin (e.g. 'A0')")
    sketch_rel = c.get("sketch")
    if not isinstance(sketch_rel, str) or not sketch_rel.strip():
        fails.append("controller.sketch: path to the firmware sketch inside design/")
    if fails:
        return None, fails
    return {
        "capacity_wh": cap_wh, "nominal_v": nom_v, "v_full": v_full, "v_empty": v_empty,
        "r_internal_ohm": r_int, "load_w": load_w, "pv_charge_w": pv_w,
        "cutoff_v": cutoff_v, "reconnect_v": reconnect_v, "divider_ratio": divider,
        "full": full, "fqbn": fqbn, "outputs": outputs, "vbus_pin": vbus_pin, "sketch": sketch_rel,
    }, []


class EnergyBudgetPlant:
    """Thin ``firmware_sim`` adapter around ``plant_models.EnergyBudget`` with explicit time scaling."""

    def __init__(self, hw: dict[str, Any], sc: dict[str, Any], cap_scale: float = 1.0):
        self.hw, self.sc, self.t = hw, sc, 0.0
        self.time_scale = float(sc.get("time_scale", 1.0))
        self.energy = plant_models.EnergyBudget(
            capacity_wh=hw["capacity_wh"] * cap_scale,
            nominal_v=hw["nominal_v"],
            v_full=hw["v_full"],
            v_empty=hw["v_empty"],
            r_internal_ohm=hw["r_internal_ohm"],
            soc_pct=float(sc["start_soc_pct"]),
            cutoff_v=0.0,  # let the firmware itself own the disconnect decision
            reconnect_v=0.0,
        )
        self.noise_v = NOISE_COUNTS * hw["full"] / 1023.0
        self.steps = 0
        self.log: list[tuple[float, float, float, float, float]] = []  # t, bus_v, soc_pct, load_on, alarm

    def step(self, t: float, outs: dict[str, float]) -> dict[str, Any]:
        dt = max(0.0, t - self.t) * self.time_scale
        self.t = t
        load_on = 1.0 if outs.get("load_enable", 0.0) > ON else 0.0
        alarm = 1.0 if outs.get("alarm", 0.0) > ON else 0.0
        pv_w = float(self.sc.get("pv_charge_w", 0.0)) if t >= float(self.sc.get("pv_at_s", 0.0)) else 0.0
        r = self.energy.step(dt, self.hw["load_w"] * load_on, pv_charge_w=pv_w)
        bus_v = float(r["bus_v"])
        self.log.append((t, bus_v, float(r["soc_pct"]), load_on, alarm))
        self.steps += 1
        wander = self.noise_v * math.sin(self.steps * 12.9898) * math.cos(self.steps * 4.1414)
        pin_v = min(self.hw["full"], max(0.0, bus_v * self.hw["divider_ratio"] + wander))
        return {"analog": {"vbus": pin_v}}


def _soc_at(hw: dict[str, Any], volts: float) -> float:
    return 100.0 * (volts - hw["v_empty"]) / (hw["v_full"] - hw["v_empty"])


def runs(spec: dict[str, Any], hw: dict[str, Any]) -> tuple[list[dict[str, Any]], float]:
    """Scenarios placed around the design's own thresholds: a run that starts already below cutoff shows nothing."""
    sag = hw["load_w"] / hw["v_empty"] * hw["r_internal_ohm"]
    cut_soc = min(95.0, max(0.0, _soc_at(hw, hw["cutoff_v"] + sag)))
    start = min(99.0, cut_soc + 15.0)
    drain_s = hw["capacity_wh"] * max(start - cut_soc, 2.0) / 100.0 / hw["load_w"] * 3600.0
    drain_scale = max(1.0, drain_s / 10.0)
    charge_w = hw["pv_charge_w"] or hw["load_w"] * 1.5
    low = max(1.0, cut_soc - 3.0)
    rise_s = hw["capacity_wh"] * max(_soc_at(hw, hw["reconnect_v"]) - low, 2.0) / 100.0 / (charge_w * 0.9) * 3600.0
    charge_scale = max(1.0, rise_s / 12.0)
    todo: list[dict[str, Any]] = [
        {"name": "discharge_cutoff", "label": label, "start_soc_pct": start, "cap_scale": scale,
         "pv_charge_w": 0.0, "pv_at_s": 999.0, "seconds": drain_s / drain_scale + 6.0, "time_scale": drain_scale,
         "alarm": _wants_alarm(spec)}
        for label, scale in SWEEP
    ]
    todo.append({
        "name": "solar_recharge", "label": "as declared", "start_soc_pct": low, "cap_scale": 1.0,
        "pv_charge_w": charge_w, "pv_at_s": 3.0, "seconds": 3.0 + rise_s / charge_scale + 5.0, "time_scale": charge_scale,
        "charge": "as declared" if hw["pv_charge_w"] else "HS default, 1.5 x the load; the design declares no charging",
        "alarm": False,
    })
    todo.append({
        "name": "start_full", "label": "as declared", "start_soc_pct": 97.0, "cap_scale": 1.0,
        "pv_charge_w": 0.0, "pv_at_s": 999.0, "seconds": 10.0, "time_scale": 1.0,
        "alarm": False,
    })
    return todo, round(max(drain_scale, charge_scale), 2)


def judge(spec: dict[str, Any], hw: dict[str, Any], sc: dict[str, Any], plant: EnergyBudgetPlant) -> tuple[list[str], dict[str, Any]]:
    log = plant.log
    fails: list[str] = []
    # what the firmware can tell apart: two counts of the converter, seen through the divider, and 1 % of the threshold
    tol = 2.0 * hw["full"] / 1023.0 / hw["divider_ratio"] + 0.01 * hw["cutoff_v"]
    measured: dict[str, Any] = {"min_bus_v": round(min(r[1] for r in log), 2), "min_soc_pct": round(min(r[2] for r in log), 1)}
    tail = [r for r in log if r[0] >= max(0.0, sc["seconds"] - 3.0)]
    settled = [r for r in log if r[0] >= BOOT_S]  # the firmware may take a moment to switch the load on or off at power-up
    first_off = next((i for i, r in enumerate(settled) if r[3] <= ON), None)
    early = next((r for a, r in zip(settled, settled[1:]) if a[3] <= ON < r[3] and a[1] < hw["reconnect_v"] - tol), None)
    if sc["name"] == "discharge_cutoff":
        measured["load_off_at_end"] = not any(r[3] > ON for r in tail)
        crossed = next((r[0] for r in settled if r[1] < hw["cutoff_v"] - tol), None)
        late = [r for r in log if crossed is not None and r[0] > crossed + REACT_S and r[3] > ON]
        if first_off is None or late:
            worst = min((r[1] for r in late), default=measured["min_bus_v"])
            fails.append(f"load stayed enabled down to {worst:.2f} V, below cutoff {hw['cutoff_v']:g} V")
        else:
            at = settled[first_off - 1][1] if first_off else settled[0][1]  # the bus before the load came off it
            measured["load_off_at_v"] = round(at, 2)
            if at > hw["cutoff_v"] + tol:
                fails.append(f"load was cut at {at:.2f} V, above cutoff {hw['cutoff_v']:g} V")
        if early:
            fails.append(f"load came back on at {early[1]:.2f} V, before reconnect {hw['reconnect_v']:g} V")
        if sc.get("alarm") and not any(r[4] > ON for r in tail):
            fails.append("no alarm after low-voltage cutoff")
    elif sc["name"] == "solar_recharge":
        measured["charging"] = sc["charge"]
        measured["load_reconnected"] = first_off is not None and any(r[3] > ON for r in settled[first_off:])
        if first_off is None:
            fails.append(f"load was on from the start with the battery below cutoff {hw['cutoff_v']:g} V")
        elif not measured["load_reconnected"]:
            fails.append(f"load never reconnected after charging raised the bus above {hw['reconnect_v']:g} V")
        if early:
            fails.append(f"load came back on at {early[1]:.2f} V, before reconnect {hw['reconnect_v']:g} V")
    elif sc["name"] == "start_full":
        if any(r[3] <= ON for r in tail):
            fails.append("load was disconnected while battery was near full")
        if "alarm" in hw["outputs"] and any(r[4] > ON for r in log):
            fails.append("alarm sounded while battery was healthy and full")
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
    todo, time_scale = runs(spec, hw)
    report.update({"ran": True, "time_compressed": time_scale, "runs": len(todo), "scenarios": {}})
    with tempfile.TemporaryDirectory(prefix="hs_eng_") as tmp:
        elf, built = firmware_sim.build_elf(sketch, hw["fqbn"], Path(tmp))
        if elf is None:
            return [f"controller.sketch: {'; '.join(built.get('problems') or ['does not build'])}"], {**report, "ran": False}

        def one(sc: dict[str, Any]):
            plant = EnergyBudgetPlant(hw, sc, sc["cap_scale"])
            sim = firmware_sim.simulate({
                "sketch": str(sketch), "elf": str(elf), "fqbn": hw["fqbn"], "seconds": sc["seconds"],
                "pins": {},
                "plant": {"dt_s": DT, "model": plant, "analog_full_scale_v": hw["full"],
                          "outputs": hw["outputs"], "analog": {"vbus": hw["vbus_pin"]}},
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
