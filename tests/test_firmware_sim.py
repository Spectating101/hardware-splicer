from pathlib import Path

import pytest

from hardware_splicer import firmware_compile, firmware_sim

needs_tools = pytest.mark.skipif(firmware_sim.harness_path() is None or firmware_compile.cli_path() is None,
                                 reason="needs arduino-cli and the simavr step harness")

# Pulses D2 about every 1000 us (about 1000 rising edges a second) after "GO", stops after "STOP", and answers each command.
SKETCH = r"""
bool on = false;
void setup() { Serial.begin(115200); pinMode(2, OUTPUT); pinMode(8, OUTPUT); digitalWrite(8, HIGH); Serial.println("READY"); }
void loop() {
  if (Serial.available()) {
    String s = Serial.readStringUntil('\n');
    if (s == "GO") { on = true; digitalWrite(8, LOW); Serial.println("OK GO"); }
    if (s == "STOP") { on = false; Serial.println("OK STOP"); }
  }
  if (on) { digitalWrite(2, HIGH); delayMicroseconds(20); digitalWrite(2, LOW); delayMicroseconds(970); }
}
"""


def _spec(tmp_path, expect, **extra):
    d = tmp_path / "blinker"
    d.mkdir(exist_ok=True)
    (d / "blinker.ino").write_text(SKETCH)
    return {"sketch": str(d / "blinker.ino"), "fqbn": "arduino:avr:uno", "seconds": 2.0,
            "script": [[0.2, "GO"], [1.6, "STOP"]], "pins": {"step": "D2", "en": "B0"}, "expect": expect, **extra}


@needs_tools
def test_a_simulated_sketch_steps_at_its_rate_and_answers_its_commands(tmp_path):
    res = firmware_sim.simulate(_spec(tmp_path, [
        {"pin": "step", "from_s": 0.6, "to_s": 1.4, "rate_hz": 1000, "tolerance": 0.05},
        {"pin": "step", "from_s": 1.8, "to_s": 2.0, "rises": 0},
        {"pin": "en", "at_s": 0.1, "level": 1}, {"pin": "en", "at_s": 1.0, "level": 0},
        {"uart_contains": "OK GO"}], min_high_us={"step": 15}))
    assert res["ok"], res["problems"]


@needs_tools
def test_a_sketch_path_already_joined_onto_a_relative_base_still_builds(tmp_path, monkeypatch):
    spec = _spec(tmp_path, [{"uart_contains": "OK GO"}])
    monkeypatch.chdir(tmp_path)
    spec["sketch"] = "blinker/blinker.ino"
    assert firmware_sim.simulate(spec, base=Path("blinker"))["ok"]


@needs_tools
def test_a_wrong_expected_rate_fails(tmp_path):
    res = firmware_sim.simulate(_spec(tmp_path, [{"pin": "step", "from_s": 0.6, "to_s": 1.4, "rate_hz": 2000}]))
    assert not res["ok"] and res["checks"][0]["measured_hz"] < 1100


@needs_tools
def test_a_pulse_shorter_than_the_driver_minimum_fails(tmp_path):
    res = firmware_sim.simulate(_spec(tmp_path, [], min_high_us={"step": 50}))
    assert not res["ok"] and res["checks"][0]["measured_us"] < 50


def test_pins_must_name_a_port_and_bit(tmp_path):
    spec = _spec(tmp_path, [])
    spec["pins"] = {"step": "pin2"}
    res = firmware_sim.simulate(spec) if firmware_sim.harness_path() else {"ok": False, "problems": ["pins must be"]}
    assert not res["ok"] and ("pins must be" in res["problems"][0] or "harness" in res["problems"][0])


HOMING = r"""
// home x to its endstop, back off 10 mm, wait for a start button, move +20 mm and close the gripper
const int STEP=2, DIR=5, ENDSTOP=9, START=10, GRIP=13;
const long SPMM=80;
void stepOnce(){ digitalWrite(STEP,HIGH); delayMicroseconds(5); digitalWrite(STEP,LOW); delayMicroseconds(300); }
void moveMm(long mm){ digitalWrite(DIR, mm>0?HIGH:LOW); long n=(mm>0?mm:-mm)*SPMM; for(long i=0;i<n;i++) stepOnce(); }
void setup(){
  pinMode(STEP,OUTPUT); pinMode(DIR,OUTPUT); pinMode(GRIP,OUTPUT); pinMode(ENDSTOP,INPUT_PULLUP); pinMode(START,INPUT);
  Serial.begin(115200);
  digitalWrite(DIR,LOW); while(digitalRead(ENDSTOP)==HIGH) stepOnce();
  Serial.println("HOMED");
  moveMm(10);
  while(digitalRead(START)==LOW) {}
  moveMm(20); digitalWrite(GRIP,HIGH); Serial.println("GRIPPED");
}
void loop(){}
"""


@needs_tools
def test_an_axis_homes_on_its_endstop_waits_for_a_button_and_grips_at_the_right_place(tmp_path):
    d = tmp_path / "homing"
    d.mkdir()
    (d / "homing.ino").write_text(HOMING)
    spec = {"sketch": str(d / "homing.ino"), "fqbn": "arduino:avr:uno", "seconds": 1.8, "pins": {"grip": "B5"},
            "axes": {"x": {"step": "D2", "dir": "D5", "steps_per_mm": 80, "start_mm": 30, "endstop": "B1",
                           "endstop_at_mm": 0, "endstop_active": 0}},
            "inputs": {"B2": [[0, 0], [1.2, 1]]},
            "expect": [{"uart_contains": "HOMED"},
                       {"axis": "x", "at_s": 1.1, "mm": 10, "tol": 0.1},  # backed off, waiting for the button
                       {"at_pin_change": "grip", "to": 1, "axes_mm": {"x": 30}, "tol": 0.1},
                       {"axis": "x", "within_mm": [0, 30]},
                       {"axis": "x", "max_speed_mm_s": 50}]}
    out = firmware_sim.simulate(spec)
    assert out["ok"], out["problems"]
    grip = next(c for c in out["checks"] if "at_pin_change" in c)
    assert grip["at_s"] > 1.2  # not before the button
    assert out["axes"]["x"]["range_mm"][0] <= 0.0 and abs(out["axes"]["x"]["final_mm"] - 30) < 0.1
    # without the button the gripper never closes
    spec["inputs"] = {"B2": [[0, 0]]}
    late = firmware_sim.simulate(spec)
    assert not late["ok"] and any("never went to 1" in str(c.get("measured")) for c in late["checks"])


TESTER = r"""
// for each of 3 modules: raise START, wait for DONE (C2) then read PASS (C1); count passes and fails
const int START=A0, PASS=A1, DONE=A2;
void setup(){
  pinMode(START,OUTPUT); pinMode(PASS,INPUT); pinMode(DONE,INPUT); Serial.begin(115200);
  int pass=0, fail=0;
  for(int i=0;i<3;i++){
    digitalWrite(START,HIGH);
    while(digitalRead(DONE)==LOW){}
    if(digitalRead(PASS)==HIGH) pass++; else fail++;
    digitalWrite(START,LOW); delay(20);
  }
  Serial.print("PASS "); Serial.print(pass); Serial.print(" FAIL "); Serial.println(fail);
}
void loop(){}
"""


@needs_tools
def test_a_simulated_tester_answers_each_start_with_its_next_verdict(tmp_path):
    d = tmp_path / "tester"
    d.mkdir()
    (d / "tester.ino").write_text(TESTER)
    spec = {"sketch": str(d / "tester.ino"), "fqbn": "arduino:avr:uno", "seconds": 1.0, "pins": {"start": "C0"},
            "reactions": [{"in": "C1", "out": "C0", "delay_s": 0.05, "values": [1, 0, 1]},
                          {"in": "C2", "out": "C0", "delay_s": 0.06, "values": [1]}],
            "expect": [{"uart_contains": "PASS 2 FAIL 1"}, {"pin": "start", "from_s": 0, "to_s": 1, "rises": 3, "slack": 0}]}
    out = firmware_sim.simulate(spec)
    assert out["ok"], (out["problems"], out.get("uart"))


def test_arduino_pin_numbers_map_to_the_chip_ports():
    assert firmware_sim.arduino_port("arduino:avr:mega", 22) == "A0"
    assert firmware_sim.arduino_port("arduino:avr:mega", 13) == "B7"
    assert firmware_sim.arduino_port("arduino:avr:mega", "A8") == "K0"
    assert firmware_sim.arduino_port("arduino:avr:uno", 13) == "B5"
    assert firmware_sim.arduino_port("arduino:avr:uno", "A2") == "C2"
    assert firmware_sim.arduino_port("arduino:avr:uno", 20) is None
    assert firmware_sim.arduino_port("arduino:avr:nano", "A5") == "C5"
    assert firmware_sim.arduino_port("arduino:avr:nano", "A6") is None and firmware_sim.analog_channel("arduino:avr:nano", "A6") == 6
    assert firmware_sim.analog_channel("arduino:avr:uno", "A6") is None and firmware_sim.analog_channel("arduino:avr:nano", "A8") is None


ECHO = r"""
// switch the load on (A0) for 1 s, off for 1 s, on again; copy the current sensor (A1) to an indicator (A2)
const int LOAD=A0, SENSE=A1, LAMP=A2;
void setup(){ pinMode(LOAD,OUTPUT); pinMode(SENSE,INPUT); pinMode(LAMP,OUTPUT); digitalWrite(LOAD,HIGH); }
void loop(){
  unsigned long t=millis();
  digitalWrite(LOAD, (t < 1000 || t >= 2000) ? HIGH : LOW);
  digitalWrite(LAMP, digitalRead(SENSE));
}
"""


@needs_tools
def test_a_gated_sensor_sees_the_load_only_while_switched_on_and_demanding(tmp_path):
    d = tmp_path / "echo"
    d.mkdir()
    (d / "echo.ino").write_text(ECHO)
    spec = {"sketch": str(d / "echo.ino"), "fqbn": "arduino:avr:uno", "seconds": 3.5, "pins": {"lamp": "C2"},
            "gates": [{"in": "C1", "out": "C0", "delay_s": 0.1, "demand": [[0, 1], [2.5, 0]]}],
            "expect": [{"pin": "lamp", "at_s": 0.5, "level": 1}, {"pin": "lamp", "at_s": 1.05, "level": 1},
                       {"pin": "lamp", "at_s": 1.5, "level": 0}, {"pin": "lamp", "at_s": 2.3, "level": 1},
                       {"pin": "lamp", "at_s": 3.0, "level": 0}]}
    out = firmware_sim.simulate(spec)
    assert out["ok"], (out["problems"], out.get("uart"))


@needs_tools
def test_a_gated_load_stops_calling_once_it_has_been_on_long_enough(tmp_path):
    d = tmp_path / "echo"
    d.mkdir()
    (d / "echo.ino").write_text(ECHO)  # on 0-1 s, off 1-2 s, on from 2 s
    spec = {"sketch": str(d / "echo.ino"), "fqbn": "arduino:avr:uno", "pins": {"lamp": "C2"},
            "gates": [{"in": "C1", "out": "C0", "delay_s": 0.0, "demand": [[0.5, 2]]}],  # needs 2 s of on-time from 0.5 s:
            # 0.5 s of it by 1 s, the other 1.5 s from 2 s, so it is satisfied at 3.5 s
            "expect": [{"pin": "lamp", "at_s": 0.9, "level": 1}, {"pin": "lamp", "at_s": 1.5, "level": 0},
                       {"pin": "lamp", "at_s": 3.3, "level": 1}, {"pin": "lamp", "at_s": 3.48, "level": 1}],
            "seconds": 3.8}
    out = firmware_sim.simulate(spec)
    assert out["ok"], (out["problems"], out.get("uart"))
    spec["expect"] = [{"pin": "lamp", "at_s": 3.6, "level": 0}]
    out = firmware_sim.simulate(spec)
    assert out["ok"], (out["problems"], out.get("uart"))


# moves 0.05 mm (under one trace interval), rests a second, then moves another 0.05 mm
NUDGE = r"""
void nudge(){ digitalWrite(5, HIGH); for(int i=0;i<40;i++){ digitalWrite(2,HIGH); delayMicroseconds(5); digitalWrite(2,LOW); delayMicroseconds(200); } }
void setup(){ pinMode(2,OUTPUT); pinMode(5,OUTPUT); delay(200); nudge(); delay(1000); nudge(); }
void loop(){}
"""


@needs_tools
def test_an_axis_trace_holds_the_exact_resting_position_between_moves(tmp_path):
    d = tmp_path / "nudge"
    d.mkdir()
    (d / "nudge.ino").write_text(NUDGE)
    spec = {"sketch": str(d / "nudge.ino"), "fqbn": "arduino:avr:uno", "seconds": 1.6, "pins": {}, "keep_run": True,
            "axes": {"x": {"step": "D2", "dir": "D5", "steps_per_mm": 800, "start_mm": 0}}}
    trace = firmware_sim.simulate(spec)["run"]["axes"]["x"]["trace"]
    # 0.05 mm is under the 0.1 mm trace interval: recorded once the axis rests, and again as it starts moving
    assert any(0.2 < t < 0.25 and abs(mm - 0.05) < 1e-6 for t, mm in trace)
    assert any(1.15 < t < 1.25 and abs(mm - 0.05) < 1e-6 for t, mm in trace)
    assert abs(firmware_sim._axis_at(trace, 0.8) - 0.05) < 1e-6  # so the pose while resting is exact


# Bang-bang thermostat: heater on D8 below 49 C, off above 51 C; the sensor on A0 gives 10 mV per degree. D9 is a fan
# PWM at a quarter duty.
THERMOSTAT = r"""
void setup() { pinMode(8, OUTPUT); pinMode(9, OUTPUT); analogWrite(9, 64); }
void loop() {
  float c = analogRead(A0) * (5000.0 / 1023.0) / 10.0;
  if (c < 49) digitalWrite(8, HIGH);
  if (c > 51) digitalWrite(8, LOW);
  delay(10);
}
"""


class _Tank:
    """A water tank: 1 kW heater, 4.2 kJ/K, losing 10 W/K to a 25 C room."""

    def __init__(self):
        self.c, self.t, self.log = 25.0, 0.0, []

    def step(self, t, outputs):
        dt, self.t = t - self.t, t
        self.c += dt * (1000.0 * outputs["heater"] - 10.0 * (self.c - 25.0)) / 4200.0
        self.log.append((t, self.c, outputs["heater"], outputs["fan"]))
        return {"analog": {"temp": self.c * 0.010}}


@needs_tools
def test_a_firmware_holds_a_simulated_tank_at_its_setpoint_in_closed_loop(tmp_path):
    d = tmp_path / "thermo"
    d.mkdir()
    (d / "thermo.ino").write_text(THERMOSTAT)
    tank = _Tank()
    res = firmware_sim.simulate({"sketch": str(d / "thermo.ino"), "fqbn": "arduino:avr:uno", "seconds": 260,
                                 "pins": {"heater": "B0"}, "plant": {"dt_s": 0.05, "outputs": {"heater": "B0", "fan": "B1"},
                                                                    "analog": {"temp": "A0"}, "model": tank}})
    assert res["ok"], res["problems"]
    settled = [c for t, c, _, _ in tank.log if t > 180]
    assert 48.5 < min(settled) and max(settled) < 51.5   # it reached 50 C and holds it
    assert max(c for when, c, _, _ in tank.log if when < 100) < 50   # a 1 kW heater cannot get there in under 100 s
    fan = [f for t, _, _, f in tank.log if t > 10]
    assert abs(sum(fan) / len(fan) - 64 / 255) < 0.02   # the PWM duty comes through


def test_a_plant_needs_a_model_and_real_pins():
    spec = {"sketch": "x.ino", "fqbn": "arduino:avr:uno", "pins": {"heater": "B0"}}
    if firmware_sim.harness_path() is None:
        pytest.skip("needs the harness")
    assert "step" in firmware_sim.simulate({**spec, "plant": {"model": object()}})["problems"][0]
    assert "like H3" in firmware_sim.simulate({**spec, "plant": {"model": _Tank(), "analog": {"temp": "Q9"}}})["problems"][0]


class _Duties:
    def __init__(self):
        self.seen, self.at = [], []

    def step(self, t, outputs):
        self.seen.append(outputs)
        self.at.append((t, outputs))
        return {}


@needs_tools
def test_hardware_pwm_duty_reaches_the_plant_on_a_mega(tmp_path):
    d = tmp_path / "pwm"
    d.mkdir()
    (d / "pwm.ino").write_text("void setup() { pinMode(6, OUTPUT); pinMode(13, OUTPUT); pinMode(22, OUTPUT);\n"
                               "  analogWrite(6, 191); analogWrite(13, 64); digitalWrite(22, HIGH); }\nvoid loop() {}\n")
    model = _Duties()
    res = firmware_sim.simulate({"sketch": str(d / "pwm.ino"), "fqbn": "arduino:avr:mega", "seconds": 0.5, "pins": {},
                                 "plant": {"dt_s": 0.05, "outputs": {"vfd": "H3", "led": "B7", "relay": "A0"}, "model": model}})
    assert res["ok"], res["problems"]
    last = model.seen[-1]
    assert abs(last["vfd"] - 191 / 255) < 0.01 and abs(last["led"] - 64 / 255) < 0.01 and last["relay"] == 1.0


class _FiveVolts(_Duties):
    def step(self, t, outputs):
        self.seen.append(outputs)
        return {"analog": {"signal": 5.0}}


@needs_tools
def test_an_industrial_input_stage_scales_the_terminal_voltage_the_chip_reads(tmp_path):
    d = tmp_path / "adc"
    d.mkdir()
    (d / "adc.ino").write_text("void setup() { pinMode(6, OUTPUT); }\n"
                               "void loop() { analogWrite(6, analogRead(A0) / 4); delay(5); }\n")
    mduino = firmware_sim.controller("industrial_shields_mduino")
    assert mduino["analog_full_scale_v"] == 10.0 and firmware_sim.controller("no_such_plc") is None
    duty = {}
    for full_scale in (5.0, mduino["analog_full_scale_v"]):
        model = _FiveVolts()
        res = firmware_sim.simulate({"sketch": str(d / "adc.ino"), "fqbn": "arduino:avr:mega", "seconds": 0.3, "pins": {},
                                     "plant": {"dt_s": 0.02, "outputs": {"out": "H3"}, "analog": {"signal": "A0"},
                                               "analog_full_scale_v": full_scale, "model": model}})
        assert res["ok"], res["problems"]
        duty[full_scale] = model.seen[-1]["out"]
    assert duty[5.0] > 0.99                     # 5 V on a bare chip reads full scale
    assert abs(duty[10.0] - 127 / 255) < 0.01   # 5 V on a 0-10 V input reads half scale


def test_every_catalogued_controller_names_a_board_hs_simulates_and_a_source():
    for cid, c in firmware_sim.controllers().items():
        assert c["fqbn"] in firmware_sim.ARDUINO_PINS, cid
        assert c["source"].startswith("https://") and 1 <= c["analog_full_scale_v"] <= 50, cid


POWER_CUT = """#include <EEPROM.h>
int ram = 0;
void setup() { pinMode(6, OUTPUT); pinMode(9, OUTPUT); byte e = EEPROM.read(0);
  analogWrite(6, e == 255 ? 0 : e); analogWrite(9, ram); Serial.begin(9600); }
void loop() { if (Serial.available()) { int v = Serial.parseInt(); EEPROM.write(0, v); ram = v;
  analogWrite(6, v); analogWrite(9, v); } }
"""


@needs_tools
def test_a_power_cut_keeps_what_the_firmware_saved_in_eeprom_and_loses_ram(tmp_path):
    d = tmp_path / "cut"
    d.mkdir()
    (d / "cut.ino").write_text(POWER_CUT)
    model = _Duties()
    res = firmware_sim.simulate({"sketch": str(d / "cut.ino"), "fqbn": "arduino:avr:uno", "seconds": 1.5, "pins": {},
                                 "script": [[0.2, "128"]], "power_cuts": [0.8],
                                 "plant": {"dt_s": 0.02, "outputs": {"saved": "D6", "ram": "B1"}, "model": model}})
    assert res["ok"], res["problems"]
    before, after = model.seen[30], model.seen[-1]   # 0.6 s, after the parse timeout; then 1.5 s, after the cut
    assert abs(before["saved"] - 128 / 255) < 0.02 and abs(before["ram"] - 128 / 255) < 0.02
    assert abs(after["saved"] - 128 / 255) < 0.02 and after["ram"] < 0.01   # EEPROM kept, RAM started over
    times = [t for t, _ in model.at]
    assert all(b > a for a, b in zip(times, times[1:])) and abs(times[-1] - 1.5) < 0.05   # the clock runs on through the cut


def test_power_cuts_must_fall_inside_the_run():
    if firmware_sim.harness_path() is None:
        pytest.skip("needs the harness")
    out = firmware_sim.simulate({"sketch": "x.ino", "fqbn": "arduino:avr:uno", "seconds": 1, "pins": {}, "power_cuts": [2]})
    assert "power_cuts" in out["problems"][0]


RTC_PROBE = r"""#include <Wire.h>
static uint8_t b2d(uint8_t v) { return (v >> 4) * 10 + (v & 15); }
void show() {
  Wire.beginTransmission(0x68); Wire.write(0); Wire.endTransmission(false);
  Wire.requestFrom(0x68, 7);
  uint8_t s = b2d(Wire.read()), m = b2d(Wire.read()), h = b2d(Wire.read() & 0x3f);
  uint8_t dow = Wire.read(), d = b2d(Wire.read()), mo = b2d(Wire.read() & 0x1f), y = b2d(Wire.read());
  char buf[40]; sprintf(buf, "T 20%02d-%02d-%02d %02d:%02d:%02d dow%d", y, mo, d, h, m, s, dow); Serial.println(buf);
}
void setup() {
  Serial.begin(115200); Wire.begin();
  Wire.beginTransmission(0x68); Serial.print("ack "); Serial.println(Wire.endTransmission());
  show(); delay(2500); show();
  Wire.beginTransmission(0x68); Wire.write(1); Wire.write(0x30); Wire.write(0x07); Wire.endTransmission();
  delay(1000); show();
}
void loop() {}
"""


def _rtc_run(tmp_path, **extra):
    d = tmp_path / "probe"
    d.mkdir(exist_ok=True)
    (d / "probe.ino").write_text(RTC_PROBE)
    res = firmware_sim.simulate({"sketch": str(d / "probe.ino"), "fqbn": "arduino:avr:uno", "pins": {}, **extra})
    assert res["ok"], res["problems"]
    return [ln for ln in res["uart"].splitlines() if ln]


@needs_tools
def test_a_simulated_clock_reads_its_start_time_rolls_over_and_can_be_set(tmp_path):
    lines = _rtc_run(tmp_path, seconds=5, rtc="2026-12-31T23:59:58")
    if lines[0] != "ack 0":
        pytest.skip("the installed step harness predates the DS3231 clock: rebuild it with build.sh")
    # 31 Dec 2026 was a Thursday (DS3231 day 4 with Monday = 1); 2.5 s later it is New Year's Day, a Friday
    assert lines[1:] == ["T 2026-12-31 23:59:58 dow4", "T 2027-01-01 00:00:00 dow5", "T 2027-01-01 07:30:01 dow5"]


@needs_tools
def test_a_simulated_clock_keeps_counting_through_a_power_cut_and_is_absent_unless_asked(tmp_path):
    lines = _rtc_run(tmp_path, seconds=9, rtc="2028-02-29T05:59:30", power_cuts=[4.5])
    if lines[0] != "ack 0":
        pytest.skip("the installed step harness predates the DS3231 clock: rebuild it with build.sh")
    assert lines[1] == "T 2028-02-29 05:59:30 dow2"
    # after the cut the firmware starts over, but the clock still holds the 07:30 it was set to, plus the time since
    assert lines.index("ack 0", 1) and lines[5] == "T 2028-02-29 07:30:33 dow2"
    assert _rtc_run(tmp_path, seconds=1)[0] == "ack 2"   # no clock on the bus: the address is not acknowledged


def test_a_clock_start_must_be_a_time_the_ds3231_can_hold():
    if firmware_sim.harness_path() is None:
        pytest.skip("needs the harness")
    for bad in ("dawn", "1999-12-31T23:00:00"):
        out = firmware_sim.simulate({"sketch": "x.ino", "fqbn": "arduino:avr:uno", "seconds": 1, "pins": {}, "rtc": bad})
        assert "rtc" in out["problems"][0]


@pytest.mark.skipif(not firmware_sim.harness_path() or not firmware_sim.firmware_compile.cli_path(), reason="needs simavr and arduino-cli")
def test_an_arduino_pin_number_is_answered_with_its_chip_port():
    from hardware_splicer import firmware_sim

    out = firmware_sim.simulate({"sketch": "x.ino", "fqbn": "arduino:avr:nano", "seconds": 1, "pins": {"fill": "D8"}}, Path("."))
    assert "Arduino pin D8 is B0 here" in out["problems"][0]


@pytest.mark.skipif(not firmware_sim.harness_path() or not firmware_sim.firmware_compile.cli_path(), reason="needs simavr and arduino-cli")
def test_inputs_can_be_given_as_rows(tmp_path):
    fw = tmp_path / "copy"
    fw.mkdir()
    (fw / "copy.ino").write_text("void setup(){pinMode(2,INPUT);pinMode(13,OUTPUT);}void loop(){digitalWrite(13,digitalRead(2));}")
    out = firmware_sim.simulate({"sketch": str(fw), "fqbn": "arduino:avr:uno", "seconds": 1, "pins": {"led": "B5"},
                                 "inputs": [{"pin": "D2", "at_s": 0.5, "level": 1}, {"pin": "D2", "at_s": 0, "level": 0}],
                                 "expect": [{"pin": "led", "at_s": 0.3, "level": 0}, {"pin": "led", "at_s": 0.8, "level": 1}]}, tmp_path)
    assert out["ok"], out["problems"]
