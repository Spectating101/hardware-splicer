"""A board as one page: what is in a board file cannot run in it, the shapes of its parts are found under their old names, and it is handed over to be saved."""
from __future__ import annotations

import base64
import gzip
import json
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from hardware_splicer import api, board_page, builds, part_shapes, photo_store as store
from hardware_splicer.photo_api import create_repair_router

ROOT = Path(__file__).resolve().parent.parent
BOARD = ROOT / "projects/hs-bus-a/kicad/hs_bus_a.kicad_pcb"
EMPTY = '<title>HS-TITLE</title><script id="board" type="application/json">HS-BOARD</script><script id="model" type="text/plain">HS-MODEL</script><script type="module">let a = "HS-BOARD"</script>'


@pytest.fixture(autouse=True)
def place(tmp_path, monkeypatch):
    monkeypatch.setenv("HARDWARE_SPLICER_STATE_DIR", str(tmp_path / "state"))
    (tmp_path / "ui").mkdir()
    (tmp_path / "ui" / board_page.EMPTY).write_text(EMPTY)
    monkeypatch.setattr(api, "ui_dist_candidates", lambda *_: [tmp_path / "ui"])

    def drawn(source, keep):
        keep.mkdir(parents=True, exist_ok=True)
        (keep / "b.glb").write_bytes(b"glTF of " + source.name.encode())
        return keep / "b.glb"
    monkeypatch.setattr(builds, "board_glb", drawn)
    return tmp_path


def _inside(text: str) -> tuple[dict, bytes]:
    return json.loads(re.search(r'id="board" type="application/json">(.*?)</script>', text, re.S)[1]), gzip.decompress(base64.b64decode(re.search(r'id="model" type="text/plain">([^<]*)<', text)[1]))


def test_what_somebody_wrote_into_a_board_file_cannot_end_its_place_in_the_page_or_run():
    evil = '</script><img src=x onerror=alert(1)>  HS-MODEL \\1'
    text = board_page.fill(EMPTY, {"title": evil, "parts": [evil]}, b"glTF")
    assert "<img" not in text and text.count("</script>") == EMPTY.count("</script>")
    board, model = _inside(text)
    assert board == {"title": evil, "parts": [evil]} and model == b"glTF"


def test_a_page_without_a_place_for_the_board_is_refused():
    with pytest.raises(board_page.NoPage):
        board_page.fill("<title>HS-TITLE</title>", {"title": "x"}, b"")


def test_a_page_holds_the_circuit_the_copper_and_the_model_and_no_folder_of_this_machine(place):
    text = board_page.page(BOARD, title="Servo  controller")
    board, model = _inside(text)
    assert board["title"] == "Servo controller" and board["from"] == "hs_bus_a.kicad_pcb" and model == b"glTF of hs_bus_a.kicad_pcb"
    assert any(p["does"] for p in board["circuit"]["parts"]) and board["geometry"]["tracks"] and len(board["size_mm"]) == 2
    assert str(ROOT) not in text and str(place) not in text


def test_a_board_somebody_brings_to_understand_is_told_drawn_and_handed_over_to_be_saved():
    app = FastAPI()
    app.include_router(create_repair_router())
    web = TestClient(app)
    thing = web.post("/v1/repairs", json={"want": "understand", "name": "A board", "agent": ""}).json()["id"]
    assert web.get(f"/v1/repairs/{thing}/boards").json() == {"circuits": []}
    assert web.post(f"/v1/repairs/{thing}/files", content=BOARD.read_bytes(), headers={"x-file-name": "mine.kicad_pcb"}).status_code == 200
    told = web.get(f"/v1/repairs/{thing}/boards").json()["circuits"]
    assert [c["board"] for c in told] == ["mine.kicad_pcb"] and any(p["does"] for p in told[0]["parts"])
    assert web.get(f"/v1/repairs/{thing}/boards/geometry", params={"name": "mine.kicad_pcb"}).json()["tracks"]
    assert web.get(f"/v1/repairs/{thing}/boards/model", params={"name": "mine.kicad_pcb"}).content == b"glTF of mine.kicad_pcb"
    page = web.get(f"/v1/repairs/{thing}/boards/page", params={"name": "mine.kicad_pcb"})
    assert page.headers["content-disposition"] == 'attachment; filename="mine.html"' and _inside(page.text)[0]["circuit"]["parts"]
    for name in ("other.kicad_pcb", "../record.json", "../../x.kicad_pcb"):
        assert web.get(f"/v1/repairs/{thing}/boards/page", params={"name": name}).status_code == 404
    web.delete(f"/v1/repairs/{thing}")
    assert not (store.root() / thing).exists()  # with what was made of it


def test_a_shape_under_its_old_name_is_drawn_where_the_new_file_is_there(tmp_path, monkeypatch):
    monkeypatch.setenv("HARDWARE_SPLICER_KICAD_3DMODELS", str(tmp_path / "shapes"))
    monkeypatch.setattr(part_shapes, "_fetch", lambda rel, target: "Odd" not in rel)
    monkeypatch.setattr(part_shapes, "published", lambda rel: True)
    text = ('(model "${KICAD6_3DMODEL_DIR}/R.3dshapes/R_0603.wrl" (at 0))(model ${KISYS3DMOD}/D.3dshapes/D_0402.wrl\n (at 0))'
            '(model "${KISYS3DMOD}/X.3dshapes/Odd.wrl" (at 0))(model "${KIPRJMOD}/own.wrl" (at 0))')
    got = part_shapes.for_board(text)
    assert (got["wanted"], got["have"], got["variables"]) == (3, 2, ["KICAD6_3DMODEL_DIR", "KISYS3DMOD"])
    assert '"${KICAD6_3DMODEL_DIR}/R.3dshapes/R_0603.step" (at 0)' in got["text"] and '"${KISYS3DMOD}/D.3dshapes/D_0402.step"\n' in got["text"]
    assert "Odd.wrl" in got["text"] and "own.wrl" not in got["text"]  # a file beside the board is not in the library


def test_the_rules_that_a_browser_gets_are_all_it_needs_to_read_a_board(tmp_path):
    """``open-board.rules.txt`` names HS's own files for the page without a server: they alone, in a Python that has nothing else, tell a board as HS does."""
    listed = (ROOT / "apps/splice-ui/open-board.rules.txt").read_text(encoding="utf-8").split()
    for name in listed:
        to = tmp_path / "alone/hardware_splicer" / name
        to.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy(ROOT / "src/hardware_splicer" / name, to)
    boards = [shutil.copy(b, tmp_path) for b in (BOARD, *sorted((ROOT / "examples/kicad_pcb_fixtures/kicad_demos_9_0_2").glob("*.kicad_pcb"))[:4])]  # without the schematics beside them
    ask = "import sys; sys.path.insert(0, sys.argv[1])\nfrom pathlib import Path\nfrom hardware_splicer import board_page\nfor at in sys.argv[2:]: print(board_page.answered(Path(at)))"
    run = subprocess.run([sys.executable, "-I", "-S", "-c", ask, str(tmp_path / "alone"), *map(str, boards)], capture_output=True, text=True, timeout=120, check=True)
    said = [json.loads(line) for line in run.stdout.splitlines()]
    assert len(said) == len(boards) > 1
    for board, got in zip(boards, said):
        here = json.loads(board_page.answered(Path(board)))
        assert "why" not in got and got == here, f"{Path(board).name}: {got.get('why')}"
