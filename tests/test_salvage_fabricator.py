"""Regression tests for Station 2 (salvage-fabricator): job record, traces, salvage share, dock & SPICE/kit checks."""
from __future__ import annotations

import importlib.util
import json
from pathlib import Path

from hardware_splicer import bench_jobs, bom_pricing_audit


def test_salvage_fabricator_job_record_traces_and_salvage_validity():
    detail = bench_jobs.job("salvage-fabricator")
    assert detail["ok"] is True
    assert detail["traces"] is True
    assert detail["verdict_suite"] == "older"  # historical receipt predates geometry gate
    assert detail["traces_suite"] == "older"
    assert detail["controller"]["catalog_id"] == "arduino_mega_2560"

    salvaged = [b for b in detail["bom"] if b.get("origin") == "salvaged"]
    assert len(salvaged) / len(detail["bom"]) >= 0.5

    pricing = bom_pricing_audit.audit_job_by_name("salvage-fabricator")
    assert pricing["schema"] == bom_pricing_audit.SCHEMA

    traces = bench_jobs.traces("salvage-fabricator")
    assert len(traces["scenarios"]) == 7


def test_salvage_fabricator_circuit_and_salvage_acceptance():
    root = Path(__file__).resolve().parents[1] / "projects" / "make-it-work" / "salvage-fabricator"
    spec = importlib.util.spec_from_file_location("salvage_fab_acc", root / "acceptance.py")
    acc = importlib.util.module_from_spec(spec)
    assert spec and spec.loader
    spec.loader.exec_module(acc)

    design = root / "design"
    mj = json.loads((design / "machine.json").read_text(encoding="utf-8"))
    failures: list[str] = []
    report: dict = {}
    acc.circuit(design, failures, report)
    acc.check_salvage_and_kit(mj, design, failures, report)
    # The committed design predates the donor spec and geometry gates: both must block it.
    assert any(f.startswith("salvage geometry ") and " HOLD:" in f for f in failures), failures
    assert any("'provides'" in f for f in failures), failures
    assert len(report["panel"]) == 6
    # salvage first is judged line by line now: the share is reported, not gated, and the bought spindle motor
    # must say why no catalogued donor motor was used
    assert report["salvage"]["donor_units"] < report["salvage"]["new_lines"]
    assert not any("at least 50%" in f for f in failures), failures
    assert any(f.startswith("salvage-first: bom line") and "motor" in f for f in failures), failures
