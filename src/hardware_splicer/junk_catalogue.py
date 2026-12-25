"""Which discarded devices give the modules a design needs: HS's salvage-first step, before any new part is chosen.

``lookup(["drive_motors", "camera"])`` returns, for each capability, the devices that usually provide it (with what to
test first, the hazards and the price last seen), and the fewest donors that cover every need together. The catalogue
(``data/junk_devices.json``) records typical contents of whole devices; a donor's parts are unknown until it is opened
and tested, and nothing here approves using a salvaged part in a device.
"""
from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path
from typing import Any

DATA = Path(__file__).resolve().parent / "data" / "junk_devices.json"


@lru_cache(maxsize=1)
def catalogue() -> dict[str, Any]:
    return json.loads(DATA.read_text(encoding="utf-8"))


def _usable(device: dict[str, Any]) -> bool:
    return "always" not in device.get("skip_if", []) and bool(device.get("gives"))


def _mapped(device: dict[str, Any]) -> dict[str, str]:
    from .device_names import map_id

    return {"splice_map": f"hs_splice_map {{\"device\": \"{found}\"}} says what each of its modules needs and what it runs without"} if (found := map_id(device["id"])) else {}


def _price_low(device: dict[str, Any]) -> float:
    p = device.get("price_seen")
    return float(p["ntd"][0]) if p else float("inf")


def lookup(needs: list[str], owned: list[str] | tuple[str, ...] = ()) -> dict[str, Any]:
    """Donors for ``needs``. Devices in ``owned`` (the client already has them) come first in the plan."""
    cat = catalogue()
    known = cat["capabilities"]
    unknown = [n for n in needs if n not in known]
    if unknown:
        raise ValueError(f"unknown capabilities {unknown}; use one of {sorted(known)}")
    devices = [d for d in cat["devices"] if _usable(d)]
    per_need = {}
    for need in needs:
        hits = sorted((d for d in devices if need in d["gives"]), key=_price_low)
        per_need[need] = [{"device": d["id"], "name": d["name"], "gives": d["gives"][need],
                           "provides": d.get("provides", []), "price_seen": d.get("price_seen"),
                           "search_tw": d.get("search_tw", [])} for d in hits]
    def _entry(d, covered):
        return {"device": d["id"], "name": d["name"], "covers": sorted(covered),
                "provides": d.get("provides", []), "hazards": d.get("hazards", []),
                "first_tests": d.get("first_tests", []), **({"first_tests_of": d["first_tests_of"]} if d.get("first_tests_of") else {}), "skip_if": d.get("skip_if", []),
                "interfaces": d.get("interfaces", []), "reuse": d.get("reuse", []),
                **({"know": d["know"]} if d.get("know") else {}), "price_seen": d.get("price_seen"),
                "search_tw": d.get("search_tw", []), **_mapped(d), **({"owned": True} if d["id"] in owned else {})}

    missing, plan = set(needs), []
    by_id = {d["id"]: d for d in devices}
    for oid in owned:
        if oid in by_id and all(p["device"] != oid for p in plan):
            d = by_id[oid]
            # An owned device is offered for what it gives even when the request named no matching need.
            plan.append(_entry(d, (missing & set(d["gives"])) or set(d["gives"])))
            missing -= set(d["gives"])
    # greedy cover: the donor giving the most still-missing needs (cheaper first on a tie)
    while missing:
        best = max(devices, key=lambda d: (len(missing & set(d["gives"])), -_price_low(d)))
        covered = missing & set(best["gives"])
        if not covered:
            break
        plan.append(_entry(best, covered))
        missing -= covered
    return {"schema": "hardware_splicer.junk_lookup.v1", "needs": needs, "by_need": per_need, "donor_plan": plan,
            "not_covered_by_junk": sorted(missing), "rule": cat["rule"]}
