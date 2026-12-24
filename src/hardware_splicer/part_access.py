"""Room to use a part: for the plug that goes into a socket, the finger that presses a button, the driver that turns a screw.

A clash test sees only what is in the model. A board whose USB socket looks at a wall 7 mm away passes it, and the cable that feeds the
machine cannot be plugged in (found by a reader on 24 Dec 2026, in a design that passed every test). So the parts HS draws say what has
to get at them and from where; ``blocked`` holds that room, as a box, against everything else in the machine.

A panel's button or socket is there to be used, so what it lacks is a fault. A board's own USB socket often is not: a controller in a closed box was
programmed before the lid went on. HS asks about that one, and holds it a fault only where the machine has to be plugged in there (it sends keys over USB).
``not_used`` answers the question. What a screw lacks is only told: most screws are covered by what goes on after them, and only the order of building says whether that is wrong.
The plug sizes are typical ones with their moulding. A cable that turns away at once needs no more room than this; one that cannot bend does.
"""
from __future__ import annotations

from typing import Any

SIDES = {"+x": (0, 1), "-x": (0, -1), "+y": (1, 1), "-y": (1, -1), "+z": (2, 1), "-z": (2, -1)}
FAULTS = ("plug", "press")
SLACK_MM = 0.3       # a hair less on every side, so that what only touches the room is not in it
LEAST_MM3 = 2.0
DRIVER_MM = 40.0     # a stubby screwdriver with its bit
_PLUGS = {"micro_usb": (10.5, 6.5, 20.0), "mini_usb": (11.0, 7.5, 22.0), "usb_b": (12.5, 11.5, 32.0), "barrel": (10.5, 10.5, 24.0)}  # width, height, how far it stands out
_IS_PLUG = ("plug", "cable", "lead", "cord", "wire", "connector")


def _plug(name: str, what: str, at: list[float], to: str, size: str, sure: bool = False) -> dict[str, Any]:
    w, h, reach = _PLUGS[size]
    return {"name": name, "for": "plug", "sure": sure, "what": what, "at": at, "to": to, "size": [w, h], "reach": reach}


def rooms(kind: str, sizes: dict[str, Any], points: dict[str, list[float]]) -> list[dict[str, Any]]:
    """What has to get at a part of this kind, in the part's own coordinates."""
    if kind == "arduino_pro_micro":
        return [_plug("usb", "its micro-USB plug", [18.2, 0, 3.1], "+x", "micro_usb")]
    if kind == "esp32_devkit":
        return [_plug("usb", "its USB plug", points["usb"], "+x", "micro_usb")]
    if kind == "arduino_nano":
        return [_plug("usb", "its mini-USB plug", points["usb"], "+x", "mini_usb")]
    if kind == "arduino_uno":
        return [_plug("usb", "its USB plug", points["usb"], "-x", "usb_b"), _plug("jack", "the plug of its supply", points["jack"], "-x", "barrel")]
    if kind == "barrel_jack":
        return [_plug("mouth", "the plug of the supply", [0, 0, 1.7], "+z", "barrel", sure=True)]
    if kind == "push_button":
        d = max(18.0, float(sizes["hole"]) * 1.35)
        return [{"name": "cap", "for": "press", "sure": True, "what": "a finger", "at": [0, 0, points["cap"][2] + 0.1], "to": "+z", "size": [d, d], "reach": 25.0}]
    if kind == "emergency_stop":
        d = float(sizes["head"]) + 20.0  # a flat hand, without looking
        return [{"name": "head", "for": "press", "sure": True, "what": "a flat hand", "at": [0, 0, 30.6], "to": "+z", "size": [d, d], "reach": 60.0}]
    if kind == "screw":
        d, head = float(sizes["d"]), {"countersunk": 0.0, "hex": 0.7}.get(str(sizes["head"]), 1.0)
        return [{"name": "head", "for": "driver", "what": "a screwdriver", "at": [0, 0, d * head + 0.4], "to": "+z", "size": [d * 1.6, d * 1.6], "reach": DRIVER_MM}]
    return []


def declared(value: Any, who: str) -> list[dict[str, Any]]:
    """``room`` of a thing in the spec: what a part that HS does not draw, or one of the design's own, needs kept free."""
    out = []
    for i, r in enumerate(value if isinstance(value, list) else [value] if value else []):
        r = r if isinstance(r, dict) else {}
        num = lambda v, n: isinstance(v, list) and len(v) == n and all(isinstance(x, (int, float)) and not isinstance(x, bool) for x in v)  # noqa: E731
        if not num(r.get("at"), 3) or r.get("to") not in SIDES or not num(r.get("size"), 2) or min(r["size"]) <= 0 or not isinstance(r.get("reach"), (int, float)) or r["reach"] <= 0:
            raise ValueError(f"{who}: room is {{for: plug or press, what: \"its USB plug\", at: [x, y, z] of the mouth in its own coordinates, to: one of {', '.join(SIDES)}, size: [width, height], reach: mm}}")
        out.append({"name": str(r.get("name") or f"room{i + 1}"), "for": "press" if r.get("for") == "press" else "plug", "sure": True, "what": str(r.get("what") or "its plug"), **{k: r[k] for k in ("at", "to", "size", "reach")}})
    return out


def _box(room: dict[str, Any]) -> tuple[list[float], list[float]]:
    """The room as (low corner, high corner) in the part's own coordinates. ``size`` is across and up; for a room along z it is along x and y."""
    axis, sign = SIDES[room["to"]]
    w, h = (float(v) - 2 * SLACK_MM for v in room["size"])
    low, high = [0.0] * 3, [0.0] * 3
    wide = {0: (1, 2), 1: (0, 2), 2: (0, 1)}[axis]
    for i, span in zip(wide, (w, h)):
        low[i], high[i] = room["at"][i] - span / 2, room["at"][i] + span / 2
    ends = (room["at"][axis] + sign * SLACK_MM, room["at"][axis] + sign * float(room["reach"]))
    low[axis], high[axis] = min(ends), max(ends)
    return low, high


def is_plug(row: dict[str, Any]) -> bool:
    """A thing that is there to be plugged in, or gives way: a cable, a hose, or anything the design calls a plug."""
    words = set(str(row.get("name") or "").lower().replace("-", "_").split("_"))
    return row.get("part") in ("cable", "tube") or bool(words & {*_IS_PLUG, *(w + "s" for w in _IS_PLUG)})


def blocked(placed: list[tuple[str, list[tuple], dict[str, Any]]], needs: list[tuple[str, str, dict[str, Any], Any]], not_used: dict[str, str]) -> tuple[list[str], list[str], list[str], list[str]]:
    """(faults, what HS has to ask about, notes, names in ``not_used`` that fit nothing). ``placed``: (label, bodies, row) of everything in the machine; ``needs``: (label, name of
    the thing, room, where the thing is)."""
    from . import part_models as pm

    cq = pm._cq()
    faults, asks, notes, seen = [], [], [], set()
    for label, who, room, where in needs:
        key = f"{who}.{room['name']}"
        seen |= {who, key}
        low, high = _box(room)
        axis, sign = SIDES[room["to"]]
        shape = cq.Workplane("XY").box(*(b - a for a, b in zip(low, high)), centered=False).translate(tuple(low)).val().moved(where)
        reach = shape.BoundingBox()
        mouth = cq.Vertex.makeVertex(*room["at"]).moved(where).toTuple()
        ahead = cq.Vertex.makeVertex(*(v + (sign if i == axis else 0) for i, v in enumerate(room["at"]))).moved(where).toTuple()
        way = [b - a for a, b in zip(mouth, ahead)]
        near: tuple[float, str] | None = None
        for other, bodies, row in placed:
            if other == label or is_plug(row):
                continue
            for name, solid, *_ in bodies:
                b = solid.BoundingBox()
                if name.split("_")[0] == "water" or any(getattr(b, f"{q}max") <= getattr(reach, f"{q}min") or getattr(b, f"{q}min") >= getattr(reach, f"{q}max") for q in "xyz"):
                    continue
                part = shape.intersect(solid)
                if part.Volume() < LEAST_MM3:
                    continue
                c = part.BoundingBox()
                gap = min(sum(w * (v - m) for w, v, m in zip(way, (x, y, z), mouth)) for x in (c.xmin, c.xmax) for y in (c.ymin, c.ymax) for z in (c.zmin, c.zmax))
                if near is None or gap < near[0]:
                    near = (max(0.0, gap), str(row.get("name") or other))
        if near is None:
            continue
        side = max(range(3), key=lambda i: abs(way[i]))
        facing = f"{'+' if way[side] > 0 else '-'}{'xyz'[side]}"
        if room["for"] not in FAULTS:
            notes.append(f"{label}: {near[1]} is {near[0]:.0f} mm in front of its head, so {room['what']} gets at it only before that goes on: say so in the order of building")
        elif key in not_used or who in not_used:
            notes.append(f"{label}: no room for {room['what']}, which is not needed because {not_used.get(key) or not_used.get(who)}")
        else:
            (faults if room.get("sure") else asks).append(f"{label}.{room['name']}: {room['what']} needs {room['reach']:.0f} mm in front of it, towards {facing}, and {near[1]} is {near[0]:.1f} mm away. Turn or move {who}, or make an opening; "
                          f"if it is never used in the finished machine, say why: \"not_used\": {{\"{key}\": \"why\"}}")
    return faults, asks, notes, sorted(n for n in not_used if n not in seen)
