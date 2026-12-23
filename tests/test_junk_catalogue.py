"""The junk catalogue: vacuum donors carry OOMWOO's module data, and a mapping rover can come from two donors."""
from __future__ import annotations

import json
from pathlib import Path

from hardware_splicer.junk_catalogue import DATA, catalogue, lookup

OOMWOO = DATA.parent / "third_party" / "oomwoo"


def test_a_mapping_rover_comes_from_a_lidar_vacuum_and_a_phone():
    plan = lookup(["lidar_2d", "drive_motors_encoded", "battery_pack", "camera", "wifi_compute"])
    assert not plan["not_covered_by_junk"]
    assert [step["device"] for step in plan["donor_plan"]] == ["robot-vacuum-lidar-xiaomi-roborock", "phone-android-cracked"]
    assert set(plan["donor_plan"][0]["covers"]) == {"lidar_2d", "drive_motors_encoded", "battery_pack"}


def test_seed_homelab_bootstrap_comes_from_surplus_donors():
    plan = lookup([
        "linux_host",
        "high_current_dc_12v",
        "high_current_dc_24v",
        "aluminum_frame",
        "cooling_blower",
        "camera",
    ])
    assert not plan["not_covered_by_junk"]
    donors = {step["device"] for step in plan["donor_plan"]}
    assert {"office-minipc-optiplex", "server-psu-12v", "printer-3d-broken", "server-rack-fans", "phone-android-cracked"} <= donors


def test_reflow_heater_chamber_resolves_toaster_oven_donor():
    plan = lookup(["reflow_heater_chamber"])
    assert not plan["not_covered_by_junk"]
    assert plan["donor_plan"][0]["device"] == "toaster-oven-used"


def test_every_capability_a_device_gives_is_declared_and_used():
    cat = catalogue()
    given = {c for d in cat["devices"] for c in d["gives"]}
    assert given <= set(cat["capabilities"])
    assert set(cat["capabilities"]) <= given


def test_oomwoo_modules_are_attributed_and_match_the_catalogue():
    snap = json.loads((OOMWOO / "SNAPSHOT.json").read_text())
    assert snap["license"].startswith("Apache-2.0") and (OOMWOO / "LICENSE").read_text().lstrip().startswith("Apache License")
    modules = json.loads((OOMWOO / "parts.json").read_text())["modules"]
    caps = set(catalogue()["capabilities"])
    for m in modules:
        assert m["capability"] in caps and m["source"].startswith("https://github.com/makerspet/oomwoo/blob/")
        if "cad" in m:
            assert len(m["cad_sha256"]) == 64 and len(m["envelope_mm"]) == 3
    fans = [m for m in modules if m["capability"] == "suction_fan"]
    assert all(lo <= hi for m in fans for lo, hi in [m["rated_kpa"]])


def test_vacuum_rover_package_prices_both_routes_from_cited_listings():
    root = Path(__file__).resolve().parents[1] / "projects" / "hs-rover-vac-a"
    bom = json.loads((root / "bom.json").read_text())
    for route in ("route_a", "route_b"):
        lines = bom[route]
        assert all(l["source"].startswith("https://") for l in lines)
        assert sum(l["qty"] * l["unit_usd"] for l in lines) < 50
        donors = {l["donor"] for l in lines if l.get("origin") == "salvaged"}
        assert donors == {"robot-vacuum-lidar-xiaomi-roborock", "phone-android-cracked"}
        assert all(d in {x["id"] for x in catalogue()["devices"]} for d in donors)
    assert len(bom["route_b"]) > len(bom["route_a"])


APPLIANCE_DONORS = {"dehumidifier-used", "washing-machine-top-load", "hair-dryer-used", "hot-water-dispenser-kettle",
                    "rice-cooker-used", "car-wiper-window-motor", "cordless-drill-dead-battery",
                    "electric-scooter-ebike-scrap"}


def test_a_heated_water_rig_comes_from_household_appliances():
    plan = lookup(["heater_element", "solenoid_valve", "level_switch", "thermal_cutoff"])
    assert not plan["not_covered_by_junk"]
    assert {step["device"] for step in plan["donor_plan"]} <= APPLIANCE_DONORS


def test_each_new_appliance_capability_has_an_appliance_donor():
    for need in ("heater_element", "solenoid_valve", "level_switch", "humidity_sensor", "thermal_cutoff", "ac_motor",
                 "worm_gear_motor_12v", "brushed_gearmotor_tool", "motor_controller"):
        assert {hit["device"] for hit in lookup([need])["by_need"][need]} & APPLIANCE_DONORS, need


def test_appliance_donors_carry_no_invented_price_and_say_how_to_test_them():
    devices = {d["id"]: d for d in catalogue()["devices"]}
    assert APPLIANCE_DONORS <= set(devices)
    for dev_id in APPLIANCE_DONORS:
        dev = devices[dev_id]
        assert dev["price_seen"] is None and "sources" not in dev, dev_id
        assert dev["hazards"] and dev["first_tests"], dev_id
        assert all(t.startswith("[FT-") for t in dev["first_tests"]), dev_id
        assert {p["key"] for p in dev["provides"]} <= set(dev["gives"]), dev_id
        assert "always" not in dev["skip_if"], dev_id


def test_a_dehumidifier_never_offers_its_compressor():
    dehum = next(d for d in catalogue()["devices"] if d["id"] == "dehumidifier-used")
    assert not any("compressor" in text.lower() for text in dehum["gives"].values())
    assert any("compressor" in h and "NOT usable" in h for h in dehum["hazards"])


def test_a_traction_controller_is_not_offered_in_place_of_a_computer():
    scooter = next(d for d in catalogue()["devices"] if d["id"] == "electric-scooter-ebike-scrap")
    kinds = {p["key"]: p["kind"] for p in scooter["provides"]}
    assert kinds["motor_controller"] == "driver"


def test_a_device_the_client_owns_leads_the_plan_and_still_covers_its_needs():
    plan = lookup(["stepper_linear", "worm_gear_motor_12v"], owned=["car-wiper-window-motor"])
    assert plan["donor_plan"][0]["device"] == "car-wiper-window-motor" and plan["donor_plan"][0]["owned"] is True
    assert plan["donor_plan"][0]["covers"] == ["worm_gear_motor_12v"]
    assert plan["not_covered_by_junk"] == []
    # Owned but matching no stated need: offered for what it gives.
    only = lookup([], owned=["flatbed-scanner"])["donor_plan"]
    assert [d["device"] for d in only] == ["flatbed-scanner"] and only[0]["covers"] == ["stepper_linear"]


def test_what_is_known_about_reusing_a_device_comes_with_its_source():
    known = {d["id"]: d["know"] for d in catalogue()["devices"] if d.get("know")}
    assert "phone-android-cracked" in known and all(k["fact"].strip() and k["source"].strip() for rows in known.values() for k in rows)
    plan = lookup([], owned=["phone-android-cracked", "laptop"])["donor_plan"]
    assert plan[0]["know"] == known["phone-android-cracked"] and "know" not in plan[1]


def test_what_a_first_test_is_about_is_a_part_the_device_gives():
    for dev in catalogue()["devices"]:
        about, given = dev.get("first_tests_of") or {}, {p["key"] for p in dev.get("provides") or []}
        assert all(any(t.startswith(f"[{i}]") for t in dev["first_tests"]) and keys and set(keys) <= given for i, keys in about.items()), dev["id"]
