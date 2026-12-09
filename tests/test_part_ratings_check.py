"""Exact capacitor voltage and resistor power rating checks, and how the model read takes them in."""

from __future__ import annotations

import json

from hardware_splicer import kicad_model_review as kmr
from hardware_splicer import part_ratings_check as prc
from hardware_splicer.kicad_design_review import parse_netlist

TWO_PASSIVE_PINS = [("1", "~", "passive"), ("2", "~", "passive")]


def netlist(comps, nets, libparts=()):
    parts = []
    for entry in comps:
        ref, value, lib, part = entry[:4]
        footprint = entry[4] if len(entry) > 4 else ""
        fields = entry[5] if len(entry) > 5 else {}
        not_fitted = entry[6] if len(entry) > 6 else False
        fp = f'(footprint "{footprint}")' if footprint else ""
        flds = "".join(f'(field (name "{k}") "{v}")' for k, v in fields.items())
        dnp = '(property (name "dnp"))' if not_fitted else ""
        parts.append(
            f'(comp (ref "{ref}") (value "{value}") {fp} '
            f'(libsource (lib "{lib}") (part "{part}") (description ""))'
            f'{f"(fields {flds})" if flds else ""}{dnp})'
        )
    c = "".join(parts)
    lp = "".join(
        f'(libpart (lib "{lib}") (part "{part}") (pins '
        + "".join(f'(pin (num "{n}") (name "{nm}") (type "{t}"))' for n, nm, t in pins)
        + "))"
        for lib, part, pins in libparts
    )
    n = "".join(
        f'(net (code "{i}") (name "{name}") '
        + "".join(f'(node (ref "{r}") (pin "{p}") (pinfunction "{f}") (pintype "{t}"))' for r, p, f, t in nodes)
        + ")"
        for i, (name, nodes) in enumerate(nets)
    )
    return parse_netlist(f'(export (version "E") (components {c}) (libparts {lp}) (nets {n}))')


def cap_board(ref, value, rail, ground="GND", *, fields=None, not_fitted=False):
    return netlist(
        [(ref, value, "Device", "C", "Capacitor_SMD:C_0805_2012Metric", fields or {}, not_fitted)],
        [(rail, [(ref, "1", "", "passive")]), (ground, [(ref, "2", "", "passive")])],
        [("Device", "C", TWO_PASSIVE_PINS)],
    )


def res_board(ref, value, footprint, rail, ground="GND", *, fields=None, not_fitted=False):
    return netlist(
        [(ref, value, "Device", "R", footprint, fields or {}, not_fitted)],
        [(rail, [(ref, "1", "", "passive")]), (ground, [(ref, "2", "", "passive")])],
        [("Device", "R", TWO_PASSIVE_PINS)],
    )


def answer(findings):
    def ask(prompt):
        if "Look only at the power paths" in prompt:
            return {"ok": True, "content": json.dumps({"findings": []})}
        if prompt.startswith("Another engineer reviewed"):
            rows = [{"n": i, "verdict": "upheld", "reason": "as stated"} for i in range(1, 20)]
            return {"ok": True, "content": json.dumps({"verdicts": rows})}
        return {"ok": True, "model": "stand-in", "provider": "test", "content": json.dumps({"findings": findings})}
    return ask


def test_capacitor_over_voltage_is_exceeded():
    found = prc.check(cap_board("C1", "100uF 63V", "+80V"))
    assert [f["rule"] for f in found] == ["capacitor_voltage_exceeded"]
    f = found[0]
    assert f["severity"] == "warning" and f["components"] == ["C1"]
    assert f["connections"] == [{"ref": "C1", "pin": "1", "net": "+80V"}, {"ref": "C1", "pin": "2", "net": "GND"}]
    assert "80 V" in f["message"] and "63 V" in f["message"]


def test_capacitor_above_80_percent_is_margin():
    found = prc.check(cap_board("C1", "100uF 63V", "+57V"))
    assert [f["rule"] for f in found] == ["capacitor_voltage_margin"]
    assert found[0]["severity"] == "info"
    assert "57 V" in found[0]["message"] and "63 V" in found[0]["message"]


def test_capacitor_well_below_rating_or_without_voltage_gives_nothing():
    assert prc.check(cap_board("C1", "10u/25V", "+5V")) == []
    assert prc.check(cap_board("C2", "100nF", "+80V")) == []


def test_capacitor_rating_from_voltage_field_and_nothing_between_two_rails():
    found_field = prc.check(cap_board("C1", "10uF", "+60V", fields={"Voltage": "50V"}))
    assert [f["rule"] for f in found_field] == ["capacitor_voltage_exceeded"]
    assert "60 V" in found_field[0]["message"] and "50 V" in found_field[0]["message"]

    # Between two rails the nominal names do not give the voltage across the part, so nothing is claimed.
    assert prc.check(cap_board("C2", "10u/25V", "+12V", ground="-12V")) == []


def test_a_node_named_after_its_rail_is_not_that_rail_and_a_shunt_between_rails_is_skipped():
    # Duet 3 6HC: /Power/12v_comp_cap is a compensation node, not 12 V.
    assert prc.check(cap_board("C142", "2n2 10V", "/Power/12v_comp_cap")) == []


def test_resistor_power_exceeded_from_footprint():
    found = prc.check(res_board("R1", "1k", "Resistor_SMD:R_0402_1005Metric", "+12V"))
    assert [f["rule"] for f in found] == ["resistor_power_exceeded"]
    f = found[0]
    assert f["severity"] == "warning" and f["components"] == ["R1"]
    assert f["connections"] == [{"ref": "R1", "pin": "1", "net": "+12V"}, {"ref": "R1", "pin": "2", "net": "GND"}]
    assert "144 mW" in f["message"] and "62.5 mW" in f["message"]


def test_resistor_within_margin_gives_nothing_and_above_60_percent_gives_margin():
    assert prc.check(res_board("R1", "10k", "Resistor_SMD:R_0603_1608Metric", "+5V")) == []

    margin = prc.check(res_board("R2", "1k", "Resistor_SMD:R_0805_2012Metric", "+10V"))
    assert [f["rule"] for f in margin] == ["resistor_power_margin"]
    assert margin[0]["severity"] == "info"
    assert "100 mW" in margin[0]["message"] and "125 mW" in margin[0]["message"]


def test_resistor_value_notations_and_0201_metric_footprint():
    assert [f["rule"] for f in prc.check(res_board("R1", "4K7", "Resistor_SMD:R_0603_1608Metric", "+24V"))] == ["resistor_power_exceeded"]
    assert [f["rule"] for f in prc.check(res_board("R2", "1R5", "Resistor_SMD:R_1206_3216Metric", "+3V3"))] == ["resistor_power_exceeded"]
    # R_0201_0603Metric is imperial 0201 (50 mW), not 0603 (100 mW): 5^2 / 470 = 53.2 mW exceeds 50 mW.
    found_0201 = prc.check(res_board("R3", "470", "Resistor_SMD:R_0201_0603Metric", "+5V"))
    assert [f["rule"] for f in found_0201] == ["resistor_power_exceeded"]
    assert "50 mW" in found_0201[0]["message"]


def test_power_field_overrides_footprint():
    assert prc.check(res_board("R1", "1k", "Resistor_SMD:R_0402_1005Metric", "+12V", fields={"Power": "0.5W"})) == []

    found = prc.check(res_board("R2", "1k", "Resistor_SMD:R_1206_3216Metric", "+12V", fields={"Power": "1/8W"}))
    assert [f["rule"] for f in found] == ["resistor_power_exceeded"]
    assert "144 mW" in found[0]["message"] and "125 mW" in found[0]["message"]


def test_zero_ohm_link_and_not_fitted_parts_are_skipped():
    assert prc.check(res_board("R1", "0R", "Resistor_SMD:R_0402_1005Metric", "+12V")) == []
    assert prc.check(cap_board("C1", "100uF 63V", "+80V", not_fitted=True)) == []
    assert prc.check(res_board("R2", "1k", "Resistor_SMD:R_0402_1005Metric", "+12V", not_fitted=True)) == []


def test_model_review_adds_part_ratings_findings_and_respects_rules_flag():
    model = netlist(
        [("C1", "100uF 63V", "Device", "C", "Capacitor_SMD:C_0805_2012Metric"),
         ("R1", "1k", "Device", "R", "Resistor_SMD:R_0402_1005Metric")],
        [("+80V", [("C1", "1", "", "passive")]),
         ("+12V", [("R1", "1", "", "passive")]),
         ("GND", [("C1", "2", "", "passive"), ("R1", "2", "", "passive")])],
        [("Device", "C", TWO_PASSIVE_PINS), ("Device", "R", TWO_PASSIVE_PINS)],
    )
    res = kmr.review(model, ask=answer([]))
    assert [f["rule"] for f in res["findings"]] == ["capacitor_voltage_exceeded", "resistor_power_exceeded"]
    assert all(f["standing"] == "upheld" for f in res["findings"])
    assert kmr.review(model, ask=answer([]), rules=False)["findings"] == []

    said = [{"title": "C1 over-voltage", "defect": "C1 sees 80 V", "why": "63 V rating", "fix": "100 V cap",
             "confidence": "high", "connections": [{"ref": "C1", "pin": "1", "net": "+80V"}]}]
    agreed = kmr.review(model, ask=answer(said))
    assert [f["rule"] for f in agreed["findings"]] == ["model_read", "resistor_power_exceeded"]
    assert agreed["findings"][0]["rules_agree"] == ["capacitor_voltage_exceeded"]


def buck_board(*, l_ref="L1", sw_fn="SW", l_fields=None, u_fields=None, l_not_fitted=False):
    return netlist(
        [("U1", "TLV62569", "Regulator_Switching", "TLV62569DBV", "Package_TO_SOT_SMD:SOT-23-5", u_fields or {}),
         (l_ref, "2.2uH", "Device", "L", "Inductor_SMD:L_0402_1005Metric", l_fields or {}, l_not_fitted)],
        [("+5V", [("U1", "4", "VIN", "power_in")]),
         ("GND", [("U1", "2", "GND", "power_in")]),
         ("/SW", [("U1", "3", sw_fn, "power_out"), (l_ref, "1", "", "passive")]),
         ("+3V3", [(l_ref, "2", "", "passive")])],
        [("Regulator_Switching", "TLV62569DBV", [("2", "GND", "power_in"), ("3", sw_fn, "power_out"), ("4", "VIN", "power_in")]),
         ("Device", "L", TWO_PASSIVE_PINS)],
    )


def test_capacitor_rating_from_record_when_value_has_none():
    model = cap_board("C1", "100nF", "+80V")
    assert prc.check(model) == []
    records = {"C1": {"code": "C14663", "found": True, "params": {"Voltage Rating": "50V"}}}
    found = prc.check(model, records=records)
    assert [f["rule"] for f in found] == ["capacitor_voltage_exceeded"]
    assert found[0]["severity"] == "warning"
    assert "80 V" in found[0]["message"] and "50 V" in found[0]["message"]

    # Alternate LCSC voltage param names also work; value/field rating still wins when present.
    found_alt = prc.check(cap_board("C2", "1uF", "+30V"), records={"C2": {"found": True, "params": {"Rated Voltage": "25V"}}})
    assert [f["rule"] for f in found_alt] == ["capacitor_voltage_exceeded"]
    assert prc.check(cap_board("C3", "1uF 50V", "+30V"), records={"C3": {"found": True, "params": {"Voltage Rated": "25V"}}}) == []


def test_resistor_power_from_record_overrides_footprint():
    # 0402 footprint is 62.5 mW (exceeded at 144 mW), but the LCSC record is 0.25 W.
    small_fp = res_board("R1", "1k", "Resistor_SMD:R_0402_1005Metric", "+12V")
    assert [f["rule"] for f in prc.check(small_fp)] == ["resistor_power_exceeded"]
    assert prc.check(small_fp, records={"R1": {"found": True, "params": {"Power(Watts)": "0.25W"}}}) == []

    # 1206 footprint is 250 mW, overridden downward by a 1/16W (62.5 mW) or 0.1W record.
    large_fp = res_board("R2", "1k", "Resistor_SMD:R_1206_3216Metric", "+12V")
    assert prc.check(large_fp) == []
    found_frac = prc.check(large_fp, records={"R2": {"found": True, "params": {"Power(Watts)": "1/16W"}}})
    assert [f["rule"] for f in found_frac] == ["resistor_power_exceeded"]
    assert "62.5 mW" in found_frac[0]["message"]

    found_mw = prc.check(large_fp, records={"R2": {"found": True, "params": {"Power": "62.5mW"}}})
    assert [f["rule"] for f in found_mw] == ["resistor_power_exceeded"]
    found_dec = prc.check(large_fp, records={"R2": {"found": True, "params": {"Power": "0.1W"}}})
    assert [f["rule"] for f in found_dec] == ["resistor_power_exceeded"]
    assert "100 mW" in found_dec[0]["message"]


def test_inductor_current_below_regulator_rule():
    model = buck_board()
    records = {
        "L1": {"found": True, "params": {"Rated Current": "50mA"}},
        "U1": {"found": True, "params": {"Output Current": "2A"}},
    }
    found = prc.check(model, records=records)
    assert [f["rule"] for f in found] == ["inductor_current_below_regulator"]
    f = found[0]
    assert f["severity"] == "warning" and f["components"] == ["L1", "U1"]
    assert f["connections"] == [{"ref": "L1", "pin": "1", "net": "/SW"}, {"ref": "U1", "pin": "3", "net": "/SW"}]
    assert "L1" in f["message"] and "U1" in f["message"] and "/SW" in f["message"]
    assert "50 mA" in f["message"] and "2 A" in f["message"]

    # Uses the smaller of rated and saturation current when both are present.
    both_sat_smaller = {
        "L1": {"found": True, "params": {"Current Rating": "3A", "Saturation Current (Isat)": "1.2A"}},
        "U1": {"found": True, "params": {"Current - Output": "2A"}},
    }
    sat_found = prc.check(buck_board(sw_fn="lx"), records=both_sat_smaller)
    assert [x["rule"] for x in sat_found] == ["inductor_current_below_regulator"]
    assert "1.2 A" in sat_found[0]["message"]

    both_above = {
        "L1": {"found": True, "params": {"Rated Current": "2.5A", "Current - Saturation (Isat)": "3A"}},
        "U1": {"found": True, "params": {"Output Current(Max)": "2A"}},
    }
    assert prc.check(model, records=both_above) == []

    # Stays silent when regulator output current is missing, or for FB<n> ferrite beads.
    no_reg_current = {"L1": {"found": True, "params": {"Rated Current": "50mA"}}, "U1": {"found": True, "params": {}}}
    assert prc.check(model, records=no_reg_current) == []
    assert prc.check(buck_board(l_ref="FB1"), records={
        "FB1": {"found": True, "params": {"Rated Current": "50mA"}},
        "U1": {"found": True, "params": {"Output Current": "2A"}},
    }) == []


def test_records_for_fetches_only_fitted_parts_with_valid_codes_and_keeps_found():
    model = netlist(
        [("C1", "100nF", "Device", "C", "", {"LCSC": "C14663"}),
         ("R1", "1k", "Device", "R", "", {"LCSC Part": "C25905"}),
         ("R2", "10k", "Device", "R", "", {"JLCPCB": "C1"}),
         ("R3", "1k", "Device", "R", "", {"LCSC": "C99999"}, True),
         ("R4", "1k", "Device", "R", "", {"LCSC": "NOT_A_CODE"}),
         ("R5", "1k", "Device", "R", "", {})],
        [],
    )
    catalog = {
        "C14663": {"code": "C14663", "found": True, "params": {"Voltage Rating": "50V"}},
        "C25905": {"code": "C25905", "found": True, "params": {"Power(Watts)": "62.5mW"}},
        "C1": {"code": "C1", "found": False, "params": {}},
        "C99999": {"code": "C99999", "found": True, "params": {}},
    }
    seen = []

    def fake_fetch(code):
        seen.append(code)
        return catalog.get(code)

    got = prc.records_for(model, fake_fetch)
    assert set(got) == {"C1", "R1"}
    assert got["C1"]["code"] == "C14663" and got["R1"]["code"] == "C25905"
    assert "C99999" not in seen


def test_model_review_wires_parts_fetcher_and_defaults_to_no_lookup():
    model = buck_board(l_fields={"LCSC": "C100"}, u_fields={"LCSC": "C200"})
    catalog = {
        "C100": {"code": "C100", "found": True, "params": {"Rated Current": "50mA"}},
        "C200": {"code": "C200", "found": True, "params": {"Output Current": "2A"}},
    }
    assert kmr.review(model, ask=answer([]), parts=None)["findings"] == []

    res = kmr.review(model, ask=answer([]), parts=catalog.get)
    assert [f["rule"] for f in res["findings"]] == ["inductor_current_below_regulator"]
    assert res["findings"][0]["standing"] == "upheld"
