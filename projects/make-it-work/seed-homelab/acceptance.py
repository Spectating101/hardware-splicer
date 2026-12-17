"""Coupled electrical + firmware + thermal + salvage acceptance suite for Machine #1 (Seed Home Lab).

    PYTHONPATH=src python projects/make-it-work/seed-homelab/acceptance.py <design_dir> [--traces <out.json>]

Runs an ATmega2560 firmware build (`simavr`) in closed loop with a thermal/power plant model across 7 scenarios
(telemetry bring-up, DUT overcurrent trip, 15 s host watchdog loss, thermal staging & 62 C shed, hardwired E-stop
latching, broken temperature sensor fail-safe, and EEPROM current-limit persistence across power loss), runs 6 `ngspice`
circuit scenarios on `electrical/homelab.cir`, and checks salvage-first donor coverage against `junk_devices.json`.
"""
from __future__ import annotations

import json
import re
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from hardware_splicer import acceptance_trace as trace
from hardware_splicer import circuit_acceptance as ca
from hardware_splicer import firmware_sim
from hardware_splicer import salvage_spec
from hardware_splicer.junk_catalogue import catalogue
from hardware_splicer.salvage_fit import check_salvaged_geometry

TRACES: list | None = None

DT = 0.05
FQBNS = ("arduino:avr:mega",)
KIT = ("wiring.md", "panel_layout.svg", "params.md", "test_procedure.md")
PORTS = "l n pe p12c v0 q1 q2 q3 safe_ok b1p b1n b2p b2n b3p b3n estop_p rst_p temp_c"
WORLD = [".subckt WORLD_CONTACT a b ctl", "S1 a b ctl 0 HS_SW_LOGIC", ".ends"]

SCENARIOS = [
    {
        "name": "bringup, fan staging and telemetry",
        "seconds": 90.0,
        "ambient_c": 34.0,
        "bay1_load_a": [(0.0, 2.2)],
        "bay2_load_a": [(0.0, 1.5)],
        "bay3_load_a": [(0.0, 1.0)],
        "heat_w": [(0.0, 45.0)],
        "pings": [float(t) for t in range(4, 90, 6)],
        "script": [[5.0, "BAY 1 ON"], [7.0, "BAY 2 ON"], [9.0, "BAY 3 ON"], [30.0, "STATUS"], [75.0, "STATUS"]],
        "check_mode": "bringup",
    },
    {
        "name": "DUT bay 2 overcurrent trips cleanly while compute stays up",
        "seconds": 80.0,
        "ambient_c": 26.0,
        "bay1_load_a": [(0.0, 2.0)],
        "bay2_load_a": [(0.0, 1.2), (40.0, 4.5)],
        "bay3_load_a": [(0.0, 0.8)],
        "heat_w": [(0.0, 20.0)],
        "pings": [float(t) for t in range(4, 80, 6)],
        "script": [[5.0, "BAY 1 ON"], [7.0, "BAY 2 ON"], [9.0, "BAY 3 ON"], [55.0, "BAY 2 ON"]],
        "check_mode": "overcurrent",
    },
    {
        "name": "host watchdog freeze drops bay 2 and bay 3 without rebooting bay 1",
        "seconds": 80.0,
        "ambient_c": 26.0,
        "bay1_load_a": [(0.0, 2.0)],
        "bay2_load_a": [(0.0, 1.2)],
        "bay3_load_a": [(0.0, 1.2)],
        "heat_w": [(0.0, 20.0)],
        "pings": [float(t) for t in range(4, 31, 5)],
        "script": [[5.0, "BAY 1 ON"], [7.0, "BAY 2 ON"], [9.0, "BAY 3 ON"]],
        "check_mode": "watchdog",
    },
    {
        "name": "blocked intake overheating sheds work bays at 62 C",
        "seconds": 100.0,
        "ambient_c": 38.0,
        "bay1_load_a": [(0.0, 2.0)],
        "bay2_load_a": [(0.0, 2.0)],
        "bay3_load_a": [(0.0, 2.0)],
        "heat_w": [(0.0, 40.0), (25.0, 260.0)],
        "blocked_after": 25.0,
        "pings": [float(t) for t in range(4, 100, 6)],
        "script": [[5.0, "BAY 1 ON"], [7.0, "BAY 2 ON"], [9.0, "BAY 3 ON"]],
        "check_mode": "thermal",
    },
    {
        "name": "hardwired E-stop drops all bays and latches off",
        "seconds": 90.0,
        "ambient_c": 25.0,
        "bay1_load_a": [(0.0, 2.0)],
        "bay2_load_a": [(0.0, 1.0)],
        "bay3_load_a": [(0.0, 1.0)],
        "heat_w": [(0.0, 15.0)],
        "pings": [float(t) for t in range(4, 90, 6)],
        "estop_window": (35.0, 55.0),
        "script": [[5.0, "BAY 1 ON"], [7.0, "BAY 2 ON"], [9.0, "BAY 3 ON"]],
        "check_mode": "estop",
    },
    {
        "name": "broken temperature sensor trips work bays, forces cooling, and recovers on RESET",
        "seconds": 75.0,
        "ambient_c": 28.0,
        "bay1_load_a": [(0.0, 2.0)],
        "bay2_load_a": [(0.0, 1.2)],
        "bay3_load_a": [(0.0, 1.2)],
        "heat_w": [(0.0, 25.0)],
        "open_temp_window": (35.0, 52.0),
        "pings": [float(t) for t in range(4, 75, 6)],
        "script": [[5.0, "BAY 1 ON"], [7.0, "BAY 2 ON"], [9.0, "BAY 3 ON"], [42.0, "RESET"], [58.0, "RESET"], [62.0, "BAY 2 ON"]],
        "check_mode": "broken_sensor",
    },
    {
        "name": "EEPROM bay limit survives power cut while outputs stay off at reboot",
        "seconds": 85.0,
        "ambient_c": 25.0,
        "bay1_load_a": [(0.0, 2.0)],
        "bay2_load_a": [(0.0, 1.0), (55.0, 2.5)],
        "bay3_load_a": [(0.0, 1.0)],
        "heat_w": [(0.0, 15.0)],
        "power_cuts": [35.0],
        "pings": [float(t) for t in range(4, 34, 6)] + [float(t) for t in range(42, 85, 6)],
        "script": [[8.0, "LIMIT 2 2.0"], [12.0, "BAY 1 ON"], [14.0, "BAY 2 ON"], [44.0, "BAY 1 ON"], [46.0, "BAY 2 ON"]],
        "check_mode": "eeprom",
    },
]


def _step_profile(schedule: list[tuple[float, float]], t: float) -> float:
    val = schedule[0][1]
    for ts, v in schedule:
        if t >= ts:
            val = v
    return val


class HomeLabPlant:
    """Coupled thermal + electrical bay load + hardwired safety latch model for simavr."""

    def __init__(self, sc: dict, full_scale_v: float = 5.0):
        self.sc = sc
        self.full = full_scale_v
        self.t = 0.0
        self.temp_c = float(sc.get("ambient_c", 25.0))
        self.log: list[tuple] = []

    def step(self, t: float, outs: dict) -> dict:
        dt = max(0.0, t - self.t)
        self.t = t
        bay1 = outs.get("bay1", 0.0) > 0.5
        bay2 = outs.get("bay2", 0.0) > 0.5
        bay3 = outs.get("bay3", 0.0) > 0.5
        fan_low = outs.get("fan_low", 0.0) > 0.5
        fan_high = outs.get("fan_high", 0.0) > 0.5
        alarm = outs.get("alarm", 0.0) > 0.5

        ew = self.sc.get("estop_window")
        safe_ok = 0 if (ew and ew[0] <= t < ew[1]) else 1
        # Hardwired safety contactor removes bay loads whenever safe_ok is 0
        eff1 = bay1 and bool(safe_ok)
        eff2 = bay2 and bool(safe_ok)
        eff3 = bay3 and bool(safe_ok)

        i1 = _step_profile(self.sc["bay1_load_a"], t) if eff1 else 0.0
        i2 = _step_profile(self.sc["bay2_load_a"], t) if eff2 else 0.0
        i3 = _step_profile(self.sc["bay3_load_a"], t) if eff3 else 0.0

        ambient = float(self.sc.get("ambient_c", 25.0))
        extra_w = _step_profile(self.sc["heat_w"], t)
        bay_w = 12.0 * i1 + 12.0 * i2 + 24.0 * i3 + extra_w
        blocked_after = self.sc.get("blocked_after")
        cooling_k = 0.04 if (blocked_after is not None and t >= blocked_after) else (
            0.28 if fan_high else (0.16 if fan_low else 0.06)
        )
        # Thermal capacitance ~20 J/K makes thermal dynamics observable inside 100 s scenario runs
        dtemp = (0.045 * bay_w - cooling_k * (self.temp_c - ambient)) * dt
        self.temp_c = max(ambient - 2.0, min(95.0, self.temp_c + dtemp))

        ow = self.sc.get("open_temp_window")
        broken_temp = (ow is not None and ow[0] <= t < ow[1]) or (self.sc.get("open_temp_at") is not None and t >= self.sc["open_temp_at"])
        temp_v = 0.0 if broken_temp else min(self.full, 0.5 + 0.04 * self.temp_c)

        self.log.append((t, self.temp_c, i1, i2, i3, (bay1, bay2, bay3), (fan_low, fan_high), alarm, bool(safe_ok)))
        return {
            "analog": {
                "temp_v": temp_v,
                "i_bay1": min(self.full, 0.5 * i1),
                "i_bay2": min(self.full, 0.5 * i2),
                "i_bay3": min(self.full, 0.5 * i3),
            },
            "digital": {"safe_ok": safe_ok},
        }


def _script_with_pings(sc: dict) -> list[list]:
    items = [[t, "PING"] for t in sc.get("pings", [])] + list(sc.get("script", []))
    items.sort(key=lambda pair: pair[0])
    return items


def judge(sc: dict, log: list[tuple], uart: str) -> tuple[list[str], dict]:
    fails: list[str] = []
    mode = sc["check_mode"]

    def any_after(ts: float, pred, te: float | None = None) -> bool:
        end = te if te is not None else sc["seconds"]
        return any(pred(r) for r in log if ts <= r[0] < end)

    if mode == "bringup":
        if "PONG" not in uart:
            fails.append("firmware did not answer PING with PONG")
        if not ("T=" in uart and "I=" in uart):
            fails.append("STATUS reply missing structured T= / I= telemetry")
        if not any_after(15.0, lambda r: r[5] == (True, True, True), 85.0):
            fails.append("all three bays did not energize cleanly on normal bringup")
        if any_after(20.0, lambda r: r[6] == (False, False)):
            fails.append("cooling fan never staged on above 36 C during bringup")
        if any_after(2.0, lambda r: r[7]):
            fails.append("false alarm raised during healthy bringup")
    elif mode == "overcurrent":
        if not any_after(12.0, lambda r: r[5][1], 39.0):
            fails.append("bay 2 did not turn on before overcurrent test")
        if any_after(41.5, lambda r: r[5][1]):
            fails.append("bay 2 remained energized > 1.5 s after 4.5 A overcurrent (3.0 A limit)")
        if any_after(42.0, lambda r: not r[5][0], 75.0):
            fails.append("compute host bay 1 dropped unnecessarily on DUT bay 2 overcurrent")
        if not any_after(41.5, lambda r: r[7]):
            fails.append("alarm stayed off after bay 2 overcurrent trip")
    elif mode == "watchdog":
        if not any_after(12.0, lambda r: r[5][1] and r[5][2], 30.0):
            fails.append("bay 2/3 were not online while host was pinging")
        if any_after(48.5, lambda r: r[5][1] or r[5][2]):
            fails.append("bay 2/3 did not shed within 18.5 s after host PING heartbeat stopped at 30 s")
        if any_after(50.0, lambda r: not r[5][0], 75.0):
            fails.append("compute host bay 1 was killed on watchdog timeout instead of staying alive for recovery")
        if not any_after(48.5, lambda r: r[7]):
            fails.append("alarm did not turn on after host watchdog expiry")
    elif mode == "thermal":
        trip_rows = [r for r in log if r[1] >= 62.5]
        if not trip_rows:
            fails.append("plant model never reached 62.5 C during thermal scenario")
        else:
            t_hot = trip_rows[0][0]
            if any_after(t_hot + 1.5, lambda r: r[5][1] or r[5][2]):
                fails.append("bay 2/3 remained energized > 1.5 s above 62 C thermal threshold")
            if not any_after(t_hot + 1.5, lambda r: r[6][1] and r[7]):
                fails.append("fan_high or alarm failed to latch on >= 62 C over-temperature")
    elif mode == "estop":
        if any_after(35.6, lambda r: any(r[5]), 55.0):
            fails.append("bays stayed commanded ON > 0.6 s after hardwired safe_ok dropped")
        if any_after(56.0, lambda r: any(r[5])):
            fails.append("bays auto-restarted after E-stop release without explicit RESET + BAY")
        if not any_after(36.0, lambda r: r[7]):
            fails.append("alarm did not latch on hardwired E-stop trip")
    elif mode == "broken_sensor":
        if any_after(37.0, lambda r: r[5][1] or r[5][2], 58.0):
            fails.append("work bays stayed on > 2.0 s after temperature sensor wire broke (0 V)")
        if any_after(37.0, lambda r: not r[6][1], 52.0):
            fails.append("fan_high did not engage as fail-safe cooling on broken temperature wire")
        if not any_after(37.0, lambda r: r[7], 52.0):
            fails.append("alarm did not light on broken temperature wire")
        if "ERR CANNOT_RESET" not in uart:
            fails.append("RESET while temperature sensor was still open was not rejected with ERR CANNOT_RESET")
        if "OK RESET" not in uart:
            fails.append("RESET after temperature sensor recovered did not return OK RESET")
        if not any_after(63.5, lambda r: r[5][1] and not r[7]):
            fails.append("bay 2 failed to recover or alarm stayed stuck after sensor recovery + RESET")
    elif mode == "eeprom":
        if any_after(36.0, lambda r: any(r[5]), 43.0):
            fails.append("controller auto-energized a bay right after power cut at 35 s")
        if not any_after(49.0, lambda r: r[5][1], 54.0):
            fails.append("bay 2 failed to re-enable when explicitly commanded after power cut")
        if any_after(56.5, lambda r: r[5][1]):
            fails.append("bay 2 failed to trip at 2.5 A after reboot (EEPROM 2.0 A limit lost on power cut)")

    max_t = max((r[1] for r in log), default=0.0)
    peak_i2 = max((r[3] for r in log), default=0.0)
    return fails, {"max_temp_c": round(max_t, 1), "peak_bay2_a": round(peak_i2, 2)}


def _pin(fqbn: str, p) -> str | None:
    return firmware_sim.arduino_port(fqbn, p)


def firmware(mj: dict, design_dir: Path, failures: list[str], report: dict) -> None:
    c = mj.get("controller") or {}
    fqbn = c.get("fqbn")
    known = firmware_sim.controller(c.get("catalog_id", ""))
    if known is None or fqbn not in FQBNS or fqbn != known["fqbn"]:
        failures.append(f"controller must use arduino_mega_2560 ({FQBNS[0]}), got {c.get('catalog_id')!r} / {fqbn!r}")
        return
    try:
        bay_pins = [_pin(fqbn, p) for p in c["bays"]]
        fan_low, fan_high = _pin(fqbn, c["fan_low"]), _pin(fqbn, c["fan_high"])
        alarm, safe_ok = _pin(fqbn, c["alarm"]), _pin(fqbn, c["safe_ok"])
        temp_pin = str(c["temp_in"]).upper()
        cur_pins = [str(p).upper() for p in c["current_in"]]
    except (KeyError, TypeError):
        failures.append("controller: provide bays (3), fan_low, fan_high, alarm, safe_ok, temp_in, current_in (3)")
        return

    digital = bay_pins + [fan_low, fan_high, alarm, safe_ok]
    if len(bay_pins) != 3 or len(cur_pins) != 3 or None in digital or len(set(digital)) != len(digital):
        failures.append("controller: pins must map to 7 distinct valid Mega pins")
        return
    if any(not re.fullmatch(r"A\d{1,2}", p) for p in [temp_pin, *cur_pins]):
        failures.append("controller: temp_in and current_in must use analog pins A0..A15")
        return

    sketch = design_dir / str(c.get("sketch", ""))
    if not sketch.is_file():
        failures.append(f"controller.sketch {c.get('sketch')} not found in design/")
        return

    def one(sc: dict):
        plant = HomeLabPlant(sc, known["analog_full_scale_v"])
        spec = {
            "sketch": str(sketch),
            "fqbn": fqbn,
            "seconds": sc["seconds"],
            "script": _script_with_pings(sc),
            "power_cuts": sc.get("power_cuts", []),
            "pins": {},
            "plant": {
                "dt_s": DT,
                "model": plant,
                "analog_full_scale_v": known["analog_full_scale_v"],
                "outputs": {
                    "bay1": bay_pins[0],
                    "bay2": bay_pins[1],
                    "bay3": bay_pins[2],
                    "fan_low": fan_low,
                    "fan_high": fan_high,
                    "alarm": alarm,
                },
                "analog": {
                    "temp_v": temp_pin,
                    "i_bay1": cur_pins[0],
                    "i_bay2": cur_pins[1],
                    "i_bay3": cur_pins[2],
                },
                "digital": {"safe_ok": safe_ok},
            },
        }
        return sc, plant, firmware_sim.simulate(spec, design_dir)

    report["program"] = {}
    with ThreadPoolExecutor(max_workers=len(SCENARIOS)) as pool:
        results = list(pool.map(one, SCENARIOS))
    for sc, plant, sim in results:
        if not sim.get("ok") or not plant.log:
            failures.append(f"program, {sc['name']}: did not run: {'; '.join(sim.get('problems', []))[:300]}")
            report["program"][sc["name"]] = "FAIL"
            continue
        fails, rep = judge(sc, plant.log, sim.get("uart", ""))
        if TRACES is not None:
            TRACES.append(_trace_lanes(sc, plant, fails))
        failures += [f"program, {sc['name']}: {f}" for f in fails]
        report["program"][sc["name"]] = ("pass" if not fails else "FAIL") + f" {rep}"

    cat = catalogue()
    wc = salvage_spec.worst_case_params(mj.get("bom") or [], cat)
    peak_12v = max((r[2] + r[3] for _, plant, sim in results if sim.get("ok") for r in plant.log), default=0.0)
    peak_24v = max((r[4] for _, plant, sim in results if sim.get("ok") for r in plant.log), default=0.0)
    for entry in wc.values():
        if entry["kind"] != "psu":
            continue
        v_out = entry["params"].get("v_out")
        i_out = entry["params"].get("i_out_a")
        if i_out is None:
            continue
        if v_out == 12.0 and peak_12v > i_out:
            failures.append(
                f"program: peak simulated 12 V load {peak_12v:.2f} A exceeds salvaged {entry['donor']} worst-case {i_out:g} A"
            )
        if v_out == 24.0 and peak_24v > i_out:
            failures.append(
                f"program: peak simulated 24 V load {peak_24v:.2f} A exceeds salvaged {entry['donor']} worst-case {i_out:g} A"
            )


def _pwl(*pairs: tuple[float, float]) -> str:
    out, last = ["0", str(pairs[0][1])], pairs[0][1]
    for t, lvl in pairs[1:]:
        out += [f"{t}", f"{last}", f"{t + 0.001}", f"{lvl}"]
        last = lvl
    return " ".join(out)


def bench(
    q1: float = 1,
    q2: float = 1,
    q3: float = 1,
    estop_win: tuple[float, float] | None = None,
    temp_v: float | list[tuple[float, float]] = 0.40,
    short_b2_at: float | None = None,
) -> list[str]:
    lines = [
        "Vac l n SIN(0 311 60)",
        "Rpe pe 0 1m",
        "Rv0 v0 0 1m",
        "Rp12c p12c v0 120",
        "Rsafe safe_ok v0 10k",
    ]
    for idx, q in ((1, q1), (2, q2), (3, q3)):
        lines += [f"XQ{idx} p12c q{idx} q{idx}c WORLD_CONTACT", f"Vq{idx}c q{idx}c 0 {1 if q else 0}", f"Rqpd{idx} q{idx} v0 10k"]
    lines += [
        "Vrst rst_p 0 PULSE(0 1 0.08 1m 1m 0.12 10)",
        f"Vestop estop_p 0 PWL({_pwl((0, 0), (estop_win[0], 1), (estop_win[1], 0))})" if estop_win else "Vestop estop_p 0 0",
        f"Vtemp temp_c 0 PWL({_pwl(*temp_v)})" if isinstance(temp_v, list) else f"Vtemp temp_c 0 {temp_v}",
        "Vb1m b1p b1m 0",
        "Rb1load b1m b1n 4.8",     # 12 V / 4.8 ohm = 2.5 A (inside PTC_HOLD_3A)
        "Vb2m b2p b2m 0",
        "Rb2load b2m b2n 6",       # 12 V / 6 ohm = 2.0 A (inside FUSE_3A)
        "Vb3m b3p b3m 0",
        "Rb3load b3m b3n 10",      # 24 V / 10 ohm = 2.4 A (inside FUSE_3A)
    ]
    if short_b2_at is not None:
        lines += ["XSH b2p sh_m sh_c WORLD_CONTACT", "Rsh sh_m b2n 0.08", f"Vshc sh_c 0 PWL({_pwl((0, 0), (short_b2_at, 1))})"]
    return lines + [f"XDUT {PORTS} HOMELAB"] + WORLD


def _rating(model: str) -> float | None:
    m = re.search(r"_(\d+)A(\d*)$", model.upper())
    return float(f"{m.group(1)}.{m.group(2) or 0}") if m else None


def _load_bom(design_dir: Path) -> list[dict]:
    try:
        mj = json.loads((design_dir / "machine.json").read_text(encoding="utf-8"))
        return mj.get("bom") or []
    except (OSError, json.JSONDecodeError, TypeError):
        return []


def _salvaged_psu_cap(model: str, bom: list[dict], wc: dict[int, dict]) -> float | None:
    caps: list[float] = []
    for idx, line in enumerate(bom):
        if idx not in wc or wc[idx]["kind"] != "psu":
            continue
        models = line.get("model") or []
        names = [models] if isinstance(models, str) else models
        if model in [str(m).upper() for m in names] and "i_out_a" in wc[idx]["params"]:
            caps.append(float(wc[idx]["params"]["i_out_a"]))
    return min(caps) if caps else None


def rating_rules(netlist: str, bom: list[dict] | None = None, wc: dict[int, dict] | None = None) -> list[dict]:
    rules = []
    bom = bom or []
    wc = wc or {}
    for line in netlist.splitlines():
        w = line.split()
        if not w or w[0][0].upper() != "X":
            continue
        model, x = w[-1].upper(), re.escape(w[0].lower())
        r = _rating(model)
        if r is None:
            continue
        if model.startswith(("BREAKER_", "CONTACTOR_", "RLY_", "FUSE_")):
            rules.append({"match": rf"\.{x}\.vs\w*\)", "max_rms": r, "rms_over_s": 0.1, "from_s": 0.35,
                          "what": f"{w[0].lower()} ({model}) rated {r:g} A"})
        elif model.startswith("PSU_"):
            wc_cap = _salvaged_psu_cap(model, bom, wc)
            limit = min(r, wc_cap) if wc_cap is not None else r
            rules.append({"match": rf"\.{x}\.vsout\)", "max_rms": limit, "rms_over_s": 0.1, "from_s": 0.35,
                          "what": f"{w[0].lower()} ({model}) worst-case limit {limit:g} A"})
    return rules


def circuit_scenarios() -> list[dict]:
    return [
        {
            "name": "all bays energized cleanly",
            "tran": {"step": "0.5m", "stop": 0.55},
            "bench": bench(1, 1, 1, temp_v=0.40),
            "expect": [
                {"vector": "v(p12c,v0)", "from_s": 0.3, "to_s": 0.5, "above": 10.5, "why": "always-on 12V control holds"},
                {"vector": "v(safe_ok,v0)", "from_s": 0.3, "to_s": 0.5, "above": 9.0, "why": "safety chain latched closed"},
                {"vector": "v(b1p,b1n)", "from_s": 0.35, "to_s": 0.5, "above": 10.5, "why": "bay 1 compute 12V on"},
                {"vector": "v(b2p,b2n)", "from_s": 0.35, "to_s": 0.5, "above": 10.5, "why": "bay 2 DUT 12V on"},
                {"vector": "v(b3p,b3n)", "from_s": 0.35, "to_s": 0.5, "above": 21.0, "why": "bay 3 Machine #2 24V dock on"},
            ],
            "rated": True,
        },
        {
            "name": "all bay switches off keeps loads dead while control stays alive",
            "tran": {"step": "0.5m", "stop": 0.5},
            "bench": bench(0, 0, 0, temp_v=0.40),
            "expect": [
                {"vector": "v(p12c,v0)", "from_s": 0.3, "to_s": 0.45, "above": 10.5, "why": "control supply holds"},
                {"vector": "i(vb1m)", "from_s": 0.3, "to_s": 0.45, "abs_below": 0.1, "why": "bay 1 off"},
                {"vector": "i(vb2m)", "from_s": 0.3, "to_s": 0.45, "abs_below": 0.1, "why": "bay 2 off"},
                {"vector": "i(vb3m)", "from_s": 0.3, "to_s": 0.45, "abs_below": 0.1, "why": "bay 3 off"},
            ],
            "rated": False,
        },
        {
            "name": "emergency stop cuts all bays and stays latched off after release",
            "tran": {"step": "0.5m", "stop": 1.15},
            "bench": bench(1, 1, 1, estop_win=(0.45, 0.70)),
            "expect": [
                {"vector": "v(safe_ok,v0)", "from_s": 0.55, "to_s": 0.65, "below": 2.0, "why": "E-stop drops safety chain"},
                {"vector": "i(vb1m)", "from_s": 0.55, "to_s": 0.65, "abs_below": 0.1, "why": "bay 1 cut on E-stop"},
                {"vector": "i(vb3m)", "from_s": 0.55, "to_s": 0.65, "abs_below": 0.1, "why": "bay 3 cut on E-stop"},
                {"vector": "i(vb1m)", "from_s": 0.90, "to_s": 1.10, "abs_below": 0.1, "why": "stays latched off after release"},
                {"vector": "i(vb3m)", "from_s": 0.90, "to_s": 1.10, "abs_below": 0.1, "why": "bay 3 stays latched off"},
            ],
            "rated": False,
        },
        {
            "name": "enclosure over-temperature at 75 C opens latch and stays off",
            "tran": {"step": "0.5m", "stop": 1.15},
            "bench": bench(1, 1, 1, temp_v=[(0.0, 0.40), (0.45, 0.75), (0.75, 0.40)]),
            "expect": [
                {"vector": "v(safe_ok,v0)", "from_s": 0.55, "to_s": 0.70, "below": 2.0, "why": "70 C thermostat trips latch"},
                {"vector": "i(vb2m)", "from_s": 0.55, "to_s": 0.70, "abs_below": 0.1, "why": "bay 2 cut on over-temp"},
                {"vector": "i(vb2m)", "from_s": 0.90, "to_s": 1.10, "abs_below": 0.1, "why": "stays latched off after cooldown"},
            ],
            "rated": False,
        },
        {
            "name": "short on DUT bay 2 clears fuse without sagging control supply",
            "tran": {"step": "0.1m", "stop": 0.95},
            "bench": bench(1, 1, 1, short_b2_at=0.45),
            "expect": [
                {"vector": "v(b2p,b2n)", "from_s": 0.75, "to_s": 0.90, "below": 1.0, "why": "bay 2 fault isolated"},
                {"vector": "v(p12c,v0)", "from_s": 0.65, "to_s": 0.90, "above": 10.5, "why": "always-on 12V control survives short"},
            ],
            "rated": False,
        },
        {
            "name": "warm running at 58 C stays energized",
            "tran": {"step": "0.5m", "stop": 0.55},
            "bench": bench(1, 1, 1, temp_v=0.58),
            "expect": [
                {"vector": "v(safe_ok,v0)", "from_s": 0.35, "to_s": 0.5, "above": 9.0, "why": "70 C switch holds below 60 C hysteresis band"},
                {"vector": "v(b1p,b1n)", "from_s": 0.35, "to_s": 0.5, "above": 10.5, "why": "compute bay stays fed"},
            ],
            "rated": False,
        },
    ]


def circuit(design_dir: Path, failures: list[str], report: dict) -> None:
    cir = design_dir / "electrical" / "homelab.cir"
    if not cir.is_file():
        failures.append("missing electrical/homelab.cir")
        return
    netlist = cir.read_text(encoding="utf-8")
    lint = ca.lint_design(netlist)
    if lint:
        failures += [f"panel: {p}" for p in lint]
        return
    m = re.search(r"^\.subckt\s+HOMELAB\s+(.*)$", netlist, re.M | re.I)
    if not m or m.group(1).split() != PORTS.split():
        failures.append(f"panel: missing or mismatched .subckt HOMELAB ports ({PORTS})")
        return
    bom = _load_bom(design_dir)
    wc = salvage_spec.worst_case_params(bom, catalogue())
    for idx, line in enumerate(bom):
        if idx not in wc or wc[idx]["kind"] != "psu":
            continue
        models = line.get("model") or []
        for mod in ([models] if isinstance(models, str) else models):
            mod_u = str(mod).upper()
            r = _rating(mod_u)
            wc_i = wc[idx]["params"].get("i_out_a")
            if r is not None and wc_i is not None and r > wc_i:
                failures.append(
                    f"panel: BOM line {idx + 1} SPICE model {mod_u} ({r:g} A) exceeds salvaged {wc[idx]['donor']} worst-case {wc_i:g} A"
                )
    rules = rating_rules(netlist, bom, wc)
    report["panel"] = {}
    for sc in circuit_scenarios():
        out = ca.run(cir, [sc], rules=rules if sc["rated"] else [])
        failures += [f"panel: {p}" for p in out["problems"]]
        report["panel"][sc["name"]] = "pass" if out["ok"] else "FAIL"


def check_salvage_and_kit(mj: dict, design_dir: Path, failures: list[str], report: dict) -> None:
    bom = mj.get("bom") or []
    cir = design_dir / "electrical" / "homelab.cir"
    if cir.is_file():
        failures += [f"parts list: {p}" for p in ca.bom_covers_netlist(cir.read_text(encoding="utf-8"), bom)]

    cat = catalogue()
    valid_donors = {d["id"] for d in cat["devices"] if "always" not in d.get("skip_if", [])}
    failures += salvage_spec.check_salvaged_bom(bom, cat)
    failures.extend(check_salvaged_geometry(design_dir, bom, cat))
    wc = salvage_spec.worst_case_params(bom, cat)

    salvaged_lines = 0
    total_ntd = 0.0
    for i, line in enumerate(bom):
        try:
            total_ntd += float(line["qty"]) * float(line["unit_price_ntd"])
        except (KeyError, TypeError, ValueError):
            failures.append(f"bom line {i + 1} missing qty or unit_price_ntd")
        if str(line.get("origin") or "").lower() == "salvaged" and line.get("donor") in valid_donors:
            salvaged_lines += 1
        if not line.get("source"):
            failures.append(f"bom line {i + 1} missing sourcing URL or channel")

    # Check salvaged fan worst-case load against 12 V server PSU worst-case output
    psu_12v_min = min(
        (e["params"]["i_out_a"] for e in wc.values() if e["kind"] == "psu" and e["params"].get("v_out") == 12.0 and "i_out_a" in e["params"]),
        default=None,
    )
    fan_12v_draw = sum(
        e["qty"] * e["params"]["i_draw_a"]
        for e in wc.values()
        if e["kind"] in ("fan", "blower") and e["params"].get("v_nom") == 12.0 and "i_draw_a" in e["params"]
    )
    if psu_12v_min is not None and fan_12v_draw > psu_12v_min:
        failures.append(
            f"salvage load: worst-case 12 V fan draw {fan_12v_draw:g} A exceeds salvaged 12 V PSU worst-case {psu_12v_min:g} A"
        )

    by_donor = salvage_spec.salvage_share(bom, cat)
    share = by_donor["share"]
    if not bom:
        failures.append("salvage-first rule: the design has no parts list")
    # salvage first, line by line: a bought part a catalogued donor could supply must say why not
    failures += salvage_spec.check_bought_lines(bom, cat)

    quote = mj.get("quote") or {}
    q_total = float(quote.get("total_ntd") or 0)
    # No client quote here to gate; the hours salvage adds are reported as build time.
    report["salvage_labour"] = salvage_spec.salvage_labour(bom)
    report.update(parts_ntd=round(total_ntd), quote_ntd=round(q_total),
                  salvage={"salvaged_lines": salvaged_lines, "total_lines": len(bom), "donor_units": by_donor["donor_units"],
                           "new_lines": by_donor["new_lines"], "share": round(share, 2)})
    for name in KIT:
        p = design_dir / name
        if not p.is_file() or p.stat().st_size < 250:
            failures.append(f"build kit: {name} is missing or too short")

    proc_path = design_dir / "test_procedure.md"
    proc_text = proc_path.read_text(encoding="utf-8") if proc_path.is_file() else ""
    failures += salvage_spec.check_first_tests(bom, cat, proc_text)


def _trace_lanes(sc: dict, plant: HomeLabPlant, fails: list[str]) -> dict:
    rows = trace.sample(plant.log, DT, every_s=1.0)
    specs = [
        trace.analog("temp_c", "Enclosure temp", "°C", lambda r: r[1], limit=62.0),
        trace.analog("i_bay1", "Bay 1 Compute", "A", lambda r: r[2], limit=4.0),
        trace.analog("i_bay2", "Bay 2 DUT", "A", lambda r: r[3], limit=3.0),
        trace.analog("i_bay3", "Bay 3 M2 Dock", "A", lambda r: r[4], limit=3.0),
        trace.digital("bay1", "Bay 1 ON", lambda r: r[5][0]),
        trace.digital("bay2", "Bay 2 ON", lambda r: r[5][1]),
        trace.digital("bay3", "Bay 3 ON", lambda r: r[5][2]),
        trace.digital("fan_high", "Fan High", lambda r: r[6][1]),
        trace.digital("safe_ok", "Safety Latch OK", lambda r: r[8]),
        trace.digital("alarm", "Alarm", lambda r: r[7]),
    ]
    events = [(ts, cmd) for ts, cmd in sc.get("script", [])]
    if sc.get("estop_window"):
        events += [(sc["estop_window"][0], "E-stop pressed"), (sc["estop_window"][1], "E-stop released")]
    if sc.get("open_temp_at") is not None:
        events += [(sc["open_temp_at"], "Temp sensor wire breaks")]
    if sc.get("blocked_after") is not None:
        events += [(sc["blocked_after"], "Intake blocked")]
    events += [(t, "Power cut") for t in sc.get("power_cuts", [])]
    return trace.scenario(sc["name"], fails, rows, specs, sorted(events))


def run(design_dir: Path) -> dict:
    design_dir = Path(design_dir).resolve()
    failures, report = [], {}
    try:
        mj = json.loads((design_dir / "machine.json").read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {"ok": False, "failures": ["missing machine.json"]}
    except json.JSONDecodeError as exc:
        return {"ok": False, "failures": [f"machine.json does not parse: {exc}"]}

    firmware(mj, design_dir, failures, report)
    circuit(design_dir, failures, report)
    check_salvage_and_kit(mj, design_dir, failures, report)
    return {"ok": not failures, "failures": failures, "report": report}


if __name__ == "__main__":
    if "--traces" in sys.argv:
        TRACES = []
    result = run(Path(sys.argv[1]))
    if TRACES is not None:
        trace.write(
            sys.argv[sys.argv.index("--traces") + 1],
            "seed-homelab",
            TRACES,
            suite=__file__,
            note="Coupled enclosure thermal rise, bay currents, watchdog shedding, safety latch, and alarm across 7 scenarios.",
        )
    print(json.dumps(result, ensure_ascii=False, indent=1))
    sys.exit(0 if result["ok"] else 1)
