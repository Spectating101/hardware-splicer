"""Tests for deterministic net voltage inference (rails, batteries, regulators, resistor networks)."""

from __future__ import annotations

from hardware_splicer import net_voltages as nv
from hardware_splicer.kicad_design_review import parse_netlist

TWO_PASSIVE = [("1", "~", "passive"), ("2", "~", "passive")]


def make_netlist(comps, nets, libparts=()):
    parts = []
    for entry in comps:
        ref, value, lib, part = entry[:4]
        footprint = entry[4] if len(entry) > 4 else ""
        fields = entry[5] if len(entry) > 5 else {}
        not_fitted = entry[6] if len(entry) > 6 else False
        fp = f'(footprint "{footprint}")' if footprint else ""
        flds = "".join(f'(field (name "{k}") "{v}")' for k, v in fields.items())
        dnp = '(property (name "dnp"))' if not_fitted else ""
        parts.append(
            f'(comp (ref "{ref}") (value "{value}") {fp} '
            f'(libsource (lib "{lib}") (part "{part}") (description ""))'
            f'{f"(fields {flds})" if flds else ""}{dnp})'
        )
    lp = "".join(
        f'(libpart (lib "{lib}") (part "{part}") (pins '
        + "".join(f'(pin (num "{n}") (name "{nm}") (type "{t}"))' for n, nm, t in pins)
        + "))"
        for lib, part, pins in libparts
    )
    ns = "".join(
        f'(net (code "{i}") (name "{name}") '
        + "".join(f'(node (ref "{r}") (pin "{p}") (pinfunction "{f}") (pintype "{t}"))' for r, p, f, t in nodes)
        + ")"
        for i, (name, nodes) in enumerate(nets)
    )
    return parse_netlist(f'(export (version "E") (components {"".join(parts)}) (libparts {lp}) (nets {ns}))')


def test_divider_into_ic_input():
    model = make_netlist(
        [("R5", "10k", "Device", "R"), ("R6", "10k", "Device", "R"), ("U1", "LM393", "Comparator", "LM393")],
        [
            ("+3V3", [("R5", "1", "", "passive")]),
            ("GND", [("R6", "2", "", "passive")]),
            ("DIV_IN", [("R5", "2", "", "passive"), ("R6", "1", "", "passive"), ("U1", "3", "+", "input")]),
        ],
        [("Device", "R", TWO_PASSIVE), ("Comparator", "LM393", [("3", "+", "input")])],
    )
    volts = nv.infer(model)
    assert volts["DIV_IN"] == {
        "v": 1.65,
        "max": None,
        "kind": "divider",
        "basis": "R5 10k to +3V3, R6 10k to GND",
    }
    assert nv.describe(model, "DIV_IN", volts) == "about 1.65 V (divider: R5 10k to +3V3, R6 10k to GND)"


def test_pullup_on_ic_input():
    model = make_netlist(
        [("R1", "47k", "Device", "R"), ("U1", "ESP32", "MCU", "ESP32")],
        [
            ("+3V3", [("R1", "1", "", "passive")]),
            ("EN_NET", [("R1", "2", "", "passive"), ("U1", "3", "EN", "input")]),
        ],
        [("Device", "R", TWO_PASSIVE), ("MCU", "ESP32", [("3", "EN", "input")])],
    )
    volts = nv.infer(model)
    assert volts["EN_NET"] == {
        "v": 3.3,
        "max": None,
        "kind": "pull",
        "basis": "R1 47k to +3V3",
    }


def test_series_chain_to_pullup():
    model = make_netlist(
        [("R2", "47k", "Device", "R"), ("R18", "1k", "Device", "R"), ("U1", "STM32", "MCU", "STM32")],
        [
            ("+3V3", [("R2", "1", "", "passive")]),
            ("X", [("R2", "2", "", "passive"), ("R18", "1", "", "passive")]),
            ("PIN_NET", [("R18", "2", "", "passive"), ("U1", "1", "BOOT0", "input")]),
        ],
        [("Device", "R", TWO_PASSIVE), ("MCU", "STM32", [("1", "BOOT0", "input")])],
    )
    volts = nv.infer(model)
    assert volts["X"]["v"] == 3.3 and volts["X"]["kind"] == "pull"
    assert volts["PIN_NET"]["v"] == 3.3 and volts["PIN_NET"]["kind"] == "pull"
    assert "R18 1k to X" in volts["PIN_NET"]["basis"]


def test_ic_output_and_diode_nodes_are_not_solved():
    model = make_netlist(
        [
            ("U1", "74HC04", "74xx", "74HC04"),
            ("D1", "1N4148", "Device", "D"),
            ("R1", "10k", "Device", "R"),
            ("R2", "10k", "Device", "R"),
            ("R3", "10k", "Device", "R"),
        ],
        [
            ("+3V3", [("R1", "1", "", "passive"), ("R3", "1", "", "passive")]),
            ("GND", [("R2", "2", "", "passive"), ("D1", "1", "K", "passive")]),
            ("DRV_NET", [("U1", "2", "Y", "output"), ("R1", "2", "", "passive")]),
            ("DOWNSTREAM", [("U1", "4", "Y2", "output"), ("R2", "1", "", "passive")]),
            ("DIODE_NET", [("D1", "2", "A", "passive"), ("R3", "2", "", "passive")]),
        ],
    )
    volts = nv.infer(model)
    assert "DRV_NET" not in volts
    assert "DOWNSTREAM" not in volts
    assert "DIODE_NET" not in volts

    # A solvable node coupled to an IC output through a resistor is also not solved.
    coupled = make_netlist(
        [("U1", "74HC04", "74xx", "74HC04"), ("R1", "10k", "Device", "R"), ("R2", "10k", "Device", "R")],
        [
            ("DRV", [("U1", "2", "Y", "output"), ("R1", "1", "", "passive")]),
            ("MID", [("R1", "2", "", "passive"), ("R2", "1", "", "passive")]),
            ("GND", [("R2", "2", "", "passive")]),
        ],
    )
    assert "MID" not in nv.infer(coupled)


def test_battery_4xaa_and_divider_from_batt():
    model = make_netlist(
        [("BT1", "4xAA", "Device", "Battery"), ("R1", "10k", "Device", "R"), ("R2", "10k", "Device", "R")],
        [
            ("+BATT", [("BT1", "1", "+", "passive"), ("R1", "1", "", "passive")]),
            ("GND", [("BT1", "2", "-", "passive"), ("R2", "2", "", "passive")]),
            ("VSENSE", [("R1", "2", "", "passive"), ("R2", "1", "", "passive")]),
        ],
    )
    volts = nv.infer(model)
    assert volts["+BATT"] == {"v": 6.0, "max": 6.6, "kind": "battery", "basis": "BT1 4xAA"}
    assert volts["VSENSE"] == {
        "v": 3.0,
        "max": 3.3,
        "kind": "divider",
        "basis": "R1 10k to +BATT, R2 10k to GND",
    }
    assert nv.describe(model, "+BATT", volts) == "4xAA: 6 V, up to 6.6 V"
    assert nv.describe(model, "VSENSE", volts) == "about 3 V, up to 3.3 V (divider: R1 10k to +BATT, R2 10k to GND)"


def test_battery_chemistries_and_edge_cases():
    cases = [
        ("BT1", "2S LiPo", 7.4, 8.4),
        ("BT2", "Li-Ion 3S", 11.1, 12.6),
        ("BT3", "18650", 3.7, 4.2),
        ("BT4", "LTO", 2.4, 2.8),
        ("BT5", "5xLTO", 12.0, 14.0),
        ("BT6", "CR2032", 3.0, 3.3),
        ("BT7", "9V", 9.0, 9.6),
        ("BAT1", "3xAAA", 4.5, 4.95),
    ]
    comps = [(ref, val, "Device", "Battery") for ref, val, _, _ in cases]
    comps += [("BT_UNKNOWN", "LiFePO4", "Device", "Battery"), ("BT_RAIL", "4xAA", "Device", "Battery")]
    nets = [
        ("GND", [(ref, "2", "-", "passive") for ref, _, _, _ in cases] + [("BT_UNKNOWN", "2", "-", "passive"), ("BT_RAIL", "2", "-", "passive")]),
        *[(f"NET_{ref}", [(ref, "1", "+", "passive")]) for ref, _, _, _ in cases],
        ("NET_UNKNOWN", [("BT_UNKNOWN", "1", "+", "passive")]),
        ("+6V", [("BT_RAIL", "1", "+", "passive")]),
    ]
    volts = nv.infer(make_netlist(comps, nets))
    for ref, _, nom, vmax in cases:
        assert volts[f"NET_{ref}"]["v"] == nom
        assert volts[f"NET_{ref}"]["max"] == vmax
        assert volts[f"NET_{ref}"]["kind"] == "battery"
    assert "NET_UNKNOWN" not in volts
    assert volts["+6V"] == {"v": 6.0, "max": None, "kind": "rail", "basis": "net name"}


def test_regulators_from_value_and_lcsc_records():
    model = make_netlist(
        [
            ("U3", "AP7361C-3.3", "Regulator_Linear", "AP7361C-3.3"),
            ("U4", "XC6206P332MR", "Regulator_Linear", "XC6206P332MR"),
            ("U5", "TPS563201", "Regulator_Switching", "TPS563201"),
            ("U6", "LD1117-3V3", "Regulator_Linear", "LD1117-3V3"),
            ("U7", "MCP1700-1.8", "Regulator_Linear", "MCP1700-1.8"),
            ("U8", "LM7805-5V", "Regulator_Linear", "LM7805-5V"),
            ("U9", "AP7361C-3.3", "Regulator_Switching", "AP7361C-3.3"),
        ],
        [
            ("PD_OUT", [("U3", "3", "VOUT", "power_out")]),
            ("OUT4", [("U4", "2", "VOUT", "power_out")]),
            ("OUT5", [("U5", "2", "VOUT", "power_out")]),
            ("OUT6", [("U6", "2", "VO", "passive")]),
            ("OUT7", [("U7", "2", "VOUT", "power_out")]),
            ("OUT8", [("U8", "3", "VOUT", "power_out")]),
            ("SW_NODE", [("U9", "3", "SW", "power_out")]),
        ],
    )
    volts_plain = nv.infer(model)
    assert volts_plain["PD_OUT"] == {"v": 3.3, "max": None, "kind": "regulator", "basis": "U3 AP7361C-3.3 output"}
    assert nv.describe(model, "PD_OUT", volts_plain) == "3.3 V (regulator: U3 AP7361C-3.3 output)"
    assert "OUT4" not in volts_plain
    assert volts_plain["OUT6"]["v"] == 3.3
    assert volts_plain["OUT7"]["v"] == 1.8
    assert volts_plain["OUT8"]["v"] == 5.0
    assert "SW_NODE" not in volts_plain

    records = {
        "U4": {"found": True, "params": {"Output Voltage": "3.3V"}},
        "U5": {"found": True, "params": {"Output Voltage": "0.8V~5V"}},
    }
    volts_rec = nv.infer(model, records=records)
    assert volts_rec["OUT4"] == {"v": 3.3, "max": None, "kind": "regulator", "basis": "U4 XC6206P332MR output"}
    assert "OUT5" not in volts_rec


def test_zero_ohm_and_inductor_shorts():
    model = make_netlist(
        [
            ("R1", "10k", "Device", "R"),
            ("R0", "0R", "Device", "R"),
            ("L1", "10uH", "Device", "L"),
            ("R2", "10k", "Device", "R"),
            ("L2", "4.7uH", "Device", "L"),
            ("SJ1", "SolderJumper_2_Closed", "Jumper", "SolderJumper_2_Closed"),
            ("SJ2", "SolderJumper_2_Open", "Jumper", "SolderJumper_2_Open"),
            ("JP1", "Jumper", "Jumper", "Jumper"),
        ],
        [
            ("+3V3", [("R1", "1", "", "passive"), ("L2", "1", "", "passive"), ("SJ2", "1", "", "passive"), ("JP1", "1", "", "passive")]),
            ("GND", [("R2", "2", "", "passive")]),
            ("N1", [("R1", "2", "", "passive"), ("R0", "1", "", "passive")]),
            ("N2", [("R0", "2", "", "passive"), ("L1", "1", "", "passive")]),
            ("N3", [("L1", "2", "", "passive"), ("R2", "1", "", "passive")]),
            ("FILT", [("L2", "2", "", "passive"), ("SJ1", "1", "", "passive")]),
            ("AUXOUT", [("SJ1", "2", "", "passive")]),
            ("OPEN_J", [("SJ2", "2", "", "passive")]),
            ("UNSURE_J", [("JP1", "2", "", "passive")]),
        ],
    )
    volts = nv.infer(model)
    for net in ("N1", "N2", "N3"):
        assert volts[net]["v"] == 1.65
        assert volts[net]["kind"] == "divider"
    assert volts["FILT"]["v"] == 3.3 and volts["FILT"]["kind"] == "pull"
    assert volts["AUXOUT"]["v"] == 3.3 and volts["AUXOUT"]["kind"] == "pull"
    assert "OPEN_J" not in volts
    assert "UNSURE_J" not in volts


def test_floating_group_and_named_rails_not_overwritten():
    model = make_netlist(
        [
            ("R1", "10k", "Device", "R"),
            ("R2", "10k", "Device", "R"),
            ("U3", "AP7361C-5V", "Regulator_Linear", "AP7361C-5V"),
            ("R3", "10k", "Device", "R"),
        ],
        [
            ("FLOAT_A", [("R1", "1", "", "passive")]),
            ("FLOAT_B", [("R1", "2", "", "passive"), ("R2", "1", "", "passive")]),
            ("FLOAT_C", [("R2", "2", "", "passive")]),
            ("+3V3", [("U3", "3", "VOUT", "power_out"), ("R3", "1", "", "passive")]),
            ("GND", [("R3", "2", "", "passive")]),
        ],
    )
    volts = nv.infer(model)
    assert "FLOAT_A" not in volts and "FLOAT_B" not in volts and "FLOAT_C" not in volts
    assert volts["+3V3"] == {"v": 3.3, "max": None, "kind": "rail", "basis": "net name"}
    assert volts["GND"] == {"v": 0.0, "max": None, "kind": "rail", "basis": "net name"}
    assert nv.describe(model, "+3V3", volts) == ""
    assert nv.describe(model, "NO_SUCH_NET", volts) == ""


def test_basis_caps_at_four_and_large_group_skipped_and_dnp_ignored():
    # Six resistors on one node -> 4 listed + "+2 more"; DNP diode does not block solving.
    comps = [(f"R{i}", "10k", "Device", "R") for i in range(1, 7)]
    comps.append(("D1", "1N4148", "Device", "D", "", {}, True))
    nets = [
        ("+3V3", [(f"R{i}", "1", "", "passive") for i in range(1, 4)]),
        ("GND", [(f"R{i}", "1", "", "passive") for i in range(4, 7)]),
        ("SUM", [(f"R{i}", "2", "", "passive") for i in range(1, 7)] + [("D1", "1", "A", "passive")]),
    ]
    volts = nv.infer(make_netlist(comps, nets))
    assert volts["SUM"]["v"] == 1.65
    assert "+2 more" in volts["SUM"]["basis"]

    # Group with >60 unknown nodes is skipped.
    chain_comps = [(f"R{i}", "1k", "Device", "R") for i in range(1, 63)]
    chain_nets = [("+5V", [("R1", "1", "", "passive")]), ("GND", [("R62", "2", "", "passive")])]
    for i in range(1, 62):
        chain_nets.append((f"N{i}", [(f"R{i}", "2", "", "passive"), (f"R{i + 1}", "1", "", "passive")]))
    chain_volts = nv.infer(make_netlist(chain_comps, chain_nets))
    assert "N1" not in chain_volts and "N30" not in chain_volts


def test_cli_prints_sorted_non_rail_nets(tmp_path, capsys):
    net_text = """(export (version "E")
  (components
    (comp (ref "U3") (value "AP7361C-3.3") (libsource (lib "Reg") (part "AP7361C-3.3") (description "")))
    (comp (ref "R5") (value "10k") (libsource (lib "Device") (part "R") (description "")))
    (comp (ref "R6") (value "10k") (libsource (lib "Device") (part "R") (description "")))
  )
  (nets
    (net (code "1") (name "+3V3") (node (ref "R5") (pin "1") (pinfunction "") (pintype "passive")))
    (net (code "2") (name "GND") (node (ref "R6") (pin "2") (pinfunction "") (pintype "passive")))
    (net (code "3") (name "PD_OUT") (node (ref "U3") (pin "3") (pinfunction "VOUT") (pintype "power_out")))
    (net (code "4") (name "DIV_MID") (node (ref "R5") (pin "2") (pinfunction "") (pintype "passive")) (node (ref "R6") (pin "1") (pinfunction "") (pintype "passive")))
  )
)"""
    path = tmp_path / "board.net"
    path.write_text(net_text, encoding="utf-8")
    rc = nv.main([str(path)])
    assert rc == 0
    lines = capsys.readouterr().out.strip().splitlines()
    assert lines == [
        "DIV_MID: about 1.65 V (divider: R5 10k to +3V3, R6 10k to GND)",
        "PD_OUT: 3.3 V (regulator: U3 AP7361C-3.3 output)",
    ]
