"""Auto-generated HS acceptance suite (composed from deterministic HS gates).

    PYTHONPATH=src python acceptance.py <design_dir>

Prints JSON {"ok", "failures", "report"} and exits 0 only when ok is True.
"""
from __future__ import annotations

import json
import re
import subprocess
import sys
from pathlib import Path
from typing import Any

SPEC: dict[str, Any] = {'schema': 'hardware_splicer.prompt_to_job.v1',
 'prompt': 'We run a tiny tofu shop in Taoyuan and need a warm-water soaking bath for 12 L of dried '
           'soybeans. For 6 hours each morning, it must hold 48 C within plus or minus 1.5 C while slowly '
           'topping off fresh water at about 0.4 L/min and draining off spent water so the tub never '
           'overflows. It has to plug into a 110 V wall outlet on a 10 A shared circuit, fit inside a 420 by '
           '320 by 260 mm wet shelf, and weigh under 6 kg empty. The shop gets steamy and hits 38 C. Budget '
           'is strictly NT$1,800. If the tub runs low, it must cut the heater within 3 seconds and sound an '
           'alarm; if the temp probe drops out or reads 0 C for 5 seconds, it must kill power and lock out; '
           'if drain flow stalls and level climbs past 95%, it must shut off fill. We only have a dead '
           'electric kettle and a busted mini-fridge.',
 'slug': 'we-run-a-tiny-tofu-shop-in-taoyuan-and-nee',
 'domains': ['power_battery', 'thermal', 'industrial_panel', 'mcad_enclosure'],
 'constraints': {'budget_ntd': {'value': 1800.0, 'source': 'prompt'},
                 'mains_v': {'value': 110.0, 'source': 'prompt'},
                 'rail_v': {'value': 5.0, 'source': 'default'},
                 'max_load_w': {'value': 1100.0, 'source': 'prompt (circuit amps x mains volts)'},
                 'load_a': {'value': 1.0, 'source': 'default'},
                 'load_w': {'value': 5.0, 'source': 'derived'},
                 'run_h': {'value': 6.0, 'source': 'prompt'},
                 'max_dims_mm': {'value': [420.0, 320.0, 260.0], 'source': 'prompt'},
                 'max_mass_g': {'value': 6000.0, 'source': 'prompt'},
                 'ambient_c': {'value': 38.0, 'source': 'prompt'},
                 'max_temp_c': {'value': 85.0, 'source': 'default'}},
 'salvage_needs': ['speaker_mic',
                   'pump',
                   'heater_element',
                   'thermal_cutoff',
                   'level_switch',
                   'solenoid_valve'],
 'salvage_donors': [{'device': 'hot-water-dispenser-kettle',
                     'name': 'Hot-water dispenser or electric kettle, broken or retired (110 V AC 60 Hz)',
                     'covers': ['heater_element', 'pump', 'thermal_cutoff'],
                     'provides': [{'key': 'heater_element',
                                   'kind': 'heater',
                                   'params': {'v_nom': [110, 110], 'power_w': [600, 1500]},
                                   'basis': 'catalogue text'},
                                  {'key': 'thermal_cutoff',
                                   'kind': 'thermal_cutoff',
                                   'params': {'v_nom': [110, 110], 'temp_c': [95, 185]},
                                   'basis': 'catalogue text'},
                                  {'key': 'pump',
                                   'kind': 'pump',
                                   'params': {'v_nom': [12, 110], 'flow_l_min': [1.0, 6.0]},
                                   'basis': 'catalogue text'}],
                     'hazards': ['mains heater terminals in a wet base: check insulation before any power',
                                 'hot surfaces and trapped scalding water or steam',
                                 'sharp sheet-metal inner liners on dispensers'],
                     'first_tests': ['[FT-KETTLE-HEAT] heater resistance, and no leakage to the metal body',
                                     '[FT-KETTLE-STAT] thermostat and thermal fuse continuity',
                                     '[FT-KETTLE-PUMP] if fitted, the pump turns and moves clean water'],
                     'skip_if': ['leaking tank seams or scale pitting through the heater plate',
                                 'blown one-shot thermal fuse with no matching replacement'],
                     'interfaces': [],
                     'reuse': [],
                     'price_seen': None,
                     'search_tw': ['飲水機 故障', '快煮壺 故障', '熱水瓶 二手']},
                    {'device': 'washing-machine-top-load',
                     'name': 'Top-load washing machine, broken or retired (110 V AC 60 Hz)',
                     'covers': ['level_switch', 'solenoid_valve'],
                     'provides': [{'key': 'solenoid_valve',
                                   'kind': 'valve',
                                   'params': {'v_nom': [110, 110], 'i_draw_a': [0.05, 0.2]},
                                   'basis': 'catalogue text'},
                                  {'key': 'level_switch',
                                   'kind': 'level_switch',
                                   'params': {'v_nom': [5, 110]},
                                   'basis': 'catalogue text'},
                                  {'key': 'ac_motor',
                                   'kind': 'motor',
                                   'params': {'v_nom': [110, 110], 'power_w': [90, 350]},
                                   'basis': 'catalogue text'}],
                     'hazards': ['the motor run capacitor can hold a dangerous charge: discharge it before '
                                 'handling',
                                 'heavy lid, drum and suspension springs can snap when released',
                                 'sharp sheet-metal edges and wet harness connectors'],
                     'first_tests': ['[FT-WASH-VALVE] inlet valve plunger moves and seals, no scale on the '
                                     'screen',
                                     '[FT-WASH-LEVEL] blowing gently into the pressure tube clicks the '
                                     'switch',
                                     '[FT-WASH-MOTOR] motor winding resistance and insulation to frame; note '
                                     'whether it is AC or inverter BLDC'],
                     'skip_if': ['seized motor shaft or burnt winding insulation', 'cracked valve body'],
                     'interfaces': [],
                     'reuse': [],
                     'price_seen': None,
                     'search_tw': ['直立式 洗衣機 故障', '洗衣機 報廢', '洗衣機 零件']},
                    {'device': 'phone-android-cracked',
                     'name': 'Android phone with a cracked screen or dead touch, still powers up',
                     'covers': ['speaker_mic'],
                     'provides': [{'key': 'camera',
                                   'kind': 'sensor',
                                   'params': {'res_mp': [5, 16]},
                                   'basis': 'catalogue text'},
                                  {'key': 'wifi_compute',
                                   'kind': 'compute',
                                   'params': {'android_sdk': [24, 34]},
                                   'basis': 'catalogue text'},
                                  {'key': 'battery_cells',
                                   'kind': 'battery',
                                   'params': {'v_nom': [3.7, 3.85], 'capacity_ah': [2.0, 4.5]},
                                   'basis': 'catalogue text'},
                                  {'key': 'charger_5v',
                                   'kind': 'charger',
                                   'params': {'v_out': [5, 5], 'i_out_a': [0.5, 2.0]},
                                   'basis': 'catalogue text'},
                                  {'key': 'display',
                                   'kind': 'display',
                                   'params': {'diag_in': [4.5, 6.5]},
                                   'basis': 'catalogue text'},
                                  {'key': 'speaker_mic',
                                   'kind': 'audio',
                                   'params': {},
                                   'basis': 'catalogue text'}],
                     'hazards': ['a swollen battery (case bulging, screen lifting): do not charge, do not '
                                 'use, take it to a battery recycling point'],
                     'first_tests': ['[FT-PHONE-BOOT] charges and boots',
                                     '[FT-PHONE-CAM] camera app shows a picture',
                                     '[FT-PHONE-WIFI] joins Wi-Fi',
                                     '[FT-PHONE-SDK] Android version: 7.0 or newer runs OpenBot (MIT '
                                     'phone-robot app, minSdkVersion 24); older phones can only stream '
                                     'video'],
                     'skip_if': ['will not power up',
                                 'battery swollen',
                                 'Android too old for any streaming app'],
                     'interfaces': [],
                     'reuse': ['https://github.com/ob-f/OpenBot'],
                     'price_seen': {'ntd': [100, 340],
                                    'where': 'Ruten',
                                    'date': '2026-11-26',
                                    'note': 'an Android 7 Galaxy Note 5 sold as boots and holds a charge: '
                                            'NT$340'},
                     'search_tw': ['二手手機 螢幕破', '手機 故障機', '零件機']}],
 'checks': ['BOM sourcing (maker, part_number, price, URL) & salvage-first rationale',
            'Strict BOM budget ceiling',
            'ngspice power-path regulation (+/-5% rail tolerance) + SPICE fidelity classification',
            'Thermal envelope < 85.0 C at 38.0 C ambient',
            'Enclosure dimensions, >= 1.5 mm print wall, mass ceiling, and step_fit 0-overlap / 0-loose '
            'check'],
 'recommended_tools': ['hs_junk_lookup',
                       'hs_bom_check',
                       'hs_price_parts',
                       'hs_identify_part',
                       'hs_buildability_gate',
                       'hs_step_fit',
                       'hs_energy_budget'],
 'title': 'We run a tiny tofu shop in Taoyuan and need a warm-water soaking bath for 12'}

# Locate repository src/ cleanly whether run inside the repo or from ~/.cache/hs-agent-jobs/
def _find_src() -> Path | None:
    here = Path(__file__).resolve()
    for p in here.parents:
        if (p / "src" / "hardware_splicer").is_dir():
            return p / "src"
    # Fall back to the HS source tree that generated this suite, never a guessed checkout.
    cand = Path("/home/phyrexian/.cache/hs-neon-donors-20261218/src")
    if (cand / "hardware_splicer").is_dir():
        return cand
    return None

_SRC = _find_src()
if _SRC and str(_SRC) not in sys.path:
    sys.path.insert(0, str(_SRC))

from hardware_splicer import buildability_gate, clamshell_hinge
from hardware_splicer.junk_catalogue import catalogue
from hardware_splicer.salvage_fit import check_salvaged_geometry
from hardware_splicer.salvage_spec import check_bought_lines, check_first_tests, check_salvaged_bom, salvage_labour

MEAS_RE = re.compile(r"^\s*([a-z0-9_]+)\s*=\s*([-+]?\d+(?:\.\d+)?(?:[eE][-+]?\d+)?)", re.M)


def run(design_dir: Path) -> dict[str, Any]:
    failures: list[str] = []
    report: dict[str, Any] = {"domains": SPEC["domains"]}
    domains = set(SPEC["domains"])
    c = SPEC["constraints"]

    if not design_dir.is_dir():
        return {"ok": False, "failures": ["design/: directory does not exist"], "report": report}

    required = ["machine.json", "assembly.md", "test_procedure.md"]
    if "power_battery" in domains:
        required.append("electrical/power_path.cir")
    missing = [rel for rel in required if not (design_dir / rel).is_file()]
    if missing:
        failures.append("kit: missing required deliverables: " + ", ".join(missing))

    mj_path = design_dir / "machine.json"
    if not mj_path.is_file():
        return {"ok": False, "failures": failures or ["missing design/machine.json"], "report": report}
    try:
        mj = json.loads(mj_path.read_text(encoding="utf-8"))
        if not isinstance(mj, dict):
            raise ValueError("machine.json must be a JSON object")
    except Exception as exc:
        return {"ok": False, "failures": [f"machine.json: invalid JSON ({exc})"], "report": report}

    # 1. BOM & Salvage-First Check
    bom = mj.get("bom") or mj.get("bom_lines") or []
    if not isinstance(bom, list) or len(bom) < 2:
        failures.append(f"bom: expected >= 2 sourced part lines, got {len(bom) if isinstance(bom, list) else 0}")
    else:
        total_ntd = 0.0
        total_usd = 0.0
        total_mass_g = 0.0
        salvaged = 0
        for idx, line in enumerate(bom, 1):
            if not isinstance(line, dict):
                failures.append(f"bom: line #{idx} is not an object")
                continue
            qty = float(line.get("qty") or 0)
            if qty <= 0:
                failures.append(f"bom: line #{idx} qty must be > 0")
            origin = str(line.get("origin") or "new").lower()
            src = str(line.get("source") or "").strip()
            has_price = line.get("unit_usd") is not None or line.get("unit_price_ntd") is not None
            if not (line.get("maker") and line.get("part_number") and has_price):
                failures.append(f"bom: line #{idx} missing maker, part_number, or unit price")
            if origin == "salvaged":
                salvaged += 1
                if not src.startswith(("donor:", "http://", "https://")):
                    failures.append(f"bom: salvaged line #{idx} `source` must be donor:<device> or a URL")
            elif not src.startswith(("http://", "https://")):
                failures.append(f"bom: bought line #{idx} ({line.get('part_number', '?')}) needs its shop URL in `source` (https://...)")
            u_ntd = line.get("unit_price_ntd")
            u_usd = line.get("unit_usd")
            if any(u is not None and float(u) < 0 for u in (u_ntd, u_usd)):
                failures.append(f"bom: line #{idx} has a negative price")
            if u_ntd is not None:
                total_ntd += qty * float(u_ntd)
                total_usd += qty * (float(u_usd) if u_usd is not None else float(u_ntd) / 32.0)
            elif u_usd is not None:
                total_usd += qty * float(u_usd)
                total_ntd += qty * float(u_usd) * 32.0
            total_mass_g += qty * float(line.get("mass_g") or 0)

        reason = str(mj.get("salvage_rejected_because") or "").strip()
        if salvaged == 0 and not reason:
            failures.append("bom: no salvaged part and no salvage_rejected_because rationale recorded")
        # Salvage is cheap in parts, not in hours. The budget here is a parts budget for the builder's own project,
        # with no client quote to charge labour to, so the hours are reported as build time, not gated.
        report["salvage_labour"] = salvage_labour(bom)
        if "budget_ntd" in c and total_ntd > float(c["budget_ntd"]["value"]):
            failures.append(f"bom: total NT${total_ntd:,.0f} exceeds budget NT${c['budget_ntd']['value']:,.0f}")
        if "budget_usd" in c and total_usd > float(c["budget_usd"]["value"]):
            failures.append(f"bom: total US${total_usd:,.2f} exceeds budget US${c['budget_usd']['value']:,.2f}")
        report["quote_ntd"] = int(round(total_ntd))
        report["parts_ntd"] = int(round(total_ntd))
        report["bom"] = {
            "lines": len(bom),
            "salvaged_lines": salvaged,
            "total_usd": round(total_usd, 2),
            "total_ntd": int(round(total_ntd)),
            "total_mass_g": round(total_mass_g, 1),
        }

    if isinstance(bom, list):
        failures.extend(check_salvaged_geometry(design_dir, bom, catalogue()))
        failures.extend(check_bought_lines(bom, catalogue()))
        # Every salvaged line names a catalogued donor and part, rated within what that donor gives, and its donor's
        # first tests are in the test procedure: an unknown donor cannot hand over a free part.
        failures.extend(check_salvaged_bom(bom, catalogue()))
        proc = design_dir / "test_procedure.md"
        failures.extend(check_first_tests(bom, catalogue(), proc.read_text(encoding="utf-8") if proc.is_file() else ""))

    # 2. Power & ngspice Check
    if "max_load_w" in c:
        # The client's ceiling bounds what the design says it draws, whatever kind of machine it is; a missing or
        # non-positive sustained figure cannot pass it, and a declared peak may not exceed it either.
        pb_cap = mj.get("power_budget") if isinstance(mj.get("power_budget"), dict) else {}
        lw_max = float(c["max_load_w"]["value"])
        try:
            lw_sus = float(pb_cap.get("sustained_load_w"))
            lw_peak = float(pb_cap.get("peak_load_w") if pb_cap.get("peak_load_w") is not None else lw_sus)
        except (TypeError, ValueError):
            lw_sus = lw_peak = float("nan")
        if not (0 < lw_sus <= lw_max and lw_peak <= lw_max):
            failures.append(f"power: power_budget.sustained_load_w {pb_cap.get('sustained_load_w', 'missing')} W "
                            f"(peak {pb_cap.get('peak_load_w', 'not given')}) must be above 0 and within the client's "
                            f"{lw_max:g} W limit")
        report["load_w"] = {"declared": pb_cap.get("sustained_load_w"), "peak": pb_cap.get("peak_load_w"),
                            "limit": lw_max}
    if "power_battery" in domains:
        v_nom = float(c["rail_v"]["value"])
        v_lo, v_hi = v_nom * 0.95, v_nom * 1.05
        pb = mj.get("power_budget") or {}
        if "min_runtime_h" in c:
            req_h = float(c["min_runtime_h"]["value"])
            wh = float(pb.get("usable_energy_wh") or 0)
            eta = float(pb.get("boost_efficiency") or pb.get("efficiency") or 0.9)
            lw = float(pb.get("sustained_load_w") or pb.get("sustained_emulation_load_w") or 0)
            rt = round((wh * eta) / lw, 2) if lw > 0 else 0.0
            if rt < req_h:
                failures.append(f"power: runtime {rt:.2f} h is below {req_h:g} h requirement")
            report["battery_runtime_h"] = rt

        cir = design_dir / "electrical/power_path.cir"
        if cir.is_file():
            proc = subprocess.run(["ngspice", "-b", str(cir)], capture_output=True, text=True, timeout=30)
            out = proc.stdout + "\n" + proc.stderr
            meas = {m.group(1): float(m.group(2)) for m in MEAS_RE.finditer(out)}
            vmin = meas.get("vout_min", meas.get("v5_min_active"))
            vmax = meas.get("vout_max", meas.get("v5_max_active"))
            if proc.returncode != 0 or vmin is None or vmax is None:
                failures.append(f"ngspice: simulation failed or missing vout_min/vout_max (rc={proc.returncode})")
            elif not (v_lo <= vmin <= v_hi and v_lo <= vmax <= v_hi):
                failures.append(
                    f"ngspice: rail [{vmin:.3f}, {vmax:.3f}] V outside [{v_lo:.2f}, {v_hi:.2f}] V (+/-5% of {v_nom:g} V)"
                )
            report["power_sim"] = {"vout_min": vmin, "vout_max": vmax, "bounds_v": [round(v_lo, 2), round(v_hi, 2)]}
            report["spice_fidelity"] = buildability_gate.audit_spice_fidelity(design_dir)["decks"]

    # 3. Thermal Check
    if "thermal" in domains:
        th = mj.get("thermal") or {}
        amb = float(th.get("ambient_c") or 0)
        p_w = float(th.get("sustained_power_w") or th.get("cm5_sustained_power_w") or 0)
        r_th = float(th.get("effective_r_th_ja_k_per_w") or 0)
        lim = float(c["max_temp_c"]["value"])
        req_amb = float(c["ambient_c"]["value"])
        pred = round(amb + p_w * r_th, 1)
        if amb < req_amb or p_w <= 0 or r_th <= 0 or pred >= lim:
            failures.append(f"thermal: predicted {pred} C at {amb} C ambient fails < {lim} C (need ambient >= {req_amb} C)")
        report["thermal"] = {"ambient_c": amb, "predicted_c": pred, "limit_c": lim}

    # 4. Enclosure / Mechanical & STEP Fit
    if "mcad_enclosure" in domains:
        enc = mj.get("enclosure") or {}
        dims_d = enc.get("closed_dimensions_mm") or {}
        dims = sorted([float(v) for v in dims_d.values()], reverse=True) if isinstance(dims_d, dict) and len(dims_d) == 3 else []
        lim_dims = c["max_dims_mm"]["value"]
        wall = float(enc.get("min_wall_thickness_mm") or 0)
        mass = float(enc.get("total_mass_g") or (report.get("bom") or {}).get("total_mass_g") or 0)
        if len(dims) != 3 or any(a > b for a, b in zip(dims, lim_dims)) or min(dims) <= 0:
            failures.append(f"enclosure.closed_dimensions_mm: {dims or 'missing'}; give w, d and h in mm, "
                            f"within {lim_dims} mm")
        if wall < 1.5:
            failures.append(f"enclosure.min_wall_thickness_mm: {wall or 'missing'}; at least 1.5 mm")
        if mass <= 0 or mass > float(c["max_mass_g"]["value"]):
            failures.append(f"enclosure.total_mass_g: {mass or 'missing'}; must be above 0 and at most "
                            f"{c['max_mass_g']['value']} g")
        cad_rep = buildability_gate.audit_cad(design_dir)
        if not cad_rep.get("assemblies"):
            failures.append("enclosure: missing *assembly*.step artifact (cannot verify 0-overlap / 0-loose fit vacuously)")
        failures.extend(cad_rep["problems"])
        report["mechanical"] = {"dims_mm": dims, "wall_mm": wall, "mass_g": mass, "cad": cad_rep["assemblies"]}

    # 5. Clamshell Hinge Check
    if "clamshell_hinge" in domains:
        hspec = (mj.get("hinge") or {}).get("spec")
        if not hspec:
            failures.append("hinge: missing hinge.spec in machine.json")
        else:
            hrep = clamshell_hinge.check(hspec)
            if hrep["angles_deg"][1] < float(c["min_open_deg"]["value"]):
                failures.append(f"hinge: max open angle {hrep['angles_deg'][1]} < {c['min_open_deg']['value']} deg")
            if not hrep["ok"]:
                failures.extend(f"hinge: {p}" for p in hrep["problems"])
            report["hinge"] = {"ok": hrep["ok"], "angles_deg": hrep["angles_deg"], "max_overlap_mm2": hrep["max_overlap_mm2"]}

    # 6. ECAD Buildability Gate (whenever PCBs/schematics exist; required only when explicit PCB/schematic/layout is requested)
    pcbs = [p for p in sorted(design_dir.rglob("*.kicad_pcb")) if "copper" not in p.parts]
    explicit_pcb_req = bool(re.search(r"\b(pcb|kicad|schematic|gerber|carrier\s+board)\b", SPEC.get("prompt", ""), re.I))
    if explicit_pcb_req and not pcbs:
        failures.append("ecad: expected at least one .kicad_pcb under design/ (cannot pass ECAD check vacuously)")
    if pcbs:
        gate = buildability_gate.audit_design(design_dir)
        for r in gate["pcbs"]:
            failures.extend(r["problems"])
        failures.extend(gate["bom_coverage"]["problems"])
        report["ecad"] = gate["pcbs"]

    return {"ok": not failures, "failures": failures, "report": report}


if __name__ == "__main__":
    res = run(Path(sys.argv[1]))
    print(json.dumps(res, ensure_ascii=False, indent=1))
    raise SystemExit(0 if res["ok"] else 1)
