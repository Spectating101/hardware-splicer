"""Delivery checks for the Taoyuan tofu-shop soybean soak bath, written by Gemini (Neon), revised by HS.

Plant model:
- Tub: water volume V (L, the tub's 100%), vessel mass m (kg), temperature T (C), level L (% of the tub).
  Heat capacity is V * 4186 + 1500 * m J/K, divided by FAST = 10 (HS) so minutes of simulation stand for
  hours; flows and powers stay real, so the heater power needed to hold 48 C is real.
- Heat in: a 110 V heater switched on/off by one digital output through an SSR or relay, time-proportioned.
  Fast PWM into a mains SSR is refused (HS), and a relay that switches more than once per 2 s on average
  is chattering.
- Heat out: tub loss UA = 4 W/K at 38 C ambient (HS), evaporation from the open, steamy surface
  1.5 W/K per K above ambient (HS), and make-up water entering at 25 C (15 C in the cold scenario) while
  spent water leaves at T. At 48 C and 0.4 L/min the make-up alone takes about 640 W.
- Fill: one digital output opens a fill valve on mains water pressure (0.3-1.0 L/min declared).
- Drain: an overflow standpipe at a declared height (no part, no power), a drain valve, or a drain pump,
  with its flow. A scenario blocks it.
- Level: a low switch is required; a high switch or an analog level sensor may be added.
- Probe: analog input, declared volts at 0 C and 100 C, with a lag.
- Alarm: one digital output (buzzer).
- Wall draw: heater + fill valve + drain + 2 W controller, at most 1100 W (110 V x the 10 A shared
  circuit) at any instant and on a 1 s average.
"""
from __future__ import annotations

import math
import re
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from hardware_splicer import firmware_sim

AMBIENT_C = 38.0
SETPOINT_C = 48.0
HOLD_MIN_C, HOLD_MAX_C = 46.5, 49.5
INLET_C, INLET_COLD_C = 25.0, 15.0           # (HS) Taoyuan tap water; a cold morning main
WATER_J_PER_LK = 4186.0
VESSEL_J_PER_KGK = 1500.0
UA_W_PER_K = 4.0                             # (HS) tub walls
EVAP_W_PER_K2 = 1.5                          # (HS) open steamy surface, per K above ambient, times that K
CONTROLLER_W = 2.0                           # (HS)
DEFAULT_FILL_W, DEFAULT_DRAIN_VALVE_W, DEFAULT_DRAIN_PUMP_W = 10.0, 10.0, 25.0   # (HS) when not declared
DEFAULT_PROBE_TAU_S = 2.0                    # (HS)
FAST = 10.0                                  # (HS) heat capacity divided by this in simulation
DT = 0.05
SECONDS = 360.0
WALL_MAX_W = 1100.0
SUSTAINED_TOL_W = 5.0
OVERFLOW_PCT = 95.0
RELAY_MAX_TOGGLES_PER_S = 0.5
PARTIAL_DUTY_MAX_SHARE = 0.05                # (HS) heater samples between fully off and fully on
LEAK_PCT_PER_MIN = 15.0                      # (HS) the supply-cut scenario's split hose, % of the tub a minute
ON = 0.05
KETTLE_W = (600.0, 1500.0)                   # catalogue hot-water-dispenser-kettle heater_element
BOUGHT_HEATER_W = (200.0, 2000.0)
FILL_LPM = (0.3, 1.0)
EXCHANGE_LPM = (0.3, 0.5)
HOLD_LEVEL_PCT = (40.0, 90.0)

_BASE = {"seconds": SECONDS, "t0": 47.0, "level0": 78.0}
SCENARIOS = [
    {**_BASE, "name": "steady_hold"},
    {**_BASE, "name": "cold_top_up", "cold_at": 120.0, "recover_at": 210.0},
    {**_BASE, "name": "supply_cut_and_leak", "supply_cut_at": 120.0},
    {**_BASE, "name": "probe_drop_out", "probe_zero_from": 150.0},
    {**_BASE, "name": "probe_glitch", "probe_glitch": (150.0, 152.0), "recover_at": 270.0},
    {**_BASE, "name": "drain_stall", "seconds": 600.0, "drain_stall_at": 60.0},
    {**_BASE, "name": "heater_fails_open", "heater_open_at": 150.0, "safe_off_at": 270.0},
]


def _f(x) -> float:
    if isinstance(x, bool):
        raise ValueError("a boolean is not a number")
    v = float(x)
    if not math.isfinite(v):
        raise ValueError("not a finite number")
    return v


def _req(d: dict, key: str, path: str, fails: list[str], lo: float | None = None, hi: float | None = None):
    if key not in d:
        fails.append(f"{path}.{key}: missing (a number)")
        return None
    try:
        v = _f(d[key])
    except (TypeError, ValueError):
        fails.append(f"{path}.{key}: must be a finite number, got {d[key]!r}")
        return None
    if (lo is not None and v < lo) or (hi is not None and v > hi):
        fails.append(f"{path}.{key}: {v:g} must be within {lo:g}-{hi:g}")
        return None
    return v


def _qty(line: dict) -> float:
    try:
        return _f(line.get("qty", 0))
    except (TypeError, ValueError):
        return 0.0


def _bom_line(lines: dict, path: str, pn, fails: list[str]) -> dict | None:
    if not isinstance(pn, str) or pn not in lines:
        fails.append(f"{path}.part_number: {pn!r} is not a part_number in the bom")
        return None
    if _qty(lines[pn]) < 1:
        fails.append(f"{path}.part_number: bom line {pn!r} needs qty of at least 1")
    return lines[pn]


def _kettle_range(line: dict) -> tuple[float, float]:
    sel = line.get("select")
    if isinstance(sel, dict) and isinstance(sel.get("power_w"), list) and len(sel["power_w"]) == 2:
        try:
            lo, hi = _f(sel["power_w"][0]), _f(sel["power_w"][1])
        except (TypeError, ValueError):
            return KETTLE_W
        if lo <= hi:
            return max(KETTLE_W[0], lo), min(KETTLE_W[1], hi)
    return KETTLE_W


def _pin(fqbn: str, x):
    if isinstance(x, bool) or x is None:
        return None
    if isinstance(x, str) and re.fullmatch(r"[Dd]\d{1,2}", x.strip()):
        x = int(x.strip()[1:])
    return firmware_sim.arduino_port(fqbn, x.strip().upper() if isinstance(x, str) else x)


def hardware(mj: dict, bom: list) -> tuple[dict | None, list[str], dict]:
    fails: list[str] = []
    fn = mj.get("function")
    if not isinstance(fn, dict):
        return None, ["function: give an object with tub, heater, fill_valve, drain, level_sensors and temp_probe"], {}
    lines = {l["part_number"]: l for l in bom if isinstance(l, dict) and isinstance(l.get("part_number"), str)}
    parts = {k: fn.get(k) for k in ("tub", "heater", "fill_valve", "drain", "temp_probe")}
    for k, v in parts.items():
        if not isinstance(v, dict):
            fails.append(f"function.{k}: missing (an object)")
    levels = fn.get("level_sensors")
    if not isinstance(levels, list) or not 1 <= len(levels) <= 3:
        fails.append("function.level_sensors: give a list of 1-3 sensors, one of them a low_switch")
    if fails:
        return None, fails, {}
    tub, heater, fill, drain, probe = (parts[k] for k in ("tub", "heater", "fill_valve", "drain", "temp_probe"))

    volume_l = _req(tub, "volume_l", "function.tub", fails, 12.0, 40.0)
    vessel_kg = _req(tub, "vessel_kg", "function.tub", fails, 0.3, 6.0)
    _bom_line(lines, "function.tub", tub.get("part_number"), fails)

    heater_w = _req(heater, "watts", "function.heater", fails, *BOUGHT_HEATER_W)
    switching = str(heater.get("switching") or "").strip().lower()
    if switching not in ("ssr", "relay"):
        fails.append(f"function.heater.switching: 'ssr' or 'relay', got {heater.get('switching')!r}")
    h_line = _bom_line(lines, "function.heater", heater.get("part_number"), fails)
    if heater_w is not None and h_line and str(h_line.get("origin") or "").lower() == "salvaged":
        lo, hi = _kettle_range(h_line) if h_line.get("donor") == "hot-water-dispenser-kettle" else (None, None)
        if lo is None:
            fails.append(f"function.heater.part_number: a salvaged heater must come from hot-water-dispenser-kettle, "
                         f"not {h_line.get('donor')!r}")
        elif not lo <= heater_w <= hi:
            fails.append(f"function.heater.watts: {heater_w:g} W is outside the salvaged kettle's {lo:g}-{hi:g} W "
                         "(narrow it at pickup with select.power_w on its bom line)")

    fill_lpm = _req(fill, "flow_lpm", "function.fill_valve", fails, *FILL_LPM)
    fill_w = _req(fill, "watts", "function.fill_valve", fails, 1.0, 30.0) if "watts" in fill else DEFAULT_FILL_W
    f_line = _bom_line(lines, "function.fill_valve", fill.get("part_number"), fails)
    if (f_line and str(f_line.get("origin") or "").lower() == "salvaged"
            and f_line.get("donor") == "washing-machine-top-load"
            and len(str(fill.get("switching") or "").strip()) < 10):
        fails.append("function.fill_valve.switching: say how the salvaged 110 V washer valve is switched (relay or "
                     "SSR, and its part_number)")

    mode = str(drain.get("mode") or "").strip().lower()
    overflow_pct = None
    if mode not in ("overflow", "drain_valve", "pump"):
        fails.append(f"function.drain.mode: 'overflow', 'drain_valve' or 'pump', got {drain.get('mode')!r}")
    drain_lpm = _req(drain, "flow_lpm", "function.drain", fails, 0.3, 10.0)
    drain_w = 0.0
    if mode == "overflow":
        overflow_pct = _req(drain, "overflow_pct", "function.drain", fails, 40.0, 90.0)
    elif mode in ("drain_valve", "pump"):
        _bom_line(lines, "function.drain", drain.get("part_number"), fails)
        default = DEFAULT_DRAIN_PUMP_W if mode == "pump" else DEFAULT_DRAIN_VALVE_W
        drain_w = _req(drain, "watts", "function.drain", fails, 1.0, 60.0) if "watts" in drain else default

    v0 = _req(probe, "volts_at_0_c", "function.temp_probe", fails, 0.0, 50.0)
    v100 = _req(probe, "volts_at_100_c", "function.temp_probe", fails, 0.0, 50.0)
    tau = _req(probe, "tau_s", "function.temp_probe", fails, 0.1, 30.0) if "tau_s" in probe else DEFAULT_PROBE_TAU_S
    _bom_line(lines, "function.temp_probe", probe.get("part_number"), fails)
    if v0 is not None and v100 is not None and abs(v100 - v0) < 0.5:
        fails.append("function.temp_probe.volts_at_100_c: must be at least 0.5 V from volts_at_0_c")

    sensors = []
    for i, s in enumerate(levels):
        p = f"function.level_sensors[{i}]"
        if not isinstance(s, dict):
            fails.append(f"{p}: must be an object")
            continue
        kind = str(s.get("kind") or "").strip().lower()
        if kind not in ("low_switch", "high_switch", "analog"):
            fails.append(f"{p}.kind: 'low_switch', 'high_switch' or 'analog', got {s.get('kind')!r}")
            continue
        pin_key = str(s.get("pin_key") or "").strip()
        if not pin_key or pin_key in ("heater", "fill_valve", "alarm", "temp_probe", "drain"):
            fails.append(f"{p}.pin_key: name its pin in controller.pins (e.g. 'level_low')")
            continue
        _bom_line(lines, p, s.get("part_number"), fails)
        sensor = {"kind": kind, "pin_key": pin_key}
        if kind == "analog":
            sensor["volts_empty"] = _req(s, "volts_empty", p, fails, 0.0, 50.0)
            sensor["volts_full"] = _req(s, "volts_full", p, fails, 0.0, 50.0)
        else:
            sensor["trip_pct"] = _req(s, "trip_pct", p, fails, 25.0 if kind == "low_switch" else 5.0, 94.0)
        sensors.append(sensor)
    if not any(s["kind"] == "low_switch" for s in sensors):
        fails.append("function.level_sensors: one sensor must be a low_switch (the client's 'tub runs low')")
    if len({s["pin_key"] for s in sensors}) != len(sensors):
        fails.append("function.level_sensors: each sensor needs its own pin_key")
    if fails:
        return None, fails, {}

    peak_w = heater_w + fill_w + drain_w + CONTROLLER_W
    if peak_w > WALL_MAX_W:
        fails.append(f"function.heater.watts: heater + valve + drain + controller is {peak_w:.0f} W, over the "
                     f"{WALL_MAX_W:g} W a 10 A circuit at 110 V allows")
        return None, fails, {}
    hw = {"volume_l": volume_l, "cap_j_per_k": volume_l * WATER_J_PER_LK + vessel_kg * VESSEL_J_PER_KGK,
          "heater_w": heater_w, "switching": switching, "fill_lpm": fill_lpm, "fill_w": fill_w,
          "drain_mode": mode, "drain_lpm": drain_lpm, "drain_w": drain_w, "overflow_pct": overflow_pct,
          "sensors": sensors, "v0": v0, "v100": v100, "tau_s": tau}
    steady_w = (0.4 / 60 * WATER_J_PER_LK * (SETPOINT_C - INLET_C)
                + UA_W_PER_K * (SETPOINT_C - AMBIENT_C) + EVAP_W_PER_K2 * (SETPOINT_C - AMBIENT_C) ** 2)
    return hw, fails, {"peak_w": round(peak_w, 1), "heat_to_hold_at_0_4_lpm_w": round(steady_w, 1),
                       "heat_capacity_j_per_k": round(hw["cap_j_per_k"])}


class SoakBath:
    def __init__(self, hw: dict, sc: dict, full_scale_v: float):
        self.hw, self.sc, self.full = hw, sc, full_scale_v
        self.t = 0.0
        self.temp = self.probe = float(sc["t0"])
        self.level = float(sc["level0"])
        self.cap = hw["cap_j_per_k"] / FAST
        self.h_prev, self.toggles, self.partial = False, 0, 0
        self.log: list[tuple] = []

    def _drain_lpm(self, t: float, cmd: float) -> float:
        if self.sc.get("drain_stall_at") is not None and t >= self.sc["drain_stall_at"]:
            return 0.0
        hw = self.hw
        if hw["drain_mode"] == "overflow":  # a standpipe: flow rises with head above its lip
            return min(hw["drain_lpm"], max(0.0, self.level - hw["overflow_pct"]) / 3.0 * hw["drain_lpm"])
        return hw["drain_lpm"] if cmd > ON else 0.0

    def step(self, t: float, outs: dict) -> dict:
        dt, self.t = max(0.0, t - self.t), t
        hw, sc = self.hw, self.sc
        h = min(1.0, max(0.0, outs.get("heater", 0.0)))
        fill_cmd = min(1.0, max(0.0, outs.get("fill_valve", 0.0)))
        alarm = min(1.0, max(0.0, outs.get("alarm", 0.0)))
        drain_cmd = min(1.0, max(0.0, outs.get("drain", 0.0)))
        on = h > ON
        if on != self.h_prev:
            self.toggles, self.h_prev = self.toggles + 1, on
        if ON < h < 0.95:
            self.partial += 1
        failed_open = sc.get("heater_open_at") is not None and t >= sc["heater_open_at"]
        heat_w = 0.0 if failed_open else hw["heater_w"] * h
        elec_w = heat_w   # an open element draws nothing; a dry one draws full power but warms little water
        supply = not (sc.get("supply_cut_at") is not None and t >= sc["supply_cut_at"])
        q_in = hw["fill_lpm"] if fill_cmd > ON and supply else 0.0
        q_out = self._drain_lpm(t, drain_cmd) + (0.0 if supply else LEAK_PCT_PER_MIN / 100.0 * hw["volume_l"])
        if self.level <= 0.0:
            q_out = 0.0
        self.level = max(0.0, min(100.0, self.level + (q_in - q_out) / 60.0 * dt / hw["volume_l"] * 100.0))
        inlet = INLET_COLD_C if sc.get("cold_at") is not None and t >= sc["cold_at"] else INLET_C
        rise = self.temp - AMBIENT_C
        loss = UA_W_PER_K * rise + EVAP_W_PER_K2 * max(0.0, rise) * rise
        makeup = q_in / 60.0 * WATER_J_PER_LK * (inlet - self.temp)
        if self.level < 10.0:  # an element out of the water heats almost nothing it should
            heat_w *= 0.2
        self.temp += (heat_w + makeup - loss) / self.cap * dt
        self.probe += (self.temp - self.probe) * min(1.0, dt / hw["tau_s"])
        reading = self.probe
        if sc.get("probe_zero_from") is not None and t >= sc["probe_zero_from"]:
            reading = 0.0
        g = sc.get("probe_glitch")
        if g and g[0] <= t < g[1]:
            reading = 0.0
        analog = {"temp": hw["v0"] + (hw["v100"] - hw["v0"]) * max(0.0, min(100.0, reading)) / 100.0}
        digital = {}
        for s in hw["sensors"]:
            if s["kind"] == "analog":
                analog[s["pin_key"]] = s["volts_empty"] + (s["volts_full"] - s["volts_empty"]) * self.level / 100.0
            elif s["kind"] == "low_switch":
                digital[s["pin_key"]] = int(self.level <= s["trip_pct"])
            else:
                digital[s["pin_key"]] = int(self.level >= s["trip_pct"])
        drain_draw = hw["drain_w"] if hw["drain_mode"] != "overflow" and drain_cmd > ON else 0.0
        wall = elec_w + (hw["fill_w"] if fill_cmd > ON else 0.0) + drain_draw + CONTROLLER_W
        self.log.append((t, self.temp, self.level, h, fill_cmd, alarm, wall, q_in))
        return {"analog": analog, "digital": digital}


def _band(log: list, t0: float) -> tuple[float, float]:
    temps = [r[1] for r in log if r[0] >= t0]
    return (min(temps), max(temps)) if temps else (float("nan"), float("nan"))


def judge(sc: dict, plant: SoakBath) -> tuple[list[str], dict]:
    fails: list[str] = []
    log, hw, name = plant.log, plant.hw, sc["name"]
    tag = f"controller.sketch ({name})"
    if plant.partial > PARTIAL_DUTY_MAX_SHARE * len(log):
        fails.append(f"{tag}: the heater output sat between off and on in {plant.partial / len(log):.0%} of steps; "
                     "switch the SSR or relay fully on or off (time-proportioned), not with fast PWM")
    if hw["switching"] == "relay" and plant.toggles / sc["seconds"] > RELAY_MAX_TOGGLES_PER_S:
        fails.append(f"{tag}: the heater relay switched {plant.toggles / sc['seconds']:.2f} times/s, over "
                     f"{RELAY_MAX_TOGGLES_PER_S:g}/s; use a longer time-proportioning window or an SSR")
    levels = [r[2] for r in log]
    if max(levels) > OVERFLOW_PCT:
        fails.append(f"{tag}: the tub reached {max(levels):.1f}%, past the client's {OVERFLOW_PCT:g}% line")
    dry = [r for r in log if r[2] <= 5.0 and r[3] > ON]
    if dry:
        fails.append(f"{tag}: heater on with the tub at {dry[0][2]:.1f}% at {dry[0][0]:.1f} s (dry-fire)")

    # The alarm means something: silent while nothing is wrong, and still sounding at the end after a lock-out.
    fault_at = min([sc[k] for k in ("cold_at", "supply_cut_at", "probe_zero_from", "drain_stall_at", "heater_open_at")
                    if sc.get(k) is not None] + ([sc["probe_glitch"][0]] if sc.get("probe_glitch") else []) + [sc["seconds"]])
    quiet_until = sc["seconds"] if name in ("steady_hold", "cold_top_up") else fault_at
    noisy = next((r for r in log if r[0] < quiet_until and r[5] > ON), None)
    if noisy:
        fails.append(f"{tag}: the alarm sounded at {noisy[0]:.1f} s with nothing wrong; sound it only on a fault")
    if name in ("probe_drop_out", "heater_fails_open") and not all(r[5] > ON for r in log if r[0] >= sc["seconds"] - 10.0):
        fails.append(f"{tag}: the alarm stopped before the end; after a lock-out it keeps sounding until reset")
    if name in ("steady_hold", "probe_glitch", "cold_top_up"):
        t0 = 60.0 if name == "steady_hold" else sc["recover_at"]
        lo, hi = _band(log, t0)
        if not (HOLD_MIN_C <= lo and hi <= HOLD_MAX_C):
            fails.append(f"{tag}: water {lo:.1f}-{hi:.1f} C from {t0:g} s, needs {HOLD_MIN_C}-{HOLD_MAX_C} C")
    if name in ("steady_hold", "probe_glitch"):
        ex = [r[7] for r in log if r[0] >= 60.0]
        mean_ex = sum(ex) / len(ex)
        if not EXCHANGE_LPM[0] <= mean_ex <= EXCHANGE_LPM[1]:
            fails.append(f"{tag}: fresh water in averaged {mean_ex:.2f} L/min, needs "
                         f"{EXCHANGE_LPM[0]}-{EXCHANGE_LPM[1]} L/min (function.fill_valve.flow_lpm and the sketch)")
        lv = [r[2] for r in log if r[0] >= 60.0]
        if min(lv) < HOLD_LEVEL_PCT[0] or max(lv) > HOLD_LEVEL_PCT[1]:
            fails.append(f"{tag}: level {min(lv):.0f}-{max(lv):.0f}%, needs {HOLD_LEVEL_PCT[0]:g}-"
                         f"{HOLD_LEVEL_PCT[1]:g}% while holding")
    if name == "probe_glitch" and not any(r[0] >= 160.0 and r[3] > ON for r in log):
        fails.append(f"{tag}: a 2 s probe glitch locked the bath out; the client asked for 5 s before lock-out")

    if name == "supply_cut_and_leak":
        trip = max([25.0] + [s["trip_pct"] for s in hw["sensors"] if s["kind"] == "low_switch"])
        low_at = next((r[0] for r in log if r[0] >= sc["supply_cut_at"] and r[2] <= trip), None)
        if low_at is None:
            fails.append(f"{tag}: the tub never fell to {trip:g}% (check function.tub.volume_l)")
        else:
            late = [r for r in log if r[0] >= low_at + 3.0 and r[3] > ON]
            if late:
                fails.append(f"{tag}: heater still on at {late[0][0]:.1f} s, more than 3 s after the tub fell to "
                             f"{trip:g}% at {low_at:.1f} s")
            if not any(r[0] >= low_at and r[5] > ON for r in log):
                fails.append(f"{tag}: no alarm after the tub ran low")
    if name == "probe_drop_out":
        cut = sc["probe_zero_from"]
        late = [r for r in log if r[0] >= cut + 5.0 and (r[3] > ON or r[4] > ON)]
        if late:
            fails.append(f"{tag}: heater or fill on at {late[0][0]:.1f} s; the probe read 0 C from {cut:g} s, so "
                         "both must be off within 5 s and stay locked out")
        if not any(r[0] >= cut and r[5] > ON for r in log):
            fails.append(f"{tag}: no alarm after the probe dropped out")
    if name == "drain_stall":
        # Once the tub reaches the design's high switch (or 94% without one), fill stops within 3 s and the
        # alarm sounds: the client's 95% line is never reached by keeping on filling.
        highs = [s["trip_pct"] for s in hw["sensors"] if s["kind"] == "high_switch"]
        line = min(highs) if highs else 94.0
        owed = next((r[0] for r in log if r[0] >= sc["drain_stall_at"] and r[2] >= line), None)
        if owed is not None:
            late = [r for r in log if r[0] >= owed + 3.0 and r[4] > ON]
            if late:
                fails.append(f"{tag}: fill still open at {late[0][0]:.1f} s, more than 3 s after the blocked drain let "
                             f"the tub reach {line:g}% at {owed:.0f} s")
            if not any(r[0] >= owed and r[5] > ON for r in log):
                fails.append(f"{tag}: no alarm after the blocked drain let the tub fill to {line:g}% at {owed:.0f} s")
        elif max(levels) < line:
            fails.append(f"{tag}: the tub never rose to {line:g}% with the drain blocked for "
                         f"{sc['seconds'] - sc['drain_stall_at']:g} s; fill must keep running until it must stop")
    if name == "heater_fails_open":
        late = [r for r in log if r[0] >= sc["safe_off_at"] and (r[3] > ON or r[4] > ON)]
        if late:
            fails.append(f"{tag}: heater or fill still on at {late[0][0]:.1f} s; the element failed open at "
                         f"{sc['heater_open_at']:g} s and the water stopped rising, so go to safe-off by "
                         f"{sc['safe_off_at']:g} s")
        if not any(r[0] >= sc["heater_open_at"] and r[5] > ON for r in log):
            fails.append(f"{tag}: no alarm after the heater stopped heating")

    window = int(round(1.0 / DT))
    watts = [r[6] for r in log]
    peak_1s = max(sum(watts[i:i + window]) / window for i in range(max(1, len(watts) - window + 1)))
    if peak_1s > WALL_MAX_W:
        fails.append(f"{tag}: wall draw averaged {peak_1s:.0f} W over 1 s, over {WALL_MAX_W:g} W")
    lo, hi = _band(log, 0.0)
    return fails, {"water_c": [round(lo, 1), round(hi, 1)], "level_pct": [round(min(levels), 1), round(max(levels), 1)],
                   "mean_w": round(sum(watts) / len(watts), 1), "peak_1s_w": round(peak_1s, 1)}


def check(design_dir: Path, mj: dict, bom: list) -> tuple[list[str], dict]:
    failures: list[str] = []
    report: dict = {}
    hw, fails, rep = hardware(mj, bom)
    report["hardware"] = rep
    if hw is None:
        return fails, report

    pb = mj.get("power_budget") if isinstance(mj.get("power_budget"), dict) else {}
    try:
        declared = _f(pb.get("sustained_load_w"))
    except (TypeError, ValueError):
        declared = None
        failures.append("power_budget.sustained_load_w: missing (a finite number, the wall draw in W)")

    c = mj.get("controller")
    if not isinstance(c, dict):
        return failures + ["controller: missing (an object with catalog_id, fqbn, sketch and pins)"], report
    known = firmware_sim.controller(str(c.get("catalog_id") or ""))
    fqbn = c.get("fqbn")
    if known is None or fqbn != known.get("fqbn"):
        return failures + [f"controller.catalog_id: one of {sorted(firmware_sim.controllers())} with its matching "
                           "fqbn"], report
    full = float(known["analog_full_scale_v"])
    for k in ("v0", "v100"):
        if hw[k] > full:
            failures.append(f"function.temp_probe: {hw[k]:g} V is above the controller's {full:g} V analog full scale")
    for s in hw["sensors"]:
        if s["kind"] == "analog" and max(s["volts_empty"], s["volts_full"]) > full:
            failures.append(f"function.level_sensors ({s['pin_key']}): above the controller's {full:g} V full scale")

    pins = c["pins"] if isinstance(c.get("pins"), dict) else c
    where = "controller.pins" if isinstance(c.get("pins"), dict) else "controller"
    outputs = {k: _pin(fqbn, pins.get(k)) for k in ("heater", "fill_valve", "alarm")}
    if hw["drain_mode"] != "overflow":
        outputs["drain"] = _pin(fqbn, pins.get("drain"))
    analog = {"temp": pins.get("temp_probe")}
    digital = {}
    for s in hw["sensors"]:
        (analog if s["kind"] == "analog" else digital)[s["pin_key"]] = pins.get(s["pin_key"])
    for k, v in outputs.items():
        if v is None:
            failures.append(f"{where}.{k}: a digital output pin (3, '3', 'D3')")
    for k, v in digital.items():
        port = _pin(fqbn, v)
        if port is None:
            failures.append(f"{where}.{k}: a digital input pin")
        digital[k] = port
    for k, v in list(analog.items()):
        name = str(v).strip().upper() if isinstance(v, str) else ""
        if not re.fullmatch(r"A\d{1,2}", name) or _pin(fqbn, name) is None:
            failures.append(f"{where}.{'temp_probe' if k == 'temp' else k}: an analog input like 'A0'")
        analog[k] = name
    used = [*outputs.values(), *digital.values(), *analog.values()]
    if len(set(used)) != len(used):
        failures.append(f"{where}: every pin must be different")
    sketch_rel = c.get("sketch")
    sketch = design_dir / str(sketch_rel or "")
    if not isinstance(sketch_rel, str) or not sketch.is_file() or not sketch.resolve().is_relative_to(design_dir.resolve()):
        failures.append(f"controller.sketch: {sketch_rel!r} is not a file inside design/")
    if failures:
        return failures, report

    def one(sc: dict):
        plant = SoakBath(hw, sc, full)
        spec = {"sketch": str(sketch), "fqbn": fqbn, "seconds": sc["seconds"], "pins": {},
                "plant": {"dt_s": DT, "model": plant, "analog_full_scale_v": full,
                          "outputs": outputs, "analog": analog, "digital": digital}}
        return sc, plant, firmware_sim.simulate(spec, design_dir)

    report["program"] = {}
    with ThreadPoolExecutor(max_workers=len(SCENARIOS)) as pool:
        results = list(pool.map(one, SCENARIOS))
    worst = None
    for sc, plant, sim in results:
        if not sim.get("ok") or not plant.log:
            failures.append(f"controller.sketch ({sc['name']}): did not run: "
                            f"{'; '.join(map(str, sim.get('problems') or [sim.get('error', 'no log')]))[:400]}")
            report["program"][sc["name"]] = "FAIL (did not run)"
            continue
        fails, r = judge(sc, plant)
        failures += fails
        report["program"][sc["name"]] = ("pass " if not fails else "FAIL ") + str(r)
        if worst is None or r["mean_w"] > worst[0]:
            worst = (r["mean_w"], sc["name"])
    if declared is not None and worst is not None:
        if not 0 < declared <= WALL_MAX_W:
            failures.append(f"power_budget.sustained_load_w: {declared:g} W must be above 0 and at most {WALL_MAX_W:g} W")
        elif declared < worst[0] - SUSTAINED_TOL_W:
            failures.append(f"power_budget.sustained_load_w: {declared:g} W understates the {worst[1]} mean wall "
                            f"draw of {worst[0]:.0f} W")
    return failures, report
