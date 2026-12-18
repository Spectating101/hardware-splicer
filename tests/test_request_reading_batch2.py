"""Request reading against ten requests and answer keys written by Gemini Neon on 19 Dec 2026.

On first read the patterns got 62 of 70 fields and the second reader 69 of 70 (see the archive's README). These
tests hold the forms fixed since; they do not measure reading of unseen requests."""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from hardware_splicer import prompt_to_job as ptj
from hardware_splicer import request_reader

ARCHIVE = Path(__file__).resolve().parents[1] / "docs/status/generated/request-reading-batch2-20261219"
BATCH = json.loads((ARCHIVE / "requests.json").read_text(encoding="utf-8"))
RECORDED = json.loads((ARCHIVE / "second_reader_sonnet.json").read_text(encoding="utf-8"))
FIRST_MISSES = json.loads((ARCHIVE / "pattern_reader_first_read_misses.json").read_text(encoding="utf-8"))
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


@pytest.mark.parametrize("item", BATCH, ids=IDS)
def test_hs_converts_the_recorded_second_reading_to_the_key(item) -> None:
    constraints, _ = request_reader.normalise(RECORDED[item["id"]]["reading"]["facts"])
    got = {k: v["value"] for k, v in constraints.items()}
    limits = [got[k] for k in ("max_load_w", "wall_limit_w") if k in got]
    _check({**got, "max_load_w": min(limits) if limits else None}, _expected(item["key"]))
    assert got["supply_v"] == item["key"]["supply_volts"]


def test_the_second_reader_left_every_first_read_miss_open() -> None:
    """The recorded reconciliation is against the patterns as they were on first read."""
    field = {"size": "max_dims_mm", "power limit": "max_load_w", "budget": ("budget_usd", "budget_ntd")}
    missed = 0
    for job, misses in FIRST_MISSES.items():
        open_fields = {r["field"] for r in RECORDED[job]["reconciled"]["open"]}
        for miss in misses:
            want = field[miss.split(":", 1)[0]]
            assert open_fields & set([want] if isinstance(want, str) else want), f"{job}: {miss} was not flagged"
            missed += 1
    assert missed == 8


@pytest.mark.parametrize("item", BATCH, ids=IDS)
def test_a_job_scaffolded_with_the_recorded_reading_leaves_no_limit_open(item, tmp_path) -> None:
    def reader(text: str) -> dict:
        reading = RECORDED[item["id"]]["reading"]
        constraints, unreadable = request_reader.normalise(reading["facts"])  # HS's conversion as it is now
        return {**reading, "constraints": constraints, "unreadable": unreadable}

    res = ptj.scaffold_job(item["request"], tmp_path / item["id"], name=item["id"], verify_mutants=False, reader=reader)
    second = res["request_reading"]
    assert second["ran"] and second["adopted"] == [], "the patterns now read every limit, so nothing is taken on trust"
    assert not set(second["open"]) & set(ptj._ADOPTABLE), second["open"]
