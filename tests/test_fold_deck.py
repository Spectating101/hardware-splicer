import copy
import json
import math
import re
from pathlib import Path

import pytest

from hardware_splicer import clamshell_hinge, engineering_toolbelt as tb, fold_deck as fd

PHONE = {"name": "thin phone", "w": 160.5, "h": 75.7, "t": 6.8, "mass_g": 159, "corner": 10, "back": 0.85, "battery_t": 4.2, "keys": [[78.7, 93.6], [99.7, 121.9]]}
SPEC = {"lower": PHONE, "upper": PHONE, "assumed": ["back cover 0.85 mm"]}


CAMERA = {"x": 121.5, "y": 4.5, "w": 34.5, "h": 33, "t": 1.8}
SHUT_PHONE = {**{k: v for k, v in PHONE.items() if k not in ("back", "battery_t")}, "camera": CAMERA, "port": {"at": 37.9, "h": 6.3}, "case": {"back": 1.0, "wall": 1.1, "lip": 0.5, "mass_g": 20}}
SHUT = {"opened": False, "lower": SHUT_PHONE, "upper": SHUT_PHONE}


def shut(lower=None, **change):
    return {**SHUT, "lower": {**SHUT_PHONE, **(lower or {})}, **change}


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


def test_opened_is_the_default_and_says_the_same_either_way():
    a, b = fd.design(SPEC), fd.design({**SPEC, "opened": True})
    assert a == b and a["dims"]["opened"] and "opened" not in a
    with pytest.raises(fd.CaseError, match="spec.opened"):
        fd.design({**SPEC, "opened": "no"})


def test_phones_left_shut_are_counted_with_their_cases_brackets_and_cameras():
    got = fd.design(SHUT)
    assert got["ok"], got["problems"]
    assert got["cases_only_mm"] == pytest.approx(2 * (0.5 + 6.8 + 1.0) + 0.3, abs=0.06)
    assert got["over_cameras_mm"] == pytest.approx(2 * (0.5 + 6.8 + 1.8) + 0.3, abs=0.06)
    assert got["closed_mm"][2] == pytest.approx(got["cases_only_mm"] + 2 * (fd.GLUE + fd.S), abs=0.06), "the brackets stand out furthest"
    taller = fd.design(shut(upper={**SHUT_PHONE, "camera": {**CAMERA, "t": 3.0}}))
    assert taller["ok"] and taller["closed_mm"][2] > got["closed_mm"][2] + 0.7
    assert taller["dims"]["halves"]["upper"]["foot"] > taller["dims"]["halves"]["lower"]["foot"]
    state = {c["id"]: c["status"] for c in got["checks"]}
    assert state["case_glues"] == state["case_holds_phone"] == state["radio"] == state["heat"] == "unknown"


@pytest.mark.parametrize("change,why", [
    ({"camera": {**CAMERA, "y": 40}}, "would lie on the camera bump"),
    ({"clear": [{"name": "the alert slider", "face": "fold", "x": 120, "w": 12}]}, "would lie on the alert slider"),
    ({"clear": [{"name": "the charging coil", "face": "back", "x": 40, "y": 50, "w": 40, "h": 20}]}, "would lie on the charging coil"),
    ({"camera": {**CAMERA, "t": 6}}, "feet to lie flat"),
    ({"camera": {"x": 42, "y": 3, "w": 114, "h": 25, "t": 2}}, "it would rock"),
    ({"port": {"at": 70}}, "would meet the hinge"),
])
def test_what_would_hit_or_rock_is_named(change, why):
    got = fd.design(shut(change))
    assert not got["ok"] and any(why in p and "lower" in p for p in got["problems"]), got["problems"]


def test_a_camera_nobody_measured_stays_an_open_question():
    got = fd.design(shut({"camera": None}))
    assert got["ok"] and next(c for c in got["checks"] if c["id"] == "lies_flat")["status"] == "unknown"
    with pytest.raises(fd.CaseError, match=r"lower.clear\[0\]"):
        fd.design(shut({"clear": [{"face": "front", "x": 1, "w": 2}]}))
    with pytest.raises(fd.CaseError, match="lower.case.back"):
        fd.design(shut({"case": {"back": 9}}))


def test_the_hinge_on_the_cases_swings_clear_and_stands_on_the_table():
    got = fd.design(SHUT)
    rep = clamshell_hinge.check(got["hinge"])
    assert rep["ok"] and rep["angles_deg"][1] >= 160, rep["problems"]
    ear = fd._tab(5.0, 0.15, 9.51)
    assert min(z for _, z in ear) == pytest.approx(-9.51, abs=0.02), "the round tab reaches exactly to the brackets' level"
    assert max(y for y, _ in ear) == pytest.approx(5 + fd.R_EYE, abs=0.02)


def test_nothing_in_the_shut_job_opens_or_heats_a_phone():
    got = fd.design(SHUT)
    words = " ".join(got["steps"]).lower() + " ".join(p["part"] + p["what"] for p in got["parts"]).lower()
    for no in ("heat mat", "suction", "unplug the battery", "fr4", "polyimide", "foam"):
        assert no not in words
    for yes in ("spare case", "puffed", "never acetone", "cling film", "threadlocker", "not soft tpu"):
        assert yes in words
    marks = {t["name"]: t for t in fd.templates(got["dims"])}
    assert set(marks) == {"case_lower", "case_upper", "bracket_lower", "bracket_upper"}
    assert all(kind == "mark" for kind, _, _ in marks["case_lower"]["lines"]) and "for marking only" in fd._svg(marks["case_lower"])


def _make(out, given):
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(tb, "_output_dir", lambda project, sub: out)
        patch.setattr(tb, "_files_under", lambda folder, project: [])
        try:
            env = tb._fold_deck({"spec": given}, None)
        except (RuntimeError, OSError) as exc:
            if isinstance(exc, OSError) or "No module named" in str(exc) or "no interpreter with cadquery" in str(exc):
                pytest.skip("CAD tools missing")
            raise
    assert env["ok"], env["problems"]
    return out, env["result"]


@pytest.fixture(scope="module")
def made(tmp_path_factory):
    return _make(tmp_path_factory.mktemp("deck"), SPEC)


@pytest.fixture(scope="module")
def made_shut(tmp_path_factory):
    return _make(tmp_path_factory.mktemp("shut"), SHUT)


@pytest.mark.parametrize("pose", ["deck_assembly", "deck_open", "deck_wide"])  # shut, 135 and 160 degrees
def test_nothing_overlaps_or_floats(made, pose):
    out, res = made
    fit = tb._native_tool("step_fit", [str(out / f"{pose}.step")])
    assert fit["summary"]["overlaps"] == 0 and fit["summary"]["loose"] == 0, fit["fit"]["pairs"]
    if pose == "deck_assembly":
        assert sorted(fit["summary"]["size_mm"])[0] == pytest.approx(res["closed_mm"][2], abs=0.1)


@pytest.mark.parametrize("pose", ["deck_assembly", "deck_open", "deck_wide"])
def test_nothing_overlaps_or_floats_with_the_phones_shut(made_shut, pose):
    out, res = made_shut
    fit = tb._native_tool("step_fit", [str(out / f"{pose}.step")])
    assert fit["summary"]["overlaps"] == 0 and fit["summary"]["loose"] == 0, fit["fit"]["pairs"]
    if pose == "deck_assembly":
        size = sorted(fit["summary"]["size_mm"])
        assert size[0] == pytest.approx(res["closed_mm"][2], abs=0.1) and size[2] == pytest.approx(res["closed_mm"][0], abs=0.2)


def test_a_phone_may_have_a_chinese_name():
    page = fd._pdf([{"name": "x", "title": "小米 11 Lite (5G)", "lines": [("mark", [[0, 0], [1, 1]], False)], "circles": [], "text": []}])
    assert page.startswith(b"%PDF") and b"(?? 11 Lite \\(5G\\))" in page


def test_no_cut_line_parts_the_hinge_ear_from_its_bracket():
    from shapely.geometry import LineString
    from shapely.ops import polygonize, unary_union

    for name in ("deck", "unopened"):
        spec = json.loads((Path(__file__).parents[1] / f"examples/two_phone_fold/xiaomi_mi_11_lite_5g.{name}.json").read_text())
        for t in (t for t in fd.templates(fd.design(spec)["dims"]) if t["name"].startswith("bracket")):
            cuts = [LineString(line + line[:1] if closed else line) for kind, line, closed in t["lines"] if kind == "cut"]
            pieces = list(polygonize(unary_union(cuts)))
            assert len(pieces) == 1, f"{name} {t['name']}: the cut lines leave {len(pieces)} pieces, not one"
            hole = t["circles"][0]
            assert pieces[0].bounds[0] < hole[0] < pieces[0].bounds[2] and hole[0] < 0, "the piece holds the strip and the ear with its hole"
            bends = [line for kind, line, _ in t["lines"] if kind == "bend"]
            assert any(line[0][0] == line[1][0] == 0 and line[1][1] - line[0][1] > 3 for line in bends)


EXAMPLES = Path(__file__).parents[1] / "examples/two_phone_fold"
STOPPED = {**SHUT, "stop": {"at": 140, "foot": 16}}


def _check(got, name):
    return next(c for c in got["checks"] if c["id"] == name)


def test_the_stop_ends_the_swing_and_lets_the_upper_screen_be_touched():
    from shapely import affinity
    from shapely.geometry import Polygon

    got, bare = fd.design(STOPPED), fd.design(SHUT)
    assert got["ok"], got["problems"]
    d = got["dims"]
    rest = next(r["spec"] for r in fd._sections(d) if r["name"] == "where the upper brackets rest")
    low, up = Polygon(rest["lower"]["outline"]), Polygon(rest["upper"]["outline"])
    hit = lambda deg: affinity.rotate(up, -deg, origin=tuple(rest["axis"])).intersection(low).area  # noqa: E731
    assert hit(139.5) < 0.01 < 0.3 < hit(142), "the lid lands on the tube at 140 degrees, neither sooner nor later"
    assert fd._tips(bare["dims"], 140) == pytest.approx(0.40, abs=0.01) and fd._tips(d, 140) >= fd.TOUCH
    assert min(z for _, z in fd._ear(d, "lower")) == pytest.approx(-d["halves"]["lower"]["depth"]), "the foot stands on the table"
    # the tipping sum again from moments about the foot, by hand
    a, m = math.radians(40), got["dims"]["halves"]["lower"]["mass_g"] / 1000 * 9.81
    arm = 5 + (75.7 + 2.2) / 2
    push = (m * (arm + 16) - m * (arm * math.cos(a) - 16)) / (arm + d["halves"]["lower"]["depth"] * math.sin(a) - 16 * math.cos(a))
    assert fd._tips(d, 140) == pytest.approx(push)


@pytest.mark.parametrize("stop,why", [({"at": 140, "foot": 10}, "only with foot between"), ({"at": 160, "foot": 12}, "too near the table"), ({"at": 130, "foot": 14}, "stands: ")])
def test_a_stop_that_would_not_work_is_refused(stop, why):
    got = fd.design({**SHUT, "stop": stop})
    assert not got["ok"] and any(why in p for p in got["problems"]), got["problems"]
    with pytest.raises(fd.CaseError, match="spec.stop"):
        fd.design({**SPEC, "stop": stop})


def test_a_heavy_push_on_the_stop_loads_the_glue_in_shear():
    got = fd.design(STOPPED)
    said = _check(got, "stop_holds")["detail"]
    slide = 10 * (5 + 77.9 / 2) / 2 / 12  # N on each bracket's upright
    assert f"{slide / (45 * 7.3):.2f} MPa in shear" in said
    assert "stop_holds" not in {c["id"] for c in fd.design(SHUT)["checks"]}


def test_the_stitches_carry_the_hinge_without_the_glue_and_have_their_holes():
    got = fd.design(SHUT)
    assert _check(got, "stitches_hold")["status"] == _check(got, "glue_holds")["status"] == "pass"
    assert "no peel figure" in _check(got, "glue_holds")["detail"]
    heavy = fd.design({**SHUT, "upper": {**SHUT_PHONE, "mass_g": 330}})
    assert any(p.startswith("glue_holds") for p in heavy["problems"])
    t = next(t for t in fd.templates(got["dims"]) if t["name"] == "bracket_lower")
    small = [c for c in t["circles"] if c[2] == fd.STITCH_HOLE]
    assert len(small) == 8 and all(0 < x < 45 and 0 < y < 9 for x, y, _ in small), "all in the upright, above its bend"


def test_a_cable_can_cross_and_its_length_is_worked_out():
    ask = fd.design({**STOPPED, "cable": {"d": 3}})
    c = ask["dims"]["cable"]
    assert ask["ok"] and _check(ask, "cable_crosses")["status"] == "unknown"
    assert c["length"] > 162.7 + 2 * (75.7 - 37.9) and c["slack"] == pytest.approx(math.radians(140) * 8, abs=0.6), "the loop unwinds by the angle times its radius"
    assert _check(fd.design({**STOPPED, "cable": {"d": 3, "bend": 7}}), "cable_crosses")["status"] == "pass"
    assert any(p.startswith("cable_crosses") for p in fd.design({**STOPPED, "cable": {"d": 3, "bend": 20}})["problems"])
    assert ask["dims"]["halves"]["upper"]["foot"] == 3, "the upper half's feet are as high as the cable under them"


@pytest.mark.parametrize("name", ["xiaomi_mi_11_lite_5g", "samsung_galaxy_s22"])
def test_the_unopened_examples_pass_and_say_what_was_guessed(name):
    spec = json.loads((EXAMPLES / f"{name}.unopened.json").read_text())
    got = fd.design(spec)
    assert got["ok"], got["problems"]
    assert spec["sources"] and got["assumed"] and _check(got, "stands")["status"] == "pass"


def test_steel_over_a_charging_coil_is_refused():
    coil = lambda d: fd.design(shut({"coil": {"x": 80, "y": 37.9, "d": d}}))  # noqa: E731
    assert _check(coil(50), "coil_clear_lower")["status"] == "unknown"
    # nearest steel: the first bracket's end, 14 + 45 - 1.1 mm along, and 75.7 + 1.1 - 12 mm across
    off = math.hypot(80 - 57.9, 64.8 - 37.9) - 25
    assert f"{off:.1f} mm outside" in _check(coil(50), "coil_clear_lower")["detail"]
    assert any(p.startswith("coil_clear_lower") for p in coil(72)["problems"])


@pytest.fixture(scope="module")
def made_stop(tmp_path_factory):
    return _make(tmp_path_factory.mktemp("stop"), STOPPED)


@pytest.mark.parametrize("pose", ["deck_assembly", "deck_wide"])
def test_nothing_overlaps_or_floats_with_a_stop(made_stop, pose):
    out, _ = made_stop
    fit = tb._native_tool("step_fit", [str(out / f"{pose}.step")])
    assert fit["summary"]["overlaps"] == 0 and fit["summary"]["loose"] == 0, fit["fit"]["pairs"]
