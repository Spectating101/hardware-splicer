import json
from pathlib import Path

from fastapi import FastAPI
from fastapi.testclient import TestClient

from hardware_splicer import project_scene_api as scenes
from hardware_splicer.solidcraft_workspace import digest, mount_editor, VERSION, ENV

SCENE = "ender3-penplotter-digital"
URL = f"/v1/scenes/{SCENE}/v1/solidcraft"


def setup(tmp_path, monkeypatch):
    monkeypatch.setenv(ENV, str(tmp_path))
    (tmp_path / "web").mkdir()
    (tmp_path / "web/index.html").write_text("trusted upstream editor")
    dest = tmp_path / "scenes" / SCENE / "v1"
    dest.mkdir(parents=True)
    (dest / "design.json").write_text('{"scratch": true}')
    receipt = dict(version=VERSION, scene_id=SCENE, revision="v1",
                   step_sha256=digest(scenes._scene_asset_path(SCENE, "v1", "step")),
                   parts_sha256=digest(scenes._scene_asset_path(SCENE, "v1", "parts")),
                   document_sha256=digest(dest / "design.json"))
    (dest / "receipt.json").write_text(json.dumps(receipt))
    app = FastAPI()
    app.include_router(scenes.project_scene_router)
    mount_editor(app)
    return TestClient(app), dest


def test_opt_in_document_and_read_only(tmp_path, monkeypatch):
    client, dest = setup(tmp_path, monkeypatch)
    body = client.get(URL).json()
    assert body["scene_id"] == SCENE and body["revision"] == "v1"
    assert body["document"] == '{"scratch": true}'
    assert any(p["part_id"] == "pen-clamp" for p in body["parts"])
    assert client.get("/solidcraft/").text == "trusted upstream editor"
    assert client.post(URL, json={}).status_code == 405
    assert client.get(f"/v1/scenes/{SCENE}/missing/solidcraft").status_code == 404
    assert client.get("/v1/scenes/unknown/v1/solidcraft").status_code == 404
    (dest / "design.json").write_text('{"changed": true}')
    assert client.get(URL).status_code == 404


def test_disabled_and_stale_receipt(tmp_path, monkeypatch):
    client, dest = setup(tmp_path, monkeypatch)
    receipt = json.loads((dest / "receipt.json").read_text())
    receipt["parts_sha256"] = "wrong"
    (dest / "receipt.json").write_text(json.dumps(receipt))
    assert client.get(URL).status_code == 404
    monkeypatch.delenv(ENV)
    assert client.get(URL).status_code == 404


def test_symlink_document_is_refused(tmp_path, monkeypatch):
    client, dest = setup(tmp_path, monkeypatch)
    external = tmp_path / "outside.json"
    external.write_text((dest / "design.json").read_text())
    (dest / "design.json").unlink()
    (dest / "design.json").symlink_to(external)
    assert client.get(URL).status_code == 404
