"""Does every price in a parts list rest on something real: a product a shop has, or an estimate that says it is one?

    python -m hardware_splicer.price_evidence design/machine.json [--job JOB] [--offline]

A design passed on 23 Dec 2026 with six shop links its designer had made up. The person buys from that list. So each bought line is one of:

* ``found``: a shop's own record names a product that is plausibly this part, at this price within ``MARGIN``. The record is either an answer HS gave the
  designer in this job (``hs_price_parts``, kept in ``price_answers.json``) or what the shop said when HS opened the link (``price_checks.json``);
* ``estimate``: the designer says so (``price_basis: "estimate"``, with ``estimate_why``). It has no link, and the person is told it is an estimate;
* ``not_checked``: nobody could look: no network, a shop that turns programs away, a page HS cannot read. Never a pass and never an accusation;
* ``wrong``: the link opens no product, another product or another price, or is only a shop's front page or a search. This fails the design.

``refresh`` asks the shops, one request a second and never the same page twice in three days. ``check`` only reads what was recorded, so an acceptance
suite gives the same answer with and without a network.

Dead or made up? Mostly a shop cannot say. Ruten answers for a listing that ended a year ago but forgets older ones: of 40 real links from 2012 to 2017
found on GitHub it knew 11 (23 Dec 2026). So a link is called made up only where its number is no number (digits that count up, XYZ at the end, a week
that does not exist or has not come, one so recent that Ruten would still know it), dead only where the shop or a copy in the Internet Archive shows
there was a product, and otherwise HS says that there is none at the link and that it cannot tell which.
"""
from __future__ import annotations

import argparse
import html
import json
import os
import re
import sys
import threading
import time
from pathlib import Path
from typing import Any, Callable
from urllib.parse import parse_qs, quote, urljoin, urlsplit

from . import asked_and_sold, source_terms
from .state_paths import scratch_dir

SCHEMA = "hardware_splicer.price_evidence.v1"
ANSWERS, CHECKS = "price_answers.json", "price_checks.json"
MARGIN, SMALL_NTD = 0.25, 5.0  # a price may differ from the shop's by a quarter, or by NT$5 for the cheapest parts
NTD = {"TWD": 1.0, "NTD": 1.0, "USD": 32.0}  # as the job's own budget check converts; other currencies are not compared
KEEP_S = 3 * 86400
FOUND, ESTIMATE, NOT_CHECKED, WRONG = "found", "estimate", "not_checked", "wrong"
UA = "Mozilla/5.0 (X11; Linux x86_64) HardwareSplicer-price-check/1.0"
SHOPS = {"ruten.com.tw": "Ruten", "24h.pchome.com.tw": "PChome", "lcsc.com": "LCSC", "jlcpcb.com": "JLCPCB", "icshop.com.tw": "iCShop", "shopee.tw": "Shopee"}
COMPARE = {"feebee.com.tw": {"s", "bid"}, "biggo.com.tw": {"s"}}  # sites that compare shops: the first step of the address of their search pages
SPAN = 10  # the widest span of one real product with its variants among the pages read so far was 8 times
BOUNDARY = ("Compares the parts list with what the shops' own pages said on the date given. It does not say that a seller is honest, that the part is in stock "
            "when you buy, or what delivery costs.")

Get = Callable[[str], "tuple[int, str, str]"]  # url -> status, final url, text; raises OSError when nobody answers


# ------------------------------------------------------------------------------------------------------------------- links

def link_of(line: dict[str, Any]) -> str | None:
    """The line's shop link: in ``source``, else made from the LCSC code it gives."""
    if m := re.search(r"https?://[^\s;,)\"'<>]+", str(line.get("source") or "")):
        return m[0].rstrip(".")
    code = str(line.get("lcsc") or "").strip().upper()
    return f"https://www.lcsc.com/product-detail/{code}.html" if re.fullmatch(r"C\d{2,}", code) else None


def shop_of(url: str) -> str:
    host = (urlsplit(url).hostname or "").lower()
    return next((name for end, name in SHOPS.items() if host == end or host.endswith("." + end)), host.removeprefix("www."))


def read_link(url: str) -> dict[str, Any]:
    """Which shop, which product number where the address holds one, and whether it can be a product's page at all."""
    parts, shop = urlsplit(url), shop_of(url)
    path, asked = parts.path.rstrip("/"), parse_qs(parts.query)
    out: dict[str, Any] = {"shop": shop, "id": None, "kind": "product"}
    if shop == "Ruten" and (m := re.search(r"\d{11,17}", path + "?" + parts.query)):
        return out | {"id": m[0]}
    if shop == "PChome" and (m := re.search(r"/prod/(?:v1/)?([A-Z0-9]{6}-[A-Z0-9]+)", parts.path, re.I)):
        return out | {"id": m[1].upper()}
    if shop in ("LCSC", "JLCPCB") and (m := re.search(r"(?:^|[/_-])(C\d{2,})(?:\.html)?$", path, re.I)):
        return out | {"id": m[1].upper()}
    if not path and not parts.query:
        return out | {"kind": "front page"}
    steps = [s for s in path.lower().split("/") if s]
    if set(asked) & {"q", "k", "kw", "keyword", "keywords", "search", "s", "query"} or any(s in ("find", "search", "filter") for s in steps) or steps[0] in COMPARE.get(shop, ()):
        return out | {"kind": "search"}
    if any(s in ("category", "categories", "product-category", "catalog", "parts") for s in steps) or ("collections" in steps and "products" not in steps):
        return out | {"kind": "list of products"}
    return out


# ----------------------------------------------------------------------------------------------------------- asking the shops

_LOCK = threading.Lock()
_LAST = [0.0]


def allowed() -> bool:
    return os.environ.get("HARDWARE_SPLICER_SHOPS", "").strip().lower() not in ("off", "0", "no")


def web_get(url: str) -> tuple[int, str, str]:
    """One page, politely: a second apart whatever the shop, no login, and never an address inside this machine's network."""
    import httpx

    from .design_researcher import MAX_PAGE_BYTES, _public

    if not allowed():
        raise OSError("asking shops is switched off here (HARDWARE_SPLICER_SHOPS)")
    with _LOCK:
        try:
            with httpx.Client(timeout=25, follow_redirects=False, headers={"User-Agent": UA, "Accept-Language": "zh-TW,zh;q=0.9,en;q=0.8"}) as client:
                for _ in range(6):
                    if why := source_terms.barred(url):
                        raise OSError(why)
                    if not _public(url):
                        raise OSError("the address cannot be reached from here")
                    time.sleep(max(0.0, _LAST[0] + 1.0 - time.monotonic()))
                    _LAST[0] = time.monotonic()
                    with client.stream("GET", url) as r:
                        if r.is_redirect:
                            url = urljoin(url, r.headers.get("location", ""))
                            continue
                        data = b""
                        for chunk in r.iter_bytes():
                            data += chunk
                            if len(data) > MAX_PAGE_BYTES:
                                break
                        return r.status_code, url, data.decode(r.encoding or "utf-8", "replace")
        except (httpx.HTTPError, ValueError, UnicodeError) as exc:
            raise OSError(f"{type(exc).__name__}: {exc}"[:160]) from exc
    raise OSError("it redirects without end")


def _record(url: str, state: str, why: str = "", **more: Any) -> dict[str, Any]:
    """``state``: product, gone (it was there), never (it never was), missing (no product there; HS cannot tell which) or not_checked."""
    return {"url": url, "shop": shop_of(url), "state": state, "why": why, "at": time.strftime("%Y-%m-%d %H:%M"), **{k: v for k, v in more.items() if v is not None}}


def _loads(text: str) -> Any:
    try:
        return json.loads(text)
    except ValueError as exc:
        raise OSError("the shop's answer could not be read") from exc


def _filler(number: str) -> str | None:
    """Why a product number is no number, as anyone can see without asking the shop."""
    run = longest = 1
    for x, y in zip(number, number[1:]):
        run = run + 1 if x.isdigit() and y.isdigit() and (int(x) + 1) % 10 == int(y) else 1
        longest = max(longest, run)
    if longest >= 7:
        return f"no product has the number {number}, whose digits just count up"
    if re.search(r"(?:XYZ|XXX|ABC)$", number):
        return f"no product has the number {number}, which ends in a filler"
    return None


def _made_up(shop: str, number: str) -> str | None:
    """Why a number the shop does not know was never one of its own, where that can be told."""
    if why := _filler(number):
        return why
    if shop == "Ruten" and len(number) == 14 and number[0] == "2" and number[1:3] >= "15":  # since 2015: 2, the year, the week it was posted, then a count
        year, week, now = int(number[1:3]), int(number[3:5]), time.localtime()
        this = (now.tm_year % 100, int(time.strftime("%V")))
        if not 1 <= week <= 53 or (year, week) > this and this[1] < 52:
            return f"a Ruten number starts with the year and week it was posted, and {number[1:5]} is no such week yet"
        if (this[0] - year) * 52 + this[1] - week < 40:
            return f"Ruten knows no listing {number}, though its number is of this past year and Ruten still answers for those that ended"
    return None


def _ruten(url: str, number: str, get: Get) -> dict[str, Any]:
    status, _, text = get(f"https://rtapi.ruten.com.tw/api/prod/v2/index.php/prod?id={number}")
    if status != 200:
        raise OSError(f"the shop answered {status}")
    return next(iter(_ruten_rows(_loads(text))), None) or _record(
        url, "missing", "Ruten knows no listing with this number, running or ended", id=number)


def _ruten_rows(rows: Any) -> list[dict[str, Any]]:
    out = []
    for r in rows if isinstance(rows, list) else []:
        price, number = r.get("PriceRange") or [], str(r.get("ProdId"))
        closed = str(r.get("CloseTime") or "")
        ended = bool(closed) and closed[:10] < time.strftime("%Y/%m/%d")
        link = f"https://www.ruten.com.tw/item/show?{number}"
        out.append(_record(link, "gone" if ended else "product", f"the listing ended on {closed[:10]}" if ended else "", id=number, name=r.get("ProdName"),
                           ntd=[float(min(price)), float(max(price))] if price else None, stock=r.get("StockQty"), sold=r["SoldQty"] if isinstance(r.get("SoldQty"), int) and r["SoldQty"] > 0 else None, seller=str(r.get("SellerId") or "") or None,
                           delivery_ntd=float(r["ShippingCost"]) if isinstance(r.get("ShippingCost"), (int, float)) and r["ShippingCost"] > 0 else None))
    return out


def _variants(rows: list[dict[str, Any]], get: Get) -> list[dict[str, Any]]:
    """What each variant of a listing costs, where its price is a range: the buyer has to say which one, and the cheapest is often another thing. Asked in one call, and
    left out when the shop does not say."""
    wide = {r["id"]: r for r in rows if r.get("ntd") and r["ntd"][0] != r["ntd"][1]}
    if not wide:
        return rows
    try:
        status, _, text = get(f"https://rapi.ruten.com.tw/api/items/v2/list?gno={','.join(wide)}&level=detail")
        said = _loads(text) if status == 200 else None
    except OSError:
        return rows
    found = said.get("data") if isinstance(said, dict) else None
    for item in found if isinstance(found, list) else []:
        info = item.get("spec_info") if isinstance(item, dict) else None
        specs = info.get("specs") if isinstance(info, dict) else None
        specs = {str(k): v for k, v in specs.items() if isinstance(v, dict)} if isinstance(specs, dict) else {}
        named = lambda v: " / ".join(filter(None, (str((specs.get(str(v.get("parent_id"))) or {}).get("spec_name") or ""), str(v.get("spec_name") or ""))))  # noqa: E731
        kinds = [{"name": html.unescape(named(v)), "ntd": float(v["spec_price"]), "stock": v.get("spec_num")} for v in specs.values()
                 if not v.get("childs") and isinstance(v.get("spec_price"), (int, float)) and v.get("spec_status") == "Y"]
        if kinds and str(item.get("id")) in wide:
            wide[str(item["id"])]["variants"] = kinds[:30]
    return rows


def _pchome(url: str, number: str, get: Get) -> dict[str, Any]:
    status, _, text = get(f"https://ecapi.pchome.com.tw/ecshop/prodapi/v2/prod?id={quote(number)}&fields=Id,Name,Nick,Price,Qty")
    if status != 200:
        raise OSError(f"the shop answered {status}")
    found = _loads(text)
    row = next(iter(found.values()), None) if isinstance(found, dict) else None
    if not row or not row.get("Name"):
        return _record(url, "missing", "PChome has no product with this number", id=number)
    price = [float(v) for k in ("P", "Low") if isinstance(v := (row.get("Price") or {}).get(k), (int, float)) and v > 0]
    return _record(url, "product", id=number, name=html.unescape(f"{row['Name']} {row.get('Nick') or ''}").strip(), ntd=[min(price), max(price)] if price else None, stock=row.get("Qty"))


def _lcsc(url: str, code: str, get: Get) -> dict[str, Any]:
    status, _, text = get(f"https://wmsc.lcsc.com/ftps/wm/product/detail?productCode={code}")
    if status != 200:
        raise OSError(f"the shop answered {status}")
    body = _loads(text)
    r = body.get("result") if isinstance(body, dict) else None
    if not r or not r.get("productModel"):
        if isinstance(body, dict) and body.get("code") not in (200, None):
            raise OSError(f"the shop answered {body.get('code')}")
        if shop_of(url) == "JLCPCB" and (page := _page(url, get))["state"] != "missing":  # JLCPCB assembles some parts LCSC does not sell
            return page | {"id": code}
        return _record(url, "missing", f"{shop_of(url)} has no part {code}", id=code)
    tiers = [[int(t.get("ladder") or 1), round(float(t.get("usdPrice") or t.get("productPrice")) * NTD["USD"], 4)] for t in r.get("productPriceList") or [] if t.get("usdPrice") or t.get("productPrice")]
    return _record(url, "product", id=code, name=" ".join(str(r.get(k) or "") for k in ("brandNameEn", "productModel", "catalogName", "productIntroEn", "productNameEn", "encapStandard")).strip(),
                   mpn=r["productModel"], tiers=tiers or None, stock=r.get("stockNumber"))


_BLOCKED = re.compile(r"just a moment|access (?:to this page )?(?:has been )?denied|captcha|are you (?:a )?(?:human|robot)|verify you|unusual traffic|enable javascript", re.I)
_TITLE = re.compile(r"<title[^>]*>(.*?)</title>", re.I | re.S)
_LD = re.compile(r"<script[^>]*application/ld\+json[^>]*>(.*?)</script>", re.I | re.S)


def _products(value: Any) -> list[dict[str, Any]]:
    if isinstance(value, list):
        return [p for v in value for p in _products(v)]
    if not isinstance(value, dict):
        return []
    kind = value.get("@type")
    here = [value] if any(k in ("Product", "ProductGroup") for k in (kind if isinstance(kind, list) else [kind])) else []
    return here + [p for k in ("@graph", "mainEntity", "hasVariant") for p in _products(value.get(k))]


def _meta(text: str, name: str) -> str | None:
    for tag in re.findall(r"<meta\b[^>]*>", text, re.I):
        said = dict((k.lower(), v) for k, _, v in re.findall(r"([\w:-]+)\s*=\s*([\"'])(.*?)\2", tag, re.S))
        if (said.get("property") or said.get("name") or said.get("itemprop")) == name and said.get("content", "").strip():
            return html.unescape(said["content"]).strip()
    return None


def _money(value: Any) -> float | None:
    try:
        v = float(str(value).replace(",", ""))
    except ValueError:
        return None
    return v if v > 0 else None


def _page(url: str, get: Get) -> dict[str, Any]:
    status, final, text = get(url)
    title = html.unescape(re.sub(r"\s+", " ", (_TITLE.search(text) or [None, ""])[1])).strip()
    if status in (404, 410) and not _BLOCKED.search(title):
        return _record(url, "missing", f"the page does not exist ({status})")
    if status != 200 or _BLOCKED.search(title) or len(text) < 20000 and _BLOCKED.search(text):
        return _record(url, "not_checked", f"{shop_of(url)} turns programs away" if status in (200, 401, 403, 404, 410, 429, 503) else f"the shop answered {status}")
    if read_link(final)["kind"] != "product":
        return _record(url, "missing", f"the link leads to the shop's {read_link(final)['kind']}, not to a product")
    products = []
    for block in _LD.findall(text):
        try:
            products += _products(json.loads(block, strict=False))
        except ValueError:
            continue
    product = next((p for p in products if str(p.get("name") or "").strip()), None)
    name = str(product["name"]) if product else _meta(text, "og:title") if (_meta(text, "og:type") or "").startswith("product") or _meta(text, "product:price:amount") else None
    if not name and shop_of(url) == "JLCPCB" and title.startswith("null"):
        return _record(url, "missing", "JLCPCB's page for it is empty")
    if not name:
        return _record(url, "not_checked", "the page opens, but HS cannot read a product on it")
    prices, currency = [], None
    offers = (product or {}).get("offers")
    for o in offers if isinstance(offers, list) else [offers]:
        if isinstance(o, dict):
            spec = o.get("priceSpecification")
            spec = spec[0] if isinstance(spec, list) and spec else spec if isinstance(spec, dict) else {}
            prices += [p for p in (_money(o.get(k)) for k in ("price", "lowPrice", "highPrice")) if p] or [p for p in [_money(spec.get("price"))] if p]
            currency = o.get("priceCurrency") or spec.get("priceCurrency") or currency
    if not prices and (p := _money(_meta(text, "product:price:amount") or _meta(text, "og:price:amount"))):
        prices, currency = [p], _meta(text, "product:price:currency") or _meta(text, "og:price:currency")
    if len(prices) > 1 and max(prices) > SPAN * min(prices):  # a search page calls itself one product with offers from 199 to 99999: any price would "fit"
        return _record(url, "not_checked", f"the page lists things from {min(prices):g} to {max(prices):g} {currency or ''}".rstrip() + ": that is a list, not one product")
    rate = NTD.get(str(currency or "").upper())
    return _record(url, "product", name=html.unescape(f"{name} {(product or {}).get('sku') or ''}").strip()[:300], mpn=str((product or {}).get("mpn") or "") or None,
                   ntd=[round(min(prices) * rate, 2), round(max(prices) * rate, 2)] if prices and rate else None,
                   asked=f"{min(prices):g} {currency}" if prices else None)


def _archived(url: str, get: Get) -> str | None:
    """The day of a copy of this page in the Internet Archive, or None."""
    try:
        status, _, text = get("https://archive.org/wayback/available?url=" + quote(url.split("://", 1)[-1], safe=""))
        kept = ((_loads(text) or {}).get("archived_snapshots") or {}).get("closest") or {} if status == 200 else {}
    except OSError:
        return None
    day = str(kept.get("timestamp") or "")
    return f"{day[:4]}-{day[4:6]}-{day[6:8]}" if str(kept.get("status")) == "200" and len(day) >= 8 else None


def look(url: str, get: Get = web_get) -> dict[str, Any]:
    """What the shop says is at this link."""
    link = read_link(url)
    if link["kind"] != "product":
        return _record(url, "missing", f"this is the shop's {link['kind']}, not a product")
    try:
        if link["id"] and link["shop"] in ("LCSC", "JLCPCB"):
            return _lcsc(url, link["id"], get)
        if link["id"] and link["shop"] == "Ruten":
            return _ruten(url, link["id"], get) | {"url": url}
        got = _pchome(url, link["id"], get) if link["id"] and link["shop"] == "PChome" else _page(url, get)
    except OSError as exc:
        return _record(url, "not_checked", f"no answer from {link['shop']}: {exc}")
    if got["state"] == "missing" and link["id"] and (why := _made_up(link["shop"], link["id"])):
        return got | {"state": "never", "why": why}
    if got["state"] == "missing" and (day := _archived(url, get)):
        got |= {"state": "gone", "why": f"{got['why']}; the Internet Archive has a copy of {day}, so it was there once"}
    return got


# ------------------------------------------------------------------------------------------------------------ is it this part

# The same thing in a parts list and in a shop's title, English and Chinese.
_THINGS = [(set(en.split()), zh.split()) for en, zh in (
    ("cable cord lead wire harness", "線 線材 排線"), ("plug jack socket receptacle connector header terminal barrel", "接頭 插座 連接器 端子 母座 公頭 排針"), ("splitter adapter adaptor converter otg", "轉接 轉換 轉接頭 分線 分接"),
    ("motor gearmotor stepper servo tt", "馬達 電機 減速 步進 舵機"), ("pump", "泵 幫浦 馬達抽水 抽水"), ("fan blower", "風扇 鼓風"), ("switch microswitch button pushbutton tactile keypad membrane key stop emergency", "開關 按鈕 按鍵 微動 按制 急停"),
    ("relay contactor", "繼電器 接觸器"), ("sensor probe thermistor ntc ds18b20", "感測 傳感 探頭 熱敏"), ("battery cell lipo 18650", "電池 鋰電"), ("charger charging tp4056 tp5100", "充電"), ("holder", "座 盒 夾"), ("protection bms", "保護板 保護"),
    ("supply psu power brick adapter", "電源 變壓器 供應器"), ("buck boost regulator converter step-down step down", "降壓 升壓 穩壓"), ("driver", "驅動"), ("display lcd oled screen touch", "螢幕 顯示 液晶 觸控 屏"), ("speaker", "喇叭 揚聲"), ("buzzer", "蜂鳴"),
    ("enclosure box case housing cabinet", "盒 外殼 機殼 箱"), ("filament pla petg abs", "線材 耗材"), ("screw bolt nut washer fastener standoff spacer insert", "螺絲 螺母 螺帽 墊片 銅柱 隔離柱 螺柱"), ("belt", "皮帶 同步帶"), ("pulley idler", "同步輪 惰輪 皮帶輪"),
    ("tube tubing hose pipe", "管 軟管"), ("valve solenoid", "閥 電磁"), ("resistor", "電阻"), ("capacitor", "電容"), ("diode led", "二極 發光"), ("fuse polyfuse ptc", "保險絲"), ("breaker mcb", "斷路器 無熔絲"), ("heater heating", "加熱"), ("hinge", "轉軸 鉸鏈 合頁"),
    ("keyboard", "鍵盤"), ("phone handset", "手機"), ("camera", "相機 鏡頭 攝影"), ("plc", "plc 可程式"), ("sheet plate board fr4 fr-4 pcb perfboard", "板 玻纖 洞洞板"), ("trim edge edging channel strip", "封邊 包邊 飾條 u型 護條 收邊"), ("foot feet pad bumper", "腳墊 墊 防滑"),
    ("microcontroller arduino uno nano micro esp32 esp32-c3 rp2040 atmega32u4 mcu", "單晶片 開發板 主控板"), ("module breakout", "模組 模塊"), ("computer compute raspberry", "樹莓派"), ("wheel caster", "輪"), ("bearing", "軸承"), ("rail extrusion", "鋁擠 滑軌"),
    ("thumbstick joystick analog slide-pad slidepad", "搖桿 類比"), ("card microsd sd", "記憶卡"), ("heatsink", "散熱"), ("stick tape adhesive glue", "膠 貼"), ("ethernet rj45 cat6 cat5 network 8p8c", "網路 水晶頭"))]
_FILLER = set("with from for and the mm cm new used generic compatible type black white small large mini pack pcs set kit size only long low high power volt dc ac rev model maker standard grade pin".split())


def _words(text: str) -> set[str]:
    return {w for w in re.split(r"[^a-z0-9.\-]+", text.lower()) if len(w.strip(".-")) > 1}


def _things(text: str) -> set[int]:
    words = _words(text) | {w.rstrip("s") for w in _words(text)} | {p for w in _words(text) for p in w.split("-")}
    return {i for i, (en, zh) in enumerate(_THINGS) if en & words or any(z in text for z in zh)}


def same_part(line: dict[str, Any], record: dict[str, Any]) -> tuple[bool | None, str]:
    """(is the shop's product plausibly this part, why). None where the words do not say. A part number settles it, and at a parts distributor nothing else
    does; elsewhere the kind of thing has to be the same."""
    flat = lambda t: re.sub(r"[^a-z0-9]", "", str(t or "").lower())  # noqa: E731
    item = str(line.get("item") or line.get("description") or line.get("name") or line.get("part") or "")
    find = str(line.get("find") or "")  # what the designer would type into the shop's search: the same thing in the shop's language
    ours, name = f"{item} {find} {line.get('part_number') or ''}", str(record.get("name") or "")
    number, mpn = flat(line.get("part_number")), flat(record.get("mpn"))
    head = re.split(r"\s*[(,;:]|\s+for\s+", item, maxsplit=1)[0]
    chips = record.get("shop") in ("LCSC", "JLCPCB")
    if chips and re.search(r"\b(modules?|breakouts?|development board)\b", head, re.I) and not re.search(r"modul|board|breakout|kit", name, re.I):
        return False, "the bare chip, not a module with it"
    if len(number) >= 4 and number in flat(name):
        return True, "the part number is in the shop's title"
    if len(mpn) >= 4 and (mpn in flat(ours) or len(os.path.commonprefix([mpn, number])) >= max(5, 0.6 * min(len(mpn), len(number)))):
        return True, "the maker's number is the one in the parts list"
    codes = {w for w in _words(ours) & _words(name) if re.search(r"[a-z]\d|\d[a-z]", w) and len(w) >= 4 and not re.fullmatch(r"[\d.]+[a-z]{1,3}", w)}
    if codes:
        return True, f"both say {sorted(codes)[0]}"
    if chips and mpn:
        return False, "another part number"
    shared = {w for w in (_words(ours) & _words(name)) - _FILLER if not re.fullmatch(r"[\d.]{1,2}", w)}
    if len(shared) >= 2:
        return True, "shared words: " + ", ".join(sorted(shared)[:3])
    a, b = _things(head) or _things(item) or _things(find), _things(name)
    if a & b:
        return True, "the same kind of thing"
    if a and b:
        return False, "another kind of thing"
    return None, "the words do not say whether it is this part"


# --------------------------------------------------------------------------------------------------------------- the verdict

def _price_ntd(line: dict[str, Any]) -> float | None:
    for key, rate in (("unit_price_ntd", 1.0), ("unit_usd", NTD["USD"]), ("price_usd", NTD["USD"])):
        v = line.get(key)
        if isinstance(v, (int, float)) and not isinstance(v, bool):
            return float(v) * rate
    return None


def _shop_price(record: dict[str, Any], qty: float) -> list[float] | None:
    """What the shop asks for one, when this many are bought: a range where it has several variants."""
    if tiers := record.get("tiers"):
        fits = [p for least, p in tiers if least <= max(1, qty)]
        return [fits[-1] if fits else tiers[0][1]] * 2
    return record.get("ntd")


def _show(ntd: float) -> str:
    return f"NT${ntd:,.0f}" if ntd >= 10 else f"NT${ntd:.2f}"


def bought(line: dict[str, Any]) -> bool:
    """A new or used part; and a salvaged one too when it is to be bought, at a price, from a shop's page (a broken toy on Ruten)."""
    if str(line.get("origin") or "new").lower() != "salvaged":
        return True
    link = link_of(line) if re.match(r"https?://", str(line.get("source") or "").strip()) else None
    return bool(link and _price_ntd(line) and read_link(link)["kind"] == "product")


def judge(line: dict[str, Any], answers: dict[str, Any], checks: dict[str, Any]) -> dict[str, Any]:
    """One bought line: its state and, in words, why."""
    price, link = _price_ntd(line), link_of(line)
    item = str(line.get("item") or line.get("description") or line.get("part") or line.get("part_number") or "part")
    out: dict[str, Any] = {"part": item if len(item) <= 80 else item[:77].rsplit(" ", 1)[0] + "...", "part_number": line.get("part_number"), "link": link, "ntd": price}

    def say(state: str, why: str, **more: Any) -> dict[str, Any]:
        return out | {"state": state, "why": why} | more

    basis = str(line.get("price_basis") or "").strip().lower()
    if basis == "estimate":
        why = str(line.get("estimate_why") or "").strip()
        if "http" in str(line.get("source") or ""):
            return say(WRONG, "it is called an estimate and has a shop link: an estimate has no link; if the link is where the price came from, take price_basis away")
        if len(why) < 12:
            return say(WRONG, "it is an estimate without estimate_why: say what the figure rests on")
        return say(ESTIMATE, why, link=None)
    if link is None:
        return say(WRONG, "no shop link in `source`: give the product's own page (https://...), or say price_basis: \"estimate\" and estimate_why")
    ref = read_link(link)
    out["shop"] = ref["shop"]
    if ref["kind"] != "product":
        return say(WRONG, f"the link is only {ref['shop']}'s {ref['kind']}, which gives no price for this part: give the product's own page, or call it an estimate")
    key = (("LCSC" if ref["shop"] == "JLCPCB" else ref["shop"]) + ":" + ref["id"]) if ref["id"] else link
    record, own = (answers[key], True) if key in answers else (checks.get(link), False)
    if (record is None or record["state"] == "not_checked") and ref["id"] and (why := _filler(ref["id"])):
        return say(WRONG, f"the link was made up: {why}", there="never")
    if record is None or record["state"] == "not_checked":
        return say(NOT_CHECKED, (record or {}).get("why") or "nobody has opened the link yet")
    more = {"seen": record.get("at"), "shop_name": str(record.get("name") or "")[:160] or None, "there": record["state"]}
    if record["state"] != "product":
        kind = {"gone": "the link is dead", "never": "the link was made up", "missing": "there is no product at the link"}[record["state"]]
        unsure = "; HS cannot tell whether it was made up or is long gone" if record["state"] == "missing" else ""
        return say(WRONG, f"{kind}: {record['why']}{unsure}", **more)
    same, why = same_part(line, record)
    if same is False:
        return say(WRONG, f"the link is for {why}: {ref['shop']} calls it \"{more['shop_name'][:90]}\"", **more)
    fits, how = asked_and_sold.compare(line, str(record.get("name") or ""), record.get("variants"))
    if fits == "wrong":
        return say(WRONG, f"the link is for another thing: {how}. {ref['shop']} calls it \"{more['shop_name'][:90]}\"", **more)
    if fits == "look":
        more["look"] = f"Look at the page before you buy: {how}."
    asked = _shop_price(record, float(line.get("qty") or line.get("quantity") or 1))
    if asked is None or price is None:
        return say(NOT_CHECKED, f"the product is real, but its page gives no price HS can compare{' (' + record['asked'] + ')' if record.get('asked') else ''}", **more)
    more["shop_ntd"] = asked
    slack = lambda p: max(MARGIN * p, SMALL_NTD)  # noqa: E731
    if not asked[0] - slack(asked[0]) <= price <= asked[1] + slack(asked[1]):
        return say(WRONG, f"the price is {_show(price)}, but {ref['shop']} asks {_show(asked[0])}{' to ' + _show(asked[1]) if asked[1] > asked[0] * 1.01 else ''} for \"{more['shop_name'][:70]}\"", **more)
    if same is None:
        return say(NOT_CHECKED, f"the product and the price are real, but HS cannot tell from \"{more['shop_name'][:70]}\" that it is this part", **more)
    return say(FOUND, f"{'HS found it at' if own else 'HS opened the link:'} {ref['shop']}{',' if own else ' has it,'} {why}{'; sold out that day' if record.get('stock') == 0 else ''}", **more)


def _kept(path: Path) -> dict[str, Any]:
    try:
        got = json.loads(path.read_text(encoding="utf-8"))
        return got if isinstance(got, dict) else {}
    except (OSError, ValueError):
        return {}


def recorded(job: Path | str | None) -> tuple[dict[str, Any], dict[str, Any]]:
    """(HS's own price answers in this job, what the shops said when HS opened its links)."""
    return (_kept(Path(job) / ANSWERS), _kept(Path(job) / CHECKS)) if job is not None else ({}, {})


def recorded_for(state: dict[str, Any], folder: Path) -> tuple[dict[str, Any], dict[str, Any]]:
    """``recorded`` of a design that is worked on live: what HS itself read of a page stands before what lies on the desk, which the agent can write."""
    answers, checks = recorded(folder)
    if state.get("live") and state.get("id"):
        from . import builds

        own = recorded(builds.root() / str(state["id"]))
        answers, checks = answers | own[0], checks | own[1]
    return answers, checks


def record_of(line: dict[str, Any], answers: dict[str, Any], checks: dict[str, Any]) -> dict[str, Any] | None:
    """What the shop said of the product a line links to."""
    if not (link := link_of(line)):
        return None
    ref = read_link(link)
    said = [r for r in (answers.get(f"{'LCSC' if ref['shop'] == 'JLCPCB' else ref['shop']}:{ref['id']}"), checks.get(link)) if isinstance(r, dict)]
    return {**said[-1], **said[0]} if said else None  # an answer from before HS wrote down who sells it is filled up from the page


def sellers(bom: Any, answers: dict[str, Any], checks: dict[str, Any]) -> set[str]:
    """Who sells what is on the list already."""
    return {str(r["seller"]) for q in bom if isinstance(q, dict) and bought(q) and (r := record_of(q, answers, checks)) and r.get("seller")} if isinstance(bom, list) else set()


def _delivery(bom: Any, answers: dict[str, Any], checks: dict[str, Any]) -> dict[str, Any] | None:
    """What the shops add for delivery, once for each seller, as far as they said: {sellers, ntd, silent}. None when none said."""
    each, silent = {}, 0
    for line in bom if isinstance(bom, list) else []:
        if not (isinstance(line, dict) and bought(line) and link_of(line)):
            continue
        record = record_of(line, answers, checks)
        if record and record.get("seller") and record.get("delivery_ntd"):
            each[record["seller"]] = max(each.get(record["seller"], 0.0), float(record["delivery_ntd"]))
        else:
            silent += 1
    return {"sellers": len(each), "ntd": round(sum(each.values())), "silent": silent} if each else None


def check(job: Path | str | None, bom: Any) -> dict[str, Any]:
    """Every bought line against what was recorded for this job. Asks nobody."""
    answers, checks = recorded(job)
    rows = [judge(q, answers, checks) for q in bom if isinstance(q, dict) and bought(q)] if isinstance(bom, list) else []
    failures = [f"price: {r['part']}: {r['why']}" + (f" ({r['link']})" if r["link"] and r["link"] not in r["why"] else "") for r in rows if r["state"] == WRONG]
    if nameless := [str(q.get("part_number") or f"line {i}") for i, q in enumerate(bom if isinstance(bom, list) else [], 1)
                    if isinstance(q, dict) and bought(q) and not any(str(q.get(k) or "").strip() for k in ("item", "description", "name", "part"))]:
        failures.append(f"parts list: {', '.join(nameless[:12])}: only a code. Give each line `item`: what it is in plain English words (\"PIR motion sensor module\"); a person buys from this list")
    unopened = sum(r["state"] == NOT_CHECKED for r in rows)
    return {"schema": SCHEMA, "ok": not failures and not unopened, "says": "; ".join(filter(None, [f"{unopened} of {len(rows)} pages not opened" if unopened else "", f"{len(failures)} wrong" if failures else ""])) or "every bought line was looked at",
            "failures": failures, "count": {s: sum(r["state"] == s for r in rows) for s in (FOUND, ESTIMATE, NOT_CHECKED, WRONG)},
            "lines": rows, "delivery": _delivery(bom, answers, checks), "margin": MARGIN, "claim_boundary": BOUNDARY}


def _write(path: Path, value: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(f".{os.getpid()}.part")
    tmp.write_text(json.dumps(value, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    tmp.replace(path)


def remember(job: Path, result: Any) -> None:
    """Keep the offers in an answer of ``hs_price_parts``, so a price in the design can be matched with what HS said."""
    found = {}
    for r in result.get("lines") or [] if isinstance(result, dict) else result if isinstance(result, list) else []:
        if not isinstance(r, dict):
            continue
        if r.get("lcsc"):
            usd, tiers = r.get("unit_usd", r.get("unit_price_usd")), r.get("price_tiers") or []
            tiers = [[int(t["qFrom"]), round(float(t["price"]) * NTD["USD"], 4)] for t in tiers] or ([[1, round(float(usd) * NTD["USD"], 4)]] if usd is not None else [])
            found[f"LCSC:{r['lcsc']}"] = _record(f"https://www.lcsc.com/product-detail/{r['lcsc']}.html", "product", id=r["lcsc"], name=f"{r.get('mpn')} {r.get('description') or ''}", mpn=r.get("mpn"),
                                                 tiers=tiers or None, stock=r.get("stock"))
        elif r.get("shop") and r.get("id") and r.get("state") == "product":
            found[f"{r['shop']}:{r['id']}"] = r
    if found:
        _write(job / ANSWERS, _kept(job / ANSWERS) | found)


def cache_file() -> Path:
    return scratch_dir() / "shop_pages.json"


def look_kept(url: str, get: Get = web_get, cache: Path | None = None) -> dict[str, Any]:
    """``look``, but never the same page twice in three days. A shop that could not be reached is asked again."""
    cache = cache or cache_file()
    had = _kept(cache).get(url)
    if had and time.time() - float(had.get("looked") or 0) < KEEP_S:
        return had
    got = look(url, get) | {"looked": round(time.time())}
    if got["state"] != "not_checked" or "no answer" not in got["why"]:
        _write(cache, _kept(cache) | {url: got})
    return got


def refresh(job: Path, bom: Any, get: Get = web_get, cache: Path | None = None) -> dict[str, Any]:
    """Open every bought line's link that HS's own answers do not cover, or cover without saying who sells it: eight sellers were taken for one, and seven parcels
    were missing from the sum. Records what the shops said. Never raises for a shop's sake."""
    checks, answers = _kept(job / CHECKS), _kept(job / ANSWERS)
    for line in bom if isinstance(bom, list) else []:
        if not isinstance(line, dict) or not bought(line) or not (url := link_of(line)):
            continue
        nameless = shop_of(url) == "Ruten" and record_of(line, answers, {}) and not record_of(line, answers, checks).get("seller")
        if judge(line, answers, {})["state"] != NOT_CHECKED and not nameless:
            continue
        got = look_kept(url, get, cache)
        if got["state"] != "not_checked" or url not in checks:  # a shop that is down today does not undo what it said before
            checks[url] = got
    if checks:
        _write(job / CHECKS, checks)
    return check(job, bom)


# ----------------------------------------------------------------------------------------------------------- finding a real one

def search(shop: str, query: str, limit: int = 5, get: Get = web_get) -> list[dict[str, Any]]:
    """Real products for a few words, from Ruten or PChome, with their price and page. Chinese words find more."""
    limit = max(1, min(int(limit), 10))
    if shop.lower() == "ruten":
        status, _, text = get(f"https://rtapi.ruten.com.tw/api/search/v3/index.php/core/prod?q={quote(query)}&type=direct&sort=rnk%2Fdc&offset=1&limit={limit}")
        numbers = [str(r["Id"]) for r in (_loads(text) or {}).get("Rows") or []] if status == 200 else []
        if not numbers:
            return []
        status, _, text = get("https://rtapi.ruten.com.tw/api/prod/v2/index.php/prod?id=" + ",".join(numbers[:limit]))
        return _variants([r for r in _ruten_rows(_loads(text)) if r["state"] == "product"], get) if status == 200 else []
    if shop.lower() == "pchome":
        status, _, text = get(f"https://ecshweb.pchome.com.tw/search/v4.3/all/results?q={quote(query)}&page=1&pageCount={limit}")
        rows = (_loads(text) or {}).get("Prods") or [] if status == 200 else []
        return [_record(f"https://24h.pchome.com.tw/prod/{r['Id']}", "product", id=r["Id"], name=html.unescape(str(r.get("Name") or "")), ntd=[float(r["Price"])] * 2) for r in rows[:limit] if r.get("Id") and r.get("Price")]
    raise ValueError("shop: lcsc, ruten or pchome")


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("machine", type=Path, help="a design's machine.json, or a parts list")
    ap.add_argument("--job", type=Path, default=None, help="the folder with the job's recorded answers; what the shops say is recorded there")
    ap.add_argument("--offline", action="store_true", help="only read what was recorded")
    ns = ap.parse_args(argv)
    data = json.loads(ns.machine.read_text(encoding="utf-8"))
    bom = data if isinstance(data, list) else data.get("bom") or data.get("bom_lines") or data.get("lines") or data.get("items") or []
    if ns.offline:
        got = check(ns.job, bom)
    elif ns.job is not None:
        got = refresh(ns.job, bom)
    else:
        import tempfile

        with tempfile.TemporaryDirectory() as tmp:
            got = refresh(Path(tmp), bom)
    print(json.dumps(got, indent=1, ensure_ascii=False))
    return 0 if got["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
