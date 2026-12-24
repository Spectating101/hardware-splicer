"""hs-tools: every integrated outside tool has a pinned recipe (or is bundled or set up by hand), installs land where
HS looks, and the servers find them through tools.env without a hand-written launcher."""
from __future__ import annotations

import hashlib
import json
import shutil
import subprocess

import pytest

from hardware_splicer import external_tools
from hardware_splicer import outside_tools_setup as ots


def test_every_integrated_tool_has_a_recipe_or_a_reason():
    integrated = {t["name"] for t in external_tools.registry()["tools"] if t.get("status") == "integrated"}
    covered = set(ots.BY_NAME) | ots.BUNDLED | set(ots.MANUAL)
    assert integrated - covered == set(), f"give these a recipe in outside_tools_setup, or declare them: {integrated - covered}"
    assert set(ots.BY_NAME) - integrated == set(), "a recipe for a tool the registry does not list as integrated"


def test_every_recipe_is_pinned():
    for recipe in ots.RECIPES:
        for step in recipe.steps:
            if step[0] == "git":
                assert len(step[2]) == 40, (recipe.name, "git steps pin a full commit")
            if step[0] in ("download", "untar_url", "unzip_url"):
                assert step[3] and len(step[3]) == 64, (recipe.name, "downloads pin a sha256")
        assert recipe.env and all(k.startswith("HARDWARE_SPLICER_") for k in recipe.env), recipe.name


def test_env_file_round_trip_and_set_variables_win(tmp_path, monkeypatch):
    ots.write_env_file(tmp_path, {"HARDWARE_SPLICER_KICAD_HAPPY_ROOT": "/opt/kh", "HARDWARE_SPLICER_PRISM_BIN": "/opt/p"})
    assert ots.read_env_file(tmp_path)["HARDWARE_SPLICER_KICAD_HAPPY_ROOT"] == "/opt/kh"
    monkeypatch.setenv("HARDWARE_SPLICER_PRISM_BIN", "/mine")
    for name in ("HARDWARE_SPLICER_KICAD_HAPPY_ROOT", "HARDWARE_SPLICER_TOOLS_DIR"):
        # load_tools_env writes os.environ itself: set then delete, so monkeypatch remembers to undo it for later tests
        monkeypatch.setenv(name, "placeholder")
        monkeypatch.delenv(name)
    applied = ots.load_tools_env(tmp_path)
    assert applied["HARDWARE_SPLICER_KICAD_HAPPY_ROOT"] == "/opt/kh"
    assert "HARDWARE_SPLICER_PRISM_BIN" not in applied
    import os
    assert os.environ["HARDWARE_SPLICER_PRISM_BIN"] == "/mine"


def test_status_sorts_tools_and_says_why_one_is_missing(tmp_path, monkeypatch):
    for key in [k for r in ots.RECIPES for k in r.env]:
        monkeypatch.delenv(key, raising=False)
    report = ots.status(tmp_path)
    states = {row["name"]: row for row in report["tools"]}
    assert states["NanoBench"]["state"] == "bundled"
    assert states["Backplane"]["state"] == "manual"
    assert states["kicad-happy"]["state"] == "missing"
    assert states["kicad-happy"]["env"]["HARDWARE_SPLICER_KICAD_HAPPY_ROOT"] == str(tmp_path / "kicad-happy")


def test_a_download_is_kept_only_when_its_checksum_matches(tmp_path):
    src = tmp_path / "tool.jar"
    src.write_bytes(b"router")
    good = hashlib.sha256(b"router").hexdigest()
    ots._download(src.as_uri(), tmp_path / "out" / "tool.jar", good)
    assert (tmp_path / "out" / "tool.jar").read_bytes() == b"router"
    with pytest.raises((ValueError, RuntimeError)):
        ots._download(src.as_uri(), tmp_path / "bad" / "tool.jar", "0" * 64)
    assert not (tmp_path / "bad" / "tool.jar").exists()


@pytest.mark.skipif(shutil.which("git") is None, reason="needs git")
def test_a_git_step_checks_out_the_pinned_commit(tmp_path):
    origin = tmp_path / "origin"
    origin.mkdir()
    run = lambda *a: subprocess.run(["git", "-C", str(origin), *a], check=True, capture_output=True, text=True)  # noqa: E731
    run("init", "-q")
    run("-c", "user.email=t@t", "-c", "user.name=t", "commit", "-q", "--allow-empty", "-m", "one")
    first = run("rev-parse", "HEAD").stdout.strip()
    run("-c", "user.email=t@t", "-c", "user.name=t", "commit", "-q", "--allow-empty", "-m", "two")
    ots._step(("git", str(origin), first, "tool"), tmp_path / "tools")
    head = subprocess.run(["git", "-C", str(tmp_path / "tools" / "tool"), "rev-parse", "HEAD"], capture_output=True,
                          text=True).stdout.strip()
    assert head == first


def test_install_refuses_an_unknown_tool(tmp_path):
    with pytest.raises(ValueError, match="no recipe"):
        ots.install(["NotATool"], tmp_path, say=lambda _: None)


def test_dry_run_names_the_target_folder_and_unknown_names_are_refused(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("HARDWARE_SPLICER_TOOLS_DIR", str(tmp_path))
    assert ots.main(["install", "kicad-happy", "--dry-run"]) == 0
    shown = json.loads(capsys.readouterr().out)
    assert shown["tools_dir"] == str(tmp_path)
    assert shown["plan"][0]["name"] == "kicad-happy"
    with pytest.raises(SystemExit):
        ots.main(["install", "Copper", "--dry-run"])
    assert not any(tmp_path.iterdir())


def test_cargo_runs_with_the_real_homes_rust_toolchain_not_an_agent_sessions(tmp_path, monkeypatch):
    from hardware_splicer import env_local

    (tmp_path / ".rustup").mkdir()
    (tmp_path / ".cargo").mkdir()
    monkeypatch.setattr(env_local, "user_home", lambda: tmp_path)
    monkeypatch.setenv("HOME", str(tmp_path / "agent-home"))
    monkeypatch.delenv("RUSTUP_HOME", raising=False)
    monkeypatch.setenv("CARGO_HOME", "/mine")
    env = ots._rust_env()
    assert env["RUSTUP_HOME"] == str(tmp_path / ".rustup")
    assert env["CARGO_HOME"] == "/mine"  # a variable the caller set wins


def test_loading_a_tools_env_in_a_test_does_not_leak_into_later_tests():
    import os

    assert os.environ.get("HARDWARE_SPLICER_KICAD_HAPPY_ROOT") != "/opt/kh"
    assert "pytest-of-" not in os.environ.get("HARDWARE_SPLICER_TOOLS_DIR", "")


def test_solidcraft_and_simavr_recipes_plan_expected_env_vars(tmp_path):
    sc = ots.BY_NAME["SolidCraft"].values(tmp_path)
    assert sc == {
        "HARDWARE_SPLICER_SOLIDCRAFT_ROOT": str(tmp_path / "solidcraft"),
        "HARDWARE_SPLICER_SOLIDCRAFT_CLI": str(tmp_path / "solidcraft/cli/solidcraft-cli"),
    }
    sa = ots.BY_NAME["simavr"].values(tmp_path)
    assert sa == {"HARDWARE_SPLICER_SIMAVR_HARNESS": str(tmp_path / "simavr/step_harness")}
    planned = {row["name"]: row for row in ots.plan(["SolidCraft", "simavr"])}
    assert planned["SolidCraft"]["steps"] == ["untar_url", "unzip_url"]
    assert planned["simavr"]["steps"] == ["git", "simavr_build"]


def test_unzip_url_flattens_top_dir_and_refuses_traversal(tmp_path):
    import zipfile

    good_zip = tmp_path / "good.zip"
    with zipfile.ZipFile(good_zip, "w") as zf:
        zf.writestr("solidcraft-web-0.67.1/index.html", "ok")
        zf.writestr("solidcraft-web-0.67.1/NOTICE", "notice")
    good_sha = hashlib.sha256(good_zip.read_bytes()).hexdigest()
    ots._step(("unzip_url", good_zip.as_uri(), "solidcraft/web", good_sha), tmp_path / "tools")
    assert (tmp_path / "tools/solidcraft/web/index.html").read_text(encoding="utf-8") == "ok"
    assert (tmp_path / "tools/solidcraft/web/NOTICE").read_text(encoding="utf-8") == "notice"

    bad_zip = tmp_path / "bad.zip"
    with zipfile.ZipFile(bad_zip, "w") as zf:
        zf.writestr("../escape.txt", "nope")
    bad_sha = hashlib.sha256(bad_zip.read_bytes()).hexdigest()
    with pytest.raises(ValueError, match="unsafe zip member"):
        ots._step(("unzip_url", bad_zip.as_uri(), "bad/web", bad_sha), tmp_path / "tools")
    assert not (tmp_path / "tools/bad/escape.txt").exists()
    assert not (tmp_path / "tools/bad/web").exists()

    nested_zip = tmp_path / "nested.zip"
    with zipfile.ZipFile(nested_zip, "w") as zf:
        zf.writestr("solidcraft-web-0.67.1/../../escape.txt", "nope")
    nested_sha = hashlib.sha256(nested_zip.read_bytes()).hexdigest()
    with pytest.raises(ValueError, match="unsafe zip member"):
        ots._step(("unzip_url", nested_zip.as_uri(), "nested/web", nested_sha), tmp_path / "tools")
    assert not (tmp_path / "tools/nested/web").exists()

    abs_zip = tmp_path / "abs.zip"
    with zipfile.ZipFile(abs_zip, "w") as zf:
        zf.writestr("/tmp/escape.txt", "nope")
    abs_sha = hashlib.sha256(abs_zip.read_bytes()).hexdigest()
    with pytest.raises(ValueError, match="unsafe zip member"):
        ots._step(("unzip_url", abs_zip.as_uri(), "abs/web", abs_sha), tmp_path / "tools")

    sym_zip = tmp_path / "sym.zip"
    with zipfile.ZipFile(sym_zip, "w") as zf:
        zi = zipfile.ZipInfo("solidcraft-web-0.67.1/link")
        zi.external_attr = 0o120777 << 16
        zf.writestr(zi, "/etc/passwd")
    sym_sha = hashlib.sha256(sym_zip.read_bytes()).hexdigest()
    with pytest.raises(ValueError, match="refusing symlink"):
        ots._step(("unzip_url", sym_zip.as_uri(), "sym/web", sym_sha), tmp_path / "tools")


def test_simavr_build_passes_tools_dir_and_checks_script_exists(tmp_path, monkeypatch):
    seen = {}

    def fake_run(cmd, cwd=None, timeout=1800, env=None):
        seen["cmd"] = cmd
        seen["cwd"] = cwd
        seen["tools_dir"] = env.get("HARDWARE_SPLICER_TOOLS_DIR")

    monkeypatch.setattr(ots, "_run", fake_run)
    ots._step(("simavr_build", "third_party/simavr_step_harness/build.sh"), tmp_path)
    assert seen["cmd"][0] == "sh" and seen["cmd"][1].endswith("third_party/simavr_step_harness/build.sh")
    assert seen["tools_dir"] == str(tmp_path)

    with pytest.raises(RuntimeError, match="not found"):
        ots._step(("simavr_build", "third_party/does_not_exist/build.sh"), tmp_path)


def test_a_board_core_is_installed_into_hs_own_folder_with_only_what_it_needs(tmp_path, monkeypatch):
    home = tmp_path / "arduino-cli"
    (home / "staging/packages").mkdir(parents=True)
    tool = lambda n: {"packager": "esp32", "name": n, "version": "1"}  # noqa: E731
    whole = {"packages": [{"name": "esp32", "platforms": [{"architecture": "esp32", "version": v, "toolsDependencies": [tool("gcc"), tool("gdb")]} for v in ("3.3.13", "4.0.0")],
                           "tools": [{"name": n, "version": "1", "systems": [{"checksum": "SHA-256:" + n}]} for n in ("gcc", "gdb")]}]}
    ran = []
    monkeypatch.setattr(ots, "_run", lambda cmd, **_: ran.append(cmd[3:]))
    monkeypatch.setattr(ots, "_download", lambda url, dest, sha: dest.write_text(json.dumps(whole)))
    ots._step(("arduino_core", "esp32:esp32@3.3.13", "https://example.org/index.json", ("gcc",)), tmp_path)
    slim = home / "package_hs_esp32_index.json"
    assert ran == [["config", "add", "board_manager.additional_urls", slim.as_uri()], ["core", "update-index"], ["core", "install", "esp32:esp32@3.3.13"]]
    (package,) = json.loads(slim.read_text())["packages"]
    assert [p["version"] for p in package["platforms"]] == ["3.3.13"] and [(t["name"], t["systems"][0]["checksum"]) for t in package["tools"]] == [("gcc", "SHA-256:gcc")]
    assert str(home / "data") in (home / "arduino-cli.yaml").read_text() and not (home / "staging/packages").exists()
    # a core that is there without one of them is made anew: arduino-cli does not complete one
    (home / "data/packages/esp32/hardware/esp32/3.3.13").mkdir(parents=True)
    (home / "data/packages/esp32/hardware/esp32/3.3.13/platform.txt").write_text("")
    ran.clear()
    ots._step(("arduino_core", "esp32:esp32@3.3.13", "https://example.org/index.json", ("gcc", "gdb")), tmp_path)
    assert [c[:3] for c in ran if c[0] == "core"] == [["core", "update-index"], ["core", "uninstall", "esp32:esp32"], ["core", "install", "esp32:esp32@3.3.13"]]
    # a download that breaks off is tried again, any other failure is told
    fails = ["Error during install: Download failed: context canceled"]

    def broken(cmd, **_):
        ran.append(cmd[3:])
        if "install" in cmd and fails:
            raise RuntimeError(fails.pop())
    ran.clear()
    monkeypatch.setattr(ots, "_run", broken)
    ots._step(("arduino_core", "esp32:esp32@3.3.13", "https://example.org/index.json", ("gcc",)), tmp_path)
    assert sum("install" in c for c in ran) == 2
    fails.append("no space left on device")
    with pytest.raises(RuntimeError, match="no space"):
        ots._step(("arduino_core", "esp32:esp32@3.3.13", "https://example.org/index.json", ("gcc",)), tmp_path)
    with pytest.raises(ValueError, match="no longer names ld"):
        ots._step(("arduino_core", "esp32:esp32@3.3.13", "https://example.org/index.json", ("ld",)), tmp_path)


def test_a_big_tool_is_not_put_on_a_disk_it_would_fill(tmp_path, monkeypatch):
    monkeypatch.setattr(ots.shutil, "disk_usage", lambda _: type("Disk", (), {"free": 7_000 * 10**6})())
    monkeypatch.setattr(ots, "_step", lambda *a: pytest.fail("nothing may be fetched"))
    monkeypatch.setattr(ots, "status", lambda root: {"tools": []})
    got = ots.install(["arduino-esp32-c3"], tmp_path / "tools", say=lambda _: None)["results"]["arduino-esp32-c3"]
    assert not got["ok"] and "7000 MB are free" in got["why"] and "2100 MB" in got["why"]
