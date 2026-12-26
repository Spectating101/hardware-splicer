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
    assert said["Q2"] == "Switches J2 (PUMP) on, when U2 makes PB0 high: it joins PUMP_DRN to ground"
    assert said["U1"] == "Makes +5V out of +12V"
    assert said["Q1"].startswith("Guards against a supply plugged in the wrong way round")
    assert said["D2"].startswith("Gives the current of J2 (PUMP) a way round when Q2 switches off")
    assert "reads it on PD6" in said["SW1"]  # the button is marked RESET, and does not go to the reset pin
    assert said["U2"] == "Runs the program: reads J5 (HIGH_SW), J6 (DRY_SW), J7 (OVF_SW), SW1 and J4 (LOW_SW) and works J2 (PUMP), J3 (BUZZER) and LED1"
    wire = {n["name"]: n["says"] for n in got["nets"]}
    assert wire["FILL_DRV"] == "Carries the command of U2 (PB0) to Q2, which switches J2 (PUMP) on"
    assert wire["HIGH_SW"] == "Tells U2 (PD3) about J5 (HIGH_SW): high while it is open, low while it is closed to ground"
    assert wire["SCK"] == "Carries the command of U2 (PB5) to the light LED1" and wire["Q2_G"] == "The gate of Q2: what stands here switches it"
    assert [(s["by"], ce.short(s["net"])) for s in got["way"]] == [("J1", "VIN_RAW"), ("F1", "VIN_FUSED"), ("Q1", "+12V"), ("U1", "+5V")]
    assert [b["name"] for b in got["blocks"]][:3] == ["Power in", "Makes +5V", "Controller"]


def test_a_pull_to_ground_switches_a_p_channel_on_and_keeps_an_n_channel_off():
    model = circuit({"Q1": ("AO3401", PMOS, "P-Channel"), "Q2": ("AO3400", NMOS, "N-Channel"), "R1": ("10k", R), "R2": ("10k", R), "U1": ("ATtiny85", "MCU", ""), "J1": ("LAMP", "Conn", "connector")},
                    {"+5V": "Q1.2:S J1.1", "OUT": "Q1.3:D", "G1": "Q1.1:G R1.1", "GND": "R1.2 R2.2 Q2.2:S U1.4:GND", "G2": "Q2.1:G R2.1 U1.5:PB0", "LOW": "Q2.3:D J1.2"})
    assert does(model, "R1", "R2") == ["Pulls the gate of Q1 to ground: that switches it on", "Pulls the gate of Q2 to ground: it stays off until U1 switches it on"]


def test_a_converter_is_told_by_which_way_it_works():
    down = circuit({"U1": ("AP1", "Buck", "buck converter"), "L1": ("4.7uH", "L"), "C1": ("22uF", C)}, {"+12V": "U1.1:VIN", "Net-(U1-SW)": "U1.2:SW L1.1", "+5V": "L1.2 C1.1 U1.3:FB", "GND": "U1.4:GND C1.2"})
    up = circuit({"U1": ("MT3608", "Boost", "step-up converter"), "L1": ("22uH", "L"), "D1": ("SS34", "D_Schottky", "Schottky diode"), "C1": ("22uF", C)}, {"+3V7": "U1.1:IN L1.1", "Net-(D1-A)": "U1.2:SW L1.2 D1.2:A", "+12V": "D1.1:K C1.1", "GND": "U1.4:GND C1.2"})
    both = circuit({"U1": ("BB1", "BuckBoost", "converter"), "L1": ("1uH", "L")}, {"+3V7": "U1.1:VIN", "A": "U1.2:LX1 L1.1", "B": "U1.3:LX2 L1.2", "GND": "U1.4:GND"})
    assert does(down, "U1", "L1") == ["Makes +5V out of +12V", "The store of the switching converter U1: turns its fast switching into a steady +5V"]
    assert does(up, "U1", "L1", "D1") == ["Makes +12V out of +3V7", "The store of the switching converter U1: lifts +3V7 to +12V", "Passes each push of the coil L1 on to +12V, and lets nothing back"]
    assert does(both, "L1") == ["The store of the switching converter U1, that can step up and down"]


def test_a_resistor_that_sets_or_measures_or_stands_in_a_line_is_not_a_pull():
    model = circuit({"U1": ("TPS1", "Conv", "converter"), "U2": ("RAM", "RAM", "memory"), "U3": ("ATtiny85", "", ""), "R1": ("100k", R), "R2": ("22R", R), "R3": ("0.1", R), "R4": ("10k", R), "R5": ("10k", R), "J1": ("USB_C_Receptacle", "USB_C_Receptacle", ""), "R6": ("5.1k", R)},
                    {"GND": "R1.2 U1.4:GND R5.2 R6.2 J1.9:GND", "ILIM": "U1.3:ILIM R1.1", "A2": "U3.1:PB1 R2.1", "A2T": "R2.2 U2.1:A2", "+12V": "R3.1 U1.1:VIN", "+12V_OUT": "R3.2 R4.1", "Net-(U3-PB3)": "R4.2 R5.1 U3.2:PB3", "CC1": "J1.1:CC1 R6.1"})
    assert does(model, "R1", "R2", "R3", "R5", "R6") == ["Sets how much current U1 allows, by its pin ILIM", "Stands in line between A2 and A2T", "Feeds +12V_OUT from +12V; so small a resistor is there to measure the current by",
                                                         "With R4 divides +12V_OUT down on the wire at U3 PB3", "Tells the supply at J1 (USB_C_Receptacle) that something is plugged in and wants 5 V"]


def test_what_two_readers_found_wrong_stays_right():
    model = circuit({"U6": ("INA128", "", "amplifier"), "R31": ("3.6k", R), "TH1": ("10k", "Thermistor_NTC"), "U1": ("ATtiny85", "", ""), "U2": ("IP5328", "", "power bank chip"), "L1": ("2.2uH", "L"), "BT1": ("18650", "Battery", ""), "D1": ("1N4148", "D", "diode"), "R5": ("1k", R)},
                    {"Net-(R31-Pad1)": "R31.1 U6.1:RG1", "Net-(R31-Pad2)": "R31.2 U6.8:RG2", "T": "TH1.1 U1.2:PB1", "GND": "TH1.2 BT1.2 U1.4:GND U2.9:GND", "VBAT": "BT1.1 L1.1", "Net-(L1-Pad2)": "L1.2 U2.1:LX", "Net-(U2-VREG)": "U2.2:VREG", "P": "D1.2:A R5.1", "Q": "D1.1:K R5.2"})
    assert does(model, "R31", "TH1", "L1", "R5") == ["Sets how strongly U6 amplifies, by its pins RG1 and RG2", "Changes its resistance with the heat; U1 reads it on PB1", "The store of the switching converter U2", "Lies across D1, between P and Q"]


def test_an_outlet_is_not_where_the_power_comes_in_and_a_selector_called_9v_is_no_supply():
    model = circuit({"J1": ("USB_C_PD_IN", "USB_C_Receptacle", ""), "J2": ("VOUT_TERM", "Conn_01x02", "connector"), "Q1": ("FDS1", PMOS, "P-Channel"), "Q2": ("FDS2", PMOS, "P-Channel"), "U1": ("CYPD3177", "", "USB PD sink"), "SW1": ("VSEL", "SW_DIP", ""), "R4": ("51k", R)},
                    {"VBUS": "J1.1:VBUS Q1.3:D U1.1:VBUS_IN", "MID": "Q1.2:S Q2.2:S", "VOUT": "Q2.3:D J2.1", "GND": "J1.9:GND J2.2 U1.9:GND", "G": "Q1.1:G Q2.1:G U1.5:FET_CTRL", "SEL_9V": "SW1.1 R4.1", "VBUS_MAX": "R4.2 U1.2:VBUS_MAX"})
    got = ce.explain(model)
    assert [(s["by"], s["net"]) for s in got["way"]] == [("J1", "VBUS"), ("Q1", "MID"), ("Q2", "VOUT")]
    assert {n["net"]: n["kind"] for n in got["nets"]}["SEL_9V"] == "signal" and does(model, "R4") == ["Stands in line between SEL_9V and VBUS_MAX"]


def test_a_clamp_to_a_supply_does_not_feed_it_and_a_clock_module_is_no_crystal():
    model = circuit({"U1": ("ATtiny85", "", ""), "D1": ("1N4148", "D", "diode"), "X1": ("16MHz", "Osc", "crystal"), "C1": ("100n", C), "R1": ("1M", R), "U2": ("ATA6561", "", "CAN transceiver with microcontroller interface")},
                    {"+5V": "U1.1:VCC:power_in D1.1:K X1.4:VCC C1.1", "IN": "D1.2:A U1.2:PB1 R1.1", "GND": "R1.2 C1.2 X1.2:GND U1.4:GND", "CLK": "X1.3:OUT U1.3:PB3", "TX": "U2.1:TXD U1.5:PB4"})
    got = ce.explain(model)
    kind = {p["ref"]: p["kind"] for p in got["parts"]}
    assert (kind["X1"], kind["U2"], next(n for n in got["nets"] if n["net"] == "IN")["kind"]) == ("clock", "chip", "signal")
    assert does(model, "D1", "X1", "C1") == [None, "A clock of its own: gives U1 the beat, 16MHz", "Takes short spikes off +5V, close to the chips that make them"]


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
    assert said["Q1"].startswith("Guards against") and said["F1"].startswith("Breaks the way from J1") and said["R2"] == "Pulls the gate of Q1 to ground: that switches it on"
    assert said["K1"].startswith("Joins ") and said["K1"].endswith("while its relay is on")


def test_a_board_without_its_schematic_still_tells_its_circuit(tmp_path):
    pads = lambda ref, value, fp, rows: f'(footprint "{fp}" (layer "F.Cu") (at 1 1) (property "Reference" "{ref}") (property "Value" "{value}") ' + " ".join(f'(pad "{n}" smd rect (at 0 0) (net {k} "{net}") (pinfunction "{fn}"))' for n, k, net, fn in rows) + ")"  # noqa: E731
    board = tmp_path / "b.kicad_pcb"
    board.write_text("(kicad_pcb " + pads("R1", "1k", "Resistor_SMD:R_0603", [(1, 1, "+5V", ""), (2, 2, "Net-(D1-A)", "")]) + pads("D1", "green", "LED_SMD:LED_0603", [(1, 3, "GND", "K"), (2, 2, "Net-(D1-A)", "A")]) + pads("LOGO1", "Logo", "x:Logo", []) + ")", encoding="utf-8")
    got = ce.of_board(board)
    assert got["from"] == "board" and {p["ref"]: p["does"] for p in got["parts"]} == {"R1": "Holds the current through D1 down to what it stands", "D1": "A light that is on while +5V is there", "LOGO1": None}
    assert got["not_told"] == [] and all("LOGO1" not in b["parts"] for b in got["blocks"])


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
