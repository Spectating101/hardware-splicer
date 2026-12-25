import json
import re

import pytest

from hardware_splicer import agent_job as aj, agent_job_checks as checks, agent_job_cli as cli, agent_job_help as hlp, agent_job_keep as kp, agent_job_mcp as mcp, agent_job_rulings as rl
from hardware_splicer import firmware_compile, firmware_sim, kept_projects, run_cache
from tests.behaviour_cases import CASES

needs_sim = pytest.mark.skipif(firmware_sim.harness_path() is None or firmware_compile.cli_path() is None, reason="simavr harness or arduino-cli missing")
GOAL = ("A guard for my old bench grinder: the start button runs it, only with the guard closed. Opening the guard stops it within half a second. "
        "It has a stop button. It must never run with the guard open. It shows a green face when happy.")
GRINDER = CASES["guarded grinder"]
RULES = {"signals": GRINDER["signals"], "rules": GRINDER["rules"], "main_job": {"quote": "the start button runs it", "does": "runs the grinder", "signals": ["motor"]},
         "not_testable": [{"quote": "shows a green face when happy", "why": "what a display shows is not a signal"}]}
WHY = "The client never asked for this and the test tries something no person would do."


@pytest.fixture(autouse=True)
def cache(tmp_path_factory, monkeypatch):
    monkeypatch.setenv(run_cache.ENV, str(tmp_path_factory.getbasetemp() / "hs-runs"))


@pytest.fixture
def job(tmp_path):
    got = aj.new(tmp_path / "job", GOAL, budget_ntd=900, title="Grinder guard", rules=json.loads(json.dumps(RULES)), rules_by="a test", self_check=False)
    assert not got["rules_missing"], got
    return tmp_path / "job"


def design(job, sketch=None, **more):
    mj = json.loads(json.dumps(GRINDER["machine"]))
    for s in mj["function"]["behaviour"]["signals"].values():
        s |= {"part_number": "PART-1", "how": "a switch to ground with a pull-up"}
    mj |= {"bom": [{"part_number": "PART-1", "item": "Relay module 5 V", "maker": "generic", "qty": 1, "unit_price_ntd": 60, "source": "https://www.ruten.com.tw/item/show?22645085327183"},
                   {"part_number": "UNO", "item": "Arduino Uno board", "maker": "generic", "qty": 1, "unit_price_ntd": 150, "source": "https://www.ruten.com.tw/item/show?22415288768261"}],
           "salvage_rejected_because": "nothing at hand", **more}
    home = job / "design/firmware/fw"
    home.mkdir(parents=True, exist_ok=True)
    (home / "fw.ino").write_text(sketch or GRINDER["sketch"])
    (job / "design/machine.json").write_text(json.dumps(mj))
    (job / "design/assembly.md").write_text("# Build\n\n## What can still go wrong\n\n- The relay hums: listen.\n- The box is thin: press it.\n- Nobody likes it: ask.\n\n## Cut the box\n\nCut it.\n\nCheck: it is cut\n\n## Wire it\n\nRed to red.\n")
    (job / "design/test_procedure.md").write_text("# Tests\n\nMeasure it.\n")


def broken(n):
    return GRINDER["sketch"].replace(*GRINDER["mutants"][n][1:])


# ------------------------------------------------------------------ the folder and the brief

def test_the_brief_is_two_pages_and_holds_the_request_its_rules_and_what_is_not_tested(job):
    brief = (job / "brief.md").read_text()
    assert len(brief.split()) < 1000
    assert "Opening the guard stops it within half a second" in brief and "**r2** When guard not closed: motor is off within 0.5 s" in brief
    assert "shows a green face when happy" in brief.split("## What HS cannot test")[1] and "NT$900" in brief
    skeleton = aj.load(job / "machine.example.json")
    assert set(skeleton["function"]["behaviour"]["signals"]) == {"start", "stop", "guard_closed", "motor"}


def test_a_job_with_no_rules_says_that_nothing_is_tested(tmp_path):
    got = aj.new(tmp_path / "j", GOAL, self_check=False)
    assert got["rules_missing"] and "No behaviour is tested yet" in (tmp_path / "j/brief.md").read_text()
    assert "no rule says what the machine must do" in aj.standing(tmp_path / "j")["why"]


def test_a_figure_hs_assumed_is_called_that(tmp_path):
    aj.new(tmp_path / "j", "A handheld battery lamp in a printed case that beeps", self_check=False)
    rows = {r["what"]: r for r in aj.limits(tmp_path / "j")}
    assert rows["min_runtime_h"]["from"] == "HS's own assumption" and "hs-job dispute min_runtime_h" in (tmp_path / "j/brief.md").read_text()


def test_the_example_filled_in_with_nothing_does_not_pass(job):
    design(job)
    (job / "design/machine.json").write_text((job / "machine.example.json").read_text())
    got = checks.check(job, ["parts", "wiring"])
    assert {r["check"] for r in got["wrong"]} == {"parts", "wiring"}


# ------------------------------------------------------------------ quick checks

def test_a_quick_check_says_where_how_far_off_and_what_would_pass(job):
    design(job)
    mj = aj.machine(job)
    mj["bom"][0]["unit_price_ntd"] = 1000
    aj.save(job / "design/machine.json", mj)
    got = checks.check(job, ["parts"])
    row = next(r for r in got["wrong"] if "budget" in r["wrong"])
    assert row["where"].startswith("design/machine.json bom") and row["off_by"] == "NT$250 too much" and "NT$900" in row["passes_when"]
    assert "verdict" not in got and "not a pass" in got["note"]


def test_the_pins_of_the_sketch_are_held_against_machine_json(job):
    design(job, GRINDER["sketch"].replace("digitalWrite(7, run)", "digitalWrite(9, run)").replace("pinMode(7,OUTPUT)", "pinMode(9,OUTPUT)"))
    got = checks.check(job, ["wiring"])
    assert any("motor is on pin 7" in r["wrong"] and "never uses pin 7" in r["wrong"] for r in got["wrong"])
    assert any("pin 9" in u for u in got["not_told"])
    design(job)
    assert checks.check(job, ["wiring"])["wrong"] == []


def test_pins_read_through_names_and_arrays(tmp_path):
    f = tmp_path / "x.ino"
    f.write_text("#define LED 13\nconst int pot = A2;\nconst byte key=4;\nvoid setup(){pinMode(LED,OUTPUT); pinMode(key,INPUT);} void loop(){analogRead(pot);}")
    assert checks.sketch_pins(f) == ({"13", "A2", "4"}, True)
    f.write_text("int p[]={2,3}; void loop(){digitalRead(p[0]);}")
    assert checks.sketch_pins(f)[1] is False


def test_a_rail_that_carries_more_than_its_supply_gives():
    bom = [{"part_number": "REG", "feeds": {"rail": "5V", "a": 0.5}, "draws": {"rail": "12V", "a": 0.3}}, {"part_number": "ADAPTER", "feeds": {"rail": "12V", "a": 1}},
           {"part_number": "SERVO", "qty": 2, "draws": {"rail": "5V", "a": 0.4}}]
    bad, rows = checks.rails(bom)
    assert len(bad) == 1 and "5V" in bad[0] and bad[0].off == "0.30 A too much" and "SERVO" in bad[0]
    assert [r["draws_a"] for r in rows] == [0.3, 0.8]
    assert "no part says it feeds" in checks.rails(bom[2:])[0][0]


def test_a_check_nobody_knows_is_refused(job):
    with pytest.raises(aj.JobError, match="no check named colour"):
        checks.check(job, ["colour"])


@needs_sim
def test_a_rule_that_fails_shows_its_moments_and_how_late_it_was(job):
    design(job, broken(6))  # stops three seconds late
    got = checks.check(job, ["r2"])
    row = got["wrong"][0]
    assert row["check"] == "r2" and re.search(r"s too late", row["off_by"]) and "motor on pin 7" in row["where"] and row["quote"]
    moments = got["rules"]["r2"]["moments"][0]
    assert "guard closed: no" in moments and "motor off" in moments and "late" in moments


# ------------------------------------------------------------------ the whole suite and the standing

def _fake_run(monkeypatch, failures=(), rules=()):
    """The suite's answer without running it, for what is done with an answer."""
    from hardware_splicer import machine_agent_loop as al, price_clerk

    report = {"function": {"ran": True, "rules": [{"id": i, "says": i, "quote": "", "result": r, "runs": 1} for i, r in rules], "not_checked": []}}
    monkeypatch.setattr(al, "run_suite", lambda *a, **k: {"ok": not failures, "failures": list(failures), "report": report})
    monkeypatch.setattr(al, "ask_shops", lambda *a: None)
    monkeypatch.setattr(price_clerk, "settle", lambda *a: {"found": 0, "estimated": 0})


def test_a_verdict_counts_only_for_the_design_it_was_given_on(job, monkeypatch):
    design(job)
    _fake_run(monkeypatch)
    assert checks.run(job)["standing"]["state"] == "design"
    (job / "design/pictures").mkdir()
    (job / "design/pictures/picture.png").write_bytes(b"png")
    assert aj.standing(job)["state"] == "design", "a picture changes nothing in the design"
    (job / "design/assembly.md").write_text("changed")
    got = aj.standing(job)
    assert got["state"] == "unfinished" and "changed after the last full run" in got["why"]


def test_the_price_hs_puts_in_belongs_to_the_design_it_tests(job, monkeypatch):
    from hardware_splicer import price_clerk

    design(job)
    _fake_run(monkeypatch)

    def settle(_, folder):
        mj = aj.load(folder / "machine.json")
        mj["bom"][0]["unit_price_ntd"] = 72
        aj.save(folder / "machine.json", mj)
        return {"found": 1, "estimated": 0}
    monkeypatch.setattr(price_clerk, "settle", settle)
    got = checks.run(job)
    assert "1 line(s) now have a real product" in got["prices_put_in"] and got["standing"]["current"]


def test_changing_hs_own_tests_by_hand_is_seen(job, monkeypatch):
    design(job)
    spec = aj.load(job / aj.SPEC)
    spec["rules"] = spec["rules"][:1]
    aj.save(job / aj.SPEC, spec)
    _fake_run(monkeypatch)
    got = checks.run(job)["standing"]
    assert got["state"] == "unfinished" and "changed by hand" in got["why"]


# ------------------------------------------------------------------ a disputed test

def reader(job, case="D1", **more):
    key = next(c for c in rl.every(job) if c["id"] == case)["key"]
    return json.dumps({"case": key, "ruling": "test_wrong", "because": "The words say it must stop, not how fast it must do so here.", "quote": "It has a stop button", **more})


@needs_sim
def test_a_test_ruled_wrong_is_not_tested_and_never_passed(job):
    design(job, broken(2))  # no stop button
    case = rl.dispute(job, "r3", WHY)
    text = open(case["read_this"]).read()
    assert "It has a stop button" in text and WHY in text and "stop pressed" in text and "motor on" in text
    assert "r3" in {r["id"] for r in aj.load(job / aj.SPEC)["rules"]}, "nothing changes before the ruling"
    got = rl.ruling(job, "D1", reader(job), "a fresh sub-agent")
    assert "not tested, never as passed" in got["effect"]
    spec = aj.load(job / aj.SPEC)
    assert "r3" not in {r["id"] for r in spec["rules"]} and any(n["kind"] == "disputed" for n in spec["not_checked"])
    assert not aj.touched_by_hand(job) and "set aside or corrected" in aj.standing(job)["why"]
    doc = kp.document(job, "It stops an old bench grinder when its guard is open.")
    assert next(t for t in doc["tests"] if t["says"] == "a stop button" or "stop button" in t["says"].lower())["result"] == "not_tested"


@needs_sim
def test_a_corrected_rule_must_come_from_the_request_and_is_run(job):
    design(job, broken(6))  # stops three seconds late: r2 fails
    rl.dispute(job, "r2", WHY)
    with pytest.raises(aj.JobError, match="cannot be used"):
        rl.ruling(job, "D1", reader(job, corrected_rule={"type": "when", "quote": "it may take four seconds", "when": {"all": [{"signal": "guard_closed", "op": "off"}]}, "then": {"all": [{"signal": "motor", "op": "off"}]}, "within_s": 4}), "a fresh sub-agent")
    slower = {"type": "when", "quote": "Opening the guard stops it", "when": {"all": [{"signal": "guard_closed", "op": "off"}]}, "then": {"all": [{"signal": "motor", "op": "off"}]}}
    rl.ruling(job, "D1", reader(job, corrected_rule=slower), "a fresh sub-agent")
    rule = next(r for r in aj.load(job / aj.SPEC)["rules"] if r["id"] == "r2")
    assert "within_s" not in rule and rule["corrected_in"] == "D1"
    assert checks.check(job, ["r2"])["rules"]["r2"]["result"] == "passed"
    aj.change(job, add="It is painted blue.")
    rule = next(r for r in aj.load(job / aj.SPEC)["rules"] if r["id"] == "r2")
    assert rule["corrected_in"] == "D1" and "within_s" not in rule, "the ruling and the number outlast a change that is about something else"


@needs_sim
def test_a_dispute_is_no_way_to_talk_oneself_out_of_a_failure(job):
    design(job, broken(2))
    with pytest.raises(aj.JobError, match="only a test that fails"):
        rl.dispute(job, "r1", WHY)
    with pytest.raises(aj.JobError, match="say why"):
        rl.dispute(job, "r3", "it is wrong")
    rl.dispute(job, "r3", WHY)
    for by in ("", "me", "the designer"):
        with pytest.raises(aj.JobError, match="did not design"):
            rl.ruling(job, "D1", reader(job), by)
    with pytest.raises(aj.JobError, match="not for this case"):
        rl.ruling(job, "D1", json.dumps({"case": "x", "ruling": "test_wrong"}), "a reader")
    with pytest.raises(aj.JobError, match="not in the client's request"):
        rl.ruling(job, "D1", reader(job, quote="no stop button is needed"), "a reader")
    assert "stands" in rl.ruling(job, "D1", reader(job, ruling="design_wrong"), "a reader")["effect"]
    assert "r3" in {r["id"] for r in aj.load(job / aj.SPEC)["rules"]}
    again = rl.dispute(job, "r3", WHY)
    assert "ruled design_wrong" in open(again["read_this"]).read(), "the second reader is told of the first"
    rl.ruling(job, "D2", reader(job, "D2", ruling="cannot_tell"), "another reader")
    with pytest.raises(aj.JobError, match="It is settled"):
        rl.dispute(job, "r3", WHY)


def test_another_failure_set_aside_is_listed_and_the_rest_still_count(job, monkeypatch):
    design(job)
    odd, real = "bom: RELAY-1 needs FT-RELAY-1 in the test procedure", "bom: total NT$1,000 exceeds budget NT$900"
    _fake_run(monkeypatch, [odd, real])
    checks.run(job)
    with pytest.raises(aj.JobError, match="fits 2 of the 2"):
        rl.dispute(job, "bom:", WHY)
    rl.dispute(job, "FT-RELAY", WHY)
    rl.ruling(job, "D1", reader(job), "a fresh sub-agent")
    got = checks.run(job)
    assert got["failures"] == [real] and got["set_aside"][0]["case"] == "D1" and not got["ok"]
    _fake_run(monkeypatch, [odd])
    got = checks.run(job)
    assert got["ok"] and "set aside" in got["standing"]["why"]


def test_only_a_figure_hs_assumed_can_be_disputed_by_name(tmp_path):
    job = tmp_path / "j"
    aj.new(job, "A handheld battery lamp in a printed case that beeps, for NT$500", self_check=False)
    with pytest.raises(aj.JobError, match="comes from the request"):
        rl.dispute(job, "budget_ntd", WHY)
    rl.dispute(job, "min_runtime_h", WHY)
    rl.ruling(job, "D1", reader(job, quote=""), "a fresh sub-agent")
    assert "min_runtime_h" not in {r["what"] for r in aj.limits(job)} and "min_runtime_h" not in (job / "acceptance.py").read_text().split("SPEC")[1].split("def _find_src")[0]


# ------------------------------------------------------------------ the request changes

def test_a_change_keeps_the_numbers_and_says_what_it_touches(job):
    design(job)
    got = aj.change(job, add="A red lamp lights while it runs.", rules={"signals": {"red_lamp": {"kind": "output"}}, "rules": [
        {"type": "when", "quote": "A red lamp lights while it runs", "when": {"all": [{"signal": "start", "op": "on"}]}, "then": {"all": [{"signal": "red_lamp", "op": "on"}]}}]})
    assert [r["id"] for r in got["rules"]["new"]] == ["r5"] and got["rules"]["same"] == ["r1", "r2", "r3", "r4"]
    assert got["signals_to_bind"] == ["red_lamp"] and "design/firmware/fw/fw.ino" not in got["files"] and "red_lamp" in (job / "brief.md").read_text()
    got = aj.change(job, replace=("within half a second", "within two seconds"), budget_ntd=700)
    assert got["rules"]["gone"] and got["rules"]["gone"][0]["id"] == "r2" and got["limits"]["changed"][0]["now"] == "parts cost at most NT$700"
    assert any("two seconds" in q for q in got["not_covered"]), "words no rule covers are said"
    assert len(aj.load(job / aj.META)["changes"]) == 2


@needs_sim
def test_a_ruling_lasts_through_a_change_that_leaves_its_test_alone(job):
    design(job, broken(2))
    rl.dispute(job, "r3", WHY)
    rl.ruling(job, "D1", reader(job), "a fresh sub-agent")
    got = aj.change(job, add="It is painted blue.", rules=None)
    assert not got["rulings_dropped"] and "r3" not in {r["id"] for r in aj.load(job / aj.SPEC)["rules"]}
    got = aj.change(job, replace=("It has a stop button", "It has a red stop button"), rules={**RULES, "rules": [{**r, "quote": "It has a red stop button"} if "a stop button" in r["quote"] else r for r in RULES["rules"]]})
    assert got["rulings_dropped"] == ["D1"] and any("stop" in r["says"] for r in aj.load(job / aj.SPEC)["rules"])


# ------------------------------------------------------------------ the review

def answer_of(job, findings, **more):
    return "I read it.\n```json\n" + json.dumps({"review": rl.rounds(job)[-1]["key"], "blocking": 1, "summary": "Not yet.", "findings": findings, **more}) + "\n```"


BAD = {"blocking": True, "where": "design/assembly.md", "claim": "The relay's coil has no diode.", "would_mend": "Add one."}


def test_a_review_goes_from_a_pack_to_answers_to_a_second_reading(job, monkeypatch):
    design(job)
    (job / "notes.md").write_text("I am unsure about the relay.")
    (job / "design/cad").mkdir()
    (job / "design/cad/assembly.step").write_text("ISO-10303-21;")
    aj.save(job / "design/cad/assembly.parts.json", {"model": "assembly.step", "parts": [{"name": "relay", "box_mm": [0, -5, 3, 40, 15, 20]}]})
    _fake_run(monkeypatch)
    checks.run(job)
    got = rl.review(job)
    names = {p.name for p in (job / "reviews/R1/pack").rglob("*") if p.is_file()}
    assert "- relay: 0 to 40, -5 to 15, 3 to 20" in (job / "reviews/R1/pack/tested.md").read_text(), "a reader cannot open the model, so it is given in figures"
    assert {"brief.md", "tested.md", "machine.json", "fw.ino"} <= names and "notes.md" not in names
    with pytest.raises(aj.JobError, match="must be somebody who did not design"):
        rl.reading(job, answer_of(job, [BAD]), "myself")
    was = (job / "design/machine.json").read_text()
    (job / "design/machine.json").write_text(was + " ")
    with pytest.raises(aj.JobError, match="kept in"):  # it does not count, and is not thrown away either
        rl.reading(job, answer_of(job, [BAD]), "a fresh sub-agent")
    assert "relay" in (job / "reviews/R1/reading-of-the-design-before.md").read_text()
    (job / "design/machine.json").write_text(was)
    got = rl.reading(job, answer_of(job, [BAD, {"blocking": False, "claim": "The label is crooked."}]), "a fresh sub-agent")
    assert got["blocking"] == 1 and [f["id"] for f in got["findings"]] == ["R1-1", "R1-2"]
    with pytest.raises(aj.JobError, match="no answer yet"):
        rl.review(job)
    with pytest.raises(aj.JobError, match="nothing under design/ has changed"):
        rl.answer(job, "R1-1", "mended", "a diode across the coil, step 4")
    rl.answer(job, "R1-2", "no-fault", "the label is straight in the drawing, 0 degrees")
    (job / "design/assembly.md").write_text("## What can still go wrong\n\n- The relay hums.\n- The box is thin.\n- Nobody likes it.\n\n## Wire it\n\nRed to red, a 1N4007 across the coil.\n")
    rl.answer(job, "R1-1", "mended", "a diode across the coil, step 4")
    checks.run(job)
    told = aj.standing(job)
    assert told["state"] == "design", "answered is not closed: a reader has to look"
    assert "serious fault" in told["says"] and "Passes" not in told["says"]
    rl.review(job)
    assert "a diode across the coil, step 4" in (job / "reviews/R2/pack/claims.md").read_text()
    rl.answer(job, "R1-1", "mended", "a 1N4007 across the coil, step 4")  # put right before anybody has read it
    rl.review(job)
    assert "a 1N4007 across the coil" in (job / "reviews/R2/pack/claims.md").read_text()
    with pytest.raises(aj.JobError, match="did not go through R1-1"):
        rl.reading(job, answer_of(job, []), "another sub-agent")
    rl.reading(job, answer_of(job, [], earlier=[{"id": "R1-1", "closed": True, "why": "it is there"}, {"id": "R1-2", "closed": True, "why": "it is"}]), "another sub-agent")
    got = aj.standing(job)
    assert got["state"] == "reviewed" and got["says"] == "Reviewed, not built"
    assert not any("relay's coil" in o["says"] for o in kp.document(job, "It stops an old bench grinder when its guard is open.")["open"]), "closed by a reader"
    (job / "design/assembly.md").write_text("## What can still go wrong\n\n- The relay hums.\n- The box is thin.\n- Nobody likes it.\n\n## Wire it\n\nWithout the diode.\n")
    checks.run(job)
    assert aj.standing(job)["state"] == "design", "a reading is of the design that was read"


def test_a_design_that_fails_its_suite_is_not_sent_out(job, monkeypatch):
    design(job)
    _fake_run(monkeypatch, ["bom: total NT$1,000 exceeds budget NT$900"])
    checks.run(job)
    with pytest.raises(aj.JobError, match="void the reading.*exceeds budget"):
        rl.review(job)
    assert rl.review(job, anyway=True)["review"] == "R1" and "exceeds budget" in (job / "reviews/R1/pack/tested.md").read_text()


def test_a_claim_the_reader_does_not_close_comes_back(job, monkeypatch):
    design(job)
    _fake_run(monkeypatch)
    checks.run(job)
    rl.review(job)
    rl.reading(job, answer_of(job, [BAD]), "a fresh sub-agent")
    rl.answer(job, "R1-1", "no-fault", "the module has its own diode, D1 on its board")
    rl.review(job)
    got = rl.reading(job, answer_of(job, [], earlier=[{"id": "R1-1", "closed": False, "why": "the data sheet shows none"}]), "another sub-agent")
    rl.answer(job, "R2-1", "left-open", "it needs a diode, which the shop has")
    said = [o for o in kp.document(job, "It stops an old bench grinder when its guard is open.")["open"] if "coil" in o["says"]]
    assert said and said[0]["blocks"] and "left open" in said[0]["says"], "leaving a blocking point open does not make it go away"
    assert got["blocking"] == 1 and "still open from R1-1" in got["findings"][0]["claim"] and aj.standing(job)["state"] == "design"


def test_an_answer_in_plain_words_is_still_a_list(job):
    design(job)
    rl.review(job)
    got = rl.reading(job, "Blocking: 1\n1. The fuse is too large: 10 A on 0.5 mm2 wire.\n\nPolish\n1. Say which way the diode goes.\n", "Gemini neon", asked_by_hs=True)
    assert [(f["blocking"], f["claim"][:10]) for f in got["findings"]] == [(True, "The fuse i"), (False, "Say which ")]
    rl.answer(job, "R1-1", "no-fault", "the fuse is 1 A in machine.json line 4")
    rl.answer(job, "R1-2", "no-fault", "step 3 says it, stripe towards plus")
    rl.review(job)
    with pytest.raises(aj.JobError):
        rl.reading(job, "It looks fine to me.", "Gemini neon")


# ------------------------------------------------------------------ keeping, looking up, the two doors

def test_the_project_says_what_was_shown_and_what_was_not(job, monkeypatch):
    design(job)
    _fake_run(monkeypatch, rules=[("r1", "passed"), ("r2", "failed")])
    checks.run(job)
    doc = kp.document(job, "It stops an old bench grinder when its guard is open.")
    assert doc["schema"] == "hs.project.v1" and doc["standing"]["state"] == "design"
    assert {t["result"] for t in doc["tests"]} == {"passed", "failed", "not_tested"} and all(t.get("how") for t in doc["tests"] if t["result"] != "not_tested")
    assert [s["title"] for s in doc["steps"]] == ["Cut the box", "Wire it"] and doc["steps"][0]["check"] == "it is cut"
    rows = kept_projects.rows_of(job)  # its one parts list is in machine.json: the page's rows are made from it
    assert "parts" not in doc and rows[0]["price"] == "estimate" and rows[0]["unit_ntd"] == 60 and rows[0]["number"] and any("Nothing has been built" in o["says"] for o in doc["open"])
    with pytest.raises(aj.JobError, match="say what it is"):
        aj.save(job / aj.META, {**aj.load(job / aj.META), "summary": ""})
        kp.document(job)


def test_a_kept_job_is_in_the_app_with_the_standing_hs_gave_it(job, tmp_path, monkeypatch):
    monkeypatch.setenv("HARDWARE_SPLICER_STATE_DIR", str(tmp_path / "state"))
    design(job)
    _fake_run(monkeypatch, rules=[("r1", "passed")])
    checks.run(job)
    got = kp.keep(job, "It stops an old bench grinder when its guard is open.")
    assert got["version"] == 1 and got["standing"]["state"] == "design"
    kept = kept_projects.kept()
    assert [k["title"] for k in kept] == ["Grinder guard"] and kept[0]["standing"]["says"] == "Passes HS's tests, not reviewed, not built"
    assert kp.keep(job).get("unchanged")
    (job / "design/assembly.md").write_text("## Cut the box\n\nCut it twice.\n")
    assert kp.keep(job)["version"] == 2 and kept_projects.kept() and aj.standing(job)["state"] == "unfinished"


def test_tools_are_found_by_everyday_words():
    first = lambda words: [r["name"] for r in hlp.find(words)[:3]]  # noqa: E731
    assert "hs_price_parts" in first("price of a part") and "hs_step_fit" in first("two parts clash") and "hs_junk_lookup" in first("camera from an old phone")
    assert "required" in hlp.show("machine_model") or "spec" in hlp.show("machine_model")
    with pytest.raises(aj.JobError, match="near it"):
        hlp.show("part_price")
    for name in hlp.TOPICS:
        assert len(hlp.topic(name)) > 30, name


def test_a_tool_runs_in_the_folder_and_says_what_it_wrote(job):
    design(job)
    got = hlp.use(job, "hs_energy_budget", {"spec": {"battery": {"cells_series": 1, "capacity_ah": 2, "v_nom": 3.7}, "loads": [{"name": "x", "w": 1}]}})
    assert got["tool"] == "hs_energy_budget" and "files_written" not in got
    assert "escapes" in str(hlp.use(job, "hs_step_fit", {"step": "../../etc/passwd"}))


def test_the_command_line_answers_in_words_and_as_json(job, capsys):
    design(job)
    assert cli.main(["check", "wiring", "--job", str(job)]) == 0
    assert "fine: wiring" in capsys.readouterr().out
    assert cli.main(["check", "wiring", "--job", str(job), "--json"]) == 0
    assert json.loads(capsys.readouterr().out)["fine"] == ["wiring"]
    assert cli.main(["status", "--job", str(job / "design")]) == 0
    assert "Not finished" in capsys.readouterr().out
    assert cli.main(["dispute", "r9", WHY, "--job", str(job)]) == 2
    assert "hs-job:" in capsys.readouterr().err


def test_the_same_over_mcp_with_short_descriptions(job):
    assert sum(len(s["description"]) for s in mcp.specs()) < 2600
    design(job)
    assert mcp.call("hs_job_check", {"job": str(job), "what": ["wiring"]})["fine"] == ["wiring"]
    assert "missing" in mcp.call("hs_job_check", {})["error"] and "not in a job folder" in mcp.call("hs_job_status", {"job": "/"})["error"]
    assert mcp.call("hs_job_tools", {"find": "price"})[0]["name"] == "hs_price_parts"
    got = mcp.call("hs_job_review", {"job": str(job)})
    assert got["review"] == "R1"


def test_the_mcp_server_lists_the_workshop_and_can_list_nothing_else(monkeypatch):
    pytest.importorskip("mcp.server")
    import asyncio
    import sys

    from hardware_splicer import mcp_server

    assert set(mcp.TOOLS) < {t.name for t in asyncio.run(mcp_server.list_tools())}
    monkeypatch.setattr(sys, "argv", ["hs-mcp", "--workshop"])
    assert {t.name for t in asyncio.run(mcp_server.list_tools())} == set(mcp.TOOLS)


def test_a_reader_at_its_hourly_limit_is_asked_again_and_a_missing_one_is_not(monkeypatch):
    from hardware_splicer import allowance, salvage_judge

    monkeypatch.setattr(allowance, "accounts", lambda: ("b", "a", "skip"))
    asked, slept = [], []

    def gemini(model, account, **limits):
        assert (limits.get("most_s") == 60) is (account == "skip")
        def answer(prompt):
            asked.append(account)
            if account == "b" and len(asked) > 3:
                return {"text": "{}"}
            raise RuntimeError("Argon hourly cap reached; next slot in about 2 min." if account == "b" else "Account someone@example.com is not signed in")
        return answer
    monkeypatch.setattr(salvage_judge, "gemini_ask", gemini)
    monkeypatch.setattr(rl.time, "sleep", slept.append)
    assert rl.ask("?", "neon") == ("{}", "Gemini Neon") and asked == ["b", "a", "skip", "b"] and slept == [150.0]
    asked.clear()
    with pytest.raises(aj.JobError) as said:
        rl._ask_one("?", "neon", wait_s=1)
    assert "hourly cap" in str(said.value) and "not signed in" in str(said.value) and "someone@" not in str(said.value)


def test_a_fresh_claude_reads_first_where_the_owner_turned_it_on_and_the_result_says_who(job, monkeypatch):
    from hardware_splicer import claude_designer

    design(job)
    _fake_run(monkeypatch)
    checks.run(job)
    seen = {}

    def reader():
        def judge(view, question):
            seen.update(files={p.name for p in view.rglob("*")}, question=question)
            return answer_of(job, [])
        return judge
    monkeypatch.setattr(claude_designer, "reader", reader)
    monkeypatch.setattr(claude_designer, "ready", lambda: False)
    with pytest.raises(aj.JobError, match="not turned on"):
        rl.ask("?", "claude")
    monkeypatch.setattr(claude_designer, "ready", lambda: True)
    assert cli.main(["review", "--ask", "--job", str(job)]) == 0
    got = aj.standing(job)
    assert got["state"] == "reviewed" and "last by a fresh Claude, on your plan" in got["why"] and {"tested.md", "fw.ino"} <= seen["files"] and "notes.md" not in seen["files"]
    assert kp.document(job, "It stops an old bench grinder when its guard is open.")["reviews"][0]["by"] == "a fresh Claude, on your plan (asked by HS)"


def test_help_about_owned_things_reads_the_list_when_there_is_no_page(tmp_path):
    from hardware_splicer import agent_job_help as help_, owned_parts

    aj.save(tmp_path / owned_parts.FILE, owned_parts.things([{"name": "old aquarium pump", "condition": "hums"}], [None]))
    assert "old aquarium pump" in help_._owned(tmp_path) and "names nothing" in help_._owned(None)


# ------------------------------------------------------------------ a figure of the request changes

FAN = ("A small desk fan that comes on by itself when it is hotter than 30 C and goes off again below 28 C. If it gets too hot the red lamp lights. "
       "If the temperature sensor comes loose, the fan must stop within 5 seconds. It runs at least 2 minutes each time.")
_IS = lambda s, op, v=None: {"all": [{"signal": s, "op": op, **({"value": v} if v is not None else {})}]}  # noqa: E731
FAN_RULES = {"signals": {"temperature": {"kind": "quantity", "unit": "C"}, "fan": {"kind": "output"}, "lamp": {"kind": "output"}},
             "rules": [{"type": "when", "quote": "comes on by itself when it is hotter than 30 C", "when": _IS("temperature", "above", 30), "then": _IS("fan", "on")},
                       {"type": "when", "quote": "goes off again below 28 C", "when": _IS("temperature", "below", 28), "then": _IS("fan", "off")},
                       {"type": "when", "quote": "If it gets too hot the red lamp lights", "when": _IS("temperature", "above", 30), "then": _IS("lamp", "on")},
                       {"type": "fault", "quote": "If the temperature sensor comes loose, the fan must stop within 5 seconds", "fault": {"kind": "sensor_lost", "signal": "temperature"}, "then": _IS("fan", "off"), "within_s": 5}],
             "main_job": {"quote": "comes on by itself when it is hotter than 30 C", "does": "cools", "signals": ["fan"]}, "not_testable": []}


@pytest.fixture
def fan(tmp_path):
    got = aj.new(tmp_path / "fan", FAN, title="Fan", rules=json.loads(json.dumps(FAN_RULES)), rules_by="a test", self_check=False)
    assert len(got["rules"]) == 4, got
    return tmp_path / "fan"


def _rules_of(job):
    return {r["id"]: r for r in aj.load(job / aj.SPEC)["rules"]}


def test_a_changed_figure_goes_into_every_rule_that_rests_on_it(fan):
    before = _rules_of(fan)
    got = aj.change(fan, replace=("hotter than 30 C", "hotter than 32 C"))
    now = _rules_of(fan)
    assert set(now) == set(before) and got["rules"]["gone"] == [] == got["rules"]["new"] and got["not_covered"] == []
    main = next(r for r in now.values() if "hotter than" in r["quote"])
    lamp = next(r for r in now.values() if "too hot" in r["quote"])  # its words give no figure: it leans on the other sentence's
    off = next(r for r in now.values() if "below" in r["quote"])
    assert [r["when"]["all"][0]["value"] for r in (main, lamp, off)] == [32, 32, 28] and "32 C" in main["quote"]
    assert {c["id"] for c in got["rules"]["changed"]} == {main["id"], lamp["id"]}
    assert all("30" in c["was"] and "32" in c["now"] for c in got["rules"]["changed"])
    assert aj.load(fan / aj.SPEC)["main_job"]["quote"].endswith("hotter than 32 C")
    # and it is kept: a second change starts from the new words
    assert aj.change(fan, replace=("32", "33"))["rules"]["gone"] == [] and next(r for r in _rules_of(fan).values() if "hotter" in r["quote"])["when"]["all"][0]["value"] == 33


def test_a_changed_time_is_carried_in_its_own_unit(fan):
    got = aj.change(fan, replace=("within 5 seconds", "within 8 seconds"))
    assert got["rules"]["gone"] == [] and next(r for r in _rules_of(fan).values() if r["type"] == "fault")["within_s"] == 8
    kept = {"rules": [{"type": "when", "quote": "runs 2 minutes", "for_s": 120, "then": _IS("fan", "on")}]}
    out, _, lost = aj.carry(kept, "It runs 2 minutes.", "2 minutes", "3 minutes")
    assert out["rules"][0]["for_s"] == 180 and not lost
    out, _, lost = aj.carry(kept, "It runs 2 minutes.", "2 minutes", "3 hours")
    assert out["rules"] == [] and "write it again" in lost[0]["why"]


def test_a_rule_whose_words_changed_is_said_to_be_lost(fan):
    got = aj.change(fan, replace=("hotter than 30 C", "colder than 10 C"))
    gone = got["rules"]["gone"]
    # the lamp's rule had its 30 C from the words that are gone, so it goes with them, and that is said too
    assert len(gone) == 2 and all(r["not_carried_over"] for r in gone) and {"hotter" in r["quote"] for r in gone} == {True, False}
    assert any("colder than 10 C" in q for q in got["not_covered"]) and any("too hot" in q for q in got["not_covered"]) and "2 rules could not be carried over" in got["next"]
    assert any("colder than 10 C" in str(n.get("quote")) for n in aj.load(fan / aj.SPEC)["not_checked"])
    assert not any("30" in r["says"] for r in got["rules"]["changed"])
    # written anew with the change, it is not lost
    new = {"type": "when", "quote": "comes on by itself when it is warmer than 12 C", "when": _IS("temperature", "above", 12), "then": _IS("fan", "on")}
    got = aj.change(fan, replace=("colder than 10 C", "warmer than 12 C"), rules={**FAN_RULES, "rules": [new, *FAN_RULES["rules"][1:2]]})
    assert got["not_covered"] == [] and "carried" not in got["next"]


def test_a_switching_point_is_not_the_rooms_temperature():
    from hardware_splicer.prompt_to_job import scope_prompt

    ambient = lambda text: scope_prompt("A handheld controller in a printed case with a battery. " + text)["constraints"]["ambient_c"]  # noqa: E731
    for text in ("The fan comes on when it is hotter than 32 C.", "It cools once it is warmer than 40 C.", "The alarm turns on at 45 C.", "It opens under 20 C."):
        assert ambient(text)["source"] == "default", text
    assert ambient("It stands in a shed that gets up to 38 C.") == {"value": 38.0, "source": "prompt"}


def test_a_part_nobody_sells_keeps_it_unfinished(job, monkeypatch):
    plug = {"part_number": "BTB", "item": "Battery plug on a flex tail that mates with one phone", "maker": "?", "qty": 1, "unit_price_ntd": 80, "price_basis": "estimate", "estimate_why": "a guess from repair shops"}
    design(job)
    mj = json.loads((job / "design/machine.json").read_text())
    design(job, bom=[*mj["bom"], plug])
    _fake_run(monkeypatch)
    got = checks.run(job)["standing"]
    assert got["state"] == "unfinished" and got["says"] == "Not finished" and "Battery plug on a flex tail" in got["why"]
