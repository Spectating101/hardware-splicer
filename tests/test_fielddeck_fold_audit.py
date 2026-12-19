"""Regression tests for the independent FieldDeck Fold rev2 pre-fab audit."""
from __future__ import annotations

import importlib.util
from pathlib import Path

import pytest

AUDIT_PATH = Path(__file__).resolve().parents[1] / "projects/make-it-work/fielddeck-fold/independent_audit.py"


def _load_audit():
    spec = importlib.util.spec_from_file_location("fielddeck_independent_audit", AUDIT_PATH)
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_fielddeck_fold_rev2_independent_audit_blocks_known_prefab_defects():
    pytest.importorskip("shapely", reason="the hinge polygon checks need the keyboard-splice extra")
    mod = _load_audit()
    res = mod.audit(run_kicad_drc=False)
    assert res["fab_ready"] is False
    ids = {f["id"]: f["severity"] for f in res["findings"]}

    # Must catch every real pre-fab blocker found in rev2 without hiding behind resolve_best_pcb().
    for required_blocker in (
        "top_level_pcb_stale_control_deck",
        "top_level_pcb_diverges_main_carrier",
        "usbc_cc_double_rd_conflict",
        "ch224k_vdd_cold_start_loop",
        "bq25895_vbat_missing_decoupling",
        "vbat_connector_underrated",
        "power_trace_width_undersized",
        "spice_hardcoded_input_current",
    ):
        assert ids.get(required_blocker) == "BLOCKER", (required_blocker, ids)

    for required_warning in (
        "inductor_lcsc_rating_mismatch",
        "spice_behavioral_boost_model",
        "cm5_symbol_erc_blind",
    ):
        assert ids.get(required_warning) == "WARNING", (required_warning, ids)

    assert len(res["verified"]) >= 2
