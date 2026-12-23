"""Tests for the deterministic hardware buildability gate (routing, DRC, RP2040 bootability, BOM coverage, STEP fit, SPICE fidelity)."""
from __future__ import annotations

import json
from pathlib import Path

from hardware_splicer import buildability_gate as bg

REPO = Path(__file__).resolve().parents[1]


def test_spice_fidelity_distinguishes_behavioral_from_component_level(tmp_path: Path):
    (tmp_path / "behav.cir").write_text(
        "* behavioral\nB_EN n_en 0 V = 0.5 * (1 + tanh((V(n_vbat) - 3.0) / 0.01))\n.end\n",
        encoding="utf-8",
    )
    (tmp_path / "behav_no_tanh.cir").write_text(
        "* behavioral regulator without tanh\nBBUCK reg 0 V = min(12.05, V(vin) - 0.35)\n.end\n",
        encoding="utf-8",
    )
    (tmp_path / "mixed_g_value.cir").write_text(
        "* switch model plus behavioral G VALUE source\n"
        ".model SW_MOS SW(Vt=2.5 Ron=0.02 Roff=1Meg)\n"
        "G_IN_DRAW n_en 0 VALUE={max(0, V(vout)*1.42 / max(V(vin), 2.5))}\n.end\n",
        encoding="utf-8",
    )
    (tmp_path / "passive.cir").write_text(
        "* passive power budget only\nV1 src 0 DC 24\nRfuse src rail 0.1\nC1 rail 0 470u\n.end\n",
        encoding="utf-8",
    )
    (tmp_path / "probe_plus_model.cir").write_text(
        "* explicit switch model plus differential probe\n"
        ".model SWMOS SW(Ron=0.025 Roff=1Meg Vt=2.5)\n"
        "Bm vm 0 V = V(rail) - V(ret)\n.end\n",
        encoding="utf-8",
    )
    (tmp_path / "real.cir").write_text(
        "* world-model subckt\n.include world_models.lib\nXBRK l n lm nm BREAKER_2P_16A\n.end\n",
        encoding="utf-8",
    )
    rep = bg.audit_spice_fidelity(tmp_path)
    by_name = {d["file"]: d["fidelity"] for d in rep["decks"]}
    assert by_name["behav.cir"] == "behavioral_screening_only"
    assert by_name["behav_no_tanh.cir"] == "behavioral_screening_only"
    assert by_name["mixed_g_value.cir"] == "mixed_behavioral"
    assert by_name["passive.cir"] == "passive_power_budget"
    assert by_name["probe_plus_model.cir"] == "component_level"
    assert by_name["real.cir"] == "component_level"

    # FieldDeck Fold's committed power_path.cir uses G_IN_DRAW VALUE={...} alongside .model switches.
    ff_design = REPO / "projects/make-it-work/fielddeck-fold/design"
    if (ff_design / "electrical/power_path.cir").is_file():
        ff_rep = bg.audit_spice_fidelity(ff_design)
        assert ff_rep["decks"][0]["fidelity"] == "mixed_behavioral"
        assert ff_rep["decks"][0]["behavioral_source_count"] >= 1


def test_inspect_pcb_copper_counts_primitives(tmp_path: Path):
    pcb = tmp_path / "sample.kicad_pcb"
    pcb.write_text(
        "(kicad_pcb (footprint \"A\") (footprint \"B\") (segment (start 0 0)) (via (at 1 1)) (zone (net 0)))\n",
        encoding="utf-8",
    )
    assert bg.inspect_pcb_copper(pcb) == {"segments": 1, "vias": 1, "zones": 1, "footprints": 2}


def test_rp2040_bootability_rejects_missing_flash_crystal_and_decoupling():
    parts = {
        "U1": {"value": "RP2040_GP2040CE", "footprint": "QFN-56"},
        "R1": {"value": "27R", "footprint": "R_0603"},
    }
    nets = {
        "/GND": ["U1.57", "U1.19"],
        "/USB_DP": ["U1.47", "R1.2"],
    }
    problems: list[str] = []
    out: dict = {}
    bg._check_mcu_bootability("bad.kicad_sch", parts, nets, problems, out)
    assert out["rp2040_bootable"] is False
    joined = "\n".join(problems)
    assert "QSPI NOR flash" in joined
    assert "12 MHz crystal" in joined
    assert "capacitor" in joined
    assert "QSPI_SCLK" in joined
    assert "XIN" in joined
    assert "RUN" in joined


def test_rp2040_bootability_accepts_complete_boot_circuit():
    parts = {
        "U1": {"value": "RP2040", "footprint": "QFN-56"},
        "U2": {"value": "W25Q16JVSSIQ", "footprint": "SOIC-8"},
        "Y1": {"value": "12MHz", "footprint": "Crystal_SMD_3225"},
        "C1": {"value": "27pF"}, "C2": {"value": "27pF"},
        "C3": {"value": "100nF"}, "C4": {"value": "100nF"},
    }
    nets = {
        "/GND": ["U1.57", "U1.19", "U2.4"],
        "/QSPI_SCLK": ["U1.52", "U2.6"],
        "/QSPI_SS": ["U1.56", "U2.1"],
        "/XIN": ["U1.20", "Y1.1"],
        "/RP_RUN": ["U1.26", "R3.2"],
    }
    problems: list[str] = []
    out: dict = {}
    bg._check_mcu_bootability("good.kicad_sch", parts, nets, problems, out)
    assert out["rp2040_bootable"] is True
    assert problems == []


def test_bom_coverage_flags_missing_cm5_mezzanine_connector(tmp_path: Path):
    mj = {
        "bom": [
            {"part": "Amphenol 100-Pin Mezzanine Receptacle for CM5", "part_number": "10164227-1001A1RLF"},
            {"part": "TI BQ25895 Charger", "part_number": "BQ25895RTWR"},
        ]
    }
    # No schematic files at all -> both must fail coverage
    rep = bg.audit_bom_coverage(tmp_path, mj)
    assert rep["ok"] is False
    joined = "\n".join(rep["problems"])
    assert "CM5 mezzanine connector" in joined
    assert "BQ25895" in joined


def test_cm5_carrier_catches_floating_gpio_vref_missing_5v_pmic_short_and_mono_stereo():
    parts = {
        "J9": {"value": "CM5_J1_DF40C_100DS", "footprint": "HS_FieldDeck:Hirose_DF40C-100DS-0.4V_2x50_P0.40mm"},
        "U4": {"value": "MAX98357A_L", "footprint": "TQFN-16"},
        "U6": {"value": "MAX98357A_R", "footprint": "TQFN-16"},
    }
    nets = {
        "/V5_SYS": ["J9.77", "J9.79", "J9.81"],  # missing 83, 85, 87
        "/VDD_3V3": ["J9.84", "J9.86", "U4.4", "U6.4"],  # J9.78 floating; U4/U6 share SD_MODE
        "/USB_DM": ["J9.99"],  # PMIC_Enable shorted to USB_DM
    }
    problems: list[str] = []
    out: dict = {}
    bg._check_cm5_carrier("bad_cm5.kicad_sch", parts, nets, problems, out)
    assert out["cm5_carrier_pinout_ok"] is False
    assert out["stereo_max98357_ok"] is False
    joined = "\n".join(problems)
    assert "GPIO_VREF" in joined
    assert "83, 85, 87" in joined
    assert "PMIC_Enable" in joined
    assert "MAX98357A" in joined


def test_cm5_carrier_accepts_valid_pinout_and_distinct_stereo_sd_mode():
    parts = {
        "J9": {"value": "CM5_J1_DF40C_100DS", "footprint": "HS_FieldDeck:Hirose_DF40C-100DS-0.4V_2x50_P0.40mm"},
        "U4": {"value": "MAX98357A_L", "footprint": "TQFN-16"},
        "U6": {"value": "MAX98357A_R", "footprint": "TQFN-16"},
    }
    nets = {
        "/V5_SYS": ["J9.77", "J9.79", "J9.81", "J9.83", "J9.85", "J9.87"],
        "/VDD_3V3": ["J9.78", "J9.84", "J9.86"],
        "/SPK_L_SD": ["U4.4"],
        "/SPK_R_SD": ["U6.4"],
    }
    problems: list[str] = []
    out: dict = {}
    bg._check_cm5_carrier("good_cm5.kicad_sch", parts, nets, problems, out)
    assert out["cm5_carrier_pinout_ok"] is True
    assert out["stereo_max98357_ok"] is True
    assert problems == []


def test_a_clash_and_a_loose_part_come_with_where_and_how_far():
    from hardware_splicer import buildability_gate as gate

    parts = [{"part": "m/case/plastic", "bbox_mm": [0, 0, 0, 100, 100, 50]}, {"part": "m/lamp/lens", "bbox_mm": [40, 40, 53.5, 60, 60, 70]}, {"part": "m/pump/head", "bbox_mm": [98, 10, 10, 120, 30, 30]}]
    clash, loose = gate.fit_advice({"parts": parts, "fit": {"pairs": [{"a": "m/case/plastic", "b": "m/pump/head", "kind": "overlap", "overlap_mm3": 800.0}], "loose_parts": ["m/lamp/lens"]}})
    assert clash == ["case/plastic and pump/head share 800 mm3 around (99.0, 20.0, 20.0): move the whole pump 2.2 mm to +x, or cut an opening for it"]
    assert "the nearest thing is case/plastic, 3.5 mm away: move it by (0.0, 0.0, -3.5)" in loose[0]
