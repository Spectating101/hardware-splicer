"""What second readers found stands with the very version it is about, whatever became of the run, and "nobody has read it" is said only when it is true."""
from __future__ import annotations

import json
import shutil
import time

import pytest

from hardware_splicer import agent_job, not_finished as nf, second_reading as sr

FIRST = """Blocking: 3

The checks HS ran all pass. But three things do not hold.

## Blocking

1. **The box links to an underwear box.** `machine.json:211` says so.

2. **The relay may ignore the switch.** The jumper is never set.
   1. a point under it
   2. another

3. **The plug gets 3.58 V at 3 A, not 4.0 V** (machine.json:4, assembly.md:6). The relay contact is 100 milliohm.

## Polish

1. The feet are small.
"""
SECOND = "**Blocking: 1**\n\n**1. At 3 A the plug only gets 3.6 V in place of 4.0 V.**\n- The contact.\n\n**2. not counted**\n\nEarlier 1: mended, the box is another one now\nEarlier 2: still there\n"


def _design(job, text):
    (job / "design").mkdir(parents=True, exist_ok=True)
    (job / "design/machine.json").write_text(json.dumps({"name": text, "bom": []}))


def _state(job, **more):
    return {"id": "0123456789ab", "kind": "build", "state": "done", "stage": "stopped", "job_dir": str(job), "result": None, "request": {}, **more}


@pytest.fixture(autouse=True)
def away(tmp_path, monkeypatch):
    monkeypatch.setenv("HARDWARE_SPLICER_STATE_DIR", str(tmp_path / "state"))


def test_faults_are_read_out_in_plain_sentences():
    assert [f["says"] for f in sr.faults_in(FIRST)] == ["The box links to an underwear box.", "The relay may ignore the switch.", "The plug gets 3.58 V at 3 A, not 4.0 V."]
    assert "another" in sr.faults_in(FIRST)[1]["more"] and "Polish" not in sr.faults_in(FIRST)[2]["more"]
    assert [f["says"] for f in sr.faults_in(SECOND)] == ["At 3 A the plug only gets 3.6 V in place of 4.0 V."]


def test_nobody_has_read_it_only_when_that_is_true(tmp_path):
    _design(tmp_path, "one")
    assert sr.of(_state(tmp_path))["says"].startswith("Nobody has read this design a second time")
    sr.record(tmp_path, tmp_path, "Gemini Neon", "Not read: no answer. No verdict.")
    got = sr.of(_state(tmp_path))
    assert got["readings"] == 0 and got["tried"] and "gave no verdict" in got["says"] and got["known"] is None


def test_the_readings_stand_with_the_version_a_person_looks_at(tmp_path):
    """A stopped run hands over the best version, not the last: the faults named are those of that version (24 Dec 2026: read three times, and the page said nobody had)."""
    _design(tmp_path, "one")
    sr.record(tmp_path, tmp_path, "a fresh Claude", FIRST)
    one = sr.of(_state(tmp_path))
    assert (one["readings"], one["of_this"], one["known"], one["line"]) == (1, True, 3, "3 serious faults known")
    _design(tmp_path, "two")
    changed = sr.of(_state(tmp_path))
    assert changed["changed_since"] and changed["known"] == 3 and "nobody has read this version" in changed["says"]
    assert "Earlier 1" in sr.ask_again(tmp_path) and "3. The plug gets 3.58 V" in sr.ask_again(tmp_path)
    sr.record(tmp_path, tmp_path, "a fresh Claude", SECOND)
    two = sr.of(_state(tmp_path))
    assert two["readings"] == 2 and two["known"] == 1 and {e["says"][:9]: e["is"] for e in two["earlier"]} == {"The box l": "mended", "The relay": "still there", "The plug ": "still there"}
    assert "1 is mended according to a later reader" in two["says"]
    _design(tmp_path, "one")
    back = sr.of(_state(tmp_path))
    assert back["known"] == 3 and back["of_this"] and "not the version that was read last" in back["says"]


def test_a_fault_names_the_part_it_is_about(tmp_path):
    (tmp_path / "design").mkdir()
    bom = [{"item": "One-channel relay module, 12 V coil", "part_number": "SRD-12"}, {"item": "ABS project box, 120 x 80 mm", "part_number": "ABS-120"}, {"item": "Battery plug on a flex", "part_number": "BTB-1"}]
    (tmp_path / "design/machine.json").write_text(json.dumps({"bom": bom}, indent=1))
    line = (tmp_path / "design/machine.json").read_text().splitlines().index('   "part_number": "ABS-120"') + 1
    sr.record(tmp_path, tmp_path, "a fresh Claude", f"Blocking: 3\n\n1. **The relay may ignore the switch.** x\n2. **It links to an underwear one.** machine.json:{line} says so.\n3. **The steps are in the wrong order.** x\n")
    assert [[p["part_number"] for p in f["parts"]] for f in sr.of(_state(tmp_path))["open"]] == [["SRD-12"], ["ABS-120"], []]


def test_while_it_is_made_the_faults_of_the_last_reading_are_known(tmp_path):
    _design(tmp_path, "one")
    sr.record(tmp_path, tmp_path, "a fresh Claude", FIRST)
    _design(tmp_path / "draft", "being mended")
    got = sr.of(_state(tmp_path, state="running", stage="designing"))
    assert got["known"] == 3 and "the designer is at work on them" in got["says"]


def test_a_run_from_before_is_read_from_its_log(tmp_path):
    _design(tmp_path, "one")
    now = time.time()
    rows = [{"kind": "review", "at": time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(now + s)), "blocking": n, "judge_said": text} for s, n, text in ((-600, 3, FIRST), (60, 1, SECOND), (900, 3, FIRST))]
    (tmp_path / "loop_log.jsonl").write_text("".join(json.dumps(r) + "\n" for r in rows))
    got = sr.of(_state(tmp_path))
    assert got["readings"] == 3 and got["known"] == 1 and got["of_this"]  # the first reading after this version's last file


def test_readings_of_the_persons_own_agent_count(tmp_path):
    _design(tmp_path, "one")
    home = tmp_path / "reviews/R1"
    home.mkdir(parents=True)
    finding = lambda i, claim, **more: {"id": f"R1-{i}", "blocking": True, "claim": claim, **more}  # noqa: E731
    (home / "review.json").write_text(json.dumps({"id": "R1", "read": "2026-12-24 13:04:01", "by": "Gemini Neon", "design": agent_job.design_mark(tmp_path), "findings": [
        finding(1, "The lead is too short. It has 65 cm.", closed=True), finding(2, "The pump can stay on.", answer={"is": "left_open", "why": "radio is one way"}), {"id": "R1-3", "blocking": False, "claim": "A label is missing."}]}))
    got = sr.of(_state(tmp_path, stage="finished"))
    assert got["known"] == 1 and got["open"][0]["says"] == "The pump can stay on." and "radio is one way" in got["open"][0]["more"]


def test_a_kept_project_tells_its_own_readings(tmp_path):
    (tmp_path / "design").mkdir()
    project = {"reviews": [{"by": "A builder", "on": "2026-12-24", "verdict": "Fine."}], "open": [{"says": "Which plug", "blocks": True}, {"says": "Colour", "blocks": False}]}
    (tmp_path / "design/project.json").write_text(json.dumps(project))
    got = sr.of(_state(tmp_path, kept=True))
    assert got["readings"] == 1 and got["known"] is None and "last by A builder" in got["says"] and got["line"] == "1 to settle before you build"
    (tmp_path / "design/project.json").write_text(json.dumps({"reviews": [], "open": []}))
    assert sr.of(_state(tmp_path, kept=True))["says"] == "Nobody has read this design a second time."


PLUG = {"item": "Female board-to-board battery plug on a short flex tail that mates with the battery socket of the Xiaomi 11 Lite 5G", "part_number": "BTB", "qty": 1, "unit_price_ntd": 80,
        "price_basis": "estimate", "estimate_why": "sells for about NT$50 to 100 in repair shops"}


SMALL = {"item": "M3 nylon screws", "part_number": "SCREWS", "qty": 1, "unit_price_ntd": 5, "price_basis": "estimate", "estimate_why": "a usual price for such a thing"}


def test_a_part_without_a_product_is_named_until_a_reader_calls_it_a_thing_any_shop_has(tmp_path):
    _design(tmp_path, "one")
    (tmp_path / "design/machine.json").write_text(json.dumps({"bom": [SMALL, PLUG, {"item": "Phone", "origin": "salvaged"}]}))
    named = lambda: [p["part"][:29] for p in nf.open_points(_state(tmp_path, stage="finished", result={"ok": True, "result": {"report": {}}})) if p["kind"] == "part"]  # noqa: E731
    assert named() == ["M3 nylon screws", "Female board-to-board battery"]
    ask = nf.for_the_reader(tmp_path, tmp_path / "design/machine.json")
    assert "1. M3 nylon screws\n2. Female board-to-board" in ask and "Part 1: any shop" in ask and "Phone" not in ask
    sr.record(tmp_path, tmp_path, "a fresh Claude", "Blocking: 0\n\n`Part 1: any shop`\n**Part 2: needed**\nPart 9: any shop\n")
    assert named() == ["Female board-to-board battery"]
    assert nf.surely_needed(PLUG, sr.parts_told(_state(tmp_path))) and not nf.surely_needed(SMALL, sr.parts_told(_state(tmp_path)))
    sr.record(tmp_path, tmp_path, "another", "Blocking: 0\n\nPart 1: needed\n")  # a later word stands for an earlier one
    assert len(named()) == 2


def test_what_a_line_says_of_itself_can_only_make_it_stricter():
    told = {nf._key(SMALL): nf.ANY_SHOP}
    for said in ({"commodity": True}, {"critical": False}, {"sourcing_tier": "commodity"}, {"part_class": "consumable"}, {}):
        assert nf.without_product([{**PLUG, **said}], {}, {}, told), said  # the designer cannot take the blocker away on its own word
    assert not nf.without_product([SMALL], {}, {}, told)
    assert nf.without_product([{**SMALL, "critical": True}], {}, {}, told)  # nor a reader what the designer calls critical


def test_many_parts_without_a_product_are_one_point(tmp_path):
    _design(tmp_path, "one")
    (tmp_path / "design/machine.json").write_text(json.dumps({"bom": [{**SMALL, "item": f"Thing {i}"} for i in range(6)] + [{**PLUG, "critical": True}]}))
    points = [p for p in nf.open_points(_state(tmp_path)) if p["kind"] == "part"]
    assert len(points) == 1 and points[0]["blocks"] and "for 7 parts (Female board-to-board" in points[0]["says"] and "and 4 more" in points[0]["says"]


def test_a_bought_plug_for_ones_own_device_needs_words_from_its_page():
    lead = {"part_number": "LEAD-1", "item": "boot lead for Android phones", "qty": 1, "unit_price_ntd": 230, "source": "https://www.ruten.com.tw/item/show?1"}
    phone = {"part_number": "PHONE-1", "item": "Xiaomi 11 Lite 5G", "qty": 1, "origin": "salvaged", "source": "donor:own-1"}
    machine = {"bom": [lead, phone, {**lead, "part_number": "WIRE-1", "item": "wire"}], "connections": [{"from": "LEAD-1 plug", "to": "PHONE-1 battery connector"}, {"from": "WIRE-1", "to": "LEAD-1 plus"}]}
    assert nf.unshown_mates(machine, {}, {}) == [{"part": "boot lead for Android phones", "to": "Xiaomi 11 Lite 5G", "at": "battery connector", "numbers": ["LEAD-1", "PHONE-1"]}]
    lead["mates"] = {"with": "PHONE-1", "page_says": "適用 小米11 Lite BP42"}
    assert nf.unshown_mates(machine, {}, {})  # the designer's word for what a page says is no page
    assert nf.unshown_mates(machine, {}, {"https://elsewhere.example/": {"name": "開機線 適用 小米11 Lite BP42"}})  # nor is another product's page
    assert not nf.unshown_mates(machine, {}, {lead["source"]: {"name": "開機線 適用 小米11 Lite BP42"}})


def test_a_maker_alone_is_no_name_for_a_part():
    assert nf._named({"item": "Mechanic (iBoot AD) Android boot lead; 8 plugs"}) == "Mechanic (iBoot AD) Android boot lead"
    assert nf._named({"item": "boot lead (Mechanic)"}) == "boot lead"


def test_switching_on_is_not_the_main_job():
    rules = [{"id": "r1", "says": "When switch on: power out is on", "quote": "a switch", "result": "passed"}, {"id": "r3", "says": "When switch on: hold output voltage at 4 V", "quote": "4.0 V up to 3 A", "result": "not tested"}]
    report = {"function": {"main_job": {"quote": "runs a phone without its battery", "tested": True}, "rules": rules}}
    assert nf.main_job(report) == "4.0 V up to 3 A"
    rules[1]["result"] = "passed"
    assert nf.main_job(report) is None


def test_the_open_points_come_in_one_line(tmp_path):
    _design(tmp_path, "one")
    (tmp_path / "design/machine.json").write_text(json.dumps({"bom": [PLUG]}))
    sr.record(tmp_path, tmp_path, "a fresh Claude", FIRST)
    points = nf.open_points(_state(tmp_path, stage="finished", result={"ok": True, "result": {"report": {}}}))
    assert [p["kind"] for p in points] == ["fault", "part"] and all(p["blocks"] and p["next"] for p in points)
    assert nf.line(points).startswith("3 serious faults are known and no product is found for the part \"Female board-to-board battery plug")
    shutil.rmtree(tmp_path / "design")
    assert nf.open_points(_state(tmp_path)) == []
