"""Exact logic-level and regulator-output checks, and how the model read takes them in."""

from __future__ import annotations


from hardware_splicer import kicad_level_check as klc
from hardware_splicer.kicad_design_review import parse_netlist


def netlist(comps, nets, libparts=()):
    c = "".join(f'(comp (ref "{r}") (value "{v}") (libsource (lib "{lib}") (part "{part}") (description "")))' for r, v, lib, part in comps)
    lp = "".join(f'(libpart (lib "{lib}") (part "{part}") (pins ' + "".join(f'(pin (num "{n}") (name "{nm}") (type "{t}"))' for n, nm, t in pins) + "))"
                 for lib, part, pins in libparts)
    n = "".join(f'(net (code "{i}") (name "{name}") ' + "".join(f'(node (ref "{r}") (pin "{p}") (pinfunction "{f}") (pintype "{t}"))' for r, p, f, t in nodes) + ")"
                for i, (name, nodes) in enumerate(nets))
    return parse_netlist(f"(export (version \"E\") (components {c}) (libparts {lp}) (nets {n}))")


MCU_PINS = [("1", "VDD", "power_in"), ("2", "VSS", "power_in"), ("3", "PA1", "bidirectional"), ("4", "PA2", "bidirectional"), ("5", "RXD", "input")]
GATE_PINS = [("1", "A", "input"), ("2", "Y", "output"), ("3", "GND", "power_in"), ("4", "B", "input"), ("5", "VCC", "power_in")]


def mixed(gate="74HC14", driver_pin=("3", "PA1", "bidirectional")):
    """An MCU on 3.3 V whose pin drives the input of a logic gate on 5 V."""
    return netlist(
        [("U1", "STM32G0", "MCU", "STM32G0"), ("U2", gate, "74xx", gate)],
        [("+3V3", [("U1", "1", "VDD", "power_in")]), ("+5V", [("U2", "5", "VCC", "power_in")]),
         ("GND", [("U1", "2", "VSS", "power_in"), ("U2", "3", "GND", "power_in")]),
         ("/LED", [("U1", *driver_pin), ("U2", "1", "A", "input")])],
        [("MCU", "STM32G0", MCU_PINS), ("74xx", gate, GATE_PINS)])


def test_a_3v3_output_into_a_5v_cmos_logic_input_is_found_with_its_connections():
    found = klc.check(mixed())
    assert [f["rule"] for f in found] == ["logic_input_high_unreachable"]
    f = found[0]
    assert f["components"] == ["U2", "U1"]
    assert {(c["ref"], c["pin"], c["net"]) for c in f["connections"]} == {("U2", "1", "/LED"), ("U1", "3", "/LED")}
    assert "3.50 V" in f["why"]


def test_a_ttl_input_part_needs_no_more_than_a_3v3_high():
    assert klc.check(mixed(gate="74HCT14")) == []
    assert klc.check(mixed(gate="SN74AHCT1G125")) == []


def test_a_5v_output_into_a_3v3_input_is_found_directly_or_through_one_series_resistor():
    model = netlist(
        [("U1", "CH340C", "Interface", "CH340C"), ("U2", "ESP32-C3", "MCU", "ESP32-C3"), ("R1", "1k", "Device", "R")],
        [("+5V", [("U1", "16", "VCC", "power_in")]), ("+3V3", [("U2", "1", "VDD", "power_in")]),
         ("/TXD", [("U1", "2", "TXD", "output"), ("R1", "1", "", "passive")]),
         ("/RXD0", [("R1", "2", "", "passive"), ("U2", "5", "RXD", "input")])],
        [("Interface", "CH340C", [("2", "TXD", "output"), ("3", "RXD", "input"), ("4", "V3", "passive"), ("5", "UD+", "bidirectional"), ("16", "VCC", "power_in")]),
         ("MCU", "ESP32-C3", MCU_PINS), ("Device", "R", [("1", "~", "passive"), ("2", "~", "passive")])])
    found = klc.check(model)
    assert [f["rule"] for f in found] == ["input_overdriven"]
    assert "through R1 (1k)" in found[0]["message"]
    assert {c["ref"] for c in found[0]["connections"]} == {"U1", "R1", "U2"}


def test_open_drain_analog_and_tolerant_inputs_are_not_overdriven():
    def board(driver_fn, receiver="ESP32-C3"):
        return netlist(
            [("U1", "SENSOR5V", "Sensor", "SENSOR5V"), ("U2", receiver, "MCU", receiver)],
            [("+5V", [("U1", "5", "VCC", "power_in")]), ("+3V3", [("U2", "1", "VDD", "power_in")]),
             ("/SIG", [("U1", "2", driver_fn, "output"), ("U2", "5", "RXD", "input")])],
            [("Sensor", "SENSOR5V", [("1", "GND", "power_in"), ("2", driver_fn, "output"), ("3", "X", "input"), ("4", "Y", "input"), ("5", "VCC", "power_in")]),
             ("MCU", receiver, MCU_PINS)])
    assert len(klc.check(board("OUT1"))) == 1
    assert klc.check(board("~{FAULT}")) == []  # open drain: pulls low only
    assert klc.check(board("STAT")) == [] and klc.check(board("~{CHRG}")) == []  # a charger's status pins
    assert klc.check(board("SDA")) == []
    assert klc.check(board("IPROPI")) == []  # an analog current output
    assert klc.check(board("OUT1", receiver="SN74LVC1G125")) == []  # 5 V tolerant input


def test_a_module_fed_5v_is_read_at_the_3v3_its_own_regulator_makes():
    model = netlist(
        [("RP1", "PicoWModule", "Lib", "PicoWModule"), ("U2", "74HC14", "74xx", "74HC14")],
        [("+5VP", [("RP1", "40", "VBUS_5V", "power_in")]), ("+3V3", [("RP1", "36", "3v3", "bidirectional")]),
         ("+5F", [("U2", "5", "VCC", "power_in")]), ("/BSY", [("RP1", "32", "G27", "bidirectional"), ("U2", "1", "A", "input")])],
        [("Lib", "PicoWModule", [(str(i), f"G{i}", "bidirectional") for i in range(20, 33)] + [("36", "3v3", "bidirectional"), ("40", "VBUS_5V", "power_in")]),
         ("74xx", "74HC14", GATE_PINS)])
    assert klc.supplies(model["components"], model["nets"]) == {"RP1": 3.3, "U2": 5.0}
    assert [f["rule"] for f in klc.check(model)] == ["logic_input_high_unreachable"]


def test_a_module_whose_own_3v3_pin_is_left_open_is_still_read_at_3v3():
    model = netlist(
        [("RP1", "D1Mini", "Lib", "D1Mini"), ("U2", "74HC32", "74xx", "74HC14")],
        [("+5V", [("RP1", "40", "5V", "power_in")]), ("unconnected-(RP1-3V3-Pad36)", [("RP1", "36", "3V3", "power_out+no_connect")]),
         ("+3V3", [("U2", "5", "VCC", "power_in")]), ("/TX", [("RP1", "32", "TX", "output"), ("U2", "1", "A", "input")])],
        [("Lib", "D1Mini", [(str(i), f"G{i}", "bidirectional") for i in range(20, 32)] + [("32", "TX", "output"), ("36", "3V3", "power_out"), ("40", "5V", "power_in")]),
         ("74xx", "74HC14", GATE_PINS)])
    assert klc.supplies(model["components"], model["nets"]) == {"RP1": 3.3, "U2": 3.3}
    assert not [f for f in klc.check(model) if f["rule"] == "input_overdriven"]


def test_a_part_whose_symbol_types_every_pin_passive_is_read_from_its_pin_names():
    pins = [("1", "1A", "passive"), ("2", "GND", "passive"), ("3", "2A", "passive"), ("4", "2Y", "passive"), ("5", "VCC", "passive"), ("6", "1Y", "passive")]
    model = netlist(
        [("U5", "STM32F407", "MCU", "STM32F407"), ("U18", "SN74LVC2G34", "index", "SN74LVC2G34")],
        [("+3V3", [("U5", "1", "VDD", "power_in")]), ("+5V", [("U18", "5", "VCC", "passive")]),
         ("TOP_LIGHT", [("U5", "3", "PA1", "bidirectional"), ("U18", "1", "1A", "passive")])],
        [("MCU", "STM32F407", MCU_PINS), ("index", "SN74LVC2G34", pins)])
    assert [f["rule"] for f in klc.check(model)] == ["logic_input_high_unreachable"]


def test_pins_of_one_pair_of_parts_make_one_finding():
    model = netlist(
        [("U1", "ESP32", "MCU", "ESP32"), ("U4", "74HC05", "74xx", "74HC05")],
        [("+3V3", [("U1", "1", "VDD", "power_in")]), ("+5V", [("U4", "5", "VCC", "power_in")]),
         ("/J1", [("U1", "3", "PA1", "bidirectional"), ("U4", "1", "A", "input")]),
         ("/J2", [("U1", "4", "PA2", "bidirectional"), ("U4", "4", "B", "input")])],
        [("MCU", "ESP32", MCU_PINS), ("74xx", "74HC05", GATE_PINS)])
    found = klc.check(model)
    assert len(found) == 1 and len(found[0]["connections"]) == 4
    assert found[0]["message"].startswith("2 connections:")


def test_an_open_regulator_output_and_an_io_supply_marked_no_connect_are_found():
    pins = [("1", "TXD", "output"), ("3", "VCCIO", "power_in"), ("4", "RXD", "input"), ("5", "GND", "power_in"), ("12", "VCC", "power_in"), ("13", "3V3OUT", "power_out")]
    model = netlist(
        [("U3", "FT231XS", "Interface_USB", "FT231XS")],
        [("+5V", [("U3", "12", "VCC", "power_in")]), ("GND", [("U3", "5", "GND", "power_in")]),
         ("unconnected-(U3-3V3OUT-Pad13)", [("U3", "13", "3V3OUT", "power_out+no_connect")]),
         ("unconnected-(U3-VCCIO-Pad3)", [("U3", "3", "VCCIO", "power_in+no_connect")])],
        [("Interface_USB", "FT231XS", pins)])
    found = {f["rule"]: f for f in klc.check(model)}
    assert set(found) == {"regulator_output_open", "supply_pin_marked_no_connect"}
    assert found["regulator_output_open"]["connections"] == [{"ref": "U3", "pin": "13", "net": "(unconnected)"}]
    assert "marked no-connect" in found["regulator_output_open"]["message"]


def test_a_regulator_output_with_its_capacitor_is_not_found():
    model = netlist(
        [("U3", "FT231XS", "Interface_USB", "FT231XS"), ("C1", "100n", "Device", "C")],
        [("+5V", [("U3", "12", "VCC", "power_in")]), ("Net-(U3-3V3OUT)", [("U3", "13", "3V3OUT", "power_out"), ("C1", "1", "", "passive")])],
        [("Interface_USB", "FT231XS", [("12", "VCC", "power_in"), ("13", "3V3OUT", "power_out"), ("1", "TXD", "output"), ("4", "RXD", "input"), ("5", "GND", "power_in")])])
    assert klc.check(model) == []


def transceiver(dir_net):
    """A 74HCT245 on 5 V whose A1 pin meets a 3.3 V MCU pin; its DIR pin sits on ``dir_net``."""
    pins = [("1", "A->B", "input"), ("2", "A1", "tri_state"), ("10", "GND", "power_in"), ("18", "B1", "tri_state"), ("19", "CE", "input"), ("20", "VCC", "power_in")]
    nets = [("+3V3", [("U1", "1", "VDD", "power_in")]), ("+5V", [("U2", "20", "VCC", "power_in")]), ("GND", [("U2", "10", "GND", "power_in")]),
            ("/LED", [("U2", "2", "A1", "tri_state"), ("U1", "3", "PA1", "bidirectional")])]
    nets = [(n, nodes + ([("U2", "1", "A->B", "input")] if n == dir_net else [])) for n, nodes in nets]
    if dir_net == "/DIR":
        nets.append(("/DIR", [("U2", "1", "A->B", "input"), ("U1", "4", "PA2", "bidirectional")]))
    return netlist([("U1", "STM32G0", "MCU", "STM32G0"), ("U2", "74HCT245", "74xx", "74HCT245")], nets,
                   [("MCU", "STM32G0", MCU_PINS), ("74xx", "74HCT245", pins)])


def test_a_transceiver_tied_to_pass_a_to_b_never_drives_its_a_side():
    assert klc.check(transceiver("+5V")) == []  # DIR high: A is an input
    assert [f["rule"] for f in klc.check(transceiver("GND"))] == ["input_overdriven"]  # DIR low: A drives the MCU at 5 V
    assert [f["rule"] for f in klc.check(transceiver("/DIR"))] == ["input_overdriven"]  # set by firmware: either way


def open_input(value, function="~{SO}", pintype="input+no_connect"):
    return netlist([("U2", value, "CPU", value)],
                   [("+5V", [("U2", "8", "VCC", "power_in")]), ("GND", [("U2", "1", "VSS", "power_in")]),
                    (f"unconnected-(U2-{function}-Pad38)", [("U2", "38", function, pintype)])],
                   [("CPU", value, [("1", "VSS", "power_in"), ("2", "RDY", "input"), ("4", "~{IRQ}", "input"), ("8", "VCC", "power_in"), ("38", function, "input")])])


def test_an_open_input_of_a_part_without_internal_pulls_is_found_even_when_marked_no_connect():
    found = klc.check(open_input("R6502"))
    assert [f["rule"] for f in found] == ["input_left_open"]
    assert "marked no-connect" in found[0]["message"]
    assert found[0]["connections"] == [{"ref": "U2", "pin": "38", "net": "(unconnected)"}]
    assert [f["rule"] for f in klc.check(open_input("74HC165", "DS", "input"))] == ["input_left_open"]


def test_open_inputs_of_parts_with_pulls_or_of_bipolar_ttl_or_named_no_connect_are_not_found():
    assert klc.check(open_input("STM32G0")) == []  # an MCU's pins have configurable pulls
    assert klc.check(open_input("74LS161", "D0")) == []  # bipolar TTL floats high
    assert klc.check(open_input("R6502", "NC")) == []


def test_a_part_whose_io_supply_is_on_an_unnamed_net_is_not_given_its_core_supply():
    # icepi-zero, seventh blind set: an FT231X on +5V with VCCIO on its own 3V3OUT drives the FPGA at 3.3 V, not 5 V.
    pins = [("1", "TXD", "output"), ("12", "VCC", "power_in"), ("20", "VCCIO", "power_in"), ("13", "3V3OUT", "power_out"), ("3", "GND", "power_in")]
    model = netlist(
        [("U6", "FT231XQ", "Interface_USB", "FT231XQ"), ("U1", "ESP32-C3", "MCU", "ESP32-C3")],
        [("+5V", [("U6", "12", "VCC", "power_in")]), ("+3V3", [("U1", "1", "VDD", "power_in")]),
         ("Net-(U6-3V3OUT)", [("U6", "13", "3V3OUT", "power_out"), ("U6", "20", "VCCIO", "power_in")]),
         ("/RXD", [("U6", "1", "TXD", "output"), ("U1", "5", "RXD", "input")])],
        [("Interface_USB", "FT231XQ", pins), ("MCU", "ESP32-C3", MCU_PINS)])
    assert "U6" not in klc.supplies(model["components"], model["nets"])
    assert klc.check(model) == []


TWO_PINS = [("1", "~", "passive"), ("2", "~", "passive")]
CH340C_PINS = [("2", "TXD", "output"), ("3", "RXD", "input"), ("4", "V3", "passive"), ("5", "UD+", "bidirectional"), ("16", "VCC", "power_in")]


def overdrive_chain(passives, divider_on=None):
    """A 5 V CH340C output reaching a 3.3 V ESP32-C3 input through ``passives``; optional divider resistor to GND on ``divider_on``."""
    comps = [("U1", "CH340C", "Interface", "CH340C"), ("U2", "ESP32-C3", "MCU", "ESP32-C3"), *passives]
    if divider_on is not None:
        comps.append(("R_DIV", "20k", "Device", "R"))
    libparts = {("Interface", "CH340C"): CH340C_PINS, ("MCU", "ESP32-C3"): MCU_PINS, ("Device", "R"): TWO_PINS}
    for _ref, _val, lib, part in passives:
        libparts[(lib, part)] = TWO_PINS
    chain_nets = ["/TXD"] + [f"/N{i}" for i in range(1, len(passives))] + ["/RXD0"]
    net_nodes = {name: [] for name in chain_nets}
    net_nodes["/TXD"].append(("U1", "2", "TXD", "output"))
    for i, (ref, _val, _lib, _part) in enumerate(passives):
        net_nodes[chain_nets[i]].append((ref, "1", "", "passive"))
        net_nodes[chain_nets[i + 1]].append((ref, "2", "", "passive"))
    net_nodes["/RXD0"].append(("U2", "5", "RXD", "input"))
    gnd_nodes = [("U2", "2", "VSS", "power_in")]
    if divider_on is not None:
        net_nodes[divider_on].append(("R_DIV", "1", "", "passive"))
        gnd_nodes.append(("R_DIV", "2", "", "passive"))
    nets = [("+5V", [("U1", "16", "VCC", "power_in")]), ("+3V3", [("U2", "1", "VDD", "power_in")]), ("GND", gnd_nodes), *net_nodes.items()]
    return netlist(comps, nets, [(lib, part, pins) for (lib, part), pins in libparts.items()])


def test_overdrive_through_ferrite_bead_and_resistor_is_found_and_names_both():
    model = overdrive_chain([("FB1", "600R", "Device", "FerriteBead"), ("R1", "1k", "Device", "R")])
    found = klc.check(model)
    assert [f["rule"] for f in found] == ["input_overdriven"]
    f = found[0]
    assert "through FB1 (600R) and R1 (1k) from net /TXD to /RXD0" in f["message"]
    assert "limits the clamp current" in f["why"]
    assert f["components"] == ["U1", "U2", "FB1", "R1"]
    assert {(c["ref"], c["pin"], c["net"]) for c in f["connections"]} == {
        ("U1", "2", "/TXD"), ("FB1", "1", "/TXD"), ("R1", "1", "/N1"), ("U2", "5", "/RXD0")}

    bead_only = klc.check(overdrive_chain([("FB1", "600R", "Device", "FerriteBead")]))
    assert [x["rule"] for x in bead_only] == ["input_overdriven"]
    assert "through FB1 (600R)" in bead_only[0]["message"]
    assert "limits the clamp current" not in bead_only[0]["why"]


def test_a_capacitor_on_the_path_stops_the_walk():
    assert klc.check(overdrive_chain([("C1", "100n", "Device", "C")])) == []
    assert klc.check(overdrive_chain([("R1", "1k", "Device", "R"), ("C1", "100n", "Device", "C")])) == []


def test_a_divider_resistor_to_gnd_on_an_intermediate_net_stops_the_walk():
    assert klc.check(overdrive_chain([("R1", "10k", "Device", "R"), ("FB1", "600R", "Device", "FerriteBead")], divider_on="/N1")) == []
    assert klc.check(overdrive_chain([("R1", "10k", "Device", "R")], divider_on="/RXD0")) == []


def test_walk_follows_three_hops_and_stops_before_a_fourth():
    three = klc.check(overdrive_chain([("R1", "33R", "Device", "R"), ("FB1", "600R", "Device", "FerriteBead"), ("JP1", "", "Jumper", "Jumper_2_Open")]))
    assert [f["rule"] for f in three] == ["input_overdriven"]
    assert "through R1 (33R), FB1 (600R) and JP1 from net /TXD to /RXD0" in three[0]["message"]

    four = klc.check(overdrive_chain([
        ("R1", "33R", "Device", "R"), ("FB1", "600R", "Device", "FerriteBead"),
        ("JP1", "", "Jumper", "Jumper_2_Open"), ("R2", "33R", "Device", "R")]))
    assert four == []


def test_logic_input_high_unreachable_through_a_series_resistor_is_found():
    model = netlist(
        [("U1", "STM32G0", "MCU", "STM32G0"), ("U2", "74HC14", "74xx", "74HC14"), ("R1", "33R", "Device", "R")],
        [("+3V3", [("U1", "1", "VDD", "power_in")]), ("+5V", [("U2", "5", "VCC", "power_in")]),
         ("GND", [("U1", "2", "VSS", "power_in"), ("U2", "3", "GND", "power_in")]),
         ("/LED", [("U1", "3", "PA1", "bidirectional"), ("R1", "1", "", "passive")]),
         ("/LED_GATE", [("R1", "2", "", "passive"), ("U2", "1", "A", "input")])],
        [("MCU", "STM32G0", MCU_PINS), ("74xx", "74HC14", GATE_PINS), ("Device", "R", TWO_PINS)])
    found = klc.check(model)
    assert [f["rule"] for f in found] == ["logic_input_high_unreachable"]
    f = found[0]
    assert "through R1 (33R) from net /LED to /LED_GATE" in f["message"]
    assert f["components"] == ["U2", "U1", "R1"]
    assert {(c["ref"], c["pin"], c["net"]) for c in f["connections"]} == {
        ("U2", "1", "/LED_GATE"), ("R1", "1", "/LED"), ("U1", "3", "/LED")}


def test_logic_input_high_unreachable_is_not_stopped_by_a_pulldown_resistor():
    model = netlist(
        [("U1", "STM32G0", "MCU", "STM32G0"), ("U2", "74HC14", "74xx", "74HC14"),
         ("R1", "1k", "Device", "R"), ("R2", "10k", "Device", "R")],
        [("+3V3", [("U1", "1", "VDD", "power_in")]), ("+5V", [("U2", "5", "VCC", "power_in")]),
         ("GND", [("U1", "2", "VSS", "power_in"), ("U2", "3", "GND", "power_in"), ("R2", "2", "", "passive")]),
         ("/DRV", [("U1", "3", "PA1", "bidirectional"), ("R1", "1", "", "passive")]),
         ("/SIG", [("R1", "2", "", "passive"), ("R2", "1", "", "passive"), ("U2", "1", "A", "input")])],
        [("MCU", "STM32G0", MCU_PINS), ("74xx", "74HC14", GATE_PINS), ("Device", "R", TWO_PINS)])
    found = klc.check(model)
    assert [f["rule"] for f in found] == ["logic_input_high_unreachable"]
    assert "through R1 (1k) from net /DRV to /SIG" in found[0]["message"]


def test_pulldown_after_non_resistive_hops_does_not_act_as_a_divider():
    for hop in [("FB1", "600R", "Device", "FerriteBead"), ("R1", "0R", "Device", "R"), ("JP1", "", "Jumper", "Jumper_2_Open")]:
        found = klc.check(overdrive_chain([hop], divider_on="/RXD0"))
        assert [f["rule"] for f in found] == ["input_overdriven"]
        assert "limits the clamp current" not in found[0]["why"]

    # A pull-down before any real series resistor does not divide the level before a downstream series resistor either.
    before_r = klc.check(overdrive_chain([("FB1", "600R", "Device", "FerriteBead"), ("R1", "1k", "Device", "R")], divider_on="/N1"))
    assert [f["rule"] for f in before_r] == ["input_overdriven"]
    assert "limits the clamp current" in before_r[0]["why"]

    # Once a real series resistor has been crossed, a pull-down downstream divides the level and stops the walk.
    assert klc.check(overdrive_chain([("FB1", "600R", "Device", "FerriteBead"), ("R1", "1k", "Device", "R")], divider_on="/RXD0")) == []
    assert klc.check(overdrive_chain([("R1", "1k", "Device", "R"), ("FB1", "600R", "Device", "FerriteBead")], divider_on="/RXD0")) == []


def test_zero_ohm_fallback_ignores_non_resistor_parts_whose_value_is_zero():
    for ref, lib, part in [
        ("J1", "Connector", "Conn_01x02"),
        ("P1", "Connector", "PinHeader_1x02"),
        ("CN1", "Connector", "Conn_01x02"),
        ("SW1", "Switch", "SW_SPST"),
        ("BT1", "Device", "Battery_Cell"),
    ]:
        assert klc.check(overdrive_chain([(ref, "0", lib, part)])) == []

    # A resistor-like or net-tie ref with a zero-ohm value in a custom symbol still passes DC.
    assert [f["rule"] for f in klc.check(overdrive_chain([("R1", "R_0R", "Custom", "ZeroLink")]))] == ["input_overdriven"]
    assert [f["rule"] for f in klc.check(overdrive_chain([("NT1", "0", "Custom", "Tie")]))] == ["input_overdriven"]


def test_zero_ohm_resistor_does_not_add_clamp_current_note():
    for val in ("0", "0R", "0.0", "0Ω", "0 ohm"):
        found = klc.check(overdrive_chain([("R1", val, "Device", "R")]))
        assert [f["rule"] for f in found] == ["input_overdriven"]
        assert f"through R1 ({val})" in found[0]["message"]
        assert "limits the clamp current" not in found[0]["why"]

    with_real = klc.check(overdrive_chain([("R1", "0R", "Device", "R"), ("R2", "33R", "Device", "R")]))
    assert [f["rule"] for f in with_real] == ["input_overdriven"]
    assert "limits the clamp current" in with_real[0]["why"]


def test_usbc_cc1_and_cc2_shorted_together_is_flagged_while_separate_cc_nets_pass():
    usbc_pins = [("A5", "CC1", "passive"), ("B5", "CC2", "passive"), ("A4", "VBUS", "power_out"), ("A1", "GND", "power_in")]
    shorted = netlist(
        [("J1", "USB_C_Receptacle_USB2.0", "Connector", "USB_C_Receptacle_USB2.0"), ("R1", "5.1k", "Device", "R")],
        [("CC_SHARED", [("J1", "A5", "CC1", "passive"), ("J1", "B5", "CC2", "passive"), ("R1", "1", "", "passive")]),
         ("GND", [("J1", "A1", "GND", "power_in"), ("R1", "2", "", "passive")])],
        [("Connector", "USB_C_Receptacle_USB2.0", usbc_pins), ("Device", "R", TWO_PINS)],
    )
    found = klc.check(shorted)
    assert [f["rule"] for f in found] == ["usb_c_cc_shorted_together"]
    assert found[0]["components"] == ["J1"]
    assert {(c["pin"], c["net"]) for c in found[0]["connections"]} == {("A5", "CC_SHARED"), ("B5", "CC_SHARED")}

    separate = netlist(
        [("J1", "USB_C_Receptacle_USB2.0", "Connector", "USB_C_Receptacle_USB2.0"),
         ("R1", "5.1k", "Device", "R"), ("R2", "5.1k", "Device", "R")],
        [("CC1", [("J1", "A5", "CC1", "passive"), ("R1", "1", "", "passive")]),
         ("CC2", [("J1", "B5", "CC2", "passive"), ("R2", "1", "", "passive")]),
         ("GND", [("J1", "A1", "GND", "power_in"), ("R1", "2", "", "passive"), ("R2", "2", "", "passive")])],
        [("Connector", "USB_C_Receptacle_USB2.0", usbc_pins), ("Device", "R", TWO_PINS)],
    )
    assert klc.check(separate) == []


def test_txb_push_pull_translator_on_i2c_is_flagged_while_txs_and_spi_pass():
    tx_pins = [("1", "A1", "bidirectional"), ("2", "VCCA", "power_in"), ("3", "A2", "bidirectional"),
               ("10", "GND", "power_in"), ("18", "B2", "bidirectional"), ("19", "VCCB", "power_in"), ("20", "B1", "bidirectional")]

    def translator_board(part_val, net1, net2):
        return netlist(
            [("U1", part_val, "Logic_LevelTranslator", part_val), ("U2", "STM32G0", "MCU", "STM32G0")],
            [("+3V3", [("U1", "2", "VCCA", "power_in"), ("U2", "1", "VDD", "power_in")]),
             ("+5V", [("U1", "19", "VCCB", "power_in")]),
             ("GND", [("U1", "10", "GND", "power_in"), ("U2", "2", "VSS", "power_in")]),
             (net1, [("U1", "1", "A1", "bidirectional"), ("U2", "3", "PA1", "bidirectional")]),
             (net2, [("U1", "3", "A2", "bidirectional"), ("U2", "4", "PA2", "bidirectional")])],
            [("Logic_LevelTranslator", part_val, tx_pins), ("MCU", "STM32G0", MCU_PINS)],
        )

    found = klc.check(translator_board("TXB0108PWR", "/UEXT_SDA", "/UEXT_SCL"))
    assert [f["rule"] for f in found] == ["txb_translator_on_i2c"]
    assert found[0]["components"] == ["U1"]
    assert len(found[0]["connections"]) == 2

    # Open-drain-safe TXS0108 and push-pull SPI on TXB0108 must not trigger.
    assert klc.check(translator_board("TXS0108EPWR", "/UEXT_SDA", "/UEXT_SCL")) == []
    assert klc.check(translator_board("TXB0108PWR", "/SPI_MOSI", "/SPI_SCK")) == []



def test_txb_translator_on_an_spi_display_clock_named_scl_is_not_flagged():
    """KartiLabs/sage (104d9a2e): a TXB0104 channel drives an e-paper connector pin named SPI_SCL on net EPDF_CLK.
    That is an SPI clock. One line named like I2C is not a bus, and a name that says SPI is not I2C."""
    tx_pins = [("1", "A1", "bidirectional"), ("2", "VCCA", "power_in"), ("3", "A2", "bidirectional"),
               ("10", "GND", "power_in"), ("18", "B2", "bidirectional"), ("19", "VCCB", "power_in"), ("20", "B1", "bidirectional")]
    conn_pins = [("41", "SPI_SCL", "passive"), ("42", "SPI_SDA", "passive"), ("1", "GND", "passive")]

    def board(clock_pin, data_pin):
        return netlist(
            [("U4", "TXB0104", "Logic_LevelTranslator", "TXB0104PW"), ("J1", "EPD", "Connector", "EPD")],
            [("+3V3", [("U4", "2", "VCCA", "power_in")]), ("+5V", [("U4", "19", "VCCB", "power_in")]),
             ("GND", [("U4", "10", "GND", "power_in"), ("J1", "1", "GND", "passive")]),
             ("/EPDF_CLK", [("U4", "20", "B1", "bidirectional"), ("J1", "41", clock_pin, "passive")]),
             ("/EPDF_DIN", [("U4", "18", "B2", "bidirectional"), ("J1", "42", data_pin, "passive")])],
            [("Logic_LevelTranslator", "TXB0104PW", tx_pins), ("Connector", "EPD", conn_pins)],
        )

    assert klc.check(board("SPI_SCL", "SPI_SDA")) == []
    assert klc.check(board("SCL", "MOSI")) == [], "a lone SCL beside a non-I2C data line is not an I2C bus"
    assert [f["rule"] for f in klc.check(board("SCL", "SDA"))] == ["txb_translator_on_i2c"]
