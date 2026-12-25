"""Which things of a design lie at different voltages and come nearer to each other than 3 mm, by the sizes of the products that will be bought.

Two heatsinks, one at the 12 V line and one at the phone's 4.2 V, were drawn 11 mm wide and 2 mm apart. The product is 15 mm wide, so they overlap; HS's fit
check looked at the drawing and said "clear" (25 Dec 2026). A reader found it. Here HS does the sum itself: from the design's written connections it works out
what voltages meet at each part, from the shop pages how large each part is, from the model where it stands.

What it cannot tell it says: a part drawn without a page's size is taken as drawn, and which pin of a part is the bare one is not known, so a pair is named to be
looked at. Nothing here reads prose: voltages come from ``feeds`` and ``draws``, connections from ``connections``, sizes from ``part_sizes``.
"""
from __future__ import annotations

import re
from itertools import combinations
from typing import Any

APART_MM = 3.0
SAME_V = 0.6  # one line with a fuse or a wire in it is still one line
_OUT = re.compile(r"\bV?OUT\b(?! ?-)", re.I)
_IN = re.compile(r"\bV?IN\b(?! ?-)", re.I)


def _key(text: str) -> str:
    return " ".join(str(text or "").split()).lower()


def _plus_minus(name: str) -> bool:
    """Whether a pin's name says that it is the minus side: "IN-", "GND", "minus"."""
    return bool(re.search(r"-\s*$|\b(?:gnd|ground|minus)\b", name, re.I))


class Nets:
    """The written connections as nets with what voltage each carries, as far as the design's own figures say."""

    def __init__(self, bom: list[dict[str, Any]], connections: list[dict[str, Any]]):
        self.lines = {str(b["part_number"]): b for b in bom if b.get("part_number")}
        self.up: dict[str, str] = {}
        self.at: dict[tuple[str, str], set[str]] = {}  # (line, which of several) -> its ends
        for c in connections:
            if not isinstance(c, dict) or not c.get("from") or not c.get("to"):
                continue
            a, b = self._end(c["from"]), self._end(c["to"])
            if not (c.get("through") or c.get("via")):
                self.up[self.root(a)] = self.root(b)
        self.volts = self._volts()

    def root(self, x: str) -> str:
        while self.up[x] != x:
            x = self.up[x]
        return x

    def _end(self, said: Any) -> str:
        k = _key(said)
        if k not in self.up:
            self.up[k] = k
            hit = max((n for n in self.lines if re.search(rf"(?<![\w-]){re.escape(n.lower())}(?![\w-])", k)), key=len, default=None)
            if hit:
                self.at.setdefault((hit, k.split(hit.lower())[0].strip()), set()).add(k)
        return k

    def _volts(self) -> dict[str, float]:
        rails = {str(f.get("rail")): float(f["v"]) for b in self.lines.values() if isinstance(f := b.get("feeds"), dict) and isinstance(f.get("v"), (int, float))}
        out: dict[str, float] = {}
        for (number, _), ends in self.at.items():
            line = self.lines[number]
            feeds, draws = line.get("feeds") if isinstance(line.get("feeds"), dict) else {}, line.get("draws") if isinstance(line.get("draws"), dict) else {}
            for e in ends:
                pin = e.split(number.lower(), 1)[1]
                if _plus_minus(pin):
                    out[self.root(e)] = 0.0
                elif feeds.get("v") is not None and (_OUT.search(pin) or not draws.get("rail")):
                    out.setdefault(self.root(e), float(feeds["v"]))
                elif feeds.get("v") is not None and _IN.search(pin) and str(draws.get("rail")) in rails:
                    out.setdefault(self.root(e), rails[str(draws["rail"])])
        for _ in range(len(self.at)):  # a part with two ends in a line (a fuse, a switch) carries the voltage on
            for ends in self.at.values():
                roots = {self.root(e) for e in ends}
                if len(ends) == 2 and len(roots) == 2:
                    known = [r for r in roots if r in out]
                    if len(known) == 1 and out[known[0]] > 0:
                        out[next(r for r in roots if r not in out)] = out[known[0]]
        return out

    def of(self, number: str, called: str = "") -> list[set[float]]:
        """The voltages at each of a line's things: [{12.0, 0.0}, {4.21, 0.0}] for two of one kind that are wired differently, and one where the thing's name
        says which it is ("input fuse holder" for "input FH-1")."""
        rows = [(which, v) for (n, which), ends in sorted(self.at.items()) if n == number and (v := {round(self.volts[r], 2) for e in ends if (r := self.root(e)) in self.volts})]
        name = _key(called.replace("_", " "))
        mine = [v for which, v in rows if which and name.startswith(which)]
        if not mine and any(which == "" for which, _ in rows) and len(rows) > 1:
            mine = [v for which, v in rows if which == ""]
        return mine or [v for _, v in rows]


def _grown(box: list[float], size: list[float] | None) -> list[float]:
    """The body's box at its product's size: the largest side of the product along the largest side drawn, about the same middle. Never smaller than drawn."""
    if not size:
        return box
    sides = [box[i + 3] - box[i] for i in range(3)]
    out = list(box)
    for i, s in zip(sorted(range(3), key=lambda i: -sides[i]), sorted(size, reverse=True)):
        more = max(0.0, s - sides[i]) / 2
        out[i], out[i + 3] = box[i] - more, box[i + 3] + more
    return out


def apart(a: list[float], b: list[float]) -> float:
    """The gap between two boxes; below zero by how far they stand in each other."""
    gaps = [max(a[i], b[i]) - min(a[i + 3], b[i + 3]) for i in range(3)]
    return max(gaps) if max(gaps) <= 0 else sum(g * g for g in gaps if g > 0) ** 0.5


def _things(bodies: dict[str, list[float]], sidecar: dict[str, Any]) -> list[dict[str, Any]]:
    """Each drawn thing with its line of the parts list, from the names in the model: "heatsinks", "heatsinks-2". Several of one name that do not touch are several things."""
    parts = {str(p.get("label") or p.get("name")): p for p in sidecar.get("parts") or [] if isinstance(p, dict)}
    by: dict[str, tuple[dict[str, Any], dict[str, list[float]]]] = {}
    for name, box in bodies.items():
        leaf = [q for q in re.sub(r"[#~]\d+$", "", name).split("/") if q]
        hit = next(((q, p) for q in reversed(leaf) if (p := parts.get(q) or parts.get(re.sub(r"-\d+$", "", q)))), None)
        if hit and hit[1].get("bom") and hit[1].get("part") not in ("cable", "tube"):
            by.setdefault(hit[0], (hit[1], {}))[1][name] = list(box)
    out = []
    for label, (part, solids) in by.items():
        heaps: list[list[str]] = []
        for name in solids:
            near = [h for h in heaps if any(apart(solids[name], solids[o]) <= 0.05 for o in h)]
            heaps = [h for h in heaps if h not in near] + [[name, *(o for h in near for o in h)]]
        for heap in heaps if len(heaps) > 1 and int(part.get("count") or 1) > 1 and label in parts else [[*solids]]:
            boxes = [solids[n] for n in heap]
            out.append({"label": label, "name": str(part.get("name") or label).replace("_", " "), "line": str(part["bom"]), "bodies": set(heap),
                        "box": [min(q[i] for q in boxes) for i in range(3)] + [max(q[i] for q in boxes) for i in range(3, 6)]})
    return out


def look(bom: Any, connections: Any, sidecar: dict[str, Any], bodies: dict[str, list[float]], sizes: dict[str, list[float]], pairs: list[dict[str, Any]] | None = None) -> dict[str, Any]:
    """``sizes``: {part number: [mm, mm, mm]} from the products' pages. ``pairs``: the measured gaps of ``step_fit``.
    {"touch": [...], "near": [...], "asked": n}: each a sentence; ``asked`` is how many pairs at two voltages were looked at."""
    nets = Nets([b for b in bom if isinstance(b, dict)] if isinstance(bom, list) else [], connections if isinstance(connections, list) else [])
    things = _things(bodies, sidecar)
    at = {n: i for i, t in enumerate(things) for n in t["bodies"]}
    measured: dict[frozenset[int], float] = {}
    for p in pairs or []:
        a, b = at.get(str(p.get("a"))), at.get(str(p.get("b")))
        gap = 0.0 if p.get("kind") in ("overlap", "touching") else p.get("gap_mm")
        if a is not None and b is not None and a != b and isinstance(gap, (int, float)):
            measured[frozenset((a, b))] = min(gap, measured.get(frozenset((a, b)), gap))
    for i, t in enumerate(things):
        t["n"] = i

    def drawn_apart(a: dict[str, Any], b: dict[str, Any]) -> float:
        """As measured on the solids; what was measured and is in no pair is farther apart than was asked for."""
        return measured.get(frozenset((a["n"], b["n"])), max(apart(a["box"], b["box"]), 0.0 if pairs is None else APART_MM))
    wired = {t["n"]: v for t in things if (v := nets.of(t["line"], t["name"]))}
    # a bare thing that touches one wired part and no other is at that part's voltage: a heatsink on a transistor
    for t in things:
        if t["n"] not in wired and not any(n == t["line"] for n, _ in nets.at):
            holds = [o for o in things if o is not t and o["line"] != t["line"] and drawn_apart(t, o) <= 0.05]
            if len(holds) == 1 and holds[0]["n"] in wired:
                t["on"] = holds[0]
    out: dict[str, Any] = {"touch": [], "near": [], "asked": 0}
    for a, b in combinations(things, 2):
        va, vb = (_volts_of(t, wired) for t in (a, b))
        if not va or not vb or a.get("on") is b or b.get("on") is a or not (said := _differ(a, b, va, vb)):
            continue
        out["asked"] += 1
        big = [_grown(t["box"], sizes.get(t["line"])) for t in (a, b)]
        real = apart(*big)
        drawn = drawn_apart(a, b)
        by_page = [t for t, g in zip((a, b), big) if g != t["box"]]
        gap = min(real, drawn) if by_page else drawn
        if gap >= APART_MM or gap >= drawn and drawn <= 0.05:  # what is screwed onto each other on purpose is no gap that is too small
            continue
        why = f", at the size {'their pages give' if len(by_page) == 2 else 'the page of one gives'}" if by_page else ", as drawn; the size of neither is from a page"
        pair = f"{a['name']} and {b['name']}" if a["name"] != b["name"] else f"the two {a['name']}"
        if gap <= 0:
            out["touch"].append(f"{pair[:1].upper()}{pair[1:]} would touch or stand in each other by {-gap:.1f} mm{why}, and they are joined to {said}")
        else:
            out["near"].append(f"{pair[:1].upper()}{pair[1:]} come within {gap:.1f} mm of each other{why}, and they are joined to {said}")
    return {**out, "touch": list(dict.fromkeys(out["touch"])), "near": list(dict.fromkeys(out["near"]))}


def _volts_of(t: dict[str, Any], wired: dict[int, list[set[float]]]) -> list[set[float]]:
    return wired.get(t["on"]["n"] if t.get("on") else t["n"], [])


def _live(v: set[float]) -> float:
    return max(v)


def _differ(a: dict[str, Any], b: dict[str, Any], va: list[set[float]], vb: list[set[float]]) -> str:
    """The two voltages in words where the things can lie at two; "" where both are on one line. Of two alike that are wired differently each has its own."""
    la, lb = a["on"]["line"] if a.get("on") else a["line"], b["on"]["line"] if b.get("on") else b["line"]
    if la == lb:
        lives = sorted({_live(v) for v in va}, reverse=True)
        return f"{lives[0]:g} V and {lives[1]:g} V" if len(lives) > 1 and lives[0] - lives[1] > SAME_V else ""
    ways = [(x, y) for x in {_live(v) for v in va} for y in {_live(v) for v in vb} if abs(x - y) > SAME_V]  # which of two alike it is may not be known
    return f"{ways[0][0]:g} V and {ways[0][1]:g} V" if ways else ""
