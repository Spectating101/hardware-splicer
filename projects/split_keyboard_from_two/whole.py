"""Both halves run whole: the two compiled sketches on two simulated chips, every key in its matrix, the serial wire between them
and the USB port, against the client's own rules, and then copies broken on purpose. After that, donor keyboards whose tracks are in no
known order: the finder sketch runs on its own simulated chip while each key is pressed, and the table it prints goes into the keyboard.

    PYTHONPATH=src python projects/split_keyboard_from_two/whole.py [part of a name ...]     # needs HS's simavr harness

HS presses every key with contacts that bounce, holds ten at once, and pulls the cable out while a right-hand key is down.
"""
from __future__ import annotations

import json
import random
import re
import shutil
import sys
import tempfile
import time
from pathlib import Path
from typing import Any

from hardware_splicer import behaviour_checks as bc, firmware_compile, firmware_sim

HERE = Path(__file__).resolve().parent
ROWS = (2, 3, 4, 5, 6, 7)
COLS = {"left": (8, 9, 10, 14, 15, 16, "A0"), "right": (8, 9, 10, 14, 15, 16, "A0", "A1")}
BOM = [{"part_number": "PRO-MICRO-5V"}]


def _on(*names: str) -> dict[str, Any]:
    return {"all": [{"signal": n.lstrip("!"), "op": "off" if n[0] == "!" else "on"} for n in names]}


SIGNALS = {"shift_left": {"kind": "event", "momentary": True, "what": "Shift on the left half"}, "letter_right": {"kind": "event", "momentary": True, "what": "a letter on the right half"},
           "key": {"kind": "event", "momentary": True, "what": "a key"}, "cable": {"kind": "event", "what": "the cable between the halves is in"},
           "capital_letter": {"kind": "report"}, "key_sent": {"kind": "report"}}
RULES = [
    {"type": "when", "quote": "Holding Shift on the left half while I press a letter on the right half must give a capital letter.", "when": _on("shift_left", "letter_right"), "then": _on("capital_letter")},
    {"type": "count", "quote": "One press must give one letter, never two.", "event": "key", "n": 1, "then": _on("key_sent")},
    {"type": "when", "quote": "When I let go of a key it must stop within 50 ms.", "when": _on("!key"), "then": _on("!key_sent"), "within_s": 0.05},
    {"type": "together", "quote": "Several keys held at the same time must all register, with no extra keys appearing.", "event": "key"},
    {"type": "fault", "quote": "If the cable between the halves comes out, no key may stay stuck down.", "fault": {"kind": "sensor_lost", "signal": "cable"}, "then": _on("!key_sent")}]


def keys(half: str, wired: list[tuple] | None = None) -> list[dict[str, Any]]:
    """Every key of a half, from the layout in split_core.h, wired by hand in rows and columns as BUILD.md says, or as ``wired``: (pulled low, read) of each."""
    text = (HERE / "firmware/split_core.h").read_text(encoding="utf-8")
    table = re.search(rf"{half.upper()}_KEYS\[ROWS\]\[COLS\] = \{{(.*?)\}};", text, re.S).group(1)
    out = []
    for row, line in zip(ROWS, re.findall(r"\{([^{}]*)\}", table)):
        for col, k in zip(COLS[half], line.split(",")):
            if k.strip() != "__":
                out.append({"controller": half, "read": col, "strobe": row, "hid": None if k.strip() == "FN" else f"key {int(k, 16)}"})
    return out if wired is None else [{**k, "strobe": low, "read": read} for k, (low, read) in zip(out, wired, strict=True)]


def machine(donors: dict[str, list[tuple]] | None = None) -> dict[str, Any]:
    left, right = (keys(h, (donors or {}).get(h)) for h in ("left", "right"))
    letter = next(k for k in right if k["hid"] == "key 28")     # Y
    board = {"catalog_id": "arduino_leonardo", "fqbn": "arduino:avr:leonardo"}
    return {"controllers": {h: {**board, "sketch": f"firmware/{h}/{h}.ino"} for h in ("left", "right")}, "bom": BOM, "function": {"behaviour": {
        "signals": {"shift_left": {"controller": "left", "key": next(k for k in left if k["hid"] == "key 225")}, "letter_right": {"controller": "right", "key": letter},
                    "key": {"keys": [letter, *(k for k in left + right if k is not letter)]}, "cable": {"cable": "in"},
                    "capital_letter": {"controller": "left", "hid": "key 225 + key 28"}, "key_sent": {"controller": "left", "hid": "key 28"}},
        "links": [{"from": "right", "tx": 1, "to": "left", "rx": 0, "cable": "cable", "basis": "the handset cord's data wire: right TX to left RX"}]}}}


BROKEN = [  # what is wrong, the file, the text, what stands in its place
    ("rows and columns swapped on the right half", "right/wires.h", re.compile(r"\{(\w+), (\w+)\}"), r"{\2, \1}"),
    ("no pull-ups on the left half", "left/split_pins.h", "rest(uint8_t pin) { pinMode(pin, INPUT_PULLUP); }", "rest(uint8_t pin) { pinMode(pin, INPUT); }"),
    ("no debounce", "*", "SETTLE_MS = 5", "SETTLE_MS = 0"),
    ("the last state of the right half is kept when the cable is out", "*", "if (quiet >= LOST_MS) memset(rows, 0, ROWS);", ""),
    ("six keys at most", "left/left.ino", "keys.report(m.now, far_half.rows, out);",
     "keys.report(m.now, far_half.rows, out); uint8_t n = 0; for (uint8_t i = 1; i < REPORT; i++) for (uint8_t b = 0; b < 8; b++) if (out[i] >> b & 1 && ++n > 6) out[i] &= ~(1 << b);"),
    ("the left half is not scanned", "left/split_pins.h", "raw[i / COLS] |= 1 << i % COLS;", ";"),
    ("left scanning behind a name nothing defines", "left/left.ino", " read_keys(WIRES, raw);\n", " memset(raw, 0, ROWS);\n#ifdef LEFT_MATRIX\n  read_keys(WIRES, raw);\n#endif\n"),
    ("the two halves talk at different speeds", "right/right.ino", "Serial1.begin(115200)", "Serial1.begin(57600)"),
    ("messages taken without a checksum", "*", " && (uint16_t)(buf[8] << 8 | buf[9]) == crc16(buf + 1, 7)", ""),
    ("rows left driven HIGH between strobes, no diodes fitted", "right/split_pins.h", "{ rest(pin); delayMicroseconds(20); }", "{ digitalWrite(pin, HIGH); delayMicroseconds(20); }"),
    ("wrong table: two keys exchanged", "left/wires.h", "{4, 8}, {4, 9}", "{4, 9}, {4, 8}"),
    ("wrong table: one column read twice", "right/wires.h", ", 16}", ", 15}"),
    ("wrong table: a key on the cord's pin", "right/wires.h", "{2, 8}", "{2, 1}"),
    ("wrong table: the left half's in the right half", "right/wires.h", "HALF = 'R'", "HALF = 'L'"),
]


def run(broken: int | None = None, first_failure: bool = False, donors: dict[str, list[tuple]] | None = None, tables: dict[str, str] | None = None) -> tuple[list[str], dict[str, Any]]:
    """HS's checks on the two sketches; ``donors`` is how the keys are really wired, ``tables`` the wires.h of each half."""
    mj = machine(donors)
    with tempfile.TemporaryDirectory() as tmp:
        fw = Path(tmp) / "firmware"
        shutil.copytree(HERE / "firmware", fw, ignore=shutil.ignore_patterns("finder"))
        for half, text in (tables or {}).items():
            (fw / half / "wires.h").write_text(text, encoding="utf-8")
        if broken is not None:
            what, where, old, new = BROKEN[broken]
            hits = 0
            for f in sorted(fw.glob("*/split_core.h")) if where == "*" else [fw / where]:
                was = f.read_text(encoding="utf-8")
                now = old.sub(new, was) if isinstance(old, re.Pattern) else was.replace(old, new)
                hits += now != was
                f.write_text(now, encoding="utf-8")
            assert hits, (what, "the text to break is not there")
            if "no diodes" in what:
                for k in mj["function"]["behaviour"]["signals"]["key"]["keys"]:
                    k["diode"] = False
        fails, rep = bc.check(bc.make_spec(SIGNALS, RULES), Path(tmp), mj, BOM, first_failure=first_failure)
        for half in ("left", "right"):   # HS keeps only the compiler's last line; the reason is in the first
            if any(f"controllers.{half}.sketch: does not compile" in f for f in fails):
                fails.append(f"{half}: {firmware_compile.compile_sketch(fw / half, 'arduino:avr:leonardo')['errors'][0]}")
        return fails, rep


# ------------------------------------------------------------------ a keyboard nobody has a drawing of

PINS = (0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 14, 15, 16, "A0", "A1", "A2", "A3")


def donor(half: str, seed: int, rows: int, cols: int, stripe: str, without: tuple = ()) -> list[tuple]:
    """How the kept keys of a made-up factory board are wired: each on a crossing of its own, the tracks on pins in no order.
    ``stripe`` is the side the diodes' stripes are on, "rows" or "columns". One (pulled low, read) for each key of ``keys(half)``."""
    rng = random.Random(seed)
    pins = [p for p in PINS if p != {"left": 0, "right": 1}[half] and p not in without]
    rng.shuffle(pins)
    r, c = pins[:rows], pins[rows:rows + cols]
    return [(a, b) if stripe == "rows" else (b, a) for a, b in rng.sample([(a, b) for a in r for b in c], len(keys(half)))]


class Fingers:
    """Presses keys at set times, with contacts that chatter for 4 ms going down and coming up."""

    def __init__(self, downs: list[tuple[float, int]], n: int, dead: Any = lambda t, i: False):
        self.downs, self.n, self.dead, self.rng = downs, n, dead, random.Random(3)

    def step(self, t: float, _: Any) -> dict[str, Any]:
        out = dict.fromkeys((f"k{i}" for i in range(self.n)), 0)
        for at, i in self.downs:
            if at <= t < at + 0.084 and not self.dead(t, i):
                out[f"k{i}"] = int(at + 0.004 <= t < at + 0.08) or self.rng.randint(0, 1)
        return {"digital": out}


def find(half: str, wired: list[tuple], downs: list[tuple[float, int]] | None = None, typed: list[tuple[float, str]] = (), bare: tuple = (), dead: Any = lambda t, i: False,
         power_cuts: tuple = ()) -> str:
    """What the finder prints while someone presses the keys as it asks for them. The simulator cannot type into a chip's USB port, so where
    something is ``typed`` the copy that runs listens on the chip's other serial port, and pins 0 and 1 must be free; everything else is as shipped."""
    fqbn, start = "arduino:avr:leonardo", 2.0 if typed else 1.5
    downs = [(start + 0.17 * i, i) for i in range(len(wired))] if downs is None else downs
    port = lambda pin: firmware_sim.arduino_port(fqbn, pin)
    with tempfile.TemporaryDirectory() as tmp:
        sketch = Path(shutil.copytree(HERE / "firmware/finder", Path(tmp) / "finder")) / "finder.ino"
        if typed:
            text = sketch.read_text(encoding="utf-8")
            for old, new in (("Serial.available()", "Serial1.available()"), ("Serial.read()", "Serial1.read()"), ("Serial.begin(115200);", "Serial.begin(115200); Serial1.begin(115200);")):
                assert old in text
                text = text.replace(old, new)
            sketch.write_text(text, encoding="utf-8")
        end = max([t for t, _ in downs] + [t for t, _ in typed]) + 1.5
        got = firmware_sim.simulate({"sketch": str(sketch.parent), "fqbn": fqbn, "seconds": end, "pins": {}, "usb": True, "keep_run": True, "script": [list(t) for t in typed], "power_cuts": list(power_cuts),
                                     "wiring": {"keys": [[port(read), port(low), "-" if i in bare else ">"] for i, (low, read) in enumerate(wired)]},
                                     "plant": {"dt_s": 0.002, "model": Fingers(downs, len(wired), dead), "digital": {f"k{i}": f"Y{i}" for i in range(len(wired))}}})
    assert got.get("run"), got.get("problems")
    return "\n".join(line for _, line in got["run"]["uart_lines"]).replace("\r", "")


def table(said: str) -> str:
    """The last table the finder printed: what a person copies into wires.h."""
    return said[said.rindex("// From the finder"):said.rindex("};") + 2] + "\n"


def pairs(wires_h: str) -> list[tuple]:
    return [tuple(int(p) if p.isdigit() else p for p in m) for m in re.findall(r"\{(\w+), (\w+)\}", wires_h.partition("WIRES[ROWS][COLS] = {")[2])]


DONORS = {  # the left half's finder runs exactly as shipped, on 17 tracks; for the right half "right" has to be typed, so pins 0 and 1 stay free
    "scrambled keyboard 1, stripes on the left half's rows and the right half's columns": {"left": donor("left", 1, 8, 9, "rows"), "right": donor("right", 2, 6, 10, "columns", (0,))},
    "scrambled keyboard 2, the other way round": {"left": donor("left", 3, 5, 12, "columns"), "right": donor("right", 4, 9, 7, "rows", (0,))},
}


def found_tables(donors: dict[str, list[tuple]]) -> dict[str, str]:
    return {"left": table(find("left", donors["left"])), "right": table(find("right", donors["right"], typed=[(1.5, "right")]))}


def after_the_cut() -> tuple[str, list[str]]:
    """The finder before the cut (one diode is missing), unplugged, and again after it: a track is broken, so some of its keys are cut off."""
    names = re.search(r"LEFT_NAMES\[ROWS\] = \{(.*?)\};", (HERE / "firmware/split_core.h").read_text(encoding="utf-8")).group(1).replace('", "', " ").strip('"').split()
    wired = donor("left", 5, 6, 8, "rows", (1,))
    on = [i for i, (low, _) in enumerate(wired) if low == wired[names.index("T")][0]]
    lost, n = on[1:], len(wired)
    first = [(2.0 + 0.17 * i, i) for i in range(n)]
    t, typed, second, off = first[-1][0] + 1.0, [], [], first[-1][0] + 0.8
    typed.append((t + 1.2, "cut"))
    t += 1.5
    for i in range(n):
        second.append((t, i))
        if i in lost:
            typed.append((t + 0.12, "skip"))
        t += 0.17
    said = find("left", wired, first + second, typed, bare=(names.index("Q"),), dead=lambda at, i: at > off and i in lost, power_cuts=(off,))
    return said, [names[i] for i in lost]


def main() -> int:
    want = [w.lower() for w in sys.argv[1:]]
    record: dict[str, Any] = {}
    wrong = 0
    if not want or "right" in want:
        t0 = time.time()
        fails, rep = run()
        idle = [r for r in rep.get("rules", []) if r["result"] != "passed"]
        wrong += bool(fails or idle)
        record["as designed"] = {"passes": not fails, "failures": fails, "rules": {r["says"]: r["result"] for r in rep.get("rules", [])}, "not_checked": rep["not_checked"]}
        print(f"{'ok  ' if not fails and not idle else 'BAD '} as designed, {rep.get('runs')} runs, {time.time() - t0:.0f} s", *fails, *(f"{r['result']}: {r['says']} {r.get('why', '')}" for r in rep.get("rules", [])), sep="\n     ", flush=True)
    for i, (what, *_) in enumerate(BROKEN):
        if want and not any(w in what.lower() for w in want):
            continue
        t0 = time.time()
        fails, _ = run(i)
        wrong += not fails
        record[what] = {"caught": bool(fails), "failures": fails}
        print(f"{'ok  ' if fails else 'MISS'} {what}, {time.time() - t0:.0f} s", *(f[:300] for f in fails[:4]), sep="\n     ", flush=True)
    for what, donors in DONORS.items():
        if want and not any(w in what.lower() for w in want):
            continue
        t0, tables = time.time(), found_tables(donors)
        right = all(pairs(tables[h]) == donors[h] for h in donors)
        fails, rep = run(donors=donors, tables=tables)
        rules = {r["says"]: r["result"] for r in rep.get("rules", [])}
        good = right and not fails and set(rules.values()) == {"passed"}
        wrong += not good
        record[what] = {"passes": good, "the finder's tables are the wiring": right, "failures": fails, "rules": rules, "tables": tables}
        print(f"{'ok  ' if good else 'BAD '} {what}: the finder's tables {'are' if right else 'ARE NOT'} the wiring; rules {', '.join(rules.values())}, {time.time() - t0:.0f} s", *fails, sep="\n     ", flush=True)
        fails, _ = run(donors=donors)
        wrong += not fails
        record[what + ", with the hand-wired tables left in"] = {"caught": bool(fails), "failures": fails}
        print(f"{'ok  ' if fails else 'MISS'} {what}, with the hand-wired tables left in", *(f[:300] for f in fails[:2]), sep="\n     ", flush=True)
    if not want or any(w in "after the cut" for w in want):
        said, lost = after_the_cut()
        last = said[said.rindex("----------"):]
        good = re.findall(r"(\S+): lost in the cut", last) == lost and "Q: no diode" in last and "NOT READY" in last
        wrong += not good
        record["the finder after the cut: a broken track and a missing diode"] = {"passes": good, "cut off": lost, "said": last.partition("Copy everything")[0].splitlines()}
        print(f"{'ok  ' if good else 'BAD '} the finder after the cut, keys cut off: {' '.join(lost)}", *last.partition("Copy everything")[0].splitlines(), sep="\n     ", flush=True)
    if not want:
        out = HERE / "proof.json"
        out.write_text(json.dumps(record, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
        print(f"record in {out}")
    return 1 if wrong else 0


if __name__ == "__main__":
    raise SystemExit(main())
