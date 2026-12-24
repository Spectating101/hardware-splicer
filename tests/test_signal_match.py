"""Does the bought part give the signal the firmware reads? A cat fountain passed four times with two sensors of the wrong kind (24 Dec 2026)."""
import json

import pytest

from hardware_splicer import behaviour_checks as bc, engineering_toolbelt as tb, firmware_compile, firmware_sim, signal_match as sm

needs_sim = pytest.mark.skipif(firmware_sim.harness_path() is None or firmware_compile.cli_path() is None, reason="simavr harness or arduino-cli missing")
LEVEL, VOLTS, COUNT = {"pin": 3}, {"pin": "A0", "points": [[0, 0.4], [30, 1.5], [100, 3.0]]}, {"pin": 3, "every": 1, "from": 0, "to": 0.5}


def ask(item, row, title="", more=(), name="cat_near", about="the cat comes near", **k):
    line = {"part_number": "P1", "item": item}
    return sm.one(name, {"how": "", **row}, line, [line, *more], event="points" not in row and "every" not in row and "below" not in row, about=about, title=title, **k)


# what the module gives, by its shop title -> read as a level, as a voltage, as counted pulses
MODULES = [("[已含稅] US-020 超音波 測距模組 5V 可測7M", "wrong", "wrong", "wrong"), ("HC-SR04 ultrasonic", "wrong", "wrong", "wrong"), ("(A083) INA219 I2C 雙向電流 感測器 模組", "wrong", "wrong", "wrong"),
           ("HC-SR501 PIR motion sensor", "ok", "wrong", "ok"), ("RCWL-0516 microwave radar", "ok", "wrong", "ok"), ("GP2Y0A21YK0F Sharp 10-80cm", "wrong", "not_checked", "wrong"), ("ACS712 5A 電流", "wrong", "ok", "wrong"),
           ("GY-471 MAX471 3A", "wrong", "ok", "wrong"), ("DS18B20 waterproof", "wrong", "wrong", "wrong"), ("DHT22 AM2302", "wrong", "wrong", "wrong"), ("VL53L0X laser ranging", "wrong", "wrong", "wrong"), ("HX711 load cell amplifier", "wrong", "wrong", "wrong"),
           ("MAX6675 K type", "wrong", "wrong", "wrong"), ("LM35DZ", "wrong", "not_checked", "wrong"), ("YF-S201 水流", "wrong", "wrong", "ok"), ("TTP223 touch", "ok", "wrong", "ok"), ("BME280 breakout", "wrong", "wrong", "wrong"), ("12mm 按鈕開關 自復位", "ok", "wrong", "ok")]


@pytest.mark.parametrize("title, level, volts, pulses", MODULES)
def test_what_common_modules_give(title, level, volts, pulses):
    rising = {"pin": "A0", "points": [[0, 0.1], [3, 1.6]]}
    for row, want in ((LEVEL, level), (rising, volts), (COUNT, pulses)):
        if want != "not_checked":
            got = ask("sensor", row, title)
            assert got["verdict"] == want, (title, row, got)


def test_the_shop_is_believed_before_the_design():
    got = ask("analog distance sensor, 0.4 to 4.5 V", VOLTS, "US-020 超音波 測距模組")
    assert got["verdict"] == "wrong" and "one pulse" in got["says"] and "mikrocontroller.net" in got["says"] and "GP2Y0A21" in got["says"]
    # the design's own words about its part are no evidence
    assert ask("Distance sensor module for cat detection", {**VOLTS, "how": "analog 0.4-4.5 V"})["verdict"] == "not_shown"


def test_a_part_nobody_knows_is_not_shown_and_never_passes():
    got = ask("tach line of the old fan", LEVEL)
    assert got["verdict"] == "not_shown" and "Read its data sheet or measure it" in got["says"]


def test_a_circuit_in_between_counts_only_when_the_parts_list_has_it():
    how = {"pin": 3, "how": "current sense comparator asserts low when the pump stalls"}
    assert ask("sense module", how, "INA219 I2C")["verdict"] == "wrong"
    assert ask("current sensor", how, "ACS712", more=[{"part_number": "U2", "item": "LM393 comparator module"}])["verdict"] == "not_shown"


@pytest.mark.parametrize("item, low, name, about, want", [
    ("HC-SR501", False, "pigeon_here", "pigeon comes onto the balcony", "ok"), ("HC-SR501", True, "pigeon_here", "pigeon comes onto the balcony", "wrong"),
    ("E18-D80NK", True, "cat_near", "cat is near", "ok"), ("E18-D80NK", False, "cat_near", "cat is near", "wrong"),
    ("Optomax level switch", False, "bowl_empty", "the bowl is empty", "ok"), ("Optomax level switch", True, "bowl_empty", "the bowl is empty", "not_shown"),
    ("SW-420", False, "shaken", "it is shaken", "not_shown"), ("LJ12A3-4-Z/BX", True, "tray_in", "the metal tray is in", "ok")])
def test_which_level_means_yes(item, low, name, about, want):
    got = ask(item, {"pin": 3, "active_low": low}, name=name, about=about, pull_up=True)
    assert got["verdict"] == want, got


def test_a_wire_nothing_holds_is_seen_and_every_way_of_holding_it_is_taken():
    button, low = "12 mm push button", {"pin": 3, "active_low": True, "how": "closes to GND"}
    assert "nothing holds it" in ask(button, low, pull_up=False)["says"]
    assert ask(button, low, pull_up=True)["verdict"] == ask(button, low, pull_up=False, resistor=True)["verdict"] == ask(button, low, pull_up=None)["verdict"] == "ok"
    kit = {"part_number": "R", "item": "Resistor kit 1/4 W"}
    assert ask(button, {**low, "how": "feeds 5 V to D5; pressed it opens and R6 pulls D5 to GND"}, pull_up=False, more=[kit])["verdict"] == "ok"
    assert ask("FC-51 obstacle module", {"pin": 3, "active_low": True}, pull_up=False)["verdict"] == "ok"  # it has its own resistor
    assert ask("E18-D80NK", {"pin": 3, "active_low": True}, pull_up=False)["verdict"] == "wrong"
    assert "active_low is missing" in ask(button, {"pin": 3, "how": "closes to GND"}, pull_up=True)["says"]
    assert ask(button, {"pin": 3, "how": "the contact closes to 5 V"}, pull_up=True)["verdict"] == "wrong"


def test_voltages():
    assert "at the most" in ask("GY-471", {"pin": "A0", "points": [[0, 0], [3, 4.5]]})["says"]
    assert "other way" in ask("GP2Y0A21YK", {"pin": "A0", "points": [[10, 0.4], [80, 2.4]]})["says"]
    assert ask("GP2Y0A21YK", {"pin": "A0", "points": [[10, 2.4], [80, 0.4]]})["verdict"] == "ok"
    assert "takes 3.3 V" in ask("TTP223, E18", {"pin": 3}, "Optomax liquid level", full_v=3.3)["says"]


def test_a_relay_board_that_wants_low():
    board = {"part_number": "K1", "item": "4-channel relay module 5 V, low-level trigger"}
    mj = lambda **row: {"function": {"behaviour": {"signals": {"pump": {"pin": 5, "part_number": "K1", "how": "relay", **row}}}}}  # noqa: E731
    spec = {"signals": {"pump": {"kind": "output"}}}
    assert "on whenever it should be off" in sm.check(spec, mj(), [board])["failures"][0].replace("\n", " ")
    assert sm.check(spec, mj(active_low=True), [board])["failures"] == []
    assert sm.check(spec, mj(), [{**board, "item": "relay module 5V 高低電平觸發"}])["failures"] == []
    lamp = {"part_number": "K1", "item": "Panel LED 5 V", "shop_name": "XD8-1 8MM 紅色 12V發光二極體"}
    assert "another voltage" in sm.check(spec, mj(), [lamp])["failures"][0]


def _in_model(tmp_path, float_box, reach="FLOAT"):
    (tmp_path / "design/cad").mkdir(parents=True, exist_ok=True)
    rows = [{"name": "water_bowl", "bom": None, "part": "tank", "box_mm": [-110, -100, 6, 110, 100, 116]}, {"name": "level", "bom": reach, "box_mm": float_box}]
    (tmp_path / "design/cad/assembly.parts.json").write_text(json.dumps({"parts": rows}))
    line = {"part_number": "FLOAT", "item": "Vertical float switch"}
    mj = {"function": {"behaviour": {"signals": {"empty": {"pin": 2, "active_low": True, "part_number": "FLOAT", "how": "closes to GND"}}}}}
    return sm.check({"signals": {"empty": {"kind": "event", "what": "water bowl is nearly empty"}}}, mj, [line], tmp_path / "design")


def test_a_float_switch_has_to_reach_the_water(tmp_path):
    assert "55 mm above the rim" in _in_model(tmp_path, [60, -30, 171, 75, -10, 240])["failures"][0]
    assert "beside water_bowl" in _in_model(tmp_path, [160, -30, 20, 175, -10, 90])["failures"][0]
    good = _in_model(tmp_path, [60, -30, 20, 75, -10, 120])
    assert good["failures"] == [] and any("depends on how it is mounted" in n["why"] for n in good["not_shown"])
    lost = _in_model(tmp_path, [60, -30, 20, 75, -10, 120], reach="OTHER")
    assert lost["failures"] == [] and any("does not show where it is" in n["why"] for n in lost["not_shown"])


def test_every_entry_names_its_source_and_only_known_kinds():
    for p in sm.library():
        assert p["source"]["url"].startswith("https://") and len(p["source"]["quote"]) > 15, p["id"]
        assert all(g["kind"] in sm.SAYS for g in p["gives"]), p["id"]
    assert len({p["id"] for p in sm.library()}) == len(sm.library()) >= 25


def test_a_designer_can_ask_first():
    got = tb.call("hs_part_signal", {"query": "HC-SR04"})
    assert got["found"] and got["hs_can_simulate"] is False and got["gives"][0]["kind"] == "echo"
    fits = tb.call("hs_part_signal", {"senses": "distance", "reads": "analog"})["parts"]
    assert [p["id"] for p in fits] == ["gp2y0a21"]
    assert tb.call("hs_part_signal", {"query": "mystery board"})["found"] is False


@needs_sim
def test_the_suite_fails_a_sensor_that_answers_in_another_way(tmp_path):
    """The firmware is right for a level, and HS moves the pin, so every rule passes; the part in the list is an ultrasonic module."""
    (tmp_path / "design/fw/fw").mkdir(parents=True)
    spec = bc.make_spec({"cat": {"kind": "event", "what": "the cat is near"}, "pump": {"kind": "output"}}, [{"type": "when", "quote": "x", "when": {"all": [{"signal": "cat", "op": "on"}]}, "then": {"all": [{"signal": "pump", "op": "on"}]}}])

    def run(item, mode):
        (tmp_path / "design/fw/fw/fw.ino").write_text(f"void setup() {{ pinMode(3, {mode}); pinMode(5, OUTPUT); }}\nvoid loop() {{ digitalWrite(5, digitalRead(3) == LOW); }}\n")
        bom = [{"part_number": "S1", "item": item}, {"part_number": "K1", "item": "MOSFET module"}]
        mj = {"controller": {"catalog_id": "arduino_uno", "fqbn": "arduino:avr:uno", "sketch": "fw/fw/fw.ino"},
              "function": {"behaviour": {"signals": {"cat": {"pin": 3, "active_low": True, "part_number": "S1", "how": "pulls the pin low"}, "pump": {"pin": 5, "part_number": "K1", "how": "gate of the module"}}}}}
        return bc.check(spec, tmp_path / "design", mj, bom)
    fails, report = run("HC-SR04 ultrasonic", "INPUT_PULLUP")
    assert [r["result"] for r in report["rules"]] == ["passed"] and len(fails) == 1 and "one pulse" in fails[0]
    fails, _ = run("E18-D80NK infrared switch", "INPUT")
    assert len(fails) == 1 and "nothing holds it" in fails[0]
    fails, report = run("E18-D80NK infrared switch", "INPUT_PULLUP")
    assert fails == [] and [r["verdict"] for r in report["signals"]] == ["ok"]
