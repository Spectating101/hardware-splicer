"""What a thing is worth: what one costs, what a finished one fetches, who asked for it, what is left, and one verdict by rule.

HS said what a design costs and never whether it is worth making. ``reckon`` answers from fields and asks no model. Every figure rests on a page and a day, and
is ``seen`` (HS opened the page), ``told`` (whoever wrote it gives page and day, HS could not look) or an ``estimate``. What names no page and no day carries nothing;
it is listed under ``left_out`` with the reason. Sums are ranges. A verdict is given only where it holds over the whole range, else the answer is that not enough is known
and which one thing to find out. What a design says of itself can make the answer stricter and never kinder: an asking price is no sale, an offer is no buyer, one buyer is no
market, and "build it to sell" needs a sale or an open request that HS has seen itself.

Nothing here is a promise of a sale, and what the law asks is put as a question.
"""
from __future__ import annotations

import datetime as dt
import math
import re
import unicodedata
from typing import Any

from . import price_evidence as pe
from .whole_bill import FROM_ABROAD_NTD, HERE, PARCEL_NTD

SCHEMA = "hs.worth.v1"
SEEN, TOLD, ESTIMATE = "seen", "told", "estimate"
ROUGH = 0.25          # an estimate counts a quarter to either side
TIE = 4 / 3           # up to a third dearer is a tie, and a tie goes to buying: a rough count comes out low, and building takes hours and can fail (``work_brief.FIRST``)
OLD_DAYS, DEAD_DAYS, REQUEST_DAYS = 60, 180, 365
BATCH = 10
MARKET = {"people": 3, "pages": 2}  # fewer than this is somebody, not a market
# Hourly minimum wage in Taiwan, the yardstick where the person has set no rate of their own. https://www.mol.gov.tw/1607/1632/1633/102791/
WAGES = (("2026-01-01", 196), ("2027-01-01", 205))
WAGE_PAGE, WAGE_SEEN = "https://www.mol.gov.tw/1607/1632/1633/102791/", "2026-12-26"
WORDS = {"build_to_sell": "Build it to sell", "build_for_yourself": "Build it for yourself", "buy": "Buy it finished", "mend": "Mend it", "sell_parts": "Sell it as it is, or its parts", "do_not": "Do not", "not_known": "Not enough is known"}
BOUNDARY = "Reckoned from the prices, hours and requests listed, on their days. Not a promise that anybody buys, and no advice on law or tax."

Range = list[float]


def number(value: Any, least: float = 0.0) -> float | None:
    return float(value) if isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value) and least <= value < 1e9 else None


def span(value: Any) -> Range | None:
    """[low, high] of a figure or of a pair."""
    if (one := number(value)) is not None:
        return [one, one]
    if isinstance(value, (list, tuple)) and len(value) == 2 and all(number(v) is not None for v in value):
        return [float(min(value)), float(max(value))]
    return None


def _rows(value: Any) -> list[dict[str, Any]]:
    return [x for x in value if isinstance(x, dict)][:40] if isinstance(value, list) else []


def _text(value: Any, most: int = 300) -> str:
    return " ".join(str(value or "").split())[:most]


def _plus(a: Range, b: Range) -> Range:
    return [a[0] + b[0], a[1] + b[1]]


def _mid(a: Range) -> float:
    return (a[0] + a[1]) / 2


def _ints(a: Range | None) -> list[int] | None:
    return None if a is None else [round(a[0]), round(a[1])]


def ntd(a: float | Range) -> str:
    low, high = (a, a) if isinstance(a, (int, float)) else a
    show = lambda v: f"{'-' if round(v) < 0 else ''}NT${abs(round(v)):,}"  # noqa: E731
    return show(low) if round(low) == round(high) else f"{show(low)} to {abs(round(high)):,}" if round(low) >= 0 else f"{show(low)} to {show(high)}"


def hours_say(a: Range) -> str:
    low, high = (f"{v:.1f}".removesuffix(".0") for v in a)
    return f"{low} hours" if low == high else f"{low} to {high} hours"


def worst(kinds: Any) -> str:
    """What a sum rests on is what its weakest figure rests on."""
    return max(kinds, key=(SEEN, TOLD, ESTIMATE).index, default=TOLD)


def _day(value: Any) -> dt.date | None:
    try:
        return dt.date.fromisoformat(str(value or "")[:10])
    except ValueError:
        return None


def flat(text: Any) -> str:
    """For finding words on a page: one width, no spaces, small letters."""
    return re.sub(r"\s+", "", unicodedata.normalize("NFKC", str(text or ""))).lower()


def quoted(x: dict[str, Any], pages: dict[str, Any]) -> bool | None:
    """Whether the words quoted from a page stand on it: None where HS has not read the page or nothing is quoted."""
    words, page = flat(x.get("quote")), pages.get(str(x.get("source") or "")) or {}
    return page["quotes"][words] if len(words) >= 4 and words in (page.get("quotes") or {}) else None


def many(value: Any, x: dict[str, Any], stands: bool | None) -> int:
    """How many people a page speaks for: more than one only where HS saw the number in the words quoted from it."""
    n = int(number(value) or 1)
    return n if n > 1 and stands and str(n) in re.findall(r"\d+", unicodedata.normalize("NFKC", str(x.get("quote"))).replace(",", "")) else 1


# ------------------------------------------------------------------------------------------------- a find, held to its page

def _variant(x: dict[str, Any], record: dict[str, Any], price: float) -> str:
    """Why a price does not stand for this product on a page that sells several; "" where it does."""
    asked = record.get("ntd")
    if not asked or asked[1] <= 1.3 * asked[0]:
        return ""
    wanted, kinds = flat(x.get("variant")), record.get("variants") or []
    if not wanted:
        return f"its page sells several things, from {ntd(asked[0])} to {ntd(asked[1])}, and nobody says which one this is"
    if not kinds:
        return ""
    mine = [v for v in kinds if wanted in flat(v.get("name"))]
    if not mine:
        return f"its page has nothing called \"{_text(x.get('variant'), 60)}\""
    if not any(abs(v["ntd"] - price) <= max(pe.MARGIN * v["ntd"], pe.SMALL_NTD) for v in mine):
        return f"\"{_text(mine[0]['name'], 60)}\" costs {ntd(mine[0]['ntd'])} there, not {ntd(price)}"
    return ""


def page_price(got: dict[str, Any]) -> float | None:
    """The one price on a page that ``price_evidence`` found to be another than the one written down. None where the page has several, or the thing itself is in doubt."""
    asked = got.get("shop_ntd")
    return float(asked[0]) if got["state"] == pe.WRONG and got.get("there") == "product" and got["why"].startswith("the price is") and asked and asked[0] == asked[1] else None


def finding(x: dict[str, Any], answers: dict[str, Any], checks: dict[str, Any], pages: dict[str, Any], today: dt.date) -> dict[str, Any]:
    """One product or thing somebody found at a price. ``counts`` is False, with ``why``, where it may not carry a figure."""
    price, link = number(x.get("unit_price_ntd"), 0.01), pe.link_of(x)
    got, record = pe.judge(x, answers, checks), pe.record_of(x, answers, checks) or {}
    doubt = ""
    if got["state"] == pe.WRONG and got.get("there") == "product" and got["why"].startswith("the link is for"):  # those words were made for parts; a finished thing has its page's own name shown instead, and HS vouches for nothing
        doubt, got = got["why"], pe.judge({**x, "item": record.get("name")}, answers, checks)
    was, price = price, page_price(got) or price  # the page's own figure, where the one written down is another
    if price != was:
        got = pe.judge({**x, "item": record.get("name") if doubt else x.get("item"), "unit_price_ntd": price}, answers, checks)
    seen = got["state"] != pe.WRONG and got.get("there") == "product" and bool(got.get("shop_ntd"))
    on = str(got.get("seen") or "")[:10] if seen else str(x.get("on") or "")[:10]
    lacks, does = _text(x.get("lacks")), x.get("does")
    out: dict[str, Any] = {"item": _text(x.get("item"), 160) or "a product", "ntd": price, "link": got["link"], "on": on or None, "basis": SEEN if seen and not doubt else TOLD, "page_name": _text(record.get("name"), 160) if seen else "", "condition": x["condition"] if x.get("condition") in ("new", "used") else None,
                           "price_is": "sold" if x.get("price_is") == "sold" else "asked", "does": "all" if does == "all" or does == "part" and not lacks else does if does in ("part", "none") else None, "more": _text(x.get("more")), "lacks": lacks,
                           "variant": _text(x.get("variant"), 80), "sold": 0, "counts": False, "why": ""}
    out["where"] = x["where"] if x.get("where") in ("TW", "abroad") else "TW" if link and (pe.shop_of(link) in HERE or pe.shop_of(link).endswith(".tw") or pe.shop_of(link).startswith("tw.")) else "abroad"
    brings = record.get("delivery_ntd") if record.get("delivery_ntd") is not None else number(x.get("delivery_ntd"))
    out["delivery_ntd"], out["delivery_said"] = (brings, True) if brings is not None else (PARCEL_NTD if out["where"] == "TW" else FROM_ABROAD_NTD, False)
    day = _day(on)
    out["why"] = ("nobody gives its price" if price is None else "it has no page" if link is None else got["why"] if got["state"] == pe.WRONG
                  else "no day is given on which the price was seen" if day is None else "its day has not come yet" if day > today else f"its price is of {on}, which is too long ago" if (today - day).days > DEAD_DAYS
                  else _variant(x, record, price))
    if out["why"]:
        return out
    beside = [finding({**w, "does": "all"}, answers, checks, pages, today) for w in _rows(x.get("with"))]  # what it needs beside it to do the job is part of its price
    if bad := next((w for w in beside if not w["counts"]), None):
        return out | {"why": f"what it needs beside it, {bad['item']}, carries no price: {bad['why']}"}
    stands, there = quoted(x, pages), int(number(record.get("sold")) or 0) if seen else 0
    if beside:  # what sold is the first of them; nobody was seen buying the set
        out["price_is"], out["note"], there = "asked", f"{there} of the first were sold, none as a set" if there else "", 0
    elif there:  # the shop's own count, read by HS
        out["price_is"] = "sold"
    elif out["price_is"] == "sold" and stands is not True:  # what a seller asks is not what anybody paid
        out["price_is"], out["note"] = "asked", "said to have sold, " + ("but its page does not say so" if stands is False else "but HS has not seen the words for it on its page")
    if doubt:
        out["doubt"] = True
    if was and price != was:
        out["note"] = "; ".join(filter(None, [out.get("note"), f"{ntd(was)} was written down, the page says {ntd(price)}"]))
    out["sold"], out["quote"] = there or (many(x.get("sold"), x, stands) if out["price_is"] == "sold" else 0), _text(x.get("quote"), 120) if stands else ""
    if (today - day).days > OLD_DAYS:
        out["old"] = True
    return out | {"counts": True, "with": [{k: w[k] for k in ("item", "ntd", "door_ntd", "link", "on", "basis")} for w in beside], "basis": worst([out["basis"], *(w["basis"] for w in beside)]), "door_ntd": round(price + out["delivery_ntd"] + sum(w["door_ntd"] for w in beside))}


def fetches(rows: list[dict[str, Any]]) -> dict[str, Any]:
    """What a finished one fetches. Its buyer pays our parcel as well, so ours can ask what the others cost at the door, less that parcel; and no more than the cheapest new one."""
    whole = [r for r in rows if r["counts"] and r["does"] == "all"]
    mine = lambda r: max(0.0, r["door_ntd"] - PARCEL_NTD)  # noqa: E731
    new, sold = [mine(r) for r in whole if r["condition"] != "used"], [r for r in whole if r["price_is"] == "sold"]
    top = min(new) if new else max(map(mine, whole), default=None)
    out = {"ntd": None, "at_most": not sold, "sold": sum(r["sold"] for r in sold), "seen_sold": any(r["basis"] == SEEN for r in sold), "from": whole, "part": [r for r in rows if r["counts"] and r["does"] == "part"],
           "buy": min(whole, key=lambda r: r["door_ntd"], default=None)}
    return out if top is None else out | {"ntd": [min(top, *(mine(r) for r in sold or whole)), top]}


# --------------------------------------------------------------------------------------------------------- who wants it

def wanted(rows: Any, finds: list[dict[str, Any]], looked: Any, pages: dict[str, Any], today: dt.date) -> dict[str, Any]:
    """The signs that somebody wants it: people who ask, things like it that sold, waiting lists. A listing nobody bought is somebody who offers it."""
    out: dict[str, Any] = {"signs": [], "looked": [_text(w, 120) for w in looked if _text(w)][:12] if isinstance(looked, list) else [], "left_out": []}
    known: set[str] = set()
    for x in _rows(rows):
        link, day, kind, stands = pe.link_of(x), _day(x.get("on")), x.get("is"), quoted(x, pages)
        r = {"says": _text(x.get("says")), "link": link, "on": str(day) if day else None, "is": kind, "basis": SEEN if stands else TOLD, "people": many(x.get("people"), x, stands), "quote": _text(x.get("quote"), 120) if stands else "", "pays_ntd": number(x.get("pays_ntd"), 0.01), "rivals": int(number(x.get("rivals")) or 0),
             "does": x.get("does") if x.get("does") in ("all", "part") else "part", "where": "abroad" if x.get("where") == "abroad" else "TW", "open": x["open"] if isinstance(x.get("open"), bool) else None}
        why = ("it has no page" if link is None else "no day is given" if day is None or day > today else "that is somebody who offers it, not somebody who wants it" if kind in ("listing", "offer") else "it does not say whether that is a request, a sale or a waiting list" if kind not in ("request", "sold", "waiting")
               else "its page does not say what is quoted from it" if stands is False else "it is the same page again" if link in known else f"it is of {day}, more than a year ago" if (today - day).days > REQUEST_DAYS else "")
        if why:
            out["left_out"].append({"item": r["says"] or link or "a sign", "why": why, "link": link})
            continue
        known.add(link)
        out["signs"].append(r)
    out["signs"] += [{"says": f"{f['sold']} sold: {f['item']}", "link": f["link"], "on": f["on"], "is": "sold", "basis": f["basis"], "people": f["sold"], "pays_ntd": f["ntd"], "rivals": 0, "does": f["does"], "where": f["where"], "open": None}
                     for f in finds if f["counts"] and f["price_is"] == "sold" and f["does"] in ("all", "part") and f["link"] not in known]
    here = [s for s in out["signs"] if s["does"] == "all" and s["where"] == "TW"]
    read = [s for s in here if s["basis"] == SEEN]  # a market is made of pages HS has read, not of what is told
    people, sources = sum(s["people"] for s in here), len({s["link"] for s in here})
    level = "market" if sum(s["people"] for s in read) >= MARKET["people"] and len({s["link"] for s in read}) >= MARKET["pages"] else "some" if here else "near" if out["signs"] else "none" if out["looked"] else "not_looked"
    offers = [s for s in out["signs"] if s["is"] == "request" and s["pays_ntd"] and s["does"] == "all"]
    return out | {"level": level, "people": people, "pages": sources, "offers": offers, "customer": max((s for s in offers if s["open"] and s["basis"] == SEEN), key=lambda s: s["pays_ntd"], default=None),
                  "says": {"market": f"{people} people on {sources} pages asked for one or bought one", "some": f"{people} {'person' if people == 1 else 'people'} asked for one or bought one: that is somebody, not yet a market", "near": "Signs only for things like it, or from abroad",
                           "none": "No sign that anybody wants it was found", "not_looked": "Nobody has looked whether anybody wants it"}[level]}


# -------------------------------------------------------------------------------------------------------- what one costs

def costs(lines: list[dict[str, Any]], delivery: dict[str, Any], said: dict[str, Any], tools: list[dict[str, Any]], own: list[dict[str, Any]], listed: dict[str, Any] | None = None) -> dict[str, Any]:
    """Money out of the hand for one, and for each of ten. ``lines``: {name, qty, ntd, now, basis, own, thing, link, on}, ``now`` where the page asks another price today; ``delivery``: {ntd, more, estimated, open: why
    more parcels may come}. ``listed``: {ntd, delivery} the sum that the other pages show of the same list; it is the figure shown here too (``point``), and the range lies round it."""
    lasts = {flat(k): v for k, v in (said.get("lasts") or {}).items() if number(v, 1)} if isinstance(said.get("lasts"), dict) else {}
    once = {flat(t.get("line")) for t in _rows(said.get("tools")) if t.get("line")}
    is_tool = lambda q: any(o and o in flat(q["name"]) for o in once)  # noqa: E731
    wide = lambda ntd_, basis: [ntd_ * (1 - ROUGH), ntd_ * (1 + ROUGH)] if basis == ESTIMATE else [ntd_, ntd_]  # noqa: E731
    bought = [q for q in lines if not q["own"]]
    priced = [q for q in bought if q["ntd"] is not None]
    parts, ten, tool = [0.0, 0.0], [0.0, 0.0], [0.0, 0.0]
    for q in priced:
        one = wide(q["ntd"] * q["qty"], q["basis"])
        if q.get("now") is not None:
            one = [min(one[0], q["now"] * q["qty"]), max(one[1], q["now"] * q["qty"])]
        if is_tool(q):
            tool = _plus(tool, one)
            continue
        parts = _plus(parts, one)
        serves = next((v for k, v in lasts.items() if k and k in flat(q["name"])), 1)  # a pack that lasts for more than one is the word of the design: only the low end takes it
        ten = _plus(ten, [one[0] * math.ceil(BATCH / serves), one[1] * BATCH])
    besides = sum(t["ntd"] for t in tools if t["counts"])  # tools that are on no list
    tool = _plus(tool, [besides, besides])
    sent = wide(delivery["ntd"], ESTIMATE if delivery.get("estimated") else SEEN)
    sent[1] = max(sent[1], delivery.get("more") or 0.0)
    again = [0.0, 0.0]
    for o in own:
        again = _plus(again, [v * (BATCH - 1) for v in o["brings"]] if o["brings"] else [0.0, 0.0])
    unpriced = [q["name"] for q in bought if q["ntd"] is None] + [t["item"] for t in tools if not t["counts"]]
    missing = [o["thing"] for o in own if not o["brings"]]
    known = bool(lines)
    more = _text(delivery.get("open"))
    one = _plus(_plus(parts, sent), tool) if known else None
    point = None if one is None else _mid(one) if not listed else listed["ntd"] + besides + (0.0 if listed["delivery"] else delivery["ntd"])
    if point is not None:
        one = [min(one[0], point), max(one[1], point)]
    return {"point": point, "listed": listed, "besides": besides, "parts": parts, "delivery": sent, "delivery_estimated": bool(delivery.get("estimated")), "delivery_open": more, "tools": tool, "one": one, "each_of_ten": [v / BATCH for v in _plus(_plus(_plus(ten, sent), tool), again)] if known else None,
            "own": own, "unpriced": unpriced, "again_unknown": missing, "at_least": bool(unpriced or more), "ten_at_least": bool(unpriced or missing or more), "estimated_ntd": round(sum(q["ntd"] * q["qty"] for q in priced if q["basis"] == ESTIMATE)),
            "once": [q["name"] for q in priced if is_tool(q)] + [t["item"] for t in tools], "from": lines}


def work(said: Any, steps: list[str]) -> dict[str, Any]:
    """Hours for the first and for each later one, from the steps, by the word of whoever wrote them."""
    said = said if isinstance(said, dict) else {}
    rows = [{"step": _text(x.get("step"), 160), "first": first, "again": span(x.get("again")) or first} for x in _rows(said.get("steps")) if (first := span(x.get("first")))]
    named = [flat(r["step"]) for r in rows]
    untimed = [s for n, s in enumerate(steps, 1) if str(n) not in named and not any(flat(s) in x or x in flat(s) for x in named if len(x) > 2)]
    first = again = None
    for r in rows:
        first, again = _plus(first or [0, 0], r["first"]), _plus(again or [0, 0], r["again"])
    return {"first": first, "again": again, "each_of_ten": [(first[i] + (BATCH - 1) * again[i]) / BATCH for i in (0, 1)] if first else None, "by": _text(said.get("by"), 80) or "whoever designed it", "why": _text(said.get("why")), "steps": rows, "untimed": untimed if rows else steps, "at_least": bool(rows and untimed)}


# ---------------------------------------------------------------------------------------------------------- what is left

def share_of(fee: Any, today: dt.date) -> dict[str, Any]:
    fee = fee if isinstance(fee, dict) else {}
    part, day, link = number(fee.get("share")), _day(fee.get("on")), pe.link_of(fee)
    ok = part is not None and part < 1 and link is not None and day is not None and day <= today
    return {"share": part if ok else None, "where": _text(fee.get("where"), 60), "link": link, "on": str(day) if day else None}


def left(price: Range | None, cost: Range | None, hours: Range | None, share: float, yard: float, unsure: bool) -> dict[str, Any]:
    """``pays``: yes, no or open. ``unsure``: something of it is only a bound, which can show that it does not pay and never that it does."""
    if price is None or cost is None:
        return {"ntd": None, "an_hour": None, "pays": "open"}
    rest = [price[0] * (1 - share) - cost[1], price[1] * (1 - share) - cost[0]]
    if rest[1] <= 0:
        return {"ntd": rest, "an_hour": None, "pays": "no"}
    if not hours or hours[0] <= 0:
        return {"ntd": rest, "an_hour": None, "pays": "open"}
    each = [rest[0] / (hours[1] if rest[0] > 0 else hours[0]), rest[1] / hours[0]]
    return {"ntd": rest, "an_hour": each, "pays": "no" if each[1] < yard else "yes" if each[0] >= yard and not unsure else "open"}


def moves(price: Range | None, cost: dict[str, Any], hours: Range | None, share: float, yard: float) -> dict[str, Any] | None:
    """Which one figure changes most what is left on each of ten. A figure without a range of its own is tried a fifth to either side."""
    if price is None or cost["each_of_ten"] is None:
        return None
    rest = lambda p, c, h: p * (1 - share) - c - h * yard  # noqa: E731
    base = {"p": _mid(price), "c": _mid(cost["each_of_ten"]), "h": _mid(hours) if hours else 0.0}
    names = {"p": ("what a finished one fetches", price), "c": ("what each costs in parts and delivery", cost["each_of_ten"]), "h": ("the hours", hours)}
    out = []
    for key, (name, own) in names.items():
        if own:
            to = own if own[1] - own[0] > 0.02 * own[1] else [0.8 * own[0], 1.2 * own[1]]
            ends = sorted(rest(**{**base, key: v}) for v in to)
            out.append({"figure": name, "is": key, "from": to, "tried": to is not own, "left": ends, "swing": ends[1] - ends[0]})
    return max(out, key=lambda r: r["swing"])


# ------------------------------------------------------------------------------------------------------------ what stands in the way

_LAW = "https://law.moj.gov.tw/LawClass/LawAll.aspx?pcode="
WAY = {"radio": ("Does a product with this radio need approval before it may be sold?", "The NCC, or whoever holds the approval of the module.", _LAW + "K0060137"),
       "mains": ("It meets mains voltage. Must it be inspected before it may be sold, and who may connect it?", "The BSMI, and a licensed electrician.", _LAW + "J0100001"),
       "battery": ("It holds a battery. Whose approved pack is it, and what is asked of a product with one inside?", "The BSMI, and the maker of the pack.", _LAW + "J0100001"),
       "child": ("It is for children. Which toy rules does it fall under?", "The BSMI.", _LAW + "J0100001"),
       "food": ("It touches food or drink. Which of its materials may do that?", "The maker of each material, and the TFDA.", None)}
ALWAYS = (("Who answers if it hurts somebody or something?", "A maker answers for what is sold to consumers. Ask what an insurance costs.", _LAW + "J0170001"),
          ("May you yourself earn money by making and selling this?", "Whoever gave your permit to stay or work, or your employer. In Taiwan: 1955.", None))


def in_the_way(said: Any) -> dict[str, Any]:
    said = said if isinstance(said, dict) else {}
    asks = [{"is": k, "ask": q, "whom": whom, "link": link} for k, (q, whom, link) in WAY.items() if said.get(k) is True]
    return {"ask": asks + [{"is": "always", "ask": q, "whom": whom, "link": link} for q, whom, link in ALWAYS], "unsaid": [k for k in ("radio", "mains", "battery") if not isinstance(said.get(k), bool)]}


# -------------------------------------------------------------------------------------------------------------- the verdict

def yardstick(rate: float | None, today: dt.date) -> dict[str, Any]:
    if rate:
        return {"ntd": rate, "says": "what you set for an hour", "link": None, "on": None}
    return {"ntd": next(w for d, w in reversed(WAGES) if d <= max(str(today), WAGES[0][0])), "says": "the minimum wage in Taiwan", "link": WAGE_PAGE, "on": WAGE_SEEN}


def _why(what: str, says: str, figure: Range | None, basis: str, rows: list[dict[str, Any]] = (), adds: str = "") -> dict[str, Any]:
    """A figure the verdict rests on: a name for it, the whole sentence, and its pages."""
    return {"what": what, "adds": adds, "says": says, "ntd": _ints(figure), "basis": basis, "from": [{"item": r["item"], "ntd": r["ntd"], "link": r["link"], "on": r["on"], "basis": r["basis"], **({"doubt": True} if r.get("doubt") else {})} for r in rows]}


def _sent(c: dict[str, Any]) -> str:
    """Whether the sum has the parcels in it. A list that names no shop has none, and says so."""
    return "without delivery" if c["delivery_open"] and c["delivery"][1] <= 0 else "with delivery"


def _cost_basis(c: dict[str, Any]) -> str:
    kinds = {q["basis"] for q in c["from"] if not q["own"] and q["ntd"]}
    return ESTIMATE if ESTIMATE in kinds and c["estimated_ntd"] > 0.2 * max(1, _mid(c["parts"])) else TOLD if TOLD in kinds else SEEN


HALF = "the finished ones that were found do only a part of it"


def _half(price: dict[str, Any]) -> str:
    return f", but one that does a part of it from {ntd(min(r['door_ntd'] for r in price['part']))} at the door: whether that is enough, you decide" if price["part"] else ""


def _upper(text: str) -> str:
    return text[:1].upper() + text[1:]


def _to_sell(c: dict[str, Any], price: dict[str, Any], want: dict[str, Any], one: dict[str, Any], ten: dict[str, Any]) -> tuple[str, str]:
    """(yes, no or open, the reason in a sentence) for making it to sell."""
    if want["customer"] and one["pays"] != "no":
        return ("yes", "Somebody asks for one now and offers more than it takes.") if one["pays"] == "yes" else ("open", "Somebody asks for one now; whether his price covers it is not sure.")
    if price["ntd"] is None and want["offers"]:
        return ("no", "What was offered for one does not cover it.") if one["pays"] == "no" else ("no", "It was asked for as a single piece, and nobody who asks for one now is known.") if not any(s["open"] for s in want["offers"]) else ("open", "HS has not seen that the request is still open.")
    if ten["pays"] == "no":
        return "no", "Even at the best price too little is left." if ten["ntd"][1] > 0 else "It costs more to make than it fetches."
    if ten["pays"] == "yes" and want["level"] == "market" and price["seen_sold"]:
        return "yes", "Finished ones sold at a price that covers parts, delivery and hours, and several people wanted one."
    lacks = [w for w in ((HALF if price["part"] else "no finished one was found") if price["ntd"] is None else "only asking prices were found" if price["at_most"] else "", {"none": "no sign that anybody wants one", "not_looked": "nobody has looked who wants one", "near": "signs only for things like it", "some": "too few who want one"}.get(want["level"], ""),
                         "" if ten["an_hour"] or price["ntd"] is None else "nobody has said how long it takes") if w]
    return "open", _upper("; ".join(lacks) or "the figures reach from too little to enough") + "."


def _next(c: dict[str, Any], price: dict[str, Any], want: dict[str, Any], hrs: dict[str, Any], fee: dict[str, Any], searched: bool, selling: bool) -> str:
    """The one thing to find out next: the first that is missing in the order in which it can change the answer."""
    if price["ntd"] is None and not searched and not want["offers"]:
        return "What a finished one costs: look for the thing itself, new and used, with page, price and delivery."
    if c["one"] is None:
        return "What it is made of: without a parts list nobody can say what it costs."
    if c["unpriced"]:
        return f"What {c['unpriced'][0]} costs" + (f", and {len(c['unpriced']) - 1} more without a price." if len(c["unpriced"]) > 1 else ".")
    if c["delivery_open"]:
        return f"What the parcels cost: {c['delivery_open']}."
    if hrs["first"] is None:
        return "How long it takes: the hours of each step, for the first and for a later one."
    if selling and _cost_basis(c) == ESTIMATE and not price["at_most"]:
        return f"What the guessed parts really cost: NT${c['estimated_ntd']:,} of the cost has no page."
    if not selling:
        return "Whether you need it often enough to spend the hours."
    if any(s["open"] for s in want["offers"]) and not want["customer"]:
        return "Whether the one who asks still waits: open his page, and get his yes and a deposit before you buy a part."
    if price["at_most"]:
        return "What somebody really paid for one: a listing that shows sales. So far there are only asking prices." if price["ntd"] else f"What anybody would pay: {HALF if price['part'] else 'no finished one was found'}, so ask three people who need it for a figure."
    if want["level"] != "market":
        return "Whether anybody else wants one: requests or sales on a second page."
    if fee["share"] is None:
        return "What the place where you would sell it keeps of the price."
    if c["again_unknown"]:
        return f"What another {c['again_unknown'][0]} costs: ten need ten of them."
    return "Whether the hours hold: build one and write down what each step took."


def _verdict(kind: str, says: str, because: list[dict[str, Any]], next_: str | None, sell: tuple[str, str] | None = None) -> dict[str, Any]:
    return {"is": kind, "title": WORDS[kind], "says": says, "because": because, "next": next_, "sell": {"is": sell[0], "says": sell[1]} if sell else None}


def _made(said: dict[str, Any], c: dict[str, Any], price: dict[str, Any], want: dict[str, Any], hrs: dict[str, Any], fee: dict[str, Any], sums: dict[str, Any], searched: bool, yard: dict[str, Any], rate: float | None) -> dict[str, Any]:
    for_ = said.get("for") if said.get("for") in ("own", "sell") else "both"
    one, ten = sums["one"], sums["ten"]
    sell = _to_sell(c, price, want, one, ten)
    at_least = "at least " if c["at_least"] else ""
    takes = f"{hours_say(hrs['first'])} of work" + (f", {ntd([h * rate for h in hrs['first']])} at your rate" if rate else "") if hrs["first"] else ""
    makes = [_why(f"Making one {_sent(c)}{', at least' if at_least else ''}", f"Making one costs {at_least}{ntd(c['point'])} {_sent(c)}{f' and {takes}' if takes else ''}", [c["point"]] * 2, _cost_basis(c), adds=takes or "hours not said")] if c["one"] else []
    next_ = _next(c, price, want, hrs, fee, searched, for_ != "own")
    also = "" if for_ == "own" else {"yes": "", "no": "Do not make it to sell: ", "open": "Whether it can be sold is not known: "}[sell[0]] + sell[1][:1].lower() + sell[1][1:]
    buy = price["buy"]
    if for_ != "own" and sell[0] == "yes":
        s = want["customer"]
        if s:
            return _verdict("build_to_sell", "One piece, for the one who asks. " + sell[1], [_why("Offered for one", f"He offers {ntd(s['pays_ntd'])}", [s["pays_ntd"]] * 2, SEEN, [{"item": s["says"], "ntd": s["pays_ntd"], **{k: s[k] for k in ("link", "on", "basis")}}]), *makes], "His yes in writing, and a deposit, before you buy a part.", sell)
        return _verdict("build_to_sell", sell[1], [_why("A finished one fetches", f"A finished one fetches {ntd(price['ntd'])}", price["ntd"], SEEN, price["from"]), _why("Each of ten costs", f"Each of ten costs {ntd(c['each_of_ten'])} and {hours_say(hrs['each_of_ten'])}", c["each_of_ten"], _cost_basis(c), adds=f"{hours_say(hrs['each_of_ten'])} of work")], next_, sell)
    offered = max(want["offers"], key=lambda s: s["pays_ntd"], default=None)
    if for_ == "sell":
        fetch = [_why("A finished one fetches" + (" at most" if price["at_most"] else ""), f"A finished one fetches {'at most ' if price['at_most'] else ''}{ntd(price['ntd'][1] if price['at_most'] else price['ntd'])}", [price["ntd"][1]] * 2 if price["at_most"] else price["ntd"], worst(r["basis"] for r in price["from"]), price["from"])] if price["ntd"] else \
            [_why("Offered for one" + ("" if offered["open"] else ", then closed"), f"{ntd(offered['pays_ntd'])} was offered for one", [offered["pays_ntd"]] * 2, offered["basis"], [{"item": offered["says"], "ntd": offered["pays_ntd"], **{k: offered[k] for k in ("link", "on", "basis")}}])] if offered else []
        order = price["ntd"] is None and offered and one["pays"] != "no"
        if sell[0] == "no":
            return _verdict("do_not", "Do not build it before somebody orders it. " + sell[1] if order else "Do not build it to sell. " + sell[1], [*fetch, *makes], "Somebody who asks for one now." if order else None, sell)
        return _verdict("not_known", sell[1], [*fetch, *makes], next_, sell)
    if buy and c["one"]:
        kept = c["point"] + sum(_mid(o["brings"]) for o in c["own"] if o["brings"])  # what is used up could have been sold
        full = kept + (_mid(hrs["first"]) * rate if rate and hrs["first"] else 0.0)
        ready = _why("A finished one, at the door", f"A finished one costs {ntd(buy['door_ntd'])} at the door", [buy["door_ntd"]] * 2, buy["basis"], [buy, *buy["with"]])
        if buy["door_ntd"] <= TIE * full:
            return _verdict("buy", ("It costs less than making one." if buy["door_ntd"] <= full else "It costs hardly more than making one, and making takes hours and can fail.") + (" Making it to sell does not pay either." if sell[0] == "no" and for_ == "both" else ""), [ready, *makes], "Look at its page yourself before you order." if buy["basis"] != SEEN else None, sell)
        if not c["at_least"]:
            saves = buy["door_ntd"] - full
            for_each = f", {ntd([saves / h for h in reversed(hrs['first'])])} for each hour of work" if hrs["first"] and hrs["first"][0] > 0 else ", for work whose hours nobody has said"
            return _verdict("build_for_yourself", f"It saves {ntd(saves)} against a finished one{for_each}. {also}".strip(), [ready, *makes], next_, sell)
    if not buy and searched and c["one"] and not c["at_least"]:
        return _verdict("build_for_yourself", f"If you need all of it: no finished one that does all of it was found{_half(price)}. {also}".strip(), makes + ([_why("What does part of it, from", f"What does part of it costs from {ntd(min(r['door_ntd'] for r in price['part']))} at the door", [min(r['door_ntd'] for r in price['part'])] * 2, worst(r["basis"] for r in price["part"]), price["part"])] if price["part"] else []), next_, sell)
    says = ("The cost can still grow past what a finished one costs." if buy and c["one"] else "What a finished one costs is known, what making one costs is not." if buy else "What making one costs is known, what a finished one costs is not." if c["one"]
            else "Neither what making one costs nor what a finished one costs is known.")
    return _verdict("not_known", says, ([_why("A finished one, at the door", f"A finished one costs {ntd(buy['door_ntd'])} at the door", [buy["door_ntd"]] * 2, buy["basis"], [buy])] if buy else []) + makes, next_, sell)


def _mended(said: dict[str, Any], mend: dict[str, Any], c: dict[str, Any], hrs: dict[str, Any], share: float, yard: dict[str, Any], fee: dict[str, Any], rate: float | None) -> dict[str, Any]:
    works, brings = mend["works"], mend["brings"]
    known, for_ = mend["fault_known"], said.get("for") if said.get("for") in ("own", "sell") else "own"
    again = works["buy"]
    ready = [_why("One that works, at the door", f"One that works costs {ntd(again['door_ntd'])} at the door", [again["door_ntd"]] * 2, again["basis"], [again])] if again else []
    takes, least_ = f"{hours_say(hrs['first'])} of work" if hrs["first"] else "", "at least " if c["at_least"] else ""
    makes = [_why(f"Mending it {_sent(c)}{', at least' if least_ else ''}", f"Mending it costs {least_}{ntd(c['point'])} {_sent(c)}" + (f" and {takes}" if takes else ""), [c["point"]] * 2, _cost_basis(c), adds=takes or "hours not said")] if c["one"] else []
    gives = [_why("As it is, or in parts", f"As it is, or in parts, it brings {ntd(brings['ntd'])}", brings["ntd"], worst(r["basis"] for r in brings["from"]), brings["from"])] if brings["ntd"] else []
    away = "sell_parts" if brings["ntd"] and brings["ntd"][1] > 0 else "do_not"
    gone = " Somebody will still pay for it as it is." if away == "sell_parts" else " Nobody was found who pays for it as it is."
    if not again:
        return _verdict("not_known", "What one that works is worth is not known.", makes + gives, "What the same thing costs used and working, with page, price and delivery.")
    paid = [h * rate for h in hrs["first"]] if rate and hrs["first"] else [0.0, 0.0]
    if for_ == "sell":
        got = left(works["ntd"], _plus(c["one"], brings["ntd"] or [0.0, 0.0]) if c["one"] else None, hrs["first"], share, yard["ntd"], works["at_most"] or c["at_least"] or not known or fee["share"] is None or not works["seen_sold"])
        if got["pays"] == "no":
            return _verdict(away, "Do not mend it to sell: too little is left." + gone, ready + makes + gives, None, ("no", "Too little is left."))
        if got["pays"] == "yes":
            return _verdict("mend", "Mended it fetches more than the mending takes and more than it brings now.", ready + makes + gives, None, ("yes", "Mended ones sold at a price that covers it."))
    elif c["one"]:
        full, least = _plus(c["one"], paid), again["door_ntd"]
        if full[0] >= least:
            return _verdict(away, "Do not mend it: one that works costs no more." + gone, ready + makes + gives, None)
        if known and not c["at_least"] and full[1] < least:
            return _verdict("mend", f"It costs {ntd(least - c['point'] - _mid(paid))} less than one that works.", ready + makes + gives, None)
    return _verdict("not_known", "What is known does not settle it.", ready + makes + gives, "Which part is at fault: what it costs hangs on that." if not known else _next(c, works, {"offers": [], "customer": None, "level": "market"}, hrs, fee, True, for_ == "sell"))


def reckon(said: dict[str, Any], design: dict[str, Any], answers: dict[str, Any], checks: dict[str, Any], pages: dict[str, Any], rate: float | None = None, today: dt.date | None = None) -> dict[str, Any]:
    """The whole answer. ``said``: the fields of ``worth.json``. ``design``: {lines, delivery, steps, finds, searched, things} as ``worth_case`` reads them out of a design; empty for a wish."""
    today = today or dt.date.today()
    said = said if isinstance(said, dict) else {}
    held = lambda rows: [finding(x, answers, checks, pages, today) for x in _rows(rows)]  # noqa: E731
    mending = said.get("kind") == "mend"
    again = {pe.link_of(x) for x in _rows(said.get("sells"))} - {None}  # named in both places: what stands here says more
    rows = held([*(x for x in _rows(design.get("finds")) if pe.link_of(x) not in again), *_rows(said.get("sells"))])
    for r in rows:
        if r["counts"] and not r["does"]:
            r.update(counts=False, why="nobody says whether it does the job")
    price = fetches(rows)
    searched = bool(design.get("searched") or [w for w in said.get("searched") or [] if _text(w)] if isinstance(said.get("searched") or [], list) else False)
    want = wanted(said.get("demand"), rows, said.get("looked_for_demand"), pages, today)
    tools = held([t for t in _rows(said.get("tools")) if not t.get("line")])
    own = []
    bought = [flat(q["name"]) for q in design.get("lines") or [] if not q["own"]]
    for thing in design.get("things") or []:
        if any(flat(x.get("thing")) in flat(thing["name"]) and any(flat(x["comes_with"]) in b for b in bought) for x in _rows(said.get("own")) if flat(x.get("thing")) and flat(x.get("comes_with"))):
            continue  # it is left over from a line that is paid for already
        mine = [f for f, x in zip(held(said.get("own")), _rows(said.get("own"))) if flat(x.get("thing")) and (flat(x.get("thing")) in flat(thing["name"]) or flat(thing["name"]) in flat(x.get("thing"))) and f["counts"]]
        listed = thing.get("listed") or {}
        own.append({"thing": thing["name"], "brings": [min(f["ntd"] for f in mine), max(f["ntd"] for f in mine)] if mine else span(listed.get("ntd")), "basis": worst(f["basis"] for f in mine) if mine else ESTIMATE if listed else None, "from": mine,
                    "listed": listed if listed and not mine else None})
    c = costs(design.get("lines") or [], design.get("delivery") or {"ntd": 0.0}, said, tools, own if not mending else [], design.get("listed"))
    hrs, fee, yard = work(said.get("hours"), design.get("steps") or []), share_of(said.get("fee"), today), yardstick(rate, today)
    share = fee["share"] or 0.0
    offered = want["customer"] or max(want["offers"], key=lambda s: s["pays_ntd"], default=None)
    one_price = [offered["pays_ntd"]] * 2 if offered else price["ntd"]
    guessed = _cost_basis(c) == ESTIMATE  # a guess of whoever designed it can show that it does not pay, never that it does
    unsure = hrs["at_least"] or price["at_most"] or guessed
    sums = {"one": left(one_price, c["one"], hrs["first"], 0.0 if offered else share, yard["ntd"], c["at_least"] or (hrs["at_least"] or guessed if offered else unsure or fee["share"] is None)),
            "ten": left(price["ntd"], c["each_of_ten"], hrs["each_of_ten"], share, yard["ntd"], c["ten_at_least"] or unsure or fee["share"] is None)}
    mend = None
    if mending:
        m = said.get("mend") if isinstance(said.get("mend"), dict) else {}
        whole = lambda rows_: [{**x, "does": "all"} for x in _rows(rows_)]  # noqa: E731
        works, as_is, parts = fetches(held(whole(m.get("works")))), [r for r in held(m.get("as_is")) if r["counts"]], [r for r in held(m.get("parts_bring")) if r["counts"]]
        alone, apart = [min((r["ntd"] for r in as_is), default=0.0), max((r["ntd"] for r in as_is), default=0.0)], sum(r["ntd"] for r in parts)
        mend = {"works": works, "fault_known": m.get("fault_known") is True, "brings": {"ntd": ([apart, apart] if apart > alone[1] else alone) if as_is or parts else None, "from": parts if apart > alone[1] else as_is}, "as_is": as_is, "parts": parts}
        rows += works["from"] + as_is + parts
        verdict = _mended(said, mend, c, hrs, share, yard, fee, rate)
    else:
        verdict = _made(said, c, price, want, hrs, fee, sums, searched, yard, rate)
    if (no := said.get("must_not")) and isinstance(no, dict) and _text(no.get("why")):
        verdict = _verdict("do_not", _text(no["why"]), verdict["because"], None, ("no", "It should not be made at all."))
    need = (_mid(c["each_of_ten"]) + _mid(hrs["each_of_ten"]) * yard["ntd"]) / (1 - share) if c["each_of_ten"] and hrs["each_of_ten"] else None
    left_out = [{"item": r["item"], "why": r["why"], "link": r["link"]} for r in [*rows, *tools] if not r["counts"]] + want["left_out"]
    show = lambda s: {"ntd": _ints(s["ntd"]), "an_hour": _ints(s["an_hour"]), "pays": s["pays"]}  # noqa: E731
    return {"schema": SCHEMA, "kind": "mend" if mending else "make", "for": said.get("for") if said.get("for") in ("own", "sell") else "both", "thing": _text(said.get("thing")) or _text(design.get("title"), 120), "by": _text(said.get("by"), 80), "said": bool(said), "verdict": verdict,
            "cost": {**{k: _ints(c[k]) for k in ("parts", "delivery", "tools", "one", "each_of_ten")}, "point": None if c["point"] is None else round(c["point"]), "listed": c["listed"], "besides": round(c["besides"]), **{k: c[k] for k in ("delivery_estimated", "delivery_open", "unpriced", "again_unknown", "at_least", "ten_at_least", "estimated_ntd", "once", "own", "from")}, "basis": _cost_basis(c), "budget_ntd": design.get("budget_ntd")},
            "hours": hrs, "price": {**{k: v for k, v in price.items() if k != "ntd"}, "ntd": _ints(price["ntd"]), "rows": rows, "searched": [_text(w, 80) for w in [*(design.get("searched") or []), *(said.get("searched") or [])]][:12] if isinstance(said.get("searched") or [], list) else []},
            "demand": {k: v for k, v in want.items() if k != "left_out"}, "left": {"one": show(sums["one"]), "ten": show(sums["ten"]), "one_is_for": "request" if offered else "sale", "at_most": price["at_most"], "needs_ntd": round(need) if need else None}, "yardstick": yard, "fee": fee,
            "moves": None if mending else (lambda m: m and {**m, "from": [round(v, 1) for v in m["from"]], "left": _ints(m["left"]), "swing": round(m["swing"])})(moves(price["ntd"], c, hrs["each_of_ten"], share, yard["ntd"])),
            "way": in_the_way(said.get("way")), "mend": {**mend, "works": {**mend["works"], "ntd": _ints(mend["works"]["ntd"])}} if mend else None, "left_out": left_out, "on": str(today), "claim_boundary": BOUNDARY}
