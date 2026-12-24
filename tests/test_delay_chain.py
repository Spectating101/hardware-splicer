"""Delays between joined devices, added by hand and against published figures."""
from __future__ import annotations

import pytest

from hardware_splicer.delay_chain import check


def one(stages, **more):
    return check({"chains": [{"name": "a", "stages": stages, **more}]})


def test_adds_fixed_ranged_and_waiting_stages():
    got = one([{"name": "read", "ms": 4}, {"name": "send", "ms": [2, 10]}, {"name": "frame", "every_ms": 16}])["chains"][0]
    assert (got["least_ms"], got["usual_ms"], got["most_ms"]) == (6, 4 + 6 + 8, 4 + 10 + 16)
    assert got["usual_spread_ms"] == pytest.approx((4 ** 2 + 8 ** 2) ** 0.5, abs=1e-3)
    assert got["longest_stage"] == "frame"


def test_carmacks_plain_render_loop_is_16_to_32_ms():
    # "Latency mitigation strategies" (John Carmack, 2013): input read at some moment of a 16 ms frame, then a 16 ms scanout.
    got = one([{"name": "wait for the frame", "every_ms": 16, "basis": "published"}, {"name": "scanout", "ms": 16, "basis": "published"}])["chains"][0]
    assert (got["least_ms"], got["most_ms"]) == (16, 32)
    assert got["assumed_share"] == 0


def test_picture_may_trail_its_sound_by_45_ms_and_lead_it_by_125():
    late = [{"name": "show", "ms": 46, "basis": "measured"}]
    assert not one(late, limit="sound_and_picture")["ok"]
    assert one(late, limit="sound_and_picture", ahead_ms=2)["ok"]
    assert one(late, limit="sound_and_picture", ahead_ms=171)["ok"]
    assert not one(late, limit="sound_and_picture", ahead_ms=172)["ok"]


def test_starting_earlier_mends_the_steady_part_and_never_the_spread():
    wide = [{"name": "radio", "ms": [0, 200]}]
    for ahead in (0, 100, 200):
        res = one(wide, ahead_ms=ahead, limit={"late_ms": 45, "early_ms": 45})
        assert not res["ok"]
        assert "spread alone" in res["problems"][-1]


def test_two_effects_of_one_cause_come_apart():
    spec = {"chains": [{"name": "motor", "stages": [{"name": "belt", "ms": 10}]}, {"name": "picture", "stages": [{"name": "display", "ms": [70, 90]}]}],
            "together": [{"first": "motor", "second": "picture", "apart_ms": 17, "speed": 30, "unit": "degrees", "off_by": 1}]}
    res = check(spec)
    pair = res["together"][0]
    assert pair["second_later_by_ms"] == {"least": 60, "usual": 70, "most": 80}
    assert pair["off_by"]["value"] == pytest.approx(2.4)
    assert len(res["problems"]) == 2 and "start picture 70 ms earlier and 10 ms is left" in res["problems"][0]
    spec["chains"][1]["ahead_ms"] = 70
    assert check(spec)["ok"]


def test_a_pass_on_guesses_says_so():
    assert "assumed" in one([{"name": "x", "ms": 10}], limit={"late_ms": 20})["warnings"][0]


@pytest.mark.parametrize("stage", [{"name": "x"}, {"name": "x", "ms": 1, "every_ms": 2}, {"name": "x", "ms": -1}, {"name": "x", "ms": [5, 2]}, {"name": "x", "ms": 1, "basis": "felt"}])
def test_refuses_what_it_cannot_add(stage):
    with pytest.raises(ValueError):
        one([stage])
