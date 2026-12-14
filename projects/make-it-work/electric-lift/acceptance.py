"""Acceptance suite for the 2-tonne electric lifting mechanism (Tasker, 20 September 2026, NT$1,500,000).

    PYTHONPATH=src python projects/make-it-work/electric-lift/acceptance.py <design_dir>

Mechanics with HS's sizing modules: the screw drive (screw_drive: buckling, whirl, nut, gear motor, brake, stopping),
the mast from its real section (steel_section) under the 1 m cantilever, the carriage guides and the base anchors.
Control in ngspice (circuit_acceptance): the design's control circuit, built from HS's world parts, on a 3-phase
220 V 60 Hz supply with the motor and the brake coil attached by the bench, through up, down, limits, over-travel,
emergency stop and power loss. Prints JSON {"ok", "failures", "report"}; exit 0 only when ok.
"""
from __future__ import annotations

import json
import math
import re
import sys
from pathlib import Path

from hardware_splicer import circuit_acceptance as ca
from hardware_splicer import screw_drive, steel_section

BUDGET_NTD = 1_500_000
PAYLOAD_KG = 2000.0
OFFSET_MM = 1000.0
STROKE_MM = 2000.0
SPEED_MAX = 20.0
G = 9.81
LOAD_FACTOR = 1.2           # dynamic and uncertainty factor on the hanging load for structure
STRESS_SHARE = 0.6          # allowable bending stress as a share of yield (allowable-stress design)
DEFLECTION_MAX_MM = 10.0    # load centre deflection at full height
GUIDE_SAFETY = 2.0
WELD_ALLOWED_MPA = 147.0    # fillet-weld throat shear, 0.3 x 490 MPa electrode (E49xx / E70xx), allowable-stress design
ARM_DEFLECTION_MAX_MM = 5.0 # arm deflection at the load centre
ROOT_ALLOWANCE_MM = 250.0   # rails, guide blocks and carriage plate in front of the mast face
BOLT_TENSILE = {"M12": 84.3, "M16": 157.0, "M20": 245.0, "M24": 353.0, "M30": 561.0}  # tensile stress area mm^2
BOLT_FUB = {"8.8": 800.0, "10.9": 1000.0}
KIT = ("wiring.md", "layout.svg", "frame.md", "analysis.md", "test_procedure.md")
WORLD = [".subckt WORLD_CONTACT a b ctl", "S1 a b ctl 0 HS_SW_LOGIC", ".ends"]
PORTS = "l1 l2 l3 pe up_a up_b dn_a dn_b estop reset top_a top_b bot_a bot_b otr_a otr_b mu mv mw br_a br_b"
VPH = 179.6  # phase peak, 220 V line-to-line


def _rating(model: str) -> float | None:
    m = re.search(r"_(\d+)A(\d*)$", model.upper())
    if not m or model.upper().startswith(("PTC_", "FUSE_", "FAN_", "MOTOR_")):
        return None
    return float(f"{m.group(1)}.{m.group(2) or 0}")


def _contact(name: str, a: str, b: str, pwl: str) -> list[str]:
    return [f"X{name} {a} {b} {name}c WORLD_CONTACT", f"V{name}c {name}c 0 PWL({pwl})"]


def _pwl(*pairs: tuple[float, float]) -> str:
    """Step levels: (t, level) ... -> PWL with 1 ms edges."""
    out, last = ["0", str(pairs[0][1])], pairs[0][1]
    for t, lvl in pairs[1:]:
        out += [f"{t}", f"{last}", f"{t + 0.001}", f"{lvl}"]
        last = lvl
    return " ".join(out)


def bench(motor_w: float, *, up=((0, 0),), dn=((0, 0),), top=((0, 1),), bot=((0, 1),), otr=((0, 1),),
          estop=((0, 0),), reset=((0, 0), (0.1, 1), (0.2, 0)), mains=((0, 1),), locked: float | None = None) -> list[str]:
    i_ph = motor_w / (math.sqrt(3) * 220 * 0.8 * 0.85)
    r_ph = (220 / math.sqrt(3)) / i_ph
    lines = [f"Vmains mains 0 PWL({_pwl(*mains)})"]
    for k, ph in ((1, 0), (2, -120), (3, 120)):
        lines += [f"BL{k} l{k}s 0 V = {VPH}*sin(2*3.14159265*60*time + {math.radians(ph):.6f})*v(mains)",
                  f"Vl{k} l{k}s l{k} 0"]
    lines += ["Rpe pe 0 1m"]
    lines += _contact("UP", "up_a", "up_b", _pwl(*up)) + _contact("DN", "dn_a", "dn_b", _pwl(*dn))
    lines += _contact("TOP", "top_a", "top_b", _pwl(*top)) + _contact("BOT", "bot_a", "bot_b", _pwl(*bot))
    lines += _contact("OTR", "otr_a", "otr_b", _pwl(*otr))
    lines += [f"Vest estop 0 PWL({_pwl(*estop)})", f"Vrst reset 0 PWL({_pwl(*reset)})"]
    for ph in ("u", "v", "w"):
        lines += [f"Vm{ph} m{ph} m{ph}1 0", f"Rm{ph} m{ph}1 star {r_ph:.3f}"]
        if locked is not None:  # the rotor locks: the motor draws 6x its current
            lines += [f"XLK{ph} m{ph}1 lk{ph} lkc WORLD_CONTACT", f"Rlk{ph} lk{ph} star {r_ph / 5:.3f}"]
    if locked is not None:
        lines.append(f"Vlkc lkc 0 PWL({_pwl((0, 0), (locked, 1))})")
    lines += ["Rstar star 0 1meg", "Vbr br_a bra1 0", "Rbr bra1 br_b 24", "Rbrref br_b 0 1meg",
              f"XDUT {PORTS} LIFT"]
    return lines + WORLD


def _moves(direction: str, lo: float, hi: float, why: str) -> list[dict]:
    a, c = ("l1", "l3") if direction == "up" else ("l3", "l1")
    return [{"vector": f"v(mu,{a})", "from_s": lo, "to_s": hi, "abs_below": 15, "why": f"{why}: motor U on {a.upper()}"},
            {"vector": "v(mv,l2)", "from_s": lo, "to_s": hi, "abs_below": 15, "why": f"{why}: motor V on L2"},
            {"vector": f"v(mw,{c})", "from_s": lo, "to_s": hi, "abs_below": 15, "why": f"{why}: motor W on {c.upper()}"},
            {"vector": "v(br_a,br_b)", "from_s": lo, "to_s": hi, "above": 18, "why": f"{why}: brake released (24 V)"}]


def _stopped(lo: float, hi: float, why: str) -> list[dict]:
    return [{"vector": f"i(vm{ph})", "from_s": lo, "to_s": hi, "abs_below": 0.05, "why": f"{why}: motor off"}
            for ph in ("u", "v", "w")] + [{"vector": "v(br_a,br_b)", "from_s": lo, "to_s": hi, "abs_below": 5,
                                           "why": f"{why}: brake applied (coil off)"}]


def scenarios(motor_w: float) -> list[dict]:
    t = {"step": "0.1m"}
    return [
        {"name": "up while held, stop and brake on release", "tran": {**t, "stop": 1.6},
         "bench": bench(motor_w, up=((0, 0), (0.4, 1), (1.2, 0))),
         "expect": _stopped(0.25, 0.39, "before a button") + _moves("up", 0.6, 1.19, "up held")
         + _stopped(1.3, 1.6, "up released")},
        {"name": "down while held", "tran": {**t, "stop": 1.6},
         "bench": bench(motor_w, dn=((0, 0), (0.4, 1), (1.2, 0))),
         "expect": _moves("down", 0.6, 1.19, "down held") + _stopped(1.3, 1.6, "down released")},
        {"name": "up and down together", "tran": {**t, "stop": 1.2},
         "bench": bench(motor_w, up=((0, 0), (0.4, 1)), dn=((0, 0), (0.4, 1))),
         "expect": _stopped(0.6, 1.2, "both buttons")},
        {"name": "top limit stops up, down still works", "tran": {**t, "stop": 2.0},
         "bench": bench(motor_w, up=((0, 0), (0.4, 1), (1.3, 0)), top=((0, 1), (0.9, 0)), dn=((0, 0), (1.5, 1))),
         "expect": _moves("up", 0.6, 0.89, "up before the limit") + _stopped(1.0, 1.3, "at the top limit")
         + _moves("down", 1.7, 2.0, "down from the top limit")},
        {"name": "over-travel stops the lift when the top limit fails", "tran": {**t, "stop": 1.6},
         "bench": bench(motor_w, up=((0, 0), (0.4, 1)), otr=((0, 1), (0.9, 0))),
         "expect": _moves("up", 0.6, 0.89, "up") + _stopped(1.0, 1.6, "over-travel switch open")},
        {"name": "emergency stop, no restart until reset", "tran": {**t, "stop": 2.6},
         "bench": bench(motor_w, up=((0, 0), (0.4, 1)), estop=((0, 0), (1.0, 1), (1.4, 0)),
                        reset=((0, 0), (0.1, 1), (0.2, 0), (2.0, 1), (2.1, 0))),
         "expect": _moves("up", 0.6, 0.99, "up") + _stopped(1.1, 1.4, "E-stop pressed")
         + _stopped(1.5, 1.99, "E-stop released, up still held, no reset")
         + _moves("up", 2.3, 2.6, "reset pressed after E-stop, up still held")},
        {"name": "motor locked: overload protection stops it", "tran": {"step": "0.2m", "stop": 9.2},
         "bench": bench(motor_w, up=((0, 0), (0.4, 1)), locked=0.8),
         "expect": _moves("up", 0.5, 0.79, "up") + _stopped(8.8, 9.2, "locked rotor, 6x current for 8 s")},
        {"name": "power loss: brake holds, no restart when power returns", "tran": {**t, "stop": 2.2},
         "bench": bench(motor_w, up=((0, 0), (0.4, 1)), mains=((0, 1), (1.0, 0), (1.4, 1))),
         "expect": _moves("up", 0.6, 0.99, "up") + _stopped(1.1, 1.4, "power lost")
         + _stopped(1.6, 2.2, "power back, up still held, no reset")},
    ]


def rating_rules(netlist: str, motor_peak: float) -> list[dict]:
    rules = [{"match": r"^i\(vl[123]\)$", "max_abs": 8 * motor_peak, "from_s": 0.3,
              "what": "supply line: no short between phases (never both direction contactors at once)"}]
    for line in netlist.splitlines():
        w = line.split()
        if not w or w[0][0].upper() != "X":
            continue
        r = _rating(w[-1])
        # an MPCB is left out: carrying an overload until it trips is its job
        if r is None or not w[-1].upper().startswith(("RLY_", "CONTACTOR_", "PSU_", "BREAKER_", "ESTOP_", "PB_")):
            continue
        rules.append({"match": rf"\.{re.escape(w[0].lower())}\.vs\w*\)", "max_rms": r, "rms_over_s": 0.05,
                      "from_s": 0.3, "what": f"{w[0].lower()} ({w[-1].upper()}) rated {r:g} A"})
    return rules


def structure(mj: dict, failures: list[str], report: dict) -> None:
    mast, guide, base = mj.get("mast") or {}, mj.get("carriage_guide") or {}, mj.get("base") or {}
    carriage = float((mj.get("load") or {}).get("carriage_kg") or 0)
    if carriage < 0.05 * PAYLOAD_KG:
        failures.append("load.carriage_kg is missing or implausibly light (the carriage and forks weigh something)")
    w = (PAYLOAD_KG + carriage) * G * LOAD_FACTOR
    moment = w * OFFSET_MM  # N mm, about the mast, taken by the carriage guides into the mast(s)
    try:
        props = steel_section.properties(mast["section"])
        fy = steel_section.YIELD_MPA[mast["material"]]
        count = max(int(mast.get("count", 1)), 1)
        height = float(mast["height_mm"])
    except (KeyError, TypeError, ValueError) as exc:
        failures.append(f"mast: give section {{kind, dims}}, material ({', '.join(steel_section.YIELD_MPA)}), count, "
                        f"height_mm ({exc})")
        return
    m_each = moment / count
    sigma = m_each / props["z_mm3"] + w / count / props["area_mm2"]
    allowed = STRESS_SHARE * fy
    lever = float(mast.get("load_height_mm", height))
    if lever < STROKE_MM:
        failures.append(f"mast: load_height_mm ({lever:g} mm) is below the {STROKE_MM:g} mm stroke")
        lever = STROKE_MM
    theta = m_each * lever / (steel_section.E_STEEL * props["i_mm4"])
    droop = theta * OFFSET_MM  # the mast's rotation at the carriage tips the load centre down
    sway = m_each * lever ** 2 / (2 * steel_section.E_STEEL * props["i_mm4"])
    report["mast"] = {"moment_knm_each": round(m_each / 1e6, 1), "stress_mpa": round(sigma, 1),
                      "allowed_mpa": round(allowed, 1), "load_droop_mm": round(droop, 2), "top_sway_mm": round(sway, 2),
                      "section": props}
    if sigma > allowed:
        failures.append(f"mast: {sigma:.0f} MPa at the base under {m_each / 1e6:.1f} kN m per mast, over "
                        f"{allowed:.0f} MPa ({STRESS_SHARE:g} x {mast['material']} yield {fy:g})")
    if droop > DEFLECTION_MAX_MM:
        failures.append(f"mast: the load centre droops {droop:.1f} mm at full height (mast rotation x the 1 m offset), "
                        f"over {DEFLECTION_MAX_MM:g} mm")
    if float(mast.get("height_mm", 0)) < STROKE_MM + 300:
        failures.append(f"mast: height {mast.get('height_mm')} mm leaves no room for a {STROKE_MM:g} mm stroke and the "
                        "carriage")
    _arms(mj.get("carriage_arms") or {}, w, props["depth_mm"], failures, report)
    # carriage guides: the moment becomes a horizontal couple between the upper and lower guide levels
    try:
        spacing = float(guide["spacing_mm"])
        per_level = max(int(guide.get("per_level", 2)), 1)
        rating = float(guide["rating_n"])
    except (KeyError, TypeError, ValueError):
        failures.append("carriage_guide: give spacing_mm (between upper and lower guide levels), per_level (rollers or "
                        "blocks sharing the force at one level), rating_n (each one's static radial rating), rating_source")
    else:
        force = moment / spacing / per_level
        report["guide_force_n_each"] = round(force)
        if force * GUIDE_SAFETY > rating:
            failures.append(f"carriage_guide: each roller/block takes {force:.0f} N ({moment / 1e6:.1f} kN m over "
                            f"{spacing:g} mm, {per_level} per level), over half its {rating:g} N rating")
        if not guide.get("rating_source"):
            failures.append("carriage_guide.rating_source is missing (the roller's or block's rating, from where)")
    # base anchors: the moment tips the base about its compression edge
    try:
        n_t = int(base["bolts_in_tension"])
        lever_b = float(base["lever_mm"])
        a_s = BOLT_TENSILE[base["bolt_size"]]
        f_ub = BOLT_FUB[str(base.get("grade", "8.8"))]
    except (KeyError, TypeError, ValueError):
        failures.append(f"base: give bolts_in_tension, lever_mm (compression edge to the tension bolt row), bolt_size "
                        f"({', '.join(BOLT_TENSILE)}), grade (8.8 or 10.9), anchor_rating_n and anchor_source")
        return
    tension = moment / lever_b / n_t
    bolt_ok = 0.5 * f_ub * a_s
    report["anchor_tension_n_each"] = round(tension)
    if tension > bolt_ok:
        failures.append(f"base: each tension bolt carries {tension:.0f} N, over half the {base['bolt_size']} "
                        f"{base.get('grade', '8.8')} bolt's tensile strength ({bolt_ok:.0f} N)")
    if float(base.get("anchor_rating_n") or 0) < 2 * tension or not base.get("anchor_source"):
        failures.append(f"base: the concrete anchor must hold at least twice the {tension:.0f} N per bolt "
                        "(anchor_rating_n from its maker, anchor_source)")


def _arms(arms: dict, w: float, mast_depth: float, failures: list[str], report: dict) -> None:
    """The cantilever arms carry the load from its centre back to the carriage: root bending, root welds, deflection."""
    try:
        props = steel_section.properties(arms["section"])
        fy = steel_section.YIELD_MPA[arms["material"]]
        count = max(int(arms["count"]), 1)
        reach = float(arms["root_to_load_mm"])
        leg = float(arms["weld_leg_mm"])
        sides = max(int(arms.get("weld_sides", 1)), 1)
    except (KeyError, TypeError, ValueError) as exc:
        failures.append("carriage_arms: give count, section {kind, dims}, material, root_to_load_mm (arm root to the "
                        f"load centre), weld_leg_mm and weld_sides at the root ({exc})")
        return
    least = OFFSET_MM - mast_depth / 2 - ROOT_ALLOWANCE_MM
    if reach < least:
        failures.append(f"carriage_arms: root_to_load_mm {reach:g} is shorter than the load can be: the load centre is "
                        f"{OFFSET_MM:g} mm from the mast centreline, so at least {least:.0f} mm from an arm root in front "
                        f"of a {mast_depth:g} mm mast and {ROOT_ALLOWANCE_MM:g} mm of rails and carriage plate")
        reach = least
    p = w / count
    moment = p * reach
    sigma = moment / props["z_mm3"]
    allowed = STRESS_SHARE * fy
    b = float(arms["section"].get("b", props["depth_mm"]))
    h = props["depth_mm"]
    throat = 0.707 * leg
    weld = moment / (sides * throat * b * h)  # flange welds as two lines b long, h apart (web welds left out)
    deflection = p * reach ** 3 / (3 * steel_section.E_STEEL * props["i_mm4"])
    report["carriage_arms"] = {"moment_knm_each": round(moment / 1e6, 2), "stress_mpa": round(sigma, 1),
                               "allowed_mpa": round(allowed, 1), "root_weld_mpa": round(weld, 1),
                               "weld_allowed_mpa": WELD_ALLOWED_MPA, "deflection_mm": round(deflection, 2)}
    if sigma > allowed:
        failures.append(f"carriage_arms: {sigma:.0f} MPa at the arm root under {moment / 1e6:.1f} kN m each, over "
                        f"{allowed:.0f} MPa")
    if weld > WELD_ALLOWED_MPA:
        failures.append(f"carriage_arms: the root fillet welds ({leg:g} mm leg, {sides} side(s) of each flange) carry "
                        f"{weld:.0f} MPa on the throat, over {WELD_ALLOWED_MPA:g} MPa")
    if deflection > ARM_DEFLECTION_MAX_MM:
        failures.append(f"carriage_arms: each arm deflects {deflection:.1f} mm at the load centre, over "
                        f"{ARM_DEFLECTION_MAX_MM:g} mm")


def run(design_dir: Path) -> dict:
    design_dir = Path(design_dir)
    failures, notes, report = [], [], {"scenarios": {}}
    try:
        mj = json.loads((design_dir / "machine.json").read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {"ok": False, "failures": ["missing machine.json"]}
    except json.JSONDecodeError as exc:
        return {"ok": False, "failures": [f"machine.json does not parse: {exc}"]}

    # drive
    drive = mj.get("drive") or {}
    carriage = float((mj.get("load") or {}).get("carriage_kg") or 0)
    screws = max(int(drive.get("screw_count", 1)), 1)
    if drive:
        spec = {k: v for k, v in drive.items() if k != "screw_count"}
        spec.update(load_n=(PAYLOAD_KG + carriage) * G / screws, stroke_mm=STROKE_MM)
        if float(spec.get("speed_mm_s") or 0) > SPEED_MAX or float(spec.get("speed_mm_s") or 0) <= 0:
            failures.append(f"drive.speed_mm_s {spec.get('speed_mm_s')} must be above 0 and at most {SPEED_MAX:g} mm/s")
        try:
            res = screw_drive.size(spec)
        except (KeyError, TypeError, ValueError) as exc:
            failures.append(f"drive: HS's screw sizing cannot read it ({exc})")
            res = None
        if res:
            failures += [f"drive: {p}" for p in res["problems"]]
            report["drive"] = {k: res.get(k) for k in ("screw_rpm", "buckling", "critical_speed", "static_safety",
                                                         "life", "nut", "efficiency", "self_locking", "motor", "holding")}
            notes += res.get("warnings", []) + res.get("notes", [])
    else:
        failures.append("machine.json has no drive (HS's screw_drive input: screw, gear_motor, speed_mm_s, duty)")
    safety = mj.get("fall_protection") or {}
    if not safety.get("safety_nut"):
        failures.append("fall_protection.safety_nut: a second, unloaded nut that catches the carriage if the load nut "
                        "wears through (name the part)")

    structure(mj, failures, report)

    # control
    cir = design_dir / "electrical" / "lift.cir"
    motor_w = float(((mj.get("drive") or {}).get("gear_motor") or {}).get("power_w") or 0)
    if not cir.is_file():
        failures.append("missing electrical/lift.cir")
    elif motor_w <= 0:
        failures.append("drive.gear_motor.power_w is needed to load the motor in the control simulation")
    else:
        netlist = cir.read_text(encoding="utf-8")
        lint = ca.lint_design(netlist)
        failures += [f"control: {p}" for p in lint]
        if not re.search(r"^\.subckt\s+LIFT\b", netlist, re.M | re.I):
            failures.append("control: no .subckt LIFT")
        elif not lint:
            i_peak = motor_w / (math.sqrt(3) * 220 * 0.8 * 0.85) * 1.414
            out = ca.run(cir, scenarios(motor_w), rules=rating_rules(netlist, i_peak))
            failures += [f"control: {p}" for p in out["problems"]]
            report["scenarios"] = {r["name"]: ("pass" if r["ok"] else "FAIL") for r in out["results"]}

    # money and kit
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
    return {"ok": not failures, "failures": failures, "notes": notes[:20], "report": report}


if __name__ == "__main__":
    result = run(Path(sys.argv[1]))
    print(json.dumps(result, ensure_ascii=False, indent=1))
    sys.exit(0 if result["ok"] else 1)
