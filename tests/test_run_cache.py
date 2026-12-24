import json

import pytest

from hardware_splicer import behaviour_checks as bc, firmware_compile, firmware_sim, run_cache
from tests.behaviour_cases import BOM, CASES, on

needs_sim = pytest.mark.skipif(firmware_sim.harness_path() is None or firmware_compile.cli_path() is None, reason="simavr harness or arduino-cli missing")


@pytest.fixture
def cache(tmp_path, monkeypatch):
    monkeypatch.setenv(run_cache.ENV, str(tmp_path / "cache"))
    monkeypatch.setattr(run_cache, "used", {"kept": 0, "done": 0})
    return tmp_path / "cache"


def test_without_a_folder_named_nothing_is_kept(monkeypatch):
    monkeypatch.delenv(run_cache.ENV, raising=False)
    ran = []
    for _ in range(2):
        run_cache.through("ab" * 32, lambda: ran.append(1) or {"n": 1})
    assert len(ran) == 2


def test_an_answer_is_kept_and_a_bad_one_is_asked_again(cache):
    asked = []
    k = run_cache.key("step", ["run_cache.py"], {"a": 1})
    assert run_cache.through(k, lambda: asked.append(1) or {"ok": False}, lambda g: g["ok"]) == {"ok": False}
    assert run_cache.through(k, lambda: asked.append(1) or {"ok": True}, lambda g: g["ok"]) == {"ok": True}
    assert run_cache.through(k, lambda: asked.append(1) or {"ok": True}, lambda g: g["ok"]) == {"ok": True}
    assert len(asked) == 2 and run_cache.used == {"kept": 1, "done": 2}


def test_a_damaged_file_is_a_miss(cache):
    k = run_cache.key("step", [], 1)
    run_cache.through(k, lambda: {"n": 1})
    next(cache.glob("??/*.z")).write_bytes(b"not zlib")
    assert run_cache.through(k, lambda: {"n": 2}) == {"n": 2}


def test_the_key_follows_bytes_and_figures_and_not_the_order_of_a_set(tmp_path):
    f = tmp_path / "a.txt"
    f.write_text("one")
    first = run_cache.key("s", [], run_cache.of_files([f]), {"b", "a", "c"})
    assert first == run_cache.key("s", [], run_cache.of_files([f]), {"c", "b", "a"})
    f.write_text("two")
    assert first != run_cache.key("s", [], run_cache.of_files([f]), {"a", "b", "c"})


def test_the_oldest_answers_go_first(cache):
    import os

    for n in range(4):
        k = run_cache.key("s", [], n)
        run_cache.put_bytes(k, os.urandom(1000))
        os.utime(cache / k[:2] / (k + ".z"), (n, n))
    run_cache.trim(2500)
    left = {p.name for p in cache.glob("??/*")}
    assert left == {run_cache.key("s", [], n) + ".z" for n in (2, 3)}


def _design(tmp_path, sketch):
    home = tmp_path / "design/firmware/fw"
    home.mkdir(parents=True, exist_ok=True)
    (home / "fw.ino").write_text(sketch)
    return tmp_path / "design"


@needs_sim
def test_a_run_that_was_kept_gives_the_same_verdict_and_a_changed_sketch_runs_again(cache, tmp_path):
    c = CASES["guarded grinder"]
    spec = bc.make_spec(c["signals"], c["rules"])
    first = bc.check(spec, _design(tmp_path, c["sketch"]), c["machine"], BOM)
    done = dict(run_cache.used)
    again = bc.check(spec, tmp_path / "design", c["machine"], BOM)
    assert json.loads(json.dumps(again)) == json.loads(json.dumps(first)) and run_cache.used["done"] == done["done"]
    fails, _ = bc.check(spec, _design(tmp_path, c["sketch"].replace(*c["mutants"][2][1:])), c["machine"], BOM)
    assert any("r3" in f for f in fails) and run_cache.used["done"] > done["done"]


@needs_sim
def test_one_rule_alone_says_nothing_of_the_others(cache, tmp_path):
    c = CASES["guarded grinder"]
    spec = bc.make_spec(c["signals"], c["rules"])
    fails, report = bc.check(spec, _design(tmp_path, c["sketch"]), c["machine"], BOM, only=["r3"])
    assert not fails and [r["id"] for r in report["rules"]] == ["r3"] and report["only"] == ["r3"] and "main_job" not in report
    assert "no rule r9" in bc.check(spec, tmp_path / "design", c["machine"], BOM, only=["r9"])[0][0]
    _, report = bc.check(spec, tmp_path / "design", c["machine"], BOM, only=["r4"])  # a "never" is watched in every run
    assert [r["id"] for r in report["rules"]] == ["r4"] and report["rules"][0]["result"] == "passed" and report["runs"] > 3
    assert on("start")
