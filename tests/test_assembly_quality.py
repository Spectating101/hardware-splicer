"""Does the check of a 3D model tell a machine from blocks? The judging needs no CAD; two tests draw real solids."""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from hardware_splicer import assembly_quality as aq
from hardware_splicer import engineering_toolbelt as tb


def body(name, plain=None, coloured=True):
    return {"body": f"machine/{name}", "solid": True, "plain": plain, "coloured": coloured, "faces": 6 if plain else 40, "size_mm": [10, 10, 10]}


def line(item, number="", **more):
    return {"item": item, "part_number": number, "qty": 1, "origin": "new", "maker": "x", **more}


def judge(bodies, bom, request="", declared=None, **kw):
    return aq.judge([{"file": "assembly.step", "bodies": bodies}], bom, declared or {}, request, **kw)


BOM = [line("12 V submersible pump", "JT-160A"), line("Arduino Uno R3 board", "A000066"), line("22 AWG hookup wire"), line("M3x8 screws"), line("10k resistor, 0805")]
GOOD = [body("pump/cover"), body("pump/motor"), body("arduino_uno/board"), body("reservoir/tub_clear"), body("bracket/plastic")]


def test_a_model_that_shows_everything_passes_and_says_what_it_did_not_ask_for():
    got = judge(GOOD, BOM, "keep my reservoir topped up")
    assert got["ok"], got["failures"]
    assert [q["part"] for q in got["not_asked"]] == ["22 AWG hookup wire", "M3x8 screws", "10k resistor, 0805"]
    assert "does not judge beauty" in got["claim_boundary"]


def test_a_missing_part_is_named_and_a_missing_mover_is_said_to_move():
    got = judge([b for b in GOOD if "pump" not in b["body"]], BOM, "keep my reservoir topped up")
    assert got["failures"] == ["12 V submersible pump: it is in the parts list and moves the machine, but nothing in the model shows it"]
    got = judge([b for b in GOOD if "arduino" not in b["body"]], BOM, "keep my reservoir topped up")
    assert got["failures"] == ["Arduino Uno R3 board: it is in the parts list, but nothing in the model shows it"]


def test_a_block_in_place_of_a_bought_part_fails_unless_there_is_a_reason():
    blocks = [body("pump", "box"), *GOOD[2:]]
    assert "only a plain box" in judge(blocks, BOM, "reservoir")["failures"][0]
    assert judge(blocks, BOM, "reservoir", {"plain": {"JT-160A": "it is potted in a cast block"}})["ok"]
    assert not judge(blocks, BOM, "reservoir", {"plain": {"JT-160A": " "}})["ok"], "an empty reason is no reason"
    rod = judge([body("rod", "cylinder"), body("curtain")], [line("8 mm smooth rod")], "curtain")
    assert rod["ok"] and "as rod is" in rod["notes"][0]
    assert not judge([body("rod", "box"), body("curtain")], [line("8 mm smooth rod")], "curtain")["ok"], "a rod is not a box"


def test_what_the_machine_acts_on_must_be_there():
    bare = [b for b in GOOD if "reservoir" not in b["body"]]
    assert "nothing in the model shows what the machine acts on" in judge(bare, BOM, "keep my reservoir topped up")["failures"][0]
    assert "says the machine acts on reservoir" in judge(bare, BOM, declared={"acts_on": ["reservoir"]})["failures"][0]
    assert judge(bare, BOM, "make it hum")["unsure"], "where the words do not say, it says that it cannot tell"
    assert "say what the machine acts on" in judge(bare, BOM, "make it hum", must_declare=True)["failures"][0]
    assert judge(bare, BOM, "make it hum", {"acts_on_nothing": "it only measures the air"}, must_declare=True)["ok"]
    assert not judge(bare, BOM, "keep my reservoir topped up", {"acts_on_nothing": "it only pumps"}, must_declare=True)["ok"], "the client's words come first"


def test_made_parts_need_a_name_and_a_colour_and_bought_ones_only_a_shape():
    got = judge([*GOOD, body("cover", coloured=False), body("Solid12")], BOM, "reservoir")
    assert any("1 made parts have no colour (cover)" in f for f in got["failures"])
    assert any("no name that says what they are (Solid12)" in f for f in got["failures"])
    assert judge([body("pump/cover", coloured=False), *GOOD[2:]], BOM, "reservoir")["ok"]


def test_a_guess_by_name_is_not_a_verdict():
    bom = [line("Friction kit, fits the hinge")]
    loose = judge([body("hinge_carrier", "box"), body("tray")], bom, "tray")
    assert loose["ok"] and "the names do not say" in loose["unsure"][0]
    assert "say which body shows it" in judge([body("hinge_carrier", "box"), body("tray")], bom, "tray", must_declare=True)["failures"][0]


def test_the_designers_own_list_decides_which_body_is_which():
    declared = {"parts": [{"name": "thing", "label": "thing_stand-in", "bom": "Q-1", "stand_in": True}], "acts_on": ["tray"]}
    got = judge([body("thing_stand-in/a"), body("thing_stand-in-2/a"), body("tray/a")], [line("Blower, 24 V", "Q-1", qty=3)], declared=declared)
    assert got["ok"] and got["stand_ins"] == ["thing_stand-in"] and "3 in the parts list, 2 in the model" in got["notes"][0]
    assert not judge([body("tray/a")], [line("Blower, 24 V", "Q-1")], declared=declared)["ok"], "a claim about a body that is not there counts for nothing"
    hidden = {"acts_on": ["tray"], "not_shown": {"Q-1": "inside the wall", "Q-2": "inside the wall"}}
    got = judge([body("tray/a")], [line("Blower, 24 V", "Q-1"), line("Load cell", "Q-2")], declared=hidden)
    assert len(got["failures"]) == 1 and "Blower" in got["failures"][0], "what moves the machine cannot be excused"


@pytest.mark.parametrize("item, asked", [
    ("80 mm wire fan finger guard", False), ("3 A flyback diode across the pump", False), ("Motor cable, 2 m", False), ("Stepper motor driver TMC2209 module", True),
    ("T8 lead screw, 300 mm", True), ("Inline fuse holder", False), ("DIN rail fuse terminal block", True), ("24 V to 5 V buck converter module", True), ("Perfboard and passives", False), ("L-bracket for the motor", True)])
def test_which_lines_must_be_shown(item, asked):
    assert aq.asks(line(item))[0] is asked


def test_no_model_at_all_fails_a_machine_but_not_a_circuit(tmp_path):
    write = lambda bom: (tmp_path / "machine.json").write_text(json.dumps({"bom": bom}))  # noqa: E731
    write([line("12 V gear motor"), line("Arduino Nano")])
    assert "no 3D model of the machine" in aq.check(tmp_path)["failures"][0]
    write([line("RP2040 microcontroller IC"), line("10k resistor")])
    assert aq.check(tmp_path)["ok"]
    write([])
    assert aq.check(tmp_path)["unsure"] and not aq.check(tmp_path, must_declare=True)["ok"]


@pytest.mark.requires_cadquery
def test_blocks_are_told_from_parts():
    import cadquery as cq

    plain = lambda w: aq._plain(w.val())  # noqa: E731
    assert plain(cq.Workplane().box(30, 20, 10)) == "box"
    assert plain(cq.Workplane().box(30, 20, 10).edges().fillet(1)) == "box", "rounded edges do not make a block a part"
    assert plain(cq.Workplane().box(30, 20, 10).rotate((0, 0, 0), (1, 1, 0), 37)) == "box"
    assert plain(cq.Workplane().circle(5).extrude(40)) == "cylinder"
    assert plain(cq.Workplane().circle(5).extrude(40).faces(">Z").chamfer(0.5)) == "cylinder"
    assert plain(cq.Workplane().box(30, 20, 10).faces(">Z").workplane().hole(4)) is None
    assert plain(cq.Workplane().box(30, 20, 10).faces(">Z").shell(-2)) is None
    assert plain(cq.Workplane().box(30, 20, 10).faces(">Z").workplane().center(8, 0).box(10, 10, 10)) is None


def test_the_tool_is_offered_to_designers():
    from hardware_splicer import machine_agent_loop as mal

    assert {"hs_part_model", "hs_machine_model", "hs_assembly_quality"} <= mal.ALLOWED_HS_TOOLS <= set(tb.TOOLS)
    assert Path(aq.__file__).is_file()


# --- many of a thing drawn as one block: a keyboard whose rows were ten long bars passed on 23 Dec 2026 ---

def _bar(name, faces=26):
    return body(name) | {"faces": faces}


def test_a_row_of_keys_drawn_as_a_bar_is_refused_whatever_the_design_says_of_it():
    bars = [_bar(f"{side}_keycap_row_{i}/plastic") for side in ("left", "right") for i in range(1, 6)]
    bom = [line("Old keyboard, left half (switches, keycaps, PCB)", "OWN-1", origin="salvaged")]
    declared = {"acts_on_nothing": "hands press it", "shows": {"OWN-1": [f"left_keycap_row_{i}" for i in range(1, 6)]}, "plain": {"left_keycap_row_1": "a simplified row"}}
    ask = "Make me a split keyboard. I already have: Old keyboard (60 to 68 keys)."
    got = judge(bars, bom, ask, declared)["failures"]
    assert any("10 blocks, each standing for several keycaps" in f for f in got) and any("has 60 keys or more, and the model shows 10" in f for f in got)
    renamed = judge([_bar(f"deck_{i}/plastic") for i in range(10)], bom, ask, declared)["failures"]
    assert any("the model shows none" in f for f in renamed), "another name does not hide them"
    keys = [_bar(f"left_keycaps-{i}/cap_plastic", 15) for i in range(2, 62)] + [_bar("left_keycaps/cap_plastic", 15), body("deck/plastic")]
    assert not [f for f in judge(keys, [], ask, declared)["failures"] if "key" in f]


def test_the_same_holds_for_anything_that_comes_in_numbers_and_not_for_what_holds_them():
    one = lambda name, ask="", **kw: [f for f in judge([_bar(name, **kw), body("tray")], [], ask, {"acts_on": ["tray"]})["failures"] if "draw every" in f]  # noqa: E731
    assert "several valves" in one("SHELF valves")[0] and "several fans" in one("fan_bank/plastic")[0] and "several drawers" in one("drawers")[0]
    assert not one("fan_deck") and not one("key_row_pcb") and not one("jar_rack") and not one("switches_plate"), "a holder is one thing"
    assert not one("keycaps", faces=400), "one body with the shape of each is not a block"
    assert "has 8 buttons or more" in one("button_1", "a pad with eight big buttons")[0] and not one("button_1", "two buttons and a 6-key rollover")


def test_eight_blocks_in_place_of_a_part_are_no_better_than_one():
    got = judge([body(f"pump/{i}", "box") for i in range(8)] + GOOD[2:], BOM, "reservoir")["failures"]
    assert "only a plain box (8 of them)" in got[0]
    heater = {"parts": [{"name": "heater", "label": "heater", "bom": "H-1", "from": "part"}], "acts_on": ["tray"]}
    assert judge([body(f"heater/{i}", "cylinder") for i in range(3)] + [body("tray")], [line("Heater cartridge", "H-1")], declared=heater)["ok"], "HS's own drawing of it is not a stand-in block"


def test_a_pump_somebody_makes_is_still_not_a_box():
    got = judge([body("feed_pump", "box")], [line("custom machined feed pump", "P1")])
    assert any("only a plain box" in f for f in got["failures"]), got
    cut = judge([body("base_block", "box")], [line("custom machined base block", "B1")])
    assert not any("only a plain" in f for f in cut["failures"]), cut


def test_a_name_given_for_a_part_finds_its_stand_in_and_a_wrong_one_undoes_nothing():
    """HS writes pir_sensor as pir_sensor_stand-in; a designer that said "pir_sensor shows it", as HS asks, was told for three turns that nothing does."""
    bom = [{"part_number": "PIR-1", "item": "PIR motion sensor module"}]
    declared = {"parts": [{"name": "pir_sensor", "label": "pir_sensor_stand-in", "bom": "PIR-1", "from": "part"}], "acts_on_nothing": "it only looks"}
    bodies = [body("pir_sensor_stand-in/board"), body("pir_sensor_stand-in/dome")]
    for shows in ({}, {"PIR-1": "pir_sensor"}, {"PIR-1": "some_other_name"}):
        assert not [f for f in judge(bodies, bom, "warn me", declared={**declared, "shows": shows})["failures"] if "nothing in the model shows it" in f]


def test_what_the_sending_costs_is_not_looked_for_in_the_model():
    assert aq.asks({"part_number": "POST", "item": "Two parcels from two sellers to a convenience store"}) == (False, "what the sending costs has no body")
    assert aq.asks({"part_number": "BOX-1", "item": "Plastic box, grey"})[0]
