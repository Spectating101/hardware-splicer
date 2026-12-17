"""Coupled electrical + firmware + thermal + salvage acceptance suite for Station 2 (Salvaged Multi-Tool Fabricator).

    PYTHONPATH=src python projects/make-it-work/salvage-fabricator/acceptance.py <design_dir> [--traces <out.json>]

Runs an ATmega2560 firmware build (`simavr`) in closed loop with a thermal/spindle plant across 7 scenarios
(print-mode bring-up & thermal hold, CNC mode with hotend lockout, open-thermistor thermal trip, spindle stall
overcurrent trip, 12 s host watchdog shed, upstream/local E-stop latching, and EEPROM spindle limit persistence
across power cuts), runs 6 `ngspice` circuit scenarios on `electrical/fabricator.cir`, and checks dock +
salvage-first BOM coverage against `junk_devices.json`.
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
PORTS = "p24_in p12c v0 host_ok door_ok estop_p rst_p temp_c q_mot q_tool q_fan mot_p mot_n tool_p tool_n fan_p fan_n safe_ok"
WORLD = [".subckt WORLD_CONTACT a b ctl", "S1 a b ctl 0 HS_SW_LOGIC", ".ends"]

SCENARIOS = [
    {
        "name": "print mode bringup, homing, thermal hold and telemetry",
        "seconds": 85.0,
        "ambient_c": 26.0,
        "spindle_load_a": [(0.0, 0.2)],
        "pings": [float(t) for t in range(4, 85, 5)],
        "script": [
            [5.0, "MODE PRINT"],
            [7.0, "HOME"],
            [9.0, "TEMP 200"],
            [11.0, "JOB START"],
            [50.0, "STATUS"],
        ],
        "check_mode": "print_bringup",
    },
    {
        "name": "cnc mode mills PCB blank with hotend locked off",
        "seconds": 75.0,
        "ambient_c": 26.0,
        "spindle_load_a": [(0.0, 1.4)],
        "pings": [float(t) for t in range(4, 75, 5)],
        "script": [
            [5.0, "MODE CNC"],
            [7.0, "HOME"],
            [9.0, "SPINDLE 1"],
            [11.0, "JOB START"],
            [15.0, "TEMP 200"],
            [40.0, "STATUS"],
        ],
        "check_mode": "cnc_mode",
    },
    {
        "name": "broken thermistor trips heater, forces cooling, and rejects premature RESET",
        "seconds": 75.0,
        "ambient_c": 26.0,
        "spindle_load_a": [(0.0, 0.2)],
        "open_temp_window": (30.0, 48.0),
        "pings": [float(t) for t in range(4, 75, 5)],
        "script": [
            [5.0, "MODE PRINT"],
            [7.0, "HOME"],
            [9.0, "TEMP 200"],
            [11.0, "JOB START"],
            [38.0, "RESET"],
            [62.0, "RESET"],
        ],
        "check_mode": "broken_temp",
    },
    {
        "name": "spindle stall overcurrent trips CNC mode cleanly",
        "seconds": 75.0,
        "ambient_c": 26.0,
        "spindle_load_a": [(0.0, 1.2), (30.0, 3.6)],
        "pings": [float(t) for t in range(4, 75, 5)],
        "script": [
            [5.0, "MODE CNC"],
            [7.0, "HOME"],
            [9.0, "SPINDLE 1"],
            [11.0, "JOB START"],
            [45.0, "SPINDLE 1"],
        ],
        "check_mode": "spindle_oc",
    },
    {
        "name": "host watchdog loss drops heater, spindle and motion safely",
        "seconds": 75.0,
        "ambient_c": 26.0,
        "spindle_load_a": [(0.0, 1.2)],
        "pings": [float(t) for t in range(4, 26, 5)],
        "script": [
            [5.0, "MODE CNC"],
            [7.0, "HOME"],
            [9.0, "SPINDLE 1"],
            [11.0, "JOB START"],
        ],
        "check_mode": "watchdog",
    },
    {
        "name": "upstream Station 1 E-stop / door interlock drops and latches off",
        "seconds": 85.0,
        "ambient_c": 26.0,
        "spindle_load_a": [(0.0, 1.2)],
        "estop_window": (30.0, 50.0),
        "pings": [float(t) for t in range(4, 85, 5)],
        "script": [
            [5.0, "MODE PRINT"],
            [7.0, "HOME"],
            [9.0, "TEMP 200"],
            [11.0, "JOB START"],
        ],
        "check_mode": "estop",
    },
    {
        "name": "EEPROM spindle limit survives power cut while outputs stay off at reboot",
        "seconds": 85.0,
        "ambient_c": 26.0,
        "spindle_load_a": [(0.0, 1.1), (55.0, 2.2)],
        "power_cuts": [35.0],
        "pings": [float(t) for t in range(4, 34, 5)] + [float(t) for t in range(42, 85, 5)],
        "script": [
            [8.0, "LIMIT SPINDLE 1.8"],
            [10.0, "MODE CNC"],
            [11.5, "HOME"],
            [13.0, "SPINDLE 1"],
            [14.5, "JOB START"],
            [44.0, "MODE CNC"],
            [45.5, "HOME"],
            [47.0, "SPINDLE 1"],
            [48.5, "JOB START"],
        ],
        "check_mode": "eeprom",
    },
]


def _step_profile(schedule: list[tuple[float, float]], t: float) -> float:
    val = schedule[0][1]
    for ts, v in schedule:
        if t >= ts:
            val = v
    return val


class FabricatorPlant:
    """Coupled nozzle thermal + spindle load + hardwired dock interlock plant for simavr."""

    def __init__(self, sc: dict, full_scale_v: float = 5.0):
        self.sc = sc
        self.full = full_scale_v
        self.t = 0.0
        self.temp_c = float(sc.get("ambient_c", 26.0))
        self.log: list[tuple] = []

    def step(self, t: float, outs: dict) -> dict:
        dt = max(0.0, t - self.t)
        self.t = t
        mot = outs.get("mot", 0.0) > 0.5
        heater = outs.get("heater", 0.0) > 0.5
        spindle = outs.get("spindle", 0.0) > 0.5
        fan = outs.get("fan", 0.0) > 0.5
        alarm = outs.get("alarm", 0.0) > 0.5

        ew = self.sc.get("estop_window")
        safe_ok = 0 if (ew and ew[0] <= t < ew[1]) else 1
        eff_heater = heater and bool(safe_ok)
        eff_spindle = spindle and bool(safe_ok)

        ambient = float(self.sc.get("ambient_c", 26.0))
        heat_in_c_s = 7.5 if eff_heater else 0.0
        cool_k = 0.025 if fan else 0.015
        dtemp = (heat_in_c_s - cool_k * (self.temp_c - ambient)) * dt
        self.temp_c = max(ambient - 1.0, min(280.0, self.temp_c + dtemp))

        ow = self.sc.get("open_temp_window")
        broken_temp = (ow is not None and ow[0] <= t < ow[1]) or (self.sc.get("open_temp_at") is not None and t >= self.sc["open_temp_at"])
        temp_v = 0.0 if broken_temp else min(self.full, 0.5 + 0.015 * self.temp_c)

        i_spindle = _step_profile(self.sc["spindle_load_a"], t) if eff_spindle else 0.0
        self.log.append((t, self.temp_c, i_spindle, mot, heater, spindle, fan, alarm, bool(safe_ok)))
        return {
            "analog": {
                "temp_v": temp_v,
                "i_spindle": min(self.full, i_spindle),
            },
            "digital": {
                "safe_ok": safe_ok,
                "endstop": 1,
            },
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

    if mode == "print_bringup":
        if "PONG" not in uart:
            fails.append("firmware did not answer PING with PONG")
        if not ("MODE=PRINT" in uart and "T=" in uart):
            fails.append("STATUS reply missing structured PRINT telemetry")
        if not any_after(42.0, lambda r: 185.0 <= r[1] <= 215.0):
            fails.append("hotend did not reach and hold 185-215 C in PRINT mode")
        if not any_after(15.0, lambda r: r[3] and r[6], 80.0):
            fails.append("motion or cooling fan failed to stay active during print job")
        if any_after(0.0, lambda r: r[5]):
            fails.append("CNC spindle energized during PRINT mode (mutual exclusion broken)")
        if any_after(2.0, lambda r: r[7]):
            fails.append("false alarm raised during healthy print run")
    elif mode == "cnc_mode":
        if "ERR MODE" not in uart:
            fails.append("TEMP command in CNC mode was not rejected with ERR MODE")
        if not any_after(14.0, lambda r: r[3] and r[5] and r[6], 70.0):
            fails.append("CNC spindle, motion or fan failed to run cleanly")
        if any_after(0.0, lambda r: r[4]):
            fails.append("hotend heater energized during CNC mode (mutual exclusion broken)")
        if any_after(2.0, lambda r: r[7]):
            fails.append("false alarm raised during healthy CNC run")
    elif mode == "broken_temp":
        if any_after(32.0, lambda r: r[4] or r[3]):
            fails.append("heater or motion stayed on > 2.0 s after thermistor wire broke (0 V)")
        if any_after(32.0, lambda r: not r[6], 48.0):
            fails.append("cooling fan did not stay forced ON on broken thermistor fault")
        if not any_after(32.0, lambda r: r[7], 48.0):
            fails.append("alarm did not latch on broken thermistor fault")
        if "ERR CANNOT_RESET" not in uart:
            fails.append("RESET while thermistor was open was not rejected with ERR CANNOT_RESET")
    elif mode == "spindle_oc":
        if not any_after(14.0, lambda r: r[5], 29.0):
            fails.append("spindle did not run before stall injection")
        if any_after(31.5, lambda r: r[5] or r[3]):
            fails.append("spindle or motion remained on > 1.5 s after 3.6 A overcurrent")
        if not any_after(31.5, lambda r: r[7]):
            fails.append("alarm stayed off after spindle overcurrent trip")
    elif mode == "watchdog":
        if not any_after(14.0, lambda r: r[3] and r[5], 25.0):
            fails.append("CNC outputs were not active while host pings were healthy")
        if any_after(40.5, lambda r: r[3] or r[4] or r[5]):
            fails.append("tool/motion outputs did not shed within 15.5 s after host watchdog expired")
        if any_after(40.5, lambda r: not r[6]):
            fails.append("cooling fan did not stay forced ON on host watchdog shed")
        if not any_after(40.5, lambda r: r[7]):
            fails.append("alarm did not light on host watchdog expiry")
    elif mode == "estop":
        if any_after(30.6, lambda r: r[3] or r[4] or r[5], 50.0):
            fails.append("outputs stayed commanded ON > 0.6 s after safe_ok dropped")
        if any_after(51.0, lambda r: r[3] or r[4] or r[5]):
            fails.append("outputs auto-restarted after E-stop release without explicit RESET + JOB")
        if not any_after(31.0, lambda r: r[7]):
            fails.append("alarm did not latch on safe_ok E-stop trip")
    elif mode == "eeprom":
        if any_after(36.0, lambda r: r[3] or r[4] or r[5], 43.0):
            fails.append("fabricator auto-energized outputs right after power cut at 35 s")
        if not any_after(49.5, lambda r: r[5], 54.5):
            fails.append("spindle failed to re-enable when explicitly commanded after reboot")
        if any_after(56.5, lambda r: r[5] or r[3]):
            fails.append("spindle failed to trip at 2.2 A after reboot (EEPROM 1.8 A limit lost)")

    max_t = max((r[1] for r in log), default=0.0)
    peak_i = max((r[2] for r in log), default=0.0)
    return fails, {"max_temp_c": round(max_t, 1), "peak_spindle_a": round(peak_i, 2)}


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
        mot, heater, spindle = _pin(fqbn, c["mot"]), _pin(fqbn, c["heater"]), _pin(fqbn, c["spindle"])
        fan, alarm = _pin(fqbn, c["fan"]), _pin(fqbn, c["alarm"])
        safe_ok, endstop = _pin(fqbn, c["safe_ok"]), _pin(fqbn, c["endstop"])
        temp_pin, cur_pin = str(c["temp_in"]).upper(), str(c["spindle_current_in"]).upper()
    except (KeyError, TypeError):
        failures.append("controller: provide mot, heater, spindle, fan, alarm, safe_ok, endstop, temp_in, spindle_current_in")
        return

    digital = [mot, heater, spindle, fan, alarm, safe_ok, endstop]
    if None in digital or len(set(digital)) != len(digital):
        failures.append("controller: pins must map to 7 distinct valid Mega pins")
        return
    if any(not re.fullmatch(r"A\d{1,2}", p) for p in [temp_pin, cur_pin]):
        failures.append("controller: temp_in and spindle_current_in must use analog pins A0..A15")
        return

    sketch = design_dir / str(c.get("sketch", ""))
    if not sketch.is_file():
        failures.append(f"controller.sketch {c.get('sketch')} not found in design/")
        return

    def one(sc: dict):
        plant = FabricatorPlant(sc, known["analog_full_scale_v"])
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
                    "mot": mot,
                    "heater": heater,
                    "spindle": spindle,
                    "fan": fan,
                    "alarm": alarm,
                },
                "analog": {
                    "temp_v": temp_pin,
                    "i_spindle": cur_pin,
                },
                "digital": {
                    "safe_ok": safe_ok,
                    "endstop": endstop,
                },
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

    wc = salvage_spec.worst_case_params(mj.get("bom") or [], catalogue())
    peak_24v = max((r[2] for _, plant, sim in results if sim.get("ok") for r in plant.log), default=0.0)
    for entry in wc.values():
        if entry["kind"] == "psu" and entry["params"].get("v_out") == 24.0 and "i_out_a" in entry["params"]:
            i_out = entry["params"]["i_out_a"]
            if peak_24v > i_out:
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
    q_mot: float = 1,
    q_tool: float = 1,
    q_fan: float = 1,
    host_ok_seq: float | list[tuple[float, float]] = 1,
    door_ok_seq: float | list[tuple[float, float]] = 1,
    estop_win: tuple[float, float] | None = None,
    temp_v: float | list[tuple[float, float]] = 0.65,
    short_tool_at: float | None = None,
    mot_load_ohm: float = 24.0,
    fan_load_ohm: float = 80.0,
) -> list[str]:
    lines = [
        "Vac l n SIN(0 311 60)",
        "Rn_gnd n 0 1meg",
        "Rpe pe 0 1m",
        "Rv0 v0 0 1m",
        "XPSU_CTL l n p12c v0 PSU_12V_5A",
        "XPSU_M2 l n p24_in v0 PSU_24V_10A",
        "Rp12c p12c v0 120",
        "Rp24 p24_in v0 1k",
        "Rsafe safe_ok v0 10k",
        "XHOST p12c host_ok host_c WORLD_CONTACT",
        f"Vhost host_c 0 PWL({_pwl(*host_ok_seq)})" if isinstance(host_ok_seq, list) else f"Vhost host_c 0 {host_ok_seq}",
        "Rhostpd host_ok v0 10k",
        "XDOOR p12c door_ok door_c WORLD_CONTACT",
        f"Vdoor door_c 0 PWL({_pwl(*door_ok_seq)})" if isinstance(door_ok_seq, list) else f"Vdoor door_c 0 {door_ok_seq}",
        "Rdoorpd door_ok v0 10k",
    ]
    for name, q in (("mot", q_mot), ("tool", q_tool), ("fan", q_fan)):
        lines += [
            f"XQ_{name} p12c q_{name} q_{name}c WORLD_CONTACT",
            f"Vq_{name}c q_{name}c 0 {1 if q else 0}",
            f"Rqpd_{name} q_{name} v0 10k",
        ]
    lines += [
        "Vrst rst_p 0 PULSE(0 1 0.08 1m 1m 0.12 10)",
        f"Vestop estop_p 0 PWL({_pwl((0, 0), (estop_win[0], 1), (estop_win[1], 0))})" if estop_win else "Vestop estop_p 0 0",
        f"Vtemp temp_c 0 PWL({_pwl(*temp_v)})" if isinstance(temp_v, list) else f"Vtemp temp_c 0 {temp_v}",
        "Vmotm mot_p mot_m 0",
        f"Rmotload mot_m mot_n {mot_load_ohm:g}",     # default 24 V / 24 ohm = 1.0 A
        "Vtoolm tool_p tool_m 0",
        "Rtoolload tool_m tool_n 20",   # 24 V / 20 ohm = 1.2 A
        "Vfanm fan_p fan_m 0",
        f"Rfanload fan_m fan_n {fan_load_ohm:g}",      # default 24 V / 80 ohm = 0.3 A (total 2.5 A <= 3.0 A dock limit)
    ]
    if short_tool_at is not None:
        lines += ["XSH tool_p sh_m sh_c WORLD_CONTACT", "Rsh sh_m tool_n 0.08", f"Vshc sh_c 0 PWL({_pwl((0, 0), (short_tool_at, 1))})"]
    return lines + [f"XDUT {PORTS} FABRICATOR"] + WORLD


def _rating(model: str) -> float | None:
    m = re.search(r"_(\d+)A(\d*)$", model.upper())
    return float(f"{m.group(1)}.{m.group(2) or 0}") if m else None


def rating_rules(netlist: str) -> list[dict]:
    rules = []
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
    return rules


def _load_bom(design_dir: Path) -> list[dict]:
    try:
        mj = json.loads((design_dir / "machine.json").read_text(encoding="utf-8"))
        return mj.get("bom") or []
    except (OSError, json.JSONDecodeError, TypeError):
        return []


def circuit_scenarios(mot_load_ohm: float = 24.0, fan_load_ohm: float = 80.0) -> list[dict]:
    return [
        {
            "name": "healthy dock reset and normal motion + tool + fan enable",
            "tran": {"step": "0.5m", "stop": 0.55},
            "bench": bench(1, 1, 1, temp_v=0.65, mot_load_ohm=mot_load_ohm, fan_load_ohm=fan_load_ohm),
            "expect": [
                {"vector": "v(p12c,v0)", "from_s": 0.3, "to_s": 0.5, "above": 10.5, "why": "12 V control holds"},
                {"vector": "v(safe_ok,v0)", "from_s": 0.3, "to_s": 0.5, "above": 9.0, "why": "safety chain latched closed"},
                {"vector": "v(mot_p,mot_n)", "from_s": 0.35, "to_s": 0.5, "above": 21.0, "why": "24 V motion bus on"},
                {"vector": "v(tool_p,tool_n)", "from_s": 0.35, "to_s": 0.5, "above": 21.0, "why": "24 V toolhead bus on"},
                {"vector": "v(fan_p,fan_n)", "from_s": 0.35, "to_s": 0.5, "above": 21.0, "why": "24 V cooling fan bus on"},
            ],
            "rated": True,
        },
        {
            "name": "upstream Station 1 safe_ok loss drops all 24 V loads while 12 V control survives",
            "tran": {"step": "0.5m", "stop": 1.15},
            "bench": bench(1, 1, 1, host_ok_seq=[(0.0, 1), (0.45, 0), (0.75, 1)]),
            "expect": [
                {"vector": "v(safe_ok,v0)", "from_s": 0.55, "to_s": 0.70, "below": 2.0, "why": "upstream safe_ok drops chain"},
                {"vector": "i(vmotm)", "from_s": 0.55, "to_s": 0.70, "abs_below": 0.1, "why": "motion dropped"},
                {"vector": "i(vtoolm)", "from_s": 0.55, "to_s": 0.70, "abs_below": 0.1, "why": "toolhead dropped"},
                {"vector": "v(p12c,v0)", "from_s": 0.55, "to_s": 1.10, "above": 10.5, "why": "12 V control rail stays alive"},
                {"vector": "i(vmotm)", "from_s": 0.90, "to_s": 1.10, "abs_below": 0.1, "why": "stays latched off after upstream recovery"},
            ],
            "rated": False,
        },
        {
            "name": "enclosure door open mid-job drops and latches off until reset",
            "tran": {"step": "0.5m", "stop": 1.15},
            "bench": bench(1, 1, 1, door_ok_seq=[(0.0, 1), (0.45, 0), (0.75, 1)]),
            "expect": [
                {"vector": "v(safe_ok,v0)", "from_s": 0.55, "to_s": 0.70, "below": 2.0, "why": "door switch opens chain"},
                {"vector": "i(vtoolm)", "from_s": 0.55, "to_s": 0.70, "abs_below": 0.1, "why": "toolhead cut on door open"},
                {"vector": "i(vtoolm)", "from_s": 0.90, "to_s": 1.10, "abs_below": 0.1, "why": "stays latched off after door closes"},
            ],
            "rated": False,
        },
        {
            "name": "local E-stop press cuts all rails and stays latched off after release",
            "tran": {"step": "0.5m", "stop": 1.15},
            "bench": bench(1, 1, 1, estop_win=(0.45, 0.70)),
            "expect": [
                {"vector": "v(safe_ok,v0)", "from_s": 0.55, "to_s": 0.65, "below": 2.0, "why": "local E-stop drops chain"},
                {"vector": "i(vmotm)", "from_s": 0.55, "to_s": 0.65, "abs_below": 0.1, "why": "motion cut on E-stop"},
                {"vector": "i(vtoolm)", "from_s": 0.90, "to_s": 1.10, "abs_below": 0.1, "why": "stays latched off after release"},
            ],
            "rated": False,
        },
        {
            "name": "85 C thermal switch trips power contactor independently of firmware",
            "tran": {"step": "0.5m", "stop": 1.15},
            "bench": bench(1, 1, 1, temp_v=[(0.0, 0.65), (0.45, 0.90), (0.75, 0.65)]),
            "expect": [
                {"vector": "v(safe_ok,v0)", "from_s": 0.55, "to_s": 0.70, "below": 2.0, "why": "85 C switch opens chain"},
                {"vector": "i(vtoolm)", "from_s": 0.55, "to_s": 0.70, "abs_below": 0.1, "why": "toolhead cut at 90 C"},
                {"vector": "i(vtoolm)", "from_s": 0.90, "to_s": 1.10, "abs_below": 0.1, "why": "stays latched off after cooldown"},
            ],
            "rated": False,
        },
        {
            "name": "toolhead short blows 3 A fuse without sagging 12 V control or 24 V motion rails",
            "tran": {"step": "0.1m", "stop": 0.95},
            "bench": bench(1, 1, 1, short_tool_at=0.45),
            "expect": [
                {"vector": "v(tool_p,tool_n)", "from_s": 0.75, "to_s": 0.90, "below": 1.0, "why": "toolhead fault isolated"},
                {"vector": "v(mot_p,mot_n)", "from_s": 0.75, "to_s": 0.90, "above": 21.0, "why": "24 V motion rail recovers once fuse clears"},
                {"vector": "v(p12c,v0)", "from_s": 0.65, "to_s": 0.90, "above": 10.5, "why": "12 V control rail survives short"},
            ],
            "rated": False,
        },
    ]


def circuit(design_dir: Path, failures: list[str], report: dict) -> None:
    cir = design_dir / "electrical" / "fabricator.cir"
    if not cir.is_file():
        failures.append("missing electrical/fabricator.cir")
        return
    netlist = cir.read_text(encoding="utf-8")
    lint = ca.lint_design(netlist)
    if lint:
        failures += [f"panel: {p}" for p in lint]
        return
    m = re.search(r"^\.subckt\s+FABRICATOR\s+(.*)$", netlist, re.M | re.I)
    if not m or m.group(1).split() != PORTS.split():
        failures.append(f"panel: missing or mismatched .subckt FABRICATOR ports ({PORTS})")
        return

    bom = _load_bom(design_dir)
    wc = salvage_spec.worst_case_params(bom, catalogue())
    mot_load_ohm = 24.0
    fan_load_ohm = 80.0
    fan_total_i = 0.0
    mot_total_i = 0.0
    for e in wc.values():
        p = e["params"]
        if e["kind"] in ("fan", "blower"):
            if "v_nom" in p and p["v_nom"] != 24.0:
                failures.append(
                    f"panel: salvaged fan {e['donor']}/{e['provides']} worst-case {p['v_nom']:g} V incompatible with 24 V fan bus"
                )
            if "i_draw_a" in p:
                fan_total_i += e["qty"] * p["i_draw_a"]
        elif e["kind"] in ("motor", "motion", "stepper"):
            cur = p.get("i_draw_a", p.get("i_phase_a"))
            if cur is not None:
                mot_total_i += e["qty"] * cur
    if fan_total_i > 0:
        fan_load_ohm = max(0.5, 24.0 / fan_total_i)
    if mot_total_i > 1.0:
        mot_load_ohm = max(0.5, 24.0 / mot_total_i)

    rules = rating_rules(netlist)
    for e in wc.values():
        if e["kind"] == "psu" and e["params"].get("v_out") == 24.0 and "i_out_a" in e["params"]:
            rules.append({
                "match": r"\.xpsu_m2\.vsout\)",
                "max_rms": e["params"]["i_out_a"],
                "rms_over_s": 0.1,
                "from_s": 0.35,
                "what": f"xpsu_m2 salvaged {e['donor']} worst-case {e['params']['i_out_a']:g} A",
            })

    report["panel"] = {}
    for sc in circuit_scenarios(mot_load_ohm=mot_load_ohm, fan_load_ohm=fan_load_ohm):
        out = ca.run(cir, [sc], rules=rules if sc["rated"] else [])
        failures += [f"panel: {p}" for p in out["problems"]]
        report["panel"][sc["name"]] = "pass" if out["ok"] else "FAIL"


def check_salvage_and_kit(mj: dict, design_dir: Path, failures: list[str], report: dict) -> None:
    bom = mj.get("bom") or []
    cir = design_dir / "electrical" / "fabricator.cir"
    if cir.is_file():
        failures += [f"parts list: {p}" for p in ca.bom_covers_netlist(cir.read_text(encoding="utf-8"), bom)]

    dock = mj.get("dock") or {}
    if (
        dock.get("upstream_station") != "seed-homelab"
        or dock.get("upstream_bay") != 3
        or float(dock.get("supply_v") or 0) != 24.0
        or float(dock.get("max_current_a") or 0) > 3.0
        or dock.get("interlock_signal") != "safe_ok"
    ):
        failures.append("dock contract missing or incompatible with seed-homelab Bay 3 (24 V, <= 3 A, safe_ok)")

    cat = catalogue()
    valid_donors = {d["id"] for d in cat["devices"] if "always" not in d.get("skip_if", [])}
    failures += salvage_spec.check_salvaged_bom(bom, cat)
    failures.extend(check_salvaged_geometry(design_dir, bom, cat))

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


def _trace_lanes(sc: dict, plant: FabricatorPlant, fails: list[str]) -> dict:
    rows = trace.sample(plant.log, DT, every_s=1.0)
    specs = [
        trace.analog("temp_c", "Nozzle temp", "°C", lambda r: r[1], limit=260.0),
        trace.analog("i_spindle", "Spindle current", "A", lambda r: r[2], limit=2.5),
        trace.digital("mot", "Motion", lambda r: r[3]),
        trace.digital("heater", "Heater", lambda r: r[4]),
        trace.digital("spindle", "Spindle", lambda r: r[5]),
        trace.digital("fan", "Cooling Fan", lambda r: r[6]),
        trace.digital("safe_ok", "Safety Chain OK", lambda r: r[8]),
        trace.digital("alarm", "Alarm", lambda r: r[7]),
    ]
    events = [(ts, cmd) for ts, cmd in sc.get("script", [])]
    if sc.get("estop_window"):
        events += [(sc["estop_window"][0], "Safety loop opened"), (sc["estop_window"][1], "Safety loop closed")]
    if sc.get("open_temp_at") is not None:
        events += [(sc["open_temp_at"], "Thermistor wire breaks")]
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
            "salvage-fabricator",
            TRACES,
            suite=__file__,
            note="Coupled nozzle thermal loop, PRINT/CNC mutex, spindle overcurrent, watchdog shed, safety latch, and EEPROM persistence across 7 scenarios.",
        )
    print(json.dumps(result, ensure_ascii=False, indent=1))
    sys.exit(0 if result["ok"] else 1)
