"""Figures: Diodes DMP4015SSS (DS35416), Alpha & Omega AOD4185, Consonance CN3791 Rev 1.0 (gate driver 40 ns into 2 nF, 6.3 V)."""
import pytest

from hardware_splicer import design_lint, engineering_toolbelt as tb, fet_switching_loss as fsl

CN3791 = {"rated_time_ns": 40, "rated_load_pf": 2000, "swing_v": 6.3}
DMP4015SSS = {"qgd_nc": 13.5, "qgs_nc": 14.2, "ciss_pf": 4234, "rds_on_mohm": 15, "rth_ja_c_w": 88}
AOD4185 = {"qgd_nc": 8.6, "qgs_nc": 7.0, "ciss_pf": 2550, "rds_on_mohm": 20, "rth_ja_c_w": 50, "tj_max_c": 175}
BUCK = dict(vin_v=28, current_a=2, f_khz=300, vout_v=4.2)


def test_the_arithmetic_on_a_hand_worked_case():
    row = fsl.estimate({"qgd_nc": 10, "rds_on_mohm": 50, "rth_ja_c_w": 60}, {"drive_current_a": 0.5}, vin_v=20, current_a=1, f_khz=100,
                       ambient_c=25)
    assert row["edge_ns"] == 20 and row["transition_w"] == pytest.approx(0.04) and row["conduction_w"] == pytest.approx(0.05)
    assert row["junction_c"] == pytest.approx(25 + 0.09 * 60) and row["verdict"] == "ok"
    assert "lower bound" in row["notes"][0]


def test_the_so8_swap_on_the_cn3791_charger_is_marginal_and_the_reference_dpak_is_not():
    """Soldered MPPT charger, 2026-12-12: the designer swapped the reference board's AOD4185 (DPAK) for a DMP4015SSS (SO-8)
    to fit; an outside reviewer said it would overheat at 28 V in and nothing in HS could say either way."""
    so8 = fsl.estimate(DMP4015SSS, CN3791, **BUCK)
    dpak = fsl.estimate(AOD4185, CN3791, **BUCK)
    assert so8["verdict"] == "marginal" and so8["transition_w"] == pytest.approx(1.1, abs=0.1) and "2.1 times" in so8["notes"][0]
    assert dpak["verdict"] == "ok" and dpak["transition_w"] < 0.7 * so8["transition_w"] and dpak["junction_c"] < 80


def test_the_lint_refuses_a_design_whose_switch_is_within_its_margin(monkeypatch):
    rows = fsl.check_design({"parts": [{"ref": "Q1"}], "board": {"switching_fets": [
        {"ref": "Q1", "fet": DMP4015SSS, "driver": CN3791, **BUCK}, {"ref": "Q9", "fet": {}, "driver": {}}, {"ref": "Q1", "fet": {}, "driver": CN3791, **BUCK}]}})
    assert [r["verdict"] for r in rows] == ["marginal", "error", "error"] and rows[0]["message"].startswith("Q1: about")


def test_the_toolbelt_reports_it():
    env = tb.call("hs_fet_switching_loss", {"fet": DMP4015SSS, "driver": CN3791, **BUCK})
    assert env["ok"] is False and "junction about" in env["summary"]
