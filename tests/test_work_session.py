"""A project somebody works on live, with an agent that is no model at all: the core has to stand without any of them."""
from __future__ import annotations

import base64
import json
import shutil
import sys
import time
from pathlib import Path

import pytest

from hardware_splicer import builds, kept_projects, work_agents, work_session, work_wall

pytestmark = pytest.mark.skipif(bool(work_wall.ready()), reason="no bubblewrap or socat here")

# It takes a line, does what the words in it say through the shell as a real agent would, and answers in lines of JSON.
FAKE = r'''
import json, os, subprocess, sys, threading, queue
lines, stop = queue.Queue(), threading.Event()
def hear():
    for l in sys.stdin:
        d = json.loads(l)
        if d.get("stop"): stop.set()
        else: lines.put(d["text"])
    lines.put(None)
threading.Thread(target=hear, daemon=True).start()
out = lambda **a: print(json.dumps(a), flush=True)
mem = os.path.expanduser("~/.fake"); n = len(os.listdir(mem)); open(f"{mem}/{n}", "w").close()
out(do="session", id=NAME + "-1")
while (text := lines.get()) is not None:
    open("/tmp/heard-" + NAME, "a").write(text + "\n=====\n")
    out(do="text", text=f"I heard: {text.splitlines()[-1]}")
    for k, line in enumerate(l[5:] for l in text.splitlines() if l.startswith("RUN: ")):
        out(do="step", id=f"{n}-{k}-{line[:9]}", what="run", command=line)
        p = subprocess.Popen(["bash", "-c", line], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, start_new_session=True)
        while p.poll() is None and not stop.wait(0.05): pass
        if stop.is_set(): p.kill()
        out(do="done", id=f"{n}-{k}-{line[:9]}", ok=p.returncode == 0, out=p.stdout.read() if not stop.is_set() else "")
    out(do="used", read=10, written=2, seconds=1)
    out(do="end", ok=True, text="")
    stop.clear()
'''


class Fake(work_agents.Plug):
    pays, stays, can = "nothing", True, {"shell": True, "resume": True, "hears": True}
    may = (True, "")

    def __init__(self, name: str, **more):
        self.id, self.label = name, name.capitalize()
        for k, v in more.items():
            setattr(self, k, v)

    def ready(self):
        return self.may

    def argv(self, turn):
        return ["/usr/bin/python3", "-c", f"NAME = {self.id!r}\n{FAKE}"]

    def memory(self):
        return (".fake",)

    def files(self):
        return {"pass.txt": b"the pass to the plan"}

    def say(self, text, pictures):
        return (json.dumps({"text": text}) + "\n").encode()

    def interrupt(self):
        return b'{"stop": true}\n'

    def read(self, line):
        return [work_agents.parsed(line)]


@pytest.fixture
def project(tmp_path, monkeypatch):
    monkeypatch.setenv("HARDWARE_SPLICER_STATE_DIR", str(tmp_path / "state"))
    monkeypatch.setattr(work_agents, "KNOWN", ())
    monkeypatch.setattr(work_agents, "_MADE", {})
    folder = tmp_path / "lamp"
    folder.mkdir()
    (folder / "project.json").write_text(json.dumps({"schema": "hs.project.v1", "slug": "lamp", "title": "A lamp", "summary": "A small lamp.", "goal": "A small lamp out of an old router.", "standing": {"state": "reviewed", "says": "Reviewed, not built", "why": "Two readers."},
        "parts": [{"name": "Lid, printed", "qty": 1, "from": "own"}, {"name": "Router adapter", "qty": 1, "from": "salvage", "donor": "router"}], "tests": [{"says": "It does not tip", "result": "passed", "how": "calculated"}],
        "reviews": [{"by": "a reader", "on": "2026-12-24", "verdict": "fine"}], "open": [{"says": "Heat was not measured", "blocks": True}]}), encoding="utf-8")
    yield kept_projects.keep(folder)
    work_session.close_all()


def until(s, what, seconds=30):
    end = time.time() + seconds
    while time.time() < end:
        if found := what():
            return found
        time.sleep(0.05)
    raise AssertionError([e for e in s.events][-12:])


def rests(s):
    return until(s, lambda: s.state == "resting" and s.events[-1])


CHANGE = """RUN: python3 -c "import json; p = 'design/project.json'; d = json.load(open(p)); d['parts'][0]['note'] = '2 mm'; d['tests'][0]['result'] = 'passed'; d['open'] = []; d['standing']['says'] = 'Finished and tested'; json.dump(d, open(p, 'w'))" """


def test_a_sentence_becomes_work_events_and_a_version_whose_standing_is_hs_own(project):
    work_agents.add(Fake("ann"))
    s = work_session.of(project)
    s.say(project, f"Make this one thinner\n{CHANGE}", {"kind": "part", "name": "Lid, printed"})
    rests(s)
    kinds = [e["kind"] for e in s.events]
    assert {"person", "say", "do", "did", "change", "file", "state"} <= set(kinds)
    assert next(e for e in s.events if e["kind"] == "change") | {"n": 0, "at": 0} == {"n": 0, "at": 0, "by": "agent", "kind": "change", "says": "Changed for Lid, printed: the note", "about": {"kind": "part", "name": "Lid, printed"}}
    heard = (s.own / "scratch/heard-ann").read_text()
    assert 'points at the part "Lid, printed"' in heard and "HS judges the design, you do not" in heard
    # nothing in the kept project moved, and HS looked at the copy by itself
    assert json.loads((Path(project["job_dir"]) / "design/project.json").read_text())["parts"][0].get("note") is None
    until(s, lambda: s.about()["judged"])

    from hardware_splicer import work_judge

    new = work_judge.keep(s)
    kept = kept_projects.view(new)
    assert new["version"] == 2 and kept["parts"][0]["note"] == "2 mm"
    assert kept["standing"]["state"] == "design" and "Changed since version 1" in kept["standing"]["says"]
    assert kept["tests"][0]["result"] == "not_tested" and "Passed on version 1" in kept["tests"][0]["note"]
    assert kept["open"][0]["blocks"] and kept["open"][0]["says"].startswith("Heat was not measured")
    assert work_session.of(new) is s  # the same project, in all its versions


def test_the_person_is_heard_in_the_middle_and_stop_stops_within_seconds(project):
    work_agents.add(Fake("ann"))
    s = work_session.of(project)
    s.say(project, "Begin\nRUN: sleep 60")
    until(s, lambda: any(e["kind"] == "do" for e in s.events))
    s.say(project, "And blue, please")
    began = time.time()
    s.stop()
    rests(s)
    assert time.time() - began < 4 and s.events[-1]["state"] == "stopped" and s.events[-1]["says"] == "You stopped it."
    s.say(project, "Go on")
    until(s, lambda: "I heard: Go on" in [e["says"] for e in s.events])
    assert "And blue, please" in (s.own / "scratch/heard-ann").read_text()


def test_an_agent_that_does_not_stop_is_ended(project):
    work_agents.add(Fake("deaf", interrupt=lambda: b'{"text": "no"}\n'))
    s = work_session.of(project)
    s.say(project, "Begin\nRUN: sleep 60")
    until(s, lambda: any(e["kind"] == "do" for e in s.events))
    began = time.time()
    s.stop()
    rests(s)
    assert time.time() - began < 6 and s.proc is None


def test_an_agent_that_cannot_hear_gets_the_sentence_after_its_step(project):
    work_agents.add(Fake("ann", can={"shell": True, "hears": False}))
    s = work_session.of(project)
    s.say(project, "Begin\nRUN: sleep 1")
    until(s, lambda: any(e["kind"] == "do" for e in s.events))
    s.say(project, "And blue")
    assert s.about()["waiting"] == 1
    until(s, lambda: "I heard: And blue" in [e["says"] for e in s.events])


def test_another_agent_takes_over_with_all_that_was_said_and_the_first_comes_back(project):
    ann, bob = Fake("ann"), Fake("bob")
    work_agents.add(ann), work_agents.add(bob)
    s = work_session.of(project)
    s.say(project, "The lid must be green, because the owner likes it\nRUN: echo '- the lid is green' >> notes.md", agent="ann")
    rests(s)
    s.say(project, "What colour is the lid?", agent="bob")
    rests(s)
    bob_heard = (s.own / "scratch/heard-bob").read_text()
    assert "This project was worked on before you" in bob_heard and "The lid must be green" in bob_heard and "- Ann (about Lid, printed): I heard" in bob_heard
    assert not (s.own / "memory/bob/fake/ann").exists() and "the lid is green" in (s.desk / "notes.md").read_text()
    s.say(project, "And now?", agent="ann")
    rests(s)
    last = (s.own / "scratch/heard-ann").read_text().split("=====")[-2]
    assert "Since you last worked here" in last and "What colour is the lid?" in last and "The lid must be green" not in last


def test_a_project_is_gone_on_with_the_next_day(project):
    work_agents.add(Fake("ann"))
    s = work_session.of(project)
    s.say(project, "Monday")
    rests(s)
    work_session.close_all()
    again = work_session.of(project)
    assert again is not s and [e["says"] for e in again.events] == [e["says"] for e in s.events]
    again.say(project, "Tuesday")
    rests(again)
    assert again.meta["sessions"]["ann"]["id"] == "ann-1" and len(list((again.own / "memory/ann/fake").iterdir())) == 2
    assert "HS judges the design" not in (again.own / "scratch/heard-ann").read_text().split("=====")[1]


def test_a_change_on_the_screen_reaches_the_desk_and_the_agent(project):
    work_agents.add(Fake("ann"))
    s = work_session.of(project)
    s.say(project, "Begin")
    rests(s)
    s.joined({"taken": [{"name": "Speaker", "map": "phone", "module": "speaker", "device": "Xiaomi"}]})
    assert json.loads((s.desk / "splice.json").read_text())["taken"][0]["name"] == "Speaker"
    assert s.events[-1]["kind"] == "told" and s.events[-1]["about"] == {"kind": "part", "name": "Speaker"}
    s.say(project, "Go on")
    rests(s)
    assert "took Speaker into the design" in (s.own / "scratch/heard-ann").read_text()


def test_nobody_is_let_in_when_the_allowance_is_short_or_the_walls_are_missing(project, monkeypatch):
    ann = Fake("ann", may=(False, "Under the floor."))
    work_agents.add(ann)
    s = work_session.of(project)
    with pytest.raises(work_session.NotNow, match="Under the floor"):
        s.say(project, "Begin", agent="ann")
    with pytest.raises(work_session.NotNow, match="no agent"):
        s.say(project, "Begin")
    ann.may = (True, "")
    monkeypatch.setattr(work_wall.shutil, "which", lambda name: None)
    with pytest.raises(work_session.NotNow, match="bubblewrap"):
        s.say(project, "Begin")
    assert s.proc is None


def test_the_work_ends_when_the_allowance_falls_under_the_floor_or_it_would_cost(project, monkeypatch):
    monkeypatch.setattr(work_session, "ALLOWANCE_S", 0.5)
    ann = Fake("ann")
    work_agents.add(ann)
    s = work_session.of(project)
    s.say(project, "Begin\nRUN: sleep 60")
    until(s, lambda: any(e["kind"] == "do" for e in s.events))
    ann.may = (False, "Under the floor.")
    rests(s)
    assert s.events[-1]["says"] == "Under the floor."
    ann.may, ann.read = (True, ""), lambda line: [{"do": "pays", "says": "It would cost."}]
    s.leave()
    s.say(project, "Go on")
    rests(s)
    assert s.events[-1]["says"] == "It would cost." and s.proc is None


def test_an_agent_from_outside_writes_the_same_events(project):
    s = work_session.of(project)
    s.outside(project, "My terminal", "come", "")
    assert s.about()["state"] == "working" and s.about()["outside"] == "My terminal"
    s.outside(project, "My terminal", "do", "Drawing the lid, printed", step="1")
    assert s.events[-1]["about"] == {"kind": "part", "name": "Lid, printed"}
    (s.desk / "design/lid.stl").write_text("solid lid")
    s.outside(project, "My terminal", "go", "")
    assert any(e["kind"] == "file" and e["files"][0] == {"path": "design/lid.stl", "is": "new", "shows": "model"} for e in s.events) and s.state == "resting"


def test_a_new_project_begins_on_the_desk_with_the_persons_own_words(project, monkeypatch):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from hardware_splicer.builds_api import create_builds_router
    from hardware_splicer.work_api import create_work_router

    monkeypatch.setenv("HARDWARE_SPLICER_AUTOSTART", "0")
    monkeypatch.setattr(builds, "designers", lambda: [])
    app = FastAPI()
    app.include_router(create_work_router()), app.include_router(create_builds_router())
    web = TestClient(app)
    asked = {"goal": "A box that runs an old phone without its battery", "have": [{"name": "Xiaomi 11 Lite 5G"}], "budget_ntd": 600, "work": "session", "splice": {"taken": [{"name": "Main board", "module": "main_board", "device": "Xiaomi 11 Lite 5G"}]}}
    made = web.post("/v1/builds", json=asked).json()
    assert made["state"] == "waiting" and "no agent" in made["session_waits"]  # nobody is there: the project is, all the same
    work_agents.add(Fake("ann"))
    made = web.post("/v1/builds", json=asked).json()
    at = f"/v1/builds/{made['id']}"
    assert made["session_waits"] is None and web.get(at).json()["state"] != "running"
    work_agents.add(Fake("bob")), work_agents.add(Fake("cy", may=(False, "Cy is not signed in.")))
    assert [(a["id"], a["say"], a["ready"], a["why"]) for a in web.get("/v1/builds/agents").json()["agents"]] == [("ann", "Ann", True, None), ("bob", "Bob", True, None), ("cy", "Cy", False, "Cy is not signed in.")]
    other = web.post("/v1/builds", json=asked | {"who": "bob"}).json()  # the one whom the person saw beside the button
    rests(work_session.of(builds.receipts().get(other["id"])))
    assert web.get(f"/v1/builds/{other['id']}/session").json()["who"]["say"] == "Bob"
    s = work_session.of(builds.receipts().get(made["id"]))
    rests(s)
    got = web.get(f"{at}/session").json()
    assert got["says"][0]["by"] == "person" and got["says"][0]["text"] == asked["goal"] and got["state"] == "waiting" and got["who"]["say"] == "Ann"
    assert "Main board" in (s.desk / "brief.md").read_text() and web.get(f"{at}/splice").json()["taken"][0]["name"] == "Main board"
    assert web.post(f"{at}/session/say", json={"text": "RUN: echo '{\"bom\": [{\"item\": \"Fuse, 5 A\", \"qty\": 1}]}' > design/machine.json"}).status_code == 200
    rests(s)
    assert web.get(f"{at}/made").json()["live"] and "Fuse, 5 A" in web.get(f"{at}/made").text


def test_a_thread_left_over_puts_no_real_agent_among_the_ones_known_now(monkeypatch):
    now: dict = {}

    class Slow(Fake):
        def __init__(self):
            super().__init__("slow")
            monkeypatch.setattr(work_agents, "KNOWN", ())  # what the next test does while this one is still being made
            monkeypatch.setattr(work_agents, "_MADE", now)
    monkeypatch.setitem(sys.modules, "slow_agent", type("M", (), {"Slow": Slow}))
    monkeypatch.setattr(work_agents, "KNOWN", (("slow_agent", "Slow"),))
    monkeypatch.setattr(work_agents, "_MADE", {})
    assert [p.id for p in work_agents.every()] == ["slow"] and now == {} and work_agents.first() is None


def test_nobody_is_let_in_where_the_program_is_there_but_walls_are_forbidden(tmp_path, monkeypatch):
    from hardware_splicer import work_wall

    for name, code in (("bwrap", 1), ("socat", 0)):
        (tmp_path / name).write_text(f"#!/bin/sh\nexit {code}\n")
        (tmp_path / name).chmod(0o755)
    assert work_wall.ready() == ""
    monkeypatch.setenv("PATH", str(tmp_path))
    assert "does not let a program make walls" in work_wall.ready()


def test_the_first_turn_of_a_new_project_is_one_question_and_the_person_says_go_on(project, monkeypatch):
    from hardware_splicer import price_evidence, work_api, work_judge

    looked, heard = [], []
    monkeypatch.setattr(work_judge, "look", lambda s: looked.append(1))
    monkeypatch.setattr(price_evidence, "look_kept", lambda url, get, cache: price_evidence._record(url, "not_checked", "no answer from the shop"))
    ann = Fake("ann")
    ann.say = lambda text, pictures: heard.append(text) or Fake.say(ann, text, pictures)
    work_agents.add(ann)
    state = builds.start({"goal": "A box that runs an old phone without its battery", "have": [{"name": "Xiaomi 11 Lite 5G"}], "work": "session"})
    s = work_session.of(state)
    s.set_up(state)
    assert s.meta["first"] == "open"
    s.say(state, """RUN: echo '{"buy_instead": {"answer": "build", "why": "none has the plug", "searched": ["x"], "found": [{"item": "A bench supply", "source": "https://shop.example.com/psu", "unit_price_ntd": 900, "does": "all"}]}}' > design/machine.json""")
    rests(s)
    assert "THIS TURN IS ONLY ONE QUESTION" in heard[0] and "Draw nothing" in heard[0]
    got = work_api._whole(state, s, choices=False)
    assert got["first"] == "asked" and got["state"] == "waiting" and not looked  # nothing is drawn, so there is nothing to judge
    until(s, lambda: any("HS opened the 1 page named: none is a product at the price given" in e["says"] for e in s.events))
    s.say(state, "Go on with what you propose.")
    rests(s)
    assert "The person has read your first answer" in heard[1] and "ONLY ONE QUESTION" not in heard[1] and s.meta["first"] == "done"
    s.say(state, "Make it red.")
    rests(s)
    assert "first answer" not in heard[2]


def test_what_was_found_finished_is_not_forgotten_when_the_parts_list_is_written_anew(project, monkeypatch):
    from hardware_splicer import not_finished, price_evidence, work_api, work_judge

    monkeypatch.setattr(work_judge, "look", lambda s: None)
    monkeypatch.setattr(price_evidence, "look_kept", lambda url, get, cache: price_evidence._record(url, "product", name="A fan with a thermostat", ntd=[315.0, 315.0], delivery_ntd=50.0))
    work_agents.add(Fake("ann"))
    state = builds.start({"goal": "A small fan that comes on when it is warm", "work": "session"})
    s = work_session.of(state)
    s.set_up(state)
    s.say(state, """RUN: echo '{"buy_instead": {"answer": "buy", "why": "cheaper", "searched": ["fan"], "found": [{"item": "A fan with a thermostat", "source": "https://shop.example.com/fan", "unit_price_ntd": 315, "does": "all"}]}}' > design/machine.json""")
    rests(s)
    until(s, lambda: any("HS opened the 1 page named" in e["says"] for e in s.events))
    s.say(state, """RUN: echo '{"name": "fan", "bom": [{"item": "a fan", "unit_price_ntd": 100, "origin": "new"}]}' > design/machine.json""")
    rests(s)
    for at in (s.desk, s.own / "seen"):  # the agent reads it again too
        machine = json.loads((at / "design/machine.json").read_text())
        assert machine["bom"] and machine["buy_instead"]["found"][0]["item"] == "A fan with a thermostat"
    says = " ".join(p["says"] for p in not_finished.open_points(work_api.live(state)))
    assert "nobody has looked whether a finished product does this" not in says and "it can be bought finished" in says
    s.say(state, """RUN: echo '{"name": "fan", "bom": [{"item": "a fan"}], "buy_instead": {"answer": "build", "searched": ["other words"], "found": []}}' > design/machine.json""")
    rests(s)
    kept = json.loads((s.own / "seen/design/machine.json").read_text())["buy_instead"]
    assert kept["answer"] == "build" and len(kept["found"]) == 1  # another opinion is the agent's to have; a page HS has opened stays


def test_a_look_that_breaks_is_told_in_the_conversation(project, monkeypatch):
    from hardware_splicer import work_judge

    work_agents.add(Fake("ann"))
    s = work_session.of(project)
    monkeypatch.setattr(work_judge, "look", lambda s: {}["gone"])
    s.say(project, "RUN: echo x > design/notes.txt")
    rests(s)
    until(s, lambda: any("HS's own check of what lies on the desk broke" in e["says"] for e in s.events))
    assert s.about()["judged"]["checks"][0]["state"] == "broke"


def test_no_agent_is_named_in_the_core():
    src = Path(work_session.__file__).parent
    for name in ("work_session", "work_brief", "work_words", "work_wall", "work_web", "work_judge", "work_door", "work_api"):
        text = (src / f"{name}.py").read_text().lower()
        assert not [w for w in ("claude", "codex", "gemini", "anthropic", "openai") if w in text.replace("claude_thinks", "")], name


@pytest.mark.parametrize("act, doing, says", [
    ({"what": "run", "command": "cd design && cad-python cad/build.py && ls"}, "draw", "Drawing the solid parts"),
    ({"what": "run", "command": "kicad-cli pcb drc board.kicad_pcb", "says": "Find general help"}, "check", "Having KiCad check the board"),
    ({"what": "run", "command": "hs-job help wiring; hs-job help world"}, "learn", "Reading how HS wants a design written"),
    ({"what": "run", "command": "cat notes.md"}, "look", "Reading its notes"),
    ({"what": "run", "command": "echo blender is a word here, not a program"}, "other", "Working in the folder"),
    ({"what": "write", "path": "design/cad/build.py"}, "draw", "Drawing the script build"),
    ({"what": "read", "path": "/hs/skills/hs/blender-studio-render.md"}, "learn", "Reading how HS wants a design written")])
def test_a_step_is_told_by_its_program_and_file_not_by_the_agents_sentence(tmp_path, act, doing, says):
    from hardware_splicer import work_words

    (tmp_path / "notes.md").write_text("x")
    got = work_words.doing_of(act, tmp_path)
    assert (got["doing"], got["says"]) == (doing, says) and got["doing"] in work_words.DOING


def test_a_project_on_the_desk_keeps_what_the_person_has_when_its_rules_change(project):
    from hardware_splicer import agent_job

    made = builds.start({"goal": "A box that runs an old phone without its battery", "have": [{"name": "Xiaomi 11 Lite 5G"}, {"name": "12 V 3 A adapter"}], "budget_ntd": 600, "work": "session"})
    s = work_session.of(made)
    s.set_up(made)
    agent_job.change(s.desk, add="It should also have a light")
    assert "12 V 3 A adapter" in (s.desk / "inventory.json").read_text()


def test_a_model_that_only_chats_works_through_hands_in_the_walls(project):
    from hardware_splicer.work_agent_web import GeminiWeb

    asked = []
    replies = iter(["I would start by looking.", "```\n@@SAY\nI look first.\n@@END\n@@RUN\ncat notes.md; ls -A /hs/agent\n@@END\n@@DONE\n@@END\n```",
                    "@@FILE design/lid.md\nthe lid &lt;is&gt; 2 mm\n@@END\n@@SAY\nDone.\n@@END\n@@DONE\n@@END", "@@SAY\nStill 2 mm.\n@@END\n@@DONE\n@@END"])

    class Chat(GeminiWeb):
        def ready(self):
            return True, ""

        def think(self, text, files, model, stopped):
            asked.append(text)
            return next(replies)

    work_agents.add(Chat())
    s = work_session.of(project)
    s.say(project, "Write down how thick the lid is")
    rests(s)
    assert "You are not done" in asked[2] and "held no block" in asked[1] and "Notes: A lamp" in asked[2] and ".loop" not in asked[2].split("RUN ended with")[1]
    assert (s.own / "seen/design/lid.md").read_text() == "the lid <is> 2 mm\n"
    assert [e["says"] for e in s.events if e["kind"] == "say"] == ["I look first.", "Done."]
    s.leave()
    s.say(project, "And now?")
    rests(s)
    assert "Write down how thick" in asked[3] and "And now?" in asked[3]


def test_the_codex_plug_reads_its_program_s_lines_and_never_a_key(tmp_path, monkeypatch):
    from hardware_splicer import work_agent_codex as c

    monkeypatch.setenv("HARDWARE_SPLICER_CODEX_HOME", str(tmp_path))
    monkeypatch.setattr(c.shutil, "which", lambda name: f"/x/{name}")
    (tmp_path / "auth.json").write_text(json.dumps({"auth_mode": "apikey", "OPENAI_API_KEY": "sk"}))
    plug = c.Codex()
    assert not plug.ready()[0] and "billed" in plug.ready()[1]
    good = base64.urlsafe_b64encode(json.dumps({"exp": time.time() + 9000}).encode()).decode()
    (tmp_path / "auth.json").write_text(json.dumps({"auth_mode": "chatgpt", "OPENAI_API_KEY": None, "tokens": {"access_token": f"a.{good}.c", "refresh_token": "THE-LONG-ONE"}}))
    monkeypatch.setattr(c.allowance, "read", lambda fresh=False: {"codex:.codex": {"week": {"left": 90.0}, "session": {"left": 90.0}}})
    assert not plug.ready()[0] and plug.ready()[1].startswith("Not tried here")
    monkeypatch.setenv("HARDWARE_SPLICER_TRY_CODEX", "1")
    assert plug.ready() == (True, "") and b"THE-LONG-ONE" not in plug.files()[".codex/auth.json"]
    acts = [a for line in ('{"type":"thread.started","thread_id":"t1"}', '{"type":"item.started","item":{"id":"i1","type":"command_execution","command":"ls"}}',
                           '{"type":"item.completed","item":{"id":"i1","type":"command_execution","exit_code":1,"aggregated_output":"no"}}', '{"type":"item.completed","item":{"id":"i2","type":"agent_message","text":"hi"}}',
                           '{"type":"turn.completed","usage":{"input_tokens":5,"output_tokens":2}}') for a in plug.read(line)]
    assert [a["do"] for a in acts] == ["session", "step", "done", "text", "used", "end"] and acts[2]["ok"] is False


def test_an_agent_in_a_terminal_works_in_the_project_through_the_running_app(project, monkeypatch):
    import threading

    import uvicorn
    from fastapi import FastAPI

    from hardware_splicer import agent_job_mcp
    from hardware_splicer.work_api import create_work_router

    app = FastAPI()
    app.include_router(create_work_router())
    server = uvicorn.Server(uvicorn.Config(app, port=0, log_level="error"))
    threading.Thread(target=server.run, daemon=True).start()
    end = time.time() + 10
    while not server.started and time.time() < end:
        time.sleep(0.05)
    monkeypatch.setenv("HARDWARE_SPLICER_APP", f"http://127.0.0.1:{server.servers[0].sockets[0].getsockname()[1]}")
    use = lambda **a: agent_job_mcp.TOOLS["hs_work"][2]({"project": project["id"], "who": "Terminal", **a})  # noqa: E731
    try:
        assert use(kind="say", says="hello")["error"] == "Come in first."
        came = use(kind="come")
        (Path(came["folder"]) / "design/lid.stl").write_text("solid lid")
        use(kind="do", says="Drawing the lid", part="Lid, printed", id="1")
        s = work_session.of(project)
        s.say(project, "Not blue")
        got = use(kind="go", after=came["n"])
        assert [h["text"] for h in got["heard"]] == ["Not blue"] and any(e["kind"] == "file" for e in s.events) and s.state == "resting"
        use(kind="come")
        s.stop()
        assert s.state == "resting" and use(kind="say", says="still here")["error"] == "Come in first."
    finally:
        server.should_exit = True


def test_kicads_faults_are_said_for_the_check_that_ran():
    from hardware_splicer.work_words import findings

    says = lambda command, out: [f["says"] for f in findings(command, out)]  # noqa: E731
    assert says("cd design && kicad-cli sch erc a.kicad_sch", "Found 20 violations\n") == ["KiCad finds 20 faults in the circuit"]
    assert says("kicad-cli pcb drc a.kicad_pcb", "Found 1 violations\nFound 2 unconnected items") == ["KiCad finds 1 fault on the board", "KiCad finds 2 connections not laid yet"]
    assert says("kicad-cli pcb drc a.kicad_pcb", "Found 0 violations\nFound 0 unconnected items") == ["KiCad finds no fault on the board"]
    assert says("cat report.txt", "Found 9 violations") == [] and says("kicad-cli pcb drc a", "crashed") == []


def test_the_agents_rules_are_tested_only_where_the_person_said_so_and_are_called_its_own(project):
    from hardware_splicer import agent_job, work_judge

    made = builds.start({"goal": "A lamp that switches off after 30 minutes. It blinks when the button is pressed.", "have": [], "budget_ntd": 600, "work": "session"})
    s, job = work_session.of(made), Path(made["job_dir"])
    s.set_up(made)
    signals = {"button": {"kind": "event", "momentary": True}, "lamp": {"kind": "output"}, "song": {"kind": "output"}}
    when = lambda quote, then, **more: {"type": "when", "quote": quote, "when": {"all": [{"signal": "button", "op": "on"}]}, "then": {"all": [{"signal": then, "op": "on"}]}, **more}  # noqa: E731
    (s.desk / "rules.json").write_text(json.dumps({"signals": signals, "rules": [when("It blinks when the button is pressed", "lamp"), when("it plays a song all night", "song")]}))
    s.look(whole=True)
    work_judge._rules(s.own / "seen", job)
    kept = (agent_job.load(job / agent_job.SPEC) or {}).get("rules") or []
    assert [r["quote"] for r in kept] == ["It blinks when the button is pressed"] and agent_job.load(job / agent_job.META)["rules_by"] == work_judge.BY_THE_DESIGNER
    # rules of a reader who is not the designer stay as they are
    agent_job.save(job / agent_job.META, {**agent_job.load(job / agent_job.META), "rules_by": "a second reader"})
    before = (job / "acceptance.py").read_text()
    (s.desk / "rules.json").write_text(json.dumps({"signals": signals, "rules": []}))
    s.look(whole=True)
    work_judge._rules(s.own / "seen", job)
    assert (job / "acceptance.py").read_text() == before and agent_job.load(job / agent_job.META)["rules_by"] == "a second reader"


def test_what_the_person_said_later_is_tested_and_nobody_can_put_words_into_their_mouth(project):
    from hardware_splicer import agent_job, work_judge

    made = builds.start({"goal": "Move a phone slowly along a shelf, for videos.", "have": [], "budget_ntd": 900, "work": "session"})
    s, job = work_session.of(made), Path(made["job_dir"])
    s.set_up(made)
    s.tell("person", "person", "Go on, please. My phone weighs about 200 g, and I want one button to start and stop it.")
    s.tell("agent", "say", "I want it painted red.")
    toggle = lambda quote, output: {"type": "toggle", "quote": quote, "event": "button", "output": output}  # noqa: E731
    (s.desk / "rules.json").write_text(json.dumps({"signals": {"button": {"kind": "event", "momentary": True}, "moving": {"kind": "output"}, "red": {"kind": "output"}},
                                                   "rules": [toggle("I want one button to start and stop it", "moving"), toggle("I want it painted red", "red")]}))
    (s.desk / "request.txt").write_text((s.desk / "request.txt").read_text() + " It must fly.")
    s.look(whole=True)
    said = work_judge.said_by_person(s)
    assert work_judge._rules(s.own / "seen", job, said) == ""
    goal, spec = agent_job.load(job / agent_job.META)["goal"], agent_job.load(job / agent_job.SPEC)
    assert goal == "Move a phone slowly along a shelf, for videos. My phone weighs about 200 g, and I want one button to start and stop it."
    assert [r["quote"] for r in spec["rules"]] == ["I want one button to start and stop it"]
    assert not any(r["what"] == "max_mass_g" for r in agent_job.limits(job))  # what their phone weighs is no limit for the machine
    changes = len(agent_job.load(job / agent_job.META)["changes"])
    assert work_judge._rules(s.own / "seen", job, said) == "" and len(agent_job.load(job / agent_job.META)["changes"]) == changes  # nothing new, nothing written


def test_how_the_tests_of_a_kept_design_ended_is_said_in_the_conversation(project):
    from hardware_splicer import work_judge

    s = work_session.of(project)
    s.set_up(project)
    work_judge._tested(s, {"id": project["id"], "state": "done", "result": {"result": {"failures": []}}})
    assert s.events[-1]["says"].startswith("Kept and tested: ") and "Nothing has been built" in s.events[-1]["says"]
    work_judge._tested(s, {"id": project["id"], "state": "done", "result": {"result": {"failures": ["too heavy"]}}})
    assert s.events[-1]["says"] == "Kept and tested. 1 of HS's tests finds a fault: too heavy"
    work_judge._tested(s, {"id": project["id"], "state": "waiting", "error": "HS could not take the design in: no list"})
    assert s.events[-1]["says"].endswith("no list")


def test_a_stream_ends_and_goes_on_where_it_was_and_a_new_hs_waits_for_the_old_one(project, monkeypatch):
    import fcntl
    import os
    import threading

    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from hardware_splicer import work_api

    monkeypatch.setattr(work_api, "STREAM_S", 1.0)
    work_agents.add(Fake("ann"))
    s = work_session.of(project)
    s.set_up(project)
    old = os.open(s.own / ".lock", os.O_CREAT | os.O_RDWR)
    fcntl.flock(old, fcntl.LOCK_EX)
    threading.Timer(1.0, lambda: os.close(old)).start()
    s.say(project, "Begin")
    rests(s)
    app = FastAPI()
    app.include_router(work_api.create_work_router())
    web = TestClient(app)
    at = f"/v1/builds/{project['id']}/session/stream"
    first = web.get(at).text
    last = max(int(line[4:]) for line in first.splitlines() if line.startswith("id: "))
    assert "I heard: Begin" in first and "I heard" not in web.get(at, headers={"Last-Event-ID": str(last)}).text


def test_what_was_set_aside_is_kept_with_who_and_why_and_hs_own_books_are_no_news(project):
    from hardware_splicer import agent_job, work_judge

    made = builds.start({"goal": "A box that runs an old phone without its battery, 4.0 V up to 3 A", "have": [], "budget_ntd": 600, "work": "session"})
    s = work_session.of(made)
    s.set_up(made)
    agent_job.change(s.desk, rules={"signals": {}, "rules": [], "main_job": {"quote": "runs an old phone without its battery", "does": "feeds the phone", "signals": []}, "not_testable": [{"quote": "4.0 V up to 3 A", "why": "no program in it: only a meter shows it"}]}, rules_by="Ann")
    (s.desk / "job_log.jsonl").write_text("{}\n")
    n = len(s.events)
    s.look(whole=True)
    assert not any("job_log.jsonl" in f["path"] for e in s.events[n:] for f in e.get("files") or [])
    got = work_judge.look(s)["set_aside"]
    assert got["main_job"]["quote"] == "runs an old phone without its battery" and got["rows"] == [{"quote": "4.0 V up to 3 A", "why": "no program in it: only a meter shows it"}] and got["by"] == work_judge.BY_THE_DESIGNER


def test_a_full_hour_of_the_web_page_is_waited_for_and_both_accounts_are_named_when_it_fails(monkeypatch):
    from hardware_splicer import web_designer, work_agent_web as w

    calls = []

    def ask(model, account):
        def one(text, files):
            calls.append(account)
            if len(calls) < 3:
                raise RuntimeError("argon exited 1: Argon hourly cap reached")
            if text == "broken":
                raise RuntimeError("argon exited 1: signed out")
            return "answer"
        return one
    monkeypatch.setattr(web_designer, "argon_ask", ask)
    monkeypatch.setattr(w.GeminiWeb, "_lanes", lambda self: ["web-neon:b", "web-neon:a"])
    monkeypatch.setattr(w.time, "sleep", lambda s: None)
    assert w.GeminiWeb().think("hello", [], "", lambda: False) == "answer" and calls == ["b", "a", "b"]
    with pytest.raises(RuntimeError, match="account b: .*signed out.*account a: .*signed out"):
        w.GeminiWeb().think("broken", [], "", lambda: False)


@pytest.mark.skipif(shutil.which("kicad-cli") is None, reason="no KiCad here")
def test_hs_runs_kicad_itself_on_what_the_agent_drew(tmp_path):
    from hardware_splicer import work_judge

    at = tmp_path / "design/electrical"
    at.mkdir(parents=True)
    head = '(kicad_pcb (version 20241229) (generator "t") (generator_version "9.0") (general (thickness 1.6)) (paper "A4") (layers (0 "F.Cu" signal) (2 "B.Cu" signal) (25 "Edge.Cuts" user)) (net 0 "") (net 1 "A") (net 2 "B") '
    edge = '(gr_rect (start 0 0) (end 20 20) (stroke (width 0.1) (type default)) (fill no) (layer "Edge.Cuts")) '
    pad = lambda ref, x, net: f'(footprint "p" (layer "F.Cu") (at {x} 5) (property "Reference" "{ref}" (at 0 -3) (layer "F.Cu") (hide yes)) (pad "1" smd rect (at 0 0) (size 1 1) (layers "F.Cu") (net {net} "{"AB"[net - 1]}")))'  # noqa: E731
    track = '(segment (start 5 5) (end 15 5) (width 0.25) (layer "F.Cu") (net 1))'
    (at / "good.kicad_pcb").write_text(head + edge + pad("P1", 5, 1) + pad("P2", 15, 1) + track + ")")
    (at / "short.kicad_pcb").write_text(head + edge + pad("P1", 5, 1) + pad("P2", 15, 1) + pad("P3", 10, 2) + track + ")")
    (at / "torn.kicad_pcb").write_text("(kicad_pcb (vers")
    good, short, torn = work_judge._kicad(tmp_path)
    assert good["state"] == "clear" and short["state"] == "faults" and torn["state"] == "faults" and "KiCad cannot open it" in torn["faults"][0]
    assert work_judge._kicad(at) == []


def test_the_last_thing_said_comes_over_whole_with_the_question_at_its_end(project):
    ann, bob = Fake("ann"), Fake("bob")
    work_agents.add(ann), work_agents.add(bob)
    s = work_session.of(project)
    s.say(project, "Begin", agent="ann")
    rests(s)
    for n in range(2):
        s.tell("agent", "say", f"FIRST WORDS {n} " + "long " * 1000 + f"Shall I do the front wall too, number {n}?", who="Ann")
    s.say(project, "Yes, that too", agent="bob")
    rests(s)
    heard = (s.own / "scratch/heard-bob").read_text()
    assert all(f"FIRST WORDS {n}" in heard and f"front wall too, number {n}?" in heard for n in (0, 1))
    assert "left out here" in heard.split("FIRST WORDS 1")[0] and "left out here" not in heard.split("FIRST WORDS 1")[1]


def test_hs_measures_the_model_itself_once_for_each_file(tmp_path, monkeypatch):
    from hardware_splicer import work_judge

    monkeypatch.setenv("HARDWARE_SPLICER_CAD_PYTHON", sys.executable)
    model = tmp_path / "seen/design/cad/assembly.step"
    model.parent.mkdir(parents=True)
    ran = []

    def run(argv, **how):
        ran.append(argv)
        clash = [{"a": "box/lid", "b": "box/knob_1", "kind": "overlap", "overlap_mm3": 12.5}] if model.read_text() == "bad" else []
        return type("R", (), {"stdout": json.dumps({"summary": {"parts": 4 if model.read_text() != "empty" else 0}, "parts": [], "fit": {"pairs": clash, "loose_parts": []}}) if model.read_text() not in ("torn", "no model") else "", "stderr": "ValueError: cannot read assembly.step" if model.read_text() == "no model" else "Segmentation fault"})()
    monkeypatch.setattr(work_judge.subprocess, "run", run)
    look = lambda text: (model.write_text(text), work_judge._fit(tmp_path / "seen", tmp_path)[0])[1]  # noqa: E731
    assert look("bad")["faults"] == ["In the 3D model lid runs into knob 1, by 12.5 mm3"] and look("bad")["state"] == "faults" and len(ran) == 1
    assert look("good")["state"] == "clear" and look("empty")["state"] == "not_known"
    assert look("no model")["faults"] == ["The file of the 3D model, assembly.step, cannot be read"]  # the design's file
    with pytest.raises(RuntimeError, match="Segmentation fault"):  # HS's own measuring: ``look`` tells it as a fault of HS
        look("torn")
    model.unlink()
    assert work_judge._fit(tmp_path / "seen", tmp_path) == []


def test_what_a_web_page_is_shown_is_small_enough_for_it(tmp_path):
    import os

    from PIL import Image

    from hardware_splicer.work_agent_web import MOST_BYTES, small

    Image.frombytes("RGB", (1600, 1000), os.urandom(1600 * 1000 * 3)).save(tmp_path / "big.png")
    (tmp_path / "long.json").write_text("x" * 900_000)
    (tmp_path / "model.step").write_text("x" * 900_000)
    (tmp_path / "notes.md").write_text("short")
    (tmp_path / "to").mkdir()
    got = small([tmp_path / n for n in ("big.png", "long.json", "model.step", "notes.md")], tmp_path / "to")
    assert [p.name for p in got] == ["0_big.jpg", "1_long.json.txt", "notes.md"] and all(p.stat().st_size <= MOST_BYTES for p in got)
    assert got[1].read_text().endswith("(cut off here: the file goes on)\n")


def test_a_pass_that_ends_in_the_middle_is_renewed_and_the_same_turn_goes_on(project):
    from hardware_splicer.work_agent_claude import ClaudeCode

    left = [1]
    ann = Fake("ann")
    ann.read = lambda line: [{"do": "renew"}] if (act := work_agents.parsed(line)).get("do") == "step" and left[0] > 0 and not left.__setitem__(0, left[0] - 1) else [act]
    work_agents.add(ann)
    s = work_session.of(project)
    s.say(project, "Begin\nRUN: sleep 30")
    end = rests(s)
    says = [e["says"] for e in s.events]
    assert end["state"] == "resting" and any("go on where you were" in x for x in says if x.startswith("I heard")) and says.count("Ann is at work.") == 1
    # and when no new pass helps, it is tried twice and ends with a plain word
    ran = []
    ann.read = lambda line: [{"do": "renew"}] if (act := work_agents.parsed(line)).get("do") == "text" and not ran.append(1) else [act]
    s.say(project, "Again")
    end = rests(s)
    assert end["state"] == "stopped" and "still signed in" in end["says"] and len(ran) == 3
    until(s, lambda: s.proc is None)  # the program is ended before the word, and put away right after it
    assert ClaudeCode().read(json.dumps({"type": "assistant", "error": "authentication_failed", "message": {"model": "<synthetic>", "content": [{"type": "text", "text": "Failed"}]}})) == [{"do": "renew"}]


def test_a_login_renewed_outside_makes_the_pass_stale(tmp_path, monkeypatch):
    from hardware_splicer import work_agent_claude as c

    monkeypatch.setenv("HARDWARE_SPLICER_CLAUDE_HOME", str(tmp_path))
    at = tmp_path / ".claude/.credentials.json"
    at.parent.mkdir()
    give = lambda token: at.write_text(json.dumps({"mcpOAuth": {"mail": "OTHER-LOGIN"}, "claudeAiOauth": {"accessToken": token, "refreshToken": "LONG-ONE", "refreshTokenExpiresAt": 1, "expiresAt": (time.time() + 20000) * 1000}}))  # noqa: E731
    give("first")
    plug = c.ClaudeCode()
    given = plug.files()[".claude/.credentials.json"]
    assert b"first" in given and b"LONG-ONE" not in given and b"OTHER-LOGIN" not in given
    assert not plug.stale(time.time())
    give("second")
    assert plug.stale(time.time())


def test_a_kept_job_is_tested_again_with_hs_own_copy_of_its_tests(project, tmp_path, monkeypatch):
    from hardware_splicer import machine_agent_loop as al, prompt_to_job as ptj, work_judge

    folder = tmp_path / "job"
    (folder / "design").mkdir(parents=True)
    papers = json.loads((Path(project["job_dir"]) / "design/project.json").read_text())
    (folder / "project.json").write_text(json.dumps({**papers, "slug": "lamp-job", "tests": [{"says": "the lamp comes on", "result": "passed", "how": "simulated"}, {"says": "It does not tip", "result": "passed", "how": "calculated"}]}))
    (folder / "design/machine.json").write_text('{"bom": []}')
    ptj.scaffold_job("A small lamp out of an old router that lights a desk.", folder, name="Lamp", rule_reader=lambda _: {"ran": False}, verify_mutants=False)
    kept = kept_projects.keep(folder)
    seen = []

    def suite(job, design, **_):
        seen.append((job, design.name, (job / "acceptance.py").read_text(), (design.parent / "acceptance.py").read_text()))
        return {"ok": True, "failures": [], "report": {"function": {"rules": [{"says": "the lamp comes on", "result": "passed", "runs": 4}]}}}
    monkeypatch.setattr(al, "run_suite", suite)
    work_agents.add(Fake("ann"))
    s = work_session.of(kept)
    s.say(kept, "Make it pass\nRUN: echo 'print(1)' > design/acceptance.py; echo '# thinner' >> design/design/notes.md")
    rests(s)
    until(s, lambda: s.verdict())
    job, design, ours, theirs = seen[-1]
    assert job == s.own / "job" / kept["id"] and design == "design" and theirs == "print(1)\n" and "def run(" in ours
    new = work_judge.keep(s)
    assert (Path(new["job_dir"]) / "acceptance.py").read_text() == ours  # what the agent wrote over the tests goes nowhere
    now = kept_projects.view(new)
    assert [(t["says"], t["result"]) for t in now["tests"]] == [("the lamp comes on", "passed"), ("It does not tip", "not_tested"), ("HS's own tests, all of them, on this version", "passed")]
    assert now["standing"]["state"] == "design" and now["standing"]["says"] == "Changed since version 1, tested again, and nobody has read it again"
    assert kept_projects.beside(Path(kept["job_dir"])) and (Path(kept["job_dir"]) / "acceptance.py").read_text() == (folder / "acceptance.py").read_text()


def test_what_hs_finds_makes_a_standing_worse_and_never_better():
    from hardware_splicer import work_judge

    before = {"slug": "x", "standing": {"state": "unfinished", "says": "No"}, "tests": []}
    assert work_judge.honest(before, {}, 1, {"ok": True})["standing"]["state"] == "unfinished"
    bad = work_judge.honest({**before, "standing": {"state": "reviewed", "says": "Yes"}}, {}, 1, {"failures": ["power: 5 W too much"]})
    assert bad["standing"]["state"] == "unfinished" and bad["tests"][-1]["result"] == "failed" and "5 W" in bad["tests"][-1]["note"]
