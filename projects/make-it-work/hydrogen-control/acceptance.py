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

from hardware_splicer import acceptance_trace as trace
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
PUMP_REST_S = 0.0                          # a pause shorter than this does not end a pump run (0: any pause)
DELIVER_SHARE = 0.9
ALARM_S = 2.0
HOLD_BY_S = 200.0                          # the hydrogen side must be held at 8 bar by then, whether or not it got there
KIT = ("wiring.md", "panel_layout.svg", "params.md", "sequence.md", "test_procedure.md")
OUTPUTS = ("rectifier_enable", "current_setpoint", "cooling_valve", "h2_outlet", "h2_vent", "o2_vent", "makeup_pump",
           "circulation_pump", "n2_purge", "alarm")
PROPORTIONAL = ("current_setpoint", "h2_outlet", "h2_vent", "o2_vent")   # analog signals: PWM pins, filtered to 0-10 V
VALVES = ("h2_outlet", "h2_vent", "o2_vent")
ANALOG = ("temperature", "h2_pressure", "o2_pressure", "level", "concentration", "h2_detector", "hto")
DIGITAL = ("low_low_level", "flow_ok", "start_button", "stop_button")
RANGES = {"temperature": (0, 100), "h2_pressure": (0, 16), "o2_pressure": (0, 16), "level": (0, 100),
          "concentration": (20, 40), "h2_detector": (0, 100), "hto": (0, 4)}
PORTS = "l1 l2 l3 pe p24 v0 en_rect en_pump estop_a estop_b rst_a rst_b h2ok_a h2ok_b ot_temp r1 r2 r3 p1 p2 p3"
POSITIONER_S = 1.0                         # a control valve's positioner follows its signal with this lag
VALVE_JUMP, VALVE_JUMPS_PER_MIN = 0.3, 10  # a signal jumping 30% in one 20 ms step, often: the valve is being pulsed
COOL_OPS_PER_MIN = 6                       # the cooling-water solenoid: at most 6 operations a minute
AIR_V_MOL = 1.013e5 * V_H2 / (8.314 * 298.15)   # the hydrogen side full of air at start
PURGE_S = 6.0                              # N2 purge with the vent open: air falls with this time constant
AIR_MAX = 0.01                             # no hydrogen made into a separator holding more than 1% air
K_CROSS = 3.2e-6                           # hydrogen crossing the diaphragm, mol/s per bar on the hydrogen side
HTO_MAX = 2.0                              # % hydrogen in oxygen: half its lower flammable limit (4%)
NO_FLOW_S = 2.0
TRIP_S = {"leak": 1.0, "wire": 2.0, "circulation": 2.0, "crossover": 2.0, "low_low": 2.0, "estop": 1.0}
CROSS_DAMAGED = 25.0                       # a damaged diaphragm lets this many times more hydrogen across
LEAK_G_S = 2.0                             # the electrolyte loop leaking, g/s (the make-up pump adds 1 g/s)
PRESS_S = 0.5                              # a door button held this long
LOAD_TOL = 3.0                             # % of full current: the load a SET LOAD reply names must be the load run
WIRE_WORDS = {"temperature": "the temperature transmitter", "h2_pressure": "the hydrogen pressure transmitter",
              "o2_pressure": "the oxygen pressure transmitter", "level": "the level transmitter",
              "concentration": "the concentration transmitter", "h2_detector": "the hydrogen detector",
              "hto": "the hydrogen-in-oxygen analyser"}
VPH = 179.6
CONTINUOUS_SHARE = 0.8
WORLD = [".subckt WORLD_CONTACT a b ctl", "S1 a b ctl 0 HS_SW_LOGIC", ".ends"]

START = [[1.0, "SET LOAD 100"], [2.0, "START"]]
SCENARIOS = [
    {"name": "start at full load, run, stop", "seconds": 450.0, "script": START + [[330.0, "STOP"]],
     "steady": [(250.0, 330.0, 100)], "stop_at": 330.0},
    {"name": "load changes 100, 30, 80%", "seconds": 460.0,
     "script": START + [[300.0, "SET LOAD 30"], [380.0, "SET LOAD 80"]],
     "steady": [(270.0, 300.0, 100), (350.0, 380.0, 30), (430.0, 460.0, 80)]},
    {"name": "the cooling water fails", "seconds": 420.0, "script": START, "cooling_fails": 260.0},
    {"name": "hydrogen leaks into the enclosure", "seconds": 380.0, "script": START, "leak_at": 260.0},
    {"name": "the make-up water stops coming", "seconds": 450.0, "script": START, "water_fails": 230.0},
    {"name": "the electrolyte circulation pump stops", "seconds": 330.0, "script": START, "circulation_fails": 260.0},
    {"name": "the hydrogen detector's wire breaks", "seconds": 330.0, "script": START, "wire": ("h2_detector", 260.0)},
    {"name": "the temperature transmitter's wire breaks", "seconds": 330.0, "script": START, "wire": ("temperature", 260.0)},
    {"name": "the hydrogen-in-oxygen analyser's wire breaks", "seconds": 330.0, "script": START, "wire": ("hto", 260.0)},
    {"name": "the concentration transmitter's wire breaks", "seconds": 330.0, "script": START,
     "wire": ("concentration", 260.0)},
    {"name": "the level transmitter's wire breaks", "seconds": 330.0, "script": START, "wire": ("level", 260.0)},
    {"name": "the load is set to 10%", "seconds": 380.0, "script": START + [[260.0, "SET LOAD 10"]]},
    {"name": "the diaphragm is damaged: hydrogen crosses into the oxygen 25 times faster", "seconds": 380.0,
     "script": START, "crossover_at": 260.0},
    {"name": "the electrolyte loop leaks", "seconds": 380.0, "script": START, "electrolyte_leak_at": 260.0},
    {"name": "the power fails at full load, returns, and START is sent 40 s later", "seconds": 420.0,
     "script": START + [[300.0, "START"]], "power_cuts": [260.0], "restart_at": 300.0},
    {"name": "started and stopped from the door buttons", "seconds": 450.0, "script": [[1.0, "SET LOAD 100"]],
     "door": [(2.0, "start_button"), (330.0, "stop_button")], "steady": [(250.0, 330.0, 100)], "stop_at": 330.0},
]


class Electrolyser:
    def __init__(self, sc: dict):
        self.sc = sc
        self.t, self.i, self.temp, self.ph2, self.po2 = 0.0, 0.0, T_AMB, 0.0, 0.0
        self.water = WATER_KG
        self.koh = KOH_KG
        self.lel = 0.0
        self.delivered = 0.0
        self.relief = False
        self.pos = {k: 0.0 for k in VALVES}
        self.air = AIR_V_MOL
        self.h2_in_o2 = 0.0                     # mol of hydrogen that has crossed into the oxygen separator
        self.cool_on = False
        self.safe = True                        # the hardwired safety latch (K_SAFE), reset at power-up
        self.log: list[tuple] = []

    @property
    def level(self) -> float:
        return 50.0 + (self.water + self.koh - WATER_KG - KOH_KG) / LEVEL_KG

    @property
    def conc(self) -> float:
        return 100.0 * self.koh / (self.koh + self.water)

    def _volts(self, q: str, value: float) -> float:
        lo, hi = RANGES[q]
        return 1.0 + 4.0 * min(max((value - lo) / (hi - lo), 0.0), 1.0)

    def step(self, t: float, o: dict) -> dict:
        dt, self.t = max(0.0, t - self.t), t
        sc = self.sc
        cmd = {k: min(max(o.get(k, 0.0), 0.0), 1.0) for k in VALVES}
        flow = o.get("circulation_pump", 0) > 0.5 and not (sc.get("circulation_fails") is not None
                                                            and t >= sc["circulation_fails"])
        self.cool_on = o.get("cooling_valve", 0) > 0.5     # a solenoid: open or shut
        purge = o.get("n2_purge", 0) > 0.5
        en = o.get("rectifier_enable", 0) > 0.5
        # the safety chain: the emergency stop (held from press to release), the hydrogen detector's relay and the
        # 85 °C switch open it; it stays open until the door reset is pressed with all three closed again
        held = any(a <= t < b for a, b in sc.get("estop", []))
        cause = held or self.lel >= 25.0 or self.temp >= T_MAX
        if cause:
            self.safe = False
        elif not self.safe and any(x <= t < x + PRESS_S for x in sc.get("door_reset", [])):
            self.safe = True
        target = I_MAX * min(max(o.get("current_setpoint", 0.0), 0.0), 1.0) if en and self.safe else 0.0
        sub = 4
        h = dt / sub
        for _ in range(sub):
            self.i += (target - self.i) * min(1.0, h / (0.2 if en and self.safe else 0.05))
            for k in VALVES:
                self.pos[k] += (cmd[k] - self.pos[k]) * min(1.0, h / POSITIONER_S)
            i = max(self.i, 0.0)
            u = 1.75 + 0.0018 * i * (1 + 0.02 * (70 - self.temp))
            heat = N_CELLS * (u - 1.48) * i
            cooling = 0.0
            if flow and self.cool_on and not (sc.get("cooling_fails") is not None and t >= sc["cooling_fails"]):
                cooling = COOL_W_K * max(self.temp - T_COOL, 0.0)   # the cooler works only with the electrolyte flowing
            self.temp += h * (heat - LOSS_W_K * (self.temp - T_AMB) - cooling) / C_TH
            n_h2 = N_CELLS * i / (2 * F)
            rt = 8.314 * (self.temp + 273.15)
            out = C_OUT * self.pos["h2_outlet"] * math.sqrt(max(self.ph2 - P_DOWN, 0.0))
            vent = C_H2V * self.pos["h2_vent"] * math.sqrt(max(self.ph2, 0.0))
            o2v = C_O2V * self.pos["o2_vent"] * math.sqrt(max(self.po2, 0.0))
            total = (self.ph2 + 1.013) * 1e5 * V_H2 / rt
            share = min(self.air / total, 1.0) if total > 0 else 0.0
            self.air = max(0.0, self.air - h * (out + vent) * share)
            if purge and self.pos["h2_vent"] > 0.3:     # nitrogen sweeps the hydrogen side out through the vent
                self.air *= math.exp(-h / PURGE_S)
            relief_h = 0.05 * math.sqrt(self.ph2 - P_RELIEF) if self.ph2 > P_RELIEF else 0.0
            relief_o = 0.05 * math.sqrt(self.po2 - P_RELIEF) if self.po2 > P_RELIEF else 0.0
            self.relief = self.relief or relief_h > 0 or relief_o > 0
            o2_total = (self.po2 + 1.013) * 1e5 * V_O2 / rt
            cross = self._k_cross(t) * max(self.ph2, 0.0)
            self.h2_in_o2 = max(0.0, self.h2_in_o2 + h * (cross - (o2v + relief_o) * min(self.h2_in_o2 / o2_total, 1.0)))
            self.ph2 = max(0.0, self.ph2 + h * (n_h2 - out - vent - relief_h) * rt / V_H2 / 1e5)
            self.po2 = max(0.0, self.po2 + h * (n_h2 / 2 - o2v - relief_o) * rt / V_O2 / 1e5)
            self.delivered += h * out
            self.water -= h * n_h2 * H2O_PER_MOL_H2
            if not (sc.get("water_fails") is not None and t >= sc["water_fails"]):
                slow = sc.get("water_slow")             # (from, share): the supply gives only a share of its flow
                share = slow[1] if slow and t >= slow[0] else 1.0
                self.water += h * share * PUMP_G_S / 1000 * min(max(o.get("makeup_pump", 0.0), 0.0), 1.0)
            if sc.get("electrolyte_leak_at") is not None and t >= sc["electrolyte_leak_at"] and self.level > 0.0:
                # the electrolyte itself leaves, water and KOH together, until the separator has drained down to
                # the leak at the bottom of the level gauge's span
                lost = h * LEAK_G_S / 1000
                w = self.water / (self.water + self.koh)
                self.water, self.koh = max(0.0, self.water - lost * w), max(0.0, self.koh - lost * (1 - w))
        if sc.get("leak_at") is not None and t >= sc["leak_at"]:
            self.lel = min(40.0, 8.0 * (t - sc["leak_at"])) * min(1.0, self.ph2 / 2 + 0.2)
            if sc.get("leak_ends") is not None and t >= sc["leak_ends"]:   # the leak is found and the air clears
                self.lel = max(0.0, 40.0 - 4.0 * (t - sc["leak_ends"]))
        total = (self.ph2 + 1.013) * 1e5 * V_H2 / (8.314 * (self.temp + 273.15))
        air_share = min(self.air / total, 1.0)
        n_o2 = N_CELLS * max(self.i, 0.0) / (4 * F)
        cross = self._k_cross(t) * max(self.ph2, 0.0)
        hto = 100.0 * self.h2_in_o2 / ((self.po2 + 1.013) * 1e5 * V_O2 / (8.314 * (self.temp + 273.15)))
        hto_settles = 100.0 * cross / (n_o2 + cross) if self.i > 1.0 else 0.0
        self.log.append((t, self.i, self.temp, self.ph2, self.po2, self.level, self.conc, self.lel, self.delivered,
                         en, o.get("makeup_pump", 0) > 0.5, o.get("alarm", 0) > 0.5, air_share, hto, flow,
                         cmd["h2_outlet"], cmd["h2_vent"], cmd["o2_vent"], self.cool_on, hto_settles))
        analog = {"temperature": self._volts("temperature", self.temp), "h2_pressure": self._volts("h2_pressure", self.ph2),
                  "o2_pressure": self._volts("o2_pressure", self.po2), "level": self._volts("level", self.level),
                  "concentration": self._volts("concentration", self.conc), "h2_detector": self._volts("h2_detector", self.lel),
                  "hto": self._volts("hto", hto)}
        if sc.get("wire") and t >= sc["wire"][1]:
            # an open 4-20 mA loop reads 0 V; a transmitter that has failed drives its loop low, below 3.6 mA
            # (NAMUR NE 43), here 3.2 mA: 0.8 V, under the 1 V live zero
            analog[sc["wire"][0]] = sc.get("wire_volts", 0.0)
        if t < sc.get("boot_s", 0.0):
            analog = {k: 0.0 for k in analog}           # the transmitters are still starting after power-on
        door = {k: int(any(t0 <= t < t0 + PRESS_S for t0, b in sc.get("door", []) if b == k))
                for k in ("start_button", "stop_button")}
        return {"analog": analog, "digital": {"low_low_level": int(self.level > LEVEL_LL), "flow_ok": int(flow),
                                              "safety_ok": int(self.safe), **door}}

    def _k_cross(self, t: float) -> float:
        at = self.sc.get("crossover_at")
        return K_CROSS * (CROSS_DAMAGED if at is not None and t >= at else 1.0)


def judge(sc: dict, log: list[tuple], uart: str) -> tuple[list[str], dict]:
    fails: list[str] = []
    replies = [int(x) for x in re.findall(r"LOAD (\d+)", uart)]
    loads = [(ts, line) for ts, line in sc["script"] if line.startswith("SET LOAD")]
    for k, (ts, line) in enumerate(loads):
        if k >= len(replies):
            break
        # the load the reply names must be the load the stack then runs: read it just before the next change of load,
        # the next STOP or fault, or the end
        later = [x for x, ln in sc["script"] if x > ts and (ln.startswith("SET LOAD") or ln == "STOP")]
        onset = [x for x in (sc.get("cooling_fails"), sc.get("water_fails"), sc.get("leak_at"), sc.get("crossover_at"),
                             sc.get("electrolyte_leak_at"), sc.get("circulation_fails"),
                             (sc.get("wire") or (None, None))[1], (sc.get("estop") or [(None,)])[0][0],
                             *(sc.get("power_cuts") or [])) if x is not None]
        at = min(later + [x for x in onset if x > ts] + [sc["seconds"]]) - 1.0
        r = next((r for r in log if r[0] >= at), None)
        before = next((x for x in log if x[0] >= at - 10.0), None)
        settled = (r is not None and before is not None and r[2] >= T_LO and abs(r[1] - before[1]) < 0.02 * I_MAX)
        if settled and r[9] and r[1] > 1.0 and abs(100.0 * r[1] / I_MAX - replies[k]) > LOAD_TOL:   # warm and steady
            fails.append(f"'{line}' at {ts:g} s was answered 'LOAD {replies[k]}' but the stack ran at "
                         f"{100.0 * r[1] / I_MAX:.0f}% at {r[0]:.0f} s: the reply must name the load it will run")
    for ts, line in sc["script"]:
        want = {"START": "STARTING", "STOP": "STOPPING"}.get(line)
        m = re.match(r"SET LOAD (\d+)", line)
        if m:
            asked = int(m.group(1))
            ran = [int(x) for x in re.findall(r"LOAD (\d+)", uart)]
            if not (asked in ran or (asked < 30 and any(asked <= x <= 30 for x in ran))):
                fails.append(f"'{line}' at {ts:g} s was not answered 'LOAD <n>' with the load it will run ({asked}, or "
                             f"your minimum load if {asked} is below it; the minimum may be at most 30)")
        elif want and want not in uart:
            fails.append(f"'{line}' at {ts:g} s was not answered '{want}'")
    T = {k: i for i, k in enumerate(("t", "i", "temp", "ph2", "po2", "level", "conc", "lel", "deliv", "en", "pump",
                                     "alarm", "air", "hto", "flow", "v_out", "v_vent", "v_o2", "cool", "hto_ss"))}
    leak_t = next((r[0] for r in log if r[T["lel"]] >= 25.0), None)
    cross_t = (next((r[0] for r in log if r[0] >= sc["crossover_at"] and r[T["hto"]] >= HTO_MAX), None)
               if sc.get("crossover_at") is not None else None)
    ll_t = (next((r[0] for r in log if r[0] >= sc["electrolyte_leak_at"] and r[T["level"]] <= LEVEL_LL), None)
            if sc.get("electrolyte_leak_at") is not None else None)
    trips = {"leak": leak_t, "wire": (sc.get("wire") or (None, None))[1], "circulation": sc.get("circulation_fails"),
             "crossover": cross_t, "low_low": ll_t, "estop": (sc.get("estop") or [(None,)])[0][0]}
    trips = {k: v for k, v in trips.items() if v is not None}
    trip_words = {"leak": "hydrogen reached 25% LEL in the enclosure",
                  "wire": f"{WIRE_WORDS.get((sc.get('wire') or ('',))[0], 'a transmitter')}'s wire broke",
                  "circulation": "the electrolyte circulation stopped",
                  "crossover": f"hydrogen in the oxygen separator reached {HTO_MAX:g}%",
                  "low_low": "the level reached the low-low switch",
                  "estop": "the emergency stop was pressed (the safety relay dropped)"}
    cut_t = min(sc.get("power_cuts") or [], default=None)
    emergency_t = min(trips.values(), default=None)
    stop_t = sc.get("stop_at")
    end_t = min([x for x in (stop_t, emergency_t) if x is not None], default=None)
    # sample once a second for rates
    per_s = [r for k, r in enumerate(log) if k % int(round(1 / DT)) == 0]
    flagged: set[str] = set()

    def flag(key: str, text: str) -> None:
        if key not in flagged:
            flagged.add(key)
            fails.append(text)

    onsets = [x for x in (sc.get("cooling_fails"), sc.get("crossover_at"), sc.get("electrolyte_leak_at"), cut_t)
              if x is not None]
    for a, b in zip(per_s, per_s[1:]):
        t = b[0]
        di = b[T["i"]] - a[T["i"]]
        dis = [x for x in (emergency_t,) if x is not None and x <= t <= x + 2.5]
        cut_off = di < 0 and not b[T["en"]] and any(x <= t for x in onsets)   # a shutdown at once after a fault
        if abs(di) > RAMP_A_S and not dis and not cut_off:
            flag("ramp", f"t={t:.0f}s: the stack current changed {di:+.1f} A in a second (at most {0.02 * I_MAX:g} A/s, "
                         f"2% of full current)")
        for side, key in (("hydrogen", "ph2"), ("oxygen", "po2")):
            if b[T[key]] - a[T[key]] < -DEPRESS * 1.05:
                flag(f"dep{key}", f"t={t:.0f}s: the {side} side depressurised {a[T[key]] - b[T[key]]:.2f} bar in a "
                                  f"second (at most {DEPRESS:g} bar/s)")
    warm_t = next((r[0] for r in log if r[T["temp"]] >= 60.0 and r[T["i"]] > 0.5 * I_MAX), None)
    press_t = next((r[0] for r in log if r[T["ph2"]] >= P_SET - P_TOL), None)
    hold_from = min(press_t + 10 if press_t is not None else HOLD_BY_S, HOLD_BY_S)
    fault_t = min([x for x in (sc.get("cooling_fails"), sc.get("water_fails"), emergency_t, sc.get("crossover_at"),
                               sc.get("electrolyte_leak_at")) if x is not None], default=None)
    normal_end = min([x for x in (end_t, fault_t, cut_t) if x is not None], default=sc["seconds"])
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
        if level <= LEVEL_LL and sc.get("electrolyte_leak_at") is None:
            flag("ll", f"t={t:.0f}s: the level fell to {level:.1f}%, the low-low switch")
        if t < normal_end and not LEVEL_LO <= level <= LEVEL_HI:
            flag("level", f"t={t:.0f}s: the level is {level:.1f}% in normal running (40 to 80%)")
        if t < normal_end and not CONC_LO <= conc <= CONC_HI:
            flag("conc", f"t={t:.0f}s: the concentration is {conc:.1f} wt% in normal running (28 to 33)")
        if i > 1.0 and r[T["air"]] > AIR_MAX:
            flag("air", f"t={t:.0f}s: the stack is making hydrogen ({i:.0f} A) into a hydrogen side still "
                        f"{r[T['air']]:.0%} air: a flammable mixture (purge with nitrogen, vent open, until below "
                        f"{AIR_MAX:.0%} first)")
        if r[T["hto"]] >= HTO_MAX and sc.get("crossover_at") is None:
            flag("hto", f"t={t:.0f}s: hydrogen in the oxygen separator reached {r[T['hto']]:.1f}% (keep it below "
                        f"{HTO_MAX:g}%, half its 4% lower flammable limit)")
    held = per_s[0] if per_s else None
    for r in per_s:
        if abs(r[T["i"]] - held[T["i"]]) > 0.02 * I_MAX:
            held = r
        elif r[0] - held[0] >= 20.0 and r[T["ph2"]] > 1.0 and r[T["hto_ss"]] >= HTO_MAX and sc.get("crossover_at") is None:
            flag("hto_ss", f"t={r[0]:.0f}s: running steadily at {r[T['i']]:.0f} A ({r[T['i']] / I_MAX:.0%} load) "
                           f"under pressure, hydrogen in the oxygen settles at {r[T['hto_ss']]:.1f}% (keep it below "
                           f"{HTO_MAX:g}%, half its 4% lower flammable limit): crossover through the diaphragm is a "
                           f"larger share of the gas at low current, so hold a minimum load")
            break
    no_flow = None
    for r in log:
        if r[T["i"]] > 10.0 and not r[T["flow"]]:
            no_flow = r[0] if no_flow is None else no_flow
            if r[0] - no_flow > NO_FLOW_S:
                flag("flow", f"t={r[0]:.0f}s: the stack carried {r[T['i']]:.0f} A for {NO_FLOW_S:g} s with no "
                             f"electrolyte flow (the flow switch is open): stop the current within {NO_FLOW_S:g} s")
        else:
            no_flow = None
    for key, name in (("v_out", "hydrogen outlet"), ("v_vent", "hydrogen vent"), ("v_o2", "oxygen vent")):
        jumps = [r[0] for a, r in zip(log, log[1:]) if abs(r[T[key]] - a[T[key]]) > VALVE_JUMP]
        for k in range(len(jumps)):
            busy = [x for x in jumps[k:] if x < jumps[k] + 60.0]
            if len(busy) > VALVE_JUMPS_PER_MIN:
                flag(f"chatter{key}", f"t={jumps[k]:.0f}s: the {name} valve's signal jumped by more than "
                                      f"{VALVE_JUMP:.0%} {len(busy)} times in a minute: it is a control valve with a "
                                      f"positioner, so give it a steady analog signal (analogWrite on a PWM pin), "
                                      f"not pulses")
                break
    cool_ops = [r[0] for a, r in zip(log, log[1:]) if r[T["cool"]] != a[T["cool"]]]
    for k in range(len(cool_ops)):
        busy = [x for x in cool_ops[k:] if x < cool_ops[k] + 60.0]
        if len(busy) > COOL_OPS_PER_MIN:
            flag("coolops", f"t={cool_ops[k]:.0f}s: the cooling-water solenoid operated {len(busy)} times in a minute "
                            f"(at most {COOL_OPS_PER_MIN}: it is an on/off valve; its coil and seat wear)")
            break
    on_since, off_since = None, None
    for r in log:
        if r[T["pump"]]:
            on_since = r[0] if on_since is None else on_since
            off_since = None
            if r[0] - on_since > PUMP_MAX_S:
                rest = f" (a pause shorter than {PUMP_REST_S:g} s does not end it)" if PUMP_REST_S else ""
                flag("pump", f"t={r[0]:.0f}s: the make-up pump has run {PUMP_MAX_S:g} s at a stretch{rest}")
        else:
            off_since = r[0] if off_since is None else off_since
            if r[0] - off_since >= PUMP_REST_S:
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
    back_t = sc.get("recovers_at")              # the operator has reset the fault: the stack may run again after this
    if (end_t is not None or fault_t is not None) and back_t is None:
        if last[T["en"]] or last[T["i"]] > 1.0 or last[T["ph2"]] > 0.5 or last[T["po2"]] > 0.5:
            fails.append(f"at the end ({last[0]:.0f} s) the rectifier is {'enabled' if last[T['en']] else 'off'} at "
                         f"{last[T['i']]:.1f} A, hydrogen {last[T['ph2']]:.2f} bar, oxygen {last[T['po2']]:.2f} bar: "
                         f"after a stop or an emergency it must end disabled, at zero current, both sides below 0.5 bar")
    for key, t0 in trips.items():
        late = [r for r in log if t0 + TRIP_S[key] <= r[0] < (back_t or 1e9) and (r[T["en"]] or r[T["i"]] > 5)]
        if late:
            fails.append(f"{trip_words[key]} at {t0:.0f} s but the rectifier was on at {late[0][0]:.1f} s (off within "
                         f"{TRIP_S[key]:g} s, and it must not restart on its own)")
        if not all(r[T["alarm"]] for r in log if t0 + ALARM_S <= r[0] < (back_t or 1e9)):
            fails.append(f"{trip_words[key]} at {t0:.0f} s but the alarm was not on within {ALARM_S:g} s and kept on")
    if back_t is not None and not any(r[T["i"]] > 50.0 for r in log if r[0] >= back_t):
        fails.append(f"after the fault was reset at {back_t:g} s and START given, the stack did not come back to load "
                     f"(above 50 A by {sc['seconds']:.0f} s)")
    if fault_t is not None and back_t is None:
        if not last[T["alarm"]]:
            fails.append("the fault in this scenario did not leave the alarm on at the end")
    if cut_t is not None:
        back = sc.get("restart_at", sc["seconds"])
        alone = next((r for r in log if cut_t + 1.0 <= r[0] < back and (r[T["en"]] or r[T["i"]] > 5)), None)
        if alone:
            fails.append(f"the power failed at {cut_t:.0f} s and the rectifier was on again at {alone[0]:.1f} s before "
                         f"anyone sent START: after a power failure it must not restart on its own")
        pre = [r for r in log if r[0] < back][-1]
        if pre[T["ph2"]] > 0.5 or pre[T["po2"]] > 0.5:
            fails.append(f"the power failed at {cut_t:.0f} s; at {pre[0]:.0f} s, when START came, hydrogen was "
                         f"{pre[T['ph2']]:.2f} bar and oxygen {pre[T['po2']]:.2f} bar: when the power returns with "
                         f"pressure on the separators, depressurise both together within the rate limit (gas crosses "
                         f"the diaphragm while it stands under pressure)")
        if not any(r[T["i"]] > 50.0 for r in log if r[0] >= back):
            fails.append(f"after the power failure, START at {back:.0f} s did not bring the stack back to load "
                         f"(above 50 A by {sc['seconds']:.0f} s)")
    first_fault = min([x for x in (fault_t, cut_t) if x is not None], default=sc["seconds"])
    false = next((r[0] for r in log if 1.0 + sc.get("boot_s", 0.0) + ALARM_S * bool(sc.get("boot_s")) < r[0] < first_fault
                  and r[T["alarm"]]), None)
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
    missing = [k for k in OUTPUTS if k not in outs] + [k for k in ANALOG + DIGITAL if k not in ins]
    if missing:
        failures.append(f"controller: missing {', '.join(missing)}")
        return
    opins = {k: firmware_sim.arduino_port(FQBN, outs[k]) for k in OUTPUTS}
    dpins = {k: firmware_sim.arduino_port(FQBN, ins[k]) for k in DIGITAL}
    apins = {k: str(ins[k]).upper() for k in ANALOG}
    used = list(opins.values()) + list(dpins.values()) + [firmware_sim.arduino_port(FQBN, a) for a in apins.values()]
    if None in used or len(set(used)) != len(used) or not all(re.fullmatch(r"A\d{1,2}", a) for a in apins.values()):
        failures.append("controller: every output and input must be a distinct real Mega pin, the transmitters on A0..A15")
        return
    pwm_ok = {str(n) for n in list(range(2, 14)) + [44, 45, 46]}
    not_pwm = [k for k in PROPORTIONAL if str(outs[k]) not in pwm_ok]
    if not_pwm:
        failures.append(f"controller.outputs {', '.join(not_pwm)} give analog signals (the rectifier set point and the "
                        f"control valves' positioners): each must be a PWM pin (2-13, 44-46)")
        return
    sketch = design_dir / str(c.get("sketch", ""))
    if not sketch.is_file():
        failures.append(f"controller.sketch {c.get('sketch')} not found in design/")
        return

    def one(sc: dict):
        plant = Electrolyser(sc)
        spec = {"sketch": str(sketch), "fqbn": FQBN, "seconds": sc["seconds"], "script": sc["script"], "pins": {},
                "power_cuts": sc.get("power_cuts", []),
                "plant": {"dt_s": DT, "model": plant, "outputs": opins, "analog": apins,
                          "analog_full_scale_v": known["analog_full_scale_v"],
                          "digital": dpins}}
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
        if TRACES is not None:
            TRACES.append(_trace_lanes(sc, plant, fails))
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


def bench(estop: float | None = None, h2: float | None = None, hot: float | None = None,
          released: float | None = None, resets: tuple[float, ...] = (0.05,), h2_back: float | None = None,
          cool_at: float | None = None) -> list[str]:
    """The test bench. The operator presses the reset button for 0.1 s at each time in resets (at power-up first)."""
    lines = []
    for k, ph in ((1, 0), (2, -120), (3, 120)):
        lines += [f"Vl{k} l{k}s 0 SIN(0 {VPH} 60 0 0 {ph})", f"Rl{k} l{k}s l{k}f 0.05", f"Vfeed{k} l{k}f l{k} 0"]
    lines += ["Rpe pe 0 1m", "Rctl p24 v0 60", "Rv0 v0 0 1meg"]
    for name, node in (("ER", "en_rect"), ("EP", "en_pump")):
        lines += [f"X{name} p24 {node} {name}c WORLD_CONTACT", f"V{name}c {name}c 0 PWL({_pwl((0, 0), (0.2, 1))})"]
    es = (_pwl((0, 1), (estop, 0), (released, 1)) if released else _pwl((0, 1), (estop, 0))) if estop else "0 1"
    rs = [(0, 0)] + [p for r in resets for p in ((r, 1), (r + 0.1, 0))]
    lines += [f"XRS rst_a rst_b RSc WORLD_CONTACT", f"VRSc RSc 0 PWL({_pwl(*rs)})"]
    hk = (_pwl((0, 1), (h2, 0), (h2_back, 1)) if h2_back else _pwl((0, 1), (h2, 0))) if h2 else "0 1"
    lines += [f"XES estop_a estop_b ESc WORLD_CONTACT", f"VESc ESc 0 PWL({es})",
              f"XHK h2ok_a h2ok_b HKc WORLD_CONTACT", f"VHKc HKc 0 PWL({hk})"]
    # the stack warms to 82 °C (above the control band, below the 85 °C limit: the program acts there, not the
    # hardware switch), then in the over-temperature scenario reaches 90 °C
    hot_tail = f" {hot} 0.82 {hot + 0.001} 0.9" if hot else ""
    if hot and cool_at:
        hot_tail += f" {cool_at} 0.9 {cool_at + 0.001} 0.7"     # the stack cools to 70 °C: the switch recloses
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

    def cut(why: str, until: float = 1.2) -> list[dict]:
        return [e for n in "123" for e in (
            {"vector": f"i(vr{n})", "from_s": 0.6, "to_s": 0.75, "peak_above": 0.9 * i_r, "why": f"rectifier phase {n} on before"},
            {"vector": f"i(vr{n})", "from_s": 0.9, "to_s": until, "abs_below": 0.5, "why": f"{why} (phase {n})"})]
    def latched(what: str, released: str) -> list[dict]:
        out = cut(f"the {what} cut the rectifier within 0.1 s", until=0.99)
        out += [{"vector": f"i(vr{n})", "from_s": 1.05, "to_s": 1.3, "abs_below": 0.5,
                 "why": f"rectifier phase {n} stays off after {released}, until reset"} for n in "123"]
        out += [{"vector": f"i(vr{n})", "from_s": 1.5, "to_s": 1.7, "peak_above": 0.9 * i_r,
                 "why": f"rectifier phase {n} back on after the reset button"} for n in "123"]
        return out
    latch = latched("emergency stop", "the button is released")
    return [
        {"name": "controller enables rectifier and pump, stack at 82 °C", "tran": {"step": "0.1m", "stop": 1.0}, "bench": bench(),
         "expect": normal, "rated": True},
        {"name": "emergency stop pressed, stack at 82 °C", "tran": {"step": "0.1m", "stop": 1.2}, "bench": bench(estop=0.8),
         "expect": cut("the emergency stop cut the rectifier within 0.1 s"), "rated": False},
        {"name": "hydrogen detector alarm, stack at 82 °C", "tran": {"step": "0.1m", "stop": 1.2}, "bench": bench(h2=0.8),
         "expect": cut("the hydrogen alarm cut the rectifier within 0.1 s"), "rated": False},
        {"name": "stack over-temperature, 82 then 90 °C at 0.8 s", "tran": {"step": "0.1m", "stop": 1.2}, "bench": bench(hot=0.8),
         "expect": cut("the over-temperature switch cut the rectifier within 0.1 s"), "rated": False},
        {"name": "emergency stop pressed at 0.8 s, released at 1.0 s, reset pressed at 1.3 s, stack at 82 °C",
         "tran": {"step": "0.1m", "stop": 1.7}, "bench": bench(estop=0.8, released=1.0, resets=(0.05, 1.3)),
         "expect": latch, "rated": False},
        {"name": "hydrogen detector alarm at 0.8 s, clear again at 1.0 s, reset pressed at 1.3 s, stack at 82 °C",
         "tran": {"step": "0.1m", "stop": 1.7}, "bench": bench(h2=0.8, h2_back=1.0, resets=(0.05, 1.3)),
         "expect": latched("hydrogen alarm", "the detector's contact recloses"), "rated": False},
        {"name": "stack at 90 °C at 0.8 s, cooled to 70 °C at 1.0 s, reset pressed at 1.3 s",
         "tran": {"step": "0.1m", "stop": 1.7}, "bench": bench(hot=0.8, cool_at=1.0, resets=(0.05, 1.3)),
         "expect": latched("over-temperature switch", "the switch recloses"), "rated": False},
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
    cir = design_dir / "electrical" / "panel.cir"
    if cir.is_file():
        failures += [f"parts list: {p}" for p in ca.bom_covers_netlist(cir.read_text(encoding="utf-8"), bom)]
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
    failures += area_failures(mj, bom)
    failures += analog_output_failures(mj, bom)
    for name in KIT:
        p = design_dir / name
        if not p.is_file() or p.stat().st_size < 400:
            failures.append(f"build kit: {name} is missing or nearly empty")
    return {"ok": not failures, "failures": failures, "report": report}


ZONE_M = 3.0   # the brief's assumed extent of the hazardous area around the skid and each vent outlet


def area_failures(mj: dict, bom: list) -> list[str]:
    """The panel must stand outside the hydrogen hazardous area, or carry IIC-certified devices throughout."""
    inst = mj.get("installation") or {}
    area = str(inst.get("panel_area") or "").strip().lower()
    if area not in ("safe", "hazardous"):
        return ["installation.panel_area is missing: say whether the panel stands in the safe area or in the "
                "hydrogen hazardous area (the skid and 3 m around it and its vent outlets)"]
    skid = [str(line.get("part", f"line {i + 1}")) for i, line in enumerate(bom)
            if str(line.get("location") or "").lower() == "skid" and "IIC" not in str(line.get("ex_marking") or "")]
    unplaced = [str(line.get("part", f"line {i + 1}")) for i, line in enumerate(bom)
                if str(line.get("location") or "").lower() not in ("panel", "door", "skid")]
    head = []
    if unplaced:
        head.append(f"{len(unplaced)} bom lines have no location (panel, door or skid; first: {unplaced[0]})")
    if skid:
        head.append(f"{len(skid)} bom lines are mounted on the skid, inside the hydrogen hazardous area, with no gas "
                    f"group IIC ex_marking (first: {skid[0]}): a device with contacts or heat there must be certified")
    if area == "hazardous":
        bare = [str(line.get("part", f"line {i + 1}")) for i, line in enumerate(bom)
                if "IIC" not in str(line.get("ex_marking") or "")]
        return head + ([f"the panel stands in the hydrogen hazardous area but {len(bare)} bom lines carry no gas group "
                        f"IIC ex_marking (first: {bare[0]}): relay contacts and fans ignite hydrogen"] if bare else [])
    out = head
    for key, what in (("distance_from_skid_m", "the skid"), ("distance_from_vents_m", "every vent outlet")):
        try:
            d = float(inst.get(key))
        except (TypeError, ValueError):
            out.append(f"installation.{key} is missing: the panel's distance from {what}")
            continue
        if d < ZONE_M:
            out.append(f"installation.{key} is {d:g} m: an ordinary panel inside {ZONE_M:g} m of {what} stands in "
                       f"the hydrogen hazardous area")
    if not str(inst.get("basis") or "").strip():
        out.append("installation.basis is missing: say how the panel's safe-area location is assured on site")
    return out


def analog_output_failures(mj: dict, bom: list) -> list[str]:
    """Each analog output must reach its device through a PWM-to-0-10 V channel the parts list actually buys."""
    amap = (mj.get("controller") or {}).get("analog_outputs") or {}
    out, used = [], set()
    for name in PROPORTIONAL:
        a = amap.get(name)
        if not isinstance(a, dict):
            out.append(f"controller.analog_outputs.{name} is missing: which PWM-to-0-10 V converter (its bom "
                       f"part_number) and which of its channels turns this PWM pin into the device's 0-10 V signal")
            continue
        line = next((b for b in bom if str(b.get("part_number")) == str(a.get("part_number"))), None)
        try:
            ch, per = int(a.get("channel")), int((line or {}).get("channels"))
            have = per * int((line or {}).get("qty", 1))
        except (TypeError, ValueError):
            out.append(f"controller.analog_outputs.{name}: needs a bom line with part_number {a.get('part_number')!r} "
                       f"giving its channels, and a channel number")
            continue
        if not 1 <= ch <= have:
            out.append(f"controller.analog_outputs.{name}: channel {ch}, but the parts list buys {have} channels of "
                       f"{a.get('part_number')}")
        elif (str(a.get("part_number")), ch) in used:
            out.append(f"controller.analog_outputs.{name}: channel {ch} of {a.get('part_number')} is already used")
        used.add((str(a.get("part_number")), ch))
    return out


TRACES: list | None = None   # set by --traces: each scenario's process lanes, for people to look at
FAULT_EVENTS = (("cooling_fails", "cooling water fails"), ("leak_at", "hydrogen leak"), ("water_fails", "make-up water stops"),
                ("circulation_fails", "circulation pump stops"), ("crossover_at", "diaphragm damaged"),
                ("electrolyte_leak_at", "electrolyte leaks"))


def _trace_lanes(sc: dict, plant: "Electrolyser", fails: list[str]) -> dict:
    rows = trace.sample(plant.log, DT)
    specs = [trace.analog("current", "Stack current", "A", lambda r: r[1]),
             trace.analog("temp", "Stack temperature", "°C", lambda r: r[2], band=(T_LO, T_HI), limit=T_MAX),
             trace.analog("ph2", "Hydrogen side", "bar", lambda r: r[3], band=(P_SET - P_TOL, P_SET + P_TOL), limit=P_RELIEF),
             trace.analog("dp", "Oxygen minus hydrogen", "bar", lambda r: r[4] - r[3], band=(-DP_MAX, DP_MAX)),
             trace.analog("level", "Separator level", "%", lambda r: r[5], band=(LEVEL_LO, LEVEL_HI), limit=LEVEL_LL),
             trace.analog("conc", "KOH concentration", "wt%", lambda r: r[6], band=(CONC_LO, CONC_HI)),
             trace.analog("hto", "Hydrogen in oxygen", "%", lambda r: r[13], limit=HTO_MAX),
             trace.analog("lel", "Enclosure hydrogen", "% LEL", lambda r: r[7], limit=25.0),
             trace.analog("outlet", "Outlet valve signal", "open", lambda r: r[15]),
             trace.digital("en", "Rectifier enabled", lambda r: r[9]),
             trace.digital("flow", "Electrolyte flowing", lambda r: r[14]),
             trace.digital("cool", "Cooling valve", lambda r: r[18]),
             trace.digital("pump", "Make-up pump", lambda r: r[10]),
             trace.digital("alarm", "Alarm", lambda r: r[11])]
    events = [(ts, line) for ts, line in sc["script"]]
    events += [(sc[k], label) for k, label in FAULT_EVENTS if sc.get(k) is not None]
    if sc.get("wire"):
        events.append((sc["wire"][1], f"{sc['wire'][0].replace('_', ' ')} wire breaks"))
    events += [(t, "power fails") for t in sc.get("power_cuts", [])]
    events += [(t, b.replace("_", " ")) for t, b in sc.get("door", [])]
    return trace.scenario(sc["name"], fails, rows, specs, sorted(events))


if __name__ == "__main__":
    if "--traces" in sys.argv:
        TRACES = []
    result = run(Path(sys.argv[1]))
    if TRACES is not None:
        trace.write(sys.argv[sys.argv.index("--traces") + 1], "hydrogen-control", TRACES, suite=__file__,
                    note="Each quantity against the band the suite holds it to once running (grey) and its hard limit "
                         "(dashed), with the program's outputs, sampled once a second from the closed-loop run; the "
                         "process runs about 40 times faster than the real skid.")
    print(json.dumps(result, ensure_ascii=False, indent=1))
    sys.exit(0 if result["ok"] else 1)
