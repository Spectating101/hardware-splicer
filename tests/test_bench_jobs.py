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
                          "drive": {"rpm": 120, "life": {"hours": 9000}, "note": "passive"},
                          "parts_ntd": 17000}, "designer_said": "done", "judge": {"items": 3, "objections": []}}]
    (d / "loop_log.jsonl").write_text("\n".join(json.dumps(r) for r in rounds) + "\n", encoding="utf-8")
    (d / "design" / "machine.json").write_text(json.dumps({"bom": [{"part": "x"}], "quote": {"total_ntd": 28000}}))
    (d / "design" / "wiring.md").write_text("# wiring")
    (d / "design" / "firmware" / "p" / "p.ino").write_text("void setup(){}")
    (d / "design" / "plc").mkdir()
    (d / "design" / "plc" / "main.st").write_text("PROGRAM main END_PROGRAM")
    (d / "design" / "plc" / "globals.csv").write_text("Class,Identifiers,Address,Type\nVAR_GLOBAL,X0,X0.0,BOOL\n")
    (d / "design" / ".hidden.md").write_text("no")
    (d / "secret.env").write_text("KEY=1")
    return d


def test_a_job_reads_its_brief_rounds_verdict_and_kit(tmp_path):
    _job(tmp_path)
    [summary] = bench_jobs.jobs(tmp_path)["jobs"]
    assert summary == {"name": "pumps", "title": "a pump panel", "intro": "A real request, budget NT$30,000.",
                       "rounds": 2, "ok": True, "rechecked": False, "failures": 0, "quote_ntd": 28000, "parts_ntd": 17000, "picture": None, "traces": False,
                       "verdict_suite": "unrecorded", "traces_suite": None}
    job = bench_jobs.job("pumps", tmp_path)
    assert [s["heading"] for s in job["sections"]] == ["The client's request (original)", "What to deliver"]
    # a section of measured values ("drive") is not a list of verdicts, so it gets no pass count
    assert job["salvage_review"] == {"items": 3, "objections": []}
    assert job["tally"] == {"program": {"passed": 2, "total": 2}, "panel": {"passed": 1, "total": 1}}
    assert job["rounds_detail"][0]["said"] == "Fixed machine.json and more"   # the throwaway workspace path is dropped
    assert [f["path"] for f in job["kit"]] == ["firmware/p/p.ino", "machine.json", "plc/globals.csv", "plc/main.st", "wiring.md"]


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


def test_a_verdict_says_whether_it_came_from_the_suite_as_it_is_now(tmp_path):
    d = _job(tmp_path)
    (d / "acceptance.py").write_text("print('v2')\n")
    from hardware_splicer.acceptance_trace import suite_fingerprint
    rows = [json.loads(x) for x in (d / "loop_log.jsonl").read_text().splitlines()]
    rows[-1]["suite"] = "0123456789ab"                       # logged under an older version of the suite
    (d / "loop_log.jsonl").write_text("\n".join(json.dumps(r) for r in rows) + "\n")
    (d / "traces.json").write_text(json.dumps({"suite": suite_fingerprint(d / "acceptance.py"), "scenarios": []}))
    s = bench_jobs.jobs(tmp_path)["jobs"][0]
    assert s["verdict_suite"] == "older" and s["traces_suite"] == "current"
    assert [r["suite"] for r in bench_jobs.job("pumps", tmp_path)["rounds_detail"]][-1] == "older"
    with (d / "loop_log.jsonl").open("a") as fh:   # the suite changed; the loop re-ran it on the same design
        fh.write(json.dumps({"round": 0, "recheck": True, "ok": True, "failures": 0, "report": rows[-1].get("report"),
                             "suite": suite_fingerprint(d / "acceptance.py")}) + "\n")
    s = bench_jobs.jobs(tmp_path)["jobs"][0]
    assert s["verdict_suite"] == "current" and s["rechecked"] and s["rounds"] == len(rows)


def test_brief_only_job_has_no_acceptance_verdict(tmp_path):
    d = tmp_path / "projects" / "make-it-work" / "unrun"
    d.mkdir(parents=True)
    (d / "brief.md").write_text(BRIEF)
    summary = bench_jobs.jobs(tmp_path)["jobs"][0]
    assert summary["ok"] is None and summary["failures"] is None and summary["rounds"] == 0
    detail = bench_jobs.job("unrun", tmp_path)
    assert detail["rounds_detail"] == [] and detail["kit"] == [] and detail["report"] == {}


def test_a_job_names_the_drawing_that_shows_it_best():
    rows = {j["name"]: j["picture"] for j in bench_jobs.jobs()["jobs"]}
    assert rows["electric-lift"] == "layout.svg" and rows["pump-alternation"] == "panel_layout.svg"
    assert rows["fielddeck-fold"].endswith("_iso.png") and rows["planar-arm-salvage"] is None
    for name, rel in rows.items():
        assert rel is None or bench_jobs.kit_file(name, rel)[1].startswith("image/")
