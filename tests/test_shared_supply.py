"""One supply for several devices, worked by hand and against the USB rule for a hub without its own supply."""
from __future__ import annotations

import pytest

from hardware_splicer.shared_supply import check, wire_ohm


def hub(ports):
    return check({"source": {"name": "the computer's port", "v": 5, "a": 0.5}, "margin": 0,
                  "loads": [{"name": "hub", "on": "source", "a": 0.1}, *({"name": f"device {i}", "on": "source", "a": 0.1} for i in range(ports))]})


def test_a_bus_powered_usb_hub_carries_four_devices():
    # USB 2.0 section 7.2.1.1: 500 mA from the port, 100 mA for the hub itself, 100 mA for each of at most four ports.
    assert hub(4)["ok"]
    five = hub(5)
    assert not five["ok"] and "0.60 A of 0.5 A" in five["problems"][0]


def test_works_back_through_two_converters():
    res = check({"source": {"v": 12, "a": 2}, "converters": [{"name": "5 V", "from": "source", "v": 5, "a": 2, "efficiency": 0.8}, {"name": "3.3 V", "from": "5 V", "v": 3.3, "a": 0.6, "efficiency": 0.5}],
                 "loads": [{"name": "chip", "on": "3.3 V", "w": 1}, {"name": "lamp", "on": "5 V", "w": 2}, {"name": "motor", "on": "source", "w": 6, "peak_w": 18}]})
    # chip 1 W is 2 W at 5 V; with the lamp 4 W there, 5 W at the source; with the motor 11 W, 23 W at its peak.
    rails = res["modes"][0]["rails"]
    assert rails["5 V"]["steady_a"] == pytest.approx(0.8)
    assert res["modes"][0]["source_w"] == 11
    assert rails["source"]["one_peak_a"] == pytest.approx(23 / 12, abs=0.001)
    assert res["ok"]


def test_two_motors_that_start_together_are_warned_about_and_one_that_is_too_much_is_refused():
    spec = {"source": {"v": 12, "a": 3}, "loads": [{"name": n, "on": "source", "a": 0.5, "peak_a": 2} for n in ("left", "right")]}
    res = check(spec)
    assert res["ok"] and "if every peak met" in res["warnings"][0]
    spec["source"]["a"] = 2
    assert "single peak" in check(spec)["problems"][0]


def test_modes_are_judged_one_by_one():
    spec = {"source": {"v": 5, "a": 3}, "loads": [{"name": "phone", "on": "source", "a": 2}, {"name": "heater", "on": "source", "a": 2}],
            "modes": {"working": ["phone"], "warming": ["heater"]}}
    assert check(spec)["ok"]
    spec["modes"]["both"] = ["phone", "heater"]
    assert [p.split(":")[0] for p in check(spec)["problems"]] == ["both"]


def test_the_cable_takes_its_share():
    # 24 AWG is 0.0842 ohm a metre at 20 C (published wire tables); there and back over 1 m at 40 C, 0.18 ohm. 2 A drop 0.36 V.
    assert wire_ohm(24, 1) == pytest.approx(2 * 0.0842 * 1.08, rel=0.01)
    spec = {"source": {"v": 5.1, "a": 3}, "loads": [{"name": "board", "on": "source", "a": 2, "min_v": 4.75, "cable": {"awg": 24, "m": 1}}]}
    assert check(spec)["modes"][0]["loads"][0]["gets_v"] == pytest.approx(4.74, abs=0.01)
    assert "gets 4.74 V" in check(spec)["problems"][0]


def test_the_free_margin():
    spec = {"source": {"v": 5, "a": 1}, "loads": [{"name": "x", "on": "source", "a": 0.85}]}
    assert "20% should stay free" in check(spec)["problems"][0]
    assert check({**spec, "margin": 0.1})["ok"]


@pytest.mark.parametrize("bad", [{"loads": []}, {"loads": [{"name": "x", "on": "moon", "a": 1}]}, {"loads": [{"name": "x", "on": "source", "a": 1, "w": 5}]},
                                 {"loads": [{"name": "x", "on": "source", "a": 1}] * 2}, {"converters": [{"name": "a", "from": "b", "v": 5, "efficiency": 1}, {"name": "b", "from": "a", "v": 5, "efficiency": 1}]}])
def test_refuses_a_plan_that_does_not_hang_together(bad):
    with pytest.raises(ValueError):
        check({"source": {"v": 5, "a": 1}, "loads": [{"name": "x", "on": "source", "a": 0.1}], **bad})
