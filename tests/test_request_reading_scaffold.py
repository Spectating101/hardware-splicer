"""A job scaffolded with a second reader carries that reading in its brief, and nothing else changes."""
import json
from pathlib import Path

from hardware_splicer import prompt_to_job as ptj

ARCHIVE = Path(__file__).resolve().parents[1] / "docs/status/generated/request-reading-batch1-20261218"
REQUESTS = {r["id"]: r["request"] for r in json.loads((ARCHIVE / "requests.json").read_text(encoding="utf-8"))}
RECORDED = json.loads((ARCHIVE / "second_reader_sonnet.json").read_text(encoding="utf-8"))


GAP = ("We need a label dryer for the stall, budget NT$6,000, on the 110 V wall socket. It has to slide into a gap "
       "30 cm wide; nothing taller than 20 cm or deeper than 25 cm. Keep it under 3 kg.")


def _reader(facts):
    from hardware_splicer import request_reader

    return lambda text: request_reader.read(text, ask=lambda prompt: {"text": json.dumps({"facts": facts})})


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


STRETCH = ("A sticker cutter for the stall on the 110 V wall socket. Budget NT$8,000, though I could stretch to "
           "NT$9,500 for a quiet one. Keep it under 4 kg.")


def test_a_reading_that_disagrees_with_the_patterns_changes_no_limit(tmp_path) -> None:
    plain = ptj.scaffold_job(STRETCH, tmp_path / "plain", name="sticker-cutter", verify_mutants=False)
    assert plain["constraints"]["budget_ntd"]["value"] == 8000.0
    # Quoted from the request, so HS keeps the fact, and it still decides nothing.
    read = ptj.scaffold_job(STRETCH, tmp_path / "read", name="sticker-cutter", verify_mutants=False, reader=_reader(
        [{"kind": "budget", "quote": "I could stretch to NT$9,500", "what": "budget", "value": 9500, "unit": "NT$",
          "role": None}]))
    assert read["constraints"] == plain["constraints"] and read["request_reading"]["adopted"] == []
    assert (tmp_path / "read/acceptance.py").read_text() == (tmp_path / "plain/acceptance.py").read_text()
    assert (tmp_path / "read/job_spec.json").read_text() == (tmp_path / "plain/job_spec.json").read_text()
    assert "budget_ntd" in read["request_reading"]["open"], "a reading that disagrees is listed as open, not adopted"
    section = (tmp_path / "read/brief.md").read_text(encoding="utf-8").split("## What a second reader found", 1)[1]
    assert "Open: the two readers do not agree" in section and "8000.0" in section and "9500.0" in section
    assert (tmp_path / "read/brief.md").read_text(encoding="utf-8").startswith(
        (tmp_path / "plain/brief.md").read_text(encoding="utf-8"))


def test_limits_a_reader_claims_without_facts_behind_them_are_ignored(tmp_path) -> None:
    """The scaffold converts the facts itself; it does not take a reading's own list of limits."""
    job = "tea-leaf-moisture-tumbler"
    plain = ptj.scaffold_job(REQUESTS[job], tmp_path / "plain", name=job, verify_mutants=False)
    honest = ptj.scaffold_job(REQUESTS[job], tmp_path / "honest", name=job, verify_mutants=False,
                              reader=lambda text: RECORDED[job]["reading"])
    claimed = {**RECORDED[job]["reading"], "constraints": {
        "max_load_w": {"value": 5000.0, "quote": "anything"}, "budget_usd": {"value": 9999.0, "quote": "anything"}}}
    res = ptj.scaffold_job(REQUESTS[job], tmp_path / "read", name=job, verify_mutants=False, reader=lambda text: claimed)
    assert res["constraints"] == honest["constraints"] and res["request_reading"] == honest["request_reading"]
    foreign = {**RECORDED["temple-incense-sorter"]["reading"]}  # another request's reading: none of its words are here
    res = ptj.scaffold_job(REQUESTS[job], tmp_path / "foreign", name=job, verify_mutants=False, reader=lambda text: foreign)
    saved = json.loads((tmp_path / "foreign/request_reading.json").read_text(encoding="utf-8"))
    assert res["constraints"] == plain["constraints"] and saved["reading"]["facts"] == []


def test_a_reader_that_did_not_run_is_recorded_and_leaves_the_brief_alone(tmp_path) -> None:
    job = "orchid-mist-cart-sprayer"
    plain = ptj.scaffold_job(REQUESTS[job], tmp_path / "plain", name=job, verify_mutants=False)
    down = {"ran": False, "why": "no reply from the model", "facts": [], "dropped": [], "constraints": {}, "unreadable": []}
    res = _scaffold(tmp_path, job, lambda text: down)
    assert res["request_reading"] == {"ran": False, "why": "no reply from the model", "settled": [], "adopted": [],
                                      "open": [], "beyond_patterns": {}}
    assert (tmp_path / job / "brief.md").read_text() == (tmp_path / "plain/brief.md").read_text()
    assert plain["request_reading"] is None and "request_reading.json" not in plain["files"]


def test_the_tool_scaffolds_without_a_model_unless_asked(tmp_path, monkeypatch) -> None:
    from hardware_splicer import engineering_toolbelt as tb
    from hardware_splicer import behaviour_reader, request_reader

    job = "workshop-screw-tray-indexer"
    calls = []

    def read(text, **kwargs):
        calls.append(kwargs)
        return RECORDED[job]["reading"]

    monkeypatch.setattr(request_reader, "read", read)
    monkeypatch.setattr(behaviour_reader, "read", lambda text, **kwargs: {"ran": False, "why": "not in this test"})  # it asked a real model, minutes in line
    args = {"prompt": REQUESTS[job], "name": job, "verify_mutants": False}
    off = tb.call("hs_prompt_to_job", {**args, "out_dir": str(tmp_path / "off")})
    assert not calls and "second reader" not in off["summary"]
    on = tb.call("hs_prompt_to_job", {**args, "out_dir": str(tmp_path / "on"), "second_reader": True, "reader_model": "helium"})
    assert calls == [{"model": "helium", "account": ""}] and "second reader:" in on["summary"]


def test_a_limit_only_the_second_reader_found_is_enforced_with_its_quote(tmp_path) -> None:
    quote = "It has to slide into a gap 30 cm wide; nothing taller than 20 cm or deeper than 25 cm."
    plain = ptj.scaffold_job(GAP, tmp_path / "plain", name="label-dryer", verify_mutants=False)
    assert not str(plain["constraints"].get("max_dims_mm", {}).get("source", "none")).startswith("prompt")
    res = ptj.scaffold_job(GAP, tmp_path / "read", name="label-dryer", verify_mutants=False, reader=_reader(
        [{"kind": "size", "quote": quote, "what": "outer size", "value": [30, 20, 25], "unit": "cm", "role": None}]))
    size = res["constraints"]["max_dims_mm"]
    assert size["value"] == [300.0, 250.0, 200.0] and size["quote"] == quote
    assert size["source"].startswith("second reader") and res["request_reading"]["adopted"] == ["max_dims_mm"]
    spec = json.loads((tmp_path / "read/job_spec.json").read_text(encoding="utf-8"))
    assert spec["constraints"]["max_dims_mm"]["value"] == [300.0, 250.0, 200.0]
    assert "300.0, 250.0, 200.0" in (tmp_path / "read/acceptance.py").read_text(encoding="utf-8")
    brief = (tmp_path / "read/brief.md").read_text(encoding="utf-8")
    assert "Limits the patterns did not read" in brief and quote in brief
    others = {k: v for k, v in res["constraints"].items() if k != "max_dims_mm"}
    assert others == {k: v for k, v in plain["constraints"].items() if k != "max_dims_mm"}


def test_a_figure_that_is_not_in_the_request_is_never_adopted(tmp_path) -> None:
    plain = ptj.scaffold_job(GAP, tmp_path / "plain", name="label-dryer", verify_mutants=False)
    res = ptj.scaffold_job(GAP, tmp_path / "read", name="label-dryer", verify_mutants=False, reader=_reader(
        [{"kind": "size", "quote": "It has to slide into a gap 30 cm wide", "what": "outer size", "value": [30, 40, 50],
          "unit": "cm", "role": None},
         {"kind": "power_limit", "quote": "keep it below 200 W", "what": "power cap", "value": 200, "unit": "W", "role": None}]))
    assert res["constraints"] == plain["constraints"] and res["request_reading"]["adopted"] == []


def test_the_second_reader_never_sets_the_supply_rail(tmp_path) -> None:
    text = "A fan timer for the van, about US$40. It runs off the vehicle line, twelve volts nominal, labelled 12V0 on the fuse box."
    plain = ptj.scaffold_job(text, tmp_path / "plain", name="fan-timer", verify_mutants=False)
    res = ptj.scaffold_job(text, tmp_path / "read", name="fan-timer", verify_mutants=False, reader=_reader(
        [{"kind": "supply_voltage", "quote": "labelled 12V0 on the fuse box", "what": "line", "value": 12, "unit": "V", "role": None}]))
    assert res["constraints"] == plain["constraints"] and res["request_reading"]["adopted"] == []


POCKET = ("I need a handheld enclosure for our cable tester, around NT$900. It has to slide into a gap {w} cm wide; "
          "nothing taller than {h} cm or deeper than {d} cm.")


def _pocket(tmp_path, name, w, h, d):
    text = POCKET.format(w=w, h=h, d=d)
    quote = text.split("NT$900. ", 1)[1]
    plain = ptj.scaffold_job(text, tmp_path / f"{name}-plain", name=name, verify_mutants=False)
    assert plain["constraints"]["max_dims_mm"] == {"value": [165.0, 95.0, 35.0], "source": "default"}
    res = ptj.scaffold_job(text, tmp_path / name, name=name, verify_mutants=False, reader=_reader(
        [{"kind": "size", "quote": quote, "what": "outer size", "value": [w, h, d], "unit": "cm", "role": None}]))
    return plain, res, (tmp_path / name / "brief.md").read_text(encoding="utf-8")


def test_a_figure_looser_than_hs_default_leaves_the_default_enforced(tmp_path) -> None:
    plain, res, brief = _pocket(tmp_path, "big", 30, 20, 25)
    assert res["constraints"] == plain["constraints"] and res["request_reading"]["adopted"] == []
    assert "max_dims_mm" in res["request_reading"]["open"]
    assert "HS's default [165.0, 95.0, 35.0] is tighter and stays enforced" in brief


def test_a_figure_tighter_than_hs_default_replaces_it(tmp_path) -> None:
    plain, res, brief = _pocket(tmp_path, "small", 12, 3, 8)
    size = res["constraints"]["max_dims_mm"]
    assert size["value"] == [120.0, 80.0, 30.0] and size["replaces"] == plain["constraints"]["max_dims_mm"]
    assert res["request_reading"]["adopted"] == ["max_dims_mm"]


def test_tightening_is_judged_in_each_limits_own_direction() -> None:
    assert ptj._tightens("budget_ntd", 900.0, None) and ptj._tightens("max_mass_g", 400.0, 500.0)
    assert not ptj._tightens("max_mass_g", 2000.0, 500.0) and not ptj._tightens("max_load_w", 80.0, 60.0)
    assert ptj._tightens("min_runtime_h", 6.0, 2.0) and not ptj._tightens("min_runtime_h", 0.5, 2.0)
    assert ptj._tightens("ambient_c", 45.0, 25.0) and not ptj._tightens("ambient_c", 18.0, 25.0)
    assert not ptj._tightens("max_dims_mm", [160.0, 100.0, 30.0], [165.0, 95.0, 35.0])
