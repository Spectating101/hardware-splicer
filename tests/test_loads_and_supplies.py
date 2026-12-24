"""Designs that would burn or starve are refused, what the papers do not say is asked, and no kept design is refused for nothing."""
from __future__ import annotations

import copy
import json
from pathlib import Path

import pytest

from hardware_splicer import loads_and_supplies as ls

REPO = Path(__file__).resolve().parents[1]
FAN = {
    "bom": [
        {"part_number": "NANO-1", "item": "Arduino Nano V3 ATmega328P board, pins soldered", "draws": {"rail": "5V", "a": 0.05}},
        {"part_number": "BUCK-1", "item": "LM2596S step-down converter module, set to 5.0 V", "feeds": {"rail": "5V", "a": 2.0}},
        {"part_number": "IRLZ44N", "item": "IRLZ44N logic-level MOSFET transistor TO-220"},
        {"part_number": "SMALL-1", "item": "resistors 10k, 220 ohm and a 1N4007 diode"},
        {"part_number": "COOLER-1", "item": "laptop cooler blower fan 5 V", "draws": {"rail": "5V", "a": 0.4}},
        {"part_number": "PSU-1", "item": "Canon printer power supply 24 V, closed, never opened", "provides": "power_supply_mains", "measure": [
            {"what": "output volts", "unit": "V", "assumed": 24, "works_from": 22, "works_to": 35}, {"what": "label current", "unit": "A", "assumed": 0.5, "works_from": 0.2, "works_to": 3}]}],
    "power_budget": {"sustained_load_w": 2.25, "peak_load_w": 3.5},
    "controller": {"catalog_id": "arduino_nano", "fqbn": "arduino:avr:nano", "sketch": "firmware/fan/fan.ino"},
    "function": {"behaviour": {"signals": {"fan": {"pin": 5, "part_number": "COOLER-1", "how": "IRLZ44N switches the fan's minus"}}}}}


def look(change=None):
    mj = copy.deepcopy(FAN)
    part = {b["part_number"]: b for b in mj["bom"]}
    if change:
        change(mj, part)
    got = ls.check(mj, mj["bom"])
    return [str(f) for f in got["failures"]], [n["quote"] for n in got["not_tested"]]


def test_the_good_design_passes_with_nothing_open():
    assert look() == ([], [])


def test_a_load_straight_on_a_pin_fails_and_names_what_is_missing():
    def bare(mj, part):
        mj["bom"].remove(part["IRLZ44N"])
        mj["bom"].remove(part["SMALL-1"])
        mj["function"]["behaviour"]["signals"]["fan"]["how"] = "fan red wire on D5, black to ground"

    (bad,), asks = look(bare)
    assert all(w in bad for w in ("COOLER-1", "0.4 A", "20 mA", "40 mA", "MOSFET", "a diode across it")) and asks == []
    # a transistor that lies in the list for something else does not help a fan wired to the pin
    assert "straight on pin 5" in look(lambda mj, part: mj["function"]["behaviour"]["signals"]["fan"].update(how="fan red wire on D5, black to ground"))[0][0]


def test_where_the_design_does_not_say_it_is_asked_and_never_passed_over():
    fails, asks = look(lambda mj, part: mj["function"]["behaviour"]["signals"]["fan"].update(how="turns the fan on when it is hot"))
    assert fails == [] and asks == ["how is COOLER-1 driven?"]
    fails, asks = look(lambda mj, part: mj["function"].clear())  # no wiring at all
    assert fails == [] and asks == ["how is COOLER-1 driven?"]
    fails, asks = look(lambda mj, part: (mj["function"].clear(), part["COOLER-1"].update(driven_by="IRLZ44N")))
    assert fails == [] and asks == []


@pytest.mark.parametrize("line,how", [
    ({"part_number": "LED-5MM-RED", "item": "red LED 5 mm", "draws": {"rail": "5V", "a": 0.006}}, "the pin feeds the LED through 470 ohm"),
    ({"part_number": "TMB12A05", "item": "active buzzer 5 V", "draws": {"rail": "5V", "a": 0.02}}, "from pin 5 through 47 ohm to GND"),
    ({"part_number": "SG90", "item": "SG90 servo motor", "draws": {"rail": "5V", "a": 0.6}}, "signal wire on pin 5"),
    ({"part_number": "4-RELAY", "item": "4-channel relay module 5 V", "draws": {"rail": "5V", "a": 0.3}}, "LOW on IN1 pulls the relay in"),
    ({"part_number": "WS2812B", "item": "WS2812B LED strip, 8 pixels", "draws": {"rail": "5V", "a": 0.5}}, "data wire on pin 5"),
])
def test_what_only_takes_a_signal_may_hang_on_a_pin(line, how):
    def on(mj, part):
        mj["bom"].append(line)
        mj["function"]["behaviour"]["signals"]["other"] = {"pin": 6, "part_number": line["part_number"], "how": how}

    assert look(on) == ([], [])


def test_a_converter_is_held_to_the_highest_voltage_the_design_accepts():
    (bad,), _ = look(lambda mj, part: part["PSU-1"]["measure"][0].update(assumed=42, works_to=45))
    assert "45 V" in bad and "takes 40 V" in bad and "lm2596" in bad
    # the list's own words count too, and a converter nobody knows is asked about
    assert "takes 28 V" in look(lambda mj, part: part["BUCK-1"].update(item="step-down converter module XQ1, 4 to 28 V in, 5 V out"))[0][0]
    assert look(lambda mj, part: part["BUCK-1"].update(item="step-down converter module XQ1, 5 V out"))[1] == ["how many volts does the input of BUCK-1 stand?"]
    assert look(lambda mj, part: mj["bom"].append({"part_number": "PSU-2", "item": "12 V plug-in adapter"}))[1][0] == "what feeds BUCK-1?"


def test_a_module_on_a_rail_above_its_limit():
    radio = {"part_number": "NRF24L01+", "item": "2.4 GHz radio nRF24L01+", "draws": {"rail": "5V", "a": 0.012}}
    assert "takes 3.6 V" in look(lambda mj, part: mj["bom"].append(radio))[0][0]
    board = {"part_number": "GY-BME280", "item": "BME280 sensor module", "draws": {"rail": "5V", "a": 0.001}}
    assert look(lambda mj, part: mj["bom"].append(board)) == ([], ["does the board of GY-BME280 stand 5 V?"])


def test_a_supply_weaker_than_the_design_fails_and_a_weak_limit_is_asked_about():
    (bad,), _ = look(lambda mj, part: part["PSU-1"]["measure"][1].update(assumed=0.05, works_from=0.03, works_to=0.06))
    assert "1.2 W" in bad and "2.25 W" in bad
    assert look(lambda mj, part: part["PSU-1"]["measure"][0].update(works_from=8)) == ([], ["would PSU-1 still do at the lowest figures you accept?"])
    assert look(lambda mj, part: mj["power_budget"].update(peak_load_w=28)) == ([], ["does the supply stand the peak of 28 W?"])
    assert look(lambda mj, part: part["PSU-1"]["measure"].pop())[1] == ["how much power does PSU-1 give?"]
    # a mains heater does not run through the 5 V supply, so the machine's watts say nothing about it
    heater = lambda mj, part: (mj["power_budget"].update(sustained_load_w=200, peak_load_w=250), mj["bom"].append({"part_number": "SSR-25", "item": "solid state relay 25 A for a 110 V heater"}))  # noqa: E731
    assert look(heater) == ([], ["does the supply carry its share of the 250 W?"])


def test_a_converter_gives_no_more_than_it_takes():
    (bad,), _ = look(lambda mj, part: (part["BUCK-1"].update(draws={"rail": "24V", "a": 0.05}), part["PSU-1"].update(feeds={"rail": "24V", "a": 0.5})))
    assert "BUCK-1" in bad and "1.2 W" in bad and "2.2 W" in bad


@pytest.mark.parametrize("item,out", [
    ("bare board taken out of the Canon printer power supply", True), ("phone charger, opened, its circuit board used inside the box", True), ("12 V wall adapter without its case", True),
    ("Canon printer power supply 24 V, closed", False), ("printer power supply, whole and never opened", False), ("12 V plug-in adapter of a scrapped router", False),
    ("TP4056 lithium charger board", False), ("LM2596 step-down converter board, bare", False), ("power bank, its board without the case", False)])
def test_a_mains_supply_stays_in_its_case(item, out):
    found = ls.cases([{"part_number": "X-1", "item": item}])
    assert bool(found) is out
    assert not out or "can kill" in found[0] and "shut" in found[0].passes


def test_no_design_kept_in_the_repository_is_refused():
    papers = [*REPO.glob("projects/**/design/machine.json"), *REPO.glob("docs/status/generated/**/machine.json")]
    assert len(papers) > 50
    for p in papers:
        mj = json.loads(p.read_text(encoding="utf-8"))
        assert ls.check(mj, mj.get("bom") or mj.get("bom_lines"))["failures"] == [], p


ADAPTER = {"item": "12 V 3 A desktop power adapter (the client's own)", "part_number": "own-2", "qty": 1, "origin": "salvaged"}


def test_energy_written_in_without_a_battery_does_not_count():
    """A box fed from an adapter passed the runtime test on 24 Dec 2026 with 124 Wh "that the adapter delivers in a day"."""
    mj = {"power_budget": {"usable_energy_wh": 124.0, "sustained_load_w": 15.5, "efficiency": 1.0}}
    assert "nothing in the parts list stores energy" in ls.stored(mj, [ADAPTER])[0]
    assert "nothing in the parts list stores energy" in ls.stored(mj, [ADAPTER, {"item": "18650 battery holder, two cells", "part_number": "BH-2"}])[0]
    cell = {"item": "18650 Li-ion cell, 3.7 V 3000 mAh", "part_number": "INR18650-30Q", "qty": 2}
    assert "22.2 Wh" in ls.stored(mj, [cell])[0]
    assert not ls.stored({"power_budget": {"usable_energy_wh": 20.0}}, [cell])
    assert "does not say how much" in ls.stored({"power_budget": {"usable_energy_wh": 20.0}}, [{"item": "Battery pack of an old robot", "part_number": "own-1"}])[0]


def test_an_adapter_is_asked_for_its_watts_and_the_start_up_peak():
    budget = {"sustained_load_w": 15.5, "peak_load_w": 16.5, "basis": "11.7 W out of the converter at 85 %, relay and lights 0.6 W"}
    assert ls.from_adapter({"power_budget": budget}, [ADAPTER]) == []
    assert "peak_load_w missing" in ls.from_adapter({"power_budget": {k: v for k, v in budget.items() if k != "peak_load_w"}}, [ADAPTER])[0]
    assert "at its peak" in ls.from_adapter({"power_budget": {**budget, "peak_load_w": 60.0}}, [ADAPTER])[0]
    assert "does not say how" in ls.from_adapter({"power_budget": {**budget, "basis": ""}}, [ADAPTER])[0]
    assert "no line of the list is one" in ls.from_adapter({"power_budget": budget}, [{"item": "Glass fuse 2 A", "part_number": "F2A"}])[0]
