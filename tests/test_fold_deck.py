import copy
import json
import math
import re

import pytest

from hardware_splicer import clamshell_hinge, engineering_toolbelt as tb, fold_deck as fd

PHONE = {"name": "thin phone", "w": 160.5, "h": 75.7, "t": 6.8, "mass_g": 159, "corner": 10, "back": 0.85, "battery_t": 4.2, "keys": [[78.7, 93.6], [99.7, 121.9]]}
SPEC = {"lower": PHONE, "upper": PHONE, "assumed": ["back cover 0.85 mm"]}


def spec(both=None, **change):
    s = copy.deepcopy(SPEC)
    s.update(change)
    for k in ("lower", "upper"):
        s[k].update(both or {})
    return s


pytestmark = pytest.mark.requires_shapely


def test_the_phones_set_the_size_and_what_was_guessed_comes_back():
    got = fd.design(SPEC)
    assert got["ok"], got["problems"]
    assert got["closed_mm"][2] == pytest.approx(2 * (6.8 - 0.85 + 0.75 + 0.8) + 0.5, abs=0.06)
    thicker = fd.design(spec({"t": 7.9}))
    assert thicker["ok"] and thicker["closed_mm"][2] - got["closed_mm"][2] == pytest.approx(2.2, abs=0.05)
    assert got["assumed"] == ["back cover 0.85 mm"]
    state = {c["id"]: c["status"] for c in got["checks"]}
    assert state["radio"] == state["heat"] == "unknown"


@pytest.mark.parametrize("change,why", [
    ({"room": 0.4}, "battery_has_room"),
    ({"cover": 0.5}, "battery_has_room"),
    ({"bracket": {"length": 70}}, "do not fit along"),
])
def test_what_would_hurt_the_battery_or_not_fit_is_refused(change, why):
    got = fd.design(spec(**change))
    assert not got["ok"] and any(why in p for p in got["problems"]), got["problems"]


def test_a_phone_thinner_than_the_brackets_need_is_named():
    got = fd.design(spec({"t": 6.0}))
    assert not got["ok"] and any("raise room or cover" in p for p in got["problems"])


def test_kept_cameras_are_counted_in_the_thickness():
    got = fd.design(spec({"camera": {"x": 121.5, "y": 4.5, "w": 34.5, "h": 33, "t": 1.77}}))
    assert got["ok"] and got["over_cameras_mm"] - got["closed_mm"][2] == pytest.approx(2 * (1.77 - 0.7), abs=0.06)


def test_a_bad_spec_is_refused_in_words():
    with pytest.raises(fd.CaseError, match="upper: "):
        fd.design({"lower": PHONE})
    with pytest.raises(fd.CaseError, match="lower.back"):
        fd.design(spec({"back": "glass"}))


def test_the_hinge_swings_clear_and_a_planted_collision_is_caught():
    got = fd.design(SPEC)
    rep = clamshell_hinge.check(got["hinge"])
    assert rep["ok"] and rep["angles_deg"][1] >= 160, rep["problems"]
    bad = copy.deepcopy(got["hinge"])
    bad["axis"][0] -= 4  # the hinge set too close to the phones
    assert not clamshell_hinge.check(bad)["ok"]


def test_a_smaller_phone_on_top_stays_more_firmly():
    push = lambda g: float(re.search(r"([\d.]+) N at 140", next(c["detail"] for c in g["checks"] if c["id"] == "stands")).group(1))  # noqa: E731
    small = {"lower": PHONE, "upper": {**PHONE, "mass_g": 120}}
    assert push(fd.design(small)) > push(fd.design(SPEC))


def test_the_flat_templates_fold_back_into_the_bracket_at_true_size(tmp_path):
    d = fd.design(SPEC)["dims"]
    cover, _, bracket, _ = fd.templates(d)
    xs, ys = zip(*cover["lines"][0][1])
    assert max(xs) - min(xs) == pytest.approx(160.5 - 0.6, abs=0.01) and max(ys) - min(ys) == pytest.approx(75.7 - 0.6, abs=0.01)
    hole_x, hole_y, r = bracket["circles"][0]
    bd = fd._bend_out()
    assert -hole_x + bd / 2 + fd.GLUE == pytest.approx(d["axis"]) and 2 * r == pytest.approx(3.2)
    assert hole_y + bd / 2 == pytest.approx(d["halves"]["lower"]["T"] + d["apart"] / 2)
    assert bd == pytest.approx(4 - math.pi / 2 * 1.42)
    files = fd.write_templates(d, tmp_path)
    svg = (tmp_path / "cover_lower.svg").read_text()
    size = re.search(r'width="([\d.]+)mm" height="([\d.]+)mm" viewBox="0 0 ([\d.]+) ([\d.]+)"', svg).groups()
    assert size[:2] == size[2:], "one unit is one millimetre"
    pdf = (tmp_path / "templates_a4.pdf").read_bytes()
    assert pdf.startswith(b"%PDF") and pdf.count(b"/Type /Page ") == 4 and b"841.89 595.28" in pdf and len(files) == 5


def test_the_steps_put_the_battery_first():
    steps = " ".join(fd.design(SPEC)["steps"])
    assert steps.index("unplug the battery first") < steps.index("epoxy")
    for words in ("puffed", "below 25 %", "do not lift, bend, press or drill", "never over the battery", "polyimide", "Above 45 C"):
        assert words in steps


@pytest.fixture(scope="module")
def made(tmp_path_factory):
    out = tmp_path_factory.mktemp("deck")
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(tb, "_output_dir", lambda project, sub: out)
        patch.setattr(tb, "_files_under", lambda folder, project: [])
        try:
            env = tb._fold_deck({"spec": SPEC}, None)
        except (RuntimeError, OSError) as exc:
            if isinstance(exc, OSError) or "No module named" in str(exc) or "no interpreter with cadquery" in str(exc):
                pytest.skip("CAD tools missing")
            raise
    assert env["ok"], env["problems"]
    return out, env["result"]


@pytest.mark.parametrize("pose", ["deck_assembly", "deck_open", "deck_wide"])  # shut, 135 and 160 degrees
def test_nothing_overlaps_or_floats(made, pose):
    out, res = made
    fit = tb._native_tool("step_fit", [str(out / f"{pose}.step")])
    assert fit["summary"]["overlaps"] == 0 and fit["summary"]["loose"] == 0, fit["fit"]["pairs"]
    if pose == "deck_assembly":
        assert sorted(fit["summary"]["size_mm"])[0] == pytest.approx(res["closed_mm"][2], abs=0.1)
