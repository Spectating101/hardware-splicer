"""Is what the shop sells what the line asks for: the same kind of thing, long enough, big enough, as many?

A shared word is not enough. On 24 Dec 2026 a five-compartment underwear box from PChome stood in a design as its project box and a 150 mm lead as "1 m of
cable", both "found" at the right price, because the shop's title held the word for box and the word for wire. ``compare`` holds a line against the shop's title
(and the names of its variants) at the time it is priced. ``wrong``: the title says another thing or another figure. ``look``: the title leaves it open, so a
person has to look at the page. Neither (None) means only that no contradiction was seen.
"""
from __future__ import annotations

import re
from typing import Any

# Things of the household. A line that wants one says so itself ("lunch box as the case"); a line that wants a part of a machine does not mean these.
_HOUSE = re.compile(r"內衣|内衣|內褲|襪|袜|首飾|飾品|珠寶|便當|餐盒|保鮮|食品|零食|茶葉|化妝|美妝|口紅|面紙|衛生紙|藥盒|藥丸|鞋盒|衣物|衣櫃|玩具收納|文具|筆筒|禮盒|喜糖|寵物|"
                    r"\b(?:underwear|lingerie|socks?|jewel\w*|lunch|bento|cosmetic|makeup|tissue|pill|gift|shoe|toy storage)\b", re.I)
_HOUSE_EN = re.compile(r"\b(?:storage|organi[sz]er|lunch|food|pill|gift|jewel\w*|cosmetic|drawer|household|kitchen|toy|shoe)\b|收納|便當|餐盒|保鮮|禮盒", re.I)
_BOX = re.compile(r"\b(?:enclosure|project box|junction box|box|housing)\b", re.I)
_NOT_THE_BOX = re.compile(r"\b(?:cable|wire|lead|gear|fuse|battery|relay|switch|tool|pump|terminal|tape|glue|fan|bearing)[ -]?(?:box|case|housing)|\bin (?:its|a|the) (?:\w+ )?(?:box|case)|\bbox(?:ed)? of\b|\bpillow|\b(?:button|switch|knob|lid|cover|hinge|latch|lamp|light|sensor)s?$", re.I)
_CASED = re.compile(r"接線盒|接线盒|防水盒|分線盒|控制盒|儀表|仪表|機殼|机壳|外殼|外壳|殼體|壳体|配電|電氣盒|電源盒|電子盒|電子盒|按鈕盒|開關盒|實驗盒|塑膠盒|塑料盒|ABS|enclosure|project|junction|case", re.I)
_STORAGE = re.compile(r"收納|收纳|儲物|整理盒|抽屜|分格|storage|organi[sz]er", re.I)
_LONG = re.compile(r"\b(?:cables?|cords?|wires?|leads?|hoses?|tub(?:e|ing)|ropes?|strips?|belts?|chains?|profiles?|extrusions?|sleev(?:e|ing)|rods?|flex)\b", re.I)
_NOT_LONG = re.compile(r"\b(?:tapes?|glands?|ties|clips?|clamps?|crimps?|strippers?|connectors?|terminals?|holders?|led strip lights?|lugs?|adhesive|fixing|reels?|header|terminal strip|pin strip|spiral)\b", re.I)
_M_ASKED = re.compile(r"(?<![\d.x×*/])(\d+(?:\.\d+)?)\s*(m|cm|mm|metres?|meters?)\b(?!\s*(?:[x×*²2/]|across|thick|wide|dia|outside|inside|OD|ID|bore|hole|pitch|spacing|high|deep|sq))", re.I)
_LENGTH = {"m": 1000.0, "metre": 1000.0, "metres": 1000.0, "meter": 1000.0, "meters": 1000.0, "cm": 10.0, "mm": 1.0}
_M_SOLD = re.compile(r"(?<![\d.A-Za-z])(\d+(?:\.\d+)?)\s*(?:(米|公尺|M(?![A-Za-z\d*xX])|m(?![A-Za-z²\d])|meters?|metres?)|(公分|厘米|cm|CM|Cm))|(?:長度?|长度?|全長|線長)\s*[:：]?\s*(\d+(?:\.\d+)?)\s*(mm|MM|毫米|cm|CM|公分|m(?!m)|M(?!M)|米)|(?<![\d.])(\d+(?:\.\d+)?)\s*(?:mm|MM|毫米)\s*(?:長|长)")
_BY_THE = re.compile(r"(?:1|一|每|/)\s*(?:米|公尺|M\b|m\b)|米價|零售|裁切|剪|客製|定製|訂製|長度可選|多種長度|多規格|多種規格|per met", re.I)
_PIECES = re.compile(r"(?<![\d.])(\d{1,4})\s*(?:入|個裝|顆裝|片裝|支裝|條裝|根裝|隻裝|只裝|對裝|包裝|pcs\b|PCS|pieces|個/包|顆/包|支/包|條/包|根/包|個一包|支一組|件組|件套)|[(（]\s*(\d{1,4})\s*(?:個|顆|只|支|片|條|根|入|對)")
_DIMS = re.compile(r"(?<![\d.])(\d{1,4}(?:\.\d+)?)\s*(mm|cm)?\s*[x×*X]\s*(\d{1,4}(?:\.\d+)?)\s*(mm|cm)?\s*[x×*X]\s*(\d{1,4}(?:\.\d+)?)\s*(mm|cm|MM|CM|公分)?")
_THREAD = re.compile(r"(?<![A-Za-z])M(\d{1,2}(?:\.5)?)(?![\d.])", re.I)
_SCREWS = re.compile(r"\b(?:screws?|bolts?|nuts?|washers?|standoffs?|spacers?|inserts?|threaded rod)\b", re.I)
_PLUGGED = re.compile(r"帶插頭|带插头|插頭線|電源插頭|with (?:a )?plug", re.I)
_PLUG_ASKED = re.compile(r"plug|cord set|mains lead|power cord|插頭", re.I)


def _text(line: dict[str, Any]) -> str:
    return " ".join(str(line.get(k) or "") for k in ("item", "description", "name", "part", "find"))


def _item(line: dict[str, Any]) -> str:
    return str(line.get("item") or line.get("description") or line.get("name") or line.get("part") or "")


def _head(line: dict[str, Any]) -> str:
    """What the thing is, without what it is for or what is on it."""
    return re.split(r"\s*[(,;:]|\s+(?:for|to|with|from|in|on|of|that|which|holding|against)\s+", _item(line), maxsplit=1)[0]


def _show(mm: float) -> str:
    return f"{mm / 1000:g} m" if mm >= 1000 else f"{mm / 10:g} cm" if mm >= 100 else f"{mm:g} mm"


def length_asked(line: dict[str, Any]) -> float | None:
    """How long a cable, tube or rod has to be, in mm, where the line says so. A thickness is no length."""
    item = _item(line)
    head = _head(line)
    if not _LONG.search(head) or _NOT_LONG.search(head) or len(re.findall(r"\d+(?:\.\d+)?\s*[x×*]\s*\d", item)) > 1:
        return None
    if re.search(r"\bhalf a met", item, re.I):
        return 500.0
    said = [float(v) * _LENGTH[u.lower()] for v, u in _M_ASKED.findall(item)]
    said = [v for v in said if v >= 60]  # below that it is a thickness, or a stub that every listing covers
    return max(said) if said else None


def lengths_sold(title: str) -> list[float]:
    out = []
    for m in _M_SOLD.finditer(title):
        if m[1]:
            out.append(float(m[1]) * (1000.0 if m[2] else 10.0))
        elif m[4]:
            out.append(float(m[4]) * {"mm": 1.0, "MM": 1.0, "毫米": 1.0, "cm": 10.0, "CM": 10.0, "公分": 10.0}.get(m[5], 1000.0))
        elif m[6]:
            out.append(float(m[6]))
    return [v for v in out if 5 <= v <= 200_000]


def _dims(text: str) -> list[list[float]]:
    out = []
    for m in _DIMS.finditer(text):
        unit = (m[6] or m[4] or m[2] or "").lower()
        out.append(sorted((float(v) * (10.0 if unit in ("cm", "公分") else 1.0) for v in (m[1], m[3], m[5])), reverse=True))
    return out or [sorted(map(float, m), reverse=True) for m in re.findall(r"(?<![\d.])(\d{2,3}) (\d{2,3}) (\d{2,3})(?![\d.])", text)]


def _packs(text: str) -> list[int]:
    return [int(a or b) for a, b in _PIECES.findall(text)]


def compare(line: dict[str, Any], title: str, variants: Any = ()) -> tuple[str | None, str]:
    """("wrong" | "look" | None, why) for one bought line and the shop's own words."""
    text, head = _text(line), _head(line)
    names = [str(v.get("name") or "") for v in variants or [] if isinstance(v, dict)]
    sold = " ; ".join([title, *names])
    asks = " ".join([text, str(line.get("note") or ""), str(line.get("variant") or "")])
    named = bool(re.search(r"\bchoose\b|選擇|\bvariant\b", asks, re.I) or line.get("variant"))  # whoever wrote the line read the page's list of sizes and says which
    look: list[str] = []
    if _BOX.search(head) and not _NOT_THE_BOX.search(head):
        if (m := _HOUSE.search(title)) and not _HOUSE_EN.search(asks) and m[0] not in asks:
            return "wrong", f"it is a box of the household (\"{m[0]}\"), and the line asks for {head.strip()}"
        if _STORAGE.search(title) and not _HOUSE_EN.search(asks) and not _CASED.search(_STORAGE.sub(" ", title).replace("塑膠", " ")):
            return "wrong", f"it is a box for keeping things in, and the line asks for {head.strip()}"
        want = _dims(_item(line))
        have = _dims(sold)
        if want and have:
            sizes = [h for h in have] + [[x * 10 for x in h] for h in have if max(h) < 60]  # a bare 12x8x5 is in cm
            if not any(all(a >= 0.88 * b and a <= 1.35 * b for a, b in zip(h, w)) for h in sizes for w in want):
                near = min(sizes, key=lambda h: sum(abs(a - b) for a, b in zip(h, want[0])))
                return "wrong", f"it is {' x '.join(f'{v:g}' for v in near)} mm, and the line asks for {' x '.join(f'{v:g}' for v in want[0])} mm"
        elif want and not named:
            look.append("the title does not give its size")
        if not _CASED.search(title):
            look.append("the title does not say that it is a case for electronics")
    elif (m := _HOUSE.search(title)) and m[0] not in asks and not _HOUSE_EN.search(asks):
        look.append(f"the shop sells it as something of the household (\"{m[0]}\")")
    if long := length_asked(line):
        lengths = lengths_sold(sold)
        pieces = max(_packs(title) or [1])
        apiece = float(line.get("qty") or line.get("quantity") or 1)
        if lengths and max(lengths) < 0.9 * long and not _BY_THE.search(sold):
            if apiece * max(lengths) * pieces >= 0.9 * long and re.search(r"\bin all\b|\btotal\b|\baltogether\b", asks, re.I):
                look.append(f"each piece is {_show(max(lengths))} long, and the line asks for {_show(long)} in all")
            else:
                return "wrong", f"it is {_show(max(lengths))} long, and the line asks for {_show(long)}"
        elif not lengths and not named and not _BY_THE.search(sold) and not (apiece > 1 and apiece * 1000 >= 0.9 * long):  # bought by the metre, so many metres
            look.append(f"the title does not say how long it is; the line asks for {_show(long)}")
        if _PLUGGED.search(title) and not _PLUG_ASKED.search(asks):
            look.append("it is a lead with a plug moulded on, and the line asks for plain cable")
    if _SCREWS.search(head) and (want_m := set(_THREAD.findall(_item(line)))) and (have_m := set(_THREAD.findall(sold))) and not want_m & have_m:
        return "wrong", f"it is M{', M'.join(sorted(have_m))}, and the line asks for M{', M'.join(sorted(want_m))}"
    if m := re.search(r"\b(?:pack|set|kit|bag) of (\d{1,4})\b|\b(\d{1,4})[- ](?:piece|pcs?)\b", _item(line), re.I):
        want_n, packs = int(m[1] or m[2]), _packs(sold)
        if packs and max(packs) < 0.9 * want_n:
            return "wrong", f"the shop's pack holds {max(packs)}, and the line asks for {want_n}"
        if not packs and re.search(r"單[個顆支只]|1\s*(?:個|顆|支|入)(?!\d)", title):
            return "wrong", f"it is sold one by one, and the line asks for {want_n} in one"
        if not packs and want_n > 1:
            look.append(f"the title does not say how many are in it; the line asks for {want_n}")
    return ("look", "; ".join(look)) if look else (None, "")
