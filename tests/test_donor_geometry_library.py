"""Coverage, provenance, fastener, and negative-fit checks for the expanded donor geometry library."""
from __future__ import annotations

import json

import pytest

from hardware_splicer import salvage_fit as sf

JUNK_DATA = sf.DATA.parent / "junk_devices.json"


def test_every_donor_geometry_entry_matches_junk_devices_catalogue():
    records = json.loads(sf.DATA.read_text())["donors"]
    catalogue = json.loads(JUNK_DATA.read_text())["devices"]
    provides_by_donor = {
        dev["id"]: {p["key"] for p in dev.get("provides", [])}
        for dev in catalogue
    }

    active_donors = set()
    for donor, groups in records.items():
        assert donor in provides_by_donor, f"donor_geometry references unknown donor {donor!r}"
        for part_key, group in groups.items():
            if part_key != "ender3-2020-profile":
                assert part_key in provides_by_donor[donor], (
                    f"donor {donor!r} in donor_geometry has key {part_key!r} absent from junk_devices.json"
                )
            variants = group.get("variants", {None: group})
            if variants:
                active_donors.add(donor)
            for vkey, rec in variants.items():
                if rec.get("source_type") == "generated":
                    step_path = sf.DATA.parent / "donor_geometry" / rec["local_path"]
                    assert step_path.is_file(), f"missing STEP for {donor}/{part_key}/{vkey}: {step_path}"
                    assert rec.get("interfaces"), f"no interfaces on {donor}/{part_key}/{vkey}"

    expected_active = {
        "printer-3d-broken",
        "office-copier-laser",
        "flatbed-scanner",
        "inkjet-printer",
        "optical-drive",
        "server-rack-fans",
        "pc-power-supply",
        "laptop-battery-pack",
        "power-bank",
        "laptop",
        "rc-models-servos",
        "rc-toy-car",
        "cordless-drill-dead-battery",
        "industrial-surplus-plc-vfd",
    }
    assert expected_active <= active_donors


@pytest.mark.parametrize("donor,key,iface,thread,screw_label", [
    ("pc-power-supply", "psu_atx_12v", "atx_psu_rear.mount_6_32", "6-32", "6-32 UNC machine screws, 4 pcs"),
    ("printer-3d-broken", "psu_24v", "meanwell_lrs350.bottom_mount_m4", "M4", "M4x6 socket head cap screw, 4 pcs"),
    ("cordless-drill-dead-battery", "brushed_gearmotor_tool", "motor550.face_mount_m3", "M3", "M3x6 machine screw, 2 pcs"),
])
def test_new_tapped_donor_interfaces_require_matching_fastener_and_bom_screw(
    tmp_path, monkeypatch, donor, key, iface, thread, screw_label
):
    monkeypatch.setattr(sf, "check_fit", lambda path, spec: {"status": "pass", "reason": "test double"})
    cat = json.loads(JUNK_DATA.read_text())
    bom = [
        {"origin": "salvaged", "part_number": "DONOR-1", "donor": donor, "provides": key},
        {"origin": "new", "part_number": "BRACKET-1"},
    ]
    missing_fastener = {"part_key": key, "interface": iface, "mate": {"diameter_mm": 2.0}, "mates_with": "BRACKET-1"}
    (tmp_path / "machine.json").write_text(json.dumps({"salvage_interfaces": {"DONOR-1": [missing_fastener]}}))
    out = sf.check_salvaged_geometry(tmp_path, bom, cat)
    assert len(out) == 1 and f'fastener: "{thread}"' in out[0], out

    with_fastener = {**missing_fastener, "fastener": thread}
    (tmp_path / "machine.json").write_text(json.dumps({"salvage_interfaces": {"DONOR-1": [with_fastener]}}))
    out = sf.check_salvaged_geometry(tmp_path, bom, cat)
    assert len(out) == 1 and f"no BOM line supplies the {thread} screws" in out[0], out

    bom.append({"origin": "new", "part_number": "FASTENER-KIT", "part": screw_label, "qty": 1})
    assert sf.check_salvaged_geometry(tmp_path, bom, cat) == []


@pytest.mark.parametrize("donor,key,iface,bad_diameter", [
    ("laptop-battery-pack", "battery_cells", "cell18650.holder_bore", 17.5),
    ("rc-models-servos", "servo_actuators", "servo_sg90.mount_holes", 3.0),
    ("industrial-surplus-plc-vfd", "industrial_controller_surplus", "din_ts35.mount_holes", 7.5),
    ("cordless-drill-dead-battery", "brushed_gearmotor_tool", "motor550.shaft_3p175mm", 2.5),
])
def test_wrong_mates_on_new_donor_geometries_fail_dual_kernel_fit(donor, key, iface, bad_diameter):
    if sf.mesh2cad.cad_python() is None:
        pytest.skip("native CAD interpreter not configured")
    records = json.loads(sf.DATA.read_text())["donors"]
    declaration = dict(part_key=key, interface=iface, mate={"diameter_mm": bad_diameter})
    result = sf.check_catalogue_fit(records, donor, declaration)
    assert result["status"] == "fail", result
