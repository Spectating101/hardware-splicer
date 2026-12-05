"""Build the 7-stage machine story for HS-ARM-A (revs A and B) and HS-BUS-A from tracked JSON records."""
from __future__ import annotations

import json
import re
from collections import Counter
from pathlib import Path
from typing import Any

SCHEMA = "hardware_splicer.machine_story.v1"
ALLOWED_STATUSES = frozenset({"given", "checked", "fails", "not run", "stale"})
REV_A_VER = "projects/hs-arm-a/verification.json"
REV_B_VER = "projects/hs-arm-a/rev-b/verification.json"
REV_A_BOM = "projects/hs-arm-a/BOM.json"
REV_B_BOM = "projects/hs-arm-a/rev-b/BOM.json"
REV_A_SWEEP = "projects/hs-arm-a/motion_sweep.json"
REV_B_SWEEP = "projects/hs-arm-a/rev-b/motion_sweep.json"
BUS_VER = "projects/hs-bus-a/verification.json"
FEA_PROOF = "projects/hs-arm-a/fea/link_stall_proof.json"
BUILD_CASES = "projects/hs-arm-a/fea/build_stall_cases.json"
PRINT_PLAN = "projects/hs-arm-a/print_plan.json"
STRESS_PARTS = (("base_housing", "Base housing"), ("turntable", "Turntable"), ("upper_arm", "Upper arm"), ("forearm", "Forearm"),
                ("wrist", "Wrist"), ("gripper_base", "Gripper base"), ("gripper_jaw", "Gripper jaw"))
README_REL = "projects/hs-arm-a/README.md"


def _load(path: Path) -> dict[str, Any] | None:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def _get(data: dict[str, Any] | None, dotted: str) -> Any:
    cur: Any = data
    for key in dotted.split("."):
        if not isinstance(cur, dict) or key not in cur:
            return None
        cur = cur[key]
    return cur


def _src(rel: str, key: str, present: bool) -> str | None:
    return f"{rel}:{key}" if present else None


def _servo_summary(ver: dict[str, Any] | None) -> str:
    servos = _get(ver, "servos")
    if not isinstance(servos, dict) or not servos:
        return "not recorded"
    counts = Counter(servos.values())
    return ", ".join(f"{n}x {name}" for name, n in counts.items())


def _planned(plan: dict[str, Any] | None, rev: str, part: str) -> tuple[int, dict[str, Any]] | None:
    parts = _get(plan, f"revisions.{rev}.parts")
    return next(((i, p) for i, p in enumerate(parts or [])
                 if isinstance(p, dict) and p.get("part") == part and isinstance(p.get("factor_of_safety"), (int, float))), None)


def _stress_note(cases: dict[str, Any], plan: dict[str, Any] | None) -> Any:
    """The stall record's verdict, and with a print plan, what the values below are and the lowest of them."""
    verdict = cases.get("verdict")
    planned = [(rev, p) for rev in ("A", "B") for p in _get(plan, f"revisions.{rev}.parts") or []
               if isinstance(p, dict) and isinstance(p.get("factor_of_safety"), (int, float))]
    if not planned or not isinstance(verdict, str):
        return verdict
    rev, low = min(planned, key=lambda rp: rp[1]["factor_of_safety"])
    name = dict(STRESS_PARTS).get(low["part"], low["part"]).lower()
    return (f"{verdict} The values below are for the way the print plan prints each part, which trades some margin "
            f"for less support; lowest: rev {rev}'s {name}, {low['factor_of_safety']} printed {low['print_up']} up.")


def _stress_from_build_cases(cases: dict[str, Any], plan: dict[str, Any] | None = None) -> dict[str, Any]:
    """Stage 4 from the build's own load cases: one fact per part, its lowest factor of safety on each revision, with
    any flag the check raised in the note. With a print plan the value is the factor of safety the way the plan prints
    the part (its lowest case in that direction); without one, the best direction's."""
    revs = cases["revisions"]
    facts = []
    for part, title in STRESS_PARTS:
        lowest: dict[str, tuple[int, dict[str, Any]]] = {}
        for rev in ("A", "B"):
            rows = revs.get(rev, {}).get("rows") if isinstance(revs.get(rev), dict) else None
            found = [(i, r) for i, r in enumerate(rows or [])
                     if isinstance(r, dict) and r.get("part") == part and isinstance(r.get("factor_of_safety"), (int, float))]
            if found:
                lowest[rev] = min(found, key=lambda ir: ir[1]["factor_of_safety"])
        if not lowest:
            continue
        any_row = next(iter(lowest.values()))[1]
        notes = ["rule: >= 2"]
        value: dict[str, Any] = {}
        source: dict[str, str | None] = {}
        for rev in ("A", "B"):
            if rev in lowest:
                row = lowest[rev][1]
                value[rev] = row["factor_of_safety"]
                source[rev] = _src(BUILD_CASES, f"revisions.{rev}.rows.{lowest[rev][0]}.factor_of_safety", True)
                hit = _planned(plan, rev, part)
                if hit:
                    i, planned = hit
                    value[rev] = planned["factor_of_safety"]
                    source[rev] = _src(PRINT_PLAN, f"revisions.{rev}.parts.{i}.factor_of_safety", True)
                    bits = [f"print {planned['print_up']} up, {planned['support_g']:g} g support"
                            + (f" (stall check's pick: {row['print_up']} up, {row['factor_of_safety']})"
                               if row.get("print_up") and row["print_up"] != planned["print_up"][1] else "")]
                else:
                    bits = [f"print {row['print_up']} up"] if row.get("print_up") else []
                bits += list(row.get("flags") or [])
                if bits:
                    notes.append(f"{rev}: " + "; ".join(bits))
        status = lambda rev: "not run" if rev not in value else ("checked" if value[rev] >= 2 else "fails")
        facts.append(_fact(
            f"{title} factor of safety ({any_row.get('case')})",
            value.get("A"),
            value.get("B"),
            "x",
            source.get("A"),
            source.get("B"),
            status("A"),
            status("B"),
            " · ".join(notes),
        ))
    # Peak stress on the two long links: the 3D view labels them with stress and factor of safety.
    for part, label in (("upper_arm", "Upper arm peak stress at elbow stall"), ("forearm", "Forearm peak stress at wrist pitch stall")):
        vals, srcs = {}, {}
        for rev in ("A", "B"):
            rows = revs.get(rev, {}).get("rows") if isinstance(revs.get(rev), dict) else None
            hit = next(((i, r) for i, r in enumerate(rows or []) if isinstance(r, dict) and r.get("part") == part), None)
            if hit and isinstance(hit[1].get("peak_mpa"), (int, float)):
                vals[rev], srcs[rev] = hit[1]["peak_mpa"], _src(BUILD_CASES, f"revisions.{rev}.rows.{hit[0]}.peak_mpa", True)
        if vals:
            facts.append(_fact(label, vals.get("A"), vals.get("B"), "MPa", srcs.get("A"), srcs.get("B"),
                               "checked" if "A" in vals else "not run", "checked" if "B" in vals else "not run"))
    for key, label in (("yield_mpa", "Printed PLA yield strength (in-plane)"), ("layer_mpa", "Printed PLA layer bond")):
        val = _get(cases, f"material.{key}")
        src = _src(BUILD_CASES, f"material.{key}", val is not None)
        facts.append(_fact(label, val, val, "MPa", src, src, "given" if val is not None else "not run", "given" if val is not None else "not run"))
    if plan is not None:
        for key, label, unit in (("support_g", "Support filament, printed as planned", "g"),
                                 ("hours", "Print time, every printed part", "h")):
            a, b = _get(plan, f"revisions.A.totals.{key}"), _get(plan, f"revisions.B.totals.{key}")
            facts.append(_fact(label, a, b, unit, _src(PRINT_PLAN, f"revisions.A.totals.{key}", a is not None),
                               _src(PRINT_PLAN, f"revisions.B.totals.{key}", b is not None),
                               "checked" if a is not None else "not run", "checked" if b is not None else "not run",
                               "PrusaSlicer, MK4S profiles, fully filled; each part the way that holds with least support"))
    not_checked = cases.get("not_checked")
    return {
        "key": "stress",
        "title": "Part stress at servo stall (FEM)",
        "shows": "each printed part held where its driving horn grips, at the next servo's stall (FieldCraft, linear static)",
        "note": _stress_note(cases, plan),
        "limits": not_checked if isinstance(not_checked, list) else [],
        "facts": facts,
        "iteration": None,
    }


def _readme_reach_req(root: Path) -> float | None:
    try:
        text = (root / README_REL).read_text(encoding="utf-8")
    except OSError:
        return None
    m = re.search(r"Reach at least\s+(\d+(?:\.\d+)?)\s*mm", text)
    return float(m.group(1)) if m else None


def _guaranteed_logic_links(logic_levels: Any) -> int | None:
    if not isinstance(logic_levels, list):
        return None
    return sum(
        1
        for entry in logic_levels
        if isinstance(entry, dict)
        and entry.get("guaranteed") is True
        and not str(entry.get("link", "")).startswith("ROBOTIS")
    )


def _fact(
    label: str,
    a: Any,
    b: Any,
    unit: str | None,
    source_a: str | None,
    source_b: str | None,
    status_a: str,
    status_b: str,
    note: str | None = None,
) -> dict[str, Any]:
    item: dict[str, Any] = {
        "label": label,
        "a": a,
        "b": b,
        "unit": unit,
        "source_a": source_a,
        "source_b": source_b,
        "status_a": status_a,
        "status_b": status_b,
    }
    if note is not None:
        item["note"] = note
    return item


def _power_status(val: float | None, fuse_hold: float | None, supply: float | None) -> tuple[str, str]:
    if val is None:
        return "not run", "not recorded"
    reasons: list[str] = []
    if fuse_hold is not None and val > fuse_hold:
        reasons.append(f"over {fuse_hold} A per-port fuse hold")
    if supply is not None and val > supply:
        reasons.append(f"over {supply} A input supply")
    if reasons:
        return "fails", "fails: " + " and ".join(reasons)
    return "checked", f"checked against {fuse_hold} A fuse hold and {supply} A supply"


def build_story(root: Path) -> dict[str, Any]:
    va = _load(root / REV_A_VER)
    vb = _load(root / REV_B_VER)
    bom_a = _load(root / REV_A_BOM)
    bom_b = _load(root / REV_B_BOM)
    ms_a = _load(root / REV_A_SWEEP)
    ms_b = _load(root / REV_B_SWEEP)
    bus = _load(root / BUS_VER)
    fea = _load(root / FEA_PROOF)
    cases = _load(root / BUILD_CASES)

    # Stage 1: requirements
    reach_req = _readme_reach_req(root)
    req_facts: list[dict[str, Any]] = []
    for label, key, unit, note in (
        ("Payload", "parameters.payload_kg", "kg", "given input for static_torque"),
        ("Safety factor", "parameters.safety_factor", "x", "given input for static_torque"),
        ("Max stall torque share", "parameters.max_stall_share", "share", "given HS derating rule"),
        ("Printer bed", "parameters.bed_mm", "mm", "given printer bed envelope"),
    ):
        a_val, b_val = _get(va, key), _get(vb, key)
        req_facts.append(
            _fact(
                label,
                a_val,
                b_val,
                unit,
                _src(REV_A_VER, key, a_val is not None),
                _src(REV_B_VER, key, b_val is not None),
                "given" if a_val is not None else "not run",
                "given" if b_val is not None else "not run",
                note if (a_val is not None or b_val is not None) else "not recorded",
            )
        )
    req_src = (
        f"{README_REL}:HS-ARM-A: a 5-axis desktop arm with a gripper"
        if reach_req is not None
        else None
    )
    req_facts.append(
        _fact(
            "Reach requirement",
            reach_req,
            reach_req,
            "mm",
            req_src,
            req_src,
            "given" if reach_req is not None else "not run",
            "given" if reach_req is not None else "not run",
            "given requirement in README" if reach_req is not None else "not recorded",
        )
    )
    reach_key = "reach_mm.tool_from_yaw_axis"
    reach_a, reach_b = _get(va, reach_key), _get(vb, reach_key)
    reach_st_a = (
        "not run"
        if reach_a is None
        else ("checked" if reach_req is None or reach_a >= reach_req else "fails")
    )
    reach_st_b = (
        "not run"
        if reach_b is None
        else ("checked" if reach_req is None or reach_b >= reach_req else "fails")
    )
    req_facts.append(
        _fact(
            "Reach (tool from yaw axis)",
            reach_a,
            reach_b,
            "mm",
            _src(REV_A_VER, reach_key, reach_a is not None),
            _src(REV_B_VER, reach_key, reach_b is not None),
            reach_st_a,
            reach_st_b,
            f"checked against {reach_req:g} mm requirement" if reach_req is not None else "not recorded",
        )
    )
    stage_requirements: dict[str, Any] = {
        "key": "requirements",
        "title": "Requirements",
        "shows": "workspace envelope and reach target",
        "facts": req_facts,
        "prior_designs": [
            {
                "name": "ROBOTIS OpenMANIPULATOR-X",
                "what_was_taken": "XM430 horn diameter and offset geometry measured from link1.stl",
                "source": f"{README_REL}:Rebuild",
            },
            {
                "name": "SO-ARM100/101",
                "what_was_taken": "STS3215 geometry from STS3215_03a.step and the reference shoulder stall share",
                "source": f"{README_REL}:Rev B: the same arm on Feetech STS3215 servos (2026-11-27)",
            },
        ],
        "iteration": None,
    }

    # Stage 2: sizing
    st_a = _get(va, "static_torque") or {}
    st_b = _get(vb, "static_torque") or {}
    joints = list(dict.fromkeys([*st_a.keys(), *st_b.keys()]))
    max_share = _get(vb, "parameters.max_stall_share") or _get(va, "parameters.max_stall_share")
    sizing_facts: list[dict[str, Any]] = []
    for joint in joints:
        ja, jb = st_a.get(joint), st_b.get(joint)
        a_share = ja.get("stall_share") if isinstance(ja, dict) else None
        b_share = jb.get("stall_share") if isinstance(jb, dict) else None
        a_pass = ja.get("pass") if isinstance(ja, dict) else None
        b_pass = jb.get("pass") if isinstance(jb, dict) else None
        key = f"static_torque.{joint}.stall_share"
        sizing_facts.append(
            _fact(
                f"{joint.replace('_', ' ').title()} stall share",
                a_share,
                b_share,
                "share",
                _src(REV_A_VER, key, a_share is not None),
                _src(REV_B_VER, key, b_share is not None),
                "not run" if a_pass is None else ("checked" if a_pass else "fails"),
                "not run" if b_pass is None else ("checked" if b_pass else "fails"),
                f"rule: <= {max_share} max_stall_share" if max_share is not None else "not recorded",
            )
        )
    sh_a = _get(va, "static_torque.shoulder.stall_share")
    sh_b = _get(vb, "static_torque.shoulder.stall_share")
    sizing_iter = (
        {
            "before": f"Rev A shoulder stall share {sh_a}",
            "after": f"Rev B shoulder stall share {sh_b}",
            "why": f"STS3215-12V shoulder exceeds HS's {max_share} max_stall_share rule",
            "source": f"{REV_B_VER}:static_torque.shoulder.stall_share",
        }
        if sh_a is not None and sh_b is not None
        else None
    )
    stage_sizing: dict[str, Any] = {
        "key": "sizing",
        "title": "Actuator sizing",
        "shows": "static torque and stall share per joint",
        "facts": sizing_facts,
        "iteration": sizing_iter,
    }

    # Stage 3: fit
    sweeps_a = _get(ms_a, "sweeps")
    sweeps_b = _get(ms_b, "sweeps")
    clash_a = sum(s["clash_steps"] for s in sweeps_a) if isinstance(sweeps_a, list) else None
    clash_b = sum(s["clash_steps"] for s in sweeps_b) if isinstance(sweeps_b, list) else None
    parts_a = _get(va, "parts")
    parts_b = _get(vb, "parts")
    fit_a = sum(1 for p in parts_a.values() if p.get("fits_bed")) if isinstance(parts_a, dict) else None
    fit_b = sum(1 for p in parts_b.values() if p.get("fits_bed")) if isinstance(parts_b, dict) else None
    fit_facts = [
        _fact(
            "Motion sweep clash steps",
            clash_a,
            clash_b,
            "steps",
            _src(REV_A_SWEEP, "sweeps.*.clash_steps", clash_a is not None),
            _src(REV_B_SWEEP, "sweeps.*.clash_steps", clash_b is not None),
            "not run" if clash_a is None else ("checked" if clash_a == 0 else "fails"),
            "not run" if clash_b is None else ("checked" if clash_b == 0 else "fails"),
            "checked over swept joints"
            if clash_a is not None and clash_b is not None
            else "rev B motion_sweep.json not recorded",
        ),
        _fact(
            "Printed parts fitting bed",
            fit_a,
            fit_b,
            "parts",
            _src(REV_A_VER, "parts.*.fits_bed", fit_a is not None),
            _src(REV_B_VER, "parts.*.fits_bed", fit_b is not None),
            "not run" if fit_a is None else ("checked" if fit_a == len(parts_a) else "fails"),
            "not run" if fit_b is None else ("checked" if fit_b == len(parts_b) else "fails"),
            "checked all printed parts fit bed_mm",
        ),
    ]
    stage_fit: dict[str, Any] = {
        "key": "fit",
        "title": "Fit and motion sweep",
        "shows": "printed parts on bed and swept joint envelopes",
        "facts": fit_facts,
        "iteration": None,
        "iterations": [
            {
                "before": "First gripper jaw clashed with its servo; first fixed jaw was a floating body",
                "after": "Jaw bar clears the servo swing radius; build rejects multi-body parts",
                "why": "Motion sweep caught the jaw clash and solid check caught the floating body",
                "source": f"{README_REL}:What the checks changed in the design",
            },
            {
                "before": "Shorter wrist link could not clear the roll servo behind the wrist-pitch axis",
                "after": "Wrist length enforces clearance behind the wrist-pitch axis",
                "why": "Roll servo housing requires space behind the wrist-pitch axis",
                "source": f"{README_REL}:What the checks changed in the design",
            },
            {
                "before": "Base yaw servo horn carried the arm's overturning moment",
                "after": "Turntable rides on a support ring in the housing with a PTFE washer",
                "why": "Overturning moment exceeded the base horn's rated side load",
                "source": f"{README_REL}:What the checks changed in the design",
            },
            {
                "before": "Nearly flush STS3215 horn caused link-cradle clashes in rev B",
                "after": "Printed cheek bosses stand each cheek plate off the servo body",
                "why": "Collision sweep found elbow, wrist, and gripper clashes without standoffs",
                "source": f"{README_REL}:Rev B: the same arm on Feetech STS3215 servos (2026-11-27)",
            },
        ],
    }

    # Stage 4: stress
    if cases is not None and isinstance(cases.get("revisions"), dict):
        stage_stress = _stress_from_build_cases(cases, _load(root / PRINT_PLAN))
    elif fea is not None:
        links = fea.get("links") if isinstance(fea.get("links"), list) else []
        link_rows: dict[tuple[str, str], tuple[int, dict[str, Any]]] = {}
        for idx, row in enumerate(links):
            if isinstance(row, dict) and isinstance(row.get("link"), str) and isinstance(row.get("rev"), str):
                link_rows[(row["link"], row["rev"])] = (idx, row)

        def _link_field(link_name: str, rev: str, field: str) -> tuple[Any, str | None]:
            entry = link_rows.get((link_name, rev))
            if entry is None:
                return None, None
            idx, row = entry
            val = row.get(field)
            return val, _src(FEA_PROOF, f"links.{idx}.{field}", val is not None)

        ua_stress_a, ua_stress_src_a = _link_field("upper_arm", "A", "max_von_mises_mpa")
        ua_stress_b, ua_stress_src_b = _link_field("upper_arm", "B", "max_von_mises_mpa")
        ua_fos_a, ua_fos_src_a = _link_field("upper_arm", "A", "factor_of_safety")
        ua_fos_b, ua_fos_src_b = _link_field("upper_arm", "B", "factor_of_safety")
        fa_stress_a, fa_stress_src_a = _link_field("forearm", "A", "max_von_mises_mpa")
        fa_stress_b, fa_stress_src_b = _link_field("forearm", "B", "max_von_mises_mpa")
        fa_fos_a, fa_fos_src_a = _link_field("forearm", "A", "factor_of_safety")
        fa_fos_b, fa_fos_src_b = _link_field("forearm", "B", "factor_of_safety")
        yield_mpa = _get(fea, "material.yield_mpa")
        yield_src = _src(FEA_PROOF, "material.yield_mpa", yield_mpa is not None)
        not_checked = fea.get("not_checked")
        not_checked_src = _src(FEA_PROOF, "not_checked", isinstance(not_checked, list))

        stress_facts = [
            _fact(
                "Upper arm peak stress at elbow stall",
                ua_stress_a,
                ua_stress_b,
                "MPa",
                ua_stress_src_a,
                ua_stress_src_b,
                "checked" if ua_stress_a is not None else "not run",
                "checked" if ua_stress_b is not None else "not run",
            ),
            _fact(
                "Upper arm factor of safety",
                ua_fos_a,
                ua_fos_b,
                "x",
                ua_fos_src_a,
                ua_fos_src_b,
                "not run" if ua_fos_a is None else ("checked" if ua_fos_a >= 2 else "fails"),
                "not run" if ua_fos_b is None else ("checked" if ua_fos_b >= 2 else "fails"),
                "rule: >= 2",
            ),
            _fact(
                "Forearm peak stress at wrist stall",
                fa_stress_a,
                fa_stress_b,
                "MPa",
                fa_stress_src_a,
                fa_stress_src_b,
                "checked" if fa_stress_a is not None else "not run",
                "checked" if fa_stress_b is not None else "not run",
            ),
            _fact(
                "Forearm factor of safety",
                fa_fos_a,
                fa_fos_b,
                "x",
                fa_fos_src_a,
                fa_fos_src_b,
                "not run" if fa_fos_a is None else ("checked" if fa_fos_a >= 2 else "fails"),
                "not run" if fa_fos_b is None else ("checked" if fa_fos_b >= 2 else "fails"),
                "rule: >= 2",
            ),
            _fact(
                "Printed PLA yield strength",
                yield_mpa,
                yield_mpa,
                "MPa",
                yield_src,
                yield_src,
                "given" if yield_mpa is not None else "not run",
                "given" if yield_mpa is not None else "not run",
            ),
        ]
        # The remaining parts: one factor-of-safety fact per part, the lowest of its load cases on each revision.
        # A row counts only if the record marks it converged (or does not say); rev B is "not run" where it has no row.
        other = fea.get("other_parts") if isinstance(fea.get("other_parts"), list) else []
        parts = (("base_housing", "Base housing"), ("turntable", "Turntable"), ("wrist", "Wrist"),
                 ("gripper_base", "Gripper base"), ("gripper_jaw", "Gripper jaw"))
        for part, title in parts:
            lowest: dict[str, tuple[int, dict[str, Any]]] = {}
            for rev in ("A", "B"):
                rows = [(i, r) for i, r in enumerate(other) if isinstance(r, dict) and r.get("part") == part and r.get("rev") == rev
                        and isinstance(r.get("factor_of_safety"), (int, float)) and r.get("converged", True) is not False]
                if rows:
                    lowest[rev] = min(rows, key=lambda ir: ir[1]["factor_of_safety"])
            if "A" not in lowest:
                continue
            (ia, ra), b = lowest["A"], lowest.get("B")
            fos_b = b[1]["factor_of_safety"] if b else None
            stress_facts.append(_fact(
                f"{title} factor of safety ({ra.get('case')})",
                ra["factor_of_safety"],
                fos_b,
                "x",
                _src(FEA_PROOF, f"other_parts.{ia}.factor_of_safety", True),
                _src(FEA_PROOF, f"other_parts.{b[0]}.factor_of_safety", True) if b else None,
                "checked" if ra["factor_of_safety"] >= 2 else "fails",
                "not run" if fos_b is None else ("checked" if fos_b >= 2 else "fails"),
                "rule: >= 2" if b else "rule: >= 2; rev B not run",
            ))
        unresolved = fea.get("unresolved") if isinstance(fea.get("unresolved"), list) else []
        for i, u in enumerate(unresolved):
            if not isinstance(u, dict) or not u.get("part"):
                continue
            stress_facts.append(_fact(
                str(u.get("title") or u["part"].replace("_", " ").capitalize()),
                None,
                None,
                None,
                _src(FEA_PROOF, f"unresolved.{i}.reading", True),
                None,
                "not run",
                "not run",
                "unresolved; see the record",
            ))
        stage_stress: dict[str, Any] = {
            "key": "stress",
            "title": "Link stress (FEM)",
            "shows": "stall-torque stress on the printed arm links (FieldCraft, linear static)",
            "note": fea.get("verdict"),
            "limits": not_checked if isinstance(not_checked, list) else [],
            "facts": stress_facts,
            "iteration": None,
        }
    else:
        not_modelled = f"{README_REL}:Not modelled yet (check before printing)"
        stage_stress = {
            "key": "stress",
            "title": "Link stress (FEM)",
            "shows": "printed link meshes with no FEM overlay",
            "facts": [
                _fact(
                    "Link structural FEM",
                    None,
                    None,
                    None,
                    not_modelled,
                    not_modelled,
                    "not run",
                    "not run",
                    "no FEM on the links yet; not recorded",
                )
            ],
            "iteration": None,
        }

    # Stage 5: power
    fuse_hold_key = "electrical.currents.per_port.fuse_hold_a"
    conn_key = "electrical.currents.per_port.connector_rating_a"
    supply_key = "electrical.currents.input_trunk.supply_a"
    logic_key = "electrical.logic_levels"
    fuse_hold = _get(bus, fuse_hold_key)
    conn_rating = _get(bus, conn_key)
    supply_a = _get(bus, supply_key)
    logic_levels = _get(bus, logic_key)
    guaranteed_links = _guaranteed_logic_links(logic_levels)

    hold_a, hold_b = _get(va, "power.holding_a_stretched"), _get(vb, "power.holding_a_stretched")
    stall_a, stall_b = _get(va, "power.all_stalled_a"), _get(vb, "power.all_stalled_a")
    hold_st_a, hold_note_a = _power_status(hold_a, fuse_hold, supply_a)
    hold_st_b, _ = _power_status(hold_b, fuse_hold, supply_a)
    if fuse_hold is not None and supply_a is not None:
        stall_note = (
            f"over the {fuse_hold} A per-port fuse hold and {supply_a} A supply; "
            f"the fuses trip, which is the intended protection ({README_REL}:Power)"
        )
    else:
        stall_note = (
            "over the per-port fuse hold and the supply; "
            f"the fuses trip, which is the intended protection ({README_REL}:Power)"
        )

    power_facts = [
        _fact(
            "Holding current (stretched)",
            hold_a,
            hold_b,
            "A",
            _src(REV_A_VER, "power.holding_a_stretched", hold_a is not None),
            _src(REV_B_VER, "power.holding_a_stretched", hold_b is not None),
            hold_st_a,
            hold_st_b,
            hold_note_a,
        ),
        _fact(
            "All joints stalled current",
            stall_a,
            stall_b,
            "A",
            _src(REV_A_VER, "power.all_stalled_a", stall_a is not None),
            _src(REV_B_VER, "power.all_stalled_a", stall_b is not None),
            "checked" if stall_a is not None else "not run",
            "checked" if stall_b is not None else "not run",
            stall_note if (stall_a is not None or stall_b is not None) else "not recorded",
        ),
    ]
    for label, key, val in (
        ("HS-BUS-A per-port fuse hold", fuse_hold_key, fuse_hold),
        ("HS-BUS-A per-port connector rating", conn_key, conn_rating),
        ("HS-BUS-A input trunk supply", supply_key, supply_a),
    ):
        src = _src(BUS_VER, key, val is not None)
        st = "checked" if val is not None else "not run"
        power_facts.append(
            _fact(
                label,
                val,
                val,
                "A",
                src,
                src,
                st,
                st,
                "HS-BUS-A board rating; independent of arm revision" if val is not None else "not recorded",
            )
        )
    power_facts.append(
        _fact(
            "Servo bus protocol",
            guaranteed_links,
            None,
            "links guaranteed",
            _src(BUS_VER, logic_key, guaranteed_links is not None),
            None,
            "checked" if guaranteed_links is not None else "not run",
            "not run",
            f"HS-BUS-A logic-level links guaranteed in {BUS_VER}:{logic_key} "
            "(excluding ROBOTIS reference link); follows ROBOTIS DYNAMIXEL TTL circuit "
            "for rev A, nothing has checked it with Feetech STS3215",
        )
    )
    stage_power: dict[str, Any] = {
        "key": "power",
        "title": "Power budget",
        "shows": "servo power chains and HS-BUS-A port fuses",
        "facts": power_facts,
        "iteration": None,
    }

    # Stage 6: copper
    copper_specs = (
        ("Per-port track width", "electrical.currents.per_port.track_mm", "mm", False),
        ("Per-port track rise at fuse hold", "electrical.currents.per_port.track_rise_c_at_hold", "C", False),
        ("Input trunk track width", "electrical.currents.input_trunk.track_mm", "mm", False),
        ("Input trunk track rise at supply max", "electrical.currents.input_trunk.track_rise_c_at_supply_max", "C", False),
        ("DRC violations (errors)", "drc.violations.errors", "errors", True),
        ("DRC unconnected items (errors)", "drc.unconnected_items.errors", "errors", True),
        ("DRC schematic parity (errors)", "drc.schematic_parity.errors", "errors", True),
    )
    copper_facts: list[dict[str, Any]] = []
    for label, key, unit, zero_check in copper_specs:
        val = _get(bus, key)
        src = _src(BUS_VER, key, val is not None)
        if val is None:
            st_a, st_b, note = "not run", "not run", "not recorded"
        else:
            st = "checked" if (not zero_check or val == 0) else "fails"
            st_a, st_b = st, st
            note = "HS-BUS-A board figure; independent of arm revision"
        copper_facts.append(_fact(label, val, val, unit, src, src, st_a, st_b, note))
    cross_st_a = (
        "not run"
        if hold_a is None or fuse_hold is None
        else ("checked" if hold_a <= fuse_hold else "fails")
    )
    cross_st_b = (
        "not run"
        if hold_b is None or fuse_hold is None
        else ("checked" if hold_b <= fuse_hold else "fails")
    )
    copper_facts.append(
        _fact(
            "Holding current within the fuse hold the track rise was computed at",
            hold_a,
            hold_b,
            "A",
            _src(REV_A_VER, "power.holding_a_stretched", hold_a is not None),
            _src(REV_B_VER, "power.holding_a_stretched", hold_b is not None),
            cross_st_a,
            cross_st_b,
            f"compared against {BUS_VER}:{fuse_hold_key} ({fuse_hold} A)"
            if fuse_hold is not None
            else "fuse hold not recorded",
        )
    )
    stage_copper: dict[str, Any] = {
        "key": "copper",
        "title": "Copper and DRC",
        "shows": "HS-BUS-A power tracks, pours, and DRC status",
        "facts": copper_facts,
        "iteration": None,
    }

    # Stage 7: revision
    servos_a, servos_b = _get(va, "servos"), _get(vb, "servos")
    mass_a, mass_b = _get(va, "moving_mass_kg"), _get(vb, "moving_mass_kg")
    total_a, total_b = _get(bom_a, "total"), _get(bom_b, "total")
    currency = _get(bom_a, "currency") or _get(bom_b, "currency") or None
    rev_facts = [
        _fact(
            "Servos",
            servos_a,
            servos_b,
            None,
            _src(REV_A_VER, "servos", servos_a is not None),
            _src(REV_B_VER, "servos", servos_b is not None),
            "checked" if servos_a is not None else "not run",
            "checked" if servos_b is not None else "not run",
            "per-joint actuator map",
        ),
        _fact(
            "Moving mass",
            mass_a,
            mass_b,
            "kg",
            _src(REV_A_VER, "moving_mass_kg", mass_a is not None),
            _src(REV_B_VER, "moving_mass_kg", mass_b is not None),
            "checked" if mass_a is not None else "not run",
            "checked" if mass_b is not None else "not run",
            "sum of moving link masses",
        ),
        _fact(
            "Reach (tool from yaw axis)",
            reach_a,
            reach_b,
            "mm",
            _src(REV_A_VER, reach_key, reach_a is not None),
            _src(REV_B_VER, reach_key, reach_b is not None),
            reach_st_a,
            reach_st_b,
            "tool grasp point from yaw axis",
        ),
        _fact(
            "BOM total",
            total_a,
            total_b,
            currency,
            _src(REV_A_BOM, "total", total_a is not None),
            _src(REV_B_BOM, "total", total_b is not None),
            "checked" if total_a is not None else "not run",
            "checked" if total_b is not None else "not run",
            "sum of priced BOM lines",
        ),
    ]
    fmt_cost = (lambda v: f"{currency} {v}") if currency else str
    rev_iter = (
        {
            "before": f"Rev A ({_servo_summary(va)}): {fmt_cost(total_a)}",
            "after": f"Rev B ({_servo_summary(vb)}): {fmt_cost(total_b)}",
            "why": "Rev B swaps every joint to the Feetech STS3215, the SO-ARM100/101's servo",
            "source": f"{README_REL}:Rev B: the same arm on Feetech STS3215 servos (2026-11-27)",
        }
        if total_a is not None and total_b is not None
        else None
    )
    stage_revision: dict[str, Any] = {
        "key": "revision",
        "title": "Revision A to B",
        "shows": "side-by-side rev A and rev B assemblies",
        "facts": rev_facts,
        "iteration": rev_iter,
        "stale": [
            "HS-BUS-A servo bus protocol (follows ROBOTIS DYNAMIXEL TTL; not checked with Feetech STS3215)",
        ],
    }

    return {
        "schema": SCHEMA,
        "machine": "HS-ARM-A",
        "board": "HS-BUS-A",
        "revisions": [
            {"id": "A", "servos": _servo_summary(va)},
            {"id": "B", "servos": _servo_summary(vb)},
        ],
        "stages": [
            stage_requirements,
            stage_sizing,
            stage_fit,
            stage_stress,
            stage_power,
            stage_copper,
            stage_revision,
        ],
    }
