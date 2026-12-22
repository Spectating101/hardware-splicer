import json
from pathlib import Path

import pytest

from hardware_splicer import behaviour_checks as bc, behaviour_reader as br, builds, firmware_compile, firmware_sim, function_checks, usb_hid
from tests.behaviour_cases import BOM, CASES, on, q, run

needs_sim = pytest.mark.skipif(firmware_sim.harness_path() is None or firmware_compile.cli_path() is None, reason="simavr harness or arduino-cli missing")


def hw(name):
    c = CASES[name]
    spec = bc.make_spec(c["signals"], c["rules"])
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
@pytest.mark.parametrize("name", ["guarded grinder", "phone gamepad", "pill counter"])
def test_the_right_firmware_passes(name):
    fails, rep = run(name)
    assert fails == [] and all(r["result"] == "passed" for r in rep["rules"])


@needs_sim
@pytest.mark.parametrize("name,what", [("guarded grinder", "starts again when the guard closes"), ("guarded grinder", "stops by itself after two seconds"),
                                       ("phone gamepad", "no debounce"), ("phone gamepad", "one button also presses another"), ("pill counter", "counts six")])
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
