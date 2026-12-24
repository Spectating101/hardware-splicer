"""Deterministic hardware buildability gate for ECAD PCBs, BOM-to-schematic coverage, MCAD assemblies, and SPICE fidelity.

Prevents simulation-passing or ERC-only placeholders from being reported as buildable hardware:
  - ECAD PCB: requires real routed copper segments, 0 DRC errors, 0 unconnected items, and 0 schematic-parity errors
    via ``kicad-cli pcb drc`` (supports KiCad 9 local boards and KiCad 10 routed boards via ``copper_route``).
  - ECAD schematic completeness: checks MCU boot essentials (e.g. RP2040 external QSPI flash, 12 MHz crystal on XIN,
    TESTEN grounded, RUN tied, decoupling caps) and verifies major ICs/mezzanine connectors in ``machine.json`` BOM
    actually exist in the design's KiCad schematics.
  - MCAD assembly: runs ``step_fit.py`` and fails on any solid overlap OR loose/floating parts with no physical support.
  - SPICE fidelity: classifies ``.cir`` files as ``component_level`` vs ``behavioral_screening_only`` when behavioral
    ``B`` sources / ``tanh()`` abstractions replace physical switching/device models.
"""
from __future__ import annotations

import json
import math
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any

from . import bounded_process
from . import kicad_component_board as kb
from . import run_cache
from . import state_paths

SCHEMA = "hardware_splicer.buildability_gate.v1"
STEP_FIT_S = 300  # it takes seconds on a free machine, over 90 s on a busy one
POSE_FIT_S = 30  # for each other position of the machine: 5 s on a free one
FIT_SOURCE = ("step_fit.py", "scene_fit.py")

_RE_SEGMENT = re.compile(r"\(segment\s")
_RE_VIA = re.compile(r"\(via\s")
_RE_ZONE = re.compile(r"\(zone\s")
_RE_FOOTPRINT = re.compile(r"\(footprint\s")
_RE_KICAD_VER = re.compile(r"\(version\s+(\d+)\)")

_RE_RP2040 = re.compile(r"RP2040", re.I)
_RE_QSPI_FLASH = re.compile(r"(W25Q\w+|GD25Q\w+|MX25\w+|AT25\w+|IS25\w+|S25FL\w+)", re.I)
_RE_CRYSTAL = re.compile(r"Crystal|Oscillator|12\s*MHz", re.I)
_RE_CAP_REF = re.compile(r"^C\d+$", re.I)

# Major BOM part tokens that, if purchased for a custom PCB build, must actually appear as real schematic components
_MAJOR_BOM_PATTERNS: tuple[tuple[str, re.Pattern[str], re.Pattern[str]], ...] = (
    ("CM5 mezzanine connector (100-pin)", re.compile(r"10164227|DF40|mezzanine.*CM5|CM5.*receptacle", re.I),
     re.compile(r"10164227|DF40|Conn_02x50|HSEC8|SS4-50|2x50|CM5_MEZZ", re.I)),
    ("RP2040 MCU", re.compile(r"RP2040", re.I), re.compile(r"RP2040", re.I)),
    ("BQ25895 charger IC", re.compile(r"BQ25895", re.I), re.compile(r"BQ25895", re.I)),
    ("TPS61088/89 boost IC", re.compile(r"TPS6108[89]", re.I), re.compile(r"TPS6108[89]", re.I)),
    ("MAX98357A audio amp", re.compile(r"MAX98357", re.I), re.compile(r"MAX98357", re.I)),
    ("PCM5102A audio DAC", re.compile(r"PCM5102", re.I), re.compile(r"PCM5102", re.I)),
)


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


def _run_drc_any_version(pcb: Path, out_dir: Path) -> dict[str, Any]:
    """Run kicad-cli pcb drc on KiCad 9 or KiCad 10 boards."""
    head = pcb.read_text(encoding="utf-8", errors="ignore")[:400]
    m = _RE_KICAD_VER.search(head)
    ver = int(m.group(1)) if m else 0
    if ver >= 20250101:
        from .copper_route import kicad10_cli
        report = out_dir / "drc.json"
        cmd = [*kicad10_cli(out_dir, pcb.parent), "pcb", "drc", "--format", "json", "--severity-all",
               "--output", str(report), str(pcb)]
        subprocess.run(cmd, capture_output=True, text=True, timeout=300)
        data = json.loads(report.read_text(encoding="utf-8"))
        out: dict[str, Any] = {"report": report.name, "kicad_version": data.get("kicad_version")}
        for key in ("violations", "unconnected_items", "schematic_parity"):
            items = data.get(key) or []
            out[key] = {
                "errors": sum(1 for v in items if v.get("severity") == "error"),
                "warnings": sum(1 for v in items if v.get("severity") == "warning"),
                "items": items,
            }
        return out
    return kb.run_drc(pcb, out_dir)


def inspect_pcb_copper(pcb_path: Path) -> dict[str, int]:
    """Count copper primitives directly from a ``.kicad_pcb`` file without running KiCad."""
    text = Path(pcb_path).read_text(encoding="utf-8", errors="ignore")
    return {
        "segments": len(_RE_SEGMENT.findall(text)),
        "vias": len(_RE_VIA.findall(text)),
        "zones": len(_RE_ZONE.findall(text)),
        "footprints": len(_RE_FOOTPRINT.findall(text)),
    }


def audit_pcb(pcb_path: Path, sch_path: Path | None = None) -> dict[str, Any]:
    """Check one KiCad PCB (+ optional companion schematic) for real routability, DRC, and MCU bootability."""
    pcb_path = Path(pcb_path).resolve()
    copper = inspect_pcb_copper(pcb_path)
    segments = copper["segments"]
    vias = copper["vias"]
    zones = copper["zones"]
    footprints = copper["footprints"]

    problems: list[str] = []
    if footprints == 0:
        problems.append(f"{pcb_path.name}: contains 0 footprints")
    if segments == 0:
        problems.append(f"{pcb_path.name}: unrouted board (0 copper trace segments)")

    drc_summary: dict[str, Any] = {}
    with tempfile.TemporaryDirectory(prefix="hs_drc_") as tmp:
        try:
            drc = _run_drc_any_version(pcb_path, Path(tmp))
            v_err = int(drc["violations"]["errors"])
            u_cnt = len(drc["unconnected_items"]["items"])
            p_err = int(drc["schematic_parity"]["errors"])
            drc_summary = {
                "kicad_version": drc.get("kicad_version"),
                "drc_errors": v_err,
                "drc_warnings": int(drc["violations"]["warnings"]),
                "unconnected_items": u_cnt,
                "schematic_parity_errors": p_err,
            }
            if v_err > 0:
                problems.append(f"{pcb_path.name}: {v_err} KiCad DRC error(s)")
            if u_cnt > 0:
                problems.append(f"{pcb_path.name}: {u_cnt} unconnected item(s) (board not fully routed)")
            if p_err > 0:
                problems.append(f"{pcb_path.name}: {p_err} schematic-parity error(s)")
        except Exception as exc:
            problems.append(f"{pcb_path.name}: DRC execution failed ({exc})")

    sch_checks: dict[str, Any] = {}
    if sch_path is None:
        cand = pcb_path.with_suffix(".kicad_sch")
        if cand.is_file():
            sch_path = cand

    if sch_path and sch_path.is_file():
        sch_text = sch_path.read_text(encoding="utf-8", errors="ignore")
        with tempfile.TemporaryDirectory(prefix="hs_erc_") as tmp:
            try:
                erc = kb.run_erc(sch_path, Path(tmp))
                sch_checks["erc_errors"] = erc["errors"]
                sch_checks["erc_warnings"] = erc["warnings"]
                if erc["errors"] > 0:
                    problems.append(f"{sch_path.name}: {erc['errors']} KiCad ERC error(s)")
            except Exception as exc:
                problems.append(f"{sch_path.name}: ERC failed ({exc})")
        try:
            rb = kb.schematic_netlist(sch_path)
            parts = rb.get("components") or rb.get("parts") or {}
            nets = rb.get("nets") or {}
            sch_checks["parts"] = len(parts)
            sch_checks["nets"] = len([n for n in nets if not n.startswith("unconnected-(")])
            _check_mcu_bootability(sch_path.name, parts, nets, problems, sch_checks)
            _check_cm5_carrier(sch_path.name, parts, nets, problems, sch_checks)
        except Exception as exc:
            problems.append(f"{sch_path.name}: netlist readback failed ({exc})")

    return {
        "pcb": pcb_path.name,
        "routed": segments > 0 and drc_summary.get("unconnected_items", 1) == 0,
        "copper": {"segments": segments, "vias": vias, "zones": zones, "footprints": footprints},
        "drc": drc_summary,
        "schematic": sch_checks,
        "problems": problems,
        "ok": not problems,
    }


def _pin_net(nets: dict[str, list[str]], ref: str, pin: str) -> str | None:
    target = f"{ref}.{pin}"
    for net, endpoints in nets.items():
        if net.startswith("unconnected-("):
            continue
        if target in endpoints:
            return net
    return None


def _check_mcu_bootability(
    sch_name: str,
    parts: dict[str, dict[str, Any]],
    nets: dict[str, list[str]],
    problems: list[str],
    out: dict[str, Any],
) -> None:
    """Enforce real silicon boot essentials on known MCUs (currently RP2040)."""
    rp_refs = [
        ref for ref, meta in parts.items()
        if _RE_RP2040.search(f"{meta.get('lib_id', '')} {meta.get('value', '')} {meta.get('footprint', '')}")
    ]
    if not rp_refs:
        return
    all_part_text = " ".join(
        f"{m.get('lib_id', '')} {m.get('value', '')} {m.get('footprint', '')}" for m in parts.values()
    )
    caps = [ref for ref in parts if _RE_CAP_REF.match(ref)]
    boot_issues: list[str] = []

    if not _RE_QSPI_FLASH.search(all_part_text):
        boot_issues.append("RP2040 has no external QSPI NOR flash IC (e.g. W25Q16JV) — cannot boot")
    if not _RE_CRYSTAL.search(all_part_text):
        boot_issues.append("RP2040 has no 12 MHz crystal/oscillator on XIN/XOUT — USB HID requires crystal clock")
    if len(caps) < 4:
        boot_issues.append(f"RP2040 board has only {len(caps)} capacitor(s); needs decoupling on IOVDD/DVDD/VREG_1V1/USB_VDD")

    for ref in rp_refs:
        sclk_net = _pin_net(nets, ref, "52")
        ss_net = _pin_net(nets, ref, "56")
        xin_net = _pin_net(nets, ref, "20")
        run_net = _pin_net(nets, ref, "26")
        testen_net = _pin_net(nets, ref, "19")
        if not sclk_net or not ss_net:
            boot_issues.append(f"{ref}: QSPI_SCLK (pin 52) or QSPI_SS (pin 56) is unconnected")
        if not xin_net:
            boot_issues.append(f"{ref}: XIN (pin 20) is unconnected")
        if not run_net:
            boot_issues.append(f"{ref}: RUN reset pin (pin 26) is floating")
        if not testen_net or "GND" not in testen_net.upper():
            boot_issues.append(f"{ref}: TESTEN (pin 19) is not tied to GND")

    out["rp2040_bootable"] = not boot_issues
    for issue in boot_issues:
        problems.append(f"{sch_name}: {issue}")


def _check_cm5_carrier(
    sch_name: str,
    parts: dict[str, dict[str, Any]],
    nets: dict[str, list[str]],
    problems: list[str],
    out: dict[str, Any],
) -> None:
    """Enforce Raspberry Pi CM5 mezzanine pinout essentials and stereo MAX98357A channel wiring."""
    j1_refs = [
        ref for ref, meta in parts.items()
        if re.search(r"CM5_J1|CM5_MEZZ_J1|CM5.*J1", f"{meta.get('value', '')} {meta.get('footprint', '')}", re.I)
    ]
    cm5_issues: list[str] = []
    for ref in j1_refs:
        vref_net = _pin_net(nets, ref, "78")
        v33_net = _pin_net(nets, ref, "84") or _pin_net(nets, ref, "86")
        if not vref_net:
            cm5_issues.append(f"{ref}: CM5 GPIO_VREF (pin 78) is unconnected — must tie to CM5_3.3V (84/86) or CM5_1.8V")
        elif v33_net and vref_net != v33_net and "1V8" not in vref_net.upper() and "3V3" not in vref_net.upper():
            cm5_issues.append(f"{ref}: CM5 GPIO_VREF (pin 78) is on {vref_net}, expected CM5_3.3V ({v33_net}) or 1.8V")

        missing_5v = [p for p in ("77", "79", "81", "83", "85", "87") if not _pin_net(nets, ref, p)]
        if missing_5v:
            cm5_issues.append(f"{ref}: CM5 5V input pin(s) {', '.join(missing_5v)} unconnected (wire all 6 pins 77..87)")

        pmic_en_net = _pin_net(nets, ref, "99")
        if pmic_en_net and re.search(r"USB|DSI|I2C|I2S", pmic_en_net, re.I):
            cm5_issues.append(f"{ref}: CM5 PMIC_Enable (pin 99) is shorted to data net {pmic_en_net}")

    if j1_refs:
        out["cm5_carrier_pinout_ok"] = not cm5_issues
        for issue in cm5_issues:
            problems.append(f"{sch_name}: {issue}")

    # Stereo MAX98357A check: two amps on one board must not share identical ~SD_MODE tied straight to VDD (mono-left)
    max_refs = [
        ref for ref, meta in parts.items()
        if re.search(r"MAX98357", f"{meta.get('lib_id', '')} {meta.get('value', '')}", re.I)
    ]
    if len(max_refs) >= 2:
        sd_nets = [_pin_net(nets, r, "4") for r in max_refs]
        if all(sd_nets) and len(set(sd_nets)) == 1:
            problems.append(
                f"{sch_name}: stereo MAX98357A amps ({', '.join(max_refs)}) share identical ~SD_MODE net {sd_nets[0]} "
                "(both will output the same mono channel; bias Right channel into 0.77-1.40 V)"
            )
            out["stereo_max98357_ok"] = False
        else:
            out["stereo_max98357_ok"] = True


def audit_bom_coverage(design_dir: Path, mj: dict[str, Any]) -> dict[str, Any]:
    """Ensure major ICs and mezzanine connectors listed in machine.json BOM appear as real schematic components."""
    bom = mj.get("bom") or mj.get("bom_lines") or []
    sch_files = sorted(design_dir.rglob("*.kicad_sch"))
    comp_tokens: list[str] = []
    for sch in sch_files:
        try:
            rb = kb.schematic_netlist(sch)
            for ref, meta in (rb.get("components") or {}).items():
                comp_tokens.append(f"{ref} {meta.get('value', '')} {meta.get('footprint', '')}")
        except Exception:
            continue
    comp_corpus = "\n".join(comp_tokens)

    problems: list[str] = []
    checked: list[dict[str, Any]] = []
    for label, bom_re, sch_re in _MAJOR_BOM_PATTERNS:
        in_bom = any(
            bom_re.search(f"{b.get('part', '')} {b.get('item', '')} {b.get('part_number', '')}")
            for b in bom
        )
        if not in_bom:
            continue
        in_sch = bool(sch_re.search(comp_corpus))
        checked.append({"component": label, "in_bom": True, "in_schematics": in_sch})
        if not in_sch:
            problems.append(f"bom_coverage: '{label}' is listed in machine.json BOM but absent from all KiCad schematics")

    return {"checked": checked, "problems": problems, "ok": not problems}


def _short(part: str) -> str:
    """The thing and its body, as a designer named them: red_strobe/case_plastic."""
    return "/".join(part.split("/")[-2:])


def fit_advice(data: dict[str, Any], most: int = 10) -> tuple[list[str], list[str]]:
    """(one line for each overlap, one for each loose part): which parts, where, and how far to move one of them. From the
    boxes round the parts, so a hint for the designer; the count that decides is the solids' own."""
    boxes = {p["part"]: p["bbox_mm"] for p in data.get("parts") or [] if p.get("bbox_mm")}
    fit, clash, loose = data.get("fit") or {}, [], []
    for q in sorted((q for q in fit.get("pairs") or [] if q.get("kind") == "overlap"), key=lambda q: -(q.get("overlap_mm3") or 0))[:most]:
        a, b = q["a"], q["b"]
        line = f"{_short(a)} and {_short(b)} share {q.get('overlap_mm3') or 0:.0f} mm3"
        if a in boxes and b in boxes:
            A, B = boxes[a], boxes[b]
            if math.prod(A[i + 3] - A[i] for i in range(3)) > math.prod(B[i + 3] - B[i] for i in range(3)):
                a, b, A, B = b, a, B, A
            low, high = [max(A[i], B[i]) for i in range(3)], [min(A[i + 3], B[i + 3]) for i in range(3)]
            line += " around (" + ", ".join(f"{(low[i] + high[i]) / 2:.1f}" for i in range(3)) + ")"
            ways = [(B[i + 3] - A[i], f"+{'xyz'[i]}") for i in range(3)] + [(A[i + 3] - B[i], f"-{'xyz'[i]}") for i in range(3)]
            by, way = min(ways)
            line += f": move the whole {(a.split('/')[-2:-1] or [a])[0]} {by + 0.2:.1f} mm to {way}, or cut an opening for it" if by < 15 else f": {_short(a)} goes through it, so cut an opening for it or move it clear"
        clash.append(line)
    for a in (fit.get("loose_parts") or [])[:most]:
        A, found = boxes.get(a), []
        for b, B in boxes.items():
            if A and b != a:
                gap = [max(B[i] - A[i + 3], 0.0) - max(A[i] - B[i + 3], 0.0) for i in range(3)]
                found.append((math.dist(gap, (0, 0, 0)), b, gap))
        apart = [f for f in found if f[0] > 0.05]
        around = [b for d, b, _ in found if d <= 0.05]
        line = f"{_short(a)} touches nothing"
        if apart:
            far, b, gap = min(apart)
            line += f"; the nearest thing is {_short(b)}, {far:.1f} mm away: move it by (" + ", ".join(f"{g:.1f}" for g in gap) + ") or add what holds it"
        if around:
            line += f"; it lies within the outline of {', '.join(_short(b) for b in around[:3])} without meeting a surface"
        loose.append(line)
    return clash, loose


def _poses_beside(step: Path) -> int:
    try:
        return len(json.loads(step.with_suffix(".parts.json").read_text(encoding="utf-8")).get("poses") or [])
    except (OSError, ValueError, AttributeError):
        return 0


def pose_problems(data: dict[str, Any], name: str) -> list[str]:
    """What is wrong in the machine's other positions, each with the position it is wrong in."""
    out = []
    pairs = lambda fit: [q for q in (fit or {}).get("pairs") or [] if q.get("kind") == "overlap"]  # noqa: E731
    told = {frozenset((q["a"], q["b"])) for q in pairs(data.get("fit"))}  # what overlaps as drawn is said once, not again for every position
    for q in data.get("poses") or []:
        q = {**q, "fit": {**(q.get("fit") or {}), "pairs": [c for c in pairs(q.get("fit")) if frozenset((c["a"], c["b"])) not in told]}}
        clash, adrift = fit_advice(q)
        where = f"{name}, in the position \"{q['name']}\""
        if q.get("gone"):
            out.append(f"{where}: {', '.join(q['gone'][:4])} is not in the model; build it again with hs_machine_model")
        if clash:
            out.append(f"{where}: {len(q['fit']['pairs'])} overlapping solid pair(s): " + "; ".join(clash))
        if adrift:
            out.append(f"{where}: {len(q['fit']['loose_parts'])} loose/floating part(s), held where it is drawn and not here: " + "; ".join(adrift))
    return out


def audit_cad(design_dir: Path) -> dict[str, Any]:
    """Check STEP assemblies with step_fit.py — fails on overlaps OR loose/floating parts."""
    repo_root = state_paths.repo_root()
    assemblies = sorted(design_dir.rglob("*assembly*.step"))
    if not assemblies:
        return {"assemblies": [], "problems": [], "ok": True}

    problems: list[str] = []
    reports: list[dict[str, Any]] = []
    for step in assemblies:
        within = STEP_FIT_S + POSE_FIT_S * _poses_beside(step)
        def fit() -> dict[str, Any]:
            proc = subprocess.run(
                [_cad_python(), str(repo_root / "src/hardware_splicer/step_fit.py"), str(step)],
                capture_output=True, text=True, timeout=within,
            )
            return json.loads(proc.stdout[proc.stdout.index("{"):]) if proc.returncode == 0 and "{" in proc.stdout else {"rc": proc.returncode}

        try:
            data = run_cache.through(run_cache.key("step_fit", FIT_SOURCE, run_cache.of_files([step, step.with_suffix(".parts.json")])), fit, lambda got: "rc" not in got)
        except subprocess.TimeoutExpired:
            problems.append(bounded_process.too_slow(f"{step.name}: step_fit", within))
            reports.append({"step": step.name, "ok": False, "too_slow": True})
            continue
        if "rc" in data:
            problems.append(f"{step.name}: step_fit failed (rc={data['rc']})")
            reports.append({"step": step.name, "ok": False})
            continue
        summary = data.get("summary") or {}
        overlaps = int(summary.get("overlaps", 0))
        loose = int(summary.get("loose", 0))
        loose_names = (data.get("fit") or {}).get("loose_parts") or []
        clash, adrift = fit_advice(data)
        if overlaps > 0:
            problems.append(f"{step.name}: {overlaps} overlapping solid pair(s): " + "; ".join(clash))
        if loose > 0:
            problems.append(
                f"{step.name}: {loose} loose/floating part(s) with no physical mount/standoff contact: " + "; ".join(adrift)
            )
        elsewhere = pose_problems(data, step.name)
        problems.extend(elsewhere)
        reports.append({
            "step": step.name,
            **({"poses": summary["poses"]} if summary.get("poses") else {}),
            "parts": summary.get("parts"),
            "overlaps": overlaps,
            "loose": loose,
            "loose_parts": loose_names,
            "size_mm": summary.get("size_mm"),
            "ok": overlaps == 0 and loose == 0 and not elsewhere,
        })
    return {"assemblies": reports, "problems": problems, "ok": not problems}


_RE_B_SOURCE = re.compile(r"^\s*B\w+\s+\S+\s+\S+\s+([VI])\s*=\s*(.+)$", re.M | re.I)
_RE_DIFF_PROBE_EXPR = re.compile(r"^\s*V\([^)]+\)\s*-\s*V\([^)]+\)\s*$", re.I)
_RE_GE_BEHAVIORAL = re.compile(r"^\s*[GE]\w+\s+.*\b(?:VALUE|TABLE)\s*=", re.M | re.I)


def _behavioral_sources(txt: str) -> list[str]:
    """Return non-probe behavioral source lines (B-sources and E/G VALUE/TABLE expressions)."""
    hits: list[str] = []
    for m in _RE_B_SOURCE.finditer(txt):
        kind, expr = m.group(1).upper(), m.group(2).strip()
        # Allow a pure differential voltage measurement probe like `Bm vm 0 V = V(rail) - V(ret)`.
        if kind == "V" and _RE_DIFF_PROBE_EXPR.match(expr):
            continue
        hits.append(m.group(0).strip())
    for m in _RE_GE_BEHAVIORAL.finditer(txt):
        hits.append(m.group(0).strip())
    return hits


def audit_spice_fidelity(design_dir: Path) -> dict[str, Any]:
    """Classify SPICE decks honestly as component-level, mixed-behavioral, passive-budget, or behavioral-only."""
    decks = sorted(design_dir.rglob("*.cir"))
    results: list[dict[str, Any]] = []
    for cir in decks:
        txt = cir.read_text(encoding="utf-8", errors="ignore")
        behav = _behavioral_sources(txt)
        has_world_or_subckt = bool(re.search(r"^\s*(\.include|X\w+|\.model)\b", txt, re.M | re.I))
        if behav and not has_world_or_subckt:
            fidelity = "behavioral_screening_only"
            note = "Uses ideal behavioral B/E/G source equations without real switching/device models."
        elif behav:
            fidelity = "mixed_behavioral"
            note = "Combines subcircuits/models with behavioral B/E/G source abstractions."
        elif not has_world_or_subckt:
            fidelity = "passive_power_budget"
            note = "Uses passive R/L/C elements and ideal V/I sources only (no semiconductor or switching device models)."
        else:
            fidelity = "component_level"
            note = "Uses explicit device models or world-model subcircuits."
        results.append({
            "file": str(cir.relative_to(design_dir)),
            "fidelity": fidelity,
            "note": note,
            "behavioral_source_count": len(behav),
        })
    return {"decks": results}


def resolve_best_pcb(board_dir: Path, default_pcb: Path) -> Path:
    """Return Copper's routed KiCad 10 board when present beside an unrouted KiCad 9 board."""
    copper_dir = board_dir / "copper"
    for cand in (
        copper_dir / "copper_project" / "board.kicad_pcb",
        *(sorted(copper_dir.glob("*_routed.kicad_pcb")) if copper_dir.is_dir() else ()),
    ):
        if cand.is_file():
            return cand
    return default_pcb


def audit_design(design_dir: Path) -> dict[str, Any]:
    """Run the full buildability gate across a machine design directory."""
    design_dir = Path(design_dir).resolve()
    mj_path = design_dir / "machine.json"
    mj = json.loads(mj_path.read_text(encoding="utf-8")) if mj_path.is_file() else {}

    # Prefer final/routed boards (skip scratch copper/ subfolders if a top-level board exists, else check best),
    # and record packaging warnings when a stale/divergent top-level PCB was bypassed by resolve_best_pcb().
    pcbs = []
    packaging_warnings: list[str] = []
    for p in sorted(design_dir.rglob("*.kicad_pcb")):
        if "copper" in p.parts:
            continue
        target_pcb = resolve_best_pcb(p.parent, p)
        if target_pcb != p:
            top_c = inspect_pcb_copper(p)
            best_c = inspect_pcb_copper(target_pcb)
            if top_c["segments"] != best_c["segments"] or top_c["footprints"] != best_c["footprints"]:
                packaging_warnings.append(
                    f"{p.relative_to(design_dir)} ({top_c['segments']} segs, {top_c['footprints']} fps) "
                    f"diverges from routed {target_pcb.relative_to(design_dir)} "
                    f"({best_c['segments']} segs, {best_c['footprints']} fps)"
                )
        pcbs.append((target_pcb, p.with_suffix(".kicad_sch")))

    pcb_reports = [audit_pcb(pcb, sch if sch.is_file() else None) for pcb, sch in pcbs]
    bom_cov = audit_bom_coverage(design_dir, mj)
    cad_rep = audit_cad(design_dir)
    spice_rep = audit_spice_fidelity(design_dir)

    problems: list[str] = []
    for r in pcb_reports:
        problems.extend(r["problems"])
    problems.extend(bom_cov["problems"])
    problems.extend(cad_rep["problems"])

    return {
        "schema": SCHEMA,
        "design_dir": str(design_dir),
        "ok": not problems,
        "problems": problems,
        "packaging_warnings": packaging_warnings,
        "pcbs": pcb_reports,
        "bom_coverage": bom_cov,
        "cad": cad_rep,
        "spice": spice_rep,
        "claim_boundary": (
            "Deterministic software buildability gate (DRC, routing, bootability, BOM-to-schematic coverage, STEP fit). "
            "Passing does not replace physical fabrication and bench bring-up."
        ),
    }


def main(argv: list[str] | None = None) -> int:
    args = sys.argv[1:] if argv is None else argv
    if len(args) != 1:
        print("usage: python -m hardware_splicer.buildability_gate DESIGN_DIR", file=sys.stderr)
        return 2
    rep = audit_design(Path(args[0]))
    print(json.dumps(rep, indent=2, ensure_ascii=False))
    return 0 if rep["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
