"""Exact part-rating checks for capacitors and resistors wired directly across named rails.

A schematic netlist often carries a capacitor's rated voltage in its value or fields ("100uF 63V", "10u/25V",
"Voltage" = "50V") and a resistor's power rating in a "Power" field or its SMD footprint size (0402 = 62.5 mW,
0603 = 100 mW, ...). When the part sits directly across two rails (or a rail and ground) whose voltages are in the
net names, whether its rating is exceeded or closely approached needs no judgement:

* ``capacitor_voltage_exceeded`` / ``capacitor_voltage_margin``: a fitted capacitor (``C<n>``) across two rails
  (or a rail and ground) whose voltage difference exceeds its rated voltage (warning), or is above 80% of it (info).
* ``resistor_power_exceeded`` / ``resistor_power_margin``: a fitted resistor (``R<n>``) directly between two
  rails (or a rail and ground) whose dissipated power ``dV^2 / R`` exceeds its rated power (warning), or is above
  60% of it (info). ``0R`` links are skipped.

Only fitted parts whose rating can be read from the netlist are checked; each finding cites the part's two pins
with their nets, and gives the computed figure and the rating in the message.
"""
from __future__ import annotations

import re
from typing import Any

from .kicad_design_review import _kind
from .kicad_level_check import _rail

CAP_MARGIN = 0.80
RES_MARGIN = 0.60

# Standard thick-film chip resistor power ratings (W) by imperial package code.
FOOTPRINT_WATTS = {
    "0201": 0.05,
    "0402": 0.0625,
    "0603": 0.1,
    "0805": 0.125,
    "1206": 0.25,
    "1210": 0.5,
    "2010": 0.75,
    "2512": 1.0,
}
# Reject metric suffixes (e.g. R_0201_0603Metric is imperial 0201, not 0603).
_FP_SIZE = re.compile(r"(?<!\d)(" + "|".join(FOOTPRINT_WATTS) + r")(?!\d|_?Metric)", re.I)

_CAP_REF = re.compile(r"C\d+")
_RES_REF = re.compile(r"R\d+")
_VOLTAGE_FIELD = re.compile(r"volt|v_?max|v_?rat", re.I)
_POWER_FIELD = re.compile(r"^(power([\s_]?rating)?|rated[\s_]?power|wattage|p_?max)$", re.I)
_IGNORE_FIELDS = {
    "reference", "footprint", "datasheet", "dnp", "exclude_from_board", "exclude_from_bom",
    "exclude_from_sim", "ki_keywords", "ki_fp_filters", "sheetname", "sheetfile",
}

# Embedded decimal voltage like 6V3, or standard "<num> V" / "<num>kV" with token boundaries so MPNs like 1V106 do not match.
_VOLT_EMBED = re.compile(r"(?<![A-Za-z0-9.])(\d+)V(\d+)(?![A-Za-z0-9])", re.I)
_VOLT_UNIT = re.compile(r"(?<![A-Za-z0-9.])(\d+(?:\.\d+)?)\s*(k)?V(?:DC|AC)?(?![A-Za-z0-9])", re.I)
_BARE_NUM = re.compile(r"\d+(?:\.\d+)?")

_OHMS_MULT = {"r": 1.0, "k": 1e3, "m": 1e-3, "M": 1e6, "meg": 1e6}
_OHMS_LEAD_R = re.compile(r"^R(\d+)\s*(?:Ω|[Oo][Hh][Mm][Ss]?)?(?=$|[\s/,;()])", re.I)
_OHMS_EMBED = re.compile(r"^(\d+)([Mm][Ee][Gg]|[RrKkMm])(\d+)\s*(?:Ω|[Oo][Hh][Mm][Ss]?)?(?=$|[\s/,;()])")
_OHMS_PLAIN = re.compile(r"^(\d+(?:\.\d+)?)\s*([Mm][Ee][Gg]|[KkMRr]|mR|m)?\s*(?:Ω|[Oo][Hh][Mm][Ss]?)?(?=$|[\s/,;()])")

_PWR_FRAC = re.compile(r"^(\d+(?:\.\d+)?)\s*/\s*(\d+(?:\.\d+)?)\s*(m)?W?$", re.I)
_PWR_UNIT = re.compile(r"^(\d+(?:\.\d+)?)\s*(m)?W$", re.I)


def _parse_voltage(text: str, *, allow_bare: bool = False) -> float | None:
    s = str(text or "").strip()
    if not s:
        return None
    if m := _VOLT_EMBED.search(s):
        v = float(f"{m.group(1)}.{m.group(2)}")
        return v if v > 0 else None
    if m := _VOLT_UNIT.search(s):
        v = float(m.group(1)) * (1e3 if m.group(2) else 1.0)
        return v if v > 0 else None
    if allow_bare and _BARE_NUM.fullmatch(s):
        v = float(s)
        return v if v > 0 else None
    return None


def _cap_voltage(comp: dict[str, Any]) -> float | None:
    fields = comp.get("fields") or {}
    for key, val in fields.items():
        if _VOLTAGE_FIELD.search(key):
            v = _parse_voltage(str(val), allow_bare=True)
            if v is not None:
                return v
    v = _parse_voltage(str(comp.get("value", "")))
    if v is not None:
        return v
    for key, val in fields.items():
        if key.lower() in _IGNORE_FIELDS or key.lower() == "value":
            continue
        v = _parse_voltage(str(val))
        if v is not None:
            return v
    return None


def _res_ohms(value: str) -> float | None:
    s = str(value or "").strip()
    if not s:
        return None
    if m := _OHMS_LEAD_R.match(s):
        return float(f"0.{m.group(1)}")
    if m := _OHMS_EMBED.match(s):
        unit = "M" if m.group(2) == "M" else m.group(2).lower()
        return float(f"{m.group(1)}.{m.group(3)}") * _OHMS_MULT[unit]
    if m := _OHMS_PLAIN.match(s):
        num, raw_unit = m.group(1), m.group(2)
        # Bare leading-zero integers like "0402" are package codes, not resistances.
        if raw_unit is None and "." not in num and len(num) > 1 and num.startswith("0") and "Ω" not in m.group(0) and "ohm" not in m.group(0).lower():
            return None
        key = "M" if raw_unit == "M" else ("m" if raw_unit in ("m", "mR") else (raw_unit or "r").lower())
        return float(num) * _OHMS_MULT[key]
    return None


def _parse_power(text: str, *, allow_bare: bool = False) -> float | None:
    s = str(text or "").strip()
    if not s:
        return None
    if m := _PWR_FRAC.fullmatch(s):
        denom = float(m.group(2))
        if denom <= 0:
            return None
        w = (float(m.group(1)) / denom) * (1e-3 if m.group(3) else 1.0)
        return w if w > 0 else None
    if m := _PWR_UNIT.fullmatch(s):
        w = float(m.group(1)) * (1e-3 if m.group(2) else 1.0)
        return w if w > 0 else None
    if allow_bare and _BARE_NUM.fullmatch(s):
        w = float(s)
        return w if w > 0 else None
    return None


def _res_power(comp: dict[str, Any]) -> tuple[float | None, str | None]:
    fields = comp.get("fields") or {}
    for key, val in fields.items():
        if _POWER_FIELD.match(key.strip()):
            w = _parse_power(str(val), allow_bare=True)
            if w is not None:
                return w, f"{key} field"
    fp = str(comp.get("footprint") or fields.get("Footprint") or "")
    if m := _FP_SIZE.search(fp):
        code = m.group(1)
        return FOOTPRINT_WATTS[code], f"{code} footprint"
    return None, None


def _fmt_watts(w: float) -> str:
    return f"{w * 1e3:g} mW" if w < 1.0 else f"{w:g} W"


def _fmt_ohms(ohms: float) -> str:
    if ohms >= 1e6:
        return f"{ohms / 1e6:g} MOhm"
    if ohms >= 1e3:
        return f"{ohms / 1e3:g} kOhm"
    return f"{ohms:g} Ohm"


def _pin_order(pin: str) -> tuple[int, int | str]:
    return (0, int(pin)) if pin.isdigit() else (1, pin)


# A net is a supply here only when its whole name is a rail (+12V, 3V3, VCC_5V, GND). A node named after the rail it
# serves (Duet's /Power/12v_comp_cap, a compensation node) is not at that voltage.
_WHOLE_RAIL = re.compile(r"^[+-]?\d+V\d*$|^[+-]?\d+(\.\d+)?V$|^(V(CC|DD|IN|BUS|SYS)_?)?[+-]?\d+V\d*$", re.I)


def _supply(net: str) -> float | None:
    v = _rail(net)
    if v is None:
        return None
    return v if v == 0 or _WHOLE_RAIL.match(net.split("/")[-1]) else None


EXCEEDED = ("capacitor_voltage_exceeded", "resistor_power_exceeded")


def check(model: dict[str, Any]) -> list[dict[str, Any]]:
    comps, nets = model["components"], model["nets"]
    by_ref: dict[str, dict[str, str]] = {}
    for net, nodes in nets.items():
        for n in nodes:
            by_ref.setdefault(n["ref"], {})[n["pin"]] = net

    findings: list[dict[str, Any]] = []
    for ref, comp in comps.items():
        if comp.get("not_fitted"):
            continue
        pins = comp.get("pins") or []
        if pins and len(pins) != 2:
            continue
        wired = by_ref.get(ref, {})
        if len(wired) != 2:
            continue
        (p1, n1), (p2, n2) = sorted(wired.items(), key=lambda kv: _pin_order(kv[0]))
        if n1.lower().startswith("unconnected-(") or n2.lower().startswith("unconnected-("):
            continue
        v1, v2 = _supply(n1), _supply(n2)
        if v1 is None or v2 is None:
            continue
        # Only a part from a rail to ground has a known voltage across it. Between two rails the difference of their
        # nominal names says nothing: a 10 mOhm shunt from +VUSB to +5V3 carries millivolts, not the 0.3 V the names imply.
        if min(v1, v2) != 0:
            continue
        dv = abs(v1 - v2)
        if dv <= 0:
            continue
        conns = [{"ref": ref, "pin": p1, "net": n1}, {"ref": ref, "pin": p2, "net": n2}]
        val = comp.get("value", "")

        if _CAP_REF.fullmatch(ref):
            rated_v = _cap_voltage(comp)
            if rated_v is None:
                continue
            if dv > rated_v:
                findings.append({
                    "rule": "capacitor_voltage_exceeded", "severity": "warning", "confidence": "medium",
                    "title": f"{ref} ({val}) sees {dv:g} V across {n1}/{n2}, above its {rated_v:g} V rating",
                    "message": f"{ref} ({val}) is connected between {n1} ({v1:g} V) and {n2} ({v2:g} V) (pins {p1} and {p2}), "
                               f"putting {dv:g} V across a part rated for {rated_v:g} V.",
                    "why": "Operating a capacitor above its rated voltage risks dielectric breakdown, high leakage, or failure.",
                    "fix": "Use a capacitor with a higher voltage rating.",
                    "components": [ref], "connections": conns,
                    "basis": "rule check: rail voltages from net names; capacitor voltage rating from value or fields",
                })
            elif dv > CAP_MARGIN * rated_v:
                findings.append({
                    "rule": "capacitor_voltage_margin", "severity": "info", "confidence": "medium",
                    "title": f"{ref} ({val}) sees {dv:g} V across {n1}/{n2}, {dv / rated_v:.0%} of its {rated_v:g} V rating",
                    "message": f"{ref} ({val}) is connected between {n1} ({v1:g} V) and {n2} ({v2:g} V) (pins {p1} and {p2}), "
                               f"putting {dv:g} V across a part rated for {rated_v:g} V ({dv / rated_v:.0%}, above 80%).",
                    "why": "Capacitors (including MLCCs with DC bias derating and electrolytics for lifetime) are usually derated below 80% of rated voltage.",
                    "fix": "Consider a higher voltage rating for DC-bias and lifetime margin.",
                    "components": [ref], "connections": conns,
                    "basis": "rule check: rail voltages from net names; capacitor voltage rating from value or fields",
                })
        elif _RES_REF.fullmatch(ref) and _kind(comp, ref) == "resistor":
            ohms = _res_ohms(val)
            if ohms is None or ohms <= 0:
                continue
            rated_p, source = _res_power(comp)
            if rated_p is None or source is None:
                continue
            power = dv * dv / ohms
            if power > rated_p:
                findings.append({
                    "rule": "resistor_power_exceeded", "severity": "warning", "confidence": "medium",
                    "title": f"{ref} ({val}) dissipates {_fmt_watts(power)} across {n1}/{n2}, above its {_fmt_watts(rated_p)} rating",
                    "message": f"{ref} ({val}) is connected between {n1} ({v1:g} V) and {n2} ({v2:g} V) (pins {p1} and {p2}); "
                               f"at {dv:g} V across {_fmt_ohms(ohms)}, it dissipates {_fmt_watts(power)}, exceeding its {_fmt_watts(rated_p)} rating ({source}).",
                    "why": "Dissipating more than a resistor's rated power overheats the part and risks drift, board scorching, or failure.",
                    "fix": "Increase the resistance, use a larger package or higher-power resistor, or confirm the rail difference is not continuous.",
                    "components": [ref], "connections": conns,
                    "basis": "rule check: rail voltages from net names; resistance from value and power rating from field or footprint",
                })
            elif power > RES_MARGIN * rated_p:
                findings.append({
                    "rule": "resistor_power_margin", "severity": "info", "confidence": "medium",
                    "title": f"{ref} ({val}) dissipates {_fmt_watts(power)} across {n1}/{n2}, {power / rated_p:.0%} of its {_fmt_watts(rated_p)} rating",
                    "message": f"{ref} ({val}) is connected between {n1} ({v1:g} V) and {n2} ({v2:g} V) (pins {p1} and {p2}); "
                               f"at {dv:g} V across {_fmt_ohms(ohms)}, it dissipates {_fmt_watts(power)}, which is {power / rated_p:.0%} of its {_fmt_watts(rated_p)} rating ({source}, above 60%).",
                    "why": "Running a resistor above 60% of its rated power leaves little thermal margin at elevated ambient temperatures.",
                    "fix": "Consider a larger package or higher power rating for thermal margin.",
                    "components": [ref], "connections": conns,
                    "basis": "rule check: rail voltages from net names; resistance from value and power rating from field or footprint",
                })
    return findings
