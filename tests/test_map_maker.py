"""HS has a device looked up: a fresh Claude writes the map, HS holds it to the form, opens the pages again and keeps the mark on it. No model and no web here."""
from __future__ import annotations

import copy
import json

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from hardware_splicer import builds, claude_designer, map_maker, splice_ask, splice_facts, splice_lines, splice_map
from hardware_splicer.splice_map_api import create_splice_map_router

NAME = "Casio XJ-F20XN"


@pytest.fixture(autouse=True)
def state(tmp_path, monkeypatch):
    monkeypatch.setenv("HARDWARE_SPLICER_STATE_DIR", str(tmp_path / "state"))
    splice_map.maps.cache_clear()
    yield tmp_path
    splice_map.maps.cache_clear()


def _map():
    m = copy.deepcopy(splice_map.read(splice_map.DATA / "wifi-router.json"))
    m.update(id="casio-xj-f20xn", name="Projector", covers="this projector only")
    m["examined"][0]["model"] = NAME
    # the shipped map rests many claims on one piece of reasoning, which would go back; here each claim gets its own
    text, n = json.dumps({k: m[k] for k in ("modules", "without", "splices", "hazards")}), 0
    for ref in [k for k, e in m["evidence"].items() if e["kind"] == "inferred"]:
        while f'"{ref}"' in text:
            n += 1
            m["evidence"][f"r{n}"] = dict(m["evidence"][ref])
            text = text.replace(f'"{ref}"', f'"r{n}"', 1)
        del m["evidence"][ref]
    return {**m, **json.loads(text)}


def _claude(*maps):
    asked = []

    def ask(room, prompt):
        asked.append(prompt)
        got = maps[min(len(asked), len(maps)) - 1]
        if got is not None:
            (room / map_maker.FILE).write_text(json.dumps(got), encoding="utf-8")
        return {"ok": True, "said": "done", "error": None}
    ask.asked = asked
    return ask


OPENS = lambda url: ("opens", "")  # noqa: E731


def test_a_made_map_is_used_like_the_others_and_keeps_its_mark():
    got = map_maker.make(NAME, ask=_claude(_map()), opener=OPENS)
    assert got["id"] == "casio-xj-f20xn" and list(splice_map.maps())[-1] == got["id"]
    m = splice_map.maps()[got["id"]]
    assert "not checked by a person" in m["name"] and m["for_name"] == NAME and m["kind"] == "projector"
    found = builds.salvage([NAME])[0]
    assert found["match"]["map"] == got["id"] and "made by HS" in found["match"]["made_by"]
    assert splice_ask.answer({"ask": f"What is in a {NAME}?"})["device"] == got["id"] and splice_ask.device_id("casio xj-f20xn, used") == got["id"]
    assert "Made by HS" in splice_lines.brief(got["id"])
    owned = builds.owned_things([{"name": NAME, "condition": ""}], f"Use my {NAME} as an event light.")
    assert "not checked by a person" in splice_facts.section(owned) and owned["things"][0]["donor"] == got["id"]
    # it holds for its model, not for the kind
    assert builds.match_donor("Casio XJ-A142") is None and builds.match_donor("Epson EB-X05") is None


def test_what_breaks_the_form_goes_back_and_is_not_used_when_it_stays_broken():
    bad = _map()
    bad["modules"][0]["evidence"] = ["e999"]
    ask = _claude(bad, _map())
    map_maker.make(NAME, ask=ask, opener=OPENS)
    assert len(ask.asked) == 2 and "e999" in ask.asked[1]
    (splice_map.made_folder() / "casio-xj-f20xn.json").unlink()
    with pytest.raises(RuntimeError, match="not used"):
        map_maker.make(NAME, ask=_claude(bad), opener=OPENS)
    assert "casio-xj-f20xn" not in splice_map.maps()


def test_a_page_that_does_not_open_lowers_its_claim_and_one_that_does_not_name_the_model_is_noted():
    m = _map()
    maker = [k for k, e in m["evidence"].items() if e["kind"] == "maker" and e.get("url")]
    m["evidence"][maker[1]]["model"] = NAME
    first, second = m["evidence"][maker[0]]["url"], m["evidence"][maker[1]]["url"]
    got = map_maker.make(NAME, ask=_claude(m), opener=lambda url: ("refuses HS", "") if url == first else ("opens", "another device entirely " * 40 if url == second else ""))
    kept = splice_map.maps()[got["id"]]["evidence"]
    assert kept[maker[0]]["kind"] == "reported" and "could not open" in kept[maker[0]]["says"]
    assert kept[maker[1]]["kind"] == "maker" and "did not find the name" in kept[maker[1]]["says"]
    assert got["claims_lowered"] >= 1 and got["links"]["do_not_name_it"]


def test_a_manual_shown_page_by_page_names_its_models_on_the_first():
    m = {"evidence": {f"e{i}": {"kind": "maker", "says": "x", "model": NAME, "url": f"https://manuals.example/casio/guide/page-{i}.html"} for i in (1, 9)}}
    page = lambda url: ("opens", ("XJ-F20XN and others " if url.endswith("-1.html") else "commands ") * 60)  # noqa: E731
    assert [r["note"] for r in map_maker.look_again(m, page)] == ["", ""]
    assert "does not name" in map_maker.look_again({"evidence": {"e9": m["evidence"]["e9"]}}, page)[0]["note"]


def test_one_reasoning_behind_a_dozen_claims_goes_back():
    m = _map()
    m["evidence"]["i99"] = {"kind": "inferred", "says": "because"}
    for x in m["modules"]:
        x["evidence"] = ["i99"]
    assert any("i99" in p and "one piece of reasoning" in p for p in map_maker.catch_alls(m))


def test_a_page_that_is_gone_goes_back_first():
    m = _map()
    url = next(e["url"] for e in m["evidence"].values() if e.get("url"))
    ask = _claude(m)
    got = map_maker.make(NAME, ask=ask, opener=lambda u: ("gone", "") if u == url else ("opens", ""))
    assert len(ask.asked) == map_maker.ROUNDS and "404" in ask.asked[1] and [r for r in got["links"]["not_opened"] if r["is"] == "gone"]


@pytest.mark.parametrize("name, why", [("Xiaomi", "what Xiaomi is"), ("Casio projector", "names no model"), ("Xiaomi 11 Lite 5G", "has a map of this already")])
def test_nothing_is_looked_up_that_hs_cannot_name_or_has(name, why):
    with pytest.raises(RuntimeError, match=why):
        map_maker.make(name, ask=_claude(None), opener=OPENS)


def test_the_owners_switch_and_floor_hold(monkeypatch):
    monkeypatch.setattr(claude_designer, "why_not", lambda: "Claude is switched off here.")
    with pytest.raises(RuntimeError, match="switched off"):
        map_maker.make(NAME)
    app = FastAPI()
    app.include_router(create_splice_map_router())
    client = TestClient(app)
    assert client.post("/v1/splice-maps/making", json={"name": NAME}).status_code == 409
    said = client.get("/v1/splice-maps/making", params={"name": NAME}).json()
    assert said["claude"] == "Claude is switched off here." and said["going"] is None and said["made"] is None


def test_how_far_it_is_and_why_it_ended(monkeypatch):
    monkeypatch.setattr(claude_designer, "why_not", lambda: "")
    done = map_maker.start(NAME, wait_s=20, ask=_claude(_map()), opener=OPENS)
    assert done["going"] is None and done["made"]["id"] == "casio-xj-f20xn" and "a map with" in map_maker.say(done)[0]
    failed = map_maker.start("Epson EB-X05", wait_s=20, ask=_claude(None), opener=OPENS)
    assert "it was not written" in failed["failed"] and failed["made"] is None


def test_a_file_that_lost_its_mark_or_the_open_web_is_not_used():
    folder = splice_map.made_folder()
    folder.mkdir(parents=True)
    (folder / "casio-xj-f20xn.json").write_text(json.dumps(_map()), encoding="utf-8")
    assert "casio-xj-f20xn" not in splice_map.maps()
    assert map_maker.open_page("http://127.0.0.1/x")[0] == "not the open web" and map_maker.open_page("file:///etc/passwd")[0] == "not the open web"
