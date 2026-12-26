"""What each component of a circuit is for, from the connections alone: true on a whole board, and silent where they do not settle it."""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from hardware_splicer import builds, circuit_explain as ce

HERB = json.loads((Path(__file__).parent / "data" / "circuit_herb_board.json").read_text(encoding="utf-8"))


def circuit(parts: dict[str, tuple], nets: dict[str, str]) -> dict:
    """{ref: (value, library part, description)} and {net: "R1.1 U1.3:VIN U1.4:SW:power_out"}, as the netlist reader gives them."""
    comps = {r: dict(zip(("value", "part", "description"), (*v, "", ""))) | {"lib": "", "footprint": "", "fields": {}, "not_fitted": False, "pins": []} for r, v in parts.items()}
    out = {}
    for net, ends in nets.items():
        out[net] = [dict(zip(("ref", "pin", "function", "type"), (*e.split(".", 1)[0:1], *(e.split(".", 1)[1].split(":") + ["", ""])[:3]))) for e in ends.split()]
    return {"components": comps, "nets": out}


def does(model: dict, *refs: str) -> list[str | None]:
    got = {p["ref"]: p["does"] for p in ce.explain(model)["parts"]}
    return [got.get(r) for r in refs]


R, C, NMOS, PMOS, LED = "R", "C", "Q_NMOS_GSD", "Q_PMOS_GSD", "LED"


def test_a_whole_board_is_told_with_nothing_left_out():
    got = ce.explain(HERB)
    assert got["not_told"] == [] and len(got["parts"]) == 56
    said = {p["ref"]: p["does"] for p in got["parts"]}
    assert said["Q2"] == "Switches J2 (PUMP) on when U2 sets PB0 high"
    assert said["U1"] == "Makes +5V out of +12V"
    assert said["Q1"].startswith("Guards against a supply plugged in the wrong way round")
    assert said["D2"].startswith("Protects Q2: gives the current of J2 (PUMP) a way out")
    assert "reads it on PD6" in said["SW1"]  # the button is marked RESET, and does not go to the reset pin
    assert said["U2"] == "Runs the program: reads J5 (HIGH_SW), J6 (DRY_SW), J7 (OVF_SW), SW1 (RESET) and J4 (LOW_SW) and works J2 (PUMP), J3 (BUZZER) and LED1"
    wire = {n["name"]: n["says"] for n in got["nets"]}
    assert wire["FILL_DRV"] == "Carries the command of U2 (PB0) to Q2, which switches J2 (PUMP) on"
    assert wire["HIGH_SW"] == "Tells U2 (PD3) about J5 (HIGH_SW): high while it is open, low while it is closed to ground"
    assert wire["SCK"] == "Carries the command of U2 (PB5) to the light LED1" and wire["Q2_G"] == "The gate of Q2: what stands here switches it"
    assert [(s["by"], ce.short(s["net"])) for s in got["way"]] == [("J1", "VIN_RAW"), ("F1", "VIN_FUSED"), ("Q1", "+12V"), ("U1", "+5V")]
    assert [b["name"] for b in got["blocks"]][:3] == ["Power in", "Makes +5V", "Controller"]
    assert got["about"] == ["U2 (ATMEGA328P-AU) runs the program: it " + said["U2"].split(": ")[1] + ".", "The power comes in at J1 (12V_IN).", "U1 makes +5V out of +12V."]
    assert max(len(x) for r, x in said.items() if r != "U2") < 90


def test_a_pull_to_ground_switches_a_p_channel_on_and_keeps_an_n_channel_off():
    model = circuit({"Q1": ("AO3401", PMOS, "P-Channel"), "Q2": ("AO3400", NMOS, "N-Channel"), "R1": ("10k", R), "R2": ("10k", R), "U1": ("ATtiny85", "MCU", ""), "J1": ("LAMP", "Conn", "connector")},
                    {"+5V": "Q1.2:S J1.1", "OUT": "Q1.3:D", "G1": "Q1.1:G R1.1", "GND": "R1.2 R2.2 Q2.2:S U1.4:GND", "G2": "Q2.1:G R2.1 U1.5:PB0", "LOW": "Q2.3:D J1.2"})
    assert does(model, "R1", "R2") == ["Keeps Q1 on until something pulls its gate up", "Keeps Q2 off until U1 switches it on"]


def test_a_converter_is_told_by_which_way_it_works():
    down = circuit({"U1": ("AP1", "Buck", "buck converter"), "L1": ("4.7uH", "L"), "C1": ("22uF", C)}, {"+12V": "U1.1:VIN", "Net-(U1-SW)": "U1.2:SW L1.1", "+5V": "L1.2 C1.1 U1.3:FB", "GND": "U1.4:GND C1.2"})
    up = circuit({"U1": ("MT3608", "Boost", "step-up converter"), "L1": ("22uH", "L"), "D1": ("SS34", "D_Schottky", "Schottky diode"), "C1": ("22uF", C)}, {"+3V7": "U1.1:IN L1.1", "Net-(D1-A)": "U1.2:SW L1.2 D1.2:A", "+12V": "D1.1:K C1.1", "GND": "U1.4:GND C1.2"})
    both = circuit({"U1": ("BB1", "BuckBoost", "converter"), "L1": ("1uH", "L")}, {"+3V7": "U1.1:VIN", "A": "U1.2:LX1 L1.1", "B": "U1.3:LX2 L1.2", "GND": "U1.4:GND"})
    assert does(down, "U1", "L1") == ["Makes +5V out of +12V", "The store of the switching converter U1: smooths its fast switching into +5V"]
    assert does(up, "U1", "L1", "D1") == ["Makes +12V out of +3V7", "The store of the switching converter U1: lifts +3V7 to +12V", "Passes each push of the coil L1 on to +12V, and lets nothing back"]
    assert does(both, "L1") == ["The store of the switching converter U1: it steps up and down"]


def test_a_resistor_that_sets_or_measures_or_stands_in_a_line_is_not_a_pull():
    model = circuit({"U1": ("TPS1", "Conv", "converter"), "U2": ("RAM", "RAM", "memory"), "U3": ("ATtiny85", "", ""), "R1": ("100k", R), "R2": ("22R", R), "R3": ("0.1", R), "R4": ("10k", R), "R5": ("10k", R), "J1": ("USB_C_Receptacle", "USB_C_Receptacle", ""), "R6": ("5.1k", R)},
                    {"GND": "R1.2 U1.4:GND R5.2 R6.2 J1.9:GND", "ILIM": "U1.3:ILIM R1.1", "A2": "U3.1:PB1 R2.1", "A2T": "R2.2 U2.1:A2", "+12V": "R3.1 U1.1:VIN", "+12V_OUT": "R3.2 R4.1", "Net-(U3-PB3)": "R4.2 R5.1 U3.2:PB3", "CC1": "J1.1:CC1 R6.1"})
    assert does(model, "R1", "R2", "R3", "R5", "R6") == ["Sets how much current U1 allows (pin ILIM)", "In line between A2 and A2T", "Feeds +12V_OUT from +12V; it is small enough to measure the current by",
                                                         "With R4 brings +12V_OUT down for U3 (PB3)", "Asks the supply at J1 (USB_C_Receptacle) for 5 V"]


def test_a_simulators_net_0_is_ground():
    model = circuit({"J1": ("12V", "Conn_01x02"), "Q1": ("2N2222", "NPN"), "R1": ("10k", R), "C1": ("1u", C)}, {"/VIN": "Q1.2:B R1.1 C1.1", "0": "R1.2 J1.2 C1.2 Q1.3:E", "+12V": "J1.1 Q1.1:C"})
    assert "0 high" not in str(does(model, "R1")) and "0 at" not in str(does(model, "R1"))
    assert next(n["kind"] for n in ce.explain(model)["nets"] if n["net"] == "0") == "ground"


def test_what_two_readers_found_wrong_stays_right():
    model = circuit({"U6": ("INA128", "", "amplifier"), "R31": ("3.6k", R), "TH1": ("10k", "Thermistor_NTC"), "U1": ("ATtiny85", "", ""), "U2": ("IP5328", "", "power bank chip"), "L1": ("2.2uH", "L"), "BT1": ("18650", "Battery", ""), "D1": ("1N4148", "D", "diode"), "R5": ("1k", R)},
                    {"Net-(R31-Pad1)": "R31.1 U6.1:RG1", "Net-(R31-Pad2)": "R31.2 U6.8:RG2", "T": "TH1.1 U1.2:PB1", "GND": "TH1.2 BT1.2 U1.4:GND U2.9:GND", "VBAT": "BT1.1 L1.1", "Net-(L1-Pad2)": "L1.2 U2.1:LX", "Net-(U2-VREG)": "U2.2:VREG", "P": "D1.2:A R5.1", "Q": "D1.1:K R5.2"})
    assert does(model, "R31", "TH1", "L1", "R5") == ["Sets how strongly U6 amplifies (pins RG1 and RG2)", "Feels the heat: its resistance changes with it; U1 reads it on PB1", "The store of the switching converter U2", "Lies across D1"]


def test_an_outlet_is_not_where_the_power_comes_in_and_a_selector_called_9v_is_no_supply():
    model = circuit({"J1": ("USB_C_PD_IN", "USB_C_Receptacle", ""), "J2": ("VOUT_TERM", "Conn_01x02", "connector"), "Q1": ("FDS1", PMOS, "P-Channel"), "Q2": ("FDS2", PMOS, "P-Channel"), "U1": ("CYPD3177", "", "USB PD sink"), "SW1": ("VSEL", "SW_DIP", ""), "R4": ("51k", R)},
                    {"VBUS": "J1.1:VBUS Q1.3:D U1.1:VBUS_IN", "MID": "Q1.2:S Q2.2:S", "VOUT": "Q2.3:D J2.1", "GND": "J1.9:GND J2.2 U1.9:GND", "G": "Q1.1:G Q2.1:G U1.5:FET_CTRL", "SEL_9V": "SW1.1 R4.1", "VBUS_MAX": "R4.2 U1.2:VBUS_MAX"})
    got = ce.explain(model)
    assert [(s["by"], s["net"]) for s in got["way"]] == [("J1", "VBUS"), ("Q1", "MID"), ("Q2", "VOUT")]
    assert {n["net"]: n["kind"] for n in got["nets"]}["SEL_9V"] == "signal" and does(model, "R4") == ["In line between SEL_9V and VBUS_MAX"]


def test_a_clamp_to_a_supply_does_not_feed_it_and_a_clock_module_is_no_crystal():
    model = circuit({"U1": ("ATtiny85", "", ""), "D1": ("1N4148", "D", "diode"), "X1": ("16MHz", "Osc", "crystal"), "C1": ("100n", C), "R1": ("1M", R), "U2": ("ATA6561", "", "CAN transceiver with microcontroller interface")},
                    {"+5V": "U1.1:VCC:power_in D1.1:K X1.4:VCC C1.1", "IN": "D1.2:A U1.2:PB1 R1.1", "GND": "R1.2 C1.2 X1.2:GND U1.4:GND", "CLK": "X1.3:OUT U1.3:PB3", "TX": "U2.1:TXD U1.5:PB4"})
    got = ce.explain(model)
    kind = {p["ref"]: p["kind"] for p in got["parts"]}
    assert (kind["X1"], kind["U2"], next(n for n in got["nets"] if n["net"] == "IN")["kind"]) == ("clock", "chip", "signal")
    assert does(model, "D1", "X1", "C1") == ["Keeps IN from rising above +5V", "Gives U1 the beat (16MHz)", "Takes short spikes off +5V"]


def test_where_several_sockets_look_alike_it_is_not_said_where_the_power_comes_in():
    model = circuit({"J1": ("USB1", "USB_A", ""), "J2": ("USB2", "USB_A", ""), "U1": ("AMS1117-3.3", "LDO", "regulator")}, {"+5V": "J1.1:VBUS J2.1:VBUS U1.3:VI", "GND": "J1.4 J2.4 U1.1:GND", "+3V3": "U1.2:VO"})
    assert ce.explain(model)["way"] == [] and does(model, "U1") == ["Makes +3V3 out of +5V"]


def test_a_table_that_a_builder_wires_by_is_a_circuit_too():
    parts = [{"part_number": "AOD409", "item": "P-channel MOSFET AOD409"}, {"part_number": "RH-2A", "item": "Thermal fuse 95 C"}, {"part_number": "1N5822", "item": "Schottky diode 1N5822"}, {"part_number": "1N4744A", "item": "Zener diode 15 V"}]
    rows = [{"from": "J1 centre pin", "to": "F1 end terminal", "net": "JACK+"}, {"from": "F1 side terminal", "to": "Q1 drain (metal tab)", "net": "F1OUT"}, {"from": "Q1 source (leg 3)", "to": "DZ1 striped end", "net": "12V"}, {"from": "DZ1 striped end", "to": "D1 plain end", "net": "12V"},
            {"from": "Q1 gate (leg 1)", "to": "DZ1 plain end"}, {"from": "Q1 gate (leg 1)", "to": "R2 10k top"}, {"from": "R2 10k bottom", "to": "GND"}, {"from": "J1 sleeve", "to": "GND"}, {"from": "C2 to C4 bottoms", "to": "GND"}, {"from": "D1 striped end", "to": "K1 COM"}, {"from": "K1 NO", "to": "OUT red post"}, {"from": "OUT black post", "to": "GND"}]
    model, volts = ce.model_of_wiring(parts, rows)
    assert {"C2", "C3", "C4", "OUT posts"} <= set(model["components"]) and model["components"]["Q1"]["value"] == "AOD409"
    said = {p["ref"]: p["does"] for p in ce.explain(model, volts)["parts"]}
    assert said["Q1"].startswith("Guards against") and said["F1"].startswith("Cuts the current from J1") and said["R2"] == "Keeps Q1 on until something pulls its gate up"
    assert said["K1"].startswith("Joins ") and said["K1"].endswith("while its relay is on")


def test_a_board_without_its_schematic_still_tells_its_circuit(tmp_path):
    pads = lambda ref, value, fp, rows: f'(footprint "{fp}" (layer "F.Cu") (at 1 1) (property "Reference" "{ref}") (property "Value" "{value}") ' + " ".join(f'(pad "{n}" smd rect (at 0 0) (net {k} "{net}") (pinfunction "{fn}"))' for n, k, net, fn in rows) + ")"  # noqa: E731
    board = tmp_path / "b.kicad_pcb"
    board.write_text("(kicad_pcb " + pads("R1", "1k", "Resistor_SMD:R_0603", [(1, 1, "+5V", ""), (2, 2, "Net-(D1-A)", "")]) + pads("D1", "green", "LED_SMD:LED_0603", [(1, 3, "GND", "K"), (2, 2, "Net-(D1-A)", "A")]) + pads("LOGO1", "Logo", "x:Logo", []) + ")", encoding="utf-8")
    got = ce.of_board(board)
    assert got["from"] == "board" and {p["ref"]: p["does"] for p in got["parts"]} == {"R1": "Limits the current through D1", "D1": "Lights up while +5V is on", "LOGO1": None}
    assert got["not_told"] == [] and all("LOGO1" not in b["parts"] for b in got["blocks"])


# -- what a wire is called

def test_a_wire_without_a_name_gets_one_a_person_can_follow_and_never_twice_the_same():
    model = circuit({"J1": ("DC_IN", "Conn", "connector"), "D1": ("SS34", "D_Schottky", "diode"), "U1": ("AMS1117", "LDO", "regulator"), "Q1": ("AO3400", NMOS, "N-Channel"), "U2": ("ATtiny85", "", ""), "R1": ("220", R), "R2": ("10k", R), "R3": ("10k", R), "Y1": ("16MHz", "Crystal", "crystal")},
                    {"+12V": "J1.1 D1.2:A", "Net-(D1-K)": "D1.1:K U1.3:VI", "GND": "J1.2 U1.1:GND U2.4:GND Q1.2:S R3.2", "Net-(U1-VO)": "U1.2:VO U2.8:VCC:power_in", "Net-(Q1-G)": "Q1.1:G R1.2", "DRV": "R1.1 U2.5:PB0", "Net-(Q1-D)": "Q1.3:D R2.1",
                     "Net-(U2-PB3)": "R2.2 R3.1 U2.2:PB3", "Net-(U2-XTAL1)": "U2.6:XTAL1 Y1.1", "Net-(U2-XTAL2)": "U2.7:XTAL2 Y1.2", "N$7": "U2.3:PB4 U2.9:NC"})
    name = {n["net"]: n["name"] for n in ce.explain(model)["nets"]}
    assert name == {"+12V": "+12V", "Net-(D1-K)": "supply behind D1", "GND": "GND", "Net-(U1-VO)": "supply from U1", "Net-(Q1-G)": "gate of Q1", "DRV": "DRV", "Net-(Q1-D)": "between Q1 and R2", "Net-(U2-PB3)": "between U2, R2 and R3",
                    "Net-(U2-XTAL1)": "between U2 and Y1 (XTAL1)", "Net-(U2-XTAL2)": "between U2 and Y1 (XTAL2)", "N$7": "U2 pins 3 and 9"}
    assert does(model, "U1", "R1", "R3") == ["Makes the supply at U2 out of the supply behind D1", "Carries the command of U2 (PB0) to the gate of Q1", "With R2 passes a part of what comes from Q1 on to U2 (PB3)"]


# -- the kinds that were left untold most often

def test_what_a_chip_speaks_and_with_whom_is_read_from_its_pins():
    model = circuit({"U1": ("ATmega328P", "MCU", ""), "U2": ("TLV493D", "TLV493D", "Low power 3D magnetic sensor, I2C interface, SOT-23-6"), "U3": ("W25Q80", "", "8Mbit SPI Flash, SOIC-8"), "U4": ("LM75B", "MK", "NXP KV30F ARM controller"), "J1": ("SENSOR", "Conn", "connector"), "R1": ("22", R),
                     "U5": ("TJA1051", "", ""), "J2": ("CAN", "Conn", "connector"), "U6": ("INA219", "", "Zero-Drift, Bidirectional Current Monitor (0-26V) With I2C"), "R2": ("0.1", R)},
                    {"SDA": "U1.27:PC4 U2.1:SDA U4.1:SDA U6.1:SDA J1.1", "SCL": "U1.28:PC5 U2.2:SCL U4.2:SCL U6.2:SCL J1.2", "SCK": "U1.19:PB5 R1.1", "Net-(U3-CLK)": "R1.2 U3.6:CLK", "MOSI": "U1.17:PB3 U3.5:DI", "CS": "U1.16:PB2 U3.1:CS", "+5V": "U1.7:VCC:power_in U3.8:VCC:power_in U4.8:VS",
                     "TX": "U1.3:PD1 U5.1:TXD", "RX": "U1.2:PD0 U5.4:RXD", "CANH": "U5.7:CANH J2.1", "CANL": "U5.6:CANL J2.2", "A": "U6.3:IN+ R2.1", "B": "U6.4:IN- R2.2"})
    assert does(model, "U2", "U3", "U4", "U5", "U6") == ["Low power 3D magnetic sensor: speaks with U1 over I2C", "8Mbit SPI Flash: speaks with U1 over SPI", "Speaks with U1 over I2C",  # the library's words of U4 are those of another chip
                                                         "Speaks on the CAN wires at J2 (CAN) and with U1 over a serial line", "Zero-Drift, Bidirectional Current Monitor With I2C: measures the current through R2 and speaks with U1 over I2C"]
    assert does(model, "U1") == ["Runs the program: speaks with U2, U3, U4, U5, U6 and what is plugged in at J1 (SENSOR)"]


def test_a_pin_with_a_whole_list_of_names_does_not_say_what_it_is_used_for():
    model = circuit({"U3": ("CH570Q", "", ""), "J1": ("USB", "Conn", "connector"), "R1": ("1k", R), "Q1": ("AO3400", NMOS, "N-Channel")},
                    {"D-": "U3.1:PA0/UDM/R2/SCL1/SWD J1.1", "D+": "U3.2:PA1/UDP/T2/SDA/SWCLK J1.2", "G": "U3.3:PA7/T4/TMR/RST_ Q1.1:G", "GND": "Q1.2:S", "OUT": "Q1.3:D J1.4"})
    assert "I2C" not in str(does(model, "U3")) and does(model, "Q1") == ["Switches J1 (USB) on when U3 sets PA7 high"]


def test_an_amplifier_is_told_by_what_comes_back_to_its_minus():
    model = circuit({"U1": ("LM358", "LM358", "Dual Operational Amplifiers"), "R1": ("10k", R), "R2": ("1k", R), "R3": ("1.8k", R), "U2": ("ATtiny85", "", ""), "Q1": ("AO3400", NMOS, "N-Channel")},
                    {"MIC": "U1.3:+", "OUT": "U1.1 R1.1", "FB1": "U1.2:- R1.2 R2.1", "GND": "U1.4:V- R2.2", "VBIAS": "U1.5:+ R3.1", "Net-(U1B--)": "U1.6:- U1.7 U2.1:PB1", "+5V": "U1.8:V+ R3.2", "X": "Q1.2:S"} | {"MIC": "U1.3:+ U2.3:PB3"})
    assert does(model, "U1", "R1", "R2") == ["Dual Operational Amplifiers: amplifies MIC and passes on, with more strength, VBIAS", "Sets how strongly U1 amplifies", "Sets how strongly U1 amplifies"]


def test_the_keys_of_a_keyboard_are_one_group():
    model = circuit({"U1": ("RP2040", "", "")} | {f"SW{i}": ("SW_Push", "SW_Push", "Push button switch") for i in range(1, 5)} | {f"D{i}": ("1N4148", "D", "diode") for i in range(1, 5)},
                    {"COL0": "U1.1:GPIO1 SW1.1 SW3.1", "COL1": "U1.2:GPIO2 SW2.1 SW4.1", "ROW0": "U1.3:GPIO3 D1.1:K D2.1:K", "ROW1": "U1.4:GPIO4 D3.1:K D4.1:K"} | {f"Net-(D{i}-A)": f"D{i}.2:A SW{i}.2" for i in range(1, 5)})
    got = ce.explain(model)
    assert does(model, "D1") == ["Keeps SW1 apart from the other keys on ROW0"] and got["about"][0] == "A keyboard of 4 keys."
    assert next(b for b in got["blocks"] if b["name"] == "The keys")["parts"] == ["D1", "D2", "D3", "D4", "SW1", "SW2", "SW3", "SW4"]


def test_a_transistor_on_the_plus_side_and_one_between_two_voltages_are_told():
    model = circuit({"U1": ("ATtiny85", "", ""), "Q1": ("AO3401", PMOS, "P-Channel"), "Q2": ("AO3400", NMOS, "N-Channel"), "Q3": ("DMG2305", PMOS, "P-Channel"), "Q4": ("BSS138", NMOS, "N-Channel"), "J1": ("LAMP", "Conn", "connector"), "BT1": ("LiPo", "Battery", ""), "R1": ("10k", R), "R2": ("10k", R), "R3": ("10k", R), "R4": ("10k", R)},
                    {"+5V": "Q1.2:S R1.1 R2.1", "Net-(Q1-G)": "Q1.1:G Q2.3:D R1.2", "EN": "U1.5:PB0 Q2.1:G", "GND": "Q2.2:S J1.2 BT1.2:- U1.4:GND R4.2", "LAMP+": "Q1.3:D J1.1", "VBUS": "Q3.1:G R4.1 J1.3", "VBAT": "BT1.1:+ Q3.3:D", "VSYS": "Q3.2:S U1.8:VCC:power_in", "SDA_5V": "Q4.3:D R2.2 J1.4", "+3V3": "Q4.1:G R3.1", "SDA": "Q4.2:S R3.2 U1.1:PB5"})
    assert does(model, "Q1", "Q2", "Q3", "Q4") == ["Switches +5V through to LAMP+ when U1 sets PB0 high, through Q2", "Pulls the gate of Q1 to ground when U1 sets PB0 high", "Connects VBAT (3.7 V) to VSYS only while VBUS is off", "Carries a signal between SDA at +3V3 and SDA_5V at +5V"]


def test_solder_bridges_lights_in_a_row_and_colour_lights_are_told():
    model = circuit({"JP1": ("ADDR", "SolderJumper_2_Open", ""), "JP2": ("PWR", "SolderJumper_2_Bridged", ""), "JP3": ("MODE", "SolderJumper_3_Open", ""), "U1": ("ATtiny85", "", ""), "D1": ("white", LED), "D2": ("white", LED), "D3": ("WS2812B", "WS2812B", "RGB LED with integrated controller"), "D4": ("WS2812B", "WS2812B", "RGB LED with integrated controller"), "R1": ("100", R)},
                    {"GND": "JP1.1:A D2.1:K D3.3:VSS D4.3:VSS JP3.3:B", "A0": "JP1.2:B U1.1:PB0", "+5V": "JP2.1:A R1.1 JP3.1:A", "VLED": "JP2.2:B D3.1:VDD D4.1:VDD", "Net-(D1-A)": "R1.2 D1.2:A", "Net-(D1-K)": "D1.1:K D2.2:A", "DATA": "U1.2:PB1 D3.4:DIN", "Net-(D3-DOUT)": "D3.2:DOUT D4.4:DIN", "unconnected-(D4-DOUT)": "D4.2:DOUT", "MODE": "JP3.2:C U1.3:PB2"})
    assert does(model, "JP1", "JP2", "JP3") == ["Joins ground and A0 once it is closed by hand", "Joins +5V and VLED until it is cut or opened", "Set by hand: joins MODE to +5V or to ground"]
    assert does(model, "D1", "D3", "D4") == ["In line with D2: they light together", "A colour light: takes its orders from U1 and passes the rest on to D4", "A colour light: takes its orders from D3"]


# -- faults found in circuits by other people, 26 Dec 2026: each of these was once said

def test_a_light_on_a_supply_is_not_worked_by_a_chip_that_only_hangs_on_that_supply():
    model = circuit({"U1": ("ACS711", "", ""), "D8": ("LED", LED), "R52": ("1k", R), "R20": ("10k", R), "Q8": ("AO3400", NMOS, "N-Channel")},
                    {"+5V": "D8.2:A R20.1 U1.12:VCC:power_in", "FAULT": "R20.2 U1.9:FAULT", "Net-(D8-K)": "D8.1:K R52.2", "GND": "R52.1 U1.5:GND"})
    assert does(model, "D8") == ["Lights up while +5V is on"]


def test_where_two_chips_are_on_a_wire_it_is_not_said_which_of_them_works_the_light():
    model = circuit({"U1": ("RP2040", "", ""), "U9": ("H11L1", "", ""), "D4": ("MIDIIN", LED), "R22": ("1k", R)},
                    {"UART_RX": "D4.1:K U1.7:GPIO5:bidirectional U9.4", "Net-(D4-A)": "D4.2:A R22.2", "+3V3": "R22.1 U1.1:IOVDD:power_in"})
    assert does(model, "D4", "U1") == ["Lights up while UART_RX is low", "Runs the program"]


def test_a_pin_that_gives_a_supply_works_no_light_and_the_minus_of_a_battery_is_no_supply():
    model = circuit({"U1": ("Pico", "", ""), "D2": ("LED", LED), "R4": ("1k", R), "BT1": ("26650 Cell", "Battery_Cell", ""), "U15": ("FS8205A", "", ""), "C47": ("10u", C), "J3": ("LOAD", "Conn", "connector")},
                    {"Net-(U1-3V3)": "U1.36:3V3 R4.1", "Net-(D2-A)": "R4.2 D2.2:A", "GND": "D2.1:K U1.3:GND U15.3 J3.2", "PACKP": "BT1.1:+ C47.1 J3.1", "CELL-": "BT1.2:- C47.2 U15.1"})
    got = ce.explain(model)
    assert does(model, "D2", "BT1") == [None, "Feeds PACKP"] and {n["net"]: n["kind"] for n in got["nets"]}["CELL-"] == "signal"


def test_a_driver_whose_diode_leads_back_to_its_own_input_makes_no_supply():
    model = circuit({"U2": ("AL8843", "", ""), "L2": ("47uH", "L"), "D2": ("D210", "D", "Diode"), "J7": ("LED", "Conn", "connector"), "R9": ("0.1", R)},
                    {"VBUS": "U2.8:VIN R9.1 D2.1:K", "Net-(D2-A)": "U2.5:SW D2.2:A L2.1", "Net-(J7-Pin_2)": "L2.2 J7.2", "Net-(J7-Pin_1)": "J7.1 R9.2 U2.1:SET", "GND": "U2.2:GND"})
    assert does(model, "U2", "L2", "D2") == [None, "The store of the switching converter U2", "Carries the current of the coil L2 on while U2 pauses"]


def test_the_output_pin_of_a_switching_regulator_is_not_yet_the_supply():
    model = circuit({"U6": ("LM2576T-5", "", "Step-Down Voltage Regulator"), "D2": ("1N5822", "D", "Schottky diode"), "L1": ("100uH", "L"), "C1": ("1000uF", C), "J7": ("12V_IN", "Conn", "connector")},
                    {"+12V": "J7.1 U6.1:VIN", "Net-(D2-K)": "U6.2:OUT:power_out D2.1:K L1.1", "GND": "D2.2:A U6.3:GND C1.2 J7.2", "+5V": "L1.2 C1.1 U6.4:FB"})
    assert does(model, "U6", "D2", "L1") == ["Makes +5V out of +12V", "Carries the current of the coil L1 on while U6 pauses", "The store of the switching converter U6: smooths its fast switching into +5V"]
    assert [(x["by"], x["net"]) for x in ce.explain(model)["way"]] == [("J7", "+12V"), ("U6", "+5V")]


def test_a_power_bank_chip_with_several_outputs_does_not_lift_the_battery_to_one_of_them():
    model = circuit({"U1": ("IP5328", "", ""), "L1": ("2.2uH", "L"), "BT1": ("18650", "Battery", ""), "J1": ("A", "USB_A", ""), "J2": ("B", "USB_A", "")},
                    {"VBAT": "BT1.1:+ L1.2 U1.1:BAT", "LX": "L1.1 U1.2:LX", "VOUT1": "U1.3:VOUT1 J1.1", "VOUT2": "U1.4:VOUT2 J2.1", "GND": "BT1.2:- U1.5:GND J1.4 J2.4"})
    assert does(model, "L1") == ["The store of the switching converter U1"] and "Makes VOUT" not in str(does(model, "U1"))


def test_a_sheet_read_without_the_sheets_above_it_is_not_taken_for_a_circuit_with_loose_ends(tmp_path, monkeypatch):
    model = circuit({"R1": ("100", R), "SW1": ("SW_Push", "SW_Push", ""), "J1": ("X", "Conn", "connector"), "R2": ("100", R)}, {"SDA": "R1.1", "ROW": "SW1.1", "Net-(R2-Pad1)": "R2.1", "unconnected-(R2-Pad2)": "R2.2"})
    for ref in ("R1", "SW1", "J1"):  # KiCad knows the second pin, and leaves its wire out of the netlist
        model["components"][ref]["pins"] = [{"num": "1", "name": "", "type": ""}, {"num": "2", "name": "", "type": ""}]
    assert does(model, "R1", "SW1", "J1", "R2") == [None, None, None, "Does nothing as drawn: it is joined to nothing"] and ce.explain(model)["torn"] == ["J1", "R1", "SW1"]
    (tmp_path / "top.kicad_sch").write_text('(kicad_sch (sheet (property "Sheetfile" "power.kicad_sch")))', encoding="utf-8")
    (tmp_path / "power.kicad_sch").write_text("(kicad_sch)", encoding="utf-8")
    read = []
    monkeypatch.setattr(ce, "of_schematic", lambda p: read.append(p.name) or {"parts": []})
    ce.of_design(tmp_path)
    assert read == ["top.kicad_sch"]


def test_parts_that_were_not_numbered_yet_are_not_told_as_one():
    model = circuit({"R?": ("10k", R), "U1": ("ATtiny85", "", "")}, {"+5V": "R?.1 U1.8:VCC:power_in", "A": "R?.2 U1.1:PB0"})
    assert does(model, "R?") == [None]


def test_kinds_that_a_name_or_a_pin_list_gives_wrong():
    ports = " ".join(f"U5.{i}:PA{i}" for i in range(12))
    model = circuit({"U5": ("8255A", "", "Programmable Peripheral Interface"), "Q5": ("J113", "Q_NJFET_DGS", "N-Channel JFET"), "U1": ("Z", "", ""), "RV1": ("MOV-07D220K", "Varistor", "Voltage dependent resistor"), "Q6": ("LMR51635", "", ""), "U7": ("RV-3028", "", "Real-time clock with crystal oscillator"), "J3": ("HOLE", "HOLE", ""), "M1": ("USBLC6-2SC6", "", "")},
                    {"X": ports, "RD": "U5.20:RD", "CS": "U5.21:CS", "GND": "Q5.3:S RV1.1 Q6.4:GND M1.2:GND", "G": "Q5.1:G U1.1:PB0", "OUT": "Q5.2:D", "+12V": "RV1.2 Q6.3:VIN", "SW": "Q6.5:SW", "SDA": "U7.1:SDA", "D+": "M1.1:I/O1", "D-": "M1.3:I/O2"})
    got = {p["ref"]: p["kind"] for p in ce.explain(model)["parts"]}
    assert got == {"U5": "chip", "Q5": "transistor", "U1": "chip", "RV1": "tvs", "Q6": "chip", "U7": "chip", "J3": "hole", "M1": "tvs"}
    assert does(model, "Q5") == [None]


def test_resistors_that_look_like_a_pull_or_a_divider_and_are_none():
    model = circuit({"Q10": ("AO3400", NMOS, "N-Channel"), "R61": ("0.5R", R), "U1": ("RP2040", "", ""), "J4": ("COIL", "Conn", "connector"), "U6": ("INA219", "", "current monitor"), "R38": ("50", R), "Q50": ("AO3401", PMOS, "P-Channel"), "R52": ("100k", R), "R54": ("1k", R), "MK1": ("MIC", "Mic", ""), "R9": ("1.3k", R),
                     "U2": ("DRV8874", "", ""), "R14": ("1.5k", R), "R10": ("4.7k", R), "D2": ("ES2D", "D", "Diode"), "C15": ("10n", C), "R33": ("100k", R), "U8": ("MCP602", "", "op amp")},
                    {"GND": "R61.2 R52.1 R9.2 MK1.1 R14.2 U1.9:GND", "ADC1": "Q10.2:S R61.1 U1.31:GPIO26", "Net-(Q10-D)": "Q10.3:D J4.1", "+5V": "R38.1 R9.1 J4.2 Q50.2:S R10.2 R33.1", "Net-(U6-IN+)": "R38.2 U6.10:IN+:input", "CTRL": "R52.2 R54.2 U1.20:GPIO15", "Net-(Q50-G)": "Q50.1:G R54.1", "VSENS": "Q50.3:D MK1.2",
                     "Net-(U2-IPROPI)": "U2.6:IPROPI:output R14.1", "CLAMP": "R10.1 D2.1:K C15.1", "SW": "D2.2:A", "VREF2": "R33.2 U8.3:+ U8.9:A"})
    assert does(model, "R61", "R38", "R52", "R9", "R14", "R10", "R33") == ["Turns the current of Q10 into a small voltage, to measure it by", "Ties U6 (IN+) to +5V", "Keeps CTRL low until something pulls it high", "Empties +5V once the power is off", "Ties U2 (IPROPI) to ground", None, "Ties VREF2 to +5V"]


def test_small_things_that_were_said_wrong():
    model = circuit({"Q1": ("DMP3099", PMOS, "P-Channel"), "D4": ("5.1V", "D_Zener", "Zener diode"), "J8": ("IN", "Conn", "connector"), "BT1": ("18650", "", ""), "U3": ("DW01", "", ""), "U1": ("UC3845B", "", "PWM Controller"), "R2": ("8.2k", R), "C10": ("1n", C), "D8": ("1N4148", "D", "diode"), "U4": ("TL074", "", ""), "R7": ("1k", R), "Y1": ("X322512MSB4SI", "Crystal", "crystal"),
                     "D34": ("BAT54S", "BAT54S", "Dual schottky diode, in series"), "R40": ("1k", R), "U5": ("1V8REG", "", "Low-dropout Voltage Regulator, Vout 1.8V"), "R41": ("10k", R), "C6": ("0.8p", C), "U9": ("nRF52840", "", "")},
                    {"+5V": "Q1.2:S D4.1:K U5.1:VIN", "GND": "Q1.1:G D4.2:A U1.5:GND C10.2 D34.1:A C6.2 U5.2:GND", "VIN": "Q1.3:D J8.1", "Net-(BT1-Pad1)": "BT1.1 U3.6:GND", "+BATT": "BT1.2 U3.5:VCC", "RTCT": "U1.4:RC R2.2 C10.1", "VREF": "U1.8:VREF R2.1", "-12V": "D8.2:A U4.11:V-:power_in", "ENV": "D8.1:K U4.5 R7.1", "OUT": "R7.2 U4.7",
                     "XIN": "Y1.1 U1.1", "XOUT": "Y1.2 U1.2", "HALL": "D34.3:COM R40.1 U4.1", "S": "R40.2 J8.2", "+3V3": "D34.2:K R41.1", "VCCRAM": "U5.3:VOUT R41.2", "ANT": "U9.1:ANT C6.1"})
    assert does(model, "D4", "Q1", "BT1", "C10", "D8", "Y1", "D34", "C6") == ["Keeps +5V below about 5.1 V", "Guards against a supply plugged in the wrong way round", "Feeds +BATT", "Sets how fast U1 switches (pin RC)", "Keeps ENV from going below -12V", "Gives U1 its beat", "Keeps HALL between ground and +3V3", "Tunes the radio of U9 (pin ANT)"]
    assert does(model, "U5") == ["Makes VCCRAM out of +5V"]  # not "(3.3 V)", which only its pull-up would give


def test_what_the_unseen_circuits_showed():
    model = circuit({"U1": ("ESP32-S3", "", ""), "U2": ("SN65HVD230", "", "CAN transceiver"), "D1": ("RX", LED), "R56": ("1k", R), "J2": ("GPIO", "Conn", "connector"), "R2": ("10k", R), "J3": ("QWIIC", "Conn", "connector"), "R3": ("4k7", R), "R4": ("4k7", R),
                     "Q1": ("BC817", "Q_NPN_BEC", "NPN transistor"), "R7": ("470k", R), "R8": ("22k", R), "D3": ("G", LED), "Q2": ("BSS84", PMOS, "P-Channel"), "R12": ("82k", R), "U11": ("W25Q128", "", ""), "R13": ("10k", R), "R95": ("22R", R), "J7": (".", "Conn", "connector"), "R9": ("1k", R)},
                    {"+3V3": "R56.1 R2.1 R3.1 R4.1 Q2.2:S U1.1:VDD:power_in", "CAN_RX": "D1.1:K U1.2:GPIO41:bidirectional U2.4:R:output", "Net-(D1-A)": "D1.2:A R56.2", "TX2": "U1.3:GPIO2:bidirectional J2.1 R2.2", "SDA": "U1.4:GPIO8 J3.1 R3.2", "SCL": "U1.5:GPIO9 J3.2 R4.2",
                     "12V": "R7.1 J2.2", "Net-(Q1-B)": "Q1.1:B R7.2 R8.1", "GND": "Q1.2:E R8.2 R13.2 D3.3", "Net-(D3-K)": "Q1.3:C D3.1:K", "-5V": "R12.1 J2.3", "Net-(Q2-G)": "Q2.1:G R12.2", "OUT": "Q2.3:D J2.4", "QSPI_CLK": "U11.6:CLK:input R13.1 R95.1", "CLK": "R95.2 U1.6:GPIO30", "X": "R9.1 U1.7:GPIO31", "Net-(J7-Pin_1)": "J7.1 R9.2"})
    assert does(model, "U1", "R7", "R12", "R13", "R9") == ["Runs the program: speaks with what is plugged in at J3 (QWIIC)", "With R8 sets the voltage at the base of Q1", "Pulls the gate of Q2 down to -5V", "Keeps QSPI_CLK low until something pulls it high", "In line between X and J7"]
    other = circuit({"R80": ("100k", R), "R81": ("100k", R), "U9": ("STM32G431", "", ""), "PM2": ("100K", "Potentiometer", ""), "R38": ("150K", R), "U3": ("X", "", ""), "R26": ("50", R), "U4": ("LAN8742A", "", ""), "A2": ("Pico", "", ""), "SW1": ("SW_Push", "SW_Push", ""), "JP3": ("SolderJumper_3_Open", "", ""), "R36": ("14k", R), "C1": ("100n", C)},
                    {"+1V35": "R80.1 R26.1 U9.1:VDD:power_in C1.1", "SENSE_1V35": "R80.2 R81.1 U9.2:PB0", "GND": "R81.2 R38.2", "Net-(PM2-Pad1)": "PM2.1 R38.1", "SET": "PM2.2 U3.1", "V": "PM2.3 U3.2", "TD-": "R26.2 U4.3:TXN", "Net-(A2-GND)": "A2.3:GND A2.8:GND SW1.1 C1.2", "Net-(A2-GPIO15)": "A2.20:GPIO15 SW1.2", "P": "JP3.1:A R36.1", "Q": "JP3.3:B R36.2", "S": "JP3.2:C U3.3"})
    assert does(other, "R80", "R38", "R26", "SW1", "R36", "C1") == ["With R81 brings +1V35 down for U9 (PB0)", "Adds a fixed part to what PM2 is turned to", "Ties TD- to +1V35", "Joins A2 (GPIO15) to ground while pressed", "Lies across JP3", "Takes short spikes off +1V35"]


def test_a_port_called_rc3_sets_nothing_and_a_photodiode_is_told_by_its_own_wire():
    model = circuit({"U3": ("PIC16F1824", "", ""), "R9": ("240k", R), "U2": ("AS7058", "", ""), "PD1": ("SFH 2704", "", "Photodiode"), "PD2": ("SFH 2704", "", "Photodiode"), "D3": ("1N4148", "D", "diode"), "R4": ("100", R), "R6": ("5.1k", R), "U1": ("X", "", "")},
                    {"+3V": "R9.1 U3.1:VDD:power_in", "Net-(U3-RC3)": "R9.2 U3.7:RC3", "PDREF": "PD1.2:A PD2.2:A U2.1:PDREF", "Net-(U2-PD1)": "PD1.1:K U2.2:PD1", "Net-(U2-PD2)": "PD2.1:K U2.3:PD2", "Net-(D3-K)": "D3.1:K R4.1", "Net-(U1-IN)": "R4.2 R6.1 U1.1:IN", "GND": "R6.2"})
    assert does(model, "R9", "PD1", "R4") == ["Keeps U3 (RC3) high (+3V) until something pulls it low", "Turns light into a small current, for U2 (PD1)", "With R6 passes a part of what comes from D3 on to U1 (IN)"]


def test_two_wires_of_a_resistor_network_are_not_the_two_ends_of_one_resistor():
    model = circuit({"RN1": ("10k", "R_Pack04", ""), "Q1": ("DMG1023", PMOS, "P-Channel"), "U1": ("RP2040", "", ""), "R26": ("10k", R)}, {"SEL": "RN1.5:R4.2 Q1.1:G R26.1", "+3V3": "RN1.6:R3.2 R26.2 Q1.2:S", "A": "RN1.3:R3.1 U1.4:GPIO3", "OUT": "Q1.3:D"})
    assert does(model, "RN1", "R26") == ["Keeps A high (+3V3) until something pulls it low", "Keeps Q1 off until something switches it on"]


def test_what_the_second_look_at_unseen_circuits_showed():
    model = circuit({"U1": ("LMC6062", "", "Dual Micropower Operational Amplifier"), "V31": ("Chamber", "", ""), "R38": ("100G", R), "C46": ("1p", C), "R40": ("120k", R), "R39": ("10k", R), "R1": ("1k", R), "Q15": ("MMBT5551", "Q_NPN", "NPN transistor"), "R17": ("1k", R), "Q3": ("Si7141", PMOS, "P-Channel"), "C82": ("10n", C), "R41": ("10k", R),
                     "OP5": ("CNY17", "", "DC Optocoupler Base Connected"), "J1": ("X", "Conn", "connector"), "R5": ("330", R), "DL4": ("red", LED), "J8": ("PORT", "Conn", "connector"), "Q35": ("BC847", "Q_NPN", "NPN transistor"), "C40": ("100NF", C)},
                    {"Net-(U1B-+)": "U1.1 U1.5:+ C46.1 R38.1", "Net-(U1A--)": "U1.2:- C46.2 R38.2 V31.2", "GND": "U1.3:+ U1.4:V- R39.2 Q15.2:E OP5.2 DL4.1:K C40.2 Q35.2:E", "Net-(U1B--)": "U1.6:- R40.2 R39.1 R1.1", "OUT": "U1.7 R40.1", "+5V": "U1.8:V+ Q3.2:S C82.1 C40.1",
                     "Net-(Q15-B)": "Q15.1:B R1.2", "Net-(Q15-C)": "Q15.3:C R17.1", "Net-(Q3-G)": "Q3.1:G C82.2 R17.2", "D": "Q3.3:D J8.1", "AS_DOUT": "OP5.1 J1.1 R5.1", "Net-(DL4-A)": "R5.2 DL4.2:A", "Net-(J8-Pin_9)": "J8.9 Q35.3:C", "B": "Q35.1:B J8.2", "E": "J8.3 J1.2"})
    assert does(model, "U1", "Q15", "C82", "Q35", "C40") == ["Dual Micropower Operational Amplifier: amplifies the current of V31", "Joins R17 to ground", "Slows the switching of Q3", "Joins J8 pin 9 to ground while B is high", "Takes short spikes off +5V"]
    assert does(model, "OP5") == ["DC Optocoupler Base Connected: passes a signal on by light, so that no current runs across"]


def test_a_minus_that_every_chip_calls_ground_is_ground_whatever_its_name():
    model = circuit({"U1": ("MAX17320", "", ""), "U2": ("BQ25306", "", ""), "U3": ("LD29150", "", ""), "R41": ("10k", R), "C22": ("1u", C), "J2": ("USB_9V", "Conn", "connector")},
                    {"BAT2-": "U1.1:GND U2.11:GND:power_in U3.3:GND R41.2 C22.2 J2.2", "USB_9V+": "R41.1 J2.1 U2.1:VBUS:power_in C22.1"})
    assert does(model, "R41", "C22") == ["Empties USB_9V+ once the power is off", "Takes short spikes off USB_9V+"]


def test_the_six_sentences_that_were_wrong_on_54_circuits_nobody_had_opened():
    mux = circuit({"U1": ("TCA9548APWR", "", "Low voltage 8-channel I2C switch with reset"), "U2": ("TCA9548APWR", "", "Low voltage 8-channel I2C switch with reset"), "J47": ("SCL", "Conn", "connector"), "J50": ("SDA", "Conn", "connector")},
                  {"SCL_Main": "U1.22:SCL U2.22:SCL J47.1", "SDA_Main": "U1.23:SDA U2.23:SDA J50.1"})
    assert does(mux, "U1") == ["Low voltage 8-channel I2C switch with reset: shares I2C with U2"]  # neither of them leads the bus
    knob = circuit({"RV1": ("10k", "R_Potentiometer", ""), "R3": ("1k", R), "U1": ("TPS5430", "", "")}, {"GND": "R3.1", "Net-(R3-Pad2)": "R3.2 RV1.2 RV1.3", "Feedback": "RV1.1 U1.4:FB"})
    assert does(knob, "R3") == ["Adds a fixed part to what RV1 is turned to"]  # the knob turns as far as ever
    gate = circuit({"Q11": ("AOD514", "", "N-Channel 30V 17A"), "R4": ("15", R), "R16": ("100k", R), "U1": ("CH32M007", "MCU", "")}, {"LGV": "R16.1 R4.1 U1.5:PA2", "Net-(Q11-Pad1)": "Q11.1 R4.2", "GND": "R16.2 Q11.2"})
    assert does(gate, "R4", "R16") == ["In line between LGV and Q11", "Keeps LGV low until something pulls it high"]  # 15 ohms on the way to a transistor whose legs have no names divide nothing
    lamp = circuit({"U7": ("AL8860WT-7", "", "Buck LED Driver IC"), "D2": ("B240A", "D", "Diode"), "L2": ("100uH", "L"), "F1": ("2A", "Fuse", ""), "J1": ("24V_IN", "Conn", "connector"), "R1": ("0.1", R), "J2": ("LEDS", "Conn", "connector")},
                   {"+24V": "J1.1 F1.1", "V24": "F1.2 U7.5:VIN D2.1:K R1.1", "SWB": "U7.1:SW D2.2:A L2.2", "KB": "L2.1 J2.2", "LEDP": "R1.2 U7.4:SET J2.1", "GND": "J1.2 U7.2:GND"})
    assert does(lamp, "D2") == ["Carries the current of the coil L2 on while U7 pauses"]
    cells = circuit({"R215": ("CSS2H-2512R-1L00FE", R), "IC201": ("BQ7694202", "", ""), "J201": ("BATTERY", "Conn", "connector"), "R201": ("20", R), "C201": ("220n", C), "J202": ("CELLS", "Conn", "connector")},
                    {"BAT-": "R215.1 IC201.17:VSS J201.1", "GND": "R215.2", "CELL0": "R201.1 J202.1", "VC0": "R201.2 IC201.16:VC0 C201.1"})
    assert does(cells, "R215", "R201") == [None, "In line between CELL0 and VC0"]  # a shunt of 1 milliohm pulls nothing, and VC0 feels a cell


def test_a_transistor_the_wrong_way_round_guards_nothing_and_the_wire_vbusg_is_no_supply():
    model = circuit({"Q3": ("IRLML6402", PMOS, "P-Channel"), "R6": ("10k", R), "J1": ("Conn_01x04", "Conn", "connector"), "U2": ("ATtiny85", "", ""), "Q4": ("RU20P7C", PMOS, "P-Channel"), "U1": ("IP5328", "", ""), "P1": ("USB_C", "USB_C_Receptacle", "")},
                    {"VIN": "Q3.2:S J1.1", "VCC": "Q3.3:D U2.8:VCC:power_in", "Net-(Q3-G)": "Q3.1:G R6.1", "GND": "R6.2 J1.4 U2.4:GND U1.9:GND", "VBUS": "P1.1:VBUS Q4.3:D", "VBUSG": "Q4.1:G U1.1:VBUSG", "VMID": "Q4.2:S U1.2:VMID"})
    pair = circuit({"Q6": ("PJA3441", PMOS, "P-Channel"), "Q7": ("PJA3441", PMOS, "P-Channel"), "Q5": ("2N7002", NMOS, "N-Channel"), "F1": ("2A", "Fuse", ""), "J1": ("12V_IN", "Conn", "connector")},
                   {"+12V": "J1.1 F1.1", "Net-(Q6-D)": "F1.2 Q6.3:D", "MID": "Q6.2:S Q7.2:S", "+12V_SW": "Q7.3:D", "G": "Q6.1:G Q7.1:G Q5.3:D", "GND": "Q5.2:S J1.2", "ON": "Q5.1:G"})
    assert does(pair, "Q6", "Q7") == ["Connects MID and the supply behind F1 when Q5 is on", "Connects MID and +12V_SW when Q5 is on"]
    assert does(model, "Q3", "Q4") == [None, None] and {n["net"]: n["kind"] for n in ce.explain(model)["nets"]}["VBUSG"] == "signal"


def test_one_wire_of_a_large_plug_does_not_switch_the_plug_on():
    model = circuit({"J1": ("GB-CardEdge", "Conn", "connector"), "Q3": ("2N7002", NMOS, "N-Channel"), "U3": ("RP2040", "", "")}, {"RST": "Q3.3:D J1.1", "G": "Q3.1:G U3.4:GPIO3", "GND": "Q3.2:S J1.5"} | {f"A{i}": f"J1.{i + 6} U3.{i + 6}:GPIO{i + 6}" for i in range(4)})
    assert does(model, "Q3") == ["Joins RST to ground when U3 sets GPIO3 high"]


def test_the_app_keeps_the_answer_until_a_file_changes(tmp_path, monkeypatch):
    job = tmp_path / "job"
    (job / "design").mkdir(parents=True)
    paper = job / "design" / "notes.md"
    paper.write_text("one", encoding="utf-8")
    asked = []
    monkeypatch.setattr(ce, "of_design", lambda folder: asked.append(folder) or [{"name": "b", "board": "boards/b.kicad_pcb", "parts": []}])
    assert builds.circuits(job)["circuits"][0]["board"] == "design/boards/b.kicad_pcb"
    builds.circuits(job)
    assert len(asked) == 1
    paper.write_text("another", encoding="utf-8")
    builds.circuits(job)
    assert len(asked) == 2 and builds.circuits(tmp_path / "none") == {"circuits": []}


@pytest.mark.parametrize("value, ohm, farad", [("4k7", 4700, None), ("10k", 10000, None), ("0R1", 0.1, None), ("220", 220, None), ("100nF", 100, 1e-7), ("4u7", 4, 4.7e-6)])
def test_values_are_read_as_they_are_written(value, ohm, farad):
    assert ce.ohms(value) == pytest.approx(ohm) and (ce.farads(value) == farad or ce.farads(value) == pytest.approx(farad))


def test_an_agent_can_ask_for_it():
    from hardware_splicer import engineering_toolbelt as tb

    got = tb.call("hs_circuit_explain", {"parts": ["P-channel MOSFET AOD409"], "connections": [{"from": "J1 centre pin", "to": "Q1 drain"}, {"from": "Q1 source", "to": "OUT red post"}, {"from": "Q1 gate", "to": "R1 10k top"}, {"from": "R1 10k bottom", "to": "GND"}, {"from": "J1 sleeve", "to": "GND"}, {"from": "OUT black post", "to": "GND"}]})
    assert got["ok"] and got["summary"].startswith("4 parts") and any("Q1" in g["parts"] for g in got["result"]["read_first"])
    assert not tb.call("hs_circuit_explain", {})["ok"]


def test_an_example_shows_its_own_board_and_no_other_file():
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from hardware_splicer.bench_api import create_bench_router

    app = FastAPI()
    app.include_router(create_bench_router())
    client = TestClient(app)
    got = client.get("/v1/bench/circuits/board/catsink-usbc-pd").json()["circuits"][0]
    assert got["board"] == "catsink-usbc-pd.kicad_pcb" and len(got["parts"]) == 40
    plate = client.get("/v1/bench/circuits/board/catsink-usbc-pd/geometry", params={"path": got["board"]}).json()
    wires = {str(t["net"]).lstrip("/") for t in plate["tracks"]}
    assert {n["net"].lstrip("/") for n in got["nets"] if n["kind"] == "power"} & wires  # the drawn copper is that of the told circuit
    assert client.get("/v1/bench/circuits/board/nothing-here").json() == {"circuits": []}
    for path in ("../retrowifimodem/retrowifimodem.kicad_pcb", "design.json", "/etc/passwd"):
        assert client.get("/v1/bench/circuits/board/catsink-usbc-pd/geometry", params={"path": path}).status_code == 404


def _two_of_a_name(more: str = "") -> str:
    part = '(footprint "R:R" (layer "F.Cu") (at 5 5) (property "Reference" "{0}") (property "Value" "{1}") (pad "1" smd rect (at 0 0) (net 1 "{2}")) (pad "2" smd rect (at 1 0) (net 2 "{3}")))'
    dot = '(footprint "V:Stitch" (layer "F.Cu") (at 5 5) (property "Reference" "V1") (property "Value" "via") (pad "1" thru_hole circle (at 0 0) (net 3 "GND")))'
    return f'(kicad_pcb {part.format("R1", "1k", "VIN", "OUT")} {part.format("R1", "2k", "OUT", "GND")} {dot} {dot} {more})'


def test_two_parts_of_one_name_are_both_listed_each_with_its_own_wires(tmp_path):
    board = tmp_path / "b.kicad_pcb"
    board.write_text(_two_of_a_name(), encoding="utf-8")
    model = ce.model_of_board(board)
    assert {r: c["value"] for r, c in model["components"].items()} == {"R1": "1k", "R1 (2)": "2k", "V1": "via"}  # a hole of the same name on the same wire is no other part
    assert sorted((n["ref"], n["pin"]) for n in model["nets"]["OUT"]) == [("R1", "2"), ("R1 (2)", "1")]


def test_the_drawing_of_an_example_is_asked_for_anew_when_its_board_changed(tmp_path, monkeypatch):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from hardware_splicer import builds
    from hardware_splicer.bench_api import create_bench_router

    (tmp_path / "b.glb").write_bytes(b"glTF")
    monkeypatch.setattr(builds, "board_glb", lambda *_: tmp_path / "b.glb")
    app = FastAPI()
    app.include_router(create_bench_router())
    got = TestClient(app).get("/v1/bench/circuits/board/catsink-usbc-pd/model", params={"path": "catsink-usbc-pd.kicad_pcb"})
    assert got.status_code == 200 and got.headers["cache-control"] == "no-cache"


def test_two_lamps_are_not_what_a_board_is_for():
    """A card between a computer's slot and a socket was told as "Lights D2 and D1", and its socket with 25 wires as "A hole for a screw" (27 Dec 2026)."""
    part = lambda value, name, about="", words="": {"value": value, "lib": "x", "part": name, "description": about, "footprint": f"x:{name}", "fields": {}, "not_fitted": False, "pins": [], "words": words}  # noqa: E731
    comps = {"U9": part("4003APG120", "PGA120"), "BUS1": part("BUSPC", "BUS_PC", "8-bit ISA-PC bus connector"), "P1": part("DB25", "DSUB-25_Female_MountingHolesOffset11.32mm", "25-pin female D-SUB connector, script generated (kicad)"),
             "D1": part("LED", "LED_D5.0mm", "Light emitting diode"), "R4": part("330", "R_Axial"), "H1": part("MountingHole", "MountingHole_3.2mm_M3")}
    end = lambda ref, pin, function="": {"ref": ref, "pin": str(pin), "function": function, "type": "passive"}  # noqa: E731
    nets = {f"A{i}": [end("U9", i), end("BUS1", i)] for i in range(20)} | {f"D{i}": [end("U9", 30 + i), end("P1", i)] for i in range(18)}
    nets |= {"LAMP": [end("U9", 60, "DOUT"), end("D1", 2, "A")], "FOOT": [end("D1", 1, "K"), end("R4", 1)], "GND": [end("R4", 2), end("U9", 61, "GND"), end("BUS1", 40, "GND")]}
    got = ce.explain({"components": comps, "nets": nets})
    about = " ".join(got["about"])
    assert "BUS1 (8-bit ISA-PC bus connector) and P1 (25-pin female D-SUB connector)" in about and "U9 (4003APG120)" in about and "do not say" in about and "Lights" not in about
    kinds = {p["ref"]: p["kind"] for p in got["parts"]}
    assert kinds["P1"] == "plug" and kinds["H1"] == "hole"
