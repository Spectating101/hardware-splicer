"""Checking schematic findings against a KiCad PCB file: footprints, DNP flags, pad nets and net names."""

from __future__ import annotations

import json

from hardware_splicer import kicad_board_check as kbc

KICAD8_PCB = """(kicad_pcb (version 20240108) (generator "pcbnew")
  (net 0 "")
  (net 1 "GND")
  (net 2 "+3V3")
  (net 3 "/SCL")
  (net 4 "NMI")
  (net 5 "unconnected-(U5-NC-Pad7)")
  (footprint "Package_SO:SOIC-8"
    (layer "F.Cu")
    (at 10 20 0)
    (property "Reference" "U5")
    (property "Value" "AT24C32")
    (attr smd)
    (pad "1" smd rect (at 0 0) (size 1 1) (layers "F.Cu") (net 3 "/SCL"))
    (pad "2" smd rect (at 1 0) (size 1 1) (layers "F.Cu") (net 4 "NMI"))
    (pad "6" smd rect (at 2 0) (size 1 1) (layers "F.Cu"))
    (pad "7" smd rect (at 3 0) (size 1 1) (layers "F.Cu") (net 5 "unconnected-(U5-NC-Pad7)"))
    (pad "8" smd rect (at 4 0) (size 1 1) (layers "F.Cu") (net 2 "+3V3"))
    (pad "9" smd rect (at 0 2) (size 2 2) (layers "F.Cu") (net 1 "GND"))
    (pad "9" smd rect (at 2 2) (size 2 2) (layers "F.Cu") (net 1 "GND"))
    (pad "10" smd rect (at 0 4) (size 1 1) (layers "F.Cu") (net 1 "GND"))
    (pad "10" smd rect (at 2 4) (size 1 1) (layers "F.Cu") (net 2 "+3V3"))
  )
  (footprint "Connector_Audio:Jack_3.5mm_CUI_SJ1-3524_4pin"
    (layer "F.Cu")
    (at 30 20 0)
    (property "Reference" "J1")
    (property "Value" "AUDIO_OUT")
    (attr through_hole)
    (pad "1" thru_hole circle (at 0 0) (size 1.5 1.5) (layers "*.Cu") (net 1 "GND"))
    (pad "2" thru_hole circle (at 2 0) (size 1.5 1.5) (layers "*.Cu") (net 3 "/SCL"))
    (pad "3" thru_hole circle (at 4 0) (size 1.5 1.5) (layers "*.Cu") (net 4 "NMI"))
    (pad "4" thru_hole circle (at 6 0) (size 1.5 1.5) (layers "*.Cu") (net 2 "+3V3"))
  )
  (footprint "Resistor_SMD:R_0603"
    (layer "F.Cu")
    (at 40 20 0)
    (property "Reference" "R1")
    (property "Value" "10k")
    (attr smd dnp exclude_from_bom)
    (pad "1" smd rect (at 0 0) (size 1 1) (layers "F.Cu") (net 2 "+3V3"))
    (pad "2" smd rect (at 2 0) (size 1 1) (layers "F.Cu") (net 3 "/SCL"))
  )
  (footprint "Resistor_SMD:R_0603"
    (layer "F.Cu")
    (at 50 20 0)
    (property "Reference" "R2")
    (property "Value" "0R")
    (property "dnp" "yes")
    (attr smd)
    (pad "1" smd rect (at 0 0) (size 1 1) (layers "F.Cu") (net 1 "GND"))
    (pad "2" smd rect (at 2 0) (size 1 1) (layers "F.Cu") (net 4 "NMI"))
  )
  (footprint "Resistor_SMD:R_0603"
    (layer "F.Cu")
    (at 60 20 0)
    (property "Reference" "R3")
    (property "Value" "4.7k")
    (property "dnp" "no")
    (attr smd exclude_from_board)
    (pad "1" smd rect (at 0 0) (size 1 1) (layers "F.Cu") (net 0 ""))
  )
)
"""

OLDER_PCB = """(kicad_pcb (version 20171130) (host pcbnew 5.1.9)
  (net 0 "")
  (net 1 "/SCL")
  (net 2 "GND")
  (module "Resistor_SMD:R_0805" (layer "F.Cu") (at 15 15)
    (fp_text reference "R9" (at 0 -1.5) (layer "F.SilkS"))
    (fp_text value "4.7k" (at 0 1.5) (layer "F.Fab"))
    (attr smd)
    (pad "1" smd rect (at -1 0) (size 1 1) (layers "F.Cu") (net 1 "/SCL"))
    (pad "2" smd rect (at 1 0) (size 1 1) (layers "F.Cu") (net 2 "GND"))
  )
)
"""


def test_board_view_reads_kicad8_and_older_footprints_dnp_and_pads():
    view = kbc.board_view(KICAD8_PCB)
    assert set(view["refs"]) == {"U5", "J1", "R1", "R2", "R3"}
    u5 = view["refs"]["U5"]
    assert u5["footprint"] == "Package_SO:SOIC-8" and u5["value"] == "AT24C32"
    assert u5["dnp"] is False and u5["exclude_from_bom"] is False and u5["exclude_from_board"] is False
    assert u5["pads"]["1"] == "/SCL" and u5["pads"]["6"] is None
    assert u5["pads"]["9"] == "GND", "duplicate pads on the same net collapse to one net"
    assert u5["pads"]["10"] == ["GND", "+3V3"], "duplicate pads on differing nets keep all nets as a list"

    assert view["refs"]["R1"]["dnp"] is True and view["refs"]["R1"]["exclude_from_bom"] is True
    assert view["refs"]["R2"]["dnp"] is True
    assert view["refs"]["R3"]["dnp"] is False and view["refs"]["R3"]["exclude_from_board"] is True
    assert view["refs"]["R3"]["pads"]["1"] is None

    old = kbc.board_view(OLDER_PCB)
    assert old["refs"]["R9"]["footprint"] == "Resistor_SMD:R_0805"
    assert old["refs"]["R9"]["value"] == "4.7k"
    assert old["refs"]["R9"]["pads"] == {"1": "/SCL", "2": "GND"}


def test_check_finding_reports_board_differs_for_pad_net_and_footprint_mismatches():
    view = kbc.board_view(KICAD8_PCB)

    no_net = kbc.check_finding(
        {"components": ["U5"], "connections": [{"ref": "U5", "pin": "6", "net": "VCC"}]},
        {"U5": {"footprint": "Package_SO:SOIC-8"}},
        view,
    )
    assert no_net["status"] == "board differs"
    assert no_net["details"] == ["schematic: U5 pin 6 on VCC; board: U5 pad 6 on (no net)"]

    other = {"components": ["U5"], "connections": [{"ref": "U5", "pin": "1", "net": "/SDA"}]}
    # Names alone are not enough to demote a finding: without the schematic's nets it cannot tell.
    unsure = kbc.check_finding(other, {"U5": {"footprint": "Package_SO:SOIC-8"}}, view)
    assert unsure["status"] == "cannot tell"
    # With them, the board's /SCL net carries pins the schematic's /SDA net does not: a real difference.
    other_net = kbc.check_finding(other, {"U5": {"footprint": "Package_SO:SOIC-8"}}, view,
                                  {"/SDA": [{"ref": "U5", "pin": "1"}, {"ref": "U9", "pin": "3"}]})
    assert other_net["status"] == "board differs"
    assert any(d.startswith("schematic: U5 pin 1 on /SDA; board: U5 pad 1 on /SCL") for d in other_net["details"])

    jack = kbc.check_finding(
        {
            "title": "Jack J1 is drawn with a resistor footprint",
            "components": ["J1"],
            "connections": [{"ref": "J1", "pin": "1", "net": "GND"}, {"ref": "J1", "pin": "2", "net": "/SCL"}],
        },
        {"J1": {"footprint": "Resistor_SMD:R_0603"}},
        view,
    )
    assert jack["status"] == "board differs"
    assert any("Resistor_SMD:R_0603" in d and "Jack_3.5mm_CUI_SJ1-3524_4pin" in d for d in jack["details"])


def test_check_finding_reports_not_on_the_board_for_dnp_excluded_and_missing_refs():
    view = kbc.board_view(KICAD8_PCB)
    for ref in ("R1", "R2", "R3", "U99"):
        res = kbc.check_finding(
            {"components": [ref], "connections": [{"ref": ref, "pin": "1", "net": "+3V3"}]},
            {},
            view,
        )
        assert res["status"] == "not on the board"
        assert any(ref in d for d in res["details"])


def test_check_finding_agrees_when_pads_and_footprints_match_and_cannot_tell_when_empty():
    view = kbc.board_view(KICAD8_PCB)
    ok = kbc.check_finding(
        {
            "components": ["U5"],
            "connections": [
                {"ref": "U5", "pin": "1", "net": "/SCL"},
                {"ref": "U5", "pin": "6", "net": "(unconnected)"},
                {"ref": "U5", "pin": "7", "net": "(unconnected)"},
                {"ref": "U5", "pin": "8", "net": "+3V3"},
            ],
        },
        {"U5": {"footprint": "Package_SO:SOIC-8"}},
        view,
    )
    assert ok["status"] == "board agrees"

    wired_on_board = kbc.check_finding(
        {"components": ["U5"], "connections": [{"ref": "U5", "pin": "8", "net": "(unconnected)"}]},
        {"U5": {"footprint": "Package_SO:SOIC-8"}},
        view,
    )
    assert wired_on_board["status"] == "board differs"

    empty = kbc.check_finding({"components": [], "connections": []}, {}, view)
    assert empty["status"] == "cannot tell"


def test_sheet_path_net_is_treated_as_different_from_root_net():
    assert kbc.normalise_net("/Power/NMI") != kbc.normalise_net("NMI")
    assert kbc.normalise_net("/SCL") == kbc.normalise_net("/SCL") == kbc.normalise_net("SCL")

    view = kbc.board_view(KICAD8_PCB)
    finding = {"components": ["U5"], "connections": [{"ref": "U5", "pin": "2", "net": "/Power/NMI"}]}
    assert kbc.check_finding(finding, {"U5": {"footprint": "Package_SO:SOIC-8"}}, view)["status"] == "cannot tell"
    res = kbc.check_finding(finding, {"U5": {"footprint": "Package_SO:SOIC-8"}}, view,
                            {"/Power/NMI": [{"ref": "U5", "pin": "2"}, {"ref": "R18", "pin": "1"}]})
    assert res["status"] == "board differs"
    assert any("/Power/NMI" in d and "NMI" in d for d in res["details"])


def test_a_renamed_sheet_or_a_renamed_footprint_does_not_demote_a_finding():
    board = {"refs": {"U5": {"footprint": "npm1300_qeaa:QFN32_5X5_NOR", "value": "x", "dnp": False, "exclude_from_bom": False,
                             "exclude_from_board": False, "pads": {"23": "/move_v10_2/CC1"}},
                      "R28": {"footprint": "R_0402", "value": "5k1", "dnp": False, "exclude_from_bom": False,
                              "exclude_from_board": False, "pads": {"1": "/move_v10_2/CC1", "2": "GND"}},
                      "D8": {"footprint": "SOD-323", "value": "x", "dnp": False, "exclude_from_bom": False,
                             "exclude_from_board": False, "pads": {"1": "A", "2": "B"}}}}
    nets = {"/move_v12_2/CC1": [{"ref": "U5", "pin": "23"}, {"ref": "R28", "pin": "1"}]}
    finding = {"title": "External pull-downs on CC1 in parallel with the PMIC's", "components": ["U5", "R28"],
               "connections": [{"ref": "U5", "pin": "23", "net": "/move_v12_2/CC1"}, {"ref": "R28", "pin": "1", "net": "/move_v12_2/CC1"}]}
    sch = {"U5": {"footprint": "move_v10:QFN32_5X5MC_MCH"}, "R28": {"footprint": "R_0402"}}
    res = kbc.check_finding(finding, sch, board, nets)
    assert res["status"] == "board agrees"  # same pads on the net; the sheet was renamed
    assert any("footprint differs" in d for d in res["details"])  # noted, not a demotion: the finding is not about it
    diode = {"title": "Q2 body diode bypasses the switch", "components": ["D8"], "connections": [{"ref": "D8", "pin": "A", "net": "X"}]}
    assert kbc.check_finding(diode, {}, board, {"X": [{"ref": "D8", "pin": "A"}]})["status"] == "cannot tell"


def test_cli_prints_board_summary_json(tmp_path, capsys):
    pcb_file = tmp_path / "demo.kicad_pcb"
    pcb_file.write_text(KICAD8_PCB, encoding="utf-8")
    view = kbc.board_view(pcb_file)
    assert view["source"] == "demo.kicad_pcb"

    assert kbc.main([str(pcb_file)]) == 0
    summary = json.loads(capsys.readouterr().out)
    assert summary["source"] == "demo.kicad_pcb"
    assert summary["footprints"] == 5 and summary["dnp"] == 2 and summary["pads_with_no_net"] == 2
    assert kbc.main([]) == 2


def test_a_footprint_stored_under_another_library_nickname_is_the_same_footprint():
    from hardware_splicer.kicad_board_check import _footprint_name

    assert _footprint_name("Seeed Studio XIAO nRF52840 v1.3:LED-0402") == _footprint_name("LED-0402") == "LED-0402"
    assert _footprint_name("Resistor_SMD:R_1206_3216Metric") != _footprint_name("Keebio-Parts:TRRS-PJ-320A")


def test_an_unnamed_net_named_from_another_pin_on_the_board_is_the_same_net_when_its_pads_are():
    from hardware_splicer.kicad_board_check import check_finding

    board = {"refs": {"U7": {"footprint": "SOIC-8", "value": "x", "dnp": False, "exclude_from_bom": False,
                             "exclude_from_board": False, "pads": {"25": "Net-(R69-Pad2)"}},
                      "R69": {"footprint": "R_0402", "value": "22", "dnp": False, "exclude_from_bom": False,
                              "exclude_from_board": False, "pads": {"1": "X", "2": "Net-(R69-Pad2)"}}}}
    finding = {"components": ["U7"], "connections": [{"ref": "U7", "pin": "25", "net": "Net-(U7-PCM_DOUT)"}]}
    same = {"Net-(U7-PCM_DOUT)": [{"ref": "U7", "pin": "25"}, {"ref": "R69", "pin": "2"}]}
    assert check_finding(finding, {}, board, same)["status"] == "board agrees"
    wider = {"Net-(U7-PCM_DOUT)": [{"ref": "U7", "pin": "25"}]}  # the board joins a pad the schematic does not
    assert check_finding(finding, {}, board, wider)["status"] == "board differs"
    assert check_finding(finding, {}, board)["status"] == "cannot tell"  # without the schematic nets it cannot say
    named = {"/NMI": [{"ref": "U7", "pin": "25"}, {"ref": "R69", "pin": "2"}]}
    finding_named = {"components": ["U7"], "connections": [{"ref": "U7", "pin": "25", "net": "/NMI"}]}
    assert check_finding(finding_named, {}, board, named)["status"] == "board agrees"  # same pads: one net, two names



def test_a_part_the_schematic_already_marks_not_fitted_supports_a_finding_built_on_its_absence():
    from hardware_splicer.kicad_board_check import check_finding

    def fp(pads, dnp=False):
        return {"footprint": "R_0402", "value": "x", "dnp": dnp, "exclude_from_bom": dnp, "exclude_from_board": False,
                "pads": pads}

    board = {"refs": {"U1": fp({"4": "V3"}), "C9": fp({"1": "V3", "2": "GND"}, dnp=True)}}
    nets = {"V3": [{"ref": "U1", "pin": "4"}, {"ref": "C9", "pin": "1"}]}
    finding = {"components": ["U1", "C9"], "connections": [{"ref": "U1", "pin": "4", "net": "V3"}]}
    # "C9 is DNP, so V3 is open": the model read was shown C9 as not fitted, so the board agreeing is support
    known = check_finding(finding, {"C9": {"not_fitted": True}, "U1": {"not_fitted": False}}, board, nets)
    assert known["status"] == "board agrees" and any("C9 is not fitted" in d for d in known["details"])
    # the same absence that only the board shows still retires the finding
    assert check_finding(finding, {"C9": {"not_fitted": False}}, board, nets)["status"] == "not on the board"
    # and a finding about nothing but parts that are not fitted is still not on the board
    only = {"components": ["C9"], "connections": [{"ref": "C9", "pin": "1", "net": "V3"}]}
    assert check_finding(only, {"C9": {"not_fitted": True}}, board, nets)["status"] == "not on the board"


def test_an_empty_or_unfinished_layout_cannot_show_a_part_is_left_off():
    finding = {"components": ["U1", "R1"], "connections": [{"ref": "U1", "pin": "1", "net": "VCC"}]}
    sch = {f"R{i}": {} for i in range(1, 10)} | {"U1": {}}
    stub = kbc.board_view("(kicad_pcb (version 20240108) (generator \"pcbnew\"))\n")
    res = kbc.check_finding(finding, sch, stub)
    assert res["status"] == "cannot tell" and "holds 0 footprints against 10 fitted parts" in res["details"][0]
    # a layout with only a few of the schematic's parts drawn is read the same way
    partial = kbc.board_view(KICAD8_PCB)
    assert kbc.check_finding(finding, sch, partial)["status"] == "cannot tell"
    # a drawn board still retires a finding whose part it leaves off
    small_sch = {"U1": {}, "R1": {}, "U5": {}, "J1": {}}
    assert kbc.check_finding(finding, small_sch, partial)["status"] == "not on the board"


def test_missing_parts_lists_fitted_wired_electrical_parts_the_board_has_no_footprint_for():
    from hardware_splicer.kicad_board_check import missing_parts

    comps = {r: {"value": v, "not_fitted": dnp} for r, v, dnp in [
        ("U1", "TPS546", False), ("C155", "180uF", False), ("C9", "100n DNP", False), ("C10", "10u", True),
        ("TP1", "TestPoint", False), ("C11", "1u", False), ("R1", "10k", False)]}
    nets = {"VDD": [{"ref": "U1", "pin": "1"}, {"ref": "C155", "pin": "1"}, {"ref": "C9", "pin": "1"}, {"ref": "C10", "pin": "1"},
                    {"ref": "TP1", "pin": "1"}, {"ref": "R1", "pin": "1"}],
            "unconnected-(C11-Pad1)": [{"ref": "C11", "pin": "1"}]}
    board = {"refs": {r: {} for r in ("U1", "R1", "C9", "C10", "TP1")}}
    # C155 is wired and fitted with no footprint; C9 is marked DNP by value, C10 not fitted, TP1 a test point, C11 unwired.
    assert missing_parts(comps, nets, board) == ["C155"]
    assert missing_parts(comps, nets, {"refs": {"U1": {}}}) == []  # a board far from complete shows nothing


def test_a_layout_numbered_differently_from_its_schematic_reports_no_missing_parts():
    from hardware_splicer.kicad_board_check import missing_parts

    comps = {f"R{i}": {"value": "10k", "not_fitted": False} for i in range(1, 11)}  # five or more, and over 15%
    nets = {"N": [{"ref": r, "pin": "1"} for r in comps]}
    # The PCB holds ten footprints too, under other designators: eight "missing" of ten is a renumbering.
    board = {"refs": {**{f"R{i}": {} for i in (1, 2)}, **{f"R{i}": {} for i in range(101, 109)}}}
    assert missing_parts(comps, nets, board) == []
