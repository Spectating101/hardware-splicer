

PUSHER = "Can you quote a pusher-indexer for our cassava chips? If the pusher hits a stone, retract immediately and pause for ten seconds."


def _pusher(started: bool) -> dict:
    stone = {"type": "when", "quote": "If the pusher hits a stone, retract immediately and pause for ten seconds.", "when": {"all": [{"signal": "stone", "op": "on"}]},
             "then": {"all": [{"signal": "retracting", "op": "on"}]}, "for_s": 10}
    push = {"type": "when", "quote": "a pusher-indexer for our cassava chips", "when": {"all": [{"signal": "start", "op": "on"}]}, "then": {"all": [{"signal": "pushing", "op": "on"}]}}
    return {"signals": {"stone": {"kind": "event"}, "start": {"kind": "event", "momentary": True, "assumed": True}, "retracting": {"kind": "output"}, "pushing": {"kind": "output"}},
            "rules": [stone, *([push] if started else [])], "main_job": {"quote": "a pusher-indexer for our cassava chips", "does": "pushes the root forward a slice at a time", "signals": ["pushing"]}}


def test_a_machine_named_only_by_its_exceptions_still_has_its_main_job():
    from hardware_splicer import behaviour_checks as bc, behaviour_reader as br

    only = br.spec(br.verify(PUSHER, _pusher(False)), request=PUSHER)
    assert only["main_job"]["rules"] == [] and "HS has no test for it" in bc.brief_section(only)
    both = br.spec(br.verify(PUSHER, _pusher(True)), request=PUSHER)
    assert both["main_job"]["rules"] == ["r2"] and "HS tries it in r2" in bc.brief_section(both)
    made_up = {**_pusher(True), "main_job": {"quote": "a robot that fries chips", "signals": ["pushing"]}}
    assert "main_job" not in br.verify(PUSHER, made_up), "the main job is in the client's own words or is not kept"


def test_a_rule_that_only_stops_the_machine_does_not_show_its_job():
    from hardware_splicer import behaviour_checks as bc

    off = {"id": "r1", "type": "when", "then": {"all": [{"signal": "pushing", "op": "off"}]}}
    never = {"id": "r2", "type": "never", "cond": {"all": [{"signal": "pushing", "op": "on"}]}}
    assert bc.does(["pushing"], [off, never]) == []
    assert bc.does(["temp"], [{"id": "r3", "type": "hold", "signal": "temp"}]) == ["r3"]


def test_a_stepper_needs_something_that_steps_it():
    from hardware_splicer import behaviour_checks as bc

    motor = {"part_number": "NEMA17-T8", "item": "42 NEMA 17 T8 lead-screw stepper linear actuator"}
    assert "no stepper driver" in bc.undriven([motor, {"item": "24 V supply"}])[0]
    for ok in ({"item": "A4988 module"}, {"item": "DM542 stepper driver"}, {"item": "Creality 3D printer mainboard"}):
        assert bc.undriven([motor, ok]) == []
    assert bc.undriven([{"item": "NEMA 17 steel mounting bracket"}, {"item": "DC gear motor"}]) == []


def test_a_sensor_nobody_bought_senses_nothing():
    from hardware_splicer import behaviour_checks as bc

    spec = {"signals": {"fan_jammed": {"kind": "event"}, "warning": {"kind": "output"}, "key_sent": {"kind": "report"}}}
    def ask(jam, bom):
        return bc.unsourced(spec, {"function": {"behaviour": {"signals": {"fan_jammed": jam, "key_sent": {"hid": "a"},
                            "warning": {"pin": 6, "part_number": "BUZ", "how": "the pin feeds the buzzer"}}}}}, bom)
    assert "senses it" in ask({"pin": 3}, [{"part_number": "BUZ"}])[0]
    assert "senses it" in ask({"pin": 3, "part_number": "HALL", "how": "latches on a missed pulse"}, [{"part_number": "BUZ"}])[0], "not in the parts list"
    assert "(how)" in ask({"pin": 3, "part_number": "HALL"}, [{"part_number": "BUZ"}, {"part_number": "HALL"}])[0]
    assert ask({"pin": 3, "part_number": "HALL", "how": "latches on a missed pulse"}, [{"part_number": "BUZ"}, {"part_number": "HALL"}]) == []


def test_a_limit_on_how_often_is_no_rhythm_the_machine_must_keep():
    """"At most once every 2 minutes" became "every 2 min: fan is on", and a design was failed for not blowing at nobody (24 Dec 2026)."""
    from hardware_splicer import behaviour_reader as br

    said = "A motion check triggers the fan at most once every 2 minutes. Every 6 hours it waters for 10 seconds."
    data = {"signals": {"fan": {"kind": "output"}, "pump": {"kind": "output"}}, "rules": [
        {"type": "every", "quote": "triggers the fan at most once every 2 minutes", "every_s": 120, "then": {"all": [{"signal": "fan", "op": "on"}]}},
        {"type": "every", "quote": "Every 6 hours it waters for 10 seconds", "every_s": 21600, "for_s": 10, "then": {"all": [{"signal": "pump", "op": "on"}]}}]}
    got = br.verify(said, data)
    assert [r["every_s"] for r in got["rules"]] == [21600] and "not a rhythm" in got["aside"][0]["why"]


def test_what_never_starts_does_not_keep_the_rest_of_a_stop_from_being_tried():
    """A medicine alarm's stop button went untested because one of the four things it stops had no rule that starts it (24 Dec 2026)."""
    from hardware_splicer import behaviour_reader as br

    said = "At 08:00 it beeps. When the button is pressed, everything stops."
    on, off = (lambda s: {"signal": s, "op": "on"}), (lambda s: {"signal": s, "op": "off"})
    data = {"signals": {"button": {"kind": "event", "momentary": True}, "beeper": {"kind": "output"}, "siren": {"kind": "output"}}, "rules": [
        {"type": "at", "quote": "At 08:00 it beeps", "time": "08:00", "then": {"all": [on("beeper")]}},
        {"type": "when", "quote": "When the button is pressed, everything stops", "when": {"all": [on("button")]}, "then": {"all": [off("beeper"), off("siren")]}}]}
    got = br.verify(said, data)
    assert got["rules"][1]["then"] == {"all": [off("beeper")]} and "when siren comes on" in got["aside"][0]["why"]
    again = br.verify(said, {**data, **{k: got[k] for k in ("signals", "rules")}})  # HS checks a kept reading once more
    assert again["rules"] == got["rules"]


def test_a_pump_on_a_bare_pin_is_seen():
    from hardware_splicer import behaviour_checks as bc

    spec = {"signals": {"pump": {"kind": "output"}}}
    pump = {"part_number": "P1", "item": "5 V DC submersible water pump"}

    def said(how, *more, load=pump):
        mj = {"function": {"behaviour": {"signals": {"pump": {"pin": 5, "part_number": load["part_number"], "how": how}}}}}
        return bc.unsourced(spec, mj, [load, {"part_number": "U1", "item": "Arduino Uno R3"}, *more])
    assert "no line of the parts list is one" in said("low-side logic-level MOSFET stage switches the 5 V rail")[0]
    assert "cannot carry" in said("the pin goes HIGH and the water moves")[0]
    for ok in ("logic-level MOSFET module, 5 V", "5V 單路繼電器模組", "DRV8871 breakout", "smart plug 110 V", "ULN2003 board"):
        assert said("low-side MOSFET stage switches the 5 V rail", {"part_number": "Q1", "item": ok}) == []
    assert said("the pin drives it straight, 8 mA", load={"part_number": "B1", "item": "5 V active piezo buzzer"}) == []
    assert said("the signal wire sets its angle", load={"part_number": "S1", "item": "SG90 servo"}) == []
