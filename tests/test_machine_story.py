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


def test_stage_4_stress_matches_link_stall_proof() -> None:
    root = repo_root()
    proof = json.loads((root / "projects/hs-arm-a/fea/link_stall_proof.json").read_text(encoding="utf-8"))
    story = build_story(root)
    stage_4 = story["stages"][3]
    assert stage_4["key"] == "stress"
    assert stage_4["shows"] == "stall-torque stress on the printed arm links (FieldCraft, linear static)"
    assert stage_4["note"] == proof["verdict"]
    assert stage_4["limits"] == proof["not_checked"]

    rows = {(row["link"], row["rev"]): row for row in proof["links"]}
    by_label = {f["label"]: f for f in stage_4["facts"]}

    ua_stress = by_label["Upper arm peak stress at elbow stall"]
    assert ua_stress["a"] == rows[("upper_arm", "A")]["max_von_mises_mpa"]
    assert ua_stress["b"] == rows[("upper_arm", "B")]["max_von_mises_mpa"]
    assert ua_stress["unit"] == "MPa"
    assert ua_stress["status_a"] == "checked"
    assert ua_stress["status_b"] == "checked"

    ua_fos = by_label["Upper arm factor of safety"]
    assert ua_fos["a"] == rows[("upper_arm", "A")]["factor_of_safety"]
    assert ua_fos["b"] == rows[("upper_arm", "B")]["factor_of_safety"]
    assert ua_fos["unit"] == "x"
    assert ua_fos["status_a"] == ("checked" if ua_fos["a"] >= 2 else "fails")
    assert ua_fos["status_b"] == ("checked" if ua_fos["b"] >= 2 else "fails")

    fa_stress = by_label["Forearm peak stress at wrist stall"]
    assert fa_stress["a"] == rows[("forearm", "A")]["max_von_mises_mpa"]
    assert fa_stress["b"] == rows[("forearm", "B")]["max_von_mises_mpa"]
    assert fa_stress["unit"] == "MPa"
    assert fa_stress["status_a"] == "checked"
    assert fa_stress["status_b"] == "checked"

    fa_fos = by_label["Forearm factor of safety"]
    assert fa_fos["a"] == rows[("forearm", "A")]["factor_of_safety"]
    assert fa_fos["b"] == rows[("forearm", "B")]["factor_of_safety"]
    assert fa_fos["unit"] == "x"
    assert fa_fos["status_a"] == ("checked" if fa_fos["a"] >= 2 else "fails")
    assert fa_fos["status_b"] == ("checked" if fa_fos["b"] >= 2 else "fails")

    pla = by_label["Printed PLA yield strength"]
    assert pla["a"] == proof["material"]["yield_mpa"]
    assert pla["b"] == proof["material"]["yield_mpa"]
    assert pla["unit"] == "MPa"
    assert pla["status_a"] == "given"
    assert pla["status_b"] == "given"
    assert pla["source_a"] == "projects/hs-arm-a/fea/link_stall_proof.json:material.yield_mpa"
    assert pla["source_b"] == "projects/hs-arm-a/fea/link_stall_proof.json:material.yield_mpa"

    # The other parts: one fact each, the lowest factor of safety among the part's load cases on each revision;
    # rev B is "not run" for a part it has no row for.
    others = proof["other_parts"]
    for part, title in (("base_housing", "Base housing"), ("turntable", "Turntable"), ("wrist", "Wrist"),
                        ("gripper_base", "Gripper base"), ("gripper_jaw", "Gripper jaw")):
        low_a = min((r for r in others if r["part"] == part and r["rev"] == "A"), key=lambda r: r["factor_of_safety"])
        b_rows = [r for r in others if r["part"] == part and r["rev"] == "B"]
        low_b = min(b_rows, key=lambda r: r["factor_of_safety"]) if b_rows else None
        fact = by_label[f"{title} factor of safety ({low_a['case']})"]
        assert fact["a"] == low_a["factor_of_safety"]
        assert fact["status_a"] == ("checked" if fact["a"] >= 2 else "fails")
        if low_b is None:
            assert fact["b"] is None and fact["status_b"] == "not run"
        else:
            assert fact["b"] == low_b["factor_of_safety"]
            assert fact["status_b"] == ("checked" if fact["b"] >= 2 else "fails")
            assert fact["source_b"].startswith("projects/hs-arm-a/fea/link_stall_proof.json:other_parts.")

    # The jaw is measured on both revisions now; nothing is left unresolved.
    jaw = by_label["Gripper jaw factor of safety (gripper stall against an object)"]
    assert jaw["a"] is not None and jaw["b"] is not None
    assert "unresolved" not in proof
    assert "Gripper jaw" not in by_label


def test_stage_4_stress_fos_threshold_and_missing_file(tmp_path: Path) -> None:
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
