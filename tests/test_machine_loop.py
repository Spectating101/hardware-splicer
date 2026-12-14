"""machine_loop: HS drives a designer until the job's acceptance suite passes."""
from __future__ import annotations

import json
import sys
from pathlib import Path

from hardware_splicer import machine_loop as ml

ACCEPT = r'''
import json, sys
from pathlib import Path
d = Path(sys.argv[1])
v = (d / "value.txt").read_text().strip() if (d / "value.txt").is_file() else ""
fails = [] if v == "42" else [f"slot {k} wrong: expected 42, measured {v or 0}" for k in range(1, 4)]
print(json.dumps({"ok": not fails, "failures": fails, "report": {"value": v}}))
'''
# a designer that guesses 7 first, then reads the feedback and writes 42; it records each prompt it got
DESIGNER = r'''
import sys, pathlib
prompt = sys.stdin.read()
log = pathlib.Path(sys.argv[1]); log.write_text(log.read_text() + "\n=====\n" + prompt if log.exists() else prompt)
assert pathlib.Path("brief.md").is_file() and pathlib.Path("lib/parts.lib").is_file()
pathlib.Path("design/value.txt").write_text("42" if "expected 42" in prompt else "7")
'''


def _job(tmp_path):
    job = tmp_path / "job"
    job.mkdir()
    (job / "brief.md").write_text("write 42 into design/value.txt")
    (job / "acceptance.py").write_text(ACCEPT)
    return job


def test_the_loop_feeds_back_failures_and_stops_when_the_suite_passes(tmp_path, monkeypatch):
    job = _job(tmp_path)
    (tmp_path / "lib").mkdir()
    (tmp_path / "lib" / "parts.lib").write_text("* parts")
    monkeypatch.setattr(ml, "REPO", tmp_path)
    prompts = tmp_path / "prompts.txt"
    designer = ml.command_designer([sys.executable, "-c", DESIGNER, str(prompts)])
    out = ml.run_loop(job, designer, rounds=4, extra_files=["lib/parts.lib"])
    assert out["ok"] and out["rounds"] == 2
    assert (job / "design" / "value.txt").read_text() == "42"
    sent = prompts.read_text().split("=====")
    assert "design/" in sent[0] and "Round 2" in sent[1]
    assert all("Reference files HS copied into this workspace for you" in p and "lib/parts.lib" in p for p in sent)
    assert "slot N wrong: expected 42, measured 7  [N = 1-3]" in sent[1]  # three slot failures sent as one line
    assert "The design's files now" not in sent[0] and "design/value.txt" in sent[1]  # listed once there are files
    log = [json.loads(line) for line in (job / "loop_log.jsonl").read_text().splitlines()]
    assert [r["ok"] for r in log] == [False, True] and log[0]["failures"] == 3


def test_a_design_that_already_passes_is_logged_as_a_recheck(tmp_path, monkeypatch):
    job = _job(tmp_path)
    monkeypatch.setattr(ml, "REPO", tmp_path)
    (job / "design").mkdir()
    (job / "design" / "value.txt").write_text("42")
    never = ml.command_designer([sys.executable, "-c", "raise SystemExit('the designer must not run')"])
    out = ml.run_loop(job, never, rounds=3)
    assert out["ok"] and out["rounds"] == 0
    log = [json.loads(line) for line in (job / "loop_log.jsonl").read_text().splitlines()]
    assert len(log) == 1 and log[0]["recheck"] and log[0]["ok"] and log[0]["suite"]


def test_the_loop_reports_when_rounds_run_out(tmp_path, monkeypatch):
    job = _job(tmp_path)
    monkeypatch.setattr(ml, "REPO", tmp_path)
    stubborn = ml.command_designer([sys.executable, "-c", "import pathlib; pathlib.Path('design/value.txt').write_text('7')"])
    out = ml.run_loop(job, stubborn, rounds=2)
    assert not out["ok"] and out["rounds"] == 2 and out["summary"].startswith("still failing after 2 round(s)")


def test_grouping_names_the_slots_and_the_range_measured():
    lines = [f"tier: slot {k} running: expected i(vm{k}) above 1.8, measured {1.5 + k / 100}" for k in (1, 2, 3, 7)]
    lines.append("mains: 20 A over 16 A")
    grouped = ml.group_failures(lines)
    assert grouped[0] == "tier: slot N running: expected i(vmN) above 1.8, measured 1.51 to 1.57  [N = 1-3, 7]"
    assert grouped[1] == "mains: 20 A over 16 A"


def test_a_failed_designer_round_preserves_the_previous_design(tmp_path, monkeypatch):
    job = _job(tmp_path)
    (job / "design").mkdir()
    (job / "design" / "value.txt").write_text("7")
    monkeypatch.setattr(ml, "REPO", tmp_path)
    crash = ml.command_designer([sys.executable, "-c", "import pathlib, sys; pathlib.Path('design/value.txt').write_text('corrupt'); sys.exit(1)"])
    out = ml.run_loop(job, crash, rounds=1)
    assert not out["ok"] and (job / "design" / "value.txt").read_text() == "7"
