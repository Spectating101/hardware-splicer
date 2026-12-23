"""Where to cut two full-size (ANSI 104) keyboards so that together they make one split keyboard.

Two donors make a straight cut possible: a key the saw destroys on one half is kept on the other. Units are keys (19.05 mm).
The key positions are the standard ANSI 104 layout. The donor's own margins and its matrix must be measured on the real board.
"""
from __future__ import annotations

import json
from pathlib import Path

U = 19.05
SWITCH = 15.6          # mm, the switch's own body (its hole in the plate is 14.0): the saw has to miss the body
KERF, SPARE = 1.2, 0.8  # mm: a hacksaw's cut, and what must be left beside a switch
LEFT_CUT, RIGHT_CUT, RIGHT_END = 7.45, 6.30, 15.12  # in keys from the main block's left edge
BODY = {"w": 440.0, "d": 140.0, "h": 45.0, "source": "Newegg listing for the CK350: 17.32 x 5.51 x 1.77 in; measure the real one"}

# (y of the row, [(name, x, width), ...])
def _row(y, start, *keys):
    out, x = [], start
    for k in keys:
        name, w = (k, 1.0) if isinstance(k, str) else k
        if name:
            out.append((name, x, y, w))
        x += w
    return out

KEYS = [
    *_row(0, 0, "Esc", (None, 1), "F1", "F2", "F3", "F4", (None, .5), "F5", "F6", "F7", "F8", (None, .5), "F9", "F10", "F11", "F12"),
    *_row(1.25, 0, "`", *"1234567890-=", ("Backspace", 2)),
    *_row(2.25, 0, ("Tab", 1.5), *"QWERTYUIOP[]", ("\\", 1.5)),
    *_row(3.25, 0, ("Caps", 1.75), *"ASDFGHJKL;'", ("Enter", 2.25)),
    *_row(4.25, 0, ("LShift", 2.25), *"ZXCVBNM,./", ("RShift", 2.75)),
    *_row(5.25, 0, ("LCtrl", 1.25), ("LWin", 1.25), ("LAlt", 1.25), ("Space", 6.25), ("RAlt", 1.25), ("RWin", 1.25), ("Menu", 1.25), ("RCtrl", 1.25)),
]


def keep(side: str) -> list[tuple[str, float, float, float]]:
    """The keys whose switch clears the cut by the saw's width and a margin."""
    half, clear = SWITCH / 2 / U, (KERF / 2 + SPARE) / U
    out = []
    for name, x, y, w in KEYS:
        c = x + w / 2
        ok = c + half + clear <= LEFT_CUT if side == "left" else c - half - clear >= RIGHT_CUT and c + half + clear <= RIGHT_END
        if ok:
            out.append((name, x, y, w))
    return out


def report() -> dict:
    left, right = keep("left"), keep("right")
    names = [k[0] for k in left] + [k[0] for k in right]
    rows = lambda ks: [[k[0] for k in ks if k[2] == y] for y in sorted({k[2] for k in KEYS})]
    twice = sorted({n for n in names if names.count(n) > 1})
    lost = [k[0] for k in KEYS if k[0] not in names]
    half = SWITCH / 2 / U
    near = {"left": min(LEFT_CUT - (x + w / 2) - half for _, x, _, w in left) * U,
            "right": min(min((x + w / 2) - half - RIGHT_CUT for _, x, _, w in right), min(RIGHT_END - (x + w / 2) - half for _, x, _, w in right)) * U}
    return {"left": rows(left), "right": rows(right), "count": [len(left), len(right)], "twice": twice, "lost": lost,
            "nearest_switch_to_cut_mm": {k: round(v, 2) for k, v in near.items()},
            "cut_from_switch_centre_mm": {"left: to the right of the switch of " + (k := max(left, key=lambda q: q[1] + q[3] / 2))[0]: round((LEFT_CUT - k[1] - k[3] / 2) * U, 1),
                                          "right: left of the switch of " + (k := min(right, key=lambda q: q[1] + q[3] / 2))[0]: round((k[1] + k[3] / 2 - RIGHT_CUT) * U, 1)},
            "width_mm": {"left": round((BODY["w"] - 22.5 * U) / 2 + LEFT_CUT * U, 1), "right": round((RIGHT_END - RIGHT_CUT) * U, 1)},
            "matrix": {s: [6, max(len(r) for r in rows(k))] for s, k in (("left", left), ("right", right))}}


if __name__ == "__main__":
    r = report()
    print(json.dumps(r, indent=1, ensure_ascii=False))
    one = [k for k in KEYS if any(abs(k[1] + k[3] / 2 - c) < SWITCH / 2 / U + (KERF / 2 + SPARE) / U for c in (LEFT_CUT,))]
    best = min((len([k for k in KEYS if k[1] < 15 and abs(k[1] + k[3] / 2 - c / 100) < SWITCH / 2 / U + (KERF / 2 + SPARE) / U]), c / 100) for c in range(500, 900))
    print("switches a single straight cut would destroy, at its best place, with ONE donor:", best)
