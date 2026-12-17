"""circuit_acceptance: a design's circuit run against scenarios in ngspice."""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from hardware_splicer import circuit_acceptance as ca

FIX = Path(__file__).parent / "fixtures" / "circuit_acceptance"
RAW = """Title: t
Date: x
Plotname: Transient Analysis
Flags: real
No. Variables: 3
No. Points: 3
Variables:
\t0\ttime\ttime
\t1\tv(a)\tvoltage
\t2\ti(vs)\tcurrent
Values:
 0\t0.0
\t0.0
\t0.0
 1\t1.0
\t10.0
\t-2.0
 2\t2.0
\t20.0
\t-4.0
"""


def test_raw_file_vectors_and_readings():
    data = ca.parse_raw_ascii(RAW)
    assert data["v(a)"] == [0.0, 10.0, 20.0]
    assert ca.check(data, {"vector": "v(a)", "at_s": 1.5, "above": 14.9})["ok"]
    assert ca.check(data, {"vector": "v(a)", "at_s": 1.5, "above": 15.1})["measured"] == 15.0
    assert not ca.check(data, {"vector": "i(vs)", "from_s": 0, "to_s": 2, "abs_below": 3})["ok"]
    assert ca.check(data, {"vector": "v(nope)", "at_s": 1})["why_failed"].startswith("no vector")
    assert ca.apply_rules(data, [{"match": r"^i\(", "max_abs": 3, "what": "rating"}])[0]["peak"] == 4.0


@pytest.mark.skipif(ca.ngspice_path() is None, reason="ngspice not installed")
def test_a_door_relay_fan_and_fused_motor_behave_in_simulation():
    spec = json.loads((FIX / "toy_spec.json").read_text())
    out = ca.run(FIX / "toy.cir", spec["scenarios"], rules=spec["rules"])
    assert out["ok"], out["problems"]
    first = {c["why"]: c["measured"] for c in out["results"][0]["checks"]}
    assert first["fan off with door open"] < 0.01 and first["fan on after door closes"] > 0.9
    assert 1.9 < first["motor runs"] < 2.2  # 12 V across the 5.8 ohm motor model
    assert out["results"][1]["checks"][0]["measured"] < 0.1  # the shorted slot's PTC tripped


@pytest.mark.skipif(ca.ngspice_path() is None, reason="ngspice not installed")
def test_a_broken_design_reports_what_failed_and_a_contact_over_its_rating(tmp_path):
    bad = tmp_path / "bad.cir"
    # the door relay now feeds the motor slot directly, unfused: a short passes the full supply through its contact
    bad.write_text((FIX / "toy.cir").read_text().replace("XF1 vp m_a PTC_HOLD_2A5", "Rf vp m_a 0.001")
                   .replace("PSU_12V_30A", "PSU_12V_50A"))
    spec = json.loads((FIX / "toy_spec.json").read_text())
    out = ca.run(bad, spec["scenarios"], rules=[{"match": r"vsout", "max_abs": 20, "what": "supply"}])
    assert not out["ok"]
    assert any("short is cut off" in p for p in out["problems"])
    assert any("vsout" in p and "limit 20" in p for p in out["problems"])


@pytest.mark.skipif(ca.ngspice_path() is None, reason="ngspice not installed")
def test_a_netlist_that_does_not_parse_is_reported(tmp_path):
    bad = tmp_path / "bad.cir"
    bad.write_text(".subckt TOY a b\nXQ a b NO_SUCH_PART\n.ends\n")
    out = ca.run(bad, [{"name": "s", "bench": ["V1 a 0 1", "XD a 0 TOY"], "tran": {"stop": 0.01}}])
    assert not out["ok"] and out["results"][0]["ran"] is False


@pytest.mark.skipif(ca.ngspice_path() is None, reason="ngspice not installed")
def test_a_supply_too_weak_to_trip_the_fuse_leaves_the_short_alive(tmp_path):
    """A 5 A supply holds a short at 5.25 A, under the 2.5 A PTC's quick-trip level: the short is not cleared in time."""
    weak = tmp_path / "weak.cir"
    weak.write_text((FIX / "toy.cir").read_text().replace("PSU_12V_30A", "PSU_12V_5A"))
    spec = json.loads((FIX / "toy_spec.json").read_text())
    out = ca.run(weak, spec["scenarios"][1:])
    assert not out["ok"] and out["results"][0]["checks"][0]["measured"] > 5


@pytest.mark.skipif(ca.ngspice_path() is None, reason="ngspice not installed")
def test_the_motor_model_draws_its_start_current_then_settles(tmp_path):
    d = tmp_path / "m.cir"
    d.write_text(".subckt BARE a\nR1 a a2 0.001\n.ends\n")
    out = ca.run(d, [{"name": "start", "tran": {"step": "0.2m", "stop": 0.8},
                      "bench": ["V1 a 0 12", "XD a BARE", "Vm a ma 0", "XM ma 0 MOTOR_DC12_2A"],
                      "expect": [{"vector": "i(vm)", "at_s": 0.001, "above": 5.0, "why": "start"},
                                 {"vector": "i(vm)", "at_s": 0.7, "above": 1.9, "below": 2.1, "why": "running"}]}])
    assert out["ok"], out["problems"]


def test_lint_refuses_ideal_sources_and_unknown_parts():
    text = (".subckt CAB a b\nR1 a b 10\nXK1 a 0 a b c RLY_12VDC_10A\nV9 a 0 12\nBcheat b 0 V=1\n"
            "S1 a b c 0 SWX\nXQ a b NO_SUCH\nD1 a b 1N4148\n.ends\n")
    problems = ca.lint_design(text)
    assert any("'V9' is not allowed" in p for p in problems) and any("'Bcheat'" in p for p in problems)
    assert any("'S1'" in p for p in problems) and any("NO_SUCH" in p for p in problems)
    assert any("1N4148" in p for p in problems)
    assert not any("XK1" in p or "R1" in p for p in problems)
    assert ca.lint_design((FIX / "toy.cir").read_text()) == []


def test_a_rule_can_cover_only_the_steady_part_of_a_run():
    data = ca.parse_raw_ascii(RAW)
    assert ca.apply_rules(data, [{"match": r"^i\(", "max_abs": 3, "from_s": 0, "to_s": 1.2}]) == []
    assert ca.apply_rules(data, [{"match": r"^i\(", "max_abs": 3, "from_s": 1.5}])[0]["peak"] == 4.0


def test_mains_switchgear_latches_holds_through_zero_crossings_and_trips(tmp_path):
    # E-stop -> reset -> AC contactor with a hold contact; a 2.5x overload on a 10 A breaker behind it
    d = tmp_path / "m.cir"
    d.write_text(".subckt PANEL l n estop reset out heavy\n"
                 "Xes l c1 estop ESTOP_NC_10A\nXrst c1 c2 reset PB_NO_10A\n"
                 "Xk c2 n l bl n bn c1 c2 CONTACTOR_220VAC_25A\n"
                 "Xq bl n out n2 BREAKER_2P_10A\nRo n2 n 1m\n"
                 "Xqh l n heavy nh BREAKER_2P_10A\nRh nh n 1m\n.ends\n")
    bench = ["VL l 0 SIN(0 311 60)", "Vest estop 0 PWL(0 0 0.6 0 0.601 1 0.8 1 0.801 0)",
             "Vrst reset 0 PWL(0 0 0.1 0 0.101 1 0.2 1 0.201 0)",
             "Vo out ol 0", "Ro ol 0 44", "Vh heavy hl 0", "Rh hl 0 0.5", "XD l 0 estop reset out heavy PANEL"]
    out = ca.run(d, [{"name": "panel", "tran": {"step": "0.1m", "stop": 1.2}, "bench": bench,
                      "expect": [{"vector": "v(out)", "from_s": 0.02, "to_s": 0.09, "abs_below": 5, "why": "off before reset"},
                                 {"vector": "i(vo)", "from_s": 0.3, "to_s": 0.55, "peak_above": 6.5, "why": "held on, 5 A rms"},
                                 {"vector": "v(out)", "from_s": 0.3, "to_s": 0.55, "abs_below": 320, "why": "sane"},
                                 {"vector": "v(out)", "from_s": 0.7, "to_s": 1.2, "abs_below": 5, "why": "stays off after release"},
                                 {"vector": "i(vh)", "from_s": 0.05, "to_s": 1.2, "abs_below": 0.5, "why": "a short on a 10 A breaker clears at once"}]}])
    assert out["ok"], out["problems"]


def test_an_rms_rating_ignores_a_short_pulse_but_not_a_held_overload():
    t = [i * 1e-3 for i in range(1001)]
    pulse = [20.0 if 0.5 <= x < 0.502 else 1.0 for x in t]          # 2 ms at 20 A on a 5 A part: 4.1 A rms
    held = [7.0 if x >= 0.5 else 1.0 for x in t]                      # 7 A from 0.5 s on
    sine = [7.0 * __import__("math").sin(2 * 3.14159265 * 60 * x) for x in t]  # 4.95 A rms
    data = {"time": t, "i(a)": pulse, "i(b)": held, "i(c)": sine}
    rule = [{"match": r"^i\(", "max_rms": 5.0, "rms_over_s": 0.05}]
    broken = {b["vector"]: b["rms"] for b in ca.apply_rules(data, rule)}
    assert set(broken) == {"i(b)"} and broken["i(b)"] == pytest.approx(7.0, rel=0.01)


@pytest.mark.skipif(ca.ngspice_path() is None, reason="ngspice not installed")
def test_the_toolbelt_tool_runs_scenarios_and_refuses_ideal_sources(tmp_path):
    from hardware_splicer import engineering_toolbelt as tb
    spec = json.loads((FIX / "toy_spec.json").read_text())
    env = tb.call("hs_circuit_acceptance", {"design": str(FIX / "toy.cir"), "scenarios": spec["scenarios"],
                                            "rules": spec["rules"]})
    assert env["ok"] is True, env["summary"]
    cheat = tmp_path / "cheat.cir"
    cheat.write_text((FIX / "toy.cir").read_text() + "\nVcheat x 0 12\n")
    assert tb.call("hs_circuit_acceptance", {"design": str(cheat), "scenarios": spec["scenarios"]})["ok"] is False
    assert tb.call("hs_circuit_acceptance", {"design": str(tmp_path / "none.cir"), "scenarios": []})["ok"] is False


def test_lint_blocks_world_model_shadowing_dot_commands_and_continuation_smuggling():
    text = (".subckt MPCB_3P_6A3 l1 l2 l3 t1 t2 t3 x1 x2\nR1 l1 t1 1m\n.ends\n"
            ".model FAKE D\n.ic v(a)=24\n.subckt TOP a b\nX1 a b\n+ NO_SUCH_CONT\n.ends\n")
    problems = ca.lint_design(text)
    assert any("redefines a world-model part" in p for p in problems)
    assert any("'.model' is not allowed" in p for p in problems)
    assert any("'.ic' is not allowed" in p for p in problems)
    assert any("NO_SUCH_CONT" in p for p in problems)


def test_check_reports_failing_bound_and_rejects_missing_comparator():
    data = ca.parse_raw_ascii(RAW)
    # v(a) is [0, 10, 20]: fails above=5 while passing below=25 -> measured must report failing min (0.0), not max (20.0)
    res = ca.check(data, {"vector": "v(a)", "from_s": 0, "to_s": 2, "above": 5, "below": 25})
    assert not res["ok"] and res["measured"] == 0.0
    missing = ca.check(data, {"vector": "v(a)", "at_s": 1.0})
    assert not missing["ok"] and "no comparator" in missing["why_failed"]


def test_a_library_diode_on_a_d_line_is_told_to_use_an_x_line():
    text = ".subckt T a b\nD1 a b DIODE_1N4007\n.ends\n"
    problems = ca.lint_design(text)
    assert any("XD1 a b DIODE_1N4007" in p for p in problems), problems
    assert ca.lint_design(".subckt T a b\nXD1 a b DIODE_1N4007\n.ends\n") == []


@pytest.mark.skipif(ca.ngspice_path() is None, reason="ngspice not installed")
def test_a_three_pole_main_breaker_carries_its_load_and_trips_on_one_overloaded_pole(tmp_path):
    # 220 V three-phase; a 24 V contactor feeds a 26 A balanced load through a 32 A breaker; the second breaker sees
    # 120 A (3.75 x) on one pole only and must trip within its thermal time (about 6.5 s), not at once
    d = tmp_path / "b.cir"
    d.write_text(".subckt PANEL l1 l2 l3 p24 v0 ok1 ok2 ok3 hv\n"
                 "Xm l1 l2 l3 a1 a2 a3 BREAKER_3P_32A\nXk p24 v0 a1 ok1 a2 ok2 a3 ok3 CONTACTOR_24VDC_12A\n"
                 "Xh l1 l2 l3 hv hb hc BREAKER_3P_32A\nRhb hb 0 1meg\nRhc hc 0 1meg\n.ends\n")
    bench = ["V1 l1 0 SIN(0 179.6 60 0 0 0)", "V2 l2 0 SIN(0 179.6 60 0 0 -120)", "V3 l3 0 SIN(0 179.6 60 0 0 120)",
             "Vc p24 0 PWL(0 0 0.1 0 0.101 24)", "Rv0 v0 0 1m"]
    bench += [f"Vo{k} ok{k} o{k} 0" for k in (1, 2, 3)] + [f"Ro{k} o{k} star 4.88" for k in (1, 2, 3)]
    bench += ["Rstar star 0 1meg", "Vhv hv hl 0", "Rhl hl 0 1.06", "XD l1 l2 l3 p24 0 ok1 ok2 ok3 hv PANEL"]
    out = ca.run(d, [{"name": "load", "tran": {"step": "0.2m", "stop": 9.0}, "bench": bench,
                      "expect": [{"vector": "i(vo1)", "from_s": 0.02, "to_s": 0.09, "abs_below": 0.5, "why": "coil off"},
                                 {"vector": "i(vo2)", "from_s": 8.0, "to_s": 9.0, "peak_above": 34, "why": "26 A held"},
                                 {"vector": "i(vhv)", "from_s": 3.0, "to_s": 3.5, "peak_above": 160, "why": "120 A still flows at 3 s"},
                                 {"vector": "i(vhv)", "from_s": 8.0, "to_s": 9.0, "abs_below": 0.5, "why": "tripped"}]}])
    assert out["ok"], out["problems"]


def test_an_85_degree_thermostat_holds_at_82_and_opens_at_90(tmp_path):
    d = tmp_path / "t.cir"
    d.write_text(".subckt T a b temp\nX1 a b temp TSW_NC_85C\n.ends\n")
    bench = ["Vs a 0 24", "Vt temp 0 PWL(0 0.6 0.05 0.82 0.5 0.82 0.501 0.90)", "Vo b bo 0", "Rl bo 0 100", "XD a b temp T"]
    out = ca.run(d, [{"name": "heat", "tran": {"step": "1m", "stop": 1.0}, "bench": bench,
                      "expect": [{"vector": "i(vo)", "from_s": 0.1, "to_s": 0.45, "above": 0.2, "why": "closed at 82"},
                                 {"vector": "i(vo)", "from_s": 0.6, "to_s": 1.0, "abs_below": 0.01, "why": "open at 90"}]}])
    assert out["ok"], out["problems"]


def test_the_parts_list_must_buy_every_world_part_the_panel_places():
    netlist = (".subckt P a b c\nXQ1 a b BREAKER_2P_10A\nXK1 c 0 a b CONTACTOR_24VDC_12A\n"
               "XK2 c 0 a b CONTACTOR_24VDC_12A\nXD1 0 c DIODE_1N4007\nXMINE a b MYBLOCK\nR1 a b 1k\n.ends\n")
    bom = [{"part": "breaker", "qty": 1, "model": "BREAKER_2P_10A"},
           {"part": "contactor", "qty": 1, "model": ["CONTACTOR_24VDC_12A"]},
           {"part": "diodes", "qty": 5, "model": "DIODE_1N4007"}]
    problems = ca.bom_covers_netlist(netlist, bom)
    assert problems == ["the panel places 2 x CONTACTOR_24VDC_12A but the parts list buys 1 (give each BOM line the "
                        "world model it fills in \"model\")"]   # the design's own MYBLOCK and the resistor are not asked for
    bom[1]["qty"] = 2
    assert ca.bom_covers_netlist(netlist, bom) == []
