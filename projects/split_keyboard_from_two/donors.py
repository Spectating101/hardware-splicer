"""Six of the cheapest used keyboards on Ruten (22 and 24 Dec 2026): which can be cut into a split keyboard, and which pairs work together.

What a listing or its photos show is marked "seen". Everything about the inside of a keyboard is a question until one is opened.
"""
from __future__ import annotations

import itertools
import json

import layout

DONORS = {
    "Logitech G100s": {"ntd": 100, "item": "22633367769352", "switch": "membrane", "main": "ansi", "block": 104, "why": "the listing says membrane, not mechanical"},
    "Cooler Master CK350": {"ntd": 190, "item": "22649336068616", "switch": "contact", "main": "ansi", "block": 104, "why": "shops list it with Outemu switches; photos show all keys, cable broken"},
    "Internet cafe optical (LK)": {"ntd": 443, "item": "22642911605200", "switch": "optical", "main": "ansi", "block": 104, "why": "the listing says optical switches"},
    "Akko 87-key": {"ntd": 314, "item": "22650378597396", "switch": "contact", "main": "ansi", "block": 87, "caps_missing": True, "why": "photos show red contact-type switches and most keycaps gone"},
    "87 keys, cable cut, hot-swap": {"ntd": 304, "item": "22639719067664", "switch": "contact", "main": "ansi", "block": 87, "stock_photo": True, "why": "switches pull out by hand and two alike are easy to get, but eight sellers show one and the same photo"},
    "Lofree Dot": {"ntd": 314, "item": "22650378599242", "switch": "contact", "main": "own", "block": 79, "battery": True, "why": "photos show round keys in a shell of its own shape; sold as Bluetooth, so expect a battery inside"},
}
SWITCH_RULE = {
    "membrane": "no: its keys press printed plastic film, which cannot be cut and soldered",
    "optical": "no: its keys break a light beam, so there is no contact for a new controller to read; good only for keycaps and case",
}


def verdict(d: dict) -> dict:
    if d["switch"] in SWITCH_RULE:
        return {"use": "no", "why": SWITCH_RULE[d["switch"]]}
    asks = ["open it and check for a stiff circuit board", "find with a meter whether every switch has its own diode; add them where missing"]
    if d.get("battery"):
        asks.insert(0, "disconnect and remove the battery before any cutting")
    if d.get("caps_missing"):
        asks.append("find keycaps for the bare switches")
    if d.get("stock_photo"):
        return {"use": "last choice", "why": "nobody can say which keyboard arrives", "first": ["pay on collection, open it the same day, send it back if it is another kind"]}
    if d["main"] != "ansi":
        return {"use": "measure first", "why": "its key positions are its own, so the cut cannot be placed from the standard layout", "first": asks}
    r = layout.report()
    return {"use": "yes, if it opens as expected", "why": f"standard layout: straight cuts, nearest switch {min(r['nearest_switch_to_cut_mm'].values())} mm away", "first": asks}


def pairs() -> list[dict]:
    good = [n for n, d in DONORS.items() if verdict(d)["use"].startswith("yes")]
    out = []
    for a, b in itertools.product(good, repeat=2):
        same = a == b
        out.append({"left": a, "right": b, "ntd": DONORS[a]["ntd"] + DONORS[b]["ntd"], "firmware": "the same", "looks": "matched" if same else "two styles: check that both halves are the same height"})
    return sorted(out, key=lambda p: p["ntd"])


if __name__ == "__main__":
    print(json.dumps({"donors": {n: verdict(d) for n, d in DONORS.items()}, "pairs": pairs()}, indent=1, ensure_ascii=False))
