"""A part on a rail above what it stands is found by rule, and "0 to stop" never stands alone where HS does not know the parts."""
from __future__ import annotations

import pytest

from hardware_splicer import part_limits as pl
from hardware_splicer.circuit_check import merge
from hardware_splicer.kicad_design_review import review
from tests.test_kicad_design_review import netlist

BME = ("U2", "BME280", "Sensor", "BME280", "3-in-1 sensor, humidity, pressure, temperature, I2C and SPI interface, 1.71-3.6V, LGA-8")
UNO = ("A1", "Arduino_UNO_R3", "MCU_Module", "Arduino_UNO_R3", "Arduino UNO Microcontroller Module, release 3")


def limits(model):
    return [f for f in review(model)["findings"] if f["rule"].endswith("above_limit")]


def test_a_sensor_for_3v6_on_5v_stops_and_on_3v3_does_not():
    on = lambda rail: netlist([BME], [(rail, [("U2", "8", "VDD", "power_in"), ("C1", "1", "", "passive")])])  # noqa: E731
    (bad,) = limits(on("+5V"))
    assert bad["severity"] == "error" and "4.25 V" in bad["message"] and "bosch-sensortec" in bad["basis"]
    assert limits(on("+3V3")) == []
    # and it stands in the short list that hs-preflight and the review show, with no model asked
    assert [f["tier"] for f in merge(on("+5V"), {})["lines"] if f["rule"] == "supply_above_limit"] == ["stop"]


def test_kicads_own_library_tells_the_limit_of_a_part_hs_has_no_entry_for():
    light = ("U3", "APDS-9306", "Sensor_Optical", "APDS-9306", "ambient light sensor, i2c interface, 1.7-3.6V, DFN-6")
    (bad,) = limits(netlist([light], [("+5V", [("U3", "1", "VDD", "power_in"), ("C1", "1", "", "passive")])]))
    assert "3.6 V" in bad["message"] and "KiCad's library" in bad["basis"]
    assert pl.from_description("Sensor_Current", "INA", "Bi-Directional Current Monitor (0-26V) with I2C") is None  # the bus it measures, not its supply
    assert pl.from_description("Regulator_Switching", "X", "Buck, 3-26V input") is None


def test_a_converter_is_held_to_its_input():
    buck = ("U1", "LM2596S-5", "Regulator_Switching", "LM2596S-5", "5V, 3A Step-Down Voltage Regulator")
    on = lambda rail: limits(netlist([buck], [(rail, [("U1", "1", "VIN", "power_in"), ("C1", "1", "", "passive")])]))  # noqa: E731
    assert on("+48V")[0]["severity"] == "error" and on("+42V")[0]["severity"] == "warning" and on("+24V") == []


def test_a_5v_signal_into_a_3v6_pin():
    esp = ("U1", "ESP32-WROOM-32E", "RF_Module", "ESP32-WROOM-32E", "RF Module, ESP32-D0WD-V3 SoC")
    r = ("R1", "10k", "Device", "R", "Resistor")
    pin = lambda net: (net, [("U1", "8", "IO32", "bidirectional"), ("R1", "1", "", "passive")])  # noqa: E731
    fed = ("+3V3", [("U1", "2", "VDD", "power_in"), ("C1", "1", "", "passive")])
    two = [("U1", [("2", "VDD", "power_in"), ("8", "IO32", "bidirectional")])]
    lib = [("RF_Module", "ESP32-WROOM-32E", two[0][1]), ("Device", "R", [("1", "", "passive"), ("2", "", "passive")])]
    up = limits(netlist([esp, r], [fed, pin("/BUTTON"), ("+5V", [("R1", "2", "", "passive")])], lib))
    assert [f["rule"] for f in up] == ["signal_above_limit"] and "3.6 V" in up[0]["message"]
    # an Arduino at 5 V drives a sensor's clock input; its data line, which a sensor may only pull low, is not accused
    clock = limits(netlist([UNO, BME], [("/SCK", [("A1", "28", "D13", "bidirectional"), ("U2", "4", "SCK", "input")]), ("/SDA", [("A1", "20", "SDA/A4", "bidirectional"), ("U2", "3", "SDI", "bidirectional")]),
                                        ("+3V3", [("U2", "8", "VDD", "power_in"), ("C1", "1", "", "passive")])]))
    assert [f["net"] for f in clock] == ["/SCK"]


@pytest.mark.parametrize("net", ["VBUS_SENSE", "/VBUS_FET_OFF", "VBUS_PGOOD", "PG_15V_N"])
def test_a_net_that_only_tells_about_a_rail_is_not_the_rail(net):
    esp = ("U1", "ESP32-S3-MINI-1", "RF_Module", "ESP32-S3-MINI-1", "RF Module, ESP32-S3 SoC")
    assert limits(netlist([esp], [(net, [("U1", "5", "IO1", "bidirectional"), ("R3", "1", "", "passive")])])) == []


def test_a_board_that_carries_the_chip_is_not_the_chip():
    kit = ("U1", "PiBot V4.96 Pro (ESP32, FluidNC)", "ownlib", "PiBot", "CNC controller")
    got = pl.review(netlist([kit], [("+24V", [("U1", "1", "VCC", "power_in"), ("C1", "1", "", "passive")])]))
    assert got["findings"] == [] and got["unknown"] == ["U1"]


def test_how_far_nothing_found_goes_is_said():
    odd = ("U9", "XQ9921", "ownlib", "XQ9921", "a chip nobody has written up")
    model = netlist([BME, odd], [("+3V3", [("U2", "8", "VDD", "power_in"), ("U9", "1", "VCC", "power_in")])])
    got = review(model)
    assert got["counts"]["error"] == 0 and got["voltage_limits"]["says"] == "HS knows no voltage limit for 1 of 2 powered parts (U9)"
    assert pl.in_words(pl.review(netlist([BME], [("/VS", [("U2", "8", "VDD", "power_in"), ("C1", "1", "", "passive")])]))) == "1 is fed from a net whose voltage HS cannot tell (U2)"


def test_every_limit_has_its_makers_words():
    for p in pl.library():
        assert p["source"]["url"].startswith("http") and p["source"]["quote"] and p["supply"]["work_v"] <= p["supply"].get("abs_v", 1e9), p["id"]
