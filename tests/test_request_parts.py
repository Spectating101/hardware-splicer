"""From the words of a request to the parts of the old devices: used, stays, out, open, or not said; never more than the words give."""
import json
from pathlib import Path

import pytest

from hardware_splicer import builds, idea_reader, request_parts, splice_joins, splice_record

PHONE, LAPTOP = "Xiaomi 11 Lite 5G", "ThinkPad T440"


READ = json.loads((Path(__file__).parent / "fixtures/request_parts_readings.json").read_text(encoding="utf-8"))["rows"]


def owned_of(goal, *have):
    return builds.owned_things([h if isinstance(h, dict) else {"name": h, "condition": ""} for h in have], goal)


@pytest.mark.parametrize("row", READ, ids=[r["goal"][:40] for r in READ])
def test_what_a_real_reading_says_of_the_parts(row):
    owned = owned_of(row["goal"], *row["have"])
    got = [d for d in request_parts.read(owned, row["goal"], request_parts.held(row["answer"], owned, row["goal"])) if d["map"]]
    for d, right in zip(got, row["right"]):
        assert all(m["says"] and m["by"] and (m.get("quote") or m["state"] == "stays") for m in d["modules"])
        said = {m["module"]: m["state"] for m in d["modules"]}
        assert not {m: said.get(m, "not said") for m, ok in right.items() if said.get(m, "not said") not in ok}
        assert not {m: s for m, s in said.items() if m not in right and s != "stays"}


@pytest.mark.parametrize("goal, thing", [("Use my old laptop as a digital photo frame. The keyboard is broken.", LAPTOP), ("把電鑽的馬達拆下來做一台小風扇", "牧田充電電鑽"), ("Turn it into a security camera", "dead " + PHONE)])
def test_before_anybody_has_read_the_request_nothing_is_said(goal, thing):
    assert request_parts.read(owned_of(goal, thing), goal)[0]["modules"] == []
    got = builds.reading(goal, [thing])["splice"]
    assert got["devices"][0]["map"] and not got["devices"][0]["modules"] and "not read" in got["by"]


def test_what_a_model_answers_counts_only_with_a_module_of_the_map_and_the_persons_words():
    goal = "Make something to watch the birds with the old phone."
    owned = owned_of(goal, {"name": PHONE, "condition": "cracked screen"})
    rows = [{"device": "own-1", "used": [{"part": "rear_cameras", "quote": "to watch the birds"}, {"part": "telescope", "quote": "to watch the birds"}, "display"], "out": [{"part": "battery", "quote": "it must be light"}],
             "broken": [{"part": "display", "quote": "cracked screen"}]}, {"device": "own-2", "used": [{"part": "display", "quote": "old phone"}]}, {"device": ["own-1"]}, "nonsense"]
    kept = request_parts.held(rows, owned, goal)
    assert [(r["module"], r["is"]) for r in kept] == [("rear_cameras", "used"), ("display", "broken")]
    got = {m["module"]: m for m in request_parts.read(owned, goal, kept)[0]["modules"]}
    assert got["rear_cameras"]["by"] == "reading" and got["main_board"]["state"] == "stays" and got["display"]["state"] == "open" and got["display"]["broken"] and "battery" not in got


def test_two_words_that_do_not_agree_leave_the_part_open():
    goal = "Use the rail. Throw the rail away."
    owned = owned_of(goal, "Epson inkjet printer")
    row = lambda **k: request_parts.read(owned, goal, request_parts.held([{"device": "own-1", **{n: [{"part": "carriage_axis", "quote": q}] for n, q in k.items()}}], owned, goal))[0]["modules"][0]  # noqa: E731
    assert row(used="Use the rail", out="Throw the rail away")["state"] == "open" and row(used="the rail", either="rail")["state"] == "open"
    kept_before = [{"id": "own-1", "module": "carriage_axis", "state": "used", "quote": "the rail"}]
    assert request_parts.read(owned, goal, kept_before)[0]["modules"][0]["state"] == "used"
    assert row(used="the rail", broken="rail")["state"] == "used" and row(out="Throw the rail away", broken="rail")["state"] == "out"


def test_what_the_tests_hold_the_design_to_is_not_read_away():
    """The limits of the battery contacts are held because the battery goes; a reading that calls it used makes it open, not used."""
    goal = "Run the phone without its battery."
    owned = owned_of(goal, PHONE)
    before = request_parts.read(owned, goal)[0]["modules"]
    assert [(m["module"], m["state"], m["by"], m["quote"]) for m in before] == [("battery", "out", "rule", "without its battery")]
    got = request_parts.read(owned, goal, request_parts.held([{"device": "own-1", "used": [{"part": "battery", "quote": "its battery"}]}], owned, goal))[0]["modules"]
    assert next(m for m in got if m["module"] == "battery")["state"] == "open"


def test_the_reading_of_the_request_is_asked_in_the_same_call_only_where_hs_has_a_map():
    seen = []
    reply = json.dumps({"title": "t", "understood": "u", "verdict": "as_asked", "lines": [{"en": "It runs.", "says": "It runs."}], "inside": [{"device": "own-1"}]})
    goal = "Make something nice out of it"
    asks = request_parts.question(owned_of(goal, PHONE))
    assert idea_reader.read(goal, PHONE, inside=asks, ask=lambda p: seen.append(p) or reply)["inside"] == [{"device": "own-1"}]
    assert '"inside": [{"device"' in seen[0] and "rear_cameras (Rear cameras)" in seen[0]
    assert "inside" not in idea_reader.read(goal, "", ask=lambda p: seen.append(p) or reply) and '"inside"' not in seen[1]
    assert request_parts.question(owned_of(goal, "a wooden chair")) == ""


def test_the_reading_reaches_the_joins():
    row = READ[0]
    owned = owned_of(row["goal"], *row["have"])
    record = splice_record.checked({"devices": request_parts.read(owned, row["goal"], request_parts.held(row["answer"], owned, row["goal"]))})
    power = next(n for n in splice_joins.look(record, row["have"])["needs"] if n["what"] == "power" and n["module"] == "main_board")
    adapter = next(s for s in power["sources"] if s["name"] == "12 V 3 A adapter")
    assert adapter["state"] == "refused" and "Step-down" in adapter["missing"]["name"]


def test_a_dead_battery_is_no_supply_and_one_nobody_spoke_of_does_not_fit_yet():
    goal, have = "Use my old laptop as a digital photo frame.", [{"name": LAPTOP, "condition": ""}, {"name": PHONE, "condition": "dead battery"}]
    owned = owned_of(goal, *have)
    def batteries(phone):  # noqa: E306
        rows = request_parts.held([{"device": "own-1", "used": [{"part": "main_board", "quote": "laptop"}]}, {"device": "own-2", **phone}], owned, goal)
        got = splice_joins.look(splice_record.checked({"devices": request_parts.read(owned, goal, rows)}), have)
        return [s for n in got["needs"] for s in n["sources"] if "attery" in s["name"] and s["device"] == PHONE]
    assert batteries({}) and all(s["state"] != "fits" for s in batteries({}))
    assert not batteries({"broken": [{"part": "battery", "quote": "dead battery"}]})


def test_what_a_person_changed_stays_and_what_hs_said_before_goes(tmp_path):
    row = lambda module, state: {"module": module, "state": state, "says": "x", "by": "rule"}  # noqa: E731
    record = lambda *rows: {"by": request_parts.BY, "devices": [{"name": "p", "id": "own-1", "map": "m", "modules": list(rows)}]}  # noqa: E731
    states = lambda got: {m["module"]: m.get("state") for m in got["devices"][0]["modules"]}  # noqa: E731
    splice_record.fill(tmp_path, record(row("a", "used"), row("b", "used"), row("c", "used")))
    now = splice_record.load(tmp_path)
    now["devices"][0]["modules"][0]["state"] = "out"
    del now["devices"][0]["modules"][2]["state"]  # held at "not said"
    now["made"] = [{"name": "bracket"}]
    splice_record.save(tmp_path, now)
    got = splice_record.fill(tmp_path, record(row("a", "used"), row("c", "out"), row("d", "used")))
    assert states(got) == {"a": "out", "c": None, "d": "used"} and got["made"] == [{"name": "bracket"}]


def test_a_build_says_its_parts_before_and_after_the_request_is_read(tmp_path, monkeypatch):
    monkeypatch.setenv("HARDWARE_SPLICER_STATE_DIR", str(tmp_path))
    goal, seen = "Make something to watch the birds with the old phone, no battery.", {}

    def idea_of(goal, have):
        job = next(p for p in builds.root().iterdir() if p.name != "receipts")
        seen["before"] = {m["module"]: m["state"] for m in splice_record.load(job)["devices"][0]["modules"]}
        seen["asked"] = request_parts.ASKED.get()
        return {"ran": True, "lines": [{"id": "a1", "en": "x", "says": "x", "from": "assumed"}], "questions": [{"id": "q1", "ask": "?", "suggest": "y", "en": "y", "options": []}],
                "inside": [{"device": "own-1", "used": [{"part": "rear_cameras", "quote": "watch the birds"}]}]}
    state = builds.start({"goal": goal, "have": [PHONE]}, idea_of=idea_of, reader=lambda t: {"ran": False}, wait=True)
    assert seen["before"] == {"battery": "out"} and "rear_cameras" in seen["asked"] and "inside" not in state["idea"]
    got = {m["module"]: m["state"] for m in splice_record.load(builds.Path(state["job_dir"]))["devices"][0]["modules"]}
    assert got == {"battery": "out", "rear_cameras": "used", "main_board": "stays"}
    assert splice_joins.look(splice_record.load(builds.Path(state["job_dir"])))["needs"]
