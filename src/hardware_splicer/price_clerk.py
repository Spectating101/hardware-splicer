"""Look up the parts list for the designer: a real product and its price for every line whose link leads nowhere.

A designer that answers in whole files cannot search a shop and use what it found in the same message, and one that can still wrote links from
memory: of the failures left in the eight builds of 22 and 23 December 2026 the largest group was prices. So a designer may give a bought
line ``find`` (a few words as a shop's search wants them, Chinese for Taiwan) and its own guess at the price, and HS does the shopping. Lines
that already hold are never touched. Where no shop has a product HS can match with the line, the designer's figure stays and is called what
it is, an estimate. What was changed is on the line itself (``priced_by``), and the price check judges it like any other.
"""
from __future__ import annotations

import json
import math
import re
from pathlib import Path
from typing import Any

from . import asked_and_sold, buy_instead, own_fault, price_evidence as pe

ASK = ("In `item` say what the thing is in plain English words (\"PIR motion sensor module\"), for the person who buys it and for HS's checks, never a code of your own. You need not look up shops. For every bought line give `find`: two to six words as the search of a Taiwanese shop wants them, in Traditional Chinese with the type or size "
       "(\"5V 主動式 蜂鳴器\", \"MG996R 伺服馬達\"), and `unit_price_ntd`: your own guess. Leave `source` out. HS finds the product and puts its link and price in; where it finds none the "
       "line stays with your guess as an estimate. One product on each line: two things in one line cannot be found.")
SHOPS = ("ruten", "pchome")
FAR = 3.0       # a product at more than three times the guess, or less than a third of it, is another size, a pack, or another thing
MOST = 40       # lines looked up in one go; each is a request or two
_PACK = re.compile(r"\d{2,}\s*(?:片|入|個|顆|只|枚|pcs)|整箱|批發|\d+\s*件組", re.I)


def _own_price(line: dict[str, Any]) -> float | None:
    return pe._price_ntd(line)


_VOLTS = re.compile(r"(?<![\d.])(\d+(?:\.\d+)?)(?:\s*[Vv伏]?\s*[-~～至到]\s*(\d+(?:\.\d+)?))?\s*[Vv伏](?![\dA-Za-z])")


def _other_volts(line: dict[str, Any], name: str) -> bool:
    """The shop's title names a voltage, and it is not the one asked for: a 12 V lamp was bought for a 5 V line (24 Dec 2026). A range that holds it is fine."""
    said = " ".join(str(line.get(k) or "") for k in ("find", "item"))
    want = [float(a) for a, b in _VOLTS.findall(said) if not b]
    have = [(float(a), float(b or a)) for a, b in _VOLTS.findall(re.sub(r"(\d)V(?=\d)", r"\1V ", name))]
    return bool(want and have) and not any(low - 0.01 <= w <= high + 0.01 for w in want for low, high in have)


def _best(line: dict[str, Any], rows: list[dict[str, Any]], known: Any = ()) -> dict[str, Any] | None:
    """``known``: the sellers already on the list. Another seller costs another delivery, NT$60 or so, which is more than most of these parts."""
    guess, best, score = _own_price(line), None, math.inf
    for row in rows:
        asked = pe._shop_price(row, 1)
        if not asked or _other_volts(line, str(row.get("name") or "")) or _PACK.search(str(row.get("name") or "")) or row.get("stock") == 0:
            continue
        fits = asked_and_sold.compare(line, str(row.get("name") or ""), row.get("variants"))[0]
        if fits == "wrong":
            continue
        price = asked[0]
        away = abs(math.log(price / guess)) if guess and price else 0.0
        if away > math.log(FAR):
            continue
        away += 0.5 * math.log(max(asked[1] / asked[0], 1.0)) if asked[0] else 0.0  # one listing with many sizes leaves the buyer to guess which
        away += (0.2 if fits == "look" else 0.0) - (0.3 if row.get("seller") and row["seller"] in known else 0.0)
        if away >= score:
            continue
        if pe.same_part(line, row)[0] or pe.same_part({"item": str(line.get("find") or "")}, row)[0] and pe.same_part(line, row)[0] is not False:
            best, score = row, away
    return best


def settle(job: Path, design: Path, get: pe.Get = pe.web_get) -> dict[str, int]:
    """Mend the bought lines of ``design/machine.json`` that would fail the price check. {"found": n, "estimated": n}; never raises."""
    did, before = {"found": 0, "estimated": 0}, ""
    at = design / "machine.json"
    try:
        machine = json.loads(at.read_text(encoding="utf-8"))
        bom, before = machine.get("bom") or machine.get("bom_lines"), json.dumps(machine)
        if not isinstance(bom, list) or not pe.allowed():
            return did
        answers, checks = pe.recorded(job)
        if any(isinstance(q, dict) and pe.bought(q) and pe.link_of(q) for q in bom):
            pe.refresh(job, bom, get)
            answers, checks = pe.recorded(job)
        if whole := buy_instead.lines(machine):  # the finished product that may do instead of all of it
            pe.refresh(job, whole, get)
            answers, checks = pe.recorded(job)
        known = pe.sellers(bom, answers, checks)
        for line in [q for q in bom if isinstance(q, dict) and pe.bought(q)][:MOST]:
            row = pe.judge(line, answers, checks)
            guessed = row["state"] == pe.ESTIMATE and line.get("find") and not line.get("looked_up")
            if row["state"] != pe.WRONG and not guessed:
                continue
            words = " ".join(str(line.get("find") or line.get("item") or line.get("name") or "").split())[:60]
            got, answered = None, False
            for shop in SHOPS if words else ():
                try:
                    offers = pe.search(shop, words, 8, get)
                    got = _best(line, offers, known)
                    answered = True
                    pe.remember(job, [r for r in offers if r is not got and _best(line, [r])])  # so that the bill can say where the same thing is at a shop already on the list
                except (OSError, ValueError):  # the shop; what breaks in HS itself is told below
                    continue
                if got:
                    break
            if answered:
                line["looked_up"] = words
            if got:
                price = pe._shop_price(got, 1)[0]
                for key in ("price_basis", "estimate_why", "unit_usd", "price_usd", "lcsc"):
                    line.pop(key, None)
                line.update(source=got["url"], unit_price_ntd=round(price, 2), shop_name=str(got.get("name") or "")[:120], priced_by="HS")
                pe.remember(job, [got])
                known |= {got["seller"]} if got.get("seller") else set()
                did["found"] += 1
            elif not guessed and _own_price(line) is not None:
                line.pop("source", None)
                line.pop("lcsc", None)
                line.update(price_basis="estimate", priced_by="HS",
                            estimate_why="The designer's own figure. " + (f"HS searched the shops for \"{words}\" and found no product it could match with this line." if answered else
                                                                                     "The shops did not answer when HS looked for this part."))
                did["estimated"] += 1
        if json.dumps(machine) != before:
            at.write_text(json.dumps(machine, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    except (OSError, ValueError, AttributeError, TypeError, KeyError) as exc:  # the lines stay as they were, and so what was wrong with them stays wrong
        own_fault.write_down("the prices of the list", exc, str(job))
    return did


def says(did: dict[str, int]) -> str:
    if not any(did.values()):
        return ""
    return (f" HS did the shopping in design/machine.json: {did['found']} line(s) now have a real product with its page and price, {did['estimated']} stand as estimates "
            "(`priced_by`: \"HS\"). Keep those lines as they are; check that the total still fits the budget.")
