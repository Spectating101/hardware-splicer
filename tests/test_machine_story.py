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
                    sub = sub[r]
                vals.append(sub)
            return sum(vals)
        cur = cur[part]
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


def test_stage_4_stress_is_not_run() -> None:
    story = build_story(repo_root())
    stage_4 = story["stages"][3]
    assert stage_4["key"] == "stress"
    assert stage_4["facts"]
    for fact in stage_4["facts"]:
        assert fact["status_a"] == "not run"
        assert fact["status_b"] == "not run"
        assert fact["a"] is None
        assert fact["b"] is None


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
