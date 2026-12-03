"""Tests for hardware_splicer.machine_story."""
from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

from hardware_splicer.machine_story import ALLOWED_STATUSES, build_story
from hardware_splicer.state_paths import repo_root


def _resolve_json(root: Path, source: str) -> Any:
    rel_path, key_path = source.split(":", 1)
    data = json.loads((root / rel_path).read_text(encoding="utf-8"))
    parts = key_path.split(".")
    cur: Any = data
    for i, part in enumerate(parts):
        if part == "*":
            rest = parts[i + 1 :]
            items = cur.values() if isinstance(cur, dict) else cur
            vals = []
            for item in items:
                sub = item
                for r in rest:
                    sub = sub[int(r)] if isinstance(sub, list) and r.isdigit() else sub[r]
                vals.append(sub)
            return sum(vals)
        cur = cur[int(part)] if isinstance(cur, list) and part.isdigit() else cur[part]
    return cur


def _readme_headings(path: Path) -> set[str]:
    text = path.read_text(encoding="utf-8")
    return {m.strip() for m in re.findall(r"^#+\s+(.*)$", text, flags=re.MULTILINE)}


def _count_guaranteed_logic_links(entries: list[dict[str, Any]]) -> int:
    return sum(
        1
        for entry in entries
        if isinstance(entry, dict)
        and entry.get("guaranteed") is True
        and not str(entry.get("link", "")).startswith("ROBOTIS")
    )


def _iter_strings(obj: Any):
    if isinstance(obj, str):
        yield obj
    elif isinstance(obj, dict):
        for k, v in obj.items():
            yield from _iter_strings(k)
            yield from _iter_strings(v)
    elif isinstance(obj, list):
        for item in obj:
            yield from _iter_strings(item)


def test_sources_resolve_and_match_values() -> None:
    root = repo_root()
    story = build_story(root)
    assert len(story["stages"]) == 7

    for stage in story["stages"]:
        for fact in stage["facts"]:
            for side, src_key in (("a", "source_a"), ("b", "source_b")):
                src = fact[src_key]
                if src is None:
                    continue
                rel_path, ref = src.split(":", 1)
                src_file = root / rel_path
                assert src_file.is_file(), f"missing source file: {src}"
                if rel_path.endswith(".json"):
                    resolved = _resolve_json(root, src)
                    if fact["label"] == "Servo bus protocol":
                        assert isinstance(resolved, list), f"expected list at {src}"
                        expected = _count_guaranteed_logic_links(resolved)
                        assert isinstance(fact[side], int), f"expected int count for {src}"
                        assert fact[side] == expected, f"mismatch for {src}"
                        assert fact["unit"] == "links guaranteed"
                    elif fact[side] is None and fact[f"status_{side}"] == "not run":
                        assert resolved, f"expected non-empty record at {src}"
                    else:
                        assert resolved == fact[side], f"mismatch for {src}"
                elif rel_path.endswith(".md"):
                    headings = _readme_headings(src_file)
                    assert ref in headings, f"missing heading {ref!r} in {rel_path}"


def test_stall_shares_match_static_torque() -> None:
    root = repo_root()
    story = build_story(root)
    sizing = next(s for s in story["stages"] if s["key"] == "sizing")
    va = json.loads((root / "projects/hs-arm-a/verification.json").read_text(encoding="utf-8"))
    vb = json.loads((root / "projects/hs-arm-a/rev-b/verification.json").read_text(encoding="utf-8"))

    by_label = {f["label"].lower(): f for f in sizing["facts"]}
    for joint in ("shoulder", "elbow", "wrist_pitch"):
        fact = by_label[f"{joint.replace('_', ' ')} stall share"]
        assert fact["a"] == va["static_torque"][joint]["stall_share"]
        assert fact["b"] == vb["static_torque"][joint]["stall_share"]
        assert fact["status_a"] == ("checked" if va["static_torque"][joint]["pass"] else "fails")
        assert fact["status_b"] == ("checked" if vb["static_torque"][joint]["pass"] else "fails")


def test_no_forbidden_wording() -> None:
    story = build_story(repo_root())
    for text in _iter_strings(story):
        low = text.lower()
        assert "verified" not in low, f"forbidden word 'verified' in: {text!r}"
        assert "ready" not in low, f"forbidden word 'ready' in: {text!r}"


def test_stage_4_stress_matches_the_builds_stall_cases() -> None:
    root = repo_root()
    record = json.loads((root / "projects/hs-arm-a/fea/build_stall_cases.json").read_text(encoding="utf-8"))
    plan = json.loads((root / "projects/hs-arm-a/print_plan.json").read_text(encoding="utf-8"))
    stage_4 = build_story(root)["stages"][3]
    assert stage_4["key"] == "stress"
    assert stage_4["note"].startswith(record["verdict"] + " The values below are for the way the print plan prints")
    assert stage_4["note"].endswith("lowest: rev B's gripper jaw, 2.21 printed +z up.")
    assert stage_4["limits"] == record["not_checked"]
    by_label = {f["label"]: f for f in stage_4["facts"]}
    rows = {rev: record["revisions"][rev]["rows"] for rev in ("A", "B")}
    for part, title in (("base_housing", "Base housing"), ("turntable", "Turntable"), ("upper_arm", "Upper arm"),
                        ("forearm", "Forearm"), ("wrist", "Wrist"), ("gripper_base", "Gripper base"), ("gripper_jaw", "Gripper jaw")):
        low = {rev: min((r for r in rows[rev] if r["part"] == part), key=lambda r: r["factor_of_safety"]) for rev in ("A", "B")}
        fact = by_label[f"{title} factor of safety ({low['A']['case']})"]
        for rev, key in (("A", "a"), ("B", "b")):
            # the value is the factor of safety the way the print plan prints the part: its lowest case that way up
            planned = next(p for p in plan["revisions"][rev]["parts"] if p["part"] == part)
            that_way = min(r["by_print_up"][planned["print_up"][1]]["factor_of_safety"] for r in rows[rev] if r["part"] == part)
            assert fact[key] == planned["factor_of_safety"] == that_way
            assert fact[f"status_{key}"] == ("checked" if that_way >= 2 else "fails")
            assert fact[f"source_{key}"].startswith("projects/hs-arm-a/print_plan.json:revisions.")
            assert f"{rev}: print {planned['print_up']} up, {planned['support_g']:g} g support" in fact["note"]
            for flag in low[rev]["flags"]:
                assert flag in fact["note"]
    assert by_label["Printed PLA layer bond"]["a"] == record["material"]["layer_mpa"] == 17
    assert by_label["Upper arm peak stress at elbow stall"]["unit"] == "MPa"
    for rev, key in (("A", "a"), ("B", "b")):
        assert by_label["Support filament, printed as planned"][key] == plan["revisions"][rev]["totals"]["support_g"]
        assert by_label["Print time, every printed part"][key] == plan["revisions"][rev]["totals"]["hours"]


def test_stage_4_stress_fos_threshold_and_missing_file(tmp_path: Path) -> None:
    # Without the build's stall cases the stage falls back to the whole-face link record.
    missing_story = build_story(tmp_path)
    missing_stress = missing_story["stages"][3]
    assert missing_stress["key"] == "stress"
    assert len(missing_stress["facts"]) == 1
    assert missing_stress["facts"][0]["label"] == "Link structural FEM"
    assert missing_stress["facts"][0]["status_a"] == "not run"
    assert missing_stress["facts"][0]["status_b"] == "not run"

    fea_path = tmp_path / "projects/hs-arm-a/fea/link_stall_proof.json"
    fea_path.parent.mkdir(parents=True, exist_ok=True)
    fea_path.write_text(
        json.dumps(
            {
                "material": {"yield_mpa": 51},
                "links": [
                    {"link": "upper_arm", "rev": "A", "max_von_mises_mpa": 30.0, "factor_of_safety": 1.7},
                    {"link": "upper_arm", "rev": "B", "max_von_mises_mpa": 25.5, "factor_of_safety": 2.0},
                    {"link": "forearm", "rev": "A", "max_von_mises_mpa": 10.0, "factor_of_safety": 5.1},
                    {"link": "forearm", "rev": "B", "max_von_mises_mpa": 28.0, "factor_of_safety": 1.82},
                ],
                "verdict": "Synthetic test verdict.",
                "not_checked": ["Base link not analysed"],
            }
        ),
        encoding="utf-8",
    )
    story = build_story(tmp_path)
    by_label = {f["label"]: f for f in story["stages"][3]["facts"]}
    assert by_label["Upper arm factor of safety"]["status_a"] == "fails"
    assert by_label["Upper arm factor of safety"]["status_b"] == "checked"
    assert by_label["Forearm factor of safety"]["status_a"] == "checked"
    assert by_label["Forearm factor of safety"]["status_b"] == "fails"


def test_statuses_are_allowed() -> None:
    story = build_story(repo_root())
    for stage in story["stages"]:
        for fact in stage["facts"]:
            assert fact["status_a"] in ALLOWED_STATUSES, f"bad status_a on {fact['label']}"
            assert fact["status_b"] in ALLOWED_STATUSES, f"bad status_b on {fact['label']}"


def test_all_stalled_fact_is_not_fails() -> None:
    story = build_story(repo_root())
    power = next(s for s in story["stages"] if s["key"] == "power")
    fact = next(f for f in power["facts"] if f["label"] == "All joints stalled current")
    assert fact["status_a"] != "fails"
    assert fact["status_b"] != "fails"


def test_cross_domain_copper_fact_rev_b_checked() -> None:
    story = build_story(repo_root())
    copper = next(s for s in story["stages"] if s["key"] == "copper")
    fact = next(
        f
        for f in copper["facts"]
        if f["label"] == "Holding current within the fuse hold the track rise was computed at"
    )
    assert fact["status_a"] == "checked"
    assert fact["status_b"] == "checked"
    assert fact["source_a"] == "projects/hs-arm-a/verification.json:power.holding_a_stretched"
    assert fact["source_b"] == "projects/hs-arm-a/rev-b/verification.json:power.holding_a_stretched"


def test_protocol_is_only_stale_or_not_run_for_rev_b_in_power_and_copper() -> None:
    story = build_story(repo_root())
    flagged = [
        fact
        for stage in story["stages"]
        if stage["key"] in {"power", "copper"}
        for fact in stage["facts"]
        if fact["status_b"] in {"stale", "not run"}
    ]
    assert len(flagged) == 1
    assert flagged[0]["label"] == "Servo bus protocol"
    assert flagged[0]["b"] is None
    assert flagged[0]["status_b"] == "not run"


def test_stage_4_from_build_cases_fails_a_part_under_two(tmp_path: Path) -> None:
    path = tmp_path / "projects/hs-arm-a/fea/build_stall_cases.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    row = lambda part, fos, flags=(): {"part": part, "case": "stall", "factor_of_safety": fos, "print_up": "y", "flags": list(flags),
                                        "peak_mpa": 5.0}
    path.write_text(json.dumps({
        "verdict": "Synthetic.", "not_checked": ["x"], "material": {"yield_mpa": 51, "layer_mpa": 17},
        "revisions": {"A": {"rows": [row("gripper_base", 4.3), row("upper_arm", 6.3, ["not converged: a sharp inside corner"])]},
                      "B": {"rows": [row("gripper_base", 1.43), row("upper_arm", 5.0)]}},
    }), encoding="utf-8")
    by_label = {f["label"]: f for f in build_story(tmp_path)["stages"][3]["facts"]}
    base = by_label["Gripper base factor of safety (stall)"]
    assert (base["status_a"], base["status_b"]) == ("checked", "fails")
    arm = by_label["Upper arm factor of safety (stall)"]
    assert arm["note"] == "rule: >= 2 · A: print y up; not converged: a sharp inside corner · B: print y up"
    assert "Turntable factor of safety (stall)" not in by_label  # no rows: no fact
