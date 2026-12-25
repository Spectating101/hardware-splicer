"""What a parts list costs a person: the parts and the delivery, by seller, held against the budget.

A list that said NT$588 for a budget of NT$600 came to about NT$1,230, because eleven sellers each charge for a parcel, and that stood on another page
(24 Dec 2026). ``bill`` adds it up from what the shops recorded for this job. A delivery charge that a shop did not say is reckoned and marked as an estimate.
It also names a part that a seller already on the list has too, because one parcel fewer is worth more than most of these parts.
"""
from __future__ import annotations

import re
from typing import Any

from . import asked_and_sold, design_papers, price_clerk, price_evidence as pe

PARCEL_NTD = 60.0          # what the sellers that did say asked for a small parcel: 10 of them on 24 Dec 2026 came to NT$58 on average
FROM_ABROAD_NTD = 300.0
HERE = ("Ruten", "PChome", "iCShop", "Shopee")
MARKETS = ("Ruten", "Shopee")  # many sellers under one name
BASIS = f"HS reckons NT${PARCEL_NTD:.0f} for a parcel inside Taiwan and NT${FROM_ABROAD_NTD:.0f} from abroad where the shop did not say"


def _abroad(shop: str) -> bool:
    return shop not in HERE and not shop.startswith("tw.") and (not shop.endswith(".tw") or "mouser" in shop or "digikey" in shop)


def _seller(record: dict[str, Any] | None, shop: str) -> str:
    return str((record or {}).get("seller") or "") or shop


def _surely(line: dict[str, Any], title: str) -> bool:
    """Whether a title that HS was not shown for this line is the same thing: most of the words one would search it by are in it. "Tube" alone made a transistor of a heat-shrink tube."""
    words = [w for w in re.split(r"[\s,/]+", str(line.get("find") or "").lower()) if len(w) > 1]
    return bool(words) and sum(w in title.lower() for w in words) >= max(2, 0.7 * len(words))


def _named(line: dict[str, Any]) -> str:
    text = str(line.get("item") or line.get("description") or line.get("part") or line.get("part_number") or "part")
    return text if len(text) <= 70 else text[:67].rsplit(" ", 1)[0] + "..."


def _nick(link: str) -> str:
    """The seller's own name, where HS has kept the shop's page. Asks nobody."""
    from . import shop_card

    try:
        return str((shop_card.kept(link, ask=False) or {}).get("seller") or "")
    except OSError:
        return ""


def bill(bom: Any, answers: dict[str, Any], checks: dict[str, Any], budget: float | None = None) -> dict[str, Any] | None:
    """{sellers: [{shop, name, parts, parts_ntd, delivery_ntd, estimated, at_least}], no_shop: {parts, parts_ntd}, parts_ntd, delivery_ntd, delivery_estimated, total_ntd, budget_ntd,
    over_ntd, elsewhere: [{part, shop, name, ntd, link, saves_ntd}], basis}. None where nothing is bought."""
    lines = [q for q in bom if isinstance(q, dict) and pe.bought(q)] if isinstance(bom, list) else []
    sent = [q for q in lines if design_papers.is_delivery(_named(q))]  # the list says itself what the sending costs: then nothing is reckoned on top of it
    lines = [q for q in lines if q not in sent]
    if not lines:
        return None
    by: dict[str, dict[str, Any]] = {}
    loose = {"parts": 0, "parts_ntd": 0.0}
    held: list[tuple[dict[str, Any], str, float]] = []
    for q in lines:
        qty = float(q.get("qty") or q.get("quantity") or 1) if isinstance(q.get("qty") or q.get("quantity") or 1, (int, float)) else 1.0
        cost = (pe._price_ntd(q) or 0.0) * qty
        link = pe.link_of(q)
        if link is None or pe.read_link(link)["kind"] != "product" or str(q.get("price_basis") or "").lower() == "estimate":
            loose["parts"] += 1
            loose["parts_ntd"] += cost
            continue
        record, shop = pe.record_of(q, answers, checks), pe.shop_of(link)
        key = _seller(record, shop)
        row = by.setdefault(key, {"shop": shop, "name": "", "parts": 0, "parts_ntd": 0.0, "delivery_ntd": 0.0, "said": False, "link": link})
        row["name"] = row["name"] or (_nick(link) or f"seller {key}" if key != shop else "")
        row["parts"] += 1
        row["parts_ntd"] += cost
        if record and record.get("delivery_ntd"):
            row["delivery_ntd"], row["said"] = max(row["delivery_ntd"], float(record["delivery_ntd"])), True
        held.append((q, key, cost))
    for row in by.values():
        if not row["said"]:
            row["delivery_ntd"] = FROM_ABROAD_NTD if _abroad(row["shop"]) else PARCEL_NTD
    elsewhere = []
    for q, key, cost in held:
        if by[key]["parts"] > 1:
            continue  # the parcel comes anyway
        best = None
        for r in answers.values():
            other = str(r.get("seller") or "") if isinstance(r, dict) else ""
            if not other or other == key or other not in by or r.get("state") != "product" or asked_and_sold.compare(q, str(r.get("name") or ""), r.get("variants"))[0] or not _surely(q, str(r.get("name") or "")) or price_clerk._best(q, [r]) is None:
                continue
            asked = pe._shop_price(r, 1)
            if not asked or asked[1] > 1.3 * asked[0]:  # a listing of many things from NT$1: what this one costs is not known
                continue
            qty = cost / (pe._price_ntd(q) or 1.0) if cost else 1.0
            saves = by[key]["delivery_ntd"] + cost - asked[0] * qty
            if saves > 5 and (best is None or saves > best["saves_ntd"]):
                best = {"part": _named(q), "shop": by[other]["shop"], "name": by[other]["name"], "ntd": asked[0], "link": r.get("url"), "saves_ntd": round(saves)}
        if best:
            elsewhere.append(best)
    parts = sum(r["parts_ntd"] for r in by.values()) + loose["parts_ntd"]
    if sent:
        for r in by.values():
            r.update(delivery_ntd=0.0, said=True)
    delivery = sum(r["delivery_ntd"] for r in by.values()) + sum((pe._price_ntd(q) or 0.0) * float(q.get("qty") or 1) for q in sent)
    total = round(parts + delivery)
    return {"sellers": sorted(({"shop": r["shop"], "name": r["name"], "parts": r["parts"], "parts_ntd": round(r["parts_ntd"]), "delivery_ntd": round(r["delivery_ntd"]), "estimated": not r["said"], "at_least": r["shop"] in MARKETS and not r["name"] and r["parts"] > 1 and not sent} for r in by.values()), key=lambda r: (-r["parts"], -r["parts_ntd"])),
            "no_shop": {"parts": loose["parts"], "parts_ntd": round(loose["parts_ntd"])}, "parts_ntd": round(parts), "delivery_ntd": round(delivery), "delivery_estimated": sum(1 for r in by.values() if not r["said"]),
            "total_ntd": total, "budget_ntd": budget, "over_ntd": max(0, round(total - budget)) if budget else None, "elsewhere": elsewhere, "basis": BASIS}
