"""Both halves run whole: the two compiled sketches on two simulated chips, every key in its matrix, the serial wire between them
and the USB port, against the client's own rules, and then copies broken on purpose.

    PYTHONPATH=src python projects/split_keyboard_from_two/whole.py [part of a name ...]     # needs HS's simavr harness

HS presses every key with contacts that bounce, holds ten at once, and pulls the cable out while a right-hand key is down.
"""
from __future__ import annotations

import json
import re
import shutil
import sys
import tempfile
import time
from pathlib import Path
from typing import Any

from hardware_splicer import behaviour_checks as bc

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


def keys(half: str) -> list[dict[str, Any]]:
    """Every key of a half, from the layout in split_core.h: rows are strobed LOW, columns read with a pull-up, a diode at each switch."""
    text = (HERE / "firmware/split_core.h").read_text(encoding="utf-8")
    table = re.search(rf"{half.upper()}_KEYS\[ROWS\]\[COLS\] = \{{(.*?)\}};", text, re.S).group(1)
    out = []
    for row, line in zip(ROWS, re.findall(r"\{([^{}]*)\}", table)):
        for col, k in zip(COLS[half], line.split(",")):
            if k.strip() != "__":
                out.append({"controller": half, "read": col, "strobe": row, "hid": None if k.strip() == "FN" else f"key {int(k, 16)}"})
    return out


def machine() -> dict[str, Any]:
    left, right = keys("left"), keys("right")
    letter = next(k for k in right if k["hid"] == "key 28")     # Y
    board = {"catalog_id": "arduino_leonardo", "fqbn": "arduino:avr:leonardo"}
    return {"controllers": {h: {**board, "sketch": f"firmware/{h}/{h}.ino"} for h in ("left", "right")}, "bom": BOM, "function": {"behaviour": {
        "signals": {"shift_left": {"controller": "left", "key": next(k for k in left if k["hid"] == "key 225")}, "letter_right": {"controller": "right", "key": letter},
                    "key": {"keys": [letter, *(k for k in left + right if k is not letter)]}, "cable": {"cable": "in"},
                    "capital_letter": {"controller": "left", "hid": "key 225 + key 28"}, "key_sent": {"controller": "left", "hid": "key 28"}},
        "links": [{"from": "right", "tx": 1, "to": "left", "rx": 0, "cable": "cable", "basis": "the handset cord's data wire: right TX to left RX"}]}}}


BROKEN = [  # what is wrong, the file, the text, what stands in its place
    ("rows and columns swapped on the right half", "right/right.ino", "ROW[ROWS] = {2, 3, 4, 5, 6, 7}, COL[COLS] = {8, 9, 10, 14, 15, 16, A0, A1}", "ROW[ROWS] = {8, 9, 10, 14, 15, 16}, COL[COLS] = {2, 3, 4, 5, 6, 7, A0, A1}"),
    ("no pull-ups on the left half", "left/left.ino", "pinMode(COL[c], INPUT_PULLUP)", "pinMode(COL[c], INPUT)"),
    ("no debounce", "*", "SETTLE_MS = 5", "SETTLE_MS = 0"),
    ("the last state of the right half is kept when the cable is out", "*", "if (quiet >= LOST_MS) memset(rows, 0, ROWS);", ""),
    ("six keys at most", "left/left.ino", "keys.report(m.now, far_half.rows, out);",
     "keys.report(m.now, far_half.rows, out); uint8_t n = 0; for (uint8_t i = 1; i < REPORT; i++) for (uint8_t b = 0; b < 8; b++) if (out[i] >> b & 1 && ++n > 6) out[i] &= ~(1 << b);"),
    ("the left half is not scanned", "left/left.ino", "raw[r] |= 1 << c;", ";"),
    ("left scanning behind a name nothing defines", "left/left.ino", "    for (uint8_t c = 0; c < COLS; c++) if (COL[c] != 255 && !digitalRead(COL[c])) raw[r] |= 1 << c;\n",
     "#ifdef LEFT_MATRIX\n    for (uint8_t c = 0; c < COLS; c++) if (COL[c] != 255 && !digitalRead(COL[c])) raw[r] |= 1 << c;\n#endif\n"),
    ("the two halves talk at different speeds", "right/right.ino", "Serial1.begin(115200)", "Serial1.begin(57600)"),
    ("messages taken without a checksum", "*", " && (uint16_t)(buf[8] << 8 | buf[9]) == crc16(buf + 1, 7)", ""),
    ("one column read twice", "right/right.ino", "14, 15, 16, A0, A1}", "14, 15, 15, A0, A1}"),
    ("rows left driven HIGH between strobes, no diodes fitted", "right/right.ino", "    pinMode(ROW[r], INPUT);\n  }\n  m.scan", "    digitalWrite(ROW[r], HIGH);\n  }\n  m.scan"),
]


def run(broken: int | None = None, first_failure: bool = False) -> tuple[list[str], dict[str, Any]]:
    mj = machine()
    with tempfile.TemporaryDirectory() as tmp:
        fw = Path(tmp) / "firmware"
        shutil.copytree(HERE / "firmware", fw)
        if broken is not None:
            what, where, old, new = BROKEN[broken]
            hit = [f for f in (sorted(fw.glob("*/split_core.h")) if where == "*" else [fw / where]) if old in f.read_text(encoding="utf-8")]
            assert hit, (what, "the text to break is not there")
            for f in hit:
                f.write_text(f.read_text(encoding="utf-8").replace(old, new), encoding="utf-8")
            if "no diodes" in what:
                for k in mj["function"]["behaviour"]["signals"]["key"]["keys"]:
                    k["diode"] = False
        return bc.check(bc.make_spec(SIGNALS, RULES), Path(tmp), mj, BOM, first_failure=first_failure)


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
    if len(record) == len(BROKEN) + 1:
        out = Path(tempfile.gettempdir(), "split_keyboard_whole.json")
        out.write_text(json.dumps(record, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
        print(f"record in {out}")
    return 1 if wrong else 0


if __name__ == "__main__":
    raise SystemExit(main())
