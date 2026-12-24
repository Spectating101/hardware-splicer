"""Put the parts of a 3D model where they fit: on the floor of their box, through its lid, clear of each other.

``hs_machine_model`` says to a tenth of a millimetre how far a part must move, and a designer that answers in whole files then spent turn
after turn on moving one part and finding that it now met another (24 December 2026: five turns of a medicine alarm, all else passing).
This does the moving. It works on the written list, never on shapes: a bought part that stands in a box is set on its floor, a button or
lamp near the lid is set flush in it and the hole is cut, parts that share a place are pushed apart, and what is left is nudged by the
least that clears it. The model is built and measured again after each round, and only a round that leaves fewer faults is kept. Parts the
designer drew, anything turned or held by ``on``, and anything that would have to move further than ``FAR`` are left alone.
"""
from __future__ import annotations

import hashlib
import json
import math
import re
from pathlib import Path
from typing import Any, Callable

ROUNDS = 5
FAR = 60.0      # mm a part may be moved in all: further is another layout, and that is the designer's
PANEL = ("push_button", "pilot_light", "emergency_stop", "barrel_jack", "cable_gland")
GAP = 1.0
HANGS = ("foot",)

Measured = dict[str, Any]  # {"faults": n, "clash": [(a, b, box a, box b)], "loose": [label], "boxes": {thing: box}, "points": {...}}


def _label(part: str) -> str:
    bits = part.split("/")
    return re.sub(r"-\d+$", "", bits[-2] if len(bits) > 1 else bits[0]).removesuffix("_stand-in")


def measured(built: dict[str, Any], fit: dict[str, Any]) -> Measured:
    """What the builder and the fit check said, as this module uses it."""
    boxes = {p["part"]: p["bbox_mm"] for p in fit.get("parts") or [] if p.get("bbox_mm")}
    pairs = [q for q in (fit.get("fit") or {}).get("pairs") or [] if q.get("kind") == "overlap"]
    loose = (fit.get("fit") or {}).get("loose_parts") or []
    return {"faults": len(pairs) + len(loose), "volume": sum(q.get("overlap_mm3") or 0 for q in pairs),
            "clash": [(_label(q["a"]), _label(q["b"]), boxes.get(q["a"]), boxes.get(q["b"])) for q in pairs], "loose": sorted({_label(p) for p in loose}),
            "boxes": {r["name"]: r["box_mm"] for r in built.get("parts") or [] if r.get("count") == 1}, "points": built.get("points") or {}}


def _free(t: dict[str, Any]) -> bool:
    return bool(t.get("part")) and not any(t.get(k) for k in ("on", "my", "in", "copies", "context")) and t["part"] not in HANGS


def _room(t: dict[str, Any], m: Measured) -> dict[str, float] | None:
    """The inside of a box in the list: where its walls, floor and lid are. Only for one that stands upright."""
    if t.get("turn") or t.get("in") or t["name"] not in m["boxes"]:
        return None
    x0, y0, z0, x1, y1, z1 = m["boxes"][t["name"]]
    if t.get("part") == "project_box":
        size, wall = (t.get("params") or {}).get("size") or [158, 90, 60], float((t.get("params") or {}).get("wall") or 2.5)
        at = t.get("at") or [0, 0, 0]
        x0, x1, y0, y1, z0, z1 = at[0] - size[0] / 2, at[0] + size[0] / 2, at[1] - size[1] / 2, at[1] + size[1] / 2, at[2], at[2] + size[2]
        floor = (m["points"].get(f"{t['name']}.inside") or [0, 0, z0 + wall])[2]
        return {"x0": x0 + wall, "x1": x1 - wall, "y0": y0 + wall, "y1": y1 - wall, "floor": floor, "lid": (m["points"].get(f"{t['name']}.lid") or [0, 0, z1])[2], "cuts": 1.0, "wall": wall}
    first = (t.get("made") or [{}])[0]
    if isinstance(first, dict) and first.get("shell"):
        wall = float(first.get("wall") or 2.0)
        return {"x0": x0 + wall, "x1": x1 - wall, "y0": y0 + wall, "y1": y1 - wall, "floor": z0 + (0.0 if "-z" in str(first.get("open")) else wall), "lid": z1, "cuts": 0.0, "wall": wall}
    return None


def _apart(a: list[float], b: list[float]) -> list[float]:
    """The shortest way for box ``a`` to be clear of box ``b``."""
    ways = [(b[i + 3] - a[i], i, 1) for i in range(3)] + [(a[i + 3] - b[i], i, -1) for i in range(3)]
    by, i, sign = min(ways)
    return [sign * by if k == i else 0.0 for k in range(3)]


def _meet(a: list[float], b: list[float]) -> bool:
    return all(a[i] < b[i + 3] - 0.01 and b[i] < a[i + 3] - 0.01 for i in range(3))


def step(spec: dict[str, Any], m: Measured, first: bool) -> tuple[dict[str, Any], list[str]]:
    """One round of moves: the changed spec, and what was moved."""
    out = json.loads(json.dumps(spec))
    things = {re.sub(r"[^A-Za-z0-9_-]+", "_", str(t.get("name") or "")).strip("_"): t for t in out["parts"]}
    rooms = {n: r for n, t in things.items() if (r := _room({**t, "name": n}, m))}
    wrong = set(panels_off(spec, m) if first else ()) | set(m["loose"]) | {x for a, b, _, _ in m["clash"] for x in (a, b) if a != b}
    boxes, moved = {n: list(b) for n, b in m["boxes"].items()}, []

    def shift(name: str, by: list[float], why: str) -> None:
        if max(abs(v) for v in by) < 0.02:
            return
        t = things[name]
        t["at"] = [round(float(v) + d, 2) for v, d in zip(t.get("at") or [0, 0, 0], by)]
        boxes[name] = [boxes[name][i] + by[i % 3] for i in range(6)]
        moved.append(f"{name} {why}")

    def home(name: str) -> tuple[str, dict[str, float]] | None:
        b = boxes[name]
        x, y, z = [(b[i] + b[i + 3]) / 2 for i in range(3)]
        inside = [(n, r) for n, r in rooms.items() if n != name and r["x0"] < x < r["x1"] and r["y0"] < y < r["y1"] and r["floor"] - 12 < z < r["lid"] + 25]
        return min(inside, key=lambda q: (q[1]["x1"] - q[1]["x0"]) * (q[1]["y1"] - q[1]["y0"]), default=None)

    stands = []
    for name in sorted(wrong & {n for n, t in things.items() if _free(t) and n in boxes}):
        t, at = things[name], things[name].get("at") or [0, 0, 0]
        if not (where := home(name)):
            continue
        box, room = where
        if t["part"] in PANEL:
            if room["cuts"] and not t.get("turn") and first:
                hole = float((t.get("params") or {}).get("hole") or 12.0)
                shift(name, [0, 0, room["lid"] - at[2]], f"set in the lid of {box}, hole cut")
                params = things[box].setdefault("params", {})
                origin = things[box].get("at") or [0, 0, 0]
                spot = [round(at[0] - origin[0], 2), round(at[1] - origin[1], 2)]
                holes = [h for h in params.get("holes") or [] if not (h[0] == "lid" and math.dist(h[1:3], spot) < max(3.0, hole / 2))]
                params["holes"] = [*holes, ["lid", *spot, hole]]
                t["params"] = {**(t.get("params") or {}), "panel": room["wall"]}
            continue
        b = boxes[name]
        if b[5] - b[2] < room["lid"] - room["floor"]:
            dx = max(room["x0"] + 0.2 - b[0], 0.0) or min(room["x1"] - 0.2 - b[3], 0.0)
            dy = max(room["y0"] + 0.2 - b[1], 0.0) or min(room["y1"] - 0.2 - b[4], 0.0)
            shift(name, [dx, dy, room["floor"] - b[2]], f"stood on the floor of {box}")
            stands.append((name, room))
    for i, (name, room) in enumerate(stands):  # beside each other, not through each other
        for other in [n for n, t in things.items() if n != name and n in boxes and n not in rooms and (t.get("part") or t.get("made"))]:
            if other in [n for n, _ in stands[i + 1:]] or not _meet(boxes[name], boxes[other]):
                continue
            tries = []
            for axis in (0, 1):
                for sign in (1, -1):
                    by = (boxes[other][axis + 3] - boxes[name][axis] + GAP) if sign > 0 else (boxes[other][axis] - boxes[name][axis + 3] - GAP)
                    q = [boxes[name][k] + (by if k % 3 == axis else 0) for k in range(6)]
                    if q[0] >= room["x0"] and q[3] <= room["x1"] and q[1] >= room["y0"] and q[4] <= room["y1"]:
                        tries.append((sum(_meet(q, b) for n, b in boxes.items() if n != name and n not in rooms), abs(by), [by if k == axis else 0.0 for k in range(3)]))
            if tries:
                shift(name, min(tries)[2], f"moved clear of {other}")
    if not moved:  # nothing stands in a box: the least that clears each clash
        for a, b, box_a, box_b in m["clash"]:
            name = next((n for n in sorted((a, b), key=lambda n: math.prod(boxes[n][k + 3] - boxes[n][k] for k in range(3)) if n in boxes else 1e12) if n in things and _free(things[n])), None)
            if a == b or name is None or not box_a or not box_b:
                continue
            by = _apart(box_a, box_b) if name == a else _apart(box_b, box_a)
            if max(abs(v) for v in by) < 15:
                shift(name, [v + math.copysign(0.05, v) if v else 0.0 for v in by], f"moved clear of {b if name == a else a}")
    return out, list(dict.fromkeys(moved))


def _named(spec: dict[str, Any]) -> dict[str, dict[str, Any]]:
    return {re.sub(r"[^A-Za-z0-9_-]+", "_", str(t.get("name") or "")).strip("_"): t for t in spec.get("parts") or [] if isinstance(t, dict)}


def panels_off(spec: dict[str, Any], m: Measured) -> list[str]:
    """Buttons and lamps that stand on or hang over a lid they should be set in. They touch it, so nothing else calls it a fault: a picture showed it (24 Dec 2026)."""
    things = _named(spec)
    rooms = [r for n, t in things.items() if (r := _room({**t, "name": n}, m)) and r["cuts"]]
    off = []
    for n, t in things.items():
        x, y, z = [float(v) for v in t.get("at") or [0, 0, 0]] if n in m["boxes"] else (0, 0, 0)
        if n in m["boxes"] and _free(t) and t["part"] in PANEL and not t.get("turn") and any(
                r["x0"] < x < r["x1"] and r["y0"] < y < r["y1"] and 0.5 < abs(z - r["lid"]) < 40 for r in rooms):
            off.append(n)
    return off


def stamp(spec: Path, beside: Path) -> None:
    """Note in the model's own record which list it was made from."""
    try:
        side = json.loads(beside.read_text(encoding="utf-8"))
        beside.write_text(json.dumps({**side, "made_from": _sum(json.loads(spec.read_text(encoding="utf-8")))}, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    except (OSError, ValueError, TypeError):
        pass


def _sum(spec: Any) -> str:
    return hashlib.sha256(json.dumps(spec, sort_keys=True).encode()).hexdigest()[:20]


def out_of_date(design: Path) -> list[dict[str, Any]]:
    """The model lists in a design that say something else than the model beside them was made from: [{"name", "spec"}]."""
    out = []
    for path in sorted(design.rglob("*.spec.json")):
        try:
            spec = json.loads(path.read_text(encoding="utf-8"))
            step = path.with_name(path.name.removesuffix(".spec.json") + ".step")
            made = json.loads(step.with_suffix(".parts.json").read_text(encoding="utf-8")).get("made_from") if step.is_file() else None
        except (OSError, ValueError, AttributeError):
            continue
        if isinstance(spec, dict) and isinstance(spec.get("parts"), list) and "assembly" in path.name and made != _sum(spec):
            out.append({"name": path.name.removesuffix(".spec.json"), "spec": spec})
    return out


def settle(spec: dict[str, Any], build: Callable[[dict[str, Any]], Measured], start: Measured) -> tuple[dict[str, Any], list[str]]:
    """The spec with its parts put where they fit, and what was moved. ``build`` makes the model of a spec and measures it."""
    best, state, told = spec, start, []
    off = panels_off(spec, start)
    tried = {json.dumps(spec, sort_keys=True)}
    for n in range(ROUNDS):
        if not state["faults"] and not (n == 0 and off):
            break
        new, moved = step(best, state, first=n == 0)
        far = any(math.dist(a.get("at") or [0, 0, 0], b.get("at") or [0, 0, 0]) > FAR for a, b in zip(spec["parts"], new["parts"]))
        if not moved or far or (key := json.dumps(new, sort_keys=True)) in tried:
            break
        tried.add(key)
        try:
            after = build(new)
        except (RuntimeError, ValueError, OSError):
            break
        if (after["faults"], after["volume"]) >= (state["faults"], state["volume"]) and not (n == 0 and off and after["faults"] <= state["faults"] and not panels_off(new, after)):
            break
        best, state = new, after
        told += [x for x in moved if x not in told]
    return best, told
