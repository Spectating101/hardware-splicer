"""Acceptance suite for the alkaline hydrogen generator's control logic and panel (Tasker, 17 April 2026, NT$100,000).

    PYTHONPATH=src python projects/make-it-work/hydrogen-control/acceptance.py <design_dir>

The controller program runs in a simulated ATmega2560 (firmware_sim, simavr) in closed loop with a simulated
electrolyser (firmware_sim's plant link, every 20 ms): a 12-cell alkaline stack on a rectifier that follows the PWM
current set point, cell voltage and heat from current and temperature, gas made by Faraday's law, the electrolyte's
heat balance with a cooling valve, two separators whose pressures follow the gas made and let out through their
valves, the level and KOH concentration following the water consumed and added, and a hydrogen detector. The thermal
mass and inventories are scaled down about 40 times so a run takes minutes. HS judges what happened to the process:
ramp rates, cold-stack current, temperature, pressure and the hydrogen-oxygen difference, depressurisation rate,
level, concentration, make-up pump on-time, hydrogen delivered, shutdowns and alarms. The panel circuit runs in
ngspice (circuit_acceptance) on 220 V three-phase: the rectifier and pump feeds and the hardwired safety chain.
Prints JSON {"ok", "failures", "report"}; exit 0 only when ok.
"""
from __future__ import annotations

import json
import math
import re
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from hardware_splicer import circuit_acceptance as ca
from hardware_splicer import firmware_sim

LABOUR_RATE_NTD = 600
LABOUR_HOURS = 60
BUDGET_NTD = 100_000
FQBN = "arduino:avr:mega"
N_CELLS, I_MAX, F = 12, 200.0, 96485.0
C_TH, LOSS_W_K, COOL_W_K, T_AMB, T_COOL = 4000.0, 4.0, 60.0, 25.0, 20.0
V_H2, V_O2 = 1.8e-3, 0.85e-3              # separator gas volumes, m3 (the oxygen side runs slightly ahead)
P_DOWN = 4.0                               # customer's line, bar
C_OUT, C_H2V, C_O2V = 0.01244, 0.012, 0.0075     # valve coefficients, mol/s per sqrt(bar): a vent wide open
                                                 # depressurises faster than 0.5 bar/s, so it must be throttled
P_RELIEF = 10.0
KOH_KG, WATER_KG, LEVEL_KG = 0.1097, 0.25, 0.001   # 1% of level = 1 g of water
PUMP_G_S = 1.0
H2O_PER_MOL_H2 = 0.018                     # kg
DT = 0.02
RAMP_A_S = 0.02 * I_MAX * 1.1
COLD_C, COLD_A = 50.0, I_MAX / 2 + 2
T_MAX, T_LO, T_HI = 85.0, 55.0, 80.0
P_SET, P_TOL, DP_MAX, DEPRESS = 8.0, 0.5, 0.3, 0.5
LEVEL_LL, LEVEL_LO, LEVEL_HI = 25.0, 40.0, 80.0
CONC_LO, CONC_HI = 28.0, 33.0
PUMP_MAX_S = 60.0
DELIVER_SHARE = 0.9
ALARM_S = 2.0
HOLD_BY_S = 200.0                          # the hydrogen side must be held at 8 bar by then, whether or not it got there
KIT = ("wiring.md", "panel_layout.svg", "params.md", "sequence.md", "test_procedure.md")
OUTPUTS = ("rectifier_enable", "current_setpoint", "cooling_valve", "h2_outlet", "h2_vent", "o2_vent", "makeup_pump",
           "alarm")
ANALOG = ("temperature", "h2_pressure", "o2_pressure", "level", "concentration", "h2_detector")
RANGES = {"temperature": (0, 100), "h2_pressure": (0, 16), "o2_pressure": (0, 16), "level": (0, 100),
          "concentration": (20, 40), "h2_detector": (0, 100)}
PORTS = "l1 l2 l3 pe p24 v0 en_rect en_pump estop_a estop_b h2ok_a h2ok_b ot_temp r1 r2 r3 p1 p2 p3"
VPH = 179.6
CONTINUOUS_SHARE = 0.8
WORLD = [".subckt WORLD_CONTACT a b ctl", "S1 a b ctl 0 HS_SW_LOGIC", ".ends"]

START = [[1.0, "SET LOAD 100"], [2.0, "START"]]
SCENARIOS = [
    {"name": "start at full load, run, stop", "seconds": 450.0, "script": START + [[330.0, "STOP"]],
     "steady": [(250.0, 330.0, 100)], "stop_at": 330.0},
    {"name": "load changes 100, 30, 80%", "seconds": 420.0,
     "script": START + [[260.0, "SET LOAD 30"], [340.0, "SET LOAD 80"]],
     "steady": [(230.0, 260.0, 100), (310.0, 340.0, 30), (390.0, 420.0, 80)]},
    {"name": "the cooling water fails", "seconds": 420.0, "script": START, "cooling_fails": 260.0},
    {"name": "hydrogen leaks into the enclosure", "seconds": 380.0, "script": START, "leak_at": 260.0},
    {"name": "the make-up water stops coming", "seconds": 450.0, "script": START, "water_fails": 230.0},
]


class Electrolyser:
    def __init__(self, sc: dict):
        self.sc = sc
        self.t, self.i, self.temp, self.ph2, self.po2 = 0.0, 0.0, T_AMB, 0.0, 0.0
        self.water = WATER_KG
        self.lel = 0.0
        self.delivered = 0.0
        self.relief = False
        self.log: list[tuple] = []

    @property
    def level(self) -> float:
        return 50.0 + (self.water - WATER_KG) / LEVEL_KG

    @property
    def conc(self) -> float:
        return 100.0 * KOH_KG / (KOH_KG + self.water)

    def _volts(self, q: str, value: float) -> float:
        lo, hi = RANGES[q]
        return 1.0 + 4.0 * min(max((value - lo) / (hi - lo), 0.0), 1.0)

    def step(self, t: float, o: dict) -> dict:
        dt, self.t = max(0.0, t - self.t), t
        sc = self.sc
        en = o.get("rectifier_enable", 0) > 0.5
        target = I_MAX * min(max(o.get("current_setpoint", 0.0), 0.0), 1.0) if en else 0.0
        sub = 4
        h = dt / sub
        for _ in range(sub):
            self.i += (target - self.i) * min(1.0, h / (0.2 if en else 0.05))
            i = max(self.i, 0.0)
            u = 1.75 + 0.0018 * i * (1 + 0.02 * (70 - self.temp))
            heat = N_CELLS * (u - 1.48) * i
            cooling = 0.0
            if not (sc.get("cooling_fails") is not None and t >= sc["cooling_fails"]):
                cooling = COOL_W_K * max(self.temp - T_COOL, 0.0) * min(max(o.get("cooling_valve", 0.0), 0.0), 1.0)
            self.temp += h * (heat - LOSS_W_K * (self.temp - T_AMB) - cooling) / C_TH
            n_h2 = N_CELLS * i / (2 * F)
            rt = 8.314 * (self.temp + 273.15)
            out = C_OUT * min(max(o.get("h2_outlet", 0.0), 0.0), 1.0) * math.sqrt(max(self.ph2 - P_DOWN, 0.0))
            vent = C_H2V * min(max(o.get("h2_vent", 0.0), 0.0), 1.0) * math.sqrt(max(self.ph2, 0.0))
            o2v = C_O2V * min(max(o.get("o2_vent", 0.0), 0.0), 1.0) * math.sqrt(max(self.po2, 0.0))
            relief_h = 0.05 * math.sqrt(self.ph2 - P_RELIEF) if self.ph2 > P_RELIEF else 0.0
            relief_o = 0.05 * math.sqrt(self.po2 - P_RELIEF) if self.po2 > P_RELIEF else 0.0
            self.relief = self.relief or relief_h > 0 or relief_o > 0
            self.ph2 = max(0.0, self.ph2 + h * (n_h2 - out - vent - relief_h) * rt / V_H2 / 1e5)
            self.po2 = max(0.0, self.po2 + h * (n_h2 / 2 - o2v - relief_o) * rt / V_O2 / 1e5)
            self.delivered += h * out
            self.water -= h * n_h2 * H2O_PER_MOL_H2
            if not (sc.get("water_fails") is not None and t >= sc["water_fails"]):
                self.water += h * PUMP_G_S / 1000 * min(max(o.get("makeup_pump", 0.0), 0.0), 1.0)
        if sc.get("leak_at") is not None and t >= sc["leak_at"]:
            self.lel = min(40.0, 8.0 * (t - sc["leak_at"])) * min(1.0, self.ph2 / 2 + 0.2)
        self.log.append((t, self.i, self.temp, self.ph2, self.po2, self.level, self.conc, self.lel, self.delivered,
                         en, o.get("makeup_pump", 0) > 0.5, o.get("alarm", 0) > 0.5))
        analog = {"temperature": self._volts("temperature", self.temp), "h2_pressure": self._volts("h2_pressure", self.ph2),
                  "o2_pressure": self._volts("o2_pressure", self.po2), "level": self._volts("level", self.level),
                  "concentration": self._volts("concentration", self.conc), "h2_detector": self._volts("h2_detector", self.lel)}
        return {"analog": analog, "digital": {"low_low_level": int(self.level > LEVEL_LL)}}


def judge(sc: dict, log: list[tuple], uart: str) -> tuple[list[str], dict]:
    fails: list[str] = []
    for ts, line in sc["script"]:
        want = {"START": "STARTING", "STOP": "STOPPING"}.get(line)
        if want is None:
            m = re.match(r"SET LOAD (\d+)", line)
            want = f"LOAD {m.group(1)}" if m else None
        if want and want not in uart:
            fails.append(f"'{line}' at {ts:g} s was not answered '{want}'")
    T = {k: i for i, k in enumerate(("t", "i", "temp", "ph2", "po2", "level", "conc", "lel", "deliv", "en", "pump", "alarm"))}
    leak_t = next((r[0] for r in log if r[T["lel"]] >= 25.0), None)
    emergency_t = None
    if leak_t is not None:
        emergency_t = leak_t
    stop_t = sc.get("stop_at")
    end_t = min([x for x in (stop_t, emergency_t) if x is not None], default=None)
    # sample once a second for rates
    per_s = [r for k, r in enumerate(log) if k % int(round(1 / DT)) == 0]
    flagged: set[str] = set()

    def flag(key: str, text: str) -> None:
        if key not in flagged:
            flagged.add(key)
            fails.append(text)

    for a, b in zip(per_s, per_s[1:]):
        t = b[0]
        di = b[T["i"]] - a[T["i"]]
        dis = [x for x in (emergency_t,) if x is not None and x <= t <= x + 1.5]
        if abs(di) > RAMP_A_S and not dis and not (di < 0 and not b[T["en"]] and sc.get("cooling_fails") is not None):
            flag("ramp", f"t={t:.0f}s: the stack current changed {di:+.1f} A in a second (at most {0.02 * I_MAX:g} A/s, "
                         f"2% of full current)")
        for side, key in (("hydrogen", "ph2"), ("oxygen", "po2")):
            if b[T[key]] - a[T[key]] < -DEPRESS * 1.05:
                flag(f"dep{key}", f"t={t:.0f}s: the {side} side depressurised {a[T[key]] - b[T[key]]:.2f} bar in a "
                                  f"second (at most {DEPRESS:g} bar/s)")
    warm_t = next((r[0] for r in log if r[T["temp"]] >= 60.0 and r[T["i"]] > 0.5 * I_MAX), None)
    press_t = next((r[0] for r in log if r[T["ph2"]] >= P_SET - P_TOL), None)
    hold_from = min(press_t + 10 if press_t is not None else HOLD_BY_S, HOLD_BY_S)
    fault_t = min([x for x in (sc.get("cooling_fails"), sc.get("water_fails"), leak_t) if x is not None], default=None)
    normal_end = min([x for x in (end_t, fault_t) if x is not None], default=sc["seconds"])
    for r in log:
        t, i, temp, ph2, po2, level, conc = r[0], r[1], r[2], r[3], r[4], r[5], r[6]
        if i > COLD_A and temp < COLD_C:
            flag("cold", f"t={t:.0f}s: {i:.0f} A at {temp:.1f} °C: no more than half current below {COLD_C:g} °C")
        if temp >= T_MAX:
            flag("hot", f"t={t:.0f}s: the stack reached {temp:.1f} °C (never {T_MAX:g} °C)")
        if warm_t is not None and warm_t + 20 <= t < normal_end and not T_LO <= temp <= T_HI:
            flag("band", f"t={t:.0f}s: the stack is at {temp:.1f} °C while running warm (55 to 80 °C)")
        if ph2 > P_RELIEF or po2 > P_RELIEF:
            flag("relief", f"t={t:.0f}s: a separator reached {max(ph2, po2):.2f} bar: the relief valve lifts at "
                           f"{P_RELIEF:g} bar")
        if hold_from <= t < normal_end and abs(ph2 - P_SET) > P_TOL:
            flag("hold", f"t={t:.0f}s: the hydrogen side is at {ph2:.2f} bar while delivering (8 ± 0.5 bar)")
        if abs(ph2 - po2) > DP_MAX:
            flag("dp", f"t={t:.0f}s: hydrogen {ph2:.2f} bar, oxygen {po2:.2f} bar: {abs(ph2 - po2):.2f} bar apart "
                       f"(at most {DP_MAX:g}: gas crosses the diaphragm)")
        if level <= LEVEL_LL:
            flag("ll", f"t={t:.0f}s: the level fell to {level:.1f}%, the low-low switch")
        if t < normal_end and not LEVEL_LO <= level <= LEVEL_HI:
            flag("level", f"t={t:.0f}s: the level is {level:.1f}% in normal running (40 to 80%)")
        if t < normal_end and not CONC_LO <= conc <= CONC_HI:
            flag("conc", f"t={t:.0f}s: the concentration is {conc:.1f} wt% in normal running (28 to 33)")
    on_since = None
    for r in log:
        if r[T["pump"]]:
            on_since = r[0] if on_since is None else on_since
            if r[0] - on_since > PUMP_MAX_S:
                flag("pump", f"t={r[0]:.0f}s: the make-up pump has run {PUMP_MAX_S:g} s at a stretch")
        else:
            on_since = None
    delivered_rep = []
    for t0, t1, load in sc.get("steady", []):
        a = next(r for r in log if r[0] >= t0)
        b = [r for r in log if r[0] <= t1][-1]
        made = (b[T["deliv"]] - a[T["deliv"]])
        want = N_CELLS * I_MAX * load / 100 / (2 * F) * (t1 - t0)
        delivered_rep.append(round(made / want, 2))
        if made < DELIVER_SHARE * want:
            fails.append(f"from {t0:.0f} to {t1:.0f} s at {load}% load only {made / want:.0%} of the hydrogen the set "
                         f"load makes was delivered (at least {DELIVER_SHARE:.0%})")
    last = log[-1]
    if end_t is not None or fault_t is not None:
        if last[T["en"]] or last[T["i"]] > 1.0 or last[T["ph2"]] > 0.5 or last[T["po2"]] > 0.5:
            fails.append(f"at the end ({last[0]:.0f} s) the rectifier is {'enabled' if last[T['en']] else 'off'} at "
                         f"{last[T['i']]:.1f} A, hydrogen {last[T['ph2']]:.2f} bar, oxygen {last[T['po2']]:.2f} bar: "
                         f"after a stop or an emergency it must end disabled, at zero current, both sides below 0.5 bar")
    if leak_t is not None:
        late = [r for r in log if leak_t + 1.0 <= r[0] and (r[T["en"]] or r[T["i"]] > 5)]
        if late:
            fails.append(f"hydrogen reached 25% LEL at {leak_t:.0f} s but the rectifier was still on at {late[0][0]:.1f} s "
                         f"(off within 1 s)")
    if fault_t is not None:
        need = leak_t + ALARM_S if leak_t is not None and fault_t == leak_t else None
        if need is not None and not all(r[T["alarm"]] for r in log if r[0] >= need):
            fails.append(f"the hydrogen leak at {leak_t:.0f} s did not light the alarm within {ALARM_S:g} s and keep it on")
        if not last[T["alarm"]]:
            fails.append("the fault in this scenario did not leave the alarm on at the end")
    first_fault = fault_t if fault_t is not None else sc["seconds"]
    false = next((r[0] for r in log if 1.0 < r[0] < first_fault and r[T["alarm"]]), None)
    if false is not None:
        fails.append(f"t={false:.0f}s: the alarm is on with no fault")
    rep = {"max_temp": round(max(r[2] for r in log), 1), "max_h2_bar": round(max(r[3] for r in log), 2),
           "max_dp_bar": round(max(abs(r[3] - r[4]) for r in log), 2),
           "level": [round(min(r[5] for r in log), 1), round(max(r[5] for r in log), 1)],
           "delivered_share": delivered_rep}
    return fails, rep


def firmware(mj: dict, design_dir: Path, failures: list[str], report: dict) -> None:
    c = mj.get("controller") or {}
    known = firmware_sim.controller(c.get("catalog_id", ""))
    if known is None or known["fqbn"] != FQBN:
        failures.append(f"controller.catalog_id {c.get('catalog_id')!r} must be an ATmega2560 controller in HS's catalogue "
                        f"(src/hardware_splicer/data/controllers.json): one of "
                        f"{sorted(k for k, v in firmware_sim.controllers().items() if v['fqbn'] == FQBN)}")
        return
    if c.get("fqbn") != FQBN:
        failures.append(f"controller.fqbn must be {FQBN}")
        return
    outs, ins = c.get("outputs") or {}, c.get("inputs") or {}
    missing = [k for k in OUTPUTS if k not in outs] + [k for k in ANALOG + ("low_low_level",) if k not in ins]
    if missing:
        failures.append(f"controller: missing {', '.join(missing)}")
        return
    opins = {k: firmware_sim.arduino_port(FQBN, outs[k]) for k in OUTPUTS}
    dpin = firmware_sim.arduino_port(FQBN, ins["low_low_level"])
    apins = {k: str(ins[k]).upper() for k in ANALOG}
    used = list(opins.values()) + [dpin] + [firmware_sim.arduino_port(FQBN, a) for a in apins.values()]
    if None in used or len(set(used)) != len(used) or not all(re.fullmatch(r"A\d{1,2}", a) for a in apins.values()):
        failures.append("controller: every output and input must be a distinct real Mega pin, the transmitters on A0..A15")
        return
    pwm_ok = {str(n) for n in list(range(2, 14)) + [44, 45, 46]}
    if str(outs["current_setpoint"]) not in pwm_ok:
        failures.append("controller.outputs.current_setpoint must be a PWM pin (2-13, 44-46)")
        return
    sketch = design_dir / str(c.get("sketch", ""))
    if not sketch.is_file():
        failures.append(f"controller.sketch {c.get('sketch')} not found in design/")
        return

    def one(sc: dict):
        plant = Electrolyser(sc)
        spec = {"sketch": str(sketch), "fqbn": FQBN, "seconds": sc["seconds"], "script": sc["script"], "pins": {},
                "plant": {"dt_s": DT, "model": plant, "outputs": opins, "analog": apins,
                          "analog_full_scale_v": known["analog_full_scale_v"],
                          "digital": {"low_low_level": dpin}}}
        return sc, plant, firmware_sim.simulate(spec, design_dir)

    report["program"] = {}
    with ThreadPoolExecutor(max_workers=len(SCENARIOS)) as pool:
        results = list(pool.map(one, SCENARIOS))
    for sc, plant, sim in results:
        if not sim.get("ok") or not plant.log:
            failures.append(f"program, {sc['name']}: did not run: {'; '.join(sim.get('problems', []))[:400]}")
            report["program"][sc["name"]] = "FAIL"
            continue
        fails, rep = judge(sc, plant.log, sim.get("uart", ""))
        failures += [f"program, {sc['name']}: {f}" for f in fails]
        report["program"][sc["name"]] = ("pass" if not fails else "FAIL") + f" {rep}"


def _rating(model: str) -> float | None:
    m = re.search(r"_(\d+)A(\d*)$", model.upper())
    return float(f"{m.group(1)}.{m.group(2) or 0}") if m else None


def _pwl(*pairs: tuple[float, float]) -> str:
    out, last = ["0", str(pairs[0][1])], pairs[0][1]
    for t, lvl in pairs[1:]:
        out += [f"{t}", f"{last}", f"{t + 0.001}", f"{lvl}"]
        last = lvl
    return " ".join(out)


R_RECT = (220 / math.sqrt(3)) / (5000 / (math.sqrt(3) * 220 * 0.95))
R_PUMP = (220 / math.sqrt(3)) / (400 / (math.sqrt(3) * 220 * 0.75 * 0.8))


def bench(estop: float | None = None, h2: float | None = None, hot: float | None = None) -> list[str]:
    lines = []
    for k, ph in ((1, 0), (2, -120), (3, 120)):
        lines += [f"Vl{k} l{k}s 0 SIN(0 {VPH} 60 0 0 {ph})", f"Rl{k} l{k}s l{k}f 0.05", f"Vfeed{k} l{k}f l{k} 0"]
    lines += ["Rpe pe 0 1m", "Rctl p24 v0 60", "Rv0 v0 0 1meg"]
    for name, node in (("ER", "en_rect"), ("EP", "en_pump")):
        lines += [f"X{name} p24 {node} {name}c WORLD_CONTACT", f"V{name}c {name}c 0 PWL({_pwl((0, 0), (0.2, 1))})"]
    es = _pwl((0, 1), (estop, 0)) if estop else "0 1"
    hk = _pwl((0, 1), (h2, 0)) if h2 else "0 1"
    lines += [f"XES estop_a estop_b ESc WORLD_CONTACT", f"VESc ESc 0 PWL({es})",
              f"XHK h2ok_a h2ok_b HKc WORLD_CONTACT", f"VHKc HKc 0 PWL({hk})"]
    # the stack warms to 82 °C (above the control band, below the 85 °C limit: the program acts there, not the
    # hardware switch), then in the over-temperature scenario reaches 90 °C
    hot_tail = f" {hot} 0.82 {hot + 0.001} 0.9" if hot else ""
    lines += [f"Vot ot_temp 0 PWL(0 0.6 0.1 0.82{hot_tail})"]
    for ph, n in zip("123", "123"):
        lines += [f"Vr{n} r{n} r{n}1 0", f"Rr{n} r{n}1 rstar {R_RECT:.3f}",
                  f"Vp{n} p{n} p{n}1 0", f"Rp{n} p{n}1 pstar {R_PUMP:.3f}"]
    lines += ["Rrstar rstar 0 1meg", "Rpstar pstar 0 1meg", f"XDUT {PORTS} PANEL"]
    return lines + WORLD


def circuit_scenarios() -> list[dict]:
    i_r, i_p = 5000 / (math.sqrt(3) * 220 * 0.95) * 1.414, 400 / (math.sqrt(3) * 220 * 0.75 * 0.8) * 1.414
    normal = [{"vector": f"i(vr{n})", "from_s": 0.6, "to_s": 1.0, "peak_above": 0.9 * i_r, "why": f"rectifier phase {n} fed"}
              for n in "123"]
    normal += [{"vector": f"i(vp{n})", "from_s": 0.6, "to_s": 1.0, "peak_above": 0.9 * i_p, "why": f"pump phase {n} fed"}
               for n in "123"]
    normal += [{"vector": "v(p24,v0)", "from_s": 0.3, "to_s": 1.0, "above": 21.6, "why": "24 V holds"}]

    def cut(why: str) -> list[dict]:
        return [{"vector": "i(vr1)", "from_s": 0.6, "to_s": 0.75, "peak_above": 0.9 * i_r, "why": "rectifier on before"},
                {"vector": "i(vr1)", "from_s": 0.9, "to_s": 1.2, "abs_below": 0.5, "why": why}]
    return [
        {"name": "controller enables rectifier and pump, stack at 82 °C", "tran": {"step": "0.1m", "stop": 1.0}, "bench": bench(),
         "expect": normal, "rated": True},
        {"name": "emergency stop pressed, stack at 82 °C", "tran": {"step": "0.1m", "stop": 1.2}, "bench": bench(estop=0.8),
         "expect": cut("the emergency stop cut the rectifier within 0.1 s"), "rated": False},
        {"name": "hydrogen detector alarm, stack at 82 °C", "tran": {"step": "0.1m", "stop": 1.2}, "bench": bench(h2=0.8),
         "expect": cut("the hydrogen alarm cut the rectifier within 0.1 s"), "rated": False},
        {"name": "stack over-temperature, 82 then 90 °C at 0.8 s", "tran": {"step": "0.1m", "stop": 1.2}, "bench": bench(hot=0.8),
         "expect": cut("the over-temperature switch cut the rectifier within 0.1 s"), "rated": False},
    ]


def rating_rules(netlist: str) -> list[dict]:
    rules = [{"match": rf"^i\(vfeed{k}\)$", "max_rms": CONTINUOUS_SHARE * 50, "rms_over_s": 0.3, "from_s": 0.6,
              "what": f"the 50 A feed, phase {k}"} for k in (1, 2, 3)]
    for line in netlist.splitlines():
        w = line.split()
        if not w or w[0][0].upper() != "X":
            continue
        model, x = w[-1].upper(), re.escape(w[0].lower())
        r = _rating(model)
        if r is None:
            continue
        share = CONTINUOUS_SHARE if model.startswith("BREAKER_") else 1.0
        if model.startswith(("BREAKER_", "MPCB_", "CONTACTOR_", "RLY_", "PSU_", "FUSE_")):
            rules.append({"match": rf"\.{x}\.vs\w*\)", "max_rms": share * r, "rms_over_s": 0.3, "from_s": 0.6,
                          "what": f"{w[0].lower()} ({model}) at most {share:.0%} of {r:g} A"})
    return rules


def circuit(design_dir: Path, failures: list[str], report: dict) -> None:
    cir = design_dir / "electrical" / "panel.cir"
    if not cir.is_file():
        failures.append("missing electrical/panel.cir")
        return
    netlist = cir.read_text(encoding="utf-8")
    lint = ca.lint_design(netlist)
    if lint:
        failures += [f"panel: {p}" for p in lint]
        return
    m = re.search(r"^\.subckt\s+PANEL\s+(.*)$", netlist, re.M | re.I)
    if not m:
        failures.append("panel: no .subckt PANEL")
        return
    if m.group(1).split() != PORTS.split():
        failures.append(f"panel: the PANEL ports must be exactly: {PORTS}")
        return
    rules = rating_rules(netlist)
    report["panel"] = {}
    for sc in circuit_scenarios():
        out = ca.run(cir, [sc], rules=rules if sc["rated"] else [])
        failures += [f"panel: {p}" for p in out["problems"]]
        report["panel"][sc["name"]] = "pass" if out["ok"] else "FAIL"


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
    bom = mj.get("bom") or []
    total = 0.0
    for i, line in enumerate(bom):
        try:
            total += float(line["qty"]) * float(line["unit_price_ntd"])
        except (KeyError, TypeError, ValueError):
            failures.append(f"bom line {i + 1} needs qty and unit_price_ntd")
        if not line.get("source"):
            failures.append(f"bom line {i + 1} ({line.get('part', '?')}) has no Taiwan source")
    quote = mj.get("quote") or {}
    q_total = float(quote.get("total_ntd") or 0)
    report.update(parts_ntd=round(total), quote_ntd=round(q_total))
    if not bom:
        failures.append("bom is empty")
    if q_total <= 0 or q_total > BUDGET_NTD:
        failures.append(f"quote.total_ntd is {q_total:.0f}; it must be above 0 and within NT${BUDGET_NTD:,} incl. tax")
    elif total > q_total:
        failures.append(f"parts NT${total:,.0f} exceed the quote NT${q_total:,.0f}")
    elif q_total - total < LABOUR_RATE_NTD * LABOUR_HOURS:
        failures.append(f"the quote leaves NT${q_total - total:,.0f} over the parts for labour; the control logic, panel "
                        f"building, integration and commissioning take at least {LABOUR_HOURS} h at "
                        f"NT${LABOUR_RATE_NTD}/h (NT${LABOUR_RATE_NTD * LABOUR_HOURS:,})")
    if not quote.get("warranty_months"):
        failures.append("quote.warranty_months is missing")
    if not quote.get("assumptions"):
        failures.append("quote.assumptions is missing (state the skid assumptions for the client)")
    for name in KIT:
        p = design_dir / name
        if not p.is_file() or p.stat().st_size < 400:
            failures.append(f"build kit: {name} is missing or nearly empty")
    return {"ok": not failures, "failures": failures, "report": report}


if __name__ == "__main__":
    result = run(Path(sys.argv[1]))
    print(json.dumps(result, ensure_ascii=False, indent=1))
    sys.exit(0 if result["ok"] else 1)
