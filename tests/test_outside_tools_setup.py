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
            if step[0] in ("download", "untar_url"):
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
