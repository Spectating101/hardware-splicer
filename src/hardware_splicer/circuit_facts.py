"""What a KiCad netlist shows to be wrong, one line a trouble, each re-read from the netlist by HS itself.

Every open checker (KiCad's ERC, kicad-happy, akcli, pcbkit, hwtool) reports the same few connection troubles among
dozens to hundreds of other lines: on 21 boards with a known fault, ERC showed 409 lines a board and named 4 faults of 33
in its first ten. This module states only what can be decided from the connections alone:

* ``open_pin``: a supply, control or logic input pin with nothing else on its net; a part's leg that ends nowhere;
* ``lonely_label``: a named net with one pin on it, and the near-identical name it was probably meant to be;
* ``unfed_supply``: a supply net no regulator, connector, battery or switch reaches, or that only capacitors reach;
* ``ground_island``: a ground net joined to the board's ground nowhere;
* ``part_unwired``: a part with no pin connected to anything;
* ``enable_undriven``: an enable pin with only a capacitor on it;
* ``can_lines_swapped``: CANH on a net named CAN_L, or the other way round;
* ``no_coil``: such a converter's switch pin wired straight to its output;
* ``feedback_open``: a regulator's feedback pin with no resistor on it;
* ``capacitor_reversed``: a polarised capacitor with + on ground and - on a supply;
* ``pnp_low_side``: a PNP transistor with its emitter on ground;
* ``input_only_pin_drives``: a classic ESP32's IO34 to IO39 used to drive something;
* ``no_catch_diode``: a non-synchronous buck converter whose switch pin has no diode;
* ``tvs_reversed``: a one-directional TVS diode, known by its part number, with its cathode on ground;
* ``supply_on_signal``: a signal's net that also holds several parts' supply pins;
* ``part_bridged``: a resistor, capacitor, coil or diode with both legs on one net;
* ``strapping_pin_open``: an ESP32-C3's IO2 or IO8 with no resistor.

``circuit_check`` puts these beside the outside checkers' findings and says who else saw each. A fact here is about the
connections, not about what the designer meant; nothing is approved.
"""
from __future__ import annotations

import re
from collections import defaultdict
from typing import Any

from .kicad_design_review import GROUND, SUPPLY, SUPPLY_PIN, _is_connector, _kind, _pin_name, rail_voltage

TIERS = ("stop", "look", "note")
AUTO_NAME = re.compile(r"^(unconnected-\(|Net-\(|N\$\d|__unnamed|net\d+$)", re.I)
CONTROL = re.compile(r"(^|[^A-Z])(EN\d?|ENA|ENABLE|CE\d?|CS\d?|OE\d?|WE\d?|RE|DE|DIR|RST|RESET|NRST|RES|CLR|CLK|CK|CP|LD|LOAD|PE|PL|SHDN|SHUTDOWN|STBY|SLEEP|BOOT\d?|CHIP_PU|FB|VFB|ADJ|A->B|T/R)($|[^A-Z])", re.I)
FEEDBACK = re.compile(r"^(V?FB\d?|ADJ|VSENSE|FEEDBACK)$", re.I)
REGULATOR_OUT = re.compile(r"^(V?OUT\d*([_/ ].*)?|VO\d?|VREG(_OUT)?|SW\d?|LX\d?|PH(ASE)?|VDDOUT|3V3_?(OUT|EN)?|3V3O|5V_?OUT|V3OUT|VINT|DCC?_?SW)$", re.I)
SERIES = re.compile(r"^(R|L|FB|F|D|JP|SJ|NT|SW|S|Q|T|K|RN|RS|PTC|PF|LED|CR)\d", re.I)
GROUND_NAME = re.compile(r"^(A|D|P|S)?(GND|VSS)[A-Z]?\d*$|^(EP|PAD|EPAD|THERMAL.*)$", re.I)
PASSIVE = re.compile(r"^(R|C|L|FB|RN|CN|D|LED|F|Y|X|JP|SJ|NT|TP|H|MH|FID|SW|S|K|BT|LS|BZ|T|PTC)\d", re.I)
MODULE = re.compile(r"module|devkit|dev ?board|\bboard\b|breakout|feather|xiao|nodemcu|\bpico\b|nano|\bcm[345]\b|arduino|esp-?12", re.I)
# Buck and boost converters whose datasheets call for an outside catch diode (non-synchronous): TI LM2596, LM2576,
# LM2675, MC34063A; XLSEMI XL1509, XL4015, XL4016, XL6009; MPS MP1584.
CONVERTER = re.compile(r"switching|step-?(down|up)|\bbuck\b|\bboost\b|DC-?DC", re.I)
# One-directional TVS diodes by part number (a C before the final A marks the two-directional ones): pad 1 is the cathode.
ONE_WAY_TVS = re.compile(r"\b(SMF|SMAJ|SMBJ|SMCJ|SMDJ|P4SMA|P6SMB|P6KE|1\.5KE)\d+(\.\d+)?A\b", re.I)
NEEDS_DIODE = re.compile(r"\b(LM25[79][4-9]|LM267[2-9]|XL1509|XL1507|XL4015|XL4016|XL4005|XL6009|XL6019|MC3[34]063|MP1584|AP1501|AP1509|TPS54331|TPS5430|TPS5450)", re.I)


def _text(comp: dict[str, Any]) -> str:
    return " ".join(str(comp.get(k, "")) for k in ("lib", "part", "value", "description"))


def _is_ground(net: str) -> bool:
    return bool(GROUND.search(net) or re.search(r"GND\d*$|(^|/)(VSS|0V)\w*$", net, re.I) and not AUTO_NAME.match(net))


def _label(ref: str, comp: dict[str, Any]) -> str:
    value = str(comp.get("value") or comp.get("part") or "").strip()
    return f"{ref} ({value})" if value and value != "~" else ref


def _meant(name: str, others: list[str]) -> str | None:
    """A net whose name differs from ``name`` only as a typing slip would: a separator, a letter's case, one character.
    DATA1 and DATA2, D1 and D11, CAN_H and CAN_L are siblings, not slips."""
    short = name.split("/")[-1]
    plain = re.sub(r"[^A-Z0-9]", "", short.upper())
    if len(plain) < 3:
        return None
    low = [o for o in others if re.fullmatch(re.escape(short) + r"_?[NB#]", o.split("/")[-1], re.I) or re.fullmatch(re.escape(o.split("/")[-1]) + r"_?[NB#]", short, re.I)]
    if low:
        return low[0]
    for other in others:
        o = other.split("/")[-1]
        q = re.sub(r"[^A-Z0-9]", "", o.upper())
        if o == short:
            continue
        if q == plain and re.sub(r"[+-]$", "", short) + short[-1:] not in (o[:-1] + "+", o[:-1] + "-") and {short[-1:], o[-1:]} != {"+", "-"}:
            return other
        if len(plain) < 5 or abs(len(plain) - len(q)) > 1:
            continue
        a, b = short.upper(), o.upper()
        i = 0
        while i < min(len(a), len(b)) and a[i] == b[i]:
            i += 1
        if len(a) == len(b):
            if a[i + 1:] != b[i + 1:] or not (a[i].isalpha() and b[i].isalpha()):
                continue
            token = re.split(r"[^A-Z0-9]", a[:i])[-1] + a[i] + re.split(r"[^A-Z0-9]", a[i + 1:])[0]
            if len(token) >= 5 and 0 < i and re.match(r"[A-Z]", a[i + 1:i + 2] or "_") and a[i - 1].isalpha():
                return other
        else:
            longer, less = (a, b) if len(a) > len(b) else (b, a)
            if longer[i + 1:] != less[i:]:
                continue
            near = (longer[i - 1:i] or " ") + (longer[i + 1:i + 2] or " ")
            if longer[i].isdigit() and not re.search(r"\d", near) and i + 1 < len(longer):
                return other
            if longer[i].isalpha() and near.isalpha():
                return other
    return None


class Board:
    """A parsed netlist with the parts that are not fitted taken out."""

    def __init__(self, model: dict[str, Any]):
        self.comps = model["components"]
        # A connector left off the factory's list is soldered by hand, so it still counts.
        absent = {r for r, c in self.comps.items() if c.get("not_fitted") and not _is_connector(c) and not re.match(r"(J|P|CN|CON|USB|BT)\d", r)}
        self.nets = {name: kept for name, nodes in model["nets"].items() if (kept := [n for n in nodes if n["ref"] not in absent])}
        self.net_of = {(n["ref"], n["pin"]): name for name, nodes in self.nets.items() for n in nodes}
        self.pins: dict[str, dict[str, dict[str, str]]] = defaultdict(dict)
        for nodes in self.nets.values():
            for n in nodes:
                self.pins[n["ref"]][n["pin"]] = n
        self.only_absent = {name for name, nodes in model["nets"].items() if any(n["ref"] in absent for n in nodes)}

    def name(self, n: dict[str, str]) -> str:
        return _pin_name(self.comps.get(n["ref"], {}), n)

    def is_ic(self, ref: str) -> bool:
        return not PASSIVE.match(ref) and not _is_connector(self.comps.get(ref, {})) and not re.match(r"(J|P|CON|USB|BT|Q)\d", ref) and len(self.pins[ref]) >= 3

    def is_capacitor(self, ref: str) -> bool:
        return bool(re.match(r"C[A-Z_]*\d", ref) and not re.match(r"(CN|CON|CR)", ref)) or bool(re.search(r"(^|:| )C(_Small|_Polarized\w*|_US|P)?($| )|capacitor", _text(self.comps.get(ref, {}))[:80]))

    def is_resistor(self, ref: str) -> bool:
        return _kind(self.comps.get(ref, {"lib": "", "part": "", "description": ""}), ref) == "resistor" or bool(re.match(r"R\w*\d", ref) and len(self.pins[ref]) == 2)

    def reach(self, start: str, through: re.Pattern = SERIES, limit: int = 60) -> set[str]:
        """The nets a direct current can get to from ``start`` through resistors, coils, fuses, diodes, switches, transistors."""
        seen, todo = {start}, [start]
        while todo and len(seen) < limit:
            for n in self.nets.get(todo.pop(), []):
                if not through.match(n["ref"]) or self.is_capacitor(n["ref"]):
                    continue
                for far in {self.net_of[(n["ref"], p)] for p in self.pins[n["ref"]]}:
                    if far not in seen:
                        seen.add(far)
                        # Ground and other named rails are ends, not ways through.
                        if rail_voltage(far) is None or far == start:
                            todo.append(far)
        return seen


def _unwired(b: Board, add) -> set[str]:
    """Parts drawn on the sheet and joined to nothing at all."""
    out = set()
    for ref, pins in b.pins.items():
        if len(pins) >= 2 and not re.match(r"(TP|H|MH|FID|LOGO|G|MK)\d*|#", ref) and all(len(b.nets[b.net_of[(ref, p)]]) == 1 for p in pins) and not all("no_connect" in n["type"] for n in pins.values()):
            out.add(ref)
    return out


def _open_pins(b: Board, add) -> None:
    unwired = _unwired(b, add)
    if unwired:
        shown = sorted(unwired)
        add("look", "part_unwired", f"{', '.join(_label(r, b.comps.get(r, {})) for r in shown[:10])}{f' and {len(shown) - 10} more' if len(shown) > 10 else ''}: drawn, but no pin of {'it is' if len(shown) == 1 else 'them is'} connected to anything", [(r, p) for r in shown[:10] for p in b.pins[r]], [])
    named = [n for n in b.nets if not AUTO_NAME.match(n) and len(b.nets[n]) > 1]
    for net, nodes in b.nets.items():
        if len(nodes) != 1:
            continue
        n = nodes[0]
        ref, comp = n["ref"], b.comps.get(n["ref"], {})
        if ref in unwired:
            continue
        kind, name = n["type"].lower(), b.name(n)
        if re.match(r"(ADC_VREF|3V3_EN)$", name, re.I):
            continue  # pins only a Pico and boards made like it have: the board makes the reference from its own 3.3 V and pulls the enable up
        if "no_connect" in kind and b.is_ic(ref) and not MODULE.search(_text(comp)) and (kind.startswith("power_in") or re.match(r"(VREF\+?|VREFP|VDDA|VSSA|AVDD|AVSS)$", name, re.I)):
            add("look", "open_pin", f"{_label(ref, comp)} pin {n['pin']} ({name}) is marked as not connected, but it is a supply or reference pin", [(ref, n["pin"])], [net], group=("flagged", ref))
            continue
        if len(b.pins[ref]) < 2 or "no_connect" in kind or re.match(r"(NC|DNC|N\.?C\.?\d*)$", name, re.I) or re.match(r"(TP|H|MH|FID|LOGO)\d*", ref):
            continue
        who, pin = _label(ref, comp), f"{n['pin']}" + (f" ({name})" if name and name != n["pin"] else "")
        ic, connector = b.is_ic(ref), _is_connector(comp) or bool(re.match(r"(J|P|CON|CN|USB)\d", ref))
        if not AUTO_NAME.match(net) and not net.startswith("unconnected"):
            twin = _meant(net, named)
            short = net.split("/")[-1]
            if twin:
                add("stop", "lonely_label", f"{who} pin {pin} is on net {short}, which reaches nothing else; there is a net {twin.split('/')[-1]}, so the name looks mistyped", [(ref, n["pin"])], [net, twin], group=("twin", ref))
            elif not re.match(r"(NC|unused|spare|test|TP)", short, re.I):
                tier = "look" if ic and kind in ("input", "power_in") else "note"
                add(tier, "lonely_label", f"{who} pin {pin} is on net {short}, which reaches nothing else: a missing wire, or a label that is not repeated", [(ref, n["pin"])], [net], group=("label", ref, tier))
            continue
        if net in b.only_absent:
            continue
        module = bool(MODULE.search(_text(comp))) and len(b.pins[ref]) > 8
        if kind == "power_in" and not connector:
            if module and re.search(r"^(VBUS|VSYS|3V3|5V|VBAT|VIN|\+?3\.3V|\+?5V|AREF)", name, re.I):
                continue
            add("stop", "open_pin", f"{who} supply pin {pin} is connected to nothing", [(ref, n["pin"])], [net], group=("supply", ref))
        elif ic and kind == "input":
            logic = bool(re.search(r"\b(SN)?74|\bCD4\d|HEF4|4xxx|74xx", _text(comp)))
            strong = bool(CONTROL.search(name)) or logic
            if not re.match(r"(GPIO|GP\d|IO\d|P[A-K]?\d|ADC|AIN|SENSOR|TEST|RESERVED|RSV|XTAL|OSC|X\w?IN)", name, re.I) and not module:
                # Enables and resets often have a pull inside the part; chip selects, directions and logic inputs do not.
                inside = re.search(r"(^|[^A-Z])(EN\d?|ENA|ENABLE|RST|RESET|NRST|RES|SHDN|STBY|BOOT\d?)($|[^A-Z])", name, re.I) and not logic
                add("look" if inside else "stop" if CONTROL.search(name) else "look" if strong else "note", "open_pin", f"{who} input pin {pin} is connected to nothing", [(ref, n["pin"])], [net], group=("input", ref))
        elif ic and re.match(r"(VREF\+?|VREFP|VDDA|VSSA|AVDD|AVSS)$", name, re.I):
            add("stop", "open_pin", f"{who} pin {pin} is connected to nothing", [(ref, n["pin"])], [net], group=("supply", ref))
        elif ic and FEEDBACK.match(name) or ic and not module and re.match(r"(~?\{?(EN|CE|OE|RST|RESET|SHDN)\}?)$", name, re.I):
            add("look", "open_pin", f"{who} pin {pin} is connected to nothing", [(ref, n["pin"])], [net], group=("input", ref))
        elif len(b.pins[ref]) == 2 and PASSIVE.match(ref) and not connector:
            add("look", "open_pin", f"{who} pin {pin} is connected to nothing: one leg of the part hangs free", [(ref, n["pin"])], [net], group=("leg", ref))


def _is_source(b: Board, n: dict[str, str]) -> bool:
    ref, comp, name = n["ref"], b.comps.get(n["ref"], {}), b.name(n)
    if n["type"].startswith("power_out") or re.match(r"(J|P|CON|CN|USB|BT|B|BAT|TB|X|TP|PS|PSU|PWR|PW|G|SC|PV|TR)\d", ref) or _is_connector(comp):
        return True
    if b.is_capacitor(ref) or b.is_resistor(ref):
        return False
    if REGULATOR_OUT.match(name) and not n["type"].startswith("power_in"):
        return True
    if MODULE.search(_text(comp)) and len(b.pins[ref]) > 8:
        return bool(re.search(r"3V3|3\.3|5V|VBUS|VSYS|VOUT|VIN|VBAT|RAW", name, re.I)) and not re.match(r"(VCC|VDD)$", name, re.I)
    # A pin of unknown kind on a part that is not a plain consumer may be where the supply comes from.
    return not SERIES.match(ref) and not PASSIVE.match(ref) and n["type"].split("+")[0] not in ("power_in", "input", "output", "bidirectional", "tri_state", "open_collector") and not SUPPLY_PIN.match(name) and not GROUND_NAME.match(name)


def _own_bias(b: Board, n: dict[str, str]) -> bool:
    """A supply pin the part feeds itself: a converter's VCC or bias output, a charge pump's V+ and V-."""
    name, mine = b.name(n), {b.name(x).upper() for x in b.pins[n["ref"]].values()}
    if re.match(r"(V[+-]|VS[+-]|VCP|CPOUT|VCAP\w*|VDDCORE|VCORE|REGN|VDRV|INTVCC|PVCC|VB(ST|OOT)?|BST|BOOT)$", name, re.I):
        return bool(mine & {"C1+", "CAP+", "C1P", "SW", "SW1", "LX", "PH", "BOOT", "BST"}) or name.upper() not in ("V+", "VS+", "V-", "VS-")
    converter = bool(mine & {"SW", "SW1", "LX", "PH", "PHASE", "BOOT", "BST", "CB"}) and any(re.match(r"P?VIN\d?$|IN\d?$", x) for x in mine)
    return converter and bool(re.match(r"(VCC|VDD|BIAS|VREG|VL|V5)\d*$", name, re.I))


def _supplies(b: Board, add) -> None:
    grounds = {n for n in b.nets if _is_ground(n)}
    main = max(grounds, key=lambda n: len(b.nets[n]), default=None)
    for net, nodes in b.nets.items():
        eaters = [n for n in nodes if b.is_ic(n["ref"]) and not GROUND_NAME.match(b.name(n))
                  and (n["type"].startswith("power_in") or n["type"] != "input" and SUPPLY_PIN.match(b.name(n))) and not _own_bias(b, n)]
        if net in grounds or not eaters or len(nodes) < 2:
            continue
        shown = ", ".join(dict.fromkeys(f"{n['ref']} pin {n['pin']}" + (f" ({b.name(n)})" if b.name(n) else "") for n in eaters[:4])) + (f" and {len(eaters) - 4} more" if len(eaters) > 4 else "")
        short = net if AUTO_NAME.match(net) else net.split("/")[-1]
        others = [n for n in nodes if n not in eaters and n["ref"] not in {e["ref"] for e in eaters}]
        reach = b.reach(net)
        volts = rail_voltage(net)
        twins = [t for t, ns in b.nets.items() if t != net and t not in grounds and rail_voltage(t) in (volts, None) and any(
                 REGULATOR_OUT.match(b.name(n)) or n["type"].startswith("power_out") for n in ns if re.match(r"(U|IC|VR|PS|REG)\d", n["ref"]))] if volts is not None else []
        named = bool(SUPPLY.search(net)) and not AUTO_NAME.match(net)
        sources = [n for far in reach if far not in grounds for n in b.nets.get(far, []) if _is_source(b, n)]
        if sources:
            header = all(re.match(r"(J|P|CN|CON|SERIAL|UART|SWD|X)\d*", n["ref"]) and n["type"].split("+")[0] == "passive" for n in sources)
            same = [t for t in twins if (rail_voltage(t) == volts or re.fullmatch(r"V(CC|DD|OUT)", t.split("/")[-1], re.I)) and any(re.search(r"LDO|1117|regulator|LM78|XC62|AP21|MIC5|HT7", _text(b.comps.get(n["ref"], {})), re.I) and REGULATOR_OUT.match(b.name(n)) for n in b.nets[t])]
            if header and same and volts <= 5.5 and not any(re.match(r"USB|.*PWR|.*POWER", _text(b.comps.get(n["ref"], {})), re.I) for n in sources):
                add("look", "unfed_supply", f"Supply net {short} is fed by no regulator on the board, only by {', '.join(sorted({n['ref'] for n in sources})[:3])}, while the regulator's output is on {same[0].split('/')[-1]}, a separate net. It should feed {shown}",
                    [(n["ref"], n["pin"]) for n in eaters], [net, same[0]])
            continue
        if any((SUPPLY.search(far) or rail_voltage(far) or len(b.nets[far]) > 7) and len(b.nets[far]) > 2 for far in reach - {net} - grounds):
            continue  # fed from another named rail; that rail is judged on its own
        # A part that has another supply pin on a fed net may make this one itself (AVDD, DVDD, VREF, VINT), so only a part
        # with no fed supply pin at all is certain, and a rail several parts share is worth a look.
        def fed_elsewhere(ref: str) -> bool:
            for p, x in b.pins[ref].items():
                other = b.net_of[(ref, p)]
                if other != net and other not in grounds and (x["type"].startswith("power_in") or SUPPLY_PIN.match(b.name(x))) and not GROUND_NAME.match(b.name(x)):
                    if any(_is_source(b, y) for f in b.reach(other) - grounds for y in b.nets.get(f, []) if y["ref"] != ref):
                        return True
            return False
        starved = [n for n in eaters if re.match(r"(P?VIN|V?BAT)\d*$", b.name(n), re.I) or not re.search(r"REF", b.name(n)) and not fed_elsewhere(n["ref"])]
        if not starved and not (named and len({n["ref"] for n in eaters}) > 1):
            continue
        tier = "stop" if starved else "look"
        if others and all(b.is_capacitor(n["ref"]) for n in others):
            far = sorted({b.net_of[(n["ref"], p)] for n in others for p in b.pins[n["ref"]]} - {net} - grounds)
            if far:
                add(tier, "unfed_supply", f"{shown}: the supply net {short} is reached only through capacitors ({', '.join(sorted({n['ref'] for n in others}))[:60]}) from {', '.join(f.split('/')[-1] for f in far[:2])}, so no current gets in",
                    [(n["ref"], n["pin"]) for n in eaters + others], [net, *far[:2]])
                continue
        hint = f"; a regulator does feed {twins[0].split('/')[-1]}, which is a separate net" if twins else ""
        add(tier, "unfed_supply", f"Supply net {short} has no source: nothing on it is a regulator's output, a connector or a battery. It should feed {shown}{hint}",
            [(n["ref"], n["pin"]) for n in eaters], [net, *twins[:1]])
    for net in grounds - {main}:
        if not main or len(b.nets[net]) < 2 and not any(n["type"].startswith("power_in") for n in b.nets[net]):
            continue
        users = [n for n in b.nets[net] if b.is_ic(n["ref"])]
        reach = b.reach(net)
        if users and not (reach & (grounds - {net})) and not any(_is_source(b, n) for f in reach for n in b.nets.get(f, [])):
            if any(b.net_of[(u["ref"], p)] in grounds - {net} for u in users for p in b.pins[u["ref"]]):  # an isolator has two grounds on purpose
                if any(re.search(r"isolat|opto|coupler|ISO\d|ADUM|Si86|digital iso", _text(b.comps.get(u["ref"], {})), re.I) for u in users):
                    continue
            add("stop", "ground_island", f"Ground net {net.split('/')[-1]} ({', '.join(f'{n['ref']} pin {n['pin']} {b.name(n)}'.strip() for n in users[:4])}) is not joined to {main.split('/')[-1]} anywhere on the board",
                [(n["ref"], n["pin"]) for n in users], [net, main])


def _parts(b: Board, add) -> None:
    looped = sorted(ref for ref, pins in b.pins.items() if re.match(r"(R|C|L|D|FB)\d", ref) and len(pins) == 2 and len({b.net_of[(ref, p)] for p in pins}) == 1)
    if looped:
        nets = sorted({b.net_of[(r, p)] for r in looped for p in b.pins[r]})
        add("look", "part_bridged", f"Both legs of {', '.join(looped[:8])}{' and more' if len(looped) > 8 else ''} are on the same net ({', '.join(n.split('/')[-1] for n in nets[:4])}): the part does nothing, or two nets are drawn into one", [(r, p) for r in looped[:8] for p in b.pins[r]], nets[:4])
    negative = any((v := rail_voltage(n)) is not None and v < 0 for n in b.nets)
    for ref, pins in b.pins.items():
        comp = b.comps.get(ref, {})
        text, who = _text(comp), _label(ref, comp)
        roles: dict[str, str] = {}
        for p, n in pins.items():
            roles.setdefault(b.name(n).upper(), p)
        on = lambda role: b.net_of[(ref, roles[role])]
        if b.is_ic(ref):
            for p, n in pins.items():
                net = b.net_of[(ref, p)]
                own_out = [x for x in b.nets[net] if x["ref"] == ref and re.match(r"(V?OUT|SW|LX|PH)\d?$", b.name(x), re.I)]
                if FEEDBACK.match(b.name(n)) and own_out and CONVERTER.search(text) and {x["ref"] for x in b.nets[net]} == {ref}:
                    add("stop", "feedback_open", f"{who} has its switch output pin {own_out[0]['pin']} ({b.name(own_out[0])}) tied straight to its feedback pin {p} ({b.name(n)}) and to nothing else: no coil, and no supply net gets its output", [(ref, p), (ref, own_out[0]["pin"])], [net])
                elif FEEDBACK.match(b.name(n)) and not re.search(r"no_connect", n["type"]) and len(b.nets[net]) > 1:
                    if all(b.is_capacitor(x["ref"]) or x["ref"] == ref or re.match(r"TP\d", x["ref"]) for x in b.nets[net]) and rail_voltage(net) is None:
                        near = sorted({x["ref"] for m in b.nets for x in b.nets[m] if AUTO_NAME.match(m) and len(b.nets[m]) == 2 and all(b.is_resistor(y["ref"]) for y in b.nets[m]) and x["ref"]})
                        add("stop", "feedback_open", f"{who} feedback pin {p} ({b.name(n)}) has no resistor on its net, only {', '.join(sorted({x['ref'] for x in b.nets[net]} - {ref}))}; the output voltage is not set"
                            + (f". {' and '.join(near[:2])} form a divider that reaches nothing" if 0 < len(near) <= 2 else ""), [(ref, p)] + [(r, "") for r in near[:2]], [net])
            for p, n in pins.items():
                net = b.net_of[(ref, p)]
                mates = [x for x in b.nets[net] if x["ref"] != ref]
                if mates and all(b.is_capacitor(x["ref"]) for x in mates) and "no_connect" not in n["type"] and len([x for x in b.nets[net] if x["ref"] == ref]) == 1:
                    if re.match(r"~?\{?(EN|ENA|ENABLE|CE|OE|SHDN|ON/OFF|~\{ON\}/OFF)\}?\d?$", b.name(n), re.I):
                        add("look", "enable_undriven", f"{who} enable pin {p} ({b.name(n)}) has only a capacitor on it ({', '.join(sorted({x['ref'] for x in mates}))}): nothing sets its level", [(ref, p)], [net])
            for p, n in pins.items():
                m = re.search(r"CAN_?([HL])$", b.name(n), re.I)
                other = m and re.search(r"CAN\d?_?([HL])(?![A-Z])", b.net_of[(ref, p)].split("/")[-1], re.I)
                if m and other and m.group(1).upper() != other.group(1).upper():
                    add("stop", "can_lines_swapped", f"{who} pin {p} ({b.name(n)}) is on net {b.net_of[(ref, p)].split('/')[-1]}: the CAN bus lines are exchanged", [(ref, p)], [b.net_of[(ref, p)]], group=("can", ref))
            if NEEDS_DIODE.search(text):
                for p, n in pins.items():
                    if re.match(r"(V?OUT|SW\d?|LX\d?|PH|SWITCH|SWC|OUTPUT)$", b.name(n), re.I):
                        net = b.net_of[(ref, p)]
                        kinds = {x["ref"] for x in b.nets[net]} - {ref}
                        if kinds and not any(re.match(r"L\w*\d", r) for r in kinds) and not any(re.match(r"(J|TP|JP|P)\d", r) for r in kinds):
                            add("stop", "no_coil", f"{who} is a switching converter, and its switch pin {p} ({b.name(n)}) goes straight to {net.split('/')[-1]} ({', '.join(sorted(kinds)[:4])}) with no coil on it", [(ref, p)], [net])
                        elif any(re.match(r"L\w*\d", r) for r in kinds) and not any(re.match(r"(D|CR|Q|SD|SS)\w*\d", r) for r in kinds):
                            add("stop", "no_catch_diode", f"{who} is a buck converter that needs an outside catch diode, and its switch pin {p} ({b.name(n)}) goes only to {', '.join(sorted(kinds)[:4])}: no diode to ground",
                                [(ref, p)] + [(r, "") for r in sorted(kinds) if r.startswith("L")], [net])
        if len(pins) == 2 and b.is_capacitor(ref) and re.search(r"(?<!un)(?<!non-)(?<!non)polar|electrolytic|tantal|\bCP\b|\bC_P|elko|\bCP_", text + " " + str(comp.get("footprint", "")).split(":")[-1], re.I):
            order = sorted(pins)
            plus = next((p for p in order if b.name(pins[p]) in ("+", "A", "POS")), order[0])
            minus = next(p for p in order if p != plus)
            vp, vm = rail_voltage(b.net_of[(ref, plus)]), rail_voltage(b.net_of[(ref, minus)])
            small = re.match(r"\s*(\d+(\.\d+)?)\s*(p|n)|\s*0?\.\d+\s*u", str(comp.get("value", "")), re.I)  # ceramics are often drawn with the polarised symbol
            if vp == 0 and vm is not None and vm > 0 and not small:
                add("stop", "capacitor_reversed", f"{who} is polarised and in backwards: its + pin {plus} is on {b.net_of[(ref, plus)].split('/')[-1]} and its - pin {minus} on {b.net_of[(ref, minus)].split('/')[-1]}", [(ref, plus), (ref, minus)], [b.net_of[(ref, minus)]])
        if len(pins) == 2 and ONE_WAY_TVS.search(text) and {"1", "2"} == set(pins):
            k = roles.get("K") or roles.get("C") or "1"
            vk, va = rail_voltage(b.net_of[(ref, k)]), b.net_of[(ref, "2" if k == "1" else "1")]
            if vk == 0 and (rail_voltage(va) or 0) >= 0 and not _is_ground(va) and not re.search(r"(^|/)-|NEG|VEE|VSS", va, re.I):
                add("stop", "tvs_reversed", f"{who} is a one-directional TVS diode in backwards: its cathode, pin {k}, is on {b.net_of[(ref, k)].split('/')[-1]} and its anode on {va.split('/')[-1]}, so it conducts all the time and shorts the supply", [(ref, "1"), (ref, "2")], [va])
        if re.match(r"(Q|T|TR|VT)\d", ref) and re.search(r"\bpnp\b|q_pnp", text, re.I) and {"C", "E"} <= set(roles) and not negative:
            if rail_voltage(on("E")) == 0 and rail_voltage(on("C")) != 0:
                add("stop", "pnp_low_side", f"{who} is a PNP transistor with its emitter on ground and its collector on {on('C').split('/')[-1]}: it cannot switch a load on the low side, which takes an NPN", [(ref, roles["E"]), (ref, roles["C"])], [on("C")])
        if re.search(r"ESP32(?!-?[CSHP]\d)", text, re.I):
            for p, n in pins.items():
                m = re.search(r"(?:GPIO|IO)(3[4-9])\b", b.name(n), re.I) or re.match(r"(SENSOR_VP|SENSOR_VN)", b.name(n), re.I)
                net = b.net_of[(ref, p)]
                mates = [x for x in b.nets[net] if x["ref"] != ref]
                far = b.reach(net, re.compile(r"^(R|D|LED|JP)\w*\d", re.I)) - {x for x in b.nets if rail_voltage(x) is not None}
                ends = [x for f in far for x in b.nets[f] if x["ref"] != ref]
                driven = [x for x in ends if re.match(r"(Q|T|TR|LED|K|RL|BZ|LS)\d", x["ref"]) and b.name(x).upper() in ("B", "G", "K", "A", "BASE", "GATE", "+", "-", "1", "2")
                          or re.search(r"\bled\b|opto|coupler|relay", _text(b.comps.get(x["ref"], {})), re.I)]
                other = [x for x in ends if not PASSIVE.match(x["ref"]) and x not in driven and not re.match(r"TP\d", x["ref"])]
                if m and mates and driven and not other:
                    add("stop", "input_only_pin_drives", f"{who} pin {p} ({b.name(n)}) can only be an input, but its net {net.split('/')[-1]} is there to drive {', '.join(sorted({x['ref'] for x in driven})[:3])}", [(ref, p)], [net], group=("input-only", ref))
        if re.search(r"ESP32-?C3", text, re.I) and not re.search(r"devkit|xiao|super ?mini|board", text, re.I):
            for p, n in pins.items():
                net = b.net_of[(ref, p)]
                if re.fullmatch(r"(GPIO|IO)(2|8)(/.*)?", b.name(n), re.I) and "no_connect" not in n["type"] and not any(b.is_resistor(x["ref"]) for x in b.nets[net]) and rail_voltage(net) is None:
                    add("look", "strapping_pin_open", f"{who} strapping pin {p} ({b.name(n)}) has no pull-up: it floats at reset, and the chip reads it to decide how to start", [(ref, p)], [net], group=("strap", ref))


def _shorts(b: Board, add) -> None:
    """A signal's net that also holds several parts' supply pins and capacitors: two nets drawn into one."""
    for net, nodes in b.nets.items():
        if AUTO_NAME.match(net) or SUPPLY.search(net) or _is_ground(net) or re.search(r"V(CC|DD|IN|OUT|BUS|BAT|SYS|REF)|\dV|PWR|POWER|RAIL|SUPPLY|BATT|SOLAR|MAINS", net, re.I) or len(nodes) < 6:
            continue
        fed = {n["ref"]: n for n in nodes if not PASSIVE.match(n["ref"]) and not _is_ground(b.name(n)) and re.match(r"(VCC|VDD\w*|VIN|3V3|3\.3V|5V|\+5V|\+3V3|VDDIO|IOVDD|V\+)$", b.name(n), re.I)}
        signals = [n for n in nodes if (b.is_ic(n["ref"])) and re.match(r"(GPIO|IO|D|P[A-K])\d|.*(MOSI|MISO|SCK|SCL|SDA|TXD?|RXD?|CS|RESET|RST)", b.name(n), re.I)]
        caps = {n["ref"] for n in nodes if b.is_capacitor(n["ref"])}
        if len(fed) >= 2 and signals and len(caps) >= 2:
            f = list(fed.values())
            add("stop", "supply_on_signal", f"Signal net {net.split('/')[-1]} ({signals[0]['ref']} pin {signals[0]['pin']} {b.name(signals[0])}) also holds the supply pins of {', '.join(sorted(fed)[:4])} and {len(caps)} capacitors: a supply is shorted to the signal",
                [(n["ref"], n["pin"]) for n in signals[:3] + f[:4]], [net])


def facts(model: dict[str, Any]) -> list[dict[str, Any]]:
    """Every trouble above as ``{tier, rule, says, pins: [[ref, pin]], nets}``, one line for each part and kind."""
    rows: list[dict[str, Any]] = []
    grouped: dict[tuple, dict[str, Any]] = {}

    def add(tier: str, rule: str, says: str, pins: list[tuple[str, str]], nets: list[str], group: tuple | None = None) -> None:
        if any("?" in r for r, _ in pins):
            return
        row = grouped.get((rule, *group)) if group else None
        if row is None:
            row = {"tier": tier, "rule": rule, "says": says, "pins": [], "nets": [], "_all": []}
            rows.append(row)
            if group:
                grouped[(rule, *group)] = row
        row["tier"] = min(row["tier"], tier, key=TIERS.index)
        row["_all"].append((tier, says))
        row["pins"] += [[r, p] for r, p in pins if [r, p] not in row["pins"]]
        row["nets"] += [n for n in nets if n not in row["nets"]]

    b = Board(model)
    _open_pins(b, add)
    _supplies(b, add)
    _parts(b, add)
    _shorts(b, add)
    for row in rows:
        said = [s for _, s in sorted(row.pop("_all"), key=lambda x: TIERS.index(x[0]))]
        if len(said) > 1:
            row["says"] = said[0] + "; the same part: " + "; ".join(re.sub(r"^\S+ (\([^()]*(\([^()]*\))?[^()]*\) )?", "", s) for s in said[1:6]) + (f"; and {len(said) - 6} more" if len(said) > 6 else "")
    return sorted(rows, key=lambda r: TIERS.index(r["tier"]))
