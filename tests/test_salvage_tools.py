"""The salvage checks are reachable by the design agent as HS tools."""
from hardware_splicer import engineering_toolbelt as tb


def _psu_line(amps):
    return {"origin": "salvaged", "donor": "printer-3d-broken", "provides": "psu_24v",
            "requires": {"v_out": 24, "i_out_a": amps}, "part_number": "P1", "item": "24 V supply"}


def test_spec_tool_rejects_load_above_donor_worst_case():
    env = tb.call("hs_salvage_spec_check", {"bom": [_psu_line(12)]})
    assert env["ok"] is False
    assert any("i_out_a" in p and "worst-case 10" in p for p in env["problems"]), env["problems"]


def test_spec_tool_requires_donor_first_tests_when_procedure_given():
    env = tb.call("hs_salvage_spec_check", {"bom": [_psu_line(9)], "test_procedure": "no tests"})
    assert env["ok"] is False
    assert any("FT-PRINTER3D-PSU" in p for p in env["problems"]), env["problems"]
    assert "FT-PRINTER3D-PSU" in env["result"]["first_tests"]


def test_fit_tool_holds_without_geometry(tmp_path):
    interface = dict(kind="hole", frame="donor_native_mm", origin_mm=[0, 0, 0], axis=[0, 0, 1],
                     diameter_mm=4, length_mm=5, required_clearance_mm=.2,
                     insertion_direction=[0, 0, 1], insertion_travel_mm=5)
    env = tb.call("hs_salvage_fit", {"interface": interface, "geometry_path": str(tmp_path / "missing.step")})
    assert env["ok"] is False
    assert env["result"]["status"] == "hold"
