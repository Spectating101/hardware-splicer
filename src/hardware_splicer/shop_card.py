"""What a shop's page shows of one product: its variants with their prices, its text and its pictures.

``price_evidence`` asks whether a product is there at that price. A design can pass that with a part that does not fit: the shop's picture shows a rigid
tube where the design counts on a soft coupler, a plug of 5.5 x 2.5 mm where it needs 2.1. So here is kept what a buyer sees. Asked once in three days,
one page a second; what a shop does not say is None or empty, never guessed.
"""
from __future__ import annotations

import hashlib
import html
import json
import re
import time
from pathlib import Path
from typing import Any
from urllib.parse import urljoin

from . import price_evidence as pe, source_terms
from .state_paths import scratch_dir

SCHEMA = 2
PICTURES = 8


def _text(value: Any, most: int = 4000) -> str:
    bare = re.sub(r"<(script|style)\b.*?</\1>", " ", str(value or ""), flags=re.S | re.I)
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", bare))).strip()[:most]


def _after(text: str, mark: str) -> Any:
    """The JSON value that stands right after ``mark``."""
    i = text.find(mark)
    if i < 0:
        return None
    try:
        return json.JSONDecoder().raw_decode(text[i + len(mark):].lstrip())[0]
    except ValueError:
        return None


def _ruten(url: str, number: str, get: pe.Get) -> dict[str, Any]:
    status, _, text = get(f"https://www.ruten.com.tw/item/show?{number}")
    page = (_after(text, "RT.context = ") or {}) if status == 200 else {}
    item = page.get("item")
    if not item:
        raise OSError(f"the shop answered {status}, and HS cannot read the product on it")
    specs = ((item.get("specInfo") or {}).get("specs") or {}) if isinstance(item.get("specInfo"), dict) else {}
    specs = {str(k): v for k, v in specs.items() if isinstance(v, dict)} if isinstance(specs, dict) else {}
    named = lambda v: " / ".join(filter(None, (str((specs.get(str(v.get("parent_id"))) or {}).get("spec_name") or ""), str(v.get("spec_name") or ""))))  # noqa: E731
    says, pictures = "", [i.get("original") for i in item.get("images") or [] if isinstance(i, dict)]
    if link := item.get("descriptionUrl"):
        try:
            _, _, body = get(link)
            says = _text(body)
            pictures += [urljoin(link, u) for u in re.findall(r"<img[^>]+src=[\"']([^\"']+)", body)]
        except OSError:
            pass
    return {"name": item.get("name"), "seller": str((page.get("seller") or {}).get("nick") or "") if isinstance(page.get("seller"), dict) else "", "ntd": [float(item["priceRange"]["min"]), float(item["priceRange"]["max"])] if item.get("priceRange") else None,
            "variants": [{"name": html.unescape(named(v)), "ntd": float(v["spec_price"])} for v in specs.values() if not v.get("childs") and isinstance(v.get("spec_price"), (int, float))],
            "says": re.sub(r"^露天市集 \| \S+\s*", "", says), "pictures": pictures}


def _yahoo(url: str, get: pe.Get) -> dict[str, Any]:
    status, _, text = get(url)
    name = pe._meta(text, "og:title")
    if status != 200 or not name:
        raise OSError(f"the shop answered {status}, and HS cannot read the product on it")
    options = {f"{s.get('id')}:{o.get('id')}": o.get("name") for s in _after(text, '"specs":') or [] if isinstance(s, dict) for o in s.get("options") or []}
    variants = [{"name": " / ".join(str(options.get(c) or "") for c in str(m.get("specCombination") or "").split(",")), "ntd": float(m["price"])} for m in _after(text, '"models":') or [] if isinstance(m, dict) and m.get("price")]
    price = pe._money(_after(text, '"price":'))
    prices = [v["ntd"] for v in variants] or ([price] if price else [])
    sold = _after(text, '"soldQuantity":')
    return {"name": name.split(" | Yahoo")[0], "sold": sold if isinstance(sold, int) and sold > 0 else None, "ntd": [min(prices), max(prices)] if prices else None, "variants": [v for v in variants if v["name"]],
            "says": _text(_after(text, '"description":')), "pictures": [html.unescape(m) for m in re.findall(r"<meta property=\"og:image\" content=\"([^\"]+)", text)]}


def _any(url: str, get: pe.Get) -> dict[str, Any]:
    status, final, text = get(url)
    got = pe._page(url, lambda _: (status, final, text))
    if got["state"] != "product":
        raise OSError(got["why"] or "HS cannot read a product on the page")
    products = []
    for block in pe._LD.findall(text):
        try:
            products += pe._products(json.loads(block, strict=False))
        except ValueError:
            continue
    says = max((_text(p.get("description")) for p in products), key=len, default="") or _text(pe._meta(text, "og:description"))
    pictures = [u for p in products for u in (p["image"] if isinstance(p.get("image"), list) else [p.get("image")]) if isinstance(u, str)] or [u for u in [pe._meta(text, "og:image")] if u]
    offers = [o for p in products for o in (p.get("offers") if isinstance(p.get("offers"), list) else [p.get("offers")]) if isinstance(o, dict) and o.get("name") and pe._money(o.get("price"))]
    return {"name": got.get("name"), "ntd": got.get("ntd"), "variants": [{"name": str(o["name"]), "ntd": float(pe._money(o["price"]))} for o in offers], "says": says, "pictures": pictures}


def look(url: str, get: pe.Get = pe.web_get) -> dict[str, Any]:
    """The card of the product at ``url``; ``why`` says so where there is none."""
    ref = pe.read_link(url)
    out: dict[str, Any] = {"schema": SCHEMA, "url": url, "shop": ref["shop"], "seller": "", "name": "", "ntd": None, "variants": [], "says": "", "pictures": [], "why": "", "at": time.strftime("%Y-%m-%d %H:%M")}
    if ref["kind"] != "product":
        return out | {"why": f"this is the shop's {ref['kind']}, not a product"}
    try:
        got = _ruten(url, ref["id"], get) if ref["shop"] == "Ruten" and ref["id"] else _yahoo(url, get) if "bid.yahoo.com" in url else _any(url, get)
    except (OSError, ValueError) as exc:
        return out | {"why": str(exc)[:200] or type(exc).__name__}
    except (KeyError, TypeError, AttributeError) as exc:
        from . import own_fault

        return out | {"why": own_fault.said("this shop's page", exc, url)}
    got["pictures"] = list(dict.fromkeys(u if u.startswith("http") else "https:" + u for u in got["pictures"] if u and not re.search(r"\.gif|logo|icon|/s\.gif", u)))[:PICTURES * 2]
    return out | got


def cache_folder() -> Path:
    return scratch_dir() / "shop_cards"


def kept(url: str, get: pe.Get = pe.web_get, folder: Path | None = None, ask: bool = True) -> dict[str, Any] | None:
    """The card as kept, or asked for when it is older than three days. ``ask=False``: only what is kept."""
    at = (folder or cache_folder()) / (hashlib.sha256(url.encode()).hexdigest()[:20] + ".json")
    had = pe._kept(at)
    if had.get("schema") == SCHEMA and (time.time() - float(had.get("looked") or 0) < pe.KEEP_S or not ask):
        return had
    if not ask or not pe.allowed():
        return None
    got = look(url, get) | {"looked": round(time.time())}
    if got["name"]:
        pe._write(at, got)
    return got


def pictures(card: dict[str, Any], folder: Path, most: int = PICTURES) -> list[Path]:
    """The page's pictures on disk, small. A picture that does not come is left out."""
    import io

    import httpx
    from PIL import Image

    from .design_researcher import _public

    folder.mkdir(parents=True, exist_ok=True)
    out: list[Path] = []
    seen: set[bytes] = set()
    for url in card.get("pictures") or []:
        if len(out) >= most:
            break
        at = folder / (hashlib.sha256(url.encode()).hexdigest()[:20] + ".jpg")
        if not at.is_file():
            try:
                if not pe.allowed() or source_terms.barred(card["url"]) or source_terms.barred(url) or not _public(url):
                    continue
                r = httpx.get(url, timeout=20, headers={"User-Agent": pe.UA, "Referer": card["url"]}, follow_redirects=False)
                if r.status_code != 200 or len(r.content) > 12_000_000:
                    continue
                image = Image.open(io.BytesIO(r.content)).convert("RGB")
                if min(image.size) < 120:
                    continue
                image.thumbnail((900, 900))
                image.save(at, quality=80)
            except (httpx.HTTPError, OSError, ValueError, Image.DecompressionBombError):
                continue
        with Image.open(at) as image:
            small = bytes(v >> 5 for v in image.convert("L").resize((8, 8)).tobytes())
        if small not in seen:  # shops show the same picture twice
            seen.add(small)
            out.append(at)
    return out


def sheet(files: list[Path], at: Path, across: int = 4, cell: int = 300) -> Path | None:
    """The pictures side by side in one, so that one look sees them all."""
    from PIL import Image

    if not files:
        return None
    across = min(across, len(files))
    rows = -(-len(files) // across)
    page = Image.new("RGB", (across * cell, rows * cell), "white")
    for i, f in enumerate(files):
        with Image.open(f) as image:
            image = image.convert("RGB")
            image.thumbnail((cell - 6, cell - 6))
            page.paste(image, ((i % across) * cell + 3, (i // across) * cell + 3))
    at.parent.mkdir(parents=True, exist_ok=True)
    page.save(at, quality=82)
    return at
