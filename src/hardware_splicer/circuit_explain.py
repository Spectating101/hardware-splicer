"""What each component of a circuit is there for, and how the current and the signals run, worked out from the connections alone.

Input is a parsed KiCad netlist (``kicad_design_review.parse_netlist``) and the net voltages HS can infer
(``net_voltages.infer``). Nothing here reads prose, and no model is asked: a resistor from a signal to a supply holds that
signal high, a transistor whose source lies on ground switches what hangs on its drain. Where the connections do not settle
what a part is for, ``does`` is None and the page says so; what a part's own library entry says of it stands apart, as ``says``.

    PYTHONPATH=src python -m hardware_splicer.circuit_explain BOARD.kicad_sch
"""
from __future__ import annotations

from collections import deque
import json
from pathlib import Path
import re
import sys
from typing import Any

from .kicad_design_review import GROUND, SIGNAL_SUFFIX, SUPPLY, _kind

SCHEMA = "hardware_splicer.circuit.v1"
BOUNDARY = "Worked out from how the parts are connected in the circuit file. It is not a measurement, and does not show that a built board works."

_SWITCH = re.compile(r"^(?:SW\d*|LX\d*|PH\d*|VSW\d*|SW[AB]|LX[AB])$", re.I)
_BOOST = re.compile(r"^(?:C?BST|BTST|BS|BOOT|BOOST|CB|VBST|CBOOT)\d*$", re.I)
_OUT = re.compile(r"^(?:P?V?OUT\d*|VO|VREG\w*|OUTPUT)$", re.I)
_FEEDBACK = re.compile(r"^(?:FB|VFB|ADJ|FEEDBACK)\d*$", re.I)
_REFERENCE = re.compile(r"^(?:A?VREF[+-]?|AREF|REF\w*)$", re.I)
_RESET = re.compile(r"RESET|(?:^|[^A-Z])N?RST", re.I)
_SENSE = re.compile(r"^(?:I?SENSE?\w*|CS[+-PN]?|IS[+-PN]?|ISNS\w*|SNS\w*|IN[+-]|VIN[+-])$", re.I)
_IN = re.compile(r"^(?:V?IN\d*\+?|VI|VS|VCC|VDD|VBUS|PVIN|AVIN)$", re.I)
_CONTROLLER = re.compile(r"\b(?:MCU|microcontroller|SRAM|ATmega|ATtiny|STM32|ESP32|ESP8266|RP2040|RP2350|nRF5|SAMD\d|PIC\d\d|CH32V)", re.I)
# pins whose resistor or capacitor sets something of the chip, and what that is
_SETS = [(re.compile(r"^(?:ILIM|OCSET|IPROG|PROG|ISET\w*|ICHG|IREF|ITERM|RLIM|CL)\d*$", re.I), "how much current it allows"), (re.compile(r"^(?:FSW|RT|FREQ|OSC|ROSC|RT/CLK|TON)\d*$", re.I), "how fast it switches"),
         (re.compile(r"^(?:SS|SS/TR|TR/SS|CSS)\d*$", re.I), "how gently it starts"), (re.compile(r"^(?:COMP|VC|ITH|EAO)\d*$", re.I), "how steadily it regulates"), (re.compile(r"^(?:TS|NTC|THM|TEMP)\d*$", re.I), "when it takes something for too hot or too cold"), (re.compile(r"^(?:REXT|RBIAS|RREF|R_?EXT|BIAS)\d*$", re.I), "the currents it works with inside"), (re.compile(r"^(?:RSET|SET|VSET|MODE\d*|CFG\d*|ADDR?\d*)$", re.I), "one of its settings")]
_FED = re.compile(r"^(?:V\+|V?IN\+|[AD]?V(?:CC|DD|IN|S|SYS|M|BAT|BUS)[A-Z]*\d*|VDD\w*|VCC\w*|PVIN|AVIN)$", re.I)
_RAIL = re.compile(r"(?:^|[/_-])V(?:BUS|BAT|CC|DD|IN|SYS)\w*$", re.I)
_WATCHES = re.compile(r"(?:^|[/_])(?:V?SENSE|V?SNS|MON|MEAS|ADC|FB|DET|PG|PGOOD|EN)[_-]", re.I)  # SENSE_1V35 is not the 1.35 V
_EMPTY = re.compile(r"^(?:NC|DNP|DNF|DNI|N/C|NF)$", re.I)
_SOURCE = re.compile(r"(?<![A-Za-z])(?:IN|INPUT|VIN|DC|USB|BATT?\w*|VBAT|LIPO|POWER|PWR|SUPPLY)(?![a-z])", re.I)
_SINK = re.compile(r"(?<![A-Za-z])(?:V?OUT\w*|OUTPUT|LOAD|LEDS?|MOTORS?|FAN|PUMP|HEATER|SPEAKER|SPK\w*)(?![a-z])", re.I)
_MAKES = re.compile(r"regulator|converter|charger|\bbuck\b|\bboost\b|\bldo\b|step-?(?:up|down)|power supply|dc/?-?dc|\b(?:LM|L|UA|MC|NJM)?78[LMR]?\d\d|\bLM(?:317|337|2596|2576|1117)", re.I)
_UNIT = {"p": 1e-12, "n": 1e-9, "u": 1e-6, "µ": 1e-6, "μ": 1e-6, "m": 1e-3, "": 1.0}


def farads(value: str) -> float | None:
    m = re.match(r"\s*(\d+(?:\.\d+)?)\s*([pnuµμm])(\d*)\s*F?", value or "")
    return float(f"{m[1]}.{m[3]}" if m[3] and "." not in m[1] else m[1]) * _UNIT[m[2]] if m else None


def ohms(value: str) -> float | None:
    m = re.match(r"\s*(\d+(?:\.\d+)?)\s*([RrkKMmΩ]?)(\d*)", value or "")
    if not m:
        return None
    n = float(f"{m[1]}.{m[3]}" if m[3] and "." not in m[1] else m[1])
    return n * {"k": 1e3, "K": 1e3, "M": 1e6, "m": 1e-3}.get(m[2], 1.0)


def says(pattern: re.Pattern[str], pin: str) -> bool:
    """Whether a pin is called so, by any of its names (``ADJ/NC``, ``PC6/RESET``)."""
    return any(pattern.match(x) for x in dict.fromkeys([pin, *pin.split("/")]) if x)


def short(net: str) -> str:
    """A net as a person reads it: without the sheets it lies on."""
    said = re.sub(r"~\{([^}]*)\}", r"\1", (net.rsplit("/", 1)[-1] or net).replace("{slash}", "/"))
    own = re.fullmatch(r"Net-\((.+?)-(.+)\)", said)  # KiCad's own name for a wire that nobody named: the part and the pin it begins at
    return f"the wire at {own[1]} {re.sub(r'^Pad', 'pin ', own[2])}" if own else said


def _and(words: list[str], most: int = 4) -> str:
    words = list(dict.fromkeys(words))
    if len(words) > most:
        words = [*words[:most - 1], f"{len(words) - most + 1} more"]
    return words[0] if len(words) == 1 else f"{', '.join(words[:-1])} and {words[-1]}" if words else ""


def kind_of(ref: str, comp: dict[str, Any]) -> str:
    text = f"{comp.get('lib', '')}:{comp.get('part', '')} {comp.get('description', '')}".lower()
    head = re.match(r"[A-Za-z]+", ref or "")
    head = head[0].upper() if head else ""
    looks = f"{comp.get('value', '')} {comp.get('footprint', '')}".lower()
    if "mountinghole" in text or "mounting hole" in text:
        return "hole"
    if head == "RV" or "potentiometer" in text:
        return "knob"
    if "relay contact" in text:
        return "relay contact"
    if head == "TP" or "testpoint" in text or "test point" in text:
        return "probe point"
    fet = _kind(comp, ref)
    if fet in ("nmos", "pmos"):
        return fet
    if re.search(r"\bnpn\b|q_npn", text):
        return "npn"
    if re.search(r"\bpnp\b|q_pnp", text):
        return "pnp"
    if head == "Q":
        return "transistor"
    if fet == "resistor" or head in ("R", "RL", "RT", "RN", "RS", "TH"):
        return "resistor"
    if head == "C" or re.search(r":c(?:_|\s|$)|capacitor", text):
        return "capacitor"
    if head == "FB" or "ferrite" in text:
        return "ferrite bead"
    if head == "L" or re.search(r":l(?:_|\s|$)|inductor", text):
        return "coil"
    if head in ("F", "PTC") or "fuse" in text:
        return "fuse"
    if head == "LED" or re.search(r"light emitting|:led", text) or head == "D" and re.search(r"(?:^|[^a-z])led(?:[^a-z]|$)", looks):
        return "led"
    if head in ("D", "ZD", "TVS", "CR") or "diode" in text:
        return "tvs" if re.search(r"tvs|transient|esd", text + looks) else "zener" if "zener" in text + looks or re.search(r"\b(?:pdz|bzx|bzt|bzv|bzg|mmsz|mmbz|zmm)\d|\b1n47\d\d", looks) else "diode"
    if re.search(r"oscillator|tcxo|\bxo\b", text) and "crystal unit" not in text:
        return "clock"
    if head in ("Y", "X", "XTAL") and re.search(r"hz|crystal|xtal", looks) or "crystal" in text or "resonator" in text:
        return "crystal"
    if comp.get("lib") == "module":
        return "controller" if _CONTROLLER.search(f"{comp.get('value')} {comp.get('part')}") else "chip"
    if head in ("SW", "S", "BTN") or re.search(r"push button|sw_push", text):
        return "button" if "push" in text else "switch"
    if head in ("JP", "SJ", "NT"):
        return "bridge"
    if head == "K" or "relay" in text:
        return "relay"
    if head in ("J", "P", "CN", "CON", "USB") or re.search(r"connector|header|receptacle", text):
        return "plug"
    if head in ("BT", "BAT"):
        return "battery"
    named = f"{comp.get('value', '')} {comp.get('part', '')}"
    helper = re.search(r"transceiver|sensor|driver|supervis|translat|expander|interface|bridge|converter|regulator|programmer", text)  # it speaks with a controller, and is none
    return "controller" if _CONTROLLER.search(named) or _CONTROLLER.search(str(comp.get("description") or "")) and not helper else "chip"


class Circuit:
    def __init__(self, model: dict[str, Any], volts: dict[str, dict[str, Any]]):
        self.comps = {r: c for r, c in model["components"].items() if not c.get("not_fitted") and not _EMPTY.match(str(c.get("value") or "").strip())}
        self.volts = volts
        self.nets = {n: [x for x in nodes if x["ref"] in self.comps] for n, nodes in model["nets"].items()}
        self.kind = {r: kind_of(r, c) for r, c in self.comps.items()}
        self.at: dict[str, list[tuple[str, str, str]]] = {r: [] for r in self.comps}  # ref -> [(pin, its function, net)]
        for n, nodes in self.nets.items():
            for x in nodes:
                name = x["function"] or next((p["name"] for p in self.comps[x["ref"]].get("pins", []) if p["num"] == x["pin"]), "")
                self.at[x["ref"]].append((x["pin"], "" if name == "~" else re.sub(r"~\{([^}]*)\}", r"\1", name), n))
        for ends in self.at.values():
            ends.sort(key=lambda e: (not e[0].isdigit(), int(e[0]) if e[0].isdigit() else 0, e[0]))
        self.does: dict[str, str] = {}
        self.block: dict[str, str] = {}   # ref -> the part its work belongs to
        for r, k in list(self.kind.items()):  # two transistors in one case, or one with its resistors: its legs are not those of one
            if k in ("nmos", "pmos", "npn", "pnp") and any(re.fullmatch(r"[GDSBCE][12]|[12][GDSBCE]", f, re.I) for _, f, _ in self.at[r]):
                self.kind[r] = "transistor"
        for r, k in self.kind.items():  # a clock of its own is fed; a bare crystal is not
            if k == "crystal" and any(says(_FED, f) for _, f, _ in self.at[r]):
                self.kind[r] = "clock"
        fed = {n for n, nodes in self.nets.items() if not self.ground(n) and any(self.kind[x["ref"]] in ("chip", "controller", "clock") and x["type"] == "power_in" and says(_FED, x["function"]) for x in nodes)}
        lone = {n for n in self.nets if len({x["ref"] for x in self.nets[n] if self.kind[x["ref"]] not in ("capacitor", "probe point")}) < 2}  # one chip and its capacitor: what the chip makes for itself
        self.fed_by: dict[str, str] = {}  # converter -> the net it steps up
        self.supply = {n for n, v in volts.items() if v.get("v") and not _WATCHES.search(n) and v.get("kind") in ("rail", "battery", "regulator")} | (fed - lone) | {n for n in self.nets if n not in lone and (SUPPLY.search(n) or _RAIL.search(n)) and not SIGNAL_SUFFIX.search(n.split("/")[-1]) and not _WATCHES.search(n) and not n.startswith(("Net-(", "unconnected-"))}
        self.supply = {n for n in self.supply if self._carries(n) and not SIGNAL_SUFFIX.search(n.split("/")[-1])}
        self.kind.update({r: "loose" for r, ends in self.at.items() if not ends and self.kind[r] != "hole"})
        self.entry: set[str] = set()      # plugs that no words call a supply, and that can only be one
        self.from_: dict[str, str] = {}   # supply net -> what makes it
        self._supplies()

    # -- small questions
    def ground(self, n: str) -> bool:
        return bool(GROUND.search(n) or re.search(r"(?:^|[/_])VSS\w*$|(?:^|[/_])(?:P?EARTH|CHASSIS|MASSE)$", n, re.I))

    def on(self, net: str, *kinds: str, but: str = "") -> list[str]:
        return list(dict.fromkeys(x["ref"] for x in self.nets[net] if x["ref"] != but and (not kinds or self.kind[x["ref"]] in kinds)))

    def pin(self, ref: str, *names: str) -> str | None:
        """The net on the first pin with one of these names."""
        want = {n.upper() for n in names}
        return next((n for _, f, n in self.at[ref] if f.upper() in want), None)

    def two(self, ref: str) -> tuple[str, str] | None:
        ends = list(dict.fromkeys(n for _, _, n in self.at[ref]))
        return (ends[0], ends[1]) if len(ends) == 2 else None

    def across(self, ref: str, net: str) -> str | None:
        ends = self.two(ref)
        return None if not ends or net not in ends else ends[1] if ends[0] == net else ends[0]

    def call(self, ref: str) -> str:
        """A part as one speaks of it: a plug by what is written beside it."""
        value = str(self.comps[ref].get("value") or "")
        return f"{ref} ({value})" if self.kind[ref] in ("plug", "relay") and value and not re.match(r"Conn_|~", value) else ref

    def level(self, net: str) -> str:
        v = self.volts.get(net) or {}
        if v.get("kind") == "rail" and re.search(r"BUS$", short(net), re.I) and not any("usb" in f"{self.comps[p].get('part')} {self.comps[p].get('footprint')} {self.comps[p].get('value')}".lower() for p, k in self.kind.items() if k == "plug"):
            return short(net)  # 5 V only where there is a USB socket; on a motor board the bus is something else
        return short(net) if re.search(r"\dV|V\d", short(net)) or not v.get("v") else f"{short(net)} ({v['v']:g} V)"

    def chip_pins(self, net: str) -> list[tuple[str, str]]:
        return [(x["ref"], next((f for p, f, _ in self.at[x["ref"]] if p == x["pin"]), "") or f"pin {x['pin']}") for x in self.nets[net] if self.kind[x["ref"]] in ("chip", "controller")]

    def driver(self, net: str, but: str = "") -> tuple[str, str, str | None] | None:
        """(chip, its pin, the resistor between) that works a gate or a light, straight or through one resistor."""
        for r in [None, *self.on(net, "resistor", but=but)]:
            there = net if r is None else self.across(r, net)
            if there is None or there in self.supply or self.ground(there):
                continue
            for ref, name in self.chip_pins(there):
                if ref != but:
                    return ref, name, r
        return None

    def works(self, ref: str) -> str:
        return "base" if self.kind[ref] in ("npn", "pnp") else "gate"

    def legs(self, ref: str) -> tuple[str | None, str | None, str | None]:
        """(gate, drain, source), or the base, collector and emitter."""
        return (self.pin(ref, "G", "GATE", "B", "BASE"), self.pin(ref, "D", "DRAIN", "C", "COLLECTOR"), self.pin(ref, "S", "SOURCE", "E", "EMITTER"))

    def source(self, ref: str) -> bool:
        """Whether power comes in here, by what is written beside it: a battery, or a plug called IN, DC, USB, BAT."""
        c = self.comps[ref]
        if self.kind[ref] == "plug" and _SINK.search(re.sub(r"[_/+-]", " ", str(c.get("value") or ""))):
            return False
        return ref in self.entry or self.kind[ref] == "battery" or self.kind[ref] == "plug" and bool(_SOURCE.search(re.sub(r"[_/+-]", " ", str(c.get("value") or ""))) or re.search(r"barrel|dc_?jack|usb", f"{c.get('part')} {c.get('footprint')}", re.I))

    def sets(self, net: str) -> tuple[str, str, str] | None:
        """(chip, its pin, what is set by it) where a net only leads to a pin that takes a setting."""
        pins = self.chip_pins(net)
        return next(((ref, f, what) for ref, f in pins for way, what in _SETS if says(way, f)), None) if len(pins) == 1 and net not in self.supply else None

    @staticmethod
    def _set(s: tuple[str, str, str]) -> str:
        return f"Sets one of the settings of {s[0]}, by its pin {s[1]}" if s[2] == "one of its settings" else f"Sets {s[2].replace('it ', s[0] + ' ', 1)}, by its pin {s[1]}"

    def _carries(self, n: str) -> bool:
        """Whether a net that is called like a supply can be one: something on it gives or takes power. "SEL_9V" between a switch and a resistor is not 9 V."""
        if n.rsplit("/", 1)[-1].startswith("+"):
            return True  # KiCad's own power symbol
        for x in self.nets[n]:
            kind = self.kind[x["ref"]]
            f = next((f for p, f, m in self.at[x["ref"]] if p == x["pin"] and m == n), "")
            if kind in ("plug", "battery", "coil", "fuse", "ferrite bead", "relay", "relay contact", "transistor") or kind in ("chip", "controller", "clock") and (not f or x["type"] in ("power_in", "power_out") or says(_FED, f) or says(_IN, f) or says(_OUT, f)) or kind in ("nmos", "pmos", "npn", "pnp") and n != self.legs(x["ref"])[0]:
                return True
        return False

    # -- which nets carry the power, and what makes them
    def _supplies(self) -> None:
        for ref in self.comps:  # a socket or a battery of two poles feeds the one that is not ground
            live = {n for _, _, n in self.at[ref] if not self.ground(n)}
            if self.source(ref) and len(live) == 1 and any(self.ground(n) for _, _, n in self.at[ref]):
                self.supply |= live
        for ref in [r for r, k in self.kind.items() if k in ("chip", "controller")]:
            pins = self.at[ref]
            own = [n for p, f, n in pins if not self.ground(n) and (says(_OUT, f) or any(x["ref"] == ref and x["pin"] == p and x["type"] == "power_out" for x in self.nets[n]))]
            coils = [(c, far) for _, f, sw in pins if says(_SWITCH, f) for c in self.on(sw, "coil") if (far := self.across(c, sw)) and not self.ground(far)]
            for coil, far in dict.fromkeys(coils):
                over = [k for sw in {n for _, f, n in pins if says(_SWITCH, f)} for d in self.on(sw, "diode") if self.pin(d, "A", "+") == sw and (k := self.pin(d, "K", "C", "-")) and k != far and not self.ground(k)]
                up = [n for _, f, n in pins if says(_OUT, f) and not re.match(r"VREG", f, re.I) and n != far and not self.ground(n)] or over
                if not up and any(self.source(p) for p in self.on(far, "plug", "battery")):  # it works on a battery, and where to is not written on its pins
                    self.does[coil], self.block[coil] = f"The store of the switching converter {ref}", ref
                    continue  # gives out elsewhere than behind the coil: it steps up
                if up:
                    self.fed_by[ref] = far
                for out in up[:1] or [far]:
                    self.supply |= {out, far}
                    self.from_.setdefault(out, ref)
                    if any(says(_SWITCH, f) or re.fullmatch(r"(?:LX|SW|L)[12AB]", f, re.I) for _, f, m in pins if m == far):  # switched at both ends
                        self.does[coil] = f"The store of the switching converter {ref}, that can step up and down"
                        self.supply -= {far, out} & {n for n in (far, out) if n == far}
                        self.from_.pop(far, None)
                        self.fed_by.pop(ref, None)
                        self.block[coil] = ref
                        continue
                    self.does[coil] = f"The store of the switching converter {ref}: {'lifts ' + self.level(far) + ' to ' + self.level(out) if up else 'turns its fast switching into a steady ' + self.level(out)}"
                    self.block[coil] = ref
            if not coils and self.kind[ref] == "chip":
                for out in dict.fromkeys(n for n in own if n in self.supply or (self.volts.get(n) or {}).get("kind") == "regulator" or _MAKES.search(f"{self.comps[ref].get('description') or ''} {self.comps[ref].get('value') or ''}")):
                    self.supply.add(out)
                    self.from_.setdefault(out, ref)
        for ref in dict.fromkeys(self.from_.values()):
            self.supply |= {n for _, f, n in self.at[ref] if says(_IN, f) and not self.ground(n)}
        # along whatever stands in line with a supply: towards the socket, and away from it
        todo = deque(sorted(self.supply))
        while todo:
            net = todo.popleft()
            for ref in self.on(net, "fuse", "ferrite bead", "pmos", "diode", "bridge", "switch"):
                there = self._before(ref, net)
                if not there or self.ground(there) or there not in self.supply and self.chip_pins(there) and self.kind[ref] not in ("ferrite bead", "fuse"):
                    continue
                if there not in self.supply:
                    self.supply.add(there)
                    todo.append(there)
                if self.kind[ref] == "diode":
                    into, out = there, net
                else:  # looks the same from both sides, as two transistors back to back do: the side with the socket, or with what makes the supply, comes first
                    mine, theirs = (any(self.source(p) for p in self.on(n, "plug", "battery")) or n in self.from_ and self.from_[n] != ref for n in (net, there))
                    if mine == theirs and self.kind[ref] != "pmos":
                        continue
                    into, out = (net, there) if mine and not theirs else (there, net)
                if out not in self.from_ and into not in self._after(out):
                    self.from_[out] = ref

        for net in self.supply - set(self.from_):
            poles = [p for p in self.on(net, "plug") if len({n for _, _, n in self.at[p]}) == 2 and any(self.ground(n) for _, _, n in self.at[p])]
            if len(poles) == 1 and not any(self.source(p) for p in self.on(net, "plug", "battery")):
                self.entry.add(poles[0])

    def _after(self, net: str) -> set[str]:
        """The supplies that come out of this one."""
        out, todo = set(), [net]
        while todo:
            n = todo.pop()
            for made, ref in self.from_.items():
                if made not in out and made != n and any(x == n for _, _, x in self.at[ref]):
                    out.add(made)
                    todo.append(made)
        return out

    def _before(self, ref: str, net: str) -> str | None:
        """The net on the side of ``ref`` from which ``net`` is fed, or None where the part does not stand in line."""
        kind = self.kind[ref]
        if kind == "pmos":
            _, d, s = self.legs(ref)
            return d if s == net and d else s if d == net else None
        if kind == "diode":
            a, k = self.pin(ref, "A", "+"), self.pin(ref, "K", "C", "-")
            if k != net or not a or self._switched(a):
                return None
            # a diode from a signal up to a supply only clamps it: power comes this way where a socket, a battery or a fuse stands before it
            feeds = a in self.supply or self.on(a, "fuse", "battery") or any(self.source(p) or len({n for _, _, n in self.at[p]}) == 2 and any(self.ground(n) for _, _, n in self.at[p]) for p in self.on(a, "plug"))
            return a if feeds else None
        return self.across(ref, net)

    def _switched(self, net: str) -> str | None:
        """The transistor that joins this net to ground, if there is one."""
        return next((q for q in self.on(net, "nmos", "npn") if self.legs(q)[1] == net and self.legs(q)[2] and self.ground(self.legs(q)[2])), None)

    # -- what each is for
    def explain(self) -> None:
        for kind in ("nmos", "npn", "pmos", "pnp", "chip", "controller", "crystal", "clock", "fuse", "ferrite bead", "diode", "zener", "tvs", "led", "plug", "button", "switch", "relay", "relay contact", "resistor", "capacitor", "coil", "bridge", "hole", "probe point", "battery"):
            for ref in [r for r, k in self.kind.items() if k == kind]:
                say = getattr(self, "_" + kind.replace(" ", "_"), None)
                if say and ref not in self.does and (words := say(ref)):
                    self.does[ref] = words

    def _loads(self, net: str, but: str) -> str:
        there = self.on(net, "plug", "relay", "coil", "led", but=but)
        return _and([self.call(r) for r in there])

    def _nmos(self, ref: str) -> str | None:
        gate, drain, source = self.legs(ref)
        if not (gate and drain and source and self.ground(source)):
            return None
        works, load = self.driver(gate, ref), self._loads(drain, ref)
        self.block[ref] = next(iter(self.on(drain, "plug", "relay")), ref)
        by = f", when {works[0]} makes {works[1]} high" if works else ""
        return f"Switches {load} on{by}: it joins {short(drain)} to ground" if load else f"Joins {short(drain)} to ground{by}"

    _npn = _nmos

    def _pmos(self, ref: str) -> str | None:
        gate, drain, source = self.legs(ref)
        if not (gate and drain and source):
            return None
        down = [r for r in self.on(gate, "resistor") if (there := self.across(r, gate)) and self.ground(there)]
        alone = {self.kind[x] for x in self.on(gate, but=ref)} <= {"resistor", "zener", "capacitor", "tvs", "probe point"}
        if drain in self.supply and source in self.supply and down and alone and not self.driver(gate, ref):
            self.block[ref] = "power"
            return f"Guards against a supply plugged in the wrong way round: it lets current from {short(drain)} to {short(source)} only when plus and minus are right"
        works = self.driver(gate, ref)
        if source in self.supply and works:
            start, end = (drain, source) if self.from_.get(source) == ref else (source, drain)
            return f"Switches {self.level(start)} through to {short(end)}, when {works[0]} pulls its {self.works(ref)} low by {works[1]}"
        return None

    def _pnp(self, ref: str) -> str | None:
        return self._pmos(ref)

    def _chip(self, ref: str) -> str | None:
        made = [n for n, by in self.from_.items() if by == ref]
        self.block[ref] = ref
        plain = len({p for p, _, _ in self.at[ref]}) <= 8 and any(says(_IN, f) for _, f, _ in self.at[ref]) and any(says(_OUT, f) for _, f, _ in self.at[ref])  # in, out, ground and little else: a regulator, whatever it is called
        if made and not plain and not _MAKES.search(f"{self.comps[ref].get('description') or ''} {self.comps[ref].get('value') or ''}") and not any(says(_SWITCH, f) for _, f, _ in self.at[ref]):
            return f"Besides its own work it gives {_and([self.level(n) for n in made])}"
        if made:
            fed = self.fed(ref)
            self.block[ref] = ref
            return f"Makes {_and([self.level(n) for n in made])}{f' out of {self.level(fed)}' if fed else ''}"
        return None

    def _controller(self, ref: str) -> str | None:
        self.block[ref] = ref
        reads, works = [], []
        for _, f, n in self.at[ref]:
            if n in self.supply or self.ground(n) or n.startswith("unconnected-") or len(self.nets[n]) < 2 or _RESET.search(f):
                continue
            gates = [q for r in [None, *self.on(n, "resistor")] for g in [n if r is None else self.across(r, n)] if g for q in self.on(g, "nmos", "pmos", "npn", "pnp") if self.legs(q)[0] == g]
            lights = [x for r in [None, *self.on(n, "resistor")] for g in [n if r is None else self.across(r, n)] if g and g not in self.supply and not self.ground(g) for x in self.on(g, "led")]
            if gates or lights:
                works += [self._loads(d, q) or q for q in gates if (d := self.legs(q)[1])] + lights
            elif self.on(n, "button", "switch") or self.on(n, "plug") and any((t := self.across(r, n)) and t in self.supply for r in self.on(n, "resistor")):
                reads += [self.call(r) for r in self.on(n, "button", "switch", "plug")]
        said = [f"reads {_and(reads, 6)}" if reads else "", f"works {_and(works, 6)}" if works else ""]
        return f"Runs the program: {' and '.join(s for s in said if s)}" if any(said) else "Runs the program"

    def _crystal(self, ref: str) -> str | None:
        chips = list(dict.fromkeys(r for _, _, n in self.at[ref] if not self.ground(n) for r, _ in self.chip_pins(n)))
        if not chips:
            return None
        self.block[ref] = chips[0]
        return f"Gives {_and(chips)} its beat, {self.comps[ref].get('value')}"

    def _clock(self, ref: str) -> str | None:
        gets = _and([r for _, f, n in self.at[ref] if n not in self.supply and not self.ground(n) for r, _ in self.chip_pins(n)])
        self.block[ref] = ref
        return f"A clock of its own: gives {gets} the beat{f", {self.comps[ref].get('value')}" if re.search('[0-9]', str(self.comps[ref].get('value') or '')) else ''}" if gets else None

    def _fuse(self, ref: str) -> str | None:
        ends = self.two(ref)
        if not ends:
            return None
        self.block[ref] = "power"
        self.block[ref] = "power"
        plug = next((p for n in ends for p in self.on(n, "plug", "battery") if self.source(p)), None)
        far = next((p for n in ends for p in self.on(n, "plug") if p != plug and n not in {m for _, _, m in self.at[plug]}), None) if plug else None
        again = re.search(r"poly|resettable|ptc", f"{self.comps[ref].get('part')} {self.comps[ref].get('description')}", re.I)
        return f"Breaks the way{f' from {self.call(plug)}' if plug else ''}{f' to {self.call(far)}' if far else ''} when too much current is drawn{f" (it is marked {value})" if (value := self.comps[ref].get('value')) else ''}{'; it closes again once it has cooled' if again else ''}"

    def _ferrite_bead(self, ref: str) -> str | None:
        ends = self.two(ref)
        return f"Keeps fast noise from passing between {short(ends[0])} and {short(ends[1])}" if ends else None

    def _diode(self, ref: str) -> str | None:
        a, k = self.pin(ref, "A", "+"), self.pin(ref, "K", "C", "-")
        if not (a and k):
            return None
        q = self._switched(a)
        if q and k in self.supply:
            load = self._loads(a, ref)
            self.block[ref] = self.block.get(q, q)
            return f"Gives the current of {load or short(a)} a way round when {q} switches off, or its voltage would leap and kill {q}"
        if any(says(_SWITCH, f) for r in self.on(a, "chip", "controller") for _, f, n in self.at[r] if n == a) and k in self.from_ and (coil := next(iter(self.on(a, "coil")), None)):
            self.block[ref] = self.from_[k]
            return f"Passes each push of the coil {coil} on to {short(k)}, and lets nothing back"
        if self.ground(a) and k in self.supply:
            self.block[ref] = "power"
            return f"Conducts only when {short(k)} is plugged in the wrong way round"
        if a in self.supply and k in self.supply:
            return f"Lets current pass only from {short(a)} to {short(k)}"
        return None

    def _zener(self, ref: str) -> str | None:
        ends = self.two(ref)
        if not ends:
            return None
        for q in (q for n in ends for q in self.on(n, "nmos", "pmos") if self.legs(q)[0] == n):
            if self.legs(q)[2] in ends:
                self.block[ref] = self.block.get(q, q)
                value = str(self.comps[ref].get("value") or "")
                return f"Holds the gate of {q} within what it stands{f': never more than about {value} from its source' if re.match(r'[0-9.]+ ?V', value) else ''}"
        return self._tvs(ref)

    def _tvs(self, ref: str) -> str | None:
        live = [n for n in dict.fromkeys(n for _, _, n in self.at[ref]) if not self.ground(n) and not n.startswith("unconnected-")]
        if not live or not any(self.ground(n) for _, _, n in self.at[ref]):
            return None
        self.block[ref] = "power" if live[0] in self.supply else next(iter(self.on(live[0], "plug")), ref)
        return f"Leads voltage peaks on {_and([short(n) for n in live])} to ground before they reach the other parts"

    def _led(self, ref: str) -> str | None:
        a, k = self.pin(ref, "A", "+"), self.pin(ref, "K", "C", "-")
        if not (a and k):
            return None
        for net, high in ((a, True), (k, False)):
            other = k if high else a
            rests = self.ground(other) if high else other in self.supply or any((t := self.across(r, other)) in self.supply for r in self.on(other, "resistor"))
            works = self.driver(net, ref)
            if works and rests:
                self.block[ref] = ref
                return f"A light that {works[0]} works by {works[1]}: on when that is {'high' if high else 'low'}"
            if high and rests:
                fed = next((t for r in self.on(a, "resistor") if (t := self.across(r, a)) in self.supply), a if a in self.supply else None)
                if fed:
                    self.block[ref] = ref
                    return f"A light that is on while {self.level(fed)} is there"
        return None

    def _relay_contact(self, ref: str) -> str | None:
        com, no, nc = (next((n for p, _, n in self.at[ref] if re.search(rf"\b{x}\b", p, re.I)), None) for x in ("COM", "NO", "NC"))
        if com and (no or nc):
            return " and ".join(x for x in (f"Joins {short(com)} to {short(no)} while its relay is on" if no else "", f"{'joins' if no else 'Joins'} {short(com)} to {short(nc)} while its relay is off" if nc else "") if x)
        return None

    def _reads(self, net: str) -> str:
        pins = self.chip_pins(net)
        return f"{pins[0][0]} reads it on {pins[0][1]}" if pins else ""

    def _plug(self, ref: str) -> str | None:
        words = []
        self.block[ref] = self.block.get(ref, ref)
        for pin, _, n in self.at[ref]:
            if n.startswith("unconnected-"):
                continue
            q = self._switched(n)
            words.append(f"{pin} ground" if self.ground(n) else f"{pin} {short(n)}, joined to ground by {q}" if q else f"{pin} {self.level(n)}")
        nets = {n for _, _, n in self.at[ref]}
        if self.source(ref) and len(nets) == 2 and any(self.ground(n) for n in nets):
            self.block[ref] = "power"
            return f"Where the power comes in. Pins: {', '.join(words)}"
        return f"Where something is plugged in. Pins: {', '.join(words)}" if len(words) <= 6 else f"Where something is plugged in: {len(words)} pins"

    def _button(self, ref: str) -> str | None:
        nets = list(dict.fromkeys(n for _, _, n in self.at[ref]))
        live = [n for n in nets if not self.ground(n)]
        if len(live) == 2 == len(nets):
            closed = any(re.search(r"\bNC\b", p) for p, _, _ in self.at[ref])
            return f"{'Breaks the way between' if closed else 'Joins'} {short(live[0])} and {short(live[1])} while it is pressed" if self.kind[ref] == "button" else f"Joins {short(live[0])} and {short(live[1])} while it is closed"
        if len(live) != 1 or len(nets) < 2:
            return None
        self.block[ref] = ref
        reads = self._reads(live[0])
        return f"Joins {short(live[0])} to ground while it is {'pressed' if self.kind[ref] == 'button' else 'closed'}{f'; {reads}' if reads else ''}"

    _switch = _button

    def _resistor(self, ref: str) -> str | None:
        ends = self.two(ref)
        if not ends:
            return None
        a, b = ends
        if re.search(r"thermistor|\bntc\b|\bptc\b", f"{self.comps[ref].get('value')} {self.comps[ref].get('part')} {self.comps[ref].get('description')}", re.I):
            reads = next((self._reads(n) for n in ends if not self.ground(n) and self._reads(n)), "")
            return f"Changes its resistance with the heat{'; ' + reads if reads else ''}"
        value = ohms(str(self.comps[ref].get("value") or ""))
        if value == 0:
            return f"A bridge: joins {short(a)} and {short(b)}"
        for n, other in ((a, b), (b, a)):
            if (leds := self.on(n, "led")) and set(self.on(n, but=ref)) == set(leds):
                self.block[ref] = self.block.get(leds[0], leds[0])
                return f"Holds the current through {_and(leds)} down to what {'it stands' if len(leds) == 1 else 'they stand'}"
            q = next((q for q in self.on(n, "nmos", "pmos", "npn", "pnp") if self.legs(q)[0] == n), None) if n not in self.supply and not self.ground(n) else None
            if q:
                foot = self.legs(q)[2]
                low = self.kind[q] in ("nmos", "npn")
                known = bool(foot) and (self.ground(foot) if low else foot in self.supply)  # on or off can be said only where its foot stands on ground, or on the supply
                self.block[ref] = self.block.get(q, q)
                if self.ground(other):
                    works = self.driver(n, q)
                    return f"Pulls the {self.works(q)} of {q} to ground{': ' + ('it stays off until ' + works[0] + ' switches it on' if low else 'that switches it on') if known and (works or not low) else ''}"
                if other in self.supply:
                    return f"Pulls the {self.works(q)} of {q} up to {self.level(other)}{': ' + ('that switches it on' if low else 'it stays off until something pulls it down') if known else ''}"
                if (pin := next(iter(self.chip_pins(other)), None)):
                    return f"Between {pin[0]} ({pin[1]}) and the {self.works(q)} of {q}: {'lets only the little current through that it needs' if self.kind[q] in ('npn', 'pnp') else 'softens the short rush of current when it switches'}"
        if value is not None and value < 1 and any(says(_SENSE, f) for n in ends for r in self.on(n, "chip", "controller") for _, f, m in self.at[r] if m == n):
            return f"Measures the current between {short(a)} and {short(b)}: the small voltage across it is read"
        if a in self.supply and b in self.supply:
            into = next((n for n in ends if n in self.from_ or SUPPLY.search(n) or any(self.source(p) for p in self.on(n, "plug", "battery"))), a)
            far = b if into == a else a
            store = next((c for c in self.on(far, "capacitor") if (t := self.across(c, far)) and self.ground(t)), None)
            self.block[ref] = next((x for x, _ in self.chip_pins(far)), "power")
            return f"Feeds {short(far)} from {self.level(into)}{'; so small a resistor is there to measure the current by' if 0 < (value or 0) < 1 else ''}{f'; with {store} it keeps noise out' if store and (value or 0) >= 1 else ''}"
        for n, other in ((a, b), (b, a)):
            if self.ground(other) and value and 4500 <= value <= 6000 and (usb := next((p for p in self.on(n, "plug") if any(m == n and re.match(r"^CC[12]?$", f, re.I) for _, f, m in self.at[p])), None)):
                self.block[ref] = usb
                return f"Tells the supply at {self.call(usb)} that something is plugged in and wants 5 V"
            if (set_ := self.sets(n)) and not says(_FEEDBACK, set_[1]):
                self.block[ref] = set_[0]
                return self._set(set_) if self.ground(other) or other in self.supply or set_[1].upper().startswith("COMP") else None if set_[2] == "one of its settings" else f"Belongs to the pin {set_[1]} of {set_[0]}, that sets {set_[2]}"
        for n, other in ((a, b), (b, a)):
            if n in self.supply or self.ground(n):
                continue
            fb = next(((r, f) for r, f in self.chip_pins(n) if says(_FEEDBACK, f)), None)
            partner = next((r for r in self.on(n, "resistor", but=ref) if (t := self.across(r, n)) and (self.ground(t) or t in self.supply) and self.ground(t) != self.ground(other)), None)
            if fb:
                self.block[ref] = fb[0]
                partner = partner or next(iter(self.on(n, "resistor", but=ref)), None)
            if fb and partner:
                return f"With {partner} sets how much {fb[0]} gives out"
            if partner and (self.ground(other) or other in self.supply):
                up = other if other in self.supply else self.across(partner, n)
                v = (self.volts.get(n) or {}).get("v")
                full = (self.volts.get(up) or {}).get("v")
                if v and full and v > 0.97 * full:
                    return f"With {partner} takes {self.level(up)} to {short(n)}, where it can be measured"
                return f"With {partner} divides {self.level(up)} down{f' to about {v:g} V' if v else ''} on {short(n)}"
            down = self.on(n, "resistor", but=ref)
            foot = ref if self.ground(other) else next((x for x in down if (t := self.across(x, n)) and self.ground(t)), None)
            tops = [x for x in [ref, *down] if x != foot and (t := self.across(x, n)) and not self.ground(t)]
            if foot and len(tops) == 1 and (pin := next(iter(self.chip_pins(n)), None)) and not self.chip_pins(self.across(tops[0], n)):  # two resistors from a voltage to ground, with a pin at their middle
                self.block[ref] = pin[0]
                return f"With {tops[0] if ref == foot else foot} divides {short(self.across(tops[0], n))} down, so that {pin[0]} can read it on {pin[1]}"
            for r in self.on(n, "plug", "button", "switch"):
                self.block.setdefault(ref, r)
            if (pin := next(iter(self.chip_pins(n)), None)) and ref not in self.block:
                self.block[ref] = pin[0]
            if not any(self.kind[x] not in ("capacitor", "probe point") for x in self.on(n, but=ref)) and (caps := self.on(n, "capacitor")):
                return f"With {_and(caps)} makes a filter: it lets some frequencies pass better than others"
            who = f", which {self._reads(n).replace(' reads it', ' reads')}," if self._reads(n) else ""
            if other in self.supply:
                return f"Holds {short(n)}{who} at {self.level(other)} while nothing pulls it low"
            if self.ground(other):
                return f"Holds {short(n)}{who} at ground while nothing pulls it high"
        if self.ground(a) != self.ground(b) and (b if self.ground(a) else a) in self.supply:
            return f"Lets {short(b if self.ground(a) else a)} run empty when the power is off"
        both = next((c for c, _ in self.chip_pins(a) if any(x == c for x, _ in self.chip_pins(b))), None)
        if both and len(self.on(a)) == 2 == len(self.on(b)):
            self.block[ref] = both
            names = [f for _, f, n in self.at[both] if n in ends]
            return f"Sets how strongly {both} amplifies, by its pins {_and(names)}" if all(re.match(r"R_?G", f, re.I) for f in names) else f"Works with {both}, between its pins {_and(names)}"
        beside = [x for x in self.on(a, but=ref) if x in self.on(b) and self.two(x)]
        return f"Lies across {_and(beside)}, between {short(a)} and {short(b)}" if beside else f"Stands in line between {short(a)} and {short(b)}"

    def _capacitor(self, ref: str) -> str | None:
        ends = self.two(ref)
        if not ends:
            return None
        names = [(r, f) for n in ends for r in self.on(n, "chip", "controller") for _, f, m in self.at[r] if m == n]
        boost = next((r for r, f in names if says(_BOOST, f)), None)
        if boost and any(r == boost and says(_SWITCH, f) for r, f in names):
            self.block[ref] = boost
            return f"Lifts the drive of the upper switch inside {boost} above its supply"
        if not (self.ground(ends[0]) or self.ground(ends[1])):
            both = next((q for q in dict.fromkeys(q for q, _ in names) if {m for q2, f, m in ((q, f, m) for _, f, m in self.at[q]) if m in ends} == set(ends)), None)
            if both:
                self.block[ref] = both
                return f"Works with {both}, between its pins {_and([f for _, f, m in self.at[both] if m in ends])}"
            return f"Lets only changes pass between {short(ends[0])} and {short(ends[1])}"
        n = ends[1] if self.ground(ends[0]) else ends[0]
        if self.ground(n):
            return None
        if n in self.supply:
            self.block[ref] = self.from_.get(n) if self.kind.get(self.from_.get(n, ""), "") == "chip" else "power"
            big = farads(str(self.comps[ref].get("value") or ""))
            return f"Takes short spikes off {self.level(n)}, close to the chips that make them" if big is not None and big < 2e-6 else f"A store on {self.level(n)}: covers the moments when much current is drawn"
        crystal = next(iter(self.on(n, "crystal")), None)
        if crystal:
            self.block[ref] = self.block.get(crystal, crystal)
            return f"Belongs to the crystal {crystal}: with it the crystal starts and keeps its beat"
        for r in self.on(n, "plug", "button", "switch"):
            self.block.setdefault(ref, r)
        if (pin := next(iter(self.chip_pins(n)), None)):
            self.block.setdefault(ref, pin[0])
            if (set_ := self.sets(n)):
                return self._set(set_)
            if says(_REFERENCE, pin[1]):
                return f"Keeps the voltage that {pin[0]} measures against ({short(n)}) quiet"
            if not self.on(n, "plug", "button", "switch", "resistor"):
                return f"Holds the pin {pin[1]} of {pin[0]} steady against ground"
            if any(says(_OUT, f) or says(_FED, f) for _, f in self.chip_pins(n)):
                return f"A store on {short(n)}: covers the moments when much current is drawn"
        with_ = self.on(n, "resistor")
        if not pin and with_ and (set_ := next((x for q in with_ if (t := self.across(q, n)) and (x := self.sets(t))), None)):
            self.block[ref] = set_[0]
            return f"With {with_[0]} it belongs to the pin {set_[1]} of {set_[0]}, that sets {set_[2]}"
        return f"Smooths {short(n)}{f' together with {with_[0]}' if with_ else ''}: a short bounce or spike does not get through"

    def _probe_point(self, ref: str) -> str | None:
        return f"A place for a probe, on {_and([short(n) for _, _, n in self.at[ref]])}" if self.at[ref] else None

    def _hole(self, ref: str) -> str | None:
        return "A hole for a screw"

    # -- the whole
    def net_says(self, n: str) -> str:
        if self.ground(n):
            return "The way back for all current. Every voltage is counted from here"
        by = self.from_.get(n)
        if n in self.supply:
            uses = [r for r in self.on(n, "chip", "controller", "plug", "relay") if r != by]
            come = f"made by {by}" if by and self.kind[by] in ("chip", "controller") else f"comes through {by}" if by else f"comes in at {self.call(p)}" if (p := next((p for p in self.on(n, "plug", "battery") if self.source(p)), None)) else ""
            uses = [u for u in uses if not come.endswith(self.call(u))]
            return "; ".join(x for x in (f"Carries power, {come}" if come else "Carries power", f"feeds {_and([self.call(u) for u in uses], 6)}" if uses else "") if x)
        q = self._switched(n)
        if q:
            return f"Joined to ground by {q} when it is on"
        pins = self.chip_pins(n)
        own = next((q for q in self.on(n, "nmos", "pmos", "npn", "pnp") if self.legs(q)[0] == n), None)
        ends = [(None, n)] + [(r, t) for r in self.on(n, "resistor") if (t := self.across(r, n)) and t not in self.supply and not self.ground(t)]
        for _, there in ends if len(pins) == 1 else []:  # what a pin of a chip is wired to work
            q = next((q for q in self.on(there, "nmos", "pmos", "npn", "pnp") if self.legs(q)[0] == there), None)
            if q and str(self.does.get(q, "")).startswith("Switches"):
                return f"Carries the command of {pins[0][0]} ({pins[0][1]}) to {q}, which {self.does[q].split(',')[0].split(' on:')[0].replace('Switches', 'switches', 1)}"
            if (led := next(iter(self.on(there, "led")), None)) and str(self.does.get(led, "")).startswith(f"A light that {pins[0][0]} works"):
                return f"Carries the command of {pins[0][0]} ({pins[0][1]}) to the light {led}"
        if own and str(self.does.get(own, "")).startswith("Switches"):
            return f"The {self.works(own)} of {own}: what stands here switches it"
        told = next((x for x in self.on(n, "plug", "button", "switch") if {m for _, _, m in self.at[x]} - {n} and all(self.ground(m) for _, _, m in self.at[x] if m != n)), None)
        if told and pins and any((t := self.across(r, n)) and t in self.supply for r in self.on(n, "resistor")):
            return f"Tells {pins[0][0]} ({pins[0][1]}) about {self.call(told)}: high while it is open, low while it is closed to ground"
        others = [self.call(r) for r in self.on(n) if self.kind[r] not in ("chip", "controller", "capacitor")]
        return f"A signal between {_and([f'{r} ({f})' for r, f in pins] + others, 5)}" if len(pins) + len(others) > 1 else "A signal"

    def way(self) -> list[dict[str, Any]]:
        """How the power runs, step by step: a net, and the part that leads to it."""
        def came(net: str) -> str | None:  # where several look alike, HS does not say which it is
            there = [p for p in self.on(net, "plug", "battery") if self.source(p)]
            return there[0] if len(there) == 1 else None

        starts = sorted(n for n in self.supply if n not in self.from_ and came(n))
        out, seen = [], set()

        def go(net: str, by: str | None, after: str | None) -> None:
            if net in seen:
                return
            seen.add(net)
            out.append({"net": net, "by": by, "after": after})
            for made, ref in self.from_.items():
                if made != net and any(x == net for _, _, x in self.at[ref]) and (self._before(ref, made) == net if self.kind[ref] in ("fuse", "ferrite bead", "pmos", "diode", "bridge", "switch") else net == self.fed(ref)):
                    go(made, ref, net)
        for n in starts:
            go(n, came(n), None)
        return out if len(out) > 1 else []

    def fed(self, ref: str) -> str | None:
        """The supply a converter draws from."""
        made = [n for n, by in self.from_.items() if by == ref]
        if ref in self.fed_by:
            return self.fed_by[ref]
        return next((n for _, f, n in self.at[ref] if says(_IN, f) and n in self.supply and n not in made), None) or next((n for _, _, n in self.at[ref] if n in self.supply and n not in made), None)

    def blocks(self) -> list[dict[str, Any]]:
        """The parts by what they do together; the name says it, the first part carries it."""
        by: dict[str, list[str]] = {}
        line = {ref: i for i, ref in enumerate(dict.fromkeys(s["by"] for s in self.way() if s["by"]))}  # first what the power comes through, in its order
        for ref in self.comps:
            if self.kind[ref] not in ("hole", "loose"):
                at, seen = self.block.get(ref, ""), set()
                while at in self.block and self.block[at] != at and at not in seen:
                    seen.add(at)
                    at = self.block[at]
                by.setdefault(at, []).append(ref)
        named = []
        for at, refs in by.items():
            kind = self.kind.get(at, "")
            made = [self.level(n) for n, r in self.from_.items() if r == at]
            value = str(self.comps.get(at, {}).get("value") or at)
            live = [n for _, _, n in self.at.get(at, []) if not self.ground(n) and n not in self.supply]
            does = "in" if any(q for _, _, n in self.at.get(at, []) if (q := self._switched(n))) else "reads" if any(self.chip_pins(n) and any(self.across(r, n) in self.supply for r in self.on(n, "resistor")) for _, _, n in self.at.get(at, []) if n not in self.supply and not self.ground(n)) and len(set(live)) <= 2 else ""
            value = "" if value == at else value
            name = "Power in" if at == "power" else f"Makes {_and(made)}" if made and str(self.does.get(at, "")).startswith("Makes") else "Controller" if kind == "controller" else f"Switches {value or at}" if kind in ("plug", "relay") and does == "in" else f"Reads {value or at}" if kind in ("plug", "button", "switch") and does == "reads" else f"Light {at}" if kind == "led" else f"Plug {value or at}" if kind == "plug" else "Other parts" if not at else f"{at} {value}".strip()
            named.append({"name": name, "parts": sorted(refs, key=lambda r: (r != at, line.get(r, 99), self.kind[r] in ("resistor", "capacitor"), r)), "rank": 0 if at == "power" else 1 if made and str(self.does.get(at, "")).startswith("Makes") else 2 if kind == "controller" else 9 if not at else 4 if name.startswith("Plug") else 3})
        named.sort(key=lambda b: b.pop("rank"))
        return named


WHAT = {"nmos": "transistor, switches to ground", "pmos": "transistor, switches the plus side", "npn": "transistor", "pnp": "transistor", "tvs": "diode against voltage peaks", "zener": "Zener diode", "led": "light (LED)", "chip": "chip", "hole": "screw hole", "loose": "joined to nothing"}


def explain(model: dict[str, Any], volts: dict[str, dict[str, Any]] | None = None) -> dict[str, Any]:
    """{parts, nets, blocks, way}: every part with what it does and where each pin goes; every net with what it carries."""
    from . import net_voltages

    volts = net_voltages.infer(model) if volts is None else volts
    c = Circuit(model, volts)
    c.explain()
    parts = [{"ref": r, "value": comp.get("value") or "", "kind": c.kind[r], "what": WHAT.get(c.kind[r], c.kind[r]), "does": c.does.get(r), "says": (comp.get("description") or None) if comp.get("lib") == "module" or c.kind[r] in ("chip", "controller", "nmos", "pmos", "relay", "tvs", "diode") else None,
              "sheet": next((v for k, v in comp.get("fields", {}).items() if k.lower() == "datasheet" and str(v).startswith("http")), None), "number": next((v for k, v in comp.get("fields", {}).items() if k.upper() in ("MPN", "MANUFACTURER_PART_NUMBER") and v), None),
              "pins": [{"pin": p, "name": f, "net": None if n.startswith("unconnected-") else n} for p, f, n in c.at[r]]} for r, comp in c.comps.items()]
    nets = [{"net": n, "name": short(n), "kind": "ground" if c.ground(n) else "power" if n in c.supply else "signal", "volts": (volts.get(n) or {}).get("v"), "volts_from": net_voltages.describe(model, n, volts) or None, "says": c.net_says(n),
             "ends": [{"ref": x["ref"], "pin": x["pin"], "name": next((f for p, f, _ in c.at[x["ref"]] if p == x["pin"]), "")} for x in nodes]} for n, nodes in c.nets.items() if len(nodes) > 1]
    nets.sort(key=lambda n: ({"power": 0, "signal": 1, "ground": 2}[n["kind"]], -len(n["ends"]) if n["kind"] == "power" else 0, n["name"]))
    return {"schema": SCHEMA, "parts": parts, "nets": nets, "blocks": c.blocks(), "way": c.way(), "not_told": sorted(p["ref"] for p in parts if not p["does"] and p["kind"] != "loose"), "claim_boundary": BOUNDARY}


def model_of_board(path: Path) -> dict[str, Any]:
    """The same model out of a board file, for a board that came without its schematic. KiCad writes each pad's net there, and its function where it was drawn from a schematic."""
    from .board_geometry import _kids, _one, parse_sexp

    tree = parse_sexp(Path(path).read_text(encoding="utf-8", errors="replace"))
    comps, nets = {}, {}
    for fp in _kids(tree, "footprint") + _kids(tree, "module"):
        said = {str(p[1]): str(p[2]) for p in _kids(fp, "property") if len(p) > 2} | {{"reference": "Reference", "value": "Value"}.get(str(t[1]), str(t[1])): str(t[2]) for t in _kids(fp, "fp_text") if len(t) > 2 and t[1] in ("reference", "value")}
        ref = said.get("Reference", "")
        if not ref or ref == "REF**":
            continue
        words = str((_one(fp, "descr") or ["", ""])[1])
        comps[ref] = {"value": said.get("Value", ""), "lib": str(fp[1]).split(":")[0], "part": str(fp[1]).split(":")[-1], "description": said.get("Description") or said.get("ki_description") or "", "footprint": str(fp[1]), "fields": said, "not_fitted": False, "pins": [], "words": words}
        for pad in _kids(fp, "pad"):
            net = _one(pad, "net")
            name = str(net[-1]) if net else ""
            if name:
                fn, kind = _one(pad, "pinfunction"), _one(pad, "pintype")
                node = {"ref": ref, "pin": str(pad[1]), "function": str(fn[1]) if fn else "", "type": str(kind[1]) if kind else ""}
                if node not in nets.setdefault(name, []):
                    nets[name].append(node)
    return {"components": comps, "nets": nets}


_REF = re.compile(r"^([A-Z]{1,3}\d{1,3})\b[\s,:]*(.*)$", re.S)
_RANGE = re.compile(r"^([A-Z]{1,3})(\d{1,3}) (?:to|-) (?:\1)?(\d{1,3})\b[\s,:]*(.*)$")
_LEGS = [(re.compile(w, re.I), f) for w, f in ((r"\bdrain\b", "D"), (r"\bgate\b", "G"), (r"\bsource\b", "S"), (r"\bcollector\b", "C"), (r"\bbase\b", "B"), (r"\bemitter\b", "E"), (r"\bstriped\b|\bcathode\b", "K"), (r"\bplain end\b|\banode\b", "A"))]
_BY_HAND = {"DZ": "D_Zener Zener diode", "TVS": "D_TVS transient-voltage-suppression", "TF": "Fuse thermal", "F": "Fuse", "J": "connector", "S": "SW_Push" , "K": "relay contact", "RV": "potentiometer"}


def model_of_wiring(parts: list[dict[str, Any]], rows: list[dict[str, Any]]) -> tuple[dict[str, Any], dict[str, dict[str, Any]]]:
    """(model, voltages) out of a table of connections that a builder follows ("Q1 drain" to "F1 side terminal"), with the parts list
    for what each is. An end that is a known module's pin comes from HS's own library of modules."""
    from .board_wiring import _GROUND, Wiring, _clean, _rail

    w = Wiring(parts, rows)
    comps: dict[str, dict[str, Any]] = {}
    said = {_clean(str(c.get(k) or "")).lower(): str(c["net"]) for c in rows if isinstance(c, dict) and c.get("net") for k in ("from", "to")}
    lines = [(str(b.get("part_number") or ""), " ".join(str(b.get(k) or "") for k in ("item", "name"))) for b in parts or [] if isinstance(b, dict)]

    def line_of(ref: str, words: str) -> tuple[str, str]:
        """The one line of the parts list that a reference like Q1 can mean, by what kind of part it is."""
        kind = r"MOSFET" if re.search(r"drain|gate|source", words, re.I) else {"Q": r"\b(?:NPN|PNP|transistor)\b", "DZ": r"zener", "TVS": r"\bTVS\b", "TF": r"thermal fuse", "RV": r"potentiometer"}.get(re.match(r"[A-Z]+", ref)[0])
        if ref.startswith("D") and ref[1:2].isdigit():
            kind = r"(?<!zener )(?<!TVS )\bdiode\b"
        hits = [x for x in lines if kind and re.search(kind, x[1], re.I) and not (ref[0] == "D" and ref[1:2].isdigit() and re.search(r"zener|TVS", x[1], re.I))]
        return hits[0] if len(hits) == 1 else ("", "")

    nets: dict[str, list[dict[str, str]]] = {}
    names: dict[int, str] = {}
    for i, name in enumerate(w.name):
        root = w.root(i)
        label = "GND" if w.pin[i] is None and _GROUND.match(name) else f"{v:g}V" if w.pin[i] is None and (v := _rail(name)) else said.get(name.lower())
        if label and (root not in names or label == "GND" or re.match(r"[\d.]+V$", label)):
            names[root] = label
    ends: dict[int, list[tuple[str, str, str, str]]] = {}
    for i, name in enumerate(w.name):
        root, hit = w.root(i), w.pin[i]
        if hit:
            part, pin, fact = hit
            comps.setdefault(part.who, {"value": part.who, "lib": "module", "part": str(part.entry.get("what") or ""), "description": str(part.entry.get("what") or ""), "footprint": "", "fields": {}, "not_fitted": False, "pins": []})
            ends.setdefault(root, []).append((part.who, pin, pin, {"power_in": "power_in", "power_out": "power_out"}.get(fact["dir"], "passive")))
            continue
        many = _RANGE.match(name)
        one = _REF.match(name)
        refs = [f"{many[1]}{k}" for k in range(int(many[2]), int(many[3]) + 1)] if many and int(many[2]) < int(many[3]) <= int(many[2]) + 40 else [one[1]] if one else []
        rest = many[4] if many and refs else one[2] if one else ""
        post = re.match(r"^(\w+) (red|black) (?:post|lead|clip|terminal)\b", name, re.I)
        if post:
            refs, rest = [f"{post[1]} posts"], post[2]
        for ref in refs:
            head = re.match(r"[A-Z]+", ref)[0] if not post else "J"
            c = comps.setdefault(ref, {"value": "", "lib": "", "part": "", "description": "", "footprint": "", "fields": {}, "not_fitted": False, "pins": []})
            value = re.match(r"\s*(\d+(?:\.\d+)?\s*(?:k|M|R|ohm|u|n|p|uF|nF)\b)", rest, re.I)
            if value and head in ("R", "RV", "RL", "C"):
                c["value"] = value[1]
            number, what = line_of(ref, rest)
            if number and not c["value"]:
                c["value"] = number
            c["part"] = c["part"] or ("connector posts" if post else _BY_HAND.get(head, ""))
            c["description"] = c["description"] or what
            leg = next((f for way, f in _LEGS if way.search(rest)), "")
            pin = leg or re.sub(r"\s*\(.*?\)", "", rest[value.end():] if value else rest).strip(" ,")[:24] or str(len(ends))
            ends.setdefault(root, []).append((ref, pin, leg, "passive"))
    for root, there in ends.items():
        first = next((e for e in there if e[0] in comps and comps[e[0]]["lib"] == "module"), there[0])
        name = names.get(root) or f"Net-({first[0]}-{first[1]})"
        nets.setdefault(name, []).extend({"ref": a, "pin": b, "function": f, "type": t} for a, b, f, t in there)
    volts = {}
    for i in range(len(w.name)):
        root = w.root(i)
        got = w.nets.get(root)
        name = names.get(root) or (f"Net-({x[0]}-{x[1]})" if root in ends and (x := next((e for e in ends[root] if comps[e[0]]["lib"] == "module"), ends[root][0])) else None)
        if name and got and got.volts and name not in volts:
            volts[name] = {"v": max(v for v, _ in got.volts), "kind": "rail", "basis": got.volts[0][1]}
        elif name and got and got.ground:
            volts[name] = {"v": 0.0, "kind": "rail", "basis": "ground"}
    return {"components": comps, "nets": nets}, volts


def of_spec(spec: dict[str, Any], root: Path) -> dict[str, Any]:
    """The circuit of a board that HS drew from a parts-and-nets file (``component_board_pipeline``). What each pin is called comes from KiCad's symbols, where KiCad is installed."""
    from . import kicad_component_board as kb

    for name, path in (spec.get("symbol_libs") or {}).items():
        try:
            kb.register_symbol_library(name, str(root / path))
        except Exception:  # noqa: BLE001, S112 - its parts are then told without the names of their pins
            continue
    comps, called = {}, {}
    for p in spec["parts"]:
        lib, _, part = str(p["lib_id"]).partition(":")
        words = ""
        try:
            symbol = kb.library_symbol(p["lib_id"])
            called[p["ref"]] = {x.number: (x.name, x.etype) for x in kb.symbol_pins(symbol)}
            words = next((str(x[2]) for x in symbol if isinstance(x, list) and len(x) > 2 and x[0] == "property" and x[1] == "Description"), "")
        except Exception:  # noqa: BLE001 - no KiCad here, or a symbol it does not have
            called[p["ref"]] = {}
        comps[p["ref"]] = {"value": str(p.get("value") or ""), "lib": lib, "part": part, "description": words, "footprint": str(p.get("footprint") or ""), "fields": dict(p.get("fields") or {}), "not_fitted": False, "pins": []}
    nets = {net: [{"ref": r, "pin": n, "function": called.get(r, {}).get(n, ("", ""))[0], "type": called.get(r, {}).get(n, ("", ""))[1]} for r, _, n in (str(e).partition(".") for e in ends)] for net, ends in spec["nets"].items()}
    return {**explain({"components": comps, "nets": nets}), "name": spec["name"], "board": None, "from": "design.json"}


def of_papers(papers: Any) -> dict[str, Any] | None:
    """The circuit of a design that is wired by hand, from the connections it writes down. None where it writes none."""
    rows, at = papers.connections()
    if len(rows) < 3:
        return None
    model, volts = model_of_wiring(papers.parts, rows)
    return {**explain(model, volts), "from": at, "wired_by_hand": True} if len(model["nets"]) > 3 and len(model["components"]) > 4 else None  # two modules and a wire need no explaining


def of_design(folder: Path | str) -> list[dict[str, Any]]:
    """Every circuit of a design folder: its boards, each once, then what is wired by hand. ``board`` is the file a 3D view can show."""
    from . import design_papers

    folder = Path(folder)
    out, seen = [], set()
    files = [p for p in sorted([*folder.rglob("*.kicad_pcb"), *folder.rglob("*.kicad_sch")], key=lambda p: (p.suffix != ".kicad_pcb", len(p.parts), str(p))) if not {".copper", "snapshots", "backups"} & set(p.parts) and not re.search(r"-backups?$|^_autosave", p.parent.name)]
    for p in files[:12]:
        if (p.parent, p.stem) in seen or p.suffix == ".kicad_sch" and any(d == p.parent for d, _ in seen):  # a sheet of a board that is there already
            continue
        seen.add((p.parent, p.stem))
        try:
            got = of_board(p) if p.suffix == ".kicad_pcb" else of_schematic(p)
        except Exception as exc:  # noqa: BLE001 - one file that cannot be read does not hide the others
            out.append({"name": p.stem, "board": None, "failed": str(exc)[:200], "parts": [], "nets": [], "blocks": [], "way": []})
            continue
        if got["parts"]:
            out.append({"name": p.stem, "board": p.relative_to(folder).as_posix() if p.suffix == ".kicad_pcb" else None, **got})
    hand = of_papers(design_papers.load(folder))
    if hand:
        out.append({"name": "Wired by hand", "board": None, **hand})
    return out


def of_schematic(path: Path) -> dict[str, Any]:
    """The circuit of a KiCad schematic, through KiCad's own netlist."""
    import subprocess
    import tempfile

    from .kicad_design_review import KicadReviewError, parse_netlist
    from .kicad_sheet_files import exportable
    from .model3d import resolve_kicad_cli

    cli = resolve_kicad_cli()
    if cli is None:
        raise KicadReviewError("KiCad is not installed here, so the circuit file cannot be read.")
    with tempfile.TemporaryDirectory(prefix="hs-net-") as tmp, exportable(Path(path)) as (sheet, _):
        out = Path(tmp) / "board.net"
        run = subprocess.run([cli, "sch", "export", "netlist", "--format", "kicadsexpr", "--output", str(out), str(sheet)], capture_output=True, text=True, timeout=300, check=False)
        if not out.exists():
            raise KicadReviewError(f"KiCad could not read the circuit: {run.stderr.strip()[:200]}")
        return {**explain(parse_netlist(out.read_text(encoding="utf-8", errors="replace"))), "from": "schematic"}


def of_board(path: Path) -> dict[str, Any]:
    """The circuit of a KiCad board: from the schematic beside it where there is one that can be read, else from the board itself."""
    beside = Path(path).with_suffix(".kicad_sch")
    if beside.is_file():
        try:
            return of_schematic(beside)
        except Exception:  # noqa: BLE001 - without KiCad, or with a circuit it cannot read, the board still names its nets
            pass
    return {**explain(model_of_board(Path(path))), "from": "board"}


def main(argv: list[str] | None = None) -> int:
    from .kicad_design_review import parse_netlist

    path = Path((argv or sys.argv[1:])[0])
    got = explain(parse_netlist(path.read_text(encoding="utf-8"))) if path.suffix == ".net" else of_board(path) if path.suffix == ".kicad_pcb" else of_schematic(path)
    if "--json" in (argv or sys.argv[1:]):
        print(json.dumps(got, ensure_ascii=False, indent=1))
        return 0
    for s in got["way"]:
        print(f"{'  -> ' if s['after'] else 'Power: '}{s['by']} {short(s['net'])}{' (from ' + short(s['after']) + ')' if s['after'] else ''}")
    for b in got["blocks"]:
        print(f"\n{b['name']}")
        for r in b["parts"]:
            p = next(p for p in got["parts"] if p["ref"] == r)
            print(f"  {r:6} {p['value'][:18]:18} {p['does'] or '(the connections do not say)'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
