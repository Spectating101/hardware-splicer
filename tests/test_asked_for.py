"""Is the thing asked for an object, a board or a program? And what is only the person's tools and belongings?

Over the 42 recorded client requests (all objects) the word list missed four: a wall dispenser, a colony counter, a shaker lid and a bending jig."""
from __future__ import annotations

import glob
import json
from pathlib import Path

import pytest

from hardware_splicer import asked_for, form_check, prompt_to_job as ptj

KEYBOARD = ("Make me a split keyboard out of two old USB mechanical keyboards. Keep the left half of one and the right half of the other, and use their own switches, keycaps, diodes and circuit boards.\n\n"
            "The halves should be slim and look finished, with the cut edges covered. I have no 3D printer, only phone repair tools: soldering iron, multimeter, hot air and hand tools.\n\n"
            "I already have: Old USB mechanical keyboard (60 to 68 keys, stiff circuit board, most keys work).\n\nMy budget is NT$1,000.")


@pytest.mark.parametrize("text, kind", [
    ("Design a 2-layer RP2040 carrier board with USB-C and a surface mount regulator.", "board"), ("I need a PCB that converts 12 V to 5 V with a step-down converter.", "board"),
    ("RP2040 board with an SD card socket, 50 x 40 mm.", "board"), ("Just the board, no enclosure needed: a 4-channel relay driver for my greenhouse.", "board"), ("Please route this KiCad board in 4 layers.", "board"),
    ("Write firmware for my existing clock so it blinks at noon.", "program"), ("Write a PLC program for two alternating pumps on a Delta DVP.", "program"),
    ("Make me a lamp with a driver board that dims.", None), ("An ESP32 board in a printed case that logs temperature.", None), ("Make a robot arm, and write the firmware for it.", None),
    ("CM5 carrier with two displays and a battery charger.", "board"), ("Make me a hat with lights for cycling at night.", None), ("I need a carrier for my dog that keeps it warm.", None),
    ("Build a code lock for my shed.", None), ("I want a PCB holder for soldering.", None), ("I need a library shelf that lights up.", None), ("Build a shield for my drone's camera.", None),
    ("I want a cutting board that weighs food.", None), ("A night light that runs a simple program.", None), ("Open and close my bedroom curtain.", None), (KEYBOARD, None)])
def test_only_a_board_or_a_program_is_no_object(text, kind):
    assert asked_for.only(text) == kind
    assert ("mcad_enclosure" in ptj.scope_prompt(text)["domains"]) is (kind is None)


def test_every_recorded_client_request_is_for_an_object():
    root = Path(__file__).resolve().parents[1] / "docs/status/generated"
    asked = [r for f in sorted(glob.glob(str(root / "request-reading-batch*/requests.json"))) for r in json.loads(Path(f).read_text(encoding="utf-8"))]
    assert len(asked) == 42 and [r["id"] for r in asked if "mcad_enclosure" not in ptj.scope_prompt(r["request"])["domains"]] == []


def test_the_keyboard_is_a_keyboard_and_its_owners_tools_are_nobodys_needs():
    scope = ptj.scope_prompt(KEYBOARD)
    assert scope["domains"] == ["ecad_pcb", "mcad_enclosure"] and scope["salvage_needs"] == [] and scope["salvage_donors"] == []
    assert form_check.spec_for(KEYBOARD, scope["domains"]) == {"kinds": ["keyboard"]}, "a multimeter among the tools does not make it a multimeter"
    assert all(scope["constraints"][k]["source"].startswith("none") for k in ("max_dims_mm", "max_mass_g")), "no limit the client never set"


def test_a_broken_printer_is_a_donor_and_a_working_one_a_tool():
    assert "3D printer" in asked_for.wanted("I have a dead 3D printer with good steppers.")
    assert "printer" not in asked_for.wanted("I can print it on my 3D printer.")
    assert "printer" in asked_for.wanted("Convert my Ender 3D printer into a plotter.") and "label printer" in asked_for.wanted("A box with a label printer inside.")
    needs = lambda t: ptj.scope_prompt(t)["salvage_needs"]  # noqa: E731
    assert "high_current_dc_24v" in needs("A 24 V winder.") and "high_current_dc_24v" not in needs("A lamp run by a small solar panel.")
