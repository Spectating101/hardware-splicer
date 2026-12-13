import pytest

from hardware_splicer import firmware_compile as fc

needs_cli = pytest.mark.skipif(fc.cli_path() is None, reason="arduino-cli not installed")


def _sketch(tmp_path, name, body):
    d = tmp_path / name
    d.mkdir()
    (d / f"{name}.ino").write_text(body)
    return d / f"{name}.ino"


def test_without_arduino_cli_the_check_says_so(monkeypatch, tmp_path):
    monkeypatch.setattr(fc, "cli_path", lambda: None)
    res = fc.compile_sketch(_sketch(tmp_path, "blink", "void setup(){}\nvoid loop(){}\n"), "arduino:avr:uno")
    assert not res["ok"] and "arduino-cli not found" in res["problems"][0]


@needs_cli
def test_a_sketch_that_builds_reports_flash_and_ram(tmp_path):
    res = fc.compile_sketch(_sketch(tmp_path, "blink", "void setup(){pinMode(13,OUTPUT);}\nvoid loop(){digitalWrite(13,HIGH);}\n"),
                            "arduino:avr:uno")
    assert res["ok"] and res["compiled"]
    assert res["flash_max"] == 32256 and 0 < res["flash_bytes"] < res["flash_max"]


@needs_cli
def test_a_sketch_with_an_error_does_not_pass(tmp_path):
    res = fc.compile_sketch(_sketch(tmp_path, "bad", "void setup(){ undefined_call(); }\nvoid loop(){}\n"), "arduino:avr:uno")
    assert not res["ok"] and not res["compiled"]
    assert any("undefined_call" in e for e in res["errors"])


@needs_cli
def test_a_missing_library_is_named_not_fetched(tmp_path):
    res = fc.compile_sketch(_sketch(tmp_path, "lib", "#include <NoSuchHsLibrary.h>\nvoid setup(){}\nvoid loop(){}\n"),
                            "arduino:avr:uno")
    assert not res["ok"]
    assert "NoSuchHsLibrary.h not found" in res["problems"][0]


@needs_cli
def test_the_ino_file_name_need_not_match_its_folder(tmp_path):
    d = tmp_path / "firmware"
    d.mkdir()
    (d / "pump.ino").write_text("void setup(){}\nvoid loop(){}\n")
    assert fc.compile_sketch(d / "pump.ino", "arduino:avr:uno")["ok"]


@needs_cli
def test_the_toolbelt_tool_compiles_a_sketch(tmp_path):
    from hardware_splicer import engineering_toolbelt as tb
    env = tb.call("hs_firmware_compile", {"sketch": str(_sketch(tmp_path, "ok", "void setup(){}\nvoid loop(){}\n")),
                                          "fqbn": "arduino:avr:uno"})
    assert env["ok"] and env["summary"].startswith("compiles for arduino:avr:uno")
