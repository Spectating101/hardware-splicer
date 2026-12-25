"""Whether a finished product does the job: asked before anything is designed, answered in fields, and shown to the person.

HS's order is salvage, then buy, then build. A box that runs a phone without its battery was designed and priced at NT$733 (25 Dec 2026) without anybody
asking whether an adjustable bench supply does the same. The answer is ``buy_instead`` in machine.json. It counts once HS has seen the product at its price
on the shop's own page; that a thing exists is no advice to buy it, the person decides.
"""
from __future__ import annotations

from typing import Any

from . import price_evidence as pe

FIELD = "buy_instead"
DOES = ("all", "part", "none")
ANSWERS = ("salvage", "buy", "build")
ASK = """## First: can it be bought finished?

HS's order is: use what the person has, then buy, then build. Before you design anything, say what the person needs it for, search for what is sold for that job by the names the trade uses (`hs-job price "..." "..." --shop ruten`; Chinese words find more), new or used, and write the answer into `design/machine.json`, also where it speaks against building:

`"buy_instead": {"need": "what it is for, in one sentence", "answer": "build", "why": "one sentence", "searched": ["the words you searched for"], "found": [{"item": "what it is", "source": "https://... its own page", "unit_price_ntd": 420, "on": "2026-12-26", "condition": "new", "does": "all", "lacks": "what it does not do of what was asked"}], "build_ntd": 900, "build_counts": "what the rough sum of building holds, with delivery"}`

`answer` is `salvage`, `buy` or `build`; `does` is `all`, `part` or `none` of the need. A tie between buying and building goes to buying. Say to the person in a sentence or two what you found, before you draw anything. HS opens the page itself and shows the answer beside the design; an answer without a page and a price it can see stays open.
The same finds say what a finished one fetches, so give `on` (the day you saw the price), `condition` (new or used) and `variant` where the page has several prices. When the parts list stands, write what else decides whether it is worth making into `design/worth.json`:
hours for each step, tools to be bought, who asked for such a thing (each with its page and day), and whether it has a radio, mains or a battery (`hs-job help worth`). HS reckons the verdict by rule (`hs-job worth`). Leave out what you did not find.
"""


def lines(machine: dict[str, Any]) -> list[dict[str, Any]]:
    said = machine.get(FIELD)
    return [x for x in said.get("found") or [] if isinstance(x, dict)][:6] if isinstance(said, dict) and isinstance(said.get("found") or [], list) else []


def _money(value: Any) -> float | None:
    return float(value) if isinstance(value, (int, float)) and not isinstance(value, bool) and 0 < value < 1e7 else None


def _cost(f: dict[str, Any]) -> float:
    return f["ntd"] + (f.get("delivery_ntd") or 0)


def look(machine: dict[str, Any], answers: dict[str, Any], checks: dict[str, Any]) -> dict[str, Any]:
    """{state: "not_asked" | "none_found" | "unseen" | "answered", searched, found: [{item, ntd, link, does, lacks, seen, why}]}."""
    said = machine.get(FIELD) if isinstance(machine.get(FIELD), dict) else {}
    words = said.get("searched")
    out: dict[str, Any] = {"answer": said["answer"] if said.get("answer") in ANSWERS else None, "need": str(said.get("need") or "")[:300], "says": str(said.get("why") or "")[:400],
                           "build_ntd": _money(said.get("build_ntd")), "build_counts": str(said.get("build_counts") or "")[:300], "searched": [str(w)[:80] for w in words if str(w).strip()][:8] if isinstance(words, list) else [], "found": []}
    for x in lines(machine):
        got = pe.judge(x, answers, checks)
        out["found"].append({"item": str(x.get("item") or "a product")[:160], "ntd": got["ntd"], "delivery_ntd": _money((pe.record_of(x, answers, checks) or {}).get("delivery_ntd")), "link": got["link"], "does": x["does"] if x.get("does") in DOES else None, "lacks": str(x.get("lacks") or "")[:400],
                             "seen": got["state"] != pe.WRONG and got.get("there") == "product" and bool(got.get("shop_ntd")), "why": got["why"]})
    state = "answered" if any(f["seen"] and f["does"] for f in out["found"]) else "unseen" if out["found"] else "none_found" if out["searched"] else "not_asked"
    return {**out, "state": state}


def point(got: dict[str, Any], build_ntd: float | None) -> dict[str, Any] | None:
    """What stands open about it, for ``not_finished.open_points``."""
    if got["state"] == "not_asked":
        return {"kind": "instead", "blocks": True, "says": "nobody has looked whether a finished product does this", "next": "Have it looked for before you buy parts: buying it may cost less than building it."}
    if got["state"] == "unseen":
        return {"kind": "instead", "blocks": True, "says": "HS has not seen the finished product that is named instead of building this: " + got["found"][0]["why"], "next": "Have its own page and price written down, so that you can compare."}
    if got["state"] == "none_found":
        return {"kind": "instead", "blocks": False, "says": "no finished product that does this was found, searching for " + ", ".join(f"\"{w}\"" for w in got["searched"][:4]), "next": "That is the word of whoever designed it. Look for yourself if you know such a thing."}
    whole = sorted((f for f in got["found"] if f["seen"] and f["does"] == "all" and f["ntd"]), key=_cost)
    if not whole:
        return None
    best, build = whole[0], build_ntd or got.get("build_ntd")
    return {"kind": "instead", "blocks": False, "says": f"it can be bought finished, says whoever designed this: {best['item']}, NT${_cost(best):,.0f}" + (" with delivery" if best.get("delivery_ntd") else "")
            + (f"; building it costs {'' if build_ntd else 'about '}NT${build:,.0f} with delivery" if build else ""),
            "next": "It costs no more than building it, and HS's order is to buy then. Have a reason before you buy parts." if build and _cost(best) <= build else "Decide that before you buy parts."}
