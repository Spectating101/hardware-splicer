"""Tests for the mesh2cad CLI integration (run without mesh2cad or CadQuery installed)."""
from __future__ import annotations

import sys
from pathlib import Path

from hardware_splicer import engineering_toolbelt as tb
from hardware_splicer.integrations import mesh2cad


def test_mesh2cad_bin_honours_env_and_none(tmp_path, monkeypatch):
    fake = tmp_path / "mesh2cad"
    fake.write_text("#!/bin/sh\n", encoding="utf-8")
    monkeypatch.setenv("HARDWARE_SPLICER_MESH2CAD", str(fake))
    assert mesh2cad.mesh2cad_bin() == fake

    monkeypatch.setenv("HARDWARE_SPLICER_MESH2CAD", str(tmp_path / "missing-mesh2cad"))
    assert mesh2cad.mesh2cad_bin() is None


def test_convert_retries_without_cadquery_on_failure(tmp_path, monkeypatch):
    fake_bin = tmp_path / "fake-mesh2cad"
    fake_bin.write_text(
        f"#!{sys.executable}\n"
        "import sys\n"
        "from pathlib import Path\n"
        "argv = sys.argv[1:]\n"
        "if '--cadquery' in argv:\n"
        "    sys.stderr.write('cadquery script refused for this shape\\n')\n"
        "    sys.exit(1)\n"
        "out_path = Path(argv[argv.index('-o') + 1])\n"
        "out_path.write_text('', encoding='utf-8')\n"
        "print('converted without script')\n",
        encoding="utf-8",
    )
    fake_bin.chmod(0o755)
    monkeypatch.setenv("HARDWARE_SPLICER_MESH2CAD", str(fake_bin))

    stl = tmp_path / "part.stl"
    stl.write_text("solid part\nendsolid part\n", encoding="utf-8")
    out_step = tmp_path / "part.step"
    script = tmp_path / "part.py"

    res = mesh2cad.convert(stl, out_step, cadquery_script=script)
    assert res["tool"] == "mesh2cad"
    assert res["exit_code"] == 0
    assert res["script_refused"] is True
    assert res["script"] is None
    assert res["step"] == str(out_step.resolve())
    assert out_step.is_file()
    assert res["message"] == "converted without script"


def test_hs_mesh_to_cad_reports_ok_false_when_missing(tmp_path, monkeypatch):
    from hardware_splicer import state_paths

    monkeypatch.setattr(state_paths, "output_root", lambda: tmp_path)  # so the paths are allowed and the missing tool is what fails
    monkeypatch.setenv("HARDWARE_SPLICER_MESH2CAD", str(tmp_path / "missing-mesh2cad"))
    env = tb.call(
        "hs_mesh_to_cad",
        {
            "stl": str(tmp_path / "part.stl"),
            "out_step": str(tmp_path / "part.step"),
        },
    )
    assert not env["ok"]
    assert env["problems"]
    assert "round trip" in (env["claim_boundary"] or "")
    assert "outside" not in env["summary"]



def test_a_conversion_that_times_out_is_reported_not_raised(tmp_path, monkeypatch):
    import stat
    from hardware_splicer.integrations import mesh2cad

    slow = tmp_path / "mesh2cad"
    slow.write_text("#!/bin/sh\nsleep 5\n")
    slow.chmod(slow.stat().st_mode | stat.S_IEXEC)
    monkeypatch.setenv("HARDWARE_SPLICER_MESH2CAD", str(slow))
    stl = tmp_path / "part.stl"
    stl.write_text("solid x\nendsolid x\n")
    res = mesh2cad.convert(stl, tmp_path / "out.step", cadquery_script=tmp_path / "out.py", timeout_s=1)
    assert res["timed_out"] is True and res["exit_code"] is None and res["step"] is None
    assert res["script_refused"] is False and "timed out" in res["message"]


def test_a_score_that_times_out_raises_mesh2cad_error(tmp_path):
    import pytest

    slow_python = tmp_path / "python"
    slow_python.write_text("#!/bin/sh\nsleep 5\n")
    slow_python.chmod(0o755)
    with pytest.raises(mesh2cad.Mesh2CadError, match="timed out after 1 s"):
        mesh2cad.score(tmp_path / "ref.step", tmp_path / "got.step", python=slow_python, timeout_s=1)


def test_score_script_compiles_and_names_its_method():
    compile(mesh2cad._SCORE_SCRIPT, "<score>", "exec")
    assert '"iou_method": method' in mesh2cad._SCORE_SCRIPT


def test_hs_mesh_to_cad_refuses_paths_outside_the_allowed_roots(tmp_path):
    from hardware_splicer import engineering_toolbelt as tb

    env = tb.call("hs_mesh_to_cad", {"stl": str(tmp_path / "a.stl"), "out_step": str(tmp_path / "a.step")})
    assert env["ok"] is False and "outside" in env["summary"]


def test_cad_lookup_prefers_provisioned_tools_over_legacy(tmp_path, monkeypatch):
    from hardware_splicer.integrations.mesh2cad import cad_python
    monkeypatch.setattr(Path, "home", lambda: tmp_path)
    monkeypatch.delenv("HARDWARE_SPLICER_CAD_PYTHON", raising=False)
    root = tmp_path / ".local/share/hardware-splicer"
    legacy = root / "cad-venv/bin/python"
    provisioned = root / "tools/cad-venv/bin/python"
    assert cad_python() is None
    legacy.parent.mkdir(parents=True)
    legacy.touch()
    assert cad_python() == legacy
    provisioned.parent.mkdir(parents=True)
    provisioned.touch()
    assert cad_python() == provisioned
    monkeypatch.setenv("HARDWARE_SPLICER_CAD_PYTHON", str(legacy))
    assert cad_python() == legacy
    monkeypatch.setenv("HARDWARE_SPLICER_CAD_PYTHON", "")
    assert cad_python() is None
    monkeypatch.setenv("HARDWARE_SPLICER_CAD_PYTHON", str(root / "missing"))
    assert cad_python() is None
