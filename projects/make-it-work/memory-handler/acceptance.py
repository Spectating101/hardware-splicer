"""Acceptance suite for the memory-module handler (Tasker, 8 September 2026, NT$200,000).

    PYTHONPATH=src python projects/make-it-work/memory-handler/acceptance.py <design_dir>

The machine's own firmware runs in a simulated chip (simavr, through HS's firmware_sim). Each axis moves with the
firmware's step pulses and trips its endstop at 0; the client's tester answers the firmware's START line with DONE and
a PASS/FAIL verdict. HS follows every module: where the gripper closes and opens, what is in the socket when a test
starts, whether the latches were opened before a module is pulled out, and where each module ends up. It also checks
that the head never crosses the machine low enough to hit a module, that it goes down only over a station, that the
Z axis can push a module into the socket, that each axis has the torque for the speed the firmware drives it at, and
that the parts and quote fit the client's price. Prints JSON {"ok", "failures", "report"}; exit 0 only when ok.
"""
from __future__ import annotations

import bisect
import json
import sys
from pathlib import Path

from hardware_splicer import firmware_sim, linear_axis

BUDGET_NTD = 200_000
SOCKET_FORCE_MIN_N = 106.8   # DDR4 288-position socket, module mating force max (TE and Amphenol product specs)
FORCE_MARGIN = 1.25
MODULE_L, MODULE_H = 133.35, 31.25   # DDR4 UDIMM length and height, mm (JEDEC MO-309)
SOCKET_L, SOCKET_W = 145.0, 12.0     # DDR4 socket body footprint, mm (typical)
SLOT_PITCH_MIN = 8.0
CLEAR = 2.0
TOL_XY, TOL_Z = 0.5, 0.5
TESTER_S = 0.8
SIM_S = 240.0
SCENARIOS = [
    {"name": "four modules, the second fails", "n": 4, "verdicts": [1, 0, 1, 1], "start": {"x": 0.4, "y": 0.6, "z": 0.3}},
    {"name": "three modules, two fail, axes elsewhere at power-up", "n": 3, "verdicts": [0, 1, 0],
     "start": {"x": 0.9, "y": 0.15, "z": 0.05}},
]
KIT = ("wiring.md", "layout.svg", "frame.md", "test_procedure.md")


def _at(trace: list[list[float]], t: float) -> float:
    i = bisect.bisect_right([p[0] for p in trace], t) - 1
    return trace[max(i, 0)][1]


class World:
    """Where every module is, replayed from the gripper, ejector and tester-start pin changes and the axis traces."""

    def __init__(self, layout: dict, n: int, verdicts: list[int], run: dict):
        self.ax = run["axes"]
        self.stations = [("input", i + 1, *xyz) for i, xyz in enumerate(layout["input_slots"])]
        self.stations += [("socket", 1, *layout["socket"])]
        self.stations += [("output", j + 1, *xyz) for j, xyz in enumerate(layout["output_slots"])]
        self.reject = layout["reject_bin"]
        self.content = {(s[0], s[1]): None for s in self.stations}
        for i in range(n):
            self.content[("input", i + 1)] = i + 1
        self.verdicts, self.k = verdicts, 0
        self.held, self.ejected, self.rejected = None, False, []
        self.tests: dict[int, list[int]] = {}
        self.test_order: list[int] = []
        self.failures: list[str] = []
        self.notes: list[str] = []
        self.last_place = 0.0
        self.run = run

    def pos(self, t: float) -> tuple[float, float, float]:
        return tuple(round(_at(self.ax[a]["trace"], t), 3) for a in ("x", "y", "z"))

    def station(self, x: float, y: float):
        for s in self.stations:
            if abs(x - s[2]) <= TOL_XY and abs(y - s[3]) <= TOL_XY:
                return s
        return None

    def replay(self) -> None:
        pins = self.run["pins"]
        events = [(t, "grip", v) for t, v in pins["gripper"]["states"]]
        events += [(t, "eject", v) for t, v in pins["ejector"]["states"] if v]
        starts = pins["start"]["states"]
        for i, (t, v) in enumerate(starts):
            if v:
                fall = next((tt for tt, vv in starts[i + 1:] if not vv), float("inf"))
                events.append((t, "start", fall))
        for t, kind, v in sorted(events, key=lambda e: e[0]):
            getattr(self, f"_{kind}")(t, v)

    def _grip(self, t: float, level: int) -> None:
        x, y, z = self.pos(t)
        s = self.station(x, y)
        if level:  # closing
            if s and abs(z - s[4]) <= TOL_Z and self.content[(s[0], s[1])] is not None:
                m = self.content[(s[0], s[1])]
                if s[0] == "socket" and not self.ejected:
                    self.failures.append(f"t={t:.2f}s: module {m} pulled out of the socket without opening its latches "
                                         "(raise the ejector pin first)")
                self.held, self.content[(s[0], s[1])] = m, None
            else:
                self.notes.append(f"t={t:.2f}s: gripper closed on nothing at ({x}, {y}, {z})")
            return
        if self.held is None:
            return
        m, self.held = self.held, None
        if s and s[0] == "socket":
            if s[4] - 0.3 <= z <= s[4] + TOL_Z:
                self.content[("socket", 1)], self.ejected = m, False
            else:
                self.failures.append(f"t={t:.2f}s: module {m} released at z={z} over the socket, not seated (seat at "
                                     f"z={s[4]})")
            return
        if s and abs(z - s[4]) <= TOL_Z:
            if self.content[(s[0], s[1])] is None:
                self.content[(s[0], s[1])] = m
                self.last_place = t
            else:
                self.failures.append(f"t={t:.2f}s: module {m} put down on {s[0]} slot {s[1]}, which already holds "
                                     f"module {self.content[(s[0], s[1])]}")
            return
        lo, hi, floor = self.reject["xy_min"], self.reject["xy_max"], self.reject["z_floor"]
        if lo[0] <= x <= hi[0] and lo[1] <= y <= hi[1] and z <= floor:
            self.rejected.append(m)
            self.last_place = t
            return
        self.failures.append(f"t={t:.2f}s: module {m} dropped at ({x}, {y}, {z}), not over any slot, the socket or "
                             "the reject bin")

    def _eject(self, t: float, _v: int) -> None:
        if self.content[("socket", 1)] is not None:
            self.ejected = True

    def _start(self, t: float, fall: float) -> None:
        m = self.content[("socket", 1)]
        finished = fall - t >= TESTER_S + 0.02
        verdict = None
        if finished:
            verdict = self.verdicts[min(self.k, len(self.verdicts) - 1)]
            self.k += 1
        if m is None:
            self.failures.append(f"t={t:.2f}s: tester started with no module seated in the socket"
                                 + (" (the gripper still holds it: release it into the socket first)" if self.held else ""))
            return
        if not finished:
            self.failures.append(f"t={t:.2f}s: START dropped before the tester answered (wait for DONE)")
            return
        self.tests.setdefault(m, []).append(verdict)
        self.test_order.append(m)


def _motion_rules(world: World, layout: dict, travel: dict) -> list[str]:
    """No crossing below the safe height, down only over a station, never past a station's depth, within travel."""
    out = []
    zs = [s[4] for s in world.stations]
    z_safe = min(zs) - MODULE_H - CLEAR
    ztr = world.ax["z"]["trace"]
    for a in ("x", "y"):
        tr = world.ax[a]["trace"]
        for (t0, p0), (t1, p1) in zip(tr, tr[1:]):
            # samples come every 0.1 mm while moving (and once more at the end of the run): a real move between two
            # samples is longer than 0.1 mm; t0 may be long before an idle axis starts, so look at z when it moves
            if abs(p1 - p0) > 0.1 + 1e-6:
                z = max(_at(ztr, t1), _at(ztr, max(t0, t1 - 0.002)))
                if z > z_safe + 0.2:
                    out.append(f"t={t0:.2f}s: {a} moved with the head at z={z:.1f}, below the safe height "
                               f"z={z_safe:.1f} (the lowest module top minus a module's height and {CLEAR:g} mm): the "
                               "module or gripper would hit a module standing in a slot")
                    break
    lo, hi = world.reject["xy_min"], world.reject["xy_max"]
    for (_t0, z0), (t, z) in zip(ztr, ztr[1:]):
        if z <= z_safe + 0.2 or z <= z0 + 0.1 + 1e-6:  # only where the head goes down (power-up and homing are given)
            continue
        x, y = _at(world.ax["x"]["trace"], t), _at(world.ax["y"]["trace"], t)
        s = world.station(x, y)
        in_bin = lo[0] <= x <= hi[0] and lo[1] <= y <= hi[1]
        if s is None and not in_bin:
            out.append(f"t={t:.2f}s: head went down to z={z:.1f} at ({x:.1f}, {y:.1f}), where there is no station")
            break
        if s is not None and z > s[4] + TOL_Z:
            out.append(f"t={t:.2f}s: head went to z={z:.1f} at {s[0]} {s[1]}, past its depth z={s[4]} (crash)")
            break
        if s is None and in_bin and z > world.reject["z_floor"] + TOL_Z:
            out.append(f"t={t:.2f}s: head went to z={z:.1f} in the reject bin, below its floor")
            break
    for a in ("x", "y", "z"):
        span = [p[1] for p in world.ax[a]["trace"]]
        if min(span) < -1.0 or max(span) > float(travel[a]) + 0.1:
            out.append(f"{a} travelled {min(span):.1f} to {max(span):.1f} mm, outside its 0-{travel[a]} mm travel")
    return out


def _speeds(world: World, socket_xyz: list[float]) -> tuple[dict, float]:
    fastest = {}
    for a in ("x", "y", "z"):
        tr = world.ax[a]["trace"]
        best = 0.0
        for (t0, m0), (t1, m1) in zip(tr, tr[1:]):
            if t1 - t0 > 1e-4 and abs(m1 - m0) >= 0.09:
                best = max(best, abs(m1 - m0) / (t1 - t0))
        fastest[a] = best
    ins = 0.0  # Z speed over the last 3 mm into the socket, holding a module
    tr = world.ax["z"]["trace"]
    grip = world.run["pins"]["gripper"]["states"]
    for (t0, m0), (t1, m1) in zip(tr, tr[1:]):
        held = firmware_sim._level_at(grip, t0) == 1
        if held and m1 > m0 and m0 >= socket_xyz[2] - 3 and m1 <= socket_xyz[2] + 0.5 and t1 - t0 > 1e-4:
            x, y = _at(world.ax["x"]["trace"], t0), _at(world.ax["y"]["trace"], t0)
            if abs(x - socket_xyz[0]) <= TOL_XY and abs(y - socket_xyz[1]) <= TOL_XY:
                ins = max(ins, (m1 - m0) / (t1 - t0))
    return fastest, ins


def _static(mj: dict, failures: list[str]) -> tuple[dict, dict, dict] | None:
    fw, lay, drives = mj.get("firmware") or {}, mj.get("layout") or {}, mj.get("drives") or {}
    need = {"firmware.sketch": fw.get("sketch"), "firmware.fqbn": fw.get("fqbn"), "firmware.pins": fw.get("pins"),
            "firmware.axes": fw.get("axes"), "layout.input_slots": lay.get("input_slots"),
            "layout.socket": lay.get("socket"), "layout.output_slots": lay.get("output_slots"),
            "layout.reject_bin": lay.get("reject_bin"), "layout.socket_force_n": lay.get("socket_force_n"),
            "drives": drives}
    missing = [k for k, v in need.items() if not v]
    if missing:
        failures.append("machine.json is missing " + ", ".join(missing))
        return None
    if fw["fqbn"] not in firmware_sim.ARDUINO_PINS:
        failures.append(f"firmware.fqbn must be one of {sorted(firmware_sim.ARDUINO_PINS)}")
        return None
    ports = {}
    for name in ("gripper", "ejector", "tester_start", "tester_done", "tester_pass"):
        port = firmware_sim.arduino_port(fw["fqbn"], fw["pins"].get(name, ""))
        if port is None:
            failures.append(f"firmware.pins.{name}: {fw['pins'].get(name)!r} is not a pin of {fw['fqbn']}")
        ports[name] = port
    axes = {}
    for a in ("x", "y", "z"):
        spec = fw["axes"].get(a) or {}
        row = {k: firmware_sim.arduino_port(fw["fqbn"], spec.get(k, "")) for k in ("step", "dir", "endstop")}
        if None in row.values() or float(spec.get("steps_per_mm") or 0) <= 0 or float(spec.get("travel_mm") or 0) <= 0:
            failures.append(f"firmware.axes.{a} needs step, dir, endstop (pins of {fw['fqbn']}), steps_per_mm, travel_mm")
            continue
        axes[a] = {**row, "steps_per_mm": float(spec["steps_per_mm"]), "travel_mm": float(spec["travel_mm"]),
                   "endstop_active": int(spec.get("endstop_active", 0))}
        d = drives.get(a)
        if not d:
            failures.append(f"drives.{a} is missing (the axis's transmission and motor, for HS's axis sizing)")
            continue
        try:
            tr = d["transmission"]
            per_rev = float(tr["lead_mm"] if tr["kind"] == "screw" else tr["travel_per_rev_mm"])
            spm = int(d["motor"]["steps_per_rev"]) * int(d.get("microsteps", 1)) / per_rev
        except (KeyError, TypeError, ValueError, ZeroDivisionError) as exc:
            failures.append(f"drives.{a} is incomplete for HS's axis sizing ({exc})")
            continue
        if abs(spm - axes[a]["steps_per_mm"]) > 0.01 * spm:
            failures.append(f"axis {a}: firmware says {axes[a]['steps_per_mm']:g} steps/mm but the drive gives "
                            f"{spm:g} (steps/rev x microsteps / travel per rev)")
    used = [p for p in list(ports.values()) + [v for r in axes.values() for k, v in r.items() if k in ("step", "dir", "endstop")] if p]
    if len(used) != len(set(used)):
        failures.append("two signals share one pin")
    try:
        force = float(lay["socket_force_n"])
    except (TypeError, ValueError):
        force = 0.0
    if force < SOCKET_FORCE_MIN_N:
        failures.append(f"layout.socket_force_n {lay.get('socket_force_n')} is below {SOCKET_FORCE_MIN_N} N, the DDR4 "
                        "socket mating force published by TE and Amphenol; give your socket's figure and its source")
    if not lay.get("socket_force_source"):
        failures.append("layout.socket_force_source is missing (where the insertion force comes from)")
    # geometry: slots inside travel, no two stations on top of each other, room above for the safe height
    stations = [("input", p) for p in lay["input_slots"]] + [("socket", lay["socket"])] + [("output", p) for p in lay["output_slots"]]
    if len(lay["input_slots"]) < 4 or len(lay["output_slots"]) < 4:
        failures.append("the trays must hold at least 4 modules each (the test loads 4)")
    for kind, p in stations:
        if len(p) != 3:
            failures.append(f"{kind} position {p} must be [x, y, z]")
            return None
        for a, v in zip("xyz", p):
            if a in axes and not 0 <= float(v) <= axes[a]["travel_mm"]:
                failures.append(f"{kind} at {p}: {a}={v} is outside the axis's 0-{axes[a]['travel_mm']:g} mm travel")
    if min(float(p[2]) for _, p in stations) < MODULE_H + CLEAR:
        failures.append(f"a station's z is under {MODULE_H + CLEAR:g} mm: the head cannot lift a module clear of the "
                        "others (z=0 is the top of Z's travel, increasing downward)")
    for i, (ka, pa) in enumerate(stations):
        for kb, pb in stations[i + 1:]:
            wide = SOCKET_L if "socket" in (ka, kb) else MODULE_L
            deep = SOCKET_W if "socket" in (ka, kb) else SLOT_PITCH_MIN
            if abs(pa[0] - pb[0]) < wide and abs(pa[1] - pb[1]) < deep:
                failures.append(f"{ka} at {pa} and {kb} at {pb} overlap (modules lie along x: {MODULE_L} mm long; "
                                f"slots at least {SLOT_PITCH_MIN:g} mm apart in y, the socket {SOCKET_W:g} mm wide)")
    rb = lay["reject_bin"]
    try:
        (x0, y0), (x1, y1), zf = rb["xy_min"], rb["xy_max"], float(rb["z_floor"])
        if x1 - x0 < MODULE_L + 10 or y1 - y0 < 40:
            failures.append("the reject bin must be at least 143 mm x 40 mm to catch a module")
        for kind, p in stations:
            if x0 - MODULE_L / 2 < p[0] < x1 + MODULE_L / 2 and y0 - 5 < p[1] < y1 + 5:
                failures.append(f"{kind} at {p} overlaps the reject bin")
    except (KeyError, TypeError, ValueError):
        failures.append("layout.reject_bin must be {xy_min: [x, y], xy_max: [x, y], z_floor: z}")
    return ports, axes, lay


def run(design_dir: Path) -> dict:
    design_dir = Path(design_dir)
    failures, notes, report = [], [], {"scenarios": {}}
    try:
        mj = json.loads((design_dir / "machine.json").read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {"ok": False, "failures": ["missing machine.json"]}
    except json.JSONDecodeError as exc:
        return {"ok": False, "failures": [f"machine.json does not parse: {exc}"]}
    parsed = _static(mj, failures)
    if parsed is None or failures:
        return {"ok": False, "failures": failures, "report": report}
    ports, axes, lay = parsed
    fw = mj["firmware"]
    sketch = design_dir / fw["sketch"]
    if not sketch.is_file():
        return {"ok": False, "failures": [f"firmware sketch {fw['sketch']} not found in design/"], "report": report}
    speeds = {a: 0.0 for a in "xyz"}
    insertion = 0.0
    per_module = []
    for sc in SCENARIOS:
        spec = {"sketch": str(sketch), "fqbn": fw["fqbn"], "seconds": SIM_S, "keep_run": True,
                "script": [[0.5, f"RUN {sc['n']}"]],
                "pins": {"gripper": ports["gripper"], "ejector": ports["ejector"], "start": ports["tester_start"]},
                "axes": {a: {"step": r["step"], "dir": r["dir"], "steps_per_mm": r["steps_per_mm"],
                             "start_mm": round(sc["start"][a] * r["travel_mm"], 2), "endstop": r["endstop"],
                             "endstop_at_mm": 0, "endstop_active": r["endstop_active"]} for a, r in axes.items()},
                "reactions": [{"in": ports["tester_pass"], "out": ports["tester_start"], "delay_s": TESTER_S,
                               "values": sc["verdicts"]},
                              {"in": ports["tester_done"], "out": ports["tester_start"], "delay_s": TESTER_S + 0.02,
                               "values": [1]}]}
        sim = firmware_sim.simulate(spec, design_dir)
        if "run" not in sim:
            failures.append(f"{sc['name']}: firmware did not run: {'; '.join(sim.get('problems', []))[:400]}")
            report["scenarios"][sc["name"]] = "FAIL"
            continue
        if any(sim["run"]["axes"][a].get("trace_capped") for a in "xyz"):
            notes.append(f"{sc['name']}: an axis trace was capped; positions late in the run are approximate")
        world = World(lay, sc["n"], sc["verdicts"], sim["run"])
        world.replay()
        fails = list(world.failures) + _motion_rules(world, lay, {a: axes[a]["travel_mm"] for a in axes})
        passes = [m for m in world.test_order if world.tests[m][0] == 1]
        for m in range(1, sc["n"] + 1):
            got = world.tests.get(m, [])
            if not got:
                fails.append(f"module {m} was never tested")
                continue
            if len(got) > 1:
                fails.append(f"module {m} was tested {len(got)} times")
            want_pass = got[0] == 1
            where = next((k for k, v in world.content.items() if v == m), None)
            if want_pass:
                slot = passes.index(m) + 1 if m in passes else None
                if where != ("output", slot):
                    fails.append(f"module {m} passed and should be in output slot {slot}; it is "
                                 f"{'in ' + ' '.join(map(str, where)) if where else ('in the reject bin' if m in world.rejected else 'lost or held')}")
            elif m not in world.rejected:
                fails.append(f"module {m} failed and should be in the reject bin; it is "
                             f"{'in ' + ' '.join(map(str, where)) if where else 'lost or still held'}")
        if world.held is not None:
            fails.append(f"the gripper still holds module {world.held} at the end of the run")
        failures += [f"{sc['name']}: {f}" for f in fails]
        notes += [f"{sc['name']}: {n}" for n in world.notes[:5]]
        report["scenarios"][sc["name"]] = "pass" if not fails else "FAIL"
        if world.last_place:
            per_module.append(round((world.last_place - 0.5) / sc["n"], 1))
        fast, ins = _speeds(world, lay["socket"])
        speeds = {a: max(speeds[a], fast[a]) for a in "xyz"}
        insertion = max(insertion, ins)
    report["seconds_per_module"] = per_module
    report["fastest_mm_s"] = {a: round(v, 1) for a, v in speeds.items()}
    report["insertion_mm_s"] = round(insertion, 2)

    # drives: torque for the speeds the firmware uses, and the push into the socket
    force_need = FORCE_MARGIN * float(lay["socket_force_n"])
    sizing = {}
    for a in "xyz":
        d = dict(mj["drives"][a])
        if speeds[a] > 0:
            d["max_step_rate_hz"] = speeds[a] * axes[a]["steps_per_mm"]
        try:
            res = linear_axis.size(d)
        except (KeyError, TypeError, ValueError) as exc:
            failures.append(f"drives.{a}: HS's axis sizing cannot read it ({exc})")
            continue
        sizing[a] = {"force_full_current_n": res["force_at_full_current_n"], "top_speed": res.get("top_speed")}
        failures += [f"drives.{a}: {p}" for p in res["problems"]]
        margin = (res.get("top_speed") or {}).get("torque_margin")
        if margin is not None and margin < 2:
            failures.append(f"drives.{a}: at {speeds[a]:.0f} mm/s, the fastest the firmware drives it, the motor has "
                            f"{margin:.1f}x the torque its working force needs (under 2x it can lose steps)")
        if a == "z":
            dz = dict(mj["drives"]["z"], working_force_n=force_need)
            if insertion > 0:
                dz["max_step_rate_hz"] = insertion * axes["z"]["steps_per_mm"]
            rz = linear_axis.size(dz)
            set_force = rz["force_at_full_current_n"]
            if dz.get("driver_current_a"):
                k = min(float(dz["driver_current_a"]) / rz["full_current_a"], 1.0)
                set_force = rz["force_at_full_current_n"] * k
            sizing["z"]["force_at_set_current_n"] = round(set_force, 1)
            if set_force < force_need:
                failures.append(f"drives.z pushes {set_force:.0f} N at its driver current; seating the module needs "
                                f"{force_need:.0f} N ({FORCE_MARGIN}x the socket's {float(lay['socket_force_n']):g} N)")
            ins_margin = (rz.get("top_speed") or {}).get("torque_margin")
            if ins_margin is not None and ins_margin < 1:
                failures.append(f"drives.z: going into the socket at {insertion:.1f} mm/s the motor has only "
                                f"{ins_margin:.2f}x the torque for {force_need:.0f} N at its driver current (slow the last 3 mm, raise "
                                "the current within the motor's rating, or gear the axis down)")
    report["drives"] = sizing

    # money
    bom = mj.get("bom") or []
    total = 0.0
    for i, line in enumerate(bom):
        try:
            total += float(line["qty"]) * float(line["unit_price_ntd"])
        except (KeyError, TypeError, ValueError):
            failures.append(f"bom line {i + 1} needs qty and unit_price_ntd")
        if not (line.get("source") or line.get("supplier")):
            failures.append(f"bom line {i + 1} ({line.get('part', '?')}) has no Taiwan source")
    quote = float((mj.get("quote") or {}).get("total_ntd") or 0)
    report.update(parts_ntd=round(total), quote_ntd=round(quote))
    if not bom:
        failures.append("bom is empty")
    if quote <= 0 or quote > BUDGET_NTD:
        failures.append(f"quote.total_ntd is {quote:.0f}; it must be above 0 and within the client's NT${BUDGET_NTD:,}")
    elif total > quote:
        failures.append(f"parts NT${total:,.0f} exceed the quote NT${quote:,.0f}")

    for name in KIT:
        p = design_dir / name
        if not p.is_file() or p.stat().st_size < 400:
            failures.append(f"build kit: {name} is missing or nearly empty")
    try:
        from xml.etree import ElementTree
        ElementTree.parse(design_dir / "layout.svg")
    except Exception:  # noqa: BLE001 - any parse failure is the same finding
        if (design_dir / "layout.svg").is_file():
            failures.append("build kit: layout.svg does not parse as SVG")
    return {"ok": not failures, "failures": failures, "notes": notes[:20], "report": report}


if __name__ == "__main__":
    result = run(Path(sys.argv[1]))
    print(json.dumps(result, ensure_ascii=False, indent=1))
    sys.exit(0 if result["ok"] else 1)
