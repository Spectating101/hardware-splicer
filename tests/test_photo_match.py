"""A bought part beside its shop's photograph: the angle is found again, what cannot be cut out or does not fit is said, and what the reader saw is told as that."""
import json
import struct

import pytest

np = pytest.importorskip("numpy")
from PIL import Image

from hardware_splicer import agent_job_cli, agent_job_mcp, photo_match as pm


def box(size, at, colour):
    """Twelve triangles."""
    lo, hi = np.array(at, float), np.array(at, float) + size
    c = np.array([[x, y, z] for x in (lo[0], hi[0]) for y in (lo[1], hi[1]) for z in (lo[2], hi[2])])
    return c[np.array([(0, 1, 3), (0, 3, 2), (4, 6, 7), (4, 7, 5), (0, 4, 5), (0, 5, 1), (2, 3, 7), (2, 7, 6), (0, 2, 6), (0, 6, 4), (1, 5, 7), (1, 7, 3)])], np.array(colour, float)


BOARD = [box((43, 21, 1.6), (0, 0, 0), (0.02, 0.05, 0.4)), box((8, 8, 9), (2, 6, 1.6), (0.7, 0.7, 0.7)), box((12, 12, 6), (24, 2, 1.6), (0.02, 0.02, 0.02))]
SCREW = {"right": box((9, 4, 4), (26, 16, 1.6), (0.05, 0.2, 0.8)), "wrong": box((9, 4, 4), (0, 0, 1.6), (0.05, 0.2, 0.8))}
FROM = {"turn": np.array([0.90, -0.42, 0.08, 0.05]) / np.linalg.norm([0.90, -0.42, 0.08, 0.05]), "far": 5.0}


@pytest.fixture(scope="module")
def photo(tmp_path_factory):
    """The real part, photographed: the screw on its right edge. A second thing stands beside it on the page."""
    at = tmp_path_factory.mktemp("photo") / "shop.jpg"
    page = Image.new("RGB", (900, 500), "white")
    page.paste(Image.fromarray(pm.lit([*BOARD, SCREW["right"]], FROM, 420)), (20, 40))
    page.paste(Image.new("RGB", (200, 60), "red"), (640, 290))  # a corner piece, which no side of the part looks like
    page.paste(Image.new("RGB", (60, 200), "red"), (640, 150))
    page.save(at, quality=92)
    return at


def glb(at, named):
    """A GLB with one node for each body, as ``step_fit.write_glb`` names them."""
    blob, doc = b"", {"asset": {"version": "2.0"}, "scene": 0, "scenes": [{"nodes": []}], "nodes": [], "meshes": [], "materials": [], "accessors": [], "bufferViews": []}
    for name, (tri, colour) in named:
        i, raw = len(doc["nodes"]), tri.astype("<f4").tobytes()
        doc["bufferViews"].append({"buffer": 0, "byteOffset": len(blob), "byteLength": len(raw)})
        doc["accessors"].append({"bufferView": i, "componentType": 5126, "count": len(tri) * 3, "type": "VEC3"})
        doc["materials"].append({"pbrMetallicRoughness": {"baseColorFactor": [*map(float, colour), 1.0]}})
        doc["meshes"].append({"primitives": [{"attributes": {"POSITION": i}, "material": i}]})
        doc["nodes"].append({"name": name, "mesh": i})
        doc["scenes"][0]["nodes"].append(i)
        blob += raw
    doc["buffers"] = [{"byteLength": len(blob)}]
    head = json.dumps(doc).encode()
    head += b" " * (-len(head) % 4)
    at.write_bytes(struct.pack("<4sII", b"glTF", 2, 28 + len(head) + len(blob)) + struct.pack("<I4s", len(head), b"JSON") + head + struct.pack("<I4s", len(blob), b"BIN\0") + blob)
    return at


@pytest.fixture
def model(tmp_path):
    names = ["Box/Converter_stand-in/board", "Box/Converter_stand-in/cap", "Box/Converter_stand-in/coil", "Box/Converter_stand-in/screw"]
    return glb(tmp_path / "model.glb", [*zip(names, [*BOARD, SCREW["wrong"]]), ("Box/Lid/plastic", box((90, 60, 3), (0, 0, 30), (0.8, 0.8, 0.8)))])


LEFT = [0.0, 0.0, 0.52, 1.0]


def off(a, b):
    return np.degrees(2 * np.arccos(min(1.0, abs(float(a @ b)))))


def test_the_angle_the_picture_was_taken_from_is_found_first(photo):
    with Image.open(photo) as image:
        part = image.convert("RGB").crop((0, 0, 468, 500))
    pieces = [*BOARD, SCREW["right"]]
    found = pm.angles(pieces, pm.cut_out(part), part)
    assert off(found[0]["turn"], FROM["turn"]) < 9 and found[0]["outline"] > 0.93


def test_a_screw_on_the_wrong_edge_agrees_in_outline_and_shows_in_the_drawing(photo):
    """Why the figure is no verdict, and why somebody has to look."""
    got = pm.beside([*BOARD, SCREW["wrong"]], photo, LEFT)
    assert got["outline"][0] > 0.85
    blue = lambda a: np.argwhere((a[..., 2] > 150) & (a[..., 0] < 110) & (a[..., 1] > 70)).mean(0)  # noqa: E731
    assert abs(blue(got["photo"]) - blue(got["drawn"][0])).max() > 40


@pytest.mark.parametrize("where, says", [(None, "two things"), ([0.68, 0.24, 0.97, 0.76], "no angle"), ([0.1, 0.3, 0.3, 0.5], "ground"), ([0.5, 0.5, 0.5, 0.9], "empty"), ([0, "x", 1, 1], "four numbers")])
def test_what_cannot_be_held_together_is_said(photo, where, says):
    pieces = [*BOARD, SCREW["right"]]
    if where is None:  # the larger of the two is taken, and here that is the part
        assert pm.beside(pieces, photo)["outline"][0] > 0.9
        return
    with pytest.raises(pm.NoMatch, match=says):
        pm.beside(pieces, photo, where)


def test_the_bodies_of_a_file_are_read_with_every_copy(tmp_path):
    at = glb(tmp_path / "m.glb", [("Box/Relay_K/plastic", BOARD[1]), ("Box/Relay_K-2/plastic", BOARD[2]), ("Box/Relay_K_stand-in-3/plastic", BOARD[0]), ("Box/Relay_board/plastic", BOARD[0])])
    all_ = pm.bodies(at)
    assert pm.pick(all_, ["Relay K"]) == ["Relay_K", "Relay_K-2", "Relay_K_stand-in-3"] and pm.pick(all_, ["Relay"]) == []
    assert all_["Relay_K"][0][0].shape == (12, 3, 3) and np.allclose(all_["Relay_K"][0][1], (0.7, 0.7, 0.7))


def test_a_design_agent_gets_a_sheet_to_open_or_a_reason(photo, model, tmp_path):
    got = agent_job_mcp.call("hs_job_beside_photo", {"model": str(model), "bodies": ["Converter"], "picture": str(photo), "box": LEFT, "out": str(tmp_path / "sheet.jpg")})
    with Image.open(got["sheet"]) as sheet:
        assert sheet.width == (len(got["outline"]) + 1) * (pm.SIDE + 12) - 12
    assert "no verdict" in got["look"]
    assert agent_job_mcp.call("hs_job_beside_photo", {"model": str(model), "bodies": ["Pump"], "picture": str(photo)})["bodies"] == ["Converter_stand-in", "Lid"]
    assert "no file" in agent_job_mcp.call("hs_job_beside_photo", {"model": str(model), "bodies": ["Lid"], "picture": "/nowhere.jpg"})["error"]


def test_the_same_by_command_line(photo, model, tmp_path, capsys):
    out = str(tmp_path / "cli.jpg")
    agent_job_cli.main(["photo", str(model), str(photo), "Converter", "--box", "0,0,0.52,1", "--out", out])
    assert out in (said := capsys.readouterr().out) and "of 100" in said
    agent_job_cli.main(["photo", str(model), str(photo), "Pump"])
    assert "NOT DRAWN: the model has no body of that name" in capsys.readouterr().out


def test_every_part_that_was_named_is_answered_for(photo, model, tmp_path):
    all_, parts = pm.bodies(model), [(1, "Converter", [photo]), (4, "Lid", [photo]), (5, "Pump", [photo]), (6, "Foot", [photo])]
    said = {"pairs": [{"part": 1, "bodies": ["Converter"], "picture": "pictures/01/1.jpg", "box": LEFT}, {"part": 4, "bodies": ["Lid"], "picture": "pictures/04/9.jpg", "box": LEFT}, {"part": 1, "bodies": ["Lid"], "picture": "pictures/01/1.jpg"}, {"part": 77}, "x"],
            "none": [{"part": 5, "why": "only a drawing", "in_model": True}, {"part": 6, "why": "no body", "in_model": False}]}
    got = pm.pairs(said, parts, all_, tmp_path / "beside")
    assert [(r["part"], "sheet" in r) for r in got] == [(1, True), (4, False), (5, False)]
    assert "not there" in got[1]["why"] and got[2]["why"] == "only a drawing"
    assert (tmp_path / "beside/01.jpg").is_file() and (tmp_path / "beside/01-1.jpg").is_file()
