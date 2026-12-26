"""A build from the interface: what a person has and wants in, a design they can see, open, edit and take away out."""
from __future__ import annotations

import io
import json
import os
import shutil
import zipfile
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from hardware_splicer import build_flow, builds, product_render
from hardware_splicer.builds_api import create_builds_router
from hardware_splicer.junk_catalogue import catalogue

DESIGN = Path(__file__).resolve().parents[1] / "docs/status/generated/hands-off-heaters-20261222/jobs/screen-frame-dry-box/design"
STEP = "design/mechanical/assembly.step"


@pytest.fixture
def client(tmp_path, monkeypatch):
    from hardware_splicer import product_render

    monkeypatch.setenv("HARDWARE_SPLICER_STATE_DIR", str(tmp_path / "state"))
    monkeypatch.setenv("HARDWARE_SPLICER_ALLOWANCE", "")
    monkeypatch.setenv("HARDWARE_SPLICER_AUTOSTART", "0")
    monkeypatch.setattr(product_render, "blender", lambda: None)  # a finished build has its picture taken, which takes minutes
    app = FastAPI()
    app.include_router(create_builds_router())
    return TestClient(app)


def _build(monkeypatch, *, facts=(), designer=None, goal="Dry my screen printing frames gently at 40 C in a box.", **payload):
    from hardware_splicer import machine_agent_loop as al, prompt_to_job as ptj

    monkeypatch.setattr(al, "run_suite", lambda job, design, only=None: {"ok": True, "failures": [], "report": {
        "function": {"scenarios": {"heat_up": {"as declared": {"pass": True}, "0.6x mass": {"pass": False}}}}}})
    monkeypatch.setattr(ptj, "verify_suite_catches_faults", lambda *a: {"ok": True, "caught": 1, "total": 1})

    def copies(ws, prompt):
        shutil.copytree(DESIGN, ws / "design", dirs_exist_ok=True)
        return {"ok": True, "seconds": 1, "said": "done"}

    return builds.start({"goal": goal, **payload}, reader=lambda text: {"ran": True, "facts": list(facts)},
                        designer=designer or copies, wait=True)


def test_a_design_drawn_for_the_stage_is_given_out_of_its_own_folder_and_is_not_taken_for_its_model(client, monkeypatch):
    state = _build(monkeypatch)
    before = client.get(f"/v1/builds/{state['id']}/made").json()
    assert client.get(f"/v1/builds/{state['id']}/stage.glb").status_code == 404
    folder = Path(client.get(f"/v1/builds/{state['id']}").json()["folder"])
    (folder / "design" / "stage.glb").write_bytes(b"glTF")
    got = client.get(f"/v1/builds/{state['id']}/stage.glb")
    assert got.content == b"glTF" and got.headers["content-type"] == "model/gltf-binary"
    after = client.get(f"/v1/builds/{state['id']}/made").json()
    assert after["best_model"] == before["best_model"] and [f["path"] for f in after["files"] if f["path"].endswith("stage.glb")] == ["design/stage.glb"]
    assert client.get("/v1/builds/000000000000/stage.glb").status_code == 404


def test_a_finished_build_gives_a_person_everything_they_need_to_make_it(client, monkeypatch):
    state = _build(monkeypatch, have=[{"name": "broken Ender-3 3D printer", "condition": "mainboard dead"}], budget_ntd=6000)
    got = client.get(f"/v1/builds/{state['id']}").json()
    assert got["state"] == "done" and got["result"]["ok"] is True, got
    assert "I already have: broken Ender-3 3D printer (mainboard dead)." in (Path(got["folder"]) / "request.txt").read_text()

    made = client.get(f"/v1/builds/{state['id']}/made").json()
    assert made["parts"]["reused"] >= 1 and made["parts"]["total_ntd"] > 0
    assert any(r["reused"] and r["donor"] == "printer-3d-broken" for r in made["parts"]["rows"])
    assert all(r["link"] is None or r["link"].startswith("http") for r in made["parts"]["rows"])
    assert {r["donor"]: r["yours"] for r in made["parts"]["rows"] if r["reused"]} == {"printer-3d-broken": True, "server-rack-fans": False}
    assert made["parts"]["to_find"] == 1  # nobody said they own server fans
    assert made["assembly"] and made["test_first"] and "Nothing here was built" in made["claim_boundary"]
    assert {"path": STEP, "kind": "model"}.items() <= next(f for f in made["files"] if f["path"] == STEP).items()
    assert made["tested"] == [{"name": "heat up", "runs": 2, "passed": 1}]
    row = client.get("/v1/builds").json()["builds"][0]
    assert row["ok"] is True
    # a card says what a pass leaves out without opening the build
    assert (row["tested"], row["untested"]) == (bool(made["machine_class"]), len(made["not_tested"]))

    pack = zipfile.ZipFile(io.BytesIO(client.get(f"/v1/builds/{state['id']}/bundle").content))
    assert {STEP, "BUILD.json", "brief.md"} <= set(pack.namelist())
    assert json.loads(pack.read("BUILD.json"))["claim_boundary"] == builds.BOUNDARY


def test_the_designer_is_told_what_the_person_has(client, monkeypatch):
    seen = {}

    def look(ws, prompt):
        seen["inventory"] = json.loads((ws / "inventory.json").read_text())
        return {"ok": True, "seconds": 1, "said": ""}

    _build(monkeypatch, designer=look, have=[{"name": "old washing machine, top load"}, {"name": "grandpa's gramophone"}])
    first, second = seen["inventory"]
    assert first["catalogue_donor"] == "washing-machine-top-load" and first["test_first"] and first["tested"] is False
    assert "unknown" in second["note"] and "catalogue_donor" not in second


@pytest.mark.parametrize("name, device", [
    ("broken Ender-3 3D printer", "printer-3d-broken"), ("dead cordless drill", "cordless-drill-dead-battery"),
    ("hair dryer that sparks", "hair-dryer-used"), ("Roborock S5", "robot-vacuum-lidar-xiaomi-roborock"),
    ("inkjet printer", "inkjet-printer"), ("old laptop", "laptop"), ("rice cooker", "rice-cooker-used"),
    ("microwave", "microwave-oven"), ("wooden chair", None), ("my old broken machine", None)])
def test_a_thing_named_in_plain_words_finds_its_catalogue_entry_or_nothing(name, device):
    found = builds.match_donor(name)
    assert (found or {}).get("id") == device


def test_salvage_names_what_to_test_and_what_can_hurt(client):
    items = client.post("/v1/builds/salvage", json={"names": ["microwave oven", "hair dryer", "wooden chair"]}).json()["items"]
    assert "can kill" in items[0]["match"]["hazards"][0] and items[1]["match"]["first_tests"] and items[2]["match"] is None


def test_a_request_no_machine_can_meet_comes_back_as_a_question(client, monkeypatch):
    called = []
    state = _build(monkeypatch, goal="Hold my resin at 25 C. The room is 30 C.", designer=lambda ws, p: called.append(1),
                   facts=[{"kind": "setpoint", "quote": "Hold my resin at 25 C", "value": 25, "unit": "C", "role": "target"},
                          {"kind": "ambient", "quote": "The room is 30 C", "value": 30, "unit": "C"}])
    got = client.get(f"/v1/builds/{state['id']}").json()
    assert got["stage"] == "question" and "cannot do that" in got["tests"]["cannot"][0] and not called


def test_a_finished_build_is_judged_again_by_the_tests_as_they_are_now_and_its_design_is_not_touched(client, monkeypatch):
    from hardware_splicer import machine_agent_loop as al

    state = _build(monkeypatch)
    job = Path(state["job_dir"])
    before = {p: p.read_bytes() for p in (job / "design").rglob("*") if p.is_file()}
    monkeypatch.setattr(al, "run_suite", lambda job, design, only=None: {"ok": False, "failures": ["the lid rule fails"], "report": {
        "function": {"rules": [{"says": "When lid: motor is off", "quote": "q", "result": "failed", "runs": 2, "failed": ["too late"]}]}}})
    again = builds.recheck(state["id"])
    assert again["result"]["ok"] is False and again["result"]["summary"] == "checked again: 1 failure(s)" and again["rechecked_at"]
    assert before == {p: p.read_bytes() for p in (job / "design").rglob("*") if p.is_file()}
    assert client.get("/v1/builds").json()["builds"][0]["ok"] is False  # and it is what the page now shows
    made = client.get(f"/v1/builds/{state['id']}/made").json()
    assert made["failures"] == ["the lid rule fails"] and made["rules"][0]["why"] == "too late"

    monkeypatch.setattr(al, "run_suite", lambda job, design, only=None: {"ok": True, "failures": [], "report": {}})
    assert builds.recheck(state["id"])["result"]["summary"] == "checked again: passes"


def test_a_build_with_no_design_cannot_be_judged_again(client, monkeypatch):
    state = _build(monkeypatch, goal="Hold my resin at 25 C. The room is 30 C.",
                   facts=[{"kind": "setpoint", "quote": "Hold my resin at 25 C", "value": 25, "unit": "C", "role": "target"},
                          {"kind": "ambient", "quote": "The room is 30 C", "value": 30, "unit": "C"}])
    with pytest.raises(builds.BuildError, match="finished build with a design"):
        builds.recheck(state["id"])


def test_what_hs_knows_about_reusing_a_thing_reaches_the_designers_brief_with_its_source(client, monkeypatch):
    seen = {}

    def look(ws, prompt):
        seen["brief"] = (ws / "brief.md").read_text()
        return {"ok": True, "seconds": 1, "said": ""}

    _build(monkeypatch, designer=look, have=[{"name": "cracked Android phone"}])
    know = {d["id"]: d for d in catalogue()["devices"]}["phone-android-cracked"]["know"]
    assert know and all(f"- {k['fact']} ({k['source']})" in seen["brief"] for k in know)
    _build(monkeypatch, designer=look, have=[{"name": "old washing machine, top load"}])
    assert "What HS knows about reusing these" not in seen["brief"]


def test_a_build_can_be_stopped(client, monkeypatch):
    def slow(ws, prompt):
        builds.stop(builds.receipts().list()[0]["id"])
        return {"ok": True, "seconds": 1, "said": ""}

    state = _build(monkeypatch, designer=slow)
    assert client.get(f"/v1/builds/{state['id']}").json()["stage"] == "stopped"


@pytest.mark.parametrize("payload", [{"goal": " ? "}, {"goal": "A lamp for my desk please", "budget_ntd": -5},
                                     {"goal": "A lamp for my desk please", "designer": "gpt:x"}])
def test_a_request_that_cannot_start_says_why(client, payload):
    answer = client.post("/v1/builds", json=payload)
    assert answer.status_code == 422 and answer.json()["detail"]


def test_only_the_builds_own_files_are_served_and_never_as_a_page(client, monkeypatch):
    state = _build(monkeypatch)
    at = f"/v1/builds/{state['id']}"
    for path in ("../state.json", "/etc/passwd", "design/../inventory.json", "acceptance.py"):
        assert client.get(f"{at}/file", params={"path": path}).status_code == 404, path
    assert client.get(f"{at}/model", params={"path": "design/machine.json"}).status_code == 422
    sent = client.get(f"{at}/file", params={"path": "design/machine.json"})
    assert sent.headers["content-disposition"].startswith("attachment") and sent.headers["x-content-type-options"] == "nosniff"
    assert client.get("/v1/builds/0123456789ab").status_code == 404


def _native() -> bool:
    try:
        from hardware_splicer.engineering_toolbelt import _native_python
        return bool(_native_python())
    except RuntimeError:
        return False


@pytest.mark.skipif(not _native(), reason="needs the CAD interpreter")
def test_a_step_model_is_shown_in_3d(client, monkeypatch):
    state = _build(monkeypatch)
    glb = client.get(f"/v1/builds/{state['id']}/model", params={"path": STEP})
    assert glb.status_code == 200 and glb.content[:4] == b"glTF" and b"Enclosure_Lid" in glb.content


@pytest.mark.skipif(not Path(os.environ.get("HARDWARE_SPLICER_SOLIDCRAFT_CLI") or "/none").is_file() or not _native(),
                    reason="needs SolidCraft")
def test_a_model_opens_in_cad_and_an_edit_is_kept_beside_the_design(client, monkeypatch):
    state = _build(monkeypatch)
    at = f"/v1/builds/{state['id']}/cad"
    before = (Path(state["job_dir"]) / STEP).read_bytes()
    document = client.get(at, params={"path": STEP}).json()["document"]
    saved = client.post(at, json={"path": STEP, "document": document}).json()
    assert saved["path"] == "edits/assembly-edit1.step" and saved["fit"]["parts"] == 9, saved
    assert client.post(at, json={"path": saved["path"], "document": document}).json()["path"] == "edits/assembly-edit2.step"
    assert (Path(state["job_dir"]) / STEP).read_bytes() == before
    assert client.post(at, json={"path": STEP, "document": "not a model"}).status_code == 422


def test_one_unreadable_record_does_not_hide_the_other_builds(client, monkeypatch):
    state = _build(monkeypatch)
    (builds.root() / "receipts" / "00000000000a.json").write_text("{half a rec")
    listed = client.get("/v1/builds").json()
    assert [b["id"] for b in listed["builds"]] == [state["id"]] and listed["unreadable"] == 1


def test_a_used_up_account_hands_the_build_to_the_next_one(client):
    tried = []

    def make(lane):
        def design(ws, prompt):
            tried.append(lane)
            return {"ok": lane == "m:b", "error": None if lane == "m:b" else "RESOURCE_EXHAUSTED: quota reached", "said": ""}
        return design

    moved = []
    design = build_flow.Relay(["m:c", "m:b", "m:a"], make, moved.append)
    assert design(Path("."), "x")["ok"] and design(Path("."), "x")["ok"]
    assert tried == ["m:c", "m:b", "m:b"] and moved == ["m:b"]

    def broken(lane):
        return lambda ws, prompt: {"ok": False, "error": "read outside the folder refused", "said": ""}

    assert "refused" in build_flow.Relay(["m:c", "m:b"], broken, moved.append)(Path("."), "x")["error"] and moved == ["m:b"]


def _kicads_list(tmp_path, monkeypatch, *names):
    """A footprint library as KiCad installs it: what it names is published, and no secret of anybody's board."""
    for name in names:
        lib, part = name.split("/")
        at = tmp_path / "footprints" / f"{lib}.pretty" / f"{part}.kicad_mod"
        at.parent.mkdir(parents=True, exist_ok=True)
        at.write_text(f'(footprint "{part}" (model "${{KICAD9_3DMODEL_DIR}}/{lib}.3dshapes/{part}.step" (offset (xyz 0 0 0))))')
    monkeypatch.setenv("KICAD9_FOOTPRINT_DIR", str(tmp_path / "footprints"))


def test_a_boards_part_shapes_are_fetched_once_from_kicads_library_only(tmp_path, monkeypatch):
    import io as _io

    from hardware_splicer import part_shapes

    monkeypatch.setenv("HARDWARE_SPLICER_KICAD_3DMODELS", str(tmp_path / "shapes"))
    _kicads_list(tmp_path, monkeypatch, "R/R_0603", "R/Odd")
    asked = []

    def answer(url, timeout):
        asked.append(url)
        return _io.BytesIO(b"<html>" if "Odd" in url else b"ISO-10303-21;")

    monkeypatch.setattr(part_shapes.urllib.request, "urlopen", answer)
    board = "".join(f'(model "{m}")' for m in ("${KICAD9_3DMODEL_DIR}/R.3dshapes/R_0603.wrl", "${KICAD9_3DMODEL_DIR}/R.3dshapes/Odd.step",
                                               "${KICAD9_3DMODEL_DIR}/../../etc/x.step", "/home/me/secret.step"))
    first = part_shapes.for_board(board)
    assert (first["wanted"], first["have"], first["variables"]) == (2, 1, ["KICAD9_3DMODEL_DIR"])
    assert all(u.startswith("https://gitlab.com/kicad/libraries/") for u in asked) and len(asked) == 2
    part_shapes.for_board(board)
    assert len(asked) == 3  # the one it has is not asked for again


def test_a_name_that_is_somebodys_own_is_asked_of_nobody(tmp_path, monkeypatch):
    from hardware_splicer import part_shapes

    monkeypatch.setenv("HARDWARE_SPLICER_KICAD_3DMODELS", str(tmp_path / "shapes"))
    _kicads_list(tmp_path, monkeypatch, "R/R_0603")
    asked = []
    monkeypatch.setattr(part_shapes.urllib.request, "urlopen", lambda url, timeout: (asked.append(url), (_ for _ in ()).throw(OSError()))[1])
    board = "".join(f'(footprint "x" (model "${{KICAD9_3DMODEL_DIR}}/{m}.step"))' for m in ("R.3dshapes/R_0603", "R.3dshapes/Secret_Project_Rev7", "My_Client.3dshapes/R_0603"))
    got = part_shapes.for_board(board)
    assert [u.rsplit("/", 1)[1] for u in asked] == ["R_0603.step"]
    assert (got["wanted"], got["have"]) == (3, 0)  # they are counted as shapes that could not be had
    monkeypatch.setenv("KICAD9_FOOTPRINT_DIR", str(tmp_path / "none"))
    asked.clear()
    part_shapes.for_board(board)
    assert asked == []  # without KiCad's list nobody can tell which names are its own


def test_a_strangers_board_brings_no_file_of_this_computer_into_its_drawing(tmp_path, monkeypatch):
    from hardware_splicer import builds as b, model3d, part_shapes

    monkeypatch.setattr(part_shapes, "_fetch", lambda rel, target: True)
    own, foreign = '(model "${KICAD9_3DMODEL_DIR}/R.3dshapes/R_0603.step" (offset (xyz 0 0 0)) (scale (xyz 1 1 1)))', ("/etc/secret.step", "file:///etc/secret.step", "${HOME}/secret.step", "${KIPRJMOD}/../../secret.step", ":LIB:secret.step",
        "secret.step", "${KICAD9_3DMODEL_DIR}/../../../secret.step", "${KICAD9_3DMODEL_DIR}/R.3dshapes/../../secret.step", "${KICAD9_3DMODEL_DIR}/R.3dshapes/a.step/../../../secret.step", "/a\\\"b/secret.step")
    hidden = ('( model "/etc/secret.step")', '(\nmodel /etc/secret.step (at (xyz 0 0 0)))', '(\n# a remark\nmodel "/etc/secret.step")', '\n# "\n(model "/etc/secret.step")', '(descr a"b)(model "/etc/secret.step")(tags c"d)',
              '(descr a\u00a0"b)(model "/etc/secret.step")(tags c"d)', '(MODEL "/etc/secret.step")')
    note = '(property "Note" "(model \\"kept\\") and ) this")'
    text = f'(kicad_pcb (footprint "a" {note} {own}' + "".join(f'(model "{f}" (offset (xyz 0 0 0)) (note "a ) b"))' for f in foreign) + "".join(hidden) + ' (pad "1")))'
    (tmp_path / "x.kicad_pcb").write_text(text)
    given = []
    monkeypatch.setattr(model3d, "generate_glb", lambda pcb, **how: (given.append(pcb), b"glTF")[1])
    (tmp_path / "job").mkdir()
    assert b.board_glb(tmp_path / "x.kicad_pcb", tmp_path / "job").is_file()
    assert "secret" not in given[0]
    assert given[0].startswith(f'(kicad_pcb (footprint "a" {note} {own}') and given[0].endswith(' (pad "1")))')
    lone = '(kicad_pcb (footprint "a" (model "kicad-embed://mine.step" (offset (xyz 0 0 0)))))'
    assert part_shapes.library_only(lone) == lone  # it lies in the board itself


def test_a_person_measures_their_own_part_and_hears_whether_the_design_holds(client, monkeypatch):
    row = {"what": "motor shaft diameter", "unit": "mm", "assumed": 2.3, "works_from": 2, "works_to": 5, "how": "calipers across the shaft"}

    def uses_it(ws, prompt):
        assert "What the client already owns" in (ws / "brief.md").read_text() and (ws / "owned.json").is_file()
        (ws / "design/machine.json").write_text(json.dumps({"bom": [{"part_number": "M", "origin": "salvaged", "owned": "own-1", "unit_price_ntd": 0,
            "measure": [row, {**row, "what": "motor voltage", "unit": "V"}]}]}))
        return {"ok": True, "seconds": 1, "said": ""}

    state = _build(monkeypatch, designer=uses_it, have=[{"name": "broken inkjet printer"}])
    at = f"/v1/builds/{state['id']}"
    made = client.get(f"{at}/made").json()
    assert [r["what"] for r in made["measure_first"]] == ["motor shaft diameter", "motor voltage"]
    assert made["parts"]["rows"][0]["thing"] == "broken inkjet printer" and made["parts"]["to_find"] == 0
    sent = client.post(f"{at}/measured", json={"values": [{"owned": "own-1", "what": "motor shaft diameter", "value": 6.0}]}).json()
    assert sent["measure_first"][0]["fits"] is False and "fits" not in sent["measure_first"][1]
    assert client.get(f"{at}/made").json()["measure_first"][0]["measured"] == 6.0
    assert client.post(f"{at}/measured", json={"values": [{"owned": "own-1", "what": "colour", "value": 1}]}).status_code == 422


def test_a_picture_is_taken_once_shown_on_the_list_and_kept_without_blender(client, monkeypatch, tmp_path):
    from PIL import Image

    from hardware_splicer import product_render

    state = _build(monkeypatch, have=[{"name": "broken Ender-3 3D printer"}])
    at, best = f"/v1/builds/{state['id']}/picture", client.get(f"/v1/builds/{state['id']}/made").json()["best_model"]
    assert best == STEP
    assert client.get(at, params={"path": best}).status_code == 404  # no Blender: the page shows the model instead
    row = client.get("/v1/builds").json()["builds"][0]
    assert row["picture"] is None and row["have"] == ["broken Ender-3 3D printer"] and row["pins"]

    taken = []

    def render(glb, out, **how):
        taken.append(how)
        Image.new("RGB", (1600, 1100), "teal").save(out, "PNG")

    monkeypatch.setattr(builds, "model_glb", lambda job, rel: job / rel)
    monkeypatch.setattr(product_render, "render", render)
    monkeypatch.setattr(product_render, "blender", lambda: Path("/blender"))
    assert client.get(at, params={"path": best}).headers["content-type"] == "image/png"
    monkeypatch.setattr(product_render, "blender", lambda: None)
    assert builds._PICTURE.acquire(timeout=1)  # another build's picture is being taken: this one is not held up
    try:
        assert client.get(at, params={"path": best}).status_code == 200
    finally:
        builds._PICTURE.release()
    small = client.get(at, params={"path": best, "small": True})
    assert small.headers["content-type"] == "image/jpeg" and Image.open(io.BytesIO(small.content)).width == 720
    assert taken == [{"y_up": False}] and client.get("/v1/builds").json()["builds"][0]["picture"] == best
    assert client.get(at, params={"path": "design/machine.json"}).status_code == 422


def test_a_plain_block_model_gives_way_to_the_circuit_board(tmp_path):
    for rel, text in (("cad/assembly.step", "ISO-10303-21;"), ("boards/a/a.kicad_pcb", "(kicad_pcb)")):
        (tmp_path / "design" / rel).parent.mkdir(parents=True)
        (tmp_path / "design" / rel).write_text(text)
    assert builds.best_model(tmp_path) == "design/boards/a/a.kicad_pcb"
    (tmp_path / "design/cad/assembly.step").write_text("ISO-10303-21; #1=COLOUR_RGB('',1.,0.,0.);")
    assert builds.best_model(tmp_path) == "design/cad/assembly.step"


def test_wiring_says_which_part_goes_to_which_pin_of_each_controller(tmp_path):
    (tmp_path / "function_spec.json").write_text(json.dumps({"signals": {
        "lid": {"kind": "event", "what": "lid is closed"}, "temp": {"kind": "quantity", "what": "board temperature"},
        "charge": {"kind": "output", "what": "charging"}, "a_report": {"kind": "report", "what": "gamepad A button"}}}))
    machine = {"controllers": {"top": {"catalog_id": "arduino_leonardo", "fqbn": "arduino:avr:leonardo"}, "bottom": {"catalog_id": "arduino_uno", "fqbn": "arduino:avr:uno"}},
               "function": {"behaviour": {"signals": {
                   "lid": {"controller": ["top", "bottom"], "pin": {"top": "D14", "bottom": 2}, "active_low": True},
                   "temp": {"controller": "top", "sensors": [{"pin": "A2", "points": [[0, 4], [100, 1]]}]},
                   "charge": {"controller": "top", "pin": 1}, "a_report": {"controller": "top", "hid": "button 1"}, "odd": "x"}}}}
    top, bottom = builds.wiring(tmp_path, machine)["controllers"]
    said = [(p["pin"], p["also"], p["what"], p["way"], p["on"]) for p in top["pins"]]
    assert said == [("14", "MISO", "lid is closed", "in", "low"), ("A2", None, "board temperature", "in", "voltage"), ("1", "TX", "charging", "out", "high")]
    assert top["tells"] == ["gamepad A button"] and top["board"].startswith("Arduino Leonardo") and "(" not in top["board"]
    assert [(p["pin"], p["on"]) for p in bottom["pins"]] == [("2", "low")]


def test_wiring_of_an_older_build_names_the_part_and_the_colour_and_guesses_nothing(tmp_path):
    machine = {"controller": {"catalog_id": "arduino_uno", "fqbn": "arduino:avr:uno", "pins": {"fwd": "D5", "home_switch": 2, "start_button": 7, "reset_btn": 9}},
               "function": {"geared_actuator": {"active_low": ["start_button"]}}}
    pins = lambda: {p["signal"]: p for p in builds.wiring(tmp_path, machine)["controllers"][0]["pins"]}  # noqa: E731
    assert (pins()["fwd"]["way"], pins()["home_switch"]["on"], pins()["start_button"]["on"]) == ("out", "high", "low")
    assert (pins()["reset_btn"]["what"], pins()["reset_btn"]["way"], pins()["reset_btn"]["on"]) == ("reset button", None, None)

    def end(i, what, *terminals):
        return {"endpoint_id": i, "contract": {"specification": what, "pins": [{"pin_id": t} for t in terminals]}}

    (tmp_path / "design/wiring").mkdir(parents=True)
    (tmp_path / "design/wiring/harness.json").write_text(json.dumps({
        "endpoints": [end("UNO", "Uno", "V5", "D5_FWD", "D2_HOME", "D7_START"), end("DRV", "motor driver", "IN1", "VM")],
        "wires": [{"start": {"endpoint_id": "DRV", "pin_id": "IN1"}, "end": {"endpoint_id": "UNO", "pin_id": "D5_FWD"}, "color": "GN"},
                  {"start": {"endpoint_id": "GONE", "pin_id": "X"}, "end": {"endpoint_id": "UNO", "pin_id": "D2_HOME"}}]}))
    assert pins()["fwd"]["to"] == {"part": "motor driver", "terminal": "IN1", "colour": "green"} and pins()["home_switch"]["to"] is None
    assert len(builds.wiring(tmp_path, machine)["wires"]) == 1
    for nothing in ({}, {"controller": {"catalog_id": "arduino_uno"}}, {"controllers": {"a": None}, "function": []}):
        assert builds.wiring(tmp_path, nothing) is None


@pytest.mark.skipif(not _native(), reason="needs the CAD interpreter")
def test_a_single_part_opens_as_well_as_an_assembly(tmp_path):
    from hardware_splicer.engineering_toolbelt import _native_function

    bracket = DESIGN.parents[3] / "hands-off-herb-reservoir-20261222/design/cad/adapter_bracket/bracket.step"
    assert _native_function("step_fit", "write_glb", {"source": str(bracket), "out": str(tmp_path / "b.glb")}) == {"parts": 1}
    assert (tmp_path / "b.glb").read_bytes()[:4] == b"glTF"


@pytest.mark.parametrize("found,told", [
    ({"ran": True, "kind": "a curtain opener", "used": "On a rail.", "products": [{"name": "Rail One", "maker": "M", "why": "Hides behind the curtain.", "size_mm": None, "size_from": None, "seen_at": "https://m.example/one"}],
      "lessons": [], "choices": [], "avoid": ["Bare boards under the rail"]}, True),
    ({"ran": False, "why": "no model answered"}, False)])
def test_the_designer_hears_of_the_best_designs_first_and_a_build_goes_on_without_them(client, monkeypatch, found, told):
    from hardware_splicer import prompt_to_job as ptj

    monkeypatch.setattr(ptj, "verify_suite_catches_faults", lambda *a: {"ok": True, "caught": 1, "total": 1})
    briefs = []

    def designer(ws, prompt):
        briefs.append((ws / "brief.md").read_text(encoding="utf-8"))
        return {"ok": False, "error": "enough"}

    state = builds.start({"goal": "Open and close my bedroom curtain on a rail."}, reader=lambda text: {"ran": True, "facts": []}, researcher=lambda text: found, designer=designer, wait=True)
    assert ("Rail One" in briefs[0]) is told and ("Bare boards under the rail" in briefs[0]) is told
    assert state["research"]["ran"] is told
    assert client.get(f"/v1/builds/{state['id']}/made").json()["research"]["ran"] is told


def test_a_person_sees_where_the_design_stands_out_and_why():
    line = {"id": "thick", "verdict": "outlier", "says": "21 mm thick, 1.4 times the Fold", "reason": "Two whole phones are 16 mm of it."}
    got = builds._beside({"form": {"ran": True, "nearest": {"name": "Fold"}, "lines": [line], "benchmark": {"name": "Surface Duo", "why": "Two rigid screens.", "lines": []}}})
    assert got["follows"] == "Surface Duo" and got["lines"] == [{"says": line["says"], "verdict": "outlier", "reason": line["reason"]}]
    assert builds._beside({}) is None and builds._beside({"form": {"ran": False}}) is None


def test_a_board_of_the_build_can_be_taken_apart_layer_by_layer(client, monkeypatch):
    board = Path(__file__).resolve().parents[1] / "projects/hs-bus-a/kicad/hs_bus_a.kicad_pcb"

    def draws(ws, prompt):
        shutil.copytree(DESIGN, ws / "design", dirs_exist_ok=True)
        shutil.copy(board, ws / "design" / "board.kicad_pcb")
        return {"ok": True, "seconds": 1, "said": ""}

    state = _build(monkeypatch, designer=draws)
    got = client.get(f"/v1/builds/{state['id']}/board", params={"path": "design/board.kicad_pcb"}).json()
    assert got["parts"] and got["bbox"] and got["source"] == "design/board.kicad_pcb"
    assert client.get(f"/v1/builds/{state['id']}/board", params={"path": STEP}).status_code == 422
    assert client.get(f"/v1/builds/{state['id']}/board", params={"path": "../x.kicad_pcb"}).status_code == 404


def test_what_the_reviewer_says_is_about_the_design_that_was_delivered():
    assert builds._reviewed(None) is None
    unread = builds._reviewed({"blocking": None, "text": "Not read: too long. No verdict.", "revised": False})
    assert unread["blocking"] is None, "a design nobody read is not a clean one"
    mended = builds._reviewed({"blocking": 2, "text": "two", "revised": True, "revised_passes": True, "blocking_after": 0, "text_after": "none"})
    assert (mended["blocking"], mended["text"], mended["first"]["blocking"]) == (0, "none", 2)
    kept = builds._reviewed({"blocking": 2, "text": "two", "revised": True, "revised_passes": False})
    assert kept["blocking"] == 2 and "first" not in kept, "the revision failed, so the design first reviewed stands"


def test_a_design_is_never_read_by_the_model_that_made_it(monkeypatch, tmp_path):
    from hardware_splicer import allowance, machine_agent_loop as al

    monkeypatch.setenv("HARDWARE_SPLICER_STATE_DIR", str(tmp_path / "state"))
    monkeypatch.setattr(allowance, "read", lambda fresh=False: {})
    monkeypatch.setattr(allowance, "in_line", lambda account: 0)  # and not what this machine's own accounts are doing
    asked, silent = [], {"opus", "opus46", "neon", "helium"}

    def judge(name, account=""):
        return lambda view, question: (asked.append(name), "Not read: no answer. No verdict." if name in silent else "Blocking: 1\n1. the pump runs dry")[1]
    monkeypatch.setattr(al, "browser_judge", judge)
    monkeypatch.setattr(al, "agy_judge", lambda model, account: judge(model))
    for designer, others in (("gemini-helium-high:skip", ["opus", "opus46", "neon"]), ("web-neon:b", ["opus", "opus46", "helium"]), ("gemini-4-neon-high:a", ["opus", "opus46", "helium"])):
        asked.clear()
        assert al.blocking_count(builds.review_design(tmp_path, "q", designer)[1]) is None and list(dict.fromkeys(asked)) == others, "nobody read it, and that is what it says"
    asked.clear()
    silent.remove("neon")
    assert builds.review_design(tmp_path, "q", "gemini-helium-high:skip")[0] == "Gemini Neon" and asked == ["opus", "opus46", "neon"]
    monkeypatch.setattr(al, "agy_judge", lambda model, account: (_ for _ in ()).throw(RuntimeError("no login")))
    assert builds.review_design(tmp_path, "q", "gemini-helium-high:skip")[0] == "Gemini Neon", "one that cannot be reached is passed over"

    monkeypatch.setattr(allowance, "read", lambda fresh=False: {"agy:a": {"week": {"left": 1.0}}, "agy:b": {"week": {"left": 1.0}}})
    monkeypatch.setattr(al, "agy_judge", lambda model, account: pytest.fail("asked an account with nothing left"))
    busy = iter(["Not read: hourly cap reached; next slot in about 2 min. No verdict.", "Blocking: 0"])
    asked.clear()
    monkeypatch.setattr(al, "browser_judge", lambda name, account: lambda view, question: asked.append(account) or next(busy))
    allowance.note("argon:skip", "Account x@y.com is not signed in to the Chrome profile used here.")
    assert builds.review_design(tmp_path, "q", "web-neon:b") == ("Gemini Helium", "Blocking: 0") and asked == ["b", "a"]



def test_a_picture_that_is_still_being_taken_is_said_to_be_and_one_that_failed_says_why(tmp_path, monkeypatch):
    """A keyboard's picture came 2 min 49 s after its build was done, and every page that looked in between was told there was none."""
    import time

    (tmp_path / "design").mkdir()
    (tmp_path / "design/assembly.step").write_text("COLOUR_RGB")
    state = {"id": "x", "state": "done", "job_dir": str(tmp_path), "picture_started": time.time()}
    assert builds.picture_state(state)["state"] == "being_taken"
    saved = []
    journal = type("J", (), {"save": lambda self, s: saved.append(dict(s))})()

    def fails(job, rel):
        raise RuntimeError("out of memory")
    monkeypatch.setattr(builds, "picture_png", fails)
    builds._take_picture(state, journal)
    assert builds.picture_state(saved[-1]) == {"state": "none", "why": "the picture could not be made: out of memory"}
    state.pop("picture_failed")
    monkeypatch.setattr(builds, "picture_png", lambda job, rel: None)
    builds._take_picture(state, journal)
    assert builds.picture_state(saved[-1])["state"] == "ready"
    assert builds.picture_state({"state": "done", "job_dir": str(tmp_path / "old")})["state"] == "none"


def test_a_thing_with_a_splice_map_points_to_it():
    state = {"request": {"have": [{"name": "broken inkjet printer"}, {"name": "biscuit tin"}, {"name": "Makita 18V battery"}]}}
    assert builds.maps_of(state) == ["inkjet-printer", None, "tool-battery-pack"] and builds.maps_of({}) == []


def test_the_form_is_told_what_a_name_means_and_what_can_be_picked(client):
    got = client.post("/v1/builds/salvage", json={"names": ["Xiaomi 11 Lite 5G", "Xiaomi", {"name": "Xiaomi", "kind": "wifi router"}]}).json()
    phone, open_, router = got["items"]
    assert phone["is"]["kind"] == "phone" and phone["match"]["mapped"]
    assert open_["is"]["sure"] is False and "phone" in open_["is"]["choices"] and open_["match"] is None
    assert router["match"]["id"] == "wifi-router" and {"kind": "phone", "say": "a phone"} in got["kinds"]
    assert client.post("/v1/builds/salvage", json={"names": [{"name": "x", "kind": "spaceship"}]}).status_code == 422


def test_every_map_says_how_a_design_starts_from_it():
    from hardware_splicer.splice_map_api import create_splice_map_router

    app = FastAPI()
    app.include_router(create_splice_map_router())
    rows = TestClient(app).get("/v1/splice-maps").json()["maps"]
    assert len(rows) >= 6
    for row in rows:
        assert (builds.match_donor(row["start"]["name"], row["start"].get("kind")) or {}).get("id") == row["id"]
