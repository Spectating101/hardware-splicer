"""What each component of a circuit is there for, and how the current and the signals run, worked out from the connections alone.

Input is a parsed KiCad netlist (``kicad_design_review.parse_netlist``) and the net voltages HS can infer
(``net_voltages.infer``). Nothing here reads prose, and no model is asked: a resistor from a signal to a supply holds that
signal high, a transistor whose source lies on ground switches what hangs on its drain. Where the connections do not settle
what a part is for, ``does`` is None and the page says so; what a part's own library entry says of it stands apart, as ``says``.
A wire that nobody named is called by what it joins (``between R4 and U3``), by what works on it (``gate of Q2``) or by what it
comes from (``supply behind D1``), never twice the same on one circuit.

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

_SWITCH = re.compile(r"^(?:SW\d*|DCCH?|LX\d*|PH\d*|VSW\d*|SW[AB]|LX[AB])$", re.I)
_BOOST = re.compile(r"^(?:C?BST|BTST|BS|BOOT|BOOST|CB|VBST|CBOOT)\d*$", re.I)
_OUT = re.compile(r"^(?:P?V?OUT\d*|VO|VREG\w*|OUTPUT)$", re.I)
_FEEDBACK = re.compile(r"^(?:FB|VFB|ADJ|FEEDBACK)\d*$", re.I)
_REFERENCE = re.compile(r"^(?:A?VREF[+-]?|AREF|REF\w*)$", re.I)
_RESET = re.compile(r"RESET|(?:^|[^A-Z])N?RST", re.I)
_SENSE = re.compile(r"^(?:I?SENSE?\w*|CS[+-PN]?|IS[+-PN]?|ISNS\w*|SNS\w*|IN[+-]|VIN[+-])$", re.I)
_IN = re.compile(r"^(?:V?IN\d*\+?|VI|VS|VCC|VDD|VBUS|PVIN|AVIN)$", re.I)
_CONTROLLER = re.compile(r"\b(?:MCU|microcontroller|microprocessor|Z80|SRAM|ATmega|ATtiny|STM32|ESP32|ESP8266|RP2040|RP2350|nRF5|SAMD\d|PIC\d\d|CH32V)", re.I)
# pins whose resistor or capacitor sets something of the chip, and what that is
_SETS = [(re.compile(r"^(?:ILIM|OCSET|IPROG|PROG|ISET\w*|ICHG|IREF|ITERM|RLIM|CL)\d*$", re.I), "how much current it allows"), (re.compile(r"^(?:(?:FSW|RT|FREQ|OSC|ROSC|RT/CLK|TON)\d*|RC|RT/?CT)$", re.I), "how fast it switches"),
         (re.compile(r"^(?:SS|SS/TR|TR/SS|CSS)\d*$", re.I), "how gently it starts"), (re.compile(r"^(?:(?:COMP|ITH|EAO)\d*|VC)$", re.I), "how steadily it regulates"), (re.compile(r"^(?:TS|NTC|THM|TEMP)\d*$", re.I), "when it takes something for too hot or too cold"), (re.compile(r"^(?:REXT|RBIAS|RREF|R_?EXT|BIAS)\d*$", re.I), "the currents it works with inside"), (re.compile(r"^(?:RSET|SET|VSET|MODE\d*|CFG\d*|ADDR?\d*)$", re.I), "one of its settings")]
_FED = re.compile(r"^(?:V\+|V?IN\+|[AD]?V(?:CC|DD|IN|S|SYS|M|BAT|BUS)[A-Z]*\d*|VDD\w*|VCC\w*|PVIN|AVIN)$", re.I)
_RAIL = re.compile(r"(?:^|[/_-])V(?:BUS|BAT|CC|DD|IN|SYS)\w*$", re.I)
_WATCHES = re.compile(r"(?:^|[/_])(?:V?SENSE|V?SNS|MON|MEAS|ADC|FB|DET|PG|PGOOD|EN)[_-]|(?:^|[/_])(?:SDA|SCL|[RT]XD?\d?|MOSI|MISO|COPI|CIPO|SCK|S?CLK|CS|DIN|DOUT|DATA|INT|RST|RESET|PWM)\d?[_-]", re.I)  # SENSE_1V35 is not the 1.35 V, nor SDA_5V the 5 V
_EMPTY = re.compile(r"^(?:NC|DNP|DNF|DNI|N/C|NF)$", re.I)
_SOURCE = re.compile(r"(?<![A-Za-z])(?:IN|INPUT|VIN|DC|USB|BATT?\w*|VBAT|LIPO|POWER|PWR|SUPPLY)(?![a-z])", re.I)
_SINK = re.compile(r"(?<![A-Za-z])(?:V?OUT\w*|OUTPUT|LOAD|LEDS?|MOTORS?|FAN|PUMP|HEATER|SPEAKER|SPK\w*)(?![a-z])", re.I)
_MAKES = re.compile(r"regulator|converter|charger|\bbuck\b|\bboost\b|\bldo\b|step-?(?:up|down)|power supply|dc/?-?dc|\b(?:LM|L|UA|MC|NJM)?78[LMR]?\d\d|\bLM(?:317|337|2596|2576|1117)", re.I)
_NAMELESS = re.compile(r"Net-\(.+\)|unconnected-.*|N\$\d+|\$\d*N\d+|Net[A-Z]+\d+_\w+", re.I)  # what a drawing program calls a wire that nobody named
_PORT = re.compile(r"^(?:GPIO|GP|IO|P[A-K]|P\d\.)\d+", re.I)  # the pins of a chip that runs a program: PB3, GPIO14, P1.6
_DRIVES = re.compile(r"^(?:[ABUVW]?OUT(?:[A-D]|[LR])?\d*[+-]?|[ABUVW]O\d?|O\d)$", re.I)
_SDA, _SCL = re.compile(r"^(?:I2C\d?_)?SD[AX]\d?$", re.I), re.compile(r"^(?:I2C\d?_)?SC[LX]\d?$", re.I)
_CLOCK, _DATA = re.compile(r"^(?:SPI_?)?(?:S?CLK|SCK|SPC|SCL|CK)$", re.I), re.compile(r"^(?:SPI_?)?(?:MOSI|MISO|COPI|CIPO|S?D[IO]|S[IO]|SDA|DIN|DOUT|CMD|DAT0|SER)$", re.I)
_SELECT = re.compile(r"^(?:SPI_?)?(?:N?CS[NB#]?|N?SS|SCS|CE0?|CSN|N?SEL)$", re.I)
_TX, _RX = re.compile(r"^(?:U\d?)?TXD?\d?$", re.I), re.compile(r"^(?:U\d?)?RXD?\d?$", re.I)
_WIRE_I2C, _WIRE_TX = re.compile(r"(?:^|[^A-Za-z])(?:SDA|SCL)(?![A-Za-z])", re.I), re.compile(r"(?:^|[^A-Za-z])TXD?\d?(?![A-Za-z])", re.I)
_BITS, _FRAME = re.compile(r"^(?:I2S_)?(?:BCK|BCLK|BCKI?|SCLK)$", re.I), re.compile(r"^(?:I2S_)?(?:LRCK|LRCLK|LRC|WS|WCLK|LRCKI)$", re.I)
_STRAP = re.compile(r"(?:^|/)N?(?:EN\w*|CS[BN]?|CE|OE|WE|WP|HOLD|RESET|RST|BOOT\d?|ADDR?\d*|SA0|A\d|SEL\d?|MODE\d?|SHDN|SLEEP|STBY|INT\d?|ALERT|IRQ|SD_MODE|DIR)(?:$|/)", re.I)  # pins that are only ever high or low
_USB = re.compile(r"^(?:USB_?|U)?D(?:[+-]|_?[PMN])\d?$", re.I)
_UNITS = [((1, 2, 3), (7, 6, 5)), ((1, 2, 3), (7, 6, 5), (8, 9, 10), (14, 13, 12)), ((2, 4, 5), (1, 6, 7), (14, 8, 9), (13, 10, 11))]  # output, minus and plus of the amplifiers in one case, as 8 and 14 legs have them
_UNIT = {"p": 1e-12, "n": 1e-9, "u": 1e-6, "µ": 1e-6, "μ": 1e-6, "m": 1e-3, "": 1.0}


def farads(value: str) -> float | None:
    m = re.match(r"\s*(\d+(?:[.,]\d+)?)\s*([pnuµμmPNU])(\d*)\s*F?", value or "")
    return float((f"{m[1]}.{m[3]}" if m[3] and not re.search(r"[.,]", m[1]) else m[1]).replace(",", ".")) * _UNIT[m[2].lower()] if m else None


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
    said = re.sub(r"[~_^]\{([^}]*)\}", r"\1", (net.rsplit("/", 1)[-1] or net).replace("{slash}", "/"))
    own = re.fullmatch(r"Net-\((.+?)-(.+)\)", said)  # KiCad's own name for a wire that nobody named: the part and the pin it begins at
    return f"wire at {own[1]}" if own else said


def nameless(net: str) -> bool:
    return bool(_NAMELESS.fullmatch(net.rsplit("/", 1)[-1] or net))


def _cap(text: str) -> str:
    return text[:1].upper() + text[1:]


def _exact(value: str) -> float | None:
    """A resistance only where the value is nothing else: "0402 10k" is not 402 ohms."""
    return ohms(value) if re.fullmatch(r"\s*\d+(?:\.\d+)?\s*(?:[RrkKMΩ]\d*)?\s*(?:Ω|ohms?)?(?:[\s,/±]*\d*\.?\d+\s*%)?\s*", value or "") else None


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
    named = f"{comp.get('value', '')} {comp.get('part', '')}"
    if re.search(r"(?:^|[: ])(?:mounting[ _]?hole|mount-?hole)", f"{comp.get('lib', '')}:{comp.get('part', '')}".lower()) or re.fullmatch(r"(?:mount(?:ing)?[-_ ]?)?hole", str(comp.get("value") or ""), re.I):
        return "hole"
    if head == "RV" and re.search(r"varistor|\bmov\b", text + " " + looks):
        return "tvs"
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
    if head in ("BZ", "LS", "SPK") or re.search(r"\bbuzzer\b", text) and head not in ("U", "IC", "J"):
        return "buzzer"
    if head in ("AE", "ANT") or re.search(r"\bantenna\b", text) and head not in ("U", "IC", "J", "P"):
        return "antenna"
    if "photodiode" in text:
        return "photodiode"
    if head == "LED" or re.search(r"light emitting|:led", text) or head == "D" and (re.search(r"(?:^|[^a-z])led(?:[^a-z]|$)", looks) or re.search(r"\bled\b", text) and "driver" not in text):
        return "led"
    if head in ("D", "ZD", "TVS", "CR") or "diode" in text:
        if re.search(r"bridge rectifier|diode bridge|rectifier bridge", text):
            return "rectifier"
        return "tvs" if re.search(r"tvs|transient|esd|bus protect|\bsm(?:[abc]j|f)\d", text + " " + looks) else "zener" if "zener" in text + looks or re.search(r"\b(?:pdz|bzx|bzt|bzv|bzg|mmsz|mmbz|zmm)\d|\b1n47\d\d", looks) else "diode"
    if re.search(r"oscillator|tcxo|\bxo\b", text) and "crystal unit" not in text:
        return "clock"
    if head in ("Y", "X", "XTAL") and re.search(r"hz|crystal|xtal", looks) or "crystal" in text or "resonator" in text:
        return "crystal"
    if comp.get("lib") == "module":
        return "controller" if _CONTROLLER.search(named) else "chip"
    if head in ("SW", "S", "BTN") or re.search(r"push button|sw_push", text):
        return "button" if "push" in text and "encoder" not in text + looks else "switch"
    if head in ("JP", "SJ", "NT"):
        return "bridge"
    if head == "K" or "relay" in text:
        return "relay"
    if head in ("J", "P", "CN", "CON", "USB") or re.search(r"connector|header|receptacle", text) or head not in ("U", "IC", "A", "M") and re.search(r"\bconnect(?:or|eur)\b", str(comp.get("words") or ""), re.I) or head not in ("U", "IC") and re.search(r"pin_?hd|\bbnc\b|\bsma\b|micro_?sd|\busd\b|\btrr?s\b|wire_?pad", named, re.I):
        return "plug"
    if head in ("BT", "BAT"):
        return "battery"
    helper = re.search(r"transceiver|sensor|driver|supervis|translat|expander|interface|bridge|converter|regulator|programmer|optocoupler|current monitor", text)  # it speaks with a controller, and is none
    return "controller" if _CONTROLLER.search(named) or _CONTROLLER.search(str(comp.get("description") or "")) and not helper else "chip"


_HOW = set("low high power voltage zero drift single dual quad cell precision wide input output speed offset noise ultra very current fast compact smd small tiny general purpose bit channel hex octal triple micro".split())
TRANSISTORS = ("nmos", "pmos", "npn", "pnp")
_RANK = {k: i for i, k in enumerate(("controller", "chip", "plug", "battery", "relay", "buzzer", "nmos", "pmos", "npn", "pnp", "transistor", "button", "switch", "knob", "led", "crystal", "coil", "diode", "fuse"))}  # which parts a wire is best known by


class Circuit:
    def __init__(self, model: dict[str, Any], volts: dict[str, dict[str, Any]]):
        self.comps = {r: c for r, c in model["components"].items() if not c.get("not_fitted") and not _EMPTY.match(str(c.get("value") or "").strip())}
        self.volts = volts
        self.nets = {n: [x for x in nodes if x["ref"] in self.comps] for n, nodes in model["nets"].items()}
        self.earth = {n for n in self.nets if GROUND.search(n) or re.search(r"(?:^|[/_])VSS\w*$|(?:^|[/_])(?:P?EARTH|CHASSIS|MASSE)$", n, re.I) or n.strip("/") == "0"}  # a simulator calls ground 0
        self.kind = {r: kind_of(r, c) for r, c in self.comps.items()}
        self.at: dict[str, list[tuple[str, str, str]]] = {r: [] for r in self.comps}  # ref -> [(pin, its function, net)]
        self.type = {(x["ref"], x["pin"]): x["type"] for nodes in self.nets.values() for x in nodes}
        drawn: dict[tuple[str, str], str] = {}
        for r, c in self.comps.items():
            for p in c.get("pins", []):
                drawn.setdefault((r, p["num"]), p["name"])
        for n, nodes in self.nets.items():
            for x in nodes:
                name = x["function"] or drawn.get((x["ref"], x["pin"]), "")
                self.at[x["ref"]].append((x["pin"], "" if name == "~" else re.sub(r"[~_^]\{([^}]*)\}", r"\1", name), n))
        for ends in self.at.values():
            ends.sort(key=lambda e: (not e[0].isdigit(), int(e[0]) if e[0].isdigit() else 0, e[0]))
        # asked of every end of every wire: looked up, because a part may have thousands of pins
        self.fns: dict[tuple[str, str], list[str]] = {}  # (ref, pin) -> what it is called, each name once, in the order of ``at``
        self.fn_on: dict[tuple[str, str, str], list[str]] = {}  # the same on one wire
        for r, ends in self.at.items():
            for p, f, n in ends:
                for key, by in (((r, p), self.fns), ((r, p, n), self.fn_on)):
                    if f not in (names := by.setdefault(key, [])):
                        names.append(f)
        self.refs = {n: list(dict.fromkeys(x["ref"] for x in nodes)) for n, nodes in self.nets.items()}
        self.chips: dict[str, list[tuple[str, str]]] | None = None  # wire -> the pins of chips on it, kept once it is settled what each part is
        # KiCad leaves the wires nobody named out of its netlist where a sheet is read without the sheets above it: what such a part is joined to is then not known, and not "nothing"
        self.torn = {r for r, c in self.comps.items() if {p["num"] for p in c.get("pins", [])} - {p for p, _, _ in self.at[r]}}
        self.does: dict[str, str] = {}
        self.block: dict[str, str] = {}   # ref -> the part its work belongs to
        self.talks: dict[str, list[str]] = {}  # controller -> the chips that speak with it
        self.amps: dict[str, tuple[str, str]] = {}  # the minus wire of an amplifier -> (its chip, its output)
        self.keys: list[str] = []  # buttons read in rows and columns
        for r, k in list(self.kind.items()):
            self.kind[r] = self._by_pins(r, k)
        for n in [n for n in self.nets if nameless(n) and n not in self.earth]:  # ground by another way: every pin GND of a module on one wire that nobody named
            if any(re.fullmatch(r"(?:USB_?)?[ADPS]?GND\d*|VSS", f, re.I) for x in self.nets[n] if self.kind[x["ref"]] in ("chip", "controller") for f in self.fn_on[x["ref"], x["pin"], n]) and not self.on(n, "battery", "transistor", "coil", "resistor", *TRANSISTORS):
                self.earth.add(n)
        for n in [n for n in self.nets if n not in self.earth and not nameless(n)]:  # and a minus that is called otherwise, where every chip has its pin GND on it
            if len({x["ref"] for x in self.nets[n] if self.kind[x["ref"]] in ("chip", "controller") and any(re.fullmatch(r"[ADPS]?GND\d*|VSS", f, re.I) for f in self.fns[x["ref"], x["pin"]])}) > 2:
                self.earth.add(n)
        fed = {n for n, nodes in self.nets.items() if not self.ground(n) and any(self.kind[x["ref"]] in ("chip", "controller", "clock") and x["type"] == "power_in" and any(says(_FED, f) for f in self.fns[x["ref"], x["pin"]]) for x in nodes)}
        lone = {n for n in self.nets if len({x["ref"] for x in self.nets[n] if self.kind[x["ref"]] not in ("capacitor", "probe point")}) < 2}  # one chip and its capacitor: what the chip makes for itself
        self.fed_by: dict[str, str] = {}  # converter -> the net it steps up
        self.supply = {n for n, v in volts.items() if v.get("v") and not _WATCHES.search(n) and v.get("kind") in ("rail", "battery", "regulator")} | (fed - lone) | {n for n in self.nets if n not in lone and (SUPPLY.search(n) or _RAIL.search(n)) and not SIGNAL_SUFFIX.search(n.split("/")[-1]) and not _WATCHES.search(n) and not n.startswith(("Net-(", "unconnected-"))}
        self.supply = {n for n in self.supply if self._carries(n) and not SIGNAL_SUFFIX.search(n.split("/")[-1])}
        minus = {n for r, k in self.kind.items() if k == "battery" for _, f, n in self.at[r] if f == "-"} - {n for r, k in self.kind.items() if k == "battery" for _, f, n in self.at[r] if f == "+"}
        self.supply -= minus  # the way back to a battery is none, though its guard stands between it and ground
        names = {short(n) for n in self.nets}
        self.supply -= {n for n in self.supply if short(n)[-1:] == "G" and short(n)[:-1].rstrip("_") in names and any(self.legs(q)[0] == n for q in self.on(n, *TRANSISTORS))}  # VBUSG works the transistor in VBUS
        self.kind.update({r: "loose" for r, ends in self.at.items() if not ends and self.kind[r] != "hole"})
        self.chips = {}
        self.entry: set[str] = set()      # plugs that no words call a supply, and that can only be one
        self.from_: dict[str, str] = {}   # supply net -> what makes it
        self._supplies()
        self.called = self._call_wires()

    def _by_pins(self, ref: str, kind: str) -> str:
        """What a part is where its pins say more than its name does."""
        c, names = self.comps[ref], {f.upper() for _, f, _ in self.at[ref] if f}
        text = f"{c.get('value')} {c.get('part')} {c.get('description')}".lower()
        if kind in TRANSISTORS and (any(re.fullmatch(r"[GDSBCE][12]|[12][GDSBCE]", f) for f in names) or "jfet" in text):
            return "transistor"  # two in one case, or one with its resistors: its legs are not those of one. A JFET conducts with nothing at its gate
        if kind == "transistor" and any(says(_FED, f) or says(_SWITCH, f) or says(_FEEDBACK, f) for f in names):
            return "chip"
        if kind == "transistor" and {"G", "D", "S"} <= names and re.search(r"2n700[02]|bss1[23]8", text):
            return "nmos"
        if kind in ("led", "diode") and names & {"DIN", "DI"} and names & {"DOUT", "DO"}:
            return "led"
        if kind in ("chip", "diode") and re.search(r"\besd\b|\btvs\b|transient|line protect|usblc6", text) and all(re.fullmatch(r"I/?O[ _]?\d*|CH\d|GND|V?N|VBUS|VCC|VP|NC|[AK]\d?|PAD|EP|LINE\d?|D[+-]\d?", f) for f in names):
            return "tvs"
        if kind == "crystal" and any(says(_FED, f) for f in names):
            return "clock"  # a clock of its own is fed; a bare crystal is not
        if kind == "clock" and any(says(_SDA, f) for f in names):
            return "chip"  # it tells the time of day, and is asked for it
        if kind == "chip" and not {"CS", "RD"} <= names and (any(re.search(r"(?:^|/)SW(?:DIO|CLK)(?:$|/)", f) for f in names) or len({f for f in names if _PORT.match(f)}) >= 10 and len({f for f in names if re.fullmatch(r"A\d+", f)}) < 8 and not re.search(r"expander|bridge|hub|debug", text)):
            return "controller"
        return kind

    # -- what the wires are called
    def _call_wires(self) -> dict[str, str]:
        """{net: its name}: the one it has, or for a wire nobody named what works on it, feeds it or hangs on it. Never the same twice."""
        called = {n: short(n) for n in self.nets if not nameless(n)}
        ways = {n: self._calls(n) for n in self.nets if n not in called}
        for exact in (0, 1):
            say = {n: w[exact] for n, w in ways.items() if n not in called}
            often = [*called.values(), *say.values()]
            called.update({n: w for n, w in say.items() if often.count(w) == 1})
        for n in [n for n in ways if n not in called]:
            taken = set(called.values())
            called[n] = next(w for k in range(1, len(ways) + 2) if (w := f"{ways[n][1]} no. {k}") not in taken)
        return called

    def _calls(self, n: str) -> tuple[str, str]:
        """(the short name, the exact one) for a wire that nobody named."""
        refs = sorted(self.on(n), key=lambda r: (_RANK.get(self.kind[r], 90 if self.kind[r] != "probe point" else 99), r))
        if not refs:
            return "loose end", "loose end"
        pins = [f or f"pin {p}" for p, f, m in self.at[refs[0]] if m == n]
        gates, by = self._gates(n), self.from_.get(n)
        source = next((p for p in self.on(n, "battery", "plug") if self.source(p)), None)
        if n in self.supply:
            name = f"supply from {by}" if by and self.kind[by] in ("chip", "controller") else f"supply behind {by}" if by else f"supply from {source}" if source else f"supply of {_and(refs, 2)}"
        elif gates and len(gates) < 3:
            name = f"{self.works(gates[0])} of {_and(gates)}"
        elif len(refs) == 1:
            numbers = [p for p, _, m in self.at[refs[0]] if m == n]
            return (f"{refs[0]} pin{'s' if len(numbers) > 1 else ''} {_and(numbers)}",) * 2
        else:
            name = f"between {_and(refs, 3)}"
        return name, f"{name} ({pins[0]})"

    def say(self, n: str, ref: str = "", wire: bool = False) -> str:
        """A wire as a sentence about ``ref`` names it: by its own name, or by what else hangs on it. ``wire``: where the sentence needs a wire, not a part."""
        if not nameless(n):
            return short(n)
        if n in self.supply:
            name = self.called[n]
            if not name.startswith("supply of") and not (ref and name.endswith(f" {ref}")):
                return f"the {name}"
            uses = sorted(self.on(n, but=ref), key=lambda r: ("fuse plug battery switch diode bridge pmos coil controller chip relay".split().index(k) if (k := self.kind[r]) in "fuse plug battery switch diode bridge pmos coil controller chip relay".split() else 90))
            return f"the supply at {_and(uses[:2])}" if uses else "a supply"
        gates = [q for q in self._gates(n) if q != ref]
        if gates:
            return f"the {self.works(gates[0])} of {_and(gates)}"
        pins = [(r, f) for r, f in self.chip_pins(n) if r != ref]
        others = [r for r in self.on(n, but=ref) if self.kind[r] != "probe point"]
        def named(r: str) -> str:  # of a plug with many wires one wire is its pin
            return f"{r} pin {next(p for p, _, m in self.at[r] if m == n)}" if self.kind[r] == "plug" and len({m for _, _, m in self.at[r]}) > 3 else self.call(r)
        said = f"{pins[0][0]} ({pins[0][1]})" if len({r for r, _ in pins}) == 1 else _and([named(r) for r in sorted(others, key=lambda r: _RANK.get(self.kind[r], 90))], 3) if others else "nothing else"
        return f"the wire to {said}" if wire else said

    def between(self, a: str, b: str, ref: str) -> str:
        a, b = self.say(a, ref), self.say(b, ref)
        return f"between {a}{',' if ' and ' in a + b else ''} and {b}"

    # -- small questions
    def ground(self, n: str) -> bool:
        return n in self.earth

    def on(self, net: str, *kinds: str, but: str = "") -> list[str]:
        return [r for r in self.refs[net] if r != but and (not kinds or self.kind[r] in kinds)]

    def pin(self, ref: str, *names: str) -> str | None:
        """The net on the first pin with one of these names."""
        want = {n.upper() for n in names}
        return next((n for _, f, n in self.at[ref] if f.upper() in want), None)

    def two(self, ref: str) -> tuple[str, str] | None:
        ends = list(dict.fromkeys(n for _, _, n in self.at[ref]))
        return (ends[0], ends[1]) if len(ends) == 2 and ref not in self.torn and not self._many(ref) else None

    def _many(self, ref: str) -> bool:
        """Whether several resistors lie in this one case."""
        return self.kind[ref] == "resistor" and any(re.fullmatch(r"R\d\.\d|common", f, re.I) for _, f, _ in self.at[ref])

    def across(self, ref: str, net: str) -> str | None:
        ends = self.two(ref)
        return None if not ends or net not in ends else ends[1] if ends[0] == net else ends[0]

    def call(self, ref: str) -> str:
        """A part as one speaks of it: a plug or a button by what is written beside it."""
        value = str(self.comps[ref].get("value") or "")
        value = value if len(re.findall(r"\w", value)) > 1 else ""  # a full stop in the place of a name says nothing
        marked = self.kind[ref] in ("plug", "relay") and value and not re.match(r"Conn_|~", value) or self.kind[ref] in ("button", "switch") and re.fullmatch(r"(?!SW)[A-Z][A-Za-z ]{1,11}", value)
        return f"{ref} ({value})" if marked and value != ref else ref

    def level(self, net: str, ref: str = "") -> str:
        v, name = self.volts.get(net) or {}, self.say(net, ref)
        if v.get("kind") == "rail" and re.search(r"BUS$", name, re.I) and not any("usb" in f"{self.comps[p].get('part')} {self.comps[p].get('footprint')} {self.comps[p].get('value')}".lower() for p, k in self.kind.items() if k == "plug"):
            return name  # 5 V only where there is a USB socket; on a motor board the bus is something else
        return name if re.search(r"\d ?V|V\d", name, re.I) or v.get("kind") not in ("rail", "battery", "regulator") or not v.get("v") else f"{name} ({v['v']:g} V)"

    def chip_pins(self, net: str) -> list[tuple[str, str]]:
        if self.chips is not None and net in self.chips:
            return self.chips[net]
        pins = [(x["ref"], self.fn(x) or f"pin {x['pin']}") for x in self.nets[net] if self.kind[x["ref"]] in ("chip", "controller")]
        if self.chips is not None:
            self.chips[net] = pins
        return pins

    def fn(self, end: dict[str, str]) -> str:
        """What the pin at this end of a wire is called."""
        return self.fns[end["ref"], end["pin"]][0]

    def driver(self, net: str | None, but: str = "") -> tuple[str, str, str | None] | None:
        """(chip, its pin, the resistor between) that works a gate or a light, straight or through one resistor."""
        if not net or net in self.supply or self.ground(net):
            return None
        for r in [None, *self.on(net, "resistor", but=but)]:
            there = net if r is None else self.across(r, net)
            if there is None or there in self.supply or self.ground(there):
                continue
            can = [x for x in self.nets[there] if x["ref"] != but and not x["ref"].endswith("?") and self.kind[x["ref"]] in ("chip", "controller") and x["type"] not in ("input", "power_in", "power_out")
                   and not any(says(_FED, f) or f in ("+", "-") or re.fullmatch(r"\+?(?:\d+V\d*|\dV\d)(?:_?OUT)?", f, re.I) for f in self.fns[x["ref"], x["pin"]])]  # a pin that gives 3.3 V works nothing, nor does one that listens
            if len({x["ref"] for x in can}) > 1:  # which of them works the wire is known only where just one of them can
                can = [x for x in can if x["type"] in ("output", "open_collector", "open_emitter")]
            if len({x["ref"] for x in can}) == 1:
                x = can[0]
                return x["ref"], self.fn(x) or f"its pin {x['pin']}", r
        return None

    def _told(self, net: str) -> str:
        """The name of the wire that works a gate, its own or that behind its resistor."""
        return next((short(t) for t in [net, *(self.across(r, net) for r in self.on(net, "resistor"))] if t and not nameless(t) and not self.ground(t) and (t == net or t not in self.supply)), "")

    def works(self, ref: str) -> str:
        return "base" if self.kind[ref] in ("npn", "pnp") else "gate"

    def legs(self, ref: str) -> tuple[str | None, str | None, str | None]:
        """(gate, drain, source), or the base, collector and emitter."""
        return (self.pin(ref, "G", "GATE", "B", "BASE"), self.pin(ref, "D", "DRAIN", "C", "COLLECTOR"), self.pin(ref, "S", "SOURCE", "E", "EMITTER"))

    def _gates(self, net: str) -> list[str]:
        """The transistors that this wire works."""
        return [q for q in self.on(net, *TRANSISTORS) if self.legs(q)[0] == net] if net not in getattr(self, "supply", ()) and not self.ground(net) else []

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
        return f"Sets one of the settings of {s[0]} (pin {s[1]})" if s[2] == "one of its settings" else f"Sets {s[2].replace('it ', s[0] + ' ', 1)} (pin {s[1]})"

    def _carries(self, n: str) -> bool:
        """Whether a net that is called like a supply can be one: something on it gives or takes power. "SEL_9V" between a switch and a resistor is not 9 V."""
        if n.rsplit("/", 1)[-1].startswith("+"):
            return True  # KiCad's own power symbol
        for x in self.nets[n]:
            kind = self.kind[x["ref"]]
            f = next(iter(self.fn_on.get((x["ref"], x["pin"], n), [])), "")
            if kind in ("plug", "battery", "coil", "fuse", "ferrite bead", "relay", "relay contact", "transistor") or kind in ("chip", "controller", "clock") and (not f or x["type"] in ("power_in", "power_out") or says(_FED, f) or says(_IN, f) or says(_OUT, f)) or kind in TRANSISTORS and n != self.legs(x["ref"])[0]:
                return True
        return False

    def _reach(self, net: str, but: str = "") -> set[str]:
        """The parts on a wire, straight or behind one resistor in line, a level shifter, or a guard whose pins of one name pass it through."""
        out = set(self.on(net, but=but))
        for r in self.on(net, "resistor", "tvs", "nmos", but=but):
            if self.kind[r] == "nmos":
                g, d, s = self.legs(r)
                there = [d if net == s else s] if g in self.supply and net in (d, s) else []
            elif self.kind[r] == "resistor":
                there = [self.across(r, net)]
            else:
                name = next((f for _, f, n in self.at[r] if n == net), "")
                there = [n for _, f, n in self.at[r] if name and f == name and n != net]
            out |= {x for n in there if n and n not in self.supply and not self.ground(n) for x in self.on(n, but=but)}
        return out

    def _partners(self, ref: str, nets: list[str]) -> tuple[str, list[str]]:
        """("with", who) at the far end of all these wires: a controller, else what is plugged in, else the one other chip."""
        both = set.intersection(*(self._reach(n, ref) for n in nets)) if nets else set()
        there = {k: [r for r in self.comps if r in both and self.kind[r] == k] for k in ("controller", "plug", "chip")}
        kind = next((k for k in ("controller", "plug", "chip") if there[k]), "")
        return kind, there[kind] if kind else []

    def wire_of(self, ref: str, pattern: re.Pattern[str]) -> str | None:
        """The signal on the first pin that is called so. A pin with a whole list of names may be used for any of them, and tells nothing."""
        return next((n for _, f, n in self.at[ref] if f.count("/") < 3 and says(pattern, f) and n not in self.supply and not self.ground(n) and not n.startswith("unconnected-")), None)

    def nodes(self, ref: str) -> set[str]:
        """The wires that a converter switches: by the name of the pin, or where a coil and a diode up from ground stand on its output, as on an LM2576."""
        out = {n for _, f, n in self.at[ref] if says(_SWITCH, f)}
        return out or {n for _, f, n in self.at[ref] if says(_OUT, f) and self.on(n, "coil") and any(self.pin(d, "K", "C", "-") == n and self.ground(self.pin(d, "A", "+") or "") for d in self.on(n, "diode"))}

    # -- which nets carry the power, and what makes them
    def _supplies(self) -> None:
        self.stores: dict[str, tuple[str, str, str | None, str | None]] = {}  # coil -> (its converter, which way it works, from, to)
        for ref in self.comps:  # a socket or a battery of two poles feeds the one that is not ground
            live = {n for _, _, n in self.at[ref] if not self.ground(n)}
            if self.source(ref) and len(live) == 1 and any(self.ground(n) for _, _, n in self.at[ref]):
                self.supply |= live
        for ref in [r for r, k in self.kind.items() if k in ("chip", "controller")]:
            pins, nodes = self.at[ref], self.nodes(ref)
            own = [n for p, f, n in pins if not self.ground(n) and (says(_OUT, f) or any(x["ref"] == ref and x["pin"] == p and x["type"] == "power_out" for x in self.nets[n]))]
            coils = [(c, far) for sw in dict.fromkeys(n for _, _, n in pins if n in nodes) for c in self.on(sw, "coil") if (far := self.across(c, sw)) and not self.ground(far)]
            for coil, far in dict.fromkeys(coils):
                over = [k for sw in nodes for d in self.on(sw, "diode") if self.pin(d, "A", "+") == sw and (k := self.pin(d, "K", "C", "-")) and k != far and not self.ground(k)]
                if set(over) & {n for _, f, n in pins if says(_IN, f)} and not any(says(_OUT, f) for _, f, _ in pins):  # its diode leads back to where it is fed from: what it works lies in line with the coil
                    self.stores[coil] = (ref, "", None, None)
                    continue
                up = [n for _, f, n in pins if says(_OUT, f) and not re.match(r"VREG", f, re.I) and n != far and n not in nodes and not self.ground(n)] or over
                if len(set(up)) > 1 or not up and any(self.source(p) for p in self.on(far, "plug", "battery")):  # it works on a battery, and where to is not written on its pins
                    self.stores[coil] = (ref, "", None, None)
                    continue  # gives out elsewhere than behind the coil: it steps up
                if up:
                    self.fed_by[ref] = far
                for out in up[:1] or [far]:
                    self.supply |= {out, far}
                    self.from_.setdefault(out, ref)
                    if any(says(_SWITCH, f) or re.fullmatch(r"(?:LX|SW|L)[12AB]", f, re.I) for _, f, m in pins if m == far):  # switched at both ends
                        self.stores[coil] = (ref, "both", far, out)
                        self.supply -= {far, out} & {n for n in (far, out) if n == far}
                        self.from_.pop(far, None)
                        self.fed_by.pop(ref, None)
                        continue
                    self.stores[coil] = (ref, "up" if up else "down", far, out)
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
                    if mine == theirs and self.kind[ref] == "pmos" and not self._pair(ref) and (self._pulled(self.legs(ref)[0]) or self.driver(self.legs(ref)[0], ref)):  # one that is worked, and is no guard, is fed at its source
                        into, out = self.legs(ref)[2], self.legs(ref)[1]
                if out not in self.from_ and into not in self._after(out):
                    self.from_[out] = ref

        for net in self.supply - set(self.from_):
            poles = [p for p in self.on(net, "plug") if len({n for _, _, n in self.at[p]}) == 2 and any(self.ground(n) for _, _, n in self.at[p])]
            if len(poles) == 1 and not any(self.source(p) for p in self.on(net, "plug", "battery")):
                self.entry.add(poles[0])

    def _pair(self, ref: str) -> bool:
        """Whether a transistor stands back to back with another: one gate, one source, two drains. Which way the current runs is then not in how they are wired."""
        gate, drain, source = self.legs(ref)
        return any(self.legs(q)[0] == gate and self.legs(q)[2] == source and self.legs(q)[1] != drain for q in self.on(source, self.kind[ref], but=ref)) if source else False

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

    def _foot(self, q: str) -> str | None:
        """The ground that a transistor's foot stands on, straight or over a resistor so small that it only measures."""
        foot = self.legs(q)[2]
        if not foot or self.ground(foot):
            return foot
        return next((t for r in self.on(foot, "resistor") if (t := self.across(r, foot)) and self.ground(t) and 0 < (_exact(str(self.comps[r].get("value") or "")) or 9) <= 1), None)

    def _switched(self, net: str) -> str | None:
        """The transistor that joins this net to ground, if there is one."""
        return next((q for q in self.on(net, "nmos", "npn") if self.legs(q)[1] == net and self._foot(q)), None)

    def _pulled(self, net: str | None) -> str | None:
        """The same, where a resistor may stand between."""
        return None if not net else self._switched(net) or next((q for r in self.on(net, "resistor") if (t := self.across(r, net)) and t not in self.supply and not self.ground(t) and (q := self._switched(t))), None)

    # -- what each is for
    def explain(self) -> None:
        for kind in ("nmos", "npn", "pmos", "pnp", "chip", "controller", "crystal", "clock", "fuse", "ferrite bead", "diode", "photodiode", "rectifier", "zener", "tvs", "led", "buzzer", "plug", "knob", "button", "switch", "relay", "relay contact", "resistor", "capacitor", "coil", "bridge", "hole", "probe point", "battery", "antenna"):
            for ref in [r for r, k in self.kind.items() if k == kind and not r.endswith("?")]:  # R? is every part that was not numbered yet, taken for one
                say = getattr(self, "_" + kind.replace(" ", "_"), None)
                words = self._idle(ref) or (say(ref) if say else None)
                words = words and re.sub(r"(?<![\w/])([A-Za-z0-9_.+-]{2,})(?:/[A-Za-z0-9_.+-]+){2,}", r"\1", words)  # a pin with four names is called by its first
                if words and not (ref in self.torn and re.search(r"nothing", words)):
                    self.does[ref] = words

    def joined(self, n: str, ref: str) -> bool:
        """Whether a wire leads anywhere from this part. One that has a name may go on where this file does not reach."""
        return bool(self.on(n, but=ref)) or not nameless(n)

    def _idle(self, ref: str) -> str | None:
        """A part of two ends that is not wired up: that can be said for certain, whatever it was meant for."""
        if self.kind[ref] not in ("resistor", "capacitor", "coil", "ferrite bead", "fuse", "diode", "zener", "led", "crystal", "nmos", "pmos", "npn", "pnp") or ref in self.torn or len(self.at[ref]) < 2:
            return None
        live = [n for n in dict.fromkeys(n for _, _, n in self.at[ref]) if self.joined(n, ref)]
        if len(live) == 1 and len({n for _, _, n in self.at[ref]}) == 1:
            return f"Does nothing as drawn: all its ends are on {'ground' if self.ground(live[0]) else self.say(live[0], ref, wire=True)}"
        return "Does nothing as drawn: only one of its ends is joined" if len(live) == 1 else "Does nothing as drawn: it is joined to nothing" if not live else None

    def _loads(self, net: str, but: str) -> str:
        return _and([self.call(r) for r in self._hangs(net, but)])

    def _hangs(self, net: str, but: str) -> list[str]:
        """What is worked by a transistor on this wire. A plug with many wires is not switched on by one of them."""
        there = [r for r in self.on(net, "plug", "relay", "coil", "led", "buzzer", but=but) if self.kind[r] != "plug" or len({n for _, _, n in self.at[r] if self.on(n, but=r)}) < 4]
        return there + [x for r in self.on(net, "resistor", but=but) if (t := self.across(r, net)) and t not in self.supply and not self.ground(t) and set(self.on(t, but=r)) == set(self.on(t, "led")) for x in self.on(t, "led")]

    def _when(self, q: str) -> str:
        gate = self.legs(q)[0]
        works = self.driver(gate, q)
        return f" when {works[0]} sets {works[1]} high" if works else f" while {told} is {'on' if gate in self.supply else 'high'}" if (told := self._told(gate)) else ""

    def _nmos(self, ref: str) -> str | None:
        gate, drain, source = self.legs(ref)
        if not (gate and drain and source) or len({gate, drain, source}) < 3:
            return None
        if self.ground(drain) and self._foot(ref) and not self.driver(gate, ref):
            self.block[ref] = "power"
            return "Guards against a supply plugged in the wrong way round" if self.kind[ref] == "nmos" and (gate in self.supply or any(self.across(r, gate) in self.supply for r in self.on(gate, "resistor"))) else None
        if self._foot(ref) and self.on(drain, but=ref):
            load, next_ = self._loads(drain, ref), [q for q in self._gates(drain) if q != ref]
            self.block[ref] = next(iter(self.on(drain, "plug", "relay", "buzzer") or next_), ref)
            return f"Switches {load} on{self._when(ref)}" if load else f"Pulls the {self.works(next_[0])} of {_and(next_)} to ground{self._when(ref)}" if next_ else f"Joins {self.say(drain, ref)} to ground{self._when(ref)}"
        if self.kind[ref] != "nmos" or self.ground(drain):
            return None
        if gate in self.supply and not {drain, source} & self.supply:  # the pair of resistors and the transistor between two voltages, as every I2C level shifter is built
            low, high = (next((t for r in self.on(n, "resistor") if (t := self.across(r, n)) in self.supply), None) for n in (source, drain))
            return f"Carries a signal between {self.say(source, ref)} at {self.level(gate)} and {self.say(drain, ref)} at {self.level(high)}" if high and high != gate and low in (gate, None) else None
        works = self.driver(gate, ref)
        return f"Joins {self.say(drain, ref)} and {self.say(source, ref)} while {works[0]} holds its gate high ({works[1]})" if works and drain in self.supply else None

    _npn = _nmos

    def _pmos(self, ref: str) -> str | None:
        gate, drain, source = self.legs(ref)
        if not (gate and drain and source) or len({gate, drain, source}) < 3 or self.ground(drain) or self.ground(source):
            return None
        down = [r for r in self.on(gate, "resistor") if (there := self.across(r, gate)) and self.ground(there)]
        alone = {self.kind[x] for x in self.on(gate, but=ref)} <= {"resistor", "zener", "capacitor", "tvs", "probe point"}
        q, works = self._pulled(gate), self.driver(gate, ref)
        fet = self.kind[ref] == "pmos"
        if fet and works and re.fullmatch(r"V(?:BUS|IN|CC|DD|SYS|USB)\d*|USB|\+?5V", works[1], re.I) and not q:
            self.block[ref] = "power"
            return f"Connects {self.level(drain, ref)} to {self.level(source, ref)} only while {works[0]} gets nothing at {works[1]}"
        if fet and source in self.supply and (drain in self.supply and down and alone and not works and not q or self.ground(gate)) and not any(self.source(p) for p in self.on(source, "plug", "battery")) and self.from_.get(drain) != ref and (drain in self.from_ or self.on(drain, "plug", "battery", "fuse")):  # what comes in stands at its drain: the other way round it would guard nothing
            self.block[ref] = "power"
            return "Guards against a supply plugged in the wrong way round"
        if fet and gate in self.supply and {drain, source} & self.supply:
            self.block[ref] = "power"
            return f"Connects {self.level(drain, ref)} to {self.level(source, ref)} only while {self.level(gate, ref)} is off"
        if source not in self.supply or not (works or q) or nameless(source) and source not in self.from_ and not self.on(source, "chip", "controller", "plug", "battery"):
            return None
        through = not self._pair(ref) and (drain not in self.supply or self.from_.get(drain) == ref)  # which way the current runs is known where the drain is fed from here alone
        load = "" if drain in self.supply and not nameless(drain) else self._loads(drain, ref)
        self.block.setdefault(ref, ref)
        how = f"when {works[0]} sets {works[1]} low" if works and not q else f"when {by[0]} sets {by[1]} high, through {q}" if (by := self.driver(self.legs(q)[0], q)) else f"when {q} is on"
        return f"Connects {self.level(source, ref)} and {self.level(drain, ref)} {how}" if not through else f"Switches {self.level(source, ref)} through to {load or self.say(drain, ref)} {how}" if self.on(drain, but=ref) else None

    _pnp = _pmos

    # -- chips
    def what_it_is(self, ref: str) -> str:
        """The first words of the library's own entry for a chip, or nothing where they speak of another part."""
        c = self.comps[ref]
        text = " ".join(str(c.get("description") or "").replace("\\n", " ").split())
        own = re.sub(r"[^A-Z0-9]", "", f"{c.get('value')} {c.get('part')}".upper())
        if not text or any(m[:3] not in own for m in re.findall(r"\b[A-Z]{1,4}\d{2,}[A-Z]\w*|\b[A-Z]{2,4}\d{3,}\w*", text) if not re.match(r"RS\d|IEEE|USB|SOT|SOIC|TO\d|ISO\d", m)):
            return ""
        said = ""
        for clause in re.split(r"(?<=[A-Za-z\d)])[,;.] | - ", text):
            if re.sub(r"[^A-Z0-9]", "", clause.upper()) in own:
                continue
            said = f"{said}, {clause}" if said else clause
            if len([w for w in re.findall(r"[A-Za-z]{3,}", said) if w.lower() not in _HOW]) > 1:  # "Low-Power" and "Dual" do not yet say what it is
                break
        said = re.sub(r"\s*\([^)]*(?:\)|$)", "", said).strip(" ,.;")
        if len(said) > 64:
            said = re.sub(r"(?:\s+(?:with|and|for|in|of|to|or|the|a|\S*\())+$", "", said[:64].rsplit(" ", 1)[0], flags=re.I).strip(" ,.;")
        return said if len(re.findall(r"[A-Za-z]{3,}", said)) > 0 else ""

    def _chip(self, ref: str) -> str | None:
        made = [n for n, by in self.from_.items() if by == ref]
        self.block[ref] = ref
        about = f"{self.comps[ref].get('description') or ''} {self.comps[ref].get('value') or ''}"
        plain = len({p for p, _, _ in self.at[ref]}) <= 8 and any(says(_IN, f) for _, f, _ in self.at[ref]) and any(says(_OUT, f) for _, f, _ in self.at[ref])  # in, out, ground and little else: a regulator, whatever it is called
        store = next((n for _, f, n in self.at[ref] if re.fullmatch(r"V?BATT?\d?", f, re.I) and n in made), None)
        if store and any(re.match(r"PROG|I?CHRG|ISET|ICHG|STAT", f, re.I) for _, f, _ in self.at[ref]) and (fed := self.fed(ref)):
            return f"Charges {self.level(store, ref)} from {self.level(fed, ref)}"
        if made and (plain or _MAKES.search(about) or any(says(_SWITCH, f) for _, f, _ in self.at[ref])):
            fed = self.fed(ref)
            return f"Makes {_and([self.level(n, ref) for n in made])}{f' out of {self.level(fed, ref)}' if fed else ''}"
        apart = self._two_sides(ref)
        tells = [t for t in (apart, self._amplifies(ref), self._measures(ref), self._speaks(ref), "" if "light" in apart else self._drives(ref)) if t][:2]
        if made:
            tells.append(f"{'also ' if tells else ''}gives {_and([self.level(n, ref) for n in made])}")
        if not tells:
            return None
        what = self.what_it_is(ref)
        return f"{_cap(what)}: {' and '.join(tells)}" if what else _cap(" and ".join(tells))

    def _two_sides(self, ref: str) -> str:
        """A chip that stands between two voltages, or two sides that share no wire."""
        a, b = (next((n for _, f, n in self.at[ref] if re.fullmatch(p, f, re.I) and n in self.supply), None) for p in (r"V(?:CC|DD)[_ ]?A|V(?:CC|DD|REF)[_ ]?1|VL|LV", r"V(?:CC|DD)[_ ]?B|V(?:CC|DD|REF)[_ ]?2|VH|HV"))
        if a and b and a != b:
            return f"passes signals between the {self.level(a)} side and the {self.level(b)} side"
        if re.search(r"opto-?(?:coupler|isolator)|photo-?coupler", f"{self.comps[ref].get('description')} {self.comps[ref].get('part')}", re.I):
            legs = {p: n for p, _, n in self.at[ref]}
            ends = [next((w for n in (legs.get(p) for p in pair) if n and n not in self.supply and not self.ground(n) and (w := self._told(n))), "") for pair in ("12", "34")] if set(legs) == set("1234") else ["", ""]
            return f"passes {ends[0]} on to {ends[1]} by light, so that no current runs across" if all(ends) else "passes a signal on by light, so that no current runs across"
        return ""

    def _amplifies(self, ref: str) -> str:
        """What the amplifiers in one case do, from how each one's output comes back to its minus."""
        at = {int(p): (f, n) for p, f, n in self.at[ref] if p.isdigit()}
        about = f"{self.comps[ref].get('description') or ''} {self.comps[ref].get('part') or ''}"
        units = next((u for u in _UNITS if len(at) == (8 if len(u) == 2 else 14) and all(at.get(m, ("",))[0] == "-" and at.get(p, ("",))[0] == "+" and o in at for o, m, p in u)), ())
        found = [(at[o][1], at[m][1], at[p][1]) for o, m, p in units]
        if not units and sum(f == "+" for _, f, _ in self.at[ref]) == 1 == sum(f == "-" for _, f, _ in self.at[ref]) and (out := next((n for _, f, n in self.at[ref] if f in ("", "OUT", "VOUT")), None)):
            found = [(out, self.pin(ref, "-"), self.pin(ref, "+"))]
        did: dict[str, list[str]] = {}
        outs = {out for out, _, _ in found}
        for out, minus, plus in found:
            if self.ground(plus) and out == minus or not self.on(out, but=ref) and out != minus or not self.on(plus, but=ref):
                continue  # not used
            back = [r for r in self.on(out, "resistor", "knob") if r in self.on(minus)]
            if out == minus:
                did.setdefault("passes on, with more strength,", []).append(self._heard(plus, ref))
            elif "comparator" in about.lower() and not back:
                did.setdefault("compares", []).append(f"{self._heard(plus, ref)} with {self._heard(minus, ref)}")
            elif back:
                self.amps[minus] = (ref, out)
                feet = [t for r in self.on(minus, "resistor") if r not in back and (t := self.across(r, minus))]
                still = self.ground(plus) or plus in self.supply or self._steady(plus)
                heard = [t for t in feet if not self.ground(t) and t not in self.supply] if still else [plus]
                gives = [x for x in self.on(minus, "chip", "photodiode", "plug", but=ref)] if still and not feet else []  # a current that goes straight into its minus
                did.setdefault("amplifies", []).extend([*(self._heard(t, ref) for t in heard if t not in outs), *(f"the current of {x}" for x in gives)])
        return " and ".join(f"{verb} {_and(list(dict.fromkeys(what)), 3)}" for verb, what in did.items() if what)

    def _heard(self, n: str, ref: str) -> str:
        """A signal by its name, or by the part it comes through."""
        if not nameless(n) or n in self.supply:
            return self.say(n, ref)
        if self._steady(n):
            return "a steady voltage"
        through = next((x for x in self.on(n, "capacitor", "resistor", "diode", but=ref) if (t := self.across(x, n)) and t not in self.supply and not self.ground(t)), None)
        far = self.across(through, n) if through else None
        return short(far) if far and not nameless(far) else f"what comes through {through}" if through else f"what comes from {self.say(n, ref)}"

    def _steady(self, n: str) -> bool:
        """Whether only resistors to a supply and to ground, and capacitors, stand on a wire besides chips: a voltage to compare with, not a signal."""
        ends = [self.across(r, n) for r in self.on(n, "resistor")]
        return bool(ends) and all(t and (self.ground(t) or t in self.supply) for t in ends) and not self.on(n, "plug", "knob", "diode", "photodiode", *TRANSISTORS) and all((t := self.across(c, n)) and self.ground(t) for c in self.on(n, "capacitor"))

    def _measures(self, ref: str) -> str:
        pairs = [(re.compile(rf"^(?:V?IN|IP|SENSE|SNS|RS|CS|IS){sign}$", re.I)) for sign in (r"(?:\+|P)", r"(?:-|N|M)")]
        plus, minus = (next((n for _, f, n in self.at[ref] if way.match(f)), None) for way in pairs)
        if plus and minus and plus != minus and re.search(r"current", str(self.comps[ref].get("description") or ""), re.I) and not re.search(r"driver|controller|converter|charger", str(self.comps[ref].get("description") or ""), re.I):
            by = next((r for r in self.on(plus, "resistor") if r in self.on(minus)), None)
            if by or not self.on(plus, "resistor"):
                return f"measures the current {f'through {by}' if by else f'between {self.say(plus, ref)} and {self.say(minus, ref)}'}"
        return ""

    def _speaks(self, ref: str) -> str:
        """With whom a chip speaks, and over what: its pins are called so, and the wires on them lead there."""
        said = []
        usb = [n for _, f, n in self.at[ref] if any(_USB.match(x) for x in f.split("/")) and not n.startswith("unconnected-")]
        if len(set(usb)) > 1 and (plugs := [p for p in self.comps if self.kind[p] == "plug" and all(p in self._reach(n, ref) for n in list(dict.fromkeys(usb))[:2])]):
            said.append(f"speaks USB at {_and([self.call(p) for p in plugs[:2]])}")
        high, low = self.wire_of(ref, re.compile(r"^CAN_?H$", re.I)), self.wire_of(ref, re.compile(r"^CAN_?L$", re.I))
        if high and low:
            kind, who = self._partners(ref, [high, low])
            said.append(f"speaks on the CAN wires{f' at {_and([self.call(p) for p in who], 3)}' if kind == 'plug' else ''}")
        a, b = self.wire_of(ref, re.compile(r"^A$", re.I)), self.wire_of(ref, re.compile(r"^B$", re.I))
        if a and b and {"RO", "DI"} <= {f.upper() for _, f, _ in self.at[ref]}:
            kind, who = self._partners(ref, [a, b])
            said.append(f"speaks on the two wires of RS-485{f' at {_and([self.call(p) for p in who], 3)}' if kind == 'plug' else ''}")
        clock, data, select = (self.wire_of(ref, p) for p in (_CLOCK, _DATA, _SELECT))
        sda, scl = self.wire_of(ref, _SDA), self.wire_of(ref, _SCL)
        bits, frame = self.wire_of(ref, _BITS), self.wire_of(ref, _FRAME)
        send, take = self.wire_of(ref, _TX), self.wire_of(ref, _RX)
        ways = [("I2S sound", [bits, frame])] if bits and frame else [("SPI", [clock, data])] if clock and data and clock != data and select else [("I2C", [sda, scl])] if sda and scl else []
        ways = [w for w in ways if not set(w[1]) & set(usb)]
        for name, nets in [*ways, *([("a serial line", [send, take])] if send and take else [])]:
            kind, who = self._partners(ref, nets)
            if not who or len(set(nets)) < 2:
                continue
            for w in who if kind == "controller" else []:
                self.talks.setdefault(w, []).append(ref)
            if kind == "chip" and (len(who) > 1 or name == "I2C" or any(self.on(n, "plug") for n in nets)):  # two sensors on one pair of wires do not speak with each other
                said.append(f"shares {name} with {_and(who, 3)}")
            else:
                said.append(f"speaks with {'what is plugged in at ' if kind == 'plug' else ''}{_and([self.call(w) for w in who], 3)} over {name}")
        return " and ".join([*said[:1], *(t.replace("speaks ", "", 1) if t.startswith("speaks ") and said[0].startswith("speaks ") else t for t in said[1:2])])

    def _drives(self, ref: str) -> str:
        """What hangs on a chip's outputs: transistors, lights, or what is plugged in."""
        gates, lights, plugs, chain = [], [], [], []
        for p, f, n in self.at[ref]:
            kind = self.type.get((ref, p), "")
            if n in self.supply or self.ground(n) or n.startswith("unconnected-") or kind in ("input", "power_in") or len({r for r, _ in self.chip_pins(n)}) > 1 and kind not in ("output", "tri_state", "open_collector"):
                continue
            out = kind in ("output", "tri_state", "open_collector", "open_emitter", "power_out") or bool(_DRIVES.match(f))
            if not out and self.on(n, "plug", "button", "switch") or f in ("+", "-"):
                continue  # what comes in from outside may work it as well
            behind = [n, *(t for r in self.on(n, "resistor") if (t := self.across(r, n)) and t not in self.supply and not self.ground(t))]
            gates += [q for t in behind for q in self._gates(t)]
            lights += [x for t in behind for x in self.on(t, "led") if t in (self.pin(x, "A", "+"), self.pin(x, "K", "C", "-"))]
            if out and _DRIVES.match(f):
                plugs += [r for r in self.on(n, "plug", "buzzer")]
        gates, lights, plugs = (list(dict.fromkeys(x)) for x in (gates, lights, plugs))
        verb = "controls" if {"+", "-"} <= {f for _, f, _ in self.at[ref]} else "switches"  # an amplifier opens a transistor as far as it needs
        what = [*([f"{verb} {self.many(gates, 'transistors')}"] if gates else []), *([f"lights {self.many(lights, 'lights')}"] if lights else []), *([f"drives {_and([self.call(r) for r in plugs], 3)}"] if plugs else [])]
        return " and ".join(what)

    @staticmethod
    def many(refs: list[str], word: str) -> str:
        return _and(refs) if len(refs) < 5 else f"{len(refs)} {word}"

    def _controller(self, ref: str) -> str | None:
        self.block[ref] = ref
        reads, works, buses = [], [], []
        for _, f, n in self.at[ref]:
            if n in self.supply or self.ground(n) or n.startswith("unconnected-") or len(self.nets[n]) < 2 or _RESET.search(f):
                continue
            ends = [n, *(g for r in self.on(n, "resistor") if (g := self.across(r, n)) and g not in self.supply and not self.ground(g))]
            gates = [q for g in ends for q in self._gates(g)]
            lights = [x for g in ends for x in self.on(g, "led")]
            if (gates or lights) and len({r for r, _ in self.chip_pins(n)}) > 1 and (self.driver(n) or ("",))[0] != ref:
                continue  # another chip is on the wire too, and works it, or it is not known which does
            if gates or lights:
                works += [x for q in gates if (d := self.legs(q)[1]) for x in self._hangs(d, q) or [q]] + lights
            elif self.on(n, "plug") and any(p.search(x) for x in ("" if f.count("/") > 2 else f, short(n)) for p in (_WIRE_I2C, _WIRE_TX)):  # it speaks there, and does not read
                buses += self.on(n, "plug") if _WIRE_I2C.search(short(n) if f.count("/") > 2 else f"{f} {short(n)}") else []
            elif self.on(n, "button", "switch", "knob") or self.on(n, "plug") and any((t := self.across(r, n)) and t in self.supply for r in self.on(n, "resistor")):
                reads += [self.call(r) for r in self.on(n, "button", "switch", "knob", "plug")]
        reads, works = list(dict.fromkeys(reads)), list(dict.fromkeys(works))
        keys = [r for r in reads if self.kind.get(r) == "button"]
        if len(keys) > 6:
            reads = [f"{len(keys)} buttons", *(r for r in reads if r not in keys)]
        lights = [r for r in works if self.kind.get(r) == "led"]
        if len(lights) > 4:
            works = [*(r for r in works if r not in lights), f"{len(lights)} lights"]
        works = [self.call(r) if r in self.kind else r for r in works]
        sockets = [self.call(p) for p in dict.fromkeys(buses) if buses.count(p) > 1]
        talks = [*dict.fromkeys(self.talks.get(ref, [])), *([f"what is plugged in at {_and(sockets)}"] if sockets else [])]
        said = [f"reads {_and(reads, 6)}" if reads else "", f"works {_and(works, 6)}" if works else "", f"speaks with {_and(talks, 6)}" if talks else ""]
        return f"Runs the program: {_and([s for s in said if s], 9)}" if any(said) else "Runs the program"

    def _crystal(self, ref: str) -> str | None:
        chips = list(dict.fromkeys(r for _, _, n in self.at[ref] if not self.ground(n) for r, _ in self.chip_pins(n)))
        if not chips:
            return None
        self.block[ref] = chips[0]
        return f"Gives {_and(chips)} {'its' if len(chips) == 1 else 'their'} beat{self._beat(ref)}"

    def _beat(self, ref: str) -> str:
        beat = re.search(r"\d+(?:[.,]\d+)?\s*(?:[kMG]?Hz|[kMG])(?![A-Za-z0-9])", str(self.comps[ref].get("value") or ""), re.I)
        return f" ({beat[0]})" if beat else ""

    def _clock(self, ref: str) -> str | None:
        gets = _and([r for _, f, n in self.at[ref] if n not in self.supply and not self.ground(n) for r, _ in self.chip_pins(n)])
        self.block[ref] = ref
        return f"Gives {gets} the beat{self._beat(ref)}" if gets else None

    def _fuse(self, ref: str) -> str | None:
        ends = self.two(ref)
        if not ends:
            return None
        self.block[ref] = "power"
        plug = next((p for n in ends for p in self.on(n, "plug", "battery") if self.source(p)), None)
        far = next((p for n in ends for p in self.on(n, "plug") if p != plug and n not in {m for _, _, m in self.at[plug]}), None) if plug else None
        again = re.search(r"poly|resettable|ptc", f"{self.comps[ref].get('part')} {self.comps[ref].get('description')}", re.I)
        way = f"{f' from {self.call(plug)}' if plug else ''}{f' to {self.call(far)}' if far else ''}" or f" {self.between(ends[0], ends[1], ref)}"
        return f"Cuts the current{way} when it gets too high{', and lets it flow again once cool' if again else ''}"

    def _ferrite_bead(self, ref: str) -> str | None:
        ends = self.two(ref)
        return f"Blocks fast noise {self.between(ends[0], ends[1], ref)}" if ends else None

    def _diode(self, ref: str) -> str | None:
        pins = [(f.upper(), n) for _, f, n in self.at[ref]]
        a_s, k_s, mid = (list(dict.fromkeys(n for f, n in pins if re.fullmatch(p, f) and self.on(n, but=ref))) for p in (r"A\d?|\+", r"K\d?|C|-", r"COM(?:MON)?|A/?K|K/?A"))
        keyed = self._keyed(ref, [n for _, n in pins])
        if keyed:
            return keyed
        if mid and len(a_s) == len(k_s) == 1 and self.ground(a_s[0]) and k_s[0] in self.supply:
            return f"Keeps {self.say(mid[0], ref)} between ground and {self.level(k_s[0], ref)}"
        relay = next((r for r in self.kind if self.kind[r] == "relay" and len(ends := set(n for _, n in pins)) == 2 and ends <= {n for _, _, n in self.at[r]} and any(n in self.supply for n in ends) and any(self._switched(n) for n in ends)), None)
        if relay:
            self.block[ref] = self.block[relay] = relay
            return f"Takes up the voltage leap of the coil of {self.call(relay)} when it is switched off"
        if mid or not a_s or len(k_s) != 1:
            return None
        k = k_s[0]
        if len(a_s) > 1:
            return f"Feeds {self.say(k, ref)} from {_and([self.say(a, ref) for a in a_s])}, whichever is higher" if len(a_s) == 2 and set(a_s) <= self.supply else None
        a = a_s[0]
        if a == k:
            return None
        q = self._switched(a)
        if q and k in self.supply:
            load = self._loads(a, ref)
            self.block[ref] = self.block.get(q, q)
            return f"Protects {q}: gives the current of {load or self.say(a, ref)} a way out when {q} switches off"
        coil = next(iter(self.on(k, "coil")), None)
        if self.ground(a) and coil and (chip := next((r for r in self.on(k, "chip", "controller") if k in self.nodes(r)), None)):
            self.block[ref] = chip
            return f"Carries the current of the coil {coil} on while {chip} pauses"
        if any(says(_SWITCH, f) for r in self.on(a, "chip", "controller") if self.from_.get(k) == r for _, f, n in self.at[r] if n == a) and (coil := next(iter(self.on(a, "coil")), None)):
            self.block[ref] = self.from_[k]
            return f"Passes each push of the coil {coil} on to {self.say(k, ref)}, and lets nothing back"
        if (coil := next(iter(self.on(a, "coil")), None)) and self.stores.get(coil, ("", 1))[1] == "" and any(n == k and says(_IN, f) for _, f, n in self.at[self.stores[coil][0]]):
            self.block[ref] = self.stores[coil][0]
            return f"Carries the current of the coil {coil} on while {self.stores[coil][0]} pauses"
        if self.on(a, "coil") or self.on(k, "coil") and k not in self.supply:
            return None
        if self._below(a) and k not in self.supply and not self.ground(k):
            return f"Keeps {self.say(k, ref)} from going below {self.say(a, ref)}" if self.on(k, "chip", "controller", "plug", "resistor") else None
        if self.ground(a):
            if k in self.supply:
                self.block[ref] = "power"
                return f"Conducts only when {self.say(k, ref)} is plugged in the wrong way round" if any(self.source(p) for p in self.on(k, "plug", "battery")) else None
            return f"Keeps {self.say(k, ref)} from going below ground" if self.chip_pins(k) or self.on(k, "plug") else None
        if a in self.supply:
            return f"Lets current flow from {self.say(a, ref)} to {self.say(k, ref)}, never back" if not self.ground(k) else None
        if k in self.supply and self.on(a, "resistor") and any(self.type.get((x["ref"], x["pin"])) not in ("output", "power_out", "power_in") and not says(_OUT, f) for x in self.nets[a] if self.kind[x["ref"]] in ("chip", "controller") for f in [next((f for p, f, _ in self.at[x["ref"]] if p == x["pin"]), "")]):
            return f"Keeps {self.say(a, ref)} from rising above {self.level(k, ref)}"
        return None

    def _keyed(self, ref: str, nets: list[str]) -> str | None:
        """A diode behind each key of a keyboard that is read in rows and columns."""
        for n in dict.fromkeys(nets):
            keys = self.on(n, "button", "switch")
            line = next((m for m in nets if m != n), None)
            if keys and line and set(self.on(n, but=ref)) == set(keys) and len(self.on(line, "diode")) > 1 and line not in self.supply and not self.ground(line):
                self.keys += keys
                self.block[ref] = "keys"
                self.block.update(dict.fromkeys(keys, "keys"))
                return f"Keeps {_and(keys)} apart from the other keys on {self.say(line, ref, wire=True) if nameless(line) else short(line)}"
        return None

    def _photodiode(self, ref: str) -> str | None:
        reads = next((p for n in sorted({n for _, _, n in self.at[ref]}, key=lambda n: (len(self.nets[n]), n)) if not self.ground(n) and n not in self.supply for p in self.chip_pins(n)), None)  # its own wire, not the one that all of them share
        return f"Turns light into a small current, for {reads[0]} ({reads[1]})" if reads else None

    def _rectifier(self, ref: str) -> str | None:
        out = self.pin(ref, "+")
        return f"Turns alternating current into direct current for {self.say(out, ref)}" if out and self.pin(ref, "-") else None

    def _zener(self, ref: str) -> str | None:
        ends = self.two(ref)
        if not ends:
            return None
        for q in (q for n in ends for q in self._gates(n) if self.kind[q] in ("nmos", "pmos")):
            if self.legs(q)[2] in ends:
                self.block[ref] = self.block.get(q, q)
                value = re.match(r"([0-9.]+) ?V", str(self.comps[ref].get("value") or ""))
                return f"Protects the gate of {q}: never more than about {value[1]} V" if value else f"Protects the gate of {q} from too much voltage"
        k, a, value = self.pin(ref, "K", "C"), self.pin(ref, "A"), re.match(r"\s*(\d+(?:[.,V]\d+)?) ?V?\b", str(self.comps[ref].get("value") or ""), re.I)
        if k and a and self.ground(a) and value and re.search(r"\dV|V\d", str(self.comps[ref].get("value")), re.I) and self.on(k, but=ref):
            self.block[ref] = "power" if k in self.supply else next(iter(self.on(k, "plug", "chip", "controller")), ref)
            return f"Keeps {self.say(k, ref, wire=True)} below about {re.sub('[,Vv]', '.', value[1])} V"
        return self._tvs(ref)

    def _tvs(self, ref: str) -> str | None:
        live = [n for n in dict.fromkeys(n for _, _, n in self.at[ref]) if not self.ground(n) and self.on(n, but=ref)]
        if not live or not any(self.ground(n) for _, _, n in self.at[ref]):
            return None
        self.block[ref] = "power" if live[0] in self.supply else next(iter(self.on(live[0], "plug")), ref)
        return f"Leads voltage peaks on {_and([self.say(n, ref, wire=True) for n in live]) if len(live) < 3 or not any(nameless(n) for n in live) else f'{len(live)} wires'} to ground"

    def _led(self, ref: str) -> str | None:
        self.block[ref] = ref
        if (data := self.pin(ref, "DIN", "DI")) and (self.pin(ref, "DOUT", "DO")):
            told = next((x for x in sorted(self._reach(data, ref)) if self.kind[x] in ("chip", "controller", "plug") or self.kind[x] == "led" and self.pin(x, "DOUT", "DO") in (data, *(self.across(r, data) for r in self.on(data, "resistor")))), None)
            hands = next(iter(self.on(self.pin(ref, "DOUT", "DO"), "led", but=ref)), None)
            return f"A colour light: takes its orders from {self.call(told)}{f' and passes the rest on to {hands}' if hands else ''}" if told else None
        a, k = self.pin(ref, "A", "+"), self.pin(ref, "K", "C", "-")
        if not (a and k):
            legs = [(f, n) for _, f, n in self.at[ref] if re.fullmatch(r"(?:[RGB]|RED|GREEN|BLUE)_?[AK]?|[AK]_?[RGB]", f, re.I)]
            works = [w for _, n in legs if (w := self.driver(n, ref))]
            return f"A light of several colours: {works[0][0]} works it by {_and([w[1] for w in works], 9)}" if len(works) > 1 and len({w[0] for w in works}) == 1 else None
        for net, high in ((a, True), (k, False)):
            other = k if high else a
            far = [other, *(t for r in self.on(other, "resistor") if (t := self.across(r, other)))]
            rests = any(self.ground(t) if high else t in self.supply for t in far)
            works = self.driver(net, ref)
            if rests and not works and net not in self.supply and not self.ground(net) and (told := self._told(net)) and any(self.chip_pins(t) for t in (net, *(self.across(r, net) for r in self.on(net, "resistor"))) if t):
                return f"Lights up while {told} is {'high' if high else 'low'}"
            if works and rests:
                return f"Lights up when {works[0]} sets {works[1]} {'high' if high else 'low'}"
            if high and rests:
                fed = next((t for r in self.on(a, "resistor") if (t := self.across(r, a)) in self.supply), a if a in self.supply else None)
                if fed:
                    return f"Lights up while {self.level(fed, ref)} is on"
        for net, rest in ((k, a), (a, k)):  # the way through it is closed by a transistor
            q = self._pulled(net) if net == k else None
            if q and any(t in self.supply for t in (rest, *(self.across(r, rest) for r in self.on(rest, "resistor")))):
                return f"Lights up when {q} is on"
        beside = [x for n in (a, k) for x in self.on(n, "led", but=ref) if set(self.on(n)) == {ref, x} and n in (self.pin(x, "A", "+") if n == k else self.pin(x, "K", "C", "-"),)]
        return f"In line with {_and(beside)}: they light together" if beside else None

    def _buzzer(self, ref: str) -> str | None:
        self.block[ref] = self.block.get(ref, ref)
        for _, _, n in self.at[ref]:
            if n in self.supply or self.ground(n) or n.startswith("unconnected-"):
                continue
            q, works = self._pulled(n), self.driver(n, ref)
            if q or works:
                by = self.driver(self.legs(q)[0], q) if q else None
                return f"Makes sound when {by[0]} sets {by[1]} high" if by else f"Makes sound when {q} is on" if q else f"Makes sound: {works[0]} works it by {works[1]}"
        return None

    def _knob(self, ref: str) -> str | None:
        legs = {p: n for p, _, n in self.at[ref]}
        if set(legs) != {"1", "2", "3"}:
            return None
        one, mid, three = legs["1"], legs["2"], legs["3"]
        self.block[ref] = ref
        if mid in (one, three) or any(n.startswith("unconnected-") for n in (one, three)):
            far = next((n for n in (one, three) if n != mid and not n.startswith("unconnected-")), None)
            return f"A resistor to be set by hand, between {self.say(mid, ref)} and {self.say(far, ref)}" if far and not mid.startswith("unconnected-") and self.on(far, but=ref) and self.on(mid, but=ref) else None
        if not self.joined(mid, ref):
            return "Does nothing as drawn: its middle pin is not joined"
        low, high = ((one, three) if self.ground(one) or one not in self.supply else (three, one))
        ends = f"between {'ground' if self.ground(low) else self.level(low, ref)} and {'ground' if self.ground(high) else self.level(high, ref)}"
        return f"Turned by hand: gives {self.say(mid, ref)} a voltage {ends}" if {low, high} & self.supply else f"Turned by hand: gives {self.say(mid, ref)} a part of {self.say(high if self.ground(low) else low, ref)}" if self.ground(low) or self.ground(high) else None

    def _battery(self, ref: str) -> str | None:
        plus = self.pin(ref, "+") or next((n for _, _, n in self.at[ref] if n in self.supply), None)
        self.block[ref] = "power"
        return f"Feeds {self.say(plus, ref)}" if plus and not self.ground(plus) and self.on(plus, but=ref) else None

    def _antenna(self, ref: str) -> str | None:
        chip = next((c for _, _, n in self.at[ref] if (c := self._radio(n))), None)
        self.block[ref] = chip or ref
        return f"The antenna of {chip}" if chip else None

    def _radio(self, net: str, to: str = "chip") -> str | None:
        """The chip with a radio pin, or the antenna, at the end of a path of small coils and capacitors."""
        todo, seen = [net], {net}
        while todo:
            n = todo.pop()
            if self.ground(n) or n in self.supply or len(seen) > 14:
                continue
            hit = next((r for r, f in self.chip_pins(n) if re.match(r"(?:ANT|RF|LNA_IN)", f, re.I)), None) if to == "chip" else next(iter(self.on(n, "antenna")), None)
            if hit:
                return hit
            for r in self.on(n, "coil", "capacitor", "resistor"):
                t = self.across(r, n)
                if t and t not in seen and (self.kind[r] != "resistor" or ohms(str(self.comps[r].get("value") or "")) == 0):
                    seen.add(t)
                    todo.append(t)
        return None

    def _tunes(self, ref: str, nets: tuple[str, ...]) -> str | None:
        """A small coil or capacitor on the way from a radio pin to its antenna."""
        for n in nets:
            if (chip := self._radio(n)) and (mast := self._radio(n, "antenna")):
                self.block[ref] = chip
                return f"Fits the radio of {chip} to the antenna {mast}"
        return None

    def _relay(self, ref: str) -> str | None:
        nets = [n for _, _, n in self.at[ref]]
        for n in dict.fromkeys(nets):
            q = self._switched(n)
            if not q or self._gates(n):
                continue
            named = {f.upper(): m for _, f, m in self.at[ref]}
            common, shut, rest = named.get("COM"), named.get("NO"), named.get("NC")
            self.block[ref] = ref
            if common and (shut or rest):
                live = [w for w, m in ((f"to {self.say(shut, ref)} while {q} is on", shut), (f"to {self.say(rest, ref)} while it is off", rest)) if m and self.on(m, but=ref)]
                return f"Joins {self.say(common, ref)} {' and '.join(live)}" if live else None
            coil = next((m for m in dict.fromkeys(nets) if m in self.supply), None)
            wires = [m for m in dict.fromkeys(nets) if m != n and (m != coil or nets.count(m) > 1) and self.on(m, but=ref)]
            return f"A switch that {q} works, between {_and([self.say(m, ref) for m in wires], 4)}" if coil and len(wires) > 1 else f"A switch that {q} works" if coil else None
        return None

    def _relay_contact(self, ref: str) -> str | None:
        com, no, nc = (next((n for p, _, n in self.at[ref] if re.search(rf"\b{x}\b", p, re.I)), None) for x in ("COM", "NO", "NC"))
        if com and (no or nc):
            return " and ".join(x for x in (f"Joins {self.say(com, ref)} to {self.say(no, ref)} while its relay is on" if no else "", f"{'joins' if no else 'Joins'} {self.say(com, ref)} to {self.say(nc, ref)} while its relay is off" if nc else "") if x)
        return None

    def _reads(self, net: str) -> str:
        pins = self.chip_pins(net)
        return f"{pins[0][0]} reads it on {pins[0][1]}" if pins else ""

    def _plug(self, ref: str) -> str | None:
        words, chips = [], []
        self.block[ref] = self.block.get(ref, ref)
        for pin, _, n in self.at[ref]:
            if not self.joined(n, ref):
                continue
            q = self._switched(n)
            goes = self.level(n, ref) if not nameless(n) or n in self.supply or len(self.chip_pins(n)) == 1 else f"to {_and([r for r in self.on(n, but=ref) if self.kind[r] != 'probe point'], 3) or 'a probe point'}"
            words.append(f"{pin} ground" if self.ground(n) else f"{pin} {goes}, joined to ground by {q}" if q and not (nameless(n) and goes == f"to {q}") else f"{pin} {goes}")
            if not self.ground(n) and n not in self.supply:
                chips += [r for r in self.comps if self.kind[r] in ("controller", "chip") and r in self._reach(n, ref)]
        if not words:
            return "A connector that is joined to nothing yet"
        words, nets = list(dict.fromkeys(words)), {n for _, _, n in self.at[ref]}
        if self.source(ref) and len(nets) == 2 and any(self.ground(n) for n in nets):
            self.block[ref] = "power"
            return f"Power comes in here. Pins: {', '.join(words)}"
        if len(words) <= 6:
            return f"A connector. Pins: {', '.join(words)}"
        chips.sort(key=lambda r: (self.kind[r] != "controller", -chips.count(r)))
        return f"A connector with {len(words)} pins in use{f', to {_and(chips, 4)}' if chips else ''}"

    def _button(self, ref: str) -> str | None:
        self.block[ref] = self.block.get(ref, ref)
        text = f"{self.comps[ref].get('value')} {self.comps[ref].get('part')} {self.comps[ref].get('description')}".lower()
        a, b, c = (self.pin(ref, x) for x in "ABC")
        if re.search(r"encoder|\bec11", text) and a and b and c and self.ground(c) and (pins := [p for n in (a, b) for p in self.chip_pins(n)]):
            return f"A turning knob: {pins[0][0]} counts its steps on {_and([f for r, f in pins if r == pins[0][0]])}"
        if "spdt" in text and a and b and c and len(self.at[ref]) - sum(f.upper() in ("SH", "SHIELD", "MP") for _, f, _ in self.at[ref]) == 3 and all(self.on(n, but=ref) for n in (a, b, c)) and len({a, b, c}) == 3:
            return f"Joins {self.say(b, ref)} to {self._or_ground(a, ref)} or to {self._or_ground(c, ref)}, as it is set"
        nets = list(dict.fromkeys(n for _, _, n in self.at[ref]))
        live = [n for n in nets if not self.ground(n)]
        push = "pressed" if self.kind[ref] == "button" else "closed"
        if len(live) == 2 == len(nets):
            if not all(self.joined(n, ref) for n in live):
                return "Does nothing as drawn: only one of its sides is joined"
            closed = any(re.search(r"\bNC\b", p) for p, _, _ in self.at[ref])
            return f"{'Parts' if closed else 'Joins'} {self.say(live[0], ref)} and {self.say(live[1], ref)} while {push}"
        if len(live) != 1 or len(nets) < 2 or not self.on(live[0], but=ref):
            return None
        pin = next(iter(self.chip_pins(live[0])), None)
        if pin and self.kind[pin[0]] == "controller" and re.search(r"(?:^|/)N?(?:RESET|RST|MCLR|RUN)(?:$|/)", pin[1], re.I):
            return f"Restarts {pin[0]} when {push} (pin {pin[1]})"
        return f"Joins {self.say(live[0], ref, wire=not pin)} to ground while {push}{f'; {self._reads(live[0])}' if pin and not nameless(live[0]) else ''}"

    _switch = _button

    def _or_ground(self, n: str, ref: str) -> str:
        return "ground" if self.ground(n) else self.level(n, ref)

    def _bridge(self, ref: str) -> str | None:
        """Two or three pads that a drop of solder or a cap joins; its library name says how it is drawn."""
        text = f"{self.comps[ref].get('part')} {self.comps[ref].get('value')} {self.comps[ref].get('footprint')}".lower()
        joined = [(p, f, n) for p, f, n in self.at[ref] if self.joined(n, ref)]
        nets = list(dict.fromkeys(n for _, _, n in joined))
        self.block[ref] = next((r for n in nets if n not in self.supply and not self.ground(n) for r, _ in self.chip_pins(n)), ref)
        if len(nets) < 2:
            return "Does nothing as drawn: fewer than two of its pads are joined"
        a, b = (self._or_ground(n, ref) for n in nets[:2])
        if len(self.at[ref]) == 2:
            if "nettie" in text or "net_tie" in text:
                return f"Joins {self.say(nets[0], ref)} and {self.say(nets[1], ref)} at one place"
            return f"Joins {a} and {b} once it is closed by hand" if "open" in text else f"Joins {a} and {b} until it is cut or opened" if re.search(r"bridged|closed", text) else f"A place to join {a} and {b} by hand"
        mid = next((n for p, f, n in joined if f.upper() in ("C", "COM") or p == "2" and not any(x[1] for x in joined)), None)
        ends = [n for n in nets if n != mid]
        return f"Set by hand: joins {self.say(mid, ref)} to {self._or_ground(ends[0], ref)} or to {self._or_ground(ends[1], ref)}" if mid and len(self.at[ref]) == 3 and len(ends) == 2 else None

    def _network(self, ref: str) -> str | None:
        """Several resistors in one case."""
        pairs, common = [], self.pin(ref, "common", "COM")
        by = {f.upper(): n for _, f, n in self.at[ref] if f}
        if common:
            pairs = [(n, common) for f, n in by.items() if n != common]
        else:
            pairs = [(by[f"R{i}.1"], by[f"R{i}.2"]) for i in range(1, 9) if f"R{i}.1" in by and f"R{i}.2" in by]
        pairs = [(a, b) for a, b in pairs if self.on(a, but=ref) and self.on(b, but=ref)]
        if not pairs:
            return None
        held = [(b, a) if a in self.supply or self.ground(a) else (a, b) for a, b in pairs]
        rests = {b for _, b in held}
        names, them = _and([self.say(a, ref) for a, _ in held], 4), "them" if len(held) > 1 else "it"
        if len(rests) == 1 and not {a for a, _ in held} & (self.supply | rests):
            rest = rests.pop()
            if rest in self.supply:
                return f"Keeps {names} high ({self.level(rest, ref)}) until something pulls {them} low"
            if self.ground(rest):
                return f"Keeps {names} low until something pulls {them} high"
        if not any(n in self.supply or self.ground(n) for p in pairs for n in p):
            return f"{len(pairs)} resistors in line, one in each of {len(pairs)} wires" if len(pairs) > 1 else None
        return None

    def _resistor(self, ref: str) -> str | None:
        ends = self.two(ref)
        if not ends:
            return self._network(ref) if self._many(ref) else None
        a, b = ends
        if re.search(r"thermistor|\bntc\b|\bptc\b", f"{self.comps[ref].get('value')} {self.comps[ref].get('part')} {self.comps[ref].get('description')}", re.I):
            reads = next((self._reads(n) for n in ends if not self.ground(n) and self._reads(n)), "")
            return f"Feels the heat: its resistance changes with it{'; ' + reads if reads else ''}"
        value = ohms(str(self.comps[ref].get("value") or ""))
        if value == 0:
            return f"A bridge: joins {self.say(a, ref)} and {self.say(b, ref)}"
        for n, other in ((a, b), (b, a)):
            if (leds := self.on(n, "led")) and set(self.on(n, but=ref)) == set(leds) and not any(self.pin(x, "DIN", "DI") for x in leds):
                self.block[ref] = self.block.get(leds[0], leds[0])
                return f"Limits the current through {_and(leds)}"
            q = next(iter(self._gates(n)), None)
            if q:
                foot = self.legs(q)[2]
                low = self.kind[q] in ("nmos", "npn")
                known = bool(foot) and (bool(self._foot(q)) if low else foot in self.supply)  # on or off can be said only where its foot stands on ground, or on the supply
                self.block[ref] = self.block.get(q, q)
                pair = next((x for x in self.on(n, "resistor", but=ref) if (t := self.across(x, n)) and t != other and (t in self.supply or self.ground(t))), None)
                if pair and (other in self.supply or self.ground(other)):
                    return f"With {pair} sets the voltage at the {self.works(q)} of {q}"
                if other == foot and not self.ground(other):
                    return f"Keeps {q} off until something switches it on"
                if self.ground(other):
                    works = self.driver(n, q)
                    if not known:
                        return f"Pulls the {self.works(q)} of {q} to ground"
                    return f"Keeps {q} off until {works[0] if works else 'something'} switches it on" if low else f"Keeps {q} on until something pulls its {self.works(q)} up"
                if self._below(other):
                    return f"Pulls the {self.works(q)} of {q} down to {self.say(other, ref)}"
                if other in self.supply:
                    return f"Keeps {q} {'on' if low else 'off'} until something pulls its {self.works(q)} low" if known else f"Pulls the {self.works(q)} of {q} up to {self.level(other, ref)}"
                if (pin := next(((x["ref"], self.fn(x) or f"pin {x['pin']}") for x in self.nets[other] if self.kind[x["ref"]] in ("chip", "controller") and x["type"] != "power_in"), None)):
                    return f"Limits the current from {pin[0]} ({pin[1]}) into the base of {q}" if self.works(q) == "base" else f"Carries the command of {pin[0]} ({pin[1]}) to the gate of {q}"
        measured = next((r for r in self.comps if value is not None and value < 1 and self.kind[r] in ("chip", "controller") and any(says(_SENSE, f) for n in ends for _, f, m in self.at[r] if m == n)), None)
        if measured:
            return f"Lets {measured} measure the current between {self._or_ground(a, ref)} and {self._or_ground(b, ref)}"
        for n, other in ((a, b), (b, a)):
            if self.ground(other) and value is not None and value <= 1 and n not in self.supply and (feet := [q for q in self.on(n, *TRANSISTORS) if self.legs(q)[2] == n]):
                self.block[ref] = feet[0]
                return f"Turns the current of {_and(feet, 3)} into a small voltage, to measure it by"
            fed = next(((x["ref"], f) for x in self.nets[n] if self.kind[x["ref"]] in ("chip", "controller") and x["type"] == "power_in" for f in [self.fn(x)] if not re.match(r"[ADPS]?GND|VSS|VEE|V-|EP", f, re.I)), None) if other in self.supply and n not in self.supply and not self.ground(n) else None
            if fed:
                self.block[ref] = fed[0]
                return f"Feeds {fed[0]}{f' ({fed[1]})' if fed[1] else ''} from {self.level(other, ref)}"
        if a in self.supply and b in self.supply:
            into = next((n for n in ends if n in self.from_ or SUPPLY.search(n) or any(self.source(p) for p in self.on(n, "plug", "battery"))), a)
            far = b if into == a else a
            store = next((c for c in self.on(far, "capacitor") if (t := self.across(c, far)) and self.ground(t)), None)
            self.block[ref] = next((x for x, _ in self.chip_pins(far)), "power")
            return f"Feeds {self.say(far, ref)} from {self.level(into, ref)}{'; it is small enough to measure the current by' if 0 < (value or 0) < 1 else ''}{f' and keeps noise out, with {store}' if store and (value or 0) >= 1 else ''}"
        for n, other in ((a, b), (b, a)):
            if self.ground(other) and value and 4500 <= value <= 6000 and (usb := next((p for p in self.on(n, "plug") if any(m == n and re.match(r"^CC[12]?$", f, re.I) for _, f, m in self.at[p])), None)):
                self.block[ref] = usb
                return f"Asks the supply at {self.call(usb)} for 5 V"
            if n in self.amps:
                self.block[ref] = self.amps[n][0]
                return f"Sets how strongly {self.amps[n][0]} amplifies"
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
                return self._divides(ref, partner, n, up)
            down = self.on(n, "resistor", but=ref)
            foot = ref if self.ground(other) else next((x for x in down if (t := self.across(x, n)) and self.ground(t)), None)
            tops = [x for x in [ref, *down] if x != foot and (t := self.across(x, n)) and not self.ground(t)]
            if foot and len(tops) == 1 and self.chip_pins(n) and not self.chip_pins(self.across(tops[0], n)) and all(self.across(tops[0], n) in self.legs(q)[1:] for q in self.on(self.across(tops[0], n), "transistor", *TRANSISTORS)) and not self.on(self.across(tops[0], n), "led"):  # two resistors from a voltage to ground, with a pin at their middle
                return self._divides(ref, tops[0] if ref == foot else foot, n, self.across(tops[0], n))
            for r in self.on(n, "plug", "button", "switch"):
                self.block.setdefault(ref, r)
            if (pin := next(iter(self.chip_pins(n)), None)) and ref not in self.block:
                self.block[ref] = pin[0]
            if not any(self.kind[x] not in ("capacitor", "probe point") for x in self.on(n, but=ref)) and (caps := self.on(n, "capacitor")):
                return f"Works with {_and(caps)} as a filter"
            if (other in self.supply or self.ground(other)) and (how := self._holds(n, ref)):
                return how if how[0] == "A" else f"{how} high ({self.say(other, ref)}){' until something pulls it low' if how[0] == 'K' else ''}" if other in self.supply else f"{how} low{' until something pulls it high' if how[0] == 'K' else ''}"
            if other in self.supply or self.ground(other):  # what for is not to be seen from here; that it does so is
                return f"Ties {self.say(n, ref, wire=len(self.chip_pins(n)) != 1)} to {self._or_ground(other, ref)}" if self.chip_pins(n) and not any(re.match(r"[ADPS]?GND|VSS|V-", f, re.I) for _, f in self.chip_pins(n)) else None
        if self.ground(a) != self.ground(b) and (b if self.ground(a) else a) in self.supply:
            return f"Empties {self.say(b if self.ground(a) else a, ref)} once the power is off"
        both = next((c for c, _ in self.chip_pins(a) if any(x == c for x, _ in self.chip_pins(b))), None)
        if both and len(self.on(a)) == 2 == len(self.on(b)):
            self.block[ref] = both
            names = [f for _, f, n in self.at[both] if n in ends]
            return f"Sets how strongly {both} amplifies (pins {_and(names)})" if all(re.match(r"R_?G", f, re.I) for f in names) else f"Belongs to {both}, between its pins {_and(names)}"
        beside = [x for x in self.on(a, but=ref) if x in self.on(b) and (self.two(x) or self.kind[x] == "bridge")]
        return f"Lies across {_and(beside)}" if beside else f"In line {self.between(a, b, ref)}"

    def _holds(self, n: str, ref: str) -> str:
        """"Keeps X" where something else on a wire can pull it the other way, "Holds X" where only the one chip that reads it is there, and nothing where neither is sure."""
        if any(f in ("+", "-") for _, f in self.chip_pins(n)):
            return ""  # what an amplifier listens to is neither high nor low
        chips, high = {r for r, _ in self.chip_pins(n)}, self.across(ref, n) in self.supply
        if (ohms(str(self.comps[ref].get("value") or "")) or 0) <= 120:
            return ""  # so small a one ends a fast line, or feeds or measures something: it is no pull. Nor is it known of one whose value cannot be read
        if self.on(n, but=ref) == self.on(n, "knob"):
            return f"Adds a fixed part to what {_and(self.on(n, 'knob'))} is turned to"
        chips |= {r for r in self._reach(n, ref) if chips and self.kind[r] in ("chip", "controller")}
        name = self.say(n, ref, wire=len(chips) != 1)
        ways = [d for d in self.on(n, "diode", "led") if (self.pin(d, "A", "+") if high else self.pin(d, "K", "C", "-")) == n]  # a diode pulls one way only
        if ways or self.on(n, "plug", "button", "switch", "bridge", "relay", "relay contact", "knob", "transistor", *TRANSISTORS) or len(chips) > 1:
            return f"Keeps {name}"
        x = next((x for x in self.nets[n] if self.kind[x["ref"]] in ("chip", "controller")), None)
        if x is None:
            return ""
        f = self.fn(x)
        if says(_SENSE, f):
            return ""
        if x["type"] == "input" or self.kind[x["ref"]] == "chip" and _STRAP.search(f):
            return f"Holds {name}"
        return f"Keeps {name}" if x["type"] == "open_collector" or _PORT.match(f) or self.kind[x["ref"]] == "controller" or any(says(way, f) for way in (_SDA, _SCL, _DATA, _CLOCK, _SELECT, _TX, _RX)) else ""

    def _below(self, n: str) -> bool:
        """Whether a supply lies below ground, as -12V does."""
        return short(n).startswith("-") or ((self.volts.get(n) or {}).get("v") or 0) < 0

    def _divides(self, ref: str, partner: str, n: str, up: str) -> str:
        """Two resistors, one above the other, with a wire at their middle."""
        pin = next(iter(self.chip_pins(n)), None)
        if pin:
            self.block[ref] = pin[0]
        if pin and re.match(r"(?:EN|ENABLE|UVLO|EN/UVLO|RUN|SHDN)\w*$", pin[1], re.I):
            return f"With {partner} sets the voltage at which {pin[0]} starts (pin {pin[1]})" if up in self.supply else f"With {partner} works the pin {pin[1]} of {pin[0]}"
        found = self.volts.get(n) or {}
        v, full = found.get("v") if found.get("kind") != "rail" else None, (self.volts.get(up) or {}).get("v")  # SENSE_1V8 is called after what it measures
        if v and full and v > 0.97 * full:
            return f"With {partner} passes nearly all of {self.level(up, ref)} on to {self.say(n, ref)}"
        return f"With {partner} brings {self.level(up, ref)} down{f' to about {v:.3g} V' if v else ''}{f' for {pin[0]} ({pin[1]})' if pin else f', to {short(n)}' if not nameless(n) else ''}" if up in self.supply else f"With {partner} passes a part of {short(up) if not nameless(up) else 'what comes from ' + (_and([x for x in self.on(up, but=ref) if x != partner], 3) or partner)} on{f' to {pin[0]} ({pin[1]})' if pin else f' to {short(n)}' if not nameless(n) else ''}"

    def _capacitor(self, ref: str) -> str | None:
        ends = self.two(ref)
        if not ends:
            return None
        names = [(r, f) for n in ends for r in self.on(n, "chip", "controller") for _, f, m in self.at[r] if m == n]
        boost = next((r for r, f in names if says(_BOOST, f)), None)
        if boost and any(r == boost and says(_SWITCH, f) for r, f in names):
            self.block[ref] = boost
            return f"Helps {boost} drive its upper switch"
        big = farads(str(self.comps[ref].get("value") or ""))
        if big is not None and big <= 1e-10 and (tunes := self._tunes(ref, ends)):
            return tunes
        if not (self.ground(ends[0]) or self.ground(ends[1])):
            if self.amps.keys() & set(ends) and any(self.amps[n][1] in ends for n in ends if n in self.amps):
                chip = next(self.amps[n][0] for n in ends if n in self.amps)
                self.block[ref] = chip
                return f"Keeps {chip} from amplifying the fastest changes"
            both = next((q for q in dict.fromkeys(q for q, _ in names) if sum(m in ends for _, _, m in self.at[q]) == 2 and {m for q2, f, m in ((q, f, m) for _, f, m in self.at[q]) if m in ends} == set(ends)), None)
            if both:
                self.block[ref] = both
                return f"Belongs to {both}, between its pins {_and([f or p for p, f, m in self.at[both] if m in ends])}"
            slowed = [q for n, t in (ends, ends[::-1]) for q in self._gates(n) if self.legs(q)[2] == t]
            if slowed:
                self.block[ref] = self.block.get(slowed[0], slowed[0])
                return f"Slows the switching of {_and(slowed)}"
            if set(ends) <= self.supply:
                return f"Takes short spikes off {self.between(ends[0], ends[1], ref)}"
            return f"Passes changes {self.between(ends[0], ends[1], ref)}, but no steady voltage"
        n = ends[1] if self.ground(ends[0]) else ends[0]
        if self.ground(n):
            return None
        if n in self.supply:
            self.block[ref] = self.from_.get(n) if self.kind.get(self.from_.get(n, ""), "") == "chip" else "power"
            return f"Takes short spikes off {self.level(n, ref)}" if big is not None and big < 2e-6 else f"Stores {self.level(n, ref)} for moments when much current is drawn"
        crystal = next(iter(self.on(n, "crystal")), None)
        if crystal:
            self.block[ref] = self.block.get(crystal, crystal)
            return f"Helps the crystal {crystal} keep its beat"
        for r in self.on(n, "plug", "button", "switch"):
            self.block.setdefault(ref, r)
        if (pin := next(iter(self.chip_pins(n)), None)):
            self.block.setdefault(ref, pin[0])
            if (set_ := self.sets(n)):
                return self._set(set_)
            if says(_REFERENCE, pin[1]):
                return f"Keeps the voltage that {pin[0]} measures against steady (pin {pin[1]})"
            if big is not None and big <= 1e-10:
                return f"Tunes the radio of {pin[0]} (pin {pin[1]})" if re.match(r"(?:ANT|RF|LNA)", pin[1], re.I) else f"Takes the fastest changes off {self.say(n, ref, wire=True)}"
            if not self.on(n, "plug", "button", "switch", "resistor"):
                at = pin[1] if pin[1].startswith("pin ") else "pin " + pin[1]
                return f"Keeps {pin[0]} steady at its {at}" if re.match(r"[AD]?V|LDO|BYP|N?CAP|C?REF|REG|DEC|DCC|NR|BP\b|[AD]?VDD", pin[1], re.I) or _PORT.match(pin[1]) or re.search(r"RESET|RST", pin[1], re.I) else f"Belongs to the {at} of {pin[0]}"
            if any(says(_OUT, f) or says(_FED, f) for _, f in self.chip_pins(n)):
                return f"Stores {self.say(n, ref)} for moments when much current is drawn" if not nameless(n) else None
        with_ = self.on(n, "resistor")
        if not pin and with_ and (set_ := next((x for q in with_ if (t := self.across(q, n)) and (x := self.sets(t))), None)):
            self.block[ref] = set_[0]
            return f"With {with_[0]} it sets {set_[2].replace('it ', set_[0] + ' ', 1)} (pin {set_[1]})"
        return f"Smooths {self.say(n, ref, wire=True)}: short spikes do not get through"

    def _coil(self, ref: str) -> str | None:
        if ref in self.stores:
            chip, way, far, out = self.stores[ref]
            self.block[ref] = chip
            return f"The store of the switching converter {chip}{': ' if far else ''}" + ("" if not far else f"lifts {self.level(far, ref)} to {self.level(out, ref)}" if way == "up" else f"it steps up and down" if way == "both" else f"smooths its fast switching into {self.level(out, ref)}")
        ends = self.two(ref)
        if not ends:
            return None
        if (tunes := self._tunes(ref, ends)):
            return tunes
        if set(ends) <= self.supply:
            self.block[ref] = "power"
            return f"Blocks fast noise {self.between(ends[0], ends[1], ref)}"
        return None

    def _probe_point(self, ref: str) -> str | None:
        on = [n for n in dict.fromkeys(n for _, _, n in self.at[ref]) if self.joined(n, ref)]
        return f"A place to measure {_and(['ground' if self.ground(n) else self.say(n, ref) for n in on])}" if on else "A place to measure that is joined to nothing"

    def _hole(self, ref: str) -> str | None:
        return "A hole for a screw"

    # -- the whole
    def net_says(self, n: str) -> str:
        if self.ground(n):
            return "Ground: the way back for all current"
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
        own = next(iter(self._gates(n)), None)
        ends = [(None, n)] + [(r, t) for r in self.on(n, "resistor") if (t := self.across(r, n)) and t not in self.supply and not self.ground(t)]
        for _, there in ends if len(pins) == 1 else []:  # what a pin of a chip is wired to work
            q = next(iter(self._gates(there)), None)
            if q and str(self.does.get(q, "")).startswith("Switches"):
                return f"Carries the command of {pins[0][0]} ({pins[0][1]}) to {q}, which {self.does[q].split(' when ')[0].replace('Switches', 'switches', 1)}"
            if (led := next(iter(self.on(there, "led")), None)) and str(self.does.get(led, "")).startswith(f"Lights up when {pins[0][0]} "):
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

    def _wires(self, ref: str) -> set[str]:
        """The wires of a part that carry something other than power."""
        return {n for _, _, n in self.at[ref] if n not in self.supply and not self.ground(n) and self.on(n, but=ref)}

    def _covers(self, ref: str) -> bool:
        """Whether what is known of a chip is about more than a corner of it: the parts its sentence names hang on a good part of its wires."""
        wires, does = self._wires(ref), str(self.does.get(ref) or "")
        if len(wires) < 9 or not does:
            return bool(does) or len(wires) < 9
        named = [r for r in self.comps if r != ref and re.search(rf"\b{re.escape(r)}\b", does)]
        near = {n for n in wires for r in self.on(n, but=ref) if r in named or self.on(n, "resistor", but=ref) and any(self.across(x, n) in self._wires(r) for x in self.on(n, "resistor", but=ref) for r in named)}
        return not named or len(near) * 4 >= len(wires)

    def _between(self, name: Any, chip: str) -> list[str]:
        """A board whose main chip keeps its secret: what it plugs into, by the words of its own file, and that the rest is not known."""
        plugs = sorted((r for r, k in self.kind.items() if k == "plug" and len(self._wires(r)) > 3), key=lambda r: -len(self._wires(r)))[:3]
        plain = lambda r: re.split(r"[,;]\s*(?:script )?generated|\s*\(kicad|, odd/even", str(self.comps[r].get("description") or self.comps[r].get("value") or ""))[0].strip()[:70]  # noqa: E731
        words = [f"{r} ({plain(r)})" if plain(r) else r for r in plugs]
        return [*([f"It stands between {_and(words)}."] if len(words) > 1 else [f"It works through {words[0]}."] if words else []),
                f"Its largest chip is {name(chip)}, on {len(self._wires(chip))} wires. What that one does the connections do not say: it is in its program or its data sheet."]

    def about(self) -> list[str]:
        """What the whole board is for, as far as its connections show it, in a few short sentences: what runs it and what that does, then where the power comes from."""
        said = []
        brains = sorted((r for r, k in self.kind.items() if k == "controller"), key=lambda r: -len(self.at[r]))
        name = lambda r: f"{r} ({v})" if (v := str(self.comps[r].get("value") or "")) and v not in (r, "~") else r  # noqa: E731
        for r in brains[:2]:
            does = str(self.does.get(r) or "")
            if ": " in does:
                said.append(f"{name(r)} runs the program: it {does.split(': ', 1)[1]}.")
        if brains and not said:
            said.append(f"{name(brains[0])} runs the program.")
        if len(self.keys) > 3:
            said.insert(0, f"A keyboard of {len(set(self.keys))} keys.")
        makers = [r for r in dict.fromkeys(self.from_.values()) if str(self.does.get(r) or "").startswith("Makes ")]
        if not said:
            chips = [r for r in sorted((r for r, k in self.kind.items() if k == "chip" and r not in makers), key=lambda r: -len(self.at[r])) if self.does.get(r) or self.what_it_is(r)]
            most = max((r for r, k in self.kind.items() if k == "chip"), key=lambda r: len(self._wires(r)), default=None)
            if most and self.does.get(most) and not self._covers(most) and not self.what_it_is(most):  # two lamps on a chip with eighty wires are not what a board is for
                said, chips = self._between(name, most), []
            for r in chips[:2]:
                does = self.does.get(r) if self._covers(r) else None
                said.append(f"{name(r)}: {does or self.what_it_is(r) or self.does[r]}.")
        way = self.way()
        starts = [s for s in way if not s["after"] and s["by"]]
        if starts:
            said.append(f"The power comes in at {_and([self.call(s['by']) for s in starts], 3)}.")
        for r in makers[:3]:
            said.append(f"{r} {str(self.does[r]).replace('Makes', 'makes', 1)}.")
        if not said:
            plugs = [self.call(r) for r, k in self.kind.items() if k == "plug"]
            if len(plugs) > 1:
                said.append(f"Joins {_and(plugs, 4)}.")
        return said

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
            made = [self.level(n, at) for n, r in self.from_.items() if r == at]
            value = str(self.comps.get(at, {}).get("value") or at)
            live = [n for _, _, n in self.at.get(at, []) if not self.ground(n) and n not in self.supply]
            does = "in" if any(q for n in dict.fromkeys(n for _, _, n in self.at.get(at, [])) if (q := self._switched(n))) else "reads" if any(self.chip_pins(n) and any(self.across(r, n) in self.supply for r in self.on(n, "resistor")) for n in dict.fromkeys(live)) and len(set(live)) <= 2 else ""
            value = "" if value == at else value
            makes = bool(made) and str(self.does.get(at, "")).startswith("Makes")
            name = "Power in" if at == "power" else "The keys" if at == "keys" else f"Makes {_and(made)}" if makes else "Controller" if kind == "controller" else f"Switches {value or at}" if kind in ("plug", "relay", "buzzer") and does == "in" else f"Reads {value or at}" if kind in ("plug", "button", "switch") and does == "reads" else f"Light {at}" if kind == "led" else f"Plug {value or at}" if kind == "plug" else "Other parts" if not at else f"{at} {value}".strip()
            named.append({"name": name, "at": at, "parts": sorted(refs, key=lambda r: (r != at, line.get(r, 99), self.kind[r] in ("resistor", "capacitor"), r)), "rank": 0 if at == "power" else 1 if makes else 2 if kind == "controller" else 3 if at == "keys" else 9 if not at else 6 if name.startswith("Plug") else 5 if name.startswith("Light") else 4})
        names = [b["name"] for b in named]
        for b in named:
            at = b.pop("at")
            if names.count(b["name"]) > 1 and at:
                b["name"] = f"{b['name']} ({at})"  # a group is chosen by its name
        named.sort(key=lambda b: (b["rank"], -len(b["parts"]) if b["rank"] == 4 else 0))
        for b in named:
            del b["rank"]
        return named


WHAT = {"nmos": "transistor, switches to ground", "pmos": "transistor, switches the plus side", "npn": "transistor", "pnp": "transistor", "tvs": "diode against voltage peaks", "zener": "Zener diode", "led": "light (LED)", "chip": "chip", "hole": "screw hole", "loose": "joined to nothing", "bridge": "place to join two wires", "rectifier": "bridge of diodes"}


def explain(model: dict[str, Any], volts: dict[str, dict[str, Any]] | None = None) -> dict[str, Any]:
    """{parts, nets, blocks, way, about}: every part with what it does and where each pin goes; every net with what it carries."""
    from . import net_voltages

    volts = net_voltages.infer(model) if volts is None else volts
    c = Circuit(model, volts)
    c.explain()
    parts = [{"ref": r, "value": comp.get("value") or "", "kind": c.kind[r], "what": WHAT.get(c.kind[r], c.kind[r]), "does": c.does.get(r), "says": (comp.get("description") or None) if comp.get("lib") == "module" or c.kind[r] in ("chip", "controller", "nmos", "pmos", "relay", "tvs", "diode") else None,
              "sheet": next((v for k, v in comp.get("fields", {}).items() if k.lower() == "datasheet" and str(v).startswith("http")), None), "number": next((v for k, v in comp.get("fields", {}).items() if k.upper() in ("MPN", "MANUFACTURER_PART_NUMBER") and v), None),
              "pins": [{"pin": p, "name": f, "net": None if n.startswith("unconnected-") else n} for p, f, n in c.at[r]]} for r, comp in c.comps.items()]
    nets = [{"net": n, "name": c.called[n], "kind": "ground" if c.ground(n) else "power" if n in c.supply else "signal", "volts": (volts.get(n) or {}).get("v"), "volts_from": net_voltages.describe(model, n, volts) or None, "says": c.net_says(n),
             "ends": [{"ref": x["ref"], "pin": x["pin"], "name": c.fn(x)} for x in nodes]} for n, nodes in c.nets.items() if len(nodes) > 1]
    nets.sort(key=lambda n: ({"power": 0, "signal": 1, "ground": 2}[n["kind"]], -len(n["ends"]) if n["kind"] == "power" else 0, n["name"]))
    return {"schema": SCHEMA, "parts": parts, "nets": nets, "blocks": c.blocks(), "way": c.way(), "about": c.about(), "torn": sorted(c.torn), "not_told": sorted(p["ref"] for p in parts if not p["does"] and p["kind"] != "loose"), "claim_boundary": BOUNDARY}


def model_of_board(path: Path) -> dict[str, Any]:
    """The same model out of a board file, for a board that came without its schematic. KiCad writes each pad's net there, and its function where it was drawn from a schematic."""
    from .board_geometry import _kids, _one, parse_sexp

    tree = parse_sexp(Path(path).read_text(encoding="utf-8", errors="replace"))
    comps, nets, wired, there = {}, {}, {}, set()
    for fp in _kids(tree, "footprint") + _kids(tree, "module"):
        said = {str(p[1]): str(p[2]) for p in _kids(fp, "property") if len(p) > 2} | {{"reference": "Reference", "value": "Value"}.get(str(t[1]), str(t[1])): str(t[2]) for t in _kids(fp, "fp_text") if len(t) > 2 and t[1] in ("reference", "value")}
        ref = said.get("Reference", "")
        if not ref or ref == "REF**":
            continue
        words = str((_one(fp, "descr") or ["", ""])[1])
        wires, had = {str(net[-1]) for pad in _kids(fp, "pad") if (net := _one(pad, "net")) and net[-1]}, wired.setdefault(ref, set())
        if ref in comps and (len(wires) > 1 or not wires <= had):  # another part of that name, and not one more hole of it on the same wire
            ref = next(name for n in range(2, len(comps) + 3) if (name := f"{ref} ({n})") not in comps)
        had |= wires
        comps[ref] = comps.get(ref) or {"value": said.get("Value", ""), "lib": str(fp[1]).split(":")[0], "part": str(fp[1]).split(":")[-1], "description": said.get("Description") or said.get("ki_description") or "", "footprint": str(fp[1]), "fields": said, "not_fitted": False, "pins": [], "words": words}
        for pad in _kids(fp, "pad"):
            net = _one(pad, "net")
            name = str(net[-1]) if net else ""
            if name:
                fn, kind = _one(pad, "pinfunction"), _one(pad, "pintype")
                node = {"ref": ref, "pin": str(pad[1]), "function": str(fn[1]) if fn else "", "type": str(kind[1]) if kind else ""}
                if (key := (name, *node.values())) not in there:  # a pin may have several pads
                    there.add(key)
                    nets.setdefault(name, []).append(node)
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
    from .kicad_sheet_files import SHEETFILE

    folder = Path(folder)
    out, seen = [], set()
    files = [p for p in sorted([*folder.rglob("*.kicad_pcb"), *folder.rglob("*.kicad_sch")], key=lambda p: (p.suffix != ".kicad_pcb", len(p.parts), str(p))) if not {".copper", "snapshots", "backups"} & set(p.parts) and not re.search(r"-backups?$|^_autosave", p.parent.name)]
    under = {(p.parent / name).resolve() for p in files if p.suffix == ".kicad_sch" for name in SHEETFILE.findall(p.read_text(encoding="utf-8", errors="replace"))}  # a sheet that lies in another one is told with it: by itself KiCad loses its unnamed wires
    for p in [p for p in files if p.resolve() not in under][:12]:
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
    called = {n["net"]: n["name"] for n in got["nets"]}
    print(" ".join(got["about"]))
    for s in got["way"]:
        print(f"{'  -> ' if s['after'] else 'Power: '}{s['by']} {called[s['net']]}{' (from ' + called[s['after']] + ')' if s['after'] else ''}")
    for b in got["blocks"]:
        print(f"\n{b['name']}")
        for r in b["parts"]:
            p = next(p for p in got["parts"] if p["ref"] == r)
            print(f"  {r:6} {p['value'][:18]:18} {p['does'] or '(the connections do not say)'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
