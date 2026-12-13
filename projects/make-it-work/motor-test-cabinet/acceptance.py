"""Acceptance suite for the motor test cabinet: does the design do the client's job?

Runs the design's circuit (design/electrical/cabinet.cir) against the client's scenarios in ngspice through HS's
circuit_acceptance, then checks the cabinet-wide numbers (mains current, air temperature rise, parts cost against the
budget) and that the build kit is there. Prints JSON; exit 0 only when everything required passes.

    PYTHONPATH=src python projects/make-it-work/motor-test-cabinet/acceptance.py projects/make-it-work/motor-test-cabinet/design
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path
from xml.etree import ElementTree

from hardware_splicer import circuit_acceptance as ca

SLOTS = 20
TIERS = 5
BUDGET_NTD = 395_000
MAINS_V = 220.0
MAINS_LIMIT_A = 16.0
AIR_RISE_LIMIT_K = 15.0
AIRFLOW_DERATE = 0.7
FANS = {"FAN_DC12_1A": ("dc", 1.0), "FAN_DC24_0A5": ("dc", 0.5), "FAN_AC220_0A3": ("ac", 0.3)}
RUN_A = (1.8, 2.3)
WORLD = [".subckt WORLD_CONTACT a b ctl", "S1 a b ctl 0 HS_SW_LOGIC", ".ends"]


def _rating(model: str) -> float | None:
    m = re.search(r"_(\d+)A(\d*)$", model.upper())
    if not m or model.upper().startswith(("PTC_", "FUSE_", "FAN_", "MOTOR_")):
        return None
    return float(f"{m.group(1)}.{m.group(2) or 0}")


def rating_rules(netlist: str) -> list[dict]:
    """Steady-state rules for every relay/contactor contact and supply output the design places, from the model's
    rating in its name (RLY_24VDC_10A: 10 A per contact; PSU_12V_50A: 50 A out)."""
    rules, seen = [], {}
    for line in netlist.splitlines():
        words = line.split()
        if not words or words[0][0].upper() != "X":
            continue
        model = words[-1].upper()
        rating = _rating(model)
        if rating is None or not model.startswith(("RLY_", "CONTACTOR_", "PSU_", "BREAKER_", "ESTOP_", "PB_")):
            continue
        inst = words[0].lower()
        seen[inst] = min(rating, seen.get(inst, rating))
    for inst, rating in seen.items():
        rules.append({"match": rf"\.{re.escape(inst)}\.vs\w*\)", "max_abs": rating, "from_s": 1.4,
                      "what": f"{inst} rated {rating:g} A"})
    rules.append({"match": r"^i\(v[gr]\d+\)$", "max_abs": 0.03, "what": "panel LED lamp, 30 mA"})
    return rules


def _tier_bench(present: list[float | str], on: str, temp: str = "0.3", short: dict[int, str] | None = None) -> list[str]:
    lines = ["VL l n SIN(0 311 60)", "Rn n 0 1m", "Rpe pe 0 1m", "XON on_a on_b onctl WORLD_CONTACT",
             f"Von onctl 0 {on}", f"Vt temp 0 {temp}"]
    ports = []
    for k in range(1, SLOTS + 1):
        p = present[k - 1]
        lines += [f"Vp{k} p{k} 0 {p}", f"XS{k} s{k}a s{k}b p{k} WORLD_CONTACT",
                  f"XC{k} m{k}a mc{k} p{k} WORLD_CONTACT", f"Vm{k} mc{k} mm{k} 0", f"XM{k} mm{k} m{k}k MOTOR_DC12_2A",
                  f"Vg{k} g{k}a gg{k} 0", f"XG{k} gg{k} g{k}k LAMP_LED12",
                  f"Vr{k} r{k}a rr{k} 0", f"XR{k} rr{k} r{k}k LAMP_LED12"]
        if short and k in short:
            lines += [f"Vsh{k} m{k}a sh{k} 0", f"Vshc{k} shc{k} 0 {short[k]}", f"XSH{k} sh{k} m{k}k shc{k} WORLD_CONTACT"]
        ports += [f"s{k}a", f"s{k}b", f"m{k}a", f"m{k}k", f"g{k}a", f"g{k}k", f"r{k}a", f"r{k}k"]
    lines.append("XDUT l n pe on_a on_b temp " + " ".join(ports) + " TIER")
    return lines + WORLD


def _motors(at: float, lo: float, hi: float, slots, why: str, required: bool = True) -> list[dict]:
    return [{"vector": f"i(vm{k})", "at_s": at, "above": lo, "below": hi, "why": f"slot {k} {why}", "required": required}
            for k in slots]


def _lamps(at: float, slots, green: bool, why: str) -> list[dict]:
    on, off = ("g", "r") if green else ("r", "g")
    rows = []
    for k in slots:
        rows.append({"vector": f"i(v{on}{k})", "at_s": at, "above": 0.005, "why": f"slot {k} {why}: {on} lamp on"})
        rows.append({"vector": f"i(v{off}{k})", "at_s": at, "abs_below": 0.001, "why": f"slot {k} {why}: {off} lamp off"})
    return rows


def tier_scenarios() -> list[dict]:
    allk = range(1, SLOTS + 1)
    half = [1.0 if k <= 10 else 0.0 for k in allk]
    step_on = "PWL(0 0 0.2 0 0.201 1)"
    return [
        {"name": "tier switched on with 20 motors", "tran": {"step": "0.5m", "stop": 1.6},
         "bench": _tier_bench([1.0] * SLOTS, step_on),
         "expect": _motors(0.15, -0.05, 0.05, allk, "idle before start") + _motors(1.5, *RUN_A, allk, "running")
                   + _lamps(1.5, allk, True, "motor in")},
        {"name": "tier off, half the slots filled", "tran": {"step": "0.5m", "stop": 0.6},
         "bench": _tier_bench(half, "0"),
         "expect": _motors(0.5, -0.05, 0.05, range(1, 11), "idle, tier off")
                   + _lamps(0.5, range(1, 11), True, "motor in, tier off") + _lamps(0.5, range(11, 21), False, "empty")},
        {"name": "motor 5 pulled out while running", "tran": {"step": "0.5m", "stop": 1.6},
         "bench": _tier_bench([1.0] * 4 + ["PWL(0 1 1.0 1 1.001 0)"] + [1.0] * 15, "PWL(0 0 0.1 0 0.101 1)"),
         "expect": _lamps(1.5, [5], False, "pulled out") + _motors(1.5, *RUN_A, [k for k in allk if k != 5], "still running")},
        {"name": "short across slot 3", "tran": {"step": "0.5m", "stop": 2.0},
         "bench": _tier_bench([1.0] * SLOTS, "PWL(0 0 0.1 0 0.101 1)", short={3: "PWL(0 0 0.8 0 0.801 1)"}),
         "expect": [{"vector": "i(vsh3)", "from_s": 1.3, "to_s": 2.0, "abs_below": 0.3, "why": "short cleared within 0.5 s"}]
                   + _motors(1.9, *RUN_A, [k for k in allk if k != 3], "keeps running through a neighbour's short",
                             required=False)},
        {"name": "tier over temperature", "tran": {"step": "0.5m", "stop": 2.5},
         "bench": _tier_bench([1.0] * SLOTS, "PWL(0 0 0.1 0 0.101 1)", temp="PWL(0 0.3 1.0 0.3 1.05 0.9)"),
         "expect": _motors(0.9, *RUN_A, allk, "running before the heat")
                   + [{"vector": f"i(vm{k})", "from_s": 2.05, "to_s": 2.5, "abs_below": 0.3,
                       "why": f"slot {k} stopped within 1 s of 90 degC"} for k in allk]},
    ]


def vent_scenario(model: str, count: int) -> dict:
    kind, nominal = FANS[model]
    lines = ["VL l n SIN(0 311 60)", "Rn n 0 1m", "Rpe pe 0 1m", "XD door_a door_b dctl WORLD_CONTACT",
             "Vd dctl 0 PWL(0 0 0.3 0 0.301 1 1.2 1 1.201 0)"]
    ports, expect = [], []
    for j in range(1, count + 1):
        lines += [f"Vf{j} f{j}a ff{j} 0", f"XF{j} ff{j} f{j}k {model}"]
        ports += [f"f{j}a", f"f{j}k"]
        on = ({"vector": f"i(vf{j})", "from_s": 0.9, "to_s": 1.15, "peak_above": 0.8 * nominal * (1.414 if kind == "ac" else 1)}
              if kind == "ac" else {"vector": f"i(vf{j})", "at_s": 1.0, "above": 0.8 * nominal})
        expect += [{"vector": f"i(vf{j})", "from_s": 0.1, "to_s": 0.28, "abs_below": 0.02 * nominal * 1.5,
                    "why": f"fan {j} off while the door is open"},
                   {**on, "why": f"fan {j} runs with the door closed"},
                   {"vector": f"i(vf{j})", "from_s": 1.6, "to_s": 1.8, "abs_below": 0.02 * nominal * 1.5,
                    "why": f"fan {j} stops when the door opens"}]
    lines.append("XDUT l n pe door_a door_b " + " ".join(ports) + " VENT")
    return {"name": "fans follow the door", "tran": {"step": "0.2m", "stop": 1.8}, "bench": lines + WORLD, "expect": expect}


TIER_PORTS = " ".join(f"t{k}l t{k}n" for k in range(1, TIERS + 1))


def mains_scenario(tier_a: float, vent_a: float, netlist: str) -> dict:
    """The cabinet's mains distribution at full load: reset, run, E-stop, release (no restart), reset again.

    Each tier output is loaded with the tier's measured mains current and the fan output with the fans' current; the
    mains is a 220 V 60 Hz sine, so a part's steady current is checked at its peak (rating x 1.414)."""
    lines = ["VL l_in n_in SIN(0 311 60)", "Vn n_in 0 0", "Rpe pe 0 1m",
             "Vest estop 0 PWL(0 0 1.2 0 1.201 1 1.6 1 1.601 0)",       # E-stop pressed 1.2-1.6 s, then released
             "Vrst reset 0 PWL(0 0 0.2 0 0.201 1 0.4 1 0.401 0 2.2 0 2.201 1 2.4 1 2.401 0)"]  # reset 0.2 s and 2.2 s
    expect = []
    for k in range(1, TIERS + 1):
        lines += [f"Vt{k} t{k}l tl{k} 0", f"Rt{k} tl{k} t{k}n {220.0 / tier_a:.3f}"]
        expect += [{"vector": f"v(t{k}l,t{k}n)", "from_s": 0.05, "to_s": 0.18, "abs_below": 10,
                    "why": f"tier {k} without power before reset is pressed"},
                   {"vector": f"v(t{k}l,t{k}n)", "from_s": 0.9, "to_s": 1.15, "peak_above": 0.9 * 311,
                    "why": f"tier {k} powered at full load after reset"},
                   {"vector": f"v(t{k}l,t{k}n)", "from_s": 1.35, "to_s": 1.6, "abs_below": 10,
                    "why": f"tier {k} without power within 0.15 s of the E-stop"},
                   {"vector": f"v(t{k}l,t{k}n)", "from_s": 1.8, "to_s": 2.18, "abs_below": 10,
                    "why": f"tier {k} stays off when the E-stop is released, until reset"},
                   {"vector": f"v(t{k}l,t{k}n)", "from_s": 2.8, "to_s": 3.0, "peak_above": 0.9 * 311,
                    "why": f"tier {k} powered again after reset"}]
    lines += [f"Vv vl vl1 0", f"Rv vl1 vn {220.0 / max(vent_a, 0.01):.3f}",
              f"XDUT l_in n_in pe estop reset {TIER_PORTS} vl vn MAINS"]
    expect.append({"vector": "v(vl,vn)", "from_s": 0.9, "to_s": 1.15, "peak_above": 0.9 * 311,
                   "why": "fan output powered"})
    return {"name": "mains: reset, E-stop, no restart on release", "tran": {"step": "0.1m", "stop": 3.0},
            "bench": lines, "expect": expect}


def mains_rules(netlist: str) -> list[dict]:
    """Every switching or protective part in MAINS, at full load, within its rating (peak of the sine)."""
    body = re.search(r"^\.subckt\s+MAINS\b(.*?)^\.ends", netlist, re.M | re.S | re.I)
    rules = []
    for line in (body.group(1) if body else "").splitlines():
        words = line.split()
        if not words or words[0][0].upper() != "X":
            continue
        rating = _rating(words[-1])
        if rating is None:
            continue
        for lo, hi in ((0.9, 1.15), (2.8, 3.0)):
            rules.append({"match": rf"\.{re.escape(words[0].lower())}\.vs\w*\)", "max_abs": rating * 1.414,
                          "from_s": lo, "to_s": hi, "what": f"{words[0].lower()} ({words[-1].upper()}) rated {rating:g} A rms"})
    return rules


def _psu_power(result: dict, netlist: str) -> float:
    """Steady DC output power of the supplies in one scenario, from their output currents at 1.5 s."""
    volts = {}
    for line in netlist.splitlines():
        w = line.split()
        if w and w[0][0].upper() == "X" and w[-1].upper().startswith("PSU_"):
            volts[w[0].lower()] = float(re.search(r"PSU_(\d+)V", w[-1].upper()).group(1))
    return sum(volts.get(name, 0) * amps for name, amps in result.get("_psu_amps", {}).items())


def run(design_dir: Path) -> dict:
    design_dir = Path(design_dir)
    failures, notes, report = [], [], {}
    mj_path, cir_path = design_dir / "machine.json", design_dir / "electrical" / "cabinet.cir"
    if not mj_path.is_file() or not cir_path.is_file():
        return {"ok": False, "failures": [f"missing {p.relative_to(design_dir)}" for p in (mj_path, cir_path) if not p.is_file()]}
    try:
        mj = json.loads(mj_path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        return {"ok": False, "failures": [f"machine.json does not parse: {exc}"]}
    netlist = cir_path.read_text(encoding="utf-8")
    lint = ca.lint_design(netlist)
    failures += [f"circuit: {p}" for p in lint]
    for name in ("TIER", "VENT", "MAINS"):
        if not re.search(rf"^\.subckt\s+{name}\b", netlist, re.M | re.I):
            failures.append(f"circuit: no .subckt {name}")
    fans = (mj.get("electrical") or {}).get("fans") or {}
    if fans.get("model") not in FANS or not isinstance(fans.get("count"), int) or fans["count"] < 1:
        failures.append(f"machine.json electrical.fans must name a model of {sorted(FANS)} and a count")
    if failures:
        return {"ok": False, "failures": failures}

    rules = rating_rules(netlist)
    scenarios = tier_scenarios() + [vent_scenario(fans["model"], fans["count"])]
    out = ca.run(cir_path, scenarios, rules=rules)
    failures += out["problems"]
    notes += [n for r in out["results"] for n in r.get("notes", [])]
    report["scenarios"] = {r["name"]: ("pass" if r["ok"] else "FAIL") for r in out["results"]}

    # cabinet-wide numbers, from the running tier's supplies
    first = out["results"][0]
    psu_w = 0.0
    if first.get("ran"):
        psu_w = sum(c["measured"] for c in first["checks"] if c["vector"].startswith("i(vm") and c["at_s"] == 1.5) * 12.0
    eff = float((mj.get("electrical") or {}).get("psu_efficiency", 0.88))
    fan_w = fans["count"] * {"FAN_DC12_1A": 12.0, "FAN_DC24_0A5": 12.0, "FAN_AC220_0A3": 66.0}[fans["model"]]
    mains_w = TIERS * psu_w / eff + fan_w / (eff if fans["model"] != "FAN_AC220_0A3" else 1.0) + 40.0  # +40 W lamps, coils
    mains_a = mains_w / MAINS_V / 0.95
    flow = float(fans.get("airflow_m3_h_each") or 0) * fans["count"] * AIRFLOW_DERATE / 3600.0
    rise = mains_w / (1.2 * 1005 * flow) if flow > 0 else float("inf")
    report.update(motor_power_per_tier_w=round(psu_w, 1), mains_w=round(mains_w), mains_a_at_220v=round(mains_a, 1),
                  air_rise_k=round(rise, 1), airflow_m3_h_derated=round(flow * 3600))
    circuits = (mj.get("electrical") or {}).get("mains_circuits", 1)
    if mains_a > MAINS_LIMIT_A * max(1, int(circuits)):
        failures.append(f"mains: {mains_a:.1f} A at 220 V for the whole cabinet, over {MAINS_LIMIT_A:g} A per circuit "
                        f"x {circuits} circuit(s) declared in electrical.mains_circuits")
    if rise > AIR_RISE_LIMIT_K:
        failures.append(f"ventilation: {mains_w:.0f} W of heat with {flow * 3600:.0f} m3/h (70% of rated) raises the "
                        f"air {rise:.1f} K, over {AIR_RISE_LIMIT_K:g} K")
    fan_a = fans["count"] * ({"FAN_AC220_0A3": 0.3}.get(fans["model"]) or
                             {"FAN_DC12_1A": 12.0, "FAN_DC24_0A5": 12.0}[fans["model"]] / eff / MAINS_V)
    tier_a = (mains_a - fan_a) / TIERS if mains_a > fan_a else 1.0
    mout = ca.run(cir_path, [mains_scenario(tier_a, fan_a, netlist)], rules=mains_rules(netlist))
    failures += mout["problems"]
    report["scenarios"].update({r["name"]: ("pass" if r["ok"] else "FAIL") for r in mout["results"]})
    report["mains_load_per_tier_a"] = round(tier_a, 2)
    if not fans.get("airflow_source"):
        failures.append("ventilation: electrical.fans.airflow_source is missing (where the airflow figure comes from)")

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
    used = sorted({w.split()[-1].upper() for w in netlist.splitlines() if w.strip()[:1].upper() == "X"} & set(
        re.findall(r"^\.subckt\s+(\S+)", ca.WORLD_LIB.read_text(), re.M)))
    mapped = {k.upper() for k in (mj.get("parts_for_models") or {})}
    missing = [m for m in used if m not in mapped]
    if missing:
        failures.append(f"parts_for_models does not say which bought part stands for {', '.join(missing)}")

    # the rest of the build kit (present and well-formed; their content is read by people)
    for name, minimum in (("wiring.md", 1500), ("slot_fixture.md", 400), ("test_procedure.md", 600)):
        p = design_dir / name
        if not p.is_file() or p.stat().st_size < minimum:
            failures.append(f"{name} is missing or under {minimum} bytes")
    svg = design_dir / "layout.svg"
    try:
        root = ElementTree.parse(svg).getroot()
        if not root.tag.endswith("svg"):
            failures.append("layout.svg is not an SVG")
    except (OSError, ElementTree.ParseError) as exc:
        failures.append(f"layout.svg: {exc}")
    return {"ok": not failures, "failures": failures, "notes": notes, "report": report}


if __name__ == "__main__":
    result = run(Path(sys.argv[1]))
    print(json.dumps(result, indent=1, ensure_ascii=False))
    sys.exit(0 if result["ok"] else 1)
