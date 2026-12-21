"""Function checks for the third machine class (geared_actuator) reusing plant_models.GearedActuator."""
from __future__ import annotations

from hardware_splicer import actuator_checks as ac, engineering_toolbelt as tb, function_checks as fc, machine_agent_loop as al


def test_geared_actuator_spec_dispatches_from_function_checks():
    req = "Build a 200 mm linear actuator shuttle with home and end limit switches; stop and sound an alarm if it jams."
    spec = fc.spec_from_facts(
        [
            {"kind": "fault", "quote": "stop and sound an alarm if it jams"},
            {"kind": "schedule", "quote": "cycle at 8 am"},
        ],
        {},
        request=req,
    )
    assert spec["class"] == "geared_actuator"
    assert spec["travel_mm"]["value"] == 200.0 and spec["travel_mm"]["source"] == "request"
    assert spec["faults"][0]["trigger"] == "jam"
    assert set(spec["faults"][0]["reactions"]) == {"stop", "alarm"}
    assert any(n["kind"] == "schedule" for n in spec["not_checked"])
    brief = fc.brief_section(spec)
    assert "function.geared_actuator" in brief and "jam_switch" in brief and "alarm" in brief


def test_geared_actuator_plant_adapter_and_shoot_through_rejection():
    spec = ac.spec_from_facts([{"kind": "fault", "quote": "stop and buzz if it jams"}], {},
                              request="Linear actuator 100 mm travel with limit switches.")
    hw = {
        "travel_mm": 100.0, "max_speed_mm_s": 25.0, "run_current_a": 1.0, "stall_current_a": 5.0,
        "outputs": {"fwd": "D5", "rev": "D6", "alarm": "D7"},
        "inputs": {"home_switch": "D2", "end_switch": "D3", "jam_switch": "D4"},
    }
    sc = next(s for s in ac.runs(spec, hw) if s["name"] == "extend_to_end" and s["label"] == "as declared")
    plant = ac.GearedActuatorPlant(hw, sc)
    fwd = 1.0
    for i in range(int(sc["seconds"] / ac.DT) + 1):
        r = plant.step(i * ac.DT, {"fwd": fwd, "rev": 0.0, "alarm": 0.0})
        if r["digital"]["end_switch"]:
            fwd = 0.0
    fails, measured = ac.judge(spec, hw, sc, plant)
    assert fails == [], (fails, measured)
    assert measured["shoot_through_events"] == 0 and measured["peak_mm"] >= 99.0

    # H-bridge shoot-through (both fwd and rev high) must fail.
    bad = ac.GearedActuatorPlant(hw, sc)
    for i in range(5):
        bad.step(i * ac.DT, {"fwd": 1.0, "rev": 1.0, "alarm": 0.0})
    bad_fails, bad_measured = ac.judge(spec, hw, sc, bad)
    assert bad_measured["shoot_through_events"] > 0
    assert any("shoot-through" in f for f in bad_fails)


def test_geared_actuator_hardware_validation_and_krt_tool_wiring():
    spec = ac.spec_from_facts([{"kind": "fault", "quote": "stop on jam"}], {},
                              request="Linear actuator with limit switches.")
    hw, fails = ac.hardware(spec, {
        "function": {"geared_actuator": {
            "travel_mm": 120, "max_speed_mm_s": 20, "run_current_a": 3.0, "stall_current_a": 2.0,
            "motor_part_number": "MISSING-M", "basis": "spec",
        }},
        "controller": {"catalog_id": "arduino_uno", "fqbn": "arduino:avr:uno", "sketch": "fw/act.ino",
                       "pins": {"fwd": "D5", "rev": "D6", "home_switch": "D2", "end_switch": "D3"}},
    }, [])
    assert hw is None
    assert any("stall_current_a" in f for f in fails)
    assert any("MISSING-M" in f for f in fails)
    assert any("jam_switch" in f for f in fails)

    assert "hs_krt_route" in tb.TOOLS
    assert "hs_krt_route" in al.ALLOWED_HS_TOOLS
