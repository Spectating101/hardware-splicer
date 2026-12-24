"""The short list behind "Check a circuit": what HS confirms in the netlist, who else saw it, and what is said when a tool is missing."""

from __future__ import annotations

import json

import pytest

from hardware_splicer import circuit_check as cc
from hardware_splicer import circuit_read
from hardware_splicer.circuit_facts import facts
from hardware_splicer.kicad_design_review import KicadReviewError, parse_netlist

P = "passive"
TWO = [("1", "~", P), ("2", "~", P)]


def text(comps, nets, libparts=()):
    c = "".join(f'(comp (ref "{r}") (value "{v}") (libsource (lib "{lib}") (part "{part}") (description "{d}")))' for r, v, lib, part, d in comps)
    lp = "".join(f'(libpart (lib "{lib}") (part "{part}") (pins ' + "".join(f'(pin (num "{n}") (name "{nm}") (type "{t}"))' for n, nm, t in pins) + "))"
                 for lib, part, pins in libparts)
    n = "".join(f'(net (code "{i}") (name "{name}") ' + "".join(f'(node (ref "{r}") (pin "{p}") (pinfunction "{f}") (pintype "{t}"))' for r, p, f, t in nodes) + ")"
                for i, (name, nodes) in enumerate(nets))
    return f'(export (version "E") (components {c}) (libparts {lp}) (nets {n}))'


def board(comps, nets, libparts=()):
    return parse_netlist(text(comps, nets, libparts))


def rules(model, *tiers):
    return [f["rule"] for f in facts(model) if not tiers or f["tier"] in tiers]


BUS = ("U1", "74HC245", "74xx", "74HC245", "")


def open_direction():
    return text([BUS, ("J1", "in", "Connector", "Conn_01x03", "")],
                [("+5V", [("U1", "20", "VCC", "power_in"), ("J1", "1", "Pin_1", P)]), ("GND", [("U1", "10", "GND", "power_in"), ("J1", "2", "Pin_2", P)]),
                 ("unconnected-(U1-A->B-Pad1)", [("U1", "1", "A->B", "input")]), ("/D0", [("U1", "2", "A0", "tri_state"), ("J1", "3", "Pin_3", P)])])


def test_an_open_direction_pin_is_found_and_a_pin_marked_unused_is_not():
    found = facts(parse_netlist(open_direction()))
    assert [(f["tier"], f["rule"], f["pins"]) for f in found] == [("stop", "open_pin", [["U1", "1"]])]
    assert "A->B" in found[0]["says"]
    marked = open_direction().replace('(pinfunction "A->B") (pintype "input")', '(pinfunction "A->B") (pintype "input+no_connect")')
    assert facts(parse_netlist(marked)) == []


@pytest.mark.parametrize("lone,near,mistyped", [
    ("/MIPI_D0_P", "/MIPI0_D0_P", True), ("/+3,3V", "/+3.3V", True), ("/SPI_MOSI", "/SPI-MOSI", True),
    ("/DATA1", "/DATA2", False), ("/LED1", "/LED11", False), ("/CAN_H", "/CAN_L", False), ("/USB_D+", "/USB_D-", False)])
def test_a_label_that_reaches_nothing_names_the_net_it_was_meant_to_be(lone, near, mistyped):
    model = board([("U1", "ESD array", "Power_Protection", "ESD", ""), ("U2", "MCU", "MCU", "MCU", "")],
                  [(lone, [("U1", "1", "IO1", P)]), (near, [("U2", "1", "P1", "bidirectional"), ("U2", "9", "P9", "bidirectional")]),
                   ("GND", [("U1", "2", "GND", P), ("U2", "2", "GND", "power_in")]), ("/X", [("U1", "3", "IO2", P), ("U2", "3", "P3", "bidirectional")])])
    row = next(f for f in facts(model) if f["rule"] == "lonely_label")
    assert (row["tier"] == "stop") is mistyped
    assert ("mistyped" in row["says"]) is mistyped


def supply(extra):
    return board([("U1", "LMR16006", "Regulator_Switching", "LMR16006", "buck"), ("C1", "4.7uF", "Device", "C", ""), ("J1", "in", "Connector", "Conn_01x02", "")],
                 [("VCC", [("J1", "1", "Pin_1", P), ("C1", "1", "", P)] + extra), ("Net-(U1-VIN)", [("C1", "2", "", P), ("U1", "5", "VIN", "power_in")][len(extra):] + [("U1", "4", "EN", "input")]),
                  ("GND", [("U1", "2", "GND", "power_in"), ("J1", "2", "Pin_2", P)]), ("/SW", [("U1", "6", "SW", "output"), ("J1", "3", "", P)])])


def test_a_regulator_fed_only_through_its_input_capacitor_has_no_supply():
    row = next(f for f in facts(supply([])) if f["rule"] == "unfed_supply")
    assert row["tier"] == "stop" and "only through capacitors (C1)" in row["says"]


def test_a_chip_that_makes_a_second_supply_itself_is_not_called_unfed():
    model = board([("U1", "FPGA", "FPGA", "FPGA", ""), ("J1", "in", "Connector", "Conn_01x02", ""), ("C1", "1uF", "Device", "C", "")],
                  [("+3V3", [("J1", "1", "", P), ("U1", "1", "VDD", "power_in")]), ("Net-(U1-DVDD)", [("U1", "2", "DVDD", "power_in"), ("C1", "1", "", P)]),
                   ("GND", [("J1", "2", "", P), ("C1", "2", "", P), ("U1", "3", "GND", "power_in")])])
    assert "unfed_supply" not in rules(model)


def test_a_connector_left_off_the_factory_list_still_feeds_the_board():
    nets = [("+12V", [("J1", "1", "", P), ("U1", "1", "VIN", "power_in"), ("C1", "1", "", P)]), ("GND", [("J1", "2", "", P), ("U1", "2", "GND", "power_in"), ("U1", "3", "GND", "power_in"), ("C1", "2", "", P)])]
    comps = [("J1", "in", "Connector", "Conn_01x02", ""), ("U1", "MP1", "X", "MP1", ""), ("C1", "10uF", "Device", "C", "")]
    raw = text(comps, nets).replace('(comp (ref "J1") (value "in")', '(comp (ref "J1") (value "in") (property (name "dnp"))')
    assert "unfed_supply" not in rules(parse_netlist(raw))


def test_feedback_and_catch_diode_of_a_buck_converter():
    def buck(fb, diode):
        return board([("U1", "LM2596S-ADJ", "Regulator_Switching", "LM2596S-ADJ", "Step-Down"), ("L1", "33uH", "Device", "L", ""), ("C1", "10nF", "Device", "C", ""),
                      ("R1", "1k", "Device", "R", ""), ("D1", "SS34", "Device", "D_Schottky", "")],
                     [("Net-(U1-OUT)", [("U1", "2", "OUT", "output"), ("L1", "1", "", P)] + ([("D1", "1", "K", P)] if diode else [])),
                      ("Net-(U1-FB)", [("U1", "4", "FB", "input"), ("C1", "1", "", P)] + ([("R1", "1", "", P)] if fb else [])),
                      ("GND", [("U1", "3", "GND", "power_in"), ("D1", "2", "A", P)]), ("+5V", [("L1", "2", "", P), ("C1", "2", "", P), ("R1", "2", "", P)])])
    assert {"feedback_open", "no_catch_diode"} <= set(rules(buck(False, False), "stop"))
    assert not {"feedback_open", "no_catch_diode"} & set(rules(buck(True, True)))


@pytest.mark.parametrize("value,desc,plus,rule", [
    ("100uF 35V", "Polarized capacitor", "GND", "capacitor_reversed"), ("100uF 35V", "Polarized capacitor", "+12V", None),
    ("100uF 35V", "Unpolarized capacitor", "GND", None), ("100nF", "Polarized capacitor", "GND", None)])
def test_a_reversed_capacitor_is_named_only_when_it_has_a_direction(value, desc, plus, rule):
    minus = "+12V" if plus == "GND" else "GND"
    model = board([("C1", value, "Device", "CAP", desc), ("J1", "in", "Connector", "Conn_01x02", "")],
                  [(plus, [("C1", "1", "", P), ("J1", "1", "", P)]), (minus, [("C1", "2", "", P), ("J1", "2", "", P)])])
    assert [r for r in rules(model) if r == "capacitor_reversed"] == ([rule] if rule else [])


@pytest.mark.parametrize("value,found", [("SMF5.0A", True), ("SMF5.0CA", False), ("SMBJ24A", True)])
def test_a_one_way_surge_diode_with_its_cathode_on_ground(value, found):
    model = board([("D1", value, "Device", "D_TVS", "Bidirectional"), ("J1", "in", "Connector", "Conn_01x02", "")],
                  [("GND", [("D1", "1", "A1", P), ("J1", "1", "", P)]), ("VBUS", [("D1", "2", "A2", P), ("J1", "2", "", P)])])
    assert ("tvs_reversed" in rules(model)) is found


def test_transistor_type_and_input_only_pin():
    comps = [("U1", "ESP32-WROOM-32", "RF_Module", "ESP32-WROOM-32", ""), ("Q1", "BC857", "Transistor_BJT", "Q_PNP_BEC", "PNP"), ("R1", "1k", "Device", "R", "")]
    nets = [("/RELAY", [("U1", "6", "IO34", "input"), ("R1", "1", "", P)]), ("Net-(Q1-B)", [("R1", "2", "", P), ("Q1", "1", "B", "input")]),
            ("GND", [("Q1", "2", "E", P), ("U1", "1", "GND", "power_in")]), ("/COIL", [("Q1", "3", "C", P), ("U1", "9", "IO33", "bidirectional")])]
    assert {"pnp_low_side", "input_only_pin_drives"} <= set(rules(board(comps, nets), "stop"))
    good = [(n, [(r, p, f.replace("IO34", "IO32"), t) for r, p, f, t in ns]) for n, ns in nets]
    assert "input_only_pin_drives" not in rules(board(comps, good))


def erc(*rows):
    return {"ran": True, "findings": [cc._row(rule, "error", says) for rule, says in rows]}


def test_a_line_names_every_tool_that_saw_it_and_the_rest_is_counted_not_dropped():
    outside = {"kicad_erc": erc(("pin_not_connected", "Pin not connected: Symbol U1 Pin 1 [A->B, Input, Line]"),
                                ("pin_not_connected", "Pin not connected: Symbol J1 Pin 7 [Pin_7, Passive, Line]"), ("lib_symbol_issues", "no library")),
               "akcli": {"ran": False, "why": "not set up"}}
    merged = cc.merge(parse_netlist(open_direction()), outside)
    line = next(f for f in merged["lines"] if f["rule"] == "open_pin")
    assert line["found_by"] == [cc.OWN, "KiCad ERC"]
    assert merged["also_said"] == {"kicad_erc": {"said": 3, "in_the_list": 1, "about_connections_not_confirmed": 1, "other_advice": 1}}


def test_a_supply_joined_to_a_bus_line_is_read_from_the_checkers_that_see_both_names():
    model = board([("U1", "x", "X", "x", "")], [("/HSPI_CS", [("U1", "1", "a", P), ("U1", "2", "b", P)])])
    lines = cc.merge(model, {"kicad_erc": erc(("multiple_net_names", "Both HSPI_CS and V3V3 are attached to the same items; HSPI_CS will be used"))})["lines"]
    assert [(f["rule"], f["tier"], f["found_by"]) for f in lines] == [("nets_joined", "stop", ["KiCad ERC"])]
    calm = cc.merge(model, {"kicad_erc": erc(("multiple_net_names", "Both HSPI_CS and CARD_SELECT are attached to the same items"))})["lines"]
    assert calm == []


def test_a_missing_tool_is_said_plainly_and_nothing_is_approved(tmp_path, monkeypatch):
    for name in ("AKCLI", "PCBKIT", "KICAD_HAPPY"):
        monkeypatch.delenv(f"HARDWARE_SPLICER_{name}_ROOT", raising=False)
    path = tmp_path / "b.net"
    path.write_text(open_direction())
    report = cc.check(path)
    why = {r["check"]: r["why"] for r in report["not_run"]}
    assert set(why) == {"KiCad ERC", "kicad-happy", "akcli", "pcbkit", "model reading of the whole circuit"}
    assert "hs-tools install pcbkit" in why["pcbkit"] and "needs the .kicad_sch" in why["KiCad ERC"]
    assert report["approved"] is False and report["counts"]["stop"] == 1
    assert "pcbkit: pcbkit is not set up" in cc.markdown(report)


def test_a_tool_that_fails_does_not_hide_the_others(tmp_path, monkeypatch):
    def broken(*_):
        raise RuntimeError("no output")

    monkeypatch.setitem(cc.OUTSIDE, "pcbkit", broken)
    path = tmp_path / "b.net"
    path.write_text(open_direction())
    report = cc.check(path, outside=("pcbkit",))
    assert report["not_run"][0] == {"check": "pcbkit", "why": "it failed: no output"}
    assert report["lines"]


def test_an_empty_schematic_is_not_a_pass(tmp_path):
    path = tmp_path / "b.net"
    path.write_text('(export (version "E") (components) (nets))')
    with pytest.raises(KicadReviewError, match="no parts"):
        cc.check(path, outside=())


def test_the_model_reading_gets_the_confirmed_lines_and_its_citations_are_looked_up(tmp_path):
    asked = []

    def ask(prompt):
        asked.append(prompt)
        if len(asked) == 1:
            return {"ok": True, "model": "m", "content": json.dumps({"findings": [
                {"title": "Data line on the wrong pin", "defect": "J1 pin 3 goes to A0.", "why": "x", "fix": "y", "confidence": "high", "connections": [{"ref": "J1", "pin": "3", "net": "/D0"}]},
                {"title": "Invented", "defect": "z", "why": "x", "fix": "y", "confidence": "high", "connections": [{"ref": "U9", "pin": "3", "net": "/D0"}]}],
                "leads": [{"n": 1, "matters": "no", "why": "tied inside"}]})}
        return {"ok": True, "content": json.dumps({"verdicts": [{"n": 1, "verdict": "upheld", "reason": "yes"}]})}

    path = tmp_path / "b.net"
    path.write_text(open_direction())
    report = cc.check(path, outside=(), ask=ask)
    assert "L1. U1 (74HC245) input pin 1 (A->B) is connected to nothing" in asked[0]
    first, second = report["lines"]
    assert (first["rule"], first["found_by"], first["tier"]) == ("model_read", [circuit_read.READER], "stop")
    assert second["doubted"] == "tied inside" and second["tier"] == "stop"
    assert next(r for r in report["ran"] if r["check"] == circuit_read.READER)["wrong_citations_dropped"] == 1


def test_a_reading_that_did_not_answer_is_said(tmp_path):
    path = tmp_path / "b.net"
    path.write_text(open_direction())
    report = cc.check(path, outside=(), ask=lambda p: {"ok": False, "error": "no allowance left"})
    assert {"check": circuit_read.READER, "why": "no allowance left"} in report["not_run"]


def test_the_workbench_route_reads_a_file_and_refuses_what_it_cannot(monkeypatch):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from hardware_splicer.bench_api import create_bench_router

    app = FastAPI()
    app.include_router(create_bench_router())
    client = TestClient(app)
    monkeypatch.setattr(cc, "OUTSIDE", {})
    monkeypatch.setattr(cc.check, "__kwdefaults__", {**cc.check.__kwdefaults__, "outside": ()})
    body = client.post("/v1/bench/circuit-check", json={"name": "b.net", "text": open_direction()}).json()
    assert body["counts"]["stop"] == 1 and body["approved"] is False
    for payload, code in (({"name": "b.net", "text": " "}, 400), ({"name": "b.st", "text": "x"}, 422), ({"name": "../b.net", "text": "x"}, 422)):
        assert client.post("/v1/bench/circuit-check", json=payload).status_code == code


def test_two_names_that_are_still_two_nets_are_not_called_joined():
    model = board([("U1", "x", "X", "x", "")], [("GND", [("U1", "1", "a", P)]), ("+3V3", [("U1", "2", "b", P)])])
    said = {"akcli": {"ran": True, "findings": [cc._row("ERC_NET_ALIAS", "note", "net carries 2 explicit names (+3V3, GND); merged into one net by name")]}}
    assert [f for f in cc.merge(model, said)["lines"] if f["rule"] == "nets_joined"] == []
