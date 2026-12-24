"""Tipping, worked by hand and against NHTSA's static stability factor."""
from __future__ import annotations

import math

import pytest

from hardware_splicer.tip_over import G, check

BOX = {"masses": [{"name": "box", "kg": 10, "at": [0, 0, 500]}], "feet": [[-100, -200], [100, -200], [100, 200], [-100, 200]], "height_mm": 1000}


def test_box_pushed_at_its_top():
    # 10 kg, 100 mm from the middle to the near edge, pushed at 1 m: 10 * 9.80665 * 0.1 / 1 = 9.81 N, and atan(100 / 500) = 11.31 degrees.
    res = check(BOX)
    assert res["weakest_push"]["push_to_tip_n"] == pytest.approx(9.81, abs=0.01)
    assert res["weakest_slope"]["tips_at_slope_deg"] == pytest.approx(11.31, abs=0.01)
    assert abs(res["weakest_push"]["towards_deg"]) in (0, 180)


def test_a_car_on_a_tilt_table_goes_at_the_arctangent_of_its_stability_factor():
    # NHTSA: SSF = track / (2 x height of the centre of gravity). Track 1.60 m and height 0.55 m give 1.45, so atan(1.4545) = 55.5 degrees.
    car = {"masses": [{"kg": 1500, "at": [0, 0, 550]}], "feet": [[-800, -1350], [800, -1350], [800, 1350], [-800, 1350]], "height_mm": 1450}
    assert check(car)["weakest_slope"]["tips_at_slope_deg"] == pytest.approx(math.degrees(math.atan(1600 / 1100)), abs=0.01)


def test_says_what_would_hold():
    res = check({**BOX, "must_hold_n": 20})
    assert not res["ok"]
    # 20 N at 1 m is 20 N m: 203.9 mm at 98.07 N, so 104 mm more; or 10.4 kg more over the middle.
    assert "104 mm further out" in res["problems"][0] and "10 kg more" in res["problems"][0]
    wider = {**BOX, "must_hold_n": 20, "feet": [[-204, -204], [204, -204], [204, 204], [-204, 204]]}
    assert check(wider)["ok"]


def test_round_base_and_a_mass_off_the_middle():
    res = check({"masses": [{"kg": 20, "at": [0, 0, 100]}, {"kg": 5, "at": [50, 0, 1600]}], "feet": {"round_mm": 500}, "height_mm": 2000})
    got = res["weakest_push"]
    assert got["centre_mm"] == [10, 0, 400]
    assert got["distance_mm"] == 240 and got["towards_deg"] == 0
    assert got["push_to_tip_n"] == pytest.approx(25 * G * 0.24 / 2, abs=0.01)


def test_the_worst_place_of_a_moving_mass_counts():
    arm = {**BOX, "masses": [{"name": "base", "kg": 10, "at": [0, 0, 100]}, {"name": "arm", "kg": 2, "at": [0, 0, 800], "moves_to": [[700, 0, 800]]}]}
    res = check(arm)
    assert "falls by itself" in res["problems"][0] and "arm at" in res["weakest_push"]["pose"]
    assert res["weakest_push"]["distance_mm"] == pytest.approx(100 - 1400 / 12, abs=0.01)


def test_the_weakest_push_and_the_weakest_slope_can_come_from_different_poses():
    # 10 kg (98.07 N) on feet 200 mm from the middle, pushed at 1 m; half of it moves.
    # Low and out: 102.0 mm to the edge at 479.7 mm up, so 10 N and atan(102.0 / 479.7) = 12 degrees.
    # High and further in: 142.8 mm to the edge at 1015.8 mm up, so 14 N and atan(142.8 / 1015.8) = 8 degrees.
    spec = {"masses": [{"name": "base", "kg": 5, "at": [0, 0, 100]}, {"name": "head", "kg": 5, "at": [196.06, 0, 859.4], "moves_to": [[114.48, 0, 1931.6]]}],
            "feet": [[-200, -200], [200, -200], [200, 200], [-200, 200]], "height_mm": 1000}
    res = check({**spec, "must_hold_n": 12, "slope_deg": 5})
    assert res["weakest_push"]["push_to_tip_n"] == pytest.approx(10, abs=0.01) and res["weakest_push"]["pose"] == "as it stands"
    assert res["weakest_slope"]["tips_at_slope_deg"] == pytest.approx(8, abs=0.01) and "head at" in res["weakest_slope"]["pose"]
    assert not res["ok"] and len(res["problems"]) == 1 and "10 N" in res["problems"][0] and "as it stands" in res["problems"][0]
    slope = check({**spec, "must_hold_n": 9, "slope_deg": 10})
    assert len(slope["problems"]) == 1 and "8.0 degree slope (head at" in slope["problems"][0]
    assert check({**spec, "must_hold_n": 9, "slope_deg": 5})["ok"]


def test_slides_first_on_a_smooth_floor():
    low = {"masses": [{"kg": 10, "at": [0, 0, 100]}], "feet": {"round_mm": 600}, "height_mm": 300, "friction": 0.3}
    assert check(low)["first"] == "slides"
    assert check({**BOX, "friction": 0.3})["first"] == "tips"


def test_walked_past_asks_for_ten_degrees_and_a_fifth_of_the_weight():
    res = check({**BOX, "use": "walked_past"})
    assert res["must_hold_n"] == pytest.approx(0.2 * 10 * G, abs=0.05) and res["must_stand_on_deg"] == 10
    assert not res["ok"] and len(res["problems"]) == 1
    heavy = {**BOX, "use": "walked_past", "masses": [{"kg": 500, "at": [0, 0, 100]}]}
    assert check(heavy)["must_hold_n"] == 250


@pytest.mark.parametrize("bad", [{"masses": []}, {"feet": [[0, 0], [1, 0], [2, 0]]}, {"feet": [[0, 0], [1, 1]]}, {"push_at_mm": 0}, {"use": "party"}])
def test_refuses_what_cannot_stand(bad):
    with pytest.raises(ValueError):
        check({**BOX, **bad})
