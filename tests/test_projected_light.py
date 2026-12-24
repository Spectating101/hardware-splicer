"""Projected pictures, worked by hand and against a maker's own distance table."""
from __future__ import annotations

import math

import pytest

from hardware_splicer.projected_light import check, mirror_needs

XGA = {"throw_ratio": 1.66, "pixels": [1024, 768], "lumens": 3000}


@pytest.mark.parametrize("inches, metres", [(60, 1.95), (80, 2.64), (100, 3.33), (150, 5.04), (200, 6.76), (300, 10.18)])
def test_sizes_agree_with_casios_table_for_its_xga_models(inches, metres):
    # Casio XJ-V/XJ-F user's guide, "Projection Distance and Screen Size", shortest distance; throw ratio 1.66 is the published one.
    width = check({"projector": XGA, "distance_m": metres})["square_on"]["width_m"]
    assert width == pytest.approx(inches * 0.0254 * 0.8, rel=0.04)


def test_light_is_lumens_over_area():
    res = check({"projector": {**XGA, "throw_ratio": 2}, "distance_m": 4, "keeps": [0.9, 0.5], "room_lux": 10})
    # 2 x 1.5 m, 3000 lm less 55 %: 1350 / 3 = 450 lux; against 10 lux in the room, 46 to 1.
    assert res["area_m2"] == 3 and res["light"]["mean_lux"] == 450 and res["light"]["contrast"] == 46
    assert res["light"]["dimmest_corner_lux"] == 450 and res["crooked"] == 1 and res["straightened"]["share_of_light"] == pytest.approx(1, abs=1e-6)
    assert res["pixel_mm"] == pytest.approx(2000 / 1024, abs=0.01)


@pytest.mark.parametrize("turn", [15, 30, -45])
def test_keystone_of_a_turned_wall(turn):
    # The frame's side edges leave at half = atan(1 / (2 x 1.66)) from the middle. On a wall turned by t they are met at d cos t / cos(t +- half)
    # along the ray, so the two upright edges stand as cos(t - half) to cos(t + half).
    half, t = math.atan(0.5 / 1.66), math.radians(abs(turn))
    res = check({"projector": XGA, "distance_m": 3, "turn_deg": turn})
    edges = res["edges_m"]
    assert max(edges["left"], edges["right"]) / min(edges["left"], edges["right"]) == pytest.approx(math.cos(t - half) / math.cos(t + half), rel=1e-3)
    assert res["warnings"] and res["straightened"]["share_of_light"] < 1
    assert res["light"]["dimmest_corner_lux"] < res["light"]["mean_lux"]


def test_the_straightened_picture_lies_inside_the_light():
    res = check({"projector": {**XGA, "lens_shift": 0.5}, "distance_m": 3, "turn_deg": 25, "rise_deg": -35})
    quad, s = list(res["corners_m"].values()), res["straightened"]
    turned = [((b[0] - a[0]), (b[1] - a[1]), a) for a, b in zip(quad, quad[1:] + quad[:1])]
    for i, j in ((-1, -1), (1, -1), (1, 1), (-1, 1)):
        x, y = s["middle_m"][0] + i * s["width_m"] / 2, s["middle_m"][1] + j * s["height_m"] / 2
        assert all(dx * (y - a[1]) - dy * (x - a[0]) <= 1e-3 for dx, dy, a in turned)
    assert s["height_m"] / s["width_m"] == pytest.approx(0.75, abs=1e-3)


def test_light_over_the_slanted_picture_adds_up():
    # what falls on the surface is what left the lens, however it is slanted: the mean times the area gives the lumens back
    for turn, rise in ((0, 0), (40, 0), (20, 50)):
        res = check({"projector": XGA, "distance_m": 2.5, "turn_deg": turn, "rise_deg": rise})
        assert res["light"]["mean_lux"] * res["area_m2"] == pytest.approx(3000, rel=1e-3)


def test_mirror_at_45_degrees():
    # A thin beam of half angle h meets glass at 45 degrees, z away: the far edge ray crosses it z sin h / sin(45 - h) from the middle.
    h = math.radians(10)
    near, far, across = mirror_needs(200, 45, h, h, 0)
    assert far == pytest.approx(200 * math.sin(h) / math.sin(math.radians(35)), rel=1e-9)
    assert near == pytest.approx(200 * math.sin(h) / math.sin(math.radians(55)), rel=1e-9)
    assert across == pytest.approx(2 * (200 + far * math.cos(math.radians(45))) * math.tan(h), rel=1e-9)
    res = check({"projector": XGA, "distance_m": 3, "round": True, "mirror": {"from_lens_m": 0.2, "size_mm": [150, 140]}})
    assert not res["ok"] and "the mirror cuts the picture" in res["problems"][0]
    assert check({"projector": XGA, "distance_m": 3, "round": True, "mirror": {"from_lens_m": 0.2, "size_mm": [240, 140]}})["ok"]


def test_a_glass_off_its_axle_catches_more():
    # Meeting the glass at 35 degrees, half angle 12.73, 200 mm from the lens, a 30 mm lens: 44.07 / sin 47.73 + 15 / sin 35 = 85.7 mm towards
    # the lens and 44.07 / sin 22.27 + 26.2 = 142.5 away from it. 240 mm of glass is enough in length, and only when it sits about 28 mm off.
    spec = {"projector": XGA, "distance_m": 3, "round": True, "mirror": {"from_lens_m": 0.2, "size_mm": [240, 140], "meets_deg": 35}}
    res = check(spec)
    assert res["mirror_needs_mm"]["towards_lens"] == pytest.approx(85.7, abs=0.1) and res["mirror_needs_mm"]["away_from_lens"] == pytest.approx(142.5, abs=0.2)
    assert not res["ok"] and "moved to 28 mm off the axle" in res["problems"][0]
    spec["mirror"]["off_axle_mm"] = 28
    assert check(spec)["ok"]


def test_wants_are_held():
    res = check({"projector": XGA, "distance_m": 6, "room_lux": 300, "wants": {"min_lux": 500, "min_contrast": 3, "min_width_m": 2, "max_pixel_mm": 3}})
    assert len(res["problems"]) == 3 and res["straightened"]["width_m"] > 2
    dark = check({"projector": {"throw_ratio": 1.5, "pixels": [800, 600]}, "distance_m": 3, "wants": {"min_lux": 100}})
    assert dark["ok"] and "not judged" in dark["warnings"][0]


@pytest.mark.parametrize("bad", [{"distance_m": 0}, {"turn_deg": 89}, {"turn_deg": 80}, {"keeps": [1.2]}])
def test_refuses_light_that_goes_nowhere(bad):
    with pytest.raises(ValueError):
        check({"projector": XGA, "distance_m": 3, **bad})
