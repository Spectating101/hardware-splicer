"""What a motor out of an old device does on a supply, worked out from the maps' own figures. No animation: a wrong answer here would be shown to a person as what happens."""
import json

import pytest

from hardware_splicer import bench_run, splice_joins, splice_map, splice_record

AXIS, STRIP = "printer/carriage_axis", "printer/carriage_encoder/0"
ADAPTER = {"a": "Mains adapter of router", "b": "carriage", "need": f"{AXIS}/1", "state": "not_known"}
DRIVER = {"a": "driver board", "b": "carriage", "need": f"{AXIS}/0", "state": "not_known"}
READER = {"a": "controller", "b": "strip", "need": STRIP, "state": "not_known"}


def ran(modules, joins=(), device="printer", map_="inkjet-printer"):
    record = splice_record.checked({"devices": [{"name": device, "map": map_, "modules": [{"module": m, "state": "used"} for m in modules]},
                                                {"name": "router", "map": "wifi-router", "modules": [{"module": "power_brick", "state": "used"}]}], "joins": list(joins)})
    return {r["module"]: r for r in splice_joins.look(record)["runs"]}


def test_a_brushed_motor_on_a_bare_supply_runs_one_way_and_stands_at_the_end():
    r = ran(["carriage_axis"], [ADAPTER])["carriage_axis"]
    assert r["state"] == "one_way" and not r["loops"]
    places = [x for _, x in r["tracks"]["position_mm"]]
    assert places == sorted(places) and places[-1] == places[-2] == 323  # it never comes back
    assert r["figures"]["standstill_a"] == [0.42, 0.61]  # 12 V over 28.8 and 19.7 ohm; about 0.5 A was measured on one
    assert r["tracks"]["current_a"][-1][1] == pytest.approx(sum(r["figures"]["standstill_a"]) / 2, abs=0.01)
    assert r["next"]["need"] == f"{AXIS}/0" and any("speed" in a for a in r["assumed"]) and r["evidence"]


def test_nothing_moves_without_a_supply_or_on_a_refused_one():
    assert ran(["carriage_axis"])["carriage_axis"]["tracks"] == {}
    own = ran(["carriage_axis"], [{**ADAPTER, "a": "Power supply of printer"}])["carriage_axis"]
    assert own["state"] == "refused" and own["tracks"] == {} and "24 V" in own["says"]


def test_to_and_fro_takes_a_driver_and_counting_takes_a_fed_reader():
    blind = ran(["carriage_axis"], [ADAPTER, DRIVER])["carriage_axis"]
    assert blind["state"] == "blind" and blind["loops"] and blind["tracks"]["position_mm"][-1][1] == 0
    assert blind["next"]["module"] == "carriage_encoder" and blind["next"]["need"] == STRIP  # the way on is offered, not only said
    dark = ran(["carriage_axis", "carriage_encoder"], [ADAPTER, DRIVER])["carriage_axis"]
    assert dark["state"] == "blind" and dark["next"]["need"] == STRIP
    seen = ran(["carriage_axis", "carriage_encoder"], [ADAPTER, DRIVER, READER])["carriage_axis"]
    assert seen["state"] == "counted" and seen["next"] is None
    assert seen["figures"]["strips"] == [{"per_inch": 600, "counts": 7630}, {"per_inch": 720, "counts": 9156}]  # two kinds of strip, not a range
    assert "first goes slowly to one end" in seen["says"]
    most = lambda r, t0: max(a for t, a in r["tracks"]["current_a"] if t > t0)  # noqa: E731
    assert most(blind, 1.0) == most(blind, 0) and seen["tracks"]["current_a"][-1][1] == 0  # who does not know the end runs into it


def test_what_the_map_does_not_say_hs_does_not_say():
    r = ran(["scanner_axis"], [{**ADAPTER, "need": "printer/scanner_axis/1"}])["scanner_axis"]
    assert r["state"] == "not_known" and r["tracks"] == {} and "Count its wires" in r["says"]


def test_a_supply_that_cannot_give_the_first_current_starts_nothing():
    drill = ran(["motor"], [{**ADAPTER, "need": "printer/motor/0"}], map_="cordless-drill-dead-battery")["motor"]
    assert drill["state"] == "refused" and drill["tracks"] == {}  # it asks 85 A and more: the join itself is refused
    whole = splice_map.maps()["inkjet-printer"]
    tiny = {"name": "tiny", "figures": {"v": 12, "a_max": 0.2}}
    [r] = bench_run.runs([{"name": "printer", "map": whole, "modules": [{"module": "carriage_axis", "state": "used"}]}], [], [{**ADAPTER, "a": "tiny"}], [tiny])
    assert r["state"] == "still" and "does not start" in r["says"] and r["tracks"] == {}


def test_what_turns_is_drawn_slowly_and_says_so():
    whole = splice_map.maps()["cordless-drill-dead-battery"]
    pack = {"name": "pack", "figures": {"v": 18, "a_max": 400}}
    [r] = bench_run.runs([{"name": "drill", "map": whole, "modules": [{"module": "motor", "state": "used"}]}], [], [{"a": "pack", "b": "motor", "need": "drill/motor/0", "state": "fits"}], [pack])
    assert r["state"] == "turns" and r["loops"] and r["tracks"]["turns"] == [[0.0, 0.0], [1.0, 1.0]]
    assert "15730 to 17600 turns a minute" in r["assumed"][0] and r["figures"]["standstill_a"][0] > 80
    assert ran(["paper_feed"])["paper_feed"]["tracks"] == {}  # brushed in some printers, a stepper in others: it stands


def test_a_design_cannot_talk_a_motor_into_moving():
    """A join called "fits" by whoever wrote it gives no figures: without volts there is no answer, and no motion."""
    r = ran(["carriage_axis"], [{**ADAPTER, "a": "my magic box", "state": "fits", "says": "trust me"}])["carriage_axis"]
    assert r["state"] == "not_known" and r["tracks"] == {}


def test_every_motion_of_every_map_says_which_motor_makes_it_or_is_not_played():
    assert set(splice_map.MOVES) == {"brushed", "stepper", "brushless", "either"}
    for m in splice_map.maps().values():
        for part in m["modules"]:
            for o in part.get("offers") or []:
                if o.get("moves"):
                    assert o["what"] == "motion" and "motor" in part["gives"], (m["id"], part["id"])


def test_the_answer_is_the_same_each_time_and_plain_json():
    a, b = (ran(["carriage_axis"], [ADAPTER]) for _ in range(2))
    assert json.dumps(a, sort_keys=True) == json.dumps(b, sort_keys=True)
    for r in a.values():
        for track in r["tracks"].values():
            assert [t for t, _ in track] == sorted(t for t, _ in track)
    assert bench_run.standstill([12, 12], {}) is None


LAW = {"ohm": [19.7, 28.8], "start_v": 0.5, "most_v": 24, "mm_s": 250.0, "at_v": 12.0, "share_free": 0.25, "rise_s": 0.12, "start_s": 0.02, "jump_s": 0.05, "turn_s": 0.15, "travel_mm": 323.0}


def test_the_knob_moves_it_by_one_law_and_ends_where_the_map_ends():
    law = ran(["carriage_axis"], [ADAPTER])["carriage_axis"]["law"]
    assert law == LAW
    assert [bench_run.at(law, v)["state"] for v in (0, 0.4, 0.6, 12, 24, 24.5, 42)] == ["still", "still", "runs", "runs", "runs", "refused", "refused"]
    speeds = [bench_run.at(law, v)["mm_s"] for v in (1, 6, 12, 24)]
    assert speeds == sorted(speeds) and speeds[2] == 250
    assert bench_run.at(law, -12)["mm_s"] == -250 and bench_run.at(law, -12)["amps"] == bench_run.at(law, 12)["amps"]  # wires swapped
    held = bench_run.at(law, 12, held=True)
    assert held["mm_s"] == 0 and [round(a, 2) for a in held["amps"]] == [0.42, 0.61] and held["amps"][0] > bench_run.at(law, 12)["amps"][0]
    assert [round(a, 1) for a in bench_run.at(law, 24, held=True)["amps"]] == [0.8, 1.2]  # "at 24 V about 1 A", says the map


def by_the_law(law, volts, t):
    """Where the axis is after ``t`` seconds from rest at one end, reckoned from the law alone."""
    v, rise = bench_run.at(law, volts)["mm_s"], law["rise_s"]
    return min(law["travel_mm"], v * t * t / (2 * rise) if t < rise else v * (t - rise / 2))


def test_the_tracks_follow_the_law_to_the_millimetre():
    """They once ran 5 % faster than their own law, and a test that allowed 6 % called it good."""
    for joins, modules in (([ADAPTER], ["carriage_axis"]), ([ADAPTER, DRIVER], ["carriage_axis"]), ([ADAPTER, DRIVER, READER], ["carriage_axis", "carriage_encoder"])):
        r = ran(modules, joins)["carriage_axis"]
        track, law = r["tracks"]["position_mm"], r["law"]
        for t, x in track[:3]:
            assert x == pytest.approx(by_the_law(law, 12, t), abs=0.2)
        end = track[2][0]
        assert end == pytest.approx(law["travel_mm"] / law["mm_s"] + law["rise_s"] / 2, abs=0.001)
        amps = dict(map(tuple, r["tracks"]["current_a"]))
        held = sum(bench_run.at(law, 12, held=True)["amps"]) / 2
        if r["state"] != "counted":
            assert amps[round(end + law["jump_s"], 3)] == pytest.approx(held, abs=0.002)
        if r["loops"]:
            back = track[3:]
            assert back[0][0] == pytest.approx(end + law["turn_s"], abs=0.001)
            assert [round(law["travel_mm"] - x, 1) for _, x in back[1:3]] == [x for _, x in track[1:3]]  # the way back is the way there


def test_the_meter_shows_what_the_papers_say_and_who_says_it():
    printer = splice_map.maps()["inkjet-printer"]
    wires = next(c for c in bench_run.meter(printer, "carriage_axis") if c["by"] == "two motor wires")
    assert wires["shows"] == ["12 to 24 V", "19.7 to 28.8 ohm with everything off"] and any(f["who"] == "the maker's own papers" and f["model"] for f in wires["from"])
    assert bench_run.meter(printer, "no such part") is None
    for m in splice_map.maps().values():
        for part in m["modules"]:
            for c in bench_run.meter(m, part["id"]):
                assert c["known"] == bool(c["shows"]) and c["from"], (m["id"], part["id"], c["by"])


def test_the_meter_is_served(tmp_path):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from hardware_splicer import splice_map_api

    app = FastAPI()
    app.include_router(splice_map_api.create_splice_map_router())
    web = TestClient(app)
    assert web.get("/v1/splice-maps/inkjet-printer/meter/carriage_encoder").json()["contacts"][0]["shows"] == ["3.3 V"]
    assert web.get("/v1/splice-maps/inkjet-printer/meter/nothing").status_code == 404


def test_a_control_pin_never_shows_what_the_supply_gives():
    """The map of a printer's supply names 3.0 to 3.24 V for its control pin, and beside it the 24 to 32 V that then come out. The second put on the first destroys it."""
    pins = {c["by"]: c for c in bench_run.meter(splice_map.maps()["inkjet-printer"], "power_supply")}
    assert pins["control pin"]["shows"] == ["3 to 3.24 V"]
    for m in splice_map.maps().values():
        for part in m["modules"]:
            asked = {(n["what"], n.get("by")): n.get("figures") or {} for side in ("needs", "offers") for n in part.get(side) or []}
            for c in bench_run.meter(m, part["id"]):
                f = asked[(c["what"], c["by"])]
                if c["what"] != "power" and any(" V" in x for x in c["shows"]):
                    assert "control_v" in f or "logic_v" in f, (m["id"], part["id"], c["by"])  # a bare v of a signal is no reading
    assert next(c for c in bench_run.meter(splice_map.maps()["laptop"], "charger") if c["by"] == "mains cord")["mains"] is True


def test_a_stalled_motor_is_a_warning_and_not_a_rest():
    r = ran(["carriage_axis"], [ADAPTER])["carriage_axis"]
    assert r["figures"]["standstill_w"] == [5.0, 7.3] and "stalled" in r["says"] and "Switch it off at once" in r["says"]
    assert "5 to 7 W" in r["care"][0] and any("fuse" in c for c in r["care"]) and any("which pole" in c for c in r["care"])
    assert "changeover relay" in r["says"]  # a driver board is one way, not the only one
    for modules in (["carriage_axis"], ["carriage_axis", "carriage_encoder"]):  # nobody counts: it meets both ends
        assert "stalled" in ran(modules, [ADAPTER, DRIVER])["carriage_axis"]["care"][0]
    seen = ran(["carriage_axis", "carriage_encoder"], [ADAPTER, DRIVER, READER])["carriage_axis"]
    assert seen["care"] and not any("stalled" in c for c in seen["care"])  # who knows the end stops before it
    assert ran(["carriage_axis"])["carriage_axis"]["care"] == []
    law, volts = r["law"], r["care_at_v"]  # a view once showed the 12 V warning at 24 V, where it is four times the heat
    assert volts == r["figures"]["v"] and r["figures"]["standstill_w"] == [round(volts[0] ** 2 / law["ohm"][1], 1), round(volts[1] ** 2 / law["ohm"][0], 1)]
