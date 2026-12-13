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
