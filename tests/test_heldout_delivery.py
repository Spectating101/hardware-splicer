"""The held-out workbench reads archived evidence, not executable jobs."""
from __future__ import annotations

import json
from pathlib import Path
from urllib.parse import quote

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from hardware_splicer import bench_api, bench_jobs


def _fixture(root: Path, slug: str = "future-greenhouse") -> tuple[Path, Path]:
    job = root / "projects/make-it-work/heldout" / slug
    arch = root / "docs/status/generated/heldout-outside-20261218" / slug
    job.mkdir(parents=True)
    arch.mkdir(parents=True)
    (job / "brief.md").write_text("# Job: Future greenhouse\n\nA request.\n\n"
                                "## Enclosure\n\nIn enclosure, `min_wall_thickness_mm` >= 1.5 mm.\n")
    for name in ("function.py", "acceptance.py"):
        (job / name).write_text("raise AssertionError('must never execute this archived suite')\n")
    log = arch / "loop_log.sonnet.jsonl"
    first = {"round": 1, "ok": False, "failures": 3, "suite": "old-wrap",
             "grouped": ["enclosure: min wall 0.0 mm < 1.5 mm",
                         "program, later: did not run: unavailable simulator",
                         "enclosure.closed_dimensions_mm: missing"],
             "report": {"function": {"program": {"start": "FAIL {'peak_w': 2.0}"},
                                     "physics": {"flow_lpm": 1.541}}},
             "designer_said": "I think [machine.json](file:///tmp/design/machine.json) is fixed."}
    second = {"round": 2, "ok": False, "failures": 1, "suite": "new-wrap",
              "grouped": ["independent salvage review: [gemini-neon] missing donor evidence"],
              "report": {"function": {"program": {"start": "pass {'peak_w': 999.0}",
                                                   "later": "pass {'final_ml': [249, 249, 249], 'dry_at_s': None}"}}},
              "judge": {"items": 3, "objections": ["[gemini-neon] missing donor evidence",
                                                   "unattributed objection"], "usd": 0.02}}
    last = {"round": 3, "ok": True, "failures": 0, "grouped": [], "judge": {"items": 3, "objections": []},
            "report": {"function": {"program": {"start": "pass {}"}}}}
    log.write_text("\n".join((json.dumps(first), "{malformed", json.dumps(second), "[]", json.dumps(last))) + "\n")
    return job, log


def test_archive_rounds_preserve_verdicts_and_show_missing_data(tmp_path):
    _, log = _fixture(tmp_path)
    before = log.read_bytes()
    assert bench_jobs.jobs(tmp_path)["jobs"] == []
    assert bench_jobs.jobs(tmp_path)["heldout_jobs"] == [{"name": "future-greenhouse", "title": "Future greenhouse"}]
    result = bench_jobs.heldout_delivery("future-greenhouse", tmp_path)
    [run] = result["runs"]
    assert run["source"].endswith("/future-greenhouse/loop_log.sonnet.jsonl")
    assert run["malformed_lines"] == 2
    r1, r2, r3 = run["rounds"]
    assert [r["line"] for r in run["rounds"]] == [1, 3, 5]
    assert [r["failure_count"] for r in run["rounds"]] == [3, 1, 0]
    assert [r["ok"] for r in run["rounds"]] == [False, False, True]
    assert r1["scenarios"][0]["verdict"] == "FAIL"
    assert r1["scenarios"][1]["not_run"] is True and r1["scenarios"][1]["verdict"] is None
    assert r1["judge"] is None
    assert r1["measurements"] == {"physics": {"flow_lpm": 1.541}}
    assert r1["failures"][0]["current_brief_fields"] == ["enclosure.min_wall_thickness_mm"]
    assert r1["failures"][2]["named_fields"] == ["enclosure.closed_dimensions_mm"]
    assert r1["designer_statement"] == "I think machine.json is fixed."
    # A surprising number cannot upgrade/downgrade a recorded verdict.
    assert r2["scenarios"][0]["verdict"] == "pass"
    assert r2["scenarios"][0]["metrics"] == {"peak_w": 999.0}
    assert r2["scenarios"][1]["metrics"] == {"final_ml": [249, 249, 249], "dry_at_s": None}
    assert r2["judge"]["objections"] == [
        {"judge": "gemini-neon", "message": "[gemini-neon] missing donor evidence"},
        {"judge": None, "message": "unattributed objection"}]
    assert r3["judge"] == {"items": 3, "objections": []}
    assert r3["scenarios"][1] == {"name": "later", "verdict": None, "metrics": None, "recorded": None}
    assert log.read_bytes() == before


def test_discovery_requires_both_directories_and_never_follows_symlinks(tmp_path):
    job, log = _fixture(tmp_path)
    (job.parent / "brief-only").mkdir()
    (log.parent.parent / "archive-only").mkdir()
    (job.parent / "alias").symlink_to(job, target_is_directory=True)
    (log.parent.parent / "alias").symlink_to(log.parent, target_is_directory=True)
    (log.parent / "loop_log.link.jsonl").symlink_to(log)
    assert [j["name"] for j in bench_jobs.heldout_jobs(tmp_path)] == ["future-greenhouse"]
    assert len(bench_jobs.heldout_delivery("future-greenhouse", tmp_path)["runs"]) == 1
    for invalid in ("../future-greenhouse", str(job), "brief-only", "archive-only", "alias", "unknown"):
        with pytest.raises(KeyError):
            bench_jobs.heldout_delivery(invalid, tmp_path)
    with pytest.raises(KeyError):
        bench_jobs.job("future-greenhouse", tmp_path)  # not a live job


def test_delivery_get_endpoint_rejects_paths_and_writes(tmp_path, monkeypatch):
    job, _ = _fixture(tmp_path)
    monkeypatch.setattr(bench_jobs, "repo_root", lambda: tmp_path)
    app = FastAPI()
    app.include_router(bench_api.create_bench_router())
    client = TestClient(app)
    assert client.get("/v1/bench/jobs").json()["heldout_jobs"][0]["name"] == job.name
    base = "/v1/bench/heldout-jobs/"
    url = base + job.name + "/delivery"
    assert client.get(url).json()["runs"][0]["rounds"][0]["judge"] is None
    assert client.post(url).status_code == 405
    for bad in ("../future-greenhouse", str(job), "unknown"):
        assert client.get(base + quote(bad, safe="") + "/delivery").status_code == 404
    assert client.get("/v1/bench/jobs/future-greenhouse").status_code == 404


def test_real_archives_have_recorded_firmware_results():
    root = Path(__file__).resolve().parents[1]
    for slug, expected_count, failures in (("tea-drying-cabinet", 4, [8, 4, 3, 2, 0]),
                                           ("rice-field-water-sampler", 5, [8, 2, 0]),
                                           ("tofu-soybean-soak-bath", 7, [3, 3, 3, 2, 1, 2, 0]),
                                           ("chili-salt-pouch-doser", 6, [5, 2, 2, 2, 2, 2, 2, 2, 12, 1, 0]),
                                           ("milkfish-pond-solar-feeder", 13, [4, 1, 1, 0])):
        result = bench_jobs.heldout_delivery(slug, root)
        run = next(r for r in result["runs"] if r["archive"] == "heldout-outside-20261218"
                   and r["log"] == "loop_log.sonnet.jsonl")
        assert [r["failure_count"] for r in run["rounds"]] == failures
        assert run["rounds"][0]["judge"] is None
        assert len(run["rounds"][-1]["scenarios"]) == expected_count
        assert all(sc["verdict"] == "pass" for sc in run["rounds"][-1]["scenarios"])
        assert run["rounds"][-1]["judge"]["objections"] == []
    # the feeder's runs start at a time of day, written before the measurements
    feeder = bench_jobs.heldout_delivery("milkfish-pond-solar-feeder", root)["runs"]
    last = next(r for r in feeder if r["log"] == "loop_log.sonnet.jsonl")["rounds"][-1]["scenarios"]
    assert {sc["name"]: sc.get("clock_start") for sc in last}["jam_at_dawn"] == "05:59:40"
    assert bench_jobs._scenario("x", "pass 25:00:00 {'a': 1}")["verdict"] is None



def test_scenario_parser_stack_overflow_does_not_abort_archive(tmp_path, monkeypatch):
    _, log = _fixture(tmp_path)
    raw = "pass {'a': " + "-" * 6000 + "1}"
    log.write_text(json.dumps({"round": 1, "report": {"function": {"program": {"start": raw}}}}) + "\n")
    monkeypatch.setattr(bench_jobs, "repo_root", lambda: tmp_path)
    app = FastAPI()
    app.include_router(bench_api.create_bench_router())
    response = TestClient(app).get("/v1/bench/heldout-jobs/future-greenhouse/delivery")
    assert response.status_code == 200
    [scenario] = response.json()["runs"][0]["rounds"][0]["scenarios"]
    assert scenario["recorded"] == raw and scenario["metrics"] is None and scenario["verdict"] is None


@pytest.mark.parametrize("error", [MemoryError, RecursionError])
def test_scenario_literal_parser_errors_are_contained(monkeypatch, error):
    def exhausted(_):
        raise error("parser exhausted")

    monkeypatch.setattr(bench_jobs.ast, "literal_eval", exhausted)
    assert bench_jobs._scenario("start", "pass {}")["verdict"] is None


def test_scenario_only_attempts_literal_eval_for_braced_payload(monkeypatch):
    def unexpected(_):
        pytest.fail("non-dictionary payload passed to literal_eval")

    monkeypatch.setattr(bench_jobs.ast, "literal_eval", unexpected)
    for raw in ("pass (skipped, no simulator)", "pass {'peak_w': 46", "FAIL [1, 2]"):
        assert bench_jobs._scenario("start", raw)["metrics"] is None



@pytest.mark.parametrize("raw", [
    "pass (skipped, no simulator)", "pass {'peak_w': 46", "pass []",
    "FAIL {1, 2}", "pass {'x': set()}", "FAIL {'a': }",
])
def test_invalid_scenario_payload_has_no_recorded_verdict(raw):
    assert bench_jobs._scenario("start", raw) == {
        "name": "start", "recorded": raw, "verdict": None, "metrics": None}


@pytest.mark.parametrize("raw,verdict,metrics", [
    ("pass", "pass", None), ("FAIL", "FAIL", None),
    ("pass {}", "pass", {}), ("FAIL {'peak_w': 46}", "FAIL", {"peak_w": 46}),
])
def test_valid_scenario_payload_preserves_literal_verdict(raw, verdict, metrics):
    assert bench_jobs._scenario("start", raw) == {
        "name": "start", "recorded": raw, "verdict": verdict, "metrics": metrics}



@pytest.mark.parametrize("which", ["jobs", "archives", "job_archive"])
def test_archive_directory_scan_contains_os_errors(tmp_path, monkeypatch, which):
    job, log = _fixture(tmp_path)
    target = {"jobs": job.parent, "archives": log.parent.parent.parent,
              "job_archive": log.parent}[which]
    original = Path.iterdir

    def inaccessible(path):
        if path == target:
            raise PermissionError("directory unreadable")
        return original(path)

    monkeypatch.setattr(Path, "iterdir", inaccessible)
    if which == "job_archive":
        assert bench_jobs.heldout_jobs(tmp_path)[0]["name"] == job.name
        result = bench_jobs.heldout_delivery(job.name, tmp_path)
        assert result["runs"] == []
        assert result["unreadable_archives"] == 1
    else:
        assert bench_jobs.heldout_jobs(tmp_path) == []
        with pytest.raises(KeyError):
            bench_jobs.heldout_delivery(job.name, tmp_path)



def test_oversized_archive_log_is_skipped_before_opening(tmp_path, monkeypatch):
    job, log = _fixture(tmp_path)
    large = log.with_name("loop_log.large.jsonl")
    with large.open("wb") as stream:
        stream.truncate(20 * 1024 * 1024 + 1)
    original = Path.open

    def guarded(path, *args, **kwargs):
        if path == large:
            pytest.fail("oversized log was opened")
        return original(path, *args, **kwargs)

    monkeypatch.setattr(Path, "open", guarded)
    result = bench_jobs.heldout_delivery(job.name, tmp_path)
    assert result["oversized_logs"] == 1 and result["unreadable_logs"] == 0
    assert [run["log"] for run in result["runs"]] == [log.name]


def test_heldout_index_does_not_read_briefs(tmp_path, monkeypatch):
    job, _ = _fixture(tmp_path)
    original = Path.read_text

    def guarded(path, *args, **kwargs):
        if path == job / "brief.md":
            pytest.fail("index read an unused brief")
        return original(path, *args, **kwargs)

    monkeypatch.setattr(Path, "read_text", guarded)
    assert bench_jobs.heldout_jobs(tmp_path) == [{"name": job.name, "title": "Future greenhouse"}]



def test_greenhouse_controller_rejection_did_not_run_any_scenario():
    root = Path(__file__).resolve().parents[1]
    [run] = bench_jobs.heldout_delivery("orchid-greenhouse-mister", root)["runs"]
    first, second = run["rounds"]
    assert first["ok"] is False and first["judge"] is None
    assert any(f["message"].startswith("controller.catalog_id / controller.fqbn:") for f in first["failures"])
    assert len(first["scenarios"]) == len(second["scenarios"]) == 7
    assert [s["name"] for s in first["scenarios"]] == [s["name"] for s in second["scenarios"]]
    assert all(s["not_run"] is True and s["recorded"] is None
               and s["metrics"] is None and s["verdict"] is None for s in first["scenarios"])
    assert all(s["verdict"] == "pass" and not s.get("not_run") for s in second["scenarios"])



def test_future_per_judge_summaries_ignore_bad_entries_and_preserve_merged_objections(tmp_path):
    job, log = _fixture(tmp_path)
    valid = [{"judge": "claude-opus-5-5", "items": 5, "objections": 0, "usd": 0.04},
             {"judge": "gemini-neon:b", "items": 5, "objections": 2, "usd": 0.0}]
    bad = [None, "judge", {}, {**valid[0], "judge": " "}, {**valid[0], "items": True},
           {**valid[0], "items": -1}, {**valid[0], "objections": 1.5},
           {**valid[0], "objections": -1}, {**valid[0], "usd": True},
           {**valid[0], "usd": -0.01}, {**valid[0], "usd": "0.04"},
           {**valid[0], "usd": float("inf")}, {**valid[0], "usd": 10**400}]
    merged = ["[gemini-neon:b] donor not justified"]
    row = {"round": 1, "ok": False, "failures": 1, "grouped": ["independent salvage review: " + merged[0]],
           "judge": {"items": 5, "objections": merged, "judges": [{**valid[0], "judge": "  claude-opus-5-5  "}, *bad, valid[0], valid[1]]}}
    log.write_text(json.dumps(row) + "\n")
    [run] = bench_jobs.heldout_delivery(job.name, tmp_path)["runs"]
    assert run["malformed_lines"] == 0
    [record] = run["rounds"]
    assert record["judge"]["judges"] == valid
    assert record["judge"]["judges_unreadable"] == len(bad) + 1
    assert record["judge"]["judges_disagree"] == ["gemini-neon:b"]
    assert record["judge"]["objections"] == [{"judge": "gemini-neon:b", "message": merged[0]}]
    assert record["ok"] is False and record["failure_count"] == 1
    row["judge"]["judges"] = {"judge": "not a list"}
    log.write_text(json.dumps(row) + "\n")
    judge = bench_jobs.heldout_delivery(job.name, tmp_path)["runs"][0]["rounds"][0]["judge"]
    assert judge["judges"] == [] and judge["judges_unreadable"] == 1
    assert judge["judges_disagree"] == []



def test_coffee_archive_distinguishes_passed_scenarios_from_merged_judge_objections():
    root = Path(__file__).resolve().parents[1]
    [run] = bench_jobs.heldout_delivery("coffee-sample-cooler", root)["runs"]
    _, blocked, cleared = run["rounds"]
    assert blocked["round"] == 2 and blocked["ok"] is False and blocked["failure_count"] == 2
    assert len(blocked["scenarios"]) == 7 and all(s["verdict"] == "pass" for s in blocked["scenarios"])
    assert len(blocked["judge"]["objections"]) == 2
    assert all(o["judge"] == "gemini-neon:b" for o in blocked["judge"]["objections"])
    assert all(f["message"].startswith("independent salvage review:") for f in blocked["failures"])
    assert "judges" not in blocked["judge"]
    assert cleared["round"] == 3 and cleared["ok"] is True and cleared["failure_count"] == 0
    assert cleared["judge"]["objections"] == []
    assert all(s["verdict"] == "pass" for s in cleared["scenarios"])



@pytest.mark.parametrize("slug,count", [("tea-drying-cabinet", 4), ("rice-field-water-sampler", 5)])
def test_old_controller_rejection_precedes_simulation(slug, count):
    root = Path(__file__).resolve().parents[1]
    [run] = bench_jobs.heldout_delivery(slug, root)["runs"]
    first = run["rounds"][0]
    assert any(f["message"].startswith("controller: catalog_id from [") for f in first["failures"])
    assert len(first["scenarios"]) == count
    assert all(s.get("not_run") is True and s["verdict"] is None and s["recorded"] is None
               for s in first["scenarios"])


@pytest.mark.parametrize("malformed", [None, [], "bad report", 12])
def test_present_malformed_program_never_becomes_not_run(tmp_path, malformed):
    job, log = _fixture(tmp_path)
    first = {"round": 1, "ok": False, "failures": 1, "grouped": ["controller: catalog_id from [invalid]"],
             "report": {"function": {"program": malformed}}}
    second = {"round": 2, "ok": True, "failures": 0, "grouped": [],
              "report": {"function": {"program": {"start": "pass", "later": "pass"}}}}
    log.write_text(json.dumps(first) + "\n" + json.dumps(second) + "\n")
    first = bench_jobs.heldout_delivery(job.name, tmp_path)["runs"][0]["rounds"][0]
    assert first["program_unreadable"] is True
    assert len(first["scenarios"]) == 2
    assert all(s.get("unreadable") is True and not s.get("not_run") and s["verdict"] is None
               for s in first["scenarios"])


def test_present_empty_program_is_unrecorded_not_not_run(tmp_path):
    job, log = _fixture(tmp_path)
    first = {"round": 1, "ok": False, "failures": 1, "grouped": ["controller: catalog_id from [invalid]"],
             "report": {"function": {"program": {}}}}
    second = {"round": 2, "report": {"function": {"program": {"start": "pass"}}}}
    log.write_text(json.dumps(first) + "\n" + json.dumps(second) + "\n")
    first = bench_jobs.heldout_delivery(job.name, tmp_path)["runs"][0]["rounds"][0]
    assert first["program_unreadable"] is False
    assert first["scenarios"] == [{"name": "start", "recorded": None, "metrics": None, "verdict": None}]


def test_explicit_null_scenario_is_unreadable():
    assert bench_jobs._scenario("start", None)["unreadable"] is True



def test_mixed_grouped_failure_messages_are_unrecorded_not_partially_filtered(tmp_path):
    job, log = _fixture(tmp_path)
    row = {"round": 1, "ok": False, "failures": 2,
           "grouped": ["independent salvage review: [gemini-neon:b] donor", {"unexpected": "failure"}]}
    log.write_text(json.dumps(row) + "\n")
    [result] = bench_jobs.heldout_delivery(job.name, tmp_path)["runs"][0]["rounds"]
    assert result["failures"] is None
    assert result["failure_count"] == 2 and result["ok"] is False



@pytest.mark.parametrize("merged", [None, "not a list", ["[claude-opus-5-5] objection", 3]])
def test_unrecorded_merged_objections_flag_every_valid_summary(tmp_path, merged):
    job, log = _fixture(tmp_path)
    summaries = [{"judge": "claude-opus-5-5", "items": 3, "objections": 1, "usd": 0.04},
                 {"judge": "gemini-neon:b", "items": 3, "objections": 0, "usd": 0}]
    row = {"round": 1, "ok": False, "failures": 1, "judge": {"items": 3, "objections": merged, "judges": summaries}}
    log.write_text(json.dumps(row) + "\n")
    [round_record] = bench_jobs.heldout_delivery(job.name, tmp_path)["runs"][0]["rounds"]
    assert round_record["judge"]["objections"] is None
    assert round_record["judge"]["judges"] == summaries
    assert round_record["judge"]["judges_disagree"] == [s["judge"] for s in summaries]
    assert round_record["judge"]["judges_unreadable"] == 0
    assert round_record["ok"] is False and round_record["failure_count"] == 1
