"""Design lint: wrong names come back with the real ones, and a design's own symbol library is used."""
from __future__ import annotations

from pathlib import Path

import pytest

from hardware_splicer import design_lint
from hardware_splicer import kicad_component_board as kb

ROOT = Path(__file__).resolve().parents[1]
LIB = ROOT / "projects" / "design-loop" / "parts" / "HS_DesignLoop.kicad_sym"

pytestmark = pytest.mark.skipif(not (kb.symbol_dir() / "Device.kicad_sym").is_file(), reason="needs KiCad's symbol libraries")


def _spec(**over):
    spec = {"name": "t", "symbol_libs": {"HS_DesignLoop": str(LIB)},
            "parts": [{"ref": "U1", "lib_id": "HS_DesignLoop:CN3791", "footprint": "Package_SO:SSOP-10_3.9x4.9mm_P1.00mm"},
                      {"ref": "D1", "lib_id": "Device:D_Schottky", "footprint": "Diode_SMD:D_SMA"}],
            "nets": {"VIN": ["U1.9", "D1.1"], "GND": ["U1.2", "D1.2"]}}
    return {**spec, **over}


def test_a_design_library_supplies_a_part_kicad_lacks():
    kb.register_symbol_library("HS_DesignLoop", LIB)
    pins = {p.number: p.name for p in kb.symbol_pins(kb.library_symbol("HS_DesignLoop:CN3791"))}
    assert pins["9"] == "VCC" and pins["10"] == "DRV" and len(pins) == 10
    assert kb.library_path("HS_DesignLoop") == LIB.resolve()
    assert kb.library_path("Device") == kb.symbol_dir() / "Device.kicad_sym"


def test_a_missing_design_library_is_reported_not_raised():
    result = design_lint.lint(_spec(symbol_libs={"Nope": "no/such/file.kicad_sym"}))
    assert not result["ok"] and any("not found" in p for p in result["problems"])


def test_wrong_symbol_footprint_and_pin_names_all_come_back_with_the_real_ones():
    spec = _spec()
    spec["parts"] += [{"ref": "R1", "lib_id": "Device:Resistor", "footprint": "Resistor_SMD:R_0603_1608Metric"},
                      {"ref": "C1", "lib_id": "Device:C", "footprint": "Capacitor_SMD:C_0603"}]
    spec["nets"] = {"VIN": ["U1.VCC", "D1.K", "C1.1"], "GND": ["U1.2", "D1.2", "C1.2", "Q9.1"]}
    result = design_lint.lint(spec)
    text = "\n".join(result["problems"])
    assert not result["ok"] and result["stage"] == "names"
    assert "R1: symbol 'Resistor' is not in library 'Device'" in text
    assert "C_0603_1608Metric" in text  # the nearest real footprint
    assert "U1: no such pin: U1.VCC" in text and "9=VCC" in text
    assert "D1: no such pin: D1.K" in text and "1=K" in text
    assert "Q9.1 names a part that is not in 'parts'" in text


def test_parts_without_a_schematic_position_go_on_a_grid_clear_of_placed_ones():
    spec = design_lint.grid_schematic({"parts": [{"ref": "A", "sch_xy": [50.8, 101.6]}, {"ref": "B"}, {"ref": "C"}]})
    a, b, c = (p["sch_xy"] for p in spec["parts"])
    assert a == [50.8, 101.6] and b[1] > a[1] and c[0] - b[0] >= 25


def test_a_symbol_whose_pin_numbers_the_footprint_lacks_is_reported():
    spec = _spec()
    spec["parts"].append({"ref": "Q1", "lib_id": "Device:Q_PMOS", "footprint": "Package_TO_SOT_SMD:TO-252-2"})
    spec["nets"] = {"VIN": ["U1.9", "D1.1", "Q1.S"], "GND": ["U1.2", "D1.2", "Q1.D"], "G": ["Q1.G"]}
    result = design_lint.lint(spec)
    assert not result["ok"] and any(p.startswith("Q1: symbol pins D=D, G=G, S=S have no pad") and "pads: 1, 2, 3" in p
                                    for p in result["problems"])


def test_board_fill_is_measured_from_the_footprints_courtyards():
    spec = _spec(board={"outline_mm": [0, 0, 10, 8]})
    room = design_lint.fit(spec)
    assert room["board_mm2"] == 80 and room["fill"] > design_lint.MAX_FILL
    width, height = design_lint.courtyard_mm("Diode_SMD:D_SMA")
    assert 6 < width < 8 and 2.5 < height < 4.5
    assert design_lint.fit(_spec()) is None  # no outline, no claim


def test_fixed_positions_must_be_on_the_board_and_clear_of_each_other():
    spec = _spec(board={"outline_mm": [100, 100, 154, 138]})
    spec["parts"][0].update(pcb_xy=[120, 120])
    spec["parts"][1].update(pcb_xy=[121, 120], pcb_rot=90)
    problems = design_lint.fixed_placement(spec)
    assert len(problems) == 1 and problems[0].startswith("U1 and D1: courtyards overlap")
    spec["parts"][1].update(pcb_xy=[101, 120])
    assert any(p.startswith("D1: its courtyard") for p in design_lint.fixed_placement(spec))
    spec["parts"][1].update(pcb_xy=[140, 120], pcb_rot=45)
    assert design_lint.fixed_placement(spec) == ["D1: pcb_rot 45 is not a quarter turn"]
    spec["parts"][1].update(pcb_rot=90)
    assert design_lint.fixed_placement(spec) == []
    wide, tall = design_lint.courtyard_mm("Diode_SMD:D_SMA")
    assert wide > tall  # and a quarter turn swaps them, which the overlap test above relies on


def test_an_edge_part_may_hang_over_one_side_only():
    spec = _spec(board={"outline_mm": [100, 100, 154, 138], "edge_parts": ["D1"]})
    spec["parts"][0].update(pcb_xy=[130, 120])
    spec["parts"][1].update(pcb_xy=[101, 120], pcb_rot=90)
    assert design_lint.fixed_placement(spec) == []
    spec["parts"][1].update(pcb_xy=[120, 130])  # set back from every side
    assert "must reach a side" in design_lint.fixed_placement(spec)[0]
    spec["parts"][1].update(pcb_xy=[101, 101])  # a corner: two sides
    assert any(p.startswith("D1: an edge part may cross one side") for p in design_lint.fixed_placement(spec))
    spec["parts"][1].update(pcb_xy=[99, 120])  # a pad off the board
    assert any("outside the outline" in p for p in design_lint.fixed_placement(spec))


def test_a_symbol_drawn_as_several_units_gets_each_unit_on_the_sheet(tmp_path):
    from hardware_splicer import kicad_component_board as kb

    pins = kb.symbol_pins(kb.library_symbol("74xx:74LS32"))
    assert sorted(p.number for p in pins) == sorted(str(n) for n in range(1, 15))  # no alternate-drawing repeats
    assert kb.symbol_units(pins) == [1, 2, 3, 4, 5]
    spec = {"name": "gate", "title": "gate", "parts": [
        {"ref": "U1", "lib_id": "74xx:74LS32", "value": "74HC32", "footprint": "Package_SO:SOIC-14_3.9x8.7mm_P1.27mm"},
        {"ref": "R1", "lib_id": "Device:R", "value": "10k", "footprint": "Resistor_SMD:R_0603_1608Metric"}],
        "nets": {"A": ["U1.1", "U1.2", "U1.4", "U1.5", "U1.9", "U1.10", "U1.12", "U1.13", "R1.1"], "VCC": ["U1.14", "R1.2"],
                 "GND": ["U1.7"]},
        "unused": ["U1.3", "U1.6", "U1.8", "U1.11"], "power_flag_nets": ["VCC", "GND", "A"],
        "board": {"outline_mm": [100, 100, 130, 120], "gnd_net": "GND"}}
    laid = design_lint.grid_schematic(spec)
    assert [p["ref"] for p in laid["parts"]] == ["U1", "R1"]
    result = design_lint.lint(spec, tmp_path)
    assert result["stage"] != "design" and result["erc"]["errors"] == 0, result
    text = next(tmp_path.rglob("*.kicad_sch")).read_text()
    assert all(f"(unit {n})" in text for n in range(1, 6))


def test_pours_must_name_a_net_stay_on_the_board_and_not_overlap_another_net():
    spec = _spec(board={"outline_mm": [100, 100, 154, 138], "pours": [
        {"net": "NOPE", "rect": [110, 110, 120, 120]}, {"net": "GND", "rect": [99, 110, 105, 120]}]})
    problems = design_lint.fixed_placement(spec)
    assert any("NOPE" in p and "not a net" in p for p in problems) and any("pour 2" in p and "inside the outline" in p for p in problems)
    nets = list(spec["nets"])
    spec["board"]["pours"] = [{"net": nets[0], "rect": [110, 110, 120, 120]}, {"net": nets[1], "rect": [118, 110, 130, 120]}]
    assert any(p.startswith("pours 1") and "overlap" in p for p in design_lint.fixed_placement(spec))
    spec["board"]["pours"][1]["rect"] = [121, 110, 130, 120]
    assert not [p for p in design_lint.fixed_placement(spec) if "pour" in p]


def test_a_poured_net_gets_thin_tracks_and_a_zone_over_the_ground_pour():
    from hardware_splicer import component_board_pipeline as cbp

    board = {"net_currents_a": {"VBUS": 5, "VOUT": 5}, "pours": [{"net": "VBUS", "rect": [101, 101, 110, 110]}]}
    classes = {nc["patterns"][0]: nc for nc in cbp.current_netclasses(board, cbp.DEFAULT_RULES)}
    assert classes["*VBUS"]["track"] == cbp.POUR_TRACK_MM and classes["*VOUT"]["track"] > 2
    zone = cbp.pour_zones(board, {"nets": {"/VBUS": [], "/GND": []}})[0]
    assert zone["net"] == "/VBUS" and zone["priority"] == 2 and zone["layer"] == "F.Cu"


def test_a_pin_common_to_every_unit_is_wired_on_each_unit(tmp_path):
    from hardware_splicer import kicad_component_board as kb

    pins = [kb.Pin("1", "A", "input", -5.08, 0, 0, 1, False), kb.Pin("2", "B", "input", -5.08, 0, 0, 2, False),
            kb.Pin("3", "EN", "input", 5.08, 0, 180, 0, False)]
    assert kb.symbol_units(pins) == [1, 2]
    assert kb.unit_xy((10, 10), 2, [1, 2]) == (10, 10 + kb.UNIT_PITCH) and kb.unit_xy((10, 10), 0, [1, 2]) == (10, 10)


def _usb_plug(xy, rot, edge_parts=("J1",)):
    return {"parts": [{"ref": "J1", "footprint": "Connector_USB:USB_A_CNCTech_1001-011-01101_Horizontal", "pcb_xy": xy, "pcb_rot": rot}],
            "nets": {}, "board": {"outline_mm": [100, 100, 185, 125], "edge_parts": list(edge_parts)}}


def test_a_plug_must_sit_with_its_marked_board_edge_on_the_outline_and_its_pads_on_the_board():
    """CatWAN USB stick, 2026-12-12: the designer set the USB-A plug 8 mm inside the board pointing inward; the board built
    clean and nothing said the stick could not be plugged in."""
    inward = design_lint.fixed_placement(_usb_plug([112.0, 112.5], 0))
    assert any("marks its board edge" in p for p in inward)
    assert design_lint.fixed_placement(_usb_plug([96.2, 112.5], 180)) == []  # edge line on x = 100, plug off the board
    flipped = design_lint.fixed_placement(_usb_plug([103.8, 112.5], 0))  # edge line on x = 100 but the pads hang off
    assert any("outside the outline" in p for p in flipped)


def test_fill_counts_the_on_board_part_of_a_placed_courtyard_and_allows_more_when_every_part_is_placed():
    """The 45% limit is for HS's own placer. It pushed two designers from a DPAK to a hotter SO-8 on the solar charger."""
    hanging = design_lint.fit(_usb_plug([96.2, 112.5], 180))
    inside = design_lint.fit(_usb_plug([140.0, 112.5], 180))
    assert hanging["parts_mm2"] < inside["parts_mm2"] and hanging["all_placed"] and hanging["max_fill"] == design_lint.MAX_FILL_PLACED
    loose = _usb_plug([140.0, 112.5], 180)
    loose["parts"].append({"ref": "R1", "footprint": "Resistor_SMD:R_0603_1608Metric"})
    assert design_lint.fit(loose)["max_fill"] == design_lint.MAX_FILL


def test_a_symbol_taller_than_a_grid_cell_gets_the_room_its_pins_need():
    """I2C expander Pmod, 2026-12-12: a 32-pin symbol 63 mm tall sat on a 38.1 mm grid, its pins landed on the parts
    above and below, and KiCad read supply and ground back as one net."""
    spec = {"name": "t", "nets": {}, "parts": [{"ref": f"R{n}", "lib_id": "Device:R"} for n in range(1, 7)]
            + [{"ref": "J1", "lib_id": "Connector_Generic:Conn_01x40"}] + [{"ref": f"C{n}", "lib_id": "Device:C"} for n in range(1, 8)]}
    at = {p["ref"]: p["sch_xy"] for p in design_lint.grid_schematic(spec)["parts"]}
    assert at["R1"] == [50.8, 38.1] and at["R2"] == [88.9, 38.1]  # small symbols keep the old grid
    assert at["J1"][1] - at["R1"][1] > 19.05 + 50.8 and at["C6"][1] - at["J1"][1] > 19.05 + 50.8  # 40 pins reach 50.8 mm each way
    assert at["C1"][1] == at["J1"][1] and all(round(v / 1.27, 6) == round(v / 1.27) for xy in at.values() for v in xy)


def test_supply_and_ground_on_neighbouring_connector_pins_stay_two_nets():
    """I2C expander Pmod, 2026-12-12: GND and VCC are pins 5 and 6 of the Pmod header and both are fed from off the board;
    the two power flags' stubs overlapped and KiCad read the supply and ground back as one net."""
    spec = {"name": "t", "title": "t", "power_flag_nets": ["VCC", "GND"], "unused": ["J1.1", "J1.2", "J1.3", "J1.4"],
            "parts": [{"ref": "J1", "lib_id": "Connector_Generic:Conn_01x06", "value": "PMOD",
                       "footprint": "Connector_PinHeader_2.54mm:PinHeader_1x06_P2.54mm_Vertical"},
                      {"ref": "C1", "lib_id": "Device:C", "value": "100nF", "footprint": "Capacitor_SMD:C_0402_1005Metric"}],
            "nets": {"GND": ["J1.5", "C1.2"], "VCC": ["J1.6", "C1.1"]}}
    result = design_lint.lint(spec)
    assert result["ok"], result["problems"]
