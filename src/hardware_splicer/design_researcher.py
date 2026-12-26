"""Look up the best designs of a kind before anything is designed, and keep only what their pages really say.

    PYTHONPATH=src python -m hardware_splicer.design_researcher request.txt [--model neon] [--account b]

A model that is not the designer reads the request and names the products people hold up as the best of that kind, what each does
well, and the pages that say so. A model also misremembers sizes and invents links. So HS opens every page itself:

* a **product** is kept when a page HS opened names it. Its size is kept only when those figures stand on that page next to a unit
  of length; otherwise the product stays, with its size "not confirmed".
* a **lesson** ("the tank lifts out from the front, so it can be filled at the sink") is kept as *shown* when the quoted words are on
  a page HS opened, and otherwise as *opinion*, said to be the model's own. An opinion may inspire a designer; it binds nobody.

What comes out goes in the brief before any CAD: whom to learn from, what they share, where they differ, and what to avoid. It cannot
say what is beautiful, and it does not judge the design that follows; ``form_check`` and a person do that.
"""
from __future__ import annotations

import argparse
import html
import ipaddress
import json
import os
import re
import socket
import stat
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any, Callable
from urllib.parse import quote, urljoin, urlsplit

from . import source_terms
from .request_reader import _DOLLAR, _flat, _loads
from .state_paths import scratch_dir

SCHEMA = "hardware_splicer.design_researcher.v1"
MAX_PAGE_BYTES = 3_000_000
PROMPT = """You are a senior industrial designer doing research before a new product is drawn. Read the client's request below, then name the
products to learn from. Search the web if you can.

1. "kind": what kind of object this is, in a few words, and "used": where it stands or how it is held and what the person does with it all day.
2. "products": 5 to 7 real products of that kind, or of the nearest kind that solves the same problem for the hand, the room or the eye. Choose
   ones known for good design: best sellers, award winners, ones reviewers praise. Mix makers. Look beyond the obvious category when another one
   solved the same problem better. For each: "name", "maker", "why" (what it does better than others, one sentence about the person using it),
   "size_mm" [width, depth, height] or null, "mass_g" or null, and "pages": 2 or 3 full URLs most likely to state its size or describe its design: the
   maker's own product, support or specification page first, then a known review or teardown. HS opens each one, so give pages you are sure exist.
3. "lessons": 4 to 7 things the good ones do that this design should do too. Concrete and checkable ("the display tilts up to someone standing"),
   never "clean lines" or "user friendly". For each: "says", "products" (at least two of the names above), "why", and "page" and "quote" (words copied
   from that page) if you have them, else null.
4. "choices": 1 to 3 points where good products differ, each {{"between": ["...", "..."], "gives_up": ["...", "..."]}}: these are the real alternatives.
5. "avoid": 2 to 4 mistakes that make objects of this kind look home-made or feel bad to use.

Do not suggest copying logos or brand marks. Answer with JSON only:
{{"kind": "", "used": "", "products": [], "lessons": [], "choices": [], "avoid": []}}

=== REQUEST ===
{request}"""


# ------------------------------------------------------------------------------------------------------------ pages

def in_room() -> bool:
    """Whether this runs behind the walls of ``work_wall``: told by the socket that is the only way out there, not by a setting."""
    return stat.S_ISSOCK(os.stat("/hs/net/read.sock").st_mode) if os.path.exists("/hs/net/read.sock") else False


def _public(url: str) -> bool:
    """Only the open web: a model's link must not make HS read this machine or its network."""
    parts = urlsplit(url)
    if parts.scheme not in ("http", "https") or not parts.hostname or parts.port not in (None, 80, 443) or parts.username:
        return False
    if in_room():
        # No names can be looked up in here and nothing can be reached but HS's reader, which looks the name up outside and refuses this machine and the house
        # itself, at every request and so after every redirect (work_web.public). What is plainly not the open web is refused here already.
        try:
            return ipaddress.ip_address(parts.hostname).is_global
        except ValueError:
            return parts.hostname != "localhost" and not parts.hostname.endswith((".localhost", ".local", ".internal"))
    try:
        found = {info[4][0] for info in socket.getaddrinfo(parts.hostname, None)}
    except OSError:
        return False
    return bool(found) and all(ipaddress.ip_address(a.split("%")[0]).is_global for a in found)


def _introduce(url: str) -> dict[str, str]:
    """Wikipedia wants to know whom to reach about a reader; no other site is told."""
    contact = os.environ.get("HARDWARE_SPLICER_CONTACT", "").strip()
    host = urlsplit(url).hostname or ""
    return {"User-Agent": f"design-research/1.0 ({contact})"} if contact and (host == "wikipedia.org" or host.endswith(".wikipedia.org")) else {}


def fetch(url: str, timeout_s: float = 20.0) -> str | None:
    """A page's visible text, or None. Every redirect is held to the same rule as the first address."""
    import httpx

    try:
        with httpx.Client(timeout=timeout_s, follow_redirects=False, headers={"User-Agent": "Mozilla/5.0 (compatible; design-research/1.0)", "Accept-Language": "en"}) as client:
            for _ in range(5):
                if source_terms.barred(url) or not _public(url):
                    return None
                with client.stream("GET", url, headers=_introduce(url)) as r:
                    if r.is_redirect:
                        url = urljoin(url, r.headers.get("location", ""))
                        continue
                    if r.status_code != 200 or "html" not in r.headers.get("content-type", "html"):
                        return None
                    data = b""
                    for chunk in r.iter_bytes():
                        data += chunk
                        if len(data) > MAX_PAGE_BYTES:
                            break
                    return visible(data.decode(r.encoding or "utf-8", "replace"))
    except (httpx.HTTPError, ValueError, UnicodeError):
        return None
    return None


_ASKING = threading.Lock()
_NEXT = [0.0]
_KEPT = Path(scratch_dir()) / "design_research" / "wikipedia.json"


def _titles(query: str) -> list[str]:
    """Wikipedia's page titles for a search. Wikipedia turns away automated readers that give no way to reach their owner, so HS asks
    only where the owner has chosen to give one (``HARDWARE_SPLICER_CONTACT``, an address or a page): one question at a time, spaced out, and never the same one twice. When it says it has
    been asked too often HS stops asking for a while rather than trying again."""
    import httpx

    contact = os.environ.get("HARDWARE_SPLICER_CONTACT", "").strip()
    if not contact:
        return []
    with _ASKING:
        try:
            kept = json.loads(_KEPT.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            kept = {}
        if query in kept:
            return kept[query]
        if time.time() < _NEXT[0] - 30:  # told to wait longer than this build should
            return []
        time.sleep(max(0.0, _NEXT[0] - time.time()))
        try:
            r = httpx.get("https://en.wikipedia.org/w/api.php", params={"action": "query", "list": "search", "srsearch": query, "srlimit": 3, "format": "json"},
                          headers={"User-Agent": f"design-research/1.0 ({contact})"}, timeout=15)
            if r.status_code in (403, 429):
                wait = r.headers.get("retry-after", "")
                _NEXT[0] = time.time() + (min(3600, int(wait)) if wait.isdigit() else 600)
                return []
            hits = [h["title"] for h in r.json()["query"]["search"]]
        except (httpx.HTTPError, ValueError, KeyError):
            _NEXT[0] = time.time() + 5
            return []
        _NEXT[0] = time.time() + 1.5
        _KEPT.parent.mkdir(parents=True, exist_ok=True)
        _KEPT.write_text(json.dumps({**kept, query: hits}, ensure_ascii=False, indent=0), encoding="utf-8")
        return hits


def look_up(name: str, maker: str = "") -> list[str]:
    """Pages about a product that HS finds by itself, on Wikipedia: models give few links, and some of those are invented."""
    words = {w for w in _flat(name).split() if w not in _COMMON}
    hits = _titles(name if maker.lower() in name.lower() else f"{maker} {name}")
    # the page has to be about the product: a page that only mentions it says nothing about its design
    good = [t for t in hits if len(words & set(_flat(t).split())) >= max(1, len(words) // 2)]
    return ["https://en.wikipedia.org/wiki/" + quote(t.replace(" ", "_")) for t in good[:2]]


def visible(page: str) -> str:
    page = re.sub(r"(?is)<(script|style|noscript|svg)\b.*?</\1>", " ", page)
    return " ".join(html.unescape(re.sub(r"(?s)<[^>]+>", " ", page)).split())


# --------------------------------------------------------------------------------------------- what the pages really say

_UNIT_MM = {"mm": 1.0, "cm": 10.0, "in": 25.4, "inch": 25.4, "inches": 25.4, '"': 25.4, "″": 25.4, "”": 25.4}


def _lengths(text: str) -> list[float]:
    """Every length a page states, in mm: "165 mm", and the figures of "158.4 x 72.8 x 8.9 mm"."""
    out: list[float] = []
    n = r"\d{1,4}(?:[.,]\d{1,3})?"
    unit = r"(mm|cm|inches|inch|in|\"|″|”)(?![a-z])"
    for m in re.finditer(rf"((?:{n}\s*(?:mm|cm|in|\"|″|”)?\s*(?:\([^)]{{0,16}}\)\s*)?(?:[wdhl]\w{{0,6}}\s*)?[x×*,/]\s*)*{n})\s*(?:\([^)]{{0,16}}\)\s*)?{unit}", text, re.I):
        k = _UNIT_MM[m.group(2).lower()]
        out += [float(v.replace(",", ".")) * k for v in re.findall(n, m.group(1))]
    return out


def _size_on(size: Any, text: str) -> bool:
    if not isinstance(size, list) or len(size) != 3 or not all(isinstance(v, (int, float)) and not isinstance(v, bool) and v > 0 for v in size):
        return False
    said = _lengths(text)
    return all(any(abs(v - s) <= max(1.0, 0.015 * v) for s in said) for v in size)


_COMMON = {"the", "and", "with", "for", "pro", "mini", "plus", "smart", "original", "classic", "series", "new"}


def _named_on(name: str, text: str) -> bool:
    words = [w for w in _flat(name).split() if w not in _COMMON]
    page = set(_flat(text).split())
    if any(w not in page for w in words if any(c.isdigit() for c in w)):
        return False  # "Smart Shades 2" is not on a page about the Smart Shades 3
    return bool(words) and sum(w in page for w in words) >= max(1, round(0.7 * len(words)))


_TRIPLE = re.compile(r"(\d{1,3}(?:\.\d{1,2})?)\s*(?:mm\s*)?(?:\([^)]{0,16}\)\s*)?[x\u00d7]\s*(\d{1,3}(?:\.\d{1,2})?)\s*(?:mm\s*)?(?:\([^)]{0,16}\)\s*)?[x\u00d7]\s*(\d{1,3}(?:\.\d{1,2})?)\s*mm")


def _first_size(text: str) -> list[float] | None:
    """The first three-sided size in mm a page gives; it may be one variant of several, and is labelled so."""
    m = _TRIPLE.search(text)
    return [float(v) for v in m.groups()] if m else None


def verify(data: dict[str, Any], get: Callable[[str], str | None] = fetch, find: Callable[[str, str], list[str]] = look_up) -> dict[str, Any]:
    """The research held to its pages: products and lessons with where each was seen, and what was dropped."""
    def text(v: Any, n: int = 300) -> str:
        return " ".join(str(v or "").split())[:n]

    rows = [p for p in data.get("products") or [] if isinstance(p, dict) and text(p.get("name"))][:8]
    lessons = [q for q in data.get("lessons") or [] if isinstance(q, dict) and text(q.get("says"))][:10]
    with ThreadPoolExecutor(max_workers=4) as pool:
        found = list(pool.map(lambda p: find(text(p["name"], 120), text(p.get("maker"), 80)), rows))
    for p, more in zip(rows, found):
        p["pages"] = list(dict.fromkeys([u for u in (p.get("pages") or [])[:3] if isinstance(u, str)] + more))
    urls = [u for p in rows for u in p["pages"]] + [str(q["page"]) for q in lessons if isinstance(q.get("page"), str)]
    urls = list(dict.fromkeys(urls))[:30]
    with ThreadPoolExecutor(max_workers=6) as pool:
        pages = {u: t for u, t in zip(urls, pool.map(get, urls)) if t}
    products, dropped = [], []
    for p in rows:
        name = text(p["name"], 120)
        seen = [u for u in p["pages"] if u in pages and _named_on(name, pages[u])]
        if not seen:
            dropped.append({"product": name, "why": "no page HS could open names it"})
            continue
        sized = next((u for u in seen if _size_on(p.get("size_mm"), pages[u])), None)
        products.append({"name": name, "maker": text(p.get("maker"), 80), "why": text(p.get("why")), "seen_at": seen[0],
                         "size_mm": [float(v) for v in p["size_mm"]] if sized else None, "size_from": sized})
        if not sized:  # the model's figure is not on the page; the page's own is worth more than a guess
            for u in seen:
                if (own := _first_size(pages[u])) is not None:
                    products[-1].update(size_mm=own, size_from=u, size_note="the first size its page gives; it may be one version of several")
                    break
    names = {p["name"] for p in products}
    kept = []
    for q in lessons:
        by = [n for n in map(lambda v: text(v, 120), q.get("products") or []) if n in names]
        if not by:
            dropped.append({"lesson": text(q["says"]), "why": "none of the products it names was confirmed"})
            continue
        page, quote = q.get("page"), _flat(str(q.get("quote") or ""))
        shown = isinstance(page, str) and page in pages and len(quote) >= 12 and quote in _flat(pages[page])
        kept.append({"says": text(q["says"]), "why": text(q.get("why")), "products": by, "basis": "shown" if shown else "opinion",
                     **({"page": page, "quote": text(q["quote"])} if shown else {})})
    choices = [{"between": [text(v) for v in c.get("between") or []][:3], "gives_up": [text(v) for v in c.get("gives_up") or []][:3]}
               for c in data.get("choices") or [] if isinstance(c, dict) and len(c.get("between") or []) >= 2][:3]
    return {"kind": text(data.get("kind"), 120), "used": text(data.get("used")), "products": products, "lessons": kept, "choices": choices,
            "avoid": [text(v) for v in data.get("avoid") or [] if text(v)][:5], "dropped": dropped, "pages_opened": len(pages), "pages_given": len(urls)}


def research(request: str, *, ask: Callable[[str], Any] | None = None, get: Callable[[str], str | None] = fetch, model: str = "neon", account: str = "") -> dict[str, Any]:
    if not request.strip():
        raise ValueError("request must not be empty")
    if ask is None:
        from .salvage_judge import gemini_ask

        ask = gemini_ask(model, account, thinking="medium", timeout_s=600)
    base = {"schema_version": SCHEMA}
    try:
        reply = ask(PROMPT.format(request=request.strip()).replace("$", _DOLLAR))
    except Exception as exc:  # no research is a reported state; the build goes on without it and says so
        return {**base, "ran": False, "why": f"no model answered ({type(exc).__name__}: {str(exc)[:200]})"}
    content = reply.get("text") or reply.get("content") or "" if isinstance(reply, dict) else str(reply or "")
    data = _loads(str(content).replace(_DOLLAR, "$"))
    if data is None or not isinstance(data.get("products"), list):
        return {**base, "ran": False, "why": "the model's reply was not the JSON asked for"}
    got = verify(data, get)
    if not got["products"]:
        return {**base, "ran": False, "why": "none of the products named could be confirmed on a page", "dropped": got["dropped"]}
    return {**base, "ran": True, **got}


def brief_section(r: dict[str, Any]) -> str:
    """The research, for the designer, before any CAD."""
    if not r.get("ran"):
        return ""
    lines = ["## The best designs of this kind", "", f"This is {r['kind']}. {r['used']}".strip(), "",
             "Another model researched these before you; HS opened the pages. Pick the one your contents and use come closest to as your starting point, borrow from the",
             "others, and write in `design/form.md`: which you follow, which lesson you took from each, where you differ and why. Never copy a logo or brand mark.", ""]
    for p in r["products"]:
        size = " x ".join(f"{v:g}" for v in p["size_mm"]) + " mm" + (f" ({p['size_note']})" if p.get("size_note") else "") if p["size_mm"] else "size not confirmed"
        lines.append(f"- **{p['name']}** ({p['maker']}), {size}: {p['why']} ({p['size_from'] or p['seen_at']})")
    lines += ["", "What the good ones do:", ""]
    lines += [f"- {q['says']} {q['why']} ({', '.join(q['products'])}; " + (f"\"{q['quote']}\", {q['page']})" if q["basis"] == "shown" else "the researcher's opinion, not found on a page)") for q in r["lessons"]]
    if r["choices"]:
        lines += ["", "Where good ones differ (your real alternatives):", ""]
        lines += [f"- {' or '.join(c['between'])}. Gives up: {'; '.join(c['gives_up'])}" for c in r["choices"]]
    if r["avoid"]:
        lines += ["", "What makes this kind of object look home-made:", "", *(f"- {v}" for v in r["avoid"])]
    return "\n".join(lines) + "\n"


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("request", type=Path)
    ap.add_argument("--model", default="neon")
    ap.add_argument("--account", default="")
    ns = ap.parse_args(argv)
    got = research(ns.request.read_text(encoding="utf-8"), model=ns.model, account=ns.account)
    print(json.dumps(got, indent=1, ensure_ascii=False))
    return 0 if got["ran"] else 1


if __name__ == "__main__":
    sys.exit(main())
