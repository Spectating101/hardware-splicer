"""A check that runs out of time on a busy computer says so, is not called a crash, and is never a pass."""
import json
import subprocess
import sys
from pathlib import Path

import pytest

from hardware_splicer import assembly_quality, behaviour_checks as bc, bounded_process, buildability_gate, engineering_toolbelt as tb, firmware_compile, firmware_sim, form_check
from hardware_splicer import machine_agent_loop as al, machine_loop as ml, prompt_to_job as ptj

SLOW = bounded_process.TOO_SLOW


def late(cmd, *a, timeout=None, **k):
    raise subprocess.TimeoutExpired(cmd, timeout)


def said(failures):
    assert failures and all(SLOW in f and "try again" in f and "crash" not in f for f in failures), failures
    return True


@pytest.fixture
def design(tmp_path, monkeypatch):
    (tmp_path / "cad").mkdir()
    (tmp_path / "cad/assembly.step").write_text("x")
    monkeypatch.setenv("HARDWARE_SPLICER_DIGITAL_PYTHON", sys.executable)  # no CAD tool is run here: it only has to be found
    return tmp_path


def test_step_fit_and_the_measuring_of_a_model(design, monkeypatch):
    monkeypatch.setattr(subprocess, "run", late)
    fit = buildability_gate.audit_cad(design)
    assert fit["ok"] is False and fit["assemblies"] == [{"step": "assembly.step", "ok": False, "too_slow": True}] and said(fit["problems"])
    assert "assembly.step: step_fit" in fit["problems"][0]
    shape = assembly_quality.check(design, {"bom": [{"part_number": "P", "item": "motor"}]})
    assert shape["ok"] is False and said(shape["failures"])
    fails, _ = form_check.check(design, {"enclosure": {"closed_dimensions_mm": {"w": 100, "d": 60, "h": 20}}}, {"kinds": []})
    assert said([f for f in fails if "measuring" in f])
    assert said(form_check.check(design, {}, {"kinds": []})[0])


def test_a_tool_the_designer_calls(design, monkeypatch):
    monkeypatch.setattr(subprocess, "run", late)
    got = tb.call("hs_step_fit", {"step": "cad/assembly.step"}, folder=design)
    assert got["ok"] is False and said(got["problems"])


@pytest.mark.parametrize("run", [al.run_suite, lambda job, design, timeout_s=1800: ml.run_acceptance(job, timeout_s)])
def test_the_suite(tmp_path, run):
    (tmp_path / "design").mkdir()
    suite = tmp_path / "acceptance.py"
    for text, limit in (("import time; time.sleep(20)", 1), ("import subprocess; subprocess.run(['sleep', '9'], timeout=0.1)", 60), ("raise TimeoutError('no answer')", 60)):
        suite.write_text(text)
        got = run(tmp_path, tmp_path / "design", timeout_s=limit)
        assert got["ok"] is False and said(got["failures"])
    suite.write_text("raise ValueError('timed out after 3 s')")
    assert "crashed" in run(tmp_path, tmp_path / "design")["failures"][0], "a fault of the suite's own is still called one"


def test_a_suite_whose_check_ran_out_of_time_says_so_itself(tmp_path):
    text = ptj._render_acceptance_py(ptj.scope_prompt("A 12 V fan controller under NT$2000.") | {"slug": "x", "title": "x"})
    (tmp_path / "acceptance.py").write_text(text.replace('if __name__ == "__main__":', 'def run(*a, **k):\n    subprocess.run(["sleep", "9"], timeout=0.1)\n\n\nif __name__ == "__main__":'))
    got = subprocess.run([ptj.sys.executable, str(tmp_path / "acceptance.py"), str(tmp_path)], capture_output=True, text=True, env={**ptj.os.environ, "PYTHONPATH": str(Path(ptj.__file__).parents[1])})
    assert got.returncode == 1, got.stderr
    verdict = json.loads(got.stdout)
    assert verdict["ok"] is False and said(verdict["failures"]) and "sleep" in verdict["failures"][0]


def test_a_suite_too_slow_to_check_itself_has_caught_nothing(tmp_path, monkeypatch):
    monkeypatch.setattr(ptj, "_write_reference_candidate", lambda d, spec: (d.mkdir(parents=True), (d / "machine.json").write_text('{"bom": [{}, {}]}')))
    monkeypatch.setattr(ptj, "_run_acc", lambda acc, d: (1, {"ok": False, "failures": [bounded_process.too_slow("x")]}))
    spec = {**ptj.scope_prompt("A 12 V fan controller under NT$2000."), "domains": []}
    assert ptj.verify_suite_catches_faults(tmp_path, spec)["caught"] == 0


def test_compiling_and_simulating_firmware(tmp_path, monkeypatch):
    (tmp_path / "s").mkdir()
    (tmp_path / "s/s.ino").write_text("void setup(){} void loop(){}")
    monkeypatch.setattr(firmware_compile, "cli_path", lambda: Path("/bin/true"))
    monkeypatch.setattr(firmware_compile, "_config", lambda cli: [])
    monkeypatch.setattr(firmware_sim, "harness_path", lambda: Path("/bin/true"))
    monkeypatch.setattr(subprocess, "run", late)
    assert said(firmware_compile.compile_sketch(tmp_path / "s", "arduino:avr:uno")["problems"])
    elf, built = firmware_sim.build_elf(tmp_path / "s", "arduino:avr:uno", tmp_path / "out")
    assert elf is None and said(built["problems"])
    (tmp_path / "x.elf").write_text("")
    got = firmware_sim.simulate({"sketch": str(tmp_path / "s"), "elf": str(tmp_path / "x.elf"), "fqbn": "arduino:avr:uno", "pins": {}})
    assert got["ok"] is False and said(got["problems"])
    # and in the behaviour check: every run that did not finish is a failure, not a rule that passed
    signals = {"lid": {"kind": "event"}, "fan": {"kind": "output"}}
    rule = {"type": "when", "quote": "lid open, fan on", "when": {"all": [{"signal": "lid", "op": "on"}]}, "then": {"all": [{"signal": "fan", "op": "on"}]}}
    mj = {"controller": {"catalog_id": "arduino_uno", "fqbn": "arduino:avr:uno", "sketch": "s/s.ino"}, "function": {"behaviour": {"signals": {"lid": {"pin": 2}, "fan": {"pin": 5}}}}}
    monkeypatch.setattr(firmware_sim, "build_elf", lambda *a: (tmp_path / "x.elf", {"ok": True}))
    monkeypatch.setattr(firmware_sim, "_run_with_plant", lambda *a, **k: late(["step_harness"], timeout=120))
    fails, rep = bc.check(bc.make_spec(signals, [rule]), tmp_path, mj, [])
    assert fails and all(SLOW in f for f in fails), fails
    assert [r["result"] for r in rep["rules"]] == ["not tested"] and SLOW in rep["rules"][0]["why"]
