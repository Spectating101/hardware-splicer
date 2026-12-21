"""Function checks for the second machine class (liquid_tank) reusing plant_models.LiquidTank."""
from __future__ import annotations

from hardware_splicer import function_checks as fc, prompt_to_job as ptj, tank_checks as tc


def test_liquid_tank_spec_dispatches_from_function_checks():
    req = "Keep a 20 L water tank filled between 25% and 80%; stop the pump if the source runs dry and sound an alarm."
    spec = fc.spec_from_facts(
        [
            {"kind": "fault", "quote": "stop the pump if the source runs dry and sound an alarm"},
            {"kind": "schedule", "quote": "check at 6 am"},
        ],
        {},
        request=req,
    )
    assert spec["class"] == "liquid_tank"
    assert spec["low_pct"]["value"] == 25.0 and spec["low_pct"]["source"] == "request"
    assert spec["high_pct"]["value"] == 80.0 and spec["high_pct"]["source"] == "request"
    assert spec["capacity_l"]["value"] == 20.0
    assert spec["overflow_pct"]["source"].startswith("HS default")
    assert spec["cannot"] == []
    assert spec["faults"][0]["trigger"] == "dry_run"
    assert set(spec["faults"][0]["reactions"]) == {"fill_off", "alarm"}
    assert any(n["kind"] == "schedule" for n in spec["not_checked"])
    brief = fc.brief_section(spec)
    assert "function.liquid_tank" in brief and "dry_switch" in brief and "alarm" in brief


def test_liquid_tank_contradiction_and_defaults():
    bad = fc.spec_from_facts([], {}, request="Fill the tank below 85% and stop at 60%.")
    assert bad["class"] == "liquid_tank" and len(bad["cannot"]) == 1

    # No temperature, no tank: still class None.
    none_spec = fc.spec_from_facts([{"kind": "fault", "quote": "if button stuck then beep"}], {}, request="Make a beep box")
    assert none_spec["class"] is None


def test_liquid_tank_plant_adapter_and_judge_contract():
    spec = tc.spec_from_facts([], {}, request="Keep a 10 L tank between 30% and 80%, sound an alarm if dry run.")
    hw = {
        "cap_l": 10.0, "fill_lpm": 2.0, "drain_lpm": 0.5, "drain_mode": "overflow",
        "low_pct": 30.0, "high_pct": 80.0, "overflow_pct": 95.0,
        "outputs": {"fill": "D5", "alarm": "D6"},
        "inputs": {"low_switch": "D2", "high_switch": "D3", "dry_switch": "D4"},
    }
    sc = next(s for s in tc.runs(spec, hw) if s["name"] == "fill_and_stop" and s["label"] == "as declared")
    plant = tc.LiquidTankPlant(hw, sc)

    # Healthy fill-and-stop hysteresis run.
    filling = True
    for i in range(int(sc["seconds"] / tc.DT) + 1):
        t = i * tc.DT
        res = plant.step(t, {"fill": 1.0 if filling else 0.0, "alarm": 0.0})
        if res["digital"]["high_switch"]:
            filling = False
        elif res["digital"]["low_switch"]:
            filling = True
    fails, measured = tc.judge(spec, hw, sc, plant)
    assert fails == [], (fails, measured)
    assert measured["peak_level_pct"] >= 79.0 and measured["overflowed"] is False

    # Bad controller that never turns off must fail overflow/tail check.
    bad_plant = tc.LiquidTankPlant(hw, sc)
    for i in range(int(sc["seconds"] / tc.DT) + 1):
        bad_plant.step(i * tc.DT, {"fill": 1.0, "alarm": 0.0})
    bad_fails, _ = tc.judge(spec, hw, sc, bad_plant)
    assert bad_fails


def test_liquid_tank_hardware_validation_checks_bom_and_pins():
    spec = tc.spec_from_facts([{"kind": "fault", "quote": "stop pump on dry run"}], {}, request="Keep tank between 30% and 80%.")
    hw, fails = tc.hardware(spec, {
        "function": {"liquid_tank": {
            "capacity_l": 10, "fill_lpm": 2, "drain_lpm": 0.5, "drain_mode": "overflow",
            "low_pct": 30, "high_pct": 80, "fill_part_number": "MISSING-PUMP", "basis": "spec",
        }},
        "controller": {"catalog_id": "arduino_uno", "fqbn": "arduino:avr:uno", "sketch": "fw/tank.ino",
                       "pins": {"fill": "D5", "low_switch": "D2", "high_switch": "D3"}},
    }, [])
    assert hw is None
    assert any("MISSING-PUMP" in f for f in fails)
    assert any("dry_switch" in f for f in fails)


def test_scope_prompt_surfaces_real_generator_tools():
    scope = ptj.scope_prompt("Design a battery-powered RP2040 PCB enclosure with a printable mount under US$50.")
    tools = set(scope["recommended_tools"])
    for expected in (
        "hs_prior_art_search", "hs_component_board", "hs_adapter_bracket",
        "hs_check_board_parts", "hs_harness_check", "hs_route_economics", "hs_bom_pricing_audit",
    ):
        assert expected in tools
