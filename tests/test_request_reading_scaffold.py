"""A job scaffolded with a second reader carries that reading in its brief, and nothing else changes."""
import json
from pathlib import Path

from hardware_splicer import prompt_to_job as ptj

ARCHIVE = Path(__file__).resolve().parents[1] / "docs/status/generated/request-reading-batch1-20261218"
REQUESTS = {r["id"]: r["request"] for r in json.loads((ARCHIVE / "requests.json").read_text(encoding="utf-8"))}
RECORDED = json.loads((ARCHIVE / "second_reader_sonnet.json").read_text(encoding="utf-8"))


def _scaffold(tmp_path, job, reader):
    return ptj.scaffold_job(REQUESTS[job], tmp_path / job, name=job, verify_mutants=False, reader=reader)


def test_the_recorded_reading_reaches_the_brief_with_the_requests_own_words(tmp_path) -> None:
    job = "temple-incense-sorter"
    res = _scaffold(tmp_path, job, lambda text: RECORDED[job]["reading"])
    assert res["request_reading"]["ran"] and "request_reading.json" in res["files"]
    brief = (tmp_path / job / "brief.md").read_text(encoding="utf-8")
    section = brief.split("## What a second reader found in the request", 1)[1]
    saved = json.loads((tmp_path / job / "request_reading.json").read_text(encoding="utf-8"))
    beyond = [f for rows in saved["reconciled"]["beyond_patterns"].values() for f in rows]
    assert beyond, "the recorded reading found setpoints and fault behaviours the patterns do not read"
    for fact in beyond:
        assert fact["quote"] in REQUESTS[job] and f'"{fact["quote"]}"' in section
    assert "Each batch should be between 20 and 24 sticks" in section
    for field in saved["reconciled"]["settled"]:
        assert f"`{field}`" in section


def test_a_second_reading_changes_no_limit_the_acceptance_suite_enforces(tmp_path) -> None:
    job = "tea-leaf-moisture-tumbler"
    plain = ptj.scaffold_job(REQUESTS[job], tmp_path / "plain", name=job, verify_mutants=False)
    # A reader that contradicts every figure: quoted from the request, so HS keeps it, and it still decides nothing.
    wrong = {**RECORDED[job]["reading"], "constraints": {
        k: {**v, "value": v["value"] * 3} if isinstance(v.get("value"), (int, float)) else v
        for k, v in RECORDED[job]["reading"]["constraints"].items()}}
    read = ptj.scaffold_job(REQUESTS[job], tmp_path / "read", name=job, verify_mutants=False, reader=lambda text: wrong)
    assert read["constraints"] == plain["constraints"]
    assert (tmp_path / "read/acceptance.py").read_text() == (tmp_path / "plain/acceptance.py").read_text()
    assert (tmp_path / "read/job_spec.json").read_text() == (tmp_path / "plain/job_spec.json").read_text()
    assert read["request_reading"]["open"], "a reading that disagrees is listed as open, not adopted"
    section = (tmp_path / "read/brief.md").read_text(encoding="utf-8").split("## What a second reader found", 1)[1]
    assert "Open: the two readers do not agree" in section
    assert (tmp_path / "read/brief.md").read_text(encoding="utf-8").startswith(
        (tmp_path / "plain/brief.md").read_text(encoding="utf-8"))


def test_a_reader_that_did_not_run_is_recorded_and_leaves_the_brief_alone(tmp_path) -> None:
    job = "orchid-mist-cart-sprayer"
    plain = ptj.scaffold_job(REQUESTS[job], tmp_path / "plain", name=job, verify_mutants=False)
    down = {"ran": False, "why": "no reply from the model", "facts": [], "dropped": [], "constraints": {}, "unreadable": []}
    res = _scaffold(tmp_path, job, lambda text: down)
    assert res["request_reading"] == {"ran": False, "why": "no reply from the model", "settled": [], "open": [],
                                      "beyond_patterns": {}}
    assert (tmp_path / job / "brief.md").read_text() == (tmp_path / "plain/brief.md").read_text()
    assert plain["request_reading"] is None and "request_reading.json" not in plain["files"]


def test_the_tool_scaffolds_without_a_model_unless_asked(tmp_path, monkeypatch) -> None:
    from hardware_splicer import engineering_toolbelt as tb
    from hardware_splicer import request_reader

    job = "workshop-screw-tray-indexer"
    calls = []

    def read(text, **kwargs):
        calls.append(kwargs)
        return RECORDED[job]["reading"]

    monkeypatch.setattr(request_reader, "read", read)
    args = {"prompt": REQUESTS[job], "name": job, "verify_mutants": False}
    off = tb.call("hs_prompt_to_job", {**args, "out_dir": str(tmp_path / "off")})
    assert not calls and "second reader" not in off["summary"]
    on = tb.call("hs_prompt_to_job", {**args, "out_dir": str(tmp_path / "on"), "second_reader": True, "reader_model": "helium"})
    assert calls == [{"model": "helium", "account": ""}] and "second reader:" in on["summary"]
