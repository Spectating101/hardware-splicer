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


def catalogue(by_number):
    """A stand-in for ``jlcparts_lookup.offline_fetcher``: no LCSC codes, records by exact part number."""
    def fetch(code):
        return None

    def by_part(number):
        params = by_number.get(number)
        return {"found": True, "mpn": number, "params": params, "matched_by": "part number",
                "source": "test list"} if params else None

    fetch.by_part = by_part
    return fetch


def chip_board(rail, value="TPA2005D1", pin=("6", "VDD", "power_in")):
    return netlist(
        [("U1", value, "Amp", "A"), ("D1", "B5819W", "Device", "D"), ("Q1", "DMN62D0UW", "Device", "Q"),
         ("Q2", "NOSUCHFET", "Device", "Q")],
        [(rail, [("U1", *pin), ("D1", "1", "K", "passive"), ("Q1", "3", "D", "passive"), ("Q2", "3", "D", "passive")]),
         ("GND", [("U1", "7", "GND", "power_in"), ("D1", "2", "A", "passive"), ("Q1", "2", "S", "passive"),
                  ("Q2", "2", "S", "passive")])],
        libparts=[("Device", "D", [("1", "K", "passive"), ("2", "A", "passive")])])


LIST = {"TPA2005D1": {"Supply Voltage": "5.5V"}, "B5819W": {"Reverse Voltage (Vr)": "40V"},
        "DMN62D0UW": {"Drain to Source Voltage": "60V"}}


def exceeded(model, fetch):
    return sorted(f["rule"] for f in prc.check(model, prc.records_for(model, fetch)) if f["rule"] in prc.EXCEEDED)


def test_catalogue_ratings_by_part_number_raise_supply_diode_and_transistor_findings():
    assert exceeded(chip_board("+5V"), catalogue(LIST)) == []
    assert exceeded(chip_board("+12V"), catalogue(LIST)) == ["supply_voltage_above_rated"]
    assert exceeded(chip_board("+48V"), catalogue(LIST)) == ["diode_reverse_voltage_exceeded", "supply_voltage_above_rated"]
    assert exceeded(chip_board("+72V"), catalogue(LIST)) == [
        "diode_reverse_voltage_exceeded", "supply_voltage_above_rated", "transistor_voltage_exceeded"]
    found = [f for f in prc.check(chip_board("+12V"), prc.records_for(chip_board("+12V"), catalogue(LIST)))
             if f["rule"] == "supply_voltage_above_rated"][0]
    assert "matched by part number" in found["message"] and "not the datasheet" in found["basis"]
    assert found["connections"] == [{"ref": "U1", "pin": "6", "net": "+12V"}]


def test_catalogue_ratings_need_a_record_a_supply_pin_and_a_rail_clearly_above():
    assert exceeded(chip_board("+12V"), catalogue({})) == []  # no record, nothing to compare
    assert prc.check(chip_board("+12V"), None) == []
    # a 5.5 V part on a rail named 5V5 is at its limit, not over it; an enable pin on a high rail is not a supply pin
    assert exceeded(chip_board("+5V5"), catalogue(LIST)) == []
    assert exceeded(chip_board("+12V", pin=("1", "EN", "input")), catalogue(LIST)) == []
    assert exceeded(chip_board("+12V", pin=("6", "VBUS", "power_in")), catalogue(LIST)) == []
    # a live LCSC fetcher has no by_part: parts without a code are left alone, as before
    assert prc.records_for(chip_board("+12V"), lambda code: None) == {}


def test_a_chip_with_two_supplies_is_not_judged_on_the_catalogue_single_figure():
    model = netlist(
        [("U1", "DRV8837", "Driver", "M")],
        [("+10V", [("U1", "1", "VM", "power_in")]), ("Net-(U1-VCC)", [("U1", "8", "VCC", "power_in")]),
         ("GND", [("U1", "4", "GND", "power_in")])])
    assert exceeded(model, catalogue({"DRV8837": {"Supply Voltage": "7V"}})) == []


def test_a_part_number_field_is_asked_before_the_value():
    model = netlist([("U1", "LM358", "Amp", "A", "", {"MPN": "LM358DR2G"})],
                    [("+5V", [("U1", "8", "V+", "power_in")]), ("GND", [("U1", "4", "V-", "power_in")])])
    asked = []
    fetch = catalogue({"LM358": {"Supply Voltage": "32V"}, "LM358DR2G": {"Supply Voltage": "32V"}})
    by_part = fetch.by_part
    fetch.by_part = lambda n: asked.append(n) or by_part(n)
    assert prc.records_for(model, fetch)["U1"]["mpn"] == "LM358DR2G" and asked == ["LM358DR2G"]


def test_negative_rail_to_ground_capacitor_and_resistor_ratings_are_checked():
    # Regression: min(v1, v2) != 0 previously dropped every negative-rail-to-GND component.
    cap_neg = cap_board("C1", "47uF 10V", "-12V")
    found_cap = prc.check(cap_neg)
    assert [f["rule"] for f in found_cap] == ["capacitor_voltage_exceeded"]
    assert "12 V" in found_cap[0]["message"] and "10 V" in found_cap[0]["message"]

    res_neg = res_board("R1", "1k", "Resistor_SMD:R_0402_1005Metric", "-12V")
    found_res = prc.check(res_neg)
    assert [f["rule"] for f in found_res] == ["resistor_power_exceeded"]
    assert "144 mW" in found_res[0]["message"]

    # Non-zero rail-to-rail parts stay skipped for voltage/power math.
    assert prc.check(cap_board("C2", "10uF 25V", "+12V", ground="-12V")) == []


def test_polarized_capacitor_reverse_polarity_on_positive_negative_and_bipolar_rails():
    def pol_cap(n1, n2, *, part="C_Polarized", fp="Capacitor_Tantalum_SMD:CP_EIA-3216-18_Kemet-A", value="10uF 25V"):
        return netlist(
            [("C1", value, "Device", part, fp)],
            [(n1, [("C1", "1", "", "passive")]), (n2, [("C1", "2", "", "passive")])],
            [("Device", part, TWO_PASSIVE_PINS)],
        )

    # Normal orientations produce no polarity finding (including negative rail where + is on GND and - on -12V).
    assert prc.check(pol_cap("+12V", "GND")) == []
    assert prc.check(pol_cap("GND", "-12V")) == []
    assert prc.check(pol_cap("+12V", "-12V")) == []

    # Reversed on positive rail (+ on GND, - on +12V).
    rev_pos = prc.check(pol_cap("GND", "+12V"))
    assert [f["rule"] for f in rev_pos] == ["capacitor_reverse_polarized"]
    assert "reverse-biasing it by 12 V" in rev_pos[0]["message"]

    # Reversed on negative rail (+ on -12V, - on GND) — classic MAX238 / dual-supply tantalum bug.
    rev_neg = prc.check(pol_cap("-12V", "GND"))
    assert [f["rule"] for f in rev_neg] == ["capacitor_reverse_polarized"]
    assert rev_neg[0]["rule"] in prc.EXCEEDED

    # Reversed across bipolar rails (+ on -12V, - on +12V).
    rev_bip = prc.check(pol_cap("-12V", "+12V"))
    assert [f["rule"] for f in rev_bip] == ["capacitor_reverse_polarized"]
    assert "24 V" in rev_bip[0]["message"]

    # Non-polarized MLCCs are never flagged as reversed.
    assert prc.check(pol_cap("GND", "+12V", part="C", fp="Capacitor_SMD:C_0805_2012Metric")) == []


# --- a surge diode in a parts list with no schematic: one that clamped at 49.9 V was to guard parts for 36 V, and passed on 24 Dec 2026 ---

def _vent(clamp=49.9, stands=(60, 75), **more):
    from hardware_splicer.part_ratings_check import surge_diodes

    said = lambda rail, v: {"rail": rail, "v_max": v, "basis": "data sheet"}  # noqa: E731
    return surge_diodes([{"part_number": "1.5KE36A", "item": "1.5KE36A TVS surge diode, one-way", **({"clamp": said("24V", clamp)} if clamp else {})},
                         *({"part_number": f"P{i}", "item": "driver", "rated": [said("24v", v), said("5V", 6)]} for i, v in enumerate(stands)), {"part_number": "R1", "item": "module with TVS protection"}, *more.get("extra", [])])


def test_a_surge_diode_must_clamp_below_what_the_weakest_part_on_its_rail_stands():
    assert _vent() == []
    assert _vent(stands=(60, 36)) == ["surge: 1.5KE36A: it lets the rail 24V rise to 49.9 V, and P1 on that rail stands 36 V: choose one that clamps below 36 V, or parts that stand more than 49.9 V"]
    assert _vent(clamp=60)[0].startswith("surge: 1.5KE36A: it lets the rail 24V rise to 60 V")  # equal is not below


def test_missing_figures_are_asked_for_and_none_is_guessed():
    asked = _vent(clamp=None)
    assert len(asked) == 1 and '"clamp": {"rail": "24V", "v_max": 49.9' in asked[0] and '"rated": {"rail": "24V"' in asked[0]
    assert "no line says what the parts on that rail stand" in _vent(stands=())[0] and '"rated"' in _vent(stands=())[0]
    assert "needs a rail, v_max in volts and a basis" in _vent(extra=[{"part_number": "Q", "item": "x", "rated": {"rail": "24V", "v_max": "40"}}])[0]
    from hardware_splicer.part_ratings_check import surge_diodes
    assert surge_diodes([{"part_number": "1N4742A", "item": "Zener diode 12 V"}, {"part_number": "M", "item": "Buck module with TVS"}]) == [] == surge_diodes(None)
