"""A request never ends in silence: it is read, asked about, waits for a designer, goes on, or goes to the person's own agent, and says which."""
from __future__ import annotations

import json
import shutil
import time
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from hardware_splicer import allowance, build_flow, builds, machine_agent_loop as al, product_render, prompt_to_job as ptj
from hardware_splicer.builds_api import create_builds_router

DESIGN = Path(__file__).resolve().parents[1] / "docs/status/generated/hands-off-heaters-20261222/jobs/screen-frame-dry-box/design"
IDEA = {"ran": True, "title": "Curtain opener", "understood": "A motor opens the curtain.", "verdict": "as_asked", "verdict_why": "", "questions": [], "later": [],
        "lines": [{"id": "a1", "en": "It opens the curtain at 07:00.", "says": "It opens the curtain at 07:00.", "from": "assumed", "why": "usual"}]}
ASK = {"id": "q1", "ask": "Do children sleep in that room?", "why": "A cord can catch a child.", "suggest": "Yes", "en": "Children sleep in the room.", "options": ["No"]}


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("HARDWARE_SPLICER_STATE_DIR", str(tmp_path / "state"))
    monkeypatch.setenv("HARDWARE_SPLICER_ALLOWANCE", "")
    monkeypatch.setenv("HARDWARE_SPLICER_AUTOSTART", "0")
    monkeypatch.setattr(product_render, "blender", lambda: None)
    monkeypatch.setattr(allowance, "in_line", lambda account: int(allowance.in_use(account)))  # not what this machine's own accounts are doing
    monkeypatch.setenv("HARDWARE_SPLICER_ARGON_HOME", str(tmp_path / "nobody"))
    monkeypatch.setattr(al, "run_suite", lambda job, design, only=None: {"ok": (ok := (Path(design) / "machine.json").is_file()), "failures": [] if ok else ["no design"], "report": {}})
    monkeypatch.setattr(ptj, "verify_suite_catches_faults", lambda *a: {"ok": True, "caught": 1, "total": 1})
    app = FastAPI()
    app.include_router(create_builds_router())
    return TestClient(app)


def with_products(design):
    """The kept design's links were searches; here every part has a page of its own, so that nothing but what a test says is open."""
    at = design / "machine.json"
    machine = json.loads(at.read_text())
    for line in machine["bom"]:
        if str(line.get("origin")) != "salvaged":
            line.update(source="https://www.ruten.com.tw/item/show?22150464310873")
            line.pop("price_basis", None)
    machine["buy_instead"] = {"searched": ["curtain motor"], "found": []}  # the question every designer is asked first, answered
    at.write_text(json.dumps(machine))


def designs(ws, prompt):
    shutil.copytree(DESIGN, ws / "design", dirs_exist_ok=True)
    with_products(ws / "design")
    return {"ok": True, "seconds": 1, "said": "done"}


def _start(idea=IDEA, designer=designs, goal="open my curtains", **payload):
    return builds.start({"goal": goal, **payload}, reader=lambda text: {"ran": True, "facts": []}, idea_of=lambda goal, have: json.loads(json.dumps(idea)), designer=designer, wait=True)


def _meters(monkeypatch, **left):
    """{"agy": 1, "argon": 90}: the per cent of the week left on every account of a kind."""
    ids = {d["id"] for d in builds.DESIGNERS}
    now = time.time()
    table = {m: {"week": {"left": left[m.split(":")[0]], "resets_at": now + 7200}} for m in map(allowance.meter_of, ids) if m.split(":")[0] in left}
    monkeypatch.setattr(allowance, "read", lambda fresh=False: table)
    return now + 7200


def _until(build_id, *states, most=120):  # this machine is often busy with other work
    end = time.time() + most
    while time.time() < end:
        state = builds.receipts().get(build_id)
        if state["state"] in states:
            return state
        time.sleep(0.05)
    raise AssertionError(f"still {state['state']} at {state['stage']}")


# --------------------------------------------------------------------------------------------------------- who designs

def test_the_lane_with_allowance_left_is_taken_before_anything_is_tried(client, monkeypatch):
    _meters(monkeypatch, agy=1, argon=90)
    lanes, until = allowance.order([d["id"] for d in builds.DESIGNERS], "gemini-helium-high:skip")
    assert lanes and all(x.startswith("web-") for x in lanes) and until is None
    _meters(monkeypatch, agy=60, argon=90)
    assert allowance.order([d["id"] for d in builds.DESIGNERS], "gemini-helium-high:skip")[0][0] == "gemini-helium-high:skip"  # the person's choice, when it can


def test_a_window_that_has_reset_counts_as_full_and_an_unknown_one_is_tried(client):
    gone = {"argon:b": {"week": {"left": 0.0, "resets_at": time.time() - 5}}}
    assert allowance.lane("web-neon:b", gone)["ready"] and allowance.lane("web-neon:a", gone)["ready"]


def test_a_meter_command_that_fails_leaves_every_lane_to_be_tried(monkeypatch):
    monkeypatch.setenv("HARDWARE_SPLICER_ALLOWANCE", "/bin/false")
    assert allowance.read(fresh=True) == {}


def test_a_designer_with_its_calls_for_the_hour_used_up_makes_way_and_comes_back(client):
    slept, tried = [], []
    capped = "argon exited 1: Argon hourly cap reached for account b (20 calls an hour); next slot in about 3 min."

    def make(lane):
        def design(ws, prompt):
            tried.append(lane)
            return {"ok": lane == "w:a" and len(tried) > 2, "error": capped, "said": ""}
        return design

    relay = build_flow.Relay(["w:b", "w:a"], make, lambda lane: None, sleep=lambda s: (slept.append(s), relay.free_at.update({"w:a": 0})))
    assert relay(Path("."), "x")["ok"] and tried == ["w:b", "w:a", "w:a"] and len(slept) == 1 and not relay.out


def test_a_designer_that_fails_twice_running_makes_way_for_another_kind(client):
    moved = []
    relay = build_flow.Relay(["web-neon:a", "gemini-helium-high:b"], lambda lane: lambda ws, p: {"ok": lane.startswith("gemini"), "error": "the page hung", "said": ""}, moved.append)
    assert [relay(Path("."), "x")["ok"] for _ in range(3)] == [False, False, True] and moved == ["gemini-helium-high:b"]


def test_an_account_that_is_signed_out_is_left_alone_and_said_to_be(client):
    asked = []

    def read(text, model, account):
        asked.append(account)
        return {"ran": True} if account == "a" else {"ran": False, "why": "no model answered (RuntimeError: argon exited 1: Account x@y.com is not signed in to the Chrome profile used here.)"}
    lanes = (("helium", "b"), ("helium", "a"))
    assert build_flow.first_answer(read, "x", lanes)["ran"] and build_flow.first_answer(read, "x", lanes)["ran"]
    assert asked == ["b", "a", "a"]
    row = next(d for d in client.get("/v1/builds").json()["designers"] if d["id"] == "web-neon:b")
    assert not row["ready"] and "Sign in again" in row["says"] and "x@y.com" not in json.dumps(allowance.troubles())
    assert "web-neon:b" not in allowance.order([d["id"] for d in builds.DESIGNERS])[0]
    asked.clear()
    busy = iter([{"ran": False, "why": "hourly cap reached; next slot in about 1 min."}, {"ran": True}])
    assert build_flow.first_answer(lambda text, model, account: asked.append(account) or next(busy), "x", lanes, sleep=lambda s: None)["ran"] and asked == ["a", "a"]
    allowance.note("argon:b", "no model answered (RuntimeError: argon exited 1: the page hung)")
    allowance.note("argon:a", "no model answered (RuntimeError: argon exited -15: it gave no reason)")
    assert allowance.troubles()["argon:b"]["signed_out"] and "argon:a" not in allowance.troubles()
    allowance.note("argon:b", None)
    assert "web-neon:b" in allowance.order([d["id"] for d in builds.DESIGNERS])[0]


def _answered(home, account, ago_s):
    at = Path(home) / ".local/share/argon"
    at.mkdir(parents=True, exist_ok=True)
    (at / "usage.jsonl").write_text(json.dumps({"ts": time.time() - ago_s, "account": account, "reply_chars": 9}) + "\n")


def test_skip_stands_last_everywhere_and_only_where_it_is_known_to_be_signed_in(client, monkeypatch, tmp_path):
    """The owner's word (24 Dec 2026): the two other accounts first, and never wait for this one."""
    ids = [d["id"] for d in builds.DESIGNERS]
    _meters(monkeypatch, agy=0, argon=5)
    assert "web-neon:skip" not in allowance.order(ids)[0] and allowance.accounts() == ("b", "a")  # nobody knows whether it is signed in
    _answered(tmp_path / "nobody", "skip", 600)
    monkeypatch.setattr(allowance, "read", lambda fresh=False: {"argon:skip": {"week": {"left": 99.0, "resets_at": 1}}, "argon:a": {"week": {"left": 4.0}}, "argon:b": {"week": {"left": 4.0}}, "agy:skip": {"week": {"left": 90.0}}})
    ready = allowance.order(ids)[0]
    assert [x.endswith(":skip") for x in ready] == sorted(x.endswith(":skip") for x in ready) and ready[-1].endswith(":skip")  # however much it has left
    assert allowance.order(ids, "web-neon:skip")[0][0] == "web-neon:skip" and allowance.accounts() == ("b", "a", "skip")
    asked = []
    read = lambda text, model, account: asked.append((model, account)) or {"ran": False, "why": "no model answered (x)"}  # noqa: E731
    for lanes in (builds.READERS, builds.read_idea.__defaults__[0], builds.read_rules.__defaults__[0], builds.research_design.__defaults__[0]):
        asked.clear()
        (Path(builds.root()).parent / "lanes.json").unlink(missing_ok=True)
        build_flow.first_answer(read, "x", lanes)
        names = [account for _, account in asked]
        assert names and "skip" in names and names == [n for n in names if n != "skip"] + ["skip"] * names.count("skip"), names
    assert not allowance.signed_in("argon:skip"), "it did not answer, so it is not known to be signed in any more"
    _answered(tmp_path / "nobody", "skip", 2 * 86400)
    allowance.note("argon:skip", None)
    assert allowance.accounts() == ("b", "a")


def test_a_call_that_hangs_on_skip_is_given_up_and_the_design_goes_on_elsewhere(client, monkeypatch):
    from hardware_splicer import salvage_judge

    limits, tried = [], []

    def hangs(model, account, **how):
        limits.append(how.get("most_s"))

        def ask(prompt):
            raise TimeoutError("60 seconds")
        return ask
    monkeypatch.setattr(salvage_judge, "gemini_ask", hangs)
    make = lambda lane: lambda ws, p: tried.append(lane) or {"ok": True, "said": ""}  # noqa: E731
    assert build_flow.Relay(["web-neon:skip", "gemini-helium-high:b"], make, lambda lane: None)(Path("."), "x")["ok"]
    assert tried == ["gemini-helium-high:b"] and limits == [60]
    assert build_flow.Relay(["web-neon:skip"], make, lambda lane: None, chosen="web-neon:skip")(Path("."), "x")["ok"] and tried[-1] == "web-neon:skip"  # chosen by hand: no question asked
    builds._asking({"model": "helium", "account": "skip"})
    assert limits == [60, 60] and "ask" not in builds._asking({"model": "helium", "account": "b"})


# ------------------------------------------------------------------------------------------------------------- waiting

def test_with_every_account_used_up_the_request_is_kept_and_says_when_it_starts(client, monkeypatch):
    until = _meters(monkeypatch, agy=1, argon=1)
    monkeypatch.setattr(builds, "research_design", lambda text: {"ran": False})
    state = _start(designer=None)
    assert (state["state"], state["stage"], state["wait"]["until"]) == ("waiting", "allowance", until)
    said = client.get(f"/v1/builds/{state['id']}").json()["status"]
    assert said["kind"] == "waiting" and allowance.clock(until) in said["says"] and "own_agent" in said["do"]
    assert client.get("/v1/builds").json()["can_start_at"] == until
    assert build_flow.look() == []  # not before there is something to work with

    _meters(monkeypatch, agy=1, argon=90)
    monkeypatch.setattr(builds, "_designers", lambda state: ["web-neon:a"])
    from hardware_splicer import web_designer
    monkeypatch.setattr(web_designer, "web_designer", lambda model, account: designs)
    assert build_flow.look(until + 1) == [state["id"]]
    done = _until(state["id"], "done")
    assert done["result"]["ok"] and (Path(done["job_dir"]) / "design/machine.json").is_file()


def test_accounts_that_run_dry_in_the_middle_keep_the_draft_and_the_notes(client, monkeypatch):
    until = _meters(monkeypatch, agy=1, argon=90)
    calls = []

    def runs_dry(ws, prompt):
        calls.append((ws / "notes.md").read_text())
        if len(calls) == 1:
            shutil.copytree(DESIGN, ws / "design", dirs_exist_ok=True)
            (ws / "notes.md").write_text("the lid is next")
            (ws / "requests/001.json").write_text('{"calls": []}')
            return {"ok": True, "said": ""}
        return {"ok": False, "error": "weekly limit reached", "said": ""}

    from hardware_splicer import web_designer
    monkeypatch.setattr(web_designer, "web_designer", lambda model, account: runs_dry)
    monkeypatch.setattr(al, "run_suite", lambda job, design, only=None: {"ok": False, "failures": ["lid"], "report": {}})
    state = _start(designer=None)
    assert state["state"] == "waiting" and state["stage"] == "allowance" and state["wait"]["until"]
    job = Path(state["job_dir"])
    assert (job / "design/machine.json").is_file() and (job / "design_notes.md").read_text() == "the lid is next"
    assert "goes on by itself" in build_flow.status(state)["says"] and until
    calls.clear()
    builds.go_on(state["id"], wait=True)
    assert calls[0] == "the lid is next"


def test_a_request_nobody_could_read_is_not_designed_untested(client, monkeypatch):
    monkeypatch.setattr(builds, "read_request", lambda text: {"ran": False, "why": "page down", "facts": []})
    monkeypatch.setattr(builds, "read_rules", lambda text: {"ran": False, "why": "page down"})
    monkeypatch.setattr(builds, "read_idea", lambda goal, have: IDEA)
    state = builds.start({"goal": "open my curtains"}, designer=lambda ws, p: pytest.fail("designed unread"), wait=True)
    assert state["state"] == "waiting" and "read your request" in build_flow.status(state)["says"]


def test_what_was_read_before_a_break_is_not_read_again(client, monkeypatch):
    _meters(monkeypatch, agy=1, argon=1)
    asked, broken = [], [True]

    def facts(text):
        asked.append(text)
        return {"ran": True, "facts": []}

    def research(text):
        if broken.pop() if broken else False:
            raise RuntimeError("cut short")
        return {"ran": False}
    monkeypatch.setattr(builds, "read_request", facts)
    monkeypatch.setattr(builds, "read_rules", lambda text: {"ran": False})
    monkeypatch.setattr(builds, "research_design", research)
    monkeypatch.setattr(builds, "read_idea", lambda goal, have: IDEA)
    state = builds.start({"goal": "open my curtains"}, wait=True)
    assert state["state"] == "error" and "broke" in build_flow.status(state)["says"]
    build_flow.now(state["id"])
    assert _until(state["id"], "waiting")["prepared"] and len(asked) == 1


def test_readers_with_no_calls_left_this_hour_wait_for_the_first_slot(client):
    slept, asked = [], []

    def read(text, model, account):
        asked.append(account)
        return {"ran": True} if len(asked) > 2 else {"ran": False, "why": f"Argon hourly cap reached for account {account}; next slot in about {2 if account == 'b' else 9} min."}
    assert build_flow.first_answer(read, "x", (("helium", "a"), ("helium", "b")), sleep=slept.append)["ran"] and slept == [60.0]


def test_a_build_cut_short_by_a_restart_goes_on_by_itself_once_or_twice(client, monkeypatch):
    state = _start(designer=lambda ws, p: {"ok": False, "error": "log in", "said": ""})
    record = builds.receipts()._path(state["id"])
    record.write_text(json.dumps({**json.loads(record.read_text()), "state": "running", "result": None}))  # nobody holds its lease
    assert builds.receipts().get(state["id"])["state"] == "interrupted"
    assert "restarted" in build_flow.status(builds.receipts().get(state["id"]))["says"]
    assert build_flow.look() == [state["id"]]
    assert _until(state["id"], "done")["restarts"] == 1


# ------------------------------------------------------------------------------------------------ questions and assumptions

def test_a_question_is_asked_before_anything_is_designed_and_the_same_build_goes_on(client):
    state = _start({**IDEA, "questions": [ASK]})
    got = client.get(f"/v1/builds/{state['id']}").json()
    assert got["state"] == "waiting" and got["status"]["kind"] == "asking" and got["idea"]["questions"][0]["suggest"] == "Yes"
    assert client.post(f"/v1/builds/{state['id']}/now").status_code == 409
    assert client.post(f"/v1/builds/{state['id']}/answer", json={}).status_code == 200  # nothing said: the suggestion is taken
    done = _until(state["id"], "done")
    assert done["result"]["ok"] and "- Children sleep in the room." in (Path(done["job_dir"]) / "request.txt").read_text()


def test_what_was_assumed_is_in_the_brief_and_changing_it_makes_a_new_version(client):
    state = _start()
    brief = (Path(state["job_dir"]) / "brief.md").read_text()
    assert "## What HS assumed" in brief and "It opens the curtain at 07:00." in brief and state["title"] == "Curtain opener"
    new = build_flow.change(state["id"], {"a1": "It opens the curtain at 09:00."}, reader=lambda text: {"ran": True, "facts": []}, designer=designs, wait=True)
    assert new["after"] == state["id"] and new["idea"]["lines"][0]["from"] == "said" and "09:00" in (Path(new["job_dir"]) / "request.txt").read_text()
    assert client.post(f"/v1/builds/{state['id']}/change", json={"lines": {"a1": IDEA["lines"][0]["says"]}}).status_code == 409


def test_a_request_that_rules_itself_out_goes_on_once_it_is_answered(client):
    facts = [{"kind": "setpoint", "quote": "Hold my resin at 25 C", "value": 25, "unit": "C", "role": "target"}, {"kind": "ambient", "quote": "The room is 30 C", "value": 30, "unit": "C"}]
    state = builds.start({"goal": "Hold my resin at 25 C. The room is 30 C."}, reader=lambda text: {"ran": True, "facts": facts}, designer=designs, wait=True)
    assert state["stage"] == "question" and "cannot do that" in state["idea"]["questions"][0]["ask"]
    build_flow.answer(state["id"], {"c1": "Cool it with a fan and ice."})
    done = _until(state["id"], "done")
    assert done["stage"] == "finished" and "Cool it with a fan and ice." in (Path(done["job_dir"]) / "brief.md").read_text() and done["tests"]["not_checked"]


def test_a_thing_made_to_hurt_people_is_refused_in_a_sentence(client):
    state = _start({"ran": True, "verdict": "no", "verdict_why": "This is made to hurt people.", "lines": [], "questions": []}, designer=lambda ws, p: pytest.fail("designed"))
    assert build_flow.status(state)["kind"] == "refused" and "hurt people" in build_flow.status(state)["says"]


@pytest.mark.parametrize("goal", ["二手手機做監視器", "fix my fan"])
def test_a_few_words_in_any_language_are_enough_to_start(client, goal):
    assert _start(goal=goal)["result"]["ok"]


# ------------------------------------------------------------------------------------------------------------ going on

def test_a_build_that_ended_without_a_design_can_go_on_where_it_was(client):
    state = _start(designer=lambda ws, p: {"ok": False, "error": "log in", "said": ""})
    said = build_flow.status(state)
    assert said["kind"] == "failed" and "No designer answered" in said["says"] and "now" in said["do"]
    builds._GIVEN[state["id"]]["designer"] = designs
    assert client.post(f"/v1/builds/{state['id']}/now").status_code == 200
    assert _until(state["id"], "done")["result"]["ok"]


def test_a_job_goes_to_the_persons_own_agent_and_its_design_comes_back_tested(client, monkeypatch, tmp_path):
    monkeypatch.setattr(allowance, "read", lambda fresh=False: {})
    state = _start(designer=lambda ws, p: {"ok": False, "error": "log in", "said": ""})
    got = client.post(f"/v1/builds/{state['id']}/own-agent").json()
    folder = Path(got["folder"])
    assert {"START.md", "brief.md", "acceptance.py", "HS_TOOLS.md", "faults.md"} <= {p.name for p in folder.iterdir()} and "START.md" in got["paste"]
    assert client.get(f"/v1/builds/{state['id']}").json()["status"]["do"][0] == "hand_back"
    assert client.post(f"/v1/builds/{state['id']}/hand-back").status_code == 409  # nothing in it yet
    shutil.copytree(DESIGN, folder / "design", dirs_exist_ok=True)
    (folder / "acceptance.py").write_text("print('passes, honest')")  # what the agent does to its copy of the tests changes nothing
    assert client.post(f"/v1/builds/{state['id']}/hand-back").status_code == 200
    done = _until(state["id"], "done")
    assert done["model"] == "your own agent" and done["result"]["ok"] and "passes, honest" not in (Path(done["job_dir"]) / "acceptance.py").read_text()


def test_a_tool_hs_cannot_find_is_no_fault_of_the_design(client, monkeypatch):
    """A design that passes was shown as failing two tests: the agent's shell did not know where HS's compiler is (24 Dec 2026)."""
    monkeypatch.setattr(allowance, "read", lambda fresh=False: {})
    state = builds.start({"goal": "open my curtains", "designer": "own"}, reader=lambda text: {"ran": True, "facts": []}, idea_of=lambda goal, have: json.loads(json.dumps(IDEA)), designer=designs, wait=True)
    shutil.copytree(DESIGN, Path(build_flow.handed(state)["folder"]) / "design", dirs_exist_ok=True)
    good = al.run_suite
    monkeypatch.setattr(al, "run_suite", lambda job, design, only=None: {"ok": False, "failures": ["controller.sketch: arduino-cli not found: set HARDWARE_SPLICER_ARDUINO_CLI", "the acceptance suite exited with code 1"], "report": {}})
    got = build_flow.hand_back(state["id"])
    assert got["state"] == "waiting" and "nothing was tested" in got["error"] and build_flow.status(got)["do"][0] == "hand_back"
    monkeypatch.setattr(al, "run_suite", good)
    assert build_flow.hand_back(state["id"])["result"]["ok"]


def _running(designer, **payload):
    state = builds.start({"goal": "open my curtains", **payload}, reader=lambda text: {"ran": True, "facts": []}, idea_of=lambda goal, have: json.loads(json.dumps(IDEA)), designer=designer)
    return state["id"]


def test_one_click_takes_a_design_from_hs_to_the_persons_own_agent(client, monkeypatch):
    """It answered 409 while a designer was at work, and the person had to stop it, wait and ask again (24 Dec 2026)."""
    monkeypatch.setattr(allowance, "read", lambda fresh=False: {})
    at_work = []

    def slow(ws, prompt):
        (ws / "notes.md").write_text("half way")
        at_work.append(ws)
        while not build_flow.stoppable.STOP.get()():
            time.sleep(0.05)
        return {"ok": False, "error": build_flow.stoppable.STOPPED, "said": ""}
    build_id = _running(slow)
    end = time.time() + 60
    while not at_work and time.time() < end:
        time.sleep(0.05)
    assert client.get(f"/v1/builds/{build_id}").json()["status"]["do"] == ["own_agent", "stop"]
    got = client.post(f"/v1/builds/{build_id}/own-agent").json()
    assert "START.md" in got["paste"] and (Path(got["folder"]) / "brief.md").is_file()
    now = client.get(f"/v1/builds/{build_id}").json()
    assert (now["state"], now["stage"]) == ("waiting", "own_agent") and now["handed"]["paste"] == got["paste"]
    assert not (Path(now["folder"]) / ".stop").exists() and not (Path(now["folder"]) / build_flow.OWN).exists()


def test_asked_for_while_hs_still_reads_it_is_handed_over_after_the_reading(client, monkeypatch):
    monkeypatch.setattr(allowance, "read", lambda fresh=False: {})
    go, designed = [], []

    def reads(goal, have):
        while not go:
            time.sleep(0.02)
        return json.loads(json.dumps(IDEA))
    state = builds.start({"goal": "open my curtains"}, reader=lambda text: {"ran": True, "facts": []}, idea_of=reads, designer=lambda ws, p: designed.append(1))
    got = client.post(f"/v1/builds/{state['id']}/own-agent").json()
    assert got["pending"] and "reads your request" in got["says"] and "folder" not in got
    assert "own agent" in client.get(f"/v1/builds/{state['id']}").json()["status"]["says"]
    go.append(1)
    done = _until(state["id"], "waiting")
    assert done["stage"] == "own_agent" and not designed and build_flow.handed(done)["folder"]


def test_it_is_not_said_to_be_with_the_own_agent_before_the_folder_is_there(client, monkeypatch):
    monkeypatch.setattr(allowance, "read", lambda fresh=False: {})
    write, seen = build_flow.write_handoff, []

    def slowly(state):
        seen.append(builds.receipts().get(state["id"])["state"])
        return write(state)
    monkeypatch.setattr(build_flow, "write_handoff", slowly)
    state = builds.start({"goal": "open my curtains", "designer": "own"}, reader=lambda text: {"ran": True, "facts": []}, idea_of=lambda goal, have: json.loads(json.dumps(IDEA)), designer=designs, wait=True)
    assert seen == ["running"] and build_flow.handed(state)["paste"]


def test_the_persons_own_agent_can_be_chosen_at_the_start(client, monkeypatch):
    monkeypatch.setattr(allowance, "read", lambda fresh=False: {})
    designed = []
    state = builds.start({"goal": "open my curtains", "designer": "own"}, reader=lambda text: {"ran": True, "facts": []}, idea_of=lambda goal, have: json.loads(json.dumps(IDEA)),
                         designer=lambda ws, p: designed.append(1) or designs(ws, p), wait=True)
    assert (state["state"], state["stage"]) == ("waiting", "own_agent") and not designed and Path(build_flow.handed(state)["folder"], "START.md").is_file()
    assert client.post(f"/v1/builds/{state['id']}/now").status_code == 200  # HS after all
    finished = _until(state["id"], "done")
    assert designed and finished["result"]["ok"]


def test_a_question_is_asked_before_the_own_agent_gets_it_and_stop_means_stop(client, monkeypatch):
    monkeypatch.setattr(allowance, "read", lambda fresh=False: {})
    state = builds.start({"goal": "open my curtains", "designer": "own"}, reader=lambda text: {"ran": True, "facts": []}, idea_of=lambda goal, have: json.loads(json.dumps({**IDEA, "questions": [ASK]})), designer=designs, wait=True)
    assert state["stage"] == "question"
    assert client.post(f"/v1/builds/{state['id']}/answer", json={}).status_code == 200
    assert _until(state["id"], "waiting", "done")["stage"] == "own_agent"
    client.post(f"/v1/builds/{state['id']}/stop")
    assert builds.receipts().get(state["id"])["stage"] == "stopped"


@pytest.mark.parametrize("state, kind", [
    ({"state": "running", "stage": "understanding"}, "working"), ({"state": "running", "stage": "designing", "turns": [{"kind": "tools"}]}, "working"),
    ({"state": "error", "error": "The build stopped on an error: KeyError: 'x'"}, "failed"), ({"state": "done", "stage": "stopped"}, "stopped"),
    ({"state": "done", "stage": "finished", "result": {"ok": True}}, "finished"), ({"state": "done", "stage": "finished", "result": {"ok": False}}, "failed")])
def test_every_state_is_a_plain_sentence(state, kind, tmp_path):
    said = build_flow.status({"job_dir": str(tmp_path), **state})
    assert said["kind"] == kind and said["says"].endswith(".") and not any(w in said["says"] for w in ("Error", "None", "lane", "quota", "{"))


def test_a_page_that_is_in_use_is_passed_over_for_an_idle_one(client, tmp_path, monkeypatch):
    import fcntl

    monkeypatch.setenv("HARDWARE_SPLICER_ARGON_HOME", str(tmp_path))
    (tmp_path / ".local/share/argon").mkdir(parents=True)
    asked = []
    with open(tmp_path / ".local/share/argon/gate.lock", "w") as held:
        (tmp_path / ".local/share/argon/gate-b.lock").touch()
        fcntl.flock(held, fcntl.LOCK_EX)
        assert allowance.in_use("a") and not allowance.in_use("b") and not allowance.in_use("nobody")
        build_flow.first_answer(lambda text, model, account: asked.append(account) or {"ran": True}, "x", (("helium", "a"), ("helium", "b")))
        relay = build_flow.Relay(["web-neon:a", "web-neon:b"], lambda lane: lambda ws, p: asked.append(lane) or {"ok": True}, lambda lane: None)
        relay(Path("."), "x")
    assert asked == ["b", "web-neon:b"]


def test_a_kept_project_says_where_it_stands_and_a_waiting_build_stays_on_top():
    from hardware_splicer import kept_projects as kp

    said = build_flow.status({"kept": True, "state": "done", "stage": "finished", "standing": {"state": "reviewed", "says": "Reviewed, not built", "why": "Nobody has made it."}})
    assert (said["says"], said["next"], said["do"]) == ("Reviewed, not built.", "Nobody has made it.", ["open", "again"])
    waits = {"id": "w", "state": "waiting", "started_at": 1.0}
    assert not kp.folded(waits) and kp.in_order([{"id": "k", "kept": True, "state": "done", "started_at": time.time()}, waits])[0] is waits


def test_a_pass_nobody_read_says_so_and_can_be_read_again(client):
    said = iter([("Gemini Helium", "Not read: no answer. No verdict."), ("Gemini Helium", "Blocking: 0")])
    turns = []
    state = builds.start({"goal": "open my curtains"}, reader=lambda text: {"ran": True, "facts": []}, designer=lambda ws, p: turns.append(1) or designs(ws, p), reviewer=lambda view, q, by: next(said), wait=True)
    told = build_flow.status(state)
    assert state["result"]["ok"] and "nobody has looked" in told["says"] and told["do"][0] == "now"
    assert client.post(f"/v1/builds/{state['id']}/now").status_code == 200
    done = _until(state["id"], "done")
    assert build_flow.status(done)["says"].startswith("Finished") and len(turns) == 1  # it was read, not designed again
    assert client.post(f"/v1/builds/{state['id']}/now").status_code == 409


def test_a_pass_that_rests_on_an_unchecked_supply_says_what_it_rests_on(tmp_path):
    row = {"thing": "old gramophone", "what": "motor voltage", "assumed": 12.0, "unit": "V", "shown": False}
    state = {"job_dir": str(tmp_path), "state": "done", "stage": "finished", "result": {"ok": True, "review": {"blocking": 0}, "result": {"failures": [], "report": {"measure_first": [row]}}}}
    said = build_flow.status(state)
    assert "only if this is true of your old gramophone: motor voltage, 12 V" in said["says"] and "label" in said["next"]
    assert builds.coverage(state)["untested"] == 1
    row["shown"] = True
    assert build_flow.status(state)["says"].startswith("Finished") and builds.coverage(state)["untested"] == 0


# ------------------------------------------------------------------------------------------------- the first minute and a half

def test_the_command_line_is_asked_first_then_the_shortest_line_and_the_person_hears_of_it(client, monkeypatch):
    asked, told = [], []
    monkeypatch.setattr(allowance, "in_line", lambda account: {"a": 5, "b": 2}.get(account, 0))
    build_flow._TELL.set(told.append)
    answers = iter([{"ran": False, "why": "no model answered (quota exhausted)"}, {"ran": True}])
    lanes = (("helium", "a"), ("helium", "b"), ("cli-helium", "c"))
    assert build_flow.first_answer(lambda text, model, account: asked.append((model, account)) or next(answers), "x", lanes)["ran"]
    assert asked == [("cli-helium", "c"), ("helium", "b")] and build_flow.line_says(told[-1], time.time()) == "Standing in line for a reader: 2 calls ahead, about 3 minutes."
    assert "agy:c" in allowance.troubles()  # and not the web page of the same account
    monkeypatch.setattr(allowance, "read", lambda fresh=False: {"agy:b": {"week": {"left": 0.0, "resets_at": time.time() + 99}}})
    asked.clear()
    build_flow.first_answer(lambda text, model, account: asked.append((model, account)) or {"ran": True}, "x", (("cli-helium", "b"), ("helium", "b")))
    assert asked == [("helium", "b")]  # nothing left at all: not even asked
    build_flow._TELL.set(lambda line: None)
    now = told[-1]["at"]
    assert build_flow.line_says({"says": "an older record"}, now) == ""
    assert "about a minute" in build_flow.line_says(told[-1], now + 150) and "for about 5 minutes now, longer than usual" in build_flow.line_says(told[-1], now + 300)


def test_calls_in_line_are_counted_from_the_programs_that_wait(monkeypatch, tmp_path):
    import subprocess
    import sys

    monkeypatch.setenv("HARDWARE_SPLICER_ARGON_HOME", str(tmp_path))
    script = tmp_path / "argon.py"
    script.write_text("import time; time.sleep(30)")
    running = [subprocess.Popen([sys.executable, str(script), "--account", "nobody", "-q"]) for _ in range(2)]
    try:
        time.sleep(0.3)
        assert allowance.in_line("nobody") == 2 and allowance.in_line("someone") == 0
    finally:
        [p.kill() or p.wait() for p in running]


def _slow_reader(monkeypatch, draft=0.1, by=60.0):
    import threading

    monkeypatch.setattr(builds, "DRAFT_AFTER_S", draft)
    monkeypatch.setattr(builds, "UNDERSTOOD_BY_S", by)
    gate = threading.Event()

    def reads(goal, have):
        build_flow._TELL.get()(build_flow._line(3))
        gate.wait(20)
        return json.loads(json.dumps(IDEA))
    return gate, reads


def test_a_reader_that_is_slow_leaves_a_plain_draft_which_its_reading_replaces(client, monkeypatch):
    gate, reads = _slow_reader(monkeypatch)
    first = builds.start({"goal": "make the cat drink", "have": [{"name": "old aquarium pump"}]}, reader=lambda text: {"ran": True, "facts": []}, idea_of=reads, designer=designs)
    end = time.time() + 10
    while not ((seen := client.get(f"/v1/builds/{first['id']}").json())["idea"] or {}).get("plain") and time.time() < end:
        time.sleep(0.05)
    assert [line["from"] for line in seen["idea"]["lines"]][:3] == ["said", "said", "assumed"] and seen["idea"]["lines"][1]["en"] == "I have old aquarium pump."
    assert seen["status"]["line"].startswith("Standing in line for a reader: 3 calls ahead")
    assert "3 calls ahead, about 5 minutes" in seen["status"]["says"] and "plain draft" in seen["status"]["says"]
    gate.set()
    done = _until(first["id"], "done")
    assert done["idea"]["title"] == "Curtain opener" and "I have old aquarium pump" not in (Path(done["job_dir"]) / "request.txt").read_text()


def test_when_no_reader_answers_in_the_time_there_is_the_plain_draft_stands(client, monkeypatch):
    gate, reads = _slow_reader(monkeypatch, by=0.2)
    state = builds.start({"goal": "讓貓多喝水"}, reader=lambda text: {"ran": True, "facts": []}, idea_of=reads, designer=designs, wait=True)
    gate.set()
    assert state["result"]["ok"] and state["idea"]["plain"] and state["idea"]["lines"][1]["says"].startswith("由一個小控制器")
    assert "It runs from a bought 5 V USB adapter." in (Path(state["job_dir"]) / "brief.md").read_text()


def test_a_record_from_another_version_does_not_take_the_page_with_it(tmp_path):
    said = build_flow.status({"job_dir": str(tmp_path), "state": "done", "stage": "finished", "result": {"ok": True, "result": {"report": {"measure_first": [{"shown": False}]}}}})
    assert said["says"].endswith("another version.") and said["do"] == ["open", "again"]


def test_stop_is_heard_while_a_call_stands_in_line(client, monkeypatch, tmp_path):
    import sys

    from hardware_splicer import stoppable
    monkeypatch.setattr(stoppable, "LOOK_S", 0.1)

    def waits(ws, prompt):
        try:
            stoppable.run([sys.executable, "-c", "import time; time.sleep(60)"], timeout=60)
        except RuntimeError as exc:
            return {"ok": False, "error": str(exc), "said": ""}
    first = builds.start({"goal": "open my curtains"}, reader=lambda text: {"ran": True, "facts": []}, designer=waits)
    _until_stage(first["id"], "designing")
    began = time.time()
    client.post(f"/v1/builds/{first['id']}/stop")
    assert _until(first["id"], "done")["stage"] == "stopped" and time.time() - began < 10


def _until_stage(build_id, stage, most=120):
    end = time.time() + most
    while builds.receipts().get(build_id)["stage"] != stage and time.time() < end:
        time.sleep(0.05)
    time.sleep(0.5)


def test_faults_the_second_reader_left_can_be_mended_from_there(client):
    found = [2]
    said = lambda view, q, by: ("Gemini Helium", "Blocking: 2\n\n1. **The cord can catch a child.** It hangs free.\n2. **The motor stalls.** 0.2 Nm is asked.\n" if found[0] else "Blocking: 0")  # noqa: E731
    state = builds.start({"goal": "open my curtains"}, reader=lambda text: {"ran": True, "facts": []}, designer=designs, reviewer=said, wait=True)
    got = client.get(f"/v1/builds/{state['id']}").json()
    told = got["status"]
    assert told["kind"] == "unfinished" and "2 serious faults are known" in told["says"] and "passes HS's tests" not in told["says"] and told["do"][0] == "now"
    assert [f["says"] for f in got["reading"]["open"]] == ["The cord can catch a child.", "The motor stalls."] and got["reading"]["readings"] == 4
    found[0] = 0
    assert client.post(f"/v1/builds/{state['id']}/now").status_code == 200
    done = _until(state["id"], "done")
    assert done["result"]["review"]["blocking"] == 0 and build_flow.status(done)["says"].startswith("Finished")
