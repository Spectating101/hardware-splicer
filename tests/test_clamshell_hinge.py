import pytest

from hardware_splicer.clamshell_hinge import HingeSpecError, cable_path_mm, check

LOWER = [[0, 0], [150, 0], [150, 10], [0, 10]]
UPPER = [[0, 10], [150, 10], [150, 18], [0, 18]]


def spec(axis=(150, 10), cable=None):
    s = {"lower": {"outline": LOWER}, "upper": {"outline": UPPER}, "axis": list(axis), "open_deg": [0, 160]}
    if cable:
        s["cable"] = cable
    return s


@pytest.mark.requires_shapely
def test_axis_at_back_corner_swings_clear():
    rep = check(spec())
    assert rep["ok"], rep["problems"]
    assert rep["max_overlap_mm2"] == 0


@pytest.mark.requires_shapely
def test_axis_inside_the_case_collides():
    rep = check(spec(axis=(140, 10)))
    assert not rep["ok"]
    assert "overlap" in rep["problems"][0]


def test_wrapped_path_matches_hand_geometry():
    # anchors 5 mm below and above a 2 mm barrel, wrapped round its +x side: each leg is sqrt(5^2 - 2^2) long and the
    # cable touches the barrel from -acos(2/5) + 90 deg to +(90 - acos(2/5)), i.e. 2 * 23.58 deg of arc
    import math
    length, arc = cable_path_mm((0, -5), (0, 5), (0, 0), 2.0)
    wrap = 2 * (90 - math.degrees(math.acos(2 / 5)))
    assert arc == pytest.approx(wrap, abs=1e-6)
    assert length == pytest.approx(2 * math.sqrt(21) + 2.0 * math.radians(wrap), abs=1e-6)


def cable(**kw):
    c = {"lower_anchor": [140, 5], "upper_anchor": [140, 14], "barrel_radius_mm": 3.0, "length_mm": 60,
         "min_bend_radius_mm": 1.5, "bend_radius_source": "test figure", "loop_gap_mm": 4.0, "loop_slot_mm": 40}
    c.update(kw)
    return c


@pytest.mark.requires_shapely
def test_short_cable_is_pulled_tight():
    rep = check(spec(cable=cable(length_mm=15)))
    assert any("pulled tight" in p for p in rep["problems"])


@pytest.mark.requires_shapely
def test_good_cable_passes_and_reports_slack():
    rep = check(spec(cable=cable()))
    assert rep["ok"], rep["problems"]
    assert rep["cable"]["path_max_mm"] <= 60
    assert rep["cable"]["slack_range_mm"] > 0


@pytest.mark.requires_shapely
def test_tight_barrel_and_loop_are_flagged():
    rep = check(spec(cable=cable(barrel_radius_mm=1.0, loop_gap_mm=2.0, min_bend_radius_mm=1.5)))
    text = " ".join(rep["problems"])
    assert "barrel bends" in text and "rolling loop" in text


@pytest.mark.requires_shapely
def test_short_slot_flagged():
    rep = check(spec(cable=cable(loop_slot_mm=3)))
    assert any("slot" in p for p in rep["problems"])


@pytest.mark.requires_shapely
def test_anchor_inside_barrel_refused():
    with pytest.raises(HingeSpecError):
        check(spec(cable=cable(lower_anchor=[149, 9])))


def test_missing_shapely_raises_hinge_spec_error(monkeypatch):
    import builtins

    real_import = builtins.__import__

    def fail_shapely(name, *args, **kwargs):
        if name == "shapely" or name.startswith("shapely."):
            raise ImportError("No module named 'shapely'")
        return real_import(name, *args, **kwargs)

    monkeypatch.setattr(builtins, "__import__", fail_shapely)
    with pytest.raises(HingeSpecError, match="shapely"):
        check(spec())


def test_a_lid_hinged_at_the_wrong_end_is_told_where_the_hinge_goes():
    pytest.importorskip("shapely")
    import re

    spec = {"open_deg": [0, 155], "axis": [0, 206], "lower": {"outline": [[0, 198], [236, 198], [236, 205], [0, 205]]},
            "upper": {"outline": [[0, 232], [236, 232], [236, 244], [0, 244]]}}
    said = check(spec)["problems"][0]
    assert "turns clockwise" in said
    x, y = re.search(r"the axis \[([-\d.]+), ([-\d.]+)\] swings clear", said).groups()
    assert float(x) >= 236 and check({**spec, "axis": [float(x), float(y)]})["ok"]
