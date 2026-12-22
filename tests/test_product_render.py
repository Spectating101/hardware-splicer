"""The studio picture of a finished design: how Blender is asked for it, and what happens where there is no Blender."""
from pathlib import Path

import pytest

from hardware_splicer import builds, product_render


@pytest.fixture
def no_blender(tmp_path, monkeypatch):
    monkeypatch.delenv("HARDWARE_SPLICER_BLENDER", raising=False)
    monkeypatch.setenv("HARDWARE_SPLICER_TOOLS_DIR", str(tmp_path / "none"))


def _fake(tmp_path, monkeypatch, body: str) -> Path:
    exe = tmp_path / "blender"
    exe.write_text("#!/bin/sh\n" + body)
    exe.chmod(0o755)
    monkeypatch.setenv("HARDWARE_SPLICER_BLENDER", str(exe))
    return exe


def test_without_blender_there_is_no_picture_and_the_caller_is_told_so(tmp_path, no_blender):
    assert product_render.blender() is None
    with pytest.raises(FileNotFoundError):
        product_render.render(tmp_path / "a.glb", tmp_path / "a.png")
    (tmp_path / "design").mkdir()
    (tmp_path / "design/assembly.step").write_text("ISO-10303-21;")
    with pytest.raises(FileNotFoundError):  # asked for before the model is converted, which needs tools of its own
        builds.picture_png(tmp_path, "design/assembly.step")


def test_blender_gets_the_model_the_size_and_the_samples_and_the_script_is_cleaned_up(tmp_path, monkeypatch):
    # after "--": model, picture, width, height, samples
    _fake(tmp_path, monkeypatch, 'while [ "$1" != "--" ]; do shift; done; echo "$2 $4 $5 $6" > "$3"\n')
    product_render.render(tmp_path / "a.glb", tmp_path / "a.png", (800, 600), 12)
    assert (tmp_path / "a.png").read_text().split() == [str(tmp_path / "a.glb"), "800", "600", "12"]
    assert not list(tmp_path.glob("*.scene.py"))


@pytest.mark.parametrize("body", ["echo 'no GPU' >&2; exit 3\n", "echo 'no GPU'\n"])
def test_a_picture_that_did_not_come_out_says_what_blender_said(tmp_path, monkeypatch, body):
    _fake(tmp_path, monkeypatch, body)
    with pytest.raises(RuntimeError, match="no GPU"):
        product_render.render(tmp_path / "a.glb", tmp_path / "a.png")
    assert not list(tmp_path.glob("*.scene.py"))
