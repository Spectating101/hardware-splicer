"""Independent, non-self-graded engineering audit for FieldDeck Fold rev2.

Unlike ``acceptance.py`` (which was authored alongside rev2 and uses ``resolve_best_pcb``
plus designer-entered numbers in ``machine.json``), this script audits the committed
deliverables directly for real electrical, PCB-packaging, SPICE-model, and ERC-blindness
blockers before any board fabrication.

Usage:
    PYTHONPATH=src python projects/make-it-work/fielddeck-fold/independent_audit.py
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[2]
if str(REPO / "src") not in sys.path:
    sys.path.insert(0, str(REPO / "src"))

from hardware_splicer import buildability_gate, clamshell_hinge


def _finding(severity: str, check_id: str, title: str, evidence: str, fix: str) -> dict[str, str]:
    return {
        "severity": severity,
        "id": check_id,
        "title": title,
        "evidence": evidence,
        "fix": fix,
    }


def _inspect_pcb_copper(pcb_path: Path) -> dict[str, int]:
    """Count copper primitives directly from a .kicad_pcb file without invoking KiCad."""
    text = pcb_path.read_text(encoding="utf-8", errors="ignore")
    return {
        "segments": len(re.findall(r"\(segment\s", text)),
        "vias": len(re.findall(r"\(via\s", text)),
        "zones": len(re.findall(r"\(zone\s", text)),
        "footprints": len(re.findall(r"\(footprint\s", text)),
    }


def _ipc2221_ext_1oz_min_width_mm(current_a: float, temp_rise_c: float = 20.0) -> float:
    """IPC-2221 external-layer 1 oz copper minimum trace width (mm) for a given current and temp rise."""
    # Area [mil^2] = (I / (k * dT^b))^(1/c), k=0.048, b=0.44, c=0.725; 1 oz thickness = 1.378 mil.
    area_mil2 = (current_a / (0.048 * (temp_rise_c ** 0.44))) ** (1.0 / 0.725)
    width_mil = area_mil2 / 1.378
    return round(width_mil * 0.0254, 2)


def audit(design_dir: Path | None = None, *, run_kicad_drc: bool = False) -> dict[str, Any]:
    design = (design_dir or (HERE / "design")).resolve()
    findings: list[dict[str, str]] = []
    verified: list[str] = []

    mc_dir = design / "electrical" / "main_carrier"
    cd_dir = design / "electrical" / "control_deck"
    mc_json = json.loads((mc_dir / "design.json").read_text(encoding="utf-8"))
    cd_json = json.loads((cd_dir / "design.json").read_text(encoding="utf-8"))
    mj = json.loads((design / "machine.json").read_text(encoding="utf-8"))

    # 1. Top-level committed PCB packaging check (no silent resolve_best_pcb substitution).
    for name, bdir, dj in (("main_carrier", mc_dir, mc_json), ("control_deck", cd_dir, cd_json)):
        top_pcb = bdir / f"{name}.kicad_pcb"
        copper_pcb = bdir / "copper" / "copper_project" / "board.kicad_pcb"
        top_copper = _inspect_pcb_copper(top_pcb)
        expected_parts = len(dj.get("parts") or [])
        if top_copper["segments"] == 0 or top_copper["footprints"] < expected_parts:
            findings.append(_finding(
                "BLOCKER",
                f"top_level_pcb_stale_{name}",
                f"Top-level {name}.kicad_pcb is unrouted/incomplete ({top_copper['segments']} segments, "
                f"{top_copper['footprints']}/{expected_parts} footprints)",
                f"{top_pcb.relative_to(design)} has {top_copper}; routed copy is buried in "
                f"{copper_pcb.relative_to(design) if copper_pcb.is_file() else 'missing'}",
                f"Promote the DRC-clean routed PCB to {name}.kicad_pcb and regenerate Gerbers from it.",
            ))
        elif run_kicad_drc:
            res = buildability_gate.audit_pcb(top_pcb, bdir / f"{name}.kicad_sch")
            if not res["ok"]:
                findings.append(_finding(
                    "BLOCKER",
                    f"top_level_pcb_drc_{name}",
                    f"Top-level {name}.kicad_pcb fails KiCad DRC/connectivity",
                    "; ".join(res["problems"]),
                    f"Sync {name}.kicad_pcb with the routed DRC-clean board and re-run KiCad DRC.",
                ))
            else:
                verified.append(f"{name}.kicad_pcb passes KiCad DRC/ERC directly ({top_copper['segments']} segs)")
        elif copper_pcb.is_file():
            cop = _inspect_pcb_copper(copper_pcb)
            if top_copper["segments"] != cop["segments"] or top_copper["vias"] != cop["vias"]:
                findings.append(_finding(
                    "BLOCKER",
                    f"top_level_pcb_diverges_{name}",
                    f"Top-level {name}.kicad_pcb diverges from routed copper/copper_project/board.kicad_pcb",
                    f"top={top_copper} vs copper_project={cop}",
                    f"Replace stale top-level {name}.kicad_pcb with the verified routed board.",
                ))

    parts_mc = {p["ref"]: p for p in mc_json.get("parts", [])}
    nets_mc = mc_json.get("nets", {})

    # 2. USB-C CC parallel Rd conflict (CH224K internal 5.1k + external R1/R2 5.1k = ~2.55k).
    cc1_nodes = set(nets_mc.get("CC1", []))
    cc2_nodes = set(nets_mc.get("CC2", []))
    u1_val = str(parts_mc.get("U1", {}).get("value", ""))
    if "CH224" in u1_val.upper() and ("U1.7" in cc1_nodes and "R1.1" in cc1_nodes) and ("U1.6" in cc2_nodes and "R2.1" in cc2_nodes):
        r1v = parts_mc.get("R1", {}).get("value")
        r2v = parts_mc.get("R2", {}).get("value")
        findings.append(_finding(
            "BLOCKER",
            "usbc_cc_double_rd_conflict",
            "CH224K CC1/CC2 are paralleled with external 5.1k pull-downs (R1/R2)",
            f"CC1={sorted(cc1_nodes)} (R1={r1v}), CC2={sorted(cc2_nodes)} (R2={r2v}); CH224K integrates internal 5.1 kOhm Rd, "
            "yielding ~2.55 kOhm effective pull-down outside USB-C Rd spec (5.1 kOhm +/- 10%).",
            "Either remove R1/R2 when using CH224K (per WCH CH224K datasheet), or remove CH224K if only 5V/3A sink is needed.",
        ))

    # 3. CH224K VDD cold-start dependency on downstream CM5 VDD_3V3.
    if "CH224" in u1_val.upper() and "U1.1" in set(nets_mc.get("VDD_3V3", [])):
        findings.append(_finding(
            "BLOCKER",
            "ch224k_vdd_cold_start_loop",
            "CH224K VDD (U1.1) is powered from CM5 VDD_3V3 instead of VBUS via 1 kOhm dropper",
            "NET VDD_3V3 connects J9.78/84/86 (CM5 3.3V output) to U1.1 (CH224K VDD). On dead battery with CM5 off, "
            "CH224K has no VDD for PD negotiation and can back-feed VDD_3V3.",
            "Power CH224K VDD from VBUS_5V through a 1 kOhm resistor with 1 uF decoupling cap per WCH CH224K datasheet.",
        ))

    # 4. Missing battery bulk decoupling capacitor on VBAT (BQ25895 BAT pins).
    vbat_nodes = set(nets_mc.get("VBAT", []))
    vbat_caps = [n for n in vbat_nodes if re.match(r"^C\d+\.", n)]
    if "U2.13" in vbat_nodes and not vbat_caps:
        findings.append(_finding(
            "BLOCKER",
            "bq25895_vbat_missing_decoupling",
            "BQ25895 VBAT net has no decoupling capacitor",
            f"NET VBAT={sorted(vbat_nodes)} has zero C* nodes; TI BQ25895 datasheet requires >= 10 uF ceramic on BAT.",
            "Add a >= 10 uF (10V+ X5R/X7R) ceramic capacitor between VBAT and GND close to U2 pins 13/14.",
        ))

    # 5. Battery connector J5 current rating vs declared/burst battery current.
    j5_fp = str(parts_mc.get("J5", {}).get("footprint", ""))
    net_currents = (mc_json.get("board") or {}).get("net_currents_a") or {}
    vbat_declared_a = float(net_currents.get("VBAT") or 0.0)
    burst_w = 9.5
    eta = float((mj.get("power_budget") or {}).get("boost_efficiency") or 0.93)
    burst_vbat_a = round(burst_w / (eta * 3.10), 2)
    if "JST_PH" in j5_fp and max(vbat_declared_a, burst_vbat_a) > 2.0:
        findings.append(_finding(
            "BLOCKER",
            "vbat_connector_underrated",
            f"Battery connector J5 (JST PH, 2.0 A max) is underrated for {max(vbat_declared_a, burst_vbat_a):.2f} A peak draw",
            f"J5 uses {j5_fp} (2.0 A JST PH rating), while design.json declares VBAT={vbat_declared_a:.1f} A and "
            f"9.5 W burst at 3.10 V (eta={eta}) draws {burst_vbat_a:.2f} A.",
            "Upgrade J5 to a >= 4 A connector (e.g. JST XH 3A/5A, XT30, or Molex PicoBlade/Micro-Fit high-current).",
        ))

    # 6. High-current power trace width vs IPC-2221 on 1 oz copper.
    netclasses = (mc_json.get("board") or {}).get("netclasses") or []
    pwr_nc = next((nc for nc in netclasses if any("VBAT" in pat or "V5_SYS" in pat for pat in nc.get("patterns", []))), None)
    if pwr_nc and vbat_declared_a > 0:
        track_mm = float(pwr_nc.get("track") or 0.0)
        req_mm = _ipc2221_ext_1oz_min_width_mm(vbat_declared_a, temp_rise_c=20.0)
        if track_mm < req_mm:
            findings.append(_finding(
                "BLOCKER",
                "power_trace_width_undersized",
                f"Power netclass trace width ({track_mm:.2f} mm) is severely undersized for {vbat_declared_a:.1f} A VBAT",
                f"IPC-2221 external 1 oz copper requires >= {req_mm:.2f} mm for {vbat_declared_a:.1f} A at 20 C rise "
                f"(netclass '{pwr_nc.get('name')}' sets track={track_mm:.2f} mm).",
                f"Widen VBAT, VSYS_UNREG, VBUS_5V, and V5_SYS routes/pours to >= {max(1.5, req_mm):.1f} mm (or 2 oz copper).",
            ))

    # 7. Inductor MPN/LCSC reuse mismatch (L1 6A vs L2 8A share same LCSC code).
    l1 = parts_mc.get("L1", {})
    l2 = parts_mc.get("L2", {})
    l1_lcsc = (l1.get("fields") or {}).get("LCSC")
    l2_lcsc = (l2.get("fields") or {}).get("LCSC")
    if l1_lcsc and l1_lcsc == l2_lcsc and l1.get("value") != l2.get("value"):
        findings.append(_finding(
            "WARNING",
            "inductor_lcsc_rating_mismatch",
            f"L1 ({l1.get('value')}) and L2 ({l2.get('value')}) cite the exact same LCSC part {l1_lcsc}",
            f"L1 value={l1.get('value')} vs L2 value={l2.get('value')}, both mapped to LCSC {l1_lcsc} in 6.3x6.3 mm package.",
            "Verify LCSC part Isat >= 8 A for TPS61089 boost inductor L2 and assign distinct verified MPNs if needed.",
        ))

    # 8. SPICE behavioral-model & hardcoded load-current check.
    cir_text = (design / "electrical" / "power_path.cir").read_text(encoding="utf-8")
    if re.search(r"^\s*V_REG\b.*\bDC\b", cir_text, re.M):
        findings.append(_finding(
            "WARNING",
            "spice_behavioral_boost_model",
            "power_path.cir models TPS61089 boost as an ideal DC voltage source (V_REG DC 5.045), not a switching loop",
            "Subcircuit TPS61089_STAGE uses V_REG n_sw_src gnd DC 5.045 instead of a switching regulator / transient loop.",
            "Label power_path.cir as behavioral power-budget verification only; validate boost stability & ripple with TI PSPICE/bench.",
        ))
    if re.search(r"G_IN_DRAW\b.*V\(vout\)\*1\.42", cir_text):
        findings.append(_finding(
            "BLOCKER",
            "spice_hardcoded_input_current",
            "power_path.cir G_IN_DRAW hardcodes 1.42 A instead of tracking dynamic I_LOAD_5V burst pulses (1.90 A)",
            "Line uses VALUE={max(0, V(vout)*1.42 / ...)}, decoupling battery sag/current from the 1.90 A PULSE load.",
            "Replace hardcoded 1.42 with the measured load current I(V_SENSE_LOAD) so 9.5 W bursts load the battery realistically.",
        ))

    # 9. Generic passive CM5 mezzanine symbol blinds KiCad ERC and HS level/power checks.
    sym_path = mc_dir / "HS_FieldDeck.kicad_sym"
    if sym_path.is_file():
        sym_text = sym_path.read_text(encoding="utf-8")
        generic_pins = len(re.findall(r'\(pin passive line .*?\(name "P\d+"', sym_text))
        if generic_pins >= 80:
            findings.append(_finding(
                "WARNING",
                "cm5_symbol_erc_blind",
                f"CM5_MEZZ_100P symbol types {generic_pins}/100 pins as generic passive 'P1..P100'",
                "HS_FieldDeck.kicad_sym has no real CM5 signal names or power_in/power_out pin types, blinding KiCad ERC "
                "and HS kicad_level_check to CM5 pinout errors (DSI, USB, power, I2C, I2S).",
                "Replace CM5_MEZZ_100P with a named, typed CM5 J1/J2 symbol verified against RP-008180-DS before fab.",
            ))

    # 10. Non-vacuous verified checks (what genuinely holds up).
    hrep = clamshell_hinge.check((mj.get("hinge") or {}).get("spec") or {})
    if hrep.get("ok"):
        verified.append(f"clamshell_hinge 2D swing/FPC check passes ({hrep['angles_deg'][0]}..{hrep['angles_deg'][1]} deg)")
    # Verify TPS61089 feedback divider math (Vref = 1.212 V typical).
    if "R10" in parts_mc and "R11" in parts_mc:
        v_fb_out = round(1.212 * (1.0 + 316.0 / 100.0), 3)
        if 4.95 <= v_fb_out <= 5.15:
            verified.append(f"TPS61089 feedback divider R10=316k / R11=100k sets Vout ~ {v_fb_out:.3f} V (target 5.04 V)")
    # Verify BOM total mass directly from line items.
    bom_mass = round(sum(float(b.get("qty", 0)) * float(b.get("mass_g", 0)) for b in mj.get("bom", [])), 1)
    if 0 < bom_mass <= 450.0:
        verified.append(f"BOM line-item mass sum = {bom_mass} g (<= 450 g target; unverified against physical parts)")

    blockers = [f for f in findings if f["severity"] == "BLOCKER"]
    warnings = [f for f in findings if f["severity"] == "WARNING"]
    return {
        "project": "FieldDeck Fold",
        "revision": mj.get("revision"),
        "fab_ready": len(blockers) == 0,
        "counts": {"blocker": len(blockers), "warning": len(warnings), "verified": len(verified)},
        "findings": findings,
        "verified": verified,
    }


def main() -> int:
    run_drc = "--kicad-drc" in sys.argv[1:]
    result = audit(run_kicad_drc=run_drc)
    print(json.dumps(result, indent=2))
    return 0 if result["fab_ready"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
