"""A model as an outlined drawing: what is in front hides what is behind, every body has its line, and a small picture gets finer ones."""
import pytest

np = pytest.importorskip("numpy")

from hardware_splicer import builds, line_drawing as ld, photo_match as pm

from test_photo_match import box, glb

RED, BLUE = (0.8, 0.02, 0.02), (0.02, 0.05, 0.7)


def test_the_nearest_triangle_is_seen_whatever_the_order_and_size():
    big = np.array([[[0, 0, 5], [100, 0, 5], [0, 100, 5]]], float)
    small = np.array([[[10, 10, 3], [14, 10, 3], [10, 14, 3]]], float)
    for order in ([big, small], [small, big]):
        seen, deep = ld.buffers(np.concatenate(order), 100, 100)
        assert seen[11, 11] == (1 if order[0] is big else 0) and seen[40, 40] == (0 if order[0] is big else 1) and seen[90, 90] == -1
        assert deep[11, 11] == pytest.approx(1 / 3) and deep[90, 90] == 0


def test_a_drawing_has_fills_in_the_bodies_colours_and_dark_lines_round_them():
    a = ld.draw({"box": [box((40, 40, 40), (0, 0, 0), RED)], "lid": [box((40, 40, 6), (0, 0, 40), BLUE)]}, (400, 300))
    assert a.shape == (300, 400, 3) and tuple(a[2, 2]) == ld.PAPER
    ink = a.max(-1) < 70
    assert 0.005 < ink.mean() < 0.06
    red, blue = (a[..., 0].astype(int) - a[..., 2] > 50), (a[..., 2].astype(int) - a[..., 0] > 30)
    assert red.sum() > 5000 and blue.sum() > 3000 and np.argwhere(blue)[:, 0].mean() < np.argwhere(red)[:, 0].mean()


def test_what_runs_over_a_body_has_a_line_though_it_has_the_same_colour():
    flat, stepped = [box((60, 60, 4), (0, 0, 0), BLUE)], [box((60, 60, 4), (0, 0, 0), BLUE), box((20, 20, 8), (20, 20, 4), BLUE)]
    ink = [(ld.draw({"board": b}, (400, 300)).max(-1) < 110)[100:200, 150:250].sum() for b in (flat, stepped)]
    assert ink[0] == 0 and ink[1] > 50


def test_lines_that_stand_close_do_not_run_into_a_black_patch():
    slats = {f"slat {i}": [box((0.6, 30, 30), (i * 1.2, 0, 0), (0.9, 0.9, 0.9))] for i in range(60)}
    a = ld.draw(slats, (300, 200))
    middle = a[80:120, 130:170].mean()
    assert middle > 75, middle


@pytest.fixture
def job(tmp_path, monkeypatch):
    at = tmp_path / "job/design/cad/assembly.step"
    at.parent.mkdir(parents=True)
    at.write_text("ISO-10303-21;")
    monkeypatch.setattr(builds, "file_path", lambda job, rel: at)
    monkeypatch.setattr(builds, "model_glb", lambda job, rel: glb(tmp_path / "m.glb", [("Box/box/plastic", box((40, 40, 40), (0, 0, 0), RED))]))
    return tmp_path / "job"


def test_a_card_gets_its_drawing_once_and_a_model_hs_cannot_read_says_so(job, tmp_path, monkeypatch):
    out = builds.outlined(job, "design/cad/assembly.step")
    assert out.name.endswith(builds.OUTLINED) and out.read_bytes()[:4] == b"\x89PNG"
    monkeypatch.setattr(builds, "model_glb", lambda *a: pytest.fail("drawn twice"))
    assert builds.outlined(job, "design/cad/assembly.step") == out
    out.unlink()
    (tmp_path / "bad.glb").write_bytes(b"not a model at all")
    monkeypatch.setattr(builds, "model_glb", lambda *a: tmp_path / "bad.glb")
    with pytest.raises(builds.BuildError, match="cannot draw"):
        builds.outlined(job, "design/cad/assembly.step")


def test_colours_of_packed_files_are_read(tmp_path):
    a = pm.bodies(glb(tmp_path / "m.glb", [("Box/box/plastic", box((40, 40, 40), (0, 0, 0), RED))]))
    assert np.allclose(a["box"][0][1], RED)
