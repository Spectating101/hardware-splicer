"""Request reading against ten requests and answer keys written by Gemini Neon on 19 Dec 2026.

On first read the patterns got 62 of 70 fields and the second reader 69 of 70 (see the archive's README). These
tests hold the forms fixed since; they do not measure reading of unseen requests."""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from hardware_splicer import prompt_to_job as ptj

ARCHIVE = Path(__file__).resolve().parents[1] / "docs/status/generated/request-reading-batch2-20261219"
BATCH = json.loads((ARCHIVE / "requests.json").read_text(encoding="utf-8"))
IDS = [b["id"] for b in BATCH]


def _expected(key: dict) -> dict:
    """The key in HS's field names; None where the client stated nothing."""
    b, v = key["budget"], key["supply_volts"]
    amps = key["wall_limit_amps"]
    return {
        # A key names one currency; a request that gives the budget in two is read in both, so only the key's is held.
        **({"budget_ntd" if b["currency"] == "NTD" else "budget_usd": b["amount"]} if b
           else {"budget_ntd": None, "budget_usd": None}),
        "max_dims_mm": sorted(key["max_size_mm"], reverse=True) if isinstance(key["max_size_mm"], list) else None,
        "max_mass_g": key["max_mass_g"] if isinstance(key["max_mass_g"], (int, float)) else None,
        "ambient_c": key["ambient_max_c"],
        "min_runtime_h": key["runtime_hours_without_charging"],
        "max_load_w": key["max_power_w"] or (amps * v if amps and v else None),
    }


def _check(got: dict, want: dict) -> None:
    for field, value in want.items():
        if value is None:
            assert got.get(field) is None, f"{field}: the client stated none, read {got.get(field)}"
        else:
            assert got.get(field) == pytest.approx(value, rel=0.005, abs=0.5), field


@pytest.mark.parametrize("item", BATCH, ids=IDS)
def test_patterns_read_what_the_client_stated(item) -> None:
    c = ptj.scope_prompt(item["request"])["constraints"]
    stated = {k: v["value"] for k, v in c.items() if str(v.get("source", "")).startswith("prompt")}
    _check(stated, _expected(item["key"]))
    volts, mains = item["key"]["supply_volts"], item["key"]["power_source"] == "mains"
    assert (c["mains_v"] if mains else c["rail_v"])["value"] == volts
