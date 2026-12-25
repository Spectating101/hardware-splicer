"""One reader for a project's papers: which parts and which wires are its own, and in which file they stand."""
from __future__ import annotations

import json

from hardware_splicer import board_wiring as bw, builds, design_papers as dp, playback, splice_joins, splice_record

NANO, RELAYS = {"part_number": "NANO-V3", "item": "Arduino Nano V3.0 ATmega328P", "qty": 1}, {"part_number": "4-RELAY-5V", "item": "relay board, 4 channels, 5 V", "qty": 1}


def table(*rows):
    return "\n".join(["| From | To |", "|---|---|", *(f"| {a} | {b} |" for a, b in rows)]) + "\n"


def wires(*rows, ends=("A", "B")):
    pin = lambda t: dict(zip(("endpoint_id", "pin_id"), t))  # noqa: E731
    return {"endpoints": [{"endpoint_id": e, "material_id": m} for e, m in ends], "wires": [{"wire_id": f"W{i}", "start": pin(a), "end": pin(b)} for i, (a, b) in enumerate(rows)]}


def lay(top, files):
    for rel, said in files.items():
        (top / rel).parent.mkdir(parents=True, exist_ok=True)
        (top / rel).write_text(said if isinstance(said, str) else json.dumps(said), encoding="utf-8")
    return top


def test_the_wires_of_a_design_that_was_turned_down_are_not_this_designs(tmp_path):
    lay(tmp_path, {"design/project.json": {"parts": []}, "design/GUIDE.md": "Put it together.\n", "design/option_b.md": table(("Nano D2", "Relay IN1"))})
    assert dp.load(tmp_path).connections() == ([], None)
    assert bw.for_page(tmp_path)["connections"] == 0


def test_a_table_counts_in_what_the_builder_follows_and_then_in_the_design_text(tmp_path):
    lay(tmp_path, {"design/DESIGN.md": table(("a", "b")), "design/notes.md": table(("x", "y"))})
    assert dp.load(tmp_path).connections() == ([{"from": "a", "to": "b"}], "the table in DESIGN.md")
    lay(tmp_path, {"design/GUIDE.md": table(("c", "d"))})
    assert dp.load(tmp_path).connections() == ([{"from": "c", "to": "d"}], "the table in GUIDE.md")


def test_a_wire_list_is_read_before_a_table_and_after_the_designs_own_list(tmp_path):
    said = wires((("A", "D2"), ("B", "IN1")), (("B", "GND"), ("C", "GND")), ends=(("A", "NANO-V3"), ("B", "4-RELAY-5V"), ("C", "4-RELAY-5V")))
    lay(tmp_path, {"design/machine.json": {"bom": [NANO, RELAYS]}, "design/assembly.md": table(("a", "b")), "design/checks/harness.json": {"specification": said}})
    # an end has the number of its line, and its own name too where two of a kind are in it
    assert dp.load(tmp_path).connections() == ([{"from": "NANO-V3 D2", "to": "4-RELAY-5V B IN1"}, {"from": "4-RELAY-5V B GND", "to": "4-RELAY-5V C GND"}], "checks/harness.json")
    lay(tmp_path, {"design/machine.json": {"bom": [NANO, RELAYS], "connections": [{"from": "NANO-V3 D3", "to": "4-RELAY-5V IN2"}]}})
    assert dp.load(tmp_path).connections()[1] == "connections"


def test_a_job_brought_into_the_app_is_found_one_folder_further_in(tmp_path):
    need = {"key": "Kettle/base/0", "device": "Kettle", "module": "base", "part": "base", "what": "power", "by": None, "figures": {}, "sources": []}
    machine = {"name": "Relay box", "bom": [NANO, {**RELAYS, "meets": [{"need": "power", "module": "base", "by": "4-RELAY-5V", "how": "its own supply"}]}], "controller": {"catalog_id": "nano", "fqbn": "arduino:avr:nano"},
               "function": {"behaviour": {"signals": {"pump": {"pin": 4, "part_number": "4-RELAY-5V"}}}}}
    inner = lay(tmp_path, {"design/project.json": {"parts": [{"name": "Arduino Nano V3.0", "qty": 1, "from": "buy"}]}, "design/design/machine.json": machine, "design/design/assembly.md": table(("Nano D4", "Relay IN1"))}) / "design/design"
    assert dp.home(tmp_path) == inner == dp.home(tmp_path / "design") == dp.home(inner)
    p = dp.load(tmp_path)
    assert p.parts == machine["bom"] and p.project["parts"] and p.connections()[1] == "the table in assembly.md"
    assert builds.wiring(tmp_path, dp.machine(tmp_path))["controllers"][0]["pins"][0]["pin"] == "4"
    assert splice_joins.designed(need, dp.machine(tmp_path)["bom"])["a"] == RELAYS["item"]
    lay(tmp_path, {"function_spec.json": {}})
    assert playback.home_of(tmp_path)[1] == inner


def test_a_return_through_the_small_resistor_that_measures_the_current_is_a_ground():
    bom = [NANO, {"part_number": "DRV8871", "item": "DRV8871 motor driver board"}, {"part_number": "R-SHUNT", "item": "0.10 ohm 2 W resistor"}]
    rows = [{"from": "NANO-V3 D5", "to": "DRV8871 IN1"}, {"from": "DRV8871 GND", "to": "R-SHUNT top"}, {"from": "R-SHUNT bottom", "to": "GND"}, {"from": "NANO-V3 GND", "to": "GND"}]
    said = lambda bom: [r["rule"] for r in bw.check(bom, rows)["rows"] if r["level"] == "wrong"]  # noqa: E731
    assert "no_common_ground" not in said(bom)
    assert "no_common_ground" in said([*bom[:2], {"part_number": "R-SHUNT", "item": "10 k resistor"}])


BOM = [{"part_number": "MW-PLATE", "item": "Oven glass plate, 270 mm", "origin": "salvaged", "owned": "own-1", "modules": ["glass_plate"]}, {"part_number": "PLY-6", "item": "Plywood 300 x 300 mm", "unit_price_ntd": 40},
       {"part_number": "BOX-1", "item": "Plastic box, grey", "unit_price_ntd": 63}, {"part_number": "MOT-1", "item": "Geared motor, 12 V", "unit_price_ntd": 71}]


def record(**more):
    return splice_record.checked({"devices": [{"id": "own-1", "name": "a dead oven", "modules": [{"module": "coupler", "state": "used", "bodies": ["coupler*"]}, {"module": "ring", "state": "used", "line": "Roller ring"}]}], **more})


def test_a_record_is_put_on_numbers_where_every_name_means_one_line():
    rows = [{"number": b["part_number"], "name": b["item"]} for b in BOM] + [{"number": "MW-RING", "name": "Roller ring of the oven"}, {"name": "Step drill"}]
    old = record(links={"base": "Plywood", "table": "-"}, made=[{"name": "Base", "of": ["Plywood 300"]}], about=[{"says": "It tips", "on": ["a dead oven", "Geared motor"]}], steps=[{"step": "Saw", "parts": ["Plywood"]}],
                 joins=[{"a": "Geared motor", "b": "a dead oven", "state": "fits"}])
    new = splice_record.numbered(old, rows)
    assert new["schema"] == splice_record.BY_NUMBER == splice_record.checked(new)["schema"] and splice_record.numbered(new, rows) == new
    assert new["links"] == {"base": "PLY-6", "table": "-"} and new["made"][0]["of"] == new["steps"][0]["parts"] == ["PLY-6"] and new["about"][0]["on"] == ["a dead oven", "MOT-1"]
    assert new["joins"][0] | {"a": 0} == {"a": 0, "b": "a dead oven", "state": "fits", "lines": ["MOT-1", "a dead oven"]}
    assert new["devices"][0]["modules"][1]["line"] == "MW-RING"
    for unclear in ("P", "Step drill", "a hinge"):  # two lines begin so; that line has no number; there is no such line
        kept = splice_record.numbered(record(links={"base": unclear}), rows)
        assert kept["schema"] == splice_record.SCHEMA and kept["links"] == {"base": unclear}


def test_each_body_says_where_it_comes_from_and_what_no_field_says_is_unsaid(tmp_path):
    parts = [{"name": n, "label": f"{n}_stand-in", "bom": b} for n, b in (("plate", "MW-PLATE"), ("base", "PLY-6"), ("box", "BOX-1"), ("motor", "MOT-1"), ("coupler", None), ("cat", None))]
    lay(tmp_path, {"design/machine.json": {"bom": BOM}, "design/cad/assembly.parts.json": {"parts": parts}, "design/drilling.json": {"schema": "hs.drilling.v1", "of": "BOX-1", "holes": []}, "splice.json": record(made=[{"name": "Base", "of": ["PLY-6"]}])})
    assert [(b["label"], b["name"], b["number"], b["from"], b["ntd"]) for b in splice_record.bodies(tmp_path)] == [
        ("plate", "Oven glass plate", "MW-PLATE", {"kind": "device", "key": "a dead oven", "part": "glass_plate"}, None), ("base", "Plywood 300 x 300 mm", "PLY-6", {"kind": "make"}, 40.0), ("box", "Plastic box", "BOX-1", {"kind": "make"}, 63.0),
        ("motor", "Geared motor", "MOT-1", {"kind": "buy"}, 71.0), ("coupler", "coupler", None, {"kind": "device", "key": "a dead oven", "part": "coupler"}, None), ("cat", "cat", None, {"kind": "unsaid"}, None)]
    assert splice_record.drawn(tmp_path)["cat_stand-in"] == "-" and splice_record.shown(tmp_path)["drawn"]["motor_stand-in"] == "MOT-1"


def test_a_record_that_says_it_goes_by_numbers_and_does_not_is_read_by_names_again():
    claimed = record(schema=splice_record.BY_NUMBER, links={"base": "a hinge"})
    assert splice_record.numbered(claimed, [{"number": "PLY-6", "name": "Plywood"}])["schema"] == splice_record.SCHEMA
