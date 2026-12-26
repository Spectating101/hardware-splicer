"""A shape out of one photograph: it leaves this machine only when the person says so, waits its turn, and shows which side of it is a guess. No graphics card and no web."""
from __future__ import annotations

import io
import json
import struct
import sys
import time

import numpy as np
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from PIL import Image, ImageDraw

from hardware_splicer import photo_match as pm, photo_shape, photo_skin, photo_store as store
from hardware_splicer.photo_api import create_repair_router

FAKE = '''#!%s
import json, sys, pathlib
here = pathlib.Path(%r)
(here / "asked").open("a").write(json.dumps(sys.argv[1:]) + "\\n")
if sys.argv[1] == "run" and (here / "full").exists():
    (here / "full").unlink(); print(json.dumps({"ok": False, "error": "2 jobs are already going; wait for one or cancel it"})); sys.exit(1)
if sys.argv[1] == "run": print(json.dumps({"ok": True, "id": "job12345"}))
elif sys.argv[1] == "show": print((here / "show.json").read_text())
else: print(json.dumps({"ok": True}))
'''


def _box(w=1.0, h=0.5, d=0.3):
    """A box of twelve faces cut fine, wound outward, with a crumb beside it."""
    c = np.array([[x, y, z] for x in (-w / 2, w / 2) for y in (-h / 2, h / 2) for z in (-d / 2, d / 2)])
    f = np.array([[0, 1, 3], [0, 3, 2], [4, 6, 7], [4, 7, 5], [0, 4, 5], [0, 5, 1], [2, 3, 7], [2, 7, 6], [0, 2, 6], [0, 6, 4], [1, 5, 7], [1, 7, 3]])
    t = c[f]
    for _ in range(5):
        a, b, e = t[:, 0], t[:, 1], t[:, 2]
        t = np.concatenate([np.stack(x, 1) for x in ((a, (a + b) / 2, (a + e) / 2), ((a + b) / 2, b, (b + e) / 2), ((a + e) / 2, (b + e) / 2, e), ((a + b) / 2, (b + e) / 2, (a + e) / 2))])
    return t


@pytest.fixture
def card(tmp_path, monkeypatch):
    """A stand-in for the graphics card: the photograph is of a box seen from the front, half red, half blue."""
    monkeypatch.setenv("HARDWARE_SPLICER_STATE_DIR", str(tmp_path / "state"))
    program = tmp_path / "card"
    program.write_text(FAKE % (sys.executable, str(tmp_path)))
    program.chmod(0o755)
    monkeypatch.setenv("HARDWARE_SPLICER_SHAPE_JOB", str(program))
    monkeypatch.setattr(photo_shape, "POLL_S", 0.01)
    points, faces = photo_skin.whole(np.concatenate([_box(), _box()[:4] * 0.02 + 2]))
    (tmp_path / "shape.glb").write_bytes(photo_skin.glb(points, faces, None))
    mask = Image.new("L", (400, 300), 0)
    ImageDraw.Draw(mask).rectangle((50, 75, 349, 224), fill=255)
    mask.save(tmp_path / "mask.png")
    show = {"state": "succeeded", "log_tail": "HS: makes the shape\nHS: is done\n", "outputs": [str(tmp_path / "shape.glb"), str(tmp_path / "mask.png")], "units_used": 0.17}
    (tmp_path / "show.json").write_text(json.dumps(show))
    return tmp_path


def _photo():
    im, out = Image.new("RGB", (400, 300), "white"), io.BytesIO()
    ImageDraw.Draw(im).rectangle((50, 75, 199, 224), fill=(200, 30, 30))
    ImageDraw.Draw(im).rectangle((200, 75, 349, 224), fill=(30, 30, 200))
    im.save(out, "JPEG", quality=95)
    return out.getvalue()


@pytest.fixture
def thing(card):
    app = FastAPI()
    app.include_router(create_repair_router())
    web = TestClient(app, client=("127.0.0.1", 5000), base_url="http://127.0.0.1:8799")
    at = "/v1/repairs/" + web.post("/v1/repairs", json={"want": "understand", "name": "A box", "agent": ""}).json()["id"]
    web.post(f"{at}/pictures", content=_photo())
    yield web, at
    for _ in range(200):
        if not store._GOING:
            break
        time.sleep(0.05)


def _done(web, at):
    for _ in range(4800):
        got = web.get(at).json()
        if not got["going"]:
            return got
        time.sleep(0.05)
    raise AssertionError("it never ended")


def _asked(card):
    return [json.loads(line) for line in (card / "asked").read_text().splitlines()] if (card / "asked").exists() else []


def test_no_photograph_leaves_before_the_person_says_it_may(thing, card):
    web, at = thing
    assert web.post(f"{at}/shape", json={"picture": 1}).status_code == 403
    assert web.post(f"{at}/shape", json={"picture": 7, "may": True}).status_code == 422
    assert _asked(card) == [] and web.get(f"{at}/shape").status_code == 404


def test_a_shape_waits_its_turn_and_tells_what_is_seen_from_what_is_guessed(thing, card):
    web, at = thing
    (card / "full").touch()
    assert web.post(f"{at}/shape", json={"picture": 1, "may": True}).json()["work"]["who"] == "HS"
    got = _done(web, at)
    assert got["work"]["failed"] is None, got["work"]
    assert [a[0] for a in _asked(card)].count("run") == 2
    shape = got["shape"]
    assert shape["picture"] == 1 and shape["longest_mm"] is None and shape["units"] == 0.17
    assert 0.15 < shape["seen"] < 0.45  # the front of the box, and no more
    assert shape["sides"] == pytest.approx([1, 0.5, 0.3], abs=0.03)  # the crumb beside it is gone
    (card / "got.glb").write_bytes(web.get(f"{at}/shape").content)
    parts, prints = pm.bodies(card / "got.glb"), {}
    assert set(parts) == {photo_skin.SHOWN, photo_skin.GUESSED}
    front = parts[photo_skin.SHOWN][0][0]
    assert front[..., 2].min() > 0.1  # what is in colour faces the camera


def test_one_measured_length_gives_the_thing_its_size_and_a_photograph_taken_away_takes_the_shape_along(thing, card):
    web, at = thing
    web.post(f"{at}/shape", json={"picture": 1, "may": True})
    _done(web, at)
    assert web.post(f"{at}/shape/size", json={"longest_mm": 0}).status_code == 422
    assert web.post(f"{at}/shape/size", json={"longest_mm": 152}).json()["shape"]["longest_mm"] == 152
    data = web.get(f"{at}/shape").content
    doc = json.loads(data[20:20 + struct.unpack_from("<I", data, 12)[0]])
    assert doc["nodes"][0]["scale"] == [0.152] * 3 and struct.unpack_from("<I", data, 8)[0] == len(data)
    assert web.delete(f"{at}/pictures/1").json()["shape"] is None
    assert web.get(f"{at}/shape").status_code == 404


def test_what_went_wrong_on_the_card_is_said_plainly_and_a_stop_gives_the_card_back(thing, card):
    web, at = thing
    (card / "show.json").write_text(json.dumps({"state": "failed", "log_tail": "HS: cuts the thing out\nHS-NO: no single thing stands out in this photograph\n"}))
    web.post(f"{at}/shape", json={"picture": 1, "may": True})
    assert "no single thing stands out" in _done(web, at)["work"]["failed"]
    (card / "show.json").write_text(json.dumps({"state": "error", "error": "ColabFault: colab new failed: [colab] Allocation refused (precondition failed). Run `colab stop`"}))
    web.post(f"{at}/shape", json={"picture": 1, "may": True})
    assert _done(web, at)["work"]["failed"].startswith("Google has no graphics card free")
    (card / "show.json").write_text(json.dumps({"state": "running", "log_tail": "HS: makes the shape\n"}))
    web.post(f"{at}/shape", json={"picture": 1, "may": True})
    for _ in range(200):
        if web.get(at).json()["work"]["does"] == "makes the shape":
            break
        time.sleep(0.02)
    web.post(f"{at}/stop")
    assert _done(web, at)["work"]["failed"] == "You stopped it."
    assert _asked(card)[-1] == ["cancel", "job12345"]


def test_a_shape_that_is_not_what_the_photograph_shows_is_all_a_guess(card):
    mask = Image.new("L", (400, 300), 0)
    ImageDraw.Draw(mask).polygon([(200, 10), (210, 290), (190, 290)], fill=255)  # a needle, and the shape is a box
    mask.save(card / "mask.png")
    (card / "photo.jpg").write_bytes(_photo())
    data, seen = photo_skin.dressed(card / "shape.glb", card / "photo.jpg", card / "mask.png")
    assert seen["seen"] == 0.0 and seen["outline"] is None and photo_skin.SHOWN.encode() not in data
