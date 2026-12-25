"""One changed figure travels: through formulas, pieces, parts list, guide and checks, and nothing old stays standing as if it were new."""
import json
import math
import os
from pathlib import Path

import pytest

from hardware_splicer import design_sizes as ds

GUIDE = """# Building it

The ring is 145 mm inside.

## Step 1. The ring

Lay the spacer (<!--=spacer.d-->143<!--/=--> mm across) into the ring's hole of <!--=ring.bore-->145<!--/=--> mm. The room is 145 m long.

**CHECK:** the motor's shaft stands <!--=turn.apart-->159.6<!--/=--> mm from the middle.

## Step 2. The rest

Nothing here. [a page](https://shop.example/145)
"""


def _doc(**more):
    return {"schema": ds.SCHEMA, "name": "ring_test",
            "sizes": {"ring.od": {"is": 200, "what": "ring, outside", "from": "page"}, "ring.bore": {"is": 145, "what": "ring, hole", "from": "page"}, "spacer.d": {"is": "=ring.bore - 2", "what": "spacer, outside"},
                      "turn.belt": {"is": 610, "what": "belt, length", "from": "page"}, "turn.apart": {"is": "=belt_apart(turn.belt, 240, 20)", "what": "motor's shaft from the middle"}},
            "materials": {"ply6": {"what": "Plywood 6 mm", "t": 6, "g_cm3": 0.65, "by": "laser", "sheet": [900, 600]}, "alu": {"g_cm3": 2.7}},
            "pieces": [{"name": "ring", "what": "bought ring", "of": "alu", "made": [{"tube": ["=ring.od", "=ring.bore", 9]}]},
                       {"name": "spacer", "what": "spacer", "of": "ply6", "made": [{"cylinder": ["=spacer.d", 6]}, {"cylinder": [104, 40], "at": [0, 0, -10], "cut": True}, {"holes": [{"around": {"n": 4, "d": 128}}], "d": 4.2, "cut": True}], "replaces": ["old_spacer"]}],
            "belts": [{"name": "turn belt", "length": "=turn.belt", "teeth": [240, 20], "apart": "=turn.apart"}],
            "must": [{"says": "wood round the hole", "is": "=(spacer.d - 104)/2", "least": 15}], "texts": ["GUIDE.md"],
            "lines": [{"part": "Bought ring", "name": "Bought ring, {ring.bore} mm inside", "unit_ntd": 237, "price": "shop", "link": "https://shop.example/ring", "seen_on": "2026-12-24", "good_while": {"ring.bore": 145}},
                      {"part": "Plywood", "name": "Plywood 6 mm, {cut.ply6.pieces} pieces", "qty": 1, "unit_ntd": "=ceil(cut.ply6.m2*1000)", "price": "estimate"}], **more}


def _project():
    return {"schema": "hs.project.v1", "slug": "ring-test", "title": "Ring test", "summary": "A ring in a frame.", "standing": {"state": "reviewed", "says": "Reviewed, not built", "why": "Read once."}, "goal": "a ring that turns in a frame",
            "parts": [{"name": "Bought ring, 145 mm inside", "qty": 1, "from": "buy", "unit_ntd": 237, "price": "shop", "link": "https://shop.example/ring", "seen_on": "2026-12-24"}],
            "steps": [{"title": "Step 1. The ring", "text": "old words", "check": "old check"}], "tests": [{"says": "It turned in the simulator", "result": "passed", "how": "simulated"}, {"says": "The ring of 145 mm carries it", "result": "not_tested"}],
            "reviews": [{"by": "somebody", "on": "2026-12-24", "verdict": "fine"}], "open": []}


def _design(folder: Path, **more) -> Path:
    folder.mkdir(exist_ok=True)
    (folder / "sizes.json").write_text(ds.dump(_doc(**more)), encoding="utf-8")
    (folder / "GUIDE.md").write_text(GUIDE, encoding="utf-8")
    (folder / "project.json").write_text(json.dumps(_project()), encoding="utf-8")
    return folder


@pytest.fixture
def drawn(monkeypatch):
    """The CAD side replaced by sums on round things: what this file tests is what becomes of a figure."""
    def native(spec):
        out = Path(spec["out"])
        out.mkdir(parents=True)
        (out / "assembly.step").write_text("STEP")
        (out / "cut").mkdir()
        (out / "cut" / "spacer.dxf").write_text("DXF")
        pieces = []
        for t in spec["pieces"]:
            d, h = [(s.get("tube") or s.get("cylinder")) for s in t["made"]][0][0], 9 if t["name"] == "ring" else 6
            pieces.append({"name": t["name"], "count": 1, "nodes": [t["name"]], "stand_in": False, "cm3": math.pi * d * d / 4 * h / 1000, "centre": [0, 0, h / 2], "box": [-d / 2, -d / 2, 0, d / 2, d / 2, h], "size": [d, d, h]})
        d = pieces[1]["size"][0]
        return {"pieces": pieces, "stays": ["frame", "rib0", "rib1"], "open": [], "open_others": [], "said": [], "wrong": [], "touching": [], "near": [], "travel": None, "views": [], "took": {},
                "cut": [{"name": "spacer", "of": "ply6", "by": "laser", "n": 1, "size": [d, d, 6], "file": "spacer.dxf", "m2": round(d * d / 1e6, 5), "holes": 5}], "stuffs": {"ply6": {"m2": round(d * d / 1e6, 5), "pieces": 1}}}
    monkeypatch.setattr(ds, "_native", native)


# ---------------------------------------------------------------------------------------------- figures

def test_a_belt_gives_the_distance_of_its_shafts():
    # the two belts of the flying-picture light, worked out by hand on 24 Dec 2026
    assert round(ds.belt_apart(610, 240, 20), 1) == 159.6
    assert round(ds.belt_apart(200, 60, 20), 1) == 58.6
    assert round(ds.belt_length(106.5, 240, 20)) == 519
    with pytest.raises(ds.SizesError, match="too short"):
        ds.belt_apart(300, 240, 20)


def test_formulas_only_reckon():
    get = {"ring.bore": 145.0}.__getitem__
    assert ds.work_out("(ring.bore - 2) * cos(60)", get, "x") == pytest.approx(71.5)
    for bad in ("__import__('os')", "ring.bore.__class__", "[1,2]", "open('x')", "9**99999", "1/0", "'a'*3", "ring.bore if 1 else 2"):
        with pytest.raises((ds.SizesError, KeyError)):
            ds.work_out(bad, get, "x")


def test_sizes_that_wait_for_each_other_are_named():
    with pytest.raises(ds.SizesError, match="a.x -> b.y -> a.x"):
        ds.figures({"a.x": "=b.y + 1", "b.y": "=a.x + 1"})
    with pytest.raises(ds.SizesError, match="did you mean ring.bore"):
        ds.figures({"ring.bore": 1, "b.y": "=ring.bor"})


def test_the_toothed_outline_has_its_teeth_and_its_size():
    points = ds._teeth({"n": 240})
    radii = [math.hypot(x, y) for x, y in points]
    assert max(radii) * 2 == pytest.approx(240 * 2 / math.pi - 0.508, abs=0.02)
    assert max(radii) - min(radii) == pytest.approx(0.75, abs=0.01)
    assert sum(r < min(radii) + 0.001 for r in radii) == 240


# ---------------------------------------------------------------------------------------------- a change

def test_a_changed_figure_reaches_the_formula_the_text_the_step_and_the_list(tmp_path, drawn):
    folder = _design(tmp_path / "d")
    ds.change(folder)
    o = ds.change(folder, {"ring.bore": "155"})
    assert [(s["name"], s["was"], s["now"]) for s in o["set"]] == [("ring.bore", 145, 155)]
    assert [(s["name"], s["was"], s["now"]) for s in o["follows"]] == [("spacer.d", 143, 153)]
    assert {p["name"]: (p["is"], p["was"], p["now"]) for p in o["pieces"]}["spacer"] == ("resized", [143, 143, 6], [153, 153, 6])
    guide = (folder / "GUIDE.md").read_text()
    assert "<!--=spacer.d-->153<!--/=--> mm across" in guide and "<!--=ring.bore-->155<!--/=-->" in guide
    project = json.loads((folder / "project.json").read_text())
    assert "(153 mm across)" in project["steps"][0]["text"] and "<!--" not in json.dumps(project["steps"])
    assert project["steps"][0]["check"] == "the motor's shaft stands 159.6 mm from the middle."
    assert o["ok"] and o["stays"] == ["frame", "rib0", "rib1"]


def test_a_piece_whose_hole_alone_grew_is_told(tmp_path, drawn, monkeypatch):
    folder, real = _design(tmp_path / "d"), ds._native
    ds.change(folder)

    def bored(spec):
        got = real(spec)
        got["pieces"][0]["cm3"] -= 20  # the ring keeps its outside
        return got
    monkeypatch.setattr(ds, "_native", bored)
    assert ("ring", "reshaped") in [(p["name"], p["is"]) for p in ds.change(folder, {"ring.bore": 155})["pieces"]]


def test_sentences_that_still_name_the_old_figure_are_told_and_others_are_not(tmp_path, drawn):
    folder = _design(tmp_path / "d")
    ds.change(folder)
    old = ds.change(folder, {"ring.bore": 155})["texts"]["old_figure"]
    assert [(r["file"], r["line"]) for r in old if r["file"] == "GUIDE.md"] == [("GUIDE.md", 3)]  # not the room of 145 m, not the web address, not the marked figure
    assert [r["where"] for r in old if r["file"] == "project.json"] == ["tests 3.says"] or any("The ring of 145 mm" in r["sentence"] for r in old)


def test_a_price_seen_for_another_size_is_no_shop_price_any_more(tmp_path, drawn):
    folder = _design(tmp_path / "d")
    ds.change(folder)
    o = ds.change(folder, {"ring.bore": 155})
    line = json.loads((folder / "project.json").read_text())["parts"][0]
    assert line["name"] == "Bought ring, 155 mm inside" and line["price"] == "estimate" and "link" not in line and "seen_on" not in line
    assert "145" in line["note"] and any(p.get("look_up") for p in o["parts"])
    ds.change(folder, {"ring.bore": 145})  # back again: the page is right again
    line = json.loads((folder / "project.json").read_text())["parts"][0]
    assert line["price"] == "shop" and line["link"] and "LOOK" not in line.get("note", "")


def test_a_change_lowers_the_standing_and_never_raises_it(tmp_path, drawn):
    folder = _design(tmp_path / "d")
    ds.change(folder)
    assert json.loads((folder / "project.json").read_text())["standing"]["state"] == "reviewed"  # made again as it was read
    ds.change(folder, {"ring.bore": 155})
    project = json.loads((folder / "project.json").read_text())
    assert project["standing"]["state"] == "unfinished" and project["open"][0]["blocks"] and "145 to 155" in project["open"][0]["says"]
    ds.change(folder, {"ring.bore": 145})
    project = json.loads((folder / "project.json").read_text())
    assert project["standing"]["state"] == "unfinished" and not project["open"]


def test_what_no_longer_fits_is_said_and_the_change_is_made(tmp_path, drawn):
    folder = _design(tmp_path / "d")
    ds.change(folder)
    o = ds.change(folder, {"ring.bore": 130})
    assert not o["ok"] and o["new_wrong"] == ["wood round the hole: 12 mm, and 15 is the least"] and not o["still_wrong"]
    tests = {t["says"]: t for t in json.loads((folder / "project.json").read_text())["tests"]}
    assert tests["The sizes keep to their limits"]["result"] == "failed" and tests["The belts fit their pulleys"]["result"] == "passed"
    assert ds.change(folder, {"ring.bore": 145})["mended"] == ["wood round the hole: 12 mm, and 15 is the least"]


def test_a_belt_of_an_odd_length_is_no_belt(tmp_path, drawn):
    folder = _design(tmp_path / "d")
    ds.change(folder)
    assert "not a whole number of teeth" in ds.change(folder, {"turn.belt": 611})["new_wrong"][0]


def test_a_size_that_follows_cannot_be_set_and_nothing_is_written(tmp_path, drawn):
    folder = _design(tmp_path / "d")
    ds.change(folder)
    before = {p: p.read_bytes() for p in folder.rglob("*") if p.is_file()}
    with pytest.raises(ds.SizesError, match="change turn.belt instead"):
        ds.change(folder, {"turn.apart": 150})
    with pytest.raises(ds.SizesError, match="there is ring.bore"):
        ds.change(folder, {"ring.bor": 150})
    with pytest.raises(ds.SizesError, match="too short"):
        ds.change(folder, {"turn.belt": 200})
    assert before == {p: p.read_bytes() for p in folder.rglob("*") if p.is_file()}


def test_a_change_that_cannot_be_drawn_leaves_the_design_as_it_was(tmp_path, drawn, monkeypatch):
    folder = _design(tmp_path / "d")
    ds.change(folder)
    before = {p: p.read_bytes() for p in folder.rglob("*") if p.is_file()}

    def refuse(_spec):
        raise ds.SizesError("spacer: the shapes make 2 separate pieces")
    monkeypatch.setattr(ds, "_native", refuse)
    with pytest.raises(ds.SizesError, match="separate pieces"):
        ds.change(folder, {"ring.bore": 155})
    assert before == {p: p.read_bytes() for p in folder.rglob("*") if p.is_file()}


def test_a_figure_off_a_page_says_when_it_is_no_longer_the_pages(tmp_path, drawn):
    folder = _design(tmp_path / "d")
    ds.change(folder)
    assert ds.change(folder, {"ring.bore": 155})["page_says"] == [{"name": "ring.bore", "what": "ring, hole", "page": 145, "now": 155}]
    assert ds.change(folder, {"ring.bore": 160})["page_says"][0]["page"] == 145
    assert ds.change(folder, {"ring.bore": 145})["page_says"] == [] and ds.look(folder)["sizes"][1]["from"] == "page"


def test_look_says_what_can_be_set_what_follows_and_what_is_not_in_the_file(tmp_path, drawn):
    folder = _design(tmp_path / "d")
    assert not ds.look(folder)["made"]
    ds.change(folder)
    o = ds.look(folder)
    rows = {r["name"]: r for r in o["sizes"]}
    assert rows["ring.bore"]["formula"] is None and rows["ring.bore"]["used_by"] == ["ring", "spacer"] and rows["spacer.d"]["formula"] == "=ring.bore - 2"
    assert o["stays"] == ["frame", "rib0", "rib1"] and "rib" in "\n".join(ds.say_look(o))


def test_everything_wrong_with_the_file_is_told_at_once(tmp_path):
    folder = _design(tmp_path / "d")
    doc = _doc()
    doc["colour"], doc["pieces"][0]["of"], doc["sizes"]["Bad"] = 1, "gold", 3
    (folder / "sizes.json").write_text(json.dumps(doc))
    with pytest.raises(ds.SizesError) as exc:
        ds.read(folder)
    assert all(w in str(exc.value) for w in ("colour", "gold", "Bad"))


def test_the_file_cannot_send_hs_outside_the_design(tmp_path):
    for more in ({"model": {"to": "../out.glb"}}, {"texts": ["../../GUIDE.md"]}, {"model": {"to": "/etc/out.glb"}}):
        with pytest.raises(ds.SizesError, match="inside the design's folder"):
            ds.read(_design(tmp_path / "d", **more))
    with pytest.raises(ds.SizesError, match="another file than"):
        ds.read(_design(tmp_path / "d", model={"over": "GUIDE.md", "to": "GUIDE.md"}))
    with pytest.raises(ds.SizesError, match="view '../x'"):
        ds.read(_design(tmp_path / "d", views=[{"name": "../x", "look": "top"}]))


def test_a_cutting_file_nobody_needs_any_more_goes_and_a_persons_own_stays(tmp_path, drawn, monkeypatch):
    folder, real = _design(tmp_path / "d"), ds._native
    ds.change(folder)
    (folder / "cut" / "mine.dxf").write_text("my own")

    def without(spec):
        got = real(spec)
        (Path(spec["out"]) / "cut" / "spacer.dxf").unlink()
        return got
    monkeypatch.setattr(ds, "_native", without)
    ds.change(folder)
    assert not (folder / "cut" / "spacer.dxf").exists() and (folder / "cut" / "mine.dxf").exists()


def test_the_command_and_the_tool_change_a_figure(tmp_path, drawn, capsys):
    from hardware_splicer import agent_job_cli as cli, agent_job_mcp as mcp

    folder = _design(tmp_path / "d")
    assert cli.main(["set", "--job", str(folder)]) == 0
    assert cli.main(["set", "ring.bore=155", "--job", str(folder)]) == 0
    said = capsys.readouterr().out
    assert "145 -> 155" in said and "STILL NAMES THE OLD FIGURE" in said
    assert cli.main(["sizes", "--job", str(folder)]) == 0 and "ring.bore = 155" in capsys.readouterr().out
    assert cli.main(["set", "ring.bore=wide", "--job", str(folder)]) == 2
    assert mcp.call("hs_job_set", {"job": str(folder), "set": {"ring.bore": 145}})["set"][0]["now"] == 145
    assert mcp.call("hs_job_set", {"job": str(folder)})["sizes"]
    assert "follows from" in mcp.call("hs_job_set", {"job": str(folder), "set": {"spacer.d": 1}})["error"]


def test_a_kept_project_gets_a_new_version_and_the_old_one_stays(tmp_path, drawn, monkeypatch):
    monkeypatch.setenv("HARDWARE_SPLICER_STATE_DIR", str(tmp_path / "state"))
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from hardware_splicer import kept_projects
    from hardware_splicer.builds_api import create_builds_router

    folder = _design(tmp_path / "d")
    ds.change(folder)
    first = kept_projects.keep(folder)
    app = FastAPI()
    app.include_router(create_builds_router())
    web = TestClient(app)
    assert {r["name"] for r in web.get(f"/v1/builds/{first['id']}/sizes").json()["sizes"]} >= {"ring.bore"}
    got = web.post(f"/v1/builds/{first['id']}/sizes", json={"set": {"ring.bore": 155}})
    assert got.status_code == 200, got.text
    assert got.json()["version"] == 2 and got.json()["answer"]["set"][0]["now"] == 155
    assert ds.figures(ds.read(Path(first["job_dir"]) / "design")["sizes"])["ring.bore"] == 145
    (Path(first["job_dir"]) / "design" / ds.FILE).unlink()
    none = web.get(f"/v1/builds/{first['id']}/sizes")
    assert none.status_code == 200 and none.json()["sizes"] == []  # most designs have no such file: an answer, not an error
    first = got.json()
    refused = web.post(f"/v1/builds/{first['id']}/sizes", json={"set": {"spacer.d": 155}})
    assert refused.status_code == 422 and "follows from" in refused.json()["detail"]


# ---------------------------------------------------------------------------------------------- drawn for real

def _cad():
    py = os.environ.get("HARDWARE_SPLICER_DIGITAL_PYTHON")
    if not py or not Path(py).is_file():
        pytest.skip("needs HARDWARE_SPLICER_DIGITAL_PYTHON (CadQuery, trimesh, manifold3d, ezdxf)")
    return py


def test_pieces_take_the_place_of_the_ones_they_name_and_the_rest_stays(tmp_path):
    import subprocess

    py, folder = _cad(), tmp_path / "d"
    _design(folder, model={"over": "old.glb", "to": "new.glb"},
            moves=[{"name": "slide", "parts": ["spacer"], "axis": [0, 0, 1], "slides": True, "from": 0, "to": 60}], near=[{"says": "spacer to the frame", "move": "slide", "between": ["spacer"], "and": ["frame"], "least": 50}],
            views=[{"name": "top", "look": "top", "dims": [{"of": "spacer", "along": "u", "says": "spacer"}], "marks": [{"of": "ring", "says": "ring"}]}, {"name": "cut", "look": "right", "cut_at": 0, "dims": [{"of": "ring", "along": "u"}]}])
    subprocess.run([py, "-c", "import trimesh,sys; s=trimesh.Scene()\nfor n,e,at in (('old_spacer',(100,6,100),(0,3,0)),('frame',(20,40,20),(135,20,0))):\n b=trimesh.creation.box(e); b.apply_translation(at); b.apply_scale(.001); s.add_geometry(b,node_name=n,geom_name=n)\ns.export(sys.argv[1])", str(folder / "old.glb")], check=True)
    o = ds.change(folder)
    assert o["stays"] == ["frame"] and o["ok"], o["new_wrong"]
    assert o["clearances"][0]["mm"] == pytest.approx(135 - 10 - 71.5, abs=0.2)
    text = (folder / "cut/spacer.dxf").read_text()
    assert text.count("CIRCLE") >= 6 and "71.5" in text
    assert (folder / "cut/ply6_sheet1.dxf").is_file() and (folder / "made/assembly.step").is_file() and (folder / "new.glb").is_file()
    assert "143  spacer" in (folder / "drawings/top.svg").read_text() and (folder / "drawings/cut.png").stat().st_size > 5000
    o = ds.change(folder, {"ring.bore": 165})  # 10 mm nearer to the frame
    assert o["new_wrong"] == ["spacer to the frame: 43.5 mm, and 50 is the least (spacer to frame, slide at 0)"] and "81.5" in (folder / "cut/spacer.dxf").read_text()
    assert "163  spacer" in (folder / "drawings/top.svg").read_text()


def test_pieces_that_stand_in_one_another_are_found(tmp_path):
    _cad()
    folder = _design(tmp_path / "d")
    doc = json.loads((folder / "sizes.json").read_text())
    doc["pieces"][1]["made"][0]["cylinder"][0] = "=ring.bore + 4"
    (folder / "sizes.json").write_text(json.dumps(doc))
    assert "ring and spacer stand in one another" in ds.change(folder)["new_wrong"][0]
