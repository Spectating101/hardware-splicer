"""The IEC -> Delta ISPSoft (AS series) structured-text translation and its round trip back to IEC."""
from __future__ import annotations

import re
import shutil
from pathlib import Path

import pytest

from hardware_splicer import delta_st, plc_sim

PROG = """PROGRAM main
  VAR
    ok_in    AT %IX0.0 : BOOL;
    run_out  AT %QX0.1 : BOOL;
    raw      AT %IW0   : INT;
    vent     AT %QW2   : INT;
    setp     AT %MW3   : INT;  (* D20002 (latched) *)
    cmd      AT %MW0   : INT;
  END_VAR
  VAR
    t_ok     : TON;
    edge     : R_TRIG;
    p        : REAL;
    lim      : REAL;
  END_VAR
  (* scale; a comment with ; and (parentheses) *)
  p := (INT_TO_REAL(raw) - 200.0) / 80.0;
  lim := MIN(MAX(p, 0.0), 10.0);
  t_ok(IN := ok_in AND (p > 1.0), PT := T#1500ms);
  edge(CLK := ok_in);
  IF t_ok.Q OR edge.Q THEN
    vent := REAL_TO_INT(SQRT(lim) * 100.0);
  END_IF;
  run_out := t_ok.Q;
  p := p + 0.02;
END_PROGRAM
"""


def test_devices_follow_the_as_map_and_comment_registers():
    c = delta_st.convert(PROG, qw={"2": "D1014"})
    addr = {n: a for n, a, t, i in c.globals}
    assert addr == {"ok_in": "X0.0", "run_out": "Y0.1", "raw": "SR168", "vent": "D1014",
                    "setp": "D20002", "cmd": "D0"}


def test_unmapped_analog_channel_names_the_device_map():
    with pytest.raises(delta_st.DialectError, match="device_map"):
        delta_st.convert(PROG)


def test_body_uses_only_what_ispsoft_accepts():
    c = delta_st.convert(PROG, qw={"2": "D1014"})
    code = re.sub(r"\(\*.*?\*\)", "", c.body, flags=re.S)
    for gone in ("INT_TO_REAL", "REAL_TO_INT", "SQRT(", "MIN(", "MAX(", "T#", ".Q"):
        assert gone not in code
    assert "FLT(raw, " in code and "FSQR(" in code and re.search(r"\bINT\(hs_t\d+, hs_t\d+\);", code)
    assert "t_ok(IN := t_ok_in, PT := 15, TMR_IN := T0, Q => t_ok_q, ET => t_ok_et, ErrCode => dfb_err);" in code
    assert "edge(CLK := edge_clk, Q => edge_q);" in code
    assert "t_ok_in := ok_in AND (p > 1.0);" in code
    types = {n: t for n, t, i in c.locals}
    assert types["t_ok"] == "DFB_TON" and types["edge"] == "DFB_R_TRIG"
    assert "a comment with ; and (parentheses)" in c.body


def test_timer_off_the_100ms_grid_is_rounded_up_and_reported():
    c = delta_st.convert(PROG.replace("T#1500ms", "T#150ms"), qw={"2": "D1014"})
    assert "PT := 2," in c.body
    assert any("150 ms" in n and "200 ms" in n for n in c.notes)
    assert any("Constant Scan Cycle Time" in n for n in c.notes)


def test_call_in_a_condition_is_refused():
    bad = PROG.replace("IF t_ok.Q OR edge.Q THEN", "IF MAX(p, 1.0) > 2.0 THEN")
    with pytest.raises(delta_st.DialectError, match="condition"):
        delta_st.convert(bad, qw={"2": "D1014"})


def test_csv_classes_are_var():
    c = delta_st.convert(PROG, qw={"2": "D1014"})
    out = Path(__file__).parent / ".delta_st_tmp"
    try:
        delta_st.to_files(c, out)
        for f in ("globals.csv", "locals.csv"):
            rows = (out / f).read_bytes().decode().split("\r\n")
            assert rows[0] == "Class,Identifiers,Address,Type,Initial Value,Comment"
            assert all(r.startswith("VAR,") for r in rows[1:] if r)
    finally:
        shutil.rmtree(out, ignore_errors=True)


@pytest.mark.skipif(plc_sim.matiec() is None, reason="matiec not installed")
def test_roundtrip_compiles_with_matiec(tmp_path):
    full = PROG + "\nCONFIGURATION c\n  RESOURCE r ON PLC\n    TASK t(INTERVAL := T#20ms, PRIORITY := 0);\n" \
                  "    PROGRAM inst WITH t : main;\n  END_RESOURCE\nEND_CONFIGURATION\n"
    c = delta_st.convert(full, qw={"2": "D1014"})
    (tmp_path / "rt.st").write_text(delta_st.roundtrip(full, c))
    exe, problems = plc_sim.build(tmp_path / "rt.st")
    assert exe is not None, problems
