"""machine_agent_loop: the designer explores with tools between turns; only a full suite run on a submission passes."""
from __future__ import annotations

import json
import shutil
import sys
from pathlib import Path

from hardware_splicer import machine_agent_loop as al
from hardware_splicer import machine_loop as ml

ACCEPT = r'''
import json, os, sys
from pathlib import Path
d = Path(sys.argv[1])
v = (d / "value.txt").read_text().strip() if (d / "value.txt").is_file() else ""
only = os.environ.get("HS_ONLY_SCENARIOS")
fails = [] if v == "42" else [f"slot {k} wrong: expected 42, measured {v or 0}" for k in range(1, 4)]
print(json.dumps({"ok": not fails, "failures": fails, "report": {"value": v, "only": json.loads(only) if only else None}}))
'''
TOOLS = r'''
SIMULATE_HELP = "a scenario is {'x': number}; the result is x times the design's value"
def simulate(design_dir, scenarios):
    v = float((design_dir / "value.txt").read_text())
    return [{"x": s["x"], "y": s["x"] * v} for s in scenarios]
'''


def _job(tmp_path, tools: bool = False):
    job = tmp_path / "job"
    job.mkdir()
    (job / "brief.md").write_text("write 42 into design/value.txt")
    (job / "acceptance.py").write_text(ACCEPT)
    if tools:
        (job / "tools.py").write_text(TOOLS)
    return job


def _designer(tmp_path, script: str):
    """A scripted designer: `turn` is taken from the prompt; it records every prompt it gets."""
    log = tmp_path / "prompts.txt"
    head = ("import json, pathlib, re, sys\nprompt = sys.stdin.read()\n"
            f"log = pathlib.Path({str(log)!r}); log.write_text((log.read_text() + '\\n=====\\n' if log.exists() else '') + prompt)\n"
            "m = re.match(r'Turn (\\d+)', prompt); turn = int(m.group(1)) if m else 1\n"
            "W = lambda p, s: pathlib.Path(p).write_text(s)\n"
            "R = lambda p: json.loads(pathlib.Path(p).read_text())\n")
    return ml.command_designer([sys.executable, "-c", head + script]), log


def test_tools_are_answered_between_turns_and_only_a_submission_can_pass(tmp_path, monkeypatch):
    monkeypatch.setattr(al, "REPO", tmp_path)
    job = _job(tmp_path, tools=True)
    designer, log = _designer(tmp_path, r'''
if turn == 1:
    W("design/value.txt", "7")
    W("requests/001.json", json.dumps({"calls": [{"tool": "suite", "only": ["a"]}, {"tool": "snapshot", "name": "seven"},
                                                  {"tool": "simulate", "scenarios": [{"x": 2}]}]}))
elif turn == 2:
    r = R("results/001.json")
    assert r[0]["result"]["partial"] and r[0]["result"]["report"]["only"] == ["a"] and not r[0]["result"]["ok"]
    assert r[2]["result"] == [{"x": 2, "y": 14.0}]
    assert pathlib.Path("TOOLS.md").is_file() and pathlib.Path("notes.md").is_file()
    W("design/value.txt", "42")   # no request: this turn submits
''')
    out = al.run_agent_loop(job, designer, turns=5)
    assert out["ok"] and out["turns"] == 2 and out["submissions"] == 1 and out["tool_requests"] == 1
    rows = [json.loads(x) for x in (job / "loop_log.jsonl").read_text().splitlines()]
    assert [r["kind"] for r in rows] == ["tools", "submission"]
    assert rows[0]["requests"] == {"001.json": ["suite", "snapshot", "simulate"]} and "ok" not in rows[0]
    assert (job / "design" / "value.txt").read_text() == "42" and (job / "design_notes.md").is_file()
    sent = log.read_text().split("=====")
    assert "results/001.json" in sent[1] and "only that decides" in sent[0]


def test_a_failed_submission_is_fed_back_and_variants_can_be_restored(tmp_path, monkeypatch):
    monkeypatch.setattr(al, "REPO", tmp_path)
    job = _job(tmp_path)
    designer, log = _designer(tmp_path, r'''
if turn == 1:
    W("design/value.txt", "42")
    W("requests/001.json", json.dumps({"calls": [{"tool": "snapshot", "name": "good"}]}))
elif turn == 2:
    W("design/value.txt", "9")        # submits a worse variant
elif turn == 3:
    assert "slot N wrong: expected 42, measured 9  [N = 1-3]" in prompt and "Submissions left: 2" in prompt
    W("requests/002.json", json.dumps({"calls": [{"tool": "restore", "name": "good"}, {"tool": "snapshots"}]}))
elif turn == 4:
    assert R("results/002.json")[1]["result"] == ["good"]
''')
    out = al.run_agent_loop(job, designer, turns=6, submissions=3)
    assert out["ok"] and out["submissions"] == 2
    kinds = [json.loads(x)["kind"] for x in (job / "loop_log.jsonl").read_text().splitlines()]
    assert kinds == ["tools", "submission", "tools", "submission"]
    assert (job / "design" / "value.txt").read_text() == "42"


def test_bad_requests_are_reported_and_the_run_goes_on(tmp_path, monkeypatch):
    monkeypatch.setattr(al, "REPO", tmp_path)
    job = _job(tmp_path)
    designer, _ = _designer(tmp_path, r'''
if turn == 1:
    W("requests/001.json", "{not json")
elif turn == 2:
    assert "could not read" in R("results/001.json")[0]["error"]
    W("requests/002.json", json.dumps({"calls": [{"tool": "simulate", "scenarios": [{}]}, {"tool": "fly"},
                                                  {"tool": "restore", "name": "../../etc"}]}))
elif turn == 3:
    r = R("results/002.json")
    assert "no simulate tool" in r[0]["result"]["error"] and "unknown tool" in r[1]["result"]["error"]
    assert "no saved variant" in r[2]["result"]["error"]
    W("design/value.txt", "42")
''')
    out = al.run_agent_loop(job, designer, turns=4)
    assert out["ok"] and out["submissions"] == 1


def test_a_draft_that_was_never_handed_in_is_kept_with_what_is_wrong_with_it(tmp_path, monkeypatch):
    monkeypatch.setattr(al, "REPO", tmp_path)
    job = _job(tmp_path)
    endless, _ = _designer(tmp_path, r'''
W("design/value.txt", "5")
W(f"requests/{turn:03d}.json", json.dumps({"calls": [{"tool": "snapshots"}]}))
''')
    out = al.run_agent_loop(job, endless, turns=2)
    assert not out["ok"] and out["submissions"] == 0 and out["result"]["failures"]
    assert (job / "design" / "value.txt").read_text() == "5"


def test_running_out_of_turns_keeps_the_latest_design_only_if_it_passes(tmp_path, monkeypatch):
    monkeypatch.setattr(al, "REPO", tmp_path)
    job = _job(tmp_path)
    (job / "design").mkdir()
    (job / "design" / "value.txt").write_text("1")
    endless, _ = _designer(tmp_path, r'''
W("design/value.txt", "5")
W(f"requests/{turn:03d}.json", json.dumps({"calls": [{"tool": "snapshots"}]}))
''')
    out = al.run_agent_loop(job, endless, turns=2)
    assert not out["ok"] and out["submissions"] == 0
    assert (job / "design" / "value.txt").read_text() == "1"          # a failing exploration never replaces it
    rows = [json.loads(x) for x in (job / "loop_log.jsonl").read_text().splitlines()]
    assert rows[-1]["kind"] == "final_check" and not rows[-1]["ok"]

    (tmp_path / "prompts.txt").unlink()
    (job / "loop_log.jsonl").unlink()
    almost, _ = _designer(tmp_path, r'''
W("design/value.txt", "42")
W(f"requests/{turn:03d}.json", json.dumps({"calls": [{"tool": "snapshots"}]}))
''')
    out = al.run_agent_loop(job, almost, turns=2)
    assert out["ok"] and (job / "design" / "value.txt").read_text() == "42"


def test_the_judge_sees_the_brief_and_design_but_not_the_suite_or_notes(tmp_path, monkeypatch):
    monkeypatch.setattr(al, "REPO", tmp_path)
    job = _job(tmp_path)
    seen = {}

    def judge(view: Path, question: str) -> str:
        seen["files"] = sorted(str(p.relative_to(view)) for p in view.rglob("*") if p.is_file())
        return "looks wrong: " + question

    designer, _ = _designer(tmp_path, r'''
if turn == 1:
    W("design/value.txt", "42")
    W("requests/001.json", json.dumps({"calls": [{"tool": "ask_judge", "question": "is 42 right?"}]}))
''')
    out = al.run_agent_loop(job, designer, turns=3, judge=judge)
    assert out["ok"]
    assert seen["files"] == ["brief.md", "design/value.txt"]


def test_a_used_up_quota_ends_the_run_and_the_exchange_is_kept(tmp_path, monkeypatch):
    monkeypatch.setattr(al, "REPO", tmp_path)
    job = _job(tmp_path)
    calls = []

    def designer(ws: Path, prompt: str) -> dict:
        calls.append(prompt)
        if len(calls) == 1:
            (ws / "design").mkdir(exist_ok=True)
            (ws / "design" / "value.txt").write_text("42")
            (ws / "requests" / "001.json").write_text(json.dumps({"calls": [{"tool": "snapshots"}]}))
            return {"ok": True, "said": "explored"}
        return {"ok": False, "error": "Individual quota reached. Please upgrade. Resets in 2h12m19s."}

    out = al.run_agent_loop(job, designer, turns=10)
    assert len(calls) == 2 and "quota ran out" in out["stopped"]       # no more turns spent on a dead lane
    assert out["ok"] and (job / "design" / "value.txt").read_text() == "42"   # the final check still runs
    assert (job / "agent_run" / "requests" / "001.json").is_file()
    assert (job / "agent_run" / "results" / "001.json").is_file()


def test_agent_can_screen_substitution_without_claiming_pass(tmp_path, monkeypatch):
    monkeypatch.setattr(al, "REPO", tmp_path)
    job = _job(tmp_path)
    designer, _ = _designer(tmp_path, r'''
if turn == 1:
    spec = {"parts":[{"part_id":"original","name":"Original","functions":["display"]}],
            "connections":[],"replace_part_id":"original","candidate":{"part_id":"new","name":"Unknown"}}
    W("requests/001.json",json.dumps({"calls":[{"tool":"hs_tool","name":"hs_assess_substitution","args":{"specification":spec}},
      {"tool":"hs_tool","name":"hs_assess_substitution","args":{"specification":spec,"project_id":"other"}}]}))
elif turn == 2:
    r=R("results/001.json")
    assert not r[0]["result"]["ok"]
    assert r[0]["result"]["result"]["handoff"]["specification"]["replace_part_id"]=="original"
    assert "may not bind" in r[1]["result"]["error"]
    W("design/value.txt","42")
''')
    out = al.run_agent_loop(job, designer, turns=3)
    assert out["ok"] and out["submissions"] == 1
    assert (job / "agent_run/results/001.json").is_file()


def test_a_designer_that_cannot_sign_in_ends_the_run_at_once_and_says_so(tmp_path):
    """Seen 2026-12-21: an account that needed verifying burned all ten turns and was reported as a failed design."""
    calls = []

    def designer(ws: Path, prompt: str) -> dict:
        calls.append(1)
        return {"ok": False, "error": "Eligibility check failed: Your current account is not eligible. Verify your account"}

    res = al.run_agent_loop(_job(tmp_path), designer, turns=10)
    assert len(calls) == 1 and res["ok"] is False
    assert res["stopped"].startswith("the designer did not run: Eligibility check failed")


def test_five_failed_turns_running_end_the_run(tmp_path):
    calls = []

    def designer(ws: Path, prompt: str) -> dict:
        calls.append(1)
        return {"ok": False, "error": "agy returned no text"}

    res = al.run_agent_loop(_job(tmp_path), designer, turns=10)
    assert len(calls) == 5 and res["stopped"].startswith("the designer did not run: agy returned no text")


def test_turns_lost_to_a_designer_error_are_given_back_up_to_three(tmp_path):
    turns = []

    def designer(ws: Path, prompt: str) -> dict:
        turns.append(len(turns) + 1)
        if len(turns) in (1, 3, 5, 7, 9):                       # every other turn errors, never five running
            return {"ok": False, "error": "agy returned no text"}
        (ws / "requests").mkdir(exist_ok=True)
        (ws / "requests" / f"{len(turns):03d}.json").write_text(json.dumps({"calls": [{"tool": "snapshots"}]}))
        return {"ok": True, "said": "asked"}

    res = al.run_agent_loop(_job(tmp_path), designer, turns=4)
    assert len(turns) == 7 and res["stopped"] == ""              # 4 turns and the 3 given back, not one for each error


def test_the_suite_can_be_run_by_another_command_and_its_verdict_is_taken_as_is(tmp_path, monkeypatch):
    """The suite is the heavy part of a run. A command can run it on another machine (scripts/colab_suite.py); what it
    prints is the suite's own verdict, and the scenario filter still reaches it."""
    job = _job(tmp_path)
    design = tmp_path / "design"
    design.mkdir()
    (design / "value.txt").write_text("41")
    relay = tmp_path / "relay.py"
    relay.write_text("import os, subprocess, sys\n"
                     "open(sys.argv[1], 'a').write(os.environ.get('HS_ONLY_SCENARIOS', 'all') + '\\n')\n"
                     "p = subprocess.run([sys.executable, sys.argv[2] + '/acceptance.py', sys.argv[3]])\n"
                     "raise SystemExit(p.returncode)\n")
    seen = tmp_path / "seen.txt"
    monkeypatch.setenv("HARDWARE_SPLICER_SUITE_COMMAND", f"{sys.executable} {relay} {seen}")
    assert al.run_suite(job, design)["failures"][0] == "slot 1 wrong: expected 42, measured 41"
    (design / "value.txt").write_text("42")
    assert al.run_suite(job, design, only=["a"])["ok"] is True
    assert seen.read_text().split("\n")[:2] == ["all", '["a"]']
    monkeypatch.setenv("HARDWARE_SPLICER_SUITE_COMMAND", f"{sys.executable} -c pass")
    assert al.run_suite(job, design)["ok"] is False                     # a runner that prints nothing is never a pass


def test_the_colab_runner_hashes_the_source_it_sends_and_refuses_an_unknown_command():
    import importlib.util

    spec = importlib.util.spec_from_file_location("colab_suite", Path(__file__).parents[1] / "scripts/colab_suite.py")
    cs = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(cs)
    assert cs.source_hash() == cs.source_hash() and len(cs.source_hash()) == 16
    assert cs.main(["nonsense"]) == 2


def _scripted(values):
    """A designer that writes the next value each turn and submits (stops without asking for a tool)."""
    seen = []

    def designer(ws: Path, prompt: str) -> dict:
        seen.append(prompt)
        (ws / "design").mkdir(exist_ok=True)
        (ws / "design" / "value.txt").write_text(values[min(len(seen), len(values)) - 1])
        return {"ok": True, "said": "submitted"}
    return designer, seen


def test_a_passing_design_is_read_by_the_judge_and_its_claims_go_back_once(tmp_path):
    designer, prompts = _scripted(["42", "42"])
    said = iter(["Blocking: 2\n1. the pad does not fit the cup\n2. the door switch is wired backwards", "Blocking: 0\nSound."])
    seen = []

    def review(view: Path, question: str) -> str:
        seen.append(sorted(p.name for p in view.rglob("*") if p.is_file()))
        return next(said)

    res = al.run_agent_loop(_job(tmp_path), designer, turns=5, review=review)
    assert res["ok"] is True and len(prompts) == 2
    assert "the door switch is wired backwards" in prompts[1] and "It can be wrong" in prompts[1]
    assert seen[0] == ["brief.md", "value.txt"]                       # the judge never sees the suite or the notes
    assert res["review"]["blocking"] == 2 and res["review"]["revised_passes"] is True and res["review"]["blocking_after"] == 0
    assert [h["kind"] for h in res["history"]] == ["submission", "review", "submission", "review"]


def test_a_judges_claims_never_change_the_verdict_and_a_worse_revision_is_not_delivered(tmp_path):
    designer, _prompts = _scripted(["42", "41", "40", "39", "38", "37"])   # passes, then breaks it answering the judge
    job = _job(tmp_path)
    res = al.run_agent_loop(job, designer, turns=3, review=lambda view, q: "Blocking: 1\n1. something")
    assert res["ok"] is True and res["review"]["revised"] is True and res["review"]["revised_passes"] is False
    assert (job / "design" / "value.txt").read_text() == "42"          # the design that passed is the one kept
    assert "blocking_after" not in res["review"]


def test_a_slip_in_a_mended_design_does_not_throw_the_repairs_away(tmp_path):
    # passes with two faults, mended but with a slip, slip put right, read again: one left, mended, none
    designer, prompts = _scripted(["42", "41", "42", "42"])
    said = iter(["Blocking: 2\n1. no motor driver", "Blocking: 1\n1. the cover has no hinge", "Blocking: 0\nSound."])
    res = al.run_agent_loop(_job(tmp_path), designer, turns=5, review=lambda view, q: next(said))
    assert [h["kind"] for h in res["history"]] == ["submission", "review", "submission", "submission", "review", "submission", "review"]
    assert res["ok"] and res["review"]["counts"] == [2, 1, 0] and res["review"]["blocking_after"] == 0
    assert "the cover has no hinge" in prompts[3]


def test_the_version_with_the_fewest_known_faults_is_delivered(tmp_path):
    seen = []

    def designer(ws: Path, prompt: str) -> dict:
        seen.append(prompt)
        (ws / "design").mkdir(exist_ok=True)
        (ws / "design" / "value.txt").write_text("42")
        (ws / "design" / "version.txt").write_text(str(len(seen)))
        return {"ok": True, "said": "submitted"}

    said = iter(["Blocking: 4", "Blocking: 1", "Blocking: 3", "Blocking: 2"])
    job = _job(tmp_path)
    res = al.run_agent_loop(job, designer, turns=5, review=lambda view, q: next(said))
    assert res["review"]["counts"] == [4, 1, 3, 2] and res["review"]["blocking_after"] == 1
    assert (job / "design" / "version.txt").read_text() == "2"


def test_no_blocking_claim_or_no_verdict_from_the_judge_ends_the_run_as_before(tmp_path):
    for answer, count in (("Blocking: 0\nPolish: tidy the notes", 0), ("Not read: too long. No verdict.", None)):
        designer, prompts = _scripted(["42"])
        (tmp_path / str(count)).mkdir()
        res = al.run_agent_loop(_job(tmp_path / str(count)), designer, turns=5, review=lambda view, q, a=answer: a)
        assert res["ok"] is True and len(prompts) == 1 and res["review"]["blocking"] == count and not res["review"]["revised"]
    designer, _ = _scripted(["41"])
    (tmp_path / "f").mkdir()
    failing = al.run_agent_loop(_job(tmp_path / "f"), designer, turns=1, submissions=1,
                                review=lambda view, q: (_ for _ in ()).throw(AssertionError("not asked")))
    assert failing["ok"] is False and failing["review"] is None       # a failing design is never sent to the judge


def test_the_browser_judge_sends_every_file_whole_and_refuses_rather_than_cut(tmp_path):
    ws = tmp_path / "ws"
    (ws / "design" / "firmware").mkdir(parents=True)
    (ws / "brief.md").write_text("hold 60 C")
    (ws / "design" / "machine.json").write_text('{"a": 1}')
    (ws / "design" / "firmware" / "x.ino").write_text("void loop() {}\n// LAST LINE")
    sent = []
    judge = al.browser_judge(ask=lambda prompt: sent.append(prompt) or "Blocking: 0")
    assert judge(ws, "anything wrong?") == "Blocking: 0"
    assert all(s in sent[0] for s in ("hold 60 C", '{"a": 1}', "// LAST LINE", "design/firmware/x.ino (whole file)"))
    (ws / "design" / "big.md").write_text("x" * al.BROWSER_JUDGE_MAX_CHARS)
    assert judge(ws, "anything wrong?").startswith("Not read:") and len(sent) == 1
    assert al.blocking_count("**Blocking: 3**\n1. ...") == 3 and al.blocking_count("Not read") is None


def test_a_dropped_colab_connection_costs_a_retry_and_never_the_suites_result(tmp_path, monkeypatch, capsys):
    """Colab connections drop. A suite held open in one call lost its result and stopped both queues, so it now runs on
    the session by itself. The remote code runs here for real, in a folder standing in for the session's disk."""
    import importlib.util
    import subprocess
    import sys
    spec = importlib.util.spec_from_file_location("colab_suite", Path(__file__).parents[1] / "scripts" / "colab_suite.py")
    cs = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(cs)
    job, design, disk = tmp_path / "job", tmp_path / "design", tmp_path / "content"
    job.mkdir(), design.mkdir(), (disk / "jobs").mkdir(parents=True), (disk / "hs").mkdir()
    ran = tmp_path / "ran"
    (job / "acceptance.py").write_text(f"import sys\nopen({str(ran)!r}, 'a').write('x')\nprint('verdict')\n"
                                       "sys.stderr.write('note')\nsys.exit(1)\n")
    monkeypatch.setattr(cs, "LOCK", tmp_path / "lock")
    monkeypatch.setattr(cs, "RETRY_AFTER_S", 0)
    monkeypatch.setattr(cs, "sync_source", lambda: None)
    monkeypatch.setattr(cs, "_upload", lambda data, remote: Path(remote.replace("/content", str(disk))).write_bytes(data))
    calls = []

    def execute(code, timeout):
        calls.append(code)
        out = subprocess.run([sys.executable, "-c", code.replace("/content", str(disk))], capture_output=True, text=True, check=True).stdout
        if len(calls) in (1, 3):                      # the work was done on the session, but the reply was lost
            raise cs.ColabFault("colab exec failed: Connection was lost.")
        return out
    monkeypatch.setattr(cs, "execute", execute)
    assert cs.run(job, design) == 1                   # the suite's own exit code
    said = capsys.readouterr()
    assert (said.out, said.err) == ("verdict\n", "note") and ran.read_text() == "x" and len(calls) == 4

    monkeypatch.setattr(cs, "execute", lambda code, timeout: (_ for _ in ()).throw(subprocess.TimeoutExpired("colab", 180)))
    assert cs.run(job, design) == 3 and "timed out after 180 seconds" in capsys.readouterr().err


def test_expanded_hs_tools_enforce_workspace_and_project_boundaries(tmp_path, monkeypatch):
    from hardware_splicer import engineering_toolbelt as tb

    monkeypatch.setattr(al, "REPO", tmp_path)
    job = _job(tmp_path)
    run = al._Run(job, [], None)
    try:
        for expected in (
            "hs_component_board", "hs_route_copper", "hs_review_kicad_schematic",
            "hs_plan_circuit", "hs_circuit_acceptance", "hs_check_board_parts",
            "hs_adapter_bracket", "hs_print_check", "hs_fem_screen",
            "hs_harness_check", "hs_firmware_compile", "hs_prior_art_search",
            "hs_route_economics", "hs_bom_pricing_audit", "hs_salvage_fit",
        ):
            assert expected in al.ALLOWED_HS_TOOLS
        assert "hs_rover_chassis" not in al.ALLOWED_HS_TOOLS  # requires project_id

        # Project binding and cross-job pricing inspection stay blocked.
        assert "another project" in run.call({"tool": "hs_tool", "name": "hs_component_board", "args": {"project_id": "p1"}})["error"]
        assert "another recorded job" in run.call({"tool": "hs_tool", "name": "hs_bom_pricing_audit", "args": {"job": "other"}})["error"]
        assert "another recorded job" in run.call({"tool": "hs_tool", "name": "hs_bom_pricing_audit", "args": {"design_board": "other"}})["error"]

        # Every path argument (including modules list entries) refuses workspace escapes.
        assert "escapes workspace" in run.call({"tool": "hs_tool", "name": "hs_check_board_parts", "args": {"board": "../../etc/passwd"}})["error"]
        assert "escapes workspace" in run.call({"tool": "hs_tool", "name": "hs_firmware_c3_check", "args": {"modules": ["../secret.py"], "script": "t.py"}})["error"]
        assert "escapes workspace" in run.call({"tool": "hs_tool", "name": "hs_circuit_acceptance", "args": {"design": "../x.cir", "scenarios": []}})["error"]

        # _output_dir only redirects under <ws>/design/ when agent output flag is active.
        monkeypatch.setenv("HARDWARE_SPLICER_WORKSPACE", str(run.ws))
        monkeypatch.setenv("HARDWARE_SPLICER_AGENT_DESIGN_OUTPUT", "1")
        out = tb._output_dir(None, "boards/demo")
        assert out == (run.ws / "design" / "boards" / "demo").resolve()
        try:
            tb._output_dir(None, "../../escape")
        except ValueError as exc:
            assert "escapes design/" in str(exc)
        else:
            raise AssertionError("expected path escape error")
    finally:
        run.close()


def test_a_designer_is_given_every_tools_inputs_in_its_own_folder(tmp_path, monkeypatch):
    from hardware_splicer import engineering_toolbelt as tb

    monkeypatch.setattr(al, "REPO", tmp_path)
    run = al._Run(_job(tmp_path), [], None)
    try:
        text = (run.ws / "HS_TOOLS.md").read_text(encoding="utf-8")
        for name in al.ALLOWED_HS_TOOLS:
            entry = text.split(f"## {name}\n", 1)[1].split("\n## ", 1)[0]
            for key in tb.TOOLS[name].schema["properties"]:
                assert (f"`{key}`" in entry) == (key != "project_id" and (name, key) not in al._CLOSED_ARGS), (name, key)
        assert "sch_xy" in text and "bench:" in text  # a board and a circuit scenario can be written from it alone
    finally:
        run.close()


def test_a_path_anywhere_in_a_calls_arguments_stays_in_the_workspace(tmp_path, monkeypatch):
    monkeypatch.setattr(al, "REPO", tmp_path)
    run = al._Run(_job(tmp_path), [], None)
    try:
        for name, args in (("hs_salvage_fit", {"donor": "/etc/passwd", "interface": {}}),
                           ("hs_arm_kinematics", {"name": "../../evil", "proposal": {}}),
                           ("hs_fem_build_cases", {"cases": "design/c.json", "as_printed": {"plan": "../../plan.json"}})):
            assert "escapes workspace" in run.call({"tool": "hs_tool", "name": name, "args": args})["error"], name
    finally:
        run.close()


def test_generators_finish_without_a_project_and_name_their_files(tmp_path, monkeypatch):
    """They built their files and then failed naming them against a project an isolated run does not have."""
    from hardware_splicer import engineering_toolbelt as tb

    monkeypatch.setattr(al, "REPO", tmp_path)
    run = al._Run(_job(tmp_path), [], None)

    def built(_tool, argv):
        out = Path(argv[argv.index("--out") + 1])
        (out / "bracket.step").write_text("x")
        return {"summary": "s", "checks": [], "assumed_inputs": [], "files": ["bracket.step"], "verdict": "pass", "problems": [],
                "sources": {}, "claim_boundary": "b"}

    monkeypatch.setattr(tb, "_native_tool", built)
    try:
        side = {"holes": [[0, 0], [31, 0]], "screw": "M3"}
        r = run.call({"tool": "hs_tool", "name": "hs_adapter_bracket", "args": {
            "spec": {"form": "plate", "thickness_mm": 4, "bed_mm": [220, 220], "side_a": side, "side_b": side}}})
        assert r["ok"], r["problems"]
        assert "design/cad/adapter_bracket/bracket.step" in r["result"]["files_in_project"]
    finally:
        run.close()


def test_a_design_with_a_board_is_judged_where_kicad_is(tmp_path, monkeypatch):
    """A good board was marked failed because the borrowed machine had no KiCad (herb reservoir, 22 Dec 2026)."""
    job, design = tmp_path / "job", tmp_path / "design"
    job.mkdir(), design.mkdir()
    (job / "acceptance.py").write_text("import json\nprint(json.dumps({'ok': True, 'failures': [], 'report': {'here': True}}))\n")
    away = tmp_path / "away.py"
    away.write_text("import json\nprint(json.dumps({'ok': True, 'failures': [], 'report': {'here': False}}))\n")
    monkeypatch.setenv("HARDWARE_SPLICER_SUITE_COMMAND", f"{sys.executable} {away}")
    assert al.run_suite(job, design)["report"]["here"] is False
    (design / "b.kicad_pcb").write_text("(kicad_pcb)")
    assert al.run_suite(job, design)["report"]["here"] is True


def test_a_long_design_is_attached_whole_and_what_hs_computed_is_left_out(tmp_path, monkeypatch):
    (tmp_path / "ws/design/firmware").mkdir(parents=True)
    (tmp_path / "ws/brief.md").write_text("brief")
    (tmp_path / "ws/design/machine.json").write_text("x" * (al.BROWSER_JUDGE_MAX_CHARS + 10))
    (tmp_path / "ws/design/firmware/a.ino").write_text("void loop() {}")
    (tmp_path / "ws/design/assembly.parts.json").write_text("{}")
    seen = {}

    def run(cmd, input, **kw):
        files = [Path(cmd[i + 1]) for i, c in enumerate(cmd) if c == "--attach"]
        seen.update({p.name: len(p.read_text()) for p in files}, prompt=len(input))
        return type("P", (), {"returncode": 0, "stdout": "Blocking: 0", "stderr": ""})()
    monkeypatch.setattr(al.subprocess, "run", run)
    assert al.browser_judge()(tmp_path / "ws", "q") == "Blocking: 0"
    assert set(seen) == {"brief.md", "design__machine.json", "design__firmware__a.ino.txt", "prompt"} and seen["design__machine.json"] > al.BROWSER_JUDGE_MAX_CHARS
    assert al.blocking_count(al.claude_api_judge.__doc__ or "") is None


def test_a_reviewer_that_cannot_run_gives_no_verdict(tmp_path, monkeypatch):
    monkeypatch.setattr(al, "_resolve_claude_api_key", lambda: "")
    assert al.blocking_count(al.claude_api_judge()(tmp_path, "q")) is None


def test_a_tool_asked_for_by_its_own_name_runs_with_its_inputs_beside_it_or_in_args(tmp_path, monkeypatch):
    """A designer that wrote {"tool": "hs_machine_model", "spec": {...}} was told "unknown tool" and lost a turn (24 Dec 2026)."""
    from hardware_splicer import engineering_toolbelt as tb

    run = al._Run(_job(tmp_path), [], None)
    try:
        asked = []
        monkeypatch.setattr(tb, "call", lambda name, args: asked.append((name, args)) or {"ok": True})
        run.call({"tool": "hs_energy_budget", "spec": {"loads": []}})
        run.call({"tool": "hs_energy_budget", "args": {"spec": {"loads": []}}})
        run.call({"tool": "hs_tool", "name": "hs_energy_budget", "args": {"spec": {"loads": []}}})
        assert asked == [("hs_energy_budget", {"spec": {"loads": []}})] * 3
        assert "stepper" in (run.ws / "PARTS_3D.md").read_text()
        assert "error" in run.call({"tool": "hs_project_open"})
    finally:
        run.close()


def test_what_still_fails_stands_in_the_next_turns_message_and_so_does_a_turn_that_changed_nothing(tmp_path, monkeypatch):
    monkeypatch.setattr(al, "run_suite", lambda job, design, only=None: {"ok": False, "failures": ["the jam rule fails", "the acceptance suite exited with code 1"], "report": {}})
    told = []

    def designer(ws, prompt):
        told.append(prompt)
        n = len(told)
        if n == 1:
            (ws / "design/a.md").write_text("x")
        if n < 4:
            (ws / f"requests/{n:03d}.json").write_text('{"calls": [{"tool": "suite"}]}')
        return {"ok": True, "said": ""}
    al.run_agent_loop(_job(tmp_path), designer, turns=4, submissions=1)
    assert "the jam rule fails" in told[1] and "exited with code" not in told[1] and "changed no file" not in told[1] and "changed no file" in told[2]


def test_a_design_taken_up_again_starts_from_what_still_fails(tmp_path, monkeypatch):
    monkeypatch.setattr(al, "run_suite", lambda job, design, only=None: {"ok": (ok := (design / "lid.md").is_file()), "failures": [] if ok else ["the lid is missing"], "report": {}})
    job = _job(tmp_path)
    (job / "design").mkdir(exist_ok=True)
    (job / "design/box.md").write_text("x")
    told = []

    def designer(ws, prompt):
        told.append(prompt)
        (ws / "design/lid.md").write_text("x")
        return {"ok": True, "said": ""}
    assert al.run_agent_loop(job, designer, turns=2, submissions=1, resume=True)["ok"]
    assert "cut short" in told[0] and "the lid is missing" in told[0]


def test_a_design_that_just_passed_the_whole_suite_is_taken_without_another_turn(tmp_path, monkeypatch):
    monkeypatch.setattr(al, "run_suite", lambda job, design, only=None: {"ok": not only and (design / "a.md").is_file(), "failures": [], "report": {}})
    turns = []

    def designer(ws, prompt):
        turns.append(1)
        (ws / "design/a.md").write_text("x")
        (ws / f"requests/{len(turns):03d}.json").write_text('{"calls": [{"tool": "suite"}]}')
        return {"ok": True, "said": ""}
    got = al.run_agent_loop(_job(tmp_path), designer, turns=5, submissions=2)
    assert got["ok"] and len(turns) == 1 and got["submissions"] == 1


def test_a_design_taken_up_again_that_passes_goes_straight_to_its_second_reader(tmp_path, monkeypatch):
    monkeypatch.setattr(al, "run_suite", lambda job, design, only=None: {"ok": True, "failures": [], "report": {}})
    job = _job(tmp_path)
    (job / "design").mkdir(exist_ok=True)
    (job / "design/box.md").write_text("x")
    said = iter(["Blocking: 1\n1. the fan's motor is for the wall socket", "Blocking: 0"])
    told = []

    def designer(ws, prompt):
        told.append(prompt)
        (ws / "design/box.md").write_text("mended")
        return {"ok": True, "said": ""}
    got = al.run_agent_loop(job, designer, turns=3, submissions=2, resume=True, review=lambda view, q: next(said))
    assert got["ok"] and len(told) == 1 and "wall socket" in told[0] and got["review"]["counts"] == [1, 0] and (job / "design/box.md").read_text() == "mended"


def test_a_version_that_passed_is_not_lost_to_a_restart(tmp_path, monkeypatch):
    """Two versions of a medicine alarm that passed were lost when HS restarted, and the mending went on from worse ones (24 Dec 2026)."""
    monkeypatch.setattr(al, "run_suite", lambda job, design, only=None: {"ok": (ok := (design / "a.md").read_text() == "good"), "failures": [] if ok else ["worse"], "report": {}})
    job = _job(tmp_path)
    review = "Blocking: 1\n1. the lamp is missing"

    class Restart(BaseException):
        pass

    def first(ws, prompt):
        if (ws / "design/a.md").is_file():  # mending what the reader said, when HS is restarted
            (ws / "design/a.md").write_text("half mended")
            raise Restart
        (ws / "design/a.md").write_text("good")
        return {"ok": True, "said": ""}
    try:
        al.run_agent_loop(job, first, turns=3, submissions=2, review=lambda view, q: review)
    except Restart:
        pass
    assert (job / "design/a.md").read_text() == "good" and (job / al.PASSED / "record.json").is_file()
    (job / "design/a.md").write_text("half mended")  # as a draft that is taken up again
    told = []

    def second(ws, prompt):
        told.append(prompt)
        (ws / "design/a.md").write_text("still worse")
        return {"ok": True, "said": ""}
    got = al.run_agent_loop(job, second, turns=2, submissions=1, review=lambda view, q: "Blocking: 0", resume=True)
    assert "the lamp is missing" in told[0] and "worse" in told[0]
    assert got["ok"] and (job / "design/a.md").read_text() == "good" and got["review"]["blocking"] == 1 and got["review"]["revised_passes"] is False
    assert not (job / al.PASSED).exists()


def test_the_second_reader_hears_what_was_measured_and_what_was_not(tmp_path, monkeypatch):
    report = {"prices": {"ok": True}, "function": {"rules": [{"says": "At 08:00: beeper is on", "result": "passed"}, {"says": "When jammed: motor is off", "result": "not tested"}]}}
    monkeypatch.setattr(al, "run_suite", lambda job, design, only=None: {"ok": True, "failures": [], "report": report})
    asked = []

    def designer(ws, prompt):
        (ws / "design/cad").mkdir()
        (ws / "design/cad/assembly.step").write_text("x")
        return {"ok": True, "said": ""}
    al.run_agent_loop(_job(tmp_path), designer, turns=2, submissions=1, review=lambda view, q: asked.append(q) or "Blocking: 0")
    assert "each touches another" in asked[0] and "did this: At 08:00: beeper is on." in asked[0] and "NOT tried, so look at it closely: When jammed" in asked[0]
    assert al._already_measured(tmp_path / "nothing", {"ok": True}) == ""


def test_a_rule_that_keeps_failing_can_go_to_a_second_reader(tmp_path, monkeypatch):
    from hardware_splicer import agent_job_rulings as rl

    report = {"function": {"rules": [{"id": "r6", "says": "s", "result": "failed"}, {"id": "r1", "says": "s", "result": "passed"}]}}
    monkeypatch.setattr(al, "run_suite", lambda job, design, only=None: {"ok": False, "failures": ["behaviour r6 fails"], "report": report})
    job = _job(tmp_path)
    (job / "brief.md").write_text("the brief")

    def opened(at, rule, why):
        (job / "disputes/D1").mkdir(parents=True)
        (job / "disputes/D1/case.md").write_text(f"case of {rule}: {why}")
        (job / "brief.md").write_text("the workshop's own brief")
        return {"case": "D1"}
    monkeypatch.setattr(rl, "dispute", opened)
    monkeypatch.setattr(rl, "ruling", lambda at, case, text, who, asked_by_hs: {"case": case, "ruling": "test_wrong", "because": text, "by": who, "effect": "r6 is taken away. Run hs-job run again"})
    told = []

    def designer(ws, prompt):
        told.append(prompt)
        n = len(told)
        (ws / "design/a.md").write_text(str(n))
        (ws / f"requests/{n:03d}.json").write_text('{"calls": [{"tool": "suite"}' + (', {"tool": "dispute", "rule": "r6", "why": "the pump only turns when the cat is near"}' if n == 4 else "") + "]}")
        return {"ok": True, "said": ""}
    al.run_agent_loop(job, designer, turns=5, submissions=1, ruler=lambda case: (json.dumps({"because": f"I read: {case[:20]}" if "They count as the client's words" in case else "?"}), "Gemini Helium"))
    assert "dispute" not in told[2].split("How you work here")[0] and '"rule": "r6"' in told[3].split("How you work here")[0]
    said = (job / "brief.md").read_text()
    assert said.startswith("the brief") and "Gemini Helium) found HS's test of r6 wrong" in said and "r6 is taken away." in said
    shutil.rmtree(job / "disputes")
    run = al._Run(job, [], None, ruler=lambda case: (json.dumps({"ruling": "test_wrong", "because": "The client's actual request says nothing about this; it is HS's own paraphrase."}), "Gemini Helium"))
    try:
        assert "no reason to drop a test" in run.call({"tool": "dispute", "rule": "r6", "why": "x"})["error"] and run.disputes == 1
    finally:
        run.close()
    run = al._Run(job, [], None)
    try:
        assert "nobody is there to rule" in run.call({"tool": "dispute", "rule": "r6", "why": "x"})["error"]
    finally:
        run.close()


def test_mending_is_not_handed_in_at_the_first_step_that_passes(tmp_path, monkeypatch):
    monkeypatch.setattr(al, "run_suite", lambda job, design, only=None: {"ok": True, "failures": [], "report": {}})
    said = iter(["Blocking: 2\n1. no resistor\n2. no screws", "Blocking: 0"])
    turns = []

    def designer(ws, prompt):
        turns.append(1)
        (ws / "design/a.md").write_text(str(len(turns)))
        if len(turns) == 2:  # the resistor is in; the screws come next turn
            (ws / "requests/002.json").write_text('{"calls": [{"tool": "suite"}]}')
        return {"ok": True, "said": ""}
    job = _job(tmp_path)
    got = al.run_agent_loop(job, designer, turns=3, submissions=2, review=lambda view, q: next(said))
    assert got["ok"] and len(turns) == 3 and (job / "design/a.md").read_text() == "3" and got["review"]["counts"] == [2, 0]


def test_a_kept_version_that_no_longer_passes_is_not_put_back(tmp_path, monkeypatch):
    """HS learned to look for a pump's switch while a build ran; stopping it then put the kept version without one back over the mended design (24 Dec 2026)."""
    monkeypatch.setattr(al, "run_suite", lambda job, design, only=None: {"ok": (ok := "switch" in (design / "a.md").read_text()), "failures": [] if ok else ["no switch"], "report": {}})
    job = _job(tmp_path)
    for at, text in ((job / al.PASSED / "design", "pump"), (job / "design", "pump, switch")):
        at.mkdir(parents=True, exist_ok=True)
        (at / "a.md").write_text(text)
    old = {"blocking": 1, "verdict": {"ok": True, "failures": [], "report": {}}, "reviewed": {"blocking": 1, "text": "Blocking: 1", "revised": True, "counts": [1]}, "rounds": 1}
    (job / al.PASSED / "record.json").write_text(json.dumps({**old, "tests": "before"}))
    got = al.run_agent_loop(job, lambda ws, prompt: {"ok": True, "said": ""}, turns=1, submissions=1, resume=True, review=lambda view, q: "Blocking: 3")
    assert got["ok"] and (job / "design/a.md").read_text() == "pump, switch"
    assert al.tests_mark(job) == al.tests_mark(job)
