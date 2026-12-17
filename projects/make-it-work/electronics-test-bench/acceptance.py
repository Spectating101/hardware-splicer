"""Coupled electrical + firmware + thermal + salvage acceptance suite for Station 3 (Electronics Reflow & Automated Test Bench).

    PYTHONPATH=src python projects/make-it-work/electronics-test-bench/acceptance.py <design_dir> [--traces <out.json>]

Runs an ATmega2560 firmware build (`simavr`) in closed loop with a chamber/DUT plant across 7 scenarios
(lead-free 235 C reflow ramp with DUT locked out, automated PASS grading with heater locked out, shorted DUT
overcurrent trip, open-thermocouple cutoff, 12 s host watchdog shed, upstream/local E-stop latching, and EEPROM
DUT current limit persistence across power cuts), runs 6 `ngspice` scenarios on `electrical/testbench.cir`, and
checks Bay 2 dock compatibility + salvage-first BOM coverage against `junk_devices.json`.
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
PORTS = "l n pe p12_in p12c v0 host_ok door_ok estop_p rst_p temp_c q_heat q_dut q_cool heat_l heat_n dut_p dut_n cool_p cool_n safe_ok"
WORLD = [".subckt WORLD_CONTACT a b ctl", "S1 a b ctl 0 HS_SW_LOGIC", ".ends"]

SCENARIOS = [
    {
        "name": "reflow mode tracks lead-free 235 C peak with DUT locked off",
        "seconds": 75.0,
        "ambient_c": 26.0,
        "dut_v": 12.0,
        "dut_load_a": [(0.0, 0.0)],
        "pings": [float(t) for t in range(4, 75, 5)],
        "script": [
            [5.0, "MODE REFLOW"],
            [7.0, "REFLOW START"],
            [10.0, "DUT 1"],
            [36.0, "STATUS"],
        ],
        "check_mode": "reflow_bringup",
    },
    {
        "name": "test mode grades healthy salvaged board PASS with heater locked off",
        "seconds": 55.0,
        "ambient_c": 26.0,
        "dut_v": 12.0,
        "dut_load_a": [(0.0, 1.6)],
        "pings": [float(t) for t in range(4, 55, 5)],
        "script": [
            [5.0, "MODE TEST"],
            [7.0, "DUT 1"],
            [9.0, "LOAD 1"],
            [12.0, "REFLOW START"],
            [25.0, "GRADE"],
            [35.0, "STATUS"],
        ],
        "check_mode": "test_pass",
    },
    {
        "name": "shorted salvage DUT overcurrent trips cleanly",
        "seconds": 60.0,
        "ambient_c": 26.0,
        "dut_v": 12.0,
        "dut_load_a": [(0.0, 1.4), (30.0, 3.2)],
        "pings": [float(t) for t in range(4, 60, 5)],
        "script": [
            [5.0, "MODE TEST"],
            [7.0, "DUT 1"],
            [9.0, "LOAD 1"],
            [45.0, "DUT 1"],
        ],
        "check_mode": "dut_oc",
    },
    {
        "name": "broken thermocouple trips heater, forces cooling, and keeps cooling on hot RESET",
        "seconds": 65.0,
        "ambient_c": 26.0,
        "dut_v": 12.0,
        "dut_load_a": [(0.0, 0.0)],
        "open_temp_window": (25.0, 42.0),
        "pings": [float(t) for t in range(4, 65, 5)],
        "script": [
            [5.0, "MODE REFLOW"],
            [7.0, "REFLOW START"],
            [33.0, "RESET"],
            [47.0, "RESET"],
        ],
        "check_mode": "broken_tc",
    },
    {
        "name": "host watchdog loss drops reflow heater and DUT power safely",
        "seconds": 65.0,
        "ambient_c": 26.0,
        "dut_v": 12.0,
        "dut_load_a": [(0.0, 1.2)],
        "pings": [float(t) for t in range(4, 26, 5)],
        "script": [
            [5.0, "MODE TEST"],
            [7.0, "DUT 1"],
            [9.0, "LOAD 1"],
        ],
        "check_mode": "watchdog",
    },
    {
        "name": "upstream Station 1 E-stop / door interlock drops and latches off",
        "seconds": 75.0,
        "ambient_c": 26.0,
        "dut_v": 12.0,
        "dut_load_a": [(0.0, 0.0)],
        "estop_window": (25.0, 45.0),
        "pings": [float(t) for t in range(4, 75, 5)],
        "script": [
            [5.0, "MODE REFLOW"],
            [7.0, "REFLOW START"],
        ],
        "check_mode": "estop",
    },
    {
        "name": "EEPROM DUT current limit survives power cut while outputs stay off at reboot",
        "seconds": 80.0,
        "ambient_c": 26.0,
        "dut_v": 12.0,
        "dut_load_a": [(0.0, 1.2), (55.0, 1.9)],
        "power_cuts": [35.0],
        "pings": [float(t) for t in range(4, 34, 5)] + [float(t) for t in range(42, 80, 5)],
        "script": [
            [8.0, "LIMIT DUT 1.5"],
            [10.0, "MODE TEST"],
            [12.0, "DUT 1"],
            [14.0, "LOAD 1"],
            [44.0, "MODE TEST"],
            [46.0, "DUT 1"],
            [48.0, "LOAD 1"],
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


class TestBenchPlant:
    """Coupled reflow chamber + 12 V DUT load + hardwired dock interlock plant for simavr."""

    def __init__(self, sc: dict, full_scale_v: float = 5.0):
        self.sc = sc
        self.full = full_scale_v
        self.t = 0.0
        self.temp_c = float(sc.get("ambient_c", 26.0))
        self.log: list[tuple] = []

    def step(self, t: float, outs: dict) -> dict:
        dt = max(0.0, t - self.t)
        self.t = t
        heater = outs.get("heater", 0.0) > 0.5
        dut = outs.get("dut", 0.0) > 0.5
        load = outs.get("load", 0.0) > 0.5
        cool = outs.get("cool", 0.0) > 0.5
        alarm = outs.get("alarm", 0.0) > 0.5

        ew = self.sc.get("estop_window")
        safe_ok = 0 if (ew and ew[0] <= t < ew[1]) else 1
        eff_heater = heater and bool(safe_ok)
        eff_dut = dut and bool(safe_ok)

        ambient = float(self.sc.get("ambient_c", 26.0))
        heat_c_s = 10.5 if eff_heater else 0.0
        cool_k = 0.065 if cool else 0.010
        dtemp = (heat_c_s - cool_k * (self.temp_c - ambient)) * dt
        self.temp_c = max(ambient - 1.0, min(290.0, self.temp_c + dtemp))

        ow = self.sc.get("open_temp_window")
        broken_temp = (ow is not None and ow[0] <= t < ow[1]) or (self.sc.get("open_temp_at") is not None and t >= self.sc["open_temp_at"])
        temp_v = 0.0 if broken_temp else min(self.full, 0.5 + 0.015 * self.temp_c)

        i_dut = _step_profile(self.sc["dut_load_a"], t) if (eff_dut and load) else (0.2 if eff_dut else 0.0)
        v_dut = float(self.sc.get("dut_v", 12.0)) if eff_dut else 0.0
        self.log.append((t, self.temp_c, i_dut, heater, dut, load, cool, alarm, bool(safe_ok)))
        return {
            "analog": {
                "temp_v": temp_v,
                "i_dut": min(self.full, i_dut),
                "v_dut": min(self.full, 0.25 * v_dut),
            },
            "digital": {
                "safe_ok": safe_ok,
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

    if mode == "reflow_bringup":
        if "PONG" not in uart:
            fails.append("firmware did not answer PING with PONG")
        if "ERR MODE" not in uart:
            fails.append("DUT command during REFLOW mode was not rejected with ERR MODE")
        if not ("MODE=REFLOW" in uart and "T=" in uart):
            fails.append("STATUS reply missing structured REFLOW telemetry")
        if not any_after(20.0, lambda r: 228.0 <= r[1] <= 248.0, 50.0):
            fails.append("reflow chamber did not reach lead-free 228-248 C peak")
        if not any_after(35.0, lambda r: r[6] and not r[3]):
            fails.append("post-soak forced cooling fan never took over with heater OFF")
        if any_after(0.0, lambda r: r[4] or r[5]):
            fails.append("DUT rail or electronic load energized during REFLOW mode (mutex broken)")
        if any_after(2.0, lambda r: r[7]):
            fails.append("false alarm raised during healthy reflow run")
    elif mode == "test_pass":
        if "ERR MODE" not in uart:
            fails.append("REFLOW START during TEST mode was not rejected with ERR MODE")
        if "RESULT PASS" not in uart:
            fails.append("automated GRADE did not return RESULT PASS on healthy 12 V / 1.6 A DUT")
        if any_after(0.0, lambda r: r[3]):
            fails.append("220 VAC reflow heater energized during TEST mode (mutex broken)")
        if any_after(2.0, lambda r: r[7]):
            fails.append("false alarm raised during healthy DUT pass grading")
    elif mode == "dut_oc":
        if not any_after(12.0, lambda r: r[4] and r[5], 29.0):
            fails.append("DUT or electronic load did not run before overcurrent step")
        if any_after(31.5, lambda r: r[4] or r[5]):
            fails.append("DUT or load stayed ON > 1.5 s after 3.2 A overcurrent")
        if not any_after(31.5, lambda r: r[7]):
            fails.append("alarm did not latch on DUT overcurrent")
    elif mode == "broken_tc":
        if any_after(27.0, lambda r: r[3] or r[4] or r[5]):
            fails.append("heater stayed ON > 2.0 s after thermocouple wire broke (0 V)")
        if any_after(27.0, lambda r: not r[6], 42.0):
            fails.append("cooling blower did not stay forced ON on broken thermocouple fault")
        if not any_after(27.0, lambda r: r[7], 42.0):
            fails.append("alarm did not latch on broken thermocouple fault")
        if "ERR CANNOT_RESET" not in uart:
            fails.append("RESET while thermocouple was open was not rejected with ERR CANNOT_RESET")
        if "OK RESET" not in uart:
            fails.append("RESET after thermocouple recovered below 80 C did not return OK RESET")
        if any(r[1] >= 61.0 and not r[6] for r in log if r[0] >= 47.2):
            fails.append("cooling blower turned OFF after hot RESET while chamber was still >= 61 C")
    elif mode == "watchdog":
        if not any_after(12.0, lambda r: r[4] and r[5], 25.0):
            fails.append("DUT test rail was not active while host pings were healthy")
        if any_after(40.5, lambda r: r[3] or r[4] or r[5]):
            fails.append("heater, DUT or load did not shed within 15.5 s after host watchdog expired")
        if any_after(40.5, lambda r: not r[6]):
            fails.append("cooling fan did not stay forced ON on watchdog expiry")
        if not any_after(40.5, lambda r: r[7]):
            fails.append("alarm did not latch on host watchdog expiry")
    elif mode == "estop":
        if any_after(25.6, lambda r: r[3] or r[4] or r[5], 45.0):
            fails.append("outputs stayed ON > 0.6 s after safe_ok dropped")
        if any_after(46.0, lambda r: r[3] or r[4] or r[5]):
            fails.append("outputs auto-restarted after E-stop release without explicit RESET")
        if not any_after(26.0, lambda r: r[7]):
            fails.append("alarm did not latch on safe_ok E-stop trip")
    elif mode == "eeprom":
        if any_after(36.0, lambda r: r[3] or r[4] or r[5], 43.0):
            fails.append("bench auto-energized outputs right after power cut at 35 s")
        if not any_after(49.5, lambda r: r[4] and r[5], 54.5):
            fails.append("DUT failed to re-enable when explicitly commanded after reboot")
        if any_after(56.5, lambda r: r[4] or r[5]):
            fails.append("DUT failed to trip at 1.9 A after reboot (EEPROM 1.5 A limit lost)")

    max_t = max((r[1] for r in log), default=0.0)
    peak_i = max((r[2] for r in log), default=0.0)
    return fails, {"max_temp_c": round(max_t, 1), "peak_dut_a": round(peak_i, 2)}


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
        heater, dut, load = _pin(fqbn, c["heater"]), _pin(fqbn, c["dut"]), _pin(fqbn, c["load"])
        cool, alarm, safe_ok = _pin(fqbn, c["cool"]), _pin(fqbn, c["alarm"]), _pin(fqbn, c["safe_ok"])
        temp_pin = str(c["temp_in"]).upper()
        cur_pin = str(c["dut_current_in"]).upper()
        volt_pin = str(c["dut_voltage_in"]).upper()
    except (KeyError, TypeError):
        failures.append("controller: provide heater, dut, load, cool, alarm, safe_ok, temp_in, dut_current_in, dut_voltage_in")
        return

    digital = [heater, dut, load, cool, alarm, safe_ok]
    if None in digital or len(set(digital)) != len(digital):
        failures.append("controller: pins must map to 6 distinct valid Mega pins")
        return
    if any(not re.fullmatch(r"A\d{1,2}", p) for p in [temp_pin, cur_pin, volt_pin]):
        failures.append("controller: analog inputs must map to pins A0..A15")
        return

    sketch = design_dir / str(c.get("sketch", ""))
    if not sketch.is_file():
        failures.append(f"controller.sketch {c.get('sketch')} not found in design/")
        return

    def one(sc: dict):
        plant = TestBenchPlant(sc, known["analog_full_scale_v"])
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
                    "heater": heater,
                    "dut": dut,
                    "load": load,
                    "cool": cool,
                    "alarm": alarm,
                },
                "analog": {
                    "temp_v": temp_pin,
                    "i_dut": cur_pin,
                    "v_dut": volt_pin,
                },
                "digital": {
                    "safe_ok": safe_ok,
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
    peak_12v = max((r[2] for _, plant, sim in results if sim.get("ok") for r in plant.log), default=0.0)
    for entry in wc.values():
        if entry["kind"] == "psu" and entry["params"].get("v_out") == 12.0 and "i_out_a" in entry["params"]:
            i_out = entry["params"]["i_out_a"]
            if peak_12v > i_out:
                failures.append(
                    f"program: peak simulated 12 V load {peak_12v:.2f} A exceeds salvaged {entry['donor']} worst-case {i_out:g} A"
                )


def _pwl(*pairs: tuple[float, float]) -> str:
    out, last = ["0", str(pairs[0][1])], pairs[0][1]
    for t, lvl in pairs[1:]:
        out += [f"{t}", f"{last}", f"{t + 0.001}", f"{lvl}"]
        last = lvl
    return " ".join(out)


def bench(
    q_heat: float = 1,
    q_dut: float = 1,
    q_cool: float = 1,
    host_ok_seq: float | list[tuple[float, float]] = 1,
    door_ok_seq: float | list[tuple[float, float]] = 1,
    estop_win: tuple[float, float] | None = None,
    temp_v: float | list[tuple[float, float]] = 0.65,
    short_dut_at: float | None = None,
    heat_load_ohm: float = 40.0,
    cool_load_ohm: float = 30.0,
) -> list[str]:
    lines = [
        "Vac l n SIN(0 311 60)",
        "Rn_gnd n 0 1meg",
        "Rpe pe 0 1m",
        "Rv0 v0 0 1m",
        "XPSU_CTL l n p12c v0 PSU_12V_5A",
        "XPSU_B2 l n p12_in v0 PSU_12V_30A",
        "Rp12c p12c v0 120",
        "Rp12in p12_in v0 1k",
        "Rsafe safe_ok v0 10k",
        "XHOST p12c host_ok host_c WORLD_CONTACT",
        f"Vhost host_c 0 PWL({_pwl(*host_ok_seq)})" if isinstance(host_ok_seq, list) else f"Vhost host_c 0 {host_ok_seq}",
        "Rhostpd host_ok v0 10k",
        "XDOOR p12c door_ok door_c WORLD_CONTACT",
        f"Vdoor door_c 0 PWL({_pwl(*door_ok_seq)})" if isinstance(door_ok_seq, list) else f"Vdoor door_c 0 {door_ok_seq}",
        "Rdoorpd door_ok v0 10k",
    ]
    for name, q in (("heat", q_heat), ("dut", q_dut), ("cool", q_cool)):
        lines += [
            f"XQ_{name} p12c q_{name} q_{name}c WORLD_CONTACT",
            f"Vq_{name}c q_{name}c 0 {1 if q else 0}",
            f"Rqpd_{name} q_{name} v0 10k",
        ]
    lines += [
        "Vrst rst_p 0 PULSE(0 1 0.08 1m 1m 0.12 10)",
        f"Vestop estop_p 0 PWL({_pwl((0, 0), (estop_win[0], 1), (estop_win[1], 0))})" if estop_win else "Vestop estop_p 0 0",
        f"Vtemp temp_c 0 PWL({_pwl(*temp_v)})" if isinstance(temp_v, list) else f"Vtemp temp_c 0 {temp_v}",
        "Vheatm heat_l heat_m 0",
        f"Rheatload heat_m heat_n {heat_load_ohm:g}",   # default 220 Vrms / 40 ohm = 5.5 A rms (< 10 A relay)
        "Vdutm dut_p dut_m 0",
        "Rdutload dut_m dut_n 7.5",    # 12 V / 7.5 ohm = 1.6 A
        "Vcoolm cool_p cool_m 0",
        f"Rcoolload cool_m cool_n {cool_load_ohm:g}",   # default 12 V / 30 ohm = 0.4 A (total 12V = 2.0 A <= 3.0 A dock limit)
    ]
    if short_dut_at is not None:
        lines += ["XSH dut_p sh_m sh_c WORLD_CONTACT", "Rsh sh_m dut_n 0.08", f"Vshc sh_c 0 PWL({_pwl((0, 0), (short_dut_at, 1))})"]
    return lines + [f"XDUT {PORTS} TESTBENCH"] + WORLD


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


def circuit_scenarios(heat_load_ohm: float = 40.0, cool_load_ohm: float = 30.0) -> list[dict]:
    return [
        {
            "name": "healthy dock reset and reflow + DUT + cooling buses energized",
            "tran": {"step": "0.5m", "stop": 0.55},
            "bench": bench(1, 1, 1, temp_v=0.65, heat_load_ohm=heat_load_ohm, cool_load_ohm=cool_load_ohm),
            "expect": [
                {"vector": "v(p12c,v0)", "from_s": 0.3, "to_s": 0.5, "above": 10.5, "why": "12 V control holds"},
                {"vector": "v(safe_ok,v0)", "from_s": 0.3, "to_s": 0.5, "above": 9.0, "why": "safety chain latched closed"},
                {"vector": "v(heat_l,heat_n)", "from_s": 0.35, "to_s": 0.5, "peak_above": 280.0, "why": "220 VAC reflow heater bus live"},
                {"vector": "v(dut_p,dut_n)", "from_s": 0.35, "to_s": 0.5, "above": 10.5, "why": "12 V DUT rail on"},
                {"vector": "v(cool_p,cool_n)", "from_s": 0.35, "to_s": 0.5, "above": 10.5, "why": "12 V cooling blower rail on"},
            ],
            "rated": True,
        },
        {
            "name": "upstream Station 1 safe_ok loss drops mains and DUT while control survives",
            "tran": {"step": "0.5m", "stop": 1.15},
            "bench": bench(1, 1, 1, host_ok_seq=[(0.0, 1), (0.45, 0), (0.75, 1)]),
            "expect": [
                {"vector": "v(safe_ok,v0)", "from_s": 0.55, "to_s": 0.70, "below": 2.0, "why": "upstream safe_ok drops chain"},
                {"vector": "i(vheatm)", "from_s": 0.55, "to_s": 0.70, "abs_below": 0.1, "why": "220 VAC reflow heater cut"},
                {"vector": "i(vdutm)", "from_s": 0.55, "to_s": 0.70, "abs_below": 0.1, "why": "DUT rail cut"},
                {"vector": "v(p12c,v0)", "from_s": 0.55, "to_s": 1.10, "above": 10.5, "why": "12 V control stays alive"},
                {"vector": "i(vheatm)", "from_s": 0.90, "to_s": 1.10, "abs_below": 0.1, "why": "stays latched off after upstream recovery"},
            ],
            "rated": False,
        },
        {
            "name": "oven door open mid-cycle drops mains heater and latches off until reset",
            "tran": {"step": "0.5m", "stop": 1.15},
            "bench": bench(1, 1, 1, door_ok_seq=[(0.0, 1), (0.45, 0), (0.75, 1)]),
            "expect": [
                {"vector": "v(safe_ok,v0)", "from_s": 0.55, "to_s": 0.70, "below": 2.0, "why": "door switch opens chain"},
                {"vector": "i(vheatm)", "from_s": 0.55, "to_s": 0.70, "abs_below": 0.1, "why": "heater cut on door open"},
                {"vector": "i(vheatm)", "from_s": 0.90, "to_s": 1.10, "abs_below": 0.1, "why": "stays latched off after door closes"},
            ],
            "rated": False,
        },
        {
            "name": "local E-stop press cuts mains and 12 V rails and stays latched off",
            "tran": {"step": "0.5m", "stop": 1.15},
            "bench": bench(1, 1, 1, estop_win=(0.45, 0.70)),
            "expect": [
                {"vector": "v(safe_ok,v0)", "from_s": 0.55, "to_s": 0.65, "below": 2.0, "why": "local E-stop drops chain"},
                {"vector": "i(vheatm)", "from_s": 0.55, "to_s": 0.65, "abs_below": 0.1, "why": "heater cut on E-stop"},
                {"vector": "i(vdutm)", "from_s": 0.90, "to_s": 1.10, "abs_below": 0.1, "why": "DUT stays latched off after release"},
            ],
            "rated": False,
        },
        {
            "name": "85 C thermal switch trips contactor independently of firmware",
            "tran": {"step": "0.5m", "stop": 1.15},
            "bench": bench(1, 1, 1, temp_v=[(0.0, 0.65), (0.45, 0.90), (0.75, 0.65)]),
            "expect": [
                {"vector": "v(safe_ok,v0)", "from_s": 0.55, "to_s": 0.70, "below": 2.0, "why": "85 C switch opens chain"},
                {"vector": "i(vheatm)", "from_s": 0.55, "to_s": 0.70, "abs_below": 0.1, "why": "heater cut at 90 C"},
                {"vector": "i(vheatm)", "from_s": 0.90, "to_s": 1.10, "abs_below": 0.1, "why": "stays latched off after cooldown"},
            ],
            "rated": False,
        },
        {
            "name": "shorted DUT blows 3 A fuse without sagging 12 V cooling or control rails",
            "tran": {"step": "0.1m", "stop": 0.95},
            "bench": bench(1, 1, 1, short_dut_at=0.45),
            "expect": [
                {"vector": "v(dut_p,dut_n)", "from_s": 0.75, "to_s": 0.90, "below": 1.0, "why": "DUT fault isolated"},
                {"vector": "v(cool_p,cool_n)", "from_s": 0.75, "to_s": 0.90, "above": 10.5, "why": "12 V cooling rail recovers once fuse clears"},
                {"vector": "v(p12c,v0)", "from_s": 0.65, "to_s": 0.90, "above": 10.5, "why": "12 V control rail survives short"},
            ],
            "rated": False,
        },
    ]


def circuit(design_dir: Path, failures: list[str], report: dict) -> None:
    cir = design_dir / "electrical" / "testbench.cir"
    if not cir.is_file():
        failures.append("missing electrical/testbench.cir")
        return
    netlist = cir.read_text(encoding="utf-8")
    lint = ca.lint_design(netlist)
    if lint:
        failures += [f"panel: {p}" for p in lint]
        return
    m = re.search(r"^\.subckt\s+TESTBENCH\s+(.*)$", netlist, re.M | re.I)
    if not m or m.group(1).split() != PORTS.split():
        failures.append(f"panel: missing or mismatched .subckt TESTBENCH ports ({PORTS})")
        return

    bom = _load_bom(design_dir)
    wc = salvage_spec.worst_case_params(bom, catalogue())
    heat_load_ohm = 40.0
    cool_load_ohm = 30.0
    fan_total_i = 0.0
    for e in wc.values():
        p = e["params"]
        if e["kind"] == "heater" and "r_cold_ohm" in p:
            heat_load_ohm = max(0.5, float(p["r_cold_ohm"]))
        elif e["kind"] in ("fan", "blower"):
            if "v_nom" in p and p["v_nom"] != 12.0:
                failures.append(
                    f"panel: salvaged fan {e['donor']}/{e['provides']} worst-case {p['v_nom']:g} V incompatible with 12 V cooling bus"
                )
            if "i_draw_a" in p:
                fan_total_i += e["qty"] * p["i_draw_a"]
    if fan_total_i > 0:
        cool_load_ohm = max(0.5, 12.0 / fan_total_i)

    rules = rating_rules(netlist)
    for e in wc.values():
        if e["kind"] == "psu" and e["params"].get("v_out") == 12.0 and "i_out_a" in e["params"]:
            rules.append({
                "match": r"\.xpsu_b2\.vsout\)",
                "max_rms": e["params"]["i_out_a"],
                "rms_over_s": 0.1,
                "from_s": 0.35,
                "what": f"xpsu_b2 salvaged {e['donor']} worst-case {e['params']['i_out_a']:g} A",
            })

    report["panel"] = {}
    for sc in circuit_scenarios(heat_load_ohm=heat_load_ohm, cool_load_ohm=cool_load_ohm):
        out = ca.run(cir, [sc], rules=rules if sc["rated"] else [])
        failures += [f"panel: {p}" for p in out["problems"]]
        report["panel"][sc["name"]] = "pass" if out["ok"] else "FAIL"


def check_salvage_and_kit(mj: dict, design_dir: Path, failures: list[str], report: dict) -> None:
    bom = mj.get("bom") or []
    cir = design_dir / "electrical" / "testbench.cir"
    if cir.is_file():
        failures += [f"parts list: {p}" for p in ca.bom_covers_netlist(cir.read_text(encoding="utf-8"), bom)]

    dock = mj.get("dock") or {}
    if (
        dock.get("upstream_station") != "seed-homelab"
        or dock.get("upstream_bay") != 2
        or float(dock.get("supply_v") or 0) != 12.0
        or float(dock.get("max_current_a") or 0) > 3.0
        or dock.get("interlock_signal") != "safe_ok"
    ):
        failures.append("dock contract missing or incompatible with seed-homelab Bay 2 (12 V, <= 3 A, safe_ok)")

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


def _trace_lanes(sc: dict, plant: TestBenchPlant, fails: list[str]) -> dict:
    rows = trace.sample(plant.log, DT, every_s=1.0)
    specs = [
        trace.analog("temp_c", "Chamber temp", "°C", lambda r: r[1], limit=265.0),
        trace.analog("i_dut", "DUT current", "A", lambda r: r[2], limit=2.2),
        trace.digital("heater", "Oven Heater", lambda r: r[3]),
        trace.digital("dut", "DUT Power", lambda r: r[4]),
        trace.digital("load", "E-Load", lambda r: r[5]),
        trace.digital("cool", "Cooling Fan", lambda r: r[6]),
        trace.digital("safe_ok", "Safety Chain OK", lambda r: r[8]),
        trace.digital("alarm", "Alarm", lambda r: r[7]),
    ]
    events = [(ts, cmd) for ts, cmd in sc.get("script", [])]
    if sc.get("estop_window"):
        events += [(sc["estop_window"][0], "Safety loop opened"), (sc["estop_window"][1], "Safety loop closed")]
    if sc.get("open_temp_at") is not None:
        events += [(sc["open_temp_at"], "Thermocouple breaks")]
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
            "electronics-test-bench",
            TRACES,
            suite=__file__,
            note="Coupled 235 C lead-free reflow ramp, REFLOW/TEST mutex, DUT overcurrent grading, watchdog shed, safety latch, and EEPROM persistence across 7 scenarios.",
        )
    print(json.dumps(result, ensure_ascii=False, indent=1))
    sys.exit(0 if result["ok"] else 1)
