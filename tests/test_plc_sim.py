from __future__ import annotations

import pytest

from hardware_splicer import plc_sim

pytestmark = pytest.mark.skipif(plc_sim.matiec() is None, reason="matiec not installed (HARDWARE_SPLICER_MATIEC)")

PLC = "mitsubishi_fx5u_32mr_es"
CONFIG = """
CONFIGURATION cfg
  RESOURCE res ON PLC
    TASK tsk(INTERVAL := T#10ms, PRIORITY := 0);
    PROGRAM inst WITH tsk : main;
  END_RESOURCE
END_CONFIGURATION
"""
FILL = """
PROGRAM main
  VAR
    level AT %IW0 : INT;
    pump AT %QX0.0 : BOOL;
    setpoint AT %MW0 : INT;
    in_use AT %MW1 : INT;
  END_VAR
  VAR
    low_for : TON;
  END_VAR
  in_use := setpoint;
  low_for(IN := level < setpoint, PT := T#3s);
  IF low_for.Q THEN pump := TRUE; ELSIF level >= setpoint + 200 THEN pump := FALSE; END_IF;
END_PROGRAM
""" + CONFIG


class Tank:
    """A tank the pump fills at 1 V/s and a drain empties at 0.25 V/s; the level transmitter reads 0-10 V."""

    def __init__(self):
        self.v, self.t, self.log = 5.0, 0.0, []

    def step(self, t, outs):
        dt, self.t = t - self.t, t
        self.v = max(0.0, min(10.0, self.v + dt * ((1.0 if outs["pump"] > 0.5 else 0.0) - 0.25)))
        self.log.append((t, self.v, outs["pump"]))
        return {"analog": {"level": self.v}, "digital": {}}


def _spec(tmp_path, text, **kw):
    (tmp_path / "main.st").write_text(text)
    tank = Tank()
    spec = {"program": "main.st", "controller": PLC, "seconds": 40.0,
            "plant": {"dt_s": 0.05, "model": tank, "outputs": {"pump": "%QX0.0"}, "analog": {"level": "%IW0"}}}
    spec.update(kw)
    return spec, tank


def test_a_program_runs_against_the_plant_with_its_timers_in_simulated_time(tmp_path):
    spec, tank = _spec(tmp_path, FILL, hmi=[[0.0, "%MW0", 1600]])   # 4 V: below it for 3 s, the pump starts
    r = plc_sim.simulate(spec, tmp_path)
    assert r["ok"], r["problems"]
    start = next(t for t, v, p in tank.log if p > 0.5)
    first_low = next(t for t, v, p in tank.log if v < 4.0)
    assert 2.9 < start - first_low < 3.2                    # the TON counted simulated seconds
    assert max(v for t, v, p in tank.log if t > start) < 4.6    # stops at 1800 counts = 4.5 V
    assert r["memory"][0][1] == {"MW0": 1600.0, "MW1": 1600.0}


def test_a_power_cut_keeps_memory_words_and_drops_outputs(tmp_path):
    spec, tank = _spec(tmp_path, FILL, hmi=[[0.0, "%MW0", 1600]], power_cuts=[20.0])
    r = plc_sim.simulate(spec, tmp_path)
    assert r["ok"], r["problems"]
    assert all(m.get("MW0", 1600.0) == 1600.0 for _, m in r["memory"])   # the setpoint survived the cut


def test_the_pump_never_runs_without_a_setpoint(tmp_path):
    spec, tank = _spec(tmp_path, FILL)
    assert plc_sim.simulate(spec, tmp_path)["ok"]
    assert not any(p > 0.5 for _, _, p in tank.log)


def test_compiler_errors_and_missing_points_are_reported(tmp_path):
    spec, _ = _spec(tmp_path, FILL.replace("in_use := setpoint;", "in_use := setpoint"))
    r = plc_sim.simulate(spec, tmp_path)
    assert not r["ok"] and "matiec" in r["problems"][0]
    spec, _ = _spec(tmp_path, FILL)
    spec["plant"]["outputs"] = {"pump": "%QX2.0"}                # the FX5U-32MR has Y0-Y17 only
    r = plc_sim.simulate(spec, tmp_path)
    assert not r["ok"] and "beyond the 16" in r["problems"][0]


def test_an_endless_scan_is_stopped_as_a_watchdog_would(tmp_path, monkeypatch):
    monkeypatch.setattr(plc_sim, "SCAN_TIMEOUT_S", 1.0)
    spec, _ = _spec(tmp_path, FILL.replace("in_use := setpoint;", "WHILE TRUE DO in_use := in_use + 1; END_WHILE;"))
    r = plc_sim.simulate(spec, tmp_path)
    assert not r["ok"] and "watchdog" in r["problems"][0]


def test_a_bipolar_analog_input_reads_as_the_catalogue_says(tmp_path):
    spec, tank = _spec(tmp_path, FILL, hmi=[[0.0, "%MW0", 800]])   # Delta: 4 V reads 800 of -2000..+2000 at +-10 V
    spec["controller"] = "delta_dvp20ex200r"
    r = plc_sim.simulate(spec, tmp_path)
    assert r["problems"] == [p for p in r["problems"] if "not structured text" in p], r["problems"]
    start = next(t for t, v, p in tank.log if p > 0.5)
    first_low = next(t for t, v, p in tank.log if v < 4.0)
    assert 2.9 < start - first_low < 3.2
    spec["plant"]["outputs"] = {"pump": "%QX0.6"}                 # Y0-Y5 only
    assert "beyond the 6" in plc_sim.simulate(spec, tmp_path)["problems"][0]


def test_a_module_adds_analog_channels_after_the_cpus_own(tmp_path):
    text = FILL.replace("level AT %IW0 : INT;", "level AT %IW4 : INT;").replace(
        "pump AT %QX0.0 : BOOL;", "pump AT %QX0.0 : BOOL;\n    gauge AT %QW2 : INT;").replace(
        "in_use := setpoint;", "in_use := setpoint; gauge := level;")
    spec, tank = _spec(tmp_path, text, hmi=[[0.0, "%MW0", 12800]])   # 4 V on the module's +-32000 scale
    spec.update(controller="delta_dvp20ex200r", modules=["delta_dvp06xa_e2"])
    spec["plant"]["analog"] = {"level": "%IW4"}
    seen = []
    step = tank.step
    tank.step = lambda t, outs: (seen.append(outs.get("gauge")), step(t, outs))[1]
    spec["plant"]["outputs"]["gauge"] = "%QW2"
    r = plc_sim.simulate(spec, tmp_path)
    assert r["problems"] == [p for p in r["problems"] if "not structured text" in p], r["problems"]
    assert abs(seen[-1] - tank.log[-2][1]) < 0.01            # the module's output gives back the volts its input read
    start = next(t for t, v, p in tank.log if p > 0.5)
    first_low = next(t for t, v, p in tank.log if v < 4.0)
    assert 2.9 < start - first_low < 3.2
    spec["modules"] = []
    problems = plc_sim.simulate(spec, tmp_path)["problems"]
    assert any("beyond the 4 analog in" in x for x in problems) and any("beyond the 2 analog out" in x for x in problems)


def test_the_standard_maths_functions_link(tmp_path):
    text = FILL.replace("in_use := setpoint;",
                        "in_use := REAL_TO_INT(SQRT(EXPT(INT_TO_REAL(setpoint), 2.0)) * 1.5 + SIN(0.0) + LOG(1.0));")
    spec, tank = _spec(tmp_path, text, hmi=[[0.0, "%MW0", 101]])
    r = plc_sim.simulate(spec, tmp_path)
    assert r["ok"], r["problems"]
    assert any(m.get("MW1") in (151, 152) for _, m in r["memory"])    # 101 * 1.5, rounded


def test_a_panel_setting_must_live_in_a_latched_register():
    delta = plc_sim.controller("delta_dvp20ex200r")
    keep = {"load_set": "%MW1"}
    assert plc_sim.latch_failures(delta, {"load_set": "D408"}, keep) == ([], "")
    assert plc_sim.latch_failures(delta, {"load_set": "d2000"}, keep) == ([], "")
    fails, _ = plc_sim.latch_failures(delta, {"load_set": "D1"}, keep)
    assert "D1 is not latched" in fails[0] and "D408-D599" in fails[0]
    fails, _ = plc_sim.latch_failures(delta, {}, keep)
    assert "name the PLC register" in fails[0]
    fails, note = plc_sim.latch_failures(plc_sim.controller("mitsubishi_fx5u_32mr_es"), {"load_set": "D1"}, keep)
    assert fails == [] and "unchecked" in note


def test_a_plc_whose_software_takes_no_structured_text_fails_after_the_run(tmp_path):
    spec, tank = _spec(tmp_path, FILL, hmi=[[0.0, "%MW0", 800]])
    assert plc_sim.simulate(spec, tmp_path)["ok"]                    # the FX5U's GX Works3 takes ST
    spec["controller"] = "delta_dvp20ex200r"                         # ISPSoft: LD and SFC only on a DVP-EX2
    tank.log.clear()
    r = plc_sim.simulate(spec, tmp_path)
    assert not r["ok"] and len(r["problems"]) == 1
    assert "takes only LD, SFC, not structured text" in r["problems"][0]
    assert tank.log and "memory" in r                                # the logic was still run and checked


def test_a_delta_cpu_that_takes_structured_text_runs_the_same_program(tmp_path):
    spec, tank = _spec(tmp_path, FILL, hmi=[[0.0, "%MW0", 800]])   # AS218: 4 V reads 800 of -2000..+2000 at +-10 V
    spec["controller"] = "delta_as218rx_a"
    r = plc_sim.simulate(spec, tmp_path)
    assert r["ok"], r["problems"]
    start = next(t for t, v, p in tank.log if p > 0.5)
    first_low = next(t for t, v, p in tank.log if v < 4.0)
    assert 2.9 < start - first_low < 3.2
    spec["plant"]["analog"] = {"level": "%IW2"}                    # two built-in inputs only
    assert any("beyond the 2 analog in" in p for p in plc_sim.simulate(spec, tmp_path)["problems"])
    keep = {"load_set": "%MW1"}
    assert plc_sim.latch_failures(plc_sim.controller("delta_as218rx_a"), {"load_set": "D20000"}, keep)[0] == []
    assert plc_sim.latch_failures(plc_sim.controller("delta_as218rx_a"), {"load_set": "D408"}, keep)[0]


def test_a_part_priced_below_any_new_one_must_be_bought_used_and_said_so():
    plc = {"part_number": "AS218RX-A", "lowest_new_ntd": 12600, "price_seen": "a listing"}
    line = {"part_number": "AS218RX-A", "qty": 1, "unit_price_ntd": 5880}
    assert "below NT$12,600" in plc_sim.price_failures([plc], [line], [])[0]
    used = dict(line, condition="used")
    assert "must tell the client" in plc_sim.price_failures([plc], [used], ["three pumps, 220 V"])[0]
    assert plc_sim.price_failures([plc], [used], ["the PLC is a used unit from a Ruten seller, tested on arrival"]) == []
    assert plc_sim.price_failures([plc], [dict(line, unit_price_ntd=13000)], []) == []
    assert plc_sim.price_failures([{"part_number": "DVP20EX200R"}], [line], []) == []   # no price known: unchecked


def test_the_build_documents_must_describe_the_plc_the_design_runs_on(tmp_path):
    as218, xa = plc_sim.controller("delta_as218rx_a"), plc_sim.module("delta_as06xa_a")
    (tmp_path / "plc_io.md").write_text("| X0.0 | start | AS218RX-A |\n| AI ch1 | temperature | AS06XA-A CH1 |")
    (tmp_path / "wiring.md").write_text("24 V to the AS218RX-A; AD0 of the DVP20EX200R to the transmitter")
    out = plc_sim.document_failures(tmp_path, [as218, xa])
    assert out == ["design/wiring.md names DVP20EX200R, which this design does not use: describe the controller it "
                   "is built on"]
    (tmp_path / "wiring.md").write_text("24 V to the PLC")
    assert "does not name the AS218RX-A" in plc_sim.document_failures(tmp_path, [as218, xa])[0]
    (tmp_path / "wiring.md").write_text("24 V to the AS218RX-A")
    assert plc_sim.document_failures(tmp_path, [as218, xa]) == []


def test_every_output_common_in_use_must_be_wired(tmp_path):
    as218 = plc_sim.controller("delta_as218rx_a")
    (tmp_path / "wiring.md").write_text("+24 V to the AS218RX-A relay common C0 for Y0.0-Y0.5")
    out = plc_sim.common_failures(tmp_path, as218, ["%QX0.0", "%QX0.3"])
    assert len(out) == 1 and "common C1" in out[0] and "%QX0.3" in out[0]
    assert plc_sim.common_failures(tmp_path, as218, ["%QX0.0", "%QX0.2"]) == []      # C1 serves nothing used
    (tmp_path / "wiring.md").write_text("+24 V to C0 (Y0.0-Y0.2) and to C1 (Y0.3-Y0.5)")
    assert plc_sim.common_failures(tmp_path, as218, ["%QX0.0", "%QX0.3"]) == []
    (tmp_path / "wiring.md").write_text("COM1 RS-485 to the HMI; +24 V to C0")           # COM1 is not C1
    assert plc_sim.common_failures(tmp_path, as218, ["%QX0.4"])
    assert plc_sim.common_failures(tmp_path, as218, [plc_sim.location_name("%QX0.4")])  # as the suites name it
