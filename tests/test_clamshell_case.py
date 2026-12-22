import copy
import json

import pytest

from hardware_splicer import clamshell_case as cc, clamshell_hinge

SPEC = {"base": {"device": {"name": "phone B", "w": 158, "h": 75, "t": 8.5, "mass_g": 175, "bump": {"x": 4, "y": 45, "w": 24, "h": 26, "t": 1.5}, "power_key_x": 100}},
        "lid": {"device": {"name": "phone A", "w": 160, "h": 76, "t": 8.6, "mass_g": 185, "power_key_x": 60}}, "controls_depth": 36, "open_deg": 135,
        "controls": [{"name": "dpad", "kind": "dpad", "x": 26, "y": 18, "size": 24}, {"name": "stick", "kind": "stick", "x": 54, "y": 18, "d": 17},
                     {"name": "a", "kind": "button", "x": 151, "y": 18, "d": 9}, {"name": "b", "kind": "button", "x": 140, "y": 8, "d": 9},
                     {"name": "l", "kind": "shoulder", "x": 17, "size": 16}, {"name": "r", "kind": "shoulder", "x": 155.8, "size": 16}],
        "boards": [{"name": "pro_micro", "w": 34, "h": 18.5, "t": 4, "x": 12, "y": 9}]}


def spec(**change):
    s = copy.deepcopy(SPEC)
    s.update(change)
    return s


@pytest.mark.requires_shapely
def test_a_case_follows_from_two_phones_and_its_hinge_swings_clear():
    got = cc.design(SPEC)
    assert got["ok"], got["problems"]
    assert got["closed_mm"][0] == pytest.approx(160 + 12 + 0.8 + 4, abs=0.1)
    rep = clamshell_hinge.check(got["hinge"])
    assert rep["ok"], rep["problems"]


def test_a_bigger_phone_makes_a_bigger_case_and_nothing_else_has_to_change():
    big = spec()
    big["lid"]["device"].update(w=168, h=78, t=9.1)
    a, b = cc.design(SPEC), cc.design(big)
    assert b["ok"] and b["closed_mm"][0] - a["closed_mm"][0] == pytest.approx(8, abs=0.1) and b["closed_mm"][2] > a["closed_mm"][2]


def test_a_heavy_lid_opened_too_far_is_caught_before_anything_is_printed():
    assert cc.design(spec(open_deg=175))["ok"]  # the feet under the hinges hold an ordinary phone
    heavy = spec(open_deg=175)
    heavy["lid"]["device"]["mass_g"] = 480
    got = cc.design(heavy)
    assert not got["ok"] and any("tips over backwards from" in p for p in got["problems"])


@pytest.mark.parametrize("change,why", [
    ({"controls": [*SPEC["controls"], {"name": "c", "kind": "button", "x": 146, "y": 13, "d": 9}]}, "less than 0.8 mm from"),
    ({"controls": [{"name": "a", "kind": "button", "x": 5, "y": 5, "d": 9}]}, "corner screw post"),
    ({"boards": [{"name": "tall", "w": 30, "h": 20, "t": 4, "x": 20, "y": 45, "z": 6}]}, "is inside phone B"),
    ({"max_mm": [100, 100, 30]}, "over the limit"),
])
def test_what_does_not_fit_is_named(change, why):
    got = cc.design(spec(**change))
    assert not got["ok"] and any(why in p for p in got["problems"]), got["problems"]


def test_a_portrait_device_or_a_missing_size_is_refused_in_words():
    s = spec()
    s["base"]["device"].update(w=75, h=158)
    with pytest.raises(cc.CaseError, match="landscape"):
        cc.design(s)
    del s["base"]["device"]["t"]
    with pytest.raises(cc.CaseError, match="base.t"):
        cc.design(s)


def test_the_solids_come_out_whole_with_nothing_overlapping(tmp_path):
    from hardware_splicer import engineering_toolbelt as tb, step_fit  # noqa: F401 - the native interpreter runs both

    try:
        (tmp_path / "spec.json").write_text(json.dumps(SPEC))
        res = tb._native_tool("clamshell_case", ["--spec", str(tmp_path / "spec.json"), "--out", str(tmp_path)])
    except (RuntimeError, OSError) as exc:
        if "cadquery" in str(exc).lower() or isinstance(exc, OSError):
            pytest.skip("CAD tools missing")
        raise
    assert res["ok"], res["problems"]
    fit = tb._native_tool("step_fit", [str(tmp_path / "clamshell_assembly.step")])
    assert fit["summary"]["overlaps"] == 0 and fit["summary"]["loose"] == 0
