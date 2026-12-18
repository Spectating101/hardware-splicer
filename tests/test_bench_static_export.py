"""Static workbench snapshot exporter: exports jobs, boards, tools, and records for zero-install hosting."""
from __future__ import annotations

import json
from pathlib import Path

from hardware_splicer import bench_static_export as exp


def test_export_snapshot_writes_jobs_boards_tools_and_manifest(tmp_path: Path):
    out = tmp_path / "snapshot"
    manifest = exp.export_snapshot(out, include_models=False)
    assert manifest["schema"] == "hardware_splicer.bench_snapshot.v1"
    assert manifest["jobs"] >= 12
    assert manifest["design_boards"] >= 5
    assert manifest["tools"] >= 40
    assert (out / "meta.json").is_file()
    assert (out / "jobs.json").is_file()
    assert (out / "design_boards.json").is_file()
    assert (out / "tools.json").is_file()
    assert (out / "external_tools.json").is_file()

    listing = json.loads((out / "jobs.json").read_text(encoding="utf-8"))
    assert {"tea-drying-cabinet", "rice-field-water-sampler"} <= {j["name"] for j in listing["heldout_jobs"]}
    delivery = json.loads((out / "heldout-jobs/tea-drying-cabinet/delivery.json").read_text(encoding="utf-8"))
    assert delivery["name"] == "tea-drying-cabinet" and delivery["runs"]
    jobs = listing["jobs"]
    names = {j["name"] for j in jobs}
    assert {
        "electric-lift",
        "pump-alternation-plc",
        "hydrogen-control-plc",
        "seed-homelab",
        "salvage-fabricator",
        "electronics-test-bench",
    }.issubset(names)
    assert (out / "jobs" / "electric-lift.json").is_file()
    assert (out / "jobs" / "hydrogen-control-plc.json").is_file()
    assert (out / "jobs" / "hydrogen-control-plc" / "pricing.json").is_file()
    assert (out / "jobs" / "hydrogen-control-plc" / "kit" / "plc" / "main.st").is_file()
    assert (out / "jobs" / "seed-homelab.json").is_file()
    assert (out / "jobs" / "seed-homelab" / "traces.json").is_file()
    assert (out / "jobs" / "seed-homelab" / "pricing.json").is_file()
    assert (out / "jobs" / "salvage-fabricator.json").is_file()
    assert (out / "jobs" / "salvage-fabricator" / "traces.json").is_file()
    assert (out / "jobs" / "salvage-fabricator" / "pricing.json").is_file()
    assert (out / "jobs" / "electronics-test-bench.json").is_file()
    assert (out / "jobs" / "electronics-test-bench" / "traces.json").is_file()
    assert (out / "jobs" / "electronics-test-bench" / "pricing.json").is_file()

    boards = json.loads((out / "design_boards.json").read_text(encoding="utf-8"))["boards"]
    assert any(b["name"] == "catsink-usbc-pd" for b in boards)
    assert (out / "design_boards" / "catsink-usbc-pd" / "design.json").is_file()
    assert (out / "design_boards" / "catsink-usbc-pd" / "pricing.json").is_file()

    spine = json.loads((out / "spine.json").read_text(encoding="utf-8"))
    assert spine["run"]["model"] is False
    machine = json.loads((out / "machine.json").read_text(encoding="utf-8"))
    assert machine["models_included"] is False
    ai_st = json.loads((out / "ai_status.json").read_text(encoding="utf-8"))
    assert ai_st["mode"] == "static"



def test_export_keeps_indexed_archive_error_records_and_healthy_jobs(tmp_path, monkeypatch):
    out = tmp_path / "snapshot"
    original = exp.bench_jobs.heldout_delivery

    def unreadable(slug, root):
        if slug == "tea-drying-cabinet":
            raise PermissionError("private path not to be published")
        return original(slug, root)

    monkeypatch.setattr(exp.bench_jobs, "heldout_delivery", unreadable)
    manifest = exp.export_snapshot(out, include_models=False)
    listing = json.loads((out / "jobs.json").read_text(encoding="utf-8"))
    records = {item["name"]: json.loads(
        (out / "heldout-jobs" / item["name"] / "delivery.json").read_text(encoding="utf-8"))
        for item in listing["heldout_jobs"]}
    assert records["tea-drying-cabinet"] == {
        "name": "tea-drying-cabinet",
        "title": next(item["title"] for item in listing["heldout_jobs"] if item["name"] == "tea-drying-cabinet"),
        "runs": [], "error": "Archived delivery record unavailable."}
    assert records["rice-field-water-sampler"]["runs"]
    assert manifest["jobs"] and (out / "meta.json").is_file()
