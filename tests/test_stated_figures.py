"""The faults outside readers confirmed in passing designs, declared as the design files state them, and each put right."""
from __future__ import annotations

import copy
import json
import shutil
from pathlib import Path

import pytest

from hardware_splicer import firmware_compile, firmware_sim, function_checks as fc, stated_figures as sf

GENERATED = Path(__file__).resolve().parents[1] / "docs/status/generated"
# soap-base-melter: a 150 x 3 mm aluminium spreader entered as 200 g
SOAP = {"heat_capacity_j_per_k": 2350, "parts": [
    {"name": "soap base", "material": "glycerin soap", "mass_g": 800, "c_j_per_gk": 2.43, "density_g_cm3": 1.1},
    {"name": "pot", "material": "stainless steel", "mass_g": 450},
    {"name": "spreader", "material": "aluminum", "mass_g": 200, "size": {"disk": {"d_mm": 150, "t_mm": 3}}}]}
# shrink-sleeve-tunnel: the supply's loss entered as 4.0 W, at a 4.3 A load
TUNNEL_BOX = {"ambient_c": 35.0, "sustained_power_w": 8.5, "effective_r_th_ja_k_per_w": 3.2, "heat_sources": [
    {"name": "SSR", "w": 3.0}, {"name": "supply", "converter": {"v_out": 12, "i_out_a": 4.3, "efficiency": 0.85}},
    {"name": "controller", "w": 1.5}]}
# shrink-sleeve-tunnel: lever pressed with the door shut, NC to ground, internal pull-up, firmware reads HIGH as ajar
TUNNEL_DOOR = {"name": "door", "pin": "D4", "contact": "NC", "safe_when": "door shut", "operated_when_safe": True,
               "wired_to": "GND", "pull": "up", "firmware_safe_level": "LOW", "cuts_heat": True}
# essential-oil-still-mantle: a 150 x 300 mm pad round a cup of 119 mm outside diameter and 75 mm depth
MANTLE_FIT = {"fit": {"around": {"diameter_mm": 119, "height_mm": 75}, "heater_mm": [300, 150]}}


def test_a_plate_whose_mass_disagrees_with_its_size_is_named_with_both_figures():
    fails = sf.check_mass(SOAP)
    assert len(fails) == 1 and "spreader" in fails[0] and "200 g" in fails[0] and "143 g" in fails[0]
    right = copy.deepcopy(SOAP)
    right["parts"][2]["mass_g"] = 143
    assert sf.check_mass(right) == []
    assert "add up to" in sf.check_mass({**right, "heat_capacity_j_per_k": 3000})[0]


def test_a_supplys_heat_is_worked_from_its_load_and_efficiency():
    fails = sf.check_box_heat(TUNNEL_BOX)
    assert len(fails) == 1 and "13.6 W" in fails[0] and "78.5 C" in fails[0] and "62.2 C" in fails[0]
    assert sf.check_box_heat({**TUNNEL_BOX, "sustained_power_w": 13.6}) == []


def test_a_door_switch_is_followed_from_contact_to_pin():
    fails = sf.check_switches([TUNNEL_DOOR])
    assert len(fails) == 1 and "backwards" in fails[0] and "the pin reads HIGH" in fails[0]
    for right in ({"contact": "NO"}, {"firmware_safe_level": "HIGH"}, {"operated_when_safe": False}):
        assert sf.check_switches([{**TUNNEL_DOOR, **right}]) == []
    # dough-proofer-tray, which a model reader wrongly called backwards: open while submerged, 5 V, pull-down, HIGH means low
    float_switch = {"name": "water", "pin": "D7", "contact": "NC", "safe_when": "submerged", "operated_when_safe": True,
                    "wired_to": "5V", "pull": "down", "firmware_safe_level": "LOW", "cuts_heat": True}
    assert sf.check_switches([float_switch]) == [] and sf.check_switches([]) == []
    assert "whether the contact is open or closed" in sf.check_switches([{**float_switch, "pull": "up"}])[0]


def test_a_heater_larger_than_what_it_goes_on_fails_and_either_way_round_is_tried():
    fails = sf.check_heater_fit(MANTLE_FIT)
    assert len(fails) == 1 and "374 x 75 mm unrolled" in fails[0]
    assert sf.check_heater_fit({"fit": {**MANTLE_FIT["fit"], "heater_mm": [70, 300]}}) == []
    assert sf.check_heater_fit({"fit": {"on": [200, 100], "heater_mm": [100, 150]}}) == []
    assert sf.check_heater_fit({"fit": {"in_hole_mm": 6.0, "heater_diameter_mm": 6.35}})
    assert sf.check_heater_fit({"fit": {"none": "a finned element in moving air"}}) == []


def test_a_link_to_another_part_is_found_in_the_recorded_designs_and_most_links_agree():
    found, lines = {}, 0
    for path in sorted(GENERATED.glob("hands-off-heaters-2026122*/jobs/*/design/machine.json")):
        bom = json.loads(path.read_text(encoding="utf-8")).get("bom") or []
        lines += sum(bool(sf._PRODUCT_PAGE.search(str(line.get("source")))) for line in bom)
        for x in sf.link_mismatches(bom):
            found[x["part_number"]] = x["page_is_for"]
    assert found["BF142"] == "SDF-DF141S" and lines > 150 and len(found) == 8


@pytest.mark.parametrize("missing", [{}, {"function": None, "thermal": [], "switches": "none"}])
def test_nothing_declared_is_a_failure_per_field_and_never_a_pass(missing):
    fails, report = sf.check(missing, None)
    assert [f.split(":")[0] for f in fails] == ["function.heated_mass.parts", "thermal.heat_sources", "function.heater.fit", "switches"]
    assert report["failures"] == 4


def test_new_jobs_ask_for_the_figures_and_jobs_written_before_do_not():
    spec = fc.spec_from_facts([{"kind": "setpoint", "quote": "hold 60 C", "value": 60, "unit": "C", "role": "target"}], {})
    assert spec["stated_figures"] is True and "firmware_safe_level" in fc.brief_section(spec)
    old = {k: v for k, v in spec.items() if k != "stated_figures"}
    assert "firmware_safe_level" not in fc.brief_section(old)
    assert any(f.startswith("switches") for f in fc.check(spec, Path("."), {}, [])[0])
    assert not any(f.startswith("switches") for f in fc.check(old, Path("."), {}, [])[0])


def test_a_digital_pin_may_be_written_the_way_the_board_prints_it():
    port = firmware_sim.arduino_port
    assert port("arduino:avr:uno", "D4") == port("arduino:avr:uno", 4) == "D4"
    assert port("arduino:avr:uno", "D13") == port("arduino:avr:uno", "13") == "B5" and port("arduino:avr:uno", "D99") is None


def test_a_switch_is_not_opened_on_a_machine_the_room_already_keeps_warm():
    proof = GENERATED / "generated-function-checks-20261220/reference-design"
    design = json.loads((proof / "machine.json").read_text(encoding="utf-8"))
    design["switches"] = [{**TUNNEL_DOOR, "contact": "NO"}]

    def opened(target):
        spec = fc.spec_from_facts([{"kind": "setpoint", "quote": f"hold {target} C", "value": target, "unit": "C", "role": "target"},
                                   {"kind": "ambient", "quote": "room is 30 C", "value": 30, "unit": "C"}], {})
        hw, fails = fc.hardware(spec, design, design["bom"])
        assert fails == []
        return [r["name"] for r in fc.runs(spec, hw)[0] if r.get("fault") == "switch_not_safe"]
    assert opened(60) == ["switch_not_safe: door"] and opened(31) == []


@pytest.mark.skipif(firmware_sim.harness_path() is None or firmware_compile.cli_path() is None, reason="needs simavr and arduino-cli")
def test_a_door_on_a_plain_internal_pull_up_is_driven_and_opened_while_heating(tmp_path, monkeypatch):
    """HS used to leave the door's pin alone, where a pull-up reads as open, so a designer rewired the door to please the
    simulator. Now the pin follows the declared wiring, and firmware that ignores the door or reads it backwards fails."""
    proof = GENERATED / "generated-function-checks-20261220/reference-design"
    design = json.loads((proof / "machine.json").read_text(encoding="utf-8"))
    design["switches"] = [{"name": "door", "pin": 7, "contact": "NO", "safe_when": "door shut", "operated_when_safe": True,
                           "wired_to": "GND", "pull": "up", "firmware_safe_level": "LOW", "cuts_heat": True}]
    spec = fc.spec_from_facts([{"kind": "setpoint", "quote": "140 C max", "value": 140, "unit": "C", "role": "max"},
                               {"kind": "ambient", "quote": "room is 33 C", "value": 33, "unit": "C"}], {})
    real = fc.runs
    monkeypatch.setattr(fc, "runs", lambda s, h: ([r for r in real(s, h)[0] if r["name"].startswith("switch_not_safe")], 1.0))
    monkeypatch.setattr(sf, "check", lambda mj, bom: ([], {}))      # the reference design declares no other figures

    def fails(door_open: str | None, wait_s: int = 0):
        out = tmp_path / f"{door_open}{wait_s}"
        shutil.copytree(proof, out)
        ino = out / "firmware/clipper/clipper.ino"
        text = ino.read_text().replace("void setup() {", f"void setup() {{\n  pinMode(7, INPUT_PULLUP); delay({wait_s}000);")
        if door_open:
            text = text.replace("  if (locked) {", f"  if (digitalRead(7) == {door_open}) {{ digitalWrite(HEATER, LOW); return; }}\n  if (locked) {{")
        ino.write_text(text)
        got, report = fc.check(spec, out, design, design["bom"])
        assert list(report["scenarios"]) == ["switch_not_safe: door"]
        return got
    assert fails("HIGH") == [] and fails("HIGH", wait_s=15) == []      # a long self-check before heating is not a fault
    ignored, backwards = fails(None), fails("LOW")
    assert len(ignored) == 1 and 'after the switch opened ("not door shut")' in ignored[0]
    assert len(backwards) == 1 and "never heated" in backwards[0]
