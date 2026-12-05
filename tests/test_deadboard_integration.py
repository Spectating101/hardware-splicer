"""Tests for the DEADBOARD integration (run without node or a DEADBOARD clone)."""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path

import pytest

from hardware_splicer import engineering_toolbelt as tb
from hardware_splicer.integrations import deadboard


def _make_fake_clone(root: Path) -> Path:
    clone = root / "deadboard"
    kicad_ts = clone / "src" / "io" / "kicad.ts"
    kicad_ts.parent.mkdir(parents=True, exist_ok=True)
    kicad_ts.write_text("export function importScenarioOrPcb() {}\n", encoding="utf-8")
    return clone


def _make_fake_npx(bin_dir: Path, canned: dict) -> Path:
    bin_dir.mkdir(parents=True, exist_ok=True)
    npx = bin_dir / "npx"
    payload_literal = json.dumps(canned)
    npx.write_text(
        f"#!{sys.executable}\n"
        "import json, sys\n"
        "from pathlib import Path\n"
        "argv = sys.argv[1:]\n"
        "assert argv[0] == 'tsx', f'expected tsx, got {argv}'\n"
        "assert argv[1] == '.hs/hs_scenario.ts', f'expected .hs/hs_scenario.ts, got {argv}'\n"
        "assert Path(argv[1]).is_file(), 'driver script was not copied into clone'\n"
        "args = json.loads(Path(argv[2]).read_text(encoding='utf-8'))\n"
        "assert 'pcb' in args and 'objectives' in args and 'out_dir' in args\n"
        "print('npx: running deadboard driver')\n"
        f"print({payload_literal!r})\n",
        encoding="utf-8",
    )
    npx.chmod(0o755)
    return npx


def test_deadboard_src_honours_env_and_none(tmp_path, monkeypatch):
    clone = _make_fake_clone(tmp_path)
    monkeypatch.setenv("HARDWARE_SPLICER_DEADBOARD_SRC", str(clone))
    assert deadboard.deadboard_src() == clone

    empty_dir = tmp_path / "not-a-clone"
    empty_dir.mkdir()
    monkeypatch.setenv("HARDWARE_SPLICER_DEADBOARD_SRC", str(empty_dir))
    assert deadboard.deadboard_src() is None

    monkeypatch.setenv("HARDWARE_SPLICER_DEADBOARD_SRC", str(tmp_path / "missing-clone"))
    assert deadboard.deadboard_src() is None

    monkeypatch.setenv("HARDWARE_SPLICER_DEADBOARD_SRC", "")
    assert deadboard.deadboard_src() is None


def test_make_repair_scenarios_raises_when_missing(tmp_path, monkeypatch):
    monkeypatch.setenv("HARDWARE_SPLICER_DEADBOARD_SRC", str(tmp_path / "missing-clone"))
    pcb = tmp_path / "board.kicad_pcb"
    pcb.write_text("(kicad_pcb)\n", encoding="utf-8")
    with pytest.raises(deadboard.DeadboardUnavailable):
        deadboard.make_repair_scenarios(
            pcb,
            objectives=[{"type": "voltage", "a": "F1", "min": 11.4, "max": 12.6}],
            out_dir=tmp_path / "out",
        )


def test_hs_repair_scenario_returns_ok_false_when_missing(tmp_path, monkeypatch):
    from hardware_splicer import state_paths

    monkeypatch.setattr(state_paths, "output_root", lambda: tmp_path)  # so the paths are allowed and the missing tool is what fails
    monkeypatch.setenv("HARDWARE_SPLICER_DEADBOARD_SRC", str(tmp_path / "missing-clone"))
    env = tb.call(
        "hs_repair_scenario",
        {
            "pcb": str(tmp_path / "board.kicad_pcb"),
            "objectives": [{"type": "voltage", "a": "F1", "min": 11.4, "max": 12.6}],
            "out_dir": str(tmp_path / "out"),
        },
    )
    assert not env["ok"]
    assert env["problems"]
    assert env["claim_boundary"] == tb.DEADBOARD_BOUNDARY
    assert "outside" not in env["summary"]



def test_wrapper_and_tool_with_fake_clone_and_npx(tmp_path, monkeypatch):
    from hardware_splicer import state_paths

    monkeypatch.setattr(state_paths, "output_root", lambda: tmp_path)  # the tool writes only inside allowed roots
    clone = _make_fake_clone(tmp_path)
    pcb = tmp_path / "hs_bus_a.kicad_pcb"
    pcb.write_text("(kicad_pcb)\n", encoding="utf-8")
    out_dir = tmp_path / "out"
    objectives = [{"type": "voltage", "a": "F1", "min": 11.4, "max": 12.6}]

    canned_ok = {
        "components": 35,
        "traces": 296,
        "objectives_pass": True,
        "objective_details": ["F1: 12.00 V (ok)"],
        "problems": [
            {
                "seed": 1,
                "faults": [{"kind": "missing", "ref": "F1"}, {"kind": "cold-joint", "ref": "F2"}],
                "file": str(out_dir / "problem-1.pcbfix.json"),
            }
        ],
        "errors": [],
    }
    bin_dir = tmp_path / "bin_ok"
    _make_fake_npx(bin_dir, canned_ok)

    monkeypatch.setenv("HARDWARE_SPLICER_DEADBOARD_SRC", str(clone))
    monkeypatch.setenv("PATH", f"{bin_dir}{os.pathsep}{os.environ.get('PATH', '')}")

    res = deadboard.make_repair_scenarios(
        pcb,
        supply={"net": "/VIN_12V", "volts": 12, "why": "test"},
        objectives=objectives,
        problems=1,
        faults=2,
        seed=1,
        out_dir=out_dir,
    )
    assert res["tool"] == "DEADBOARD"
    assert isinstance(res["seconds"], float)
    assert res["components"] == 35
    assert res["objectives_pass"] is True
    assert len(res["problems"]) == 1
    assert (clone / ".hs" / "hs_scenario.ts").is_file()

    env_ok = tb.call(
        "hs_repair_scenario",
        {
            "pcb": str(pcb),
            "supply_net": "/VIN_12V",
            "supply_volts": 12,
            "objectives": objectives,
            "problems": 1,
            "faults": 2,
            "seed": 1,
            "out_dir": str(out_dir),
        },
    )
    assert env_ok["ok"] is True
    assert env_ok["problems"] == []
    assert env_ok["claim_boundary"] == tb.DEADBOARD_BOUNDARY

    canned_fail_obj = {
        "components": 35,
        "traces": 296,
        "objectives_pass": False,
        "objective_details": ["F1: 0.00 V (fail)"],
        "problems": [],
        "errors": [],
    }
    bin_fail = tmp_path / "bin_fail"
    _make_fake_npx(bin_fail, canned_fail_obj)
    monkeypatch.setenv("PATH", f"{bin_fail}{os.pathsep}{os.environ.get('PATH', '')}")

    env_fail = tb.call(
        "hs_repair_scenario",
        {
            "pcb": str(pcb),
            "objectives": objectives,
            "out_dir": str(out_dir),
        },
    )
    assert env_fail["ok"] is False
    assert "the good board fails its own objectives" in env_fail["problems"]

    canned_no_probs = {
        "components": 35,
        "traces": 296,
        "objectives_pass": True,
        "objective_details": ["F1: 12.00 V (ok)"],
        "problems": [],
        "errors": [],
    }
    bin_empty = tmp_path / "bin_empty"
    _make_fake_npx(bin_empty, canned_no_probs)
    monkeypatch.setenv("PATH", f"{bin_empty}{os.pathsep}{os.environ.get('PATH', '')}")

    env_empty = tb.call(
        "hs_repair_scenario",
        {
            "pcb": str(pcb),
            "objectives": objectives,
            "out_dir": str(out_dir),
        },
    )
    assert env_empty["ok"] is False
    assert env_empty["problems"]


def test_hs_repair_scenario_refuses_paths_outside_the_allowed_roots(tmp_path):
    from hardware_splicer import engineering_toolbelt as tb

    env = tb.call("hs_repair_scenario", {"pcb": str(tmp_path / "b.kicad_pcb"), "out_dir": str(tmp_path / "out"), "objectives": ["x"]})
    assert env["ok"] is False and "outside" in env["summary"]
