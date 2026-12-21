"""The model request reader keeps only what the request says, converts units itself, and never settles alone."""
from __future__ import annotations

import json

from hardware_splicer import prompt_to_job as ptj, request_reader as rr

REQUEST = ("At my family tea shop we want a small drum that tumbles leaves in warm air between 40 and 45 C, never "
           "passing 60 C. It runs off our 110 V wall outlet on a 20 amp shop circuit, and the shed gets up to 38 C in "
           "summer. Needs to fit inside 24 inches by 18 inches by 20 inches, under 12 pounds. Spend no more than "
           "NT$14000. I kept a dead hair dryer with a good heater coil. If the drum stops turning, cut the heater "
           "immediately and sound a buzzer.")
FACTS = [
    {"kind": "budget", "quote": "Spend no more than NT$14000", "what": "budget", "value": 14000, "unit": "NT$"},
    {"kind": "power_source", "quote": "110 V wall outlet", "what": "wall power", "value": "mains"},
    {"kind": "supply_voltage", "quote": "110 V wall outlet", "what": "wall voltage", "value": 110, "unit": "V"},
    {"kind": "wall_limit", "quote": "20 amp shop circuit", "what": "circuit", "value": 20, "unit": "A"},
    {"kind": "size", "quote": "24 inches by 18 inches by 20 inches", "what": "size", "value": [24, 18, 20], "unit": "inches"},
    {"kind": "mass", "quote": "under 12 pounds", "what": "weight", "value": 12, "unit": "pounds"},
    {"kind": "ambient", "quote": "the shed gets up to 38 C in summer", "what": "shed heat", "value": 38, "unit": "C"},
    {"kind": "setpoint", "quote": "between 40 and 45 C", "what": "air low", "value": 40, "unit": "C", "role": "range_low"},
    {"kind": "owned_device", "quote": "a dead hair dryer with a good heater coil", "what": "hair dryer", "value": None},
    {"kind": "fault", "quote": "If the drum stops turning, cut the heater immediately and sound a buzzer", "what": "stall",
     "value": None},
]


def _ask(facts):
    return lambda prompt: {"text": "Here you go:\n" + json.dumps({"facts": facts})}


def test_reads_converts_and_agrees_with_the_pattern_reader():
    reading = rr.read(REQUEST, ask=_ask(FACTS))
    assert reading["ran"] and not reading["dropped"] and not reading["unreadable"]
    c = {k: v["value"] for k, v in reading["constraints"].items()}
    assert c["max_dims_mm"] == [609.6, 508.0, 457.2] and c["max_mass_g"] == 5443.2
    assert c["wall_limit_w"] == 2200.0 and c["ambient_c"] == 38 and c["budget_ntd"] == 14000
    rec = rr.reconcile(ptj.scope_prompt(REQUEST), reading)
    assert rec["open"] == []
    assert set(rec["settled"]) == {"budget_ntd", "max_dims_mm", "max_mass_g", "ambient_c", "mains_v", "max_load_w"}
    assert [f["quote"] for f in rec["beyond_patterns"]["owned_device"]] == ["a dead hair dryer with a good heater coil"]
    assert len(rec["beyond_patterns"]["fault"]) == 1


def test_drops_what_the_request_does_not_say():
    invented = [
        {"kind": "mass", "quote": "under 5 kg", "what": "weight", "value": 5, "unit": "kg"},                   # no such words
        {"kind": "size", "quote": "24 inches by 18 inches by 20 inches", "what": "size", "value": [610, 457, 508],
         "unit": "mm"},                                                                                        # converted
        {"kind": "ambient", "quote": "the shed gets up to 38 C in summer", "what": "heat", "value": 45, "unit": "C"},
        {"kind": "power_source", "quote": "110 V wall outlet", "what": "power", "value": "nuclear"},
        {"kind": "warranty", "quote": "Spend no more than NT$14000", "what": "x", "value": 1},
        {"kind": "schedule", "quote": "the shed gets up to 38 C in summer", "what": "times", "value": ["06:00"]},
    ]
    reading = rr.read(REQUEST, ask=_ask(invented))
    assert reading["facts"] == [] and len(reading["dropped"]) == 6 and reading["constraints"] == {}


def test_a_disagreement_stays_open_and_a_default_is_not_a_statement():
    facts = [dict(f) for f in FACTS]
    facts[6] = {"kind": "ambient", "quote": "never passing 60 C", "what": "heat", "value": 60, "unit": "C"}
    rec = rr.reconcile(ptj.scope_prompt(REQUEST), rr.read(REQUEST, ask=_ask(facts)))
    (row,) = [r for r in rec["open"] if r["field"] == "ambient_c"]
    assert row["status"] == "differ" and row["pattern"] == 38.0 and row["model"] == 60 and row["quote"] == "never passing 60 C"
    # the pattern reader's pocket-size default is HS's own figure: against it the model's size is "model_only"
    short = "I need a handheld tester in a case, about 20 cm by 10 cm by 5 cm, budget NT$3000."
    reading = rr.read(short, ask=_ask([{"kind": "size", "quote": "20 cm by 10 cm by 5 cm", "what": "size",
                                        "value": [20, 10, 5], "unit": "cm"}]))
    rec = rr.reconcile({"constraints": {"max_dims_mm": {"value": [165.0, 95.0, 35.0], "source": "default"}}}, reading)
    assert rec["open"][0]["status"] == "model_only" and rec["open"][0]["model"] == [200.0, 100.0, 50.0]


def test_two_values_for_one_field_are_not_picked_between_and_no_reply_is_not_no_facts():
    twice = [{"kind": "mass", "quote": "under 12 pounds", "what": "w", "value": 12, "unit": "pounds"},
             {"kind": "mass", "quote": "24 inches by 18 inches by 20 inches", "what": "w", "value": 24, "unit": "kg"}]
    reading = rr.read(REQUEST, ask=_ask(twice))
    assert "max_mass_g" not in reading["constraints"] and reading["unreadable"][0]["field"] == "max_mass_g"

    def down(prompt):
        raise RuntimeError("lane busy")
    for ask in (down, lambda p: "sorry, I cannot"):
        reading = rr.read(REQUEST, ask=ask)
        assert reading["ran"] is False and reading["why"]
        assert rr.reconcile(ptj.scope_prompt(REQUEST), reading) == {"ran": False, "why": reading["why"], "settled": [],
                                                                    "open": [], "fields": []}


def test_a_budget_in_dollars_never_reaches_the_model_as_a_formula():
    seen = []

    def ask(prompt):
        seen.append(prompt)
        return ('{"facts": [{"kind": "budget", "quote": "My budget is NT＄2,500", "what": "budget", "value": 2500, '
                '"unit": "NT＄", "role": null}]}')

    out = rr.read("Make me a lamp. My budget is NT$2,500.", ask=ask)
    assert "$" not in seen[0] and "NT＄2,500" in seen[0]
    assert out["ran"] and out["facts"][0]["quote"] == "My budget is NT$2,500"
    assert out["constraints"]["budget_ntd"]["value"] == 2500
