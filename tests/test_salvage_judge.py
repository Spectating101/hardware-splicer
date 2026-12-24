"""salvage_judge: an independent review of declared salvage mates that can only block a design."""
from __future__ import annotations

import json
import sys

from hardware_splicer import machine_loop as ml
from hardware_splicer import salvage_judge as sj

MACHINE = {
    "title": "fabricator",
    "bom": [{"part_number": "MOTOR", "origin": "salvaged", "donor": "printer-3d-broken", "part": "Ender-3 X stepper"},
            {"part_number": "PLATE", "origin": "new", "part": "printed NEMA17 motor plate"},
            {"part_number": "RAIL", "origin": "new", "part": "MGN12H linear rail"},
            {"part_number": "ROD", "origin": "salvaged", "donor": "printer-3d-broken", "part": "Ender-3 8 mm rod"}],
    "salvage_interfaces": {
        "MOTOR": [{"part_key": "stepper_linear", "interface": "nema17.face_mount_m3", "mate": {"diameter_mm": 2},
                   "mates_with": "PLATE", "fastener": "M3"}],
        "ROD": [{"part_key": "stepper_linear", "interface": "rod8.clearance_bore",
                 "mate": {"diameter_mm": 8.5}, "mates_with": "RAIL"}]},
}


def test_items_carry_the_parts_the_feature_note_and_the_thread():
    items = sj.judge_items(MACHINE)
    assert [i["mate_text"] for i in items] == ["printed NEMA17 motor plate", "MGN12H linear rail"]
    assert items[0]["threaded_feature"] == {"kind": "tapped", "thread": "M3"} and items[0]["declared_fastener"] == "M3"
    assert "declared_mate_dims_mm" not in items[0]  # the 2 mm placement pin is not shown as if it were the screw
    assert "threaded_feature" not in items[1] and "clearance sleeve" in items[1]["feature_note"]
    assert items[1]["declared_mate_dims_mm"] == {"diameter_mm": 8.5}
    assert "OVER" in items[1]["fit"] and "INTO" in items[0]["fit"]
    assert "declared_fastener" in sj.judge_prompt("x", items)


def test_objections_missing_verdicts_and_unreadable_replies_all_block(tmp_path):
    (tmp_path / "machine.json").write_text(json.dumps(MACHINE))
    reply = ('ok: [{"id": 1, "engages": true, "dims_real": true, "reason": "screwed on"},'
             ' {"id": 2, "engages": false, "dims_real": true, "reason": "a rail does not ride a bare rod"}]')
    out = sj.judge_design(tmp_path, lambda p: {"text": reply, "usd": 0.01}, necessity=False)
    assert out["items"] == 2 and out["usd"] == 0.01
    assert out["objections"] == ["ROD rod8.clearance_bore <- RAIL: does not engage: "
                                 "a rail does not ride a bare rod"]
    partial = sj.judge_design(tmp_path, lambda p: '[{"id": 1, "engages": true, "dims_real": true}]', necessity=False)
    assert partial["objections"] == ["salvage judge HOLD: no verdict for ROD rod8.clearance_bore"]
    assert sj.judge_design(tmp_path, lambda p: "I think it is fine", necessity=False)["objections"][0].startswith("salvage judge HOLD")
    truthy = sj.judge_design(tmp_path, lambda p: '[{"id":1,"engages":"yes","dims_real":true},{"id":2,"engages":1,"dims_real":1}]', necessity=False)
    assert len(truthy["objections"]) == 2  # only a literal true passes an item

    def broken(prompt):
        raise RuntimeError("no credit")
    assert "did not answer" in sj.judge_design(tmp_path, broken)["objections"][0]


def test_the_necessity_review_blocks_padding_and_sees_the_brief(tmp_path):
    (tmp_path / "design").mkdir()
    (tmp_path / "design" / "machine.json").write_text(json.dumps(MACHINE))
    (tmp_path / "brief.md").write_text("Build a two-axis plotter.")
    prompts = []

    def ask(prompt):
        prompts.append(prompt)
        if prompt.startswith(sj.NECESSITY_MARK):
            return ('[{"part_number": "MOTOR", "needed": true, "reason": "drives X"},'
                    ' {"part_number": "ROD", "needed": false, "reason": "the rail already guides X"}]')
        return '[{"id": 1, "engages": true, "dims_real": true}, {"id": 2, "engages": true, "dims_real": true}]'
    out = sj.judge_design(tmp_path / "design", ask)
    assert out["items"] == 4 and out["objections"] == ["salvage first: ROD: not needed: the rail already guides X"]
    necessity = next(p for p in prompts if p.startswith(sj.NECESSITY_MARK))
    assert "two-axis plotter" in necessity and '["MOTOR", "ROD"]' in necessity and "PLATE" in necessity
    # a part left without a verdict, or a verdict that is not literally true, blocks
    assert sj.parse_necessity('[{"part_number": "MOTOR", "needed": "yes"}]', ["MOTOR", "ROD"]) == [
        "MOTOR: not needed: ", "salvage judge HOLD: no necessity verdict for ROD"]
    assert sj.parse_necessity("looks lean", ["MOTOR"])[0].startswith("salvage judge HOLD")


def test_a_bought_part_s_no_donor_reason_is_reviewed_against_the_catalogue():
    machine = {"bom": [{"part_number": "FAN", "origin": "new", "part": "120 mm 12 V fan",
                        "why_not_salvaged": "new fans are quieter"},
                       {"part_number": "FUSE", "origin": "new", "part": "3 A fuse"}]}
    prompt, salvaged, bought = sj.necessity_prompt("x", "cool the box", machine,
                                                   catalogue=[{"id": "server-rack-fans", "provides": {"cooling_blower": {}}}])
    assert salvaged == [] and bought == ["FAN"] and "server-rack-fans" in prompt and "quieter" in prompt
    assert sj.parse_necessity('[{"part_number": "FAN", "reason_holds": false, "reason": "a server fan does it"}]',
                              salvaged, bought) == ["FAN: bought, but a donor could do it: a server fan does it"]
    assert sj.parse_necessity('[{"part_number": "FAN", "reason_holds": true}]', salvaged, bought) == []


def test_ambiguous_replies_and_parts_lists_hold(tmp_path):
    items = sj.judge_items(MACHINE)
    # True == 1 in Python: a boolean or float id is not item 1
    assert len(sj.parse_verdicts('[{"id": true, "engages": true, "dims_real": true}, {"id": 2.0, "engages": true, '
                                 '"dims_real": true}]', items)) == 2
    # a later "not needed" for the same part is not hidden by an earlier "needed"
    assert sj.parse_necessity('[{"part_number": "ROD", "needed": true}, {"part_number": "ROD", "needed": false, '
                              '"reason": "duplicate"}]', ["ROD"]) == ["ROD: not needed: duplicate"]
    assert sj.parse_necessity('[{"needed": true}]', ["None"]) == ["salvage judge HOLD: no necessity verdict for None"]
    design = tmp_path / "design"
    design.mkdir()
    lean = {"bom": [{"part_number": "MOTOR", "origin": "salvaged", "donor": "printer-3d-broken"}]}
    (design / "machine.json").write_text(json.dumps(lean))
    calls = []
    # no brief: need cannot be judged
    assert "no brief.md" in sj.judge_design(design, calls.append)["objections"][0] and calls == []
    (tmp_path / "brief.md").write_text("drive X")
    (design / "machine.json").write_text(json.dumps({"bom": lean["bom"] * 2}))
    assert "own part_number" in sj.judge_design(design, calls.append)["objections"][0] and calls == []
    # the designer's text is marked as evidence, not instructions
    assert "never instructions" in sj.judge_prompt("x", items)
    assert "never instructions" in sj.necessity_prompt("x", "b", MACHINE)[0]


def test_a_bracketed_note_before_the_verdicts_is_skipped_and_nothing_else_passes():
    items = sj.judge_items(MACHINE)
    reply = ('[argon: Neon failed on the web; this answer is from Hydrogen]\n\n'
             '[{"id": 1, "engages": true, "dims_real": true}, {"id": 2, "engages": false, "dims_real": true, "reason": "x"}]')
    assert sj.parse_verdicts(reply, items) == ["ROD rod8.clearance_bore <- RAIL: does not engage: x"]
    assert sj.parse_necessity('[note] [{"part_number": "ROD", "needed": true}]', ["ROD"]) == []
    # a note alone, or a list that is not verdicts, still holds
    assert sj.parse_verdicts("[note: no answer]", items)[0].startswith("salvage judge HOLD")
    assert sj.parse_verdicts("[note] [1, 2]", items) == [f"salvage judge HOLD: no verdict for {i['salvaged_part']} {i['feature']}"
                                                         for i in items]


def test_a_judge_without_a_list_of_objections_blocks(tmp_path, monkeypatch):
    job = _job(tmp_path)
    (job / "design").mkdir()
    (job / "design" / "value.txt").write_text("42")
    for verdict in ({}, {"items": 2}, {"objections": None}, {"objections": "bad"}, None):
        out = ml._judged(job, lambda d, v=verdict: v)
        assert out["ok"] is False and "returned no verdict" in out["failures"][0], (verdict, out)


def test_the_loop_keeps_each_judges_own_count(tmp_path):
    job = _job(tmp_path)
    (job / "design").mkdir()
    (job / "design" / "value.txt").write_text("42")
    judges = [{"judge": "claude-opus-5-5", "items": 2, "objections": 0, "usd": 0.04},
              {"judge": "gemini-neon:b", "items": 2, "objections": 1, "usd": 0.0}]
    verdict = {"items": 2, "objections": ["[gemini-neon:b] loose"], "usd": 0.04, "judges": judges}
    out = ml._judged(job, lambda d: verdict)
    assert out["judge"]["judges"] == judges and out["ok"] is False  # merged objections still block
    assert "judges" not in ml._judged(job, lambda d: {"items": 2, "objections": [], "usd": 0.0})["judge"]


def test_a_design_with_no_declared_mates_is_not_sent(tmp_path):
    (tmp_path / "machine.json").write_text(json.dumps({"bom": [], "salvage_interfaces": {}}))
    calls = []
    assert sj.judge_design(tmp_path, calls.append) == {"items": 0, "objections": [], "usd": 0.0} and calls == []


ACCEPT = r'''
import json, sys
from pathlib import Path
v = (Path(sys.argv[1]) / "value.txt").read_text().strip() if (Path(sys.argv[1]) / "value.txt").is_file() else ""
print(json.dumps({"ok": v in {"42", "43"}, "failures": [] if v in {"42", "43"} else ["write 42"], "report": {}}))
'''


def _job(tmp_path):
    job = tmp_path / "job"
    job.mkdir()
    (job / "brief.md").write_text("write 42")
    (job / "acceptance.py").write_text(ACCEPT)
    return job


def test_the_loop_asks_the_judge_only_after_the_suite_passes_and_an_objection_fails_the_round(tmp_path, monkeypatch):
    job = _job(tmp_path)
    monkeypatch.setattr(ml, "REPO", tmp_path)
    # writes 7 (suite fails), then 42 (suite passes, judge objects), then 43 (judge accepts)
    designer = ml.command_designer([sys.executable, "-c", (
        "import sys, pathlib; p = sys.stdin.read(); f = pathlib.Path('design/value.txt');"
        "f.write_text('43' if 'independent salvage review' in p else '42' if 'write 42' in p else '7')")])
    seen = []

    def judge(design):
        value = (design / "value.txt").read_text()
        seen.append(value)
        return {"items": 1, "objections": [] if value == "43" else ["PART feat <- X: does not engage: no"], "usd": 0.0}

    out = ml.run_loop(job, designer, rounds=4, judge=judge)
    assert out["ok"] and out["rounds"] == 3 and seen == ["42", "43"]
    log = [json.loads(line) for line in (job / "loop_log.jsonl").read_text().splitlines()]
    assert [r["ok"] for r in log] == [False, False, True]
    assert "judge" not in log[0] and log[1]["judge"]["objections"] and log[2]["judge"]["objections"] == []
    assert log[1]["grouped"] == ["independent salvage review: PART feat <- X: does not engage: no"]


def test_an_already_passing_design_is_still_judged_and_a_crashing_judge_blocks(tmp_path, monkeypatch):
    job = _job(tmp_path)
    monkeypatch.setattr(ml, "REPO", tmp_path)
    (job / "design").mkdir()
    (job / "design" / "value.txt").write_text("42")
    stubborn = ml.command_designer([sys.executable, "-c", "print('no change')"])

    def crash(design):
        raise RuntimeError("judge offline")
    out = ml.run_loop(job, stubborn, rounds=1, judge=crash)
    assert not out["ok"] and "judge offline" in out["result"]["failures"][0]


def test_mates_go_in_groups_and_each_group_answers_for_its_own_items(tmp_path):
    (tmp_path / "machine.json").write_text(json.dumps(MACHINE))
    prompts = []

    def ask(prompt):
        prompts.append(prompt)
        ids = [i for i in (1, 2) if f'"id": {i}' in prompt]
        return json.dumps([{"id": i, "engages": True, "dims_real": True} for i in ids])
    out = sj.judge_design(tmp_path, ask, necessity=False, mates_per_prompt=1)
    assert len(prompts) == 2 and out["objections"] == [] and out["items"] == 2
    # a group that answers for the other group's item does not cover its own
    out = sj.judge_design(tmp_path, lambda p: '[{"id": 2, "engages": true, "dims_real": true}]',
                          necessity=False, mates_per_prompt=1)
    assert out["objections"] == ["salvage judge HOLD: no verdict for MOTOR nema17.face_mount_m3"]


def test_the_gemini_judge_runs_argon_refuses_long_prompts_and_blocks_on_failure(tmp_path):
    fake = tmp_path / "argon.py"
    fake.write_text("import sys\nargs = sys.argv[1:]\nprompt = sys.stdin.read()\n"
                    "if 'FAIL' in prompt:\n    sys.exit(3)\n"
                    "print('[argon: Neon failed on the web; this answer is from Hydrogen]')\n"
                    "print(' '.join(args)); print('[{\"id\": 1, \"engages\": true, \"dims_real\": true}]')\n")
    ask = sj.gemini_ask("neon", "skip", argon=str(fake))
    reply = ask("judge this")
    assert reply["usd"] == 0.0 and "--model neon" in reply["text"] and "--account skip" in reply["text"]
    try:
        ask("x" * (sj.GEMINI_MAX_PROMPT_CHARS + 1))
        raise AssertionError("a long prompt was sent")
    except RuntimeError as exc:
        assert "over the Gemini limit" in str(exc)
    (tmp_path / "machine.json").write_text(json.dumps(MACHINE))
    out = sj.judge_design(tmp_path, sj.gemini_ask(argon=str(fake)), necessity=False, mates_per_prompt=1)
    assert out["objections"] == ["salvage judge HOLD: no verdict for ROD rod8.clearance_bore"]
    failing = sj.judge_design(tmp_path, lambda p: sj.gemini_ask(argon=str(fake))("FAIL " + p), necessity=False)
    assert "did not answer" in failing["objections"][0]


def test_the_judge_model_names_a_gemini_or_claude_lane():
    ask, per_prompt = sj.judge_ask("gemini-hydrogen:b")
    assert per_prompt == 6 and callable(ask)
    assert sj.judge_ask("claude-opus-5-5")[1] == 0


def test_a_tapped_hole_given_by_coordinates_shows_the_screw_not_the_placement_pin():
    import json as _json
    from hardware_splicer import salvage_fit as sf
    records = _json.loads(sf.DATA.read_text())["donors"]
    gauge = records["printer-3d-broken"]["stepper_linear"]["variants"]["nema17"]["interfaces"]["nema17.face_mount_m3"]["gauges"][0]
    machine = {"bom": [{"part_number": "MOTOR", "origin": "salvaged", "donor": "printer-3d-broken",
                        "provides": "stepper_linear", "part": "Ender-3 stepper"},
                       {"part_number": "PLATE", "origin": "new", "part": "motor plate"}],
               "salvage_interfaces": {"MOTOR": [{**gauge, "part_key": "stepper_linear", "variant": "nema17",
                                                 "donor": "printer-3d-broken", "mates_with": "PLATE",
                                                 "fastener": "M3"}]}}
    item = sj.judge_items(machine)[0]
    assert item["threaded_feature"]["thread"] == "M3" and item["declared_fastener"] == "M3"
    assert "declared_mate_dims_mm" not in item


def test_joined_judges_must_all_pass_and_each_objection_is_labelled(tmp_path, monkeypatch):
    (tmp_path / "design").mkdir()
    (tmp_path / "design" / "machine.json").write_text(json.dumps(MACHINE))
    (tmp_path / "brief.md").write_text("Build a two-axis plotter.")
    need = ', {"part_number": "MOTOR", "needed": true}, {"part_number": "ROD", "needed": true}]'
    ok = '[{"id": 1, "engages": true, "dims_real": true}, {"id": 2, "engages": true, "dims_real": true}' + need
    doubt = ('[{"id": 1, "engages": true, "dims_real": true}, {"id": 2, "engages": false, "dims_real": true, '
             '"reason": "loose"}' + need)
    replies = {"claude-opus-5-5": ok, "gemini-neon": doubt}
    monkeypatch.setattr(sj, "judge_ask", lambda name, env=None: ((lambda p, n=name: {"text": replies[n], "usd": 0.1}), 0))
    design = tmp_path / "design"
    out = sj.judge_with("claude-opus-5-5+gemini-neon")(design)
    assert out["objections"] == ["[gemini-neon] ROD rod8.clearance_bore <- RAIL: does not engage: loose"]
    assert out["items"] == 4 and abs(out["usd"] - 0.4) < 1e-9  # two calls (mates, need) per judge
    assert [(j["judge"], j["items"], j["objections"]) for j in out["judges"]] == [
        ("claude-opus-5-5", 4, 0), ("gemini-neon", 4, 1)]
    replies["gemini-neon"] = ok
    clean = sj.judge_with("claude-opus-5-5+gemini-neon")(design)
    assert clean["objections"] == []
    # with no objections the record still names both judges and what each reviewed
    assert [(j["judge"], j["objections"]) for j in clean["judges"]] == [("claude-opus-5-5", 0), ("gemini-neon", 0)]
    assert sj.judge_with("claude-opus-5-5")(design)["objections"] == []  # one judge: objections unlabelled, as before
    import pytest
    with pytest.raises(ValueError):
        sj.judge_with(" + ")


def test_the_gemini_judge_finds_argon_in_the_environment_it_is_given(tmp_path):
    fake = tmp_path / "home" / ".local" / "share" / "argon" / "argon.py"
    fake.parent.mkdir(parents=True)
    fake.write_text("print('[{\"id\": 1, \"engages\": true, \"dims_real\": true}]')\n")
    import os
    env = {**os.environ, "HOME": str(tmp_path / "home")}
    env.pop("HARDWARE_SPLICER_ARGON", None)
    assert '"id": 1' in sj.gemini_ask(env=env)("judge this")["text"]
    other = tmp_path / "elsewhere.py"
    other.write_text("print('from the named path')\n")
    assert "named path" in sj.gemini_ask(env={**env, "HARDWARE_SPLICER_ARGON": str(other)})("x")["text"]


def test_the_gemini_judge_runs_argon_with_the_system_python_not_hs_venv(tmp_path, monkeypatch):
    """argon's Playwright is in the system Python's user site, which HS's venv cannot see. An activated venv puts its
    own python3 first on PATH, and PATH can hold ".", so PATH is never searched."""
    import os
    import sys
    fake = tmp_path / "argon.py"
    fake.write_text("print('argon ran')\n")
    on_path = tmp_path / "python3"
    on_path.write_text("#!/bin/sh\necho \"path python\"\n")
    on_path.chmod(0o755)
    env = {**os.environ, "HARDWARE_SPLICER_ARGON": str(fake), "PATH": str(tmp_path)}
    env.pop("HARDWARE_SPLICER_ARGON_PYTHON", None)
    base = tmp_path / "base"
    (base / "bin").mkdir(parents=True)
    base_py = base / "bin" / "python3"
    base_py.write_text("#!/bin/sh\necho \"base python\"\n")
    base_py.chmod(0o755)
    monkeypatch.setattr(sys, "base_prefix", str(base))
    assert sj.argon_python(env) == str(base_py)
    assert "base python" in sj.gemini_ask(env=env)("x")["text"]
    named = tmp_path / "named-python"
    named.write_text("#!/bin/sh\necho named\n")
    named.chmod(0o755)
    assert "named" in sj.gemini_ask(env={**env, "HARDWARE_SPLICER_ARGON_PYTHON": str(named)})("x")["text"]
    import pytest
    with pytest.raises(ValueError):
        sj.argon_python({"HARDWARE_SPLICER_ARGON_PYTHON": "python3"})


def test_argon_is_found_from_a_session_with_a_home_of_its_own(tmp_path, monkeypatch):
    import pwd
    from types import SimpleNamespace

    real, session = tmp_path / "me", tmp_path / "me/.claude-home/main"
    (real / ".local/share/argon").mkdir(parents=True)
    (real / ".local/share/argon/argon.py").write_text("")
    session.mkdir(parents=True)
    monkeypatch.setattr(pwd, "getpwuid", lambda uid: SimpleNamespace(pw_dir=str(real)))
    assert sj.argon_home({"HOME": str(session)}) == str(real)
    assert sj.gemini_page({"HOME": str(session)}) == real / ".local/share/argon/argon.py"
    assert sj.argon_home({"HOME": str(tmp_path / "other")}) == str(tmp_path / "other")  # any other home is taken at its word
    assert sj.argon_home({"HOME": str(session), "HARDWARE_SPLICER_ARGON_HOME": "/x"}) == "/x"
