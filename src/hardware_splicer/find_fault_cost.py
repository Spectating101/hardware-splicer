"""What it costs to mend a thing: offers for the part from a shop's own search, beside what the whole thing sells for used, and whether mending is worth it.

The agent gave words to look for, no price. HS asks the shop and shows each offer with its page, because words find wrong things too: which of them is the part is for the person to see.
The word "not worth it" needs offers on both sides. The hours are shown and not turned into money here.
"""
from __future__ import annotations

import time
from statistics import median
from typing import Any, Callable

from . import price_evidence

DELIVERY_NTD = 60      # a parcel of one seller in Taiwan, about
SHOP, MOST = "ruten", 6
Search = Callable[[str, str, int], list[dict[str, Any]]]


def _offers(words: list[str], search: Search) -> tuple[list[dict[str, Any]], bool]:
    """(offers with a price and a page, whether the shop answered at all)."""
    answered = False
    for w in words[:3]:
        try:
            rows = search(SHOP, w, MOST)
            answered = True
        except Exception:  # noqa: BLE001 - a shop that does not answer is no offer
            continue
        got = [{"name": str(r.get("name") or "")[:140], "ntd": [float(x) for x in r["ntd"]], "url": r["url"], "words": w} for r in rows if r.get("ntd") and r.get("url") and r.get("state") == "product"]
        if got:
            return got[:MOST], True
    return [], answered


def of(fault: dict[str, Any], whole: dict[str, Any], search: Search | None = None) -> dict[str, Any]:
    """{part, whole: offers, part_ntd, whole_ntd, worth: yes | hardly | no | not known, says}."""
    search = search or price_evidence.search
    mend = fault.get("mend") or {}
    buy = mend.get("buy")
    part, reached = _offers(buy.get("words") or [], search) if buy else ([], True)
    used, _ = _offers(whole.get("words") or [], search)
    middle = lambda rows: round(median(r["ntd"][0] for r in rows)) if rows else None  # noqa: E731
    part_ntd, whole_ntd = 0 if not buy else (middle(part) + DELIVERY_NTD if part else None), middle(used)
    minutes = mend.get("minutes")
    took = f" and about {round(minutes)} minutes" if minutes else ""
    if part_ntd is None:
        worth, says = "not known", f"HS does not look for {buy['what']} before it has seen the label of yours: add a photograph of it." if not buy.get("words") else f"HS found no offer for {buy['what']}{'' if reached else ', the shop did not answer'}, so it cannot say whether mending pays."
    elif not buy:
        worth, says = "yes", f"Nothing has to be bought. It takes{took[4:] if took else ' only time'}."
    elif whole_ntd is None:
        worth, says = "not known", f"The part is about NT${part_ntd:,} with delivery{took}. HS found nobody selling the whole thing used, so it cannot say whether that pays."
    else:
        share = part_ntd / max(whole_ntd, 1)
        worth = "yes" if share <= 0.5 else "hardly" if share < 1 else "no"
        says = f"The part is about NT${part_ntd:,} with delivery{took}; the whole thing sells used for about NT${whole_ntd:,}. " + {"yes": "Mending it is worth it.", "hardly": "That is hardly worth it, unless you keep it for its own sake.", "no": "It is not worth it: a used one costs no more than the part."}[worth]
    return {"part": part, "whole": used, "buy": buy["what"] if buy else None, "part_ntd": part_ntd, "whole_ntd": whole_ntd, "minutes": minutes, "worth": worth, "says": says, "seen_on": time.strftime("%Y-%m-%d"), "note": "The middle price of what the shop's search gave for these words. Look at each page: a search finds wrong things too."}
