"""Acceptance suite for the horizontal three-axis pick-and-place arm, salvage first (Tasker, 23 February 2026,
NT$100,000): the planar-arm suite plus HS's salvage rules.

    PYTHONPATH=src python projects/make-it-work/planar-arm-salvage/acceptance.py <design_dir>

The arm's program runs in a simulated ATmega2560 (firmware_sim, simavr): each joint follows its step pulses and trips
its homing switch at the low end of its range. HS rebuilds the arm's pose every 10 ms from the joint traces and the
design's link lengths, follows the six parts from input nests to output nests by the gripper's changes, checks the arm
against the column at every moment, and checks the joints' speeds and accelerations against what the design claims.
From the design's numbers it checks each joint's torque at speed (linear_axis's stepper model) against the inertia it
must accelerate, the bearings' moment, the grip point's repeatability, and the price. Salvaged lines must name a real
donor part and pass the salvage fit check; bought lines a donor could supply must say why not; a salvaged stepper is
taken at its worst (SALVAGED_STEPPER) until measured. Prints JSON {"ok", "failures",
"report"}; exit 0 only when ok.
"""
from __future__ import annotations

import bisect
import json
import math
import sys
from pathlib import Path

from hardware_splicer import firmware_sim, linear_axis, salvage_spec
from hardware_splicer.salvage_fit import check_salvaged_geometry

LABOUR_RATE_NTD = 600
LABOUR_HOURS = 40
# Salvage costs labour too: stripping each donor, and the first tests on each salvaged line.
TEARDOWN_H_PER_DONOR = 2.0
FIRST_TEST_H_PER_LINE = 0.5
BUDGET_NTD = 100_000
G = 9.81
PART_KG = 0.8
PART_L, PART_W = 50.0, 30.0
XS = [200.0, 250.0, 300.0, 350.0, 400.0, 450.0]
INPUTS = [(x, -230.0, 0.0) for x in XS]
OUTPUTS = [(x, 230.0, 90.0) for x in XS]
POST = (430.0, 0.0, 40.0)
TOL_MM, TOL_DEG = 0.5, 1.0
GRIP_S = 0.25
CYCLE_S = 90.0
# Friction and stepper resonance are not simulated, so the simulated cycle must leave this much of the client's 90 s.
CYCLE_MARGIN = 0.05
RUN_AT = 0.5
SIM_S = 120.0
STEP_S = 0.01
REPEAT_MM = 0.1
TORQUE_MARGIN = 2.0
BEARING_SHARE = 0.5
SLACK = 1.3
SWITCH_DEG = 5.0
STARTS = [("start folded to the input side", (-80.0, 90.0, 0.0)), ("start reaching over the column side", (60.0, -90.0, 0.0))]
KIT = ("wiring.md", "layout.svg", "frame.md", "test_procedure.md")
# An unmeasured donor stepper, at its worst: no more torque or current than this, no less inductance.
SALVAGED_STEPPER = {"holding_torque_nm": 0.30, "inductance_mh": 4.0}
CATALOGUE = Path(salvage_spec.__file__).resolve().parent / "data" / "junk_devices.json"
FLOORS = {"link1": 0.2, "elbow": 0.6, "link2": 0.2, "wrist": 0.5, "gripper": 0.1}


def _interp(trace: list[list[float]], t: float) -> float:
    ts = [p[0] for p in trace]
    i = bisect.bisect_right(ts, t) - 1
    if i < 0:
        return trace[0][1]
    if i >= len(trace) - 1:
        return trace[-1][1]
    (t0, a0), (t1, a1) = trace[i], trace[i + 1]
    return a0 + (a1 - a0) * (t - t0) / (t1 - t0) if t1 > t0 else a1


def fk(arm: dict, th: tuple[float, float, float]) -> tuple:
    l1, l2, l3 = arm["L1_mm"], arm["L2_mm"], arm["L3_mm"]
    a1 = math.radians(th[0])
    a12 = a1 + math.radians(th[1])
    a123 = a12 + math.radians(th[2])
    e = (l1 * math.cos(a1), l1 * math.sin(a1))
    w = (e[0] + l2 * math.cos(a12), e[1] + l2 * math.sin(a12))
    tip = (w[0] + l3 * math.cos(a123), w[1] + l3 * math.sin(a123))
    return e, w, tip, (th[0] + th[1] + th[2]) % 360.0


def _seg_dist(p, a, b) -> float:
    ax, ay = b[0] - a[0], b[1] - a[1]
    L2 = ax * ax + ay * ay
    u = 0.0 if L2 == 0 else max(0.0, min(1.0, ((p[0] - a[0]) * ax + (p[1] - a[1]) * ay) / L2))
    return math.hypot(a[0] + u * ax - p[0], a[1] + u * ay - p[1])


def _ang(a: float, b: float) -> float:
    return abs((a - b + 180.0) % 360.0 - 180.0)


def replay(arm: dict, joints: dict, run: dict) -> tuple[list[str], dict]:
    tr = [run["axes"][j]["trace"] for j in ("j1", "j2", "j3")]
    pose = lambda t: fk(arm, tuple(_interp(x, t) for x in tr))
    fails: list[str] = []
    # column and range, every 10 ms
    post, r = (POST[0], POST[1]), POST[2]
    halves = (arm["link1_width_mm"] / 2, arm["link2_width_mm"] / 2, arm["tool_width_mm"] / 2)
    worst = float("inf")
    hit = None
    end = max(x[-1][0] for x in tr)
    t = 0.0
    while t <= end:
        e, w, tip, _ = pose(t)
        for (a, b), h, name in zip((((0.0, 0.0), e), (e, w), (w, tip)), halves, ("link 1", "link 2", "the tool")):
            c = _seg_dist(post, a, b) - h - r
            if c < worst:
                worst = c
            if c < 0 and hit is None:
                hit = f"t={t:.2f}s: {name} enters the column (overlap {-c:.1f} mm)"
        t += STEP_S
    if hit:
        fails.append(hit)
    for k, j in enumerate(("j1", "j2", "j3")):
        lo, hi = min(p[1] for p in tr[k]), max(p[1] for p in tr[k])
        if lo < joints[j]["min_deg"] - 0.5 or hi > joints[j]["max_deg"] + 0.5:
            fails.append(f"{j} leaves its range: {lo:.1f} to {hi:.1f} deg against {joints[j]['min_deg']} to "
                         f"{joints[j]['max_deg']}")
    # speeds and accelerations from the traces (points every 0.1 deg)
    peaks, accs = {}, {}
    for k, j in enumerate(("j1", "j2", "j3")):
        pts = tr[k]
        v = []
        for (t0, a0), (t1, a1) in zip(pts, pts[1:]):
            if t1 - t0 > 0.2:
                v.append(None)
            elif t1 > t0:
                v.append(((t0 + t1) / 2, abs(a1 - a0) / (t1 - t0)))
        peaks[j] = max((x[1] for x in v if x), default=0.0)
        best = 0.0
        run_v = [x for x in v]
        for i, x in enumerate(run_v):
            if not x:
                continue
            for y in run_v[i + 1:]:
                if not y:
                    break
                if y[0] - x[0] >= 0.05:
                    best = max(best, (y[1] - x[1]) / (y[0] - x[0]))
                    break
        accs[j] = best
        if peaks[j] > joints[j]["max_deg_s"] * 1.05:
            fails.append(f"{j} turns at {peaks[j]:.0f} deg/s, over its max_deg_s {joints[j]['max_deg_s']}")
        if best > joints[j]["accel_deg_s2"] * SLACK:
            fails.append(f"{j} speeds up at {best:.0f} deg/s2, over its accel_deg_s2 {joints[j]['accel_deg_s2']} "
                         f"(+{SLACK - 1:.0%})")
    # parts, by the gripper's changes
    grip = run["pins"]["grip"]["states"]
    parts_in = {k: k for k in range(6)}
    out_of = {}
    held, last_place = None, None
    for tg, val in grip:
        e, w, tip, hd = pose(tg)
        for k, x in enumerate(tr):
            a0 = _interp(x, tg)
            moved = [p for p in x if tg < p[0] < tg + GRIP_S and abs(p[1] - a0) > 0.05]
            if moved:
                fails.append(f"t={tg:.2f}s: j{k + 1} moves within {GRIP_S} s of the gripper changing")
                break
        if val == 1:
            if held is not None:
                fails.append(f"t={tg:.2f}s: the gripper closes again while holding part {held + 1}")
                continue
            near = [k for k, (x, y, h) in enumerate(INPUTS)
                    if math.hypot(tip[0] - x, tip[1] - y) <= TOL_MM and _ang(hd, h) <= TOL_DEG and parts_in.get(k) is not None]
            if not near:
                fails.append(f"t={tg:.2f}s: the gripper closes at ({tip[0]:.1f}, {tip[1]:.1f}) heading {hd:.1f} deg, not "
                             f"on a part (nests at y=-230, heading 0, within {TOL_MM} mm and {TOL_DEG} deg)")
                continue
            held = parts_in.pop(near[0])
        else:
            if held is None:
                continue
            near = [k for k, (x, y, h) in enumerate(OUTPUTS)
                    if math.hypot(tip[0] - x, tip[1] - y) <= TOL_MM and _ang(hd, h) <= TOL_DEG and k not in out_of]
            if not near:
                fails.append(f"t={tg:.2f}s: part {held + 1} is dropped at ({tip[0]:.1f}, {tip[1]:.1f}) heading {hd:.1f} deg, "
                             f"not over an empty output nest at heading 90")
            else:
                out_of[near[0]] = held
                if near[0] != held:
                    fails.append(f"part {held + 1} is put in output nest {near[0] + 1}")
                last_place = tg
            held = None
    missing = [k + 1 for k in range(6) if k not in out_of.values()]
    if missing:
        fails.append(f"parts {missing} never reach their output nests")
    elif last_place is not None and last_place - RUN_AT > CYCLE_S * (1 - CYCLE_MARGIN):
        fails.append(f"the last part is placed {last_place - RUN_AT:.1f} s after RUN, over {CYCLE_S * (1 - CYCLE_MARGIN):g} s "
                     f"(the client's {CYCLE_S:g} s less a {CYCLE_MARGIN:.0%} margin for unsimulated friction and resonance)")
    return fails, {"cycle_s": round(last_place - RUN_AT, 1) if last_place else None,
                   "column_clearance_mm": round(worst, 1), "peak_deg_s": {j: round(v, 1) for j, v in peaks.items()},
                   "accel_deg_s2": {j: round(v) for j, v in accs.items()}}


def dynamics(arm: dict, joints: dict, failures: list[str], report: dict) -> None:
    m = arm["masses_kg"]
    for k, floor in FLOORS.items():
        if float(m.get(k, 0)) < floor:
            failures.append(f"arm.masses_kg.{k} {m.get(k)} is implausibly light (at least {floor} kg)")
    l1, l2, l3 = (arm[k] / 1000.0 for k in ("L1_mm", "L2_mm", "L3_mm"))
    m1, me, m2, mw, mg, mp = (float(m["link1"]), float(m["elbow"]), float(m["link2"]), float(m["wrist"]),
                              float(m["gripper"]), PART_KG)
    rod = lambda mass, L, r: mass * (L * L / 12 + r * r)
    inertia = {
        "j1": rod(m1, l1, l1 / 2) + me * l1 ** 2 + rod(m2, l2, l1 + l2 / 2) + mw * (l1 + l2) ** 2
        + rod(mg, l3, l1 + l2 + l3 / 2) + mp * (l1 + l2 + l3) ** 2,
        "j2": rod(m2, l2, l2 / 2) + mw * l2 ** 2 + rod(mg, l3, l2 + l3 / 2) + mp * (l2 + l3) ** 2,
        "j3": rod(mg, l3, l3 / 2) + mp * (l3 ** 2 + (0.05 ** 2 + 0.03 ** 2) / 12),
    }
    moments = {"j1": G * (m1 * l1 / 2 + me * l1 + m2 * (l1 + l2 / 2) + mw * (l1 + l2) + mg * (l1 + l2 + l3 / 2)
                          + mp * (l1 + l2 + l3)),
               "j2": G * (m2 * l2 / 2 + mw * l2 + mg * (l2 + l3 / 2) + mp * (l2 + l3))}
    levers = {"j1": (l1 + l2 + l3) * 1000, "j2": (l2 + l3) * 1000, "j3": l3 * 1000}
    tip = 0.0
    report["joints"] = {}
    for j, jt in joints.items():
        mot, red = jt["motor"], jt["reducer"]
        steps_rev = float(mot.get("steps_per_rev", 200))
        ratio, eff = float(jt["ratio"]), float(red["efficiency"])
        need = inertia[j] * math.radians(float(jt["accel_deg_s2"])) * 1.1  # 10% for friction
        f_full = float(jt["max_deg_s"]) / 360.0 * ratio * steps_rev
        avail = linear_axis.available_torque(mot, float(jt["driver_current_a"]), f_full, float(jt.get("supply_v") or 0))
        out = avail["torque_nm"] * ratio * eff
        row = {"inertia_kgm2": round(inertia[j], 4), "torque_needed_nm": round(need, 3), "torque_at_speed_nm": round(out, 2),
               "basis": avail["basis"]}
        if out < TORQUE_MARGIN * need:
            failures.append(f"{j}: {out:.2f} N m at {jt['max_deg_s']} deg/s through the reducer, under "
                            f"{TORQUE_MARGIN:g} x the {need:.2f} N m needed to accelerate {inertia[j]:.3f} kg m2 at "
                            f"{jt['accel_deg_s2']} deg/s2 ({avail['basis']})")
        if need > float(red["rated_torque_nm"]):
            failures.append(f"{j}: needs {need:.2f} N m, over the reducer's rated {red['rated_torque_nm']} N m")
        if not red.get("source"):
            failures.append(f"{j}.reducer.source is missing (the maker's ratings, from where)")
        if j in moments:
            b = jt.get("bearing") or {}
            row["bearing_moment_nm"] = round(moments[j], 1)
            if float(b.get("moment_rating_nm") or 0) * BEARING_SHARE < moments[j] or not b.get("source"):
                failures.append(f"{j}: the arm's overhang puts {moments[j]:.1f} N m on its bearing; give a bearing "
                                f"rated at least {moments[j] / BEARING_SHARE:.0f} N m (bearing.moment_rating_nm, source)")
        step_arcsec = 360 * 3600 / (steps_rev * float(jt["microsteps"]) * ratio)
        err = float(red["repeatability_arcsec"]) + step_arcsec / 2
        tip += levers[j] * math.radians(err / 3600)
        row["step_arcsec"] = round(step_arcsec, 1)
        report["joints"][j] = row
    report["repeatability_mm"] = round(tip, 3)
    if tip > REPEAT_MM:
        failures.append(f"grip point repeatability {tip:.3f} mm (lever arm x (reducer repeatability + half a step), "
                        f"summed), over {REPEAT_MM} mm")


def catalogue() -> dict:
    return json.loads(CATALOGUE.read_text(encoding="utf-8"))


def salvaged_motors(joints: dict, bom: list, cat: dict, failures: list[str]) -> None:
    """Hold a salvaged stepper to its worst case before the torque check reads it."""
    by_number = {str(l.get("part_number")): (i, l) for i, l in enumerate(bom) if isinstance(l, dict)}
    worst = salvage_spec.worst_case_params(bom, cat)
    for j, jt in joints.items():
        mot = jt["motor"]
        hit = by_number.get(str(mot.get("part_number")))
        if hit is None:
            failures.append(f"{j}.motor.part_number must name its parts-list line")
            continue
        idx, line = hit
        if str(line.get("origin") or "").lower() != "salvaged":
            continue
        params = (worst.get(idx) or {}).get("params") or {}
        if "i_phase_a" not in params:
            failures.append(f"{j}: salvaged motor line {line.get('part_number')} is not a donor stepper with a phase "
                            "current (provides a stepper_linear part with i_phase_a)")
            continue
        if float(mot.get("holding_torque_nm") or 0) > SALVAGED_STEPPER["holding_torque_nm"]:
            failures.append(f"{j}: a salvaged stepper is taken at no more than {SALVAGED_STEPPER['holding_torque_nm']} N m "
                            f"holding torque until measured, not {mot.get('holding_torque_nm')}")
        if float(mot.get("rated_current_a") or 0) > params["i_phase_a"]:
            failures.append(f"{j}: a salvaged stepper is rated at no more than the donor's lowest phase current "
                            f"{params['i_phase_a']} A, not {mot.get('rated_current_a')}")
        if float(mot.get("inductance_mh") or 0) < SALVAGED_STEPPER["inductance_mh"]:
            failures.append(f"{j}: a salvaged stepper is taken at no less than {SALVAGED_STEPPER['inductance_mh']} mH "
                            f"inductance until measured, not {mot.get('inductance_mh')}")


def check_salvage(mj: dict, design_dir: Path, failures: list[str], report: dict) -> None:
    bom = mj.get("bom") or []
    cat = catalogue()
    failures += salvage_spec.check_salvaged_bom(bom, cat)
    failures.extend(check_salvaged_geometry(design_dir, bom, cat))
    failures += salvage_spec.check_bought_lines(bom, cat)
    proc = design_dir / "test_procedure.md"
    failures += salvage_spec.check_first_tests(bom, cat, proc.read_text(encoding="utf-8") if proc.is_file() else "")
    try:
        salvaged_motors(mj["joints"], bom, cat, failures)
    except (KeyError, TypeError, AttributeError, ValueError) as exc:
        failures.append(f"joints: each needs a motor with part_number ({exc})")
    share = salvage_spec.salvage_share(bom, cat)
    report["salvage"] = {"salvaged_lines": sum(1 for l in bom if isinstance(l, dict)
                                               and str(l.get("origin") or "").lower() == "salvaged"),
                         "total_lines": len(bom), "donor_units": share["donor_units"]}


def run(design_dir: Path) -> dict:
    design_dir = Path(design_dir)
    failures, notes, report = [], [], {"scenarios": {}}
    try:
        mj = json.loads((design_dir / "machine.json").read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {"ok": False, "failures": ["missing machine.json"]}
    except json.JSONDecodeError as exc:
        return {"ok": False, "failures": [f"machine.json does not parse: {exc}"]}
    try:
        arm, joints, ctl = mj["arm"], mj["joints"], mj["controller"]
        for k in ("L1_mm", "L2_mm", "L3_mm", "link1_width_mm", "link2_width_mm", "tool_width_mm"):
            arm[k] = float(arm[k])
        ports = {}
        for j in ("j1", "j2", "j3"):
            jt = joints[j]
            for k in ("min_deg", "max_deg", "max_deg_s", "accel_deg_s2"):
                jt[k] = float(jt[k])
            ports[j] = {p: firmware_sim.arduino_port("arduino:avr:mega", jt[p]) for p in ("step", "dir", "endstop")}
        grip = firmware_sim.arduino_port("arduino:avr:mega", ctl["gripper"])
        dynamics(arm, joints, failures, report)
    except (KeyError, TypeError, ValueError) as exc:
        return {"ok": False, "failures": [f"machine.json: arm, joints j1-j3 and controller as the brief gives them ({exc})"]}
    if min(arm["link1_width_mm"], arm["link2_width_mm"], arm["tool_width_mm"]) < 25:
        failures.append("link and tool widths under 25 mm are not credible for these loads")
    used = [p for j in ports.values() for p in j.values()] + [grip]
    if None in used or len(set(used)) != len(used):
        failures.append("controller and joint pins must be distinct Arduino Mega pins")
        return {"ok": False, "failures": failures, "report": report}
    sketch = design_dir / str(ctl.get("sketch", ""))
    if ctl.get("fqbn") != "arduino:avr:mega" or not sketch.is_file():
        failures.append("controller: fqbn arduino:avr:mega and a sketch that exists in design/")
        return {"ok": False, "failures": failures, "report": report}
    for name, start in STARTS:
        bad = [f"j{k + 1}" for k, j in enumerate(("j1", "j2", "j3"))
               if not joints[j]["min_deg"] + 1 <= start[k] <= joints[j]["max_deg"] - 1]
        if bad:
            failures.append(f"{name}: the start pose {start} is outside the range of {', '.join(bad)}")
            continue
        axes = {}
        for k, j in enumerate(("j1", "j2", "j3")):
            jt = joints[j]
            spd = float(jt["motor"].get("steps_per_rev", 200)) * float(jt["microsteps"]) * float(jt["ratio"]) / 360.0
            axes[j] = {"step": ports[j]["step"], "dir": ports[j]["dir"], "steps_per_mm": spd, "start_mm": start[k],
                       "endstop": ports[j]["endstop"], "endstop_at_mm": jt["min_deg"] + SWITCH_DEG,
                       "endstop_active": int(jt.get("endstop_active", 0))}
        spec = {"sketch": str(sketch), "fqbn": "arduino:avr:mega", "seconds": SIM_S, "keep_run": True,
                "script": [[RUN_AT, "RUN"]], "pins": {"grip": grip}, "axes": axes}
        sim = firmware_sim.simulate(spec, design_dir)
        if "run" not in sim:
            failures.append(f"{name}: the program did not run: {'; '.join(sim.get('problems', []))[:400]}")
            report["scenarios"][name] = "FAIL"
            continue
        if any(sim["run"]["axes"][j].get("trace_capped") for j in axes):
            notes.append(f"{name}: a joint trace was capped; late positions are approximate")
        fails, rep = replay(arm, joints, sim["run"])
        failures += [f"{name}: {f}" for f in fails]
        report["scenarios"][name] = ("pass" if not fails else "FAIL") + f" {rep}"
    bom = mj.get("bom") or []
    total = 0.0
    for i, line in enumerate(bom):
        try:
            total += float(line["qty"]) * float(line["unit_price_ntd"])
        except (KeyError, TypeError, ValueError):
            failures.append(f"bom line {i + 1} needs qty and unit_price_ntd")
        if not line.get("source") and str(line.get("origin") or "").lower() != "salvaged":
            failures.append(f"bom line {i + 1} ({line.get('part', '?')}) has no Taiwan source")
    q = float((mj.get("quote") or {}).get("total_ntd") or 0)
    donors = salvage_spec.salvage_share(bom, catalogue())["donor_units"] if bom else 0
    salvaged = sum(1 for l in bom if isinstance(l, dict) and str(l.get("origin") or "").lower() == "salvaged")
    hours = LABOUR_HOURS + TEARDOWN_H_PER_DONOR * donors + FIRST_TEST_H_PER_LINE * salvaged
    report.update(parts_ntd=round(total), quote_ntd=round(q), labour_hours_min=hours)
    if not bom:
        failures.append("bom is empty")
    if q <= 0 or q > BUDGET_NTD:
        failures.append(f"quote.total_ntd is {q:.0f}; it must be above 0 and within NT${BUDGET_NTD:,}")
    elif total > q:
        failures.append(f"parts NT${total:,.0f} exceed the quote NT${q:,.0f}")
    elif q - total < LABOUR_RATE_NTD * hours:
        failures.append(f"the quote leaves NT${q - total:,.0f} over the parts for labour; assembly, programming and commissioning take at least "
                        f"{LABOUR_HOURS} h, plus {hours - LABOUR_HOURS:g} h to strip {donors} donor(s) and first-test {salvaged} salvaged "
                        f"line(s), at NT${LABOUR_RATE_NTD}/h (NT${LABOUR_RATE_NTD * hours:,.0f})")
    check_salvage(mj, design_dir, failures, report)
    for name in KIT:
        p = design_dir / name
        if not p.is_file() or p.stat().st_size < 400:
            failures.append(f"build kit: {name} is missing or nearly empty")
    return {"ok": not failures, "failures": failures, "notes": notes, "report": report}


if __name__ == "__main__":
    result = run(Path(sys.argv[1]))
    print(json.dumps(result, ensure_ascii=False, indent=1))
    sys.exit(0 if result["ok"] else 1)
