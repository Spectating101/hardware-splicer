"""Exact part-rating checks for capacitors and resistors across named rails, and inductors on switching-regulator switch nets.

A schematic netlist often carries a capacitor's rated voltage in its value or fields ("100uF 63V", "10u/25V",
"Voltage" = "50V") and a resistor's power rating in a "Power" field or its SMD footprint size (0402 = 62.5 mW,
0603 = 100 mW, ...). When distributor (LCSC) records are passed in, missing capacitor voltages and resistor power
ratings (preferred over the footprint size) are read from the record params, as are inductor and regulator currents:

* ``capacitor_voltage_exceeded`` / ``capacitor_voltage_margin``: a fitted capacitor (``C<n>``) across two rails
  (or a rail and ground) whose voltage difference exceeds its rated voltage (warning), or is above 80% of it (info).
* ``resistor_power_exceeded`` / ``resistor_power_margin``: a fitted resistor (``R<n>``) directly between two
  rails (or a rail and ground) whose dissipated power ``dV^2 / R`` exceeds its rated power (warning), or is above
  60% of it (info). ``0R`` links are skipped.
* ``inductor_current_below_regulator``: a fitted inductor (``L<n>`` only; ``FB<n>`` excluded) with a pin on a net
  that also holds a switching regulator's switch pin (``SW``, ``SW1``, ``SW2``, ``LX``, ``PH``, ``VSW``, ``SW_x``)
  whose LCSC rated/saturation current (smaller of the two when both are present) is below the regulator's LCSC
  output current (warning).

``surge_diodes`` asks the same of a parts list with no schematic: that a surge diode (TVS) clamps below what every part on its rail stands,
from the figures the designer declares and no others.

Only fitted parts whose rating can be read from the netlist or LCSC record are checked; each finding cites the
connections it rests on, and gives the computed or rated figures in the message.
"""
from __future__ import annotations

import re
from typing import Any, Callable

from .distributor_check import CODE, CODE_FIELDS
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
_IND_REF = re.compile(r"L\d+")
_SWITCH_PIN = re.compile(r"^(SW(?:\d+|_[A-Za-z0-9_]+)?|LX\d*|PH\d*|VSW\d*)$", re.I)
_VOLTAGE_FIELD = re.compile(r"volt|v_?max|v_?rat", re.I)
_POWER_FIELD = re.compile(r"^(power([\s_]?rating)?|rated[\s_]?power|wattage|p_?max)$", re.I)
_CAP_RECORD_PARAMS = ("Voltage Rating", "Voltage Rated", "Rated Voltage")
_RES_RECORD_PARAMS = ("Power(Watts)", "Power")
_IND_RATED_PARAMS = ("Rated Current", "Current Rating")
_IND_SAT_PARAMS = ("Saturation Current (Isat)", "Current - Saturation (Isat)")
_REG_CURRENT_PARAMS = ("Output Current", "Current - Output", "Output Current(Max)")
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
_PWR_FRAC_SEARCH = re.compile(r"(?<![A-Za-z0-9.])(\d+(?:\.\d+)?)\s*/\s*(\d+(?:\.\d+)?)\s*(m)?W(?![A-Za-z0-9])", re.I)
_PWR_UNIT_SEARCH = re.compile(r"(?<![A-Za-z0-9.])(\d+(?:\.\d+)?)\s*(m)?W(?![A-Za-z0-9])", re.I)
_CURR_UNIT = re.compile(r"(?<![A-Za-z0-9.])(\d+(?:\.\d+)?)\s*(m|u|µ|μ)?A(?![A-Za-z0-9])", re.I)


def _record_params(record: dict[str, Any] | None) -> dict[str, Any]:
    if not isinstance(record, dict) or record.get("found") is False:
        return {}
    params = record.get("params")
    return params if isinstance(params, dict) else {}


def _first_parsed(params: dict[str, Any], names: tuple[str, ...], parser: Callable[..., float | None]) -> float | None:
    lowered = {str(k).strip().lower(): v for k, v in params.items()}
    for name in names:
        raw = params[name] if name in params else lowered.get(name.lower())
        if raw not in (None, ""):
            parsed = parser(str(raw), allow_bare=True)
            if parsed is not None:
                return parsed
    return None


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


def _cap_voltage(comp: dict[str, Any], record: dict[str, Any] | None = None) -> float | None:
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
    return _first_parsed(_record_params(record), _CAP_RECORD_PARAMS, _parse_voltage)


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
    if m := _PWR_FRAC.fullmatch(s) or _PWR_FRAC_SEARCH.search(s):
        denom = float(m.group(2))
        if denom <= 0:
            return None
        w = (float(m.group(1)) / denom) * (1e-3 if m.group(3) else 1.0)
        return w if w > 0 else None
    if m := _PWR_UNIT.fullmatch(s) or _PWR_UNIT_SEARCH.search(s):
        w = float(m.group(1)) * (1e-3 if m.group(2) else 1.0)
        return w if w > 0 else None
    if allow_bare and _BARE_NUM.fullmatch(s):
        w = float(s)
        return w if w > 0 else None
    return None


def _res_power(comp: dict[str, Any], record: dict[str, Any] | None = None) -> tuple[float | None, str | None]:
    fields = comp.get("fields") or {}
    for key, val in fields.items():
        if _POWER_FIELD.match(key.strip()):
            w = _parse_power(str(val), allow_bare=True)
            if w is not None:
                return w, f"{key} field"
    # LCSC's measured/listed wattage is more specific than a generic imperial footprint assumption.
    w = _first_parsed(_record_params(record), _RES_RECORD_PARAMS, _parse_power)
    if w is not None:
        return w, "LCSC record"
    fp = str(comp.get("footprint") or fields.get("Footprint") or "")
    if m := _FP_SIZE.search(fp):
        code = m.group(1)
        return FOOTPRINT_WATTS[code], f"{code} footprint"
    return None, None


def _parse_current(text: str, *, allow_bare: bool = False) -> float | None:
    s = str(text or "").strip()
    if not s:
        return None
    if m := _CURR_UNIT.search(s):
        prefix = (m.group(2) or "").lower()
        mult = 1e-3 if prefix == "m" else (1e-6 if prefix in ("u", "µ", "μ") else 1.0)
        a = float(m.group(1)) * mult
        return a if a > 0 else None
    if allow_bare and _BARE_NUM.fullmatch(s):
        a = float(s)
        return a if a > 0 else None
    return None


def _inductor_current(record: dict[str, Any] | None) -> float | None:
    params = _record_params(record)
    rated = _first_parsed(params, _IND_RATED_PARAMS, _parse_current)
    sat = _first_parsed(params, _IND_SAT_PARAMS, _parse_current)
    # Whichever limit (thermal rated or saturation) is lower bounds usable switch current.
    vals = [v for v in (rated, sat) if v is not None]
    return min(vals) if vals else None


def _regulator_current(record: dict[str, Any] | None) -> float | None:
    return _first_parsed(_record_params(record), _REG_CURRENT_PARAMS, _parse_current)


def _fmt_amps(a: float) -> str:
    return f"{a * 1e3:g} mA" if a < 1.0 else f"{a:g} A"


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


EXCEEDED = ("capacitor_voltage_exceeded", "capacitor_reverse_polarized", "resistor_power_exceeded",
            "inductor_current_below_regulator", "supply_voltage_above_rated",
            "diode_reverse_voltage_exceeded", "transistor_voltage_exceeded")

_POLARIZED_CAP_SYM = re.compile(
    r"(?:^|[:_\s])(?:C_Polarized\w*|CP\d?_Small|CP\d?(?:_US)?|C_Electrolytic\w*|C_Tantalum\w*)(?:$|[:_\s])",
    re.I,
)
_POLARIZED_CAP_FP = re.compile(r"(?:^|[:_])(?:CP_|C_Tantalum|C_Radial|C_Axial|Tantalum|Electrolytic)", re.I)


def _polarized_cap_pins(comp: dict[str, Any], wired: dict[str, str]) -> tuple[str, str] | None:
    """Return ``(pos_pin, neg_pin)`` for a clearly polarized 2-pin capacitor, else ``None``."""
    pins = comp.get("pins") or []
    sym_text = f"{comp.get('lib', '')}:{comp.get('part', '')} {comp.get('description', '')}"
    fp_text = str(comp.get("footprint") or (comp.get("fields") or {}).get("Footprint") or "")
    by_name = {str(p.get("name", "")).strip().upper(): str(p.get("num", "")) for p in pins}
    pos = by_name.get("+") or by_name.get("POS") or by_name.get("ANODE")
    neg = by_name.get("-") or by_name.get("NEG") or by_name.get("CATHODE")
    if pos and neg and pos in wired and neg in wired:
        return pos, neg
    if (_POLARIZED_CAP_SYM.search(sym_text) or _POLARIZED_CAP_FP.search(fp_text)) and {"1", "2"} <= set(wired):
        # Standard KiCad polarized capacitor symbols (Device:C_Polarized, CP, CP1) assign pin 1 = '+', pin 2 = '-'.
        return "1", "2"
    return None
_NAMED_PART_REF = re.compile(r"(?:U|IC|Q|D|L)\d+")
_PART_NUMBER_FIELDS = re.compile(r"^(mpn|mfr[ ._#-]*(part|p/?n|no)\w*|manf#|part[ _-]*(number|no)|manufacturer[ _]*part\w*)[ .:#]*$", re.I)
_DIODE_REF = re.compile(r"D\d+")
_TRANSISTOR_REF = re.compile(r"Q\d+")
_IC_REF = re.compile(r"(?:U|IC)\d+")
_SUPPLY_PIN = re.compile(r"^(?:[ADP]?V(?:CC|DD)\w{0,4}|VIN\d?|V\+|VS|VM|IN)$", re.I)
_SUPPLY_PARAMS = ("Supply Voltage", "Operating Voltage", "Input Voltage", "Voltage - Input(DC)", "Voltage - Supply")
_DIODE_PARAMS = ("Reverse Voltage (Vr)", "Reverse Stand-Off Voltage (VRWM)", "Voltage - DC Reverse(Vr)")
_TRANSISTOR_PARAMS = ("Drain to Source Voltage", "Drain Source Voltage (Vdss)", "Collector-Emitter Voltage (VCEO)",
                      "Collector - Emitter Voltage VCEO", "Collector-Emitter Breakdown Voltage (VCES)")
SUPPLY_TOLERANCE = 1.05  # a rail named 5 V on a part listed to 5 V is not a finding


def records_for(model: dict[str, Any], fetch: Callable[[str], dict[str, Any] | None]) -> dict[str, dict[str, Any]]:
    """Fetch distributor records for fitted parts whose fields hold a valid LCSC code, keeping only found records."""
    out: dict[str, dict[str, Any]] = {}
    for ref, comp in model["components"].items():
        if comp.get("not_fitted"):
            continue
        fields = comp.get("fields") or {}
        code = next(
            (str(v or "").strip() for k, v in fields.items()
             if CODE_FIELDS.match(str(k).strip()) and CODE.match(str(v or "").strip())),
            None,
        )
        if code is None:
            # a catalogue held on disk can also be asked by exact part number (``jlcparts_lookup.offline_fetcher``)
            by_part = getattr(fetch, "by_part", None)
            if by_part is None or not _NAMED_PART_REF.fullmatch(ref):
                continue
            # a part-number field says more than the value, which is often the family name ("LM358")
            names = [v for k, v in fields.items() if _PART_NUMBER_FIELDS.match(str(k).strip())] + [comp.get("value")]
            record = next((r for r in (by_part(str(n)) for n in names if n) if r), None)
            if record and record.get("found"):
                out[ref] = record
            continue
        record = fetch(code)
        if record and record.get("found"):
            out[ref] = record
    return out


def _pin_function(node: dict[str, str], comp: dict[str, Any]) -> str:
    fn = str(node.get("function") or "").strip()
    if fn:
        return fn
    pin = str(node.get("pin") or "")
    for p in comp.get("pins") or []:
        if str(p.get("num") or "") == pin:
            return str(p.get("name") or "").strip()
    return ""


def _inductor_findings(comps: dict[str, Any], nets: dict[str, list[dict[str, str]]],
                       records: dict[str, dict[str, Any]] | None) -> list[dict[str, Any]]:
    """Report fitted L<n> inductors whose rated/saturation current is below a switching regulator's output current on the same switch net."""
    if not records:
        return []
    findings: list[dict[str, Any]] = []
    seen: set[tuple[str, str, str]] = set()
    for net, nodes in nets.items():
        if len(nodes) < 2 or net.lower().startswith("unconnected-("):
            continue
        inductors = [
            n for n in nodes
            if _IND_REF.fullmatch(n["ref"]) and n["ref"] in comps and not comps[n["ref"]].get("not_fitted")
        ]
        if not inductors:
            continue
        regulators = [
            (n, fn) for n in nodes
            if n["ref"] in comps and not comps[n["ref"]].get("not_fitted")
            and not _IND_REF.fullmatch(n["ref"])
            and _SWITCH_PIN.match(fn := _pin_function(n, comps[n["ref"]]))
        ]
        if not regulators:
            continue
        for ind_node in inductors:
            ind_ref = ind_node["ref"]
            ind_i = _inductor_current(records.get(ind_ref))
            if ind_i is None:
                continue
            ind_val = comps[ind_ref].get("value", "")
            for reg_node, reg_fn in regulators:
                reg_ref = reg_node["ref"]
                key = (ind_ref, reg_ref, net)
                if key in seen:
                    continue
                reg_i = _regulator_current(records.get(reg_ref))
                if reg_i is None or ind_i >= reg_i:
                    continue
                seen.add(key)
                reg_val = comps[reg_ref].get("value", "")
                findings.append({
                    "rule": "inductor_current_below_regulator", "severity": "warning", "confidence": "medium",
                    "title": f"{ind_ref} ({ind_val}) rated {_fmt_amps(ind_i)} on {net}, below {reg_ref} ({reg_val}) {_fmt_amps(reg_i)} output",
                    "message": f"{ind_ref} ({ind_val}) pin {ind_node['pin']} is on switch net {net} with {reg_ref} ({reg_val}) "
                               f"pin {reg_node['pin']} ({reg_fn}); {ind_ref} is rated for {_fmt_amps(ind_i)}, below "
                               f"{reg_ref}'s {_fmt_amps(reg_i)} output current.",
                    "why": "An inductor whose rated or saturation current is below the switching regulator's output current saturates or overheats under load.",
                    "fix": "Use an inductor whose rated and saturation currents exceed the regulator's peak switch current.",
                    "components": [ind_ref, reg_ref],
                    "connections": [
                        {"ref": ind_ref, "pin": ind_node["pin"], "net": net},
                        {"ref": reg_ref, "pin": reg_node["pin"], "net": net},
                    ],
                    "basis": "rule check: inductor and switching regulator ratings from LCSC records; switch net from KiCad pin functions",
                })
    return findings


def _how_known(record: dict[str, Any]) -> str:
    return (f"{record.get('mpn') or 'the part'} in {record.get('source') or 'the distributor record'}, "
            f"matched by {record.get('matched_by') or 'LCSC code'}")


def _largest(params: dict[str, Any], names: tuple[str, ...]) -> float | None:
    found = [v for v in (_first_parsed(params, (n,), _parse_voltage) for n in names) if v is not None]
    return max(found) if found else None


def _semiconductor_findings(comps: dict[str, Any], nets: dict[str, list[dict[str, str]]],
                            records: dict[str, dict[str, Any]] | None) -> list[dict[str, Any]]:
    """A chip's supply pin on a rail above the part's listed supply voltage, and a transistor with a rail above its
    listed drain-source or collector-emitter voltage. Only whole named rails count, and only parts with a record."""
    if not records:
        return []
    pins: dict[str, list[tuple[dict[str, str], str, float]]] = {}
    supplies: dict[str, set[tuple[str, str]]] = {}
    for net, nodes in nets.items():
        volts = _supply(net)
        if volts != 0:
            for node in nodes:
                if node.get("type") == "power_in" and node["ref"] in records:
                    supplies.setdefault(node["ref"], set()).add((_pin_function(node, comps.get(node["ref"], {})).upper(), net))
        if volts is None or volts <= 0:
            continue
        for node in nodes:
            if node["ref"] in records and not comps.get(node["ref"], {}).get("not_fitted"):
                pins.setdefault(node["ref"], []).append((node, net, volts))
    findings: list[dict[str, Any]] = []
    for ref, on_rails in pins.items():
        comp, record = comps[ref], records[ref]
        params = _record_params(record)
        val = comp.get("value", "")
        if _IC_REF.fullmatch(ref):
            limit = _largest(params, _SUPPLY_PARAMS)
            if limit is None:
                continue
            # The catalogue gives one supply figure per part. On a chip with several supplies (a core and an I/O rail,
            # a logic and a motor supply) that figure belongs to one of them and says nothing about the others, so only
            # a chip whose supply pins all share one name and one net is judged (every supply pin counts, on a
            # named rail or not).
            if len(supplies.get(ref, ())) != 1:
                continue
            for node, net, volts in on_rails:
                fn = _pin_function(node, comp)
                if node.get("type") != "power_in" or not _SUPPLY_PIN.match(fn) or volts <= limit * SUPPLY_TOLERANCE:
                    continue
                findings.append({
                    "rule": "supply_voltage_above_rated", "severity": "warning", "confidence": "medium",
                    "title": f"{ref} ({val}) supply pin {fn} is on {net} ({volts:g} V), above the part's listed {limit:g} V",
                    "message": f"{ref} ({val}) pin {node['pin']} ({fn}) is on {net} ({volts:g} V). The catalogue lists "
                               f"{limit:g} V as the highest supply or input voltage for {_how_known(record)}.",
                    "why": "A supply above the part's operating range can destroy it or make it misbehave.",
                    "fix": "Check the part number and the datasheet's supply range; power the part from a lower rail or fit a part rated for this one.",
                    "components": [ref], "connections": [{"ref": ref, "pin": node["pin"], "net": net}],
                    "basis": "rule check: rail voltage from the net name; supply rating from the parts catalogue (a listed figure, not the datasheet)",
                })
        elif _TRANSISTOR_REF.fullmatch(ref):
            limit = _largest(params, _TRANSISTOR_PARAMS)
            node, net, volts = max(on_rails, key=lambda t: t[2])
            if limit is None or volts <= limit:
                continue
            findings.append({
                "rule": "transistor_voltage_exceeded", "severity": "warning", "confidence": "medium",
                "title": f"{ref} ({val}) is on {net} ({volts:g} V), above its listed {limit:g} V rating",
                "message": f"{ref} ({val}) pin {node['pin']} is on {net} ({volts:g} V). The catalogue lists {limit:g} V as "
                           f"the drain-source or collector-emitter voltage for {_how_known(record)}.",
                "why": "A transistor that blocks more than its rated voltage breaks down.",
                "fix": "Check the part number; fit a transistor rated above the rail with margin.",
                "components": [ref], "connections": [{"ref": ref, "pin": node["pin"], "net": net}],
                "basis": "rule check: rail voltage from the net name; voltage rating from the parts catalogue (a listed figure, not the datasheet)",
            })
    return findings


def check(model: dict[str, Any], records: dict[str, dict[str, Any]] | None = None) -> list[dict[str, Any]]:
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
        conns = [{"ref": ref, "pin": p1, "net": n1}, {"ref": ref, "pin": p2, "net": n2}]
        val = comp.get("value", "")
        rec = records.get(ref) if records else None
        # Polarized capacitors whose '+' terminal sits below their '-' terminal across known rails (including negative
        # rails such as GND / -12V, or bipolar +12V / -12V) are reverse-biased regardless of voltage rating.
        if _CAP_REF.fullmatch(ref):
            pol = _polarized_cap_pins(comp, wired)
            if pol is not None:
                p_pos, p_neg = pol
                n_pos, n_neg = wired[p_pos], wired[p_neg]
                v_pos, v_neg = _supply(n_pos), _supply(n_neg)
                if (v_pos is not None and v_neg is not None and (v_neg - v_pos) >= 1.0
                        and (v_pos == 0 or v_neg == 0 or (v_pos < 0 < v_neg))):
                    findings.append({
                        "rule": "capacitor_reverse_polarized", "severity": "warning", "confidence": "high",
                        "title": f"{ref} ({val}) is reverse-polarized: + pin {p_pos} on {n_pos} ({v_pos:g} V), - pin {p_neg} on {n_neg} ({v_neg:g} V)",
                        "message": f"{ref} ({val}) is a polarized capacitor with its positive terminal (pin {p_pos}) on {n_pos} ({v_pos:g} V) "
                                   f"and its negative terminal (pin {p_neg}) on {n_neg} ({v_neg:g} V), reverse-biasing it by {v_neg - v_pos:g} V.",
                        "why": "Reverse-biasing an electrolytic or tantalum capacitor causes high leakage, overheating, shorting, or venting.",
                        "fix": "Flip the capacitor so its positive terminal connects to the higher-voltage rail (e.g. GND on a negative rail).",
                        "components": [ref],
                        "connections": [{"ref": ref, "pin": p_pos, "net": n_pos}, {"ref": ref, "pin": p_neg, "net": n_neg}],
                        "basis": "rule check: polarized capacitor symbol/footprint polarity and rail voltages from net names",
                    })
        # Only a part from a rail (positive or negative) to ground has a known voltage across it for rating math.
        # Between two non-zero rails the difference of nominal names says nothing (e.g. a shunt from +VUSB to +5V3).
        if v1 != 0 and v2 != 0:
            continue
        dv = abs(v1 - v2)
        if dv <= 0:
            continue

        if _DIODE_REF.fullmatch(ref):
            rated_v = _largest(_record_params(rec), _DIODE_PARAMS)
            if rated_v is not None and dv > rated_v:
                findings.append({
                    "rule": "diode_reverse_voltage_exceeded", "severity": "warning", "confidence": "medium",
                    "title": f"{ref} ({val}) sits across {dv:g} V ({n1}/{n2}), above its listed {rated_v:g} V",
                    "message": f"{ref} ({val}) is connected between {n1} ({v1:g} V) and {n2} ({v2:g} V) (pins {p1} and {p2}). "
                               f"The catalogue lists {rated_v:g} V as the reverse or stand-off voltage for {_how_known(rec)}.",
                    "why": "A diode across more than its reverse rating breaks down; a protection diode whose stand-off "
                           "voltage is below the rail conducts all the time.",
                    "fix": "Check the part number; fit a diode whose reverse or stand-off voltage is above the rail.",
                    "components": [ref], "connections": conns,
                    "basis": "rule check: rail voltages from net names; diode rating from the parts catalogue (a listed figure, not the datasheet)",
                })
        elif _CAP_REF.fullmatch(ref):
            rated_v = _cap_voltage(comp, rec)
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
                    "basis": "rule check: rail voltages from net names; capacitor voltage rating from value, fields, or LCSC record",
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
                    "basis": "rule check: rail voltages from net names; capacitor voltage rating from value, fields, or LCSC record",
                })
        elif _RES_REF.fullmatch(ref) and _kind(comp, ref) == "resistor":
            ohms = _res_ohms(val)
            if ohms is None or ohms <= 0:
                continue
            rated_p, source = _res_power(comp, rec)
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
                    "basis": "rule check: rail voltages from net names; resistance from value and power rating from field, LCSC record, or footprint",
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
                    "basis": "rule check: rail voltages from net names; resistance from value and power rating from field, LCSC record, or footprint",
                })
    findings.extend(_inductor_findings(comps, nets, records))
    findings.extend(_semiconductor_findings(comps, nets, records))
    return findings


_TVS = re.compile(r"\bTVS\b|\btransient[- ]voltage[- ]suppress\w*|\bsurge (?:diode|suppress\w*)", re.I)
_CLAMP = '"clamp": {"rail": "24V", "v_max": 49.9, "basis": "data sheet: greatest clamping voltage at its peak pulse current"}'
_RATED = '"rated": {"rail": "24V", "v_max": 36, "basis": "data sheet: absolute maximum supply voltage"}'


def _declared(line: dict[str, Any], key: str) -> tuple[list[tuple[str, float]], list[str]]:
    """([(rail, volts)], what is wrong with them) under ``clamp`` or ``rated`` of a parts-list line; one entry, or a list for a part on several rails."""
    rows, wrong, out = line.get(key), [], []
    for row in rows if isinstance(rows, list) else [] if rows is None else [rows]:
        v = row.get("v_max") if isinstance(row, dict) else None
        if not isinstance(v, (int, float)) or isinstance(v, bool) or not v > 0 or not str(row.get("rail") or "").strip() or not str(row.get("basis") or "").strip():
            wrong.append(f"{line.get('part_number') or line.get('item')}: {key} needs a rail, v_max in volts and a basis, as in {_CLAMP if key == 'clamp' else _RATED}")
        else:
            out.append((str(row["rail"]).strip(), float(v)))
    return out, wrong


def surge_diodes(bom: Any) -> list[str]:
    """A surge diode lets the rail rise to its clamping voltage before it holds it; a part on that rail that stands less is not protected by it. Judged only
    from ``clamp`` on the diode's line and ``rated`` on the lines of what is on the rail; where these are missing, says what to write."""
    out: list[str] = []
    stands: dict[str, list[tuple[float, str]]] = {}
    lines = [b for b in bom if isinstance(b, dict)] if isinstance(bom, list) else []
    for b in lines:
        rows, wrong = _declared(b, "rated")
        out += wrong
        for rail, v in rows:
            stands.setdefault(rail.lower(), []).append((v, str(b.get("part_number") or b.get("item"))))
    for b in lines:
        name = str(b.get("part_number") or b.get("item"))
        what = re.split(r"[,(;:]|\s(?:with|for|and)\s", str(b.get("item") or b.get("part") or b.get("description") or ""), maxsplit=1)[0]
        clamps, wrong = _declared(b, "clamp")
        out += wrong
        if not clamps and not wrong and _TVS.search(what):
            out.append(f"{name}: a surge diode protects only what stands more than it clamps at, and the parts list does not say what that is. Write on its line {_CLAMP}, with its own rail and figures, "
                       f"and on the line of every part joined to that rail {_RATED}")
        for rail, v in clamps:
            low = min(stands.get(rail.lower()) or [], default=None)
            if low is None:
                out.append(f"{name}: it clamps the rail {rail} at {v:g} V, and no line says what the parts on that rail stand. Write on the line of every part joined to it {_RATED.replace('24V', rail)}, with its own figures")
            elif v >= low[0]:
                out.append(f"{name}: it lets the rail {rail} rise to {v:g} V, and {low[1]} on that rail stands {low[0]:g} V: choose one that clamps below {low[0]:g} V, or parts that stand more than {v:g} V")
    return [f"surge: {q}" for q in out]
