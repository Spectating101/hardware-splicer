"""A caller with only JSON (an agent on the toolbelt) can run its sketch against a library plant and read what happened."""
from __future__ import annotations

import pytest

from hardware_splicer import engineering_toolbelt as tb
from hardware_splicer import firmware_compile, firmware_sim, plant_models

SKETCH = r"""
const int PIN_HEATER = 3, PIN_ALARM = 4, PIN_LOW = 5, PIN_TEMP = A0;
bool locked = false;
void setup() {
  pinMode(PIN_HEATER, OUTPUT); pinMode(PIN_ALARM, OUTPUT); pinMode(PIN_LOW, INPUT);
  digitalWrite(PIN_HEATER, LOW); digitalWrite(PIN_ALARM, LOW);
}
void loop() {
  int raw = analogRead(PIN_TEMP);                     // 0..100 C on 1.0..4.0 V; under 0.5 V is a broken wire
  if (raw < 102 || digitalRead(PIN_LOW) == HIGH) locked = true;
  digitalWrite(PIN_ALARM, locked ? HIGH : LOW);
  digitalWrite(PIN_HEATER, (!locked && raw < 500) ? HIGH : LOW);   // about 48 C
  delay(20);
}
"""
LIBRARY = {"kind": "heated_tank",
           "thermal": {"heat_capacity_j_per_k": 2000.0, "ambient_c": 25.0, "ua_w_per_k": 1.0, "heater_watts": 1000.0,
                       "temp_c": 42.0, "probe_tau_s": 0.1, "time_scale": 20.0},
           "tank": {"capacity_l": 10.0, "level_pct": 75.0, "fill_lpm": 0.0, "drain_lpm": 0.0},
           "dry_below_pct": 10.0,
           "probe": {"analog": "temp", "volts_at_0c": 1.0, "volts_at_100c": 4.0},
           "level_switches": [{"digital": "low", "trip_pct": 25.0, "active_when_below": True}]}


def _run(tmp_path, faults=(), seconds=1.5):
    sketch = tmp_path / "thermostat" / "thermostat.ino"
    sketch.parent.mkdir(exist_ok=True)
    sketch.write_text(SKETCH, encoding="utf-8")
    return tb.call("hs_firmware_sim", {
        "sketch": str(sketch), "fqbn": "arduino:avr:uno", "seconds": seconds, "pins": {"alarm": "D4"},
        "plant": {"dt_s": 0.05, "outputs": {"heater": "D3"}, "analog": {"temp": "A0"}, "digital": {"low": "D5"},
                  "library": {**LIBRARY, "faults": list(faults)}}})


needs_tools = pytest.mark.skipif(firmware_sim.harness_path() is None or firmware_compile.cli_path() is None,
                                 reason="needs arduino-cli and the simavr step harness")


@needs_tools
def test_the_tool_reports_what_the_sketch_did_to_the_process(tmp_path) -> None:
    res = _run(tmp_path)
    assert res["ok"], res
    plant = res["result"]["plant"]
    assert plant["kind"] == "heated_tank" and plant["steps"] >= 25
    assert plant["temp_c"]["min"] == pytest.approx(42.0, abs=0.2) and 46.0 < plant["temp_c"]["end"] < 51.0
    assert plant["heater"]["energy_wh"] > 0 and plant["heater_on_dry_s"] == 0 and not plant["overflowed"]
    assert res["result"]["pins"]["alarm"]["final"] == 0
    assert "lumped model" in plant["claim_boundary"] and "the process went from 42 to" in res["summary"]


@needs_tools
@pytest.mark.parametrize("fault", [{"kind": "probe_open", "from_s": 0.5},
                                   {"kind": "leak", "from_s": 0.2, "lpm": 600.0}])
def test_a_timed_fault_reaches_the_sketch_and_the_summary_shows_its_answer(tmp_path, fault) -> None:
    healthy, faulted = _run(tmp_path)["result"], _run(tmp_path, [fault])["result"]
    assert faulted["pins"]["alarm"]["final"] == 1, "the sketch latched its alarm"
    assert faulted["plant"]["heater"]["energy_wh"] < healthy["plant"]["heater"]["energy_wh"]
    assert faulted["plant"]["temp_c"]["end"] < healthy["plant"]["temp_c"]["end"]
    if fault["kind"] == "leak":
        assert faulted["plant"]["level_pct"]["end"] < 25.0 < healthy["plant"]["level_pct"]["end"]


@needs_tools
def test_a_heater_that_fails_open_is_seen_in_the_process_not_in_the_sketch(tmp_path) -> None:
    faulted = _run(tmp_path, [{"kind": "heater_failed_open", "from_s": 0.0}])["result"]
    assert faulted["plant"]["heater"]["energy_wh"] == 0 and faulted["plant"]["temp_c"]["end"] < 42.0
    assert faulted["pins"]["alarm"]["final"] == 0, "this sketch has no dead-heater check, and the run shows it"


@pytest.mark.parametrize("library,why", [
    ({"kind": "boiler"}, "kind must be 'heated_tank'"),
    ({**LIBRARY, "thermal": {"heat_capacity_j_per_k": float("nan")}}, "must be finite"),
    ({**LIBRARY, "thermal": {**LIBRARY["thermal"], "mass_kg": 3}}, "unknown field(s) thermal.mass_kg"),
    ({**LIBRARY, "faults": [{"kind": "gremlins", "from_s": 1}]}, "faults[0].kind must be one of"),
    ({**LIBRARY, "tank": None, "level_switches": [], "faults": [{"kind": "leak", "lpm": 1}]}, "needs a tank"),
    ({**LIBRARY, "faults": [{"kind": "leak", "from_s": 1}]}, "faults[0].lpm"),
    ({**LIBRARY, "tank": {**LIBRARY["tank"], "drain_mode": "siphon"}}, "drain_mode"),
])
def test_a_plant_description_hs_cannot_build_is_refused_with_the_field(library, why) -> None:
    with pytest.raises(ValueError) as err:
        plant_models.from_spec(library)
    assert why in str(err.value)


def test_a_refused_description_stops_the_tool_before_anything_is_compiled(tmp_path) -> None:
    res = tb.call("hs_firmware_sim", {"sketch": str(tmp_path / "none.ino"), "fqbn": "arduino:avr:uno", "pins": {},
                                      "plant": {"outputs": {"heater": "D3"}, "analog": {"temp": "A0"},
                                                "library": {"kind": "heated_tank", "thermal": {"watts": 5}}}})
    assert not res["ok"] and "plant.library" in res["problems"][0] and "thermal.watts" in res["problems"][0]
