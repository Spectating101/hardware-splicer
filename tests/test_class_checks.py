"""What every generated check outside heating owes the client: their figures bind, their faults run or are listed."""
from __future__ import annotations

import pytest

from hardware_splicer import actuator_checks as ac, energy_checks as ec, function_checks as fc, tank_checks as tc

CTL = {"catalog_id": "arduino_uno", "fqbn": "arduino:avr:uno", "sketch": "fw/fw.ino"}
BOM = [{"part_number": "P"}]


def _tank(**over):
    pins = over.pop("pins", {})
    return {"function": {"liquid_tank": {"capacity_l": 20, "fill_lpm": 4, "drain_lpm": 1, "drain_mode": "valve", "low_pct": 30,
                                         "high_pct": 80, "fill_part_number": "P", "basis": "x", **over}},
            "controller": {**CTL, "pins": {"fill": 5, "low_switch": 2, "high_switch": 3, **pins}}}


def test_a_tank_that_works_at_the_wrong_levels_or_size_does_not_meet_the_request():
    spec = fc.spec_from_facts([], {}, request="Keep a 20 L water tank filled between 30% and 80%.")
    assert spec["class"] == "liquid_tank" and spec["capacity_l"]["value"] == 20.0
    assert tc.hardware(spec, _tank(), BOM)[1] == []
    _, fails = tc.hardware(spec, _tank(capacity_l=5, low_pct=5, high_pct=15), BOM)
    assert [f.split(":")[0].rsplit(".", 1)[1] for f in fails] == ["low_pct", "high_pct", "capacity_l"]


def test_a_level_hs_had_to_choose_binds_nobody():
    spec = fc.spec_from_facts([], {}, request="Refill my tank when the level is low.")
    assert tc.hardware(spec, _tank(low_pct=20, high_pct=60), BOM)[1] == []


def test_a_stroke_or_a_cutoff_voltage_the_client_gave_binds_the_design():
    spec = fc.spec_from_facts([], {}, request="Linear actuator with 300 mm travel and a limit switch at each end.")
    act = {"travel_mm": 20, "max_speed_mm_s": 10, "run_current_a": 1, "stall_current_a": 2, "motor_part_number": "P", "basis": "x"}
    mj = {"function": {"geared_actuator": act}, "controller": {**CTL, "pins": {"fwd": 5, "rev": 6, "home_switch": 2, "end_switch": 3}}}
    assert any("asked for 300 mm" in f for f in ac.hardware(spec, mj, BOM)[1])

    spec = fc.spec_from_facts([], {}, request="Lead-acid battery box: disconnect at 11.5 V, reconnect at 12.6 V.")
    eb = {"capacity_wh": 100, "nominal_v": 12, "v_full": 13, "v_empty": 10, "r_internal_ohm": 0.05, "load_w": 10, "pv_charge_w": 0,
          "cutoff_v": 10.2, "reconnect_v": 10.4, "divider_ratio": 0.3, "battery_part_number": "P", "basis": "x"}
    mj = {"function": {"energy_battery": eb}, "controller": {**CTL, "pins": {"load_enable": 5, "vbus": "A0"}}}
    fails = ec.hardware(spec, mj, BOM)[1]
    assert any("asked for 11.5 V" in f for f in fails) and any("asked for 12.6 V" in f for f in fails)


def test_no_cutoff_voltage_is_invented_for_a_battery_the_client_did_not_describe():
    spec = fc.spec_from_facts([], {}, request="An 18650 battery lamp with low-voltage cut off.")
    assert spec["class"] == "energy_battery" and spec["cutoff_v"]["value"] is None and spec["cannot"] == []
    assert "yours to choose" in fc.brief_section(spec)


def test_a_length_or_volume_is_read_beside_its_own_word():
    spec = fc.spec_from_facts([], {}, request="Pusher in a 600 mm wide box, linear actuator stroke 100 mm")
    assert spec["travel_mm"]["value"] == 100.0
    spec = fc.spec_from_facts([], {}, request="Refill my tank with a 5 L/min pump, the tank holds 40 L")
    assert spec["capacity_l"]["value"] == 40.0


@pytest.mark.parametrize("request_, quote, hw, scenario", [
    ("Keep the tank level between 30% and 80%.", "if it is about to overflow, stop the pump and sound an alarm",
     {"cap_l": 10, "fill_lpm": 2, "low_pct": 30, "high_pct": 80, "overflow_pct": 95, "overflow_switch_pct": 88}, "level_switch_stuck"),
    ("Gate opener with a limit switch.", "if the limit switch fails, stop the motor and beep",
     {"travel_mm": 100, "max_speed_mm_s": 20}, "end_switch_dead"),
])
def test_a_fault_the_client_asked_about_is_run(request_, quote, hw, scenario):
    spec = fc.spec_from_facts([{"kind": "fault", "quote": quote}], {}, request=request_)
    module = {"liquid_tank": tc, "geared_actuator": ac}[spec["class"]]
    assert scenario in {r["name"] for r in module.runs(spec, hw)} and spec["not_checked"] == []


def test_a_reaction_hs_cannot_judge_is_listed_not_dropped():
    from hardware_splicer import class_checks

    run, left = class_checks.split_faults([{"quote": "q", "trigger": "jam", "reactions": ["stop", "call me"]}], {"jam": {"stop"}})
    assert run[0]["reactions"] == ["stop"] and "call me" in left[0]["why"]


def test_a_second_machine_in_the_request_is_named_for_a_person():
    spec = fc.spec_from_facts([], {}, request="A solar battery pump that refills my tank to a set level, with a low-voltage cutoff.")
    assert spec["class"] == "liquid_tank"
    assert [n["quote"] for n in spec["not_checked"] if n["kind"] == "machine"] == ["battery cut-off"]


def test_a_slow_machine_is_run_to_the_end_faster_than_real_time():
    hw = {"cap_l": 100, "fill_lpm": 2, "low_pct": 30, "high_pct": 80, "overflow_pct": 95}
    for run in tc.runs({"faults": []}, hw):
        assert run["seconds"] <= tc.MAX_RUN_S + 1
        if run["name"] == "fill_and_stop":
            litres = run["seconds"] * run["time_scale"] / 60 * 2 * run["fill_scale"]
            assert litres > 60  # 20 % to 80 % of 100 L


def _fill(hw, spec, stop_at):
    sc = next(r for r in tc.runs(spec, hw) if r["name"] == "fill_and_stop" and r["label"] == "as declared")
    plant, on = tc.LiquidTankPlant(hw, sc), True
    for i in range(int(sc["seconds"] / tc.DT) + 1):
        dig = plant.step(i * tc.DT, {"fill": 1.0 if on else 0.0})["digital"]
        on = on and not dig[stop_at]
    return tc.judge(spec, hw, sc, plant)[0]


def test_the_backup_switch_may_not_do_the_stop_switchs_work():
    spec = fc.spec_from_facts([{"kind": "fault", "quote": "if it overflows stop the pump"}], {}, request="Keep the tank level between 30% and 80%.")
    hw, fails = tc.hardware(spec, _tank(overflow_switch_pct=88, pins={"overflow_switch": 7}), BOM)
    assert fails == []
    assert _fill(hw, spec, "high_switch") == []
    assert any("past the stop level" in f for f in _fill(hw, spec, "overflow_switch"))


def test_an_input_wired_to_ground_is_driven_that_way():
    spec = fc.spec_from_facts([], {}, request="Keep the tank level between 30% and 80%.")
    hw, fails = tc.hardware(spec, _tank(active_low=["low_switch"]), BOM)
    assert fails == []
    sc = tc.runs(spec, hw)[0]
    assert tc.LiquidTankPlant(hw, sc).step(0.0, {})["digital"] == {"low_switch": False, "high_switch": False}
    assert any("active_low" in f for f in tc.hardware(spec, _tank(active_low=["lid"]), BOM)[1])


@pytest.mark.parametrize("cut, back, says", [(11.0, 12.0, None), (10.7, 12.0, "stayed enabled"), (11.4, 12.0, "above cutoff"),
                                             (11.0, 11.02, "before reconnect")])
def test_a_battery_is_cut_and_reconnected_at_the_voltages_asked_for(cut, back, says):
    spec = fc.spec_from_facts([], {}, request="12 V battery: disconnect below 11.0 V, reconnect at 12.0 V.")
    hw = {"capacity_wh": 100.0, "nominal_v": 12.0, "v_full": 12.8, "v_empty": 10.5, "r_internal_ohm": 0.05, "load_w": 15.0,
          "pv_charge_w": 40.0, "cutoff_v": 11.0, "reconnect_v": 12.0, "divider_ratio": 0.3, "full": 5.0, "outputs": {}}
    found = []
    for sc in ec.runs(spec, hw)[0]:
        plant, on = ec.EnergyBudgetPlant(hw, sc, sc["cap_scale"]), True
        for i in range(int(sc["seconds"] / ec.DT) + 1):
            v = plant.step(i * ec.DT, {"load_enable": float(on)})["analog"]["vbus"] / 0.3
            on = False if v <= cut else True if v >= back else on
        found += ec.judge(spec, hw, sc, plant)[0]
    assert (found == []) if says is None else any(says in f for f in found), found


def test_a_stroke_that_is_checked_is_not_also_listed_as_unchecked():
    said = "It slides along a rail and needs 600 mm of travel."
    spec = fc.spec_from_facts([{"kind": "setpoint", "quote": said, "value": 600, "unit": "mm", "role": "target"},
                               {"kind": "setpoint", "quote": "within 20 seconds", "value": 20, "unit": "s", "role": "max"}], {},
                              request=f"A curtain opener with limit switches. {said} It must be done within 20 seconds.")
    assert spec["travel_mm"]["value"] == 600 and [n["quote"] for n in spec["not_checked"]] == ["within 20 seconds"]


@pytest.mark.parametrize("request_, name", [
    ("A curtain opener with limit switches at both ends.", "geared_actuator"), ("Motorise my window blind motor with end switches.", "geared_actuator"),
    ("Two float switches in my water tanks, keep them filled.", "liquid_tank"), ("A desk lamp with a dimmer.", None),
    ("Sort beans by colour with a camera.", None), ("A bird feeder that opens at dawn.", None)])
def test_machines_are_recognised_in_the_words_people_use(request_, name):
    assert fc.spec_from_facts([], {}, request=request_)["class"] == name


def _curtain(spec, *, returns: bool):
    hw = {"travel_mm": 100.0, "max_speed_mm_s": 40.0, "run_current_a": 1.0, "stall_current_a": 4.0,
          "outputs": {}, "inputs": {"start_button": "D8"}}
    sc = next(r for r in ac.runs(spec, hw) if r["name"] == "go_back")
    plant, going, dig = ac.GearedActuatorPlant(hw, sc), False, {}
    for i in range(int(sc["seconds"] / ac.DT) + 1):
        going = (going or bool(dig.get("start_button"))) and not dig.get("home_switch")
        dig = plant.step(i * ac.DT, {"rev": 1.0 if going and returns else 0.0})["digital"]
    return ac.judge(spec, hw, sc, plant)[0]


def test_open_and_close_is_tested_in_both_directions():
    spec = fc.spec_from_facts([], {}, request="Open and close my curtain opener, 600 mm of travel, limit switch at each end.")
    assert spec["both_ways"] == "Open and close" and "from the end it must run back home" in fc.brief_section(spec)
    assert _curtain(spec, returns=True) == []
    assert any("not home" in f for f in _curtain(spec, returns=False))
    one = fc.spec_from_facts([], {}, request="A pusher actuator with 100 mm travel and a limit switch.")
    assert one["both_ways"] is None and "go_back" not in {r["name"] for r in ac.runs(one, {"travel_mm": 100, "max_speed_mm_s": 20})}
