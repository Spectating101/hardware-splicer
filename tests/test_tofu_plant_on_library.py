"""The tofu soak bath's plant runs on HS's plant library and behaves as the hand-written plant it replaced."""
from __future__ import annotations

import importlib.util
from pathlib import Path

import pytest

from hardware_splicer import plant_models

JOB = Path(__file__).resolve().parents[1] / "projects/make-it-work/heldout/tofu-soybean-soak-bath/function.py"
_spec = importlib.util.spec_from_file_location("tofu_soak_bath_function", JOB)
job = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(job)


class HandWrittenSoakBath:
    """The plant the tofu job's checks were written and accepted on (18 Dec 2026), kept as the reference."""

    def __init__(self, hw: dict, sc: dict, full_scale_v: float):
        self.hw, self.sc, self.full = hw, sc, full_scale_v
        self.t = 0.0
        self.temp = self.probe = float(sc["t0"])
        self.level = float(sc["level0"])
        self.cap = hw["cap_j_per_k"] / job.FAST
        self.h_prev, self.toggles, self.partial = False, 0, 0
        self.log: list[tuple] = []

    def _drain_lpm(self, t: float, cmd: float) -> float:
        if self.sc.get("drain_stall_at") is not None and t >= self.sc["drain_stall_at"]:
            return 0.0
        hw = self.hw
        if hw["drain_mode"] == "overflow":  # a standpipe: flow rises with head above its lip
            return min(hw["drain_lpm"], max(0.0, self.level - hw["overflow_pct"]) / 3.0 * hw["drain_lpm"])
        return hw["drain_lpm"] if cmd > job.ON else 0.0

    def step(self, t: float, outs: dict) -> dict:
        dt, self.t = max(0.0, t - self.t), t
        hw, sc = self.hw, self.sc
        h = min(1.0, max(0.0, outs.get("heater", 0.0)))
        fill_cmd = min(1.0, max(0.0, outs.get("fill_valve", 0.0)))
        alarm = min(1.0, max(0.0, outs.get("alarm", 0.0)))
        drain_cmd = min(1.0, max(0.0, outs.get("drain", 0.0)))
        on = h > job.ON
        if on != self.h_prev:
            self.toggles, self.h_prev = self.toggles + 1, on
        if job.ON < h < 0.95:
            self.partial += 1
        failed_open = sc.get("heater_open_at") is not None and t >= sc["heater_open_at"]
        heat_w = 0.0 if failed_open else hw["heater_w"] * h
        elec_w = heat_w   # an open element draws nothing; a dry one draws full power but warms little water
        supply = not (sc.get("supply_cut_at") is not None and t >= sc["supply_cut_at"])
        q_in = hw["fill_lpm"] if fill_cmd > job.ON and supply else 0.0
        q_out = self._drain_lpm(t, drain_cmd) + (0.0 if supply else job.LEAK_PCT_PER_MIN / 100.0 * hw["volume_l"])
        if self.level <= 0.0:
            q_out = 0.0
        self.level = max(0.0, min(100.0, self.level + (q_in - q_out) / 60.0 * dt / hw["volume_l"] * 100.0))
        inlet = job.INLET_COLD_C if sc.get("cold_at") is not None and t >= sc["cold_at"] else job.INLET_C
        rise = self.temp - job.AMBIENT_C
        loss = job.UA_W_PER_K * rise + job.EVAP_W_PER_K2 * max(0.0, rise) * rise
        makeup = q_in / 60.0 * job.WATER_J_PER_LK * (inlet - self.temp)
        if self.level < 10.0:  # an element out of the water heats almost nothing it should
            heat_w *= 0.2
        self.temp += (heat_w + makeup - loss) / self.cap * dt
        self.probe += (self.temp - self.probe) * min(1.0, dt / hw["tau_s"])
        reading = self.probe
        if sc.get("probe_zero_from") is not None and t >= sc["probe_zero_from"]:
            reading = 0.0
        g = sc.get("probe_glitch")
        if g and g[0] <= t < g[1]:
            reading = 0.0
        analog = {"temp": hw["v0"] + (hw["v100"] - hw["v0"]) * max(0.0, min(100.0, reading)) / 100.0}
        digital = {}
        for s in hw["sensors"]:
            if s["kind"] == "analog":
                analog[s["pin_key"]] = s["volts_empty"] + (s["volts_full"] - s["volts_empty"]) * self.level / 100.0
            elif s["kind"] == "low_switch":
                digital[s["pin_key"]] = int(self.level <= s["trip_pct"])
            else:
                digital[s["pin_key"]] = int(self.level >= s["trip_pct"])
        drain_draw = hw["drain_w"] if hw["drain_mode"] != "overflow" and drain_cmd > job.ON else 0.0
        wall = elec_w + (hw["fill_w"] if fill_cmd > job.ON else 0.0) + drain_draw + job.CONTROLLER_W
        self.log.append((t, self.temp, self.level, h, fill_cmd, alarm, wall, q_in))
        return {"analog": analog, "digital": digital}


HW = {"volume_l": 20.0, "cap_j_per_k": 20 * 4186.0 + 3 * 1500.0, "heater_w": 900.0, "tau_s": 2.0, "fill_lpm": 0.6,
      "fill_w": 10.0, "drain_lpm": 0.5, "drain_w": 25.0, "v0": 0.0, "v100": 4.0, "switching": "ssr",
      "sensors": [{"kind": "low_switch", "pin_key": "low", "trip_pct": 30.0},
                  {"kind": "high_switch", "pin_key": "high", "trip_pct": 88.0},
                  {"kind": "analog", "pin_key": "lvl", "volts_empty": 0.5, "volts_full": 4.5}]}
DRAINS = [("overflow", 80.0), ("drain_valve", None), ("pump", None)]
RUN_DRY = {"name": "run_dry", "seconds": 600.0, "t0": 47.0, "level0": 78.0, "supply_cut_at": 0.0}


def _both(hw: dict, sc: dict, commands):
    """Drive both plants with one command stream, chosen from the hand-written plant's own sensor signals."""
    old, new = HandWrittenSoakBath(hw, sc, 5.0), job.SoakBath(hw, sc, 5.0)
    outs: dict = {}
    for i in range(1, int(sc["seconds"] / job.DT) + 1):
        seen, also = old.step(i * job.DT, outs), new.step(i * job.DT, outs)
        assert seen["digital"] == also["digital"], f"{sc['name']} at {i * job.DT:.2f} s"
        # the library's probe lag is the exact exponential, the hand-written one its first-order step: under 1 mV apart
        assert seen["analog"] == pytest.approx(also["analog"], abs=1e-3)
        outs = commands(i, seen, outs)
    return old, new


def _thermostat(i: int, seen: dict, outs: dict) -> dict:
    temp = seen["analog"]["temp"] / 4.0 * 100.0
    duty = min(1.0, max(0.0, 0.3 + 0.4 * (48.0 - temp)))
    heater = 1.0 if (i % 40) < duty * 40 else 0.0
    if (i // 2000) % 3 == 2:
        heater *= 0.5  # stretches of partial duty, which the judge counts
    high = seen["digital"]["high"]
    fill = 1.0 if temp > 47.6 and not high else 0.0 if temp < 47.2 or high else outs.get("fill_valve", 0.0)
    return {"heater": heater, "fill_valve": fill, "drain": float((i // 1500) % 2), "alarm": float(seen["digital"]["low"])}


@pytest.mark.parametrize("mode,lip", DRAINS)
@pytest.mark.parametrize("scenario", job.SCENARIOS, ids=[sc["name"] for sc in job.SCENARIOS])
def test_every_scenario_gives_the_trace_the_hand_written_plant_gave(scenario, mode, lip) -> None:
    old, new = _both({**HW, "drain_mode": mode, "overflow_pct": lip}, scenario, _thermostat)
    assert len(old.log) == len(new.log) > 1000
    for column in range(8):  # time, temperature, level, heater, fill, alarm, wall draw, inflow
        assert [row[column] for row in new.log] == pytest.approx([row[column] for row in old.log], abs=1e-9)
    assert (new.toggles, new.partial) == (old.toggles, old.partial) and old.toggles > 10 and old.partial > 100


@pytest.mark.parametrize("mode,lip", DRAINS)
def test_a_tub_run_dry_with_the_heater_on_matches_too(mode, lip) -> None:
    def commands(i, seen, outs):
        return {"heater": 1.0 if i % 400 < 300 else 0.0, "fill_valve": 1.0, "drain": float(i > 2000)}

    old, new = _both({**HW, "drain_mode": mode, "overflow_pct": lip}, RUN_DRY, commands)
    assert sum(row[2] < 10.0 for row in old.log) > 1000 and old.log[-1][2] == 0.0, "the element spent time out of the water"
    for column in (1, 2, 6):
        assert [row[column] for row in new.log] == pytest.approx([row[column] for row in old.log], abs=1e-9)


def test_an_element_out_of_the_water_draws_full_power_and_heats_a_fifth() -> None:
    wet = plant_models.ThermalMass(heat_capacity_j_per_k=1000.0, ua_w_per_k=0.0, heater_watts=500.0, temp_c=20.0, ambient_c=20.0)
    dry = plant_models.ThermalMass(heat_capacity_j_per_k=1000.0, ua_w_per_k=0.0, heater_watts=500.0, temp_c=20.0, ambient_c=20.0)
    for _ in range(100):
        full = wet.step(0.1, 1.0)
        part = dry.step(0.1, 1.0, heat_transfer=0.2)
    assert full["electrical_w"] == part["electrical_w"] == 500.0
    assert wet.temp_c - 20.0 == pytest.approx(5.0) and dry.temp_c - 20.0 == pytest.approx(1.0)
    with pytest.raises(ValueError):
        dry.step(0.1, 1.0, heat_transfer=1.5)
