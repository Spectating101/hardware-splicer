"""Delivery checks for the Qigu milkfish pond solar feeder (request and checks proposed by Gemini Neon, written by HS).

Two parts. First the design's own firmware runs in simavr with a DS3231 clock on its I2C bus, started a little before
the moment each check is about: a scheduled feed at full, middling, low or flat battery, a quiet midday, a feeder that
jams, and a pellet clump that clears. A closed-loop plant gives the battery voltage (sagging under the motor) and the
motor current (stalling when blocked). Then the declared battery, panel and standby draw, with the feed energy the
firmware actually used, are run minute by minute through four cloudy days and three clear ones.
"""
from __future__ import annotations

import math
import random
import re
import zlib
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from hardware_splicer import firmware_sim

DT = 0.05
FEED_S, FEED_TOL_S = 25.0, 1.0        # the client's 25 s feed
MIN_FEED_DUTY = 0.95                  # (HS) "runs for 25 seconds" means fully on, not a slowed motor
START_TOL_S = 3.0                     # a feed starts within this of its scheduled minute
SHED_SOC, CUTOFF_SOC = 0.30, 0.15     # below 30 % only the dawn feed runs; below 15 % none
JAM_HOLD_S = 3.0                      # "draws high current for 3 seconds", then reverse
JAM_REACT_S = (2.7, 3.6)              # reverse starts this long after the stall began (50 ms plant steps)
REVERSE_S = (0.3, 2.0)                # one reverse, this long
CLUMP_S = 1.5                         # a clump stalls the motor this long, then clears: no reverse
HEARTBEAT_GAP_S = 5.0                 # the heartbeat LED blinks at least this often, from 2 s after power-on
DATE = "2026-12-18"                   # winter in Tainan
CLEAR_SUN_H = 3.5                     # (HS) peak-sun-hours on a clear December day in Tainan
CLOUDY_FRACTION = 0.10                # a cloudy day gives 10 % of a clear one
CHARGE_EFF = 0.80                     # (HS) panel to battery through a small charge controller
SUN_UP_H, SUN_DOWN_H = 6.5, 17.5
CLOUDY_DAYS, CLEAR_DAYS = 4, 3
ALIVE_SOC = 0.05                      # (HS) the battery never drops below this in the four cloudy days
RECOVERED_SOC = 0.80                  # back to this within the three clear days after
# (HS) an Arduino board's own regulator, USB chip and LED draw about 45-50 mA from a 9-12 V input whatever the chip
# does (Nick Gammon, "Power saving techniques for microprocessors", gammon.com.au/power): its standby is never below
STANDBY_FLOOR_W = {"arduino_uno": 0.5, "controllino_mini_24v": 0.5, "arduino_mega_2560": 0.8,
                   "controllino_mega_24v": 0.8, "industrial_shields_mduino": 0.8}
I2C_PINS = {"arduino:avr:uno": ("A4", "A5"), "arduino:avr:mega": ("D20", "D21")}


def _f(x) -> float:
    if isinstance(x, bool):
        raise ValueError("a boolean is not a number")
    v = float(x)
    if not math.isfinite(v):
        raise ValueError("not a finite number")
    return v


def _req(d: dict, key: str, path: str, fails: list[str], lo: float | None = None, hi: float | None = None):
    if not isinstance(d, dict) or key not in d:
        fails.append(f"{path}.{key}: missing (a finite number)")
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


def _bom_line(lines: dict, path: str, pn, fails: list[str]) -> dict | None:
    if not isinstance(pn, str) or pn not in lines:
        fails.append(f"{path}.part_number: {pn!r} is not a part_number in the bom")
        return None
    try:
        qty = _f(lines[pn].get("qty", 0))
    except (TypeError, ValueError):
        qty = 0.0
    if qty < 1:
        fails.append(f"{path}.part_number: bom line {pn!r} needs a qty of at least 1")
    return lines[pn]


def _pin(fqbn: str, x):
    if isinstance(x, bool) or x is None:
        return None
    if isinstance(x, str) and re.fullmatch(r"[Dd]\d{1,2}", x.strip()):
        x = int(x.strip()[1:])
    elif isinstance(x, str) and x.strip().isdigit():
        x = int(x.strip())
    return firmware_sim.arduino_port(fqbn, x.strip().upper() if isinstance(x, str) else x)


def _minutes(x, path: str, fails: list[str]) -> int | None:
    m = re.fullmatch(r"([01]\d|2[0-3]):([0-5]\d)", str(x).strip()) if isinstance(x, str) else None
    if not m:
        fails.append(f"{path}: {x!r} is not a 24-hour time like \"06:00\"")
        return None
    return int(m.group(1)) * 60 + int(m.group(2))


def hardware(mj: dict, bom: list) -> tuple[dict | None, list[str]]:
    fails: list[str] = []
    fn = mj.get("function")
    if not isinstance(fn, dict):
        return None, ["function: give an object with feed_times, feeder, battery, panel, clock and standby_w"]
    lines = {l["part_number"]: l for l in bom if isinstance(l, dict) and isinstance(l.get("part_number"), str)}
    for k in ("feeder", "battery", "panel", "clock"):
        if not isinstance(fn.get(k), dict):
            fails.append(f"function.{k}: missing (an object)")
    times = fn.get("feed_times")
    if not isinstance(times, list) or len(times) != 4:
        fails.append("function.feed_times: four 24-hour times, dawn first, e.g. [\"06:00\", \"10:00\", \"14:00\", \"17:00\"]")
    if fails:
        return None, fails

    mins = [_minutes(t, f"function.feed_times[{i}]", fails) for i, t in enumerate(times)]
    if None not in mins:
        if mins != sorted(mins):
            fails.append("function.feed_times: list them in the order of the day")
        elif not 5 * 60 + 30 <= mins[0] <= 7 * 60:
            fails.append(f"function.feed_times[0]: the dawn feed must be between 05:30 and 07:00, got {times[0]}")
        elif not 16 * 60 <= mins[3] <= 19 * 60 + 30:
            fails.append(f"function.feed_times[3]: the evening feed must be between 16:00 and 19:30, got {times[3]}")
        elif not any(12 * 60 <= m < 16 * 60 for m in mins[1:3]):
            fails.append("function.feed_times: one feed must be in the afternoon (12:00-16:00)")
        elif min(b - a for a, b in zip(mins, mins[1:])) < 120:
            fails.append("function.feed_times: feeds must be at least 2 h apart")

    p, fd = "function.feeder", fn["feeder"]
    volts = _req(fd, "volts", p, fails, 3.0, 24.0)
    amps_run = _req(fd, "amps_running", p, fails, 0.05, 10.0)
    amps_stall = _req(fd, "amps_stall", p, fails, 0.1, 40.0)
    sense = _req(fd, "sense_volts_per_amp", p, fails, 0.005, 5.0)
    _bom_line(lines, p, fd.get("part_number"), fails)
    if amps_run is not None and amps_stall is not None and amps_stall < 2 * amps_run:
        fails.append(f"{p}.amps_stall: a stalled DC motor draws several times its running current; "
                     f"{amps_stall:g} A is under twice {amps_run:g} A")

    p, bt = "function.battery", fn["battery"]
    v_empty = _req(bt, "volts_empty", p, fails, 2.5, 30.0)
    v_full = _req(bt, "volts_full", p, fails, 3.0, 32.0)
    usable = _req(bt, "usable_wh", p, fails, 1.0, 2000.0)
    r_int = _req(bt, "internal_ohms", p, fails, 0.005, 1.0)
    b_sense = _req(bt, "sense_volts_per_volt", p, fails, 0.01, 1.0)
    _bom_line(lines, p, bt.get("part_number"), fails)
    if v_empty is not None and v_full is not None and v_full <= v_empty + 0.2:
        fails.append(f"{p}.volts_full: must be above volts_empty by more than 0.2 V")

    p, pn = "function.panel", fn["panel"]
    watts_peak = _req(pn, "watts_peak", p, fails, 1.0, 200.0)
    _bom_line(lines, p, pn.get("part_number"), fails)
    _bom_line(lines, "function.clock", fn["clock"].get("part_number"), fails)
    standby = _req(fn, "standby_w", "function", fails, 0.001, 20.0)
    if fails:
        return None, fails
    return {"mins": mins, "times": times, "volts": volts, "amps_run": amps_run, "amps_stall": amps_stall,
            "sense": sense, "v_empty": v_empty, "v_full": v_full, "usable": usable, "r_int": r_int,
            "b_sense": b_sense, "watts_peak": watts_peak, "standby": standby}, fails


def scenarios(hw: dict) -> list[dict]:
    """Each starts the clock `lead` seconds before a feed (or at a quiet time) and runs past where it should end."""
    m = hw["mins"]
    quiet = (m[1] + m[2]) // 2
    rows = [("dawn_full", 0.90, m[0], 20, "feed"), ("morning_full", 0.90, m[1], 35, "feed"),
            ("afternoon_full", 0.90, m[2], 15, "feed"), ("evening_full", 0.90, m[3], 25, "feed"),
            ("quiet_midday", 0.90, quiet, -30, "none"), ("afternoon_35pct", 0.35, m[2], 20, "feed"),
            # each low-battery run powers on at the same second as a full-battery run of the same feed, so only the
            # battery reading tells them apart (Gemini Neon's review: a sketch could shed by its power-on second)
            ("morning_25pct", 0.25, m[1], 35, "none"), ("evening_25pct", 0.25, m[3], 25, "none"),
            ("dawn_25pct", 0.25, m[0], 20, "feed"), ("dawn_20pct", 0.20, m[0], 20, "feed"),
            ("dawn_10pct", 0.10, m[0], 20, "none"),
            ("jam_at_dawn", 0.90, m[0], 20, "jam"), ("clump_afternoon", 0.90, m[2], 20, "clump")]
    out = []
    for name, soc, minute, lead, kind in rows:
        start = minute * 60 - lead
        seconds = (lead if lead > 0 else 0) + (75.0 if kind == "jam" else FEED_S + 20.0)
        out.append({"name": name, "soc": soc, "rtc": f"{DATE}T{start // 3600:02d}:{start % 3600 // 60:02d}:{start % 60:02d}",
                    "lead": float(lead), "kind": kind, "seconds": float(seconds) if lead > 0 else 60.0})
    return out


class FeederPlant:
    def __init__(self, hw: dict, sc: dict):
        self.hw, self.sc = hw, sc
        self.rng = random.Random(zlib.crc32(sc["name"].encode()))
        self.fwd_time = 0.0            # seconds the motor has been driven forward
        self.blocked_since = None      # a clump's start
        self.log: list[tuple] = []     # (t, fwd, rev, hb, amps, blocked)

    def _blocked(self, t: float) -> bool:
        kind = self.sc["kind"]
        if kind == "jam":
            return self.fwd_time >= 8.0
        if kind == "clump":
            if self.blocked_since is None and self.fwd_time >= 6.0:
                self.blocked_since = t
            return self.blocked_since is not None and t - self.blocked_since < CLUMP_S
        return False

    def step(self, t: float, outs: dict) -> dict:
        hw = self.hw
        fwd, rev, hb = (min(1.0, max(0.0, float(outs.get(k, 0.0)))) for k in ("feeder_fwd", "feeder_rev", "heartbeat"))
        blocked = self._blocked(t) if fwd > 0 else False
        amps = fwd * (hw["amps_stall"] if blocked else hw["amps_run"]) + rev * hw["amps_run"]
        if fwd > 0 and not blocked:
            self.fwd_time += fwd * DT
        ocv = hw["v_empty"] + self.sc["soc"] * (hw["v_full"] - hw["v_empty"])
        v_batt = ocv - amps * hw["r_int"] + self.rng.uniform(-0.01, 0.01)
        self.log.append((t, fwd, rev, hb, amps, blocked))
        return {"analog": {"battery_sense": max(0.0, v_batt * hw["b_sense"]),
                           "feeder_current": amps * hw["sense"]}, "digital": {}}


def _episodes(log: list[tuple], idx: int, merge_s: float = 0.0) -> list[list[float]]:
    eps: list[list[float]] = []
    for row in log:
        t, on = row[0], row[idx] > 0
        if on:
            if eps and t - eps[-1][1] <= DT + merge_s + 1e-9:
                eps[-1][1] = t + DT
            else:
                eps.append([t, t + DT])
    return eps


def judge(sc: dict, plant: FeederPlant) -> tuple[list[str], dict]:
    log, tag, fails = plant.log, f"controller.sketch ({sc['name']})", []
    fwd, rev = _episodes(log, 1), _episodes(log, 2)
    fwd_s = sum(b - a for a, b in fwd)
    rev_s = sum(b - a for a, b in rev)
    # Outputs are duty averaged over a 0.05 s step, so a direction change inside one step shows both on without any
    # overlap: shoot-through is both on for two steps running, or more than 100 % between them (as the cooler's suite).
    both = [r[1] > 0.05 and r[2] > 0.05 for r in log]
    shoot = [r[0] for i, r in enumerate(log) if both[i] and ((i > 0 and both[i - 1]) or r[1] + r[2] > 1.05)]
    if shoot:
        fails.append(f"{tag}: forward and reverse were both on at {shoot[0]:.2f} s (H-bridge shoot-through)")
    rises = [log[i][0] for i in range(1, len(log)) if log[i][3] > 0 and log[i - 1][3] == 0]
    edges = [2.0] + [x for x in rises if x >= 2.0] + [log[-1][0]]
    gap = max(b - a for a, b in zip(edges, edges[1:]))
    if gap > HEARTBEAT_GAP_S:
        fails.append(f"{tag}: the heartbeat LED went {gap:.1f} s without a blink (at most {HEARTBEAT_GAP_S:g} s, also "
                     "on a low battery and after a jam lock-out)")
    stall_runs = _episodes([r for r in log if r[5]], 1)
    longest_stall = max((b - a for a, b in stall_runs), default=0.0)
    r = {"forward_s": round(fwd_s, 2), "forward_starts": [round(a, 2) for a, _ in fwd],
         "reverse_s": round(rev_s, 2), "heartbeat_gap_s": round(gap, 2), "longest_stall_s": round(longest_stall, 2)}
    lead, kind = sc["lead"], sc["kind"]
    if kind == "none":
        if fwd or rev:
            why = {"quiet_midday": "no feed is due", "dawn_10pct": f"the battery is below {CUTOFF_SOC:.0%}"}.get(
                sc["name"], f"below {SHED_SOC:.0%} only the dawn feed runs")
            fails.append(f"{tag}: the feeder ran {fwd_s:.1f} s forward, {rev_s:.1f} s reverse at {sc['soc']:.0%} battery, "
                         f"but {why}")
        return fails, r
    if not fwd:
        fails.append(f"{tag}: no feed at {sc['soc']:.0%} battery; the feed due {lead:g} s after power-on never ran")
        return fails, r
    duty = sum(row[1] for row in log if row[1] > 0) * DT / fwd_s
    r["forward_duty"] = round(duty, 2)
    if duty < MIN_FEED_DUTY:
        fails.append(f"{tag}: feeder_fwd was on at {duty:.0%} duty on average; drive the feeder fully on for the feed "
                     f"(at least {MIN_FEED_DUTY:.0%}), a slowed motor throws less feed")
    if abs(fwd[0][0] - lead) > START_TOL_S:
        fails.append(f"{tag}: the feed started at {fwd[0][0]:.1f} s, but it was due at {lead:g} s (the clock's minute)")
    if kind == "feed":
        if len(fwd) > 1 or rev:
            fails.append(f"{tag}: the feed ran in {len(fwd)} pieces with {rev_s:.1f} s reverse; one 25 s run expected")
        elif abs(fwd_s - FEED_S) > FEED_TOL_S:
            fails.append(f"{tag}: the feed ran {fwd_s:.1f} s, not {FEED_S:g} +/- {FEED_TOL_S:g} s")
    elif kind == "clump":
        if rev:
            fails.append(f"{tag}: reversed on a {CLUMP_S:g} s clump that cleared; reverse only after "
                         f"{JAM_HOLD_S:g} s of high current")
        elif abs(fwd_s - FEED_S) > FEED_TOL_S + CLUMP_S:
            fails.append(f"{tag}: the feed ran {fwd_s:.1f} s around the clump, not about {FEED_S:g} s")
    else:  # jam
        stall0 = next((row[0] for row in log if row[5]), None)
        if stall0 is None:
            fails.append(f"{tag}: the feeder stopped before it reached the jam 8 s into the feed")
            return fails, r
        if not rev:
            fails.append(f"{tag}: never reversed off the jam (drove into it {longest_stall:.1f} s)")
            return fails, r
        react = rev[0][0] - stall0
        r["reverse_after_stall_s"] = round(react, 2)
        if not JAM_REACT_S[0] <= react <= JAM_REACT_S[1]:
            fails.append(f"{tag}: reversed {react:.2f} s after the stall began; the client asked for "
                         f"{JAM_HOLD_S:g} s of high current first ({JAM_REACT_S[0]:g}-{JAM_REACT_S[1]:g} s)")
        if len(rev) != 1 or not REVERSE_S[0] <= rev_s <= REVERSE_S[1]:
            fails.append(f"{tag}: reversed {len(rev)} time(s) for {rev_s:.1f} s; reverse once for "
                         f"{REVERSE_S[0]:g}-{REVERSE_S[1]:g} s")
        after = [a for a, _ in fwd if a >= rev[0][0]]
        if after:
            fails.append(f"{tag}: drove forward again at {after[0]:.1f} s after the jam; lock out feeding until reset")
    return fails, r


def _sun_w(minute_of_day: float, peak_w: float) -> float:
    h = minute_of_day / 60.0
    if not SUN_UP_H < h < SUN_DOWN_H:
        return 0.0
    span = SUN_DOWN_H - SUN_UP_H
    # a half sine whose area over the day is peak_w x CLEAR_SUN_H
    return peak_w * CLEAR_SUN_H * math.pi / (2 * span) * math.sin(math.pi * (h - SUN_UP_H) / span)


def energy_days(hw: dict, feed_wh: float) -> tuple[list[str], dict]:
    """Minute by minute: four cloudy days from a full battery, then three clear ones."""
    fails, soc, cap = [], 1.0, hw["usable"]
    dawn_socs, low, feeds = [], 1.0, 0
    for day in range(CLOUDY_DAYS + CLEAR_DAYS):
        frac = CLOUDY_FRACTION if day < CLOUDY_DAYS else 1.0
        for minute in range(24 * 60):
            if minute in hw["mins"]:
                if minute == hw["mins"][0] and day < CLOUDY_DAYS:
                    dawn_socs.append(round(soc, 3))
                runs = soc >= CUTOFF_SOC if minute == hw["mins"][0] else soc >= SHED_SOC
                if runs:
                    soc -= feed_wh / cap
                    feeds += 1
            charge = _sun_w(minute, hw["watts_peak"]) * frac * CHARGE_EFF / 60.0
            soc = min(1.0, soc + (charge - hw["standby"] / 60.0) / cap)
            if day < CLOUDY_DAYS:
                low = min(low, soc)
        if day == CLOUDY_DAYS - 1:
            after_cloud = soc
    rep = {"standby_wh_per_day": round(hw["standby"] * 24, 2), "feed_wh": round(feed_wh, 3),
           "clear_day_wh_in": round(hw["watts_peak"] * CLEAR_SUN_H * CHARGE_EFF, 1),
           "dawn_soc_cloudy_days": dawn_socs, "lowest_soc_cloudy": round(low, 3),
           "soc_after_cloudy": round(after_cloud, 3), "soc_after_clear": round(soc, 3), "feeds_in_7_days": feeds}
    if low < ALIVE_SOC:
        fails.append(f"function.battery.usable_wh: over {CLOUDY_DAYS} cloudy days from full the battery falls to "
                     f"{low:.0%}, below {ALIVE_SOC:.0%} (standby {hw['standby']:g} W, {hw['usable']:g} Wh usable, "
                     f"{hw['watts_peak']:g} W panel at {CLOUDY_FRACTION:.0%})")
    missed = [i + 1 for i, s in enumerate(dawn_socs) if s < CUTOFF_SOC]
    if missed:
        fails.append(f"function.battery.usable_wh: the dawn feed is lost on cloudy day(s) {missed}, the battery under "
                     f"{CUTOFF_SOC:.0%} by then ({dawn_socs})")
    if soc < RECOVERED_SOC:
        fails.append(f"function.panel.watts_peak: {CLEAR_DAYS} clear days after the cloud bring the battery back only to "
                     f"{soc:.1%}, not {RECOVERED_SOC:.0%} ({hw['watts_peak']:g} W x {CLEAR_SUN_H:g} sun-hours x "
                     f"{CHARGE_EFF:g} a day against {hw['standby'] * 24:.1f} Wh standby)")
    return fails, rep


def check(design_dir: Path, mj: dict, bom: list) -> tuple[list[str], dict]:
    hw, failures = hardware(mj, bom)
    report: dict = {}
    if hw is None:
        return failures, report
    c = mj.get("controller")
    if not isinstance(c, dict):
        return failures + ["controller: missing (an object with catalog_id, fqbn, sketch and pins)"], report
    cid = str(c.get("catalog_id") or "")
    known = firmware_sim.controller(cid)
    fqbn = c.get("fqbn")
    if known is None or fqbn != known.get("fqbn"):
        return failures + [f"controller.catalog_id: {c.get('catalog_id')!r} with fqbn {fqbn!r} is not a catalogued "
                           f"controller; use one of {sorted(firmware_sim.controllers())} with its matching fqbn"], report
    floor = STANDBY_FLOOR_W.get(cid, 0.5)
    if hw["standby"] < floor:
        failures.append(f"function.standby_w: {hw['standby']:g} W is below the {floor:g} W a {cid} board draws idle "
                        "(its regulator, USB chip and power LED; gammon.com.au/power)")
    pb = mj.get("power_budget") if isinstance(mj.get("power_budget"), dict) else {}
    try:
        pb_wh = _f(pb.get("usable_energy_wh"))
    except (TypeError, ValueError):
        pb_wh = None
    if pb_wh is not None and hw["usable"] > pb_wh * 1.001:
        failures.append(f"function.battery.usable_wh: {hw['usable']:g} Wh is more than power_budget.usable_energy_wh "
                        f"({pb_wh:g} Wh); give one figure")
    full = float(known["analog_full_scale_v"])
    if hw["v_full"] * hw["b_sense"] > full:
        failures.append(f"function.battery.sense_volts_per_volt: a full battery reads {hw['v_full'] * hw['b_sense']:.2f} V, "
                        f"over the controller's {full:g} V analog full scale")
    if hw["amps_stall"] * hw["sense"] > full:
        failures.append(f"function.feeder.sense_volts_per_amp: the stall current reads "
                        f"{hw['amps_stall'] * hw['sense']:.2f} V, over the {full:g} V analog full scale")
    pins = c.get("pins") if isinstance(c.get("pins"), dict) else c
    outputs = {k: _pin(fqbn, pins.get(k)) for k in ("feeder_fwd", "feeder_rev", "heartbeat")}
    analog = {}
    for k in ("battery_sense", "feeder_current"):
        raw = str(pins.get(k) or "").strip().upper()
        if not re.fullmatch(r"A\d{1,2}", raw) or _pin(fqbn, raw) is None:
            failures.append(f"controller.pins.{k}: must be an analog pin such as A0")
        analog[k] = raw
    for k, v in outputs.items():
        if v is None:
            failures.append(f"controller.pins.{k}: missing or not a pin on {fqbn}")
    used = [*outputs.values(), *(_pin(fqbn, a) for a in analog.values())]
    bus = {_pin(fqbn, x) for x in I2C_PINS.get(fqbn, ())}
    if None not in used and len(set(used)) != len(used):
        failures.append("controller.pins: every pin must be distinct")
    elif bus & set(used):
        failures.append(f"controller.pins: {I2C_PINS[fqbn]} are the I2C bus the DS3231 clock is on; use other pins")
    sketch_rel = c.get("sketch")
    sketch = design_dir / str(sketch_rel or "")
    if not isinstance(sketch_rel, str) or not sketch.is_file() or \
            not sketch.resolve().is_relative_to(design_dir.resolve()):
        failures.append(f"controller.sketch: {sketch_rel!r} is not a file inside design/")
    if failures:
        return failures, report

    def one(sc: dict):
        plant = FeederPlant(hw, sc)
        spec = {"sketch": str(sketch), "fqbn": fqbn, "seconds": sc["seconds"], "pins": {}, "rtc": sc["rtc"],
                "plant": {"dt_s": DT, "model": plant, "analog_full_scale_v": full, "outputs": outputs,
                          "analog": analog, "digital": {}}}
        return sc, plant, firmware_sim.simulate(spec, design_dir)

    scs = scenarios(hw)
    report["program"] = {}
    with ThreadPoolExecutor(max_workers=6) as pool:
        results = list(pool.map(one, scs))
    full_runs = []
    for sc, plant, sim in results:
        if not sim.get("ok") or not plant.log:
            failures.append(f"controller.sketch ({sc['name']}): did not run: "
                            f"{'; '.join(map(str, sim.get('problems') or [sim.get('error', 'no log')]))[:400]}")
            report["program"][sc["name"]] = "FAIL (did not run)"
            continue
        sc_fails, r = judge(sc, plant)
        failures.extend(sc_fails)
        report["program"][sc["name"]] = ("pass " if not sc_fails else "FAIL ") + f"{sc['rtc'][11:]} {r}"
        if sc["kind"] == "feed" and sc["soc"] >= 0.9 and not sc_fails:
            full_runs.append(r["forward_s"])
    if failures:
        return failures, report
    feed_wh = max(full_runs) * hw["volts"] * hw["amps_run"] / 3600.0
    e_fails, report["energy"] = energy_days(hw, feed_wh)
    return failures + e_fails, report
