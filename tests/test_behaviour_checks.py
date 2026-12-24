import itertools
import json
from pathlib import Path

import pytest

from hardware_splicer import behaviour_checks as bc, behaviour_reader as br, builds, firmware_compile, firmware_sim, function_checks, usb_hid
from tests.behaviour_cases import BOM, CASES, on, q, run

needs_sim = pytest.mark.skipif(firmware_sim.harness_path() is None or firmware_compile.cli_path() is None, reason="simavr harness or arduino-cli missing")


def hw(name):
    c = CASES[name]
    spec = bc.resolve(bc.make_spec(c["signals"], c["rules"]), c["machine"])[0]
    got, fails = bc.hardware(spec, c["machine"], BOM)
    assert not fails, fails
    return spec, got


# ------------------------------------------------------------------ the rules

def test_every_case_becomes_rules_a_person_can_read():
    for name, c in CASES.items():
        spec = bc.make_spec(c["signals"], c["rules"])
        assert spec["class"] == "behaviour" and not spec["not_checked"], name
        assert all(r["says"] for r in spec["rules"])
    says = [r["says"] for r in bc.make_spec(CASES["egg incubator"]["signals"], CASES["egg incubator"]["rules"])["rules"]]
    assert says[0] == "Hold egg temperature at 37.5 C, give or take 0.5"
    assert says[3] == "Every 4 h: turner is on, for 30 s"


@pytest.mark.parametrize("rule,why", [
    ({"type": "dance"}, "type must be"),
    ({"type": "when", "when": on("lid"), "then": on("ghost")}, "no signal named 'ghost'"),
    ({"type": "when", "when": on("fan"), "then": on("fan")}, "fan is output"),
    ({"type": "never", "cond": {"all": [q("temp", "above", None)]}}, "needs a figure"),
    ({"type": "count", "event": "lid", "n": 1, "then": on("fan")}, "n from 2 to 50"),
    ({"type": "at", "time": "25:00", "then": on("fan")}, "HH:MM"),
])
def test_a_rule_hs_cannot_run_is_listed_with_why_and_never_counted(rule, why):
    signals = {"lid": {"kind": "event"}, "fan": {"kind": "output"}, "temp": {"kind": "quantity", "unit": "C"}}
    spec = bc.make_spec(signals, [{"quote": "x", **rule}])
    assert spec["class"] is None and why in spec["not_checked"][0]["why"]


# ------------------------------------------------------------------ the reader

REQUEST = "If the hose runs dry for 4 seconds, shut the pump. Hold 37 C. Every half an hour stir for 10 seconds. When the battery is low, beep."


def read(rules, signals=None):
    signals = signals or {"hose_dry": {"kind": "event"}, "pump": {"kind": "output"}, "temp": {"kind": "quantity", "unit": "C"}, "stirrer": {"kind": "output"},
                          "battery": {"kind": "quantity", "unit": "V"}, "beeper": {"kind": "output"}, "start": {"kind": "event", "momentary": True, "assumed": True}}
    return br.verify(REQUEST, {"signals": signals, "rules": rules})


def test_words_and_figures_that_are_not_in_the_request_are_set_aside():
    got = read([{"type": "when", "quote": "shut the pump at once please", "when": on("hose_dry"), "then": on("!pump")},
                {"type": "hold", "quote": "Hold 37 C", "signal": "temp", "value": 38},
                {"type": "every", "quote": "Every half an hour stir for 10 seconds", "every_s": 3600, "for_s": 10, "then": on("stirrer")}])
    assert got["rules"] == [] and len(got["aside"]) == 3


def test_times_are_converted_and_a_lone_condition_is_understood():
    got = read([{"type": "every", "quote": "Every half an hour stir for 10 seconds", "every_s": 1800, "for_s": 10, "then": {"signal": "stirrer", "op": "on"}},
                {"type": "when", "quote": "If the hose runs dry for 4 seconds, shut the pump", "held_s": 4, "within_s": 2, "when": on("hose_dry"), "then": [{"signal": "pump", "op": "off"}]}])
    assert len(got["rules"]) == 2
    assert got["rules"][1]["held_s"] == 4 and "within_s" not in got["rules"][1]  # the client gave no reaction time, so HS's applies


def test_a_limit_without_a_figure_is_left_for_the_designer_and_named():
    got = read([{"type": "when", "quote": "When the battery is low, beep", "when": {"all": [{"signal": "battery", "op": "below", "value": None}]}, "then": on("beeper")}])
    spec = br.spec(got)
    assert "no figure" in spec["rules"][0]["says"]
    _, fails, _ = bc.resolve(spec, {})
    assert "function.behaviour.figures.r1.battery" in fails[0]
    done, fails, chosen = bc.resolve(spec, {"function": {"behaviour": {"figures": {"r1.battery": {"value": 3.4, "basis": "cell datasheet"}}}}})
    assert not fails and done["rules"][0]["says"] == "When battery is below 3.4 V: beeper is on" and chosen[0]["value"] == 3.4


def test_a_limit_given_in_one_sentence_stands_where_another_relies_on_it():
    text = "Jaw temp 140 C max. If overtemp then cut power."
    signals = {"jaw": {"kind": "quantity", "unit": "C"}, "heater": {"kind": "output"}}
    cut = {"type": "when", "quote": "If overtemp then cut power", "when": {"all": [q("jaw", "above", 140)]}, "then": on("!heater")}
    top = {"type": "never", "quote": "Jaw temp 140 C max", "cond": {"all": [q("jaw", "above", 140)]}}
    assert len(br.verify(text, {"signals": signals, "rules": [top, cut]})["rules"]) == 2
    assert br.verify(text, {"signals": signals, "rules": [cut]})["rules"] == []


def test_an_assumed_start_is_said_out_loud_and_dropped_where_something_else_starts_it():
    alone = read([{"type": "when", "quote": "stir for 10 seconds", "when": on("start"), "then": on("stirrer")}])
    assert any(n["kind"] == "assumed" for n in br.spec(alone)["not_checked"])
    both = read([{"type": "when", "quote": "stir for 10 seconds", "when": on("start"), "then": on("stirrer")},
                 {"type": "every", "quote": "Every half an hour stir for 10 seconds", "every_s": 1800, "for_s": 10, "then": on("stirrer")}])
    assert [r["type"] for r in both["rules"]] == ["every"]


def test_what_a_second_reading_found_and_no_rule_covers_is_listed():
    got = read([{"type": "hold", "quote": "Hold 37 C", "signal": "temp", "value": 37}])
    spec = br.spec(got, [{"kind": "setpoint", "quote": "Hold 37 C"}, {"kind": "fault", "quote": "If the hose runs dry for 4 seconds, shut the pump"}, {"kind": "budget", "quote": "x"}])
    assert [n["quote"] for n in spec["not_checked"]] == ["If the hose runs dry for 4 seconds, shut the pump"]


# ------------------------------------------------------------------ the declared world

def test_a_missing_or_impossible_world_names_the_field():
    c = CASES["plant waterer"]
    spec = bc.make_spec(c["signals"], c["rules"])
    mj = json.loads(json.dumps(c["machine"]))
    b = mj["function"]["behaviour"]
    del b["signals"]["warning"]
    b["states"]["soil"].update(max=25, start=20)
    b["flows"][0]["part_number"] = "NOPE"
    fails = "\n".join(bc.hardware(spec, mj, BOM)[1])
    assert "signals.warning: missing" in fails and "states.soil: must run past 30" in fails and "'NOPE' is not a part_number" in fails


def test_a_bare_chip_with_no_board_to_solder_it_to_is_refused(tmp_path):
    bom = [{"part_number": "ATMEGA32U4-AU"}, {"part_number": "ATMEGA328P-PU"}, {"part_number": "PRO-MICRO-5V"}]
    assert [f.split(":")[0] for f in bc.bare_chips(tmp_path, bom)] == ["bom ATMEGA32U4-AU"]
    (tmp_path / "main.kicad_pcb").write_text("")
    assert bc.bare_chips(tmp_path, bom) == []


def test_a_usb_report_needs_a_board_with_usb():
    c = json.loads(json.dumps(CASES["phone gamepad"]))
    c["machine"]["controller"] = CASES["curtain"]["machine"]["controller"]
    assert any("no USB port" in f for f in bc.hardware(bc.make_spec(c["signals"], c["rules"]), c["machine"], BOM)[1])


def test_on_an_android_phone_each_button_has_one_right_number():
    c = CASES["phone gamepad"]
    request = "The Android phone must see them as a USB gamepad: the a button"
    spec = br.spec({"signals": c["signals"], "rules": c["rules"]}, request=request)
    assert spec["gamepad_host"] == "android" and "a `button 1`" in bc.brief_section(spec)
    fails = bc.hardware(spec, c["machine"], BOM)[1]
    assert sorted(f.split("signals.")[1].split(".")[0] for f in fails) == ["pad_l", "pad_r"]  # it sends 5 and 6, which are Y and Z there
    assert "`button 7`" in fails[0]


# ------------------------------------------------------------------ the guards against an empty pass

def test_no_firmware_at_all_passes_no_rule_of_any_case():
    for name in CASES:
        spec, got = hw(name)
        runs, cannot = bc.plan(spec, got)
        assert not cannot, (name, cannot)
        assert not bc.vacuous(spec, got, runs), name


LID = {"lid_open": {"kind": "event"}, "motor": {"kind": "output"}}
LID_RULE = {"type": "when", "quote": "stop when the lid opens", "when": on("lid_open"), "then": on("!motor"), "within_s": 1}
LID_MACHINE = {"controller": CASES["curtain"]["machine"]["controller"], "function": {"behaviour": {"signals": {"lid_open": {"pin": 2}, "motor": {"pin": 5}}}}}


@needs_sim
@pytest.mark.parametrize("body,result", [("digitalWrite(5, !digitalRead(2));", "passed"), ("digitalWrite(5, HIGH);", "failed"), ("digitalWrite(5, LOW);", "not tested")])
def test_a_stop_is_tried_on_whatever_the_firmware_runs_by_itself_and_never_passed_on_nothing(tmp_path, body, result):
    """No rule says when the motor must be on: a cut-off is still tested where the firmware has it on, and only there."""
    fw = tmp_path / "firmware/fw/fw.ino"
    fw.parent.mkdir(parents=True)
    fw.write_text("void setup(){pinMode(2,INPUT);pinMode(5,OUTPUT);} void loop(){" + body + " delay(5);}")
    fails, rep = bc.check(bc.make_spec(LID, [LID_RULE]), tmp_path, LID_MACHINE, BOM)
    assert rep["rules"][0]["result"] == result and bool(fails) == (result != "passed")


def test_a_limit_hs_itself_crossed_is_not_held_against_the_firmware_but_a_second_crossing_is():
    spec, got = hw("egg incubator")
    never = spec["rules"][1]
    sc = {"start": {"box": 25}, "script": [(1.0, {"set": {"box": 45}})]}

    def seen(path):
        w = bc.World(got, {"script": []})
        w.times = [i * 0.1 for i in range(len(path))]
        w.rows = [({}, {"egg_temperature": v}, {}) for v in path]
        return bc.Seen(spec, got, w, None)

    assert bc.broke_never(spec, got, sc, seen([25] * 10 + [45] * 20 + [30] * 20), never) is None
    assert bc.broke_never(spec, got, sc, seen([25] * 10 + [45] * 20 + [30] * 20 + [41] * 5), never)


def test_a_hold_off_band_is_tried_inside_the_band_where_only_memory_helps():
    signals = {"board_temp": {"kind": "quantity", "unit": "C"}, "charging": {"kind": "output"}}
    spec = bc.make_spec(signals, [{"type": "always", "quote": "charge", "then": on("charging")},
                                  {"type": "when", "quote": "above 45 cut until below 40", "when": {"all": [q("board_temp", "above", 45)]}, "then": on("!charging"),
                                   "until": {"all": [q("board_temp", "below", 40)]}}])
    got, fails = bc.hardware(spec, {"controller": CASES["curtain"]["machine"]["controller"], "function": {"behaviour": {
        "signals": {"board_temp": {"state": "b", "sensors": [{"pin": "A0", "points": [[0, 0], [100, 5]]}]}, "charging": {"pin": 5}},
        "states": {"b": {"start": 30, "min": 0, "max": 100, "basis": "x"}}}}}, BOM)
    assert not fails
    run_ = next(r for r in bc.plan(spec, got)[0] if r["rule"] == "r2" and r["name"] == "does it")
    temps = [w["set"]["b"] for _, w in run_["script"] if "set" in w]
    assert temps[0] > 45 and temps[1] == 42.5 and temps[2] < 40


# ------------------------------------------------------------------ the runs, against stand-ins for firmware (no simulator needed)
# A stand-in is a function of (seconds, events, quantities, time of day in s or None) that says which outputs are on. Each pair below is a
# machine that does what was asked, which must pass, and one that does not; both came out wrong before 22 Dec 2026.

def stand_in(spec, got, sc, fw):
    world, t, outs = bc._world(got, sc), 0.0, {}
    h, m, s = map(int, sc["rtc"].split("T")[1].split(":")) if sc.get("rtc") else (0, 0, 0)
    lines = {n: [] for n in got["reports"]}
    while t <= sc["seconds"]:
        ans = world.step(t, {n: float(outs.get(n, 0.0) > 0 if isinstance(outs.get(n), bool) else outs.get(n, 0.0)) for n in got["outputs"]})
        outs = fw(t, {e: world.event(e) for e in got["events"]}, {q_: world.quantity(q_) for q_ in got["quantities"]}, h * 3600 + m * 60 + s + t if sc.get("rtc") else None)
        for n in lines:
            if outs.get(n):
                lines[n] += [(t, 1.0), (t + 1.0, 0.0)]
        t += ans.get("next_s") or ans["skip_s"] + bc.DT
    seen = bc.Seen(spec, got, world, None)
    seen.lines.update(lines)
    return seen


def faults(case, make, told=None):
    """What the engine finds wrong with a stand-in, by rule, what it could not try included. ``told`` collects what the client is told of a
    state that was not settled."""
    spec, _, _ = bc.resolve(bc.make_spec(case["signals"], case["rules"]), case["machine"])
    got, fails = bc.hardware(spec, case["machine"], BOM)
    assert not fails, fails
    runs, cannot = bc.plan(spec, got)
    empty = bc.vacuous(spec, got, runs)

    def play(todo):
        return [(sc, stand_in(spec, got, sc, make())) for sc in todo]

    rows, old = bc.fair(spec, got, runs, cannot, play, lambda row: row[1])
    out, tried = [f"{r}: {why}" for r, why in [*cannot.items(), *empty.items()]], {}
    for sc, seen in rows:
        tried.setdefault(sc["rule"], []).append((sc, bc.judge(spec, sc, seen), bool(sc.get("either")) and bc.stood_idle(spec, got, sc, seen)))
    out += [f"{r['id']} {sc['name']}: {hit}" for sc, seen in rows + old for r in spec["rules"] if r["type"] == "never" and (hit := bc.broke_never(spec, got, sc, seen, r))]
    for rule, rows in tried.items():
        wrong, but = bc.settle(rows)
        out += [f"{rule} {sc['name']}{', with ' + sc['state'] if sc.get('state') else ''}: {f}" for sc, f in wrong]
        if told is not None and but:
            told[rule] = but
    return out


def small(signals, rules, bind, states=None, flows=(), **more):
    return {"signals": signals, "rules": [{"quote": "x", **r} for r in rules], "machine": {"controller": CASES["curtain"]["machine"]["controller"], "function": {"behaviour": {
        "signals": bind, "states": {n: {"basis": "x", **s} for n, s in (states or {}).items()}, "flows": [{"part_number": "PART-1", "basis": "x", **f} for f in flows], **more}}}}


def dispenser(lock=True, dose=2.0):
    m = {"run": False, "locked": False, "ok": 0.0, "was": False}

    def fw(t, e, q_, clock):
        m["ok"] = m["ok"] if e["supply_hose_dry"] or e["bubbles_passing"] else t
        m["locked"] = t - m["ok"] >= 4 or m["locked"] and not e["reset"]
        m["run"] = (m["run"] or e["start"] and not m["was"] and not (lock and m["locked"])) and t - m["ok"] < 4 and q_["dispensed_volume"] < dose
        m["was"] = e["start"]
        return {"pump": m["run"], "start_button_locked": m["locked"]}
    return fw


def curtain(gives_up=99):
    m = {"dir": 0, "since": 0.0, "was": False, "jam": False}

    def fw(t, e, q_, clock):
        if e["button"] and not m["was"]:
            m.update(dir=m["dir"] or (-1 if e["at_open_end"] else 1), since=t, jam=False)
        m["was"] = e["button"]
        m["jam"] |= e["jam"]
        if m["jam"] or t - m["since"] > gives_up or e["at_open_end"] and m["dir"] > 0 or e["at_closed_end"] and m["dir"] < 0:
            m["dir"] = 0
        return {"opening": m["dir"] > 0, "closing": m["dir"] < 0, "beeper": m["jam"]}
    return fw


def stirrer(drive=None):
    m = {"run": False, "sum": 0.0, "jam": -9.0}

    def fw(t, e, q_, clock):
        m["run"] |= clock is not None and int(clock // 60) in (480, 990)
        m["jam"] = t if e["jam"] else m["jam"]
        if t - m["jam"] < 2 or not m["run"]:
            return {"stirring_reverse": 0.5 * (t - m["jam"] < 2)}
        m["sum"] = min(1.0, max(0.0, m["sum"] + (45 - q_["speed_rpm"]) * 0.0005))
        return {"stirring_forward": drive or min(1.0, max(0.0, m["sum"] + (45 - q_["speed_rpm"]) * 0.005))}
    return fw


def indexer(beeps=3, halts=True):
    m = {"halt": None, "step": 0.0}

    def fw(t, e, q_, clock):
        m["halt"] = t if m["halt"] is None and any(e.values()) else m["halt"]
        m["step"] = t if t - m["step"] >= 45 else m["step"]
        since = -1.0 if m["halt"] is None else t - m["halt"]
        return {"indexing": (since < 0 or not halts) and m["step"] > 0 and t - m["step"] < 1.5, "beeper": 0 <= since < 0.4 * beeps and since % 0.4 < 0.2}
    return fw


def dryer(top=56, tied=False, runs_s=10800):
    m = {"on": None, "heat": False}

    def fw(t, e, q_, clock):
        m["on"] = t if e["start"] and m["on"] is None else m["on"]
        m["heat"] = q_["air_temp"] < top - 2 or m["heat"] and q_["air_temp"] < top
        run_ = m["on"] is not None and t - m["on"] < runs_s
        return {"blower_fan": run_ and (m["heat"] or not tied), "heater": run_ and m["heat"], "vent_open": q_["air_temp"] > 62}
    return fw


def press(cut=3.7):
    m = {"run": False, "leak": False}

    def fw(t, e, q_, clock):
        m["leak"] |= e["leak"]
        m["run"] = (m["run"] or e["start"]) and not m["leak"]
        return {"diaphragm_pump": m["run"] and q_["pressure"] < cut, "valve_closed": m["leak"]}
    return fw


@pytest.mark.parametrize("name,right,wrong,says", [
    ("detergent dispenser", dispenser, lambda: dispenser(lock=False), "it must stay so until reset"),  # a start asked for while it is locked out
    ("detergent dispenser", dispenser, lambda: dispenser(dose=1.6), "it is to go on until dispensed volume is above 2 litres"),
    ("curtain", curtain, lambda: curtain(gives_up=6), "it is to go on until at open end"),
    ("sesame stirrer", stirrer, lambda: stirrer(0.5625), "reaches it and holds, with no jam: not seen"),  # 45 rpm only once the clock starts it; and by feedback
    ("tray indexer", indexer, lambda: indexer(beeps=1), "came 1 time, asked for 3"),
    ("tray indexer", indexer, lambda: indexer(halts=False), "when its time comes round"),
    ("pipette dryer", dryer, lambda: dryer(top=67), "air temp is above 65 C"),  # the vent, once open, itself ends the overheating
    ("pipette dryer", dryer, lambda: dryer(tied=True), "asked for 3 h"),
    ("pipette dryer", dryer, lambda: dryer(runs_s=1800), "asked for 3 h"),
    ("filter press", press, lambda: press(cut=99), "left running for longer than it takes to get there: pressure is above 4 bar"),
])
def test_a_right_machine_passes_and_a_wrong_one_does_not(name, right, wrong, says):
    assert faults(CASES[name], right) == []
    assert any(says in f for f in faults(CASES[name], wrong)), faults(CASES[name], wrong)


SEALER = small({"temp": {"kind": "quantity", "unit": "C"}, "heater": {"kind": "output"}, "red_led": {"kind": "output"}, "start": {"kind": "event", "momentary": True}},
               [{"type": "when", "when": on("start"), "then": {"all": [q("temp", "within", 175)]}},
                {"type": "when", "when": {"all": [q("temp", "above", 195)]}, "then": on("!heater", "red_led")}],
               {"temp": {"state": "bar", "sensors": [{"pin": "A0", "points": [[0, 0.5], [250, 4.5]]}]}, "heater": {"pin": 5}, "red_led": {"pin": 6}, "start": {"pin": 2}},
               {"bar": {"start": 25, "min": 0, "max": 300, "rest": 25, "leak_per_s": 0.01}}, [{"output": "heater", "state": "bar", "per_s": 4}])


def sealer(top=176, lamp=True):
    m = {"on": False, "trip": False}

    def fw(t, e, q_, clock):
        m["trip"] |= q_["temp"] > 195
        m["on"] = (m["on"] or e["start"]) and not m["trip"]
        return {"heater": m["on"] and q_["temp"] < top, "red_led": lamp and m["trip"]}
    return fw


def test_a_figure_a_button_asks_for_is_held_not_passed_through_and_says_what_heats():
    assert faults(SEALER, sealer) == []
    assert any("reaches it and holds" in f for f in faults(SEALER, lambda: sealer(top=999)))
    # no rule names the heater as on: that the bar is to reach 175 C says so, and so the cut-off can be tried
    assert any(f.startswith("r2 does it") for f in faults(SEALER, lambda: sealer(lamp=False)))


def test_a_pause_may_end_by_itself_and_a_stop_may_not():
    def box(words):
        return small({"start": {"kind": "event", "momentary": True}, "wet": {"kind": "event"}, "fan": {"kind": "output"}},
                     [{"type": "when", "when": on("start"), "then": on("fan")}, {"type": "when", "quote": words, "when": on("wet"), "then": on("!fan")}],
                     {"start": {"pin": 2}, "wet": {"pin": 3}, "fan": {"pin": 5}})

    def resumes():
        m = {"on": False}

        def fw(t, e, q_, clock):
            m["on"] |= e["start"]
            return {"fan": m["on"] and not e["wet"]}
        return fw
    assert faults(box("if condensation then pause fan"), resumes) == []
    assert any("by itself" in f for f in faults(box("if condensation then stop fan"), resumes))


def test_a_line_is_printed_once_beside_what_goes_on():
    gate = small({"blocked": {"kind": "event"}, "gate_open": {"kind": "output"}, "logged": {"kind": "report"}},
                 [{"type": "when", "held_s": 12, "when": on("blocked"), "then": on("gate_open", "logged")}], {"blocked": {"pin": 2}, "gate_open": {"pin": 5}, "logged": {"serial": "WARN"}})

    def sorter(log=True):
        m = {"ok": 0.0, "open": False}

        def fw(t, e, q_, clock):
            m["ok"] = t if not e["blocked"] else m["ok"]
            was, m["open"] = m["open"], t - m["ok"] >= 12
            return {"gate_open": m["open"], "logged": log and m["open"] and not was}
        return fw
    assert faults(gate, sorter) == []
    assert any("logged" in f for f in faults(gate, lambda: sorter(log=False)))


def test_a_press_must_reach_a_phone_at_once_and_a_printed_warning_need_not():
    pad, logger = hw("phone gamepad"), small({"temp": {"kind": "quantity", "unit": "C"}, "logged": {"kind": "report"}},
                                             [{"type": "fault", "fault": {"kind": "sensor_lost", "signal": "temp"}, "then": on("logged")}],
                                             {"temp": {"state": "s", "sensors": [{"pin": "A0", "points": [[0, 0.5], [50, 2]]}]}, "logged": {"serial": "SENSOR"}}, {"s": {"start": 20, "min": 0, "max": 50}})
    spec = bc.make_spec(logger["signals"], logger["rules"])
    runs = bc.plan(spec, bc.hardware(spec, logger["machine"], BOM)[0])[0]
    waits = [c["by"] - c["after"] for r in runs for c in r["checks"] if c["do"] == "becomes"]
    assert waits and all(w == pytest.approx(bc.REACT_S) for w in waits)
    press = next(r for r in bc.plan(*pad)[0] if r["rule"] == "r1")["checks"]
    assert any(c["do"] == "becomes" and c["by"] - c["after"] == pytest.approx(bc.REPORT_S) for c in press)


def test_no_jump_is_as_long_as_a_time_the_client_gave():
    lid = small({"start": {"kind": "event", "momentary": True}, "open": {"kind": "event"}, "fan": {"kind": "output"}},
                [{"type": "when", "for_s": 28800, "when": on("start"), "then": on("fan")}, {"type": "when", "held_s": 4, "when": on("open"), "then": on("!fan")}],
                {"start": {"pin": 2}, "open": {"pin": 3}, "fan": {"pin": 5}})
    spec = bc.make_spec(lid["signals"], lid["rules"])
    runs = bc.plan(spec, bc.hardware(spec, lid["machine"], BOM)[0])[0]
    assert max(r["seconds"] for r in runs) > 28800 and all((r.get("lapse") or 0) <= 3.2 for r in runs)


def test_what_comes_round_may_begin_at_power_on_and_its_tank_is_a_guard_not_a_goal():
    mister = small({"start": {"kind": "event", "momentary": True}, "pump": {"kind": "output"}, "tank": {"kind": "quantity", "unit": "mL"}},
                   [{"type": "every", "every_s": 1200, "then": on("pump")}, {"type": "when", "when": on("start"), "then": on("pump")},
                    {"type": "when", "quote": "If the tank drops below 500 mL, stop pumping", "when": {"all": [q("tank", "below", 500)]}, "then": on("!pump")}],
                   {"start": {"pin": 2}, "pump": {"pin": 5}, "tank": {"state": "t", "sensors": [{"pin": "A0", "points": [[0, 0.5], [5000, 4.5]]}]}},
                   {"t": {"start": 4000, "min": 0, "max": 5000}}, [{"output": "pump", "state": "t", "per_s": -20}])

    def sprayer(button=True, first=0.0):
        m = {"go": first, "round": first, "was": False}

        def fw(t, e, q_, clock):
            if t - m["round"] >= 1200:
                m["go"] = m["round"] = t
            if button and e["start"] and not m["was"]:
                m["go"] = t
            m["was"] = e["start"]
            return {"pump": 0 <= t - m["go"] < 20 and q_["tank"] >= 500}
        return fw
    assert faults(mister, sprayer) == []
    assert any(f.startswith("r2") for f in faults(mister, lambda: sprayer(button=False)))


def test_nothing_has_passed_until_it_first_does():
    """ "If nothing falls for 5 seconds": at power-on nothing has fallen yet, so the 5 seconds run from there."""
    counter = small({"stick": {"kind": "event", "momentary": True}, "red_light": {"kind": "output"}},
                    [{"type": "when", "after_s": 5, "quote": "if nothing falls for 5 seconds, flash a red light", "when": on("!stick"), "then": on("red_light")}], {"stick": {"pin": 2}, "red_light": {"pin": 5}})

    def watch(wait=5):
        m = {"last": 0.0}

        def fw(t, e, q_, clock):
            m["last"] = t if e["stick"] else m["last"]
            return {"red_light": t - m["last"] > wait}
        return fw
    assert faults(counter, watch) == []
    assert any("before the 5 s" in f for f in faults(counter, lambda: watch(1)))


@pytest.mark.parametrize("words,n", [("beep three times", 3), ("then beep twice", 2), ("flash the red lamp 5 times", 5), ("beep once", 1), ("beep a few times", None), ("sound the buzzer", None), ("stirring three times a day", None)])
def test_how_often_it_is_to_beep_is_read_from_the_words(words, n):
    assert bc.times_said(words) == n


# ------------------------------------------------------------------ a rule that does not say which state it is meant for

DOCK_SIGNALS = {"phone_in_dock": {"kind": "event"}, "lamp_glow": {"kind": "output"}, "buzzer": {"kind": "output"}, "break_cue_paused": {"kind": "output"}}
DOCK_PINS = {"phone_in_dock": {"pin": 2, "active_low": True}, "lamp_glow": {"pin": 5}, "buzzer": {"pin": 6}, "break_cue_paused": {"pin": 7}}
GLOWS = {"type": "when", "quote": "glows while the phone is docked", "when": on("phone_in_dock"), "then": on("lamp_glow"), "only": True}
BUZZES = {"type": "every", "quote": "buzzes gently for 5 seconds every 45 minutes as a break cue", "every_s": 2700, "for_s": 5, "then": on("buzzer")}
PAUSES = {"type": "when", "quote": "pauses if I lift the phone for quick 2FA", "when": on("!phone_in_dock"), "then": on("break_cue_paused"), "only": True}


def dock(*rules, **signals):
    return small({**DOCK_SIGNALS, **signals}, list(rules), {**DOCK_PINS, **{n: {"pin": 8 + i} for i, n in enumerate(signals)}})


def cue(works=lambda e: e["phone_in_dock"], every=2700, for_s=5, sounds=True, more=lambda e, buzz: {}):
    """Counts only while ``works``, and keeps its count while it does not."""
    m = {"t": 0.0, "count": 0.0, "since": None}

    def fw(t, e, q_, clock):
        m["count"], m["t"] = m["count"] + (t - m["t"] if works(e) else 0.0), t
        if m["count"] >= every:
            m["count"], m["since"] = m["count"] - every, t
        buzz = sounds and works(e) and m["since"] is not None and t - m["since"] < for_s
        return {"lamp_glow": e["phone_in_dock"], "buzzer": buzz, "break_cue_paused": not e["phone_in_dock"], **more(e, buzz)}
    return fw


def test_a_timer_is_tried_with_the_machine_at_work_and_not_where_the_client_pauses_it():
    case = dock(GLOWS, BUZZES, PAUSES)
    told = {}
    assert faults(case, cue, told) == [] and not told, "the words settle it, so there is nothing to ask"
    for wrong, says in ((lambda: cue(sounds=False), "came on 0 time(s)"), (lambda: cue(every=1800), "asked for every 45 min"), (lambda: cue(for_s=20), "asked for 5 s"),
                        (lambda: cue(works=lambda e: not e["phone_in_dock"]), "came on 0 time(s)")):
        got = faults(case, wrong)
        assert any(f.startswith("r2 comes round on time, with phone in dock: ") and says in f for f in got), got


@pytest.mark.parametrize("rules", [
    [GLOWS, BUZZES, {**PAUSES, "then": on("!buzzer")}],                                                     # the pause switches the cue itself off
    [GLOWS, {**GLOWS, "then": on("fan")}, BUZZES, PAUSES],                                                  # more happens while it works than while it does not
    [GLOWS, BUZZES, {**PAUSES, "then": on("fan")}],                                                         # only the client's words say "pauses"
    [GLOWS, BUZZES, {**PAUSES, "quote": "x", "then": on("!cue_running")}],
])
def test_what_the_other_rules_make_of_a_state_decides(rules):
    case = dock(*rules, fan={"kind": "output"}, cue_running={"kind": "output"})
    spec = bc.make_spec(case["signals"], case["rules"])
    bind = case["machine"]["function"]["behaviour"]["signals"]
    got, fails = bc.hardware(spec, case["machine"], BOM)
    assert not fails, (fails, bind)
    timed = [r for r in bc.plan(spec, got)[0] if r["rule"] == next(r["id"] for r in spec["rules"] if r["type"] == "every")]
    assert [r["state"] for r in timed] == ["phone in dock"] and timed[0]["script"][0][1]["events"] == {"phone_in_dock": True}


def test_a_pause_is_tried_on_a_cue_that_was_coming_round():
    case = dock(GLOWS, BUZZES, {**PAUSES, "then": on("!buzzer"), "only": False})
    assert faults(case, cue) == []
    got = faults(case, lambda: cue(works=lambda e: True))  # it never pauses
    assert any(f.startswith("r3 when its time comes round") and "while no phone in dock" in f for f in got), got


def test_where_nothing_settles_the_state_each_is_tried_and_the_client_is_told_which_it_was():
    other = {"type": "when", "quote": "an amber light while it is out", "when": on("!phone_in_dock"), "then": on("break_cue_paused"), "only": True}
    case = json.loads(json.dumps(dock(GLOWS, BUZZES, other)).replace("break_cue_paused", "amber_light"))
    amber = lambda e, buzz: {"amber_light": not e["phone_in_dock"]}  # noqa: E731
    told = {}
    assert faults(case, lambda: cue(more=amber), told) == []
    assert told["r2"].startswith("It did this with phone in dock, and nothing with no phone in dock.")
    told = {}
    assert faults(case, lambda: cue(works=lambda e: True, more=amber), told) == [] and not told
    got = faults(case, lambda: cue(sounds=False, more=amber))
    assert [f.split(":")[0] for f in got if f.startswith("r2 comes")] == ["r2 comes round on time, with no phone in dock", "r2 comes round on time, with phone in dock"], got

    def two_paces():  # right in one state is no excuse for a wrong time in the other
        docked, out = cue(more=amber), cue(works=lambda e: not e["phone_in_dock"], every=600, more=amber)
        return lambda t, e, q_, clock: {**docked(t, e, q_, clock), **({} if e["phone_in_dock"] else {"buzzer": out(t, e, q_, clock)["buzzer"]})}
    assert any("with no phone in dock: came round after 10" in f for f in faults(case, two_paces))


def hourly(works, others):
    m = {"hour": 0, "since": 0.0}

    def fw(t, e, q_, clock):
        if t // 3600 != m["hour"]:
            m["hour"], m["since"] = t // 3600, t
        return {"feed": works(e, q_) and t - m["since"] < 10, **others(e, q_)}
    return fw


def test_one_reaction_does_not_make_its_cause_a_state_to_work_in():
    """Only a beep speaks of the jam, so the hourly feed is meant without one; a feeder that feeds only when jammed is wrong."""
    feeder = small({"jam": {"kind": "event"}, "feed": {"kind": "output"}, "beeper": {"kind": "output"}},
                   [{"type": "every", "every_s": 3600, "then": on("feed")}, {"type": "when", "when": on("jam"), "then": on("beeper")}], {"jam": {"pin": 2}, "feed": {"pin": 5}, "beeper": {"pin": 6}})

    def fw(when):
        return lambda: hourly(lambda e, q_: when(e), lambda e, q_: {"beeper": e["jam"]})
    assert faults(feeder, fw(lambda e: True)) == [] and faults(feeder, fw(lambda e: not e["jam"])) == []
    assert any("with no jam: came on 0 time(s)" in f for f in faults(feeder, fw(lambda e: e["jam"])))


@pytest.mark.parametrize("rule,fw_on", [
    ({"type": "at", "time": "08:00", "for_s": 5}, lambda t, n, clock: clock is not None and 28800 <= clock < 28805),
    ({"type": "always"}, lambda t, n, clock: True),
    ({"type": "count", "event": "knock", "n": 3}, lambda t, n, clock: n >= 3),
])
def test_the_other_rules_that_say_nothing_of_a_state_are_tried_at_work_too(rule, fw_on):
    case = dock(GLOWS, {**rule, "quote": "x", "then": on("buzzer")}, PAUSES, knock={"kind": "event", "momentary": True})

    def firmware(works):
        def make():
            m = {"n": 0, "was": False, "at": -1.0}

            def fw(t, e, q_, clock):
                if e.get("knock", False) and not m["was"] and t - m["at"] > 0.5 and works(e):
                    m["n"], m["at"] = m["n"] + 1, t
                m["was"] = e.get("knock", False)
                return {"lamp_glow": e["phone_in_dock"], "break_cue_paused": not e["phone_in_dock"], "buzzer": works(e) and fw_on(t, m["n"], clock)}
            return fw
        return make
    vacuous = [f for f in faults(case, firmware(lambda e: e["phone_in_dock"])) if "everything on" not in f]  # "always on" is what no firmware does too
    assert vacuous == []
    assert any(f.startswith("r2 ") and ", with phone in dock: not seen" in f for f in faults(case, firmware(lambda e: not e["phone_in_dock"])))


def test_a_figure_is_held_with_the_machine_at_work():
    case = small({"lid_closed": {"kind": "event"}, "temp": {"kind": "quantity", "unit": "C"}, "heater": {"kind": "output"}, "ready_lamp": {"kind": "output"}},
                 [{"type": "hold", "signal": "temp", "value": 40, "tol": 2}, {"type": "when", "when": on("!lid_closed"), "then": on("!heater")}, {"type": "when", "when": on("lid_closed"), "then": on("ready_lamp")}],
                 {"lid_closed": {"pin": 2}, "heater": {"pin": 5}, "ready_lamp": {"pin": 6}, "temp": {"state": "box", "sensors": [{"pin": "A0", "points": [[0, 0.5], [100, 4.5]]}]}},
                 {"box": {"start": 20, "min": 0, "max": 100, "rest": 20, "leak_per_s": 0.01}}, [{"output": "heater", "state": "box", "per_s": 1}])

    def box(works):
        return lambda: lambda t, e, q_, clock: {"heater": works(e) and q_["temp"] < 40, "ready_lamp": e["lid_closed"]}
    assert [f for f in faults(case, box(lambda e: e["lid_closed"])) if f.startswith("r1")] == []
    assert any(f.startswith("r1 reaches it and holds, with lid closed: not seen") for f in faults(case, box(lambda e: not e["lid_closed"])))


def test_daylight_is_a_state_as_much_as_a_switch_is():
    case = small({"light": {"kind": "quantity", "unit": "lux"}, "feed": {"kind": "output"}, "green": {"kind": "output"}, "night_pause": {"kind": "output"}},
                 [{"type": "every", "every_s": 3600, "for_s": 10, "then": on("feed")}, {"type": "when", "when": {"all": [q("light", "above", 50)]}, "then": on("green"), "only": True},
                  {"type": "when", "quote": "it is paused below 50 lux", "when": {"all": [q("light", "below", 50)]}, "then": on("night_pause"), "only": True}],
                 {"light": {"state": "sky", "sensors": [{"pin": "A0", "points": [[0, 0], [1000, 5]]}]}, "feed": {"pin": 5}, "green": {"pin": 6}, "night_pause": {"pin": 7}},
                 {"sky": {"start": 10, "min": 0, "max": 1000}})

    def garden(works):
        return lambda: hourly(lambda e, q_: works(q_["light"]), lambda e, q_: {"green": q_["light"] > 50, "night_pause": q_["light"] < 50})
    assert faults(case, garden(lambda lux: lux > 50)) == []
    assert any("with light at 525 lux: came on 0" in f for f in faults(case, garden(lambda lux: lux < 50)))


@pytest.mark.parametrize("words,halted", [("pauses if I lift the phone", True), ("If I lift the phone, pause the cue", True), ("glows in the dock, pauses if I lift the phone", False),
                                          ("must never stop while docked", False), ("an amber light while it is out", False)])
def test_words_about_two_things_or_the_opposite_do_not_say_a_state_is_a_pause(words, halted):
    assert bc.halts_said({"quote": words}) is halted


DOCK_INO = """unsigned long counted=0, last=0, began=0; bool buzz=false;
void setup(){ pinMode(2,INPUT_PULLUP); pinMode(5,OUTPUT); pinMode(6,OUTPUT); pinMode(7,OUTPUT); }
void loop(){
  unsigned long n=millis(); bool in=digitalRead(2)==LOW;
  if(WORKS) counted+=n-last; last=n;
  if(counted>=EVERY){ counted-=EVERY; buzz=true; began=n; }
  if(buzz && (n-began>=5000UL || !(WORKS))) buzz=false;
  digitalWrite(5,in); digitalWrite(6,buzz); digitalWrite(7,!in); delay(5);
}"""


@needs_sim
@pytest.mark.parametrize("works,every,says", [("in", "2700000UL", None), ("in", "1800000UL", "came round after 30."), ("!in", "2700000UL", "came on 0 time(s)"), ("in", "4000000000UL", "came on 0 time(s)")])
def test_a_lamp_dock_that_pauses_passes_on_a_simulated_chip_and_broken_ones_do_not(tmp_path, works, every, says):
    (tmp_path / "firmware/fw").mkdir(parents=True)
    (tmp_path / "firmware/fw/fw.ino").write_text(DOCK_INO.replace("WORKS", works).replace("EVERY", every))
    case = dock(GLOWS, BUZZES, PAUSES)
    fails, rep = bc.check(bc.make_spec(case["signals"], case["rules"]), tmp_path, case["machine"], BOM)
    assert [r["result"] for r in rep["rules"]] == ["passed", "failed" if says else "passed", "passed"], fails
    assert rep["rules"][1]["tried_with"] == ["phone in dock"]
    assert says is None and fails == [] or "comes round on time, with phone in dock: " + says in fails[0]


# ------------------------------------------------------------------ USB

PAD = bytes.fromhex("05010905a1018503050919012910150025017501951081020501093009311581257f750895028102c0")


def test_a_gamepads_descriptor_and_reports_are_read_as_a_phone_reads_them():
    f = usb_hid.fields(PAD)
    assert usb_hid.decode(f, bytes.fromhex("0321007f81")) == {**{f"button {n}": float(n in (1, 6)) for n in range(1, 17)}, "x": 1.0, "y": -1.0}
    line, declared = usb_hid.timeline({"hid": [{"ep": 4, "descriptor": PAD.hex()}], "reports": [[1.0, 4, "0301000000"], [1.1, 4, "0301000100"], [2.0, 4, "0300000000"]]})
    assert line["button 1"] == [(1.0, 1.0), (2.0, 0.0)] and "button 16" in declared and "hat up" not in declared


def test_hat_switch_and_sleep_keys():
    flds = usb_hid.fields(bytes.fromhex("05010905a101" "0939150025077504950181427504950181" "01c0"))
    assert usb_hid.decode(flds, b"\x01") == {"hat up": 1.0, "hat right": 1.0, "hat down": 0.0, "hat left": 0.0}
    assert set(usb_hid.decode(flds, b"\x08").values()) == {0.0}
    sysc = usb_hid.fields(bytes.fromhex("05010980a10185021981298315002501750195038102750595018101c0"))
    assert usb_hid.decode(sysc, b"\x02\x02") == {"system power": 0.0, "system sleep": 1.0, "system wake": 0.0}


# ------------------------------------------------------------------ on simulated chips

@needs_sim
@pytest.mark.parametrize("name", ["guarded grinder", "phone gamepad", "pill counter", "detergent dispenser", "sesame stirrer"])
def test_the_right_firmware_passes(name):
    fails, rep = run(name)
    assert fails == [] and all(r["result"] == "passed" for r in rep["rules"])


@needs_sim
@pytest.mark.parametrize("name,what", [("guarded grinder", "starts again when the guard closes"), ("guarded grinder", "stops by itself after two seconds"),
                                       ("phone gamepad", "no debounce"), ("phone gamepad", "one button also presses another"), ("pill counter", "counts six"),
                                       ("detergent dispenser", "start button works although locked out"), ("tray indexer", "beeps but goes on indexing")])
def test_a_broken_firmware_fails(name, what):
    assert run(name, next(i for i, m in enumerate(CASES[name]["mutants"]) if m[0] == what))[0]


@needs_sim
def test_hours_pass_in_seconds_with_the_firmwares_clock_and_the_world_in_step(tmp_path):
    (tmp_path / "six").mkdir()
    (tmp_path / "six/six.ino").write_text("""unsigned long last=0; void setup(){pinMode(5,OUTPUT);}
void loop(){ unsigned long n=millis(); if(n-last>=6UL*3600000UL){ last=n; digitalWrite(5,HIGH);} if(digitalRead(5)&&n-last>=10000UL) digitalWrite(5,LOW); delay(3);}""")
    seen = []

    class Clock:
        def step(self, t, outs):
            seen.append((t, outs["p"]))
            return {"skip_s": 0.0 if 21590 < t < 21620 else 20.0}

    r = firmware_sim.simulate({"sketch": str(tmp_path / "six"), "fqbn": "arduino:avr:uno", "seconds": 21700, "pins": {"p": "D5"}, "keep_run": True,
                               "plant": {"dt_s": 0.02, "model": Clock(), "outputs": {"p": "D5"}}})
    states = r["run"]["pins"]["p"]["states"]
    assert r["run"]["clock"] and abs(states[0][0] - 21600) < 2 and abs(states[1][0] - states[0][0] - 10) < 0.1


TWO = {"signals": {"lid_closed": {"kind": "event"}, "top_awake": {"kind": "output"}, "bottom_awake": {"kind": "output"}},
       "rules": [{"type": "when", "quote": "close the lid, both sleep", "when": on("lid_closed"), "then": on("!top_awake", "!bottom_awake")},
                 {"type": "when", "quote": "open it, wake", "when": on("!lid_closed"), "then": on("top_awake", "bottom_awake")}]}
SLEEPER = """#include <HID.h>
static const uint8_t D[] PROGMEM = {0x05,1,0x09,0x80,0xA1,1,0x85,2,0x19,0x81,0x29,0x83,0x15,0,0x25,1,0x75,1,0x95,3,0x81,2,0x75,5,0x95,1,0x81,1,0xC0};
int was=-1; void say(uint8_t b){ HID().SendReport(2,&b,1); delay(30); b=0; HID().SendReport(2,&b,1); }
void setup(){ static HIDSubDescriptor n(D,sizeof D); HID().AppendDescriptor(&n); pinMode(2,INPUT_PULLUP); delay(1500); was=digitalRead(2); }
void loop(){ int l=digitalRead(2); if(l!=was){ delay(20); if(digitalRead(2)==l){ was=l; say(l==LOW ? 2 : 4); } } }"""


@needs_sim
@pytest.mark.parametrize("bottom,passes", [(SLEEPER, True), (SLEEPER.replace("? 2 : 4", "? 2 : 2"), False)])
def test_two_controllers_run_in_one_world_each_on_its_own_usb(tmp_path, bottom, passes):
    for n, text in (("top", SLEEPER), ("bottom", bottom)):
        (tmp_path / n).mkdir()
        (tmp_path / n / f"{n}.ino").write_text(text)
    board = {"catalog_id": "arduino_leonardo", "fqbn": "arduino:avr:leonardo"}
    mj = {"controllers": {n: {**board, "sketch": f"{n}/{n}.ino"} for n in ("top", "bottom")}, "function": {"behaviour": {"signals": {
        "lid_closed": {"controller": ["top", "bottom"], "pin": {"top": 2, "bottom": 2}, "active_low": True},
        **{f"{n}_awake": {"controller": n, "hid_on": "system wake", "hid_off": "system sleep", "start": True} for n in ("top", "bottom")}}}}}
    fails, rep = function_checks.check(bc.make_spec(TWO["signals"], TWO["rules"]), tmp_path, mj, BOM)
    assert (fails == []) is passes, fails
    if passes:
        assert [r["result"] for r in rep["rules"]] == ["passed", "passed"]


# ------------------------------------------------------------------ what a person is shown

def test_the_build_page_gets_each_rule_with_its_ruling():
    report = {"function": {"rules": [{"says": "When lid: motor is off", "quote": "q", "result": "not tested", "why": "w", "runs": 0, "failed": []}],
                           "not_checked": [{"quote": "q", "why": "w"}]}}
    assert builds._rules(report) == [{"says": "When lid: motor is off", "quote": "q", "result": "not tested", "runs": 0, "why": "w"}]
    assert builds._untested({"not_checked": [{"quote": "old"}]}, report) == [{"quote": "q", "why": "w"}]


def test_the_recorded_proof_has_no_miss():
    p = Path(__file__).resolve().parents[1] / "docs/status/generated/behaviour-checks-20261222/proof.json"
    proof = json.loads(p.read_text(encoding="utf-8"))
    assert set(proof) == set(CASES)
    assert all(c["right_firmware"]["passes"] and all(b["caught"] for b in c["broken"]) for c in proof.values())
    assert {n: len(c["broken"]) for n, c in proof.items()} == {n: len(c["mutants"]) for n, c in CASES.items()}


# ------------------------------------------------------------------ a request that speaks of keys in general

KEYBOARD = {"signals": {"shift_left": {"kind": "event", "what": "Shift key on the left half", "momentary": True}, "letter_right": {"kind": "event", "what": "letter key on the right half", "momentary": True},
                        "key_pressed": {"kind": "event", "what": "any pressed key", "momentary": True},
                        "capital_letter_sent": {"kind": "report", "what": "capital letter"}, "key_sent": {"kind": "report", "what": "key reported to computer"}},
            "rules": [{"type": "when", "quote": "Shift on the left with a letter on the right gives a capital", "when": {"all": [{"signal": "shift_left", "op": "on"}, {"signal": "letter_right", "op": "on"}]}, "then": {"all": [{"signal": "capital_letter_sent", "op": "on"}]}},
                      {"type": "when", "quote": "One press gives one letter", "when": {"all": [{"signal": "letter_right", "op": "on"}]}, "then": {"all": [{"signal": "key_sent", "op": "on"}]}},
                      {"type": "when", "quote": "When I let go of a key it must stop within 50 ms", "when": {"all": [{"signal": "key_pressed", "op": "off"}]}, "then": {"all": [{"signal": "key_sent", "op": "off"}]}, "within_s": 0.05}]}
TWO_KEYS = """#include <HID.h>
static const uint8_t D[] PROGMEM = {0x05,1,0x09,6,0xA1,1,0x85,1,0x05,7,0x19,0xE0,0x29,0xE7,0x15,0,0x25,1,0x75,1,0x95,8,0x81,2,0x19,0,0x29,0x77,0x95,0x78,0x81,2,0xC0};
bool now[2], seen[2]; unsigned long since[2]; uint8_t last[16];
void setup() { static HIDSubDescriptor n(D, sizeof D); HID().AppendDescriptor(&n); pinMode(2, INPUT_PULLUP); pinMode(3, INPUT_PULLUP); }
void loop() {
  for (int i = 0; i < 2; i++) { bool v = !digitalRead(2 + i); if (v != seen[i]) { seen[i] = v; since[i] = millis(); } else if (millis() - since[i] >= (v ? 5 : LET_GO)) now[i] = v; }
  uint8_t o[16] = {0}; if (now[0]) o[0] = 2; if (now[1]) o[1 + 28 / 8] |= 1 << (28 % 8);
  if (memcmp(o, last, 16) && HID().SendReport(1, o, 16) > 0) memcpy(last, o, 16);
}
"""


def test_a_key_in_general_is_tried_on_the_key_the_request_names():
    spec = bc.make_spec(KEYBOARD["signals"], KEYBOARD["rules"])
    assert bc.same_key(KEYBOARD["signals"], KEYBOARD["rules"]) == {"key_pressed": "letter_right"}
    assert "key_pressed" not in spec["signals"] and [a["signal"] for a in bc.atoms(spec["rules"][2]["when"])] == ["letter_right"]
    named = {**KEYBOARD["signals"], "key_pressed": {"kind": "event", "what": "the stop key", "momentary": True}}
    assert bc.same_key(named, KEYBOARD["rules"]) == {}, "two keys that are each named stay two"


@needs_sim
@pytest.mark.parametrize("let_go,wrong", [(5, []), (400, ["r1", "r2", "r3"])])  # a letter that lingers outlasts every press
def test_an_ordinary_keyboard_passes_and_one_that_lets_go_late_does_not(tmp_path, let_go, wrong):
    (tmp_path / "kb").mkdir()
    (tmp_path / "kb/kb.ino").write_text(TWO_KEYS.replace("LET_GO", str(let_go)))
    mj = {"controller": {"catalog_id": "arduino_leonardo", "fqbn": "arduino:avr:leonardo", "sketch": "kb/kb.ino"}, "function": {"behaviour": {"signals": {
        "shift_left": {"pin": 2, "active_low": True}, "letter_right": {"pin": 3, "active_low": True}, "capital_letter_sent": {"hid": "key 225 + key 28"}, "key_sent": {"hid": "key 28"}}}}}
    fails, rep = function_checks.check(bc.make_spec(KEYBOARD["signals"], KEYBOARD["rules"]), tmp_path, mj, BOM)
    assert [r["id"] for r in rep["rules"] if r["result"] == "failed"] == wrong, fails
    assert all(r["result"] == "passed" for r in rep["rules"] if r["id"] not in wrong)


# ------------------------------------------------------------------ another rule is an excuse only once it has been set off

LAMP = {"signals": {"dark": {"kind": "event", "what": "it is dark"}, "home": {"kind": "event", "what": "somebody is home"}, "switch": {"kind": "event", "what": "wall switch", "momentary": True},
                    "lamp": {"kind": "output", "what": "the lamp"}},
        "rules": [{"type": "when", "quote": "When it is dark and only while I am home, the lamp comes on", "when": {"all": [{"signal": "dark", "op": "on"}, {"signal": "home", "op": "on"}]},
                   "then": {"all": [{"signal": "lamp", "op": "on"}]}, "only": True},
                  {"type": "toggle", "quote": "The wall switch turns the lamp on and off", "event": "switch", "output": "lamp"}]}
LAMP_INO = """unsigned long since; bool seen;
void setup() { pinMode(2, INPUT_PULLUP); pinMode(3, INPUT_PULLUP); pinMode(4, INPUT_PULLUP); pinMode(5, OUTPUT); }
void loop() {
  bool dark = !digitalRead(2), home = !digitalRead(3), sw = !digitalRead(4);
  static bool base = false, flip = false, down = false;
  if (sw != seen) { seen = sw; since = millis(); } else if (millis() - since > 20 && sw != down) { down = sw; if (down) flip = !flip; }
  bool want = CONDITION; if (want != base) { base = want; flip = false; }
  digitalWrite(5, base != flip);
}
"""


@needs_sim
@pytest.mark.parametrize("condition,wrong", [("dark && home", []), ("dark", ["r1"])])
def test_a_switch_nobody_touched_does_not_excuse_the_lamp(tmp_path, condition, wrong):
    (tmp_path / "l").mkdir()
    (tmp_path / "l/l.ino").write_text(LAMP_INO.replace("CONDITION", condition))
    mj = {"controller": {"catalog_id": "arduino_uno", "fqbn": "arduino:avr:uno", "sketch": "l/l.ino"}, "function": {"behaviour": {"signals": {
        "dark": {"pin": 2, "active_low": True}, "home": {"pin": 3, "active_low": True}, "switch": {"pin": 4, "active_low": True}, "lamp": {"pin": 5}}}}}
    fails, rep = function_checks.check(bc.make_spec(LAMP["signals"], LAMP["rules"]), tmp_path, mj, BOM)
    assert [r["id"] for r in rep["rules"] if r["result"] == "failed"] == wrong, fails


# ------------------------------------------------------------------ what an output feeds its load, over a whole cycle

def looks(hz, duty, start, stop, end, phase=0.0):
    """What the simulator reports of a pulsing output: the share of each look of ``DT`` that it was on."""
    def until(x):
        n, rest = divmod((min(max(x, start), stop) - start) * hz + phase, 1.0)
        return (n * duty + min(rest, duty)) / hz
    times = [i * bc.DT for i in range(round(end / bc.DT) + 1)]
    return times, [0.0, *((until(b) - until(a)) / bc.DT for a, b in zip(times, times[1:]))]


@pytest.mark.parametrize("hz", [25, 30, 41, 60, 90, 98, 103, 490, 980, 31000])
def test_pulses_are_one_level_and_end_with_the_last_of_them(hz):
    for duty, phase in itertools.product((0.1, 0.2, 0.5, 0.95), (0.0, 0.13, 0.5, 0.77)):
        times, raw = looks(hz, duty, 0.2037, 1.2, 2.0, phase)
        mean, high = bc.felt(times, raw, bc.ON)
        on = [i for i, v in enumerate(raw) if v > bc.ON]
        assert all(m > bc.ON and h > bc.ON for m, h in zip(mean[on[0]:on[-1]], high[on[0]:on[-1]])), (duty, phase)
        assert max(high[on[-1] + 1:]) <= bc.ON, "off from the end of the last pulse, not a cycle later"


@pytest.mark.parametrize("hz", [1, 2, 3, 5, 8])
def test_a_blink_is_still_seen_as_one(hz):
    for duty, phase in itertools.product((0.1, 0.5, 0.85), (0.0, 0.3)):
        times, raw = looks(hz, duty, 0.2, 3.2, 4.0, phase)
        assert bc.felt(times, raw, bc.ON) == (raw, raw)


def test_a_lamp_is_lit_at_what_would_not_turn_a_motor_and_faint_pulses_are_neither_on_nor_off():
    flows = {"flows": [{"output": "heat_lamp", "needs": []}]}
    assert [bc.on_level(flows, n) for n in ("red_led", "night_light", "motor", "sealed_pump", "heat_lamp")] == [bc.LIT, bc.LIT, bc.ON, bc.ON, bc.ON]
    mean, high = bc.felt(*looks(30, 0.03, 0.2, 1.2, 1.2), bc.ON)
    assert max(mean[25:100]) <= bc.ON < min(high[25:100])


SLOW_PWM = """bool on() { static unsigned long shut = 0; unsigned long n = millis(); if (!digitalRead(2)) shut = n; return CONDITION; }
void setup() { pinMode(2, INPUT); pinMode(5, OUTPUT); }
void loop() { bool go = on(); digitalWrite(5, micros() % 33333UL < (go ? 13000UL : IDLE)); }"""


@needs_sim
@pytest.mark.parametrize("condition,idle,wrong", [
    ("n - shut < 500", "0UL", []),              # 30 Hz, and off half a second after the lid opens
    ("true", "0UL", ["r1", "r2"]),              # never stops: the low half of each cycle is no stop
    ("n - shut < 2500", "0UL", ["r1", "r2"]),   # too late
    ("n - shut < 500", "4000UL", ["r1", "r2"]),  # goes on at an eighth of the time
    ("n - shut < 500", "1000UL", ["r1", "r2"]),  # does no work any more, and is not off
])
def test_a_stop_is_judged_over_whole_cycles_of_a_slow_pwm(tmp_path, condition, idle, wrong):
    (tmp_path / "firmware/fw").mkdir(parents=True)
    (tmp_path / "firmware/fw/fw.ino").write_text(SLOW_PWM.replace("CONDITION", condition).replace("IDLE", idle))
    never = {"type": "never", "quote": "never with the lid open", "cond": on("motor", "lid_open")}
    fails, rep = bc.check(bc.make_spec(LID, [LID_RULE, never]), tmp_path, LID_MACHINE, BOM)
    assert [r["id"] for r in rep["rules"] if r["result"] == "failed"] == wrong, fails
    assert all(r["result"] == "passed" for r in rep["rules"] if r["id"] not in wrong)


BEEPS = """void setup() { pinMode(2, INPUT); pinMode(5, OUTPUT); }
void loop() { static unsigned long at = 0; static bool was = false; bool in = digitalRead(2); unsigned long n = millis();
  if (in && !was && !at) at = n; was = in;
  digitalWrite(5, at && n - at < TIMESUL * 400 && (n - at) % 400 < 200 && micros() % 25000UL < 10000UL); }"""


@needs_sim
@pytest.mark.parametrize("times,result", [("3", "passed"), ("2", "failed")])
def test_beeps_made_of_slow_pulses_are_counted_as_beeps(tmp_path, times, result):
    (tmp_path / "firmware/fw").mkdir(parents=True)
    (tmp_path / "firmware/fw/fw.ino").write_text(BEEPS.replace("TIMES", times))
    case = small({"jam": {"kind": "event"}, "beeper": {"kind": "output"}}, [{"type": "when", "quote": "on a jam, beep three times", "when": on("jam"), "then": on("beeper")}], {"jam": {"pin": 2}, "beeper": {"pin": 5}})
    fails, rep = bc.check(bc.make_spec(case["signals"], case["rules"]), tmp_path, case["machine"], BOM)
    assert rep["rules"][0]["result"] == result, fails


# ------------------------------------------------------------------ "until" beside another rule that stops the same output

VENT = small({"box": {"kind": "quantity", "unit": "C"}, "open": {"kind": "event"}, "fan": {"kind": "output"}},
             [{"type": "when", "quote": "pushes air with a fan until it drops to 20 C", "when": on("open"), "then": on("fan"), "until": {"all": [q("box", "below", 20)]}},
              {"type": "when", "quote": "if the louver is not open, fan off within 3 seconds", "when": on("!open"), "then": on("!fan"), "within_s": 3}],
             {"box": {"state": "air", "sensors": [{"pin": "A0", "points": [[0, 0.5], [50, 4.5]]}]}, "open": {"pin": 2}, "fan": {"pin": 5}}, {"air": {"start": 25, "min": 0, "max": 50}})


def vent(stop_at=20, lost_s=0.5, runs_s=99):
    m = {"open": -999.0, "since": None}

    def fw(t, e, q_, clock):
        m["open"] = t if e["open"] else m["open"]
        go = t - m["open"] < lost_s and q_["box"] >= stop_at
        m["since"] = (t if m["since"] is None else m["since"]) if go else None
        return {"fan": go and t - m["since"] < runs_s}
    return fw


def test_a_fan_that_runs_until_it_is_cool_may_stop_when_its_louver_shuts():
    assert faults(VENT, vent) == [] and faults(VENT, lambda: vent(lost_s=2.5)) == []
    for wrong, rule in ((lambda: vent(stop_at=0), "r1"), (lambda: vent(runs_s=8), "r1"), (lambda: vent(lost_s=99), "r2")):
        got = faults(VENT, wrong)
        assert got and all(f.startswith(rule) for f in got), got


def test_until_still_outlasts_its_cause_where_nothing_else_stops_it():
    alone = {**VENT, "rules": VENT["rules"][:1]}
    slow = {**VENT, "rules": [VENT["rules"][0], {**VENT["rules"][1], "held_s": 60}]}  # nor where the other rule asks for the stop only much later
    for case in (alone, slow):
        assert any("it must stay so until box is below 20 C" in f for f in faults(case, vent))
    never = {**VENT, "rules": [VENT["rules"][0], {"type": "never", "quote": "never blow on a shut louver", "cond": on("fan", "!open")}]}
    assert faults(never, vent) == [] and any(f.startswith("r2") for f in faults(never, lambda: vent(lost_s=99)))


# ------------------------------------------------------------------ an Arduino Nano: an Uno with two more analog inputs

NANO_INO = """void setup() { pinMode(5, OUTPUT); pinMode(LED_BUILTIN, OUTPUT); }
void loop() { digitalWrite(5, analogRead(PIN) > 614); }"""  # above 30 C on 0-5 V for 0-50 C


def nano(pin="A7", fan=5):
    case = small({"box": {"kind": "quantity", "unit": "C"}, "fan": {"kind": "output"}}, [{"type": "when", "quote": "fan above 30 C", "when": {"all": [q("box", "above", 30)]}, "then": on("fan"), "only": True}],
                 {"box": {"state": "air", "sensors": [{"pin": pin, "points": [[0, 0], [50, 5]]}]}, "fan": {"pin": fan}}, {"air": {"start": 25, "min": 0, "max": 50}})
    case["machine"]["controller"] = {"catalog_id": "arduino_nano", "fqbn": "arduino:avr:nano", "sketch": "firmware/fw/fw.ino"}
    return case


@needs_sim
@pytest.mark.parametrize("read,passes", [("A7", True), ("A6", False)])
def test_a_nano_reads_a_sensor_on_the_pins_an_uno_has_not(tmp_path, read, passes):
    (tmp_path / "firmware/fw").mkdir(parents=True)
    (tmp_path / "firmware/fw/fw.ino").write_text(NANO_INO.replace("PIN)", f"{read})"))
    case = nano()
    fails, rep = bc.check(bc.make_spec(case["signals"], case["rules"]), tmp_path, case["machine"], BOM)
    assert (rep["rules"][0]["result"], fails == []) == (("passed", True) if passes else ("failed", False)), fails


def test_the_nanos_two_extra_pins_only_measure():
    def said(case):
        return "\n".join(bc.hardware(bc.make_spec(case["signals"], case["rules"]), case["machine"], BOM)[1])
    assert said(nano()) == "" and "'A8'" in said(nano("A8"))
    assert "A6 of Arduino Nano is an analog input only" in said(nano(fan="A6"))
    level = nano()
    level["machine"]["function"]["behaviour"]["signals"]["box"]["sensors"] = [{"pin": "A6", "above": 30}]
    assert "analog input only" in said(level)
    twice = nano()
    twice["machine"]["function"]["behaviour"]["signals"]["box"]["sensors"] *= 2
    assert "A7 is already used" in said(twice)
    uno = nano()
    uno["machine"]["controller"] = CASES["curtain"]["machine"]["controller"]
    assert "a pin of Arduino Uno" in said(uno)


# ------------------------------------------------------------------ getting the machine going before it is stopped

BENCH = small({"start": {"kind": "event", "momentary": True}, "second_mode": {"kind": "event"}, "source_in": {"kind": "event"}, "stop": {"kind": "event", "momentary": True},
               "output": {"kind": "output"}, "load": {"kind": "output"}},
              [{"type": "when", "when": on("start"), "then": on("output")}, {"type": "when", "when": on("second_mode", "source_in"), "then": on("load")},
               {"type": "when", "when": on("stop"), "then": on("!output", "!load")}],
              {"start": {"pin": 2}, "second_mode": {"pin": 3}, "source_in": {"pin": 4}, "stop": {"pin": 7}, "output": {"pin": 5}, "load": {"pin": 6}})


def bench(settles=0.5, cuts=("output", "load")):
    """A test box: one mode or the other, never both; the load comes on once it has looked at what was plugged in."""
    m = {"output": False, "load": None, "stopped": False}

    def fw(t, e, q_, clock):
        if e["second_mode"]:
            m["output"] = False
        elif e["start"]:
            m.update(output=True, stopped=False)
        m["load"] = (m["load"] or t) if e["second_mode"] and e["source_in"] else None
        m["stopped"] |= e["stop"]
        if e["stop"] and "output" in cuts:
            m["output"] = False
        on_load = m["load"] is not None and t - m["load"] >= settles and not (m["stopped"] and "load" in cuts)
        return {"output": m["output"], "load": on_load}
    return fw


@pytest.mark.parametrize("settles", [0.2, 1.5, 4.5])
def test_a_stop_is_tried_once_the_machine_is_going_however_long_that_may_take(settles):
    assert faults(BENCH, lambda: bench(settles)) == []
    for left in ("output", "load"):  # what the button leaves on is found, though the two are never on together
        wrong = faults(BENCH, lambda: bench(settles, tuple({"output", "load"} - {left})))
        assert wrong and all(f.startswith("r3 does it: not seen within 5 s: output is off and load is off") for f in wrong), wrong


def test_what_never_comes_on_is_said_as_it_is():
    late = faults(BENCH, lambda: bench(9.0))
    assert "r3 does it: could not get the machine running: not seen within 5 s: load is on" in late and not any("stopped by itself" in f for f in late), late


COMMODE = small({"step_out_of_bed": {"kind": "event", "momentary": True}, "lid_up": {"kind": "event"}, "base_tilted": {"kind": "event"},
                 "floor_strip": {"kind": "output"}, "nurse_chime": {"kind": "output"}},
                [{"type": "when", "when": on("step_out_of_bed"), "then": on("floor_strip"), "for_s": 20}, {"type": "when", "when": on("lid_up"), "held_s": 600, "then": on("nurse_chime")},
                 {"type": "when", "when": on("base_tilted"), "then": on("!floor_strip", "!nurse_chime")}],
                {"step_out_of_bed": {"pin": 2}, "lid_up": {"pin": 3}, "base_tilted": {"pin": 4}, "floor_strip": {"pin": 5}, "nurse_chime": {"pin": 6}})


def commode(cuts=("floor_strip", "nurse_chime"), one_of_two=False):
    m = {"strip": -99.0, "lid": None, "cut": None}

    def fw(t, e, q_, clock):
        m["strip"] = t if e["step_out_of_bed"] else m["strip"]
        m["lid"] = (t if m["lid"] is None else m["lid"]) if e["lid_up"] else None
        out = {"floor_strip": t - m["strip"] < 20, "nurse_chime": m["lid"] is not None and t - m["lid"] >= 600}
        if e["base_tilted"] and m["cut"] is None:
            m["cut"] = cuts[:1] if one_of_two and all(out.values()) else cuts
        m["cut"] = m["cut"] if e["base_tilted"] else None
        if "floor_strip" in (m["cut"] or ()):
            m["strip"] = -99.0
        return {n: v and n not in (m["cut"] or ()) for n, v in out.items()}
    return fw


def test_a_stop_of_a_light_of_20_s_and_a_chime_after_10_min_finds_both_on():
    assert faults(COMMODE, commode) == []
    for left in ("floor_strip", "nurse_chime"):
        assert any(f.startswith("r3 does it: not seen within 5 s") for f in faults(COMMODE, lambda: commode(tuple({"floor_strip", "nurse_chime"} - {left})))), left
    # cuts one of them when both are on, and either when it is alone: only a run with both on shows it
    assert any(f.startswith("r3 does it") for f in faults(COMMODE, lambda: commode(one_of_two=True)))
    spec, _, _ = bc.resolve(bc.make_spec(COMMODE["signals"], COMMODE["rules"]), COMMODE["machine"])
    sc = next(r for r in bc.plan(spec, bc.hardware(spec, COMMODE["machine"], BOM)[0])[0] if r["rule"] == "r3" and r["name"] == "does it")
    assert {q_["output"] for q_ in sc["asks"]} == {"floor_strip", "nurse_chime"} and 602 < sc["seconds"] < 640


def test_a_light_that_is_over_before_the_other_can_be_on_is_tried_alone():
    case = json.loads(json.dumps(COMMODE))
    case["rules"][0]["for_s"], case["rules"][1]["when"] = 1.5, on("lid_up", "!step_out_of_bed")
    spec, _, _ = bc.resolve(bc.make_spec(case["signals"], case["rules"]), case["machine"])
    runs, cannot = bc.plan(spec, bc.hardware(spec, case["machine"], BOM)[0])
    assert not cannot and {r["label"] for r in runs if r["rule"] == "r3" and r["name"] == "does it"} == {"with floor strip on", "with nurse chime on"}


def test_a_set_up_hs_cannot_play_is_its_own_limit_and_what_it_can_is_still_tried():
    case = json.loads(json.dumps(COMMODE))
    b = case["machine"]["function"]["behaviour"]
    b["states"], b["flows"] = {"x": {"start": 0, "min": 0, "max": 1, "basis": "x"}}, [{"output": "floor_strip", "state": "x", "per_s": 1.0, "part_number": "PART-1", "basis": "x"}]
    spec, _, _ = bc.resolve(bc.make_spec(case["signals"], case["rules"]), case["machine"])
    got = bc.hardware(spec, case["machine"], BOM)[0]
    _, cannot = bc.plan(spec, got)
    assert cannot["r3"].startswith("with nurse chime on: it takes 10.") and "HS would need hours" in cannot["r3"]
    found = [f for f in faults(case, commode) if f.startswith("r3")]
    assert found == [f"r3: {cannot['r3']}"]  # listed as not tested, and nothing held against the design
    assert any(f.startswith("r3 does it: not seen") for f in faults(case, lambda: commode(("nurse_chime",))))


def test_no_run_ends_or_stops_an_output_before_the_time_the_client_gave_it():
    for name in CASES:
        spec, got = hw(name)
        for sc in bc.plan(spec, got)[0]:
            for q_ in sc.get("asks") or []:
                assert q_["asked"] + q_["wait"] < q_["at"] <= sc["seconds"], (name, sc["name"])
            assert all(c[k] <= sc["seconds"] + 0.01 for c in sc["checks"] if not c.get("setup") for k in ("by", "at", "to") if k in c), (name, sc["name"])


# ------------------------------------------------------------------ "off until I press reset"

LATCH = small({"start": {"kind": "event", "momentary": True}, "reset": {"kind": "event", "momentary": True}, "amps": {"kind": "quantity", "unit": "A"}, "output": {"kind": "output"}},
              [{"type": "when", "when": on("start"), "then": on("output")},
               {"type": "when", "when": {"all": [q("amps", "above", 1)]}, "then": on("!output"), "until": on("reset")}],
              {"start": {"pin": 2}, "reset": {"pin": 3}, "amps": {"state": "a", "sensors": [{"pin": "A0", "points": [[0, 0], [3, 3]]}]}, "output": {"pin": 5}},
              {"a": {"start": 0, "min": 0, "max": 3}})


def latch(reset="ready", locks=True):
    m = {"on": False, "cut": False, "was": False}

    def fw(t, e, q_, clock):
        m["on"] |= e["start"] and not m["was"] and not (m["cut"] and locks)
        m["was"] = e["start"]
        if q_["amps"] > 1:
            m.update(on=False, cut=True)
        elif e["reset"] and m["cut"] and reset != "dead":
            m.update(on=reset == "on", cut=False)
        return {"output": m["on"]}
    return fw


def test_a_reset_may_switch_it_on_again_or_make_it_ready_to_start():
    assert faults(LATCH, lambda: latch("on")) == [] and faults(LATCH, lambda: latch("ready")) == []
    assert any("it must end on reset, by itself or once start is pressed after that" in f for f in faults(LATCH, lambda: latch("dead")))
    assert any("it must stay so until reset" in f for f in faults(LATCH, lambda: latch(locks=False)))
    brief = bc.brief_section(bc.make_spec(LATCH["signals"], LATCH["rules"]))
    assert "After reset it may come on again by itself, or be ready and wait for start" in brief and brief.count("HS accepts both") == 1


STAMPER = {"signals": {"start": {"kind": "event", "momentary": True}, "stamp": {"kind": "output"}},
           "rules": [{"type": "repeats", "quote": "press start and it stamps 5 bags, then stops", "when": on("start"), "then": on("stamp"), "n": 5}]}


def test_how_often_the_machine_does_it_must_be_in_the_words():
    got = br.verify("Press start and it stamps 5 bags, then stops.", {"signals": STAMPER["signals"], "rules": [{**STAMPER["rules"][0], "n": n} for n in (5, 6)]})
    assert [r["n"] for r in got["rules"]] == [5] and "how many times" in got["aside"][0]["why"]
    spec = bc.make_spec(STAMPER["signals"], STAMPER["rules"])
    assert bc.open_figures(spec)[0][0] == "r1.seconds" and "5 times, no more and no fewer" in spec["rules"][0]["says"]


@needs_sim
def test_a_round_of_the_same_thing_is_counted_to_its_end(tmp_path):
    def stamper(n, apart=600, says=6):
        (tmp_path / "fw").mkdir(exist_ok=True)
        (tmp_path / "fw/fw.ino").write_text("void setup(){pinMode(2,INPUT_PULLUP);pinMode(5,OUTPUT);} void loop(){ if(digitalRead(2)==LOW){ for(int i=0;i<%d;i++){digitalWrite(5,1);delay(300);digitalWrite(5,0);delay(%d);} while(digitalRead(2)==LOW); } }" % (n, apart - 300))
        mj = {"controller": {"catalog_id": "arduino_uno", "fqbn": "arduino:avr:uno", "sketch": "fw/fw.ino"}, "function": {"behaviour": {
            "signals": {"start": {"pin": 2, "active_low": True}, "stamp": {"pin": 5}}, "figures": {"r1.seconds": {"value": says, "basis": "5 strokes of 0.6 s and a margin"}}}}}
        fails, report = bc.check(bc.make_spec(STAMPER["signals"], STAMPER["rules"]), tmp_path, mj, BOM)
        return fails, report["rules"][0]["result"]
    assert stamper(5) == ([], "passed")
    assert "came 4 times, asked for 5" in stamper(4)[0][0]
    assert "came 6 times" in stamper(6)[0][0]
    assert "came 5 times" not in str(stamper(5, says=2)[0]) and stamper(5, says=2)[1] == "failed"


def test_at_once_is_a_second_and_said_to_be_hs_own_figure():
    rule = {"type": "when", "quote": "Pressing stop ends it at once", "when": on("start"), "then": on("!stamp")}
    got = bc.make_spec(STAMPER["signals"], [rule, {**rule, "quote": "stop ends it"}])["rules"]
    assert got[0]["within_s"] == 1.0 and "what HS takes" in got[0]["says"] and "within_s" not in got[1]


@needs_sim
def test_what_it_does_when_the_last_one_is_done(tmp_path):
    words = "Press start and it stamps 5 bags. When the bags are done it beeps."
    one = {"type": "repeats", "quote": "it stamps 5 bags", "when": on("start"), "then": on("stamp"), "n": 5}
    got = br.verify(words, {"signals": {**STAMPER["signals"], "beeper": {"kind": "output"}}, "rules": [one, {**one, "quote": "When the bags are done it beeps", "finally": on("beeper")}]})
    assert len(got["rules"]) == 2 and not got["aside"]
    spec = bc.make_spec(got["signals"], got["rules"])
    (tmp_path / "fw").mkdir()

    def faults_of(body):
        (tmp_path / "fw/fw.ino").write_text("void setup(){pinMode(2,INPUT_PULLUP);pinMode(5,OUTPUT);pinMode(6,OUTPUT);} void loop(){ if(digitalRead(2)==LOW){ for(int i=0;i<5;i++){digitalWrite(5,1);delay(300);digitalWrite(5,0);delay(300);} %s } }" % body)
        round_ = {"value": 6, "basis": "5 strokes of 0.6 s and a margin"}
        mj = {"controller": {"catalog_id": "arduino_uno", "fqbn": "arduino:avr:uno", "sketch": "fw/fw.ino"}, "function": {"behaviour": {
            "signals": {"start": {"pin": 2, "active_low": True}, "stamp": {"pin": 5}, "beeper": {"pin": 6}}, "figures": {"r1.seconds": round_, "r2.seconds": round_}}}}
        return bc.check(spec, tmp_path, mj, BOM)[0]
    assert faults_of("digitalWrite(6,1);delay(500);digitalWrite(6,0);") == []
    assert any("not seen within 5 s of the last one: beeper is on" in f for f in faults_of(""))


@needs_sim
def test_a_sensor_of_the_designers_own_that_comes_round(tmp_path):
    """24 marks under a table: the request speaks of a start button and a motor, and only the firmware knows of the marks."""
    spec = bc.make_spec({"start": {"kind": "event", "momentary": True}, "motor": {"kind": "output"}}, [{"type": "repeats", "quote": "goes on 6 times", "when": on("start"), "then": on("motor"), "n": 6}])
    marks = {"pin": 3, "every": 15, "from": 0, "to": 4, "active_low": True}

    def of(marks, **more):
        return {"controller": {"catalog_id": "arduino_uno", "fqbn": "arduino:avr:uno", "sketch": "fw/fw.ino"}, "function": {"behaviour": {
            "signals": {"start": {"pin": 2, "active_low": True}, "motor": {"pin": 5}, "marks": {"state": "angle", "sensors": [marks], "part_number": "PART-1", "how": "a black stripe turns the sensor off", **more}},
            "states": {"angle": {"start": 0, "min": 0, "max": 3600, "basis": "ten turns"}}, "flows": [{"output": "motor", "state": "angle", "per_s": 20, "part_number": "PART-1", "basis": "measured"}],
            "figures": {"r1.seconds": {"value": 12, "basis": "6 steps of about 1.5 s"}}}}}
    (tmp_path / "fw").mkdir()
    (tmp_path / "fw/fw.ino").write_text("""void setup(){pinMode(2,INPUT_PULLUP);pinMode(3,INPUT_PULLUP);pinMode(5,OUTPUT);}
void step(){ digitalWrite(5,1); while(digitalRead(3)==LOW); while(digitalRead(3)==HIGH); digitalWrite(5,0); delay(500); }
void loop(){ if(digitalRead(2)==LOW) for(int i=0;i<6;i++) step(); }""")
    assert bc.check(spec, tmp_path, of(marks), BOM)[0] == []
    assert bc.unsourced(spec, of(marks), BOM)[0].count("start") and not any("marks" in f for f in bc.unsourced(spec, of(marks), BOM))
    assert any("marks" in f for f in bc.unsourced(spec, of(marks, part_number="NOT-LISTED"), BOM))
    assert "0 <= from < to <= every" in bc.hardware(bc.resolve(spec, of(marks))[0], of({**marks, "to": 15}), BOM)[1][0]


@needs_sim
def test_a_report_and_an_output_that_must_never_be_together(tmp_path):
    """No machine without firmware can report anything, so a "never both" with a report in it is shown by seeing each half on its own."""
    spec = bc.make_spec({"start": {"kind": "event", "momentary": True}, "motor": {"kind": "output"}, "picture": {"kind": "report"}}, [
        {"type": "repeats", "quote": "takes 3 pictures", "when": on("start"), "then": on("picture"), "n": 3}, {"type": "never", "quote": "never while it turns", "cond": on("picture", "motor")}])
    mj = {"controller": {"catalog_id": "arduino_uno", "fqbn": "arduino:avr:uno", "sketch": "fw/fw.ino"}, "function": {"behaviour": {
        "signals": {"start": {"pin": 2, "active_low": True}, "motor": {"pin": 5}, "picture": {"serial": "CLICK"}}, "figures": {"r1.seconds": {"value": 12, "basis": "3 rounds of 3 s"}}}}}
    (tmp_path / "fw").mkdir()

    def result(turn, click):
        (tmp_path / "fw/fw.ino").write_text("void setup(){Serial.begin(9600);pinMode(2,INPUT_PULLUP);pinMode(5,OUTPUT);} void loop(){ if(digitalRead(2)==LOW) for(int i=0;i<3;i++){ %s delay(500); %s delay(2000);} }" % (turn, click))
        return bc.check(spec, tmp_path, mj, BOM)[1]["rules"][1]["result"]
    assert result("digitalWrite(5,1); delay(500); digitalWrite(5,0);", 'Serial.println("CLICK");') == "passed"
    assert result("digitalWrite(5,1);", 'Serial.println("CLICK"); delay(300); digitalWrite(5,0);') == "failed"
    assert result("", 'Serial.println("CLICK");') == "not tested", "the motor never ran, so nothing was shown"


@needs_sim
def test_a_motor_with_several_coils_is_on_while_any_of_them_is(tmp_path):
    """Each coil of a stepper is off for longer than HS takes for a pulse; the motor is not. And "stop" is tried on what turns only now and then."""
    spec = bc.make_spec({"start": {"kind": "event", "momentary": True}, "stop": {"kind": "event", "momentary": True}, "turning": {"kind": "output"}}, [
        {"type": "repeats", "quote": "turns 3 times", "when": on("start"), "then": on("turning"), "n": 3}, {"type": "when", "quote": "stop ends it at once", "when": on("stop"), "then": on("!turning")}])
    coils = {f"c{i}": {"pin": 4 + i} for i in range(4)}
    mj = {"controller": {"catalog_id": "arduino_uno", "fqbn": "arduino:avr:uno", "sketch": "fw/fw.ino"}, "function": {"behaviour": {
        "signals": {"start": {"pin": 2, "active_low": True}, "stop": {"pin": 3, "active_low": True}, "turning": {"any_of": list(coils)}, **coils}, "figures": {"r1.seconds": {"value": 8, "basis": "3 turns of 2.4 s"}}}}}
    (tmp_path / "fw").mkdir()

    def results(stops):
        (tmp_path / "fw/fw.ino").write_text("""bool go=false; int n=0; unsigned long t=0;
void off(){ for(int i=4;i<8;i++) digitalWrite(i,0); }
void setup(){ pinMode(2,INPUT_PULLUP); pinMode(3,INPUT_PULLUP); for(int i=4;i<8;i++) pinMode(i,OUTPUT); }
void loop(){ if(digitalRead(2)==LOW && !go){ go=true; n=0; t=millis(); } %s
  if(!go) return; unsigned long in=millis()-t; if(in<900){ int p=(in/20)%%4; for(int i=0;i<4;i++) digitalWrite(4+i,i==p); } else off();
  if(in>2300){ t=millis(); if(++n==3) go=false; } }""" % ("if(digitalRead(3)==LOW){ go=false; off(); }" if stops else ""))
        return [r["result"] for r in bc.check(spec, tmp_path, mj, BOM)[1]["rules"]]
    assert results(True) == ["passed", "passed"] and results(False) == ["passed", "failed"]
    mj["function"]["behaviour"]["signals"]["turning"] = {"any_of": ["c0", "ghost"]}
    assert "any_of" in bc.hardware(bc.resolve(spec, mj)[0], mj, BOM)[1][0]


REMOTE = """bool was = false;
void press(int pin) { digitalWrite(pin, HIGH); delay(PRESS); digitalWrite(pin, LOW); }
void setup() { pinMode(3, INPUT_PULLUP); pinMode(6, OUTPUT); pinMode(7, OUTPUT); }
void loop() { bool now = digitalRead(3) == LOW; if (now != was) { was = now; press(now ? 6 : 7); } }
"""


@needs_sim
@pytest.mark.parametrize("press, passes", [(400, True), (60, False)])
def test_a_socket_switched_by_the_two_keys_of_its_remote(tmp_path, press, passes):
    """One pin switches it on, another off; only a printed line could be judged before (24 Dec 2026)."""
    (tmp_path / "fw").mkdir()
    (tmp_path / "fw/fw.ino").write_text(f"const int PRESS = {press};\n" + REMOTE)
    on_ = lambda n, op="on": {"all": [{"signal": n, "op": op}]}  # noqa: E731
    spec = bc.make_spec({"cat": {"kind": "event"}, "pump": {"kind": "output"}}, [{"type": "when", "quote": "x", "when": on_("cat"), "then": on_("pump")}, {"type": "when", "quote": "y", "when": on_("cat", "off"), "then": on_("pump", "off")}])
    bom = [{"part_number": "S", "item": "push button"}, {"part_number": "R", "item": "remote-controlled socket"}, {"part_number": "O", "item": "optocoupler PC817"}]
    signals = {"cat": {"pin": 3, "active_low": True, "part_number": "S", "how": "closes to GND"}, "pump": {"on_by": "key_on", "off_by": "key_off", "start": False, "press_s": 0.2, "part_number": "R", "how": "its remote's keys"},
               "key_on": {"pin": 6, "part_number": "O", "how": "across the ON key"}, "key_off": {"pin": 7, "part_number": "O", "how": "across the OFF key"}}
    mj = {"controller": {"catalog_id": "arduino_uno", "fqbn": "arduino:avr:uno", "sketch": "fw/fw.ino"}, "function": {"behaviour": {"signals": signals}}}
    fails, report = bc.check(spec, tmp_path, mj, bom)
    assert (not fails) is passes, fails
    assert (report["rules"][0]["result"] == "passed") is passes
    signals["pump"]["on_by"] = "nothing"
    assert any("name outputs of your own that have a pin" in f for f in bc.check(spec, tmp_path, mj, bom)[0])
