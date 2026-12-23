"""Tests for salvage_spec: donor provides validation, worst-case checks, and first_tests enforcement."""
from __future__ import annotations

import copy

from hardware_splicer import salvage_spec
from hardware_splicer.junk_catalogue import catalogue
from hardware_splicer.salvage_spec import (
    check_first_tests,
    check_salvaged_bom,
    first_tests,
    worst_case_params,
)


def _passing_design() -> tuple[list[dict], str]:
    bom = [
        {
            "part": "Salvaged 24 V 10 A PSU from broken 3D printer",
            "maker": "Creality / Mean Well pull",
            "part_number": "LRS-350-24-PULL",
            "origin": "salvaged",
            "donor": "printer-3d-broken",
            "provides": "psu_24v",
            "requires": {"v_out": 24, "i_out_a": 10},
            "qty": 1,
            "unit_price_ntd": 650,
            "source": "https://www.ruten.com.tw/",
        },
        {
            "part": "Salvaged 2020/2040 aluminum extrusion frame",
            "maker": "Creality pull",
            "part_number": "ENDER3-FRAME-PULL",
            "origin": "salvaged",
            "donor": "printer-3d-broken",
            "provides": "aluminum_frame",
            "qty": 1,
            "unit_price_ntd": 500,
            "source": "https://www.ruten.com.tw/",
        },
        {
            "part": "Pulled 12 V server rack cooling fan",
            "maker": "Delta pull",
            "part_number": "PFC1212DE-PULL",
            "origin": "salvaged",
            "donor": "server-rack-fans",
            "provides": "cooling_blower",
            "requires": {"v_nom": 12, "i_draw_a": 4.0},
            "qty": 1,
            "unit_price_ntd": 150,
            "source": "https://shopee.tw/",
        },
        {
            "part": "ATmega2560 controller",
            "maker": "Arduino",
            "part_number": "A000067",
            "origin": "new",
            "qty": 1,
            "unit_price_ntd": 950,
            "source": "https://www.digikey.tw/",
        },
    ]
    test_proc = (
        "# Test Procedure\n"
        "- FT-PRINTER3D-PSU: isolate 24 V PSU and measure 24.0 V output under dummy load.\n"
        "- FT-PRINTER3D-STEPPER: check coil continuity across NEMA 17 pairs and smooth rolling.\n"
        "- FT-SRVFAN-SPIN: spin on bench 12 V current-limited supply and verify PWM + tach.\n"
    )
    return bom, test_proc


def test_passing_salvaged_design_and_worst_case_params():
    cat = catalogue()
    bom, test_proc = _passing_design()

    assert check_salvaged_bom(bom, cat) == []
    assert check_first_tests(bom, cat, test_proc) == []

    fts = first_tests(bom, cat)
    assert fts == ["FT-PRINTER3D-PSU", "FT-PRINTER3D-STEPPER", "FT-SRVFAN-SPIN"]

    wc = worst_case_params(bom, cat)
    assert set(wc.keys()) == {0, 1, 2}
    assert wc[0]["donor"] == "printer-3d-broken"
    assert wc[0]["provides"] == "psu_24v"
    assert wc[0]["params"]["v_out"] == 24.0
    assert wc[0]["params"]["i_out_a"] == 10.0
    # Higher-is-worse param i_draw_a picks upper bound 4.0 A; capacity param airflow_cfm picks lower bound 60
    assert wc[2]["params"]["v_nom"] == 12.0
    assert wc[2]["params"]["i_draw_a"] == 4.0
    assert wc[2]["params"]["airflow_cfm"] == 60.0


def test_planted_fault_unknown_provides_key_fails():
    cat = catalogue()
    bom, _ = _passing_design()
    bad = copy.deepcopy(bom)
    bad[0]["provides"] = "flux_capacitor_24v"

    failures = check_salvaged_bom(bad, cat)
    assert any("provides" in f and "flux_capacitor_24v" in f for f in failures), failures


def test_planted_fault_requirement_above_donor_worst_end_fails():
    cat = catalogue()
    bom, _ = _passing_design()
    bad = copy.deepcopy(bom)
    # 12 A load on a 10-14.6 A PSU must fail because worst end is 10 A
    bad[0]["requires"] = {"v_out": 24, "i_out_a": 12}

    failures = check_salvaged_bom(bad, cat)
    assert any("i_out_a" in f and "12" in f and "10" in f for f in failures), failures


def test_planted_fault_higher_is_worse_limit_exceeded_fails():
    cat = catalogue()
    bom, _ = _passing_design()
    bad = copy.deepcopy(bom)
    # Fan can draw up to 4.0 A, so a 3.0 A fuse/branch limit must fail
    bad[2]["requires"] = {"v_nom": 12, "i_draw_a": 3.0}

    failures = check_salvaged_bom(bad, cat)
    assert any("i_draw_a" in f and "4" in f and "3" in f for f in failures), failures


def test_planted_fault_missing_first_test_in_test_procedure_fails():
    cat = catalogue()
    bom, test_proc = _passing_design()
    truncated = test_proc.replace("FT-SRVFAN-SPIN", "FT-OMITTED")

    failures = check_first_tests(bom, cat, truncated)
    assert len(failures) == 1
    assert "FT-SRVFAN-SPIN" in failures[0]


def test_planted_fault_salvaged_power_motion_thermal_without_requires_fails():
    cat = catalogue()
    bom, _ = _passing_design()
    bad = copy.deepcopy(bom)
    del bad[0]["requires"]

    failures = check_salvaged_bom(bad, cat)
    assert any("requires" in f and "psu_24v" in f for f in failures), failures


def test_planted_fault_disallowed_or_unknown_donor_fails():
    cat = catalogue()
    bom, _ = _passing_design()
    bad = copy.deepcopy(bom)
    bad[0]["donor"] = "microwave-oven"

    failures = check_salvaged_bom(bad, cat)
    assert any("microwave-oven" in f for f in failures), failures


def test_prompt_to_job_brief_exposes_provides_and_requires():
    from hardware_splicer import prompt_to_job as ptj

    scope = ptj.scope_prompt("Build a 24 V 10 A gantry controller with cooling fan and Linux host.")
    brief = ptj._render_brief(scope, "Gantry Test")
    assert '"provides"' in brief
    assert '"requires"' in brief
    assert "psu_24v" in brief or "cooling_blower" in brief


def test_wired_suite_check_salvage_and_kit_enforces_spec_and_first_tests(tmp_path):
    import importlib.util
    import json
    from pathlib import Path

    suite_path = Path(__file__).resolve().parents[1] / "projects" / "make-it-work" / "salvage-fabricator" / "acceptance.py"
    spec = importlib.util.spec_from_file_location("salvage_fab_acc_unit", suite_path)
    acc = importlib.util.module_from_spec(spec)
    assert spec and spec.loader
    spec.loader.exec_module(acc)

    bom, test_proc = _passing_design()
    # Make >= 50% salvaged (3 of 4 lines) and valid dock + kit files
    mj = {
        "dock": {
            "upstream_station": "seed-homelab",
            "upstream_bay": 3,
            "supply_v": 24.0,
            "max_current_a": 3.0,
            "interlock_signal": "safe_ok",
        },
        "bom": bom,
        "quote": {"total_ntd": 2250},
    }
    design = tmp_path / "design"
    design.mkdir()
    for name in ("wiring.md", "panel_layout.svg", "params.md"):
        (design / name).write_text("x" * 300, encoding="utf-8")
    (design / "test_procedure.md").write_text(test_proc.ljust(300, " "), encoding="utf-8")
    (design / "machine.json").write_text(json.dumps(mj), encoding="utf-8")

    failures: list[str] = []
    report: dict = {}
    acc.check_salvage_and_kit(mj, design, failures, report)
    # Donor spec and first tests are satisfied; the salvaged frame still needs geometry evidence.
    assert failures == ["salvage geometry ENDER3-FRAME-PULL HOLD: mechanical salvage needs geometry and "
                        "salvage_interfaces declaration"], failures

    # Missing first test ID fails suite
    (design / "test_procedure.md").write_text("x" * 300, encoding="utf-8")
    failures_ft: list[str] = []
    acc.check_salvage_and_kit(mj, design, failures_ft, {})
    assert any("FT-PRINTER3D-PSU" in f for f in failures_ft), failures_ft

    # Requirement above worst end fails suite
    (design / "test_procedure.md").write_text(test_proc.ljust(300, " "), encoding="utf-8")
    bad_mj = copy.deepcopy(mj)
    bad_mj["bom"][0]["requires"] = {"v_out": 24, "i_out_a": 12}
    failures_req: list[str] = []
    acc.check_salvage_and_kit(bad_mj, design, failures_req, {})
    assert any("i_out_a" in f and "12" in f for f in failures_req), failures_req



def _toaster(select=None, r_min=30.0):
    line = {"origin": "salvaged", "donor": "toaster-oven-used", "provides": "reflow_heater_chamber",
            "part_number": "TOASTER-HEATER", "requires": {"r_cold_ohm": r_min, "v_supply": 220}}
    if select is not None:
        line["select"] = select
    return line


def test_select_narrows_worst_case_to_the_donor_chosen_at_pickup():
    assert any("r_cold_ohm" in f and "select" in f for f in salvage_spec.check_salvaged_bom([_toaster()]))
    assert salvage_spec.check_salvaged_bom([_toaster({"r_cold_ohm": [32, 40]})]) == []
    wc = salvage_spec.worst_case_params([_toaster({"r_cold_ohm": [32, 40]})])
    assert wc[0]["params"]["r_cold_ohm"] == 32 and wc[0]["selected"] == {"r_cold_ohm": [32.0, 40.0]}


def test_select_outside_donor_range_or_unknown_param_fails():
    out = salvage_spec.check_salvaged_bom([_toaster({"r_cold_ohm": [50, 60]})])
    assert any("outside the donor range" in f for f in out)
    out = salvage_spec.check_salvaged_bom([_toaster({"v_in": [220, 240]})])
    assert any("not a rating this donor specifies" in f for f in out)


def test_select_widening_cannot_loosen_the_check():
    # a select wider than the donor range is clipped to it, so the worst case stays the donor's
    out = salvage_spec.check_salvaged_bom([_toaster({"r_cold_ohm": [0, 100]})])
    assert any("worst-case 8" in f for f in out)


def test_select_requires_a_pickup_check_in_the_procedure():
    bom = [_toaster({"r_cold_ohm": [32, 40]})]
    assert salvage_spec.pickup_checks(bom) == ["PICKUP-TOASTER-HEATER-R_COLD_OHM"]
    missing = salvage_spec.check_first_tests(bom, None, "nothing")
    assert "test_procedure.md missing required pickup check (donor selection) 'PICKUP-TOASTER-HEATER-R_COLD_OHM'" in missing
    ok = "\n".join(salvage_spec.first_tests(bom) + ["PICKUP-TOASTER-HEATER-R_COLD_OHM: meter reads 32-40 ohm cold"])
    assert salvage_spec.check_first_tests(bom, None, ok) == []


def test_salvage_share_counts_each_donor_device_once():
    phone = {"origin": "salvaged", "donor": "phone-android-cracked"}
    bom = [dict(phone, provides=k) for k in ("camera", "display", "speaker_mic", "wifi_compute")]
    bom += [{"origin": "new", "part_number": f"N{i}"} for i in range(3)]
    share = salvage_spec.salvage_share(bom)
    assert (share["donor_units"], share["new_lines"]) == (1, 3) and share["share"] == 0.25
    bom[1]["donor_unit"] = 2  # a second phone really is a second donor
    assert salvage_spec.salvage_share(bom)["donor_units"] == 2


def test_line_bundling_another_donor_part_fails():
    line = {"origin": "salvaged", "donor": "printer-3d-broken", "provides": "aluminum_frame",
            "part": "2020/2040 gantry, Z leadscrews and NEMA17 steppers"}
    out = salvage_spec.check_salvaged_bom([line])
    assert any("stepper_linear" in f and "own line" in f for f in out), out
    line["part"] = "2020/2040 gantry extrusions"
    assert not any("own line" in f for f in salvage_spec.check_salvaged_bom([line]))
    # outputs of one ATX supply share a pattern and are not bundling
    atx = {"origin": "salvaged", "donor": "pc-power-supply", "provides": "psu_atx_12v",
           "part": "ATX PSU 12 V output", "requires": {"v_out": 12, "i_out_a": 2}}
    assert not any("own line" in f for f in salvage_spec.check_salvaged_bom([atx]))


def test_donor_condition_and_unrated_parts_are_not_bundling():
    laptop = {"origin": "salvaged", "donor": "laptop", "provides": "wifi_compute",
              "part": "Dead laptop (dead battery, cracked case) showing the phone camera stream"}
    phone = {"origin": "salvaged", "donor": "phone-android-cracked", "provides": "camera",
             "part": "Cracked-screen Android phone streaming its rear camera"}
    assert not any("own line" in f for f in salvage_spec.check_salvaged_bom([laptop, phone]))
    laptop["part"] = "Laptop board running on its own battery"
    assert any("own line" in f for f in salvage_spec.check_salvaged_bom([laptop]))


def test_heater_power_at_supply_needs_a_selected_unit():
    toaster = {"origin": "salvaged", "donor": "toaster-oven-used", "provides": "reflow_heater_chamber",
               "part_number": "OVEN", "requires": {"r_cold_ohm": 8, "v_supply": 220}}
    out = salvage_spec.check_salvaged_bom([toaster])
    assert any("6050 W" in f and "burn out" in f for f in out), out
    toaster["select"] = {"r_cold_ohm": [32, 40]}
    toaster["requires"]["r_cold_ohm"] = 32
    assert salvage_spec.check_salvaged_bom([toaster]) == []
    del toaster["requires"]["v_supply"]
    assert any("v_supply" in f for f in salvage_spec.check_salvaged_bom([toaster]))


def test_rated_line_must_state_core_ratings():
    stepper = {"origin": "salvaged", "donor": "printer-3d-broken", "provides": "stepper_linear",
               "requires": {"stepper_count": 2}}
    out = salvage_spec.check_salvaged_bom([stepper])
    assert any("must state the donor ratings" in f and "i_phase_a" in f and "v_nom" in f for f in out), out


def test_merged_new_lines_count_as_each_part():
    bom = [{"origin": "new", "part_number": "ESTOP + KSD301 + V-15"}, {"origin": "new", "part_number": "RELAY"}]
    assert salvage_spec.salvage_share(bom)["new_lines"] == 4


def test_bought_parts_a_donor_could_supply_must_say_why_not():
    cat = {"devices": [{"id": "server-rack-fans", "provides": [{"key": "cooling_blower", "kind": "fan", "params": {}}]},
                       {"id": "pc-power-supply", "provides": [{"key": "psu_atx_12v", "kind": "psu", "params": {}}]}]}
    bom = [{"part_number": "FAN", "origin": "new", "part": "120 mm 12 V fan (enclosure exhaust)"},
           {"part_number": "PSU", "origin": "new", "part": "Always-on 12 V 5 A DIN rail supply",
            "why_not_salvaged": "must stay powered when the salvaged ATX supply's PS_ON drops"},
           # what a part switches or protects does not make it that part
           {"part_number": "RLY", "origin": "new", "part": "12 VDC 10 A relay for the fan and heater bus"},
           {"part_number": "FUSE", "origin": "new", "part": "3 A blade fuse (cooling blower branch)"},
           {"part_number": "BRK", "origin": "new", "part": "NEMA 17 motor bracket with M3 screws"},
           {"part_number": "X", "origin": "salvaged", "donor": "server-rack-fans", "part": "server fan"}]
    failures = salvage_spec.check_bought_lines(bom, cat)
    assert len(failures) == 1 and "(FAN)" in failures[0] and "server-rack-fans" in failures[0], failures
    # a reason too short to say anything does not count
    bom[0]["why_not_salvaged"] = "cheaper"
    assert len(salvage_spec.check_bought_lines(bom, cat)) == 1
    bom[0]["why_not_salvaged"] = "the server fans draw 1.5 A, over the 0.5 A branch this enclosure fan sits on"
    assert salvage_spec.check_bought_lines(bom, cat) == []
    # no catalogued donor of that kind: nothing to explain
    assert salvage_spec.check_bought_lines([{"part_number": "P", "origin": "new", "part": "12 V pump"}], cat) == []


def test_a_bought_part_is_what_its_name_ends_on():
    kinds = salvage_spec.bought_line_kinds
    # accessories, wire counts, labels and joined lines do not hide the part
    assert kinds({"part": "120 mm 12 V fan with guard"}) == {"fan"}
    assert "motor" in kinds({"part": "4-wire stepper motor"})
    assert kinds({"part": "24 V PSU + 3 A fuse"}) == {"psu"}
    assert kinds({"part": "ATmega2560 controller + RAMPS stepper carrier + spindle shunt amp"}) == set()
    assert kinds({"part": "(New) 120 mm 12 V fan"}) == {"fan"}
    assert kinds({"part": "Power: Mean Well LRS-350-24 PSU"}) == {"psu"}
    assert kinds({"part": "AC to DC 12 V 5 A power supply"}) == {"psu"}
    assert kinds({"part": "linear rails"}) == {"motion"} and kinds({"part": "120 mm fan kit"}) == {"fan"}
    assert kinds({"part_number": "LRS-350-24", "part": "Mean Well 24 V 14.6 A module"}) == {"psu"}
    assert kinds({"part": "   ", "item": "120 mm fan"}) == {"fan"} and kinds({"description": "webcam"}) == {"sensor"}
    # what a part switches, drives, guards or holds is not the part
    for name in ("stepper driver", "fan relay", "heater contactor", "fan grille", "camera mount", "M3 screw kit",
                 "SMD 2020 RGB LED", "USB-to-UART adapter", "current monitor IC", "relay for the heater",
                 "RAMPS stepper carrier", "spindle shunt amp", "stepper shaft coupler"):
        assert kinds({"part": name}) == set(), name
    # where a part sits is not what it is (a held-out designer had to justify not salvaging a diode, 18 Dec 2026)
    for name in ("1N5819 Schottky diode across the pump (flyback)", "1 ohm 2 W current sense shunt in the pump return",
                 "Inline 3 A blade fuse at the battery positive", "3 A fuse holder near battery",
                 "TVS diode between battery and controller"):
        assert kinds({"description": name}) == set(), name
    assert kinds({"description": "12 V pump in a PP box"}) == {"pump"}
    assert kinds({"description": "Li-ion battery at 3.6 V"}) == {"battery"}
    # ... but a short place word that is a unit or a verb particle does not hide the part (Gemini, 18 Dec 2026)
    assert "fan" in kinds({"description": "4 in axial cooling fan"})
    assert kinds({"description": "12 V at 5 A power supply"}) == {"psu"}
    assert kinds({"description": "Plug in 12 V power supply"}) == {"psu"}
    assert "fan" in kinds({"description": "Built in brushless fan"})
    # a discrete part named for its load is not that load, before or after a colon (coffee cooler, 18 Dec 2026)
    for name in ("Schottky diode: 4 motor flyback, 1 fan flyback", "1 ohm 5 W 5% motor current sense resistor",
                 "Pump MOSFET module", "100 nF motor noise capacitor"):
        assert kinds({"description": name}) == set(), name
    assert kinds({"description": "Motor: 24 V DC brushed motor"}) == {"motor"}
    assert kinds({"description": "JGB37-520 24 V DC gearmotor, 20 rpm"}) == {"motor"}
    # a divider that reads a battery's voltage is two resistors, not a battery (solar feeder, 18 Dec 2026)
    assert kinds({"item": "Battery sense divider 47k/12k", "part_number": "RES-47K-12K"}) == set()
    assert kinds({"item": "12.8 V 7 Ah LiFePO4 battery"}) == {"battery"}


def test_a_reason_that_is_not_text_does_not_count():
    cat = {"devices": [{"id": "server-rack-fans", "provides": [{"key": "cooling_blower", "kind": "FAN", "params": {}}]}]}
    line = {"part_number": "FAN", "origin": "new", "part": "120 mm fan", "why_not_salvaged": list(range(12))}
    assert len(salvage_spec.check_bought_lines([line], cat)) == 1  # also: catalogue kinds match case-blind


def test_a_mechanism_housing_is_not_an_enclosure_but_a_control_housing_is():
    from hardware_splicer import salvage_spec as ss
    for part in ("CNC Machined 6061-T6 Joint Housings, Flanges & Shaft Couplers", "J2 elbow housing",
                 "Bearing housing for J1", "Gearbox housing"):
        assert "enclosure" not in ss.bought_line_kinds({"part": part}), part
    assert "enclosure" not in ss.bought_line_kinds({"part": "machined part", "part_number": "J2-ELBOW-HOUSING"})
    for part in ("Control housing, IP54", "Steel enclosure 400x300", "19-inch chassis"):
        assert "enclosure" in ss.bought_line_kinds({"part": part}), part


def test_salvage_labour_counts_each_donor_once_and_each_salvaged_line():
    from hardware_splicer import salvage_spec as ss
    bom = [{"origin": "salvaged", "donor": "printer-3d-broken", "part_number": "A"},
           {"origin": "salvaged", "donor": "printer-3d-broken", "part_number": "B"},
           {"origin": "salvaged", "donor": "printer-3d-broken", "donor_unit": 2, "part_number": "C"},
           {"origin": "salvaged", "source": "donor:pc-power-supply", "part_number": "D"},
           {"origin": "salvaged", "part_number": "E"},  # no donor named: its own device, not free
           {"origin": "new", "part_number": "F"}, "not a line"]
    out = ss.salvage_labour(bom)
    assert out["donor_units"] == 4 and out["salvaged_lines"] == 5
    assert out["hours"] == 4 * ss.TEARDOWN_H_PER_DONOR + 5 * ss.FIRST_TEST_H_PER_LINE
    assert out["ntd"] == out["hours"] * ss.LABOUR_RATE_NTD
    assert ss.salvage_labour([]) == {"donor_units": 0, "salvaged_lines": 0, "hours": 0.0, "ntd": 0.0}


def test_valves_level_and_thermal_switches_and_traction_controllers_are_donor_parts():
    kinds = salvage_spec.bought_line_kinds
    positives = [
        ("12 V normally-closed plastic solenoid valve", {"valve"}),
        ("Washing machine inlet valve", {"valve"}),
        ("Dehumidifier float switch", {"level_switch"}),
        ("Non-contact liquid level switch", {"level_switch"}),
        ("Kettle thermal cutoff", {"thermal_cutoff"}),
        ("KSD301 bimetal thermostat", {"thermal_cutoff"}),
        ("120 C thermal cutout", {"thermal_cutoff"}),
        ("Tank float sensor", {"level_switch"}),
        ("48 V VESC", {"driver"}),
        ("Brushless DC controller", {"driver"}),
        ("Hair dryer thermal fuse", {"thermal_cutoff"}),
        ("Bimetal switch 85 C", {"thermal_cutoff"}),
        ("BLDC hub motor controller", {"driver"}),
        ("36 V e-bike controller", {"driver"}),
        ("48 V brushless ESC", {"driver"}),
    ]
    for part, expected in positives:
        assert kinds({"part": part}) == expected, part
    negatives = [
        "3/4 in brass check valve", "1/2 in stainless ball valve", "Solenoid valve driver board",
        "Flyback diode across each valve", "120 V mains power switch", "12 mm momentary push button",
        "CNC limit switch", "Magnetic reed switch", "4-position DIP switch", "Logic-level MOSFET, fan switch",
        "2 A fast 5 x 20 mm fuse", "3 A blade fuse", "NEMA 17 stepper driver", "MOSFET H-bridge board",
        "Gravity MOSFET power controller for the pump", "Controller, powered at VIN from the 12 V rail",
        "Waterproof power switch and momentary start button", "W1209 digital thermostat module",
        "Wi-Fi smart thermostat", "Rice cooker thermostat", "Analog water level sensor",
    ]
    for part in negatives:
        assert kinds({"part": part}) == set(), part
    # Naming a load still does not make a controller that load: these stay what they were.
    assert kinds({"part": "PID heater controller"}) == set()
    assert kinds({"part": "BLDC motor controller"}) == {"driver"}
    assert kinds({"part": "solar charge controller"}) == set()


def test_a_donors_first_test_is_asked_for_only_with_the_part_it_is_about():
    line = {"part_number": "ADAPTER-12V", "origin": "salvaged", "donor": "wifi-router", "provides": "power_supply_mains"}
    assert first_tests([line]) == ["FT-ROUTER-PSU"]
    assert check_first_tests([line], None, "[FT-ROUTER-PSU] read the label") == []
    assert any("FT-ROUTER-PSU" in f for f in check_first_tests([line], None, "nothing"))
    both = [line, {**line, "part_number": "ROUTER", "provides": "router_linux"}]
    assert sorted(first_tests(both)) == ["FT-ROUTER-OPENWRT", "FT-ROUTER-PSU"]
    # a line that does not say what it takes, and a part no test is about, need all of the donor's tests
    assert len(first_tests([{**line, "provides": None}])) == 2
    assert len(first_tests([{**line, "donor": "robot-vacuum-lidar-xiaomi-roborock", "provides": "suction_fan"}])) == 4
