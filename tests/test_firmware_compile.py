import subprocess
from pathlib import Path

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


def _pretend(monkeypatch, said):
    monkeypatch.setattr(fc, "cli_path", lambda: Path("/nonexistent/arduino-cli"))
    monkeypatch.setattr(fc.subprocess, "run", lambda *a, **k: subprocess.CompletedProcess(a, 1, "", said))


def test_a_missing_core_is_said_as_such_with_how_to_get_it(tmp_path, monkeypatch):
    _pretend(monkeypatch, "Error during build: Platform 'esp32:esp32' not found: platform not installed\nTry running `arduino-cli core install esp32:esp32`\n")
    res = fc.compile_sketch(_sketch(tmp_path, "blink", "void setup(){}\nvoid loop(){}\n"), "esp32:esp32:esp32")
    assert not res["ok"] and res["cannot_compile_here"]
    assert "cannot be compiled here: ESP32 core missing" in res["problems"][0] and "hs-tools install arduino-esp32" in res["problems"][0] and "GB" in res["problems"][0]
    _pretend(monkeypatch, "Error during build: Platform 'arduino:samd' not found: platform not installed\n")
    assert "arduino-cli core install arduino:samd" in fc.compile_sketch(_sketch(tmp_path, "zero", "void setup(){}\nvoid loop(){}\n"), "arduino:samd:mkrzero")["problems"][0]


@pytest.mark.parametrize("fqbn,says", [("esp32:esp32:esp32c3", "arduino-esp32-c3"), ("esp32:esp32:XIAO_ESP32C3", "arduino-esp32-c3"), ("esp32:esp32:esp32c6", "no libraries for the ESP32-C6"), ("esp32:esp32:esp32", "")])
def test_a_core_without_the_boards_chip_says_so(tmp_path, monkeypatch, fqbn, says):
    monkeypatch.setattr(fc, "cli_path", lambda: tmp_path / "arduino-cli/arduino-cli")
    (tmp_path / "arduino-cli/data/packages/esp32/tools/esp32-libs").mkdir(parents=True)
    monkeypatch.setattr(fc.subprocess, "run", lambda *a, **k: subprocess.CompletedProcess(a, 1, "", "fork/exec riscv32-esp-elf-g++: no such file or directory\n"))
    res = fc.compile_sketch(_sketch(tmp_path, "node", "void setup(){}\nvoid loop(){}\n"), fqbn)
    assert bool(res.get("cannot_compile_here")) is bool(says) and says in res["problems"][0]


def test_a_job_does_not_hold_a_missing_compiler_against_the_sketch(tmp_path, monkeypatch):
    from hardware_splicer import agent_job_checks as checks, run_cache

    monkeypatch.setenv(run_cache.ENV, str(tmp_path / "runs"))
    _pretend(monkeypatch, "Error during build: Platform 'esp32:esp32' not found: platform not installed\n")
    (tmp_path / "design").mkdir()
    _sketch(tmp_path / "design", "node", "void setup(){}\nvoid loop(){}\n")
    mj = {"controller": {"catalog_id": "esp32", "fqbn": "esp32:esp32:esp32", "sketch": "node/node.ino"}}
    got = checks._one(tmp_path, {}, mj, [], None, "firmware", False)
    assert got["found"] == [] and "not tested" in got["unsure"][0] and "ESP32 core missing" in got["unsure"][0] and got["skip"]


needs_esp32 = pytest.mark.skipif(fc.cli_path() is None or not (fc.cli_path().parent / "data/packages/esp32/hardware/esp32").is_dir(), reason="hs-tools install arduino-esp32")


@needs_esp32
def test_an_esp32_sketch_with_wifi_compiles(tmp_path):
    res = fc.compile_sketch(_sketch(tmp_path, "node", """#include <WiFi.h>
void setup() { Serial.begin(115200); WiFi.begin("net", "pass"); ledcAttach(4, 25000, 8); }
void loop() { ledcWrite(4, WiFi.status() == WL_CONNECTED ? 200 : 0); delay(500); }
"""), "esp32:esp32:esp32", timeout_s=900)
    assert res["ok"] and res["flash_bytes"] > 300_000, res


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


# ------------------------------------------------------------------ what is tested is what ships

SCAN = "void scan(){ digitalWrite(8, LOW); }\n"
RUNS = "void setup(){ pinMode(8, OUTPUT); }\nvoid loop(){ scan(); }\n"


@pytest.mark.parametrize("text,says", [
    ("// #define LEFT_HW\n" + SCAN + "void setup(){}\nvoid loop(){\n#ifdef LEFT_HW\n scan();\n#endif\n digitalRead(2); }", "`LEFT_HW` is defined only in a comment (kb.ino line 1)"),
    ("/* turn on for the real board:\n#define LEFT_HW 1 */\n#if LEFT_HW\n" + SCAN + "#else\nvoid scan(){}\n#endif\n" + RUNS, "`LEFT_HW` is defined only in a comment (kb.ino line 2)"),
    ("#if defined(REAL_KEYS) && defined(ARDUINO)\nint x;\n#endif\n" + SCAN + RUNS, "nothing in the sketch defines `REAL_KEYS`"),
    ("#ifndef REAL_KEYS\nvoid scan(){}\n#else\n" + SCAN + "#endif\n" + RUNS, "nothing in the sketch defines `REAL_KEYS`"),
    ("#define BENCH 1\n#if BENCH\nvoid scan(){}\n#else\n" + SCAN + "#endif\n" + RUNS, "`BENCH` is 1"),
    ("#define REAL_KEYS 0\n#if REAL_KEYS == 1\nint x;\n#endif\n" + SCAN + RUNS, "`REAL_KEYS` is 0"),
    ("#if 0\nint x;\n#endif\n" + SCAN + RUNS, "`0` is never so"),
    ("#ifdef REAL_PINS\n#define ROW 5\n#endif\n#ifndef ROW\n#define ROW 2\n#endif\n" + SCAN + RUNS, "`REAL_PINS`"),
    ("const bool SIM = true;\n" + SCAN + "void setup(){}\nvoid loop(){ if (SIM) digitalRead(2); else scan(); }", "`if (SIM)` is always so, and its else never runs"),
    ("static constexpr bool HARDWARE = false;\n" + SCAN + "void setup(){}\nvoid loop(){ if (HARDWARE && millis() > 5) { scan(); } }", "`if (HARDWARE && millis() > 5)` is never so"),
    ("bool simulated = true;\n" + SCAN + "void setup(){}\nvoid loop(){ if (simulated) { digitalRead(2); return; }\n scan(); }", "is always so and leaves"),
    ("#define SIM 1\n" + SCAN + "void setup(){}\nvoid loop(){ if (!SIM) scan(); }", "`if (!SIM)` is never so"),
    ("const bool SIM = true;\nint real(){ return digitalRead(3); }\nvoid setup(){}\nvoid loop(){ int v = SIM ? 0 : real(); }", "the other never runs"),
    ("const uint8_t LEFT_COLS = 0;\n" + SCAN + "void setup(){}\nvoid loop(){ for (int c = 0; c < LEFT_COLS; c++) scan(); }", "which is 0, never runs"),
    (SCAN + "void setup(){}\nvoid loop(){ digitalRead(2);\n // scan();\n}", "nothing calls `scan()`"),
    ("void scan();\n" + SCAN + "void setup(){}\nvoid loop(){ digitalRead(2); }", "nothing calls `scan()`"),  # announced is not called
    ("// Uncomment the next line before flashing the real keyboard\n" + SCAN + RUNS, "tells a person to change the firmware"),
])
def test_code_that_would_not_be_in_the_chip_is_named_with_why(tmp_path, text, says):
    found = fc.not_shipped(_sketch(tmp_path, "kb", text))
    assert any(says in f for f in found), found


@pytest.mark.parametrize("text", [
    SCAN + "void setup(){}\nvoid loop(){\n  if (millis() > 5) digitalRead(2);\n  else scan();\n}",
    "int level(){ return digitalRead(2); }\nint read(){\n  return level();\n}\nvoid setup(){}\nvoid loop(){ if (read()) digitalWrite(3, 1); }",
    "void scan();\n" + SCAN + "void setup(){}\nvoid loop(){\n  do scan();\n  while (digitalRead(2));\n}",
    "#ifndef SETTLE_MS\n#define SETTLE_MS 5\n#endif\n" + SCAN + RUNS,
    "#define SETTLE_MS 8\n#ifndef SETTLE_MS\n#define SETTLE_MS 5\n#endif\n" + SCAN + RUNS,
    "#ifdef ARDUINO_ARCH_ESP32\nint x;\n#endif\n#if defined(__AVR_ATmega32U4__) || F_CPU > 8000000\nint y;\n#else\nint z;\n#endif\n" + SCAN + RUNS,
    "#ifndef USBCON\n#error needs a board with USB\n#endif\n#if ARDUINO < 100\n#error too old\n#endif\n" + SCAN + RUNS,
    "#include <Wire.h>\nvoid scan(){\n#ifdef WIRE_HAS_TIMEOUT\n Wire.setWireTimeout(3000, true);\n#endif\n}\n" + RUNS,
    "#if __has_include(<SD.h>)\n#define HAS_SD 1\n#else\n#define HAS_SD 0\n#endif\n#if HAS_SD\nint x;\n#else\nint y;\n#endif\n" + SCAN + RUNS,
    "#define DEBOUNCE 1\n" + SCAN + "void setup(){}\nvoid loop(){ if (DEBOUNCE) scan(); }",
    "const bool ACTIVE_LOW = true;\n" + SCAN + "void setup(){}\nvoid loop(){ digitalWrite(3, ACTIVE_LOW ? LOW : HIGH); scan(); }",
    "bool armed = true;\n" + SCAN + "void setup(){}\nvoid loop(){ if (armed) scan(); else digitalRead(2); if (digitalRead(4)) armed = false; }",
    "bool ok = true;\nvoid look(bool &b){ b = digitalRead(4); }\n" + SCAN + "void setup(){}\nvoid loop(){ look(ok); if (ok) scan(); else digitalRead(2); }",
    "const int N = 4;\nint a(int N){ if (N) return 1; else return 2; }\n" + SCAN + "void setup(){}\nvoid loop(){ a(0); scan(); }",
    "ISR(TIMER1_COMPA_vect){ digitalRead(2); }\nvoid table();\nvoid (*go)() = table;\nvoid table(){ }\n" + SCAN + "void setup(){}\nvoid loop(){ go(); scan(); }",
    "/* if you comment this out, \"#if 0\" */\nconst char *s = \"#ifdef X // uncomment\";\n" + SCAN + RUNS,
    SCAN + "void setup(){}\nvoid loop(){ do { scan(); } while (0); int v = digitalRead(3) % 2 == 0 ? analogRead(A0) : analogRead(A1); while (true) scan(); }",
])
def test_guards_defaults_other_boards_and_ordinary_flags_are_left_alone(tmp_path, text):
    assert fc.not_shipped(_sketch(tmp_path, "kb", text)) == []


def test_local_headers_are_read_and_one_nothing_includes_is_named(tmp_path):
    ino = _sketch(tmp_path, "kb", '#define HALF 1\n#include "keys.h"\nvoid setup(){}\nvoid loop(){ scan(); }\n')
    (ino.parent / "keys.h").write_text("#ifndef KEYS_H\n#define KEYS_H\n#if HALF == 2\nint far;\n#endif\ninline void scan(){}\ninline void only_the_other_half_calls_this(){}\n#endif\n")
    (ino.parent / "left_matrix.h").write_text("inline void left(){}\n")
    found = fc.not_shipped(ino)
    assert len(found) == 2 and "keys.h lines 3-5" in found[0] and "`HALF` is 1" in found[0]
    assert found[1].startswith("left_matrix.h: nothing includes this file")


def test_a_paper_that_says_to_uncomment_something_is_named(tmp_path):
    ino = _sketch(tmp_path, "kb", SCAN + RUNS)
    (tmp_path / "assembly.md").write_text("1. Solder.\n2. When flashing the real matrix, uncomment `#define LEFT` in kb.ino.\n")
    found = fc.stale(ino, tmp_path)
    assert len(found) == 1 and found[0].startswith("design/assembly.md line 2") and "HS tests what the client will flash" in found[0]
