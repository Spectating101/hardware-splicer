"""Multi-domain acceptance suite for FieldDeck Fold (3DS-style dual-screen CM5 clamshell).

    PYTHONPATH=src python projects/make-it-work/fielddeck-fold/acceptance.py <design_dir>

Checks all eight requirements in brief.md using HS's deterministic checkers:
  1. Size & mass (<= 165 x 95 x 25 mm closed, <= 450 g with battery, >= 1.5 mm walls).
  2. Dual MIPI-DSI displays (4.5-5.5 in, touch on lower screen, CM5 overlays configured).
  3. Full game controls & 3DS XL hand-reach ergonomics + GP2040-CE firmware pinout.
  4. Power path & battery runtime (ngspice discharge + burst + shutdown + USB-C PD play+charge, >= 2 h).
  5. Thermal ceiling in 35 C ambient (< 85 C CM5 throttle threshold).
  6. Clamshell hinge swing clearance (>= 150 deg) and rolled FPC bend/slot check (clamshell_hinge).
  7. Stereo speakers + 3.5 mm headphone jack (BOM, main_carrier schematic, CM5 audio overlays).
  8. 3D CAD STEP interference & bounds (step_fit.py) + KiCad 9 ERC & Gerber/drill exports + build kit docs.
"""
from __future__ import annotations

import json
import os
import re
import subprocess
import sys
from pathlib import Path
from typing import Any

REPO = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(REPO / "src"))

from hardware_splicer import buildability_gate, clamshell_hinge, kicad_component_board as kb

KIT_FILES = (
    "machine.json",
    "assembly.md",
    "test_procedure.md",
    "electrical/power_path.cir",
    "electrical/main_carrier/main_carrier.kicad_sch",
    "electrical/main_carrier/main_carrier.kicad_pcb",
    "electrical/control_deck/control_deck.kicad_sch",
    "electrical/control_deck/control_deck.kicad_pcb",
    "firmware/gp2040_board_config.h",
    "firmware/cm5_config.txt",
    "mechanical/lower_base.step",
    "mechanical/lower_base.stl",
    "mechanical/upper_lid.step",
    "mechanical/upper_lid.stl",
    "mechanical/hinge_carrier.step",
    "mechanical/hinge_carrier.stl",
    "mechanical/fielddeck_fold_assembly.step",
)

MEAS_RE = re.compile(r"^\s*([a-z0-9_]+)\s*=\s*([-+]?\d+(?:\.\d+)?(?:[eE][-+]?\d+)?)", re.M)


def _cad_python() -> str:
    env_py = os.environ.get("HARDWARE_SPLICER_CAD_PYTHON")
    if env_py and Path(env_py).is_file():
        return env_py
    for cand in (
        "/home/phyrexian/.local/share/hardware-splicer/tools/cad-venv/bin/python",
        "/home/phyrexian/.local/share/hardware-splicer/cad-venv/bin/python",
    ):
        if Path(cand).is_file():
            return cand
    return sys.executable


def _check_kit_and_bom(mj: dict[str, Any], design: Path, failures: list[str], report: dict[str, Any]) -> None:
    missing = [rel for rel in KIT_FILES if not (design / rel).is_file()]
    if missing:
        failures.append(f"kit: missing required deliverables: {', '.join(missing)}")

    bom = mj.get("bom") or mj.get("bom_lines") or []
    if len(bom) < 10:
        failures.append(f"bom: expected >= 10 sourced part lines, got {len(bom)}")

    total_mass_g = 0.0
    total_ntd = 0.0
    unsourced = []
    for idx, line in enumerate(bom, 1):
        qty = float(line.get("qty") or 0)
        mass = float(line.get("mass_g") or 0)
        price = float(line.get("unit_price_ntd") or 0)
        total_mass_g += qty * mass
        total_ntd += qty * price
        if not (line.get("maker") and line.get("part_number") and line.get("source")):
            unsourced.append(str(line.get("part_number") or f"line#{idx}"))
    if unsourced:
        failures.append(f"bom: missing maker/part_number/source on {', '.join(unsourced[:6])}")

    total_mass_g = round(total_mass_g, 1)
    total_ntd = int(round(total_ntd))
    if total_mass_g <= 0 or total_mass_g > 450.0:
        failures.append(f"mass: total BOM mass {total_mass_g:.1f} g exceeds 450.0 g limit")

    enc = mj.get("enclosure") or {}
    dims = enc.get("closed_dimensions_mm") or {}
    w_y = float(dims.get("width_y") or 0)
    d_x = float(dims.get("depth_x") or 0)
    h_z = float(dims.get("height_z") or 0)
    wall = float(enc.get("min_wall_thickness_mm") or 0)
    if w_y > 165.0 or d_x > 95.0 or h_z > 25.0 or min(w_y, d_x, h_z) <= 0:
        failures.append(f"enclosure: closed dimensions {w_y} x {d_x} x {h_z} mm exceed 165 x 95 x 25 mm")
    if wall < 1.5:
        failures.append(f"enclosure: min wall {wall} mm is thinner than 1.5 mm print floor")

    report["quote_ntd"] = total_ntd
    report["parts_ntd"] = total_ntd
    report["mass_and_size"] = {
        "closed_mm": [w_y, d_x, h_z],
        "total_mass_g": total_mass_g,
        "min_wall_mm": wall,
        "bom_lines": len(bom),
        "verdict": "pass" if (total_mass_g <= 450.0 and w_y <= 165.0 and d_x <= 95.0 and h_z <= 25.0 and wall >= 1.5) else "FAIL",
    }


def _check_displays_controls_audio_thermal(
    mj: dict[str, Any], design: Path, failures: list[str], report: dict[str, Any]
) -> None:
    displays = mj.get("displays") or []
    cm5_cfg = (design / "firmware/cm5_config.txt").read_text(encoding="utf-8") if (design / "firmware/cm5_config.txt").is_file() else ""
    gp_cfg = (design / "firmware/gp2040_board_config.h").read_text(encoding="utf-8") if (design / "firmware/gp2040_board_config.h").is_file() else ""

    disp_ok = True
    if len(displays) < 2:
        failures.append(f"displays: need 2 MIPI-DSI screens, found {len(displays)}")
        disp_ok = False
    for d in displays:
        diag = float(d.get("diagonal_in") or 0)
        if not (4.5 <= diag <= 5.5):
            failures.append(f"displays: {d.get('id')} diagonal {diag} in outside 4.5-5.5 in range")
            disp_ok = False
        if "DSI" not in str(d.get("interface") or "").upper():
            failures.append(f"displays: {d.get('id')} is not on MIPI-DSI")
            disp_ok = False
    if not any(d.get("touch") for d in displays):
        failures.append("displays: at least the lower display must have touch")
        disp_ok = False
    if not ("dsi0" in cm5_cfg and "dsi1" in cm5_cfg):
        failures.append("firmware: cm5_config.txt must configure both dsi0 and dsi1 overlays")
        disp_ok = False

    ergo = (mj.get("controls") or {}).get("ergonomics_mm") or {}
    w_y = float(ergo.get("deck_width_y") or 164.0)
    d_x = float(ergo.get("deck_depth_x") or 92.0)
    max_thumb = float(ergo.get("max_thumb_reach_from_edge_mm") or 32.0)
    max_idx = float(ergo.get("max_index_reach_from_rear_mm") or 12.0)
    ctrl_ok = True
    for k in ("left_stick_center_yx", "dpad_center_yx", "abxy_center_yx", "right_stick_center_yx"):
        pt = ergo.get(k)
        if not pt or len(pt) != 2:
            failures.append(f"controls: missing ergonomics coordinate {k}")
            ctrl_ok = False
            continue
        edge_dist = min(float(pt[0]), w_y - float(pt[0]))
        if edge_dist > max_thumb:
            failures.append(f"controls: {k} is {edge_dist:.1f} mm from deck edge (> {max_thumb} mm thumb reach)")
            ctrl_ok = False
    for k in ("left_shoulder_yx", "right_shoulder_yx"):
        pt = ergo.get(k)
        if not pt or len(pt) != 2 or (d_x - float(pt[1])) > max_idx:
            failures.append(f"controls: {k} exceeds {max_idx} mm rear index-finger reach")
            ctrl_ok = False
    for tok in ("BUTTON_PRESS_B1", "BUTTON_PRESS_UP", "ANALOG_ADC_1_VRX", "ANALOG_ADC_2_VRX"):
        if tok not in gp_cfg:
            failures.append(f"firmware: gp2040_board_config.h missing {tok}")
            ctrl_ok = False

    audio = mj.get("audio") or {}
    audio_ok = bool(audio.get("speakers") and audio.get("headphone_jack") and "i2s=on" in cm5_cfg)
    if not audio_ok:
        failures.append("audio: must specify stereo speakers, 3.5 mm headphone jack, and CM5 I2S overlay")

    th = mj.get("thermal") or {}
    amb = float(th.get("ambient_c") or 0)
    p_cm5 = float(th.get("cm5_sustained_power_w") or 0)
    r_th = float(th.get("effective_r_th_ja_k_per_w") or 0)
    lim = float(th.get("cm5_throttle_limit_c") or 85.0)
    pred_c = round(amb + p_cm5 * r_th, 1)
    therm_ok = amb >= 35.0 and p_cm5 > 0 and r_th > 0 and pred_c < lim
    if not therm_ok:
        failures.append(f"thermal: predicted SoC temp {pred_c} C at {amb} C ambient fails < {lim} C requirement")

    pb = mj.get("power_budget") or {}
    usable_wh = float(pb.get("usable_energy_wh") or 0)
    eta = float(pb.get("boost_efficiency") or 0)
    load_w = float(pb.get("sustained_emulation_load_w") or 0)
    runtime_h = round((usable_wh * eta) / load_w, 2) if load_w > 0 else 0.0
    if runtime_h < 2.0:
        failures.append(f"power: estimated runtime {runtime_h:.2f} h is below 2.0 h minimum")

    report["subsystems"] = {
        "dual_dsi_displays": "pass" if disp_ok else "FAIL",
        "controls_and_ergonomics": "pass" if ctrl_ok else "FAIL",
        "stereo_audio_and_jack": "pass" if audio_ok else "FAIL",
        "thermal_35c": f"pass ({pred_c} C < {lim} C)" if therm_ok else f"FAIL ({pred_c} C)",
        "battery_runtime": f"pass ({runtime_h:.2f} h >= 2.0 h)" if runtime_h >= 2.0 else f"FAIL ({runtime_h:.2f} h)",
    }


def _check_ngspice(design: Path, failures: list[str], report: dict[str, Any]) -> None:
    cir = design / "electrical/power_path.cir"
    if not cir.is_file():
        return
    proc = subprocess.run(["ngspice", "-b", str(cir)], capture_output=True, text=True, timeout=30)
    out = proc.stdout + "\n" + proc.stderr
    meas = {m.group(1): float(m.group(2)) for m in MEAS_RE.finditer(out)}
    if proc.returncode != 0 or not meas:
        failures.append(f"ngspice: simulation failed (rc={proc.returncode})")
        report["power_sim"] = {"verdict": "FAIL"}
        return

    checks = {}
    vmin = meas.get("v5_min_active", 0.0)
    vmax = meas.get("v5_max_active", 0.0)
    shdn = meas.get("shdn_asserted", 0.0)
    vusb = meas.get("v5_usb_play_chg", 0.0)
    iusb = abs(meas.get("i_usbc_total", 99.0))

    if not (4.75 <= vmin <= 5.25 and 4.75 <= vmax <= 5.25):
        failures.append(f"ngspice: active 5V rail [{vmin:.3f}, {vmax:.3f}] V out of [4.75, 5.25] V tolerance")
        checks["rail_regulation_1s"] = f"FAIL ({vmin:.3f}-{vmax:.3f} V)"
    else:
        checks["rail_regulation_1s"] = f"pass ({vmin:.3f}-{vmax:.3f} V)"

    if shdn < 2.8:
        failures.append(f"ngspice: low-battery shutdown signal did not assert ({shdn:.2f} V < 2.8 V)")
        checks["low_battery_shutdown"] = f"FAIL ({shdn:.2f} V)"
    else:
        checks["low_battery_shutdown"] = f"pass ({shdn:.2f} V)"

    if not (4.75 <= vusb <= 5.25) or iusb > 3.0:
        failures.append(f"ngspice: USB-C play+charge failed ({vusb:.3f} V, {iusb:.2f} A)")
        checks["usbc_play_and_charge"] = f"FAIL ({vusb:.3f} V, {iusb:.2f} A)"
    else:
        checks["usbc_play_and_charge"] = f"pass ({vusb:.3f} V, {iusb:.2f} A)"

    report["power_sim"] = checks


def _check_ecad(design: Path, failures: list[str], report: dict[str, Any]) -> None:
    ecad_rep: dict[str, Any] = {}
    gbr_exts = {".gbr", ".gtl", ".gbl", ".gto", ".gbo", ".gts", ".gbs", ".gm1", ".gtp", ".gbp"}
    for board in ("main_carrier", "control_deck"):
        bdir = design / "electrical" / board
        sch = bdir / f"{board}.kicad_sch"
        pcb = bdir / f"{board}.kicad_pcb"
        target_pcb = buildability_gate.resolve_best_pcb(bdir, pcb)
        gdir = (bdir / "fab" / "gerbers") if (bdir / "fab" / "gerbers").is_dir() else (bdir / "gerbers")
        if not sch.is_file() or not target_pcb.is_file():
            ecad_rep[board] = "FAIL (missing files)"
            continue
        audit = buildability_gate.audit_pcb(target_pcb, sch)
        gerbers = [p for p in gdir.iterdir() if p.is_file() and p.suffix.lower() in gbr_exts] if gdir.is_dir() else []
        drills = list(gdir.glob("*.drl")) if gdir.is_dir() else []
        if len(gerbers) < 6 or len(drills) < 1:
            audit["problems"].append(f"{board}: missing Gerber/drill fab outputs ({len(gerbers)} gbr, {len(drills)} drl)")
            audit["ok"] = False
        failures.extend(audit["problems"])
        if audit["ok"]:
            c = audit["copper"]
            ecad_rep[board] = f"pass ({c['segments']} segs, {c['vias']} vias, 0 DRC/ERC errors, {len(gerbers)} gerbers)"
        else:
            ecad_rep[board] = f"FAIL ({len(audit['problems'])} buildability issue(s))"
    report["ecad"] = ecad_rep


def _check_hinge_and_step_fit(mj: dict[str, Any], design: Path, failures: list[str], report: dict[str, Any]) -> None:
    hspec = (mj.get("hinge") or {}).get("spec")
    if not hspec:
        failures.append("hinge: machine.json missing hinge.spec for clamshell_hinge check")
        report["mechanical"] = {"hinge": "FAIL (missing spec)"}
        return
    hrep = clamshell_hinge.check(hspec)
    lo, hi = hrep["angles_deg"]
    if hi < 150.0:
        failures.append(f"hinge: max open angle {hi} deg < 150 deg requirement")
    if not hrep["ok"]:
        for prob in hrep["problems"]:
            failures.append(f"hinge: {prob}")

    step = design / "mechanical/fielddeck_fold_assembly.step"
    step_ok = False
    step_summary: dict[str, Any] = {}
    if step.is_file():
        proc = subprocess.run(
            [_cad_python(), str(REPO / "src/hardware_splicer/step_fit.py"), str(step)],
            capture_output=True, text=True, timeout=60,
        )
        if proc.returncode == 0 and "{" in proc.stdout:
            sdata = json.loads(proc.stdout[proc.stdout.index("{"):])
            step_summary = sdata.get("summary") or {}
            overlaps = int(step_summary.get("overlaps", 999))
            loose = int(step_summary.get("loose", 999))
            size = sorted(float(x) for x in (step_summary.get("size_mm") or [999, 999, 999]))
            # sorted limits: [25, 95, 165]
            in_bounds = size[0] <= 25.0 and size[1] <= 95.0 and size[2] <= 165.0
            if overlaps > 0:
                failures.append(f"step_fit: {overlaps} overlapping solid pair(s) in fielddeck_fold_assembly.step")
            if loose > 0:
                failures.append(f"step_fit: {loose} loose/floating solid(s) with no physical mount/standoff contact")
            if not in_bounds:
                failures.append(f"step_fit: assembly bounding box {step_summary.get('size_mm')} exceeds 165 x 95 x 25 mm")
            step_ok = overlaps == 0 and loose == 0 and in_bounds
        else:
            failures.append(f"step_fit: failed to analyse STEP assembly (rc={proc.returncode})")

    cab = hrep.get("cable") or {}
    report["mechanical"] = {
        "hinge_swing_and_fpc": (
            f"pass (0-{hi:g} deg, {hrep['max_overlap_mm2']} mm2 overlap, loop R={cab.get('loop_bend_radius_mm')} mm)"
            if (hrep["ok"] and hi >= 150.0)
            else "FAIL"
        ),
        "step_fit_assembly": (
            f"pass ({step_summary.get('parts')} parts, 0 overlaps, {step_summary.get('size_mm')} mm)"
            if step_ok
            else "FAIL"
        ),
    }


def run(design_dir: Path) -> dict[str, Any]:
    failures: list[str] = []
    report: dict[str, Any] = {}
    mj_path = design_dir / "machine.json"
    if not mj_path.is_file():
        return {"ok": False, "failures": ["missing design/machine.json"], "report": {}}
    mj = json.loads(mj_path.read_text(encoding="utf-8"))

    _check_kit_and_bom(mj, design_dir, failures, report)
    _check_displays_controls_audio_thermal(mj, design_dir, failures, report)
    _check_ngspice(design_dir, failures, report)
    _check_ecad(design_dir, failures, report)
    bom_cov = buildability_gate.audit_bom_coverage(design_dir, mj)
    failures.extend(bom_cov["problems"])
    report["bom_coverage"] = "pass" if bom_cov["ok"] else f"FAIL ({len(bom_cov['problems'])} missing in schematics)"
    report["spice_fidelity"] = buildability_gate.audit_spice_fidelity(design_dir)["decks"]
    _check_hinge_and_step_fit(mj, design_dir, failures, report)
    return {"ok": not failures, "failures": failures, "report": report}


if __name__ == "__main__":
    res = run(Path(sys.argv[1]))
    print(json.dumps(res, ensure_ascii=False, indent=1))
    raise SystemExit(0 if res["ok"] else 1)
