"""A finished design brought in from outside: checked, kept beside the builds, shown and taken away by the same routes."""
from __future__ import annotations

import io
import json
import struct
import time
import zipfile
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from PIL import Image

from hardware_splicer import builds, kept_projects, product_render
from hardware_splicer.builds_api import create_builds_router


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("HARDWARE_SPLICER_STATE_DIR", str(tmp_path / "state"))
    monkeypatch.setattr(product_render, "blender", lambda: None)
    app = FastAPI()
    app.include_router(create_builds_router())
    return TestClient(app)


def _glb() -> bytes:
    text = json.dumps({"asset": {"version": "2.0"}, "scene": 0, "scenes": [{"nodes": [0]}], "nodes": [{"name": "lid"}],
                       "materials": [{"name": "graphite", "pbrMetallicRoughness": {"baseColorFactor": [0.05, 0.05, 0.06, 1]}}, {"name": "bare"}]}).encode()
    text += b" " * (-len(text) % 4)
    return b"glTF" + struct.pack("<II", 2, 20 + len(text)) + struct.pack("<I", len(text)) + b"JSON" + text


GOOD = {
    "schema": "hs.project.v1", "slug": "desk-lamp", "title": "Desk lamp from a scanner", "summary": "A lamp that lights a desk.",
    "standing": {"state": "reviewed", "says": "Reviewed, not built", "why": "A second reader found nothing that stops it."},
    "goal": "Make me a desk lamp from my old scanner.", "have": [{"name": "old scanner", "note": "glass cracked"}],
    "pictures": [{"path": "pictures/lamp.png", "caption": "The lamp, lit", "kind": "picture"}],
    "models": [{"path": "cad/lamp.glb", "name": "The lamp"}],
    "parts": [{"name": "Light bar", "qty": 1, "from": "salvage", "donor": "old scanner"},
              {"name": "Adapter", "qty": 2, "from": "buy", "unit_ntd": 120, "price": "shop", "seen_on": "2026-12-24", "link": "https://example.com/a"},
              {"name": "Screws", "qty": 1, "from": "buy", "unit_ntd": 30, "price": "estimate"}, {"name": "Paint", "qty": 1, "from": "buy"}],
    "steps": [{"title": "Take out the light bar", "text": "Four screws.", "picture": "pictures/lamp.png", "check": "It lights at 12 V."}],
    "tests": [{"says": "Stays under 50 C", "result": "passed", "how": "calculated"}, {"says": "Lights the desk", "result": "not_tested"}],
    "reviews": [{"by": "Second reader", "on": "2026-12-24", "verdict": "Build it", "found": 3, "fixed": 3, "path": "review.md"}],
    "open": [{"says": "Which adapter plug", "blocks": True}],
    "docs": [{"path": "DESIGN.md", "name": "The design"}, {"path": "drawings", "name": "Drawings"}],
}


@pytest.fixture
def folder(tmp_path):
    at = tmp_path / "lamp"
    for sub in ("pictures", "cad", "drawings"):
        (at / sub).mkdir(parents=True)
    Image.new("RGB", (1000, 600), (200, 180, 90)).save(at / "pictures/lamp.png")
    (at / "cad/lamp.glb").write_bytes(_glb())
    for name in ("DESIGN.md", "review.md", "drawings/arm.dxf", "drawings/base.dxf", "scratch.txt", ".env"):
        (at / name).write_text(name)
    _write(at)
    return at


def _write(at: Path, **changed) -> None:
    (at / "project.json").write_text(json.dumps({k: v for k, v in {**GOOD, **changed}.items() if v is not None}))


def _problems(client, at) -> list[str]:
    answer = client.post("/v1/builds/keep", json={"folder": str(at)})
    assert answer.status_code == 422, answer.text
    assert all(p in answer.json()["detail"] for p in answer.json()["problems"])
    assert client.get("/v1/builds").json()["builds"] == []
    return answer.json()["problems"]


def test_a_kept_project_is_listed_opened_and_taken_away(client, folder):
    kept = client.post("/v1/builds/keep", json={"folder": str(folder)}).json()
    at = f"/v1/builds/{kept['id']}"
    row = client.get("/v1/builds").json()["builds"][0]
    assert (row["id"], row["kept"], row["slug"], row["version"], row["ok"], row["fold"]) == (kept["id"], True, "desk-lamp", 1, None, False)
    assert row["standing"] == GOOD["standing"] and row["summary"] == GOOD["summary"] and row["have"] == ["old scanner"]
    assert row["counts"] == {"passed": 1, "failed": 0, "not_tested": 1, "blocks": 1, "parts": 4} and row["cost_ntd"] == 270
    assert row["picture_state"]["state"] == "ready"
    assert client.get(at).json()["state"] == "done"

    made = client.get(f"{at}/made").json()
    p = made["project"]
    assert p["cost"] == {"total_ntd": 270, "shop": 240, "used": 0, "estimate": 30, "unpriced": 1, "delivery_ntd": None}
    assert [d["name"] for d in p["docs"]] == ["The design", "Drawings: arm.dxf", "Drawings: base.dxf"]
    paths = [x["path"] for k in ("pictures", "models", "reviews", "docs") for x in p[k]] + [p["steps"][0]["picture"]]
    assert all(client.get(f"{at}/file", params={"path": x}).status_code == 200 for x in paths)
    assert made["best_model"] == p["models"][0]["path"] and "Nothing here was built" in made["claim_boundary"]
    listed = {f["path"] for f in made["files"]}
    assert set(paths) <= listed and not any("scratch" in f or ".env" in f for f in listed)  # only what the project names

    whole = client.get(f"{at}/picture", params={"path": row["picture"]})
    small = client.get(f"{at}/picture", params={"path": row["picture"], "small": True})
    assert whole.headers["content-type"] == "image/png" and Image.open(io.BytesIO(small.content)).size[0] == 720

    glb = client.get(f"{at}/model", params={"path": made["best_model"]}).content
    doc = json.loads(glb[20:20 + int.from_bytes(glb[12:16], "little")])
    assert int.from_bytes(glb[8:12], "little") == len(glb)
    turned = doc["nodes"][doc["scenes"][0]["nodes"][0]]
    assert turned["children"] == [0] and turned["rotation"][0] == pytest.approx(0.7071, abs=1e-4)  # stands on Z, as HS's own models do

    assert [m["name"] for m in doc["materials"]] == ["hs-part-graphite", "bare"]  # the viewer keeps a colour that is the part's own

    pack = client.get(f"{at}/bundle")
    assert "hs-desk-lamp.zip" in pack.headers["content-disposition"]
    zf = zipfile.ZipFile(io.BytesIO(pack.content))
    assert set(zf.namelist()) == listed | {"BUILD.json"} and json.loads(zf.read("BUILD.json"))["standing"]["says"] == "Reviewed, not built"


def test_an_old_thing_has_the_name_the_person_gave_it(client, folder):
    parts = [{"name": "Glass plate", "qty": 1, "from": "own", "donor": "own-1"}, {"name": "Motor", "qty": 1, "from": "own", "donor": "own-3"}, {"name": "Lead", "qty": 1, "from": "salvage", "donor": "old scanner"}, {"name": "Knob", "qty": 1, "from": "own", "donor": "own-9"}]
    _write(folder, have=[{"name": "a dead microwave oven"}, {"name": "phone"}, {"name": "phone"}], parts=parts)
    kept = client.post("/v1/builds/keep", json={"folder": str(folder)}).json()
    p = client.get(f"/v1/builds/{kept['id']}/made").json()["project"]
    assert [x["donor"] for x in p["parts"]] == ["a dead microwave oven", "phone, number 2", "old scanner", "own-9"]


def test_what_is_taken_away_can_be_kept_again(client, folder, tmp_path):
    first = kept_projects.keep(folder)
    zipfile.ZipFile(builds.bundle(first)).extractall(tmp_path / "out")
    assert kept_projects.keep(tmp_path / "out/design")["unchanged"]


def test_the_same_slug_is_a_new_version_and_the_same_files_are_not(client, folder):
    first = kept_projects.keep(folder)
    assert kept_projects.keep(folder) == {**first, "unchanged": True}
    _write(folder, title="Desk lamp, brighter")
    second = client.post("/v1/builds/keep", json={"folder": str(folder)}).json()
    assert (second["version"], second["after"]) == (2, first["id"])
    rows = client.get("/v1/builds").json()["builds"]
    assert [r["version"] for r in rows] == [2, 1] and len({r["asks"] for r in rows}) == 1
    assert client.get(f"/v1/builds/{first['id']}/made").json()["project"]["title"] == GOOD["title"]  # the version before stays as it was


def test_steps_keep_the_numbers_the_projects_own_guide_gives_them():
    steps = [{"title": t} for t in ("Try the idea. Free, no tools", "Open it", "Glue", "Software: the terminal on both phones", "The first week")]
    guide = "# Guide\n\n## Step 0. Try the idea. Free, no tools\n\n## Step 1. Open it\n\n## Step 2. Glue\n### Part A. The terminal (both phones, 20 minutes)\n"
    assert kept_projects.step_labels(steps, ["# Design\n\n## 1. The answer first\n", guide]) == ["0", "1", "2", "A", None]
    assert kept_projects.step_labels(steps, ["## 3. Glue\n"]) == ["1", "2", "3", "4", "5"]


def test_an_older_version_can_be_made_the_newest_again(client, folder):
    first = client.post("/v1/builds/keep", json={"folder": str(folder)}).json()
    (folder / "DESIGN.md").write_text("Another lamp")
    second = client.post("/v1/builds/keep", json={"folder": str(folder)}).json()
    back = client.post(f"/v1/builds/{first['id']}/restore").json()
    assert (back["version"], back["after"]) == (3, second["id"]) and back["digest"] == first["digest"]
    assert client.post(f"/v1/builds/{back['id']}/restore").json()["unchanged"]
    assert len(client.get("/v1/builds").json()["builds"]) == 3


def test_every_problem_is_said_at_once_and_nothing_is_kept(client, folder):
    _write(folder, summary=None, pictures=[{"path": "pictures/none.png", "caption": "x", "kind": "photo"}],
           standing={"state": "build-ready", "says": "Go", "why": "x"}, tests=[{"says": "Holds", "result": "passed"}],
           parts=[{"name": "Bolt", "qty": 1, "from": "buy", "unit_ntd": 5}], stesp=[])
    said = "\n".join(_problems(client, folder))
    for words in ("'summary' is missing", "no file pictures/none.png", '"photo"', '"build-ready"', "says passed and not how", "a price and not what kind", "HS does not know 'stesp'"):
        assert words in said, words
    assert not builds.root().exists()


@pytest.mark.parametrize("path, words", [("../secret.md", "not a path inside"), ("/etc/passwd", "not a path inside"), ("a//b", "not a path inside"), ("", "not a path inside"),
                                         (None, "not a path inside"), (".env", "hidden file"), ("link.md", "a link to somewhere else"), ("away/secret.md", "a link to somewhere else"),
                                         ("gone.md", "no file gone.md")])
def test_only_files_inside_the_folder_are_taken(client, folder, tmp_path, path, words):
    (tmp_path / "secret.md").write_text("private")
    (folder / "link.md").symlink_to(tmp_path / "secret.md")
    (folder / "away").symlink_to(tmp_path)
    _write(folder, docs=[{"path": path, "name": "x"}])
    assert [words in p for p in _problems(client, folder)] == [True]


def test_a_folder_in_docs_leaves_out_what_is_hidden_or_linked(client, folder, tmp_path):
    (tmp_path / "secret.md").write_text("private")
    (folder / "drawings/link.dxf").symlink_to(tmp_path / "secret.md")
    (folder / "drawings/.hidden").write_text("x")
    assert [d["path"] for d in kept_projects.read(folder)["docs"]] == ["DESIGN.md", "drawings/arm.dxf", "drawings/base.dxf"]


@pytest.mark.parametrize("part, words", [
    ({"unit_ntd": 5}, "not what kind"), ({"price": "shop"}, "gives none"), ({"unit_ntd": 5, "price": "shop"}, "needs its 'link'"),
    ({"unit_ntd": 5, "price": "used", "link": "https://a.b/c", "seen_on": "yesterday"}, "must be a day"), ({"unit_ntd": 5, "price": "guess"}, "must be shop"),
    ({"unit_ntd": -5, "price": "estimate"}, "0 or more"), ({"from": "salvage"}, "from what"), ({"from": "found"}, "buy, own or salvage"),
    ({"qty": 0}, "more than 0"), ({"link": "javascript:alert(1)"}, "web address")])
def test_a_part_says_where_it_comes_from_and_what_kind_of_price_it_has(client, folder, part, words):
    _write(folder, parts=[{"name": "Bolt", "qty": 1, "from": "buy", **part}])
    said = _problems(client, folder)
    assert any(words in p for p in said) and all("number 1 (Bolt)" in p for p in said), said


@pytest.mark.parametrize("changed, words", [
    ({"tests": [{"says": "a", "result": "failed"}]}, "failed and not how"), ({"tests": [{"says": "a", "result": "ok"}]}, "passed, failed or not_tested"),
    ({"tests": [{"says": "a", "result": "passed", "how": "trust me"}]}, "simulated, calculated, read or by hand"),
    ({"reviews": []}, "no review is listed"), ({"reviews": [{"by": "x", "on": "2026-12-24", "verdict": "y", "found": 1, "fixed": 2}]}, "more was fixed"),
    ({"open": [{"says": "a"}]}, "true or false"), ({"standing": None}, "'standing' is missing"), ({"schema": "v0"}, "'schema' must be"),
    ({"slug": "Desk Lamp"}, "'slug' may hold"), ({"goal": "lamp"}, "'goal' must say"), ({"parts": {"a": 1}}, "'parts' must be a list"),
    ({"steps": ["cut"]}, "steps, number 1: must be an object"), ({"models": [{"path": "DESIGN.md", "name": "x"}]}, "must be one of .step"),
    ({"steps": [{"title": "a", "text": "b", "picture": "cad/lamp.glb"}]}, "must be one of .png")])
def test_a_project_that_says_too_little_or_too_much_is_refused(client, folder, changed, words):
    _write(folder, **changed)
    assert any(words in p for p in _problems(client, folder))


def test_a_folder_without_a_readable_project_is_refused(client, folder, tmp_path):
    assert "no folder" in _problems(client, tmp_path / "nowhere")[0]
    (folder / "project.json").write_text("{half")
    assert "not readable JSON" in _problems(client, folder)[0]
    (folder / "project.json").unlink()
    assert "has no project.json" in _problems(client, folder)[0]
    assert client.post("/v1/builds/keep", json={"folder": "lamp"}).status_code == 422


def test_the_list_puts_running_first_and_old_failures_last_and_folds_them():
    now = time.time()
    rows = [{"id": "failed today", "state": "done", "started_at": now - 60, "finished_at": now - 50, "result": {"ok": False}},
            {"id": "old failure", "state": "done", "started_at": now - 9e5, "finished_at": now - 9e5, "result": {"ok": False}},
            {"id": "old pass", "state": "done", "started_at": now - 9e6, "finished_at": now - 9e6, "result": {"ok": True}},
            {"id": "old kept", "kept": True, "state": "done", "started_at": now - 9e7, "finished_at": now - 9e7, "result": None},
            {"id": "running", "state": "running", "started_at": now - 9e4}]
    ordered = kept_projects.in_order(rows)
    assert [r["id"] for r in ordered] == ["running", "failed today", "old pass", "old kept", "old failure"]
    assert [r["id"] for r in ordered if kept_projects.folded(r)] == ["old failure"]


def test_a_new_version_starts_from_the_kept_design(client, folder, monkeypatch):
    from hardware_splicer import machine_agent_loop as al, prompt_to_job as ptj

    monkeypatch.setattr(al, "run_suite", lambda job, design, only=None: {"ok": True, "failures": [], "report": {}})
    monkeypatch.setattr(ptj, "verify_suite_catches_faults", lambda *a: {"ok": True, "caught": 1, "total": 1})
    seen = {}

    def look(ws, prompt):
        seen["brief"] = (ws / "brief.md").read_text()
        return {"ok": True, "seconds": 1, "said": ""}

    kept = kept_projects.keep(folder)
    asked = client.get(f"/v1/builds/{kept['id']}").json()["request"]
    assert asked["have"] == [{"name": "old scanner", "condition": "glass cracked"}]
    state = builds.start({**asked, "goal": "Make me a desk lamp, brighter.", "after": kept["id"]}, reader=lambda t: {"ran": True, "facts": []}, designer=look, wait=True)
    assert state["after"] == kept["id"]
    for words in ("Desk lamp from a scanner", "not tested: Lights the desk", "2 x Adapter, buy, NT$120 each (shop)", "Take out the light bar", "Which adapter plug"):
        assert words in seen["brief"], words


def test_a_kept_design_is_not_judged_by_a_suite_it_never_had(client, folder):
    with pytest.raises(builds.BuildError):
        builds.recheck(kept_projects.keep(folder)["id"])


def test_the_command_says_what_is_wrong_and_keeps_what_is_right(client, folder, capsys):
    assert kept_projects.main(["check", str(folder)]) == 0 and "ready to keep as desk-lamp" in capsys.readouterr().out
    assert not kept_projects.kept()
    assert kept_projects.main(["keep", str(folder)]) == 0 and "kept as version 1" in capsys.readouterr().out
    assert kept_projects.main(["keep", str(folder)]) == 0 and "nothing changed since version 1" in capsys.readouterr().out
    _write(folder, goal=None)
    assert kept_projects.main(["keep", str(folder)]) == 1 and "- the project: 'goal' is missing" in capsys.readouterr().out


def test_an_old_line_does_not_say_that_the_budget_holds(folder):
    doc = json.loads((folder / "project.json").read_text())
    (folder / "project.json").write_text(json.dumps({**doc, "tests": [*doc.get("tests", []), {"says": kept_projects.PARTS_ONCE, "result": "passed", "how": "calculated"}]}), encoding="utf-8")
    says = [t["says"] for t in kept_projects.view(kept_projects.keep(folder))["tests"]]
    assert kept_projects.PARTS_ALONE in says and kept_projects.PARTS_ONCE not in says


def test_a_sum_without_delivery_says_so():
    """A turntable stood at NT$699 under a budget of 700. With nine parcels it costs about 1,240, and only its guide said it."""
    row = lambda name, ntd, **more: {"name": name, "qty": 1, "from": "buy", "unit_ntd": ntd, "price": "shop", **more}  # noqa: E731
    assert kept_projects.cost([row("Motor", 71)])["delivery_ntd"] is None
    assert kept_projects.cost([row("Motor", 71), row("Delivery from nine sellers", 540)])["delivery_ntd"] == 540
    assert kept_projects.cost([row("Motor", 71), row("Two parcels from two sellers", 140)])["delivery_ntd"] == 140
    assert kept_projects.cost([row("Motor", 71), row("What the post takes", 60, delivery=True)])["delivery_ntd"] == 60


def _job(folder, tests="raise SystemExit('never run from here')\n"):
    """The lamp as a job of HS: its design one folder further in, and beside it what HS asked, tested and read."""
    for rel, said in {"design/machine.json": '{"bom": []}', "design/cad/lamp.parts.json": '{"parts": []}', "design/stage.glb": "glb", "design/.view/seen.glb": "no", "acceptance.py": tests, "function_spec.json": '{"rules": []}', "rules.json": "{}",
                      "price_answers.json": "{}", "owned.json": '{"things": []}', "playback.json": "{}", "reviews/R1/review.json": "{}", "reviews/R1/pack/big.txt": "no", "job_log.jsonl": "{}"}.items():
        (folder / rel).parent.mkdir(parents=True, exist_ok=True)
        (folder / rel).write_text(said)
    return folder


def test_keeping_a_job_takes_its_tests_rules_answers_readings_and_run(client, folder):
    first = kept_projects.keep(_job(folder))
    home = Path(first["job_dir"])
    assert kept_projects.beside(home) == ["acceptance.py", "function_spec.json", "rules.json", "price_answers.json", "owned.json", "playback.json", "reviews/R1/review.json"]
    assert {"design/machine.json", "design/cad/lamp.parts.json", "design/stage.glb"} <= {p.relative_to(home / "design").as_posix() for p in (home / "design").rglob("*") if p.is_file()}
    assert client.post(f"/v1/builds/{first['id']}/measured", json={"values": [{"owned": "own-1", "what": "x", "value": 1}]}).status_code == 422
    assert not list(home.rglob("seen.glb")) and not list(home.rglob("big.txt")) and not list(home.rglob("scratch.txt"))
    assert kept_projects.keep(folder)["unchanged"] and len(kept_projects.kept()) == 1
    (folder / "rules.json").write_text('{"main_job": "light"}')
    assert kept_projects.keep(folder)["version"] == 2  # the same design with other rules is not the same project


def test_a_version_kept_before_its_tests_were_kept_is_still_the_same_to_the_last_byte(client, folder):
    old = kept_projects.keep(folder)
    (Path(old["job_dir"]) / "playback.json").write_text("{}")  # laid beside it later
    assert kept_projects.restore(old["id"]) == {**old, "unchanged": True}
    second = kept_projects.keep(_job(folder))
    assert second["version"] == 2 and builds.receipts().get(old["id"])["digest"] == old["digest"]
    back = kept_projects.restore(old["id"])
    assert back["version"] == 3 and kept_projects.beside(Path(back["job_dir"])) == ["playback.json"]


MACHINE = {"bom": [{"part_number": "BAR-1", "item": "Light bar", "qty": 1, "origin": "salvaged", "donor": "old scanner"}, {"part_number": "PSU-1", "item": "Adapter", "qty": 2, "unit_price_ntd": 120, "source": "https://www.ruten.com.tw/item/show?21407167816272"},
                   {"part_number": "TAPE-1", "item": "Tape", "qty": 1, "unit_price_ntd": 30, "price_basis": "estimate", "estimate_why": "a roll"}]}


def test_a_job_has_one_parts_list_and_one_sum_with_its_delivery(client, folder):
    _write(folder, parts=[])
    _job(folder)
    (folder / "design/machine.json").write_text(json.dumps(MACHINE))
    (folder / "splice.json").write_text(json.dumps({"links": {"lid": "Adapter"}, "joins": [{"a": "Light bar", "b": "Adapter", "state": "fits"}]}))
    kept = client.post("/v1/builds/keep", json={"folder": str(folder)}).json()
    made = client.get(f"/v1/builds/{kept['id']}/made").json()
    assert [(p["number"], p["name"], p["qty"], p["from"], p.get("unit_ntd")) for p in made["project"]["parts"]] == [("BAR-1", "Light bar", 1, "salvage", None), ("PSU-1", "Adapter", 2, "buy", 120), ("TAPE-1", "Tape", 1, "buy", 30)]
    cost, bill = made["project"]["cost"], made["parts"]["bill"]
    assert cost["total_ntd"] == bill["total_ntd"] == 270 + cost["delivery_ntd"] and cost["delivery_ntd"] == 60 and cost["delivery_estimated"] == 1 and "other" not in cost
    assert next(r for r in client.get("/v1/builds").json()["builds"] if r["id"] == kept["id"])["cost_ntd"] == 330
    record = client.get(f"/v1/builds/{kept['id']}/splice").json()
    assert record["schema"].endswith("v2") and record["links"] == {"lid": "PSU-1"} and record["joins"][0]["lines"] == ["BAR-1", "PSU-1"]
    assert kept_projects.keep(folder)["unchanged"]  # the folder has the names still, and the kept one the numbers


def test_a_version_with_two_lists_that_differ_says_so_and_goes_by_its_own_page(client, folder):
    _job(folder)
    (folder / "design/machine.json").write_text(json.dumps(MACHINE))
    p = kept_projects.view(kept_projects.keep(folder))
    assert p["cost"]["total_ntd"] == 270 and p["cost"]["other"] == {"lines": 3, "total_ntd": 270} and len(p["parts"]) == 4  # four lines on the page, three in the design
    assert [r.get("number") for r in p["parts"]] == ["BAR-1", "PSU-1", None, None]


def test_the_number_of_a_line_stands_once(client, folder):
    _write(folder, parts=[{"name": "A", "number": "X-1", "qty": 1, "from": "buy"}, {"name": "B", "number": "X-1", "qty": 1, "from": "buy"}])
    assert any("X-1" in p for p in _problems(client, folder))
