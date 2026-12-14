"""The workbench's client jobs come from each job's records and serve only its kit files."""
from __future__ import annotations

import json
from pathlib import Path

from fastapi import FastAPI
from fastapi.testclient import TestClient

from hardware_splicer import bench_api, bench_jobs

BRIEF = """# Job: a pump panel

A real request, budget NT$30,000.

More intro.

## The client's request (original)

三台泵浦

## What to deliver

- a kit
"""


def _job(root: Path) -> Path:
    d = root / "projects" / "make-it-work" / "pumps"
    (d / "design" / "firmware" / "p").mkdir(parents=True)
    (d / "brief.md").write_text(BRIEF, encoding="utf-8")
    rounds = [{"round": 1, "ok": False, "failures": 2, "grouped": ["program: low"], "report": {"program": {"a": "FAIL"}},
               "designer_said": "Fixed [machine.json](file:///tmp/hs_loop_ws_x/design/machine.json) and more"},
              {"round": 2, "ok": True, "failures": 0, "grouped": [],
               "report": {"program": {"a": "pass {}", "b": "pass {}"}, "panel": {"c": "pass"}, "quote_ntd": 28000,
                          "parts_ntd": 17000}, "designer_said": "done"}]
    (d / "loop_log.jsonl").write_text("\n".join(json.dumps(r) for r in rounds) + "\n", encoding="utf-8")
    (d / "design" / "machine.json").write_text(json.dumps({"bom": [{"part": "x"}], "quote": {"total_ntd": 28000}}))
    (d / "design" / "wiring.md").write_text("# wiring")
    (d / "design" / "firmware" / "p" / "p.ino").write_text("void setup(){}")
    (d / "design" / ".hidden.md").write_text("no")
    (d / "secret.env").write_text("KEY=1")
    return d


def test_a_job_reads_its_brief_rounds_verdict_and_kit(tmp_path):
    _job(tmp_path)
    [summary] = bench_jobs.jobs(tmp_path)["jobs"]
    assert summary == {"name": "pumps", "title": "a pump panel", "intro": "A real request, budget NT$30,000.",
                       "rounds": 2, "ok": True, "failures": 0, "quote_ntd": 28000, "parts_ntd": 17000, "traces": False}
    job = bench_jobs.job("pumps", tmp_path)
    assert [s["heading"] for s in job["sections"]] == ["The client's request (original)", "What to deliver"]
    assert job["tally"] == {"program": {"passed": 2, "total": 2}, "panel": {"passed": 1, "total": 1}}
    assert job["rounds_detail"][0]["said"] == "Fixed machine.json and more"   # the throwaway workspace path is dropped
    assert [f["path"] for f in job["kit"]] == ["firmware/p/p.ino", "machine.json", "wiring.md"]


def test_only_listed_kit_files_are_served(tmp_path):
    _job(tmp_path)
    path, media = bench_jobs.kit_file("pumps", "wiring.md", tmp_path)
    assert path.read_text() == "# wiring" and media == "text/markdown"
    for bad in ("../secret.env", ".hidden.md", "../brief.md", "/etc/passwd"):
        try:
            bench_jobs.kit_file("pumps", bad, tmp_path)
        except FileNotFoundError:
            continue
        raise AssertionError(f"{bad} was served")


def test_the_routes_answer_404_for_unknown_jobs_and_missing_traces(monkeypatch, tmp_path):
    _job(tmp_path)
    monkeypatch.setattr(bench_jobs, "repo_root", lambda: tmp_path)
    app = FastAPI()
    app.include_router(bench_api.create_bench_router())
    c = TestClient(app)
    assert c.get("/v1/bench/jobs").json()["jobs"][0]["name"] == "pumps"
    assert c.get("/v1/bench/jobs/nope").status_code == 404
    assert c.get("/v1/bench/jobs/pumps/traces").status_code == 404
    assert c.get("/v1/bench/jobs/pumps/kit/wiring.md").text == "# wiring"
    assert c.get("/v1/bench/jobs/pumps/kit/..%2Fsecret.env").status_code == 404
