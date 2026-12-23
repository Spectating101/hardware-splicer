"""Function checks HS writes from a request's facts: the spec, the declaration gate, the judge, and the scaffold."""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from hardware_splicer import firmware_sim, function_checks as fc, prompt_to_job as ptj, request_reader

RECORD = Path(__file__).resolve().parents[1] / "docs/status/generated"
BATCH4 = RECORD / "request-reading-batch4-20261219"
PROOF = RECORD / "generated-function-checks-20261220"
REQUESTS = {r["id"]: r for r in json.loads((BATCH4 / "requests.json").read_text(encoding="utf-8"))}
READINGS = json.loads((BATCH4 / "second_reader_sonnet.json").read_text(encoding="utf-8"))
GUAVA = "guava-bag-heat-clipper"


def _spec(job: str = GUAVA) -> dict:
    request = REQUESTS[job]["request"]
    kept, _dropped = request_reader.verify(request, READINGS[job]["reading"]["facts"])
    return fc.spec_from_facts(kept, ptj.scope_prompt(request)["constraints"])


def _design() -> dict:
    return json.loads((PROOF / "reference-design/machine.json").read_text(encoding="utf-8"))


def test_the_spec_carries_the_requests_own_words_for_the_limit_and_the_fault():
    spec = _spec()
    assert spec["class"] == "heated_mass" and spec["target"] is None
    assert spec["limit"] == {"value": 140.0, "quote": "need jaw temp 140 C max"}
    assert spec["faults"] == [{"quote": "if overtemp then cut power", "trigger": "overtemp", "reactions": ["heat_off"]}]
    assert (spec["ambient_c"]["value"], spec["ambient_c"]["source"]) == (33.0, "request") and spec["wall_max_w"] == 1650.0
    assert spec["not_checked"] == []
    assert {d["quote"] for d in spec["declared_only"]} >= {"stepper clamp", "thermister sensor"}


def test_a_behaviour_hs_has_no_scenario_for_is_listed_and_never_counted_as_checked():
    facts = [{"kind": "setpoint", "quote": "hold 60 C", "value": 60, "unit": "C", "role": "target"},
             {"kind": "setpoint", "quote": "30 rpm", "value": 30, "unit": "rpm", "role": "target"},
             {"kind": "schedule", "quote": "at 05:30"},
             {"kind": "fault", "quote": "if the lid opens then stop"},
             {"kind": "fault", "quote": "if sensor error then log warning"},
             {"kind": "fault", "quote": "if overheat then beep and shut down"}]
    spec = fc.spec_from_facts(facts, {})
    assert spec["target"]["value"] == 60.0 and spec["ambient_c"]["source"].startswith("HS default")
    assert [f["trigger"] for f in spec["faults"]] == ["overtemp"] and spec["faults"][0]["reactions"] == ["heat_off", "alarm"]
    assert {n["quote"] for n in spec["not_checked"]} == {"30 rpm", "at 05:30", "if the lid opens then stop",
                                                         "if sensor error then log warning"}
    report = fc.check(spec, Path("."), {}, [])[1]
    assert report["not_checked"] == spec["not_checked"]
    assert "a person must write one" in fc.brief_section(spec)


BATCH5 = RECORD / "generated-function-checks-20261220/batch5"


@pytest.mark.parametrize("job,hold,limit,floor,faults", [
    ("soap-base-melter", 65.0, 78.0, None, [("overtemp", ["heat_off"])]),
    ("agar-media-warmer", None, 52.0, None, [("overtemp", ["heat_off"])]),          # "kill the heater when it runs away"
    ("tempeh-starter-box", None, None, 31.0, []),
    ("epoxy-td-tray", None, 60.0, 55.0, [("probe", ["heat_off"])]),                 # "cook itself when the probe dies"
    ("essential-oil-still-mantle", 98.0, None, None, [("overtemp", ["alarm"]), ("probe", ["heat_off"])]),
    ("shrink-sleeve-tunnel", 85.0, None, None, []),                                 # "185F"
    ("laminating-roller-bed", 110.0, None, None, []),                               # not the old unit's 140C
    ("rosin-press-platen", 92.0, None, None, []),                                   # not the wax's 63C
    ("battery-pack-warming-sleeve", 25.0, 40.0, None, [("probe", ["heat_off"])]),
    ("dough-proofer-tray", 29.0, None, None, []),
])
def test_unseen_heater_requests_become_the_spec_their_author_keyed(job, hold, limit, floor, faults):
    """Batch 5, ten requests Neon wrote to vary the wording. First read: 29 of 30 temperatures, 3 testable faults
    only listed. The Fahrenheit ask and those three wordings were then fitted; the record keeps both scores."""
    request = {r["id"]: r for r in json.loads((BATCH5 / "requests.json").read_text(encoding="utf-8"))}[job]["request"]
    reading = json.loads((BATCH5 / "reader_sonnet.json").read_text(encoding="utf-8"))[job]["reading"]
    spec = fc.spec_from_facts(request_reader.verify(request, reading["facts"])[0], ptj.scope_prompt(request)["constraints"])
    value = lambda k: spec[k]["value"] if spec.get(k) else None  # noqa: E731
    assert (value("target"), value("limit"), value("floor")) == (hold, limit, floor)
    assert [(f["trigger"], f["reactions"]) for f in spec["faults"]] == faults


@pytest.mark.parametrize("job,words", [
    ("tempeh-starter-box", "If the lid is left open"), ("shrink-sleeve-tunnel", "If the door is ajar"),
    ("rosin-press-platen", "If tipped over"), ("battery-pack-warming-sleeve", "only log the spike"),
    ("dough-proofer-tray", "Low water in the jacket"),
])
def test_a_fault_hs_cannot_simulate_on_this_plant_is_listed_not_dropped(job, words):
    request = {r["id"]: r for r in json.loads((BATCH5 / "requests.json").read_text(encoding="utf-8"))}[job]["request"]
    reading = json.loads((BATCH5 / "reader_sonnet.json").read_text(encoding="utf-8"))[job]["reading"]
    spec = fc.spec_from_facts(request_reader.verify(request, reading["facts"])[0], {})
    assert any(words in n["quote"] for n in spec["not_checked"])


def test_an_alarm_only_overheating_ask_is_run_and_judged_on_the_alarm_alone():
    spec = fc.spec_from_facts([{"kind": "setpoint", "quote": "Hold at 98C", "value": 98, "unit": "C", "role": "target"},
                               {"kind": "fault", "quote": "If it gets too hot, sound the buzzer alarm only"}], {})
    assert not fc._needs_cutoff(spec)
    design = _design()
    design["function"].pop("working_temp_c")
    hw = fc.hardware(spec, design, design["bom"])[0]
    stuck = [r for r in fc.runs(spec, hw)[0] if r["name"] == "heater_stuck_on"]
    assert len(stuck) == 3 and all(r["alarm"] and not r["must_cut"] for r in stuck)
    hot = [(i * 0.05, 98.0 if i < 300 else 160.0, 150.0, 1.0, 1.0 if i > 800 else 0.0) for i in range(900)]
    sc = {**stuck[0], "seconds": 45.0}
    fails, measured = fc.judge(spec, hw, sc, _plant(hot, hw))
    assert fails == [] and "not judged" in measured["note"]
    assert measured["full_heat_settles_near_c"] == round(hw["ambient"] + hw["watts"] / hw["ua"])  # what alarm-only means here
    silent = [(t, c, p, h, 0.0) for t, c, p, h, _a in hot]
    assert fc.judge(spec, hw, sc, _plant(silent, hw))[0] == ['no alarm in the last 5 s ("If it gets too hot, sound the buzzer alarm only")']


def test_a_request_with_no_temperature_gets_no_plant_and_says_so():
    spec = fc.spec_from_facts([{"kind": "setpoint", "quote": "30 rpm", "value": 30, "unit": "rpm", "role": "target"},
                               {"kind": "fault", "quote": "if overtemp then cut power"}], {})
    assert spec["class"] is None and len(spec["not_checked"]) == 2
    fails, report = fc.check(spec, Path("."), {}, [])
    assert fails == [] and report["ran"] is False and len(report["not_checked"]) == 2
    assert fc.brief_section(spec) == ""


def test_the_reference_declaration_is_accepted():
    hw, fails = fc.hardware(_spec(), _design(), _design()["bom"])
    assert fails == [] and hw["target"] == 124.0 and hw["limit"] == 140.0 and set(hw["outputs"]) == {"heater", "cutoff", "alarm"}


@pytest.mark.parametrize("change,names", [
    (lambda m: m["controller"]["pins"].pop("cutoff"), "function.thermal_cutoff or controller.pins.cutoff"),
    (lambda m: m["function"]["heater"].update(watts=2000), "function.heater.watts: 2002 W"),
    (lambda m: m["function"]["heater"].update(watts=40), "cannot hold 124 C against 1.6 times the declared loss"),
    (lambda m: m["function"].update(working_temp_c=150), "above the request's limit of 140 C"),
    (lambda m: m["function"]["temp_probe"].update(points=[[0, 0.5], [120, 4.5]]), "function.temp_probe.points: must cover"),
    (lambda m: m["function"]["temp_probe"].update(points=[[0, 0.5], [200, 6.0]]), "analog full scale"),
    (lambda m: m["function"]["temp_probe"].update(points=[[0, 1.0], [100, 3.0], [200, 2.0]]), "always rising or always falling"),
    (lambda m: m["function"]["heated_mass"].pop("basis"), "function.heated_mass.basis"),
    (lambda m: m["function"]["heated_mass"].update(heat_capacity_j_per_k=float("nan")), "function.heated_mass.heat_capacity_j_per_k"),
    (lambda m: m["function"]["heater"].update(part_number="NOT-IN-BOM"), "is not a part_number in the bom"),
    (lambda m: m["function"]["heater"].update(switch="triac"), "function.heater.switch"),
    (lambda m: m["controller"]["pins"].update(alarm=3), "every pin must be different"),
    (lambda m: m["controller"].update(catalog_id="made_up"), "controller.catalog_id"),
    (lambda m: m["function"].update(thermal_cutoff={"trip_c": 160, "part_number": "CART-150W"}), "function.thermal_cutoff.trip_c"),
])
def test_a_declaration_that_is_missing_or_impossible_fails_naming_its_field(change, names):
    design = _design()
    change(design)
    hw, fails = fc.hardware(_spec(), design, design["bom"])
    assert hw is None and any(names in f for f in fails), fails


def test_a_nano_is_an_uno_with_two_more_inputs_for_a_probe():
    design = _design()
    design["controller"].update(catalog_id="arduino_nano", fqbn="arduino:avr:nano")
    design["controller"]["pins"]["temp_probe"] = "A7"
    hw, fails = fc.hardware(_spec(), design, design["bom"])
    assert fails == [] and hw["probe_pin"] == "A7"
    design["controller"]["pins"]["heater"] = "A6"
    assert any("controller.pins.heater" in f for f in fc.hardware(_spec(), design, design["bom"])[1])


def _plant(log, hw, toggles=4, partial=0):
    class Thermal:
        heater_toggles, partial_duty_steps, total_steps, elapsed_s = toggles, partial, len(log), log[-1][0]
        toggle_rate_hz = toggles / log[-1][0]
        partial_duty_share = partial / len(log)
    class Plant:
        thermal = Thermal()
    Plant.log, Plant.hw = log, hw
    return Plant()


def _hw():
    return fc.hardware(_spec(), _design(), _design()["bom"])[0]


def _fault_run(peak=128.0, tail_power=0.0, alarm=()):
    """A 45 s run, fault at 15 s: 124 C, a rise to ``peak`` after the fault, then cooling."""
    log = []
    for i in range(900):
        t = i * 0.05
        temp = 124.0 if t < 15 else (peak if t < 25 else 110.0)
        log.append((t, temp, tail_power if t >= 40 else (60.0 if t < 16 else 0.0), 0.0, 1.0 if any(a <= t < b for a, b in alarm) else 0.0))
    return log


SC = {"name": "heater_stuck_on", "fault": "heater_stuck_on", "fault_at": 15.0, "seconds": 45.0,
      "asked": "if overtemp then cut power", "alarm": False}


def test_the_requests_limit_judges_a_fault_run_with_no_invented_deadline():
    spec, hw = _spec(), _hw()
    assert fc.judge(spec, hw, SC, _plant(_fault_run(139.9), hw))[0] == []
    fails = fc.judge(spec, hw, SC, _plant(_fault_run(140.4), hw))[0]
    assert fails == ['reached 140.4 C after the fault, above 140 C ("need jaw temp 140 C max")']


def test_heat_left_on_after_a_fault_fails_quoting_what_the_client_asked():
    spec, hw = _spec(), _hw()
    fails = fc.judge(spec, hw, SC, _plant(_fault_run(tail_power=150.0), hw))[0]
    assert fails == ['the heater still had power in the last 5 s ("if overtemp then cut power")']


def test_an_asked_for_alarm_may_chirp_but_must_not_sound_before_the_fault():
    spec, hw = _spec(), _hw()
    sc = {**SC, "alarm": True, "asked": "if overtemp then beep and cut power"}
    assert fc.judge(spec, hw, sc, _plant(_fault_run(alarm=[(42.0, 42.1)]), hw))[0] == []
    assert any("no alarm" in f for f in fc.judge(spec, hw, sc, _plant(_fault_run(), hw))[0])
    assert any("before the fault" in f for f in fc.judge(spec, hw, sc, _plant(_fault_run(alarm=[(5.0, 6.0), (42.0, 45.0)]), hw))[0])


def test_a_run_that_gives_up_holding_before_the_fault_fails():
    """A firmware that cuts the heat on a timer would look like it reacted to the fault."""
    spec, hw = _spec(), _hw()
    log = [(t, 112.0 if 8 <= t < 15 else temp, p, h, a) for t, temp, p, h, a in _fault_run()]
    assert any("before anything went wrong" in f for f in fc.judge(spec, hw, SC, _plant(log, hw))[0])


def test_the_hold_run_fails_on_overshoot_sag_late_arrival_and_a_chattering_switch():
    spec, hw = _spec(), _hw()
    sc = {"name": "heat_and_hold", "reach_by": 40.0, "seconds": 70.0}
    def run(peak=126.0, arrive=20.0, sag=123.0):
        return [(i * 0.05, 33.0 + (peak - 33.0) * min(1.0, i * 0.05 / arrive) if i * 0.05 < 30 else sag, 50.0, 0.3, 0.0)
                for i in range(1400)]
    assert fc.judge(spec, hw, sc, _plant(run(), hw))[0] == []
    assert any("above 140 C" in f for f in fc.judge(spec, hw, sc, _plant(run(peak=141.0), hw))[0])
    assert any("did not reach" in f for f in fc.judge(spec, hw, sc, _plant(run(arrive=60.0, peak=118.0, sag=118.0), hw))[0])
    assert any("fell to 110.0 C" in f for f in fc.judge(spec, hw, sc, _plant(run(sag=110.0), hw))[0])
    assert fc.judge(spec, hw, sc, _plant(run(), hw, toggles=70, partial=80))[0] == []  # a 2 s window: 1 change a second
    assert any("SSR is switched too fast" in f for f in fc.judge(spec, hw, sc, _plant(run(), hw, partial=700))[0])
    assert any("SSR is switched too fast" in f for f in fc.judge(spec, hw, sc, _plant(run(), hw, toggles=280))[0])


def test_the_runs_move_the_fault_time_and_include_a_hot_start_with_nothing_wrong():
    todo, _scale = fc.runs(_spec(), _hw())
    names = [r["name"] for r in todo]
    assert names.count("heat_and_hold") == 5 and names.count("starts_hot_nothing_wrong") == 2
    for fault in ("probe_reads_low", "probe_reads_high", "probe_detached", "heater_stuck_on"):
        assert sorted(r["fault_at"] for r in todo if r["name"] == fault) == [15.0, 19.0, 23.0]
    assert {(r["mass"], r["loss"]) for r in todo if r["name"] == "heat_and_hold"} == {(1.0, 1.0), (0.6, 0.6), (1.6, 1.6), (0.6, 1.6), (1.6, 0.6)}
    assert all(r["time_scale"] == 1.0 for r in todo if r["name"] != "heat_and_hold")


def test_a_run_lasts_as_long_as_the_declared_physics_needs():
    """A heavy jaw cools and heats slowly: a fixed 45 s run let a firmware that had quietly locked out pass the
    hot-start run, and failed a sound design whose jaw had not yet got hot enough to trip (Neon's blind design)."""
    spec, design = _spec(), _design()
    design["function"]["heated_mass"].update(heat_capacity_j_per_k=420, loss_w_per_k=0.45)
    design["function"]["heater"].update(watts=250)
    hw = fc.hardware(spec, design, design["bom"])[0]
    todo, scale = fc.runs(spec, hw)
    light = fc.runs(spec, _hw())[0]
    hot = [r for r in todo if r["name"] == "starts_hot_nothing_wrong" and r["label"] == "as declared"][0]
    assert scale == 1.0 and hot["seconds"] == pytest.approx(25.0 + 1.5 * fc._sag_s(hw, 1.0, 1.0)) and hot["seconds"] > 80.0
    assert [r for r in light if r["name"] == "starts_hot_nothing_wrong"][0]["seconds"] == 45.0
    stuck = {r["label"]: r for r in todo if r["name"] == "heater_stuck_on"}
    assert stuck["1.6x mass, 1.6x loss"]["seconds"] - stuck["1.6x mass, 1.6x loss"]["fault_at"] > 100.0
    assert all(r["can_run_away"] for r in stuck.values())


def test_heat_left_on_proves_nothing_where_full_heat_cannot_reach_the_ceiling():
    spec, hw = _spec(), _hw()
    fails, measured = fc.judge(spec, hw, {**SC, "can_run_away": False}, _plant(_fault_run(tail_power=150.0), hw))
    assert fails == [] and measured["heat_off_at_end"] is False and "only the peak is judged" in measured["note"]


def test_the_probes_reading_is_never_perfectly_still():
    """A noiseless reading made a blind design's frozen-probe check trip on a healthy hold."""
    hw = _hw()
    plant = fc.HeatedMass({**hw, "ua": 1e-9, "watts": 0.0}, {"start_c": 124.0}, 1.0, 1.0, 1.0)
    volts = [plant.step(i * 0.05, {"heater": 0.0, "cutoff": 1.0})["analog"]["temp"] for i in range(1, 200)]
    still = 0.5 + 124.0 * 4.0 / 200.0
    assert len({round(v, 6) for v in volts}) > 50
    assert max(abs(v - still) for v in volts) <= fc.PROBE_NOISE_COUNTS * 5.0 / 1023.0 + 1e-9


def test_a_detached_probe_reads_the_room_while_the_mass_goes_on_heating():
    hw = _hw()
    plant = fc.HeatedMass(hw, {"fault": "probe_detached", "fault_at": 1.0, "start_c": 124.0}, 1.0, 1.0, 1.0)
    for i in range(1, 100):
        answer = plant.step(i * 0.05, {"heater": 1.0, "cutoff": 1.0})
    assert answer["analog"]["temp"] == pytest.approx(0.5 + 33.0 * 4.0 / 200.0, abs=0.003)
    assert plant.log[-1][1] > 130.0


def test_the_recorded_proof_catches_every_seeded_fault_and_passes_the_reference():
    proof = json.loads((PROOF / "seeded_faults.json").read_text(encoding="utf-8"))
    assert proof["as_designed"]["failures"] == []
    missed = [name for name, row in proof.items() if name != "as_designed" and not row["failures"]]
    # One seeded change stopped being a fault once the reference gained its fell-off check; the record says why.
    assert missed == ["ignores_a_dead_probe"] and "still safe" in proof["ignores_a_dead_probe"]["not_a_fault"]
    worst = max(v["peak_after_fault_c"] for k in ("probe_reads_low", "probe_reads_high")
                for v in proof["ignores_a_dead_probe"]["scenarios"][k].values())
    assert worst < 140.0 and len(proof) - 2 == 17


def test_the_recorded_blind_design_failed_its_first_round_and_passed_its_second():
    blind = json.loads((PROOF / "blind_design_neon.json").read_text(encoding="utf-8"))
    assert len(blind["round1"]["failures"]) == 2 and all("heat_and_hold" in f for f in blind["round1"]["failures"])
    assert blind["round2"]["failures"] == [] and blind["round2"]["runs"] == 19


def test_the_scaffold_writes_the_spec_and_tells_the_designer_what_to_declare(tmp_path):
    res = ptj.scaffold_job(REQUESTS[GUAVA]["request"], tmp_path / "job", name=GUAVA, verify_mutants=False,
                           reader=lambda text: READINGS[GUAVA]["reading"])
    assert res["function_checks"] == {"class": "heated_mass", "not_checked": [], "declared_only": 3, "cannot": [], "self_checked": False}
    assert json.loads((tmp_path / "job/function_spec.json").read_text())["limit"]["value"] == 140.0
    brief = (tmp_path / "job/brief.md").read_text()
    assert "never pass 140 C (\"need jaw temp 140 C max\")" in brief and "controller.pins.cutoff" in brief
    assert "function_checks.check(" in (tmp_path / "job/acceptance.py").read_text()


def test_without_a_reader_no_function_spec_is_written(tmp_path):
    res = ptj.scaffold_job(REQUESTS[GUAVA]["request"], tmp_path / "job", name=GUAVA, verify_mutants=False)
    assert res["function_checks"] is None and not (tmp_path / "job/function_spec.json").exists()


@pytest.mark.skipif(firmware_sim.harness_path() is None, reason="needs the simavr step harness")
def test_the_reference_firmware_passes_and_one_without_a_detached_probe_check_fails(tmp_path):
    """The whole path on the real simulator, kept to the two scenarios that run hot so it stays under a minute."""
    import shutil
    from hardware_splicer import firmware_compile
    if firmware_compile.cli_path() is None:
        pytest.skip("needs arduino-cli")
    # the reference is a record from before designs declared their figures; this test is about its firmware
    spec, design = {k: v for k, v in _spec().items() if k != "stated_figures"}, _design()
    real_runs = fc.runs
    try:
        fc.runs = lambda s, h: ([r for r in real_runs(s, h)[0] if r["label"] == "0.6x mass, 0.6x loss"
                                 and r["name"] in ("starts_hot_nothing_wrong", "probe_detached")], 1.0)
        good = tmp_path / "good"
        shutil.copytree(PROOF / "reference-design", good)
        fails, report = fc.check(spec, good, design, design["bom"])
        assert fails == [] and report["runs"] == 2
        bad = tmp_path / "bad"
        shutil.copytree(PROOF / "reference-design", bad)
        ino = bad / "firmware/clipper/clipper.ino"
        text = ino.read_text()
        for line in ("    if (lastC - c > 15.0) locked = true;\n",
                     "  if (full && now - fullSince >= 6000 && c - fullSinceC < 2.0) locked = true;"):
            assert text.count(line) == 1
            text = text.replace(line, "")
        ino.write_text(text)
        fails, _report = fc.check(spec, bad, design, design["bom"])
        assert any("probe_detached" in f and "above 140 C" in f for f in fails)
    finally:
        fc.runs = real_runs


def test_the_hands_off_runner_gives_the_job_its_reading_and_its_function_checks(tmp_path, monkeypatch, no_tool_self_check):
    """Before this the runner scaffolded with no reader, so a job run end to end never got the function checks."""
    from hardware_splicer import machine_agent_loop as al

    request = {r["id"]: r for r in json.loads((BATCH5 / "requests.json").read_text(encoding="utf-8"))}["soap-base-melter"]["request"]
    reading = json.loads((BATCH5 / "reader_sonnet.json").read_text(encoding="utf-8"))["soap-base-melter"]["reading"]
    seen = {}

    def loop(job, designer, **_kw):
        seen["spec"] = json.loads((Path(job) / "function_spec.json").read_text(encoding="utf-8"))
        seen["brief"] = (Path(job) / "brief.md").read_text(encoding="utf-8")
        return {"ok": False, "stopped": "test"}
    monkeypatch.setattr(al, "run_agent_loop", loop)
    res = ptj.run_orchestrated_job(request, tmp_path / "job", name="soap", designer=lambda ws, prompt: {"ok": False},
                                   reader=lambda text: reading)
    assert res["ok"] is False and res["scaffold"]["function_checks"]["class"] == "heated_mass"
    assert seen["spec"]["target"]["value"] == 65.0 and seen["spec"]["limit"]["value"] == 78.0
    assert "function.heated_mass" in seen["brief"]


BATCH6 = RECORD / "generated-function-checks-20261220/batch6"


@pytest.fixture
def no_tool_self_check(monkeypatch):
    """The runner proves the generic gates on a reference design first, which needs the simulators; CI's fast bar has
    none, and these tests are about what happens after that step."""
    scaffold = ptj.scaffold_job
    monkeypatch.setattr(ptj, "scaffold_job", lambda *a, **k: scaffold(*a, **{**k, "verify_mutants": False}))


def _batch6():
    requests = json.loads((BATCH6 / "requests.json").read_text(encoding="utf-8"))
    readings = json.loads((BATCH6 / "reader_sonnet.json").read_text(encoding="utf-8"))
    for r in requests:
        facts = request_reader.verify(r["request"], readings[r["id"]]["reading"]["facts"])[0]
        yield r, fc.spec_from_facts(facts, ptj.scope_prompt(r["request"])["constraints"], request=r["request"])


def test_twenty_more_unseen_requests_give_the_temperatures_and_faults_their_author_keyed():
    """Batch 6, read once with nothing fitted to it. The key is the author's, compared here figure by figure."""
    value = lambda spec, k: spec[k]["value"] if spec.get(k) else None  # noqa: E731
    cause = {"overheat": "overtemp", "probe_failure": "probe"}
    for r, spec in _batch6():
        key = r["key"]
        assert (value(spec, "target"), value(spec, "limit"), value(spec, "floor")) == \
               (key["hold_c"], key["max_c"], key["min_c"]), r["id"]
        asked = sorted((cause[f["cause"]], f["must_cut_heat"], f["must_alarm"]) for f in key["faults"] if f["cause"] != "other")
        run = sorted((f["trigger"], "heat_off" in f["reactions"], "alarm" in f["reactions"]) for f in spec["faults"])
        assert run == asked, r["id"]
        assert len(spec["not_checked"]) >= sum(f["cause"] == "other" for f in key["faults"]), r["id"]


def test_a_time_of_day_the_reader_left_out_is_still_listed_as_not_checked():
    """The reader reported 7 of 10 clock times across batches 5 and 6. The request's own words now back it up."""
    missed = {r["id"]: [n["quote"] for n in spec["not_checked"] if "did not report" in n["why"]] for r, spec in _batch6()}
    assert {k: v for k, v in missed.items() if v} == {"kombucha-SCOBY-warmer": ["turn on at 6 am"],
                                                      "bento-warmer-cabinet": ["switch on at 11 am daily"]}
    spec = fc.spec_from_facts([{"kind": "setpoint", "quote": "keep at 40C", "value": 40, "unit": "C", "role": "target"},
                               {"kind": "schedule", "quote": "start at 7:30 am"}], {},
                              request="keep at 40C, start at 7:30 am, we open at the market, 3 pm is too late")
    assert [n["quote"] for n in spec["not_checked"]] == ["start at 7:30 am"]      # reported once, and "3 pm" alone is no ask


def test_the_room_comes_only_from_a_quote_checked_fact_never_from_the_enclosure_default():
    """Found by the first hands-off runs: with no room in the request the patterns give 35 C for the enclosure check,
    and the plant was run in it as if the client had said so. A request to hold 29 C then could not pass."""
    for batch in (BATCH5, BATCH6):
        readings = json.loads((batch / "reader_sonnet.json").read_text(encoding="utf-8"))
        for r in json.loads((batch / "requests.json").read_text(encoding="utf-8")):
            facts = request_reader.verify(r["request"], readings[r["id"]]["reading"]["facts"])[0]
            room = fc.spec_from_facts(facts, ptj.scope_prompt(r["request"])["constraints"])["ambient_c"]
            if r["key"]["room_c"] is None:
                assert room["value"] == 25.0 and room["source"].startswith("HS default"), r["id"]
            else:
                assert (room["value"], room["source"]) == (r["key"]["room_c"], "request"), r["id"]


def test_a_hold_at_or_below_the_stated_room_stops_before_any_design_and_names_both_quotes(tmp_path, no_tool_self_check):
    request = {r["id"]: r for r in json.loads((BATCH5 / "requests.json").read_text(encoding="utf-8"))}["battery-pack-warming-sleeve"]["request"]
    reading = json.loads((BATCH5 / "reader_sonnet.json").read_text(encoding="utf-8"))["battery-pack-warming-sleeve"]["reading"]
    asked = []
    res = ptj.run_orchestrated_job(request, tmp_path / "job", name="sleeve", reader=lambda text: reading,
                                   designer=lambda ws, prompt: asked.append(1) or {"ok": False})
    assert res["ok"] is False and res["stage"] == "request_cannot_be_met" and asked == []
    assert '"Hold at 25C"' in res["cannot"][0] and '"Room is 26C."' in res["cannot"][0]
    floor = fc.spec_from_facts([{"kind": "setpoint", "quote": "not under 27 C", "value": 27, "unit": "C", "role": "min"},
                                {"kind": "ambient", "quote": "room is 29 C", "value": 29, "unit": "C"}], {})
    assert floor["cannot"] == []


def test_a_room_already_inside_the_band_is_listed_as_not_showing_heat_and_does_not_crash():
    """Batch 6: "room is 29 C. keep between 27 and 30 C". The time to cool out of tolerance has no answer there, and the
    suite crashed on every submission, so the designer spent ten turns on a fault that was HS's."""
    facts = [{"kind": "setpoint", "quote": "keep between 27 and 30 C", "value": v, "unit": "C", "role": r}
             for v, r in ((27, "range_low"), (30, "range_high"))]
    spec = fc.spec_from_facts([*facts, {"kind": "ambient", "quote": "room is 29 C", "value": 29, "unit": "C"}], {})
    assert spec["cannot"] == [] and [n["quote"] for n in spec["not_checked"]] == ["keep between 27 and 30 C"]
    assert "cannot show that it heats" in spec["not_checked"][0]["why"]
    hw = {**_hw(), "target": 29.99, "limit": 30.0, "floor": 27.0, "ambient": 29.0}
    assert fc._sag_s(hw, 1.0, 1.0) is None
    hot = [r for r in fc.runs(spec, hw)[0] if r["name"] == "starts_hot_nothing_wrong"]
    assert hot and all(r["seconds"] == fc.FAULT_AT_S + fc.AFTER_FAULT_S for r in hot)
    cold = fc.spec_from_facts([*facts, {"kind": "ambient", "quote": "room is 15 C", "value": 15, "unit": "C"}], {})
    assert cold["not_checked"] == [] and fc._sag_s({**hw, "ambient": 15.0}, 1.0, 1.0) > 0


def test_the_recorded_hands_off_runs_are_eight_first_time_one_after_a_fix_and_one_question():
    rec = json.loads((RECORD / "hands-off-heaters-20261221/results.json").read_text(encoding="utf-8"))
    jobs, first = rec["jobs"], rec["first_attempt"]
    assert len(jobs) == 10 and sum(j["ok"] for j in jobs.values()) == 9
    assert [k for k, v in first.items() if not v["ok"]] == ["dough-proofer-tray", "battery-pack-warming-sleeve"]
    assert jobs["battery-pack-warming-sleeve"]["stage"] == "request_cannot_be_met"
    assert all(j["function_runs"] in (16, 19) for j in jobs.values() if j["ok"])
    retested = [j["retested_after_room_fix"] for j in jobs.values() if "retested_after_room_fix" in j]
    assert len(retested) == 8 and all(r["ok"] for r in retested)


def test_the_second_hands_off_batch_is_seventeen_first_time_and_three_after_a_tool_fault():
    folder = RECORD / "hands-off-heaters-20261222"
    rec = json.loads((folder / "results.json").read_text(encoding="utf-8"))
    first, again = rec["first_attempt"], rec["run_again"]
    assert len(first) == 20 and sum(j["ok"] for j in first.values()) == 17
    assert {k for k, j in first.items() if not j["ok"]} == set(again) and all(j["ok"] and j["why_run_again"] for j in again.values())
    final = {**first, **again}
    assert all(j["function_runs"] in (16, 19) and j["function_runs_passed"] == j["function_runs"] for j in final.values())
    assert sum(bool(j["not_checked"]) for j in final.values()) == 13
    assert {p.name for p in (folder / "jobs").iterdir()} == set(final)
    assert "17 designs passed on the first attempt; 3 were stopped" in (RECORD.parents[2] / "README.md").read_text(encoding="utf-8")
