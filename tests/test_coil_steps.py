"""The shaft of a stepper, counted from its four coils. A picture turns a real thing by this number."""
import pytest

from hardware_splicer import coil_steps

PLACES = [p for p, _ in sorted(coil_steps._PLACES.items(), key=lambda x: x[1])]
OFF = (0, 0, 0, 0)


def edges(sequence):
    """[(pattern, how long)] as the four pins would show it."""
    out, now, t = [[], [], [], []], [0] * 4, 1.0
    for pattern, seconds in sequence:
        for n in range(4):
            if pattern[n] != now[n]:
                out[n].append([t + n * 5e-6, pattern[n]])  # one pin after the other, as digitalWrite does
                now[n] = pattern[n]
        t += seconds
    return out


def walk(first, count, way=1, dt=0.005):
    return [(PLACES[(first + way * i) % 8], dt) for i in range(count)]


def test_it_counts_both_ways_and_keeps_its_place_while_the_coils_are_off():
    assert coil_steps.half_steps(edges(walk(0, 21)))["track"][-1][1] == 20
    assert coil_steps.half_steps(edges(walk(0, 21, -1)))["track"][-1][1] == -20
    there = [*walk(0, 11), (OFF, 0.5), *walk(11, 10)]
    got = coil_steps.half_steps(edges(there))
    assert got["track"][-1][1] == 20 and got["lost"] == 0 and got["made_up"] == []


def test_a_last_step_that_gets_no_time_is_seen_and_not_counted():
    """Written after a turntable whose program switched its coils off 47 millionths of a second after the last step. Five rules had passed it."""
    round_ = []
    for stop in range(4):
        round_ += [*walk(stop * 10, 9), (PLACES[(stop * 10 + 9) % 8], 47e-6), (OFF, 0.5)]
    got = coil_steps.half_steps(edges(round_))
    assert len(got["made_up"]) == 3  # at each of the three starts that follow
    assert got["track"][-1][1] == 38  # 40 asked for, the first is where it stood, the last was never made
    mended = [(p, 0.005) if s < 0.001 else (p, s) for p, s in round_]
    whole = coil_steps.half_steps(edges(mended))
    assert whole["made_up"] == [] and whole["track"][-1][1] == 39


def test_whole_steps_are_not_taken_for_a_flaw():
    got = coil_steps.half_steps(edges([*[(PLACES[2 * i % 8], 0.005) for i in range(9)], (OFF, 0.2), *[(PLACES[(18 + 2 * i) % 8], 0.005) for i in range(5)]]))
    assert got["made_up"] == [] and got["track"][-1][1] == 26


def test_what_nobody_can_tell_is_lost_and_never_guessed():
    got = coil_steps.half_steps(edges([(PLACES[0], 0.005), (PLACES[4], 0.005), ((1, 0, 1, 0), 0.005), (PLACES[5], 0.005)]))
    assert got["lost"] == 2 and got["track"][-1][1] == 1
    assert coil_steps.half_steps(edges([(OFF, 1.0)])) is None
    assert coil_steps.half_steps([[], [], []]) is None


def test_the_playback_carries_the_way_and_the_gear_only_with_its_basis():
    from types import SimpleNamespace

    from hardware_splicer import playback

    coils = [f"coil_{n}" for n in range(1, 5)]
    hw = {"outputs": {"table": {"port": None, "low": False, "any_of": coils}, "lamp": {"port": "B0", "low": False}, **{c: {"port": "D0", "low": False} for c in coils}}}
    seen = SimpleNamespace(edges=dict(zip(coils, edges(walk(0, 101)))), t=[0.0, 3.0])
    got = playback._stepped(seen, hw, "table")
    assert got["half_steps"][-1] == [3.0, 100.0] and got["lost_steps"] == 0
    assert playback._stepped(seen, hw, "lamp") is None
    assert playback._stepped(SimpleNamespace(edges={}, t=[0.0]), hw, "table") is None  # a run kept before the edges were: no way, no guess
    low = {"outputs": {**hw["outputs"], **{c: {"port": "D0", "low": True} for c in coils}}}
    turned = {c: [[0.0, 1], *([t, 1 - v] for t, v in e)] for c, e in seen.edges.items()}
    assert playback._stepped(SimpleNamespace(edges=turned, t=[0.0, 3.0]), low, "table")["half_steps"][-1][1] == pytest.approx(100.0)
