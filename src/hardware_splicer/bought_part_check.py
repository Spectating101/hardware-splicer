"""Is what the shop sends the part the design draws, wires and drills for?

A real link at the right price passed designs with a rigid coupler for a soft one, a 2.5 mm plug for 2.1 and a socket for round pins (24 Dec 2026). So each
bought line's page (``shop_card``) is held against the list, the steps and the drawing. Three answers, never a pass: *wrong* (the page says another figure,
kind or price for the variant named, or the link shows no product), *look* (the design counts on something the page does not say in words), and nothing found.
The rest needs eyes: ``rows`` puts each page's own words and pictures beside what the design does with the part.
"""
from __future__ import annotations

import re
from pathlib import Path
from typing import Any

from . import price_evidence as pe, shop_card
from .design_papers import Line, Papers, sentences
from .suite_failure import Failure, failure

# What a design may count on in a part: (which part, the words that ask for it, words on the page that say so, words that say the opposite, in short)
CLAIMS = [(re.compile(part, re.I), re.compile(asks, re.I), re.compile(yes, re.I), re.compile(no, re.I), short) for part, asks, yes, no, short in (
    (r"\bcoupl(?:er|ing)\b(?!.*\b(?:cable|lead))", r"\b(?:soft|flexible|spring|jaw|helical|spiral)\b", r"彈性|撓性|柔性|梅花|膜片|繞線|彈簧|螺旋|flexible|spider", r"剛性|rigid", "soft, taking up what is out of line"),
    (r"\b(?:socket|jack)\b(?!.*\b(?:strip|pins?|holes)\b)", r"\bpanel\b|\b(?:in|through) (?:the|its) (?:hole|wall|lid|side)\b|\bnut\b|\bholes?\b[^.;]{0,30}\bfor the\b", r"面板|帶螺母|帶螺帽|螺紋|DC-?0?22|DC-?0?25|DC-?099|panel", r"免焊|接線端子|轉接|對接|公母", "one that is fixed in a panel's hole"),
    (r"\b(?:pin|header|socket)s? strip\b|\bheader\b|\bpin sockets?\b", r".", r"方孔|方針|杜邦", r"圓孔|圓針|圓P|machined|round.?hole", "made for the square pins of modules"),
    (r"\bboost|step-?up|buck|step-?down|converter\b", r"\bwithout (?:a |the )?USB|bare\b", r"無USB|不帶USB", r"USB", "without a USB socket on it"),
)]
_BY_USE = ("coupler", "coupling", "socket", "jack")  # what these must be stands in the steps, not in the list
# Parts whose shape decides whether the machine goes together: their pictures are worth a look. The rest (resistors, wire) are not.
_SHAPE = re.compile(r"\b(box|case|enclosure|coupl\w+|plug|socket|jack|gland|hose|pipe|elbow|brackets?|filter|fan|bearing|block|switch|supply|adapter|converter|step-(?:up|down)|boost|pump|clamp|clip|holder|hinges?|header|strip|belt|pulley|idler|cast[eo]rs?|"
                    r"wheel|mesh|motor|magnet|relay|knob|rod|rail|cup|connector|module|driver|basket|tray|cable|cord)\b", re.I)
_PLAIN = re.compile(r"^\W*(?:resistors?|capacitors?|ceramic cap|electrolytic|diode|transistor|led\b|leds\b|heat-?shrink|hook-?up wire|solder|jumper|dupont|1n\d|2n\d|perfboard|perforated|strip ?board|fuse \d|glass fuse|blade fuse|printed|3d print|plywood|wood\b|postage)|\bestimate\b", re.I)
_LISTS = re.compile(r"\b(?:biggo|feebee|findprice)\.", re.I)  # price comparers: every page of theirs is a search
_SEX = {"female": "母公", "male": "公母", "socket": "母公", "plug": "公母"}
_SIZES = re.compile(r"M\d\s*[x×*]\s*\d+", re.I)
_PLUG = re.compile(r"5\.5\s*(?:mm)?\s*[x×*X/]\s*(2\.[15])")
_BOX = re.compile(r"(?<![\d.])(\d{1,4}(?:\.\d+)?)\s*(?:mm|cm)?\s*[x×*X]\s*(\d{1,4}(?:\.\d+)?)\s*(?:mm|cm)?\s*[x×*X]\s*(\d{1,4}(?:\.\d+)?)(?!\s*[x×*X]?\d)")
_THREAD = re.compile(r"(?<![A-Za-z])M(\d(?:\.5)?)(?![\d.])", re.I)
_CODE = re.compile(r"[A-Za-z]+\d[A-Za-z0-9.\-*]*|\d+(?:\.\d+)?\s*[x×*X]\s*\d+(?:\.\d+)?|\d+(?:\.\d+)?\s?(?:mm|cm|V|A|W|P|GPH|kg|inch)\b|\d+[A-Z]{1,3}\b|(?<![\d.])\d{2,4}(?=mm|\b)", re.A)
_NOT = re.compile(r"\b(?:not|never|no|instead of|also sells|skip|do not swap for|alternative|if it fails|at (?=NT|http))\b[^.;()]*|https?://\S+", re.I)
_GLAND_MM = {"7": (3.0, 6.5), "9": (4.0, 8.0), "11": (5.0, 10.0), "13.5": (6.0, 12.0), "16": (10.0, 14.0), "21": (13.0, 18.0)}  # what each size clamps, from makers' tables
_CORD_MM = {(2, .3): 4.6, (3, .3): 4.8, (4, .3): 5.2, (5, .3): 5.6, (2, .5): 5.6, (3, .5): 5.9, (4, .5): 6.4, (5, .5): 7.0, (2, .75): 6.0, (3, .75): 6.4, (4, .75): 7.0, (5, .75): 7.8, (2, 1.0): 6.4, (3, 1.0): 6.8, (3, 1.25): 7.6, (2, 1.5): 7.4, (3, 1.5): 7.9}  # round sheathed cord (RVV, VCTF): typical outside
_CORES = re.compile(r"\b([2-5])\s*(?:[x×*]|cores?(?: of)?)\s*(0\.3|0\.5|0\.75|1\.0|1\.25|1\.5|1)\s*mm", re.I)
_CORD = re.compile(r"\b(?:cords?|cables?)\b[^.;|]{0,30}?\b(\d{1,2}(?:\.\d)?)(?:\s*(?:and|to|or)\s*(\d{1,2}(?:\.\d)?))?\s*mm\b(?!2)(?!\s*(?:long|hole|from|away|deep))|\b(\d{1,2}(?:\.\d)?)\s*mm\s+(?:thick\s+)?(?:cord|cable)\b", re.I)


def _short(text: str, most: int = 70) -> str:
    text = " ".join(text.split())
    return text if len(text) <= most else text[:most - 3].rsplit(" ", 1)[0] + "..."


def _codes(text: str) -> set[str]:
    text = re.sub(r"(\d+(?:\.\d+)?)\s*(?:cm|CM|公分)(?![A-Za-z²2])", lambda m: f"{float(m[1]) * 10:g}mm", text)
    text = re.sub(r"\bM(\d)\s*[x×*]\s*(0\.\d+|1\.[257]5?)\b", r"\1x\2", text)  # a thread with its pitch
    text = re.sub(r"(?<=[A-Za-z]{3})(?=\d\s*[x×*X]\s*\d)", " ", text)  # RVV5X0.5: a kind and a size
    return {re.sub(r"(?<=\d)MM$", "", re.sub(r"[\s\-]", "", c).upper().replace("×", "X").replace("*", "X")) for c in _CODE.findall(text)}


def _wanted(q: Line) -> str:
    """What the line says it is, without what it says it is not."""
    return _NOT.sub(" ", q.text)


def variant(q: Line, card: dict[str, Any]) -> tuple[dict[str, Any] | None, list[dict[str, Any]]]:
    """(the variant of the listing that the line names, those that it could be)."""
    kinds = card.get("variants") or []
    tiers = [(re.search(r"(\d+)\s*[~～-]\s*(\d+)\s*個?單價", v["name"]), v) for v in kinds]
    if kinds and all(m for m, _ in tiers):  # one thing, priced by how many are taken
        kinds = [v for m, v in tiers if int(m[1]) <= max(1, q.qty) <= int(m[2])] or kinds
    if len(kinds) < 2:
        return (kinds[0] if kinds else None), kinds
    said = [v for v in kinds if len(v["name"]) > 2 and re.sub(r"\s", "", v["name"]) in re.sub(r"\s", "", q.text)]
    if said:  # the list gives the variant in the shop's own words
        said = [max(said, key=lambda v: len(v["name"]))]
        return said[0], said
    wanted, common = _codes(_wanted(q)), set.intersection(*(_codes(v["name"]) for v in kinds))
    chosen = _codes(" ".join(re.findall(r"\b(?:choose|variant|ask for|take|version)\b[^.;]*", _wanted(q), re.I)))
    score = [len((_codes(v["name"]) - common) & wanted) + 2 * len((_codes(v["name"]) - common) & chosen) + sum(0.5 for w in ("female", "male", "socket", "plug") if _SEX[w][0] in v["name"] and _SEX[w][1] not in v["name"] and re.search(rf"\b{w}\b", _wanted(q).lower())) for v in kinds]
    best = [v for v, s in zip(kinds, score) if s == max(score)]
    return (best[0], best) if len(best) == 1 and max(score) >= 1 else (None, best if max(score) >= 1 else kinds)


def _price(q: Line, card: dict[str, Any], whole: bool) -> tuple[list[Failure], list[str]]:
    if q.price is None or q.estimate or not card.get("variants") or len(set(_SIZES.findall(q.name))) > 1:  # two sizes in one line have two prices
        return [], []
    one = q.price / q.qty if whole and q.qty else q.price
    near = lambda p: abs(p - one) <= max(1.0, 0.03 * p) or whole and abs(p - q.price) <= 1.0  # noqa: E731
    named, could = variant(q, card)
    at = f"parts list, {_short(q.name, 50)}"
    halves = {side: [v["ntd"] for v in card["variants"] if re.search(mark, v["name"])] for side, mark in (("socket", r"-?F\b|母"), ("plug", r"-?M\b|公"))}
    if re.search(r"\b(?:pair|both halves|one F and one M|plug and socket)\b", q.text, re.I) and all(halves.values()) and not any(re.search(r"一對|1對|pair|公母|公\+母", v["name"], re.I) for v in card["variants"]):
        both = min(halves["socket"]) + min(halves["plug"])
        if one < both - 1:
            return [failure(f"bought part: {_short(q.name)}: the shop sells each half by itself, NT${min(halves['socket']):g} and NT${min(halves['plug']):g}, and the list pays NT${one:g} for the pair", at=at, off=f"NT${both - one:g}", passes="both halves are counted")], []
    if named and one > 4 * named["ntd"]:  # sold by the gram or the metre
        return [], []
    if named and one < named["ntd"] and not near(named["ntd"]):  # more than the page asks is only the safe side
        others = [v["name"] for v in card["variants"] if near(v["ntd"])]
        return [failure(f"bought part: {_short(q.name)}: the list says NT${one:g}; on the page \"{_short(named['name'], 50)}\" is NT${named['ntd']:g}" + (f", and NT${one:g} is \"{_short(others[0], 40)}\"" if others else ""), at=at,
                        off=f"NT${named['ntd'] - one:g} each", passes="the price of the variant the design uses")], []
    prices = sorted({v["ntd"] for v in could})
    if not named and len(prices) > 1 and prices[-1] > max(prices[0] * 1.15, one + 1):  # whoever counted the dearest is on the safe side
        return [], [f"{_short(q.name)}: the page has {len(could)} variants from NT${prices[0]:g} to NT${prices[-1]:g} ({_short('; '.join(v['name'] for v in could), 90)}); the list does not say which one"]
    return [], []


def _figures(q: Line, card: dict[str, Any], p: Papers) -> tuple[list[Failure], list[str]]:
    named, _ = variant(q, card)
    page = f"{named['name'] if named else ''} {card['name']} {'' if named else ' '.join(v['name'] for v in card['variants'])}"
    everything = f"{page} {card['says']}"
    wanted, at = _wanted(q), f"parts list, {_short(q.name, 50)}"
    fails, look = [], []

    def wrong(what: str, passes: str = "") -> None:
        fails.append(failure(f"bought part: {_short(q.name)}: {what}", at=at, passes=passes or "a product whose page gives the figure the design uses"))

    if want := set(_PLUG.findall(wanted)):
        have = set(_PLUG.findall(everything))
        if have and not want & have:
            wrong(f"the design uses a 5.5 x {min(want)} mm plug, the page says 5.5 x {min(have)}")
        elif "2.1" in want and "2.5" in have and re.search(r"(?:適用|通用|兼容)[^,;，。]{0,8}2\.1", everything):
            wrong("the plug is 5.5 x 2.5 mm, which the page only calls fit for 2.1: in a 2.1 mm socket's place it wants the 2.5 mm one, or its middle pin is loose")
        elif not have:
            look.append(f"{_short(q.name)}: the page does not say 2.1 or 2.5 mm for the plug's middle")
    if (dims := [sorted(map(float, m), reverse=True) for m in _BOX.findall(q.name)]) and not re.search(r"screw|bolt|mesh|sheet|wood|board\b", q.name, re.I):
        inside = _BOX.findall(card["says"]) if re.search(r"\b(?:box|case|enclosure)\b", q.name, re.I) else []  # elsewhere the text gives the carton's size
        have = [sorted((float(x) * k for x in m), reverse=True) for m in _BOX.findall(page) or inside for k in (1, 10)]
        if have and not any(all(abs(a - b) <= max(2.0, 0.06 * b) for a, b in zip(h, d)) for h in have for d in dims):
            shown = min(have, key=lambda h: sum(abs(a - b) for a, b in zip(h, dims[0])))
            wrong(f"the design has it {' x '.join(f'{v:g}' for v in dims[0])} mm, the page {' x '.join(f'{v:g}' for v in shown)}")
        elif not have:
            look.append(f"{_short(q.name)}: the page gives no size in words; the design needs {' x '.join(f'{v:g}' for v in dims[0])} mm")
    if (want := {m for m in _THREAD.findall(q.name)}) and re.search(r"screw|bolt|nut|washer|spacer|standoff|float|gland", q.name, re.I):
        have = set(_THREAD.findall(everything))
        if have and not want & have:
            wrong(f"the design needs M{', M'.join(sorted(want))}, the page has M{', M'.join(sorted(have))}")
    if m := re.search(r"\bPG\s?(\d+(?:\.5)?)\b", q.name, re.I):
        said = re.search(r"(\d+(?:\.\d+)?)\s*(?:mm)?\s*[-~～至]\s*(\d+(?:\.\d+)?)\s*(?:mm|MM|毫米)", page)
        low, high = (float(said[1]), float(said[2])) if said and float(said[2]) < 40 else _GLAND_MM.get(m[1], (0.0, 0.0))
        cords = {f"{c} x {a} mm2 cable": _CORD_MM.get((int(c), float(a)), 0.0) for c, a in _CORES.findall("\n".join(q2.name for q2 in p.lines if q2.role == "part" and re.search(r"round|sheath|RVV", q2.text, re.I)))}
        cords |= {f"{v} mm cord or cable": float(v) for m2 in _CORD.finditer(p.all_text) for v in m2.groups() if v and 2.5 <= float(v) <= 16}
        if high and (over := {n: d for n, d in cords.items() if d > high + 0.2}):
            thick = max(over, key=lambda n: over[n])
            wrong(f"PG{m[1]} clamps {low:g} to {high:g} mm, and the design has a {thick}{'' if thick.startswith(f'{over[thick]:g}') else f', about {over[thick]:g} mm thick'}", "a gland whose range holds the cable that goes through it")
    from .price_clerk import _VOLTS, _other_volts
    if _VOLTS.search(q.name) and _VOLTS.search(page) and _other_volts({"item": q.name}, page):
        wrong(f"the design asks for {_VOLTS.search(q.name)[0].strip()}, the page says {', '.join(dict.fromkeys(m[0].strip() for m in _VOLTS.finditer(page)))}")
    return fails, look


def _claims(q: Line, card: dict[str, Any], p: Papers) -> tuple[list[Failure], list[str]]:
    named, _ = variant(q, card)
    page = f"{named['name'] if named else ' '.join(v['name'] for v in card['variants'])} {card['name']} {card['says']}"
    fails, look = [], []
    head = re.split(r"[,(;]", q.name)[0]  # what it is; the rest says what is on it
    for part, asks, yes, no, short in CLAIMS:
        if not part.search(head) or re.match(r"\W*(?:lead|cable|cord)\b", head, re.I):
            continue
        key = part.search(head)[0].lower()
        about = [q.text] + ([s for _, s in sentences(p.all_text) if re.search(rf"\b{re.escape(key)}", s, re.I)] if key in _BY_USE else [])
        said = next((s for s in about if asks.search(_NOT.sub(" ", s))), None)
        if said is None or yes.search(page):
            continue
        if hit := no.search(page):
            fails.append(failure(f"bought part: {_short(q.name)}: the design counts on it being {short}, and the page says \"{_short(page[max(0, hit.start() - 14):hit.end() + 14], 40)}\"", at=f"parts list, {_short(q.name, 50)}", passes="a product of the kind the design uses, or a design that uses this one"))
        else:
            look.append(f"{_short(q.name)}: the design counts on it being {short}; the page does not say so in words")
    return fails, look


def uses(q: Line, p: Papers, solids: list[dict[str, Any]], most: int = 6) -> list[str]:
    """What the papers and the drawing do with this part."""
    words = [w for w in re.findall(r"[A-Za-z][\w-]{2,}", re.split(r"[(,;]", q.name)[0]) if w.lower() not in ("with", "the", "and", "for", "from", "type", "new", "small", "black", "white", "red", "version", "module", "board", "mm")]
    if not words:
        return []
    codes = [w for w in words if re.search(r"\d", w) and len(w) > 3]
    head = codes or words[-2:]
    hit = lambda s: sum(bool(re.search(rf"\b{re.escape(w)}", s, re.I)) for w in head)  # noqa: E731
    told = sorted(((hit(s), -i, s) for i, (_, s) in enumerate(sentences(p.all_text)) if hit(s) and re.search(r"\d|hole|fit|through|plug|screw|glue|mount|side|inside", s)), reverse=True)[:most]
    out = [_short(s, 260) for _, _, s in told]
    drawn = [b for b in solids if any(len(w) > 3 and w.lower() in b["name"].lower().replace("_", " ") for w in head)][:4]
    return out + [f"3D model: {b['name']} is {' x '.join(f'{v:g}' for v in b['size'])} mm" for b in drawn]


def check(p: Papers, solids: list[dict[str, Any]], ask: bool = True) -> dict[str, Any]:
    """{found, look, rows}. ``ask``: open pages that are not kept; without it only what is kept is read."""
    found: list[Failure] = []
    rows: list[dict[str, Any]] = []
    cards: dict[str, dict[str, Any]] = {}
    for q in p.bought():
        if q.link and q.link not in cards:
            cards[q.link] = {} if _LISTS.search(q.link) or pe.read_link(q.link)["kind"] != "product" else shop_card.kept(q.link, ask=ask) or {"why": "nobody has opened the page yet"}
    if not any(q.role == "total" for q in p.lines):  # nothing in the list says whether a price is for one or for the line: the shop's own does
        votes = [abs(q.price / q.qty - v) <= 0.6 for q in p.bought() if q.price and q.qty > 1 and (named := variant(q, cards.get(q.link) or {})[0]) and (v := named["ntd"]) and (abs(q.price - v) <= 0.6) != (abs(q.price / q.qty - v) <= 0.6)]
        p.whole_lines = p.whole_lines or sum(votes) > len(votes) / 2
    for q in p.bought():
        if not q.link:
            continue
        card = cards[q.link]
        row = {"part": q.name, "link": q.link, "look": [], "wrong": [], "note": q.note, "uses": uses(q, p, solids)}
        if not card:
            fails = [failure(f"bought part: {_short(q.name)}: the link is a search or a list, so nobody has seen the part that will come", at=f"parts list, {_short(q.name, 50)}", passes="the page of one product, with the variant to choose")]
        elif not card.get("name"):
            rows.append(row | {"unread": card["why"]})
            continue
        else:
            fails = []
            for got in (_price(q, card, p.whole_lines), _figures(q, card, p), _claims(q, card, p)):
                fails += got[0]
                row["look"] += got[1]
            named = variant(q, card)[0]
            row |= {"page": card["name"], "seller": card.get("seller") or "", "variants": [f"{v['name']} NT${v['ntd']:g}" for v in ([named] if named else card["variants"])][:24], "says": card["says"], "pictures": card["pictures"]}
        found += fails
        rows.append(row | {"wrong": [str(f) for f in fails]})
    return {"found": found, "look": [s for r in rows for s in r["look"]], "rows": rows}


def sheets(rows: list[dict[str, Any]], into: Path) -> None:
    """One sheet of pictures for each part whose shape matters; its path goes into the row."""
    into.mkdir(parents=True, exist_ok=True)
    for i, r in enumerate(rows, 1):
        if r.get("pictures") and _SHAPE.search(r["part"]) and not _PLAIN.search(r["part"]):
            name = re.sub(r"[^a-z0-9]+", "-", r["part"].lower())[:36].strip("-")
            if got := shop_card.sheet(shop_card.pictures({"pictures": r["pictures"], "url": r["link"]}, shop_card.cache_folder() / "pictures"), into / f"{i:02d}-{name}.jpg"):
                r["sheet"] = str(got)
