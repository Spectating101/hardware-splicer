"""Parts out of a person's own things: used on figures they will measure, and never passed off as known."""
from __future__ import annotations

import json
import subprocess

import pytest

from hardware_splicer import buildability_gate, circuit_acceptance, owned_parts as op, prompt_to_job as ptj
from hardware_splicer.junk_catalogue import catalogue

needs_suite_tools = pytest.mark.skipif(
    circuit_acceptance.ngspice_path() is None
    or subprocess.run([buildability_gate._cad_python(), "-c", "import cadquery"], capture_output=True).returncode != 0,
    reason="ngspice or the CAD interpreter is not installed")

SHAFT = {"what": "motor shaft diameter", "unit": "mm", "assumed": 2.3, "works_from": 2.0, "works_to": 5.0, "how": "calipers across the shaft"}
VOLTS = {"what": "motor voltage", "unit": "V", "assumed": 24, "works_from": 12, "works_to": 24, "how": "read the label on the motor"}


def _owned(**measured):
    return op.things([{"name": "broken inkjet printer", "condition": "carriage moves", "measured": measured}, {"name": "microwave"},
                      {"name": "gramophone"}], ["inkjet-printer", "microwave-oven", None])


def _line(owned="own-1", measure=(SHAFT, VOLTS), **over):
    return {"part_number": "INKJET-MOTOR", "maker": "client", "qty": 1, "origin": "salvaged", "owned": owned, "source": f"donor:{owned}",
            "unit_price_ntd": 0, "provides": "stepper_linear", "measure": list(measure), **over}


def _check(line, **measured):
    return op.check([line], _owned(**measured), catalogue())


def test_an_owned_part_without_a_drawing_is_usable_and_its_figures_stay_open():
    fails, figures = _check(_line())
    assert fails == [] and [f["what"] for f in figures] == ["motor shaft diameter", "motor voltage"]
    assert all("measured" not in f and "fits" not in f for f in figures)


def test_a_measured_figure_outside_the_range_fails_the_design():
    fails, figures = _check(_line(), **{"motor shaft diameter": 6})
    assert "measured 6 mm; the design works from 2 to 5 mm" in fails[0] and figures[0]["fits"] is False
    fails, figures = _check(_line(), **{"Motor shaft diameter (mm)": 3.1})
    assert fails == [] and figures[0]["fits"] is True


@pytest.mark.parametrize("line, says", [
    (_line(measure=[]), "measure is a list"),
    (_line(measure=[{**SHAFT, "how": "measure"}, VOLTS]), "how (how the client"),
    (_line(measure=[{**SHAFT, "assumed": 9}, VOLTS]), "must be inside"),
    (_line(measure=[{**SHAFT, "works_from": 2.3, "works_to": 2.3}, VOLTS]), "wider than one value"),
    (_line(measure=[VOLTS]), "at least one dimension"),
    (_line(measure=[SHAFT]), "electrical or motion"),
    (_line(owned="own-9"), "use the id"),
    (_line(owned="own-2"), "nothing may be taken from this thing"),
    (_line(unit_price_ntd=50), "unit_price_ntd is 0"),
])
def test_what_an_owned_part_must_say(line, says):
    assert any(says in f for f in _check(line)[0]), _check(line)[0]


def test_only_a_job_that_lists_owned_things_gets_the_other_rule(tmp_path):
    donor = {"part_number": "X", "origin": "salvaged", "donor": "inkjet-printer"}
    others, offered, fails, figures = op.for_acceptance(tmp_path, [donor, _line()], catalogue())
    assert others == [donor, _line()] and offered == catalogue() and "nothing the client owns" in fails[0] and figures == []
    (tmp_path / op.FILE).write_text(json.dumps(_owned()))
    others, offered, fails, figures = op.for_acceptance(tmp_path, [donor, _line()], catalogue())
    assert others == [donor] and fails == [] and len(figures) == 2  # a donor nobody owns is still held to HS's drawings
    assert {d["id"] for d in offered["devices"]} == {"inkjet-printer", "microwave-oven"}


@needs_suite_tools
def test_the_generated_suite_accepts_an_owned_motor_it_used_to_refuse(tmp_path):
    job = tmp_path / "job"
    assert ptj.scaffold_job("A small box that opens a vent. Budget US$60.", job, verify_mutants=False)["ok"]
    spec = json.loads((job / "job_spec.json").read_text())
    design = job / "design"
    ptj._write_reference_candidate(design, spec)
    machine = json.loads((design / "machine.json").read_text())
    machine["bom"].append(_line())
    (design / "machine.json").write_text(json.dumps(machine))
    before = ptj._run_acc(job / "acceptance.py", design)[1]
    assert any("INKJET-MOTOR" in f for f in before["failures"])
    (job / op.FILE).write_text(json.dumps(_owned()))
    after = ptj._run_acc(job / "acceptance.py", design)[1]
    assert not any("INKJET-MOTOR" in f for f in after["failures"]), after["failures"]
    assert len(after["report"]["measure_first"]) == 2


def test_the_brief_says_time_is_not_a_cost_and_what_must_stay_shut():
    text = op.brief(_owned(**{"belt pitch": 2}), catalogue())
    assert "do not price labour" in text and "measured by the client: belt pitch = 2" in text
    assert "microwave" in text and "Do not open it" in text and "HS does not know this device" in text


def test_two_things_of_one_name_are_told_apart_by_their_state():
    have = [{"name": "Android phone", "condition": "cracked back; boots"}, {"name": "Android phone", "condition": "dead port"}, {"name": "fan"}]
    assert op.labels(have) == ["Android phone, cracked back", "Android phone, dead port", "fan"]


def test_a_donor_part_nobody_has_drawn_may_be_measured_instead(tmp_path):
    import json

    from hardware_splicer import owned_parts as op, salvage_fit

    cat = {"devices": [{"id": "rc-toy", "gives": {"motor": "x"}, "provides": [{"key": "motor", "kind": "motor"}]}]}
    row = {"what": "shaft diameter", "unit": "mm", "assumed": 2.0, "works_from": 1.8, "works_to": 2.4, "how": "calipers on the bare shaft"}
    volts = {"what": "running voltage", "unit": "V", "assumed": 6, "works_from": 3, "works_to": 7, "how": "the toy's own battery box"}
    line = {"part_number": "M1", "origin": "salvaged", "donor": "rc-toy", "provides": "motor", "item": "gear motor", "measure": [row, volts]}
    fails, figures, covered = op.donor_lines([line], cat)
    assert not fails and covered == {"M1"} and [f["what"] for f in figures] == ["shaft diameter", "running voltage"]
    assert "in mm" in op.donor_lines([{**line, "measure": [volts]}], cat)[0][0], "something must say how it is fixed"
    assert op.donor_lines([{**line, "measure": [{**row, "works_from": 2.0, "works_to": 2.0}]}], cat)[0], "a range of one value is a guess"
    assert op.donor_lines([{k: v for k, v in line.items() if k != "measure"}], cat) == ([], [], set())
    (tmp_path / "machine.json").write_text(json.dumps({"salvage_interfaces": {}}))
    bare = {k: v for k, v in line.items() if k != "measure"}
    assert salvage_fit.check_salvaged_geometry(tmp_path, [bare], cat), "unmeasured and undrawn is still refused"


def test_a_mains_motor_the_design_runs_from_a_low_voltage_fails_it():
    """A pigeon scarer passed every test with a wall-socket fan motor on a 12 V rail (24 Dec 2026)."""
    from hardware_splicer import household

    fan = {"things": [{"id": "own-1", "name": "old desk fan", "condition": "", "donor": None, "measured": {}, "known": household.fact("old desk fan")}]}
    amps = {"what": "running current at 12 V", "unit": "A", "assumed": 1.0, "works_from": 0.4, "works_to": 2.5, "how": "bench supply with a meter at 12.0 V"}
    assert any("runs it from 12 V" in f for f in op.check([_line(measure=(SHAFT, amps))], fan, catalogue())[0])
    assert any("runs it from 24 V" in f for f in op.check([_line()], fan, catalogue())[0])
    guard = {"what": "outside diameter of the guard", "unit": "mm", "assumed": 300, "works_from": 250, "works_to": 350, "how": "tape across the widest place"}
    assert not any("runs it from" in f for f in op.check([_line(measure=(guard,))], fan, catalogue())[0])


def test_from_a_thing_that_must_stay_shut_only_what_lifts_out():
    plate = {"what": "diameter of the plate", "unit": "mm", "assumed": 270, "works_from": 240, "works_to": 290, "how": "tape measure across the middle"}
    assert _check(_line(owned="own-2", part_number="PLATE", provides="turntable", measure=[plate]))[0] == []
    for provides in ("transformer", "stepper_linear", None):
        assert "can kill" in _check(_line(owned="own-2", provides=provides, measure=[plate]))[0][0]


def test_a_supply_that_nothing_backs_is_not_shown():
    def figures(thing, provides=None, *rows, **over):
        owned = {"things": [{"id": "own-1", "name": thing, "condition": "", "donor": over.get("donor"), "measured": over.get("measured") or {}, "known": over.get("known")}]}
        return op.check([_line(provides=provides, measure=(SHAFT, *rows))], owned, catalogue())[1]
    volts = {"what": "motor voltage", "unit": "V", "assumed": 12, "works_from": 10, "works_to": 13, "how": "read the label on the motor"}
    amps = {"what": "running current", "unit": "A", "assumed": 1, "works_from": 0.5, "works_to": 2, "how": "a meter in line with the supply"}
    assert [f["what"] for f in op.not_shown(figures("gramophone", None, volts, amps))] == ["motor voltage", "running current"]
    wall = {**volts, "what": "supply on the label", "assumed": 110, "works_from": 100, "works_to": 125}
    assert op.not_shown(figures("old aquarium pump", None, wall, known="Most plug into the wall (110 V AC).")) == [] and op.not_shown(figures("gramophone", None, wall))
    assert op.not_shown(figures("12 V boat motor", None, volts)) == []                                               # it says so itself
    assert op.not_shown(figures("gramophone", None, volts, measured={"motor voltage": 12.0})) == []                  # the person read it
    assert op.not_shown(figures("broken inkjet printer", "stepper_linear", volts, amps, donor="inkjet-printer")) == []  # HS's entry for the thing
    assert op.not_shown(figures("broken inkjet printer", "stepper_linear", {**volts, "assumed": 5, "works_from": 4, "works_to": 6}, donor="inkjet-printer"))


def test_words_that_say_a_low_voltage_does_not_fit_are_no_plan_to_use_it():
    """"A 12 V pump does not fit" was read as "it runs from 12 V" (24 Dec 2026)."""
    from hardware_splicer import household

    pump = {"things": [{"id": "own-1", "name": "old aquarium pump", "condition": "", "donor": None, "measured": {}, "known": household.fact("old aquarium pump")}]}
    said = lambda how: any("runs it from" in f for f in op.check([_line(measure=({"what": "volts on its label", "unit": "text", "assumed": 110, "works_from": 100, "works_to": 120, "how": how},))], pump, catalogue())[0])  # noqa: E731
    assert not said("read the label; a pump marked 12 V does not fit this socket")
    assert said("read the label; the box feeds it 12 V")
