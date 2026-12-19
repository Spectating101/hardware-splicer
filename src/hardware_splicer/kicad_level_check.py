"""Exact checks a model reading the netlist misses on one board and catches on the next.

On the fourth blind board set (8 December 2026) the model read flagged a 3.3 V output driving a 5 V logic input on one
board and missed the same mistake on two others; it flagged an FT231X's unpowered VCCIO but not its open 3V3OUT. These
mistakes need no judgement to find, only each part's supply rail and its pin types, so HS finds them by rule and hands
them to the same checks as the model's findings (board check, evidence settling):

* ``logic_input_high_unreachable``: a CMOS logic part (74HC, 74LVC, 74AHC, 74AC, CD4000) on a 4.5 V or higher supply whose input
  is driven, directly or through series passives, by a part on a 3.6 V or lower supply. Its input-high threshold is 0.7 x VCC
  (3.15 V at 4.5 V, 3.5 V at 5 V), which a 3.3 V output cannot be relied on to reach. TTL-input families (HCT, AHCT, ACT, LVT)
  are exempt.
* ``input_overdriven``: an output on a 4.5 V or higher supply that reaches, directly or through series passives, the input of an
  IC on a 3.6 V or lower supply. A CMOS input's absolute maximum is typically its own supply + 0.3 V; parts whose inputs are
  rated 5 V tolerant (74LVC, 74AHC, 74LVT and others listed in ``TOLERANT``) are exempt.
* ``input_left_open``: an input with nothing on it, of a part with no internal pulls: CMOS logic (74xx, 4000 series) or a
  6502-, 6800- or Z80-family CPU or peripheral. A no-connect mark does not tie it.
* ``supply_pin_marked_no_connect``: an I/O supply pin (VCCIO, VDDIO, IOVDD) marked no-connect.
* ``regulator_output_open``: an IC's internal regulator output (a power-output pin such as 3V3OUT, VREGOUT, VCAP) with nothing on it.
  Such outputs need their datasheet's capacitor to be stable.

A part's supply is read from its power-input pins whose nets are named after a rail (+5V, 3V3, VCC_3V3): a part with one
such voltage has it; a part with several uses its I/O supply pin (VCCIO, VDDIO, VIO) if it has one, and is skipped
otherwise. Pins of connectors and modules are skipped: their supply is not in the netlist. Each finding cites the
connections it rests on, as the model's do, and claims nothing beyond them: whether the board is harmed is settled from
the parts' datasheets afterwards. A bus transceiver whose DIR pin is tied to a rail is read in its one direction.
"""
from __future__ import annotations

from collections import deque
import re
from typing import Any, NamedTuple

from .kicad_design_review import _is_connector, _kind, rail_voltage

LOGIC = re.compile(r"(?:^|[^0-9A-Z]|SN|MC|NC7|NL|TC|AIP|HD|NXP|TI)74(?P<fam>HCT|HC|LVC|AHCT|AHC|ACT|AC|ALVC|AUC|LVT|LV|VHCT|VHC|LCX|ALVT|ABT|ALS|LS|F|S)\d"
                   r"|\b(?:CD|HEF|MC1)4\d{3}", re.I)
# CPUs and peripherals of the 6502, 6800 and Z80 families: NMOS or early CMOS with no internal pulls on their inputs.
NO_PULLS_CPU = re.compile(r"\b(?:R|W|MOS|G|UM|CMD)?65C?(?:02|02S|22|22S|51|816|10)\b|\bW65C\w+|\b(?:Z80|Z84C\d*|Z8400\w*)\b|\b(?:MC|HD)?68B?(?:00|02|09|21|50)\b|\b808[05]\b", re.I)
TTL_INPUT = {"HCT", "AHCT", "ACT", "LVT", "ALVT", "ABT", "VHCT", "F", "LS", "ALS", "S"}
# Input stages rated to 5.5 V whatever the part's own supply (each family's datasheet absolute maximum for VI).
TOLERANT = re.compile(r"\b(?:SN|MC|NC7|NL)?74(?:LVC|AHC|LVT|ALVT|LCX|VHC|AUP|AXP|LVX)\d|\bTXS\d|\bTXB\d|\bTXU\d|\bSN74AXC|\bPCA9306"
                      r"|\bNC7WZ|\bNC7SZ|\b(?:BSS138|2N7002)\b"
                      r"|\bRP235\d|\bRP2354", re.I)  # RP2350 GPIOs are 5 V tolerant while IOVDD is powered (RP2350 datasheet)
IO_SUPPLY = re.compile(r"^(VCC_?IO|VDD_?IO|IOVDD\d*|VIO|VCCIO\d*|VDDIO\d*|OVDD|DVDD_?IO|VL|VLOGIC)$", re.I)
REG_OUT = re.compile(r"(^|_)(\d?V\d+_?OUT|\dV\d+OUT|VREG_?OUT|VREGO?|VCAP\w*|VDD_?CORE_?OUT|LDO_?OUT|REGOUT|VOUT_?LDO|DECOUPLE|VDDOUT|V3)$", re.I)
# Boards whose logic level is not their regulator's output (an Arduino Uno or Micro runs its I/O at 5 V and also puts out 3.3 V).
MODULE = re.compile(r"arduino|raspberry|\bcm[345]\b", re.I)
# Outputs that only pull low (open drain), analog outputs and differential pins carry no logic-high level of their own.
NOT_PUSH_PULL = re.compile(r"~?\{?(STAT\d?|CHRG|STDBY|DONE|PG)\}?$|SDA|SCL|FAULT|FLT|~?\{?N?FAULT|PG\b|PGOOD|P?GOOD|POWER_?GOOD|\bINT\b|~?\{?INT|ALERT|IRQ|OCP|\bOC\b|OD\b|OPEN|"
                           r"IPROPI|ISEN|IMON|IOUT|VOUT|VREF|SENSE|\bFB\b|D[+-]|DP\b|DM\b|USB|\bOUT[+-]|\+|-$|^IN|ADC|AIN|DAC", re.I)
# Push-pull auto-direction level translators (TXB010x) fight open-drain I2C pull-ups; TXS010x is open-drain-safe.
TXB_PUSH_PULL = re.compile(r"\bTXB010[12468]\w*", re.I)
I2C_TOKEN = re.compile(r"(?:^|[/_.-])(?:I2C\d*[_.-]?)?(?:SDA|SCL)\d*(?:$|[/_.-])", re.I)
_TXB_DATA_PIN = re.compile(r"^[AB]\d+$", re.I)
PASS_THROUGH = re.compile(r"\bLSF\d|\bTXS\d|\bTXB\d|\bTXU\d|BL15\d\d|PCA9306|NVT20|GTL20|TS3\w*|TS5A\d|\bCBT|74\w*(4066|4051|4052|4053|3253|3257|1T45|2T45)|"
                          r"SN74AXC|ADG\d|MAX4\d{3}|FSA\d|FSUSB|\bPI3\w+|NX3\w+", re.I)
SUPPLY_PIN = re.compile(r"^(VCC|VDD|VIO|VCCIO|VDDIO|IOVDD\d*|DVDD|OVDD|VL|VCC\d|VDD\d|VDD_?\w*IO\w*)$", re.I)
# Symbols drawn with every pin passive: direction from the pin's name. Only unambiguous names count.
NAMED_DRIVES = re.compile(r"^(TXD?\d?|U?TX\d?|\d*Y\d*|\d*Q\d*|DOUT|SDO|MISO)$|(^|[/_])(TXD?\d?)($|[/_])", re.I)
NAMED_RECEIVES = re.compile(r"^(RXD?\d?|U?RX\d?|\d*[A-D]\d?|DIN|SDI|MOSI|CLK|SCK)$|(^|[/_])(RXD?\d?)($|[/_])", re.I)
GPIO = re.compile(r"^(GPIO\d+|GP\d+|IO\d+|P[A-K]\d+|P\d_\d+|G\d+|D\d+)(\b|/|$)", re.I)
# A module's own regulated output, typed as an output or, in hand-drawn symbols, as anything but an input.
OWN_RAIL = re.compile(r"^\+?(3V3|3\.3V)(_?OUT)?$", re.I)
HIGH, LOW = 4.5, 3.6
MAX_HOPS = 3
# Two-terminal passives that pass DC levels vs parts that block DC or rectify/switch.
_NON_SERIES_REF = re.compile(r"^(?:C|CAP|D|CR|ZD|TVS|LED|Q)\d", re.I)
_NON_SERIES_PART = re.compile(
    r"^(?:Device|Capacitor\w*|Diode|LED|Transistor\w*):(?:C|CP|C_Small|C_Polarized|D|D_Small|D_Schottky|LED|Q_\w+)(?:$|_)"
    r"|(?:^|[:_ ])(?:cap|capacitor|diode|transistor|mosfet|bjt|npn|pnp)(?:$|[:_ ])",
    re.I,
)
_RESISTOR_REF = re.compile(r"^R\d", re.I)
_INDUCTOR_REF = re.compile(r"^(?:FB|L)\d", re.I)
_JUMPER_REF = re.compile(r"^(?:JP|SJ|NT)\d", re.I)
_JUMPER_PART = re.compile(r"jumper|net_?tie", re.I)
_ZERO_OHM = re.compile(r"^(?:0(?:\.0+)?\s*(?:[Rr]0*|Ω|ohms?)?|R_0R\w*)$", re.I)


class _Hop(NamedTuple):
    ref: str
    value: str
    pin: str
    net: str
    is_resistor: bool


def _series_passive(ref: str, comp: dict[str, Any]) -> bool:
    """True for a two-pin passive that passes DC (resistor, ferrite/inductor, jumper/net tie, or 0 ohm link)."""
    if len(comp.get("pins", [])) != 2:
        return False
    # Never cross capacitors (they block DC), diodes, or transistors even if drawn with a generic value.
    if _NON_SERIES_REF.match(ref) or _kind(comp, ref) in ("pmos", "nmos"):
        return False
    lib, part = comp.get("lib", ""), comp.get("part", "")
    if _NON_SERIES_PART.search(f"{lib}:{part}"):
        return False
    if _kind(comp, ref) == "resistor" or _INDUCTOR_REF.match(ref) or _JUMPER_REF.match(ref):
        return True
    if _JUMPER_PART.search(f"{lib} {part}"):
        return True
    if _RESISTOR_REF.match(ref) or _JUMPER_REF.match(ref):
        return bool(_ZERO_OHM.match(str(comp.get("value", "")).strip()))
    return False


def _format_path(path: tuple[_Hop, ...], start_net: str, end_net: str) -> str:
    if not path:
        return f"on net {start_net}"
    steps = [f"{h.ref} ({h.value})" if h.value else h.ref for h in path]
    joined = steps[0] if len(steps) == 1 else ", ".join(steps[:-1]) + f" and {steps[-1]}"
    return f"through {joined} from net {start_net} to {end_net}"


def _ic(ref: str, comp: dict[str, Any]) -> bool:
    """An integrated circuit: not a connector, resistor or module, with five or more pins, one of them a supply."""
    if _is_connector(comp) or _kind(comp, ref) == "resistor" or len(comp.get("pins", [])) < 5 or re.match(r"(J|P|CN|X|R|RN|C|L|D|Q|SW|TP|JP|F)\d", ref):
        return False
    if MODULE.search(f"{comp.get('lib', '')} {comp.get('part', '')} {comp.get('value', '')}"):
        return False
    return any(p.get("type") == "power_in" or SUPPLY_PIN.match(str(p.get("name", ""))) for p in comp.get("pins", []))


def _rail(net: str) -> float | None:
    """A rail's voltage from its name: rail_voltage's rules, plus USB's 5 V (VBUS, VUSB) and a fused or filtered +5F."""
    v = rail_voltage(net)
    if v is not None:
        return v
    seg = net.split("/")[-1]
    if re.fullmatch(r"\+?V_?(BUS|USB)\w*|USB_?(5V|VBUS|PWR)", seg, re.I):
        return 5.0
    m = re.fullmatch(r"\+(\d+)(?:V(\d+))?[A-Z]{0,2}", seg, re.I)
    return float(f"{m.group(1)}.{m.group(2) or 0}") if m else None


def _role(n: dict[str, str], comp: dict[str, Any]) -> str:
    """'drives', 'receives', 'both' or '' for a pin, from its KiCad type, or from its name when the symbol types it passive."""
    t = n["type"]
    if t in ("output", "tri_state"):
        return "drives"
    if t == "input":
        return "receives"
    if t == "bidirectional":
        return "both"
    if t == "passive":
        fn = n["function"] or ""
        if NAMED_DRIVES.search(fn) and not NAMED_RECEIVES.search(fn):
            return "drives"
        if NAMED_RECEIVES.search(fn) and not NAMED_DRIVES.search(fn):
            return "receives"
        if GPIO.match(fn):
            return "both"
    return ""


def _part_text(comp: dict[str, Any]) -> str:
    return f"{comp.get('value', '')} {comp.get('part', '')} {comp.get('fields', {}).get('MPN', '')} {comp.get('fields', {}).get('Manufacturer_Part_Number', '')}"


def supplies(comps: dict[str, Any], nets: dict[str, list[dict[str, str]]]) -> dict[str, float]:
    """Each IC's I/O supply voltage, when the netlist names it unambiguously: its I/O supply pin's rail; for a module fed
    from 5 V that makes its own 3.3 V (a Pico, an ESP32 board), the rail its regulator puts out; else its one supply rail."""
    rails: dict[str, list[tuple[str, float]]] = {}
    made: dict[str, set[float]] = {}
    # An I/O supply pin on a net no rail name gives a voltage (an FT231X's VCCIO on its own 3V3OUT): the part's I/O level is
    # unknown, whatever its other supply is, so the part is left out.
    unknown_io = {n["ref"] for net, nodes in nets.items() if _rail(net) is None
                  for n in nodes if n["type"].startswith("power_in") and IO_SUPPLY.match(n["function"] or "")}
    for net, nodes in nets.items():
        v = _rail(net)
        if v is None or v <= 0:
            # A module's own rail pin left open or on an unnamed net (a D1 mini's 3V3 pin with nothing on it) still says
            # what the module makes: the pin's own name gives the voltage.
            for n in nodes:
                named = _rail(n["function"] or "")
                kind = n["type"].split("+")[0]
                if named and (kind == "power_out" or (kind in ("bidirectional", "passive", "power_in")
                                                           and OWN_RAIL.match(n["function"] or ""))):
                    made.setdefault(n["ref"], set()).add(named)
            continue
        for n in nodes:
            if n["type"] == "power_in" or (n["type"] == "passive" and SUPPLY_PIN.match(n["function"] or "")):
                rails.setdefault(n["ref"], []).append((n["function"], v))
            elif n["type"] == "power_out" or (n["type"] in ("bidirectional", "passive") and OWN_RAIL.match(n["function"] or "")):
                made.setdefault(n["ref"], set()).add(v)
    out: dict[str, float] = {}
    for ref, seen in rails.items():
        if ref in unknown_io:
            continue
        io = {v for fn, v in seen if IO_SUPPLY.match(fn or "")}
        fed = {v for _, v in seen}
        own = {v for v in made.get(ref, set()) if v <= LOW} if len(comps.get(ref, {}).get("pins", [])) >= 10 else set()
        values = io or (own if own and min(fed) > max(own) else fed)
        if len(values) == 1:
            out[ref] = values.pop()
    return out


def _conn(n: dict[str, str], net: str, nets: dict[str, list[dict[str, str]]] | None = None) -> dict[str, str]:
    """A cited connection, written as the model read writes one: an open pin is on "(unconnected)"."""
    open_pin = net.lower().startswith("unconnected-(") or (nets is not None and len(nets.get(net, [])) < 2)
    return {"ref": n["ref"], "pin": n["pin"], "net": "(unconnected)" if open_pin else net}


def check(model: dict[str, Any]) -> list[dict[str, Any]]:
    comps, nets = model["components"], model["nets"]
    pin_net = {(n["ref"], n["pin"]): name for name, nodes in nets.items() for n in nodes}
    volts = supplies(comps, nets)
    fitted = {r for r, c in comps.items() if not c.get("not_fitted")}
    findings: list[dict[str, Any]] = []
    seen: set[tuple[str, ...]] = set()

    # A bus transceiver (74HC245, 74LVC1T45) whose DIR pin sits on a rail passes data one way only: DIR high is A to B.
    fixed: dict[str, str] = {}
    for ref, comp in comps.items():
        dir_pin = next((p["num"] for p in comp.get("pins", []) if re.fullmatch(r"DIR|T/~?\{?R\}?|AB/~?\{?BA\}?|A-?>B|A/~?\{?B\}?", str(p.get("name", "")), re.I)), None)
        level = _rail(pin_net.get((ref, dir_pin), "")) if dir_pin else None
        if level is not None:
            fixed[ref] = "A>B" if level > 0 else "B>A"

    def role(n: dict[str, str]) -> str:
        way = fixed.get(n["ref"])
        side = re.fullmatch(r"\d*([AB])\d*", n["function"] or "")
        if way and side:
            return "receives" if (side.group(1) == "A") == (way == "A>B") else "drives"
        return _role(n, comps[n["ref"]])

    def ic_nodes(net: str) -> list[dict[str, str]]:
        return [n for n in nets.get(net, []) if n["ref"] in fitted and _ic(n["ref"], comps[n["ref"]]) and n["ref"] in volts]

    def has_divider_resistor(target_net: str, driver_v: float, crossed_ref: str) -> bool:
        """True when ``target_net`` has a fitted resistor to ground or a rail below ``driver_v`` (a divider)."""
        for n in nets.get(target_net, []):
            ref = n["ref"]
            if ref == crossed_ref or ref not in fitted:
                continue
            comp = comps.get(ref, {})
            if _kind(comp, ref) != "resistor" or len(comp.get("pins", [])) != 2:
                continue
            other = next((p["num"] for p in comp["pins"] if p["num"] != n["pin"]), None)
            far = pin_net.get((ref, other)) if other else None
            if far and (v := _rail(far)) is not None and v < driver_v:
                return True
        return False

    def walk(start_net: str, driver_v: float | None = None) -> list[tuple[str, tuple[_Hop, ...]]]:
        """Nets reachable from ``start_net`` in 0..MAX_HOPS across series passives, stopping at rails and (for overdrive) dividers."""
        visited = {start_net}
        queue: deque[tuple[str, tuple[_Hop, ...]]] = deque([(start_net, ())])
        out: list[tuple[str, tuple[_Hop, ...]]] = []
        while queue:
            cur_net, path = queue.popleft()
            out.append((cur_net, path))
            if len(path) >= MAX_HOPS:
                continue
            for n in nets.get(cur_net, []):
                ref = n["ref"]
                comp = comps.get(ref, {})
                if ref not in fitted or not _series_passive(ref, comp):
                    continue
                other = next((p["num"] for p in comp["pins"] if p["num"] != n["pin"]), None)
                far = pin_net.get((ref, other)) if other else None
                if not far or far in visited or len(nets.get(far, [])) < 2 or _rail(far) is not None:
                    continue
                val = str(comp.get("value", "")).strip()
                # Only a non-zero resistor divides voltage with a pull-down or limits clamp current; 0R links do neither.
                is_resistor = _kind(comp, ref) == "resistor" and not _ZERO_OHM.match(val)
                if driver_v is not None and (is_resistor or any(h.is_resistor for h in path)) and has_divider_resistor(far, driver_v, ref):
                    continue
                visited.add(far)
                hop = _Hop(ref, "" if val == "~" else val, n["pin"], cur_net, is_resistor)
                queue.append((far, (*path, hop)))
        return out

    for net, nodes in nets.items():
        if _rail(net) is not None:
            continue
        here = ic_nodes(net)
        # input_high_unreachable: a low-supply driver on a high-supply CMOS logic input, directly or through series passives.
        for tx in here:
            if role(tx) not in ("drives", "both") or volts[tx["ref"]] > LOW:
                continue
            for rx_net, path in walk(net):
                for rx in ic_nodes(rx_net):
                    comp = comps[rx["ref"]]
                    m = LOGIC.search(_part_text(comp))
                    if rx["ref"] == tx["ref"] or not m or (m.group("fam") or "").upper() in TTL_INPUT or role(rx) != "receives" or volts[rx["ref"]] < HIGH:
                        continue
                    key = ("high", rx["ref"], rx["pin"])
                    if key in seen:
                        continue
                    seen.add(key)
                    vcc = volts[rx["ref"]]
                    conns = [_conn(rx, rx_net), *({"ref": h.ref, "pin": h.pin, "net": h.net} for h in path), _conn(tx, net)]
                    findings.append({
                        "rule": "logic_input_high_unreachable", "severity": "warning", "confidence": "medium",
                        "title": f"{rx['ref']} ({comp.get('value')}) on {vcc:g} V is driven by {tx['ref']} on {volts[tx['ref']]:g} V",
                        "message": f"{rx['ref']} pin {rx['pin']} ({rx['function'] or 'input'}) is a CMOS logic input on a {vcc:g} V supply, "
                                   f"driven {_format_path(path, net, rx_net)} "
                                   f"by {tx['ref']} pin {tx['pin']} ({tx['function'] or 'output'}), whose supply is {volts[tx['ref']]:g} V.",
                        "why": f"A CMOS logic input's guaranteed high threshold is 0.7 x VCC, {0.7 * vcc:.2f} V here, above what a {volts[tx['ref']]:g} V "
                               "output can be relied on to reach; it may read high on most parts and fail on some.",
                        "fix": "Use the HCT (TTL-input) version, power the part from the lower rail, or add a level shifter.",
                        "components": [rx["ref"], tx["ref"], *(h.ref for h in path)], "connections": conns,
                        "basis": "rule check: each part's supply from its power pins' rail names; pin types from KiCad's symbols"})
        # input_overdriven: a high-supply output into a low-supply input, directly or through series passives.
        for tx in here:
            ctx = comps[tx["ref"]]
            # A bidirectional pin may be the one listening, so only a pin that is an output by type or name counts as the driver here.
            if (role(tx) != "drives" or volts[tx["ref"]] < HIGH or NOT_PUSH_PULL.search(tx["function"] or "")
                    or PASS_THROUGH.search(_part_text(ctx)) or any(str(p.get("name", "")) in ("+", "-", "IN+", "IN-", "V+", "V-") for p in ctx.get("pins", []))):
                continue
            for rx_net, path in walk(net, volts[tx["ref"]]):
                for rx in ic_nodes(rx_net):
                    if rx["ref"] == tx["ref"] or role(rx) not in ("receives", "both") or volts[rx["ref"]] > LOW:
                        continue
                    if TOLERANT.search(_part_text(comps[rx["ref"]])) or PASS_THROUGH.search(_part_text(comps[rx["ref"]])):
                        continue
                    key = ("over", rx["ref"], rx["pin"])
                    if key in seen:
                        continue
                    seen.add(key)
                    conns = [_conn(tx, net), *({"ref": h.ref, "pin": h.pin, "net": h.net} for h in path), _conn(rx, rx_net)]
                    resistor_note = "; the series resistor limits the clamp current but does not remove it." if any(h.is_resistor for h in path) else "."
                    findings.append({
                        "rule": "input_overdriven", "severity": "warning", "confidence": "medium",
                        "title": f"{tx['ref']} on {volts[tx['ref']]:g} V drives {rx['ref']} on {volts[rx['ref']]:g} V",
                        "message": f"{tx['ref']} pin {tx['pin']} ({tx['function'] or 'output'}), supplied from {volts[tx['ref']]:g} V, reaches {rx['ref']} pin {rx['pin']} "
                                   f"({rx['function'] or 'input'}), supplied from {volts[rx['ref']]:g} V, {_format_path(path, net, rx_net)}.",
                        "why": f"A CMOS input's absolute maximum is usually its supply + 0.3 V ({volts[rx['ref']] + 0.3:.1f} V here); a {volts[tx['ref']]:g} V high exceeds it "
                               "unless the input is rated tolerant" + resistor_note,
                        "fix": "Add a level shifter or divider, or power the driver from the lower rail.",
                        "components": [tx["ref"], rx["ref"], *(h.ref for h in path)], "connections": conns,
                        "basis": "rule check: each part's supply from its power pins' rail names; pin types from KiCad's symbols"})

    # input_left_open: an input of a part with no internal pulls (CMOS logic, a classic 6502/Z80-era CPU) with nothing on it.
    for net, nodes in nets.items():
        if len(nodes) != 1:
            continue
        n = nodes[0]
        comp = comps.get(n["ref"], {})
        logic = LOGIC.search(_part_text(comp))
        # Bipolar TTL (74LS, 74F) floats to a defined high; only CMOS inputs float to no level at all.
        cmos = bool(logic) and (logic.group("fam") or "").upper() not in ("LS", "ALS", "S", "F")
        if n["ref"] not in fitted or n["type"].split("+")[0] != "input" or not (cmos or NO_PULLS_CPU.search(_part_text(comp))):
            continue
        if re.match(r"(NC|DNC|N\.C|NU)\b", n["function"] or "", re.I):
            continue
        marked = n["type"].endswith("+no_connect")
        findings.append({
            "rule": "input_left_open", "severity": "warning", "confidence": "medium",
            "title": f"{n['ref']} ({comp.get('value')}) input {n['function'] or 'pin ' + n['pin']} is left open",
            "message": f"{n['ref']} pin {n['pin']} ({n['function'] or 'input'}) is an input with nothing on it" + (", marked no-connect" if marked else "") + ".",
            "why": "This part has no internal pull resistors, so an open input floats: it can read either level, switch on noise and draw "
                   "extra current. Datasheets for CMOS logic and for 6502- and Z80-era CPUs say unused inputs must be tied high or low.",
            "fix": "Tie the input to the supply or to ground, directly or through a resistor, as the datasheet says for its function.",
            "components": [n["ref"]], "connections": [_conn(n, net, nets)],
            "basis": "rule check: KiCad pin type input on a single-pin net, and the part's family"})

    # regulator_output_open: an IC's own regulator output with nothing on it.
    for net, nodes in nets.items():
        if len(nodes) != 1:
            continue
        n = nodes[0]
        comp = comps.get(n["ref"], {})
        marked = n["type"].endswith("+no_connect")
        if n["ref"] in fitted and _ic(n["ref"], comp) and n["type"] == "power_in+no_connect" and IO_SUPPLY.match(n["function"] or ""):
            findings.append({
                "rule": "supply_pin_marked_no_connect", "severity": "warning", "confidence": "medium",
                "title": f"{n['ref']} I/O supply pin {n['function']} is marked no-connect",
                "message": f"{n['ref']} pin {n['pin']} ({n['function']}, {comp.get('value')}) is a power input marked as not connected, so nothing supplies it.",
                "why": "A part's supply pin powers some of its circuits (VCCIO powers the I/O cells); a no-connect mark only silences ERC.",
                "fix": "Connect the pin to the supply its datasheet gives, with its decoupling capacitor.",
                "components": [n["ref"]], "connections": [_conn(n, net, nets)],
                "basis": "rule check: KiCad pin type power_in with a no-connect mark, and the pin name"})
            continue
        if n["ref"] not in fitted or not _ic(n["ref"], comp) or n["type"].split("+")[0] != "power_out" or not REG_OUT.search(n["function"] or ""):
            continue
        findings.append({
            "rule": "regulator_output_open", "severity": "warning", "confidence": "medium",
            "title": f"{n['ref']} {n['function']} has nothing on it",
            "message": f"{n['ref']} pin {n['pin']} ({n['function']}, {comp.get('value')}) is a power output with nothing else on its net"
                       + (", marked no-connect" if marked else "") + ", so it has no capacitor.",
            "why": "An IC's internal regulator output normally needs the capacitor its datasheet gives to be stable, even when nothing else draws from it.",
            "fix": "Add the decoupling capacitor the datasheet specifies on this pin.",
            "components": [n["ref"]], "connections": [_conn(n, net, nets)],
            "basis": "rule check: KiCad pin type power_out and the pin name"})

    # usb_c_cc_shorted_together: tying CC1 and CC2 to one net (usually a single shared Rd resistor) breaks e-marked cables.
    for ref in sorted(fitted):
        comp = comps[ref]
        if _kind(comp, ref) != "usb_c":
            continue
        cc1_pins = [p["num"] for p in comp.get("pins", []) if re.fullmatch(r"CC1", str(p.get("name", "")), re.I)]
        cc2_pins = [p["num"] for p in comp.get("pins", []) if re.fullmatch(r"CC2", str(p.get("name", "")), re.I)]
        if not cc1_pins or not cc2_pins:
            continue
        n1 = pin_net.get((ref, cc1_pins[0]))
        n2 = pin_net.get((ref, cc2_pins[0]))
        if n1 and n1 == n2 and not n1.lower().startswith("unconnected-(") and len(nets.get(n1, [])) >= 2:
            findings.append({
                "rule": "usb_c_cc_shorted_together", "severity": "warning", "confidence": "high",
                "title": f"{ref} ties USB-C CC1 and CC2 together on net {n1}",
                "message": f"{ref} pin {cc1_pins[0]} (CC1) and pin {cc2_pins[0]} (CC2) share net {n1}.",
                "why": "USB Type-C requires separate 5.1 kOhm Rd pull-downs on CC1 and CC2; tying them together parallels an e-marked cable's "
                       "Ra (~1 kOhm) onto the active CC line so compliant Type-C hosts refuse to supply VBUS.",
                "fix": "Give CC1 and CC2 separate nets, each with its own 5.1 kOhm pull-down resistor to GND.",
                "components": [ref],
                "connections": [{"ref": ref, "pin": cc1_pins[0], "net": n1}, {"ref": ref, "pin": cc2_pins[0], "net": n1}],
                "basis": "rule check: USB Type-C receptacle CC1 and CC2 pins on the same net",
            })

    # txb_translator_on_i2c: push-pull auto-direction translators (TXB010x) fight open-drain I2C pull-ups.
    # A bus needs both lines, so one name alone is not evidence: SPI displays call their clock SCL (a real board's
    # e-paper connector names it SPI_SCL), and a name that says SPI is never taken as I2C.
    def i2c_line(name: str) -> str | None:
        if re.search(r"SPI", name, re.I) or not I2C_TOKEN.search(name):
            return None
        return "data" if re.search(r"SDA", name, re.I) else "clock" if re.search(r"SCL", name, re.I) else "bus"

    for ref in sorted(fitted):
        comp = comps[ref]
        if not TXB_PUSH_PULL.search(_part_text(comp)):
            continue
        on_i2c: list[tuple[str, dict[str, Any]]] = []
        for p in comp.get("pins", []):
            pnum = str(p.get("num", ""))
            pname = str(p.get("name", ""))
            if not _TXB_DATA_PIN.match(pname):
                continue
            net = pin_net.get((ref, pnum))
            if not net or net.lower().startswith("unconnected-(") or _rail(net) is not None:
                continue
            i2c_evidence = line = None
            for reach_net, _path in walk(net):
                line = i2c_line(reach_net.split("/")[-1])
                if line:
                    i2c_evidence = f"I2C net {reach_net}"
                    break
                peer = next(
                    (x for x in nets.get(reach_net, [])
                     if x["ref"] != ref and x["ref"] in fitted and i2c_line(x.get("function") or "")),
                    None,
                )
                if peer is not None:
                    line = i2c_line(peer.get("function") or "")
                    i2c_evidence = f"{peer['ref']} pin {peer['pin']} ({peer['function']}) on {reach_net}"
                    break
            if i2c_evidence is None:
                continue
            on_i2c.append((line, {
                "rule": "txb_translator_on_i2c", "severity": "warning", "confidence": "high",
                "title": f"{ref} ({comp.get('value')}) push-pull TXB translator is wired onto I2C ({net})",
                "message": f"{ref} pin {pnum} ({pname}) connects to {i2c_evidence}.",
                "why": "TI TXB010x translators are push-pull auto-direction buffers with weak 4 kOhm drivers that cannot reliably "
                       "overdrive open-drain I2C pull-up resistors (datasheets forbid pull-ups below 50 kOhm and recommend TXS010x or PCA9306 for I2C).",
                "fix": "Replace the TXB010x channel with an open-drain-capable I2C translator such as TXS010x, PCA9306, or discrete BSS138 MOSFETs.",
                "components": [ref],
                "connections": [{"ref": ref, "pin": pnum, "net": net}],
                "basis": "rule check: TXB010x part family and I2C net/pin naming in KiCad netlist",
            }))
        lines = {line for line, _finding in on_i2c}
        if "bus" in lines or {"data", "clock"} <= lines:
            findings.extend(finding for _line, finding in on_i2c)
    return _merge(findings)


def _merge(findings: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """One finding per rule and pair of parts: a 74HC05 fed by four ESP32 pins is one mistake, cited four times."""
    out: list[dict[str, Any]] = []
    index: dict[tuple[str, str, str], dict[str, Any]] = {}
    for f in findings:
        if f["rule"] not in ("logic_input_high_unreachable", "input_overdriven", "input_left_open", "txb_translator_on_i2c"):
            out.append(f)
            continue
        key = (f["rule"], f["components"][0], f["components"][1] if len(f["components"]) > 1 else "")
        if key not in index:
            index[key] = {**f, "connections": list(f["connections"]), "components": list(f["components"]), "_lines": [f["message"]]}
            out.append(index[key])
            continue
        kept = index[key]
        kept["connections"] += [c for c in f["connections"] if c not in kept["connections"]]
        kept["components"] += [r for r in f["components"] if r not in kept["components"]]
        kept["_lines"].append(f["message"])
    for f in out:
        lines = f.pop("_lines", None)
        if lines and len(lines) > 1:
            f["message"] = f"{len(lines)} connections: " + " ".join(lines)
    return out
