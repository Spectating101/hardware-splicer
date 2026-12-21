"""Function checks for the fourth machine class (energy_battery) reusing plant_models.EnergyBudget."""
from __future__ import annotations

from hardware_splicer import energy_checks as ec, function_checks as fc


def test_energy_battery_spec_dispatches_and_catches_contradiction():
    req = "Build a 12 V solar battery node; disconnect load below 10.8 V and buzz, reconnect at 11.6 V."
    spec = fc.spec_from_facts([{"kind": "fault", "quote": "disconnect load below 10.8 V and buzz"}], {}, request=req)
    assert spec["class"] == "energy_battery"
    assert spec["cutoff_v"]["value"] == 10.8 and spec["cutoff_v"]["source"] == "request"
    assert spec["reconnect_v"]["value"] == 11.6 and spec["reconnect_v"]["source"] == "request"
    assert spec["cannot"] == []
    assert "load_off" in spec["faults"][0]["reactions"] and "alarm" in spec["faults"][0]["reactions"]
    assert "function.energy_battery" in fc.brief_section(spec)

    bad = fc.spec_from_facts([], {}, request="Solar battery cutoff at 12.0 V and reconnect at 11.0 V.")
    assert bad["class"] == "energy_battery" and len(bad["cannot"]) == 1


def test_energy_budget_plant_adapter_and_judge_contract():
    spec = ec.spec_from_facts([{"kind": "fault", "quote": "disconnect load below 10.8 V and alarm"}], {},
                              request="12 V solar battery low-voltage cutoff at 10.8 V, reconnect at 11.5 V.")
    hw = {
        "capacity_wh": 60.0, "nominal_v": 12.0, "v_full": 12.8, "v_empty": 10.5,
        "r_internal_ohm": 0.08, "load_w": 20.0, "pv_charge_w": 40.0,
        "cutoff_v": 10.8, "reconnect_v": 11.5, "divider_ratio": 0.3, "full": 5.0,
        "outputs": {"load_enable": "D5", "alarm": "D6"},
    }
    todo, _ts = ec.runs(spec, hw)
    sc = next(s for s in todo if s["name"] == "discharge_cutoff" and s["label"] == "as declared")
    plant = ec.EnergyBudgetPlant(hw, sc)
    load_on = 1.0
    alarm = 0.0
    for i in range(int(sc["seconds"] / ec.DT) + 1):
        res = plant.step(i * ec.DT, {"load_enable": load_on, "alarm": alarm})
        bus_v = res["analog"]["vbus"] / hw["divider_ratio"]
        if bus_v <= hw["cutoff_v"]:
            load_on, alarm = 0.0, 1.0
        elif bus_v >= hw["reconnect_v"]:
            load_on, alarm = 1.0, 0.0
    fails, measured = ec.judge(spec, hw, sc, plant)
    assert fails == [], (fails, measured)
    assert measured["load_off_at_end"] is True

    # Bad controller that keeps load ON forever must fail.
    bad = ec.EnergyBudgetPlant(hw, sc)
    for i in range(int(sc["seconds"] / ec.DT) + 1):
        bad.step(i * ec.DT, {"load_enable": 1.0, "alarm": 0.0})
    bad_fails, _ = ec.judge(spec, hw, sc, bad)
    assert bad_fails


def test_energy_battery_hardware_validation():
    spec = ec.spec_from_facts([], {}, request="12 V battery cutoff at 10.8 V.")
    hw, fails = ec.hardware(spec, {
        "function": {"energy_battery": {
            "capacity_wh": 50, "nominal_v": 12, "v_full": 12.8, "v_empty": 10.5,
            "r_internal_ohm": 0.1, "load_w": 10, "pv_charge_w": 20,
            "cutoff_v": 12.0, "reconnect_v": 11.0, "divider_ratio": 0.5,
            "battery_part_number": "MISSING-BAT", "basis": "spec",
        }},
        "controller": {"catalog_id": "arduino_uno", "fqbn": "arduino:avr:uno", "sketch": "fw/bms.ino",
                       "pins": {"load_enable": 5, "vbus": "A0"}},
    }, [])
    assert hw is None
    assert any("cutoff_v must be below reconnect_v" in f for f in fails)
    assert any("MISSING-BAT" in f for f in fails)
    assert any("ADC full scale" in f for f in fails)
