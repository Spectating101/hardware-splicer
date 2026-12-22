"""Read what a simulated USB device told its host: a HID report descriptor and its reports as named controls.

``firmware_sim`` with ``"usb": true`` records the descriptor and every report an ATmega32U4 board sent. This turns them into
the controls a computer or phone would see: ``button 1``, ``key 4`` (HID usage numbers), ``x``, ``y``, ``z``, ``rx``, ``ry``,
``rz``, ``slider``, ``wheel`` (-1 to 1 over the descriptor's own range), ``hat up/down/left/right``, ``consumer 233``,
``system sleep``, ``system wake``, ``system power``. It covers
what such devices use (input items, report IDs, usage ranges, arrays); a control it cannot name is left out, not guessed.
"""
from __future__ import annotations

from typing import Any

_AXES = {0x30: "x", 0x31: "y", 0x32: "z", 0x33: "rx", 0x34: "ry", 0x35: "rz", 0x36: "slider", 0x37: "dial", 0x38: "wheel"}
_HAT = {0: ("up",), 1: ("up", "right"), 2: ("right",), 3: ("right", "down"), 4: ("down",), 5: ("down", "left"), 6: ("left",), 7: ("left", "up")}
_SYSTEM = {0x81: "system power", 0x82: "system sleep", 0x83: "system wake"}
_PAGES = {0x07: "key", 0x09: "button", 0x0C: "consumer"}


def fields(descriptor: bytes) -> list[dict[str, Any]]:
    """The input fields of a report descriptor, each with its report ID, bit offset, size and usage."""
    out: list[dict[str, Any]] = []
    g: dict[str, int] = {"page": 0, "lmin": 0, "lmax": 0, "size": 0, "count": 0, "id": 0}
    stack: list[dict[str, int]] = []
    usages: list[tuple[int, int]] = []
    lo = hi = None
    at: dict[int, int] = {}
    i = 0
    while i < len(descriptor):
        head = descriptor[i]
        if head == 0xFE:  # a long item: nothing in use defines one
            i += 3 + (descriptor[i + 1] if i + 1 < len(descriptor) else 0)
            continue
        size = (0, 1, 2, 4)[head & 3]
        raw = descriptor[i + 1:i + 1 + size]
        i += 1 + size
        u = int.from_bytes(raw, "little")
        s = int.from_bytes(raw, "little", signed=True) if raw else 0
        tag = head & 0xFC
        if tag == 0x04: g["page"] = u
        elif tag == 0x14: g["lmin"] = s
        elif tag == 0x24: g["lmax"] = s if s >= g["lmin"] else u
        elif tag == 0x74: g["size"] = u
        elif tag == 0x94: g["count"] = u
        elif tag == 0x84: g["id"] = u
        elif tag == 0xA4: stack.append(dict(g))
        elif tag == 0xB4 and stack: g = stack.pop()
        elif tag == 0x08: usages.append((u >> 16, u & 0xFFFF) if size == 4 else (g["page"], u))
        elif tag == 0x18: lo = u & 0xFFFF
        elif tag == 0x28: hi = u & 0xFFFF
        elif tag == 0x80:  # Input
            if lo is not None and hi is not None:
                usages += [(g["page"], n) for n in range(lo, min(hi, lo + 1023) + 1)]
            start = at.get(g["id"], 0)
            for n in range(min(g["count"], 1024)):
                if not u & 1:  # not constant padding
                    row = {"id": g["id"], "bit": start + n * g["size"], "size": g["size"], "lmin": g["lmin"], "lmax": g["lmax"]}
                    if u & 2:
                        if usages:
                            row["usage"] = usages[min(n, len(usages) - 1)]
                            out.append(row)
                    else:
                        out.append({**row, "array": list(usages), "page": g["page"]})
            at[g["id"]] = start + g["count"] * g["size"]
        if tag in (0x80, 0x90, 0xB0, 0xA0, 0xC0):
            usages, lo, hi = [], None, None
    return out


def _value(bits: int, f: dict[str, Any]) -> int:
    v = (bits >> f["bit"]) & ((1 << f["size"]) - 1) if f["size"] else 0
    return v - (1 << f["size"]) if f["lmin"] < 0 and f["size"] and v >> (f["size"] - 1) else v


def decode(flds: list[dict[str, Any]], report: bytes) -> dict[str, float]:
    """The controls one report carries: 1.0 or 0.0 for a button or key, -1 to 1 for an axis."""
    ids = any(f["id"] for f in flds)
    rid, body = (report[0], report[1:]) if ids and report else (0, report)
    bits = int.from_bytes(body, "little")
    out: dict[str, float] = {}
    for f in flds:
        if f["id"] != rid or f["bit"] + f["size"] > 8 * len(body):
            continue
        v = _value(bits, f)
        if "array" in f:
            names = [_SYSTEM.get(n) if page == 1 else f"{_PAGES[page]} {n}" if page in _PAGES else None for page, n in f["array"]]
            for name in filter(None, names):
                out.setdefault(name, 0.0)
            hit = names[v - f["lmin"]] if 0 <= v - f["lmin"] < len(names) else None
            if hit and (v or f["lmin"]):
                out[hit] = 1.0
            continue
        page, n = f["usage"]
        if page in _PAGES:
            out[f"{_PAGES[page]} {n}"] = 1.0 if v else 0.0
        elif page == 1 and 0x81 <= n <= 0x83:  # what Linux and Android take as the power, sleep and wake keys
            out[_SYSTEM[n]] = 1.0 if v else 0.0
        elif page == 1 and n == 0x39:
            on = _HAT.get(v - f["lmin"], ()) if f["lmin"] <= v <= f["lmax"] else ()
            out.update({f"hat {d}": 1.0 if d in on else 0.0 for d in ("up", "down", "left", "right")})
        elif page == 1 and n in _AXES and f["lmax"] > f["lmin"]:
            span = f["lmax"] - f["lmin"]
            out[_AXES[n]] = round(max(-1.0, min(1.0, 2.0 * (v - f["lmin"]) / span - 1.0)), 4)
    return out


def timeline(usb: dict[str, Any]) -> tuple[dict[str, list[tuple[float, float]]], set[str]]:
    """(control -> [(t, value)...], every control the device declares). A control not reported yet is at rest."""
    by_ep = {h["ep"]: fields(bytes.fromhex(h["descriptor"])) for h in usb.get("hid") or []}
    declared: set[str] = set()
    for flds in by_ep.values():
        for f in flds:
            blank = (bytes([f["id"]]) if f["id"] else b"") + bytes(128)
            declared |= set(decode([x for x in flds if x["id"] == f["id"]], blank))
    out: dict[str, list[tuple[float, float]]] = {}
    for t, ep, data in usb.get("reports") or []:
        for name, value in decode(by_ep.get(ep) or [], bytes.fromhex(data)).items():
            line = out.setdefault(name, [])
            if not line or line[-1][1] != value:
                line.append((float(t), value))
    return out, declared
