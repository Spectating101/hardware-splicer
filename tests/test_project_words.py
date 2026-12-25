"""An assistant that is asked about a project is given what its files say, within limits, and nothing of where they lie."""
from __future__ import annotations

import json

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from hardware_splicer import bench_api, builds, project_words as pw, salvage_judge
from hardware_splicer.builds_api import create_builds_router

BUILD = "0123456789ab"


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("HARDWARE_SPLICER_STATE_DIR", str(tmp_path / "state"))
    monkeypatch.setenv("HARDWARE_SPLICER_AUTOSTART", "0")
    monkeypatch.setenv("HARDWARE_SPLICER_ALLOWANCE", "")
    design = builds.root() / BUILD / "design"
    design.mkdir(parents=True)
    (design / "machine.json").write_text(json.dumps({"summary": "a box", "bom": [{"item": "XL4015 converter", "qty": 1, "mass_g": 22}]}))
    (design / "assembly.md").write_text("Set 4.05 V. The file is /home/somebody/secret-place/design/a.step, ask me@example.com.\n" + "x" * 30_000)
    (design / "box.ino").write_text("const float TRIP_V = 4.2;")
    (design / "keys.txt").write_text('api_key = "abcdefgh12345678"')
    (design / "box.step").write_text("ISO-10303-21;")
    import os
    journal = builds.receipts()
    os.close(journal.begin({"id": BUILD, "kind": "build", "state": "done", "stage": "finished", "title": "Box", "job_dir": str(design.parent), "request": {}, "turns": [], "result": None}))
    app = FastAPI()
    app.include_router(create_builds_router())
    app.include_router(bench_api.create_bench_router())
    return TestClient(app)


def test_the_words_of_the_files_and_not_their_places(client):
    got = client.get(f"/v1/builds/{BUILD}/words").json()
    assert got["given"][:3] == ["design/machine.json", "design/assembly.md", "design/box.ino"] and got["cut"] == ["design/assembly.md"]
    assert set(got["left_out"]) == {"design/box.step", "design/keys.txt"}
    assert "XL4015 converter" in got["text"] and "TRIP_V = 4.2" in got["text"] and "a.step" in got["text"]
    for private in ("/home/", "somebody", "secret-place", "me@example.com", "abcdefgh12345678", "mass_g"):
        assert private not in got["text"]
    assert len(got["text"]) < pw.MOST


def test_a_question_goes_with_them(client, monkeypatch):
    asked = []
    monkeypatch.setattr(bench_api, "_web_reader", lambda: ("web-neon:b", None))
    monkeypatch.setattr(salvage_judge, "gemini_ask", lambda *a, **k: lambda prompt: asked.append(prompt) or {"text": "4.2 V"})
    assert client.post("/v1/bench/ai-assist", json={"question": "When does it trip?", "build": BUILD, "context": {"project": "Box"}}).json()["ok"]
    assert "TRIP_V = 4.2" in asked[0] and "/home/" not in asked[0]
    client.post("/v1/bench/ai-assist", json={"question": "And without a project?", "build": "../../etc"})
    assert "What the project's files say" not in asked[1]
