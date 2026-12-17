"""Regression tests for Machine #1 (seed-homelab): job record freshness, traces, salvage share, and SPICE/kit integrity."""
from __future__ import annotations

import importlib.util
import json
from pathlib import Path

from hardware_splicer import bench_jobs, bom_pricing_audit


def test_seed_homelab_job_record_traces_and_salvage_validity():
    detail = bench_jobs.job("seed-homelab")
    assert detail["ok"] is True
    assert detail["traces"] is True
    assert detail["verdict_suite"] == "older"  # historical receipt predates geometry gate
    assert detail["traces_suite"] == "older"
    assert detail["controller"]["catalog_id"] == "arduino_mega_2560"

    salvaged = [b for b in detail["bom"] if b.get("origin") == "salvaged"]
    assert len(salvaged) / len(detail["bom"]) >= 0.5

    pricing = bom_pricing_audit.audit_job_by_name("seed-homelab")
    assert pricing["schema"] == bom_pricing_audit.SCHEMA

    traces = bench_jobs.traces("seed-homelab")
    assert len(traces["scenarios"]) == 7


def test_seed_homelab_circuit_and_salvage_acceptance():
    root = Path(__file__).resolve().parents[1] / "projects" / "make-it-work" / "seed-homelab"
    spec = importlib.util.spec_from_file_location("seed_homelab_acc", root / "acceptance.py")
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
    # the always-on control supply is bought although catalogued donors provide supplies: it must say why
    assert "share" in report["salvage"]
    assert any(f.startswith("salvage-first: bom line") and "psu" in f for f in failures), failures
