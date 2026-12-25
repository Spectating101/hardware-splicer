"""Where the figures for ``worth`` come from: a build of the app, a kept project, a job folder, or a wish with nothing made yet.

A design gives its parts list, its steps and the finished products that were looked at before it was drawn (``buy_instead``): the same finds that say "buy it instead" are the
price it can fetch, so nobody searches twice. What only a strong agent or a person can find out (who wants one, hours, what things sell for) stands in ``worth.json`` beside the
design, in fields. HS opens the pages itself (``look_up``) and writes down what stood there. It reads single pages that somebody named; it searches no shop.
"""
from __future__ import annotations

import datetime as dt
import html
import json
import os
import re
import time
from pathlib import Path
from typing import Any

from . import buy_instead, design_papers, find_fault_cost, junk_catalogue, kept_projects, price_evidence as pe, worth
from .state_paths import state_dir
from .whole_bill import MARKETS, bill

FILE, PAGES, MINE = "worth.json", "worth_pages.json", "worth_mine.json"
MOST_PAGES, MOST_PARTS = 24, 60
LISTS = ("sells", "searched", "demand", "looked_for_demand", "tools", "own")
OBJECTS = ("hours", "lasts", "fee", "way", "must_not", "mend", "rough")
TEXTS = ("schema", "kind", "for", "by", "thing")
FORM = """What a thing is worth, in fields: `design/worth.json` (or `worth.json` in a folder where nothing is designed yet). `hs-job worth` reads it, opens the pages, and answers with a verdict by rule; it takes no verdict of yours.
Every find needs its own page (`source`), its price in NT$ and the day you saw it (`on`), or it counts for nothing. What you did not find you leave out: HS says "not known". Never fill a gap by reasoning.

- `kind`: "make", or "mend" for a repair. `for`: "own" (to use), "sell", or leave it out for both. `thing`: the finished thing in one sentence. `by`: who you are.
- `sells`: finished products, new and used, beside those in `buy_instead.found` of machine.json, which count already. [{"item", "source", "unit_price_ntd", "delivery_ntd", "on": "2026-12-26", "condition": "new" | "used", "does": "all" | "part" | "none",
  "more": "what it does that ours does not", "lacks": "what it lacks", "variant": "as the page calls it, where the page has several prices", "price_is": "asked" | "sold", "sold": 12, "quote": "the page's own words that say it sold", "with": [what it needs beside it to do the job, each with page, price and day]}]. Sold without such words is asked, except where HS reads the shop's own count.
  `searched`: the words you searched for.
- `demand`: who wants one. [{"is": "request" | "sold" | "waiting", "says": "who asks for what", "source", "on", "quote": "words on that page", "people": 1, "pays_ntd": 5000, "open": true, "rivals": 11, "does": "all" | "part", "where": "TW" | "abroad"}], `on` being the day of the request itself. An offer that
  nobody bought is no demand. `looked_for_demand`: where you looked, also when you found nothing.
- `hours`: {"by": "who says so", "why": "from what", "steps": [{"step": "its title or number", "first": [1, 2], "again": [0.5, 1]}]}: hours for the first piece and for a later one.
- `tools`: what must be bought once: [{"item", "unit_price_ntd", "source", "on"}] or [{"line": "words of a line in the parts list"}]. `lasts`: {"Resistor kit": 10}: a pack that is enough for so many pieces.
- `own`: what the person's own things would sell for as they are: [{"thing": "its name", "item", "unit_price_ntd", "source", "on"}], or {"thing", "comes_with": "words of a bought line"} for what is left over from that line.
- `fee`: {"where": "the shop", "share": 0.1, "source", "on"}: what the place where it is sold keeps. `way`: {"radio": false, "mains": false, "battery": true, "child": false, "food": false}.
- `must_not`: {"why": "..."} where it should not be made at all. `rough`: {"ntd": 900, "counts": "what it holds"} while there is no parts list.
- `mend`: {"fault_known": true, "works": [the same thing, used and working], "as_is": [the same thing, broken, as others sell it], "parts_bring": [its good parts, one row each]}, rows as in `sells`. The parts list is then what the mending takes.
What one costs is not yours to say: HS takes the sum of the parts list, the same that the other pages show.
In a project that is worked on, name the file under `docs` of project.json, so that it stays with it. For a version that is kept already, `PUT /v1/builds/ID/worth` with these fields lays them beside it: no new version, no other fingerprint."""


class BadWorth(ValueError):
    pass


def checked(data: Any) -> dict[str, Any]:
    """Only fields HS knows, in the form it knows; else the reason."""
    if not isinstance(data, dict):
        raise BadWorth("worth must be an object of fields; hs-job help worth has the form")
    if odd := [k for k in data if k not in (*LISTS, *OBJECTS, *TEXTS)]:
        raise BadWorth(f"HS does not know {', '.join(map(str, odd[:5]))}. It takes no verdict and no sums, only what was found; hs-job help worth has the form")
    for k in LISTS:
        if k in data and (not isinstance(data[k], list) or len(data[k]) > 60 or not all(isinstance(x, str if k in ("searched", "looked_for_demand") else dict) for x in data[k])):
            raise BadWorth(f"'{k}' must be a list of {'texts' if k in ('searched', 'looked_for_demand') else 'objects'}, at most 60")
    if bad := [k for k in OBJECTS if k in data and not isinstance(data[k], dict)]:
        raise BadWorth(f"'{bad[0]}' must be an object")
    if data.get("kind") not in (None, "make", "mend") or data.get("for") not in (None, "own", "sell"):
        raise BadWorth("'kind' is \"make\" or \"mend\", and 'for' is \"own\" or \"sell\"; leave 'for' out for both")
    return dict(data)


def _json(at: Path) -> dict[str, Any]:
    try:
        got = json.loads(at.read_text(encoding="utf-8"))
        return got if isinstance(got, dict) else {}
    except (OSError, ValueError):
        return {}


def _first(folder: Path, *names: str) -> Path | None:
    return next((folder / n for n in names if (folder / n).is_file() and not (folder / n).is_symlink()), None)


def said_in(folder: Path) -> tuple[dict[str, Any], str]:
    """The fields that lie with a design, and what is wrong with them."""
    at = _first(folder, FILE, f"design/{FILE}", f"design/design/{FILE}")
    if at is None:
        return {}, ""
    try:
        return checked(json.loads(at.read_text(encoding="utf-8"))), ""
    except (OSError, ValueError) as exc:
        return {}, f"what is written about its worth cannot be read: {exc}"


def _line(q: dict[str, Any], answers: dict[str, Any], checks: dict[str, Any], paper: dict[str, Any] | None = None) -> dict[str, Any]:
    """One line of a parts list with what its price rests on. ``paper``: the same row in a kept project's papers."""
    counted = pe.bought(q) or bool(paper and paper.get("unit_ntd"))  # a project's page counts the price of an old device too
    got, now = pe.judge(q, answers, checks) if counted else None, None
    if got and (now := worth.page_price(got)):  # its page asks another price today: the list's figure stays the list's, and the range takes in both
        got = {**pe.judge({**q, "unit_price_ntd": now}, answers, checks), "ntd": got["ntd"]}
    basis = None if got is None or got["ntd"] is None else {pe.FOUND: worth.SEEN, pe.NOT_CHECKED: worth.TOLD}.get(got["state"], worth.ESTIMATE)
    on = (got or {}).get("seen") or (paper or {}).get("seen_on")
    if basis == worth.TOLD and not on:
        basis = worth.ESTIMATE  # a page and no day
    qty = q.get("qty") or q.get("quantity")
    return {"name": " ".join(str(q.get("item") or q.get("description") or q.get("name") or q.get("part") or q.get("part_number") or "part").split())[:160], "qty": worth.number(qty, 0.001) or 1.0, "ntd": None if got is None else got["ntd"], **({"now": now} if now else {}), "basis": basis, "own": got is None,
            "thing": (q.get("owned") or q.get("donor")) if got is None else None, "link": (got or {}).get("link") if basis in (worth.SEEN, worth.TOLD) else None, "on": str(on)[:10] if on and basis != worth.ESTIMATE else None}


def _of_page(parts: list[Any]) -> list[dict[str, Any]]:
    """The parts on a project's own page in the form of a design's parts list."""
    return [{"item": x.get("name"), "qty": x.get("qty"), "unit_price_ntd": x.get("unit_ntd"), "origin": "salvaged" if x.get("from") in ("own", "salvage") else "used" if x.get("price") == "used" else "new", "source": x.get("link") or "", "owned": x.get("donor"),
             **({"price_basis": "estimate", "estimate_why": str(x.get("note") or "") + " an estimate in the project's papers"} if x.get("price") == "estimate" or x.get("unit_ntd") is not None and not x.get("link") else {})} for x in parts]


def _things(lines: list[dict[str, Any]], have: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """The person's own things that the design uses up, by the name they gave them. HS's list of junk says what broken ones of the same kind were asked at."""
    from . import builds

    listed = {d["id"]: str(d.get("name") or "").split(" (")[0] for d in junk_catalogue.catalogue().get("devices") or []}
    names = [str(h.get("name") or h.get("item") or "") for h in have if isinstance(h, dict)]
    mended = {str(h.get("name") or ""): got for h in have if isinstance(h, dict) and (got := find_fault_cost.brings(h.get("mending")))}  # looked up for this very thing when somebody wanted to mend it
    out = []
    for name in dict.fromkeys(names[int(t[4:]) - 1] if t.startswith("own-") and t[4:].isdigit() and 0 < int(t[4:]) <= len(names) else listed.get(t, t) for q in lines if q["own"] and (t := str(q["thing"] or "").strip())):
        seen = (builds.donor_of({"name": name}) or {}).get("price_seen") if builds.named({"name": name}).get("sure") else None
        out.append({"name": name, "listed": mended[name] if name in mended else {"ntd": seen["ntd"], "where": seen.get("where"), "on": seen.get("date"), "says": "broken ones of its kind were asked at this"} if seen else None})
    return out


def listed(papers: design_papers.Papers, folder: Path, budget: float | None = None) -> dict[str, Any] | None:
    """What the parts list of a folder comes to, as the page of its parts says it: {ntd, delivery: whether that is in it}. The same functions add it up."""
    from . import builds

    if own := papers.project.get("parts"):
        try:
            return _told(kept_projects.cost(own))
        except (KeyError, TypeError, AttributeError):  # papers that nobody has checked
            return None
    got = builds._parts(papers.machine, set(), {}, folder, budget)
    return {"ntd": float(got["bill"]["total_ntd"] if got["bill"] else got["total_ntd"]), "delivery": True} if got["rows"] else None


def _told(cost: dict[str, Any]) -> dict[str, Any]:
    return {"ntd": float(cost["total_ntd"]), "delivery": cost["delivery_ntd"] is not None}


def read(folder: Path, answers: dict[str, Any], checks: dict[str, Any], have: list[dict[str, Any]] | None = None, budget: float | None = None, title: str = "") -> dict[str, Any]:
    """What a folder says of a design, as ``worth.reckon`` takes it. Empty where there is only a wish. The parts list is the one that the page of its parts shows (``design_papers``): the project's own, else the one in
    machine.json."""
    papers = design_papers.load(folder)
    project, machine = papers.project, papers.machine
    rows = [x for x in project.get("parts") or [] if isinstance(x, dict)]
    bom = _of_page(rows) if rows else [q if q.get("item") or q.get("description") else {**q, "item": q.get("part") or q.get("part_number")} for q in machine.get("bom") or machine.get("bom_lines") or [] if isinstance(q, dict)]
    sent = [bool(design_papers.is_delivery(str(q.get("item") or "")) or rows and rows[n].get("delivery") is True) for n, q in enumerate(bom)]
    lines = [_line(q, answers, checks, rows[n] if rows else None) for n, q in enumerate(bom) if not sent[n]]
    paid = sum((pe._price_ntd(q) or 0.0) * (worth.number(q.get("qty"), 0.001) or 1.0) for q, s in zip(bom, sent) if s)
    whole = bill([q for q, s in zip(bom, sent) if not s], answers, checks) or {}
    reckoned = float(whole.get("delivery_ntd") or 0)  # the parcels of every shop on the list
    have = have if have is not None else project["have"] if isinstance(project.get("have"), list) else _json(folder / ".hs-job.json").get("have") or []
    said = machine.get(buy_instead.FIELD) if isinstance(machine.get(buy_instead.FIELD), dict) else {}
    steps = [str(s.get("title") or "") for s in project.get("steps") or [] if isinstance(s, dict)] or [m[2] for m in kept_projects._HEAD.finditer(papers.texts.get("assembly.md", ""))]
    if not lines and (rough := worth.number(said.get("build_ntd"), 0.01)):
        lines = [_rough(rough, said.get("build_counts"))]
    crowd = sum(r["parts"] for r in whole.get("sellers") or [] if r["at_least"])
    more = f"HS does not know yet who sells {crowd} of the parts, and every seller sends a parcel of his own" if crowd and not paid else "no shop is named for any part" if bom and not whole.get("sellers") and not paid and any(q["ntd"] for q in lines) else ""
    return {"title": title or project.get("title") or "", "lines": lines, "listed": listed(papers, folder, budget) if bom else None, "finds": buy_instead.lines(machine), "steps": [s for s in steps if s],
            "delivery": {"ntd": paid or reckoned, "more": reckoned, "estimated": not paid and bool(whole.get("delivery_estimated")), "open": more},  # what the list says itself; the parcels it may have forgotten are in the range
            "links": [u for q in bom if pe.bought(q) and (u := pe.link_of(q)) and pe.read_link(u)["kind"] == "product" and (not (seen := pe.record_of(q, answers, checks)) or pe.shop_of(u) in MARKETS and not seen.get("seller"))],
            "searched": [str(w) for w in said.get("searched") or [] if str(w).strip()] if isinstance(said.get("searched"), list) else [], "things": _things(lines, have), "budget_ntd": budget or worth.number(project.get("budget_ntd"), 1)}


def _rough(ntd: float, counts: Any) -> dict[str, Any]:
    return {"name": "The rough count of building it: " + str(counts or "what it holds is not said")[:200], "qty": 1.0, "ntd": ntd, "basis": worth.ESTIMATE, "own": False, "thing": None, "link": None, "on": None}


def _asked(said: dict[str, Any], design: dict[str, Any]) -> dict[str, Any]:
    """A wish has no parts list: then the rough count that was written down stands for it."""
    if not design["lines"] and (ntd := worth.number((said.get("rough") or {}).get("ntd"), 0.01)):
        design["lines"] = [_rough(ntd, said["rough"].get("counts"))]
    return design


def rate(root: Path | None = None) -> float | None:
    """What the person set for an hour of their own, or None."""
    return worth.number(_json((root or state_dir()) / MINE).get("rate_ntd_h"), 1)


def set_rate(value: Any, root: Path | None = None) -> float | None:
    if value is not None and (worth.number(value, 1) is None or value > 100_000):
        raise BadWorth("Say what an hour is worth in NT$, or leave it empty.")
    at = (root or state_dir()) / MINE
    pe._write(at, {**_json(at), "rate_ntd_h": value})
    return rate(root)


# ----------------------------------------------------------------------------------------------------------------- the answers

def _answer(said: dict[str, Any], broken: str, design: dict[str, Any], records: tuple[dict[str, Any], dict[str, Any]], pages: dict[str, Any], today: dt.date | None) -> dict[str, Any]:
    records = (records[0], records[1] | (pages.get("found") or {}))
    out = worth.reckon(said, _asked(said, design), *records, pages, rate(), today)
    wait = [u for u in _named(said, design) if u not in pages.get("tried", []) and not any(r.get("url") == u for r in (*records[0].values(), *records[1].values()) if isinstance(r, dict))]
    return {**out, "broken": broken, "not_opened": len(wait), "rate_ntd_h": rate()}


def of_folder(folder: Path | str, today: dt.date | None = None) -> dict[str, Any]:
    folder = Path(folder).expanduser()
    if not folder.is_dir():
        raise BadWorth(f"there is no folder {folder}")
    records = pe.recorded(folder)
    said, broken = said_in(folder)
    return _answer(said, broken, read(folder, *records), records, _json(folder / PAGES), today)


def _home(state: dict[str, Any]) -> Path:
    """The project's own folder in HS's state, wherever its design is worked on."""
    from . import builds

    return builds.root() / str(state["id"])


def _places(state: dict[str, Any]) -> tuple[dict[str, Any], str, dict[str, Any]]:
    """The fields of a project of the app, what is wrong with them, and the version they were written for. Those handed in for this version (``hand_in_state``) or lying with its design; else those on its desk; else
    those of the version it follows."""
    from . import builds, work_session

    places = [Path(state["job_dir"]), _home(state)]
    if work_session.begun(state):  # kept without being named among its documents
        places.append(work_session.of(state).own / "seen")
    for at in places:
        said, broken = said_in(at)
        if said or broken:
            return said, broken, state
    before = state
    while before.get("after") and len(str(before["after"])) < 40:
        try:
            before = builds.receipts().get(str(before["after"]))
        except (FileNotFoundError, OSError, ValueError, RuntimeError):
            break
        said, broken = said_in(Path(before["job_dir"]))
        if said or broken:
            return said, broken, before
    return {}, "", state


def _book(state: dict[str, Any], of: dict[str, Any]) -> dict[str, Any]:
    """What HS read on the pages that the finds name: with finds that were taken over from an earlier version comes what was read for it."""
    old, new = _json(_home(of) / PAGES), _json(_home(state) / PAGES)
    return {**old, **new, "found": {**(old.get("found") or {}), **(new.get("found") or {})}, "tried": [*(old.get("tried") or []), *(new.get("tried") or [])]}


def _design(state: dict[str, Any]) -> tuple[dict[str, Any], str]:
    """The design of a project of the app, with the sum that its page shows; and why it is another version's, where the papers on the desk cannot be read in the middle of a change."""
    from . import builds

    request, why = state.get("request") or {}, ""
    cost = None
    if state.get("kept"):
        try:
            cost = kept_projects.view(state)["cost"]
        except kept_projects.NotAProject:
            if not state.get("live"):
                raise
            state, why = builds.receipts().get(str(state["id"])), "the design is in the middle of a change; this is the version last kept"
            cost = kept_projects.view(state)["cost"]
    folder = Path(state["job_dir"])
    design = read(folder, *pe.recorded(folder), have=request.get("have") or [], budget=worth.number(request.get("budget_ntd"), 1), title=str(state.get("title") or ""))
    return {**design, **({"listed": _told(cost)} if cost and design["listed"] else {})}, why


def of_state(state: dict[str, Any], today: dt.date | None = None) -> dict[str, Any]:
    """The answer for a build or kept project of the app, as it lies there now."""
    said, broken, of = _places(state)
    design, why = _design(state)
    home = _home(state)  # what lies on a desk the agent there can write: for a find only what HS read itself counts as seen
    return {**_answer(said, broken or why, design, pe.recorded(home if state.get("live") else Path(state["job_dir"])), _book(state, of), today), "from_version": None if of is state else of.get("version")}


def _named(said: dict[str, Any], design: dict[str, Any]) -> list[str]:
    """Every page that the fields name, once."""
    mend = said.get("mend") or {}
    rows = [*design["finds"], *(x for k in ("sells", "tools", "own") for x in said.get(k) or []), *(x for k in ("works", "as_is", "parts_bring") for x in (mend.get(k) if isinstance(mend.get(k), list) else []) if isinstance(x, dict))]
    rows += [w for x in rows for w in (x.get("with") if isinstance(x.get("with"), list) else []) if isinstance(w, dict)]
    return list(dict.fromkeys(u for x in rows if (u := pe.link_of(x)) and pe.read_link(u)["kind"] == "product"))[:MOST_PAGES]


def _opened(url: str, get: pe.Get, cache: Path | None) -> dict[str, Any]:
    """What the shop says is there; where the page has it only as the shop's own data (Yahoo auctions), read from that, with how many it sold."""
    from . import shop_card

    got = pe.look_kept(url, get, cache)
    if got["state"] != "not_checked" or "cannot read a product" not in got["why"]:
        return got
    card = shop_card.kept(url, get, cache.parent / "cards" if cache else None) or {}
    return got if not card.get("ntd") else {**got, "state": "product", "why": "", "name": card["name"], "ntd": card["ntd"], "variants": [{"name": v["name"], "ntd": v["ntd"]} for v in card["variants"]][:30], "sold": card.get("sold"), "seller": card.get("seller") or None}


def look_up(home: Path, said: dict[str, Any], design: dict[str, Any], get: pe.Get = pe.web_get, cache: Path | None = None, parts: bool = True) -> None:
    """Open the pages that are named, one a second: what each product costs there, and whether the words quoted from a page stand on it. Written down in ``home``, in a book of their own (``PAGES``). ``parts``: the pages of
    the parts too, into the job's own shop answers; not in the app, where the sum of a version must not change behind the other pages."""
    from .shop_card import _text

    links, had = _named(said, design), _json(home / PAGES)
    known = pe.recorded(home)
    found = had.setdefault("found", {})
    for u in links:
        if (pe.record_of({"source": u}, known[0], known[1] | found) or {}).get("state") in (None, "not_checked"):
            found[u] = _opened(u, get, cache)
    if parts:
        rows = [_opened(u, get, cache) for u in list(dict.fromkeys(design.get("links") or []))[:MOST_PARTS]]  # what each costs and who sells it: every seller is a parcel
        pe.remember(home, [r for r in rows if r.get("id")])
        if others := {r["url"]: r for r in rows if not r.get("id") or r["state"] != "product"}:
            pe._write(home / pe.CHECKS, _json(home / pe.CHECKS) | others)
    mend = said.get("mend") or {}
    quotes = [x for x in [*(said.get("sells") or []), *design["finds"], *(said.get("demand") or []), *(mend.get("works") or [])] if isinstance(x, dict) and pe.link_of(x) and len(worth.flat(x.get("quote"))) >= 4]
    for url in list(dict.fromkeys(pe.link_of(x) for x in quotes))[:MOST_PAGES]:
        words = {worth.flat(x["quote"]) for x in quotes if pe.link_of(x) == url}
        old = had.get(url) or {}
        if words <= set(old.get("quotes") or {}) and time.time() - float(old.get("looked") or 0) < pe.KEEP_S:
            continue
        try:
            status, _, raw = get(url)
        except OSError:
            continue  # not read: not known, and what was read before stays
        if status != 200:
            continue
        text = worth.flat(_text(raw, 2_000_000)) + worth.flat(html.unescape(_unescaped(raw)))  # as it is read, and as the page's own data has it
        had[url] = {"at": time.strftime("%Y-%m-%d %H:%M"), "looked": round(time.time()), "quotes": {w: w in text for w in words}}
    had["tried"] = links
    pe._write(home / PAGES, had)


def _unescaped(raw: str) -> str:
    """Pages that carry their text as data write Chinese as \\u5df2."""
    return re.sub(r"\\u([0-9a-fA-F]{4})", lambda m: chr(int(m[1], 16)) if not 0xD800 <= int(m[1], 16) <= 0xDFFF else " ", raw)


def look_up_folder(folder: Path | str, get: pe.Get = pe.web_get, today: dt.date | None = None, cache: Path | None = None) -> dict[str, Any]:
    folder = Path(folder).expanduser()
    if folder.is_dir():
        said, _ = said_in(folder)
        look_up(folder, said, read(folder, *pe.recorded(folder)), get, cache)
    return of_folder(folder, today)


def of_fields(fields: dict[str, Any], folder: Path | str | None = None, open_pages: bool = True, get: pe.Get = pe.web_get, today: dt.date | None = None) -> dict[str, Any]:
    """The answer for fields handed over directly, with the parts list and steps of a design folder where there is one. Writes nothing beside the design."""
    import tempfile

    said = checked(fields)
    base = Path(folder).expanduser() if folder else None
    if base and not base.is_dir():
        raise BadWorth(f"there is no folder {folder}")
    with tempfile.TemporaryDirectory(prefix="hs-worth-") as tmp:
        home = Path(tmp)
        records = pe.recorded(base)
        if base:
            said = {**said_in(base)[0], **said}
            for name, kept in ((pe.ANSWERS, records[0]), (pe.CHECKS, records[1]), (PAGES, _json(base / PAGES))):
                pe._write(home / name, kept)
        if open_pages and pe.allowed():
            look_up(home, said, read(base or home, *records), get)
            records = pe.recorded(home)
        return _answer(said, "", read(base or home, *records), records, _json(home / PAGES), today)


def look_up_state(state: dict[str, Any], get: pe.Get = pe.web_get, today: dt.date | None = None, cache: Path | None = None) -> dict[str, Any]:
    """Open the pages that a project's finds name. No other page of the project, no version and no fingerprint changes by it."""
    look_up(_home(state), _places(state)[0], _design(state)[0], get, cache, parts=False)
    return of_state(state, today)


def hand_in_state(state: dict[str, Any], fields: dict[str, Any]) -> Path:
    """Put fields beside a version of a project, as its splice record lies: not in the design, so that neither the version nor its fingerprint changes. Later versions take them over until they have their own."""
    from . import work_session

    if state.get("live") and work_session.begun(state) and said_in(Path(state["job_dir"]))[0]:
        raise BadWorth("Whoever works on this project keeps its finds on the desk, in design/worth.json; they go there.")
    home = _home(state)
    if not home.is_dir():
        raise BadWorth("HS has no folder for this project.")
    return _put(home / FILE, fields)


def hand_in(folder: Path | str, fields: dict[str, Any]) -> Path:
    """Put fields into the design's ``worth.json``; a field given again replaces what stood there."""
    folder = Path(folder).expanduser()
    if not folder.is_dir():
        raise BadWorth(f"there is no folder {folder}")
    return _put(_first(folder, FILE, f"design/{FILE}") or (folder / "design" / FILE if (folder / "design").is_dir() and not (folder / "project.json").is_file() else folder / FILE), fields)


def _put(at: Path, fields: dict[str, Any]) -> Path:
    whole = json.dumps(checked({"schema": worth.SCHEMA, **_json(at), **checked(fields)}), ensure_ascii=False, indent=1) + "\n"
    tmp = at.with_suffix(f".{os.getpid()}.part")
    tmp.write_text(whole, encoding="utf-8")
    tmp.replace(at)
    return at


def of_wish(goal: str, have: list[Any], today: dt.date | None = None) -> dict[str, Any]:
    """Before anything is made: what HS can say at once of a wish and of the things somebody has, in a line. Asks nobody."""
    from . import builds

    things = [h if isinstance(h, dict) else {"name": str(h)} for h in have if h]
    rows = []
    for h in things[:12]:
        if mend := find_fault_cost.brings(h.get("mending")):
            rows.append({"thing": str(h.get("name") or ""), "ntd": mend["ntd"], "where": mend["where"], "on": mend["on"], "mended": mend["says"]})
            continue
        seen = (builds.donor_of(h) or {}).get("price_seen") if builds.named(h).get("sure") else None
        rows.append({"thing": str(h.get("name") or ""), "ntd": seen["ntd"] if seen else None, "where": (seen or {}).get("where"), "on": (seen or {}).get("date")})
    told = [r for r in rows if r["ntd"]]
    says = "What the new thing is worth is not known yet; what a finished one costs is looked up before anything is drawn." if goal.strip() else ""
    if told:
        first, day = told[0], worth._day(told[0]["on"])
        says = " ".join(filter(None, [f"{first['thing']}: {first['mended']}." if first.get("mended") else f"Broken ones of the same kind{'' if len(rows) == 1 else ' as ' + first['thing']} were offered at {worth.ntd(worth.span(first['ntd']))} ({first['where']}{f', {day.day} {day:%b %Y}' if day else ''}).", says]))
    return {"says": says, "own": rows, "estimate": bool(told)}


# ------------------------------------------------------------------------------------------------------------------ in words

def say(o: dict[str, Any]) -> list[str]:
    """The answer as a few lines for a terminal."""
    v, c, left_, money = o["verdict"], o["cost"], o["left"], worth.ntd
    mark = {worth.SEEN: "", worth.TOLD: " (told, not checked by HS)", worth.ESTIMATE: " (estimate)"}
    out = [f"{v['title'].upper()}. {v['says']}", *(f"  - {b['says']}{mark[b['basis']]}" + "".join(f"\n      {f['item'][:70]}: {money(f['ntd'])}, {f['on']} {f['link']}{' (HS saw page and price, not that it is this)' if f.get('doubt') else mark[f['basis']]}" for f in b["from"][:3] if f["ntd"]) for b in v["because"])]
    out += [f"  find out next: {v['next']}"] if v["next"] else []
    if c["one"]:
        out.append(f"cost of one: {'at least ' if c['at_least'] else ''}{money(c['point'])}{'' if c['one'][0] == c['one'][1] else f", between {money(c['one'][0])} and {money(c['one'][1])}"} = parts {money(c['parts'])}, delivery {money(c['delivery'])}{' (reckoned)' if c['delivery_estimated'] else ''}, tools {money(c['tools'])}" + (f"; NT${c['estimated_ntd']:,} of it estimates" if c["estimated_ntd"] else ""))
    if o["kind"] == "make" and c["each_of_ten"]:
        out.append(f"each of ten: {'at least ' if c['ten_at_least'] else ''}{money(c['each_of_ten'])}" + (f"; not in it: {', '.join(c['again_unknown'])}, nine more times" if c["again_unknown"] else ""))
    out += [f"used up, {x['thing']}: " + (f"others ask {money(x['brings'])} for one like it{mark[x['basis']]}" if x["brings"] else "what it would bring is not known") for x in c["own"]]
    h = o["hours"]
    out.append(f"hours: {worth.hours_say(h['first'])} for the first, {worth.hours_say(h['again'])} for a later one, says {h['by']}" + (f"; no time for: {', '.join(h['untimed'][:4])}" if h["untimed"] else "") if h["first"] else f"hours: nobody has said{f' ({len(h['untimed'])} steps)' if h['untimed'] else ''}")
    p = o["price"]
    if o["kind"] == "make":
        out.append(f"a finished one fetches: {'at most ' if p['at_most'] else ''}{money(p['ntd'][1] if p['at_most'] else p['ntd'])}" + (", from asking prices only" if p["at_most"] else f", {p['sold']} seen sold") if p["ntd"] else "a finished one fetches: not known")
        out.append(f"who wants it: {o['demand']['says']}")
    for n, name in (("one", "one"), ("ten", "each of ten")):
        if (row := left_[n])["ntd"] and o["kind"] == "make":
            out.append(f"left on {name}{' if the one who asked takes it' if n == 'one' and left_['one_is_for'] == 'request' else ''}: {money(row['ntd'])}" + (f", {money(row['an_hour'])} an hour" if row["an_hour"] else ""))
    out += [f"to earn {o['yardstick']['says']} (NT${o['yardstick']['ntd']:g} an hour) each of ten has to fetch {money(left_['needs_ntd'])}"] if left_["needs_ntd"] and p["ntd"] and o["kind"] == "make" else []
    out += [f"what moves it most: {m['figure']}; what is left goes from {money(m['left'][0])} to {money(m['left'][1])}"] if (m := o["moves"]) else []
    out += ["before you sell, ask: " + " ".join(a["ask"] for a in o["way"]["ask"])] if o["for"] != "own" else []
    out += [f"nobody said whether it has: {', '.join(o['way']['unsaid'])}"] if o["way"]["unsaid"] and o["for"] != "own" else []
    out += [f"left out: {x['item'][:70]}: {x['why']}" for x in o["left_out"]]
    out += [o["broken"]] if o.get("broken") else []
    return [*out, f"({o['on']}) {o['claim_boundary']}"]
