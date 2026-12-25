"""What it costs to mend a thing: offers for the part from a shop's own search, beside what the whole thing sells for used, and whether mending is worth it.

The agent gave words to look for, no price. A shop's search answers "used Galaxy S5" with a phone eight years younger, so an offer counts only if it names the person's own model, or, for a
part that is no maker's own, the numbers that were asked for; the rest is not shown. Where a workshop takes over, its work is not in the sum and HS says so. "Not worth it" needs offers on
both sides. The hours are shown and not turned into money here.
"""
from __future__ import annotations

import re
import time
from statistics import median
from typing import Any, Callable

from . import device_names, price_evidence

DELIVERY_NTD = 60      # a parcel of one seller in Taiwan, about
SHOP, MOST = "ruten", 10
FITS = "適用"           # "fits": how shops write that a thing is made for another one, not that one itself
_UNIT = re.compile(r"\d+(?:\.\d+)?(?:V|A|W|G|MM|CM|M|MAH|GB|TB|MB|HZ|吋|入|件|組|顆)?")
Search = Callable[[str, str, int], list[dict[str, Any]]]


def codes(text: str) -> list[str]:
    """The numbers in a name that say which model it is: S5, E5-521, 18650, not 3.6V and not 5G."""
    out = []
    for w in re.findall(r"[A-Za-z0-9][A-Za-z0-9.\-]*", str(text)):
        bare = w.strip(".-").upper()
        if re.search(r"\d", bare) and len(bare) >= 2 and (re.fullmatch(r"\d{4,}", bare) or not _UNIT.fullmatch(bare)):
            out.append(bare)
    return list(dict.fromkeys(out))


def names_one(text: str, wanted: list[str]) -> bool:
    """Whether one of the numbers stands in a text by itself: S5 in "Galaxy S5 G900", not in "S50"."""
    flat = str(text).upper()
    return any(re.search(rf"(?<![A-Z0-9]){r'[\s\-]?'.join(map(re.escape, re.split(r'[-.]', c)))}(?![A-Z0-9])", flat) for c in wanted)


def for_model(text: str, model: str) -> bool:
    """Whether an offer names the person's own model. A short number such as S5 is used by several makers, so there the maker has to stand in it too."""
    mine = codes(model)
    if not names_one(text, mine):
        return False
    if names_one(text, [c for c in mine if len(re.sub(r"\W", "", c)) >= 4]):
        return True
    makers = [rx for rx, _, _ in device_names._patterns()["makers"].values() if rx.search(device_names.flat(model))]
    return not makers or any(rx.search(device_names.flat(text)) for rx in makers)


def _offers(words: list[str], search: Search, counts: Callable[[str, str], bool]) -> tuple[list[dict[str, Any]], bool]:
    """(offers that count, with price and page; whether the shop answered at all)."""
    answered, out = False, {}
    for w in words[:3]:
        try:
            rows = search(SHOP, w, MOST)
            answered = True
        except Exception:  # noqa: BLE001 - a shop that does not answer is no offer
            continue
        for r in rows:
            name = str(r.get("name") or "")
            if r.get("ntd") and r.get("url") and r.get("state") == "product" and counts(name, w):
                out.setdefault(r["url"], {"name": name[:140], "ntd": [float(x) for x in r["ntd"]], "url": r["url"], "words": w})
    return list(out.values())[:6], answered


def of(fault: dict[str, Any], whole: dict[str, Any], model: str = "", search: Search | None = None) -> dict[str, Any]:
    """{part, whole: offers, part_ntd, whole_ntd, worth: yes | hardly | no | not known, says}. ``model``: the thing's own name, as the person or its label gives it."""
    search = search or price_evidence.search
    mend, mine = fault.get("mend") or {}, codes(model)
    buy, shop = mend.get("buy"), mend.get("skill") == "workshop"
    cell = mend.get("danger") in ("battery cell", "swollen battery", "leaking battery")  # the wrong cell burns: whoever fits it brings it
    part, reached = _offers(buy.get("words") or [], search, lambda name, w: for_model(name, model) or bool(codes(w)) and not set(codes(w)) & set(mine) and all(names_one(name, [c]) for c in codes(w))) if buy and not cell else ([], True)
    used, _ = _offers(whole.get("words") or [], search, lambda name, _w: for_model(name, model) and FITS not in name) if mine else ([], True)
    middle = lambda rows: round(median(r["ntd"][0] for r in rows)) if rows else None  # noqa: E731
    part_ntd, whole_ntd = 0 if not buy else (middle(part) + DELIVERY_NTD if part else None), middle(used)
    minutes = mend.get("minutes")
    took = f" and about {round(minutes)} minutes" if minutes and not shop else ""
    one = f"a used one that names your model sells for about NT${whole_ntd:,}" if whole_ntd is not None else ""
    if shop:
        worth = "no" if part_ntd and whole_ntd is not None and part_ntd >= whole_ntd else "not known"
        says = "This is a workshop's work: ask what it takes before you say yes" + (f"; the part alone is about NT${part_ntd:,} with delivery" if part_ntd else "") + (f", and {one}" if one else "") + "." + (" It is not worth it: a used one costs no more than the part alone." if worth == "no" else "")
    elif part_ntd is None:
        worth, says = "not known", f"HS does not look for {buy['what']} before it has seen the label of yours: add a photograph of it." if not buy.get("words") else f"HS found no offer that is surely for yours ({buy['what']}){'' if reached else '; the shop did not answer'}, so it cannot say whether mending pays."
    elif not buy:
        worth, says = "yes", f"Nothing has to be bought. It takes{took[4:] if took else ' only time'}."
    elif whole_ntd is None:
        worth, says = "not known", f"The part is about NT${part_ntd:,} with delivery{took}. HS found nobody who sells a used one of your model, so it cannot say whether that pays."
    else:
        share = part_ntd / max(whole_ntd, 1)
        worth = "yes" if share <= 0.5 else "hardly" if share < 1 else "no"
        says = f"The part is about NT${part_ntd:,} with delivery{took}; {one}. " + {"yes": "Mending it is worth it.", "hardly": "That is hardly worth it, unless you keep it for its own sake.", "no": "It is not worth it: a used one costs no more than the part."}[worth]
    return {"part": part, "whole": used, "buy": buy["what"] if buy else None, "part_ntd": part_ntd, "whole_ntd": whole_ntd, "minutes": minutes, "shop": shop, "worth": worth, "says": says, "seen_on": time.strftime("%Y-%m-%d"),
            "note": "The middle price of the offers that name your model or the numbers asked for. Look at each page before you buy."}


def carried(value: Any) -> dict[str, Any] | None:
    """What goes along with a thing into a new project: {worth, shop, mend_ntd, used_ntd, seen_on, used: [{name, ntd, url}], says}. Fields only, each held to its form, and the sentence is made here
    out of them, so that nothing but figures can come in from outside. None where there is no figure for mending."""
    if not isinstance(value, dict):
        return None
    number = lambda x: float(x) if isinstance(x, (int, float)) and not isinstance(x, bool) and 0 <= x < 1e7 else None  # noqa: E731
    mend, used = number(value.get("mend_ntd", value.get("part_ntd"))), number(value.get("used_ntd", value.get("whole_ntd")))
    day = str(value.get("seen_on") or "")
    if mend is None or value.get("worth") not in ("yes", "hardly", "no", "not known") or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", day):
        return None
    offers = [{"name": str(o.get("name") or "")[:140], "ntd": n, "url": str(o["url"])} for o in (value.get("used") or value.get("whole") or [])[:3] if isinstance(o, dict) and re.match(r"https?://[^\s\"'<>]{4,300}\Z", str(o.get("url") or ""))
              and (n := number(o["ntd"][0] if isinstance(o.get("ntd"), list) and o["ntd"] else o.get("ntd"))) is not None]
    shop = value.get("shop") is True
    cost = f"The part to mend it costs about NT${mend:,.0f}, a workshop's work not counted" if shop else "Mending it needs no part" if mend == 0 else f"Mending it costs about NT${mend:,.0f}"
    says = f"{cost}; a used one that works sells for about NT${used:,.0f}" + {"yes": ", so mending it is worth it.", "hardly": ", so mending it is hardly worth it.", "no": ", so mending it is not worth it."}.get(value["worth"], ".") if used is not None else f"{cost}; what a used one sells for is not known."
    return {"worth": value["worth"], "shop": shop, "mend_ntd": mend, "used_ntd": used, "seen_on": day, "used": offers, "says": says}


def brings(mending: dict[str, Any] | None) -> dict[str, Any] | None:
    """What a thing would bring instead of being taken apart, as ``worth_case`` lists it: {ntd, where, on, says}. Mended and sold it brings what a used one does, less the part; None where that is
    not known or nothing is left."""
    got = carried(mending)
    if not got or got["shop"] or got["used_ntd"] is None or got["used_ntd"] <= got["mend_ntd"]:
        return None
    return {"ntd": round(got["used_ntd"] - got["mend_ntd"]), "where": "a shop's own search", "on": got["seen_on"], "says": f"mended it would sell for about NT${got['used_ntd']:,.0f}" + (f", less NT${got['mend_ntd']:,.0f} for the part" if got["mend_ntd"] else "")}
