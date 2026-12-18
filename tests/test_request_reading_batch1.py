"""HS's request reader against ten requests and answer keys written by Gemini Neon (18 Dec 2026, unseen by HS)."""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from hardware_splicer import prompt_to_job as ptj

BATCH = json.loads((Path(__file__).resolve().parents[1]
                    / "docs/status/generated/request-reading-batch1-20261218/requests.json").read_text(encoding="utf-8"))


@pytest.mark.parametrize("item", BATCH, ids=[b["id"] for b in BATCH])
def test_reader_matches_the_authors_key(item):
    key, c = item["key"], ptj.scope_prompt(item["request"])["constraints"]
    got = {k: v["value"] for k, v in c.items()}
    budget = "budget_usd" if key["budget"]["currency"] == "USD" else "budget_ntd"
    assert got[budget] == key["budget"]["amount"]
    if key["max_size_mm"] is not None:
        assert got["max_dims_mm"] == pytest.approx(sorted(key["max_size_mm"], reverse=True), abs=0.1)
    elif "max_dims_mm" in got:
        assert c["max_dims_mm"]["source"].startswith("none"), "a size the client never gave is not a limit"
    if key["max_mass_g"] is not None:
        assert got["max_mass_g"] == pytest.approx(key["max_mass_g"], abs=0.1)
    elif "max_mass_g" in got:
        assert c["max_mass_g"]["source"].startswith(("none", "default"))
    if key["ambient_max_c"] is not None:
        assert got["ambient_c"] == key["ambient_max_c"]
    elif "ambient_c" in got:
        assert c["ambient_c"]["source"] == "default", f"{got['ambient_c']} C is a setpoint, not the room"
    if key["runtime_hours_without_charging"] is not None:
        assert got["min_runtime_h"] == key["runtime_hours_without_charging"]
    if key["power_source"] == "mains":
        assert got["mains_v"] == key["supply_volts"]
        assert got["max_load_w"] == key["wall_limit_amps"] * key["supply_volts"]
    elif key["supply_volts"] is not None:
        assert got["rail_v"] == key["supply_volts"]
    if key["max_power_w"] is not None:
        assert got["max_load_w"] == key["max_power_w"]
