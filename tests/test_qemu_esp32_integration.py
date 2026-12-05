"""ESP32-C3 emulation: classification and plumbing are tested without QEMU; one test boots the real emulator when it is installed."""
from __future__ import annotations

from pathlib import Path

import pytest

from hardware_splicer import engineering_toolbelt as tb
from hardware_splicer.integrations import qemu_esp32 as q

ROOT = Path(__file__).resolve().parents[1]
FIRMWARE = ROOT / "projects/hs-rover-salvage-a/firmware"


def test_classify_separates_float_digits_and_key_order_from_real_differences():
    assert q.classify("0|('a', 1)", "0|('a', 1)") == "identical"
    assert q.classify("2|('max_duty', 5.0, '0.96')", "2|('max_duty', 5.0, '0.960000064')") == "float_or_order_only"
    assert q.classify("4|('max_duty', 6.4, '0.7499999999999999')", "4|('max_duty', 6.4, '0.75')") == "float_or_order_only"
    assert q.classify('s|{"left": 0.0, "right": 0.0}', 's|{"right": 0.0, "left": 0.0}') == "float_or_order_only"
    assert q.classify("1|(13855, 0)", "1|(0, 13855)") == "float_or_order_only", "a swap of whole numbers reads as order: the lines are listed for a person"
    assert q.classify("1|(13855, 0)", "1|(13856, 0)") == "differs"
    assert q.classify("9|(200, 'ok')", "9|(503, 'ok')") == "differs"


def test_only_marked_lines_are_results():
    text = "ets Jul\r\n=== print('@@HS|0|1')\r\n@@HS|0|1\r\n@@HS|END\r\n"
    assert q._marked(text) == ["0|1", "END"]


def test_the_host_run_needs_the_end_line(tmp_path):
    (tmp_path / "m.py").write_text("def f(x):\n    return x * 2\n", encoding="utf-8")
    ok = q.run_on_host([tmp_path / "m.py"], "import m\nprint('@@HS|0|%r' % m.f(21))\nprint('@@HS|END')\n", tmp_path)
    assert ok == ["0|42"]
    with pytest.raises(q.Esp32QemuError):
        q.run_on_host([tmp_path / "m.py"], "import m\nprint('@@HS|0|1')\n", tmp_path)


def test_compare_lines_the_outputs_up_and_counts_each_kind(tmp_path, monkeypatch):
    (tmp_path / "m.py").write_text("x = 1\n", encoding="utf-8")
    monkeypatch.setattr(q, "run_on_host", lambda mods, script, work, timeout_s=60: ["0|a", "1|0.5714285714285714", "2|(200, 'ok')"])
    monkeypatch.setattr(q, "run_on_c3", lambda mods, script, work, timeout_s=120: {"micropython": "MicroPython v1.29.0", "boot_seconds": 0.3, "seconds": 2.0,
                                                                                    "lines": ["0|a", "1|0.5714286", "2|(500, 'ok')"]})
    res = q.compare([tmp_path / "m.py"], "print('@@HS|END')", work_dir=tmp_path / "w")
    assert (res["identical"], res["float_or_order_only"], res["differs"]) == (1, 1, 1)
    assert [r["line"] for r in res["differing"]] == [1, 2] and res["approved"] is False


def test_a_difference_on_the_board_is_a_problem_in_the_toolbelt(tmp_path, monkeypatch):
    monkeypatch.setattr(q, "compare", lambda mods, script, **kw: {"micropython": "MicroPython v1.29.0", "seconds": 2.0, "lines": 3, "identical": 2,
                                                                  "float_or_order_only": 0, "differs": 1,
                                                                  "differing": [{"line": 2, "host": "2|200", "target": "2|500", "kind": "differs"}]})
    env = tb.call("hs_firmware_c3_check", {"modules": [str(FIRMWARE / "rover_logic.py")], "script": str(FIRMWARE / "c3_vector.py")})
    assert not env["ok"] and "line 2 differs" in env["problems"][0]


def test_missing_qemu_is_said(tmp_path, monkeypatch):
    monkeypatch.setenv(q.QEMU_ENV, str(tmp_path / "missing"))
    env = tb.call("hs_firmware_c3_check", {"modules": [str(FIRMWARE / "rover_logic.py")], "script": str(FIRMWARE / "c3_vector.py")})
    assert not env["ok"] and "hs-tools install qemu-esp32" in env["problems"][0]


def test_the_recipe_pins_qemu_and_the_image():
    from hardware_splicer import outside_tools_setup as ots

    recipe = ots.BY_NAME["qemu-esp32"]
    assert {q.QEMU_ENV, q.IMAGE_ENV} == set(recipe.env)
    assert [s[0] for s in recipe.steps] == ["untar_url", "download"] and all(len(s[3]) == 64 for s in recipe.steps)


@pytest.mark.skipif(q.qemu_binary() is None or q.micropython_image() is None, reason="needs hs-tools install qemu-esp32")
def test_the_rover_logic_gives_the_same_decisions_on_the_emulated_board(tmp_path):
    res = q.compare([FIRMWARE / "rover_logic.py"], FIRMWARE / "c3_vector.py", work_dir=tmp_path)
    assert res["micropython"].startswith("MicroPython v1.29")
    assert res["lines"] == res["target_lines"] == 43
    assert res["differs"] == 0, res["differing"]
    assert res["float_or_order_only"] > 0, "the board's 32-bit floats and unordered dictionaries show"


def test_the_toolbelt_refuses_files_outside_the_repository(tmp_path):
    from hardware_splicer import engineering_toolbelt as tb

    outside = tmp_path / "m.py"
    outside.write_text("print('@@HS|END')", encoding="utf-8")
    refused = tb._firmware_c3_check({"modules": [str(outside)], "script": str(outside)}, None)
    assert refused["ok"] is False and "outside" in refused["summary"]
